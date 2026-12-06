# ============================================================
# ZEUS — auto_aprendizado.py
# Autoaprendizado real via outros LLMs (sem comando manual)
#
# O que este módulo faz, em código (não em promessa):
#  1. aprender_com_llm(pergunta, resposta_llm)
#     - chama um LLM Extrator de Conhecimento;
#     - o extrator devolve UM JSON estruturado ou null;
#     - só grava se houver conhecimento novo e útil.
#  2. Persistência compatível com o que já existe:
#     - memoria/fatos.json no Backblaze B2, no formato
#       {"p": pergunta_chave, "r": conhecimento, "ts": data,
#        "topico": ..., "fonte_llm": ...}
#     - campos extras são preservados; os antigos (p/r/ts)
#       continuam funcionando no zf_mem_contexto / app.py.
#     - anti-duplicação por similaridade antes de gravar.
#  3. RAG simples: buscar_top3(pergunta) + contexto_para_prompt()
#     injeta os top 3 no system prompt do LLM principal.
#  4. ciclo_evolucao_llm(tema): especialista + revisor,
#     consenso técnico extraído por LLM, salvo na memória.
#  5. Comando manual "aprenda: pergunta => resposta" continua
#     funcionando como atalho direto (processar_aprenda_manual).
#
# O que ele NÃO faz:
#  - Não faz fine-tuning, não baixa modelo local.
#  - Não lê secrets.toml, não tem chave nenhuma aqui.
#  - Não depende de Streamlit (nada de st.session_state).
#  - Não executa o app.py nem importa o app por padrão:
#    as funções do app (get_llm_response, zf_mem_ler,
#    zf_mem_ensinar, zf_b2_put_v2 / zf_b2_get_v2) são
#    carregadas com preguiça e podem ser injetadas por
#    parâmetro — é assim que o teste no final funciona
#    sem B2, sem LLM real e sem rede.
#
# Uso rápido (no app.py, ver INTEGRACAO_AUTO_APRENDIZADO.md):
#     from auto_aprendizado import (
#         aprender_com_llm_em_segundo_plano,
#         contexto_para_prompt,
#         processar_aprenda_manual,
#     )
# ============================================================
"""Autoaprendizado do Zeus via outros LLMs.

Dependências injetáveis (todas opcionais):
- llm_fn(prompt, system=None) -> str
    Função que chama um LLM e devolve só o texto.
- llm_fn_especialista / llm_fn_revisor: o mesmo, para o ciclo.
- ler_memoria() -> list[dict]
- salvar_memoria(fatos: list[dict]) -> None
- ensinar(pergunta, resposta) -> str  (zf_mem_ensinar do app)

Sem injeção, o módulo tenta usar as funções do app.py
(quando ele está rodando como __main__ no Streamlit) e,
como último recurso, um arquivo local memoria/fatos.json.
"""

import json
import os
import re
import threading
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher

# ------------------------------------------------------------
# Constantes
# ------------------------------------------------------------
MEMORIA_KEY_B2 = "memoria/fatos.json"
MEMORIA_ARQUIVO_LOCAL = "memoria/fatos.json"
MAX_FATOS = 500
LIMIAR_DUPLICADO = 0.65
LIMIAR_RELEVANCIA = 0.20
TOP_K = 3

PADROES_SENSIVEIS = [
    r"senha",
    r"password",
    r"api[_-]?key",
    r"api[_-]?token",
    r"secret",
    r"token\s*[:=]",
    r"chave\s+(secreta|privada|api)",
    r"\bcpf\b",
    r"\brg\b\s*\d",
    r"cart[aã]o\s+de\s+cr[eé]dito",
    r"\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}",
]

_PROMPT_EXTRATOR = (
    "Você é o Extrator de Conhecimento do Zeus. Sua tarefa é decidir "
    "se a resposta de outro LLM contém um conhecimento durável e útil "
    "que vale a pena guardar para sempre.\n\n"
    "Conhecimento durável é: um fato técnico, uma regra, uma definição, "
    "um procedimento ou uma preferência que continuará valendo depois.\n"
    "NÃO é durável: saudação, piada, opinião passageira, pergunta "
    "pontual, dado sensível (senha, chave, token, CPF, cartão) ou "
    "qualquer coisa que você não consiga afirmar com confiança.\n\n"
    "Responda com EXATAMENTE UM destes dois formatos, sem texto fora:\n"
    "1) Se houver conhecimento novo e útil, um objeto JSON:\n"
    '{"topico": "tema curto", "pergunta_chave": "pergunta que este '
    'conhecimento responde", "conhecimento": "o conhecimento, em 1 a 3 '
    'frases claras", "fonte_llm": "nome do LLM que respondeu", '
    '"data": "AAAA-MM-DD"}\n'
    "2) Se NÃO houver nada novo e útil, devolva apenas: null\n\n"
    "Pergunta do usuário:\n{pergunta}\n\n"
    "Resposta do LLM:\n{resposta}\n\n"
    "Fonte do LLM: {fonte}\n"
)

