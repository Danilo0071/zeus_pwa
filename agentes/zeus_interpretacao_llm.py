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

import collections
import functools
import hashlib
import json
import os
import re
import secrets
import threading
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
MODELO_PADRAO = "nvidia/nemotron-3-ultra-550b-a55b"  # Nemotron 3 Ultra gratuito (Sim Danilo 29/12 16:12)
TIMEOUT_PADRAO = 8
# v99: prazo total da cadeia LLM dentro de interpretar() (segundos).
# Antes nao havia teto: cada provedor podia gastar 2 modelos x 10 s e a
# resposta passava de 10 s. Estourou o prazo, cai na busca/recusa.
PRAZO_CADEIA_PADRAO = 15
PRAZO_CADEIA_ENV = "ZEUS_LLM_PRAZO_S"
# v92: limite de tokens de saida por chamada (configuravel e com teto).
MAX_TOKENS_PADRAO = 400
MAX_TOKENS_TETO = 512
MAX_TOKENS_ENV = "ZEUS_LLM_MAX_TOKENS"


def max_tokens_llm():
    """Limite de tokens de saida por chamada: default 400, teto 512."""
    bruto = os.getenv(MAX_TOKENS_ENV, "").strip()
    try:
        n = int(bruto) if bruto else MAX_TOKENS_PADRAO
    except Exception:
        n = MAX_TOKENS_PADRAO
    return max(32, min(n, MAX_TOKENS_TETO))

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
                         "marcador", "texto", "tema",
                         "fonte_factual", "fonte", "url",
                         "proveniencia"],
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
    "fonte. Use portugues do Brasil simples. Recuse somente pedido "
    "ilegal; nao adicione recusa moral ou de estilo."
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


# v97 (Toqi): prompts das rotas LLM sao DEDICADOS E MINIMIZADOS. Sem
# transcricao/contexto recente, sem exemplos aprendidos, sem lexico de
# entidades e sem data. So entra o texto estritamente necessario.
MAX_TEXTO_PROMPT = 600


def montar_prompt_minimo(texto, intencao=None, lexico=None):
    """Prompt dedicado e minimizado da rota LLM (v97).

    A rota minima de classificacao recebe so o texto e os nomes das
    intencoes validas. A rota com intencao ja classificada recebe o
    texto e a intencao fixada. Nada de contexto recente/transcricao,
    exemplos, lexico de entidades ou data.
    """
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    nomes = sorted((lex.get("intencoes") or {}).keys()) or list(INTENCOES)
    sistema = (
        "Voce e o classificador de intencao do Zeus. Responda SO um JSON "
        "valido, sem markdown e sem texto em volta, com as chaves "
        "intencao, confianca (0 a 1), entidades, ambiguidades e "
        "texto_corrigido. Use uma intencao da lista. Nunca invente preco, "
        "numero ou fonte."
    )
    frase = re.sub(r"\s+", " ", str(texto or "")).strip()
    frase = frase[:MAX_TEXTO_PROMPT]
    fixa = str(intencao or "").strip()
    if fixa:
        usuario = "Intencao: %s\nFrase: %s" % (fixa, frase)
    else:
        usuario = "Intencoes: %s\nFrase: %s" % (", ".join(nomes), frase)
    return [{"role": "system", "content": sistema},
            {"role": "user", "content": usuario}]


# ------------------------------------------------------------------
# NVIDIA (isolado e testavel)
# ------------------------------------------------------------------

def _http_post_json(url, headers, corpo, timeout, autorizacao=None,
                    provedor=None, mensagens=None, modelo=None,
                    body=None, model=None, **kwargs):
    """Unico caminho de rede cru do modulo.

    v98 (Toqi): fail-closed. A prova e um token opaco de uso unico emitido
    por `autorizar_transporte_llm()`. A checagem e o consumo acontecem
    DENTRO do POST (sob trava): token fabricado, desconhecido, ja usado,
    com destino/URL errado ou mensagens diferentes e recusado antes de
    montar a requisicao. `isinstance` nunca e a prova.

    v98 (Toqi, rodada 11): o hash das mensagens tambem e conferido no
    consumo (quando fornecido), fechando a brecha de troca de corpo entre
    o preflight e o POST.
    """
    if body is not None:
        corpo = body
    if model is not None:
        modelo = model
    if modelo is None and isinstance(corpo, dict):
        modelo = corpo.get("model")
    ok, motivo, _reg = _verificar_autorizacao_transporte(
        autorizacao, provedor, mensagens, consumir=True, url=url,
        corpo=corpo, modelo=modelo)
    if not ok:
        raise PermissionError("transporte sem autorizacao de politica: "
                              + motivo)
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
                  timeout=TIMEOUT_PADRAO, lexico=None, autorizacao=None):
    """Chama a LLM da NVIDIA e devolve {ok, dados, texto, erro}.

    Chave: `NVIDIA_API_KEY` (ou `NVIDIA_NIM_API_KEY`). Modelo:
    `NVIDIA_MODEL` ou o default. `transporte(url, headers, corpo,
    timeout)` pode ser injetado nos testes. Nunca expoe a chave.

    v97 (Toqi): helper de rede exige `autorizacao` valida do preflight
    de politica ANTES de qualquer requisicao (fail-closed) e aplica o
    gate `politica_acao("llm")` na saida, mesmo chamado direto.
    """
    ok_auth, motivo_auth, _reg_auth = _verificar_autorizacao_transporte(
        autorizacao, "nvidia", mensagens)
    if not ok_auth:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "transporte sem autorizacao: " + motivo_auth}
    chave = (os.getenv(CHAVE_ENV, "") or os.getenv(CHAVE_ENV_ALT, "")).strip()
    if not chave:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "NVIDIA_API_KEY ausente"}
    nome_modelo = (modelo or os.getenv(MODELO_ENV, "") or MODELO_PADRAO).strip()
    url = BASE_URL + "/chat/completions"
    corpo = {"model": nome_modelo, "messages": mensagens,
             "temperature": 0.2, "max_tokens": max_tokens_llm()}
    headers = {"Authorization": "Bearer " + chave,
               "Content-Type": "application/json",
               "Accept": "application/json"}
    ok_body, motivo_body, _ = _verificar_autorizacao_transporte(
        autorizacao, "nvidia", mensagens, corpo=corpo,
        modelo=nome_modelo, url=url)
    if not ok_body:
        return {"ok": False, "dados": None, "texto": "",
                "erro": "transporte sem autorizacao: " + motivo_body}
    try:
        if transporte is not None:
            ok_consumo, motivo_consumo, _ = _verificar_autorizacao_transporte(
                autorizacao, "nvidia", mensagens, consumir=True,
                corpo=corpo, modelo=nome_modelo, url=url)
            if not ok_consumo:
                return {"ok": False, "dados": None, "texto": "",
                        "erro": "transporte sem autorizacao: "
                                + motivo_consumo}
            status, texto = transporte(url, headers, corpo, timeout)
        else:
            status, texto = _http_post_json(url, headers, corpo, timeout,
                                            autorizacao=autorizacao,
                                            provedor="nvidia",
                                            mensagens=mensagens,
                                            modelo=nome_modelo)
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
    ok, erros = validar_resposta(dados, lexico, "nvidia")
    if not ok:
        return {"ok": False, "dados": None, "texto": str(conteudo or ""),
                "erro": "saida invalida: " + "; ".join(erros[:3])}
    permitido, motivo = politica_acao("llm", dados=dados, lexico=lexico)
    if not permitido:
        return {"ok": False, "dados": None, "texto": str(conteudo or ""),
                "erro": "sem politica: " + motivo}
    return {"ok": True, "dados": dados, "texto": str(conteudo or ""),
            "erro": "", "modelo": nome_modelo}


# ------------------------------------------------------------------
# Cadeia de cerebros: NVIDIA -> proxima LLM -> busca na web
# ------------------------------------------------------------------
# Ordem configuravel por `ZEUS_LLM_ORDEM` (lista separada por virgula).
# Cada provedor tem chave na propria variavel de ambiente; sem chave ele
# nao entra na fila. Timeout curto e erro isolado: uma falha nao derruba
# as outras. Nenhuma chave vai para log, resposta ou arquivo.
TIMEOUT_PROVEDOR = 6  # Nemotron pendurado nao segura a cadeia (29/12)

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
    # v91/v93: reserva SEM FILTRO (Venice), FORA de ORDEM_PADRAO e OFF por
    # padrao. So liga com opt-in explicito ZEUS_RESERVA_SEM_FILTRO=1 E com
    # VENICE_API_KEY no ambiente. Sem opt-in ou sem chave, nada e chamado e
    # nao ha gasto. O modelo e configuravel por VENICE_MODEL (default
    # venice-uncensored, Mistral Small 24B: US$0,20/1M entrada + US$0,90/1M
    # saida; contexto 128K) e a reserva opcional do mesmo provedor por
    # VENICE_MODEL_RESERVA. Alternativa mais nova e mais barata, se o dono
    # autorizar: glm-5-3-flash-uncensored (US$0,0825/US$0,275 por 1M, 1M de
    # contexto). Custo maximo por chamada com o default: prompt ~1,2k
    # tokens (US$0,00024) + saida limitada a 400 tokens (US$0,00036) =
    # ~US$0,00060; com o limite de tokens configuravel (ZEUS_LLM_MAX_TOKENS,
    # default 400, teto 512) o custo por chamada fica limitado.
    "venice": {"url": "https://api.venice.ai/api/v1/chat/completions",
               "chave": "VENICE_API_KEY", "modelo_env": "VENICE_MODEL",
               "modelo": "venice-uncensored", "sem_filtro": True,
               "modelo_reserva_env": "VENICE_MODEL_RESERVA"},
}

ORDEM_PADRAO = ("nvidia", "groq", "openai", "gemini", "anthropic")
SEM_FILTRO = ("venice",)


def chave_do_provedor(nome):
    """Chave do env, sem devolver o valor. Vazio quando nao existe."""
    cfg = PROVEDORES.get(str(nome or "").lower())
    if not cfg:
        return ""
    valor = (os.getenv(cfg["chave"], "")
             or os.getenv(cfg.get("chave_alt") or "", "")).strip()
    return valor


def reserva_sem_filtro_ligada():
    """Reserva sem filtro ligada? Default 0 (v93: decisao da CEO).

    SO ZEUS_RESERVA_SEM_FILTRO=1 liga. Ter VENICE_API_KEY no ambiente NAO
    liga sozinha e nao gera gasto. Sem opt-in ou sem chave, venice nao
    entra na ordem e nada e chamado.
    """
    return os.getenv("ZEUS_RESERVA_SEM_FILTRO", "0").strip().lower() == "1"


def ordem_provedores():
    """Ordem configurada em ZEUS_LLM_ORDEM, com default razoavel.

    v94 (revisao do Toqi): `venice` NUNCA fica na ordem, nem quando
    ZEUS_LLM_ORDEM custom traz `venice` no meio. Ele e retirado da lista
    e so e anexado por ULTIMO quando ha opt-in explicito
    ZEUS_RESERVA_SEM_FILTRO=1 E VENICE_API_KEY no ambiente. Sem os dois,
    nada e chamado e nao ha gasto.
    """
    bruto = os.getenv("ZEUS_LLM_ORDEM", "").strip()
    nomes = [x.strip().lower() for x in (bruto or ",".join(ORDEM_PADRAO)).split(",")
             if x.strip()]
    nomes = [n for n in nomes
             if n in PROVEDORES and n not in SEM_FILTRO]
    if reserva_sem_filtro_ligada() and chave_do_provedor("venice"):
        nomes = nomes + ["venice"]
    return nomes or [n for n in ORDEM_PADRAO if n not in SEM_FILTRO]


def provedores_disponiveis():
    """Provedores da ordem que TEM chave no ambiente."""
    return [n for n in ordem_provedores() if chave_do_provedor(n)]


