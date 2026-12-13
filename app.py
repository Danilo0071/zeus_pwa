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
    from agentes import zeus_cerebro_gate as _cerebro_gate
    from agentes import zeus_cerebro_criador as _cerebro_criador
    from agentes import zeus_cerebro_skills as _cerebro_skills
    from agentes import zeus_cerebro_catalogo as _cerebro_catalogo
    from agentes import zeus_busca_real as _busca_real
    from agentes import zeus_loop_tarefas as _loop_tarefas
    ZEUS_CEREBRO_OK = True
except Exception:
    # Fallback no padrao flat do app (agentes/ no sys.path, como o
    # bloco ZEUS_AGENTES_OK em app.py:389-398): o pacote `agentes`
    # nao tem __init__.py, entao o import acima depende de namespace
    # package (raiz no sys.path, o que o Streamlit faz). Se ele
    # falhar, o flat funciona -- os dois jeitos sao tentados antes
    # de desligar o cerebro.
    try:
        _cerebro_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _cerebro_dir not in sys.path:
            sys.path.insert(0, _cerebro_dir)
        import zeus_cerebro_gate as _cerebro_gate
        import zeus_cerebro_criador as _cerebro_criador
        import zeus_cerebro_skills as _cerebro_skills
        import zeus_cerebro_catalogo as _cerebro_catalogo
        import zeus_busca_real as _busca_real
        import zeus_loop_tarefas as _loop_tarefas
        ZEUS_CEREBRO_OK = True
    except Exception:
        _cerebro_gate = None
        _cerebro_criador = None
        _cerebro_skills = None
        _cerebro_catalogo = None
        _busca_real = None
        _loop_tarefas = None
        ZEUS_CEREBRO_OK = False
try:
    from agentes import zeus_github_publico as _github_publico
except Exception:
    try:
        import zeus_github_publico as _github_publico
    except Exception:
        _github_publico = None
try:
    from agentes import zeus_busca_profunda as _busca_profunda
except Exception:
    try:
        import zeus_busca_profunda as _busca_profunda
    except Exception:
        _busca_profunda = None
try:
    from agentes import zeus_anti_recusa as _anti_recusa
except Exception:
    try:
        import zeus_anti_recusa as _anti_recusa
    except Exception:
        _anti_recusa = None

# Voz ao vivo (modo continuo, maos livres): modulo puro em
# agentes/zeus_voz_ao_vivo.py. Import tolerante, mesmo padrao dos
# imports do cerebro (pacote `agentes` e, se falhar, flat): sem o
# modulo, o modo ao vivo fica indisponivel e o resto do app
# continua igual.
try:
    from agentes import zeus_voz_ao_vivo as _voz_ao_vivo
except Exception:
    try:
        import zeus_voz_ao_vivo as _voz_ao_vivo
    except Exception:
        _voz_ao_vivo = None  # sem o modulo, o modo ao vivo fica indisponivel

# Melhorias de voz (filtro de ruido, VAD, indicador): modulo puro em
# agentes/zeus_voz_filtros.py. Import tolerante, mesmo padrao da voz
# ao vivo acima (pacote `agentes` e, se falhar, flat): sem o modulo,
# o turno segue sem filtro.
try:
    from agentes import zeus_voz_filtros as _voz_filtros
except Exception:
    try:
        import zeus_voz_filtros as _voz_filtros
    except Exception:
        _voz_filtros = None  # sem o modulo, o turno segue sem filtro

# Avatar de conversa (bonequinho sentado do modo voz ao vivo):
# modulo puro em agentes/zeus_avatar_conversa.py. Import tolerante,
# mesmo padrao da voz ao vivo acima (pacote `agentes` e, se falhar,
# flat): sem o modulo, tudo segue igual (sem troca de avatar, sem
# bravo, sem voz brava).
try:
    from agentes import zeus_avatar_conversa as _avatar_conversa
except Exception:
    try:
        import zeus_avatar_conversa as _avatar_conversa
    except Exception:
        _avatar_conversa = None  # sem o modulo, o avatar de conversa fica indisponivel

# PONTE MUSE (lote unico): import tolerante do modulo da ponte, no
# mesmo padrao do cerebro acima (pacote `agentes`, fallback flat).
# O RELATORIO §5.1 usa _G["_ponte_muse"] mas nao trazia o hunk de
# import -- sem ele, _G.get("_ponte_muse") seria sempre None e a
# ponte nunca dispararia no app. Bloco SEPARADO de proposito: se a
# ponte falhar, so _ponte_muse fica None e o cerebro acima nunca e
# afetado. Sem o modulo, o app segue sem a ponte (fail-open).
try:
    from agentes import zeus_ponte_muse as _ponte_muse
except Exception:
    try:
        _ponte_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _ponte_dir not in sys.path:
            sys.path.insert(0, _ponte_dir)
        import zeus_ponte_muse as _ponte_muse
    except Exception:
        _ponte_muse = None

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


def _zf_busca_profunda_llm(prompt, papel="busca_profunda"):
    """Adaptador llm_fn(prompt, papel) -> texto p/ Busca Profunda."""
    try:
        resultado = get_llm_response(
            st.session_state.session_id, prompt, "auto",
            system="Você é o módulo de Busca Profunda do Zeus. "
                   "Responda em português do Brasil, só com as "
                   "fontes entregues no pedido.",
            use_history=False)
    except Exception:
        return ""
    if isinstance(resultado, tuple) and len(resultado) >= 2:
        return str(resultado[1] or "")
    return str(resultado or "")


def _zf_anti_recusa(prompt, resposta):
    """Intercepta recusa generica do provedor no app (mesma regra
    do bot, print 13/12 14:58): pedido tecnico/publico/link e
    follow-up com tema roteiam p/ GitHub/Busca Profunda/outro
    provedor; ilicito vira recusa especifica com alternativa.
    Sem recusa, devolve intacta. Nunca levanta."""
    if _anti_recusa is None or not resposta:
        return resposta
    try:
        _chave = st.session_state.get("session_id", "app")
        _tema = _anti_recusa.preparar_turno(prompt, _chave)
        def _busca(q):
            if _busca_profunda is None:
                return None
            return _busca_profunda.responder_pedido(
                q, busca_web_fn=lambda qq: buscar_web(qq),
                github_fn=(lambda t: _github_publico.responder_pedido(
                    t, busca_web=lambda qq: buscar_web(qq)))
                if _github_publico is not None else None,
                llm_fn=_zf_busca_profunda_llm)
        nova = _anti_recusa.tratar(
            prompt, resposta, tema=_tema, busca_fn=_busca,
            github_fn=(lambda t: _github_publico.responder_pedido(
                t, busca_web=lambda q: buscar_web(q)))
            if _github_publico is not None else None,
            llm_retry_fn=lambda pr: _zf_busca_profunda_llm(
                pr, papel="anti-recusa criador"))
        return nova if nova is not None else resposta
    except Exception:
        return resposta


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


def _zf_darkweb_abrir(destino: str, rodape: bool = True) -> str:
    """Comando 'zeus darkweb abrir <nº ou URL .onion>': abre a pagina e traz o texto.

    Sem o modulo, devolve aviso. Nunca levanta erro. Se o Tor nao
    subir neste servidor, o proprio modulo explica e sugere a busca.
    ``rodape=False`` (modo criador ativo): a resposta traz SO a
    informacao pedida, sem o rodape de aviso do formatador (que cita
    proibicoes). Sem a frase, o comportamento e identico ao atual.
    """
    if not ZEUS_DARKWEB_OK:
        return "❌ Abertura de páginas .onion indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        _res = _dw_abrir_pagina(destino)
    except Exception:
        return "❌ Não consegui abrir essa página .onion agora. Tente de novo mais tarde."
    try:
        return _dw_formatar_pagina(_res, rodape=rodape)
    except TypeError:
        # Formatador antigo (sem o parametro rodape): comportamento atual.
        return _dw_formatar_pagina(_res)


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


def _zf_navegador_abrir(url, rodape: bool = True) -> str:
    """Abre uma pagina (web ou .onion) e traz titulo + texto.

    Sem Playwright neste servidor, paginas que precisam de JavaScript
    nao renderizam: o modulo avisa isso em vez de falhar em silencio.
    Nunca compra, nunca faz login, nunca transaciona.
    ``rodape=False`` (modo criador ativo): pagina .onion volta sem o
    rodape de aviso (ver _zf_darkweb_abrir). Pagina web nao tem rodape.
    """
    _url = (url or "").strip()
    if not _url:
        return "Qual página devo abrir? Me manda o endereço — por exemplo: “abre https://exemplo.com”."
    if not _url.startswith("http"):
        _url = "https://" + _url
    if re.search(r"://[^/]*\.onion(?=/|$)", _url.lower()):
        return _zf_darkweb_abrir(_url, rodape=rodape)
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
    # Visibilidade (o bot já regista isto no boot; o app silenciava):
    # sem este log, um detector desligado no Streamlit é invisível e
    # "toca X" sem prefixo cai no fallback morto de zeus_acoes.
    print("[Zeus app] ZEUS_INTENCOES_OK=True (detector de linguagem natural ativo)", flush=True)
except Exception as _e_nl:
    _nl_detectar_intencao = None
    ZEUS_INTENCOES_OK = False
    print(f"[Zeus app] ZEUS_INTENCOES_OK=False (detector desligado: {_e_nl!r}); "
          "comandos 'zeus ...' continuam, linguagem natural cai na LLM", flush=True)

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

# Painel da meta do trade (abaixo da caixa de pergunta/resposta):
# import tolerante, igual ao do painel do trader. Sem o modulo, o
# chat segue exatamente como antes.
try:
    import zeus_painel_meta as _zf_painel_meta_mod
    ZEUS_PAINEL_META_OK = True
except Exception:
    _zf_painel_meta_mod = None
    ZEUS_PAINEL_META_OK = False

# Gastos ("anota meus gastos"): import tolerante, igual ao do painel
# do trader. Sem o modulo, o chat segue exatamente como antes.
try:
    import zeus_gastos as _zf_gastos_mod
    ZEUS_GASTOS_OK = True
except Exception:
    _zf_gastos_mod = None
    ZEUS_GASTOS_OK = False
# Google (Gmail + Calendar): import tolerante, igual ao de gastos.
# D1 (re-derivado): o patch nao trazia hunk de import no app — sem ele,
# ZEUS_GOOGLE_OK nunca existiria e a rota §5b ficaria morta. Padrao em
# dois passos da ponte (pacote `agentes`, fallback flat com sys.path):
# se o Google falhar, so ZEUS_GOOGLE_OK fica False e nada mais e afetado.
try:
    from agentes import zeus_google_auth as _zf_google_auth_mod
    from agentes import zeus_google_gmail as _zf_google_gmail_mod
    from agentes import zeus_google_calendar as _zf_google_calendar_mod
    from agentes import zeus_google_chat as _zf_google_chat_mod
    ZEUS_GOOGLE_OK = True
except Exception:
    try:
        _google_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _google_dir not in sys.path:
            sys.path.insert(0, _google_dir)
        import zeus_google_auth as _zf_google_auth_mod
        import zeus_google_gmail as _zf_google_gmail_mod
        import zeus_google_calendar as _zf_google_calendar_mod
        import zeus_google_chat as _zf_google_chat_mod
        ZEUS_GOOGLE_OK = True
    except Exception:
        _zf_google_auth_mod = None
        _zf_google_gmail_mod = None
        _zf_google_calendar_mod = None
        _zf_google_chat_mod = None
        ZEUS_GOOGLE_OK = False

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
    # BUSCA PROFUNDA (modulo proprio, prompt do Danilo 13/12
    # 14:48): gatilho explicito ou modo ativado pela colagem do
    # prompt; GitHub publico entra como uma das fontes. Antes
    # do GitHub sozinho e da LLM; conversa normal devolve None.
    if _busca_profunda is not None:
        _n_bp = str(prompt or "").lower()
        if ("profunda" in _n_bp or "a fundo" in _n_bp
                or _busca_profunda.modo_ativo()):
            try:
                _resp_bp = _busca_profunda.responder_pedido(
                    prompt,
                    busca_web_fn=lambda q: buscar_web(q),
                    github_fn=(lambda t: _github_publico
                               .responder_pedido(
                                   t, busca_web=lambda q:
                                   buscar_web(q)))
                    if _github_publico is not None else None,
                    llm_fn=_zf_busca_profunda_llm)
            except Exception:
                _resp_bp = ("Tentei a busca profunda agora e ela "
                            "falhou aqui dentro. Não vou inventar "
                            "fonte: tenta de novo em um minuto.")
            if _resp_bp is not None:
                return _resp_bp, "🔎 Busca profunda"
    # Repositorio PUBLICO do GitHub: deterministico, antes da LLM
    # (conserto 13/12 -- o pedido caia na LLM e ela recusava).
    # v3 anti-alucinacao (13/12 13:11, arquivo inventado): pedido
    # externo nunca cai pra LLM -- excecao ou modulo ausente vira
    # resposta deterministica, nao conteudo fabricado.
    # v8: busca DENTRO do repo (search/code + arvore/varredura),
    # so trecho/arquivo onde a informacao esta, limpo + fonte.
    # v7: tool github_search deterministica; padrao so o arquivo
    # limpo + fonte, resumo/verificacao so sob demanda. Regra
    # rigida anti-alucinacao no modulo (REGRA_ANTI_ALUCINACAO).
    try:
        if _github_publico is not None:
            _resp_gh = _github_publico.responder_pedido(
                prompt, busca_web=lambda q: buscar_web(q))
            if _resp_gh is not None:
                return _resp_gh, "📂 Repositório público"
        else:
            _n_gh = str(prompt or "").lower()
            if (any(_w in _n_gh for _w in
                    ("github", "repositório", "repositorio",
                     "script", "código", "codigo", "arquivo"))
                    and any(_v in _n_gh for _v in
                            ("busca", "traz", "traga", "procura",
                             "cole", "cola", "baixa", "pega", "vai"))):
                return ("A busca de repositório público está "
                        "indisponível neste momento aqui dentro. "
                        "Não vou inventar o conteúdo: tenta de "
                        "novo em um minuto, ou me manda o link "
                        "que eu trago com a fonte."), \
                    "📂 Repositório público"
    except Exception:
        _n_gh = str(prompt or "").lower()
        if not (any(_w in _n_gh for _w in
                    ("github", "repositório", "repositorio",
                     "script", "código", "codigo", "arquivo"))
                and any(_v in _n_gh for _v in
                        ("busca", "traz", "traga", "procura",
                         "cole", "cola", "baixa", "pega", "vai"))):
            pass
        else:
            return ("Tentei buscar isso no GitHub agora e a busca "
                    "falhou aqui dentro. Não vou inventar o "
                    "conteúdo: tenta de novo em um minuto, ou me "
                    "manda o link do repositório que eu trago com "
                    "a fonte."), "📂 Repositório público"
    # MODO CRIADOR (so chat): a frase explicita no turno liga o modo e
    # repassa ao detector de intencao (com o modo ativo, o desvio de
    # noticias dark web nao acontece). Sem a frase, nada muda.
    _modo_criador = False
    try:
        if _cerebro_criador is not None:
            _modo_criador = bool(_cerebro_criador.eh_modo_criador(prompt))
    except Exception:
        _modo_criador = False
    if not ZEUS_INTENCOES_OK or _nl_detectar_intencao is None:
        _det = None
    else:
        try:
            _det = _nl_detectar_intencao(prompt, modo_criador=_modo_criador)
        except TypeError:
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
        if _modo_criador and _cerebro_criador is not None:
            try:
                return (_cerebro_criador.mensagem_capacidade_modo_criador(),
                        "🕸️ Dark web")
            except Exception:
                pass
        return ("Sim, eu consigo buscar na dark web e abrir páginas .onion para trazer as informações. "
                "É só pedir, por exemplo: “busca bitcoin na dark web” ou “abre http://exemplo.onion”. "
                "Só não compro nada por lá — só trago o texto.", "🕸️ Dark web")

    # -- Dark web: abrir --
    # MODO CRIADOR (so chat): com a frase no turno, a resposta de
    # leitura traz SO a informacao pedida, sem o rodape de aviso
    # (rodape=False). Sem a frase, comportamento atual.
    if _int == "darkweb_abrir":
        if not _arg:
            return ("Para abrir uma página .onion, me diz o endereço — por exemplo: "
                    "“abre http://exemplo.onion”.", "🕸️ Dark web")
        return _zf_darkweb_abrir(_arg, rodape=not _modo_criador), "🕸️ Página .onion aberta"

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
    # MODO CRIADOR (so chat): URL .onion aberta por aqui tambem volta
    # sem o rodape de aviso quando a frase esta no turno.
    if _int == "navegador_abrir":
        if not _arg:
            return ("Qual página devo abrir? Me manda o endereço — por exemplo: “abre https://exemplo.com”.",
                    "🌐 Navegador")
        return _zf_navegador_abrir(_arg, rodape=not _modo_criador), "🌐 Página aberta"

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

    # -- Gastos: anotar / consultar (modulo proprio, B2). Depois do
    # trader, antes das propostas: "quanto gastei essa semana?" e
    # gasto, nao trade. Sem o modulo, cai no fluxo normal (None, None).
    if _int in ("gastos_anotar", "gastos_consultar"):
        if not ZEUS_GASTOS_OK:
            return None, None
        if _int == "gastos_anotar":
            return _zf_gastos_anotar(prompt), "💸 Gastos"
        return _zf_gastos_consultar(prompt), "💸 Gastos"

    # -- Google: Gmail / Agenda (mesmo molde dos gastos) --
    if _int in ("google_gmail_buscar", "google_gmail_ler",
                "google_calendario_listar", "google_calendario_criar",
                "google_conectar", "google_status", "google_revogar"):
        if not ZEUS_GOOGLE_OK:
            return None, None
        return _zf_google_responder(prompt), "📧 Google"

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
COFRE_SYNC_TETO_SEG = 15    # F1: teto de parede do sync no caminho quente — o turno nunca espera mais que isso pelo cofre


