# -*- coding: utf-8 -*-
"""ZEUS :: INTERPRETACAO NATURAL COM LLM (v87) — modulo puro.

POR QUE EXISTE (reprovacao do Danilo, 21/12/2026): voz e leitura em
tempo real estavam boas, mas o ENTENDIMENTO e o JEITO DE FALAR nao.
Quando os sinais locais nao bastavam, o Zeus desistia com "Nao consegui
interpretar isso agora. E sobre 1) clima/noticia/trade ou 2) musica/
video?" — menu de robô, sem tentar pensar.

O QUE ESTE MODULO ENTREGA:
- `chamar_nvidia(mensagens)`: uma funcao isolada e testavel para a LLM
  da NVIDIA (endpoint compativel OpenAI em integrate.api.nvidia.com).
  A chave vem SO de ambiente (`NVIDIA_API_KEY`, e `NVIDIA_NIM_API_KEY`
  como alternativa). Modelo por `NVIDIA_MODEL`, com default. Nenhum
  segredo entra em log, resposta ou arquivo.
- Saida ESTRUTURADA validada por JSON Schema: intencao, entidades,
  confianca (0 a 1), ambiguidades e texto_corrigido. Entidades de
  comodo/aparelho/apelido/nome/lugar SO podem ter valor do lexico do
  Zeus (`agentes/zeus_lexico.json`, com lexico embutido de reserva).
- `interpretar(...)`: primeiro o B2 (exemplo aprendido), depois a
  NVIDIA, depois provedores de reserva injetados pelo chamador. Nunca
  levanta excecao.
- `aprender(...)`: quando a LLM resolve uma frase duvidosa com
  confianca alta, grava no B2 com proveniencia `llm_inferred`, escopo
  principal+canal, versao e validade. Leitura nunca grava; frase
  negada nunca grava; nada de auto-reforco.
- `decidir(...)`: politica de confianca. >= 0.85 executa; 0.5 a 0.85
  confirma numa frase curta; abaixo de 0.5 faz UMA pergunta com 2 ou 3
  opcoes. Acao sensivel sempre confirma.
- Frases naturais em portugues falado, sem menu numerado.

LIMITES: o modulo DECIDE e chama a LLM; quem executa e o bot/app com
as funcoes que ja existem. Nao toca em voz, transcricao, trader,
kill-switch, teto de 0,40%, plano HYPE nem Spotify.
"""

import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    from zeus_roteador_natural import (
        rotar_detalhado as _rotar_detalhado,
        VERSAO as _ROTA_VERSAO)
except Exception:  # pragma: no cover - arquivo ausente nao derruba a v87
    _rotar_detalhado = None
    _ROTA_VERSAO = ""

VERSAO = "v87-interpretacao"

BASE_URL = "https://integrate.api.nvidia.com/v1"
CHAVE_ENV = "NVIDIA_API_KEY"
CHAVE_ENV_ALT = "NVIDIA_NIM_API_KEY"
MODELO_ENV = "NVIDIA_MODEL"
MODELO_PADRAO = "nvidia/nemotron-3.5-lightning-30b-a3b"
TIMEOUT_PADRAO = 20

# Acoes que mexem em dinheiro/controle: sempre pedem confirmacao, mesmo
# com confianca alta.
SENSIVEIS = ("pausar_trade", "retomar_trade", "apagar_memoria")

# Consulta/leitura NUNCA vira exemplo aprendido (nao ha duvida a
# resolver, e buscar nao ensina regra).
LEITURA = ("memoria_listar", "busca", "pesquisa_local", "clima",
           "noticia", "trade", "hora", "identidade")

# Gravacao pelo usuario que e fato explicito (gate central de escrita).
ESCRITA_EXPLICITA = ("memoria_salvar", "lembrete")

INTENCOES = (
    "clima", "noticia", "trade", "spotify", "tiktok", "github", "google",
    "slack", "hora", "identidade", "busca", "pesquisa_local",
    "memoria_salvar", "memoria_listar", "lembrete", "conversa",
    "clarificacao", "pausar_trade", "retomar_trade",
)

# ------------------------------------------------------------------
# Lexico (arquivo editavel em agentes/, reserva embutida)
# ------------------------------------------------------------------

LEXICO_PADRAO = {
    "versao": "v87-lexico-embutido",
    "intencoes": {k: k for k in INTENCOES},
    "comodo": ["sala", "sala de estar", "quarto", "cozinha", "banheiro",
               "garagem", "varanda", "quintal", "escritorio",
               "area de servico", "corredor"],
    "aparelho": ["camera", "luz", "ventilador", "ar condicionado",
                 "televisao", "tv", "som", "roteador", "internet",
                 "geladeira", "cafeiteira", "portao"],
    "apelido": ["zeus", "zeusinho", "chefe", "robo", "parceiro"],
    "nome": ["danilo", "muse", "toqi"],
    "lugar": ["ipatinga", "timoteo", "caratinga", "coronel fabriciano",
              "fabriciano", "governador valadares", "ipaba",
              "santana do paraiso", "sao paulo", "rio de janeiro",
              "belo horizonte", "uberlandia", "juiz de fora"],
    "entidades_livres": ["consulta", "consulta_pesquisa", "produto",
                         "criterio", "objeto", "acao", "alvo",
                         "data_offset", "negada", "polaridade",
                         "marcador", "texto", "tema"],
    "exemplos": [],
}