_PROMPT_CONSENSO = (
    "Você é o Revisor do Zeus. Abaixo há duas respostas de LLMs "
    "diferentes sobre o mesmo tema.\n"
    "Extraia apenas o CONSENSO TÉCNICO entre elas: o que as duas "
    "afirmam de forma compatível, sem inventar nada e sem incluir "
    "pontos em que elas discordam.\n"
    "Se não houver consenso técnico claro, devolva apenas: null\n"
    "Se houver, devolva exatamente um objeto JSON:\n"
    '{"topico": "tema curto", "pergunta_chave": "pergunta que este '
    'conhecimento responde", "conhecimento": "o consenso, em 1 a 3 '
    'frases claras", "fonte_llm": "especialista+revisor", '
    '"data": "AAAA-MM-DD"}\n\n'
    "Tema: {tema}\n\n"
    "Resposta do especialista:\n{resp_a}\n\n"
    "Resposta do revisor:\n{resp_b}\n"
)


# ------------------------------------------------------------
# Utilidades (só biblioteca padrão)
# ------------------------------------------------------------
def _hoje_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _agora_ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalizar(txt: str) -> str:
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _similaridade(a: str, b: str) -> float:
    stop = {
        "a", "o", "as", "os", "de", "da", "do", "das", "dos",
        "e", "em", "um", "uma", "que", "me", "se", "no", "na",
    }
    wa = " ".join(w for w in _normalizar(a).split() if w not in stop)
    wb = " ".join(w for w in _normalizar(b).split() if w not in stop)
    ta, tb = set(wa.split()), set(wb.split())
    if not ta or not tb:
        return 0.0
    jaccard = len(ta & tb) / len(ta | tb)
    return 0.5 * jaccard + 0.5 * SequenceMatcher(None, wa, wb).ratio()


def _tem_dado_sensivel(txt: str) -> bool:
    return any(re.search(p, str(txt or "").lower()) for p in PADROES_SENSIVEIS)


def _texto_do_conhecimento(item: dict) -> str:
    """Texto único de um item, aceitando os dois formatos.

    Formato novo: {"pergunta_chave", "conhecimento"}
    Formato antigo do B2: {"p", "r"}
    """
    item = item or {}
    p = item.get("pergunta_chave") or item.get("p") or item.get("pergunta") or ""
    r = item.get("conhecimento") or item.get("r") or item.get("resposta") or ""
    if r and r != p:
        return f"{p} => {r}"
    return str(p)


def _para_formato_b2(item: dict) -> dict:
    """Converte o JSON do extrator para o formato do fatos.json.

    Mantém p/r/ts (compatível com zf_mem_contexto) e guarda
    topico/fonte_llm como campos extras.
    """
    return {
        "p": str(item.get("pergunta_chave") or "").strip(),
        "r": str(item.get("conhecimento") or "").strip(),
        "ts": str(item.get("data") or _hoje_iso()),
        "topico": str(item.get("topico") or "").strip(),
        "fonte_llm": str(item.get("fonte_llm") or "").strip(),
    }


# ------------------------------------------------------------
# Acesso ao app.py (preguiçoso, nunca importa Streamlit aqui)
# ------------------------------------------------------------
def _carregar_funcoes_do_app():
    """Tenta usar as funções do app.py quando ele é o __main__.

    No Streamlit o app.py roda como __main__; usar as funções
    dele direto evita reimportar "app" (o que executaria o app
    de novo). Fora do Streamlit, devolve dict vazio.
    """
    try:
        import sys

        principal = sys.modules.get("__main__")
        if principal is not None and hasattr(principal, "get_llm_response"):
            return {
                "get_llm_response": getattr(principal, "get_llm_response", None),
                "zf_mem_ler": getattr(principal, "zf_mem_ler", None),
                "zf_mem_ensinar": getattr(principal, "zf_mem_ensinar", None),
                "zf_b2_put_v2": getattr(principal, "zf_b2_put_v2", None),
                "zf_b2_get_v2": getattr(principal, "zf_b2_get_v2", None),
            }
    except Exception:
        pass
    return {}


