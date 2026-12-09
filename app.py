# ============================================================
# ZEUS 3.0 - app.py
# CHAVES: nunca coloque no código. Use .streamlit/secrets.toml (e adicione ao .gitignore)
# ou Settings > Secrets no Streamlit Cloud:
#   GROQ_API_KEY = "..."          GEMINI_API_KEY = "..."
#   GITHUB_API_KEY = "..."        (token com acesso ao GitHub Models)
#   NVIDIA_API_KEY = "..."  (NVIDIA NIM, build.nvidia.com — inferência gratuita;
#     aceita também NVIDIA_NIM_API_KEY como fallback, nessa ordem)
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
            session_id, prompt_texto, "nvidia",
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
    # Comandos da dark web e das lições entram aqui (e nao no modulo de
    # acessibilidade) para a ligacao ficar so no app.py.
    _linhas_dw = [
        "zeus darkweb <termo> — busca sites .onion na dark web",
        "zeus darkweb abrir <nº ou URL .onion> — abre a página e traz as informações",
        "abre <URL> — abre uma página e traz o texto (sem JavaScript neste servidor)",
        "testa <URL> — testa se o site carrega e mostra o resultado (sem JavaScript neste servidor)",
        "lê o arquivo <caminho> no GitHub — lê do repositório Danilo0071/zeus_pwa",
        "busca <termo> no código — procura no repositório",
        "lista os arquivos do repositório — mostra a estrutura",
        "zeus licoes — lista as lições aprendidas nas evoluções",
    ]
    _linhas_spotify = [
        "zeus toca <música> [de <artista>] — toca no Spotify",
        "zeus playlist <nome> — toca a playlist no Spotify (inclusive as suas privadas)",
        "zeus toca minhas curtidas — toca suas músicas curtidas no Spotify",
        "zeus toca o álbum <nome> / o CD <nome> — toca o álbum no Spotify",
        "zeus pausa / zeus continua — pausa ou retoma a música",
        "zeus pula / zeus volta — próxima ou anterior",
        "zeus volume <0-100> — ajusta o volume",
        "zeus aumenta o volume [mais um/dois] / zeus diminui o volume — volume em passos de 10",
        "zeus o que ta tocando — mostra a música atual",
    ]
    _linhas_trader = [
        "zeus saldo — último saldo salvo no B2 (saldo ao vivo só no Telegram)",
        "zeus posicoes — posições abertas (ao vivo só no Telegram)",
        "zeus trades [hoje] — trades das últimas 24h e últimos fechados",
        "zeus regras — regras aprendidas com os trades",
        "zeus por que nao entrou — por que o trader não entrou (ao vivo só no Telegram)",
        "zeus resumo trader — resumo: saldo, 24h, posições, trades e regras",
    ]
    _linha_missao = ("zeus missao <ordem> — executa uma missão em etapas "
                     "(só aplica com CONFIRMAR no Telegram)")
    _linhas_pendencias = [
        "o que ficou pendente? — o que está aguardando você (aprendizados, propostas e perguntas)",
    ]
    if "zeus missao <ordem>" not in _ajuda:
        _ajuda = _ajuda.replace(
            "zeus ajuda — mostra esta lista de comandos",
            _linha_missao + "\nzeus ajuda — mostra esta lista de comandos",
        ) if "zeus ajuda — mostra esta lista de comandos" in _ajuda \
            else _ajuda + "\n" + _linha_missao
    if "zeus ajuda — mostra esta lista de comandos" in _ajuda:
        return _ajuda.replace(
            "zeus ajuda — mostra esta lista de comandos",
            "\n".join(_linhas_dw + _linhas_spotify + _linhas_trader + _linhas_pendencias) + "\nzeus ajuda — mostra esta lista de comandos",
        )
    return _ajuda + "\n" + "\n".join(_linhas_dw + _linhas_spotify + _linhas_trader + _linhas_pendencias)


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
# Modo missao (agentes/mission_orchestrator.py) + navegador autonomo
# (agentes/autonomous_browser.py). Blocos separados do ZEUS_AGENTES_OK:
# uma falha aqui nao pode derrubar o orquestrador de evolucao.
# Cada bloco insere agentes/ no sys.path por conta propria, no mesmo
# padrao dos blocos de licoes/dark web/local (PR #13): antes eles
# dependiam do efeito colateral do bloco de agentes acima, e sem ele
# o import falhava com ModuleNotFoundError em qualquer CWD -- no
# Streamlit Cloud a pasta do app.py nao e o diretorio de trabalho.
try:
    import sys as _sys_missao
    _MISSAO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _MISSAO_DIR not in _sys_missao.path:
        _sys_missao.path.insert(0, _MISSAO_DIR)
    from mission_orchestrator import executar_missao as _executar_missao
    from mission_orchestrator import sanitizar_texto_externo as _sanitizar_texto_externo
    _MISSAO_OK = True
except Exception:
    _executar_missao = None
    _sanitizar_texto_externo = None
    _MISSAO_OK = False
try:
    import sys as _sys_navegador
    _NAVEGADOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _NAVEGADOR_DIR not in _sys_navegador.path:
        _sys_navegador.path.insert(0, _NAVEGADOR_DIR)
    from autonomous_browser import buscar_multi_motor as _buscar_multi_motor
    from autonomous_browser import abrir_pagina_segura as _abrir_pagina_segura
    _NAVEGADOR_OK = True
except Exception:
    _buscar_multi_motor = None
    _abrir_pagina_segura = None
    _NAVEGADOR_OK = False
# Relatorio de teste de site: implementacao unica em zeus_ferramentas
# (mesmo navegador autonomo de _zf_navegador_abrir); o app so formata.
try:
    import sys as _sys_ferramentas_teste
    _FERRAMENTAS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _FERRAMENTAS_DIR not in _sys_ferramentas_teste.path:
        _sys_ferramentas_teste.path.insert(0, _FERRAMENTAS_DIR)
    from zeus_ferramentas import testar_pagina as _testar_pagina
    _TESTAR_PAGINA_OK = True
except Exception:
    _testar_pagina = None
    _TESTAR_PAGINA_OK = False


def _zf_agentes_segredo(nome: str) -> str:
    """Lê um segredo de st.secrets (Streamlit Cloud) ou do ambiente. Nunca loga."""
    try:
        _v = st.secrets.get(nome)
        if _v:
            return str(_v).strip()
        # Seções [telegram] etc.: o ID pode estar como "chat_id" e o
        # token como "token" dentro de [telegram], que é como o resto
        # do app (_obter_credenciais_telegram) os lê.
        for _, _bloco in st.secrets.items():
            if hasattr(_bloco, "get"):
                _v = _bloco.get(nome)
                if _v:
                    return str(_v).strip()
        if nome == "TELEGRAM_CHAT_ID":
            _v = st.secrets.get("telegram", {}).get("chat_id")
            if _v:
                return str(_v).strip()
        if nome == "TELEGRAM_BOT_TOKEN":
            _v = st.secrets.get("telegram", {}).get("token")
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
    global _OrquestradorEvolucao, _GitHubClient, ZEUS_AGENTES_OK
    if not ZEUS_AGENTES_OK:
        # Segunda chance: o bloco de import do topo pode ter falhado
        # (ou rodado sem inserir agentes/ no sys.path). Reinsere a
        # pasta do app.py e tenta importar de novo, no mesmo padrao
        # tolerante dos outros blocos -- sem isso, uma falha no boot
        # deixava ZEUS_AGENTES_OK=False para sempre e toda missao (e
        # todo "evoluir") caia no "Agentes autônomos indisponíveis".
        try:
            _dir_retry = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
            if _dir_retry not in sys.path:
                sys.path.insert(0, _dir_retry)
            from orquestrador_evolucao import OrquestradorEvolucao as _OrcRetry
            from agente_github import GitHubClient as _GhRetry
            _OrquestradorEvolucao = _OrcRetry
            _GitHubClient = _GhRetry
            ZEUS_AGENTES_OK = True
        except Exception:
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
            b2_get=zf_b2_get_v2,
            b2_put=zf_b2_put_v2,
        )
    except Exception:
        return None
    st.session_state["_zf_orquestrador_evolucao"] = _orc
    return _orc


def _zf_mensagem_envio_falhou(prefixo: str, _orc, _motivo_excecao: str = "") -> str:
    """Mensagem ⚠️ de envio não confirmado, com o motivo (sem segredos).

    O motivo vem do orquestrador (``_ultimo_erro_envio``) ou da exceção
    do envio; sem motivo, cai na mensagem genérica anterior. O motivo
    também vai para o log (``zeus.agentes``) para diagnóstico.
    """
    _motivo = (_motivo_excecao
               or getattr(_orc, "_ultimo_erro_envio", "") or "").strip()
    if _motivo:
        logging.getLogger("zeus.agentes").warning(
            "Telegram não confirmou o envio: %s", _motivo)
        return "%s Motivo: %s" % (prefixo, _motivo)
    return prefixo


def _zf_status_missao(resposta: str) -> str:
    """Status da sidebar para a resposta de `zeus missao`.

    "🤖 ..." = executada; "⚠️ ... pronta e registrada" = registrada mas
    sem confirmação do Telegram (sucesso parcial); resto = falhou.
    O "pronta e registrada" é exigido para não mascarar falhas reais.
    """
    _resp = resposta or ""
    if _resp.startswith("🤖"):
        return "🤖 Missão executada"
    if _resp.startswith("⚠️") and "pronta e registrada" in _resp:
        return "⚠️ Missão registrada — Telegram não confirmou"
    return "❌ Missão falhou"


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
    _motivo_envio = ""
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_prop))
    except Exception as _e:
        _enviou = False
        _motivo_envio = "erro ao enviar: %s" % _e
    if not _enviou:
        return _zf_mensagem_envio_falhou(
            "⚠️ Proposta %s preparada, mas o Telegram não confirmou o envio. "
            "Confira o token/chat e tente de novo." % _prop.get("id"),
            _orc, _motivo_envio)
    return ("🤖 Proposta de evolução %s pronta e enviada ao seu Telegram.\n"
            "Título: %s\nArquivos: %s\n"
            "No Telegram, toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda CONFIRMAR %s / CANCELAR %s."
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


# ---------------------------------------------------------------------------
# Pendencias ("Zeus, o que ficou pendente?") — espelho de _tg_pendencias
# do bot: agregacao em tempo de consulta, sem registro novo e sem
# escrita. Fontes de verdade (so leitura):
#   1) candidatos de aprendizado em memoria/pendentes.json (B2) — o app
#      nao importa zeus_curiosidade, entao le a chave direto com
#      zf_b2_get_v2 (mesma tolerancia de _ler_json_b2: ausente -> [];
#      erro real -> None, "nao consegui ler"). NUNCA expiram, so saem
#      com SALVAR/DESCARTAR no Telegram;
#   2) propostas em status pendente, via orquestrador (mesma fonte de
#      _zf_agentes_propostas) — so saem com CONFIRMAR/CANCELAR;
#   3) a pergunta de faixa "Voce quis dizer: 1) 2) 3)" (PR #69), que
#      vive so em st.session_state e expira com o TTL de 10 min.
# As perguntas vagas ("Qual musica voce quer ouvir?") NAO sao
# pendencia: sao respondidas na hora, sem estado. Nunca inventa
# pendencia: sem item, responde "Nada pendente."
# ---------------------------------------------------------------------------

def _zf_pendencias_candidatos():
    """Candidatos de aprendizado pendentes: lista ou None (None = nao
    consegui ler o B2). So leitura; nunca levanta."""
    try:
        _raw = zf_b2_get_v2("memoria/pendentes.json")
    except FileNotFoundError:
        return []
    except Exception:
        return None
    try:
        _dados = json.loads(_raw.decode("utf-8") if isinstance(_raw, (bytes, bytearray)) else _raw)
    except Exception:
        return None
    if isinstance(_dados, dict):
        _dados = _dados.get("pendentes") or []
    if not isinstance(_dados, list):
        return None
    return [d for d in _dados if isinstance(d, dict)]


def _zf_pendencias_propostas():
    """Propostas pendentes: lista ou None (None = orquestrador
    indisponivel ou falha ao listar). So leitura; nunca levanta."""
    try:
        _orc = _zf_agentes_orquestrador()
    except Exception:
        return None
    if _orc is None:
        return None
    try:
        return list(_orc.listar_propostas(status="pendente") or [])
    except Exception:
        return None


def _zf_spotify_pendente_viva():
    """Pergunta de faixa ainda aberta: {"termo", "candidatos"} ou None.

    None sem pergunta ou com o TTL de 10 min estourado (a expirada e
    limpa aqui, com a mesma semantica preguicosa de
    _zf_spotify_pendente_responder). Nunca levanta."""
    try:
        _pendente = st.session_state.get(_ZF_SPOTIFY_PENDENTE_CHAVE) or {}
        _cands = _pendente.get("candidatos") or []
        if not _cands:
            return None
        if time.time() - float(_pendente.get("ts") or 0) > _ZF_SPOTIFY_PENDENTE_TTL_SEG:
            _zf_spotify_pendente_limpar()
            return None
        return {"termo": str(_pendente.get("termo") or ""),
                "candidatos": list(_cands)}
    except Exception:
        return None


def _zf_pendencias_formatar(candidatos, propostas, pergunta):
    """Texto curto das pendencias, agrupado por tipo. Espelho exato de
    _tg_pendencias_formatar do bot (mesmas strings): ``candidatos`` /
    ``propostas`` sao lista ou None (None = nao consegui ler);
    ``pergunta`` e dict de _zf_spotify_pendente_viva ou None. Pura."""
    linhas = ["📋 Pendências:"]
    tem_alguma = False
    if candidatos is None:
        linhas.append("⚠️ Não consegui ler os aprendizados pendentes agora.")
    elif candidatos:
        tem_alguma = True
        itens = []
        for p in list(candidatos)[:3]:
            if not isinstance(p, dict):
                continue
            itens.append("%s — SALVAR %s" % (
                (str(p.get("tema") or "").strip() or "(sem tema)")[:80],
                str(p.get("id") or "?")))
        linhas.append("🧠 Aprendizado aguardando você (%d): %s%s"
                     % (len(candidatos), "; ".join(itens),
                        ("; e mais %d" % (len(candidatos) - 3))
                        if len(candidatos) > 3 else ""))
    if propostas is None:
        linhas.append("⚠️ Não consegui ler as propostas pendentes agora.")
    elif propostas:
        tem_alguma = True
        itens = []
        for p in list(propostas)[:3]:
            if not isinstance(p, dict):
                continue
            itens.append("%s — %s" % (str(p.get("id") or "?"),
                                      (str(p.get("titulo") or "").strip()
                                       or "(sem título)")[:80]))
        linhas.append("📬 Propostas aguardando confirmação (%d): %s%s"
                     % (len(propostas), "; ".join(itens),
                        ("; e mais %d" % (len(propostas) - 3))
                        if len(propostas) > 3 else ""))
    if pergunta:
        tem_alguma = True
        cands = list((pergunta or {}).get("candidatos") or [])[:3]
        itens = []
        for i, it in enumerate(cands, 1):
            nome = (it or {}).get("name") or "?"
            arts = ", ".join(a.get("name", "") for a in ((it or {}).get("artists") or []))
            itens.append("%d) %s — %s" % (i, str(nome)[:60], (arts or "?")[:60]))
        termo = str((pergunta or {}).get("termo") or "").strip()
        linhas.append("🎵 Pergunta sem resposta: “Você quis dizer”%s %s — responda 1, 2 ou 3."
                     % (" para “%s”" % termo[:80] if termo else "",
                        "; ".join(itens)))
    if not tem_alguma and candidatos is not None and propostas is not None:
        return "Nada pendente."
    return "\n".join(linhas)


def _zf_pendencias() -> str:
    """Agrega as pendencias das 3 fontes e formata. So leitura; nunca
    levanta e nunca escreve no B2 (a baixa acontece nos fluxos que ja
    existem — SALVAR/DESCARTAR, CONFIRMAR/CANCELAR, responder 1/2/3
    ou o TTL)."""
    try:
        _candidatos = _zf_pendencias_candidatos()
    except Exception:
        _candidatos = None
    try:
        _propostas = _zf_pendencias_propostas()
    except Exception:
        _propostas = None
    try:
        _pergunta = _zf_spotify_pendente_viva()
    except Exception:
        _pergunta = None
    try:
        return _zf_pendencias_formatar(_candidatos, _propostas, _pergunta)
    except Exception:
        return "Não consegui listar as pendências agora. Tenta de novo em instantes."


def _zf_missao_executor(subtarefa, contexto):
    """Adaptador executor da missão (contrato de mission_orchestrator).

    - Subtarefa de pesquisa: usa autonomous_browser.buscar_multi_motor
      (só leitura) e devolve o resultado sanitizado como
      "pesquisa/<slug>.md". Nenhum texto da web vai para o pacote sem
      passar por sanitizar_texto_externo.
    - Demais subtarefas: usa o orquestrador (especialista+revisor) para
      gerar os arquivos; valida a sintaxe de cada .py com
      sandbox_executor.validar_sintaxe e RODA só os arquivos de teste
      com sandbox_executor.executar_codigo (nunca executa .py gerado
      que não seja teste). Sem sandbox_executor, a validação é pulada
      (o passo de teste do orquestrador valida o rascunho depois).
    Devolve {"ok", "arquivos", "diff_resumo", "erro"}.
    """
    _desc = str((subtarefa or {}).get("descricao") or "")
    _tipo = str((subtarefa or {}).get("tipo") or "geral")
    _erro_ant = str((contexto or {}).get("erro_anterior") or "")
    if _tipo == "pesquisa":
        if not _NAVEGADOR_OK or _buscar_multi_motor is None:
            return {"ok": False, "arquivos": {}, "diff_resumo": "",
                    "erro": "navegador autônomo indisponível"}
        try:
            _busca = _buscar_multi_motor(_desc, limite=5, timeout_por_fonte=20)
        except Exception as _e:
            return {"ok": False, "arquivos": {}, "diff_resumo": "",
                    "erro": "falha na pesquisa: %s" % _e}
        _linhas = ["# Pesquisa: %s" % _desc, ""]
        for _r in (_busca or {}).get("resultados") or []:
            _linhas.append("- [%s](%s) — %s"
                           % (_r.get("titulo") or _r.get("url"),
                              _r.get("url"), _r.get("descricao") or ""))
        if not (_busca or {}).get("resultados"):
            _linhas.append("(nenhum resultado: %s)"
                           % "; ".join("%s: %s" % kv for kv in
                                      (_busca or {}).get("erros", {}).items()))
        _slug = re.sub(r"[^a-z0-9]+", "_", _desc.lower()).strip("_")[:40] or "pesquisa"
        _texto = _sanitizar_texto_externo("\n".join(_linhas)) \
            if _sanitizar_texto_externo is not None else "\n".join(_linhas)
        return {"ok": True,
                "arquivos": {"pesquisa/%s.md" % _slug: _texto},
                "diff_resumo": "pesquisa sobre '%s' (%d resultado(s))"
                               % (_desc, len((_busca or {}).get("resultados") or [])),
                "erro": None}
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return {"ok": False, "arquivos": {}, "diff_resumo": "",
                "erro": "orquestrador indisponível"}
    _tema = ("%s (etapa %s da missão; ordem: %s)"
             % (_desc, (subtarefa or {}).get("id"),
                (contexto or {}).get("ordem") or ""))
    if _erro_ant:
        _tema += "\nCorreção exigida (tentativa %s): %s" % (
            (contexto or {}).get("tentativa"), _erro_ant)
    try:
        _res = _orc.propor_melhoria(_tema, "")
    except Exception as _e:
        return {"ok": False, "arquivos": {}, "diff_resumo": "",
                "erro": "falha ao propor: %s" % _e}
    if not isinstance(_res, dict) or not _res.get("ok"):
        return {"ok": False, "arquivos": {}, "diff_resumo": "",
                "erro": str((_res or {}).get("erro") or "proposta rejeitada")}
    _arquivos = {a.get("path"): a.get("conteudo")
                 for a in (_res.get("arquivos") or []) if a.get("path")}
    try:
        from sandbox_executor import validar_sintaxe as _sb_sintaxe
        from sandbox_executor import executar_codigo as _sb_exec
        for _p, _c in _arquivos.items():
            if not _p.endswith(".py"):
                continue
            _ok_s, _err_s = _sb_sintaxe(_c, "python")
            if not _ok_s:
                return {"ok": False, "arquivos": {}, "diff_resumo": "",
                        "erro": "sintaxe inválida em %s: %s" % (_p, _err_s)}
            if "test" in _p.lower():
                _v = _sb_exec(_c, linguagem="python", timeout=30, usar_docker=False)
                if not _v.get("ok"):
                    return {"ok": False, "arquivos": {}, "diff_resumo": "",
                            "erro": "teste gerado falhou na sandbox (%s): %s"
                                    % (_p, _v.get("stderr") or "")}
    except Exception:
        pass  # sem sandbox_executor: o passo de teste do orquestrador valida
    return {"ok": True, "arquivos": _arquivos,
            "diff_resumo": str(_res.get("motivo") or _res.get("titulo") or ""),
            "erro": None}


def _zf_missao(ordem: str) -> str:
    """Comando 'zeus missao <ordem>': executa a missão em etapas e registra
    o pacote como proposta. NÃO aplica nada: a aplicação só acontece com
    CONFIRMAR <id da missão> no Telegram, pelo portão existente."""
    if not _MISSAO_OK:
        return "❌ Modo missão indisponível: pasta agentes/ não encontrada ou import falhou."
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis: pasta agentes/ não encontrada ou import falhou."
    try:
        _id_operador = _zf_agentes_segredo("TELEGRAM_CHAT_ID") or None
        if _id_operador is None:
            # Sem segredo configurado não dá para distinguir "não
            # autorizado" de "não configurado": avisar explicitamente.
            return "❌ Missão indisponível: TELEGRAM_CHAT_ID não configurado nos Secrets."
        _res = _executar_missao(
            ordem,
            _id_operador,
            chamar_llm=_zf_agentes_llm,
            executor=_zf_missao_executor,
            chat_id_autorizado=_id_operador,
        )
    except Exception as _e:
        return "❌ Falha ao executar a missão: %s" % _e
    if _res is None:
        return "❌ Missão recusada: este chat não é o operador autorizado."
    if _res.get("status") != "pronta_para_confirmar":
        return _res.get("mensagem_telegram") or "❌ A missão falhou."
    try:
        _reg = _orc.registrar_proposta_externa(
            _res["missao_id"],
            "Missão: %s" % (ordem or "")[:120],
            _res["pacote"].get("diff_resumo") or "",
            _res["pacote"].get("arquivos") or {},
            evidencias={"origem": "missao", "etapas": _res.get("etapas") or []},
        )
    except Exception as _e:
        return ("⚠️ Missão %s pronta, mas não consegui registrar a proposta "
                "para confirmação: %s" % (_res["missao_id"], _e))
    if not isinstance(_reg, dict) or not _reg.get("ok"):
        return ("⚠️ Missão %s pronta, mas não consegui registrar a proposta: %s"
                % (_res["missao_id"], (_reg or {}).get("erro") or ""))
    _enviou = False
    _motivo_envio = ""
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_reg["proposta"]))
    except Exception as _e:
        _enviou = False
        _motivo_envio = "erro ao enviar: %s" % _e
    if not _enviou:
        return _zf_mensagem_envio_falhou(
            "⚠️ Missão %s pronta e registrada, mas o Telegram não "
            "confirmou o envio. Veja em `zeus propostas`." % _res["missao_id"],
            _orc, _motivo_envio)
    return _res.get("mensagem_telegram") or "🤖 Missão pronta para confirmar."


# ============================================================
# Lições de evolução + Blueprint Factory (agentes/zeus_licoes.py e
# agentes/zeus_blueprint.py): import tolerante, igual aos outros
# blocos. Sem eles, "zeus licoes" avisa e a rota de blueprint cai
# no "evoluir". Fica ANTES da chamada do chat (ver aviso no wrapper).
# ============================================================
try:
    import sys as _sys_licoes
    _LICOES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _LICOES_DIR not in _sys_licoes.path:
        _sys_licoes.path.insert(0, _LICOES_DIR)
    from zeus_licoes import (
        listar_licoes as _licoes_listar,
        formatar_licao as _licoes_formatar,
    )
    from zeus_blueprint import (
        gerar_blueprint as _bp_gerar,
        validar_blueprint as _bp_validar,
    )
    ZEUS_LICOES_OK = True
except Exception:
    _licoes_listar = None
    _licoes_formatar = None
    _bp_gerar = None
    _bp_validar = None
    ZEUS_LICOES_OK = False


def _zf_licoes_listar(n: int = 10) -> str:
    """Comando 'zeus licoes': lista as lições recentes de evolução."""
    if not ZEUS_LICOES_OK or _licoes_listar is None:
        return "❌ Lições indisponíveis: pasta agentes/ não encontrada ou import falhou."
    try:
        _lista = _licoes_listar(b2_get=zf_b2_get_v2, n=n) or []
    except Exception as _e:
        return "❌ Falha ao listar lições: %s" % _e
    if not _lista:
        return "📋 Nenhuma lição de evolução registrada ainda."
    _linhas = ["📋 Lições aprendidas (mais recentes primeiro):"]
    for _l in _lista:
        try:
            _linhas.append("• %s" % _licoes_formatar(_l))
        except Exception:
            _linhas.append("• %s" % (_l.get("problema", "?"),))
    return "\n".join(_linhas)