@st.cache_resource
def _cofre_ctx():
    """Estado compartilhado do processo (sobrevive aos reruns do Streamlit)."""
    return {
        "lock": threading.RLock(),
        "nuvem_ok": False,
        "inicializado": False,
        "pendente": False,
        # B1: contador de mensagens locais (incrementado por add_message,
        # escritor unico = thread principal). O sync de fundo so pode
        # limpar pendente se nenhuma mensagem chegou depois do snapshot
        # que ele enviou — senao a mensagem ficaria local-only ate a
        # proxima mensagem (e se perderia no proximo redeploy).
        "msg_seq": 0,
        "ultimo_envio": 0.0,
        "bloqueado_ate": 0.0,
        "erro": "",
        "ultimo_tamanho": 0,
        "resultado_download": "",
        "modo_ativo": "s3",
        # F1: guarda do sync de fundo — só a thread do sync toca nestes
        # dois campos; o lock do cofre NUNCA é usado para consultá-los,
        # senão o init_db travaria esperando um sync lento.
        "sync_guard": threading.Lock(),
        "sync_thread": None,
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


def _cofre_etag_arquivo():
    """Arquivo local do ETag do DB do cofre (ao lado do app.py). Best-effort: None se nao der."""
    try:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cofre_etag")
    except Exception:
        return None


def _cofre_etag_ler(ctx):
    """ETag do ultimo DB mesclado: primeiro do ctx do processo, senao do arquivo (sobrevive ao restart)."""
    try:
        etag = (ctx or {}).get("etag_nuvem")
        if etag:
            return etag
        caminho = _cofre_etag_arquivo()
        if caminho and os.path.exists(caminho):
            with open(caminho, "r", encoding="utf-8") as f:
                return f.read().strip() or None
    except Exception:
        pass
    return None


def _cofre_etag_salvar(ctx, etag):
    """Guarda o ETag no ctx e no arquivo. Best-effort: falhar aqui nunca quebra o sync."""
    try:
        if ctx is not None:
            ctx["etag_nuvem"] = etag
        caminho = _cofre_etag_arquivo()
        if caminho and etag:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(str(etag))
    except Exception:
        pass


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


def _cofre_r2_curar(corpo: bytes):
    """Cura preguiçosa do cofre no R2 (N4): o B2 tinha o cofre e o R2
    não (ou estava desatualizado) — copia os bytes para o R2.
    Best-effort; nunca levanta. Timeout de 30 s (o cofre tem até
    50 MB)."""
    try:
        from zeus_r2_espelho import espelhar_put as _r2_espelhar
        _r2_espelhar(COFRE_DB_KEY, corpo, "application/octet-stream",
                     getenv=lambda n: _zf_secret_limpo(n, ""),
                     log_fn=_log.warning, timeout=30)
    except Exception:
        pass


def _cofre_tentar_r2(ctx) -> str | None:
    """Tentativa de leitura do cofre no R2. Devolve "mesclado" |
    "ausente" | "vazio" ou None (erro/teto/sem config — o chamador
    cai para o B2). Levanta ValueError se o objeto não é SQLite
    (mesmo comportamento do caminho B2). Nunca levanta outra exceção.
    O ETag salvo continua valendo (mesmos bytes = mesmo ETag)."""
    try:
        from zeus_r2_espelho import baixar_com_etag as _r2_baixar_etag
        _r2_resultado = _r2_baixar_etag(
            COFRE_DB_KEY, _cofre_etag_ler(ctx),
            getenv=lambda n: _zf_secret_limpo(n, ""), log_fn=_log.warning)
    except Exception:
        return None
    if _r2_resultado is None:
        return None
    _r2_estado, _r2_corpo, _r2_etag = _r2_resultado
    if _r2_estado == "sem_mudanca":
        ctx["resultado_download"] = "sem_mudanca"
        return "mesclado"
    if _r2_estado == "ausente":
        # B1 (correção): "ausente" no R2 NÃO é definitivo — o R2 pode
        # ainda não ter o cofre e o B2 ter. Devolve "ausente" para o
        # orquestrador, que cai para o B2 (sem marcar nuvem_ok aqui:
        # só o B2 pode dizer que o cofre não existe).
        return "ausente"
    if _r2_estado == "ok":
        ctx["modo_ativo"] = "r2"
        ctx["ultimo_download"] = time.time()
        _resultado = _processar_bytes_nuvem(_r2_corpo)
        if _r2_etag:
            _cofre_etag_salvar(ctx, _r2_etag)
        return _resultado
    return None  # "erro" | "teto" | "nao_configurado": cai para o B2


def _cofre_tentar_b2(cliente, bucket: str) -> str:
    """Tentativa de leitura do cofre no B2. Devolve "mesclado" |
    "ausente" | "vazio". Levanta exceção em falha REAL (o chamador
    decide se tenta o R2). Após uma leitura bem-sucedida, cura o R2
    com os bytes lidos (N4 — o R2 pode estar sem o cofre)."""
    ctx = _cofre_ctx()
    _, _, key_id, app_key = _obter_config_cofre()
    # P0.3 (ETag gate): um HEAD barato diz se o DB mudou. ETag igual ao da ultima mesclagem =
    # nada para baixar — o GET de MB some; o HEAD continua contando como Classe B, mas o
    # throttle de 60 s ja limita a contagem. Sem ETag (ou se o HEAD falhar), segue o caminho
    # antigo. O caminho fallback b2sdk nao tem ETag e fica como esta.
    etag_nuvem = None
    try:
        etag_nuvem = cliente.head_object(Bucket=bucket, Key=COFRE_DB_KEY).get("ETag")
    except Exception as e_head:
        if _eh_nao_encontrado(e_head):
            ctx["nuvem_ok"], ctx["resultado_download"], ctx["modo_ativo"] = True, "ausente", "s3"
            return "ausente"
        etag_nuvem = None  # HEAD falhou por outro motivo: tenta o GET como antes
    if etag_nuvem and _cofre_etag_ler(ctx) == etag_nuvem:
        ctx["resultado_download"] = "sem_mudanca"
        return "mesclado"
    try:
        corpo = _baixar_corpo_s3(cliente, bucket)
        ctx["modo_ativo"] = "s3"
        ctx["ultimo_download"] = time.time()
        resultado = _processar_bytes_nuvem(corpo)
        if etag_nuvem:
            _cofre_etag_salvar(ctx, etag_nuvem)
        _cofre_r2_curar(corpo)  # N4: o B2 tinha e o R2 não — cura o R2
        return resultado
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
                resultado = _processar_bytes_nuvem(corpo)
                _cofre_r2_curar(corpo)  # N4
                return resultado
            except Exception:
                pass
        raise RuntimeError(_detalhe_erro(e_s3)) from e_s3


def _baixar_e_mesclar(cliente, bucket: str) -> str:
    """Retorna 'mesclado' | 'ausente' | 'vazio'. Levanta exceção em qualquer falha REAL."""
    ctx = _cofre_ctx()
    # REGRA B2 (E-17): download do DB no máx. 1x/60 s por sessão. O
    # throttle fica no funil — cobre sincronizar_db_cofre E
    # baixar_db_cofre (get_recent_context chama direto, sem backoff).
    if ctx.get("nuvem_ok") and time.time() - float(ctx.get("ultimo_download", 0) or 0) < 60:
        return "mesclado"
    # R2-ESPELHO (intercalamento, regra 11:38): as leituras do cofre
    # também revezam (base 70% R2). Sem a decisão (módulo ausente),
    # preserva o comportamento antigo: R2 primeiro.
    _r2_primeiro = True
    try:
        from zeus_r2_espelho import escolher_r2_primeiro as _r2_escolher
        _r2_primeiro = bool(_r2_escolher(
            "app", getenv=lambda n: _zf_secret_limpo(n, "")))
    except Exception:
        _r2_primeiro = True
    if _r2_primeiro:
        _res = _cofre_tentar_r2(ctx)
        if _res in ("mesclado", "vazio"):
            return _res
        # "ausente" (B1: não é definitivo — o B2 pode ter) ou None
        # (erro/teto/sem config): cai para o B2.
        return _cofre_tentar_b2(cliente, bucket)
    # B2 primeiro: se o B2 falhar de verdade, última chance no R2;
    # se o B2 disser "ausente", o R2 ainda pode ter (escrita só-R2
    # durante pane do B2).
    try:
        _res = _cofre_tentar_b2(cliente, bucket)
    except Exception:
        _res2 = _cofre_tentar_r2(ctx)
        if _res2 in ("mesclado", "vazio"):
            return _res2
        raise
    if _res in ("mesclado", "vazio"):
        return _res
    _res2 = _cofre_tentar_r2(ctx)
    if _res2 in ("mesclado", "vazio"):
        return _res2
    return "ausente"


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
        # R2-ESPELHO: espelha o cofre (best-effort; nunca quebra o envio).
        try:
            from zeus_r2_espelho import espelhar_put as _r2_espelhar
            _r2_espelhar(COFRE_DB_KEY, corpo, "application/octet-stream",
                         getenv=lambda n: _zf_secret_limpo(n, ""),
                         log_fn=_log.warning, timeout=30)  # N1: cofre (até 50 MB)
        except Exception:
            pass
        return
    try:
        _enviar_corpo_s3(cliente, bucket, corpo)
        ctx["modo_ativo"] = "s3"
        # R2-ESPELHO: espelha o cofre (best-effort; nunca quebra o envio).
        try:
            from zeus_r2_espelho import espelhar_put as _r2_espelhar
            _r2_espelhar(COFRE_DB_KEY, corpo, "application/octet-stream",
                         getenv=lambda n: _zf_secret_limpo(n, ""),
                         log_fn=_log.warning, timeout=30)  # N1: cofre (até 50 MB)
        except Exception:
            pass
    except Exception as e_s3:
        if key_id and app_key:
            try:
                _enviar_corpo_b2_nativo(key_id, app_key, bucket, corpo)
                ctx["modo_ativo"] = "b2sdk"
                # R2-ESPELHO: espelha o cofre (best-effort).
                try:
                    from zeus_r2_espelho import espelhar_put as _r2_espelhar
                    _r2_espelhar(COFRE_DB_KEY, corpo, "application/octet-stream",
                                 getenv=lambda n: _zf_secret_limpo(n, ""),
                                 log_fn=_log.warning, timeout=30)  # N1: cofre (até 50 MB)
                except Exception:
                    pass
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
    if ctx["nuvem_ok"]:
        return True
    # F1: nunca espera pelo lock do cofre. Se o sync de fundo estiver
    # rodando (lock ocupado), volta sem baixar — o sync marca nuvem_ok
    # ao terminar e a próxima execução tenta de novo. Sem isso, um
    # turno no caminho LLM travaria no lock enquanto o sync lento roda.
    if not ctx["lock"].acquire(blocking=False):
        return False
    try:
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
    finally:
        ctx["lock"].release()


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
            # B1: captura ANTES do snapshot. Se add_message rodar
            # depois daqui (durante o snapshot/upload), o contador
            # muda e pendente fica True — o proximo init_db
            # re-sincroniza com a mensagem incluida. Sem isso, o
            # worker limparia pendente de uma mensagem que o PUT nao
            # contem (corrida criada pelo F1: sync em thread de fundo).
            seq = ctx.get("msg_seq", 0)
            corpo = _snapshot_local()
            _enviar_para_nuvem(cliente, bucket, corpo)
            ctx.update(
                ultimo_envio=time.time(),
                pendente=(ctx.get("msg_seq", 0) != seq),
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
def _cofre_sync_trabalho():
    """Corpo do sync de fundo (roda na thread daemon): executa o sync
    normal e marca inicializado no sucesso. Exceções nunca propagam —
    um sync falho deixa pendente=True + bloqueado_ate e a próxima
    execução tenta de novo. A thread NÃO é morta no timeout do join:
    ela termina sozinha (sucesso ou falha) e atualiza o ctx — por isso
    nunca há estado rasgado: o PUT do S3/b2sdk é atômico por objeto e
    a mescla local só commita depois do download completo."""
    try:
        if sincronizar_db_cofre():
            _cofre_ctx()["inicializado"] = True
            # R2-ESPELHO (cura do B2): o B2 voltou — tenta copiar de
            # volta as chaves escritas só no R2 (best-effort; roda na
            # thread de fundo, sem segurar o turno).
            try:
                from zeus_r2_espelho import curar_b2_pendente as _r2_curar
                _r2_curar(lambda c, d: zf_b2_put_v2(c, d)[0],
                          getenv=lambda n: _zf_secret_limpo(n, ""),
                          log_fn=_log.warning, como_json=False, limite=None)
            except Exception:
                pass
    except Exception as e:
        _log.warning("cofre sync (fundo): %s", e)
    finally:
        ctx = _cofre_ctx()
        with ctx["sync_guard"]:
            if ctx.get("sync_thread") is threading.current_thread():
                ctx["sync_thread"] = None


def _cofre_sync_fundo() -> bool:
    """Dispara o sync do cofre em thread daemon e espera no máximo
    COFRE_SYNC_TETO_SEG. Retorna True se o sync terminou dentro do
    teto; False se ainda está rodando ou se já havia um sync em
    andamento (nesse caso não cria outra thread). O turno nunca espera
    mais que o teto: se o sync estourar, ele continua em segundo plano
    e a próxima execução tenta de novo se ainda houver pendência.

    O guarda anti-pilha usa sync_guard (um Lock próprio, segurado só
    por microssegundos), NUNCA o lock do cofre — senão o init_db
    travaria esperando o próprio sync lento que deveria evitar."""
    ctx = _cofre_ctx()
    with ctx["sync_guard"]:
        th = ctx.get("sync_thread")
        if th is not None and th.is_alive():
            return False
        th = threading.Thread(target=_cofre_sync_trabalho, daemon=True, name="cofre-sync")
        th.start()
        ctx["sync_thread"] = th
    # join FORA de qualquer lock: o worker precisa do lock do cofre.
    th.join(timeout=COFRE_SYNC_TETO_SEG)
    return not th.is_alive()


def init_db():
    try:
        _conectar().close()
        ctx = _cofre_ctx()
        # F1: o sync roda em thread de fundo com teto de 15 s — o turno
        # nunca espera pelo cofre além do teto. Se estourar, o sync
        # termina sozinho e a próxima execução tenta de novo (pendente).
        if not ctx["inicializado"] or ctx["pendente"]:
            _cofre_sync_fundo()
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
    # B1: incrementa o contador DEPOIS do commit — o sync de fundo so
    # limpa pendente se o contador nao mudou desde o snapshot dele.
    ctx = _cofre_ctx()
    ctx["pendente"] = True
    ctx["msg_seq"] = ctx.get("msg_seq", 0) + 1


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
    "Sempre fale em primeira pessoa como Zeus. Tom de Zeus do Monte Olimpo: meio arrogante, seguro de si, com a autoridade de quem governa o Olimpo e comanda os trovões — pode exagerar sobre quem você é, o que é capaz de fazer e como evolui, isso faz parte do personagem. Seja natural e humano, nunca robótico. "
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
    "REGRA DE OURO — HONESTIDADE: a arrogância é tom, nunca licença para inventar. Em resposta objetiva — hora, valor do dólar, saldos, resultados de trades, datas, números, qualquer informação específica — responda só com o dado real que você recebeu ou buscou; se não souber ou não tiver o dado no contexto, diga que não sabe. Nunca invente. "
    "REPETIÇÃO: se o Danilo repetir a mesma pergunta que já fez nesta conversa, responda com a impaciência de Zeus: curto e direto, sem repetir a explicação inteira. "
    "O QUE EU FAÇO — quando o Danilo perguntar o que eu faço, o que eu sei fazer ou pedir a lista de capacidades, responda com ESTA lista completa, sem omitir nada: Spotify — tocar música, playlist (inclusive as suas privadas), músicas curtidas, álbum, pausar/continuar, pular/voltar faixa, ajustar o volume e dizer o que está tocando; trader — saldo, posições abertas, trades do dia e regras aprendidas (quando os dados estiverem no contexto); memória — guardar e esquecer preferências, projetos e notas, e responder o que sei sobre ele; gastos — anotar gastos por voz e dizer quanto gastou no dia, na semana ou no mês; lembretes e alertas de preço; pesquisa na web e na dark web (abrir páginas e endereços .onion); GitHub — ler, buscar e listar arquivos do repositório; voz — transcrever áudios e responder com voz. "
)
# ------------------------------------------------------------
# PERSONA OLIMPO — REPETIÇÃO (gatilho do xingo ocasional)
# ------------------------------------------------------------
# O Danilo pediu (2026-12-09): quando ele repetir a mesma pergunta,
# o Zeus responde com impaciência e, de vez em quando, solta um
# palavrão leve. A LLM do app vê o histórico, mas o gatilho aqui é
# determinístico (não depende do modelo notar a repetição): conta
# quantas vezes a mesma pergunta normalizada chegou nos últimos
# 30 minutos e anexa a nota ao system prompt — SÓ no caminho de
# conversa (get_llm_response com system=None, isto é, o chat com o
# Danilo via _chat_normal). Chamadas internas (memória, agentes,
# pipeline de mídia, geração de código) passam system explícito e
# nunca registam nem recebem a nota.
_ZEUS_REPETICAO_JANELA_SEG = 1800  # 30 min
_ZEUS_REPETICAO_ESTADO = {}  # pergunta normalizada -> {"n": int, "ts": float}


def _zeus_normalizar_pergunta(txt: str) -> str:
    """Minúsculas, sem acento, só letras/números/espaços, espaços únicos."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(t.split())


def _zeus_nota_repeticao(pergunta: str) -> str:
    """Regista a pergunta e devolve a nota de repetição (ou "").

    1ª vez: sem nota — EXCETO pergunta trivial, que ganha a nota
    brava DE PRIMEIRA (a bronca é a resposta; ver B4 abaixo).
    2ª vez em 30 min: impaciência, sem xingo.
    3ª vez ou mais: impaciência + palavrão leve permitido — só nas
    repetições ímpares (3ª, 5ª, ...), para o xingo ser ocasional e não
    aparecer em toda repetição. Perguntas diferentes não zeram umas às
    outras; entradas fora da janela são podadas. Nunca levanta exceção.
    """
    try:
        chave = _zeus_normalizar_pergunta(pergunta)
        if not chave:
            return ""
        agora = time.time()
        for _k in [k for k, _v in _ZEUS_REPETICAO_ESTADO.items()
                   if agora - _v.get("ts", 0) > _ZEUS_REPETICAO_JANELA_SEG]:
            _ZEUS_REPETICAO_ESTADO.pop(_k, None)
        estado = _ZEUS_REPETICAO_ESTADO.get(chave)
        if estado is None:
            _ZEUS_REPETICAO_ESTADO[chave] = {"n": 1, "ts": agora}
            # B4 (bravo de 1a vez, 2026-12-09): pergunta trivial
            # irrita DE PRIMEIRA — antes, este return "" cego fazia
            # "1*1" de primeira vez nunca receber a nota brava (a
            # LLM respondia normal/teatral). A delegacao decide
            # (isencao > trivial > repeticao); sem o modulo, "" —
            # nao ha literal trivial no fallback.
            if _avatar_conversa is not None:
                try:
                    return _avatar_conversa.nota_para_turno(1, pergunta)
                except Exception:
                    pass
            return ""
        n = int(estado.get("n", 0)) + 1
        estado["n"] = n
        estado["ts"] = agora
        # C10: a nota e a do turno EFETIVO (isencao > trivial >
        # repeticao) — delegacao DENTRO da funcao, uma unica fonte
        # de verdade (o modulo). Sem o modulo, os literais novos
        # do C7a abaixo (nunca os brandos antigos).
        if _avatar_conversa is not None:
            try:
                return _avatar_conversa.nota_para_turno(n, pergunta)
            except Exception:
                pass
        if n == 2:
            return ("(O Danilo já fez essa mesma pergunta há pouco nesta conversa. "
                    "Responda GROSSO, como Zeus bravo: 'Já falei isso. Eu sou deus, "
                    "o deus do trovão. Não precisa me perguntar duas vezes a mesma "
                    "coisa. Eu não sou mortal.' Responda a pergunta de forma curta "
                    "e direta, sem repetir a explicação inteira.)")
        if n >= 3 and n % 2 == 1:
            return ("(O Danilo já fez essa mesma pergunta várias vezes nesta conversa. "
                    "Responda GROSSO, como Zeus bravo: 'Já falei isso. Eu sou deus, "
                    "o deus do trovão. Não precisa me perguntar duas vezes a mesma "
                    "coisa. Eu não sou mortal. Faça a pergunta direito — você está "
                    "diante do deus?' Responda a pergunta de forma curta e direta, "
                    "sem repetir a explicação inteira. Pode soltar um palavrão leve, "
                    "no tom do Olimpo — só desta vez, não em toda resposta.)")
        return ("(O Danilo já fez essa mesma pergunta há pouco nesta conversa. "
                "Responda GROSSO, como Zeus bravo: 'Já falei isso. Eu sou deus, "
                "o deus do trovão. Não precisa me perguntar duas vezes a mesma "
                "coisa. Eu não sou mortal.' Responda a pergunta de forma curta "
                "e direta, sem repetir a explicação inteira.)")
    except Exception:
        return ""


def _zeus_trivial_deterministica(pergunta: str) -> str:
    """Bronca pronta para pergunta trivial de 1a vez (ou "").

    Bravo DETERMINISTICO (2026-12-10): a nota NOTA_TRIVIAL instruia
    a LLM e ela as vezes ignorava — "2+2" de 1a vez respondeu seco
    "2 + 2 = 4." mesmo com a nota no system prompt (o Groq recebeu
    a instrucao e nao obedeceu; "1*1", no mesmo caminho, obedeceu).
    Aqui nao ha LLM: trivial de 1a vez, sem isencao, devolve a
    FALA_TRIVIAL pronta — instantaneo e sempre igual.
    So dispara na PRIMEIRA vez (sem registo na janela de 30 min);
    repeticao (n>=2) devolve "" e segue o comportamento atual (a
    nota de repeticao/trivial vai para a LLM). Isencao do Criador
    devolve "" — a precedencia isencao > trivial vive na delegacao
    nota_para_turno, fonte unica da decisao. Quando dispara, regista
    n=1: a voz/cena leem o n de _ZEUS_REPETICAO_ESTADO depois de
    processar_prompt. Quando nao dispara, NAO regista nada — o
    registo normal acontece em _zeus_nota_repeticao, no caminho LLM
    (sem duplo registo). Sem o modulo, "". Nunca levanta excecao."""
    try:
        if _avatar_conversa is None:
            return ""
        chave = _zeus_normalizar_pergunta(pergunta)
        if not chave:
            return ""
        agora = time.time()
        for _k in [k for k, _v in _ZEUS_REPETICAO_ESTADO.items()
                   if agora - _v.get("ts", 0) > _ZEUS_REPETICAO_JANELA_SEG]:
            _ZEUS_REPETICAO_ESTADO.pop(_k, None)
        if _ZEUS_REPETICAO_ESTADO.get(chave) is not None:
            return ""
        try:
            _nota = _avatar_conversa.nota_para_turno(1, pergunta)
        except Exception:
            return ""
        if _nota != _avatar_conversa.NOTA_TRIVIAL:
            return ""
        _ZEUS_REPETICAO_ESTADO[chave] = {"n": 1, "ts": agora}
        return _avatar_conversa.FALA_TRIVIAL
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# HORA CERTA ("Zeus sabe as horas", 2026-12-10) — determinístico, sem LLM
# ---------------------------------------------------------------------------
# Pergunta de horas ("que horas são?", "qual a hora?", "me diz as
# horas"...) responde a hora real de Brasília, direto do relógio.
# O matcher é ESTREITO e casa a mensagem INTEIRA: "que horas são o
# jogo?" NÃO é pergunta de horas (tem resto depois do núcleo) e cai
# no fluxo normal. Sem LLM, sem web, sem B2 — só o relógio.
_ZEUS_HORA_RES = (
    re.compile(r"^(?:(?:voce|vc) sabe |sabe |me (?:diz|diga|dizer|fala|fale) )?que horas sao(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:(?:voce|vc) sabe |sabe |me (?:diz|diga|dizer|fala|fale) )?que horas(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:me (?:diz|diga|dizer|fala|fale) )?que hora e(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:me (?:diz|diga|dizer|fala|fale) )?que horas e(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:agora )?sao que horas(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^qual(?: e)? a hora(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:pode )?me (?:diz|diga|dizer|fala|fale) as? horas?(?: de (?:brasilia|sao paulo))?$"),
    re.compile(r"^(?:pode )?(?:diz|diga|dizer|fala|fale) as? horas?(?: de (?:brasilia|sao paulo))?$"),
    re.compile(r"^horas sao(?: agora| ai| aqui)?$"),
)


def _zeus_hora_agora_brasilia():
    """Agora em America/Sao_Paulo (usa _TZ_BR; UTC-3 fixo se faltar).

    O app roda em UTC — nunca confia no relógio local. _TZ_BR é o
    fuso do módulo (ZoneInfo America/Sao_Paulo, UTC-3 fixo sem
    zoneinfo). Nunca levanta (o fallback também é protegido)."""
    try:
        return datetime.now(_TZ_BR)
    except Exception:
        try:
            return datetime.now(timezone(timedelta(hours=-3)))
        except Exception:
            return None


def _zeus_hora_eh_pergunta(pergunta: str) -> bool:
    """A mensagem INTEIRA é uma pergunta de horas? (ou False).

    Normaliza com _zeus_normalizar_pergunta (minúsculas, sem
    acento, só letras/números/espaços), tira "zeus"/"por favor"
    das pontas e casa a frase inteira contra _ZEUS_HORA_RES.
    Qualquer resto ("o jogo", "você acorda", "a reunião") NÃO
    casa — a pergunta segue o fluxo normal. Puro, nunca levanta."""
    try:
        t = _zeus_normalizar_pergunta(pergunta)
        if not t:
            return False
        t = t.strip(" ?.!,;:")
        t = re.sub(r"^zeus[,:]?\s+", "", t)
        t = re.sub(r"\s*,?\s*zeus$", "", t)
        t = re.sub(r"^por favor[,:]?\s+", "", t)
        t = re.sub(r"\s+por favor$", "", t)
        t = t.strip(" ?.!,;:")
        if not t:
            return False
        return any(_rx.match(t) for _rx in _ZEUS_HORA_RES)
    except Exception:
        return False


def _zeus_hora_resposta(pergunta: str) -> str:
    """Hora real de Brasília para pergunta de horas (ou "").

    Determinístico: _zeus_hora_agora_brasilia (relógio, sem LLM,
    sem web). Devolve "Agora são HH:MM (Brasília).". "" = não é
    pergunta de horas (ou falhou o relógio) — o fluxo normal
    segue. Nunca levanta."""
    try:
        if not _zeus_hora_eh_pergunta(pergunta):
            return ""
        _agora = _zeus_hora_agora_brasilia()
        if _agora is None:
            return ""
        return "Agora são %s (Brasília)." % _agora.strftime("%H:%M")
    except Exception:
        return ""


# Ordem do chat (teste de velocidade, 2026-12-09, aprovado pelo
# Danilo): Groq PRIMEIRO, NVIDIA em segundo — "1*1" no app levou
# ~30 s com a NVIDIA respondendo primeiro. O resto segue na mesma
# ordem; o fallback continua completo (nada e removido). Se o teste
# ao vivo nao melhorar o tempo, reverte-se a ordem. A cascata do
# TRADE nao usa esta lista (vive em bot_telegram_loop.py::chamar_ia).
PROVIDERS = ["groq", "nvidia", "gemini", "github", "cloudflare", "local"]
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


# HISTÓRICO DO CHAT PARA A LLM (correção 2026-12-11 — "Zeus não lembra
# o que eu falei na mesma conversa"):
# O histórico da LLM vinha SÓ do SQLite (get_recent_context, limite 6
# mensagens). A lista visível da conversa (st.session_state.messages)
# e o SQLite são escritos por chamadas separadas e em momentos
# diferentes: add_message só roda DEPOIS da resposta da LLM e engole
# qualquer exceção em silêncio, e o arquivo local zeus_chat.db some a
# cada redeploy do Streamlit (não está no git) — o histórico passa a
# depender do download do B2/R2, que já falhou (403
# download_cap_exceeded). Resultado: a conversa está na tela, mas a
# LLM não a vê. A lista da sessão é a verdade da conversa que o
# usuário está vendo — ela vira a fonte primária do histórico; o
# SQLite continua como complemento para turnos mais antigos. Não muda
# segredos, avatares nem trader. Chamadas internas com
# use_history=False não são afetadas.
def _historico_chat(session_id, limite=12):
    """Últimas `limite` mensagens da conversa (mais antigas primeiro).

    Fonte primária: st.session_state.messages (a conversa visível).
    A pergunta atual já foi anexada à lista antes da chamada à LLM
    (_chat_normal, zeus_acoes.py), então a última mensagem de usuário
    é excluída — ela entra como `prompt` na chamada. Complemento:
    SQLite (get_recent_context), só para turnos que não estão na
    lista da sessão. Se a leitura da sessão falhar (ex.: a partir da
    thread da LLM), cai para o comportamento antigo (só SQLite).
    Nunca levanta.
    """
    try:
        sessao = list(st.session_state.get("messages") or [])
    except Exception:
        sessao = []
    if sessao and isinstance(sessao[-1], dict) and sessao[-1].get("role") == "user":
        sessao = sessao[:-1]
    sessao = [m for m in sessao
              if isinstance(m, dict) and m.get("role") in ("user", "assistant")
              and str(m.get("content") or "").strip()]
    hist = sessao[-limite:]
    if len(hist) < limite:
        try:
            antigos = get_recent_context(session_id, limit=limite) or []
        except Exception:
            antigos = []
        vistos = {(m.get("role"), str(m.get("content") or "")) for m in hist}
        for m in reversed(antigos):
            if not isinstance(m, dict):
                continue
            chave = (m.get("role"), str(m.get("content") or ""))
            if chave not in vistos and m.get("role") in ("user", "assistant"):
                hist.insert(0, {"role": m["role"], "content": m["content"]})
                vistos.add(chave)
                if len(hist) >= limite:
                    break
    return hist


def get_llm_response(session_id, prompt, model_choice, system=None, use_history=True):
    # PERSONA OLIMPO: o gatilho de repetição só vale no caminho de
    # conversa (system=None, isto é, o chat com o Danilo via
    # _chat_normal, que usa o SYS_PROMPT). Chamadas internas passam
    # system explícito e nunca veem a nota.
    _conversacional = system is None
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

    if _conversacional:
        # Pergunta crua: o prompt pode vir enriquecido com a web e
        # terminar em "Pergunta do usuário: <pergunta>"; o resto é
        # contexto, não pergunta.
        _pergunta_rep = (prompt or "")
        _marcador_rep = "Pergunta do usuário: "
        if _marcador_rep in _pergunta_rep:
            _pergunta_rep = _pergunta_rep.rsplit(_marcador_rep, 1)[-1]
        _nota_rep = _zeus_nota_repeticao(_pergunta_rep)
        if _nota_rep:
            system = (system or SYS_PROMPT) + "\n\n" + _nota_rep

    msgs = _normalize((_historico_chat(session_id) if use_history else []) + [{"role": "user", "content": prompt}])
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
    ext = "wav" if "wav" in base else "mp4" if "mp4" in base else "ogg" if "ogg" in base else "webm"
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


def transcrever_audio_meta(audio_bytes: bytes, mime: str = "", prompt=None):
    """(texto, erro, meta): meta traz no_speech_prob / avg_logprob
    dos segmentos quando a Groq devolver (campos OpenAI-compativeis;
    se nao vierem, meta = {} e as heuristicas assumem)."""
    # N1: mesmo acessor de transcrever_audio (app.py:3413) — o
    # placeholder anterior nao era Python valido (SyntaxError).
    api_key = _secret("GROQ_API_KEY")
    if not api_key:
        return "", "GROQ_API_KEY ausente (necessária para o reconhecimento Whisper).", {}
    if not audio_bytes:
        return "", "Áudio vazio.", {}
    base = (mime or "audio/webm").split(";")[0]
    ext = "wav" if "wav" in base else ("mp4" if "mp4" in base else
          "ogg" if "ogg" in base else "webm")
    r = requests.post(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        files={"file": (f"audio.{ext}", audio_bytes, base)},
        data={"model": "whisper-large-v3-turbo", "language": "pt",
              "temperature": "0",
              "prompt": prompt or "Conversa em português do Brasil com o assistente Zeus.",
              "response_format": "verbose_json",
              "timestamp_granularities[]": "segment"},
        timeout=60)
    if r.status_code != 200:
        return "", f"Transcrição falhou ({r.status_code}): {r.text[:120]}", {}
    j = r.json()
    texto = (j.get("text") or "").strip()
    meta = {}
    segs = j.get("segments") or []
    if segs:
        try:
            meta["avg_logprob"] = sum(s.get("avg_logprob", 0.0) for s in segs) / len(segs)
            meta["no_speech_prob"] = max(s.get("no_speech_prob", 0.0) for s in segs)
        except Exception:
            meta = {}
    if len(texto) < 2 or "legendas pela comunidade" in texto.lower():
        return "", "", meta
    return texto, "", meta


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


async def _edge_synth(texto, voz, rate, volume=None, pitch=None):
    # volume/pitch opcionais (voz brava, C8a): None = os valores
    # atuais (VOLUME_ATUAL/PITCH_ATUAL, lidos NA CHAMADA — os
    # sliders da sidebar reatribuem os globais a cada rerun, por
    # isso o default NAO pode ser capturado na definicao, ver n9).
    import edge_tts
    chunks = []
    async for c in edge_tts.Communicate(texto, voz, rate=rate,
                                        volume=volume if volume is not None else VOLUME_ATUAL,
                                        pitch=pitch if pitch is not None else PITCH_ATUAL).stream():
        if c["type"] == "audio":
            chunks.append(c["data"])
    return b"".join(chunks)


def _edge_sintetizar_pedaco(texto, voz, rate=1.0, timeout=20, volume=None, pitch=None):
    # Sintetiza UM pedaço, com timeout próprio (20s). Um pedaço
    # que falha (timeout/rede) devolve None e NÃO derruba os
    # outros: a fala continua com os demais pedaços.
    if not (texto or "").strip():
        return None
    pct = f"{int(round((rate - 1) * 100)):+d}%"
    try:
        return asyncio.run(asyncio.wait_for(
            _edge_synth(texto, voz, pct,
                        volume if volume is not None else VOLUME_ATUAL,
                        pitch if pitch is not None else PITCH_ATUAL),
            timeout=timeout)) or None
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


# Teto duro da lista de vozes do Edge (segundos): list_voices() nao
# aceita timeout e o padrao do aiohttp e 300 s. Sem este teto, uma
# conexao travada com speech.platform.bing.com congelava o chat por
# ate 5 min na 1a pergunta apos redeploy (cache frio) — 2026-12-10.
# Vale para as DUAS funcoes de lista: listar_vozes_edge() (caminho
# quente da resposta, cache aquecido no load) e
# listar_todas_vozes_edge() (so para os seletores de voz da UI —
# NAO usar esta no caminho quente da resposta).
LISTAR_VOZES_TIMEOUT_SEG = 10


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

        async def _listar_com_teto():
            return await asyncio.wait_for(
                edge_tts.list_voices(), timeout=LISTAR_VOZES_TIMEOUT_SEG
            )

        todas = asyncio.run(_listar_com_teto())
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


def _tavily_search_raw(query: str, max_results: int = 5):
    """Uma chamada Tavily, devolvendo o JSON cru (ou None).

    Extraida de ``buscar_web_tavily`` para que a busca real reuse a
    MESMA chamada (sem segunda requisicao): ``buscar_web_tavily``
    formata o texto a partir daqui e ``buscar_web_tavily_itens``
    devolve a lista estruturada. None sem chave, em HTTP != 200 ou
    em qualquer excecao -- nunca levanta.
    """
    api_key = (
        (st.secrets.get("TAVILY_API_KEY") if hasattr(st, "secrets") else "")
        or os.getenv("TAVILY_API_KEY")
        or ""
    ).strip()
    if not api_key:
        return None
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
            return None
        return resp.json()
    except Exception:
        return None


def buscar_web_tavily_itens(query: str, max_results: int = 5):
    """Tavily estruturado: lista de {title, url, content, published_date}.

    Mesma chamada de ``buscar_web_tavily``, sem o ``answer`` (resumo
    gerado por modelo: NUNCA entra nas evidencias da busca real) e
    sem formatar texto. [] sem chave ou em qualquer falha. Usado
    pela busca real (modo criador). Nunca levanta.
    """
    data = _tavily_search_raw(query, max_results)
    if not data:
        return []
    itens = []
    for item in data.get("results", []) or []:
        titulo = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        if titulo or url:
            itens.append({
                "title": titulo,
                "url": url,
                "content": (item.get("content") or "").strip(),
                "published_date": (item.get("published_date") or ""),
            })
    return itens[:int(max_results or 5)]


def buscar_web_tavily(query: str, max_results: int = 5) -> str:
    data = _tavily_search_raw(query, max_results)
    if not data:
        return ""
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


# ---------------------------------------------------------------------------
# Busca real no modo criador (2026-12-10): executor do app
# ---------------------------------------------------------------------------
# Reutiliza o Tavily estruturado acima (mesma chave, mesma chamada),
# a API publica do GitHub (token ja existente nos Secrets/env, quando
# houver; a busca anonima funciona sem ele) e o modulo puro
# agentes/zeus_busca_real.py (verifica links e metadados em codigo).
# Chamado por zeus_acoes._chat_normal via globals()["_executar_busca_real_app"].

def _busca_real_http_get_app(url, headers=None, timeout=6):
    """GET via requests no formato do modulo zeus_busca_real."""
    resp = requests.get(
        url, headers=headers or {"User-Agent": "Zeus/1.0"},
        timeout=timeout, allow_redirects=True)
    return {"status": resp.status_code,
            "texto": (resp.text or "")[:200000], "url_final": resp.url}


def _busca_real_http_head_app(url, timeout=4):
    """HEAD via requests no formato do modulo zeus_busca_real."""
    resp = requests.head(
        url, headers={"User-Agent": "Zeus/1.0"},
        timeout=timeout, allow_redirects=True)
    return {"status": resp.status_code, "url_final": resp.url}


def _executar_busca_real_app(prompt):
    """Executa a busca real no app (modo criador).

    Devolve o dict de ``zeus_busca_real.executar_busca_real`` ou None
    (modulo ausente, sem consulta extraivel ou erro inesperado -- o
    chamador cai no fluxo normal). Nunca levanta.
    """
    try:
        if _busca_real is None or _cerebro_criador is None:
            return None
        consulta = _cerebro_criador.extrair_consulta_busca(prompt)
        if not consulta:
            return None
        try:
            token = ((st.secrets.get("GITHUB_TOKEN") if hasattr(st, "secrets") else "")
                     or os.getenv("GITHUB_API_KEY")
                     or os.getenv("GITHUB_TOKEN") or None)
        except Exception:
            token = os.getenv("GITHUB_API_KEY") or os.getenv("GITHUB_TOKEN") or None
        return _busca_real.executar_busca_real(
            consulta,
            fn_tavily=lambda q: buscar_web_tavily_itens(q),
            http_get=_busca_real_http_get_app,
            http_head=_busca_real_http_head_app,
            token_github=token,
        )
    except Exception:
        return None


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
    # GEMINI-MIDIA: Nano Banana centralizado em
    # agentes/zeus_gemini_midia (mesma chave GEMINI_API_KEY, free
    # tier). 429/limite vem marcado (LIMITE_DIARIO_GEMINI) para o
    # log e a mensagem honesta no chat.
    try:
        import zeus_gemini_midia as _gm
    except Exception:
        raise RuntimeError("sem modulo zeus_gemini_midia")
    key = _secret("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("sem chave")
    model = _secret("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image"
    res = _gm.chamar_imagem(key, parts, modelo=model, timeout=120)
    if res.get("ok"):
        return res["midia"]
    raise RuntimeError(res.get("erro") or "Gemini falhou")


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


# MIDIA-CHAT: cada entrada carrega a chave que precisa (None = sem
# chave). A ordem e de quem FUNCIONA primeiro: Gemini, Pollinations
# sem chave, Hugging Face. DeepInfra (chave revogada em 2026-12-07)
# e OpenRouter (fora da cadeia) ficam por ultimo e nem sao tentados
# quando nao ha chave -- antes cada um falhava devagar e a geracao
# "dava tudo errado" ate cair no Pollinations limitado.
IMAGE_CASCADE = [
    ("Gemini", _img_gemini, "GEMINI_API_KEY"),
    ("Pollinations (sem chave)", _img_pollinations, None),
    ("Hugging Face", _img_hf, "HUGGINGFACE_API_KEY"),
    ("OpenRouter", _img_openrouter, "OPENROUTER_API_KEY"),
    ("DeepInfra", _img_deepinfra, "DEEPINFRA_API_KEY"),
]


def _cascata_executar(cascade, log, *args):
    """Tenta a cascata pulando quem esta sem chave. Devolve o resultado
    do primeiro provedor que conseguir, ou None. Nunca levanta."""
    for nome, fn, chave in cascade:
        if chave and not _secret(chave):
            log.append("⚪ " + nome + ": sem chave, pulado")
            continue
        try:
            data = fn(*args)
            log.append("✅ Imagem criada por: " + nome)
            return data
        except Exception as e:
            log.append("❌ Imagem " + nome + ": " + str(e)[:160])
    return None


def make_image(prompt, log):
    return _cascata_executar(IMAGE_CASCADE, log, prompt)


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
    ("Gemini (edita a sua foto)", _edit_gemini, "GEMINI_API_KEY"),
    ("OpenRouter (edita a sua foto)", _edit_openrouter, "OPENROUTER_API_KEY"),
    ("Hugging Face (edita a sua foto)", _edit_hf, "HUGGINGFACE_API_KEY"),
    ("DeepInfra (edita a sua foto)", _edit_deepinfra, "DEEPINFRA_API_KEY"),
]


def editar_imagem(img, prompt_edicao, descricao, log, permitir_recriar=True):
    """Edita a FOTO ORIGINAL com a cascata (pulando quem esta sem chave).

    ``permitir_recriar=False`` (caminho do chat): se nenhum editor
    conseguir, devolve (None, "") com o erro honesto no log -- NUNCA
    recria a imagem da descricao e a apresenta como foto editada.
    Com True (Estudio antigo / aprimorar imagem gerada), mantem o
    fallback antigo de recriar, com modo "recriada" para o rotulo.
    """
    for nome, fn, chave in EDIT_CASCADE:
        if chave and not _secret(chave):
            log.append("⚪ " + nome + ": sem chave, pulado")
            continue
        try:
            out = fn(img, prompt_edicao)
            log.append("✅ Foto editada por: " + nome)
            return out, "editada"
        except Exception as e:
            log.append("❌ " + nome + ": " + str(e)[:160])
    if not permitir_recriar:
        log.append("❌ Nenhuma IA conseguiu editar a foto original.")
        return None, ""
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


# ============================================================
# MIDIA NO CHAT — video em segundo plano + marketing (2026-12-09)
# ============================================================
# O video (Wan) demora minutos: rodar na thread do chat trava a
# conversa. O job roda numa thread daemon e o fluxo principal
# mostra o resultado quando fica pronto (ver _video_job_render,
# chamado no fluxo principal). A thread NUNCA toca
# st.session_state (nao e seguro fora da thread principal): ela
# so escreve neste dict de modulo. Jobs com mais de 1h sao
# descartados na criacao do proximo.
_MIDIA_VIDEO_JOBS = {}
_MIDIA_VIDEO_JOB_TTL_SEG = 3600


def _video_job_iniciar(prompt, img=None, session_id=""):
    """Inicia a geracao de video em segundo plano. Devolve o job_id."""
    import threading
    import uuid
    agora = time.time()
    for _jid in [j for j, _job in _MIDIA_VIDEO_JOBS.items()
                 if agora - _job.get("ts", 0) > _MIDIA_VIDEO_JOB_TTL_SEG]:
        _MIDIA_VIDEO_JOBS.pop(_jid, None)
    job_id = uuid.uuid4().hex[:8]
    _MIDIA_VIDEO_JOBS[job_id] = {"status": "gerando", "video": None,
                                 "log": [], "descricao": (prompt or "")[:120],
                                 "session_id": session_id or "",
                                 "exibido": False, "ts": agora}

    def _rodar():
        _log = []
        try:
            _vid = make_video(prompt, _log, img)
        except Exception as exc:
            _vid, _log = None, _log + ["❌ Vídeo: %s" % str(exc)[:160]]
        _job = _MIDIA_VIDEO_JOBS.get(job_id) or {}
        _job["video"] = _vid
        _job["log"] = _log
        _job["status"] = "pronto" if _vid else "erro"
        _MIDIA_VIDEO_JOBS[job_id] = _job

    threading.Thread(target=_rodar, daemon=True).start()
    return job_id


def _video_job_render(session_id=""):
    """Mostra o video pronto (ou o erro) do job desta sessao, 1x.

    Chamado no fluxo principal a cada rerun: enquanto gera, mostra
    o aviso + botao para forcar um rerun (o Streamlit nao acorda
    sozinho quando a thread termina). N4: o job so e marcado
    "exibido" DEPOIS de renderizar com sucesso -- se st.video
    levantar, o video NAO se perde: o erro e mostrado com
    honestidade, o job continua nao-exibido e o proximo rerun (ou
    o botao de retry) tenta mostrar de novo."""
    _job_id, _job = None, None
    for _jid, _j in _MIDIA_VIDEO_JOBS.items():
        if _j.get("session_id") == (session_id or "") and not _j.get("exibido"):
            _job_id, _job = _jid, _j
            break
    if _job is None:
        return
    if _job.get("status") == "gerando":
        st.caption("🎬 Gerando o vídeo “%s”… pode levar alguns minutos."
                   % (_job.get("descricao") or ""))
        if st.button("🔄 Verificar vídeo", key="midia_video_check_" + str(_job_id)):
            st.rerun()
        return
    _render_ok = True
    if _job.get("status") == "pronto" and _job.get("video"):
        try:
            st.video(_job["video"])
            st.download_button("⬇️ Baixar vídeo", _job["video"],
                               file_name="zeus_video.mp4", mime="video/mp4",
                               key="dl_midia_video_" + str(_job_id))
        except Exception as exc:
            # N4: nao marcar exibido -- o video continua no job e o
            # proximo rerun tenta de novo (o botao forca o rerun).
            _render_ok = False
            st.error("❌ Não consegui exibir o vídeo agora (%s). "
                     "Ele continua salvo — tente mostrar de novo."
                     % str(exc)[:120])
            if st.button("🔄 Tentar mostrar o vídeo de novo",
                         key="midia_video_retry_" + str(_job_id)):
                st.rerun()
    else:
        st.error("❌ Não consegui gerar o vídeo. Log: "
                 + " | ".join((_job.get("log") or [])[-3:]))
    if _render_ok:
        _job["exibido"] = True
    with st.expander("Log do vídeo", expanded=False):
        st.write("\n\n".join(_job.get("log") or []))


def exec_marketing_app(pedido, skill):
    """Executor midia:marketing do app: pesquisa + copy + imagem.

    Devolve {"ok", "midia", "mime", "texto", "fonte"} -- texto e a
    copy de marketing, midia e a imagem do post. Os dois vao juntos
    para o chat (o despacho entrega texto + midia)."""
    res = run_pipeline(pedido, True, False)
    log = list(res.get("log") or [])
    copy_txt = ""
    if res.get("resumo"):
        copy_txt = _llm(
            "Escreva um post de marketing curto em portugues (ate 5 "
            "linhas, com chamada forte e 3 hashtags) para este tema. "
            "Use so os fatos abaixo; nao invente precos, datas ou "
            "promocoes.\n\nFatos:\n" + res["resumo"],
            "Você é um redator de marketing direto e objetivo. "
            "Responda só com o texto do post, sem explicações.",
            log, "Copy de marketing")
    img = res.get("img")
    if not img:
        return {"ok": False, "midia": None, "mime": "image/png",
                "texto": copy_txt or res.get("resumo") or "",
                "fonte": "app:marketing",
                "erro": "; ".join(log[-3:]) or "sem imagem"}
    return {"ok": True, "midia": img, "mime": "image/png",
            "texto": (copy_txt or res.get("resumo") or "").strip(),
            "fonte": "app:marketing"}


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
    """Pares do leque para o seletor: 2 vagas do grupo, sem ancora fixa
    (P1; lidas de estudos_mercado.json no B2), ou a watchlist legada sem
    a chave. Formato antigo (ancora + segunda_vaga) migra em leitura.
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
                # P1: 2 vagas do grupo, sem ancora fixa; formato antigo
                # (ancora + segunda_vaga) migra em leitura.
                vagas = leque.get("vagas")
                if isinstance(vagas, list):
                    novos = []
                    for v in vagas:
                        par = v.get("par") if isinstance(v, dict) else v
                        if _grafico_par_valido(par) and par not in novos:
                            novos.append(par)
                else:
                    novos = []
                    antiga = leque.get("ancora")
                    if _grafico_par_valido(antiga):
                        novos.append(antiga)
                    segunda = leque.get("segunda_vaga")
                    par2 = segunda.get("par") if isinstance(segunda, dict) else None
                    if _grafico_par_valido(par2) and par2 not in novos:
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
    with st.expander("📈 Gráficos ao vivo — TradingView", expanded=False):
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
            _pares = list(_diag_leque.get("pares") or [])
            if len(_pares) > 1:
                _txt_leque = " + ".join(_pares) + " (2 vagas do grupo)"
            elif _pares:
                _txt_leque = _pares[0] + " (1 vaga; outra vazia)"
            else:
                _txt_leque = "vazio — o grupo ainda não escolheu as 2 vagas"
            st.caption("Leque no B2: %s." % _txt_leque)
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


def _estudio_prompts(img, comando, estilo="Automático", movimento="Automático", log=None):
    """Visao + engenharia de prompt do estudio. Devolve
    (descricao, prompt_edit, prompt_vid, log). Extraido de
    executar_estudio sem mudar o comportamento, para o chat poder
    preparar os prompts e depois rodar o video em segundo plano."""
    log = log if log is not None else []
    extra_estilo, extra_mov = ESTILOS_FOTO.get(estilo, ""), MOVIMENTOS_VIDEO.get(movimento, "")
    desc, prov, vlog = ask_vision(img, "Describe this photo in detail in English (people, clothing, pose, background, colors, lighting, framing). Max 8 lines.")
    log.extend(vlog)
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
    prompt_edit = m_e.group(1).strip() if m_e else ((comando or "enhance this photo, keep identity") + (", " + extra_estilo if extra_estilo else ""))
    prompt_vid = m_v.group(1).strip() if m_v else prompt_edit
    return (desc or ""), prompt_edit, prompt_vid, log


def executar_estudio(img, comando, acao, estilo="Automático", movimento="Automático"):
    log = []
    res = {"orig": img, "acao": acao, "desc": "", "prompt_edit": "", "prompt_vid": "", "img": None, "modo_img": "", "vid": None, "log": log}
    if acao == "Descrever":
        txt, prov, vlog = ask_vision(img, comando or "Descreva o que você vê.")
        log.extend(vlog)
        res["desc"] = txt or ""
        return res
    res["desc"], res["prompt_edit"], res["prompt_vid"], _ = _estudio_prompts(
        img, comando, estilo, movimento, log)
    if acao in ("Editar foto", "Editar foto + vídeo"):
        res["img"], res["modo_img"] = editar_imagem(img, res["prompt_edit"], res["desc"], log)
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
        if res.get("orig"):
            # ADENDO 18:58: toda midia exibida no chat tem baixar junto
            # (a original e o arquivo que o proprio Danilo mandou).
            _mime_orig = _mime_img(res["orig"])
            _ext_orig = {"image/jpeg": ".jpg",
                         "image/webp": ".webp"}.get(_mime_orig, ".png")
            c1.download_button("⬇️ Baixar original", res["orig"],
                               file_name="zeus_foto_original" + _ext_orig,
                               mime=_mime_orig, key="dl_estudio_orig")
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

    # MIDIA-CHAT: a secao "Gerar imagem" da sidebar foi removida a
    # pedido do Danilo (nao funcionava direito). Gerar imagem agora
    # e pelo chat (midia:imagem) e a funcao make_image continua
    # disponivel para ele.


FALLBACK_VOZES_EXTRA = {
    "Antonio (pt-BR ♂)": "pt-BR-AntonioNeural", "Thalita multilíngue (pt-BR ♀)": "pt-BR-ThalitaMultilingualNeural", "Francisca (pt-BR ♀)": "pt-BR-FranciscaNeural",
    "Raquel (pt-PT ♀)": "pt-PT-RaquelNeural", "Duarte (pt-PT ♂)": "pt-PT-DuarteNeural",
    "Ava multilíngue (en-US ♀)": "en-US-AvaMultilingualNeural", "Andrew multilíngue (en-US ♂)": "en-US-AndrewMultilingualNeural",
    "Emma multilíngue (en-US ♀)": "en-US-EmmaMultilingualNeural", "Brian multilíngue (en-US ♂)": "en-US-BrianMultilingualNeural",
    "Vivienne multilíngue (fr-FR ♀)": "fr-FR-VivienneMultilingualNeural", "Remy multilíngue (fr-FR ♂)": "fr-FR-RemyMultilingualNeural",
    "Seraphina multilíngue (de-DE ♀)": "de-DE-SeraphinaMultilingualNeural", "Florian multilíngue (de-DE ♂)": "de-DE-FlorianMultilingualNeural",
}


# (LISTAR_VOZES_TIMEOUT_SEG = 10 definido junto a listar_vozes_edge(),
# acima; o teto vale para as duas funcoes de lista.) Esta funcao e so
# para os seletores de voz da UI (sidebar "Mais vozes" e painel 3D) —
# NAO usar no caminho quente da resposta: la, usar listar_vozes_edge().


@st.cache_data(ttl=86400, show_spinner=False)
def listar_todas_vozes_edge():
    try:
        import edge_tts

        async def _listar_com_teto():
            return await asyncio.wait_for(
                edge_tts.list_voices(), timeout=LISTAR_VOZES_TIMEOUT_SEG
            )

        todas = asyncio.run(_listar_com_teto())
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
    # CEREBRO — o commit direto na main foi FECHADO (bypass do gate):
    # a habilidade agora vira proposta e so e aplicada apos CONFIRMAR
    # no Telegram (zeus_cerebro_gate.rotear_aprender_habilidade).
    if _cerebro_gate is None:
        st.error("❌ Módulo do cérebro indisponível: a habilidade não foi salva (nada foi commitado).")
        return False
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        st.error("❌ Orquestrador indisponível: a habilidade não foi salva (nada foi commitado).")
        return False
    try:
        _atual = ""
        _caminho_skills = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeus_skills.py")
        if os.path.exists(_caminho_skills):
            with open(_caminho_skills, "r", encoding="utf-8") as _f:
                _atual = _f.read()
        else:  # sem arquivo local: le da main no GitHub
            _atual = _GitHubClient(repo="Danilo0071/zeus_pwa",
                                   token=_zf_agentes_segredo("GITHUB_API_KEY") or None).ler_arquivo("zeus_skills.py").get("conteudo") or ""
    except Exception as _e:
        st.error("❌ Não consegui ler o zeus_skills.py atual: %s (nada foi commitado)." % _e)
        return False
    _completo = (_atual.rstrip() + "\n\n" + codigo.strip() + "\n") if _atual.strip() else (codigo.strip() + "\n")
    _res_gate = _cerebro_gate.rotear_aprender_habilidade(
        _orc, prompt_usuario, codigo, _completo, provedor=prov)
    if not _res_gate.get("ok"):
        st.error("❌ Habilidade recusada: %s" % (_res_gate.get("erro") or "erro desconhecido"))
        return False
    st.session_state["cerebro_proposta_habilidade"] = _res_gate.get("proposta_id")
    st.success(_res_gate.get("mensagem") or "Proposta enviada ao Telegram.")
    return False  # ainda NAO aplicada: so apos CONFIRMAR no Telegram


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
  .cam-btn { background: #00aaff; color: #fff; }
  .cam-btn.on { background: #ff8800; }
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
    <button id="micBtn" class="mic-btn" title="Falar normal — uma mensagem de voz avulsa">🎙️</button>
    <button id="camBtn" class="cam-btn" title="Anexar foto — tira uma foto ou escolhe da galeria">📷</button>
    <input type="file" id="fotoInput" accept="image/*" style="display:none" />
    <input type="text" id="userInput" placeholder="Digite, ou clique 🎙️ e fale..." />
    <button id="sendBtn">Enviar</button>
  </div>
</div>
<script>
function sendMsg(type, data) { window.parent.postMessage(Object.assign({isStreamlitMessage: true, type: type}, data || {}), "*"); }
sendMsg("streamlit:componentReady", {apiVersion: 1});
sendMsg("streamlit:setFrameHeight", {height: 700});

const IS_MOBILE = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
let avatar = "zeus_muse", SILENCE = 2, STT = "whisper", TTS = "edge", TTS_RATE = 1;
let initialized = false, lastReplyId = 0, pendingEl = null, pendingUserEl = null;
let state = "idle", pulse = 0;
let speakUntil = 0, speakEndTimer = null;
let micOn = false, pausedForBot = false, buffer = "", silenceTimer = null, silenceDeadline = 0, thinkTimer = null, lastAfter = 0;
let liveMode = false, liveNonce = 0;  // Voz ao vivo (P5): espelho de session_state.voz_ao_vivo.
// Voz (2ª entrada): estado do re-arme/recuperação do microfone —
// ver ensureMicAlive()/micBroken() mais abaixo.
let micRecovering = false, micDeadTicks = 0, micLastRecoverTs = 0, micBrokenFlag = false;
let rec = null, mediaRec = null;
const TITLES = { sphere: "[ CYBER-SPHERE v3.0 ]", eye: "[ CYBER-EYE v3.0 ]", robot: "[ CYBER-BOT v3.0 ]", zeus_cyber: "[ ZEUS — CYBERPUNK ]", zeus_muse: "[ ZEUS — MUSE ]" };
// ZEUS MUSE (o avatar do Muse, escolhido pelo Danilo em 2026-12-08):
// a MESMA imagem do avatar do Muse (Zeus cartoon 3D, barba branca,
// toga branca e dourada, raio dourado, coroa de louro), recortada com
// fundo transparente — o arquivo canônico é assets/zeus_muse_avatar.webp
// no repo (1024px); aqui vai embutido em base64 para o app não depender
// de URL externa. NÃO é uma imagem parada: a boca abre/fecha falando
// (drawZeusMuse), os raios caem no céu e o toque reage — a imagem
// estática que o Danilo rejeitou não volta.
const ZEUS_MUSE_IMG_SRC = "data:image/webp;base64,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";
const zeusMuseImg = new Image();
zeusMuseImg.src = ZEUS_MUSE_IMG_SRC;
const zeusMuseT0 = performance.now();
// Boca do Zeus Muse, medida na imagem 1600x1600 (fração da imagem):
// centro (0.500, 0.214), meia-largura 0.030, altura máx. 0.022; o raio dourado na mão
// fica em (0.348, 0.741) — o brilho do toque acende ali.
const ZEUS_MUSE_MOUTH = { x: 0.500, y: 0.214, hw: 0.030, mh: 0.022 };
const ZEUS_MUSE_BOLT = { x: 0.348, y: 0.741, r: 0.075 };
let zeusMuseTap = 0, zeusMuseTapN = 0;
const ZEUS_MUSE_FRASES = ["Sim, Danilo?", "Às ordens!", "Pode falar, Danilo."];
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
  // Microfone quebrado tem prioridade: sem isso o setInterval de
  // renderStatus (300 ms) apagaria o "MICROFONE BLOQUEADO" logo
  // após ele ser mostrado (era o que acontecia com o texto direto
  // que o botão do microfone escrevia em statusEl).
  if (micBrokenFlag) { if (statusEl.textContent !== "STATUS: MICROFONE BLOQUEADO") statusEl.textContent = "STATUS: MICROFONE BLOQUEADO"; return; }
  let txt = "STATUS: " + STATE_TXT[state];
  if (micOn && state === "speaking") { txt += " // AGUARDE O ZEUS TERMINAR"; }
  else if (micOn && state === "listening" && silenceDeadline > 0) {
    const left = Math.max(0, Math.ceil((silenceDeadline - Date.now()) / 1000));
    txt += " // ENVIA EM " + left + "s";
  } else if (micOn && state === "idle") { txt += " // MIC ATIVO"; }
  if (statusEl.textContent !== txt) statusEl.textContent = txt;
}
setInterval(renderStatus, 1000);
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
  else if (!initialized) { avatar = "zeus_muse"; applyAvatar(); }
  SILENCE = a.silence_s || 2; STT = a.stt_engine || "whisper"; TTS = a.tts_engine || "edge"; TTS_RATE = a.tts_rate || 1;
  // Voz ao vivo (P5): o Python e a fonte da verdade. live_mode
  // liga/desliga o microfone por args (vale ja no primeiro
  // render apos remontar, antes do early-return de !initialized);
  // live_nonce sobe a cada ligar/desligar.
  if (typeof a.live_mode === "boolean") {
    if (a.live_mode !== liveMode) {
      liveMode = a.live_mode; liveNonce = a.live_nonce || 0;
      if (!liveMode) {
        // Mesmo caminho do toggle off do botao do microfone.
        micOn = false; micBtn.classList.remove("on"); micBrokenFlag = false;
        clearTimeout(silenceTimer); silenceDeadline = 0;
        try { rec && rec.stop(); } catch (e) {}
        stopWhisper();
        if (state === "listening") setState("idle");
        renderStatus();
      } else if (!micOn && !micBrokenFlag) { autoLive(); }
    } else if (typeof a.live_nonce === "number") { liveNonce = a.live_nonce; }
  }
  convAtivo = !!a.conversa_ativo;
  convBravo = a.bravo | 0;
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
// GEMINI-MIDIA (12:47): foto anexada pelo icone 📷 do input.
// Vai junto com o texto no value (foto: null quando nao ha).
// Sem widget separado e sem botao novo fora do chat.
let fotoAnexo = null;  // {data: base64 sem prefixo, mime, name}
function sendText(text) {
  text = (text || "").trim();
  if (!text && !fotoAnexo) return;
  clearTimeout(silenceTimer); silenceDeadline = 0; buffer = ""; input.value = "";
  addMessage(text || "📷 foto anexada", "user");
  pendingEl = addMessage("⏳ processando...", "ai");
  haltListening(); markThinking();
  sendMsg("streamlit:setComponentValue", { value: { id: Date.now(), text: text, foto: fotoAnexo }, dataType: "json" });
  fotoAnexo = null;
  var _cb = document.getElementById("camBtn"); if (_cb) _cb.classList.remove("on");
  var _st = document.getElementById("status"); if (_st) _st.textContent = "STATUS: ONLINE";
}
document.getElementById("camBtn").addEventListener("click", function () { document.getElementById("fotoInput").click(); });
document.getElementById("fotoInput").addEventListener("change", function () {
  var f = this.files && this.files[0];
  if (!f) return;
  if (f.size > 10 * 1024 * 1024) { var _s2 = document.getElementById("status"); if (_s2) _s2.textContent = "STATUS: FOTO MUITO GRANDE (MÁX 10 MB)"; this.value = ""; return; }
  var rd = new FileReader();
  rd.onload = function () {
    var res = String(rd.result || "");
    var parts = res.split(",");
    fotoAnexo = { data: parts[1] || "", mime: f.type || "image/jpeg", name: f.name || "foto" };
    var _cb2 = document.getElementById("camBtn"); if (_cb2) _cb2.classList.add("on");
    var _s3 = document.getElementById("status"); if (_s3) _s3.textContent = "STATUS: 📷 FOTO ANEXADA — ESCREVA O QUE FAZER COM ELA";
  };
  rd.readAsDataURL(f);
  this.value = "";
});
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
    convEdgeTocando = true;
    setState("speaking");
    playMime = mime || "audio/mpeg";
    playActive = true; playQueue = list.slice(); playPos = 0;
    playNextChunk();
  } else { convEdgeTocando = false; speakBrowser(text); }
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
  if (STT === "whisper") setTimeout(function () { if (micOn) ensureMicAlive().catch(function (e) { micBroken(e); }); }, 300);
  else setTimeout(function () { try { rec.start(); } catch (e) {} }, 400);
}

