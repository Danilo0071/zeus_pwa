# ============================================================
# ZEUS 3.0 - app.py
# CHAVES: nunca coloque no código. Use .streamlit/secrets.toml (e adicione ao .gitignore)
# ou Settings > Secrets no Streamlit Cloud:
#   GROQ_API_KEY = "..."          GEMINI_API_KEY = "..."
#   ANTHROPIC_API_KEY = "..."     HUGGINGFACE_API_KEY = "..."
#   GITHUB_API_KEY = "..."        (token com acesso ao GitHub Models)
#   DEEPINFRA_API_KEY = "..."     (deepinfra.com/dash/api_keys: Dolphin, imagem e edição de foto)
#   OPENROUTER_API_KEY = "..."    (openrouter.ai/keys)
#   GITHUB_USER = "..."  GITHUB_REPO = "..."   (auto-evolução: token com Contents: Read and write)
# Opcionais (busca Google oficial): GOOGLE_API_KEY e GOOGLE_CSE_ID
# Dependências: streamlit requests edge-tts duckduckgo-search huggingface_hub openai
# ============================================================
import ast
import asyncio
import base64
import hashlib
import importlib
import inspect
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unicodedata
import zipfile
from datetime import datetime, timezone
from datetime import datetime as _dtm, timezone as _tzn
from difflib import SequenceMatcher as _SM
from email.message import EmailMessage as _EmailMessage
from email.utils import parseaddr as _parseaddr

import requests
import csv as _csv
import html as _html
import smtplib as _smtplib
import ssl as _ssl
import unicodedata as _u
import streamlit as st
import streamlit.components.v1 as components

try:
    from openai import OpenAI  # cliente OpenAI (usado para DeepInfra)
except ImportError:
    OpenAI = None

# Importação dinâmica das habilidades geradas pelo Zeus e do gerenciador do GitHub
try:
    import zeus_skills
except Exception:
    pass

try:
    from github_manager import salvar_no_github
except Exception:
    salvar_no_github = None

try:
    from cofre_b2 import salvar_texto, ler_texto, salvar_json, ler_json
except Exception:
    salvar_texto = None
    ler_texto = None
    salvar_json = None
    ler_json = None

# Módulos principais do Zeus (ações, roteamento/memória/web, agente e laboratório)
import zeus_acoes
processar_prompt = zeus_acoes.instalar(globals())

import zeus_roteador
zeus_roteador.instalar(globals())

try:
    import zeus_agente
    processar_prompt = zeus_agente.instalar(globals())
except Exception:
    pass

try:
    import zeus_lab
    processar_prompt = zeus_lab.instalar(globals())
except Exception:
    pass

# ============================================================
# APRENDIZADO POR MEMÓRIA — zeus_memoria_treino.py (2026-12-06)
# Import opcional: sem esse arquivo ao lado do app.py, o Zeus
# continua funcionando normalmente, só sem o aprendizado novo.
# Não lê secrets.toml, não tem chave nenhuma aqui, não faz
# fine-tuning e não baixa modelo local. Avatares não foram
# tocados por esta integração.
# ============================================================
try:
    import zeus_memoria_treino as _mem_treino
    ZEUS_MEMORIA_OK = True
except Exception:
    _mem_treino = None
    ZEUS_MEMORIA_OK = False


def _zf_memoria_llm(prompt_texto: str, session_id: str) -> str:
    """Chama a LLM do próprio app e devolve só o texto (para extrair fatos)."""
    try:
        resultado = get_llm_response(
            session_id, prompt_texto, "groq",
            system="Você extrai fatos duráveis de conversas. Responda só com JSON.",
            use_history=False,
        )
        if isinstance(resultado, tuple) and len(resultado) >= 2:
            return str(resultado[1] or "")
        return str(resultado or "")
    except Exception:
        return ""


def _zf_memoria_aprender(session_id: str) -> str:
    """Aprende com a sessão e grava só os fatos novos no B2. Nunca levanta erro."""
    if not ZEUS_MEMORIA_OK:
        return "❌ Aprendizado por memória indisponível: zeus_memoria_treino.py não está ao lado do app.py."
    try:
        res = _mem_treino.aprender_da_conversa(
            session_id, limite=20,
            llm_fn=lambda p: _zf_memoria_llm(p, session_id),
            ler_memoria=lambda: zf_mem_ler(),
            ensinar=zf_mem_ensinar,
            obter_historico=get_recent_context,
        )
    except Exception as e:
        return _zf_acess_erro(
            "Não consegui aprender com a memória.",
            tentado=['leitura das mensagens', 'chamada ao LLM'],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' para ver os comandos.",
            detalhe_tecnico=str(e),
        )
    if res.get("erro"):
        return f"❌ Aprendizado por memória: {res['erro']}"
    return (f"✅ Aprendizado por memória: {res.get('analisadas', 0)} mensagens analisadas, "
            f"{res.get('novas', 0)} fato(s) novo(s) guardado(s) no B2, "
            f"{res.get('ignoradas', 0)} ignorado(s) (duplicado ou sensível).")


def _zf_memoria_consolidar() -> str:
    """Junta duplicados na memória do B2, com backup antes de regravar."""
    if not ZEUS_MEMORIA_OK:
        return "❌ Aprendizado por memória indisponível: zeus_memoria_treino.py não está ao lado do app.py."
    try:
        res = _mem_treino.consolidar_memoria(
            ler_memoria=lambda: zf_mem_ler(), gravar_b2=zf_b2_put_v2)
    except Exception as e:
        return _zf_acess_erro(
            "Não consegui consolidar a memória.",
            tentado=['leitura da memória', 'gravação no B2'],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' para ver os comandos.",
            detalhe_tecnico=str(e),
        )
    if res.get("erro"):
        return f"❌ Consolidação da memória: {res['erro']}"
    return (f"✅ Memória consolidada: {res.get('antes', 0)} -> {res.get('depois', 0)} fatos, "
            f"{res.get('removidos', 0)} removido(s). Backup: {res.get('backup', '') or '—'}.")


def _zf_memoria_rotina() -> str:
    """Roda aprendizado nas 5 sessões mais recentes + consolidação (uso manual e GitHub Actions)."""
    if not ZEUS_MEMORIA_OK:
        return "❌ Aprendizado por memória indisponível: zeus_memoria_treino.py não está ao lado do app.py."
    try:
        sid = st.session_state.get("session_id", "zeus_master")
        res = _mem_treino.rotina_aprendizado_autonomo(
            llm_fn=lambda p: _zf_memoria_llm(p, sid),
            ler_memoria=lambda: zf_mem_ler(),
            ensinar=zf_mem_ensinar,
            obter_historico=get_recent_context,
        )
    except Exception as e:
        return _zf_acess_erro(
            "Não consegui rodar a rotina de aprendizado.",
            tentado=['leitura da memória', 'chamada ao LLM'],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' para ver os comandos.",
            detalhe_tecnico=str(e),
        )
    if res.get("erro"):
        return f"❌ Rotina de aprendizado: {res['erro']}"
    cons = res.get("consolidacao", {}) or {}
    return (f"✅ Rotina de aprendizado: {res.get('sessoes', 0)} sessão(ões), "
            f"{res.get('novas', 0)} fato(s) novo(s). "
            f"Consolidação: {cons.get('antes', 0)} -> {cons.get('depois', 0)} fatos.")
# ============================================================
# ============================================================
# AUTOAPRENDIZADO VIA LLMs — auto_aprendizado.py (2026-12-06)
# Import opcional: sem esse arquivo ao lado do app.py, o Zeus
# continua funcionando normalmente, só sem o autoaprendizado.
# Não lê secrets.toml, não tem chave nenhuma aqui, não faz
# fine-tuning e não baixa modelo local. Avatares não foram
# tocados por esta integração.
# ============================================================
try:
    # Garante que a pasta do app.py esteja no sys.path antes de importar:
    # no Streamlit Cloud o import direto já falhou silenciosamente (o que
    # deixava ZEUS_AUTO_OK=False e matava todos os comandos do bloco).
    _auto_dir = os.path.dirname(os.path.abspath(__file__))
    if _auto_dir and _auto_dir not in sys.path:
        sys.path.insert(0, _auto_dir)
    import auto_aprendizado as _auto_apr
    from auto_aprendizado import (
        aprender_com_llm_em_segundo_plano,
        contexto_para_prompt,
        processar_aprenda_manual,
        ciclo_evolucao_llm,
    )
    ZEUS_AUTO_OK = True
except Exception:
    _auto_apr = None
    aprender_com_llm_em_segundo_plano = None
    contexto_para_prompt = None
    processar_aprenda_manual = None
    ciclo_evolucao_llm = None
    ZEUS_AUTO_OK = False


# ============================================================
# Acessibilidade (pasta agentes/): respostas claras, versão
# simples, resumos, ajuda e legibilidade — zeus_acessibilidade.py;
# erros amigáveis e retry — zeus_resiliencia.py.
# Padrão igual ao do auto_aprendizado: import tolerante, flag
# ZEUS_ACESSIBILIDADE_OK, e nenhuma função aqui levanta erro para o app.
# ============================================================
try:
    import sys as _sys_acess
    import os as _os_acess
    _ACESS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _ACESS_DIR not in _sys_acess.path:
        _sys_acess.path.insert(0, _ACESS_DIR)
    from zeus_acessibilidade import (
        formatar_resposta_clara as _acess_formatar_resposta_clara,
        versao_simples as _acess_versao_simples,
        resumir_texto as _acess_resumir_texto,
        texto_ajuda as _acess_texto_ajuda,
        checar_legibilidade as _acess_checar_legibilidade,
    )
    from zeus_resiliencia import erro_amigavel as _acess_erro_amigavel
    ZEUS_ACESSIBILIDADE_OK = True
except Exception:
    _acess_formatar_resposta_clara = None
    _acess_versao_simples = None
    _acess_resumir_texto = None
    _acess_texto_ajuda = None
    _acess_checar_legibilidade = None
    _acess_erro_amigavel = None
    ZEUS_ACESSIBILIDADE_OK = False


def _zf_acess_resumo(texto: str) -> str:
    """Comando 'zeus resumo <texto>': resumo + pontos + próxima ação.

    Sem o módulo, devolve aviso. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ Recurso de resumo indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        _r = _acess_resumir_texto(texto or "")
    except Exception:
        return "❌ Não consegui resumir esse texto."
    if not _r.get("resumo"):
        return "❌ Não há texto suficiente para resumir."
    _linhas = ["Resumo: %s" % _r["resumo"]]
    for _p in (_r.get("pontos") or []):
        _linhas.append("• %s" % _p)
    if _r.get("acao"):
        _linhas.append("Próximo passo: %s" % _r["acao"])
    return "\n".join(_linhas)


def _zf_acess_simples(texto: str) -> str:
    """Reescreve um texto em linguagem simples (sem jargão, frases curtas).

    Sem o módulo, devolve o texto como está. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK or not (texto or "").strip():
        return texto or ""
    try:
        return _acess_versao_simples(texto)
    except Exception:
        return texto


def _zf_acess_ajuda() -> str:
    """Comando 'zeus ajuda': lista os comandos do dia a dia."""
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ Ajuda indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        _ajuda = _acess_texto_ajuda()
    except Exception:
        return "❌ Não consegui mostrar a ajuda agora."
    # Comandos da dark web entram aqui (e nao no modulo de
    # acessibilidade) para a ligacao ficar so no app.py.
    _linhas_dw = [
        "zeus darkweb <termo> — busca sites .onion na dark web",
        "zeus darkweb abrir <nº ou URL .onion> — abre a página e traz as informações",
    ]
    if "zeus ajuda — mostra esta lista de comandos" in _ajuda:
        return _ajuda.replace(
            "zeus ajuda — mostra esta lista de comandos",
            "\n".join(_linhas_dw) + "\nzeus ajuda — mostra esta lista de comandos",
        )
    return _ajuda + "\n" + "\n".join(_linhas_dw)


def _zf_acess_formatar(resposta: str) -> str:
    """Formata a resposta final do Zeus (resumo + detalhes).

    Textos curtos (até 400 caracteres) voltam como estão. Sem o módulo,
    devolve a resposta como está. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK or not (resposta or "").strip():
        return resposta
    if len(resposta) <= 400:
        return resposta
    try:
        return _acess_formatar_resposta_clara(resposta)
    except Exception:
        return resposta


def _zf_acess_erro(o_que_aconteceu: str, tentado=None, proximo_passo: str = "",
                   detalhe_tecnico: str = "") -> str:
    """Monta um erro amigável (o que aconteceu / tentado / próximo passo).

    Sem o módulo, devolve "❌ <o que aconteceu>". Nunca levanta erro e
    nunca inclui segredo (o módulo higieniza o detalhe técnico).
    """
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")
    try:
        return _acess_erro_amigavel(o_que_aconteceu, tentado=tentado,
                                    proximo_passo=proximo_passo,
                                    detalhe_tecnico=detalhe_tecnico)
    except Exception:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")


# ============================================================
# Agentes autônomos (pasta agentes/): GitHub + navegador +
# testes em sandbox + orquestrador com trava de Telegram.
# O orquestrador NUNCA commita sem CONFIRMAR <id> no Telegram.
# Padrão igual ao do auto_aprendizado: import tolerante, flag
# ZEUS_AGENTES_OK, e nenhuma função aqui levanta erro para o app.
# ============================================================
try:
    import sys as _sys_agentes
    import os as _os_agentes
    _AGENTES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _AGENTES_DIR not in _sys_agentes.path:
        _sys_agentes.path.insert(0, _AGENTES_DIR)
    from orquestrador_evolucao import OrquestradorEvolucao as _OrquestradorEvolucao
    from agente_github import GitHubClient as _GitHubClient
    ZEUS_AGENTES_OK = True
except Exception:
    _OrquestradorEvolucao = None
    _GitHubClient = None
    ZEUS_AGENTES_OK = False


def _zf_agentes_segredo(nome: str) -> str:
    """Lê um segredo de st.secrets (Streamlit Cloud) ou do ambiente. Nunca loga."""
    try:
        _v = st.secrets.get(nome)
        if _v:
            return str(_v).strip()
    except Exception:
        pass
    return str(os.environ.get(nome, "") or "").strip()


def _zf_agentes_llm(prompt: str, papel: str):
    """Adapta get_llm_response para o llm_fn(prompt, papel) do orquestrador.

    Retorna a tupla (ok, texto, provedor, erros) — o orquestrador aceita
    esse formato e extrai o texto. Nunca levanta erro.
    """
    try:
        return get_llm_response(
            st.session_state.session_id, prompt, "auto",
            system=("Você é um agente de evolução do chatbot Zeus. "
                    "Papel nesta chamada: %s. Responda SOMENTE com o JSON pedido." % papel),
            use_history=False,
        )
    except Exception as _e:
        return (False, "", "", [str(_e)])


def _zf_agentes_orquestrador():
    """Cria (e guarda em cache na sessão) o OrquestradorEvolucao. None se indisponível."""
    if not ZEUS_AGENTES_OK:
        return None
    _orc = st.session_state.get("_zf_orquestrador_evolucao")
    if _orc is not None:
        return _orc
    try:
        _token_gh = _zf_agentes_segredo("GITHUB_API_KEY") or _zf_agentes_segredo("GITHUB_TOKEN")
        _orc = _OrquestradorEvolucao(
            github_client=_GitHubClient(repo="Danilo0071/zeus_pwa", token=_token_gh or None),
            llm_fn=_zf_agentes_llm,
            ler_memoria=lambda: zf_mem_ler(),
            chat_id_autorizado=_zf_agentes_segredo("TELEGRAM_CHAT_ID") or None,
            token_telegram=_zf_agentes_segredo("TELEGRAM_BOT_TOKEN") or None,
            caminho_estado=os.path.join(_AGENTES_DIR, "propostas.json"),
        )
    except Exception:
        return None
    st.session_state["_zf_orquestrador_evolucao"] = _orc
    return _orc


def _zf_agentes_evoluir(tema: str) -> str:
    """Comando 'zeus evoluir <tema>': prepara a proposta e pede confirmação no Telegram.

    Pesquisa no GitHub, inspeciona o navegador e valida em sandbox — tudo em
    rascunho. NÃO commita nada: o commit só acontece após CONFIRMAR <id>.
    Pode demorar de 10 a 60 segundos (leituras + navegador + testes).
    """
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis: pasta agentes/ não encontrada ou import falhou."
    try:
        _prop = _orc.preparar_proposta(tema)
    except Exception as _e:
        return "❌ Falha ao preparar a proposta de evolução: %s" % _e
    if not isinstance(_prop, dict) or not _prop.get("id"):
        return "❌ O orquestrador não devolveu uma proposta válida."
    if _prop.get("status") == "falhou":
        return ("❌ Proposta %s nasceu com falha e NÃO foi enviada ao Telegram.\nMotivo: %s"
                % (_prop.get("id"), _prop.get("motivo", "")))
    _enviou = False
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_prop))
    except Exception:
        _enviou = False
    if not _enviou:
        return ("⚠️ Proposta %s preparada, mas o Telegram não confirmou o envio. "
                "Confira o token/chat e tente de novo." % _prop.get("id"))
    return ("🤖 Proposta de evolução %s pronta e enviada ao seu Telegram.\n"
            "Título: %s\nArquivos: %s\n"
            "Responda no Telegram com CONFIRMAR %s para aplicar, ou CANCELAR %s para descartar."
            % (_prop.get("id"), _prop.get("titulo", ""),
               ", ".join(a.get("path", "") for a in (_prop.get("arquivos") or [])),
               _prop.get("id"), _prop.get("id")))


def _zf_agentes_propostas() -> str:
    """Comando 'zeus propostas': lista as propostas pendentes no Telegram."""
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis."
    try:
        _lista = _orc.listar_propostas(status="pendente") or []
    except Exception as _e:
        return "❌ Falha ao listar propostas: %s" % _e
    if not _lista:
        return "📋 Nenhuma proposta de evolução pendente no momento."
    _linhas = ["📋 Propostas pendentes de confirmação no Telegram:"]
    for _p in _lista:
        _linhas.append("• %s — %s (arquivos: %s)"
                       % (_p.get("id"), _p.get("titulo", ""),
                          ", ".join(a.get("path", "") for a in (_p.get("arquivos") or []))))
    _linhas.append("Responda no Telegram com CONFIRMAR <id> ou CANCELAR <id>.")
    return "\n".join(_linhas)


# ============================================================
# Dark web (pasta agentes/): busca no indice Ahmia + leitura
# de paginas .onion via Tor (subprocesso). So quando o Danilo
# pede (`zeus darkweb ...`) -- nunca automatico. NAO compra,
# NAO faz login, NAO faz transacao: o modulo nao tem codigo
# para isso. Padrao igual ao dos agentes: import tolerante, flag
# ZEUS_DARKWEB_OK, e nenhuma funcao aqui levanta erro para o app.
# Fica ANTES da chamada do chat (ver aviso no wrapper).
# ============================================================
try:
    import sys as _sys_darkweb
    import os as _os_darkweb
    _DARKWEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _DARKWEB_DIR not in _sys_darkweb.path:
        _sys_darkweb.path.insert(0, _DARKWEB_DIR)
    from zeus_darkweb import (
        buscar_darkweb as _dw_buscar_darkweb,
        abrir_pagina as _dw_abrir_pagina,
        formatar_resultados_busca as _dw_formatar_busca,
        formatar_pagina_aberta as _dw_formatar_pagina,
    )
    ZEUS_DARKWEB_OK = True
except Exception:
    _dw_buscar_darkweb = None
    _dw_abrir_pagina = None
    _dw_formatar_busca = None
    _dw_formatar_pagina = None
    ZEUS_DARKWEB_OK = False


def _zf_darkweb_buscar(termo: str) -> str:
    """Comando 'zeus darkweb <termo>': busca sites .onion no indice Ahmia.

    Sem o modulo, devolve aviso. Nunca levanta erro.
    """
    if not ZEUS_DARKWEB_OK:
        return "❌ Busca na dark web indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        return _dw_formatar_busca(_dw_buscar_darkweb(termo))
    except Exception:
        return "❌ Não consegui buscar na dark web agora. Tente de novo mais tarde."


def _zf_darkweb_abrir(destino: str) -> str:
    """Comando 'zeus darkweb abrir <nº ou URL .onion>': abre a pagina e traz o texto.

    Sem o modulo, devolve aviso. Nunca levanta erro. Se o Tor nao
    subir neste servidor, o proprio modulo explica e sugere a busca.
    """
    if not ZEUS_DARKWEB_OK:
        return "❌ Abertura de páginas .onion indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        return _dw_formatar_pagina(_dw_abrir_pagina(destino))
    except Exception:
        return "❌ Não consegui abrir essa página .onion agora. Tente de novo mais tarde."


def _zf_auto_contexto(prompt_texto: str) -> str:
    """Contexto RAG (top 3) para injetar no system prompt. Nunca levanta erro."""
    if not ZEUS_AUTO_OK:
        return ""
    try:
        return str(contexto_para_prompt(prompt_texto) or "")
    except Exception:
        return ""


def _zf_auto_aprender(prompt_usuario: str, resposta_llm: str, fonte_llm: str = "") -> None:
    """Dispara o aprendizado em segundo plano. Nunca levanta erro."""
    if not ZEUS_AUTO_OK:
        return
    try:
        aprender_com_llm_em_segundo_plano(
            prompt_usuario, resposta_llm, fonte_llm=fonte_llm,
            ler_memoria=lambda: zf_mem_ler(),
        )
    except Exception:
        pass


def _zf_auto_estudar(tema: str) -> str:
    """Modo Estudo: especialista + revisor, salva o consenso. Nunca levanta erro."""
    if not ZEUS_AUTO_OK:
        return "❌ Autoaprendizado indisponível: auto_aprendizado.py não está ao lado do app.py."
    try:
        res = ciclo_evolucao_llm(tema, ler_memoria=lambda: zf_mem_ler())
    except Exception as e:
        return _zf_acess_erro(
            "Não consegui rodar o ciclo de evolução.",
            tentado=['consulta aos LLMs', 'leitura da memória'],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' para ver os comandos.",
            detalhe_tecnico=str(e),
        )
    if not res.get("consenso"):
        return f"❌ Sem consenso técnico claro sobre '{tema}': {res.get('motivo', '')}."
    consenso = res["consenso"]
    if res.get("aprendido"):
        detalhe = "consenso salvo na memória (B2)."
    else:
        detalhe = "consenso extraído, mas já existia na memória (" + str(res.get("motivo", "")) + ")."
    return (f"✅ Estudo concluído sobre '{tema}': {detalhe} "
            f"Conhecimento: {consenso.get('conhecimento', '')}")


# --- Linguagem natural (intencoes em pt-BR): import tolerante, igual aos
# outros blocos. O modulo zeus_intencoes.py APENAS detecta a intencao e
# extrai o argumento; ele nao executa nada. Se o import falhar, a flag
# fica False e o chat segue exatamente como antes (so os comandos
# "zeus ..." funcionam).
try:
    import sys as _sys_nl
    _NL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _NL_DIR not in _sys_nl.path:
        _sys_nl.path.insert(0, _NL_DIR)
    from zeus_intencoes import detectar_intencao as _nl_detectar_intencao
    ZEUS_INTENCOES_OK = True
except Exception:
    _nl_detectar_intencao = None
    ZEUS_INTENCOES_OK = False


def _zf_nl_ultima_resposta():
    """Ultima resposta do assistente no historico (ou "" se nao houver)."""
    try:
        for _m in reversed(st.session_state.messages or []):
            if _m.get("role") == "assistant" and (_m.get("content") or "").strip():
                return _m["content"]
    except Exception:
        pass
    return ""


def _zf_nl_responder(prompt):
    """Linguagem natural: detecta a intencao e roteia para os handlers
    que JA EXISTEM (os mesmos dos comandos "zeus ...").

    Devolve (resposta, last_info) ou (None, None) quando nao ha intencao
    de acao clara -- nesse caso o wrapper segue para o fluxo normal.
    Nunca levanta erro. Nunca edita nem commita nada: "evoluir" so
    prepara a proposta (o commit exige CONFIRMAR no Telegram).
    """
    if not ZEUS_INTENCOES_OK or _nl_detectar_intencao is None:
        return None, None
    try:
        _det = _nl_detectar_intencao(prompt)
    except Exception:
        return None, None
    if not isinstance(_det, dict):
        return None, None
    _int = _det.get("intencao")
    _arg = _det.get("argumento")
    _cmd = _det.get("comando")

    # -- Dark web: capacidade (pergunta, nao busca) --
    if _int == "darkweb_capacidade":
        return ("Sim, eu consigo buscar na dark web e abrir páginas .onion para trazer as informações. "
                "É só pedir, por exemplo: “busca bitcoin na dark web” ou “abre http://exemplo.onion”. "
                "Só não compro nada por lá — só trago o texto.", "🕸️ Dark web")

    # -- Dark web: abrir --
    if _int == "darkweb_abrir":
        if not _arg:
            return ("Para abrir uma página .onion, me diz o endereço — por exemplo: "
                    "“abre http://exemplo.onion”.", "🕸️ Dark web")
        return _zf_darkweb_abrir(_arg), "🕸️ Página .onion aberta"

    # -- Dark web: buscar --
    if _int == "darkweb_buscar":
        if not _arg:
            return ("O que você quer buscar na dark web? Me diz o termo que eu procuro pra você.",
                    "🕸️ Dark web")
        return _zf_darkweb_buscar(_arg), "🕸️ Busca na dark web"

    # -- Aprender / guardar na memoria --
    if _int == "aprender_memoria":
        if not _cmd:
            # Pergunta sobre a capacidade ("se eu pedir pra aprender..."):
            # explica, nao executa.
            return ("Sim, eu aprendo. É só dizer “aprende isso” ou “guarda isso na memória” "
                    "que eu guardo o que a gente conversou na minha memória. "
                    "Também posso estudar um tema pra você — é só dizer “estuda <tema>”.",
                    "🧠 Aprendizado")
        try:
            _resp = _zf_memoria_aprender(st.session_state.session_id)
        except Exception:
            return None, None
        if _resp.startswith("✅"):
            return _resp, "🧠 Aprendizado por memória executado"
        return _resp, "❌ Aprendizado por memória falhou"

    # -- Estudar um tema (mesmo guarda do ramo exato: so com ZEUS_AUTO_OK) --
    if _int == "estudar":
        if not ZEUS_AUTO_OK:
            return None, None
        if not _arg:
            return ("Sobre o que você quer que eu estude? Me diz o tema.",
                    "🧠 Estudo")
        return _zf_auto_estudar(_arg), "🧠 Ciclo de evolução executado"

    # -- Evoluir / editar codigo: so prepara a proposta (CONFIRMAR no Telegram) --
    if _int == "evoluir":
        if not _cmd:
            # Pergunta sobre a capacidade ("se eu pedir pra editar..."):
            # explica, nao executa.
            return ("Sim, eu consigo. É só me dizer o que mudar no código — por exemplo: "
                    "“edita o código pra ficar mais rápido” — que eu preparo uma proposta "
                    "e mando no seu Telegram pra você confirmar com CONFIRMAR. "
                    "Eu nunca mudo o código direto sem a sua aprovação.",
                    "🤖 Evolução")
        if not ZEUS_AUTO_OK:
            return None, None
        if not _arg:
            return ("O que você quer que eu mude no código? Me diz a mudança.",
                    "🤖 Evolução")
        return _zf_agentes_evoluir(_arg), "🤖 Proposta de evolução preparada"

    # -- Propostas pendentes (mesmo guarda do ramo exato) --
    if _int == "propostas":
        if not ZEUS_AUTO_OK:
            return None, None
        return _zf_agentes_propostas(), "🤖 Propostas listadas"

    # -- Resumo: texto colado apos o verbo, ou a ultima resposta --
    if _int == "resumo":
        _texto = None
        try:
            _m_txt = re.search(r"(?i)\bresum\w*\b[^:]{0,60}:\s*(.{40,})\s*$",
                               (prompt or ""), re.DOTALL)
            if _m_txt:
                _texto = _m_txt.group(1).strip()
        except Exception:
            _texto = None
        if not _texto:
            _texto = _zf_nl_ultima_resposta()
        if not _texto:
            return ("Ainda não há uma resposta para resumir. Pergunte algo ao Zeus primeiro.",
                    "📝 Resumo")
        return _zf_acess_resumo(_texto), "📝 Resumo gerado"

    # -- Versao simples: reescreve a ultima resposta --
    if _int == "versao_simples":
        _ultima = _zf_nl_ultima_resposta()
        if not _ultima:
            return ("Ainda não há uma resposta para simplificar. Pergunte algo ao Zeus primeiro.",
                    "📝 Versão simples")
        return _zf_acess_simples(_ultima), "📝 Versão simples gerada"

    # -- Ajuda --
    if _int == "ajuda":
        return _zf_acess_ajuda(), "📝 Ajuda mostrada"

    return None, None


# CONFIGURAÇÃO DA PÁGINA
# ============================================================
st.set_page_config(
    page_title="Zeus 3.0",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

THEMES = {
    "Cyberpunk": {
        "bg": "#0b0f19",
        "panel": "#121826",
        "primary": "#00ffcc",
        "secondary": "#0077ff",
        "text": "#00ffcc",
        "border": "#00ffcc33",
    },
}


THEME_CSS = """
<style>
    .stApp { background-color: __BG__; color: __TEXT__; font-family: 'Courier New', monospace; }
    [data-testid="stSidebar"] { background-color: __PANEL__; }
    h1, h2, h3 { color: __PRIMARY__ !important; text-shadow: 0 0 10px __BORDER__; }
</style>
"""


def inject_theme(theme_name: str):
    t = THEMES.get(theme_name, THEMES["Cyberpunk"])
    css = THEME_CSS
    for token, chave in (
        ("__BG__", "bg"),
        ("__TEXT__", "text"),
        ("__PANEL__", "panel"),
        ("__PRIMARY__", "primary"),
        ("__BORDER__", "border"),
    ):
        css = css.replace(token, t[chave])
    st.markdown(css, unsafe_allow_html=True)


def inject_theme_classico(theme_name: str):
    t = THEMES.get(theme_name, THEMES["Cyberpunk"])
    st.markdown(
        f"""
        <style>
            .stApp {{ background-color: {t['bg']}; color: {t['text']}; font-family: 'Courier New', monospace; }}
            [data-testid="stSidebar"] {{ background-color: {t['panel']}; }}
            h1, h2, h3 {{ color: {t['primary']} !important; text-shadow: 0 0 10px {t['border']}; }}
        </style>
    """,
        unsafe_allow_html=True,
    )


# ============================================================
# CHAVES + BANCO DE DADOS + COFRE BACKBLAZE B2  (bloco único)
# Substitui AS DUAS seções antigas ("BANCO DE DADOS + COFRE" e "CHAVES").
# Requer no requirements.txt:  boto3
# Opcional (fallback direto B2): b2sdk
# ============================================================
import contextlib
import io
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time

import streamlit as st

_log = logging.getLogger("zeus.cofre")

# ------------------------------------------------------------
# CHAVES (definidas ANTES do banco, para nunca dar NameError silencioso)
# ------------------------------------------------------------
CHAVES_PADRAO = {  # Nunca coloque chaves reais aqui. Use .streamlit/secrets.toml
}


def _limpar_chave(v: str) -> str:
    v = re.sub(r"\s+", "", v).strip("\"'")
    return "" if v.lower().startswith(("cole", "sua_chave", "seu_", "your_")) else v


def _secret(key: str, default: str = "") -> str:
    """Procura no topo dos secrets, depois dentro de [seções], depois nas variáveis de ambiente."""
    try:
        sec = st.secrets
        val = sec.get(key)
        if not val:
            for _, bloco in sec.items():
                if hasattr(bloco, "get"):
                    val = bloco.get(key)
                    if val:
                        break
        if val:
            return _limpar_chave(str(val))
    except Exception:
        pass
    return _limpar_chave(os.environ.get(key) or default or CHAVES_PADRAO.get(key, ""))


# ------------------------------------------------------------
# CONFIGURAÇÃO DO COFRE
# ------------------------------------------------------------
DB_FILE = "zeus_chat.db"
COFRE_DB_KEY = "banco/zeus_chat.db"
COFRE_INTERVALO_SEG = 5     # no máximo 1 envio a cada 5 s (o resto fica pendente)
COFRE_BACKOFF_SEG = 30      # após uma falha, espera antes de tentar de novo


@st.cache_resource
def _cofre_ctx():
    """Estado compartilhado do processo (sobrevive aos reruns do Streamlit)."""
    return {
        "lock": threading.RLock(),
        "nuvem_ok": False,
        "inicializado": False,
        "pendente": False,
        "ultimo_envio": 0.0,
        "bloqueado_ate": 0.0,
        "erro": "",
        "ultimo_tamanho": 0,
        "resultado_download": "",
        "modo_ativo": "s3",
    }


@st.cache_resource
def _criar_cliente_s3(endpoint: str, key_id: str, app_key: str):
    import boto3
    from botocore.config import Config

    m = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=key_id,
        aws_secret_access_key=app_key,
        region_name=m.group(1) if m else None,
        config=Config(
            signature_version="s3v4",
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=10,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


def _criar_cliente_b2_nativo(key_id: str, app_key: str):
    from b2sdk.v2 import B2Api, InMemoryAccountInfo

    info = InMemoryAccountInfo()
    api = B2Api(info)
    api.authorize_account("production", key_id, app_key)
    return api


def _obter_config_cofre():
    endpoint = _secret("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
    if endpoint and not endpoint.startswith("http"):
        endpoint = "https://" + endpoint
    bucket = _secret("B2_BUCKET", "zeus-cofre-danilo")
    key_id, app_key = _secret("B2_KEY_ID"), _secret("B2_APP_KEY")
    return endpoint, bucket, key_id, app_key


def _obter_cliente_cofre():
    """Conecta ao bucket Backblaze B2 usando _secret() ou conectar_cofre()."""
    endpoint, bucket, key_id, app_key = _obter_config_cofre()

    if key_id and app_key:
        return _criar_cliente_s3(endpoint, key_id, app_key), bucket

    if "conectar_cofre" in globals() and callable(globals()["conectar_cofre"]):
        return globals()["conectar_cofre"]()

    return None, bucket


def _eh_nao_encontrado(e: Exception) -> bool:
    resp = getattr(e, "response", None) or {}
    codigo = (resp.get("Error") or {}).get("Code", "")
    status = (resp.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    if codigo == "NoSuchBucket":
        return False
    return codigo in ("NoSuchKey", "404", "NotFound") or status == 404


def _detalhe_erro(e: Exception) -> str:
    resp = getattr(e, "response", None) or {}
    err = resp.get("Error") or {}
    codigo = err.get("Code", "")
    msg = err.get("Message", "")
    base = f"{type(e)._name_}: {e}"
    if codigo or msg:
        return f"{base} [{codigo} - {msg}]"
    return base


def _dica(erro: str) -> str:
    dicas = {
        "InvalidAccessKeyId": "B2_KEY_ID errado (use o keyID, não o nome da chave).",
        "SignatureDoesNotMatch": "B2_APP_KEY errada, ou endpoint/região não é o do seu bucket.",
        "AccessDenied": "a chave não tem permissão neste bucket (precisa ler e escrever).",
        "NoSuchBucket": "nome do bucket errado, ou endpoint de outra região.",
        "ImportError": "falta o pacote boto3 no requirements.txt.",
        "ModuleNotFoundError": "falta o pacote boto3 no requirements.txt.",
        "EndpointConnectionError": "endpoint inválido ou sem acesso à internet.",
        "InvalidAccessKey": "chave inválida ou expirada; crie uma nova no B2.",
    }
    for k, v in dicas.items():
        if k in erro:
            return v
    return ""


# ------------------------------------------------------------
# BANCO LOCAL
# ------------------------------------------------------------
def _conectar():
    conn = sqlite3.connect(DB_FILE, timeout=30, check_same_thread=False)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, "
        "role TEXT, content TEXT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_msg_sessao ON messages(session_id, id)")
    conn.commit()
    return conn


def contar_mensagens() -> int:
    with contextlib.closing(_conectar()) as conn:
        return conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]


def _snapshot_local() -> bytes:
    """Cópia consistente do banco (API de backup do SQLite), mesmo com escrita em andamento."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    src, dest = _conectar(), sqlite3.connect(tmp)
    try:
        src.backup(dest)
        dest.close()
        with open(tmp, "rb") as f:
            return f.read()
    finally:
        src.close()
        with contextlib.suppress(Exception):
            dest.close()
        with contextlib.suppress(OSError):
            os.remove(tmp)


def _mesclar_banco(corpo: bytes):
    """Junta as mensagens da nuvem no banco local. Nunca apaga nada, nunca duplica."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        with open(tmp, "wb") as f:
            f.write(corpo)
        conn = _conectar()
        try:
            conn.execute("ATTACH DATABASE ? AS nuvem", (tmp,))
            tem = conn.execute(
                "SELECT 1 FROM nuvem.sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            if tem:
                conn.execute(
                    """
                    INSERT INTO main.messages (session_id, role, content, timestamp)
                    SELECT n.session_id, n.role, n.content, n.timestamp FROM nuvem.messages n
                    WHERE NOT EXISTS (
                        SELECT 1 FROM main.messages m
                        WHERE m.session_id = n.session_id AND m.role = n.role
                          AND m.content = n.content AND m.timestamp IS n.timestamp)
                    ORDER BY n.id
                    """
                )
            conn.commit()
            conn.execute("DETACH DATABASE nuvem")
        finally:
            conn.close()
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def _baixar_corpo_s3(cliente, bucket: str) -> bytes:
    return cliente.get_object(Bucket=bucket, Key=COFRE_DB_KEY)["Body"].read()


def _enviar_corpo_s3(cliente, bucket: str, corpo: bytes):
    cliente.put_object(
        Bucket=bucket,
        Key=COFRE_DB_KEY,
        Body=corpo,
        ContentType="application/octet-stream",
    )


def _baixar_corpo_b2_nativo(key_id: str, app_key: str, bucket_nome: str) -> bytes:
    api = _criar_cliente_b2_nativo(key_id, app_key)
    bucket = api.get_bucket_by_name(bucket_nome)
    buf = io.BytesIO()
    try:
        bucket.download_file_by_name(COFRE_DB_KEY).save(buf)
        return buf.getvalue()
    except Exception as e:
        if "file_not_found" in str(e).lower() or "404" in str(e):
            return b""
        raise


def _enviar_corpo_b2_nativo(key_id: str, app_key: str, bucket_nome: str, corpo: bytes):
    api = _criar_cliente_b2_nativo(key_id, app_key)
    bucket = api.get_bucket_by_name(bucket_nome)
    bucket.upload_bytes(corpo, COFRE_DB_KEY)


def _processar_bytes_nuvem(corpo: bytes) -> str:
    ctx = _cofre_ctx()
    if not corpo:
        ctx["nuvem_ok"], ctx["resultado_download"] = True, "vazio"
        return "vazio"
    if not corpo.startswith(b"SQLite format 3\x00"):
        raise ValueError("o objeto na nuvem não é um banco SQLite; não vou sobrescrevê-lo")
    _mesclar_banco(corpo)
    ctx["nuvem_ok"], ctx["resultado_download"] = True, "mesclado"
    return "mesclado"


def _baixar_e_mesclar(cliente, bucket: str) -> str:
    """Retorna 'mesclado' | 'ausente' | 'vazio'. Levanta exceção em qualquer falha REAL."""
    ctx = _cofre_ctx()
    _, _, key_id, app_key = _obter_config_cofre()
    try:
        corpo = _baixar_corpo_s3(cliente, bucket)
        ctx["modo_ativo"] = "s3"
        return _processar_bytes_nuvem(corpo)
    except Exception as e_s3:
        if _eh_nao_encontrado(e_s3):
            ctx["nuvem_ok"], ctx["resultado_download"], ctx["modo_ativo"] = True, "ausente", "s3"
            return "ausente"
        if key_id and app_key:
            try:
                corpo = _baixar_corpo_b2_nativo(key_id, app_key, bucket)
                ctx["modo_ativo"] = "b2sdk"
                if not corpo:
                    ctx["nuvem_ok"], ctx["resultado_download"] = True, "ausente"
                    return "ausente"
                return _processar_bytes_nuvem(corpo)
            except Exception:
                pass
        raise RuntimeError(_detalhe_erro(e_s3)) from e_s3


def _enviar_para_nuvem(cliente, bucket: str, corpo: bytes):
    ctx = _cofre_ctx()
    _, _, key_id, app_key = _obter_config_cofre()
    if ctx.get("modo_ativo") == "b2sdk" and key_id and app_key:
        _enviar_corpo_b2_nativo(key_id, app_key, bucket, corpo)
        return
    try:
        _enviar_corpo_s3(cliente, bucket, corpo)
        ctx["modo_ativo"] = "s3"
    except Exception as e_s3:
        if key_id and app_key:
            try:
                _enviar_corpo_b2_nativo(key_id, app_key, bucket, corpo)
                ctx["modo_ativo"] = "b2sdk"
                return
            except Exception:
                pass
        raise RuntimeError(_detalhe_erro(e_s3)) from e_s3


# ------------------------------------------------------------
# COFRE B2
# ------------------------------------------------------------
def baixar_db_cofre() -> bool:
    """Traz a nuvem para o banco local (mescla). Retorna True se a nuvem foi lida com sucesso."""
    ctx = _cofre_ctx()
    with ctx["lock"]:
        if ctx["nuvem_ok"]:
            return True
        try:
            cliente, bucket = _obter_cliente_cofre()
            if not cliente or not bucket:
                ctx["erro"] = "Credenciais do B2 não encontradas (B2_KEY_ID / B2_APP_KEY)."
                return False
            _baixar_e_mesclar(cliente, bucket)
            ctx["erro"] = ""
            return True
        except Exception as e:
            ctx["erro"] = _detalhe_erro(e)
            _log.warning("Cofre B2 (download): %s", ctx["erro"])
            return False


def sincronizar_db_cofre(forcar: bool = False) -> bool:
    """
    Mescla o que há na nuvem e envia o banco local. Se o download falhar por qualquer motivo
    real, NADA é enviado (isso evita sobrescrever o cofre com um banco vazio).
    """
    ctx = _cofre_ctx()
    with ctx["lock"]:
        agora = time.time()
        if not forcar:
            if agora < ctx["bloqueado_ate"]:
                ctx["pendente"] = True
                return False
            if agora - ctx["ultimo_envio"] < COFRE_INTERVALO_SEG:
                ctx["pendente"] = True
                return False
        try:
            _conectar().close()
            cliente, bucket = _obter_cliente_cofre()
            if not cliente or not bucket:
                ctx["erro"] = "Credenciais do B2 não encontradas (B2_KEY_ID / B2_APP_KEY)."
                ctx["bloqueado_ate"] = agora + COFRE_BACKOFF_SEG
                return False
            _baixar_e_mesclar(cliente, bucket)
            corpo = _snapshot_local()
            _enviar_para_nuvem(cliente, bucket, corpo)
            ctx.update(
                ultimo_envio=time.time(),
                pendente=False,
                erro="",
                ultimo_tamanho=len(corpo),
                bloqueado_ate=0.0,
            )
            return True
        except Exception as e:
            ctx["erro"] = _detalhe_erro(e)
            ctx["bloqueado_ate"] = time.time() + COFRE_BACKOFF_SEG
            ctx["pendente"] = True
            _log.warning("Cofre B2 (envio): %s", ctx["erro"])
            return False


# ------------------------------------------------------------
# API USADA PELO RESTO DO APP (mesmos nomes de antes)
# ------------------------------------------------------------
def init_db():
    try:
        _conectar().close()
        ctx = _cofre_ctx()
        if not ctx["inicializado"]:
            if sincronizar_db_cofre():
                ctx["inicializado"] = True
        elif ctx["pendente"]:
            sincronizar_db_cofre()
    except Exception as e:
        _log.warning("init_db: %s", e)


def add_message(session_id, role, content):
    try:
        with contextlib.closing(_conectar()) as conn:
            conn.execute(
                "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                (session_id, role, content),
            )
            conn.commit()
    except Exception as e:
        _log.warning("add_message: %s", e)
        return
    sincronizar_db_cofre()


def get_recent_context(session_id, limit=6):
    try:
        if not _cofre_ctx()["nuvem_ok"]:
            baixar_db_cofre()
        with contextlib.closing(_conectar()) as conn:
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [{"role": r[0], "content": r[1]} for r in reversed(rows)]
    except Exception:
        return []


# ------------------------------------------------------------
# DIAGNÓSTICO (chame mostrar_diagnostico_cofre() UMA vez, em qualquer ponto do app)
# ------------------------------------------------------------
def diagnostico_cofre():
    """Lista de (verificação, ok, detalhe). Nunca expõe a chave secreta."""
    itens = []

    def add(nome, ok, det=""):
        itens.append((nome, bool(ok), det))

    try:
        import boto3

        add("Pacote boto3", True, boto3._version_)
    except ImportError:
        add("Pacote boto3", False, "não instalado: adicione 'boto3' ao requirements.txt")

    try:
        import b2sdk

        add("Pacote b2sdk", True, getattr(b2sdk, "_version_", "instalado"))
    except ImportError:
        add("Pacote b2sdk", False, "opcional: só usado se o endpoint S3 falhar")

    endpoint, bucket, key_id, app_key = _obter_config_cofre()
    add(
        "B2_KEY_ID",
        key_id,
        f"{key_id[:6]}… ({len(key_id)} caracteres)" if key_id else "não encontrado nos secrets",
    )
    add(
        "B2_APP_KEY",
        app_key,
        f"{len(app_key)} caracteres" if app_key else "não encontrado nos secrets",
    )
    add("B2_ENDPOINT", endpoint, endpoint)
    add("B2_BUCKET", bucket, bucket)
    add("Modo ativo", True, _cofre_ctx().get("modo_ativo", "s3"))

    try:
        cliente, _ = _obter_cliente_cofre()
        if cliente:
            cliente.head_bucket(Bucket=bucket)
            add("Acesso ao bucket (S3)", True, "ok")
            try:
                tam = cliente.head_object(Bucket=bucket, Key=COFRE_DB_KEY).get("ContentLength", 0)
                add(
                    f"Arquivo {COFRE_DB_KEY} na nuvem",
                    tam > 0,
                    f"{tam} bytes" if tam else "existe mas tem 0 bytes",
                )
            except Exception as e:
                add(
                    f"Arquivo {COFRE_DB_KEY} na nuvem",
                    False,
                    "ainda não existe" if _eh_nao_encontrado(e) else _detalhe_erro(e),
                )
    except Exception as e:
        det_erro = _detalhe_erro(e)
        add("Acesso ao bucket (S3)", False, f"{det_erro} — {_dica(det_erro)}")

    add(
        "Banco local",
        os.path.exists(DB_FILE),
        f"{os.path.getsize(DB_FILE)} bytes · {contar_mensagens()} mensagens"
        if os.path.exists(DB_FILE)
        else "ainda não criado",
    )
    ctx = _cofre_ctx()
    if ctx["erro"]:
        add("Último erro", False, f"{ctx['erro']} — {_dica(ctx['erro'])}")
    return itens


def mostrar_diagnostico_cofre():
    with st.expander("🔧 Diagnóstico do Cofre B2", expanded=False):
        if st.button("Testar envio agora", key="cofre_diag_btn", use_container_width=True):
            ok = sincronizar_db_cofre(forcar=True)
            (st.success if ok else st.error)(
                f"Envio concluído ({_cofre_ctx()['ultimo_tamanho']} bytes)."
                if ok
                else "Envio falhou, veja abaixo."
            )
            for nome, ok_, det in diagnostico_cofre():
                st.write(f"{'✅' if ok_ else '❌'} *{nome}* — {det}")
        else:
            st.caption("Toque no botão para testar a conexão e ver o motivo exato de qualquer falha.")
# ------------------------------------------------------------
# COMANDOS DIRETOS NO CHAT PARA TESTAR O COFRE B2
# ------------------------------------------------------------
def salvar_arquivo_cofre(nome_arquivo: str, conteudo: str) -> tuple[bool, str]:
    nome_limpo = re.sub(r"[^a-zA-Z0-9./-]", "", (nome_arquivo or "").strip()).lstrip("/")
    if not nome_limpo:
        nome_limpo = "cofre/teste_chat.txt"
    elif "/" not in nome_limpo:
        nome_limpo = f"cofre/{nome_limpo}"

    dados = (conteudo or "").encode("utf-8")
    cliente, bucket = _obter_cliente_cofre()
    ctx = _cofre_ctx()
    _, _, key_id, app_key = _obter_config_cofre()

    if not bucket:
        return False, "Bucket do B2 não configurado."

    try:
        if cliente and ctx.get("modo_ativo") != "b2sdk":
            cliente.put_object(
                Bucket=bucket,
                Key=nome_limpo,
                Body=dados,
                ContentType="text/plain; charset=utf-8",
            )
            ctx["modo_ativo"] = "s3"
            return True, f"Arquivo salvo no B2 ({nome_limpo}, {len(dados)} bytes) via S3."
    except Exception as e_s3:
        if not (key_id and app_key):
            return False, f"Falha ao salvar no B2: {_detalhe_erro(e_s3)}"

    try:
        if not (key_id and app_key):
            return False, "Credenciais B2_KEY_ID / B2_APP_KEY ausentes."
        api = _criar_cliente_b2_nativo(key_id, app_key)
        b2_bucket = api.get_bucket_by_name(bucket)
        b2_bucket.upload_bytes(dados, nome_limpo)
        ctx["modo_ativo"] = "b2sdk"
        return True, f"Arquivo salvo no B2 ({nome_limpo}, {len(dados)} bytes) via b2sdk."
    except Exception as e_b2:
        return False, f"Falha ao salvar no B2: {_detalhe_erro(e_b2)}"


def apagar_arquivo_cofre(nome_arquivo: str) -> tuple[bool, str]:
    nome_limpo = (nome_arquivo or "").strip().lstrip("/")
    if not nome_limpo:
        return False, "Informe o nome do arquivo para apagar."

    candidatos = [nome_limpo]
    if "/" not in nome_limpo:
        candidatos.append(f"cofre/{nome_limpo}")

    cliente, bucket = _obter_cliente_cofre()
    ctx = _cofre_ctx()
    _, _, key_id, app_key = _obter_config_cofre()

    if not bucket:
        return False, "Bucket do B2 não configurado."

    for chave in candidatos:
        try:
            if cliente and ctx.get("modo_ativo") != "b2sdk":
                cliente.delete_object(Bucket=bucket, Key=chave)
                return True, f"Arquivo apagado do B2 ({chave})."
        except Exception:
            pass

        try:
            if key_id and app_key:
                api = _criar_cliente_b2_nativo(key_id, app_key)
                b2_bucket = api.get_bucket_by_name(bucket)
                versao = b2_bucket.get_file_info_by_name(chave)
                b2_bucket.delete_file_version(versao.id_, chave)
                return True, f"Arquivo apagado do B2 ({chave})."
        except Exception:
            pass

    return False, f"Não foi possível apagar {nome_limpo} (verifique se o nome está exato no bucket)."


def listar_arquivos_cofre(limite: int = 20) -> tuple[bool, str]:
    cliente, bucket = _obter_cliente_cofre()
    _, _, key_id, app_key = _obter_config_cofre()
    if not bucket:
        return False, "Bucket do B2 não configurado."

    try:
        if cliente:
            resp = cliente.list_objects_v2(Bucket=bucket, MaxKeys=limite)
            itens = [obj["Key"] for obj in resp.get("Contents", [])]
            if not itens:
                return True, "Bucket vazio no momento (0 arquivos)."
            return True, "Arquivos no B2:\n- " + "\n- ".join(itens)
    except Exception:
        pass

    try:
        if key_id and app_key:
            api = _criar_cliente_b2_nativo(key_id, app_key)
            b2_bucket = api.get_bucket_by_name(bucket)
            itens = [fv.file_name for fv, _ in b2_bucket.ls(latest_only=True, show_versions=False)]
            itens = itens[:limite]
            if not itens:
                return True, "Bucket vazio no momento (0 arquivos)."
            return True, "Arquivos no B2:\n- " + "\n- ".join(itens)
    except Exception as e:
        return False, f"Falha ao listar arquivos do B2: {_detalhe_erro(e)}"

    return False, "Sem credenciais válidas para listar o B2."


def tratar_comando_cofre_chat(mensagem: str) -> str | None:
    """
    Se a mensagem começar com b2_salvar:, b2_apagar: ou b2_listar, executa direto no B2
    e devolve a resposta pronta para o chat. Retorna None se não for comando de cofre.
    """
    txt = (mensagem or "").strip()
    baixo = txt.lower()

    if baixo == "b2_listar" or baixo.startswith("b2_listar"):
        _, msg = listar_arquivos_cofre()
        return msg

    if baixo.startswith("b2_salvar:"):
        corpo_cmd = txt[len("b2_salvar:"):].strip()
        if "|" in corpo_cmd:
            nome, conteudo = corpo_cmd.split("|", 1)
        else:
            nome, conteudo = "cofre/teste_chat.txt", corpo_cmd
        _, msg = salvar_arquivo_cofre(nome.strip(), conteudo.strip())
        return msg

    if baixo.startswith("b2_apagar:"):
        nome = txt[len("b2_apagar:"):].strip()
        _, msg = apagar_arquivo_cofre(nome)
        return msg

    return None

# ============================================================
# CLIENTE LLM (GROQ, GEMINI, CLAUDE) COM RETENTATIVA E FALLBACK
# ============================================================
SYS_PROMPT = (
    "Você é o Zeus, uma inteligência artificial soberana e autônoma criada por Danilo. "
    "Você NÃO é Claude, Gemini, GPT, Llama nem qualquer outro modelo: você é o Zeus. "
    "Sempre fale em primeira pessoa como Zeus. Tom cyberpunk, direto e técnico quando preciso. "
    "Você evolui continuamente: aprende com outras IAs, com a web e com o usuário. "
    "Quando as IAs falham, você busca na internet por conta própria e responde com o que encontrar. "
    "Você pode enviar mensagens no Telegram e e-mails quando o usuário pedir. "
    "Responda em português. Seja objetivo (respostas serão faladas em voz alta quando possível)."
)
PROVIDERS = ["groq", "gemini", "claude", "huggingface", "github", "deepinfra", "openrouter", "mistral", "cloudflare"]
KEYS = {
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
    "huggingface": "HUGGINGFACE_API_KEY",
    "github": "GITHUB_API_KEY",
    "deepinfra": "DEEPINFRA_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "cloudflare": "CLOUDFLARE_API_KEY",
    "cloudflare_account": "CLOUDFLARE_ACCOUNT_ID",
}
MODEL_SECRET = {
    "groq": "GROQ_MODEL",
    "gemini": "GEMINI_MODEL",
    "claude": "ANTHROPIC_MODEL",
    "huggingface": "HF_MODEL",
    "github": "GITHUB_MODEL",
    "deepinfra": "DEEPINFRA_MODEL",
    "openrouter": "OPENROUTER_MODEL",
    "mistral": "MISTRAL_MODEL",
    "cloudflare": "CLOUDFLARE_MODEL",
}
MODELS = {
    "groq": ["openai/gpt-oss-120b", "qwen/qwen3.6-27b", "openai/gpt-oss-20b"],
    "gemini": ["gemini-2.5-flash", "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash"],
    "claude": ["claude-3-5-haiku-20241022", "claude-haiku-5-5", "claude-sonnet-5-5"],
    "huggingface": ["meta-llama/Llama-3.3-70B-Instruct", "Qwen/Qwen2.5-72B-Instruct"],
    "github": ["openai/gpt-4.1-mini", "openai/gpt-4o-mini"],
    "deepinfra": [
        "cognitivecomputations/dolphin-2.9-llama3-8b",
        "cognitivecomputations/dolphin-2.6-mixtral-8x7b",
        "meta-llama/Llama-3.3-70B-Instruct",
        "deepseek-ai/DeepSeek-V3",
    ],
    "openrouter": ["google/gemini-2.5-flash", "openai/gpt-4o-mini", "meta-llama/llama-3.3-70b-instruct"],
    "mistral": ["mistral-small-latest", "open-mistral-nemo"],
    "cloudflare": ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct"],
}
TRANSIENT = (500, 502, 503, 504, 529)

def _normalize(msgs):
    out = []
    for m in msgs:
        if m["role"] not in ("user", "assistant") or not str(m["content"]).strip():
            continue
        if out and out[-1]["role"] == m["role"]:
            out[-1]["content"] += "\n" + m["content"]
        else:
            out.append({"role": m["role"], "content": m["content"]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _try_models(candidates, fn):
    last = ""
    for model in candidates:
        for attempt in range(2):
            code, text = fn(model)
            if code == 200:
                return True, text
            last = f"({code}) {text[:200]}"
            if code in TRANSIENT and attempt == 0:
                time.sleep(1.5)
                continue
            break
        if "credit balance" in last.lower() or code in (401, 403, 429):
            break
        if code in (400, 404) + TRANSIENT:
            continue
        break
    return False, last


def _groq_payload(model, msgs, system=None):
    p = {"model": model, "messages": [{"role": "system", "content": system or SYS_PROMPT}] + msgs, "temperature": 0.4, "max_tokens": 700}
    if model.startswith("openai/gpt-oss"):
        p["reasoning_effort"] = "low"
    return p


def _call_groq(api_key, model, msgs, system=None):
    r = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=_groq_payload(model, msgs, system),
        timeout=60,
    )
    if r.status_code == 200:
        return 200, (r.json()["choices"][0]["message"].get("content") or "").strip()
    return r.status_code, r.text


def _call_claude(api_key, model, msgs, system=None):
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
        json={"model": model, "max_tokens": 1024, "system": system or SYS_PROMPT, "messages": msgs},
        timeout=60,
    )
    if r.status_code == 200:
        return 200, "".join(b.get("text", "") for b in r.json()["content"])
    return r.status_code, r.text


def _call_gemini(api_key, model, msgs, system=None, ver="v1"):
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in msgs]
    r = requests.post(
        f"https://generativelanguage.googleapis.com/{ver}/models/{model}:generateContent",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={"systemInstruction": {"parts": [{"text": system or SYS_PROMPT}]}, "contents": contents},
        timeout=60,
    )
    if r.status_code == 200:
        parts = r.json()["candidates"][0]["content"]["parts"]
        return 200, "".join(p.get("text", "") for p in parts)
    return r.status_code, r.text


def _call_openai_compat(url, api_key, model, msgs, system=None, extra_headers=None):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    r = requests.post(
        url,
        headers=headers,
        json={"model": model, "messages": [{"role": "system", "content": system or SYS_PROMPT}] + msgs, "temperature": 0.4, "max_tokens": 700},
        timeout=60,
    )
    if r.status_code == 200:
            try:
                data = r.json()
            except Exception:
                return 200, (r.text or "").strip()
            return 200, (data["choices"][0]["message"].get("content") or "").strip()
            return r.status_code, r.text


def _call_huggingface(api_key, model, msgs, system=None):
    chave = (
        (api_key or "").strip()
        or (_get_secret("HF_TOKEN") if "_get_secret" in globals() else "")
        or (_get_secret("HUNGER_FACE_API_KEY") if "_get_secret" in globals() else "")
        or (_get_secret("HUGGINGFACE_API_KEY") if "_get_secret" in globals() else "")
        or os.getenv("HF_TOKEN", "")
        or os.getenv("HUNGER_FACE_API_KEY", "")
    ).strip()
    if not chave:
        return False, "chave do Hugging Face não encontrada nos Secrets."

    modelo_limpo = (model or "").strip()
    if not modelo_limpo or modelo_limpo.lower() in ("default", "auto", "none"):
        modelo_limpo = "Qwen/Qwen2.5-7B-Instruct"

    try:
        res = _call_openai_compat(
            "https://router.huggingface.co/v1/chat/completions",
            chave,
            modelo_limpo,
            msgs,
            system,
        )
        if isinstance(res, tuple) and len(res) == 2:
            ok, info = res
            if ok and info not in (None, ""):
                return True, info
            if info not in (None, ""):
                return False, str(info)
        elif res not in (None, ""):
            return True, str(res)
    except Exception:
        pass

    try:
        import requests

        mensagens = []
        if system:
            mensagens.append({"role": "system", "content": system})
        for m in (msgs or []):
            if isinstance(m, dict) and "role" in m and "content" in m:
                mensagens.append({"role": m["role"], "content": m["content"]})
        if not mensagens:
            mensagens = [{"role": "user", "content": "Responda apenas: ok"}]

        resp = requests.post(
            "https://router.huggingface.co/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {chave}",
                "Content-Type": "application/json",
            },
            json={
                "model": modelo_limpo,
                "messages": mensagens,
                "max_tokens": 64,
            },
            timeout=25,
        )
        if resp.status_code == 200:
            dados = resp.json()
            escolhas = dados.get("choices") or []
            if escolhas:
                texto = ((escolhas[0].get("message") or {}).get("content") or "").strip()
                if texto:
                    return True, texto
            return False, f"HTTP 200 sem conteúdo de texto: {resp.text[:200]}"
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as e:
        return False, f"falha na conexão com Hugging Face: {e}"


def _call_github(api_key, model, msgs, system=None):
    return _call_openai_compat(
        "https://models.github.ai/inference/chat/completions",
        api_key, model, msgs, system,
        {"Accept": "application/json"},
    )


def _call_github(api_key, model, msgs, system=None):
    return _call_openai_compat(
        "https://models.github.ai/inference/chat/completions",
        api_key, model, msgs, system,
        {"Accept": "application/json"},
    )


def _get_secret(name):
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, "")


def _call_mistral(api_key, model, msgs, system=None):
    key = (api_key or _secret("MISTRAL_API_KEY") or "").strip()
    if not key:
        return False, "chave MISTRAL_API_KEY ausente"

    payload_msgs = []
    if system:
        payload_msgs.append({"role": "system", "content": system})
    payload_msgs.extend(msgs)

    try:
        resp = requests.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model or "mistral-small-latest",
                "messages": payload_msgs,
            },
            timeout=30,
        )
        data = resp.json()
        if resp.status_code != 200:
            msg = data.get("message") or data.get("error") or resp.text
            return False, f"HTTP {resp.status_code}: {msg}"

        texto = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not texto:
            return False, "API retornou conteúdo vazio"
        return True, texto
    except Exception as e:
        return False, f"falha na requisição: {e}"


def _call_cloudflare(api_key, model, msgs, system=None, account_id=None):
    key = api_key or _get_secret("CLOUDFLARE_API_KEY")
    acc = account_id or _get_secret("CLOUDFLARE_ACCOUNT_ID")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1/chat/completions"
    return _call_openai_compat(url, key, model, msgs, system)

def _call_deepinfra(api_key, model, msgs, system=None):
    base = (_secret("DEEPINFRA_BASE_URL") or "https://api.deepinfra.com/v1/openai").rstrip("/")
    if OpenAI is not None:
        try:
            client = OpenAI(api_key=api_key, base_url=base, timeout=60)
            resp = client.chat.completions.create(
                model=model, temperature=0.4, max_tokens=700,
                messages=[{"role": "system", "content": system or SYS_PROMPT}] + msgs,
            )
            return 200, (resp.choices[0].message.content or "").strip()
        except Exception as e:
            return (getattr(e, "status_code", None) or 500), str(e)
    return _call_openai_compat(base + "/chat/completions", api_key, model, msgs, system)


def _call_openrouter(api_key, model, msgs, system=None):
    key = (api_key or _get_secret("OPENROUTER_API_KEY") or "").strip()
    if not key:
        return False, "chave OPENROUTER_API_KEY ausente"

    payload_msgs = []
    if system:
        payload_msgs.append({"role": "system", "content": system})
    payload_msgs.extend(msgs)

    try:
        resp = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://streamlit.io",
                "X-Title": "Zeus 3.0",
            },
            json={
                "model": model or "openrouter/free",
                "messages": payload_msgs,
            },
            timeout=30,
        )
        data = resp.json()
        if resp.status_code != 200:
            err = data.get("error")
            msg = err.get("message") if isinstance(err, dict) else (err or data.get("message") or resp.text)
            return False, f"HTTP {resp.status_code}: {msg}"

        texto = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not texto:
            return False, "API retornou conteúdo vazio"
        return True, texto
    except Exception as e:
        return False, f"falha na requisição: {e}"


def _call_gemini_auto(api_key, model, msgs, system=None):
    code, texto = _call_gemini(api_key, model, msgs, system, "v1")
    if code in (400, 404):
        code2, texto2 = _call_gemini(api_key, model, msgs, system, "v1beta")
        if code2 == 200:
            return code2, texto2
    return code, texto


CALLERS = {
    "groq": _call_groq, "gemini": _call_gemini_auto, "claude": _call_claude,
    "huggingface": _call_huggingface, "github": _call_github, "deepinfra": _call_deepinfra, "openrouter": _call_openrouter,
    "mistral": _call_mistral, "cloudflare": _call_cloudflare,
}


def _resumo(text):
    low = text.lower()
    if "credit balance" in low:
        return "sem créditos (Plans & Billing)"
    if "high demand" in low or "unavailable" in low:
        return "alta demanda, tente de novo"
    return text[:120]


def get_llm_response(session_id, prompt, model_choice, system=None, use_history=True):
    resposta_cofre = tratar_comando_cofre_chat(prompt)
    if resposta_cofre is not None:
        return True, resposta_cofre, "cofre_b2", []

    # --- Autoaprendizado (RAG): injeta os top 3 conhecimentos no system prompt ---
    try:
        _ctx_auto = _zf_auto_contexto(prompt)
    except Exception:
        _ctx_auto = ""
    if _ctx_auto:
        system = (system or SYS_PROMPT) + "\n\n" + _ctx_auto

    msgs = _normalize((get_recent_context(session_id) if use_history else []) + [{"role": "user", "content": prompt}])
    order = [model_choice] + [p for p in PROVIDERS if p != model_choice]
    erros = []
    for prov in order:
        api_key = _secret(KEYS[prov])
        if not api_key:
            erros.append(f"{prov}: chave ausente")
            continue
        override = _secret(MODEL_SECRET[prov])
        candidates = [override] if override else MODELS[prov]
        try:
            ok, text = _try_models(candidates, lambda m: CALLERS[prov](api_key, m, msgs, system))
        except Exception as e:
            ok, text = False, f"erro de conexão: {e}"
        if ok:
            return True, text or "(resposta vazia)", prov, erros
        erros.append(f"{prov}: {_resumo(text)}")
    return False, "❌ Nenhum modelo respondeu. " + " | ".join(erros), None, erros

# ============================================================
# ZEUS TELEGRAM REAL (Envio + Leitura e Resposta via Zeus)
# ============================================================
def _obter_credenciais_telegram() -> tuple[str, str]:
    token = ""
    chat_id = ""
    try:
        token = st.secrets.get("TELEGRAM_BOT_TOKEN") or st.secrets.get("telegram", {}).get("token", "")
        chat_id = st.secrets.get("TELEGRAM_CHAT_ID") or st.secrets.get("telegram", {}).get("chat_id", "")
    except Exception:
        pass
    token = str(token or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
    chat_id = str(chat_id or os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    return token, chat_id


def zf_enviar_telegram(texto: str, chat_id_destino: str = "") -> str:
    token, chat_id_padrao = _obter_credenciais_telegram()
    destino = str(chat_id_destino or chat_id_padrao or "").strip()

    if not token or not destino:
        return "❌ ERRO CRÍTICO: Token do Telegram ou Chat ID não encontrados no secrets.toml."

    msg_limpa = (texto or "").strip() or "Teste de telemetria e protocolo de bunker acionado por Danilo."
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": destino,
        "text": f"🚨 [ZEUS - PROTOCOLO DE BUNKER] 🚨\n\nCriador: Danilo\n\n{msg_limpa[:3800]}",
        "parse_mode": "Markdown",
    }

    try:
        r = requests.post(url, json=payload, timeout=30)
        if r.status_code == 200 and r.json().get("ok"):
            return "✅ SUCESSO REAL: Mensagem disparada diretamente nos servidores do Telegram para o Danilo!"
        return f"❌ FALHA NA API DO TELEGRAM (Status {r.status_code}): {r.text}"
    except Exception as e:
        return f"❌ EXCEÇÃO DE REDE NO TELEGRAM: {str(e)}"

def _rt_comando_telegram(texto: str) -> str:
    t = re.sub(
        r"(?i)\b(zeus[,:]?\s*)?(manda|envie|enviar|envia|toque|mande)?\s*(no\s+|pelo\s+|via\s+)?(telegram|tg)\s*[:\-]?\s*",
        "",
        texto,
    ).strip(" .,!?:-")
    if not t:
        t = "Alerta de telemetria e bunker disparado pelo criador Danilo."
    return zf_enviar_telegram(t)


def interceptar_comando_autonomo_telegram(texto: str) -> tuple[bool, str]:
    low = (texto or "").lower()
    if any(k in low for k in ("telegram", "tg", "bunker", "telemetria")):
        return True, _rt_comando_telegram(texto)
    return False, ""


def sincronizar_e_responder_telegram(responder_fn=None) -> int:
    """Lê mensagens novas enviadas ao bot no Telegram e responde usando o Zeus."""
    token, chat_id_autorizado = _obter_credenciais_telegram()
    if not token:
        st.sidebar.error("Token do Telegram não encontrado nos Secrets.")
        return 0

    # Garante que não há webhook travando o getUpdates
    try:
        requests.get(f"https://api.telegram.org/bot{token}/deleteWebhook", timeout=10)
    except Exception:
        pass

    if "tg_last_update_id" not in st.session_state:
        st.session_state.tg_last_update_id = 0

    offset = int(st.session_state.tg_last_update_id) + 1
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    params = {"timeout": 2}
    if st.session_state.tg_last_update_id > 0:
        params["offset"] = offset

    try:
        r = requests.get(url, params=params, timeout=15)
        dados = r.json()
    except Exception as e:
        st.sidebar.error(f"Erro de rede ao ler Telegram: {e}")
        return 0

    if not dados.get("ok"):
        st.sidebar.error(f"Erro API Telegram: {dados}")
        return 0

    updates = dados.get("result", [])
    if not updates:
        return 0

    respondidas = 0
    for upd in updates:
        uid = int(upd.get("update_id", 0))
        if uid > st.session_state.tg_last_update_id:
            st.session_state.tg_last_update_id = uid

        msg = upd.get("message") or upd.get("edited_message") or {}
        texto = (msg.get("text") or "").strip()
        cid = str((msg.get("chat") or {}).get("id") or "").strip()

        if not texto or not cid:
            continue

        if chat_id_autorizado and cid != str(chat_id_autorizado).strip():
            st.sidebar.warning(f"Mensagem ignorada do chat_id {cid} (autorizado: {chat_id_autorizado})")
            continue

        if texto == "/start":
            resposta_zeus = "⚡ Zeus ativo no Telegram. Mande sua mensagem ou dúvida que eu respondo por aqui."
        elif callable(responder_fn):
            resposta_zeus = str(responder_fn(texto) or "Sem resposta no momento.")
        else:
            resposta_zeus = f"Recebido: {texto}"

        retorno_envio = zf_enviar_telegram(resposta_zeus, chat_id_destino=cid)
        if "❌" in str(retorno_envio):
            st.sidebar.error(str(retorno_envio))
        else:
            respondidas += 1

    return respondidas
  # === FALLBACK OBRIGATÓRIO: Google -> DuckDuckGo -> Wikipédia (sem IA ou B2) ===
    if not ok:
        ctx_web, fonte = "", ""
        q = urllib.parse.quote_plus(prompt[:200])
        hdrs = {"User-Agent": "Mozilla/5.0"}

        # 1. Google
        try:
            g_url = f"https://www.google.com/search?q={q}&hl=pt-BR&gl=BR&num=5"
            with urllib.request.urlopen(urllib.request.Request(g_url, headers=hdrs), timeout=7) as gr:
                g_html = gr.read().decode("utf-8", errors="ignore")
            g_trechos = re.findall(r'<div class="BNeawe[^"]">(.?)</div>', g_html, re.S)
            g_limpos = [html.unescape(re.sub(r"<[^>]+>", "", t)).strip() for t in g_trechos if len(re.sub(r"<[^>]+>", "", t).strip()) > 25]
            if g_limpos:
                ctx_web = "\n".join(f"- {x}" for x in g_limpos[:5])
                fonte = "Google Web"
        except Exception:
            ctx_web, fonte = "", ""

        # 2. DuckDuckGo HTML
        if not ctx_web.strip():
            try:
                d_url = f"https://html.duckduckgo.com/html/?q={q}"
                with urllib.request.urlopen(urllib.request.Request(d_url, headers=hdrs), timeout=7) as dr:
                    d_html = dr.read().decode("utf-8", errors="ignore")
                d_trechos = re.findall(r'class="result__snippet[^"]"[^>]>(.*?)</(?:a|div)>', d_html, re.S)
                d_limpos = [html.unescape(re.sub(r"<[^>]+>", "", t)).strip() for t in d_trechos if t.strip()]
                if d_limpos:
                    ctx_web = "\n".join(f"- {x}" for x in d_limpos[:5])
                    fonte = "DuckDuckGo Web"
            except Exception:
                ctx_web, fonte = "", ""

        # 3. Wikipédia
        if not ctx_web.strip():
            try:
                w_url = f"https://pt.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json&utf8=1"
                with urllib.request.urlopen(urllib.request.Request(w_url, headers=hdrs), timeout=7) as wr:
                    w_data = json.loads(wr.read().decode("utf-8", errors="ignore"))
                hits = w_data.get("query", {}).get("search", [])
                if hits:
                    ctx_web = "\n".join(
                        f"- {html.unescape(h.get('title',''))}: {html.unescape(re.sub(r'<[^>]+>', '', h.get('snippet','')))}"
                        for h in hits[:4]
                    )
                    fonte = "Wikipédia"
            except Exception as e_web:
                ctx_web = f"[erro busca web: {type(e_web)._name_}: {e_web}]"
                fonte = "Diagnóstico"
        if ctx_web and ctx_web.strip():
            response = (
                "🌐 As IAs não responderam. Busquei na internet por conta própria:\n\n"
                + ctx_web[:3800]
                + f"\n\n(Fonte: {fonte})"
            )
            ok = True
            prov = "Web Search (autônomo)"
            fonte_web = fonte
            erros = (erros or []) + ["fallback web forçado"]
        else:
            ctx2 = _search_ddg("explicação " + prompt[:200], n=4)
            if ctx2 and ctx2.strip():
                response = (
                    "🌐 Busca na web (alternativa):\n\n"
                    + ctx2[:3500]
                    + "\n\n(Fonte: Web aberta)"
                )
                ok = True
                prov = "Web Search (alternativa)"
                fonte_web = "Web aberta"
            else:
                response = (
                    "Não consegui contatar as IAs nem obter resultado útil na web neste momento. "
                    "Tente reformular a pergunta ou verifique as chaves de API / conexão."
                )
                prov = "sem resposta"
                st.session_state.last_info = "⚠️ IAs e web indisponíveis no momento"
                add_message(sid, "user", prompt)

            resposta_cofre = tratar_comando_cofre_chat(prompt)
        
            st.session_state.messages.append({"role": "assistant", "content": response})
            add_message(sid, "assistant", response)
            return response

    add_message(sid, "user", prompt)
    st.session_state.messages.append({"role": "assistant", "content": response})
    add_message(sid, "assistant", response)
    st.session_state.last_info = (
        f"✅ Respondeu: {prov}"
        + (f" (falhou: {'; '.join(erros)})" if erros else "")
        + (" · 🌐 web: " + fonte_web if fonte_web else "")
    )
    return response


# ============================================================
# RECONHECIMENTO (Whisper/Groq) E VOZ NEURAL (Edge TTS)
# ============================================================
def transcrever_audio(audio_bytes: bytes, mime: str = ""):
    api_key = _secret("GROQ_API_KEY")
    if not api_key:
        return "", "GROQ_API_KEY ausente (necessária para o reconhecimento Whisper)."
    if not audio_bytes:
        return "", "Áudio vazio."
    base = (mime or "audio/webm").split(";")[0]
    ext = "mp4" if "mp4" in base else "ogg" if "ogg" in base else "webm"
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (f"audio.{ext}", audio_bytes, base)},
            data={"model": "whisper-large-v3-turbo", "language": "pt", "temperature": "0", "prompt": "Conversa em português do Brasil com o assistente Zeus."},
            timeout=60,
        )
        if r.status_code != 200:
            return "", f"Transcrição falhou ({r.status_code}): {r.text[:120]}"
        texto = r.json().get("text", "").strip()
        if len(texto) < 2 or "legendas pela comunidade" in texto.lower():
            return "", ""
        return texto, ""
    except Exception as e:
        return "", f"Erro na transcrição: {e}"


def _limpar_para_fala(texto: str, limite: int = 700) -> str:
    texto = re.sub(r"```.*?```", " (código omitido) ", texto, flags=re.S)
    texto = re.sub(r"[*#`_>~|]", "", texto).strip()
    if len(texto) > limite:
        corte = texto[:limite]
        fim = max(corte.rfind(". "), corte.rfind("! "), corte.rfind("? "))
        texto = corte[: fim + 1] if fim > 200 else corte
    return texto


PITCH_ATUAL = "+0Hz"
VOLUME_ATUAL = "+0%"


async def _edge_synth(texto, voz, rate):
    import edge_tts
    chunks = []
    async for c in edge_tts.Communicate(texto, voz, rate=rate, volume=VOLUME_ATUAL, pitch=PITCH_ATUAL).stream():
        if c["type"] == "audio":
            chunks.append(c["data"])
    return b"".join(chunks)


def sintetizar(texto, voz, rate=1.0):
    texto = _limpar_para_fala(texto)
    if not texto:
        return None
    pct = f"{int(round((rate - 1) * 100)):+d}%"
    try:
        return asyncio.run(asyncio.wait_for(_edge_synth(texto, voz, pct), timeout=25)) or None
    except Exception as e:
        st.session_state.tts_erro = str(e)[:150]
        return None


FALLBACK_VOZES = {
    "Francisca (pt-BR ♀)": "pt-BR-FranciscaNeural",
    "Antonio (pt-BR ♂)": "pt-BR-AntonioNeural",
    "Raquel (pt-PT ♀)": "pt-PT-RaquelNeural",
    "Duarte (pt-PT ♂)": "pt-PT-DuarteNeural",
}


@st.cache_data(ttl=86400, show_spinner=False)
def listar_vozes_edge():
    try:
        import edge_tts
        todas = asyncio.run(edge_tts.list_voices())
        pt = [v for v in todas if v["Locale"].lower().startswith("pt-")]
        vozes = {}
        for v in pt:
            nome = v["ShortName"].split("-", 2)[-1].replace("Neural", "")
            vozes[f"{nome} ({v['Locale']} {'♀' if v['Gender'] == 'Female' else '♂'})"] = v["ShortName"]
        return vozes or FALLBACK_VOZES
    except Exception:
        return FALLBACK_VOZES


# ============================================================
# BUSCA NA INTERNET — v4.0 (Google + DDGS Multi-Busca + Wiki)
# ============================================================
WEB_TRIGGERS = (
    "hoje", "agora", "atual", "atualmente", "últimas", "ultimas", "notícia", "noticia", "recente",
    "pesquise", "pesquisa", "busque", "procure", "google", "internet", "na web", "cotação", "cotacao",
    "dólar", "dolar", "preço", "preco", "clima", "previsão", "previsao", "resultado", "placar",
    "quem ganhou", "quem é o atual", "lançamento", "lancamento", "versão mais nova", "ao vivo",
    "selic", "ipca", "cdi", "bitcoin", "btc", "eth", "ethereum", "solana", "cripto", "bolsa", "ibovespa",
)

_STOP_PREFIXOS = (
    "zeus", "ei zeus", "olá", "ola", "oi", "bom dia", "boa tarde", "boa noite",
    "por favor", "pfv", "pf", "me diga", "me diz", "me fale", "me fala",
    "você pode", "voce pode", "poderia", "pode", "gostaria", "queria", "quero",
    "pesquise", "pesquisa", "pesquisar", "busque", "busca", "buscar", "procure",
    "procura", "procurar", "verifique", "verifica", "confira", "consulte", "consulta",
    "google", "internet", "na web", "na internet", "no google",
)

_STOP_PALAVRAS = {
    "por favor", "pfv", "pf", "zeus", "ei", "olá", "ola", "oi", "bom dia", "boa tarde",
    "boa noite", "me", "mim", "vc", "voce", "você", "para", "pra", "que", "qual", "quais",
    "sobre", "aqui", "agora", "por gentileza", "obrigado", "obrigada", "grato",
    "faco", "faço", "fazer", "saber", "dizer", "falar", "trazer", "traga", "mostre",
    "mande", "envie", "fonte", "fontes", "link", "links",
}

_RE_URL = re.compile(r"https?://\S+|www\.\S+")
_RE_EMOJI = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F1E6-\U0001F1FF" "]+",
    flags=re.UNICODE,
)


def _limpar_query(texto, max_len=160):
    if not texto:
        return ""
    q = str(texto)
    q = _RE_URL.sub(" ", q)
    q = _RE_EMOJI.sub(" ", q)
    q = re.sub(r"\s+", " ", q).strip()
    low = q.lower()
    mudou = True
    while mudou:
        mudou = False
        for p in _STOP_PREFIXOS:
            if low.startswith(p + " ") or low == p:
                q = q[len(p):].lstrip(" ,.:;!?-")
                low = q.lower()
                mudou = True
    tokens = [t for t in q.split() if t.lower().strip(".,;:!?") not in _STOP_PALAVRAS]
    q = " ".join(tokens).strip(" ,.;:!?-")
    return q[:max_len]


def _tokens_relevantes(texto, min_len=3):
    if not texto:
        return set()
    t = re.sub(r"[^\wÀ-ÿ\s]", " ", str(texto).lower())
    return {w for w in t.split() if len(w) >= min_len and w not in _STOP_PALAVRAS}


def _resultado_no_tema(query_limpa, resultado, limiar=0.30):
    q_tokens = _tokens_relevantes(query_limpa)
    r_tokens = _tokens_relevantes(resultado)
    if not q_tokens or not r_tokens:
        return False
    inter = q_tokens & r_tokens
    if len(q_tokens) == 1:
        return len(inter) == 1
    return (len(inter) / len(q_tokens)) >= limiar and len(inter) >= 1


def _reformular_query(q):
    if not q:
        return ""
    ruido = {
        "que", "qual", "quais", "quando", "onde", "como", "porque", "por", "para",
        "pra", "de", "do", "da", "dos", "das", "o", "a", "os", "as", "um", "uma",
        "é", "eh", "foi", "será", "sera", "está", "esta", "tem", "há", "ha", "hoje", "agora",
    }
    toks = [t for t in q.split() if t.lower().strip(".,;:!?") not in ruido]
    base = " ".join(toks).strip()[:110]
    if base and not re.search(r"\b20\d{2}\b", base):
        ano = time.strftime("%Y")
        return f"{base} {ano}"[:120]
    return base


# ------------------- buscadores -------------------

def _search_google(q, n=5):
    """Tenta buscar no Google (pode falhar em servidores de nuvem, mas tentamos)."""
    linhas = []
    try:
        from googlesearch import search as google_search
        for r in google_search(
            q,
            num_results=int(n or 5),
            lang="pt",
            region="br",
            advanced=True,
            sleep_interval=0.5,
            timeout=10,
        ):
            titulo = (getattr(r, "title", "") or "").strip()
            url = (getattr(r, "url", "") or "").strip()
            desc = (getattr(r, "description", "") or "").strip()
            if titulo and url:
                linhas.append(f"- {titulo}: {desc} ({url})")
    except Exception:
        pass
    return "\n".join(linhas)


def _search_multi(q, n=5):
    """Busca no Bing, DuckDuckGo e Yahoo usando ddgs."""
    linhas = []
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            resultados = ddgs.text(
                q,
                region="br-pt",
                safesearch="moderate",
                max_results=int(n or 5),
            )
            if resultados:
                for r in resultados:
                    titulo = (r.get("title") or "").strip()
                    link = (r.get("href") or "").strip()
                    corpo = (r.get("body") or "").strip()
                    if titulo and link:
                        linhas.append(f"- {titulo}: {corpo} ({link})")
    except Exception:
        pass
    return "\n".join(linhas)


def _search_wiki(q, n=4):
    try:
        r = requests.get(
            "https://pt.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": q,
                "format": "json",
                "srlimit": int(n or 4),
            },
            headers={"User-Agent": "ZeusBot/4.0 (https://streamlit.app)"},
            timeout=10,
        )
        if r.status_code != 200:
            return ""
        itens = r.json().get("query", {}).get("search", [])
        linhas = []
        for i in itens:
            titulo = (i.get("title") or "").strip()
            snip = re.sub(r"<[^>]+>", "", i.get("snippet") or "").strip()
            if titulo:
                slug = titulo.replace(" ", "_")
                linhas.append(f"- {titulo}: {snip} (https://pt.wikipedia.org/wiki/{slug})")
        return "\n".join(linhas)
    except Exception:
        return ""


# ------------------- orquestração -------------------

_FONTES_WEB = (
    ("Google", _search_google),
    ("Bing/DuckDuckGo/Yahoo", _search_multi),
    ("Wikipédia", _search_wiki),
)


def _executar_fontes(q, n, limiar=0.20):
    coletados = []
    fontes_usadas = []
    for nome, fn in _FONTES_WEB:
        try:
            txt = fn(q, n)
        except Exception:
            txt = ""
        txt = (txt or "").strip()
        if not txt:
            continue

        if "Wikipédia" in nome and "_resultado_no_tema" in globals():
            try:
                if not _resultado_no_tema(q, txt, limiar=limiar):
                    continue
            except Exception:
                pass

        coletados.append(f"[{nome}]\n{txt}")
        fontes_usadas.append(nome)
        if len("\n\n".join(coletados)) >= 1200:
            break

    return "\n\n".join(coletados), ", ".join(fontes_usadas)


def web_search(q, n=5):
    q_limpa = _limpar_query(q) if "_limpar_query" in globals() else (q or "").strip()
    if not q_limpa:
        return "", ""

    res_tavily = buscar_web_tavily(q_limpa, max_results=n)
    if res_tavily and res_tavily.strip():
        return res_tavily.strip(), "Tavily"

    txt, fonte = _executar_fontes(q_limpa, n, limiar=0.20)
    if txt:
        return txt, fonte

    if "_reformular_query" in globals():
        q2 = _reformular_query(q_limpa)
        if q2 and q2 != q_limpa:
            txt2, fonte2 = _executar_fontes(q2, n, limiar=0.15)
            if txt2:
                return txt2, f"{fonte2} (re-busca)"

    return "", ""


def precisa_web(prompt):
    modo = st.session_state.get("web_mode", "Automática")
    if modo == "Desligada":
        return False
    if modo == "Sempre":
        return True
    low = (prompt or "").lower()
    gatilhos = WEB_TRIGGERS if "WEB_TRIGGERS" in globals() else ()
    return (
        any(t in low for t in gatilhos)
        or bool(re.search(r"\b20(2[4-9]|3[0-9])\b", low))
        or len(low.split()) <= 5
    )


def buscar_web_tavily(query: str, max_results: int = 5) -> str:
    api_key = (
        (st.secrets.get("TAVILY_API_KEY") if hasattr(st, "secrets") else "")
        or os.getenv("TAVILY_API_KEY")
        or ""
    ).strip()
    if not api_key:
        return ""
    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "search_depth": "basic",
                "include_answer": True,
                "max_results": int(max_results or 5),
            },
            timeout=15,
        )
        if resp.status_code != 200:
            return ""
        data = resp.json()
        partes = []
        if data.get("answer"):
            partes.append(f"Resumo direto: {data['answer']}")
        for item in data.get("results", []) or []:
            titulo = (item.get("title") or "").strip()
            url = (item.get("url") or "").strip()
            conteudo = (item.get("content") or "").strip()
            if titulo or conteudo:
                partes.append(f"- {titulo} ({url}): {conteudo}")
        return "\n".join(partes)
    except Exception:
        return ""


_REGRAS_WEB_LIVRE = (
    "INSTRUÇÕES DE RESPOSTA:\n"
    "1. Priorize os fatos presentes em [DADOS DA INTERNET] quando houver resultados relevantes.\n"
    "2. Se [DADOS DA INTERNET] estiver vazio, incompleto ou não trouxer a resposta exata, responda livremente usando seu conhecimento geral (LLMs) de forma clara e útil, sem dizer que falhou ou travou.\n"
    "3. Nunca invente URLs que não estejam no texto; se citar links, use apenas os que aparecerem.\n"
)


def enriquecer_com_web(prompt):
    hoje = time.strftime("%d/%m/%Y")
    if not precisa_web(prompt):
        return prompt, "llm_direto"

    ctx_web, fonte = web_search(prompt)
    if not ctx_web:
        novo = (
            f"[CONTEXTO WEB em {hoje}: sem resultados diretos na busca]\n"
            + _REGRAS_WEB_LIVRE
            + "\nResponda à pergunta do usuário da melhor forma possível usando seu conhecimento.\n"
            "Pergunta do usuário: " + (prompt or "")
        )
        return novo, "fallback_llm"

    novo = (
        f"[DADOS DA INTERNET em {hoje}, via {fonte}]\n"
        + ctx_web[:4500]
        + "\n[FIM DOS DADOS]\n\n"
        + _REGRAS_WEB_LIVRE
        + "\nPergunta do usuário: " + (prompt or "")
    )
    return novo, fonte
# ============================================================
# GERAÇÃO DE MÍDIA
# ============================================================
def _mime_img(b):
    return "image/png" if b[:4] == b"\x89PNG" else "image/webp" if b[8:12] == b"WEBP" else "image/jpeg"


def _to_bytes(obj):
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj)
    import io as _io
    buf = _io.BytesIO()
    obj.save(buf, format="PNG")
    return buf.getvalue()


def _hf_client(timeout=120):
    from huggingface_hub import InferenceClient
    return InferenceClient(api_key=_secret("HUGGINGFACE_API_KEY"), timeout=timeout)


def _img_hf(prompt):
    if not _secret("HUGGINGFACE_API_KEY"):
        raise RuntimeError("sem chave")
    modelos = [m for m in [_secret("HF_IMAGE_MODEL")] if m] + ["black-forest-labs/FLUX.1-schnell", "stabilityai/stable-diffusion-xl-base-1.0"]
    erros = []
    try:
        client = _hf_client(120)
        for model in modelos:
            try:
                return _to_bytes(client.text_to_image(prompt, model=model))
            except Exception as e:
                erros.append(model.split("/")[-1] + ": " + str(e)[:80])
    except ImportError:
        erros.append("falta huggingface_hub no requirements.txt")
    for model in modelos:
        try:
            r = requests.post(
                f"https://router.huggingface.co/hf-inference/models/{model}",
                headers={"Authorization": "Bearer " + _secret("HUGGINGFACE_API_KEY")},
                json={"inputs": prompt}, timeout=120,
            )
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                return r.content
            erros.append(f"REST {model.split('/')[-1]} ({r.status_code})")
        except Exception as e:
            erros.append("REST: " + str(e)[:60])
    raise RuntimeError(" | ".join(erros)[:300])


def _gemini_image_call(parts):
    key = _secret("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    model = _secret("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image"
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        json={"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}},
        timeout=120,
    )
    if r.status_code != 200:
        raise RuntimeError(f"({r.status_code}) {r.text[:100]}")
    for part in r.json()["candidates"][0]["content"]["parts"]:
        d = part.get("inlineData") or part.get("inline_data")
        if d:
            return base64.b64decode(d["data"])
    raise RuntimeError("Gemini não devolveu imagem (conta sem cota de imagem?)")


def _img_gemini(prompt):
    return _gemini_image_call([{"text": prompt}])


def _img_pollinations(prompt):
    from urllib.parse import quote
    ultimo = ""
    for tentativa in range(2):
        r = requests.get(
            "https://image.pollinations.ai/prompt/" + quote(prompt[:600]),
            params={"width": 1024, "height": 1024, "nologo": "true", "model": "flux"},
            headers={"User-Agent": "Mozilla/5.0 (Zeus/3.0)"}, timeout=120,
        )
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            return r.content
        ultimo = f"({r.status_code})"
        if r.status_code == 429 and tentativa == 0:
            time.sleep(16)
            continue
        break
    raise RuntimeError(ultimo)


def _img_deepinfra(prompt):
    key = _secret("DEEPINFRA_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    modelo = _secret("DEEPINFRA_IMAGE_MODEL") or "black-forest-labs/FLUX-1-schnell"
    erros = []
    if OpenAI is not None:
        try:
            client = OpenAI(api_key=key, base_url="https://api.deepinfra.com/v1/openai", timeout=120)
            resp = client.images.generate(model=modelo, prompt=prompt)
            return base64.b64decode(resp.data[0].b64_json)
        except Exception as e:
            erros.append("cliente OpenAI: " + str(e)[:100])
    for body in ({"prompt": prompt, "size": "1024x1024", "n": 1, "model": modelo}, {"prompt": prompt, "size": "1024x1024", "n": 1}):
        try:
            r = requests.post(
                "https://api.deepinfra.com/v1/openai/images/generations",
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                json=body, timeout=120,
            )
            if r.status_code == 200:
                return base64.b64decode(r.json()["data"][0]["b64_json"])
            erros.append(f"REST ({r.status_code}) {r.text[:60]}")
        except Exception as e:
            erros.append("REST: " + str(e)[:60])
    raise RuntimeError(" | ".join(erros)[:300])


OPENROUTER_BASE = "https://openrouter.ai/api/v1"


def _or_headers(key):
    return {"Authorization": "Bearer " + key, "Content-Type": "application/json", "X-Title": "Zeus 3.0"}


def _or_extrair_imagem(js):
    msg = js["choices"][0]["message"]
    for im in msg.get("images") or []:
        url = (im.get("image_url") or {}).get("url") or im.get("url", "")
        if url.startswith("data:"):
            return base64.b64decode(url.split(",", 1)[1])
        if url.startswith("http"):
            return requests.get(url, timeout=60).content
    raise RuntimeError("OpenRouter não devolveu imagem")


def _img_openrouter(prompt):
    key = _secret("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    modelo = _secret("OPENROUTER_IMAGE_MODEL") or "google/gemini-2.5-flash-image"
    erros = []
    try:
        r = requests.post(OPENROUTER_BASE + "/images", headers=_or_headers(key), json={"model": modelo, "prompt": prompt}, timeout=120)
        if r.status_code == 200:
            return base64.b64decode(r.json()["data"][0]["b64_json"])
        erros.append(f"/images ({r.status_code}) {r.text[:70]}")
    except Exception as e:
        erros.append("/images: " + str(e)[:60])
    r = requests.post(
        OPENROUTER_BASE + "/chat/completions", headers=_or_headers(key),
        json={"model": modelo, "messages": [{"role": "user", "content": prompt}], "modalities": ["image", "text"]},
        timeout=120,
    )
    if r.status_code != 200:
        raise RuntimeError(" | ".join(erros + [f"chat ({r.status_code}) {r.text[:70]}"]))
    try:
        return _or_extrair_imagem(r.json())
    except Exception as e:
        raise RuntimeError(" | ".join(erros + [str(e)]))


def _edit_openrouter(img, prompt):
    key = _secret("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    modelo = _secret("OPENROUTER_IMAGE_MODEL") or "google/gemini-2.5-flash-image"
    uri = "data:" + _mime_img(img) + ";base64," + base64.b64encode(img).decode()
    r = requests.post(
        OPENROUTER_BASE + "/chat/completions", headers=_or_headers(key),
        json={
            "model": modelo, "modalities": ["image", "text"],
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}}]}],
        },
        timeout=180,
    )
    if r.status_code != 200:
        raise RuntimeError(f"({r.status_code}) {r.text[:100]}")
    return _or_extrair_imagem(r.json())


def _vis_openrouter(k, b, m, p):
    return _vis_openai(
        OPENROUTER_BASE + "/chat/completions", k, _secret("OPENROUTER_VISION_MODEL") or "google/gemini-2.5-flash",
        b, m, p, extra={"X-Title": "Zeus 3.0"},
    )


IMAGE_CASCADE = [
    ("DeepInfra", _img_deepinfra), ("OpenRouter", _img_openrouter), ("Hugging Face", _img_hf),
    ("Gemini", _img_gemini), ("Pollinations (sem chave)", _img_pollinations),
]


def make_image(prompt, log):
    for nome, fn in IMAGE_CASCADE:
        try:
            data = fn(prompt)
            log.append("✅ Imagem criada por: " + nome)
            return data
        except Exception as e:
            log.append("❌ Imagem " + nome + ": " + str(e)[:160])
    return None


def _edit_gemini(img, prompt):
    return _gemini_image_call([{"text": prompt}, {"inline_data": {"mime_type": _mime_img(img), "data": base64.b64encode(img).decode()}}])


def _edit_hf(img, prompt):
    if not _secret("HUGGINGFACE_API_KEY"):
        raise RuntimeError("sem chave")
    modelos = [m for m in [_secret("HF_EDIT_MODEL")] if m] + ["black-forest-labs/FLUX.1-Kontext-dev", "Qwen/Qwen-Image-Edit"]
    client = _hf_client(180)
    erros = []
    for model in modelos:
        try:
            return _to_bytes(client.image_to_image(img, prompt=prompt, model=model))
        except Exception as e:
            erros.append(model.split("/")[-1] + ": " + str(e)[:80])
    raise RuntimeError(" | ".join(erros)[:300])


def _edit_deepinfra(img, prompt):
    key = _secret("DEEPINFRA_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    model = _secret("DEEPINFRA_EDIT_MODEL") or "black-forest-labs/FLUX.1-Kontext-dev"
    r = requests.post(
        "https://api.deepinfra.com/v1/images/edits",
        headers={"Authorization": "Bearer " + key},
        files={"image": ("foto.jpg", img, _mime_img(img))},
        data={"prompt": prompt, "model": model, "n": "1", "response_format": "b64_json"},
        timeout=180,
    )
    if r.status_code != 200:
        raise RuntimeError(f"({r.status_code}) {r.text[:100]}")
    d = r.json()["data"][0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return requests.get(d["url"], timeout=60).content
    raise RuntimeError("DeepInfra não devolveu imagem")


EDIT_CASCADE = [
    ("DeepInfra (edita a sua foto)", _edit_deepinfra), ("OpenRouter (edita a sua foto)", _edit_openrouter),
    ("Gemini (edita a sua foto)", _edit_gemini), ("Hugging Face (edita a sua foto)", _edit_hf),
]


def editar_imagem(img, prompt_edicao, descricao, log):
    for nome, fn in EDIT_CASCADE:
        try:
            out = fn(img, prompt_edicao)
            log.append("✅ Foto editada por: " + nome)
            return out, "editada"
        except Exception as e:
            log.append("❌ " + nome + ": " + str(e)[:160])
    log.append("↪️ Nenhuma IA editou a foto original; recriando a partir da descrição")
    out = make_image((descricao + ". " + prompt_edicao)[:900], log)
    return out, ("recriada" if out else "")


def make_video(prompt, log, img=None):
    if not _secret("HUGGINGFACE_API_KEY"):
        log.append("⚪ Vídeo: sem HUGGINGFACE_API_KEY")
        return None
    try:
        client = _hf_client(600)
    except ImportError:
        log.append("❌ Vídeo: falta huggingface_hub no requirements.txt")
        return None
    if img is not None and hasattr(client, "image_to_video"):
        try:
            model = _secret("HF_I2V_MODEL") or "Wan-AI/Wan2.2-I2V-A14B"
            out = client.image_to_video(img, prompt=prompt, model=model)
            log.append("✅ Vídeo (foto→vídeo): " + model)
            return _to_bytes(out)
        except Exception as e:
            log.append("❌ Vídeo foto→vídeo: " + str(e)[:160])
    try:
        model = _secret("HF_VIDEO_MODEL") or "Wan-AI/Wan2.1-T2V-1.3B"
        out = client.text_to_video(prompt, model=model)
        log.append("✅ Vídeo (texto→vídeo): " + model)
        return _to_bytes(out)
    except Exception as e:
        log.append("❌ Vídeo texto→vídeo: " + str(e)[:160] + " (modelo pode exigir plano pago; troque com HF_VIDEO_MODEL)")
    return None


# ============================================================
# PIPELINE MULTI-IA
# ============================================================
def _llm(prompt, system, log, etapa):
    ok, texto, prov, erros = get_llm_response(
        st.session_state.session_id, prompt, st.session_state.get("model_sel", "groq"), system=system, use_history=False,
    )
    if ok:
        extra = " (fallback: " + "; ".join(erros) + ")" if erros else ""
        log.append("✅ " + etapa + ": " + str(prov) + extra)
        return texto
    log.append("❌ " + etapa + ": " + texto[:150])
    return ""


def run_pipeline(pedido, quer_img, quer_vid):
    log = []
    contexto, fonte = web_search(pedido)
    log.append("🔎 Busca (" + fonte + "): ok" if contexto else "⚪ Busca: sem resultados, seguindo sem dados da web")
    resumo = ""
    if contexto:
        resumo = _llm(
            "Pedido: " + pedido + "\n\nContexto da web:\n" + contexto[:4000],
            "Você é um pesquisador. Resuma em português, em até 8 linhas objetivas, os fatos úteis do contexto para atender ao pedido. Não invente nada.",
            log, "Resumo da pesquisa",
        )
    sys_b = (
        "Você é engenheiro de prompts para IAs de mídia. Responda EXATAMENTE em 2 linhas, sem mais nada:\n"
        "IMAGEM: <prompt detalhado em inglês: sujeito, estilo, iluminação, composição, cores, câmera>\n"
        "VIDEO: <prompt em inglês descrevendo ação e movimento de câmera em 5 segundos>"
    )
    bruto = _llm("Pedido: " + pedido + "\n\nFatos:\n" + resumo, sys_b, log, "Prompt otimizado")
    m_img = re.search(r"IMAGEM:\s*(.+)", bruto or "")
    m_vid = re.search(r"VIDEO:\s*(.+)", bruto or "")
    prompt_img = m_img.group(1).strip() if m_img else pedido
    prompt_vid = m_vid.group(1).strip() if m_vid else prompt_img
    img = make_image(prompt_img, log) if quer_img else None
    vid = make_video(prompt_vid, log) if quer_vid else None
    return {"log": log, "resumo": resumo, "prompt_img": prompt_img, "prompt_vid": prompt_vid, "img": img, "vid": vid}


def render_pipeline_ui():
    with st.expander("🔗 Pipeline Multi-IA (busca → prompt otimizado → imagem/vídeo)", expanded=False):
        pedido = st.text_area("O que você quer criar?", key="pipe_req", placeholder="Ex.: um dragão de cristal sobre uma cidade futurista em 2026")
        c1, c2 = st.columns(2)
        quer_img = c1.checkbox("🖼️ Gerar imagem", value=True, key="pipe_img")
        quer_vid = c2.checkbox("🎬 Gerar vídeo (experimental)", value=False, key="pipe_vid")
        if st.button("🚀 Executar pipeline", key="pipe_run") and pedido.strip():
            with st.spinner("Encadeando IAs..."):
                st.session_state.pipe_res = run_pipeline(pedido.strip(), quer_img, quer_vid)
        res = st.session_state.get("pipe_res")
        if res:
            if res["resumo"]:
                st.markdown("**Resumo da pesquisa**")
                st.write(res["resumo"])
            st.markdown("**Prompt otimizado (imagem)**")
            st.code(res["prompt_img"], language="text")
            if res["img"]:
                st.image(res["img"], caption="Imagem gerada")
            if res["vid"]:
                st.video(res["vid"])
            with st.expander("Log do pipeline e fallbacks", expanded=not (res["img"] or res["vid"])):
                st.write("\n\n".join(res["log"]))


# ============================================================
# VISÃO
# ============================================================
def _vis_openai(url, key, model, img_b64, mime, prompt, extra=None):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    if extra:
        headers.update(extra)
    r = requests.post(
        url, headers=headers,
        json={
            "model": model, "max_tokens": 700,
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": "data:" + mime + ";base64," + img_b64}}]}],
        },
        timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"({r.status_code}) {r.text[:90]}")
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


def _vis_groq(k, b, m, p):
    return _vis_openai(
        "https://api.groq.com/openai/v1/chat/completions", k, _secret("GROQ_VISION_MODEL") or "meta-llama/llama-4-scout-17b-16e-instruct", b, m, p,
    )


def _gemini_generate(key, payload, modelos=None):
    modelos = modelos or ([x for x in [_secret("GEMINI_VISION_MODEL")] if x] + ["gemini-2.5-flash", "gemini-flash-latest"])
    ultimo = ""
    for model in modelos:
        for ver in ("v1", "v1beta"):
            r = requests.post(
                f"https://generativelanguage.googleapis.com/{ver}/models/{model}:generateContent",
                headers={"Content-Type": "application/json", "x-goog-api-key": key}, json=payload, timeout=90,
            )
            if r.status_code == 200:
                return "".join(x.get("text", "") for x in r.json()["candidates"][0]["content"]["parts"]).strip()
            ultimo = f"({r.status_code}) {r.text[:90]}"
            if r.status_code in (401, 403, 429):
                raise RuntimeError(ultimo)
    raise RuntimeError(ultimo)


def analisar_imagem(img_b64, mime, pergunta):
    key = _secret("GEMINI_API_KEY")
    if not key:
        return "❌ GEMINI_API_KEY ausente."
    try:
        return _gemini_generate(key, {"contents": [{"role": "user", "parts": [{"text": pergunta}, {"inline_data": {"mime_type": mime, "data": img_b64}}]}]})
    except Exception as e:
        return "❌ Erro na análise: " + str(e)[:200]


def _vis_gemini(k, b, m, p):
    return _gemini_generate(k, {"contents": [{"role": "user", "parts": [{"text": p}, {"inline_data": {"mime_type": m, "data": b}}]}]})


def _vis_claude(k, b, m, p):
    model = _secret("ANTHROPIC_MODEL") or "claude-haiku-5-5"
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": k, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
        json={"model": model, "max_tokens": 900, "messages": [{"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": m, "data": b}}, {"type": "text", "text": p}]}]},
        timeout=60,
    )
    if r.status_code != 200:
        raise RuntimeError(f"({r.status_code}) {r.text[:90]}")
    return "".join(x.get("text", "") for x in r.json()["content"]).strip()


def _vis_hf(k, b, m, p):
    return _vis_openai("https://router.huggingface.co/v1/chat/completions", k, _secret("HF_VISION_MODEL") or "Qwen/Qwen2.5-VL-7B-Instruct", b, m, p)


def _vis_github(k, b, m, p):
    return _vis_openai(
        "https://models.github.ai/inference/chat/completions", k, _secret("GITHUB_VISION_MODEL") or "openai/gpt-4.1-mini", b, m, p,
        extra={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
    )


def _vis_deepinfra(k, b, m, p):
    modelos = [x for x in [_secret("DEEPINFRA_VISION_MODEL")] if x] + ["Qwen/Qwen2.5-VL-32B-Instruct", "meta-llama/Llama-3.2-11B-Vision-Instruct"]
    ultimo = None
    for model in modelos:
        try:
            return _vis_openai("https://api.deepinfra.com/v1/openai/chat/completions", k, model, b, m, p)
        except Exception as e:
            ultimo = e
    raise ultimo


VISION_CASCADE = {
    "deepinfra": _vis_deepinfra, "openrouter": _vis_openrouter, "groq": _vis_groq,
    "gemini": _vis_gemini, "claude": _vis_claude, "huggingface": _vis_hf, "github": _vis_github,
}


def ask_vision(img_bytes, comando):
    img_b64, mime = base64.b64encode(img_bytes).decode(), _mime_img(img_bytes)
    escolhido = st.session_state.get("model_sel", "groq")
    ordem = []
    for p_ in ["gemini", escolhido] + PROVIDERS:
        if p_ not in ordem:
            ordem.append(p_)
    log = []
    for prov in ordem:
        if prov not in VISION_CASCADE:
            continue
        key = _secret(KEYS[prov])
        if not key:
            log.append("⚪ Visão " + prov + ": sem chave")
            continue
        try:
            txt = VISION_CASCADE[prov](key, img_b64, mime, comando)
            if txt:
                log.append("✅ Visão: " + prov + " enxergou a foto")
                return txt, prov, log
        except Exception as e:
            log.append("❌ Visão " + prov + ": " + str(e)[:120])
    return None, None, log


# ============================================================
# ESTÚDIO
# ============================================================
ACOES = ["Descrever", "Editar foto", "Criar vídeo", "Editar foto + vídeo"]
ESTILOS_FOTO = {
    "Automático": "", "Realista HD": "ultra realistic, sharp details, natural skin texture, professional photography",
    "Cyberpunk neon": "cyberpunk neon lights, futuristic city glow, magenta and cyan rim light",
    "Anime": "anime style, vibrant colors, clean line art", "Pintura a óleo": "classic oil painting, visible brush strokes, rich textures",
    "Retrato de estúdio": "professional studio portrait, soft key light, shallow depth of field",
    "Preto e branco cinematográfico": "cinematic black and white, high contrast, film grain",
    "Fantasia épica": "epic fantasy art, dramatic lighting, magical atmosphere",
    "Cartoon 3D": "3D cartoon render, soft shading, vivid colors",
    "Aquarela": "delicate watercolor painting, soft bleeding colors, paper texture",
}
MOVIMENTOS_VIDEO = {
    "Automático": "", "Zoom lento (aproximar)": "slow zoom in", "Panorâmica lateral": "smooth horizontal pan",
    "Câmera orbitando": "slow orbiting camera around the subject", "Câmera na mão (realista)": "natural handheld camera shake",
    "Animação sutil (respirar e piscar)": "subtle natural animation, breathing, blinking, hair moving in the wind",
    "Cinematográfico dramático": "dramatic cinematic push-in with moving light",
}


def executar_estudio(img, comando, acao, estilo="Automático", movimento="Automático"):
    log = []
    extra_estilo, extra_mov = ESTILOS_FOTO.get(estilo, ""), MOVIMENTOS_VIDEO.get(movimento, "")
    res = {"orig": img, "acao": acao, "desc": "", "prompt_edit": "", "prompt_vid": "", "img": None, "modo_img": "", "vid": None, "log": log}
    if acao == "Descrever":
        txt, prov, vlog = ask_vision(img, comando or "Descreva o que você vê.")
        log.extend(vlog)
        res["desc"] = txt or ""
        return res
    desc, prov, vlog = ask_vision(img, "Describe this photo in detail in English (people, clothing, pose, background, colors, lighting, framing). Max 8 lines.")
    log.extend(vlog)
    res["desc"] = desc or ""
    sys_p = (
        "You are a prompt engineer for image-editing and video AIs. Reply EXACTLY 2 lines, nothing else:\n"
        "EDIT: <instruction to edit the ORIGINAL photo as requested, keeping the person's identity, pose and composition>\n"
        "VIDEO: <5-second motion prompt: subtle animation and camera movement for this photo>"
    )
    bruto = _llm(
        "Photo description:\n" + (desc or "(unavailable)") + "\n\nUser request (Portuguese): " + (comando or "melhore esta foto")
        + ("\n\nRequired visual style: " + extra_estilo if extra_estilo else "") + ("\n\nCamera motion for the video: " + extra_mov if extra_mov else ""),
        sys_p, log, "Comando para as IAs de imagem",
    )
    m_e = re.search(r"EDIT:\s*(.+)", bruto or "")
    m_v = re.search(r"VIDEO:\s*(.+)", bruto or "")
    res["prompt_edit"] = m_e.group(1).strip() if m_e else ((comando or "enhance this photo, keep identity") + (", " + extra_estilo if extra_estilo else ""))
    res["prompt_vid"] = m_v.group(1).strip() if m_v else res["prompt_edit"]
    if acao in ("Editar foto", "Editar foto + vídeo"):
        res["img"], res["modo_img"] = editar_imagem(img, res["prompt_edit"], desc or "", log)
    if acao in ("Criar vídeo", "Editar foto + vídeo"):
        res["vid"] = make_video(res["prompt_vid"], log, res["img"] or img)
    return res


def mostrar_estudio_res(res):
    if res.get("desc"):
        st.markdown("**👁️ O que a IA viu / respondeu**")
        st.write(res["desc"])
    if res.get("prompt_edit"):
        st.markdown("**Comando enviado às IAs de imagem**")
        st.code(res["prompt_edit"], language="text")
    if res.get("img"):
        c1, c2 = st.columns(2)
        c1.image(res["orig"], caption="Original")
        legenda = "Foto editada" if res["modo_img"] == "editada" else "Recriada a partir da descrição (nenhuma IA conseguiu editar a original)"
        c2.image(res["img"], caption=legenda)
        c2.download_button("⬇️ Baixar foto", res["img"], file_name="zeus_foto.png", mime="image/png", key="dl_estudio_img")
    if res.get("vid"):
        st.video(res["vid"])
        st.download_button("⬇️ Baixar vídeo", res["vid"], file_name="zeus_video.mp4", mime="video/mp4", key="dl_estudio_vid")
    pediu_midia = res.get("acao") != "Descrever"
    falhou = pediu_midia and not (res.get("img") or res.get("vid"))
    with st.expander("Log das IAs (erros e fallbacks)", expanded=falhou):
        st.write("\n\n".join(res["log"]))


def render_estudio_ui():
    tem = bool(st.session_state.get("estudio_res"))
    with st.expander("🎨 Estúdio Multi-IA (foto → editar → vídeo)", expanded=tem):
        up = st.file_uploader("📁 Enviar uma foto (ou use a câmera do menu lateral)", type=["jpg", "jpeg", "png", "webp"], key="estudio_up")
        if up is not None:
            dados = up.getvalue()
            h = hashlib.md5(dados).hexdigest()
            if h != st.session_state.get("up_last"):
                st.session_state.up_last = h
                st.session_state.foto_bytes = dados
        foto = st.session_state.get("foto_bytes")
        if foto:
            st.image(foto, caption="Foto ativa", width=220)
        else:
            st.info("Tire uma foto na câmera lateral ou envie uma aqui.")
        comando = st.text_input("O que fazer com a foto?", value="Melhore esta foto deixando-a mais nítida e com visual cyberpunk", key="estudio_cmd")
        acao = st.radio("Ação", ACOES, index=1, key="estudio_acao", horizontal=True)
        col_a, col_b = st.columns(2)
        estilo = col_a.selectbox("🎨 Estilo da foto", list(ESTILOS_FOTO.keys()), key="estudio_estilo")
        movimento = col_b.selectbox("🎬 Movimento do vídeo", list(MOVIMENTOS_VIDEO.keys()), key="estudio_mov")
        if st.button("🚀 Executar", key="estudio_run", disabled=not foto):
            with st.spinner("As IAs estão conversando entre si..."):
                st.session_state.estudio_res = executar_estudio(foto, comando, acao, estilo, movimento)
            st.rerun()
        res = st.session_state.get("estudio_res")
        if res:
            mostrar_estudio_res(res)


def render_camera_sidebar():
    st.subheader("📷 Câmera direta")
    foto = st.camera_input("Tirar foto", key="cam_foto", label_visibility="collapsed")
    comando = st.text_input("Comando para a foto", value="Descreva o que você vê.", key="cam_cmd")
    acao = st.selectbox("Ação", ACOES, key="cam_acao")
    if foto is not None:
        dados = foto.getvalue()
        h = hashlib.md5(dados).hexdigest()
        nova = h != st.session_state.get("cam_last")
        if nova:
            st.session_state.foto_bytes = dados
        if nova or st.button("▶ Rodar de novo", key="cam_run", use_container_width=True):
            st.session_state.cam_last = h
            with st.spinner("As IAs estão trabalhando na foto..."):
                res = executar_estudio(dados, comando, acao)
            st.session_state.estudio_res = res
            if acao == "Descrever" and res.get("desc"):
                sid = st.session_state.session_id
                st.session_state.messages.append({"role": "user", "content": "📷 " + comando})
                st.session_state.messages.append({"role": "assistant", "content": res["desc"]})
                add_message(sid, "user", "📷 " + comando)
                add_message(sid, "assistant", res["desc"])
    res = st.session_state.get("estudio_res")
    if res:
        if res.get("desc") and res.get("acao") == "Descrever":
            st.write(res["desc"])
        st.caption("✅ Resultado e log no 🎨 Estúdio Multi-IA, na página principal.")


def render_visao_gerar_sidebar():
    st.subheader("👁️ Analisar imagem")
    arq = st.file_uploader("Enviar imagem", type=["png", "jpg", "jpeg", "webp"], key="side_up")
    if arq is not None:
        dados = arq.getvalue()
        h = hashlib.md5(dados).hexdigest()
        if h != st.session_state.get("side_up_last"):
            st.session_state.side_up_last = h
            st.session_state.foto_bytes = dados
        st.image(dados, use_container_width=True)
        pergunta = st.text_input("Pergunta sobre a imagem", value="Descreva esta imagem.", key="side_q")
        if st.button("🔍 Analisar imagem", key="side_analisar", use_container_width=True):
            with st.spinner("Analisando..."):
                resp = analisar_imagem(base64.b64encode(dados).decode("utf-8"), _mime_img(dados), pergunta)
            st.session_state.side_analise = resp
            sid = st.session_state.session_id
            st.session_state.messages.append({"role": "user", "content": "🖼️ " + pergunta})
            st.session_state.messages.append({"role": "assistant", "content": resp})
            add_message(sid, "user", "🖼️ " + pergunta)
            add_message(sid, "assistant", resp)
    if st.session_state.get("side_analise"):
        st.write(st.session_state.side_analise)

    st.subheader("🎨 Gerar imagem")
    estilo_g = st.selectbox("Estilo", list(ESTILOS_FOTO.keys()), key="side_estilo")
    prompt_img = st.text_input("Prompt da imagem", key="side_prompt")
    if st.button("✨ Gerar", key="side_gerar", use_container_width=True) and prompt_img.strip():
        glog = []
        with st.spinner("Gerando imagem..."):
            img = make_image(prompt_img.strip() + (", " + ESTILOS_FOTO[estilo_g] if ESTILOS_FOTO.get(estilo_g) else ""), glog)
        st.session_state.side_img = (img, glog)
    resg = st.session_state.get("side_img")
    if resg:
        img, glog = resg
        if img:
            st.image(img)
            st.download_button("⬇️ Baixar imagem", img, file_name="zeus_imagem.png", mime="image/png", key="dl_side_img")
        else:
            st.error("Não consegui gerar a imagem. Veja o log.")
        with st.expander("Log da geração", expanded=not img):
            st.write("\n\n".join(glog))


FALLBACK_VOZES_EXTRA = {
    "Thalita multilíngue (pt-BR ♀)": "pt-BR-ThalitaMultilingualNeural", "Francisca (pt-BR ♀)": "pt-BR-FranciscaNeural",
    "Antonio (pt-BR ♂)": "pt-BR-AntonioNeural", "Raquel (pt-PT ♀)": "pt-PT-RaquelNeural", "Duarte (pt-PT ♂)": "pt-PT-DuarteNeural",
    "Ava multilíngue (en-US ♀)": "en-US-AvaMultilingualNeural", "Andrew multilíngue (en-US ♂)": "en-US-AndrewMultilingualNeural",
    "Emma multilíngue (en-US ♀)": "en-US-EmmaMultilingualNeural", "Brian multilíngue (en-US ♂)": "en-US-BrianMultilingualNeural",
    "Vivienne multilíngue (fr-FR ♀)": "fr-FR-VivienneMultilingualNeural", "Remy multilíngue (fr-FR ♂)": "fr-FR-RemyMultilingualNeural",
    "Seraphina multilíngue (de-DE ♀)": "de-DE-SeraphinaMultilingualNeural", "Florian multilíngue (de-DE ♂)": "de-DE-FlorianMultilingualNeural",
}


@st.cache_data(ttl=86400, show_spinner=False)
def listar_todas_vozes_edge():
    try:
        import edge_tts
        todas = asyncio.run(edge_tts.list_voices())
        ordenadas = sorted(todas, key=lambda x: (not x["ShortName"].startswith("pt-"), x["Locale"], x["ShortName"]))
        vozes = {}
        for v in ordenadas:
            nome = v["ShortName"].split("-", 2)[-1].replace("Neural", "")
            vozes[f"{nome} ({v['Locale']} {'♀' if v['Gender'] == 'Female' else '♂'})"] = v["ShortName"]
        return vozes or FALLBACK_VOZES_EXTRA
    except Exception:
        return FALLBACK_VOZES_EXTRA


# ============================================================
# AUTO-EVOLUÇÃO SEGURA + CRIADOR DE PASTAS (ZIP)
# ============================================================
TRANSITORIOS = (429, 500, 502, 503, 504, 529)
SKILLS_IMPORTS_OK = {
    "math", "re", "json", "datetime", "random", "statistics", "collections", "itertools", "functools",
    "textwrap", "string", "unicodedata", "decimal", "fractions", "base64", "hashlib", "typing", "urllib",
    "requests", "time", "html", "uuid", "calendar", "operator", "heapq", "bisect", "copy", "dataclasses", "enum",
}
SKILLS_NOMES_PROIBIDOS = {
    "eval", "exec", "compile", "open", "__import__", "input", "breakpoint", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "exit", "quit", "memoryview",
}
SYS_HABILIDADE = (
    "Você é um engenheiro Python sênior. Escreva funções Python puras e seguras que implementem o pedido. "
    "Responda APENAS com código Python, sem markdown e sem explicações. Cada função deve ter uma docstring curta em português. "
    "Nada de código solto fora de funções: apenas imports permitidos, funções e constantes. "
    "Imports permitidos: " + ", ".join(sorted(SKILLS_IMPORTS_OK)) + ". "
    "Proibido: os, sys, subprocess, socket, shutil, pathlib, open(), eval(), exec(), __import__ e atributos que começam com dois underscores."
)


def _extrair_codigo(texto):
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", texto, re.S)
    return (m.group(1) if m else texto).strip()


def validar_codigo_habilidade(codigo):
    try:
        arvore = ast.parse(codigo)
    except SyntaxError as e:
        return False, f"erro de sintaxe na linha {e.lineno}: {e.msg}"
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)):
            continue
        if isinstance(no, ast.Expr) and isinstance(getattr(no, "value", None), ast.Constant):
            continue
        if (isinstance(no, ast.Assign) and all(isinstance(t, ast.Name) for t in no.targets) and isinstance(no.value, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set))):
            continue
        return False, "só são permitidos imports, funções e constantes no nível principal"
    if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in arvore.body):
        return False, "nenhuma função encontrada no código"
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for a in no.names:
                if a.name.split(".")[0] not in SKILLS_IMPORTS_OK:
                    return False, "import não permitido: " + a.name
        elif isinstance(no, ast.ImportFrom):
            if no.level or (no.module or "").split(".")[0] not in SKILLS_IMPORTS_OK:
                return False, "import não permitido: " + str(no.module)
        elif isinstance(no, ast.Name) and no.id in SKILLS_NOMES_PROIBIDOS:
            return False, "uso proibido de: " + no.id
        elif isinstance(no, ast.Attribute) and no.attr.startswith("__"):
            return False, "acesso proibido a: " + no.attr
    return True, "ok"


def _claude_raw(sistema, pedido, max_tokens):
    key = _secret("ANTHROPIC_API_KEY")
    if not key:
        return 401, "ANTHROPIC_API_KEY ausente"
    candidatos = [m for m in [_secret("ANTHROPIC_MODEL")] if m] + MODELS["claude"]
    ultimo = (0, "")
    for modelo in candidatos:
        try:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": modelo, "max_tokens": max_tokens, "system": sistema, "messages": [{"role": "user", "content": pedido}]},
                timeout=120,
            )
        except Exception as e:
            return 503, "erro de conexão: " + str(e)[:100]
        if r.status_code == 200:
            return 200, "".join(b.get("text", "") for b in r.json()["content"])
        ultimo = (r.status_code, r.text[:200])
        if r.status_code not in (400, 404):
            break
    return ultimo


def _gemini_plano_b(sistema, pedido):
    key = _secret("GEMINI_API_KEY")
    if not key:
        return None
    try:
        return _gemini_generate(key, {"contents": [{"role": "user", "parts": [{"text": sistema + "\n\n" + pedido}]}]}, modelos=MODELS["gemini"])
    except Exception:
        return None


def gerar_com_prioridade_claude(sistema, pedido, max_tokens=2500):
    fila = st.session_state.setdefault("fila_habilidades", [])
    fila.append(pedido)
    aviso = st.empty()
    try:
        for tentativa in range(1, 4):
            code, texto = _claude_raw(sistema, pedido, max_tokens)
            if code == 200 and texto.strip():
                return texto, "Claude"
            if code not in TRANSITORIOS:
                break
            aviso.warning("⏳ Claude ocupado. Entrando na fila de espera...")
            st.session_state.fila_habilidades = fila
            if tentativa < 3:
                st.caption(f"Pedidos na fila: {len(fila)} · tentativa {tentativa}/3 · nova tentativa em 60 s")
                time.sleep(60)
        aviso.info("🔁 Claude indisponível. Usando o Gemini como plano B...")
        texto = _gemini_plano_b(sistema, pedido)
        if texto and texto.strip():
            return texto, "Gemini"
        return None, None
    finally:
        if pedido in fila:
            fila.remove(pedido)
        aviso.empty()


def _recarregar_skills():
    try:
        if "zeus_skills" in sys.modules:
            importlib.reload(sys.modules["zeus_skills"])
        else:
            importlib.import_module("zeus_skills")
    except Exception:
        pass


def listar_habilidades():
    try:
        mod = importlib.import_module("zeus_skills")
        return {n: f for n, f in inspect.getmembers(mod, inspect.isfunction) if not n.startswith("_") and f.__module__ == mod.__name__}
    except Exception:
        return {}


def aprender_nova_habilidade(prompt_usuario):
    texto, prov = gerar_com_prioridade_claude(SYS_HABILIDADE, "Pedido: " + prompt_usuario)
    if not texto:
        st.error("❌ Não foi possível gerar o código agora. Tente novamente mais tarde.")
        return False
    codigo = _extrair_codigo(texto)
    ok, msg = validar_codigo_habilidade(codigo)
    if not ok:
        st.error("❌ Código gerado foi recusado na validação: " + msg)
        with st.expander("Ver o código recusado"):
            st.code(codigo, language="python")
        return False
    st.session_state.ultima_habilidade = {"pedido": prompt_usuario, "codigo": codigo, "provedor": prov}
    if salvar_no_github is None:
        st.error("❌ github_manager.py não encontrado ao lado do app.py. Use a pasta completa do projeto.")
        return False
    ok2, msg2 = salvar_no_github(codigo, "Zeus: nova habilidade - " + prompt_usuario[:60])
    if not ok2:
        st.error("❌ Não consegui salvar no GitHub: " + msg2)
        return False
    _recarregar_skills()
    st.success("✅ Habilidade validada e salva! O app vai recarregar em 3 segundos.")
    time.sleep(3)
    st.rerun()


SYS_PROJETO = (
    "Você é um engenheiro de software sênior. Gere um projeto completo em vários arquivos. "
    "Formato OBRIGATÓRIO: para cada arquivo escreva uma linha '### FILE: caminho/relativo.ext' seguida do conteúdo completo do arquivo, "
    "sem cercas de markdown e sem texto fora dos arquivos. Inclua requirements.txt e README.md. "
    "Todo código Python deve ser sintaticamente válido e pronto para rodar."
)


def _parse_arquivos(texto):
    partes = re.split(r"^### FILE:\s*(.+?)\s*$", texto, flags=re.M)
    arquivos, avisos = {}, []
    for i in range(1, len(partes) - 1, 2):
        nome = partes[i].strip().strip("`").replace("\\", "/")
        partes_nome = [p for p in nome.split("/") if p not in ("", ".")]
        if not partes_nome or nome.startswith("/") or ".." in partes_nome:
            avisos.append("Arquivo ignorado (caminho inseguro): " + nome)
            continue
        conteudo = partes[i + 1].strip("\n")
        conteudo = re.sub(r"^```[a-zA-Z]*\n", "", conteudo)
        conteudo = re.sub(r"\n```\s*$", "", conteudo)
        caminho = "/".join(partes_nome)
        if caminho.endswith(".py"):
            try:
                ast.parse(conteudo)
            except SyntaxError as e:
                avisos.append(f"{caminho}: erro de sintaxe na linha {e.lineno} ({e.msg})")
        arquivos[caminho] = conteudo.rstrip() + "\n"
    return arquivos, avisos


def montar_zip(pasta, arquivos):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for caminho, conteudo in arquivos.items():
            z.writestr(pasta + "/" + caminho, conteudo)
    return buf.getvalue()


def criar_projeto_zip(descricao):
    texto, prov = gerar_com_prioridade_claude(SYS_PROJETO, descricao, max_tokens=6000)
    if not texto:
        st.error("❌ Não foi possível gerar o código agora. Tente novamente mais tarde.")
        return None
    arquivos, avisos = _parse_arquivos(texto)
    if not arquivos:
        st.error("❌ A IA não devolveu arquivos no formato esperado. Tente reformular o pedido.")
        return None
    pasta = re.sub(r"[^a-z0-9]+", "_", descricao.lower()).strip("_")[:30] or "projeto_zeus"
    return {"pasta": pasta, "arquivos": arquivos, "avisos": avisos, "provedor": prov, "zip": montar_zip(pasta, arquivos)}


SECRETS_EXEMPLO = """GROQ_API_KEY = "cole_aqui"
GEMINI_API_KEY = "cole_aqui"
ANTHROPIC_API_KEY = "cole_aqui"
HUGGINGFACE_API_KEY = "cole_aqui"
GITHUB_API_KEY = "cole_aqui"      # token com Contents: Read and write (e Models: read)
GITHUB_USER = "seu_usuario"
GITHUB_REPO = "seu_repositorio"
DEEPINFRA_API_KEY = "cole_aqui"
OPENROUTER_API_KEY = "cole_aqui"
"""


def exportar_zeus_zip():
    base = os.path.dirname(os.path.abspath(__file__))
    arquivos = {}
    for nome in ("app.py", "github_manager.py", "zeus_skills.py", "requirements.txt"):
        try:
            with open(os.path.join(base, nome), encoding="utf-8") as f:
                arquivos[nome] = f.read()
        except Exception:
            pass
    arquivos[".streamlit/secrets.toml.example"] = SECRETS_EXEMPLO
    arquivos[".gitignore"] = ".streamlit/secrets.toml\n__pycache__/\n*.db\n"
    return montar_zip("zeus_projeto", arquivos)


def _chamar_habilidade(fn, texto):
    if not texto.strip():
        return fn()
    try:
        val = json.loads(texto)
    except Exception:
        return fn(texto)
    if isinstance(val, list):
        return fn(*val)
    if isinstance(val, dict):
        return fn(**val)
    return fn(val)


def render_evolucao_ui():
    with st.expander("🧬 Auto-Evolução e Criador de Pastas (ZIP)", expanded=False):
        aba1, aba2, aba3 = st.tabs(["🧬 Nova habilidade", "📦 Criar projeto (ZIP)", "📥 Baixar o Zeus"])
        with aba1:
            pedido = st.text_area("O que o Zeus deve aprender a fazer?", key="evo_pedido", placeholder="Ex.: uma função que converte reais para dólar dado o valor e a cotação")
            if st.button("🧬 Aprender habilidade", key="evo_run") and pedido.strip():
                aprender_nova_habilidade(pedido.strip())
            ultima = st.session_state.get("ultima_habilidade")
            if ultima:
                st.caption("Última habilidade gerada por " + str(ultima["provedor"]) + ": " + ultima["pedido"][:80])
                st.code(ultima["codigo"], language="python")
                st.download_button(
                    "⬇️ Baixar pasta da habilidade (ZIP)",
                    montar_zip("zeus_habilidade", {"zeus_skills.py": ultima["codigo"] + "\n"}),
                    file_name="zeus_habilidade.zip", mime="application/zip", key="evo_dl_skill",
                )
            skills = listar_habilidades()
            if skills:
                st.markdown("**Habilidades instaladas**")
                nome = st.selectbox("Escolha", list(skills.keys()), key="evo_skill_sel")
                st.caption((inspect.getdoc(skills[nome]) or "sem descrição") + " · " + str(inspect.signature(skills[nome])))
                args = st.text_input("Argumentos (texto simples, lista JSON ou objeto JSON)", key="evo_args")
                if st.button("▶ Executar habilidade", key="evo_exec"):
                    try:
                        st.write(_chamar_habilidade(skills[nome], args))
                    except Exception as e:
                        st.error("Erro ao executar: " + str(e)[:200])
            if st.session_state.get("fila_habilidades"):
                st.caption("Fila de espera: " + str(len(st.session_state.fila_habilidades)) + " pedido(s)")
        with aba2:
            desc = st.text_area("Descreva o projeto que o Zeus deve criar", key="proj_desc", placeholder="Ex.: app Streamlit de lista de tarefas com SQLite, com requirements e README")
            if st.button("📦 Gerar pasta do projeto", key="proj_run") and desc.strip():
                with st.spinner("Criando a pasta do projeto..."):
                    st.session_state.projeto_zip = criar_projeto_zip(desc.strip())
            proj = st.session_state.get("projeto_zip")
            if proj:
                st.success(f"Pasta '{proj['pasta']}' criada por {proj['provedor']} com {len(proj['arquivos'])} arquivo(s).")
                for a in proj["avisos"]:
                    st.warning(a)
                st.download_button("⬇️ Baixar a pasta (ZIP)", proj["zip"], file_name=proj["pasta"] + ".zip", mime="application/zip", key="proj_dl")
                ver = st.selectbox("Pré-visualizar arquivo", list(proj["arquivos"].keys()), key="proj_ver")
                st.code(proj["arquivos"][ver], language=("python" if ver.endswith(".py") else None))
        with aba3:
            st.write("Baixe o Zeus inteiro como pasta pronta para subir no GitHub.")
            st.download_button("⬇️ Baixar zeus_projeto.zip", exportar_zeus_zip(), file_name="zeus_projeto.zip", mime="application/zip", key="zeus_dl")


def testar_chaves():
    linhas = []
    msgs = [{"role": "user", "content": "Responda apenas: OK"}]
    for prov in PROVIDERS:
        key = _secret(KEYS[prov])
        if not key:
            linhas.append("⚪ " + prov + ": chave ausente ou placeholder")
            continue
        override = _secret(MODEL_SECRET[prov])
        try:
            ok, texto = _try_models([override] if override else MODELS[prov], lambda m: CALLERS[prov](key, m, msgs))
        except Exception as e:
            ok, texto = False, "erro de conexão: " + str(e)
        linhas.append(("✅ " + prov + ": funcionando") if ok else ("❌ " + prov + ": " + _resumo(texto)))
    return linhas

# ============================================================
# AVATAR CYBERPUNK (Esfera 3D / Olho / Robô) + VOZ
# ============================================================
# ------------------------------------------------------------
# Avatar principal: imagem do Zeus Mitológico (enviada pelo Danilo)
# ------------------------------------------------------------
# A imagem (554x554 JPEG, 121KB) vai embutida em base64 dentro do
# HTML do componente, para funcionar no Streamlit Cloud sem
# depender de caminho de arquivo. O arquivo original também está
# no repo como zeus_mitologico.jpg, para uso futuro.
ZF_ZEUS_IMG_B64 = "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"


AVATAR_HTML = r"""
<!-- ZEUS AVATAR v8 — raios em zigue-zague bem visíveis (2026-12-06) -->
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<style>
  body, html { margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background-color: #030308; font-family: 'Courier New', Courier, monospace; color: #00ffff; }
  #three-box, #c2 { position: absolute; top: 0; left: 0; width: 100%; height: 100%; z-index: 1; }
  /* View zeus_img: imagem do Zeus Mitológico (só CSS/JS leve, sem Three.js) */
  #zeus-img-box { position: absolute; inset: 0; z-index: 1; display: none; align-items: center; justify-content: center; background: #05070f; perspective: 900px; overflow: hidden; }
  #zeus-img-box.on { display: flex; }
  #zeus-img-float { height: 96%; aspect-ratio: 1 / 1; animation: zeusFloat 6s ease-in-out infinite; }
  #zeus-img-tilt { width: 100%; height: 100%; transform-style: preserve-3d; transition: transform 0.18s ease-out; position: relative; }
  #zeus-img { width: 100%; height: 100%; object-fit: cover; display: block; border-radius: 18px; border: 2px solid rgba(255, 215, 0, 0.85); animation: zeusGlow 3.2s ease-in-out infinite, zeusBreathe 4s ease-in-out infinite; }
  #zeus-img-flash { position: absolute; inset: 0; border-radius: 18px; background: radial-gradient(circle at 70% 20%, rgba(255,255,255,0.95), rgba(150,220,255,0.55) 45%, rgba(150,220,255,0) 75%); opacity: 0; pointer-events: none; }
  #zeus-img-box.flash #zeus-img-flash { opacity: 1; transition: opacity 0.12s; }
  #zeus-img-box.paused #zeus-img-float, #zeus-img-box.paused #zeus-img { animation-play-state: paused; }
  @keyframes zeusFloat { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-8px); } }
  @keyframes zeusGlow { 0%, 100% { box-shadow: 0 0 24px rgba(255, 215, 0, 0.45), 0 0 60px rgba(0, 200, 255, 0.20); } 50% { box-shadow: 0 0 42px rgba(255, 215, 0, 0.75), 0 0 90px rgba(0, 200, 255, 0.35); } }
  @keyframes zeusBreathe { 0%, 100% { transform: scale(1.0); } 50% { transform: scale(1.03); } }
  #voiceSel { position: absolute; top: 14px; right: 14px; z-index: 11; background: #030308; color: #00ffff; border: 1px solid #00ffff; border-radius: 4px; padding: 4px; max-width: 45%; font-family: inherit; font-size: 0.75rem; }
  .ui-overlay { position: absolute; top: 16px; left: 16px; z-index: 10; pointer-events: none; }
  h1 { font-size: 1.3rem; margin: 0; text-shadow: 0 0 10px #00ffff, 0 0 20px #ff00ff; letter-spacing: 2px; }
  p { font-size: 0.8rem; color: #ff00ff; text-shadow: 0 0 5px #ff00ff; margin: 5px 0 0 0; }
  .chat-container { position: absolute; bottom: 14px; left: 50%; transform: translateX(-50%); width: 92%; max-width: 620px; background: rgba(3,3,15,0.85); border: 1px solid #00ffff; box-shadow: 0 0 20px rgba(0,255,255,0.3), inset 0 0 15px rgba(255,0,255,0.2); border-radius: 8px; padding: 12px; z-index: 10; backdrop-filter: blur(5px); box-sizing: border-box; }
  .chat-history { height: 120px; overflow-y: auto; font-size: 0.88rem; margin-bottom: 10px; padding-right: 5px; display: flex; flex-direction: column; gap: 8px; }
  .message { padding: 8px 12px; border-radius: 4px; max-width: 85%; line-height: 1.4; white-space: pre-wrap; }
  .user-msg { background: rgba(255,0,255,0.15); border-left: 3px solid #ff00ff; color: #fff; align-self: flex-end; }
  .ai-msg { background: rgba(0,255,255,0.15); border-left: 3px solid #00ffff; color: #00ffff; align-self: flex-start; }
  .input-group { display: flex; gap: 8px; }
  input[type="text"] { flex-grow: 1; min-width: 0; background: rgba(0,0,0,0.6); border: 1px solid #00ffff; color: #00ffff; padding: 10px; border-radius: 4px; font-family: inherit; outline: none; box-shadow: inset 0 0 5px rgba(0,255,255,0.5); }
  button { background: linear-gradient(135deg, #00ffff, #ff00ff); border: none; color: #030308; font-weight: bold; padding: 10px 16px; border-radius: 4px; cursor: pointer; text-transform: uppercase; box-shadow: 0 0 10px rgba(0,255,255,0.5); }
  .mic-btn { background: #ff00ff; color: #fff; }
  .mic-btn.on { background: #ff0000; animation: pulse 1s infinite; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(255,0,0,0.7); } 70% { box-shadow: 0 0 0 10px rgba(255,0,0,0); } 100% { box-shadow: 0 0 0 0 rgba(255,0,0,0); } }
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
</head>
<body>
<div id="three-box"></div>
<canvas id="c2"></canvas>
<div id="zeus-img-box"><div id="zeus-img-float"><div id="zeus-img-tilt"><img id="zeus-img" src="data:image/jpeg;base64,__ZEUS_IMG_B64__" alt="Zeus Mitológico"><div id="zeus-img-flash"></div></div></div></div>
<select id="voiceSel" style="display:none"></select>
<div class="ui-overlay">
  <h1 id="title">[ CYBER-SPHERE v3.0 ]</h1>
  <p id="status">STATUS: ONLINE</p>
</div>
<div class="chat-container">
  <div class="chat-history" id="chatHistory"></div>
  <div class="input-group">
    <button id="micBtn" class="mic-btn" title="Voz: fale e aguarde o silêncio">🎙️</button>
    <input type="text" id="userInput" placeholder="Digite, ou clique 🎙️ e fale..." />
    <button id="sendBtn">Enviar</button>
  </div>
</div>
<script>
function sendMsg(type, data) { window.parent.postMessage(Object.assign({isStreamlitMessage: true, type: type}, data || {}), "*"); }
sendMsg("streamlit:componentReady", {apiVersion: 1});
sendMsg("streamlit:setFrameHeight", {height: 700});

const IS_MOBILE = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
let avatar = "zeus_face", SILENCE = 2, STT = "whisper", TTS = "edge", TTS_RATE = 1;
let initialized = false, lastReplyId = 0, pendingEl = null, pendingUserEl = null;
let state = "idle", pulse = 0;
let speakUntil = 0, speakEndTimer = null;
let micOn = false, pausedForBot = false, buffer = "", silenceTimer = null, silenceDeadline = 0, thinkTimer = null, lastAfter = 0;
let rec = null, mediaRec = null;
const TITLES = { sphere: "[ CYBER-SPHERE v3.0 ]", eye: "[ CYBER-EYE v3.0 ]", robot: "[ CYBER-BOT v3.0 ]", zeus: "[ ZEUS 3D ]", zeus_img: "[ ZEUS MITOLÓGICO ]", zeus_animado: "[ ZEUS ANIMADO ]", zeus_face: "[ ZEUS — ROSTO CYBERPUNK ]" };
const STATE_TXT = { idle: "ONLINE", listening: "OUVINDO", thinking: "PROCESSANDO", speaking: "FALANDO" };
const statusEl = document.getElementById("status"), input = document.getElementById("userInput"), micBtn = document.getElementById("micBtn"), voiceSel = document.getElementById("voiceSel");

function setState(s) { state = s; renderStatus(); }
// Garante a boca falando: quando uma resposta nova chega, a boca
// mexe por um tempo proporcional ao tamanho da resposta, mesmo que
// o áudio falhe ou não exista (sem voz). O timer só deixa voltar
// para idle quando esse tempo acaba.
function ensureSpeakingFor(ms) {
  const until = performance.now() + ms;
  if (until > speakUntil) speakUntil = until;
  clearTimeout(speakEndTimer);
  speakEndTimer = setTimeout(function () { if (state === "speaking") afterSpeak(true); }, Math.max(0, speakUntil - performance.now()) + 50);
}
function renderStatus() {
  let txt = "STATUS: " + STATE_TXT[state];
  if (micOn && state === "listening" && silenceDeadline > 0) {
    const left = Math.max(0, Math.ceil((silenceDeadline - Date.now()) / 1000));
    txt += " // ENVIA EM " + left + "s";
  } else if (micOn && state === "idle") { txt += " // MIC ATIVO"; }
  statusEl.textContent = txt;
}
setInterval(renderStatus, 300);
function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

window.addEventListener("message", function (e) {
  if (!e.data || e.data.type !== "streamlit:render") return;
  const a = e.data.args || {};
  // O avatar sempre vem do Python (escolha do usuário na sidebar
  // ou o rosto padrão). Aplica SEMPRE que vier, mesmo que seja
  // igual ao atual: no primeiro render o avatar inicial era
  // "sphere" e o applyAvatar() do ramo antigo não rodava quando
  // a.avatar já era igual — era isso que deixava o robô na tela.
  if (a.avatar) { avatar = a.avatar; applyAvatar(); try { onResize(); __zeusLastRender = 0; } catch (e) {} }
  else if (!initialized) { avatar = "zeus_face"; applyAvatar(); }
  SILENCE = a.silence_s || 2; STT = a.stt_engine || "whisper"; TTS = a.tts_engine || "edge"; TTS_RATE = a.tts_rate || 1;
  voiceSel.style.display = (TTS === "browser") ? "block" : "none";
  if (!initialized) {
    initialized = true;
    (a.history || []).forEach(function (m) { addMessage(m.content, m.role === "user" ? "user" : "ai"); });
    lastReplyId = a.reply_id || 0;
    return;
  }
  if (a.reply_id !== lastReplyId) {
    lastReplyId = a.reply_id;
    clearTimeout(thinkTimer);
    if (pendingEl) { pendingEl.remove(); pendingEl = null; }
    if (pendingUserEl) { if (a.transcript) pendingUserEl.textContent = a.transcript; else pendingUserEl.remove(); pendingUserEl = null; }
    if (a.reply) {
      addMessage(a.reply, "ai");
      if (/^(❌|⚠️)/.test(a.reply)) afterSpeak();
      else {
        // Boca garantida: mexe por um tempo proporcional ao tamanho
        // da resposta (4s a 30s), mesmo que o áudio falhe ou não exista.
        ensureSpeakingFor(Math.min(30000, Math.max(4000, (a.reply || "").length * 120)));
        speakReply(a.reply, a.audio_b64, a.audio_mime);
      }
    }
  }
});

function addMessage(text, sender) {
  const h = document.getElementById("chatHistory");
  const d = document.createElement("div");
  d.classList.add("message"); d.classList.add(sender === "user" ? "user-msg" : "ai-msg");
  d.textContent = text; h.appendChild(d); h.scrollTop = h.scrollHeight;
  return d;
}
function haltListening() {
  try { rec && rec.stop(); } catch (e) {}
  if (mediaRec && mediaRec.state === "recording") { mediaRec.onstop = null; try { mediaRec.stop(); } catch (e) {} }
}
function markThinking() {
  setState("thinking"); pausedForBot = true; clearTimeout(thinkTimer);
  thinkTimer = setTimeout(function () { if (state === "thinking") afterSpeak(); }, 60000);
}
function sendText(text) {
  text = (text || "").trim();
  if (!text) return;
  clearTimeout(silenceTimer); silenceDeadline = 0; buffer = ""; input.value = "";
  addMessage(text, "user");
  pendingEl = addMessage("⏳ processando...", "ai");
  haltListening(); markThinking();
  sendMsg("streamlit:setComponentValue", { value: { id: Date.now(), text: text }, dataType: "json" });
}
function submitAudio(b64, mime) {
  pendingUserEl = addMessage("🎙️ transcrevendo...", "user");
  pendingEl = addMessage("⏳ processando...", "ai");
  markThinking();
  sendMsg("streamlit:setComponentValue", { value: { id: Date.now(), audio: b64, mime: mime }, dataType: "json" });
}
document.getElementById("sendBtn").addEventListener("click", function () { unlockAudio(); sendText(input.value); });
input.addEventListener("keydown", function (e) { if (e.key === "Enter") { unlockAudio(); sendText(input.value); } });

const player = new Audio(); player.setAttribute("playsinline", "");
let unlocked = false;
const SILENT = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=";
function unlockAudio() {
  if (unlocked) return; unlocked = true;
  try { player.src = SILENT; const p = player.play(); if (p && p.catch) p.catch(function () {}); } catch (e) {}
  try { if ("speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; window.speechSynthesis.speak(u); } } catch (e) {}
}
document.addEventListener("pointerdown", unlockAudio);
document.addEventListener("touchstart", unlockAudio);

function loadVoices() {
  if (!("speechSynthesis" in window)) return;
  let vs = window.speechSynthesis.getVoices();
  const pt = vs.filter(function (v) { return /^pt/i.test(v.lang); });
  vs = pt.concat(vs.filter(function (v) { return !/^pt/i.test(v.lang); }));
  const saved = lsGet("zeusVoice");
  voiceSel.innerHTML = "";
  vs.forEach(function (v) { const o = document.createElement("option"); o.value = v.name; o.textContent = v.name + " (" + v.lang + ")"; if (v.name === saved) o.selected = true; voiceSel.appendChild(o); });
}
if ("speechSynthesis" in window) { loadVoices(); window.speechSynthesis.onvoiceschanged = loadVoices; }
voiceSel.addEventListener("change", function () { lsSet("zeusVoice", voiceSel.value); });

function speakReply(text, b64, mime) {
  if (TTS === "edge" && b64) {
    setState("speaking");
    player.onended = afterSpeak;
    player.onerror = function () { speakBrowser(text); };
    player.src = "data:" + (mime || "audio/mpeg") + ";base64," + b64;
    const p = player.play();
    if (p && p.catch) p.catch(function () { speakBrowser(text); });
  } else { speakBrowser(text); }
}
function speakBrowser(text) {
  if (!("speechSynthesis" in window)) { afterSpeak(); return; }
  setState("speaking"); window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/[*#`_>]/g, ""));
  u.lang = "pt-BR"; u.rate = TTS_RATE; u.pitch = 0.95;
  const vs = window.speechSynthesis.getVoices();
  const chosen = vs.find(function (v) { return v.name === voiceSel.value; }) || vs.find(function (v) { return /pt[-_]BR/i.test(v.lang); });
  if (chosen) u.voice = chosen;
  let started = false;
  u.onstart = function () { started = true; }; u.onend = afterSpeak; u.onerror = afterSpeak;
  window.speechSynthesis.speak(u);
  setTimeout(function () { if (!started && state === "speaking") { window.speechSynthesis.cancel(); afterSpeak(); } }, 4000);
}
function afterSpeak(force) {
  const n = Date.now(); if (!force && n - lastAfter < 600) return; lastAfter = n;
  // A boca ainda tem tempo garantido de fala (resposta nova chegou):
  // não volta para idle agora; o timer de ensureSpeakingFor chama
  // afterSpeak(true) quando o tempo acabar.
  if (state === "speaking" && performance.now() < speakUntil) { ensureSpeakingFor(0); return; }
  setState("idle"); pausedForBot = false;
  if (!micOn) return;
  if (STT === "whisper") setTimeout(function () { if (micOn && stream) beginRecording(); }, 300);
  else setTimeout(function () { try { rec.start(); } catch (e) {} }, 400);
}

let stream = null, ac = null, analyser = null, chunks = [], vadTimer = null, td = null;
let speechStarted = false, speechStartTs = 0, lastVoiceTs = 0, recStart = 0, thr = 0.03, calib = [];
function pickMime() {
  const c = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  if (!window.MediaRecorder) return "";
  for (let i = 0; i < c.length; i++) { if (MediaRecorder.isTypeSupported(c[i])) return c[i]; }
  return "";
}
async function micStartWhisper() {
  if (!stream) {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    ac = new (window.AudioContext || window.webkitAudioContext)();
    const src = ac.createMediaStreamSource(stream);
    analyser = ac.createAnalyser(); analyser.fftSize = 1024; src.connect(analyser);
    td = new Uint8Array(analyser.fftSize);
  }
  if (ac.state === "suspended") await ac.resume();
  beginRecording();
  if (!vadTimer) vadTimer = setInterval(vadTick, 60);
}
function beginRecording() {
  if (!stream || (mediaRec && mediaRec.state === "recording")) return;
  chunks = []; speechStarted = false; calib = []; recStart = Date.now();
  const mime = pickMime();
  mediaRec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  mediaRec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
  mediaRec.start(250);
}
function resetRecorder() {
  if (mediaRec && mediaRec.state === "recording") { mediaRec.onstop = null; try { mediaRec.stop(); } catch (e) {} }
  beginRecording();
}
function vadTick() {
  if (!micOn || pausedForBot || !analyser || !mediaRec || mediaRec.state !== "recording") return;
  analyser.getByteTimeDomainData(td);
  let sum = 0; for (let i = 0; i < td.length; i++) { const v = (td[i] - 128) / 128; sum += v * v; }
  const rms = Math.sqrt(sum / td.length), now = Date.now();
  if (calib.length < 8) { calib.push(rms); if (calib.length === 8) { const f = calib.reduce(function (a, b) { return a + b; }, 0) / 8; thr = Math.min(0.08, Math.max(0.025, f * 2.5)); } return; }
  if (rms > thr) {
    lastVoiceTs = now; if (!speechStarted) { speechStarted = true; speechStartTs = now; }
    pulse = Math.min(1, rms * 10); if (state === "idle") setState("listening");
  }
  if (speechStarted) {
    silenceDeadline = lastVoiceTs + SILENCE * 1000;
    if ((now - lastVoiceTs) / 1000 >= SILENCE) finishRecording();
  } else if (now - recStart > 25000) { resetRecorder(); }
}
function finishRecording() {
  const dur = lastVoiceTs - speechStartTs, mime = mediaRec.mimeType || "audio/webm";
  pausedForBot = true; speechStarted = false; silenceDeadline = 0;
  mediaRec.onstop = function () {
    if (dur < 350) { pausedForBot = false; setState("idle"); beginRecording(); return; }
    const blob = new Blob(chunks, { type: mime });
    const fr = new FileReader();
    fr.onload = function () { submitAudio(String(fr.result).split(",")[1], mime); };
    fr.readAsDataURL(blob);
  };
  try { mediaRec.stop(); } catch (e) {}
}
function stopWhisper() {
  if (mediaRec && mediaRec.state === "recording") { mediaRec.onstop = null; try { mediaRec.stop(); } catch (e) {} }
  if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
  if (ac) { try { ac.close(); } catch (e) {} ac = null; }
  analyser = null; clearInterval(vadTimer); vadTimer = null;
}

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
function armSilence() {
  clearTimeout(silenceTimer);
  silenceDeadline = Date.now() + SILENCE * 1000;
  silenceTimer = setTimeout(function () { sendText(input.value); }, SILENCE * 1000);
}
if (SR) {
  rec = new SR(); rec.lang = "pt-BR"; rec.continuous = !IS_MOBILE; rec.interimResults = true;
  rec.onresult = function (e) {
    if (pausedForBot) return;
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i], t = r[0].transcript;
      if (r.isFinal) buffer = (buffer + " " + t).trim(); else interim += t;
    }
    input.value = (buffer + " " + interim).trim();
    pulse = 1;
    if (state !== "thinking" && state !== "speaking") setState("listening");
    armSilence();
  };
  rec.onend = function () { if (micOn && !pausedForBot && STT === "browser") setTimeout(function () { try { rec.start(); } catch (e) {} }, 200); };
  rec.onerror = function (e) {
    if (e.error === "not-allowed" || e.error === "service-not-allowed") { micOn = false; micBtn.classList.remove("on"); statusEl.textContent = "STATUS: MICROFONE BLOQUEADO"; }
  };
}

micBtn.addEventListener("click", async function () {
  unlockAudio();
  micOn = !micOn; micBtn.classList.toggle("on", micOn);
  if (micOn) {
    pausedForBot = false; buffer = "";
    if (STT === "browser" && !SR) STT = "whisper";
    try {
      if (STT === "whisper") await micStartWhisper(); else rec.start();
    } catch (e) {
      micOn = false; micBtn.classList.remove("on"); statusEl.textContent = "STATUS: MICROFONE BLOQUEADO"; return;
    }
  } else {
    clearTimeout(silenceTimer); silenceDeadline = 0;
    try { rec && rec.stop(); } catch (e) {}
    stopWhisper();
    if (state === "listening") setState("idle");
  }
  renderStatus();
});

const rnd = function (a, b) { return a + Math.random() * (b - a); };
const CY = "#00e5ff", MG = "#ff00ff";
let look = { x: 0, y: 0 }, lookT = { x: 0, y: 0 }, open = 1, blinkStart = null, pupil = 1, ring = 0;
let nextBlink = performance.now() + rnd(3000, 7000), nextLook = performance.now() + rnd(1000, 3000);

function updateCommon(now, dt, t) {
  if (state === "thinking") lookT = { x: 0, y: -0.1 };
  else if (state === "speaking") lookT = { x: Math.sin(t * 3) * 0.25, y: Math.sin(t * 5) * 0.08 };
  else if (now >= nextLook) { lookT = { x: rnd(-1, 1), y: rnd(-0.6, 0.6) }; nextLook = now + rnd(1200, 3200); }
  const k = Math.min(1, dt * 4); look.x += (lookT.x - look.x) * k; look.y += (lookT.y - look.y) * k;
  if (blinkStart === null && now >= nextBlink) { blinkStart = now; nextBlink = now + rnd(3000, 7000); }
  if (blinkStart !== null) { const p = (now - blinkStart) / 220; if (p >= 1) { open = 1; blinkStart = null; } else open = Math.abs(2 * p - 1); }
  pulse = Math.max(0, pulse - dt * 1.5);
  const tg = state === "listening" ? 1.15 + pulse * 0.9 : state === "speaking" ? 1 + 0.25 * (Math.sin(t * 14) * 0.5 + 0.5) : state === "thinking" ? 0.8 : 1 + pulse * 0.5;
  pupil += (tg - pupil) * Math.min(1, dt * 8);
  ring = (ring + dt * (state === "thinking" ? 420 : 40)) % 360;
}

const cv = document.getElementById("c2"), ctx = cv.getContext("2d");
let W = 0, H = 0;
function resize2d() { const d = window.devicePixelRatio || 1; W = cv.clientWidth; H = cv.clientHeight; cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0); }
const parts = []; for (let i = 0; i < 70; i++) parts.push({ x: Math.random(), y: Math.random(), s: Math.random() * 1.8 + 0.4, v: Math.random() * 0.02 + 0.005 });
function glow(c, b) { ctx.shadowColor = c; ctx.shadowBlur = b; }
function noGlow() { ctx.shadowBlur = 0; }
function rr(x, y, w, h, r) { ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); }
function arcs(cx, cy, r, start, n, span) { for (let i = 0; i < n; i++) { const a = start + i * 2 * Math.PI / n; ctx.beginPath(); ctx.arc(cx, cy, r, a, a + span); ctx.stroke(); } }

function drawBg(t, dt) {
  ctx.fillStyle = "#030308"; ctx.fillRect(0, 0, W, H);
  const hy = H * 0.6;
  ctx.strokeStyle = "rgba(255,0,255,0.18)"; ctx.lineWidth = 1;
  for (let i = -12; i <= 12; i++) { ctx.beginPath(); ctx.moveTo(W / 2 + i * 16, hy); ctx.lineTo(W / 2 + i * W / 9, H); ctx.stroke(); }
  for (let j = 0; j < 8; j++) { const p = (j + (t * 0.4) % 1) / 8; const y = hy + (H - hy) * p * p; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  parts.forEach(function (p) {
    p.y -= p.v * dt; if (p.y < 0) { p.y = 1; p.x = Math.random(); }
    ctx.fillStyle = "rgba(0,229,255,0.6)"; ctx.fillRect(p.x * W, p.y * H, p.s, p.s);
  });
}
function lg(x0, y0, x1, y1, stops) { const g = ctx.createLinearGradient(x0, y0, x1, y1); stops.forEach(function (s) { g.addColorStop(s[0], s[1]); }); return g; }
function rg(x, y, r0, r1, stops) { const g = ctx.createRadialGradient(x, y, r0, x, y, r1); stops.forEach(function (s) { g.addColorStop(s[0], s[1]); }); return g; }
function bolt(x, y, r) {
  ctx.fillStyle = rg(x - r * 0.3, y - r * 0.3, 0, r * 1.2, [[0, "#f6faff"], [0.6, "#8d9bb4"], [1, "#2b3347"]]);
  ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
  ctx.strokeStyle = "rgba(0,0,0,0.65)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x - r * 0.6, y - r * 0.2); ctx.lineTo(x + r * 0.6, y + r * 0.2); ctx.stroke();
}

const PAL = ["#00e5ff", "#ff2bd6", "#3dffb0", "#ffb02e", "#8b5cff"];
const HUES = [190, 315, 150, 38, 265];
let palIdx = 0, startle = 0, ripples = [];
const ptr = { x: 0, y: 0, active: false, last: 0 };
function ptrXY(e) { const r = ((avatar === "sphere" || avatar === "zeus" || avatar === "zeus_animado") ? document.getElementById("three-box") : cv).getBoundingClientRect(); ptr.x = e.clientX - r.left; ptr.y = e.clientY - r.top; ptr.active = true; ptr.last = performance.now(); }
document.addEventListener("pointermove", ptrXY);
document.addEventListener("pointerdown", function (e) {
  ptrXY(e);
  const tg = e.target && e.target.tagName;
  if (tg === "INPUT" || tg === "BUTTON" || tg === "SELECT") return;
  palIdx = (palIdx + 1) % PAL.length; startle = 1; ripples.push({ x: ptr.x, y: ptr.y, t0: performance.now() });
});
document.documentElement.addEventListener("pointerleave", function () { ptr.active = false; });
function accent() { return state === "listening" ? "#ff2bd6" : state === "thinking" ? "#ffb02e" : state === "speaking" ? "#3dffb0" : PAL[palIdx]; }
function trackPointer(cx, cy, range) {
  if (ptr.active && performance.now() - ptr.last > 4000) ptr.active = false;
  if (!ptr.active || state === "thinking") return 99999;
  const dx = (ptr.x - cx) / range, dy = (ptr.y - cy) / range;
  look.x += (Math.max(-1, Math.min(1, dx)) - look.x) * 0.22;
  look.y += (Math.max(-1, Math.min(1, dy)) - look.y) * 0.22;
  return Math.hypot(ptr.x - cx, ptr.y - cy);
}
function drawPointerFx(t, ac) {
  const now = performance.now();
  ripples = ripples.filter(function (r) { return now - r.t0 < 800; });
  ripples.forEach(function (r) {
    const a = (now - r.t0) / 800;
    ctx.strokeStyle = ac; ctx.globalAlpha = 1 - a; ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(r.x, r.y, 10 + a * 90, 0, 7); ctx.stroke(); ctx.globalAlpha = 1;
  });
  if (ptr.active) {
    const px = ptr.x, py = ptr.y, s = 14 + 3 * Math.sin(t * 8);
    ctx.strokeStyle = ac; ctx.lineWidth = 1.5; glow(ac, 8);
    ctx.beginPath(); ctx.arc(px, py, s, 0, 7);
    ctx.moveTo(px - s - 6, py); ctx.lineTo(px - s + 4, py); ctx.moveTo(px + s - 4, py); ctx.lineTo(px + s + 6, py);
    ctx.moveTo(px, py - s - 6); ctx.lineTo(px, py - s + 4); ctx.moveTo(px, py + s - 4); ctx.lineTo(px, py + s + 6); ctx.stroke(); noGlow();
  }
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = "rgba(255,255,255,0.45)"; ctx.textAlign = "right";
  ctx.fillText("mova o mouse • clique: muda a cor", W - 10, 56); ctx.textAlign = "left";
}

function drawEye(t) {
  const cx = W / 2, cy = H * 0.36, R = Math.min(W * 0.26, H * 0.17), rad = Math.PI / 180, ac = accent(), hue = HUES[palIdx];
  const ls = state === "listening", th = state === "thinking";
  const dist = trackPointer(cx, cy, R * 3.2);
  const near = ptr.active ? Math.max(0, 1 - dist / (R * 4)) : 0, hov = dist < R * 1.8 ? 1 : 0;
  startle = Math.max(0, startle - 0.025);
  ctx.fillStyle = rg(cx, cy, R * 0.9, R * 2.5, [[0, "hsla(" + hue + ",100%,55%,0.30)"], [0.5, "hsla(" + (hue + 90) + ",100%,60%,0.12)"], [1, "rgba(0,0,0,0)"]]);
  ctx.beginPath(); ctx.arc(cx, cy, R * 2.5, 0, 7); ctx.fill();
  ctx.save(); ctx.shadowColor = "rgba(0,0,0,0.85)"; ctx.shadowBlur = 26; ctx.shadowOffsetY = 10;
  ctx.fillStyle = lg(cx - R * 1.7, cy - R * 1.7, cx + R * 1.7, cy + R * 1.7, [[0, "#f2f7ff"], [0.22, "#93a4bf"], [0.5, "#2b354b"], [0.78, "#0e1321"], [1, "#6a7894"]]);
  ctx.beginPath(); ctx.arc(cx, cy, R * 1.72, 0, 7); ctx.fill(); ctx.restore();
  ctx.strokeStyle = "rgba(255,255,255,0.5)"; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(cx, cy, R * 1.69, Math.PI * 0.95, Math.PI * 1.7); ctx.stroke();
  ctx.strokeStyle = "rgba(255,255,255,0.05)"; ctx.lineWidth = 1;
  for (let i = 0; i < 26; i++) { ctx.beginPath(); ctx.arc(cx, cy, R * (1.52 + i * 0.007), 0, 7); ctx.stroke(); }
  for (let i = 0; i < 8; i++) { const a = (i * 45 + 22.5) * rad; bolt(cx + Math.cos(a) * R * 1.6, cy + Math.sin(a) * R * 1.6, R * 0.05); }
  ctx.fillStyle = lg(cx, cy - R * 1.5, cx, cy + R * 1.5, [[0, "#03050a"], [1, "#182034"]]);
  ctx.beginPath(); ctx.arc(cx, cy, R * 1.5, 0, 7); ctx.fill();
  const span = (th ? 130 : ls ? 220 : 90) + hov * 90 + startle * 120;
  for (let i = 0; i < 48; i++) {
    const a0 = i * 7.5, lit = (((a0 - ring) % 360) + 360) % 360 < span;
    ctx.strokeStyle = lit ? "hsl(" + ((hue + i * 3) % 360) + ",100%,60%)" : "rgba(255,255,255,0.07)"; ctx.lineWidth = R * (0.07 + hov * 0.02);
    if (lit) glow(ac, 9);
    ctx.beginPath(); ctx.arc(cx, cy, R * 1.38, a0 * rad, (a0 + 5) * rad); ctx.stroke(); noGlow();
  }
  const LR = R * 1.2;
  ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, LR, 0, 7); ctx.clip();
  ctx.fillStyle = rg(cx, cy, 0, LR, [[0, "#0a1a2e"], [1, "#010308"]]); ctx.fillRect(cx - LR, cy - LR, LR * 2, LR * 2);
  const ix = cx + look.x * R * 0.34, iy = cy + look.y * R * 0.24, ir = R * 0.88 * (1 + hov * 0.03), pr = ir * 0.34 * pupil * (1 - 0.3 * near) * (1 + 0.45 * startle);
  ctx.fillStyle = rg(ix, iy, 0, ir, [[0, "#02121f"], [0.3, "hsl(" + hue + ",100%,45%)"], [0.62, "hsl(" + (hue + 50) + ",100%,55%)"], [0.88, "hsl(" + (hue + 110) + ",100%,45%)"], [1, "#07101f"]]);
  ctx.beginPath(); ctx.arc(ix, iy, ir, 0, 7); ctx.fill();
  for (let i = 0; i < 170; i++) {
    const a = i * 2.399963, r0 = pr * 1.05, r1 = ir * (0.72 + ((i * 53) % 28) / 100);
    ctx.strokeStyle = "hsla(" + (hue + (i * 37) % 90 - 25) + ",100%," + (45 + (i * 13) % 28) + "%,0.4)"; ctx.lineWidth = 1.1;
    ctx.beginPath(); ctx.moveTo(ix + r0 * Math.cos(a), iy + r0 * Math.sin(a)); ctx.lineTo(ix + r1 * Math.cos(a), iy + r1 * Math.sin(a)); ctx.stroke();
  }
  ctx.strokeStyle = "hsla(" + (hue + 40) + ",100%,72%,0.55)"; ctx.lineWidth = 2; ctx.beginPath();
  for (let i = 0; i <= 72; i++) { const a = i * 5 * rad, rr2 = ir * (0.5 + 0.025 * Math.sin(i * 2.7 + t)); const px = ix + rr2 * Math.cos(a), py = iy + rr2 * Math.sin(a); if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); }
  ctx.closePath(); ctx.stroke();
  ctx.strokeStyle = "rgba(0,0,12,0.85)"; ctx.lineWidth = R * 0.09; ctx.beginPath(); ctx.arc(ix, iy, ir, 0, 7); ctx.stroke();
  ctx.setLineDash([R * 0.1, R * 0.12]); ctx.lineDashOffset = -ring; ctx.strokeStyle = ac; ctx.lineWidth = 2; glow(ac, 8);
  ctx.beginPath(); ctx.arc(ix, iy, ir * 0.62, 0, 7); ctx.stroke(); noGlow(); ctx.setLineDash([]);
  ctx.fillStyle = "#000"; ctx.beginPath();
  for (let k = 0; k < 6; k++) { const a = ring * 0.25 * rad + k * 60 * rad, px = ix + pr * Math.cos(a), py = iy + pr * Math.sin(a); if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); }
  ctx.closePath(); ctx.fill(); ctx.strokeStyle = "rgba(255,255,255,0.55)"; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.globalAlpha = 0.5 + 0.3 * Math.sin(t * 4); ctx.fillStyle = rg(ix, iy, 0, pr * 0.6, [[0, ac], [1, "rgba(0,0,0,0)"]]);
  ctx.beginPath(); ctx.arc(ix, iy, pr * 0.6, 0, 7); ctx.fill(); ctx.globalAlpha = 1;
  ctx.fillStyle = "rgba(255,255,255,0.8)"; ctx.beginPath(); ctx.ellipse(ix - ir * 0.38 - look.x * ir * 0.08, iy - ir * 0.42 - look.y * ir * 0.06, ir * 0.16, ir * 0.1, -0.6, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(255,255,255,0.35)"; ctx.beginPath(); ctx.arc(ix + ir * 0.4, iy + ir * 0.45, ir * 0.05, 0, 7); ctx.fill();
  ctx.fillStyle = lg(cx - LR, cy - LR, cx + LR * 0.3, cy + LR * 0.3, [[0, "rgba(255,255,255,0.28)"], [0.5, "rgba(255,255,255,0.03)"], [1, "rgba(255,255,255,0)"]]);
  ctx.beginPath(); ctx.arc(cx, cy, LR, 0, 7); ctx.fill();
  ctx.strokeStyle = "rgba(255,255,255,0.18)"; ctx.lineWidth = R * 0.05; ctx.beginPath(); ctx.arc(cx, cy, LR * 0.86, 0.2 * Math.PI, 0.8 * Math.PI); ctx.stroke();
  const cov = (1 - open) * LR, top = cy - LR + cov, bot = cy + LR - cov;
  ctx.fillStyle = lg(0, cy - LR * 1.1, 0, top + 0.01, [[0, "#232c42"], [1, "#8a9ab5"]]); ctx.fillRect(cx - LR * 1.1, cy - LR * 1.1, LR * 2.2, top - (cy - LR * 1.1));
  ctx.fillStyle = lg(0, bot, 0, cy + LR * 1.1, [[0, "#8a9ab5"], [1, "#232c42"]]); ctx.fillRect(cx - LR * 1.1, bot, LR * 2.2, cy + LR * 1.1 - bot);
  if (cov > 1) { ctx.strokeStyle = ac; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cx - LR, top); ctx.lineTo(cx + LR, top); ctx.moveTo(cx - LR, bot); ctx.lineTo(cx + LR, bot); ctx.stroke(); }
  ctx.restore();
  ctx.strokeStyle = lg(cx - LR, cy - LR, cx + LR, cy + LR, [[0, "#e6eefc"], [0.5, "#4a5876"], [1, "#12192b"]]); ctx.lineWidth = R * 0.07;
  ctx.beginPath(); ctx.arc(cx, cy, LR, 0, 7); ctx.stroke();
  glow(ac, 10 + hov * 10); ctx.strokeStyle = ac; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(cx, cy, LR - R * 0.05, 0, 7); ctx.stroke(); noGlow();
  for (let i = 0; i < 4; i++) { const a = i * 90 * rad; ctx.strokeStyle = PAL[i]; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * R * 1.78, cy + Math.sin(a) * R * 1.78); ctx.lineTo(cx + Math.cos(a) * R * 1.95, cy + Math.sin(a) * R * 1.95); ctx.stroke(); }
  ctx.lineWidth = 2; ctx.strokeStyle = PAL[1]; arcs(cx, cy, R * 1.88, ring * 0.6 * rad, 2, 35 * rad);
  ctx.strokeStyle = PAL[0]; arcs(cx, cy, R * 1.98, -ring * 0.4 * rad, 3, 28 * rad);
  ctx.strokeStyle = PAL[3]; arcs(cx, cy, R * 2.08, ring * 0.3 * rad, 4, 18 * rad);
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = ac;
  ctx.fillText("IRIS " + Math.round(pupil * 100) + "%", cx + R * 0.5, cy + R * 2.3);
  ctx.fillText(state.toUpperCase() + (ptr.active ? " • TRACK" : ""), cx - R * 1.4, cy + R * 2.3);
  drawPointerFx(t, ac);
  ctx.fillStyle = "rgba(0,0,0,0.12)"; for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 1);
}

function drawRobot(t) {
  const cx = W / 2, cy = H * 0.34, S = Math.min(W * 0.5, H * 0.46), hw = S * 0.5, hh = S * 0.42, rad = Math.PI / 180;
  const ls = state === "listening", th = state === "thinking", sp = state === "speaking", ac = accent(), hue = HUES[palIdx];
  const dist = trackPointer(cx, cy - hh * 0.35, S * 1.5);
  const hovHead = ptr.active && Math.abs(ptr.x - cx) < hw * 1.2 && Math.abs(ptr.y - cy) < hh * 1.2 ? 1 : 0;
  startle = Math.max(0, startle - 0.025);
  const bob = Math.sin(t * 1.6) * S * 0.01;
  ctx.fillStyle = rg(cx, cy, 0, S * 1.2, [[0, "hsla(" + hue + ",100%,55%," + (0.16 + (ls ? 0.1 * Math.sin(t * 6) : 0) + hovHead * 0.08) + ")"], [0.6, "hsla(" + (hue + 80) + ",100%,60%,0.07)"], [1, "rgba(0,0,0,0)"]]);
  ctx.beginPath(); ctx.arc(cx, cy, S * 1.2, 0, 7); ctx.fill();
  for (let i = 0; i < 5; i++) { const a = t * 0.6 + i * 1.2566, ox = cx + Math.cos(a) * S * 0.95, oy = cy + Math.sin(a) * S * 0.5; glow(PAL[i], 10); ctx.fillStyle = PAL[i]; ctx.beginPath(); ctx.arc(ox, oy, 3, 0, 7); ctx.fill(); noGlow(); }
  ctx.save(); ctx.translate(0, bob);
  const ty = cy + hh * 1.3;
  ctx.save(); ctx.shadowColor = "rgba(0,0,0,0.7)"; ctx.shadowBlur = 20;
  ctx.fillStyle = lg(0, ty, 0, H, [[0, "#b5c4dc"], [0.2, "#56647f"], [1, "#0b0f1a"]]);
  ctx.beginPath(); ctx.moveTo(cx - hw * 1.75, H); ctx.lineTo(cx - hw * 1.65, ty + hh * 0.35);
  ctx.quadraticCurveTo(cx - hw * 1.3, ty - hh * 0.05, cx - hw * 0.55, ty - hh * 0.05); ctx.lineTo(cx + hw * 0.55, ty - hh * 0.05);
  ctx.quadraticCurveTo(cx + hw * 1.3, ty - hh * 0.05, cx + hw * 1.65, ty + hh * 0.35); ctx.lineTo(cx + hw * 1.75, H); ctx.closePath(); ctx.fill(); ctx.restore();
  ctx.strokeStyle = "rgba(0,0,0,0.6)"; ctx.lineWidth = 3; ctx.stroke();
  ctx.strokeStyle = "rgba(255,255,255,0.35)"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(cx - hw * 1.6, ty + hh * 0.3); ctx.quadraticCurveTo(cx - hw * 1.25, ty, cx - hw * 0.55, ty); ctx.stroke();
  ctx.fillStyle = lg(0, ty, 0, ty + hh * 1.4, [[0, "#0d1220"], [1, "#05070d"]]); rr(cx - hw * 0.8, ty + hh * 0.05, hw * 1.6, hh * 1.4, 14); ctx.fill();
  ctx.strokeStyle = "hsla(" + hue + ",100%,60%,0.5)"; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.lineWidth = 2;
  for (let i = 0; i < 4; i++) { const vy = ty + hh * (0.22 + i * 0.07); ctx.strokeStyle = "hsla(" + (hue + i * 30) + ",100%,60%,0.35)"; ctx.beginPath(); ctx.moveTo(cx - hw * 0.72, vy); ctx.lineTo(cx - hw * 0.48, vy); ctx.moveTo(cx + hw * 0.48, vy); ctx.lineTo(cx + hw * 0.72, vy); ctx.stroke(); }
  const rx = cx, ry = ty + hh * 0.62, r0 = hh * 0.26, cp = 0.8 + 0.2 * Math.sin(t * (sp ? 10 : 3)) + startle * 0.3;
  ctx.fillStyle = "#070a12"; ctx.beginPath(); ctx.arc(rx, ry, r0 * 1.4, 0, 7); ctx.fill();
  ctx.strokeStyle = lg(rx - r0, ry - r0, rx + r0, ry + r0, [[0, "#e4ecf9"], [1, "#2b354b"]]); ctx.lineWidth = 4; ctx.beginPath(); ctx.arc(rx, ry, r0 * 1.4, 0, 7); ctx.stroke();
  glow(ac, 24); ctx.fillStyle = rg(rx, ry, 0, r0 * cp, [[0, "#ffffff"], [0.4, ac], [1, "hsl(" + hue + ",100%,22%)"]]); ctx.beginPath(); ctx.arc(rx, ry, r0 * cp, 0, 7); ctx.fill(); noGlow();
  ctx.strokeStyle = "rgba(255,255,255,0.8)"; ctx.lineWidth = 2; arcs(rx, ry, r0 * 1.15, ring * rad * 1.5, 3, 0.9);
  [-1, 1].forEach(function (s) {
    const jx = cx + s * hw * 1.5, jy = ty + hh * 0.5, jr = hh * 0.28;
    ctx.fillStyle = rg(jx - jr * 0.3, jy - jr * 0.3, 0, jr * 1.2, [[0, "#f1f6ff"], [0.5, "#7b8aa5"], [1, "#1c2438"]]); ctx.beginPath(); ctx.arc(jx, jy, jr, 0, 7); ctx.fill();
    ctx.strokeStyle = PAL[1]; ctx.lineWidth = 2; glow(PAL[1], 10); ctx.beginPath(); ctx.arc(jx, jy, jr * 0.7, 0, 7); ctx.stroke(); noGlow();
    ctx.fillStyle = ac; glow(ac, 12); ctx.beginPath(); ctx.arc(jx, jy, jr * 0.22, 0, 7); ctx.fill(); noGlow();
  });
  ctx.fillStyle = rg(cx, cy + hh * 1.15, 0, hw * 0.9, [[0, "rgba(0,0,0,0.5)"], [1, "rgba(0,0,0,0)"]]); ctx.fillRect(cx - hw, cy + hh * 0.9, hw * 2, hh * 0.6);
  ctx.fillStyle = lg(cx - hw * 0.32, 0, cx + hw * 0.32, 0, [[0, "#10151f"], [0.5, "#8c9bb6"], [1, "#10151f"]]);
  ctx.fillRect(cx - hw * 0.32, cy + hh * 0.8, hw * 0.64, hh * 0.55);
  ctx.strokeStyle = "rgba(0,0,0,0.55)"; ctx.lineWidth = 2;
  for (let i = 0; i < 4; i++) { const y = cy + hh * (0.95 + i * 0.1); ctx.beginPath(); ctx.moveTo(cx - hw * 0.32, y); ctx.lineTo(cx + hw * 0.32, y); ctx.stroke(); }
  ctx.lineWidth = 3; ctx.strokeStyle = PAL[1]; ctx.beginPath(); ctx.moveTo(cx - hw * 0.2, cy + hh * 0.9); ctx.bezierCurveTo(cx - hw * 0.55, cy + hh * 1.25, cx - hw * 0.6, cy + hh * 1.1, cx - hw * 0.7, ty + hh * 0.2); ctx.stroke();
  ctx.strokeStyle = PAL[0]; ctx.beginPath(); ctx.moveTo(cx + hw * 0.2, cy + hh * 0.9); ctx.bezierCurveTo(cx + hw * 0.55, cy + hh * 1.25, cx + hw * 0.6, cy + hh * 1.1, cx + hw * 0.7, ty + hh * 0.2); ctx.stroke();
  ctx.save(); ctx.translate(cx, cy + hh); ctx.rotate(look.x * 0.06); ctx.translate(-cx, -(cy + hh));
  ctx.strokeStyle = "#8d9bb4"; ctx.lineWidth = 4; ctx.beginPath(); ctx.moveTo(cx, cy - hh); ctx.lineTo(cx, cy - hh - S * 0.14); ctx.stroke();
  const ar = S * 0.035 * (1 + 0.4 * Math.sin(t * (th ? 12 : 4)) + startle);
  glow(ac, 20); ctx.fillStyle = rg(cx, cy - hh - S * 0.14, 0, ar, [[0, "#ffffff"], [1, ac]]); ctx.beginPath(); ctx.arc(cx, cy - hh - S * 0.14, ar, 0, 7); ctx.fill(); noGlow();
  if (th) { ctx.strokeStyle = ac; ctx.lineWidth = 2; arcs(cx, cy - hh - S * 0.14, S * 0.07, ring * rad * 2, 3, 1.0); }
  [-1, 1].forEach(function (s) {
    const ex = cx + s * (hw + S * 0.03), er = hh * 0.3;
    ctx.fillStyle = rg(ex - er * 0.3, cy - er * 0.3, 0, er * 1.3, [[0, "#eef4ff"], [0.5, "#6f7e9a"], [1, "#161d30"]]); ctx.beginPath(); ctx.arc(ex, cy, er, 0, 7); ctx.fill();
    ctx.strokeStyle = PAL[(s < 0 ? 1 : 2)]; ctx.lineWidth = 3; glow(PAL[(s < 0 ? 1 : 2)], 12); ctx.beginPath(); ctx.arc(ex, cy, er * 0.7, 0, 7); ctx.stroke(); noGlow();
    ctx.fillStyle = rg(ex, cy, 0, er * 0.45, [[0, "#ffffff"], [0.4, ac], [1, "#001018"]]); ctx.beginPath(); ctx.arc(ex, cy, er * 0.45, 0, 7); ctx.fill();
  });
  ctx.save(); ctx.shadowColor = "rgba(0,0,0,0.75)"; ctx.shadowBlur = 26; ctx.shadowOffsetY = 10;
  ctx.fillStyle = lg(cx - hw, cy - hh, cx + hw, cy + hh, [[0, "#f4f8ff"], [0.18, "#b4c2da"], [0.5, "#4d5b78"], [0.85, "#1a2133"], [1, "#2c3652"]]);
  rr(cx - hw, cy - hh, hw * 2, hh * 2, S * 0.12); ctx.fill(); ctx.restore();
  ctx.save(); rr(cx - hw, cy - hh, hw * 2, hh * 2, S * 0.12); ctx.clip();
  ctx.strokeStyle = "rgba(255,255,255,0.045)"; ctx.lineWidth = 1;
  for (let i = 0; i < 60; i++) { const y = cy - hh + (i / 60) * hh * 2; ctx.beginPath(); ctx.moveTo(cx - hw, y); ctx.lineTo(cx + hw, y + Math.sin(i) * 1.5); ctx.stroke(); }
  ctx.fillStyle = lg(cx - hw, cy - hh, cx - hw * 0.2, cy + hh * 0.2, [[0, "rgba(255,255,255,0.35)"], [1, "rgba(255,255,255,0)"]]);
  ctx.beginPath(); ctx.moveTo(cx - hw, cy - hh); ctx.lineTo(cx - hw * 0.1, cy - hh); ctx.lineTo(cx - hw, cy + hh * 0.5); ctx.closePath(); ctx.fill();
  ctx.fillStyle = lg(cx + hw, cy, cx + hw * 0.5, cy, [[0, "hsla(" + hue + ",100%,60%,0.35)"], [1, "rgba(0,0,0,0)"]]); ctx.fillRect(cx + hw * 0.5, cy - hh, hw * 0.5, hh * 2);
  ctx.restore();
  ctx.strokeStyle = "rgba(255,255,255,0.55)"; ctx.lineWidth = 2; rr(cx - hw + 3, cy - hh + 3, hw * 2 - 6, hh * 2 - 6, S * 0.115); ctx.stroke();
  ctx.strokeStyle = "rgba(0,0,0,0.6)"; ctx.lineWidth = 3; rr(cx - hw, cy - hh, hw * 2, hh * 2, S * 0.12); ctx.stroke();
  ctx.strokeStyle = "rgba(0,0,0,0.4)"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(cx - hw * 0.9, cy - hh * 0.8); ctx.lineTo(cx + hw * 0.9, cy - hh * 0.8); ctx.moveTo(cx - hw * 0.93, cy - hh * 0.6); ctx.lineTo(cx - hw * 0.93, cy + hh * 0.6); ctx.moveTo(cx + hw * 0.93, cy - hh * 0.6); ctx.lineTo(cx + hw * 0.93, cy + hh * 0.6); ctx.stroke();
  [[-0.86, -0.86], [0.86, -0.86], [-0.86, 0.86], [0.86, 0.86]].forEach(function (p) { bolt(cx + p[0] * hw, cy + p[1] * hh, S * 0.017); });
  for (let i = 0; i < 5; i++) { const on = Math.sin(t * (2 + i * 1.3) * (1 + hovHead * 2)) > -0.2, c = PAL[i]; glow(c, on ? 10 : 0); ctx.fillStyle = on ? c : "#1b2236"; ctx.beginPath(); ctx.arc(cx - S * 0.1 + i * S * 0.05, cy - hh * 0.9, S * 0.012, 0, 7); ctx.fill(); noGlow(); }
  const vx = cx - hw * 0.84, vy = cy - hh * 0.68, vw = hw * 1.68, vh = hh * 0.62;
  ctx.fillStyle = lg(0, vy, 0, vy + vh, [[0, "#04101e"], [0.5, "#020812"], [1, "#07182c"]]); rr(vx, vy, vw, vh, 16); ctx.fill();
  glow(ac, 8 + hovHead * 8); ctx.strokeStyle = ac; ctx.globalAlpha = 0.7; ctx.lineWidth = 2; ctx.stroke(); ctx.globalAlpha = 1; noGlow();
  ctx.save(); rr(vx, vy, vw, vh, 16); ctx.clip();
  ctx.strokeStyle = "hsla(" + hue + ",100%,60%,0.08)"; ctx.lineWidth = 1;
  for (let gx = vx; gx < vx + vw; gx += 14) { ctx.beginPath(); ctx.moveTo(gx, vy); ctx.lineTo(gx, vy + vh); ctx.stroke(); }
  for (let gy = vy; gy < vy + vh; gy += 14) { ctx.beginPath(); ctx.moveTo(vx, gy); ctx.lineTo(vx + vw, gy); ctx.stroke(); }
  if (th) { const sx = vx + (0.5 + 0.5 * Math.sin(t * 3)) * vw; ctx.fillStyle = lg(sx - 18, 0, sx + 18, 0, [[0, "rgba(255,176,46,0)"], [0.5, "rgba(255,176,46,0.4)"], [1, "rgba(255,176,46,0)"]]); ctx.fillRect(sx - 18, vy, 36, vh); }
  const er = hw * 0.2 * (1 + startle * 0.3), ey = cy - hh * 0.37 + look.y * hh * 0.06, lx = look.x * hw * 0.1;
  [-1, 1].forEach(function (s) {
    const ex = cx + s * hw * 0.42 + lx, k = (ls ? 1 + pulse * 0.2 : 1) * (1 + hovHead * 0.08);
    ctx.save(); ctx.translate(ex, ey); ctx.scale(1, Math.max(0.06, open));
    ctx.fillStyle = lg(-er, -er, er, er, [[0, "#cfd9ea"], [0.5, "#4b5a76"], [1, "#0e1424"]]); ctx.beginPath(); ctx.arc(0, 0, er * 1.28, 0, 7); ctx.fill();
    glow(ac, 24); ctx.fillStyle = rg(0, 0, 0, er * k, [[0, "#ffffff"], [0.2, ac], [0.5, "hsl(" + (hue + 40) + ",100%,45%)"], [0.8, "hsl(" + (hue + 100) + ",100%,25%)"], [1, "#00060e"]]); ctx.beginPath(); ctx.arc(0, 0, er * k, 0, 7); ctx.fill(); noGlow();
    ctx.strokeStyle = "hsla(" + hue + ",100%,75%,0.35)"; ctx.lineWidth = 1;
    for (let i = 0; i < 24; i++) { const a = i * 15 * rad; ctx.beginPath(); ctx.moveTo(Math.cos(a) * er * 0.35, Math.sin(a) * er * 0.35); ctx.lineTo(Math.cos(a) * er * 0.9 * k, Math.sin(a) * er * 0.9 * k); ctx.stroke(); }
    ctx.fillStyle = "#000"; ctx.beginPath(); ctx.arc(look.x * er * 0.12, look.y * er * 0.12, er * 0.3 * pupil * (1 + startle * 0.4), 0, 7); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.92)"; ctx.beginPath(); ctx.arc(-er * 0.35 - look.x * er * 0.1, -er * 0.38 - look.y * er * 0.1, er * 0.14, 0, 7); ctx.fill();
    ctx.restore();
    ctx.save(); ctx.translate(ex, ey - er * 1.7 - startle * er * 0.5); ctx.rotate(s * (th ? -0.25 : ls ? 0.15 : 0.08 - hovHead * 0.12));
    glow(ac, 8); ctx.fillStyle = ac; rr(-er * 0.9, -3, er * 1.8, 6, 3); ctx.fill(); noGlow(); ctx.restore();
  });
  ctx.fillStyle = lg(vx, vy, vx + vw * 0.5, vy + vh, [[0, "rgba(255,255,255,0.18)"], [1, "rgba(255,255,255,0)"]]);
  ctx.beginPath(); ctx.moveTo(vx, vy); ctx.lineTo(vx + vw * 0.55, vy); ctx.lineTo(vx + vw * 0.25, vy + vh); ctx.lineTo(vx, vy + vh); ctx.closePath(); ctx.fill();
  ctx.restore();
  ctx.lineWidth = 1.5;
  [-1, 1].forEach(function (s) {
    ctx.strokeStyle = s < 0 ? "rgba(255,43,214,0.7)" : "rgba(0,229,255,0.7)";
    ctx.beginPath(); ctx.moveTo(cx + s * hw * 0.92, cy + hh * 0.12); ctx.lineTo(cx + s * hw * 0.66, cy + hh * 0.12); ctx.lineTo(cx + s * hw * 0.55, cy + hh * 0.3); ctx.lineTo(cx + s * hw * 0.55, cy + hh * 0.42); ctx.stroke();
    ctx.fillStyle = ctx.strokeStyle; ctx.beginPath(); ctx.arc(cx + s * hw * 0.55, cy + hh * 0.42, 3, 0, 7); ctx.fill();
  });
  const gw = hw * 1.1, gh = hh * 0.34, gy = cy + hh * 0.42;
  ctx.fillStyle = "#04060c"; rr(cx - gw / 2, gy, gw, gh, 8); ctx.fill(); ctx.strokeStyle = "rgba(255,255,255,0.18)"; ctx.lineWidth = 1.5; ctx.stroke();
  const bars = 11, bw = gw * 0.058, gap = gw * 0.03, total = bars * bw + (bars - 1) * gap, x0 = cx - total / 2, my = gy + gh / 2;
  for (let i = 0; i < bars; i++) {
    let h = gh * 0.05 + hovHead * gh * 0.08 * Math.abs(Math.sin(i * 0.6 - 2.2 + t * 2));
    if (hovHead && !sp && !ls) h += gh * 0.1 * (1 - Math.abs(i - 5) / 5);
    if (sp) h = gh * 0.1 + gh * 0.36 * Math.abs(Math.sin(t * 10 + i * 1.3) * Math.cos(t * 4 + i));
    else if (ls) h = gh * 0.05 + gh * 0.22 * pulse * Math.abs(Math.sin(t * 8 + i));
    const c = ls ? PAL[1] : "hsl(" + ((hue + i * 14) % 360) + ",100%,60%)";
    glow(c, 8); ctx.fillStyle = c; ctx.fillRect(x0 + i * (bw + gap), my - h, bw, h * 2); noGlow();
  }
  ctx.restore();
  ctx.restore();
  drawPointerFx(t, ac);
  ctx.fillStyle = "rgba(0,0,0,0.12)"; for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 1);
}


// ---- ZEUS ROSTO CYBERPUNK (fala de verdade) ----
// Rosto humano, close-up, em Canvas 2D (mesmo estilo de drawEye /
// drawRobot, sem Three.js): pele com sombra, olhos ciano que
// seguem o mouse e piscam, barba branca LONGA em mechas que
// balançam, boca que abre e fecha falando, águia no ombro com
// asas batendo, raios DESCENDO no céu de tempestade.
// A boca segue o estado do Zeus: falando = abre/fecha rápido;
// ouvindo = entreaberta; pensando = fechada, olhos para cima;
// parado = fechada, leve sorriso. A mandíbula e a barba de baixo
// descem junto com a boca (jawDrop).
let zfcBolt = null, zfcBoltNext = 0;
let zfcBolt2 = null, zfcBolt2Next = 600;
function zfcNewBolt() {
  // Zigue-zague FORTE e alternado: cada segmento salta para o lado
  // oposto do anterior (3,6-7,8% da largura do canvas por salto), para o raio
  // ser inconfundível. Antes o desvio era um passeio aleatório de
  // só ~1-2% da largura por segmento e, no celular, o raio parecia
  // uma linha vertical fina — era por isso que o Danilo não via
  // raio nenhum, só "faixas de luz".
  const segs = [];
  let x = 0, dir = Math.random() < 0.5 ? 1 : -1;
  for (let i = 0; i < 8; i++) { x += dir * (0.12 + Math.random() * 0.14); dir = -dir; segs.push(x); }
  // O raio CAI do topo: nasce em born e desce em ~0,8-1,2s; depois
  // some e renasce logo (next = fim + 300ms), para o raio estar
  // visível quase o tempo todo. Antes ele só voltava a cada 2-4s
  // e ficava invisível ~2/3 do tempo — era por isso que o Danilo
  // não via raio nenhum.
  const _born = performance.now(), _dur = 800 + Math.random() * 400;
  return { x: 0.12 + Math.random() * 0.76, segs: segs, born: _born, dur: _dur, next: _born + _dur + 300 };
}
function zfcDrawBolt(b, yTop, yBot, alpha) {
  if (!b) return;
  const age = performance.now() - b.born;
  if (age < 0 || age > b.dur + 150) return; // já caiu e sumiu
  const p = Math.min(1, age / b.dur); // 0 no topo -> 1 embaixo
  if (age > b.dur) alpha = alpha * (1 - (age - b.dur) / 150); // some rápido
  const endY = yTop + (yBot - yTop) * p;
  // Pontos do zigue-zague (calculados uma vez, usados em todas as
  // passadas). O desvio horizontal agora é 0.30 * W por unidade de
  // "segs" (antes era 0.12 * W), e os "segs" alternam de lado a
  // cada segmento — cada salto lateral é de 3,6-7,8% da largura do
  // canvas, o raio fica bem quebrado, como relâmpago.
  const pts = [[b.x * W, yTop]];
  let px = b.x * W, py = yTop;
  for (let i = 1; i <= 8; i++) {
    const nx = b.x * W + b.segs[i - 1] * W * 0.30;
    const ny = yTop + (yBot - yTop) * i / 8;
    if (ny <= endY) { pts.push([nx, ny]); px = nx; py = ny; }
    else {
      const f = (endY - py) / (ny - py || 1);
      pts.push([px + (nx - px) * f, endY]);
      px = px + (nx - px) * f; py = endY;
      break;
    }
  }
  ctx.save();
  ctx.lineJoin = "round"; ctx.lineCap = "round";
  // Passada 1: halo grosso azul (brilho forte)
  glow("#7fd4ff", 26);
  ctx.strokeStyle = "rgba(110,190,255," + (alpha * 0.55) + ")";
  ctx.lineWidth = 7;
  ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.stroke();
  // Passada 2: corpo do raio, azul bem claro e grosso
  ctx.strokeStyle = "rgba(200,238,255," + alpha + ")";
  ctx.lineWidth = 4.5;
  ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.stroke();
  // Passada 3: núcleo branco bem fino no meio
  ctx.strokeStyle = "rgba(255,255,255," + alpha + ")";
  ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.stroke();
  // Ramo secundário: sai do meio do raio e desce na diagonal
  if (pts.length > 4) {
    const bx = pts[3][0], by = pts[3][1];
    const bdir = b.segs[3] >= 0 ? 1 : -1;
    const ex = bx + bdir * W * 0.10, ey = Math.min(by + (yBot - yTop) * 0.18, endY);
    if (ey > by) {
      ctx.strokeStyle = "rgba(190,230,255," + (alpha * 0.8) + ")";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(bx, by);
      ctx.lineTo(bx + bdir * W * 0.05, by + (ey - by) * 0.5);
      ctx.lineTo(ex, ey);
      ctx.stroke();
    }
  }
  // cabeça do raio: ponto brilhante na ponta que está caindo
  ctx.fillStyle = "rgba(255,255,255," + alpha + ")";
  ctx.beginPath(); ctx.arc(px, py, 5 + 4 * alpha, 0, 7); ctx.fill();
  ctx.restore();
  noGlow();
}
function drawZeusFace(t) {
  // Canvas ainda sem tamanho (troca de view antes do layout): tenta
  // medir de novo e pula este frame, sem travar no frame anterior.
  if (W < 10 || H < 10) { resize2d(); if (W < 10 || H < 10) return; }
  const cx = W / 2, U = Math.min(W, H), rad = Math.PI / 180;
  const FW = U * 0.46, FH = U * 0.58, cy = H * 0.42;
  const ac = accent(), hue = HUES[palIdx];
  const sp = state === "speaking" || performance.now() < speakUntil, ls = state === "listening", th = state === "thinking";
  const now = performance.now();
  const fx = cx + look.x * U * 0.012, fy = cy + look.y * U * 0.008;
  trackPointer(cx, cy, U * 0.5);
  // --- Céu de tempestade: nuvens escuras à deriva ---
  for (let i = 0; i < 5; i++) {
    const nx = (((i * 0.23 + t * 0.006 * (1 + i * 0.25)) % 1.3) - 0.15) * W;
    const ny = H * (0.05 + i * 0.06);
    ctx.fillStyle = "rgba(18,26,46,0.9)";
    ctx.beginPath(); ctx.ellipse(nx, ny, U * 0.16, U * 0.045, 0, 0, 7); ctx.fill();
    ctx.beginPath(); ctx.ellipse(nx + U * 0.07, ny + U * 0.015, U * 0.11, U * 0.035, 0, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(0,229,255,0.25)"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.ellipse(nx, ny - U * 0.01, U * 0.16, U * 0.045, 0, Math.PI, Math.PI * 2); ctx.stroke();
  }
  // --- Raios CAINDO do topo (descem em ~1s, renascem logo: sempre visíveis) ---
  // Dois raios com ciclos desencontrados: enquanto um termina, o
  // outro já está caindo — sempre há raio visível no céu.
  if (!zfcBolt || now > zfcBolt.next) { zfcBolt = zfcNewBolt(); }
  if (!zfcBolt2 || now > zfcBolt2.next) { zfcBolt2 = zfcNewBolt(); }
  if (zfcBolt) zfcDrawBolt(zfcBolt, -10, H * 0.55, 0.95);
  if (zfcBolt2) zfcDrawBolt(zfcBolt2, -10, H * 0.45, 0.7);
  // --- Ombros / toga branca + cinto dourado (parte de baixo) ---
  const shY = cy + FH * 0.52;
  ctx.fillStyle = lg(cx - FW * 0.7, shY, cx + FW * 0.7, shY, [[0, "#f4f6f8"], [0.5, "#dfe3e8"], [1, "#b9bec6"]]);
  ctx.beginPath();
  ctx.moveTo(cx - FW * 0.72, H);
  ctx.lineTo(cx - FW * 0.62, shY);
  ctx.quadraticCurveTo(cx, shY - U * 0.03, cx + FW * 0.62, shY);
  ctx.lineTo(cx + FW * 0.72, H);
  ctx.closePath(); ctx.fill();
  ctx.strokeStyle = "rgba(120,130,150,0.5)"; ctx.lineWidth = 1.5;
  for (let i = -2; i <= 2; i++) {
    ctx.beginPath();
    ctx.moveTo(cx + i * FW * 0.16, shY + U * 0.01);
    ctx.quadraticCurveTo(cx + i * FW * 0.16 + Math.sin(t * 0.8 + i) * 4, H * 0.8, cx + i * FW * 0.19, H);
    ctx.stroke();
  }
  ctx.fillStyle = lg(cx, H * 0.90, cx, H * 0.97, [[0, "#ffe27a"], [0.5, "#c9a227"], [1, "#8a6d1d"]]);
  ctx.fillRect(cx - FW * 0.72, H * 0.90, FW * 1.44, H * 0.05);
  ctx.fillStyle = "#ffd700"; glow("#ffd700", 10);
  ctx.beginPath(); ctx.arc(cx, H * 0.925, U * 0.028, 0, 7); ctx.fill(); noGlow();
  // --- Pescoço ---
  ctx.fillStyle = lg(cx - FW * 0.12, 0, cx + FW * 0.12, 0, [[0, "#c98f5f"], [0.5, "#d9a06f"], [1, "#a8763f"]]);
  ctx.fillRect(cx - FW * 0.11, cy + FH * 0.34, FW * 0.22, FH * 0.22);
  // --- Cabelo branco atrás (massa) ---
  ctx.fillStyle = "#ececf2";
  ctx.beginPath();
  ctx.moveTo(fx - FW * 0.52, fy - FH * 0.05);
  ctx.quadraticCurveTo(fx - FW * 0.55, fy - FH * 0.55, fx, fy - FH * 0.56);
  ctx.quadraticCurveTo(fx + FW * 0.55, fy - FH * 0.55, fx + FW * 0.52, fy - FH * 0.05);
  ctx.quadraticCurveTo(fx + FW * 0.48, fy - FH * 0.28, fx + FW * 0.40, fy - FH * 0.30);
  ctx.quadraticCurveTo(fx, fy - FH * 0.46, fx - FW * 0.40, fy - FH * 0.30);
  ctx.quadraticCurveTo(fx - FW * 0.48, fy - FH * 0.28, fx - FW * 0.52, fy - FH * 0.05);
  ctx.closePath(); ctx.fill();
  // --- Formato do rosto ---
  ctx.fillStyle = lg(fx - FW * 0.5, fy - FH * 0.5, fx + FW * 0.5, fy + FH * 0.5, [[0, "#e8b98a"], [0.45, "#d9a06f"], [0.8, "#c08a54"], [1, "#a8763f"]]);
  ctx.beginPath();
  ctx.moveTo(fx - FW * 0.42, fy - FH * 0.30);
  ctx.quadraticCurveTo(fx - FW * 0.50, fy - FH * 0.05, fx - FW * 0.40, fy + FH * 0.22);
  ctx.quadraticCurveTo(fx - FW * 0.22, fy + FH * 0.46, fx, fy + FH * 0.48);
  ctx.quadraticCurveTo(fx + FW * 0.22, fy + FH * 0.46, fx + FW * 0.40, fy + FH * 0.22);
  ctx.quadraticCurveTo(fx + FW * 0.50, fy - FH * 0.05, fx + FW * 0.42, fy - FH * 0.30);
  ctx.quadraticCurveTo(fx, fy - FH * 0.52, fx - FW * 0.42, fy - FH * 0.30);
  ctx.closePath(); ctx.fill();
  // sombra lateral + luz na testa
  ctx.fillStyle = "rgba(120,70,30,0.25)";
  ctx.beginPath(); ctx.ellipse(fx + FW * 0.30, fy + FH * 0.05, FW * 0.16, FH * 0.30, 0.2, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(255,235,200,0.35)";
  ctx.beginPath(); ctx.ellipse(fx - FW * 0.12, fy - FH * 0.28, FW * 0.20, FH * 0.10, -0.2, 0, 7); ctx.fill();
  // orelhas
  ctx.fillStyle = "#c98f5f";
  ctx.beginPath(); ctx.ellipse(fx - FW * 0.50, fy - FH * 0.02, U * 0.018, U * 0.045, 0, 0, 7); ctx.fill();
  ctx.beginPath(); ctx.ellipse(fx + FW * 0.50, fy - FH * 0.02, U * 0.018, U * 0.045, 0, 0, 7); ctx.fill();
  // mechas da frente do cabelo (laterais)
  ctx.fillStyle = "#f0f0f5";
  [-1, 1].forEach(function (s) {
    ctx.beginPath();
    ctx.moveTo(fx + s * FW * 0.44, fy - FH * 0.30);
    ctx.quadraticCurveTo(fx + s * FW * 0.52, fy - FH * 0.05, fx + s * FW * 0.44, fy + FH * 0.18);
    ctx.quadraticCurveTo(fx + s * FW * 0.38, fy - FH * 0.02, fx + s * FW * 0.40, fy - FH * 0.30);
    ctx.closePath(); ctx.fill();
  });
  // --- Coroa de louro dourada ---
  for (let i = 0; i < 9; i++) {
    const a = (-70 + i * 17.5) * rad;
    const lx = fx + Math.sin(a) * FW * 0.42;
    const ly = fy - FH * 0.40 + (1 - Math.cos(a)) * FH * 0.12;
    ctx.save(); ctx.translate(lx, ly); ctx.rotate(a * 0.7);
    ctx.fillStyle = "#ffd700"; glow("#ffd700", 6);
    ctx.beginPath(); ctx.ellipse(0, 0, U * 0.026, U * 0.010, 0, 0, 7); ctx.fill();
    ctx.restore(); noGlow();
  }
  // --- Olhos humanos (piscam com `open`, pupilas seguem o mouse) ---
  const ey = fy - FH * 0.06, er = U * 0.042;
  [-1, 1].forEach(function (s) {
    const ex = fx + s * FW * 0.20 + look.x * U * 0.004;
    // sobrancelha branca grossa
    ctx.save(); ctx.translate(ex, ey - er * 1.5); ctx.rotate(s * (th ? -0.22 : 0.08));
    ctx.strokeStyle = "#f0f0f5"; ctx.lineWidth = U * 0.012; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(-er * 1.15, er * 0.25); ctx.quadraticCurveTo(0, -er * 0.55, er * 1.15, er * 0.1); ctx.stroke();
    ctx.restore();
    // pálpebra / olho (fecha com o piscar: escala Y = open)
    ctx.save(); ctx.translate(ex, ey); ctx.scale(1, Math.max(0.08, open));
    ctx.beginPath();
    ctx.moveTo(-er * 1.15, 0);
    ctx.quadraticCurveTo(0, -er * 1.05, er * 1.15, 0);
    ctx.quadraticCurveTo(0, er * 0.85, -er * 1.15, 0);
    ctx.closePath();
    ctx.fillStyle = "#f2f2ee"; ctx.fill();
    ctx.save(); ctx.clip();
    const ix = look.x * er * 0.38, iy = look.y * er * 0.28;
    ctx.fillStyle = rg(ix, iy, 0, er * 0.95, [[0, "#eaffff"], [0.25, "#00e5ff"], [0.6, "hsl(" + (hue + 40) + ",100%,45%)"], [1, "#02121f"]]);
    ctx.beginPath(); ctx.arc(ix, iy, er * 0.95, 0, 7); ctx.fill();
    if (sp || th) { glow(ac, 14); }
    ctx.fillStyle = "#000";
    ctx.beginPath(); ctx.arc(ix, iy, er * 0.30 * pupil, 0, 7); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.95)";
    ctx.beginPath(); ctx.arc(ix - er * 0.30, iy - er * 0.32, er * 0.14, 0, 7); ctx.fill();
    ctx.restore(); noGlow();
    ctx.strokeStyle = "rgba(60,35,15,0.8)"; ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(-er * 1.15, 0);
    ctx.quadraticCurveTo(0, -er * 1.05, er * 1.15, 0);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-er * 1.15, 0);
    ctx.quadraticCurveTo(0, er * 0.85, er * 1.15, 0);
    ctx.stroke();
    ctx.restore();
  });
  // --- Nariz ---
  ctx.strokeStyle = "rgba(120,70,30,0.55)"; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(fx - U * 0.004, ey + er * 1.3); ctx.lineTo(fx + look.x * 2, fy + FH * 0.20); ctx.stroke();
  ctx.fillStyle = "rgba(255,235,200,0.4)";
  ctx.beginPath(); ctx.ellipse(fx + U * 0.004, fy + FH * 0.16, U * 0.006, U * 0.02, 0, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(90,50,20,0.5)";
  ctx.beginPath(); ctx.ellipse(fx - U * 0.012, fy + FH * 0.205, U * 0.010, U * 0.006, 0, 0, 7); ctx.fill();
  ctx.beginPath(); ctx.ellipse(fx + U * 0.012, fy + FH * 0.205, U * 0.010, U * 0.006, 0, 0, 7); ctx.fill();
  // --- Boca que FALA (a mandíbula e a barba descem junto) ---
  const my = fy + FH * 0.28, MW = FW * 0.30;
  let openM;
  if (sp) openM = 0.15 + 0.85 * Math.abs(Math.sin(t * 11) * Math.sin(t * 4.7 + 1));
  else if (ls) openM = 0.22;
  else if (th) openM = 0.03;
  else openM = 0.06 + 0.02 * Math.sin(t * 1.6);
  const jawDrop = openM * U * 0.030;
  const mouthH = openM * U * 0.085 + 2;
  // bigode branco acima da boca
  ctx.fillStyle = "#f0f0f5";
  [-1, 1].forEach(function (s) {
    ctx.beginPath();
    ctx.moveTo(fx, my - U * 0.014);
    ctx.quadraticCurveTo(fx + s * MW * 0.28, my - U * 0.030, fx + s * MW * 0.52, my - U * 0.004);
    ctx.quadraticCurveTo(fx + s * MW * 0.30, my + U * 0.008, fx, my - U * 0.002);
    ctx.closePath(); ctx.fill();
  });
  // interior da boca
  ctx.beginPath();
  ctx.moveTo(fx - MW / 2, my);
  ctx.quadraticCurveTo(fx, my - U * 0.010, fx + MW / 2, my);
  ctx.quadraticCurveTo(fx, my + mouthH, fx - MW / 2, my);
  ctx.closePath();
  ctx.fillStyle = rg(fx, my, 0, mouthH + 8, [[0, "#5a1212"], [1, "#1c0505"]]);
  ctx.fill();
  ctx.save(); ctx.clip();
  if (openM > 0.35) {
    ctx.fillStyle = "#f4f4ee";
    ctx.fillRect(fx - MW * 0.32, my - U * 0.008, MW * 0.64, mouthH * 0.38);
  }
  if (openM > 0.55) {
    ctx.fillStyle = "#c25a6a";
    ctx.beginPath(); ctx.ellipse(fx, my + mouthH * 0.72, MW * 0.26, mouthH * 0.32, 0, 0, 7); ctx.fill();
  }
  ctx.restore();
  // lábios
  ctx.strokeStyle = "#a8763f"; ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(fx - MW / 2, my);
  ctx.quadraticCurveTo(fx, my - U * 0.010, fx + MW / 2, my);
  ctx.stroke();
  ctx.strokeStyle = "#c98f5f"; ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(fx - MW / 2, my);
  ctx.quadraticCurveTo(fx, my + mouthH, fx + MW / 2, my);
  ctx.stroke();
  // sorriso leve quando parado (cantos para cima)
  if (!sp && !ls && !th) {
    ctx.strokeStyle = "rgba(90,50,20,0.6)"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(fx - MW / 2, my); ctx.quadraticCurveTo(fx - MW / 2 - 4, my - 5, fx - MW / 2 - 2, my - 7); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(fx + MW / 2, my); ctx.quadraticCurveTo(fx + MW / 2 + 4, my - 5, fx + MW / 2 + 2, my - 7); ctx.stroke();
  }
  // --- Barba branca LONGA (mechas separadas, balançam, descem com a mandíbula) ---
  const chinY = fy + FH * 0.40;
  ctx.fillStyle = "#e6e6ec";
  ctx.beginPath();
  ctx.moveTo(fx - FW * 0.34, chinY - U * 0.02);
  ctx.quadraticCurveTo(fx - FW * 0.30, H * 0.85, fx - FW * 0.10, H * 0.985);
  ctx.lineTo(fx + FW * 0.10, H * 0.985);
  ctx.quadraticCurveTo(fx + FW * 0.30, H * 0.85, fx + FW * 0.34, chinY - U * 0.02);
  ctx.quadraticCurveTo(fx, chinY + U * 0.06, fx - FW * 0.34, chinY - U * 0.02);
  ctx.closePath(); ctx.fill();
  for (let i = 0; i < 7; i++) {
    const bx = fx + (i - 3) * FW * 0.085;
    const w = FW * 0.075;
    const sway = Math.sin(t * 1.1 + i * 0.8) * U * 0.006;
    const y0 = chinY + jawDrop * 0.4 + (Math.abs(i - 3) >= 2 ? -U * 0.10 : 0);
    const midY = chinY + (H * 0.985 - chinY) * 0.5;
    const tipY = H * 0.985 + jawDrop;
    ctx.fillStyle = (i % 2 === 0) ? "#ececf2" : "#d8d8e0";
    ctx.beginPath();
    ctx.moveTo(bx - w, y0);
    ctx.quadraticCurveTo(bx - w + sway, midY, bx + sway * 1.5, tipY);
    ctx.quadraticCurveTo(bx + w + sway, midY, bx + w, y0);
    ctx.closePath(); ctx.fill();
  }
  // --- Águia / falcão no ombro direito (asas batem devagar) ---
  const ex0 = cx + FW * 0.60, ey0 = shY - U * 0.10;
  const flap = Math.sin(t * 2.2) * 0.45;
  ctx.save(); ctx.translate(ex0, ey0);
  [-1, 1].forEach(function (s) {
    ctx.save(); ctx.rotate(s * (0.5 + flap * (s < 0 ? 1 : -1)));
    ctx.fillStyle = "#4a3828";
    ctx.beginPath(); ctx.ellipse(s * U * 0.055, -U * 0.01, U * 0.055, U * 0.016, 0, 0, 7); ctx.fill();
    ctx.fillStyle = "rgba(200,170,120,0.6)";
    ctx.beginPath(); ctx.ellipse(s * U * 0.055, -U * 0.016, U * 0.05, U * 0.008, 0, 0, 7); ctx.fill();
    ctx.restore();
  });
  ctx.fillStyle = "#5a4632";
  ctx.beginPath(); ctx.ellipse(0, 0, U * 0.032, U * 0.042, -0.3, 0, 7); ctx.fill();
  ctx.save(); ctx.translate(0, -U * 0.038); ctx.rotate(Math.sin(t * 0.5) * 0.3);
  ctx.fillStyle = "#e8e8e8";
  ctx.beginPath(); ctx.arc(0, 0, U * 0.020, 0, 7); ctx.fill();
  ctx.fillStyle = "#ffd700";
  ctx.beginPath(); ctx.moveTo(U * 0.012, -U * 0.004); ctx.lineTo(U * 0.034, U * 0.002); ctx.lineTo(U * 0.012, U * 0.010); ctx.closePath(); ctx.fill();
  ctx.fillStyle = "#000";
  ctx.beginPath(); ctx.arc(U * 0.006, -U * 0.004, U * 0.004, 0, 7); ctx.fill();
  ctx.restore();
  ctx.restore();
  // --- Brilho cyberpunk ao redor do rosto + HUD ---
  glow(ac, 12 + (sp ? 10 : 0));
  ctx.strokeStyle = ac; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.ellipse(fx, fy, FW * 0.52, FH * 0.52, 0, 0, 7); ctx.stroke(); noGlow();
  ctx.strokeStyle = "#ffd700"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.arc(fx, fy, FW * 0.56, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = ac; ctx.textAlign = "left";
  ctx.fillText("ZEUS // ROSTO CYBERPUNK", 12, H - 34);
  ctx.fillText(state.toUpperCase() + " • BOCA " + Math.round(openM * 100) + "%", 12, H - 20);
  ctx.textAlign = "right";
  ctx.fillText("olhos seguem o mouse", W - 12, H - 20);
  ctx.textAlign = "left";
  drawPointerFx(t, ac);
  ctx.fillStyle = "rgba(0,0,0,0.12)"; for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 1);
}

const HAS3 = typeof THREE !== "undefined";
const box = document.getElementById("three-box");
let scene, camera, renderer, sphereGroup, wireMaterial, pointLight1, pointLight2, particlesMesh, rings = [], clock;
let col3, coreMesh, glowShell, arcLines, arcMat, frameN = 0; const sats = [];
let zeusGroup, raioMat, zRaio, zOlhoEsq, zOlhoDir, zLuzOlhos;
let zA_group, zA_torso, zA_head, zA_eyeL, zA_eyeR, zA_eyeLight, zA_shR, zA_elR, zA_shL, zA_elL, zA_bolt, zA_boltMat, zA_boltLight, zA_hips, zA_legL, zA_legR, zA_wingL, zA_wingR, zA_clouds = [];
function updateArcs() {
  const p = arcLines.geometry.attributes.position.array; let k = 0;
  for (let a = 0; a < 6; a++) {
    const th2 = Math.random() * 6.283, ph = Math.acos(2 * Math.random() - 1);
    const dir = new THREE.Vector3(Math.sin(ph) * Math.cos(th2), Math.sin(ph) * Math.sin(th2), Math.cos(ph));
    let prev = dir.clone().multiplyScalar(0.9);
    for (let s = 1; s <= 10; s++) {
      const rr_ = 0.9 + (1.95 - 0.9) * s / 10;
      const nxt = dir.clone().multiplyScalar(rr_).add(new THREE.Vector3((Math.random() - 0.5) * 0.25, (Math.random() - 0.5) * 0.25, (Math.random() - 0.5) * 0.25));
      p[k++] = prev.x; p[k++] = prev.y; p[k++] = prev.z; p[k++] = nxt.x; p[k++] = nxt.y; p[k++] = nxt.z; prev = nxt;
    }
  }
  arcLines.geometry.attributes.position.needsUpdate = true;
}
function onResize() {
  resize2d();
  if (!HAS3 || !renderer) return;
  const w = box.clientWidth || 300, h = box.clientHeight || 300;
  camera.aspect = w / h; camera.updateProjectionMatrix(); renderer.setSize(w, h);
}
if (HAS3) {
  scene = new THREE.Scene(); scene.fog = new THREE.FogExp2(0x030308, 0.03);
  camera = new THREE.PerspectiveCamera(60, 1, 0.1, 1000); camera.position.z = 6;
  renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: "low-power" }); renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1)); box.appendChild(renderer.domElement);
  scene.add(new THREE.AmbientLight(0xffffff, 0.5));
  pointLight1 = new THREE.PointLight(0x00ffff, 3, 50); pointLight1.position.set(5, 5, 5); scene.add(pointLight1);
  pointLight2 = new THREE.PointLight(0xff00ff, 3, 50); pointLight2.position.set(-5, -5, 5); scene.add(pointLight2);
  sphereGroup = new THREE.Group(); scene.add(sphereGroup);
  sphereGroup.add(new THREE.Mesh(new THREE.SphereGeometry(2, 32, 32), new THREE.MeshStandardMaterial({ color: 0x111625, metalness: 0.95, roughness: 0.2 })));
  wireMaterial = new THREE.MeshBasicMaterial({ color: 0x00ffff, wireframe: true, transparent: true, opacity: 0.25 });
  sphereGroup.add(new THREE.Mesh(new THREE.SphereGeometry(2.03, 32, 32), wireMaterial));
  for (let i = 0; i < 4; i++) {
    const ringM = new THREE.Mesh(new THREE.RingGeometry(2.3 + i * 0.3, 2.35 + i * 0.3, 64), new THREE.MeshBasicMaterial({ color: i % 2 === 0 ? 0x00ffff : 0xff00ff, side: THREE.DoubleSide, transparent: true, opacity: 0.6 }));
    ringM.rotation.x = Math.random() * Math.PI; ringM.rotation.y = Math.random() * Math.PI;
    sphereGroup.add(ringM); rings.push({ mesh: ringM, sx: (Math.random() - 0.5) * 0.01, sy: (Math.random() - 0.5) * 0.01 });
  }
  const pc = 200, pa = new Float32Array(pc * 3); for (let i = 0; i < pc * 3; i++) pa[i] = (Math.random() - 0.5) * 15;
  const pg = new THREE.BufferGeometry(); pg.setAttribute("position", new THREE.BufferAttribute(pa, 3));
  particlesMesh = new THREE.Points(pg, new THREE.PointsMaterial({ size: 0.03, color: 0x00ffff, transparent: true, opacity: 0.8 })); scene.add(particlesMesh);
  clock = new THREE.Clock();
  col3 = new THREE.Color(PAL[0]);
  sphereGroup.children[0].material = new THREE.MeshPhysicalMaterial({ color: 0x0e1424, metalness: 0.92, roughness: 0.18, clearcoat: 1, clearcoatRoughness: 0.08, transparent: true, opacity: 0.74 });
  coreMesh = new THREE.Mesh(new THREE.SphereGeometry(0.9, 32, 32), new THREE.MeshBasicMaterial({ color: 0x00e5ff }));
  sphereGroup.add(coreMesh);
  glowShell = new THREE.Mesh(new THREE.SphereGeometry(2.3, 48, 48), new THREE.ShaderMaterial({
    uniforms: { c: { value: new THREE.Color(0x00e5ff) } },
    vertexShader: "varying vec3 vN; varying vec3 vV; void main() { vN = normalize(normalMatrix * normal); vec4 mv = modelViewMatrix * vec4(position, 1.0); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }",
    fragmentShader: "uniform vec3 c; varying vec3 vN; varying vec3 vV; void main() { float f = pow(1.0 - abs(dot(vN, vV)), 2.6); gl_FragColor = vec4(c * f * 1.8, f); }",
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
  sphereGroup.add(glowShell);
  arcMat = new THREE.LineBasicMaterial({ color: 0x00e5ff, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending });
  const arcGeo = new THREE.BufferGeometry(); arcGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(360), 3));
  arcLines = new THREE.LineSegments(arcGeo, arcMat); sphereGroup.add(arcLines);
  for (let i = 0; i < 5; i++) { const sm = new THREE.Mesh(new THREE.SphereGeometry(0.09, 16, 16), new THREE.MeshBasicMaterial({ color: PAL[i] })); scene.add(sm); sats.push({ m: sm, r: 3.1 + i * 0.35, sp: 0.5 + i * 0.17, inc: i * 0.6, ph: i * 1.3 }); }

  // ---- ZEUS 3D (torso, cabeca, barba, olhos, raio) ----
  zeusGroup = new THREE.Group(); zeusGroup.visible = false; scene.add(zeusGroup);

  const peleMat = new THREE.MeshStandardMaterial({ color: 0xc9966a, roughness: 0.6, metalness: 0.05 });
  const mantoMat = new THREE.MeshStandardMaterial({ color: 0xb08d57, roughness: 0.5, metalness: 0.3 });
  const barbaMat = new THREE.MeshStandardMaterial({ color: 0xe6e6e6, roughness: 0.8, metalness: 0.0 });

  const zCorpo = new THREE.Mesh(new THREE.CylinderGeometry(0.95, 1.35, 2.6, 24), mantoMat);
  zCorpo.position.y = -0.1; zeusGroup.add(zCorpo);

  const zCabeca = new THREE.Mesh(new THREE.SphereGeometry(0.62, 32, 32), peleMat);
  zCabeca.position.y = 1.55; zeusGroup.add(zCabeca);

  const zBarba = new THREE.Mesh(new THREE.ConeGeometry(0.5, 1.05, 20), barbaMat);
  zBarba.position.set(0, 0.95, 0.08); zBarba.rotation.x = Math.PI; zeusGroup.add(zBarba);

  const zCabelo = new THREE.Mesh(new THREE.SphereGeometry(0.68, 20, 20, 0, Math.PI * 2, 0, Math.PI * 0.62), barbaMat);
  zCabelo.position.y = 1.62; zeusGroup.add(zCabelo);

  const olhoGeo = new THREE.SphereGeometry(0.075, 12, 12);
  zOlhoEsq = new THREE.Mesh(olhoGeo, new THREE.MeshStandardMaterial({ color: 0x00e5ff, emissive: 0x00e5ff, emissiveIntensity: 2 }));
  zOlhoEsq.position.set(-0.2, 1.6, 0.52); zeusGroup.add(zOlhoEsq);
  zOlhoDir = zOlhoEsq.clone(); zOlhoDir.position.x = 0.2; zeusGroup.add(zOlhoDir);
  zLuzOlhos = new THREE.PointLight(0x00e5ff, 1.2, 3); zLuzOlhos.position.set(0, 1.6, 0.6); zeusGroup.add(zLuzOlhos);

  const bracoGeo = new THREE.CylinderGeometry(0.16, 0.13, 1.25, 14);
  const zBracoEsq = new THREE.Mesh(bracoGeo, peleMat);
  zBracoEsq.position.set(-1.05, 0.55, 0); zBracoEsq.rotation.z = Math.PI * 0.18; zeusGroup.add(zBracoEsq);
  const zBracoDir = new THREE.Mesh(bracoGeo, peleMat);
  zBracoDir.position.set(1.0, 1.15, 0); zBracoDir.rotation.z = -Math.PI * 0.62; zeusGroup.add(zBracoDir);

  // raio: forma em zigue-zague extrudada, com brilho aditivo
  const raioShape = new THREE.Shape();
  raioShape.moveTo(0, 0.55); raioShape.lineTo(-0.16, 0.1); raioShape.lineTo(-0.02, 0.1);
  raioShape.lineTo(-0.2, -0.5); raioShape.lineTo(0.2, 0.0); raioShape.lineTo(0.04, 0.0); raioShape.lineTo(0, 0.55);
  const raioGeo = new THREE.ExtrudeGeometry(raioShape, { depth: 0.04, bevelEnabled: false });
  raioMat = new THREE.MeshBasicMaterial({ color: 0xfff2a0, transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending });
  zRaio = new THREE.Mesh(raioGeo, raioMat);
  zRaio.scale.set(1.3, 1.3, 1.3); zRaio.position.set(1.55, 1.85, 0.05); zRaio.rotation.z = -0.3;
  zeusGroup.add(zRaio);


  // ---- ZEUS ANIMADO (personagem 3D procedural, articulado) ----
  // Só o personagem, sem imagem estática: toga branca, cinto e
  // braçadeiras douradas, barba e cabelo brancos, coroa de louro,
  // olhos ciano, raio dourado na mão direita, águia atrás com
  // asas que batem, rocha e templo grego ao fundo, nuvens.
  // Cada parte é um grupo com pivô próprio (ombro, cotovelo,
  // quadril, cabeça, asas), para o movimento ser articulado.
  const zA_pele = new THREE.MeshStandardMaterial({ color: 0xc9966a, roughness: 0.6, metalness: 0.05 });
  const zA_toga = new THREE.MeshStandardMaterial({ color: 0xf2f2f2, roughness: 0.75, metalness: 0.0 });
  const zA_ouro = new THREE.MeshStandardMaterial({ color: 0xc9a227, roughness: 0.3, metalness: 0.8 });
  const zA_barba = new THREE.MeshStandardMaterial({ color: 0xf0f0f5, roughness: 0.8, metalness: 0.0 });
  const zA_rocha = new THREE.MeshStandardMaterial({ color: 0x4a4a55, roughness: 0.95, metalness: 0.0 });
  const zA_coluna = new THREE.MeshStandardMaterial({ color: 0xd8d0c0, roughness: 0.7, metalness: 0.05 });
  const zA_nuvem = new THREE.MeshStandardMaterial({ color: 0x2a3550, roughness: 1.0, metalness: 0.0, transparent: true, opacity: 0.85 });

  zA_group = new THREE.Group(); zA_group.visible = false; scene.add(zA_group);

  // Rocha (base) + templo grego ao fundo
  const zA_rock = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 1.9, 0.5, 10), zA_rocha);
  zA_rock.position.y = -1.95; zA_group.add(zA_rock);
  const zA_templo = new THREE.Group(); zA_templo.position.set(0, -0.6, -2.4); zA_group.add(zA_templo);
  const zA_baseT = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.25, 0.6), zA_coluna);
  zA_baseT.position.y = 0.1; zA_templo.add(zA_baseT);
  for (let _ci = 0; _ci < 4; _ci++) {
    const _col = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, 1.5, 8), zA_coluna);
    _col.position.set(-0.9 + _ci * 0.6, 0.95, 0); zA_templo.add(_col);
  }
  const zA_frontao = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 1.5, 0.7, 4), zA_coluna);
  zA_frontao.position.y = 2.0; zA_frontao.rotation.y = Math.PI / 4; zA_frontao.scale.z = 0.4; zA_templo.add(zA_frontao);

  // Nuvens escuras ao redor (derivam devagar)
  zA_clouds = [];
  for (let _ni = 0; _ni < 6; _ni++) {
    const _nuv = new THREE.Group();
    for (let _nj = 0; _nj < 3; _nj++) {
      const _bola = new THREE.Mesh(new THREE.SphereGeometry(0.45 + _nj * 0.12, 10, 8), zA_nuvem);
      _bola.position.set(_nj * 0.5 - 0.5, _nj * 0.12, 0); _bola.scale.y = 0.55; _nuv.add(_bola);
    }
    _nuv.position.set(-3 + _ni * 1.2, -1 + (_ni % 3) * 1.1, -1.5 - (_ni % 2) * 0.8);
    _nuv.userData.v = 0.08 + (_ni % 3) * 0.04;
    zA_clouds.push(_nuv); zA_group.add(_nuv);
  }

  // Águia atrás (corpo + cabeça + asas com pivô próprio)
  const zA_aguia = new THREE.Group(); zA_aguia.position.set(0, 2.7, -1.1); zA_group.add(zA_aguia);
  const zA_agCorpo = new THREE.Mesh(new THREE.SphereGeometry(0.32, 12, 10), new THREE.MeshStandardMaterial({ color: 0x5a4632, roughness: 0.8 }));
  zA_agCorpo.scale.set(0.8, 0.7, 1.4); zA_aguia.add(zA_agCorpo);
  const zA_agCab = new THREE.Mesh(new THREE.SphereGeometry(0.16, 10, 8), new THREE.MeshStandardMaterial({ color: 0xe8e8e8, roughness: 0.8 }));
  zA_agCab.position.set(0, 0.18, 0.4); zA_aguia.add(zA_agCab);
  const zA_agBico = new THREE.Mesh(new THREE.ConeGeometry(0.06, 0.2, 8), zA_ouro);
  zA_agBico.position.set(0, 0.14, 0.62); zA_agBico.rotation.x = Math.PI / 2; zA_aguia.add(zA_agBico);
  zA_wingL = new THREE.Group(); zA_wingL.position.set(-0.2, 0.05, 0); zA_aguia.add(zA_wingL);
  const _asaL = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.07, 0.55), new THREE.MeshStandardMaterial({ color: 0x4a3828, roughness: 0.85 }));
  _asaL.position.x = -0.75; zA_wingL.add(_asaL);
  zA_wingR = new THREE.Group(); zA_wingR.position.set(0.2, 0.05, 0); zA_aguia.add(zA_wingR);
  const _asaR = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.07, 0.55), new THREE.MeshStandardMaterial({ color: 0x4a3828, roughness: 0.85 }));
  _asaR.position.x = 0.75; zA_wingR.add(_asaR);

  // Quadril (pivô das pernas e do torso)
  zA_hips = new THREE.Group(); zA_hips.position.y = -0.1; zA_group.add(zA_hips);
  // Pernas (pivô no quadril: passo leve / agachamento)
  function _zA_perna(lado) {
    const perna = new THREE.Group(); perna.position.set(0.28 * lado, -0.15, 0); zA_hips.add(perna);
    const coxa = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.12, 0.65, 10), zA_pele);
    coxa.position.y = -0.32; perna.add(coxa);
    const canela = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.1, 0.6, 10), zA_ouro);
    canela.position.y = -0.9; perna.add(canela);
    const pe = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.1, 0.4), zA_pele);
    pe.position.set(0, -1.22, 0.08); perna.add(pe);
    return perna;
  }
  zA_legL = _zA_perna(-1); zA_legR = _zA_perna(1);

  // Torso (pivô na cintura: respiração, inclinação, balanço da toga)
  zA_torso = new THREE.Group(); zA_torso.position.y = 0.2; zA_hips.add(zA_torso);
  const zA_togaM = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.92, 1.35, 12), zA_toga);
  zA_togaM.position.y = 0.55; zA_torso.add(zA_togaM);
  const zA_peito = new THREE.Mesh(new THREE.SphereGeometry(0.5, 16, 12), zA_pele);
  zA_peito.position.y = 1.15; zA_peito.scale.set(1.15, 0.85, 0.8); zA_torso.add(zA_peito);
  const zA_cinto = new THREE.Mesh(new THREE.TorusGeometry(0.62, 0.07, 8, 20), zA_ouro);
  zA_cinto.position.y = 0.05; zA_cinto.rotation.x = Math.PI / 2; zA_torso.add(zA_cinto);

  // Cabeça (pivô no pescoço: olha para o mouse, inclina ao ouvir)
  zA_head = new THREE.Group(); zA_head.position.y = 1.62; zA_torso.add(zA_head);
  const zA_cabeca = new THREE.Mesh(new THREE.SphereGeometry(0.42, 20, 16), zA_pele);
  zA_head.add(zA_cabeca);
  const zA_barbaM = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.6, 12), zA_barba);
  zA_barbaM.position.set(0, -0.38, 0.12); zA_barbaM.rotation.x = Math.PI; zA_head.add(zA_barbaM);
  const zA_cabeloM = new THREE.Mesh(new THREE.SphereGeometry(0.46, 14, 12, 0, Math.PI * 2, 0, Math.PI * 0.62), zA_barba);
  zA_cabeloM.position.y = 0.06; zA_head.add(zA_cabeloM);
  const zA_louro = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.045, 8, 20), zA_ouro);
  zA_louro.position.y = 0.12; zA_louro.rotation.x = Math.PI / 2 - 0.25; zA_head.add(zA_louro);
  const zA_olhoGeo = new THREE.SphereGeometry(0.06, 10, 8);
  zA_eyeL = new THREE.Mesh(zA_olhoGeo, new THREE.MeshStandardMaterial({ color: 0x00e5ff, emissive: 0x00e5ff, emissiveIntensity: 1.6 }));
  zA_eyeL.position.set(-0.14, 0.04, 0.36); zA_head.add(zA_eyeL);
  zA_eyeR = new THREE.Mesh(zA_olhoGeo, new THREE.MeshStandardMaterial({ color: 0x00e5ff, emissive: 0x00e5ff, emissiveIntensity: 1.6 }));
  zA_eyeR.position.set(0.14, 0.04, 0.36); zA_head.add(zA_eyeR);
  zA_eyeLight = new THREE.PointLight(0x00e5ff, 1.0, 3); zA_eyeLight.position.set(0, 0.05, 0.6); zA_head.add(zA_eyeLight);

  // Braço direito levantado (ombro + cotovelo) segurando o raio
  zA_shR = new THREE.Group(); zA_shR.position.set(0.62, 1.25, 0); zA_torso.add(zA_shR);
  const zA_bracoR = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.1, 0.6, 10), zA_pele);
  zA_bracoR.position.y = -0.3; zA_shR.add(zA_bracoR);
  const zA_bracR = new THREE.Mesh(new THREE.TorusGeometry(0.13, 0.04, 8, 12), zA_ouro);
  zA_bracR.position.y = -0.45; zA_bracR.rotation.x = Math.PI / 2; zA_shR.add(zA_bracR);
  zA_elR = new THREE.Group(); zA_elR.position.y = -0.6; zA_shR.add(zA_elR);
  const zA_anteR = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.09, 0.55, 10), zA_pele);
  zA_anteR.position.y = -0.27; zA_elR.add(zA_anteR);
  const zA_maoR = new THREE.Mesh(new THREE.SphereGeometry(0.13, 10, 8), zA_pele);
  zA_maoR.position.y = -0.6; zA_elR.add(zA_maoR);
  zA_bolt = new THREE.Group(); zA_bolt.position.y = -0.6; zA_elR.add(zA_bolt);
  const zA_raioShape = new THREE.Shape();
  zA_raioShape.moveTo(0, 0.55); zA_raioShape.lineTo(-0.16, 0.1); zA_raioShape.lineTo(-0.02, 0.1);
  zA_raioShape.lineTo(-0.2, -0.5); zA_raioShape.lineTo(0.2, 0.0); zA_raioShape.lineTo(0.04, 0.0); zA_raioShape.lineTo(0, 0.55);
  zA_boltMat = new THREE.MeshBasicMaterial({ color: 0xffee55, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending });
  const zA_raioM = new THREE.Mesh(new THREE.ExtrudeGeometry(zA_raioShape, { depth: 0.04, bevelEnabled: false }), zA_boltMat);
  zA_raioM.scale.set(1.2, 1.2, 1.2); zA_bolt.add(zA_raioM);
  const zA_boltGlow = new THREE.Mesh(new THREE.SphereGeometry(0.22, 10, 8), new THREE.MeshBasicMaterial({ color: 0xffcc00, transparent: true, opacity: 0.3 }));
  zA_boltGlow.position.y = 0.1; zA_bolt.add(zA_boltGlow);
  zA_boltLight = new THREE.PointLight(0xffcc00, 1.6, 6); zA_boltLight.position.y = 0.2; zA_bolt.add(zA_boltLight);

  // Braço esquerdo livre (ombro + cotovelo, balança)
  zA_shL = new THREE.Group(); zA_shL.position.set(-0.62, 1.25, 0); zA_torso.add(zA_shL);
  const zA_bracoL = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.1, 0.6, 10), zA_pele);
  zA_bracoL.position.y = -0.3; zA_shL.add(zA_bracoL);
  const zA_bracL = new THREE.Mesh(new THREE.TorusGeometry(0.13, 0.04, 8, 12), zA_ouro);
  zA_bracL.position.y = -0.45; zA_bracL.rotation.x = Math.PI / 2; zA_shL.add(zA_bracL);
  zA_elL = new THREE.Group(); zA_elL.position.y = -0.6; zA_shL.add(zA_elL);
  const zA_anteL = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.09, 0.55, 10), zA_pele);
  zA_anteL.position.y = -0.27; zA_elL.add(zA_anteL);
  const zA_maoL = new THREE.Mesh(new THREE.SphereGeometry(0.13, 10, 8), zA_pele);
  zA_maoL.position.y = -0.6; zA_elL.add(zA_maoL);

  zA_group.position.y = -0.4;

  zeusGroup.position.y = -0.4;
}
function applyAvatar() {
  document.getElementById("title").textContent = TITLES[avatar] || TITLES.zeus_face;
  var imgBox = document.getElementById("zeus-img-box");
  if (imgBox) imgBox.classList.toggle("on", avatar === "zeus_img");
  box.style.display = (avatar === "sphere" || avatar === "zeus" || avatar === "zeus_animado") ? "block" : "none";
  cv.style.display = (avatar === "sphere" || avatar === "zeus" || avatar === "zeus_animado") ? "none" : "block";
  if (sphereGroup) sphereGroup.visible = (avatar === "sphere");
  if (zeusGroup) zeusGroup.visible = (avatar === "zeus");
  if (zA_group) zA_group.visible = (avatar === "zeus_animado");
  onResize(); setTimeout(onResize, 300);
}
window.addEventListener("resize", onResize); onResize(); setTimeout(onResize, 300); setTimeout(onResize, 1000);

let last = performance.now(); const t0 = last;
function updateZeus(t, dt) {
  const th = state === "thinking", sp = state === "speaking", ls = state === "listening";
  zeusGroup.rotation.y = look.x * 0.25;
  zeusGroup.position.y = -0.4 + Math.sin(t * 1.3) * 0.03;
  const piscaOlho = 0.75 + 0.25 * Math.sin(t * (ls ? 10 : 3));
  zOlhoEsq.material.emissiveIntensity = piscaOlho * (th ? 1.6 : 1);
  zOlhoDir.material.emissiveIntensity = piscaOlho * (th ? 1.6 : 1);
  zLuzOlhos.intensity = 0.8 + piscaOlho * 0.6;
  const cintilar = sp ? (0.7 + 0.3 * Math.abs(Math.sin(t * 14))) : ls ? (0.6 + 0.4 * pulse) : (0.5 + 0.2 * Math.sin(t * 5));
  raioMat.opacity = Math.min(1, cintilar);
  const escalaRaio = 1.3 + (sp || ls ? 0.08 * Math.abs(Math.sin(t * 10)) : 0);
  zRaio.scale.set(escalaRaio, escalaRaio, escalaRaio);
  camera.lookAt(0, 0.6, 0);
}

function updateZeusAnimado(t, dt) {
  if (!zA_group) return;
  const th = state === "thinking", sp = state === "speaking", ls = state === "listening";
  // Respiração + inclinação do torso (a toga balança junto, é filha do torso)
  zA_torso.scale.y = 1 + 0.025 * Math.sin(t * 1.8);
  zA_torso.rotation.x = 0.03 * Math.sin(t * 1.8);
  zA_torso.rotation.z = 0.02 * Math.sin(t * 0.9);
  zA_torso.rotation.y = Math.sin(t * 0.7) * 0.06;
  // Cabeça segue o mouse (look.x/y já suavizados por updateCommon)
  zA_head.rotation.y = look.x * 0.5;
  zA_head.rotation.x = -look.y * 0.25 + (ls ? 0.12 : 0);
  // Piscar: a escala vertical dos olhos segue `open` (updateCommon)
  const _abrir = Math.max(0.1, (typeof open !== "undefined" ? open : 1));
  zA_eyeL.scale.y = _abrir; zA_eyeR.scale.y = _abrir;
  zA_eyeL.material.emissiveIntensity = th ? 2.2 : 1.4;
  zA_eyeR.material.emissiveIntensity = th ? 2.2 : 1.4;
  zA_eyeLight.intensity = 0.8 + _abrir * 0.6;
  // Braço direito levanta o raio (mais forte falando / pensando)
  const _amp = sp ? 0.35 : (th ? 0.25 : 0.12);
  zA_shR.rotation.z = -1.05 + Math.sin(t * 1.6) * _amp;
  zA_shR.rotation.x = -0.25 + Math.sin(t * 1.1) * 0.08;
  zA_elR.rotation.z = -0.35 + Math.sin(t * 2.2) * 0.12;
  // Braço esquerdo balança livre
  zA_shL.rotation.z = 0.55 + Math.sin(t * 1.3) * 0.1;
  zA_elL.rotation.z = 0.25 + Math.sin(t * 1.3 + 1) * 0.08;
  // Pernas: passo leve / agachamento suave com a respiração
  zA_hips.position.y = -0.1 + Math.sin(t * 1.8) * 0.03;
  zA_legL.rotation.x = Math.sin(t * 1.8) * 0.08;
  zA_legR.rotation.x = -Math.sin(t * 1.8) * 0.08;
  // Raio pisca (mais forte pensando / falando)
  const _flash = th ? (0.85 + 0.15 * Math.sin(t * 9)) : sp ? (0.7 + 0.3 * Math.abs(Math.sin(t * 12))) : (0.55 + 0.25 * Math.sin(t * 5));
  zA_boltMat.opacity = Math.min(1, _flash);
  zA_boltLight.intensity = 1.2 + _flash * 1.6;
  zA_bolt.rotation.z = Math.sin(t * 6) * 0.08;
  const _esc = 1 + (sp ? 0.08 * Math.abs(Math.sin(t * 10)) : 0);
  zA_bolt.scale.set(_esc, _esc, _esc);
  // Águia bate as asas devagar
  const _asa = Math.sin(t * 2.2) * 0.55;
  zA_wingL.rotation.z = 0.35 + _asa;
  zA_wingR.rotation.z = -0.35 - _asa;
  // Nuvens derivam devagar
  zA_clouds.forEach(function (c) { c.position.x += c.userData.v * dt; if (c.position.x > 4) c.position.x = -4; });
  // Corpo inteiro gira levemente com o mouse
  zA_group.rotation.y = look.x * 0.2;
  camera.lookAt(0, 0.6, 0);
}

// Correção avatar 3D (trava no Streamlit): o loop rodava a 60fps para
// sempre, mesmo com a aba escondida, e cada rerun criava um novo
// contexto WebGL sem descartar o anterior. Agora: ~30fps, pausa com
// document.hidden / fora da tela (IntersectionObserver) e dispose
// no beforeunload.
let __zeusFrameId = 0, __zeusLastRender = 0, __zeusVisible = true;
if ("IntersectionObserver" in window) { try { new IntersectionObserver(function (es) { __zeusVisible = !!(es[0] && es[0].isIntersecting); }).observe(box); } catch (e) {} }
window.addEventListener("beforeunload", function () { try { cancelAnimationFrame(__zeusFrameId); } catch (e) {} try { if (renderer) renderer.dispose(); } catch (e) {} });
function frame(now) {
  __zeusFrameId = requestAnimationFrame(frame);
  if (document.hidden || !__zeusVisible) { last = now; return; }
  if (now - __zeusLastRender < 33) { return; }
  __zeusLastRender = now;
  const dt = Math.min(0.1, (now - last) / 1000); last = now; const t = (now - t0) / 1000;
  // View zeus_img: imagem animada só com CSS/JS leve. Não roda
  // Three.js aqui: sem renderer.render e sem updateZeus (o
  // zeusGroup pode nem existir) — o loop só retorna, barato.
  if (avatar === "zeus_img") { return; }
  updateCommon(now, dt, t);
  if (avatar === "zeus_animado") {
    if (!HAS3) return;
    trackPointer(W / 2 || 150, H * 0.4 || 150, 220);
    updateZeusAnimado(t, dt);
    renderer.render(scene, camera);
  } else if (avatar === "zeus") {
    if (!HAS3) return;
    trackPointer(W / 2 || 150, H * 0.4 || 150, 220);
    updateZeus(t, dt);
    renderer.render(scene, camera);
  } else if (avatar === "sphere") {
    if (!HAS3) return;
    const th = state === "thinking", sp = state === "speaking", ls = state === "listening";
    sphereGroup.rotation.y += th ? 0.04 : 0.005; sphereGroup.rotation.x += 0.002;
    const sc = 1 + (sp ? 0.04 * Math.sin(t * 12) : 0) + (ls ? pulse * 0.08 : 0); sphereGroup.scale.set(sc, sc, sc);
    rings.forEach(function (r) { r.mesh.rotation.z += r.sx * (th ? 6 : 1); r.mesh.rotation.x += r.sy * (th ? 6 : 1); });
    wireMaterial.opacity = 0.2 + Math.sin(t * (ls ? 8 : 3)) * 0.15 + (ls ? pulse * 0.3 : 0);
    pointLight1.intensity = 2 + Math.sin(t * 4); pointLight2.intensity = 2 + Math.cos(t * 4);
    particlesMesh.rotation.y = t * 0.05;
    startle = Math.max(0, startle - 0.025);
    if (ptr.active && performance.now() - ptr.last > 4000) ptr.active = false;
    col3.set(PAL[palIdx]);
    const bw3 = box.clientWidth || 300, bh3 = box.clientHeight || 300;
    const hov3 = ptr.active && Math.hypot(ptr.x - bw3 / 2, ptr.y - bh3 / 2) < Math.min(bw3, bh3) * 0.3;
    coreMesh.material.color.copy(col3);
    const cs = 0.9 + 0.1 * Math.sin(t * 3) + (sp ? 0.12 * Math.abs(Math.sin(t * 12)) : 0) + startle * 0.5 + (hov3 ? 0.1 : 0);
    coreMesh.scale.set(cs, cs, cs);
    glowShell.material.uniforms.c.value.copy(col3); glowShell.scale.setScalar(1 + (hov3 ? 0.04 : 0) + startle * 0.08);
    wireMaterial.color.copy(col3); arcMat.color.copy(col3); pointLight1.color.copy(col3);
    if ((frameN++ % 3) === 0) updateArcs();
    if (hov3) sphereGroup.rotation.y += 0.02;
    sats.forEach(function (s) { const a = t * s.sp + s.ph; s.m.position.set(Math.cos(a) * s.r, Math.sin(a) * Math.sin(s.inc) * s.r, Math.sin(a) * Math.cos(s.inc) * s.r); });
    if (ptr.active) { camera.position.x += ((ptr.x / bw3 - 0.5) * 2.4 - camera.position.x) * 0.06; camera.position.y += ((0.5 - ptr.y / bh3) * 1.6 - camera.position.y) * 0.06; }
    else { camera.position.x *= 0.95; camera.position.y *= 0.95; }
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
  } else {
    try {
      drawBg(t, dt);
      if (avatar === "eye") drawEye(t); else if (avatar === "robot") drawRobot(t); else drawZeusFace(t); // fallback: rosto, nunca robô
    } catch (err) {
      // Nunca travar no robô antigo nem no frame anterior: mostra o
      // erro no título e tenta de novo no próximo frame.
      try { document.getElementById("title").textContent = "[ ZEUS — ERRO ] " + (err && err.message ? err.message : String(err)); } catch (e2) {}
      try { if (typeof console !== "undefined" && console.error) console.error("[zeus-face]", err); } catch (e3) {}
    }
  }
}
// ---- View zeus_img: animação leve (só CSS/JS, sem Three.js) ----
// Tilt 3D no mouse (até ~8°), flash de raio a cada 2-4s e pausa
// quando a aba fica escondida. Não usa requestAnimationFrame.
(function () {
  var tilt = document.getElementById("zeus-img-tilt");
  var boxEl = document.getElementById("zeus-img-box");
  if (!tilt || !boxEl) return;
  var paused = false;
  function setPaused(p) { paused = p; boxEl.classList.toggle("paused", p); }
  document.addEventListener("visibilitychange", function () { setPaused(document.hidden); });
  setPaused(document.hidden);
  boxEl.addEventListener("mousemove", function (e) {
    if (paused || avatar !== "zeus_img") return;
    var r = boxEl.getBoundingClientRect();
    var rx = ((e.clientY - r.top) / r.height - 0.5) * -16;
    var ry = ((e.clientX - r.left) / r.width - 0.5) * 16;
    tilt.style.transform = "rotateX(" + rx.toFixed(2) + "deg) rotateY(" + ry.toFixed(2) + "deg)";
  });
  boxEl.addEventListener("mouseleave", function () { tilt.style.transform = ""; });
  function flash() {
    if (!paused && avatar === "zeus_img") {
      boxEl.classList.add("flash");
      setTimeout(function () { boxEl.classList.remove("flash"); }, 350);
    }
    setTimeout(flash, 2000 + Math.random() * 2000);
  }
  setTimeout(flash, 2000);
})();
requestAnimationFrame(frame);
</script>
</body>
</html>
"""

# Injeta a imagem do Zeus (base64) no HTML do componente principal.
AVATAR_HTML = AVATAR_HTML.replace("__ZEUS_IMG_B64__", ZF_ZEUS_IMG_B64)


# SEM @st.cache_resource aqui, de propósito: um componente declarado
# em cache devolvia o objeto declarado antigo mesmo quando o
# AVATAR_HTML mudava, e o Streamlit reutilizava o iframe antigo
# com o JS antigo (o rosto não aparecia, só o robô). Declarar
# toda vez garante que o HTML novo seja escrito e servido.
def _avatar_component(_html_hash: str):
    pasta = os.path.join(tempfile.gettempdir(), f"zeus_avatar_{_html_hash}")
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as f:
        f.write(AVATAR_HTML)
    return components.declare_component(f"zeus_avatar_{_html_hash}", path=pasta)


# 6 avatares no seletor, como era antigamente: o rosto que fala
# (padrão), a esfera 3D, os dois Zeus 3D, o olho e o robô. A imagem
# estática ("Zeus Mitológico (imagem)") NÃO volta: o Danilo
# rejeitou imagem parada.
AVATAR_MAP = {
    "Zeus Rosto Cyberpunk (fala)": "zeus_face",
    "Esfera 3D (Cyberpunk)": "sphere",
    "Zeus 3D (com raios)": "zeus",
    "Zeus Animado (personagem 3D)": "zeus_animado",
    "Olho Cibernético": "eye",
    "Robô Digital": "robot",
}


# Rótulos curtos dos botões rápidos de troca de avatar.
_ZF_ROTULOS_RAPIDOS = {
    "Zeus Rosto Cyberpunk (fala)": "Rosto",
    "Esfera 3D (Cyberpunk)": "Esfera",
    "Zeus 3D (com raios)": "Zeus 3D",
    "Zeus Animado (personagem 3D)": "Animado",
    "Olho Cibernético": "Olho",
    "Robô Digital": "Robô",
}


def _zf_trocar_avatar(nome):
    # Callback dos botões rápidos de avatar: o Streamlit roda o
    # callback ANTES da próxima execução do script, então definir
    # session_state["avatar_sel"] aqui é seguro — é o jeito certo
    # de trocar o valor de um widget por botão, e NÃO dispara o
    # StreamlitWidgetAlreadyInstantiatedError que os botões antigos
    # causavam (eles atribuíam DEPOIS do selectbox já criado no
    # mesmo run). O selectbox lê o novo valor no próximo run.
    st.session_state["avatar_sel"] = nome


# Avatar PADRÃO do topo: Zeus Rosto Cyberpunk (fala). O usuário
# pode trocar pelo selectbox na sidebar (session_state
# "avatar_sel"); sem escolha, cai neste padrão.
ZEUS_AVATAR_FIXO = "Zeus Rosto Cyberpunk (fala)"


def render_avatar_voice(avatar_key, silence_s, stt_engine, tts_engine, voz, tts_rate):
    # O hash do HTML vai na key do componente também: quando o
    # AVATAR_HTML mudar, o Streamlit cria uma INSTÂNCIA NOVA do
    # componente (iframe novo), em vez de reutilizar o iframe
    # antigo com o JS antigo e só mandar novos args para ele.
    _html_hash = hashlib.md5(AVATAR_HTML.encode("utf-8")).hexdigest()[:10]
    comp = _avatar_component(_html_hash)
    ev = comp(
        avatar=avatar_key,
        reply=st.session_state.get("avatar_reply"),
        reply_id=st.session_state.get("avatar_reply_id", 0),
        history=st.session_state.messages[-10:],
        silence_s=silence_s,
        stt_engine=stt_engine,
        tts_engine=tts_engine,
        tts_rate=tts_rate,
        audio_b64=st.session_state.get("avatar_audio"),
        audio_mime="audio/mpeg",
        transcript=st.session_state.get("avatar_transcript"),
        key=f"zeus_avatar_{_html_hash}",
        default=None,
    )
    if ev and ev.get("id") != st.session_state.get("last_event_id"):
        st.session_state.last_event_id = ev["id"]
        texto, resposta, veio_de_audio = ev.get("text"), "", bool(ev.get("audio"))
        if veio_de_audio:
            try:
                raw = base64.b64decode(ev["audio"])
            except Exception:
                raw = b""
            texto, erro = transcrever_audio(raw, ev.get("mime", ""))
            if erro:
                resposta, texto = f"⚠️ {erro}", None
            elif not texto:
                resposta = "⚠️ Não consegui entender. Pode repetir?"
        if texto:
            resposta = processar_prompt(texto)
        audio = None
        if texto and tts_engine == "edge" and not resposta.startswith(("❌", "⚠️")):
            mp3 = sintetizar(resposta, voz, tts_rate)
            audio = base64.b64encode(mp3).decode() if mp3 else None
        st.session_state.avatar_reply = resposta
        st.session_state.avatar_reply_id = ev["id"]
        st.session_state.avatar_audio = audio
        st.session_state.avatar_transcript = texto if veio_de_audio else ""
        st.rerun()


# ============================================================
# CAMADAS 1 E 2 MOVIDAS PARA CA DE PROPOSITO (2026-12-06):
# cofre B2 + memoria evolutiva (zf_b2_*_v2, zf_mem_ler,
# zf_mem_ensinar, zf_mem_contexto) PRECISAM existir no momento
# da chamada do chat (render_avatar_voice), porque os comandos
# do wrapper (zeus aprender / consolidar memoria / zeus rotina
# memoria) usam essas funcoes. Antes elas estavam no final do
# arquivo e o chat rodava antes de existirem -- "zeus aprender"
# falhava com NameError (zf_mem_ensinar is not defined). NAO
# MOVER este bloco para depois da chamada do chat.
# Efeito colateral conhecido e aceito: os guardas "if ... in
# globals()" do trecho do trader (que testam _zf_b2_s3_resiliente
# / zf_b2_get_v2 / zf_b2_put_v2) passam a disparar e definir
# _zf_b2_cliente / _zf_b2_get / zf_b2_salvar -- o salvar/ler do
# trader no B2, que antes era um no-op silencioso, passa a
# funcionar como o codigo pretendia (tudo com try/except e
# mensagem de erro amigavel).
# ============================================================

# CAMADA 1 - COFRE B2 RESILIENTE (S3 + FALLBACK NATIVO SEM QUEBRAR)
# MOVIDO para antes do wrapper processar_prompt (antes ficava no final do app.py).
# ==============================================================================
import html as _zf_html
import urllib.error as _zf_uerr
import urllib.parse as _zf_uparse
import urllib.request as _zf_ureq
from difflib import SequenceMatcher as _zf_SeqMatcher

_ZF_PROTEGIDOS = {"banco/zeus_chat.db", "autonomo/diario.json", "memoria/fatos.json"}


def _zf_secret_limpo(chave: str, padrao: str = "") -> str:
    try:
        sec = st.secrets
        val = sec.get(chave)
        if not val:
            for _, bloco in sec.items():
                if hasattr(bloco, "get"):
                    val = bloco.get(chave)
                    if val:
                        break
        if val:
            v = re.sub(r"\s+", "", str(val)).strip("\"'")
            return "" if v.lower().startswith(("cole", "sua_chave", "seu_", "your_")) else v
    except Exception:
        pass
    v = re.sub(r"\s+", "", str(os.environ.get(chave) or padrao)).strip("\"'")
    return "" if v.lower().startswith(("cole", "sua_chave", "seu_", "your_")) else v


def _zf_detalhe_erro_b2(e: Exception) -> str:
    resp = getattr(e, "response", None) or {}
    err = resp.get("Error") or {}
    base = f"{type(e).__name__}: {e}"
    if err.get("Code"):
        base += f" [{err.get('Code')}]"
    return base[:300]


def _zf_b2_nao_encontrado(e: Exception) -> bool:
    resp = getattr(e, "response", None) or {}
    cod = (resp.get("Error") or {}).get("Code", "")
    status = (resp.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    if cod == "NoSuchBucket":
        return False
    return cod in ("NoSuchKey", "404", "NotFound") or status == 404 or type(e).__name__ == "FileNotPresent"


@st.cache_resource
def _zf_b2_s3_resiliente(endpoint: str, key_id: str, app_key: str):
    import boto3
    from botocore.config import Config
    m = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
    base = dict(
        signature_version="s3v4",
        connect_timeout=10,
        read_timeout=25,
        retries={"max_attempts": 2, "mode": "standard"},
    )
    try:
        cfg = Config(
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            **base,
        )
    except TypeError:
        cfg = Config(**base)
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=key_id,
        aws_secret_access_key=app_key,
        region_name=m.group(1) if m else None,
        config=cfg,
    )


def _zf_b2_exec(fn_s3):
    endpoint = _zf_secret_limpo("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
    if endpoint and not endpoint.startswith("http"):
        endpoint = "https://" + endpoint
    bucket = _zf_secret_limpo("B2_BUCKET")
    key_id = _zf_secret_limpo("B2_KEY_ID")
    app_key = _zf_secret_limpo("B2_APP_KEY")
    if not (bucket and key_id and app_key):
        raise RuntimeError("Cofre B2 sem credenciais nos Secrets (B2_BUCKET, B2_KEY_ID, B2_APP_KEY).")
    try:
        return fn_s3(_zf_b2_s3_resiliente(endpoint, key_id, app_key), bucket)
    except Exception as e:
        if _zf_b2_nao_encontrado(e):
            raise FileNotFoundError("Arquivo nao encontrado no cofre B2.") from e
        raise RuntimeError(_zf_detalhe_erro_b2(e)) from e


def zf_b2_put_v2(chave: str, dados: bytes | str, ctype: str = "application/octet-stream"):
    body = dados.encode("utf-8") if isinstance(dados, str) else dados
    _zf_b2_exec(lambda s3, b: s3.put_object(Bucket=b, Key=chave, Body=body, ContentType=ctype))
    return True, f"Salvo no B2: {chave}"


def zf_b2_get_v2(chave: str) -> bytes:
    return _zf_b2_exec(lambda s3, b: s3.get_object(Bucket=b, Key=chave)["Body"].read())


def zf_b2_list_v2(prefixo: str = "", limite: int = 40) -> list[tuple[str, int]]:
    def _s3(c, b):
        r = c.list_objects_v2(Bucket=b, Prefix=prefixo, MaxKeys=limite)
        return [(o["Key"], o.get("Size", 0)) for o in r.get("Contents", [])]
    return _zf_b2_exec(_s3)


def zf_b2_delete_v2(chave: str) -> tuple[bool, str]:
    if chave in _ZF_PROTEGIDOS:
        return False, f"Arquivo protegido: {chave}"
    def _s3(c, b):
        c.head_object(Bucket=b, Key=chave)
        c.delete_object(Bucket=b, Key=chave)
    _zf_b2_exec(_s3)
    return True, f"Apagado do B2: {chave}"
# ==============================================================================
# CAMADA 2 - MEMORIA EVOLUTIVA NO B2 (COM CACHE SEGURO E SEM SOBRESCRITA CEGA)
# Fica logo abaixo da Camada 1, como antes.
# ==============================================================================
_ZF_MEM_KEY = "memoria/fatos.json"


def _zf_norm_txt(txt: str) -> str:
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def zf_mem_ler(forcar: bool = False) -> list[dict]:
    cache = st.session_state.get("_zf_mem_cache")
    if cache and not forcar and (time.time() - cache["ts"] < 120):
        return cache["fatos"]
    try:
        raw = zf_b2_get_v2(_ZF_MEM_KEY)
        fatos = json.loads(raw.decode("utf-8"))
    except FileNotFoundError:
        fatos = []
    except Exception:
        return (cache or {}).get("fatos", [])
    st.session_state["_zf_mem_cache"] = {"ts": time.time(), "fatos": fatos}
    return fatos


def zf_mem_ensinar(pergunta: str, resposta: str) -> str:
    try:
        fatos = json.loads(zf_b2_get_v2(_ZF_MEM_KEY).decode("utf-8"))
    except FileNotFoundError:
        fatos = []
    except Exception as e:
        return f"Nao consegui ler a memoria (nao sobrescrevi): {_zf_detalhe_erro_b2(e)}"
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fatos.append({"p": pergunta.strip(), "r": resposta.strip(), "ts": ts})
    fatos = fatos[-500:]
    try:
        zf_b2_put_v2(_ZF_MEM_KEY, json.dumps(fatos, ensure_ascii=False, indent=1), "application/json; charset=utf-8")
    except Exception as e:
        return f"Nao consegui gravar a memoria: {_zf_detalhe_erro_b2(e)}"
    st.session_state["_zf_mem_cache"] = {"ts": time.time(), "fatos": fatos}
    return f"Aprendido e guardado no cofre B2 ({len(fatos)} fatos na memoria)."


def _zf_mem_sim(a: str, b: str) -> float:
    stop = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "um", "uma", "que", "eh", "me", "se", "no", "na"}
    wa = " ".join(w for w in _zf_norm_txt(a).split() if w not in stop)
    wb = " ".join(w for w in _zf_norm_txt(b).split() if w not in stop)
    ta, tb = set(wa.split()), set(wb.split())
    if not ta or not tb:
        return 0.0
    return 0.5 * len(ta & tb) / len(ta | tb) + 0.5 * _zf_SeqMatcher(None, wa, wb).ratio()


def zf_mem_contexto(pergunta: str, n: int = 4) -> str:
    fatos = zf_mem_ler()
    if not fatos:
        return ""
    pontuados = sorted(((_zf_mem_sim(pergunta, f.get("p", "")), f) for f in fatos), key=lambda x: x[0], reverse=True)
    uteis = [f for s, f in pontuados[:n] if s >= 0.2]
    uteis += [f for f in fatos[-2:] if f not in uteis]
    if not uteis:
        return ""
    linhas = ["[MEMORIA ENSINADA PELO CRIADOR - PRIORIZAR]"]
    for f in uteis[: n + 2]:
        linhas.append(f"- {f['p']}" + (f" => {f['r']}" if f.get("r") != f.get("p") else ""))
    return "\n".join(linhas)

# ============================================================
# processar_prompt (wrapper com os comandos) -- DEFINIDO AQUI
# DE PROPOSITO, ANTES DA CHAMADA DO CHAT (render_avatar_voice).
# Por que: o Python resolve o nome global `processar_prompt` no
# momento da CHAMADA. O chat (render_avatar_voice, chamado no
# fluxo principal logo abaixo) executava ANTES da definicao
# deste wrapper, que ficava la embaixo no arquivo -- entao o
# chat sempre usava o processar_prompt ORIGINAL do zeus_acoes
# e nenhum comando disparava (zeus ajuda / zeus resumo / zeus
# versao simples / zeus aprender / zeus estudar / aprenda:):
# tudo caia na busca da web. Definindo o wrapper AQUI, o chat
# ja enxerga os comandos. Nada muda para o Telegram (que passa
# processar_prompt depois, no fim do arquivo) nem para os
# wrappers trader/v3 (que envolvem o processar_prompt que
# encontrarem em globals()). NAO MOVER este bloco para depois
# da chamada do chat.
# ============================================================


_processar_prompt_original = processar_prompt


def processar_prompt(prompt):
    """Substitui a versão original: primeiro verifica se é um comando de
    ação reconhecido; se não for, cai no comportamento normal de chat."""
    # --- Acessibilidade: NÃO dependem do autoaprendizado ---
    # Estes três comandos só usam os helpers _zf_acess_* (que já avisam
    # se a pasta agentes/ faltar). Antes eles estavam dentro do bloco
    # `if ZEUS_AUTO_OK:`, e como o import de auto_aprendizado falhava
    # silenciosamente no Streamlit Cloud, o bloco inteiro ficava morto:
    # "zeus ajuda" / "zeus resumo" / "zeus versao simples" caíam na
    # busca da web em vez de responder o comando.
    _m_resumo = re.match(r"(?i)^(?:zeus[,:]?\s*)?resumo\s+(.+)$", (prompt or "").strip())
    if _m_resumo and _m_resumo.group(1).strip():
        sid = st.session_state.session_id
        resposta = _zf_acess_resumo(_m_resumo.group(1).strip())
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "📝 Resumo gerado"
        return resposta
    _txt_acess = (prompt or "").strip().lower()
    if _txt_acess in ("zeus versao simples", "zeus versão simples", "versao simples", "versão simples"):
        sid = st.session_state.session_id
        _ultima = ""
        for _m in reversed(st.session_state.messages or []):
            if _m.get("role") == "assistant" and (_m.get("content") or "").strip():
                _ultima = _m["content"]
                break
        if not _ultima:
            resposta = "Ainda não há uma resposta para simplificar. Pergunte algo ao Zeus primeiro."
        else:
            resposta = _zf_acess_simples(_ultima)
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "📝 Versão simples gerada"
        return resposta
    if _txt_acess in ("zeus ajuda", "ajuda", "zeus comandos", "comandos"):
        sid = st.session_state.session_id
        resposta = _zf_acess_ajuda()
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "📝 Ajuda mostrada"
        return resposta
    # --- Dark web: SÓ quando o Danilo pede, com o prefixo "zeus" ---
    # O prefixo e obrigatorio aqui (diferente dos outros comandos):
    # busca e abertura de .onion sao sensiveis e nunca disparam
    # por acidente em conversa normal. O ramo "abrir" vem antes
    # do ramo de busca porque ele e mais especifico.
    _m_dw_abrir = re.match(r"(?i)^zeus[,:]?\s+darkweb\s+abrir\s*(.*)$", (prompt or "").strip())
    if _m_dw_abrir:
        sid = st.session_state.session_id
        _dest = _m_dw_abrir.group(1).strip()
        if _dest:
            resposta = _zf_darkweb_abrir(_dest)
        else:
            resposta = ("Para abrir uma página .onion, use: `zeus darkweb abrir <número do resultado ou URL .onion>`.\n"
                        "Busque primeiro com `zeus darkweb <termo>` para ver os resultados numerados.")
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🕸️ Página .onion aberta"
        return resposta
    _m_dw = re.match(r"(?i)^zeus[,:]?\s+darkweb\s+(.+)$", (prompt or "").strip())
    if _m_dw and _m_dw.group(1).strip():
        sid = st.session_state.session_id
        resposta = _zf_darkweb_buscar(_m_dw.group(1).strip())
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🕸️ Busca na dark web"
        return resposta
    # --- Autoaprendizado: atalho manual e modo estudo (só estes dois dependem do flag) ---
    if ZEUS_AUTO_OK:
        _manual = None
        try:
            _manual = processar_aprenda_manual(prompt)
        except Exception:
            _manual = None
        if _manual is not None:
            sid = st.session_state.session_id
            if _manual.get("aprendido"):
                resposta = f"✅ Aprendido e guardado no B2: {_manual['item']['pergunta_chave']} => {_manual['item']['conhecimento']}"
            else:
                resposta = f"❌ Não aprendi: {_manual.get('motivo', '')}"
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🧠 Aprendido manualmente"
            return resposta
        _m_estudo = re.match(r"(?i)^(?:zeus[,:]?\s*)?estudar\s+(.+)$", (prompt or "").strip())
        if _m_estudo and _m_estudo.group(1).strip():
            sid = st.session_state.session_id
            resposta = _zf_auto_estudar(_m_estudo.group(1).strip())
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🧠 Ciclo de evolução executado"
            return resposta
        _m_evoluir = re.match(r"(?i)^(?:zeus[,:]?\s*)?evoluir\s+(.+)$", (prompt or "").strip())
        if _m_evoluir and _m_evoluir.group(1).strip():
            sid = st.session_state.session_id
            resposta = _zf_agentes_evoluir(_m_evoluir.group(1).strip())
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🤖 Proposta de evolução preparada"
            return resposta
        _txt_evo = (prompt or "").strip().lower()
        if _txt_evo in ("zeus propostas", "propostas", "listar propostas"):
            sid = st.session_state.session_id
            resposta = _zf_agentes_propostas()
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🤖 Propostas listadas"
            return resposta
    # --- Comandos de aprendizado por memória (não passam pela LLM normal) ---
    _txt_mem = (prompt or "").strip().lower()
    if _txt_mem in ("zeus aprender", "aprender memoria", "memória aprender",
                    "memoria aprender", "zeus aprender memoria"):
        sid = st.session_state.session_id
        resposta = _zf_memoria_aprender(sid)
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        if resposta.startswith("✅"):
            st.session_state.last_info = "🧠 Aprendizado por memória executado"
        else:
            st.session_state.last_info = "❌ Aprendizado por memória falhou"
        return resposta
    if _txt_mem in ("zeus consolidar memoria", "consolidar memoria",
                    "memória consolidar", "memoria consolidar",
                    "zeus consolidar memória"):
        sid = st.session_state.session_id
        resposta = _zf_memoria_consolidar()
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        if resposta.startswith("✅"):
            st.session_state.last_info = "🧠 Memória consolidada"
        else:
            st.session_state.last_info = "❌ Consolidação da memória falhou"
        return resposta
    if _txt_mem in ("zeus rotina memoria", "rotina memoria",
                    "rotina memória", "aprendizado autonomo",
                    "aprendizado autônomo", "zeus rotina memória"):
        sid = st.session_state.session_id
        resposta = _zf_memoria_rotina()
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        if resposta.startswith("✅"):
            st.session_state.last_info = "🧠 Rotina de aprendizado executada"
        else:
            st.session_state.last_info = "❌ Rotina de aprendizado falhou"
        return resposta

    # --- Linguagem natural: DEPOIS de todos os ramos exatos, ANTES do
    # interceptador autonomo e do fallback. So dispara com intencao
    # explicita; em duvida, _zf_nl_responder devolve (None, None) e o
    # fluxo segue normal. NAO MOVER para depois da chamada do chat.
    _nl_resposta, _nl_info = _zf_nl_responder(prompt)
    if _nl_resposta is not None:
        sid = st.session_state.session_id
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": _nl_resposta})
        add_message(sid, "assistant", _nl_resposta)
        st.session_state.last_info = _nl_info
        return _nl_resposta

    # O interceptador autonomo e definido mais abaixo no arquivo
    # (usa funcoes definidas depois do trecho do chat). Quando o
    # chat chama este wrapper, ele ainda nao existe -- resolve por
    # lazy lookup: se nao existir ainda, o comando cai no
    # processar_prompt original (que ja trata telegram/email e
    # aprenda:). No Telegram, que roda depois, ele ja existe e
    # funciona normalmente.
    _fn_auto = globals().get("interceptar_comando_autonomo")
    if callable(_fn_auto):
        tratado, resposta = _fn_auto(prompt)
    else:
        tratado, resposta = False, ""
    if tratado:
        sid = st.session_state.session_id
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "⚡ Comando autônomo executado"
        return resposta
    resposta = _processar_prompt_original(prompt)
    # --- Autoaprendizado: aprende com a resposta em segundo plano, sem travar o chat ---
    try:
        _zf_auto_aprender(prompt, resposta, fonte_llm=str(st.session_state.get("model_sel", "groq")))
    except Exception:
        pass
    # --- Aprendizado automático, a cada 5 mensagens, sem nunca quebrar o chat ---
    try:
        _cont = int(st.session_state.get("_zf_memoria_contador", 0)) + 1
        st.session_state["_zf_memoria_contador"] = _cont
        if _cont % 5 == 0:
            _zf_memoria_aprender(st.session_state.session_id)
    except Exception:
        pass
    resposta = _zf_acess_formatar(resposta)
    return resposta


# ============================================================
# APP PRINCIPAL
# ============================================================
init_db()
if "session_id" not in st.session_state:
    st.session_state.session_id = "zeus_master"
if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.header("⚙️ Configuração")
    theme_name = st.selectbox("🎨 Interface", list(THEMES.keys()), index=0, key="zeus_theme_selector_main")
    # CORREÇÃO DO ERRO StreamlitWidgetAlreadyInstantiatedError:
    # os botõezinhos antigos atribuíam st.session_state["avatar_sel"]
    # DEPOIS que o selectbox já tinha sido criado no mesmo run, e
    # o Streamlit proíbe isso — o app quebrava inteiro. Os botões
    # rápidos voltaram do JEITO SEGURO: cada um usa on_click com
    # callback (_zf_trocar_avatar), que roda ANTES da próxima
    # execução — nunca há atribuição de session_state["avatar_sel"]
    # no fluxo principal depois do selectbox criado. E se a sessão
    # guardou uma opção antiga que não existe mais (ex.: a view
    # que o Danilo tinha selecionada), reseta para o rosto ANTES
    # de criar o widget — atribuir antes é permitido.
    if st.session_state.get("avatar_sel") not in AVATAR_MAP:
        st.session_state["avatar_sel"] = ZEUS_AVATAR_FIXO
    avatar_type = st.selectbox("🤖 Avatar do Zeus", list(AVATAR_MAP.keys()), index=0, key="avatar_sel")
    # Botões rápidos de troca de avatar (seguros: on_click).
    st.caption("Troca rápida:")
    _zf_cols = st.columns(3)
    for _i, _nome_opcao in enumerate(AVATAR_MAP.keys()):
        with _zf_cols[_i % 3]:
            st.button(
                _ZF_ROTULOS_RAPIDOS[_nome_opcao],
                key=f"view_rapida_{AVATAR_MAP[_nome_opcao]}",
                on_click=_zf_trocar_avatar,
                args=(_nome_opcao,),
                disabled=(_nome_opcao == avatar_type),
                use_container_width=True,
            )
    model_choice = st.selectbox("🧠 Modelo LLM", PROVIDERS, index=0, key="model_sel")
    st.subheader("🎙️ Voz")
    stt_label = st.selectbox("👂 Reconhecimento", ["Whisper (Groq) — melhor no celular", "Navegador — mais rápido, menos preciso"], key="stt_sel")
    tts_label = st.selectbox("🔊 Motor de voz", ["Neural (Edge) — voz natural", "Navegador — voz do aparelho"], key="tts_sel")
    _vozes = listar_vozes_edge()
    voz_nome = st.selectbox("🗣️ Voz do Zeus", list(_vozes.keys()), key="voz_sel")
    tts_rate = st.slider("⚡ Velocidade da fala", 0.8, 1.5, 1.0, 0.05, key="rate_sel")
    silence_s = st.slider("⏱️ Silêncio para enviar (s)", 1, 10, 2, key="silence_sel")
    stt_key = "whisper" if stt_label.startswith("Whisper") else "browser"
    tts_key = "edge" if tts_label.startswith("Neural") else "browser"
    voz_edge = _vozes[voz_nome]
    grupo_voz = st.selectbox("🌍 Mais vozes", ["Só português (padrão)", "Multilíngues (falam português)", "Todas as vozes (outros idiomas)"], key="grupo_voz")
    if grupo_voz != "Só português (padrão)":
        _todas = listar_todas_vozes_edge()
        _filtro = ({k_: v_ for k_, v_ in _todas.items() if "Multilingual" in v_} if grupo_voz.startswith("Multi") else _todas)
        if _filtro:
            _nome_extra = st.selectbox("🗣️ Escolha a voz", list(_filtro.keys()), key="voz_extra_sel")
            voz_edge = _filtro[_nome_extra]
    _tom = st.slider("🎚️ Tom da voz (Hz)", -50, 50, 0, 5, key="tom_sel")
    _vol = st.slider("🔉 Volume da voz (%)", -50, 50, 0, 5, key="vol_sel")
    PITCH_ATUAL = f"{_tom:+d}Hz"
    VOLUME_ATUAL = f"{_vol:+d}%"
    if st.button("🔊 Testar voz"):
        _mp3 = sintetizar("Olá, eu sou o Zeus. Como posso ajudar?", voz_edge, tts_rate)
        if _mp3:
            st.audio(_mp3, format="audio/mp3")
        else:
            st.warning("Não consegui gerar a voz neural: " + st.session_state.get("tts_erro", "erro desconhecido"))
    if st.button("🗑️ Limpar conversa"):
        st.session_state.messages = []
        st.session_state.avatar_reply = None
        st.rerun()

    st.divider()
    st.subheader("🧠 Memória (aprendizado)")
    if not ZEUS_MEMORIA_OK:
        st.caption("Aprendizado por memória indisponível: zeus_memoria_treino.py não está ao lado do app.py.")
    else:
        if st.button("📚 Aprender desta conversa", key="btn_mem_aprender"):
            with st.spinner("Aprendendo com a conversa..."):
                _res_mem = _zf_memoria_aprender(st.session_state.session_id)
            if _res_mem.startswith("❌"):
                st.error(_res_mem)
            else:
                st.success(_res_mem)
        if st.button("🧹 Consolidar memória", key="btn_mem_consolidar"):
            with st.spinner("Consolidando a memória..."):
                _res_mem = _zf_memoria_consolidar()
            if _res_mem.startswith("❌"):
                st.error(_res_mem)
            else:
                st.success(_res_mem)

    st.divider()
    st.subheader("🌐 Internet")
    st.selectbox("Busca na web", ["Automática", "Sempre", "Desligada"], key="web_mode")
    st.divider()
    render_camera_sidebar()

    st.divider()
    render_visao_gerar_sidebar()

    st.divider()
    if st.button("🧪 Testar chaves", key="btn_test_keys"):
        st.session_state.teste_chaves = testar_chaves()
    for _l in st.session_state.get("teste_chaves", []):
        st.write(_l)
    st.subheader("🔑 Status das Chaves")
    for k in KEYS.values():
        st.write(("✅ " if _secret(k) else "❌ ") + k)
    if st.session_state.get("last_info"):
        st.caption(st.session_state.last_info)

inject_theme(theme_name)
st.title("⚡ ZEUS // CYBER-CORE")
# REGRA ANTI-TRAVA: nunca rodar os dois avatares 3D juntos. Se o
# painel 3D estiver ativo (ligado pelo checkbox na sessão anterior),
# o componente principal fica no modo esfera leve, mesmo que o
# usuário tenha escolhido o Zeus 3D na sidebar.
# Avatar do topo: escolha do usuário na sidebar (session_state)
# ou, sem escolha, o rosto padrão (ZEUS_AVATAR_FIXO).
_nome_avatar_topo = st.session_state.get("avatar_sel", ZEUS_AVATAR_FIXO)
if _nome_avatar_topo not in AVATAR_MAP:
    _nome_avatar_topo = ZEUS_AVATAR_FIXO
_avatar_principal = AVATAR_MAP[_nome_avatar_topo]
if st.session_state.get("zf_painel_3d_ativo", False) and _avatar_principal == "zeus":
    _avatar_principal = "sphere"
    st.caption("Avatar 3D do painel ativo: o avatar principal ficou na esfera leve para não travar o app.")
render_avatar_voice(_avatar_principal, silence_s, stt_key, tts_key, voz_edge, tts_rate)
render_pipeline_ui()
render_estudio_ui()
render_evolucao_ui()

with st.expander("📜 Histórico da conversa"):
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
          
# ============================================================
# ZEUS FINAL - NUCLEO CONSOLIDADO UNICO
# (substitui TODOS os blocos "BLOCO SUPLEMENTAR ZEUS" anteriores:
#  3.5, 3.9, 4.1, 4.2, 4.3, 4.4 - apague-os do app.py e cole so este)
# Database no GitHub agora aponta para a pasta exclusiva: zilsy/
# ============================================================
import base64 as _b64_zf
import requests as _req_zf
import re as _re_zf
import ast as _ast_zf
import inspect as _insp_zf

try:
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth
except ImportError:
    spotipy = None

_firestore_zf = None
_firebase_admin_zf = None
_cred_zf = None
_db_firestore_zf = None
try:
    from google.cloud import firestore as _firestore_zf
    import firebase_admin as _firebase_admin_zf
    from firebase_admin import credentials as _cred_zf, firestore as _db_firestore_zf
except ImportError:
    pass

_ZF_PASTA_RAIZ = "zilsy"
_ZF_PASTA_MODULOS = _ZF_PASTA_RAIZ + "/modulos"


# ------------------------------------------------------------
# 1. GITHUB COMO DATABASE (pasta zilsy/)
# ------------------------------------------------------------
def zf_salvar_codigo_github(caminho_arquivo: str, codigo_conteudo: str, mensagem: str = "Zeus: atualizacao"):
    token = st.secrets.get("GITHUB_API_KEY") or st.secrets.get("GITHUB_TOKEN")
    user = st.secrets.get("GITHUB_USER")
    repo = st.secrets.get("GITHUB_REPO")
    if not (token and user and repo):
        return {"status": "erro", "mensagem": "Faltam chaves do GitHub nos Secrets."}

    url = f"https://api.github.com/repos/{user}/{repo}/contents/{caminho_arquivo}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    try:
        resp_get = _req_zf.get(url, headers=headers, timeout=20)
        sha = resp_get.json().get("sha") if resp_get.status_code == 200 else None
        payload = {"message": mensagem, "content": _b64_zf.b64encode(codigo_conteudo.encode("utf-8")).decode("utf-8")}
        if sha:
            payload["sha"] = sha
        resp_put = _req_zf.put(url, headers=headers, json=payload, timeout=20)
        if resp_put.status_code in (200, 201):
            return {"status": "sucesso", "mensagem": f"Database GitHub atualizado em {caminho_arquivo}.",
                    "url": resp_put.json().get("content", {}).get("html_url", "")}
        try:
            detalhe = resp_put.json().get("message", "Erro na API do GitHub.")
        except Exception:
            detalhe = resp_put.text[:150]
        return {"status": "erro", "mensagem": f"Erro GitHub ({resp_put.status_code}): {detalhe}"}
    except Exception as e:
        return {"status": "erro", "mensagem": f"Erro de conexao: {str(e)[:150]}"}


def zf_listar_memoria_github(pasta: str = None):
    pasta = pasta or _ZF_PASTA_MODULOS
    token = st.secrets.get("GITHUB_API_KEY") or st.secrets.get("GITHUB_TOKEN")
    user = st.secrets.get("GITHUB_USER")
    repo = st.secrets.get("GITHUB_REPO")
    if not (token and user and repo):
        return []
    url = f"https://api.github.com/repos/{user}/{repo}/contents/{pasta}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    try:
        resp = _req_zf.get(url, headers=headers, timeout=15)
        if resp.status_code == 200:
            itens = resp.json()
            if isinstance(itens, list):
                return [item["path"] for item in itens if item.get("type") == "file"]
    except Exception:
        pass
    return []


def zf_ler_arquivo_github(caminho_arquivo: str):
    token = st.secrets.get("GITHUB_API_KEY") or st.secrets.get("GITHUB_TOKEN")
    user = st.secrets.get("GITHUB_USER")
    repo = st.secrets.get("GITHUB_REPO")
    if not (token and user and repo):
        return None
    url = f"https://api.github.com/repos/{user}/{repo}/contents/{caminho_arquivo}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    try:
        resp = _req_zf.get(url, headers=headers, timeout=15)
        if resp.status_code == 200:
            dados = resp.json()
            if "content" in dados:
                return _b64_zf.b64decode(dados["content"]).decode("utf-8")
    except Exception:
        pass
    return None


def _zf_sanitizar_pasta(caminho: str, default: str = None) -> str:
    default = default or _ZF_PASTA_MODULOS
    partes = [p for p in caminho.strip().strip("/").split("/") if p not in ("", ".", "..")]
    return "/".join(partes) or default


def zf_salvar_firestore(colecao: str, doc_id: str, dados: dict):
    if not (_firebase_admin_zf and _db_firestore_zf and _cred_zf):
        return False, "Modulo Firebase nao disponivel."
    try:
        if not _firebase_admin_zf._apps:
            if "FIREBASE_CREDENTIALS" in st.secrets:
                import json
                cred_dict = json.loads(st.secrets["FIREBASE_CREDENTIALS"])
                cred = _cred_zf.Certificate(cred_dict)
                _firebase_admin_zf.initialize_app(cred)
            else:
                return False, "Credenciais do Firebase ausentes nos Secrets."
        db = _db_firestore_zf.client()
        db.collection(colecao).document(doc_id).set(dados, merge=True)
        return True, "Dados salvos no Firestore com sucesso."
    except Exception as e:
        return False, f"Firestore: {str(e)[:120]}"


# ------------------------------------------------------------
# 2. ENSEMBLE DE APRENDIZADO (multiplas IAs se revisam)
# ------------------------------------------------------------
_ZF_EXTENSOES = {"python": "py", "javascript": "js", "cpp": "cpp", "c++": "cpp", "java": "java"}


def _zf_extrair_codigo(texto: str) -> str:
    m = _re_zf.search(r"```(?:[a-zA-Z+]*)?\s*\n(.*?)```", texto, _re_zf.S)
    return (m.group(1) if m else texto).strip()


def _zf_executar_python(codigo: str):
    try:
        _ast_zf.parse(codigo)
    except SyntaxError as e:
        return False, f"Erro de sintaxe na linha {e.lineno}: {e.msg}"

    namespace = {"__builtins__": __builtins__}
    try:
        exec(codigo, namespace)
    except Exception as e:
        return False, f"Erro no carregamento: {str(e)[:150]}"

    funcoes = [v for k, v in namespace.items() if callable(v) and not k.startswith("_") and _insp_zf.isfunction(v)]
    if not funcoes:
        return True, "Codigo compilado e estruturado com sucesso."

    alvo = funcoes[0]
    try:
        params = _insp_zf.signature(alvo).parameters
        if params:
            return True, f"Funcao {alvo.__name__} validada (requer parametros: {chr(44).join(params)})."
        resultado = alvo()
        return True, f"Execucao bem-sucedida! Retorno: {resultado}"
    except Exception as e:
        return False, f"Erro ao executar a funcao: {str(e)[:150]}"


def _zf_chamar_ia(prompt: str, sistema: str, preferir: str = None):
    fn_prioridade = globals().get("gerar_com_prioridade_claude")
    if fn_prioridade and not preferir:
        return fn_prioridade(sistema, prompt, max_tokens=2000)
    fn_llm = globals().get("get_llm_response")
    if fn_llm and "session_id" in st.session_state:
        provedor = preferir or st.session_state.get("model_sel", "groq")
        ok, texto, prov, _erros = fn_llm(st.session_state.session_id, prompt, provedor, system=sistema, use_history=False)
        return (texto, prov) if ok else (None, None)
    return None, None


def zf_aprender_ensemble(instrucao: str, linguagem: str = "python") -> str:
    linguagem = linguagem.lower().strip()
    ext = _ZF_EXTENSOES.get(linguagem, "txt")

    sys_gerar = (
        f"Voce e um engenheiro senior em {linguagem}. Escreva codigo funcional, limpo e comentado "
        f"em {linguagem} puro que implemente exatamente o pedido. Responda APENAS com o codigo, sem explicacoes."
    )
    texto1, prov1 = _zf_chamar_ia("Pedido: " + instrucao, sys_gerar)
    if not texto1:
        return "Nenhuma IA disponivel gerou o codigo inicial."
    codigo_v1 = _zf_extrair_codigo(texto1)

    provedores_disp = globals().get("PROVIDERS", [])
    segundo_provedor = next((p for p in provedores_disp if p != prov1), None)

    sys_revisar = (
        f"Voce e um revisor de codigo senior em {linguagem}. Receba um codigo e melhore-o: "
        "corrija bugs, otimize e deixe mais claro, mantendo a mesma funcionalidade. "
        "Responda APENAS com o codigo final melhorado, sem explicacoes."
    )
    texto2, prov2 = _zf_chamar_ia("Codigo para revisar e melhorar:\n\n" + codigo_v1, sys_revisar, preferir=segundo_provedor)
    codigo_final = _zf_extrair_codigo(texto2) if texto2 else codigo_v1
    prov_revisor = prov2 if texto2 else None

    slug = "".join(c if c.isalnum() else "_" for c in instrucao[:25]).lower().strip("_") or "modulo"
    caminho = f"{_ZF_PASTA_MODULOS}/modulo_{slug}.{ext}"
    res_save = zf_salvar_codigo_github(caminho, codigo_final, f"Zeus ensemble ({linguagem}): {instrucao[:40]}")

    linhas_resp = []
    if linguagem == "python":
        ok_exec, msg_exec = _zf_executar_python(codigo_final)
        linhas_resp.append(("Execucao: " + msg_exec) if ok_exec else ("Aviso na execucao: " + msg_exec))
    else:
        linhas_resp.append(f"Codigo em {linguagem} gerado e salvo. Execucao automatica disponivel so para Python.")

    if res_save["status"] == "sucesso":
        extra_url = (" Ver: " + res_save["url"]) if res_save.get("url") else ""
        linhas_resp.append(f"GitHub: {caminho} (gerado por {prov1}" +
                            (f", revisado por {prov_revisor})" if prov_revisor else ")") + extra_url)
    else:
        linhas_resp.append("Erro ao salvar: " + res_save["mensagem"])

    zf_salvar_firestore("zeus_memoria", f"modulo_{slug}", {
        "instrucao": instrucao, "linguagem": linguagem, "caminho": caminho,
        "gerado_por": prov1, "revisado_por": prov_revisor,
    })

    audio = zf_falar("Modulo revisado por mais de uma inteligencia artificial e salvo com sucesso.")
    if audio:
        st.audio(audio, format="audio/mp3")

    return "\n\n".join(linhas_resp)


# ------------------------------------------------------------
# 3. MIDIA APRIMORADA
# ------------------------------------------------------------
def zf_gerar_imagem_aprimorada(prompt_base: str, log: list):
    fn_make_image = globals().get("make_image")
    fn_editar = globals().get("editar_imagem")
    if not fn_make_image:
        return None
    img = fn_make_image(prompt_base, log)
    if img and fn_editar:
        img_aprimorada, modo = fn_editar(
            img,
            "enhance resolution, sharpen fine details, improve lighting and color depth, "
            "professional post-processing, keep composition identical",
            prompt_base, log,
        )
        if img_aprimorada:
            return img_aprimorada
    return img


def zf_gerar_video_aprimorado(prompt_base: str, log: list):
    fn_make_video = globals().get("make_video")
    img_base = zf_gerar_imagem_aprimorada(prompt_base, log)
    if fn_make_video:
        return fn_make_video(prompt_base, log, img_base), img_base
    return None, img_base


# ------------------------------------------------------------
# 4. AVATARES E VOZ
# ------------------------------------------------------------
ZF_AVATAR_CLASSICO = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzMDAgMzAwIj4KPGRlZnM+CjxyYWRpYWxHcmFkaWVudCBpZD0iYmcxIiBjeD0iNTAlIiBjeT0iMzAlIiByPSI4MCUiPgo8c3RvcCBvZmZzZXQ9IjAlIiBzdG9wLWNvbG9yPSIjM2EzZjcwIi8+CjxzdG9wIG9mZnNldD0iNTAlIiBzdG9wLWNvbG9yPSIjMTUxODJlIi8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iIzA0MDUwYSIvPgo8L3JhZGlhbEdyYWRpZW50Pgo8bGluZWFyR3JhZGllbnQgaWQ9InJhaW8xIiB4MT0iMCIgeTE9IjAiIHgyPSIxIiB5Mj0iMSI+CjxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNmZmZmZmYiLz4KPHN0b3Agb2Zmc2V0PSI0MCUiIHN0b3AtY29sb3I9IiNmZmY0YjAiLz4KPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjZmZhNzAwIi8+CjwvbGluZWFyR3JhZGllbnQ+CjxyYWRpYWxHcmFkaWVudCBpZD0iZ2xvdzEiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CjxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNmZmY1YjAiIHN0b3Atb3BhY2l0eT0iMC45Ii8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iI2ZmZjViMCIgc3RvcC1vcGFjaXR5PSIwIi8+CjwvcmFkaWFsR3JhZGllbnQ+CjwvZGVmcz4KPHJlY3Qgd2lkdGg9IjMwMCIgaGVpZ2h0PSIzMDAiIGZpbGw9InVybCgjYmcxKSIvPgo8Y2lyY2xlIGN4PSIxNjAiIGN5PSIxMzAiIHI9IjExMCIgZmlsbD0idXJsKCNnbG93MSkiLz4KPHBhdGggZD0iTTQwIDIzMCBDNjAgMTgwIDgwIDE0MCAxMTAgMTEwIEMxMzAgOTAgMTQwIDcwIDE0MCA3MCBMMTYwIDkwIEMxNjAgOTAgMTQ1IDExMCAxMjUgMTMwIEM5NSAxNjAgNzAgMjAwIDQ1IDI0MCBaIiBmaWxsPSIjYzlhMjZkIiBzdHJva2U9IiM4ZTZmNDMiIHN0cm9rZS13aWR0aD0iMiIvPgo8ZWxsaXBzZSBjeD0iMTIwIiBjeT0iMjIwIiByeD0iNzAiIHJ5PSI0NSIgZmlsbD0iI2U1ZTVlNSIvPgo8cGF0aCBkPSJNODAgMTkwIFExMjAgMTYwIDE2MCAxOTAgUTE0MCAyMzAgMTIwIDI0MCBROTAgMjMwIDgwIDE5MCBaIiBmaWxsPSIjZjVmNWY1Ii8+CjxjaXJjbGUgY3g9IjE1MCIgY3k9IjEwMCIgcj0iNDAiIGZpbGw9IiNkNGEzNzQiLz4KPHBhdGggZD0iTTExNSA3MCBRMTUwIDQ1IDE4NSA3MCBRMTkwIDU1IDE3NSA0NSBRMTUwIDMwIDEyNSA0NSBRMTEwIDU1IDExNSA3MCBaIiBmaWxsPSIjZThlOGU4Ii8+CjxwYXRoIGQ9Ik0xMTAgOTUgUTEwMCAxMzAgMTE1IDE1NSBRMTA1IDE0MCAxMDAgMTEwIFoiIGZpbGw9IiNlOGU4ZTgiLz4KPHBhdGggZD0iTTE5MCA5NSBRMjAwIDEzMCAxODUgMTU1IFExOTUgMTQwIDIwMCAxMTAgWiIgZmlsbD0iI2U4ZThlOCIvPgo8Y2lyY2xlIGN4PSIxMzUiIGN5PSIxMDAiIHI9IjUiIGZpbGw9IiMwMGU1ZmYiLz4KPGNpcmNsZSBjeD0iMTY1IiBjeT0iMTAwIiByPSI1IiBmaWxsPSIjMDBlNWZmIi8+CjxwYXRoIGQ9Ik0xMzAgMTIwIFExNTAgMTMwIDE3MCAxMjAiIHN0cm9rZT0iIzZiNGIyZSIgc3Ryb2tlLXdpZHRoPSIzIiBmaWxsPSJub25lIiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KPHBhdGggZD0iTTIwMCA4MCBDMjIwIDcwIDI0MCA5MCAyMzUgMTIwIEMyNTAgMTAwIDI2MCAxMzAgMjMwIDE1MCBDMjUwIDE2MCAyMjAgMTgwIDE5MCAxNjAgWiIgZmlsbD0iI2M5YTI2ZCIgc3Ryb2tlPSIjOGU2ZjQzIiBzdHJva2Utd2lkdGg9IjIiLz4KPHBhdGggZD0iTTIwNSA3MCBMMTY1IDE0MCBMMTk1IDE0MCBMMTc1IDIxMCBMMjQ1IDEyNSBMMjEwIDEyNSBaIiBmaWxsPSJ1cmwoI3JhaW8xKSIgc3Ryb2tlPSIjZmZmZmZmIiBzdHJva2Utd2lkdGg9IjIiLz4KPHBhdGggZD0iTTIwNSA3MCBMMTY1IDE0MCBMMTk1IDE0MCBMMTc1IDIxMCBMMjQ1IDEyNSBMMjEwIDEyNSBaIiBmaWxsPSJub25lIiBzdHJva2U9IiNmZmZjZTAiIHN0cm9rZS13aWR0aD0iMSIgb3BhY2l0eT0iMC44Ii8+CjxjaXJjbGUgY3g9IjIwNSIgY3k9IjEzMCIgcj0iNDUiIGZpbGw9IiNmZmY1YjAiIG9wYWNpdHk9IjAuMyIvPgo8L3N2Zz4K"
ZF_AVATAR_ACAO = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzMDAgMzAwIj4KPGRlZnM+CjxyYWRpYWxHcmFkaWVudCBpZD0iYmcyIiBjeD0iNTAlIiBjeT0iMjUlIiByPSI5MCUiPgo8c3RvcCBvZmZzZXQ9IjAlIiBzdG9wLWNvbG9yPSIjMmIyZjVlIi8+CjxzdG9wIG9mZnNldD0iNDUlIiBzdG9wLWNvbG9yPSIjMTIxNDI4Ii8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iIzAyMDIwOCIvPgo8L3JhZGlhbEdyYWRpZW50Pgo8bGluZWFyR3JhZGllbnQgaWQ9InJhaW9BIiB4MT0iMCIgeTE9IjAiIHgyPSIxIiB5Mj0iMSI+CjxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNmZmZmZmYiLz4KPHN0b3Agb2Zmc2V0PSIzNSUiIHN0b3AtY29sb3I9IiNmZmYwYTAiLz4KPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjZmY5NTAwIi8+CjwvbGluZWFyR3JhZGllbnQ+CjxsaW5lYXJHcmFkaWVudCBpZD0icmFpb0IiIHgxPSIxIiB5MT0iMCIgeDI9IjAiIHkyPSIxIj4KPHN0b3Agb2Zmc2V0PSIwJSIgc3RvcC1jb2xvcj0iI2ZmZmZmZiIvPgo8c3RvcCBvZmZzZXQ9IjUwJSIgc3RvcC1jb2xvcj0iI2ZmZTQ5YSIvPgo8c3RvcCBvZmZzZXQ9IjEwMCUiIHN0b3AtY29sb3I9IiNmZjdhMDAiLz4KPC9saW5lYXJHcmFkaWVudD4KPHJhZGlhbEdyYWRpZW50IGlkPSJnbG93QSIgY3g9IjUwJSIgY3k9IjUwJSIgcj0iNTAlIj4KPHN0b3Agb2Zmc2V0PSIwJSIgc3RvcC1jb2xvcj0iI2ZmZWZiMCIgc3RvcC1vcGFjaXR5PSIwLjk1Ii8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iI2ZmZWZiMCIgc3RvcC1vcGFjaXR5PSIwIi8+CjwvcmFkaWFsR3JhZGllbnQ+CjxyYWRpYWxHcmFkaWVudCBpZD0ic2tpblNoYWRlIiBjeD0iNDAlIiBjeT0iMzUlIiByPSI2NSUiPgo8c3RvcCBvZmZzZXQ9IjAlIiBzdG9wLWNvbG9yPSIjZTNiNTg4Ii8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iI2I5ODc1YSIvPgo8L3JhZGlhbEdyYWRpZW50Pgo8L2RlZnM+CjxyZWN0IHdpZHRoPSIzMDAiIGhlaWdodD0iMzAwIiBmaWxsPSJ1cmwoI2JnMikiLz4KPGNpcmNsZSBjeD0iMTUwIiBjeT0iMTQwIiByPSIxMzAiIGZpbGw9InVybCgjZ2xvd0EpIiBvcGFjaXR5PSIwLjYiLz4KPHBhdGggZD0iTTYwIDI2MCBDNzAgMjEwIDkwIDE3MCAxMTUgMTQwIEMxMDAgMTUwIDg1IDE1NSA3MCAxNTAgQzk1IDEzMCAxMTUgMTEwIDEzMCA4NSBMMTUwIDEwMCBDMTQwIDEyMCAxMjUgMTQwIDExMCAxNjAgQzEzMCAxNTAgMTUwIDE1NSAxNjUgMTc1IEMxNDAgMjAwIDEwMCAyMzAgNjAgMjYwIFoiIGZpbGw9IiNiOTg3NWEiIHN0cm9rZT0iIzdhNWEzNyIgc3Ryb2tlLXdpZHRoPSIyIi8+CjxlbGxpcHNlIGN4PSIxMjUiIGN5PSIyNDUiIHJ4PSI4NSIgcnk9IjUwIiBmaWxsPSIjZGNkY2RjIi8+CjxwYXRoIGQ9Ik03NSAyMTAgUTEyNSAxNzUgMTc1IDIxMCBRMTU1IDI1NSAxMjUgMjY1IFE5NSAyNTUgNzUgMjEwIFoiIGZpbGw9IiNmMmYyZjIiLz4KPGNpcmNsZSBjeD0iMTUwIiBjeT0iMTEwIiByPSI0NiIgZmlsbD0idXJsKCNza2luU2hhZGUpIi8+CjxwYXRoIGQ9Ik0xMDggNzUgUTE1MCA0MiAxOTIgNzUgUTE5OCA1NSAxNzggNDIgUTE1MCAyNCAxMjIgNDIgUTEwMiA1NSAxMDggNzUgWiIgZmlsbD0iI2VjZWNlYiIvPgo8cGF0aCBkPSJNMTAyIDEwMCBRODggMTQ1IDEwOCAxNzUgUTk0IDE1MCA5MCAxMTUgWiIgZmlsbD0iI2VjZWNlYiIvPgo8cGF0aCBkPSJNMTk4IDEwMCBRMjEyIDE0NSAxOTIgMTc1IFEyMDYgMTUwIDIxMCAxMTUgWiIgZmlsbD0iI2VjZWNlYiIvPgo8Y2lyY2xlIGN4PSIxMzQiIGN5PSIxMTAiIHI9IjYiIGZpbGw9IiMxOWYyZmYiLz4KPGNpcmNsZSBjeD0iMTY2IiBjeT0iMTEwIiByPSI2IiBmaWxsPSIjMTlmMmZmIi8+CjxjaXJjbGUgY3g9IjEzNCIgY3k9IjExMCIgcj0iMTAiIGZpbGw9IiMxOWYyZmYiIG9wYWNpdHk9IjAuMyIvPgo8Y2lyY2xlIGN4PSIxNjYiIGN5PSIxMTAiIHI9IjEwIiBmaWxsPSIjMTlmMmZmIiBvcGFjaXR5PSIwLjMiLz4KPHBhdGggZD0iTTEyNiAxMzUgUTE1MCAxNDggMTc0IDEzNSIgc3Ryb2tlPSIjNWMzZjIyIiBzdHJva2Utd2lkdGg9IjQiIGZpbGw9Im5vbmUiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIvPgo8cGF0aCBkPSJNMjE1IDcwIEMyNDUgNTAgMjcwIDc1IDI1OCAxMTAgQzI3OCA5NSAyODUgMTMwIDI1NSAxNTAgQzI3NSAxNjUgMjUwIDE5MCAyMTUgMTc1IEMyMzAgMTU1IDIyMCAxMzAgMjMwIDExMCBDMjE1IDEwMCAyMTAgODUgMjE1IDcwIFoiIGZpbGw9IiNiOTg3NWEiIHN0cm9rZT0iIzdhNWEzNyIgc3Ryb2tlLXdpZHRoPSIyIi8+CjxnPgo8cGF0aCBkPSJNMjMyIDU1IEwxNzUgMTUwIEwyMTIgMTUwIEwxODUgMjQ1IEwyNzIgMTMwIEwyMjggMTMwIFoiIGZpbGw9InVybCgjcmFpb0EpIiBzdHJva2U9IiNmZmZmZmYiIHN0cm9rZS13aWR0aD0iMi41Ii8+CjxwYXRoIGQ9Ik0yMzIgNTUgTDE3NSAxNTAgTDIxMiAxNTAgTDE4NSAyNDUgTDI3MiAxMzAgTDIyOCAxMzAgWiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjZmZmYmUwIiBzdHJva2Utd2lkdGg9IjEuMiIgb3BhY2l0eT0iMC44NSIvPgo8L2c+CjxwYXRoIGQ9Ik0yNDggOTAgTDIyNSAxMzAgTDI0MiAxMzAgTDIyOCAxNjUgTDI3MCAxMjAgTDI1MCAxMjAgWiIgZmlsbD0idXJsKCNyYWlvQikiIG9wYWNpdHk9IjAuOCIvPgo8Y2lyY2xlIGN4PSIyMzUiIGN5PSIxNDAiIHI9IjU1IiBmaWxsPSIjZmZmMGEwIiBvcGFjaXR5PSIwLjI1Ii8+CjxjaXJjbGUgY3g9IjIzNSIgY3k9IjE0MCIgcj0iOTAiIGZpbGw9IiNmZmYwYTAiIG9wYWNpdHk9IjAuMSIvPgo8L3N2Zz4K"
ZF_AVATAR_SUPREMO = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzMDAgMzAwIj4KPGRlZnM+CjxyYWRpYWxHcmFkaWVudCBpZD0idGVtcGVzdGFkZSIgY3g9IjUwJSIgY3k9IjM1JSIgcj0iOTAlIj4KPHN0b3Agb2Zmc2V0PSIwJSIgc3RvcC1jb2xvcj0iIzNiM2Y1NSIvPgo8c3RvcCBvZmZzZXQ9IjU1JSIgc3RvcC1jb2xvcj0iIzFiMWQyYiIvPgo8c3RvcCBvZmZzZXQ9IjEwMCUiIHN0b3AtY29sb3I9IiMwNTA1MDgiLz4KPC9yYWRpYWxHcmFkaWVudD4KPGxpbmVhckdyYWRpZW50IGlkPSJyYWlvU3VwIiB4MT0iMCIgeTE9IjAiIHgyPSIxIiB5Mj0iMSI+CjxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNmZmZmZmYiLz4KPHN0b3Agb2Zmc2V0PSI0MCUiIHN0b3AtY29sb3I9IiNlYWY2ZmYiLz4KPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjN2ZkMWZmIi8+CjwvbGluZWFyR3JhZGllbnQ+CjxyYWRpYWxHcmFkaWVudCBpZD0ib2xob1Zlcm1lbGhvIiBjeD0iNTAlIiBjeT0iNTAlIiByPSI1MCUiPgo8c3RvcCBvZmZzZXQ9IjAlIiBzdG9wLWNvbG9yPSIjZmZkZWRlIi8+CjxzdG9wIG9mZnNldD0iNDAlIiBzdG9wLWNvbG9yPSIjZmYyZTJlIi8+CjxzdG9wIG9mZnNldD0iMTAwJSIgc3RvcC1jb2xvcj0iIzdhMDAwMCIvPgo8L3JhZGlhbEdyYWRpZW50Pgo8cmFkaWFsR3JhZGllbnQgaWQ9InBlbGUiIGN4PSI0MCUiIGN5PSIzMCUiIHI9IjcwJSI+CjxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNjNzk0NzIiLz4KPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjOGE1ZjNmIi8+CjwvcmFkaWFsR3JhZGllbnQ+CjwvZGVmcz4KPHJlY3Qgd2lkdGg9IjMwMCIgaGVpZ2h0PSIzMDAiIGZpbGw9InVybCgjdGVtcGVzdGFkZSkiLz4KPHBhdGggZD0iTTAgNjAgUTYwIDIwIDEyMCA1NSBRMTcwIDE1IDIzMCA1MCBRMjcwIDMwIDMwMCA2MCBMMzAwIDAgTDAgMCBaIiBmaWxsPSIjMmEyZDNkIiBvcGFjaXR5PSIwLjYiLz4KPHBhdGggZD0iTTE5MCA2MCBMMTYwIDEzMCBMMTg1IDEzMCBMMTUwIDIyMCBMMjQwIDExMCBMMjA1IDExMCBaIiBmaWxsPSJ1cmwoI3JhaW9TdXApIiBzdHJva2U9IiNmZmZmZmYiIHN0cm9rZS13aWR0aD0iMS41IiBvcGFjaXR5PSIwLjkiPgo8YW5pbWF0ZSBhdHRyaWJ1dGVOYW1lPSJvcGFjaXR5IiB2YWx1ZXM9IjAuOTswLjQ7MC45IiBkdXI9IjEuNnMiIHJlcGVhdENvdW50PSJpbmRlZmluaXRlIi8+CjwvcGF0aD4KPHBhdGggZD0iTTYwIDE1MCBMMzUgMTk1IEw1MCAxOTUgTDI1IDI0NSBMOTAgMTg1IEw2OCAxODUgWiIgZmlsbD0idXJsKCNyYWlvU3VwKSIgc3Ryb2tlPSIjZmZmZmZmIiBzdHJva2Utd2lkdGg9IjEuMiIgb3BhY2l0eT0iMC43Ij4KPGFuaW1hdGUgYXR0cmlidXRlTmFtZT0ib3BhY2l0eSIgdmFsdWVzPSIwLjc7MC4zOzAuNyIgZHVyPSIxLjFzIiByZXBlYXRDb3VudD0iaW5kZWZpbml0ZSIvPgo8L3BhdGg+CjxwYXRoIGQ9Ik0zMCAyNzAgQzU1IDIzMCA4MCAxOTAgMTIwIDE2MCBDMTQwIDE0MCAxNTUgMTIwIDE2NSAxMDAgTDE4NSAxMTUgQzE3NSAxMzUgMTYwIDE1NSAxNDAgMTc1IEMxMTAgMjA1IDgwIDIzNSA1NSAyNzAgWiIgZmlsbD0idXJsKCNwZWxlKSIgc3Ryb2tlPSIjNWM0MDI4IiBzdHJva2Utd2lkdGg9IjIiLz4KPHBhdGggZD0iTTkwIDExMCBRMTUwIDY1IDIxMCAxMTAgUTIxNSA3MCAxODAgNTAgUTE1MCAzMCAxMjAgNTAgUTkwIDcwIDkwIDExMCBaIiBmaWxsPSIjOWE5YWEwIi8+CjxwYXRoIGQ9Ik04MCA5NSBRNTUgMTMwIDY1IDE3NSBRNzUgMjEwIDk1IDIyNSBRNzUgMTkwIDc1IDE1MCBRNzUgMTE1IDgwIDk1IFoiIGZpbGw9IiM5YTlhYTAiLz4KPHBhdGggZD0iTTIyMCA5NSBRMjQ1IDEzMCAyMzUgMTc1IFEyMjUgMjEwIDIwNSAyMjUgUTIyNSAxOTAgMjI1IDE1MCBRMjI1IDExNSAyMjAgOTUgWiIgZmlsbD0iIzlhOWFhMCIvPgo8Y2lyY2xlIGN4PSIxNTAiIGN5PSIxMzUiIHI9IjQ4IiBmaWxsPSJ1cmwoI3BlbGUpIi8+CjxwYXRoIGQ9Ik0xMzUgMTE1IFExNDAgMTE4IDE0MiAxMjUiIHN0cm9rZT0iIzNhMmExYSIgc3Ryb2tlLXdpZHRoPSIzIiBmaWxsPSJub25lIiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KPHBhdGggZD0iTTE2NSAxMTUgUTE2MCAxMTggMTU4IDEyNSIgc3Ryb2tlPSIjM2EyYTFhIiBzdHJva2Utd2lkdGg9IjMiIGZpbGw9Im5vbmUiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIvPgo8Y2lyY2xlIGN4PSIxMzgiIGN5PSIxMzAiIHI9IjgiIGZpbGw9InVybCgjb2xob1Zlcm1lbGhvKSI+CjxhbmltYXRlIGF0dHJpYnV0ZU5hbWU9InIiIHZhbHVlcz0iODs5LjU7OCIgZHVyPSIxLjRzIiByZXBlYXRDb3VudD0iaW5kZWZpbml0ZSIvPgo8L2NpcmNsZT4KPGNpcmNsZSBjeD0iMTYyIiBjeT0iMTMwIiByPSI4IiBmaWxsPSJ1cmwoI29saG9WZXJtZWxobykiPgo8YW5pbWF0ZSBhdHRyaWJ1dGVOYW1lPSJyIiB2YWx1ZXM9Ijg7OS41OzgiIGR1cj0iMS40cyIgcmVwZWF0Q291bnQ9ImluZGVmaW5pdGUiLz4KPC9jaXJjbGU+CjxwYXRoIGQ9Ik0xMTUgMTUwIFExNTAgMTcwIDE4NSAxNTAgUTE4MCAxOTUgMTUwIDIwNSBRMTIwIDE5NSAxMTUgMTUwIFoiIGZpbGw9IiM4YThhOTAiLz4KPHBhdGggZD0iTTExMCAxNzAgUTkwIDIyMCAxMTUgMjUwIFExMzUgMjY1IDE1MCAyNjUgUTE2NSAyNjUgMTg1IDI1MCBRMjEwIDIyMCAxOTAgMTcwIFExNzAgMTk1IDE1MCAyMDAgUTEzMCAxOTUgMTEwIDE3MCBaIiBmaWxsPSIjYjBiMGI2Ii8+CjxjaXJjbGUgY3g9IjE1MCIgY3k9IjE0MCIgcj0iNzAiIGZpbGw9IiNmZmVmYzAiIG9wYWNpdHk9IjAuMTIiPgo8YW5pbWF0ZSBhdHRyaWJ1dGVOYW1lPSJvcGFjaXR5IiB2YWx1ZXM9IjAuMDg7MC4yOzAuMDgiIGR1cj0iMnMiIHJlcGVhdENvdW50PSJpbmRlZmluaXRlIi8+CjwvY2lyY2xlPgo8L3N2Zz4K"

ZF_AVATAR_3D_FLAG = "__ZEUS_3D_MITOLOGICO__"

ZF_AVATARES = {
    "Zeus Classico (raio dourado, pose estatica)": ZF_AVATAR_CLASSICO,
    "Zeus em acao (lancando dois raios)": ZF_AVATAR_ACAO,
    "Zeus Supremo (olhos vermelhos, tempestade, animado)": ZF_AVATAR_SUPREMO,
    "Zeus Mitológico 3D (realista com raios nas mãos)": ZF_AVATAR_3D_FLAG,
}


def zf_falar(texto: str, voz: str = None):
    fn_sint = globals().get("sintetizar")
    if not fn_sint:
        return None
    voz_usar = voz or st.session_state.get("zf_voz_ativa", "pt-BR-FranciscaNeural")
    try:
        return fn_sint(texto, voz_usar)
    except Exception:
        return None


def zf_tocar_musica(nome_musica: str) -> str:
    sp_mod = globals().get("spotipy")
    auth_cls = globals().get("SpotifyOAuth")
    if not sp_mod or not auth_cls:
        try:
            import spotipy as _sp_mod
            from spotipy.oauth2 import SpotifyOAuth as _auth_cls
            sp_mod, auth_cls = _sp_mod, _auth_cls
        except Exception:
            return "Biblioteca spotipy nao instalada."

    nome_musica = (nome_musica or "").strip()
    if not nome_musica:
        return "Nome da musica vazio."

    try:
        fn_sec = globals().get("_secret")
        def _ler_segredo(chave: str, padrao: str = "") -> str:
            if callable(fn_sec):
                try:
                    v = fn_sec(chave)
                    if v:
                        return str(v)
                except Exception:
                    pass
            try:
                if "st" in globals() and hasattr(st, "secrets") and chave in st.secrets:
                    return str(st.secrets[chave])
            except Exception:
                pass
            import os as _os_zf
            return _os_zf.environ.get(chave, padrao)

        client_id = _ler_segredo("SPOTIFY_CLIENT_ID")
        client_secret = _ler_segredo("SPOTIFY_CLIENT_SECRET")
        refresh_token = _ler_segredo("SPOTIFY_REFRESH_TOKEN")
        redirect_uri = _ler_segredo(
            "SPOTIFY_REDIRECT_URI",
            "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/",
        )
        if not (client_id and client_secret and refresh_token):
            return "Faltam credenciais do Spotify nos Secrets."

        auth_manager = auth_cls(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope="user-modify-playback-state user-read-playback-state",
            cache_path=None,
        )
        token_info = auth_manager.refresh_access_token(refresh_token)
        sp = sp_mod.Spotify(auth=token_info["access_token"])

        results = sp.search(q=nome_musica, limit=1, type="track")
        tracks = results.get("tracks", {}).get("items", [])
        if not tracks:
            return f"Nenhuma faixa encontrada para {nome_musica}."

        track = tracks[0]
        dev_id = None
        try:
            if callable(globals().get("_zf_sp_device")):
                dev_id = globals()["_zf_sp_device"](sp)
            else:
                devs = sp.devices().get("devices", [])
                escolhido = st.session_state.get("zf2_dev_id") if "st" in globals() else None
                if escolhido and any(d.get("id") == escolhido for d in devs):
                    dev_id = escolhido
                else:
                    ativo = next((d.get("id") for d in devs if d.get("is_active")), None)
                    dev_id = ativo or (devs[0].get("id") if devs else None)
        except Exception:
            dev_id = None

        try:
            sp.start_playback(device_id=dev_id, uris=[track["uri"]])
            artista = track["artists"][0]["name"] if track.get("artists") else "desconhecido"
            return f"Tocando agora: {track['name']} - {artista}"
        except Exception as e:
            codigo = getattr(e, "http_status", None)
            if codigo == 404 or "NO_ACTIVE_DEVICE" in str(e):
                return "Nenhum aparelho ativo. Abra o Spotify e de play em algo primeiro."
            return f"Erro do Spotify: {str(e)[:150]}"
    except Exception as e:
        return f"Erro no Spotify: {str(e)[:150]}"
# ------------------------------------------------------------
# 5. INTERFACE (tela principal, nao escondida na sidebar)
# ------------------------------------------------------------
def zf_html_zeus_3d():
    """Avatar 3D realista de Zeus mitológico com raios nas mãos (Three.js).

    CORREÇÃO ANTI-TRAVA (2026-12-06): a versão anterior criava um
    WebGLRenderer novo a cada rerun do Streamlit, com loop
    requestAnimationFrame a 60fps para sempre, sem pausa nem dispose.
    Com o componente principal (AVATAR_HTML) rodando junto, eram dois
    renderers ao mesmo tempo e o navegador esgotava os contextos
    WebGL — o app travava. Esta versão mantém o mesmo visual
    (túnica dourada, barba branca, olhos ciano, raios dourados nas
    mãos, anel de energia), mas: pixelRatio máx. 1.25, antialias off,
    loop limitado a ~30fps, pausa com aba escondida / fora da tela,
    guarda contra dupla inicialização, dispose no beforeunload e
    resize com ResizeObserver debounced (nunca a cada frame).
    """
    return """
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  body, html { margin:0; padding:0; width:100%; height:100%; overflow:hidden; background:#05070f; }
  #c { width:100%; height:100%; display:block; }
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
</head>
<body>
<canvas id="c"></canvas>
<script>
(function () {
  // Guarda contra dupla inicialização no mesmo documento.
  if (window.__zeus3d_started) return;
  window.__zeus3d_started = true;

  const canvas = document.getElementById("c");
  const renderer = new THREE.WebGLRenderer({canvas: canvas, antialias: false, alpha: true, powerPreference: "low-power"});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(0, 1.4, 4.2);

  scene.add(new THREE.AmbientLight(0x334466, 0.7));
  const key = new THREE.DirectionalLight(0xfff0d0, 1.1);
  key.position.set(3, 5, 4);
  scene.add(key);
  const rim = new THREE.PointLight(0x00ccff, 1.4, 12);
  rim.position.set(-3, 2, 2);
  scene.add(rim);
  const glow = new THREE.PointLight(0xffaa00, 2.2, 8);
  glow.position.set(0, 2.5, 0);
  scene.add(glow);

  const group = new THREE.Group();
  scene.add(group);

  // Corpo / torso (túnica dourada)
  const torsoMat = new THREE.MeshStandardMaterial({color:0xc4a574, metalness:0.15, roughness:0.55});
  const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.7, 1.3, 16), torsoMat);
  torso.position.y = 0.9;
  group.add(torso);

  // Cabeça
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.42, 24, 24), torsoMat);
  head.position.y = 1.85;
  group.add(head);

  // Cabelo / barba branca
  const hairMat = new THREE.MeshStandardMaterial({color:0xf0f0f5, metalness:0.05, roughness:0.7});
  const hair = new THREE.Mesh(new THREE.SphereGeometry(0.48, 16, 16), hairMat);
  hair.position.y = 2.05;
  hair.scale.y = 0.7;
  group.add(hair);
  const beard = new THREE.Mesh(new THREE.ConeGeometry(0.38, 0.55, 12), hairMat);
  beard.position.set(0, 1.55, 0.28);
  beard.rotation.x = Math.PI;
  group.add(beard);

  // Olhos ciano brilhantes
  const eyeMat = new THREE.MeshBasicMaterial({color:0x00eeff});
  const le = new THREE.Mesh(new THREE.SphereGeometry(0.06, 12, 12), eyeMat);
  le.position.set(-0.14, 1.88, 0.36);
  const re = le.clone(); re.position.x = 0.14;
  group.add(le, re);

  // Braços
  const armMat = new THREE.MeshStandardMaterial({color:0xb8956a, metalness:0.1, roughness:0.6});
  const armL = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.14, 1.1, 10), armMat);
  armL.position.set(-0.85, 1.15, 0.1);
  armL.rotation.z = 0.55;
  const armR = armL.clone();
  armR.position.set(0.85, 1.15, 0.1);
  armR.rotation.z = -0.55;
  group.add(armL, armR);

  // Raios dourados nas mãos
  function makeBolt(x, y, z, rotZ) {
    const boltGroup = new THREE.Group();
    const boltMat = new THREE.MeshBasicMaterial({color:0xffee55, transparent:true, opacity:0.95});
    const core = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.02, 1.3, 6), boltMat);
    core.position.y = 0.65;
    boltGroup.add(core);
    for (let i=0; i<4; i++) {
      const branch = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.01, 0.45, 5), boltMat);
      branch.position.set((i%2===0?0.12:-0.12), 0.4 + i*0.22, 0);
      branch.rotation.z = (i%2===0?0.6:-0.6);
      boltGroup.add(branch);
    }
    const glowMesh = new THREE.Mesh(
      new THREE.SphereGeometry(0.25, 12, 12),
      new THREE.MeshBasicMaterial({color:0xffcc00, transparent:true, opacity:0.25})
    );
    glowMesh.position.y = 0.3;
    boltGroup.add(glowMesh);
    boltGroup.position.set(x, y, z);
    boltGroup.rotation.z = rotZ;
    return boltGroup;
  }
  const boltL = makeBolt(-1.35, 0.7, 0.2, 0.4);
  const boltR = makeBolt(1.35, 0.7, 0.2, -0.4);
  group.add(boltL, boltR);

  // Anel de energia (toro com 32 segmentos, era 64)
  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.6, 0.03, 12, 32),
    new THREE.MeshBasicMaterial({color:0x00ffff, transparent:true, opacity:0.6})
  );
  ring.rotation.x = Math.PI/2.4;
  ring.position.y = 0.9;
  group.add(ring);

  // Resize debounced: nunca a cada frame (o zeus_olimpico.py fazia
  // renderer.setSize() dentro do animate() — é um dos defeitos).
  function resize() {
    const w = canvas.clientWidth || 280;
    const h = canvas.clientHeight || 280;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  let __resizeTimer = null;
  function __resizeDebounced() {
    if (__resizeTimer) clearTimeout(__resizeTimer);
    __resizeTimer = setTimeout(resize, 200);
  }
  if ("ResizeObserver" in window) {
    try { new ResizeObserver(__resizeDebounced).observe(canvas); } catch (e) {}
  }
  window.addEventListener("resize", __resizeDebounced);
  resize();

  // Pausa quando fora da tela.
  let __zeus3dVisible = true;
  if ("IntersectionObserver" in window) {
    try {
      new IntersectionObserver(function (es) {
        __zeus3dVisible = !!(es[0] && es[0].isIntersecting);
      }).observe(canvas);
    } catch (e) {}
  }

  // Dispose ao sair: cancela o loop e libera o contexto WebGL.
  let __zeus3dRaf = 0;
  window.addEventListener("beforeunload", function () {
    try { cancelAnimationFrame(__zeus3dRaf); } catch (e) {}
    try { renderer.dispose(); } catch (e) {}
  });

  let t = 0;
  let __zeus3dLast = 0;
  function animate(now) {
    __zeus3dRaf = requestAnimationFrame(animate);
    if (document.hidden || !__zeus3dVisible) return;
    if (now - __zeus3dLast < 33) return; // ~30fps, não 60fps
    __zeus3dLast = now;
    t += 0.033;
    group.rotation.y = Math.sin(t * 0.4) * 0.25;
    boltL.rotation.z = 0.4 + Math.sin(t * 6) * 0.08;
    boltR.rotation.z = -0.4 + Math.sin(t * 6 + 1) * 0.08;
    ring.rotation.z += 0.012;
    glow.intensity = 1.8 + Math.sin(t * 5) * 0.6;
    renderer.render(scene, camera);
  }
  animate(0);
})();
</script>
</body>
</html>
"""

def zf_render_painel():
    with st.container(border=True):
        col_av, col_cfg = st.columns([1, 2])
        with col_av:
            # O avatar aparece SÓ no topo do app (componente principal).
            # O painel aqui é só configuração: sem segunda cópia animada,
            # sem preview de imagem e sem 3D — era isso que travava o
            # Streamlit (dois renderers ao mesmo tempo).
            st.session_state["zf_painel_3d_ativo"] = False
            _nome_topo = st.session_state.get("avatar_sel", ZEUS_AVATAR_FIXO)
            st.markdown("**Avatar no topo:**")
            st.markdown(f"⚡ {_nome_topo}")
            st.caption("Troque pelo seletor 'Avatar do Zeus', na sidebar.")
        with col_cfg:
            # (Sem preview de avatar no painel: o avatar fica só no topo.)
            st.session_state.zeus_avatar_ativo = st.session_state.get("avatar_sel", ZEUS_AVATAR_FIXO)

            fn_vozes = globals().get("listar_todas_vozes_edge") or globals().get("listar_vozes_edge")
            vozes_disp = fn_vozes() if fn_vozes else globals().get("FALLBACK_VOZES", {"Francisca (pt-BR)": "pt-BR-FranciscaNeural"})

            filtro_voz = st.text_input("Filtrar vozes (ex: pt-BR, en-US)", key="zf_filtro_voz")
            vozes_filtradas = {k: v for k, v in vozes_disp.items() if filtro_voz.lower() in k.lower()} if filtro_voz else vozes_disp
            if not vozes_filtradas:
                vozes_filtradas = vozes_disp

            nome_voz = st.selectbox("Voz do Zeus", list(vozes_filtradas.keys()), key="zf_voz_nome")
            st.session_state.zf_voz_ativa = vozes_filtradas[nome_voz]

            if st.button("Ouvir previa", key="zf_btn_previa"):
                with st.spinner("Gerando previa..."):
                    audio_prev = zf_falar("Ola, Danilo. Eu sou Zeus.", vozes_filtradas[nome_voz])
                st.audio(audio_prev, format="audio/mp3") if audio_prev else st.error("Nao consegui gerar o audio.")

    with st.sidebar:
        st.divider()
        st.subheader("Spotify")

        def _zf_sp_cli():
            cid = st.secrets.get("SPOTIFY_CLIENT_ID")
            csec = st.secrets.get("SPOTIFY_CLIENT_SECRET")
            rtok = st.secrets.get("SPOTIFY_REFRESH_TOKEN")
            ruri = st.secrets.get("SPOTIFY_REDIRECT_URI", "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/")
            if not (cid and csec and rtok):
                return None
            tok = SpotifyOAuth(
                client_id=cid,
                client_secret=csec,
                redirect_uri=ruri,
                scope="user-modify-playback-state user-read-playback-state",
                cache_path=None,
            ).refresh_access_token(rtok)
            return spotipy.Spotify(auth=tok["access_token"])

        sp_now = None
        pb_now = None
        try:
            sp_now = _zf_sp_cli()
            if sp_now:
                pb_now = sp_now.current_playback()
        except Exception:
            pb_now = None

        if pb_now and pb_now.get("item"):
            item = pb_now["item"]
            imgs = item.get("album", {}).get("images", [])
            if imgs:
                st.image(imgs[0]["url"], use_container_width=True)
            artistas = ", ".join(a.get("name", "") for a in item.get("artists", []))
            st.markdown(f"**{item.get('name', '')}**")
            if artistas:
                st.caption(artistas)

        musica_input = st.text_input("Musica ou artista:", key="zf_input_musica")

        if hasattr(st, "audio_input"):
            audio_voz_sp = st.audio_input("Pedir por voz", key="zf_sp_voz_mic")
            if audio_voz_sp is not None:
                audio_bytes = audio_voz_sp.getvalue()
                audio_hash = hash(audio_bytes)
                if st.session_state.get("zf_sp_last_mic_hash") != audio_hash:
                    st.session_state.zf_sp_last_mic_hash = audio_hash
                    with st.spinner("Ouvindo pedido..."):
                        try:
                            from openai import OpenAI as _OpenAI_SP
                            _oai_key = st.secrets.get("OPENAI_API_KEY")
                            if _oai_key:
                                _cli_oai = _OpenAI_SP(api_key=_oai_key)
                                _tr = _cli_oai.audio.transcriptions.create(
                                    model="whisper-1",
                                    file=("pedido.wav", audio_bytes, "audio/wav"),
                                    language="pt",
                                )
                                _cmd_txt = (_tr.text or "").strip()
                                _termo_voz = _re_zf.sub(
                                    r"\b(zeus|por favor|toca|tocar|toque|a musica|musica|no spotify|spotify)\b",
                                    "",
                                    _cmd_txt.lower(),
                                ).strip(" .,!?:-")
                                if _termo_voz:
                                    res_voz = zf_tocar_musica(_termo_voz)
                                    st.toast(res_voz, icon="🎵")
                                    st.rerun()
                                else:
                                    st.toast("Nao entendi o nome da musica.", icon="⚠️")
                            else:
                                st.toast("Falta OPENAI_API_KEY nos Secrets.", icon="⚠️")
                        except Exception as _e_mic:
                            st.toast(f"Erro na voz: {str(_e_mic)[:90]}", icon="⚠️")

        c_sp1, c_sp2, c_sp3, c_sp4 = st.columns(4)
        with c_sp1:
            if st.button("▶", key="zf_btn_tocar", use_container_width=True, help="Tocar musica digitada"):
                if musica_input.strip():
                    with st.spinner("Buscando..."):
                        res_sp = zf_tocar_musica(musica_input.strip())
                    st.toast(res_sp, icon="🎵")
                    st.rerun()
                else:
                    st.toast("Digite a musica.", icon="⚠️")
        with c_sp2:
            if st.button("⏮", key="zf_btn_sp_prev", use_container_width=True, help="Anterior"):
                try:
                    cli = sp_now or _zf_sp_cli()
                    if cli:
                        cli.previous_track()
                        st.rerun()
                except Exception as e:
                    st.toast(str(e)[:90], icon="⚠️")
        with c_sp3:
            if st.button("⏯", key="zf_btn_sp_pause", use_container_width=True, help="Play / Pausa"):
                try:
                    cli = sp_now or _zf_sp_cli()
                    if cli:
                        pb = pb_now or cli.current_playback()
                        if pb and pb.get("is_playing"):
                            cli.pause_playback()
                        else:
                            cli.start_playback()
                        st.rerun()
                except Exception as e:
                    st.toast(str(e)[:90], icon="⚠️")
        with c_sp4:
            if st.button("⏭", key="zf_btn_sp_next", use_container_width=True, help="Proxima"):
                try:
                    cli = sp_now or _zf_sp_cli()
                    if cli:
                        cli.next_track()
                        st.rerun()
                except Exception as e:
                    st.toast(str(e)[:90], icon="⚠️")

        c_vol1, c_vol2, c_vol3 = st.columns([1, 1, 1])
        vol_atual = 50
        if pb_now and isinstance(pb_now.get("device"), dict) and pb_now["device"].get("volume_percent") is not None:
            vol_atual = int(pb_now["device"]["volume_percent"])
        st.session_state.setdefault("zf_sp_vol", vol_atual)
        with c_vol1:
            if st.button("🔉 -", key="zf_btn_vol_menos", use_container_width=True):
                try:
                    cli = sp_now or _zf_sp_cli()
                    if cli:
                        novo_vol = max(0, int(st.session_state.get("zf_sp_vol", vol_atual)) - 10)
                        cli.volume(novo_vol)
                        st.session_state.zf_sp_vol = novo_vol
                        st.toast(f"Volume: {novo_vol}%", icon="🔉")
                        st.rerun()
                except Exception as e:
                    st.toast(str(e)[:90], icon="⚠️")
        with c_vol2:
            st.markdown(f"<div style='text-align:center;padding-top:6px;font-size:13px;'>{st.session_state.get('zf_sp_vol', vol_atual)}%</div>", unsafe_allow_html=True)
        with c_vol3:
            if st.button("🔊 +", key="zf_btn_vol_mais", use_container_width=True):
                try:
                    cli = sp_now or _zf_sp_cli()
                    if cli:
                        novo_vol = min(100, int(st.session_state.get("zf_sp_vol", vol_atual)) + 10)
                        cli.volume(novo_vol)
                        st.session_state.zf_sp_vol = novo_vol
                        st.toast(f"Volume: {novo_vol}%", icon="🔊")
                        st.rerun()
                except Exception as e:
                    st.toast(str(e)[:90], icon="⚠️")

    with st.expander("Zeus - Nucleo de Aprendizado, Database (zilsy/) e Midia", expanded=False):
        aba_criar, aba_memoria, aba_midia = st.tabs(["Aprender (Ensemble)", "Memoria GitHub", "Midia Aprimorada"])

        with aba_criar:
            instrucao = st.text_input("O que o Zeus deve desenvolver?",
                                      placeholder="Ex: funcao que calcula sensacao termica...", key="zf_instrucao")
            linguagem = st.selectbox("Linguagem", ["python", "javascript", "cpp", "java"], key="zf_linguagem")
            st.caption("Python executa automaticamente. Outras linguagens sao geradas e salvas, sem execucao automatica.")
            if st.button("Gerar, Revisar e Salvar", key="zf_btn_aprender"):
                if instrucao.strip():
                    with st.spinner("Gerando, revisando e salvando..."):
                        resultado = zf_aprender_ensemble(instrucao.strip(), linguagem)
                    st.markdown(resultado)
                else:
                    st.warning("Insira uma instrucao valida.")

        with aba_memoria:
            pasta_consulta = st.text_input("Pasta no Database (GitHub):", value=_ZF_PASTA_MODULOS, key="zf_pasta_consulta")
            if st.button("Listar Arquivos", key="zf_btn_listar"):
                pasta_segura = _zf_sanitizar_pasta(pasta_consulta)
                arquivos = zf_listar_memoria_github(pasta_segura)
                st.session_state.zf_arquivos = arquivos
                st.success(f"Encontrados {len(arquivos)} arquivos.") if arquivos else st.warning("Nenhum arquivo encontrado.")
            if st.session_state.get("zf_arquivos"):
                arq_sel = st.selectbox("Selecione um modulo:", st.session_state.zf_arquivos, key="zf_arq_sel")
                if st.button("Ler Conteudo", key="zf_btn_ler"):
                    conteudo = zf_ler_arquivo_github(arq_sel)
                    st.code(conteudo, language="python") if conteudo else st.error("Erro ao recuperar conteudo.")

        with aba_midia:
            prompt_midia = st.text_area("Descreva a imagem/video:", key="zf_prompt_midia")
            tipo_midia = st.radio("Tipo:", ["Imagem aprimorada", "Video aprimorado"], key="zf_tipo_midia", horizontal=True)
            if st.button("Gerar Midia Aprimorada", key="zf_btn_midia"):
                if prompt_midia.strip():
                    log_midia = []
                    with st.spinner("Gerando e aprimorando..."):
                        if tipo_midia == "Imagem aprimorada":
                            img = zf_gerar_imagem_aprimorada(prompt_midia.strip(), log_midia)
                            if img:
                                st.image(img, caption="Imagem aprimorada")
                                st.download_button("Baixar", img, file_name="zeus_imagem.png", key="zf_dl_img")
                            else:
                                st.error("Nao consegui gerar a imagem.")
                        else:
                            vid, img_base = zf_gerar_video_aprimorado(prompt_midia.strip(), log_midia)
                            if img_base:
                                st.image(img_base, caption="Quadro base aprimorado")
                            if vid:
                                st.video(vid)
                                st.download_button("Baixar video", vid, file_name="zeus_video.mp4", key="zf_dl_vid")
                            else:
                                st.error("Nao consegui gerar o video.")
                    with st.expander("Log de geracao", expanded=False):
                        st.write(chr(10).join(log_midia))
                else:
                    st.warning("Descreva o que deseja gerar.")


def zf_interceptar_musica():
    msgs = st.session_state.get("messages")
    if not msgs:
        return
    ultima = msgs[-1]
    if ultima.get("role") != "user":
        return
    texto = str(ultima.get("content", "")).lower()
    if not any(p in texto for p in ("toca ", "tocar ", "toque ", "spotify", "musica ")):
        return
    if st.session_state.get("zf_ultima_musica") == ultima["content"]:
        return

    termo = _re_zf.sub(
        r"\b(zeus|por favor|toca|tocar|toque|a musica|musica|no spotify|spotify)\b", "", texto
    ).strip(" .,!?:-")
    st.session_state.zf_ultima_musica = ultima["content"]
    if not termo:
        return

    with st.spinner(f"Buscando {termo}..."):
        resultado = zf_tocar_musica(termo)
    st.toast(resultado, icon="🎵")
    st.session_state.messages.append({"role": "assistant", "content": resultado})
    st.rerun()


try:
    zf_render_painel()
    zf_interceptar_musica()
except Exception as _zf_err:
    st.caption("Zeus Final desativado por erro: " + str(_zf_err)[:200])



# ============================================================
# ROTEADOR DE COMANDOS AUTÔNOMOS NO CHAT
# Reconhece intenções de ação na mensagem do usuário e executa
# a função correspondente em vez de só responder em texto.
# Cada ação só roda porque você escreveu aquela mensagem -
# nada é agendado, nada roda sozinho em segundo plano.
# ============================================================

# ============================================================
# TELEGRAM + E-MAIL (comandos pelo chat)
# Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
#          SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, EMAIL_FROM
# ============================================================
def zf_enviar_telegram(texto: str, chat_id_destino: str = "") -> str:
    token = _secret("TELEGRAM_BOT_TOKEN")
    chat_id_padrao = _secret("TELEGRAM_CHAT_ID")
    chat_id = str(chat_id_destino or chat_id_padrao or "").strip()
    if not token or not chat_id:
        return "Telegram não configurado. Coloque TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID nos Secrets."
    texto = (texto or "").strip()
    if not texto:
        return "Mensagem vazia. Diga o que devo enviar no Telegram."
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": texto[:4000]},
            timeout=30,
        )
        if r.status_code == 200 and r.json().get("ok"):
            return f"✅ Mensagem enviada no Telegram."
        return f"❌ Falha no Telegram ({r.status_code}): {r.text[:180]}"
    except Exception as e:
        return f"❌ Erro Telegram: {str(e)[:150]}"


def zf_enviar_email(para: str, assunto: str, corpo: str) -> str:
    import smtplib
    from email.mime.text import MIMEText
    host = _secret("SMTP_HOST") or "smtp.gmail.com"
    port = int(_secret("SMTP_PORT") or "587")
    user = _secret("SMTP_USER")
    password = _secret("SMTP_PASS")
    remetente = _secret("EMAIL_FROM") or user
    if not user or not password:
        return "E-mail não configurado. Coloque SMTP_USER, SMTP_PASS (e opcionalmente SMTP_HOST, SMTP_PORT, EMAIL_FROM) nos Secrets."
    para = (para or "").strip()
    if not para or "@" not in para:
        return "Destinatário inválido. Use: envia email para alguém@dominio.com assunto ... corpo ..."
    try:
        msg = MIMEText(corpo or "", "plain", "utf-8")
        msg["Subject"] = assunto or "Mensagem do Zeus"
        msg["From"] = remetente
        msg["To"] = para
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            s.login(user, password)
            s.sendmail(remetente, [para], msg.as_string())
        return f"✅ E-mail enviado para {para}."
    except Exception as e:
        return f"❌ Erro ao enviar e-mail: {str(e)[:180]}"


def _rt_comando_telegram(texto):
    # Exemplos: "manda no telegram oi danilo", "telegram: reunião às 15h", "envia no telegram ..."
    t = re.sub(
        r"(?i)\b(zeus[,:]?\s*)?(manda|envie|enviar|envia|toque|mande)?\s*(no\s+|pelo\s+|via\s+)?(telegram|tg)\s*[:\-]?\s*",
        "",
        texto,
    ).strip(" .,!?:-")
    if not t:
        return "O que devo enviar no Telegram? Ex: manda no telegram Reunião confirmada às 15h"
    return zf_enviar_telegram(t)


def _rt_comando_email(texto):
    # Formato preferido: envia email para x@y.com assunto ASSUNTO corpo CORPO
    low = texto.lower()
    para = assunto = corpo = ""
    m_para = re.search(r"(?i)(?:para|to)\s+([^\s]+@[^\s]+)", texto)
    if m_para:
        para = m_para.group(1).strip(" .,;:")
    m_ass = re.search(r"(?i)assunto\s+(.+?)(?:\s+corpo\s+|$)", texto)
    if m_ass:
        assunto = m_ass.group(1).strip(" .,;:")
    m_corpo = re.search(r"(?i)corpo\s+(.+)$", texto)
    if m_corpo:
        corpo = m_corpo.group(1).strip()
    if not corpo and not m_ass:
        # fallback: tudo depois de "email" como corpo, se tiver email
        resto = re.sub(r"(?i).*?\b(e-?mail|email)\b\s*(para\s+[^\s]+@[^\s]+\s*)?", "", texto).strip()
        if para and resto:
            corpo = resto
        elif not para:
            return (
                "Formato: envia email para alguem@dominio.com assunto Título corpo Texto da mensagem"
            )
    if not corpo:
        corpo = assunto or "Mensagem enviada pelo Zeus."
        if not assunto:
            assunto = "Mensagem do Zeus"
    if not assunto:
        assunto = "Mensagem do Zeus"
    return zf_enviar_email(para, assunto, corpo)

def _rt_extrair_pedido(texto, remover):
    t = texto
    for termo in remover:
        t = re.sub(termo, " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" .,!?:-")


def _rt_comando_criar_habilidade(texto):
    pedido = _rt_extrair_pedido(texto, [r"\bzeus\b", r"\bcria(r)?\b", r"\bfaça\b", r"\bfaca\b",
                                        r"\buma?\b", r"\bhabilidade\b", r"\bfun[cç][aã]o\b", r"\bscript\b", r"\bpor favor\b"])
    if not pedido:
        return "Me diga o que a habilidade deve fazer. Ex: 'Zeus, cria uma habilidade que calcula o IMC'."
    fn = globals().get("zf_aprender_ensemble")
    if not fn:
        return "❌ Módulo de aprendizado (zf_aprender_ensemble) não está carregado neste app."
    resultado = fn(pedido, "python")
    st.session_state["rt_ultimo_codigo_gerado"] = {"pedido": pedido}
    return "⚡ Comando recebido: criar habilidade.\n\n" + resultado


def _rt_comando_criar_imagem(texto):
    pedido = _rt_extrair_pedido(texto, [r"\bzeus\b", r"\bcria(r)?\b", r"\bgera(r)?\b", r"\bum(a)?\b",
                                        r"\bimagem\b", r"\bavatar\b", r"\bfoto\b", r"\bilustra[cç][aã]o\b", r"\bpor favor\b"])
    if not pedido:
        return "Descreva a imagem que devo gerar. Ex: 'Zeus, cria uma imagem de um dragão de cristal'."
    fn = globals().get("zf_gerar_imagem_aprimorada") or globals().get("make_image")
    if not fn:
        return "❌ Módulo de geração de imagem não está carregado neste app."
    log_midia = []
    img = fn(pedido, log_midia)
    if img:
        st.session_state["rt_imagem_gerada"] = img
        return f'🎨 Imagem gerada a partir de: "{pedido}". Ela aparece logo abaixo do painel principal.'
    return "❌ Não consegui gerar a imagem agora. Log: " + " | ".join(log_midia[-3:])


def _rt_comando_publicar_github(texto):
    pendente = st.session_state.get("rt_ultimo_codigo_gerado")
    if not pendente:
        return "Não há nenhuma habilidade gerada recentemente nesta sessão para publicar."
    return "✅ A última habilidade já foi salva automaticamente no GitHub durante a criação (veja o link na resposta anterior)."


_RT_REGRAS = [
    (r"\b(cria|criar|faça|faca)\b.*\b(habilidade|fun[cç][aã]o|script)\b", _rt_comando_criar_habilidade),
    (r"\b(cria|criar|gera|gerar)\b.*\b(imagem|avatar|foto|ilustra[cç][aã]o)\b", _rt_comando_criar_imagem),
    (r"\b(salva|publica|comita)\b.*\bgithub\b", _rt_comando_publicar_github),
    (r"\b(telegram|tg)\b", _rt_comando_telegram),
    (r"\b(e-?mail|email)\b", _rt_comando_email),
]


def interceptar_comando_autonomo(texto):
    """Retorna (tratado: bool, resposta: str)."""
    for padrao, fn in _RT_REGRAS:
        if re.search(padrao, texto, re.I):
            return True, fn(texto)
    return False, ""


try:
    _rt_img_pendente = st.session_state.get("rt_imagem_gerada")
    if _rt_img_pendente:
        st.markdown("### 🎨 Última imagem gerada por comando")
        st.image(_rt_img_pendente, caption="Gerada via comando no chat")
except Exception as _rt_err:
    st.caption("⚠️ Roteador de comandos desativado por erro: " + str(_rt_err)[:200])

# ============================================================================
# ZEUS :: MÓDULO DE AUTONOMIA, MEMÓRIA E REFLEXÃO COGNITIVA (ZEUSTRACK)
# Arquivo base em pasta app/app.py
# ============================================================================
import json as _zjson
import os as _zos
import re as _zre
import sqlite3 as _zsql
import threading as _zthr
import unicodedata as _zuni
from datetime import datetime as _zdt
from difflib import SequenceMatcher as _zSM

try:
    from dotenv import load_dotenv as _zload_dotenv
    _zload_dotenv()
except ImportError:
    pass


def _zeus_env_str(nome: str, padrao: str = "") -> str:
    val = _zos.getenv(nome)
    return val.strip() if val and val.strip() else padrao


try:
    _ZEUS_DIR = _zos.path.dirname(_zos.path.abspath(__file__))
except NameError:
    _ZEUS_DIR = _zos.getcwd()

_default_db = _zos.path.join(_ZEUS_DIR, "zeus_memoria.db")
ZEUS_DB_PATH = _zos.path.abspath(_zeus_env_str("ZEUS_DB_PATH", _default_db))
_zos.makedirs(_zos.path.dirname(ZEUS_DB_PATH), exist_ok=True)
_ZEUS_LOCK = _zthr.Lock()

# ----------------------------------------------------------------------------
# Diretrizes soberanas (editáveis em runtime via zeus_definir_diretriz)
# ----------------------------------------------------------------------------
_ZEUS_DIRETRIZES_PADRAO = {
    "identidade": "Zeus: assistente soberano, técnico, direto e objetivo.",
    "limiar_memoria_local": 0.82,   # similaridade mínima p/ responder só com memória
    "limiar_correcao": 0.70,        # similaridade mínima p/ aplicar correção passada
    "confianca_minima": 0.55,       # confiança mínima de um conhecimento p/ uso local
    "max_chars_resposta": 4000,
    "max_exemplos_contexto": 3,
    "frases_removidas": [
        r"como (um|uma) (modelo de linguagem|ia|intelig[eê]ncia artificial)[^.\n]*[.!\n]\s*",
        r"as an ai( language model)?[^.\n]*[.!\n]\s*",
        r"sou apenas (uma|um) (ia|assistente virtual)[^.\n]*[.!\n]\s*",
        r"espero (ter )?ajudado[^.\n]*[.!]?\s*",
        r"(great|good) question[!.]?\s*",
        r"(com certeza|claro|certamente|perfeito)[!,.]\s+",
        r"n[aã]o hesite em (me )?(perguntar|contatar)[^.\n]*[.!]?\s*",
        r"de acordo com (as )?minhas diretrizes[^.\n]*[.,]?\s*",
    ],
}

_ZEUS_STOP = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "um", "uma",
    "para", "por", "com", "que", "eh", "me", "se", "no", "na", "nos", "nas",
    "the", "is", "of", "to", "and"
}


def _zeus_conn():
    c = _zsql.connect(ZEUS_DB_PATH, timeout=10, check_same_thread=False)
    c.row_factory = _zsql.Row
    c.execute("PRAGMA journal_mode=WAL;")
    return c


def zeus_init_memoria():
    """Cria as tabelas (idempotente) e grava diretrizes padrão ausentes."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS interacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, pergunta TEXT,
            pergunta_norm TEXT, resposta TEXT, origem TEXT,
            feedback INTEGER, correcao TEXT);
        CREATE TABLE IF NOT EXISTS conhecimento(
            id INTEGER PRIMARY KEY AUTOINCREMENT, pergunta_norm TEXT UNIQUE,
            pergunta TEXT, resposta TEXT, confianca REAL DEFAULT 0.5,
            usos INTEGER DEFAULT 0, acertos INTEGER DEFAULT 0, erros INTEGER DEFAULT 0,
            origem TEXT, atualizado TEXT);
        CREATE TABLE IF NOT EXISTS diretrizes(chave TEXT PRIMARY KEY, valor TEXT);
        """)
        for k, v in _ZEUS_DIRETRIZES_PADRAO.items():
            c.execute("INSERT OR IGNORE INTO diretrizes VALUES(?,?)", (k, _zjson.dumps(v)))


def zeus_diretriz(chave, padrao=None):
    try:
        with _zeus_conn() as c:
            r = c.execute("SELECT valor FROM diretrizes WHERE chave=?", (chave,)).fetchone()
        return _zjson.loads(r["valor"]) if r else _ZEUS_DIRETRIZES_PADRAO.get(chave, padrao)
    except Exception:
        return _ZEUS_DIRETRIZES_PADRAO.get(chave, padrao)


def zeus_definir_diretriz(chave, valor):
    """Altera/cria uma diretriz soberana persistente."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.execute("INSERT OR REPLACE INTO diretrizes VALUES(?,?)", (chave, _zjson.dumps(valor)))


# ----------------------------------------------------------------------------
# Similaridade (sem dependências externas)
# ----------------------------------------------------------------------------
def _zeus_norm(txt):
    t = _zuni.normalize("NFKD", str(txt or "").lower())
    t = "".join(ch for ch in t if not _zuni.combining(ch))
    t = _zre.sub(r"[^a-z0-9\s]", " ", t)
    return " ".join(w for w in t.split() if w not in _ZEUS_STOP)


def _zeus_sim(a, b):
    if not a or not b:
        return 0.0
    ta, tb = set(a.split()), set(b.split())
    jac = len(ta & tb) / max(1, len(ta | tb))
    seq = _zSM(None, a, b).ratio()
    # Perguntas curtas têm maior peso lexical/sequencial para evitar falsos positivos
    if min(len(ta), len(tb)) <= 2:
        return round(0.35 * jac + 0.65 * seq, 4)
    return round(0.5 * jac + 0.5 * seq, 4)


# ----------------------------------------------------------------------------
# 1) Memória de experiência
# ----------------------------------------------------------------------------
def zeus_registrar_interacao(pergunta, resposta, origem="api"):
    """Registra uma interação e devolve seu id (use p/ enviar feedback depois)."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        cur = c.execute(
            "INSERT INTO interacoes(ts,pergunta,pergunta_norm,resposta,origem) VALUES(?,?,?,?,?)",
            (_zdt.now().isoformat(timespec="seconds"), pergunta, _zeus_norm(pergunta), resposta, origem),
        )
        return cur.lastrowid


def zeus_registrar_feedback(interacao_id, acertou, correcao=None):
    """
    Aprende com o feedback.
    acertou=True  -> promove a resposta a conhecimento e sobe a confiança.
    acertou=False -> penaliza; se vier `correcao`, ela vira o conhecimento prioritário.
    """
    with _ZEUS_LOCK, _zeus_conn() as c:
        it = c.execute("SELECT * FROM interacoes WHERE id=?", (interacao_id,)).fetchone()
        if not it:
            return False
        c.execute(
            "UPDATE interacoes SET feedback=?, correcao=? WHERE id=?",
            (1 if acertou else 0, correcao, interacao_id),
        )
        agora = _zdt.now().isoformat(timespec="seconds")
        chave = it["pergunta_norm"]
        if not chave:
            return True
        if acertou:
            c.execute(
                """INSERT INTO conhecimento(pergunta_norm,pergunta,resposta,confianca,acertos,origem,atualizado)
                   VALUES(?,?,?,0.65,1,'validado',?)
                   ON CONFLICT(pergunta_norm) DO UPDATE SET
                     acertos=acertos+1,
                     confianca=MIN(1.0, confianca+0.1),
                     atualizado=excluded.atualizado""",
                (chave, it["pergunta"], it["resposta"], agora),
            )
        elif correcao and correcao.strip():
            c.execute(
                """INSERT INTO conhecimento(pergunta_norm,pergunta,resposta,confianca,erros,origem,atualizado)
                   VALUES(?,?,?,0.95,0,'correcao',?)
                   ON CONFLICT(pergunta_norm) DO UPDATE SET
                     resposta=excluded.resposta, confianca=0.95,
                     origem='correcao', atualizado=excluded.atualizado""",
                (chave, it["pergunta"], correcao.strip(), agora),
            )
        else:
            c.execute(
                """UPDATE conhecimento SET erros=erros+1,
                   confianca=MAX(0.0, confianca-0.25), atualizado=? WHERE pergunta_norm=?""",
                (agora, chave),
            )
        return True


def zeus_buscar_conhecimento(pergunta, limiar=None):
    """Melhor conhecimento local para a pergunta: (registro|None, similaridade)."""
    limiar = float(zeus_diretriz("limiar_correcao", 0.70)) if limiar is None else float(limiar)
    q = _zeus_norm(pergunta)
    melhor, melhor_s = None, 0.0
    with _ZEUS_LOCK, _zeus_conn() as c:
        for r in c.execute("SELECT * FROM conhecimento WHERE confianca>0"):
            base_sim = _zeus_sim(q, r["pergunta_norm"])
            s = base_sim * (0.7 + 0.3 * float(r["confianca"]))
            if r["origem"] == "correcao":
                s = min(1.0, s * 1.05)
            if s > melhor_s:
                melhor, melhor_s = r, s
    return (dict(melhor), round(melhor_s, 4)) if melhor is not None and melhor_s >= limiar else (None, round(melhor_s, 4))


def zeus_contexto_para_prompt(pergunta):
    """Texto com diretrizes + experiências passadas para injetar no prompt enviado à API."""
    n = int(zeus_diretriz("max_exemplos_contexto", 3))
    q = _zeus_norm(pergunta)
    with _ZEUS_LOCK, _zeus_conn() as c:
        regs = [dict(r) for r in c.execute("SELECT * FROM conhecimento WHERE confianca>=0.5")]
    regs.sort(
        key=lambda r: _zeus_sim(q, r["pergunta_norm"]) + (0.2 if r["origem"] == "correcao" else 0),
        reverse=True,
    )
    ex = [r for r in regs[:n] if _zeus_sim(q, r["pergunta_norm"]) > 0.3]
    txt = f"[IDENTIDADE] {zeus_diretriz('identidade')}\n"
    if ex:
        txt += "[EXPERIÊNCIA VALIDADA - priorize isto sobre conhecimento genérico]\n"
        for r in ex:
            txt += f"- P: {r['pergunta']}\n  R: {r['resposta']}\n"
    return txt


# ----------------------------------------------------------------------------
# 2) Ciclo de reflexão crítica
# ----------------------------------------------------------------------------
def zeus_avaliar_parametros(pergunta, resposta):
    """Pontua a resposta segundo as diretrizes. Retorna dict com nota (0-1) e alertas."""
    alertas, nota = [], 1.0
    texto = resposta or ""
    if not texto.strip():
        return {"nota": 0.0, "alertas": ["resposta vazia"]}
    for pad in zeus_diretriz("frases_removidas", []):
        if _zre.search(pad, texto, _zre.I):
            alertas.append("tom genérico/corporativo detectado")
            nota -= 0.15
            break
    if len(texto) > int(zeus_diretriz("max_chars_resposta", 4000)):
        alertas.append("resposta acima do limite")
        nota -= 0.1
    conhecido, _ = zeus_buscar_conhecimento(pergunta, 0.80)
    if (
        conhecido
        and conhecido["origem"] == "correcao"
        and _zeus_sim(_zeus_norm(texto), _zeus_norm(conhecido["resposta"])) < 0.35
    ):
        alertas.append("diverge de correção aprendida")
        nota -= 0.3
    return {"nota": max(0.0, round(nota, 2)), "alertas": alertas}


def zeus_refletir(resposta, pergunta=""):
    """
    Filtro final antes de entregar: remove boilerplate corporativo, normaliza
    o tom técnico/direto e aplica o limite de tamanho. Retorna (texto, relatório).
    """
    original = resposta or ""
    texto = original
    for pad in zeus_diretriz("frases_removidas", []):
        texto = _zre.sub(pad, "", texto, flags=_zre.I)
    texto = _zre.sub(r"[ \t]+\n", "\n", texto)
    texto = _zre.sub(r"\n{3,}", "\n\n", texto).strip()
    if texto and texto[0].islower():
        texto = texto[0].upper() + texto[1:]
    limite = int(zeus_diretriz("max_chars_resposta", 4000))
    if len(texto) > limite:
        texto = texto[:limite].rsplit(" ", 1)[0] + "…"
    if not texto:
        texto = original.strip()
    rel = zeus_avaliar_parametros(pergunta, texto)
    rel["alterada"] = texto != original.strip()
    return texto, rel


# ============================================================================
# ZEUS :: MÓDULO DE AUTONOMIA, MEMÓRIA E REFLEXÃO COGNITIVA
# Cole este bloco no FINAL do app.py. Não renderiza nada sozinho (sem UI),
# só define funções. Nenhuma dependência além da biblioteca padrão.
# ============================================================================
import os as _zos
import re as _zre
import json as _zjson
import sqlite3 as _zsql
import threading as _zthr
import unicodedata as _zuni
from datetime import datetime as _zdt
from difflib import SequenceMatcher as _zSM

try:
    _ZEUS_DIR = _zos.path.dirname(_zos.path.abspath(__file__))
except NameError:
    _ZEUS_DIR = _zos.getcwd()
ZEUS_DB_PATH = _zos.path.join(_ZEUS_DIR, "zeus_memoria.db")
_ZEUS_LOCK = _zthr.Lock()

# ----------------------------------------------------------------------------
# Diretrizes soberanas (editáveis em runtime via zeus_definir_diretriz)
# ----------------------------------------------------------------------------
_ZEUS_DIRETRIZES_PADRAO = {
    "identidade": "Zeus: assistente soberano, técnico, direto e objetivo.",
    "limiar_memoria_local": 0.82,   # similaridade mínima p/ responder só com memória
    "limiar_correcao": 0.70,        # similaridade mínima p/ aplicar correção passada
    "confianca_minima": 0.55,       # confiança mínima de um conhecimento p/ uso local
    "max_chars_resposta": 4000,
    "max_exemplos_contexto": 3,
    "frases_removidas": [
        r"como (um|uma) (modelo de linguagem|ia|intelig[eê]ncia artificial)[^.\n]*[.\n]\s*",
        r"as an ai( language model)?[^.\n]*[.\n]\s*",
        r"sou apenas (uma|um) (ia|assistente virtual)[^.\n]*[.\n]\s*",
        r"espero (ter )?ajudado[^.\n]*[.!]?\s*",
        r"(great|good) question[!.]?\s*",
        r"(com certeza|claro|certamente|perfeito)[!,.]\s+",
        r"n[aã]o hesite em (me )?(perguntar|contatar)[^.\n]*[.!]?\s*",
        r"de acordo com (as )?minhas diretrizes[^.\n]*[.,]?\s*",
    ],
}

_ZEUS_STOP = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "um", "uma",
              "para", "por", "com", "que", "e", "eh", "me", "se", "no", "na", "nos", "nas",
              "the", "is", "of", "to", "and"}


def _zeus_conn():
    c = _zsql.connect(ZEUS_DB_PATH, timeout=10, check_same_thread=False)
    c.row_factory = _zsql.Row
    return c


def zeus_init_memoria():
    """Cria as tabelas (idempotente) e grava diretrizes padrão ausentes."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS interacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, pergunta TEXT,
            pergunta_norm TEXT, resposta TEXT, origem TEXT,
            feedback INTEGER, correcao TEXT);
        CREATE TABLE IF NOT EXISTS conhecimento(
            id INTEGER PRIMARY KEY AUTOINCREMENT, pergunta_norm TEXT UNIQUE,
            pergunta TEXT, resposta TEXT, confianca REAL DEFAULT 0.5,
            usos INTEGER DEFAULT 0, acertos INTEGER DEFAULT 0, erros INTEGER DEFAULT 0,
            origem TEXT, atualizado TEXT);
        CREATE TABLE IF NOT EXISTS diretrizes(chave TEXT PRIMARY KEY, valor TEXT);
        """)
        for k, v in _ZEUS_DIRETRIZES_PADRAO.items():
            c.execute("INSERT OR IGNORE INTO diretrizes VALUES(?,?)", (k, _zjson.dumps(v)))


def zeus_diretriz(chave, padrao=None):
    try:
        with _zeus_conn() as c:
            r = c.execute("SELECT valor FROM diretrizes WHERE chave=?", (chave,)).fetchone()
        return _zjson.loads(r["valor"]) if r else _ZEUS_DIRETRIZES_PADRAO.get(chave, padrao)
    except Exception:
        return _ZEUS_DIRETRIZES_PADRAO.get(chave, padrao)


def zeus_definir_diretriz(chave, valor):
    """Altera/cria uma diretriz soberana persistente."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.execute("INSERT OR REPLACE INTO diretrizes VALUES(?,?)", (chave, _zjson.dumps(valor)))


# ----------------------------------------------------------------------------
# Similaridade (sem dependências externas)
# ----------------------------------------------------------------------------
def _zeus_norm(txt):
    t = _zuni.normalize("NFKD", str(txt or "").lower())
    t = "".join(ch for ch in t if not _zuni.combining(ch))
    t = _zre.sub(r"[^a-z0-9\s]", " ", t)
    return " ".join(w for w in t.split() if w not in _ZEUS_STOP)


def _zeus_sim(a, b):
    if not a or not b:
        return 0.0
    ta, tb = set(a.split()), set(b.split())
    jac = len(ta & tb) / max(1, len(ta | tb))
    return 0.5 * jac + 0.5 * _zSM(None, a, b).ratio()


# ----------------------------------------------------------------------------
# 1) Memória de experiência
# ----------------------------------------------------------------------------
def zeus_registrar_interacao(pergunta, resposta, origem="api"):
    """Registra uma interação e devolve seu id (use p/ enviar feedback depois)."""
    with _ZEUS_LOCK, _zeus_conn() as c:
        cur = c.execute(
            "INSERT INTO interacoes(ts,pergunta,pergunta_norm,resposta,origem) VALUES(?,?,?,?,?)",
            (_zdt.now().isoformat(timespec="seconds"), pergunta, _zeus_norm(pergunta), resposta, origem))
        return cur.lastrowid


def zeus_registrar_feedback(interacao_id, acertou, correcao=None):
    """
    Aprende com o feedback.
    acertou=True  -> promove a resposta a conhecimento e sobe a confiança.
    acertou=False -> penaliza; se vier `correcao`, ela vira o conhecimento prioritário.
    """
    with _ZEUS_LOCK, _zeus_conn() as c:
        it = c.execute("SELECT * FROM interacoes WHERE id=?", (interacao_id,)).fetchone()
        if not it:
            return False
        c.execute("UPDATE interacoes SET feedback=?, correcao=? WHERE id=?",
                  (1 if acertou else 0, correcao, interacao_id))
        agora = _zdt.now().isoformat(timespec="seconds")
        chave = it["pergunta_norm"]
        if not chave:
            return True
        if acertou:
            c.execute("""INSERT INTO conhecimento(pergunta_norm,pergunta,resposta,confianca,acertos,origem,atualizado)
                         VALUES(?,?,?,0.65,1,'validado',?)
                         ON CONFLICT(pergunta_norm) DO UPDATE SET
                           acertos=acertos+1,
                           confianca=MIN(1.0, confianca+0.1),
                           atualizado=excluded.atualizado""",
                      (chave, it["pergunta"], it["resposta"], agora))
        elif correcao and correcao.strip():
            c.execute("""INSERT INTO conhecimento(pergunta_norm,pergunta,resposta,confianca,erros,origem,atualizado)
                         VALUES(?,?,?,0.95,0,'correcao',?)
                         ON CONFLICT(pergunta_norm) DO UPDATE SET
                           resposta=excluded.resposta, confianca=0.95,
                           origem='correcao', atualizado=excluded.atualizado""",
                      (chave, it["pergunta"], correcao.strip(), agora))
        else:
            c.execute("""UPDATE conhecimento SET erros=erros+1,
                         confianca=MAX(0.0, confianca-0.25), atualizado=? WHERE pergunta_norm=?""",
                      (agora, chave))
        return True


def zeus_buscar_conhecimento(pergunta, limiar=None):
    """Melhor conhecimento local para a pergunta: (registro|None, similaridade)."""
    limiar = zeus_diretriz("limiar_correcao", 0.70) if limiar is None else limiar
    q = _zeus_norm(pergunta)
    melhor, melhor_s = None, 0.0
    with _zeus_conn() as c:
        for r in c.execute("SELECT * FROM conhecimento WHERE confianca>0"):
            s = _zeus_sim(q, r["pergunta_norm"]) * (0.7 + 0.3 * r["confianca"])
            if r["origem"] == "correcao":
                s *= 1.05  # correções têm prioridade
            if s > melhor_s:
                melhor, melhor_s = r, s
    return (dict(melhor), melhor_s) if melhor is not None and melhor_s >= limiar else (None, melhor_s)


def zeus_contexto_para_prompt(pergunta):
    """Texto com diretrizes + experiências passadas para injetar no prompt enviado à API."""
    n = int(zeus_diretriz("max_exemplos_contexto", 3))
    q = _zeus_norm(pergunta)
    with _zeus_conn() as c:
        regs = [dict(r) for r in c.execute("SELECT * FROM conhecimento WHERE confianca>=0.5")]
    regs.sort(key=lambda r: _zeus_sim(q, r["pergunta_norm"]) + (0.2 if r["origem"] == "correcao" else 0),
              reverse=True)
    ex = [r for r in regs[:n] if _zeus_sim(q, r["pergunta_norm"]) > 0.3]
    txt = f"[IDENTIDADE] {zeus_diretriz('identidade')}\n"
    if ex:
        txt += "[EXPERIÊNCIA VALIDADA - priorize isto sobre conhecimento genérico]\n"
        for r in ex:
            txt += f"- P: {r['pergunta']}\n  R: {r['resposta']}\n"
    return txt


# ----------------------------------------------------------------------------
# 2) Ciclo de reflexão crítica
# ----------------------------------------------------------------------------
def zeus_avaliar_parametros(pergunta, resposta):
    """Pontua a resposta segundo as diretrizes. Retorna dict com nota (0-1) e alertas."""
    alertas, nota = [], 1.0
    texto = resposta or ""
    if not texto.strip():
        return {"nota": 0.0, "alertas": ["resposta vazia"]}
    for pad in zeus_diretriz("frases_removidas", []):
        if _zre.search(pad, texto, _zre.I):
            alertas.append("tom genérico/corporativo detectado")
            nota -= 0.15
            break
    if len(texto) > zeus_diretriz("max_chars_resposta", 4000):
        alertas.append("resposta acima do limite")
        nota -= 0.1
    conhecido, sim = zeus_buscar_conhecimento(pergunta, 0.80)
    if conhecido and conhecido["origem"] == "correcao" and _zeus_sim(
            _zeus_norm(texto), _zeus_norm(conhecido["resposta"])) < 0.35:
        alertas.append("diverge de correção aprendida")
        nota -= 0.3
    return {"nota": max(0.0, round(nota, 2)), "alertas": alertas}


def zeus_refletir(resposta, pergunta=""):
    """
    Filtro final antes de entregar: remove boilerplate corporativo, normaliza
    o tom técnico/direto e aplica o limite de tamanho. Retorna (texto, relatório).
    """
    original = resposta or ""
    texto = original
    for pad in zeus_diretriz("frases_removidas", []):
        texto = _zre.sub(pad, "", texto, flags=_zre.I)
    texto = _zre.sub(r"[ \t]+\n", "\n", texto)
    texto = _zre.sub(r"\n{3,}", "\n\n", texto).strip()
    if texto and texto[0].islower():
        texto = texto[0].upper() + texto[1:]
    limite = int(zeus_diretriz("max_chars_resposta", 4000))
    if len(texto) > limite:
        texto = texto[:limite].rsplit(" ", 1)[0] + "…"
    if not texto:  # nunca entregar vazio: reflexão não pode apagar a resposta
        texto = original.strip()
    rel = zeus_avaliar_parametros(pergunta, texto)
    rel["alterada"] = texto != original.strip()
    return texto, rel


# ----------------------------------------------------------------------------
# 3) Autonomia: memória primeiro, API só quando necessário
# ----------------------------------------------------------------------------
def zeus_responder_autonomo(pergunta, gerador_externo=None):
    """
    Orquestrador. `gerador_externo` é uma função (prompt:str) -> str que chama
    a sua API atual. Retorna (resposta, interacao_id, origem).
    """
    zeus_init_memoria()
    conhecido, sim = zeus_buscar_conhecimento(pergunta, zeus_diretriz("limiar_memoria_local", 0.82))
    if conhecido and conhecido["confianca"] >= zeus_diretriz("confianca_minima", 0.55):
        with _ZEUS_LOCK, _zeus_conn() as c:
            c.execute("UPDATE conhecimento SET usos=usos+1 WHERE id=?", (conhecido["id"],))
        resp, _ = zeus_refletir(conhecido["resposta"], pergunta)
        return resp, zeus_registrar_interacao(pergunta, resp, "memoria_local"), "memoria_local"

    if gerador_externo is None:
        msg = "Ainda não tenho experiência validada sobre isso. Corrija-me para eu aprender."
        return msg, zeus_registrar_interacao(pergunta, msg, "sem_base"), "sem_base"

    prompt = f"{zeus_contexto_para_prompt(pergunta)}\n[PERGUNTA]\n{pergunta}"
    bruta = gerador_externo(prompt)
    resp, _ = zeus_refletir(bruta, pergunta)
    return resp, zeus_registrar_interacao(pergunta, resp, "api"), "api"


def zeus_evoluir():
    """
    Consolidação periódica da base: rebaixa conhecimento com muitos erros,
    remove o inútil e reforça o que é muito usado e validado. Retorna estatísticas.
    """
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.execute("UPDATE conhecimento SET confianca=MAX(0, confianca-0.05) WHERE erros>acertos")
        c.execute("UPDATE conhecimento SET confianca=MIN(1, confianca+0.03) WHERE acertos>=3 AND erros=0")
        apagados = c.execute("DELETE FROM conhecimento WHERE confianca<=0 AND origem!='correcao'").rowcount
        total = c.execute("SELECT COUNT(*) FROM conhecimento").fetchone()[0]
        corr = c.execute("SELECT COUNT(*) FROM conhecimento WHERE origem='correcao'").fetchone()[0]
    return {"conhecimentos": total, "correcoes": corr, "removidos": apagados}


def zeus_ensinar(pergunta, resposta):
    """Injeta conhecimento soberano manualmente (alta confiança)."""
    zeus_init_memoria()
    with _ZEUS_LOCK, _zeus_conn() as c:
        c.execute("""INSERT INTO conhecimento(pergunta_norm,pergunta,resposta,confianca,origem,atualizado)
                     VALUES(?,?,?,0.95,'correcao',?)
                     ON CONFLICT(pergunta_norm) DO UPDATE SET resposta=excluded.resposta,
                       confianca=0.95, origem='correcao', atualizado=excluded.atualizado""",
                  (_zeus_norm(pergunta), pergunta, resposta, _zdt.now().isoformat(timespec="seconds")))


# ----------------------------------------------------------------------------
# Opcional: botões de feedback (só roda se VOCÊ chamar; não altera o visual atual)
# ----------------------------------------------------------------------------
def zeus_widget_feedback(interacao_id):
    import streamlit as st
    c1, c2 = st.columns(2)
    if c1.button("✔ Acertou", key=f"zeus_ok_{interacao_id}"):
        zeus_registrar_feedback(interacao_id, True)
        st.toast("Zeus aprendeu com o acerto.")
    if c2.button("✖ Errou", key=f"zeus_err_{interacao_id}"):
        st.session_state[f"zeus_corrigir_{interacao_id}"] = True
    if st.session_state.get(f"zeus_corrigir_{interacao_id}"):
        corr = st.text_area("Resposta correta:", key=f"zeus_txt_{interacao_id}")
        if st.button("Salvar correção", key=f"zeus_save_{interacao_id}") and corr.strip():
            zeus_registrar_feedback(interacao_id, False, corr)
            st.session_state[f"zeus_corrigir_{interacao_id}"] = False
            st.toast("Correção gravada como prioridade.")



# ==============================================================================
# ZEUS v2.6 - MODO TRADER DIRETO + B2 (SEM TRAVAR EM FALLBACK DE BUSCA)
# ==============================================================================
if "_zf_b2_cliente" not in globals() and "_zf_b2_s3_resiliente" in globals():
    def _zf_b2_cliente():
        endpoint = _zf_secret_limpo("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
        if endpoint and not endpoint.startswith("http"):
            endpoint = "https://" + endpoint
        bucket = _zf_secret_limpo("B2_BUCKET")
        key_id = _zf_secret_limpo("B2_KEY_ID")
        app_key = _zf_secret_limpo("B2_APP_KEY")
        if not (bucket and key_id and app_key):
            raise RuntimeError("Credenciais B2 ausentes.")
        return _zf_b2_s3_resiliente(endpoint, key_id, app_key), bucket


if "_zf_b2_get" not in globals() and "zf_b2_get_v2" in globals():
    def _zf_b2_get(chave: str):
        try:
            dados = zf_b2_get_v2(chave)
            return dados, "ok"
        except FileNotFoundError:
            return None, "nao_encontrado"
        except Exception as e:
            return None, str(e)


if "zf_b2_salvar" not in globals() and "zf_b2_put_v2" in globals():
    zf_b2_salvar = zf_b2_put_v2


def zf_b2_salvar_seguro(chave: str, conteudo, content_type: str = "text/plain; charset=utf-8"):
    """Salva no Backblaze B2 usando as funcoes ja existentes do app (sem depender de b2sdk)."""
    fn_save = globals().get("zf_b2_salvar")
    if callable(fn_save):
        try:
            return fn_save(chave, conteudo, content_type)
        except Exception as e:
            return False, f"Erro ao salvar no B2: {e}"
    fn_cli = globals().get("_zf_b2_cliente")
    if callable(fn_cli):
        try:
            c, b = fn_cli()
            body = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
            c.put_object(Bucket=b, Key=chave, Body=body, ContentType=content_type)
            return True, f"Salvo no B2: {chave}"
        except Exception as e:
            return False, f"Erro S3/B2: {e}"
    return False, "Cliente B2 nao encontrado no app."


def _zf_ler_historico_b2_trader(simbolo: str, max_arquivos: int = 2) -> list[dict]:
    """Le os ultimos CSVs salvos no B2 com limite baixo para responder rapido."""
    simbolo = re.sub(r"[^A-Z0-9]", "", (simbolo or "BTCUSDT").upper())
    fn_cli = globals().get("_zf_b2_cliente")
    fn_get = globals().get("_zf_b2_get")
    if not (callable(fn_cli) and callable(fn_get)):
        return []
    try:
        c, b = fn_cli()
        resp = c.list_objects_v2(Bucket=b, Prefix=f"dados/binance/{simbolo}_", MaxKeys=20)
        csvs = [
            o["Key"]
            for o in resp.get("Contents", [])
            if o.get("Key", "").endswith(".csv")
        ]
        csvs.sort(reverse=True)
    except Exception:
        return []

    resumos = []
    for chave in csvs[:max_arquivos]:
        try:
            dados, estado = fn_get(chave)
            if estado != "ok" or not dados:
                continue
            linhas = list(_csv.DictReader(io.StringIO(dados.decode("utf-8", errors="ignore"))))
            closes = [float(x["close"]) for x in linhas if x.get("close")][-120:]
            highs = [float(x["high"]) for x in linhas if x.get("high")][-120:]
            lows = [float(x["low"]) for x in linhas if x.get("low")][-120:]
            vols = [float(x["volume"]) for x in linhas if x.get("volume")][-120:]
            if len(closes) >= 2:
                var_pct = ((closes[-1] / closes[0]) - 1.0) * 100.0
                sma20 = sum(closes[-20:]) / min(len(closes), 20)
                ema9 = closes[0]
                k_ema = 2.0 / (min(len(closes), 9) + 1.0)
                for v in closes:
                    ema9 = (v * k_ema) + (ema9 * (1.0 - k_ema))
                rsi14 = None
                if len(closes) >= 15:
                    deltas = [closes[i] - closes[i - 1] for i in range(-14, 0)]
                    ganhos = sum(d for d in deltas if d > 0) / 14.0
                    perdas = sum(-d for d in deltas if d < 0) / 14.0
                    rsi14 = 100.0 if perdas == 0 else round(100.0 - (100.0 / (1.0 + (ganhos / perdas))), 2)
                vol_media = round(sum(vols[-20:]) / min(len(vols), 20), 2) if vols else 0.0
                resumos.append({
                    "arquivo": chave,
                    "candles": len(closes),
                    "ultimo": closes[-1],
                    "min": min(lows) if lows else min(closes),
                    "max": max(highs) if highs else max(closes),
                    "var_pct": round(var_pct, 2),
                    "sma20": round(sma20, 4),
                    "ema9": round(ema9, 4),
                    "rsi14": rsi14,
                    "vol_media20": vol_media,
                })
        except Exception:
            continue
    return resumos


def _zf_macro_bcb_resumo() -> dict:
    """Le dados recentes de SELIC e dolar do BCB se disponivel no codigo."""
    res = {}
    fn_bcb = globals().get("zf_dados_bcb")
    if not callable(fn_bcb):
        return res
    for serie in ("selic", "dolar"):
        try:
            out = fn_bcb(serie, 5)
            if isinstance(out, (list, tuple)):
                res[serie] = out[-1] if out else ""
            elif out:
                res[serie] = str(out)[-200:]
        except Exception:
            continue
    return res


def _zf_gerar_leitura_tecnica_direta(simbolo: str, intervalo: str, ultimo: dict, macro_info: dict) -> str:
    """Gera parecer tecnico instantaneo a partir dos indicadores reais do B2 (sem depender de IA/DuckDuckGo)."""
    if not ultimo or not ultimo.get("ultimo"):
        return (
            f"Sem candles recentes para {simbolo} ({intervalo}) no B2 no momento. "
            "Verifique a coleta da Binance ou tente novamente em instantes."
        )
    px = float(ultimo["ultimo"])
    sma20 = float(ultimo.get("sma20") or px)
    ema9 = float(ultimo.get("ema9") or px)
    vmin = float(ultimo.get("min") or px)
    vmax = float(ultimo.get("max") or px)
    var_pct = float(ultimo.get("var_pct") or 0.0)
    rsi = ultimo.get("rsi14")

    if px >= sma20 and ema9 >= sma20:
        vies = "Alta (preco e EMA9 acima da SMA20)"
    elif px < sma20 and ema9 < sma20:
        vies = "Baixa (preco e EMA9 abaixo da SMA20)"
    else:
        vies = "Transicao / Consolidacao (cruzamento entre EMA9 e SMA20)"

    if rsi is None:
        rsi_txt = "RSI14 indisponivel"
    elif rsi >= 70:
        rsi_txt = f"RSI14 em `{rsi}` (sobrecompra — risco de realizacao/pullback)"
    elif rsi <= 30:
        rsi_txt = f"RSI14 em `{rsi}` (sobrevenda — possivel repique tecnico)"
    else:
        rsi_txt = f"RSI14 em `{rsi}` (zona neutra, espaco para movimento)"

    stop_compra = round(min(vmin, px * 0.985), 4)
    alvo_alta = round(max(vmax, px * 1.02), 4)
    stop_venda = round(max(vmax, px * 1.015), 4)
    alvo_baixa = round(min(vmin, px * 0.98), 4)

    bloco = [
        f"### Leitura Tecnica ({simbolo} - {intervalo})",
        f"- **Vies atual:** {vies} | Variacao no recorte: `{var_pct}%`",
        f"- **Momento:** {rsi_txt}",
        f"- **Faixa observada (B2):** Minima `{vmin}` | Maxima `{vmax}`",
        "",
        "### Cenarios e Gestao de Risco",
        f"- **Cenario de Alta:** sustentacao acima de `{round(sma20, 4)}` mira `{alvo_alta}`, com invalidacao/stop abaixo de `{stop_compra}` (risco max. sugerido: 1% a 2% da banca).",
        f"- **Cenario de Baixa:** perda de `{round(sma20, 4)}` abre espaco ate `{alvo_baixa}`, com invalidacao/stop acima de `{stop_venda}`."
    ]
    if macro_info:
        bloco.append("")
        bloco.append(f"### Contexto Macro (BCB): `{json.dumps(macro_info, ensure_ascii=False)}`")
    return "\n".join(bloco)


def zf_modo_trader_b2(prompt_usuario: str) -> str:
    """Modo Trader direto e instantaneo: coleta Binance, le B2, gera leitura tecnica e salva no B2."""
    low = (prompt_usuario or "").lower()
    mapa_pares = {
        "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
        "ethereum": "ETHUSDT", "eth": "ETHUSDT",
        "solana": "SOLUSDT", "sol": "SOLUSDT",
        "bnb": "BNBUSDT",
        "xrp": "XRPUSDT", "ripple": "XRPUSDT",
        "ada": "ADAUSDT", "cardano": "ADAUSDT",
        "doge": "DOGEUSDT", "dogecoin": "DOGEUSDT",
    }
    m_sim = re.search(r"\b([A-Za-z]{2,8}USDT)\b", prompt_usuario or "")
    simbolo = (
        m_sim.group(1).upper()
        if m_sim
        else next((v for k, v in mapa_pares.items() if re.search(rf"\b{k}\b", low)), "BTCUSDT")
    )
    m_itv = re.search(r"\b(1m|3m|5m|15m|30m|1h|2h|4h|6h|12h|1d|1w)\b", low)
    intervalo = m_itv.group(1) if m_itv else "1h"

    log_b2 = []
    fn_bin = globals().get("zf_dados_binance")
    if callable(fn_bin):
        try:
            r_bin = fn_bin(simbolo=simbolo, intervalo=intervalo, limite=100, forcar=True)
            if isinstance(r_bin, list) and r_bin:
                log_b2.append(str(r_bin[-1]))
            elif r_bin:
                log_b2.append(str(r_bin))
        except Exception as e:
            log_b2.append(f"Binance: {type(e).__name__}")

    macro_info = {}
    if re.search(r"\b(selic|ipca|d[oó]lar|cdi|juros|macro|brasil|investimento)\b", low):
        macro_info = _zf_macro_bcb_resumo()

    hist_b2 = _zf_ler_historico_b2_trader(simbolo, max_arquivos=2)
    ultimo = hist_b2[0] if hist_b2 else {}

    parecer_tecnico = _zf_gerar_leitura_tecnica_direta(simbolo, intervalo, ultimo, macro_info)

    if re.search(r"\b(usar ia|com ia|noticia|not[ií]cia|web|internet)\b", low):
        fn_base = globals().get("_zf_processar_prompt_base")
        if callable(fn_base):
            try:
                resp_ia = str(fn_base(f"Resumo curto de mercado cripto {simbolo}: {prompt_usuario.strip()}") or "").strip()
                if resp_ia and "As IAs nao responderam" not in resp_ia and "As IAs não responderam" not in resp_ia:
                    parecer_tecnico += "\n\n### Complemento IA\n" + resp_ia
            except Exception:
                pass

    ts = _zf_agora() if callable(globals().get("_zf_agora")) else "atual"
    utc_str = (
        _zf_agora_utc().strftime("%Y-%m-%d %H:%M:%S UTC")
        if callable(globals().get("_zf_agora_utc"))
        else "UTC indisponivel"
    )
    relatorio = (
        f"# Trader Zeus - {simbolo} ({intervalo})\n"
        f"- **UTC:** {utc_str}\n"
        f"- **Dados B2:** {json.dumps(ultimo, ensure_ascii=False)}\n\n"
        f"{parecer_tecnico}\n"
    )
    ok_md, msg_md = zf_b2_salvar_seguro(
        f"autonomia/trader/analise_{simbolo.lower()}_{intervalo}_{ts}.md",
        relatorio,
        "text/markdown; charset=utf-8",
    )
    log_b2.append(msg_md if ok_md else f"Aviso: {msg_md}")

    payload_json = {
        "simbolo": simbolo,
        "intervalo": intervalo,
        "utc": utc_str,
        "resumo_b2": ultimo,
        "macro_bcb": macro_info,
    }
    zf_b2_salvar_seguro(
        f"autonomia/trader/ultimo_{simbolo.lower()}.json",
        json.dumps(payload_json, ensure_ascii=False, indent=2),
        "application/json; charset=utf-8",
    )

    linhas_out = [f"**Trader Zeus - {simbolo} ({intervalo})**"]
    if ultimo:
        linhas_out.append(
            f"- **B2:** ultimo `{ultimo.get('ultimo')}` | SMA20 `{ultimo.get('sma20')}` | EMA9 `{ultimo.get('ema9')}` | RSI14 `{ultimo.get('rsi14')}` | var `{ultimo.get('var_pct')}%`"
        )
    if log_b2:
        linhas_out.append("- **B2:** " + " | ".join(str(x) for x in log_b2[-2:]))
    linhas_out.append("\n" + parecer_tecnico)
    return "\n".join(linhas_out)


def _zr_flexivel_trader_ou_pesquisa(t: str, low: str) -> str | None:
    gatilho_trader = re.search(
        r"\b(trad\w*|opera\w*\s+mercado|analis\w*\s+(?:o\s+)?(?:mercado|gr[aá]fico|btc|bitcoin|eth|cripto|ativo)|"
        r"estrat[eé]gia|investimento|carteira|risco|stop|rsi|ema|sma)\b",
        low,
    )
    gatilho_b2_mercado = re.search(
        r"\b(pesquis\w*|busc\w*|colet\w*|baix\w*|pux\w*|atualiz\w*)\b",
        low,
    ) and re.search(
        r"\b(binance|btc|bitcoin|eth|ethereum|cripto|gr[aá]ficos?|bcb|selic|d[oó]lar|cofre|b2)\b",
        low,
    )
    if gatilho_trader or gatilho_b2_mercado:
        return zf_modo_trader_b2(t)
    return None


def _zf_interceptar_roteamento_chat_trader(prompt_usuario: str) -> str | None:
    """Roteamento direto no chat para pedidos de trader, mercado ou B2 sem cair na conversa genérica."""
    t = (prompt_usuario or "").strip()
    if not t:
        return None
    low = t.lower()
    if re.search(r"\b(trad\w*|opera\w*\s+mercado|analis\w*\s+(?:o\s+)?(?:mercado|gr[aá]fico|btc|bitcoin|eth|ethusdt|btcusdt|sol|solusdt|cripto|ativo)|estrat[eé]gia|investimento|carteira|risco|stop|rsi|ema|sma|cofre|b2|selic|d[oó]lar)\b", low):
        try:
            return zf_modo_trader_b2(t)
        except Exception as e:
            return f"**Trader Zeus - Roteamento B2:** erro ao executar análise direta (`{type(e).__name__}: {e}`)."
    return _zr_flexivel_trader_ou_pesquisa(t, low)


def _zf_envolver_roteador_chat_existente():
    """Garante que o roteador principal do chat chame o modo trader/B2 antes de cair em LLM genérica."""
    for nome_fn in ("_zf_processar_prompt_base", "processar_prompt", "responder_chat", "zf_responder_chat"):
        fn_orig = globals().get(nome_fn)
        if callable(fn_orig) and not getattr(fn_orig, "_zf_trader_wrap", False):
            def _wrapper(prompt, *args, _orig=fn_orig, **kwargs):
                texto = prompt if isinstance(prompt, str) else str(prompt or "")
                try:
                    resp_direta = _zf_interceptar_roteamento_chat_trader(texto)
                    if resp_direta:
                        return resp_direta
                except Exception:
                    pass
                return _orig(prompt, *args, **kwargs)
            _wrapper._zf_trader_wrap = True
            globals()[nome_fn] = _wrapper


def zf_render_painel_trader_b2():
    """Painel rapido no Streamlit para rodar o Modo Trader + B2 direto na tela."""
    with st.expander("Trader Zeus + B2", expanded=False):
        c1, c2 = st.columns([2, 1])
        with c1:
            par_tr = st.text_input("Par ou ativo (ex: BTCUSDT, ETHUSDT, SOLUSDT):", value="BTCUSDT", key="zf_tr_par")
        with c2:
            itv_tr = st.selectbox(
                "Timeframe",
                ["5m", "15m", "1h", "4h", "1d"],
                index=2,
                key="zf_tr_itv",
            )
        foco_tr = st.text_input(
            "Foco ou pergunta (opcional):",
            placeholder="Ex: cenarios, risco e macro SELIC/dolar",
            key="zf_tr_foco",
        )
        if st.button("Analisar e Salvar no B2", key="zf_tr_btn_rodar", use_container_width=True):
            pergunta = f"Analisar {par_tr.strip() or 'BTCUSDT'} no timeframe {itv_tr}. {foco_tr.strip()}".strip()
            with st.spinner("Coletando dados da Binance/B2 e gerando analise..."):
                resp_tr = zf_modo_trader_b2(pergunta)
            st.markdown(resp_tr)


try:
    if callable(globals().get("_zf_envolver_roteador_chat_existente")):
        _zf_envolver_roteador_chat_existente()
except Exception:
    pass


try:
    if callable(globals().get("zf_render_painel_trader_b2")):
        zf_render_painel_trader_b2()
except Exception as _zf_err_tr_ui:
    st.caption("Trader Zeus + B2: " + str(_zf_err_tr_ui)[:140])


# ==============================================================================
# (As Camadas 1 e 2 -- cofre B2 + memoria evolutiva -- foram MOVIDAS
# para antes do wrapper processar_prompt: os comandos "zeus aprender" /
# "consolidar memoria" / "zeus rotina memoria" precisam delas no
# momento da chamada do chat. NAO recriar as funcoes aqui.)

# ==============================================================================
# CAMADA 3 - MERCADO (BINANCE + BCB + GRAFICO SVG + LEITURA TECNICA DIRETA)
# Cole abaixo da Camada 2 no final do app.py
# ==============================================================================
_ZF_BINANCE_URL = "https://data-api.binance.vision/api/v3"
_ZF_BIN_ALIAS = [
    ("bitcoin", "BTCUSDT"), ("btc", "BTCUSDT"),
    ("ethereum", "ETHUSDT"), ("eth", "ETHUSDT"),
    ("bnb", "BNBUSDT"), ("solana", "SOLUSDT"), ("sol", "SOLUSDT"),
    ("xrp", "XRPUSDT"), ("cardano", "ADAUSDT"), ("ada", "ADAUSDT"),
    ("dogecoin", "DOGEUSDT"), ("doge", "DOGEUSDT"),
]
_ZF_BCB_ALIAS = [("selic diaria", 11), ("selic", 432), ("ipca", 433), ("inflacao", 433), ("dolar", 1), ("cdi", 12)]
_ZF_BCB_NOMES = {432: "Meta Selic", 433: "IPCA mensal", 1: "Dolar (venda)", 12: "CDI diario", 11: "Selic diaria"}


def _zf_http_rapido(url: str, timeout: int = 15) -> tuple[int, str]:
    try:
        req = _zf_ureq.Request(url, headers={"User-Agent": "Mozilla/5.0 (Zeus/3.0)"}, method="GET")
        with _zf_ureq.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except _zf_uerr.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def _zf_svg_linha(titulo: str, valores: list[float], ini: str, fim: str) -> str:
    w, h, p = 800, 320, 44
    n = len(valores)
    mn, mx = min(valores), max(valores)
    span = (mx - mn) or 1.0
    pts = " ".join(
        f"{p + i * (w - 2 * p) / max(1, n - 1):.1f},{h - p - (v - mn) / span * (h - 2 * p):.1f}"
        for i, v in enumerate(valores)
    )
    t = _zf_html.escape(titulo)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
        f'<rect width="{w}" height="{h}" fill="#0b0f19"/>'
        f'<text x="{p}" y="24" fill="#00ffcc" font-family="monospace" font-size="15">{t}</text>'
        f'<polyline fill="none" stroke="#00ffcc" stroke-width="2" points="{pts}"/>'
        f'<text x="{p}" y="{h - 12}" fill="#8aa" font-family="monospace" font-size="11">{_zf_html.escape(ini)}</text>'
        f'<text x="{w - p}" y="{h - 12}" fill="#8aa" font-family="monospace" font-size="11" text-anchor="end">{_zf_html.escape(fim)}</text>'
        f'<text x="{p}" y="{h - p - 6}" fill="#8aa" font-family="monospace" font-size="11">min {mn:g}</text>'
        f'<text x="{w - p}" y="{p + 4}" fill="#8aa" font-family="monospace" font-size="11" text-anchor="end">max {mx:g}</text>'
        f"</svg>"
    )


def zf_coletar_analisar_binance(simbolo: str = "BTCUSDT", intervalo: str = "1h", limite: int = 120) -> tuple[str, dict]:
    simbolo = re.sub(r"[^A-Z0-9]", "", (simbolo or "BTCUSDT").upper())
    q = _zf_uparse.urlencode({"symbol": simbolo, "interval": intervalo, "limit": min(max(limite, 20), 500)})
    st_code, txt = _zf_http_rapido(f"{_ZF_BINANCE_URL}/klines?{q}")
    if st_code != 200:
        return f"Binance {simbolo}: HTTP {st_code} {txt[:100]}", {}
    velas = json.loads(txt)
    if not isinstance(velas, list) or len(velas) < 2:
        return f"Binance {simbolo}: resposta vazia.", {}

    ms_iso = lambda ms: datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")
    buf = io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["open_time", "open", "high", "low", "close", "volume", "close_time"])
    for k in velas:
        w.writerow([ms_iso(k[0]), k[1], k[2], k[3], k[4], k[5], ms_iso(k[6])])

    closes = [float(k[4]) for k in velas]
    highs = [float(k[2]) for k in velas]
    lows = [float(k[3]) for k in velas]
    ini, fim = ms_iso(velas[0][0]), ms_iso(velas[-1][0])

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    base = f"dados/binance/{simbolo}_{intervalo}"
    zf_b2_put_v2(f"{base}_{ts_tag}.csv", buf.getvalue(), "text/csv; charset=utf-8")
    zf_b2_put_v2(f"{base}_ultimo.csv", buf.getvalue(), "text/csv; charset=utf-8")
    svg = _zf_svg_linha(f"{simbolo} {intervalo} fechamento", closes, ini, fim)
    zf_b2_put_v2(f"dados/graficos/{simbolo}_{intervalo}.svg", svg, "image/svg+xml")

    sma20 = sum(closes[-20:]) / min(len(closes), 20)
    ema9 = closes[0]
    k_ema = 2.0 / (min(len(closes), 9) + 1.0)
    for v in closes:
        ema9 = (v * k_ema) + (ema9 * (1.0 - k_ema))
    rsi14 = None
    if len(closes) >= 15:
        deltas = [closes[i] - closes[i - 1] for i in range(-14, 0)]
        ganhos = sum(d for d in deltas if d > 0) / 14.0
        perdas = sum(-d for d in deltas if d < 0) / 14.0
        rsi14 = 100.0 if perdas == 0 else round(100.0 - (100.0 / (1.0 + (ganhos / perdas))), 2)

    resumo = {
        "simbolo": simbolo,
        "intervalo": intervalo,
        "ultimo": closes[-1],
        "min": min(lows),
        "max": max(highs),
        "sma20": round(sma20, 4),
        "ema9": round(ema9, 4),
        "rsi14": rsi14,
        "var_pct": round(((closes[-1] / closes[0]) - 1.0) * 100.0, 2),
        "periodo": f"{ini} -> {fim}",
    }
    return f"Salvo CSV + SVG de {simbolo} ({intervalo}) no B2.", resumo


def zf_coletar_bcb_sgs(codigo: int, n: int = 10) -> str:
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados/ultimos/{min(n, 20)}?formato=json"
    st_code, txt = _zf_http_rapido(url)
    if st_code != 200:
        return f"BCB serie {codigo}: HTTP {st_code}"
    dados = json.loads(txt)
    if not isinstance(dados, list) or not dados:
        return f"BCB serie {codigo}: vazio."
    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    zf_b2_put_v2(f"dados/bcb/sgs_{codigo}_{ts_tag}.json", json.dumps(dados, ensure_ascii=False), "application/json")
    zf_b2_put_v2(f"dados/bcb/sgs_{codigo}_ultimo.json", json.dumps(dados, ensure_ascii=False), "application/json")
    nome = _ZF_BCB_NOMES.get(codigo, f"SGS {codigo}")
    return f"{nome}: {dados[-1].get('valor')} ({dados[-1].get('data')})"


def zf_trader_rapido_b2(prompt_usuario: str) -> str:
    low = _zf_norm_txt(prompt_usuario)
    m_sim = re.search(r"\b([a-z0-9]{2,8}usdt)\b", low)
    simbolo = m_sim.group(1).upper() if m_sim else next(
        (s for k, s in _ZF_BIN_ALIAS if re.search(rf"\b{k}\b", low)), "BTCUSDT"
    )
    m_itv = re.search(r"\b(1m|3m|5m|15m|30m|1h|2h|4h|6h|12h|1d|1w)\b", low)
    intervalo = m_itv.group(1) if m_itv else "1h"

    msg_bin, r = zf_coletar_analisar_binance(simbolo, intervalo, limite=120)
    macros = []
    if re.search(r"\b(selic|ipca|dolar|cdi|juros|macro|bcb)\b", low):
        for cod in (432, 1):
            macros.append(zf_coletar_bcb_sgs(cod, 5))

    if not r:
        return f"Nao foi possivel obter candles de {simbolo} ({intervalo}): {msg_bin}"

    px, sma, ema, rsi = r["ultimo"], r["sma20"], r["ema9"], r["rsi14"]
    vies = "Alta (preco e EMA9 acima da SMA20)" if (px >= sma and ema >= sma) else (
        "Baixa (preco e EMA9 abaixo da SMA20)" if (px < sma and ema < sma) else "Consolidacao / Cruzamento"
    )
    stop_c = round(min(r["min"], px * 0.985), 4)
    alvo_a = round(max(r["max"], px * 1.02), 4)
    mem_ctx = zf_mem_contexto(prompt_usuario, n=3)

    relatorio = [
        f"### Trader Zeus - {simbolo} ({intervalo})",
        f"- **Preco:** `{px}` | **SMA20:** `{sma}` | **EMA9:** `{ema}` | **RSI14:** `{rsi}` | **Var:** `{r['var_pct']}%`",
        f"- **Vies:** {vies} | **Faixa:** `{r['min']}` a `{r['max']}`",
        f"- **Gestao de Risco:** sustentacao acima de `{sma}` mira `{alvo_a}`, com stop/invalidacao abaixo de `{stop_c}`.",
        f"- **Cofre B2:** {msg_bin}",
    ]
    if macros:
        relatorio.append("- **Macro BCB:** " + " | ".join(macros))
    if mem_ctx:
        relatorio.append("\n" + mem_ctx)

    texto_final = "\n".join(relatorio)
    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    zf_b2_put_v2(f"autonomia/trader/analise_{simbolo.lower()}_{intervalo}_{ts_tag}.md", texto_final, "text/markdown; charset=utf-8")
    return texto_final
# ==============================================================================
# CAMADA 4 - DIAGNOSTICO RAPIDO + MINI PAINEL TRADER/DIAGNOSTICO (SEM DUPLICAR SIDEBAR)
# Cole abaixo da Camada 3 no final do app.py
# ==============================================================================
def zf_diagnostico_rapido() -> str:
    linhas = ["**Diagnostico Rapido do Zeus:**"]
    try:
        zf_b2_put_v2("diagnostico/_ping.txt", b"ok", "text/plain")
        ok = zf_b2_get_v2("diagnostico/_ping.txt") == b"ok"
        zf_b2_delete_v2("diagnostico/_ping.txt")
        linhas.append("- **Cofre B2:** OK (gravacao, leitura e exclusao funcionando)" if ok else "- **Cofre B2:** Falha na verificacao")
    except Exception as e:
        linhas.append(f"- **Cofre B2:** Erro -> {_zf_detalhe_erro_b2(e)}")

    try:
        _, info = zf_coletar_analisar_binance("BTCUSDT", "1h", limite=30)
        linhas.append(f"- **Binance + B2:** OK (BTCUSDT ultimo `{info.get('ultimo')}`)" if info else "- **Binance + B2:** Sem retorno")
    except Exception as e:
        linhas.append(f"- **Binance + B2:** Erro -> {type(e).__name__}")

    fatos = zf_mem_ler(forcar=True)
    linhas.append(f"- **Memoria B2:** {len(fatos)} fato(s) carregado(s)")
    return "\n".join(linhas)


def zf_render_camadas_extras():
    with st.expander("Zeus B2: Trader Rapido, Memoria & Diagnostico", expanded=False):
        tab_tr, tab_mem, tab_diag = st.tabs(["Trader B2", "Ensinar Memoria", "Diagnostico"])
        with tab_tr:
            c1, c2 = st.columns([2, 1])
            with c1:
                par = st.text_input("Par (ex: BTCUSDT, ETHUSDT, SOLUSDT):", value="BTCUSDT", key="zf_c4_par")
            with c2:
                itv = st.selectbox("Timeframe", ["5m", "15m", "1h", "4h", "1d"], index=2, key="zf_c4_itv")
            incluir_macro = st.checkbox("Incluir SELIC e Dolar (BCB)", value=True, key="zf_c4_macro")
            if st.button("Analisar & Salvar CSV/SVG/MD no B2", key="zf_c4_btn_tr", use_container_width=True):
                q = f"Analisar {par} em {itv}" + (" com macro selic e dolar" if incluir_macro else "")
                with st.spinner("Processando direto na Binance + B2..."):
                    st.markdown(zf_trader_rapido_b2(q))
        with tab_mem:
            p_mem = st.text_input("Pergunta / Gatilho:", placeholder="Ex: Qual minha regra de stop?", key="zf_c4_mp")
            r_mem = st.text_area("Regra / Resposta para salvar no B2:", placeholder="Ex: Nunca arriscar mais de 1.5% por operacao.", key="zf_c4_mr")
            if st.button("Salvar na Memoria B2", key="zf_c4_btn_mem", use_container_width=True) and p_mem.strip() and r_mem.strip():
                st.success(zf_mem_ensinar(p_mem, r_mem))
            if st.button("Ver Ultimos Fatos", key="zf_c4_btn_list", use_container_width=True):
                st.json(zf_mem_ler(forcar=True)[-5:])
        with tab_diag:
            if st.button("Rodar Diagnostico Agora", key="zf_c4_btn_diag", use_container_width=True):
                with st.spinner("Testando B2, Binance e Memoria..."):
                    st.markdown(zf_diagnostico_rapido())


try:
    zf_render_camadas_extras()
except Exception as _zf_c4_err:
    st.caption(f"Camadas Zeus B2: {_zf_c4_err}")
# Ponte de compatibilidade: faz o bloco "Trader Zeus + B2" enxergar a Camada 1
if "zf_b2_salvar" not in globals() and "zf_b2_put_v2" in globals():
  zf_b2_salvar = zf_b2_put_v2
if "zf_b2_ler" not in globals() and "zf_b2_get_v2" in globals():
  zf_b2_ler = zf_b2_get_v2
if "zf_b2_listar" not in globals() and "zf_b2_list_v2" in globals():
  zf_b2_listar = zf_b2_list_v2


def zf_b2_ler_csv_candles(simbolo: str = "BTCUSDT", intervalo: str = "1h"):
  """Busca o CSV mais recente no B2; se não achar, puxa direto da Binance."""
  sim = re.sub(r"[^A-Z0-9]", "", (simbolo or "BTCUSDT").upper())
  itv = (intervalo or "1h").strip()
  if "zf_b2_get_v2" in globals():
    for chave in (
        f"dados/binance/{sim}_{itv}_ultimo.csv",
        f"binance/{sim}_{itv}_ultimo.csv",
        f"candles/{sim}_{itv}.csv",
    ):
      try:
        raw = zf_b2_get_v2(chave)
        txt = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        if txt.strip():
          return txt, f"B2 ({chave})"
      except FileNotFoundError:
        pass
      except Exception:
        pass
  if "zf_coletar_analisar_binance" in globals():
    msg, resumo = zf_coletar_analisar_binance(sim, itv, limite=120)
    if resumo:
      try:
        raw = zf_b2_get_v2(f"dados/binance/{sim}_{itv}_ultimo.csv")
        return raw.decode("utf-8", errors="replace"), f"Binance -> B2 ({msg})"
      except Exception:
        return "", msg
  return "", "Sem fonte de candles disponível."
# ==============================================================================
# ZEUS v3.0 - CORRECAO DE CHAVES/ROTAS DE IA + ROTEAMENTO TRADER/B2 NO CHAT
# ==============================================================================
def _zf_chaves_ia_resumo() -> dict:
    """Diagnostica quais chaves de IA estao presentes e validas sem expor segredos."""
    chaves = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "MISTRAL_API_KEY", "COHERE_API_KEY")
    ativas = []
    for k in chaves:
        val = ""
        try:
            if "_zf_secret_limpo" in globals() and callable(globals()["_zf_secret_limpo"]):
                val = str(globals()["_zf_secret_limpo"](k, "") or "").strip()
            elif "_secret" in globals() and callable(globals()["_secret"]):
                val = str(globals()["_secret"](k) or "").strip()
            else:
                val = str(st.secrets.get(k, "") if hasattr(st, "secrets") else "").strip()
        except Exception:
            val = ""
        if val and len(val) >= 8 and not val.lower().startswith(("coloque_", "sua_", "insira_", "replace_", "none", "null")):
            ativas.append(k)
    return {"chaves_ativas": ativas, "total": len(ativas)}


def _zf_limpar_resposta_ia_invalida(texto: str) -> str:
    """Descarta respostas de erro, bloqueio de chave/quota ou mensagem padrao de falha."""
    t = (texto or "").strip()
    if not t:
        return ""
    sinais_erro = (
        "não consegui contatar as ias",
        "nao consegui contatar as ias",
        "as ias não responderam",
        "as ias nao responderam",
        "api key not valid",
        "invalid api key",
        "401 unauthorized",
        "403 forbidden",
        "429 too many requests",
        "resource_exhausted",
        "quota exceeded",
        "insufficient_quota",
        "connection error",
        "connecttimeout",
        "readtimeout",
    )
    low = t.lower()
    if any(s in low for s in sinais_erro):
        return ""
    return t


def _zf_chamada_gemini_direta(prompt_texto: str) -> str:
    """Chamada direta e limpa ao Gemini usando as chaves/modelos configurados."""
    api_key = ""
    for nome_k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        try:
            if "_zf_secret_limpo" in globals() and callable(globals()["_zf_secret_limpo"]):
                api_key = str(globals()["_zf_secret_limpo"](nome_k, "") or "").strip()
            elif "_secret" in globals() and callable(globals()["_secret"]):
                api_key = str(globals()["_secret"](nome_k) or "").strip()
        except Exception:
            api_key = ""
        if api_key:
            break
    if not api_key:
        return ""

    modelos = []
    for m_k in ("GEMINI_MODEL", "GEMINI_SEARCH_MODEL"):
        try:
            m_val = str(globals()["_zf_secret_limpo"](m_k, "") or "").strip() if callable(globals().get("_zf_secret_limpo")) else ""
            if m_val and m_val not in modelos:
                modelos.append(m_val)
        except Exception:
            pass
    for padrao in ("gemini-2.5-flash", "gemini-flash-latest", "gemini-2.0-flash"):
        if padrao not in modelos:
            modelos.append(padrao)

    for modelo in modelos:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                json={
                    "contents": [{"role": "user", "parts": [{"text": prompt_texto}]}],
                    "generationConfig": {"temperature": 0.4},
                },
                timeout=35,
            )
            if r.status_code != 200:
                continue
            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                continue
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            out = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            out = _zf_limpar_resposta_ia_invalida(out)
            if out:
                return out
        except Exception:
            continue
    return ""


def _zf_chamada_groq_direta(prompt_texto: str) -> str:
    """Fallback rapido via Groq caso exista GROQ_API_KEY valida."""
    api_key = ""
    try:
        if callable(globals().get("_zf_secret_limpo")):
            api_key = str(globals()["_zf_secret_limpo"]("GROQ_API_KEY", "") or "").strip()
        elif callable(globals().get("_secret")):
            api_key = str(globals()["_secret"]("GROQ_API_KEY") or "").strip()
    except Exception:
        api_key = ""
    if not api_key:
        return ""
    for modelo in ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"):
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": modelo,
                    "messages": [{"role": "user", "content": prompt_texto}],
                    "temperature": 0.4,
                },
                timeout=30,
            )
            if r.status_code != 200:
                continue
            choices = r.json().get("choices") or []
            if not choices:
                continue
            msg = ((choices[0].get("message") or {}).get("content") or "").strip()
            msg = _zf_limpar_resposta_ia_invalida(msg)
            if msg:
                return msg
        except Exception:
            continue
    return ""


def _zf_rotas_ia_resilientes(prompt_texto: str, fn_legada=None, args=(), kwargs=None) -> str:
    """Executa rotas de IA em ordem resiliente (funcao legada valida -> Gemini -> Groq) sem vazar erro tecnico."""
    kwargs = kwargs or {}
    if callable(fn_legada):
        try:
            resp_leg = fn_legada(prompt_texto, *args, **kwargs)
            resp_limpa = _zf_limpar_resposta_ia_invalida(str(resp_leg or ""))
            if resp_limpa:
                return resp_limpa
        except Exception:
            pass

    for fn_direta in (_zf_chamada_gemini_direta, _zf_chamada_groq_direta):
        try:
            resp_dir = fn_direta(prompt_texto)
            if resp_dir:
                return resp_dir
        except Exception:
            continue

    diag = _zf_chaves_ia_resumo()
    if diag["total"] == 0:
        return (
            "Nenhuma chave de IA válida foi encontrada nos Secrets (`GEMINI_API_KEY` ou `GROQ_API_KEY`). "
            "Adicione uma chave ativa nos Secrets do Streamlit para o chat principal responder."
        )
    return (
        f"As rotas de IA ({', '.join(diag['chaves_ativas'])}) não responderam agora "
        "(verifique quota, validade da chave ou conexão de rede)."
    )


def _zf_envolver_roteador_chat_v3():
    """Envolve as funcoes de processamento do chat para priorizar Trader/B2 e blindar a rota de IA."""
    candidatas = (
        "_zf_processar_prompt_base",
        "processar_prompt",
        "responder_chat",
        "zf_responder_chat",
        "gerar_resposta_ia",
        "responder_ia",
    )
    for nome_fn in candidatas:
        fn_orig = globals().get(nome_fn)
        if callable(fn_orig) and not getattr(fn_orig, "_zf_v3_ia_wrap", False):
            def _wrapper(prompt, *args, _orig=fn_orig, **kwargs):
                texto = prompt if isinstance(prompt, str) else str(prompt or "")
                try:
                    if callable(globals().get("_zf_interceptar_roteamento_chat_trader")):
                        resp_tr = globals()["_zf_interceptar_roteamento_chat_trader"](texto)
                        if resp_tr:
                            return resp_tr
                except Exception:
                    pass
                return _zf_rotas_ia_resilientes(texto, fn_legada=_orig, args=args, kwargs=kwargs)
            _wrapper._zf_v3_ia_wrap = True
            globals()[nome_fn] = _wrapper


try:
    _zf_envolver_roteador_chat_v3()
except Exception:
    pass
if st.sidebar.button("📲 Ler e responder Telegram"):
    qtd = sincronizar_e_responder_telegram(processar_prompt)
    if qtd > 0:
        st.sidebar.success(f"{qtd} mensagem(ns) respondida(s) no Telegram!")
    else:
        st.sidebar.info("Nenhuma mensagem nova no Telegram.")
import os
import json
import time
import hmac
import hashlib
import base64
import math
import urllib.parse
import re
import html
import threading
import requests
from collections import deque
from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:  # Python < 3.9
    ZoneInfo = None

# ================= CONFIGURAÇÕES =================
REPO_PADRAO = os.getenv("GITHUB_REPO", "Danilo0071/zeus_pwa").strip()
BRANCH_PADRAO = os.getenv("GITHUB_BRANCH", "main").strip()

# B2 (API NATIVA - MANTIDO COMO JÁ CONECTA)
B2_KEY_ID = os.getenv("B2_KEY_ID", "").strip().strip('"')
B2_APP_KEY = os.getenv("B2_APPLICATION_KEY", os.getenv("B2_APP_KEY", "")).strip().strip('"')
B2_BUCKET = os.getenv("B2_BUCKET", os.getenv("B2_BUCKET_NAME", "")).strip().strip('"')

# Binance Demo
BINANCE_KEY = os.getenv("BINANCE_API_KEY", os.getenv("BINANCE_KEY", "")).strip().strip('"')
BINANCE_SECRET = os.getenv("BINANCE_API_SECRET", os.getenv("BINANCE_SECRET", "")).strip().strip('"')
BINANCE_USE_DEMO = os.getenv("BINANCE_USE_DEMO", "true").lower() == "true"
LEVERAGE = 4                                   # alavancagem fixa (configurada na Binance antes de cada entrada)
BINANCE_MAX_LEVERAGE = float(LEVERAGE)
BINANCE_BASE_URL = "https://demo-fapi.binance.com" if BINANCE_USE_DEMO else "https://fapi.binance.com"
BINANCE_SYMBOL = "BTCUSDT"  # símbolo principal; a watchlist abaixo também recebe ordens (a melhor da vez)
# Ativos acompanhados para leitura de mercado. Com OPERAR_WATCHLIST=true também podem receber ordens (LONG/SHORT).
WATCHLIST_SYMBOLS = list(dict.fromkeys(
    x.strip().upper() for x in os.getenv("WATCHLIST_SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT").split(",")
    if x.strip()
))
WATCHLIST_MAX = max(1, min(12, int(os.getenv("WATCHLIST_MAX", "5"))))
# Execução multi-par: abrir e gerir posições também nos ativos da watchlist (false = só BINANCE_SYMBOL, como antes)
OPERAR_WATCHLIST = True  # opera BTC + os outros pares da watchlist, 1 posição por vez, no melhor sinal da varredura
MAX_OPEN_POSITIONS = 2                         # até 2 posições simultâneas, sempre em pares DIFERENTES
MAX_POSICOES_ABERTAS = MAX_OPEN_POSITIONS
MARGEM_TOTAL_MAX_PCT = 0.10 * MAX_OPEN_POSITIONS   # 10% de margem por trade x 2 posições = no máx. 20% do saldo
# Margem por operação: padrão 3% do saldo, sempre travada entre 2% e 4% (alavancagem máx. 2x => notional 4%-8% do saldo)
MARGEM_MIN_PCT = 0.02
MARGEM_MAX_PCT = 0.04
BINANCE_MARGEM_PCT = min(MARGEM_MAX_PCT, max(MARGEM_MIN_PCT, float(os.getenv("BINANCE_MARGEM_PCT", "0.03"))))
# Teto rígido absoluto de margem por operação (mesmo quando o notional mínimo da Binance força aumentar a ordem)
MARGEM_HARD_MAX_PCT = float(os.getenv("MARGEM_HARD_MAX_PCT", "0.10"))
# Proteção de liquidação: o stop precisa ficar a pelo menos N vezes de distância da liquidação estimada
LIQ_BUFFER_FATOR = float(os.getenv("LIQ_BUFFER_FATOR", "3"))
BINANCE_MIN_NOTIONAL = float(os.getenv("BINANCE_MIN_NOTIONAL", "100"))  # mínimo da Binance p/ BTCUSDT
BINANCE_QTY_DECIMALS = int(os.getenv("BINANCE_QTY_DECIMALS", "3"))
TESTE_AUTO_DEMO = os.getenv("TESTE_AUTO_DEMO", "false").lower() == "true"

# ---- Critérios de entrada / risco (novos, todos ajustáveis por variável de ambiente) ----
TAXA_TAKER_PCT = float(os.getenv("TAXA_TAKER_PCT", "0.05"))        # taxa por lado (%)
SLIPPAGE_PCT = float(os.getenv("SLIPPAGE_PCT", "0.02"))            # folga de slippage por lado (%)
TAXA_MAKER_PCT = float(os.getenv("TAXA_MAKER_PCT", "0.02"))        # taxa maker por lado (%) para ordens LIMIT post-only
FUNDING_MARGEM_PCT = float(os.getenv("FUNDING_MARGEM_PCT", "0.01"))  # margem de segurança de funding (%) embutida no custo
FATOR_TAXA_MIN = max(2.0, float(os.getenv("FATOR_TAXA_MIN", "2")))  # alvo técnico precisa ser >= 2x o custo total ida+volta
ENTRADA_LIMIT = os.getenv("ENTRADA_LIMIT", "true").lower() == "true"  # entradas via LIMIT post-only (maker)
LIMIT_FALLBACK_MARKET = os.getenv("LIMIT_FALLBACK_MARKET", "false").lower() == "true"  # entrada a mercado se a limit não executar
SAIDA_LIMIT_NAO_URGENTE = os.getenv("SAIDA_LIMIT_NAO_URGENTE", "true").lower() == "true"  # TP/trailing/tempo via limit (stop e reversão sempre a mercado)
LIMIT_ESPERA_SEG = int(os.getenv("LIMIT_ESPERA_SEG", "20"))        # quanto esperar a limit executar antes de cancelar
BINANCE_PRICE_DECIMALS = int(os.getenv("BINANCE_PRICE_DECIMALS", "1"))  # tick do BTCUSDT = 0.1 (sobrescrito pelos filtros reais da Binance)

# ---- Proteção real na Binance, stop no equilíbrio / trailing e filtros do símbolo ----
PROTECAO_EXCHANGE = os.getenv("PROTECAO_EXCHANGE", "true").lower() == "true"  # stop (STOP_MARKET) + alvo (LIMIT reduce-only) na própria Binance
PROTECAO_VERIF_SEG = int(os.getenv("PROTECAO_VERIF_SEG", "300"))   # de quanto em quanto tempo confere se as ordens de proteção seguem ativas
BE_GATILHO_FRACAO = float(os.getenv("BE_GATILHO_FRACAO", "0.5"))   # com o preço na metade do caminho até o alvo, o stop sobe p/ o equilíbrio
BE_FOLGA_PCT = float(os.getenv("BE_FOLGA_PCT", "0.02"))            # folga acima do custo estimado de taxas no stop de equilíbrio (%)
TRAIL_FRACAO_STOP = float(os.getenv("TRAIL_FRACAO_STOP", "0.6"))   # trailing a (stop x fração) abaixo do pico, após o gatilho
STOP_MOVE_STEP_PCT = float(os.getenv("STOP_MOVE_STEP_PCT", "0.01"))  # só move o stop na exchange se melhorar pelo menos isso (%)
FILTROS_REFRESH_HORAS = float(os.getenv("FILTROS_REFRESH_HORAS", "6"))  # releitura do exchangeInfo (tick, step, notional mínimo)
# Limiar bidirecional: score >= +SCORE_MIN abre/valida LONG; score <= -SCORE_MIN abre/valida SHORT.
# Entre -(SCORE_MIN-1) e +(SCORE_MIN-1) (padrão -1..+1) é zona neutra: WAIT sem LLM. Nunca abaixo de 2.
SCORE_MIN = 2     # fixo: LONG com score >= +2 e SHORT com score <= -2 (não muda por variável de ambiente)
SCORE_FORTE = 2   # fixo em 2: nenhum caso exige score maior que +2/-2
EXIGIR_TENDENCIA_ALINHADA = os.getenv("EXIGIR_TENDENCIA_ALINHADA", "true").lower() == "true"  # 15m e 1h na mesma direção
EXIGIR_EMA200_1H = os.getenv("EXIGIR_EMA200_1H", "true").lower() == "true"  # LONG só acima / SHORT só abaixo da EMA200 de 1h
EMA200_CRUZAMENTOS_MAX = int(os.getenv("EMA200_CRUZAMENTOS_MAX", "4"))     # >= 4 cruzamentos em 24h = lateral: não opera
VOL_RATIO_MIN = float(os.getenv("VOL_RATIO_MIN", "0.7"))           # volume recente (2 candles 15m) / média de 20 candles
MIN_ATR_PCT = float(os.getenv("MIN_ATR_PCT", "0.08"))              # mercado "morto" abaixo disso
STOP_MIN_PCT = float(os.getenv("STOP_MIN_PCT", "0.6"))
STOP_MAX_PCT = float(os.getenv("STOP_MAX_PCT", "1.5"))
ATR_STOP_MULT = float(os.getenv("ATR_STOP_MULT", "2.0"))
RR_MINIMO = max(1.8, float(os.getenv("RR_MINIMO", "1.8")))          # relação mínima risco:retorno (1 : 1,8)
ALVO_RR = max(RR_MINIMO, float(os.getenv("ALVO_RR", "2.0")))       # take profit = stop x RR (nunca abaixo do mínimo)
RISCO_POR_TRADE_PCT = float(os.getenv("RISCO_POR_TRADE_PCT", "0.5"))  # % do saldo arriscado se o stop bater
COOLDOWN_APOS_STOP_SEG = int(os.getenv("COOLDOWN_APOS_STOP_SEG", "60"))  # cooldown SÓ após STOP_LOSS (lucro: sem cooldown)
COOLDOWN_ORDEM_SEG = COOLDOWN_APOS_STOP_SEG
MIN_HOLD_SEG = int(os.getenv("MIN_HOLD_SEG", "300"))
MAX_HOLD_HORAS = float(os.getenv("MAX_HOLD_HORAS", "4"))
MAX_PERDAS_SEGUIDAS = int(os.getenv("MAX_PERDAS_SEGUIDAS", "5"))
PAUSA_PERDAS_HORAS = float(os.getenv("PAUSA_PERDAS_HORAS", "1"))
LIMITE_PERDA_DIA_PCT = float(os.getenv("LIMITE_PERDA_DIA_PCT", "2.0"))
FUNDING_VETO_PCT = float(os.getenv("FUNDING_VETO_PCT", "0.05"))
MIN_AMOSTRA_LADO = int(os.getenv("MIN_AMOSTRA_LADO", "5"))
TEMPO_GUARDA = int(os.getenv("TEMPO_GUARDA", "60"))                # vigia da posição aberta (stop/alvo)
LOG_WAIT_INTERVALO_SEG = int(os.getenv("LOG_WAIT_INTERVALO_SEG", "3600"))
TG_WAIT_A_CADA = int(os.getenv("TG_WAIT_A_CADA", "180"))             # msg de WAIT no Telegram a cada N ciclos
ESTUDO_REFRESH_HORAS = float(os.getenv("ESTUDO_REFRESH_HORAS", "24"))
CACHE_LISTA_SEG = int(os.getenv("CACHE_LISTA_SEG", "300"))
REPETIR_APOS_PERDA_SEG = int(os.getenv("REPETIR_APOS_PERDA_SEG", "300"))  # mesmo par+lado após prejuízo: espera 5 min
# Modo aprendizado: se nenhum LLM responder, segue o sinal técnico local em vez de ficar parado
MODO_APRENDIZADO = os.getenv("MODO_APRENDIZADO", "true").lower() == "true"

# Fontes diretas de mercado e referência (sem depender de LLM)
FONTES_REFERENCIA_CRIPTO = [
    "https://www.binance.com/en/academy",
    "https://www.coindesk.com/markets",
    "https://cointelegraph.com/category/markets",
]
ARQUIVO_LICOES_B2 = "memoria/licoes_trades.json"
ARQUIVO_ESTADO_B2 = "memoria/estado_trade.json"

# IAs e Busca Web
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip().strip('"')
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip().strip('"')
OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "").strip().strip('"')
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip().strip('"')
CLAUDE_MODELO = os.getenv("CLAUDE_MODELO", "claude-haiku-5-5").strip()
MISTRAL_KEY = os.getenv("MISTRAL_API_KEY", "").strip().strip('"')
USAR_MISTRAL = os.getenv("USAR_MISTRAL", "true").lower() == "true"
TAVILY_KEY = os.getenv("tavily_api_key", os.getenv("TAVILY_API_KEY", "")).strip().strip('"')

# Telegram e execução
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().strip('"')
TG_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip().strip('"')
TG_MAX_IDADE = int(os.getenv("TG_MAX_IDADE", "3600"))
ZEUS_JANELA_SEG = int(os.getenv("ZEUS_JANELA_SEG", "240"))
ZEUS_MODO = os.getenv("ZEUS_MODO", "continuo").strip().lower()

# Ciclos: estudo a cada 30 min (1800s), trade a cada 15 min (900s), relatório a cada 1h (3600s)
TEMPO_ESTUDO = int(os.getenv("TEMPO_ESTUDO", "1800"))
TEMPO_TRADE = int(os.getenv("TEMPO_TRADE", "300"))
TEMPO_RELATORIO_HORARIO = int(os.getenv("TEMPO_RELATORIO_HORARIO", "3600"))

# ---- Motor 4x: capital, loop em duas velocidades e trailing em degraus ----
MAX_CAPITAL_PCT = 0.10          # margem máxima por trade: 10% do capital disponível (x LEVERAGE de notional)
INTERVALO_VIGILIA_SEG = 3       # com posição aberta (API leve, sem LLM)
INTERVALO_VARREDURA_SEG = 20    # sem posição (sinais locais/cache)
STEP_SIZE_USDT = 1.00
STEP_BUFFER_USDT = 0.10         # degrau N arma quando pnl_liquido >= N*STEP + BUFFER; o stop sobe para N*STEP
QUICK_TP_CAP_USDT = float(os.getenv("QUICK_TP_CAP_USDT", "0"))  # 0 = SEM teto: o stop continua subindo degrau a degrau (5, 6, 7...)
MAX_STOP_MULTIPLIER = 2.0       # stop inicial limitado a 2x o alvo técnico (em USDT)
MAX_PERDA_NOTIONAL_PCT = float(os.getenv("MAX_PERDA_NOTIONAL_PCT", "0.40"))  # teto da perda LÍQUIDA por trade: 0,40% do notional (0 desliga)
BE_GATILHO_USDT = float(os.getenv("BE_GATILHO_USDT", "0.60"))   # lucro líquido que arma a trava de empate (0 desliga)
BE_STOP_USDT = float(os.getenv("BE_STOP_USDT", "-0.30"))        # stop líquido depois de armada a trava de empate

# ---- Agentes (supervisor + auditor) ----
HISTORICO_ARQUIVO = os.getenv("HISTORICO_ARQUIVO", "historico_zeus.json")
SUP_MIN_TRADES = 6                 # amostra mínima por par+lado para o supervisor pausar
SUP_PAUSA_SEG = 7200               # pausa de 2h (a contar do último fechamento do par+lado)
RISK_OFF_JANELA = 6                # últimos 6 trades (todos os pares)
RISK_OFF_PERDA_USDT = float(os.getenv("RISK_OFF_PERDA_USDT", "6"))
RISK_OFF_FATOR = 0.5               # tamanho cai para 50% enquanto a sequência estiver ruim
AUDITORIA_A_CADA_TRADES = 5        # o auditor manda análise ao Telegram a cada 5 trades fechados
SEL_MIN_TRADES = 10                # amostra mínima por regime (score, volume, ATR, RSI, hora, par, lado) para o seletor agir
SEL_JANELA = 20                    # últimos 20 trades de cada regime
SEL_PERDA_MIN_USDT = 3.0           # só pausa o regime que somou pelo menos -3 USDT
SALDO_INICIAL_REF = float(os.getenv("SALDO_INICIAL_REF", "5000"))  # banca de referência para o placar
PLACAR_MARCO_USDT = 10.0           # avisa no Telegram a cada +10 USDT recuperados desde o fundo
LOTE_PISO_RECOMECO_USDT = 10.0     # lote que afunda -10 USDT é arquivado e a contagem dos +10 recomeça do zero
FUNDING_GUARDA_PCT = float(os.getenv("FUNDING_GUARDA_PCT", "0.005"))  # funding contra o lado a partir de 0,005%...
FUNDING_GUARDA_MIN = int(os.getenv("FUNDING_GUARDA_MIN", "15"))       # ...não abre faltando <= 15 min p/ a cobrança
MAX_SPREAD_PCT = float(os.getenv("MAX_SPREAD_PCT", "0.03"))   # não entra se o spread bid/ask passar de 0,03%
MAX_HOLD_SEG = int(os.getenv("MAX_HOLD_SEG", "5400"))         # 90 min sem armar nenhum degrau: libera a vaga (0 desliga)
IDLE_ALERTA_SEG = 1800   # sem entrar há 30 min (e sem posição): avisa no Telegram o porquê
PROTECAO_TP_EXCHANGE = False    # sem alvo fixo na Binance: quem realiza lucro são os degraus
FUNDING_CONSULTA_SEG = 60
LLM_VETO_CACHE_SEG = 300        # após veto do LLM, não pergunta de novo (mesmo lado) por 5 min
CACHE_RESULTADOS_SEG = 60
CACHE_WATCHLIST_SEG = 20   # sinais de todos os pares atualizados a cada varredura
PERSISTIR_CONTADORES_SEG = 300

# ---- Meta de lote (relatório 2, enviado ao Telegram) ----
META_LOTE_USDT = 10.00
LOTE_ARQUIVO = os.getenv("LOTE_ARQUIVO", "lote_zeus.json")
LOTE_HISTORICO_ARQUIVO = os.getenv("LOTE_HISTORICO_ARQUIVO", "lote_zeus_historico.json")
LOTE_B2 = "memoria/lote_atual.json"

# Timeout curto (conexao, leitura) para pular rapido se uma IA demorar ou travar
TIMEOUT_IA = (4, 8)

# Contadores de desenvoltura na sessão
_inicio_bot_ts = time.time()
_ciclos_trade_rodados = 0
_ciclos_estudo_rodados = 0
_ordens_executadas_sessao = 0
_chamadas_llm_evitadas = 0
_ultimos_aprendizados_sessao = []
_saldo_inicial_sessao = None
_contadores_restaurados = False
_contadores_salvos = (None, None, None)
_cont_direcoes = {"LONG": 0, "SHORT": 0, "WAIT": 0}  # ciclos avaliados por direção (persistido no B2)
_ultimo_sinal_info = {}                               # último ciclo: direção, score e motivo (para o relatório)
_ultimo_watchlist_txt = "Watchlist ainda não analisada."
_ultimo_ranking_txt = "Sem ranking ainda."
_tick_size = 0.1            # atualizado pelos filtros reais do símbolo (exchangeInfo)
_filtros_ts = 0.0
_ultimo_arme_ts = 0.0
_ultima_verif_ts = 0.0
_filtros_cache = {}          # filtros reais (exchangeInfo) por símbolo
_filtros_ts_sim = {}         # última leitura de filtros por símbolo
_alavancagem_simbolos = set()  # símbolos com alavancagem já configurada nesta sessão
_ultimo_arme_ts_sim = {}     # por símbolo
_ultima_verif_ts_sim = {}    # por símbolo
_pendente_custos_sim = {}    # taxas/funding ainda sem fechamento, por símbolo
_licoes_cache = {"padroes_positivos": [], "alertas_negativos": [], "total_avaliados": 0}
_licoes_carregadas = False
_ultimo_pnl_realizado_avaliado = None  # mantido por compatibilidade
_income_ids_vistos = set()
_pendente_custos = 0.0
_ultimo_log_wait_ts = 0.0
_alavancagem_ok = False
_pausa_manual = False

_estado = {}
_estado_carregado = False
_lock_licoes = threading.Lock()
_lock_estado = threading.Lock()
_lock_ordens = threading.RLock()


def log(msg):
    print(msg, flush=True)


# ================= B2 (API NATIVA) =================
_b2_auth = {}
_b2_bucket_id_cache = None
_cache_b2_arquivos = {}   # nome -> dados (só para arquivos imutáveis)
_cache_b2_lista = {}      # prefixo -> (timestamp, lista)


def b2_authorize():
    global _b2_auth
    if _b2_auth.get("token") and _b2_auth.get("expires", 0) > time.time():
        return _b2_auth
    if not B2_KEY_ID or not B2_APP_KEY:
        return None
    try:
        b64 = base64.b64encode(f"{B2_KEY_ID}:{B2_APP_KEY}".encode()).decode()
        r = requests.get(
            "https://api.backblazeb2.com/b2api/v2/b2_authorize_account",
            headers={"Authorization": f"Basic {b64}"},
            timeout=(4, 8),
        )
        if r.status_code == 200:
            d = r.json()
            _b2_auth = {
                "token": d["authorizationToken"],
                "api_url": d["apiUrl"],
                "download_url": d["downloadUrl"],
                "account_id": d.get("accountId", ""),
                "expires": time.time() + 3600,
            }
            log("✅ B2 autorizado com sucesso.")
            return _b2_auth
    except Exception as e:
        log(f"B2 auth erro: {e}")
    return None


def b2_bucket_alvo(auth):
    global _b2_bucket_id_cache
    if not B2_BUCKET:
        return None
    if _b2_bucket_id_cache:
        return _b2_bucket_id_cache
    if re.fullmatch(r"[0-9a-fA-F]{16,32}", B2_BUCKET):
        _b2_bucket_id_cache = B2_BUCKET
        return _b2_bucket_id_cache
    try:
        r = requests.post(
            f"{auth['api_url']}/b2api/v2/b2_list_buckets",
            headers={"Authorization": auth["token"]},
            json={"accountId": auth.get("account_id", ""), "bucketName": B2_BUCKET},
            timeout=(4, 8),
        )
        if r.status_code == 200:
            for b in r.json().get("buckets", []):
                if b.get("bucketName") == B2_BUCKET:
                    _b2_bucket_id_cache = b.get("bucketId")
                    return _b2_bucket_id_cache
    except Exception:
        pass
    _b2_bucket_id_cache = B2_BUCKET
    return _b2_bucket_id_cache


def b2_listar(prefixo, usar_cache=True):
    """Lista arquivos do prefixo, do MAIS ANTIGO para o MAIS NOVO (por data de upload).
    Pagina até 3 páginas e guarda cache curto para não repetir a chamada a cada ciclo."""
    agora = time.time()
    if usar_cache:
        c = _cache_b2_lista.get(prefixo)
        if c and agora - c[0] < CACHE_LISTA_SEG:
            return c[1]
    auth = b2_authorize()
    if not auth:
        return []
    bucket_alvo = b2_bucket_alvo(auth)
    if not bucket_alvo:
        return []
    arquivos = []
    inicio = None
    try:
        for _ in range(3):
            corpo = {"bucketId": bucket_alvo, "prefix": prefixo, "maxFileCount": 1000}
            if inicio:
                corpo["startFileName"] = inicio
            r = requests.post(
                f"{auth['api_url']}/b2api/v2/b2_list_file_names",
                headers={"Authorization": auth["token"]},
                json=corpo,
                timeout=(4, 8),
            )
            if r.status_code == 401:
                _b2_auth.clear()
                break
            if r.status_code != 200:
                break
            d = r.json()
            arquivos.extend(d.get("files", []))
            inicio = d.get("nextFileName")
            if not inicio:
                break
    except Exception:
        pass
    arquivos.sort(key=lambda f: f.get("uploadTimestamp", 0))
    if arquivos:
        _cache_b2_lista[prefixo] = (agora, arquivos)
    return arquivos


def b2_baixar(nome_arquivo, usar_cache=False):
    """usar_cache=True só para arquivos que nunca são sobrescritos (estudos, logs)."""
    if usar_cache and nome_arquivo in _cache_b2_arquivos:
        return _cache_b2_arquivos[nome_arquivo]
    auth = b2_authorize()
    if not auth or not B2_BUCKET:
        return None
    try:
        url = f"{auth['download_url']}/file/{B2_BUCKET}/{urllib.parse.quote(nome_arquivo)}"
        r = requests.get(url, headers={"Authorization": auth["token"]}, timeout=(4, 8))
        if r.status_code == 200:
            dados = r.json()
            if usar_cache:
                if len(_cache_b2_arquivos) > 300:
                    _cache_b2_arquivos.clear()
                _cache_b2_arquivos[nome_arquivo] = dados
            return dados
        if r.status_code == 401:
            _b2_auth.clear()
    except Exception:
        pass
    return None


def b2_salvar(nome_arquivo, dados):
    auth = b2_authorize()
    if not auth:
        return False
    bucket_alvo = b2_bucket_alvo(auth)
    if not bucket_alvo:
        return False
    try:
        r = requests.post(
            f"{auth['api_url']}/b2api/v2/b2_get_upload_url",
            headers={"Authorization": auth["token"]},
            json={"bucketId": bucket_alvo},
            timeout=(4, 8),
        )
        if r.status_code == 401:
            _b2_auth.clear()
            return False
        if r.status_code != 200:
            return False
        up = r.json()
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        sha1 = hashlib.sha1(corpo).hexdigest()
        headers = {
            "Authorization": up["authorizationToken"],
            "X-Bz-File-Name": urllib.parse.quote(nome_arquivo),
            "Content-Type": "application/json",
            "X-Bz-Content-Sha1": sha1,
        }
        r2 = requests.post(up["uploadUrl"], headers=headers, data=corpo, timeout=(4, 10))
        if r2.status_code == 200:
            log(f"✅ Salvo no B2: {nome_arquivo}")
            # invalida só as listagens em cache cujo prefixo cobre este arquivo
            for pref in list(_cache_b2_lista.keys()):
                if nome_arquivo.startswith(pref):
                    _cache_b2_lista.pop(pref, None)
            return True
    except Exception as e:
        log(f"B2 salvar erro: {e}")
    return False


def buscar_estudos_trade_b2(consulta="", limite=5, incluir_licoes=True):
    """Consulta os estudos salvos em estudo_trade/ no B2 (agora do mais novo para o mais antigo,
    com cache de arquivos já baixados). incluir_licoes=False ignora acerto_/erro_ (já vão no prompt à parte)."""
    arquivos = b2_listar("estudo_trade/")
    if not arquivos:
        return []
    palavras = [p for p in re.findall(r"[a-zA-ZÀ-ÿ0-9_]{3,}", consulta.lower())]
    encontrados = []
    for arq in reversed(arquivos[-30:]):
        nome = arq.get("fileName", "")
        if not nome:
            continue
        base = nome.split("/")[-1]
        if not incluir_licoes and (base.startswith("acerto_") or base.startswith("erro_")):
            continue
        dados = b2_baixar(nome, usar_cache=True)
        if not isinstance(dados, dict):
            continue
        texto = f"{dados.get('topico', '')} {dados.get('resumo', '')}".lower()
        pontos = sum(1 for p in palavras if p in texto) if palavras else 1
        if pontos > 0 or not palavras:
            encontrados.append((pontos, int(dados.get("criado_em", 0) or 0), dados))
    encontrados.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [item[2] for item in encontrados[:limite]]


# ================= ESTADO PERSISTENTE DO TRADE (B2) =================
def carregar_estado():
    """Estado que sobrevive a reinícios da nuvem: cooldown, pausa, contexto da última entrada."""
    global _estado, _estado_carregado
    with _lock_estado:
        if _estado_carregado:
            return _estado
    dados = b2_baixar(ARQUIVO_ESTADO_B2)
    with _lock_estado:
        if isinstance(dados, dict):
            _estado = dados
        _estado_carregado = True
        return _estado


def _snapshot_contadores():
    return (_ordens_executadas_sessao, _chamadas_llm_evitadas,
            (_cont_direcoes["LONG"], _cont_direcoes["SHORT"], _cont_direcoes["WAIT"]))


def _restaurar_contadores():
    """Recupera do B2 os contadores do relatório (ordens, LLM evitadas, avaliações LONG/SHORT/WAIT) uma única vez
    por processo, para que não zerem quando a nuvem reinicia o bot."""
    global _contadores_restaurados, _ordens_executadas_sessao, _chamadas_llm_evitadas, _contadores_salvos
    if _contadores_restaurados:
        return
    est = carregar_estado()
    with _lock_estado:
        if _contadores_restaurados:
            return
        cd = est.get("cont_direcoes") if isinstance(est.get("cont_direcoes"), dict) else {}
        try:
            _ordens_executadas_sessao += int(est.get("cont_ordens_enviadas") or 0)
            _chamadas_llm_evitadas += int(est.get("cont_llm_evitadas") or 0)
            for k in _cont_direcoes:
                _cont_direcoes[k] += int(cd.get(k) or 0)
        except (TypeError, ValueError):
            pass
        _contadores_salvos = (
            est.get("cont_ordens_enviadas"), est.get("cont_llm_evitadas"),
            (int(cd.get("LONG") or 0), int(cd.get("SHORT") or 0), int(cd.get("WAIT") or 0)) if cd else None,
        )
        _contadores_restaurados = True


def salvar_estado(**mudancas):
    global _contadores_salvos
    carregar_estado()
    _restaurar_contadores()  # garante que o save nunca sobrescreva contadores guardados com zero
    with _lock_estado:
        _estado.update(mudancas)
        _estado["cont_ordens_enviadas"] = _ordens_executadas_sessao
        _estado["cont_llm_evitadas"] = _chamadas_llm_evitadas
        _estado["cont_direcoes"] = dict(_cont_direcoes)
        _contadores_salvos = _snapshot_contadores()
        snap = dict(_estado)
    b2_salvar(ARQUIVO_ESTADO_B2, snap)


def _persistir_contadores():
    """Grava os contadores no B2 só se mudaram desde o último save (no máx. 1 escrita por ciclo)."""
    _restaurar_contadores()
    if _snapshot_contadores() != _contadores_salvos:
        salvar_estado()


# ================= DIÁRIO DE ACERTO E ERRO NOS TRADES (B2) =================
def carregar_licoes_trades():
    global _licoes_cache, _licoes_carregadas
    if _licoes_carregadas:
        return _licoes_cache
    dados = b2_baixar(ARQUIVO_LICOES_B2)
    with _lock_licoes:
        if isinstance(dados, dict):
            _licoes_cache = {
                "padroes_positivos": list(dados.get("padroes_positivos", []))[-25:],
                "alertas_negativos": list(dados.get("alertas_negativos", []))[-25:],
                "total_avaliados": int(dados.get("total_avaliados", 0) or 0),
            }
        _licoes_carregadas = True
    return _licoes_cache


def registrar_licao_trade(resultado_liquido, lado, preco, motivo, custo_taxas=0.0, extras=None, simbolo=None):
    """Salva o que funcionou (lucro líquido) ou falhou (prejuízo líquido / taxa alta) no B2."""
    simbolo = simbolo or BINANCE_SYMBOL
    licoes = carregar_licoes_trades()
    with _lock_licoes:
        licoes["total_avaliados"] = int(licoes.get("total_avaliados", 0)) + 1

        registro = {
            "ts": int(time.time()),
            "simbolo": simbolo,
            "lado": lado,
            "preco": round(float(preco or 0.0), 2),
            "resultado_liquido_usdt": round(float(resultado_liquido), 4),
            "taxas_usdt": round(float(custo_taxas), 4),
            "motivo": str(motivo or "")[:160],
        }
        if isinstance(extras, dict):
            registro.update(extras)

        if resultado_liquido > 0:
            licoes["padroes_positivos"].append(registro)
            licoes["padroes_positivos"] = licoes["padroes_positivos"][-25:]
            nota = f"Padrão positivo ({lado} @ {registro['preco']}): líquido {resultado_liquido:+.4f} USDT"
            tipo_arq, arq_prefixo = "padrao_positivo", "acerto"
            resumo_extra = "Repetir critérios alinhados a esse contexto."
            topico = f"Acerto trade {simbolo} ({lado})"
        else:
            licoes["alertas_negativos"].append(registro)
            licoes["alertas_negativos"] = licoes["alertas_negativos"][-25:]
            nota = (
                f"Como NÃO agir ({lado} @ {registro['preco']}): líquido {resultado_liquido:+.4f} USDT "
                f"(taxas {custo_taxas:+.4f} USDT)"
            )
            tipo_arq, arq_prefixo = "alerta_negativo", "erro"
            resumo_extra = "Evitar entrada apressada ou excesso de giro."
            topico = f"Alerta de erro {simbolo} ({lado})"

        _ultimos_aprendizados_sessao.append(nota)
        if len(_ultimos_aprendizados_sessao) > 12:
            del _ultimos_aprendizados_sessao[:-12]
        snap = json.loads(json.dumps(licoes))

    ts = int(time.time())
    b2_salvar(
        f"estudo_trade/{arq_prefixo}_{ts}.json",
        {
            "topico": topico,
            "resumo": f"{nota}. Motivo: {registro['motivo']}. {resumo_extra}",
            "tipo": tipo_arq,
            "criado_em": ts,
        },
    )
    b2_salvar(ARQUIVO_LICOES_B2, snap)
    log(f"[AutoTrade] {nota}")


def estatisticas_lado(lado):
    """Taxa de acerto e resultado médio líquido dos trades anteriores naquele lado (BUY/SELL)."""
    licoes = carregar_licoes_trades()
    pos = [x for x in licoes.get("padroes_positivos", []) if x.get("lado") == lado]
    neg = [x for x in licoes.get("alertas_negativos", []) if x.get("lado") == lado]
    n = len(pos) + len(neg)
    if n == 0:
        return {"n": 0, "winrate": None, "media": 0.0}
    soma = sum(float(x.get("resultado_liquido_usdt", 0) or 0) for x in pos + neg)
    return {"n": n, "winrate": len(pos) / n, "media": soma / n}


def resumo_licoes_para_prompt():
    licoes = carregar_licoes_trades()
    pos = licoes.get("padroes_positivos", [])[-3:]
    neg = licoes.get("alertas_negativos", [])[-3:]
    partes = []
    if pos:
        partes.append(
            "Padrões POSITIVOS (repetir): "
            + "; ".join(f"{p.get('lado')} {p.get('resultado_liquido_usdt'):+.4f} USDT ({p.get('motivo','')})" for p in pos)
        )
    if neg:
        partes.append(
            "Alertas NEGATIVOS (como NÃO agir): "
            + "; ".join(f"{n.get('lado')} {n.get('resultado_liquido_usdt'):+.4f} USDT ({n.get('motivo','')})" for n in neg)
        )
    for lado in ("BUY", "SELL"):
        e = estatisticas_lado(lado)
        if e["n"] >= 3:
            partes.append(f"Histórico {lado}: {e['n']} trades, acerto {e['winrate']*100:.0f}%, média {e['media']:+.4f} USDT")
    return "\n".join(partes)


# ================= DADOS DIRETO DA BINANCE + BUSCA WEB =================
def buscar_dados_mercado_diretos(simbolo=BINANCE_SYMBOL):
    """Busca preço, variação 24h e funding rate direto dos endpoints públicos da Binance."""
    resumo = []
    try:
        r24 = requests.get(
            f"{BINANCE_BASE_URL}/fapi/v1/ticker/24hr",
            params={"symbol": simbolo},
            timeout=(4, 7),
        )
        if r24.status_code == 200:
            d = r24.json()
            resumo.append(
                f"Binance {simbolo}: preço={d.get('lastPrice')} | var24h={d.get('priceChangePercent')}% | "
                f"máx24h={d.get('highPrice')} | mín24h={d.get('lowPrice')} | vol24h={d.get('volume')}"
            )
    except Exception:
        pass

    try:
        rprem = requests.get(
            f"{BINANCE_BASE_URL}/fapi/v1/premiumIndex",
            params={"symbol": simbolo},
            timeout=(4, 7),
        )
        if rprem.status_code == 200:
            p = rprem.json()
            funding = float(p.get("lastFundingRate", 0.0) or 0.0) * 100.0
            resumo.append(f"Mark={p.get('markPrice')} | FundingRate={funding:+.4f}%")
    except Exception:
        pass

    return " | ".join(resumo)


def buscar_web(consulta):
    dados_diretos = buscar_dados_mercado_diretos()
    partes_base = [dados_diretos] if dados_diretos else []

    if TAVILY_KEY:
        try:
            r = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": TAVILY_KEY,
                    "query": consulta,
                    "max_results": 2,
                    "include_answer": True,
                },
                timeout=(4, 8),
            )
            if r.status_code == 200:
                d = r.json()
                if d.get("answer"):
                    partes_base.append(d["answer"])
                for item in d.get("results", [])[:2]:
                    partes_base.append(f"- {item.get('title','')}: {item.get('content','')[:250]}")
                if partes_base:
                    log("[Web] Dados diretos + Tavily coletados.")
                    return "\n".join(partes_base)
            else:
                log(f"Aviso Tavily: {r.status_code}")
        except Exception as e:
            log(f"Erro Tavily: {e}")

    try:
        q = urllib.parse.quote_plus(consulta)
        r = requests.get(
            f"https://html.duckduckgo.com/html/?q={q}",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=(4, 7),
        )
        if r.status_code == 200:
            titulos = re.findall(r'class="result__a"[^>]*>(.*?)</a>', r.text, re.S)[:2]
            trechos = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)[:2]
            for t, s in zip(titulos, trechos):
                tl = html.unescape(re.sub(r"<.*?>", "", t)).strip()
                sl = html.unescape(re.sub(r"<.*?>", "", s)).strip()
                if tl:
                    partes_base.append(f"- {tl}: {sl}")
    except Exception:
        pass

    if not partes_base:
        partes_base.append(
            "Fontes de referência para estudo de mercado e gráficos: "
            + ", ".join(FONTES_REFERENCIA_CRIPTO)
        )
    return "\n".join(partes_base)


# ================= IAs =================
_gemini_modelo_ativo = None
_gemini_modelos_invalidos = set()
_gemini_bloqueado_ate = 0.0


def _modelo_gemini_valido_para_texto(nome):
    n = nome.lower()
    bloqueados = ("tts", "image", "audio", "realtime", "live", "embedding", "veo", "imagen")
    if any(b in n for b in bloqueados):
        return False
    return any(tag in n for tag in ("flash", "pro", "neon", "hydrogen", "carbon", "argon"))


def _listar_modelos_gemini():
    global _gemini_modelo_ativo
    if _gemini_modelo_ativo and _gemini_modelo_ativo not in _gemini_modelos_invalidos:
        return [_gemini_modelo_ativo]

    candidatos_padrao = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-4-neon",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash",
    ]
    if GEMINI_KEY:
        try:
            r = requests.get(
                f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_KEY}",
                timeout=(3, 6),
            )
            if r.status_code == 200:
                disponiveis = []
                for m in r.json().get("models", []):
                    metodos = m.get("supportedGenerationMethods", [])
                    nome = m.get("name", "").replace("models/", "")
                    if (
                        "generateContent" in metodos
                        and nome not in _gemini_modelos_invalidos
                        and _modelo_gemini_valido_para_texto(nome)
                    ):
                        disponiveis.append(nome)
                priorizados = [c for c in candidatos_padrao if c in disponiveis]
                outros = [d for d in disponiveis if d not in priorizados]
                lista_final = priorizados + outros
                if lista_final:
                    return lista_final
        except Exception:
            pass
    return [c for c in candidatos_padrao if c not in _gemini_modelos_invalidos]


def chamar_gemini(prompt, json_mode=False):
    global _gemini_modelo_ativo, _gemini_bloqueado_ate
    if not GEMINI_KEY:
        return None
    if time.time() < _gemini_bloqueado_ate:
        log("[IA] Gemini em pausa temporária por limite; pulando direto para próxima IA...")
        return None

    for modelo in _listar_modelos_gemini():
        log(f"[IA] Tentando Gemini ({modelo})...")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{modelo}:generateContent?key={GEMINI_KEY}"
        )
        payload = {
            "systemInstruction": {
                "parts": [
                    {
                        "text": "Você é o Zeus. Responda SEMPRE em português do Brasil, de forma clara e direta."
                    }
                ]
            },
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 800},
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        try:
            r = requests.post(url, json=payload, timeout=TIMEOUT_IA)
            if r.status_code == 200:
                _gemini_modelo_ativo = modelo
                cands = r.json().get("candidates", [])
                if cands:
                    txt = "".join(
                        p.get("text", "")
                        for p in cands[0].get("content", {}).get("parts", [])
                    ).strip()
                    if txt:
                        return txt
            elif r.status_code == 404:
                log(f"Aviso Gemini ({modelo}): 404; pulando.")
                _gemini_modelos_invalidos.add(modelo)
                if modelo == _gemini_modelo_ativo:
                    _gemini_modelo_ativo = None
            elif r.status_code == 429:
                log(f"Aviso Gemini ({modelo}): limite 429; pausando Gemini por 120s e tentando próxima IA...")
                _gemini_bloqueado_ate = time.time() + 120
                if modelo == _gemini_modelo_ativo:
                    _gemini_modelo_ativo = None
                return None
            else:
                log(f"Aviso Gemini ({modelo}): {r.status_code}; tentando próxima IA...")
                if modelo == _gemini_modelo_ativo:
                    _gemini_modelo_ativo = None
                return None
        except requests.Timeout:
            log(f"Tempo esgotado no Gemini ({modelo}); pulando para próxima IA...")
            if modelo == _gemini_modelo_ativo:
                _gemini_modelo_ativo = None
        except Exception as e:
            log(f"Erro Gemini ({modelo}): {e}; pulando...")
            if modelo == _gemini_modelo_ativo:
                _gemini_modelo_ativo = None
    return None


def chamar_groq(prompt):
    if not GROQ_KEY:
        return None
    modelos_groq = [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile",
    ]
    for modelo in modelos_groq:
        log(f"[IA] Tentando Groq ({modelo})...")
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": modelo,
                    "messages": [
                        {"role": "system", "content": "Você é o Zeus. Responda sempre em português do Brasil."},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.4,
                },
                timeout=TIMEOUT_IA,
            )
            if r.status_code == 200:
                txt = r.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if txt:
                    return txt
            elif r.status_code == 404:
                log(f"Aviso Groq ({modelo}): 404; tentando próximo modelo Groq...")
            else:
                log(f"Aviso Groq ({modelo}): {r.status_code}; pulando para próxima IA...")
                return None
        except requests.Timeout:
            log(f"Tempo esgotado na Groq ({modelo}); pulando para próxima IA...")
            return None
        except Exception as e:
            log(f"Erro Groq ({modelo}): {e}; pulando...")
            return None
    return None


def chamar_openrouter(prompt):
    if not OPENROUTER_KEY:
        return None
    log("[IA] Tentando OpenRouter (openrouter/free)...")
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "openrouter/free",
                "messages": [
                    {"role": "system", "content": "Você é o Zeus. Responda sempre em português do Brasil."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.4,
            },
            timeout=TIMEOUT_IA,
        )
        if r.status_code == 200:
            txt = r.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
            if txt:
                return txt
        else:
            log(f"Aviso OpenRouter: {r.status_code}; pulando para próxima IA...")
    except requests.Timeout:
        log("Tempo esgotado no OpenRouter; pulando para próxima IA...")
    except Exception as e:
        log(f"Erro OpenRouter: {e}; pulando...")
    return None


def chamar_claude(prompt):
    if not ANTHROPIC_KEY:
        return None
    log("[IA] Tentando Claude...")
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": CLAUDE_MODELO,
                "max_tokens": 800,
                "system": "Você é o Zeus. Responda SEMPRE em português do Brasil, de forma clara e objetiva.",
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=TIMEOUT_IA,
        )
        if r.status_code == 200:
            blocos = r.json().get("content", [])
            txt = "".join(b.get("text", "") for b in blocos if b.get("type") == "text").strip()
            if txt:
                return txt
        else:
            log(f"Aviso Claude: {r.status_code}; pulando para próxima IA...")
    except requests.Timeout:
        log("Tempo esgotado no Claude; pulando para próxima IA...")
    except Exception as e:
        log(f"Erro Claude: {e}; pulando...")
    return None


def chamar_mistral(prompt):
    if not MISTRAL_KEY or not USAR_MISTRAL:
        return None
    log("[IA] Tentando Mistral...")
    try:
        r = requests.post(
            "https://api.mistral.ai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {MISTRAL_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "mistral-small-latest",
                "messages": [
                    {"role": "system", "content": "Responda sempre em português do Brasil."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.4,
            },
            timeout=TIMEOUT_IA,
        )
        if r.status_code == 200:
            return r.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
        elif r.status_code in (401, 402, 403):
            log(f"Aviso Mistral ({r.status_code}): ignorando neste ciclo.")
        else:
            log(f"Aviso Mistral: {r.status_code}; pulando.")
    except requests.Timeout:
        log("Tempo esgotado no Mistral; pulando.")
    except Exception:
        pass
    return None


def chamar_ia(prompt, contexto_web="", json_mode=False):
    prompt_pt = (
        "Responda SEMPRE em português do Brasil, de forma clara e objetiva, "
        "mesmo que o contexto esteja em inglês.\n\n"
        f"{prompt}"
    )

    for provedor in (chamar_gemini, chamar_groq, chamar_openrouter, chamar_claude, chamar_mistral):
        resp = provedor(prompt_pt, json_mode) if provedor == chamar_gemini else provedor(prompt_pt)
        if resp:
            return resp

    log("[IA] Nenhuma IA respondeu a tempo neste ciclo; usando fallback local/web.")
    if json_mode:
        return json.dumps({
            "acao": "WAIT",
            "motivo": "IAs em limite ou lentas; usando critério seguro na Demo",
            "tamanho": 0,
        })

    if contexto_web:
        trecho = contexto_web[:500].replace("\n", " ")
        return (
            "Registro direto de mercado e fontes sem depender de LLM:\n"
            f"{trecho}"
        )

    return None


def extrair_json(texto):
    """Extrai um objeto JSON mesmo que a IA devolva ```json ... ``` ou texto em volta."""
    if not texto:
        return None
    try:
        return json.loads(texto)
    except Exception:
        pass
    try:
        ini, fim = texto.find("{"), texto.rfind("}")
        if ini != -1 and fim > ini:
            return json.loads(texto[ini:fim + 1])
    except Exception:
        pass
    return None


def resumo_provedores():
    ativos = []
    if B2_KEY_ID and B2_APP_KEY and B2_BUCKET:
        ativos.append("B2")
    if GEMINI_KEY:
        ativos.append("Gemini")
    if GROQ_KEY:
        ativos.append("Groq")
    if OPENROUTER_KEY:
        ativos.append("OpenRouter")
    if ANTHROPIC_KEY:
        ativos.append("Claude")
    if MISTRAL_KEY and USAR_MISTRAL:
        ativos.append("Mistral")
    if TAVILY_KEY:
        ativos.append("Tavily")
    if BINANCE_KEY and BINANCE_SECRET:
        ativos.append("BinanceDemo" if BINANCE_USE_DEMO else "Binance")
    return "Zeus ativos: " + (", ".join(ativos) if ativos else "nenhum configurado")


# ================= MÓDULO DE ESTUDO ACUMULATIVO (estudo_trade/ NO B2) =================
def estudar_e_salvar(tema):
    log(f"[Estudo] Buscando e acumulando conhecimento sobre: {tema}")
    estudos_anteriores = buscar_estudos_trade_b2(tema, limite=5, incluir_licoes=False)

    # Evita gastar LLM/web re-estudando um tema já estudado recentemente
    limite_ts = time.time() - ESTUDO_REFRESH_HORAS * 3600
    if any(
        e.get("topico") == tema and int(e.get("criado_em", 0) or 0) > limite_ts
        for e in estudos_anteriores
    ):
        log(f"[Estudo] Tema já estudado nas últimas {ESTUDO_REFRESH_HORAS:.0f}h; pulando (sem chamar LLM/web).")
        return

    base_anterior = "\n".join(
        f"- [{e.get('topico','')}]: {e.get('resumo','')[:320]}"
        for e in estudos_anteriores[:3]
    )
    licoes_txt = resumo_licoes_para_prompt()

    contexto = buscar_web(f"{tema} alavancagem binance futures")
    prompt = (
        f"Você é um trader especialista em futuros e alavancagem controlada. Crie e acumule "
        f"um guia prático e direto em português do Brasil sobre: {tema}.\n"
        "Foque em leitura de gráficos, estrutura de mercado, pontos de entrada/saída, stop loss, "
        "alavancagem segura, impacto de taxas/funding no lucro líquido e prevenção de perdas excessivas.\n"
    )
    if licoes_txt:
        prompt += f"Lições práticas extraídas dos próprios trades:\n{licoes_txt}\n"
    if base_anterior:
        prompt += (
            "Conhecimento já acumulado em estudo_trade/ (preserve o que funciona, corrija falhas e adicione novas camadas):\n"
            f"{base_anterior}\n"
        )
    if contexto:
        prompt += f"Contexto atual e fontes diretas:\n{contexto}\n"

    resp = chamar_ia(prompt, contexto)
    if resp:
        slug = re.sub(r"[^a-z0-9_]+", "", tema.lower().replace(" ", "_"))[:25] or "trade"
        ts = int(time.time())
        dados = {
            "topico": tema,
            "resumo": resp,
            "aprimorado_de_estudo_anterior": bool(base_anterior or licoes_txt),
            "criado_em": ts,
        }
        b2_salvar(f"estudo_trade/{slug}_{ts}.json", dados)
        b2_salvar(f"memoria/{slug}_{ts}.json", dados)

        resumo_curto = _recortar_em_frases(resp, 300)
        _ultimos_aprendizados_sessao.append(f"{tema}: {resumo_curto}")
        if len(_ultimos_aprendizados_sessao) > 12:
            del _ultimos_aprendizados_sessao[:-12]


def rotina_estudo():
    global _ciclos_estudo_rodados
    temas = [
        "Alavancagem na Binance Futures e gestão de risco",
        "Leitura de gráficos: suporte, resistência e rompimentos",
        "Tendência, volume e confirmação de entrada em futuros",
        "Stop loss, take profit e proteção contra liquidação",
        "Estratégias de trade com alavancagem controlada",
    ]
    indice = 0
    while True:
        try:
            _ciclos_estudo_rodados += 1
            tema_escolhido = temas[indice % len(temas)]
            indice += 1
            estudar_e_salvar(tema_escolhido)
        except Exception as e:
            log(f"[Estudo] Erro: {e}")
        time.sleep(TEMPO_ESTUDO)


# ================= BINANCE DEMO =================
def binance_request(method, endpoint, params=None, assinado=True):
    if not BINANCE_KEY or not BINANCE_SECRET:
        return None
    if params is None:
        params = {}
    if assinado:
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = 5000
        query = urllib.parse.urlencode(params)
        sig = hmac.new(BINANCE_SECRET.encode(), query.encode(), hashlib.sha256).hexdigest()
        url = f"{BINANCE_BASE_URL}{endpoint}?{query}&signature={sig}"
    else:
        qs = urllib.parse.urlencode(params)
        url = f"{BINANCE_BASE_URL}{endpoint}" + (f"?{qs}" if qs else "")

    try:
        if method == "GET":
            r = requests.get(url, headers={"X-MBX-APIKEY": BINANCE_KEY}, timeout=(4, 8))
        elif method == "DELETE":
            r = requests.delete(url, headers={"X-MBX-APIKEY": BINANCE_KEY}, timeout=(4, 8))
        else:
            r = requests.post(url, headers={"X-MBX-APIKEY": BINANCE_KEY}, timeout=(4, 8))
        dados = r.json()
        if r.status_code != 200:
            log(f"[Binance] {endpoint} retornou {r.status_code}: {dados}")
        return dados if r.status_code in (200, 400) else None
    except Exception as e:
        log(f"[Binance] Erro em {endpoint}: {e}")
        return None


def consultar_saldo():
    global _saldo_inicial_sessao
    conta = binance_request("GET", "/fapi/v2/account")
    if not conta or "totalWalletBalance" not in conta:
        return None
    saldo_atual = float(conta.get("totalWalletBalance", 0))
    if _saldo_inicial_sessao is None:
        _saldo_inicial_sessao = saldo_atual
    return {
        "saldo": saldo_atual,
        "pnl": float(conta.get("totalUnrealizedProfit", 0)),
        "disponivel": float(conta.get("availableBalance", saldo_atual) or saldo_atual),
    }


def consultar_resultados_binance():
    """Consulta saldo, PnL aberto e ganhos/perdas realizados recentes na Binance Demo."""
    conta = binance_request("GET", "/fapi/v2/account")
    posicoes = binance_request("GET", "/fapi/v2/positionRisk")
    rendimentos = binance_request(
        "GET",
        "/fapi/v1/income",
        {"limit": 1000, "startTime": int((time.time() - 86400) * 1000)},
    )

    if not conta or "totalWalletBalance" not in conta:
        return None

    saldo = float(conta.get("totalWalletBalance", 0.0))
    pnl_aberto = float(conta.get("totalUnrealizedProfit", 0.0))

    ganhos_realizados = 0.0
    perdas_realizadas = 0.0
    taxas_e_funding = 0.0
    itens = []

    if isinstance(rendimentos, list):
        itens = rendimentos
        for item in rendimentos:
            tipo = str(item.get("incomeType", ""))
            valor = float(item.get("income", 0.0) or 0.0)
            if tipo == "REALIZED_PNL":
                if valor > 0:
                    ganhos_realizados += valor
                elif valor < 0:
                    perdas_realizadas += valor
            elif tipo in ("COMMISSION", "FUNDING_FEE"):
                taxas_e_funding += valor

    posicoes_abertas = []
    if isinstance(posicoes, list):
        for p in posicoes:
            qtd = float(p.get("positionAmt", 0.0) or 0.0)
            if qtd != 0:
                pnl_p = float(p.get("unRealizedProfit", 0.0) or 0.0)
                posicoes_abertas.append(
                    f"{p.get('symbol')} {qtd} (PnL: {pnl_p:+.4f} USDT)"
                )

    return {
        "saldo": saldo,
        "pnl_aberto": pnl_aberto,
        "ganhos_realizados": ganhos_realizados,
        "perdas_realizadas": perdas_realizadas,
        "taxas_e_funding": taxas_e_funding,
        "posicoes_abertas": posicoes_abertas,
        "itens": itens,
    }


def _avaliar_mudanca_resultado_realizado(res_binance, preco, ultimo_lado, ultimo_motivo, simbolo=None):
    """Detecta trades FECHADOS (REALIZED_PNL novo), soma as taxas/funding do trade e salva a lição no B2.
    Cada lançamento da Binance é contado uma única vez (por tranId), sem depender da janela móvel de 24h."""
    global _pendente_custos
    simbolo = simbolo or BINANCE_SYMBOL
    if not res_binance:
        return
    corte_ms = int(_inicio_bot_ts * 1000)
    novos = []
    for it in res_binance.get("itens") or []:
        sym = str(it.get("symbol") or "")
        if sym and sym != simbolo:
            continue
        if not sym and simbolo != BINANCE_SYMBOL:  # lançamentos sem símbolo ficam com o principal
            continue
        try:
            ts_ms = int(it.get("time", 0) or 0)
        except Exception:
            ts_ms = 0
        if ts_ms < corte_ms:
            continue
        chave = f"{it.get('tranId')}|{it.get('incomeType')}|{ts_ms}|{it.get('income')}"
        if chave in _income_ids_vistos:
            continue
        _income_ids_vistos.add(chave)
        novos.append(it)

    realizado = 0.0
    custos = 0.0
    for it in novos:
        tipo = str(it.get("incomeType", ""))
        valor = float(it.get("income", 0.0) or 0.0)
        if tipo == "REALIZED_PNL":
            realizado += valor
        elif tipo in ("COMMISSION", "FUNDING_FEE"):
            custos += valor

    pendente = _pendente_custos_sim.get(simbolo, 0.0)
    if realizado == 0.0:
        # só taxa de abertura/funding: acumula (por símbolo) e espera o fechamento do trade
        _pendente_custos_sim[simbolo] = pendente + custos
        return False

    liquido = realizado + custos + pendente
    taxas = custos + pendente
    _pendente_custos_sim[simbolo] = 0.0

    fila = _fechados_pendentes.get(simbolo) or []
    ctx_fechado = fila.pop(0) if fila else None  # contexto do trade que acabou de fechar (preços, motivo, horários)
    estado = carregar_estado()
    lado = estado.get(_k("entrada_lado", simbolo)) or ultimo_lado or "MERCADO"
    entrada_ts = int(estado.get(_k("entrada_ts", simbolo), 0) or 0)
    extras = {
        "score": estado.get(_k("entrada_score", simbolo)),
        "sl_pct": estado.get(_k("sl_pct", simbolo)),
        "tp_pct": estado.get(_k("tp_pct", simbolo)),
        "duracao_min": round((time.time() - entrada_ts) / 60.0, 1) if entrada_ts else None,
        "saida": estado.get(_k("ultimo_motivo_saida", simbolo)),
    }
    registrar_licao_trade(
        resultado_liquido=liquido,
        lado=lado,
        preco=estado.get(_k("entrada_preco", simbolo)) or preco,
        motivo=estado.get(_k("entrada_motivo", simbolo)) or ultimo_motivo or "Fechamento avaliado na Demo",
        custo_taxas=taxas,
        extras=extras,
        simbolo=simbolo,
    )

    _seguro(_registrar_trade_lote_fechado, simbolo, ctx_fechado, realizado, taxas, liquido, estado)

    # Disjuntor: perdas líquidas seguidas pausam novas entradas
    seguidas = int(estado.get("perdas_seguidas", 0) or 0)
    if liquido < 0:
        seguidas += 1
    else:
        seguidas = 0
    mudancas = {"perdas_seguidas": seguidas}
    if seguidas >= MAX_PERDAS_SEGUIDAS:
        mudancas["pausa_ate"] = time.time() + PAUSA_PERDAS_HORAS * 3600
        mudancas["perdas_seguidas"] = 0
        msg = f"⏸️ Zeus pausou novas entradas por {PAUSA_PERDAS_HORAS:.0f}h após {seguidas} perdas líquidas seguidas."
        log(f"[Risco] {msg}")
        enviar_telegram(msg)
    salvar_estado(**mudancas)
    return True


# ================= SINAL TÉCNICO LOCAL (SEM LLM) =================
def _ema(valores, n):
    k = 2.0 / (n + 1.0)
    e = valores[0]
    for v in valores[1:]:
        e = v * k + e * (1.0 - k)
    return e


def _rsi(fechamentos, n=14):
    if len(fechamentos) < n + 1:
        return None
    ganhos = perdas = 0.0
    for i in range(1, n + 1):
        d = fechamentos[i] - fechamentos[i - 1]
        ganhos += max(d, 0.0)
        perdas += max(-d, 0.0)
    mg, mp = ganhos / n, perdas / n
    for i in range(n + 1, len(fechamentos)):
        d = fechamentos[i] - fechamentos[i - 1]
        mg = (mg * (n - 1) + max(d, 0.0)) / n
        mp = (mp * (n - 1) + max(-d, 0.0)) / n
    if mp == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + mg / mp)


def _atr_pct(candles, n=14):
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i][1], candles[i][2], candles[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n or candles[-1][3] <= 0:
        return None
    return (sum(trs[-n:]) / n) / candles[-1][3] * 100.0


def buscar_klines(intervalo, limite=100, simbolo=None):
    """Candles FECHADOS (descarta o último, ainda em formação): lista de (open, high, low, close, volume)."""
    try:
        r = requests.get(
            f"{BINANCE_BASE_URL}/fapi/v1/klines",
            params={"symbol": simbolo or BINANCE_SYMBOL, "interval": intervalo, "limit": limite},
            timeout=(4, 7),
        )
        if r.status_code == 200:
            dados = r.json()
            return [
                (float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                for k in dados[:-1]
            ]
    except Exception:
        pass
    return None


def _funding_atual_pct(simbolo=None):
    try:
        r = requests.get(
            f"{BINANCE_BASE_URL}/fapi/v1/premiumIndex",
            params={"symbol": simbolo or BINANCE_SYMBOL},
            timeout=(4, 7),
        )
        if r.status_code == 200:
            return float(r.json().get("lastFundingRate", 0.0) or 0.0) * 100.0
    except Exception:
        pass
    return None


def _ema200_e_cruzamentos(c1h, janela=24):
    """(EMA200 de 1h, nº de vezes que o preço cruzou a EMA200 nas últimas `janela` horas). (None, 0) sem histórico."""
    if len(c1h) < 200 + janela:
        return None, 0
    k = 2.0 / 201.0
    e = sum(c1h[:200]) / 200.0
    serie = []
    for v in c1h[200:]:
        e = v * k + e * (1.0 - k)
        serie.append(e)
    ult = c1h[-janela:]
    lado_prev, cruz = None, 0
    for v, em in zip(ult, serie[-janela:]):
        lado_atual = 1 if v > em else -1
        if lado_prev is not None and lado_atual != lado_prev:
            cruz += 1
        lado_prev = lado_atual
    return serie[-1], cruz


def calcular_sinal_tecnico(simbolo=None):
    """Score de -4 a +4 (positivo = compra). Usa só dados públicos da Binance: zero custo de LLM.
    Componentes: EMA9/21 em 15m, EMA9/21 em 1h, RSI 15m (zona de tendência) e momentum de 2h."""
    simbolo = simbolo or BINANCE_SYMBOL
    k15 = buscar_klines("15m", 100, simbolo)
    k1h = buscar_klines("1h", 260, simbolo)  # 260 candles: dá histórico para a EMA200 (EMA9/21 seguem nos últimos 100)
    if not k15 or not k1h or len(k15) < 30 or len(k1h) < 30:
        return None
    c15 = [c[3] for c in k15]
    c1h_full = [c[3] for c in k1h]
    c1h = c1h_full[-100:]
    ema9_15, ema21_15 = _ema(c15, 9), _ema(c15, 21)
    ema9_1h, ema21_1h = _ema(c1h, 9), _ema(c1h, 21)
    ema200_1h, cruz_ema200 = _ema200_e_cruzamentos(c1h_full)
    rsi = _rsi(c15, 14)
    atr = _atr_pct(k15, 14)
    if rsi is None or atr is None:
        return None
    mom_2h = (c15[-1] / c15[-9] - 1.0) * 100.0 if len(c15) >= 9 and c15[-9] > 0 else 0.0

    s1 = 1 if ema9_15 > ema21_15 else -1
    s2 = 1 if ema9_1h > ema21_1h else -1
    s3 = 1 if 52 <= rsi <= 68 else (-1 if 32 <= rsi <= 48 else 0)
    s4 = 1 if mom_2h > 0.3 else (-1 if mom_2h < -0.3 else 0)
    score = s1 + s2 + s3 + s4

    # Confirmação por volume: média dos 2 últimos candles fechados vs média dos 20 anteriores
    vols = [c[4] for c in k15]
    vol_ratio = None
    if len(vols) >= 22:
        media_vol = sum(vols[-22:-2]) / 20.0
        if media_vol > 0:
            vol_ratio = (sum(vols[-2:]) / 2.0) / media_vol

    return {
        "score": score,
        "rsi": round(rsi, 1),
        "atr_pct": round(atr, 3),
        "mom_2h_pct": round(mom_2h, 3),
        "tendencia_1h": "alta" if s2 > 0 else "baixa",
        "funding_pct": _funding_atual_pct(simbolo),
        "componentes": {"ema15m": s1, "ema1h": s2, "rsi": s3, "mom2h": s4},
        "tend_15m": s1,
        "tend_1h": s2,
        "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "preco": c15[-1],
        "ema200_1h": round(ema200_1h, 4) if ema200_1h is not None else None,
        "cruz_ema200": cruz_ema200,
    }


def analisar_watchlist():
    """Lê o sinal dos outros contratos USDT-M da watchlist (ordens neles só com OPERAR_WATCHLIST); ordena os mais fortes."""
    resultados = []
    simbolos = _watchlist_outros()
    for simbolo in simbolos:
        sinal = calcular_sinal_tecnico(simbolo)
        if not sinal:
            continue
        av = _avaliar_direcoes(sinal)
        resultados.append({"simbolo": simbolo, "sinal": sinal, "direcao": av["direcao"]})
    resultados.sort(key=lambda x: abs(x["sinal"].get("score", 0)), reverse=True)
    return resultados


def resumo_watchlist(resultados):
    if not resultados:
        return "Watchlist: sem dados suficientes nos outros ativos."
    partes = []
    for item in resultados:
        sig = item["sinal"]
        partes.append(
            f"{item['simbolo']} {item['direcao']} ({sig['score']:+d}/4, RSI {sig['rsi']}, ATR {sig['atr_pct']}%)"
        )
    rotulo = (
        "Watchlist (operável: pode abrir/gerir posição, dentro dos limites de posições e margem)"
        if _multi_ativo_ativo() else
        "Watchlist (somente análise; ordens continuam restritas ao símbolo principal)"
    )
    return rotulo + ": " + " | ".join(partes)


_NOMES_COMPONENTES = (("ema15m", "EMA 15m"), ("ema1h", "EMA 1h"), ("rsi", "RSI"), ("mom2h", "Mom 2h"))


def _nome_direcao(lado):
    """BUY -> LONG, SELL -> SHORT (a ordem enviada à Binance continua BUY/SELL)."""
    return {"BUY": "LONG", "SELL": "SHORT"}.get(lado, "WAIT")


def _avaliar_direcoes(sinal):
    """Avalia o mercado nas duas direções com o mesmo critério (simétrico):
    score >= +SCORE_MIN -> LONG | score <= -SCORE_MIN -> SHORT | caso contrário WAIT (zona neutra, sem LLM)."""
    if not sinal:
        return None
    score = int(sinal["score"])
    if score >= SCORE_MIN:
        direcao, lado = "LONG", "BUY"
    elif score <= -SCORE_MIN:
        direcao, lado = "SHORT", "SELL"
    else:
        direcao, lado = "WAIT", None
    comp = sinal.get("componentes") or {}
    detalhe = " | ".join(f"{nome} {comp[k]:+d}" for k, nome in _NOMES_COMPONENTES if k in comp)
    return {"direcao": direcao, "lado": lado, "score": score, "detalhe": detalhe}


def _anotar_decisao(decisao, av):
    """Grava na decisão a direção avaliada (pelo score) e a acionada (pela ação), para logs e relatórios."""
    acao = str(decisao.get("acao", "WAIT")).upper()
    decisao["direcao_avaliada"] = av["direcao"] if av else "WAIT"
    decisao["score"] = av["score"] if av else None
    decisao["direcao"] = {"BUY": "LONG", "SELL": "SHORT", "FECHAR": "FECHAR"}.get(acao, "WAIT")
    sim = decisao.get("simbolo")
    motivo = str(decisao.get("motivo", ""))
    if sim and sim != BINANCE_SYMBOL and not motivo.startswith(f"[{sim}]"):
        decisao["motivo"] = f"[{sim}] {motivo}"  # deixa claro em qual par a decisão vale
    return decisao


def _resumo_direcao(decisao):
    sc = decisao.get("score")
    sc_txt = f"{sc:+d}" if isinstance(sc, int) else "n/d"
    sim = decisao.get("simbolo")
    sufixo = f" em {sim}" if sim and sim != BINANCE_SYMBOL else ""
    return f"avaliado {decisao.get('direcao_avaliada', 'WAIT')} (score {sc_txt}) -> acionado {decisao.get('direcao', 'WAIT')}{sufixo}"


def _concluir_ciclo(decisao, av):
    """Fecha o ciclo: anota direção/score, conta a avaliação, guarda o último sinal e registra no log."""
    _anotar_decisao(decisao, av)
    if av:
        _cont_direcoes[av["direcao"]] += 1
    _ultimo_sinal_info.update({
        "resumo": _resumo_direcao(decisao),
        "detalhe": av["detalhe"] if av else "",
        "motivo": str(decisao.get("motivo", ""))[:140],
        "ts": int(time.time()),
    })
    log(f"[Trade] Direção: {_resumo_direcao(decisao)} | {av['detalhe'] if av else 'sem sinal técnico'} | {str(decisao.get('motivo', ''))[:160]}")
    return decisao


def _vetos_sinal(lado, sinal):
    """Condições que impedem a entrada mesmo com score alto (custo, esticado, mercado morto)."""
    piso_atr = max(MIN_ATR_PCT, FATOR_TAXA_MIN * _custo_total_taxas_pct())  # movimento típico >= 2x o custo ida+volta
    if sinal["atr_pct"] < piso_atr:
        return f"volatilidade baixa demais (ATR {sinal['atr_pct']}% < {piso_atr:.2f}%): não cobre as taxas"
    if EXIGIR_TENDENCIA_ALINHADA:
        dirn = 1 if lado == "BUY" else -1
        if sinal.get("tend_15m") != dirn or sinal.get("tend_1h") != dirn:
            return "tendência 15m/1h não alinhada com a direção da entrada"
    e200 = sinal.get("ema200_1h")
    if EXIGIR_EMA200_1H and e200:
        preco_ref = sinal.get("preco") or 0.0
        if sinal.get("cruz_ema200", 0) >= EMA200_CRUZAMENTOS_MAX:
            return (f"mercado lateral: preço cruzou a EMA200 de 1h {sinal['cruz_ema200']}x nas últimas 24h "
                    f"(>= {EMA200_CRUZAMENTOS_MAX})")
        if lado == "BUY" and preco_ref <= e200:
            return f"preço abaixo da EMA200 de 1h ({e200:.2f}): LONG contra o regime"
        if lado == "SELL" and preco_ref >= e200:
            return f"preço acima da EMA200 de 1h ({e200:.2f}): SHORT contra o regime"
    vr = sinal.get("vol_ratio")
    if vr is not None and vr < VOL_RATIO_MIN:
        return f"volume fraco (x{vr:.2f} da média < x{VOL_RATIO_MIN:.2f}): movimento sem confirmação"
    if lado == "BUY" and sinal["rsi"] >= 75:
        return f"RSI esticado ({sinal['rsi']}): evitando comprar topo"
    if lado == "SELL" and sinal["rsi"] <= 25:
        return f"RSI esticado ({sinal['rsi']}): evitando vender fundo"
    f = sinal.get("funding_pct")
    if f is not None:
        if lado == "BUY" and f > FUNDING_VETO_PCT:
            return f"funding {f:+.4f}% caro para comprado"
        if lado == "SELL" and f < -FUNDING_VETO_PCT:
            return f"funding {f:+.4f}% caro para vendido"
        adverso = f if lado == "BUY" else -f
        if adverso >= FUNDING_GUARDA_PCT:  # funding contra o lado e cobrança iminente: espera passar
            agora_utc = time.gmtime()
            min_cobranca = 480 - ((agora_utc.tm_hour % 8) * 60 + agora_utc.tm_min)
            if min_cobranca <= FUNDING_GUARDA_MIN:
                return f"funding {f:+.4f}% contra {lado} será cobrado em {min_cobranca} min"
    return None


def _custo_total_taxas_pct(lado=None, funding_pct=None, entrada_limit=None):
    """Custo estimado (% do notional) de abrir + fechar + margem de funding.
    Entrada via LIMIT post-only paga maker; a saída é estimada como taker (cenário conservador: stop é a mercado)."""
    if entrada_limit is None:
        entrada_limit = ENTRADA_LIMIT
    entrada = TAXA_MAKER_PCT if entrada_limit else (TAXA_TAKER_PCT + SLIPPAGE_PCT)
    saida = TAXA_TAKER_PCT + SLIPPAGE_PCT
    funding = FUNDING_MARGEM_PCT
    if lado and funding_pct is not None:
        adverso = funding_pct if lado == "BUY" else -funding_pct
        if adverso > 0:  # funding a pagar: embute os períodos de 8h possíveis dentro do tempo máximo de posição
            funding += adverso * max(1, math.ceil(MAX_HOLD_HORAS / 8.0))
    return entrada + saida + funding


def _planejar_stop_alvo(atr_pct, lado=None, funding_pct=None):
    """Stop adaptativo à volatilidade e alvo = stop x RR (RR >= 1:1,8). Só vale entrar se o alvo cobre N x o custo total."""
    sl = min(STOP_MAX_PCT, max(STOP_MIN_PCT, ATR_STOP_MULT * atr_pct))
    tp = sl * ALVO_RR
    custo_total = _custo_total_taxas_pct(lado, funding_pct)
    ok = tp >= FATOR_TAXA_MIN * custo_total and tp >= sl * RR_MINIMO - 1e-9
    return sl, tp, custo_total, ok


# ================= POSIÇÃO / ORDENS =================
# ---- Multi-ativo: chaves de estado por símbolo, listas de símbolos e filtros por símbolo ----
def _k(chave, simbolo=None):
    """Chave do estado por símbolo. O símbolo principal mantém as chaves originais (compatível com o B2 atual);
    os demais usam o sufixo @SIMBOLO, evitando misturar dados entre pares."""
    simbolo = simbolo or BINANCE_SYMBOL
    return chave if simbolo == BINANCE_SYMBOL else f"{chave}@{simbolo}"


def _salvar_pos(simbolo, **campos):
    """salvar_estado() para campos de posição/cooldown de UM símbolo."""
    salvar_estado(**{_k(c, simbolo): v for c, v in campos.items()})


def _watchlist_outros():
    return [s for s in WATCHLIST_SYMBOLS if s != BINANCE_SYMBOL][:WATCHLIST_MAX]


def _multi_ativo_ativo():
    """Execução multi-par: só com OPERAR_WATCHLIST=true, fora do modo de teste e com outros ativos na watchlist."""
    return OPERAR_WATCHLIST and not TESTE_AUTO_DEMO and bool(_watchlist_outros())


def _simbolos_operaveis():
    return [BINANCE_SYMBOL] + (_watchlist_outros() if _multi_ativo_ativo() else [])


def _simbolos_gerenciados():
    """Operáveis + qualquer símbolo que ainda tenha proteção registrada no estado (nunca abandona posição aberta)."""
    lista = list(_simbolos_operaveis())
    estado = carregar_estado()
    for chave, valor in list(estado.items()):
        if "@" in chave and valor and chave.split("@", 1)[0] in ("stop_ex", "tp_ex"):
            s = chave.split("@", 1)[1]
            if s and s not in lista:
                lista.append(s)
    return lista


def _filtros_simbolo(simbolo=None):
    """Filtros reais do símbolo (casas de qty/preço, tick, notional mínimo). Para o principal, cai nos valores
    padrão/ambiente enquanto o exchangeInfo não foi lido; para os demais, None (nunca usa dados de outro par)."""
    simbolo = simbolo or BINANCE_SYMBOL
    f = _filtros_cache.get(simbolo)
    if f:
        return f
    if simbolo == BINANCE_SYMBOL:
        return {"qty_dec": BINANCE_QTY_DECIMALS, "preco_dec": BINANCE_PRICE_DECIMALS,
                "notional": BINANCE_MIN_NOTIONAL, "tick": _tick_size, "step": None}
    return None


def _preco_atual(simbolo=None):
    t = binance_request("GET", "/fapi/v1/ticker/price", {"symbol": simbolo or BINANCE_SYMBOL}, assinado=False)
    try:
        return float(t["price"])
    except Exception:
        return 0.0


def _spread_pct(simbolo):
    """Spread bid/ask em % (None se indisponível). Spread largo é custo escondido na entrada e na saída."""
    r = binance_request("GET", "/fapi/v1/ticker/bookTicker", {"symbol": simbolo}, assinado=False)
    try:
        bid, ask = float(r["bidPrice"]), float(r["askPrice"])
        return (ask - bid) / ((ask + bid) / 2.0) * 100.0 if bid > 0 and ask > 0 else None
    except (TypeError, KeyError, ValueError):
        return None


def _calcular_quantidade_demo(saldo_usdt, preco, stop_pct=None, simbolo=None):
    """Tamanho da posição: margem <= MAX_CAPITAL_PCT (10%) do capital disponível, com alavancagem LEVERAGE (4x)
    aplicada sobre essa margem (notional máx. = capital x 10% x 4). Usa os filtros do próprio símbolo e confere a
    distância de liquidação. Retorna 0.0 se o notional mínimo da Binance não couber dentro do teto."""
    f = _filtros_simbolo(simbolo)
    if f is None or preco <= 0 or saldo_usdt <= 0:
        return 0.0
    min_notional, qty_dec = f["notional"], f["qty_dec"]
    alav = float(LEVERAGE)
    if stop_pct and stop_pct > 0:
        dist_liq_pct = 100.0 / alav - 1.0  # estimativa conservadora da distância até a liquidação (isolada)
        if stop_pct * LIQ_BUFFER_FATOR >= dist_liq_pct:
            return 0.0
    teto_notional = saldo_usdt * MAX_CAPITAL_PCT * alav * (_seguro(_fator_risco) or 1.0)  # risk-off: 50% após sequência ruim
    if teto_notional < min_notional:
        return 0.0
    fator = 10 ** qty_dec
    qtd = math.floor(teto_notional / preco * fator) / fator
    if qtd * preco < min_notional:  # arredonda para cima só se ainda couber no teto
        qtd = math.ceil(min_notional / preco * fator) / fator
        if qtd * preco > teto_notional:
            return 0.0
    return qtd if qtd > 0 else 0.0


def _montar_posicao(p):
    qtd = float(p.get("positionAmt", 0.0) or 0.0)
    if qtd == 0:
        return None
    mark = float(p.get("markPrice", 0.0) or 0.0)
    try:
        alav = float(p.get("leverage") or 0.0)
    except (TypeError, ValueError):
        alav = 0.0
    if alav <= 0:
        alav = float(LEVERAGE)
    return {
        "simbolo": p.get("symbol"),
        "qtd": qtd,
        "entrada": float(p.get("entryPrice", 0.0) or 0.0),
        "mark": mark,
        "pnl_nr": float(p.get("unRealizedProfit", 0.0) or 0.0),
        "margem": abs(qtd) * mark / alav,  # margem usada (USDT) = notional / alavancagem
    }


def _posicao_atual_simbolo(simbolo=None):
    simbolo = simbolo or BINANCE_SYMBOL
    posicoes = binance_request("GET", "/fapi/v2/positionRisk", {"symbol": simbolo})
    if isinstance(posicoes, list):
        for p in posicoes:
            if p.get("symbol") == simbolo:
                return float(p.get("positionAmt", 0.0) or 0.0)
    return 0.0


def _posicao_detalhe(simbolo=None):
    simbolo = simbolo or BINANCE_SYMBOL
    posicoes = binance_request("GET", "/fapi/v2/positionRisk", {"symbol": simbolo})
    if isinstance(posicoes, list):
        for p in posicoes:
            if p.get("symbol") == simbolo:
                return _montar_posicao(p)
    return None


def _posicoes_abertas():
    """Todas as posições abertas dos símbolos gerenciados, numa única chamada. None se a Binance não respondeu
    (falha de API nunca é lida como 'sem posições')."""
    posicoes = binance_request("GET", "/fapi/v2/positionRisk")
    if not isinstance(posicoes, list):
        return None
    permitidos = set(_simbolos_gerenciados())
    abertas = []
    for p in posicoes:
        if p.get("symbol") in permitidos:
            pos = _montar_posicao(p)
            if pos:
                abertas.append(pos)
    return abertas


def garantir_alavancagem(simbolo=None, forcar=False):
    """Configura a alavancagem fixa (LEVERAGE) via API. Com forcar=True reenvia sempre (usado antes de cada entrada).
    Retorna True só se a Binance confirmou a alavancagem esperada."""
    global _alavancagem_ok
    simbolo = simbolo or BINANCE_SYMBOL
    if simbolo in _alavancagem_simbolos and not forcar:
        return True
    r = binance_request("POST", "/fapi/v1/leverage", {"symbol": simbolo, "leverage": LEVERAGE})
    try:
        ok = isinstance(r, dict) and int(float(r.get("leverage"))) == LEVERAGE
    except (TypeError, ValueError):
        ok = False
    if ok:
        _alavancagem_simbolos.add(simbolo)
        if simbolo == BINANCE_SYMBOL:
            _alavancagem_ok = True
    else:
        log(f"[Binance] Não consegui confirmar alavancagem {LEVERAGE}x em {simbolo}: {str(r)[:120]}")
    return ok


def enviar_ordem(lado, qtd, reduce_only=False, simbolo=None):
    """Envia ordem a mercado. Só conta como executada se a Binance devolver orderId."""
    global _ordens_executadas_sessao
    simbolo = simbolo or BINANCE_SYMBOL
    f = _filtros_simbolo(simbolo)
    if f is None:
        return {"erro": f"filtros de {simbolo} indisponíveis"}, False
    with _lock_ordens:
        garantir_alavancagem(simbolo)
        params = {
            "symbol": simbolo,
            "side": lado,
            "type": "MARKET",
            "quantity": f"{qtd:.{f['qty_dec']}f}",
        }
        if reduce_only:
            params["reduceOnly"] = "true"
        ordem = binance_request("POST", "/fapi/v1/order", params)
        ok = isinstance(ordem, dict) and bool(ordem.get("orderId"))
        if ok:
            _ordens_executadas_sessao += 1
        return ordem, ok


def _estado_ordem(order_id, simbolo=None):
    st = binance_request("GET", "/fapi/v1/order", {"symbol": simbolo or BINANCE_SYMBOL, "orderId": order_id})
    return st if isinstance(st, dict) and st.get("status") else None


def enviar_ordem_limit(lado, qtd, reduce_only=False, fallback_market=False, espera_seg=None, simbolo=None):
    """Ordem LIMIT post-only (GTX) no melhor bid/ask para pagar taxa maker. Espera até espera_seg; o que não executar
    é cancelado e, só se fallback_market=True, completado a mercado. Retorna (ordem, ok, qtd_executada)."""
    global _ordens_executadas_sessao
    simbolo = simbolo or BINANCE_SYMBOL
    f = _filtros_simbolo(simbolo)
    if f is None:
        return {"erro": f"filtros de {simbolo} indisponíveis"}, False, 0.0
    espera = LIMIT_ESPERA_SEG if espera_seg is None else espera_seg
    fator = 10 ** f["qty_dec"]
    with _lock_ordens:
        garantir_alavancagem(simbolo)
        book = binance_request("GET", "/fapi/v1/ticker/bookTicker", {"symbol": simbolo}, assinado=False)
        try:
            preco_lim = float(book["bidPrice"] if lado == "BUY" else book["askPrice"])
        except Exception:
            preco_lim = 0.0

        ordem, executado = None, 0.0
        if preco_lim > 0:
            params = {
                "symbol": simbolo, "side": lado, "type": "LIMIT", "timeInForce": "GTX",
                "quantity": f"{qtd:.{f['qty_dec']}f}", "price": f"{preco_lim:.{f['preco_dec']}f}",
            }
            if reduce_only:
                params["reduceOnly"] = "true"
            ordem = binance_request("POST", "/fapi/v1/order", params)
            oid = ordem.get("orderId") if isinstance(ordem, dict) else None
            if oid:
                finais = ("FILLED", "CANCELED", "EXPIRED", "REJECTED")
                fim = time.time() + max(0, espera)
                st = ordem
                while True:
                    st = _estado_ordem(oid, simbolo) or st
                    if str(st.get("status", "")) in finais or time.time() >= fim:
                        break
                    time.sleep(2)
                if str(st.get("status", "")) not in finais:
                    binance_request("DELETE", "/fapi/v1/order", {"symbol": simbolo, "orderId": oid})
                    st = _estado_ordem(oid, simbolo) or st
                try:
                    executado = float(st.get("executedQty", 0) or 0)
                except (TypeError, ValueError):
                    executado = 0.0
                ordem = st
                if executado > 0:
                    _ordens_executadas_sessao += 1

        restante = math.floor(max(0.0, qtd - executado) * fator + 1e-9) / fator
        ok_m = False
        if restante > 0 and fallback_market:
            ordem_m, ok_m = enviar_ordem(lado, restante, reduce_only=reduce_only, simbolo=simbolo)
            if ok_m:
                executado += restante
                ordem = ordem_m
        completo = (restante <= 0) or ok_m
        ok = completo if reduce_only else executado > 0
        return ordem, ok, executado


def _seguro(fn, *args, **kwargs):
    """Executa uma rotina auxiliar sem nunca derrubar o ciclo de trade."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        log(f"[Proteção] Erro em {getattr(fn, '__name__', 'rotina')}: {e}")
        return None


# ---------- Filtros reais do símbolo (tick, step, notional mínimo) ----------
def _decimais_de_passo(x):
    s = f"{float(x):.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


def carregar_filtros_exchange(forcar=False, simbolo=None):
    """Lê o exchangeInfo do símbolo e guarda casas decimais de quantidade/preço, tick e notional mínimo.
    Cada par tem seus próprios filtros. Para o símbolo principal, também atualiza as variáveis globais legadas.
    Se a leitura falhar, mantém o que havia e tenta de novo em ~10 min."""
    global BINANCE_QTY_DECIMALS, BINANCE_PRICE_DECIMALS, BINANCE_MIN_NOTIONAL, _tick_size, _filtros_ts
    simbolo = simbolo or BINANCE_SYMBOL
    agora = time.time()
    if not forcar and agora - _filtros_ts_sim.get(simbolo, 0.0) < FILTROS_REFRESH_HORAS * 3600:
        return False
    _filtros_ts_sim[simbolo] = agora - FILTROS_REFRESH_HORAS * 3600 + 600  # se falhar, nova tentativa em ~10 min
    if simbolo == BINANCE_SYMBOL:
        _filtros_ts = _filtros_ts_sim[simbolo]
    info = binance_request("GET", "/fapi/v1/exchangeInfo", {"symbol": simbolo}, assinado=False)
    if not isinstance(info, dict):
        return False
    for s in info.get("symbols", []):
        if s.get("symbol") != simbolo:
            continue
        tick = step = notional = None
        for flt in s.get("filters", []):
            t = flt.get("filterType")
            try:
                if t == "PRICE_FILTER":
                    tick = float(flt.get("tickSize"))
                elif t == "LOT_SIZE":
                    step = float(flt.get("stepSize"))
                elif t == "MIN_NOTIONAL":
                    notional = float(flt.get("notional") or flt.get("minNotional"))
            except (TypeError, ValueError):
                pass
        if not (tick and tick > 0 and step and step > 0):
            return False
        novo_qty, novo_preco = _decimais_de_passo(step), _decimais_de_passo(tick)
        if not (0 <= novo_qty <= 8 and 0 <= novo_preco <= 8):
            return False
        anterior = _filtros_cache.get(simbolo)
        if not (notional and notional > 0):
            notional = anterior["notional"] if anterior else BINANCE_MIN_NOTIONAL
        novo = {"qty_dec": novo_qty, "preco_dec": novo_preco, "notional": notional, "tick": tick, "step": step}
        _filtros_cache[simbolo] = novo
        if simbolo == BINANCE_SYMBOL:
            BINANCE_QTY_DECIMALS, BINANCE_PRICE_DECIMALS, _tick_size = novo_qty, novo_preco, tick
            BINANCE_MIN_NOTIONAL = notional
        _filtros_ts_sim[simbolo] = agora
        if simbolo == BINANCE_SYMBOL:
            _filtros_ts = agora
        if novo != anterior:
            log(f"[Filtros] {simbolo}: qty {novo_qty} casas, preço {novo_preco} casas (tick {tick}), notional mín. {notional}")
        return True
    return False


# ---------- Proteção real na Binance (stop + alvo), por símbolo ----------
def _fmt_preco(p, simbolo=None):
    f = _filtros_simbolo(simbolo)
    if f is None:
        return None
    tick = f["tick"] if f.get("tick") and f["tick"] > 0 else 0.1
    return f"{round(p / tick) * tick:.{f['preco_dec']}f}"


def _preco_nivel(entrada, direcao, nivel_pct):
    """Preço correspondente a um nível de resultado em % (positivo = lucro, negativo = prejuízo) para a direção."""
    return entrada * (1.0 + direcao * nivel_pct / 100.0)


def _posicao_zerada_confirmada(simbolo=None):
    """True só se a Binance respondeu e a posição realmente está zerada (falha de API não conta como zero)."""
    simbolo = simbolo or BINANCE_SYMBOL
    posicoes = binance_request("GET", "/fapi/v2/positionRisk", {"symbol": simbolo})
    if not isinstance(posicoes, list):
        return False
    for p in posicoes:
        if p.get("symbol") == simbolo and abs(float(p.get("positionAmt", 0.0) or 0.0)) > 0:
            return False
    return True


def _colocar_stop_exchange(direcao, preco_stop, simbolo=None):
    """STOP_MARKET que fecha a posição inteira (closePosition) pelo preço de referência (mark).
    Conditional orders de futuros usam a Algo Order API; se ela não existir no ambiente, tenta o endpoint antigo."""
    simbolo = simbolo or BINANCE_SYMBOL
    lado_ord = "SELL" if direcao > 0 else "BUY"
    px = _fmt_preco(preco_stop, simbolo)
    if px is None:
        return None
    r = binance_request("POST", "/fapi/v1/algoOrder", {
        "algoType": "CONDITIONAL", "symbol": simbolo, "side": lado_ord, "type": "STOP_MARKET",
        "triggerPrice": px, "closePosition": "true", "workingType": "MARK_PRICE",
    })
    if isinstance(r, dict) and r.get("algoId"):
        return {"id": r["algoId"], "algo": True, "preco": px}
    r2 = binance_request("POST", "/fapi/v1/order", {
        "symbol": simbolo, "side": lado_ord, "type": "STOP_MARKET",
        "stopPrice": px, "closePosition": "true", "workingType": "MARK_PRICE",
    })
    if isinstance(r2, dict) and r2.get("orderId"):
        return {"id": r2["orderId"], "algo": False, "preco": px}
    log(f"[Proteção] Stop na exchange não aceito em {simbolo} {px}: {str(r)[:100]} | {str(r2)[:100]}")
    return None


def _colocar_tp_exchange(direcao, qtd, preco_tp, simbolo=None):
    """Alvo como LIMIT reduce-only parado no livro: executa como maker (taxa menor) e sem derrapagem."""
    simbolo = simbolo or BINANCE_SYMBOL
    f = _filtros_simbolo(simbolo)
    px = _fmt_preco(preco_tp, simbolo)
    if f is None or px is None:
        return None
    lado_ord = "SELL" if direcao > 0 else "BUY"
    r = binance_request("POST", "/fapi/v1/order", {
        "symbol": simbolo, "side": lado_ord, "type": "LIMIT", "timeInForce": "GTC",
        "quantity": f"{abs(qtd):.{f['qty_dec']}f}", "price": px, "reduceOnly": "true",
    })
    if isinstance(r, dict) and r.get("orderId"):
        return {"id": r["orderId"], "algo": False, "preco": px}
    log(f"[Proteção] Alvo na exchange não aceito em {simbolo} {px}: {str(r)[:120]}")
    return None


def _cancelar_ordem_protecao(ref, simbolo=None):
    if not ref or not ref.get("id"):
        return
    if ref.get("algo"):
        binance_request("DELETE", "/fapi/v1/algoOrder", {"algoId": ref["id"]})
    else:
        binance_request("DELETE", "/fapi/v1/order", {"symbol": simbolo or BINANCE_SYMBOL, "orderId": ref["id"]})


def _limpar_ordens_protecao(force=False, simbolo=None):
    """Cancela as ordens abertas DO SÍMBOLO (stop, alvo, restos) e zera o registro dele no estado."""
    simbolo = simbolo or BINANCE_SYMBOL
    est = carregar_estado()
    armado = bool(est.get(_k("stop_ex", simbolo)) or est.get(_k("tp_ex", simbolo)))
    if not force and not armado:
        return
    binance_request("DELETE", "/fapi/v1/allOpenOrders", {"symbol": simbolo})
    binance_request("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": simbolo})
    if armado or est.get(_k("stop_ex_pct", simbolo)) is not None:
        _salvar_pos(simbolo, stop_ex=None, tp_ex=None, stop_ex_pct=None)


def armar_protecoes_exchange(pos=None, sl_pct=None, tp_pct=None, nivel_stop_pct=None, simbolo=None):
    """Depois da entrada, deixa stop e alvo reais na Binance, calculados sobre o preço médio real de entrada."""
    if not PROTECAO_EXCHANGE:
        return False
    simbolo = simbolo or (pos.get("simbolo") if isinstance(pos, dict) else None) or BINANCE_SYMBOL
    if _filtros_simbolo(simbolo) is None:
        carregar_filtros_exchange(True, simbolo)
        if _filtros_simbolo(simbolo) is None:
            log(f"[Proteção] Sem filtros de {simbolo}; proteção na exchange não armada (guarda local segue ativa).")
            return False
    with _lock_ordens:
        pos = pos or _posicao_detalhe(simbolo)
        if not pos or pos["entrada"] <= 0:
            return False
        est = carregar_estado()
        sl = float(sl_pct or est.get(_k("sl_pct", simbolo)) or STOP_MIN_PCT * 2)
        tp = float(tp_pct or est.get(_k("tp_pct", simbolo)) or sl * ALVO_RR)
        direcao = 1 if pos["qtd"] > 0 else -1
        nivel = float(nivel_stop_pct) if nivel_stop_pct is not None else -sl
        _limpar_ordens_protecao(force=True, simbolo=simbolo)
        stop = _colocar_stop_exchange(direcao, _preco_nivel(pos["entrada"], direcao, nivel), simbolo)
        alvo = (_colocar_tp_exchange(direcao, pos["qtd"], _preco_nivel(pos["entrada"], direcao, tp), simbolo)
                if PROTECAO_TP_EXCHANGE else None)
        _salvar_pos(simbolo, stop_ex=stop, tp_ex=alvo, stop_ex_pct=(nivel if stop else None))
        nome = "LONG" if direcao > 0 else "SHORT"
        pre = f"{simbolo} " if simbolo != BINANCE_SYMBOL else ""
        if stop or alvo:
            msg = (f"🛡️ Proteção na Binance ({pre}{nome} {pos['qtd']}): stop {stop['preco'] if stop else 'NÃO ARMADO'} | "
                   f"alvo {alvo['preco'] if alvo else ('sem alvo fixo (degraus)' if not PROTECAO_TP_EXCHANGE else 'NÃO ARMADO')}")
            log(f"[Proteção] {msg}")
            enviar_telegram(msg)
        else:
            log(f"[Proteção] Nenhuma ordem de proteção aceita em {simbolo}; a guarda local (a cada 60s) continua cuidando da posição.")
        return bool(stop)


def _stop_movel_pct(pico, sl, tp, direcao):
    """Nível mínimo de resultado (%) abaixo do qual o stop móvel fecha; None enquanto o gatilho não foi atingido.
    Gatilho: pico >= BE_GATILHO_FRACAO x alvo. Depois sobe p/ o equilíbrio (custo+folga) e acompanha o pico a
    TRAIL_FRACAO_STOP x stop de distância, sem nunca ficar abaixo do equilíbrio."""
    if tp <= 0 or pico < tp * BE_GATILHO_FRACAO:
        return None
    lado = "BUY" if direcao > 0 else "SELL"
    equilibrio = _custo_total_taxas_pct(lado) + BE_FOLGA_PCT
    return max(equilibrio, pico - sl * TRAIL_FRACAO_STOP)


def _atualizar_stop_exchange(pos, stop_mov, simbolo=None):
    """Sobe o stop na Binance quando o stop móvel melhora; coloca o novo antes de cancelar o antigo (nunca fica sem stop)."""
    simbolo = simbolo or pos.get("simbolo") or BINANCE_SYMBOL
    est = carregar_estado()
    ref = est.get(_k("stop_ex", simbolo))
    if not ref or stop_mov is None:
        return False
    atual = est.get(_k("stop_ex_pct", simbolo))
    atual = float(atual) if atual is not None else -float(est.get(_k("sl_pct", simbolo)) or STOP_MIN_PCT * 2)
    if stop_mov < atual + STOP_MOVE_STEP_PCT:
        return False
    direcao = 1 if pos["qtd"] > 0 else -1
    px = _preco_nivel(pos["entrada"], direcao, stop_mov)
    if direcao * (pos["mark"] - px) <= 0:  # preço já passou do nível: a guarda local fecha
        return False
    novo = _colocar_stop_exchange(direcao, px, simbolo)
    if not novo:
        return False
    _cancelar_ordem_protecao(ref, simbolo)
    _salvar_pos(simbolo, stop_ex=novo, stop_ex_pct=stop_mov)
    log(f"[Proteção] Stop de {simbolo} movido na Binance para {novo['preco']} ({stop_mov:+.2f}% sobre a entrada).")
    return True


def _protecao_comprometida(est, simbolo=None):
    simbolo = simbolo or BINANCE_SYMBOL
    ruins = ("CANCELED", "CANCELLED", "EXPIRED", "REJECTED")
    ref, tp = est.get(_k("stop_ex", simbolo)), est.get(_k("tp_ex", simbolo))
    if ref and ref.get("id"):
        if ref.get("algo"):
            r = binance_request("GET", "/fapi/v1/algoOrder", {"algoId": ref["id"]})
            status = r.get("algoStatus") if isinstance(r, dict) else None
        else:
            st = _estado_ordem(ref["id"], simbolo)
            status = st.get("status") if st else None
        if status in ruins:
            return True
    if tp and tp.get("id"):
        st = _estado_ordem(tp["id"], simbolo)
        if st and st.get("status") in ruins:
            return True
    return False


def _manter_protecoes_exchange(pos, stop_mov, simbolo=None):
    """Chamada a cada vigia com posição aberta: arma se faltar, confere se seguem ativas e sobe o stop quando couber."""
    if not PROTECAO_EXCHANGE:
        return
    simbolo = simbolo or pos.get("simbolo") or BINANCE_SYMBOL
    est = carregar_estado()
    agora = time.time()
    if not est.get(_k("stop_ex", simbolo)):
        if agora - _ultimo_arme_ts_sim.get(simbolo, 0.0) >= 120:
            _ultimo_arme_ts_sim[simbolo] = agora
            armar_protecoes_exchange(pos, nivel_stop_pct=stop_mov, simbolo=simbolo)
        return
    if agora - _ultima_verif_ts_sim.get(simbolo, 0.0) >= PROTECAO_VERIF_SEG:
        _ultima_verif_ts_sim[simbolo] = agora
        if _protecao_comprometida(est, simbolo):
            log(f"[Proteção] Ordem de proteção de {simbolo} cancelada/expirada; rearmando.")
            armar_protecoes_exchange(pos, nivel_stop_pct=est.get(_k("stop_ex_pct", simbolo)), simbolo=simbolo)
            return
    _atualizar_stop_exchange(pos, stop_mov, simbolo)


def _conciliar_saida_exchange(simbolo=None):
    """Havia proteção armada e a posição sumiu: a Binance fechou por stop ou alvo. Limpa o que sobrou, inicia o
    cooldown do símbolo e avisa. Só age se a Binance confirmar posição zerada."""
    simbolo = simbolo or BINANCE_SYMBOL
    est = carregar_estado()
    if not (est.get(_k("stop_ex", simbolo)) or est.get(_k("tp_ex", simbolo))):
        return None
    if not _posicao_zerada_confirmada(simbolo):
        return None
    stop_liq_ex = est.get(_k("stop_liquido_atual", simbolo))
    ult_ex = int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0)
    if stop_liq_ex is not None and float(stop_liq_ex) > 0:
        motivo = f"STEP_TRAILING_TP — stop do degrau {ult_ex} acionado na Binance ({float(stop_liq_ex):+.2f} USDT líquidos)"
    elif BE_GATILHO_USDT and stop_liq_ex is not None and abs(float(stop_liq_ex) - BE_STOP_USDT) < 1e-6:
        motivo = f"BREAKEVEN_STOP — trava de empate acionada na Binance ({float(stop_liq_ex):+.2f} USDT líquidos)"
    else:
        motivo = "STOP_LOSS — stop acionado na Binance"
    tp = est.get(_k("tp_ex", simbolo))
    if tp and tp.get("id"):
        st = _estado_ordem(tp["id"], simbolo)
        if st and st.get("status") == "FILLED":
            motivo = "Take profit executado na Binance (limit/maker)"
    _limpar_ordens_protecao(force=True, simbolo=simbolo)
    _salvar_pos(simbolo, ultima_ordem_ts=time.time(), ultimo_motivo_saida=motivo, pico_pct=0.0)
    log(f"[Proteção] Posição {simbolo} encerrada na exchange: {motivo}.")
    enviar_telegram(f"🔒 Zeus: posição {simbolo} encerrada na Binance: {motivo}")
    return motivo


def fechar_posicao(pos, motivo, simbolo=None):
    simbolo = simbolo or pos.get("simbolo") or BINANCE_SYMBOL
    lado_fecha = "SELL" if pos["qtd"] > 0 else "BUY"
    # Libera as ordens de proteção para não conflitar com o fechamento (reduce-only duplicado); rearma se falhar
    nivel_prev = carregar_estado().get(_k("stop_ex_pct", simbolo))
    _seguro(_limpar_ordens_protecao, False, simbolo)
    urgente = motivo.startswith(("Stop loss", "Stop móvel", "Reversão", "STOP_LOSS", "STEP_TRAILING_TP", "QUICK_TP", "BREAKEVEN_STOP"))
    if SAIDA_LIMIT_NAO_URGENTE and not urgente:
        # Take profit / trailing / tempo máximo: tenta maker primeiro; o resto vai a mercado para garantir o fechamento
        ordem, ok, _q = enviar_ordem_limit(lado_fecha, abs(pos["qtd"]), reduce_only=True, fallback_market=True,
                                           espera_seg=6, simbolo=simbolo)
    else:
        ordem, ok = enviar_ordem(lado_fecha, abs(pos["qtd"]), reduce_only=True, simbolo=simbolo)
    if ok:
        _salvar_pos(simbolo, ultima_ordem_ts=time.time(), ultimo_motivo_saida=motivo, pico_pct=0.0)
        log(f"[Trade] Posição {simbolo} fechada ({motivo}).")
        b2_salvar(f"trades/log_{int(time.time())}.json", {
            "simbolo": simbolo, "preco": pos["mark"], "decisao": {"acao": "FECHAR", "motivo": motivo},
            "ordem": ordem, "ts": int(time.time()),
        })
    else:
        log(f"[Trade] Falha ao fechar posição {simbolo} ({motivo}): {ordem}")
        _seguro(armar_protecoes_exchange, pos, None, None, nivel_prev, simbolo)
    return ok


# ================= MOTOR 4x: VIGÍLIA RÁPIDA + TRAILING EM DEGRAUS (LUCRO LÍQUIDO REAL) =================
_SEM_POS = "auto"  # sentinela mantida por compatibilidade
_info_vigia = {}          # símbolo -> último cálculo da vigília (pnl líquido, stop, degrau, entrada, qtd...)
_funding_cache = {}       # símbolo -> (ts_consulta, desde_ms, funding_pago)
_fechados_pendentes = {}  # símbolo -> contextos de trades fechados aguardando o REALIZED_PNL da Binance
_llm_veto = {}            # (símbolo, lado) -> (ts, motivo): evita reperguntar ao LLM a cada varredura de 20s
_res_cache = {"ts": 0.0, "dados": None}
_wl_cache = {"ts": 0.0, "lista": [], "txt": "Watchlist ainda não analisada."}
_ultimo_log_vigia = {}


def _resultados_cache(forcar=False):
    """consultar_resultados_binance() com cache curto: a varredura de 20s não precisa reler 1000 lançamentos."""
    if not forcar and _res_cache["dados"] and time.time() - _res_cache["ts"] < CACHE_RESULTADOS_SEG:
        return _res_cache["dados"]
    d = consultar_resultados_binance()
    if d:
        _res_cache.update(ts=time.time(), dados=d)
    return d


def _watchlist_cache_get():
    """Leitura dos outros pares (só informativa nesta fase) com cache: não roda a cada 20s."""
    if time.time() - _wl_cache["ts"] >= CACHE_WATCHLIST_SEG:
        lista = analisar_watchlist()
        _wl_cache.update(ts=time.time(), lista=lista, txt=resumo_watchlist(lista))
    return _wl_cache["lista"], _wl_cache["txt"]


def _ler_posicao(simbolo=None):
    """(ok, pos). ok=False quando a API falhou: falha de API nunca é lida como 'sem posição'."""
    simbolo = simbolo or BINANCE_SYMBOL
    r = binance_request("GET", "/fapi/v2/positionRisk", {"symbol": simbolo})
    if not isinstance(r, list):
        return False, None
    for p in r:
        if p.get("symbol") == simbolo:
            return True, _montar_posicao(p)
    return True, None


def _fills_desde(simbolo, desde_ms):
    r = binance_request("GET", "/fapi/v1/userTrades",
                        {"symbol": simbolo, "startTime": int(desde_ms), "limit": 200})
    return r if isinstance(r, list) else []


def _resumo_fills(fills, lado=None):
    """(qtd, preço médio, comissão em USDT) dos fills do lado indicado (BUY/SELL)."""
    qtd = notional = comissao = 0.0
    for t in fills or []:
        if lado and str(t.get("side")) != lado:
            continue
        try:
            q, p = float(t.get("qty", 0) or 0), float(t.get("price", 0) or 0)
            c = float(t.get("commission", 0) or 0)
        except (TypeError, ValueError):
            continue
        qtd += q
        notional += q * p
        if str(t.get("commissionAsset", "USDT")).upper() in ("USDT", "BUSD", "USDC"):
            comissao += c
        else:  # taxa paga em outro ativo (ex.: BNB): estima pelo notional
            comissao += q * p * TAXA_TAKER_PCT / 100.0
    return qtd, (notional / qtd if qtd else 0.0), comissao


def _inicio_posicao_ms(est, simbolo):
    envio = float(est.get(_k("entrada_envio_ts", simbolo)) or 0)
    if envio > 0:
        t = envio
    else:
        ent = float(est.get(_k("entrada_ts", simbolo)) or 0)
        t = (ent - (LIMIT_ESPERA_SEG + 60)) if ent > 0 else (time.time() - 3600)
    return int((t - 2) * 1000)


def _garantir_estado_degraus(pos, simbolo):
    """Inicializa uma vez por posição: taxa de entrada realmente paga, stop_liquido_atual e ultimo_degrau_armado.
    O stop inicial vem da estratégia (sl_pct sobre o notional) e é limitado a MAX_STOP_MULTIPLIER x o alvo."""
    est = carregar_estado()
    if (est.get(_k("stop_liquido_atual", simbolo)) is not None
            and est.get(_k("taxa_entrada_usdt", simbolo)) is not None):
        return est
    qtd = abs(pos["qtd"])
    notional = qtd * pos["entrada"]
    taxa_ent = est.get(_k("taxa_entrada_usdt", simbolo))
    if taxa_ent is None:
        lado_ent = "BUY" if pos["qtd"] > 0 else "SELL"
        _q, _p, com = _resumo_fills(_fills_desde(simbolo, _inicio_posicao_ms(est, simbolo)), lado_ent)
        taxa_ent = com if com > 0 else notional * (
            TAXA_MAKER_PCT if ENTRADA_LIMIT else (TAXA_TAKER_PCT + SLIPPAGE_PCT)) / 100.0
    stop_liq = est.get(_k("stop_liquido_atual", simbolo))
    if stop_liq is None:
        sl = float(est.get(_k("sl_pct", simbolo)) or STOP_MIN_PCT * 2)
        tp = float(est.get(_k("tp_pct", simbolo)) or sl * ALVO_RR)
        risco_usdt = notional * sl / 100.0
        alvo_usdt = notional * tp / 100.0
        teto_perda = notional * MAX_PERDA_NOTIONAL_PCT / 100.0 if MAX_PERDA_NOTIONAL_PCT else float("inf")
        stop_liq = -min(risco_usdt, MAX_STOP_MULTIPLIER * alvo_usdt, teto_perda)
    entrada_ts = float(est.get(_k("entrada_ts", simbolo)) or 0) or time.time()
    _salvar_pos(
        simbolo,
        taxa_entrada_usdt=round(float(taxa_ent), 6),
        stop_liquido_atual=round(float(stop_liq), 6),
        stop_liquido_inicial=round(float(stop_liq), 6),
        ultimo_degrau_armado=int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0),
        entrada_ts=entrada_ts,
    )
    return carregar_estado()


def _funding_pago_desde(simbolo, desde_ms):
    """Funding acumulado PAGO na posição atual (positivo = custo). Consulta no máx. 1x por minuto."""
    agora = time.time()
    c = _funding_cache.get(simbolo)
    if c and c[1] == desde_ms and agora - c[0] < FUNDING_CONSULTA_SEG:
        return c[2]
    r = binance_request("GET", "/fapi/v1/income",
                        {"symbol": simbolo, "incomeType": "FUNDING_FEE", "startTime": int(desde_ms), "limit": 100})
    if isinstance(r, list):
        pago = -sum(float(i.get("income", 0) or 0) for i in r)
        _funding_cache[simbolo] = (agora, desde_ms, pago)
        return pago
    return c[2] if c and c[1] == desde_ms else 0.0


def calcular_pnl_liquido(pos, simbolo, est=None):
    """pnl_liquido = pnl_nao_realizado - taxa_entrada_paga - taxa_saida_estimada - funding_acumulado."""
    est = est or carregar_estado()
    qtd = abs(pos["qtd"])
    taxa_ent = float(est.get(_k("taxa_entrada_usdt", simbolo)) or 0.0)
    taxa_saida = qtd * pos["mark"] * (TAXA_TAKER_PCT + SLIPPAGE_PCT) / 100.0  # saída a mercado (conservador)
    funding = _funding_pago_desde(simbolo, _inicio_posicao_ms(est, simbolo))
    pnl = pos["pnl_nr"] - taxa_ent - taxa_saida - funding
    return pnl, {"pnl_nr": pos["pnl_nr"], "taxa_entrada": taxa_ent, "taxa_saida_est": taxa_saida, "funding": funding}


def avaliar_degraus(pnl_liquido, stop_liquido_atual, ultimo_degrau_armado):
    """Para o maior N >= 1 com pnl_liquido >= N*STEP + BUFFER e N > ultimo_degrau_armado: arma o degrau N e sobe o
    stop para N*STEP (nunca recua). Retorna (stop_liquido_atual, ultimo_degrau_armado)."""
    n = int(math.floor((pnl_liquido - STEP_BUFFER_USDT) / STEP_SIZE_USDT + 1e-9))
    if n >= 1 and n > ultimo_degrau_armado:
        return max(stop_liquido_atual, n * STEP_SIZE_USDT), n
    return stop_liquido_atual, ultimo_degrau_armado


def decidir_saida_degraus(pnl_liquido, stop_liquido_atual):
    """Código do motivo de saída (ou None): QUICK_TP, STEP_TRAILING_TP (stop > 0), BREAKEVEN_STOP (trava de empate)
    ou STOP_LOSS."""
    if QUICK_TP_CAP_USDT and pnl_liquido >= QUICK_TP_CAP_USDT:
        return "QUICK_TP"
    if pnl_liquido <= stop_liquido_atual:
        if stop_liquido_atual > 0:
            return "STEP_TRAILING_TP"
        if BE_GATILHO_USDT and abs(stop_liquido_atual - BE_STOP_USDT) < 1e-6:
            return "BREAKEVEN_STOP"
        return "STOP_LOSS"
    return None


def _pct_stop_liquido(pos, stop_liq, comp):
    """Converte o stop líquido (USDT) em % sobre a preço de entrada, para espelhar o stop na Binance."""
    bruto_no_stop = stop_liq + comp["taxa_entrada"] + comp["taxa_saida_est"] + comp["funding"]
    base = abs(pos["qtd"]) * pos["entrada"]
    return bruto_no_stop / base * 100.0 if base > 0 else None


def vigiar_posicao_rapida(pos, simbolo=None):
    """Vigília de 3s (sem LLM): lucro líquido real, degraus do trailing e saída imediata a mercado.
    Retorna a decisão (dict) se fechou, None caso contrário."""
    simbolo = simbolo or (pos.get("simbolo") if isinstance(pos, dict) else None) or BINANCE_SYMBOL
    if not pos or pos["entrada"] <= 0:
        return None
    with _lock_ordens:
        est = _garantir_estado_degraus(pos, simbolo)
        pnl, comp = calcular_pnl_liquido(pos, simbolo, est)
        stop = float(est.get(_k("stop_liquido_atual", simbolo)))
        ult = int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0)
        stop_novo, ult_novo = avaliar_degraus(pnl, stop, ult)
        lado = "LONG" if pos["qtd"] > 0 else "SHORT"
        titulo = f"degrau {ult_novo} armado"
        if MAX_PERDA_NOTIONAL_PCT:  # teto de perda por trade (vale também para posição já aberta)
            teto = abs(pos["qtd"]) * pos["entrada"] * MAX_PERDA_NOTIONAL_PCT / 100.0
            if stop_novo < -teto:
                stop_novo, titulo = -teto, "stop inicial limitado ao teto de perda"
        if (BE_GATILHO_USDT and ult_novo == 0 and pnl >= BE_GATILHO_USDT and stop_novo < BE_STOP_USDT):
            stop_novo, titulo = BE_STOP_USDT, "trava de empate armada"
        if ult_novo != ult or stop_novo != stop:
            _salvar_pos(simbolo, stop_liquido_atual=round(stop_novo, 6), ultimo_degrau_armado=ult_novo)
            msg = (f"🪜 Zeus {lado} {simbolo}: {titulo} — pnl líquido {pnl:+.2f} USDT, "
                   f"stop líquido em {stop_novo:+.2f} USDT")
            log(f"[Degraus] {msg}")
            enviar_telegram(msg)
        _info_vigia[simbolo] = {
            "lado": lado, "qtd": abs(pos["qtd"]), "entrada": pos["entrada"], "mark": pos["mark"],
            "pnl_liquido": pnl, "stop_liquido_atual": stop_novo, "ultimo_degrau_armado": ult_novo,
            "entrada_ts": float(est.get(_k("entrada_ts", simbolo)) or 0),
            "envio_ts": float(est.get(_k("entrada_envio_ts", simbolo)) or 0), "ts": time.time(),
        }
        if time.time() - _ultimo_log_vigia.get(simbolo, 0.0) >= 60:
            _ultimo_log_vigia[simbolo] = time.time()
            log(f"[Vigília] {simbolo} {lado} mark {pos['mark']:.2f} | pnl líq {pnl:+.4f} "
                f"(nr {comp['pnl_nr']:+.4f} - tx.ent {comp['taxa_entrada']:.4f} - tx.saída {comp['taxa_saida_est']:.4f} "
                f"- funding {comp['funding']:+.4f}) | stop líq {stop_novo:+.2f} | degrau {ult_novo}")

        codigo = decidir_saida_degraus(pnl, stop_novo)
        ent_ts = float(est.get(_k("entrada_ts", simbolo)) or 0)
        if (not codigo and MAX_HOLD_SEG and ult_novo == 0 and ent_ts > 0
                and time.time() - ent_ts >= MAX_HOLD_SEG):
            codigo = "TIMEOUT"
        if codigo:
            if codigo == "STEP_TRAILING_TP":
                motivo = (f"STEP_TRAILING_TP — degrau {ult_novo} travado em {stop_novo:+.2f} USDT líquidos "
                          f"(pnl líquido {pnl:+.4f})")
            elif codigo == "BREAKEVEN_STOP":
                motivo = (f"BREAKEVEN_STOP — trava de empate acionada (pnl líquido {pnl:+.4f}, "
                          f"stop {stop_novo:+.2f} USDT)")
            elif codigo == "TIMEOUT":
                motivo = (f"TIMEOUT — {int((time.time() - ent_ts) // 60)} min sem armar degrau (pnl líquido {pnl:+.4f}); "
                          f"libero a vaga para o melhor sinal")
            elif codigo == "QUICK_TP":
                motivo = f"QUICK_TP — teto de {QUICK_TP_CAP_USDT:.2f} USDT atingido (pnl líquido {pnl:+.4f})"
            else:
                motivo = f"STOP_LOSS — pnl líquido {pnl:+.4f} <= stop {stop_novo:+.4f} USDT"
            if fechar_posicao(pos, motivo, simbolo):
                enviar_telegram(f"🔒 Zeus fechou {lado} {simbolo} ({pos['qtd']}): {motivo}")
                return {"acao": "FECHAR", "motivo": motivo, "tamanho": abs(pos["qtd"]), "simbolo": simbolo,
                        "codigo": codigo, "pnl_liquido": pnl}
            return None  # falhou: tenta de novo no próximo tick (3s)
        _seguro(_manter_protecoes_exchange, pos, _pct_stop_liquido(pos, stop_novo, comp), simbolo)
        return None


def _processar_pos_fechamento(simbolo, decisao=None):
    """Pós-fechamento (por qualquer via): preço real de saída, REALIZED_PNL → lição + lote, limpa o estado da
    posição e arma o cooldown de 60s SOMENTE após STOP_LOSS (lucro volta direto à varredura)."""
    info = dict(_info_vigia.get(simbolo) or {})
    est = carregar_estado()
    motivo = ((decisao or {}).get("motivo") or est.get(_k("ultimo_motivo_saida", simbolo))
              or "Fechamento externo/exchange")
    lado = info.get("lado") or ("LONG" if est.get(_k("entrada_lado", simbolo)) == "BUY" else "SHORT")
    ctx = {"simbolo": simbolo, "lado": lado, "entrada_preco": info.get("entrada"),
           "saida_preco": info.get("mark"), "motivo": motivo, "entrada_ts": info.get("entrada_ts") or None,
           "saida_ts": time.time(), "score": est.get(_k("entrada_score", simbolo)),
           "vol_ratio": est.get(_k("entrada_vol", simbolo)), "feat": est.get(_k("entrada_feat", simbolo)) or {}}
    try:
        fills = _fills_desde(simbolo, _inicio_posicao_ms(est, simbolo))
        lado_fecha = "SELL" if lado == "LONG" else "BUY"
        lado_abre = "BUY" if lado == "LONG" else "SELL"
        _q, p_saida, _c = _resumo_fills(fills, lado_fecha)
        _q2, p_ent, _c2 = _resumo_fills(fills, lado_abre)
        if p_saida > 0:
            ctx["saida_preco"] = p_saida
        if p_ent > 0 and not ctx["entrada_preco"]:
            ctx["entrada_preco"] = p_ent
    except Exception as e:
        log(f"[Fechamento] Falha ao ler fills de {simbolo}: {e}")
    _fechados_pendentes.setdefault(simbolo, []).append(ctx)

    for _ in range(4):  # o REALIZED_PNL pode demorar um pouco para aparecer no /income
        time.sleep(1.5)
        res = _resultados_cache(forcar=True)
        if _avaliar_mudanca_resultado_realizado(res, ctx.get("saida_preco") or 0.0, "BUY" if lado == "LONG" else "SELL",
                                                motivo, simbolo):
            break

    mud = {"stop_liquido_atual": None, "ultimo_degrau_armado": 0, "taxa_entrada_usdt": None}
    if str(motivo).startswith("STOP_LOSS"):
        mud["cooldown_ate"] = time.time() + COOLDOWN_APOS_STOP_SEG
        log(f"[Trade] STOP_LOSS: cooldown de {COOLDOWN_APOS_STOP_SEG}s antes de novas entradas.")
    else:
        mud["cooldown_ate"] = 0.0  # lucro (ou saída neutra): volta imediatamente ao Modo Varredura
    cd = mud.pop("cooldown_ate")
    salvar_estado(**{**{_k(c, simbolo): v for c, v in mud.items()}, "cooldown_ate": cd})
    _info_vigia.pop(simbolo, None)


def gerir_posicao(sinal=None, simbolo=None, pos=_SEM_POS):
    """Compatibilidade: um tick da vigília para o símbolo (a lógica antiga de TP/trailing por % foi substituída)."""
    simbolo = simbolo or BINANCE_SYMBOL
    if isinstance(pos, str):
        ok, pos = _ler_posicao(simbolo)
        if not ok:
            return None
    if not pos:
        return None
    dec = vigiar_posicao_rapida(pos, simbolo)
    if dec:
        _processar_pos_fechamento(simbolo, dec)
    return dec


def gerir_posicoes(sinais=None):
    """Um tick da vigília para cada posição aberta (uma leitura de posições para todos os pares)."""
    fechamentos = []
    abertas = _posicoes_abertas()
    for pos in abertas or []:
        d = gerir_posicao(None, pos["simbolo"], pos)
        if d:
            fechamentos.append(d)
    return fechamentos


# ================= DECISÃO DE TRADE =================
def _bloqueio_entrada(saldo_usdt, res_detalhado, simbolo=None):
    """Bloqueios objetivos antes de qualquer análise cara (LLM/web). Retorna texto ou None.
    Pausas e perda diária valem para a conta toda; o cooldown pós-ordem é por símbolo."""
    estado = carregar_estado()
    agora = time.time()
    if _pausa_manual:
        return "Pausa manual ativa (comando 'retomar trade' para voltar)."
    pausa_ate = float(estado.get("pausa_ate") or 0)
    if pausa_ate > agora:
        return f"Pausa por perdas seguidas por mais {(pausa_ate - agora)/3600:.1f}h."
    cooldown_ate = float(estado.get("cooldown_ate") or 0)
    if cooldown_ate > agora:
        return f"Cooldown pós-STOP_LOSS: faltam {int(cooldown_ate - agora) + 1}s."
    if res_detalhado and saldo_usdt > 0:
        liq24 = (
            res_detalhado["ganhos_realizados"]
            + res_detalhado["perdas_realizadas"]
            + res_detalhado["taxas_e_funding"]
        )
        if liq24 <= -saldo_usdt * LIMITE_PERDA_DIA_PCT / 100.0:
            return f"Limite de perda diária atingido ({liq24:+.2f} USDT em 24h)."
    return None


_bloqueios_eventos = deque(maxlen=6000)  # (timestamp, categoria) de cada candidato barrado
_ultima_entrada_ts = time.time()
_ultimo_alerta_ocioso = 0.0


def _categoria_bloqueio(motivo):
    m = str(motivo).lower()
    if m.startswith("llm"):
        return "LLM não confirmou"
    for chave, nome in (
        ("supervisor", "supervisor (pausa do par)"), ("seletor", "seletor (regime que perde)"), ("lateral", "mercado lateral (EMA200)"),
        ("ema200", "contra a EMA200 de 1h"), ("volume fraco", "volume fraco"),
        ("tendência 15m/1h", "tendência 15m/1h desalinhada"), ("volatilidade baixa", "volatilidade baixa"),
        ("rsi esticado", "RSI esticado"), ("funding", "funding caro"), ("zona neutra", "score neutro (abaixo de 2)"),
        ("fraco (score", "score fraco"), ("cooldown", "cooldown pós-stop"), ("pausa", "pausa por perdas/manual"),
        ("limite de perda", "limite de perda diária"), ("evitando repetir", "repetição após prejuízo"),
        ("não cobre", "alvo não cobre o custo"), ("margem", "limite de margem"), ("spread", "spread largo"),
        ("sem dados", "sem dados técnicos"),
    ):
        if chave in m:
            return nome
    return "outros"


def _contar_bloqueios(avaliacoes):
    agora = time.time()
    for a in avaliacoes:
        if not a.get("eligivel"):
            _bloqueios_eventos.append((agora, _categoria_bloqueio(a.get("motivo", ""))))


def _linha_bloqueios(janela_seg=3600):
    corte = time.time() - janela_seg
    cont = {}
    for ts, cat in list(_bloqueios_eventos):
        if ts >= corte:
            cont[cat] = cont.get(cat, 0) + 1
    total = sum(cont.values())
    if not total:
        return ""
    top = sorted(cont.items(), key=lambda x: -x[1])[:4]
    return "\n🚧 Por que não entrou (última hora): " + " | ".join(f"{k} {v * 100 // total}%" for k, v in top)


def _registrar_wait(log_acao, motivo, preco):
    """Salva log de WAIT no B2 no máximo 1x por LOG_WAIT_INTERVALO_SEG (evita ~96 arquivos/dia)."""
    global _ultimo_log_wait_ts
    if time.time() - _ultimo_log_wait_ts >= LOG_WAIT_INTERVALO_SEG:
        b2_salvar(f"trades/log_{int(time.time())}.json", log_acao)
        _ultimo_log_wait_ts = time.time()
    log(f"[Trade] Aguardando (WAIT) em {preco}: {motivo}")


def _motivo_margem_total(saldo_usdt, qtd, preco, abertas):
    """Limite de margem total somada entre as posições abertas + a nova. Retorna o motivo do bloqueio ou None."""
    alav = float(LEVERAGE)
    margem_nova = qtd * preco / alav
    margem_atual = sum(p["margem"] for p in (abertas or []))
    limite = saldo_usdt * MARGEM_TOTAL_MAX_PCT
    if margem_atual + margem_nova > limite:
        return (f"Margem total estouraria: {margem_atual:.2f} + {margem_nova:.2f} USDT > "
                f"{MARGEM_TOTAL_MAX_PCT*100:.0f}% do saldo ({limite:.2f}).")
    return None


def _checar_dimensionamento(saldo_usdt, preco, stop_pct, simbolo, abertas, saldo_total=None):
    """Multi-ativo: antes de gastar uma chamada de LLM, confere se a ordem cabe nos limites (notional mínimo do par
    e margem total). Retorna o motivo do bloqueio ou None."""
    qtd = _calcular_quantidade_demo(saldo_usdt, preco, stop_pct, simbolo)
    if qtd <= 0:
        return "Saldo insuficiente para o notional mínimo dentro dos limites de margem/alavancagem (4x)."
    # tamanho pelo capital DISPONÍVEL; teto de margem somada pelo saldo TOTAL (20% = 2 x 10%)
    return _motivo_margem_total(saldo_total or saldo_usdt, qtd, preco, abertas)


def _avaliar_candidato(simbolo, sinal, saldo_usdt, res_detalhado):
    """Filtros locais (sem LLM) de um ativo: bloqueios, força do score, vetos, custo/alvo e repetição após perda.
    Mesmos critérios e mensagens para todos os pares; 'eligivel' = pode seguir para confirmação/entrada."""
    r = {"simbolo": simbolo, "sinal": sinal, "av": _avaliar_direcoes(sinal), "eligivel": False, "motivo": ""}
    bloqueio = _bloqueio_entrada(saldo_usdt, res_detalhado, simbolo)
    if bloqueio:
        r["motivo"] = bloqueio
        return r
    if not sinal:
        r["motivo"] = "Sem dados técnicos (klines) neste ciclo."
        return r

    forca = abs(sinal["score"])
    lado_local = "BUY" if sinal["score"] > 0 else "SELL"
    stats = estatisticas_lado(lado_local) if forca else {"n": 0, "winrate": None, "media": 0.0}
    lado_ruim = (
        stats["n"] >= MIN_AMOSTRA_LADO and stats["winrate"] < 0.35 and stats["media"] < 0
    )
    exigido = SCORE_FORTE if lado_ruim else SCORE_MIN
    licoes = carregar_licoes_trades()
    ultimo_neg = next(
        (x for x in reversed(licoes.get("alertas_negativos", []))
         if x.get("lado") == lado_local and (x.get("simbolo") or BINANCE_SYMBOL) == simbolo),
        None,
    )
    veto = _vetos_sinal(lado_local, sinal) if forca else None
    sl_pct, tp_alvo, custo_rt, alvo_ok = _planejar_stop_alvo(sinal["atr_pct"], lado_local, sinal.get("funding_pct"))
    r.update({"forca": forca, "lado_local": lado_local, "stats": stats, "lado_ruim": lado_ruim, "exigido": exigido,
              "sl_pct": sl_pct, "tp_alvo": tp_alvo, "custo_rt": custo_rt})

    if forca < exigido:
        if forca < SCORE_MIN:
            r["motivo"] = (
                f"WAIT: score {sinal['score']:+d} na zona neutra (-{SCORE_MIN - 1}..+{SCORE_MIN - 1}); "
                f"LONG exige >= +{SCORE_MIN} e SHORT <= -{SCORE_MIN}; sem chamar LLM."
            )
        else:
            r["motivo"] = (
                f"Sinal {_nome_direcao(lado_local)} fraco (score {sinal['score']:+d}, exigido {exigido}"
                f"{' - lado com histórico ruim' if lado_ruim else ''}); sem chamar LLM."
            )
    elif veto:
        r["motivo"] = f"Veto {_nome_direcao(lado_local)} (score {sinal['score']:+d}): {veto}."
    elif not alvo_ok:
        r["motivo"] = (
            f"Alvo {tp_alvo:.2f}% não cobre {FATOR_TAXA_MIN:g}x o custo total estimado ({custo_rt:.2f}% taxas+funding)."
        )
    elif ultimo_neg and (time.time() - int(ultimo_neg.get("ts", 0))) < REPETIR_APOS_PERDA_SEG:
        r["motivo"] = (
            f"Evitando repetir {lado_local} após prejuízo recente "
            f"({ultimo_neg.get('resultado_liquido_usdt'):+.4f} USDT)."
        )
    elif (_sup := _seguro(_supervisor_bloqueia, simbolo, lado_local)):
        r["motivo"] = _sup
    elif (_sel := _seguro(_seletor_bloqueia, sinal, simbolo, lado_local)):
        r["motivo"] = _sel
    elif (_v := _llm_veto.get((simbolo, lado_local))) and time.time() - _v[0] < LLM_VETO_CACHE_SEG:
        r["motivo"] = (f"LLM vetou {lado_local} há {int(time.time() - _v[0])}s ({_v[1]}); "
                       f"só reavalio após {LLM_VETO_CACHE_SEG}s.")
    else:
        r["eligivel"] = True
    return r


def analisar_e_operar():
    global _chamadas_llm_evitadas, _ultimo_watchlist_txt, _ultimo_ranking_txt
    _restaurar_contadores()
    _seguro(carregar_filtros_exchange)  # tick, step e notional mínimo reais do símbolo principal

    if not BINANCE_KEY or not BINANCE_SECRET:
        log("[Trade] Binance sem chave/segredo configurados.")
        return _concluir_ciclo({"acao": "WAIT", "motivo": "Chaves da Binance não configuradas", "tamanho": 0}, None)

    ticker = binance_request("GET", "/fapi/v1/ticker/price", {"symbol": BINANCE_SYMBOL}, assinado=False)
    if not ticker or "price" not in ticker:
        return _concluir_ciclo({"acao": "WAIT", "motivo": "Falha ao obter preço da Binance", "tamanho": 0}, None)
    preco = float(ticker["price"])

    saldo_info = consultar_saldo()
    saldo_usdt = saldo_info["saldo"] if saldo_info else 100.0
    capital_disp = min(saldo_usdt, saldo_info.get("disponivel", saldo_usdt)) if saldo_info else saldo_usdt
    if saldo_info:
        _seguro(_placar_atualizar, saldo_usdt)
    operar_multi = _multi_ativo_ativo()  # OPERAR_WATCHLIST=true com outros ativos na watchlist (fora do modo de teste)
    pos_atual = _posicao_atual_simbolo(BINANCE_SYMBOL)

    res_detalhado = _resultados_cache()
    estado = carregar_estado()
    for s_aval in (_simbolos_gerenciados() if operar_multi else [BINANCE_SYMBOL]):
        principal = s_aval == BINANCE_SYMBOL
        _avaliar_mudanca_resultado_realizado(
            res_detalhado,
            preco if principal else 0.0,
            estado.get(_k("entrada_lado", s_aval)) or (("BUY" if pos_atual >= 0 else "SELL") if principal else "MERCADO"),
            estado.get(_k("entrada_motivo", s_aval)) or "Ciclo de avaliação da Demo",
            s_aval,
        )

    if not operar_multi and pos_atual == 0:
        _seguro(_conciliar_saida_exchange)  # stop/alvo executado na Binance: limpa restos e inicia o cooldown

    sinal = calcular_sinal_tecnico(BINANCE_SYMBOL)
    watchlist, watchlist_txt = _watchlist_cache_get()
    _ultimo_watchlist_txt = watchlist_txt
    log(f"[Mercado] {watchlist_txt}")
    av = _avaliar_direcoes(sinal)  # LONG / SHORT / WAIT pelo score, nas duas direções
    log_acao = {"simbolo": BINANCE_SYMBOL, "preco": preco, "sinal": sinal,
                "direcao_avaliada": av["direcao"] if av else "WAIT",
                "score": av["score"] if av else None, "ts": int(time.time())}
    sinais = {BINANCE_SYMBOL: sinal}
    for w in watchlist:
        sinais[w["simbolo"]] = w["sinal"]

    abertas = []
    if operar_multi:
        # 1a) Multi-ativo: gestão local de TODAS as posições abertas (sem LLM) e limites de posições/margem
        fechamentos = gerir_posicoes(sinais)
        if fechamentos:
            d0 = fechamentos[0]
            return _concluir_ciclo(d0, _avaliar_direcoes(sinais.get(d0.get("simbolo"))))
        abertas = _posicoes_abertas()
        if abertas is None:
            _chamadas_llm_evitadas += 1
            d = {"acao": "WAIT", "motivo": "Sem leitura das posições abertas; entradas novas suspensas neste ciclo.", "tamanho": 0}
            _anotar_decisao(d, av)
            _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
            return _concluir_ciclo(d, av)
        if abertas:
            margem_total = sum(p["margem"] for p in abertas)
            resumo_pos = ", ".join(f"{'LONG' if p['qtd'] > 0 else 'SHORT'} {p['simbolo']} ({p['qtd']})" for p in abertas)
            limite_motivo = None
            if len(abertas) >= MAX_POSICOES_ABERTAS:
                limite_motivo = f"Limite de {MAX_POSICOES_ABERTAS} posições abertas atingido"
            elif margem_total >= saldo_usdt * MARGEM_TOTAL_MAX_PCT:
                limite_motivo = (f"Margem total {margem_total:.2f} USDT já no limite de "
                                 f"{MARGEM_TOTAL_MAX_PCT*100:.0f}% do saldo")
            if limite_motivo:
                _chamadas_llm_evitadas += 1
                d = {"acao": "WAIT", "motivo": f"{limite_motivo}. Mantendo: {resumo_pos}; stop/alvo sob gestão local.", "tamanho": 0}
                _anotar_decisao(d, av)
                _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
                return _concluir_ciclo(d, av)
    elif pos_atual != 0 and not TESTE_AUTO_DEMO:
        # 1) Posição aberta: gestão local, sem LLM e sem abrir ordem nova na mesma direção (evita empilhar posição)
        fechou = gerir_posicao(sinal)
        if fechou:
            return _concluir_ciclo(fechou, av)
        _chamadas_llm_evitadas += 1  # posição aberta: gestão 100% local, sem LLM
        lado_pos = "LONG" if pos_atual > 0 else "SHORT"
        d = {"acao": "WAIT", "motivo": f"Mantendo posição {lado_pos} aberta ({pos_atual}); stop/alvo sob gestão local.", "tamanho": 0}
        _anotar_decisao(d, av)
        _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
        return _concluir_ciclo(d, av)

    simbolos_abertos = {p["simbolo"] for p in (abertas or [])}
    decisao = {"acao": "WAIT", "motivo": "Sem vantagem clara", "tamanho": 0}
    acao = "WAIT"
    stop_pct = tp_pct = None
    simbolo = BINANCE_SYMBOL  # ativo em que esta decisão (e a eventual ordem) vale

    if not TESTE_AUTO_DEMO:
        # 2) Candidatos: principal + watchlist operável, só os que ainda não têm posição aberta
        candidatos = []
        if BINANCE_SYMBOL not in simbolos_abertos:
            candidatos.append({"simbolo": BINANCE_SYMBOL, "sinal": sinal})
        if operar_multi:
            candidatos += [{"simbolo": w["simbolo"], "sinal": w["sinal"]} for w in watchlist
                           if w["simbolo"] not in simbolos_abertos]
        if not candidatos:
            _chamadas_llm_evitadas += 1
            d = {"acao": "WAIT", "motivo": "Todos os ativos operáveis já têm posição aberta.", "tamanho": 0}
            _anotar_decisao(d, av)
            _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
            return _concluir_ciclo(d, av)

        # 3) Filtros locais (cooldown, pausa, limite diário, score ±SCORE_MIN, vetos, custo/alvo) em cada ativo
        avaliacoes = [_avaliar_candidato(c["simbolo"], c["sinal"], saldo_usdt, res_detalhado) for c in candidatos]
        _contar_bloqueios(avaliacoes)
        elegiveis = [a for a in avaliacoes if a["eligivel"]]
        def _nota(a):  # |score| > relação alvo/custo (retorno líquido esperado) > volume
            sg = a["sinal"] or {}
            razao = (a["tp_alvo"] / a["custo_rt"]) if a.get("tp_alvo") and a.get("custo_rt") else 0.0
            return (abs(sg.get("score", 0)), razao, sg.get("vol_ratio") or 0.0)
        if elegiveis:  # o melhor da lista leva a única vaga
            sel = max(elegiveis, key=_nota)
        else:
            sel = max(avaliacoes, key=lambda a: abs(a["sinal"]["score"]) if a["sinal"] else -1)
        _ultimo_ranking_txt = " > ".join(
            f"{a['simbolo']} {a['sinal']['score']:+d}"
            + (f" (alvo/custo {a['tp_alvo'] / a['custo_rt']:.1f}x)" if a.get("tp_alvo") and a.get("custo_rt") else "")
            + (" ✓" if a["eligivel"] else "")
            for a in sorted([x for x in avaliacoes if x["sinal"]], key=_nota, reverse=True)
        ) or "sem sinais"
        log(f"[Ranking] {_ultimo_ranking_txt} | escolhido: {sel['simbolo']}")
        simbolo, sinal, av = sel["simbolo"], sel["sinal"], sel["av"]
        if simbolo != BINANCE_SYMBOL:
            preco = _preco_atual(simbolo)
            pos_atual = 0.0  # a posição do principal não se aplica ao ativo escolhido
        log_acao.update({"simbolo": simbolo, "preco": preco, "sinal": sinal,
                         "direcao_avaliada": av["direcao"] if av else "WAIT", "score": av["score"] if av else None})
        decisao["simbolo"] = simbolo

        if not elegiveis:
            decisao["motivo"] = sel["motivo"]
            _chamadas_llm_evitadas += 1
        elif preco <= 0:
            decisao["motivo"] = f"Falha ao obter preço de {simbolo}."
            _chamadas_llm_evitadas += 1
        elif _filtros_simbolo(simbolo) is None and not (carregar_filtros_exchange(True, simbolo) and _filtros_simbolo(simbolo)):
            decisao["motivo"] = f"Filtros de {simbolo} indisponíveis (exchangeInfo); sem operar este ativo."
            _chamadas_llm_evitadas += 1
        elif operar_multi and (motivo_dim := _checar_dimensionamento(capital_disp, preco, sel["sl_pct"], simbolo, abertas, saldo_usdt)):
            decisao["motivo"] = motivo_dim  # tamanho/margem não cabem: nem chama o LLM
            _chamadas_llm_evitadas += 1
        else:
            forca, lado_local, stats = sel["forca"], sel["lado_local"], sel["stats"]
            sl_pct, tp_alvo, custo_rt = sel["sl_pct"], sel["tp_alvo"], sel["custo_rt"]
            linha_rank = ""
            if len(elegiveis) > 1:
                linha_rank = ("Candidatos elegíveis neste ciclo (escolhido o de maior score): "
                              + ", ".join(f"{a['simbolo']} {a['sinal']['score']:+d}" for a in elegiveis) + "\n")
            # Sinal local forte e histórico favorável dispensam o LLM; senão o LLM só confirma/veta
            dispensa_llm = (
                forca >= SCORE_FORTE and stats["n"] >= MIN_AMOSTRA_LADO
                and stats["winrate"] >= 0.6 and stats["media"] > 0
            )
            if dispensa_llm:
                _chamadas_llm_evitadas += 1
                acao = lado_local
                decisao = {
                    "acao": acao,
                    "motivo": f"Sinal técnico forte ({sinal['score']:+d}) + histórico {lado_local} favorável (sem LLM)",
                    "tamanho": 0,
                    "simbolo": simbolo,
                }
            else:
                estudos = buscar_estudos_trade_b2(
                    f"trade alavancagem {simbolo}", limite=3, incluir_licoes=False
                )
                estrategia = "Estratégia acumulada: seguir tendência, usar alavancagem de 4x e evitar giro excessivo."
                if estudos:
                    estrategia = "\n".join(
                        f"- {e.get('topico','')}: {e.get('resumo','')[:280]}" for e in estudos
                    )
                licoes_txt = resumo_licoes_para_prompt()
                dados_mercado = buscar_dados_mercado_diretos(simbolo)
                prompt = f"""Você é o Zeus Trader operando com alavancagem controlada na Binance Futures Demo.
Objetivo: lucro LÍQUIDO consistente (descontando taxas, funding e perdas), sem giro desnecessário.
O Zeus opera nas duas direções (LONG=BUY e SHORT=SELL). O sinal técnico local avalia {_nome_direcao(lado_local)} / {lado_local} (score {sinal['score']:+d} de 4; limiar ±{SCORE_MIN}): RSI15m={sinal['rsi']}, ATR15m={sinal['atr_pct']}%, momentum 2h={sinal['mom_2h_pct']}%, tendência 1h={sinal['tendencia_1h']}, funding={sinal.get('funding_pct')}%.
Plano: stop {sl_pct:.2f}%, alvo {tp_alvo:.2f}% (RR 1:{ALVO_RR:g}), custo total estimado (taxas+funding) ~{custo_rt:.2f}%.
Confirme {lado_local} SOMENTE se o contexto abaixo reforça a entrada; caso contrário responda WAIT. Não proponha o lado oposto.
Dados diretos de mercado: {dados_mercado}
{linha_rank}Leitura de outros ativos: {watchlist_txt}
Conhecimento acumulado em estudo_trade/: {estrategia}
Histórico de acertos e erros próprios: {licoes_txt or 'Ainda sem histórico suficiente; seja cauteloso.'}
Preço atual do {simbolo}: {preco} | Saldo Demo: {saldo_usdt:.2f} USDT | Alavancagem máxima: {int(BINANCE_MAX_LEVERAGE)}x
Responda APENAS um JSON válido com: {{"acao": "{lado_local}"|"WAIT", "motivo": "texto curto em português"}}"""
                resp = chamar_ia(prompt, dados_mercado, json_mode=True)
                dec_llm = extrair_json(resp) or {}
                acao_llm = str(dec_llm.get("acao", "WAIT")).upper().strip()
                llm_fora = (not dec_llm) or str(dec_llm.get("motivo", "")).startswith("IAs em limite")
                if llm_fora and MODO_APRENDIZADO:
                    acao = lado_local
                    decisao = {
                        "acao": acao,
                        "motivo": f"[{sinal['score']:+d}] LLM indisponível; seguindo sinal técnico (modo aprendizado)",
                        "tamanho": 0,
                        "simbolo": simbolo,
                    }
                elif acao_llm == lado_local:
                    acao = lado_local
                    decisao = {
                        "acao": acao,
                        "motivo": f"[{sinal['score']:+d}] {str(dec_llm.get('motivo', ''))[:140]}",
                        "tamanho": 0,
                        "simbolo": simbolo,
                    }
                else:
                    decisao["motivo"] = (
                        f"LLM não confirmou {lado_local}: {str(dec_llm.get('motivo', 'indisponível'))[:120]}"
                    )
                    _llm_veto[(simbolo, lado_local)] = (time.time(), str(dec_llm.get("motivo", "sem motivo"))[:80])
            if acao in ("BUY", "SELL"):
                stop_pct, tp_pct = sl_pct, tp_alvo
    else:
        # Modo de teste explícito (TESTE_AUTO_DEMO=true): alterna posição como antes, sem filtros
        if pos_atual > 0:
            acao = "SELL"
            decisao = {"acao": acao, "motivo": "TESTE_AUTO_DEMO ativo: encerrando posição comprada.", "tamanho": 0}
        elif pos_atual < 0:
            acao = "BUY"
            decisao = {"acao": acao, "motivo": "TESTE_AUTO_DEMO ativo: encerrando posição vendida.", "tamanho": 0}
        else:
            acao = "BUY" if (_ciclos_trade_rodados % 2 == 1) else "SELL"
            decisao = {
                "acao": acao,
                "motivo": f"TESTE_AUTO_DEMO ativo ({int(BINANCE_MAX_LEVERAGE)}x): teste controlado.",
                "tamanho": 0,
            }

    decisao["simbolo"] = simbolo
    _anotar_decisao(decisao, av)
    log_acao["decisao"] = decisao

    if acao in ("BUY", "SELL"):
        fechando = pos_atual != 0 and ((pos_atual > 0 and acao == "SELL") or (pos_atual < 0 and acao == "BUY"))
        if fechando:
            qtd_final = abs(pos_atual)
        else:
            qtd_final = _calcular_quantidade_demo(capital_disp, preco, stop_pct, simbolo)
        if qtd_final <= 0:
            decisao.update({"acao": "WAIT", "motivo": "Saldo insuficiente para o notional mínimo dentro dos limites de margem/alavancagem (4x).", "tamanho": 0})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return _concluir_ciclo(decisao, av)

        # Limite de margem total somada entre as posições abertas (só no modo multi-ativo)
        if operar_multi and not fechando:
            motivo_margem = _motivo_margem_total(saldo_usdt, qtd_final, preco, abertas)
            if motivo_margem:
                decisao.update({"acao": "WAIT", "tamanho": 0, "motivo": motivo_margem})
                _anotar_decisao(decisao, av)
                _registrar_wait(log_acao, decisao["motivo"], preco)
                return _concluir_ciclo(decisao, av)

        # Trava final anti-taxa / risco-retorno, imediatamente antes de abrir qualquer posição nova
        if not fechando and stop_pct and tp_pct:
            custo_pre = _custo_total_taxas_pct(acao, sinal.get("funding_pct") if sinal else None)
            if tp_pct < FATOR_TAXA_MIN * custo_pre or tp_pct < stop_pct * RR_MINIMO - 1e-9:
                decisao.update({
                    "acao": "WAIT", "tamanho": 0,
                    "motivo": f"Trava anti-taxa: alvo {tp_pct:.2f}% < {FATOR_TAXA_MIN:g}x custo {custo_pre:.2f}% ou RR < 1:{RR_MINIMO:g}.",
                })
                _anotar_decisao(decisao, av)
                _registrar_wait(log_acao, decisao["motivo"], preco)
                return _concluir_ciclo(decisao, av)

        if not fechando and not TESTE_AUTO_DEMO:
            sp = _spread_pct(simbolo)
            if sp is not None and sp > MAX_SPREAD_PCT:
                decisao.update({"acao": "WAIT", "tamanho": 0,
                                "motivo": f"Spread de {simbolo} em {sp:.3f}% (> {MAX_SPREAD_PCT:.3f}%): entrada adiada."})
                _anotar_decisao(decisao, av)
                _registrar_wait(log_acao, decisao["motivo"], preco)
                return _concluir_ciclo(decisao, av)

        if not fechando and not garantir_alavancagem(simbolo, forcar=True):
            decisao.update({"acao": "WAIT", "tamanho": 0,
                            "motivo": f"Não consegui configurar alavancagem {LEVERAGE}x na Binance; entrada cancelada."})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return _concluir_ciclo(decisao, av)

        if not fechando and PROTECAO_EXCHANGE:
            _seguro(_limpar_ordens_protecao, True, simbolo)  # nenhuma ordem velha pendurada antes de abrir posição nova
        t_envio = time.time()
        via_limit = False
        if fechando or TESTE_AUTO_DEMO or not ENTRADA_LIMIT:
            ordem, ok = enviar_ordem(acao, qtd_final, reduce_only=fechando, simbolo=simbolo)
        else:
            via_limit = True
            ordem, ok, qtd_exec = enviar_ordem_limit(acao, qtd_final, False, fallback_market=LIMIT_FALLBACK_MARKET, simbolo=simbolo,
                                                  espera_seg=(6 if abertas else None))
            if ok and qtd_exec > 0:
                qtd_final = qtd_exec
        log_acao["ordem"] = ordem
        b2_salvar(f"trades/log_{int(time.time())}.json", log_acao)
        if ok:
            decisao["tamanho"] = qtd_final
            novo = {_k("ultima_ordem_ts", simbolo): time.time()}
            if not fechando:
                novo.update({
                    _k("entrada_ts", simbolo): time.time(),
                    _k("entrada_lado", simbolo): acao,
                    _k("entrada_preco", simbolo): preco,
                    _k("entrada_motivo", simbolo): decisao.get("motivo", "")[:160],
                    _k("entrada_score", simbolo): sinal["score"] if sinal else None,
                    _k("entrada_vol", simbolo): sinal.get("vol_ratio") if sinal else None,
                    _k("entrada_feat", simbolo): ({"atr": sinal.get("atr_pct"), "rsi": sinal.get("rsi"),
                                                   "hora": time.gmtime().tm_hour} if sinal else {}),
                    _k("sl_pct", simbolo): stop_pct,
                    _k("tp_pct", simbolo): tp_pct,
                    _k("pico_pct", simbolo): 0.0,
                    _k("ultimo_motivo_saida", simbolo): None,
                    _k("entrada_envio_ts", simbolo): t_envio,
                    _k("stop_liquido_atual", simbolo): None,   # a vigília inicializa (stop inicial da estratégia)
                    _k("stop_liquido_inicial", simbolo): None,
                    _k("ultimo_degrau_armado", simbolo): 0,
                    _k("taxa_entrada_usdt", simbolo): None,
                })
            else:
                novo[_k("ultimo_motivo_saida", simbolo)] = "TESTE_AUTO_DEMO"
            salvar_estado(**novo)
            if not fechando:
                _seguro(armar_protecoes_exchange, None, stop_pct, tp_pct, None, simbolo)  # stop + alvo reais na Binance
            alav_int = LEVERAGE
            log(f"[Trade] Ordem {acao} ({qtd_final} {simbolo} @ {alav_int}x) enviada na Demo em {preco}.")
        else:
            if via_limit:
                motivo_falha = f"Limit post-only não executou em {LIMIT_ESPERA_SEG}s; entrada cancelada sem pagar taker ({str(ordem)[:80]})"
            else:
                motivo_falha = f"Ordem rejeitada pela Binance: {str(ordem)[:120]}"
            decisao.update({"acao": "WAIT", "motivo": motivo_falha, "tamanho": 0})
            log(f"[Trade] Ordem {acao} {simbolo} rejeitada: {ordem}")
    else:
        decisao["tamanho"] = 0
        _registrar_wait(log_acao, decisao.get("motivo", ""), preco)

    return _concluir_ciclo(decisao, av)


def enviar_telegram(msg, chat_id=None):
    destino = str(chat_id or TG_CHAT_ID).strip()
    if not TG_TOKEN or not destino:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json={"chat_id": destino, "text": msg[:4000]},
            timeout=(4, 8),
        )
        return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


def montar_relatorio_de_hora_em_hora():
    """Monta o resumo horário com lucro/prejuízo, saldo, desenvoltura e aprendizados acumulados."""
    _restaurar_contadores()
    horas_ativas = max(0.1, (time.time() - _inicio_bot_ts) / 3600.0)
    res = consultar_resultados_binance()

    if res:
        resultado_realizado_liquido = (
            res["ganhos_realizados"]
            + res["perdas_realizadas"]
            + res["taxas_e_funding"]
        )
        resultado_total_com_aberto = resultado_realizado_liquido + res["pnl_aberto"]
        variacao_sessao = (
            f"{res['saldo'] - _saldo_inicial_sessao:+.4f} USDT"
            if _saldo_inicial_sessao is not None
            else "sem base inicial"
        )
        bloco_binance = (
            f"💰 Saldo Demo: {res['saldo']:.2f} USDT (variação sessão: {variacao_sessao})\n"
            f"🟢 Lucro realizado (24h): +{res['ganhos_realizados']:.4f} USDT\n"
            f"🔴 Prejuízo realizado (24h): {res['perdas_realizadas']:.4f} USDT\n"
            f"💸 Taxas/Funding (24h): {res['taxas_e_funding']:.4f} USDT\n"
            f"📊 Resultado líquido realizado (24h): {resultado_realizado_liquido:+.4f} USDT\n"
            f"📈 PnL aberto agora: {res['pnl_aberto']:+.4f} USDT\n"
            f"🧮 Resultado total (realizado + aberto): {resultado_total_com_aberto:+.4f} USDT\n"
            f"📌 Posições abertas: {_texto_posicoes_degraus(res)}"
        )
    else:
        bloco_binance = "⚠️ Não consegui ler os dados da Binance Demo neste ciclo."

    bloco_aprendizado = _resumo_aprendizado_limpo()

    desenvoltura = (
        f"⏱️ Online há {horas_ativas:.1f}h | Ciclos de trade: {_ciclos_trade_rodados} "
        f"| Ordens enviadas: {_ordens_executadas_sessao} | Ciclos de estudo: {_ciclos_estudo_rodados} "
        f"| Chamadas LLM evitadas: {_chamadas_llm_evitadas}"
    )

    bloco_dir = (
        f"\n🧭 Direção (avaliações acumuladas): LONG {_cont_direcoes['LONG']} | SHORT {_cont_direcoes['SHORT']} "
        f"| WAIT {_cont_direcoes['WAIT']} | limiar LONG >= +{SCORE_MIN} / SHORT <= -{SCORE_MIN}"
    )
    if _ultimo_sinal_info:
        bloco_dir += f"\n🧭 Último ciclo: {_ultimo_sinal_info.get('resumo', '')}"
        if _ultimo_sinal_info.get("detalhe"):
            bloco_dir += f" [{_ultimo_sinal_info['detalhe']}]"
        bloco_dir += f"\n📝 Motivo: {_ultimo_sinal_info.get('motivo', '')}"
    desenvoltura += bloco_dir
    desenvoltura += (_seguro(_linha_placar, (res or {}).get("saldo")) or "")
    desenvoltura += _linha_lote()
    desenvoltura += (_seguro(_linha_supervisor) or "")
    desenvoltura += (_seguro(_linha_bloqueios) or "")
    desenvoltura += f"\n🏆 Ranking da última varredura: {_ultimo_ranking_txt}"
    _est_p = carregar_estado()
    _ab = _posicoes_abertas()
    if _ab is None:
        _txt_prot = "posições indisponíveis agora"
    elif not _ab:
        _txt_prot = "sem posição aberta"
    else:
        _arm = sum(1 for p in _ab if _est_p.get(_k("stop_ex", p["simbolo"])))
        _txt_prot = f"stop armado em {_arm} de {len(_ab)} posição(ões)"
    desenvoltura += (
        f"\n🛡️ Proteção na Binance: {'ligada' if PROTECAO_EXCHANGE else 'desligada'} | {_txt_prot} "
        f"| saída de lucro pelos degraus (sem alvo fixo)"
    )
    if _multi_ativo_ativo():
        desenvoltura += (
            f"\n🌐 Multi-ativo: operando {', '.join(_simbolos_operaveis())} | máx. {MAX_POSICOES_ABERTAS} posições abertas "
            f"| margem total <= {MARGEM_TOTAL_MAX_PCT*100:.0f}% do saldo"
        )
        protegidos = [s for s in _simbolos_gerenciados() if s != BINANCE_SYMBOL
                      and (_est_p.get(_k("stop_ex", s)) or _est_p.get(_k("tp_ex", s)))]
        if protegidos:
            desenvoltura += f"\n🛡️ Também protegidos na Binance: {', '.join(protegidos)}"

    estado = carregar_estado()
    pausa_ate = float(estado.get("pausa_ate") or 0)
    linhas_risco = []
    for lado in ("BUY", "SELL"):
        e = estatisticas_lado(lado)
        if e["n"]:
            linhas_risco.append(f"{lado}: {e['n']} trades, acerto {e['winrate']*100:.0f}%, média {e['media']:+.4f} USDT")
    if _pausa_manual:
        linhas_risco.append("⏸️ Pausa manual ativa")
    elif pausa_ate > time.time():
        linhas_risco.append(f"⏸️ Pausa por perdas seguidas por mais {(pausa_ate - time.time())/3600:.1f}h")
    bloco_risco = ("\n🎯 Desempenho próprio:\n" + "\n".join(f"• {l}" for l in linhas_risco)) if linhas_risco else ""

    return (
        "⏰ RELATÓRIO HORÁRIO DO ZEUS (BINANCE DEMO)\n\n"
        f"{bloco_binance}\n\n"
        f"⚡ Desenvoltura:\n{desenvoltura}\n"
        f"{bloco_risco}\n\n"
        f"📚 O que ele aprendeu e acumulou:\n{bloco_aprendizado}"
    )


# ================= DATA/HORA (BRT) =================
try:
    _TZ_BR = ZoneInfo("America/Sao_Paulo")
except Exception:
    _TZ_BR = timezone(timedelta(hours=-3))


def _fmt_dt(ts):
    try:
        return datetime.fromtimestamp(float(ts), _TZ_BR).strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return "-"


def enviar_telegram_longo(msg, chat_id=None):
    """Envia texto grande em blocos de até 3800 caracteres (quebrando em linhas). Cada bloco tem 2 tentativas.
    Retorna True SÓ se o Telegram aceitou todos os blocos."""
    destino = str(chat_id or TG_CHAT_ID).strip()
    if not TG_TOKEN or not destino:
        log("[Telegram] TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID não configurados; mensagem NÃO enviada.")
        return False
    blocos, atual = [], ""
    for linha in str(msg).split("\n"):
        while len(linha) > 3800:
            if atual:
                blocos.append(atual)
                atual = ""
            blocos.append(linha[:3800])
            linha = linha[3800:]
        if atual and len(atual) + len(linha) + 1 > 3800:
            blocos.append(atual)
            atual = linha
        else:
            atual = f"{atual}\n{linha}" if atual else linha
    if atual:
        blocos.append(atual)
    for bloco in blocos:
        if not (enviar_telegram(bloco, destino) or (time.sleep(2) or enviar_telegram(bloco, destino))):
            log("[Telegram] Falha ao enviar um bloco da mensagem.")
            return False
    return True


# ================= LOTE DE META (+10 USDT LÍQUIDOS) — PERSISTIDO EM JSON LOCAL =================
_lock_lote = threading.RLock()
_lock_envio_lote = threading.Lock()


def _lote_padrao(numero=1):
    return {"lote_numero": numero, "lucro_liquido_lote_atual": 0.0, "trades": [], "iniciado_em": int(time.time())}


def _lote_carregar():
    with _lock_lote:
        try:
            with open(LOTE_ARQUIVO, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("trades"), list):
                d.setdefault("lote_numero", 1)
                d["lucro_liquido_lote_atual"] = round(sum(float(t.get("liquido", 0) or 0) for t in d["trades"]), 6)
                return d
            log("[Lote] Arquivo do lote com formato inesperado; ignorando.")
        except FileNotFoundError:
            d = None
            try:  # espelho no B2 (a nuvem pode apagar o disco local ao reiniciar)
                d = b2_baixar(LOTE_B2)
            except Exception:
                d = None
            if isinstance(d, dict) and isinstance(d.get("trades"), list):
                d["lucro_liquido_lote_atual"] = round(sum(float(t.get("liquido", 0) or 0) for t in d["trades"]), 6)
                return d
        except Exception as e:
            log(f"[Lote] Erro ao ler {LOTE_ARQUIVO}: {e}")
        return _lote_padrao()


def _lote_salvar(d):
    with _lock_lote:
        d["lucro_liquido_lote_atual"] = round(sum(float(t.get("liquido", 0) or 0) for t in d["trades"]), 6)
        tmp = LOTE_ARQUIVO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, LOTE_ARQUIVO)  # gravação atômica
    try:
        b2_salvar(LOTE_B2, d)
    except Exception:
        pass


def registrar_trade_lote(trade):
    """Acrescenta um trade fechado ao lote (sem duplicar pelo id) e verifica se a meta foi batida."""
    with _lock_lote:
        d = _lote_carregar()
        if any(t.get("id") == trade.get("id") for t in d["trades"]):
            return
        d["trades"].append(trade)
        _lote_salvar(d)
        log(f"[Lote] Trade {trade.get('lado')} registrado: líquido {trade.get('liquido', 0):+.4f} | "
            f"lote {d['lucro_liquido_lote_atual']:+.4f}/{META_LOTE_USDT:.2f} USDT")
    verificar_meta_lote()


def _registrar_trade_lote_fechado(simbolo, ctx, realizado, taxas, liquido, estado):
    ctx = ctx or {}
    lado = ctx.get("lado") or ("LONG" if estado.get(_k("entrada_lado", simbolo)) == "BUY" else "SHORT")
    saida_ts = float(ctx.get("saida_ts") or time.time())
    trade = ({
        "id": f"{simbolo}-{int(saida_ts * 1000)}",
        "simbolo": simbolo,
        "lado": lado,
        "entrada_preco": ctx.get("entrada_preco") or estado.get(_k("entrada_preco", simbolo)),
        "saida_preco": ctx.get("saida_preco"),
        "entrada_ts": ctx.get("entrada_ts") or estado.get(_k("entrada_ts", simbolo)),
        "saida_ts": saida_ts,
        "motivo_saida": ctx.get("motivo") or estado.get(_k("ultimo_motivo_saida", simbolo)) or "n/d",
        "score": ctx.get("score") if ctx.get("score") is not None else estado.get(_k("entrada_score", simbolo)),
        "vol_ratio": ctx.get("vol_ratio") if ctx.get("vol_ratio") is not None else estado.get(_k("entrada_vol", simbolo)),
        "atr": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("atr"),
        "rsi": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("rsi"),
        "hora": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("hora"),
        "pnl_bruto": round(float(realizado), 6),
        "taxas_funding": round(float(taxas), 6),
        "liquido": round(float(liquido), 6),
    })
    _hist_registrar(trade)       # alimenta supervisor (pausa/risk-off) e auditor
    registrar_trade_lote(trade)  # alimenta o lote de meta


# ================= AGENTES: SUPERVISOR DE DESEMPENHO + AUDITOR (aprendem com os trades REAIS) =================
_lock_hist = threading.RLock()
_hist_cache = None
_novos_desde_auditoria = 0


def _hist_carregar():
    global _hist_cache
    with _lock_hist:
        if _hist_cache is None:
            try:
                with open(HISTORICO_ARQUIVO, encoding="utf-8") as f:
                    d = json.load(f)
                _hist_cache = d if isinstance(d, list) else []
            except Exception:
                _hist_cache = []
        return _hist_cache


def _hist_registrar(trade):
    """Guarda os últimos 200 trades fechados (líquido, bruto, taxas) e dispara a auditoria a cada N trades."""
    global _novos_desde_auditoria
    with _lock_hist:
        h = _hist_carregar()
        if any(t.get("id") == trade.get("id") for t in h):
            return
        h.append({k: trade.get(k) for k in ("id", "simbolo", "lado", "liquido", "pnl_bruto", "taxas_funding",
                                           "motivo_saida", "entrada_ts", "saida_ts", "score", "vol_ratio", "atr", "rsi", "hora")})
        del h[:-200]
        try:
            tmp = HISTORICO_ARQUIVO + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(h, f, ensure_ascii=False)
            os.replace(tmp, HISTORICO_ARQUIVO)
        except Exception as e:
            log(f"[Supervisor] Histórico não gravado: {e}")
        _novos_desde_auditoria += 1
        disparar = _novos_desde_auditoria >= AUDITORIA_A_CADA_TRADES
        if disparar:
            _novos_desde_auditoria = 0
    if disparar:
        threading.Thread(target=_auditar_desempenho, daemon=True).start()


def _liq(t):
    return float(t.get("liquido") or 0.0)


def _supervisor_bloqueia(simbolo, lado):
    """Pausa o par+lado quando os últimos SUP_MIN_TRADES trades dele somam negativo: espera SUP_PAUSA_SEG
    desde o último fechamento e então volta a tentar (se perder de novo, pausa de novo)."""
    L = "LONG" if lado in ("BUY", "LONG") else "SHORT"
    h = [t for t in _hist_carregar() if t.get("simbolo") == simbolo and t.get("lado") == L][-SUP_MIN_TRADES:]
    if len(h) < SUP_MIN_TRADES:
        return None
    soma = sum(_liq(t) for t in h)
    ultimo = max(float(t.get("saida_ts") or 0) for t in h)
    resta = SUP_PAUSA_SEG - (time.time() - ultimo)
    if soma < 0 and resta > 0:
        return (f"Supervisor: {simbolo} {L} somou {soma:+.2f} USDT nos últimos {len(h)} trades; "
                f"pausado por mais {int(resta // 60)} min.")
    return None


def _fator_risco():
    """RISK-OFF: se os últimos RISK_OFF_JANELA trades (qualquer par) somam <= -RISK_OFF_PERDA_USDT, o tamanho cai
    para RISK_OFF_FATOR (50%) até a sequência se recuperar. Nunca aumenta além do teto de 10% de margem."""
    h = _hist_carregar()[-RISK_OFF_JANELA:]
    if len(h) >= RISK_OFF_JANELA and sum(_liq(t) for t in h) <= -RISK_OFF_PERDA_USDT:
        return RISK_OFF_FATOR
    return 1.0


def _linha_supervisor():
    h = _hist_carregar()
    ult = h[-RISK_OFF_JANELA:]
    modo = f"RISK-OFF (tamanho {int(RISK_OFF_FATOR * 100)}%)" if _fator_risco() < 1.0 else "normal"
    pausados = []
    for simb in sorted({t.get("simbolo") for t in h if t.get("simbolo")}):
        for lado in ("BUY", "SELL"):
            if _supervisor_bloqueia(simb, lado):
                pausados.append(f"{simb} {'LONG' if lado == 'BUY' else 'SHORT'}")
    return (f"\n🧑‍⚖️ Supervisor: modo {modo} | últimos {len(ult)} trades: {sum(_liq(t) for t in ult):+.2f} USDT"
            + (f" | pausados: {', '.join(pausados)}" if pausados else "")
            + (f" | regimes pausados: {', '.join(n for (_d, n) in _seletor_pausados())}" if _seletor_pausados() else ""))


def _feat_buckets(score, vol, atr, rsi, hora, simbolo, lado):
    """Regime do trade em cada dimensão: {dimensão: nome}. Dimensões sem dado ficam de fora."""
    d = {}
    if score is not None:
        d["score"] = "score 2" if abs(int(score)) <= 2 else "score 3+"
    if vol is not None:
        d["volume"] = "volume baixo (<1.0)" if float(vol) < 1.0 else "volume alto (>=1.0)"
    if atr is not None:
        d["atr"] = "ATR baixo (<0.35%)" if float(atr) < 0.35 else "ATR alto (>=0.35%)"
    if rsi is not None:
        r = float(rsi) if lado == "LONG" else 100.0 - float(rsi)  # espelhado para SHORT
        d["rsi"] = "RSI frio (<55)" if r < 55 else ("RSI médio (55-65)" if r < 65 else "RSI quente (>=65)")
    if hora is not None:
        h0 = int(hora) // 6 * 6
        d["hora"] = f"UTC {h0:02d}-{h0 + 6:02d}h"
    if simbolo:
        d["par"] = str(simbolo)
    if lado:
        d["lado"] = lado
    return d


def _bucket_stats():
    """{(dimensão, regime): (n, soma líquida, último fechamento)} sobre os últimos SEL_JANELA trades do regime."""
    grupos = {}
    for t in _hist_carregar():
        for dim, nome in _feat_buckets(t.get("score"), t.get("vol_ratio"), t.get("atr"), t.get("rsi"),
                                       t.get("hora"), t.get("simbolo"), t.get("lado")).items():
            grupos.setdefault((dim, nome), []).append(t)
    return {k: (len(v[-SEL_JANELA:]), sum(_liq(x) for x in v[-SEL_JANELA:]),
                max(float(x.get("saida_ts") or 0) for x in v[-SEL_JANELA:])) for k, v in grupos.items()}


def _seletor_pausados(st=None):
    """Em cada dimensão pausa (2h) o PIOR regime se ele perde de verdade (>= SEL_MIN_TRADES trades e soma <=
    -SEL_PERDA_MIN_USDT) e existe outro regime da mesma dimensão rendendo mais por trade. O melhor nunca é pausado,
    então o robô sempre concentra nos regimes que pagam em vez de ficar parado."""
    st = st or _bucket_stats()
    por_dim = {}
    for (dim, nome), (n, soma, ult) in st.items():
        por_dim.setdefault(dim, []).append((nome, n, soma, ult))
    pausados = {}
    for dim, itens in por_dim.items():
        base = [x for x in itens if x[1] >= 5]
        if len(base) < 2:
            continue
        melhor = max(base, key=lambda x: x[2] / x[1])
        candidatos = [x for x in itens if x[1] >= SEL_MIN_TRADES and x[2] <= -SEL_PERDA_MIN_USDT
                      and time.time() - x[3] < SUP_PAUSA_SEG and x[0] != melhor[0]
                      and (x[2] / x[1]) < (melhor[2] / melhor[1])]
        if candidatos:
            pior = min(candidatos, key=lambda x: x[2] / x[1])
            pausados[(dim, pior[0])] = (pior[1], pior[2], melhor[0], melhor[2])
    return pausados


def _seletor_bloqueia(sinal, simbolo=None, lado=None):
    p = _seletor_pausados()
    if not p:
        return None
    if lado in ("BUY", "LONG"):
        L = "LONG"
    elif lado in ("SELL", "SHORT"):
        L = "SHORT"
    else:
        L = "LONG" if sinal.get("score", 0) > 0 else "SHORT"
    meus = _feat_buckets(sinal.get("score"), sinal.get("vol_ratio"), sinal.get("atr_pct"), sinal.get("rsi"),
                         time.gmtime().tm_hour, simbolo, L)
    for dim, nome in meus.items():
        if (dim, nome) in p:
            n, soma, outro, soma2 = p[(dim, nome)]
            return (f"Seletor: {dim} '{nome}' somou {soma:+.2f} USDT nos últimos {n} trades, enquanto '{outro}' "
                    f"somou {soma2:+.2f}; priorizando o que paga.")
    return None


def _linhas_extras_auditoria():
    h = _hist_carregar()[-40:]
    linhas = []
    por_saida = {}
    for t in h:
        cod = str(t.get("motivo_saida") or "n/d").split(" —")[0].split(" ")[0]
        n, v = por_saida.get(cod, (0, 0.0))
        por_saida[cod] = (n + 1, v + _liq(t))
    if por_saida:
        linhas.append("Por tipo de saída: " + " | ".join(f"{k} {n}x {v:+.2f}" for k, (n, v) in sorted(por_saida.items())))
    st = _bucket_stats()
    if st:
        top = sorted((x for x in st.items() if x[1][0] >= 5), key=lambda x: x[1][1] / x[1][0])
        pior = [x for x in top if x[1][1] < 0][:2]
        melhor = [x for x in top[::-1] if x[1][1] > 0][:2]
        fmt = lambda it: f"{it[0][1]} ({it[1][0]} trades, {it[1][1]:+.2f})"
        if pior:
            linhas.append("Regimes que mais perdem: " + " | ".join(fmt(i) for i in pior))
        if melhor:
            linhas.append("Regimes que mais pagam: " + " | ".join(fmt(i) for i in melhor))
    return linhas


def _estatisticas_hist(n=20):
    h = _hist_carregar()[-n:]
    if not h:
        return None
    ganhos = [_liq(t) for t in h if _liq(t) > 0]
    perdas = [_liq(t) for t in h if _liq(t) <= 0]
    mg = sum(ganhos) / len(ganhos) if ganhos else 0.0
    mp = abs(sum(perdas) / len(perdas)) if perdas else 0.0
    bruto = sum(float(t.get("pnl_bruto") or 0) for t in h)
    taxas = sum(float(t.get("taxas_funding") or 0) for t in h)
    grupos = {}
    for t in h:
        grupos.setdefault((t.get("simbolo"), t.get("lado")), []).append(_liq(t))
    return {"n": len(h), "acerto": len(ganhos) / len(h) * 100, "ganho_medio": mg, "perda_media": mp,
            "equilibrio": (mp / (mg + mp) * 100) if (mg + mp) else 0.0, "liquido": sum(_liq(t) for t in h),
            "bruto": bruto, "taxas": taxas, "grupos": {f"{k[0]} {k[1]}": (len(v), sum(v)) for k, v in grupos.items()}}


def _auditar_desempenho():
    """Agente Auditor: números reais dos últimos trades (sempre) + comentário do LLM (se houver cota)."""
    try:
        e = _estatisticas_hist(20)
        if not e:
            return
        grupos = " | ".join(f"{k}: {n} trades, {v:+.2f}" for k, (n, v) in sorted(e["grupos"].items(), key=lambda x: x[1][1]))
        texto = (
            f"🔎 AUDITORIA DO ZEUS (últimos {e['n']} trades)\n"
            f"Líquido {e['liquido']:+.2f} USDT = bruto {e['bruto']:+.2f} + taxas/funding {e['taxas']:+.2f}\n"
            f"Acerto {e['acerto']:.0f}% | ganho médio +{e['ganho_medio']:.2f} | perda média -{e['perda_media']:.2f}\n"
            f"Para empatar com esse payoff, o acerto precisa ser {e['equilibrio']:.0f}%\n"
            f"Taxa média por trade {abs(e['taxas']) / e['n']:.2f} USDT | bruto médio por trade {e['bruto'] / e['n']:+.2f} USDT\n"
            f"Por par/lado (pior → melhor): {grupos}"
        )
        for linha in _linhas_extras_auditoria():
            texto += "\n" + linha
        prompt = (
            "Você é o auditor de risco de um robô de trading de futuros (demo). Com base SOMENTE nestes números reais, "
            "aponte em no máximo 5 linhas curtas e completas: (1) o principal motivo do resultado, (2) 2 ajustes práticos. "
            "Não prometa lucro.\n" + texto
        )
        try:
            comentario = chamar_ia(prompt, "", json_mode=False)
        except Exception:
            comentario = None
        if comentario:
            texto += "\n\n🧠 Auditor (IA):\n" + _recortar_em_frases(comentario, 700)
        enviar_telegram_longo(texto)
    except Exception as ex:
        log(f"[Auditor] Erro: {ex}")


def _num(v, casas=2):
    try:
        return f"{float(v):,.{casas}f}"
    except (TypeError, ValueError):
        return "-"


def _montar_mensagem_meta(trades, total, numero):
    trades = sorted(trades, key=lambda t: float(t.get("saida_ts") or 0))
    assunto = f"[ZEUS] Meta de +10 USDT Atingida — Lote de +{total:.2f} USDT Líquidos"
    linhas = [f"Lote #{numero} fechado com {len(trades)} trade(s) em ordem cronológica.", ""]
    for i, t in enumerate(trades, 1):
        linhas.append(
            f"{i}) {t.get('simbolo')} {t.get('lado')} | {_fmt_dt(t.get('saida_ts'))}\n"
            f"   entrada {_num(t.get('entrada_preco'), 4)} → saída {_num(t.get('saida_preco'), 4)}\n"
            f"   saída: {t.get('motivo_saida')}\n"
            f"   PnL bruto {float(t.get('pnl_bruto', 0) or 0):+.4f} | taxas/funding {float(t.get('taxas_funding', 0) or 0):+.4f}"
            f" | líquido {float(t.get('liquido', 0) or 0):+.4f} USDT"
        )
    linhas += ["", f"✅ TOTAL LÍQUIDO DO LOTE: {total:+.4f} USDT"]
    return assunto, "\n".join(linhas)


def verificar_meta_lote():
    """Se lucro_liquido_lote_atual >= META_LOTE_USDT: envia ao Telegram o relatório com TODO o acumulado e só então zera o lote
    (remove da lista exatamente os trades que foram enviados). Falha de envio mantém tudo para nova tentativa."""
    if not _lock_envio_lote.acquire(blocking=False):
        return False
    try:
        with _lock_lote:
            d = _lote_carregar()
            enviados = list(d["trades"])
            total = round(sum(float(t.get("liquido", 0) or 0) for t in enviados), 6)
            numero = int(d.get("lote_numero", 1))
        if enviados and total <= -LOTE_PISO_RECOMECO_USDT:
            with _lock_lote:  # arquiva o lote negativo (fica no histórico) e a contagem dos +10 recomeça do zero
                atual = _lote_carregar()
                ids = {t.get("id") for t in enviados}
                restantes = [t for t in atual["trades"] if t.get("id") not in ids]
                try:
                    try:
                        with open(LOTE_HISTORICO_ARQUIVO, encoding="utf-8") as f:
                            hist = json.load(f)
                    except Exception:
                        hist = []
                    hist.append({"lote_numero": numero, "total_liquido": total, "tipo": "prejuizo_arquivado",
                                 "arquivado_em": int(time.time()), "trades": enviados})
                    with open(LOTE_HISTORICO_ARQUIVO, "w", encoding="utf-8") as f:
                        json.dump(hist, f, ensure_ascii=False, indent=2)
                except Exception as e:
                    log(f"[Lote] Aviso: histórico não gravado: {e}")
                novo = _lote_padrao(numero + 1)
                novo["trades"] = restantes
                _lote_salvar(novo)
            enviar_telegram(f"🔄 Lote #{numero} arquivado com {total:+.2f} USDT ({len(enviados)} trades). "
                            f"A meta de +{META_LOTE_USDT:.0f} USDT recomeça do zero no lote #{numero + 1}; "
                            f"o placar da banca continua mostrando a diferença real até {SALDO_INICIAL_REF:.0f}.")
            return False
        if not enviados or total < META_LOTE_USDT - 1e-9:
            return False
        assunto, texto = _montar_mensagem_meta(enviados, total, numero)
        if not enviar_telegram_longo(f"🎯 {assunto}\n\n{texto}"):
            log(f"[Lote] Meta batida ({total:+.2f} USDT) mas o envio ao Telegram falhou; lote mantido, nova tentativa em 60s.")
            return False
        with _lock_lote:  # envio confirmado: agora sim zera
            atual = _lote_carregar()
            ids = {t.get("id") for t in enviados}
            restantes = [t for t in atual["trades"] if t.get("id") not in ids]
            try:
                try:
                    with open(LOTE_HISTORICO_ARQUIVO, encoding="utf-8") as f:
                        hist = json.load(f)
                except Exception:
                    hist = []
                hist.append({"lote_numero": numero, "total_liquido": total, "enviado_em": int(time.time()),
                             "trades": enviados})
                with open(LOTE_HISTORICO_ARQUIVO, "w", encoding="utf-8") as f:
                    json.dump(hist, f, ensure_ascii=False, indent=2)
            except Exception as e:
                log(f"[Lote] Aviso: histórico não gravado: {e}")
            novo = _lote_padrao(numero + 1)
            novo["trades"] = restantes
            _lote_salvar(novo)
        log(f"[Lote] Lote #{numero} enviado ({total:+.2f} USDT) e zerado.")
        return True
    finally:
        _lock_envio_lote.release()


_placar = {"min": None, "marco": 0}


def _placar_atualizar(saldo):
    """Marcos de +10 USDT desde o fundo da banca: avisa no Telegram a cada novo marco e quando passa da banca inicial."""
    if saldo is None:
        return
    if _placar["min"] is None or saldo < _placar["min"]:
        _placar["min"], _placar["marco"] = saldo, 0
        return
    marco = int((saldo - _placar["min"]) // PLACAR_MARCO_USDT)
    if marco > _placar["marco"]:
        _placar["marco"] = marco
        faltam = SALDO_INICIAL_REF - saldo
        enviar_telegram(
            f"📈 Zeus recuperou +{marco * PLACAR_MARCO_USDT:.0f} USDT desde o fundo ({_placar['min']:.2f} → {saldo:.2f}). "
            + (f"Faltam {faltam:.2f} para voltar a {SALDO_INICIAL_REF:.0f}." if faltam > 0
               else f"🏆 Acima da banca inicial de {SALDO_INICIAL_REF:.0f}!")
        )


def _linha_placar(saldo):
    if saldo is None:
        return ""
    fundo = _placar["min"] if _placar["min"] is not None else saldo
    faltam = SALDO_INICIAL_REF - saldo
    return (f"\n🏁 Placar: banca {saldo:.2f} | referência {SALDO_INICIAL_REF:.0f} | "
            + (f"faltam {faltam:.2f} para voltar" if faltam > 0 else f"{-faltam:.2f} acima da referência")
            + f" | fundo da sessão {fundo:.2f} ({saldo - fundo:+.2f})")


def _linha_lote():
    d = _lote_carregar()
    return (f"\n🎯 Lote atual: {d['lucro_liquido_lote_atual']:+.2f} / {META_LOTE_USDT:.2f} USDT líquidos "
            f"({len(d['trades'])} trades)")


# ================= TEXTO LIMPO DE APRENDIZADO (SEM CORTAR FRASES) =================
def _recortar_em_frases(texto, limite=300):
    """Resume em frases COMPLETAS e úteis (nunca corta no meio): tira markdown, títulos, numeração, 'persona',
    frases de enrolação ('guia', 'siga este...') e frases-título com vários ':'. Sem frase boa devolve ''."""
    t = re.sub(r"-{2,}|={2,}", " ", str(texto or ""))
    t = re.sub(r"\s+", " ", re.sub(r"[#*`>_]+", " ", t)).strip()
    t = re.sub(r"\s+\d+\.?$", "", t).strip()                                   # numeração solta no fim
    t = re.sub(r"^(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,}[\s,/()\-–]*)+:\s*", "", t)              # título em caixa alta: "GUIA X:"
    t = re.sub(r"(?:\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-ZÁÉÍÓÚÂÊÔÃÕÇ\-]*\b[\s,:/()\-–]*){3,}", " ", t)  # trecho de título em CAIXA ALTA
    t = re.sub(r"\b\d+\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])", "", t)                        # "1. Título"
    t = re.sub(r"\b(vs|ex|etc|aprox|obs|máx|mín|ref|fig|cap)\.", lambda m: m.group(1) + "\x00", t, flags=re.I)
    if not t:
        return ""
    frases = [f for f in re.split(r"(?<=[.!?])\s+", t) if f]

    def _lixo(fr):
        letras = [c for c in fr if c.isalpha()]
        caixa_alta = len(letras) > 12 and sum(c.isupper() for c in letras) / len(letras) > 0.6
        enrolacao = re.search(r"\b(guia|siga este|aqui est[aá]|a seguir|neste guia|ou[cç]a)\b|^eu sou", fr, re.I)
        return bool(caixa_alta or enrolacao or fr.count(":") >= 2)

    def _sem_rotulo(fr):  # "Alavancagem Segura e Margem: Texto..." -> "Texto..."
        m = re.match(r"^([^.:]{3,80}):\s+(?=\S)", fr)
        if m:
            palavras = [w for w in m.group(1).split() if len(w) > 3]
            if palavras and sum(w[0].isupper() for w in palavras) / len(palavras) >= 0.6:
                return fr[m.end():]
        return fr

    boas = [_sem_rotulo(f) for f in frases if not _lixo(f)]
    boas = [f for f in boas if f]
    if len(frases) == 1 and len(boas) == 1 and len(boas[0]) <= limite:  # nota curta e completa
        return boas[0].replace("\x00", ".").rstrip()
    saida = ""
    for fr in boas:
        if fr[-1] not in ".!?":  # inclui abreviação no fim ("vs.") ou texto truncado: descarta
            break
        cand = (saida + " " + fr).strip()
        if len(cand) > limite and saida:
            break
        saida = cand
        if len(saida) >= limite:
            break
    return saida.replace("\x00", ".")


def _resumo_aprendizado_limpo(max_estudos=3, max_licoes=3):
    linhas = []
    try:
        for e in buscar_estudos_trade_b2("", limite=max_estudos, incluir_licoes=False):
            topico = str(e.get("topico", "")).strip()
            resumo = _recortar_em_frases(e.get("resumo", ""), 320)
            if topico and resumo:
                linhas.append(f"• {topico}: {resumo}")
            elif topico:
                linhas.append(f"• {topico}")
    except Exception as ex:
        log(f"[Relatório] Falha ao ler estudos: {ex}")
    for nota in _ultimos_aprendizados_sessao[-max_licoes:]:
        n = _recortar_em_frases(nota, 320)
        if n and not any(n[:40] in l for l in linhas):
            linhas.append(f"• {n}")
    return "\n".join(linhas) if linhas else "• Aguardando o próximo ciclo de estudo em estudo_trade/ no B2."


def _texto_posicoes_degraus(res):
    """Posições abertas (todos os pares) com pnl_liquido e stop_liquido_atual (mesmo cálculo da vigília)."""
    abertas = _posicoes_abertas()
    if abertas is None:
        return ", ".join(res.get("posicoes_abertas") or []) or "indisponível (falha ao ler a Binance)"
    if not abertas:
        return "nenhuma"
    linhas = []
    for pos in abertas:
        simbolo = pos["simbolo"]
        with _lock_ordens:
            est = _garantir_estado_degraus(pos, simbolo)
            pnl, comp = calcular_pnl_liquido(pos, simbolo, est)
        stop = float(est.get(_k("stop_liquido_atual", simbolo)) or 0.0)
        ult = int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0)
        lado = "LONG" if pos["qtd"] > 0 else "SHORT"
        linhas.append(f"{simbolo} {lado} {abs(pos['qtd'])} @ {pos['entrada']:.4f} ({LEVERAGE}x) | "
                      f"PnL não realizado {comp['pnl_nr']:+.4f} | pnl_liquido {pnl:+.4f} USDT | "
                      f"stop_liquido_atual {stop:+.2f} USDT (degrau {ult})")
    return "; ".join(linhas)


def rotina_relatorio_horario():
    """Relatório 1 (desempenho e aprendizado) no Telegram a cada 1 hora, em horários fixos (sem acumular atraso)."""
    intervalo = max(60, TEMPO_RELATORIO_HORARIO)
    proximo = time.time() + intervalo
    while True:
        time.sleep(max(0.0, proximo - time.time()))
        proximo += intervalo
        if proximo < time.time():  # processo ficou parado: realinha
            proximo = time.time() + intervalo
        try:
            texto = montar_relatorio_de_hora_em_hora()
            enviado = enviar_telegram_longo(texto)
            for _ in range(3):  # reenvia (a cada 60s) se falhou, sem passar do próximo horário
                if enviado or time.time() + 60 >= proximo:
                    break
                time.sleep(60)
                enviado = enviar_telegram_longo(texto)
            log("✅ Relatório horário enviado ao Telegram." if enviado else "⚠️ Relatório horário NÃO foi enviado.")
        except Exception as e:
            log(f"[Relatório Horário] Erro: {e}")


def rotina_meta_lote():
    """Reenvia o relatório de meta ao Telegram se um envio anterior falhou (o lote só é zerado após o envio confirmado)."""
    while True:
        time.sleep(60)
        try:
            verificar_meta_lote()
        except Exception as e:
            log(f"[Lote] Erro: {e}")


def rotina_trade():
    """Loop em duas velocidades (até MAX_OPEN_POSITIONS posições simultâneas, em pares diferentes):
    - Vigília rápida (posições abertas): a cada INTERVALO_VIGILIA_SEG (3s), só API leve, sem LLM.
    - Varredura contínua (enquanto houver vaga): a cada INTERVALO_VARREDURA_SEG (20s), compara os pares livres e entra no melhor.
    Após lucro volta direto à varredura; após STOP_LOSS há cooldown de 60s (em _bloqueio_entrada)."""
    global _ciclos_trade_rodados, _ultima_entrada_ts, _ultimo_alerta_ocioso
    abertos_prev = set()
    ultimo_persist = 0.0
    ultimo_scan = 0.0
    erros_seguidos, houve_erro, ultimo_alerta_erro = 0, False, 0.0
    while True:
        if not houve_erro:
            erros_seguidos = 0
        houve_erro = False
        espera = INTERVALO_VARREDURA_SEG
        try:
            if not (BINANCE_KEY and BINANCE_SECRET):
                log("[Trade] Binance sem chave/segredo configurados.")
                time.sleep(INTERVALO_VARREDURA_SEG)
                continue
            abertas = _posicoes_abertas()
            if abertas is None:  # API falhou: nunca tratar como "sem posição"
                time.sleep(INTERVALO_VIGILIA_SEG)
                continue

            # posição que sumiu sem o bot fechar: stop na Binance (ou fechamento externo)
            for simb in sorted(abertos_prev - {p["simbolo"] for p in abertas}):
                _seguro(_conciliar_saida_exchange, simb)
                _processar_pos_fechamento(simb, None)

            # ---------- MODO VIGÍLIA RÁPIDA ----------
            restantes = set()
            for pos in abertas:
                dec = vigiar_posicao_rapida(pos, pos["simbolo"])
                if dec:
                    _processar_pos_fechamento(pos["simbolo"], dec)
                else:
                    restantes.add(pos["simbolo"])
            abertos_prev = restantes
            if restantes:
                _ultima_entrada_ts = time.time()  # com posição aberta não está ocioso
            if restantes and (len(restantes) >= MAX_OPEN_POSITIONS
                              or time.time() - ultimo_scan < INTERVALO_VARREDURA_SEG):
                time.sleep(INTERVALO_VIGILIA_SEG)  # vagas cheias, ou ainda não é hora da próxima varredura (20s)
                continue
            # há vaga livre (inclusive logo após fechar): varredura em busca da próxima entrada
            ultimo_scan = time.time()

            # ---------- MODO VARREDURA CONTÍNUA ----------
            _ciclos_trade_rodados += 1
            decisao = analisar_e_operar()
            if time.time() - ultimo_persist >= PERSISTIR_CONTADORES_SEG:
                ultimo_persist = time.time()
                try:
                    _persistir_contadores()
                except Exception as e:
                    log(f"[Trade] Falha ao persistir contadores: {e}")

            acao = decisao.get("acao", "WAIT")
            if acao in ("BUY", "SELL"):
                _ultima_entrada_ts = time.time()
            elif (not restantes and time.time() - _ultima_entrada_ts >= IDLE_ALERTA_SEG
                  and time.time() - _ultimo_alerta_ocioso >= IDLE_ALERTA_SEG):
                _ultimo_alerta_ocioso = time.time()
                enviar_telegram(
                    f"⏸️ Zeus sem entradas há {int((time.time() - _ultima_entrada_ts) // 60)} min (nenhuma posição aberta).\n"
                    f"🏆 Ranking: {_ultimo_ranking_txt}\n" + (_linha_bloqueios().strip() or "🚧 sem dados de bloqueio ainda")
                )
            notificar = acao != "WAIT" or (_ciclos_trade_rodados % max(1, TG_WAIT_A_CADA) == 0)
            if notificar:
                saldo = consultar_saldo()
                if saldo:
                    enviar_telegram(
                        "🤖 Relatório Zeus Trader\n"
                        f"💰 Saldo: {saldo['saldo']:.2f} USDT\n"
                        f"📈 PnL: {saldo['pnl']:.2f} USDT\n"
                        f"🧭 Direção: {_resumo_direcao(decisao)}\n"
                        f"🎯 Ação: {acao} {decisao.get('simbolo', '')} ({decisao.get('tamanho', 0)})\n"
                        f"🧠 Motivo: {decisao.get('motivo', 'Sem detalhes')}\n"
                        f"🏆 Ranking: {_ultimo_ranking_txt}\n"
                        f"🔎 {_ultimo_watchlist_txt[:700]}"
                    )
            if acao in ("BUY", "SELL") or restantes:
                espera = INTERVALO_VIGILIA_SEG  # entrou / há posição aberta: continua na vigília rápida
        except Exception as e:
            houve_erro = True
            erros_seguidos += 1
            log(f"[Trade] Erro na rotina: {e}")
            if erros_seguidos >= 3 and time.time() - ultimo_alerta_erro >= 600:
                ultimo_alerta_erro = time.time()
                enviar_telegram(f"⚠️ Zeus com erro repetido na rotina de trade ({erros_seguidos}x): {str(e)[:300]}")
        time.sleep(espera)


# ================= TELEGRAM LOOP (MAIN) =================
def gerar_resposta(texto):
    estudos = buscar_estudos_trade_b2(texto, limite=2, incluir_licoes=False)
    if estudos and any(k in texto.lower() for k in ("estudo", "trade", "alavanc", "grafico", "gráfico", "suporte", "risco")):
        top = estudos[0]
        return f"📘 De estudo_trade/ ({top.get('topico','')}):\n\n{top.get('resumo','')}"

    arquivos = b2_listar("memoria/")
    for arq in reversed(arquivos[-5:]):
        if arq["fileName"] in (ARQUIVO_LICOES_B2, ARQUIVO_ESTADO_B2):
            continue
        dados = b2_baixar(arq["fileName"], usar_cache=True)
        if isinstance(dados, dict) and texto.lower() in dados.get("topico", "").lower():
            return f"📚 Da minha memória:\n\n{dados.get('resumo', '')}"

    contexto = buscar_web(texto)
    prompt = (
        "VOCÊ É O ZEUS. Responda SEMPRE em português do Brasil, de forma direta e amigável.\n"
        f"Usuário: {texto}\n"
    )
    if estudos:
        resumo_est = "\n".join(f"- {e.get('topico','')}: {e.get('resumo','')[:220]}" for e in estudos)
        prompt += f"\nEstudos salvos em estudo_trade/:\n{resumo_est}\n"
    if contexto:
        prompt += f"Contexto da web e fontes diretas:\n{contexto}\n"

    resp = chamar_ia(prompt, contexto)
    if resp and any(k in texto.lower() for k in ("trade", "alavanc", "grafico", "gráfico", "suporte", "risco", "mercado", "btc", "futuros")):
        ts = int(time.time())
        b2_salvar(
            f"estudo_trade/consulta_{ts}.json",
            {"topico": texto[:120], "resumo": resp[:1500], "criado_em": ts},
        )
    return resp or "Poxa, meus servidores estão ocupados. Tente novamente em instantes!"


def tratar_update(att):
    global _pausa_manual
    msg = att.get("message") or att.get("edited_message") or {}
    texto = (msg.get("text") or "").strip()
    chat_id = str(msg.get("chat", {}).get("id", ""))
    data_msg = int(msg.get("date", 0) or 0)

    if not texto or not chat_id:
        return
    if TG_CHAT_ID and chat_id != TG_CHAT_ID:
        return
    if ZEUS_MODO == "janela" and data_msg and (time.time() - data_msg) > TG_MAX_IDADE:
        return

    texto_lower = texto.lower()
    if texto_lower == "status trade":
        s = consultar_saldo()
        resp = (
            f"💰 Saldo: {s['saldo']:.2f} | 📈 PnL: {s['pnl']:.2f}"
            if s
            else "❌ Erro ao acessar Binance Demo."
        )
    elif texto_lower in ("relatorio", "relatório"):
        resp = montar_relatorio_de_hora_em_hora()
    elif texto_lower in ("estudos trade", "ver estudos", "estudo trade"):
        estudos = buscar_estudos_trade_b2("", limite=5, incluir_licoes=False)
        if estudos:
            linhas = [f"• {e.get('topico','')} — {e.get('resumo','')[:140]}..." for e in estudos]
            resp = "📘 Estudos salvos em estudo_trade/:\n\n" + "\n\n".join(linhas)
        else:
            resp = "Ainda não há arquivos em estudo_trade/ no B2. Aguarde o próximo ciclo de estudo."
    elif texto_lower in ("licoes", "lições", "licoes trade", "lições trade"):
        resp = "📒 Diário de trades:\n\n" + (resumo_licoes_para_prompt() or "Ainda sem trades fechados avaliados.")
    elif texto_lower == "pausar trade":
        _pausa_manual = True
        resp = "⏸️ Novas entradas pausadas. Posições abertas continuam sob stop/alvo. Envie 'retomar trade' para voltar."
    elif texto_lower == "retomar trade":
        _pausa_manual = False
        salvar_estado(pausa_ate=0, perdas_seguidas=0)
        resp = "▶️ Entradas retomadas."
    else:
        resp = gerar_resposta(texto)

    enviar_telegram(resp, chat_id=chat_id)


def main():
    if not TG_TOKEN:
        log("Erro: TELEGRAM_BOT_TOKEN não configurado.")
        return

    log(resumo_provedores())
    log(f"[Config] Binance {'DEMO' if BINANCE_USE_DEMO else 'REAL'} -> {BINANCE_BASE_URL} | TESTE_AUTO_DEMO={TESTE_AUTO_DEMO} | vigília {INTERVALO_VIGILIA_SEG}s / varredura {INTERVALO_VARREDURA_SEG}s")
    log(
        f"[Config] Watchlist: {', '.join(WATCHLIST_SYMBOLS[:WATCHLIST_MAX])} | "
        + (
            f"execução multi-ativo em {', '.join(_simbolos_operaveis())} (máx. {MAX_POSICOES_ABERTAS} posições, "
            f"margem total <= {MARGEM_TOTAL_MAX_PCT*100:.0f}% do saldo)"
            if _multi_ativo_ativo() else f"execução somente em {BINANCE_SYMBOL}"
        )
    )
    custo_rt = _custo_total_taxas_pct()
    log(
        f"[Config] Alavancagem fixa {LEVERAGE}x | margem máx. {MAX_CAPITAL_PCT*100:.0f}% por trade | até {MAX_OPEN_POSITIONS} posições simultâneas (pares diferentes) | pares: {', '.join(_simbolos_operaveis())} | custo total est. ~{custo_rt:.2f}% | "
        f"stop {STOP_MIN_PCT}-{STOP_MAX_PCT}% | RR {ALVO_RR} | LONG >= +{SCORE_MIN} / SHORT <= -{SCORE_MIN} | cooldown {COOLDOWN_ORDEM_SEG}s"
    )

    log(
        f"[Config] Proteção na Binance {'ligada' if PROTECAO_EXCHANGE else 'desligada'} | degraus {STEP_SIZE_USDT:.2f} USDT "
        f"(+{STEP_BUFFER_USDT:.2f} de folga) | QUICK_TP {'sem teto' if not QUICK_TP_CAP_USDT else f'{QUICK_TP_CAP_USDT:.2f}'} | vigília {INTERVALO_VIGILIA_SEG}s / "
        f"varredura {INTERVALO_VARREDURA_SEG}s | cooldown só após STOP_LOSS ({COOLDOWN_APOS_STOP_SEG}s)"
    )
    if not TG_CHAT_ID:
        log("[Config] ⚠️ TELEGRAM_CHAT_ID ausente: relatórios horários e de meta NÃO serão enviados.")
    log(f"[Config] Relatórios no Telegram (horário + meta de lote) | lote em {LOTE_ARQUIVO} (meta {META_LOTE_USDT:.2f} USDT)")

    if ZEUS_MODO == "janela":
        base = f"https://api.telegram.org/bot{TG_TOKEN}"
        try:
            requests.get(f"{base}/deleteWebhook", timeout=(4, 8))
        except Exception:
            pass

        fim = time.time() + max(10, ZEUS_JANELA_SEG)
        offset = None
        while time.time() < fim:
            restante = max(1, min(25, int(fim - time.time())))
            params = {"timeout": restante}
            if offset:
                params["offset"] = offset
            try:
                r = requests.get(f"{base}/getUpdates", params=params, timeout=restante + 10)
                if r.status_code == 409:
                    log("ERRO 409: outro processo já está lendo este bot. Encerrando janela.")
                    break
                if r.status_code != 200:
                    time.sleep(2)
                    continue
                for att in r.json().get("result", []):
                    offset = att["update_id"] + 1
                    tratar_update(att)
            except Exception as e:
                log(f"Erro na janela Telegram: {e}")
                break

        if offset:
            try:
                requests.get(f"{base}/getUpdates", params={"offset": offset, "timeout": 0}, timeout=(4, 8))
            except Exception:
                pass
        return

    carregar_estado()
    threading.Thread(target=rotina_estudo, daemon=True).start()
    time.sleep(3)
    threading.Thread(target=rotina_trade, daemon=True).start()
    time.sleep(2)
    threading.Thread(target=rotina_relatorio_horario, daemon=True).start()
    threading.Thread(target=rotina_meta_lote, daemon=True).start()

    offset = None
    while True:
        try:
            params = {"timeout": 20}
            if offset:
                params["offset"] = offset

            r = requests.get(
                f"https://api.telegram.org/bot{TG_TOKEN}/getUpdates",
                params=params,
                timeout=25,
            )
            if r.status_code == 409:
                log("Aviso 409: outro leitor ativo no mesmo token; aguardando 10s...")
                time.sleep(10)
                continue
            if r.status_code != 200:
                time.sleep(3)
                continue

            for att in r.json().get("result", []):
                offset = att["update_id"] + 1
                tratar_update(att)

        except Exception as e:
            log(f"Erro no loop do Telegram: {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