CAMPOS_LEXICO = ("comodo", "aparelho", "apelido", "nome", "lugar")
_ARQUIVO_LEXICO = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "zeus_lexico.json")


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm(texto):
    t = _sem_acento(texto).lower()
    t = re.sub(r"[?.!,;:]+$", "", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def carregar_lexico(caminho=None):
    """Lexico do arquivo editavel; sem arquivo valido usa o embutido."""
    base = dict(LEXICO_PADRAO)
    base["intencoes"] = dict(LEXICO_PADRAO["intencoes"])
    alvo = caminho or _ARQUIVO_LEXICO
    try:
        with open(alvo, "r", encoding="utf-8") as f:
            dados = json.load(f)
    except Exception:
        return base
    if not isinstance(dados, dict):
        return base
    for chave in ("comodo", "aparelho", "apelido", "nome", "lugar",
                  "entidades_livres"):
        lista = dados.get(chave)
        if isinstance(lista, list) and lista:
            base[chave] = [str(x) for x in lista]
    if isinstance(dados.get("intencoes"), dict) and dados["intencoes"]:
        base["intencoes"] = {str(k): str(v)
                             for k, v in dados["intencoes"].items()}
    if isinstance(dados.get("exemplos"), list):
        base["exemplos"] = [x for x in dados["exemplos"] if isinstance(x, dict)]
    if dados.get("versao"):
        base["versao"] = str(dados["versao"])
    return base


# ------------------------------------------------------------------
# JSON Schema (documento) + validador minimo (stdlib)
# ------------------------------------------------------------------

SCHEMA = {
    "type": "object",
    "required": ["intencao", "entidades", "confianca", "ambiguidades",
                 "texto_corrigido"],
    "additionalProperties": True,
    "properties": {
        "intencao": {"type": "string", "enum": list(INTENCOES)},
        "entidades": {"type": "object", "additionalProperties": True},
        "confianca": {"type": "number", "minimum": 0, "maximum": 1},
        "ambiguidades": {"type": "array",
                         "items": {"type": "string"}, "maxItems": 3},
        "texto_corrigido": {"type": "string"},
        # v87c: a LLM diz as concorrentes (top-2 real). Sem isso nao
        # ha margem medida e o exemplo NAO e aprendido.
        "alternativas": {
            "type": "array", "maxItems": 3,
            "items": {"type": "object",
                      "required": ["intencao", "confianca"],
                      "properties": {
                          "intencao": {"type": "string",
                                       "enum": list(INTENCOES)},
                          "confianca": {"type": "number", "minimum": 0,
                                        "maximum": 1}}},
        },
    },
}


def _tipo_ok(valor, tipo):
    if tipo == "object":
        return isinstance(valor, dict)
    if tipo == "array":
        return isinstance(valor, list)
    if tipo == "string":
        return isinstance(valor, str)
    if tipo == "number":
        return isinstance(valor, (int, float)) and not isinstance(valor, bool)
    if tipo == "integer":
        return isinstance(valor, int) and not isinstance(valor, bool)
    if tipo == "boolean":
        return isinstance(valor, bool)
    return True


def _validar_no(valor, no, caminho, erros):
    if not isinstance(no, dict):
        return
    tipo = no.get("type")
    if tipo and not _tipo_ok(valor, tipo):
        erros.append("%s: esperado %s" % (caminho, tipo))
        return
    if isinstance(no.get("enum"), list) and valor not in no["enum"]:
        erros.append("%s: fora do enum" % caminho)
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        if "minimum" in no and valor < no["minimum"]:
            erros.append("%s: abaixo do minimo" % caminho)
        if "maximum" in no and valor > no["maximum"]:
            erros.append("%s: acima do maximo" % caminho)
    if isinstance(valor, list):
        itens = no.get("items")
        if isinstance(itens, dict):
            for i, x in enumerate(valor):
                _validar_no(x, itens, "%s[%d]" % (caminho, i), erros)
        if no.get("maxItems") is not None and len(valor) > no["maxItems"]:
            erros.append("%s: itens demais" % caminho)
    if isinstance(valor, dict):
        for chave in no.get("required") or []:
            if chave not in valor:
                erros.append("%s: falta %s" % (caminho, chave))
        props = no.get("properties") or {}
        extra = no.get("additionalProperties", True)
        for chave, v in valor.items():
            if chave in props:
                _validar_no(v, props[chave], caminho + "." + chave, erros)
            elif extra is False:
                erros.append("%s: chave extra %s" % (caminho, chave))


def validar_saida(dados, lexico=None):
    """Valida a saida estruturada. Devolve (ok, lista_de_erros)."""
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    erros = []
    _validar_no(dados, SCHEMA, "saida", erros)
    if erros or not isinstance(dados, dict):
        return (False, erros or ["saida nao e objeto"])
    ent = dados.get("entidades")
    if not isinstance(ent, dict):
        return (False, ["entidades nao e objeto"])
    livres = set(_norm(x) for x in (lex.get("entidades_livres") or []))
    for chave, valor in ent.items():
        chave_n = _norm(chave)
        if chave_n in livres:
            continue
        if chave_n in CAMPOS_LEXICO:
            vocabulario = set(_norm(x) for x in (lex.get(chave_n) or []))
            valor_n = _norm(valor if isinstance(valor, str) else "")
            if not valor_n:
                erros.append("entidade %s vazia" % chave)
            elif valor_n not in vocabulario:
                erros.append("entidade %s fora do lexico: %s" % (chave, valor))
            continue
        erros.append("entidade fora do lexico: " + chave)
    return (not erros, erros)


# ------------------------------------------------------------------
# Prompt com intencoes e exemplos PT-BR
# ------------------------------------------------------------------

_SISTEMA = (
    "Voce e o interpretador de sentido do Zeus, agente do Danilo em "
    "Ipatinga/MG. Entenda a frase como conversa de WhatsApp: giria, "
    "frase curta, incompleta, com erro de voz. Responda SO um JSON "
    "valido, sem markdown, sem texto em volta."
)

_REGRAS = (
    "Formato: {\"intencao\":\"<uma das intencoes>\",\"confianca\":0.0,"
    "\"entidades\":{},\"ambiguidades\":[],\"texto_corrigido\":\"\","
    "\"alternativas\":[{\"intencao\":\"<outra>\",\"confianca\":0.0}]}. "
    "confianca e de 0 a 1. alternativas traz a 2a e a 3a leitura "
    "possivel com a confianca de cada uma (top-2 real); sem alternativa "
    "deixe []. intencao clarificacao so quando o sentido nao "
    "da pra decidir; nesse caso ambiguidades traz 2 ou 3 leituras curtas "
    "em portugues. Entidades de comodo, aparelho, apelido, nome e lugar "
    "so podem usar os valores do lexico. Resolva referencia pelo "
    "contexto recente (\"e a de fora?\", \"desliga ela\", \"de novo\"). "
    "Frase negada nao e pedido de acao. Nunca invente preco, numero ou "
    "fonte. Use portugues do Brasil simples."
)


def montar_prompt(texto, contexto="", lexico=None):
    """Mensagens (system + user) para a LLM. Sem segredo."""
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    intencoes = "\n".join("- %s: %s" % (k, v) for k, v in
                          sorted((lex.get("intencoes") or {}).items()))
    vocabulario = "\n".join(
        "%s: %s" % (campo, ", ".join(str(x) for x in (lex.get(campo) or [])))
        for campo in CAMPOS_LEXICO)
    exemplos = []
    for ex in (lex.get("exemplos") or [])[:8]:
        if not isinstance(ex, dict) or not ex.get("frase"):
            continue
        exemplos.append(json.dumps({"frase": str(ex.get("frase")),
                                    "intencao": str(ex.get("intencao")),
                                    "entidades": ex.get("entidades") or {}},
                                   ensure_ascii=False))
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y")
    usuario = (
        "Hoje e %s (America/Sao_Paulo).\nIntencoes: \n%s\n"
        "Lexico de entidades:\n%s\nExemplos:\n%s\n"
        "Contexto recente:\n%s\nFrase do Danilo: %s"
        % (hoje, intencoes, vocabulario, "\n".join(exemplos) or "(sem exemplo)",
           str(contexto or "")[:1200] or "(conversa nova)", str(texto or "")))
    return [{"role": "system", "content": _SISTEMA + " " + _REGRAS},
            {"role": "user", "content": usuario}]


# ------------------------------------------------------------------
# NVIDIA (isolado e testavel)
# ------------------------------------------------------------------

def _http_post_json(url, headers, corpo, timeout):
    dados = json.dumps(corpo).encode("utf-8")
    req = urllib.request.Request(url, data=dados, headers=headers,
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return (getattr(r, "status", 200),
                r.read().decode("utf-8", "replace"))


def _json_da_resposta(conteudo):
    """Extrai o primeiro objeto JSON do texto do modelo."""
    t = str(conteudo or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t).strip()
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def chamar_nvidia(mensagens, transporte=None, modelo=None,
                  timeout=TIMEOUT_PADRAO, lexico=None):
    """Chama a LLM da NVIDIA e devolve {ok, dados, texto, erro}.

    Chave: `NVIDIA_API_KEY` (ou `NVIDIA_NIM_API_KEY`). Modelo:
    `NVIDIA_MODEL` ou o default. `transporte(url, headers, corpo,
    timeout)` pode ser injetado nos testes. Nunca expoe a chave.
    """
    chave = (os.getenv(CHAVE_ENV, "") or os.getenv(CHAVE_ENV_ALT, "")).strip()
    if not chave:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "NVIDIA_API_KEY ausente"}
    nome_modelo = (modelo or os.getenv(MODELO_ENV, "") or MODELO_PADRAO).strip()
    url = BASE_URL + "/chat/completions"
    corpo = {"model": nome_modelo, "messages": mensagens,
             "temperature": 0.2, "max_tokens": 400}
    headers = {"Authorization": "Bearer " + chave,
               "Content-Type": "application/json",
               "Accept": "application/json"}
    try:
        envio = transporte or _http_post_json
        status, texto = envio(url, headers, corpo, timeout)
    except Exception as e:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "nvidia falhou: " + type(e).__name__}
    if int(status or 0) != 200:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "nvidia http %s" % status}
    try:
        pacote = json.loads(texto)
        conteudo = pacote["choices"][0]["message"]["content"]
    except Exception:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "nvidia devolveu resposta fora do formato"}
    dados = _json_da_resposta(conteudo)
    ok, erros = validar_saida(dados, lexico)
    if not ok:
        return {"ok": False, "dados": None, "texto": str(conteudo or ""),
                "erro": "saida invalida: " + "; ".join(erros[:3])}
    return {"ok": True, "dados": dados, "texto": str(conteudo or ""),
            "erro": "", "modelo": nome_modelo}