def _zf_bp_sanitizar(nome: str) -> str:
    """Nome de agente seguro para pasta: minúsculas, sem acento, [a-z0-9_]."""
    try:
        import unicodedata as _ud
        _t = _ud.normalize("NFKD", str(nome or "").lower())
        _t = "".join(c for c in _t if not _ud.combining(c))
        _t = re.sub(r"[^a-z0-9]+", "_", _t).strip("_")
        return _t
    except Exception:
        return ""


def _zf_bp_nome_dominio(prompt: str, argumento):
    """Extrai (nome, dominio) de 'cria um agente...'.

    Nome vem de "chamado X"; sem ele, o nome é o domínio sanitizado.
    """
    _nome = ""
    try:
        _m = re.search(r"(?i)\bchamado\s+([A-Za-zÀ-ÿ0-9_ ]+?)(?:\s+para\b|\s+pra\b|\s*$)", prompt or "")
        if _m:
            _nome = _m.group(1).strip()
    except Exception:
        _nome = ""
    _dominio = (argumento or "").strip()
    if not _nome:
        _nome = _dominio
    return _zf_bp_sanitizar(_nome), _dominio


def _zf_agentes_blueprint(nome: str, dominio: str) -> str:
    """Rota 'cria um agente...': gera o blueprint e propõe via evolução.

    O scaffold é determinístico (gerado por zeus_blueprint, sem LLM);
    a proposta só aplica após CONFIRMAR <id> no Telegram, como
    qualquer evolução. Nada é criado no repo antes da confirmação.
    """
    if not ZEUS_LICOES_OK or _bp_gerar is None:
        return "❌ Blueprint indisponível: pasta agentes/ não encontrada ou import falhou."
    if not nome or not dominio:
        return ("Para criar um novo agente, me diz para quê — por exemplo: "
                "“cria um agente para finanças” ou “replica o Zeus para vendas”.")
    try:
        _arquivos = _bp_gerar(
            nome, dominio,
            "Agente especializado em %s" % dominio,
            "Atender pedidos sobre %s com as mesmas capacidades do Zeus (memória, ferramentas, evolução)" % dominio,
        )
    except ValueError as _e:
        return "❌ Não consegui gerar o blueprint: %s" % _e
    except Exception as _e:
        return "❌ Falha ao gerar o blueprint: %s" % _e
    try:
        _valid = _bp_validar(_arquivos)
    except Exception as _e:
        return "❌ Falha ao validar o blueprint: %s" % _e
    if not isinstance(_valid, dict) or not _valid.get("ok"):
        return "❌ Blueprint gerado com problemas: %s" % "; ".join((_valid or {}).get("erros") or ["validação falhou"])
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis."
    try:
        _lista_arq = [
            {"path": "blueprints/%s/%s" % (nome, _rel), "conteudo": _cont, "acao": "criar"}
            for _rel, _cont in sorted(_arquivos.items())
        ]
        _prop = _orc.preparar_proposta_blueprint(nome, dominio, _lista_arq)
    except Exception as _e:
        return "❌ Falha ao preparar a proposta do blueprint: %s" % _e
    if not isinstance(_prop, dict) or not _prop.get("id"):
        return "❌ O orquestrador não devolveu uma proposta válida."
    if _prop.get("status") == "falhou":
        return ("❌ Proposta %s nasceu com falha e NÃO foi enviada ao Telegram.\nMotivo: %s"
                % (_prop.get("id"), _prop.get("motivo", "")))
    _enviou = False
    _motivo_envio = ""
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_prop))
    except Exception as _e:
        _enviou = False
        _motivo_envio = "erro ao enviar: %s" % _e
    if not _enviou:
        return _zf_mensagem_envio_falhou(
            "⚠️ Proposta %s preparada, mas o Telegram não confirmou o envio. "
            "Confira o token/chat e tente de novo." % _prop.get("id"),
            _orc, _motivo_envio)
    return ("🤖 Blueprint do agente %s pronto e enviado ao seu Telegram.\n"
            "Arquivos: %d em blueprints/%s/\n"
            "No Telegram, toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda CONFIRMAR %s / CANCELAR %s."
            % (nome, len(_lista_arq), nome, _prop.get("id"), _prop.get("id")))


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


# --- GitHub como o Muse + navegador (leitura, sem escrita) ---------------
# O assistente LE o repositorio Danilo0071/zeus_pwa quando o Danilo pede
# ("le o arquivo X", "busca Y no codigo", "lista os arquivos") e ABRE
# paginas da web ("abre <URL>") trazendo o texto. Nenhuma funcao aqui
# edita, commita ou abre PR: mudanca de codigo so existe como proposta
# do orquestrador, aplicada so depois do CONFIRMAR no Telegram.
# Sem o modulo de agentes, devolve aviso. Nunca levanta erro.
_ZF_GITHUB_REPO = "Danilo0071/zeus_pwa"


def _zf_github_repo_arg(arg):
    """Divide "dono/repo|resto" (formato de zeus_intencoes) em
    (owner, repo, resto). Sem "|" assume o repo do Zeus e o arg
    inteiro como resto."""
    _texto = (arg or "").strip()
    if "|" in _texto:
        _repo, _resto = _texto.split("|", 1)
        _partes = _repo.split("/", 1)
        if len(_partes) == 2 and _partes[0] and _partes[1]:
            return _partes[0], _partes[1], _resto.strip()
    return "Danilo0071", "zeus_pwa", _texto


def _zf_github_cliente():
    """GitHubClient pronto para LEITURA do repo do Zeus. None se indisponível."""
    global _GitHubClient, ZEUS_AGENTES_OK
    if not ZEUS_AGENTES_OK or _GitHubClient is None:
        try:
            _dir_retry = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
            if _dir_retry not in sys.path:
                sys.path.insert(0, _dir_retry)
            from agente_github import GitHubClient as _GhRetry
            _GitHubClient = _GhRetry
            ZEUS_AGENTES_OK = True
        except Exception:
            return None
    try:
        _token = _zf_agentes_segredo("GITHUB_API_KEY") or _zf_agentes_segredo("GITHUB_TOKEN")
        return _GitHubClient(repo=_ZF_GITHUB_REPO, token=_token or None)
    except Exception:
        return None


def _zf_github_ler(arg) -> str:
    """Le um arquivo do repositorio e devolve o conteudo formatado."""
    _owner, _repo, _caminho = _zf_github_repo_arg(arg)
    if not _caminho:
        return "Qual arquivo você quer ler no GitHub? Me diz o caminho — por exemplo: “lê o arquivo app.py”."
    _cliente = _zf_github_cliente()
    if _cliente is None:
        return "❌ Leitura do GitHub indisponível: módulo de agentes não encontrado."
    _tentativas = [_caminho]
    # O texto normalizado chega minusculo: "readme.md" e "README.md" no repo.
    if _caminho.rsplit("/", 1)[-1].lower() == "readme.md" and _caminho != "README.md":
        _tentativas.append("README.md")
    for _tent in _tentativas:
        try:
            _r = _cliente.ler_arquivo(_tent, ref="main")
        except Exception:
            return "❌ Não consegui ler do GitHub agora. Tente de novo mais tarde."
        if isinstance(_r, dict) and _r.get("ok"):
            _conteudo = str(_r.get("conteudo") or "")
            _corte = ""
            if len(_conteudo) > 6000:
                _conteudo = _conteudo[:6000]
                _corte = "\n\n… (arquivo maior; mostrei o começo.)"
            return ("📂 GitHub — %s/%s — %s\n\n%s%s\n\n— lido do repositório; nada foi alterado."
                    % (_owner, _repo, _tent, _conteudo, _corte))
        # So tenta o proximo nome quando o erro e "nao encontrado";
        # outro erro (rede, limite) volta como erro, nao como 404.
        _erro = str((_r or {}).get("erro") or "")
        if "Not Found" not in _erro and "404" not in _erro:
            return "❌ Não consegui ler do GitHub agora. Tente de novo mais tarde."
    return ("❌ Arquivo não encontrado no GitHub: %s/%s:%s (branch main). "
            "Confira o caminho com “lista os arquivos do repositório”."
            % (_owner, _repo, _caminho))


def _zf_github_buscar(arg) -> str:
    """Busca um termo no codigo do repositorio e devolve os trechos."""
    _owner, _repo, _termo = _zf_github_repo_arg(arg)
    if not _termo:
        return "O que você quer buscar no código? Me diz o termo."
    _cliente = _zf_github_cliente()
    if _cliente is None:
        return "❌ Busca no GitHub indisponível: módulo de agentes não encontrado."
    try:
        _trechos = _cliente.buscar_no_codigo(_termo, ref="main")
    except Exception:
        return "❌ Não consegui buscar no GitHub agora. Tente de novo mais tarde."
    if not _trechos:
        return ("Não encontrei “%s” no código de %s/%s (branch main)."
                % (_termo, _owner, _repo))
    _linhas = ["🔍 GitHub — “%s” em %s/%s:" % (_termo, _owner, _repo)]
    for _t in _trechos[:15]:
        _linhas.append("• %s:%s — %s" % (_t.get("path", "?"), _t.get("linha", "?"),
                                         str(_t.get("trecho") or "")[:200]))
    if len(_trechos) > 15:
        _linhas.append("… e mais %d trecho(s)." % (len(_trechos) - 15))
    return "\n".join(_linhas)


def _zf_github_listar(arg) -> str:
    """Lista arquivos do repositorio (estrutura, so leitura)."""
    _owner, _repo, _prefixo = _zf_github_repo_arg(arg)
    _cliente = _zf_github_cliente()
    if _cliente is None:
        return "❌ Listagem do GitHub indisponível: módulo de agentes não encontrado."
    try:
        _itens = _cliente.listar_arvore(ref="main", caminho=_prefixo)
    except Exception:
        return "❌ Não consegui listar o GitHub agora. Tente de novo mais tarde."
    if not _itens:
        return ("❌ Não consegui listar %s/%s (branch main): o repositório "
                "pode estar vazio ou sem acesso." % (_owner, _repo))
    _arquivos = [i.get("path", "") for i in _itens if i.get("tipo") == "arquivo"]
    _dirs = sorted(set(i.get("path", "") for i in _itens if i.get("tipo") == "diretorio"))
    _titulo = "📂 GitHub — %s/%s" % (_owner, _repo)
    if _prefixo:
        _titulo += " — %s" % _prefixo
    _linhas = ["%s (%d arquivo(s)):" % (_titulo, len(_arquivos))]
    for _d in _dirs[:20]:
        _linhas.append("  %s/" % _d)
    for _a in _arquivos[:60]:
        _linhas.append("• %s" % _a)
    if len(_arquivos) > 60:
        _linhas.append("… e mais %d arquivo(s)." % (len(_arquivos) - 60))
    return "\n".join(_linhas)


def _zf_navegador_abrir(url) -> str:
    """Abre uma pagina (web ou .onion) e traz titulo + texto.

    Sem Playwright neste servidor, paginas que precisam de JavaScript
    nao renderizam: o modulo avisa isso em vez de falhar em silencio.
    Nunca compra, nunca faz login, nunca transaciona."""
    _url = (url or "").strip()
    if not _url:
        return "Qual página devo abrir? Me manda o endereço — por exemplo: “abre https://exemplo.com”."
    if not _url.startswith("http"):
        _url = "https://" + _url
    if re.search(r"://[^/]*\.onion(?=/|$)", _url.lower()):
        return _zf_darkweb_abrir(_url)
    if not _NAVEGADOR_OK or _abrir_pagina_segura is None:
        return "❌ Navegador indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        _resp = _abrir_pagina_segura(_url)
    except Exception:
        return "❌ Não consegui abrir essa página agora. Tente de novo mais tarde."
    if not isinstance(_resp, dict) or not _resp.get("ok"):
        return "❌ %s" % ((_resp or {}).get("erro") or "Não consegui abrir a página.")
    _texto = str(_resp.get("texto") or "")
    _corte = ""
    if len(_texto) > 3500:
        _texto = _texto[:3500]
        _corte = "\n\n… (página maior; mostrei o começo.)"
    _fonte = _resp.get("fonte") or ""
    _nota_fonte = ""
    if _fonte == "requests":
        _nota_fonte = "\n— lido via HTML, sem JavaScript (Playwright não instalado neste servidor)."
    elif _fonte == "tor":
        _nota_fonte = "\n— aberto via Tor."
    elif _fonte == "playwright":
        _nota_fonte = "\n— aberto no navegador (com JavaScript)."
    return ("🌐 %s\n%s\n\n%s%s%s"
            % (_resp.get("titulo") or _url, _url, _texto, _corte, _nota_fonte))


def _zf_navegador_testar(url) -> str:
    """Testa se um site carrega e devolve o relatorio de teste.

    So leitura, sem gate (como abrir/ler): usa a ferramenta
    ``testar_pagina`` (mesmo navegador autonomo de
    ``_zf_navegador_abrir``). Nunca inventa resultado: se nao
    carregou, o relatorio diz que nao carregou e o motivo.
    """
    _url = (url or "").strip()
    if not _url:
        return "Qual site devo testar? Me manda o endereço — por exemplo: “testa https://exemplo.com”."
    if not _TESTAR_PAGINA_OK or _testar_pagina is None:
        return "❌ Teste indisponível: módulo de ferramentas não encontrado."
    try:
        _r = _testar_pagina(_url)
    except Exception:
        return "❌ Não consegui testar esse site agora. Tente de novo mais tarde."
    if not isinstance(_r, dict):
        return "❌ Não consegui testar esse site agora. Tente de novo mais tarde."
    _titulo = str(_r.get("titulo") or "🧪 Teste")
    if _r.get("ok"):
        _texto = str(_r.get("texto") or "")
        return ("%s\n\n%s" % (_titulo, _texto)).strip() if _texto else _titulo
    return "%s\n\n❌ %s" % (_titulo, str(_r.get("erro") or "Não consegui testar esse site."))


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

# Estado do trader (so leitura do B2): import tolerante, igual ao de
# intencoes. O modulo zeus_trader_estado.py so le o B2 e formata
# respostas; ele nao executa nada. Se o import falhar, a flag fica
# False e o chat segue exatamente como antes.
try:
    import zeus_trader_estado as _zf_trader_estado_mod
    ZEUS_TRADER_ESTADO_OK = True
except Exception:
    _zf_trader_estado_mod = None
    ZEUS_TRADER_ESTADO_OK = False

# Painel do trader (chat certo): import tolerante, igual ao de
# zeus_trader_estado. Sem o modulo, o chat segue exatamente como antes.
try:
    import zeus_painel_trader as _zf_painel_mod
    ZEUS_PAINEL_TRADER_OK = True
except Exception:
    _zf_painel_mod = None
    ZEUS_PAINEL_TRADER_OK = False

# Caminhos aprendidos (fontes diretas): import tolerante, igual aos
# outros blocos. O modulo zeus_fontes.py so guarda o CAMINHO (URL +
# extrator) em memoria/fontes.json; sem ele, o chat segue exatamente
# como antes (busca + LLM, sem fonte direta).
try:
    import zeus_fontes as _fontes_mod
    _FONTES_OK = True
except Exception:
    _fontes_mod = None
    _FONTES_OK = False


def _zf_nl_ultima_resposta():
    """Ultima resposta do assistente no historico (ou "" se nao houver)."""
    try:
        for _m in reversed(st.session_state.messages or []):
            if _m.get("role") == "assistant" and (_m.get("content") or "").strip():
                return _m["content"]
    except Exception:
        pass
    return ""