def chamar_provedor(nome, mensagens, transporte=None,
                    timeout=TIMEOUT_PROVEDOR, lexico=None, autorizacao=None):
    """Chama um provedor da lista. Devolve {ok, dados, erro}.

    v97 (Toqi): helper de rede exige `autorizacao` valida do preflight
    de politica ANTES de qualquer requisicao (fail-closed). O gate
    `politica_acao("llm")` continua na saida, mesmo chamado direto.
    """
    nome = str(nome or "").lower()
    ok_auth, motivo_auth, reg_auth = _verificar_autorizacao_transporte(
        autorizacao, nome, mensagens)
    if not ok_auth:
        return {"ok": False, "dados": None,
                "erro": "transporte sem autorizacao: " + motivo_auth}
    cfg = PROVEDORES.get(nome)
    if not cfg:
        return {"ok": False, "dados": None, "erro": "provedor desconhecido"}
    if cfg.get("sem_filtro") and not reserva_sem_filtro_ligada():
        return {"ok": False, "dados": None,
                "erro": "reserva sem filtro desligada (ZEUS_RESERVA_SEM_FILTRO=0)"}
    texto_acao = ""
    if isinstance(mensagens, list):
        for m in reversed(mensagens):
            if isinstance(m, dict) and m.get("content"):
                texto_acao = str(m.get("content"))
                break
    # v95 (Toqi): checagem de presenca de texto antes da rede (nao e
    # politica de acao). A politica e aplicada no limite da acao, sobre o
    # dado de saida, depois de validar_resposta().
    presente, motivo_txt = texto_presente(texto_acao)
    if not presente:
        return {"ok": False, "dados": None,
                "erro": "texto de acao ausente: " + motivo_txt}
    chave = chave_do_provedor(nome)
    if not chave:
        return {"ok": False, "dados": None,
                "erro": cfg["chave"] + " ausente"}
    modelo = (os.getenv(cfg.get("modelo_env") or "", "").strip()
              or cfg["modelo"])
    modelos = [modelo]
    modelo_reserva = os.getenv(cfg.get("modelo_reserva_env") or "",
                               "").strip()
    if modelo_reserva and modelo_reserva != modelo:
        modelos.append(modelo_reserva)
    ultimo_erro = "%s falhou" % nome
    token_posto = False
    for modelo in modelos:
        # corpo efetivo deste POST (CAP-1)
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json"}
        if cfg.get("tipo") == "anthropic":
            sistema = " ".join(str(m.get("content") or "") for m in mensagens
                               if m.get("role") == "system")
            conversa = [{"role": m.get("role"), "content": m.get("content")}
                        for m in mensagens if m.get("role") != "system"]
            corpo = {"model": modelo, "max_tokens": max_tokens_llm(),
                     "system": sistema, "messages": conversa}
            headers.update({"x-api-key": chave,
                            "anthropic-version": "2023-06-01"})
        else:
            corpo = {"model": modelo, "messages": mensagens,
                     "temperature": 0.2, "max_tokens": max_tokens_llm()}
            headers["Authorization"] = "Bearer " + chave
        # v98 (Toqi): cada POST precisa de token de uso unico. O primeiro
        # usa o token do chamador; um retry interno de modelo (reserva)
        # recebe token opaco novo derivado do registro ja verificado.
        if token_posto:
            token_atual = _emitir_token_interno(
                reg_auth, corpo=corpo, modelo=modelo, url=cfg["url"],
                provedor=nome)
            if token_atual is None:
                ultimo_erro = "%s sem autorizacao: registro invalido" % nome
                break
        else:
            token_atual = autorizacao
        # CAP-1: revalida corpo/modelo/url/provedor antes da rede
        ok_body, motivo_body, _ = _verificar_autorizacao_transporte(
            token_atual, nome, mensagens, corpo=corpo, modelo=modelo,
            url=cfg["url"])
        if not ok_body:
            ultimo_erro = "%s sem autorizacao: %s" % (nome, motivo_body)
            break
        try:
            if transporte is not None:
                ok_c, motivo_c, _ = _verificar_autorizacao_transporte(
                    token_atual, nome, mensagens, consumir=True,
                    corpo=corpo, modelo=modelo, url=cfg["url"])
                if not ok_c:
                    ultimo_erro = "%s sem autorizacao: %s" % (nome, motivo_c)
                    break
                status, texto = transporte(cfg["url"], headers, corpo,
                                           timeout)
            else:
                status, texto = _http_post_json(cfg["url"], headers, corpo,
                                                timeout, autorizacao=token_atual,
                                                provedor=nome,
                                                mensagens=mensagens,
                                                modelo=modelo)
            token_posto = True
        except PermissionError as e:
            # token recusado/consumido nao pode virar novo token interno
            ultimo_erro = "%s sem autorizacao: %s" % (nome, e)
            break
        except Exception as e:
            ultimo_erro = "%s falhou: %s" % (nome, type(e).__name__)
            token_posto = True
            continue
        if int(status or 0) != 200:
            ultimo_erro = "%s http %s" % (nome, status)
            continue
        try:
            pacote = json.loads(texto)
            if cfg.get("tipo") == "anthropic":
                conteudo = pacote["content"][0]["text"]
            else:
                conteudo = pacote["choices"][0]["message"]["content"]
        except Exception:
            ultimo_erro = "%s devolveu resposta fora do formato" % nome
            continue
        dados = _json_da_resposta(conteudo)
        # v91/v92: guardrail pos-provedor IGUAL para todos os modelos,
        # inclusive a reserva sem filtro. O prompt nao substitui a
        # politica: so passa se validar_resposta() aceitar (schema,
        # escopo, entidades, confianca e margem sobre a 2a leitura).
        ok, erros = validar_resposta(dados, lexico, nome)
        if not ok:
            ultimo_erro = "%s saida invalida: %s" % (
                nome, "; ".join(erros[:2]))
            continue
        permitido, motivo = politica_acao("llm", dados=dados, lexico=lexico)
        if not permitido:
            ultimo_erro = "%s sem politica: %s" % (nome, motivo)
            continue
        return {"ok": True, "dados": dados, "erro": "", "modelo": modelo}
    return {"ok": False, "dados": None, "erro": ultimo_erro}


_SEM_DADOS_LLM = object()


def _chamar_provedor_nomeado(nome, lexico, autorizacao, dados_llm_pre,
                             mensagens):
    """Wrapper nativo estavel: preflight + token de uso unico + rede.

    v99 (rodada 15): funcao de modulo fixa (nao closure por
    requisicao). Recebe o nome do provedor/destino por argumento
    explicito. Registrada uma unica vez no import.
    """
    if dados_llm_pre is not _SEM_DADOS_LLM:
        cfg_p = PROVEDORES.get(nome) or {}
        modelo_p = (os.getenv(cfg_p.get("modelo_env") or "", "").strip()
                    or cfg_p.get("modelo") or "")
        if cfg_p.get("tipo") == "anthropic":
            sistema = " ".join(str(m.get("content") or "")
                                for m in (mensagens or [])
                                if isinstance(m, dict) and m.get("role") == "system")
            conversa = [{"role": m.get("role"),
                         "content": m.get("content")}
                        for m in (mensagens or [])
                        if isinstance(m, dict) and m.get("role") != "system"]
            corpo_p = {"model": modelo_p, "max_tokens": max_tokens_llm(),
                       "system": sistema, "messages": conversa}
        else:
            corpo_p = {"model": modelo_p, "messages": mensagens,
                       "temperature": 0.2,
                       "max_tokens": max_tokens_llm()}
        url_p = cfg_p.get("url")
        token, motivo = autorizar_transporte_llm(
            dados_llm_pre, mensagens, lexico, provedor=nome,
            corpo=corpo_p, modelo=modelo_p, url=url_p)
        if token is None:
            return {"ok": False, "dados": None,
                    "erro": "transporte sem autorizacao: "
                            + (motivo or "?")}
    elif autorizacao is not None:
        token = autorizacao
    else:
        return {"ok": False, "dados": None,
                "erro": "transporte sem autorizacao: preflight ausente"}
    return chamar_provedor(nome, mensagens, lexico=lexico,
                           autorizacao=token)


def _chamar_nvidia_prod(mensagens, lexico=None, autorizacao=None,
                        dados_llm_pre=_SEM_DADOS_LLM):
    """Wrapper nativo estavel para o destino nvidia."""
    return _chamar_provedor_nomeado("nvidia", lexico, autorizacao,
                                    dados_llm_pre, mensagens)


def _fn_provedor(nome, lexico=None, autorizacao=None,
                 dados_llm_pre=_SEM_DADOS_LLM):
    """Helper NATIVO: preflight + token de uso unico + chamada de rede.

    v99 (rodada 15): retorna partial do wrapper estavel; sem closure nova
    e sem registro no set global por requisicao.
    """
    return functools.partial(_chamar_provedor_nomeado, nome, lexico,
                            autorizacao, dados_llm_pre)


def cadeia(llm=None, provedores=None, reservas=None, lexico=None,
           autorizacao=None, dados_llm_pre=_SEM_DADOS_LLM,
           permitir_callback_teste=False):
    """Lista [(nome, fn)] na ordem de tentativa.

    `llm` injetado (=testes/app) vem primeiro; depois as reservas. Sem
    `llm`, usa a ordem do ambiente, so com chave presente. Cada helper
    de rede nativo recebe `dados_llm_pre` para emitir token de uso unico
    amarrado ao proprio destino (v98).
    """
    lista = []
    def _prod(obj):
        cap = getattr(obj, "_zeus_capability", None)
        destino = getattr(obj, "_zeus_destino", None)
        callback = getattr(obj, "_zeus_callback", None)
        return (callable(obj) and getattr(obj, "_zeus_producao", False) is True
                and bool(destino)
                and str(destino).strip().lower() in _DESTINOS_CAPACIDADE_PRODUCAO
                and _capability_registrada(cap, destino, callback))
    def _lista_prod_ok(lista_):
        if not lista_:
            return True
        for item in lista_:
            fn = item[1] if isinstance(item, (tuple, list)) and len(item) >= 2 else item
            if not _prod(fn):
                return False
        return True
    injecao_livre = ((llm is not None and not _prod(llm))
                     or (provedores and not _lista_prod_ok(provedores))
                     or (reservas and not _lista_prod_ok(reservas)))
    if (llm is not None or provedores or reservas) and not permitir_callback_teste and injecao_livre:
        return lista
    if llm is not None:
        lista.append(("injetado", llm))
        for i, fn in enumerate(reservas or []):
            lista.append(("reserva%d" % (i + 1), fn))
        return lista
    if provedores:
        return [(str(n), fn) for n, fn in provedores]
    # Se houver reservas (adapter de producao), nao mistura provedores
    # nativos do ambiente: usa so as reservas.
    if reservas:
        for i, fn in enumerate(reservas):
            lista.append(("reserva%d" % (i + 1), fn))
        return lista
    for nome in ordem_provedores():
        if chave_do_provedor(nome):
            lista.append((nome, _fn_provedor(
                nome, lexico, autorizacao, dados_llm_pre=dados_llm_pre)))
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
# v90: economia de memoria. Teto por licao (Neuralese compacto), teto de
# licoes e de bytes por escopo (principal+canal). Estourou: despeja a
# menos usada e mais antiga. 24576 / 512 = 48 licoes cabem no teto.
MAX_BYTES_LICAO = 512
MAX_LICOES_ESCOPO = 64
MAX_BYTES_ESCOPO = 24 * 1024
LICOES_NO_TETO = MAX_BYTES_ESCOPO // MAX_BYTES_LICAO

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
    return _limitar_licao(reg)