def _chamar_llm_via_app(prompt: str, system: str = "", model_choice: str = "groq",
                        session_id: str = "auto_aprendizado") -> str:
    """Chama get_llm_response do app.py. Devolve só o texto.

    get_llm_response devolve (ok, texto, provedor, erros).
    Se falhar ou não existir, devolve "".
    """
    funcoes = _carregar_funcoes_do_app()
    chamar = funcoes.get("get_llm_response")
    if chamar is None:
        return ""
    try:
        resultado = chamar(session_id, prompt, model_choice,
                           system=system or None, use_history=False)
    except Exception:
        return ""
    if isinstance(resultado, tuple) and len(resultado) >= 2:
        return str(resultado[1] or "") if resultado[0] else ""
    return str(resultado or "")


def _chamar_llm(prompt: str, system: str = "", llm_fn=None,
                model_choice: str = "groq") -> str:
    """Adapter único de LLM: função injetada primeiro, app depois."""
    if llm_fn is not None:
        try:
            # llm_fn pode ser (prompt) ou (prompt, system=...).
            try:
                return str(llm_fn(prompt, system=system) or "")
            except TypeError:
                return str(llm_fn(prompt) or "")
        except Exception:
            return ""
    return _chamar_llm_via_app(prompt, system=system, model_choice=model_choice)


# ------------------------------------------------------------
# Persistência
# ------------------------------------------------------------
def _ler_memoria_arquivo(caminho: str = MEMORIA_ARQUIVO_LOCAL) -> list:
    """Lê memoria/fatos.json de um arquivo local. Sem arquivo, []."""
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return list(dados or [])
    except FileNotFoundError:
        return []
    except Exception:
        return []


def _salvar_memoria_arquivo(fatos: list, caminho: str = MEMORIA_ARQUIVO_LOCAL) -> None:
    """Grava memoria/fatos.json num arquivo local (cria a pasta)."""
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(list(fatos or []), f, ensure_ascii=False, indent=1)


def _ler_memoria(ler_memoria=None) -> list:
    """Lê a memória persistente, na ordem: injetada > app (B2) > arquivo."""
    if ler_memoria is not None:
        return list(ler_memoria() or [])
    funcoes = _carregar_funcoes_do_app()
    if funcoes.get("zf_mem_ler"):
        try:
            return list(funcoes["zf_mem_ler"]() or [])
        except Exception:
            pass
    if funcoes.get("zf_b2_get_v2"):
        try:
            bruto = funcoes["zf_b2_get_v2"](MEMORIA_KEY_B2)
            if isinstance(bruto, bytes):
                bruto = bruto.decode("utf-8")
            return list(json.loads(bruto) or [])
        except Exception:
            pass
    return _ler_memoria_arquivo()


def _salvar_memoria(fatos: list, salvar_memoria=None) -> None:
    """Grava a memória persistente, na mesma ordem de prioridade."""
    if salvar_memoria is not None:
        salvar_memoria(list(fatos or []))
        return
    funcoes = _carregar_funcoes_do_app()
    if funcoes.get("zf_b2_put_v2"):
        funcoes["zf_b2_put_v2"](
            MEMORIA_KEY_B2,
            json.dumps(list(fatos or []), ensure_ascii=False, indent=1),
            "application/json; charset=utf-8",
        )
        return
    _salvar_memoria_arquivo(list(fatos or []))


def _eh_duplicado(novo_texto: str, fatos_existentes: list) -> bool:
    for fato in fatos_existentes or []:
        if _similaridade(novo_texto, _texto_do_conhecimento(fato)) >= LIMIAR_DUPLICADO:
            return True
    return False