# ------------------------------------------------------------------
# Cadeia de cerebros: NVIDIA -> proxima LLM -> busca na web
# ------------------------------------------------------------------
# Ordem configuravel por `ZEUS_LLM_ORDEM` (lista separada por virgula).
# Cada provedor tem chave na propria variavel de ambiente; sem chave ele
# nao entra na fila. Timeout curto e erro isolado: uma falha nao derruba
# as outras. Nenhuma chave vai para log, resposta ou arquivo.
TIMEOUT_PROVEDOR = 10

PROVEDORES = {
    "nvidia": {"url": BASE_URL + "/chat/completions",
               "chave": CHAVE_ENV, "chave_alt": CHAVE_ENV_ALT,
               "modelo_env": MODELO_ENV, "modelo": MODELO_PADRAO},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions",
             "chave": "GROQ_API_KEY", "modelo_env": "GROQ_MODEL",
             "modelo": "llama-3.3-70b-versatile"},
    "openai": {"url": "https://api.openai.com/v1/chat/completions",
               "chave": "OPENAI_API_KEY", "modelo_env": "OPENAI_MODEL",
               "modelo": "gpt-4o-mini"},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "chave": "GEMINI_API_KEY", "modelo_env": "GEMINI_MODEL",
               "modelo": "gemini-2.0-flash"},
    "anthropic": {"url": "https://api.anthropic.com/v1/messages",
                  "chave": "ANTHROPIC_API_KEY",
                  "modelo_env": "ANTHROPIC_MODEL",
                  "modelo": "claude-3-5-haiku-latest", "tipo": "anthropic"},
}

ORDEM_PADRAO = ("nvidia", "groq", "openai", "gemini", "anthropic")


def chave_do_provedor(nome):
    """Chave do env, sem devolver o valor. Vazio quando nao existe."""
    cfg = PROVEDORES.get(str(nome or "").lower())
    if not cfg:
        return ""
    valor = (os.getenv(cfg["chave"], "")
             or os.getenv(cfg.get("chave_alt") or "", "")).strip()
    return valor


def ordem_provedores():
    """Ordem configurada em ZEUS_LLM_ORDEM, com default razoavel."""
    bruto = os.getenv("ZEUS_LLM_ORDEM", "").strip()
    nomes = [x.strip().lower() for x in (bruto or ",".join(ORDEM_PADRAO)).split(",")
             if x.strip()]
    nomes = [n for n in nomes if n in PROVEDORES]
    return nomes or list(ORDEM_PADRAO)


def provedores_disponiveis():
    """Provedores da ordem que TEM chave no ambiente."""
    return [n for n in ordem_provedores() if chave_do_provedor(n)]


