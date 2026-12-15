# ============================================================
# ZEUS — zeus_memoria_treino.py
# Aprendizado por memória (primeiro passo, antes de fine-tuning)
#
# O que este módulo faz:
# - Lê conversas recentes e extrai só fatos duráveis
#   (preferências, regras e fatos sobre o usuário).
# - Dedupica contra memoria/fatos.json no Backblaze B2.
# - Consolida a memória (junta duplicados, guarda backup).
# - Devolve contexto de memória para injetar na resposta.
#
# O que ele NÃO faz:
# - Não faz fine-tuning, não baixa modelo local.
# - Não lê secrets.toml, não tem chave nenhuma aqui.
# - Não altera app.py. A integração é opcional (ver INTEGRACAO.md).
# - Não apaga memória quando o B2 ou a LLM falha: nesse caso
#   ele devolve um erro claro e não grava nada.
#
# Como usar no app.py (opcional): ver INTEGRACAO.md
# Como usar no GitHub Actions (já ativado): ver
# .github/workflows/zeus-aprendizado.yml (exemplo complementar)
# ============================================================
"""Aprendizado por memória do Zeus.

Reutiliza o que já existe no app.py:
- get_recent_context / add_message (banco local zeus_chat.db)
- get_llm_response (LLM com fallback)
- zf_mem_ler / zf_mem_ensinar / zf_mem_contexto (memoria/fatos.json no B2)
- zf_b2_put_v2 / zf_b2_get_v2 (escrita e leitura no B2)

Tudo pode ser injetado por parâmetro, para teste sem B2 e sem LLM.
Nenhuma função aqui depende de Streamlit (st.session_state).
"""

import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher

# ------------------------------------------------------------
# Constantes
# ------------------------------------------------------------
MEMORIA_KEY = "memoria/fatos.json"
MAX_NOVOS_POR_SESSAO = 5
MAX_FATOS = 500
LIMIAR_SIMILARIDADE = 0.65
DB_FILE = "zeus_chat.db"


def _gravacao_confirmada(resultado) -> bool:
    """Aceita somente os contratos de sucesso usados pelos escritores reais.

    zf_b2_put_v2 retorna (bool, detalhe); o escritor da rotina diária
    retorna um dict com ``ok``. None, tuplas vazias e retornos não
    reconhecidos não são prova de persistência.
    """
    if resultado is True:
        return True
    if isinstance(resultado, tuple) and resultado and resultado[0] is True:
        return True
    return isinstance(resultado, dict) and resultado.get("ok") is True


# Padrões que nunca viram fato de memória (dado sensível).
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
    r"\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}",  # número de cartão
]

# Palavras que indicam substituição explícita de um fato antigo.
MARCADORES_SUBSTITUICAO = [
    "agora",
    "não mais",
    "nao mais",
    "mudou",
    "troquei",
    "prefiro agora",
    "em vez de",
    "ao invés de",
    "a partir de agora",
]