def _salvar_conhecimento(item: dict, ler_memoria=None, salvar_memoria=None,
                         ensinar=None) -> dict:
    """Valida, dedupica e grava um conhecimento. Devolve o resultado.

    Retorno: {"salvo": bool, "motivo": str, "item": dict|None}
    Nunca apaga dados antigos: só acrescenta no final (máx. 500).
    """
    if not isinstance(item, dict):
        return {"salvo": False, "motivo": "item inválido", "item": None}
    pergunta = str(item.get("pergunta_chave") or "").strip()
    conhecimento = str(item.get("conhecimento") or "").strip()
    if not pergunta or not conhecimento:
        return {"salvo": False, "motivo": "pergunta ou conhecimento vazio", "item": None}
    if _tem_dado_sensivel(pergunta + " " + conhecimento):
        return {"salvo": False, "motivo": "dado sensível filtrado", "item": None}

    try:
        existentes = _ler_memoria(ler_memoria=ler_memoria)
    except Exception as e:
        return {"salvo": False, "motivo": f"não consegui ler a memória: {e}", "item": None}

    texto = _texto_do_conhecimento(item)
    if _eh_duplicado(texto, existentes):
        return {"salvo": False, "motivo": "duplicado: já existe conhecimento semelhante", "item": None}

    registro = _para_formato_b2(item)
    # O retorno usa o formato JSON do extrator (pergunta_chave /
    # conhecimento / topico / fonte_llm / data); o registro em
    # formato p/r/ts é só o que vai para o fatos.json no B2.
    item_retorno = {
        "topico": str(item.get("topico") or "").strip(),
        "pergunta_chave": pergunta,
        "conhecimento": conhecimento,
        "fonte_llm": str(item.get("fonte_llm") or "").strip(),
        "data": str(item.get("data") or registro["ts"]),
    }
    # Caminho curto quando só temos zf_mem_ensinar (sem escrita direta):
    # ele grava p/r/ts e perde topico/fonte_llm, então só usamos
    # quando não há salvar_memoria nem B2 direto.
    funcoes = _carregar_funcoes_do_app()
    tem_escrita_direta = salvar_memoria is not None or funcoes.get("zf_b2_put_v2")
    if not tem_escrita_direta:
        salvar = ensinar or funcoes.get("zf_mem_ensinar")
        if salvar is not None:
            try:
                salvar(registro["p"], registro["r"])
                return {"salvo": True, "motivo": "salvo via zf_mem_ensinar (sem topico/fonte)", "item": item_retorno}
            except Exception as e:
                return {"salvo": False, "motivo": f"falha ao gravar: {e}", "item": None}
    try:
        novos = list(existentes) + [registro]
        _salvar_memoria(novos[-MAX_FATOS:], salvar_memoria=salvar_memoria)
    except Exception as e:
        return {"salvo": False, "motivo": f"falha ao gravar: {e}", "item": None}
    return {"salvo": True, "motivo": "salvo", "item": item_retorno}


# ------------------------------------------------------------
# 1. Extração automática via LLM
# ------------------------------------------------------------
def _extrair_json_ou_null(texto_llm: str):
    """Extrai um objeto JSON ou null da resposta do extrator.

    Aceita JSON puro, JSON com texto ao redor e a palavra "null".
    Devolve dict, None, ou "invalido" se não der para entender.
    """
    texto = str(texto_llm or "").strip()
    if not texto:
        return None
    if texto.lower() == "null":
        return None
    inicio = texto.find("{")
    fim = texto.rfind("}") + 1
    if inicio < 0 or fim <= inicio:
        return "invalido"
    try:
        dados = json.loads(texto[inicio:fim])
    except Exception:
        return "invalido"
    if dados is None:
        return None
    if not isinstance(dados, dict):
        return "invalido"
    return dados


def _extrair_conhecimento_llm(pergunta_usuario: str, resposta_llm: str,
                              fonte_llm: str = "", llm_fn=None,
                              model_choice: str = "groq") -> dict | None:
    """Pede ao LLM Extrator o JSON estruturado, ou null.

    Devolve dict validado, None (nada útil) ou levanta ValueError
    só quando o extrator devolveu algo ilegível — nesse caso o
    chamador não grava nada.
    """
    prompt = (
        _PROMPT_EXTRATOR
        .replace("{pergunta}", str(pergunta_usuario or ""))
        .replace("{resposta}", str(resposta_llm or "")[:6000])
        .replace("{fonte}", str(fonte_llm or "llm"))
    )
    texto = _chamar_llm(
        prompt,
        system="Você é o Extrator de Conhecimento do Zeus. Responda só com JSON ou null.",
        llm_fn=llm_fn, model_choice=model_choice,
    )
    dados = _extrair_json_ou_null(texto)
    if dados == "invalido":
        return None
    if dados is None:
        return None
    # Validação mínima do JSON exigido pelo enunciado.
    if not str(dados.get("pergunta_chave") or "").strip():
        return None
    if not str(dados.get("conhecimento") or "").strip():
        return None
    dados.setdefault("topico", "")
    dados.setdefault("fonte_llm", fonte_llm or "")
    dados.setdefault("data", _hoje_iso())
    return dados