def chamar_provedor(nome, mensagens, transporte=None,
                    timeout=TIMEOUT_PROVEDOR, lexico=None):
    """Chama um provedor da lista. Devolve {ok, dados, erro}."""
    nome = str(nome or "").lower()
    cfg = PROVEDORES.get(nome)
    if not cfg:
        return {"ok": False, "dados": None, "erro": "provedor desconhecido"}
    chave = chave_do_provedor(nome)
    if not chave:
        return {"ok": False, "dados": None,
                "erro": cfg["chave"] + " ausente"}
    modelo = (os.getenv(cfg.get("modelo_env") or "", "").strip()
              or cfg["modelo"])
    headers = {"Content-Type": "application/json",
               "Accept": "application/json"}
    if cfg.get("tipo") == "anthropic":
        sistema = " ".join(str(m.get("content") or "") for m in mensagens
                           if m.get("role") == "system")
        conversa = [{"role": m.get("role"), "content": m.get("content")}
                    for m in mensagens if m.get("role") != "system"]
        corpo = {"model": modelo, "max_tokens": 500,
                 "system": sistema, "messages": conversa}
        headers.update({"x-api-key": chave,
                        "anthropic-version": "2023-06-01"})
    else:
        corpo = {"model": modelo, "messages": mensagens,
                 "temperature": 0.2, "max_tokens": 400}
        headers["Authorization"] = "Bearer " + chave
    try:
        envio = transporte or _http_post_json
        status, texto = envio(cfg["url"], headers, corpo, timeout)
    except Exception as e:
        return {"ok": False, "dados": None,
                "erro": "%s falhou: %s" % (nome, type(e).__name__)}
    if int(status or 0) != 200:
        return {"ok": False, "dados": None,
                "erro": "%s http %s" % (nome, status)}
    try:
        pacote = json.loads(texto)
        if cfg.get("tipo") == "anthropic":
            conteudo = pacote["content"][0]["text"]
        else:
            conteudo = pacote["choices"][0]["message"]["content"]
    except Exception:
        return {"ok": False, "dados": None,
                "erro": "%s devolveu resposta fora do formato" % nome}
    dados = _json_da_resposta(conteudo)
    ok, erros = validar_saida(dados, lexico)
    if not ok:
        return {"ok": False, "dados": None,
                "erro": "%s saida invalida: %s" % (nome, "; ".join(erros[:2]))}
    return {"ok": True, "dados": dados, "erro": "", "modelo": modelo}


def _fn_provedor(nome, lexico=None):
    return lambda mensagens: chamar_provedor(nome, mensagens, lexico=lexico)


def cadeia(llm=None, provedores=None, reservas=None, lexico=None):
    """Lista [(nome, fn)] na ordem de tentativa.

    `llm` injetado (=testes/app) vem primeiro; depois as reservas. Sem
    `llm`, usa a ordem do ambiente, so com chave presente.
    """
    lista = []
    if llm is not None:
        lista.append(("injetado", llm))
        for i, fn in enumerate(reservas or []):
            lista.append(("reserva%d" % (i + 1), fn))
        return lista
    if provedores:
        return [(str(n), fn) for n, fn in provedores]
    for nome in ordem_provedores():
        if chave_do_provedor(nome):
            lista.append((nome, _fn_provedor(nome, lexico)))
    for i, fn in enumerate(reservas or []):
        lista.append(("reserva%d" % (i + 1), fn))
    return lista


# ------------------------------------------------------------------
# B2: exemplo `llm_inferred` em Neuralese compacto
# ------------------------------------------------------------------
# Danilo pediu economia: chaves curtas, sem espacos inuteis. O registro
# legivel existe so para comparar tamanho e para leitura humana.
#   E={f:"frase normalizada",i:"intencao",e:{...},c:0.92,v:1}
CHAVE_B2 = "memoria/ensino/interpretacao_llm.json"
CHAVE_BUSCA = "memoria/cache/busca.json"
VALIDADE_DIAS = 180
MAX_EXEMPLOS = 300
PROVENIENCIA = "llm_inferred"
VERSAO_REGISTRO = 1
TTL_BUSCA_S = 6 * 3600

# Neuralese: valores curtos e o mapa para a leitura por extenso.
_PROV_CURTA = "li"
_PROV_LONGA = {"li": PROVENIENCIA}
_PRINCIPAL_CURTO = {"danilo": "d"}
_PRINCIPAL_LONGO = {"d": "danilo"}
_CANAL_CURTO = {"telegram": "t", "app": "a", "teste": "x"}
_CANAL_LONGO = {v: k for k, v in _CANAL_CURTO.items()}


def _ts_busca():
    try:
        return max(60, int(float(os.getenv("ZEUS_BUSCA_TTL_S", "") or TTL_BUSCA_S)))
    except Exception:
        return TTL_BUSCA_S


def _negada(texto):
    return bool(re.search(r"\b(nao|nunca|jamais|nem)\b", _norm(texto)))


def _chave_exemplo(texto):
    return hashlib.sha256(_norm(texto).encode("utf-8")).hexdigest()[:24]