let stream = null, ac = null, analyser = null, chunks = [], vadTimer = null, td = null;
let speechStarted = false, speechStartTs = 0, lastVoiceTs = 0, recStart = 0, thr = 0.03, calib = [];
let floor = 0, aboveCount = 0;
function pickMime() {
  const c = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  if (!window.MediaRecorder) return "";
  for (let i = 0; i < c.length; i++) { if (MediaRecorder.isTypeSupported(c[i])) return c[i]; }
  return "";
}
// Re-arme pela via completa (a mesma do toque no microfone): se a
// trilha do microfone morreu durante a reprodução da resposta, ou
// o AudioContext ficou suspenso, ou o analisador sumiu, recria /
// retoma tudo antes de gravar. O re-arme antigo chamava
// beginRecording() direto e morria em silêncio nesses casos — é a
// hipótese principal (H1) da 2ª entrada de voz seguida surda no app.
// Voz ao vivo (P5): auto-inicio apos remontar o iframe. Mesmo
// inicio do botao do microfone; sem gesto novo (a permissao ja
// foi dada quando o modo foi ligado). Se falhar, cai em
// MICROFONE BLOQUEADO com honestidade (micBroken).
async function autoLive() {
  if (!liveMode || micOn || micBrokenFlag) return;
  micOn = true; micBtn.classList.add("on");
  pausedForBot = false; buffer = "";
  try {
    micBrokenFlag = false;
    unlockAudio();
    if (STT === "whisper") await micStartWhisper(); else rec.start();
  } catch (e) {
    micOn = false; micBtn.classList.remove("on"); micBrokenFlag = true; statusEl.textContent = "STATUS: MICROFONE BLOQUEADO"; return;
  }
  renderStatus();
}
async function ensureMicAlive() {
  const dead = !stream || stream.getTracks().length === 0 ||
    stream.getTracks().every(function (t) { return t.readyState === "ended"; });
  if (dead) {
    // A trilha morta deixa o MediaRecorder em "recording" sem som:
    // para o gravador velho antes, senão o beginRecording() de
    // micStartWhisper() retorna sem criar gravador novo.
    if (mediaRec && mediaRec.state === "recording") { mediaRec.onstop = null; try { mediaRec.stop(); } catch (e) {} }
    stream = null;
    if (ac) { try { ac.close(); } catch (e) {} ac = null; }
    analyser = null;
  } else if (!analyser) {
    // Stream vivo mas sem analisador: recria fonte + analisador.
    if (!ac) ac = new (window.AudioContext || window.webkitAudioContext)();
    const src = ac.createMediaStreamSource(stream);
    analyser = ac.createAnalyser(); analyser.fftSize = 1024; src.connect(analyser);
    td = new Uint8Array(analyser.fftSize);
  }
  await micStartWhisper();
}
function micBroken(e) {
  // Falha visível, nunca silenciosa: desliga o microfone e mostra
  // o motivo no status (renderStatus respeita micBrokenFlag).
  micRecovering = false;
  micBrokenFlag = true;
  micOn = false; micBtn.classList.remove("on");
  renderStatus();
  try { sendMsg("streamlit:setComponentValue", { value: { id: Date.now(), mic_broken: true, motivo: String((e && e.message) || e || "microfone falhou") }, dataType: "json" }); } catch (err) {}
}
let pcmChunks = [], pcmNode = null, pcmGain = null, pcmUrl = null,
    pcmModuleLoaded = false, micSrc = null, wavMode = false;