def aprender_com_llm(pergunta_usuario: str, resposta_llm: str,
                     fonte_llm: str = "", llm_fn=None, ler_memoria=None,
                     salvar_memoria=None, ensinar=None,
                     model_choice: str = "groq") -> dict:
    """Aprende automaticamente com uma resposta de outro LLM.

    Roda depois que o Zeus recebe uma resposta relevante.
    Devolve: {"aprendido": bool, "motivo": str, "item": dict|None}
    - aprendido=False + motivo explica por que não gravou
      (nada útil, duplicado, sensível, LLM/B2 indisponível).
    - Nunca levanta exceção para o fluxo do chat: erro vira
      retorno, para o chat nunca quebrar por causa do aprendizado.
    """
    if not (pergunta_usuario or "").strip():
        return {"aprendido": False, "motivo": "pergunta vazia", "item": None}
    if not (resposta_llm or "").strip():
        return {"aprendido": False, "motivo": "resposta vazia", "item": None}
    if len(str(resposta_llm).strip()) < 30:
        return {"aprendido": False, "motivo": "resposta curta demais para virar conhecimento", "item": None}
    try:
        item = _extrair_conhecimento_llm(
            pergunta_usuario, resposta_llm, fonte_llm=fonte_llm,
            llm_fn=llm_fn, model_choice=model_choice,
        )
    except Exception as e:
        return {"aprendido": False, "motivo": f"extrator falhou: {e}", "item": None}
    if item is None:
        return {"aprendido": False, "motivo": "extrator retornou null: nada novo e útil", "item": None}
    resultado = _salvar_conhecimento(
        item, ler_memoria=ler_memoria, salvar_memoria=salvar_memoria, ensinar=ensinar)
    return {"aprendido": bool(resultado.get("salvo")),
            "motivo": resultado.get("motivo", ""), "item": resultado.get("item")}


def aprender_com_llm_em_segundo_plano(pergunta_usuario: str, resposta_llm: str,
                                       fonte_llm: str = "", llm_fn=None,
                                       ler_memoria=None, salvar_memoria=None,
                                       ensinar=None, model_choice: str = "groq") -> threading.Thread:
    """Dispara aprender_com_llm() numa thread daemon (não trava o chat).

    Devolve a Thread, para quem quiser dar .join() em teste.
    O resultado fica em thread.resultado (dict) quando terminar.
    """
    def _trabalho():
        thread.resultado = aprender_com_llm(
            pergunta_usuario, resposta_llm, fonte_llm=fonte_llm,
            llm_fn=llm_fn, ler_memoria=ler_memoria,
            salvar_memoria=salvar_memoria, ensinar=ensinar,
            model_choice=model_choice,
        )

    thread = threading.Thread(target=_trabalho, daemon=True, name="zeus-auto-aprender")
    thread.resultado = {"aprendido": False, "motivo": "ainda rodando", "item": None}
    thread.start()
    return thread


# ------------------------------------------------------------
# 2. Recuperação inteligente (RAG simples)
# ------------------------------------------------------------
def buscar_top3(pergunta: str, ler_memoria=None, n: int = TOP_K) -> list:
    """Top 3 conhecimentos mais relevantes para a pergunta.

    Ranqueia por similaridade de palavras (mesma ideia do
    _zf_mem_sim do app.py). Só entram itens com score >= 0.20.
    Devolve lista de dicts, na ordem de relevância.
    """
    if not (pergunta or "").strip():
        return []
    try:
        fatos = _ler_memoria(ler_memoria=ler_memoria)
    except Exception:
        return []
    pontuados = sorted(
        ((_similaridade(pergunta, _texto_do_conhecimento(f)), f) for f in fatos or []),
        key=lambda x: x[0], reverse=True,
    )
    return [f for s, f in pontuados[:n] if s >= LIMIAR_RELEVANCIA]