def _sim(a, b):
    ta, tb = set(_norm(a).split()), set(_norm(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def _segunda_real(dados, candidatos=None):
    """Top-2 de verdade: a concorrente mais forte, ou None.

    Fontes, nesta ordem: `alternativas` da LLM (com intencao e
    confianca) e `candidatos` do B2 (score calibrado). Valor que nao
    existe nao vira 0,0: sem segunda, nao ha margem medida.
    """
    if not isinstance(dados, dict):
        return None
    intencao = dados.get("intencao")
    segundas = []
    for alt in dados.get("alternativas") or []:
        if not isinstance(alt, dict) or alt.get("intencao") == intencao:
            continue
        try:
            segundas.append(float(alt.get("confianca")))
        except Exception:
            continue
    for cand in candidatos or []:
        if not isinstance(cand, dict) or cand.get("intencao") == intencao:
            continue
        try:
            segundas.append(float(cand.get("score")))
        except Exception:
            continue
    if not segundas:
        return None
    return max(segundas)


def margem_clara(dados, candidatos=None):
    """Confianca alta E margem real (>= 0,15) sobre a 2a leitura."""
    if not isinstance(dados, dict):
        return False
    try:
        conf = float(dados.get("confianca") or 0)
    except Exception:
        return False
    if conf < 0.85:
        return False
    if dados.get("ambiguidades"):
        return False
    segunda = _segunda_real(dados, candidatos)
    if segunda is None:
        return False
    return (conf - segunda) >= 0.15


def pode_gravar(dados, texto="", fonte="", candidatos=None):
    """Gate central de escrita: nada de auto-reforco nem leitura."""
    if not isinstance(dados, dict):
        return False
    if fonte in ("b2", "busca"):
        return False
    if _negada(texto):
        return False
    intencao = dados.get("intencao")
    if intencao in LEITURA or intencao in ("conversa", "clarificacao", None):
        return False
    if intencao in SENSIVEIS:
        return False
    if intencao not in INTENCOES:
        return False
    return margem_clara(dados, candidatos)


def exemplo_legivel(texto, dados, canal="telegram", principal="danilo",
                    agora=None, origem=""):
    """Mesmo dado com chaves longas (so para medida/leitura humana)."""
    dados = dados if isinstance(dados, dict) else {}
    agora = float(agora or time.time())
    reg = {
        "texto": _norm(texto)[:200],
        "intencao": str(dados.get("intencao") or ""),
        "entidades": dict(dados.get("entidades") or {}),
        "confianca": round(float(dados.get("confianca") or 0), 2),
        "proveniencia": PROVENIENCIA,
        "escopo": {"principal": str(principal)[:40],
                   "canal": str(canal)[:40]},
        "versao": VERSAO,
        "criado_em": time.strftime("%Y-%m-%d", time.gmtime(agora)),
        "validade": time.strftime("%Y-%m-%d", time.gmtime(
            agora + VALIDADE_DIAS * 86400)),
        "ts": int(agora),
        "origem": str(origem or ""),
    }
    return reg


def compactar(legivel):
    """Registro em Neuralese: chaves curtas, sem espaco inutil."""
    legivel = legivel if isinstance(legivel, dict) else {}
    escopo = legivel.get("escopo") if isinstance(legivel.get("escopo"), dict) else {}
    reg = {
        "f": str(legivel.get("texto") or "")[:200],
        "i": str(legivel.get("intencao") or ""),
        "e": dict(legivel.get("entidades") or {}),
        "c": round(float(legivel.get("confianca") or 0), 2),
        # p/s curtos: "li"=llm_inferred, "d|t"=danilo|telegram (mapa
        # em _CANAL_CURTO/_PRINCIPAL_CURTO). O valor por extenso fica no
        # container do arquivo ("proveniencia": "llm_inferred").
        "p": _PROV_CURTA,
        "s": "%s|%s" % (_PRINCIPAL_CURTO.get(str(escopo.get("principal") or
                                            "danilo").lower(), "d"),
                        _CANAL_CURTO.get(str(escopo.get("canal") or
                                          "telegram").lower(), "t")),
        "vd": str(legivel.get("validade") or ""),
        "v": VERSAO_REGISTRO,
    }
    if legivel.get("origem"):
        reg["o"] = str(legivel["origem"])[:12]
    return reg


def descompactar(item):
    """Leitura do registro compacto (ou do formato legivel antigo)."""
    if not isinstance(item, dict):
        return {}
    if "f" in item or "i" in item:
        escopo = str(item.get("s") or "d|t").split("|", 1)
        prov = str(item.get("p") or _PROV_CURTA)
        return {"texto": item.get("f") or "",
                "intencao": item.get("i") or "",
                "entidades": dict(item.get("e") or {}),
                "confianca": float(item.get("c") or 0),
                "proveniencia": _PROV_LONGA.get(prov, prov),
                "escopo": {"principal": _PRINCIPAL_LONGO.get(escopo[0],
                                                             escopo[0]),
                           "canal": _CANAL_LONGO.get(
                               escopo[1] if len(escopo) > 1 else "t",
                               escopo[1] if len(escopo) > 1 else "")},
                "validade": item.get("vd") or "",
                "versao_registro": item.get("v"),
                "ts": int(item.get("t") or 0),
                "chave": item.get("h") or "",
                "origem": item.get("o") or ""}
    return dict(item)


def bytes_registro(obj):
    """Bytes do registro Neuralese (sem espaco inutil)."""
    return len(json.dumps(obj, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8"))


def bytes_legivel(obj):
    """Bytes do mesmo dado como JSON bonito de chaves longas."""
    return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


def _ler_exemplos(adaptador):
    try:
        dados = adaptador.ler(CHAVE_B2) or {}
    except Exception:
        return []
    itens = dados.get("exemplos") if isinstance(dados, dict) else []
    return [x for x in (itens or []) if isinstance(x, dict)]


def _salvar_exemplos(adaptador, itens):
    try:
        return bool(adaptador.salvar(CHAVE_B2, {
            "exemplos": itens[-MAX_EXEMPLOS:], "proveniencia": PROVENIENCIA,
            "versao": VERSAO, "formato": "neuralese",
            "v": VERSAO_REGISTRO}))
    except Exception:
        return False


def _escopo(principal="danilo", canal="telegram"):
    return (_norm(principal or "danilo")[:40], _norm(canal or "telegram")[:40])


def _mesmo_escopo(leg, principal, canal):
    esc = leg.get("escopo") if isinstance(leg.get("escopo"), dict) else {}
    return (_norm(esc.get("principal") or "danilo"),
            _norm(esc.get("canal") or "telegram")) == _escopo(principal, canal)


def _registro_vivo(leg, principal, canal, hoje):
    """Mesmo escopo, versao conhecida e ainda dentro da validade."""
    if not leg.get("intencao") or not _mesmo_escopo(leg, principal, canal):
        return False
    if leg.get("versao_registro") != VERSAO_REGISTRO:
        return False
    if str(leg.get("validade") or "9999-12-31") < hoje:
        return False
    return True


def _candidatos_b2(adaptador, texto, principal="danilo", canal="telegram",
                   agora=None):
    """Exemplos vivos do MESMO escopo, com score calibrado.

    score = semelhanca da frase x confianca guardada. E a base do
    top-2 real: dois exemplos proximos de intencoes diferentes nao
    passam na margem.
    """
    if adaptador is None or not _norm(texto):
        return []
    hoje = time.strftime("%Y-%m-%d", time.gmtime(float(agora or time.time())))
    out = []
    for item in _ler_exemplos(adaptador):
        leg = descompactar(item)
        if not _registro_vivo(leg, principal, canal, hoje):
            continue
        alvo = leg.get("texto") or ""
        sim = 1.0 if _norm(alvo) == _norm(texto) else _sim(alvo, texto)
        if sim < 0.75:
            continue
        conf = float(leg.get("confianca") or 0)
        out.append({"intencao": leg.get("intencao"),
                    "confianca": conf,
                    "score": round(sim * conf, 4),
                    "sim": sim,
                    "entidades": dict(leg.get("entidades") or {}),
                    "proveniencia": leg.get("proveniencia"),
                    "chave": leg.get("chave") or "",
                    "origem": leg.get("origem") or ""})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out


def aprender(adaptador, texto, dados, canal="telegram",
             principal="danilo", agora=None, origem="", candidatos=None):
    """Valida e grava o exemplo compacto. Le de volta. Sem fingir."""
    if adaptador is None or not texto or not pode_gravar(
            dados, texto, candidatos=candidatos):
        return False
    escopo = _escopo(principal, canal)
    legivel = exemplo_legivel(texto, dados, canal=escopo[1],
                              principal=escopo[0], agora=agora,
                              origem=origem)
    legivel["chave"] = _chave_exemplo(texto)
    item = compactar(legivel)
    # Dedupe SO no mesmo escopo: o mesmo texto no app nao some quando o
    # Telegram aprende, e vice-versa.
    itens = []
    for x in _ler_exemplos(adaptador):
        leg = descompactar(x)
        if (_mesmo_escopo(leg, escopo[0], escopo[1])
                and _norm(leg.get("texto")) == item["f"]):
            continue
        itens.append(x)
    itens.append(item)
    if not _salvar_exemplos(adaptador, itens):
        return False
    return any(_norm(descompactar(x).get("texto")) == item["f"]
               and _mesmo_escopo(descompactar(x), escopo[0], escopo[1])
               for x in _ler_exemplos(adaptador))


def corrigir(adaptador, texto_antigo, texto_novo, dados,
             canal="telegram", principal="danilo", agora=None):
    """Correcao explicita: invalida o registro de origem e grava o novo.

    So mexe no MESMO escopo (principal+canal). O id de origem derruba
    tambem as correcoes encadeadas que apontam para ele.
    """
    if adaptador is None or not texto_novo:
        return False
    alvo = _norm(texto_antigo)
    escopo = _escopo(principal, canal)
    itens, origem, derrubar = [], "", set()
    for item in _ler_exemplos(adaptador):
        leg = descompactar(item)
        if not _mesmo_escopo(leg, escopo[0], escopo[1]):
            itens.append(item)
            continue
        if alvo and (_norm(leg.get("texto")) == alvo
                     or _sim(leg.get("texto") or "", texto_antigo) >= 0.75):
            chave = str(leg.get("chave") or "")
            origem = chave or str(leg.get("origem") or "")
            if chave:
                derrubar.add(chave)
            if leg.get("origem"):
                derrubar.add(str(leg["origem"]))
            continue  # substituido
        itens.append(item)
    # Correcao encadeada: registro do mesmo escopo que aponta para o
    # id derrubado tambem sai (invalidacao pelo id de origem).
    if derrubar:
        itens = [x for x in itens
                 if not (_mesmo_escopo(descompactar(x), escopo[0], escopo[1])
                         and (str(descompactar(x).get("chave") or "")
                              in derrubar
                              or str(descompactar(x).get("origem") or "")
                              in derrubar))]
    legivel = exemplo_legivel(texto_novo, dados, canal=escopo[1],
                              principal=escopo[0], agora=agora,
                              origem=origem or _chave_exemplo(
                                  texto_antigo)[:12])
    legivel["chave"] = _chave_exemplo(texto_novo)
    itens.append(compactar(legivel))
    if not _salvar_exemplos(adaptador, itens):
        return False
    guardados = [descompactar(x) for x in _ler_exemplos(adaptador)
                 if _mesmo_escopo(descompactar(x), escopo[0], escopo[1])]
    return any(_norm(x.get("texto")) == _norm(texto_novo)
               for x in guardados) and not any(
        alvo and _norm(x.get("texto")) == alvo for x in guardados)


def reusar(adaptador, texto, agora=None, principal="danilo",
           canal="telegram"):
    """Exemplo do B2 do MESMO escopo, com top-2 real.

    Segunda vez igual ou variante parecida: zero LLM e zero busca.
    Sem margem clara sobre a 2a leitura, devolve None (volta ao NLU).
    """
    cands = _candidatos_b2(adaptador, texto, principal, canal, agora)
    if not cands:
        return None
    topo = cands[0]
    segunda = _segunda_real(topo, cands)
    # Score calibrado (semelhanca x confianca) x score da 2a leitura.
    if segunda is not None and (topo["score"] - segunda) < 0.15:
        return None
    return {"intencao": topo["intencao"],
            "confianca": topo["confianca"],
            "entidades": dict(topo["entidades"]),
            "ambiguidades": [],
            "texto_corrigido": _norm(texto),
            "reusado": True,
            "segunda_confianca": segunda,
            "proveniencia": topo["proveniencia"]}


# ------------------------------------------------------------------
# Cache factual de busca (separado; NUNCA treina intencao)
# ------------------------------------------------------------------

def cache_busca_ler(adaptador, consulta, agora=None):
    """Achado recente para a mesma consulta (TTL curto)."""
    if adaptador is None or not _norm(consulta):
        return None
    try:
        dados = adaptador.ler(CHAVE_BUSCA) or {}
    except Exception:
        return None
    agora = float(agora or time.time())
    for item in (dados.get("c") or []):
        if not isinstance(item, dict) or not item.get("r"):
            continue
        if agora - float(item.get("t") or 0) > _ts_busca():
            continue
        alvo = item.get("q") or ""
        if _norm(alvo) == _norm(consulta) or _sim(alvo, consulta) >= 0.8:
            return {"achados": item.get("r"), "fonte": item.get("u") or "",
                    "ts": item.get("t"), "cache": True}
    return None


def cache_busca_salvar(adaptador, consulta, achados, fonte="", agora=None):
    """Grava achado factual com URL/fonte, horario e TTL curto."""
    if adaptador is None or not consulta or not achados:
        return False
    agora = float(agora or time.time())
    try:
        dados = adaptador.ler(CHAVE_BUSCA) or {}
    except Exception:
        dados = {}
    itens = [x for x in (dados.get("c") if isinstance(dados, dict) else []) or []
             if isinstance(x, dict) and agora - float(x.get("t") or 0) <= _ts_busca()]
    itens = [x for x in itens if _norm(x.get("q") or "") != _norm(consulta)]
    itens.append({"q": _norm(consulta)[:160], "r": str(achados)[:1500],
                  "u": str(fonte or "busca web")[:120], "t": int(agora),
                  "v": 1})
    try:
        return bool(adaptador.salvar(CHAVE_BUSCA,
                                    {"c": itens[-120:], "v": 1}))
    except Exception:
        return False


# ------------------------------------------------------------------
# Interpretacao: B2 -> NVIDIA -> reservas
# ------------------------------------------------------------------

def _cortar(texto, limite=240):
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    t = re.sub(r"FONTE\s*:\s*[^\n]+", "", t, flags=re.I).strip()
    if len(t) <= limite:
        return t
    corte = t[:limite]
    ponto = max(corte.rfind(". "), corte.rfind("; "))
    if ponto > 70:
        return corte[:ponto + 1].strip()
    espaco = corte.rfind(" ")
    return (corte[:espaco] if espaco > 70 else corte).strip(" ,;.-") + "."


# v87c: busca SO para pedido factual claramente classificado.
# Negacao, acao e duvida nao buscam e nao gravam cache.
_ACAO_VERBO = re.compile(
    r"\b(liga|desliga|acende|apaga|abre|fecha|toca|pausa|retoma|manda|"
    r"envia|posta|deleta|guarda|anota|lembra|marca|coloca|tira|aumenta|"
    r"diminui)\b")
_DUVIDA = re.compile(
    r"\b(acho que|talvez|nao sei|sera que|duvido|nao tenho certeza)\b")
_FACTUAL = re.compile(
    r"\b(quanto custa|quanto ta|quanto esta|quanto e|preco|valor|"
    r"cotacao|onde (tem|vende|comprar|fica|encontro)|pesquis\w*|busca\w*|"
    r"procura\w*|qual (o|a|e)|quando|quem|noticia|clima|temperatura|"
    r"vai chover|horario|endereco|telefone)\b")


def pedido_factual(texto, lexico=None):
    """Frase e pedido factual claro? (sem negacao, acao nem duvida)"""
    n = _norm(texto)
    if len(n) < 4 or _negada(texto):
        return False
    if _ACAO_VERBO.search(n) or _DUVIDA.search(n):
        return False
    return bool(_FACTUAL.search(n))


def _url_do_achado(achados):
    m = re.search(r"FONTE\s*:\s*(\S+)", str(achados or ""), re.I)
    return m.group(1).strip(" .,;") if m else ""


def dados_de_busca(texto, achados, lexico=None, fonte="", url=""):
    """Sentido do achado web. Confianca 0,0: busca nao classifica."""
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    n = _norm(texto)
    lugares = [x for x in (lex.get("lugar") or [])
               if re.search(r"\b" + re.escape(_norm(x)) + r"\b", n)]
    compra = re.search(r"\b(preco|valor|quanto custa|onde compra|onde tem"
                       r"|mais barat\w*|parcel\w*|juros|loja|or\w*amento)\b", n)
    intencao = "pesquisa_local" if (compra and lugares) else "busca"
    ent = {"consulta": str(texto or "")[:160], "fonte_factual": True,
           "fonte": str(fonte or "busca web")[:120],
           "url": str(url or "")[:200],
           "proveniencia": "answer_only"}
    if lugares:
        ent["lugar"] = lugares[0].title()
    # Nada de 0,86 inventado: a busca nao mede intencao. Quem chama
    # entrega a resposta pronta e nao aplica a politica de confianca.
    return {"intencao": intencao, "confianca": 0.0, "entidades": ent,
            "ambiguidades": [], "texto_corrigido": n,
            "proveniencia": "answer_only"}


def resposta_busca(dados, achados, fonte="busca web"):
    """Resposta curta e falavel da queda para busca. Sem inventar.

    Sempre cita a fonte: o rotulo recebido ou, se for generico, a URL
    que veio no proprio achado (FONTE: ...).
    """
    resumo = _cortar(achados, 240)
    if len(_norm(resumo)) < 20:
        return ""
    rotulo = (fonte or "").strip()
    if not rotulo or rotulo.lower() == "busca web":
        rotulo = _url_do_achado(achados) or rotulo or "busca web"
    return "Pesquisei, Danilo: %s Fonte: %s." % (resumo, rotulo)


def interpretar(texto, contexto="", lexico=None, llm=None, reservas=None,
                memoria=None, canal="telegram", principal="danilo",
                aprender_em=None, agora=None, provedores=None, buscar=None,
                usar_roteador=True):
    """Cadeia: B2 -> rota rapida local -> NVIDIA -> reserva -> busca -> honesto.

    A rota rapida (zeus_roteador_natural) resolve intencao conhecida sem
    LLM quando o score e a margem sobre a 2a leitura sao claros. Na
    duvida, segue para a LLM com schema validado. Devolve {ok, fonte,
    dados, achados, resposta, erros}. Nunca levanta excecao.
    """
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    n = _norm(texto)
    if not n:
        return {"ok": False, "fonte": "", "dados": None, "erros": ["frase vazia"]}
    achado = reusar(memoria, texto, agora, principal=principal,
                    canal=canal)
    if achado:
        return {"ok": True, "fonte": "b2", "dados": achado, "erros": []}
    # v89: rota rapida local, sem LLM, com top-2 real (queue = margem).
    # Provedores explicitos (provedores=[...]) sao teste/cadeia forcada:
    # a rota fica desligada para medir a cadeia pura.
    if usar_roteador and provedores is None and _rotar_detalhado is not None:
        try:
            res_rota = _rotar_detalhado(texto, lex)
        except Exception:
            res_rota = None
        if isinstance(res_rota, dict) and isinstance(res_rota.get("dados"), dict):
            rota = res_rota["dados"]
            ok_r, _er = validar_saida(rota, lex)
            if ok_r:
                return {"ok": True, "fonte": "roteador_rapido",
                        "dados": rota, "erros": [],
                        "roteador": res_rota.get("diag") or {},
                        "sem_llm": True}
    mensagens = montar_prompt(texto, contexto, lex)
    erros = []
    for nome, fn in cadeia(llm=llm, provedores=provedores,
                           reservas=reservas, lexico=lex):
        try:
            r = fn(mensagens)
        except Exception as e:
            erros.append("%s falhou: %s" % (nome, type(e).__name__))
            continue
        dados = None
        if isinstance(r, dict):
            if r.get("ok") and isinstance(r.get("dados"), dict):
                dados = r["dados"]
            elif "intencao" in r:
                dados = r
        ok, e = validar_saida(dados, lex)
        if ok:
            saiu = {"ok": True, "fonte": nome, "dados": dados, "erros": erros}
            if aprender_em is not None:
                try:
                    legivel = exemplo_legivel(texto, dados, canal, principal,
                                              agora)
                    legivel["chave"] = _chave_exemplo(texto)
                    antes = bytes_legivel(legivel)
                    cands = _candidatos_b2(aprender_em, texto, principal,
                                           canal, agora)
                    if aprender(aprender_em, texto, dados, canal=canal,
                                principal=principal, agora=agora,
                                candidatos=cands):
                        saiu["aprendeu"] = True
                        saiu["bytes"] = {"legivel": antes,
                                         "compacto": bytes_registro(compactar(legivel))}
                except Exception:
                    pass
            return saiu
        erros.append("%s: %s" % (nome, "; ".join(e[:2]) or "saida invalida"))
    # c) nenhuma LLM respondeu: busca na web SO se o pedido for
    # factual claro. Negacao, acao e duvida nao buscam nem gravam.
    if buscar is not None and pedido_factual(texto, lex):
        consulta = str(texto or "").strip()[:160]
        recente = cache_busca_ler(memoria, consulta, agora)
        if recente:
            url = _url_do_achado(recente["achados"])
            dados = dados_de_busca(texto, recente["achados"], lex,
                                   recente.get("fonte"), url)
            return {"ok": True, "fonte": "busca_cache", "dados": dados,
                    "achados": recente["achados"], "erros": erros,
                    "answer_only": True, "proveniencia": "answer_only",
                    "resposta": resposta_busca(dados, recente["achados"],
                                               recente.get("fonte"))}
        try:
            r = buscar(consulta)
        except Exception as e:
            erros.append("busca falhou: %s" % type(e).__name__)
            r = None
        achados, fonte = (r if isinstance(r, tuple) else (r, "busca web"))
        if achados:
            if memoria is not None:
                try:
                    cache_busca_salvar(memoria, consulta, achados, fonte,
                                       agora)
                except Exception:
                    pass
            url = _url_do_achado(achados)
            dados = dados_de_busca(texto, achados, lex, fonte, url)
            return {"ok": True, "fonte": "busca", "dados": dados,
                    "achados": str(achados), "erros": erros,
                    "answer_only": True, "proveniencia": "answer_only",
                    "resposta": resposta_busca(dados, achados, fonte)}
        erros.append("busca sem achado util")
    return {"ok": False, "fonte": "", "dados": None, "erros": erros}


# ------------------------------------------------------------------
# Politica de confianca + forma de falar
# ------------------------------------------------------------------

_ROTULO_APARELHO = {
    "camera": "ver a camera", "luz": "acender a luz",
    "ventilador": "ligar o ventilador",
    "ar condicionado": "mexer no ar condicionado",
    "televisao": "mexer na televisao", "tv": "mexer na televisao",
    "som": "mexer no som", "roteador": "mexer no roteador",
    "internet": "ver a internet", "portao": "abrir o portao",
}

_ROTULO_INTENCAO = {
    "clima": "ver o clima", "noticia": "buscar noticia",
    "trade": "ver o trade", "spotify": "mexer no Spotify",
    "tiktok": "ver teu video", "github": "mexer no GitHub",
    "google": "ver email ou agenda", "slack": "mandar no Slack",
    "hora": "ver a hora", "identidade": "falar de quem eu sou",
    "busca": "pesquisar isso", "memoria_salvar": "guardar isso",
    "memoria_listar": "mostrar o que eu guardei",
    "lembrete": "marcar esse lembrete",
    "pesquisa_local": "pesquisar esse preco",
    "conversa": "conversar sobre isso",
    "pausar_trade": "pausar as entradas do robo",
    "retomar_trade": "voltar as entradas do robo",
}


def _rotulo(dados):
    """Frase curta do que o pedido faz, em portugues falado."""
    dados = dados if isinstance(dados, dict) else {}
    intencao = str(dados.get("intencao") or "conversa")
    ent = dados.get("entidades") if isinstance(dados.get("entidades"), dict) else {}
    aparelho = _norm(ent.get("aparelho") or "")
    comodo = _norm(ent.get("comodo") or "")
    if aparelho and aparelho in _ROTULO_APARELHO:
        texto = _ROTULO_APARELHO[aparelho]
        return texto + (" da " + comodo if comodo else "")
    if intencao == "pesquisa_local":
        produto = str(ent.get("produto") or ent.get("objeto") or "").strip()
        lugar = str(ent.get("lugar") or "").strip()
        if produto:
            return "pesquisar preco de %s%s" % (
                produto, (" em " + lugar) if lugar else "")
    return _ROTULO_INTENCAO.get(intencao, "fazer isso")


def frase_confirmacao(dados):
    """Confirmacao curta e falavel, uma pergunta so."""
    return "Voce quis %s, Danilo?" % _rotulo(dados)


def frase_pergunta(dados):
    """UMA pergunta com 2 ou 3 opcoes, sem menu numerado."""
    dados = dados if isinstance(dados, dict) else {}
    opcoes = [str(x).strip() for x in (dados.get("ambiguidades") or [])
              if str(x).strip()][:3]
    if len(opcoes) < 2:
        opcoes = ["o que a gente falou agora", "outra coisa"]
    if len(opcoes) == 2:
        escolha = "%s ou %s" % (opcoes[0], opcoes[1])
    else:
        escolha = "%s, %s ou %s" % (opcoes[0], opcoes[1], opcoes[2])
    return "Danilo, isso e sobre %s?" % escolha


def decidir(dados):
    """Politica: executa, confirma ou pergunta. Sempre com frase."""
    dados = dados if isinstance(dados, dict) else {}
    intencao = str(dados.get("intencao") or "clarificacao")
    try:
        conf = float(dados.get("confianca") or 0)
    except Exception:
        conf = 0.0
    if intencao in SENSIVEIS:
        return {"acao": "confirmar", "frase": frase_confirmacao(dados),
                "motivo": "acao sensivel"}
    if intencao == "clarificacao" or conf < 0.5:
        return {"acao": "perguntar", "frase": frase_pergunta(dados),
                "motivo": "confianca baixa"}
    if conf >= 0.85:
        return {"acao": "executar", "frase": "", "motivo": "confianca alta"}
    return {"acao": "confirmar", "frase": frase_confirmacao(dados),
            "motivo": "confianca media"}


def reserva_texto(fn):
    """Adapta uma funcao LLM(prompt)->texto como provedor de reserva."""
    def _chamar(mensagens):
        prompt = "\n\n".join(str(m.get("content") or "")
                            for m in (mensagens or []))
        bruto = fn(prompt)
        dados = _json_da_resposta(bruto)
        if not isinstance(dados, dict):
            return {"ok": False, "dados": None, "erro": "json invalido"}
        return {"ok": True, "dados": dados, "erro": ""}
    return _chamar


def sem_llm():
    """Resposta honesta quando nenhum cerebro respondeu. Sem menu."""
    return "Nao consegui pensar nisso agora, tenta de novo em instantes."


def leitura_ou_escrita(intencao):
    if intencao in LEITURA:
        return "leitura"
    if intencao in ESCRITA_EXPLICITA:
        return "escrita"
    return "acao"