# ------------------------------------------------------------
# Utilidades (só biblioteca padrão)
# ------------------------------------------------------------
def _normalizar(txt: str) -> str:
    """Minúsculas, sem acento, só letras/números/espaços."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _similaridade(a: str, b: str) -> float:
    """Similaridade simples: metade Jaccard de palavras, metade texto.

    Mesmo estilo do _zf_mem_sim que já existe no app.py.
    """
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
    """True se o texto parece conter senha, chave, token ou documento."""
    baixo = str(txt or "").lower()
    return any(re.search(p, baixo) for p in PADROES_SENSIVEIS)


def _texto_do_fato(fato: dict) -> str:
    """Texto único de um fato, no formato usado em memoria/fatos.json.

    Aceita os dois formatos: {"p", "r"} (o do B2) e
    {"pergunta", "resposta"} (o que a extração devolve).
    """
    fato = fato or {}
    p = fato.get("p") or fato.get("pergunta") or fato.get("fato") or ""
    r = fato.get("r") or fato.get("resposta") or fato.get("regra") or ""
    if r and r != p:
        return f"{p} => {r}"
    return str(p)


def _eh_duplicado(novo_texto: str, fatos_existentes: list) -> bool:
    """True se já existe um fato parecido demais com o novo."""
    for fato in fatos_existentes or []:
        if _similaridade(novo_texto, _texto_do_fato(fato)) >= LIMIAR_SIMILARIDADE:
            return True
    return False


# ------------------------------------------------------------
# Acesso ao app.py (preguiçoso, para não quebrar sem Streamlit)
# ------------------------------------------------------------
def _carregar_funcoes_do_app():
    """Tenta importar as funções do app.py. Devolve dict, pode ser vazio.

    No repositório, o arquivo se chama app.py. Aqui, na pasta de
    trabalho, ele está como app_original.py — por isso tentamos
    os dois nomes. Não lê secrets e não importa Streamlit aqui.
    """
    # No Streamlit, o app.py roda como __main__: usar as funções dele
    # direto evita reimportar "app" (o que executaria o app de novo).
    # Só vale se __main__ for mesmo o app (tem get_llm_response).
    try:
        import sys

        principal = sys.modules.get("__main__")
        if principal is not None and hasattr(principal, "get_llm_response"):
            funcoes = {
                "get_recent_context": getattr(principal, "get_recent_context", None),
                "get_llm_response": getattr(principal, "get_llm_response", None),
                "zf_mem_ler": getattr(principal, "zf_mem_ler", None),
                "zf_mem_ensinar": getattr(principal, "zf_mem_ensinar", None),
                "zf_mem_contexto": getattr(principal, "zf_mem_contexto", None),
                "zf_b2_put_v2": getattr(principal, "zf_b2_put_v2", None),
                "zf_b2_get_v2": getattr(principal, "zf_b2_get_v2", None),
            }
            if any(v is not None for v in funcoes.values()):
                return funcoes
    except Exception:
        pass
    for nome_modulo in ("app", "app_original"):
        try:
            import importlib

            modulo = importlib.import_module(nome_modulo)
            return {
                "get_recent_context": getattr(modulo, "get_recent_context", None),
                "get_llm_response": getattr(modulo, "get_llm_response", None),
                "zf_mem_ler": getattr(modulo, "zf_mem_ler", None),
                "zf_mem_ensinar": getattr(modulo, "zf_mem_ensinar", None),
                "zf_mem_contexto": getattr(modulo, "zf_mem_contexto", None),
                "zf_b2_put_v2": getattr(modulo, "zf_b2_put_v2", None),
                "zf_b2_get_v2": getattr(modulo, "zf_b2_get_v2", None),
            }
        except Exception:
            continue
    return {}


def _ler_historico_local(session_id: str, limite: int = 20) -> list:
    """Lê o histórico do banco local, sem passar pelo Streamlit.

    Fallback usado quando get_recent_context não está disponível
    (por exemplo, no GitHub Actions). Devolve lista de
    {"role": ..., "content": ...}, na ordem da conversa.
    """
    try:
        conn = sqlite3.connect(DB_FILE, timeout=10)
        try:
            linhas = conn.execute(
                "SELECT role, content FROM messages "
                "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limite),
            ).fetchall()
        finally:
            conn.close()
        return [{"role": r[0], "content": r[1]} for r in reversed(linhas)]
    except Exception:
        return []


def _listar_sessoes_recentes(limite_sessoes: int = 5) -> list:
    """Sessões com conversa mais recente, pelo banco local."""
    try:
        conn = sqlite3.connect(DB_FILE, timeout=10)
        try:
            linhas = conn.execute(
                "SELECT session_id FROM messages "
                "GROUP BY session_id ORDER BY MAX(id) DESC LIMIT ?",
                (limite_sessoes,),
            ).fetchall()
        finally:
            conn.close()
        return [r[0] for r in linhas if r and r[0]]
    except Exception:
        return []


def _ler_memoria_b2(ler_memoria=None, ler_b2=None) -> list:
    """Lê memoria/fatos.json. Erro de leitura vira lista vazia só
    quando o arquivo ainda não existe; erro real é avisado pelo
    chamador (nunca apagamos memória por causa dele)."""
    if ler_memoria is not None:
        try:
            return list(ler_memoria() or [])
        except FileNotFoundError:
            return []
        except Exception:
            raise
    funcoes = _carregar_funcoes_do_app()
    if funcoes.get("zf_mem_ler"):
        try:
            return list(funcoes["zf_mem_ler"]() or [])
        except FileNotFoundError:
            return []
    ler = ler_b2 or funcoes.get("zf_b2_get_v2")
    if ler is None:
        return []
    try:
        bruto = ler(MEMORIA_KEY)
        if isinstance(bruto, bytes):
            bruto = bruto.decode("utf-8")
        dados = json.loads(bruto)
        return list(dados or [])
    except FileNotFoundError:
        return []
    except Exception:
        raise


# ------------------------------------------------------------
# 1. Extrair fatos de uma conversa
# ------------------------------------------------------------
_PROMPT_EXTRACAO = (
    "Você vai extrair fatos DURÁVEIS de uma conversa com o usuário.\n"
    "Fato durável é: preferência, regra, gosto, objetivo ou fato "
    "sobre o usuário que vai continuar valendo depois.\n"
    "Ignore perguntas pontuais, piadas, assuntos passageiros e "
    "qualquer dado sensível (senha, chave, token, documento).\n"
    "Devolva SÓ uma lista JSON, sem texto fora dela, neste formato:\n"
    '[{"pergunta": "o que o usuário disse, em poucas palavras", '
    '"resposta": "o fato ou regra, em uma frase"}]\n'
    "No máximo 5 itens. Se não houver nada durável, devolva [].\n\n"
    "Conversa:\n{conversa}"
)


def _extrair_fatos_por_regras(mensagens: list) -> list:
    """Fallback sem LLM: só frases do usuário que soam duráveis.

    Usado no dry-run e quando a LLM não responde. É conservador:
    prefere não extrair nada a inventar um fato.
    """
    padroes = [
        r"eu (prefiro|gosto|amo|odeio|quero|não quero|nao quero)",
        r"lembre(-se)? (que|de)",
        r"meu nome é",
        r"sempre",
        r"nunca",
        r"não (gosto|quero|faça|faca)",
        r"de agora em diante",
    ]
    fatos = []
    for msg in mensagens or []:
        if (msg or {}).get("role") != "user":
            continue
        texto = str(msg.get("content") or "").strip()
        if len(texto) < 10 or len(texto) > 300:
            continue
        if _tem_dado_sensivel(texto):
            continue
        if any(re.search(p, texto.lower()) for p in padroes):
            fatos.append({"pergunta": texto[:120], "resposta": texto[:200]})
        if len(fatos) >= MAX_NOVOS_POR_SESSAO:
            break
    return fatos


def _extrair_fatos_com_llm(mensagens: list, session_id: str, llm_fn=None) -> list:
    """Pede à LLM os fatos duráveis. Devolve lista de dicts.

    llm_fn, quando dada, deve aceitar (prompt) e devolver texto.
    Sem ela, usa get_llm_response do app.py, que já tem fallback
    entre provedores. Se a LLM falhar, usa as regras locais.
    """
    conversa = "\n".join(
        f"{(m or {}).get('role', '')}: {(m or {}).get('content', '')}"
        for m in mensagens or []
    )
    if not conversa.strip():
        return []
    prompt = _PROMPT_EXTRACAO.replace("{conversa}", conversa[:6000])
    texto = ""
    try:
        if llm_fn is not None:
            texto = str(llm_fn(prompt) or "")
        else:
            funcoes = _carregar_funcoes_do_app()
            chamar = funcoes.get("get_llm_response")
            if chamar is None:
                return _extrair_fatos_por_regras(mensagens)
            # get_llm_response devolve (ok, texto, provedor, erros).
            resultado = chamar(session_id, prompt, "groq", system=(
                "Você extrai fatos duráveis de conversas. "
                "Responda só com JSON."
            ), use_history=False)
            if isinstance(resultado, tuple) and len(resultado) >= 2:
                ok, texto = bool(resultado[0]), str(resultado[1] or "")
                if not ok:
                    return _extrair_fatos_por_regras(mensagens)
            else:
                texto = str(resultado or "")
    except Exception:
        return _extrair_fatos_por_regras(mensagens)

    # A LLM pode devolver JSON com texto ao redor: pegamos o trecho [...].
    try:
        inicio = texto.find("[")
        fim = texto.rfind("]") + 1
        if inicio < 0 or fim <= inicio:
            return _extrair_fatos_por_regras(mensagens)
        dados = json.loads(texto[inicio:fim])
    except Exception:
        return _extrair_fatos_por_regras(mensagens)

    fatos = []
    for item in dados if isinstance(dados, list) else []:
        if not isinstance(item, dict):
            continue
        pergunta = str(item.get("pergunta") or item.get("fato") or "").strip()
        resposta = str(item.get("resposta") or item.get("regra") or pergunta).strip()
        if not pergunta or not resposta:
            continue
        if _tem_dado_sensivel(pergunta + " " + resposta):
            continue
        fatos.append({"pergunta": pergunta[:200], "resposta": resposta[:300]})
        if len(fatos) >= MAX_NOVOS_POR_SESSAO:
            break
    return fatos


def aprender_da_conversa(session_id: str, limite: int = 20, llm_fn=None,
                         ler_memoria=None, ensinar=None,
                         obter_historico=None, dry_run: bool = False) -> dict:
    """Aprende com uma sessão e guarda só os fatos novos no B2.

    Parâmetros opcionais servem para teste (injeção de dependência).
    Sem B2 disponível, devolve erro claro e não grava nada.
    Em dry_run, só diz o que aprenderia, sem gravar.
    """
    if not session_id:
        return {"session_id": session_id, "erro": "session_id vazio.",
                "analisadas": 0, "candidatas": 0, "novas": 0, "ignoradas": 0}

    if obter_historico is not None:
        mensagens = list(obter_historico(session_id, limite) or [])
    else:
        funcoes = _carregar_funcoes_do_app()
        if funcoes.get("get_recent_context"):
            try:
                mensagens = list(funcoes["get_recent_context"](session_id, limite) or [])
            except Exception:
                mensagens = _ler_historico_local(session_id, limite)
        else:
            mensagens = _ler_historico_local(session_id, limite)

    if not mensagens:
        return {"session_id": session_id, "analisadas": 0, "candidatas": 0,
                "novas": 0, "ignoradas": 0, "novos_fatos": [],
                "aviso": "Nenhuma mensagem encontrada para essa sessão."}

    candidatos = _extrair_fatos_com_llm(mensagens, session_id, llm_fn=llm_fn)

    try:
        existentes = _ler_memoria_b2(ler_memoria=ler_memoria)
    except Exception as e:
        # Sem conseguir ler a memória, não gravamos nada: gravar às
        # cegas poderia duplicar ou sobrescrever o que já existe.
        return {"session_id": session_id, "analisadas": len(mensagens),
                "candidatas": len(candidatos), "novas": 0,
                "ignoradas": len(candidatos), "novos_fatos": [],
                "erro": f"Não consegui ler a memória no B2: {e}"}

    novos, ignorados = [], 0
    for fato in candidatos:
        texto = _texto_do_fato(fato)
        if _eh_duplicado(texto, existentes):
            ignorados += 1
            continue
        novos.append(fato)

    salvos = []
    if not dry_run and novos:
        salvar = ensinar
        if salvar is None:
            funcoes = _carregar_funcoes_do_app()
            salvar = funcoes.get("zf_mem_ensinar")
        if salvar is None:
            return {"session_id": session_id, "analisadas": len(mensagens),
                    "candidatas": len(candidatos), "novas": 0,
                    "ignoradas": len(candidatos), "novos_fatos": [],
                    "erro": "B2 indisponível: zf_mem_ensinar não encontrada. "
                            "Nada foi gravado."}
        for fato in novos:
            try:
                pergunta = fato.get("pergunta") or fato.get("p") or ""
                resposta = fato.get("resposta") or fato.get("r") or pergunta
                resultado = salvar(pergunta, resposta)
                confirmado = (resultado is True or
                              (isinstance(resultado, tuple) and bool(resultado) and resultado[0] is True) or
                              (isinstance(resultado, str) and resultado.startswith("Aprendido e guardado no cofre")))
                if not confirmado:
                    raise RuntimeError(f"Gravacao nao confirmada: {resultado}")
                salvos.append(fato)
            except Exception as e:
                return {"session_id": session_id, "analisadas": len(mensagens),
                        "candidatas": len(candidatos), "novas": len(salvos),
                        "ignoradas": ignorados + len(novos) - len(salvos),
                        "novos_fatos": salvos,
                        "erro": f"Falha ao gravar no B2: {e}"}

    return {"session_id": session_id, "analisadas": len(mensagens),
            "candidatas": len(candidatos),
            "novas": len(novos) if dry_run else len(salvos),
            "ignoradas": ignorados,
            "novos_fatos": novos,
            "dry_run": bool(dry_run)}


# ------------------------------------------------------------
# 2. Consolidar a memória
# ------------------------------------------------------------
def _eh_substituicao(novo: dict, antigo: dict) -> bool:
    """True só quando o fato novo diz, explicitamente, que mudou.

    Exige similaridade alta + marcador de mudança no texto novo.
    Sem isso, fatos parecidos são só duplicados, não contradição.
    """
    texto_novo = _texto_do_fato(novo).lower()
    if not any(m in texto_novo for m in MARCADORES_SUBSTITUICAO):
        return False
    return _similaridade(_texto_do_fato(novo), _texto_do_fato(antigo)) >= 0.5


def consolidar_memoria(ler_memoria=None, salvar_memoria=None,
                       gravar_b2=None, dry_run: bool = False) -> dict:
    """Junta duplicados e remove só o fato antigo substituído.

    Faz backup versionado ANTES de regravar. Se o backup ou a
    leitura falhar, não regrava nada. Devolve o resumo da operação.
    """
    try:
        fatos = _ler_memoria_b2(ler_memoria=ler_memoria)
    except Exception as e:
        return {"antes": 0, "depois": 0, "removidos": 0, "backup": "",
                "erro": f"Não consegui ler a memória no B2: {e}"}
    if not fatos:
        return {"antes": 0, "depois": 0, "removidos": 0, "backup": "",
                "aviso": "Memória vazia, nada para consolidar."}

    # Ordena do mais antigo para o mais novo (o "ts" manda).
    fatos_ordenados = sorted(fatos, key=lambda f: str(f.get("ts", "")))

    mantidos = []
    removidos = 0
    for fato in fatos_ordenados:
        texto = _texto_do_fato(fato)
        duplicado_de = None
        substituido = None
        for existente in mantidos:
            if _similaridade(texto, _texto_do_fato(existente)) >= LIMIAR_SIMILARIDADE:
                duplicado_de = existente
                break
            if _eh_substituicao(fato, existente):
                substituido = existente
                break
        if duplicado_de is not None:
            # Duplicado: fica só o mais novo (o fato atual).
            mantidos.remove(duplicado_de)
            mantidos.append(fato)
            removidos += 1
        elif substituido is not None:
            # Contradição explícita do usuário: sai o antigo.
            mantidos.remove(substituido)
            mantidos.append(fato)
            removidos += 1
        else:
            mantidos.append(fato)

    mantidos = mantidos[-MAX_FATOS:]
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    backup_key = f"memoria/fatos_backup_{agora}.json"

    if dry_run:
        return {"antes": len(fatos), "depois": len(mantidos),
                "removidos": removidos, "backup": backup_key,
                "dry_run": True}

    # 1) Backup primeiro. Se falhar, aborta sem regravar.
    gravar = gravar_b2
    if gravar is None:
        funcoes = _carregar_funcoes_do_app()
        gravar = funcoes.get("zf_b2_put_v2")
    if gravar is None:
        return {"antes": len(fatos), "depois": len(fatos),
                "removidos": 0, "backup": "",
                "erro": "B2 indisponível: não consegui fazer o backup. "
                        "Nada foi regravado."}
    try:
        resultado = gravar(backup_key, json.dumps(fatos, ensure_ascii=False, indent=1),
                           "application/json; charset=utf-8")
        if not _gravacao_confirmada(resultado):
            raise RuntimeError("backup sem confirmação positiva verificável")
    except Exception as e:
        return {"antes": len(fatos), "depois": len(fatos),
                "removidos": 0, "backup": "",
                "erro": f"Falha no backup no B2: {e}. Nada foi regravado."}

    # 2) Só agora regrava a memória consolidada.
    try:
        if salvar_memoria is not None:
            resultado = salvar_memoria(mantidos)
        else:
            resultado = gravar(MEMORIA_KEY, json.dumps(mantidos, ensure_ascii=False, indent=1),
                               "application/json; charset=utf-8")
        if not _gravacao_confirmada(resultado):
            raise RuntimeError("regravação sem confirmação positiva verificável")
    except Exception as e:
        return {"antes": len(fatos), "depois": len(fatos),
                "removidos": 0, "backup": backup_key,
                "erro": f"Backup feito em {backup_key}, mas a regravação "
                        f"falhou: {e}. A memória antiga continua no B2."}

    return {"antes": len(fatos), "depois": len(mantidos),
            "removidos": removidos, "backup": backup_key}


# ------------------------------------------------------------
# 3. Contexto de memória para a resposta
# ------------------------------------------------------------
def contexto_para_resposta(pergunta: str, n: int = 4,
                          contexto_fn=None, ler_memoria=None) -> str:
    """Contexto de memória mais relevante para injetar no prompt.

    Reutiliza zf_mem_contexto quando disponível; senão, ranqueia
    os fatos por similaridade com a pergunta.
    """
    if not (pergunta or "").strip():
        return ""
    if contexto_fn is not None:
        try:
            return str(contexto_fn(pergunta, n) or "")
        except Exception:
            pass
    funcoes = _carregar_funcoes_do_app()
    if funcoes.get("zf_mem_contexto"):
        try:
            return str(funcoes["zf_mem_contexto"](pergunta, n) or "")
        except Exception:
            pass
    try:
        fatos = _ler_memoria_b2(ler_memoria=ler_memoria)
    except Exception:
        return ""
    if not fatos:
        return ""
    pontuados = sorted(
        ((_similaridade(pergunta, _texto_do_fato(f)), f) for f in fatos),
        key=lambda x: x[0], reverse=True,
    )
    uteis = [f for s, f in pontuados[:n] if s >= 0.2]
    if not uteis:
        return ""
    linhas = ["[MEMORIA ENSINADA PELO CRIADOR - PRIORIZAR]"]
    for f in uteis:
        linhas.append(f"- {_texto_do_fato(f)}")
    return "\n".join(linhas)


# ------------------------------------------------------------
# 4. Rotina autônoma (para agendador externo, ex.: GitHub Actions)
# ------------------------------------------------------------
def rotina_aprendizado_autonomo(session_ids=None, limite_por_sessao: int = 20,
                                dry_run: bool = False, llm_fn=None,
                                ler_memoria=None, ensinar=None,
                                obter_historico=None) -> dict:
    """Roda o aprendizado para as sessões recentes e consolida.

    Não usa Streamlit nem st.session_state. Pode ser chamada por
    um agendador externo (GitHub Actions) com um comando simples:
        python -c "from zeus_memoria_treino import rotina_aprendizado_autonomo; print(rotina_aprendizado_autonomo())"
    Devolve um resumo em dict, pronto para imprimir ou registrar.
    """
    if session_ids is None:
        session_ids = _listar_sessoes_recentes(5)
    if not session_ids:
        return {"sessoes": 0, "novas": 0, "erro":
                "Nenhuma sessão recente encontrada no banco local "
                "(zeus_chat.db). Nada foi aprendido."}

    total_novas = 0
    detalhes = []
    for sid in session_ids:
        resultado = aprender_da_conversa(
            sid, limite=limite_por_sessao, llm_fn=llm_fn,
            ler_memoria=ler_memoria, ensinar=ensinar,
            obter_historico=obter_historico, dry_run=dry_run,
        )
        total_novas += int(resultado.get("novas", 0))
        detalhes.append(resultado)
        if resultado.get("erro"):
            # Erro de B2/LLM numa sessão não apaga o resto: segue
            # para a próxima e registra o erro no resumo.
            continue

    consolidacao = consolidar_memoria(
        ler_memoria=ler_memoria, dry_run=dry_run)
    return {"sessoes": len(session_ids), "novas": total_novas,
            "consolidacao": consolidacao, "detalhes": detalhes,
            "dry_run": bool(dry_run)}


# ------------------------------------------------------------
# 5. Teste seco (dry-run): só imprime o que aprenderia
# ------------------------------------------------------------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Zeus — teste seco do aprendizado por memória "
                    "(não grava nada no B2).")
    parser.add_argument("--session", default=None,
                        help="ID de uma sessão para testar (padrão: as 5 mais recentes).")
    parser.add_argument("--limite", type=int, default=20,
                        help="Mensagens por sessão (padrão: 20).")
    parser.add_argument("--consolidar", action="store_true",
                        help="Mostra também o que a consolidação faria.")
    args = parser.parse_args()

    sessoes = [args.session] if args.session else _listar_sessoes_recentes(5)
    print("=== Zeus — aprendizado por memória (DRY-RUN, sem gravar no B2) ===")
    print(f"Sessões: {sessoes or 'nenhuma encontrada no banco local'}")
    if not sessoes:
        print("Dica: rode com --session <id> ou a partir da pasta do app, "
              "onde está o zeus_chat.db.")
    else:
        resumo = rotina_aprendizado_autonomo(
            session_ids=sessoes, limite_por_sessao=args.limite, dry_run=True)
        print(f"Sessões analisadas: {resumo.get('sessoes')}")
        print(f"Fatos novos que seriam salvos: {resumo.get('novas')}")
        for detalhe in resumo.get("detalhes", []):
            print(f"- {detalhe.get('session_id')}: "
                  f"{detalhe.get('analisadas', 0)} mensagens, "
                  f"{detalhe.get('candidatas', 0)} candidatas, "
                  f"{detalhe.get('novas', 0)} novas, "
                  f"{detalhe.get('ignoradas', 0)} ignoradas"
                  + (f" — erro: {detalhe['erro']}" if detalhe.get("erro") else "")
                  + (f" — aviso: {detalhe['aviso']}" if detalhe.get("aviso") else ""))
            for fato in detalhe.get("novos_fatos", []):
                print(f"    • {_texto_do_fato(fato)}")
        if args.consolidar:
            cons = resumo.get("consolidacao", {})
            print(f"Consolidação (dry-run): {cons.get('antes', 0)} -> "
                  f"{cons.get('depois', 0)} fatos, "
                  f"{cons.get('removidos', 0)} removidos, "
                  f"backup seria {cons.get('backup', '')}"
                  + (f" — erro: {cons['erro']}" if cons.get("erro") else ""))
    print("Fim do dry-run. Nada foi gravado no B2.")