def contexto_para_prompt(pergunta: str, ler_memoria=None, n: int = TOP_K) -> str:
    """Contexto pronto para injetar no system prompt do LLM principal.

    Devolve "" quando não há nada relevante — nesse caso o
    system prompt não muda.
    """
    relevantes = buscar_top3(pergunta, ler_memoria=ler_memoria, n=n)
    if not relevantes:
        return ""
    linhas = [
        "Use estes conhecimentos aprendidos anteriormente se forem relevantes, respondendo de forma natural:",
    ]
    for item in relevantes:
        topico = str(item.get("topico") or "").strip()
        prefixo = f"[{topico}] " if topico else ""
        linhas.append(f"- {prefixo}{_texto_do_conhecimento(item)}")
    return "\n".join(linhas)


# ------------------------------------------------------------
# 3. Atalho manual (compatibilidade com o que já existe)
# ------------------------------------------------------------
def processar_aprenda_manual(texto: str, ler_memoria=None, salvar_memoria=None,
                             ensinar=None) -> dict | None:
    """Processa "aprenda: pergunta => resposta". Devolve dict ou None.

    - None: o texto não é um comando aprenda: (o fluxo normal segue).
    - dict: {"aprendido": bool, "motivo": str, "item": dict|None}
    Aceita "aprenda:" com ou sem "zeus", e "=>" ou "->" como separador.
    """
    if not isinstance(texto, str):
        return None
    limpo = texto.strip()
    padrao = re.compile(r"^(?:zeus[,:]?\s*)?aprenda\s*:\s*(.+)$", re.IGNORECASE | re.DOTALL)
    m = padrao.match(limpo)
    if not m:
        return None
    corpo = m.group(1).strip()
    partes = re.split(r"\s*(?:=>|->)\s*", corpo, maxsplit=1)
    if len(partes) != 2 or not partes[0].strip() or not partes[1].strip():
        return {"aprendido": False,
                "motivo": "formato inválido. Use: aprenda: pergunta => resposta",
                "item": None}
    item = {
        "topico": "",
        "pergunta_chave": partes[0].strip(),
        "conhecimento": partes[1].strip(),
        "fonte_llm": "manual",
        "data": _hoje_iso(),
    }
    resultado = _salvar_conhecimento(
        item, ler_memoria=ler_memoria, salvar_memoria=salvar_memoria, ensinar=ensinar)
    return {"aprendido": bool(resultado.get("salvo")),
            "motivo": resultado.get("motivo", ""), "item": resultado.get("item")}


# ------------------------------------------------------------
# 4. Troca de conhecimento entre LLMs (Modo Estudo / Evolução)
# ------------------------------------------------------------
def ciclo_evolucao_llm(tema: str, llm_fn_especialista=None, llm_fn_revisor=None,
                       llm_fn_extrator=None, ler_memoria=None,
                       salvar_memoria=None, ensinar=None,
                       model_especialista: str = "groq",
                       model_revisor: str = "gemini") -> dict:
    """Consulta 2 LLMs sobre um tema, extrai o consenso e salva.

    - Especialista: responde o tema em profundidade.
    - Revisor: responde / revisa o mesmo tema, de forma independente.
    - Extrator: lê as duas respostas e devolve o consenso técnico
      em JSON, ou null se não houver consenso claro.
    Devolve: {"tema": ..., "consenso": dict|None, "aprendido": bool,
              "motivo": ..., "resposta_especialista": ..., "resposta_revisor": ...}
    """
    if not (tema or "").strip():
        return {"tema": tema, "consenso": None, "aprendido": False,
                "motivo": "tema vazio", "resposta_especialista": "",
                "resposta_revisor": ""}
    pergunta_especialista = (
        f"Explique em profundidade, com precisão técnica: {tema}. "
        "Seja direto, sem enrolação."
    )
    pergunta_revisor = (
        f"Explique com precisão técnica, apontando os pontos "
        f"essenciais e corrigindo erros comuns: {tema}."
    )
    resp_a = _chamar_llm(
        pergunta_especialista,
        system="Você é um especialista técnico. Responda com precisão.",
        llm_fn=llm_fn_especialista, model_choice=model_especialista,
    )
    resp_b = _chamar_llm(
        pergunta_revisor,
        system="Você é um revisor técnico. Responda com precisão e senso crítico.",
        llm_fn=llm_fn_revisor, model_choice=model_revisor,
    )
    if not resp_a.strip() or not resp_b.strip():
        return {"tema": tema, "consenso": None, "aprendido": False,
                "motivo": "um dos LLMs não respondeu",
                "resposta_especialista": resp_a, "resposta_revisor": resp_b}

    prompt_consenso = (
        _PROMPT_CONSENSO
        .replace("{tema}", str(tema))
        .replace("{resp_a}", resp_a[:6000])
        .replace("{resp_b}", resp_b[:6000])
    )
    texto_consenso = _chamar_llm(
        prompt_consenso,
        system="Você é o Revisor do Zeus. Responda só com JSON ou null.",
        llm_fn=llm_fn_extrator, model_choice=model_revisor,
    )
    dados = _extrair_json_ou_null(texto_consenso)
    if dados == "invalido" or dados is None:
        return {"tema": tema, "consenso": None, "aprendido": False,
                "motivo": "sem consenso técnico claro entre os LLMs",
                "resposta_especialista": resp_a, "resposta_revisor": resp_b}
    if not str(dados.get("conhecimento") or "").strip():
        return {"tema": tema, "consenso": None, "aprendido": False,
                "motivo": "consenso vazio",
                "resposta_especialista": resp_a, "resposta_revisor": resp_b}
    dados.setdefault("topico", str(tema)[:120])
    dados.setdefault("pergunta_chave", str(tema))
    dados.setdefault("fonte_llm", "especialista+revisor")
    dados.setdefault("data", _hoje_iso())

    resultado = _salvar_conhecimento(
        dados, ler_memoria=ler_memoria, salvar_memoria=salvar_memoria, ensinar=ensinar)
    return {"tema": tema, "consenso": dados,
            "aprendido": bool(resultado.get("salvo")),
            "motivo": resultado.get("motivo", ""),
            "resposta_especialista": resp_a, "resposta_revisor": resp_b}