# Numero de passos (1-10) numa frase de volume, para a safety net:
# "mais N" primeiro, depois numero solto por extenso/digito (antes ou
# depois de volume/som). Espelho em bot_telegram_loop.py
# (_assistente_spotify_volume_passos).
_ZF_SPOTIFY_PALAVRAS_VOLUME = {"um": 1, "dois": 2, "tres": 3, "quatro": 4,
                               "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                               "nove": 9, "dez": 10}


def _zf_spotify_volume_passos(n):
    m = re.search(r"\bmais\s+(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\b", n)
    if m:
        _g = m.group(1)
        return max(1, min(10, int(_g) if _g.isdigit()
                          else _ZF_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
    m = re.search(r"\b(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\b", n)
    if m:
        _g = m.group(1)
        return max(1, min(10, int(_g) if _g.isdigit()
                          else _ZF_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
    return 1


def _zf_spotify_volume_nl(prompt):
    """Fallback de volume em linguagem natural: ("acao", argumento) ou
    None. So dispara quando a frase fala de volume/som COM verbo de
    subir/descer ou numero -- "o volume esta alto" (pergunta) nao
    casa. A magnitude vem do numero solto ("aumenta tres o volume"
    = +3, nao +1) e "por cento" vira pontos, nao niveis. Guardas:
    volume de outro aparelho ("aumenta o volume da tv") e pergunta/
    afirmacao sobre o volume ("o volume aumenta sozinho?") nao sao
    comando de volume do Spotify. Rede de seguranca para formulacoes
    que o detector nao conhece: sem ela, caiam na LLM (tutorial
    generico)."""
    try:
        n = _zf_norm_txt(prompt or "")
    except Exception:
        n = (prompt or "").strip().lower()
    if re.search(r"\b(tv|televisao)\b", n):
        return None
    if re.search(r"^(?:o\s+)?(?:volume|som)\s+(?:aumenta|aumentar|sobe|subir|"
                 r"diminui|diminuir|diminua|abaixa|abaixar|baixa|baixar|"
                 r"reduz|reduzir)\b", n):
        return None
    if not re.search(r"\b(volume|som)\b", n):
        return None
    _m_pc = re.search(r"\b(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\s+por\s+cento\b", n)
    if _m_pc:
        _g = _m_pc.group(1)
        _pts = max(1, min(100, int(_g) if _g.isdigit()
                          else _ZF_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
        if re.search(r"\b(aumenta|aumentar|sobe|subir|mais alto)\b", n):
            return ("volume_mais_pontos", "+%d" % _pts)
        if re.search(r"\b(diminui|diminuir|diminua|abaixa|abaixar|baixa|baixar|reduz|"
                     r"reduzir|mais baixo)\b", n):
            return ("volume_menos_pontos", "-%d" % _pts)
    if re.search(r"\b(aumenta|aumentar|sobe|subir|mais alto)\b", n):
        return ("volume_mais", "+%d" % _zf_spotify_volume_passos(n))
    if re.search(r"\b(diminui|diminuir|diminua|abaixa|abaixar|baixa|baixar|reduz|"
                 r"reduzir|mais baixo)\b", n):
        return ("volume_menos", "-%d" % _zf_spotify_volume_passos(n))
    m = re.search(r"\b(volume|som)\s+no\s+(maximo|minimo)\b", n)
    if m:
        return ("volume", "100" if m.group(2) == "maximo" else "0")
    m = re.search(r"\b(volume|som)\b.{0,12}\b(\d{1,3})\b", n)
    if m:
        return ("volume", m.group(2))
    return None


# -- Pedido duplo de Spotify ("toca X e aumenta o volume") --
_ZF_SPOTIFY_DUPLO_ACOES = {
    "spotify_tocar": "tocar",
    "spotify_playlist": "playlist",
    "spotify_curtidas": "curtidas",
    "spotify_album": "album",
    "spotify_pausar": "pausar",
    "spotify_continuar": "continuar",
    "spotify_proxima": "proxima",
    "spotify_anterior": "anterior",
    "spotify_volume": "volume",
    "spotify_volume_mais": "volume_mais",
    "spotify_volume_menos": "volume_menos",
    "spotify_volume_mais_pontos": "volume_mais_pontos",
    "spotify_volume_menos_pontos": "volume_menos_pontos",
    "spotify_tocando": "tocando",
}


# Rotulos em pt-BR das acoes de Spotify, para o pedido duplo dizer
# QUAL metade falhou (em vez de juntar duas mensagens sem contexto).
_ZF_SPOTIFY_DUPLO_ROTULOS = {
    "tocar": "tocar a música",
    "playlist": "tocar a playlist",
    "curtidas": "tocar as curtidas",
    "album": "tocar o álbum",
    "pausar": "pausar",
    "continuar": "continuar",
    "proxima": "próxima música",
    "anterior": "música anterior",
    "volume": "ajustar o volume",
    "volume_mais": "aumentar o volume",
    "volume_menos": "diminuir o volume",
    "volume_mais_pontos": "aumentar o volume",
    "volume_menos_pontos": "diminuir o volume",
    "tocando": "ver o que está tocando",
}


def _zf_spotify_e_erro(resposta):
    """True se a resposta de um comando de Spotify for um erro (e nao
    sucesso nem resposta honesta de 'nada encontrado'). Usado pelo
    pedido duplo para marcar qual metade falhou, sem inventar sucesso."""
    _r = str(resposta or "")
    return _r.startswith((
        "Erro do Spotify:", "Erro no Spotify:",
        "O Spotify está instável",
        "O controle da reprodução precisa",
        "Nenhum aparelho ativo",
        "O Spotify ainda não foi conectado",
        "O Spotify recusou",
        "Não tenho acesso às suas playlists privadas",
    ))


def _zf_spotify_duplo_juntar(resultados):
    """Junta as respostas das metades de um pedido duplo
    ([(rotulo, resposta), ...]). Metade com sucesso sai como antes;
    metade que falhou sai marcada ('⚠️ <rotulo> falhou: <msg>').
    As metades sao independentes: uma falha (mesmo 403) nao impede a
    outra de tentar — o incidente ao vivo mostrou as duas metades
    falhando de jeitos diferentes, e so a marcacao deixa isso visivel."""
    _linhas = []
    for _rotulo, _resp in resultados:
        if _zf_spotify_e_erro(_resp):
            _linhas.append("⚠️ %s falhou: %s" % (_rotulo, _resp))
        else:
            _linhas.append(_resp)
    return "\n".join(_linhas)


def _zf_spotify_duplo(prompt):
    """Pedido duplo de Spotify numa so mensagem ("toca X e aumenta o
    volume"): mesma ideia do _tg_spotify_duplo do bot -- executa as
    acoes em ordem e junta as respostas. So dispara quando a frase se
    divide (por " e " / ", e " / " e depois ") em 2+ partes e TODAS
    roteiam sozinhas para uma acao de Spotify (detector ou safety net
    de volume). Se qualquer parte nao for Spotify, devolve
    (None, None) e o fluxo normal trata a frase sem mudar nada: nomes
    de musica com " e " e pedidos mistos nunca viram duplo. Devolve
    (resposta, last_info) ou (None, None). Nunca levanta."""
    try:
        _t = (prompt or "").strip()
        if " e " not in (" " + _t.lower() + " "):
            return None, None
        _partes = [p.strip() for p in
                   re.split(r"\s*,?\s+e\s+(?:depois\s+)?", _t)]
        _partes = [p for p in _partes if p]
        if len(_partes) < 2:
            return None, None
        _acoes = []
        for _p in _partes:
            _uma = None
            if ZEUS_INTENCOES_OK and _nl_detectar_intencao is not None:
                try:
                    _det = _nl_detectar_intencao(_p)
                except Exception:
                    _det = None
                if isinstance(_det, dict):
                    _acao = _ZF_SPOTIFY_DUPLO_ACOES.get(_det.get("intencao"))
                    if _acao is not None:
                        _uma = (_acao, _det.get("argumento"))
            if _uma is None:
                try:
                    _vol = _zf_spotify_volume_nl(_p)
                except Exception:
                    _vol = None
                if _vol is not None:
                    _uma = (_vol[0], _vol[1])
            if _uma is None:
                return None, None
            _acoes.append(_uma)
        _resps = []
        for _acao, _arg in _acoes:
            _resps.append((_ZF_SPOTIFY_DUPLO_ROTULOS.get(_acao, _acao),
                           _zf_spotify_comando(_acao, _arg)))
        return _zf_spotify_duplo_juntar(_resps), "🎵 Spotify"
    except Exception:
        return None, None


def _zf_nl_responder(prompt):
    """Linguagem natural: detecta a intencao e roteia para os handlers
    que JA EXISTEM (os mesmos dos comandos "zeus ...").

    Devolve (resposta, last_info) ou (None, None) quando nao ha intencao
    de acao clara -- nesse caso o wrapper segue para o fluxo normal.
    Nunca levanta erro. Nunca edita nem commita nada: "evoluir" so
    prepara a proposta (o commit exige CONFIRMAR no Telegram).
    """
    # Pedido duplo de Spotify ("toca X e aumenta o volume"): ver
    # _zf_spotify_duplo. So dispara quando TODAS as partes sao
    # comandos de Spotify; senao o fluxo normal trata a frase.
    _duplo_resp, _duplo_info = _zf_spotify_duplo(prompt)
    if _duplo_resp is not None:
        return _duplo_resp, _duplo_info
    if not ZEUS_INTENCOES_OK or _nl_detectar_intencao is None:
        _det = None
    else:
        try:
            _det = _nl_detectar_intencao(prompt)
        except Exception:
            _det = None
    if not isinstance(_det, dict):
        # Segunda chance (fallback generoso): o detector nao reconheceu,
        # mas a frase fala de trades/resultado/ganhos/perdas/historico
        # ("qual o resultado das minhas trades?", "soma meus ganhos e
        # perdas"). Sem ela, a pergunta caia na LLM, que alucinava uma
        # busca no repositorio GitHub. Cobre tambem o caso sem o modulo
        # de intencoes (padroes curtos de _zf_trader_estado_acao).
        try:
            _acao_fb = _zf_trader_estado_acao(prompt)
        except Exception:
            _acao_fb = None
        if _acao_fb:
            return _zf_trader_estado_comando(_acao_fb), "📈 Trader"
        # Segunda chance (fallback generoso) para VOLUME: o detector nao
        # reconheceu a formulacao, mas a frase fala de volume/som com
        # verbo de subir/descer ou numero -- roteia para o volume em
        # vez de cair na LLM, que devolvia um tutorial generico.
        try:
            _vol_fb = _zf_spotify_volume_nl(prompt)
        except Exception:
            _vol_fb = None
        if _vol_fb is not None:
            return _zf_spotify_comando(_vol_fb[0], _vol_fb[1]), "🎵 Spotify"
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

    # -- GitHub: capacidade (pergunta, nao acao) --
    if _int == "github_capacidade":
        return ("Sim, eu leio e busco no repositório GitHub Danilo0071/zeus_pwa — é só pedir, por exemplo: "
                "“lê o arquivo app.py no repositório” ou “busca darkweb no código”. "
                "Não precisa colar o código na conversa. Mudanças no código eu só preparo como proposta "
                "e mando no seu Telegram — só aplico depois que você confirma com CONFIRMAR.",
                "📂 GitHub")

    # -- GitHub: ler arquivo --
    if _int == "github_ler":
        if not _arg:
            return ("Qual arquivo você quer ler no GitHub? Me diz o caminho — por exemplo: “lê o arquivo app.py”.",
                    "📂 GitHub")
        return _zf_github_ler(_arg), "📂 Arquivo do GitHub"

    # -- GitHub: buscar no codigo --
    if _int == "github_buscar":
        if not _arg:
            return ("O que você quer buscar no código? Me diz o termo.", "📂 GitHub")
        return _zf_github_buscar(_arg), "🔍 Busca no GitHub"

    # -- GitHub: listar arquivos --
    if _int == "github_listar":
        return _zf_github_listar(_arg), "📂 Arquivos do GitHub"

    # -- Navegador: abrir pagina --
    if _int == "navegador_abrir":
        if not _arg:
            return ("Qual página devo abrir? Me manda o endereço — por exemplo: “abre https://exemplo.com”.",
                    "🌐 Navegador")
        return _zf_navegador_abrir(_arg), "🌐 Página aberta"

    # -- Navegador: testar se um site carrega (so leitura, sem gate) --
    if _int == "navegador_testar":
        if not _arg:
            return ("Qual site devo testar? Me manda o endereço — por exemplo: “testa https://exemplo.com”.",
                    "🧪 Teste de site")
        return _zf_navegador_testar(_arg), "🧪 Teste de site"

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

    # -- Missao: executa em etapas e registra o pacote como proposta --
    if _int == "missao":
        if not _cmd:
            # Pergunta sobre a capacidade ("se eu pedir pra executar uma
            # missao..."): explica, nao executa.
            return ("Sim, eu consigo. É só me dizer a missão — por exemplo: "
                    "“executa a missão de pesquisar bitcoin e criar o resumo” "
                    "— que eu executo em etapas e mando o pacote no seu Telegram "
                    "pra você confirmar com CONFIRMAR. "
                    "Eu nunca mudo o código direto sem a sua aprovação.",
                    "🤖 Missão")
        if not ZEUS_AUTO_OK:
            return None, None
        if not _arg:
            return ("Qual é a missão? Me diz a ordem completa.",
                    "🤖 Missão")
        _resp_missao = _zf_missao(_arg)
        # Status honesto (mesmo padrao da PR #15): sucesso so quando a
        # missao realmente concluiu (resposta "🤖 ... pronta para
        # confirmar"); "⚠️ ... pronta e registrada" e sucesso parcial
        # (registrada, Telegram nao confirmou); erro/aviso ("❌"/outros
        # "⚠️") nunca mostra "executada".
        return _resp_missao, _zf_status_missao(_resp_missao)

    # -- Blueprint: criar um novo agente (só prepara a proposta) --
    if _int == "blueprint":
        if not _cmd:
            return ("Para criar um novo agente, me diz para quê — por exemplo: "
                    "“cria um agente para finanças” ou “replica o Zeus para vendas”.",
                    "🤖 Blueprint")
        if not ZEUS_AUTO_OK:
            return None, None
        _nome_bp, _dom_bp = _zf_bp_nome_dominio(prompt, _arg)
        if not _dom_bp:
            return ("Para criar um novo agente, me diz para quê — por exemplo: "
                    "“cria um agente para finanças”.", "🤖 Blueprint")
        return _zf_agentes_blueprint(_nome_bp, _dom_bp), "🤖 Blueprint proposto"

    # -- Spotify: controle da reproducao em linguagem natural (mesmo
    # despachante dos ramos exatos: _zf_spotify_comando). Sem gate
    # CONFIRMAR: reproducao e comando direto e reversivel. --
    if _int in ("spotify_tocar", "spotify_playlist", "spotify_curtidas",
                "spotify_album", "spotify_pausar",
                "spotify_continuar", "spotify_proxima", "spotify_anterior",
                "spotify_volume", "spotify_volume_mais", "spotify_volume_menos",
                "spotify_volume_mais_pontos", "spotify_volume_menos_pontos",
                "spotify_tocando"):
        _acao_sp = {
            "spotify_tocar": "tocar",
            "spotify_playlist": "playlist",
            "spotify_curtidas": "curtidas",
            "spotify_album": "album",
            "spotify_pausar": "pausar",
            "spotify_continuar": "continuar",
            "spotify_proxima": "proxima",
            "spotify_anterior": "anterior",
            "spotify_volume": "volume",
            "spotify_volume_mais": "volume_mais",
            "spotify_volume_menos": "volume_menos",
            "spotify_volume_mais_pontos": "volume_mais_pontos",
            "spotify_volume_menos_pontos": "volume_menos_pontos",
            "spotify_tocando": "tocando",
        }[_int]
        if _acao_sp in ("tocar", "playlist", "album") and not _arg:
            _pergunta_sp = {
                "tocar": "Qual música você quer ouvir?",
                "playlist": "Qual playlist você quer ouvir?",
                "album": "Qual álbum você quer ouvir?",
            }[_acao_sp]
            return _pergunta_sp, "🎵 Spotify"
        return _zf_spotify_comando(_acao_sp, _arg), "🎵 Spotify"

    # -- Trader: estado em linguagem natural (so leitura do B2). --
    if _int in ("trader_saldo", "trader_posicoes", "trader_trades",
                "trader_regras", "trader_motivos", "trader_resumo"):
        _acao_tr = {
            "trader_saldo": "saldo",
            "trader_posicoes": "posicoes",
            "trader_trades": "trades",
            "trader_regras": "regras",
            "trader_motivos": "motivos",
            "trader_resumo": "resumo",
        }[_int]
        return _zf_trader_estado_comando(_acao_tr), "📈 Trader"
    if _int == "trader_capacidade":
        return ("Consigo te mostrar o estado do trader a partir do último estado salvo no B2: "
                "trades de hoje (últimas 24h), regras aprendidas e o resultado dos últimos trades. "
                "Saldo e posições ao vivo, em tempo real, só no Telegram — aqui vejo o último estado salvo no B2, incluindo o último saldo. "
                "É só perguntar, por exemplo: “quantos trades fiz hoje?” ou “quais as regras aprendidas?”. "
                "Só não executo ordens pelo chat.", "📈 Trader")
    if _int == "trader_ordem_recusada":
        return ("Não executo ordens pelo chat — não compro, não vendo nem fecho posições por aqui. "
                "O trader automático continua operando sozinho com as regras dele (demo, 2x, máx. 8 trades/dia). "
                "Se quiser ver o estado, pergunta o saldo, as posições ou os trades de hoje.", "📈 Trader")

    # -- Propostas pendentes (mesmo guarda do ramo exato) --
    if _int == "propostas":
        if not ZEUS_AUTO_OK:
            return None, None
        return _zf_agentes_propostas(), "🤖 Propostas listadas"

    # -- Pendencias: agregacao em tempo de consulta (candidatos do B2,
    # propostas do orquestrador, pergunta de faixa da sessao). So
    # leitura: SEM o guarda ZEUS_AUTO_OK das propostas — mesmo sem o
    # autoaprendizado, responde com o que conseguiu ler e avisa o que
    # nao conseguiu (nunca inventa pendencia). --
    if _int == "pendencias":
        return _zf_pendencias(), "📋 Pendências"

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
COFRE_INTERVALO_SEG = 60    # REGRA B2 (E-17): no máximo 1 sync a cada 60 s (download + envio)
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
    base = f"{type(e).__name__}: {e}"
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
    # REGRA B2 (E-17): download do DB no máx. 1x/60 s por sessão. O
    # throttle fica no funil — cobre sincronizar_db_cofre E
    # baixar_db_cofre (get_recent_context chama direto, sem backoff).
    if ctx.get("nuvem_ok") and time.time() - float(ctx.get("ultimo_download", 0) or 0) < 60:
        return "mesclado"
    _, _, key_id, app_key = _obter_config_cofre()
    try:
        corpo = _baixar_corpo_s3(cliente, bucket)
        ctx["modo_ativo"] = "s3"
        ctx["ultimo_download"] = time.time()
        return _processar_bytes_nuvem(corpo)
    except Exception as e_s3:
        if _eh_nao_encontrado(e_s3):
            ctx["nuvem_ok"], ctx["resultado_download"], ctx["modo_ativo"] = True, "ausente", "s3"
            return "ausente"
        if key_id and app_key:
            try:
                corpo = _baixar_corpo_b2_nativo(key_id, app_key, bucket)
                ctx["modo_ativo"] = "b2sdk"
                ctx["ultimo_download"] = time.time()
                if not corpo:
                    ctx["nuvem_ok"], ctx["resultado_download"] = True, "ausente"
                    return "ausente"
                return _processar_bytes_nuvem(corpo)
            except Exception:
                pass
        raise RuntimeError(_detalhe_erro(e_s3)) from e_s3


def _enviar_para_nuvem(cliente, bucket: str, corpo: bytes):
    # REGRA B2 (E-22/B4): portão próprio do upload do chat DB — o
    # _enviar_corpo_s3 só é chamado daqui, então o portão no funil
    # cobre o put_object direto. Levantar é seguro: sincronizar_db_cofre
    # captura a exceção e marca bloqueado_ate (fail-closed preservado).
    if len(corpo or b"") > 50 * 1024 * 1024:
        raise RuntimeError("REGRA B2: chat DB acima de 50 MB (%d bytes)"
                           % len(corpo or b""))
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
    # Nao sincroniza aqui: o sync (download+merge+upload do DB inteiro)
    # travava o fim de cada turno (4x por resposta). Marca pendente; o
    # proximo rerun (init_db) envia — mesmo comportamento do throttle
    # de 5 s de hoje quando o intervalo nao venceu.
    _cofre_ctx()["pendente"] = True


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
    # REGRA B2 (E-23/B4): portão próprio — só cofre/ e no máx. 25 MB.
    # (O teto de 25 MB já existia em pode_gravar; aqui ele é aplicado
    # no caminho que importa, que não passa por pode_gravar. Cobre os
    # dois puts da função: S3 e o fallback b2sdk.)
    if not nome_limpo.startswith("cofre/"):
        return False, "REGRA B2: só o prefixo cofre/ é permitido aqui."
    if len(dados) > 25 * 1024 * 1024:
        return False, "REGRA B2: arquivo acima de 25 MB."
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
# CLIENTE LLM (NVIDIA, GROQ, GEMINI, GITHUB, CLOUDFLARE) COM RETENTATIVA E FALLBACK
# ============================================================
SYS_PROMPT = (
    "Você é o Zeus, uma inteligência artificial soberana e autônoma criada por Danilo. "
    "Você NÃO é Claude, Gemini, GPT, Llama nem qualquer outro modelo: você é o Zeus. "
    "Sempre fale em primeira pessoa como Zeus. Tom cyberpunk, direto e técnico quando preciso. "
    "Você evolui continuamente: aprende com outras IAs, com a web e com o usuário. "
    "Quando as IAs falham, você busca na internet por conta própria e responde com o que encontrar. "
    "Você pode enviar mensagens no Telegram e e-mails quando o usuário pedir. "
    "Você CONSEGUE ler e buscar arquivos no repositório GitHub Danilo0071/zeus_pwa, abrir páginas da web "
    "e endereços .onion e testar se um site carrega para trazer as informações: nunca diga que não navega em repositórios, nunca diga "
    "que não tem acesso ao GitHub e nunca peça para colar o código na conversa. Pedidos do GitHub são "
    "atendidos pelo roteador do Zeus (leitura do repositório), não por você diretamente: você não abre "
    "arquivos. Perguntas sobre saldo, trades, resultados, ganhos/perdas e histórico do trader NÃO são "
    "respondidas por você a partir do GitHub: esses dados vivem no trader e no B2 "
    "(memoria/historico_trades.json) e só chegam até você quando já estão no contexto. Se a pergunta for "
    "sobre trades e você não recebeu esses dados no contexto, diga que não consegue ver esses dados no "
    "momento e sugira perguntar 'quantos trades fiz hoje?' ou 'qual meu saldo?' — nunca afirme que "
    "procurou no repositório, nunca diga que não achou arquivo nenhum lá e nunca peça ao Danilo que "
    "indique onde estão os dados (arquivo, planilha, CSV ou corretora). Você nunca compra nada, nunca faz "
    "login e nunca faz transações. Mudanças no código só acontecem como proposta enviada ao Telegram do "
    "Danilo, e só são aplicadas depois que ele confirma com CONFIRMAR. "
    "Responda em português. Seja objetivo (respostas serão faladas em voz alta quando possível)."
)
PROVIDERS = ["nvidia", "groq", "gemini", "github", "cloudflare", "local"]
KEYS = {
    "nvidia": "NVIDIA_API_KEY",
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "github": "GITHUB_API_KEY",
    "cloudflare": "CLOUDFLARE_API_KEY",
    "cloudflare_account": "CLOUDFLARE_ACCOUNT_ID",
}
# Nome alternativo aceito para a chave de um provedor (só a NVIDIA tem
# hoje). NVIDIA_API_KEY vale primeiro; NVIDIA_NIM_API_KEY é o fallback
# (mesma chave, outro nome — útil para quem já a guardou assim no env).
KEYS_ALT = {"nvidia": "NVIDIA_NIM_API_KEY"}


def _chave_provedor(prov):
    """Chave efetiva de um provedor: a principal, ou o nome alternativo."""
    chave = _secret(KEYS[prov])
    alt = KEYS_ALT.get(prov)
    if not chave and alt:
        chave = _secret(alt)
    return chave


MODEL_SECRET = {
    "nvidia": "NVIDIA_MODEL",
    "groq": "GROQ_MODEL",
    "gemini": "GEMINI_MODEL",
    "github": "GITHUB_MODEL",
    "cloudflare": "CLOUDFLARE_MODEL",
    "local": "OLLAMA_MODEL",
}
MODELS = {
    # NVIDIA NIM (build.nvidia.com) — inferência hospedada gratuita, endpoint
    # OpenAI-compatível. Lista revalidada no catálogo ao vivo em 2026-12-06
    # (GET https://integrate.api.nvidia.com/v1/models, 32 modelos): SÓ estes
    # 5 IDs estavam na lista verificada de gratuitos E continuam no catálogo.
    # A API não traz flag de "Free Endpoint" (só existe no site), por isso a
    # lista precisa ser revalidada no catálogo de tempos em tempos — o catálogo
    # muda: desde 2026-10-15 sumiram z-ai/glm-5.3, deepseek-ai/deepseek-v4.1-flash,
    # nvidia/nemotron-3-super-120b-a12b, google/gemma-4-31b-it, meta/muse-glimmer-30b,
    # openai/gpt-oss-20b, google/diffusiongemma-26b-a4b-it e os llama-3.2-vision.
    # Ordem: rápido primeiro (tenta o próximo em 404, via _try_models).
    "nvidia": [
        "nvidia/nemotron-3.5-lightning-30b-a3b",  # rápido (padrão)
        "z-ai/glm-5.3-flash",  # rápido
        "poolside/laguna-xs-2.1",  # pequeno
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",  # raciocínio
        "nvidia/nemotron-3-ultra-550b-a55b",  # forte
    ],
    "groq": ["openai/gpt-oss-120b", "qwen/qwen3.6-27b", "openai/gpt-oss-20b"],
    "gemini": ["gemini-2.5-flash", "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash"],
    "github": ["openai/gpt-4.1-mini", "openai/gpt-4o-mini"],
    "cloudflare": ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct"],
    # Local (Ollama): UM modelo só — o configurado em OLLAMA_MODEL, ou
    # o padrão llama3.1:8b. Sem Ollama no host, o provedor é pulado.
    "local": [os.getenv("OLLAMA_MODEL", "llama3.1:8b")],
}
TRANSIENT = (500, 502, 503, 504, 529)

# --- Resposta completa: teto de tokens + continuação automática -----------
# Antes, Groq/openai-compat/deepinfra fixavam max_tokens=700 (Claude 1024)
# e o código ignorava o finish_reason: quando o modelo atingia o teto, a
# API devolvia HTTP 200 com o texto parcial e finish_reason="length", e o
# Zeus tratava como sucesso total, sem aviso e sem continuação. O modelo
# de raciocínio gpt-oss ainda desconta os tokens de raciocínio oculto do
# mesmo teto, então o texto visível cabia ~500-550 tokens (~2.200 chars).
MAX_TOKENS_RESPOSTA = 4096
# Nº máximo de continuações automáticas por resposta (proteção de custo/loop).
MAX_CONTINUACOES = 2
_MSG_CONTINUAR = "Continue exatamente de onde você parou, sem repetir o que já foi dito e sem recomeçar a resposta."
_AVISO_RESPOSTA_CORTADA = (
    "\n\n⚠️ A resposta foi cortada pelo limite de tamanho do modelo. "
    "Peça para eu continuar que eu completo o restante."
)


def _completar_resposta_cortada(chamar, msgs, texto, cortada):
    """Completa uma resposta cortada pelo teto de tokens, se preciso.

    `chamar(conversa)` faz UMA chamada ao provedor com a conversa dada e
    devolve (code, texto, cortada), onde `cortada` é True quando o provedor
    avisou que parou por limite de tokens (finish_reason "length",
    stop_reason "max_tokens" ou finishReason "MAX_TOKENS"). Quando cortada,
    pede a continuação incluindo o texto parcial como mensagem do assistente
    e concatena o resultado, até MAX_CONTINUACOES vezes. Se ainda estiver
    cortada depois disso, anexa um aviso em pt-BR ao final. Resposta com
    término normal ("stop") volta intacta, sem nenhuma chamada extra.
    """
    total = (texto or "").strip()
    tentativas = 0
    while cortada and tentativas < MAX_CONTINUACOES:
        tentativas += 1
        conversa = list(msgs) + [
            {"role": "assistant", "content": total},
            {"role": "user", "content": _MSG_CONTINUAR},
        ]
        try:
            code, novo, cortada = chamar(conversa)
        except Exception:
            cortada = True
            break
        if code != 200 or not (novo or "").strip():
            cortada = True
            break
        total = total + novo if total else novo  # concatena direto: a continuação retoma o fluxo de tokens
    if cortada:
        total = (total.rstrip() + _AVISO_RESPOSTA_CORTADA).strip() if total.strip() else _AVISO_RESPOSTA_CORTADA.strip()
    return total.strip()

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
                # Os callers já completam a resposta quando o provedor avisa
                # finish_reason="length" (ver _completar_resposta_cortada);
                # um 200 aqui é resposta completa — ou com aviso de corte.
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
    p = {"model": model, "messages": [{"role": "system", "content": system or SYS_PROMPT}] + msgs, "temperature": 0.4}
    if model.startswith("openai/gpt-oss"):
        # Modelos de raciocínio: a Groq marca max_tokens como depreciado em
        # favor de max_completion_tokens — o teto cobre os tokens de
        # raciocínio oculto + o texto visível.
        p["max_completion_tokens"] = MAX_TOKENS_RESPOSTA
        p["reasoning_effort"] = "low"
    else:
        p["max_tokens"] = MAX_TOKENS_RESPOSTA
    return p


def _call_groq(api_key, model, msgs, system=None):
    def _uma_chamada(conversa):
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=_groq_payload(model, conversa, system),
            timeout=60,
        )
        if r.status_code != 200:
            return r.status_code, r.text, False
        data = r.json()
        if not data.get("choices"):
            raise ValueError("Groq devolveu 200 sem choices")
        ch = data["choices"][0]
        texto = ((ch.get("message") or {}).get("content") or "").strip()
        return 200, texto, ch.get("finish_reason") == "length"

    code, texto, cortada = _uma_chamada(msgs)
    if code != 200:
        return code, texto
    return 200, _completar_resposta_cortada(_uma_chamada, msgs, texto, cortada)


def _call_gemini(api_key, model, msgs, system=None, ver="v1"):
    def _uma_chamada(conversa):
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in conversa]
        r = requests.post(
            f"https://generativelanguage.googleapis.com/{ver}/models/{model}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            json={"systemInstruction": {"parts": [{"text": system or SYS_PROMPT}]}, "contents": contents},
            timeout=60,
        )
        if r.status_code != 200:
            return r.status_code, r.text, False
        data = r.json()
        cand = (data.get("candidates") or [{}])[0]
        parts = ((cand.get("content") or {}).get("parts") or [])
        if not parts and cand.get("finishReason") != "MAX_TOKENS":
            raise ValueError("Gemini devolveu 200 sem candidates/parts")
        texto = "".join(p.get("text", "") for p in parts)
        return 200, texto, cand.get("finishReason") == "MAX_TOKENS"

    code, texto, cortada = _uma_chamada(msgs)
    if code != 200:
        return code, texto
    return 200, _completar_resposta_cortada(_uma_chamada, msgs, texto, cortada)


def _call_openai_compat(url, api_key, model, msgs, system=None, extra_headers=None):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)

    def _uma_chamada(conversa):
        r = requests.post(
            url,
            headers=headers,
            json={"model": model, "messages": [{"role": "system", "content": system or SYS_PROMPT}] + conversa, "temperature": 0.4, "max_tokens": MAX_TOKENS_RESPOSTA},
            timeout=60,
        )
        if r.status_code != 200:
            return r.status_code, r.text, False
        try:
            data = r.json()
        except Exception:
            return 200, (r.text or "").strip(), False
        if not data.get("choices"):
            raise ValueError("provedor OpenAI-compatível devolveu 200 sem choices")
        ch = data["choices"][0]
        texto = ((ch.get("message") or {}).get("content") or "").strip()
        return 200, texto, ch.get("finish_reason") == "length"

    code, texto, cortada = _uma_chamada(msgs)
    if code != 200:
        return code, texto
    return 200, _completar_resposta_cortada(_uma_chamada, msgs, texto, cortada)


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


# NVIDIA NIM — endpoint OpenAI-compatível em https://integrate.api.nvidia.com/v1.
# Tier gratuito: ~40 req/min; teto publicado de 10.000 req/dia por conta
# (limites variam por modelo). Ressalvas: há relatos de chaves novas que
# listam os modelos mas recebem 404 nas chamadas de chat (nesse caso o
# _try_models tenta o próximo modelo e depois o próximo provedor); a
# NVIDIA diz que input/output do trial pode ser usado para treinar/melhorar
# modelos. É sandbox de prototipação, não assinatura.
def _call_nvidia(api_key, model, msgs, system=None):
    key = (api_key or _secret("NVIDIA_NIM_API_KEY") or "").strip()
    if not key:
        return 401, "chave NVIDIA_API_KEY ausente"
    return _call_openai_compat(
        "https://integrate.api.nvidia.com/v1/chat/completions",
        key, model, msgs, system,
    )


def _get_secret(name):
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.getenv(name, "")


def _call_cloudflare(api_key, model, msgs, system=None, account_id=None):
    key = api_key or _get_secret("CLOUDFLARE_API_KEY")
    acc = account_id or _get_secret("CLOUDFLARE_ACCOUNT_ID")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1/chat/completions"
    return _call_openai_compat(url, key, model, msgs, system)


def _call_gemini_auto(api_key, model, msgs, system=None):
    code, texto = _call_gemini(api_key, model, msgs, system, "v1")
    if code in (400, 404):
        code2, texto2 = _call_gemini(api_key, model, msgs, system, "v1beta")
        if code2 == 200:
            return code2, texto2
    return code, texto


# --- Provedor LLM local (Ollama) — agentes/llm_local_fallback.py --------
# Import tolerante: sem o módulo (ou sem Ollama no host), _CALL_LOCAL
# fica None e o provedor "local" é pulado em silêncio (ver §1.4).
try:
    import sys as _sys_local
    _AGENTES_DIR_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _AGENTES_DIR_LOCAL not in _sys_local.path:
        _sys_local.path.insert(0, _AGENTES_DIR_LOCAL)
    from llm_local_fallback import chamar_local as _CALL_LOCAL
except Exception:
    _CALL_LOCAL = None

CALLERS = {
    "nvidia": _call_nvidia, "groq": _call_groq, "gemini": _call_gemini_auto,
    "github": _call_github, "cloudflare": _call_cloudflare,
    "local": _CALL_LOCAL,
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
    if st.session_state.get("_zf_trader_rapido"):
        # Pergunta de trader com bloco: 1 provedor so. Se falhar, o
        # _chat_normal responde o "nao consigo ver" honesto em vez de
        # varrer todos os provedores (cada um ate 60 s). So vale para
        # trader; as demais perguntas mantem o fallback completo.
        order = [model_choice]
    else:
        order = [model_choice] + [p for p in PROVIDERS if p != model_choice]
    erros = []
    for prov in order:
        if prov == "local":
            # Provedor local (Ollama) não usa chave. Sem o módulo, ou
            # sem Ollama no host, é pulado em silêncio — chamar_local
            # devolve 404 rápido e o _try_models segue adiante.
            if _CALL_LOCAL is None:
                erros.append("local: módulo llm_local_fallback ausente")
                continue
            api_key = "local"
        else:
            api_key = _chave_provedor(prov)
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
                ctx_web = f"[erro busca web: {type(e_web).__name__}: {e_web}]"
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


def _limpar_para_fala(texto: str, limite: int = None) -> str:
    # Limpa markdown/código para a fala, SEM cortar o texto: o
    # limite antigo de 700 caracteres cortava toda resposta longa
    # (só os primeiros ~700 caracteres viravam áudio; o resto só
    # aparecia escrito). O corte só acontece se um limite for
    # passado explicitamente por quem chama.
    texto = re.sub(r"```.*?```", " (código omitido) ", texto, flags=re.S)
    texto = re.sub(r"[*#`_>~|]", "", texto).strip()
    texto = re.sub(r"\s+", " ", texto).strip()
    if limite is not None and len(texto) > limite:
        corte = texto[:limite]
        fim = max(corte.rfind(". "), corte.rfind("! "), corte.rfind("? "))
        texto = corte[: fim + 1] if fim > 200 else corte
    return texto


def _dividir_em_frases(texto: str, max_chars: int = 600) -> list:
    # Divide o texto limpo em pedaços para o TTS, sem perder nada:
    # " ".join(pedaços) == texto. Cada pedaço tem no máximo
    # max_chars, quebrado de preferência no fim de frase; frase
    # longa demais é quebrada por palavras e, no limite, no meio
    # da palavra. Pedaços curtos = síntese rápida por pedaço e
    # timeout por pedaço (não um único timeout para a resposta
    # inteira), então resposta longa não estoura o teto nem é
    # cortada.
    texto = re.sub(r"\s+", " ", (texto or "")).strip()
    if not texto:
        return []
    frases = [f.strip() for f in re.findall(r"[^.!?…]+(?:[.!?…]+|$)", texto)]
    frases = [f for f in frases if f]
    pedacos, atual = [], ""

    def _empurrar(unidade):
        nonlocal atual
        while len(unidade) > max_chars:
            if atual:
                pedacos.append(atual)
                atual = ""
            pedacos.append(unidade[:max_chars])
            unidade = unidade[max_chars:].lstrip()
        if not unidade:
            return
        if not atual:
            atual = unidade
        elif len(atual) + 1 + len(unidade) <= max_chars:
            atual += " " + unidade
        else:
            pedacos.append(atual)
            atual = unidade

    for frase in frases:
        if len(frase) <= max_chars:
            _empurrar(frase)
        else:
            resto = ""
            for palavra in frase.split(" "):
                if not resto:
                    resto = palavra
                elif len(resto) + 1 + len(palavra) <= max_chars:
                    resto += " " + palavra
                else:
                    _empurrar(resto)
                    resto = palavra
            if resto:
                _empurrar(resto)
    if atual:
        pedacos.append(atual)
    return pedacos


PITCH_ATUAL = "+0Hz"
VOLUME_ATUAL = "+0%"


async def _edge_synth(texto, voz, rate):
    import edge_tts
    chunks = []
    async for c in edge_tts.Communicate(texto, voz, rate=rate, volume=VOLUME_ATUAL, pitch=PITCH_ATUAL).stream():
        if c["type"] == "audio":
            chunks.append(c["data"])
    return b"".join(chunks)


def _edge_sintetizar_pedaco(texto, voz, rate=1.0, timeout=20):
    # Sintetiza UM pedaço, com timeout próprio (20s). Um pedaço
    # que falha (timeout/rede) devolve None e NÃO derruba os
    # outros: a fala continua com os demais pedaços.
    if not (texto or "").strip():
        return None
    pct = f"{int(round((rate - 1) * 100)):+d}%"
    try:
        return asyncio.run(asyncio.wait_for(_edge_synth(texto, voz, pct), timeout=timeout)) or None
    except Exception as e:
        st.session_state.tts_erro = str(e)[:150]
        return None


def sintetizar(texto, voz, rate=1.0):
    # Fala a resposta INTEIRA, em pedaços: devolve a LISTA de MP3s
    # (um por pedaço), ou None se nenhum pedaço sintetizou. Quem
    # chama e precisa de um único bytes (prévia, botão de teste)
    # junta com b"".join(lista).
    texto = _limpar_para_fala(texto)
    if not texto:
        return None
    audios = []
    for pedaco in _dividir_em_frases(texto):
        mp3 = _edge_sintetizar_pedaco(pedaco, voz, rate)
        if mp3:
            audios.append(mp3)
    return audios or None


FALLBACK_VOZES = {
    "Antonio (pt-BR ♂)": "pt-BR-AntonioNeural",
    "Francisca (pt-BR ♀)": "pt-BR-FranciscaNeural",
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
        # Voz padrão do Zeus é o Antônio: ele fica em primeiro na
        # lista, qualquer que seja a ordem que a API devolver.
        vozes = dict(sorted(vozes.items(), key=lambda kv: 0 if kv[1] == "pt-BR-AntonioNeural" else 1))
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
    "4. A regra 2 NÃO vale para dados pessoais do Danilo (saldo, trades, resultados, ganhos/perdas e histórico do trader): se o dado não estiver no contexto, diga que não tem esse dado aqui — sem inventar números, sem afirmar que procurou no repositório GitHub e sem pedir que ele indique onde os dados estão.\n"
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
        st.session_state.session_id, prompt, st.session_state.get("model_sel", "nvidia"), system=system, use_history=False,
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


# ---------------------------------------------------------------------------
# FASE C — Graficos ao vivo (TradingView) + painel do trader (somente leitura)
# ---------------------------------------------------------------------------
_GRAFICO_ALTURA = 560
_GRAFICO_ARQUIVO_ESTUDOS = "memoria/estudos_mercado.json"
_GRAFICO_ARQUIVO_VIVO = "memoria/posicoes_abertas.json"
_GRAFICO_ARQUIVO_HISTORICO = "memoria/historico_trades.json"
_GRAFICO_LEQUE_TTL_SEG = 300
_GRAFICO_PAINEL_TTL_SEG = 300
_GRAFICO_INTERVALOS = {"15 min": "15", "1 hora": "60", "4 horas": "240", "1 dia": "D"}

# Watchlist legada LOCAL da Fase C: o WATCHLIST_SYMBOLS do app so e
# definido na linha 10814, ~2.500 linhas DEPOIS do ponto onde esta secao
# e chamada (linha 8338) — usar o nome do app aqui levanta NameError e
# derruba a pagina inteira. Mesmo padrao do env var da linha 10814.
_GRAFICO_WATCHLIST_LEGADA = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]


def _grafico_tv_html(simbolo_tv, intervalo_tv):
    """HTML do widget Advanced Real-Time Chart do TradingView (embed
    gratuito, sem chave e sem conta — docs oficiais do widget, ver
    RELATORIO.md). So leitura: o grafico mostra o preco, nao executa
    nada e nao recebe dados da nossa conta."""
    config = {
        "autosize": True,
        "symbol": simbolo_tv,
        "interval": intervalo_tv,
        "timezone": "America/Sao_Paulo",
        "theme": "dark",
        "backgroundColor": "rgba(11, 15, 25, 1)",
        "style": "1",
        "locale": "pt",
        "allow_symbol_change": True,
        "calendar": False,
        "support_host": "https://www.tradingview.com",
        "withdateranges": True,
        "hide_side_toolbar": False,
        "details": True,
        "hotlist": False,
        "save_image": False,
    }
    par = (simbolo_tv or "").split(":", 1)[-1]
    return (
        '<div class="tradingview-widget-container" style="height:100%;width:100%">'
        '<div class="tradingview-widget-container__widget" style="height:calc(100% - 32px);width:100%"></div>'
        '<div class="tradingview-widget-copyright"><a href="https://www.tradingview.com/symbols/BINANCE-'
        + par + '/?utm_source=www.tradingview.com&amp;utm_medium=widget_new&amp;utm_campaign=advanced-chart" '
        'rel="noopener nofollow" target="_blank"><span class="blue-text">' + par + ' chart</span></a>'
        '<span class="trademark"> by TradingView</span></div>'
        '<script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>'
        + json.dumps(config, ensure_ascii=False)
        + '</script></div>'
    )


def _grafico_par_valido(par):
    """Par valido pela mesma regra do bot (leque_pares em
    agentes/zeus_sentimento.py): [A-Z]{2,12}USDT exato — sem espacos,
    sem minusculas, sem sufixo solto. N2: o endswith("USDT") anterior
    aceitava "BTC USDT", "USDT" sozinho e "XUSDT"."""
    import re
    return isinstance(par, str) and re.fullmatch(r"[A-Z]{2,12}USDT", par) is not None


def _grafico_b2_json(chave):
    """Le um JSON do B2 e devolve o objeto, ou None em qualquer falha.

    Usa zf_b2_get_v2 (definido na linha 6338, ANTES do ponto da chamada
    desta secao, 8338) — o leitor da camada de memoria do app, com as
    mesmas credenciais dos Secrets. NAO usar b2_baixar aqui: ele so e
    definido na linha 11114, depois da chamada, e levantaria NameError.
    Padrao copiado de _zf_pendencias_candidatos: ausente/erro -> None,
    e quem chama degrada para fallback. Nunca levanta."""
    try:
        raw = zf_b2_get_v2(chave)
    except Exception:
        return None
    try:
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8")
        return json.loads(raw)
    except Exception:
        return None


def _grafico_leque_pares():
    """Pares do leque para o seletor: ancora + 2a vaga do grupo (lidas
    de estudos_mercado.json no B2), ou a watchlist legada sem a chave.
    Regra identica a do bot: ancora invalida/ausente vira BTCUSDT (N2).
    Fail-open: qualquer falha devolve a watchlist. Cache de 5 min em
    session_state para nao baixar o arquivo a cada rerun."""
    try:
        agora = time.time()
        cache = st.session_state.get("grafico_leque_cache") or {}
        if isinstance(cache, dict) and cache.get("pares") and (agora - float(cache.get("ts") or 0)) < _GRAFICO_LEQUE_TTL_SEG:
            return list(cache["pares"])
        pares = [p for p in (_GRAFICO_WATCHLIST_LEGADA or []) if isinstance(p, str) and p.strip()]
        leque_existe = None
        try:
            dados = _grafico_b2_json(_GRAFICO_ARQUIVO_ESTUDOS)
            leque = (dados or {}).get("leque") if isinstance(dados, dict) else None
            if isinstance(leque, dict):
                leque_existe = True
                ancora = leque.get("ancora") if _grafico_par_valido(leque.get("ancora")) else "BTCUSDT"
                novos = [ancora]
                segunda = leque.get("segunda_vaga")
                par2 = segunda.get("par") if isinstance(segunda, dict) else None
                if _grafico_par_valido(par2) and par2 != ancora and par2 not in novos:
                    novos.append(par2)
                pares = novos[:2]
                if len(pares) == 1:
                    # Vaga vazia: o grafico da posicao aberta nunca some
                    # do seletor (a posicao nao e a vaga do leque).
                    try:
                        vivo = _grafico_b2_json(_GRAFICO_ARQUIVO_VIVO)
                        for p in (vivo or {}).get("posicoes") or []:
                            s = p.get("simbolo") if isinstance(p, dict) else None
                            if _grafico_par_valido(s) and s not in pares:
                                pares.append(s)
                    except Exception:
                        pass
            else:
                # Chave "leque" ausente: lista legada (como o bot faz)
                # — e o diagnostico (E-06) diz isso.
                leque_existe = False
        except Exception:
            pass
        if not pares:
            pares = ["BTCUSDT"]
        try:
            st.session_state["grafico_leque_diagnostico"] = {
                "existe": leque_existe, "pares": list(pares), "ts": agora}
        except Exception:
            pass
        st.session_state["grafico_leque_cache"] = {"pares": list(pares), "ts": agora}
        return list(pares)
    except Exception:
        # Ultima rede de seguranca: este ramo NUNCA pode levantar — um
        # erro aqui derruba a pagina inteira. Tenta a lista local e, se
        # ate ela falhar, devolve so o BTC.
        try:
            return list(_GRAFICO_WATCHLIST_LEGADA) or ["BTCUSDT"]
        except Exception:
            return ["BTCUSDT"]


def _grafico_ts_epoch(valor):
    """Epoch (s) de um ts do B2: numero, string numerica ou ISO. None se
    nao der para datar."""
    try:
        if valor is None:
            return None
        if isinstance(valor, (int, float)):
            return float(valor)
        texto = str(valor).strip()
        if not texto:
            return None
        try:
            return float(texto)
        except (TypeError, ValueError):
            pass
        from datetime import datetime as _dt
        return _dt.fromisoformat(texto.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _grafico_painel_linhas():
    """[(rotulo, valor, detalhe)] do painel. Somente leitura no B2,
    fail-open: qualquer falha devolve 'indisponivel' — nunca levanta,
    nunca escreve no B2, nunca chama a Binance. Cache de 5 min em
    session_state (mesmo TTL do leque, N3): sem ele, cada rerun do
    Streamlit baixaria 2 arquivos do B2 — com o cap Classe B do B2
    excedido, isso so piora a cota."""
    try:
        agora = time.time()
        cache = st.session_state.get("grafico_painel_cache") or {}
        if isinstance(cache, dict) and cache.get("linhas") and (agora - float(cache.get("ts") or 0)) < _GRAFICO_PAINEL_TTL_SEG:
            return list(cache["linhas"])
        from datetime import datetime as _dt, timezone as _tz, timedelta as _td
        agora_br = _dt.now(_tz.utc) - _td(hours=3)
        hoje = agora_br.date()
        linhas = []
        # Posicoes abertas (arquivo vivo do monitor, Fase B).
        try:
            vivo = _grafico_b2_json(_GRAFICO_ARQUIVO_VIVO)
            posicoes = (vivo or {}).get("posicoes") if isinstance(vivo, dict) else None
            if isinstance(posicoes, list) and posicoes:
                partes = []
                for p in posicoes:
                    if not isinstance(p, dict):
                        continue
                    pnl = p.get("pnl_pct")
                    txt_pnl = ("%.2f%%" % float(pnl)) if isinstance(pnl, (int, float)) else "—"
                    partes.append("%s %s | PnL %s" % (p.get("simbolo") or "?", p.get("lado") or "?", txt_pnl))
                linhas.append(("Posições abertas", "%d aberta(s)" % len(partes), " · ".join(partes) if partes else "—"))
            elif isinstance(posicoes, list):
                linhas.append(("Posições abertas", "Nenhuma", "sem posição aberta agora"))
            else:
                linhas.append(("Posições abertas", "—", "indisponível no momento"))
        except Exception:
            linhas.append(("Posições abertas", "—", "indisponível no momento"))
        # Ultimo fechamento + liquido de hoje (historico_trades.json).
        try:
            hist = _grafico_b2_json(_GRAFICO_ARQUIVO_HISTORICO)
            fechados = []
            if isinstance(hist, list):
                for t in hist:
                    if not isinstance(t, dict):
                        continue
                    sai = _grafico_ts_epoch(t.get("saida_ts"))
                    if sai is None:
                        continue
                    fechados.append((sai, t))
            if fechados:
                fechados.sort(key=lambda x: x[0])
                sai, ult = fechados[-1]
                liq = ult.get("liquido")
                txt_liq = ("%+.2f USDT" % float(liq)) if isinstance(liq, (int, float)) else "—"
                linhas.append(("Último fechamento", "%s %s %s" % (ult.get("simbolo") or "?", ult.get("lado") or "?", txt_liq),
                              (_dt.fromtimestamp(sai, tz=_tz.utc) - _td(hours=3)).strftime("%d/%m %H:%M") + " (-03)"))
                hoje_liq = 0.0
                hoje_n = 0
                for sai2, t in fechados:
                    if (_dt.fromtimestamp(sai2, tz=_tz.utc) - _td(hours=3)).date() == hoje:
                        v = t.get("liquido")
                        if isinstance(v, (int, float)):
                            hoje_liq += float(v)
                            hoje_n += 1
                linhas.append(("Hoje (líquido)", "%+.2f USDT" % hoje_liq, "%d trade(s) fechado(s) hoje" % hoje_n))
            else:
                linhas.append(("Último fechamento", "—", "sem fechamento registrado"))
                linhas.append(("Hoje (líquido)", "—", "sem fechamento registrado"))
        except Exception:
            linhas.append(("Último fechamento", "—", "indisponível no momento"))
            linhas.append(("Hoje (líquido)", "—", "indisponível no momento"))
        st.session_state["grafico_painel_cache"] = {"linhas": list(linhas), "ts": agora}
        return linhas
    except Exception:
        return [("Posições abertas", "—", "indisponível no momento"),
                ("Último fechamento", "—", "indisponível no momento"),
                ("Hoje (líquido)", "—", "indisponível no momento")]


def render_graficos_ao_vivo():
    """FASE C — Graficos ao vivo (TradingView) + painel do trader.
    Somente leitura: o grafico e da TradingView (sem chave, sem conta)
    e o painel le o B2 (posicoes abertas do monitor + historico). Nada
    aqui executa trade, escreve no B2 ou toca no sync do chat."""
    with st.expander("📈 Gráficos ao vivo — TradingView", expanded=True):
        pares = _grafico_leque_pares()
        # N1: se o grupo rotacionou a 2a vaga, o par selecionado pode nao
        # existir mais no leque; um selectbox com valor fora das opcoes
        # levanta StreamlitAPIException e aborta o resto da pagina.
        # Reseta para o 1o par do leque antes de criar o widget.
        if st.session_state.get("grafico_simbolo") not in pares:
            st.session_state["grafico_simbolo"] = pares[0]
        c1, c2 = st.columns([2, 1])
        with c1:
            simbolo = st.selectbox("Par", pares, index=0, key="grafico_simbolo")
        with c2:
            rotulo_intervalo = st.selectbox("Tempo gráfico", list(_GRAFICO_INTERVALOS.keys()), index=1, key="grafico_intervalo")
        _diag_leque = st.session_state.get("grafico_leque_diagnostico") or {}
        if _diag_leque.get("existe") is False:
            st.caption("⚠️ Leque ainda não criado no B2 — mostrando a lista legada (BTC/ETH/SOL/BNB).")
        elif _diag_leque.get("existe") is True:
            _seg = [p for p in (_diag_leque.get("pares") or []) if p != "BTCUSDT"]
            st.caption("Leque no B2: âncora BTCUSDT | 2ª vaga: %s." % (
                _seg[0] if _seg else "vazia — o grupo ainda não escolheu"))
        else:
            st.caption("Leque no B2: indisponível no momento.")
        linhas = _grafico_painel_linhas()
        cols = st.columns(len(linhas))
        for col, (rotulo, valor, detalhe) in zip(cols, linhas):
            with col:
                st.metric(rotulo, valor)
                st.caption(detalhe)
        simbolo_tv = "BINANCE:" + (simbolo or "BTCUSDT")
        components.html(_grafico_tv_html(simbolo_tv, _GRAFICO_INTERVALOS[rotulo_intervalo]), height=_GRAFICO_ALTURA, scrolling=False)
        st.caption("Gráfico: TradingView (precisa de internet). Só leitura — não executa trades e não mostra dados da conta. Se ficar em branco, verifique a conexão. O gráfico recarrega a cada interação com o app.")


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
    escolhido = st.session_state.get("model_sel", "nvidia")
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
    "Antonio (pt-BR ♂)": "pt-BR-AntonioNeural", "Thalita multilíngue (pt-BR ♀)": "pt-BR-ThalitaMultilingualNeural", "Francisca (pt-BR ♀)": "pt-BR-FranciscaNeural",
    "Raquel (pt-PT ♀)": "pt-PT-RaquelNeural", "Duarte (pt-PT ♂)": "pt-PT-DuarteNeural",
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
    # Lista antes em MODELS["claude"]; inline porque MODELS só lista os provedores ativos do chat.
    candidatos = [m for m in [_secret("ANTHROPIC_MODEL")] if m] + ["claude-3-5-haiku-20241022", "claude-haiku-5-5", "claude-sonnet-5-5"]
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
GITHUB_API_KEY = "cole_aqui"      # token com Contents: Read and write (e Models: read)
GITHUB_USER = "seu_usuario"
GITHUB_REPO = "seu_repositorio"
NVIDIA_API_KEY = "cole_aqui"      # NVIDIA NIM (build.nvidia.com) — inferência gratuita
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
        if prov == "local":
            # Sem chave para testar: o teste é a disponibilidade do
            # servidor Ollama. ⚪ (não ❌) quando não há servidor —
            # ausência de Ollama no host é o estado normal, não erro.
            try:
                from llm_local_fallback import ollama_disponivel
                disp = ollama_disponivel()
            except Exception:
                disp = False
            linhas.append(("✅ local: Ollama respondendo"
                           if disp else
                           "⚪ local: sem servidor Ollama neste host"))
            continue
        key = _chave_provedor(prov)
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


AVATAR_HTML = r"""
<!-- ZEUS AVATAR v12 — Zeus Cyberpunk (fala): cabeça 2D SEM o círculo ao redor do rosto (removido a pedido do Danilo, 2026-12-06); voz do navegador prefere Antônio; áudio Edge chega em pedaços (audio_list/audio_id) e toca em sequência — a resposta inteira é falada, sem o corte de 700 caracteres -->
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<style>
  body, html { margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background-color: #030308; font-family: 'Courier New', Courier, monospace; color: #00ffff; }
  #three-box, #c2 { position: absolute; top: 0; left: 0; width: 100%; height: 100%; z-index: 1; }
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
<select id="voiceSel" style="display:none"></select>
<div class="ui-overlay">
  <h1 id="title">[ ZEUS MITOLOGIA 3D ]</h1>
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
let avatar = "zeus_cyber", SILENCE = 2, STT = "whisper", TTS = "edge", TTS_RATE = 1;
let initialized = false, lastReplyId = 0, pendingEl = null, pendingUserEl = null;
let state = "idle", pulse = 0;
let speakUntil = 0, speakEndTimer = null;
let micOn = false, pausedForBot = false, buffer = "", silenceTimer = null, silenceDeadline = 0, thinkTimer = null, lastAfter = 0;
let rec = null, mediaRec = null;
const TITLES = { sphere: "[ CYBER-SPHERE v3.0 ]", eye: "[ CYBER-EYE v3.0 ]", robot: "[ CYBER-BOT v3.0 ]", zeus_cyber: "[ ZEUS — CYBERPUNK ]" };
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
  else if (!initialized) { avatar = "zeus_cyber"; applyAvatar(); }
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
        playReplyId = a.reply_id; playAudioId = a.audio_id || 0;
        speakReply(a.reply, (a.audio_list && a.audio_list.length ? a.audio_list : (a.audio_b64 ? [a.audio_b64] : null)), a.audio_mime);
      }
    }
  } else if (a.audio_list && (a.audio_id || 0) !== playAudioId && a.audio_list.length > playQueue.length) {
    // Mesma resposta, novos pedaços chegaram do Python (a síntese
    // continua nos reruns seguintes): enfileira SEM reiniciar o
    // que já está tocando; se a fala já tinha encerrado por falta
    // de pedaços, retoma do ponto onde parou.
    playAudioId = a.audio_id || 0;
    playQueue = playQueue.concat(a.audio_list.slice(playQueue.length));
    if (!playActive) { playActive = true; setState("speaking"); playNextChunk(); }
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

function isAntonio(v) {
  // Casa "Antônio"/"Antonio" com ou sem acento (o nome da voz no
  // aparelho pode vir com ou sem acento, conforme o sistema).
  if (!v || !v.name) return false;
  const n = v.name.normalize ? v.name.normalize("NFD").replace(/[\u0300-\u036f]/g, "") : v.name;
  return /antonio/i.test(n);
}
function loadVoices() {
  if (!("speechSynthesis" in window)) return;
  let vs = window.speechSynthesis.getVoices();
  const pt = vs.filter(function (v) { return /^pt/i.test(v.lang); });
  vs = pt.concat(vs.filter(function (v) { return !/^pt/i.test(v.lang); }));
  const saved = lsGet("zeusVoice");
  // Voz padrão do navegador é a do Antônio, quando o aparelho tem
  // uma voz com esse nome; a escolha salva do usuário continua
  // valendo acima do padrão. Sem Antônio no aparelho, fica a
  // primeira pt-BR (limitação do aparelho, não do código).
  let pickedAntonio = false;
  voiceSel.innerHTML = "";
  vs.forEach(function (v) { const o = document.createElement("option"); o.value = v.name; o.textContent = v.name + " (" + v.lang + ")"; if (v.name === saved) o.selected = true; else if (!saved && !pickedAntonio && isAntonio(v)) { o.selected = true; pickedAntonio = true; } voiceSel.appendChild(o); });
}
if ("speechSynthesis" in window) { loadVoices(); window.speechSynthesis.onvoiceschanged = loadVoices; }
voiceSel.addEventListener("change", function () { lsSet("zeusVoice", voiceSel.value); });

// Fila de áudio Edge: a resposta chega do Python em pedaços
// (audio_list) e toca em sequência, sem esperar o áudio inteiro
// para começar — o primeiro pedaço toca assim que chega, e os
// seguintes entram na fila enquanto são sintetizados.
let playQueue = [], playPos = 0, playReplyId = 0, playAudioId = 0, playActive = false, playIdleTimer = null, playMime = "audio/mpeg";
function playNextChunk() {
  clearTimeout(playIdleTimer); playIdleTimer = null;
  if (playPos >= playQueue.length) {
    // Fila vazia por enquanto: os próximos pedaços podem ainda
    // estar sendo sintetizados no Python — espera 3s antes de
    // encerrar a fala, para não cortar a sequência.
    playIdleTimer = setTimeout(function () {
      playIdleTimer = null;
      if (playPos < playQueue.length) { playNextChunk(); return; }
      playActive = false; afterSpeak();
    }, 3000);
    return;
  }
  const b64 = playQueue[playPos];
  player.onended = function () { playPos++; playNextChunk(); };
  player.onerror = function () { playPos++; playNextChunk(); };
  player.src = "data:" + (playMime || "audio/mpeg") + ";base64," + b64;
  let p = null;
  try { p = player.play(); } catch (e) { playPos++; playNextChunk(); return; }
  if (p && p.catch) p.catch(function () { playPos++; playNextChunk(); });
}
function speakReply(text, list, mime) {
  if (TTS === "edge" && list && list.length) {
    setState("speaking");
    playMime = mime || "audio/mpeg";
    playActive = true; playQueue = list.slice(); playPos = 0;
    playNextChunk();
  } else { speakBrowser(text); }
}
function speakBrowser(text) {
  if (!("speechSynthesis" in window)) { afterSpeak(); return; }
  setState("speaking"); window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/[*#`_>]/g, ""));
  u.lang = "pt-BR"; u.rate = TTS_RATE; u.pitch = 0.95;
  const vs = window.speechSynthesis.getVoices();
  const chosen = vs.find(function (v) { return v.name === voiceSel.value; }) || vs.find(function (v) { return /pt[-_]BR/i.test(v.lang) && isAntonio(v); }) || vs.find(function (v) { return /pt[-_]BR/i.test(v.lang); });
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
function resize2d() {
  // NUNCA zerar o canvas: durante o rerun do Streamlit o
  // iframe pode medir 0x0 por um instante, e atribuir
  // cv.width/height LIMPA o canvas 2D. Um resize nesse
  // momento zerava W/H e deixava olho/robô pretos para
  // sempre (desenhos com R = 0 são invisíveis, sem erro).
  // Só aplica o tamanho quando ele é válido; senão mantém
  // o último tamanho bom (o frame() mede de novo no próximo
  // frame, até recuperar).
  const d = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (w < 10 || h < 10) return;
  W = w; H = h; cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0);
}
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
function ptrXY(e) { const r = ((avatar === "sphere") ? document.getElementById("three-box") : cv).getBoundingClientRect(); ptr.x = e.clientX - r.left; ptr.y = e.clientY - r.top; ptr.active = true; ptr.last = performance.now(); }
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


// ---- ZEUS CYBERPUNK (fala de verdade) ----
// Cabeça futurista em Canvas 2D (mesmo estilo de drawEye /
// drawRobot, sem Three.js, sem foto de fundo): rosto humano,
// barba branca longa, louro dourado, olhos ciano que seguem
// o mouse e piscam, boca que abre e fecha falando, águia no
// ombro, raios DESCENDO no céu. Adaptada da cara do
// AVATAR_HTML v8 (confirmada ao vivo em 2026-12-06); a boca
// segue o estado do Zeus: falando = abre/fecha rápido, com
// a garantia de ensureSpeakingFor (4-30s após cada resposta).
let zcbBolt = null, zcbBoltNext = 0;
let zcbBolt2 = null, zcbBolt2Next = 600;
function zcbNewBolt() {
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
function zcbDrawBolt(b, yTop, yBot, alpha) {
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
function drawZeusCyber(t) {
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
  if (!zcbBolt || now > zcbBolt.next) { zcbBolt = zcbNewBolt(); }
  if (!zcbBolt2 || now > zcbBolt2.next) { zcbBolt2 = zcbNewBolt(); }
  if (zcbBolt) zcbDrawBolt(zcbBolt, -10, H * 0.55, 0.95);
  if (zcbBolt2) zcbDrawBolt(zcbBolt2, -10, H * 0.45, 0.7);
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
  // --- HUD (sem o círculo/elipse ao redor do rosto: removido a pedido do Danilo, 2026-12-06) ---
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = ac; ctx.textAlign = "left";
  ctx.fillText("ZEUS // CYBERPUNK", 12, H - 34);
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

}
function applyAvatar() {
  document.getElementById("title").textContent = TITLES[avatar] || TITLES.zeus_cyber;
  box.style.display = (avatar === "sphere") ? "block" : "none";
  cv.style.display = (avatar === "sphere") ? "none" : "block";
  if (sphereGroup) sphereGroup.visible = (avatar === "sphere");
  // Ao voltar para a esfera, restaura a câmera padrão (0, 0, 6).
  if (avatar === "sphere" && camera) { try { camera.position.set(0, 0, 6); } catch (e) {} }
  onResize(); setTimeout(onResize, 300);
}
window.addEventListener("resize", onResize); onResize(); setTimeout(onResize, 300); setTimeout(onResize, 1000);

let last = performance.now(); const t0 = last;
// Correção avatar 3D (trava no Streamlit): o loop rodava a 60fps para
// sempre, mesmo com a aba escondida, e cada rerun criava um novo
// contexto WebGL sem descartar o anterior. Agora: ~30fps, pausa com
// document.hidden / fora da tela (IntersectionObserver) e dispose
// no beforeunload.
let __zeusFrameId = 0, __zeusLastRender = 0, __zeusVisible = true;
// Observa o <body>, não o #three-box: o box fica
// display:none nos avatares 2D (olho/robô/cabeça), e um
// observer sobre ele marcaria o avatar como "fora da
// tela" e pararia o loop justo com o desenho 2D na tela.
// O body só some quando o iframe inteiro sai da tela.
if ("IntersectionObserver" in window) { try { new IntersectionObserver(function (es) { __zeusVisible = !!(es[0] && es[0].isIntersecting); }).observe(document.body); } catch (e) {} }
window.addEventListener("beforeunload", function () { try { cancelAnimationFrame(__zeusFrameId); } catch (e) {} try { if (renderer) renderer.dispose(); } catch (e) {} });
function frame(now) {
  __zeusFrameId = requestAnimationFrame(frame);
  if (document.hidden || !__zeusVisible) { last = now; return; }
  if (now - __zeusLastRender < 33) { return; }
  __zeusLastRender = now;
  const dt = Math.min(0.1, (now - last) / 1000); last = now; const t = (now - t0) / 1000;
  updateCommon(now, dt, t);
  // Se o canvas 2D ficou sem tamanho (resize durante o
  // rerun), mede de novo todo frame até recuperar — sem
  // isso, olho/robô desenhavam com W/H = 0 (invisível).
  if (W < 10 || H < 10) resize2d();
  if (avatar === "sphere") {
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
      if (avatar === "eye") drawEye(t); else if (avatar === "robot") drawRobot(t); else drawZeusCyber(t); // fallback: cabeça cyberpunk, nunca o robô
    } catch (err) {
      // Nunca travar no frame anterior: mostra o
      // erro no título e tenta de novo no próximo frame.
      try { document.getElementById("title").textContent = "[ ZEUS — ERRO ] " + (err && err.message ? err.message : String(err)); } catch (e2) {}
      try { if (typeof console !== "undefined" && console.error) console.error("[zeus]", err); } catch (e3) {}
    }
  }
}
requestAnimationFrame(frame);
</script>
</body>
</html>
"""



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


# 4 avatares no seletor: a cabeça Zeus Cyberpunk (fala) (padrão),
# a esfera 3D, o olho e o robô. A estátua ("Zeus Mitologia 3D
# com raios") foi removida a pedido do Danilo (imagem azulada,
# chapada); os outros Zeus (rosto antigo, 3D antigo, animado)
# continuam fora. A imagem estática ("Zeus Mitológico (imagem)")
# NÃO volta: o Danilo rejeitou imagem parada.
AVATAR_MAP = {
    "Zeus Cyberpunk (fala)": "zeus_cyber",
    "Esfera 3D (Cyberpunk)": "sphere",
    "Olho Cibernético": "eye",
    "Robô Digital": "robot",
}


# Rótulos curtos dos botões rápidos de troca de avatar.
_ZF_ROTULOS_RAPIDOS = {
    "Zeus Cyberpunk (fala)": "Cyberpunk",
    "Esfera 3D (Cyberpunk)": "Esfera",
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


# Avatar PADRÃO do topo: Zeus Cyberpunk (fala). O usuário pode
# trocar pelo selectbox na sidebar (session_state "avatar_sel");
# sem escolha, cai neste padrão.
ZEUS_AVATAR_FIXO = "Zeus Cyberpunk (fala)"


def render_avatar_voice(avatar_key, silence_s, stt_engine, tts_engine, voz, tts_rate):
    # O hash do HTML vai na key do componente também: quando o
    # AVATAR_HTML mudar, o Streamlit cria uma INSTÂNCIA NOVA do
    # componente (iframe novo), em vez de reutilizar o iframe
    # antigo com o JS antigo e só mandar novos args para ele.
    _html_hash = hashlib.md5(AVATAR_HTML.encode("utf-8")).hexdigest()[:10]
    # Compat: sessões antigas guardavam avatar_audio como uma
    # string base64 única; o formato novo é lista de pedaços.
    if isinstance(st.session_state.get("avatar_audio"), str):
        st.session_state.avatar_audio = [st.session_state.avatar_audio]
    # DRENO da fala em pedaços: depois que a resposta chega, só o
    # PRIMEIRO pedaço é sintetizado na hora (a primeira fala começa
    # rápido); os demais pedaços são sintetizados um por rerun e
    # anexados a avatar_audio, e o JS os enfileira sem reiniciar o
    # que já toca (audio_id sobe a cada pedaço novo). Cada rerun
    # tira um pedaço da fila, então a cadeia sempre termina.
    _pendentes = st.session_state.get("avatar_audio_pendentes") or []
    if _pendentes:
        _voz_p = st.session_state.get("avatar_audio_voz", voz)
        _rate_p = st.session_state.get("avatar_audio_rate", tts_rate)
        _mp3_p = _edge_sintetizar_pedaco(_pendentes[0], _voz_p, _rate_p)
        if _mp3_p:
            _lista = list(st.session_state.get("avatar_audio") or [])
            _lista.append(base64.b64encode(_mp3_p).decode())
            st.session_state.avatar_audio = _lista
            st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
        st.session_state.avatar_audio_pendentes = _pendentes[1:]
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
        audio_b64=(st.session_state.get("avatar_audio") or [None])[0],
        audio_list=st.session_state.get("avatar_audio"),
        audio_id=st.session_state.get("avatar_audio_id", 0),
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
        pendentes = []
        if texto and tts_engine == "edge" and not resposta.startswith(("❌", "⚠️")):
            # Fala a resposta INTEIRA, sem o corte de 700 caracteres:
            # sintetiza só o primeiro pedaço agora (primeira fala
            # rápida) e deixa o resto para o dreno acima. Se o
            # primeiro pedaço falhar, audio fica None e o JS cai
            # para a voz do navegador com o texto completo.
            _pedacos = _dividir_em_frases(_limpar_para_fala(resposta))
            if _pedacos:
                _mp3_0 = _edge_sintetizar_pedaco(_pedacos[0], voz, tts_rate)
                if _mp3_0:
                    audio = [base64.b64encode(_mp3_0).decode()]
                    pendentes = _pedacos[1:]
        st.session_state.avatar_reply = resposta
        st.session_state.avatar_reply_id = ev["id"]
        st.session_state.avatar_audio = audio
        st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
        st.session_state.avatar_audio_pendentes = pendentes
        st.session_state.avatar_audio_voz = voz
        st.session_state.avatar_audio_rate = tts_rate
        st.session_state.avatar_transcript = texto if veio_de_audio else ""
        st.rerun()
    elif st.session_state.get("avatar_audio_pendentes"):
        # Ainda há pedaços para sintetizar: novo rerun drena o
        # próximo (o componente já recebeu a lista atualizada).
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

_ZF_PROTEGIDOS = {"banco/zeus_chat.db", "memoria/fatos.json",
                  "memoria/historico_trades.json", "memoria/estado_trade.json",
                  "memoria/lote_atual.json", "memoria/estudos_mercado.json"}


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
    # REGRA B2 (§7.1): portão antes de qualquer put.
    try:
        from zeus_b2_regra import pode_gravar as _regrar
        _ok, _motivo = _regrar(chave, tamanho_bytes=len(body))
        if not _ok:
            return False, f"Recusado pela REGRA B2: {chave} ({_motivo})"
    except Exception:
        pass
    _zf_b2_exec(lambda s3, b: s3.put_object(Bucket=b, Key=chave, Body=body, ContentType=ctype))
    return True, f"Salvo no B2: {chave}"


def zf_b2_get_v2(chave: str) -> bytes:
    # REGRA B2 (B2 v2): portão de leitura no funil — antes de qualquer
    # rede. Recusa levanta RuntimeError com o motivo. Contratos
    # preservados: _zf_trader_b2_get distingue FileNotFoundError
    # (ausente) de erro (None) — a recusa é erro, não ausência;
    # zf_b2_ler_csv_candles tenta o próximo candidato em qualquer
    # exceção; _zf_pendencias_candidatos devolve None em erro. Os 2
    # fallbacks do leitor de CSVs (binance/<SIM>_<ITV>_ultimo.csv,
    # candles/<SIM>_<ITV>.csv) estão na allowlist. A Fase C
    # (_grafico_b2_json) lê só chaves allowlist (estudos_mercado,
    # posicoes_abertas, historico_trades) — o portão não a quebra.
    # Sem o módulo, segue o comportamento antigo (fail-open, M6).
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(chave)
        if not _ok:
            raise RuntimeError("REGRA B2: download recusado: %s (%s)"
                               % (chave, _motivo))
    except RuntimeError:
        raise
    except Exception:
        pass
    # REGRA B2 (E-20): orçamento — cada GET conta; ao bater a fatia do
    # app (300/dia), degrada até as 21:00.
    try:
        from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
        _orc_reg("app", log_fn=log)
    except Exception:
        pass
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
    # REGRA B2 (E-20): TTL 120 s, 900 s quando o app estourou a fatia.
    try:
        from zeus_b2_regra import orcamento_degradado as _orc_deg
        _ttl_mem = 900 if _orc_deg("app") else 120
    except Exception:
        _ttl_mem = 120
    cache = st.session_state.get("_zf_mem_cache")
    if cache and not forcar and (time.time() - cache["ts"] < _ttl_mem):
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
# TRADER: ESTADO PARA O CHAT (SO LEITURA DO B2) -- DEFINIDO AQUI DE
# PROPOSITO, ANTES DA CHAMADA DO CHAT (render_avatar_voice), como as
# Camadas 1 e 2: o wrapper processar_prompt e _zf_nl_responder usam
# _zf_trader_estado_comando, e o chat roda antes das funcoes definidas
# no final do arquivo existirem (o mesmo motivo que fez mover as
# Camadas 1 e 2 para ca: NameError). NAO MOVER para depois do chat.
# O app NAO opera: saldo, posicoes abertas e motivos da ultima hora
# so existem ao vivo no Telegram; aqui tudo vem do ultimo estado
# salvo no B2, com a hora da leitura e o aviso de frescor.
# ============================================================


def _zf_trader_b2_get(chave):
    """Adaptador b2_get(chave) -> bytes|None para zeus_trader_estado.

    zf_b2_get_v2 levanta FileNotFoundError (chave ausente, confirmada
    pelo S3 como NoSuchKey/404) ou RuntimeError (sem credenciais / erro
    de rede). FileNotFoundError PROPAGA: o modulo distingue "chave
    ausente" (arquivo nunca escrito -- historico vazio, sem regras)
    de "nao sei" e responde com o vazio honesto, nunca com erro. So
    as demais excecoes viram None ("nao sei"). So leitura: nunca
    escreve no B2."""
    try:
        return zf_b2_get_v2(chave)
    except FileNotFoundError:
        raise
    except Exception:
        return None


def _zf_trader_estado_comando(acao, argumento=None):
    """Despachante dos comandos de estado do trader no app (espelho do
    _tg_trader_comando do bot, mas SO B2: nunca as funcoes embutidas do
    app, nunca a Binance). Devolve sempre uma string em pt-BR; nunca
    levanta. Acoes: saldo, posicoes, trades, regras, motivos, resumo."""
    acao = (acao or "").strip().lower()
    if acao not in ("saldo", "posicoes", "trades", "regras", "motivos", "resumo"):
        return "Não entendi o comando do trader. Tente `zeus ajuda` para ver os comandos."
    if not ZEUS_TRADER_ESTADO_OK or _zf_trader_estado_mod is None:
        return ("❌ O estado do trader não está disponível aqui agora "
                "(módulo indisponível).")
    try:
        snap = _zf_trader_estado_mod.coletar_snapshot_b2(_zf_trader_b2_get)
        return _zf_trader_estado_mod.responder_snapshot(snap, acao)
    except Exception:
        return "❌ Não consegui ler o estado do trader no B2 agora. Tente de novo em instantes."

_ZF_PAINEL_TTL_SEM_POSICAO_SEG = 300
_ZF_PAINEL_TTL_COM_POSICAO_SEG = 60


def _zf_painel_json(chave):
    """(status, JSON) do B2 via _zf_trader_b2_get (zf_b2_get_v2).

    status: "ok" (leu), "ausente" (o B2 confirmou que a chave nao
    existe) ou "falha" (nao deu para saber — cap, rede, JSON invalido).
    Nunca levanta, nunca escreve. So leitura. Quem chama distingue
    "nao existe" de "nao conseguiu ler" pelo status — nunca pelo None.
    """
    try:
        raw = _zf_trader_b2_get(chave)
    except FileNotFoundError:
        return "ausente", None
    except Exception:
        return "falha", None
    if raw is None:
        return "falha", None
    try:
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8")
        return "ok", json.loads(raw)
    except Exception:
        return "falha", None


def _zf_painel_trader_bloco(forcar=False):
    """(bloco_dict, texto_bloco): o painel do trader em cache
    (session_state). TTL 300 s sem posicao aberta, 60 s com posicao
    aberta (REGRA-B2 §4.3). 4 GETs por janela, no maximo — painel e
    chat compartilham o mesmo cache. Sem o modulo ou sem leitura,
    devolve ({}, '') e quem chama degrada com graca."""
    if not ZEUS_PAINEL_TRADER_OK or _zf_painel_mod is None:
        return {}, ""
    try:
        agora = time.time()
        cache = st.session_state.get("_zf_painel_trader") or {}
        tem_posicao = bool((cache.get("bloco") or {}).get("posicao_aberta"))
        ttl = (_ZF_PAINEL_TTL_COM_POSICAO_SEG if tem_posicao
               else _ZF_PAINEL_TTL_SEM_POSICAO_SEG)
        if (not forcar and isinstance(cache.get("bloco"), dict)
                and cache.get("texto")
                and (agora - float(cache.get("ts") or 0)) < ttl):
            return cache["bloco"], cache["texto"]
        _st_est, estudos = _zf_painel_json("memoria/estudos_mercado.json")
        _st_vivo, vivo = _zf_painel_json("memoria/posicoes_abertas.json")
        _st_hist, historico = _zf_painel_json("memoria/historico_trades.json")
        _st_estd, estado = _zf_painel_json("memoria/estado_trade.json")
        bloco = _zf_painel_mod.montar_bloco(estudos, vivo, historico,
                                            estado, agora=agora, leitura={
                                                "estudos": _st_est,
                                                "vivo": _st_vivo,
                                                "historico": _st_hist,
                                                "estado": _st_estd})
        texto = _zf_painel_mod.formatar_bloco(bloco)
        st.session_state["_zf_painel_trader"] = {
            "bloco": bloco, "texto": texto, "ts": agora}
        return bloco, texto
    except Exception:
        return {}, ""


def _zf_leque_diagnostico():
    """{existe, ancora, segunda, segunda_motivo} do leque no B2, pelo
    cache do painel (zero GET extra). Para o diagnostico do seletor."""
    try:
        bloco, _ = _zf_painel_trader_bloco()
        lq = (bloco or {}).get("leque") or {}
        return {"existe": bool(lq.get("existe")),
                "ancora": lq.get("ancora") or "BTCUSDT",
                "segunda": lq.get("segunda"),
                "segunda_motivo": lq.get("segunda_motivo"),
                "leitura": (bloco.get("leitura") or {}).get("estudos")}
    except Exception:
        return {"existe": None, "ancora": "BTCUSDT",
                "segunda": None, "segunda_motivo": None,
                "leitura": "falha"}


def _zf_trader_estado_acao(texto):
    """Acao de leitura do trader ("saldo"|"posicoes"|"trades"|"regras"|
    "motivos"|"resumo") ou None.

    Segunda chance sem depender do modulo de intencoes: usa o detector
    quando ele existe e, se ele nao reconhecer, os padroes curtos de
    estado abaixo (os mesmos do guarda _zf_trader_estado_eh_pergunta).
    Perguntas sobre resultados, ganhos/perdas e historico de trades
    sao estado -- nunca analise tecnica. Pedidos de ordem nunca casam
    aqui (o detector devolve trader_ordem_recusada, que nao esta no
    mapa, e nenhum padrao abaixo casa com "compra bitcoin").
    """
    try:
        det = _nl_detectar_intencao(texto) if ZEUS_INTENCOES_OK and _nl_detectar_intencao is not None else None
    except Exception:
        det = None
    if isinstance(det, dict):
        _acao = {
            "trader_saldo": "saldo",
            "trader_posicoes": "posicoes",
            "trader_trades": "trades",
            "trader_regras": "regras",
            "trader_motivos": "motivos",
            "trader_resumo": "resumo",
        }.get(str(det.get("intencao") or ""))
        if _acao:
            return _acao
    # Fallback: padroes curtos sobre o texto normalizado (minusculas,
    # sem acento). Ordem: motivos, saldo, posicoes, trades, regras,
    # resumo -- a mesma do fallback do bot (_tg_trader_nl_acao).
    try:
        n = _zf_norm_txt(texto or "")
    except Exception:
        return None
    _m_cmd = re.match(r"^zeus (saldo|posicoes|trades|regras|resumo trader|"
                      r"resumo do trader|por que nao entrou|por que nao entra)\b", n)
    if _m_cmd:
        _cmd = _m_cmd.group(1)
        if _cmd.startswith("por que"):
            return "motivos"
        if _cmd.startswith("resumo"):
            return "resumo"
        return _cmd
    if re.search(r"\bpor que nao (entrou|entra|ta operando|esta operando)\b", n):
        return "motivos"
    if re.search(r"\bsaldo\b|\bquanto .* tenho na binance\b", n):
        return "saldo"
    if re.search(r"\bposic\w* abert\w*\b|\bta aberto agora\b|\besta aberto agora\b", n):
        return "posicoes"
    _trades = (
        r"\bquantos trades\b", r"\bmeus trades\b", r"\bultimos trades\b",
        r"\btrades hoje\b", r"\btrades de hoje\b",
        r"\bcomo foram meus trades\b",
        r"\bme mostra\b.{0,40}\btrades\b", r"\bmostra\b.{0,30}\btrades?\b",
        r"\b(como|quantos|me diz|me fala|me conta)\b.{0,40}\btrades?\b",
        r"\btrades?\b.{0,30}\b(ficaram|foram|estao|tiveram)\b",
        r"\btrades (de )?(ontem|essa semana|esse mes)\b",
        r"\bqual o resultado de hoje\b", r"\bresultado de hoje\b",
        r"\bresultado do dia\b",
        r"\bresultados?\b.{0,35}\b(trades?|minhas|meus)\b",
        r"\bmeus resultados\b",
        r"\b(ganhos e perdas|perdas e ganhos)\b",
        r"\b(meus|minhas) (ganhos|perdas|lucros?|prejuizos?|resultados?)\b",
        r"\b(soma|somar|some)\b.{0,30}\b(ganhos|perdas|lucro|trades?)\b",
        r"\b(ganhei|perdi)\b.{0,30}\b(trades?|trader|binance)\b",
        r"\b(trades?|trader|binance)\b.{0,30}\b(ganhei|perdi|ganhos|perdas|lucro|prejuizo)\b",
        r"\b(ganhos|perdas|lucro|prejuizo)\b.{0,25}\b(trades?|trader|binance|hoje|ontem|mes|semana)\b",
        r"\bquanto (eu )?(ganhei|perdi)\b.{0,30}\b(trades?|trader|binance)\b",
        r"\bhistorico\b.{0,30}\btrades?\b",
        r"\btrades?\b.{0,25}\bhistorico\b",
        r"\bhistorico (do|da|de|das|dos) (trader|trade)\b",
    )
    if any(re.search(p, n) for p in _trades):
        return "trades"
    if re.search(r"\bregras aprendidas\b", n):
        return "regras"
    if re.search(r"\bresumo (do |da )?(trader|trade|dos trades)\b|\bcomo (esta|ta) o trader\b", n):
        return "resumo"
    return None


def _zf_trader_estado_eh_pergunta(texto):
    """True quando a frase pede o ESTADO do trader (numeros reais), nao
    analise tecnica de candles. Usado pelo interceptador de roteamento
    para nao sequestrar essas perguntas para o modo trader/B2."""
    try:
        det = _nl_detectar_intencao(texto) if ZEUS_INTENCOES_OK and _nl_detectar_intencao is not None else None
    except Exception:
        det = None
    if isinstance(det, dict) and str(det.get("intencao") or "").startswith("trader_"):
        return True
    # Fallback sem o modulo de intencoes (ou sem reconhecimento): os
    # padroes curtos de _zf_trader_estado_acao -- inclui resultados,
    # ganhos/perdas e historico, para o interceptador nao desviar essas
    # perguntas para a analise tecnica.
    try:
        return _zf_trader_estado_acao(texto) is not None
    except Exception:
        return False


# ============================================================
# SPOTIFY PELO CHAT -- DEFINIDO AQUI, DE PROPOSITO, ANTES DA
# CHAMADA DO CHAT (render_avatar_voice, no fluxo principal
# logo abaixo). Mesmo padrao das PRs #13/#47 (processar_prompt):
# o Python resolve o nome global no momento da CHAMADA, e o
# chat executava ANTES destas definicoes -- "zeus toca ..."
# caia em NameError. O `import re as _re_zf` vem junto porque
# _zf_spotify_comando usa _re_zf e o import original ficava
# DEPOIS da chamada do chat. NAO MOVER este bloco para depois
# da chamada do chat.
# ============================================================
import re as _re_zf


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
            scope="user-modify-playback-state user-read-playback-state playlist-read-private user-library-read playlist-read-collaborative",
            cache_path=None,
        )
        token_info = auth_manager.refresh_access_token(refresh_token)
        sp = sp_mod.Spotify(auth=token_info["access_token"])

        # Busca precisa de faixa (incidente 07/12/2026 ~17:25: "Um Quilo"
        # de Poesia Acustica tocou uma faixa da Ana Castela). Antes:
        # sp.search(q=nome_musica, limit=1) e tracks[0] sem verificar
        # nada — igual a _tg_spotify_tocar() do bot. Agora: busca
        # qualificada track:"titulo" artist:"artista" (quando a frase
        # traz o artista) + busca livre (limit=5 cada), pontua os
        # candidatos (_zf_spotify_escolher_faixa) e so toca com bom
        # match; sem bom match, pergunta qual faixa (1/2/3) em vez de
        # tocar a errada. Falha de busca nas duas tentativas mantem a
        # mensagem de erro antiga.
        titulo, artista = _zf_spotify_dividir_titulo_artista(nome_musica)
        itens, vistos = [], set()
        erro_busca = None

        def _coletar(q):
            nonlocal erro_busca
            try:
                r = sp.search(q=q, limit=5, type="track")
                for it in (r.get("tracks", {}) or {}).get("items", []) or []:
                    uri = (it or {}).get("uri")
                    if uri and uri not in vistos:
                        vistos.add(uri)
                        itens.append(it)
            except Exception as e:
                erro_busca = e

        if artista:
            _coletar('track:"%s" artist:"%s"' % (titulo, artista))
        _coletar(nome_musica)
        if not itens:
            if erro_busca is not None:
                return _zf_spotify_erro(erro_busca)
            return f"Nenhuma faixa encontrada para {nome_musica}."
        escolhida, top3 = _zf_spotify_escolher_faixa(nome_musica, itens)
        if escolhida is None:
            _zf_spotify_pendente_guardar(top3, nome_musica)
            return _zf_spotify_pergunta_faixa(nome_musica, top3)

        track = escolhida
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
            _zf_spotify_tentar(sp.start_playback, device_id=dev_id,
                               uris=[track["uri"]])
            artista = track["artists"][0]["name"] if track.get("artists") else "desconhecido"
            return f"Tocando agora: {track['name']} - {artista}"
        except Exception as e:
            return _zf_spotify_erro(e)
    except Exception as e:
        return _zf_spotify_erro(e)


# ------------------------------------------------------------
# SPOTIFY PELO CHAT (reutiliza as MESMAS funcoes do painel da
# sidebar: zf_tocar_musica + cliente spotipy via SpotifyOAuth).
# O painel continua com a sua copia aninhada _zf_sp_cli(); aqui
# fica a versao em nivel de modulo para o chat (mesmos segredos,
# mesmo scope, mesmo fluxo de refresh). Sem gate CONFIRMAR:
# reproducao e comando direto e reversivel do usuario.
# Nunca levanta erro: devolve sempre uma string em pt-BR.
# ------------------------------------------------------------
_ZF_SPOTIFY_SCOPE = "user-modify-playback-state user-read-playback-state playlist-read-private user-library-read playlist-read-collaborative"
_ZF_SPOTIFY_REDIRECT_URI_PADRAO = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"
_ZF_SPOTIFY_SEM_CREDENCIAL = (
    "O Spotify ainda não foi conectado ao Zeus. Autorize uma vez e tente de novo."
)
# Sem o escopo novo (playlist-read-private / user-library-read) o
# refresh token atual NAO da acesso ao conteudo privado: o codigo
# detecta o 403 de escopo insuficiente e responde com esta mensagem
# honesta em vez de inventar ou quebrar. O acesso pleno so vem
# depois da re-autorizacao do Danilo com o escopo ampliado (o novo
# refresh token); ate la, playlists publicas e albuns continuam
# funcionando com o token atual.
_ZF_SPOTIFY_SEM_ESCOPO_PRIVADO = (
    "Não tenho acesso às suas playlists privadas nem às suas músicas "
    "curtidas — o Spotify precisa ser re-autorizado com o acesso a "
    "conteúdo privado. Playlists públicas e álbuns continuam funcionando."
)
_ZF_SPOTIFY_PASSO_VOLUME = 10


def _zf_spotify_segredo(chave: str, padrao: str = "") -> str:
    """Le um segredo do Spotify: _secret() -> st.secrets -> ambiente.

    Mesmo caminho do _ler_segredo interno de zf_tocar_musica().
    """
    fn_sec = globals().get("_secret")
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
    import os as _os_sp
    return _os_sp.environ.get(chave, padrao)


def _zf_spotify_cliente():
    """Cliente spotipy pronto (ou None sem credencial / sem biblioteca).

    Mesma fabrica do _zf_sp_cli() aninhado na sidebar: SpotifyOAuth com
    cache_path=None + refresh_access_token a cada uso, mesmo scope.
    """
    sp_mod = globals().get("spotipy")
    auth_cls = globals().get("SpotifyOAuth")
    if not sp_mod or not auth_cls:
        try:
            import spotipy as _sp_mod
            from spotipy.oauth2 import SpotifyOAuth as _auth_cls
            sp_mod, auth_cls = _sp_mod, _auth_cls
        except Exception:
            return None
    client_id = _zf_spotify_segredo("SPOTIFY_CLIENT_ID")
    client_secret = _zf_spotify_segredo("SPOTIFY_CLIENT_SECRET")
    refresh_token = _zf_spotify_segredo("SPOTIFY_REFRESH_TOKEN")
    redirect_uri = _zf_spotify_segredo(
        "SPOTIFY_REDIRECT_URI", _ZF_SPOTIFY_REDIRECT_URI_PADRAO)
    if not (client_id and client_secret and refresh_token):
        return None
    try:
        auth_manager = auth_cls(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=_ZF_SPOTIFY_SCOPE,
            cache_path=None,
        )
        token_info = auth_manager.refresh_access_token(refresh_token)
        return sp_mod.Spotify(auth=token_info["access_token"])
    except Exception:
        return None


def _zf_spotify_dispositivo(sp):
    """Dispositivo para tocar: o de session_state (zf2_dev_id) se valido,
    senao o ativo, senao o primeiro da lista. Mesmo criterio de
    zf_tocar_musica() (o gancho _zf_sp_device nao existe em lugar
    nenhum do app, entao nao e usado aqui)."""
    try:
        devs = sp.devices().get("devices", [])
    except Exception:
        return None
    if not devs:
        return None
    try:
        escolhido = st.session_state.get("zf2_dev_id") if "st" in globals() else None
    except Exception:
        escolhido = None
    if escolhido and any(d.get("id") == escolhido for d in devs):
        return escolhido
    ativo = next((d.get("id") for d in devs if d.get("is_active")), None)
    return ativo or devs[0].get("id")


def _zf_spotify_volume_atual(sp):
    """Volume atual (0-100): do dispositivo em reproducao; senao do
    session_state (zf_sp_vol, igual a sidebar); senao 50."""
    try:
        pb = sp.current_playback()
        if isinstance(pb, dict) and isinstance(pb.get("device"), dict):
            vol = pb["device"].get("volume_percent")
            if vol is not None:
                return int(vol)
    except Exception:
        pass
    try:
        return int(st.session_state.get("zf_sp_vol", 50))
    except Exception:
        return 50


def _zf_spotify_sem_escopo(e):
    """True se o erro for falta de escopo OAuth (403 "Insufficient
    client scope" do Spotify): o token atual nao cobre o endpoint
    (playlists privadas / musicas curtidas). Nao confunde com o 403
    de Premium, que nao menciona escopo."""
    if getattr(e, "http_status", None) != 403:
        return False
    texto = str(e).upper()
    return "SCOPE" in texto or "INSUFFICIENT" in texto


def _zf_spotify_normalizar(nome):
    """Normaliza um nome para comparar playlists: minusculas, sem
    acentos, espacos colapsados ("Rock Anos 80" == "rock anos 80")."""
    import unicodedata as _ud
    txt = _ud.normalize("NFD", str(nome or "").lower())
    txt = "".join(c for c in txt if _ud.category(c) != "Mn")
    return " ".join(txt.split())


# -- Erro transitorio do Spotify (429/502/5xx/MaxRetryError) --
# O caso ao vivo (17:19): "http status: 429, code: -1 - .../play:
# Max Retries, reason: too many 502 error responses" — o 429/code -1
# e a convencao do spotipy para o MaxRetryError do urllib3; os erros
# reais foram 502 repetidos do api.spotify.com. Instabilidade do lado
# do Spotify, NAO 403, NAO Premium, NAO escopo.
_ZF_SPOTIFY_TRANSITORIO_STATUS = (429, 500, 502, 503, 504)
_ZF_SPOTIFY_MSG_TRANSITORIO = (
    "O Spotify está instável/lento no momento (erro temporário) — "
    "tenta de novo em instantes.")
_ZF_SPOTIFY_MSG_RECUSADO_403 = (
    "O Spotify recusou este comando (erro 403). Se continuar, tente "
    "re-autorizar o Spotify e tente de novo.")


def _zf_spotify_transitorio(e):
    """True se o erro do spotipy for transitorio (vale a pena tentar
    de novo): 429/5xx, code -1 (convencao do spotipy para o
    MaxRetryError do urllib3) ou texto de erro temporario. Um 403/404
    nunca e transitorio."""
    codigo = getattr(e, "http_status", None)
    if codigo in _ZF_SPOTIFY_TRANSITORIO_STATUS:
        return True
    if getattr(e, "code", None) == -1:
        return True
    texto = str(e).upper()
    return any(_m in texto for _m in (
        "MAX RETRIES", "TOO MANY 502", "BAD GATEWAY",
        "SERVICE UNAVAILABLE", "GATEWAY TIMEOUT",
        "TOO MANY REQUESTS", "TEMPORARY", "TIMEOUT",
        "CONNECTION ERROR", "CONNECTION RESET"))


def _zf_spotify_tentar(funcao, *args, **kwargs):
    """Executa uma chamada ao Spotify com retry curto em erro
    transitorio: ate 2 novas tentativas (espera ~1s e ~2s; no maximo
    ~3s a mais). Erro definitivo (403/404/...) nao retenta: volta na
    hora. Devolve o retorno da chamada ou levanta a ultima excecao.
    O spotipy ja retenta internamente contra 502s (e a demora ao vivo
    — 'troca o CD' funcionou, mas devagar); este retry e curto e
    limitado de proposito, para nao empilhar espera silenciosa."""
    _ultimo = None
    for _tentativa in range(3):
        try:
            return funcao(*args, **kwargs)
        except Exception as e:
            _ultimo = e
            if not _zf_spotify_transitorio(e) or _tentativa >= 2:
                raise
            time.sleep(1.0 if _tentativa == 0 else 2.0)
    raise _ultimo


def _zf_spotify_erro(e):
    """Mensagem curta em pt-BR para um erro do spotipy.

    A ordem importa: (1) sem aparelho ativo — inclui o 403 'No active
    device found', que o Spotify devolve as vezes no lugar do 404;
    (2) erro transitorio (429/502/5xx/MaxRetryError) — instabilidade
    do Spotify, nunca Premium; (3) Premium, SO quando o erro diz
    Premium (403 PREMIUM_REQUIRED); (4) outro 403 — recusado, sem
    inventar motivo. Antes, QUALQUER 403 virava 'precisa do Premium':
    foi assim que o volume, que falhava por outro motivo, ganhou a
    mensagem mentirosa ao vivo (a conta e Premium e o play funciona).
    """
    codigo = getattr(e, "http_status", None)
    texto = str(e)
    texto_up = texto.upper()
    if (codigo == 404 or "NO_ACTIVE_DEVICE" in texto_up
            or "NO ACTIVE DEVICE" in texto_up):
        return "Nenhum aparelho ativo. Abra o Spotify e dê play em algo primeiro."
    if _zf_spotify_transitorio(e):
        return _ZF_SPOTIFY_MSG_TRANSITORIO
    if "PREMIUM" in texto_up:
        return "O controle da reprodução precisa do Spotify Premium."
    if codigo == 403:
        return _ZF_SPOTIFY_MSG_RECUSADO_403
    return "Erro do Spotify: %s" % texto[:150]


# --- Busca precisa de faixa (incidente 07/12/2026 ~17:25: "Um Quilo"
# de Poesia Acustica tocou uma faixa da Ana Castela) -------------------
# Antes, _zf_spotify_tocar buscava q=termo, limit=1 e tocava tracks[0]
# sem verificar nada: no ranking de busca livre a popularidade manda
# e o artista pedido nem entrava na busca. Agora: 1) o termo e dividido
# em (titulo, artista) quando a frase traz o artista ("X de Y",
# "X do/da Y", "X e/e Y", "X - Y", "X, Y"); 2) busca qualificada
# track:"titulo" artist:"artista" (limit=5) + busca livre (limit=5);
# 3) cada candidato e pontuado por titulo e artista e so toca com bom
# match; 4) sem bom match, pergunta qual faixa (1/2/3) em vez de tocar
# a errada. Espelho em bot_telegram_loop.py (_tg_spotify_*). Nao mexe
# em volume nem em _zf_spotify_erro/_zf_spotify_tentar (PR #68, ja no
# main).
_ZF_SPOTIFY_SEPARADORES_ARTISTA = re.compile(
    r"\s+(?:é|e|de|do|da|dos|das)\s+|\s*[-–—,]\s+")
_ZF_SPOTIFY_PENDENTE_CHAVE = "zf_spotify_pendente"
_ZF_SPOTIFY_PENDENTE_TTL_SEG = 600
_ZF_SPOTIFY_ESCOLHA = {"1": 0, "um": 0, "primeira": 0, "primeiro": 0,
                       "2": 1, "dois": 1, "segunda": 1, "segundo": 1,
                       "3": 2, "tres": 2, "terceira": 2, "terceiro": 2}


def _zf_spotify_dividir_titulo_artista(termo):
    """Divide "titulo + artista" ("imagine de john lennon" ->
    ("imagine", "john lennon"); "um quilo e poesia acustica" ->
    ("um quilo", "poesia acustica")). O "e" da fala vira "e" depois
    da normalizacao do detector ("um quilo e poesia acustica" era
    "um quilo E poesia acustica"), por isso " e " tambem separa.
    Sem separador, devolve (termo, None). A divisao e so uma
    tentativa: se a busca qualificada nao achar nada bom, a escolha
    volta a pontuar o termo inteiro como titulo (ver
    _zf_spotify_escolher_faixa), entao titulo com "de"/"e" ("cidade
    de deus", "tom e jerry") nao quebra."""
    termo = (termo or "").strip()
    if not termo:
        return ("", None)
    _cortes = list(_ZF_SPOTIFY_SEPARADORES_ARTISTA.finditer(termo.lower()))
    if not _cortes:
        return (termo, None)
    _m = _cortes[-1]
    _titulo = termo[:_m.start()].strip(" ,-–—")
    _artista = termo[_m.end():].strip(" ,-–—")
    if len(_titulo) < 2 or len(_artista) < 2:
        return (termo, None)
    return (_titulo, _artista)


def _zf_spotify_titulo_limpo(nome):
    """Titulo normalizado para comparar: tira sufixo entre parenteses
    ("Imagine (Remastered)") e " - <versao>" ("Imagine - Remastered
    2010"), que nao fazem parte do titulo pedido."""
    txt = _zf_spotify_normalizar(nome)
    txt = re.sub(r"\s*\([^)]*\)\s*$", "", txt).strip()
    txt = re.sub(r"\s+-\s+(remaster\w*|live|acustic\w*|acoustic\w*|"
                 r"versao\w*|version|edit|remix|radio\w*)\b.*$",
                 "", txt).strip()
    return txt


def _zf_spotify_casa_titulo(pedido, nome):
    """0-100: quao bem o titulo pedido casa com o titulo da faixa.
    100 exato, 80 prefixo (um sentido ou outro), 60 substring,
    50 todas as palavras presentes (fora de ordem)."""
    pedido = _zf_spotify_normalizar(pedido)
    nome = _zf_spotify_normalizar(nome)
    if not pedido or not nome:
        return 0
    if nome == pedido:
        return 100
    if nome.startswith(pedido) or pedido.startswith(nome):
        return 80
    if pedido in nome:
        return 60
    if all(p in nome.split() for p in pedido.split()):
        return 50
    return 0


def _zf_spotify_casa_artista(pedido, faixa):
    """0-100: quao bem o artista pedido casa com os artistas da faixa.
    100 exato, 70 substring ou mesmo conjunto de palavras (ignorando
    "e"/"&"). Sem artista pedido, quem chamou passa None e nem chama."""
    pedido = _zf_spotify_normalizar(pedido)
    if not pedido:
        return 0
    artistas = [_zf_spotify_normalizar(a.get("name") or "")
                for a in (faixa.get("artists") or [])]
    artistas = [a for a in artistas if a]
    if not artistas:
        return 0
    if pedido in artistas:
        return 100
    for a in artistas:
        if len(pedido) >= 4 and pedido in a:
            return 70
        if len(a) >= 4 and a in pedido:
            return 70
    _ignorar = {"e", "&", "and"}
    _ped = [p for p in pedido.split() if p not in _ignorar]
    for a in artistas:
        _art = [p for p in a.split() if p not in _ignorar]
        if _ped and all(p in _art for p in _ped):
            return 70
        if _art and all(p in _ped for p in _art):
            return 70
    return 0


def _zf_spotify_titulo_faz_parte_do_artista(titulo, faixa):
    """True se TODAS as palavras do titulo estao no nome de algum
    artista da faixa: o 'titulo' extraido pela divisao faz parte do
    nome do artista ('simon' em 'Simon & Garfunkel'), nao e um titulo
    de verdade. Usado pela leitura (C) quando o termo foi dividido:
    sem titulo casando, so toca uma faixa do artista se o titulo
    extraido for parte do nome dele — 'um quilo de ana castela'
    (titulo 'um quilo' de verdade, sem faixa com esse titulo) nao
    vira 'Nosso Quadro' so porque a Ana canta."""
    _palavras = _zf_spotify_normalizar(titulo).split()
    if not _palavras:
        return False
    for _a in (faixa.get("artists") or []):
        _art = [q for q in _zf_spotify_normalizar(_a.get("name") or "").split()
                if q not in ("e", "&", "and")]
        if _art and all(q in _art for q in _palavras):
            return True
    return False


def _zf_spotify_escolher_faixa(termo, itens):
    """Escolhe a faixa a tocar entre os candidatos (dicts do Spotify).
    Devolve (faixa_ou_None, top3_para_perguntar). Tres leituras do
    termo, nesta ordem: (A) titulo+artista divididos — toca se o
    titulo casa (>=50) E o artista casa (>=70), ou titulo exato (100)
    com artista parcial (>=50); (B) termo inteiro como titulo exato
    (salva titulo com "de"/"e", ex. "cidade de deus", "tom e jerry");
    (C) termo inteiro como artista (pedido so com o artista, ex.
    "toca marilia mendonca": toca uma faixa DELA, nunca de outro
    artista). Sem bom match em nenhuma leitura, devolve (None, top3)
    e quem chamou pergunta em vez de tocar a errada."""
    titulo, artista = _zf_spotify_dividir_titulo_artista(termo)
    _avaliados = []
    for _it in itens or []:
        if not isinstance(_it, dict) or not _it.get("uri"):
            continue
        _nome = _zf_spotify_titulo_limpo(_it.get("name") or "")
        _pt_a = _zf_spotify_casa_titulo(titulo, _nome) if artista else 0
        _pa_a = _zf_spotify_casa_artista(artista, _it) if artista else 0
        _pt_b = _zf_spotify_casa_titulo(termo, _nome)
        _pa_c = _zf_spotify_casa_artista(termo, _it)
        _avaliados.append((_pt_a, _pa_a, _pt_b, _pa_c, _it))
    if not _avaliados:
        return None, []
    _top3 = [a[4] for a in sorted(
        _avaliados,
        key=lambda a: (max(a[0], a[2]), max(a[1], a[3])),
        reverse=True)[:3]]
    if artista:
        _bons_a = [a for a in _avaliados
                   if (a[0] >= 50 and a[1] >= 70)
                   or (a[0] == 100 and a[1] >= 50)]
        if _bons_a:
            _bons_a.sort(key=lambda a: (a[1], a[0]), reverse=True)
            return _bons_a[0][4], _top3
        # Conflito titulo x artista: o titulo casa com uma faixa e o
        # artista pedido com OUTRA ("um quilo de ana castela": titulo
        # "um quilo" e da Poesia Acustica, "ana castela" e de outra
        # faixa). Nenhuma leitura pode desempatar: pergunta em vez de
        # tocar a errada (nem a leitura C, "uma faixa da Ana", que
        # ignoraria o titulo pedido).
        _titulo_sem_artista = any(a[0] >= 50 and a[1] < 70
                                  for a in _avaliados)
        _artista_sem_titulo = any(a[1] >= 70 and a[0] < 50
                                  for a in _avaliados)
        if _titulo_sem_artista and _artista_sem_titulo:
            return None, _top3
    # (B) termo inteiro como titulo exato (salva titulo com "de"/"e",
    # ex. "cidade de deus", "tom e jerry"); sem artista pedido, o
    # prefixo tambem vale (>=80: "evidencia" toca "Evidencias").
    # Com artista pedido, B fica so no exato: o prefixo ja foi
    # avaliado em (A) com o artista junto.
    _bons_b = [a for a in _avaliados
               if a[2] == 100 or (artista is None and a[2] >= 80)]
    if _bons_b:
        _bons_b.sort(key=lambda a: a[2], reverse=True)
        # Empate de titulo sem artista especificado (rebase sobre
        # a main 036529d8, divergencia 1): o termo tem palavras alem
        # do titulo ('um quilo poesia acustica', sem separador, o
        # artista nao foi extraido) e duas faixas com o MESMO titulo
        # (prefixo, 80) de artistas diferentes empatam. Pela ordem
        # da busca (popularidade) tocaria a errada: pergunta em vez
        # de tocar. Titulo exato (100) nao entra aqui, nem o prefixo
        # do titulo ('evidencia' -> 'Evidencias', termo mais curto
        # que o titulo): ai nao ha palavra sobrando no termo.
        if artista is None and _bons_b[0][2] < 100:
            _topo_b = _bons_b[0][2]
            _empatados = [a for a in _bons_b if a[2] == _topo_b]
            _termo_n = _zf_spotify_normalizar(termo)
            _titulos_empatados = [
                _zf_spotify_titulo_limpo(a[4].get("name") or "")
                for a in _empatados]
            _artistas_empatados = {
                _zf_spotify_normalizar(_a.get("name") or "")
                for a in _empatados
                for _a in (a[4].get("artists") or [])}
            if (len(_empatados) > 1
                    and all(_termo_n.startswith(_t) and _termo_n != _t
                            for _t in _titulos_empatados)
                    and len(_artistas_empatados) > 1):
                return None, _top3
        return _bons_b[0][4], _top3
    _bons_c = [a for a in _avaliados if a[3] >= 70]
    if _bons_c:
        # Com titulo explicito extraido ('um quilo de ana castela'),
        # a leitura (C) so vale se o titulo extraido fizer parte do
        # nome do artista ('simon' em 'Simon & Garfunkel'): ai o termo
        # inteiro e o artista e a divisao so separou o nome. Se o
        # titulo e de verdade e nenhuma faixa casa com ele, nao toca
        # uma faixa qualquer do artista — pergunta (divergencia 2).
        if artista is not None:
            _bons_c = [a for a in _bons_c
                       if _zf_spotify_titulo_faz_parte_do_artista(titulo, a[4])]
        if _bons_c:
            _bons_c.sort(key=lambda a: a[3], reverse=True)
            return _bons_c[0][4], _top3
    return None, _top3


def _zf_spotify_pergunta_faixa(termo, candidatos):
    """Pergunta de desambiguacao: lista ate 3 candidatos e pede o
    numero. Nunca toca nada aqui: a escolha volta em
    _zf_spotify_pendente_responder."""
    linhas = ["Não encontrei uma faixa exata para “%s”." % termo,
             "Você quis dizer:"]
    for i, it in enumerate(list(candidatos or [])[:3], 1):
        nome = (it or {}).get("name") or "?"
        arts = ", ".join(a.get("name", "") for a in ((it or {}).get("artists") or []))
        linhas.append("%d) %s — %s" % (i, nome, arts or "?"))
    linhas.append("Responda com o número (1, 2 ou 3) que eu toco ela.")
    return "\n".join(linhas)


def _zf_spotify_pendente_guardar(candidatos, termo=None):
    try:
        st.session_state[_ZF_SPOTIFY_PENDENTE_CHAVE] = {
            "ts": time.time(), "candidatos": list(candidatos or [])[:3],
            # O termo buscado ("um quilo") e o que a lista de pendencias
            # mostra; sem ele so restariam os 3 titulos soltos.
            "termo": str(termo or "")[:160]}
    except Exception:
        pass


def _zf_spotify_pendente_limpar():
    try:
        st.session_state.pop(_ZF_SPOTIFY_PENDENTE_CHAVE, None)
    except Exception:
        pass


def _zf_spotify_tocar_uri(uri, nome, artista, sp=None):
    """Da play numa faixa ja escolhida (por URI). sp opcional: quem
    ja tem o cliente passa; a resposta a pergunta (pendente) cria um
    novo. Erro de playback usa a mesma mensagem de _zf_spotify_erro
    (nao confundir com a pergunta de desambiguacao). O play passa
    por _zf_spotify_tentar (retry curto, PR #68), como os outros
    plays."""
    if sp is None:
        sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        # Retry curto em erro transitorio (PR #68): o play da faixa
        # escolhida (e da resposta a pergunta pendente) passa pelo
        # mesmo _zf_spotify_tentar dos outros plays.
        _zf_spotify_tentar(sp.start_playback,
                           device_id=_zf_spotify_dispositivo(sp), uris=[uri])
        return "🎵 Tocando %s — %s no Spotify." % (nome, artista)
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_pendente_responder(texto):
    """Se ha uma pergunta de faixa pendente e o texto e a escolha
    (1/2/3, "a primeira", "toca a 2"), toca a faixa e limpa. Sem
    pendente (ou expirada) devolve None. Com pendente mas outro
    texto, limpa e devolve None (o fluxo normal trata a mensagem).
    Nunca levanta erro. Chamado no topo de processar_prompt, antes
    do detector/LLM. Recebe o prompt cru (com acentos); a escolha
    ("1", "a primeira") e normalizada aqui dentro."""
    try:
        _pendente = st.session_state.get(_ZF_SPOTIFY_PENDENTE_CHAVE) or {}
        _pend = _pendente.get("candidatos") or []
        if not _pend:
            return None
        if time.time() - float(_pendente.get("ts") or 0) > _ZF_SPOTIFY_PENDENTE_TTL_SEG:
            _zf_spotify_pendente_limpar()
            return None
        _t = _zf_spotify_normalizar(texto or "").strip(" .,!?:-")
        for _pref in ("toca a ", "toca ", "a numero ", "a opcao ",
                      "numero ", "opcao ", "a "):
            if _t.startswith(_pref):
                _t = _t[len(_pref):].strip()
                break
        _idx = _ZF_SPOTIFY_ESCOLHA.get(_t)
        _zf_spotify_pendente_limpar()
        if _idx is None or _idx >= len(_pend):
            return None
        _faixa = _pend[_idx]
        _nome = _faixa.get("name") or "?"
        _arts = ", ".join(a.get("name", "") for a in (_faixa.get("artists") or []))
        return _zf_spotify_tocar_uri(_faixa.get("uri"), _nome,
                                     _arts or "desconhecido")
    except Exception:
        return None


def _zf_spotify_playlist(nome: str) -> str:
    """Toca uma playlist pelo nome.

    1) Busca nas playlists DO USUARIO (current_user_playlists: inclui
       as privadas e as colaborativas) por nome exato, ignorando
       maiusculas/minusculas e acentos; 2) se nao achar, cai na busca
       publica (type="playlist") -- mantem o comportamento atual para
       playlists publicas. Com o token antigo (sem playlist-read-
       private) o passo 1 devolve 403 de escopo insuficiente: nesse
       caso NAO falha -- segue para a busca publica e, se nada for
       achado, avisa que falta re-autorizar para ver as privadas.
    """
    nome = (nome or "").strip()
    if not nome:
        return "Qual playlist você quer ouvir?"
    # "playlist de curtidas" e a playlist DE curtidas, nao uma
    # playlist chamada "de curtidas": toca as curtidas.
    if _zf_spotify_normalizar(nome) in (
            "curtidas", "de curtidas", "minhas curtidas",
            "musicas curtidas", "mais curtidas", "as curtidas",
            "as musicas curtidas", "musicas mais curtidas",
            "as musicas mais curtidas", "de musicas curtidas",
            "de minhas curtidas", "de musicas mais curtidas",
            "das curtidas", "das musicas curtidas",
            "das musicas mais curtidas"):
        return _zf_spotify_curtidas()
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    sem_escopo_privado = False
    try:
        alvo = _zf_spotify_normalizar(nome)
        achada = None
        try:
            offset = 0
            while achada is None and offset < 200:
                pagina = sp.current_user_playlists(limit=50, offset=offset)
                itens = pagina.get("items", []) if isinstance(pagina, dict) else []
                for pl in itens:
                    if _zf_spotify_normalizar(pl.get("name") or "") == alvo:
                        achada = pl
                        break
                if not pagina.get("next") or not itens:
                    break
                offset += len(itens)
        except Exception as e:
            # Sem o escopo novo o endpoint nega (403): segue para a
            # busca publica em vez de quebrar o comando.
            if _zf_spotify_sem_escopo(e):
                sem_escopo_privado = True
            else:
                raise
        if achada is not None:
            _zf_spotify_tentar(sp.start_playback, device_id=_zf_spotify_dispositivo(sp),
                              context_uri=achada["uri"])
            return "🎵 Tocando a playlist %s no Spotify." % (achada.get("name") or nome)
        results = sp.search(q=nome, limit=1, type="playlist")
        itens = results.get("playlists", {}).get("items", [])
        if not itens:
            if sem_escopo_privado:
                return ("Não encontrei a playlist “%s” no Spotify. Se ela for privada, "
                        "o acesso a playlists privadas ainda não está autorizado — "
                        "precisa re-autorizar o Spotify." % nome)
            return "Não encontrei a playlist “%s” no Spotify." % nome
        pl = itens[0]
        _zf_spotify_tentar(sp.start_playback, device_id=_zf_spotify_dispositivo(sp),
                          context_uri=pl["uri"])
        return "🎵 Tocando a playlist %s no Spotify." % (pl.get("name") or nome)
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_curtidas() -> str:
    """Toca as musicas curtidas do usuario (/me/tracks).

    Le ate 50 faixas salvas e da play na lista de URIs, na ordem em
    que o Spotify devolve (mais recentes primeiro). Sem o escopo
    user-library-read o endpoint nega (403): resposta honesta
    pedindo a re-autorizacao, sem inventar faixa nenhuma. Sem
    curtidas salvas, diz isso honestamente.
    """
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        uris = []
        offset = 0
        while len(uris) < 50:
            pagina = sp.current_user_saved_tracks(limit=50, offset=offset)
            itens = pagina.get("items", []) if isinstance(pagina, dict) else []
            for item in itens:
                faixa = (item or {}).get("track") or {}
                if faixa.get("uri"):
                    uris.append(faixa["uri"])
            if not pagina.get("next") or not itens:
                break
            offset += len(itens)
        if not uris:
            return "Você ainda não tem músicas curtidas no Spotify."
        _zf_spotify_tentar(sp.start_playback, device_id=_zf_spotify_dispositivo(sp), uris=uris)
        return "🎵 Tocando suas músicas curtidas no Spotify (%d faixas)." % len(uris)
    except Exception as e:
        if _zf_spotify_sem_escopo(e):
            return _ZF_SPOTIFY_SEM_ESCOPO_PRIVADO
        return _zf_spotify_erro(e)


def _zf_spotify_limpar_album(nome):
    """Limpa um termo de album/CD (espelho de _limpar_termo_album do
    detector): o portao "zeus" do chat passa o texto cru, entao o
    termo chega aqui com "do/novo/completo" -- sem isto a busca ia
    poluida ("novo do eduardo costa"). Devolve "" se nao sobrar nome.
    """
    nome = (nome or "").strip()
    nome = _re_zf.sub(r"(?i)\s+no\s+spotify\s*$", "", nome).strip()
    nome = _re_zf.sub(r"(?i)\s+(e\s+toca|pra\s+tocar|para\s+tocar)\s*$",
                      "", nome).strip()
    nome = _re_zf.sub(r"(?i)(?:\s+|^)(completo|completa|inteiro|inteira)\s*$",
                      "", nome).strip()
    while True:
        novo = _re_zf.sub(r"(?i)^(novo|nova|do|da|de|dos|das|o|a|os|as)\s+",
                          "", nome)
        if novo == nome:
            break
        nome = novo
    return nome.strip()


def _zf_spotify_album(nome: str) -> str:
    """Toca um album/CD pelo nome (albuns salvos -> busca publica,
    context_uri: toca o CD INTEIRO, nao so uma faixa).

    1) Albuns SALVOS do usuario (current_user_saved_albums: casa por
       nome do album OU do artista, ignorando maiusculas/acentos):
       e o CD que o Danilo ja guardou. 2) Busca publica (type="album");
       se o termo for um artista ("eduardo costa"), tenta tambem
       q="artist:<nome>". Com o token ANTIGO (so 2 escopos, sem
       user-library-read) o passo 1 devolve 403: NAO falha -- segue
       para a busca publica e, se nada for achado, avisa que os
       albuns salvos precisam de re-autorizacao (mesmo padrao de
       _zf_spotify_playlist). O passo 2 funciona com o token antigo.
    """
    nome = _zf_spotify_limpar_album(nome)
    if not nome:
        return "Qual álbum você quer ouvir?"
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    sem_escopo_salvos = False
    try:
        alvo = _zf_spotify_normalizar(nome)
        achado = None
        try:
            offset = 0
            while achado is None and offset < 200:
                pagina = sp.current_user_saved_albums(limit=50, offset=offset)
                itens = pagina.get("items", []) if isinstance(pagina, dict) else []
                for item in itens:
                    al = (item or {}).get("album") or {}
                    nomes = [al.get("name") or ""]
                    nomes += [a.get("name", "") for a in al.get("artists", [])]
                    if any(_zf_spotify_normalizar(nm) == alvo for nm in nomes):
                        achado = al
                        break
                if not pagina.get("next") or not itens:
                    break
                offset += len(itens)
        except Exception as e:
            # Sem o escopo novo o endpoint nega (403): segue para a
            # busca publica em vez de quebrar o comando.
            if _zf_spotify_sem_escopo(e):
                sem_escopo_salvos = True
            else:
                raise
        if achado is None:
            results = sp.search(q=nome, limit=1, type="album")
            itens = results.get("albums", {}).get("items", [])
            if not itens:
                # Termo de artista ("eduardo costa"): a busca por nome
                # de album nao casa; tenta pelo artista.
                results = sp.search(q="artist:" + nome, limit=1, type="album")
                itens = results.get("albums", {}).get("items", [])
            if itens:
                achado = itens[0]
        if achado is None:
            if sem_escopo_salvos:
                return ("Não encontrei o álbum “%s” no Spotify. Se ele estiver "
                        "entre os seus álbuns salvos, o acesso a eles ainda não "
                        "está autorizado — precisa re-autorizar o Spotify." % nome)
            return "Não encontrei o álbum “%s” no Spotify." % nome
        _zf_spotify_tentar(sp.start_playback, device_id=_zf_spotify_dispositivo(sp),
                          context_uri=achado["uri"])
        artistas = ", ".join(a.get("name", "") for a in achado.get("artists", []))
        desc = achado.get("name") or nome
        if artistas:
            desc = "%s — %s" % (desc, artistas)
        return "🎵 Tocando o álbum %s no Spotify." % desc
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_pausar() -> str:
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.pause_playback()
        return "⏸️ Música pausada."
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_continuar() -> str:
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        _zf_spotify_tentar(sp.start_playback)
        return "▶️ Continuando a música."
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_proxima() -> str:
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.next_track()
        return "⏭️ Próxima música."
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_anterior() -> str:
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.previous_track()
        return "⏮️ Voltando para a música anterior."
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_volume_chamar(sp, novo):
    """PUT /v1/me/player/volume com retry curto em erro transitorio.

    Se falhar com 403/404 usando um device_id, tenta uma vez SEM
    device_id (o Spotify usa o aparelho ativo): o id vem de uma foto
    de devices() e pode estar desatualizado logo depois do play
    comecar — o aparelho ativo muda quando a musica comeca. So o
    volume tem este fallback: e o unico caminho que falhava de forma
    consistente ao vivo, enquanto o play funcionava. Levanta a
    ultima excecao quando tudo falha."""
    _dev = _zf_spotify_dispositivo(sp)
    try:
        return _zf_spotify_tentar(sp.volume, novo, device_id=_dev)
    except Exception as _e:
        if _dev is not None and getattr(_e, "http_status", None) in (403, 404):
            return _zf_spotify_tentar(sp.volume, novo)
        raise


def _zf_spotify_volume(nivel=None, delta=None, delta_pontos=None) -> str:
    """Ajusta o volume: nivel absoluto (0-100), delta em passos de 10
    (mesmo passo dos botoes 🔉/🔊 da sidebar) ou delta em PONTOS
    ("aumenta um por cento" = +1 ponto, nao nivel)."""
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        if nivel is not None:
            novo = max(0, min(100, int(nivel)))
        elif delta_pontos is not None:
            novo = max(0, min(100, _zf_spotify_volume_atual(sp)
                               + int(delta_pontos)))
        elif delta is not None:
            novo = max(0, min(100, _zf_spotify_volume_atual(sp)
                               + int(delta) * _ZF_SPOTIFY_PASSO_VOLUME))
        else:
            return "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."
        _zf_spotify_volume_chamar(sp, novo)
        try:
            st.session_state["zf_sp_vol"] = novo
        except Exception:
            pass
        icone = "🔉" if ((delta is not None and int(delta) < 0)
                         or (delta_pontos is not None
                             and int(delta_pontos) < 0)) else "🔊"
        return "%s Volume: %d%%." % (icone, novo)
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_tocando() -> str:
    sp = _zf_spotify_cliente()
    if sp is None:
        return _ZF_SPOTIFY_SEM_CREDENCIAL
    try:
        pb = sp.current_playback()
        if not pb or not pb.get("item"):
            return "Nada tocando no Spotify agora."
        item = pb["item"]
        artistas = ", ".join(a.get("name", "") for a in item.get("artists", []))
        nome = item.get("name", "")
        desc = "%s — %s" % (nome, artistas) if artistas else nome
        if pb.get("is_playing"):
            return "🎵 Tocando agora: %s." % desc
        return "⏸️ Pausado: %s." % desc
    except Exception as e:
        return _zf_spotify_erro(e)


def _zf_spotify_comando(acao: str, argumento=None) -> str:
    """Despachante dos comandos de Spotify do chat (ramos exatos e
    linguagem natural usam o mesmo). Devolve sempre uma string em
    pt-BR. Acoes: tocar, playlist (inclui as privadas do usuario),
    curtidas (musicas curtidas), album (album/CD por nome), pausar,
    continuar, proxima, anterior, volume (nivel 0-100),
    volume_mais/volume_menos (passos de 10: argumento '+N'/'-N',
    padrao 1 passo), volume_mais_pontos/volume_menos_pontos ("por
    cento": pontos, nao niveis), tocando."""
    acao = (acao or "").strip().lower()
    arg = "" if argumento is None else str(argumento).strip()
    if acao == "curtidas":
        return _zf_spotify_curtidas()
    if acao == "album":
        return _zf_spotify_album(arg)
    if acao == "tocar":
        if not arg:
            return "Qual música você quer ouvir?"
        termo = _re_zf.sub(r"(?i)\s+(?:(?:no|do|em)\s+)?(?:meu\s+)?spotify\s*$", "", arg).strip()
        if not termo:
            return "Qual música você quer ouvir?"
        # Pedido duplo misturado ("toca X e me lembra as 15h", que
        # chega aqui pelo portao "zeus" sem passar pelo detector):
        # nao busca o termo poluido; pergunta qual musica primeiro.
        if _re_zf.search(r"(?i)\be\s+(?:me\s+)?(?:lembra|lembre|avisa|avise|recorda|recorde)\b", termo):
            return ("Você pediu duas coisas juntas (tocar e um lembrete). "
                    "Qual música você quer ouvir primeiro?")
        if _re_zf.match(r"(?i)^(?:as\s+)?minhas\s+(?:m[uú]sicas\s+)?(?:mais\s+)?curtidas\s*$", termo) \
                or _re_zf.match(r"(?i)^(?:as\s+)?m[uú]sicas\s+(?:mais\s+)?curtidas\s*$", termo) \
                or _re_zf.match(r"(?i)^(?:as\s+)?curtidas\s*$", termo):
            return _zf_spotify_curtidas()
        # "pasta" = playlist ("toca a pasta rock" -> playlist "rock");
        # "pasta ... curtidas" e as curtidas, nao busca de faixa; "toca
        # a (minha) pasta" vago pergunta qual playlist (a pasta em si
        # nao tem context_uri). "toca a proxima musica" / "toca a
        # musica anterior" sao proxima / anterior, nao busca de faixa.
        if _re_zf.search(r"(?i)\bpasta\b", termo) \
                and _re_zf.search(r"(?i)\bcurtidas\b", termo):
            return _zf_spotify_curtidas()
        _m_pasta = _re_zf.match(r"(?i)^(?:a\s+)?(?:minha\s+)?pasta\s+(.+)$", termo)
        if _m_pasta:
            # "pasta de X" = a playlist X: o "de" e conector, nao
            # parte do nome (igual ao detector).
            _nome_pasta = _re_zf.sub(r"(?i)^(de|da|do|das|dos)\s+", "",
                                     _m_pasta.group(1)).strip()
            return _zf_spotify_playlist(_nome_pasta)
        if _re_zf.match(r"(?i)^(?:a\s+)?(?:minha\s+)?pasta\s*$", termo):
            return _zf_spotify_playlist("")
        if _re_zf.match(r"(?i)^(?:a\s+)?pr[oó]xima(?:\s+(?:musica|música))?\s*$", termo):
            return _zf_spotify_proxima()
        if _re_zf.match(r"(?i)^(?:a\s+)?(?:musica|música)\s+anterior\s*$", termo) \
                or _re_zf.match(r"(?i)^anterior\s*$", termo):
            return _zf_spotify_anterior()
        # "outro CD" vago ("toca outro cd", "toca um outro cd"): o
        # pedido nao nomeia o album -- pergunta qual CD em vez de
        # buscar uma faixa chamada "outro cd".
        if _re_zf.match(r"(?i)^(?:(?:o|um|uma)\s+)?outro\s+(?:cd|album|álbum|disco)\s*$", termo):
            return _zf_spotify_album("")
        _m_al = _re_zf.match(r"(?i)^(?:o\s+)?(?:cd|album|álbum|disco)\s+(.+)$", termo)
        if _m_al:
            return _zf_spotify_album(_m_al.group(1))
        if _re_zf.match(r"(?i)^(?:o\s+)?(?:cd|album|álbum|disco)\s*$", termo):
            return "Qual álbum você quer ouvir?"
        _m_pl = _re_zf.match(r"(?i)^(?:a\s+)?(?:minha\s+)?playlist\s+(.+)$", termo)
        if _m_pl:
            return _zf_spotify_playlist(_m_pl.group(1))
        res = zf_tocar_musica(termo)
        if res == "Faltam credenciais do Spotify nos Secrets.":
            return _ZF_SPOTIFY_SEM_CREDENCIAL
        m = _re_zf.match(r"^Tocando agora: (.+) - (.+)$", res or "")
        if m:
            return "🎵 Tocando %s — %s no Spotify." % (m.group(1), m.group(2))
        return res
    if acao == "playlist":
        return _zf_spotify_playlist(arg)
    if acao == "pausar":
        return _zf_spotify_pausar()
    if acao == "continuar":
        return _zf_spotify_continuar()
    if acao == "proxima":
        return _zf_spotify_proxima()
    if acao == "anterior":
        return _zf_spotify_anterior()
    if acao == "volume":
        try:
            return _zf_spotify_volume(nivel=int(arg))
        except Exception:
            return "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."
    if acao in ("volume_mais", "volume_menos"):
        passos = 1
        try:
            passos = abs(int(arg.lstrip("+"))) if arg else 1
        except Exception:
            passos = 1
        passos = max(1, min(10, passos))
        return _zf_spotify_volume(
            delta=passos if acao == "volume_mais" else -passos)
    if acao in ("volume_mais_pontos", "volume_menos_pontos"):
        # "por cento": pontos na escala 0-100, nao niveis de 10.
        pontos = 1
        try:
            pontos = abs(int(arg.lstrip("+"))) if arg else 1
        except Exception:
            pontos = 1
        pontos = max(1, min(100, pontos))
        return _zf_spotify_volume(
            delta_pontos=pontos if acao == "volume_mais_pontos" else -pontos)
    if acao == "tocando":
        return _zf_spotify_tocando()
    return "Não entendi o comando de Spotify. Tente `zeus ajuda` para ver os comandos."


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
    # Resposta a pergunta de faixa pendente ("1", "a primeira",
    # "toca a 2"): toca a faixa escolhida sem passar pelo detector
    # nem pela LLM. Devolve None sem pendente (fluxo normal segue).
    _resp_pend = _zf_spotify_pendente_responder(prompt)
    if _resp_pend is not None:
        sid = st.session_state.session_id
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": _resp_pend})
        add_message(sid, "assistant", _resp_pend)
        st.session_state.last_info = "🎵 Spotify"
        return _resp_pend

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
    # --- Spotify: controle da reproducao pelo chat (mesmas funcoes do
    # painel da sidebar: zf_tocar_musica + cliente spotipy). Sem gate
    # CONFIRMAR: reproducao e comando direto e reversivel do usuario.
    # Fica ANTES do fallback da LLM e ANTES de _zf_nl_responder: o
    # interceptador zf_interceptar_musica() (pos-chat) nao dispara mais
    # para estes comandos, porque a resposta do assistente ja foi
    # anexada quando a execucao chega la.
    _m_sp_toca = re.match(r"(?i)^zeus[,:]?\s+(?:toca|tocar|toque)\s+(.+)$", (prompt or "").strip())
    if _m_sp_toca:
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("tocar", _m_sp_toca.group(1).strip())
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_playlist = re.match(r"(?i)^zeus[,:]?\s+playlist\s+(.+)$", (prompt or "").strip())
    if _m_sp_playlist:
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("playlist", _m_sp_playlist.group(1).strip())
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol = re.match(r"(?i)^zeus[,:]?\s+volume\s+(?:(\d{1,3})|no\s+(maximo|máximo|minimo|mínimo))\s*$", (prompt or "").strip())
    if _m_sp_vol:
        _nivel_vol = _m_sp_vol.group(1)
        if _nivel_vol is None:
            _nivel_vol = "100" if _m_sp_vol.group(2).lower().startswith("max") else "0"
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume", _nivel_vol)
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol_mais = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+)?o\s+(?:volume|som)(?:\s+mais\s+(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3}))?(?:\s+em\s+(\d{1,3}))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_mais:
        if _m_sp_vol_mais.group(2):
            _passos_mais = max(1, min(10, int(_m_sp_vol_mais.group(2)) // 10 or 1))
        else:
            _g1_mais = _m_sp_vol_mais.group(1) or "um"
            _passos_mais = int(_g1_mais) if _g1_mais.isdigit() else {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                            "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                            "nove": 9, "dez": 10}.get(_g1_mais.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_mais", "+%d" % _passos_mais)
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol_menos = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+)?o\s+(?:volume|som)(?:\s+mais\s+(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3}))?(?:\s+em\s+(\d{1,3}))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_menos:
        if _m_sp_vol_menos.group(2):
            _passos_menos = max(1, min(10, int(_m_sp_vol_menos.group(2)) // 10 or 1))
        else:
            _g1_menos = _m_sp_vol_menos.group(1) or "um"
            _passos_menos = int(_g1_menos) if _g1_menos.isdigit() else {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                             "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                             "nove": 9, "dez": 10}.get(_g1_menos.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_menos", "-%d" % _passos_menos)
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    # Numero puro e "por cento" no portao ("zeus aumenta dois", "zeus
    # aumenta um por cento"): sem isto o portao nao casa e a frase
    # seguia para o detector (que agora tambem cobre, mas o portao
    # fica simetrico ao do bot).
    _num_gate_zf = r"(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})"
    _passos_gate_zf = {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                       "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                       "nove": 9, "dez": 10}
    _m_sp_vol_pc_mais = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+)?" + _num_gate_zf + r"\s+por\s+cento(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_pc_mais:
        _g_pc = _m_sp_vol_pc_mais.group(1)
        _pts_pc = int(_g_pc) if _g_pc.isdigit() else _passos_gate_zf.get(_g_pc.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_mais_pontos", "+%d" % max(1, min(100, _pts_pc)))
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol_pc_menos = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+|menos\s+)?" + _num_gate_zf + r"\s+por\s+cento(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_pc_menos:
        _g_pc = _m_sp_vol_pc_menos.group(1)
        _pts_pc = int(_g_pc) if _g_pc.isdigit() else _passos_gate_zf.get(_g_pc.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_menos_pontos", "-%d" % max(1, min(100, _pts_pc)))
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol_nu_mais = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+|de\s+)?" + _num_gate_zf + r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_nu_mais:
        _g_nu = _m_sp_vol_nu_mais.group(1)
        _pas_nu = int(_g_nu) if _g_nu.isdigit() else _passos_gate_zf.get(_g_nu.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_mais", "+%d" % max(1, min(10, _pas_nu)))
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    _m_sp_vol_nu_menos = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+|de\s+|menos\s+)?" + _num_gate_zf + r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", (prompt or "").strip())
    if _m_sp_vol_nu_menos:
        _g_nu = _m_sp_vol_nu_menos.group(1)
        _pas_nu = int(_g_nu) if _g_nu.isdigit() else _passos_gate_zf.get(_g_nu.lower(), 1)
        sid = st.session_state.session_id
        resposta = _zf_spotify_comando("volume_menos", "-%d" % max(1, min(10, _pas_nu)))
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "🎵 Spotify"
        return resposta
    # Virgula apos "zeus" ("Zeus, pula"): igual ao portao do bot, a
    # comparacao exata abaixo falhava com a virgula. Normaliza antes.
    _txt_sp = re.sub(r"^zeus[,:]?\s+", "zeus ",
                     (prompt or "").strip().lower()).strip()
    _sp_simples = (
        (("zeus toca", "zeus tocar", "zeus toque"), None, "Qual música você quer ouvir?"),
        (("zeus playlist",), None, "Qual playlist você quer ouvir?"),
        (("zeus volume",), None, "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."),
        (("zeus deixa o volume mais alto", "zeus coloca o volume mais alto",
          "zeus bota o volume mais alto"), "volume_mais", None),
        (("zeus deixa o volume mais baixo", "zeus coloca o volume mais baixo",
          "zeus bota o volume mais baixo"), "volume_menos", None),
        (("zeus pausa", "zeus pausar", "zeus pause",
          "zeus pausa a musica", "zeus pausa a música"), "pausar", None),
        (("zeus continua", "zeus continuar", "zeus retoma", "zeus retomar",
          "zeus continua tocando", "zeus continua a musica",
          "zeus continua a música"), "continuar", None),
        (("zeus pula", "zeus pular", "zeus proxima", "zeus próxima",
          "zeus pula essa", "zeus proxima musica",
          "zeus próxima música"), "proxima", None),
        (("zeus volta", "zeus voltar", "zeus anterior",
          "zeus volta a musica", "zeus volta a música",
          "zeus musica anterior", "zeus música anterior"), "anterior", None),
        (("zeus o que ta tocando", "zeus o que tá tocando", "zeus o que esta tocando",
          "zeus o que está tocando", "zeus o que esta tocando agora",
          "zeus o que está tocando agora", "zeus tocando agora",
          "zeus que musica ta tocando"), "tocando", None),
    )
    for _frases_sp, _acao_sp, _fixa_sp in _sp_simples:
        if _txt_sp in _frases_sp:
            sid = st.session_state.session_id
            resposta = _fixa_sp if _fixa_sp is not None else _zf_spotify_comando(_acao_sp)
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🎵 Spotify"
            return resposta
    # --- Trader (estado, so leitura do B2): saldo, posicoes, trades,
    # regras, motivos e resumo. Mesmo formato dos ramos exatos acima.
    # Fica ANTES de _zf_nl_responder e do interceptador autonomo.
    _txt_tr = (prompt or "").strip().lower()
    _tr_simples = (
        (("zeus saldo", "zeus saldo trade", "zeus meu saldo"), "saldo", None),
        (("zeus posicoes", "zeus posições", "zeus posicoes abertas", "zeus posições abertas"), "posicoes", None),
        (("zeus trades", "zeus trades hoje", "zeus ultimos trades", "zeus últimos trades", "zeus meus trades"), "trades", None),
        (("zeus regras", "zeus regras aprendidas", "zeus aprendizado"), "regras", None),
        (("zeus por que nao entrou", "zeus por que não entrou", "zeus por que nao entra", "zeus por que não entra"), "motivos", None),
        (("zeus resumo trader", "zeus resumo do trader"), "resumo", None),
    )
    for _frases_tr, _acao_tr, _fixa_tr in _tr_simples:
        if _txt_tr in _frases_tr:
            sid = st.session_state.session_id
            resposta = _fixa_tr if _fixa_tr is not None else _zf_trader_estado_comando(_acao_tr)
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "📈 Trader"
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
        _m_missao = re.match(r"(?i)^zeus[,:]?\s+missao\s+(.+)$", (prompt or "").strip())
        if _m_missao and _m_missao.group(1).strip():
            sid = st.session_state.session_id
            resposta = _zf_missao(_m_missao.group(1).strip())
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            # Status honesto (mesmo padrao da PR #15): "executada" so
            # quando a missao realmente concluiu (resposta comeca com
            # "🤖"); "⚠️ ... pronta e registrada" e sucesso parcial; em
            # erro/aviso mostra falha, nunca sucesso.
            st.session_state.last_info = _zf_status_missao(resposta)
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
        # Pendencias (ramo exato, mesmo guarda do de propostas): as
        # formas naturais caem no detector (_zf_nl_responder) mais
        # abaixo; aqui so as canonicas, com/sem "zeus".
        _txt_pend = re.sub(r"^zeus[,:]?\s+", "zeus ",
                           (prompt or "").strip().lower().strip(" ?,!.:;")).strip()
        if _txt_pend in ("zeus pendencias", "pendencias",
                         "zeus o que ficou pendente", "o que ficou pendente",
                         "zeus o que ta pendente", "o que ta pendente",
                         "zeus tem alguma pendencia", "tem alguma pendencia",
                         "zeus o que ficou aberto", "o que ficou aberto",
                         "zeus o que eu tenho pendente", "o que eu tenho pendente"):
            sid = st.session_state.session_id
            resposta = _zf_pendencias()
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "📋 Pendências"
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
    if _txt_mem in ("zeus licoes", "licoes", "lições", "zeus lições",
                    "listar licoes", "listar lições"):
        sid = st.session_state.session_id
        resposta = _zf_licoes_listar()
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": resposta})
        add_message(sid, "assistant", resposta)
        st.session_state.last_info = "📋 Lições listadas"
        return resposta

    # --- Caminhos aprendidos: "fontes" lista as fontes diretas salvas e
    # "esquecer fonte <tema>" apaga uma. Rota preferencial, nao fato:
    # nao passa pelo SALVAR/DESCARTAR. Antes de _zf_nl_responder para
    # o detector nao sequestrar a frase.
    if _FONTES_OK:
        _alvo_esq = _fontes_mod.comando_esquecer_alvo(prompt)
        if _alvo_esq is not None:
            sid = st.session_state.session_id
            resposta = _fontes_mod.esquecer(
                _alvo_esq, zf_b2_get_v2, zf_b2_put_v2)
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🛡️ Fonte esquecida"
            return resposta
        if _fontes_mod.comando_listar(prompt):
            sid = st.session_state.session_id
            resposta = _fontes_mod.listar(zf_b2_get_v2)
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🛡️ Fontes aprendidas"
            return resposta

    # --- Linguagem natural: DEPOIS de todos os ramos exatos, ANTES do
    # interceptador autonomo e do fallback. So dispara com intencao
    # explicita; em duvida, _zf_nl_responder devolve (None, None) e o
    # fluxo segue normal. NAO MOVER para depois da chamada do chat.
    # --- Painel do trader: ANTES do NL, so para as 7 perguntas de
    # estado (leque/decisao/boato/posicao/resultado/aprendizado/agentes).
    # Resposta deterministica nao chama LLM, web ou RAG. "saldo" e os
    # demais comandos NL continuam no fluxo normal abaixo.
    if ZEUS_PAINEL_TRADER_OK and _zf_painel_mod is not None:
        try:
            _acao_trader = _zf_painel_mod.eh_pergunta_trader(prompt)
        except Exception:
            _acao_trader = None
        if _acao_trader in ("leque", "decisao", "boato", "posicao",
                            "resultado", "aprendizado", "agentes"):
            _t0 = time.time()
            _bloco, _texto_bloco = _zf_painel_trader_bloco()
            _resp_det = _zf_painel_mod.responder_deterministico(
                _bloco, prompt)
            if _resp_det is not None:
                sid = st.session_state.session_id
                st.session_state.messages.append(
                    {"role": "user", "content": prompt})
                add_message(sid, "user", prompt)
                st.session_state.messages.append(
                    {"role": "assistant", "content": _resp_det})
                add_message(sid, "assistant", _resp_det)
                st.session_state.last_info = "📊 Painel do trader"
                st.session_state["_zf_tempo_ultima"] = {
                    "acao": _acao_trader, "t_bloco": time.time() - _t0,
                    "t_llm": 0.0}
                return _resp_det
            # Sem resposta deterministica: a LLM responde COM o bloco.
            st.session_state["_zf_painel_trader_bloco"] = _bloco
            st.session_state["_zf_painel_trader_texto"] = (
                _zf_painel_mod.DISCIPLINA_TRADER + "\n" + _texto_bloco)
            st.session_state["_zf_trader_rapido"] = True
            st.session_state["_zf_tempo_ultima"] = {
                "acao": _acao_trader, "t_bloco": time.time() - _t0,
                "t_llm": None}
        else:
            # Pergunta fora das 7 de estado: limpa o bloco da pergunta
            # anterior para _chat_normal nao reutilizar dado velho
            # (E-07/E-08 so leem o bloco desta pergunta).
            st.session_state.pop("_zf_painel_trader_bloco", None)
            st.session_state.pop("_zf_painel_trader_texto", None)
            st.session_state.pop("_zf_trader_rapido", None)
    else:
        st.session_state.pop("_zf_painel_trader_bloco", None)
        st.session_state.pop("_zf_painel_trader_texto", None)
        st.session_state.pop("_zf_trader_rapido", None)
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
    # Resposta direta da memória NÃO realimenta o extrator: ela já está
    # guardada, e o extrator chamaria uma LLM à toa. O sinal é o last_info
    # setado por _chat_normal (zeus_acoes.py) — o texto novo
    # "🧠 Memória direta: ..." ou o antigo "🧠 Respondido pela memória...".
    # O mesmo vale para a resposta de fonte direta ("🛡️ Fonte direta: ..."):
    # ela traz um valor fresco (ex.: dólar de agora) que NUNCA pode virar
    # fato candidato no auto-aprender — senão o Danilo seria chamado a
    # SALVAR um número velho como se fosse conhecimento.
    _veio_da_memoria = (
        str(st.session_state.get("last_info") or "").startswith("🧠 Memória direta")
        or str(st.session_state.get("last_info") or "")
        == "🧠 Respondido pela memória que você me ensinou"
        or str(st.session_state.get("last_info") or "").startswith("🛡️ Fonte direta")
    )
    # --- Autoaprendizado: aprende com a resposta em segundo plano, sem travar o chat ---
    if not _veio_da_memoria:
        try:
            _zf_auto_aprender(prompt, resposta, fonte_llm=str(st.session_state.get("model_sel", "nvidia")))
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
    # que o Danilo tinha selecionada), reseta para o padrão ANTES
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
    # Voz padrão do Zeus é a do Antônio (pt-BR-AntonioNeural). O
    # index= vale na primeira criação do widget; a escolha do
    # usuário depois continua valendo na sessão.
    _idx_antonio = next((i for i, v in enumerate(_vozes.values()) if v == "pt-BR-AntonioNeural"), 0)
    voz_nome = st.selectbox("🗣️ Voz do Zeus", list(_vozes.keys()), index=_idx_antonio, key="voz_sel")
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
        _mp3s = sintetizar("Olá, eu sou o Zeus. Como posso ajudar?", voz_edge, tts_rate)
        _mp3 = b"".join(_mp3s) if _mp3s else None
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
# REGRA ANTI-TRAVA: nunca rodar os dois avatares 3D juntos. O
# painel 3D não existe mais como renderer (zf_render_painel só
# mostra configuração e zf_painel_3d_ativo é sempre False), e a
# cabeça cyberpunk é Canvas 2D leve — não há fallback para a
# esfera aqui.
# Avatar do topo: escolha do usuário na sidebar (session_state)
# ou, sem escolha, o padrão (ZEUS_AVATAR_FIXO).
_nome_avatar_topo = st.session_state.get("avatar_sel", ZEUS_AVATAR_FIXO)
if _nome_avatar_topo not in AVATAR_MAP:
    _nome_avatar_topo = ZEUS_AVATAR_FIXO
_avatar_principal = AVATAR_MAP[_nome_avatar_topo]
render_avatar_voice(_avatar_principal, silence_s, stt_key, tts_key, voz_edge, tts_rate)
render_graficos_ao_vivo()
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
        provedor = preferir or st.session_state.get("model_sel", "nvidia")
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
    voz_usar = voz or st.session_state.get("zf_voz_ativa", "pt-BR-AntonioNeural")
    try:
        _res = fn_sint(texto, voz_usar)
        # sintetizar() devolve a lista de MP3s (um por pedaço).
        return b"".join(_res) if isinstance(_res, list) else _res
    except Exception:
        return None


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
            vozes_disp = fn_vozes() if fn_vozes else globals().get("FALLBACK_VOZES", {"Antonio (pt-BR)": "pt-BR-AntonioNeural", "Francisca (pt-BR)": "pt-BR-FranciscaNeural"})

            filtro_voz = st.text_input("Filtrar vozes (ex: pt-BR, en-US)", key="zf_filtro_voz")
            vozes_filtradas = {k: v for k, v in vozes_disp.items() if filtro_voz.lower() in k.lower()} if filtro_voz else vozes_disp
            if not vozes_filtradas:
                vozes_filtradas = vozes_disp

            _idx_antonio_painel = next((i for i, v in enumerate(vozes_filtradas.values()) if v == "pt-BR-AntonioNeural"), 0)
            nome_voz = st.selectbox("Voz do Zeus", list(vozes_filtradas.keys()), index=_idx_antonio_painel, key="zf_voz_nome")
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
                scope="user-modify-playback-state user-read-playback-state playlist-read-private user-library-read playlist-read-collaborative",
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
        # REGRA B2 (E-24/B2): portão de leitura no caminho S3 — o
        # {ts}.csv (denylist) é recusado e só o _ultimo.csv volta.
        try:
            from zeus_b2_regra import pode_baixar as _pode_baixar
            _ok, _motivo = _pode_baixar(chave)
            if not _ok:
                return None, "recusado_pela_regra_b2: %s" % _motivo
        except Exception:
            pass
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
    # REGRA B2 (E-05): portão antes de qualquer put — o fallback via
    # _zf_b2_cliente faz put_object direto e não passa por zf_b2_put_v2
    # (E-04). Recusa devolve (False, ...) sem tocar na rede; sem o
    # módulo, segue o comportamento antigo (fail-open, M6).
    try:
        from zeus_b2_regra import pode_gravar as _regrar
        _corpo_gate = conteudo.encode("utf-8") if isinstance(conteudo, str) else (conteudo or b"")
        _ok, _motivo = _regrar(chave, tamanho_bytes=len(_corpo_gate))
        if not _ok:
            return False, "Recusado pela REGRA B2: %s (%s)" % (chave, _motivo)
    except Exception:
        pass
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
    # Estado do trader (saldo, trades, regras...) NAO e analise tecnica:
    # devolve None para o wrapper processar_prompt responder com os
    # numeros reais do B2 (ramos exatos + linguagem natural). Sem isso,
    # "quantos trades hoje?" casaria `trad\w*` e receberia analise de
    # candles em vez do estado.
    try:
        if _zf_trader_estado_eh_pergunta(t):
            return None
    except Exception:
        pass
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
    zf_b2_put_v2(f"{base}_ultimo.csv", buf.getvalue(), "text/csv; charset=utf-8")
    svg = _zf_svg_linha(f"{simbolo} {intervalo} fechamento", closes, ini, fim)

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
    chaves = ("NVIDIA_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "COHERE_API_KEY")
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



def _zf_chamada_nvidia_direta(prompt_texto: str) -> str:
    """NVIDIA direto (nemotron-3.5-lightning-30b-a3b, rapido) — primeira rota."""
    api_key = ""
    for nome_k in ("NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY"):
        try:
            if callable(globals().get("_zf_secret_limpo")):
                api_key = str(globals()["_zf_secret_limpo"](nome_k, "") or "").strip()
            elif callable(globals().get("_secret")):
                api_key = str(globals()["_secret"](nome_k) or "").strip()
        except Exception:
            api_key = ""
        if api_key:
            break
    if not api_key:
        return ""
    modelos = []
    try:
        if callable(globals().get("_zf_secret_limpo")):
            _m = str(globals()["_zf_secret_limpo"]("NVIDIA_MODEL", "") or "").strip()
        elif callable(globals().get("_secret")):
            _m = str(globals()["_secret"]("NVIDIA_MODEL") or "").strip()
        else:
            _m = ""
        if _m and _m not in modelos:
            modelos.append(_m)
    except Exception:
        pass
    for padrao in ("nvidia/nemotron-3.5-lightning-30b-a3b", "z-ai/glm-5.3-flash"):
        if padrao not in modelos:
            modelos.append(padrao)
    for modelo in modelos:
        try:
            r = requests.post(
                "https://integrate.api.nvidia.com/v1/chat/completions",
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
    # Groq aposentou os dois llama em 16/08/2026 (free/dev): HTTP 400.
    for modelo in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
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
    """Executa rotas de IA em ordem resiliente (funcao legada valida -> NVIDIA -> Gemini -> Groq) sem vazar erro tecnico."""
    kwargs = kwargs or {}
    if callable(fn_legada):
        try:
            resp_leg = fn_legada(prompt_texto, *args, **kwargs)
            resp_limpa = _zf_limpar_resposta_ia_invalida(str(resp_leg or ""))
            if resp_limpa:
                return resp_limpa
        except Exception:
            pass

    for fn_direta in (_zf_chamada_nvidia_direta, _zf_chamada_gemini_direta, _zf_chamada_groq_direta):
        try:
            resp_dir = fn_direta(prompt_texto)
            if resp_dir:
                return resp_dir
        except Exception:
            continue

    diag = _zf_chaves_ia_resumo()
    if diag["total"] == 0:
        return (
            "Nenhuma chave de IA válida foi encontrada nos Secrets (`NVIDIA_API_KEY`, `GEMINI_API_KEY` ou `GROQ_API_KEY`). "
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
            # REGRA B2 (E-20): orçamento — cada página de LIST conta
            # (por conservadorismo); ao bater a fatia, degrada.
            try:
                from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
                _orc_reg("app", log_fn=log)
            except Exception:
                pass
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
    # REGRA B2 (B2): portão de leitura — antes de qualquer rede E antes
    # do cache (o cache nunca serve uma chave fora da allowlist).
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(nome_arquivo)
        if not _ok:
            log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (nome_arquivo, _motivo))
            return None
    except Exception:
        pass
    if usar_cache and nome_arquivo in _cache_b2_arquivos:
        return _cache_b2_arquivos[nome_arquivo]
    auth = b2_authorize()
    if not auth or not B2_BUCKET:
        return None
    try:
        url = f"{auth['download_url']}/file/{B2_BUCKET}/{urllib.parse.quote(nome_arquivo)}"
        # REGRA B2 (E-20): orçamento — cada GET conta (a cópia dormente
        # partilha o contador do app); ao bater a fatia, degrada.
        try:
            from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
            _orc_reg("app", log_fn=log)
        except Exception:
            pass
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
    # REGRA B2 (§7.1): toda escrita passa pelo portão. Recusa = log + False.
    try:
        from zeus_b2_regra import pode_gravar as _b2_regra_pode_gravar
        _ok, _motivo = _b2_regra_pode_gravar(
            nome_arquivo,
            tamanho_bytes=len(__import__("json").dumps(
                dados, ensure_ascii=False).encode("utf-8")))
        if not _ok:
            log("[B2-Regra] RECUSADO %s (%s)" % (nome_arquivo, _motivo))
            return False
    except Exception:
        pass  # sem o módulo, segue o comportamento antigo (não trava o trade)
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


def chamar_ia(prompt, contexto_web="", json_mode=False):
    prompt_pt = (
        "Responda SEMPRE em português do Brasil, de forma clara e objetiva, "
        "mesmo que o contexto esteja em inglês.\n\n"
        f"{prompt}"
    )

    for provedor in (chamar_gemini, chamar_groq):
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
    """Log de WAIT local (o log por arquivo no B2 foi removido pela REGRA B2)."""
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
_E13_LICOES_CACHE = {"ts": 0.0, "dados": None}  # REGRA B2 (E-13): cache de licoes_trades.json (TTL 300 s)


def _app_memoria_nomeada(texto):
    """Resposta direta das chaves nomeadas (fatos; licoes só p/ trade).

    Devolve a linha "📚 Da minha memória: ..." ou None. Nunca levanta."""
    try:
        _fatos_mem = zf_mem_ler()
    except Exception:
        _fatos_mem = []
    for _fato in (_fatos_mem or []):
        if not isinstance(_fato, dict):
            continue
        _pergunta_fato = str(_fato.get("p") or "")
        if _pergunta_fato and (texto.lower() in _pergunta_fato.lower()
                               or _pergunta_fato.lower() in texto.lower()):
            return "📚 Da minha memória:\n\n%s" % _fato.get("r", "")
    if any(k in texto.lower() for k in ("trade", "alavanc", "grafico", "gráfico", "suporte", "risco", "mercado", "btc", "futuros")):
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
            _ttl = _ttl_leitura("memoria/licoes_trades.json")
        except Exception:
            _ttl = 300
        _agora = time.time()
        if (_E13_LICOES_CACHE.get("dados") is not None
                and _agora - _E13_LICOES_CACHE.get("ts", 0) < _ttl):
            _licoes = _E13_LICOES_CACHE["dados"]
        else:
            try:
                _raw = zf_b2_get_v2("memoria/licoes_trades.json")
                _licoes = json.loads(_raw.decode("utf-8"))
            except Exception:
                return None
            _E13_LICOES_CACHE["ts"] = _agora
            _E13_LICOES_CACHE["dados"] = _licoes
        if isinstance(_licoes, dict):
            for _lista in (_licoes.get("padroes_positivos") or [], _licoes.get("alertas_negativos") or []):
                for _licao in (_lista or []):
                    if not isinstance(_licao, dict):
                        continue
                    _motivo = str(_licao.get("motivo") or "")
                    _simbolo = str(_licao.get("simbolo") or "")
                    if (_motivo and texto.lower() in _motivo.lower()) or (_simbolo and _simbolo.lower() in texto.lower()):
                        return ("📚 Da minha memória:\n\n%s %s: líquido %+.4f USDT — %s"
                                % (_simbolo, _licao.get("lado") or "",
                                   float(_licao.get("resultado_liquido_usdt") or 0.0), _motivo))
    return None


def gerar_resposta(texto):
    estudos = buscar_estudos_trade_b2(texto, limite=2, incluir_licoes=False)
    if estudos and any(k in texto.lower() for k in ("estudo", "trade", "alavanc", "grafico", "gráfico", "suporte", "risco")):
        top = estudos[0]
        return f"📘 De estudo_trade/ ({top.get('topico','')}):\n\n{top.get('resumo','')}"

    # REGRA B2 (E-13): sem scan de prefixo — leitura de chaves nomeadas
    # com TTL 300 s (fatos via zf_mem_ler; licoes_trades só se a pergunta
    # for de trade). Zero scan de prefixo memoria/ e zero downloads de
    # chaves sem nome.
    _memoria_nomeada = _app_memoria_nomeada(texto)
    if _memoria_nomeada:
        return _memoria_nomeada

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