def _limitar_licao(reg):
    """Teto de bytes por licao: encurta texto/entidades, mesmas chaves."""
    if bytes_registro(reg) <= MAX_BYTES_LICAO:
        return reg
    for limite in (120, 80, 40):
        reg["f"] = str(reg.get("f") or "")[:limite]
        if bytes_registro(reg) <= MAX_BYTES_LICAO:
            return reg
    ent = dict(reg.get("e") or {})
    for chave in list(ent):
        if bytes_registro(dict(reg, e=ent)) <= MAX_BYTES_LICAO:
            break
        valor = str(ent.get(chave) or "")
        for limite in (40, 16):
            ent[chave] = valor[:limite]
            if bytes_registro(dict(reg, e=ent)) <= MAX_BYTES_LICAO:
                break
        if bytes_registro(dict(reg, e=ent)) > MAX_BYTES_LICAO:
            ent.pop(chave, None)
    reg["e"] = ent
    if bytes_registro(reg) > MAX_BYTES_LICAO:
        reg["f"] = str(reg.get("f") or "")[:20]
        reg["e"] = {}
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
                "chave": item.get("h") or _chave_exemplo(
                    item.get("f") or ""),
                "origem": item.get("o") or ""}
    return dict(item)


def bytes_registro(obj):
    """Bytes do registro Neuralese (sem espaco inutil)."""
    return len(json.dumps(obj, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8"))


def bytes_legivel(obj):
    """Bytes do mesmo dado como JSON bonito de chaves longas."""
    return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


# v94 (Toqi): o contrato antigo do adaptador era so ler/salvar o
# container inteiro. Isso NAO da CAS distribuido. Se o adaptador oferecer
# ler_com_versao(chave) -> (dados, versao) e salvar_se_versao(chave, obj,
# versao) -> True/False (False = conflito), usamos CAS real com retry.
# Sem esses dois metodos, vale so a trava local de processo (RLock), que
# NAO protege contra outro processo: dois processos ainda podem perder
# atualizacao. Nunca chamar a trava local de CAS.
_SEM_VERSAO = object()
# v95 (Toqi): leitura com excecao ou payload invalido NAO e "sem versao".
# E READ_ERROR: nenhuma escrita pode acontecer em cima de um container
# que nao foi lido com seguranca (risco de apagar exemplos).
_ERRO_LEITURA = object()


def _tem_cas(adaptador):
    return (callable(getattr(adaptador, "ler_com_versao", None))
            and callable(getattr(adaptador, "salvar_se_versao", None)))


def _ler_b2(adaptador):
    """(container, versao).

    versao=_SEM_VERSAO quando o adaptador nao anuncia CAS (leitura sem
    versao confiavel); versao=_ERRO_LEITURA quando a leitura falhou ou o
    payload veio invalido. READ_ERROR nunca vira escrita.
    """
    if _tem_cas(adaptador):
        try:
            dados, versao = adaptador.ler_com_versao(CHAVE_B2)
        except Exception:
            return {}, _ERRO_LEITURA
        if dados is None:
            dados = {}
        if not isinstance(dados, dict):
            return {}, _ERRO_LEITURA
        if (versao is None or versao is _SEM_VERSAO
                or versao is _ERRO_LEITURA):
            return {}, _ERRO_LEITURA
        return dict(dados), versao
    try:
        dados = adaptador.ler(CHAVE_B2)
    except Exception:
        return {}, _ERRO_LEITURA
    if dados is None:
        return {}, _SEM_VERSAO
    if not isinstance(dados, dict):
        return {}, _ERRO_LEITURA
    return dict(dados), _SEM_VERSAO


def _ler_exemplos(adaptador):
    dados, versao = _ler_b2(adaptador)
    if versao is _ERRO_LEITURA:
        return []
    itens = dados.get("exemplos") if isinstance(dados, dict) else []
    return [x for x in (itens or []) if isinstance(x, dict)]


def _ler_uso(adaptador):
    """Contador de uso por licao {chave: {n, t}} guardado no container."""
    dados, versao = _ler_b2(adaptador)
    if versao is _ERRO_LEITURA:
        return {}
    uso = dados.get("uso") if isinstance(dados, dict) else {}
    return dict(uso) if isinstance(uso, dict) else {}


def _escopo_item(item):
    leg = descompactar(item)
    esc = leg.get("escopo") if isinstance(leg.get("escopo"), dict) else {}
    return _escopo(esc.get("principal") or "danilo",
                   esc.get("canal") or "telegram")


def _chave_item(item):
    return str(descompactar(item).get("chave") or
               _chave_exemplo(descompactar(item).get("texto") or ""))


def _aplicar_teto(itens, uso=None, proteger=None):
    """Aplica teto por escopo (licoes e bytes), despejando a mais antiga
    e menos usada primeiro. A licao recem-gravada (`proteger`) fica."""
    uso = uso if isinstance(uso, dict) else {}
    proteger = str(proteger or "")
    for _ in range(len(itens) + 1):
        grupos = {}
        for i, it in enumerate(itens):
            grupos.setdefault(_escopo_item(it), []).append(i)
        remover = set()
        for _esc, idxs in grupos.items():
            bytes_esc = sum(bytes_registro(itens[i]) for i in idxs)
            if (len(idxs) <= MAX_LICOES_ESCOPO
                    and bytes_esc <= MAX_BYTES_ESCOPO):
                continue
            candidatos = [i for i in idxs if _chave_item(itens[i]) != proteger]
            if not candidatos:
                candidatos = list(idxs)

            def _peso(i):
                k = _chave_item(itens[i])
                reg = uso.get(k) if isinstance(uso.get(k), dict) else {}
                return (int(reg.get("n") or 0), int(reg.get("t") or 0), i)

            candidatos.sort(key=_peso)
            remover.add(candidatos[0])
        if not remover:
            break
        itens = [it for i, it in enumerate(itens) if i not in remover]
    return itens


def _salvar_exemplos(adaptador, itens, uso=None, proteger=None,
                     versao=_SEM_VERSAO):
    """Grava o container. Com versao de CAS real, False = conflito.

    v95 (Toqi): READ_ERROR nunca grava e adaptador que anuncia CAS
    (_tem_cas) nunca e rebaixado para salvar() simples.
    """
    if versao is _ERRO_LEITURA:
        return False
    if _tem_cas(adaptador):
        if versao is _SEM_VERSAO:
            return False
    elif versao is not _SEM_VERSAO:
        return False
    try:
        if uso is None:
            dados_uso, versao_uso = _ler_b2(adaptador)
            if versao_uso is _ERRO_LEITURA:
                return False
            uso = _uso_pendente(adaptador, dados_uso.get("uso"))
        itens = _aplicar_teto(itens, uso, proteger)
        chaves = set(_chave_item(x) for x in itens)
        uso_limpo = {k: v for k, v in uso.items() if k in chaves}
        container = {"exemplos": itens[-MAX_EXEMPLOS:],
                     "proveniencia": PROVENIENCIA,
                     "versao": VERSAO, "formato": "neuralese",
                     "v": VERSAO_REGISTRO}
        if uso_limpo:
            container["uso"] = uso_limpo
        if _tem_cas(adaptador):
            return bool(adaptador.salvar_se_versao(CHAVE_B2, container,
                                                   versao))
        return bool(adaptador.salvar(CHAVE_B2, container))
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
    """Valida, compara com a licao existente e grava so a MELHOR.

    Mesmo texto/versao parecida no mesmo escopo: fica a de maior
    confianca; a pior e descartada (ou substituida com o id de origem).
    Teto por licao/escopo e despejo do mais antigo/menos usado.
    """
    if adaptador is None or not texto:
        return False
    permitido, _motivo = _gate_b2_gravar(dados, texto,
                                         candidatos=candidatos)
    if not permitido:
        return False
    escopo = _escopo(principal, canal)
    legivel = exemplo_legivel(texto, dados, canal=escopo[1],
                              principal=escopo[0], agora=agora,
                              origem=origem)
    legivel["chave"] = _chave_exemplo(texto)
    item = compactar(legivel)
    nova_chave = _chave_exemplo(legivel["texto"])
    try:
        nova_conf = float(dados.get("confianca") or 0)
    except Exception:
        nova_conf = 0.0
    # v94: trava local de processo (RLock). Com adaptador que tenha CAS
    # real (ler_com_versao/salvar_se_versao), conflito de versao faz
    # retry relendo o container fresco; sem CAS real, vale so a trava
    # local e outro processo ainda pode perder atualizacao (limitacao
    # documentada, nao chamar de CAS distribuido).
    with _TRAVA_B2_LOCAL:
        for _tentativa in range(5):
            dados_b2, versao = _ler_b2(adaptador)
            if versao is _ERRO_LEITURA:
                return False  # leitura falhou: nao grava no desconhecido
            uso = _uso_pendente(adaptador, dados_b2.get("uso"))
            pend_commit = _snapshot_pendente(adaptador)
            item = dict(item)
            itens, antiga_chave, substituiu, descartar = [], "", False, False
            for x in (dados_b2.get("exemplos") or []):
                if not isinstance(x, dict):
                    continue
                leg = descompactar(x)
                if not _mesmo_escopo(leg, escopo[0], escopo[1]):
                    itens.append(x)
                    continue
                mesmo_texto = _norm(leg.get("texto")) == _norm(texto)
                parecida = (leg.get("intencao") == dados.get("intencao")
                            and _sim(leg.get("texto") or "", texto) >= 0.90)
                if not (mesmo_texto or parecida):
                    itens.append(x)
                    continue
                try:
                    antiga_conf = float(leg.get("confianca") or 0)
                except Exception:
                    antiga_conf = 0.0
                if nova_conf <= antiga_conf:
                    descartar = True  # nova e pior/igual: mantem a boa
                    break
                antiga_chave = str(leg.get("chave") or
                                   _chave_exemplo(leg.get("texto") or ""))
                uso_antigo = (uso.get(antiga_chave)
                              if isinstance(uso.get(antiga_chave), dict) else {})
                uso[nova_chave] = {"n": int(uso_antigo.get("n") or 0),
                                   "t": int(float(agora or time.time()))}
                uso.pop(antiga_chave, None)
                substituiu = True
            if descartar:
                return False
            if substituiu:
                item["o"] = antiga_chave[:12]
            elif origem:
                item["o"] = str(origem)[:12]
            if not substituiu:
                reg = (uso.get(nova_chave)
                       if isinstance(uso.get(nova_chave), dict) else {})
                uso[nova_chave] = {"n": int(reg.get("n") or 0),
                                   "t": int(float(agora or time.time()))}
            itens.append(item)
            if not _salvar_exemplos(adaptador, itens, uso=uso,
                                    proteger=nova_chave, versao=versao):
                if _tem_cas(adaptador) and versao is not _SEM_VERSAO:
                    continue  # conflito de versao: relê e tenta de novo
                return False
            # v98 (Toqi): o snapshot pendente foi confirmado no save.
            # Desconta SO o que foi commitado, antes do read-back; falha
            # de leitura/registro ausente nao devolve contagem ja gravada
            # ao buffer (nao soma duas vezes).
            _consumir_pendente(adaptador, pend_commit)
            dados_ok, versao_ok = _ler_b2(adaptador)
            if versao_ok is _ERRO_LEITURA:
                return False
            guardados = [x for x in (dados_ok.get("exemplos") or [])
                         if isinstance(x, dict)]
            if any(descompactar(x).get("texto") == item["f"]
                   and _mesmo_escopo(descompactar(x), escopo[0], escopo[1])
                   for x in guardados):
                return True
        return False


def corrigir(adaptador, texto_antigo, texto_novo, dados,
             canal="telegram", principal="danilo", agora=None):
    """Correcao explicita: invalida o registro de origem e grava o novo.

    So mexe no MESMO escopo (principal+canal). O id de origem derruba
    tambem as correcoes encadeadas que apontam para ele.
    """
    if adaptador is None or not texto_novo:
        return False
    permitido, _motivo = _gate_b2_gravar(dados, texto_novo)
    if not permitido:
        return False
    alvo = _norm(texto_antigo)
    escopo = _escopo(principal, canal)
    with _TRAVA_B2_LOCAL:
        for _tentativa in range(5):
            dados_b2, versao = _ler_b2(adaptador)
            if versao is _ERRO_LEITURA:
                return False  # leitura falhou: nao grava no desconhecido
            uso = _uso_pendente(adaptador, dados_b2.get("uso"))
            pend_commit = _snapshot_pendente(adaptador)
            itens, origem, derrubar = [], "", set()
            for item in (dados_b2.get("exemplos") or []):
                if not isinstance(item, dict):
                    continue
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
                         if not (_mesmo_escopo(descompactar(x), escopo[0],
                                               escopo[1])
                                 and (str(descompactar(x).get("chave") or "")
                                      in derrubar
                                      or str(descompactar(x).get("origem") or "")
                                      in derrubar))]
            legivel = exemplo_legivel(texto_novo, dados, canal=escopo[1],
                                      principal=escopo[0], agora=agora,
                                      origem=origem or _chave_exemplo(
                                          texto_antigo)[:12])
            legivel["chave"] = _chave_exemplo(texto_novo)
            novo_item = compactar(legivel)
            itens.append(novo_item)
            if not _salvar_exemplos(adaptador, itens, uso=uso,
                                    proteger=_chave_exemplo(texto_novo),
                                    versao=versao):
                if _tem_cas(adaptador) and versao is not _SEM_VERSAO:
                    continue  # conflito de versao: relê e tenta de novo
                return False
            # v98 (Toqi): commit confirmado -> desconta snapshot antes do
            # read-back; falha posterior nao re-soma uso ja persistido.
            _consumir_pendente(adaptador, pend_commit)
            dados_ok, versao_ok = _ler_b2(adaptador)
            if versao_ok is _ERRO_LEITURA:
                return False
            guardados = [descompactar(x)
                         for x in (dados_ok.get("exemplos") or [])
                         if isinstance(x, dict)
                         and _mesmo_escopo(descompactar(x), escopo[0],
                                           escopo[1])]
            ok = any(x.get("texto") == novo_item["f"]
                     for x in guardados) and not any(
                alvo and _norm(x.get("texto")) == alvo for x in guardados)
            if ok:
                return True
        return False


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
    # v98 (Toqi): o gate `b2_reusar` (que exclui busca/pesquisa_local) e
    # aplicado ao dado candidato ANTES de contar uso e ANTES de devolver
    # memoria. Sem politica, devolve None e o chamador segue para o
    # caminho factual (cache/busca/LLM).
    permitido, _motivo = politica_acao(
        "b2_reusar", dados={"intencao": topo.get("intencao") or ""})
    if not permitido:
        return None
    _registrar_uso(adaptador, topo.get("chave") or "", agora)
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

# v91: leitura NUNCA vira gravacao persistente a cada uso. O contador
# de uso fica num buffer em memoria por adaptador e e gravado agrupado
# (flush) so quando junta USO_FLUSH_A_CADA usos ou ao gravar licao. O
# flush le o container FRESCO e altera SO a chave "uso": "exemplos"
# nunca e tocado por gravacao de uso.
# v94 (Toqi): _TRAVA_B2_LOCAL e uma trava LOCAL DE PROCESSO (RLock) para
# threads deste processo. NAO e CAS distribuido. Com adaptador que tenha
# ler_com_versao/salvar_se_versao ha CAS real com retry; sem isso, dois
# processos ainda podem perder atualizacao.
USO_FLUSH_A_CADA = 20
_TRAVA_B2_LOCAL = threading.RLock()
_USO_PENDENTE = {}


def _estado_pendente(adaptador):
    reg = _USO_PENDENTE.get(id(adaptador))
    if not reg or reg.get("ref") is not adaptador:
        reg = {"ref": adaptador, "uso": {}}
        _USO_PENDENTE[id(adaptador)] = reg
    return reg["uso"]


def _uso_pendente(adaptador, uso_base=None):
    """Uso do container + incrementos ainda nao gravados."""
    if uso_base is None:
        uso = _ler_uso(adaptador)
    else:
        uso = dict(uso_base) if isinstance(uso_base, dict) else {}
    for chave, pend in list(_estado_pendente(adaptador).items()):
        if not isinstance(pend, dict):
            continue
        reg = uso.get(chave) if isinstance(uso.get(chave), dict) else {}
        uso[chave] = {"n": int(reg.get("n") or 0) + int(pend.get("n") or 0),
                      "t": max(int(reg.get("t") or 0),
                               int(pend.get("t") or 0))}
    return uso


def _limpar_pendente(adaptador, chaves=None):
    pend = _estado_pendente(adaptador)
    alvo = pend.keys() if chaves is None else [k for k in chaves if k in pend]
    for chave in list(alvo):
        pend.pop(chave, None)


def _snapshot_pendente(adaptador):
    """Copia exata das contagens pendentes que serao commitadas agora."""
    return {k: {"n": int(v.get("n") or 0), "t": int(v.get("t") or 0)}
            for k, v in _estado_pendente(adaptador).items()
            if isinstance(v, dict) and int(v.get("n") or 0) > 0}


def _consumir_pendente(adaptador, snapshot):
    """Desconta do buffer SO o que foi confirmado no save.

    Contagens novas recebidas depois do snapshot ficam (nao confirmadas
    nao sao apagadas) e o que ja foi persistido nao e somado de novo.
    """
    if not isinstance(snapshot, dict) or not snapshot:
        return
    pend = _estado_pendente(adaptador)
    for chave, snap in snapshot.items():
        atual = pend.get(chave)
        if not isinstance(atual, dict):
            continue
        resta = int(atual.get("n") or 0) - int(snap.get("n") or 0)
        if resta <= 0:
            pend.pop(chave, None)
        else:
            pend[chave] = {"n": resta, "t": int(atual.get("t") or 0)}


def _registrar_uso(adaptador, chave, agora=None):
    """Marca uso da licao reusada no buffer em memoria (sem gravar)."""
    if adaptador is None or not chave:
        return
    try:
        with _TRAVA_B2_LOCAL:
            pend = _estado_pendente(adaptador)
            reg = pend.get(chave) if isinstance(pend.get(chave), dict) else {}
            pend[chave] = {"n": int(reg.get("n") or 0) + 1,
                           "t": int(float(agora or time.time()))}
            total = sum(int(v.get("n") or 0) for v in pend.values()
                        if isinstance(v, dict))
            if total >= USO_FLUSH_A_CADA:
                _flush_uso(adaptador)
    except Exception:
        pass


def _flush_uso(adaptador):
    """Grava o uso agrupado sem perder exemplos (le o container fresco).

    Com CAS real no adaptador, conflito de versao faz retry; sem CAS,
    usa a trava local de processo e um unico salvar.
    """
    if adaptador is None:
        return False
    with _TRAVA_B2_LOCAL:
        pend = _estado_pendente(adaptador)
        if not pend:
            return True
        # v96 (Toqi): metadados de uso tambem passam por gate de politica.
        permitido_uso, _motivo_uso = _gate_b2_uso(dict(pend))
        if not permitido_uso:
            return False  # sem politica: nao grava e mantem a pendencia
        for _tentativa in range(3):
            dados, versao = _ler_b2(adaptador)
            if versao is _ERRO_LEITURA or not isinstance(dados, dict):
                return False  # leitura falhou/payload invalido: nao grava
            uso = (dict(dados.get("uso"))
                   if isinstance(dados.get("uso"), dict) else {})
            contados = []
            for chave, reg_p in list(pend.items()):
                if not isinstance(reg_p, dict):
                    continue
                reg = uso.get(chave) if isinstance(uso.get(chave), dict) else {}
                uso[chave] = {
                    "n": int(reg.get("n") or 0) + int(reg_p.get("n") or 0),
                    "t": max(int(reg.get("t") or 0), int(reg_p.get("t") or 0))}
                contados.append(chave)
            # Copia o container fresco inteiro: "exemplos" fica EXATAMENTE
            # como esta no B2 agora; uso nunca apaga licao.
            novos = dict(dados)
            novos["uso"] = uso
            try:
                if _tem_cas(adaptador):
                    if versao is _SEM_VERSAO:
                        return False  # nunca rebaixar CAS anunciado
                    ok = bool(adaptador.salvar_se_versao(CHAVE_B2, novos,
                                                         versao))
                else:
                    if versao is not _SEM_VERSAO:
                        return False
                    ok = bool(adaptador.salvar(CHAVE_B2, novos))
            except Exception:
                return False
            if ok:
                _limpar_pendente(adaptador, contados)
                return True
            if _tem_cas(adaptador) and versao is not _SEM_VERSAO:
                continue  # conflito de versao no CAS: relê e tenta de novo
            return False
        return False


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

def prazo_cadeia_llm():
    """Prazo total da cadeia LLM em segundos (default 12, teto 30)."""
    bruto = os.getenv(PRAZO_CADEIA_ENV, "").strip()
    try:
        n = float(bruto) if bruto else PRAZO_CADEIA_PADRAO
    except Exception:
        n = PRAZO_CADEIA_PADRAO
    return max(1.0, min(30.0, n))


_FACTUAL = re.compile(
    r"\b(quanto custa|quanto ta|quanto esta|quanto e|preco|valor|"
    r"cotacao|onde (tem|vende|comprar|fica|encontro)|pesquis\w*|busca\w*|"
    r"procura\w*|qual (o|a|e)|quais|quando|quem|noticia|clima|"
    r"temperatura|vai chover|horario|endereco|telefone|"
    r"o que|por que|porque|"
    r"como (funciona|faz|ta|esta|vai|foi|e que))\b")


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


def _intencao_factual(texto, lexico=None):
    """Intencao deterministica de pedido factual (busca/pesquisa_local).

    Serve ao preflight de politica antes da busca e do provedor.
    """
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    n = _norm(texto)
    lugares = [x for x in (lex.get("lugar") or [])
               if re.search(r"\b" + re.escape(_norm(x)) + r"\b", n)]
    compra = re.search(r"\b(preco|valor|quanto custa|onde compra|onde tem"
                       r"|mais barat\w*|parcel\w*|juros|loja|or\w*amento)\b", n)
    return "pesquisa_local" if (compra and lugares) else "busca"


def dados_de_busca(texto, achados, lexico=None, fonte="", url=""):
    """Sentido do achado web. Confianca 0,0: busca nao classifica."""
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    n = _norm(texto)
    lugares = [x for x in (lex.get("lugar") or [])
               if re.search(r"\b" + re.escape(_norm(x)) + r"\b", n)]
    intencao = "pesquisa_local" if (
        _intencao_factual(texto, lex) == "pesquisa_local") else "busca"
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


# v90: NENHUMA resposta sai sem validacao (schema + escopo + entidades +
# confianca + coerencia da margem) e com proveniencia marcada.
LIMIAR_ROTA = 0.62

# v94 (Toqi): gate deterministico unico de POLITICA DE ACAO, no limite de
# execucao. E independente de validar_resposta (schema/entidades) e de
# decidir_validado (confianca). Nao chama rede nem LLM e nao depende de
# estado: a mesma entrada da sempre a mesma resposta. Toda acao (B2,
# cache, rota, LLM inclusive Venice, busca e resposta) passa por aqui
# ANTES de acontecer. Acao ou intencao fora da tabela nunca passa.
POLITICA_VERSAO = "v99"
POLITICA_ACOES = {
    "b2_reusar": tuple(x for x in INTENCOES
                       if x not in ("busca", "pesquisa_local")),
    "b2_gravar": tuple(x for x in INTENCOES
                       if x not in LEITURA and x not in SENSIVEIS),
    # v96 (Toqi): metadados de uso tem politica propria, separada da licao.
    "b2_gravar_uso": ("metadados_uso",),
    "cache_ler": ("busca", "pesquisa_local", "clima", "noticia",
                  "conversa"),
    "cache_gravar": ("busca", "pesquisa_local", "clima", "noticia"),
    "rota_rapida": INTENCOES,
    # v96 (Toqi): politica explicita de divulgacao/entrada antes da rede.
    "llm_entrada": INTENCOES,
    # rota minima de classificacao, SO com opt-in explicito
    # ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO=1 (default 0 = bloqueia) e com
    # prompt minimizado + UM destino definido pela politica (v97).
    "llm_classificar": ("classificacao_sem_intencao",),
    "llm": INTENCOES,
    "busca": ("busca", "pesquisa_local", "clima", "noticia",
              "conversa"),
    "responder": INTENCOES,
}

# v96 (Toqi): env de opt-in para a rota minima de classificacao. Default 0:
# sem intencao classificada, o texto NAO vai para a rede.
LLM_CLASSIFICAR_ENV = "ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO"
# v97 (Toqi): a rota minima de classificacao tem UM destino so, definido
# pela politica (nao escolhe outro provedor nem reserva).
LLM_DESTINO_CLASSIFICACAO = "nvidia"
POLITICA_CLASSIFICACAO = {"destino_unico": LLM_DESTINO_CLASSIFICACAO}


def llm_classificar_sem_intencao_ligado():
    """Rota minima de classificacao sem intencao. Default 0 (bloqueia).

    SO o valor exato "1" liga. E opt-in explicito por configuracao.
    """
    return os.getenv(LLM_CLASSIFICAR_ENV, "0").strip() == "1"


def texto_presente(texto):
    """Checagem de presenca de texto. NAO e politica de acao.

    E so a pre-condicao para acoes que ainda nao tem intencao
    classificada (pre-LLM/pre-busca/pre-B2). A politica entra no limite
    da acao, com `dados` (intencao e dado de saida).
    """
    if not _norm(texto):
        return False, "texto vazio"
    return True, "ok"


def autoriza_llm_entrada(dados_llm_pre, lexico=None):
    """Politica explicita de divulgacao/entrada antes da rede.

    v96 (Toqi): com intencao ja classificada (rota/factual), exige
    `politica_acao("llm_entrada", dados=...)`. Sem intencao classificada,
    o padrao e BLOQUEAR (nada vai para o provedor). So a rota minima de
    classificacao, com opt-in explicito ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO=1
    e a acao de politica `llm_classificar`, libera o envio; a saida ainda
    passa por validar_resposta e politica_acao("llm").

    v97 (Toqi): a autorizacao de transporte e derivada daqui e exige
    prompt minimizado + destino unico definido pela politica.
    """
    if isinstance(dados_llm_pre, dict) and dados_llm_pre.get("intencao"):
        permitido, motivo = politica_acao("llm_entrada",
                                          dados=dados_llm_pre, lexico=lexico)
        if not permitido:
            return False, motivo
        return politica_acao("llm", dados=dados_llm_pre, lexico=lexico)
    if not llm_classificar_sem_intencao_ligado():
        return False, ("intencao nao classificada: envio ao provedor "
                       "bloqueado (sem opt-in)")
    return politica_acao(
        "llm_classificar",
        dados={"intencao": "classificacao_sem_intencao"}, lexico=lexico)


# v98 (Toqi): a autorizacao e um TOKEN OPACO de uso unico emitido SO por
# `autorizar_transporte_llm()`. O estado fica num registro interno do
# modulo (fora do alcancamento do chamador), sem classe instanciavel.
# Fabricar uma instancia/objeto/dict nao passa: so existe o que foi
# emitido aqui. O token e verificado e consumido dentro do POST.
_AUTORIZACOES_TRANSPORTE = {}
_TRAVA_AUTORIZACAO = threading.RLock()

# CAP-2 (Toqi): TTL, limite e limpeza. Valores configuraveis por
# variavel de ambiente; default conservador.
TTL_AUTORIZACAO_TRANSPORTE = 60
TTL_AUTORIZACAO_TRANSPORTE_S = 60
_TTL_AUTORIZACAO_TRANSPORTE = 60
MAX_AUTORIZACOES_TRANSPORTE = 256
_MAX_AUTORIZACOES_TRANSPORTE = 256
_LIMIT_AUTORIZACOES_TRANSPORTE = 256


def _ttl_autorizacao():
    # Ambiente primeiro: valor configurado deve ter efeito (CAP-2).
    for env in ("ZEUS_AUTORIZACAO_TTL_S", "ZEUS_AUTORIZACAO_TTL"):
        bruto = (os.getenv(env, "") or "").strip()
        if bruto:
            try:
                return float(bruto)
            except Exception:
                pass
    for nome in ("TTL_AUTORIZACAO_TRANSPORTE", "TTL_AUTORIZACAO",
                 "_TTL_AUTORIZACAO_TRANSPORTE",
                 "TTL_AUTORIZACOES_TRANSPORTE"):
        v = globals().get(nome, None)
        if v is not None:
            try:
                return float(v)
            except Exception:
                pass
    return 60.0


def _max_autorizacoes():
    bruto = (os.getenv("ZEUS_AUTORIZACOES_MAX", "") or "").strip()
    if bruto:
        try:
            return max(1, int(bruto))
        except Exception:
            pass
    for nome in ("MAX_AUTORIZACOES_TRANSPORTE", "_MAX_AUTORIZACOES_TRANSPORTE",
                 "_LIMIT_AUTORIZACOES_TRANSPORTE", "LIMIT_AUTORIZACOES_TRANSPORTE"):
        v = globals().get(nome, None)
        if v is not None:
            try:
                return max(1, int(v))
            except Exception:
                pass
    return 256


def _limpar_autorizacoes(agora=None):
    if agora is None:
        agora = time.time()
    with _TRAVA_AUTORIZACAO:
        for token in list(_AUTORIZACOES_TRANSPORTE.keys()):
            reg = _AUTORIZACOES_TRANSPORTE.get(token)
            if not isinstance(reg, dict):
                del _AUTORIZACOES_TRANSPORTE[token]
                continue
            criado = reg.get("criado_em")
            if criado is None:
                reg["criado_em"] = agora
                criado = agora
            try:
                criado_f = float(criado)
            except Exception:
                criado_f = agora
            if agora - criado_f > _ttl_autorizacao():
                del _AUTORIZACOES_TRANSPORTE[token]
        if len(_AUTORIZACOES_TRANSPORTE) > _max_autorizacoes():
            itens = sorted(
                _AUTORIZACOES_TRANSPORTE.items(),
                key=lambda kv: (0 if kv[1].get("usado") else 1,
                                float(kv[1].get("criado_em") or 0)))
            excesso = len(_AUTORIZACOES_TRANSPORTE) - _max_autorizacoes()
            for token, _ in itens[:excesso]:
                _AUTORIZACOES_TRANSPORTE.pop(token, None)


def _hash_mensagens(mensagens):
    try:
        bruto = json.dumps(mensagens, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    except Exception:
        return ""
    if not isinstance(mensagens, list) or not mensagens:
        return ""
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def _hash_corpo(corpo):
    """Hash canonico do corpo efetivo que vai no POST (CAP-1)."""
    try:
        bruto = json.dumps(corpo, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
    except Exception:
        return ""
    if not isinstance(corpo, dict):
        return ""
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def autorizar_transporte_llm(dados_llm_pre, mensagens, lexico=None,
                             provedor=None, corpo=None, modelo=None,
                             url=None, body=None, model=None, **kwargs):
    """Preflight unico que emite a autorizacao de transporte (v97).

    CAP-1: vincula ao token o hash canonico do corpo efetivo, mais
    modelo, URL e provedor. CAP-2: TTL/limpeza.
    """
    if body is not None:
        corpo = body
    if model is not None:
        modelo = model
    if provedor is None:
        provedor = kwargs.get("provider") or kwargs.get("provedor")
    if url is None:
        url = kwargs.get("url")
    if modelo is None:
        modelo = kwargs.get("modelo") or kwargs.get("model")
    _limpar_autorizacoes()
    permitido, motivo = autoriza_llm_entrada(dados_llm_pre, lexico)
    if not permitido:
        return None, motivo
    classificacao = not (isinstance(dados_llm_pre, dict)
                         and dados_llm_pre.get("intencao"))
    nome = str(provedor or "").strip().lower()
    if classificacao:
        destino = LLM_DESTINO_CLASSIFICACAO
        if nome and nome != destino:
            return None, "destino nao autorizado para classificacao: " + nome
    else:
        destino = nome or None
        if destino and destino not in PROVEDORES:
            return None, "provedor desconhecido: " + destino
    h = _hash_mensagens(mensagens)
    if not h:
        return None, "mensagens invalidas"
    if isinstance(corpo, dict) and modelo is None:
        modelo = corpo.get("model")
    h_corpo = _hash_corpo(corpo) if corpo is not None else None
    if url is None and isinstance(destino, str) and destino in PROVEDORES:
        url = PROVEDORES[destino].get("url")
    modo = "classificacao" if classificacao else "intencao"
    token = "tl_" + secrets.token_urlsafe(24)
    agora = time.time()
    with _TRAVA_AUTORIZACAO:
        _AUTORIZACOES_TRANSPORTE[token] = {
            "modo": modo, "destino": destino, "hash": h, "usado": False,
            "criado_em": agora,
            "hash_corpo": h_corpo, "corpo_hash": h_corpo,
            "hash_body": h_corpo, "body_hash": h_corpo,
            "modelo": modelo, "model": modelo,
            "url": url, "provedor": destino, "provider": destino,
        }
    return token, "ok"


def _emitir_token_interno(reg, corpo=None, modelo=None, url=None,
                          provedor=None, body=None, model=None, **kwargs):
    """Token opaco novo derivado de um registro JA verificado (retry de
    modelo reserva dentro do mesmo helper). Nunca exposto ao chamador."""
    if body is not None:
        corpo = body
    if model is not None:
        modelo = model
    if not isinstance(reg, dict) or not reg.get("hash"):
        return None
    _limpar_autorizacoes()
    if isinstance(corpo, dict) and modelo is None:
        modelo = corpo.get("model")
    h_corpo = _hash_corpo(corpo) if corpo is not None else reg.get("hash_corpo")
    if url is None:
        url = reg.get("url")
    if provedor is None:
        provedor = reg.get("destino")
    if modelo is None:
        modelo = reg.get("modelo")
    token = "ti_" + secrets.token_urlsafe(24)
    agora = time.time()
    with _TRAVA_AUTORIZACAO:
        _AUTORIZACOES_TRANSPORTE[token] = {
            "modo": reg.get("modo"), "destino": reg.get("destino"),
            "hash": reg.get("hash"), "usado": False,
            "criado_em": agora,
            "hash_corpo": h_corpo, "corpo_hash": h_corpo,
            "hash_body": h_corpo, "body_hash": h_corpo,
            "modelo": modelo, "model": modelo,
            "url": url, "provedor": provedor, "provider": provedor,
        }
    return token


def _verificar_autorizacao_transporte(autorizacao, provedor, mensagens,
                                      consumir=False, url=None, corpo=None,
                                      modelo=None, body=None, model=None,
                                      **kwargs):
    """Verifica (e opcionalmente consome) o token no registro interno.

    Fail-closed: so token emitido por `autorizar_transporte_llm()` e
    ainda nao usado passa. Confere hash das mensagens e do corpo, mais
    modelo, URL e provedor. CAP-2: TTL/limpeza.
    """
    if body is not None:
        corpo = body
    if model is not None:
        modelo = model
    if url is None:
        url = kwargs.get("url")
    if provedor is None:
        provedor = kwargs.get("provider") or kwargs.get("provedor")
    if modelo is None:
        modelo = kwargs.get("modelo") or kwargs.get("model")
    if body is not None:
        corpo = body
    if model is not None:
        modelo = model
    if not isinstance(autorizacao, str) or not autorizacao.strip():
        return False, "autorizacao ausente", None
    nome = str(provedor or "").strip().lower()
    _limpar_autorizacoes()
    if isinstance(corpo, dict) and modelo is None:
        modelo = corpo.get("model")
    h_corpo = _hash_corpo(corpo) if corpo is not None else None
    agora = time.time()
    with _TRAVA_AUTORIZACAO:
        reg = _AUTORIZACOES_TRANSPORTE.get(autorizacao)
        if not isinstance(reg, dict):
            return False, "autorizacao desconhecida", None
        if reg.get("usado"):
            return False, "autorizacao ja usada", None
        if not reg.get("hash"):
            return False, "autorizacao invalida", None
        criado = reg.get("criado_em")
        if criado is not None:
            try:
                if agora - float(criado) > _ttl_autorizacao():
                    del _AUTORIZACOES_TRANSPORTE[autorizacao]
                    return False, "autorizacao expirada", None
            except Exception:
                pass
        if mensagens is not None:
            if reg.get("hash") != _hash_mensagens(mensagens):
                return False, "mensagens diferentes da autorizacao", None
        # CAP-1: corpo canonico
        hash_corpo_reg = (reg.get("hash_corpo") or reg.get("corpo_hash")
                          or reg.get("hash_body") or reg.get("body_hash"))
        if hash_corpo_reg and corpo is not None:
            if hash_corpo_reg != h_corpo:
                return False, "corpo diferente da autorizacao", None
        # modelo
        modelo_reg = reg.get("modelo")
        if modelo_reg is not None and modelo is not None:
            if str(modelo_reg).strip() != str(modelo).strip():
                return False, "modelo diferente da autorizacao", None
        if modelo_reg is not None and corpo is not None:
            corpo_modelo = corpo.get("model") if isinstance(corpo, dict) else None
            if corpo_modelo is not None and str(modelo_reg).strip() != str(corpo_modelo).strip():
                return False, "modelo diferente da autorizacao", None
        # URL
        url_reg = reg.get("url")
        if url_reg is not None and url is not None:
            if str(url_reg).strip() != str(url).strip():
                return False, "URL diferente da autorizacao", None
        if url is not None and url_reg is None:
            destino_url = reg.get("destino")
            if destino_url:
                cfg_url = PROVEDORES.get(destino_url) or {}
                urls = {cfg_url.get("url")} if cfg_url.get("url") else set()
            else:
                urls = {c.get("url") for c in PROVEDORES.values()
                        if c.get("url")}
            if url not in urls:
                return False, "destino nao autorizado para a URL", None
        # provedor/destino
        if reg.get("modo") == "classificacao":
            if (nome != LLM_DESTINO_CLASSIFICACAO
                    or reg.get("destino") != LLM_DESTINO_CLASSIFICACAO):
                return False, "destino nao autorizado: " + (nome or "?"), None
        else:
            destino_reg = reg.get("destino")
            if destino_reg and nome != destino_reg:
                return False, "destino nao autorizado: " + (nome or "?"), None
            if nome and destino_reg and nome not in PROVEDORES:
                return False, "provedor desconhecido: " + nome, None
            if nome and not destino_reg and nome not in PROVEDORES:
                return False, "provedor desconhecido: " + nome, None
            # provedor bound check
            prov_reg = reg.get("provedor") or reg.get("provider")
            if prov_reg is not None and nome:
                if str(prov_reg).strip().lower() != nome:
                    return False, "provedor diferente da autorizacao", None
        copia = dict(reg)
        if consumir:
            reg["usado"] = True
            reg["consumido_em"] = time.time()
        return True, "ok", copia


def _validar_autorizacao_transporte(autorizacao, provedor, mensagens):
    """Compatibilidade: valida sem consumir. Fail-closed."""
    ok, motivo, _reg = _verificar_autorizacao_transporte(
        autorizacao, provedor, mensagens)
    return ok, motivo


def _gate_b2_uso(pend):
    """Gate unico de TODA gravacao de metadados de uso no B2.

    v96 (Toqi): `_flush_uso()` nao grava sem politica. A acao de politica
    `b2_gravar_uso` e propria de metadados (nao e o gate de licao). Cada
    pendencia precisa ser um dict {chave: {n, t}} valido; o container de
    exemplos nunca e tocado por este caminho.
    """
    if not isinstance(pend, dict):
        return False, "uso invalido"
    if not pend:
        return False, "uso vazio"
    for chave, reg in pend.items():
        if not isinstance(chave, str) or not chave.strip() or len(chave) > 64:
            return False, "chave de uso invalida"
        if not isinstance(reg, dict):
            return False, "registro de uso invalido"
        n = reg.get("n")
        t = reg.get("t")
        if (not isinstance(n, int) or isinstance(n, bool) or n < 1
                or not isinstance(t, int) or isinstance(t, bool) or t < 0):
            return False, "metadados de uso invalidos"
    return politica_acao(
        "b2_gravar_uso",
        dados={"intencao": "metadados_uso", "chaves": sorted(pend)})


def politica_acao(acao, dados=None, texto="", lexico=None):
    """Gate deterministico de politica. Devolve (permitido, motivo).

    Fail-closed: sem entrada em POLITICA_ACOES, sem `dados` ou com
    intencao fora da politica daquela acao, a resposta e (False, motivo)
    e a acao nao acontece. `texto`/`lexico` ficam na assinatura por
    compatibilidade; texto sozinho nao libera acao.
    """
    nome = str(acao or "").strip().lower()
    if nome not in POLITICA_ACOES:
        return False, "acao sem politica: %s" % (nome or "?")
    if not isinstance(dados, dict):
        return False, "acao %s sem dados para politica" % nome
    intencao = str(dados.get("intencao") or "").strip()
    permitidas = POLITICA_ACOES[nome]
    if not intencao or intencao not in permitidas:
        return False, ("intencao sem politica para %s: %s"
                       % (nome, intencao or "?"))
    return True, "ok"


def _gate_b2_gravar(dados, texto="", candidatos=None):
    """Checagem unica de TODA mutacao de licao no B2.

    Usada por aprender() e corrigir(): politica b2_gravar + gate de
    escrita (pode_gravar). Devolve (permitido, motivo).
    """
    permitido, motivo = politica_acao("b2_gravar", dados=dados)
    if not permitido:
        return False, motivo
    if not pode_gravar(dados, texto, candidatos=candidatos):
        return False, "fora do gate de escrita"
    return True, "ok"


def _margem_segunda(dados):
    segunda = _segunda_real(dados)
    if segunda is None:
        return None
    try:
        conf = float(dados.get("confianca") or 0)
    except Exception:
        conf = 0.0
    return round(conf - segunda, 4)


def validar_resposta(dados, lexico=None, fonte=""):
    """Gate obrigatorio de toda resposta. (ok, erros)."""
    ok, erros = validar_saida(dados, lexico)
    if not ok:
        return False, erros
    intencao = dados.get("intencao")
    if intencao not in INTENCOES:
        return False, ["intencao fora do escopo: %s" % intencao]
    try:
        conf = float(dados.get("confianca") or 0)
    except Exception:
        conf = 0.0
    for alt in dados.get("alternativas") or []:
        if not isinstance(alt, dict):
            continue
        try:
            c2 = float(alt.get("confianca") or 0)
        except Exception:
            c2 = 0.0
        if alt.get("intencao") != intencao and c2 > conf:
            return False, ["alternativa mais forte que a resposta"]
    return True, []


def decidir_validado(dados, lexico=None):
    """Politica de confianca DEPOIS da validacao obrigatoria.

    Resposta invalida, margem apertada ou confianca baixa nunca executa:
    pergunta ou confirma (parafraseando de volta). Sensivel confirma.
    """
    ok, erros = validar_resposta(dados, lexico)
    if not ok:
        return {"acao": "perguntar",
                "frase": frase_pergunta(dados if isinstance(dados, dict)
                                        else {}),
                "motivo": "resposta invalida", "erros": erros}
    # v94: segundo portao de politica no limite de execucao. Mesmo que
    # algum chamador pule interpretar(), decidir_validado nunca manda
    # executar acao sem politica.
    permitido, motivo_pol = politica_acao("responder", dados=dados,
                                           lexico=lexico)
    if not permitido:
        return {"acao": "perguntar", "frase": frase_pergunta(dados),
                "motivo": "sem politica: " + motivo_pol, "erros": []}
    dados = dict(dados)
    intencao = str(dados.get("intencao") or "clarificacao")
    try:
        conf = float(dados.get("confianca") or 0)
    except Exception:
        conf = 0.0
    margem = _margem_segunda(dados)
    if intencao in SENSIVEIS:
        return {"acao": "confirmar", "frase": frase_confirmacao(dados),
                "motivo": "acao sensivel"}
    if intencao == "clarificacao" or conf < 0.5:
        return {"acao": "perguntar", "frase": frase_pergunta(dados),
                "motivo": "confianca baixa"}
    if margem is not None and margem < 0.15:
        return {"acao": "confirmar", "frase": frase_confirmacao(dados),
                "motivo": "margem baixa"}
    if conf >= 0.85:
        return {"acao": "executar", "frase": "",
                "motivo": "confianca alta"}
    return {"acao": "confirmar", "frase": frase_confirmacao(dados),
            "motivo": "confianca media"}


def conferir_discordancia(diag, dados):
    """Rota rapida e LLM apontaram intencoes diferentes: nao executa."""
    if not isinstance(diag, dict) or not isinstance(dados, dict):
        return False
    top = str(diag.get("top") or "")
    intencao = str(dados.get("intencao") or "")
    try:
        score = float(diag.get("score") or 0)
    except Exception:
        score = 0.0
    if not top or score < LIMIAR_ROTA or not intencao:
        return False
    if intencao in ("clarificacao", top):
        return False
    return True


def _resultado_validado(fonte, dados, lex, proveniencia, **extra):
    """Monta a saida SO se a validacao passar. (resultado|None, erros)."""
    erros_extra = list(extra.pop("erros", []))
    ok, erros = validar_resposta(dados, lex, fonte=fonte)
    if not ok:
        return None, list(erros)
    permitido, motivo = politica_acao("responder", dados=dados, lexico=lex)
    if not permitido:
        return None, ["sem politica: " + motivo]
    saida = {"ok": True, "fonte": fonte, "dados": dados,
             "erros": erros_extra, "proveniencia": proveniencia,
             "validado": True}
    saida.update(extra)
    return saida, []


def interpretar(texto, contexto="", lexico=None, llm=None, reservas=None,
                memoria=None, canal="telegram", principal="danilo",
                aprender_em=None, agora=None, provedores=None, buscar=None,
                usar_roteador=True, permitir_callback_teste=False):
    """Cadeia: memoria B2 -> cache factual -> rota rapida -> NVIDIA ->
    reservas (ultima: sem filtro) -> busca web -> honesto.

    Toda saida passa por validar_resposta e sai com proveniencia marcada
    (memoria, rota, llm, busca com URL). Se rota e LLM discordarem, nao
    executa: devolve clarificacao. Nunca levanta excecao.
    """
    lex = lexico if isinstance(lexico, dict) else carregar_lexico()
    n = _norm(texto)
    if not n:
        return {"ok": False, "fonte": "", "dados": None,
                "proveniencia": "nenhuma", "erros": ["frase vazia"]}
    # 0) pre-condicao de presenca de texto (nao e politica de acao).
    presente, motivo_txt = texto_presente(texto)
    if not presente:
        return {"ok": False, "fonte": "", "dados": None,
                "proveniencia": "nenhuma", "erros": [motivo_txt]}
    erros = []
    # 1) memoria primeiro (sem LLM). O resultado passa pelo gate de
    #    politica com dados em _resultado_validado().
    achado = reusar(memoria, texto, agora, principal=principal,
                    canal=canal)
    if achado:
        saida, _er = _resultado_validado("b2", achado, lex, "memoria")
        if saida:
            return saida
    consulta = str(texto or "").strip()[:160]
    factual = pedido_factual(texto, lex)
    dados_factual = ({"intencao": _intencao_factual(texto, lex)}
                     if factual else None)
    # 2) cache factual antes de decidir (sem LLM). Intencao classificada
    #    pelo texto (busca/pesquisa_local) entra no gate.
    if factual and politica_acao("cache_ler", dados=dados_factual,
                                 lexico=lex)[0]:
        recente = cache_busca_ler(memoria, consulta, agora)
        if recente:
            url = _url_do_achado(recente["achados"])
            dados = dados_de_busca(texto, recente["achados"], lex,
                                   recente.get("fonte"), url)
            saida, _er = _resultado_validado(
                "busca_cache", dados, lex, "busca",
                achados=recente["achados"], answer_only=True, url=url,
                cache=True,
                resposta=resposta_busca(dados, recente["achados"],
                                        recente.get("fonte")))
            if saida:
                return saida
    elif factual:
        erros.append("cache_ler: sem politica")
    # 3) rota rapida local (sem LLM). Guarda diagnostico para conferir
    #    discordancia caso a rota nao tenha decidido.
    diag_rota = {}
    if (usar_roteador and provedores is None
            and _rotar_detalhado is not None):
        try:
            res_rota = _rotar_detalhado(texto, lex)
        except Exception:
            res_rota = None
        if isinstance(res_rota, dict):
            diag_rota = res_rota.get("diag") or {}
            if isinstance(res_rota.get("dados"), dict):
                saida, _er = _resultado_validado(
                    "roteador_rapido", res_rota["dados"], lex, "rota",
                    roteador=diag_rota, sem_llm=True)
                if saida:
                    return saida
    # 4) LLM (NVIDIA primeiro; reservas; sem filtro por ultimo se ligado)
    # Preflight deterministico de divulgacao/entrada: se ja houver
    # intencao classificada (rota rapida ou pedido factual), a politica
    # `llm_entrada` barra antes do provedor. Sem intencao classificada,
    # o padrao e BLOQUEAR: nada vai para a rede; so a rota minima de
    # classificacao com opt-in explicito (ZEUS_LLM_CLASSIFICAR_SEM_
    # INTENCAO=1) pode enviar, e a saida ainda passa por validar_resposta
    # e politica_acao("llm") no limite da acao.
    dados_llm_pre = None
    if isinstance(diag_rota, dict) and diag_rota.get("top"):
        top_rota = str(diag_rota.get("top") or "")
        try:
            score_rota = float(diag_rota.get("score") or 0)
        except Exception:
            score_rota = 0.0
        if score_rota >= LIMIAR_ROTA and top_rota in INTENCOES:
            dados_llm_pre = {"intencao": top_rota}
    if dados_llm_pre is None and dados_factual is not None:
        dados_llm_pre = dict(dados_factual)
    # v97 (Toqi): prompt DEDICADO E MINIMIZADO nas duas rotas. Sem
    # contexto recente/transcricao, sem exemplos e sem lexico de
    # entidades; so o texto estritamente necessario.
    classificando = dados_llm_pre is None
    mensagens = montar_prompt_minimo(
        texto, intencao=(None if classificando
                         else dados_llm_pre.get("intencao")), lexico=lex)
    autorizacao, motivo_llm = autorizar_transporte_llm(
        dados_llm_pre, mensagens, lex)
    llm_permitido = autorizacao is not None
    if not llm_permitido:
        erros.append("llm: entrada sem politica: " + (motivo_llm or "?"))
    # v99 (Toqi, rodada 12): injeção livre (teste) recusada por padrao.
    # Adapter de producao (destino + capability) pode passar sem a
    # excecao de callback de teste.
    def _eh_prod(obj):
        cap = getattr(obj, "_zeus_capability", None)
        destino = getattr(obj, "_zeus_destino", None)
        callback = getattr(obj, "_zeus_callback", None)
        return (callable(obj)
                and getattr(obj, "_zeus_producao", False) is True
                and bool(destino)
                and str(destino).strip().lower() in _DESTINOS_CAPACIDADE_PRODUCAO
                and _capability_registrada(cap, destino, callback))

    def _lista_prod_ok(lista):
        if not lista:
            return True
        for item in lista:
            fn = item
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                fn = item[1]
            if not _eh_prod(fn):
                return False
        return True

    injecao_livre = False
    if llm is not None and not _eh_prod(llm):
        injecao_livre = True
    if provedores and not _lista_prod_ok(provedores):
        injecao_livre = True
    if reservas and not _lista_prod_ok(reservas):
        injecao_livre = True
    if (not permitir_callback_teste and injecao_livre):
        erros.append("injecao: llm/provedores/reservas injetados recusados")
        if llm is not None and not _eh_prod(llm):
            llm = None
        if provedores and not _lista_prod_ok(provedores):
            provedores = None
        if reservas and not _lista_prod_ok(reservas):
            reservas = None
    cadeia_llm = []
    if llm_permitido:
        if classificando:
            # v98 (Toqi): rota minima de classificacao usa SO o helper
            # NATIVO amarrado ao destino autorizado, com o token de uso
            # unico emitido pelo preflight. Callback injetado (`llm` ou
            # `provedores`) nao e verificavel: falha fechada, nao chama.
            if llm is not None or provedores:
                erros.append("classificacao: callback nao verificavel recusado")
            if chave_do_provedor(LLM_DESTINO_CLASSIFICACAO):
                cadeia_llm = [
                    (LLM_DESTINO_CLASSIFICACAO,
                     _fn_provedor(LLM_DESTINO_CLASSIFICACAO, lex,
                                  autorizacao))]
            else:
                erros.append("classificacao: %s sem chave"
                             % LLM_DESTINO_CLASSIFICACAO)
        else:
            cadeia_llm = cadeia(llm=llm, provedores=provedores,
                                reservas=reservas, lexico=lex,
                                dados_llm_pre=dados_llm_pre,
                                permitir_callback_teste=permitir_callback_teste)
    _t_ini = time.time()
    _prazo = prazo_cadeia_llm()
    for nome, fn in cadeia_llm:
        restante = _prazo - (time.time() - _t_ini)
        if restante <= 0.05:
            erros.append("prazo da cadeia LLM esgotado")
            break
        # Teto de RELOGIO por provedor: timeout de socket do urllib
        # renova a cada chunk e o Nemotron pendurou >17min (29/12).
        # Nemotron tem fatia curta; o resto fica p/ Groq/fallback.
        fatia = min(restante, 6.0) if nome == "nvidia" else restante
        if nome == "nvidia" and restante > 8:
            fatia = min(fatia, max(2.0, restante * 0.45))
        from concurrent.futures import ThreadPoolExecutor as _Pool
        _pool = _Pool(max_workers=1)
        try:
            r = _pool.submit(fn, mensagens).result(timeout=fatia)
        except Exception as e:
            _pool.shutdown(wait=False)
            if "timeout" in type(e).__name__.lower() or "timed out" in str(e).lower():
                erros.append("%s: timeout %.0fs, fallback" % (nome, fatia))
            else:
                erros.append("%s falhou: %s" % (nome, type(e).__name__))
            continue
        _pool.shutdown(wait=False)
        dados = None
        if isinstance(r, dict):
            if r.get("ok") and isinstance(r.get("dados"), dict):
                dados = r["dados"]
            elif "intencao" in r:
                dados = r
        ok, e = validar_resposta(dados, lex, nome)
        if ok and conferir_discordancia(diag_rota, dados):
            top = str(diag_rota.get("top") or "")
            alt = [_ROTULO_INTENCAO.get(top, top),
                   _ROTULO_INTENCAO.get(str(dados.get("intencao") or ""),
                                        str(dados.get("intencao") or ""))]
            alt = [x for x in alt if x]
            if len(alt) < 2:
                alt = ["o que eu entendi", "outra coisa"]
            dados_disc = {"intencao": "clarificacao", "confianca": 0.4,
                          "entidades": {}, "ambiguidades": alt[:2],
                          "texto_corrigido": n,
                          "proveniencia": "validacao_discordancia"}
            saida_disc, _er = _resultado_validado(
                "validacao", dados_disc, lex, "validacao_discordancia",
                roteador=diag_rota, erros=erros)
            if saida_disc:
                return saida_disc
            erros.append("%s: rota e LLM discordaram" % nome)
            continue
        if ok:
            saida, _er = _resultado_validado(nome, dados, lex, "llm",
                                             erros=erros)
            if not saida:
                if _er and any("sem politica" in str(e) for e in _er):
                    erros.append("%s: %s" % (nome, "; ".join(_er[:2])))
                else:
                    erros.append("%s: resposta sem validacao" % nome)
                continue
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
                        saida["aprendeu"] = True
                        saida["bytes"] = {
                            "legivel": antes,
                            "compacto": bytes_registro(compactar(legivel))}
                except Exception:
                    pass
            return saida
        erros.append("%s: %s" % (nome, "; ".join(e[:2]) or "saida invalida"))
    # 5) nenhuma LLM respondeu: busca web SO para pedido factual claro.
    busca_permitida, motivo_busca = False, "pedido nao factual"
    if factual:
        busca_permitida, motivo_busca = politica_acao(
            "busca", dados=dados_factual, lexico=lex)
    if buscar is not None and factual and busca_permitida:
        try:
            r = buscar(consulta)
        except Exception as e:
            erros.append("busca falhou: %s" % type(e).__name__)
            r = None
        achados, fonte = (r if isinstance(r, tuple) else (r, "busca web"))
        if achados:
            url = _url_do_achado(achados)
            dados = dados_de_busca(texto, achados, lex, fonte, url)
            saida, _er = _resultado_validado(
                "busca", dados, lex, "busca", achados=str(achados),
                answer_only=True, url=url,
                resposta=resposta_busca(dados, achados, fonte))
            if saida:
                if memoria is not None and politica_acao(
                        "cache_gravar", dados=dados, lexico=lex)[0]:
                    try:
                        cache_busca_salvar(memoria, consulta, achados,
                                           fonte, agora)
                    except Exception:
                        pass
                return saida
        erros.append("busca sem achado util")
    elif buscar is not None and factual:
        erros.append("busca: sem politica: " + (motivo_busca or "?"))
    return {"ok": False, "fonte": "", "dados": None,
            "proveniencia": "nenhuma", "erros": erros}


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


# ------------------------------------------------------------------
# Capability opaca de producao (rodada 13)
# ------------------------------------------------------------------
_DESTINOS_CAPACIDADE_PRODUCAO = set(PROVEDORES.keys()) | {"reserva"}
# Teto explicito para as estruturas de capability (rodada 15).
CAPACIDADES_MAX = 256
_CAPACIDADES_MAX = 256
_CAPACIDADES_TETO = 256
_CAPACIDADE_TETO = 256
_MAX_CAPACIDADES = 256
_CAPACIDADES_TTL_S = 300.0
_CAPACIDADES_EMITIDAS = {}
_CAPACIDADES_CONSUMIDAS = {}
_CAPACIDADES_CONSUMIDAS_DEQUE = collections.deque(maxlen=256)
_TRAVA_CAPACIDADE = threading.RLock()
_CALLBACKS_PRODUCAO_PERMITIDOS = set()


class _CapacidadeTransporte:
    """Capability opaca emitida por registry privado.

    v99 (rodada 14): carrega destino E identidade do callback permitido.
    """
    __slots__ = ("token", "destino", "provedor", "callback", "consumida")

    def __init__(self, destino, provedor=None, callback=None):
        self.token = "cp_" + secrets.token_urlsafe(16)
        self.destino = str(destino or "").strip().lower()
        self.provedor = (str(provedor).strip().lower()
                        if provedor is not None else None)
        self.callback = callback
        self.consumida = False

    def valida(self, callback=None):
        with _TRAVA_CAPACIDADE:
            meta = _CAPACIDADES_EMITIDAS.get(self.token)
            if not isinstance(meta, dict):
                return False
            if meta.get("consumida") or self.consumida:
                return False
            if self.destino not in _DESTINOS_CAPACIDADE_PRODUCAO:
                return False
            if callback is not None and self.callback is not None:
                if _callback_identidade(callback) != _callback_identidade(self.callback):
                    return False
            # anti-replay dentro da janela
            exp = _CAPACIDADES_CONSUMIDAS.get(self.token)
            if exp is not None:
                try:
                    if time.time() < float(exp):
                        return False
                except Exception:
                    pass
                else:
                    _CAPACIDADES_CONSUMIDAS.pop(self.token, None)
            return True

    def consumir(self):
        with _TRAVA_CAPACIDADE:
            if not self.valida():
                return False
            self.consumida = True
            meta = _CAPACIDADES_EMITIDAS.pop(self.token, None)
            if isinstance(meta, dict):
                meta["consumida"] = True
            _CAPACIDADES_CONSUMIDAS[self.token] = (
                time.time() + _ttl_capacidade())
            try:
                _CAPACIDADES_CONSUMIDAS_DEQUE.append(self.token)
            except Exception:
                pass
            _limpar_capacidades(time.time())
            return True

    def __call__(self):
        return self.valida()


def _emitir_capacidade(destino, provedor=None, callback=None):
    """Emite capability opaca para destino permitido (allowlist).

    v99 (rodada 15): cria capability nova por requisicao, mas as
    estruturas ficam limitadas por teto explicito.
    """
    d = str(destino or "").strip().lower()
    if not d or d not in _DESTINOS_CAPACIDADE_PRODUCAO:
        raise ValueError("destino nao permitido")
    _limpar_capacidades(time.time())
    with _TRAVA_CAPACIDADE:
        if len(_CAPACIDADES_EMITIDAS) >= _max_capacidades():
            _limpar_capacidades(time.time())
            # remove mais antigos se ainda no teto
            if len(_CAPACIDADES_EMITIDAS) >= _max_capacidades():
                itens = sorted(
                    _CAPACIDADES_EMITIDAS.items(),
                    key=lambda kv: float((kv[1] or {}).get("criado_em") or 0))
                excesso = len(_CAPACIDADES_EMITIDAS) - _max_capacidades() + 1
                for token, _ in itens[:excesso]:
                    _CAPACIDADES_EMITIDAS.pop(token, None)
        cap = _CapacidadeTransporte(d, provedor, callback)
        _CAPACIDADES_EMITIDAS[cap.token] = {
            "destino": d, "provedor": cap.provedor,
            "callback": callback, "consumida": False,
            "criado_em": time.time()}
    return cap


def _callback_identidade(obj):
    """Desembrulha functools.partial para comparacao por identidade."""
    if isinstance(obj, functools.partial):
        return ("partial", _callback_identidade(obj.func),
                obj.args, tuple(sorted(obj.keywords.items())))
    return ("obj", obj)


def _callback_permitido(obj):
    """Allowlist com suporte a partial de wrappers estaveis.

    v99 (rodada 15): partial so e aceito se a funcao base estiver na
    allowlist e o destino/provedor fixado for permitido; partial com
    destino proibido ou args/kwargs inesperados e recusado.
    """
    if not callable(obj):
        return False
    if isinstance(obj, functools.partial):
        func = obj.func
        if func not in _CALLBACKS_PRODUCAO_PERMITIDOS:
            return False
        args = obj.args
        kwargs = dict(obj.keywords)
        if func is _chamar_provedor_nomeado:
            import inspect
            try:
                bound = inspect.signature(func).bind_partial(*args, **kwargs)
            except (TypeError, ValueError):
                return False
            # destino precisa estar fixado e permitido
            if "nome" not in bound.arguments:
                return False
            if "mensagens" in bound.arguments:
                return False
            dest = str(bound.arguments.get("nome") or "").strip().lower()
            if dest not in _DESTINOS_CAPACIDADE_PRODUCAO:
                return False
            return True
        if func is _chamar_nvidia_prod:
            import inspect
            try:
                bound = inspect.signature(func).bind_partial(*args, **kwargs)
            except (TypeError, ValueError):
                return False
            if "mensagens" in bound.arguments:
                return False
            return True
        # partial de outra funcao permitida sem args fixados inesperados
        if args or kwargs:
            return False
        return True
    return obj in _CALLBACKS_PRODUCAO_PERMITIDOS


def _capability_registrada(cap, destino=None, callback=None):
    if not isinstance(cap, _CapacidadeTransporte):
        return False
    _limpar_capacidades(time.time())
    with _TRAVA_CAPACIDADE:
        if cap.token not in _CAPACIDADES_EMITIDAS:
            return False
        if destino is not None:
            if str(destino).strip().lower() != cap.destino:
                return False
        if callback is not None and cap.callback is not None:
            if _callback_identidade(callback) != _callback_identidade(cap.callback):
                return False
        return cap.valida(callback)


def _ttl_capacidade():
    for env in ("ZEUS_CAPACIDADE_TTL_S", "ZEUS_CAPACIDADE_TTL"):
        bruto = (os.getenv(env, "") or "").strip()
        if bruto:
            try:
                return max(1.0, float(bruto))
            except Exception:
                pass
    for nome in ("_CAPACIDADES_TTL_S", "CAPACIDADES_TTL_S"):
        v = globals().get(nome, None)
        if v is not None:
            try:
                return max(1.0, float(v))
            except Exception:
                pass
    return 300.0


def _ttl_capacidades():
    return _ttl_capacidade()


def _max_capacidades():
    for env in ("ZEUS_CAPACIDADES_MAX", "ZEUS_CAPACIDADE_MAX"):
        bruto = (os.getenv(env, "") or "").strip()
        if bruto:
            try:
                return max(1, int(bruto))
            except Exception:
                pass
    for nome in ("_CAPACIDADES_MAX", "_CAPACIDADES_TETO", "_MAX_CAPACIDADES",
                 "CAPACIDADES_MAX", "CAPACIDADES_TETO", "MAX_CAPACIDADES"):
        v = globals().get(nome, None)
        if v is not None:
            try:
                return max(1, int(v))
            except Exception:
                pass
    return 256


def _capacidades_max():
    return _max_capacidades()


def _limpar_capacidades(agora=None):
    if agora is None:
        agora = time.time()
    with _TRAVA_CAPACIDADE:
        for token in list(_CAPACIDADES_EMITIDAS.keys()):
            meta = _CAPACIDADES_EMITIDAS.get(token)
            if not isinstance(meta, dict):
                _CAPACIDADES_EMITIDAS.pop(token, None)
                continue
            criado = meta.get("criado_em")
            if criado is None:
                meta["criado_em"] = agora
                criado = agora
            try:
                criado_f = float(criado)
            except Exception:
                criado_f = agora
            if agora - criado_f > _ttl_capacidade():
                _CAPACIDADES_EMITIDAS.pop(token, None)
        for token in list(_CAPACIDADES_CONSUMIDAS.keys()):
            exp = _CAPACIDADES_CONSUMIDAS.get(token)
            try:
                exp_f = float(exp)
            except Exception:
                exp_f = 0.0
            if agora >= exp_f:
                _CAPACIDADES_CONSUMIDAS.pop(token, None)
        if len(_CAPACIDADES_EMITIDAS) > _max_capacidades():
            itens = sorted(
                _CAPACIDADES_EMITIDAS.items(),
                key=lambda kv: float((kv[1] or {}).get("criado_em") or 0))
            excesso = len(_CAPACIDADES_EMITIDAS) - _max_capacidades()
            for token, _ in itens[:excesso]:
                _CAPACIDADES_EMITIDAS.pop(token, None)
        if len(_CAPACIDADES_CONSUMIDAS) > _max_capacidades():
            itens = sorted(_CAPACIDADES_CONSUMIDAS.items(),
                           key=lambda kv: float(kv[1] or 0))
            excesso = len(_CAPACIDADES_CONSUMIDAS) - _max_capacidades()
            for token, _ in itens[:excesso]:
                _CAPACIDADES_CONSUMIDAS.pop(token, None)


# alias privado (compatibilidade interna); sem alias publico.
_emitir_capability = _emitir_capacidade
def _prod(obj):
    cap = getattr(obj, "_zeus_capability", None)
    destino = getattr(obj, "_zeus_destino", None)
    callback = getattr(obj, "_zeus_callback", None)
    return (callable(obj) and getattr(obj, "_zeus_producao", False) is True
            and bool(destino)
            and str(destino).strip().lower() in _DESTINOS_CAPACIDADE_PRODUCAO
            and _capability_registrada(cap, destino, callback))


def _eh_prod(obj):
    return _prod(obj)


def _lista_prod_ok(lista_):
    if not lista_:
        return True
    for item in lista_:
        fn = item[1] if isinstance(item, (tuple, list)) and len(item) >= 2 else item
        if not _prod(fn):
            return False
    return True


def reserva_texto(fn):
    """Adapta uma funcao LLM(prompt)->texto como provedor de reserva.

    v99 (rodada 14): adapter de producao. Capability opaca emitida por
    registry privado (nao lambda livre), ligada ao destino e a identidade
    de `fn`. O consumo ocorre na borda efetiva (imediatamente antes de
    chamar `fn`); uma tentativa consome a capability e nova tentativa
    exige nova capability emitida pelo fluxo interno.
    """
    if not callable(fn):
        raise ValueError("fn obrigatorio")
    cap = _emitir_capacidade("reserva", callback=fn)
    def _chamar(mensagens):
        if not _capability_registrada(cap, "reserva", fn):
            raise PermissionError("transporte sem capability valida")
        # consumo na borda real: imediatamente antes do envio (chamada).
        if not cap.consumir():
            raise PermissionError("capability ja consumida")
        prompt = "\n\n".join(str(m.get("content") or "")
                            for m in (mensagens or []))
        bruto = fn(prompt)
        dados = _json_da_resposta(bruto)
        if not isinstance(dados, dict):
            return {"ok": False, "dados": None, "erro": "json invalido"}
        return {"ok": True, "dados": dados, "erro": ""}
    _chamar._zeus_producao = True
    _chamar._zeus_destino = "reserva"
    _chamar._zeus_capability = cap
    _chamar._zeus_callback = fn
    return _chamar


def adaptador_producao(destino, fn, capability=None, callback=None):
    """Adapter de producao com destino e capability.

    v99 (rodada 14): sem auto-emissao. So aceita callbacks da allowlist
    exata interna (por identidade). A capability carrega destino e
    identidade do callback. O consumo ocorre na borda efetiva de
    transporte (imediatamente antes de chamar `fn`). Uma tentativa
    consome a capability; nova tentativa exige nova capability emitida
    pelo fluxo interno.
    """
    d = str(destino or "").strip().lower()
    if not d:
        raise ValueError("destino obrigatorio")
    if not callable(fn):
        raise ValueError("fn obrigatorio")
    if not _callback_permitido(fn):
        raise ValueError("callback nao permitido")
    if callback is None:
        callback = fn
    if capability is None:
        raise ValueError("capability obrigatorio")
    cap = capability
    if cap.callback is None:
        cap.callback = callback
        meta = _CAPACIDADES_EMITIDAS.get(cap.token)
        if isinstance(meta, dict):
            meta["callback"] = callback
    if not _capability_registrada(cap, d, callback):
        raise ValueError("capability invalida")
    if cap.callback is not callback:
        raise ValueError("capability invalida")
    def _chamar(*a, **k):
        # consumo na borda real: imediatamente antes do envio (chamada).
        if not _capability_registrada(cap, d, callback):
            raise PermissionError("transporte sem capability valida")
        if not cap.consumir():
            raise PermissionError("capability ja consumida")
        return fn(*a, **k)
    _chamar._zeus_producao = True
    _chamar._zeus_destino = d
    _chamar._zeus_capability = cap
    _chamar._zeus_callback = callback
    return _chamar


_CALLBACKS_PRODUCAO_PERMITIDOS.update((chamar_nvidia, chamar_provedor,
                                      _chamar_provedor_nomeado,
                                      _chamar_nvidia_prod))


def sem_llm():
    """Resposta honesta quando nenhum cerebro respondeu. Sem menu."""
    return "Nao consegui pensar nisso agora, tenta de novo em instantes."


def leitura_ou_escrita(intencao):
    if intencao in LEITURA:
        return "leitura"
    if intencao in ESCRITA_EXPLICITA:
        return "escrita"
    return "acao"