# ------------------------------------------------------------
# 5. Teste unitário simples (sem B2, sem LLM real, sem rede)
# ------------------------------------------------------------
if __name__ == "__main__":
    import tempfile

    print("=== Zeus — auto_aprendizado.py: teste unitário (simulado) ===")
    falhas = []

    def _check(nome, condicao, detalhe=""):
        status = "OK  " if condicao else "FALHOU"
        print(f"[{status}] {nome}" + (f" — {detalhe}" if detalhe else ""))
        if not condicao:
            falhas.append(nome)

    # --- Storage em arquivo temporário (prova de persistência real) ---
    pasta_tmp = tempfile.mkdtemp(prefix="zeus_auto_teste_")
    arquivo_teste = os.path.join(pasta_tmp, "fatos.json")
    memoria = {"fatos": []}

    def ler_teste():
        return list(memoria["fatos"])

    def salvar_teste(fatos):
        memoria["fatos"] = list(fatos)
        _salvar_memoria_arquivo(memoria["fatos"], arquivo_teste)

    # --- LLM simulado: extrator ---
    def llm_extrator_simulado(prompt, system=None):
        # Se a pergunta for sobre saudação, não há nada durável: null.
        if "oi" in prompt.lower() and "tudo bem" in prompt.lower():
            return "null"
        return json.dumps({
            "topico": "Bitcoin",
            "pergunta_chave": "O que é o halving do Bitcoin?",
            "conhecimento": "O halving do Bitcoin reduz pela metade a recompensa por bloco minerado, aproximadamente a cada 4 anos.",
            "fonte_llm": "groq-simulado",
            "data": "2026-12-06",
        }, ensure_ascii=False)

    # (a) Aprender com uma resposta simulada de LLM
    r1 = aprender_com_llm(
        "O que é o halving do Bitcoin?",
        "O halving do Bitcoin é um evento que reduz pela metade a recompensa "
        "dos mineradores, e acontece aproximadamente a cada 4 anos, controlando "
        "a emissão de novos bitcoins.",
        fonte_llm="groq-simulado", llm_fn=llm_extrator_simulado,
        ler_memoria=ler_teste, salvar_memoria=salvar_teste,
    )
    _check("(a) aprender_com_llm aprendeu", r1.get("aprendido") is True, r1.get("motivo", ""))
    _check("(a) item tem o formato JSON exigido",
           isinstance(r1.get("item"), dict)
           and r1["item"].get("pergunta_chave")
           and r1["item"].get("conhecimento")
           and r1["item"].get("topico") == "Bitcoin"
           and r1["item"].get("fonte_llm") == "groq-simulado")

    # (b) Salvar no arquivo/storage + anti-duplicação + null não salva lixo
    _check("(b) 1 fato salvo no storage", len(ler_teste()) == 1, f"{len(ler_teste())} fato(s)")
    _check("(b) arquivo fatos.json existe no disco", os.path.exists(arquivo_teste))
    with open(arquivo_teste, "r", encoding="utf-8") as f:
        em_disco = json.load(f)
    _check("(b) arquivo em disco tem o fato (formato p/r compatível)",
           len(em_disco) == 1 and em_disco[0].get("p") and em_disco[0].get("r")
           and em_disco[0].get("topico") == "Bitcoin")

    r_dup = aprender_com_llm(
        "O que é o halving do Bitcoin?",
        "O halving reduz pela metade a recompensa por bloco minerado, a cada 4 anos.",
        fonte_llm="groq-simulado", llm_fn=llm_extrator_simulado,
        ler_memoria=ler_teste, salvar_memoria=salvar_teste,
    )
    _check("(b) duplicado NÃO foi gravado de novo",
           r_dup.get("aprendido") is False and len(ler_teste()) == 1, r_dup.get("motivo", ""))

    r_null = aprender_com_llm(
        "Oi, tudo bem?",
        "Oi! Tudo bem sim, estou aqui para conversar com você hoje, e com você, tudo bem por aí?",
        fonte_llm="groq-simulado", llm_fn=llm_extrator_simulado,
        ler_memoria=ler_teste, salvar_memoria=salvar_teste,
    )
    _check("(b) extrator null não salva lixo",
           r_null.get("aprendido") is False and len(ler_teste()) == 1, r_null.get("motivo", ""))

    # (c) Recuperar em uma nova consulta (RAG top 3 + contexto no prompt)
    top3 = buscar_top3("Como funciona o halving do Bitcoin?", ler_memoria=ler_teste)
    _check("(c) buscar_top3 encontrou o conhecimento", len(top3) == 1, f"{len(top3)} item(ns)")
    ctx = contexto_para_prompt("Como funciona o halving do Bitcoin?", ler_memoria=ler_teste)
    _check("(c) contexto injeta no system prompt, de forma natural",
           "Use estes conhecimentos aprendidos anteriormente se forem relevantes, respondendo de forma natural" in ctx
           and "halving" in ctx.lower())

    # Atalho manual continua funcionando
    r_manual = processar_aprenda_manual(
        "aprenda: Qual é a capital do Brasil? => Brasília é a capital do Brasil.",
        ler_memoria=ler_teste, salvar_memoria=salvar_teste,
    )
    _check("manual aprenda: ... => ... funciona",
           r_manual is not None and r_manual.get("aprendido") is True)
    _check("manual não é confundido com pergunta normal",
           processar_aprenda_manual("Qual é a capital do Brasil?", ler_memoria=ler_teste) is None)

    # Ciclo de evolução: especialista + revisor -> consenso
    def llm_especialista(prompt, system=None):
        return "O halving reduz a recompensa por bloco pela metade, a cada 210 mil blocos."

    def llm_revisor(prompt, system=None):
        return "O halving corta a recompensa do minerador pela metade, aproximadamente a cada 4 anos."

    def llm_consenso(prompt, system=None):
        return json.dumps({
            "topico": "Bitcoin",
            "pergunta_chave": "O que é o halving do Bitcoin?",
            "conhecimento": "O halving reduz pela metade a recompensa por bloco, a cada 210 mil blocos, cerca de 4 anos.",
            "fonte_llm": "especialista+revisor",
            "data": "2026-12-06",
        }, ensure_ascii=False)

    r_ciclo = ciclo_evolucao_llm(
        "halving do Bitcoin",
        llm_fn_especialista=llm_especialista, llm_fn_revisor=llm_revisor,
        llm_fn_extrator=llm_consenso, ler_memoria=ler_teste, salvar_memoria=salvar_teste,
    )
    # O consenso é parecido com o fato já salvo, então pode ser
    # duplicado (não salvo) — o importante é o consenso existir.
    _check("ciclo_evolucao_llm extraiu consenso",
           isinstance(r_ciclo.get("consenso"), dict) and "halving" in str(r_ciclo["consenso"].get("conhecimento", "")).lower(),
           r_ciclo.get("motivo", ""))

    print(f"\nArquivo de teste: {arquivo_teste}")
    print(f"Total de fatos no storage: {len(ler_teste())}")
    if falhas:
        print(f"\nRESULTADO: {len(falhas)} teste(s) falharam: {', '.join(falhas)}")
        raise SystemExit(1)
    print("\nRESULTADO: todos os testes passaram.")