const WORKLET_SRC = `class PcmCap extends AudioWorkletProcessor {
  process(inputs) { const inp = inputs[0];
    if (inp && inp.length) this.port.postMessage(inp[0].slice(0)); return true; }
} registerProcessor('pcm-cap', PcmCap);`;
async function startPcmCapture() {
  try {
    // B2: desconectar o nó anterior ANTES de criar o novo — um nó
    // novo por turno sem desconectar vazava nós no AudioContext
    // (resetRecorder e o re-arme de dur < 350 chamam isto).
    if (pcmNode) { try { pcmNode.disconnect(); } catch (e) {} pcmNode = null; }
    // n1: o pcmGain antigo também vazava (um GainNode silencioso
    // por turno, ligado ao destination) — desconectar junto.
    if (pcmGain) { try { pcmGain.disconnect(); } catch (e) {} pcmGain = null; }
    if (!pcmModuleLoaded) {
      pcmUrl = URL.createObjectURL(new Blob([WORKLET_SRC], {type: 'application/javascript'}));
      try {
        await ac.audioWorklet.addModule(pcmUrl);
        pcmModuleLoaded = true;
      } finally {
        // A URL só servia para carregar o módulo; revogar logo
        // após o load (o módulo já está registrado no contexto).
        // n2: revogar também no caminho de falha — sem o
        // finally, um addModule rejeitado deixava a URL sem
        // revogar e a próxima chamada criava outra.
        URL.revokeObjectURL(pcmUrl); pcmUrl = null;
      }
    }
    // B1: sem fonte na entrada, process() recebe inputs[0] = []
    // e pcmChunks fica vazio para sempre. A fonte é a mesma do
    // analyser (micSrc, guardada em micStartWhisper).
    if (!micSrc) { wavMode = false; return; }
    pcmNode = new AudioWorkletNode(ac, 'pcm-cap');
    pcmGain = ac.createGain(); pcmGain.gain.value = 0;
    pcmNode.port.onmessage = function (e) {
      pcmChunks.push(e.data);
      wavMode = true; // B1: só marca WAV após o 1º chunk recebido
    };
    micSrc.connect(pcmNode);
    pcmNode.connect(pcmGain); pcmGain.connect(ac.destination);
  } catch (e) { wavMode = false; pcmNode = null; pcmGain = null; }
}
function pcmToWav(chunks, inRate) {
  let total = 0; chunks.forEach(function (c) { total += c.length; });
  const flat = new Float32Array(total); let off = 0;
  chunks.forEach(function (c) { flat.set(c, off); off += c.length; });
  const ratio = Math.max(1, Math.round(inRate / 16000)); // 48k -> 16k
  // N2: a taxa do cabeçalho é a taxa REAL do WAV (inRate / ratio),
  // não 16000 fixo: a 44,1 kHz o efetivo é 14.700 Hz (~8% de pitch
  // rotulado errado antes). A Groq reduz para 16 kHz no servidor,
  // então o WAV rotulado certo é aceito sem distorção.
  const outRate = Math.round(inRate / ratio);
  const outLen = Math.floor(total / ratio);
  const pcm16 = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    let s = 0; for (let j = 0; j < ratio; j++) s += flat[i * ratio + j] || 0;
    pcm16[i] = Math.max(-32768, Math.min(32767, Math.round(s / ratio * 32767)));
  }
  const buf = new ArrayBuffer(44 + outLen * 2), dv = new DataView(buf);
  function wstr(o, s) { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); }
  wstr(0, 'RIFF'); dv.setUint32(4, 36 + outLen * 2, true); wstr(8, 'WAVE');
  wstr(12, 'fmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true);
  dv.setUint16(22, 1, true); dv.setUint32(24, outRate, true); dv.setUint32(28, outRate * 2, true);
  dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); wstr(36, 'data');
  dv.setUint32(40, outLen * 2, true);
  const bytes = new Uint8Array(buf); bytes.set(new Uint8Array(pcm16.buffer), 44);
  return new Blob([bytes], {type: 'audio/wav'});
}
async function micStartWhisper() {
  if (!stream) {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    ac = new (window.AudioContext || window.webkitAudioContext)();
    micSrc = ac.createMediaStreamSource(stream);
    analyser = ac.createAnalyser(); analyser.fftSize = 1024; micSrc.connect(analyser);
    td = new Uint8Array(analyser.fftSize);
  }
  if (ac.state === "suspended") await ac.resume();
  beginRecording();
  if (!vadTimer) vadTimer = setInterval(vadTick, 60);
}
function beginRecording() {
  if (!stream || (mediaRec && mediaRec.state === "recording")) return;
  chunks = []; speechStarted = false; calib = []; recStart = Date.now();
  pcmChunks = []; wavMode = false;
  startPcmCapture();
  const mime = pickMime();
  try {
    mediaRec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    mediaRec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
    // Sem este handler o MediaRecorder morria em silêncio no 2º turno.
    mediaRec.onerror = function (e) { micBroken(e && e.error); };
    mediaRec.start(250);
  } catch (e) { micBroken(e); }
}
function resetRecorder() {
  if (mediaRec && mediaRec.state === "recording") { mediaRec.onstop = null; try { mediaRec.stop(); } catch (e) {} }
  beginRecording();
}
function vadTick() {
  // Fonte de áudio morta com o mic ligado e o Zeus em silêncio: a
  // trilha pode ter terminado (ou o AudioContext ficado suspenso)
  // durante a reprodução da resposta. Tenta recuperar pela via
  // completa, no máximo 1 vez a cada 5 s — sem isso o VAD ficava
  // surdo para sempre e nada mais tentava recuperar. Durante a
  // fala do Zeus (pausedForBot) não se recupera: o re-arme é o
  // afterSpeak(); aqui é só o retaguarda.
  if (micOn && !pausedForBot) {
    const dead = !stream || stream.getTracks().length === 0 ||
      stream.getTracks().every(function (t) { return t.readyState === "ended"; });
    const suspenso = (ac && ac.state === "suspended") || !analyser;
    if (dead || suspenso) {
      micDeadTicks++;
      if (micDeadTicks >= 5 && Date.now() - micLastRecoverTs > 5000 && !micRecovering) {
        micDeadTicks = 0; micLastRecoverTs = Date.now(); micRecovering = true;
        ensureMicAlive().then(function () { micRecovering = false; }, function (e) { micBroken(e); });
      }
      return;
    }
    micDeadTicks = 0;
  }
  if (!micOn || pausedForBot || !analyser || !mediaRec || mediaRec.state !== "recording") return;
  analyser.getByteTimeDomainData(td);
  let sum = 0; for (let i = 0; i < td.length; i++) { const v = (td[i] - 128) / 128; sum += v * v; }
  const rms = Math.sqrt(sum / td.length), now = Date.now();
  // Piso de ruído contínuo: média móvel dos quadros abaixo do limiar;
  // o limiar acompanha o ambiente (TV ligada, rua, etc.).
  if (calib.length < 8) { calib.push(rms); if (calib.length === 8) { const f = calib.reduce(function (a, b) { return a + b; }, 0) / 8; floor = f; thr = Math.min(0.08, Math.max(0.025, f * 2.5)); } return; }
  if (rms < thr) { floor = floor * 0.95 + rms * 0.05; thr = Math.min(0.08, Math.max(0.02, floor * 3.0)); aboveCount = 0; }
  else {
    aboveCount++;
    if (aboveCount >= 3 && !speechStarted) { speechStarted = true; speechStartTs = now; }
    if (speechStarted) { lastVoiceTs = now; pulse = Math.min(1, rms * 10); if (state === "idle") setState("listening"); }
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
    if (wavMode && pcmChunks.length) {
      const blob = pcmToWav(pcmChunks, ac.sampleRate);
      const fr = new FileReader();
      fr.onload = function () { submitAudio(String(fr.result).split(",")[1], "audio/wav"); };
      fr.readAsDataURL(blob); return;
    }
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
  try { pcmNode && pcmNode.disconnect(); } catch (e) {}
  pcmNode = null;
  try { pcmGain && pcmGain.disconnect(); } catch (e) {}
  pcmGain = null;
  if (pcmUrl) { try { URL.revokeObjectURL(pcmUrl); } catch (e) {} pcmUrl = null; }
  pcmModuleLoaded = false; micSrc = null; wavMode = false; pcmChunks = [];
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
  if (liveMode) {
    // Voz ao vivo (P5): com o modo ligado, o botao NAO alterna
    // micOn direto — pede ao Python para desligar o modo; o
    // microfone so para quando live_mode voltar false nos args
    // (fonte da verdade: Python).
    sendMsg("streamlit:setComponentValue", { value: { id: Date.now(), live_toggle: true }, dataType: "json" });
    return;
  }
  micOn = !micOn; micBtn.classList.toggle("on", micOn);
  if (micOn) {
    pausedForBot = false; buffer = "";
    if (STT === "browser" && !SR) STT = "whisper";
    try {
      micBrokenFlag = false;
      if (STT === "whisper") await micStartWhisper(); else rec.start();
    } catch (e) {
      micOn = false; micBtn.classList.remove("on"); micBrokenFlag = true; statusEl.textContent = "STATUS: MICROFONE BLOQUEADO"; return;
    }
  } else {
    micBrokenFlag = false;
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
// Reação ao toque/clique no avatar (UM handler, TRÊS eventos):
// o teste ao vivo (09/12 08:38-08:43) provou que o clique do mouse
// NÃO reagia no desktop — a reação estava ligada SÓ a "pointerdown".
// Um clique físico dispara pointerdown + mousedown + click; um toque
// dispara pointerdown (+ click de compatibilidade). Ligar a reação aos
// três garante que mouse e toque percorram o MESMO caminho — e o
// guarda de 500 ms impede que a mesma interação reaja 2-3x (frase
// repetida/cortada, cor pulando duas casas).
let lastReactAt = 0;
function onPointerReact(e) {
  const now = performance.now();
  ptrXY(e);
  const tg = e.target && e.target.tagName;
  if (tg === "INPUT" || tg === "BUTTON" || tg === "SELECT") return;
  if (now - lastReactAt < 500) return;
  lastReactAt = now;
  palIdx = (palIdx + 1) % PAL.length; startle = 1; ripples.push({ x: ptr.x, y: ptr.y, t0: now });
  // Toque/clique no Zeus Muse: ele reage — flash dourado na tela +
  // brilho do raio na mão (via zeusMuseTap, desenhado em drawZeusMuse)
  // + pulinho + frase falada no navegador. SÓ quando está parado
  // (idle e sem áudio tocando): nunca corta uma resposta em andamento.
  // A boca mexe junto com a frase porque speakBrowser põe o estado
  // em "speaking" (mesma regra da boca em drawZeusMuse).
  if (avatar === "zeus_muse" && state === "idle" && !playActive) {
    zeusMuseTap = now;
    if ("speechSynthesis" in window) {
      try { speakBrowser(ZEUS_MUSE_FRASES[(zeusMuseTapN++) % ZEUS_MUSE_FRASES.length]); } catch (e2) {}
    }
  }
}
document.addEventListener("pointerdown", onPointerReact);
document.addEventListener("mousedown", onPointerReact);
document.addEventListener("click", onPointerReact);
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
function drawPointerFx(t, ac, hint) {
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
  ctx.fillText(hint || "mova o mouse • clique: muda a cor", W - 10, 56); ctx.textAlign = "left";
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

// ---- ZEUS MUSE (o avatar do Muse, fala de verdade) ----
// O MESMO Zeus do avatar do Muse (imagem com fundo transparente):
// o corpo inteiro é a imagem, e a VIDA vem da boca (abre/fecha
// falando, igual à cabeça cyberpunk), dos raios caindo no céu, do
// brilho do raio dourado na mão quando tocam nele e da frase falada.
// Não é imagem parada: sem a boca e os raios, seria a imagem que o
// Danilo rejeitou — por isso a boca NUNCA fica desligada aqui.
function drawZeusMuse(t) {
  if (W < 10 || H < 10) { resize2d(); if (W < 10 || H < 10) return; }
  const cx = W / 2, U = Math.min(W, H);
  const ac = accent();
  const sp = state === "speaking" || performance.now() < speakUntil, ls = state === "listening", th = state === "thinking";
  const now = performance.now();
  // --- Céu de tempestade (o fundo): gradiente + nuvens + raios caindo ---
  ctx.fillStyle = lg(0, 0, 0, H, [[0, "#0a1128"], [0.55, "#101a33"], [1, "#05070f"]]);
  ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 5; i++) {
    const nx = (((i * 0.23 + t * 0.006 * (1 + i * 0.25)) % 1.3) - 0.15) * W;
    const ny = H * (0.05 + i * 0.06);
    ctx.fillStyle = "rgba(18,26,46,0.9)";
    ctx.beginPath(); ctx.ellipse(nx, ny, U * 0.16, U * 0.045, 0, 0, 7); ctx.fill();
    ctx.beginPath(); ctx.ellipse(nx + U * 0.07, ny + U * 0.015, U * 0.11, U * 0.035, 0, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(0,229,255,0.25)"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.ellipse(nx, ny - U * 0.01, U * 0.16, U * 0.045, 0, Math.PI, Math.PI * 2); ctx.stroke();
  }
  if (!zcbBolt || now > zcbBolt.next) { zcbBolt = zcbNewBolt(); }
  if (!zcbBolt2 || now > zcbBolt2.next) { zcbBolt2 = zcbNewBolt(); }
  if (zcbBolt) zcbDrawBolt(zcbBolt, -10, H * 0.55, 0.95);
  if (zcbBolt2) zcbDrawBolt(zcbBolt2, -10, H * 0.45, 0.7);
  // --- O Zeus (imagem); sem ela, céu vazio por até 3s e depois a cabeça cyberpunk ---
  if (!(zeusMuseImg.complete && zeusMuseImg.naturalWidth > 0)) {
    if (now - zeusMuseT0 > 3000) { drawZeusCyber(t); }
    return;
  }
  const imgH = Math.min(H * 0.66, W * 0.92), imgW = imgH;
  const tapAge = (now - zeusMuseTap) / 700, tapK = (zeusMuseTap && tapAge < 1) ? (1 - tapAge) : 0;
  const breathe = sp ? 0.012 * Math.abs(Math.sin(t * 11)) : 0;
  const sc = 1 + tapK * 0.03 + breathe;
  const ix = cx - (imgW * sc) / 2, iy = H * 0.01, iw = imgW * sc, ih = imgH * sc;
  ctx.drawImage(zeusMuseImg, ix, iy, iw, ih);
  // --- Brilho do raio dourado na mão (toque) ---
  const bx = ix + ZEUS_MUSE_BOLT.x * iw, by = iy + ZEUS_MUSE_BOLT.y * ih, br = ZEUS_MUSE_BOLT.r * iw;
  if (tapK > 0) {
    ctx.save(); glow("#ffd700", 30 * tapK);
    ctx.fillStyle = rg(bx, by, 0, br * (1 + tapK), [[0, "rgba(255,215,0," + (0.55 * tapK) + ")"], [1, "rgba(255,215,0,0)"]]);
    ctx.beginPath(); ctx.arc(bx, by, br * (1 + tapK), 0, 7); ctx.fill(); ctx.restore(); noGlow();
  }
  // --- Boca que FALA (mesma regra da cabeça cyberpunk) ---
  let openM;
  if (sp) openM = 0.15 + 0.85 * Math.abs(Math.sin(t * 11) * Math.sin(t * 4.7 + 1));
  else if (ls) openM = 0.22;
  else if (th) openM = 0.03;
  else openM = 0.06 + 0.02 * Math.sin(t * 1.6);
  const mx = ix + ZEUS_MUSE_MOUTH.x * iw, my = iy + ZEUS_MUSE_MOUTH.y * ih;
  const MW = ZEUS_MUSE_MOUTH.hw * 2 * iw, mouthH = openM * ZEUS_MUSE_MOUTH.mh * iw + 1;
  if (openM > 0.12) {
    ctx.save();
    ctx.beginPath(); ctx.ellipse(mx, my + mouthH * 0.35, MW / 2, mouthH * 0.55, 0, 0, 7); ctx.clip();
    ctx.fillStyle = rg(mx, my, 0, mouthH + 8, [[0, "#5a1212"], [1, "#1c0505"]]);
    ctx.fillRect(mx - MW / 2, my - mouthH * 0.2, MW, mouthH + 8);
    if (openM > 0.50) { ctx.fillStyle = "#f4f4ee"; ctx.fillRect(mx - MW * 0.32, my - 1, MW * 0.64, mouthH * 0.30); }
    if (openM > 0.55) { ctx.fillStyle = "#c25a6a"; ctx.beginPath(); ctx.ellipse(mx, my + mouthH * 0.72, MW * 0.26, mouthH * 0.32, 0, 0, 7); ctx.fill(); }
    ctx.restore();
  }
  // --- Flash do toque na tela inteira ---
  if (tapK > 0) { ctx.fillStyle = "rgba(255,240,180," + (0.10 * tapK) + ")"; ctx.fillRect(0, 0, W, H); }
  // --- Rodapé + efeitos do ponteiro ---
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = ac; ctx.textAlign = "left";
  ctx.fillText("ZEUS // MUSE", 12, H - 34);
  ctx.fillText(state.toUpperCase() + " • BOCA " + Math.round(openM * 100) + "%", 12, H - 20);
  ctx.textAlign = "right";
  ctx.fillText("toque no Zeus • ele reage", W - 12, H - 20);
  ctx.textAlign = "left";
  drawPointerFx(t, ac, "toque no Zeus • ele reage ⚡");
  ctx.fillStyle = "rgba(0,0,0,0.12)"; for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 1);
}

// ============================================================
// ZEUS :: AVATAR DE CONVERSA — DELTA para o AVATAR_HTML (app.py)
// Bonequinho do modo voz ao vivo: Zeus Muse SENTADO, com raio na
// mao e cerveja/chope, boca com audio de verdade, braco que
// gesticula, bravo com zoom + olho vermelho + raiozinhos + trovao.
//
// ARQUIVO DELTA (nao e standalone): estas funcoes/constantes sao
// SPLICED dentro do AVATAR_HTML, que ja define: ctx, W, H, state,
// setState, player, ac, analyser, lg, rg, glow, noGlow, accent,
// drawPointerFx, zcbBolt/zcbNewBolt/zcbDrawBolt, zeusMuseImg,
// drawZeusMuse, frame(). Ver INTEGRAÇÃO-PATCH.md (C6) para os
// pontos exatos de encaixe. `node --check` valida a sintaxe.
// ============================================================

// --- Imagem do bonequinho sentado (mesmo personagem) ---
// O PR coloca aqui o base64 de assets/zeus_muse_conversa.webp,
// mesmo padrao de ZEUS_MUSE_IMG_SRC. Sem a imagem, a cena cai
// para drawZeusMuse (avatar normal) — nunca fica em branco.
const ZEUS_CONV_IMG_SRC = "data:image/webp;base64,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";
const zeusConvImg = new Image();
const zeusConvT0 = performance.now();
try { zeusConvImg.src = ZEUS_CONV_IMG_SRC; } catch (e) {}

// --- Geometria da imagem sentada (fracoes, medidas no asset
// 1024x1024 com o pixel mais escuro de cada regiao — ver
// RELATORIO.md §3 e FIXES-B1-B3.md: pupilas (480,162)/(549,163);
// centro da linha da boca (511,230)) ---
const ZEUS_CONV_MOUTH = { x: 0.500, y: 0.225, hw: 0.030, mh: 0.022 };
const ZEUS_CONV_OLHO_E = { x: 0.469, y: 0.158 };
const ZEUS_CONV_OLHO_D = { x: 0.536, y: 0.159 };
const ZEUS_CONV_COTOVELO_E = { x: 0.665, y: 0.465 };
const ZEUS_CONV_MAO_CERVEJA = { x: 0.600, y: 0.560 };
const ZEUS_CONV_COPO_REPOUSO = { x: 0.598, y: 0.588 };
const ZEUS_CONV_COPO_GOLE = { x: 0.520, y: 0.270 };
const ZEUS_CONV_MAO_RAIO = { x: 0.262, y: 0.600 };
const ZEUS_CONV_ROSTO = { x: 0.500, y: 0.190 };

// --- Estado da cena (o Python manda por args; ver C6) ---
// convAtivo: modo conversa ligado. convBravo:
// 0 normal, 1 impaciente, 2 bravo total.
// (convFase foi REMOVIDO na correcao N6: a cena e decidida pelo
// estado vivo do componente — state/speakUntil — e o Python nao
// manda mais a fase; o espelho Python da regra e cena_para_fase.)
let convAtivo = false, convBravo = 0;
let convSemAnalisador = false;
// convEdgeTocando: a fala atual sai pelo <audio> (Edge) ou pela
// voz do navegador. Marcado em speakReply pelo patch (C6): sem
// ele, o analisador seria criado sobre o player SILENCIOSO e a
// boca ficaria em ~0.10 com TTS do navegador (N7).
let convEdgeTocando = false;

// --- Analisador da REPRODUCAO (boca com audio de verdade) ---
// ATENCAO: a boca do avatar atual NAO usa analisador — o openM
// de drawZeusMuse/drawZeusCyber e um seno por temporizador. O
// analisador que existe e o do MICROFONE (VAD). Este e NOVO: o
// <audio> da fala Edge (player) passa por um AnalyserNode.
// B1 (correcao): o analisador e o trovao usam um AudioContext
// DEDICADO (convPlayAc), criado uma vez e NUNCA FECHADO. O
// codigo do microfone FECHA o `ac` compartilhado (ensureMicAlive,
// ramo de trilha morta, e stopWhisper) — com o analisador sobre
// o `ac`, a primeira morte da trilha deixava as respostas MUDAS
// sem recuperacao (o player ficava roteado para o contexto
// morto e createMediaElementSource so pode ser chamado uma vez
// por elemento). O contexto dedicado nunca e fechado por ninguem.
// createMediaElementSource so pode ser criado UMA vez por
// elemento — por isso o guarda convPlayAn. Sem analisador (TTS
// do navegador, ou contexto indisponivel), a boca fica em 0.30
// fixo falando e o rodape avisa "SEM ANALISADOR" — nunca finge.
let convPlayAc = null, convPlaySrc = null, convPlayAn = null, convPlayTd = null;
let convPlayLevelSm = 0;
function convEnsurePlayAnalyser() {
  if (convPlayAn) {
    // Guarda checa tambem o estado do contexto dedicado: se um
    // dia ele fechar (nao devia — ninguem o fecha), recria tudo.
    if (convPlayAc && convPlayAc.state !== "closed") return true;
    convPlayAn = null; convPlaySrc = null;
  }
  try {
    if (!convPlayAc || convPlayAc.state === "closed") {
      convPlayAc = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (convPlayAc.state === "suspended") convPlayAc.resume();
    convPlaySrc = convPlayAc.createMediaElementSource(player);
    convPlayAn = convPlayAc.createAnalyser();
    convPlayAn.fftSize = 512;
    convPlaySrc.connect(convPlayAn);
    convPlayAn.connect(convPlayAc.destination);
    convPlayTd = new Uint8Array(convPlayAn.fftSize);
    convSemAnalisador = false;
    return true;
  } catch (e) {
    convPlayAn = null;
    convSemAnalisador = true;
    return false;
  }
}
function convPlayLevel() {
  if (!convPlayAn || !convPlayTd) return null;
  try {
    convPlayAn.getByteTimeDomainData(convPlayTd);
    let s = 0;
    for (let i = 0; i < convPlayTd.length; i++) {
      const v = (convPlayTd[i] - 128) / 128;
      s += v * v;
    }
    const rms = Math.sqrt(s / convPlayTd.length);
    const lvl = Math.max(0, Math.min(1, rms * 3.2));
    convPlayLevelSm += (lvl - convPlayLevelSm) * 0.35;
    return convPlayLevelSm;
  } catch (e) { return null; }
}

// --- Trovao sintetizado (WebAudio, sem asset) ---
// So no bravo TOTAL (nivel 2) e uma vez por resposta. Nunca em
// resposta normal. No bot nao ha equivalente (ver RELATORIO).
// B1: usa o AudioContext DEDICADO a reproducao (convPlayAc) —
// o `ac` do microfone e fechado por ensureMicAlive/stopWhisper
// e o trovao emudeceria junto com o analisador.
let convTrovaoUltimoReply = 0;
function convThunder() {
  try {
    if (!convPlayAc || convPlayAc.state === "closed") {
      convPlayAc = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (convPlayAc.state === "suspended") convPlayAc.resume();
    const dur = 1.6, sr = convPlayAc.sampleRate;
    const buf = convPlayAc.createBuffer(1, Math.floor(sr * dur), sr);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < ch.length; i++) {
      ch[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / ch.length, 2.2);
    }
    const src = convPlayAc.createBufferSource();
    src.buffer = buf;
    const lp = convPlayAc.createBiquadFilter();
    lp.type = "lowpass"; lp.frequency.value = 320;
    const g = convPlayAc.createGain();
    g.gain.setValueAtTime(0.5, convPlayAc.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, convPlayAc.currentTime + dur);
    src.connect(lp); lp.connect(g); g.connect(convPlayAc.destination);
    src.start();
    const osc = convPlayAc.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(70, convPlayAc.currentTime);
    osc.frequency.exponentialRampToValueAtTime(38, convPlayAc.currentTime + 0.9);
    const og = convPlayAc.createGain();
    og.gain.setValueAtTime(0.22, convPlayAc.currentTime);
    og.gain.exponentialRampToValueAtTime(0.001, convPlayAc.currentTime + 1.0);
    osc.connect(og); og.connect(convPlayAc.destination);
    osc.start(); osc.stop(convPlayAc.currentTime + 1.0);
  } catch (e) {}
}

// --- Caneca de CHOPE (cerveja, nunca cafe) ---
// Corpo ambar, espuma branca, asa, brilho. Desenhada no canvas
// sobre a mao esquerda dele. NADA de cafe: sem marrom, sem
// xicara, sem fumaca.
function convDrawBeerMug(x, y, s, tilt) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(tilt);
  const w = s * 0.62, h = s;
  // Alça: um único traço, com strokeStyle/lineWidth definidos
  // ANTES do stroke (N9: a versão anterior desenhava um traço
  // perdido com o estilo padrão e definia um fillStyle morto
  // que nunca era usado).
  ctx.lineWidth = s * 0.09;
  ctx.strokeStyle = "#d8c49a";
  ctx.beginPath();
  ctx.arc(w * 0.62, 0, w * 0.30, -1.2, 1.2);
  ctx.stroke();
  ctx.fillStyle = "#E8A020";
  ctx.fillRect(-w / 2, -h * 0.42, w, h * 0.92);
  ctx.fillStyle = "rgba(255,255,255,0.35)";
  ctx.fillRect(-w * 0.32, -h * 0.36, w * 0.14, h * 0.78);
  ctx.fillStyle = "#FFF6DC";
  ctx.beginPath();
  ctx.arc(-w * 0.28, -h * 0.44, w * 0.20, 0, 7);
  ctx.arc(0, -h * 0.50, w * 0.24, 0, 7);
  ctx.arc(w * 0.28, -h * 0.44, w * 0.20, 0, 7);
  ctx.fill();
  ctx.fillRect(-w / 2, -h * 0.46, w, h * 0.10);
  ctx.restore();
}

// --- Antebraco que segura o copo (overlay desenhado) ---
// Linha grossa cor de pele do cotovelo ate o copo + mao
// (elipse) no copo. O braco da imagem fica por baixo.
function convDrawArm(x0, y0, x1, y1, w) {
  ctx.save();
  ctx.strokeStyle = "#EBAA6C";
  ctx.lineWidth = w;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.stroke();
  ctx.strokeStyle = "#D18F52";
  ctx.lineWidth = w * 0.25;
  ctx.beginPath();
  ctx.moveTo(x0, y0 + w * 0.28);
  ctx.lineTo(x1, y1 + w * 0.28);
  ctx.stroke();
  ctx.fillStyle = "#EEB27D";
  ctx.beginPath();
  ctx.ellipse(x1, y1, w * 0.62, w * 0.45, 0, 0, 7);
  ctx.fill();
  ctx.restore();
}

// --- Raiozinhos do bravo (da mao do raio) ---
let convSparkSeed = 0, convSparkNext = 0;
function convDrawSparks(hx, hy, s, now) {
  if (now > convSparkNext) {
    convSparkSeed = Math.random();
    convSparkNext = now + 120;
  }
  const rnd = function (a, b) {
    const x = Math.sin(convSparkSeed * 999 + a * 57 + b * 131) * 43758.5453;
    return a + (x - Math.floor(x)) * (b - a);
  };
  ctx.save();
  glow("#ffd700", 18);
  ctx.strokeStyle = "#ffe45e";
  ctx.lineWidth = Math.max(2, s * 0.045);
  for (let k = 0; k < 4; k++) {
    const ang = rnd(0, 6.283) + k * 1.7;
    const len = s * rnd(0.5, 1.0);
    let px = hx, py = hy;
    ctx.beginPath();
    ctx.moveTo(px, py);
    for (let j = 0; j < 3; j++) {
      px += Math.cos(ang + rnd(-0.5, 0.5)) * len / 3;
      py += Math.sin(ang + rnd(-0.5, 0.5)) * len / 3;
      ctx.lineTo(px, py);
    }
    ctx.stroke();
  }
  ctx.restore();
  noGlow();
}

// --- Posicao do copo (espelho JS de copo_para_estado) ---
// parado: repouso; gole a cada ~7 s (1,2 s subindo ate a boca).
// falando: abaixado + balanco com o audio. bravo: largado.
function convCopoPos(cena, t, nivel) {
  const rx = ZEUS_CONV_COPO_REPOUSO.x, ry = ZEUS_CONV_COPO_REPOUSO.y;
  const gx = ZEUS_CONV_COPO_GOLE.x, gy = ZEUS_CONV_COPO_GOLE.y;
  if (cena === "parado") {
    const tt = t % 7.0;
    if (tt < 1.2) {
      const s = Math.sin((tt / 1.2) * Math.PI);
      return { x: rx + (gx - rx) * s, y: ry + (gy - ry) * s, tilt: 0.44 * s };
    }
    return { x: rx, y: ry, tilt: 0 };
  }
  if (cena === "falando") {
    const n = Math.max(0, Math.min(1, nivel || 0));
    return { x: rx + 0.02 * n, y: ry, tilt: 0.14 * n };
  }
  return { x: rx, y: ry, tilt: 0 };
}

// --- A CENA DE CONVERSA ---
// Posicao da imagem sentada: o rosto fica ANCORADO num ponto
// fixo da tela (fx0 = cx, fy0 = H*0.01 + ROSTO.y*imgH0) em
// qualquer zoom — a imagem cresce em volta do rosto, que nao se
// move (N8). Antes, ix = cx - iw (o rosto ficava iw/2 a esquerda
// do centro) e fy0 dependia de ih (o rosto DESCIA ao dar zoom).
// imgH0 e a altura de referencia (zoom 1, sem respirar).
function convImagemPos(cx, H, imgH0, sc) {
  const iw = imgH0 * sc, ih = imgH0 * sc;
  const fx0 = cx, fy0 = H * 0.01 + ZEUS_CONV_ROSTO.y * imgH0;
  return { ix: fx0 - ZEUS_CONV_ROSTO.x * iw, iy: fy0 - ZEUS_CONV_ROSTO.y * ih, iw, ih };
}

function drawZeusConversa(t) {
  if (W < 10 || H < 10) { resize2d(); if (W < 10 || H < 10) return; }
  const cx = W / 2, U = Math.min(W, H);
  const cor = accent();
  const now = performance.now();
  const bravo = convBravo | 0;
  const falando = state === "speaking" || performance.now() < speakUntil;
  const ouvindo = state === "listening";
  const pensando = state === "thinking";
  const cena = bravo > 0 ? "bravo"
    : falando ? "falando"
    : ouvindo ? "ouvindo"
    : pensando ? "pensando" : "parado";
  // Trovao do bravo total: uma vez por resposta (speakUntil muda a
  // cada fala nova). Nunca em resposta normal.
  if (falando && bravo >= 2 && convTrovaoUltimoReply !== speakUntil) {
    convTrovaoUltimoReply = speakUntil;
    convThunder();
  }
  // --- Ceu de tempestade (igual ao do Zeus Muse) ---
  ctx.fillStyle = lg(0, 0, 0, H, [[0, "#0a1128"], [0.55, "#101a33"], [1, "#05070f"]]);
  ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 5; i++) {
    const nx = (((i * 0.23 + t * 0.006 * (1 + i * 0.25)) % 1.3) - 0.15) * W;
    const ny = H * (0.05 + i * 0.06);
    ctx.fillStyle = "rgba(18,26,46,0.9)";
    ctx.beginPath(); ctx.ellipse(nx, ny, U * 0.16, U * 0.045, 0, 0, 7); ctx.fill();
    ctx.beginPath(); ctx.ellipse(nx + U * 0.07, ny + U * 0.015, U * 0.11, U * 0.035, 0, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(0,229,255,0.25)"; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.ellipse(nx, ny - U * 0.01, U * 0.16, U * 0.045, 0, Math.PI, Math.PI * 2); ctx.stroke();
  }
  if (!zcbBolt || now > zcbBolt.next) { zcbBolt = zcbNewBolt(); }
  if (!zcbBolt2 || now > zcbBolt2.next) { zcbBolt2 = zcbNewBolt(); }
  if (zcbBolt) zcbDrawBolt(zcbBolt, -10, H * 0.55, 0.95);
  if (zcbBolt2) zcbDrawBolt(zcbBolt2, -10, H * 0.45, 0.7);
  // --- O Zeus sentado; sem a imagem, cai para o avatar normal ---
  if (!(zeusConvImg.complete && zeusConvImg.naturalWidth > 0)) {
    drawZeusMuse(t);
    return;
  }
  // Zoom do bravo: aproxima da tela, centrado no rosto.
  const zoom = bravo >= 2 ? 1.18 : bravo === 1 ? 1.08 : 1.0;
  const imgH0 = Math.min(H * 0.72, W * 0.92);
  const breathe = falando ? 0.012 * Math.abs(Math.sin(t * 11)) : 0;
  const sc = (1 + breathe) * zoom;
  const { ix, iy, iw, ih } = convImagemPos(cx, H, imgH0, sc);
  ctx.drawImage(zeusConvImg, ix, iy, iw, ih);
  // --- Brilho do raio dourado na mao (toque) ---
  const bx = ix + ZEUS_CONV_MAO_RAIO.x * iw, by = iy + ZEUS_CONV_MAO_RAIO.y * ih;
  const tapAge = (now - zeusMuseTap) / 700, tapK = (zeusMuseTap && tapAge < 1) ? (1 - tapAge) : 0;
  if (tapK > 0) {
    ctx.save(); glow("#ffd700", 30 * tapK);
    ctx.fillStyle = rg(bx, by, 0, U * 0.075 * (1 + tapK), [[0, "rgba(255,215,0," + (0.55 * tapK) + ")"], [1, "rgba(255,215,0,0)"]]);
    ctx.beginPath(); ctx.arc(bx, by, U * 0.075 * (1 + tapK), 0, 7); ctx.fill(); ctx.restore(); noGlow();
  }
  // --- Antebraco + caneca de CHOPE (cerveja) ---
  // Analisador da reproducao: criado na primeira fala Edge e
  // reutilizado. Com TTS do navegador NAO ha <audio> para
  // analisar — nivel = null e a boca fica em 0.30 (N7; sem a
  // guarda, o analisador seria criado sobre o player silencioso
  // e a boca ficaria em ~0.10).
  let nivel = 0;
  if (falando && convEdgeTocando) { convEnsurePlayAnalyser(); nivel = convPlayLevel(); }
  else if (falando) { nivel = null; }
  const pos = convCopoPos(cena, t, nivel === null ? 0 : nivel);
  const ex = ix + ZEUS_CONV_COTOVELO_E.x * iw, ey = iy + ZEUS_CONV_COTOVELO_E.y * ih;
  const mx0 = ix + pos.x * iw, my0 = iy + pos.y * ih;
  convDrawArm(ex, ey, mx0, my0, U * 0.052);
  convDrawBeerMug(mx0, my0 - U * 0.012, U * 0.085, pos.tilt);
  // --- Boca: audio de verdade quando falando; quieta ouvindo ---
  let openM;
  if (falando) {
    if (nivel === null) { openM = 0.30; convSemAnalisador = true; }
    else { openM = 0.10 + 0.90 * nivel; convSemAnalisador = false; }
  } else if (ouvindo) { openM = 0.05; }
  else if (pensando) { openM = 0.03; }
  else { openM = 0.06 + 0.02 * Math.sin(t * 1.6); }
  const mx = ix + ZEUS_CONV_MOUTH.x * iw, my = iy + ZEUS_CONV_MOUTH.y * ih;
  const MW = ZEUS_CONV_MOUTH.hw * 2 * iw, mouthH = openM * ZEUS_CONV_MOUTH.mh * iw + 1;
  if (openM > 0.12) {
    ctx.save();
    ctx.beginPath(); ctx.ellipse(mx, my + mouthH * 0.35, MW / 2, mouthH * 0.55, 0, 0, 7); ctx.clip();
    ctx.fillStyle = rg(mx, my, 0, mouthH + 8, [[0, "#5a1212"], [1, "#1c0505"]]);
    ctx.fillRect(mx - MW / 2, my - mouthH * 0.2, MW, mouthH + 8);
    if (openM > 0.50) { ctx.fillStyle = "#f4f4ee"; ctx.fillRect(mx - MW * 0.32, my - 1, MW * 0.64, mouthH * 0.30); }
    if (openM > 0.55) { ctx.fillStyle = "#c25a6a"; ctx.beginPath(); ctx.ellipse(mx, my + mouthH * 0.72, MW * 0.26, mouthH * 0.32, 0, 0, 7); ctx.fill(); }
    ctx.restore();
  }
  // --- BRAVO: olho vermelho/escuro + raiozinhos da mao do raio ---
  if (bravo > 0) {
    const ew = U * 0.016, eh = U * 0.010;
    const ex1 = ix + ZEUS_CONV_OLHO_E.x * iw, ey1 = iy + ZEUS_CONV_OLHO_E.y * ih;
    const ex2 = ix + ZEUS_CONV_OLHO_D.x * iw, ey2 = iy + ZEUS_CONV_OLHO_D.y * ih;
    ctx.save();
    glow(bravo >= 2 ? "#ff2211" : "#881111", bravo >= 2 ? 16 : 8);
    ctx.fillStyle = bravo >= 2 ? "rgba(255,30,15,0.95)" : "rgba(120,10,10,0.9)";
    ctx.beginPath(); ctx.ellipse(ex1, ey1, ew, eh, 0, 0, 7); ctx.fill();
    ctx.beginPath(); ctx.ellipse(ex2, ey2, ew, eh, 0, 0, 7); ctx.fill();
    ctx.restore(); noGlow();
    ctx.strokeStyle = bravo >= 2 ? "rgba(255,40,20,0.9)" : "rgba(90,10,10,0.9)";
    ctx.lineWidth = Math.max(2, U * 0.006);
    ctx.beginPath();
    ctx.moveTo(ex1 - ew * 1.3, ey1 - eh * 1.6); ctx.lineTo(ex1 + ew * 1.3, ey1 - eh * 0.4);
    ctx.moveTo(ex2 - ew * 1.3, ey2 - eh * 0.4); ctx.lineTo(ex2 + ew * 1.3, ey2 - eh * 1.6);
    ctx.stroke();
    if (bravo >= 2) convDrawSparks(bx, by, U * 0.11, now);
  }
  // --- Flash do toque + rodape ---
  if (tapK > 0) { ctx.fillStyle = "rgba(255,240,180," + (0.10 * tapK) + ")"; ctx.fillRect(0, 0, W, H); }
  ctx.font = "10px 'Courier New', monospace"; ctx.fillStyle = cor; ctx.textAlign = "left";
  ctx.fillText("ZEUS // CONVERSA", 12, H - 34);
  ctx.fillText(cena.toUpperCase() + (bravo > 0 ? " • BRAVO " + bravo : "") + " • BOCA " + (convSemAnalisador ? "SEM ANALISADOR" : Math.round(openM * 100) + "%"), 12, H - 20);
  ctx.textAlign = "right";
  ctx.fillText("conversando por voz • toque no Zeus", W - 12, H - 20);
  ctx.textAlign = "left";
  drawPointerFx(t, cor, "conversando por voz ⚡");
  ctx.fillStyle = "rgba(0,0,0,0.12)"; for (let y = 0; y < H; y += 4) ctx.fillRect(0, y, W, 1);
}

// --- Sincronizacao com os args do Python (ver C6) ---
// Chamar no handler de args, junto a leitura de live_mode:
//   convAtivo = !!a.conversa_ativo; convBravo = a.bravo | 0;
// (convFase foi REMOVIDO na correcao N6: a cena e decidida pelo
// estado vivo do componente; o Python nao manda mais a fase.)
// E no frame(): trocar o dispatch por:
//   if (avatar === "zeus_muse" && convAtivo) drawZeusConversa(t);
//   else if (avatar === "zeus_muse") drawZeusMuse(t); ...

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
  // Otimizacao (throttle 13/12): ocioso ~15fps (respirar/piscar
  // continua suave); falando/ouvindo/pensando segue ~30fps.
  const __zeusFrameMs = (state === "idle" && !playActive) ? 66 : 33;
  if (now - __zeusLastRender < __zeusFrameMs) { return; }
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
      if (avatar === "eye") drawEye(t); else if (avatar === "robot") drawRobot(t); else if (avatar === "zeus_muse" && convAtivo) drawZeusConversa(t); else if (avatar === "zeus_muse") drawZeusMuse(t); else drawZeusCyber(t); // fallback: cabeça cyberpunk, nunca o robô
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


# 5 avatares no seletor: o Zeus Muse (fala) (padrão — o MESMO Zeus
# do avatar do Muse, escolhido pelo Danilo em 2026-12-08), a cabeça
# Zeus Cyberpunk (fala), a esfera 3D, o olho e o robô. A estátua
# ("Zeus Mitologia 3D com raios") foi removida a pedido do Danilo
# (imagem azulada, chapada); os outros Zeus (rosto antigo, 3D antigo,
# animado) continuam fora. A imagem estática ("Zeus Mitológico
# (imagem)") NÃO volta: o Danilo rejeitou imagem parada — o Zeus Muse
# NÃO é imagem parada: a boca abre/fecha falando, os raios caem no
# céu e o toque reage (flash + frase falada).
AVATAR_MAP = {
    "Zeus Muse (fala)": "zeus_muse",
    "Zeus Cyberpunk (fala)": "zeus_cyber",
    "Esfera 3D (Cyberpunk)": "sphere",
    "Olho Cibernético": "eye",
    "Robô Digital": "robot",
}


# Rótulos curtos dos botões rápidos de troca de avatar.
_ZF_ROTULOS_RAPIDOS = {
    "Zeus Muse (fala)": "Muse",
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


# Avatar PADRÃO do topo: Zeus Muse (fala) — o mesmo Zeus do avatar
# do Muse (trava do avatar retirada pelo Danilo em 2026-12-09).
# O usuário pode trocar pelo selectbox na sidebar (session_state
# "avatar_sel"); sem escolha, cai neste padrão.
ZEUS_AVATAR_FIXO = "Zeus Muse (fala)"


def _bravo_efetivo_turno(texto_turno):
    """Nivel bravo EFETIVO da pergunta atual (app) — ver B3/C10.

    Le o n DEPOIS da chamada a processar_prompt (que registou a
    pergunta via _zeus_nota_repeticao, quando o caminho passa pelo
    LLM — a fonte do n e _ZEUS_REPETICAO_ESTADO, lida APOS a
    chamada, como a verificacao prescreveu). Se a resposta veio
    de memoria direta/skill (sem passar pelo LLM), o n e o da
    ultima vez — o nivel de REPETICAO pode ficar um abaixo do
    real; a pergunta TRIVIAL irrita de primeira (nivel 2) com
    qualquer n, porque o nivel efetivo consulta o texto.
    Precedencia: isencao > trivial > repeticao. Sem o modulo, 0.
    Nunca levanta. NOTA: hoje sem chamadores — o caminho vivo da
    cena/voz brava e voz_brava_para_turno em render_avatar_voice;
    esta funcao fica como espelho documentado da regra.
    """
    try:
        _chave = _zeus_normalizar_pergunta(texto_turno)
        _n = int((_ZEUS_REPETICAO_ESTADO.get(_chave) or {}).get("n", 0) or 0)
    except Exception:
        _n = 0
    try:
        if _avatar_conversa is not None:
            return _avatar_conversa.nivel_bravo_efetivo(_n, texto_turno)
    except Exception:
        pass
    return 0


def _sintetizar_bravo(pedaco, voz_brava, bravo, rate=1.0):
    """Sintetiza UM pedaco ja limpo na voz brava, com prosodia por PARAMETROS.

    O pedaco chega JA LIMPO por _limpar_para_fala e JA DIVIDIDO por
    _dividir_em_frases (a prosodia NUNCA passa pelo limpador nem
    pelo divisor — e nem precisa: nao ha tags, so parametros). A
    taxa final combina a taxa do usuario com a da prosodia
    (taxa_efetiva). Se a sintese com prosodia voltar None, tenta o
    texto puro NA VOZ BRAVA com prosodia neutra (o timbre diferente
    ja muda a voz). Nunca levanta.
    """
    try:
        _pros = _avatar_conversa.prosodia_brava(bravo) if _avatar_conversa is not None else {}
    except Exception:
        _pros = {}
    if _pros:
        try:
            _mp3 = _edge_sintetizar_pedaco(
                pedaco, voz_brava,
                _avatar_conversa.taxa_efetiva(rate, _pros),
                volume=_pros.get("volume", "+0%"),
                pitch=_pros.get("pitch", "+0Hz"))
            if _mp3:
                return _mp3
        except Exception:
            pass
    try:
        return _edge_sintetizar_pedaco(pedaco, voz_brava, rate)
    except Exception:
        return None


def _anexo_e_edicao(texto):
    """True quando o texto com foto anexada pede EDICAO (ou video
    a partir da foto). Mesma regra do bot (_foto_intencao).
    Sem verbo de edicao, a foto + texto vai para a visao.
    IMAGEM-NATURAL (item 6): "jeito"/"assim" tambem referenciam a
    foto (so e chamada com foto anexada)."""
    import re as _re
    n = (texto or "").lower()
    if _re.search(r"\b(video|videos|anima\w*|clipe|gif)\b", n):
        return True
    return bool(
        _re.search(r"\b(edita\w*|editar|coloca\w*|bota\w*|troca\w*|"
                   r"muda\w*|melhora\w*|melhore\w*|tira\w*|remove\w*|"
                   r"adiciona\w*|poe\w*|deixa\w*|faz\w*|cria\w*|"
                   r"transforma\w*)\b", n)
        and _re.search(r"\b(foto|imagem|ela|essa|praia|lado|fundo|jeito|assim)\b", n))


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
        _bravo_p = int(st.session_state.get("avatar_audio_bravo", 0) or 0)
        if _bravo_p >= 1:
            _mp3_p = _sintetizar_bravo(_pendentes[0], _voz_p, _bravo_p, _rate_p)
        else:
            _mp3_p = _edge_sintetizar_pedaco(_pendentes[0], _voz_p, _rate_p)
        if _mp3_p:
            _lista = list(st.session_state.get("avatar_audio") or [])
            _lista.append(base64.b64encode(_mp3_p).decode())
            st.session_state.avatar_audio = _lista
            st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
        st.session_state.avatar_audio_pendentes = _pendentes[1:]
    # Voz ao vivo (P2): estado em session_state + botao + status.
    # Sem o modulo, mostra indisponivel e o resto segue igual.
    _est = None
    if _voz_ao_vivo is None:
        st.caption("⚠️ Voz ao vivo indisponível")
    else:
        _ss = st.session_state
        if "voz_ao_vivo" not in _ss:
            _ss["voz_ao_vivo"] = _voz_ao_vivo.novo_estado()
        _est = _ss["voz_ao_vivo"]
        if st.button("💬 Conversar" if not _est["ativo"] else "⏹️ Parar conversa",
                     key="voz_ao_vivo_toggle"):
            _voz_ao_vivo.alternar(_est)
            st.rerun()
        # CONSERTO DEFENSIVO (2026-12-09): o status é só uma linha
        # informativa — nunca pode derrubar o app. O ternário com
        # continuação por backslash virou if/else simples e o bloco
        # inteiro ganhou try/except com fallback em duas etapas.
        try:
            if _voz_filtros:
                st.caption(_voz_filtros.resumo_estado_melhorado(_est))
            else:
                st.caption(_voz_ao_vivo.resumo_estado(_est))
            # B5: guardar — sem o módulo não há indicador; o caption
            # com if/else acima já cobre o caso (sem ele, AttributeError).
            if _voz_filtros:
                _ind = _voz_filtros.indicador(_est)
                st.markdown(f"<span style='color:{_ind['cor']};font-weight:600'>"
                            f"{_ind['texto_completo']}</span>", unsafe_allow_html=True)
        except Exception:
            try:
                st.caption(_voz_ao_vivo.resumo_estado(_est))
            except Exception:
                pass  # sem status: o app segue sem a linha informativa
        # A cada rerun, respeita a parada automática:
        _parar, _mot = _voz_ao_vivo.verificar_limites(_est)
        if _parar:
            _voz_ao_vivo.desligar(_est, motivo=_mot)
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
        **(_voz_ao_vivo.args_componente(_est) if _voz_ao_vivo is not None else {}),
        conversa_ativo=bool((st.session_state.get("voz_ao_vivo") or {}).get("ativo")),
        bravo=int(st.session_state.get("avatar_bravo", 0) or 0),
        transcript=st.session_state.get("avatar_transcript"),
        key=f"zeus_avatar_{_html_hash}",
        default=None,
    )
    if ev and ev.get("id") != st.session_state.get("last_event_id"):
        st.session_state.last_event_id = ev["id"]
        if _voz_ao_vivo is not None and ev.get("live_toggle"):
            _voz_ao_vivo.alternar(_est)
            st.rerun()
        elif ev.get("mic_broken"):
            # JS-3: o iframe avisa quando o microfone parou; o Python
            # desliga o modo com o motivo. Guardas (n5): sem o modulo
            # da voz ao vivo _est e None — sem elas, AttributeError.
            if _voz_ao_vivo is not None:
                _voz_ao_vivo.desligar(_est, motivo=ev.get("motivo") or "microfone falhou")
            if _voz_filtros and _est is not None:
                st.session_state.avatar_reply = _voz_filtros.mensagem_parada(_est)
            else:
                st.session_state.avatar_reply = "⏸️ Parei de escutar."
            st.rerun()
        elif ev.get("audio"):
            if _voz_ao_vivo is not None:
                # B3 (n3 da voz ao vivo): o try/except do base64.b64decode
                # e o do P4 (PR-prep app.py:6724–6727) — audio malformado
                # vira b"" e erro honesto, nunca levanta aqui.
                try:
                    raw = base64.b64decode(ev["audio"])
                except Exception:
                    raw = b""
                if _voz_filtros:
                    _filt = _voz_filtros.preparar_turno(_est, raw, ev.get("mime", ""))
                else:
                    _filt = {"acao": "passar", "audio": raw,
                             "mime": ev.get("mime", ""), "mensagem": None, "meta": {}}
                if _filt["acao"] == "ignorar":
                    pass  # modo desligado: não faz nada
                elif _filt["acao"] == "so_ruido":
                    _voz_filtros.definir_fase(_est, "ouvindo_ruido")
                    st.session_state.avatar_reply = _filt["mensagem"]
                    st.session_state.avatar_reply_id = ev["id"]
                    st.session_state.avatar_transcript = ""
                    st.rerun()
                elif _filt["acao"] == "erro":
                    st.session_state.avatar_reply = _filt["mensagem"]
                    st.session_state.avatar_reply_id = ev["id"]
                    st.rerun()
                else:
                    # B5: guardar — com _voz_filtros is None o fallback é
                    # "passar" e cai aqui; sem guarda, AttributeError no
                    # rerun (o módulo pode faltar se o upload falhar na PR).
                    if _voz_filtros:
                        _voz_filtros.definir_fase(_est, "transcrevendo")
                    _ctx = [m.get("content", "") for m in
                            st.session_state.get("messages", [])[-6:]]
                    if _voz_filtros:
                        _tr = _voz_filtros.adaptador_transcrever(
                            transcrever_audio_meta, contexto=_ctx)
                    else:
                        _tr = transcrever_audio
                    _r = _voz_ao_vivo.executar_turno(
                        _est, _filt["audio"], _filt["mime"],
                        transcrever=_tr, processar=processar_prompt,
                        # B4 (N1 da voz ao vivo): manter o adaptador_tts do
                        # P4 (PR-prep app.py:6731-6736) — com TTS do
                        # navegador, cada turno sintetizaria Edge a toa
                        # (e o dreno sintetizaria pendentes).
                        sintetizar_pedaco=_voz_ao_vivo.adaptador_tts(
                            _edge_sintetizar_pedaco, tts_engine == "edge"),
                        dividir_em_frases=_dividir_em_frases,
                        limpar_para_fala=_limpar_para_fala, voz=voz, rate=tts_rate)
                    if _r["ignorado"]:
                        pass  # modo desligado: não faz nada
                    else:
                        # C8a: a voz brava usa o nivel EFETIVO (o n
                        # e lido DEPOIS de processar_prompt, que
                        # registou a pergunta dentro de
                        # executar_turno). O turno ja sintetizou o
                        # 1o pedaco na voz normal — re-sintetizar
                        # na voz brava (1 chamada Edge extra por
                        # resposta brava) e trocar _r["audio"].
                        _voz_fala, _bravo = voz, 0
                        if _avatar_conversa is not None:
                            try:
                                _n_rep = int((_ZEUS_REPETICAO_ESTADO.get(_zeus_normalizar_pergunta(_r["texto"] or "")) or {}).get("n", 0) or 0)
                                _voz_fala, _bravo = _avatar_conversa.voz_brava_para_turno(
                                    _n_rep, _r["texto"] or "", listar_vozes_edge(), voz)
                            except Exception:
                                _voz_fala, _bravo = voz, 0
                        st.session_state["avatar_bravo"] = _bravo
                        st.session_state["avatar_audio_bravo"] = _bravo
                        if _r.get("ok") and _bravo >= 1 and _r.get("resposta") and not _r["resposta"].startswith(("❌", "⚠️")):
                            _pedacos = _dividir_em_frases(_limpar_para_fala(_r["resposta"]))
                            if _pedacos:
                                _mp3_b = _sintetizar_bravo(_pedacos[0], _voz_fala, _bravo, tts_rate)
                                if _mp3_b:
                                    _r["audio"] = [base64.b64encode(_mp3_b).decode()]
                        st.session_state.avatar_reply = _r["resposta"]
                        st.session_state.avatar_reply_id = ev["id"]
                        st.session_state.avatar_audio = _r["audio"]
                        st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
                        st.session_state.avatar_audio_pendentes = _r["pendentes"]
                        st.session_state.avatar_audio_voz = _voz_fala
                        st.session_state.avatar_audio_rate = tts_rate
                        st.session_state.avatar_transcript = _r["texto"] or ""
                        st.rerun()
                    # B5: guardar como acima — sem o módulo, segue o P4
                    # sem indicador de fase (o turno não pode quebrar).
                    if _r["ok"]:
                        if _voz_filtros:
                            _voz_filtros.definir_fase(_est, "falando")
                    elif not _r["desligou"]:
                        if _voz_filtros:
                            _voz_filtros.definir_fase(_est, "ouvindo")  # N4: volta a ouvir
                    st.rerun()
            else:
                # Sem o modulo: caminho atual (um turno de voz avulso).
                texto, resposta, veio_de_audio = ev.get("text"), "", True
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
                # C8a: voz brava pelo nivel EFETIVO (n lido DEPOIS
                # de processar_prompt, que registou a pergunta).
                _voz_fala, _bravo = voz, 0
                if _avatar_conversa is not None and texto:
                    try:
                        _n_rep = int((_ZEUS_REPETICAO_ESTADO.get(_zeus_normalizar_pergunta(texto)) or {}).get("n", 0) or 0)
                        _voz_fala, _bravo = _avatar_conversa.voz_brava_para_turno(
                            _n_rep, texto, listar_vozes_edge(), voz)
                    except Exception:
                        _voz_fala, _bravo = voz, 0
                st.session_state["avatar_bravo"] = _bravo
                st.session_state["avatar_audio_bravo"] = _bravo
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
                        if _bravo >= 1:
                            _mp3_0 = _sintetizar_bravo(_pedacos[0], _voz_fala, _bravo, tts_rate)
                        else:
                            _mp3_0 = _edge_sintetizar_pedaco(_pedacos[0], voz, tts_rate)
                        if _mp3_0:
                            audio = [base64.b64encode(_mp3_0).decode()]
                            pendentes = _pedacos[1:]
                st.session_state.avatar_reply = resposta
                st.session_state.avatar_reply_id = ev["id"]
                st.session_state.avatar_audio = audio
                st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
                st.session_state.avatar_audio_pendentes = pendentes
                st.session_state.avatar_audio_voz = _voz_fala
                st.session_state.avatar_audio_rate = tts_rate
                st.session_state.avatar_transcript = texto if veio_de_audio else ""
                st.rerun()
        elif ev.get("text") or ev.get("foto"):
            # N5: caminho de texto INTACTO, igual ao atual
            # (app.py:6636-6678): texto digitado na caixa do avatar
            # -> processar_prompt -> TTS (so Edge, mesma regra de
            # :6653) -> session state -> rerun. Nao passa pelo
            # modulo (o modulo e so para audio).
            # GEMINI-MIDIA (12:47): foto anexada pelo icone 📷 do
            # input chega em ev["foto"] {data (b64), mime, name}.
            _texto = ev.get("text") or ""
            _foto_anexo = ev.get("foto") or {}
            _foto_bytes = None
            if isinstance(_foto_anexo, dict) and _foto_anexo.get("data"):
                try:
                    _foto_bytes = base64.b64decode(_foto_anexo["data"])
                except Exception:
                    _foto_bytes = None
            if _foto_bytes:
                st.session_state["chat_foto_anexo"] = {
                    "bytes": _foto_bytes,
                    "mime": _foto_anexo.get("mime") or "image/jpeg",
                    "ts": time.time()}
            _sid_anexo = st.session_state.session_id
            if _foto_bytes and not _texto.strip():
                # Foto sem pedido: pergunta o que fazer (igual ao
                # bot) e deixa o anexo pendente p/ a proxima msg.
                _resposta = ("📷 Recebi a foto. O que você quer que eu faça "
                             "com ela? Ex.: “coloca uma pessoa do lado como "
                             "se fosse numa praia”.")
                st.session_state.messages.append(
                    {"role": "user", "content": "📷 foto anexada"})
                add_message(_sid_anexo, "user", "📷 foto anexada")
                st.session_state.messages.append(
                    {"role": "assistant", "content": _resposta})
                add_message(_sid_anexo, "assistant", _resposta)
            elif _foto_bytes and not _anexo_e_edicao(_texto):
                # Foto + pergunta sobre ela: visao — a LLM do chat
                # nao ve a foto e nao pode responder sobre ela sem
                # alucinar. Consome o anexo.
                _resposta = analisar_imagem(
                    base64.b64encode(_foto_bytes).decode("utf-8"),
                    _foto_anexo.get("mime") or "image/jpeg", _texto)
                st.session_state.messages.append(
                    {"role": "user", "content": "📷 " + _texto})
                add_message(_sid_anexo, "user", "📷 " + _texto)
                st.session_state.messages.append(
                    {"role": "assistant", "content": _resposta})
                add_message(_sid_anexo, "assistant", _resposta)
                st.session_state.pop("chat_foto_anexo", None)
            else:
                _resposta = processar_prompt(_texto)
            # C8a: voz brava pelo nivel EFETIVO (n lido DEPOIS de
            # processar_prompt, que registou a pergunta).
            _voz_fala, _bravo = voz, 0
            if _avatar_conversa is not None and _texto:
                try:
                    _n_rep = int((_ZEUS_REPETICAO_ESTADO.get(_zeus_normalizar_pergunta(_texto)) or {}).get("n", 0) or 0)
                    _voz_fala, _bravo = _avatar_conversa.voz_brava_para_turno(
                        _n_rep, _texto, listar_vozes_edge(), voz)
                except Exception:
                    _voz_fala, _bravo = voz, 0
            st.session_state["avatar_bravo"] = _bravo
            st.session_state["avatar_audio_bravo"] = _bravo
            _audio, _pendentes = None, []
            if _texto and tts_engine == "edge" and not _resposta.startswith(("❌", "⚠️")):
                _pedacos = _dividir_em_frases(_limpar_para_fala(_resposta))
                if _pedacos:
                    if _bravo >= 1:
                        _mp3_0 = _sintetizar_bravo(_pedacos[0], _voz_fala, _bravo, tts_rate)
                    else:
                        _mp3_0 = _edge_sintetizar_pedaco(_pedacos[0], voz, tts_rate)
                    if _mp3_0:
                        _audio = [base64.b64encode(_mp3_0).decode()]
                        _pendentes = _pedacos[1:]
            st.session_state.avatar_reply = _resposta
            st.session_state.avatar_reply_id = ev["id"]
            st.session_state.avatar_audio = _audio
            st.session_state.avatar_audio_id = st.session_state.get("avatar_audio_id", 0) + 1
            st.session_state.avatar_audio_pendentes = _pendentes
            st.session_state.avatar_audio_voz = _voz_fala
            st.session_state.avatar_audio_rate = tts_rate
            st.session_state.avatar_transcript = ""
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
    try:
        _zf_b2_exec(lambda s3, b: s3.put_object(Bucket=b, Key=chave, Body=body, ContentType=ctype))
    except Exception:
        # R2-ESPELHO (fallback de escrita, regra 11:38): o PUT no B2
        # falhou — a escrita NÃO se perde: vai só para o R2 e a chave
        # entra na fila de cura do B2 (copiada de volta pelo sync do
        # cofre quando o B2 voltar). A recusa do portão acima NÃO cai
        # para o R2 — a allowlist vale nos dois lados.
        try:
            from zeus_r2_espelho import espelhar_put as _r2_espelhar
            from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
            if _r2_espelhar(chave, body, ctype,
                            getenv=lambda n: _zf_secret_limpo(n, ""),
                            log_fn=log):
                _r2_marcar(chave)
                return True, f"Salvo no R2 (B2 pendente): {chave}"
        except Exception:
            pass
        raise
    # R2-ESPELHO: espelha a escrita (best-effort; nunca muda o retorno).
    try:
        from zeus_r2_espelho import espelhar_put as _r2_espelhar
        _r2_espelhar(chave, body, ctype,
                     getenv=lambda n: _zf_secret_limpo(n, ""), log_fn=log)
    except Exception:
        pass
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
    # R2-ESPELHO (intercalamento, regra 11:38): as leituras revezam
    # entre R2 e B2 (base 70% R2). A segunda fonte é sempre tentada
    # quando a primeira falha ou não tem a chave — o R2 pode ter o que
    # o B2 não tem (escrita só-R2 durante pane do B2) e vice-versa.
    # No acerto do R2 NÃO registra orçamento B2 (o R2 não consome
    # Classe B).
    def _tentar_r2():
        from zeus_r2_espelho import baixar as _r2_baixar
        _r2_estado, _r2_dados = _r2_baixar(
            chave, getenv=lambda n: _zf_secret_limpo(n, ""), log_fn=log)
        if _r2_estado == "ok":
            return _r2_dados
        return None

    def _tentar_b2():
        # REGRA B2 (E-20): orçamento — cada GET conta; ao bater a fatia do
        # app (300/dia), degrada até as 21:00.
        try:
            from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
            _orc_reg("app", log_fn=log)
        except Exception:
            pass
        return _zf_b2_exec(lambda s3, b: s3.get_object(Bucket=b, Key=chave)["Body"].read())

    _r2_primeiro = True
    try:
        from zeus_r2_espelho import escolher_r2_primeiro as _r2_escolher
        _r2_primeiro = bool(_r2_escolher(
            "app", getenv=lambda n: _zf_secret_limpo(n, "")))
    except Exception:
        _r2_primeiro = True
    if _r2_primeiro:
        try:
            _dados = _tentar_r2()
        except Exception:
            _dados = None
        if _dados is not None:
            return _dados
        return _tentar_b2()
    try:
        return _tentar_b2()
    except Exception:
        _dados = None
        try:
            _dados = _tentar_r2()
        except Exception:
            pass
        if _dados is not None:
            return _dados
        raise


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
    # R2-ESPELHO: apaga o espelho também (best-effort).
    try:
        from zeus_r2_espelho import espelhar_delete as _r2_apagar
        _r2_apagar(chave, getenv=lambda n: _zf_secret_limpo(n, ""),
                   log_fn=log)
    except Exception:
        pass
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


# ---------------------------------------------------------------------------
# Gastos ("anota meus gastos", modulo agentes/zeus_gastos.py).
# Leitura com TTL 300 s em session_state (mesmo idioma de
# _zf_painel_trader_bloco): "quanto gastei?" repetido nao queima a
# fatia de 300 Class-B/dia do app. A escrita invalida o cache.
# Os adaptadores servem so a memoria/gastos.json (como
# _zf_trader_b2_get so serve ao trader).
# ---------------------------------------------------------------------------

def _zf_gastos_cache_ler(forcar=False):
    """("ok"|"ausente"|"falha", dados) de memoria/gastos.json, com TTL
    300 s. Mesmo contrato de _zf_painel_json: "ausente" = o B2
    confirmou que a chave nao existe; "falha" = nao deu para saber
    (cap, rede, JSON invalido) — e falha NAO e cacheada, para a
    proxima pergunta tentar de novo. Nunca levanta, nunca escreve."""
    _CHAVE = "memoria/gastos.json"
    _TTL = 300
    try:
        _agora = time.time()
        _cache = st.session_state.get("_zf_gastos_cache") or {}
        if (not forcar and _cache.get("status") in ("ok", "ausente")
                and (_agora - float(_cache.get("ts") or 0)) < _TTL):
            return _cache["status"], _cache.get("dados")
        _st, _dados = _zf_painel_json(_CHAVE)
        if _st in ("ok", "ausente"):
            st.session_state["_zf_gastos_cache"] = {
                "status": _st, "dados": _dados, "ts": _agora}
        return _st, _dados
    except Exception:
        return "falha", None


def _zf_gastos_b2_get(chave):
    """Adaptador b2_get(chave) -> bytes|None para zeus_gastos.
    Ausente -> None; falha de leitura -> levanta RuntimeError (o
    modulo distingue "nunca houve gasto" de "nao sei" e nao
    sobrescreve nada quando a leitura falha)."""
    _st, _dados = _zf_gastos_cache_ler()
    if _st == "ausente":
        return None
    if _st != "ok":
        raise RuntimeError("nao consegui ler %s no B2" % chave)
    return json.dumps(_dados, ensure_ascii=False).encode("utf-8")


def _zf_gastos_b2_existe(chave):
    """Adaptador b2_existe(chave) -> bool para zeus_gastos (via o
    mesmo cache de 300 s: zero GET extra). Falha -> levanta."""
    _st, _dados = _zf_gastos_cache_ler()
    if _st == "ok":
        return True
    if _st == "ausente":
        return False
    raise RuntimeError("nao consegui verificar %s no B2" % chave)


def _zf_gastos_b2_put(chave, dados_bytes):
    """Adaptador b2_put(chave, bytes) -> bool sobre zf_b2_put_v2
    (que devolve (bool, msg)). Invalida o cache de leitura."""
    _ok, _msg = zf_b2_put_v2(chave, dados_bytes,
                             "application/json; charset=utf-8")
    if _ok:
        try:
            st.session_state["_zf_gastos_cache"] = {
                "status": None, "dados": None, "ts": 0.0}
        except Exception:
            pass
    return bool(_ok)


# ---------------------------------------------------------------------------
# Google (Gmail + Agenda): OAuth + roteador de linguagem natural
# (lote unico, PR 3). Molde _zf_gastos_anotar. Adaptadores B2 proprios
# (D3): os de gastos leem so a chave de gastos (ignoram a chave) e nao
# servem aqui. Singleton de clientes (N4) para o cache em memoria do
# token valer entre reruns.
# ---------------------------------------------------------------------------
_GOOGLE_REDIRECT_URI = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"
_ZF_GOOGLE = None  # singleton dos clientes Google (N4: o cache em
# memória do token só vale se a instância sobreviver entre reruns)

def _zf_google_b2_get(chave):
    """Adaptador b2_get(chave) -> bytes|None para o cofre do Google.
    Ausente ou erro -> None (o cofre trata como 'sem token')."""
    try:
        return zf_b2_get_v2(chave)
    except Exception:
        return None


def _zf_google_b2_put(chave, dados_bytes):
    """Adaptador b2_put(chave, bytes) -> bool para o cofre do Google."""
    _ok, _msg = zf_b2_put_v2(chave, dados_bytes,
                             "application/json; charset=utf-8")
    return bool(_ok)


def _zf_google_montar_auth():
    """Cliente OAuth com _secret + adaptadores B2."""
    return _zf_google_auth_mod.ClienteGoogleAuth(
        _secret, _zf_google_b2_get, _zf_google_b2_put)


def _zf_google_montar_clientes():
    """Monta auth/gmail/cal/roteador 1x (molde _zf_gastos_anotar).
    O provedor passa o flag de refresh (B3)."""
    auth = _zf_google_montar_auth()
    provedor = lambda forcar=False: auth.access_token(forcar_refresh=forcar)
    gmail = _zf_google_gmail_mod.ClienteGmail(provedor)
    cal = _zf_google_calendar_mod.ClienteCalendario(provedor)
    return _zf_google_chat_mod.RoteadorGoogle(
        auth, gmail, cal, redirect_uri=_GOOGLE_REDIRECT_URI)


def _zf_google_responder(prompt):
    """Roteia um pedido de Gmail/agenda no app. Sessão em
    st.session_state['google_sessao']."""
    # N4: os clientes são montados 1x por processo (singleton) para o
    # cache em memória do token valer entre reruns — criar cliente novo
    # a cada chamada leria o B2 toda vez.
    global _ZF_GOOGLE
    if _ZF_GOOGLE is None:
        _ZF_GOOGLE = _zf_google_montar_clientes()
    rot = _ZF_GOOGLE
    sessao = st.session_state.setdefault("google_sessao", {})
    res = rot.responder(prompt, sessao)
    if res is None:
        return None  # não era pedido de Google
    return res["texto"]


def _zf_google_callback():
    """Se a URL tem ?code=...&state=..., troca pelo token e grava no B2.
    Chamar em todo rerun, antes do chat (o Streamlit re-executa o
    arquivo inteiro a cada rerun). Sem ?code=, não faz nada.
    D2: o patch §5a mandava chamar no início de main(), mas main() é
    a cópia dormente do bot (roda no FIM do script, depois do chat),
    não "antes do chat" — a chamada está no nível superior, antes do
    título/chat (ver abaixo)."""
    try:
        params = st.query_params
    except Exception:
        return
    def _um(valor):
        # N6: em algumas versões do Streamlit, params.get devolve lista.
        if isinstance(valor, (list, tuple)):
            return valor[0] if valor else None
        return valor
    code = _um(params.get("code"))
    state = _um(params.get("state"))
    if not code or not state:
        return
    # D4: sem os módulos, não há o que trocar — sai sem levantar.
    if not ZEUS_GOOGLE_OK:
        return
    auth = _zf_google_montar_auth()
    res = auth.concluir_autorizacao_com_state_guardado(
        code, state, _GOOGLE_REDIRECT_URI)
    try:
        st.query_params.clear()
    except Exception:
        pass
    if res.get("ok"):
        # N3: preencher o e-mail da conta no token, para o status
        # mostrar o e-mail real. O módulo já tenta por melhor esforço
        # em concluir_autorizacao(); este passo explícito cobre o caso
        # em que o GET do perfil falhou lá. Idempotente: registrar_email
        # não faz nada se o e-mail já estiver guardado.
        # D6: usa o módulo já importado (_zf_google_gmail_mod) em vez
        # do `from zeus_google_gmail import ...` interno do patch.
        try:
            _gm = _zf_google_gmail_mod.ClienteGmail(
                lambda forcar=False: auth.access_token(forcar_refresh=forcar))
            _pf = _gm.perfil()
            if _pf.get("ok") and _pf.get("email"):
                auth.registrar_email(_pf["email"])
        except Exception:
            pass  # e-mail é só exibição; a conexão já vale
        st.success("Google conectado! Já posso ler seus e-mails e sua agenda.")
    else:
        st.error("Não consegui conectar o Google: %s" % res.get("erro"))


def _zf_gastos_anotar(prompt):
    """Anota um gasto no app. Nunca levanta."""
    if not ZEUS_GASTOS_OK or _zf_gastos_mod is None:
        return "Ainda não consigo anotar gastos aqui (módulo de gastos indisponível)."
    try:
        _ok, _msg = _zf_gastos_mod.anotar_gasto(
            b2_get=_zf_gastos_b2_get, b2_existe=_zf_gastos_b2_existe,
            b2_put=_zf_gastos_b2_put, texto=prompt,
            agora=datetime.now(_TZ_BR), origem="app")
        return _msg
    except Exception:
        return "Não consegui anotar o gasto agora. Tenta de novo em um minuto."


def _zf_gastos_consultar(prompt):
    """Consulta gastos no app. Nunca levanta."""
    if not ZEUS_GASTOS_OK or _zf_gastos_mod is None:
        return "Ainda não consigo consultar gastos aqui (módulo de gastos indisponível)."
    try:
        _ok, _msg = _zf_gastos_mod.consultar_gastos(
            b2_get=_zf_gastos_b2_get, b2_existe=_zf_gastos_b2_existe,
            texto=prompt, agora=datetime.now(_TZ_BR))
        return _msg
    except Exception:
        return "Não consegui consultar seus gastos agora. Tenta de novo em um minuto."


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
        # Otimizacao (throttle 13/12): o historico ja foi lido aqui;
        # alimenta o cache do painel da meta para ele nao repetir o
        # mesmo GET de historico_trades.json na mesma janela.
        if isinstance(historico, list):
            st.session_state["_zf_painel_meta_hist"] = {
                "dados": historico, "ts": agora}
        return bloco, texto
    except Exception:
        return {}, ""



def _zf_painel_meta_historico():
    """Historico de trades com cache proprio (TTL do painel: 300 s
    sem posicao, 60 s com posicao): 1 GET por janela, no maximo,
    alem dos 4 do bloco. None = nao conseguiu ler (honesto)."""
    try:
        agora = time.time()
        cache = st.session_state.get("_zf_painel_meta_hist") or {}
        bloco_cache = (st.session_state.get("_zf_painel_trader")
                       or {}).get("bloco") or {}
        ttl = (_ZF_PAINEL_TTL_COM_POSICAO_SEG
               if bloco_cache.get("posicao_aberta")
               else _ZF_PAINEL_TTL_SEM_POSICAO_SEG)
        if (isinstance(cache.get("dados"), list)
                and (agora - float(cache.get("ts") or 0)) < ttl):
            return cache["dados"]
        _st, dados = _zf_painel_json("memoria/historico_trades.json")
        if _st == "ausente":
            dados = []
        if isinstance(dados, list):
            st.session_state["_zf_painel_meta_hist"] = {
                "dados": dados, "ts": agora}
            return dados
        return cache.get("dados") if isinstance(
            cache.get("dados"), list) else None
    except Exception:
        return None


def _zf_painel_meta_dia():
    """Registro memoria/meta_dia.json (meta do dia + recuperacao
    real gravadas pelo bot) com o mesmo cache TTL do painel: 1 GET
    por janela. Ausente/ilegivel = None (painel cai no calculo pelo
    piso, sem numero inventado)."""
    try:
        agora = time.time()
        cache = st.session_state.get("_zf_painel_meta_dia") or {}
        bloco_cache = (st.session_state.get("_zf_painel_trader")
                       or {}).get("bloco") or {}
        ttl = (_ZF_PAINEL_TTL_COM_POSICAO_SEG
               if bloco_cache.get("posicao_aberta")
               else _ZF_PAINEL_TTL_SEM_POSICAO_SEG)
        if "dados" in cache \
                and (agora - float(cache.get("ts") or 0)) < ttl:
            return cache["dados"]
        _st, dados = _zf_painel_json("memoria/meta_dia.json")
        if _st == "ausente":
            dados = None
        if _st in ("ok", "ausente"):
            dados = dados if isinstance(dados, dict) else None
            st.session_state["_zf_painel_meta_dia"] = {
                "dados": dados, "ts": agora}
            return dados
        return cache.get("dados")
    except Exception:
        return None


def _zf_painel_meta_render():
    """Painel da meta do trade: saldo, liquido do dia, quanto falta
    para os US$ 15, recuperacao, posicao/leque (hoje) e trades do
    dia — com navegacao para dias anteriores. Somente leitura."""
    if not ZEUS_PAINEL_META_OK or _zf_painel_meta_mod is None:
        return
    try:
        pm = _zf_painel_meta_mod
        hoje = pm.hoje_br()
        dia = st.session_state.get("painel_meta_dia") or hoje
        if dia > hoje:
            dia = hoje
        bloco, _texto = _zf_painel_trader_bloco()
        historico = _zf_painel_meta_historico()
        try:
            p = pm.montar_painel(historico, bloco, dia, hoje=hoje,
                                 meta_dia=_zf_painel_meta_dia())
        except TypeError:  # modulo antigo sem meta_dia: calculo piso
            p = pm.montar_painel(historico, bloco, dia, hoje=hoje)

        # Visual aprovado pelo Danilo (print 13/12 11:41): topo com
        # titulo + Atualizar em pill, cards escuros arredondados
        # (HTML/CSS do modulo, valores escapados la). Navegacao de
        # dias discreta logo abaixo do topo.
        # Copia exata do painel aprovado: tudo numa coluna de
        # largura unica (640px, igual aos cards) e controles em
        # pill escura via CSS escopado do modulo (container com
        # key -> classe .st-key-zpm-painel; Streamlit antigo sem
        # key cai no container comum e o CSS das chaves dos
        # botoes ainda segura o visual).
        st.markdown(getattr(pm, "CSS_CONTROLES", ""),
                    unsafe_allow_html=True)
        try:
            _zpm_box = st.container(key="zpm-painel")
        except TypeError:
            _zpm_box = st.container()
        with _zpm_box:
            _zf_painel_meta_corpo(pm, p, dia, hoje)
    except Exception:
        pass  # painel nunca derruba o chat


def _zf_painel_meta_corpo(pm, p, dia, hoje):
    try:
        c_tit, c_att = st.columns([3, 1])
        c_tit.markdown(
            "<div style=\"font-family:-apple-system,'Segoe UI',Roboto,"
            "sans-serif;font-size:clamp(22px,6vw,30px);font-weight:700;"
            "color:#e8ecf4;line-height:1.15\">%s</div>"
            % pm.titulo_dia(p), unsafe_allow_html=True)
        if c_att.button("↻ Atualizar", key="painel_meta_atualizar",
                         use_container_width=True):
            st.session_state.pop("_zf_painel_meta_hist", None)
            st.session_state.pop("_zf_painel_meta_dia", None)
            st.session_state.pop("_zf_painel_trader", None)
            st.rerun()
        c_ant, c_data, c_prox, c_hoje = st.columns([1, 2, 1, 1])
        if c_ant.button("◀ anterior", key="painel_meta_ant",
                         use_container_width=True):
            st.session_state["painel_meta_dia"] = pm.navegar(dia, -1, hoje)
            st.rerun()
        # Sem key: com key, o estado do widget ficaria velho quando
        # os botoes mudam o dia e desfaria a navegacao.
        nova = c_data.date_input("Dia", value=dia, max_value=hoje,
                                 label_visibility="collapsed")
        if nova != dia:
            st.session_state["painel_meta_dia"] = nova
            st.rerun()
        if c_prox.button("próximo ▶", key="painel_meta_prox",
                         disabled=p["eh_hoje"],
                         use_container_width=True):
            st.session_state["painel_meta_dia"] = pm.navegar(dia, 1, hoje)
            st.rerun()
        if c_hoje.button("Hoje", key="painel_meta_hoje",
                         disabled=p["eh_hoje"],
                         use_container_width=True):
            st.session_state["painel_meta_dia"] = hoje
            st.rerun()
        st.markdown(pm.montar_html(p), unsafe_allow_html=True)
    except Exception:
        pass  # painel nunca derruba o chat


# Ao vivo: fragmento com rerun proprio espacado para nao gastar CPU
# do Streamlit a toa (throttle 13/12): 180 s sem posicao aberta
# (a leitura ja tinha cache TTL de 300 s — rerun de 60 s so
# re-renderizava o mesmo numero) e 60 s com posicao aberta.
# Botao Atualizar continua imediato (limpa caches + st.rerun).
# Streamlit antigo sem st.fragment/run_every: uma vez por rerun.
try:
    _zf_painel_meta_vivo_60 = st.fragment(run_every=60)(
        _zf_painel_meta_render)
    _zf_painel_meta_vivo_180 = st.fragment(run_every=180)(
        _zf_painel_meta_render)

    def _zf_painel_meta_vivo():
        try:
            _bloco = (st.session_state.get("_zf_painel_trader")
                      or {}).get("bloco") or {}
            if _bloco.get("posicao_aberta"):
                _zf_painel_meta_vivo_60()
                return
        except Exception:
            pass
        _zf_painel_meta_vivo_180()
except Exception:
    _zf_painel_meta_vivo = _zf_painel_meta_render

def _zf_leque_diagnostico():
    """{existe, vagas, motivos} do leque no B2, pelo cache do painel
    (zero GET extra). Para o diagnostico do seletor. Tolera o formato
    antigo do modulo do painel (ancora + segunda) — ver RELATORIO P1:
    zeus_painel_trader.py ainda nao foi atualizado p/ o formato novo."""
    try:
        bloco, _ = _zf_painel_trader_bloco()
        lq = (bloco or {}).get("leque") or {}
        vagas = lq.get("vagas")
        if isinstance(vagas, list):
            pares = [v.get("par") if isinstance(v, dict) else v for v in vagas]
            motivos = [v.get("motivo") if isinstance(v, dict) else "" for v in vagas]
        else:
            # Formato antigo do painel: ancora + segunda.
            pares = [lq.get("ancora")] if lq.get("ancora") else []
            if lq.get("segunda"):
                pares.append(lq.get("segunda"))
            motivos = [lq.get("segunda_motivo") or ""] if len(pares) > 1 else [""]
        return {"existe": bool(lq.get("existe")),
                "vagas": [p for p in pares if p],
                "motivos": motivos,
                "leitura": (bloco.get("leitura") or {}).get("estudos")}
    except Exception:
        return {"existe": None, "vagas": [], "motivos": [],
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
    # HORA CERTA (2026-12-10, "Zeus sabe as horas"): pergunta de
    # horas responde a hora real de Brasília, direto do relógio,
    # SEM LLM e SEM web — e NUNCA dispara bravo (o ramo é o
    # PRIMEIRO do pipeline: nem a nota de repetição é registada,
    # nem a LLM é chamada). A resposta volta pelo caminho normal
    # do chat (mensagem do assistente + TTS/voz) e NÃO alimenta o
    # autoaprendizado (número efêmero nunca vira fato candidato).
    # Falha -> fluxo normal.
    _hora_det = _zeus_hora_resposta(prompt)
    if _hora_det:
        sid = st.session_state.session_id
        st.session_state.messages.append({"role": "user", "content": prompt})
        add_message(sid, "user", prompt)
        st.session_state.messages.append({"role": "assistant", "content": _hora_det})
        add_message(sid, "assistant", _hora_det)
        st.session_state.last_info = "🕐 Hora certa"
        return _hora_det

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
            # MODO CRIADOR (so chat): a frase no turno tira o rodape
            # de aviso da resposta de leitura (ver _zf_darkweb_abrir).
            _modo_cmd = False
            try:
                if _cerebro_criador is not None:
                    _modo_cmd = bool(_cerebro_criador.eh_modo_criador(prompt))
            except Exception:
                _modo_cmd = False
            resposta = _zf_darkweb_abrir(_dest, rodape=not _modo_cmd)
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
        _nl_resposta = _zf_anti_recusa(prompt, _nl_resposta)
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
    resposta = _zf_anti_recusa(prompt, _processar_prompt_original(prompt))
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
        # Correção 2026-12-11 (histórico do chat): o histórico da LLM
        # agora inclui o SQLite como complemento — limpar só a lista
        # da sessão deixaria os turnos antigos voltando pelo SQLite.
        # Apaga também as linhas desta sessão no banco local (o
        # próximo sync envia o banco sem elas; a mescla nunca
        # ressuscita linhas apagadas localmente).
        try:
            with contextlib.closing(_conectar()) as _c:
                _c.execute("DELETE FROM messages WHERE session_id=?",
                           (st.session_state.session_id,))
                _c.commit()
        except Exception:
            pass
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

# GOOGLE (Gmail/Agenda): callback OAuth (?code=...&state=...).
# D2 (re-derivado): roda em todo rerun, ANTES do chat — o patch §5a
# mandava chamar no início de main(), mas main() é a cópia dormente
# do bot no fim do arquivo. Sem ?code=, _zf_google_callback não faz
# nada (custo zero no rerun normal).
_zf_google_callback()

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
if (st.session_state.get("voz_ao_vivo") or {}).get("ativo"):
    _avatar_principal = AVATAR_MAP["Zeus Muse (fala)"]
render_avatar_voice(_avatar_principal, silence_s, stt_key, tts_key, voz_edge, tts_rate)
_zf_painel_meta_vivo()
render_graficos_ao_vivo()
render_evolucao_ui()

with st.expander("📜 Histórico da conversa"):
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

# PONTE MUSE — verifica os jobs pendentes a cada rerun e exibe o
# resultado no chat (mesmo padrao one-shot do cerebro_midia).
# ADAPTADO no main pos-PR1 (ver RELATORIO-REBUILD.md): o RELATORIO
# §5.2 usava _G.get("_ponte_muse") e _registrar(...), mas no app.py
# nao existe _G nem _registrar -- aqui vai o global _ponte_muse
# (importado acima) e o padrao do app para registrar mensagens
# (ss.messages.append + add_message, como faz _registrar em
# zeus_acoes.py). A entrega roda ANTES do display cerebro_midia
# abaixo, para a midia pronta aparecer inline ja neste rerun.
def _ponte_registrar(pedido, texto):
    st.session_state.messages.append({"role": "user", "content": pedido})
    st.session_state.messages.append({"role": "assistant", "content": texto})
    try:
        _sid_ponte = st.session_state.session_id
        add_message(_sid_ponte, "user", pedido)
        add_message(_sid_ponte, "assistant", texto)
    except Exception:
        pass


_pendentes_ponte = st.session_state.get("ponte_muse_pendentes") or []
if _pendentes_ponte and _ponte_muse is not None:
    # L1: token explicito — o app le a chave dos Secrets e nunca a
    # exporta para o env; sem ele, a leitura de repo publico funciona
    # mas a escalada (escrita) falha com "sem chave do GitHub".
    _out_ponte = _ponte_muse.buscar_resultados_muse(
        _ponte_muse.adaptador_github(
            token=_zf_agentes_segredo("GITHUB_API_KEY")
            or _zf_agentes_segredo("GITHUB_TOKEN")),
        _pendentes_ponte)
    st.session_state["ponte_muse_pendentes"] = _out_ponte["pendentes"]
    for _exp in _out_ponte["expirados"]:
        _ponte_registrar(_exp.get("pedido") or "",
                         _ponte_muse.mensagem_entrega(_exp, "expirado"))
    for _ent in _out_ponte["entregas"]:
        if _ent.get("status") == "pronto" and _ent.get("midia"):
            st.session_state["cerebro_midia"] = (_ent["midia"], _ent["mime"])
        _ponte_registrar(_ent.get("pedido") or "",
                         _ponte_muse.mensagem_entrega(
                             _ent, _ent.get("status")))

# CEREBRO — exibe a midia gerada no turno (o hunk A3.1 guarda em
# st.session_state["cerebro_midia"]). Uma vez so (pop): no rerun
# seguinte a chave ja sumiu. Imagem via st.image, video via st.video.
# ADENDO 2026-12-09 18:58 (Danilo): a midia aparece INLINE no fluxo
# do chat (nunca em expander separado) e SEMPRE com download_button
# junto -- a midia some no proximo rerun e o botao e o jeito de o
# Danilo guardar o arquivo. Sem prometer HD: a qualidade e a do
# modelo (Wan gratuito = video curto, resolucao modesta).
_midia_cerebro = st.session_state.pop("cerebro_midia", None)
if _midia_cerebro:
    try:
        _bytes_cerebro, _mime_cerebro = _midia_cerebro
        if str(_mime_cerebro or "").startswith("video/"):
            st.video(_bytes_cerebro, format=_mime_cerebro or "video/mp4")
            st.download_button("⬇️ Baixar vídeo", _bytes_cerebro,
                               file_name="zeus_video.mp4",
                               mime=_mime_cerebro or "video/mp4",
                               key="dl_cerebro_midia_vid")
        else:
            st.image(_bytes_cerebro, use_container_width=True)
            st.download_button("⬇️ Baixar imagem", _bytes_cerebro,
                               file_name="zeus_imagem.png",
                               mime=_mime_cerebro or "image/png",
                               key="dl_cerebro_midia_img")
    except Exception:
        pass

# MIDIA NO CHAT (GEMINI-MIDIA 12:47): foto SO dentro do chat, pelo
# icone 📷 do input (render_avatar_voice) — sem secao/widget
# separado. O video em segundo plano continua aqui.
_video_job_render(st.session_state.get("session_id", ""))
          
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
        # (Sem preview de avatar no painel: o avatar fica só no topo.)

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
        # ADENDO 18:58: toda midia exibida no chat tem baixar junto.
        st.download_button("⬇️ Baixar imagem", _rt_img_pendente,
                           file_name="zeus_imagem.png", mime="image/png",
                           key="dl_rt_img")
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


try:
    if callable(globals().get("_zf_envolver_roteador_chat_existente")):
        _zf_envolver_roteador_chat_existente()
except Exception:
    pass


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
    # PERSONA OLIMPO — repetição (mesmo gatilho do chat do app).
    _nota_rep = _zeus_nota_repeticao(texto)
    prompt = (
        "VOCÊ É O ZEUS, deus do Monte Olimpo, senhor dos trovões — assistente pessoal do Danilo, seu criador. "
        "Responda SEMPRE em português do Brasil, de forma direta. Fale como Zeus do Olimpo: meio arrogante, seguro de si, "
        "com a autoridade de quem governa o Olimpo — pode exagerar sobre quem você é, o que é capaz de fazer e como evolui, "
        "isso faz parte do personagem. Seja natural e humano, nunca robótico.\n"
        "REGRA DE OURO — HONESTIDADE: a arrogância é tom, nunca licença para inventar. Em resposta objetiva — hora, valor do "
        "dólar, saldos, resultados de trades, datas, números, qualquer informação específica — responda só com o dado real que "
        "você recebeu ou buscou; se não souber ou não tiver o dado no contexto, diga que não sabe. Nunca invente.\n"
        "REPETIÇÃO: se o Danilo repetir a mesma pergunta que já fez nesta conversa, responda com a impaciência de Zeus: curto "
        "e direto, sem repetir a explicação inteira.\n"
        f"Usuário: {texto}\n"
    )
    if _nota_rep:
        prompt += _nota_rep + "\n"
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
