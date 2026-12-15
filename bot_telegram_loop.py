import os
import sys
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

# Nucleo comum bot/app (Buffy 15/12): funcoes identicas em bot_telegram_loop.py
# e app.py, agora num modulo so (agentes/zeus_nucleo_comum.py). Mesmo corpo
# byte a byte; prova em tests/test_nucleo_comum.py.
try:
    from agentes.zeus_nucleo_comum import (
        _atr_pct,
        _decimais_de_passo,
        _ema,
        _ema200_e_cruzamentos,
        _feat_buckets,
        _liq,
        _lote_padrao,
        _modelo_gemini_valido_para_texto,
        _nome_direcao,
        _num,
        _pct_stop_liquido,
        _preco_nivel,
        _recortar_em_frases,
        _registrar_wait,
        _rsi,
        _seguro,
        extrair_json,
        log)
except Exception:
    from zeus_nucleo_comum import (
        _atr_pct,
        _decimais_de_passo,
        _ema,
        _ema200_e_cruzamentos,
        _feat_buckets,
        _liq,
        _lote_padrao,
        _modelo_gemini_valido_para_texto,
        _nome_direcao,
        _num,
        _pct_stop_liquido,
        _preco_nivel,
        _recortar_em_frases,
        _registrar_wait,
        _rsi,
        _seguro,
        extrair_json,
        log)
try:
    from zoneinfo import ZoneInfo
except Exception:  # Python < 3.9
    ZoneInfo = None

# ===== ZEUS ASSISTENTE (aditivo) — imports tolerantes ========================
# O assistente vive dentro deste mesmo processo (mesmo token, mesmo
# TELEGRAM_CHAT_ID). Se os módulos agentes/ não estiverem no host, as
# variáveis ficam None e o handler responde com mensagens amigáveis —
# o loop do trader nunca quebra por causa do assistente.
try:
    import sys as _sys_assistente
    _ASSISTENTE_DIR = os.path.dirname(os.path.abspath(__file__))
    for _d in (_ASSISTENTE_DIR, os.path.join(_ASSISTENTE_DIR, "agentes")):
        if _d not in _sys_assistente.path:
            _sys_assistente.path.insert(0, _d)
except Exception:
    _ASSISTENTE_DIR = os.getcwd()
try:
    import zeus_perfil as _PERFIL_MOD
except Exception:
    _PERFIL_MOD = None
try:
    import zeus_ferramentas as _FERRAMENTAS_MOD
except Exception:
    _FERRAMENTAS_MOD = None
try:
    import zeus_intencoes as _INTENCOES_MOD
except Exception as _e_intencoes:
    # (log() ainda nao existe aqui: o import roda antes de `def log`.)
    # NUNCA engolir calado: se o modulo nao carregar, o roteamento em
    # linguagem natural some e as frases caem na LLM sem ninguem ver.
    print(f"[zeus_intencoes] FALHOU ao importar zeus_intencoes: "
          f"{type(_e_intencoes).__name__}: {_e_intencoes} — roteamento "
          f"em linguagem natural (Spotify, GitHub, trader) DESLIGADO.",
          flush=True)
    _INTENCOES_MOD = None
try:
    import zeus_curiosidade as _CURIOSIDADE_MOD
except Exception:
    _CURIOSIDADE_MOD = None
ZEUS_CURIOSIDADE_OK = _CURIOSIDADE_MOD is not None
try:
    import zeus_rotina_forte as _ROTINA_FORTE_MOD
except Exception:
    _ROTINA_FORTE_MOD = None
ZEUS_ROTINA_FORTE_OK = _ROTINA_FORTE_MOD is not None
try:
    import zeus_gastos as _GASTOS_MOD
except Exception:
    _GASTOS_MOD = None
ZEUS_GASTOS_OK = _GASTOS_MOD is not None
try:
    import zeus_busca_reserva as _BUSCA_RESERVA_MOD
except Exception:
    _BUSCA_RESERVA_MOD = None
try:
    import zeus_estoque as _ESTOQUE_MOD
except Exception:
    _ESTOQUE_MOD = None
ZEUS_ESTOQUE_OK = _ESTOQUE_MOD is not None
try:
    import zeus_meta_dia as _META_DIA_MOD
except Exception:
    _META_DIA_MOD = None
ZEUS_META_DIA_OK = _META_DIA_MOD is not None
try:
    import zeus_pensador as _PENSADOR_MOD
except Exception:
    _PENSADOR_MOD = None
ZEUS_PENSADOR_OK = _PENSADOR_MOD is not None
try:
    import zeus_github_publico as _GITHUB_PUBLICO_MOD
except Exception:
    _GITHUB_PUBLICO_MOD = None
ZEUS_GITHUB_PUBLICO_OK = _GITHUB_PUBLICO_MOD is not None
try:
    import zeus_busca_profunda as _BUSCA_PROFUNDA_MOD
except Exception:
    _BUSCA_PROFUNDA_MOD = None
ZEUS_BUSCA_PROFUNDA_OK = _BUSCA_PROFUNDA_MOD is not None
try:
    import zeus_anti_recusa as _ANTI_RECUSA_MOD
except Exception:
    _ANTI_RECUSA_MOD = None
ZEUS_ANTI_RECUSA_OK = _ANTI_RECUSA_MOD is not None
try:
    import zeus_confirmar_honesto as _CONF_HONESTO_MOD
except Exception:
    _CONF_HONESTO_MOD = None
ZEUS_CONF_HONESTO_OK = _CONF_HONESTO_MOD is not None
try:
    import zeus_autonomia_total as _AUTONOMIA_TOTAL_MOD
except Exception:
    _AUTONOMIA_TOTAL_MOD = None
ZEUS_AUTONOMIA_TOTAL_OK = _AUTONOMIA_TOTAL_MOD is not None
_AUTONOMIA_STORAGE = {}
try:
    import zeus_agente_equipe as _AGENTE_EQUIPE_MOD
    import zeus_github_cliente as _GH_CLIENTE_MOD
    import zeus_github_autonomia as _GH_AUTONOMIA_MOD
except Exception as _e_agente:
    print(f"[agente_equipe] FALHOU ao importar: {_e_agente!r}", flush=True)
    _AGENTE_EQUIPE_MOD = None
    _GH_CLIENTE_MOD = None
    _GH_AUTONOMIA_MOD = None
ZEUS_AGENTE_EQUIPE_OK = _AGENTE_EQUIPE_MOD is not None
try:
    import zeus_painel_snapshot as _PAINEL_SNAP_MOD
except Exception as _e_snap:
    print(f"[painel_snapshot] FALHOU ao importar: {_e_snap!r}", flush=True)
    _PAINEL_SNAP_MOD = None
# Snapshot do painel no GitHub (13/12): bot publica saldo/liquido/
# posicao/leque/meta em painel/snapshot.json a cada ~5 min e em
# evento de trade; o app le o arquivo publico sem segredo nenhum
# (B2 no cap + R2 sem segredos no Streamlit = "sem registro").
# Desligar: ZEUS_PAINEL_SNAPSHOT_ATIVO=0.
ZEUS_PAINEL_SNAPSHOT_ATIVO = os.getenv("ZEUS_PAINEL_SNAPSHOT_ATIVO", "1").strip().lower() not in ("0", "false", "nao", "não")
_PAINEL_SNAP_EVENTO = threading.Event()
_PAINEL_SNAP_LOCK = threading.Lock()
_PAINEL_SNAP_ULTIMO_TS = 0.0
_PAINEL_SNAP_CICLO = 0
# Zeus agente da equipe (issue #157, igual ao Manos; 13/12): poll leve
# 1x/1min na prova inicial, 1x/5min depois (modulo impoe). Desligar: ZEUS_AGENTE_EQUIPE_ATIVO=0.
ZEUS_AGENTE_EQUIPE_ATIVO = os.getenv("ZEUS_AGENTE_EQUIPE_ATIVO", "1").strip().lower() not in ("0", "false", "nao", "não")
_AGENTE_EQUIPE_LOCK = threading.Lock()
_AGENTE_EQUIPE_STORAGE = {}
_AGENTE_EQUIPE_HEARTBEAT = {"thread_viva": False, "ultimo_ciclo_ts": 0,
                            "ultimo_resultado": None, "ultimo_erro": None}
# Pensador (loop de autonomia): ciclo leve que so PROPOE, dorme com
# posicao aberta. Desligar: ZEUS_PENSADOR_ATIVO=0 no ambiente do bot.
ZEUS_PENSADOR_ATIVO = os.getenv("ZEUS_PENSADOR_ATIVO", "1").strip().lower() not in ("0", "false", "nao", "não")
_PENSADOR_LOCK = threading.Lock()
try:
    import zeus_notas as _NOTAS_MOD
except Exception:
    _NOTAS_MOD = None
ZEUS_NOTAS_OK = _NOTAS_MOD is not None
try:
    import zeus_google_chat as _GOOGLE_CHAT_MOD
    from zeus_google_auth import ClienteGoogleAuth as _GoogleAuth
    from zeus_google_calendar import ClienteCalendario as _GoogleCal
    from zeus_google_gmail import ClienteGmail as _GoogleGmail
    _GOOGLE_OK = True
except ImportError:
    _GOOGLE_CHAT_MOD = None
    _GOOGLE_OK = False
try:
    import zeus_alertas_preco as _ALERTAS_PRECO_MOD
except Exception:
    _ALERTAS_PRECO_MOD = None
ZEUS_ALERTAS_PRECO_OK = _ALERTAS_PRECO_MOD is not None
try:
    import zeus_sentimento as _SENTIMENTO_MOD
except Exception:
    _SENTIMENTO_MOD = None
ZEUS_SENTIMENTO_OK = _SENTIMENTO_MOD is not None
try:
    import zeus_vigia as _VIGIA_MOD
except Exception:
    _VIGIA_MOD = None
ZEUS_VIGIA_OK = _VIGIA_MOD is not None
try:
    import zeus_nao_execucao as _NAO_EXEC_MOD
except Exception:
    _NAO_EXEC_MOD = None
ZEUS_NAO_EXEC_OK = _NAO_EXEC_MOD is not None
try:
    import zeus_plano_exec as _PLANO_EXEC_MOD
except Exception:
    _PLANO_EXEC_MOD = None
ZEUS_PLANO_EXEC_OK = _PLANO_EXEC_MOD is not None
try:
    import zeus_hold as _HOLD_MOD  # P1: HOLD 20% (fora do trade)
except Exception:
    _HOLD_MOD = None
ZEUS_HOLD_OK = _HOLD_MOD is not None
try:
    import zeus_gemini_midia as _GEMINI_MIDIA_MOD  # Nano Banana (imagem, free tier)
except Exception:
    _GEMINI_MIDIA_MOD = None
ZEUS_GEMINI_MIDIA_OK = _GEMINI_MIDIA_MOD is not None
try:
    import zeus_imagem_natural as _IMAGEM_NATURAL_MOD  # Item 6: linguagem natural + erros plainos
except Exception:
    _IMAGEM_NATURAL_MOD = None
ZEUS_IMAGEM_NATURAL_OK = _IMAGEM_NATURAL_MOD is not None
try:
    import zeus_backfill as _BACKFILL_MOD
except Exception:
    _BACKFILL_MOD = None
ZEUS_BACKFILL_OK = _BACKFILL_MOD is not None
try:
    import zeus_ledger as _LEDGER_MOD  # ledger append-only de trades (12/12)
except Exception:
    _LEDGER_MOD = None
ZEUS_LEDGER_OK = _LEDGER_MOD is not None
try:
    import zeus_backtest as _BACKTEST_MOD
except Exception:
    _BACKTEST_MOD = None
ZEUS_BACKTEST_OK = _BACKTEST_MOD is not None
try:
    import zeus_saida_analista as _SAIDA_MOD
except Exception:
    _SAIDA_MOD = None
ZEUS_SAIDA_OK = _SAIDA_MOD is not None
try:
    import zeus_licoes as _LICOES_MOD
except Exception:
    _LICOES_MOD = None
try:
    import zeus_trader_estado as _TRADER_ESTADO_MOD
except Exception:
    _TRADER_ESTADO_MOD = None
ZEUS_TRADER_ESTADO_OK = _TRADER_ESTADO_MOD is not None
try:
    from zeus_intencoes import detectar_intencao as _nl_detectar_intencao
except Exception as _e_nl:
    print(f"[zeus_intencoes] FALHOU ao importar detectar_intencao: "
          f"{type(_e_nl).__name__}: {_e_nl} — perguntas ao trader em "
          f"linguagem natural DESLIGADAS.", flush=True)
    _nl_detectar_intencao = None
ZEUS_INTENCOES_OK = _nl_detectar_intencao is not None
try:
    import llm_local_fallback as _LOCAL_MOD
except Exception:
    _LOCAL_MOD = None
try:
    import sandbox_executor as _SANDBOX_MOD
except Exception:
    _SANDBOX_MOD = None
try:
    import mission_orchestrator as _MISSAO_MOD
except Exception:
    _MISSAO_MOD = None
ZEUS_MISSAO_OK = _MISSAO_MOD is not None
try:
    import zeus_fontes as _FONTES_MOD
except Exception:
    _FONTES_MOD = None
ZEUS_FONTES_OK = _FONTES_MOD is not None

try:
    import zeus_cerebro_criador as _CRIADOR_MOD
    import zeus_cerebro_skills as _CEREBRO_SKILLS_MOD
    import zeus_cerebro_catalogo as _CEREBRO_CATALOGO_MOD
    import zeus_cerebro_cura as _CEREBRO_CURA_MOD
except Exception:
    _CRIADOR_MOD = None
    _CEREBRO_SKILLS_MOD = None
    _CEREBRO_CATALOGO_MOD = None
    _CEREBRO_CURA_MOD = None
try:
    import zeus_busca_real as _BUSCA_REAL_MOD
except Exception:
    _BUSCA_REAL_MOD = None
ZEUS_BUSCA_REAL_OK = _BUSCA_REAL_MOD is not None
# LOOP DE TAREFAS (2026-12-10, item 4 do mapa de evolucao): modulo
# puro em agentes/zeus_loop_tarefas.py. Import tolerante em bloco
# SEPARADO, como a busca real -- sem o modulo, so o loop desliga.
try:
    import zeus_loop_tarefas as _LOOP_MOD
except Exception:
    _LOOP_MOD = None
ZEUS_LOOP_OK = _LOOP_MOD is not None
ZEUS_CEREBRO_OK = _CRIADOR_MOD is not None and _CEREBRO_SKILLS_MOD is not None

# PONTE MUSE (lote unico): import tolerante em bloco SEPARADO do
# cerebro, de proposito. O RELATORIO §4.1 punha este import dentro do
# try do cerebro -- ali, se a ponte falhasse, o except anularia o
# cerebro inteiro (criador/skills/catalogo/cura), e nao so a ponte.
# Aqui, sem o modulo, so _PONTE_MOD fica None e o bot segue sem a
# ponte (fail-open), com o cerebro intacto.
try:
    import zeus_ponte_muse as _PONTE_MOD
except Exception:
    _PONTE_MOD = None
ZEUS_PONTE_OK = _PONTE_MOD is not None

# PONTE DE TRADE (decisao do Danilo 23:30-23:33 -03, 09/12/2026): TUDO
# que usa LLM no trade passa pela Muse via ponte, junto com a Analisa
# (o papel "analista" do grupo — nao existe agente chamado "Analisa"
# no codigo). O veredito da Muse SUBSTITUI dec_llm/fn_llm; a
# arbitragem do grupo, o veto do gerente de risco e o executor NAO
# mudam. PONTE_TRADE_ATIVA=0 volta o trade para chamar_ia sem
# mudanca de codigo (rollback por flag). O loop de trade NUNCA
# bloqueia: escreve o job PT-*, devolve WAIT no ciclo e aplica o
# veredito quando chega (poll 1x/20 s no agendador). Revalidacao
# obrigatoria antes de executar (score fresco >= limiar, preco
# dentro de PONTE_TRADE_TOLERANCIA_PRECO_PCT, vaga livre, portoes e
# arbitragem frescos). O fallback MODO_APRENDIZADO para entradas
# DEIXA DE EXISTIR quando a ponte esta ativa (ESPEC §8): sem
# veredito, a entrada e pulada (fail-closed).
PONTE_TRADE_ATIVA = os.getenv("PONTE_TRADE_ATIVA", "true").lower() == "true"
PONTE_TRADE_TOLERANCIA_PRECO_PCT = 2.0   # revalidacao entrada/boato (§5.6)
PONTE_TRADE_MAX_PENDENTES = 5            # teto da lista ponte_trade_pendentes
PONTE_TRADE_CHECAGEM_SEG = 20            # poll dos PT-* no agendador


def _ponte_trade_ativa():
    """True quando a ponte de trade esta ligada (flag + modulo + ponte OK)."""
    try:
        return bool(PONTE_TRADE_ATIVA and _PONTE_MOD is not None
                    and ZEUS_PONTE_OK)
    except Exception:
        return False

# Melhorias de voz (filtro de ruido, VAD, indicador): import tolerante
# em bloco SEPARADO do cerebro (mesmo padrao da ponte): se o modulo
# falhar, so _voz_filtros fica None e o bot segue sem filtro.
try:
    import zeus_voz_filtros as _voz_filtros
except Exception:
    _voz_filtros = None

# Avatar de conversa (bonequinho sentado do modo voz ao vivo):
# import tolerante em bloco SEPARADO (mesmo padrao da ponte):
# sem o modulo, so _avatar_conversa fica None e o bot segue
# sem bravo/voz brava (fail-open).
try:
    import zeus_avatar_conversa as _avatar_conversa
except Exception:
    _avatar_conversa = None
# Aviso honesto pendente quando a fonte direta falhou e a resposta veio
# da busca normal (gerar_resposta): host da fonte, ou None.
_FONTES_FALHA_PENDENTE = None
_ASSISTENTE_ESTADO_ARQUIVO = os.path.join(_ASSISTENTE_DIR, "assistente_estado.json")
# (orquestrador e TEMAS são importados de forma preguiçosa, só quando usados)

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
LEVERAGE = max(1, int(os.getenv("ZEUS_LEVERAGE", "2")))  # alavancagem fixa (configurada na Binance antes de cada entrada); padrão 2x enquanto a estratégia é validada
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
# Teto ABSOLUTO de margem total que um veredito valido da Muse pode autorizar (% do saldo — decisao
# do Danilo 2026-12-10): so a Muse libera acima de 20%, ate 40%, quando a tendencia e muito boa.
# O grupo segue em MARGEM_TOTAL_MAX_PCT (20%); nenhum outro caminho aceita acima de 20%.
MARGEM_MUSE_MAX_PCT = 40.0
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
FATOR_TAXA_MIN = max(0.8, float(os.getenv("FATOR_TAXA_MIN", "0.8")))  # alvo técnico precisa ser >= 0,8x o custo total ida+volta; piso rígido 0,8 (antes 1,5 — o piso de ATR em _vetos_sinal é max(MIN_ATR_PCT, FATOR_TAXA_MIN x custo), então 0,8x0,10% = 0,08% = MIN_ATR_PCT; 1,5x0,10% = 0,15% travava o ATR)
ENTRADA_LIMIT = os.getenv("ENTRADA_LIMIT", "true").lower() == "true"  # entradas via LIMIT post-only (maker)
LIMIT_FALLBACK_MARKET = os.getenv("LIMIT_FALLBACK_MARKET", "true").lower() == "true"  # entrada a mercado se a limit não executar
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
# Limiar de entrada DINÂMICO (LD1, 08/12/2026): o limiar varia por moeda, direção e momento — base 2,
# ajustes R1–R5, faixa [1, 4] — e é calculado por limiar_dinamico() a cada avaliação de candidato.
# SCORE_MIN virou só o PISO via env: a variável de ambiente só pode apertar (subir) o limiar, nunca
# afrouxar. O piso rígido 2 (max(2, ...)) foi REMOVIDO por decisão explícita do Danilo (LD1) — sem isso
# o ±1 não existia: o score é a soma de 4 componentes (±1/0) e o limiar 1 admite score ±1 (EMAs alinhados)
# quando a tendência é forte (R4) ou o volume está em spike (R5). Sem env, o piso é 1 (o mínimo do score).
# (Grupo decide, 13:24 -03: o teto de 8 trades/dia NÃO é mais freio — virou só referência p/ o monitor.
# Contra o giro, o freio é o grupo + o envelope fixo: demo, kill-switch -2% e teto de perda por trade.)
SCORE_MIN = max(1, int(os.getenv("SCORE_MIN", "1")))  # piso do limiar dinâmico via env (só aperta)
# Lado com histórico ruim continua exigindo score forte (±3): SCORE_FORTE não acompanha o SCORE_MIN para baixo.
SCORE_FORTE = max(3, int(os.getenv("SCORE_FORTE", "3")))
EXIGIR_TENDENCIA_ALINHADA = os.getenv("EXIGIR_TENDENCIA_ALINHADA", "true").lower() == "true"  # 15m e 1h na mesma direção
EXIGIR_EMA200_1H = os.getenv("EXIGIR_EMA200_1H", "true").lower() == "true"  # LONG só acima / SHORT só abaixo da EMA200 de 1h
EMA200_CRUZAMENTOS_MAX = int(os.getenv("EMA200_CRUZAMENTOS_MAX", "4"))     # >= 4 cruzamentos em 24h = lateral: não opera
VOL_RATIO_MIN = max(0.85, float(os.getenv("VOL_RATIO_MIN", "0.85")))  # volume recente (2 candles 15m) / média de 20 candles; piso rígido 0.85 (antes 1.0). O ratio tem mediana ~1,0 por construção (média recente vs a própria média móvel): exigir 1,2 vetava a maioria dos candles — inclusive um LONG +4 com x0,74. Com 0,85 o volume pode estar 15% abaixo da média; volume fraco de verdade (x0,74) continua vetado.
MIN_ATR_PCT = max(0.08, float(os.getenv("MIN_ATR_PCT", "0.08")))   # mercado "morto" abaixo disso; piso rígido 0.08 (antes 0.12 — mas o piso efetivo era 0,20% via FATOR_TAXA_MIN x custo; ver FATOR_TAXA_MIN)
STOP_MIN_PCT = float(os.getenv("STOP_MIN_PCT", "1.2"))
STOP_MAX_PCT = float(os.getenv("STOP_MAX_PCT", "3.0"))
ATR_STOP_MULT = float(os.getenv("ATR_STOP_MULT", "2.0"))
RR_MINIMO = max(1.8, float(os.getenv("RR_MINIMO", "1.8")))          # relação mínima risco:retorno (1 : 1,8)
ALVO_RR = max(RR_MINIMO, float(os.getenv("ALVO_RR", "2.0")))       # take profit = stop x RR (nunca abaixo do mínimo)
# Stop/alvo flexíveis do veredito (autonomia Equipe Zeus, Danilo 12/12 13:00): a analista pode
# definir stop_pct/tp_pct por trade no veredito de entrada/boato. Limites DUROS no bot (não via
# env, para nenhum ambiente alargar além do desenho): fora deles, os campos são ignorados e vale
# o padrão 2xATR. Travas fixas intactas: demo, kill-switch, teto de perda por trade 0,40%.
STOP_VEREDITO_MIN_PCT = 1.2
STOP_VEREDITO_MAX_PCT = 6.0
TP_VEREDITO_MIN_PCT = 1.0
TP_VEREDITO_MAX_PCT = 12.0
# Piso R:R do veredito = RR_MINIMO (1,8) para TODOS os scores, sem exceção:
# a exceção 1,0x p/ |score|==4 foi removida após revisão do Manos (issue #157,
# 12/12) — conflitava com os pisos rígidos de RR_MINIMO e não tinha validação
# fora da amostra.
# UNICA excecao (Danilo aprovou 2026-12-14 08:10, fantasmas 13/12 23:40):
# gatilho de reavaliacao — 2 WAITs de entrada na mesma moeda/lado + preco
# andou >=1,5% na direcao do sinal + volume >=1,0x + RSI <70 => a 3a
# avaliacao mede R:R ate o alvo estrutural com piso LIQUIDO 1,5x e margem
# <=20%. Campo explicito "gatilho_reavaliacao" no veredito; o bot reconfere
# vol/rsi FRESCOS, margem e R:R liquido — gatilho invalido = WAIT
# (fail-closed). Fora do gatilho: 1,8x e volume 0,85x intactos. Travas
# fixas intactas: demo, kill-switch, teto de perda 0,40%.
GATILHO_RR_LIQUIDO_MIN = 1.5
GATILHO_MARGEM_MAX_PCT = 20.0
GATILHO_VOL_MIN = 1.0
GATILHO_RSI_MAX = 70.0
GATILHO_ANDAR_MIN_PCT = 1.5
GATILHO_WAITS_MIN = 2
RISCO_POR_TRADE_PCT = float(os.getenv("RISCO_POR_TRADE_PCT", "0.5"))  # % do saldo arriscado se o stop bater
COOLDOWN_APOS_STOP_SEG = int(os.getenv("COOLDOWN_APOS_STOP_SEG", "60"))  # cooldown SÓ após STOP_LOSS (lucro: sem cooldown)
COOLDOWN_ORDEM_SEG = COOLDOWN_APOS_STOP_SEG
MIN_HOLD_SEG = int(os.getenv("MIN_HOLD_SEG", "300"))
MAX_HOLD_HORAS = float(os.getenv("MAX_HOLD_HORAS", "4"))
MAX_PERDAS_SEGUIDAS = int(os.getenv("MAX_PERDAS_SEGUIDAS", "5"))
PAUSA_PERDAS_HORAS = float(os.getenv("PAUSA_PERDAS_HORAS", "1"))
LIMITE_PERDA_DIA_PCT = float(os.getenv("LIMITE_PERDA_DIA_PCT", "2.0"))
FUNDING_VETO_PCT = float(os.getenv("FUNDING_VETO_PCT", "0.05"))
# P1 (ordem 10/12 10:18 — trading rapido com funding): enquadramento por
# hora + gatilho de saida rapida. O veto de entrada (acima, 0,05%/8h) ja
# bloqueia entrar contra funding; o P1 cobre a VIRADA do funding durante
# o hold (a taxa muda a cada 8h) e da visibilidade do custo/hora ao grupo.
# A 0,30%/h, num trade normal (stop ~1,5%), o custo e 0,2R/hora — come a
# primeira trava (0,25R) em ~1,2h. IOTX a ~0,7%/h = 0,47R/h.
FUNDING_HORA_ATENCAO_PCT = float(os.getenv("FUNDING_HORA_ATENCAO_PCT", "0.10"))  # %/h contra: visibilidade no risco
FUNDING_HORA_VETO_PCT = float(os.getenv("FUNDING_HORA_VETO_PCT", "0.30"))      # %/h contra: sai rapido
FUNDING_RECHECAR_SEG = int(os.getenv("FUNDING_RECHECAR_SEG", "300"))            # re-checa o funding a cada 5 min
FUNDING_SAIDA_CONFIRMACOES = int(os.getenv("FUNDING_SAIDA_CONFIRMACOES", "2"))  # 2 leituras seguidas (~10 min)
_FUNDING_HORA_CACHE = {}   # simbolo -> {"ts": float, "custo": dict} (re-checagem do gatilho)
_FUNDING_SAIDA_INFO = {}   # simbolo -> ultimo custo/hora adverso (p/ o motivo da saida)
MIN_AMOSTRA_LADO = int(os.getenv("MIN_AMOSTRA_LADO", "30"))  # amostra mínima para o histórico de um lado pesar nas decisões
MIN_AMOSTRA_MOEDA = int(os.getenv("MIN_AMOSTRA_MOEDA", "5"))  # amostra mínima por PAR+LADO (mesmo piso de DESEMPENHO_MIN_AMOSTRA=5 do módulo de sentimento)
TEMPO_GUARDA = int(os.getenv("TEMPO_GUARDA", "60"))                # vigia da posição aberta (stop/alvo)
LOG_WAIT_INTERVALO_SEG = int(os.getenv("LOG_WAIT_INTERVALO_SEG", "3600"))
TG_WAIT_A_CADA = int(os.getenv("TG_WAIT_A_CADA", "180"))             # msg de WAIT no Telegram a cada N ciclos
ESTUDO_REFRESH_HORAS = float(os.getenv("ESTUDO_REFRESH_HORAS", "24"))
CACHE_LISTA_SEG = int(os.getenv("CACHE_LISTA_SEG", "300"))
REPETIR_APOS_PERDA_SEG = int(os.getenv("REPETIR_APOS_PERDA_SEG", "300"))  # mesmo par+lado após prejuízo: espera 5 min
# Modo aprendizado: se nenhum LLM responder, segue o sinal técnico local em vez de ficar parado
MODO_APRENDIZADO = os.getenv("MODO_APRENDIZADO", "true").lower() == "true"

# ---- Fim do teto de contagem (grupo decide) ----
# As constantes abaixo viraram REFERÊNCIA para o monitor (quantas entradas houve), não limite:
# o teto de 8 trades/dia e 2/hora NÃO bloqueia mais nenhuma entrada. Motivo (caso real, 08/12):
# o BTC estava com score +4 e ficou 272 min sem entrar porque o contador estava no teto —
# "limite de trades (hora/dia) 100%" no relatório. Quem decide se vale entrar agora é o GRUPO
# (analista + sentimento + observador + gerente de risco + executor, com o LLM arbitrando em
# conjunto — ver seção "GRUPO DECIDE" mais abaixo). Os valores antigos (8/dia, 2/hora) ficam
# guardados aqui como referência de reversão: para recolocar o teto, basta reativar o bloqueio
# em _bloqueio_entrada com estes valores. Antes: a variável de ambiente só apertava (menos
# trades), nunca afrouxava nem desligava (0).
MAX_TRADES_HORA = max(1, min(2, int(os.getenv("MAX_TRADES_HORA", "2"))))  # referência p/ o monitor; NÃO bloqueia
MAX_TRADES_DIA = max(1, min(8, int(os.getenv("MAX_TRADES_DIA", "8"))))    # referência p/ o monitor; NÃO bloqueia
MAX_MESMA_DIRECAO = int(os.getenv("MAX_MESMA_DIRECAO", str(MAX_OPEN_POSITIONS)))  # leque tem 2 vagas: 2a posicao mesma direcao permitida (15/12 EUL LONG bloqueava FHE BUY)
ATR_HORIZ_MULT = float(os.getenv("ATR_HORIZ_MULT", "4"))            # movimento esperado = ATR 15m x 4 (cerca de 1 hora)
FATOR_MOV_CUSTO = max(4.0, float(os.getenv("FATOR_MOV_CUSTO", "4")))  # movimento esperado precisa ser >= 4x o custo de ida e volta; piso rígido 4 (antes 6). Com custo base 0,10%, 6x exigia ATR >= 0,15% só por este filtro; 4x exige ATR >= 0,10% — o piso efetivo de ATR passa a ser 0,15% (via FATOR_TAXA_MIN), e o filtro de movimento só volta a morder quando o funding adverso infla o custo (ex.: custo 0,15% -> ATR >= 0,15%).
VETOS_ARQUIVO = os.getenv("VETOS_ARQUIVO", "vetos_zeus.json")
VETO_AUDIT_MIN = int(os.getenv("VETO_AUDIT_MIN", "30"))             # minutos até conferir se o veto do LLM acertou
VETO_RESUMO_A_CADA = int(os.getenv("VETO_RESUMO_A_CADA", "10"))     # resumo no Telegram a cada N vetos avaliados
# (RELATAR_TRADE_TELEGRAM removido 10/12 10:22: todo fechamento manda mensagem curta — ver _relatar_trade_telegram; sem flag.)
# ---- Aprendizado que vira regra (sombra -> ativa -> revalidação) e controle do veto do LLM ----
REGRAS_ARQUIVO = os.getenv("REGRAS_ARQUIVO", "regras_zeus.json")
REGRA_MIN_N = int(os.getenv("REGRA_MIN_N", "12"))                    # amostra mínima da condição no histórico
REGRA_MEDIA_MAX = float(os.getenv("REGRA_MEDIA_MAX", "-0.20"))       # média líquida por trade igual ou pior que isso
REGRA_WINRATE_MAX = float(os.getenv("REGRA_WINRATE_MAX", "0.40"))    # e acerto de no máximo 40%
REGRA_T_MAX = float(os.getenv("REGRA_T_MAX", "-1.0"))                # e sinal estatístico (média / erro-padrão) <= -1
REGRA_SOMBRA_N = int(os.getenv("REGRA_SOMBRA_N", "6"))               # trades em sombra para confirmar a regra
REGRA_VALIDADE_DIAS = int(os.getenv("REGRA_VALIDADE_DIAS", "7"))     # regra ativa volta para a sombra depois disso
REGRA_MAX_VIVAS = int(os.getenv("REGRA_MAX_VIVAS", "12"))            # no máximo 12 regras em sombra + ativas
# Limiar de soma da descoberta: o antigo -3,0 USDT fixo era incoerente com REGRA_MEDIA_MAX (-0,20) na amostra
# mínima (12 trades a -0,20 somam -2,40 e nunca passavam). A materialidade agora é 1 USDT no total; média,
# acerto e t continuam mandando. O reforço é o espelho: mesma amostra, média/acerto/t positivos.
REGRA_SOMA_MIN = float(os.getenv("REGRA_SOMA_MIN", "-1.0"))          # soma líquida mínima (negativa) p/ virar regra
REGRA_GANHO_MIN = float(os.getenv("REGRA_GANHO_MIN", "0.20"))        # média líquida por trade p/ virar reforço
REGRA_WINRATE_MIN = float(os.getenv("REGRA_WINRATE_MIN", "0.60"))    # acerto mínimo p/ virar reforço
REGRA_T_MIN = float(os.getenv("REGRA_T_MIN", "1.0"))                 # t-stat mínimo p/ virar reforço
REGRA_SOMA_GANHO_MIN = float(os.getenv("REGRA_SOMA_GANHO_MIN", "1.0"))  # soma líquida mínima (positiva) p/ reforço
HIST_B2 = "memoria/historico_trades.json"      # espelho do histórico no B2 (antes era literal solto no código)
REGRAS_B2 = "memoria/regras_aprendidas.json"   # regras aprendidas no B2 (antes era literal solto no código)
BLOQUEIOS_B2 = "memoria/bloqueios_trades.json"  # L3: contadores de bloqueio por hora no B2 (P6)
LLM_VETO_AUDIT_MIN_N = int(os.getenv("LLM_VETO_AUDIT_MIN_N", "20"))  # vetos avaliados antes de julgar o LLM
LLM_VETO_ACERTO_MIN = float(os.getenv("LLM_VETO_ACERTO_MIN", "0.40"))  # abaixo disso o veto do LLM é ignorado
SAIDA_MAKER_QUICK_TP_SEG = int(os.getenv("SAIDA_MAKER_QUICK_TP_SEG", "4"))  # QUICK_TP tenta ordem limit (maker) por N s; 0 desliga

# Fontes diretas de mercado e referência (sem depender de LLM)
FONTES_REFERENCIA_CRIPTO = [
    "https://www.binance.com/en/academy",
    "https://www.coindesk.com/markets",
    "https://cointelegraph.com/category/markets",
]
ARQUIVO_LICOES_B2 = "memoria/licoes_trades.json"
LICOES_RETENCAO_DIAS = float(os.getenv("LICOES_RETENCAO_DIAS", "90"))  # Adendo 1: licao mais velha que isso e podada (salvo re-confirmacao, que re-registra com ts novo)
ESTUDO_TRADE_MANTER = int(os.getenv("ESTUDO_TRADE_MANTER", "30"))  # Adendo 1: estudo_trade/ mantem so os N mais novos (o que a allowlist da REGRA B2 ja declarava e nenhum codigo executava)
ARQUIVO_ESTADO_B2 = "memoria/estado_trade.json"

# IAs e Busca Web
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip().strip('"')
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip().strip('"')
# NVIDIA NIM (build.nvidia.com) — inferência hospedada gratuita, endpoint
# OpenAI-compatível em https://integrate.api.nvidia.com/v1. Chave gratuita
# (nvapi-...), conta no NVIDIA Developer Program, sem cartão. Vale
# NVIDIA_API_KEY primeiro; NVIDIA_NIM_API_KEY é o fallback (mesma chave,
# outro nome). Tier gratuito: ~40 req/min; teto publicado de 10.000
# req/dia por conta (limites variam por modelo). Ressalva: há relatos de
# chaves novas que listam os modelos mas recebem 404 nas chamadas de chat.
NVIDIA_KEY = (os.getenv("NVIDIA_API_KEY", "") or os.getenv("NVIDIA_NIM_API_KEY", "")).strip().strip('"')
TAVILY_KEY = os.getenv("tavily_api_key", os.getenv("TAVILY_API_KEY", "")).strip().strip('"')
# Sentimento (buscador de fato, conserto 10/12): intervalo minimo entre
# rodadas Tavily da varredura viva (90 min -> no max. ~32 buscas/dia,
# ~960/mes, abaixo do free tier de 1.000/mes). Env
# SENTIMENTO_TAVILY_INTERVALO_SEG ajusta sem codigo.
try:
    SENTIMENTO_TAVILY_INTERVALO_SEG = int(os.getenv("SENTIMENTO_TAVILY_INTERVALO_SEG", "5400") or 5400)
except Exception:
    SENTIMENTO_TAVILY_INTERVALO_SEG = 5400

# Telegram e execução
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().strip('"')
TG_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip().strip('"')
TG_MAX_IDADE = int(os.getenv("TG_MAX_IDADE", "3600"))
ZEUS_JANELA_SEG = int(os.getenv("ZEUS_JANELA_SEG", "240"))
ZEUS_MODO = os.getenv("ZEUS_MODO", "continuo").strip().lower()

# Voz no Telegram: mensagens de voz sao transcritas com o Whisper da
# Groq (mesma API do app) e a resposta sai em texto + voz (Edge TTS,
# voz Antonio pt-BR-AntonioNeural, igual a do app). ZEUS_RESPOSTA_VOZ=0
# desliga so a resposta por voz (o texto continua). Nenhum segredo novo:
# usa GROQ_API_KEY e TELEGRAM_BOT_TOKEN que o bot ja tem no ambiente.
ZEUS_RESPOSTA_VOZ = os.getenv("ZEUS_RESPOSTA_VOZ", "1").strip().lower() not in ("0", "false", "nao", "não")
ZEUS_VOZ_MAX_SEG = max(10, int(os.getenv("ZEUS_VOZ_MAX_SEG", "120")))
ZEUS_VOZ_MAX_MB = max(1, int(os.getenv("ZEUS_VOZ_MAX_MB", "20")))
ZEUS_VOZ_MAX_CHARS = max(200, int(os.getenv("ZEUS_VOZ_MAX_CHARS", "2500")))
# Tamanho do resumo falado quando a mensagem passa de ZEUS_VOZ_MAX_CHARS:
# fala-se o comeco da mensagem (o dado mais importante esta no topo:
# saldo/resultado no relatorio horario, titulo na proposta, tema no
# candidato), cortado no fim de frase. Evita audios de varios minutos.
ZEUS_VOZ_RESUMO_CHARS = max(200, int(os.getenv("ZEUS_VOZ_RESUMO_CHARS", "600")))
ZEUS_RESUMO_NOITE_HORA = os.getenv("ZEUS_RESUMO_NOITE_HORA", "21:00").strip()  # resumo da noite (Brasilia); formato HH:MM
ZEUS_VOZ_MODELO_WHISPER = "whisper-large-v3-turbo"
ZEUS_VOZ_EDGE = "pt-BR-AntonioNeural"

# Ciclos: estudo a cada 30 min (1800s), trade a cada 15 min (900s), relatório a cada 1h (3600s)
TEMPO_ESTUDO = int(os.getenv("TEMPO_ESTUDO", "1800"))
TEMPO_TRADE = int(os.getenv("TEMPO_TRADE", "300"))
TEMPO_RELATORIO_HORARIO = int(os.getenv("TEMPO_RELATORIO_HORARIO", "3600"))

# ---- Motor 4x: capital, loop em duas velocidades e trailing em degraus ----
MAX_CAPITAL_PCT = 0.05          # margem máxima por trade: 5% do capital disponível (x LEVERAGE de notional)
RISCO_R_PCT = float(os.getenv("RISCO_R_PCT", "0.0008"))  # R normal: 0,08% do saldo (3,747 USDT a 4.684,79) — escada §3.1
RISCO_R_GRANDE_PCT = float(os.getenv("RISCO_R_GRANDE_PCT", "0.0030"))  # R da chamada grande: 0,30% do saldo (14,05) — escada §3.1
MARGEM_GRANDE_MAX_PCT = 0.10  # chamada grande: teto DURO de 10% de margem por trade (NUNCA 20% — 6 stops a 20% estouram o kill-switch diario de 93,70)
EV_ATR_VOLATIL_PCT = 0.50  # regime volatil p/ o portao de EV: ATR15m >= 0,50% (calmo 0,20-0,30%; atual ~0,75%) — escada §3.4
EV_LIMIAR_MIN = 3  # piso de limiar no regime volatil (portao de EV, §3.4)
LIMIAR_RELAXAMENTO_FIM_TS = 1797001200  # 2026-12-11 12:00 -03: fim do relaxamento do limiar dinamico (PR #153); mesmo instante do RR_RELAXAMENTO_FIM_TS da PR #151
INTERVALO_VIGILIA_SEG = 3       # com posição aberta (API leve, sem LLM)
INTERVALO_VARREDURA_SEG = 20    # sem posição (sinais locais/cache)
STEP_SIZE_USDT = 2.00
STEP_BUFFER_USDT = 0.20         # degrau N arma quando pnl_liquido >= N*STEP + BUFFER; o stop sobe para N*STEP
QUICK_TP_CAP_USDT = float(os.getenv("QUICK_TP_CAP_USDT", "0"))  # 0 = SEM teto: o stop continua subindo degrau a degrau (5, 6, 7...)
MAX_STOP_MULTIPLIER = 2.0       # stop inicial limitado a 2x o alvo técnico (em USDT)
MAX_PERDA_NOTIONAL_PCT = float(os.getenv("MAX_PERDA_NOTIONAL_PCT", "0.80"))  # teto da perda LÍQUIDA por trade: 0,80% do notional (0 desliga) — MESMO teto em USDT (3,747): o % dobra SÓ porque o notional cai pela metade
BE_GATILHO_USDT = float(os.getenv("BE_GATILHO_USDT", "1.20"))   # lucro líquido que arma a trava de empate (0 desliga)
BE_STOP_USDT = max(0.0, float(os.getenv("BE_STOP_USDT", "0.60")))  # stop líquido depois de armada a trava de empate: +0.60 garante lucro quando a trava arma (antes +0.30)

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
MAX_SPREAD_PCT = float(os.getenv("MAX_SPREAD_PCT", "0.15"))   # não entra se o spread bid/ask passar de 0,15%
MAX_HOLD_SEG = int(os.getenv("MAX_HOLD_SEG", "14400"))        # 240 min sem armar nenhum degrau: libera a vaga (0 desliga)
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
_pendente_realizado_sim = {}  # L2: REALIZED_PNL de parciais ainda sem fechamento, por símbolo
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
    _tentou_401 = False
    try:
        for _ in range(3):
            corpo = {"bucketId": bucket_alvo, "prefix": prefixo, "maxFileCount": 1000}
            if inicio:
                corpo["startFileName"] = inicio
            # REGRA B2 (E-20): orçamento — cada página de LIST conta
            # (por conservadorismo: a fatia do bot cobre o total de
            # transações do processo); ao bater a fatia, degrada.
            try:
                from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
                _orc_reg("bot", log_fn=log)
            except Exception:
                pass
            r = requests.post(
                f"{auth['api_url']}/b2api/v2/b2_list_file_names",
                headers={"Authorization": auth["token"]},
                json=corpo,
                timeout=(4, 8),
            )
            if r.status_code == 401 and not _tentou_401:
                # Token expirado no meio da listagem: limpa e tenta
                # de novo com auth fresca (1x) em vez de desistir —
                # o mesmo desenho do download (fix SALVAR, §8.1).
                _tentou_401 = True
                _b2_auth.clear()
                auth = b2_authorize()
                if not auth:
                    break
                continue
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


def _b2_excluir_versao(file_name, file_id):
    """Apaga UMA versao no B2 (b2_delete_file_version, Classe C — gratis). Nunca levanta."""
    try:
        auth = b2_authorize()
        if not auth:
            return False
        r = requests.post(
            "%s/b2api/v2/b2_delete_file_version" % auth["api_url"],
            headers={"Authorization": auth["token"]},
            json={"fileName": file_name, "fileId": file_id},
            timeout=(4, 8),
        )
        if r.status_code == 401:
            _b2_auth.clear()
            auth = b2_authorize()
            if not auth:
                return False
            r = requests.post(
                "%s/b2api/v2/b2_delete_file_version" % auth["api_url"],
                headers={"Authorization": auth["token"]},
                json={"fileName": file_name, "fileId": file_id},
                timeout=(4, 8),
            )
        _apagou = (r.status_code == 200)
        if _apagou:
            # R2-ESPELHO: apaga o espelho também (best-effort).
            try:
                from zeus_r2_espelho import espelhar_delete as _r2_apagar
                _r2_apagar(file_name, log_fn=log)
            except Exception:
                pass
        return _apagou
    except Exception:
        return False


def _estudo_trade_podar():
    """Poda de estudo_trade/ (Adendo 1): mantem so os ESTUDO_TRADE_MANTER (30) mais novos;
    apaga o resto (1 Classe B p/ listar + deletes Classe C, gratis). A allowlist da REGRA B2
    ja declarava 'manter so os 30 mais novos' — nenhum codigo executava. Best-effort; nunca
    levanta. Devolve quantos apagou."""
    try:
        arquivos = b2_listar("estudo_trade/", usar_cache=False) or []
        if len(arquivos) <= ESTUDO_TRADE_MANTER:
            return 0
        apagar = arquivos[:-ESTUDO_TRADE_MANTER]  # b2_listar devolve do mais antigo p/ o mais novo
        n = 0
        for arq in apagar:
            if _b2_excluir_versao(arq.get("fileName"), arq.get("fileId")):
                n += 1
        if n:
            log("[Estudo] Poda de estudo_trade/: %d arquivo(s) antigo(s) apagado(s); %d mantidos."
                % (n, ESTUDO_TRADE_MANTER))
        return n
    except Exception as exc:
        log("[Estudo] Falha na poda de estudo_trade/: %s" % exc)
        return 0


# Status HTTP transitórios no B2 (mesma classe do retry do Spotify
# da PR #68): timeout/rede e estes status merecem nova tentativa.
_B2_TRANSITORIO_STATUS = frozenset({408, 429, 500, 502, 503, 504})
_B2_TENTATIVAS_MAX = 3  # 1 tentativa + até 2 retries (~1s, ~2s)


class _B2ErroLeitura(Exception):
    """Leitura do B2 falhou (não é "ausente").

    ``.estado``: "sem_credenciais" | "erro". É o que o adaptador
    estrito (``_assistente_b2_get_estrito``) levanta para o caminho
    SALVAR/DESCARTAR distinguir "não sei" de "não existe".
    """

    def __init__(self, estado, detalhe=""):
        super().__init__(detalhe or estado)
        self.estado = estado


def _b2_ttl(chave, posicao_aberta=False):
    """TTL de leitura com degradação (E-20): 900 s quando o bot estourou
    a fatia (800/dia); senão o ttl_leitura normal da chave."""
    try:
        from zeus_b2_regra import orcamento_ttl as _orc_ttl
        return _orc_ttl("bot", chave, posicao_aberta=posicao_aberta)
    except Exception:
        return 60 if (chave == "memoria/estado_trade.json" and posicao_aberta) else 300


# LEQUE-R2 (intercalamento): ultima fonte que serviu cada chave com
# sucesso ("R2" | "B2") — side-channel p/ o log de fonte do leque
# (2d). So e registrado em download OK; falha nao sobrescreve.
_B2_ULTIMA_FONTE = {}
# LEQUE-R2: chaves cujo desvio p/ o R2 (fatia do B2 esgotada) ja foi
# logado neste processo (1x por chave — nao encher o log).
_B2_DESVIO_R2_LOGADO = set()


def _b2_tentar_r2(nome_arquivo, usar_cache=False):
    """Tentativa de leitura no R2. Devolve ("ok", dados) | ("ausente",
    None) | ("corrompido", None) | ("erro", None). Nunca levanta.

    Mesmo contrato do caminho B2: devolve o JSON PARSEADO, não bytes.
    "corrompido" = o R2 tinha a chave mas o JSON é inválido — o
    chamador devolve "erro" sem tentar o B2 (comportamento verificado
    da entrega original: o espelho recebe os mesmos bytes do B2, então
    um JSON inválido no R2 quase sempre é inválido no B2 também).
    Qualquer outro não-"ok" ("erro", "teto", sem config) cai para o B2.
    """
    try:
        from zeus_r2_espelho import baixar as _r2_baixar
        _r2_estado, _r2_dados = _r2_baixar(nome_arquivo, log_fn=log)
    except Exception:
        return "erro", None
    if _r2_estado == "ok":
        try:
            _r2_dados_json = json.loads(_r2_dados.decode("utf-8"))
        except Exception:
            return "corrompido", None
        if usar_cache:
            if len(_cache_b2_arquivos) > 300:
                _cache_b2_arquivos.clear()
            _cache_b2_arquivos[nome_arquivo] = _r2_dados_json
        _B2_ULTIMA_FONTE[nome_arquivo] = "R2"
        return "ok", _r2_dados_json
    if _r2_estado == "ausente":
        return "ausente", None
    return "erro", None


def _b2_tentar_b2(nome_arquivo, usar_cache=False, r2_ausente=False):
    """Tentativa de leitura no B2 (com retries). Devolve ("ok", dados)
    | ("ausente", None) | ("sem_credenciais", None) | ("erro", None).
    Nunca levanta.

    Retry com backoff SÓ em transitório (timeout/rede ou status em
    ``_B2_TRANSITORIO_STATUS``): até 3 tentativas, esperas ~1s e ~2s.
    404/403 nunca retentam. 401: limpa o token e tenta de novo com
    auth fresca (1x). Se ``r2_ausente`` e o B2 tem a chave, copia os
    bytes para o R2 (cura preguiçosa, best-effort).
    """
    auth = b2_authorize()
    if not auth or not B2_BUCKET:
        return "sem_credenciais", None
    _tentou_401 = False
    for _tentativa in range(_B2_TENTATIVAS_MAX):
        try:
            url = (f"{auth['download_url']}/file/{B2_BUCKET}/"
                   f"{urllib.parse.quote(nome_arquivo)}")
            # REGRA B2 (E-20): orçamento — cada GET conta; ao bater a
            # fatia do bot (800/dia), degrada até as 21:00.
            try:
                from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
                _orc_reg("bot", log_fn=log)
            except Exception:
                pass
            r = requests.get(url, headers={"Authorization": auth["token"]},
                             timeout=(4, 8))
        except Exception:
            # Timeout/rede: transitório — tenta de novo com backoff.
            if _tentativa < _B2_TENTATIVAS_MAX - 1:
                time.sleep(1.0 if _tentativa == 0 else 2.0)
                continue
            return "erro", None
        if r.status_code == 200:
            try:
                dados = r.json()
            except Exception:
                return "erro", None  # arquivo corrompido (JSON inválido)
            if r2_ausente:
                # R2-ESPELHO (cura preguiçosa): o R2 não tinha a chave
                # e o B2 tem — copia os bytes para o R2 (best-effort,
                # nunca quebra a leitura).
                try:
                    from zeus_r2_espelho import espelhar_put as _r2_espelhar
                    _r2_espelhar(nome_arquivo, r.content,
                                 "application/json", log_fn=log)
                except Exception:
                    pass
            if usar_cache:
                if len(_cache_b2_arquivos) > 300:
                    _cache_b2_arquivos.clear()
                _cache_b2_arquivos[nome_arquivo] = dados
            _B2_ULTIMA_FONTE[nome_arquivo] = "B2"
            return "ok", dados
        if r.status_code == 404:
            return "ausente", None
        if r.status_code == 401 and not _tentou_401:
            _tentou_401 = True
            _b2_auth.clear()
            auth = b2_authorize()
            if not auth:
                return "sem_credenciais", None
            continue
        if r.status_code in _B2_TRANSITORIO_STATUS:
            if _tentativa < _B2_TENTATIVAS_MAX - 1:
                time.sleep(1.0 if _tentativa == 0 else 2.0)
                continue
            return "erro", None
        return "erro", None
    return "erro", None


def _b2_baixar_detalhado(nome_arquivo, usar_cache=False):
    """Download do B2 com o motivo distinguido (fix SALVAR, §8.1).

    Devolve ``(estado, dados)``. ``estado``: "ok" | "ausente" |
    "sem_credenciais" | "erro". Nunca levanta.

    - "ausente": HTTP 404 — a chave não existe (sem retry).
    - "sem_credenciais": sem B2_KEY_ID/B2_APP_KEY/B2_BUCKET, ou o
      authorize falhou (sem retry).
    - "erro": qualquer outra falha (403, 5xx após os retries,
      timeout, JSON inválido/corrompido).

    R2-ESPELHO (intercalamento, regra 11:38): as leituras revezam
    entre R2 e B2 (base 70% R2). A decisão respeita os dois guardas
    (teto mensal do R2 e fatia diária do B2); se um lado está no
    teto/indisponível, todas as leituras vão para o outro. A segunda
    fonte é sempre tentada quando a primeira falha ou não tem a
    chave — o R2 pode ter o que o B2 não tem (escrita só-R2 durante
    pane do B2) e vice-versa. Sem o módulo R2, segue só B2.
    """
    # REGRA B2 (B2): portão de leitura — antes de qualquer rede E antes
    # do cache (o cache nunca serve uma chave fora da allowlist).
    # Recusa devolve ("erro", None): o chamador trata como falha de
    # leitura e tenta de novo depois (sem rede, sem custo).
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(nome_arquivo)
        if not _ok:
            log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (nome_arquivo, _motivo))
            return "erro", None
    except Exception:
        pass
    # NB6: o cache vem ANTES do desvio — com a chave em cache nao
    # ha rede nenhuma (nem no R2); o portao pode_baixar acima ja
    # garantiu a allowlist.
    if usar_cache and nome_arquivo in _cache_b2_arquivos:
        return "ok", _cache_b2_arquivos[nome_arquivo]
    # LEQUE-R2 (2a — desvio quando a fatia esgota): com a fatia
    # diaria do B2 esgotada, o B2 NAO e tentado (nem como segunda
    # fonte): servir so pelo R2. O R2 e a UNICA fonte — se ele
    # nao tiver a chave, nao da p/ provar "ausente" sem consultar
    # o B2, entao o R2-ausente vira "erro" aqui (o mapeamento p/
    # "erro" e deste desvio, nao do _b2_tentar_r2). O invariante
    # de "ausente" (so com os dois 404) fica preservado.
    try:
        from zeus_b2_regra import orcamento_degradado as _orc_degradado
        if _orc_degradado("bot"):
            if nome_arquivo not in _B2_DESVIO_R2_LOGADO:
                _B2_DESVIO_R2_LOGADO.add(nome_arquivo)
                log("[B2-Regra] fatia do B2 esgotada — %s servido so pelo R2."
                    % nome_arquivo)
            _est, _dados = _b2_tentar_r2(nome_arquivo, usar_cache)
            if _est == "ok":
                return "ok", _dados
            return "erro", None
    except Exception:
        pass
    # R2-ESPELHO: decide a fonte da leitura. Sem a decisão (módulo
    # ausente), preserva o comportamento antigo: R2 primeiro.
    _r2_primeiro = True
    try:
        from zeus_r2_espelho import escolher_r2_primeiro as _r2_escolher
        _r2_primeiro = bool(_r2_escolher("bot"))
    except Exception:
        _r2_primeiro = True
    if _r2_primeiro:
        # R2 primeiro (caminho original): no acerto do R2 NÃO registra
        # orçamento B2 (o R2 não consome Classe B).
        _est, _dados = _b2_tentar_r2(nome_arquivo, usar_cache)
        if _est == "ok":
            return "ok", _dados
        if _est == "corrompido":
            return "erro", None
        # LEQUE-R2 (2a): com a fatia diaria do B2 esgotada, o
        # fallback p/ o B2 NAO acontece — o R2 errou/faltou e o B2
        # esta fora: devolve "erro" (nunca "ausente" — sem
        # consultar o B2 nao da p/ provar ausencia). Sem o modulo
        # da regra, segue o fallback antigo.
        try:
            from zeus_b2_regra import orcamento_degradado as _orc_deg2
            if _orc_deg2("bot"):
                return "erro", None
        except Exception:
            pass
        return _b2_tentar_b2(nome_arquivo, usar_cache,
                             r2_ausente=(_est == "ausente"))
    # B2 primeiro: se o B2 falhar ou não tiver a chave, última chance
    # no R2 (que pode ter a escrita só-R2 da pane do B2). Devolve o
    # resultado do B2 quando o R2 também não tem.
    _est, _dados = _b2_tentar_b2(nome_arquivo, usar_cache, r2_ausente=False)
    if _est == "ok":
        return "ok", _dados
    _est2, _dados2 = _b2_tentar_r2(nome_arquivo, usar_cache)
    if _est2 == "ok":
        return "ok", _dados2
    return _est, _dados


def b2_baixar(nome_arquivo, usar_cache=False):
    """usar_cache=True só para arquivos que nunca são sobrescritos (estudos, logs).

    Contrato legado mantido: dados ou None em qualquer falha — os
    demais leitores do bot (estado do trader, fatos, estudos...)
    continuam tratando None como "não consegui ler". Por dentro
    usa ``_b2_baixar_detalhado``: todo leitor ganha o retry com
    backoff em erro transitório sem mudar de contrato. Quem
    precisa distinguir "ausente" de "erro" usa
    ``_b2_baixar_detalhado`` (ou ``_assistente_b2_get_estrito``).
    """
    # REGRA B2 (B2): portão de leitura — antes de qualquer rede.
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(nome_arquivo)
        if not _ok:
            log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (nome_arquivo, _motivo))
            return None
    except Exception:
        pass
    _estado, dados = _b2_baixar_detalhado(nome_arquivo, usar_cache=usar_cache)
    return dados if _estado == "ok" else None


def _b2_salvar_b2(nome_arquivo, dados):
    """PUT no B2 (só B2, sem espelho). Devolve (True, corpo) ou
    (False, corpo_ou_None). ``corpo`` é o JSON serializado (bytes) —
    o chamador usa para o espelho R2 e para o fallback só-R2. Nunca
    levanta."""
    auth = b2_authorize()
    if not auth:
        return False, None
    bucket_alvo = b2_bucket_alvo(auth)
    if not bucket_alvo:
        return False, None
    try:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except Exception as e:
        log(f"B2 salvar erro: {e}")
        return False, None
    try:
        r = requests.post(
            f"{auth['api_url']}/b2api/v2/b2_get_upload_url",
            headers={"Authorization": auth["token"]},
            json={"bucketId": bucket_alvo},
            timeout=(4, 8),
        )
        if r.status_code == 401:
            _b2_auth.clear()
            return False, corpo
        if r.status_code != 200:
            return False, corpo
        up = r.json()
        sha1 = hashlib.sha1(corpo).hexdigest()
        headers = {
            "Authorization": up["authorizationToken"],
            "X-Bz-File-Name": urllib.parse.quote(nome_arquivo),
            "Content-Type": "application/json",
            "X-Bz-Content-Sha1": sha1,
        }
        r2 = requests.post(up["uploadUrl"], headers=headers, data=corpo, timeout=(4, 10))
        if r2.status_code == 200:
            return True, corpo
        return False, corpo
    except Exception as e:
        log(f"B2 salvar erro: {e}")
        return False, corpo


def b2_salvar(nome_arquivo, dados):
    # REGRA B2 (§7.1): toda escrita passa pelo portão. Recusa = log + False.
    # A recusa é POLÍTICA: não cai para o R2 — a allowlist vale nos dois lados.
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
    _ok_b2, _corpo = _b2_salvar_b2(nome_arquivo, dados)
    if _ok_b2:
        log(f"✅ Salvo no B2: {nome_arquivo}")
        # R2-ESPELHO: espelha a escrita (best-effort; nunca muda o
        # retorno nem a decisão do trade).
        try:
            from zeus_r2_espelho import espelhar_put as _r2_espelhar
            _r2_espelhar(nome_arquivo, _corpo, "application/json", log_fn=log)
        except Exception:
            pass
        # invalida só as listagens em cache cujo prefixo cobre este arquivo
        for pref in list(_cache_b2_lista.keys()):
            if nome_arquivo.startswith(pref):
                _cache_b2_lista.pop(pref, None)
        # R2-ESPELHO (cura do B2): o B2 voltou — tenta copiar de volta
        # as chaves que foram escritas só no R2 (best-effort; a cura
        # tem guarda anti-reentrância, então chamar aqui é seguro).
        try:
            from zeus_r2_espelho import curar_b2_pendente as _r2_curar
            # Cura merge-first (LEQUE-R2, 2a correcao, B1 persistente):
            # sem ler_b2 a cura copiava a copia do R2 por cima do B2
            # as cegas — depois de um save so-R2 de estudos, o
            # proximo PUT bem-sucedido de QUALQUER chave apagaria as
            # chaves pre-06:03 do B2 com o dict parcial do R2. Com
            # ler_b2 a cura funde por frescor (e nao escreve nada com
            # o B2 ilegivel), igual a manutencao de fundo.
            _r2_curar(b2_salvar, log_fn=log, ler_b2=_b2_ler_somente)
        except Exception:
            pass
        return True
    # R2-ESPELHO (fallback de escrita, regra 11:38): o PUT no B2
    # falhou — a escrita NÃO se perde: vai só para o R2 e a chave
    # entra na fila de cura do B2 (copiada de volta quando o B2
    # voltar). Sem corpo serializado não há o que espelhar.
    if _corpo is not None:
        try:
            from zeus_r2_espelho import espelhar_put as _r2_espelhar
            from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
            if _r2_espelhar(nome_arquivo, _corpo, "application/json", log_fn=log):
                _r2_marcar(nome_arquivo)
                log("[R2] escrita só-R2 (B2 falhou): %s — cura do B2 pendente"
                    % nome_arquivo)
                return True
        except Exception:
            pass
    return False


def _tg_fontes_b2_get(chave):
    # REGRA B2 (E-27, exceção documentada): a listagem de memoria/ aqui é
    # checagem fail-closed de existência (só quando o download direto de
    # fontes.json falhou); os downloads passam por b2_baixar (com portão).
    # Se memoria/ vier vazia, a função sonda a raiz "" (probe L695-699,
    # descrito no docstring) — mesma checagem fail-closed, sem download.
    """Adaptador b2_get(chave) -> bytes para zeus_fontes.

    FileNotFoundError quando a chave nao existe; RuntimeError quando a
    leitura falhou de verdade. b2_baixar sozinho nao distingue ausencia
    de erro (devolve None nos dois casos), e b2_listar com o prefixo
    da chave tambem nao (lista vazia = ausente OU pane na listagem —
    foi a fragilidade O1: listar falhando virava "cofre vazio" e o
    put seguinte sobrescreveria fontes.json). A existencia e
    confirmada em etapas: primeiro o download; se ele falhar, a
    listagem de memoria/ (que sempre tem outros arquivos num cofre em
    uso); so se memoria/ vier vazia e que se sonda a raiz do bucket —
    raiz com arquivos prova que o cofre esta de pe e a chave nao
    existe; raiz vazia tambem nao permite afirmar ausencia, e a
    leitura falha (fail-closed: nada e sobrescrito sem evidencia).
    b2_listar so guarda cache de resultado nao-vazio, entao a
    transicao ausente -> presente nao fica presa.
    """
    dados = b2_baixar(chave)
    if dados is not None:
        return json.dumps(dados, ensure_ascii=False).encode("utf-8")
    try:
        arquivos = b2_listar("memoria/")
    except Exception as e:
        raise RuntimeError("nao consegui listar o cofre: %s" % e)
    if any((a or {}).get("fileName") == chave for a in (arquivos or [])):
        raise RuntimeError("nao consegui baixar %s" % chave)
    if arquivos:
        raise FileNotFoundError(chave)
    # memoria/ vazio: cofre novo ou pane na listagem? Sonda a raiz.
    try:
        raiz = b2_listar("")
    except Exception as e:
        raise RuntimeError("nao consegui listar o cofre: %s" % e)
    if raiz:
        raise FileNotFoundError(chave)
    raise RuntimeError("nao consegui verificar se %s existe no cofre" % chave)


def _tg_fontes_b2_put(chave, dados, ctype="application/json"):
    """Adaptador b2_put(chave, bytes, ctype) para zeus_fontes."""
    try:
        obj = json.loads(bytes(dados).decode("utf-8"))
    except Exception as e:
        raise RuntimeError("fontes: dado invalido para gravar: %s" % e)
    if not b2_salvar(chave, obj):
        raise RuntimeError("nao consegui gravar %s no cofre" % chave)


def buscar_estudos_trade_b2(consulta="", limite=5, incluir_licoes=True, somente_licoes=False):
    """Consulta os estudos salvos em estudo_trade/ no B2 (agora do mais novo para o mais antigo,
    com cache de arquivos já baixados). incluir_licoes=False ignora acerto_/erro_ (já vão no prompt à parte).
    somente_licoes=True devolve SÓ acerto_/erro_ (lições de trades fechados) — o analista lê as lições
    do par/lado que está avaliando; guias e consulta_ ficam fora."""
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
        if somente_licoes and not (base.startswith("acerto_") or base.startswith("erro_")):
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
        if _ULTIMO_SALDO.get("usdt") is not None:
            _estado["saldo_usdt"] = round(float(_ULTIMO_SALDO["usdt"]), 4)
            _estado["saldo_ts"] = int(_ULTIMO_SALDO.get("ts") or 0)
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
    _seguro(_persistir_bloqueios_b2)  # L3: snapshot dos bloqueios 1x/hora no B2


# ================= DIÁRIO DE ACERTO E ERRO NOS TRADES (B2) =================
def _licoes_podar(licoes):
    """Poda seletiva (Adendo 1 — memoria seletiva, como a humana): uma licao so fica guardada
    enquanto continuar UTIL para decisoes futuras (aplicavel a outras situacoes). Regra
    operacional: teto de 25 por lado (ja existia) + idade maxima LICOES_RETENCAO_DIAS (90 dias).
    Uma licao re-confirmada por um trade novo e re-registrada com ts novo — licao viva
    sobrevive. Registros sem ts sao mantidos (legado, sem data para julgar). Opera in-place;
    devolve True se podou alguma coisa."""
    try:
        corte = time.time() - LICOES_RETENCAO_DIAS * 86400
        podou = False
        for chave in ("padroes_positivos", "alertas_negativos"):
            lista = licoes.get(chave) or []
            nova = [x for x in lista
                    if not isinstance(x, dict) or not x.get("ts")
                    or float(x.get("ts") or 0) >= corte]
            if len(nova) != len(lista):
                podou = True
            licoes[chave] = nova[-25:]
        return podou
    except Exception:
        return False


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
            _licoes_podar(_licoes_cache)  # Adendo 1: idade maxima (90d) + teto 25/lado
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
        _licoes_podar(licoes)  # Adendo 1: poda por idade antes de salvar
        snap = json.loads(json.dumps(licoes))

    ts = int(time.time())
    b2_salvar(
        f"estudo_trade/{arq_prefixo}_{ts}.json",
        {
            "topico": topico,
            "resumo": f"{nota}. Motivo: {registro['motivo']}. {resumo_extra}",
            "tipo": tipo_arq,
            "criado_em": ts,
            # Campos estruturados (antes só existiam no texto do resumo): o leitor
            # filtra lições por par+lado sem precisar parsear texto. Arquivos
            # antigos sem estes campos continuam legíveis (casam pelo tópico).
            "simbolo": simbolo,
            "lado": lado,
            "resultado_liquido_usdt": round(float(resultado_liquido), 4),
            "taxas_usdt": round(float(custo_taxas), 4),
            "motivo": registro["motivo"],
            "score": (extras or {}).get("score"),
            "duracao_min": (extras or {}).get("duracao_min"),
        },
    )
    b2_salvar(ARQUIVO_LICOES_B2, snap)
    _seguro(_estudo_trade_podar)  # Adendo 1: estudo_trade/ mantem so os 30 mais novos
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


def estatisticas_moeda(simbolo, lado):
    """Taxa de acerto e resultado médio dos trades anteriores NAQUELE PAR E LADO
    (espelho de estatisticas_lado, que mistura todos os pares). Lê o mesmo cache
    em processo de carregar_licoes_trades — zero leituras novas no B2."""
    licoes = carregar_licoes_trades()
    pos = [x for x in licoes.get("padroes_positivos", [])
           if x.get("lado") == lado and (x.get("simbolo") or BINANCE_SYMBOL) == simbolo]
    neg = [x for x in licoes.get("alertas_negativos", [])
           if x.get("lado") == lado and (x.get("simbolo") or BINANCE_SYMBOL) == simbolo]
    n = len(pos) + len(neg)
    if n == 0:
        return {"n": 0, "winrate": None, "media": 0.0}
    soma = sum(float(x.get("resultado_liquido_usdt", 0) or 0) for x in pos + neg)
    return {"n": n, "winrate": len(pos) / n, "media": soma / n}


def _moeda_dispensa_ok(stats_moeda):
    """Dispensa do LLM continua valendo com histórico bom do PAR: sem amostra
    (n < MIN_AMOSTRA_MOEDA) não opina; com amostra, exige acerto >= 50% no
    par+lado para dispensar o LLM. Histórico ruim do par FORÇA a confirmação."""
    n = int((stats_moeda or {}).get("n") or 0)
    if n < MIN_AMOSTRA_MOEDA:
        return True
    wr = (stats_moeda or {}).get("winrate")
    return wr is not None and wr >= 0.5


def _licoes_do_par_lado(licoes, simbolo, lado):
    """Filtra lições de trades pelo par+lado avaliado (M2).
    Arquivos novos (E5) trazem os campos estruturados simbolo/lado: casa
    exato por eles. Arquivos antigos sem os campos casam pelo tópico
    ("Acerto trade BTCUSDT (BUY)"). Sem o filtro, a consulta por palavras
    do leitor vazava lições de outro par/lado: "BTCUSDT BUY" casa o "BUY"
    de uma lição de ETH e o "BTCUSDT" de uma lição SELL."""
    out = []
    for e in licoes or []:
        if e.get("simbolo") or e.get("lado"):
            if e.get("simbolo") == simbolo and e.get("lado") == lado:
                out.append(e)
        elif f"{simbolo} ({lado})" in (e.get("topico") or ""):
            out.append(e)
    return out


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
        if e["n"] >= MIN_AMOSTRA_LADO:  # amostra pequena é ruído: não vai para o prompt do LLM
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


def _desembrulhar_ddg(href):
    """Desembrulha link de resultado do DuckDuckGo HTML
    (//duckduckgo.com/l/?uddg=<url>). Devolve a URL final ou ""."""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    try:
        parsed = urllib.parse.urlparse(href)
        if "duckduckgo.com" in (parsed.netloc or "") and "/l/" in parsed.path:
            qs = urllib.parse.parse_qs(parsed.query)
            alvo = (qs.get("uddg") or [""])[0]
            return urllib.parse.unquote(alvo) if alvo else ""
    except Exception:
        return ""
    if href.startswith("http://") or href.startswith("https://"):
        return href
    return ""


def buscar_web(consulta, retornar_urls=False, uso=None):
    """Busca na web (Tavily, senao DuckDuckGo HTML). Devolve o texto
    (titulos + trechos, sem URLs, como antes). Com retornar_urls=True,
    devolve (texto, [urls]) — usado para aprender a fonte direta
    (caminhos aprendidos); os chamadores atuais nao mudam."""
    # Reserva do Tavily (13/12/2026, cota em 80%): cache primeiro;
    # Tavily so p/ catalisador de trade ou busca do criador — o resto
    # cai p/ DuckDuckGo abaixo. Sem o modulo, comportamento antigo.
    if _BUSCA_RESERVA_MOD is not None:
        _cacheado = _BUSCA_RESERVA_MOD.cache_get("web:" + str(consulta))
        if _cacheado is not None:
            _txt_c, _urls_c = _cacheado
            return (_txt_c, list(_urls_c)) if retornar_urls else _txt_c
    dados_diretos = buscar_dados_mercado_diretos()
    partes_base = [dados_diretos] if dados_diretos else []
    urls = []
    _tavily_ok = bool(TAVILY_KEY) and (
        _BUSCA_RESERVA_MOD is None
        or _BUSCA_RESERVA_MOD.pode_usar_tavily(consulta, uso=uso))
    if TAVILY_KEY and not _tavily_ok and _BUSCA_RESERVA_MOD is not None:
        _BUSCA_RESERVA_MOD.registrar("alternativa")
    if _tavily_ok:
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
                    if item.get("url"):
                        urls.append(item["url"])
                if partes_base:
                    log("[Web] Dados diretos + Tavily coletados.")
                    if _BUSCA_RESERVA_MOD is not None:
                        _BUSCA_RESERVA_MOD.registrar("tavily")
                        _BUSCA_RESERVA_MOD.cache_put(
                            "web:" + str(consulta),
                            ("\n".join(partes_base), list(urls)))
                    if retornar_urls:
                        return "\n".join(partes_base), urls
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
            if retornar_urls:
                for _tag in re.findall(r'<a[^>]+>', r.text):
                    if 'result__a' not in _tag:
                        continue
                    _m_href = re.search(r'href="([^"]+)"', _tag)
                    if not _m_href:
                        continue
                    _href = _desembrulhar_ddg(_m_href.group(1))
                    if _href and _href not in urls:
                        urls.append(_href)
                    if len(urls) >= 2:
                        break
    except Exception:
        pass

    if not partes_base:
        partes_base.append(
            "Fontes de referência para estudo de mercado e gráficos: "
            + ", ".join(FONTES_REFERENCIA_CRIPTO)
        )
    texto = "\n".join(partes_base)
    if _BUSCA_RESERVA_MOD is not None:
        _BUSCA_RESERVA_MOD.cache_put("web:" + str(consulta),
                                     (texto, list(urls)))
    if retornar_urls:
        return texto, urls
    return texto


def _sentimento_tavily(consulta):
    """Adapter Tavily p/ a varredura viva do sentimento: POST
    api.tavily.com/search, no max. 5 resultados, sem answer. Devolve
    lista de {title, url, content, published_date} ou [] em qualquer
    falha (fail-open). Sem chave, []. Nunca levanta."""
    if not TAVILY_KEY:
        return []
    if _BUSCA_RESERVA_MOD is not None:
        _cacheado = _BUSCA_RESERVA_MOD.cache_get("sent:" + str(consulta))
        if _cacheado is not None:
            return list(_cacheado)
    try:
        r = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": TAVILY_KEY,
                "query": consulta,
                "max_results": 5,
                "include_answer": False,
            },
            timeout=(4, 8),
        )
        if r.status_code != 200:
            log("[Sentimento] Tavily: HTTP %s" % r.status_code)
            return []
        d = r.json()
        resultados = []
        for item in (d.get("results") or [])[:5]:
            if isinstance(item, dict) and (item.get("title") or item.get("url")):
                resultados.append({
                    "title": item.get("title") or "",
                    "url": item.get("url") or "",
                    "content": item.get("content") or "",
                    "published_date": item.get("published_date") or "",
                })
        if _BUSCA_RESERVA_MOD is not None and resultados:
            _BUSCA_RESERVA_MOD.registrar("tavily")
            _BUSCA_RESERVA_MOD.cache_put("sent:" + str(consulta),
                                         list(resultados))
        return resultados
    except Exception as exc:
        log("[Sentimento] Tavily falhou (%s): %s" % (consulta, exc))
        return []


# ================= IAs =================
_gemini_modelo_ativo = None
_gemini_modelos_invalidos = set()
_gemini_bloqueado_ate = 0.0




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


def chamar_nvidia(prompt):
    if not NVIDIA_KEY:
        return None
    modelos_nvidia = [
        "nvidia/nemotron-3.5-lightning-30b-a3b",  # rápido (padrão)
        "z-ai/glm-5.3-flash",  # rápido
        "poolside/laguna-xs-2.1",  # pequeno
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",  # raciocínio
        "nvidia/nemotron-3-ultra-550b-a55b",  # forte
    ]
    for modelo in modelos_nvidia:
        log(f"[IA] Tentando NVIDIA ({modelo})...")
        try:
            r = requests.post(
                "https://integrate.api.nvidia.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {NVIDIA_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": modelo,
                    "messages": [
                        {"role": "system", "content": "Você é o Zeus. Responda sempre em português do Brasil."},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.4,
                    "max_tokens": 1200,
                },
                timeout=TIMEOUT_IA,
            )
            if r.status_code == 200:
                txt = r.json().get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                if txt:
                    return txt
            elif r.status_code == 404:
                log(f"Aviso NVIDIA ({modelo}): 404; tentando próximo modelo NVIDIA...")
            elif r.status_code == 429:
                log("Aviso NVIDIA: limite 429; pulando para próxima IA...")
                return None
            else:
                log(f"Aviso NVIDIA ({modelo}): {r.status_code}; pulando para próxima IA...")
                return None
        except requests.Timeout:
            log(f"Tempo esgotado na NVIDIA ({modelo}); pulando para próxima IA...")
            return None
        except Exception as e:
            log(f"Erro NVIDIA ({modelo}): {e}; pulando...")
            return None
    return None


def chamar_ollama_bot(prompt):
    """Ollama local (6º provedor, por último). Devolve o texto ou None.

    Nunca levanta exceção e nunca trava o trade: sem Ollama no host
    (Streamlit Cloud / bot-hosting.net), o probe em cache devolve None
    em milissegundos. Em json_mode o texto livre do Ollama pode não ser
    JSON — o chamador já trata isso (extrair_json / fallback WAIT).
    """
    if _LOCAL_MOD is None:
        return None
    try:
        return _LOCAL_MOD.chamar_ollama(prompt)
    except Exception as e:
        log("[IA] Erro Ollama local: %s; pulando..." % e)
        return None


def chamar_ia(prompt, contexto_web="", json_mode=False, ordem=None):
    """Cascata de LLMs (padrao do trade). `ordem` (tupla de funcoes
    provedoras) SOBRESCREVE a ordem so para quem passa — hoje so
    gerar_resposta (chat) usa Groq-primeiro. Sem `ordem`, a cascata
    e NVIDIA -> Gemini -> Groq -> Ollama, como sempre: nenhum call
    site do trade passa `ordem`, entao o trade nao muda."""
    prompt_pt = (
        "Responda SEMPRE em português do Brasil, de forma clara e objetiva, "
        "mesmo que o contexto esteja em inglês.\n\n"
        f"{prompt}"
    )

    # Ollama local POR ÚLTIMO: só é tentado se NVIDIA, Gemini e Groq
    # falharem — e só responde se houver Ollama no host (nunca há nos
    # hosts atuais). Não entra no caminho do trade: chamar_ia já é o
    # fallback das decisões, e o probe local é curto/em cache.
    # `ordem` (só o chat usa) reordena sem tocar o padrão do trade.
    for provedor in (ordem or (chamar_nvidia, chamar_gemini, chamar_groq, chamar_ollama_bot)):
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
def _estudo_salvar_resultado(tema, texto, base_anterior, licoes_txt):
    """Salva o estudo no B2 (mesma escrita de estudar_e_salvar).
    Re-checa a guarda de 24h antes de salvar: re-aplicar o mesmo
    veredito nao duplica o estudo. Devolve True quando salvou."""
    try:
        if not tema or not (texto or "").strip():
            return False
        estudos_anteriores = buscar_estudos_trade_b2(
            tema, limite=5, incluir_licoes=False)
        limite_ts = time.time() - ESTUDO_REFRESH_HORAS * 3600
        if any(e.get("topico") == tema
               and int(e.get("criado_em", 0) or 0) > limite_ts
               for e in estudos_anteriores):
            log(f"[Estudo] Tema já estudado nas últimas {ESTUDO_REFRESH_HORAS:.0f}h; pulando.")
            return False
        slug = re.sub(r"[^a-z0-9_]+", "", tema.lower().replace(" ", "_"))[:25] or "trade"
        ts = int(time.time())
        dados = {
            "topico": tema,
            "resumo": texto,
            "aprimorado_de_estudo_anterior": bool(base_anterior or licoes_txt),
            "criado_em": ts,
        }
        b2_salvar(f"estudo_trade/{slug}_{ts}.json", dados)
        _seguro(_estudo_trade_podar)  # Adendo 1: estudo_trade/ mantem so os 30 mais novos
        resumo_curto = _recortar_em_frases(texto, 300)
        _ultimos_aprendizados_sessao.append(f"{tema}: {resumo_curto}")
        if len(_ultimos_aprendizados_sessao) > 12:
            del _ultimos_aprendizados_sessao[:-12]
        return True
    except Exception as exc:
        log(f"[Estudo] Falha ao salvar estudo {tema}: {exc}")
        return False


def _auditoria_enviar(texto):
    """Envia a auditoria no Telegram (com voz). Um so lugar p/ o
    caminho sincrono, o veredito da ponte e o fail-safe de timeout."""
    return bool(_tg_enviar_com_voz(texto))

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

    if _ponte_trade_ativa():
        # PONTE DE TRADE (S3): o estudo vira job PT; o veredito chega
        # no poll e salva la (com a guarda de 24h). Sem job, o tema e
        # pulado nesta rodada (fail-open — o estudo nao trava nada).
        _dados_estudo = {"tema": tema, "base_anterior": base_anterior,
                         "licoes_txt": licoes_txt, "contexto": contexto}
        _chave_estudo = "estudo:%s" % re.sub(
            r"[^a-z0-9_]+", "", tema.lower().replace(" ", "_"))[:25]
        _esc = _seguro(_ponte_trade_escrever, "estudo",
                       "estudo %s" % tema, _chave_estudo, prompt,
                       _dados_estudo)
        if _esc and _esc.get("ok"):
            log("[PonteTrade] estudo %s: job %s escrito; veredito a caminho."
                % (tema, _esc.get("job_id")))
        else:
            log("[Estudo] ponte de trade indisponível (%s); tema pulado nesta rodada (fail-open)."
                % ((_esc or {}).get("erro") or "sem detalhe"))
        return
    resp = chamar_ia(prompt, contexto)
    if resp:
        _estudo_salvar_resultado(tema, resp, base_anterior, licoes_txt)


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

    # L2: um REALIZED_PNL com a posição ainda aberta é a parcial de 50% — acumula e espera o
    # fechamento final, em vez de registrar um trade fantasma. O bucket some no restart (mesma
    # limitação do _pendente_custos_sim); nesse caso o trade final subconta a parcial.
    pendente_realizado = _pendente_realizado_sim.get(simbolo, 0.0)
    if _posicao_atual_simbolo(simbolo) != 0:
        _pendente_realizado_sim[simbolo] = pendente_realizado + realizado
        _pendente_custos_sim[simbolo] = pendente + custos
        return False
    realizado += pendente_realizado
    _pendente_realizado_sim[simbolo] = 0.0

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
    if _SENTIMENTO_MOD is not None:
        _seguro(_SENTIMENTO_MOD.registrar_resultado_moeda_b2, _assistente_b2_get,
                _assistente_b2_existe, _assistente_b2_put, simbolo, liquido,
                "ganho" if liquido > 0 else ("perda" if liquido < 0 else "zero"))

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
        _tg_enviar_com_voz(msg)
    salvar_estado(**mudancas)
    return True


# ================= SINAL TÉCNICO LOCAL (SEM LLM) =================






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


def _funding_custo_hora(simbolo, lado, sinal=None, saldo_usdt=None, notional=None, r_usdt=None, sl_pct=None):
    """Custo de funding por hora CONTRA o lado, em %/h, USDT/h e R/h (P1).
    funding_pct e a taxa por 8h (lastFundingRate x 100): LONG paga quando
    funding > 0; SHORT paga quando funding < 0. Sem leitura: None.
    notional/R: se nao passados, usa o tamanho NORMAL (R = 0,08% do saldo)
    e o notional implicito (R / stop). Nunca levanta."""
    try:
        f = None
        if isinstance(sinal, dict) and sinal.get("funding_pct") is not None:
            f = float(sinal.get("funding_pct"))
        if f is None:
            f = _funding_atual_pct(simbolo)
        if f is None:
            return None
        adverso_8h = f if lado == "BUY" else -f
        if adverso_8h <= 0:
            return {"funding_pct": f, "hora_pct": 0.0, "hora_usdt": 0.0, "hora_r": 0.0}
        hora_pct = adverso_8h / 8.0
        if r_usdt is None:
            r_usdt = (float(saldo_usdt or 0.0) * 0.0008) if saldo_usdt else 0.0
        if notional is None:
            sl = 0.0
            if sl_pct is not None:
                sl = float(sl_pct or 0.0)
            elif isinstance(sinal, dict):
                sl = float(sinal.get("sl_pct") or 0.0)
            notional = (r_usdt / (sl / 100.0)) if sl and sl > 0 else 0.0
        hora_usdt = notional * hora_pct / 100.0 if notional else 0.0
        hora_r = (hora_usdt / r_usdt) if r_usdt else 0.0
        return {"funding_pct": f, "hora_pct": hora_pct, "hora_usdt": hora_usdt, "hora_r": hora_r}
    except Exception:
        return None


def _funding_linha_prompt(simbolo, lado, sinal, saldo_usdt, sl_pct=None):
    """Linha de funding p/ o prompt do analista (P1): custo por hora contra
    o lado, em %/h, USDT/h e R/h (tamanho normal). '' sem funding adverso
    ou sem leitura. Nunca levanta."""
    try:
        custo = _funding_custo_hora(simbolo, lado, sinal=sinal, saldo_usdt=saldo_usdt, sl_pct=sl_pct)
        if not custo or custo["hora_pct"] <= 0:
            return ""
        return (" (custo ~%.3f%%/h contra %s = %.2f USDT/h = %.2f R/h no tamanho normal)"
                % (custo["hora_pct"], lado, custo["hora_usdt"], custo["hora_r"]))
    except Exception:
        return ""


def _funding_checar_saida_rapida(simbolo, lado, pnl, r_usdt, est, pos):
    """Gatilho de saida rapida por funding (P1, ordem 10/12 10:18): funding
    fortemente contra a posicao (>= 0,30%/h) por 2 leituras seguidas (~10 min)
    e sem lucro travado (>= 0,50R) -> sai agora, antes do prejuizo. Com lucro
    travado, a trava de empate (BE) ja protege; o contador zera. A saida passa
    pela consulta ao analista (ponte) como as demais. Devolve "FUNDING_SAIDA"
    ou None. Nunca levanta."""
    try:
        if not r_usdt or r_usdt <= 0:
            return None
        cont_chave = _k("funding_adverso_cont", simbolo)
        if pnl is None or pnl >= 0.50 * r_usdt:
            if int(est.get(cont_chave) or 0) != 0:
                _salvar_pos(simbolo, **{cont_chave: 0})
            return None
        # So re-checa a cada 300 s (cache do custo/hora): 2 leituras
        # consecutivas adversas = ~10 min de funding contra.
        agora = time.time()
        cache = _FUNDING_HORA_CACHE.get(simbolo) or {}
        if agora - float(cache.get("ts") or 0.0) < FUNDING_RECHECAR_SEG:
            return None
        notional = abs(pos.get("qtd") or 0.0) * float(pos.get("entrada") or 0.0)
        custo = _funding_custo_hora(simbolo, lado, notional=notional, r_usdt=r_usdt)
        if not custo:
            return None
        _FUNDING_HORA_CACHE[simbolo] = {"ts": agora, "custo": custo}
        if custo["hora_pct"] < FUNDING_HORA_VETO_PCT:
            if int(est.get(cont_chave) or 0) != 0:
                _salvar_pos(simbolo, **{cont_chave: 0})
            return None
        cont = int(est.get(cont_chave) or 0) + 1
        _salvar_pos(simbolo, **{cont_chave: cont})
        _FUNDING_SAIDA_INFO[simbolo] = custo
        if cont >= FUNDING_SAIDA_CONFIRMACOES:
            return "FUNDING_SAIDA"
        return None
    except Exception:
        return None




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




# ================= LIMIAR DE ENTRADA DINÂMICO (LD1–LD6, 08/12/2026) =================
# O limiar fixo ±2 acabou: o analista (P2) decide o limiar POR MOEDA, POR DIREÇÃO E POR CICLO, a partir
# do `sinal` que calcular_sinal_tecnico já devolve — nenhuma chamada nova à Binance, nenhum custo novo.
# Regra (LIMIAR_DINAMICO.md §1.2): base 2; R1 contra-regime +1 (forte |dist| >= 0,50% -> +2, ABSOLUTO,
# não soma à base); R2 cruzamentos EMA200 2–3 +1; R3 ATR >= 0,30% +1; R4 tendência forte a favor
# (dist >= 0,50%) -1; R5 volume em spike (vol_ratio >= 1,5 e dist >= 0,30%) -1; soma com clamp [1, 4].
# R1 domina: em contra-regime R2–R5 não se aplicam. Simétrico LONG/SHORT (mesmos cortes, sinal trocado).
# A base 2 vira 3 só pelo gatilho L4 (LD5) e só com aprovação do Danilo — nunca automaticamente.
# Faixa [1, 4] é o intervalo inteiro do score: limiar 0 admitiria score 0 (ausência de sinal) e limiar 5
# não admitiria nenhum trade. O ±4 fixo permanente é PROIBIDO pelos números (2,8–3,2 trades/dia, abaixo
# do piso de 4/dia) — o 4 só existe como estado temporário por moeda (R1f ou R2+R3).
LIMIAR_ESTUDOS_B2 = "memoria/estudos_mercado.json"  # limiares[] + limiar_config (LD4)
LIMIAR_RETENCAO_SNAPSHOT_DIAS = 30   # snapshots detalhados 30 dias (MONITOR §3.5)
LIMIAR_RETENCAO_ENTRADA_DIAS = 180   # registros de entrada 180 dias (estudos de trade)
LIMIAR_MAX_REGISTROS = 8000          # teto do array limiares[] (~1,7 MB)
_LIMIAR_CONFIG_PADRAO = {"base": 2, "faixa_1_ativa": True, "faixa_1_off": [],
                         "fallbacks_24h": 0, "erros_24h": 0, "contadores_data": None}
_limiar_config_cache = None
_limiar_config_cache_ts = 0.0
_limiar_contadores = {"data": None, "fallbacks_24h": 0, "erros_24h": 0}
_limiar_ultimo_snapshot_hora = None
_lock_limiar = threading.RLock()


def _limiar_data_hoje():
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


def _limiar_config_carregar(forcar=False):
    """limiar_config persistido em estudos_mercado.json (LD4/LD5): base vigente (2, ou 3 pelo gatilho L4),
    se a faixa ±1 está ativa (kill-switch LD3) e os contadores do dia. Cache de 1h; em qualquer falha de
    leitura usa os padrões (base 2, faixa ±1 ativa) — o trader nunca para por causa do limiar."""
    global _limiar_config_cache, _limiar_config_cache_ts, _limiar_contadores
    agora = time.time()
    if not forcar and _limiar_config_cache is not None and agora - _limiar_config_cache_ts < 3600:
        return dict(_limiar_config_cache)
    cfg = dict(_LIMIAR_CONFIG_PADRAO)
    try:
        dados = _seguro(b2_baixar, LIMIAR_ESTUDOS_B2)
        if isinstance(dados, dict) and isinstance(dados.get("limiar_config"), dict):
            for k, v in dados["limiar_config"].items():
                if k in cfg:
                    cfg[k] = v
    except Exception as e:
        log(f"[Limiar] Config não lida do B2 ({e}); usando padrões.")
    if cfg.get("contadores_data") == _limiar_data_hoje():
        _limiar_contadores = {"data": cfg["contadores_data"],
                              "fallbacks_24h": int(cfg.get("fallbacks_24h") or 0),
                              "erros_24h": int(cfg.get("erros_24h") or 0)}
    _limiar_config_cache = dict(cfg)
    _limiar_config_cache_ts = agora
    return dict(cfg)


def _limiar_config_salvar(cfg):
    """Persiste limiar_config no B2 (via _limiar_estudos_gravar, sem novos registros) e invalida o cache."""
    global _limiar_config_cache, _limiar_config_cache_ts
    _limiar_config_cache = dict(cfg)
    _limiar_config_cache_ts = time.time()
    _limiar_estudos_gravar([], cfg_override=dict(cfg))


def _limiar_base():
    """Base vigente do limiar (LD5): 2 normal; 3 só se o gatilho L4 tiver movido a base com aprovação
    do Danilo. Qualquer valor fora de (2, 3) no config volta para 2."""
    try:
        base = int(_limiar_config_carregar().get("base", 2))
    except (TypeError, ValueError):
        base = 2
    return base if base in (2, 3) else 2


def _limiar_faixa1_ativa(simbolo):
    """Faixa ±1 ativa? Global (kill-switch LD3) e por símbolo: se os |s|=1 de um par perdem, desliga-se
    só o dele. Religar só com aprovação do Danilo."""
    cfg = _limiar_config_carregar()
    if not cfg.get("faixa_1_ativa", True):
        return False
    return (simbolo or "") not in (cfg.get("faixa_1_off") or [])


def _limiar_contar(tipo):
    """Contadores do dia (fallbacks/erros) para o limiar_config; viram o dia em -03 e recomeçam."""
    global _limiar_contadores
    hoje = _limiar_data_hoje()
    if _limiar_contadores.get("data") != hoje:
        _limiar_contadores = {"data": hoje, "fallbacks_24h": 0, "erros_24h": 0}
    if tipo in ("fallbacks", "erros"):
        _limiar_contadores[tipo + "_24h"] = int(_limiar_contadores.get(tipo + "_24h") or 0) + 1


def _limiar_resultado(limiar, motivo, base, dist, cruz, atr, vol, fallback=False):
    return {"limiar": int(limiar), "motivo": motivo, "base": int(base),
            "dist_ema200_pct": (round(float(dist), 4) if dist is not None else None),
            "cruz_ema200": (int(cruz) if cruz is not None else None),
            "atr_pct": atr, "vol_ratio": vol, "fallback": bool(fallback)}


def limiar_dinamico(simbolo, lado, sinal):
    """Limiar de entrada (ordem do Danilo 11/12 15:31): NAO HA LIMIAR FIXO.
    O grupo/analista decide o limiar por trade, por analise — pode ser 0, 2, 3
    ou qualquer valor; o bot nao impoe numero nenhum. A funcao devolve sempre
    1 (o minimo para haver direcao: |score| >= 1 vira LONG/SHORT em
    _avaliar_direcoes; score 0 fica WAIT sem direcao). O limiar 0 quebraria
    _avaliar_direcoes (score 0 viraria LONG), por isso o piso e 1. A decisao
    de entrar (ou nao), o lado e a margem sao do veredito da analista (ponte),
    nao do bot. O antigo limiar DINAMICO (LD1: R1/R1f 3/4, R2/R3 +1, R4/R5 -1,
    piso de EV 3, relaxamento 12h) foi DESLIGADO por esta ordem — o codigo
    antigo foi removido, nao so comentado. Fallbacks tambem devolvem 1.
    O loop do trader nunca quebra por causa do limiar."""
    base = _limiar_base()
    if not sinal:
        _limiar_contar("fallbacks")
        return _limiar_resultado(1, "limiar_fallback_sem_sinal", base, None, None, None, None, True)
    try:
        ema200 = sinal.get("ema200_1h")
        preco = sinal.get("preco")
        if ema200 is None or not preco:
            _limiar_contar("fallbacks")
            return _limiar_resultado(1, "limiar_fallback_sem_ema200", base, None,
                                     sinal.get("cruz_ema200"), sinal.get("atr_pct"),
                                     sinal.get("vol_ratio"), True)
        dirn = 1 if lado == "BUY" else -1
        dist = dirn * (float(preco) - float(ema200)) / float(ema200) * 100.0
        cruz = int(sinal.get("cruz_ema200") or 0)
        atr = sinal.get("atr_pct")
        vol = sinal.get("vol_ratio")
        # SEM LIMIAR FIXO (ordem do Danilo 11/12 15:31): o grupo/analista decide
        # o limiar por trade, por analise. O bot so exige o minimo (|score| >= 1)
        # para haver direcao; o resto e decisao da analista no veredito.
        return _limiar_resultado(1, "analise_do_grupo", base, dist, cruz, atr, vol, False)
    except Exception as e:
        log(f"[Limiar] Erro ao calcular limiar {simbolo} {lado}: {e}; fallback 1.")
        _limiar_contar("erros")
        return _limiar_resultado(1, "limiar_fallback_erro", base, None,
                                 sinal.get("cruz_ema200"), sinal.get("atr_pct"),
                                 sinal.get("vol_ratio"), True)


def _limiar_iso(ts):
    try:
        return datetime.fromtimestamp(float(ts), tz=timezone(timedelta(hours=-3))).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return datetime.now(timezone(timedelta(hours=-3))).isoformat(timespec="seconds")


def _limiar_ts_epoch(ts_txt):
    try:
        return datetime.fromisoformat(str(ts_txt)).timestamp()
    except (TypeError, ValueError):
        return None


def _limiar_estudos_gravar(novos, cfg_override=None):
    """LD4: anexa registros a limiares[] em memoria/estudos_mercado.json e persiste limiar_config.
    Preserva as demais chaves do arquivo (o monitor P7 escreve as dele no mesmo arquivo). Retenção:
    snapshots 30 dias, entradas 180 dias, teto de 8000 registros. Nunca levanta; em falha de leitura
    do B2 NÃO sobrescreve o arquivo (um espelho que não se lê nunca é apagado por uma leitura falhada)."""
    global _limiar_config_cache, _limiar_config_cache_ts
    with _lock_limiar:
        try:
            estado, dados = _seguro(_b2_baixar_detalhado, LIMIAR_ESTUDOS_B2) or ("erro", None)
            if estado in ("erro", "sem_credenciais"):
                # Falha de leitura NÃO sobrescreve (D1, PR #81): b2_baixar devolve None em
                # QUALQUER falha, então "ausente" é o único caso em que se começa do zero;
                # "erro" (5xx após retries, timeout, JSON corrompido) e "sem_credenciais"
                # descartam o registro sem escrever — senão as chaves do monitor P7 no
                # mesmo arquivo seriam apagadas por uma leitura falhada.
                log(f"[Limiar] Leitura de estudos_mercado.json falhou no B2 (estado={estado}); "
                    "registro descartado sem sobrescrever o arquivo.")
                return False
            if estado == "ausente":
                dados = {}
            if not isinstance(dados, dict):
                log("[Limiar] estudos_mercado.json inválido no B2; registro descartado para não corromper.")
                return False
            limiares = dados.get("limiares")
            if not isinstance(limiares, list):
                limiares = []
            limiares = [r for r in limiares if isinstance(r, dict)]
            limiares.extend(novos or [])
            agora = time.time()
            mantidos = []
            for r in limiares:
                ts_ep = _limiar_ts_epoch(r.get("ts"))
                if ts_ep is None:
                    mantidos.append(r)
                    continue
                idade = agora - ts_ep
                if r.get("tipo") == "snapshot" and idade > LIMIAR_RETENCAO_SNAPSHOT_DIAS * 86400:
                    continue
                if r.get("tipo") == "entrada" and idade > LIMIAR_RETENCAO_ENTRADA_DIAS * 86400:
                    continue
                mantidos.append(r)
            if len(mantidos) > LIMIAR_MAX_REGISTROS:
                snaps = [r for r in mantidos if r.get("tipo") == "snapshot"]
                outros = [r for r in mantidos if r.get("tipo") != "snapshot"]
                excesso = len(mantidos) - LIMIAR_MAX_REGISTROS
                snaps = sorted(snaps, key=lambda r: str(r.get("ts") or ""))[excesso:]
                mantidos = outros + snaps
            dados["limiares"] = mantidos
            cfg = dict(_LIMIAR_CONFIG_PADRAO)
            if isinstance(dados.get("limiar_config"), dict):
                for k, v in dados["limiar_config"].items():
                    if k in cfg:
                        cfg[k] = v
            if cfg_override is not None:
                for k, v in cfg_override.items():
                    if k in cfg:
                        cfg[k] = v
            cfg["fallbacks_24h"] = int(_limiar_contadores.get("fallbacks_24h") or 0)
            cfg["erros_24h"] = int(_limiar_contadores.get("erros_24h") or 0)
            cfg["contadores_data"] = _limiar_contadores.get("data") or _limiar_data_hoje()
            dados["limiar_config"] = cfg
            ok = _seguro(_estudos_salvar, LIMIAR_ESTUDOS_B2, dados)
            if ok:
                _limiar_config_cache = dict(cfg)
                _limiar_config_cache_ts = time.time()
            return bool(ok)
        except Exception as e:
            log(f"[Limiar] Falha ao gravar estudos_mercado.json: {e}")
            return False


def _limiar_snapshot_horario(sinais):
    """LD4: 1 snapshot/hora por símbolo e direção (4 símbolos x 2 direções x 24h = 192/dia, ~40 KB/dia).
    Chamado a cada varredura com os sinais do ciclo; só grava quando a hora (Brasília) virou."""
    global _limiar_ultimo_snapshot_hora
    try:
        agora_br = datetime.now(timezone(timedelta(hours=-3)))
        hora = agora_br.strftime("%Y-%m-%dT%H")
        if hora == _limiar_ultimo_snapshot_hora:
            return
        _limiar_ultimo_snapshot_hora = hora
        ts = agora_br.isoformat(timespec="seconds")
        novos = []
        for simbolo, sinal in (sinais or {}).items():
            if not sinal:
                continue
            for lado, lado_nome in (("BUY", "LONG"), ("SELL", "SHORT")):
                lim = limiar_dinamico(simbolo, lado, sinal)
                novos.append({"ts": ts, "tipo": "snapshot", "simbolo": simbolo, "lado": lado_nome,
                              "limiar": lim["limiar"], "motivo": lim["motivo"],
                              "dist_ema200_pct": lim["dist_ema200_pct"], "cruz_ema200": lim["cruz_ema200"],
                              "atr_pct": lim["atr_pct"], "vol_ratio": lim["vol_ratio"],
                              "score_atual": sinal.get("score")})
        if novos:
            _limiar_estudos_gravar(novos)
            log(f"[Limiar] Snapshot horário: {len(novos)} registros (hora {hora}).")
    except Exception as e:
        log(f"[Limiar] Snapshot horário não gravado: {e}")


def _limiar_registrar_entrada(trade):
    """LD4: 1 registro por entrada em limiares[] (tipo 'entrada'), com trade_id ligando ao
    historico_trades.json. Só existe se o trade carrega o limiar da entrada (trades abertos antes
    desta versão fecham sem ele — e ficam sem o registro, sem erro)."""
    try:
        if trade.get("limiar_entrada") is None:
            return
        ts = trade.get("entrada_ts") or trade.get("saida_ts") or time.time()
        _limiar_estudos_gravar([{
            "ts": _limiar_iso(ts), "tipo": "entrada", "simbolo": trade.get("simbolo"),
            "lado": trade.get("lado"), "limiar": trade.get("limiar_entrada"),
            "motivo": trade.get("limiar_motivo"), "dist_ema200_pct": trade.get("dist_ema200_pct"),
            "cruz_ema200": trade.get("cruz_ema200"), "atr_pct": trade.get("atr_entrada_pct"),
            "vol_ratio": trade.get("vol_ratio"), "score_atual": trade.get("score"),
            "trade_id": trade.get("id"),
        }])
    except Exception as e:
        log(f"[Limiar] Registro de entrada não gravado: {e}")


def _limiar_kill_switch_verificar():
    """LD3: kill-switch da faixa ±1. Se os trades admitidos com |score|=1 perdem em média <= -0,50 USDT
    com n>=12, R4/R5 são desligados (o piso efetivo volta a 2) — global, ou só o símbolo quando só ele
    perde. Aviso imediato no Telegram; religar só com aprovação do Danilo."""
    try:
        h = _hist_carregar()
        s1 = [t for t in h if isinstance(t, dict) and t.get("score") is not None
              and abs(int(t["score"])) == 1 and t.get("liquido") is not None]
        if len(s1) < 12:
            return
        cfg = _limiar_config_carregar()
        if not cfg.get("faixa_1_ativa", True):
            return  # já desligado globalmente: nada a fazer
        mudou, linhas = False, []
        media = sum(float(t["liquido"]) for t in s1) / len(s1)
        if media <= -0.50:
            cfg["faixa_1_ativa"] = False
            mudou = True
            linhas.append(f"todos os pares: média(|s|=1) {media:+.2f} USDT em n={len(s1)}")
        else:
            por_sim = {}
            for t in s1:
                por_sim.setdefault(t.get("simbolo"), []).append(t)
            off = list(cfg.get("faixa_1_off") or [])
            for simb, trades in sorted(por_sim.items()):
                if len(trades) >= 12:
                    m = sum(float(t["liquido"]) for t in trades) / len(trades)
                    if m <= -0.50 and simb not in off:
                        off.append(simb)
                        linhas.append(f"{simb}: média(|s|=1) {m:+.2f} USDT em n={len(trades)}")
            if linhas:
                cfg["faixa_1_off"] = off
                mudou = True
        if mudou:
            _limiar_config_salvar(cfg)
            msg = ("⚠️ Kill-switch do limiar ±1: R4/R5 desligados — o piso efetivo volta a 2.\n"
                   + "\n".join("• " + l for l in linhas)
                   + "\nReligar só com aprovação do Danilo.")
            log(f"[Limiar] {msg}")
            _seguro(_tg_enviar_com_voz, msg)
    except Exception as e:
        log(f"[Limiar] Kill-switch não verificado: {e}")


def _avaliar_direcoes(sinal, limiar=None):
    """Avalia o mercado nas duas direções com o mesmo critério (simétrico):
    score >= +limiar -> LONG | score <= -limiar -> SHORT | caso contrário WAIT (zona neutra, sem LLM).
    limiar=None usa SCORE_MIN (piso via env, padrão 1): os call sites de exibição (watchlist, resumo do
    ciclo) mantêm o comportamento antigo; _avaliar_candidato passa o limiar dinâmico do candidato."""
    if not sinal:
        return None
    lim = int(limiar) if limiar is not None else SCORE_MIN
    score = int(sinal["score"])
    if score >= lim:
        direcao, lado = "LONG", "BUY"
    elif score <= -lim:
        direcao, lado = "SHORT", "SELL"
    else:
        direcao, lado = "WAIT", None
    comp = sinal.get("componentes") or {}
    detalhe = " | ".join(f"{nome} {comp[k]:+d}" for k, nome in _NOMES_COMPONENTES if k in comp)
    return {"direcao": direcao, "lado": lado, "score": score, "detalhe": detalhe}


def _decisao_6_secoes(sinal, simbolo, lado, preco, qtd, stop_pct, tp_pct, motivo, spread_pct=None):
    """Formato de decisão em 6 seções (agência P1–P6, §7.5 do desenho): SÓ REGISTRO, zero mudança em
    decisão. Vai para o log_acao no B2 (trades/log_*.json) de cada entrada e é re-renderizado no
    relatório por trade (_relatar_trade_telegram). Valores exatos, sem LLM."""
    sinal = sinal or {}
    comp = sinal.get("componentes") or {}
    comp_txt = " | ".join(f"{nome} {comp[k]:+d}" for k, nome in _NOMES_COMPONENTES if k in comp)
    stop_usdt = -abs(qtd) * preco * float(stop_pct or 0.0) / 100.0 if qtd and preco else None
    alvo_usdt = abs(qtd) * preco * float(tp_pct or 0.0) / 100.0 if qtd and preco else None
    return {
        "dados": {"simbolo": simbolo, "spread_pct": spread_pct,
                  "funding_pct": sinal.get("funding_pct"), "preco": preco},
        "analista": {"score": sinal.get("score"), "componentes": comp_txt or None,
                     "ema200_1h": sinal.get("ema200_1h"), "cruz_ema200": sinal.get("cruz_ema200"),
                     "regime_1h": sinal.get("tendencia_1h"), "atr_pct": sinal.get("atr_pct"),
                     "rsi": sinal.get("rsi"), "vol_ratio": sinal.get("vol_ratio")},
        "estrategista": {"par_escolhido": simbolo, "lado": lado},
        "gerente_risco": {"stop_pct": stop_pct,
                          "stop_usdt": round(stop_usdt, 4) if stop_usdt is not None else None,
                          "alvo_pct": tp_pct,
                          "alvo_usdt": round(alvo_usdt, 4) if alvo_usdt is not None else None,
                          "rr": round(float(tp_pct) / float(stop_pct), 2) if stop_pct and tp_pct else None,
                          "veredito": "APROVADO"},
        "execucao": {"entrada_preco": preco, "qtd": qtd, "alavancagem": LEVERAGE,
                     "parcial_50_em_usdt": 1.10,
                     "alvo_final": "escada (degraus de 1,00 USDT, stop acompanha)",
                     "protecao": "stop na exchange + guarda local"},
        "validador_final": {"veredito": "EXECUTAR", "justificativa": (motivo or "")[:160]},
    }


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
    _cruzamento_fechar_ciclo(decisao, av)  # AL1: fecha o evento de cruzamento consumido neste ciclo
    _anotar_decisao(decisao, av)
    if av:
        _cont_direcoes[av["direcao"]] += 1
    _ultimo_sinal_info.update({
        "resumo": _resumo_direcao(decisao),
        "detalhe": av["detalhe"] if av else "",
        "motivo": str(decisao.get("motivo", ""))[:140],
        "simbolo": decisao.get("simbolo") or BINANCE_SYMBOL,  # P0.5: a "moeda" do resumo curto
        "ts": int(time.time()),
    })
    log(f"[Trade] Direção: {_resumo_direcao(decisao)} | {av['detalhe'] if av else 'sem sinal técnico'} | {str(decisao.get('motivo', ''))[:160]}")
    return decisao


# ================= AL1: CRUZAMENTO DE PREÇO -> ANALISTA =================
# Agência de trade, item 4 (ALERTAS_ANALISTA.md, base 36e230fe). O
# cruzamento confirmado (módulo zeus_alertas_preco) vira gatilho de
# reavaliação: a moeda afetada é re-pontuada no próximo ciclo e a cadeia
# normal (vetos -> supervisor -> seletor -> regras -> ranking -> LLM ->
# travas -> ordem) decide. O cruzamento NUNCA abre/fecha posição, nunca
# muda limiar fora de [1, 4] (sem LD1, limiar fixo ±2, motivo
# "limiar_fixo"), nunca muda tamanho/stop/alavancagem/loss cap e nunca
# pula o LLM (N1–N10). Tudo aqui é best-effort: qualquer falha vira log
# e o ciclo segue como sem cruzamento.
_CRZ_CICLO = {}           # simbolo -> {evento, score_antes/depois, limiar_*, sinal, avaliacao}
_CRZ_SAIDA_PENDENTE = {}  # simbolo -> evento de posição aguardando o registro do fechamento
_CRZ_ULTIMO_SCORE = {}    # simbolo -> score do último ciclo (p/ score_antes)


def _cruzamento_limiar_fn():
    """O gancho da LD1: `limiar_dinamico` ainda não existe no repo (zero
    ocorrências no HEAD 36e230fe) — devolve None e o limiar fica o fixo.
    Quando a LD1 for implementada, o gancho passa a existir sozinho."""
    fn = globals().get("limiar_dinamico")
    return fn if callable(fn) else None


def _cruzamento_ema200_guardar(simbolo, ema200):
    """Guarda a EMA200 1h do ciclo no cache em memória do assistente
    (TTL 300 s, lido pelo tick de alertas) — sem chamada nova à Binance."""
    try:
        estado_a = _assistente_estado_carregar()
        cache = estado_a.setdefault("cruzamentos_ema200", {})
        cache[simbolo] = {"valor": float(ema200), "ts": time.time()}
    except Exception:
        pass


def _cruzamento_contar_sem_registro():
    """Contador de eventos sem registro no B2 (§6.3) — no estado do assistente."""
    try:
        estado_a = _assistente_estado_carregar()
        hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d")
        cont = estado_a.get("cruzamentos_sem_registro_24h") or {}
        if not isinstance(cont, dict) or cont.get("data") != hoje:
            cont = {"data": hoje, "n": 0}
        cont["n"] = int(cont.get("n") or 0) + 1
        estado_a["cruzamentos_sem_registro_24h"] = cont
    except Exception:
        pass


def _cruzamento_fechar_ciclo(decisao, av):
    """Fecha os eventos de entrada consumidos neste ciclo (§3.1 passo 8):
    score/limiar antes e depois, decisão e trade_id no registro do B2.
    Roda dentro de _concluir_ciclo — por isso cobre TODAS as saídas do
    ciclo (WAIT por veto, LLM, travas, ordem enviada ou rejeitada)."""
    global _CRZ_CICLO, _CRZ_ULTIMO_SCORE
    try:
        if av and isinstance(decisao, dict) and decisao.get("simbolo"):
            try:
                _CRZ_ULTIMO_SCORE[decisao["simbolo"]] = av.get("score")
            except Exception:
                pass
        if not _CRZ_CICLO or _ALERTAS_PRECO_MOD is None:
            return
        simbolo_sel = (decisao or {}).get("simbolo")
        acao = (decisao or {}).get("acao")
        motivo = str((decisao or {}).get("motivo") or "")
        for simbolo, slot in list(_CRZ_CICLO.items()):
            evento = slot.get("evento") or {}
            campos = {
                "score_antes": slot.get("score_antes"),
                "score_depois": slot.get("score_depois"),
                "limiar_antes": slot.get("limiar_antes"),
                "limiar_depois": slot.get("limiar_depois"),
                "limiar_motivo": slot.get("limiar_motivo"),
                "acao": "reavaliacao_entrada",
            }
            if simbolo == simbolo_sel:
                if acao in ("BUY", "SELL") and (decisao or {}).get("tamanho", 0):
                    lado = "long" if acao == "BUY" else "short"
                    base = simbolo.lower().replace("usdt", "")
                    ts_txt = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y%m%d_%H%M")
                    campos["decisao"] = "entrada"
                    campos["trade_id"] = "%s_%s_%s" % (base, lado, ts_txt)
                else:
                    campos["decisao"] = "WAIT: " + (motivo or "sem motivo")
            else:
                avl = slot.get("avaliacao") or {}
                if avl and not avl.get("eligivel"):
                    campos["decisao"] = "WAIT: " + str(avl.get("motivo") or "sem motivo")
                else:
                    campos["decisao"] = ("WAIT: não selecionado "
                                         "(ranking escolheu %s)" % (simbolo_sel or "?"))
            ok = _seguro(_ALERTAS_PRECO_MOD.atualizar_cruzamento,
                         _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
                         evento.get("id"), campos)
            if not ok:
                _cruzamento_contar_sem_registro()
                log("[Cruzamentos] não consegui fechar o evento %s no B2." % evento.get("id"))
        _CRZ_CICLO = {}
    except Exception as exc:
        try:
            log("[Cruzamentos] erro ao fechar evento do ciclo: %s" % exc)
        except Exception:
            pass
        _CRZ_CICLO = {}


def _cruzamentos_consumir_entrada(candidatos, sinal_principal, simbolos_abertos):
    """Consome os eventos confirmados pendentes p/ ENTRADA (§3.1 passos 5–6):
    re-pontua a moeda afetada com dados frescos e marca o slot do ciclo.
    Respeita o cooldown de 5 min por moeda (§2.3) e a expiração de 5 min
    (§6.2). Sem LD1, limiar fixo ±2, motivo "limiar_fixo"."""
    global _CRZ_CICLO
    try:
        _CRZ_CICLO.clear()
        if _ALERTAS_PRECO_MOD is None or TESTE_AUTO_DEMO:
            return
        estado_a = _assistente_estado_carregar()
        pendentes = estado_a.get("cruzamentos_pendentes") or []
        if not pendentes:
            return
        vivos, _exp = _ALERTAS_PRECO_MOD.podar_pendentes_expirados(pendentes, time.time())
        if len(vivos) != len(pendentes):
            estado_a["cruzamentos_pendentes"] = vivos
            _assistente_estado_salvar(estado_a)
        if not vivos:
            return
        por_simbolo = {}
        for cand in (candidatos or []):
            if isinstance(cand, dict) and cand.get("simbolo"):
                por_simbolo[cand["simbolo"]] = cand
        if not por_simbolo:
            return
        ultimo_gatilho = estado_a.get("cruzamentos_ultimo_gatilho") or {}
        if not isinstance(ultimo_gatilho, dict):
            ultimo_gatilho = {}
        agora = time.time()
        mudou = False
        for evento in list(vivos):
            if not isinstance(evento, dict):
                continue
            simbolo = evento.get("simbolo")
            cand = por_simbolo.get(simbolo)
            if cand is None:
                continue  # sem candidato neste ciclo (não operável aqui)
            if simbolo in (simbolos_abertos or set()):
                continue  # posição aberta: é evento de posição, outro caminho
            ultimo = ultimo_gatilho.get(simbolo)
            if (isinstance(ultimo, (int, float))
                    and agora - ultimo < _ALERTAS_PRECO_MOD.COOLDOWN_MOEDA_SEG):
                _seguro(_ALERTAS_PRECO_MOD.atualizar_cruzamento,
                        _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
                        evento.get("id"),
                        {"acao": "nenhuma",
                         "decisao": "WAIT: cooldown_moeda_5min"})
                vivos.remove(evento)
                mudou = True
                continue
            # Re-pontuação fresca (P2): o principal já foi calculado no topo
            # do ciclo; os demais usam calcular_sinal_tecnico agora.
            sinal_antigo = cand.get("sinal") or {}
            score_antes = _CRZ_ULTIMO_SCORE.get(simbolo)
            if score_antes is None:
                score_antes = (sinal_antigo.get("score")
                               if isinstance(sinal_antigo, dict) else None)
            if simbolo == BINANCE_SYMBOL:
                sinal_fresco = sinal_principal
            else:
                sinal_fresco = _seguro(calcular_sinal_tecnico, simbolo) or sinal_antigo
            if isinstance(sinal_fresco, dict) and sinal_fresco:
                cand["sinal"] = sinal_fresco
            score_depois = ((sinal_fresco or {}).get("score")
                            if isinstance(sinal_fresco, dict) else score_antes)
            fn_limiar = _cruzamento_limiar_fn()
            lado_antes = ("LONG" if (score_antes or 0) > 0
                          else "SHORT" if (score_antes or 0) < 0 else None)
            lado_depois = ("LONG" if (score_depois or 0) > 0
                           else "SHORT" if (score_depois or 0) < 0 else None)
            limiar_antes, _mot_a = _ALERTAS_PRECO_MOD.limiar_vigente(
                fn_limiar, simbolo, lado_antes, sinal_antigo, SCORE_MIN)
            limiar_depois, motivo = _ALERTAS_PRECO_MOD.limiar_vigente(
                fn_limiar, simbolo, lado_depois, sinal_fresco, SCORE_MIN)
            _CRZ_CICLO[simbolo] = {"evento": evento, "score_antes": score_antes,
                                   "score_depois": score_depois,
                                   "limiar_antes": limiar_antes,
                                   "limiar_depois": limiar_depois,
                                   "limiar_motivo": motivo,
                                   "sinal": (sinal_fresco
                                             if isinstance(sinal_fresco, dict)
                                             else None),
                                   "avaliacao": None}
            ultimo_gatilho[simbolo] = agora
            vivos.remove(evento)
            mudou = True
            log("[Cruzamentos] %s: re-pontuação imediata (score %s→%s, limiar %s→%s, %s)."
                % (simbolo, score_antes, score_depois,
                   limiar_antes, limiar_depois, motivo))
        if mudou:
            estado_a["cruzamentos_pendentes"] = vivos
            estado_a["cruzamentos_ultimo_gatilho"] = ultimo_gatilho
            _assistente_estado_salvar(estado_a)
    except Exception as exc:
        try:
            log("[Cruzamentos] erro ao consumir eventos de entrada: %s" % exc)
        except Exception:
            pass


def _cruzamentos_anotar_avaliacoes(avaliacoes):
    """Guarda no slot o resultado dos filtros locais p/ a moeda do evento
    (p/ fechar o evento com o motivo exato quando outro ativo é escolhido)."""
    try:
        if not _CRZ_CICLO:
            return
        for av in (avaliacoes or []):
            if isinstance(av, dict) and av.get("simbolo") in _CRZ_CICLO:
                _CRZ_CICLO[av["simbolo"]]["avaliacao"] = av
    except Exception:
        pass


def _cruzamento_linha_prompt(simbolo, sinal):
    """A linha do §3.4 p/ o prompt do LLM ("" sem evento p/ o símbolo)."""
    try:
        if _ALERTAS_PRECO_MOD is None:
            return ""
        slot = _CRZ_CICLO.get(simbolo) or {}
        evento = slot.get("evento")
        if not evento:
            return ""
        sinal_evt = slot.get("sinal") or sinal
        linha = _ALERTAS_PRECO_MOD.linha_cruzamento_prompt(
            evento, sinal_evt, slot.get("limiar_depois", SCORE_MIN),
            slot.get("limiar_motivo", "limiar_fixo"))
        return (linha + "\n") if linha else ""
    except Exception:
        return ""


def _cruzamento_checar_risco_p4(simbolo, saldo_usdt, res_detalhado):
    """Checagem P4 (§4.2, regra única): qualquer cruzamento confirmado
    contra posição aberta verifica se o kill-switch diário (2%) ou a
    pausa por perdas está ativa ou próxima. Só checa e registra — não
    muda nenhuma decisão (N2). Devolve (bloqueio, perda_proxima)."""
    bloqueio = None
    perda_proxima = False
    try:
        bloqueio = _bloqueio_entrada(saldo_usdt, res_detalhado, simbolo)
    except Exception:
        bloqueio = None
    try:
        if res_detalhado and saldo_usdt and saldo_usdt > 0:
            liq24 = (float(res_detalhado.get("ganhos_realizados") or 0)
                     + float(res_detalhado.get("perdas_realizadas") or 0)
                     + float(res_detalhado.get("taxas_e_funding") or 0))
            limite = -float(saldo_usdt) * LIMITE_PERDA_DIA_PCT / 100.0
            perda_proxima = liq24 <= 0.5 * limite
    except Exception:
        perda_proxima = False
    return bloqueio, perda_proxima


def _cruzamentos_consumir_posicao(saldo_usdt, res_detalhado):
    """Consome os eventos confirmados de moedas COM posição aberta (§4.1):
    registra posição/pnl, faz a checagem P4 e deixa o evento no aguardo
    do desfecho da vigília neste ciclo (o fechamento é ligado ao trade
    em _registrar_trade_lote_fechado, via _CRZ_SAIDA_PENDENTE)."""
    try:
        if _ALERTAS_PRECO_MOD is None or TESTE_AUTO_DEMO:
            return
        estado_a = _assistente_estado_carregar()
        pendentes = estado_a.get("cruzamentos_pendentes") or []
        if not pendentes:
            return
        abertas = _posicoes_abertas()
        if abertas is None:
            return  # Binance não respondeu: falha nunca é lida como "sem posições"
        por_simbolo = {}
        for pos in abertas:
            if isinstance(pos, dict) and pos.get("simbolo"):
                por_simbolo[pos["simbolo"]] = pos
        if not por_simbolo:
            return
        agora = time.time()
        mudou = False
        for evento in list(pendentes):
            if not isinstance(evento, dict):
                continue
            simbolo = evento.get("simbolo")
            pos = por_simbolo.get(simbolo)
            if pos is None:
                continue  # sem posição aberta: é evento de entrada
            lado = "LONG" if (pos.get("qtd") or 0) > 0 else "SHORT"
            pnl = None
            try:
                pnl, _comp = calcular_pnl_liquido(pos, simbolo)
            except Exception:
                pnl = None
            bloqueio, perda_proxima = _cruzamento_checar_risco_p4(
                simbolo, saldo_usdt, res_detalhado)
            log("[Cruzamentos] %s: cruzamento contra posição %s aberta (pnl %s USDT); "
                "P4 checado (bloqueio=%s, perda diária próxima=%s)."
                % (simbolo, lado,
                   ("%.4f" % pnl) if isinstance(pnl, (int, float)) else "n/d",
                   bool(bloqueio), bool(perda_proxima)))
            ok = _seguro(_ALERTAS_PRECO_MOD.atualizar_cruzamento,
                         _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
                         evento.get("id"),
                         {"acao": "reavaliacao_posicao", "posicao_aberta": lado,
                          "pnl_no_cruzamento": pnl, "risco_checado": True})
            if not ok:
                _cruzamento_contar_sem_registro()
            _CRZ_SAIDA_PENDENTE[simbolo] = evento
            pendentes.remove(evento)
            mudou = True
        # Prune de saídas antigas (posição que nunca fechou por aqui):
        # o evento fecha como WAIT, para não ficar órfão no B2.
        for simb in list(_CRZ_SAIDA_PENDENTE):
            ev = _CRZ_SAIDA_PENDENTE[simb]
            ts_ev = (ev or {}).get("_ts_epoch")
            if isinstance(ts_ev, (int, float)) and agora - ts_ev > 3600:
                _seguro(_ALERTAS_PRECO_MOD.atualizar_cruzamento,
                        _assistente_b2_get, _assistente_b2_existe,
                        _assistente_b2_put, (ev or {}).get("id"),
                        {"decisao": "WAIT: mantendo posição aberta "
                                    "(evento expirado sem fechamento em 1h)",
                         "acao_posicao": "nenhuma"})
                del _CRZ_SAIDA_PENDENTE[simb]
        if mudou:
            estado_a["cruzamentos_pendentes"] = pendentes
            _assistente_estado_salvar(estado_a)
    except Exception as exc:
        try:
            log("[Cruzamentos] erro ao consumir eventos de posição: %s" % exc)
        except Exception:
            pass


def _cruzamentos_fechar_posicao(fechamentos):
    """Fecha os eventos de posição deste ciclo (§4.1 passo 4). Os que
    NÃO encerraram a posição viram WAIT mantendo a posição; os que
    encerraram já foram ligados ao trade em _registrar_trade_lote_fechado
    — aqui só lhes falta a decisão de saída quando o registro do trade
    ainda não rodou (o stash fica p/ o trade_id chegar depois)."""
    try:
        if _ALERTAS_PRECO_MOD is None or not _CRZ_SAIDA_PENDENTE:
            return
        por_simbolo = {}
        for dec in (fechamentos or []):
            if isinstance(dec, dict) and dec.get("simbolo"):
                por_simbolo[dec["simbolo"]] = dec
        for simbolo, evento in list(_CRZ_SAIDA_PENDENTE.items()):
            dec = por_simbolo.get(simbolo)
            if dec is None:
                # Posição mantida: o evento fica aberto até o fechamento
                # real (ou o prune de 1h) — é no fechamento que ele ganha
                # "saida: ..." + trade_id. Nada a escrever neste ciclo.
                continue
            codigo = str(dec.get("codigo") or "")
            acao_pos = {"STEP_TRAILING_TP": "degrau_armado",
                        "BREAKEVEN_STOP": "be_armado",
                        "STOP_LOSS": "stop_acionado",
                        "TIMEOUT": "timeout"}.get(codigo, "nenhuma")
            _seguro(_ALERTAS_PRECO_MOD.atualizar_cruzamento,
                    _assistente_b2_get, _assistente_b2_existe,
                    _assistente_b2_put, evento.get("id"),
                    {"decisao": "saida: " + str(dec.get("motivo") or "")[:160],
                     "acao_posicao": acao_pos})
            # O stash fica: _registrar_trade_lote_fechado o consome e
            # grava o trade_id no evento (mesma decisão, sem duplicar).
    except Exception as exc:
        try:
            log("[Cruzamentos] erro ao fechar eventos de posição: %s" % exc)
        except Exception:
            pass


def _cruzamento_registrar_saida(evento, trade_id, motivo_saida):
    """Liga o evento de saída ao trade fechado (§5.2): trade_id real +
    decisão de saída. Best-effort (o B2 pode falhar; o trade já carrega
    o cruzamento_id)."""
    if _ALERTAS_PRECO_MOD is None or not isinstance(evento, dict):
        return
    codigo = ""
    for prefixo in ("STEP_TRAILING_TP", "BREAKEVEN_STOP", "STOP_LOSS",
                    "TIMEOUT", "QUICK_TP"):
        if str(motivo_saida or "").startswith(prefixo):
            codigo = prefixo
            break
    acao_pos = {"STEP_TRAILING_TP": "degrau_armado",
                "BREAKEVEN_STOP": "be_armado",
                "STOP_LOSS": "stop_acionado",
                "TIMEOUT": "timeout"}.get(codigo, "nenhuma")
    ok = _ALERTAS_PRECO_MOD.atualizar_cruzamento(
        _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
        evento.get("id"),
        {"trade_id": trade_id,
         "decisao": "saida: " + str(motivo_saida or "")[:160],
         "acao_posicao": acao_pos})
    if not ok:
        _cruzamento_contar_sem_registro()
        log("[Cruzamentos] não consegui ligar o evento %s ao trade %s no B2."
            % (evento.get("id"), trade_id))


def _cruzamento_atualizar_trade_id(cruzamento_id, trade_id):
    """No fechamento, o trade_id do evento de ENTRADA passa do rótulo
    (btc_long_AAAAMMDD_HHMM) para o id real do histórico
    ({simbolo}-{saida_ts_ms}) — é o que liga o evento ao trade (§5.2)."""
    if _ALERTAS_PRECO_MOD is None or not cruzamento_id:
        return
    ok = _ALERTAS_PRECO_MOD.atualizar_cruzamento(
        _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
        cruzamento_id, {"trade_id": trade_id})
    if not ok:
        _cruzamento_contar_sem_registro()


def _cruzamento_evento_do_ciclo(simbolo):
    slot = _CRZ_CICLO.get(simbolo) or {}
    return slot.get("evento")


def _vetos_sinal(lado, sinal):
    """Condições que impedem a entrada mesmo com score alto (custo, esticado, mercado morto)."""
    piso_atr = max(MIN_ATR_PCT, FATOR_TAXA_MIN * _custo_total_taxas_pct())  # movimento típico >= 2x o custo ida+volta
    if sinal["atr_pct"] < piso_atr:
        return f"volatilidade baixa demais (ATR {sinal['atr_pct']}% < {piso_atr:.2f}%): não cobre as taxas"
    if EXIGIR_TENDENCIA_ALINHADA:
        dirn = 1 if lado == "BUY" else -1
        if sinal.get("tend_1h") != dirn:
            return "tendência 1h não alinhada com a direção da entrada"
        # 15m contra = correcao dentro da tendencia 1h: score forte
        # (|score|>=3) entra (antecipar, nao esperar 15m virar e pagar
        # o topo); score fraco segue barrado. Gates vol/RR/funding/
        # anti-esticar intactos abaixo.
        if sinal.get("tend_15m") != dirn and abs(int(sinal.get("score", 0))) < SCORE_FORTE:
            return "tendência 15m não alinhada e score fraco"
    e200 = sinal.get("ema200_1h")
    if EXIGIR_EMA200_1H and e200:
        preco_ref = sinal.get("preco") or 0.0
        if sinal.get("cruz_ema200", 0) >= EMA200_CRUZAMENTOS_MAX and abs(int(sinal.get("score", 0))) != 4:
            return (f"mercado lateral: preço cruzou a EMA200 de 1h {sinal['cruz_ema200']}x nas últimas 24h "
                    f"(>= {EMA200_CRUZAMENTOS_MAX})")
        # Contra o regime (preço do lado "errado" da EMA200 1h) só entra com score FORTE: o veto de
        # regime era o bloqueador dominante (72% das não-entradas) e travava até sinais com RSI+momentum
        # confirmando. Score ±3/±4 exige 3+ dos 4 componentes alinhados; score ±2 continua vetado.
        # O veto de mercado lateral (cruzamentos) acima dispensa com score ±4 (os 4 componentes alinhados). SCORE_FORTE já é o limiar
        # de "lado arriscado" do código (lado com histórico ruim também exige ±3).
        contra_regime = (lado == "BUY" and preco_ref <= e200) or (lado == "SELL" and preco_ref >= e200)
        if contra_regime and abs(int(sinal.get("score", 0))) < SCORE_FORTE:
            if lado == "BUY":
                return f"preço abaixo da EMA200 de 1h ({e200:.2f}): LONG contra o regime"
            return f"preço acima da EMA200 de 1h ({e200:.2f}): SHORT contra o regime"
    vr = sinal.get("vol_ratio")
    # Score ±4 (os 4 componentes alinhados) dispensa o veto de volume — mesmo padrão do veto
    # de mercado lateral acima (dispensa com ±4) e do veto contra-regime (só vale p/ |score| < 3).
    # O volume vira fator p/ a analista pesar no veredito, não um muro fixo: um +4 com volume
    # fraco vai p/ a ponte e a analista decide (pode ser WAIT pelo contexto — pump já andado,
    # R:R, funding — mas a decisão é dela, não do piso).
    if vr is not None and vr < VOL_RATIO_MIN and abs(int(sinal.get("score", 0))) != 4:
        return f"volume fraco (x{vr:.2f} da média < x{VOL_RATIO_MIN:.2f}): movimento sem confirmação"
    # Gate nao-esticar (Buffy 15/12): antes do job de entrada, nao
    # perseguir preco esticado. BUY com RSI>70 ou preco >5% acima da
    # EMA200 1h barra; SELL espelho (RSI<30 ou >5% abaixo). Plano
    # armado nao passa aqui (zona pre-aprovada, caminho proprio).
    if lado == "BUY" and sinal["rsi"] > 70:
        return f"RSI esticado ({sinal['rsi']} > 70): evitando comprar topo"
    if lado == "SELL" and sinal["rsi"] < 30:
        return f"RSI esticado ({sinal['rsi']} < 30): evitando vender fundo"
    _e200 = sinal.get("ema200_1h")
    _preco = sinal.get("preco") or 0.0
    if _e200 and _preco:
        _dist = round((_preco / _e200 - 1.0) * 100.0, 4)
        if lado == "BUY" and _dist > 5.0:
            return f"preco esticado {_dist:+.2f}% acima da EMA200 1h (>5%): nao perseguir"
        if lado == "SELL" and _dist < -5.0:
            return f"preco esticado {_dist:+.2f}% abaixo da EMA200 1h (<-5%): nao perseguir"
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


def _numero_veredito(valor):
    """Número finito do veredito ou None. bool não é número aqui (True=1
    viraria stop de 1% por acidente); texto numérico também não — o
    veredito é JSON tipado, campo fora do tipo é campo inválido."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    valor = float(valor)
    return valor if math.isfinite(valor) else None


def _rr_liquido(stop_pct, tp_pct, custo_pct):
    """R:R liquido de taxas/funding: (tp-custo)/(stop+custo)."""
    stop = _numero_veredito(stop_pct)
    tp = _numero_veredito(tp_pct)
    custo = _numero_veredito(custo_pct)
    if stop is None or tp is None or custo is None or stop + custo <= 0:
        return None
    return (tp - custo) / (stop + custo)


def _validar_gatilho_reavaliacao(veredito, sinal, margem_max_pct, custo_pct):
    """Valida o gatilho de reavaliacao (Danilo 2026-12-14 08:10).

    Devolve (ok, motivo_erro, info). Sem campo no veredito:
    (False, None, None) = caminho normal, piso 1,8x intacto. Com
    campo: exige waits>=2 e andar>=1,5% (declarados pela analista,
    auditaveis no motivo/resultado), volume fresco >=1,0x e RSI
    fresco <70 (reconfirmados aqui no sinal), margem<=20 e R:R
    liquido (tp-custo)/(stop+custo) >=1,5. Qualquer desvio:
    (False, erro, None) e quem chama barra a entrada (WAIT)."""
    veredito = veredito if isinstance(veredito, dict) else {}
    g = veredito.get("gatilho_reavaliacao")
    if g is None:
        return False, None, None
    if not isinstance(g, dict):
        return False, "gatilho invalido: nao e objeto", None
    waits = g.get("waits")
    if isinstance(waits, bool) or not isinstance(waits, int) or waits < GATILHO_WAITS_MIN:
        return False, "gatilho invalido: waits < 2", None
    andar = _numero_veredito(g.get("andar_pct"))
    if andar is None or andar < GATILHO_ANDAR_MIN_PCT:
        return False, "gatilho invalido: andar_pct < 1,5", None
    margem = _numero_veredito(margem_max_pct)
    if margem is None or margem > GATILHO_MARGEM_MAX_PCT:
        return False, "gatilho invalido: margem_max_pct > 20", None
    sinal = sinal if isinstance(sinal, dict) else {}
    vol = _numero_veredito(sinal.get("vol_ratio"))
    if vol is None or vol < GATILHO_VOL_MIN:
        return False, "gatilho barrado: volume fresco %s < 1,0x" % vol, None
    rsi = _numero_veredito(sinal.get("rsi"))
    if rsi is None or rsi >= GATILHO_RSI_MAX:
        return False, "gatilho barrado: RSI fresco %s >= 70" % rsi, None
    rr_liq = _rr_liquido(veredito.get("stop_pct"), veredito.get("tp_pct"), custo_pct)
    if rr_liq is None or rr_liq < GATILHO_RR_LIQUIDO_MIN - 1e-9:
        return False, "gatilho barrado: R:R liquido %s < 1,5x" % (
            round(rr_liq, 3) if rr_liq is not None else None), None
    return True, None, {"waits": waits, "andar_pct": andar,
                        "vol_ratio_fresco": vol, "rsi_fresco": rsi,
                        "rr_liquido": round(rr_liq, 4),
                        "margem_max_pct": margem}


def _validar_stop_tp_veredito(stop_pct, tp_pct, rr_minimo=None, custo_pct=None):
    """Valida stop_pct/tp_pct opcionais do veredito (entrada/boato).

    Devolve (stop, tp) válidos ou (None, None). Regras (limites duros):
    stop entre STOP_VEREDITO_MIN_PCT e STOP_VEREDITO_MAX_PCT; tp entre
    TP_VEREDITO_MIN_PCT e TP_VEREDITO_MAX_PCT; tp >= RR_MINIMO (1,8) x
    stop para TODOS os scores, sem exceção (a exceção 1,0x p/ |score|==4
    foi removida após revisão do Manos, issue #157 12/12).
    Só stop (sem tp): tp = stop x ALVO_RR (2:1), teto TP_VEREDITO_MAX_PCT.
    Só tp (sem stop): inválido — o stop é a âncora de risco; sem ele,
    vale o padrão inteiro. Qualquer inválido devolve (None, None): quem
    chama usa o padrão 2xATR — a entrada NUNCA é rejeitada por isto e
    nada é alargado além dos limites (sem clamp silencioso)."""
    stop = _numero_veredito(stop_pct)
    if stop is None:
        return None, None
    if stop < STOP_VEREDITO_MIN_PCT - 1e-9 or stop > STOP_VEREDITO_MAX_PCT + 1e-9:
        return None, None
    if tp_pct is None:
        tp = min(TP_VEREDITO_MAX_PCT, stop * ALVO_RR)
    else:
        tp = _numero_veredito(tp_pct)
        if tp is None:
            return None, None
        if tp < TP_VEREDITO_MIN_PCT - 1e-9 or tp > TP_VEREDITO_MAX_PCT + 1e-9:
            return None, None
    if custo_pct is not None:
        # Gatilho de reavaliacao validado: piso e o R:R LIQUIDO
        # (1,5x), nao o bruto. Sem custo, caminho normal abaixo.
        rr_liq = _rr_liquido(stop, tp, custo_pct)
        if rr_liq is None or rr_liq < (rr_minimo or GATILHO_RR_LIQUIDO_MIN) - 1e-9:
            return None, None
    elif tp < stop * (rr_minimo or RR_MINIMO) - 1e-9:
        return None, None
    return round(stop, 4), round(tp, 4)


def _resolver_stop_tp(stop_padrao, tp_padrao, veredito, gatilho_ok=False, custo_pct=None):
    """Resolve o stop/alvo efetivos da entrada: campos válidos do
    veredito vencem o padrão 2xATR; ausentes/inválidos mantêm o padrão
    EXATAMENTE como hoje. Devolve (stop_pct, tp_pct, origem), origem
    "veredito" ou "padrao_atr" (auditoria no estado/ledger)."""
    veredito = veredito if isinstance(veredito, dict) else {}
    if gatilho_ok:
        stop, tp = _validar_stop_tp_veredito(
            veredito.get("stop_pct"), veredito.get("tp_pct"),
            rr_minimo=GATILHO_RR_LIQUIDO_MIN, custo_pct=custo_pct)
        if stop is None:
            return stop_padrao, tp_padrao, "padrao_atr"
        return stop, tp, "veredito_gatilho"
    stop, tp = _validar_stop_tp_veredito(
        veredito.get("stop_pct"), veredito.get("tp_pct"))
    if stop is None:
        return stop_padrao, tp_padrao, "padrao_atr"
    return stop, tp, "veredito"


# ================= POSIÇÃO / ORDENS =================
# ---- Multi-ativo: chaves de estado por símbolo, listas de símbolos e filtros por símbolo ----
def _k(chave, simbolo=None):
    """Chave do estado por símbolo. O símbolo principal mantém as chaves originais (compatível com o B2 atual);
    os demais usam o sufixo @SIMBOLO, evitando misturar dados entre pares.
    O "símbolo principal" aqui e so uma convenção de armazenamento (as chaves sem sufixo sao as do
    BINANCE_SYMBOL); NAO e uma ancora de trade — o leque (P1) decide o que opera."""
    simbolo = simbolo or BINANCE_SYMBOL
    return chave if simbolo == BINANCE_SYMBOL else f"{chave}@{simbolo}"


def _salvar_pos(simbolo, **campos):
    """salvar_estado() para campos de posição/cooldown de UM símbolo."""
    salvar_estado(**{_k(c, simbolo): v for c, v in campos.items()})


_leque_cache = {"ts": 0.0, "pares": None, "dados": None, "b2_ok": False}  # "dados" = estudos_mercado.json SEM noticias/boatos (P0: o cache de 60 s nunca serve noticia velha; leque + aprendizado leem o MESMO download). "b2_ok" = o ultimo download do B2 deu certo (vigia 20 min: diz se o leque e do grupo ou o fallback legado)


# Varredura do vigia (20 min, ordem do Danilo 10/12/2026): o VIGIA
# (agente do bot) varre o mercado e o leque; a Muse so valida o que o
# bot trouxer (job vigia_sugestao). _VIGIA_VARREDURA_MEMORIA vive SO
# em memoria (ultimo score por par, p/ detectar mudanca brusca) —
# nada de varredura e salvo.
VIGIA_VARREDURA_INTERVALO_SEG = 300  # vaga livre nao espera 20min: varre 562 demo a cada 5min
_VIGIA_VARREDURA_MEMORIA = {}
VIGIA_VARREDURA_MIN_INTERVALO_SEG = 60  # janela minima entre varreduras (anti-spam: fechamento colado numa varredura nao varre 2x seguidas)
_VIGIA_ACORDAR_EVENTO = threading.Event()  # set() = trade fechou -> varredura imediata (ordem do Danilo 10/12: nunca esperar o proximo ciclo)
_VIGIA_ULTIMA_VARREDURA_TS = 0.0  # ts da ultima varredura concluida (p/ a janela minima)


def _leque_pares_cache():
    """Leque vigente (2 vagas do grupo, sem âncora fixa — P1) lido de estudos_mercado.json, com cache de 300 s.
    Sem módulo ou sem leitura do B2, devolve a watchlist legada — fail-open, nada muda."""
    agora = time.time()
    if _leque_cache["pares"] is not None and agora - _leque_cache["ts"] < _b2_ttl("memoria/estudos_mercado.json"):
        return list(_leque_cache["pares"])
    pares = list(WATCHLIST_SYMBOLS) or [BINANCE_SYMBOL]
    b2_ok = False
    try:
        if _SENTIMENTO_MOD is not None:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado == "ok" and isinstance(dados, dict):
                b2_ok = True
                pares = list(_SENTIMENTO_MOD.leque_pares(dados))
                # P0 (redirecionamento 10/12): o cache compartilhado de
                # 60 s NUNCA serve noticia velha — noticias/boatos sao
                # descartados aqui (a analise ao vivo vem no veredito
                # da ponte, por decisao). Leque, desempenho por moeda
                # (licoes) e padroes do vigia continuam no cache: nao
                # sao noticia.
                _leque_cache["dados"] = {k: v for k, v in dados.items()
                                         if k not in ("noticias", "boatos")}
    except Exception:
        pass
    _leque_cache.update(ts=agora, pares=list(pares), b2_ok=b2_ok)
    # LEQUE-R2 (2d): registra qual fonte serviu a leitura
    # fresca (B2/R2) — prova o intercalamento ao vivo; falha
    # nao loga (a fonte guardada seria de leitura anterior).
    if b2_ok:
        _fonte = _B2_ULTIMA_FONTE.get(GRUPO_ESTUDOS_B2)
        if _fonte:
            _leque_cache["fonte"] = _fonte
            log("[Leque] fonte: %s (leitura fresca)." % _fonte)
    return list(pares)


def _estudos_comuns_cache_get():
    """estudos_mercado.json (memória comum do grupo) com cache de 60 s — O MESMO
    download que _leque_pares_cache já faz a cada 60 s. Zero leituras novas no B2:
    leque, levantamento de sentimento e aprendizado por moeda leem o mesmo dict
    em cache. Fail-open: {} sem leitura (quem chama degrada com graça)."""
    agora = time.time()
    if _leque_cache.get("dados") is not None and agora - _leque_cache["ts"] < 60:
        return _leque_cache["dados"]
    _leque_pares_cache()  # baixa 1x se o cache venceu (ou usa o cache) e guarda "dados"
    return _leque_cache.get("dados") or {}


def _leque_info_job():
    """Snapshot honesto do leque p/ os jobs (objetivo 4): as vagas do
    grupo, de onde vieram e se o B2 foi legivel. A lista "leque" do
    job continua existindo (compatibilidade); este campo diz se ela
    e o leque do grupo ou o fallback legado. A operacao fail-open do
    ciclo NAO muda — so o relato fica honesto. Nunca levanta."""
    try:
        pares = _leque_pares_cache()
        dados = _estudos_comuns_cache_get()
        vagas = []
        chave_existe = False
        if _SENTIMENTO_MOD is not None and isinstance(dados, dict):
            leque = dados.get("leque")
            if isinstance(leque, dict):
                chave_existe = isinstance(leque.get("vagas"), list)
                for vaga in (leque.get("vagas") or []):
                    if isinstance(vaga, dict) and vaga.get("par"):
                        vagas.append({
                            "par": str(vaga["par"]).strip().upper(),
                            "motivo": str(vaga.get("motivo") or "")[:200],
                            "decidido_ts": vaga.get("decidido_ts") or 0,
                            "decidido_por": str(vaga.get("decidido_por") or "")[:40],
                            "travada": bool(vaga.get("travada")),
                            "travada_em": vaga.get("travada_em") or 0,
                            "motivo_trava": str(vaga.get("motivo_trava") or "")[:200],
                        })
        b2_ok = bool(_leque_cache.get("b2_ok"))
        if not b2_ok:
            origem = "desconhecido"
        elif vagas:
            origem = "grupo"
        elif chave_existe:
            origem = "vazio"
        else:
            origem = "legado"
        # LEQUE-R2: a trava aparece no relato (a ponte pesa a trava
        # nos vereditos) e a fonte da ultima leitura fresca.
        _travada = None
        if _SENTIMENTO_MOD is not None:
            _travada = _seguro(_SENTIMENTO_MOD.vaga_travada, dados)
        _trava_txt = None
        if _travada:
            _trava_txt = ("vaga travada em %s desde %s (%s)"
                          % (_travada.get("par"),
                             _fmt_dt(_travada.get("travada_em") or 0),
                             str(_travada.get("motivo_trava") or "")[:80]))
        return {"vagas": vagas, "origem": origem, "b2_legivel": b2_ok,
                "pares_operaveis": list(pares),
                "trava": _trava_txt,
                "fonte": _leque_cache.get("fonte") or "desconhecida"}
    except Exception:
        return {"vagas": [], "origem": "desconhecido", "b2_legivel": False,
                "pares_operaveis": list(WATCHLIST_SYMBOLS) or [BINANCE_SYMBOL],
                "trava": None, "fonte": "desconhecida"}


def _vigia_sugestao_prompt(resumo, info):
    """Prompt do job vigia_sugestao: o achado do vigia, com os numeros,
    e o formato exato do veredito esperado (ACEITAR/IGNORAR + vaga)."""
    linhas = ["Vigia — varredura de 20 min (mercado + leque)."]
    linhas.append("Leque agora: %s (origem: %s; B2 %s; fonte: %s)." % (
        ", ".join(p["par"] + (" (travada)" if p.get("travada") else "")
                  for p in info.get("vagas") or [])
        or "VAZIO", info.get("origem") or "?",
        "legivel" if info.get("b2_legivel") else "ilegivel",
        info.get("fonte") or "desconhecida"))
    if info.get("trava"):
        linhas.append("TRAVA: %s — so o grupo destrava (entrada no par, "
                      "score fresco < 3 ou decisao explicita)." % info["trava"])
    for c in (resumo.get("candidatos") or []):
        linhas.append("Candidato %s %s: %s; funding %s%%/8h." % (
            c["par"], c["lado"], c.get("motivo") or "",
            ("%.4f" % c["funding_pct"])
            if c.get("funding_pct") is not None else "n/d"))
    for m in (resumo.get("mudancas") or []):
        if m.get("tipo") == "virada_score":
            linhas.append("Mudanca brusca: %s virou de score %+d para %+d "
                          "(lado %s)." % (m["par"], m.get("score_anterior") or 0,
                                         m.get("score") or 0,
                                         m.get("lado") or "?"))
        else:
            linhas.append("Mudanca brusca: %s variou %+.2f%% em 24h "
                          "(volume 24h US$ %.0f)." % (
                              m["par"], m.get("variacao_24h_pct") or 0.0,
                              m.get("volume_24h_usdt") or 0.0))
    for m in (resumo.get("mira") or []):
        linhas.append("Na mira %s %s: falta %s%s%s." % (
            m.get("par"), m.get("lado") or "?", m.get("gate_faltante") or "?",
            (" distancia zona %.2f%%" % m["distancia_zona_pct"])
            if m.get("distancia_zona_pct") is not None else "",
            (" catalisador: %s" % (m.get("catalisador") or {}).get("motivo"))
            if m.get("catalisador") else ""))
    if resumo.get("gate_contagem"):
        linhas.append("Gates que barraram: %s." % resumo["gate_contagem"])
    linhas.append("Escaneados: %d pares demo; analisados a fundo: %d; "
                  "falhas: %d." % (resumo.get("escaneados_n") or 0,
                                   resumo.get("analisados_n") or 0,
                                   resumo.get("falhas") or 0))
    linhas.append("Avalie: o candidato merece uma vaga do leque (max. 2, "
                  "sem ancora fixa; a vaga vazia e preenchida primeiro, "
                  "senao a mais antiga e trocada)? Se for mudanca brusca "
                  "sem candidato, avalie se ela muda alguma decisao.")
    linhas.append('Responda APENAS um JSON valido com: {"acao": '
                  '"ACEITAR"|"IGNORAR", "vaga": {"par": "XXXUSDT", '
                  '"motivo": "texto curto em portugues"}|null, "motivo": '
                  '"texto curto em portugues", "destravar": true|false '
                  '(opcional — so quando o grupo/Danilo decidir liberar '
                  'a trava da vaga)}. ACEITAR com vaga = o bot tenta '
                  'colocar o par numa vaga; ACEITAR com vaga null = '
                  'aceita o achado sem ocupar vaga; IGNORAR = nada muda.')
    return "\n".join(linhas)


def _vigia_planos_texto():
    """Texto de ponte_muse/planos.json (planos armados da Muse) ou None.

    Mesmo GET contents da ponte (agentes/zeus_ponte_muse.py), mas direto:
    o ler_texto de la so aceita ponte_muse/pedidos/ e resultados/.
    Qualquer falha (404, rede, vazio, >64KB) = None e a varredura segue
    no comportamento antigo (planos=None). Nunca levanta, nunca loga token.
    """
    try:
        _tok = (os.getenv("GITHUB_API_KEY", "")
                or os.getenv("GITHUB_TOKEN", "")).strip()
        _h = {"Accept": "application/vnd.github.raw",
              "X-GitHub-Api-Version": "2022-11-28"}
        if _tok:
            _h["Authorization"] = "Bearer " + _tok
        _url = ("https://api.github.com/repos/Danilo0071/zeus_pwa"
                "/contents/ponte_muse/planos.json?ref=main")
        _r = requests.get(_url, headers=_h, timeout=10)
        if _r.status_code in (401, 403) and _tok:
            # Token de env invalido/expirado nao pode matar os planos
            # em silencio (repo publico): tenta sem Authorization.
            _h2 = {k: v for k, v in _h.items() if k != "Authorization"}
            _r = requests.get(_url, headers=_h2, timeout=10)
            log("[Planos] GET autenticado recusado; retry sem token "
                "status=%s" % _r.status_code)
        if _r.status_code != 200 or not _r.text \
                or len(_r.text) > 65536:
            log("[Planos] planos.json indisponivel status=%s "
                "bytes=%s" % (_r.status_code, len(_r.text or "")))
            return None
        return _r.text
    except Exception:
        return None


def _vigia_varredura_20min():
    """Uma rodada da varredura do vigia (20 min): garante a chave
    'leque' (so quando o B2 esta legivel e a chave falta — sem ela,
    dados.leque e sempre o legado), varre mercado+leque pelo modulo
    do vigia e, se houver algo importante, posta o job vigia_sugestao
    p/ a Muse validar. Sem LLM, sem escrita de varredura (so o
    resumo do job). Nunca levanta."""
    try:
        if _VIGIA_MOD is None or not _ponte_trade_ativa():
            return
        info = _leque_info_job()
        if info.get("origem") in ("legado", "desconhecido"):
            # LEQUE-R2: a chave 'leque' nunca foi escrita (o bot nao
            # a escreveu desde o deploy P1; com o B2 em 403 a origem
            # e "desconhecido", nao "legado"). Cria do zero quando
            # ausente nos dois lados (via R2, vaga 1 travada em
            # BTWUSDT); em erro de leitura nao faz nada (fail-open —
            # tenta de novo na proxima varredura).
            try:
                _estado, _dados, _criou = _leque_garantir_criar()
                if _criou:
                    info = _leque_info_job()
            except Exception:
                pass
        _planos = _vigia_planos_texto()
        _kw_planos = {}
        _cod = getattr(_VIGIA_MOD.varredura_leque_20min, "__code__", None)
        if _planos and _cod is not None and "planos" in _cod.co_varnames:
            _kw_planos = {"planos": _planos}
        # Noticia viva entra no vigia NA MESMA rodada (antes: sentimento
        # 20min separado, vigia cego p/ catalisador). Registro transitorio.
        if _cod is not None and "catalisadores" in _cod.co_varnames:
            _kw_planos["catalisadores"] = list(_SENTIMENTO_LIVE_REGISTROS)
        resumo = _VIGIA_MOD.varredura_leque_20min(
            _VIGIA_MOD.http_get_padrao, _leque_pares_cache(),
            info.get("origem") or "desconhecido", agora=time.time(),
            memoria=_VIGIA_VARREDURA_MEMORIA, **_kw_planos)
        # LEQUE-R2 (trava, b): registra QUANDO cada par foi analisado
        # nesta varredura (score fresco p/ a trava). So os pares
        # desta varredura ganham o ts de agora — score sem ts recente
        # e "desconhecido" e NAO libera a trava.
        try:
            _ts_v = time.time()
            _mapa_ts = _VIGIA_VARREDURA_MEMORIA.setdefault("score_fresco_ts", {})
            for _p in list((_VIGIA_VARREDURA_MEMORIA.get("ultimo_score") or {}).keys()):
                _mapa_ts[_p] = _ts_v
        except Exception:
            pass
        global _VIGIA_ULTIMA_VARREDURA_TS
        _VIGIA_ULTIMA_VARREDURA_TS = time.time()
        _seguro(_antecipacao_heartbeat_marcar, "vigia_varredura_ultima_ts")
        # Heartbeat: varredura SEMPRE posta prova (escaneados/mira),
        # mesmo sem candidato/mudanca/mira<=1%. Antes: importante=False
        # retornava em silencio e apos restart nenhum vigia aparecia.
        log("[Vigia20] escaneados=%s analisados=%s mira=%s candidatos=%s importante=%s" % (
            resumo.get("escaneados_n"), resumo.get("analisados_n"),
            len(resumo.get("mira") or []), len(resumo.get("candidatos") or []),
            bool(resumo.get("importante"))))
        candidatos = resumo.get("candidatos") or []
        mudancas = resumo.get("mudancas") or []
        # Bucket de 5min na chave: a dedup da ponte e de 30min por
        # chave_decisao (zeus_ponte_muse TIMEOUT_SEG); chave fixa do
        # candidato/mira calava TODA rodada seguinte por 30min e o
        # heartbeat nunca era escolhido (havia candidato). 15/12:
        # EUL 18:16 -> silencio ate 18:46. Bucket = job novo por
        # rodada, dedup so dentro da mesma rodada.
        _bucket = int(time.time()) // 300
        if candidatos:
            prim = candidatos[0]
            chave = "vigia_sugestao:%s:%s:%d" % (prim["par"], prim["lado"], _bucket)
            pedido = "vigia sugere %s %s p/ o leque" % (prim["par"], prim["lado"])
        elif resumo.get("mira") and not mudancas:
            m0m = resumo["mira"][0]
            chave = "vigia_sugestao:mira:%s:%s:%d" % (m0m["par"], m0m.get("lado"), _bucket)
            pedido = "vigia mira perto da zona %s %s" % (m0m["par"], m0m.get("lado"))
        elif not mudancas:
            chave = "vigia_sugestao:heartbeat:%d" % _bucket
            pedido = "vigia heartbeat escaneados mira"
        else:
            m0 = mudancas[0]
            if m0.get("tipo") == "virada_score":
                sinal = m0.get("lado") or "?"
            else:
                sinal = "+" if (m0.get("variacao_24h_pct") or 0) > 0 else "-"
            chave = "vigia_sugestao:mudanca:%s:%s:%d" % (m0["par"], sinal, _bucket)
            pedido = "vigia relata mudanca brusca em %s" % m0["par"]
        dados = {"motivo_tipo": resumo.get("motivo_tipo"),
                 "candidatos": candidatos, "mudancas": mudancas,
                 "leque": _leque_pares_cache(), "leque_info": info,
                 "escaneados_n": resumo.get("escaneados_n") or 0,
                 "universo_demo_n": resumo.get("universo_demo_n") or 0,
                 "sem_ticker_n": resumo.get("sem_ticker_n") or 0,
                 "analisados_n": resumo.get("analisados_n") or 0,
                 "falhas": resumo.get("falhas") or 0,
                 "top_movers": resumo.get("top_movers") or [],
                 "mira": resumo.get("mira") or [],
                 "gate_contagem": resumo.get("gate_contagem") or {},
                 "catalisadores_n": resumo.get("catalisadores_n") or 0}
        esc = _seguro(_ponte_trade_escrever, "vigia_sugestao", pedido,
                      chave, _vigia_sugestao_prompt(resumo, info), dados)
        if esc and esc.get("ok") and not esc.get("duplicado"):
            log("[Vigia20] job %s postado (%s)." % (esc.get("job_id"), pedido))
        else:
            # Silencio nunca: duplicado/erro/fila cheia aparece no log.
            log("[Vigia20] job NAO postado (%s): %s" % (pedido, esc))
    except Exception as e:
        log("[Vigia20] Erro na varredura: %s" % e)


def _vigia_acordar_pos_trade():
    """Acorda a thread do vigia p/ varredura imediata (trade fechou).
    Sem efeito se a ultima varredura foi ha menos de
    VIGIA_VARREDURA_MIN_INTERVALO_SEG (anti-spam: fechamento colado
    numa varredura nao varre duas vezes seguidas). Nunca levanta."""
    try:
        if time.time() - _VIGIA_ULTIMA_VARREDURA_TS < VIGIA_VARREDURA_MIN_INTERVALO_SEG:
            return
        _VIGIA_ACORDAR_EVENTO.set()
    except Exception:
        pass


def rotina_vigia_varredura():
    """Thread da varredura do vigia (20 min): trabalha primeiro,
    dorme depois (espelho de rotina_estudo). O sono e um wait no
    evento de fechamento: acabou um trade, o vigia acorda NA HORA
    e varre (ordem do Danilo 10/12) — sem esperar o proximo ciclo."""
    while True:
        try:
            _vigia_varredura_20min()
        except Exception as e:
            log("[Vigia20] Erro: %s" % e)
        _VIGIA_ACORDAR_EVENTO.clear()
        _VIGIA_ACORDAR_EVENTO.wait(VIGIA_VARREDURA_INTERVALO_SEG)


def _aprendizado_moeda_linha(simbolo):
    """Linha de aprendizado por moeda p/ o prompt do analista: desempenho da moeda
    (desempenho_moedas, da memória comum em cache) via peso_aprendizado_moeda do
    módulo de sentimento. "" sem amostra (n < 5) — o prompt não muda. Não decide
    nada sozinho: o portão determinístico é moeda_ruim em _avaliar_candidato; aqui
    o LLM só arbitra com o fato na mesa (mesmo padrão da linha de sentimento)."""
    if _SENTIMENTO_MOD is None:
        return ""
    dados = _estudos_comuns_cache_get()
    if not isinstance(dados, dict) or not dados:
        return ""
    _mult, motivo_apr = _SENTIMENTO_MOD.peso_aprendizado_moeda(simbolo, dados)
    if not motivo_apr:
        return ""
    # N1: motivo_apr já começa com "aprendizado {simbolo}: " — sem o
    # removeprefix a linha saía duplicada ("Aprendizado BTCUSDT:
    # aprendizado BTCUSDT: ...").
    motivo_apr = motivo_apr.removeprefix(f"aprendizado {simbolo}: ")
    return f"📊 Aprendizado {simbolo}: {motivo_apr}."


def _vigia_linha_prompt(simbolo):
    """Linha do vigia p/ o prompt do analista: o padrao de grafico
    mais recente do simbolo (vigia_padroes, ate 6h), lido da memoria
    comum pelo cache compartilhado (zero leituras novas no B2). ""
    sem sinal — o prompt nao muda. Nunca decide nada sozinho: o LLM
    so arbitra com o fato na mesa (mesmo padrao da linha de
    sentimento)."""
    try:
        if _VIGIA_MOD is None:
            return ""
        dados = _estudos_comuns_cache_get()
        if not isinstance(dados, dict) or not dados:
            return ""
        return _VIGIA_MOD.linha_vigia_prompt(simbolo, dados) or ""
    except Exception:
        return ""


def _watchlist_outros():
    """Demais vagas do leque (todas menos a primeira, que e o principal do ciclo)."""
    return list(_leque_pares_cache()[1:])[:WATCHLIST_MAX]


def _multi_ativo_ativo():
    """Execução multi-par: só com OPERAR_WATCHLIST=true, fora do modo de teste e com outros ativos na watchlist."""
    return OPERAR_WATCHLIST and not TESTE_AUTO_DEMO and bool(_watchlist_outros())


def _simbolos_operaveis():
    """Pares do leque (P1: as 2 vagas do grupo). Leque vazio/desconhecido:
    so BINANCE_SYMBOL (fallback fail-open — nao e ancora, e o ultimo recurso)."""
    pares = _leque_pares_cache()
    return list(pares) if pares else [BINANCE_SYMBOL]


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


def _calcular_quantidade_demo(saldo_usdt, preco, stop_pct=None, simbolo=None, margem_max_pct=None):
    """Tamanho por ORCAMENTO DE RISCO R (escada §3.1): notional = R / stop_pct, margem = notional / LEVERAGE.
    R normal = 0,08% do saldo (3,747 USDT a 4.684,79); chamada grande (veredito com margem_max_pct > 20,
    so com alta conviccao da ponte) = 0,30% do saldo (14,05). Teto DURO de margem por trade: 5%
    normal, 10% na chamada grande (NUNCA 20%). O risk-off (50%) aplica sobre o alvo E sobre o
    teto. Usa os filtros do proprio simbolo e confere a distancia de liquidacao. Retorna 0.0 se o
    notional minimo da Binance nao couber dentro do orcamento R."""
    f = _filtros_simbolo(simbolo)
    if f is None and simbolo:
        # Plano armado pode ser o primeiro caminho do par novo no leque:
        # sem carregar exchangeInfo aqui, _filtros_simbolo devolve None e
        # o sizing retorna 0 disfarcado de "saldo insuficiente" mesmo
        # com saldo alto (FHE 15/12). Carrega uma vez (cache 6h; falha
        # agenda retry em ~10 min) e segue fail-closed se nao vier.
        _seguro(carregar_filtros_exchange, False, simbolo)
        f = _filtros_simbolo(simbolo)
    if f is None or preco <= 0 or saldo_usdt <= 0:
        return 0.0
    min_notional, qty_dec = f["notional"], f["qty_dec"]
    alav = float(LEVERAGE)
    if stop_pct and stop_pct > 0:
        dist_liq_pct = 100.0 / alav - 1.0  # estimativa conservadora da distância até a liquidação (isolada)
        if stop_pct * LIQ_BUFFER_FATOR >= dist_liq_pct:
            return 0.0
    grande = bool(margem_max_pct and float(margem_max_pct) > 20)
    r_pct = RISCO_R_GRANDE_PCT if grande else RISCO_R_PCT
    fator_risco = _seguro(_fator_risco, saldo_usdt, margem_max_pct) or 1.0  # risk-off: 50% apos sequencia ruim
    risco_usdt = saldo_usdt * r_pct * fator_risco
    risco_usdt = min(risco_usdt, saldo_usdt * 0.004)  # teto 0,40%: limita, nao rejeita
    teto_margem_pct = MARGEM_GRANDE_MAX_PCT if grande else MAX_CAPITAL_PCT
    teto_notional = saldo_usdt * teto_margem_pct * alav * fator_risco
    if stop_pct and stop_pct > 0:
        notional_alvo = risco_usdt / (stop_pct / 100.0)
    else:
        notional_alvo = teto_notional
    notional = min(notional_alvo, teto_notional)
    if notional < min_notional:
        return 0.0
    fator = 10 ** qty_dec
    qtd = math.floor(notional / preco * fator) / fator
    if qtd * preco < min_notional:  # arredonda para cima só se ainda couber no orçamento R
        qtd = math.ceil(min_notional / preco * fator) / fator
        if qtd * preco > notional:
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
        if isinstance(ordem, dict):
            # Ledger/PnL (12/12): preserva a perna para fills por orderId.
            try:
                _exec_m = float(ordem.get("executedQty") or 0)
            except (TypeError, ValueError):
                _exec_m = 0.0
            ordem["_pernas"] = [{
                "tipo": "MARKET", "order_id": ordem.get("orderId"),
                "client_order_id": ordem.get("clientOrderId"),
                "status": ordem.get("status"), "qty_pedida": qtd,
                "qty_executada": _exec_m,
                "preco_medio": ordem.get("avgPrice"),
                "ts_exchange_ms": ordem.get("updateTime") or ordem.get("transactTime"),
            }]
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
        pernas = []  # Ledger/PnL (12/12): LIMIT e fallback MARKET são ordens distintas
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
                pernas.append({
                    "tipo": "LIMIT", "order_id": oid,
                    "client_order_id": st.get("clientOrderId"),
                    "status": st.get("status"), "qty_pedida": qtd,
                    "qty_executada": executado,
                    "preco_medio": st.get("avgPrice"),
                    "ts_exchange_ms": st.get("updateTime"),
                })
                if executado > 0:
                    _ordens_executadas_sessao += 1

        restante = math.floor(max(0.0, qtd - executado) * fator + 1e-9) / fator
        ok_m = False
        if restante > 0 and fallback_market:
            ordem_m, ok_m = enviar_ordem(lado, restante, reduce_only=reduce_only, simbolo=simbolo)
            if isinstance(ordem_m, dict):
                pernas.extend(ordem_m.get("_pernas") or [])
            if ok_m:
                executado += restante
                ordem = ordem_m
        completo = (restante <= 0) or ok_m
        ok = completo if reduce_only else executado > 0
        if isinstance(ordem, dict):
            ordem["_pernas"] = pernas
        return ordem, ok, executado




# ---------- Filtros reais do símbolo (tick, step, notional mínimo) ----------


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
        # Teto explícito também na exchange (12/12): o nível do stop
        # nunca fica abaixo de -effective_limit (convertido p/ % do
        # notional, já descontando o custo estimado de taxas p/ o
        # líquido não passar do teto). Trailing positivo não é tocado.
        _prior_ex, _cap_ex, _eff_ex = _limite_perda_efetivo(est, pos, simbolo)
        _notional_ex = abs(pos["qtd"]) * pos["entrada"]
        if _eff_ex and _notional_ex > 0 and nivel < 0:
            _lado_ex = "BUY" if direcao > 0 else "SELL"
            _nivel_min = -(_eff_ex / _notional_ex * 100.0) + _custo_total_taxas_pct(_lado_ex)
            if nivel < _nivel_min:
                log(f"[Proteção] Nível do stop {simbolo} limitado ao teto efetivo "
                    f"{_eff_ex:.4f} USDT: {nivel:+.3f}% -> {_nivel_min:+.3f}%.")
                nivel = _nivel_min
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
            log(f"[Proteção] {msg}")  # P0.5: sem mensagem por trade no Telegram (fica no log)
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


def _aplicar_stop_segurar_exchange(pos, simbolo, novo_stop_usdt, comp, teto, pnl=None):
    """Move o stop da Binance para o novo stop do SEGURAR (GRUPO_DECIDE §7.1; ressalva N1 da PR #91).

    O analista decide SEGURAR com um novo stop (USDT líquidos); o grupo (com o veto do gerente de
    risco) confirma; ESTA função executa a decisão na exchange. Devolve (movido, motivo, info) e
    nunca levanta: qualquer falha vira (False, motivo, info) com o stop antigo intocado — o SEGURAR
    continua valendo para o fechamento do bot (fail-safe) e a posição nunca fica sem stop.

    Regras:
    * sem novo stop (None) -> mantém o antigo;
    * novo stop abaixo do teto duro (-teto) -> recusa (o validar_segurar já barrou, aqui é defesa
      em profundidade — o mover nunca confia só no chamador);
    * preço do novo stop já passado pelo mark -> recusa (dispararia no ato; a guarda local fecha);
    * diferença menor que STOP_MOVE_STEP_PCT -> mantém (histerese, sem reemitir ordem a cada tick);
    * stop NOVO mais apertado (pct maior) -> delega ao _atualizar_stop_exchange (caminho só-sobe);
    * stop NOVO mais folgado (pct menor) -> caminho NOVO: coloca o novo ANTES de cancelar o antigo;
    * sem stop armado -> arma o stop do analista direto (nunca deixar a posição sem stop).
    "Subir/descer" é em % sobre a entrada (ver _pct_stop_liquido): pct maior = stop mais perto do
    mark, para LONG e SHORT. Quem decide o que é "melhor" é o grupo; o mover só executa dentro do
    teto duro.
    """
    info = {"simbolo": simbolo, "novo_stop_usdt": novo_stop_usdt}
    try:
        if not PROTECAO_EXCHANGE:
            return False, "proteção na exchange desligada; stop antigo mantido.", info
        if novo_stop_usdt is None:
            return False, "analista não trouxe novo stop; stop antigo mantido.", info
        try:
            novo_stop = float(novo_stop_usdt)
            teto_f = float(teto)
        except (TypeError, ValueError):
            return False, "novo stop inválido; stop antigo mantido.", info
        if novo_stop < -teto_f:
            return False, ("novo stop %+.2f USDT abaixo do teto duro (-%.2f USDT); "
                           "stop antigo mantido." % (novo_stop, teto_f)), info
        est = carregar_estado()
        ref = est.get(_k("stop_ex", simbolo))
        pct_novo = _pct_stop_liquido(pos, novo_stop, comp)
        if pct_novo is None:
            return False, "não foi possível converter o novo stop para %; stop antigo mantido.", info
        direcao = 1 if pos["qtd"] > 0 else -1
        px = _preco_nivel(pos["entrada"], direcao, pct_novo)
        if direcao * (pos["mark"] - px) <= 0:
            return False, "preço do novo stop já passado pelo mark; stop antigo mantido.", info
        atual = est.get(_k("stop_ex_pct", simbolo))
        try:
            atual = float(atual) if atual is not None else -float(est.get(_k("sl_pct", simbolo)) or STOP_MIN_PCT * 2)
        except (TypeError, ValueError):
            atual = -float(STOP_MIN_PCT * 2)
        info.update({"pct_atual": atual, "pct_novo": pct_novo,
                     "preco_novo": px, "stop_ex_antigo": ref})
        with _lock_ordens:
            if not ref:
                novo = _colocar_stop_exchange(direcao, px, simbolo)
                if not novo:
                    return False, "falha ao colocar o stop do SEGURAR na exchange; sem stop armado.", info
                _salvar_pos(simbolo, stop_ex=novo, stop_ex_pct=pct_novo)
                log(f"[Proteção] Stop do SEGURAR armado na Binance em {novo['preco']} ({pct_novo:+.2f}% sobre a entrada).")
                info.update({"stop_ex_novo": novo, "direcao": "armar"})
                return True, ("stop do SEGURAR armado na Binance em %s (%+.2f%% sobre a entrada)."
                              % (novo["preco"], pct_novo)), info
            if _SAIDA_MOD is not None:
                acao, motivo_dir = _SAIDA_MOD.decidir_mover_stop_segurar(atual, pct_novo, STOP_MOVE_STEP_PCT)
            elif pct_novo >= atual + STOP_MOVE_STEP_PCT:
                acao, motivo_dir = "subir", "novo stop acima do atual."
            elif pct_novo <= atual - STOP_MOVE_STEP_PCT:
                acao, motivo_dir = "descer", "novo stop abaixo do atual."
            else:
                acao, motivo_dir = "manter", "diferença menor que o passo mínimo."
            info["direcao"] = acao
            if acao == "manter":
                return False, motivo_dir, info
            if acao == "subir":
                ok = _atualizar_stop_exchange(pos, pct_novo, simbolo)
                if ok:
                    log(f"[Proteção] Stop de {simbolo} subido na Binance para o stop do SEGURAR ({pct_novo:+.2f}%).")
                    return True, "stop subido na Binance para %+.2f%% (%s)." % (pct_novo, motivo_dir), info
                return False, "falha ao subir o stop na exchange; stop antigo mantido.", info
            novo = _colocar_stop_exchange(direcao, px, simbolo)
            if not novo:
                return False, "falha ao colocar o novo stop na exchange; stop antigo mantido.", info
            _cancelar_ordem_protecao(ref, simbolo)
            _salvar_pos(simbolo, stop_ex=novo, stop_ex_pct=pct_novo)
            log(f"[Proteção] Stop de {simbolo} movido na Binance para {novo['preco']} ({pct_novo:+.2f}% sobre a entrada) — stop do SEGURAR (mais folga, dentro do teto).")
            info["stop_ex_novo"] = novo
            return True, ("stop movido na Binance para %s (%+.2f%% sobre a entrada; stop antigo %+.2f%%)."
                          % (novo["preco"], pct_novo, atual)), info
    except Exception as e:
        return False, "falha interna ao mover o stop (%s); stop antigo mantido." % e, info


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
    log(f"[Proteção] Posição {simbolo} encerrada na exchange: {motivo}.")  # P0.5: sem mensagem por trade no Telegram
    return motivo


_ultima_ordem_fechamento = {}  # símbolo -> {ordem, ok, motivo, ts} (ledger/PnL da saída)



def _fechamento_urgente(motivo):
    """STEP/BE: pnl ja recuou ate o stop — preco contra, maker GTX nao
    preenche e atrasa (XMR 15/12 16:53 fechar falhou, parcial so 65s
    depois, saida 16:55). Urgente = mercado direto. QUICK_TP mantem maker."""
    return str(motivo or "").startswith(
        ("Stop loss", "Stop móvel", "Reversão", "STOP_LOSS",
         "STEP_TRAILING_TP", "BREAKEVEN_STOP"))


def _parcial_devida(pnl_liquido, stop_liquido, r_usdt, parcial_feita):
    """Parcial 50% ja em 1,00R (escada rapida), so com pnl acima do stop.
    Se saida ja devida (pnl <= stop), parcial antes halva o stop
    (19,06->9,53 XMR) e atrasa o fechamento total: fecha tudo primeiro."""
    return bool(r_usdt and not parcial_feita
                and pnl_liquido >= 1.00 * r_usdt
                and pnl_liquido > stop_liquido)


def fechar_posicao(pos, motivo, simbolo=None):
    simbolo = simbolo or pos.get("simbolo") or BINANCE_SYMBOL
    lado_fecha = "SELL" if pos["qtd"] > 0 else "BUY"
    # Libera as ordens de proteção para não conflitar com o fechamento (reduce-only duplicado); rearma se falhar
    nivel_prev = carregar_estado().get(_k("stop_ex_pct", simbolo))
    _seguro(_limpar_ordens_protecao, False, simbolo)
    # L1 (agência P5/A1): BREAKEVEN_STOP e STEP_TRAILING_TP NÃO são urgentes — o preço está a favor
    # (degrau) ou no zero (trava); tentam maker primeiro (LIMIT reduce-only GTX por 4 s, fallback a
    # mercado). STOP_LOSS continua a mercado: é urgente e não pode esperar o livro.
    # Escada tocada = lucro recuando AGORA: mercado imediato, sem maker.
    # XMR 15/12: esperar maker/analista devolveu o pico antes de fechar.
    quick_maker = SAIDA_MAKER_QUICK_TP_SEG > 0 and motivo.startswith("QUICK_TP")
    urgente = _fechamento_urgente(motivo) \
        or (motivo.startswith("QUICK_TP") and not quick_maker)
    if (SAIDA_LIMIT_NAO_URGENTE and not urgente) or quick_maker:
        # BE / degrau / QUICK_TP (preço a favor ou no zero) / tempo máximo: tenta maker primeiro; o resto vai a mercado para garantir o fechamento
        ordem, ok, _q = enviar_ordem_limit(lado_fecha, abs(pos["qtd"]), reduce_only=True, fallback_market=True,
                                           espera_seg=(SAIDA_MAKER_QUICK_TP_SEG if quick_maker else 6), simbolo=simbolo)
    else:
        ordem, ok = enviar_ordem(lado_fecha, abs(pos["qtd"]), reduce_only=True, simbolo=simbolo)
    _ultima_ordem_fechamento[simbolo] = {"ordem": ordem, "ok": ok,
                                         "motivo": motivo, "ts": time.time()}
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
_saida_vivo_cache = {"ts": 0.0, "dados": None}  # posicoes_abertas.json (Fase B), 1 leitura/60 s
_saida_em_consulta = {}  # símbolo -> ts do início da consulta ao analista (evita reconsulta)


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


# ================= LEDGER APPEND-ONLY + PnL REALIZADO (12/12) =================
# Desenho do Manos (issue #157): cada evento vira objeto imutável em
# trades/<trade_id>/<event_id>.json via b2_salvar (B2 + espelho R2
# best-effort). Emissão SEMPRE depois de executar e best-effort absoluto:
# falha de escrita nunca bloqueia nem atrasa entrada/saída. PnL realizado
# vem dos fills por orderId; consulta que falha = pendente, NUNCA o PnL
# marcado da posição copiado como realizado (bug da parcial do AT).

def _ledger_trade_id(simbolo, est=None):
    """trade_id da posição: o guardado na entrada; posição anterior a este
    módulo deriva do entrada_ts (estável entre restarts)."""
    est = est if isinstance(est, dict) else carregar_estado()
    tid = est.get(_k("ledger_trade_id", simbolo))
    if tid:
        return tid
    if _LEDGER_MOD is not None:
        return _LEDGER_MOD.trade_id_legado(simbolo, est.get(_k("entrada_ts", simbolo)))
    return "%s-legado" % simbolo


def _ledger_emitir(evento, simbolo, chave_idempotencia, trade_id=None, **kw):
    """Emite um evento do ledger. Nunca levanta; sem módulo, é no-op."""
    if _LEDGER_MOD is None:
        return False
    try:
        tid = trade_id or _ledger_trade_id(simbolo)
        ev = _LEDGER_MOD.montar_evento(evento, tid, simbolo, chave_idempotencia, **kw)
        return _LEDGER_MOD.emitir(b2_salvar, ev, log_fn=log)
    except Exception as e:
        log("[Ledger] erro ao montar evento %s %s: %s" % (evento, simbolo, e))
        return False


def _fills_da_ordem(simbolo, order_id):
    """Fills de UMA ordem. None = consulta falhou (distinto de lista vazia:
    quem chama trata None como PnL pendente, nunca como zero)."""
    if not order_id:
        return None
    r = binance_request("GET", "/fapi/v1/userTrades",
                        {"symbol": simbolo, "orderId": order_id, "limit": 200})
    return r if isinstance(r, list) else None


def _pernas_da_ordem(ordem):
    if isinstance(ordem, dict):
        pernas = ordem.get("_pernas")
        if isinstance(pernas, list) and pernas:
            return pernas
        if ordem.get("orderId"):
            try:
                executado = float(ordem.get("executedQty") or 0)
            except (TypeError, ValueError):
                executado = 0.0
            return [{"tipo": ordem.get("type"), "order_id": ordem.get("orderId"),
                     "client_order_id": ordem.get("clientOrderId"),
                     "status": ordem.get("status"), "qty_pedida": None,
                     "qty_executada": executado,
                     "preco_medio": ordem.get("avgPrice"),
                     "ts_exchange_ms": ordem.get("updateTime")}]
    return []


def _pnl_realizado_das_pernas(simbolo, pernas):
    """PnL realizado (fills) das pernas que executaram. Pendente se o
    módulo faltar, se alguma consulta de fills falhar ou se a ordem
    executou mas os fills ainda não apareceram — nunca copia marcado."""
    pendente = {"status": "pendente", "pnl_realizado_bruto_usdt": None,
                "comissao_usdt": None, "comissao_outro_ativo": None,
                "pnl_realizado_liquido_usdt": None, "qty_executada": None,
                "preco_medio": None, "fills": []}
    if _LEDGER_MOD is None:
        return pendente
    executadas = [p for p in (pernas or [])
                  if p.get("order_id") and float(p.get("qty_executada") or 0) > 0]
    if not executadas:
        return _LEDGER_MOD.pnl_de_fills([])
    fills = []
    for p in executadas:
        f = _fills_da_ordem(simbolo, p["order_id"])
        if not f:  # None (falha) ou [] (ainda não visível): pendente
            return pendente
        fills.extend(f)
    return _LEDGER_MOD.pnl_de_fills(fills)


def _ledger_registrar_ordem(contexto, simbolo, lado, ordem, trade_id=None,
                            job_id=None, pnl_marcado=None, pnl=None):
    """ACK + fills/status de cada perna (entrada/parcial/saída). ACK só é
    ordem aceita; sem status conhecido, UNKNOWN/RECONCILIATION_REQUIRED.
    ``pnl`` (dict de _pnl_realizado_das_pernas) entra no evento de fills."""
    if _LEDGER_MOD is None:
        return
    pernas = _pernas_da_ordem(ordem)
    if not pernas:
        _ledger_emitir(contexto + "_ordem", simbolo,
                       "sem-order-id:%s" % int(time.time()),
                       trade_id=trade_id, job_id=job_id, lado=lado,
                       status="UNKNOWN/RECONCILIATION_REQUIRED",
                       motivo="resposta da exchange sem orderId: %s" % str(ordem)[:160],
                       pnl_marcado_liquido_posicao_usdt=pnl_marcado)
        return
    for p in pernas:
        status = _LEDGER_MOD.status_ordem_ledger(p.get("status"), p.get("qty_executada"))
        ts_ex = None
        if p.get("ts_exchange_ms"):
            ts_ex = _LEDGER_MOD._iso_utc(float(p["ts_exchange_ms"]) / 1000.0)
        comum = dict(trade_id=trade_id, job_id=job_id, lado=lado,
                     order_id=p.get("order_id"),
                     client_order_id=p.get("client_order_id"),
                     qty_pedida=p.get("qty_pedida"),
                     qty_executada=p.get("qty_executada"),
                     preco_medio=p.get("preco_medio"),
                     ts_exchange_utc=ts_ex,
                     extras={"contexto": contexto, "tipo_ordem": p.get("tipo")})
        _ledger_emitir(contexto + "_ordem_ack", simbolo,
                       "ack:%s" % p.get("order_id"), status="ACK", **comum)
        if float(p.get("qty_executada") or 0) > 0:
            fills = (pnl or {}).get("fills") or []
            fills_perna = [f for f in fills
                           if str(f.get("order_id")) == str(p.get("order_id"))]
            _ledger_emitir(
                contexto + "_fills", simbolo, "fills:%s" % p.get("order_id"),
                status=status, fills=fills_perna,
                realized_pnl_usdt=(pnl or {}).get("pnl_realizado_bruto_usdt"),
                comissao_usdt=(pnl or {}).get("comissao_usdt"),
                comissao_outro_ativo=(pnl or {}).get("comissao_outro_ativo"),
                pnl_status=(pnl or {}).get("status"),
                pnl_marcado_liquido_posicao_usdt=pnl_marcado, **comum)
        elif status != "ACK":
            _ledger_emitir(contexto + "_ordem_status", simbolo,
                           "status:%s:%s" % (p.get("order_id"), status),
                           status=status, **comum)


def _inicio_posicao_ms(est, simbolo):
    envio = float(est.get(_k("entrada_envio_ts", simbolo)) or 0)
    if envio > 0:
        t = envio
    else:
        ent = float(est.get(_k("entrada_ts", simbolo)) or 0)
        t = (ent - (LIMIT_ESPERA_SEG + 60)) if ent > 0 else (time.time() - 3600)
    return int((t - 2) * 1000)


def _trade_key_atual(est, simbolo):
    """Identidade imutável do trade aberto: ledger_trade_id gravado na
    entrada; fallback entrada_ts (posição anterior ao ledger). None sem
    identidade comprovável — nunca inventar chave."""
    tid = est.get(_k("ledger_trade_id", simbolo))
    if tid:
        return str(tid)
    try:
        ent = float(est.get(_k("entrada_ts", simbolo)) or 0)
    except (TypeError, ValueError):
        ent = 0.0
    return "entrada_ts:%s" % ent if ent > 0 else None


def _limite_perda_efetivo(est, pos, simbolo):
    """(prior_limit, cap_usdt, effective_limit) em USDT, todos >= 0.

    prior_limit = max(teto_pct, R) — regra vigente, NÃO vira min():
    o teto legado (MAX_PERDA_NOTIONAL_PCT do notional) sozinho
    truncaria o stop por ATR. cap_usdt = 0,40% do saldo gravado na
    entrada (snapshot; mesmo valor após restart). effective =
    min(prior, cap) quando há cap; sem cap (posição legada),
    effective = prior — comportamento atual idêntico."""
    notional = abs(float(pos["qtd"])) * float(pos["entrada"])
    teto_pct = notional * MAX_PERDA_NOTIONAL_PCT / 100.0 if MAX_PERDA_NOTIONAL_PCT else 0.0
    r_usdt = _risco_r_posicao(est, simbolo, pos)
    prior = max(teto_pct, r_usdt) if r_usdt else teto_pct
    try:
        cap = float(est.get(_k("cap_usdt", simbolo)) or 0.0)
    except (TypeError, ValueError):
        cap = 0.0
    if cap > 0:
        return prior, cap, min(prior, cap) if prior > 0 else cap
    return prior, None, prior


def _registrar_stop_estado(evento, simbolo, extras):
    """Evento STOP_STATE_* no ledger, best-effort absoluto: falha de
    escrita nunca bloqueia nem atrasa a vigília."""
    try:
        log("[Stop] %s %s %s" % (evento, simbolo, extras))
    except Exception:
        pass
    _seguro(_ledger_emitir, evento, simbolo,
            "%s:%s" % (evento, extras.get("trade_key_nova") or extras.get("trade_key")),
            status=evento, motivo=str(extras)[:400], extras=extras)


def _garantir_estado_degraus(pos, simbolo):
    """Inicializa uma vez por posição: taxa de entrada realmente paga, stop_liquido_atual e ultimo_degrau_armado.
    O stop inicial e o da estrategia (sl_pct = 2xATR15m sobre o notional) e vale por inteiro (= -R, escada §3);
    o teto de perda por trade (R em USDT) e aplicado na vigilia, nao aqui. MAX_STOP_MULTIPLIER fica vestigial.

    Stop amarrado ao trade (12/12, desenho Manos): o estado do stop
    carrega stop_trade_key (ledger_trade_id; fallback entrada_ts).
    - Chave persistida DIFERENTE da atual numa entrada nova: o estado
      é de outro trade — reinicializa stop inicial/atual = -R e
      registra STOP_STATE_RECONCILED com os valores descartados.
    - Mesma chave: só há incompatibilidade se o stop INICIAL imutável
      divergir de -R por > US$ 0,000001; o stop atual (trailing
      legítimo, parcial) nunca é comparado nem recuado.
    - Sem chave ou divergência no mesmo trade: registra anomalia e
      preserva o stop mais protetor — nunca reinicializa ampliando a
      perda, nunca afrouxa stop de trade existente."""
    est = carregar_estado()
    chave_atual = _trade_key_atual(est, simbolo)
    chave_stop = est.get(_k("stop_trade_key", simbolo))
    chave_stop = str(chave_stop) if chave_stop else None
    stop_atual = est.get(_k("stop_liquido_atual", simbolo))
    taxa_ok = est.get(_k("taxa_entrada_usdt", simbolo)) is not None
    qtd = abs(pos["qtd"])
    notional = qtd * pos["entrada"]
    sl = float(est.get(_k("sl_pct", simbolo)) or STOP_MIN_PCT * 2)
    r_esperado = _risco_r_posicao(est, simbolo, pos) or (notional * sl / 100.0)

    if stop_atual is not None and chave_atual and chave_stop and chave_stop != chave_atual:
        # Entrada comprovadamente nova com estado de outro trade.
        stop_novo = -round(notional * sl / 100.0, 6)
        _registrar_stop_estado("STOP_STATE_RECONCILED", simbolo, {
            "trade_key_antiga": chave_stop, "trade_key_nova": chave_atual,
            "r_esperado_usdt": round(r_esperado, 6),
            "stop_inicial_descartado": est.get(_k("stop_liquido_inicial", simbolo)),
            "stop_atual_descartado": stop_atual,
            "ultimo_degrau_descartado": est.get(_k("ultimo_degrau_armado", simbolo)),
            "stop_inicial_novo": stop_novo})
        _salvar_pos(simbolo, stop_liquido_atual=stop_novo,
                    stop_liquido_inicial=stop_novo, ultimo_degrau_armado=0,
                    stop_trade_key=chave_atual, stop_anomalia_key=None)
        est = carregar_estado()
        stop_atual = stop_novo
        if taxa_ok:
            return est
    elif stop_atual is not None and taxa_ok:
        inicial = est.get(_k("stop_liquido_inicial", simbolo))
        divergente = (inicial is None
                      or abs(float(inicial) - (-r_esperado)) > 0.000001)
        if chave_atual and chave_stop == chave_atual and not divergente:
            return est
        # Sem chave comprovável ou inicial divergente no mesmo trade:
        # anomalia (1x por chave) + stop mais protetor, sem afrouxar.
        if est.get(_k("stop_anomalia_key", simbolo)) != (chave_atual or "sem-chave"):
            _registrar_stop_estado("STOP_STATE_ANOMALY", simbolo, {
                "trade_key": chave_atual, "stop_trade_key": chave_stop,
                "r_esperado_usdt": round(r_esperado, 6),
                "stop_inicial_persistido": inicial,
                "stop_atual_persistido": stop_atual})
        protetor_atual = max(float(stop_atual), -r_esperado)
        protetor_inicial = (max(float(inicial), -r_esperado)
                            if inicial is not None else protetor_atual)
        _salvar_pos(simbolo,
                    stop_liquido_atual=round(protetor_atual, 6),
                    stop_liquido_inicial=round(protetor_inicial, 6),
                    stop_trade_key=chave_atual or chave_stop,
                    stop_anomalia_key=chave_atual or "sem-chave")
        return carregar_estado()

    taxa_ent = est.get(_k("taxa_entrada_usdt", simbolo))
    if taxa_ent is None:
        lado_ent = "BUY" if pos["qtd"] > 0 else "SELL"
        _q, _p, com = _resumo_fills(_fills_desde(simbolo, _inicio_posicao_ms(est, simbolo)), lado_ent)
        taxa_ent = com if com > 0 else notional * (
            TAXA_MAKER_PCT if ENTRADA_LIMIT else (TAXA_TAKER_PCT + SLIPPAGE_PCT)) / 100.0
    stop_liq = est.get(_k("stop_liquido_atual", simbolo))
    if stop_liq is None:
        # Escada §3: o stop E 2xATR15m (sl_pct) e vale por inteiro — stop_liq = -R. O min() antigo
        # truncava SEMPRE pelo teto (0,80% do notional < sl): o stop por ATR nunca valia. O teto de
        # perda por trade continua valendo em USDT (= R) na vigilia e no kill-switch.
        stop_liq = -(notional * sl / 100.0)
    entrada_ts = float(est.get(_k("entrada_ts", simbolo)) or 0) or time.time()
    _salvar_pos(
        simbolo,
        taxa_entrada_usdt=round(float(taxa_ent), 6),
        stop_liquido_atual=round(float(stop_liq), 6),
        stop_liquido_inicial=round(float(stop_liq), 6),
        ultimo_degrau_armado=int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0),
        entrada_ts=entrada_ts,
        stop_trade_key=chave_atual,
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


def avaliar_degraus(pnl_liquido, stop_liquido_atual, ultimo_degrau_armado, step=None, buffer=None):
    """Para o maior N >= 1 com pnl_liquido >= N*STEP + BUFFER e N > ultimo_degrau_armado: arma o degrau N e sobe o
    stop para N*STEP (nunca recua). Retorna (stop_liquido_atual, ultimo_degrau_armado). step/buffer sao os
    degraus EM R (padrao 1,00R/0,10R via _escala_degraus; apos a parcial de 50% (L2) valem a metade).
    Sem step/buffer explicitos, cai no legado em USDT (2,00/0,20)."""
    step = STEP_SIZE_USDT if step is None else step
    buffer = STEP_BUFFER_USDT if buffer is None else buffer
    n = int(math.floor((pnl_liquido - buffer) / step + 1e-9))
    if n >= 1 and n > ultimo_degrau_armado:
        return max(stop_liquido_atual, n * step), n
    return stop_liquido_atual, ultimo_degrau_armado


def _risco_r_posicao(est, simbolo, pos=None):
    """R (orcamento de risco, USDT) da posicao: risco_r_usdt guardado na entrada; fallback p/
    posicoes abertas antes desta versao: notional x sl_pct. Sem dado nenhum, devolve None (o
    chamador usa o legado em USDT)."""
    try:
        r = float(est.get(_k("risco_r_usdt", simbolo)) or 0.0)
    except (TypeError, ValueError):
        r = 0.0
    if r > 0:
        return r
    try:
        sl = float(est.get(_k("sl_pct", simbolo)) or 0.0)
        if pos and sl > 0:
            return abs(float(pos["qtd"])) * float(pos["entrada"]) * sl / 100.0
    except (TypeError, ValueError, KeyError):
        pass
    return None


def _escala_degraus(est, simbolo, pos=None):
    """(step, buffer) dos degraus EM R (escada §3.3): degrau 1,00R, folga 0,10R — o degrau 1 arma em
    1,10R, onde acontece a parcial de 50%. Apos a parcial (L2), a metade restante rende metade do
    pnl por movimento — os degraus escalam junto (x fracao restante). Sem R conhecido (posicao
    pre-PR sem estado), cai no legado em USDT (2,00/0,20)."""
    fator = float(est.get(_k("parcial_fator", simbolo)) or 1.0)
    r_usdt = _risco_r_posicao(est, simbolo, pos)
    if r_usdt is None or r_usdt <= 0:
        return STEP_SIZE_USDT * fator, STEP_BUFFER_USDT * fator
    return 1.00 * r_usdt * fator, 0.10 * r_usdt * fator


def decidir_saida_degraus(pnl_liquido, stop_liquido_atual, r_usdt=None):
    """Código do motivo de saída (ou None): QUICK_TP, STEP_TRAILING_TP (stop > 0), BREAKEVEN_STOP (trava de empate)
    ou STOP_LOSS. Com r_usdt (escada §3.3), a trava de empate e 0,25R; sem ele, o legado em USDT (BE_STOP_USDT)."""
    if QUICK_TP_CAP_USDT and pnl_liquido >= QUICK_TP_CAP_USDT:
        return "QUICK_TP"
    if pnl_liquido <= stop_liquido_atual:
        if stop_liquido_atual > 0:
            return "STEP_TRAILING_TP"
        be_stop = 0.25 * r_usdt if r_usdt else BE_STOP_USDT
        if BE_GATILHO_USDT and abs(stop_liquido_atual - be_stop) < 1e-6:
            return "BREAKEVEN_STOP"
        return "STOP_LOSS"
    return None


def _stop_protecao_1r(pnl_liquido, stop_atual, r_usdt, fator=1.0):
    """Trailing calibrado progressivo (Danilo 15/12: devolver menos pico
    sem tomar stop no ruido). XMR: pico +23,75 (1,69R, R=14,04) fechou
    +15,56: devolveu 8,19=0,58R com recuo 0,50R + atraso. BARD: pico
    +5,7 nunca armou (protecao so >=1R) e virou -8,55. Agora arma em
    0,75R e o recuo aperta com o lucro: 0,75-1,5R -> 0,40R; 1,5-2R ->
    0,30R; >=2R -> 0,25R. Em preco (stop 1,5%): 0,40R=0,60% (~0,9x
    ATR5m XMR 0,66%), 0,30R=0,45%: acima do ruido de tick, abaixo dos
    0,75% antigos. Histerese 0,03R. Apos parcial, fator escala o R."""
    if not r_usdt:
        return stop_atual
    r_eff = r_usdt * (fator or 1.0)
    if pnl_liquido >= 0.75 * r_eff:
        faixa = pnl_liquido / r_eff
        recuo = 0.40 if faixa < 1.5 else 0.30 if faixa < 2.0 else 0.25
        candidato = pnl_liquido - recuo * r_eff
        if candidato >= stop_atual + 0.03 * r_eff:
            return candidato
    return stop_atual



def _escada_evento_devido(stop_novo, r_usdt, ultimo_reportado):
    """Prova viva da escada: evento quando stop cruza faixa de 0,25R
    acima de 1R (ex.: stop 15,8 com R=14,04 -> faixa 4). Sem evento,
    stop interno/exchange era invisivel (XMR 15/12: Danilo sem prova)."""
    if not r_usdt or stop_novo is None:
        return None
    faixa = int(stop_novo // (0.25 * r_usdt))
    if stop_novo >= r_usdt and faixa > int(ultimo_reportado or 0):
        return faixa
    return None


def _fechar_parcial_50(pos, simbolo, pnl_liquido):
    """L2 (agência P5 — parcial): ao tocar o degrau 1 (+1,10R líquidos), realiza 50% da posição
    via maker-first (LIMIT reduce-only GTX por SAIDA_MAKER_QUICK_TP_SEG, fallback a mercado) e escala
    os stops pela metade restante (stop líquido e taxa de entrada x fração restante; degraus passam a
    0,50/0,05). O resto segue na escada; a parcial NÃO fecha o trade. O stop espelhado na exchange é
    closePosition, então continua válido para a metade restante sem rearme. Retorna True se executou
    alguma quantidade (a escala usa a fração realmente restante, não 0,5 presumido)."""
    est = carregar_estado()
    if est.get(_k("parcial_50_feita", simbolo)):
        return False
    qtd_total = abs(pos["qtd"])
    f = _filtros_simbolo(simbolo)
    if f is None:
        carregar_filtros_exchange(True, simbolo)
        f = _filtros_simbolo(simbolo)
    if f is None or qtd_total <= 0:
        log(f"[Parcial] BLOQUEADA {simbolo}: filtros indisponiveis qtd={qtd_total}")
        _seguro(_ponte_trade_evento, "erro", {
            "simbolo": simbolo, "motivo": "parcial 50% bloqueada: filtros indisponiveis",
            "pnl_usdt": None, "pnl_status": "marcado",
            "pnl_marcado_liquido_posicao_usdt": pnl_liquido})
        return False
    fator = 10 ** f["qty_dec"]
    qtd_parcial = math.floor(qtd_total * 0.5 * fator + 1e-9) / fator
    if qtd_parcial <= 0 or qtd_total - qtd_parcial <= 0:
        return False
    lado_fecha = "SELL" if pos["qtd"] > 0 else "BUY"
    # Parcial trava lucro: mercado imediato (maker esperava e o pico sumia).
    ordem, ok = enviar_ordem(lado_fecha, qtd_parcial, reduce_only=True, simbolo=simbolo)
    executado = qtd_parcial if ok else 0
    if executado <= 0:
        log(f"[Parcial] Falha ao realizar 50% de {simbolo} (pnl marcado {pnl_liquido:+.2f}): {ordem}")
        _seguro(_ponte_trade_evento, "erro", {
            "simbolo": simbolo, "motivo": "parcial 50% falhou: %s" % str(ordem)[:120],
            "pnl_usdt": None, "pnl_status": "marcado",
            "pnl_marcado_liquido_posicao_usdt": pnl_liquido})
        _seguro(_ledger_emitir, "erro_execucao", simbolo,
                "parcial-falhou:%s" % int(time.time()), lado=lado_fecha,
                status="ERRO", motivo="parcial 50%% falhou: %s" % str(ordem)[:160],
                pnl_marcado_liquido_posicao_usdt=pnl_liquido)
        return False
    fracao_restante = max(0.0, (qtd_total - executado) / qtd_total)
    stop_atual = float(est.get(_k("stop_liquido_atual", simbolo)) or 0.0)
    taxa_ent = float(est.get(_k("taxa_entrada_usdt", simbolo)) or 0.0)
    _salvar_pos(simbolo,
                stop_liquido_atual=round(stop_atual * fracao_restante, 6),
                taxa_entrada_usdt=round(taxa_ent * fracao_restante, 6),
                parcial_50_feita=True,
                parcial_fator=fracao_restante)
    # PnL da parcial (12/12): realizado vem dos fills por orderId (LIMIT e
    # fallback MARKET são pernas distintas); o pnl_liquido recebido é o
    # MARCADO da posição inteira e vai separado — nunca como realizado.
    # Consulta de fills que falha = pendente (null), nunca copia o marcado.
    pnl_real = _pnl_realizado_das_pernas(simbolo, _pernas_da_ordem(ordem))
    # P0.5: sem mensagem por trade no Telegram (o log abaixo ja registra); o relato vai a CEO (P0.4).
    _seguro(_ponte_trade_evento, "parcial", {
        "simbolo": simbolo, "qtd_executado": executado,
        "pnl_usdt": pnl_real["pnl_realizado_liquido_usdt"],
        "pnl_status": pnl_real["status"],
        "pnl_realizado_bruto_usdt": pnl_real["pnl_realizado_bruto_usdt"],
        "comissao_usdt": pnl_real["comissao_usdt"],
        "pnl_marcado_liquido_posicao_usdt": pnl_liquido,
        "fracao_restante": fracao_restante, "stop_usdt": stop_atual * fracao_restante})
    _seguro(_ledger_registrar_ordem, "parcial", simbolo, lado_fecha, ordem,
            pnl_marcado=pnl_liquido, pnl=pnl_real)
    _real_txt = ("%+.2f" % pnl_real["pnl_realizado_liquido_usdt"]
                 if pnl_real["pnl_realizado_liquido_usdt"] is not None else "pendente")
    log(f"[Parcial] 50% de {simbolo} realizados ({executado} @ realizado {_real_txt}, "
        f"marcado da posição {pnl_liquido:+.2f}); "
        f"stop {stop_atual:+.2f} -> {stop_atual * fracao_restante:+.2f}.")
    return True




def vigiar_posicao_rapida(pos, simbolo=None):
    """Vigília de 3s (sem LLM): lucro líquido real, degraus do trailing e saída imediata a mercado.
    Retorna a decisão (dict) se fechou, None caso contrário."""
    simbolo = simbolo or (pos.get("simbolo") if isinstance(pos, dict) else None) or BINANCE_SYMBOL
    if not pos or pos["entrada"] <= 0:
        return None
    _be_armado = False  # P0.4: breakeven armado neste tick (o relato vai fora do lock)
    _be_dados = {}
    _escada_dados = None
    with _lock_ordens:
        est = _garantir_estado_degraus(pos, simbolo)
        pnl, comp = calcular_pnl_liquido(pos, simbolo, est)
        stop = float(est.get(_k("stop_liquido_atual", simbolo)))
        ult = int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0)
        # Escada §3.3: degraus em R (1,00R/0,10R); o R da posicao vem da entrada (fallback: notional x sl_pct).
        r_usdt = _risco_r_posicao(est, simbolo, pos)
        passo, folga = _escala_degraus(est, simbolo, pos)
        stop_novo, ult_novo = avaliar_degraus(pnl, stop, ult, passo, folga)
        _stop_prot = _stop_protecao_1r(pnl, stop_novo, r_usdt, float(est.get(_k("parcial_fator", simbolo)) or 1.0))
        if _stop_prot > stop_novo:
            stop_novo = _stop_prot
        lado = "LONG" if pos["qtd"] > 0 else "SHORT"
        titulo = f"degrau {ult_novo} armado"
        # Teto de perda por trade EM USDT e R (escada §3): o maior entre o R da posicao e a regra
        # legada (0,80% do notional). A regra legada sozinha daria ~1-2 USDT com o tamanho por R
        # e truncaria o stop — o teto em USDT nao muda (3,747 normal / 14,05 na grande).
        # Teto explícito (12/12): prior = max(teto_pct, R) como sempre;
        # cap_usdt (0,40% do saldo na entrada) só aperta por cima:
        # effective = min(prior, cap). Sem cap (legada), idêntico.
        _prior, _cap, teto = _limite_perda_efetivo(est, pos, simbolo)
        if teto and stop_novo < -teto:
            stop_novo, titulo = -teto, "stop inicial limitado ao teto de perda"
        # Trava de empate em R (escada §3.3): arma em +0,50R, trava em +0,25R. Sem R conhecido,
        # o legado em USDT (BE_GATILHO_USDT/BE_STOP_USDT). BE_GATILHO_USDT=0 continua desligando.
        be_gatilho = 0.40 * r_usdt if r_usdt else BE_GATILHO_USDT
        be_stop = 0.20 * r_usdt if r_usdt else BE_STOP_USDT
        if (BE_GATILHO_USDT and ult_novo == 0 and pnl >= be_gatilho and stop_novo < be_stop - 1e-6):  # tolerancia: stop salvo round(...,6) pode ficar 5e-7 abaixo do be_stop e rearmar todo tick (spam ponte seq18+)
            stop_novo, titulo = be_stop, "trava de empate armada"
            _be_armado = True  # P0.4: o relato vai fora do lock
            _be_dados = {"simbolo": simbolo, "lado": lado, "pnl_usdt": None,
                         "pnl_status": "marcado",
                         "pnl_marcado_liquido_posicao_usdt": pnl,
                         "stop_usdt": be_stop, "r_usdt": r_usdt}
        # L2 — parcial de 50% no degrau 1 (+1,10 USDT líquidos): só na primeira vez que o degrau 1
        # arma (ult 0 -> >= 1). Se executar, recalcula pnl/stop contra a metade restante.
        # Parcial por NIVEL, nao por transicao de degrau: se a 1a tentativa
        # falhar (ou restart apos degrau salvo), tenta de novo enquanto
        # pnl >= 1,10R e a parcial nao constar feita. Antes: ult salvo >=1
        # matava a parcial para sempre.
        if _parcial_devida(pnl, stop_novo, r_usdt,
                           est.get(_k("parcial_50_feita", simbolo))):
            if _seguro(_fechar_parcial_50, pos, simbolo, pnl):
                pos = _posicao_detalhe(simbolo) or pos
                est = carregar_estado()
                pnl, comp = calcular_pnl_liquido(pos, simbolo, est)
                stop = float(est.get(_k("stop_liquido_atual", simbolo)) or 0.0)
                ult = int(est.get(_k("ultimo_degrau_armado", simbolo)) or 0)
                passo, folga = _escala_degraus(est, simbolo, pos)
                stop_novo, ult_novo = avaliar_degraus(pnl, stop, ult, passo, folga)
                _stop_prot = _stop_protecao_1r(
                    pnl, stop_novo, r_usdt,
                    float(est.get(_k("parcial_fator", simbolo)) or 1.0))
                if _stop_prot > stop_novo:
                    stop_novo = _stop_prot
        _faixa_esc = _escada_evento_devido(
            stop_novo, r_usdt, est.get(_k("escada_faixa_reportada", simbolo)))
        if _faixa_esc is not None:
            _escada_dados = {"simbolo": simbolo, "lado": lado,
                             "pnl_usdt": None, "pnl_status": "marcado",
                             "pnl_marcado_liquido_posicao_usdt": pnl,
                             "stop_usdt": round(stop_novo, 6), "r_usdt": r_usdt,
                             "degrau": ult_novo,
                             "parcial_50_feita": bool(est.get(_k("parcial_50_feita", simbolo))),
                             "motivo": "escada stop armado"}
            _salvar_pos(simbolo, escada_faixa_reportada=_faixa_esc)
        if ult_novo != ult or stop_novo != stop:
            _salvar_pos(simbolo, stop_liquido_atual=round(stop_novo, 6), ultimo_degrau_armado=ult_novo)
            msg = (f"🪜 Zeus {lado} {simbolo}: {titulo} — pnl líquido {pnl:+.2f} USDT, "
                   f"stop líquido em {stop_novo:+.2f} USDT")
            log(f"[Degraus] {msg}")  # P0.5: sem mensagem por trade no Telegram (fica no log)
        _info_vigia[simbolo] = {
            "lado": lado, "qtd": abs(pos["qtd"]), "entrada": pos["entrada"], "mark": pos["mark"],
            "pnl_liquido": pnl, "stop_liquido_atual": stop_novo, "ultimo_degrau_armado": ult_novo,
            "pico_pnl": max(float((_info_vigia.get(simbolo) or {}).get("pico_pnl", pnl)), pnl),
            "entrada_ts": float(est.get(_k("entrada_ts", simbolo)) or 0),
            "envio_ts": float(est.get(_k("entrada_envio_ts", simbolo)) or 0), "ts": time.time(),
        }
        if time.time() - _ultimo_log_vigia.get(simbolo, 0.0) >= 60:
            _ultimo_log_vigia[simbolo] = time.time()
            log(f"[Vigília] {simbolo} {lado} mark {pos['mark']:.2f} | pnl líq {pnl:+.4f} "
                f"(nr {comp['pnl_nr']:+.4f} - tx.ent {comp['taxa_entrada']:.4f} - tx.saída {comp['taxa_saida_est']:.4f} "
                f"- funding {comp['funding']:+.4f}) | stop líq {stop_novo:+.2f} | degrau {ult_novo}")

        codigo = decidir_saida_degraus(pnl, stop_novo, r_usdt)
        ent_ts = float(est.get(_k("entrada_ts", simbolo)) or 0)
        if (not codigo and MAX_HOLD_SEG and ult_novo == 0 and ent_ts > 0
                and time.time() - ent_ts >= MAX_HOLD_SEG):
            codigo = "TIMEOUT"
        if not codigo:
            # P1: funding fortemente contra por 2 leituras seguidas -> sai cedo.
            codigo = _seguro(_funding_checar_saida_rapida, simbolo, lado, pnl, r_usdt, est, pos) or None
        saida_ctx = None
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
            elif codigo == "FUNDING_SAIDA":
                _fi = _FUNDING_SAIDA_INFO.get(simbolo) or {}
                motivo = (f"FUNDING_SAIDA — funding contra {lado} a {_fi.get('hora_pct', 0.0):.3f}%/h "
                          f"(~{_fi.get('hora_usdt', 0.0):.2f} USDT/h = {_fi.get('hora_r', 0.0):.2f} R/h); "
                          f"saindo cedo antes do prejuízo (pnl líquido {pnl:+.4f})")
            elif codigo == "QUICK_TP":
                motivo = f"QUICK_TP — teto de {QUICK_TP_CAP_USDT:.2f} USDT atingido (pnl líquido {pnl:+.4f})"
            else:
                motivo = f"STOP_LOSS — pnl líquido {pnl:+.4f} <= stop {stop_novo:+.4f} USDT"
            saida_ctx = {"codigo": codigo, "motivo": motivo, "pnl": pnl, "stop": stop_novo,
                         "degrau": ult_novo, "ent_ts": ent_ts, "lado": lado, "comp": comp}
        else:
            stop_pct_alvo = _pct_stop_liquido(pos, stop_novo, comp)
            if _SAIDA_MOD is not None:
                try:
                    est_sim = _saida_estado_sim(simbolo)
                    cod_seg = (est_sim or {}).get(_SAIDA_MOD.CHAVE_SEGURAR_CODIGO)
                    stop_seg = (est_sim or {}).get(_SAIDA_MOD.CHAVE_SEGURAR_STOP)
                    if cod_seg and stop_seg is not None:
                        ativo_seg, _info_seg = _SAIDA_MOD.segurar_ativo(est_sim, cod_seg, ult_novo, pnl)
                        if ativo_seg:
                            pct_seg = _pct_stop_liquido(pos, float(stop_seg), comp)
                            if pct_seg is not None:
                                stop_pct_alvo = pct_seg
                except Exception:
                    pass
            _seguro(_manter_protecoes_exchange, pos, stop_pct_alvo, simbolo)
    # FIM do `with _lock_ordens`: a consulta ao analista (LLM) roda FORA do
    # lock — a vigília é de 3 s sem LLM e o chamar_ia pode levar ~30 s no pior
    # caso (4 provedores x TIMEOUT_IA=(4, 8)). O stop na exchange continua
    # armado enquanto o analista decide; o próximo tick reavalia tudo.
    # P0.4: o relato do breakeven vai FORA do lock (o post na ponte faz HTTP no GitHub).
    if _escada_dados:
        _seguro(_ponte_trade_evento, "escada", _escada_dados)
    if _be_armado:
        _seguro(_ponte_trade_evento, "breakeven", _be_dados)
        _seguro(_ledger_emitir, "breakeven", simbolo,
                "be:%s" % _be_dados.get("stop_usdt"),
                lado=_be_dados.get("lado"), status="ARMADO",
                pnl_marcado_liquido_posicao_usdt=_be_dados.get("pnl_marcado_liquido_posicao_usdt"),
                extras={"stop_usdt": _be_dados.get("stop_usdt"),
                        "r_usdt": _be_dados.get("r_usdt")})
    if saida_ctx is None:
        return None
    codigo = saida_ctx["codigo"]
    motivo = saida_ctx["motivo"]
    pnl = saida_ctx["pnl"]
    stop_novo = saida_ctx["stop"]
    ult_novo = saida_ctx["degrau"]
    ent_ts = saida_ctx["ent_ts"]
    lado = saida_ctx["lado"]
    # Stop da escada/breakeven tocado: sai JA, sem consulta ao analista/
    # ponte (espera devolve lucro; XMR 15/12). Consulta segue p/ TIMEOUT/QUICK_TP.
    if _SAIDA_MOD is not None and codigo not in ("STEP_TRAILING_TP", "BREAKEVEN_STOP"):
        dec_saida = _seguro(_saida_consultar_analista, pos, simbolo, saida_ctx)
        if isinstance(dec_saida, dict) and dec_saida.get("acao") == "AGUARDANDO":
            return None  # ponte de trade: veredito da Muse a caminho; o poll aplica (ou o timeout sai como planejado)
        if isinstance(dec_saida, dict) and dec_saida.get("acao") == "SEGURAR":
            return None  # analista segurou (cache + registro já feitos); o próximo tick vigia
        if isinstance(dec_saida, dict) and dec_saida.get("acao") == "SAIR" and dec_saida.get("revalidar"):
            log(f"[Saída] {simbolo}: gatilho {codigo} desfeito durante a consulta ao analista; mantendo.")
            return None
    # Sem módulo, sem consulta ou com SAIR: executa a saída como planejado.
    return _saida_executar_planejada(pos, simbolo, saida_ctx)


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
           "vol_ratio": est.get(_k("entrada_vol", simbolo)), "feat": est.get(_k("entrada_feat", simbolo)) or {},
           "pico_pnl": info.get("pico_pnl"), "comp": est.get(_k("entrada_comp", simbolo)),
           "piso": info.get("stop_liquido_atual"), "regras": est.get(_k("entrada_regras", simbolo)),
           "motivo_entrada": est.get(_k("entrada_motivo", simbolo)),
           "limiar_entrada": est.get(_k("entrada_limiar", simbolo)),
           "limiar_motivo": est.get(_k("entrada_limiar_motivo", simbolo)),
           "limiar_base": est.get(_k("entrada_limiar_base", simbolo)),
           "dist_ema200_pct": est.get(_k("entrada_limiar_dist", simbolo)),
           "cruz_ema200": est.get(_k("entrada_limiar_cruz", simbolo)),
           "atr_entrada_pct": est.get(_k("entrada_limiar_atr", simbolo))}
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
        # L3 — split de custos pelos fills (entrada/saída) + funding acumulado na posição.
        ctx["taxa_entrada_usdt"] = round(float(_c2), 6)
        ctx["taxa_saida_usdt"] = round(float(_c), 6)
        try:
            ctx["funding_usdt"] = round(float(_funding_pago_desde(simbolo, _inicio_posicao_ms(est, simbolo))), 6)
        except Exception:
            ctx["funding_usdt"] = None
    except Exception as e:
        log(f"[Fechamento] Falha ao ler fills de {simbolo}: {e}")
    _fechados_pendentes.setdefault(simbolo, []).append(ctx)
    # Ledger (12/12): fechamento por qualquer via (inclusive stop na
    # exchange/manual, que não passa por _saida_executar_planejada).
    _seguro(_ledger_emitir, "fechamento", simbolo,
            "fechamento:%s" % int(ctx["saida_ts"]), lado=lado,
            status="FECHADO", motivo=motivo, motivo_terminal=motivo,
            preco_medio=ctx.get("saida_preco"),
            comissao_usdt=ctx.get("taxa_saida_usdt"),
            funding_usdt=ctx.get("funding_usdt"),
            extras={"entrada_preco": ctx.get("entrada_preco"),
                    "taxa_entrada_usdt": ctx.get("taxa_entrada_usdt"),
                    "score": ctx.get("score"), "pico_pnl_marcado": ctx.get("pico_pnl")})

    for _ in range(4):  # o REALIZED_PNL pode demorar um pouco para aparecer no /income
        time.sleep(1.5)
        res = _resultados_cache(forcar=True)
        if _avaliar_mudanca_resultado_realizado(res, ctx.get("saida_preco") or 0.0, "BUY" if lado == "LONG" else "SELL",
                                                motivo, simbolo):
            break

    mud = {"stop_liquido_atual": None, "ultimo_degrau_armado": 0, "taxa_entrada_usdt": None,
           "ledger_trade_id": None, "stop_trade_key": None,
           "stop_anomalia_key": None, "cap_usdt": None,
           "parcial_50_feita": None, "parcial_fator": None, "escada_faixa_reportada": None,
           "saida_segurar_ate": None, "saida_segurar_codigo": None, "saida_segurar_degrau": None,
           "saida_segurar_alvo_usdt": None, "saida_segurar_stop_usdt": None,
           "saida_segurar_motivo": None, "saida_segurar_ts": None,
           "saida_ultima_consulta_ts": None, "saida_consulta_ts": None}  # L2: limpa os flags da parcial + o cache de SEGURAR da saída analisada
    if str(motivo).startswith("STOP_LOSS"):
        mud["cooldown_ate"] = time.time() + COOLDOWN_APOS_STOP_SEG
        log(f"[Trade] STOP_LOSS: cooldown de {COOLDOWN_APOS_STOP_SEG}s antes de novas entradas.")
    else:
        mud["cooldown_ate"] = 0.0  # lucro (ou saída neutra): volta imediatamente ao Modo Varredura
    cd = mud.pop("cooldown_ate")
    salvar_estado(**{**{_k(c, simbolo): v for c, v in mud.items()}, "cooldown_ate": cd})
    _info_vigia.pop(simbolo, None)
    _saida_em_consulta.pop(simbolo, None)  # consulta em andamento (se houver) morre com a posição
    # Trade fechou (qualquer motivo: stop, TP, trailing, timeout,
    # analista, exchange/manual): acorda o vigia NA HORA p/ buscar
    # a melhor entrada (ordem do Danilo 10/12) — nunca esperar o
    # proximo ciclo de 20 min. _seguro: se o acordar falhar, a
    # varredura agendada continua valendo (fail-open).
    _seguro(_vigia_acordar_pos_trade)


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
    ent = [float(t) for t in (estado.get("entradas_ts") or []) if agora - float(t) < 86400]
    # FIM DO TETO DE CONTAGEM (grupo decide): a contagem continua — o monitor e o relatório
    # "por que não entrou" usam estes números — mas NÃO bloqueia mais. Antes, estas duas
    # condições devolviam "Limite de trades..." e o candidato morria aqui; foi o que travou
    # o BTC +4 por 272 min em 08/12. Agora só registra (log 1x/hora); quem barra a entrada
    # é o grupo (analista/limiar, sentimento, gerente de risco, executor).
    global _ultimo_log_teto_contagem_ts
    ent_1h = sum(1 for t in ent if agora - t < 3600)
    if (MAX_TRADES_DIA and len(ent) >= MAX_TRADES_DIA) or (MAX_TRADES_HORA and ent_1h >= MAX_TRADES_HORA):
        if time.time() - _ultimo_log_teto_contagem_ts >= 3600:
            _ultimo_log_teto_contagem_ts = time.time()
            log(f"[Grupo] Contagem no teto antigo ({len(ent)}/{MAX_TRADES_DIA} em 24h, "
                f"{ent_1h}/{MAX_TRADES_HORA} na hora) — teto de contagem NÃO bloqueia; decide o grupo.")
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
_ultimo_log_teto_contagem_ts = 0.0  # log 1x/hora quando a contagem passa o teto antigo (grupo decide)
_ultima_entrada_ts = time.time()
_ultimo_alerta_ocioso = 0.0


def _categoria_bloqueio(motivo):
    m = str(motivo).lower()
    if m.startswith("llm"):
        return "LLM não confirmou"
    for chave, nome in (
        # "abaixo do limiar" e "fraco (score" primeiro: as mensagens WAIT do limiar dinâmico citam o motivo
        # (ex.: "cruz EMA200 2-3") e cairiam em "contra a EMA200 de 1h" se "ema200" fosse checado antes.
        ("abaixo do limiar", "score abaixo do limiar"), ("fraco (score", "score fraco"),
        ("supervisor", "supervisor (pausa do par)"), ("seletor", "seletor (regime que perde)"), ("lateral", "mercado lateral (EMA200)"),
        ("ema200", "contra a EMA200 de 1h"), ("volume fraco", "volume fraco"),
        ("tendência 15m/1h", "tendência 15m/1h desalinhada"), ("volatilidade baixa", "volatilidade baixa"),
        ("rsi esticado", "RSI esticado"), ("funding", "funding caro"), ("zona neutra", "score neutro"),
        ("cooldown", "cooldown pós-stop"), ("pausa", "pausa por perdas/manual"),
        ("limite de perda", "limite de perda diária"), ("evitando repetir", "repetição após prejuízo"),
        ("não cobre", "alvo não cobre o custo"), ("margem", "limite de margem"), ("spread", "spread largo"),
        ("sem dados", "sem dados técnicos"),
        ("movimento esperado", "movimento esperado não paga o custo"),
        ("regra aprendida", "regra aprendida (sombra confirmada)"),
        ("direção já aberta", "mesma direção já aberta"),
        ("limite de trades", "limite de trades (hora/dia)"),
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


_ultimo_bloqueios_b2_ts = 0.0  # L3: última escrita dos bloqueios no B2 (gate de 1h)


def _persistir_bloqueios_b2():
    """Snapshot 1x/hora dos bloqueios da última hora no B2 (P6: o 'por que não entrou' não some no
    restart). Só registro — zero efeito em decisão. Chamado por _persistir_contadores (a cada 300 s)
    com gate próprio de 3600 s."""
    global _ultimo_bloqueios_b2_ts
    if time.time() - _ultimo_bloqueios_b2_ts < 3600:
        return
    _ultimo_bloqueios_b2_ts = time.time()
    corte = time.time() - 3600
    cont = {}
    for ts, cat in list(_bloqueios_eventos):
        if ts >= corte:
            cont[cat] = cont.get(cat, 0) + 1
    if not cont:
        return
    _seguro(b2_salvar, BLOQUEIOS_B2, {"ts": int(time.time()), "janela_seg": 3600,
                                      "total": sum(cont.values()), "contagem": cont})

# ================= GRUPO DECIDE — FIM DAS REGRAS FIXAS DE TRADE =================
# (desenho: agentes/GRUPO_DECIDE.md) Nenhum agente decide sozinho: todos trabalham
# EM CONJUNTO, senão a informação morre num agente só. Fluxo de informação:
#   observador (monitor ao vivo, cruzamentos, watchlist) -> analista
#   sentimento/boatos (zeus_sentimento; ultimo lote vivo em memoria) -> analista
#   analista <-> gerente de risco (o gerente mantém VETO; o analista arbitra o resto)
#   analista -> executor (só executa o que o grupo aprovou)
# Memória comum do grupo: memoria/estudos_mercado.json no B2 — cruzamentos,
# limiares, notícias, boatos E as decisões do grupo com motivo (chave
# "decisoes_grupo"). Cada decisão registra QUEM contribuiu com o QUÊ.
# Esta PR (1ª de 2): fim dos tetos de contagem + decisão conjunta de ENTRADA.
# A 2ª PR (saídas analisadas pelo analista — zeus_saida_analista): o analista é
# consultado no gatilho (STEP/BE/TIMEOUT/QUICK_TP) e decide sair ou segurar;
# STOP_LOSS e o teto duro saem na hora, sem consulta. Stops, escadas e tamanho
# decididos pelo grupo ficam p/ PR futura (§7.2).
# ENVELOPE DE SEGURANÇA (fixo, fora da decisão do grupo): (1) modo demo
# (BINANCE_USE_DEMO — nunca opera com dinheiro real); (2) kill-switch diário
# de -2% (LIMITE_PERDA_DIA_PCT); (3) teto de perda por trade
# (MAX_PERDA_NOTIONAL_PCT, 0,80% do notional = 3,747 USDT). Sem eles, um erro
# em cadeia dos agentes poderia zerar a conta em minutos sem ninguém para parar.
GRUPO_ESTUDOS_B2 = "memoria/estudos_mercado.json"  # memória comum do grupo (mesmo arquivo da #83/#85)
GRUPO_DECISOES_MAX = 200          # últimas 200 decisões do grupo na memória comum
GRUPO_DECISOES_RETENCAO_DIAS = 180


def _grupo_sentimento_levantar(simbolo):
    """Devolve contexto vivo consultivo para a proxima avaliacao da Muse.

    So usa o cache em memoria da varredura viva (sem B2/persistencia). O
    encaminhamento nao depende de 60%; o sentimento nunca muda score,
    elegibilidade, sizing ou qualquer protecao de risco.
    """
    if _SENTIMENTO_MOD is None:
        return {"ok": False, "delta": 0, "motivo": "modulo indisponivel",
                "detalhes": [], "linha_prompt": ""}
    try:
        linha, detalhes = _SENTIMENTO_MOD.contexto_vivo_para_analista(
            _SENTIMENTO_LIVE_REGISTROS, simbolo)
        if detalhes:
            log("[Sentimento] contexto vivo anexado ao prompt da Muse (%s, %d item(ns)); delta=0."
                % (simbolo, len(detalhes)))
        return {"ok": bool(detalhes), "delta": 0,
                "motivo": "contexto vivo consultivo (%d item(ns))" % len(detalhes),
                "detalhes": detalhes, "linha_prompt": linha}
    except Exception as exc:
        log("[Sentimento] contexto vivo indisponivel para %s: %s" % (simbolo, exc))
        return {"ok": False, "delta": 0, "motivo": "contexto indisponivel",
                "detalhes": [], "linha_prompt": ""}


# ================= SENTIMENTO — VARREDURA PERIÓDICA DESLIGADA (P0) =================
# Redirecionamento 10/12 (ordem do Danilo): NAO ha mais varredura
# periodica e NADA da varredura persiste no B2. Noticia e transitoria
# Conserto 10/12 + encaminhamento escopo A: a varredura VIVA
# (_sentimento_varrer_viva, agendada 1x/20 min) varre SEM ler o B2 e
# SEM persistir achados. O ultimo lote fica em memoria e entra como
# contexto consultivo na proxima avaliacao normal da Muse; boato >=60%
# ainda pode disparar sua avaliacao imediata separada. O lote e transitorio
# (ouvir, analisar, usar no prompt e descartar), sem gerar sinal de entrada.
# _sentimento_varrer() / _sentimento_varrer_ponte() abaixo ficam DORMENTES
# (sem chamador) — nao apagar: o modulo continua servindo leque, aprendizado
# e o gatilho de boato via ponte. O caminho ativo e a varredura viva acima.
# Guardrails (grupo decide tudo, 13:24 -03): o sentimento NUNCA veta
# sozinho, NUNCA cria entrada, NUNCA muda limiar, tamanho, stop,
# alavancagem ou loss cap. Os unicos freios fixos sao demo, kill-switch
# e teto de perda por trade. Tudo best-effort: falha vira log e o ciclo
# segue (fail-open).
# VIGIA SOB DEMANDA (decisão de Danilo, 13:14 -03, 09/12/2026): o vigia
# NÃO roda por timer — não há mais _VIGIA_INTERVALO_SEG nem agendamento.
# Ele roda sob demanda em _vigia_analisar_decisao(), antes da decisão do
# grupo, sempre que o score passa do limiar (ver § abaixo).


def _sentimento_llm_fn(prompt):
    """Adaptador fn_llm(prompt) -> texto p/ a varredura: a cadeia de LLMs
    que o bot já usa no trade (chamar_ia: NVIDIA -> Gemini -> Groq ->
    Ollama). None/falha -> o módulo segue com as regras (fail-open)."""
    try:
        return chamar_ia(prompt, "", json_mode=False)
    except Exception:
        return None


def _sentimento_aplicar_resumo(resumo):
    """Cauda da varredura (sincrona ou ponte): log + alertas fora do
    leque no Telegram + gatilho boato >=60% (avalia na hora)."""
    log("[Sentimento] varredura: %s notícia(s), %s boato(s), %s chamada(s) LLM; "
        "fontes ok: %s; falhas: %s."
        % (resumo.get("novas_noticias"), resumo.get("novos_boatos"),
           resumo.get("llm_chamadas"), resumo.get("fontes_ok"),
           resumo.get("falhas") or "nenhuma"))
    for alerta in (resumo.get("alertas_fora_do_leque") or []):
        texto = (alerta or {}).get("texto") or ""
        if texto:
            _seguro(_tg_enviar_com_voz, texto)
    # Gatilho boato >=60% -> segunda vaga: avalia NA HORA (rotacao +
    # entrada pelo grupo), sem esperar a proxima varredura de 20 min.
    # So convoca o grupo; quem decide a entrada e o grupo (E-B2).
    _seguro(_sentimento_gatilho_boatos, resumo)


def _sentimento_varrer_ponte():
    """Varredura via ponte de trade (S1): coleta sem LLM; o lote vira
    job PT ``sentimento_lote`` e a aplicacao acontece quando o
    veredito chega (poll). Sem candidatos, aplica direto com regras.
    Se ja ha job de sentimento pendente, a varredura e adiada (o
    veredito em curso vale para o lote anterior). Se a ponte falhar
    ao escrever, aplica com regras na hora (fail-open, igual a falha
    de LLM de antes). Nunca levanta."""
    try:
        candidatos, novos_registros, resumo_base, erro = _SENTIMENTO_MOD.coletar_varredura(
            http_get=None, b2_get=_assistente_b2_get,
            b2_existe=_assistente_b2_existe)
        if erro:
            log("[Sentimento] varredura abortada: B2 ilegível (nada escrito).")
            return
        if not candidatos:
            resumo, erro_ap = _SENTIMENTO_MOD.aplicar_resultado_lote(
                _assistente_b2_get, _assistente_b2_existe,
                _assistente_b2_put, [], {}, novos_registros,
                resumo_base=resumo_base, chamadas=0)
            if erro_ap:
                log("[Sentimento] varredura abortada: B2 ilegível (nada escrito).")
                return
            _sentimento_aplicar_resumo(resumo)
            return
        if _ponte_trade_por_chave("sentimento_lote") is not None:
            log("[Sentimento] varredura adiada: aguardando veredito do lote anterior.")
            return
        prompt = _SENTIMENTO_MOD.montar_prompt_lote(candidatos)
        dados = {"n_itens": len(candidatos),
                 "candidatos": candidatos,
                 "novos_registros": novos_registros,
                 "resumo_base": resumo_base}
        esc = _seguro(_ponte_trade_escrever, "sentimento_lote",
                      "sentimento lote %d itens" % len(candidatos),
                      "sentimento_lote", prompt, dados)
        if not (esc and esc.get("ok")):
            log("[Sentimento] ponte de trade indisponível (%s); aplicando com regras (fail-open)."
                % ((esc or {}).get("erro") or "sem detalhe"))
            resumo, erro_ap = _SENTIMENTO_MOD.aplicar_resultado_lote(
                _assistente_b2_get, _assistente_b2_existe,
                _assistente_b2_put, candidatos, {}, novos_registros,
                resumo_base=resumo_base, chamadas=0)
            if erro_ap:
                log("[Sentimento] varredura abortada: B2 ilegível (nada escrito).")
                return
            _sentimento_aplicar_resumo(resumo)
    except Exception as exc:
        try:
            log("[Sentimento] erro na varredura (ponte): %s" % exc)
        except Exception:
            pass

def _sentimento_varrer():
    """Uma varredura (20 min): RSS + LLM em lote + salva no B2. Nunca
    levanta; nunca toca nos trades. Antes de varrer, distingue 'ausente'
    de 'ilegível' com o adaptador estrito: o adaptador legado devolve
    None nos dois casos e o b2_existe devolve False quando a listagem
    falha — sem essa checagem, uma falha do B2 seria lida como 'ausente'
    e a varredura reescreveria o estudos_mercado.json do zero (perderia
    cruzamentos/limiares/decisoes_grupo)."""
    if _SENTIMENTO_MOD is None:
        return
    try:
        try:
            _assistente_b2_get_estrito(GRUPO_ESTUDOS_B2)
        except FileNotFoundError:
            pass  # ausente de verdade: a varredura pode criar o arquivo
        except Exception as exc:
            log("[Sentimento] B2 ilegível (%s); varredura adiada, nada escrito." % exc)
            return
        if _ponte_trade_ativa():
            _sentimento_varrer_ponte()
            return
        resumo, erro = _SENTIMENTO_MOD.varredura_sentimento(
            http_get=None, fn_llm=_sentimento_llm_fn,
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put)
        if erro:
            log("[Sentimento] varredura abortada: B2 ilegível (nada escrito).")
            return
        _sentimento_aplicar_resumo(resumo)
    except Exception as exc:
        try:
            log("[Sentimento] erro na varredura: %s" % exc)
        except Exception:
            pass


def _sentimento_varrer_viva():
    """Varredura VIVA do sentimento (conserto do buscador de fato,
    10/12): RSS multi-fonte + Tavily (no max. 1 rodada/90 min),
    classificacao por regras, SEM ler o B2 e SEM persistir achados
    (ordem do Danilo 09/24: noticia e transitoria; o que vale e
    entregar o boato >=60% ao grupo NA HORA). Boato forte fora do
    leque -> avaliacao do grupo via _sentimento_gatilho_boato_um
    (max. 1 por varredura). Dedup de avaliados e de alertas de
    decisao vive em assistente_estado.json (local) + memoria — nunca
    no B2. Nunca levanta; nunca toca nos trades."""
    if _SENTIMENTO_MOD is None:
        return
    try:
        agora = time.time()
        estado = _assistente_estado_carregar()
        avaliados = {str(a) for a in (estado.get("sentimento_boatos_avaliados") or []) if a}
        _SENTIMENTO_AVALIADOS_LOCAL.update(avaliados)
        # Tavily: no max. 1 rodada por intervalo (teto de custo).
        tavily_vez = False
        if TAVILY_KEY:
            ultimo_tav = float(estado.get("sentimento_ultimo_tavily_ts") or 0)
            if agora - ultimo_tav >= SENTIMENTO_TAVILY_INTERVALO_SEG:
                tavily_vez = True
                estado["sentimento_ultimo_tavily_ts"] = agora
                _assistente_estado_salvar(estado)
        registros, resumo_base = _SENTIMENTO_MOD.coletar_varredura_viva(
            http_get=None,
            fn_tavily=_sentimento_tavily if tavily_vez else None,
            agora=None, tavily_vez=tavily_vez)
        # Mantem apenas o ultimo lote em memoria; noticias nao sao gravadas
        # no B2. Todos os itens ficam disponiveis para a avaliacao normal,
        # sem filtro por limiar de probabilidade de boato.
        _SENTIMENTO_LIVE_REGISTROS[:] = list(registros or [])
        log("[Sentimento] contexto para analista atualizado: %d item(ns) vivos."
            % len(_SENTIMENTO_LIVE_REGISTROS))
        _antecipacao_heartbeat_marcar("sentimento_ultima_varredura_ts")
        n_boatos = sum(1 for i in registros if i.get("tipo") == "boato")
        n_fortes = sum(1 for i in registros
                       if i.get("tipo") == "boato"
                       and (i.get("probabilidade") or 0) >= _SENTIMENTO_MOD.LIMIAR_BOATO_FATO)
        log("[Sentimento] varredura viva: %s noticia(s), %s boato(s) (%s >=60%%); "
            "fontes ok: %s; falhas: %s."
            % (len(registros) - n_boatos, n_boatos, n_fortes,
               resumo_base.get("fontes_ok"), resumo_base.get("falhas") or "nenhuma"))
        # Leque vigente (R2/B2 via cache): sem leitura valida, o filtro
        # de leque e pulado (fail-open — o gatilho avalia e a rotacao
        # decide; moeda ja no leque vira "rejeitado", sem retry).
        pares_leque = None
        try:
            _pares = _leque_pares_cache()
            if bool(_leque_cache.get("b2_ok")):
                pares_leque = list(_pares or [])
        except Exception:
            pares_leque = None
        fortes = _SENTIMENTO_MOD.boatos_fortes_vivos(
            registros, set(_SENTIMENTO_AVALIADOS_LOCAL), pares_leque=pares_leque)
        # Avaliacao em curso (job entrada_boato pendente p/ o par):
        # nao re-dispara — o veredito em curso vale; o timeout do
        # job (30 min) libera o retry na proxima varredura.
        try:
            _em_curso = {str((j.get("dados") or {}).get("par") or "")
                       for j in _ponte_trade_pendentes()
                       if j.get("tipo") == "entrada_boato"}
            fortes = [f for f in fortes if f.get("par") not in _em_curso]
        except Exception:
            pass
        if fortes:
            _seguro(_sentimento_gatilho_boato_um, fortes[0],
                    _item_vivo=fortes[0])
        # Persiste o dedup local (avaliados + decisoes ja avisadas).
        try:
            estado2 = _assistente_estado_carregar()
            estado2["sentimento_boatos_avaliados"] = sorted(
                _SENTIMENTO_AVALIADOS_LOCAL)[-200:]
            estado2["sentimento_alertas_decisao_enviados"] = sorted(
                _BOATOS_DECISAO_ENVIADA)[-200:]
            _assistente_estado_salvar(estado2)
        except Exception:
            pass
    except Exception as exc:
        try:
            log("[Sentimento] erro na varredura viva: %s" % exc)
        except Exception:
            pass


_VIGIA_ULTIMO_POR_PAR = {}  # P0: ultimo padrao por par, em memoria (fallback do dedup de 6h quando o B2 esta ilegivel)


def _vigia_analisar_decisao(simbolo, lado_local):
    """Analise sob demanda do vigia p/ UM candidato (par/lado), ANTES
    da decisao do grupo. Decisao de Danilo (13:14 -03, 09/12/2026):
    nao e por tempo — roda toda vez que o grupo vai decidir um trade,
    depois que o score passa do limiar e antes da chamada ao LLM.
    Devolve (linha, opiniao): linha "" sem sinal (o prompt nao muda);
    opiniao e o dict da analise (ou None) p/ o registro da decisao do
    grupo (decisoes_grupo) — a entrada depende da opiniao dele.
    Regras: klines/padroes SEMPRE frescos na decisao; LLM no max. 1
    chamada por rodada de decisao, SO com padrao novo (dedup 6h do
    modulo); B2 so via _grupo_anexar_lista_estudos (teto 50, best-effort);
    B2 ilegivel -> analisa mesmo assim (o registro fica so em memoria).
    Nunca decide entrada/saida
    sozinho: o analista arbitra com a opiniao na mesa (consultivo,
    como sentimento/observador)."""
    if _VIGIA_MOD is None:
        return "", None
    try:
        # P0 (redirecionamento 10/12): SEM portao do B2. A analise e
        # 100% HTTP publico (klines/funding/spread da Binance) e nao
        # precisa do B2; com o teto estourado, adiar a analise era o
        # que cegava o trader. O registro no B2 continua best-effort
        # (falha so no log) e o dedup de 6h tem fallback em memoria.
        agora_ts = time.time()
        dados = _estudos_comuns_cache_get()
        if not isinstance(dados, dict):
            dados = {}
        # So analisa par do leque (o candidato sempre e; a trava evita
        # vazar analise de vaga antiga p/ o prompt e p/ o B2).
        if simbolo not in _VIGIA_MOD._leque_pares(dados):
            return "", None
        # 1) Klines/padroes SEMPRE frescos na decisao (HTTP publico,
        # sem B2, sem LLM): 15m/1h/4h + funding + spread do par.
        analise = _VIGIA_MOD.analisar_par(_VIGIA_MOD.http_get_padrao, simbolo, agora_ts)
        if not analise:
            log("[Vigia] sem dados de gráfico p/ %s nesta decisão." % simbolo)
            return "", None
        _antecipacao_heartbeat_marcar("vigia_ultima_analise_ts")
        if not analise.get("tem_sinal"):
            return "", {"simbolo": simbolo, "lado": lado_local, "padrao": "nenhum",
                        "vela": None, "direcao": None, "tem_sinal": False,
                        "score_tecnico": analise.get("score_tecnico"),
                        "resumo": _VIGIA_MOD.montar_resumo(analise),
                        "origem": "vigia", "fonte": "analise_decisao"}
        # 2) Reuso: o registro mais recente do par, lido SO pelo cache
        # compartilhado de 60 s (zero leituras novas no B2). Mesmo
        # (padrao, direcao, tendencia 1h/4h) dentro de 6h (dedup do
        # modulo) -> reusa a linha e o resumo LLM: sem LLM, sem escrita.
        lista = dados.get("vigia_padroes")
        ultimo = _VIGIA_MOD._ultimo_registro_par(lista, simbolo) if isinstance(lista, list) else None
        # Fallback em memoria (P0): com o B2 ilegivel, `dados` vem
        # vazio e o dedup de 6h perderia o ultimo padrao — o mesmo
        # padrao seria regravado a cada decisao. O ultimo padrao por
        # par vive tambem em memoria (some no restart; o B2, quando
        # voltar, volta a ser a fonte).
        if ultimo is None:
            ultimo = _VIGIA_ULTIMO_POR_PAR.get(simbolo)
        if ultimo and _VIGIA_MOD._mesmo_sinal(ultimo, analise, agora_ts):
            opiniao = dict(ultimo)
            opiniao.update({"lado": lado_local, "reutilizado": True,
                            "fonte": "analise_decisao"})
            return _vigia_linha_prompt(simbolo), opiniao
        # 3) Padrao novo: grava o registro via helper com lock e teto
        # 50. O resumo LLM NAO e mais gerado aqui (ponte de trade,
        # S2): ele vira parte do veredito de entrada da Muse, que o
        # poll grava como resumo do registro (_vigia_gravar_resumo_muse).
        # Sem resumo, o registro vai mesmo assim (fail-open).
        resumo_llm = None
        registro = _VIGIA_MOD.montar_registro(simbolo, analise, resumo_llm, agora_ts)
        registro["lado"] = lado_local
        _VIGIA_ULTIMO_POR_PAR[simbolo] = dict(registro)  # P0: dedup em memoria (vale mesmo se o B2 falhar abaixo)
        gravado = _seguro(_grupo_anexar_lista_estudos, "vigia_padroes", registro, 50)
        if not gravado:
            log("[Vigia] registro de %s não gravado no B2 (segue só na decisão)." % simbolo)
        else:
            # O cache compartilhado (60 s) ainda tem o arquivo sem o
            # registro novo: atualiza-o em memória (mesmo teto 50) para
            # a próxima decisão (20 s depois) enxergar o dedup — sem
            # isso, o padrão seria re-resumido e re-gravado até o
            # cache vencer.
            try:
                _cache = _leque_cache.get("dados")
                if isinstance(_cache, dict):
                    _lst = _cache.get("vigia_padroes")
                    _cache["vigia_padroes"] = ((list(_lst) if isinstance(_lst, list) else [])
                                               + [registro])[-50:]
            except Exception:
                pass
        # Linha com o registro fresco (dados do cache + registro novo,
        # sem esperar o cache de 60 s): reusa o builder do modulo.
        dados_linha = dict(dados)
        dados_linha["vigia_padroes"] = list(lista or []) + [registro]
        linha = _VIGIA_MOD.linha_vigia_prompt(simbolo, dados_linha) or ""
        opiniao = dict(registro)
        opiniao.update({"lado": lado_local, "reutilizado": False,
                        "fonte": "analise_decisao"})
        log("[Vigia] decisão %s %s: padrão %s (%s), score %+d%s."
            % (simbolo, lado_local, analise.get("padrao"),
               analise.get("direcao") or "sem direção",
               analise.get("score_tecnico") or 0,
               " (resumo LLM)" if resumo_llm else ""))
        return linha, opiniao
    except Exception as exc:
        try:
            log("[Vigia] erro na análise da decisão: %s" % exc)
        except Exception:
            pass
        return "", None


def _vigia_gravar_resumo_muse(simbolo, vigia_analise, motivo):
    """Grava o motivo do veredito de entrada da Muse como resumo do
    registro do vigia (S2): encontra o registro mais recente do par
    com o MESMO sinal da analise do job e preenche resumo_llm (teto
    600 chars). Sem padrao (analise "nenhum") ou sem registro igual,
    nao grava nada. Fail-open (B2 ilegivel: log, sem erro). Devolve
    True quando gravou."""
    try:
        if _VIGIA_MOD is None or not simbolo or not motivo:
            return False
        analise = vigia_analise if isinstance(vigia_analise, dict) else None
        if not analise or not analise.get("padrao") or analise.get("padrao") == "nenhum":
            return False
        texto = str(motivo).strip()[:_VIGIA_MOD.RESUMO_LLM_MAX]
        if not texto:
            return False
        with _lock_limiar:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado in ("erro", "sem_credenciais") or not isinstance(dados, dict):
                log("[Vigia] resumo da Muse nao gravado: memoria comum ilegivel.")
                return False
            if estado == "ausente":
                dados = {}
            lista = dados.get("vigia_padroes")
            if not isinstance(lista, list):
                return False
            agora_ts = time.time()
            alvo = None
            for registro in reversed(lista):
                if not isinstance(registro, dict):
                    continue
                if registro.get("simbolo") != simbolo:
                    continue
                if _VIGIA_MOD._mesmo_sinal(registro, analise, agora_ts):
                    alvo = registro
                    break
            if alvo is None:
                return False
            alvo["resumo_llm"] = texto
            alvo["resumo_origem"] = "muse_ponte"
            if not _seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados):
                return False
            try:
                _cache = _leque_cache.get("dados")
                if isinstance(_cache, dict) and isinstance(_cache.get("vigia_padroes"), list):
                    for registro in reversed(_cache["vigia_padroes"]):
                        if (isinstance(registro, dict)
                                and registro.get("simbolo") == simbolo
                                and _VIGIA_MOD._mesmo_sinal(registro, analise, agora_ts)):
                            registro["resumo_llm"] = texto
                            registro["resumo_origem"] = "muse_ponte"
                            break
            except Exception:
                pass
            return True
    except Exception as exc:
        try:
            log("[Vigia] falha ao gravar resumo da Muse: %s" % exc)
        except Exception:
            pass
        return False

_BOATO_BONUS = {}  # par -> (boato_id, delta, expira_ts): bonus de score do
# gatilho boato (>=60%) para a avaliacao da entrada no ciclo seguinte
# (E-B4). Expira em 24h (janela do boato) ou quando a moeda sai da vaga.

_STOP_TP_VEREDITO_PENDENTE = {}  # par -> (stop_pct, tp_pct, expira_ts): stop/alvo
# validados do veredito entrada_boato. O boato nao executa a entrada (so
# rotaciona a vaga; a entrada vem no ciclo seguinte como job entrada) —
# o par fica pendente por ate 24h e e consumido pela proxima entrada
# daquele simbolo SE o veredito dela nao trouxer stop_pct/tp_pct proprios
# (o veredito da entrada sempre vence o pendente do boato).

_BOATOS_DECISAO_ENVIADA = set()  # boato_id cuja decisao final ja foi avisada no Telegram
_SENTIMENTO_AVALIADOS_LOCAL = set()  # boato_id avaliados pelo gatilho (dedup local da varredura viva; espelho em assistente_estado.json)
_SENTIMENTO_LIVE_REGISTROS = []  # ultimo lote transitorio; nunca persiste no B2
# Dedup em memoria do alerta curto de decisao de boato (>=60%): cobre o caso
# em que a marcacao duravel em gatilhos_boato_avaliados nao persistiu no B2
# (teto Class B) e o boato volta como pendente na proxima varredura, sendo
# reavaliado. So entra id de decisao FINAL (aprovado/rejeitado); "adiado" /
# "erro" nunca entram aqui. O conjunto some no restart do processo (o
# marcador duravel continua sendo gatilhos_boato_avaliados, no B2).


def _boato_bonus(simbolo):
    """Bonus de score do gatilho boato (>=60%) para um candidato: o delta
    do boato que convocou a moeda. 0 fora do gatilho (o ciclo normal nao
    muda), 0 se a moeda nao esta mais na segunda vaga, 0 se expirou."""
    ent = _BOATO_BONUS.get(simbolo) or ()
    if len(ent) != 3:
        return 0
    _bid, delta, expira_ts = ent
    if time.time() >= expira_ts:
        return 0
    try:
        if simbolo not in _leque_pares_cache():
            return 0
    except Exception:
        return 0
    return int(delta or 0)


def _boato_hora_curta(registro, alerta):
    """Hora da decisao de boato como "dd/mm HH:MM" (Brasilia) p/ o alerta curto.

    Fonte primaria: registro["ts"] (ISO Brasilia, montado por
    montar_registro_rotacao_boato). Fallback: registrado_ts do alerta (epoch
    do fato). Ultimo fallback: agora.
    """
    ts_iso = (registro or {}).get("ts") or ""
    try:
        if isinstance(ts_iso, str) and len(ts_iso) >= 16 and ts_iso[4] == "-" and ts_iso[10] == "T":
            return "%s/%s %s" % (ts_iso[8:10], ts_iso[5:7], ts_iso[11:16])
    except Exception:
        pass
    try:
        reg_ts = int((alerta or {}).get("registrado_ts") or 0)
        if reg_ts > 0:
            return datetime.fromtimestamp(
                reg_ts, timezone(timedelta(hours=-3))).strftime("%d/%m %H:%M")
    except Exception:
        pass
    return datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m %H:%M")


def _boato_motivo_curto(consenso, motivo):
    """(rotulo, detalhe) curtos da decisao final do grupo p/ o alerta de boato.

    "aprovado" = moeda na 2a vaga; a ENTRADA so e avaliada no proximo ciclo
    (nunca "entrou"/"comprou"). "rejeitado" = nao aprovou ou vetou, com o
    motivo aparado (sem o prefixo "Grupo NAO aprovou <PAR>: " / "Grupo
    VETOU <PAR>: ") e limitado a 200 caracteres.
    """
    texto = (motivo or "").strip()
    if consenso == "aprovado":
        return "APROVADO p/ 2ª vaga", "entrada avaliada no próximo ciclo"
    rotulo = "VETADO" if "VETOU" in texto.upper() else "NÃO APROVOU"
    detalhe = re.sub(r"^Grupo (NAO aprovou|VETOU) \S+: ", "", texto)
    return rotulo, (detalhe or texto or "sem motivo")[:200]


def _boato_texto_decisao(par, alerta, consenso, motivo, registro):
    """Texto curto do alerta de decisao de boato: SO fato, moeda, hora e
    decisao final. Nada de score/limiar/URL/probabilidade em campo proprio
    (o cabecalho ja diz "Boato >=60%").
    """
    moeda = (alerta or {}).get("moeda") or (par or "").replace("USDT", "")
    fato = ((alerta or {}).get("titulo") or "").strip() or "(fato sem título)"
    hora = _boato_hora_curta(registro, alerta)
    rotulo, detalhe = _boato_motivo_curto(consenso, motivo)
    return ("📣 Boato ≥60%% — %s\n%s\n🕐 %s\nDecisão: %s — %s"
            % (moeda, fato, hora, rotulo, detalhe))


def _sentimento_gatilho_boatos(resumo):
    """Gatilho boato >=60% -> segunda vaga. Para cada boato forte pendente
    do resumo da varredura, avalia a moeda para a segunda vaga NA HORA.
    Max. 1 boato por varredura (o de maior p, que ja vem ordenado do
    modulo); o proximo espera a varredura seguinte (20 min). Nunca
    levanta; qualquer falha -> nada muda, sem entrada."""
    if _SENTIMENTO_MOD is None:
        return
    pendentes = (resumo or {}).get("boatos_fortes_pendentes") or []
    if not pendentes:
        return
    _seguro(_sentimento_gatilho_boato_um, pendentes[0])


def _gatilho_boato_registrar_erro(alerta, par_bruto, motivo_erro, fontes=None):
    """Erro do gatilho de boato (E-B14): registra o simbolo irresoluvel
    de forma duravel + log + aviso no Telegram — e NAO cria registro
    "rotacao_boato" (nem "adiado", nem "erro") em decisoes_grupo.
    Marca o boato como avaliado (best-effort, mesmo padrao do bloco
    de aprovado/rejeitado, L4406-4412) para nao re-tentar o mesmo lixo
    a cada varredura por 24h. Nunca levanta."""
    boato_id = (alerta or {}).get("item_id") or (alerta or {}).get("id")
    agora = time.time()
    ts_iso = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00")
    registro = {
        "ts": ts_iso, "ts_epoch": int(agora),
        "boato_id": boato_id,
        "titulo": ((alerta or {}).get("titulo") or "")[:200],
        "probabilidade": (alerta or {}).get("probabilidade"),
        "fontes": list(fontes or ([(alerta or {}).get("fonte")] if (alerta or {}).get("fonte") else [])),
        "par_bruto": par_bruto,
        "moeda_bruta": (alerta or {}).get("moeda"),
        "moedas_llm": list((alerta or {}).get("moedas_llm") or []),
        "motivo_erro": (motivo_erro or "")[:300],
        "etapa": "gatilho_boato",
    }
    try:
        log("[GatilhoBoato][ERRO] %s | boato=%r p=%s fonte=%s par_bruto=%r moedas_llm=%r"
            % (motivo_erro, registro["titulo"][:80], registro["probabilidade"],
               (registro["fontes"] or ["?"])[0], par_bruto, registro["moedas_llm"]))
    except Exception:
        pass
    try:
        _seguro(_grupo_anexar_lista_estudos, "erros_gatilho_boato", registro, 50)
    except Exception:
        pass
    if boato_id:
        try:
            estado2, dados2 = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado2 == "ok" and isinstance(dados2, dict):
                _SENTIMENTO_MOD.marcar_boato_avaliado(dados2, boato_id)
                _seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados2)
        except Exception as exc:
            log("[GatilhoBoato][ERRO] falha ao marcar boato avaliado %s: %s" % (boato_id, exc))
    # Dedup local (varredura viva): o boato-erro nao re-tenta a cada
    # varredura — vale mesmo com o B2 fora.
    if boato_id:
        try:
            _SENTIMENTO_AVALIADOS_LOCAL.add(str(boato_id))
        except Exception:
            pass
        # Dedup por chave ESTAVEL (correcao B1, 10/12): idem B8a — o
        # id muda a cada rodada; sem a chave, o boato-erro re-tentava.
        try:
            _chave = (_SENTIMENTO_MOD._chave_boato_str(alerta)
                      if _SENTIMENTO_MOD is not None else "")
            if _chave:
                _SENTIMENTO_AVALIADOS_LOCAL.add(_chave)
        except Exception:
            pass
    # P0.5 (correcao B1): sem mensagem por trade no Telegram — o erro ja
    # esta no log acima e no registro em erros_gatilho_boato; nada e enviado.
    log("[GatilhoBoato][ERRO] alerta Telegram suprimido (P0.5) | par_bruto=%r motivo=%r"
        % (par_bruto, motivo_erro))


def _sentimento_gatilho_boato_pos_confirmacao(alerta, par, boato_id, score_tec, delta, score_aj, limiar, lado, contribs, motivo_llm, saldo_usdt, capital_disp, abertas, res_detalhado, sel, preco, margem_max_pct=None):
    """Cauda do gatilho de boato APOS a confirmacao (da LLM ou da
    Muse): gerente de risco (veto) + executor (filtros/spread) +
    rotacao da segunda vaga. E a segunda metade de
    ``_sentimento_gatilho_boato_um`` fatorada, para o caminho sincrono
    e o poll da ponte usarem a MESMA cauda. Devolve a tupla _decisao
    (consenso, motivo, contribs, score_tec, delta, score_aj, limiar,
    lado) — nunca levanta (os "rejeitado"/"erro" voltam como tupla,
    nao como excecao). ``contribs`` e mutado (ganha gerente_risco,
    executor e analista)."""
    # Gerente de risco (veto) + executor (filtros/spread).
    if not (_seguro(carregar_filtros_exchange, True, par) and _filtros_simbolo(par)):
        return ("rejeitado",
                "Grupo NAO aprovou %s: filtros de %s indisponiveis (exchangeInfo)." % (par, par),
                contribs, score_tec, int(delta), score_aj, limiar, lado)
    sp = _seguro(_spread_pct, par)
    if sp is not None and sp > MAX_SPREAD_PCT:
        return ("rejeitado",
                "Grupo NAO aprovou %s: spread %.3f%% (> %.3f%%)." % (par, sp, MAX_SPREAD_PCT),
                contribs, score_tec, int(delta), score_aj, limiar, lado)
    risco = _seguro(_grupo_risco_contribuicao, par, sel, 0, preco, saldo_usdt,
                    abertas, capital_disp, res_detalhado, margem_max_pct) or {}
    executor = _seguro(_grupo_executor_contribuicao, par, sp) or {}
    contribs["gerente_risco"] = risco
    contribs["executor"] = executor
    contribs["analista"] = {"agente": "analista", "voto": "a favor",
                            "motivo": ("score ajustado %+d (tecnico %+d, bonus boato %+d) "
                                       "vs limiar dinamico %s; LLM confirmou: %s"
                                       % (score_aj, score_tec, int(delta),
                                          limiar if limiar is not None else "n/d",
                                          motivo_llm or "sem motivo")),
                            "score": score_aj, "limiar": limiar,
                            "limiar_motivo": sel.get("limiar_motivo") or ""}
    if risco.get("voto") == "veto":
        return ("rejeitado",
                "Grupo VETOU %s: %s" % (par, risco.get("motivo") or "veto do gerente de risco"),
                contribs, score_tec, int(delta), score_aj, limiar, lado)
    # Varredura viva: moeda JA no leque nao tem o que rotacionar — a
    # avaliacao do gatilho e so da rotacao; o boato pesa na entrada
    # pelo ciclo normal (busca fresca do veredito). "Rejeitado" marca
    # o boato como avaliado (sem retry a cada varredura). So vale com
    # leitura valida do leque (b2_ok); sem ela, tenta a rotacao.
    try:
        if bool(_leque_cache.get("b2_ok")) and par in _leque_pares_cache():
            return ("rejeitado",
                    "Grupo NAO aprovou %s: ja esta no leque; nada a rotacionar (o boato pesa na entrada pelo ciclo normal)." % par,
                    contribs, score_tec, int(delta), score_aj, limiar, lado)
    except Exception:
        pass
    # Rotacao: a moeda entra numa vaga do leque (P1: sem ancora fixa). A
    # ENTRADA e avaliada no ciclo imediatamente seguinte de analisar_e_operar
    # (a moeda ja e candidata normal, com o bonus do boato — E-B4).
    motivo_rot = ("boato %s p=%d%% (%s); score ajustado %+d vs limiar %s; LLM confirmou %s"
                  % (par, int((alerta or {}).get("probabilidade") or 0),
                     (alerta or {}).get("titulo") or "", score_aj,
                     limiar if limiar is not None else "n/d", lado))
    ok_rot = bool(_seguro(_SENTIMENTO_MOD.definir_vaga_b2,
                          _estudos_b2_get_estrito, _assistente_b2_existe,
                          _assistente_b2_put, par, motivo_rot,
                          travar=(LEQUE_TRAVA_SEMENTE["motivo"]
                                  if par == LEQUE_TRAVA_SEMENTE["par"] else None)))
    if not ok_rot:
        return ("erro", "rotacao de %s falhou no B2; nada mudou, sem entrada." % par,
                contribs, score_tec, int(delta), score_aj, limiar, lado)
    _leque_cache.update(ts=0.0, pares=None)  # proximo ciclo ve o leque novo
    _reg_ts = int((alerta or {}).get("registrado_ts") or 0)
    expira_ts = _reg_ts + 86400 if _reg_ts > 0 else int(time.time() + 86400)
    _BOATO_BONUS[par] = (boato_id, int(delta), expira_ts)
    return ("aprovado",
            "Grupo APROVOU %s para uma vaga do leque (%s). Entrada avaliada no proximo ciclo."
            % (par, motivo_rot),
            contribs, score_tec, int(delta), score_aj, limiar, lado)


def _texto_decisao_boato_telegram(alerta, par, consenso, motivo):
    """Texto RESUMIDO da decisao final do gatilho de boato (Danilo
    09/12, formato refinado): so o fato, a moeda, a hora e a decisao
    final (entrou ou nao + porque). Nada alem disso. Nunca levanta."""
    try:
        fato = str((alerta or {}).get("titulo") or "")[:120].strip()
        moeda = str((alerta or {}).get("moeda") or (par or "").replace("USDT", "") or "?")
        ts = (alerta or {}).get("registrado_ts") or 0
        try:
            hora = _fmt_dt(int(ts)) if ts else "horario nao informado"
        except Exception:
            hora = "horario nao informado"
        if consenso == "aprovado":
            return ("📰 Boato ≥60%: " + fato + " (" + moeda + ") — " + hora +
                    ". Decisão do grupo: APROVADO p/ vaga; "
                    "entrada avaliada no próximo ciclo.")[:500]
        return ("📰 Boato ≥60%: " + fato + " (" + moeda + ") — " + hora +
                ". Decisão do grupo: NÃO ENTROU — " +
                str(motivo or "")[:200] + ".")[:500]
    except Exception:
        return ""


def _sentimento_gatilho_boato_finalizar(alerta, par, boato_id, _decisao, _descartar_boato=False):
    """Finalizacao do gatilho de boato: registro "rotacao_boato" em
    decisoes_grupo + marcacao do boato como avaliado (so
    "aprovado"/"rejeitado" ou descarte) + log da DECISAO FINAL
    (sem Telegram, P0.5). E a cauda de
    ``_sentimento_gatilho_boato_um`` fatorada, para o caminho sincrono
    e o poll da ponte finalizarem igual. "Adiado"/"erro" nao marcam o
    boato como avaliado: tenta de novo na proxima varredura. Nunca
    levanta."""
    consenso, motivo, contribs, score_tec, delta, score_aj, limiar, lado = _decisao
    registro = {}  # montado abaixo; fica {} se montar_registro falhar
    try:
        estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
        fontes_boato = []
        if estado == "ok" and isinstance(dados, dict):
            fontes_boato = sorted({(b or {}).get("fonte") for b in (dados or {}).get("boatos", [])
                                   if isinstance(b, dict) and b.get("par") == par and b.get("fonte")})
        registro = _SENTIMENTO_MOD.montar_registro_rotacao_boato(
            par, lado, score_tec, int(delta or 0), score_aj, limiar,
            {"id": boato_id, "titulo": (alerta or {}).get("titulo"),
             "probabilidade": (alerta or {}).get("probabilidade"),
             "fonte": (alerta or {}).get("fonte"),
             "url": (alerta or {}).get("url"),
             "tipo_evento": (alerta or {}).get("tipo_evento"),
             "sentimento": (alerta or {}).get("sentimento")},
            contribs, consenso, motivo, fontes=fontes_boato)
        _seguro(_grupo_registrar_decisao, registro)
    except Exception as exc:
        log("[GatilhoBoato] falha ao registrar decisao %s: %s" % (par, exc))
    if consenso in ("aprovado", "rejeitado") or _descartar_boato:
        try:
            estado2, dados2 = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado2 == "ok" and isinstance(dados2, dict):
                _SENTIMENTO_MOD.marcar_boato_avaliado(dados2, boato_id)
                _seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados2)
        except Exception as exc:
            log("[GatilhoBoato] falha ao marcar boato avaliado %s: %s" % (boato_id, exc))
        # Dedup local (varredura viva): vale mesmo com o B2 fora — a
        # varredura persiste o conjunto em assistente_estado.json.
        if boato_id:
            try:
                _SENTIMENTO_AVALIADOS_LOCAL.add(str(boato_id))
            except Exception:
                pass
            # Dedup por chave ESTAVEL (correcao B1, 10/12): o id muda
            # a cada rodada; sem a chave, o mesmo boato re-disparava
            # o gatilho a cada varredura. O id continua valendo p/ o
            # caminho antigo (B2: ids persistidos).
            try:
                _chave = (_SENTIMENTO_MOD._chave_boato_str(alerta)
                          if _SENTIMENTO_MOD is not None else "")
                if _chave:
                    _SENTIMENTO_AVALIADOS_LOCAL.add(_chave)
            except Exception:
                pass
    # Alerta da DECISAO FINAL (Danilo 09/12, formato refinado; ordem
    # 10/12 16:30 — reverte a supressao da correcao B1 do P0.5): so
    # quando o gatilho >=60% disparou E o grupo decidiu
    # ("aprovado"/"rejeitado"): mensagem RESUMIDA — so o fato, a
    # moeda, a hora e a decisao final (entrou ou nao + porque). Nada
    # por varredura sem fato; "adiado"/"erro" nao mandam nada. O
    # dedup vive em _BOATOS_DECISAO_ENVIADA (memoria) e em
    # assistente_estado.json (a varredura viva persiste).
    if consenso in ("aprovado", "rejeitado") and boato_id:
        # Dedup do alerta por chave ESTAVEL (correcao B1, 10/12): o id
        # muda a cada rodada; sem a chave, o alerta re-enviava a cada
        # re-decisao do mesmo boato. O id continua valendo p/ o
        # caminho antigo (B2: ids persistidos).
        try:
            _chave_dec = (_SENTIMENTO_MOD._chave_boato_str(alerta)
                          if _SENTIMENTO_MOD is not None else "")
        except Exception:
            _chave_dec = ""
        if boato_id not in _BOATOS_DECISAO_ENVIADA and not (_chave_dec and _chave_dec in _BOATOS_DECISAO_ENVIADA):
            _texto_dec = _texto_decisao_boato_telegram(alerta, par, consenso, motivo)
            if _texto_dec:
                # Marca SO APOS o envio efetivo (NB-4).
                if _seguro(_tg_enviar_com_voz, _texto_dec):
                    _BOATOS_DECISAO_ENVIADA.add(str(boato_id))
                    if _chave_dec:
                        _BOATOS_DECISAO_ENVIADA.add(_chave_dec)
                    log("[GatilhoBoato] decisao %s p/ %s (boato %s) registrada; alerta Telegram enviado."
                        % (consenso, par, boato_id))
                else:
                    log("[GatilhoBoato] decisao %s p/ %s (boato %s) registrada; envio do alerta falhou, sem marcar."
                        % (consenso, par, boato_id))
            else:
                log("[GatilhoBoato] decisao %s p/ %s (boato %s) registrada; alerta vazio, nao enviado."
                    % (consenso, par, boato_id))

def _sentimento_gatilho_boato_um(alerta, _item_vivo=None):
    """Avalia UM boato forte (p>=60%, fora do leque) para uma vaga do leque (P1: sem ancora fixa).
    Fail-safe: qualquer excecao -> log + nada muda, sem entrada. So
    registra "rotacao_boato" em decisoes_grupo e marca o boato como
    avaliado quando o grupo DECIDIU (aprovado/rejeitado). "Adiado"
    (sem vaga livre, sem dados, B2 falhou) NAO marca: tenta de novo na
    proxima varredura, enquanto o boato estiver fresco (24h)."""
    if _SENTIMENTO_MOD is None:
        return
    par = (alerta or {}).get("par")
    boato_id = (alerta or {}).get("item_id") or (alerta or {}).get("id")
    if not par:
        return
    _descartar_boato = False
    # Default fail-safe: qualquer excecao antes de decidir registra "erro".
    _decisao = ("erro", "falha interna na avaliacao do boato %s; nada mudou, sem entrada." % par,
                {}, None, 0, None, None, None)
    try:
        # E-F1: par invalido (ex.: USDTUSDT) nao e avaliavel e nao e
        # retryavel — registra "erro" e marca o boato como avaliado
        # (diferente de "adiado", que tenta de novo na proxima varredura).
        _validador_par = (getattr(_SENTIMENTO_MOD, "par_valido", None)
                          or getattr(_SENTIMENTO_MOD, "_par_valido", None))
        if callable(_validador_par) and not _validador_par(par):
            _decisao = ("erro", "par invalido %r; boato descartado sem avaliacao." % par,
                        {}, None, 0, None, None, None)
            _descartar_boato = True
            raise RuntimeError("par invalido descartado")
        if _item_vivo is not None:
            # VARREDURA VIVA (conserto 10/12): o boato vem em memoria —
            # o delta sai do item (p>=60% -> fator 1,0), sem ler o B2.
            # Registro/marcacao continuam best-effort via _estudos_salvar
            # (R2-only na pane); nada aqui trava sem o B2.
            delta, motivo_boato, detalhes_boato = _SENTIMENTO_MOD.efeito_boato_vivo(_item_vivo)
            dados = {}
        else:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado != "ok" or not isinstance(dados, dict):
                _decisao = ("erro", "memoria comum ilegivel no B2; avaliacao do boato adiada, nada mudou.",
                            {}, None, 0, None, None, None)
                raise RuntimeError("memoria comum ilegivel")
            delta, motivo_boato, detalhes_boato = _SENTIMENTO_MOD.efeito_boato(par, dados)
        sent_lev = {"ok": True, "delta": int(delta), "motivo": motivo_boato,
                    "detalhes": (detalhes_boato or [])[:3], "linha_prompt": ""}
        saldo_info = _seguro(consultar_saldo)
        saldo_usdt = float(saldo_info.get("saldo") or 0.0) if saldo_info else 0.0
        capital_disp = float(saldo_info.get("disponivel") or saldo_usdt) if saldo_info else saldo_usdt
        res_detalhado = _seguro(_resultados_cache) or {}
        abertas = _seguro(_posicoes_abertas)
        if abertas is None:
            _decisao = ("erro", "sem leitura das posicoes abertas; avaliacao do boato adiada, nada mudou.",
                        {}, None, int(delta), None, None, None)
            raise RuntimeError("posicoes indisponiveis")
        if len(abertas) >= MAX_POSICOES_ABERTAS:
            _decisao = ("adiado", "sem vaga livre: %d posicao(oes) aberta(s); o boato sera reavaliado na proxima varredura." % len(abertas),
                        {}, None, int(delta), None, None, None)
            raise RuntimeError("sem vaga livre")
        if any((p or {}).get("simbolo") == par for p in abertas):
            _decisao = ("adiado", "posicao ja aberta em %s; nada a avaliar." % par,
                        {}, None, int(delta), None, None, None)
            raise RuntimeError("posicao ja aberta")
        # Freios da conta toda (pausa manual, cooldown, kill-switch diario).
        bloqueio = _seguro(_bloqueio_entrada, saldo_usdt, res_detalhado, par)
        if bloqueio:
            _decisao = ("adiado", "freio da conta: %s; o boato sera reavaliado na proxima varredura." % bloqueio,
                        {}, None, int(delta), None, None, None)
            raise RuntimeError("freio da conta")
        sinal = _seguro(calcular_sinal_tecnico, par)
        if not sinal:
            # E-B14: sem klines NAO significa "tentar de novo" quando o
            # par nem existe na Binance (simbolo errado/inexistente).
            # exchangeInfo publico (sem assinatura) desempata: par
            # ausente => erro definitivo (sem "adiado", sem re-tentativa,
            # sem registro "rotacao_boato"); exchangeInfo ilegivel =>
            # transitorio, mantem "adiado" (tenta na proxima varredura).
            _info_ex = _seguro(binance_request, "GET", "/fapi/v1/exchangeInfo",
                               {"symbol": par}, assinado=False)
            _listado = (isinstance(_info_ex, dict)
                        and any((s or {}).get("symbol") == par
                                for s in (_info_ex.get("symbols") or [])))
            if isinstance(_info_ex, dict) and not _listado:
                _gatilho_boato_registrar_erro(
                    alerta, par,
                    "sem dados tecnicos e par ausente no exchangeInfo da Binance: "
                    "simbolo nao negociavel (%s); avaliacao encerrada, sem 'adiado'." % par,
                    fontes=sorted({(b or {}).get("fonte") for b in (dados or {}).get("boatos", [])
                                   if isinstance(b, dict) and b.get("par") == par and b.get("fonte")}))
                return
            _decisao = ("adiado", "sem dados tecnicos de %s neste ciclo (sem preco/klines na Binance — verificar se o simbolo foi extraido certo do boato); o boato sera reavaliado na proxima varredura." % par,
                        {}, None, int(delta), None, None, None)
            raise RuntimeError("sem dados tecnicos")
        # Analista (1/2): score AJUSTADO (tecnico + delta do boato) vs
        # limiar dinamico. Abaixo do limiar, nem o boato >=60% entra.
        sel = _seguro(_avaliar_candidato, par, sinal, saldo_usdt, res_detalhado,
                      bonus_boato=int(delta)) or {}
        score_tec = int(sinal.get("score") or 0)
        score_aj = int(sel.get("score_ajustado", score_tec + int(delta)))
        limiar = sel.get("limiar")
        lado = sel.get("lado_local") or ("BUY" if score_aj > 0 else "SELL")
        contribs = {
            "sentimento": _seguro(_grupo_sentimento_contribuicao, par, lado, sent_lev) or {},
            "observador": _seguro(_grupo_observador_contribuicao, par, sinal) or {},
        }
        if not sel.get("eligivel"):
            _decisao = ("rejeitado",
                        "Grupo NAO aprovou %s: %s" % (par, sel.get("motivo") or "sem elegibilidade"),
                        contribs, score_tec, int(delta), score_aj, limiar, lado)
            raise RuntimeError("rejeitado pelo analista (elegibilidade)")
        # Analista (2/2): o LLM confirma a entrada citando o boato.
        preco = _seguro(_preco_atual, par) or 0.0
        prompt = ("Voce e o Zeus Trader (Binance Futures Demo). Boato forte "
                  "fora do leque: %s (%s, p=%d%%, %s, %s). Score tecnico %+d, "
                  "bonus do boato %+d, score ajustado %+d, limiar dinamico %s. "
                  "Preco atual %s: %s | Saldo Demo: %.2f USDT | Alavancagem %dx. "
                  "Confirme %s SOMENTE se o boato + o grafico justificam entrar "
                  "AGORA numa vaga do leque (sem ancora fixa); senao WAIT. "
                  "Responda APENAS um JSON valido com: "
                  "{\"acao\": \"%s\"|\"WAIT\", \"motivo\": \"texto curto em portugues\"}"
                  % ((alerta or {}).get("moeda") or par,
                     (alerta or {}).get("tipo_evento") or "outro",
                     int((alerta or {}).get("probabilidade") or 0),
                     (alerta or {}).get("fonte") or "?",
                     ((alerta or {}).get("titulo") or "")[:100],
                     score_tec, int(delta), score_aj,
                     limiar if limiar is not None else "n/d",
                     par, preco, saldo_usdt, int(LEVERAGE), lado, lado))
        # Analista (2/2): a Muse confirma a entrada citando o boato
        # (ponte de trade, E2). O job leva o prompt verbatim + snapshot;
        # o ciclo devolve sem registrar e o poll aplica o veredito
        # (revalidacao obrigatoria) e finaliza o boato la. Sem job, o
        # boato nao e avaliado neste ciclo (fail-closed, tenta de novo
        # na proxima varredura).
        if _ponte_trade_ativa():
            _dados_boato = {
                "par": par, "boato_id": boato_id, "lado": lado,
                "score_tec": score_tec, "delta": int(delta),
                "score_aj": score_aj, "limiar": limiar, "preco": preco,
                "saldo_usdt": saldo_usdt, "capital_disp": capital_disp,
                "alerta": {"moeda": (alerta or {}).get("moeda"),
                           "tipo_evento": (alerta or {}).get("tipo_evento"),
                           "probabilidade": (alerta or {}).get("probabilidade"),
                           "fonte": (alerta or {}).get("fonte"),
                           "titulo": ((alerta or {}).get("titulo") or "")[:100],
                           "registrado_ts": (alerta or {}).get("registrado_ts")},
                "motivo_boato": motivo_boato,
            }
            _chave_boato = "entrada_boato:%s:%s:score%+d:limiar%s" % (
                par, lado, score_aj, limiar)
            _esc = _seguro(_ponte_trade_escrever, "entrada_boato",
                           "boato %s %s score%+d limiar%s" % (
                               par, lado, score_aj, limiar),
                           _chave_boato, prompt, _dados_boato)
            if _esc and _esc.get("ok"):
                log("[PonteTrade] boato %s: job %s escrito; veredito a caminho."
                    % (par, _esc.get("job_id")))
                return
            _decisao = ("erro",
                        "ponte de trade indisponivel (%s); boato nao avaliado neste ciclo."
                        % ((_esc or {}).get("erro") or "sem detalhe"),
                        contribs, score_tec, int(delta), score_aj, limiar, lado)
            raise RuntimeError("ponte de trade indisponivel")
        resp = _seguro(chamar_ia, prompt, "", json_mode=True)
        dec_llm = _seguro(extrair_json, resp) or {}
        acao_llm = str(dec_llm.get("acao", "WAIT")).upper().strip()
        motivo_llm = str(dec_llm.get("motivo", ""))[:140]
        if acao_llm != lado:
            _decisao = ("rejeitado",
                        "Grupo NAO aprovou %s: LLM nao confirmou %s (%s)."
                        % (par, lado, motivo_llm or "sem motivo"),
                        contribs, score_tec, int(delta), score_aj, limiar, lado)
            raise RuntimeError("rejeitado pelo LLM")
        _decisao = _sentimento_gatilho_boato_pos_confirmacao(
            alerta, par, boato_id, score_tec, int(delta), score_aj, limiar,
            lado, contribs, motivo_llm, saldo_usdt, capital_disp, abertas,
            res_detalhado, sel, preco)

    except Exception as exc:
        log("[GatilhoBoato] %s: %s" % (par, exc))
    _sentimento_gatilho_boato_finalizar(alerta, par, boato_id, _decisao, _descartar_boato)



def _grupo_sentimento_contribuicao(simbolo, lado, sent_lev=None):
    """Contribuição do agente de sentimento para a decisão do grupo. Sem o
    levantamento (ou sem módulo/B2), registra ABSTENÇÃO com o motivo — nunca
    inventa sinal e nunca veta sozinho: sentimento é consultivo; quem arbitra
    é o analista (o LLM recebe a linha de sentimento no prompt)."""
    lev = sent_lev if isinstance(sent_lev, dict) and sent_lev else _grupo_sentimento_levantar(simbolo)
    base = {"agente": "sentimento", "fonte": "ponte_trade (analise ao vivo no veredito; B2 nao alimenta noticias)",
            "delta": lev.get("delta", 0), "motivo": lev.get("motivo", ""),
            "detalhes": (lev.get("detalhes") or [])[:3]}
    if not lev.get("ok"):
        base["voto"] = "abstencao"
        return base
    delta = int(lev.get("delta") or 0)
    dir_delta = 1 if delta > 0 else (-1 if delta < 0 else 0)
    dir_lado = 1 if lado == "BUY" else -1
    if dir_delta == 0:
        base["voto"] = "neutro"
    elif dir_delta == dir_lado:
        base["voto"] = "a favor"
    else:
        base["voto"] = "contra"
    return base


def _grupo_observador_contribuicao(simbolo, sinal):
    """Contribuição do observador (monitor ao vivo): o que ele viu neste ciclo —
    cruzamento confirmado, regime 1h, score. O observador INFORMA; não vota
    contra nem a favor sozinho: os fatos dele alimentam o analista."""
    ev = _seguro(_cruzamento_evento_do_ciclo, simbolo)
    sinal = sinal or {}
    cruz = None
    if isinstance(ev, dict):
        cruz = {"id": ev.get("id"), "origem": ev.get("origem")}
    return {"agente": "observador", "voto": "informa",
            "motivo": ("cruzamento confirmado %s neste ciclo; regime 1h %s"
                       % (cruz.get("id") if cruz else "nenhum",
                          sinal.get("tendencia_1h") or "n/d")),
            "cruzamento": cruz, "regime_1h": sinal.get("tendencia_1h"),
            "score": sinal.get("score")}


def _grupo_analista_contribuicao(simbolo, lado, sel, sinal, motivo_decisao):
    """Contribuição do analista: score vs limiar dinâmico + o motivo da
    confirmação (LLM ou sinal local forte). O analista é o árbitro do grupo:
    é ele quem pesa as contribuições de sentimento e observador."""
    sel = sel or {}
    sinal = sinal or {}
    score = sinal.get("score")
    limiar = sel.get("limiar")
    lim_motivo = sel.get("limiar_motivo") or ""
    if isinstance(score, int) and limiar is not None:
        motivo = (f"score {score:+d} vs limiar dinâmico {limiar} ({lim_motivo}); "
                  f"{str(motivo_decisao)[:120]}")
        sm = (sel or {}).get("stats_moeda") or {}
        if sm.get("n"):
            motivo += f" | {simbolo}: {sm['n']} trades"
            if sm.get("winrate") is not None:
                motivo += f", acerto {sm['winrate'] * 100:.0f}%"
            if (sel or {}).get("moeda_ruim"):
                motivo += " (moeda ruim: piso ±3)"
    else:
        motivo = str(motivo_decisao)[:160]
    return {"agente": "analista", "voto": "a favor", "motivo": motivo,
            "score": score, "limiar": limiar, "limiar_motivo": lim_motivo}


_GUARDA_PERDA_TOTAL_PCT = 20.0  # halt de novas entradas a 20% de drawdown desde o pico (teto: 30%)
_GUARDA_CACHE_SALDO = {"ts": 0.0, "patrimonio": None}  # cache 60 s de consultar_saldo()


def _guarda_patrimonio():
    """Patrimônio atual (saldo + pnl não realizado), com cache de 60 s. None se indisponível."""
    agora = time.time()
    if (_GUARDA_CACHE_SALDO.get("patrimonio") is not None
            and agora - float(_GUARDA_CACHE_SALDO.get("ts") or 0) < 60):
        return _GUARDA_CACHE_SALDO["patrimonio"]
    saldo = _seguro(consultar_saldo)
    if saldo:
        try:
            patr = float(saldo.get("saldo") or 0) + float(saldo.get("pnl") or 0)
        except (TypeError, ValueError):
            patr = None
        if patr is not None:
            _GUARDA_CACHE_SALDO["ts"] = agora
            _GUARDA_CACHE_SALDO["patrimonio"] = patr
            return patr
    return _GUARDA_CACHE_SALDO.get("patrimonio")


def _guarda_pico_e_drawdown(patrimonio):
    """Lê/atualiza o pico em estado_trade.json (salvar_estado/carregar_estado);
    devolve (pico, drawdown_pct). Arma o pico inicial = patrimônio corrente.
    O pico nunca recua; só é gravado quando há novo máximo."""
    try:
        patr = float(patrimonio)
    except (TypeError, ValueError):
        return None, 0.0
    est = _seguro(carregar_estado) or {}
    try:
        pico = float(est.get("pico_saldo") or 0) or None
    except (TypeError, ValueError):
        pico = None
    if pico is None or patr > pico:
        pico = patr
        _seguro(salvar_estado, pico_saldo=pico,
                guarda_ativada_ts=int(est.get("guarda_ativada_ts") or time.time()))
    if not pico or pico <= 0:
        return pico, 0.0
    dd = (pico - patr) / pico * 100.0
    return pico, max(0.0, dd)


def _guarda_veto_drawdown(patrimonio):
    """str com o motivo do veto se drawdown >= 20%, senão None."""
    pico, dd = _guarda_pico_e_drawdown(patrimonio)
    if pico is None:
        return None
    if dd >= _GUARDA_PERDA_TOTAL_PCT:
        return ("guarda de perda total: drawdown %.1f%% desde o pico (limite %.0f%%; teto 30%%)"
                % (dd, _GUARDA_PERDA_TOTAL_PCT))
    return None


def _grupo_risco_contribuicao(simbolo, sel, qtd, preco, saldo_usdt, abertas, capital_disp, res_detalhado, margem_max_pct=None):
    """Contribuição do gerente de risco — o ÚNICO com veto no grupo. Checa o
    envelope: kill-switch diário (-2%), dimensionamento/margem total e o teto
    de perda por trade, mais a guarda de perda total (drawdown >= 20% desde o
    pico; teto 30%). Veto registrado com o motivo; sem veto, registra os
    limites que continuam valendo. margem_max_pct: teto de margem total
    autorizado para esta decisão (só veredito da Muse; None = padrão, 20%)."""
    # Escada §3: o teto de perda por trade EM USDT e R (o orcamento com que o trade foi dimensionado).
    # A regra legada (0,80% do notional) valia 3,747 USDT so no notional fixo antigo (468,48); com o
    # tamanho por R ela daria ~1-2 USDT e truncaria o stop — por isso o teto e o MAIOR dos dois.
    teto_perda = None
    if qtd and preco:
        teto_pct = abs(qtd) * preco * MAX_PERDA_NOTIONAL_PCT / 100.0 if MAX_PERDA_NOTIONAL_PCT else 0.0
        sl_sel = (sel or {}).get("sl_pct") if isinstance(sel, dict) else None
        r_usdt = abs(qtd) * preco * float(sl_sel) / 100.0 if sl_sel else 0.0
        teto_perda = round(max(teto_pct, r_usdt), 4)
    veto = None
    if res_detalhado and saldo_usdt and saldo_usdt > 0:
        liq24 = (float(res_detalhado.get("ganhos_realizados") or 0)
                 + float(res_detalhado.get("perdas_realizadas") or 0)
                 + float(res_detalhado.get("taxas_e_funding") or 0))
        if liq24 <= -saldo_usdt * LIMITE_PERDA_DIA_PCT / 100.0:
            veto = (f"kill-switch diário -{LIMITE_PERDA_DIA_PCT:.0f}%: "
                    f"resultado 24h {liq24:+.2f} USDT.")
    if veto is None:
        _patr = _seguro(_guarda_patrimonio)
        if _patr is not None:
            _veto_guarda = _seguro(_guarda_veto_drawdown, _patr)
            if _veto_guarda:
                veto = _veto_guarda
    if veto is None and sel:
        dim = _seguro(_checar_dimensionamento, capital_disp, preco, sel.get("sl_pct"),
                      simbolo, abertas, saldo_usdt, margem_max_pct)
        if dim:
            veto = f"dimensionamento: {dim}"
    if veto is None:
        mg = _seguro(_motivo_margem_total, saldo_usdt, qtd, preco, abertas, margem_max_pct)
        if mg:
            veto = f"margem total: {mg}"
    if veto:
        return {"agente": "gerente_risco", "voto": "veto", "motivo": veto,
                "teto_perda_usdt": teto_perda, "kill_switch_pct": LIMITE_PERDA_DIA_PCT}
    motivo_aprov = (f"aprovado: teto de perda por trade {teto_perda} USDT; "
                    f"kill-switch -{LIMITE_PERDA_DIA_PCT:.0f}% armado; margem ok")
    # P1: funding contra o lado a >= 0,10%/h vai visivel no motivo (o veto de
    # entrada ja bloqueia > 0,05%/8h; aqui o custo/hora fica registrado).
    try:
        _sel_sinal = (sel or {}).get("sinal") if isinstance(sel, dict) else None
        _lado_r = (sel or {}).get("lado_local") if isinstance(sel, dict) else None
        if _lado_r and qtd and preco:
            _custo_r = _funding_custo_hora(simbolo, _lado_r, sinal=_sel_sinal,
                                           notional=abs(qtd) * preco,
                                           r_usdt=abs(qtd) * preco * float((sel or {}).get("sl_pct") or 0.0) / 100.0)
            if _custo_r and _custo_r.get("hora_pct", 0.0) >= FUNDING_HORA_ATENCAO_PCT:
                motivo_aprov += ("; funding contra %s a %.3f%%/h (~%.2f USDT/h = %.2f R/h)"
                                 % (_lado_r, _custo_r["hora_pct"], _custo_r["hora_usdt"], _custo_r["hora_r"]))
    except Exception:
        pass
    return {"agente": "gerente_risco", "voto": "a favor",
            "motivo": motivo_aprov,
            "teto_perda_usdt": teto_perda, "kill_switch_pct": LIMITE_PERDA_DIA_PCT}


def _grupo_executor_contribuicao(simbolo, sp):
    """Contribuição do executor: spread medido, alavancagem e filtros — as
    travas dele já rodaram antes da ordem neste ciclo. Se alguma travou, o
    grupo nem se reúne (a decisão já é WAIT); aqui ele confirma que está apto."""
    if sp is None:
        motivo = f"apto (spread não medido neste ciclo; alavancagem {LEVERAGE}x; filtros ok)"
    else:
        motivo = (f"apto: spread {sp:.3f}% (teto {MAX_SPREAD_PCT:.3f}%), "
                  f"alavancagem {LEVERAGE}x, filtros ok")
    return {"agente": "executor", "voto": "a favor", "motivo": motivo,
            "spread_pct": sp}


def _grupo_registrar_decisao(registro):
    """Grava a decisão do grupo na memória comum (estudos_mercado.json, chave
    "decisoes_grupo") — mesmo padrão de _limiar_estudos_gravar: leitura falhada
    NUNCA sobrescreve o arquivo (as outras chaves — cruzamentos, limiares,
    noticias, boatos — não podem sumir por uma leitura falhada). Retenção de
    180 dias, teto de 200 decisões. Nunca levanta; falha vira log e o ciclo
    segue (o registro também vai para trades/log_*.json via log_acao)."""
    try:
        with _lock_limiar:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado in ("erro", "sem_credenciais"):
                log(f"[Grupo] Memória comum ilegível (estado={estado}); decisão registrada só no log do trade.")
                return False
            if estado == "ausente":
                dados = {}
            if not isinstance(dados, dict):
                log("[Grupo] estudos_mercado.json inválido no B2; decisão registrada só no log do trade.")
                return False
            lista = dados.get("decisoes_grupo")
            if not isinstance(lista, list):
                lista = []
            lista = [r for r in lista if isinstance(r, dict)]
            lista.append(registro)
            agora = time.time()
            lista = [r for r in lista
                     if agora - float(r.get("ts_epoch") or agora) <= GRUPO_DECISOES_RETENCAO_DIAS * 86400]
            dados["decisoes_grupo"] = lista[-GRUPO_DECISOES_MAX:]
            return bool(_seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados))
    except Exception as e:
        log(f"[Grupo] Falha ao gravar decisão na memória comum: {e}")
        return False

_NAO_ENTRADA_MIN_SEG = 900  # throttle de nao_entradas por simbolo (§3.2)
_ultima_nao_entrada = {}    # simbolo -> (motivo, ts): dedup em memoria
_ULTIMO_SALDO = {"usdt": None, "ts": 0}  # saldo visto por ultimo (E-B11)


def _resumo_agentes(contribs):
    """(votos, veto): {agente: voto} + nome de quem vetou (ou None)."""
    contribs = contribs or {}
    votos = {}
    veto = None
    for nome, c in contribs.items():
        voto = (c or {}).get("voto") if isinstance(c, dict) else None
        votos[nome] = voto
        if voto == "veto" and veto is None:
            veto = nome
    return votos, veto


def _grupo_anexar_lista_estudos(chave, registros, teto):
    """Anexa 1 registro (dict) ou N (lista) a uma lista de
    estudos_mercado.json, com teto de mais novos. Mesmo padrao de
    _grupo_registrar_decisao: download FRESCO (nunca o cache — ele pode
    estar 60 s atrasado e uma escrita por cima perderia decisoes);
    leitura falhada NUNCA sobrescreve o arquivo. Nunca levanta."""
    try:
        if isinstance(registros, dict):
            registros = [registros]
        with _lock_limiar:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado in ("erro", "sem_credenciais"):
                log(f"[Grupo] Memoria comum ilegivel (estado={estado}); registro em '{chave}' so no log.")
                return False
            if estado == "ausente":
                dados = {}
            if not isinstance(dados, dict):
                log(f"[Grupo] estudos_mercado.json invalido no B2; registro em '{chave}' so no log.")
                return False
            lista = dados.get(chave)
            if not isinstance(lista, list):
                lista = []
            lista = [r for r in lista if isinstance(r, dict)]
            lista.extend(registros)
            dados[chave] = lista[-int(teto):]
            return bool(_seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados))
    except Exception as e:
        log(f"[Grupo] Falha ao gravar '{chave}' na memoria comum: {e}")
        return False


def _grupo_escrever_campo_estudos(chave, valor):
    """Escreve UM campo (dict) em estudos_mercado.json — p/ o resumo
    derivado do monitor (E-B06). Mesmo padrao fail-safe de cima."""
    try:
        with _lock_limiar:
            estado, dados = _seguro(_b2_baixar_detalhado, GRUPO_ESTUDOS_B2) or ("erro", None)
            if estado in ("erro", "sem_credenciais") or not isinstance(dados, dict):
                log(f"[Grupo] Memoria comum ilegivel; campo '{chave}' nao escrito.")
                return False
            dados[chave] = valor
            return bool(_seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, dados))
    except Exception as e:
        log(f"[Grupo] Falha ao gravar campo '{chave}': {e}")
        return False


_NAO_EXEC_PONTE_TS = {}  # (simbolo,gate) -> ts ultimo evento na ponte (throttle 5min)


def _registrar_nao_execucao(job_id, simbolo, lado, gate, motivo, valores=None):
    """BUY/SELL aprovado que nao virou ordem: evento B2 + Telegram +
    ponte/repo (evento_trade visivel p/ equipe, throttle 5min por
    simbolo+gate). Best-effort, nunca levanta nem atrasa o ciclo.
    Causa 15/12: FHE aprovado 2 rodadas e gate so existia em
    B2/Telegram/log local - equipe cega, trade parado sem prova."""
    if _NAO_EXEC_MOD is None:
        return None
    ev = _NAO_EXEC_MOD.registrar(
        job_id, simbolo, lado, gate, motivo, valores or {},
        gravar=lambda ev: _grupo_anexar_lista_estudos("nao_execucoes", ev, 50),
        notificar=lambda ev: _tg_enviar_com_voz(
            "nao_execucao: %s %s aprovado nao entrou. Gate=%s. %s (job %s)"
            % (ev["lado"], ev["simbolo"], ev["gate"], ev["motivo"], ev["job_id"])))
    try:
        _agora = time.time()
        _chave = (str(simbolo or ""), str(gate or ""))
        if _agora - _NAO_EXEC_PONTE_TS.get(_chave, 0) >= 300:
            _NAO_EXEC_PONTE_TS[_chave] = _agora
            _dados = dict(valores or {})
            _dados.update({"simbolo": simbolo, "lado": lado, "gate": gate,
                           "motivo": str(motivo or "")[:500],
                           "job_id": job_id, "tipo": "nao_execucao"})
            _seguro(_ponte_trade_evento, "nao_execucao", _dados)
    except Exception:
        pass
    return ev


def _grupo_registrar_nao_entrada(simbolo, score, limiar, motivo, origem="ciclo"):
    """Uma nao-entrada em 'nao_entradas' (teto 50). Throttle: por
    simbolo, no maximo 1x a cada _NAO_ENTRADA_MIN_SEG, OU imediato
    quando o motivo muda em relacao ao ultimo registrado."""
    agora = time.time()
    ultimo = _ultima_nao_entrada.get(simbolo) or (None, 0)
    if (motivo or "") == (ultimo[0] or "") and agora - ultimo[1] < _NAO_ENTRADA_MIN_SEG:
        return False
    registro = {
        "ts": datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00"),
        "ts_epoch": int(agora),
        "simbolo": simbolo, "score": score, "limiar": limiar,
        "motivo": (motivo or "")[:300], "origem": origem,
    }
    if _grupo_anexar_lista_estudos("nao_entradas", registro, 50):
        _ultima_nao_entrada[simbolo] = (motivo or "", agora)
        return True
    return False


def _grupo_registrar_nao_entradas_de_avaliacoes(avaliacoes):
    """Todas as avaliacoes nao-elegiveis de UM ciclo viram nao_entradas.
    Chamar 1x por ciclo, logo apos _contar_bloqueios(avaliacoes)."""
    n = 0
    for a in avaliacoes or []:
        if a.get("eligivel"):
            continue
        sinal = a.get("sinal") or {}
        if _grupo_registrar_nao_entrada(a.get("simbolo"), sinal.get("score"),
                                        a.get("limiar"), a.get("motivo"), origem="avaliacao"):
            n += 1
    return n


def _diagnostico_risco_observador():
    """Diagnostico READ-ONLY (sem ordem, sem mudar parametro), 1x/hora
    + sob demanda ('zeus diagnostico'). Devolve as linhas de texto p/
    o relatorio; os registros vao p/ 'diagnosticos' (teto 50, em lote:
    1 leitura + 1 escrita no B2 por execucao). Nunca levanta."""
    linhas = []
    registros = []
    agora = time.time()
    ts_iso = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00")

    def _reg(agente, decisao, motivo, evidencia, entrada=None):
        registros.append({"agente": agente, "ts": ts_iso,
                          "entrada": entrada or {}, "decisao": decisao,
                          "motivo": motivo, "evidencia": evidencia})

    # (a) RISCO — reusa _grupo_risco_contribuicao (bot L4483).
    try:
        saldo_info = _seguro(consultar_saldo)
        saldo_usdt = float((saldo_info or {}).get("saldo") or 0.0) if saldo_info else 0.0
        capital_disp = float((saldo_info or {}).get("disponivel") or saldo_usdt) if saldo_info else saldo_usdt
        res_detalhado = _seguro(_resultados_cache) or {}
        abertas = _seguro(_posicoes_abertas)
        if saldo_info is None:
            _reg("gerente_risco", "erro", "sem leitura do saldo na Binance; risco nao avaliado.",
                 {"saldo_usdt": None})
            linhas.append("• Risco: sem leitura do saldo (Binance); veredicto adiado.")
        elif not abertas:
            risco = _seguro(_grupo_risco_contribuicao, BINANCE_SYMBOL, None, 0,
                            _seguro(_preco_atual, BINANCE_SYMBOL), saldo_usdt, [], capital_disp, res_detalhado) or {}
            liq24 = (float(res_detalhado.get("ganhos_realizados") or 0)
                     + float(res_detalhado.get("perdas_realizadas") or 0)
                     + float(res_detalhado.get("taxas_e_funding") or 0))
            _reg("gerente_risco", risco.get("voto") or "erro",
                 "sem posicao aberta: so o envelope (kill-switch) foi avaliado. %s" % (risco.get("motivo") or ""),
                 {"teto_perda_usdt": risco.get("teto_perda_usdt"),
                  "kill_switch_pct": LIMITE_PERDA_DIA_PCT, "liq24_usdt": round(liq24, 4),
                  "saldo_usdt": saldo_usdt})
            linhas.append("• Risco: sem posicao aberta — envelope ok (%s; 24h %+.2f USDT)."
                         % (risco.get("motivo") or "sem veredicto", liq24))
        else:
            for p in abertas:
                simbolo = (p or {}).get("simbolo")
                preco = _seguro(_preco_atual, simbolo)
                est = carregar_estado()
                sel = {"sl_pct": est.get(_k("sl_pct", simbolo))}
                risco = _seguro(_grupo_risco_contribuicao, simbolo, sel, abs(p.get("qtd") or 0),
                                preco, saldo_usdt, abertas, capital_disp, res_detalhado) or {}
                _reg("gerente_risco", risco.get("voto") or "erro", risco.get("motivo") or "",
                     {"simbolo": simbolo, "qtd": p.get("qtd"), "preco": preco,
                      "teto_perda_usdt": risco.get("teto_perda_usdt"),
                      "kill_switch_pct": risco.get("kill_switch_pct")},
                     entrada={"simbolo": simbolo, "qtd": p.get("qtd")})
                linhas.append("• Risco %s: %s (%s)." % (simbolo, risco.get("voto") or "?",
                                                       (risco.get("motivo") or "")[:120]))
    except Exception as e:
        _reg("gerente_risco", "erro", "falha no diagnostico de risco: %s" % e, {})
        linhas.append("• Risco: falha no diagnostico (%s)." % e)

    # (b) OBSERVADOR — scan puro de niveis (sem tocar no tick de 1 min:
    # nao enfileira, nao registra em 'cruzamentos[]').
    try:
        pares = _leque_pares_cache() or [BINANCE_SYMBOL]
        ema200_por_par = _seguro(_cruzamentos_ema200_por_par) or {}
        open24h_por_par = _seguro(_cruzamentos_abertura_24h, pares) or {}
        n_niveis = 0
        for par in pares:
            preco = _seguro(_preco_atual, par)
            if not preco:
                _reg("observador", "erro", "sem preco de %s na Binance." % par,
                     {"simbolo": par})
                continue
            ema200 = ema200_por_par.get(par)
            cruz_24h = None
            k1h = _seguro(buscar_klines, "1h", 260, par)  # 1 chamada/par
            if k1h:
                _e, cruz_24h = _ema200_e_cruzamentos([c[3] for c in k1h])
                if ema200 is None:
                    ema200 = _e
            niveis = []
            if _ALERTAS_PRECO_MOD is not None:
                niveis = _seguro(_ALERTAS_PRECO_MOD.niveis_armados, par, preco, ema200,
                                 open24h_por_par.get(par)) or []
            if not niveis:
                _reg("observador", "sem_evento",
                     "nenhum nivel armado em %s (preco %.4f)." % (par, preco),
                     {"simbolo": par, "preco": preco, "ema200_1h": ema200,
                      "cruz_ema200_24h": cruz_24h})
                linhas.append("• Observador %s: sem nivel armado (preco %.4f)." % (par, preco))
                continue
            for nv in niveis:
                valor = nv.get("valor")
                dist = ((preco - valor) / valor * 100.0) if valor else None
                _reg("observador", "nivel_armado",
                     "%s %s em %s: nivel %s %.4f (%.2f%%)." % (
                         par, nv.get("origem"), nv.get("direcao"),
                         nv.get("origem_chave"), valor or 0, dist or 0),
                     {"simbolo": par, "origem": nv.get("origem"),
                      "origem_chave": nv.get("origem_chave"),
                      "direcao": nv.get("direcao"), "valor": valor,
                      "distancia_pct": round(dist, 2) if dist is not None else None,
                      "preco": preco, "ema200_1h": ema200,
                      "cruz_ema200_24h": cruz_24h},
                     entrada={"simbolo": par, "preco": preco})
                n_niveis += 1
            linhas.append("• Observador %s: %d nivel(is) armado(s) (%s)." % (
                par, len(niveis),
                ", ".join("%s %.4f" % (n.get("origem"), n.get("valor") or 0) for n in niveis[:3])))
        try:
            estado_a = _assistente_estado_carregar()
            sem_reg = (estado_a.get("cruzamentos_sem_registro_24h") or {}).get("n", 0)
            linhas.append("• Tick cruzamentos 1min: %s (falhas de registro em 24h: %s)."
                         % ("ok" if not sem_reg else "ATENCÃO", sem_reg))
        except Exception:
            pass
    except Exception as e:
        _reg("observador", "erro", "falha no diagnostico do observador: %s" % e, {})
        linhas.append("• Observador: falha no diagnostico (%s)." % e)

    if registros:
        _seguro(_grupo_anexar_lista_estudos, "diagnosticos", registros, 50)
    return linhas


def _resumo_monitor_24h_escrever():
    """Deriva 'resumo_monitor_24h' de estudos_trade[] (download em cache;
    zero leituras novas) e escreve o dict em estudos_mercado.json.
    Devolve a linha p/ o relatorio. Sem estudos: sem_dados=True."""
    try:
        dados = _estudos_comuns_cache_get()
        estudos = (dados or {}).get("estudos_trade") or []
        agora = time.time()
        corte = agora - 86400
        recentes = []
        for e in estudos:
            if not isinstance(e, dict):
                continue
            try:
                ts = datetime.fromisoformat(str(e.get("saida_ts") or "").replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            if ts >= corte:
                recentes.append((ts, e))
        recentes.sort(key=lambda t: -t[0])
        por_simbolo = {}
        liquido_total = 0.0
        for _ts, e in recentes:
            liq = float(e.get("liquido") or 0.0)
            liquido_total += liq
            st = por_simbolo.setdefault(e.get("simbolo") or "?", {"n": 0, "vitorias": 0, "liquido_usdt": 0.0})
            st["n"] += 1
            st["liquido_usdt"] = round(st["liquido_usdt"] + liq, 4)
            if liq > 0:
                st["vitorias"] += 1
        resumo = {
            "ts": datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00"),
            "ts_epoch": int(agora), "janela_h": 24, "n_estudos": len(recentes),
            "por_simbolo": por_simbolo,
            "liquido_total_usdt": round(liquido_total, 4),
            "mais_recentes": [{"topico": e.get("topico") or "", "simbolo": e.get("simbolo"),
                               "lado": e.get("lado"), "liquido": e.get("liquido"),
                               "saida_ts": e.get("saida_ts")} for _ts, e in recentes[:5]],
            "sem_dados": not recentes,
        }
        _seguro(_grupo_escrever_campo_estudos, "resumo_monitor_24h", resumo)
        if not recentes:
            return "sem estudos do monitor nas ultimas 24h."
        return ("%d estudo(s) em 24h, liquido %+.2f USDT; mais recente: %s." % (
            len(recentes), liquido_total,
            (resumo["mais_recentes"][0].get("topico") or "")[:80]))
    except Exception as e:
        return "falha ao resumir o monitor (%s)." % e


# ===========================================================================
# LEQUE-R2 (10/12): o leque nasce no R2 + intercalamento B2/R2 + trava BTW
# ===========================================================================
# Danilo 14:20: quando o B2 voltar (reset 21:00), o sistema intercala
# entre B2 e R2 usando as informacoes dos dois, p/ o B2 nunca mais
# esgotar — sempre usando o R2 tambem.
# Danilo 14:24: a vaga 1 fica travada em BTWUSDT ate o grupo decidir a
# entrada ou o score do BTW deteriorar (a busca NAO para; a 2a vaga
# segue aberta; a trava e contra a troca a cada varredura).

LEQUE_TRAVA_SEMENTE = {
    "par": "BTWUSDT",
    "motivo": "Danilo 14:24 — vaga 1 travada em BTWUSDT (veredito PT-20261210-141337-E1A9)",
}
# Limiar de liberacao da trava por deterioracao (b): score fresco do
# par travado abaixo da barra de aceite (a mesma do vigia,
# VARREDURA_SCORE_MIN = 3) libera a trava.
LEQUE_TRAVA_SCORE_MIN = 3
# Janela de frescor do score p/ a trava (b): 40 min (2 varreduras).
LEQUE_TRAVA_SCORE_FRESCO_SEG = 2400


def _estudos_baixar_fresco():
    """estudos_mercado.json pela copia MAIS FRESCA (R2 + B2).

    Devolve (estado, dados, fonte): estado "ok" | "ausente" | "erro" |
    "criar_r2"; fonte "R2" | "B2" | "mesclado" | "iguais" | None.
    "ausente" SO quando R2 404 E B2 404 (B2 consultado); "criar_r2"
    quando o R2 nao tem a chave E o B2 nao pode ser consultado (403
    da pane, fatia esgotada ou erro transitorio) — o caminho de
    ESCRITA cria SO no R2 (nunca um PUT no B2, que apagaria as
    outras chaves da copia pre-06:03); o invariante de "ausente"
    fica preservado. Quando os dois lados tem copias diferentes, funde
    por frescor (nunca perde chave). Uso: SO nos caminhos de ESCRITA
    (read-modify-write sempre sobre a copia mais fresca); as leituras
    do leque seguem o caminho barato intercalado (_b2_baixar_detalhado
    + log de fonte). Nunca levanta."""
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(GRUPO_ESTUDOS_B2)
        if not _ok:
            return "erro", None, None
    except Exception:
        pass
    _est_r2, _dados_r2 = "erro", None
    try:
        from zeus_r2_espelho import baixar as _r2_baixar
        _est_r2, _raw_r2 = _r2_baixar(GRUPO_ESTUDOS_B2, log_fn=log)
        if _est_r2 == "ok" and _raw_r2:
            try:
                _dados_r2 = json.loads(bytes(_raw_r2).decode("utf-8"))
                if not isinstance(_dados_r2, dict):
                    _est_r2, _dados_r2 = "erro", None
            except Exception:
                _est_r2, _dados_r2 = "erro", None
    except Exception:
        _est_r2, _dados_r2 = "erro", None
    _b2_esgotado = False
    try:
        from zeus_b2_regra import orcamento_degradado as _orc_deg
        _b2_esgotado = bool(_orc_deg("bot"))
    except Exception:
        _b2_esgotado = False
    _est_b2, _dados_b2 = "erro", None
    if not _b2_esgotado:
        try:
            _est_b2, _dados_b2 = _seguro(_b2_tentar_b2, GRUPO_ESTUDOS_B2) or ("erro", None)
        except Exception:
            _est_b2, _dados_b2 = "erro", None
    if _est_r2 not in ("ok", "ausente"):
        _est_r2 = "erro"
    if _est_b2 not in ("ok", "ausente"):
        _est_b2 = "erro"
    if _est_r2 == "ok" and _est_b2 == "ok":
        if _dados_r2 == _dados_b2:
            return "ok", _dados_r2, "iguais"
        try:
            from zeus_r2_espelho import mesclar_dicts as _mesclar
            _fundido, _info = _mesclar(_dados_r2, _dados_b2)
        except Exception:
            return "ok", _dados_r2, "R2"
        log("[Leque] mesclado R2+B2 por frescor (R2:%d B2:%d empate:%d)."
            % (_info.get("a", 0), _info.get("b", 0), _info.get("empate", 0)))
        return "ok", _fundido, "mesclado"
    if _est_r2 == "ok":
        return "ok", _dados_r2, "R2"
    if _est_b2 == "ok":
        return "ok", _dados_b2, "B2"
    if _est_r2 == "ausente" and _est_b2 == "ausente":
        log("[Leque] ausente nos dois lados (R2 404 + B2 404) — cria do zero.")
        return "ausente", None, None
    if _est_r2 == "ausente" and _est_b2 == "erro":
        # CORRECAO B1 (pane do B2): o R2 nao tem a chave e o B2 nao
        # pode ser consultado (403, fatia esgotada ou erro
        # transitorio) — nao da p/ provar que o B2 nao tem a chave,
        # entao a criacao NAO pode partir de {} e salvar via
        # b2_salvar (o PUT no B2 apagaria as outras chaves da copia
        # pre-06:03). O caminho de escrita cria SO no R2
        # (espelhar_put direto) e a cura por frescor dobra as
        # chaves do B2 de volta apos o reset. Leitores seguem
        # vendo "erro" (ver _estudos_b2_get_estrito).
        log("[Leque] R2 sem a chave e B2 ilegivel — cria so no R2.")
        return "criar_r2", None, None
    return "erro", None, None


def _leque_decidido_ts_max(dados):
    """Maior decidido_ts das vagas do leque em `dados`, ou None.

    None quando nao ha leque/vagas ou nenhum decidido_ts numerico
    (bool nao conta) — nesse caso a guarda anti-regressao do
    _estudos_salvar nao age (comportamento atual). Nunca levanta."""
    try:
        if not isinstance(dados, dict):
            return None
        leque = dados.get("leque")
        if not isinstance(leque, dict):
            return None
        vagas = leque.get("vagas")
        if not isinstance(vagas, list):
            return None
        maior = None
        for vaga in vagas:
            if not isinstance(vaga, dict):
                continue
            ts = vaga.get("decidido_ts")
            if isinstance(ts, bool) or not isinstance(ts, (int, float)):
                continue
            if ts != ts or ts in (float("inf"), float("-inf")):
                continue
            if maior is None or ts > maior:
                maior = float(ts)
        return maior
    except Exception:
        return None


def _estudos_salvar(chave, dados):
    """Save de estudos_mercado.json SEM o risco do PUT parcial (B1
    persistente, 2a correcao do LEQUE-R2).

    O PUT no B2 funciona durante a pane de download (o teto e de
    download; o upload usa b2_get_upload_url + POST), mas o dict
    carregado durante a pane pode ser PARCIAL: com o B2 ilegivel,
    todo load devolve ("ok", {leque}) — o dict so com o leque do
    R2 — e um PUT desse dict apaga `noticias`, `cruzamentos` e
    `limiar` da copia pre-06:03 do B2, dos DOIS lados (o PUT
    espelha p/ o R2). Todos os guardas fail-closed do arquivo
    protegem so contra estado "erro"; o load parcial devolve "ok",
    entao nenhum deles segura.

    Regra: o save so vai via `b2_salvar` quando a carga FRESCA
    (neste instante) prova que o B2 contribuiu — fonte "B2",
    "iguais" ou "mesclado", ou estado "ausente" (nada em lugar
    nenhum, nada a apagar). Quando a fonte e "R2" (o B2 nao
    contribuiu: 403, fatia esgotada ou 404 do B2 — o dict pode nao
    ter as chaves do B2), o save vai SO para o R2 (espelhar_put
    direto) + marcar_cura_b2 — o mesmo tratamento da criacao. O
    estado "criar_r2" (R2 sem a chave + B2 inconsultavel) tambem
    vai so para o R2. Em "erro" (nenhum lado legivel), NAO salva.

    Apos o reset das 21:00, a cura (com fusao por frescor) dobra a
    copia do R2 de volta para o B2 sem apagar nada. A cura cega
    dentro de `b2_salvar` foi tornada merge-first (ler_b2) pelo
    mesmo motivo: sem ler o B2 antes, ela copiaria a copia parcial
    do R2 por cima da copia completa do B2.

    Mesmo contrato de `b2_salvar(chave, dados)` -> bool. Nunca
    levanta. Escopado a este arquivo: qualquer outra chave devolve
    False (erro de programacao — nao e salva por aqui).
    """
    try:
        if chave != GRUPO_ESTUDOS_B2 or not isinstance(dados, dict):
            return False
        _estado, _frescos, _fonte = _estudos_baixar_fresco()
        if _estado == "erro":
            log("[Leque] save de estudos adiado: carga fresca 'erro' "
                "(nenhum lado legivel).")
            return False
        # GUARDA ANTI-REGRESSAO DO LEQUE (12/12): varios escritores
        # carregam o dict inteiro pela leitura intercalada (primeiro
        # acerto vence, sem comparar frescor), mexem numa chave e
        # salvam o dict inteiro — um escritor com copia velha
        # regravava o leque antigo por cima de uma troca ja aplicada
        # (lost update: GIGGLE/DYM aceitos e desfeitos em 20-40 min).
        # Sem leitura nova (a carga fresca ja foi feita p/ rotear):
        # se o leque fresco tem decidido_ts (max das vagas) MAIOR
        # que o do dict do chamador, o leque fresco vence no dict
        # salvo; as outras chaves do chamador seguem valendo.
        # decidido_ts ausente/incomparavel de qualquer lado =
        # comportamento atual identico. Nao muda o roteamento
        # so-R2/B2 nem nenhuma outra chave.
        if _estado == "ok" and isinstance(_frescos, dict):
            _ts_fresco = _leque_decidido_ts_max(_frescos)
            _ts_chamador = _leque_decidido_ts_max(dados)
            if (_ts_fresco is not None and _ts_chamador is not None
                    and _ts_fresco > _ts_chamador):
                dados = dict(dados)
                dados["leque"] = _frescos.get("leque")
                log("[Leque] guarda anti-regressao: leque fresco "
                    "(decidido_ts %.0f) mantido sobre o do chamador "
                    "(%.0f) no save de estudos."
                    % (_ts_fresco, _ts_chamador))
        if _estado == "criar_r2" or (_estado == "ok" and _fonte == "R2"):
            # O B2 nao contribuiu com a carga: o dict pode nao ter as
            # chaves do B2 — salva SO no R2 + fila de cura (nunca PUT
            # no B2 com dict parcial).
            try:
                _corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            except Exception:
                return False
            try:
                from zeus_r2_espelho import espelhar_put as _r2_espelhar
                from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
                if not bool(_r2_espelhar(GRUPO_ESTUDOS_B2, _corpo,
                                         "application/json", log_fn=log)):
                    return False
                _r2_marcar(GRUPO_ESTUDOS_B2)
            except Exception:
                return False
            log("[Leque] estudos salvo so no R2 (B2 nao contribuiu na "
                "carga fresca — cura pendente).")
            return True
        # "ok" com fonte B2/iguais/mesclado, ou "ausente": o B2
        # contribuiu com a carga (ou nao tem nada) — o PUT via
        # b2_salvar e seguro (espelha p/ o R2).
        return bool(_seguro(b2_salvar, GRUPO_ESTUDOS_B2, dados))
    except Exception as _e:
        try:
            log("[Leque] save de estudos falhou: %s" % (_e,))
        except Exception:
            pass
        return False


def _estudos_b2_get_estrito(chave):
    """b2_get ESTRITO so p/ estudos_mercado.json (leque): bytes da copia
    mais fresca (R2/B2, fundida); FileNotFoundError quando ausente nos
    dois lados; _B2ErroLeitura quando nao da p/ saber — inclusive no
    estado "criar_r2" (R2 sem a chave e B2 ilegivel): a criacao so-R2
    e SO do _leque_garantir_criar, nunca do definir_vaga_b2 (que
    salvaria via b2_salvar e arriscaria o PUT no B2). Outras chaves
    delegam p/ _assistente_b2_get_estrito. E o adaptador que
    definir_vaga_b2 usa p/ o leque nascer no R2."""
    if chave != GRUPO_ESTUDOS_B2:
        return _assistente_b2_get_estrito(chave)
    estado, dados, _fonte = _estudos_baixar_fresco()
    if estado == "ok":
        try:
            return json.dumps(dados, ensure_ascii=False).encode("utf-8")
        except Exception:
            raise _B2ErroLeitura("erro", "falha ao serializar %s" % chave)
    if estado == "ausente":
        raise FileNotFoundError("Arquivo nao encontrado no cofre: %s" % chave)
    raise _B2ErroLeitura(estado, "falha ao ler %s: %s" % (chave, estado))


def _leque_trava_vigente():
    """A vaga travada do leque (dict), ou None. Carga fresca (R2/B2);
    erro de leitura -> None (a trava NAO e presumida — sem dado, a
    sugestao segue o caminho normal e o definir_vaga_b2, que carrega
    fresco de novo, barra a troca se a trava estiver la). Nunca levanta."""
    try:
        if _SENTIMENTO_MOD is None:
            return None
        _estado, _dados, _fonte = _estudos_baixar_fresco()
        if _estado != "ok" or not isinstance(_dados, dict):
            return None
        return _SENTIMENTO_MOD.vaga_travada(_dados)
    except Exception:
        return None


def _leque_trava_liberada_por_score(par):
    """True quando a trava de `par` caiu por deterioracao do score
    fresco (< LEQUE_TRAVA_SCORE_MIN, varredura recente). False = sem
    score fresco, score fora da janela, ou score ok (a trava fica).
    Nunca levanta."""
    try:
        _ultimos = _VIGIA_VARREDURA_MEMORIA.get("ultimo_score") or {}
        _score = _ultimos.get(par)
        if not isinstance(_score, int) or isinstance(_score, bool):
            return False
        _ts_map = _VIGIA_VARREDURA_MEMORIA.get("score_fresco_ts") or {}
        _ts = _ts_map.get(par) or 0
        if time.time() - float(_ts) > LEQUE_TRAVA_SCORE_FRESCO_SEG:
            return False
        if _score >= LEQUE_TRAVA_SCORE_MIN:
            return False
        return bool(_leque_liberar_trava(
            par, "score fresco %+d < %d (deterioracao)" % (_score, LEQUE_TRAVA_SCORE_MIN)))
    except Exception:
        return False


def _leque_liberar_trava(par, motivo):
    """Libera a trava da vaga de `par` (mantem a vaga no leque). True
    quando a trava foi liberada (ou nem existia); False quando nao deu
    p/ ler/salvar (a trava fica; tenta de novo depois). Nunca levanta."""
    try:
        if _SENTIMENTO_MOD is None:
            return False
        _estado, _dados, _fonte = _estudos_baixar_fresco()
        if _estado != "ok" or not isinstance(_dados, dict):
            return False
        _ok, _msg = _SENTIMENTO_MOD.liberar_trava(_dados, par, motivo)
        if not _ok:
            return False
        if _msg == "sem trava":
            return True
        if not _seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, _dados):
            log("[Leque] destravar %s falhou ao salvar; trava mantida." % par)
            return False
        _leque_cache.update(ts=0.0, pares=None)
        log("[Leque] trava liberada: %s (%s)." % (par, motivo))
        return True
    except Exception as _e:
        try:
            log("[Leque] destravar %s falhou: %s" % (par, _e))
        except Exception:
            pass
        return False


def _leque_par_no_leque(par):
    """True quando `par` ja ocupa uma vaga do leque (carga fresca).
    So p/ distinguir o log de falha do _ponte_trade_aplicar_vigia_sugestao
    ("ja esta no leque" vs "falhou no B2"). Nunca levanta."""
    try:
        if _SENTIMENTO_MOD is None:
            return False
        _estado, _dados, _fonte = _estudos_baixar_fresco()
        if _estado != "ok" or not isinstance(_dados, dict):
            return False
        return par in (_SENTIMENTO_MOD.leque_pares(_dados) or [])
    except Exception:
        return False


def _leque_garantir_criar():
    """Garante a chave 'leque' (cria do zero quando ausente nos dois
    lados, com a trava-semente no BTW; migra/cria quando legivel).
    CORRECAO B1: com o R2 sem a chave e o B2 ilegivel ("criar_r2"),
    cria SO no R2 (espelhar_put direto, sem PUT no B2 — a copia
    pre-06:03 do B2 tem outras chaves, que um PUT de {} apagaria).
    Devolve (estado, dados, criou): estado "ok"|"ausente"|"erro" (o
    da carga fresca; no caminho "criar_r2" o estado devolvido e "ok"
    quando a criacao so-R2 salvou — o leque ja existe no R2), dados
    o dict (ou None), criou True quando a chave foi criada (ou
    migrada) E salva. Fail-open: se o save falhar, loga e tenta na
    proxima varredura; nunca trava o ciclo; nunca sobrescreve um
    leque existente. Nunca levanta."""
    try:
        if _SENTIMENTO_MOD is None:
            return "erro", None, False
        _estado, _dados, _fonte = _estudos_baixar_fresco()
        if _estado == "criar_r2":
            # CORRECAO B1 (pane do B2): o R2 nao tem a chave e o B2
            # nao pode ser consultado — cria SO no R2 (espelhar_put
            # direto, sem PUT no B2: a copia pre-06:03 do B2 tem
            # outras chaves, que um PUT de {} apagaria). A chave
            # entra na fila de cura, p/ a fusao por frescor dobrar
            # as chaves do B2 de volta apos o reset.
            _dados = {}
            if not _SENTIMENTO_MOD.garantir_leque_inicial(
                    _dados, travar=LEQUE_TRAVA_SEMENTE):
                return _estado, _dados, False
            try:
                _corpo = json.dumps(_dados, ensure_ascii=False).encode("utf-8")
            except Exception:
                return _estado, _dados, False
            _ok_r2 = False
            try:
                from zeus_r2_espelho import espelhar_put as _r2_espelhar
                from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
                _ok_r2 = bool(_r2_espelhar(GRUPO_ESTUDOS_B2, _corpo,
                                           "application/json", log_fn=log))
                if _ok_r2:
                    _r2_marcar(GRUPO_ESTUDOS_B2)
            except Exception:
                _ok_r2 = False
            if not _ok_r2:
                log("[Leque] criar a chave 'leque' falhou ao salvar so no R2; "
                    "tenta na proxima varredura.")
                return _estado, _dados, False
            log("[Leque] Chave 'leque' criada so no R2 (B2 ilegivel — cura pendente; vaga 1 travada em BTWUSDT — Danilo 14:24).")
            _leque_cache.update(ts=0.0, pares=None)
            return "ok", _dados, True
        if _estado == "ausente":
            _dados = {}
        if _estado not in ("ok", "ausente") or not isinstance(_dados, dict):
            return _estado, None, False
        if not _SENTIMENTO_MOD.garantir_leque_inicial(
                _dados, travar=LEQUE_TRAVA_SEMENTE):
            return _estado, _dados, False
        if not _seguro(_estudos_salvar, GRUPO_ESTUDOS_B2, _dados):
            log("[Leque] criar a chave 'leque' falhou ao salvar; "
                "tenta na proxima varredura.")
            return _estado, _dados, False
        log("[Leque] Chave 'leque' criada (vaga 1 travada em BTWUSDT — Danilo 14:24).")
        _leque_cache.update(ts=0.0, pares=None)
        return _estado, _dados, True
    except Exception as _e:
        try:
            log("[Leque] garantir a chave falhou: %s" % _e)
        except Exception:
            pass
        return "erro", None, False


def _leque_garantir_e_resumir():
    """Garante a chave 'leque' (LEQUE-R2: cria do zero quando ausente
    nos DOIS lados, via R2, com a vaga 1 travada em BTWUSDT — Danilo
    14:24; migra o formato antigo quando legivel). Sem leitura,
    devolve o resumo do cache."""
    try:
        if _SENTIMENTO_MOD is None:
            return "modulo de sentimento indisponivel."
        _estado, _dados, _criou = _leque_garantir_criar()
        if _estado == "ok" and isinstance(_dados, dict):
            return _SENTIMENTO_MOD.leque_resumo(_dados)
        _dados2 = _estudos_comuns_cache_get()
        return _SENTIMENTO_MOD.leque_resumo(_dados2 or {})
    except Exception as e:
        return "falha ao ler o leque (%s)." % e


def _decisao_conjunta_entrada(simbolo, lado, sel, sinal, decisao, saldo_usdt, abertas,
                              capital_disp, preco, qtd_final, sp, res_detalhado, sent_lev=None,
                              vigia_opiniao=None, ponte_info=None, margem_max_pct=None):
    """Decisão conjunta de ENTRADA do grupo. Monta as contribuições dos cinco
    agentes, aplica a regra de consenso e REGISTRA tudo na memória comum.
    Regra de consenso: entra se analista a favor E gerente de risco não veta
    E executor apto. Sentimento e observador são consultivos — pesam na
    arbitragem do analista (o LLM recebe a linha de sentimento no prompt) e
    ficam registrados, sem veto próprio. O vigia (TradingView numérico, sob
    demanda) é consultivo como sentimento/observador: a opinião dele — linha
    no prompt do analista + campo "vigia" no registro — pesa na arbitragem
    do analista, sem veto próprio. Devolve (aprovado, registro). Nunca
    levanta: em falha interna, registra o erro e NÃO aprova (fail-safe: sem
    grupo, sem entrada)."""
    try:
        analista = _grupo_analista_contribuicao(simbolo, lado, sel, sinal, (decisao or {}).get("motivo", ""))
        sentimento = _grupo_sentimento_contribuicao(simbolo, lado, sent_lev)
        observador = _grupo_observador_contribuicao(simbolo, sinal)
        risco = _grupo_risco_contribuicao(simbolo, sel, qtd_final, preco, saldo_usdt, abertas, capital_disp, res_detalhado, margem_max_pct)
        executor = _grupo_executor_contribuicao(simbolo, sp)
        contribs = {"analista": analista, "sentimento": sentimento, "observador": observador,
                    "gerente_risco": risco, "executor": executor}
        veto_risco = risco.get("voto") == "veto"
        aprovado = analista.get("voto") == "a favor" and not veto_risco and executor.get("voto") == "a favor"
        if aprovado:
            consenso = "aprovado"
            motivo = (f"Grupo aprovou {lado} {simbolo}: analista (score vs limiar) + "
                      f"gerente de risco sem veto + executor apto. "
                      f"Sentimento: {sentimento.get('voto')} ({(sentimento.get('motivo') or '')[:80]}).")
        elif veto_risco:
            consenso = "vetado pelo gerente de risco"
            motivo = f"Grupo VETOU {lado} {simbolo}: {risco.get('motivo')}"
        else:
            consenso = "sem consenso"
            motivo = (f"Grupo não aprovou {lado} {simbolo}: analista={analista.get('voto')}, "
                      f"executor={executor.get('voto')}.")
        estado = carregar_estado()
        agora = time.time()
        ent = [float(t) for t in (estado.get("entradas_ts") or []) if agora - float(t) < 86400]
        registro = {
            "tipo": "entrada",
            "ts": datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00"),
            "ts_epoch": int(agora),
            "simbolo": simbolo, "lado": lado,
            "score": analista.get("score"), "limiar": analista.get("limiar"),
            "aprendizado_moeda": {"stats_moeda": (sel or {}).get("stats_moeda"),
                                  "moeda_ruim": bool((sel or {}).get("moeda_ruim")),
                                  "exigido": (sel or {}).get("exigido")},
            "vigia": vigia_opiniao,
            "entradas_24h": len(ent),
            "entradas_1h": sum(1 for t in ent if agora - t < 3600),
            "contribuicoes": contribs,
            "agentes": _resumo_agentes(contribs)[0],
            "veto": _resumo_agentes(contribs)[1],
            "consenso": consenso,
            "motivo": motivo,
        }
        if isinstance(ponte_info, dict):
            registro["ponte_trade"] = ponte_info
        _seguro(_grupo_registrar_decisao, registro)
        log(f"[Grupo] Decisão de entrada {simbolo} {lado}: {consenso} — {motivo[:160]}")
        return aprovado, registro
    except Exception as e:
        registro = {"tipo": "entrada",
                    "ts": datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00"),
                    "ts_epoch": int(time.time()), "simbolo": simbolo, "lado": lado,
                    "contribuicoes": {}, "consenso": "erro",
                    "motivo": f"falha na decisão conjunta ({e}); entrada NÃO aprovada (fail-safe)."}
        _seguro(_grupo_registrar_decisao, registro)
        return False, registro


def _saida_estado_sim(simbolo):
    """Recorte do estado com as chaves base `saida_*` de UM símbolo (sem sufixo)."""
    est = carregar_estado()
    chaves = _SAIDA_MOD.CHAVES_SAIDA_ESTADO if _SAIDA_MOD is not None else ()
    out = {chave: est.get(_k(chave, simbolo)) for chave in chaves}
    if _SAIDA_MOD is not None and simbolo in _saida_em_consulta:
        out[_SAIDA_MOD.CHAVE_CONSULTA_EM_ANDAMENTO_TS] = _saida_em_consulta[simbolo]
    return out


def _saida_vivo_levantar(simbolo):
    """(dados, erro): posicoes_abertas.json (Fase B) com cache de 60 s.

    Best-effort: sem leitura, o analista decide só com os dados do bot.
    """
    agora = time.time()
    if _saida_vivo_cache["dados"] is not None and agora - _saida_vivo_cache["ts"] < 60:
        return _saida_vivo_cache["dados"], False
    try:
        estado, dados = _seguro(_b2_baixar_detalhado, _SAIDA_MOD.GRUPO_SAIDA_VIVO_B2) or ("erro", None)
        if estado != "ok" or not isinstance(dados, dict):
            return None, True
        _saida_vivo_cache.update(ts=agora, dados=dados)
        return dados, False
    except Exception:
        return None, True


def _decisao_conjunta_saida(simbolo, lado, ctx_saida, decisao, linha_vivo, sent_lev=None, ponte_info=None):
    """Monta as contribuições dos cinco agentes p/ a saída e REGISTRA na memória comum.

    Espelho de `_decisao_conjunta_entrada`, com o vocabulário de saída (votos
    "sair"/"segurar"). O veto do gerente de risco derruba SEGURAR p/ SAIR.
    Devolve o registro (ou None se o módulo estiver ausente). Nunca levanta.
    """
    try:
        if _SAIDA_MOD is None:
            return None
        analista = _SAIDA_MOD.contribuicao_analista_saida(ctx_saida, decisao)
        sentimento = _grupo_sentimento_contribuicao(simbolo, lado, sent_lev)
        sentimento = dict(sentimento)
        sentimento["voto"] = _SAIDA_MOD.traduzir_voto_sentimento_saida(sentimento.get("voto"))
        observador = _SAIDA_MOD.contribuicao_observador_saida(simbolo, linha_vivo)
        risco = _SAIDA_MOD.contribuicao_risco_saida(
            ctx_saida.get("teto_perda_usdt"), (decisao or {}).get("novo_stop_usdt"))
        executor = _grupo_executor_contribuicao(simbolo, None)
        contribs = {"analista": analista, "sentimento": sentimento, "observador": observador,
                    "gerente_risco": risco, "executor": executor}
        acao = str((decisao or {}).get("acao") or "SAIR").upper()
        if risco.get("voto") == "veto" and acao == "SEGURAR":
            acao = "SAIR"
            decisao = dict(decisao or {})
            decisao.update({"acao": "SAIR",
                            "motivo": "veto do gerente de risco: %s" % risco.get("motivo"),
                            "novo_alvo_usdt": None, "novo_stop_usdt": None, "fail_safe": True})
        if acao == "SEGURAR":
            consenso = "segurar"
            motivo = ("Grupo segura %s %s (%s): %s"
                      % (lado, simbolo, ctx_saida.get("codigo"), (decisao or {}).get("motivo") or ""))
        elif (decisao or {}).get("fail_safe"):
            consenso = "sair (fail-safe)"
            motivo = ("Grupo sai de %s %s (%s): %s"
                      % (lado, simbolo, ctx_saida.get("codigo"), (decisao or {}).get("motivo") or ""))
        else:
            consenso = "sair como planejado"
            motivo = ("Grupo sai de %s %s (%s): %s"
                      % (lado, simbolo, ctx_saida.get("codigo"), (decisao or {}).get("motivo") or ""))
        registro = _SAIDA_MOD.montar_registro_saida(ctx_saida, decisao, contribs, consenso, motivo)
        if isinstance(ponte_info, dict):
            registro["ponte_trade"] = ponte_info
        _seguro(_grupo_registrar_decisao, registro)
        log(f"[Grupo] Decisão de saída {simbolo} {lado}: {consenso} — {motivo[:160]}")
        return registro
    except Exception as e:
        log(f"[Grupo] Falha na decisão conjunta de saída {simbolo}: {e}")
        return None


def _saida_pos_decisao(pos, simbolo, saida_ctx, ctx_saida, decisao, linha_vivo, sent_lev, teto, ponte_info=None):
    """Pos-decisao da consulta de saida (mesma para o caminho sincrono
    e para o veredito da ponte): SEGURAR -> salva o cache, registra,
    move o stop na exchange (sem Telegram, P0.5); SAIR -> registra e
    revalida o pnl (o gatilho pode ter se desfeito). Devolve
    {"acao": "SAIR"|"SEGURAR", "revalidar": bool}. ``ponte_info``
    (opcional): carimbo do veredito no registro do grupo."""
    sair = {"acao": "SAIR", "revalidar": False}
    lado = saida_ctx["lado"]
    codigo = saida_ctx["codigo"]
    degrau = saida_ctx["degrau"]
    if str(decisao.get("acao") or "").upper() == "SEGURAR":
        _seguro(_salvar_pos, simbolo,
                **_SAIDA_MOD.campos_segurar(decisao, codigo, degrau))
        registro = _decisao_conjunta_saida(simbolo, lado, ctx_saida, decisao, linha_vivo, sent_lev, ponte_info=ponte_info)
        motivo_move = None
        if registro is not None and registro.get("consenso") == "segurar":
            pos_fresca = _posicao_detalhe(simbolo)
            if pos_fresca and pos_fresca.get("qtd"):
                est_fresco = carregar_estado()
                pnl_f, comp_f = calcular_pnl_liquido(pos_fresca, simbolo, est_fresco)
                res_move = _seguro(_aplicar_stop_segurar_exchange, pos_fresca, simbolo,
                                   decisao.get("novo_stop_usdt"), comp_f, teto, pnl_f)
                if not isinstance(res_move, tuple) or len(res_move) != 3:
                    res_move = (False, "falha interna ao mover o stop; stop antigo mantido.", {})
                movido, motivo_move, info_move = res_move
                registro2 = _SAIDA_MOD.montar_registro_saida(
                    ctx_saida, decisao,
                    {"executor": {"agente": "executor",
                                  "voto": "a favor" if movido else "abstencao",
                                  "motivo": motivo_move}},
                    "stop exchange movido" if movido else "stop exchange mantido",
                    "Stop na exchange após SEGURAR: %s" % motivo_move,
                    stop_exchange={"movido": bool(movido), "motivo": motivo_move,
                                   "pct_atual": info_move.get("pct_atual"),
                                   "pct_novo": info_move.get("pct_novo"),
                                   "preco_novo": info_move.get("preco_novo"),
                                   "direcao": info_move.get("direcao")})
                if isinstance(ponte_info, dict):
                    registro2["ponte_trade"] = ponte_info
                _seguro(_grupo_registrar_decisao, registro2)
        msg_tg = _SAIDA_MOD.resumo_decisao_para_telegram(decisao, ctx_saida)
        if motivo_move:
            msg_tg = (msg_tg + " Stop na Binance: " + motivo_move) if msg_tg else motivo_move
        # P0.5 (correcao B2): sem mensagem por trade no Telegram — a
        # decisao SEGURAR ja esta registrada em decisoes_grupo e vai para
        # o resumo horario; o resumo fica so no log.
        log("[Saida] SEGURAR %s (resumo Telegram suprimido, P0.5): %s" % (simbolo, msg_tg))
        return {"acao": "SEGURAR", "revalidar": False}
    _decisao_conjunta_saida(simbolo, lado, ctx_saida, decisao, linha_vivo, sent_lev, ponte_info=ponte_info)
    pos_fresca = _posicao_detalhe(simbolo)
    if not pos_fresca or not pos_fresca.get("qtd"):
        return {"acao": "SAIR", "revalidar": True}
    if codigo == "TIMEOUT":
        est_fresco = carregar_estado()
        ult_f = int(est_fresco.get(_k("ultimo_degrau_armado", simbolo)) or 0)
        ent_f = float(est_fresco.get(_k("entrada_ts", simbolo)) or 0)
        if ult_f != 0 or not (MAX_HOLD_SEG and ent_f > 0 and time.time() - ent_f >= MAX_HOLD_SEG):
            return {"acao": "SAIR", "revalidar": True}
        return sair
    est_fresco = carregar_estado()
    pnl_f, _comp_f = calcular_pnl_liquido(pos_fresca, simbolo, est_fresco)
    stop_f = float(est_fresco.get(_k("stop_liquido_atual", simbolo)) or 0.0)
    if not _SAIDA_MOD.saida_por_pnl_valida(pnl_f, stop_f, teto):
        return {"acao": "SAIR", "revalidar": True}
    return sair


def _saida_executar_planejada(pos, simbolo, saida_ctx):
    """Executa a saída como planejado (fechar_posicao; a mensagem curta de
    fechamento vai no registro do trade, _relatar_trade_telegram).
    Mesma para o caminho sincrono (vigia), o veredito da ponte e o
    fail-safe de timeout. Devolve o dict de fechamento, ou None
    (falhou: tenta de novo no próximo tick)."""
    motivo = saida_ctx["motivo"]
    lado = saida_ctx["lado"]
    codigo = saida_ctx["codigo"]
    pnl = saida_ctx["pnl"]
    if fechar_posicao(pos, motivo, simbolo):
        # Fechamento: a mensagem curta (moeda/lucro/perda) vai no registro
        # do trade (_relatar_trade_telegram); aqui so log + evento a CEO (P0.4).
        # PnL (12/12): realizado dos fills da ordem de fechamento; o pnl do
        # gatilho é MARCADO e vai separado (stop reportava marcado como
        # realizado: SHELL -3,72 vs -4,01 pelo saldo).
        _ordem_fecho = (_ultima_ordem_fechamento.get(simbolo) or {}).get("ordem")
        pnl_real = _pnl_realizado_das_pernas(simbolo, _pernas_da_ordem(_ordem_fecho))
        log(f"[Saída] Zeus fechou {lado} {simbolo} ({pos['qtd']}): {motivo}")
        _seguro(_ponte_trade_evento, "stop" if str(codigo).startswith("STOP_LOSS") else "saida", {
            "simbolo": simbolo, "lado": lado, "codigo": codigo, "motivo": motivo,
            "pnl_usdt": pnl_real["pnl_realizado_liquido_usdt"],
            "pnl_status": pnl_real["status"],
            "pnl_realizado_bruto_usdt": pnl_real["pnl_realizado_bruto_usdt"],
            "comissao_usdt": pnl_real["comissao_usdt"],
            "pnl_marcado_liquido_posicao_usdt": pnl,
            "preco_saida": pnl_real["preco_medio"] or pos.get("mark"),
            "qtd": abs(pos["qtd"])})
        _seguro(_ledger_registrar_ordem, "saida", simbolo,
                "SELL" if lado == "LONG" else "BUY", _ordem_fecho,
                pnl_marcado=pnl, pnl=pnl_real)
        _seguro(_ledger_emitir, "saida", simbolo, "saida:%s" % codigo,
                lado=lado, status=codigo, motivo=motivo, motivo_terminal=codigo,
                qty_executada=abs(pos["qtd"]),
                preco_medio=pnl_real["preco_medio"],
                realized_pnl_usdt=pnl_real["pnl_realizado_bruto_usdt"],
                comissao_usdt=pnl_real["comissao_usdt"],
                comissao_outro_ativo=pnl_real["comissao_outro_ativo"],
                pnl_status=pnl_real["status"],
                pnl_marcado_liquido_posicao_usdt=pnl)
        _seguro(_antecipacao_heartbeat_marcar, "antecipacao_ultima_decisao_ts")  # P5
        _seguro(_antecipacao_checar_cegueira)  # P5
        return {"acao": "FECHAR", "motivo": motivo, "tamanho": abs(pos["qtd"]), "simbolo": simbolo,
                "codigo": codigo, "pnl_liquido": pnl}
    # Retry imediato com posicao fresca: limit parcial pode ter executado
    # parte e o retry com qtd velha e rejeitado reduceOnly (-2022).
    _pos_fresca = _seguro(_posicao_detalhe, simbolo)
    if _pos_fresca and _pos_fresca.get("qtd") and abs(_pos_fresca["qtd"]) < abs(pos["qtd"]):
        log(f"[Saída] Retry fechamento {simbolo} qtd fresca {_pos_fresca['qtd']} (antes {pos['qtd']})")
        return _saida_executar_planejada(_pos_fresca, simbolo, saida_ctx)
    _ordem_erro = (_ultima_ordem_fechamento.get(simbolo) or {}).get("ordem")
    _seguro(_ponte_trade_evento, "erro", {
        "simbolo": simbolo, "lado": lado, "codigo": codigo,
        "motivo": "fechar_posicao falhou: " + motivo + " | ordem: " + str(_ordem_erro)[:300],
        "pnl_usdt": None, "pnl_status": "marcado",
        "pnl_marcado_liquido_posicao_usdt": pnl})
    _seguro(_ledger_emitir, "erro_execucao", simbolo,
            "fechar-falhou:%s:%s" % (codigo, int(time.time())),
            lado=lado, status="ERRO", motivo="fechar_posicao falhou: " + motivo,
            pnl_marcado_liquido_posicao_usdt=pnl)
    return None  # falhou: tenta de novo no próximo tick (3s)

def _saida_consultar_analista(pos, simbolo, saida_ctx):
    """Consulta o analista no gatilho. Devolve {"acao": "SAIR"|"SEGURAR", "revalidar": bool}.

    Nunca levanta: qualquer falha interna vira SAIR sem revalidar (a saída
    executa como planejado). SEGURAR só volta com cache + registro persistidos.
    """
    sair = {"acao": "SAIR", "revalidar": False}
    codigo = saida_ctx["codigo"]
    motivo_planejado = saida_ctx["motivo"]
    pnl = saida_ctx["pnl"]
    stop_novo = saida_ctx["stop"]
    degrau = saida_ctx["degrau"]
    ent_ts = saida_ctx["ent_ts"]
    lado = saida_ctx["lado"]
    comp = saida_ctx["comp"]
    try:
        if _SAIDA_MOD is None:
            log("[Saída] Módulo zeus_saida_analista indisponível; sai como planejado (fail-safe).")
            return sair
        ctx_saida, teto, est_sim = _saida_ctx_analista_montar(pos, simbolo, saida_ctx)
        consultar, motivo_portao = _SAIDA_MOD.deve_consultar(codigo, pnl, stop_novo, teto, est_sim, degrau)
        sent_lev = _grupo_sentimento_levantar(simbolo)
        linha_sentimento = (sent_lev or {}).get("linha_prompt") or ""
        vivo, _erro_vivo = _saida_vivo_levantar(simbolo)
        linha_vivo = _SAIDA_MOD.linha_observador_vivo(vivo, simbolo)
        if not consultar:
            if "SEGURAR ativo" in motivo_portao:
                log(f"[Saída] {simbolo}: {motivo_portao} Mantendo, sem nova consulta.")
                return {"acao": "SEGURAR", "revalidar": False, "cache": True}
            if codigo == _SAIDA_MOD.CODIGO_STOP_DURO or pnl <= -teto:
                try:
                    ultimo_reg = float(est_sim.get(_SAIDA_MOD.CHAVE_CONSULTA_TS))
                except (TypeError, ValueError):
                    ultimo_reg = None
                if ultimo_reg is None or time.time() - ultimo_reg >= 60:
                    decisao = {"acao": "SAIR", "motivo": "%s Sai como planejado." % motivo_portao,
                               "novo_alvo_usdt": None, "novo_stop_usdt": None, "fail_safe": False}
                    _decisao_conjunta_saida(simbolo, lado, ctx_saida, decisao, linha_vivo, sent_lev)
                    _seguro(_salvar_pos, simbolo, saida_ultima_consulta_ts=int(time.time()))
            return sair
        # PONTE DE TRADE (E3): a consulta ao analista vira job PT — o
        # veredito da Muse chega no poll (1x/20 s) e a saida executa la.
        # O stop segue armado enquanto a Muse decide; a consulta fica
        # marcada em _saida_em_consulta ate o veredito/timeout (a regra
        # de orfao de 120 s do modulo nao cria segundo job: a guarda de
        # 1 job saida por simbolo na chave_decisao barra).
        if _ponte_trade_ativa():
            _saida_em_consulta[simbolo] = time.time()
            _prompt_saida = _SAIDA_MOD.montar_prompt_saida(
                ctx_saida, linha_sentimento, linha_vivo)
            _dados_saida = _saida_dados_job(ctx_saida, saida_ctx, sent_lev)
            _chave_saida = "saida:%s:%s" % (simbolo, codigo)
            _esc = _seguro(_ponte_trade_escrever, "saida",
                           "saida %s %s (%s)" % (simbolo, codigo, motivo_planejado[:60]),
                           _chave_saida, _prompt_saida, _dados_saida)
            if _esc and _esc.get("ok"):
                return {"acao": "AGUARDANDO", "revalidar": False,
                        "job_id": _esc.get("job_id")}
            _saida_em_consulta.pop(simbolo, None)
            log("[Saída] %s: ponte de trade indisponível (%s); sai como planejado (fail-safe)."
                % (simbolo, (_esc or {}).get("erro") or "sem detalhe"))
            return sair
        _saida_em_consulta[simbolo] = time.time()
        try:
            decisao = _SAIDA_MOD.consultar_saida_analista(
                ctx_saida,
                lambda prompt: chamar_ia(prompt, "", json_mode=True),
                linha_sentimento, linha_vivo)
        finally:
            _saida_em_consulta.pop(simbolo, None)
        _seguro(_salvar_pos, simbolo, saida_ultima_consulta_ts=int(time.time()))
        return _saida_pos_decisao(pos, simbolo, saida_ctx, ctx_saida, decisao, linha_vivo, sent_lev, teto)

    except Exception as e:
        log(f"[Saída] Falha na consulta ao analista ({simbolo}): {e}; sai como planejado (fail-safe).")
        _saida_em_consulta.pop(simbolo, None)
        return sair




def _motivo_margem_total(saldo_usdt, qtd, preco, abertas, margem_max_pct=None):
    """Limite de margem total somada entre as posições abertas + a nova. Retorna o motivo do bloqueio ou None.
    margem_max_pct: teto (% do saldo) autorizado para ESTA decisão — só um veredito válido da Muse
    pode trazer valor acima de 20 (o padrão do grupo); None = padrão (20%). Valores fora de 0..40
    são grampeados no teto absoluto de 40%; erro vira o padrão. O bot nunca aceita acima de 40%."""
    alav = float(LEVERAGE)
    margem_nova = qtd * preco / alav
    margem_atual = sum(p["margem"] for p in (abertas or []))
    try:
        pct = (MARGEM_TOTAL_MAX_PCT if margem_max_pct is None
               else min(max(float(margem_max_pct), 0.0), MARGEM_MUSE_MAX_PCT) / 100.0)
    except (TypeError, ValueError):
        pct = MARGEM_TOTAL_MAX_PCT
    if pct != pct or pct in (float("inf"), float("-inf")):  # NaN/inf desliga o teto (margem > nan é sempre False) — erro vira o padrão
        pct = MARGEM_TOTAL_MAX_PCT
    limite = saldo_usdt * pct
    if margem_atual + margem_nova > limite:
        return (f"Margem total estouraria: {margem_atual:.2f} + {margem_nova:.2f} USDT > "
                f"{pct*100:.0f}% do saldo ({limite:.2f}).")
    return None


def _checar_dimensionamento(saldo_usdt, preco, stop_pct, simbolo, abertas, saldo_total=None, margem_max_pct=None):
    """Multi-ativo: antes de gastar uma chamada de LLM, confere se a ordem cabe nos limites (notional mínimo do par
    e margem total). Retorna o motivo do bloqueio ou None. margem_max_pct: teto autorizado para esta decisão
    (só veredito da Muse; None = padrão do grupo, 20%)."""
    qtd = _calcular_quantidade_demo(saldo_usdt, preco, stop_pct, simbolo, margem_max_pct=margem_max_pct)
    if qtd <= 0:
        return f"Saldo insuficiente para o notional mínimo dentro dos limites de margem/alavancagem ({LEVERAGE}x)."
    # tamanho pelo capital DISPONÍVEL; teto de margem somada pelo saldo TOTAL (20% = 2 x 10%)
    return _motivo_margem_total(saldo_total or saldo_usdt, qtd, preco, abertas, margem_max_pct)


def _avaliar_candidato(simbolo, sinal, saldo_usdt, res_detalhado, bonus_boato=0):
    """Filtros locais (sem LLM) de um ativo: bloqueios, força do score, vetos, custo/alvo e repetição após perda.
    Mesmos critérios e mensagens para todos os pares; 'eligivel' = pode seguir para confirmação/entrada.
    O limiar aqui é o DINÂMICO (LD1): calculado antes de r["av"] porque a direção avaliada já depende
    dele — o score só vira LONG/SHORT se passar do limiar daquele par e direção neste ciclo.
    bonus_boato: delta do boato >=60% que convocou a moeda (gatilho, E-B2). O score avaliado e o AJUSTADO
    (tecnico + bonus, clamp +/-4) e o limiar e o da direcao do score ajustado. Ciclo normal passa 0: nada muda."""
    # Score avaliado (ajustado): sem bonus, e identico ao tecnico.
    score_av = max(-4, min(4, int((sinal or {}).get("score") or 0) + int(bonus_boato or 0))) if sinal else 0
    lim = limiar_dinamico(simbolo, "BUY" if score_av > 0 else "SELL", sinal) if sinal else None
    r = {"simbolo": simbolo, "sinal": sinal, "av": _avaliar_direcoes(sinal, lim["limiar"] if lim else None), "eligivel": False, "motivo": ""}
    bloqueio = _bloqueio_entrada(saldo_usdt, res_detalhado, simbolo)
    if bloqueio:
        r["motivo"] = bloqueio
        return r
    if not sinal:
        r["motivo"] = "Sem dados técnicos (klines) neste ciclo."
        return r

    forca = abs(score_av)
    lado_local = "BUY" if score_av > 0 else "SELL"
    stats = estatisticas_lado(lado_local) if forca else {"n": 0, "winrate": None, "media": 0.0}
    lado_ruim = (
        stats["n"] >= MIN_AMOSTRA_LADO and stats["winrate"] < 0.35 and stats["media"] < 0
    )
    stats_moeda = estatisticas_moeda(simbolo, lado_local) if forca else {"n": 0, "winrate": None, "media": 0.0}
    moeda_ruim = (
        stats_moeda["n"] >= MIN_AMOSTRA_MOEDA and stats_moeda["winrate"] is not None
        and stats_moeda["winrate"] < 0.35 and stats_moeda["media"] < 0
    )
    exigido = lim["limiar"]  # SEM PISO FIXO (ordem do Danilo 11/12 15:31): lado/moeda com historico ruim nao sobe o exigido — a analista decide no veredito (o historico vai no job).
    licoes = carregar_licoes_trades()
    ultimo_neg = next(
        (x for x in reversed(licoes.get("alertas_negativos", []))
         if x.get("lado") == lado_local and (x.get("simbolo") or BINANCE_SYMBOL) == simbolo),
        None,
    )
    veto = _vetos_sinal(lado_local, sinal) if forca else None
    sl_pct, tp_alvo, custo_rt, alvo_ok = _planejar_stop_alvo(sinal["atr_pct"], lado_local, sinal.get("funding_pct"))
    r.update({"forca": forca, "lado_local": lado_local, "score_ajustado": score_av,
              "bonus_boato": int(bonus_boato or 0),
              "stats": stats, "lado_ruim": lado_ruim, "exigido": exigido,
              "stats_moeda": stats_moeda, "moeda_ruim": moeda_ruim,
              "sl_pct": sl_pct, "tp_alvo": tp_alvo, "custo_rt": custo_rt,
              "limiar": lim["limiar"], "limiar_motivo": lim["motivo"], "limiar_base": lim["base"],
              "limiar_dist": lim["dist_ema200_pct"], "limiar_cruz": lim["cruz_ema200"],
              "limiar_atr": lim["atr_pct"], "limiar_vol": lim["vol_ratio"],
              "limiar_fallback": lim["fallback"]})
    mov_esp = float(sinal["atr_pct"]) * ATR_HORIZ_MULT  # quanto o mercado costuma andar em ~1h
    r["mov_esp"] = mov_esp

    if forca < exigido:
        if forca < lim["limiar"]:
            lado_nome = _nome_direcao(lado_local)
            exig_txt = f">= +{lim['limiar']}" if lado_local == "BUY" else f"<= -{lim['limiar']}"
            r["motivo"] = (
                f"WAIT: score {score_av:+d} abaixo do limiar {lado_nome} {lim['limiar']} "
                f"({lim['motivo']}); {lado_nome} exige {exig_txt} neste ciclo; sem chamar LLM."
                + (f" (tecnico {sinal['score']:+d}, bonus boato {int(bonus_boato or 0):+d})"
                   if bonus_boato else "")
            )
        else:
            r["motivo"] = (
                f"Sinal {_nome_direcao(lado_local)} fraco (score {sinal['score']:+d}, limiar {lim['limiar']} "
                f"({lim['motivo']}), exigido {exigido} - {'moeda' if moeda_ruim else 'lado'} com histórico ruim); sem chamar LLM."
            )
    elif veto:
        r["motivo"] = f"Veto {_nome_direcao(lado_local)} (score {sinal['score']:+d}): {veto}."
    elif not alvo_ok:
        r["motivo"] = (
            f"Alvo {tp_alvo:.2f}% não cobre {FATOR_TAXA_MIN:g}x o custo total estimado ({custo_rt:.2f}% taxas+funding)."
        )
    elif mov_esp < FATOR_MOV_CUSTO * custo_rt:
        r["motivo"] = (
            f"Movimento esperado {mov_esp:.2f}% (ATR {sinal['atr_pct']}% x {ATR_HORIZ_MULT:g}) não paga {FATOR_MOV_CUSTO:g}x o custo "
            f"de ida e volta ({custo_rt:.2f}%)."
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
    elif (_reg := _seguro(_regras_bloqueia, sinal, simbolo, lado_local)):
        r["motivo"] = _reg
    elif (_v := _llm_veto.get((simbolo, lado_local))) and time.time() - _v[0] < LLM_VETO_CACHE_SEG:
        r["motivo"] = (f"LLM vetou {lado_local} há {int(time.time() - _v[0])}s ({_v[1]}); "
                       f"só reavalio após {LLM_VETO_CACHE_SEG}s.")
    else:
        r["eligivel"] = True
    return r


def _primeiras_entradas_avisar(simbolo, lado, preco):
    """P1 (ordem do Danilo 10/12 10:18): nas PRIMEIRAS DUAS entradas do
    novo leque (sem BTC fixo), avisa o Danilo na hora — ai analisam juntos
    a margem de lucro da participacao da Muse. Contador em
    assistente_estado.json (chave 'primeiras_entradas_restantes', padrao
    2). Decrementa SO se o envio confirmar. Excecao explicita ao P0.5."""
    try:
        estado = _assistente_estado_carregar()
        restantes = estado.get("primeiras_entradas_restantes")
        if restantes is None:
            restantes = 2
        restantes = int(restantes)
        if restantes <= 0:
            return
        n = 3 - restantes  # 1a ou 2a
        ok = _seguro(_tg_enviar_com_voz,
                     "%dª das 2 primeiras entradas no novo leque: %s %s @ %.8g USDT."
                     % (n, lado, simbolo, float(preco or 0.0)))
        if ok:
            estado["primeiras_entradas_restantes"] = restantes - 1
            _assistente_estado_salvar(estado)
            log("[Leque] aviso da %dª primeira entrada enviado (%s %s)." % (n, lado, simbolo))
    except Exception as exc:
        log("[Leque] falha no aviso das primeiras entradas: %s" % exc)


def _trade_executar_entrada_aprovada(ctx):
    """Executa a entrada APROVADA (confirmada pela Muse ou dispensada
    do LLM): portoes duros -> arbitragem do grupo -> ordem -> estado.
    E a cauda de ``analisar_e_operar`` fatorada, para o caminho
    sincrono e o poll da ponte usarem a MESMA execucao (mesmos
    portoes, mesmo grupo, mesmo executor). ``ctx`` traz os locais do
    ciclo (simbolo, acao, sel, sinal, decisao, saldo_usdt, abertas,
    capital_disp, preco, stop_pct, tp_pct, sent_lev, vigia_opiniao,
    prop_vaga, log_acao, av, res_detalhado, operar_multi, pos_atual,
    estado, lim_entrada) + ``ponte_info`` (None no caminho sincrono;
    carimbo do veredito no poll) + ``margem_max_pct`` (teto autorizado pelo veredito da Muse; None
    no caminho sincrono e sem o campo no veredito — padrão do grupo, 20%). Devolve a decisao (BUY/SELL com
    tamanho, ou WAIT com o motivo do portao/veto/falha). NAO chama
    _concluir_ciclo: o chamador conclui (o ciclo sincrono conclui o
    ciclo; o poll so anota + loga, sem contar o ciclo duas vezes).
    Nunca levanta (o chamador trata a excecao como falha)."""
    simbolo = ctx["simbolo"]
    acao = ctx["acao"]
    sel = ctx["sel"]
    sinal = ctx["sinal"]
    decisao = ctx["decisao"]
    saldo_usdt = ctx["saldo_usdt"]
    abertas = ctx["abertas"]
    capital_disp = ctx["capital_disp"]
    preco = ctx["preco"]
    stop_pct = ctx["stop_pct"]
    tp_pct = ctx["tp_pct"]
    sent_lev = ctx.get("sent_lev") or {}
    vigia_opiniao = ctx.get("vigia_opiniao")
    prop_vaga = ctx.get("prop_vaga") or {}
    log_acao = ctx["log_acao"]
    av = ctx["av"]
    res_detalhado = ctx.get("res_detalhado") or {}
    operar_multi = ctx.get("operar_multi")
    pos_atual = ctx.get("pos_atual") or 0
    estado = ctx.get("estado") or {}
    lim_entrada = ctx.get("lim_entrada")
    ponte_info = ctx.get("ponte_info")
    # Teto de margem total autorizado para ESTA decisão: só um veredito válido
    # da Muse traz valor acima de 20% (até 40%); None = padrão do grupo (20%).
    # O caminho síncrono não passa a chave — fica no padrão, como sempre.
    margem_max_pct = ctx.get("margem_max_pct")
    # Origem do stop/alvo ("veredito" | "padrao_atr"); caminho sincrono
    # nao passa a chave e fica no padrao, como sempre.
    stop_tp_origem = ctx.get("stop_tp_origem") or "padrao_atr"
    fechando = pos_atual != 0 and ((pos_atual > 0 and acao == "SELL") or (pos_atual < 0 and acao == "BUY"))
    if fechando:
        qtd_final = abs(pos_atual)
    else:
        qtd_final = _calcular_quantidade_demo(capital_disp, preco, stop_pct, simbolo, margem_max_pct=margem_max_pct)
    if qtd_final <= 0:
        decisao.update({"acao": "WAIT", "motivo": f"Saldo insuficiente para o notional mínimo dentro dos limites de margem/alavancagem ({LEVERAGE}x).", "tamanho": 0})
        _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "quantidade", decisao["motivo"], {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
        _anotar_decisao(decisao, av)
        _registrar_wait(log_acao, decisao["motivo"], preco)
        return decisao

    # Limite de margem total somada entre as posições abertas (só no modo multi-ativo)
    if operar_multi and not fechando:
        motivo_margem = _motivo_margem_total(saldo_usdt, qtd_final, preco, abertas, margem_max_pct)
        if motivo_margem:
            decisao.update({"acao": "WAIT", "tamanho": 0, "motivo": motivo_margem})
            _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "margem_total", motivo_margem, {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return decisao

    # Trava final anti-taxa / risco-retorno, imediatamente antes de abrir qualquer posição nova.
    # Piso R:R: RR_MINIMO (1,8) para TODOS os scores e origens, sem
    # exceção (a exceção 1,0x p/ veredito |score|==4 foi removida após
    # revisão do Manos, issue #157 12/12). UNICA excecao: gatilho de
    # reavaliacao validado (Danilo 2026-12-14 08:10) — piso vira R:R
    # LIQUIDO >= 1,5x, reconferido aqui com o custo fresco. A trava
    # anti-taxa (alvo >= FATOR_TAXA_MIN x custo) vale sempre.
    gatilho_info = ctx.get("gatilho_reavaliacao")
    if not fechando and stop_pct and tp_pct:
        custo_pre = _custo_total_taxas_pct(acao, sinal.get("funding_pct") if sinal else None)
        if gatilho_info:
            _rr_liq = _rr_liquido(stop_pct, tp_pct, custo_pre)
            _rr_ok = _rr_liq is not None and _rr_liq >= GATILHO_RR_LIQUIDO_MIN - 1e-9
        else:
            _rr_ok = tp_pct >= stop_pct * RR_MINIMO - 1e-9
        if tp_pct < FATOR_TAXA_MIN * custo_pre or not _rr_ok:
            decisao.update({
                "acao": "WAIT", "tamanho": 0,
                "motivo": f"Trava anti-taxa: alvo {tp_pct:.2f}% < {FATOR_TAXA_MIN:g}x custo {custo_pre:.2f}% ou RR < 1:{RR_MINIMO:g}.",
            })
            _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "anti_taxa_rr", decisao["motivo"], {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return decisao

    sp = None  # spread medido na entrada (L3: registrado por trade; None se não medido)
    if not fechando and not TESTE_AUTO_DEMO:
        sp = _spread_pct(simbolo)
        if sp is not None and sp > MAX_SPREAD_PCT:
            decisao.update({"acao": "WAIT", "tamanho": 0,
                            "motivo": f"Spread de {simbolo} em {sp:.3f}% (> {MAX_SPREAD_PCT:.3f}%): entrada adiada."})
            _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "spread", decisao["motivo"], {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco, "spread_pct": sp})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return decisao

    if not fechando and not garantir_alavancagem(simbolo, forcar=True):
        decisao.update({"acao": "WAIT", "tamanho": 0,
                        "motivo": f"Não consegui configurar alavancagem {LEVERAGE}x na Binance; entrada cancelada."})
        _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "alavancagem", decisao["motivo"], {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
        _anotar_decisao(decisao, av)
        _registrar_wait(log_acao, decisao["motivo"], preco)
        return decisao

    if not fechando and PROTECAO_EXCHANGE:
        _seguro(_limpar_ordens_protecao, True, simbolo)  # nenhuma ordem velha pendurada antes de abrir posição nova
    if not fechando and not TESTE_AUTO_DEMO:
        # GRUPO DECIDE: a entrada só acontece com o grupo — analista,
        # sentimento, observador, gerente de risco (com veto) e executor, cada
        # um com a sua contribuição registrada na memória comum. Sem consenso,
        # não há ordem (WAIT com o motivo do grupo).
        _grupo_ok, _grupo_reg = _decisao_conjunta_entrada(
            simbolo, acao, sel, sinal, decisao, saldo_usdt, abertas, capital_disp,
            preco, qtd_final, sp, res_detalhado, sent_lev, vigia_opiniao,
            ponte_info=ponte_info, margem_max_pct=margem_max_pct)
        log_acao["decisao_grupo"] = _grupo_reg
        if not _grupo_ok:
            _seguro(_grupo_registrar_nao_entrada, simbolo, (sinal or {}).get("score"),
                    (sel or {}).get("limiar"), _grupo_reg["motivo"], "grupo_veto")
            decisao.update({"acao": "WAIT", "tamanho": 0, "motivo": _grupo_reg["motivo"]})
            _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "grupo_veto", _grupo_reg["motivo"], {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
            _anotar_decisao(decisao, av)
            _registrar_wait(log_acao, decisao["motivo"], preco)
            return decisao
    if _SENTIMENTO_MOD is not None and prop_vaga.get("par"):
        _atual = _leque_pares_cache()
        if prop_vaga["par"] not in _atual:
            ok_rot = bool(_seguro(_SENTIMENTO_MOD.definir_vaga_b2, _estudos_b2_get_estrito,
                                  _assistente_b2_existe, _assistente_b2_put,
                                  prop_vaga["par"], prop_vaga["motivo"],
                                  travar=(LEQUE_TRAVA_SEMENTE["motivo"]
                                          if prop_vaga["par"] == LEQUE_TRAVA_SEMENTE["par"] else None)))
            if not ok_rot:
                # Rotacao NAO registrada (B2 ilegivel): registra no log
                # e NAO invalida o cache — a vaga em memoria continua
                # sendo a ultima conhecida. A entrada segue normalmente:
                # a falha da rotacao nao veta nem atrasa a ordem
                # (assimetria intencional com o gatilho de boato, onde
                # a falha da rotacao veta a entrada).
                log("[Leque] Rotação pós-entrada de %s falhou no B2; vaga não registrada."
                    % prop_vaga["par"])
            else:
                _leque_cache.update(ts=0.0, pares=None)
    t_envio = time.time()
    # Ledger (12/12): trade_id nasce antes da ordem (sem I/O); os eventos
    # só são emitidos DEPOIS de executar — escrita nunca atrasa a entrada.
    _ledger_tid = (_LEDGER_MOD.novo_trade_id(
        simbolo, int(t_envio * 1000), (ponte_info or {}).get("job_id"))
        if _LEDGER_MOD is not None and not fechando else None)
    via_limit = False
    if fechando or TESTE_AUTO_DEMO or not ENTRADA_LIMIT:
        ordem, ok = enviar_ordem(acao, qtd_final, reduce_only=fechando, simbolo=simbolo)
    else:
        via_limit = True
        ordem, ok, qtd_exec = enviar_ordem_limit(acao, qtd_final, False, fallback_market=LIMIT_FALLBACK_MARKET, simbolo=simbolo,
                                              espera_seg=(6 if abertas else None))
        if ok and qtd_exec > 0:
            qtd_final = qtd_exec
    if not fechando:
        # L3: registra a decisão de entrada no formato de 6 seções (P1–P6) no log do B2.
        log_acao["decisao_6_secoes"] = _decisao_6_secoes(
            sinal, simbolo, acao, preco, qtd_final, stop_pct, tp_pct, decisao.get("motivo", ""), sp)
    log_acao["ordem"] = ordem
    if ok:
        decisao["tamanho"] = qtd_final
        # AL1 §5.2: liga a entrada ao evento que a provocou (None quando não houve).
        _ev_crz = _cruzamento_evento_do_ciclo(simbolo)
        novo = {_k("ultima_ordem_ts", simbolo): time.time()}
        if not fechando:
            novo.update({
                _k("entrada_ts", simbolo): time.time(),
                _k("entrada_lado", simbolo): acao,
                _k("entrada_preco", simbolo): preco,
                _k("entrada_motivo", simbolo): decisao.get("motivo", "")[:160],
                _k("entrada_score", simbolo): sinal["score"] if sinal else None,
                _k("entrada_vol", simbolo): sinal.get("vol_ratio") if sinal else None,
                _k("entrada_comp", simbolo): (sinal.get("componentes") if sinal else None),
                _k("entrada_limiar", simbolo): (lim_entrada or {}).get("limiar"),
                _k("entrada_limiar_motivo", simbolo): (lim_entrada or {}).get("limiar_motivo"),
                _k("entrada_limiar_base", simbolo): (lim_entrada or {}).get("limiar_base"),
                _k("entrada_limiar_dist", simbolo): (lim_entrada or {}).get("limiar_dist"),
                _k("entrada_limiar_cruz", simbolo): (lim_entrada or {}).get("limiar_cruz"),
                _k("entrada_limiar_atr", simbolo): (lim_entrada or {}).get("limiar_atr"),
                _k("entrada_regras", simbolo): (_seguro(_regras_casam_sombra, sinal, simbolo, acao) or []),
                "entradas_ts": [float(t) for t in (estado.get("entradas_ts") or []) if time.time() - float(t) < 86400] + [time.time()],
                _k("entrada_feat", simbolo): ({"atr": sinal.get("atr_pct"), "rsi": sinal.get("rsi"),
                                               "hora": time.gmtime().tm_hour,
                                               # L3: regime na entrada (habilita o teste do veto EMA200)
                                               "ema200_1h": sinal.get("ema200_1h"),
                                               "cruz_ema200": sinal.get("cruz_ema200")} if sinal else {}),
                _k("entrada_spread_pct", simbolo): sp,  # L3: spread bid/ask na entrada (%)
                _k("entrada_decisao_6_secoes", simbolo): log_acao.get("decisao_6_secoes"),  # L3
                _k("parcial_50_feita", simbolo): False,  # L2: parcial de 50% ainda não executada
                _k("parcial_fator", simbolo): 1.0,  # L2: escala dos degraus (0,5 após a parcial)
                _k("sl_pct", simbolo): stop_pct,
                _k("stop_tp_origem", simbolo): stop_tp_origem,  # auditoria: veredito x padrao_atr
                _k("risco_r_usdt", simbolo): round(abs(qtd_final) * preco * stop_pct / 100.0, 6) if stop_pct else None,  # escada §3: R efetivo da posicao (orcamento de risco em USDT)
                _k("tp_pct", simbolo): tp_pct,
                _k("pico_pct", simbolo): 0.0,
                _k("ultimo_motivo_saida", simbolo): None,
                _k("entrada_cruzamento_id", simbolo): (_ev_crz or {}).get("id"),
                _k("entrada_cruzamento_origem", simbolo): (_ev_crz or {}).get("origem"),
                _k("entrada_envio_ts", simbolo): t_envio,
                _k("ledger_trade_id", simbolo): _ledger_tid,
                _k("stop_liquido_atual", simbolo): None,   # a vigília inicializa (stop inicial da estratégia)
                _k("stop_liquido_inicial", simbolo): None,
                _k("stop_trade_key", simbolo): None,   # vigília amarra ao ledger_trade_id novo
                _k("stop_anomalia_key", simbolo): None,
                # Teto explícito: 0,40% do saldo NESTE snapshot (mesmo
                # valor após restart; saldo inválido = sem cap, legado).
                _k("cap_usdt", simbolo): (round(float(saldo_usdt) * 0.004, 6)
                                          if saldo_usdt and float(saldo_usdt) > 0 else None),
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
        # P0.4: relata a entrada a CEO (o Telegram nao recebe nada por trade — P0.5).
        _seguro(_ponte_trade_evento, "entrada", {
            "simbolo": simbolo, "lado": acao, "preco_entrada": preco,
            "qtd": qtd_final, "margem_usdt": round(qtd_final * preco / float(LEVERAGE), 4),
            "score": (sinal or {}).get("score"), "limiar": (lim_entrada or {}).get("limiar"),
            "stop_pct": stop_pct, "tp_pct": tp_pct, "motivo": decisao.get("motivo", ""),
            "stop_tp_origem": stop_tp_origem,
            "fechando": bool(fechando), "margem_max_pct": margem_max_pct})
        _seguro(_antecipacao_heartbeat_marcar, "antecipacao_ultima_decisao_ts")  # P5
        _seguro(_antecipacao_checar_cegueira)  # P5: alerta se ha >1h sem analise ao vivo
        if not fechando:
            # Ledger: decisão/veredito aplicado (job_id da ponte) + ACK/fills
            # da ordem de entrada. Pós-execução e best-effort, sempre.
            _job_id = (ponte_info or {}).get("job_id")
            _seguro(_ledger_emitir, "decisao", simbolo,
                    "decisao:%s" % (_job_id or int(t_envio)),
                    trade_id=_ledger_tid, job_id=_job_id, lado=acao,
                    status="APLICADA", motivo=decisao.get("motivo", ""),
                    qty_pedida=qtd_final, preco_medio=preco,
                    extras={"score": (sinal or {}).get("score"),
                            "limiar": (lim_entrada or {}).get("limiar"),
                            "stop_pct": stop_pct, "tp_pct": tp_pct,
                            "stop_tp_origem": stop_tp_origem,
                            "margem_max_pct": margem_max_pct,
                            "origem": (ponte_info or {}).get("origem") or "sincrono"})
            _pnl_ent = _pnl_realizado_das_pernas(simbolo, _pernas_da_ordem(ordem))
            _seguro(_ledger_registrar_ordem, "entrada", simbolo, acao, ordem,
                    trade_id=_ledger_tid, job_id=_job_id, pnl=_pnl_ent)
            _seguro(_primeiras_entradas_avisar, simbolo, acao, preco)  # P1: 1a/2a entrada do novo leque (ordem 10/12 10:18)
            # TRAVA DA VAGA (Danilo 14:24, a): a entrada no par travado
            # libera a trava — a vaga virou posicao; a trava ja cumpriu
            # o papel (impedir a troca antes da entrada). Best-effort:
            # se falhar, a trava fica e a proxima entrada no par tenta
            # de novo (nunca quebra a ordem, que ja executou).
            _seguro(_leque_liberar_trava, simbolo, "entrada decidida pelo grupo")
    else:
        if via_limit:
            motivo_falha = f"Limit post-only não executou em {LIMIT_ESPERA_SEG}s; entrada cancelada sem pagar taker ({str(ordem)[:80]})"
        else:
            motivo_falha = f"Ordem rejeitada pela Binance: {str(ordem)[:120]}"
        decisao.update({"acao": "WAIT", "motivo": motivo_falha, "tamanho": 0})
        if not fechando:
            _seguro(_registrar_nao_execucao, (ponte_info or {}).get("job_id"), simbolo, acao, "ordem", motivo_falha, {"margem_max_pct": margem_max_pct, "stop_pct": stop_pct, "tp_pct": tp_pct, "preco": preco})
        log(f"[Trade] Ordem {acao} {simbolo} rejeitada: {ordem}")
        # P0.4: relata a rejeicao a CEO (erro de execucao).
        _seguro(_ponte_trade_evento, "erro", {
            "simbolo": simbolo, "lado": acao, "motivo": motivo_falha,
            "score": (sinal or {}).get("score"), "limiar": (lim_entrada or {}).get("limiar"),
            "stop_pct": stop_pct, "tp_pct": tp_pct})
        if not fechando:
            _job_id = (ponte_info or {}).get("job_id")
            _seguro(_ledger_emitir, "decisao", simbolo,
                    "decisao:%s" % (_job_id or int(t_envio)),
                    trade_id=_ledger_tid, job_id=_job_id, lado=acao,
                    status="APLICADA", motivo=decisao.get("motivo", ""),
                    qty_pedida=qtd_final, preco_medio=preco,
                    extras={"score": (sinal or {}).get("score"),
                            "origem": (ponte_info or {}).get("origem") or "sincrono"})
            _seguro(_ledger_emitir, "erro_execucao", simbolo,
                    "entrada-falhou:%s" % int(t_envio),
                    trade_id=_ledger_tid, job_id=_job_id, lado=acao,
                    status="ERRO", motivo=motivo_falha, qty_pedida=qtd_final)
            _seguro(_ledger_registrar_ordem, "entrada", simbolo, acao, ordem,
                    trade_id=_ledger_tid, job_id=_job_id)
    return decisao


_PLANO_EXEC_CACHE = {"ts": 0.0, "planos": []}
_PLANO_EXEC_TENTATIVA = {}  # par -> ts da ultima tentativa (anti-spam)
_PLANO_VAGA_TROCA_TS = [0.0]  # ultima troca de vaga por plano (anti-churn)
_PLANO_SINAL_CACHE = {}  # par -> (ts, sinal demo) cache 60s
_PLANO_AVISO_TS = {}  # par -> ts do ultimo aviso visivel (throttle)
_PLANO_VAZIO_LOG_TS = [0.0]
_PLANO_REAL_CACHE = {}  # par -> (ts, vol/funding reais) cache 60s
_PLANO_REPLANO_TS = [0.0]  # aviso visivel: nenhum plano na zona


def _plano_sinal_real(par):
    """Vol/funding do mercado REAL p/ confirmar plano armado.

    Zona/plano nascem da analise real (vigia fapi.binance.com), mas o
    sinal do ciclo vem da DEMO (klines/funding demo divergem e o
    vol_ratio demo pode barrar plano valido p/ sempre, em silencio).
    Preco de execucao continua o da demo (_preco_atual). Falha de
    rede = {} e o chamador usa o sinal demo (fail-safe). Nunca levanta.
    """
    _c = _PLANO_REAL_CACHE.get(par)
    if _c and time.time() - _c[0] < 60:
        return dict(_c[1])
    try:
        r = requests.get("https://fapi.binance.com/fapi/v1/klines",
                         params={"symbol": par, "interval": "15m",
                                 "limit": 30}, timeout=(4, 7))
        if r.status_code != 200:
            _PLANO_REAL_CACHE[par] = (time.time(), {})
            return {}
        _kl = r.json()
        vols = [float(k[5]) for k in _kl[:-1]]
        if len(vols) < 22:
            _PLANO_REAL_CACHE[par] = (time.time(), {})
            return {}
        media = sum(vols[-22:-2]) / 20.0
        if media <= 0:
            _PLANO_REAL_CACHE[par] = (time.time(), {})
            return {}
        _vol_fechado = (sum(vols[-2:]) / 2.0) / media
        # Volume FRESCO: candle atual pro-rata pelo tempo decorrido.
        # Antes era so diagnostico descartado: plano na zona esperava
        # 2 candles FECHADOS confirmarem (ate 30min) e o preco saia
        # da zona (ENA 17:45 na zona sem entrar). Gate segue >=0,85;
        # fracao minima 0,2 (3min) evita spike de abertura.
        _vol_atual = 0.0
        try:
            _frac = (time.time() * 1000.0 - float(_kl[-1][0])) / 900000.0
            if _frac >= 0.2:
                _vol_atual = (float(_kl[-1][5]) / min(_frac, 1.0)) / media
        except Exception:
            _vol_atual = 0.0
        out = {"vol_ratio": round(max(_vol_fechado, _vol_atual), 2),
               "vol_fonte": "real_fresco" if _vol_atual > _vol_fechado else "real",
               "vol_candle_atual_ratio": round(_vol_atual, 2)}
        r2 = requests.get("https://fapi.binance.com/fapi/v1/premiumIndex",
                          params={"symbol": par}, timeout=(4, 7))
        if r2.status_code == 200:
            _pi = r2.json()
            out["funding_pct"] = float(
                _pi.get("lastFundingRate", 0.0) or 0.0) * 100.0
            out["funding_fonte"] = "real"
            try:
                out["preco_real"] = float(_pi.get("markPrice") or 0.0)
            except (TypeError, ValueError):
                pass
        _PLANO_REAL_CACHE[par] = (time.time(), dict(out))
        return out
    except Exception:
        # cache negativo 60s: falha real nao vira 2 req a cada 20s
        # nem some sem rastro (chamador marca fonte demo no aviso).
        _PLANO_REAL_CACHE[par] = (time.time(), {})
        return {}


def _plano_valores(plano, preco_demo, sinal=None, rr=None):
    """Valores do gate p/ evento visivel: preco DEMO (decisao da zona),
    zona, spread demo medido, vol, funding, RRliq. Nunca levanta."""
    sinal = sinal or {}
    return {"preco": preco_demo, "preco_demo": preco_demo,
            "preco_real": sinal.get("preco_real"),
            "zona_min": plano.get("zona_min"), "zona_max": plano.get("zona_max"),
            "spread_pct": _seguro(_spread_pct, plano.get("par")),
            "spread_max_pct": MAX_SPREAD_PCT,
            "vol_ratio": sinal.get("vol_ratio"), "vol_min": plano.get("vol_min"),
            "funding_pct": sinal.get("funding_pct"), "rr_liq": rr,
            "margem_max_pct": plano.get("margem_max_pct"),
            "stop_pct": plano.get("stop_pct"), "tp_pct": plano.get("tp_pct")}


def _plano_aviso_visivel(par, lado, gate, motivo, valores, agora):
    """Plano aprovado barrado = nao_execucao visivel (ponte/repo +
    B2 + Telegram) em ate 1 ciclo, throttle 300s por (par,gate)."""
    _chave = (par, gate)
    if agora - _PLANO_AVISO_TS.get(_chave, 0) < 300:
        return
    _PLANO_AVISO_TS[_chave] = agora
    _seguro(_registrar_nao_execucao, "PLANO-%s-%d" % (par, int(agora)),
            par, lado, gate, motivo, valores)


def _plano_exec_ciclo(saldo_usdt, capital_disp, abertas, res_detalhado,
                      estado, operar_multi, sinais):
    """Plano armado PRE-APROVADO executa na hora (sem ponte/score).

    Roda no ciclo de varredura (20s), ANTES da avaliacao por score:
    par do plano NO LEQUE, sem posicao, preco na zona, volume fresco
    >= vol_min, funding nao adverso e RR liquido >= 1,8 -> chama a
    MESMA execucao aprovada (demo/kill/teto 0,40/spread/margem/grupo
    intactos; rejeicao vira nao_execucao visivel). Score nao barra:
    correcao p/ long / repique p/ short tem score misto por construcao
    (XMR BUY na zona com score -2 nunca gerava pedido). V2: plano
    aprovado FORA do leque tambem nao espera vigia/ponte: troca a
    vaga mais fraca (nunca moeda com posicao nem vaga travada) via
    definir_vaga_b2 e executa no MESMO ciclo, reconfirmando a zona
    com preco fresco apos a troca. Falha de vaga/zona pos-troca =
    nao_execucao visivel + anti-spam, sem entrada. Devolve a
    decisao executada ou None (segue o ciclo normal). Nunca levanta."""
    _par_atual, _lado_atual = "PLANOS", "BUY"
    try:
        agora = time.time()
        if _PLANO_EXEC_MOD is None:
            if not TESTE_AUTO_DEMO:
                _plano_aviso_visivel(
                    "PLANOS", "BUY", "modulo_ausente",
                    "zeus_plano_exec nao importou: plano armado na "
                    "zona NAO executa nem gera evento", {}, agora)
            return None
        if TESTE_AUTO_DEMO:
            return None
        if agora - _PLANO_EXEC_CACHE["ts"] >= 60:
            _txt = _seguro(_vigia_planos_texto)
            _novos = (_PLANO_EXEC_MOD.carregar_planos_exec(_txt, agora)
                      if _txt else [])
            if _novos:
                _PLANO_EXEC_CACHE.update(ts=agora, planos=_novos)
            else:
                # Falha de leitura/parse NAO apaga o ultimo plano bom:
                # antes 1 GET falho zerava o cache e ENA na zona
                # sumia em silencio por 60s+ (so log a cada 300s).
                _PLANO_EXEC_CACHE["ts"] = agora
                _plano_aviso_visivel(
                    "PLANOS", "BUY", "planos_indisponivel",
                    "planos.json ilegivel/vazio neste ciclo; mantidos "
                    "%d plano(s) do cache" % len(
                        _PLANO_EXEC_CACHE["planos"]), {}, agora)
        planos = _PLANO_EXEC_CACHE["planos"]
        if not planos:
            if agora - _PLANO_VAZIO_LOG_TS[0] >= 300:
                _PLANO_VAZIO_LOG_TS[0] = agora
                log("[PlanoExec] SEM planos carregados (planos.json "
                    "ilegivel/vazio ou modulo ausente) - plano armado "
                    "NAO executa neste estado.")
            return None
        leque_lista = list(_leque_pares_cache() or [])
        leque = set(leque_lista)
        abertos = {x["simbolo"] for x in (abertas or [])}
        _fora = []
        if len(abertos) >= MAX_POSICOES_ABERTAS:
            _plano_aviso_visivel(
                planos[0]["par"], planos[0]["lado"], "posicoes_cheias",
                "plano armado nao avaliado: %d posicao(oes) aberta(s)"
                % len(abertos), {}, agora)
            return None
        for plano in planos:
            par, lado = plano["par"], plano["lado"]
            _par_atual, _lado_atual = par, lado
            if par in abertos:
                continue
            # PRECO PRIMEIRO: fora da zona nao gasta sinal demo nem
            # vol/funding real (4 planos x 2 req a cada ciclo atrasava
            # e podia rate-limitar justamente o toque na zona).
            preco = _seguro(_preco_atual, par) or 0.0
            if not (plano["zona_min"] <= preco <= plano["zona_max"]):
                _dist = ((plano["zona_min"] / preco - 1.0) * 100.0
                         if preco and preco < plano["zona_min"] else
                         (preco / plano["zona_max"] - 1.0) * 100.0
                         if preco else 999.0)
                _fora.append("%s %s preco_demo %.6g zona %.6g-%.6g "
                             "dist %+.2f%%"
                             % (lado, par, preco, plano["zona_min"],
                                plano["zona_max"], _dist))
                # Perto da zona (<=1,5%) ou sem preco demo: confere o
                # preco REAL (cache 60s). Real na zona + demo fora =
                # divergencia visivel, nunca silencio nem entrada no
                # preco errado (execucao segue preco demo).
                if not preco or abs(_dist) <= 1.5:
                    _real = _plano_sinal_real(par)
                    _pr = _real.get("preco_real") or 0.0
                    if _pr and plano["zona_min"] <= _pr <= plano["zona_max"]:
                        _plano_aviso_visivel(
                            par, lado, "preco_demo_divergente",
                            "preco REAL %.6g NA ZONA %.6g-%.6g mas "
                            "preco DEMO %.6g fora/sem preco: plano "
                            "nao executa no preco errado" % (
                                _pr, plano["zona_min"],
                                plano["zona_max"], preco),
                            _plano_valores(plano, preco,
                                           {"preco_real": _pr}), agora)
                continue
            # NA ZONA: anti-spam/bloqueio sao VISIVEIS (antes anti-spam
            # era continue mudo e bloqueio fora da zona mascarava).
            _tent = _PLANO_EXEC_TENTATIVA.get(par, 0)
            if agora - _tent < 900:
                _plano_aviso_visivel(
                    par, lado, "anti_spam",
                    "plano NA ZONA preco_demo %.6g mas anti-spam de "
                    "tentativa ativo: faltam %ds" % (
                        preco, int(900 - (agora - _tent))),
                    _plano_valores(plano, preco), agora)
                continue
            bloqueio = _seguro(_bloqueio_entrada, saldo_usdt,
                                res_detalhado, par)
            if bloqueio:
                log("[PlanoExec] %s %s barrado: %s" % (lado, par, bloqueio))
                _plano_aviso_visivel(par, lado, "bloqueio", bloqueio,
                                     _plano_valores(plano, preco), agora)
                # Bloqueio de UM plano nao mata o ciclo: os proximos
                # planos armados ainda sao avaliados neste mesmo ciclo.
                continue
            sinal = (sinais or {}).get(par)
            if not sinal:
                _cache = _PLANO_SINAL_CACHE.get(par)
                if _cache and agora - _cache[0] < 60:
                    sinal = _cache[1]
                else:
                    # _seguro: excecao do sinal demo nao pode matar
                    # o plano na zona (outer except era so log).
                    sinal = _seguro(lambda: calcular_sinal_tecnico(par))
                    if sinal:
                        _PLANO_SINAL_CACHE[par] = (agora, sinal)
            # Na zona, sinal demo ausente NAO mata o plano: vol/funding
            # reais + preco demo bastam p/ avaliar; score 0 nao barra e
            # todos os portoes de execucao seguem valendo.
            sinal = dict(sinal or {"score": 0, "preco": preco})
            _real = _plano_sinal_real(par)
            sinal.update(_real)  # vol/funding reais
            if not _real:
                sinal.setdefault("vol_fonte", "demo/sem-real")
                sinal.setdefault("funding_fonte", "demo/sem-real")
            # Zona decidida SO pelo preco DEMO (execucao e demo):
            # preco real/sinal nunca aprova zona que a demo nao tem.
            if not preco:
                _plano_aviso_visivel(
                    par, lado, "sem_preco_demo",
                    "plano sem preco DEMO fresco: nao decide zona "
                    "pelo preco real", _plano_valores(plano, preco, sinal),
                    agora)
                continue
            custo = _custo_total_taxas_pct(lado, sinal.get("funding_pct"))
            ok, motivo, rr = _PLANO_EXEC_MOD.avaliar_plano(
                plano, preco, sinal.get("vol_ratio"),
                sinal.get("funding_pct"), custo)
            if not ok:
                log("[PlanoExec] %s %s aguardando: %s (score %+d nao barra)"
                    % (lado, par, motivo, int(sinal.get("score") or 0)))
                if plano["zona_min"] <= preco <= plano["zona_max"]:
                    # NA ZONA e barrado: isso e o trade parado - aviso
                    # visivel com o gate exato, nao so log.
                    _plano_aviso_visivel(
                        par, lado, "plano_condicao",
                        "plano na zona barrado: %s (preco demo %.6g "
                        "preco_real %s vol %s fonte %s vol_candle %s "
                        "funding %s fonte %s)" % (
                            motivo, preco, sinal.get("preco_real"),
                            sinal.get("vol_ratio"),
                            sinal.get("vol_fonte", "demo"),
                            sinal.get("vol_candle_atual_ratio"),
                            sinal.get("funding_pct"),
                            sinal.get("funding_fonte", "demo")),
                        _plano_valores(plano, preco, sinal, rr), agora)
                continue
            _sp = _seguro(_spread_pct, par)
            if _sp is not None and _sp > MAX_SPREAD_PCT:
                _plano_aviso_visivel(
                    par, lado, "spread",
                    "plano pre-aprovado NA ZONA barrado: spread DEMO "
                    "%.3f%% > %.3f%% (preco_demo %.6g zona %.6g-%.6g "
                    "vol %s RRliq %.2f)" % (
                        _sp, MAX_SPREAD_PCT, preco, plano["zona_min"],
                        plano["zona_max"], sinal.get("vol_ratio"), rr),
                    _plano_valores(plano, preco, sinal, rr), agora)
                _PLANO_EXEC_TENTATIVA[par] = agora - 720  # retry 180s
                continue
            # Anti-spam so apos vaga garantida/execucao tentada: falha
            # de vaga NAO trava o plano por 900s (retry em 180s abaixo).
            _PLANO_EXEC_TENTATIVA[par] = agora
            if par not in leque:
                # V2 velocidade: plano aprovado fora do leque troca a
                # vaga mais fraca e executa NESTE ciclo (sem vigia/
                # ponte). Fail-closed em qualquer etapa.
                _job_vaga = "PLANO-%s-%d" % (par, int(agora))
                _valores = _plano_valores(plano, preco, sinal, rr)
                if agora - _PLANO_VAGA_TROCA_TS[0] < 180:
                    log("[PlanoExec] %s %s na zona fora do leque; troca "
                        "de vaga em cooldown anti-churn." % (lado, par))
                    _plano_aviso_visivel(
                        par, lado, "vaga_cooldown",
                        "plano aprovado NA ZONA fora do leque, troca "
                        "de vaga em cooldown anti-churn 180s",
                        _valores, agora)
                    # retry 180s: antes tentativa=agora travava 900s
                    # em silencio apos o cooldown acabar.
                    _PLANO_EXEC_TENTATIVA[par] = agora - 720
                    continue
                _travada = _seguro(_leque_trava_vigente) or {}
                _scores = {}
                for _p in leque_lista:
                    _sg = (sinais or {}).get(_p)
                    if not _sg:
                        _sg = _seguro(calcular_sinal_tecnico, _p)
                    if _sg:
                        _scores[_p] = _sg.get("score")
                _sai = None
                if hasattr(_PLANO_EXEC_MOD, "escolher_vaga_troca"):
                    _sai = _PLANO_EXEC_MOD.escolher_vaga_troca(
                        leque_lista, abertos,
                        {_travada.get("par")} - {None}, _scores,
                        {p["par"] for p in planos})
                if (not _sai or _SENTIMENTO_MOD is None
                        or not _leque_cache.get("b2_ok")):  # leque legado/sem B2: nao troca no escuro
                    _mot = ("sem vaga elegivel p/ troca (posicao/trava) "
                            "ou modulo de leque indisponivel; leque=%s "
                            "abertos=%s" % (leque_lista, sorted(abertos)))
                    log("[PlanoExec] %s %s NAO trocou vaga: %s"
                        % (lado, par, _mot))
                    _seguro(_registrar_nao_execucao, _job_vaga, par, lado,
                            "vaga", _mot, _valores)
                    _PLANO_EXEC_TENTATIVA[par] = agora - 720  # retry 180s
                    continue
                _motivo_vaga = ("plano armado pre-aprovado na zona "
                                "(%s); troca vaga mais fraca %s e "
                                "executa no mesmo ciclo" % (motivo, _sai))
                _ok_rot = bool(_seguro(
                    _SENTIMENTO_MOD.definir_vaga_b2,
                    _estudos_b2_get_estrito, _assistente_b2_existe,
                    _assistente_b2_put, par, _motivo_vaga,
                    vaga=leque_lista.index(_sai)))
                if not _ok_rot:
                    _mot = ("definir_vaga_b2 falhou trocando %s por %s "
                            "(B2/trava); sem entrada" % (_sai, par))
                    log("[PlanoExec] %s" % _mot)
                    _seguro(_registrar_nao_execucao, _job_vaga, par, lado,
                            "vaga", _mot, _valores)
                    _PLANO_EXEC_TENTATIVA[par] = agora - 720  # retry 180s
                    continue
                _PLANO_VAGA_TROCA_TS[0] = agora
                _leque_cache.update(ts=0.0, pares=None)
                log("[PlanoExec] vaga trocada %s -> %s (plano na zona); "
                    "executando no mesmo ciclo." % (_sai, par))
                # Zona reconfirmada com preco fresco pos-troca: saiu
                # da zona durante a escrita, nao persegue.
                preco = _preco_atual(par) or preco
                _ok2, _mot2, _rr2 = _PLANO_EXEC_MOD.avaliar_plano(
                    plano, preco, sinal.get("vol_ratio"),
                    sinal.get("funding_pct"), custo)
                if not _ok2:
                    log("[PlanoExec] %s %s pos-troca fora da condicao: %s"
                        % (lado, par, _mot2))
                    _seguro(_registrar_nao_execucao, _job_vaga, par, lado,
                            "zona_pos_troca", _mot2, _valores)
                    _PLANO_EXEC_TENTATIVA[par] = agora - 720  # retry 180s
                    continue
                motivo = _mot2 + " (vaga trocada de %s)" % _sai
            log("[PlanoExec] %s %s EXECUTANDO pre-aprovado: %s"
                % (lado, par, motivo))
            decisao = {"acao": lado, "tamanho": 0, "simbolo": par,
                       "motivo": "Plano armado pre-aprovado: " + motivo}
            sel = {"simbolo": par, "sinal": sinal, "lado_local": lado,
                   "sl_pct": plano["stop_pct"], "tp_alvo": plano["tp_pct"],
                   "limiar": None, "stats_moeda": {}, "moeda_ruim": False,
                   "exigido": None}
            av = {"direcao": "LONG" if lado == "BUY" else "SHORT",
                  "lado": lado, "score": sinal.get("score"),
                  "detalhe": "plano_armado"}
            ctx = {"simbolo": par, "acao": lado, "sel": sel,
                   "sinal": sinal, "decisao": decisao,
                   "saldo_usdt": saldo_usdt, "abertas": abertas or [],
                   "capital_disp": capital_disp, "preco": preco,
                   "stop_pct": plano["stop_pct"],
                   "tp_pct": plano["tp_pct"], "sent_lev": {},
                   "vigia_opiniao": None, "prop_vaga": {},
                   "log_acao": {"simbolo": par, "preco": preco,
                                "sinal": sinal, "ts": int(agora)},
                   "av": av, "res_detalhado": res_detalhado,
                   "operar_multi": operar_multi, "pos_atual": 0,
                   "estado": estado, "lim_entrada": None,
                   "ponte_info": {"job_id": "PLANO-%s-%d" % (par, int(agora)),
                                  "origem": "plano_armado"},
                   "margem_max_pct": plano["margem_max_pct"],
                   "stop_tp_origem": "plano_armado"}
            _dec = _trade_executar_entrada_aprovada(ctx)
            if not (_dec or {}).get("tamanho"):
                # Rejeicao transitoria (spread/grupo/ordem) nao trava
                # o plano 900s: retry em 180s, ainda na zona.
                _PLANO_EXEC_TENTATIVA[par] = agora - 720
            return _dec
        if _fora and len(_fora) == len(planos) \
                and len(abertos) < MAX_POSICOES_ABERTAS \
                and agora - _PLANO_REPLANO_TS[0] >= 300:
            # Nenhum plano na zona e sem posicao = trade parado por
            # plano vencido/estreito: aviso VISIVEL p/ equipe
            # replanejar com preco fresco, nao silencio/log local.
            _PLANO_REPLANO_TS[0] = agora
            _p0 = planos[0]
            _plano_aviso_visivel(
                _p0["par"], _p0["lado"], "plano_fora_zona_replanejar",
                "nenhum plano na zona, vaga(s) livre(s) %d/%d: " % (MAX_POSICOES_ABERTAS - len(abertos), MAX_POSICOES_ABERTAS) + " | ".join(_fora),
                {"preco": None}, agora)
        return None
    except Exception as exc:
        log("[PlanoExec] falha (ciclo normal segue): %s" % exc)
        # Excecao em plano na zona era so log local: evento visivel
        # throttled com par/gate (ciclo normal segue, sem entrada).
        try:
            _plano_aviso_visivel(
                _par_atual, _lado_atual, "plano_excecao",
                "excecao no plano_exec: %s: %s" % (
                    type(exc).__name__, exc), {}, time.time())
        except Exception:
            pass
        return None


def analisar_e_operar():
    global _chamadas_llm_evitadas, _ultimo_watchlist_txt, _ultimo_ranking_txt
    _restaurar_contadores()
    _CRZ_CICLO.clear()  # AL1: eventos do ciclo anterior já foram fechados por _concluir_ciclo
    _seguro(carregar_filtros_exchange)  # tick, step e notional mínimo reais do símbolo principal

    if not BINANCE_KEY or not BINANCE_SECRET:
        log("[Trade] Binance sem chave/segredo configurados.")
        return _concluir_ciclo({"acao": "WAIT", "motivo": "Chaves da Binance não configuradas", "tamanho": 0}, None)

    # P1: o simbolo principal e a PRIMEIRA vaga do leque com preco na
    # Binance demo (sem ancora fixa); pares que nao existem na demo
    # (ex.: BTWUSDT/ALLOUSDT) sao pulados em vez de matar o ciclo.
    # BINANCE_SYMBOL so e o fallback quando nenhum par do leque tem preco.
    _operaveis = _simbolos_operaveis() or [BINANCE_SYMBOL]
    simbolo_principal = None
    preco = None
    for _cand in _operaveis:
        _tk = binance_request("GET", "/fapi/v1/ticker/price", {"symbol": _cand}, assinado=False)
        if _tk and "price" in _tk:
            try:
                _pr = float(_tk["price"])
            except (TypeError, ValueError):
                continue
            simbolo_principal, preco = _cand, _pr
            break
    if simbolo_principal is None and BINANCE_SYMBOL not in _operaveis:
        _tk = binance_request("GET", "/fapi/v1/ticker/price", {"symbol": BINANCE_SYMBOL}, assinado=False)
        if _tk and "price" in _tk:
            try:
                simbolo_principal, preco = BINANCE_SYMBOL, float(_tk["price"])
            except (TypeError, ValueError):
                pass
    if simbolo_principal is None:
        return _concluir_ciclo({"acao": "WAIT", "motivo": "Falha ao obter preço da Binance", "tamanho": 0}, None)
    if simbolo_principal != _operaveis[0]:
        log(f"[Trade] Sem preço para {_operaveis[0]} na Binance demo; principal passou a {simbolo_principal}.")

    saldo_info = consultar_saldo()
    saldo_usdt = saldo_info["saldo"] if saldo_info else 100.0
    if saldo_info:
        _ULTIMO_SALDO.update(usdt=saldo_usdt, ts=time.time())
    capital_disp = min(saldo_usdt, saldo_info.get("disponivel", saldo_usdt)) if saldo_info else saldo_usdt
    # P1 (HOLD 20%): em demo (paper) o hold nao saiu da carteira de
    # futures — subtrai a reserva da base de margem p/ o grupo nao contar
    # o mesmo dinheiro duas vezes. Em live a transferencia ja encolheu o
    # saldo real, entao a reserva e 0. O relatorio horario mostra o saldo real.
    _reserva_hold = _seguro(_hold_reserva_margem) or 0.0
    saldo_real = saldo_usdt  # B1 (correcao P1): o placar recebe o saldo REAL, nao a base ajustada pela reserva do hold
    if _reserva_hold > 0:
        saldo_usdt = max(0.0, saldo_usdt - _reserva_hold)
        capital_disp = max(0.0, capital_disp - _reserva_hold)
    if saldo_info:
        _seguro(_placar_atualizar, saldo_real)
    operar_multi = _multi_ativo_ativo()  # OPERAR_WATCHLIST=true com outros ativos na watchlist (fora do modo de teste)
    pos_atual = _posicao_atual_simbolo(simbolo_principal)

    res_detalhado = _resultados_cache()
    estado = carregar_estado()
    for s_aval in (_simbolos_gerenciados() if operar_multi else [simbolo_principal]):
        principal = s_aval == simbolo_principal
        _avaliar_mudanca_resultado_realizado(
            res_detalhado,
            preco if principal else 0.0,
            estado.get(_k("entrada_lado", s_aval)) or (("BUY" if pos_atual >= 0 else "SELL") if principal else "MERCADO"),
            estado.get(_k("entrada_motivo", s_aval)) or "Ciclo de avaliação da Demo",
            s_aval,
        )

    if not operar_multi and pos_atual == 0:
        _seguro(_conciliar_saida_exchange)  # stop/alvo executado na Binance: limpa restos e inicia o cooldown

    sinal = calcular_sinal_tecnico(simbolo_principal)
    if isinstance(sinal, dict) and sinal.get("ema200_1h"):
        # AL1: alimenta o cache de EMA200 lido pelo tick de alertas (sem chamada nova).
        _cruzamento_ema200_guardar(simbolo_principal, sinal["ema200_1h"])
    watchlist, watchlist_txt = _watchlist_cache_get()
    _ultimo_watchlist_txt = watchlist_txt
    log(f"[Mercado] {watchlist_txt}")
    av = _avaliar_direcoes(sinal)  # LONG / SHORT / WAIT pelo score, nas duas direções
    log_acao = {"simbolo": simbolo_principal, "preco": preco, "sinal": sinal,
                "direcao_avaliada": av["direcao"] if av else "WAIT",
                "score": av["score"] if av else None, "ts": int(time.time())}
    sinais = {simbolo_principal: sinal}
    for w in watchlist:
        sinais[w["simbolo"]] = w["sinal"]
    _seguro(_limiar_snapshot_horario, sinais)  # LD4: 1 snapshot/hora por símbolo e direção

    abertas = []
    if operar_multi:
        # 1a) Multi-ativo: gestão local de TODAS as posições abertas (sem LLM) e limites de posições/margem
        # AL1 §4.1: antes da vigília, o cruzamento contra posição aberta é
        # registrado e a checagem P4 roda; depois, os desfechos alimentam o evento.
        _cruzamentos_consumir_posicao(saldo_usdt, res_detalhado)
        fechamentos = gerir_posicoes(sinais)
        _cruzamentos_fechar_posicao(fechamentos)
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
        # AL1 §4.1: o desfecho da vigília (fechar ou manter) alimenta o evento.
        _cruzamentos_fechar_posicao([fechou] if fechou else [])
        if fechou:
            return _concluir_ciclo(fechou, av)
        _chamadas_llm_evitadas += 1  # posição aberta: gestão 100% local, sem LLM
        lado_pos = "LONG" if pos_atual > 0 else "SHORT"
        d = {"acao": "WAIT", "motivo": f"Mantendo posição {lado_pos} aberta ({pos_atual}); stop/alvo sob gestão local.", "tamanho": 0}
        _anotar_decisao(d, av)
        _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
        return _concluir_ciclo(d, av)

    simbolos_abertos = {p["simbolo"] for p in (abertas or [])}
    # PLANO PRE-APROVADO primeiro (velocidade): zona+vol+funding+RR
    # executa sem ponte/score; sem plano valido, ciclo normal intacto.
    if not TESTE_AUTO_DEMO:
        _dec_plano = _plano_exec_ciclo(saldo_usdt, capital_disp, abertas,
                                       res_detalhado, estado, operar_multi,
                                       sinais)
        if _dec_plano is not None:
            return _concluir_ciclo(_dec_plano, av)
    decisao = {"acao": "WAIT", "motivo": "Sem vantagem clara", "tamanho": 0}
    acao = "WAIT"
    prop_vaga = {}
    vigia_opiniao = None  # opinião do vigia p/ o registro da decisão (None = não consultado)
    stop_pct = tp_pct = None
    simbolo = simbolo_principal  # ativo em que esta decisão (e a eventual ordem) vale

    if not TESTE_AUTO_DEMO:
        # 2) Candidatos: principal + watchlist operável, só os que ainda não têm posição aberta
        candidatos = []
        # P1: os candidatos sao as vagas do leque (a 1a e o principal, cujo
        # sinal ja foi calculado; as demais vem da watchlist). Sem multi,
        # so o principal. O BTC (fallback) so e candidato se estiver no
        # leque — ou se o leque nao rendeu nenhum candidato (P2, abaixo).
        _ops = _simbolos_operaveis() if operar_multi else _simbolos_operaveis()[:1]
        for _s in _ops:
            if _s in simbolos_abertos:
                continue
            _sg = sinal if _s == simbolo_principal else next(
                (w["sinal"] for w in watchlist if w["simbolo"] == _s), None)
            if _sg is None:
                continue
            candidatos.append({"simbolo": _s, "sinal": _sg})
        # P2: o principal de fallback (BTCUSDT, com preco e sinal na demo)
        # so vira candidato quando o leque nao rendeu nenhum — o leque
        # continua com prioridade total. Sem sinal do principal, nada muda;
        # se o principal ja tem posicao aberta, tambem nao entra (mesma
        # regra do loop acima).
        if not candidatos and simbolo_principal not in _ops and sinal is not None \
                and simbolo_principal not in simbolos_abertos:
            candidatos.append({"simbolo": simbolo_principal, "sinal": sinal})
            log(f"[Trade] Leque sem candidato com sinal; {simbolo_principal} (fallback) entra como candidato.")
        if not candidatos:
            _chamadas_llm_evitadas += 1
            d = {"acao": "WAIT", "motivo": "Todos os ativos operáveis já têm posição aberta.", "tamanho": 0}
            _anotar_decisao(d, av)
            _registrar_wait({**log_acao, "decisao": d}, d["motivo"], preco)
            return _concluir_ciclo(d, av)

        # 3) Filtros locais (cooldown, pausa, limite diário, score ±SCORE_MIN, vetos, custo/alvo) em cada ativo
        # AL1 §3.1: cruzamentos confirmados consumidos aqui — a moeda afetada
        # é re-pontuada com dados frescos e o limiar é recalculado (fixo,
        # sem LD1). Nunca abre posição nem burla a cadeia (N1–N10).
        _cruzamentos_consumir_entrada(candidatos, sinal, simbolos_abertos)
        # 3) Filtros locais (cooldown, pausa, limite diário, score ±limiar dinâmico, vetos, custo/alvo) em cada ativo
        avaliacoes = [_avaliar_candidato(c["simbolo"], c["sinal"], saldo_usdt, res_detalhado,
                                         bonus_boato=_boato_bonus(c["simbolo"]))
                      for c in candidatos]
        _cruzamentos_anotar_avaliacoes(avaliacoes)
        # Cripto anda junta: não abre outra posição na mesma direção de uma que já está aberta
        _dir_abertas = {}
        for _p in (abertas or []):
            _d = "BUY" if _p["qtd"] > 0 else "SELL"
            _dir_abertas[_d] = _dir_abertas.get(_d, 0) + 1
        for _a in avaliacoes:
            if _a["eligivel"] and MAX_MESMA_DIRECAO and _dir_abertas.get(_a["lado_local"], 0) >= MAX_MESMA_DIRECAO:
                _a["eligivel"] = False
                _a["motivo"] = (f"Direção já aberta: {_dir_abertas[_a['lado_local']]} posição(ões) "
                                f"{_nome_direcao(_a['lado_local'])} (pares correlacionados; máx. {MAX_MESMA_DIRECAO} por direção).")
        _contar_bloqueios(avaliacoes)
        _seguro(_grupo_registrar_nao_entradas_de_avaliacoes, avaliacoes)
        elegiveis = [a for a in avaliacoes if a["eligivel"]]
        def _nota(a):  # margem acima do limiar dinâmico > |score| > relação alvo/custo > volume (LD2/P3)
            sg = a["sinal"] or {}
            razao = ((a.get("mov_esp") or a["tp_alvo"]) / a["custo_rt"]) if (a.get("mov_esp") or a.get("tp_alvo")) and a.get("custo_rt") else 0.0
            lim = a.get("limiar") or 2
            return (abs(sg.get("score", 0)) - lim, abs(sg.get("score", 0)), razao, sg.get("vol_ratio") or 0.0)
        if elegiveis:  # o melhor da lista leva a única vaga
            sel = max(elegiveis, key=_nota)
        else:
            sel = max(avaliacoes, key=lambda a: abs(a["sinal"]["score"]) if a["sinal"] else -1)
        _ultimo_ranking_txt = " > ".join(
            f"{a['simbolo']} {a['sinal']['score']:+d}"
            + (f" (mov/custo {(a.get('mov_esp') or a['tp_alvo']) / a['custo_rt']:.1f}x)" if (a.get("mov_esp") or a.get("tp_alvo")) and a.get("custo_rt") else "")
            + (" ✓" if a["eligivel"] else "")
            for a in sorted([x for x in avaliacoes if x["sinal"]], key=_nota, reverse=True)
        ) or "sem sinais"
        log(f"[Ranking] {_ultimo_ranking_txt} | escolhido: {sel['simbolo']}")
        simbolo, sinal, av = sel["simbolo"], sel["sinal"], sel["av"]
        if simbolo != simbolo_principal:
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
            # VIGIA SOB DEMANDA (decisão de Danilo, 13:14 -03, 09/12/2026):
            # antes de qualquer decisão de trade, o vigia analisa o par/
            # lado candidato com klines frescos; a opinião dele entra no
            # prompt do analista (quando há LLM) e no registro da decisão
            # do grupo. O vigia nunca decide nada sozinho (consultivo,
            # como sentimento e observador): o analista arbitra com a
            # opinião na mesa. Este ramo só existe com elegível — score
            # abaixo do limiar fica em WAIT e nunca chama o vigia (sem
            # LLM, sem escrita no B2).
            linha_vigia, vigia_opiniao = _vigia_analisar_decisao(simbolo, lado_local)
            # Sinal local forte e histórico favorável dispensam o LLM; senão o LLM só confirma/veta
            sent_lev = {}  # GRUPO DECIDE: levantamento de sentimento (1 leitura do B2); o LLM recebe a linha
            prop_vaga = {}  # proposta de rotação de UMA vaga do leque (LLM, com motivo) — só vale se o grupo aprovar a entrada
            # SEM DISPENSA (ordem do Danilo 11/12 15:31): o bot NUNCA entra sem a
            # analista. A dispensa (score forte + historico bom -> entrada direta
            # sem LLM/ponte) foi desligada: todo trade elegivel vai para a ponte
            # e a Muse faz a analise final (entrar ou nao, BUY/SELL, LONG/SHORT,
            # margem). O grupo decide; o bot nao decide sozinho.
            dispensa_llm = False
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
                    f"trade alavancagem {simbolo}", limite=2, incluir_licoes=False
                )
                licoes_par = buscar_estudos_trade_b2(
                    f"{simbolo} {lado_local}", limite=5, incluir_licoes=True, somente_licoes=True
                )
                # M2: pós-filtro por par+lado ESTRUTURADO (campos do E5); arquivos
                # antigos sem os campos casam pelo tópico. Busca 5 para o filtro
                # não esvaziar o slot de 2 quando as primeiras por palavras são
                # de outro par/lado; o [:2] mantém "até 2 lições" no prompt.
                licoes_par = _licoes_do_par_lado(licoes_par, simbolo, lado_local)[:2]
                estrategia = f"Estratégia acumulada: seguir tendência, usar alavancagem de {LEVERAGE}x e evitar giro excessivo."
                if estudos:
                    estrategia = "\n".join(
                        f"- {e.get('topico','')}: {_recortar_em_frases(e.get('resumo',''), 280)}" for e in estudos
                    )
                linha_licoes_par = ""
                if licoes_par:
                    linha_licoes_par = (
                        "Lições dos últimos trades neste par/lado: "
                        + "; ".join(
                            f"{e.get('topico','')}: {_recortar_em_frases(e.get('resumo',''), 280)}"
                            for e in licoes_par
                        ) + "\n"
                    )
                linha_aprendizado = _aprendizado_moeda_linha(simbolo)
                if linha_aprendizado:
                    linha_aprendizado += "\n"
                licoes_txt = resumo_licoes_para_prompt()
                dados_mercado = buscar_dados_mercado_diretos(simbolo)
                # AL1 §3.4: quando o símbolo foi escolhido por cruzamento
                # confirmado, o LLM recebe o contexto do evento.
                linha_cruzamento = _cruzamento_linha_prompt(simbolo, sinal)
                # GRUPO DECIDE: noticias/boatos vivos relevantes entram como
                # evidencias consultivas (sem B2 e sem filtro por probabilidade).
                sent_lev = _seguro(_grupo_sentimento_levantar, simbolo) or {}
                linha_sentimento = sent_lev.get("linha_prompt") or ""
                # SENTIMENTO: delta permanece zero; noticias/boatos entram
                # somente como contexto. Os filtros locais já rodaram com o
                # score técnico puro, sem alterar elegibilidade, veto, ranking
                # ou a consulta obrigatoria à Muse.
                try:
                    delta_sentimento = int(sent_lev.get("delta") or 0)
                except Exception:
                    delta_sentimento = 0
                delta_sentimento = max(-1, min(1, delta_sentimento))
                score_ajustado = max(-4, min(4, sinal["score"] + delta_sentimento))
                score_txt = f"score {sinal['score']:+d} de 4"
                if score_ajustado != sinal["score"]:
                    score_txt = (f"score {score_ajustado:+d} de 4 "
                                 f"(técnico {sinal['score']:+d}, sentimento {delta_sentimento:+d})")
                    log(f"[Sentimento] {simbolo}: score técnico {sinal['score']:+d} "
                        f"-> {score_ajustado:+d} ({sent_lev.get('motivo') or 'sem motivo'}).")
                dist_txt = f"{sel['limiar_dist']:+.2f}%" if sel.get("limiar_dist") is not None else "n/d"
                cruz_txt = sel.get("limiar_cruz") if sel.get("limiar_cruz") is not None else "n/d"
                atr_txt = f"{sel.get('limiar_atr')}%" if sel.get("limiar_atr") is not None else "n/d"
                vol_txt = f"x{sel.get('limiar_vol')}" if sel.get("limiar_vol") is not None else "n/d"
                lim_txt = (f"limiar {lado_local} {sel.get('limiar')} neste ciclo (base {sel.get('limiar_base')}, "
                           f"{sel.get('limiar_motivo')}); dist. EMA200 {dist_txt} | {cruz_txt} cruz./24h | "
                           f"ATR {atr_txt} | vol {vol_txt}")
                # P1: custo de funding por hora contra o lado, em %/h, USDT/h e R/h
                # (visibilidade p/ o analista; o veto de entrada ja existe em _vetos_sinal).
                linha_funding = _funding_linha_prompt(simbolo, lado_local, sinal, saldo_usdt, sl_pct)
                prompt = f"""Você é o Zeus Trader operando com alavancagem controlada na Binance Futures Demo.
Objetivo: lucro LÍQUIDO consistente (descontando taxas, funding e perdas), sem giro desnecessário.
O Zeus opera nas duas direções (LONG=BUY e SHORT=SELL). O sinal técnico local avalia {_nome_direcao(lado_local)} / {lado_local} ({score_txt}; {lim_txt}): RSI15m={sinal['rsi']}, ATR15m={sinal['atr_pct']}%, momentum 2h={sinal['mom_2h_pct']}%, tendência 1h={sinal['tendencia_1h']}, funding={sinal.get('funding_pct')}%{linha_funding}.
Plano: stop {sl_pct:.2f}%, alvo {tp_alvo:.2f}% (RR 1:{ALVO_RR:g}), custo total estimado (taxas+funding) ~{custo_rt:.2f}%.
Confirme {lado_local} SOMENTE se o contexto abaixo reforça a entrada; caso contrário responda WAIT. Não proponha o lado oposto.
Dados diretos de mercado: {dados_mercado}
{linha_rank}{linha_cruzamento}{linha_vigia}{linha_sentimento}Leque atual: {' + '.join(_leque_pares_cache())} (as 2 melhores moedas do mercado, sem âncora fixa; proponha trocar QUALQUER vaga se houver notícia/boato/evento forte que justifique, com motivo).\nLeitura de outros ativos: {watchlist_txt}\n
Conhecimento acumulado em estudo_trade/: {estrategia}
{linha_licoes_par}{linha_aprendizado}Histórico de acertos e erros próprios: {licoes_txt or 'Ainda sem histórico suficiente; seja cauteloso.'}
Preço atual do {simbolo}: {preco} | Saldo Demo: {saldo_usdt:.2f} USDT | Alavancagem máxima: {int(BINANCE_MAX_LEVERAGE)}x
Responda APENAS um JSON válido com: {{"acao": "{lado_local}"|"WAIT", "motivo": "texto curto em português", "vaga": {{"par": "XXXUSDT", "motivo": "..."}} ou null}}"""
                if _ponte_trade_ativa():
                    # PONTE DE TRADE (E1): a Muse confirma junto com a
                    # Analisa. O job leva o prompt verbatim + snapshot
                    # estruturado; o ciclo devolve WAIT e a entrada
                    # executa quando o veredito chega (poll 1x/20 s),
                    # com revalidacao obrigatoria. Sem job (ponte
                    # indisponivel/fila cheia), a entrada e pulada
                    # (fail-closed) — o fallback MODO_APRENDIZADO nao
                    # existe mais com a ponte ativa (ESPEC §8). Este
                    # ramo SEMPRE retorna (WAIT), entao o bloco
                    # sincrono abaixo so roda com a ponte desligada.
                    _dados_entrada = _entrada_dados_job(
                        simbolo, lado_local, sinal, sel, score_ajustado,
                        sl_pct, tp_alvo, custo_rt, preco, saldo_usdt,
                        capital_disp, abertas, linha_rank, linha_cruzamento,
                        linha_vigia, vigia_opiniao, linha_sentimento,
                        sent_lev, watchlist_txt, estrategia,
                        linha_licoes_par, linha_aprendizado, licoes_txt,
                        dados_mercado)
                    _chave_entrada = "entrada:%s:%s:score%+d:limiar%s" % (
                        simbolo, lado_local, sinal["score"], sel.get("limiar"))
                    _esc = _seguro(_ponte_trade_escrever, "entrada",
                                   "entrada %s %s score%+d limiar%s" % (
                                       simbolo, lado_local, sinal["score"],
                                       sel.get("limiar")),
                                   _chave_entrada, prompt, _dados_entrada)
                    if _esc and _esc.get("ok"):
                        decisao = {"acao": "WAIT",
                                   "motivo": "Aguardando veredito da Muse (job %s) — entrada %s %s."
                                             % (_esc.get("job_id"), simbolo, lado_local),
                                   "tamanho": 0, "simbolo": simbolo}
                        _anotar_decisao(decisao, av)
                        log_acao["decisao"] = decisao
                        _registrar_wait(log_acao, decisao["motivo"], preco)
                        return _concluir_ciclo(decisao, av)
                    decisao = {"acao": "WAIT",
                               "motivo": "Ponte de trade indisponível (%s); entrada %s %s pulada (fail-closed)."
                                         % ((_esc or {}).get("erro") or "sem detalhe", simbolo, lado_local),
                               "tamanho": 0, "simbolo": simbolo}
                    _anotar_decisao(decisao, av)
                    log_acao["decisao"] = decisao
                    _registrar_wait(log_acao, decisao["motivo"], preco)
                    return _concluir_ciclo(decisao, av)
                resp = chamar_ia(prompt, dados_mercado, json_mode=True)
                dec_llm = extrair_json(resp) or {}
                _pv = dec_llm.get("vaga") or dec_llm.get("segunda_vaga") or {}
                if isinstance(_pv, dict) and _pv.get("par") and _pv.get("motivo"):
                    prop_vaga = {"par": str(_pv.get("par")).strip().upper(),
                                 "motivo": str(_pv.get("motivo") or "")[:160]}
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
                    _seguro(_veto_registrar, simbolo, lado_local, preco, str(dec_llm.get("motivo", "sem motivo")), sinal)
                    _vale, _taxa_llm, _n_llm = _seguro(_llm_veto_vale) or (True, None, 0)
                    if not _vale:
                        # a auditoria mostra que o veto dele erra mais do que acerta: o sinal local decide
                        acao = lado_local
                        decisao = {
                            "acao": acao,
                            "motivo": (f"[{sinal['score']:+d}] LLM vetou, mas a auditoria dos vetos ({_taxa_llm * 100:.0f}% de acerto em "
                                       f"{_n_llm}) mostra que ele erra mais do que acerta; seguindo o sinal local."),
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
    lim_entrada = sel if not TESTE_AUTO_DEMO else None  # limiar dinâmico do candidato escolhido (LD1/LD4)
    _anotar_decisao(decisao, av)
    log_acao["decisao"] = decisao

    if acao in ("BUY", "SELL"):
        decisao = _trade_executar_entrada_aprovada({
            "simbolo": simbolo, "acao": acao,
            "sel": sel if not TESTE_AUTO_DEMO else None,
            "sinal": sinal, "decisao": decisao,
            "saldo_usdt": saldo_usdt, "abertas": abertas,
            "capital_disp": capital_disp, "preco": preco,
            "stop_pct": stop_pct, "tp_pct": tp_pct,
            "sent_lev": sent_lev if not TESTE_AUTO_DEMO else {},
            "vigia_opiniao": vigia_opiniao, "prop_vaga": prop_vaga,
            "log_acao": log_acao, "av": av, "res_detalhado": res_detalhado,
            "operar_multi": operar_multi, "pos_atual": pos_atual,
            "estado": estado, "lim_entrada": lim_entrada,
            "ponte_info": None})

    else:
        decisao["tamanho"] = 0
        _seguro(_grupo_registrar_nao_entrada, simbolo,
                (locals().get("sinal") or {}).get("score"),
                (locals().get("sel") or {}).get("limiar"),
                decisao.get("motivo", ""), "llm_ou_ordem")
        _registrar_wait(log_acao, decisao.get("motivo", ""), preco)

    return _concluir_ciclo(decisao, av)


def enviar_telegram(msg, chat_id=None, reply_markup=None):
    destino = str(chat_id or TG_CHAT_ID).strip()
    if not TG_TOKEN or not destino:
        return False
    try:
        _payload = {"chat_id": destino, "text": msg[:4000]}
        if reply_markup is not None:
            _payload["reply_markup"] = reply_markup
        r = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json=_payload,
            timeout=(4, 8),
        )
        return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


def montar_relatorio_de_hora_em_hora():
    """Resumo horario CURTO (P0.5, ordem do Danilo 10/12 09:38): EXATAMENTE 6 campos — o que
    ganhou, o que perdeu, a decisao do grupo, a moeda, o saldo e o valor perdido (liquido 24h).
    Nada mais vai para o Telegram por trade: as execucoes sao relatadas a CEO pela ponte
    (evento_trade, P0.4) e ficam no log local. A idade da ultima analise ao vivo (P5) vai
    dobrada na linha da decisao, porque as 2 linhas de heartbeat nao cabem nos 6 campos.
    "Valor perdido" = resultado liquido realizado em 24h (ganhos + perdas + taxas/funding),
    com sinal: negativo e o valor perdido; positivo, nada perdido (dia no verde)."""
    _restaurar_contadores()
    _seguro(_resumo_monitor_24h_escrever)  # mantem o efeito colateral (resumo 24h no B2); o texto nao vai no resumo curto
    _seguro(_leque_garantir_e_resumir)  # mantem a manutencao do leque (cria a chave se faltar); o texto nao vai no resumo curto
    _seguro(_meta_dia_garantir)  # meta/recuperacao do dia (virada grava memoria/meta_dia.json); texto nao vai no resumo
    res = consultar_resultados_binance()
    if res:
        ganho = float(res.get("ganhos_realizados") or 0.0)
        perda = float(res.get("perdas_realizadas") or 0.0)
        taxas = float(res.get("taxas_e_funding") or 0.0)
        liquido = ganho + perda + taxas
        saldo_txt = "%.2f USDT" % float(res.get("saldo") or 0.0)
        nums_txt = ("🟢 Ganhou (24h): +%.2f USDT\n"
                    "🔴 Perdeu (24h): %.2f USDT\n" % (ganho, perda))
        liq_txt = ("💸 Valor perdido (líquido 24h): %+.2f USDT%s"
                   % (liquido, " (nada perdido — dia no verde)" if liquido >= 0 else ""))
    else:
        saldo_txt = "indisponível (falha ao ler a Binance)"
        nums_txt = "🟢 Ganhou (24h): —\n🔴 Perdeu (24h): —\n"
        liq_txt = "💸 Valor perdido (líquido 24h): —"
    try:
        _ab = _posicoes_abertas()
        moedas = sorted({p.get("simbolo") for p in (_ab or []) if p.get("simbolo")}) if _ab else []
    except Exception:
        moedas = []
    if not moedas:
        moedas = [(_ultimo_sinal_info or {}).get("simbolo") or BINANCE_SYMBOL]
    if _ultimo_sinal_info:
        _dec = _ultimo_sinal_info.get("resumo", "") or "sem decisão"
        _mot = _ultimo_sinal_info.get("motivo", "")
        decisao_txt = _dec + (" — " + _mot if _mot else "")
    else:
        decisao_txt = "sem decisão registrada nesta sessão"
    decisao_txt += " (%s)" % _antecipacao_heartbeat_linhas()
    return (
        "⏰ RESUMO HORÁRIO — ZEUS TRADER (DEMO)\n\n"
        + nums_txt
        + "🧭 Decisão do grupo: %s\n" % decisao_txt
        + "🪙 Moeda: %s\n" % ", ".join(moedas)
        + "💰 Saldo: %s\n" % saldo_txt
        + liq_txt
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


def enviar_telegram_longo(msg, chat_id=None, reply_markup=None):
    """Envia texto grande em blocos de até 3800 caracteres (quebrando em linhas). Cada bloco tem 2 tentativas.
    Retorna True SÓ se o Telegram aceitou todos os blocos. ``reply_markup``
    (teclado inline, ex.: sim/não da proposta) vai só no ÚLTIMO bloco."""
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
    for _i, bloco in enumerate(blocos):
        _teclado = reply_markup if _i == len(blocos) - 1 else None
        if not (enviar_telegram(bloco, destino, reply_markup=_teclado) or (time.sleep(2) or enviar_telegram(bloco, destino, reply_markup=_teclado))):
            log("[Telegram] Falha ao enviar um bloco da mensagem.")
            return False
    return True


# ================= VOZ NO TELEGRAM (transcricao Whisper + resposta falada) ===
# O app (app.py, transcrever_audio) transcreve com o Whisper da Groq por
# HTTP puro (requests, sem SDK): POST em
# https://api.groq.com/openai/v1/audio/transcriptions, modelo
# whisper-large-v3-turbo, language=pt. O bot NAO importa o app.py: o app
# e um programa Streamlit (importa-lo executaria a interface e exigiria
# st.secrets); em vez disso o bot replica a mesma chamada HTTP, com os
# mesmos parametros, usando o requests que o bot ja importa e a
# GROQ_API_KEY do ambiente do bot-hosting. O TTS segue o mesmo padrao do
# app (edge_tts, voz pt-BR-AntonioNeural), mas com importacao preguicosa:
# se o edge-tts nao estiver instalado no host do bot, a resposta sai so
# em texto e o loop do bot nunca quebra por causa da voz.

def _tg_baixar_arquivo(file_id, timeout_dl=60):
    """Baixa QUALQUER arquivo do Telegram (getFile + download).

    Voz ou foto: o Telegram devolve o caminho e o arquivo baixa do
    mesmo jeito. Devolve (bytes, mime) ou (None, erro_em_pt-BR).
    Nunca levanta. Limite do Bot API para download: 20 MB.
    """
    if not TG_TOKEN or not file_id:
        return None, "Token do Telegram ou file_id ausente."
    try:
        r = requests.get(
            "https://api.telegram.org/bot%s/getFile" % TG_TOKEN,
            params={"file_id": file_id},
            timeout=(4, 8),
        )
        if r.status_code != 200:
            return None, "getFile falhou (%s)." % r.status_code
        caminho = ((r.json() or {}).get("result") or {}).get("file_path") or ""
        if not caminho:
            return None, "Telegram nao devolveu o caminho do arquivo."
        r2 = requests.get(
            "https://api.telegram.org/file/bot%s/%s" % (TG_TOKEN, caminho),
            timeout=(4, timeout_dl),
        )
        if r2.status_code != 200 or not r2.content:
            return None, "Download falhou (%s)." % r2.status_code
        _c = caminho.lower()
        if _c.endswith(".ogg"):
            mime = "audio/ogg"
        elif _c.endswith((".jpg", ".jpeg")):
            mime = "image/jpeg"
        elif _c.endswith(".png"):
            mime = "image/png"
        elif _c.endswith(".webp"):
            mime = "image/webp"
        elif _c.endswith(".mp3"):
            mime = "audio/mpeg"
        else:
            mime = "application/octet-stream"
        return r2.content, mime
    except Exception as e:
        return None, "Erro ao baixar o arquivo: %s" % e


def _tg_voz_baixar(file_id):
    """Baixa um arquivo de voz do Telegram (getFile + download).

    Devolve (bytes, mime) ou (None, erro_em_pt-BR). Nunca levanta.
    """
    dados, mime_ou_erro = _tg_baixar_arquivo(file_id, timeout_dl=60)
    if dados is None:
        return None, (mime_ou_erro
                       .replace("Download falhou",
                                "Download do audio falhou")
                       .replace("Erro ao baixar o arquivo",
                                "Erro ao baixar o audio"))
    return dados, mime_ou_erro


def _tg_transcrever_audio(audio_bytes, mime="audio/ogg"):
    """Transcreve audio com o Whisper da Groq (mesma chamada do app.py).

    Devolve (texto, erro): texto vazio + erro vazio significa audio sem
    fala aproveitavel (curto demais ou so ruido/legenda). Nunca levanta.
    """
    chave = (GROQ_KEY or os.getenv("GROQ_API_KEY", "") or "").strip()
    if not chave:
        return "", "GROQ_API_KEY ausente (necessaria para o reconhecimento Whisper)."
    if not audio_bytes:
        return "", "Audio vazio."
    base = (mime or "audio/ogg").split(";")[0]
    ext = "wav" if "wav" in base else "mp4" if "mp4" in base else "ogg" if "ogg" in base else "webm"
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": "Bearer %s" % chave},
            files={"file": ("audio.%s" % ext, audio_bytes, base)},
            data={"model": ZEUS_VOZ_MODELO_WHISPER, "language": "pt",
                  "temperature": "0",
                  "prompt": "Conversa em português do Brasil com o assistente Zeus."},
            timeout=60,
        )
        if r.status_code != 200:
            return "", "Transcricao falhou (%s): %s" % (r.status_code, r.text[:120])
        texto = (r.json().get("text", "") or "").strip()
        if len(texto) < 2 or "legendas pela comunidade" in texto.lower():
            return "", ""
        return texto, ""
    except Exception as e:
        return "", "Erro na transcricao: %s" % e


def _tg_transcrever_audio_meta(audio_bytes, mime="audio/ogg", prompt=None):
    """(texto, erro, meta): meta traz no_speech_prob / avg_logprob
    dos segmentos quando a Groq devolver (campos OpenAI-compativeis;
    se nao vierem, meta = {} e as heuristicas assumem)."""
    chave = (GROQ_KEY or os.getenv("GROQ_API_KEY", "") or "").strip()
    if not chave:
        return "", "GROQ_API_KEY ausente (necessaria para o reconhecimento Whisper).", {}
    if not audio_bytes:
        return "", "Audio vazio.", {}
    base = (mime or "audio/ogg").split(";")[0]
    ext = "wav" if "wav" in base else ("mp4" if "mp4" in base else
          "ogg" if "ogg" in base else "webm")
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": "Bearer %s" % chave},
            files={"file": ("audio.%s" % ext, audio_bytes, base)},
            data={"model": ZEUS_VOZ_MODELO_WHISPER, "language": "pt",
                  "temperature": "0",
                  "prompt": prompt or "Conversa em português do Brasil com o assistente Zeus.",
                  "response_format": "verbose_json",
                  "timestamp_granularities[]": "segment"},
            timeout=60,
        )
    except Exception as e:
        return "", "Erro na transcricao: %s" % e, {}
    if r.status_code != 200:
        return "", "Transcricao falhou (%s): %s" % (r.status_code, r.text[:120]), {}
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


def _tg_voz_limpar_para_fala(texto):
    """Limpa markdown/codigo para a fala (mesma ideia do app.py)."""
    texto = re.sub(r"```.*?```", " (codigo omitido) ", texto or "", flags=re.S)
    texto = re.sub(r"[*#`_>~|]", "", texto).strip()
    return re.sub(r"\s+", " ", texto).strip()


def _tg_voz_dividir_em_frases(texto, max_chars=600):
    """Divide o texto limpo em pedacos de ate max_chars, de preferencia
    no fim de frase (mesma ideia do app.py). Pedaco nenhum e descartado.
    """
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


def _tg_voz_sintetizar_pedaco(pedaco, voz=None, rate="+0%", volume="+0%", pitch="+0Hz", timeout=20):
    """Um pedaço JÁ LIMPO -> MP3 (ou None). Mesma lógica do
    _sintetizar_pedaco interno de _tg_voz_sintetizar, com voz e
    prosódia por parâmetros. Nunca levanta."""
    try:
        import asyncio
        import edge_tts
    except Exception:
        return None

    async def _synth():
        partes = []
        async for c in edge_tts.Communicate(
                pedaco, voz or ZEUS_VOZ_EDGE, rate=rate, volume=volume,
                pitch=pitch).stream():
            if c.get("type") == "audio":
                partes.append(c["data"])
        return b"".join(partes)
    try:
        return asyncio.run(asyncio.wait_for(_synth(), timeout=timeout)) or None
    except Exception:
        return None


def _tg_voz_sintetizar(texto):
    """Sintetiza a resposta com Edge TTS (voz Antonio, igual a do app).

    Devolve os bytes MP3 (pedacos concatenados) ou None quando o TTS
    nao esta disponivel/falhou. Importacao preguicosa: se o edge-tts nao
    estiver instalado no host do bot, devolve None sem levantar. Um
    pedaco que falha nao derruba os outros.
    """
    texto = _tg_voz_limpar_para_fala(texto)
    if not texto:
        return None
    try:
        import asyncio
        import edge_tts
    except Exception as e:
        log("[Voz] Edge TTS indisponivel neste host: %s" % e)
        return None

    audios = []
    for pedaco in _tg_voz_dividir_em_frases(texto):
        mp3 = _tg_voz_sintetizar_pedaco(pedaco)
        if mp3:
            audios.append(mp3)
    if not audios:
        log("[Voz] Edge TTS nao gerou audio para a resposta.")
        return None
    return b"".join(audios)


def _tg_voz_sintetizar_bravo(texto_limpo, voz_brava, bravo):
    """Texto JÁ LIMPO (o resumo de _tg_voz_resumo_para_fala) -> MP3
    na voz brava, com prosódia por PARÂMETROS por pedaço (nunca
    SSML como texto — ver o cabeçalho do C8). Se a síntese com
    prosódia voltar None num pedaço, tenta o texto puro NA VOZ
    BRAVA com prosódia neutra. Devolve bytes ou None."""
    if _avatar_conversa is None:
        return None
    pros = _avatar_conversa.prosodia_brava(bravo)
    audios = []
    for pedaco in _tg_voz_dividir_em_frases(texto_limpo):
        mp3 = None
        if pros:
            mp3 = _tg_voz_sintetizar_pedaco(
                pedaco, voz=voz_brava, rate=pros["rate"],
                volume=pros["volume"], pitch=pros["pitch"])
        if mp3 is None:
            mp3 = _tg_voz_sintetizar_pedaco(pedaco, voz=voz_brava)
        if mp3:
            audios.append(mp3)
    return b"".join(audios) or None


def _tg_enviar_audio(mp3_bytes, chat_id):
    """Envia a resposta falada como audio do Telegram (sendAudio, MP3).

    Devolve True quando o Telegram aceitou. Nunca levanta.
    """
    destino = str(chat_id or TG_CHAT_ID).strip()
    if not TG_TOKEN or not destino or not mp3_bytes:
        return False
    try:
        r = requests.post(
            "https://api.telegram.org/bot%s/sendAudio" % TG_TOKEN,
            data={"chat_id": destino},
            files={"audio": ("zeus.mp3", mp3_bytes, "audio/mpeg")},
            timeout=(4, 30),
        )
        return r.status_code == 200 and bool((r.json() or {}).get("ok"))
    except Exception as e:
        log("[Voz] Falha ao enviar audio: %s" % e)
        return False

def _tg_enviar_midia(midia_bytes, mime, chat_id):
    """Envia imagem/video gerado pelo cerebro (sendPhoto/sendVideo).

    ``mime``: "image/png" | "image/jpeg" | "video/mp4" (outros: tenta
    como documento). Devolve True quando o Telegram aceitou. Nunca
    levanta. O bot NAO tinha sendPhoto/sendVideo (zero ocorrencias na
    base d6ee750) -- este helper fecha esse gap para as skills de midia.
    """
    destino = str(chat_id or TG_CHAT_ID).strip()
    if not TG_TOKEN or not destino or not midia_bytes:
        return False
    mime = (mime or "").lower()
    if mime.startswith("image/"):
        metodo, campo, nome = "sendPhoto", "photo", "zeus.png"
    elif mime.startswith("video/"):
        metodo, campo, nome = "sendVideo", "video", "zeus.mp4"
    else:
        metodo, campo, nome = "sendDocument", "document", "zeus.bin"
    try:
        r = requests.post(
            "https://api.telegram.org/bot%s/%s" % (TG_TOKEN, metodo),
            data={"chat_id": destino},
            files={campo: (nome, midia_bytes, mime or "application/octet-stream")},
            timeout=(4, 120),
        )
        return r.status_code == 200 and bool((r.json() or {}).get("ok"))
    except Exception as e:
        log("[Cerebro] Falha ao enviar midia: %s" % e)
        return False


def _tg_voz_resumo_para_fala(texto):
    """Texto que vai para a voz: a mensagem inteira, ou o resumo falado.

    Mensagem curta (ate ZEUS_VOZ_MAX_CHARS): fala tudo, como antes.
    Mensagem longa: fala o COMECO da mensagem limpa, ate
    ZEUS_VOZ_RESUMO_CHARS caracteres, cortado no ultimo fim de frase
    (ou no ultimo espaco) dentro da janela. O dado mais importante
    destas mensagens esta no topo (saldo/resultado no relatorio
    horario, titulo na proposta, tema no candidato, primeira linha do
    briefing); falar o texto inteiro geraria audios de varios minutos
    e atrasaria o loop do bot. Nunca levanta.
    """
    try:
        limpo = _tg_voz_limpar_para_fala(texto)
        if len(limpo) <= ZEUS_VOZ_MAX_CHARS:
            return limpo
        janela = limpo[:ZEUS_VOZ_RESUMO_CHARS]
        corte = max(janela.rfind("."), janela.rfind("!"), janela.rfind("?"),
                    janela.rfind("\u2026"))
        if corte < 200:
            corte = janela.rfind(" ")
        if corte >= 200:
            return janela[:corte + 1].strip() if janela[corte] != " " else janela[:corte].strip()
        return janela.strip()
    except Exception:
        return ""


def _tg_falar(texto, chat_id):
    """Envia SO o audio (sendAudio) de um texto ja enviado em texto.

    Melhor esforco, igual ao comportamento da PR #52: desligado por
    ZEUS_RESPOSTA_VOZ=0, TTS com importacao preguicosa (sem edge-tts
    no host, so o texto chega) e falha silenciosa — nunca levanta e
    nunca derruba o loop. Devolve True quando o Telegram aceitou o
    audio. Mensagem longa vira resumo falado (_tg_voz_resumo_para_fala).
    """
    # C8b: o nivel bravo EFETIVO do turno (calculado no topo de
    # _assistente_responder_interno) e consumido aqui — lido e
    # zerado ANTES do cheque de ZEUS_RESPOSTA_VOZ, para um bravo
    # velho nunca vazar para o proximo alerta/relatorio (que
    # tambem passa por _tg_falar).
    _bravo = globals().get("_ZEUS_BRAVO_TURNO", 0) or 0
    globals()["_ZEUS_BRAVO_TURNO"] = 0
    if not ZEUS_RESPOSTA_VOZ:
        return False
    try:
        falado = _tg_voz_resumo_para_fala(texto)
        if not falado:
            return False
        if _bravo >= 1 and _avatar_conversa is not None:
            # A voz brava do bot e o Antonio + prosodia por
            # parametros: o bot nao tem catalogo de vozes (so a
            # constante ZEUS_VOZ_EDGE), entao escolher_voz_brava
            # com o dicionario de 1 entrada devolve o Antonio.
            # A regra por catalogo vale no app (C8a).
            _voz_brava, _ = _avatar_conversa.escolher_voz_brava(
                {"Antonio (pt-BR ♂)": ZEUS_VOZ_EDGE}, ZEUS_VOZ_EDGE)
            mp3 = _tg_voz_sintetizar_bravo(falado, _voz_brava, _bravo)
            if mp3 is None:
                mp3 = _tg_voz_sintetizar(falado)  # voz normal, como hoje
        else:
            mp3 = _tg_voz_sintetizar(falado)
        if not mp3:
            return False
        return bool(_tg_enviar_audio(mp3, chat_id))
    except Exception as e:
        log("[Voz] Falha ao falar (texto ja enviado): %s" % e)
        return False


_RE_IMG_MARKDOWN = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")


def _tg_extrair_imagens_markdown(texto):
    """Separa imagens markdown de um texto.

    Devolve (texto_limpo, [(alt, url), ...]): cada ``![alt](url)``
    e removida do texto e listada para envio como foto de verdade.
    O Telegram nao renderiza imagem markdown — sem isto, o usuario
    receberia um link como se fosse a foto. Nunca levanta."""
    try:
        _imgs = []

        def _cortar(m):
            _imgs.append((m.group(1) or "", m.group(2) or ""))
            return ""

        _limpo = _RE_IMG_MARKDOWN.sub(_cortar, str(texto or ""))
        return _limpo, _imgs
    except Exception:
        return str(texto or ""), []


def _tg_extrair_link_solto(texto):
    """Devolve a URL quando o texto e essencialmente so um link solto.

    Aceita um prefixo curto ("aqui esta:", "segue:", "veja:") e nada
    mais. Mais de uma URL, ou texto junto, volta None (a lista de
    fontes verificadas continua link). Caso vivo 22:12 (item 6): a LLM
    respondeu com o link nu em vez da imagem. Nunca levanta."""
    try:
        _t = (texto or "").strip()
        _t = re.sub(r"^(aqui esta|segue|veja|confere)\s*:?\s*", "", _t,
                    flags=re.I)
        _urls = re.findall(r"https?://\S+", _t)
        if len(_urls) != 1:
            return None
        _resto = re.sub(r"https?://\S+", "", _t).strip(" .:,!?\n")
        if _resto:
            return None
        return _urls[0]
    except Exception:
        return None


def _tg_baixar_imagem_url(url):
    """Baixa uma imagem de URL para envio como foto.

    Devolve (bytes, mime) ou (None, erro). So PNG/JPEG por magic
    bytes, ate 50 MB (limite do protocolo da ponte). Nunca levanta."""
    try:
        if not isinstance(url, str) or not url.startswith("http"):
            return None, "url invalida"
        _r = requests.get(url, timeout=(5, 30), stream=True)
        if _r.status_code != 200:
            return None, "http %s" % _r.status_code
        _total = 0
        _partes = []
        for _chunk in _r.iter_content(chunk_size=65536):
            if not _chunk:
                continue
            _total += len(_chunk)
            if _total > 50 * 1024 * 1024:
                return None, "imagem acima de 50 MB"
            _partes.append(_chunk)
        _dados = b"".join(_partes)
        if _dados[:4] == b"\x89PNG":
            return _dados, "image/png"
        if _dados[:3] == b"\xff\xd8\xff":
            return _dados, "image/jpeg"
        return None, "o link nao trouxe uma foto (PNG/JPEG)"
    except Exception as exc:
        return None, str(exc)[:120]


def _tg_enviar_com_voz(msg, chat_id=None, reply_markup=None):
    """CAMINHO UNICO de envio de mensagem ao Telegram: texto + voz.

    O texto vai por enviar_telegram_longo (texto curto sai num bloco
    so; texto longo e dividido em blocos de ate 3800 caracteres e o
    teclado inline, quando ha, vai so no ULTIMO bloco, como antes).
    Depois, se o texto foi aceito, tenta a voz com _tg_falar: mensagem
    curta e falada inteira; mensagem longa fala o resumo do comeco
    (ver _tg_voz_resumo_para_fala). A voz e melhor esforco e NUNCA
    muda o retorno: devolve True SÓ se o Telegram aceitou o texto
    (mesma semantica de enviar_telegram_longo), para os chamadores
    que reenviam ou mantem o lote quando o envio falha continuarem
    funcionando. Nunca levanta.
    """
    # Guarda de imagem markdown (2026-12-09): a LLM as vezes responde
    # a um pedido de imagem com `![alt](url)` em vez de gerar a foto.
    # O Telegram nao renderiza isso — o usuario receberia um link como
    # se fosse a imagem. Aqui cada link vira foto de verdade (download
    # + validacao + sendPhoto, antes do texto, como no fluxo de midia);
    # se o download/validacao/envio falhar, a sintaxe some do texto e
    # uma linha honesta avisa. A voz fala o texto LIMPO (sem a URL).
    _msg_enviar = msg
    try:
        _msg_limpo, _imgs_md = _tg_extrair_imagens_markdown(msg)
        _fotos_enviadas = 0
        _img_falhou = False
        for _alt_md, _url_md in _imgs_md:
            _b_md, _mime_md = _tg_baixar_imagem_url(_url_md)
            if _b_md and _tg_enviar_midia(_b_md, _mime_md, chat_id):
                _fotos_enviadas += 1
                continue
            _img_falhou = True
        if _imgs_md and not _msg_limpo.strip() and _fotos_enviadas:
            _msg_limpo = "🖼️ Pronto — enviei a imagem acima."
        # Link solto (item 6, caso vivo 22:12): quando a resposta e
        # essencialmente so um link e o link traz uma foto valida
        # (PNG/JPEG), a foto vai como foto de verdade. Se nao for
        # imagem (ou o download falhar), o texto passa intacto — a
        # lista de fontes continua link.
        if not _imgs_md:
            _url_solto = _tg_extrair_link_solto(_msg_limpo)
            if _url_solto:
                _b_solto, _mime_solto = _tg_baixar_imagem_url(_url_solto)
                if _b_solto and _tg_enviar_midia(_b_solto, _mime_solto,
                                                 chat_id):
                    _msg_limpo = "🖼️ Pronto — enviei a imagem acima."
        if _img_falhou:
            _msg_limpo = (_msg_limpo.rstrip()
                          + "\n\n⚠️ Não consegui entregar a imagem do "
                            "link — o endereço não trouxe uma foto válida.")
        _msg_enviar = _msg_limpo
    except Exception as _e_guarda:
        try:
            log("[Telegram] Guarda de imagem markdown falhou: %s" % _e_guarda)
        except Exception:
            pass
        _msg_enviar = msg
    try:
        ok = enviar_telegram_longo(_msg_enviar, chat_id=chat_id, reply_markup=reply_markup)
    except Exception as e:
        log("[Telegram] Falha ao enviar mensagem: %s" % e)
        return False
    if ok:
        _tg_falar(_msg_enviar, chat_id)
    return bool(ok)


def _tg_responder_com_voz(texto, chat_id):
    """Resposta de chat: texto + voz (atalho para _tg_enviar_com_voz).

    Mantido com o mesmo nome da PR #52 para nao mexer nos chamadores
    (tratar_update). Diferenca em relacao a PR #52: resposta longa
    nao e mais cortada em 4000 caracteres — e dividida em blocos
    (enviar_telegram_longo) — e a voz fala o resumo do comeco em vez
    de pular. Nunca levanta.
    """
    return _tg_enviar_com_voz(texto, chat_id=chat_id)


def _tg_tratar_voz(msg, chat_id):
    """Trata uma mensagem de voz: baixa, transcreve e devolve o texto.

    Devolve o texto transcrito, pronto para entrar no pipeline normal
    de chat (tratar_update) exatamente como se tivesse sido digitado.
    Devolve None quando ja respondeu ao usuario (audio longo demais,
    download ou transcricao falhou): nesse caso o chamador nao continua
    o fluxo. A falha de transcricao responde honestamente, sem inventar
    o que foi dito. Nunca levanta.
    """
    voz = msg.get("voice") or {}
    file_id = voz.get("file_id") or ""
    duracao = int(voz.get("duration") or 0)
    tamanho = int(voz.get("file_size") or 0)
    if duracao > ZEUS_VOZ_MAX_SEG:
        _tg_enviar_com_voz(
            "🎙️ Áudio muito longo — manda até %d segundos, por favor."
            % ZEUS_VOZ_MAX_SEG,
            chat_id=chat_id)
        return None
    if tamanho and tamanho > ZEUS_VOZ_MAX_MB * 1024 * 1024:
        _tg_enviar_com_voz("🎙️ Áudio muito grande — manda um áudio mais curto, por favor.",
                        chat_id=chat_id)
        return None
    audio_bytes, mime_ou_erro = _tg_voz_baixar(file_id)
    if audio_bytes is None:
        log("[Voz] Download falhou: %s" % mime_ou_erro)
        _tg_enviar_com_voz("🎙️ Não consegui baixar o áudio. Tenta mandar de novo?",
                        chat_id=chat_id)
        return None
    if _voz_filtros:
        _q = _voz_filtros.transcrever_com_qualidade(
            audio_bytes, mime_ou_erro,
            transcrever=_tg_transcrever_audio_meta, contexto=None)
        texto, erro = (_q["texto"], "") if _q["ok"] else ("", _q["mensagem"] or _q["motivo"])
    else:
        texto, erro = _tg_transcrever_audio(audio_bytes, mime_ou_erro)
    if erro:
        log("[Voz] Transcricao falhou: %s" % erro)
    if not texto:
        _tg_enviar_com_voz(
            "🎙️ Não consegui entender o áudio — pode repetir? "
            "Se preferir, digita a mensagem.",
            chat_id=chat_id)
        return None
    log("[Voz] Transcrito (%ds): %s" % (duracao, texto[:120]))
    return texto


# ================= MIDIA NO CHAT — foto no Telegram (2026-12-09) ================
# Foto + instrucao -> edicao (Gemini/OpenRouter/HF) ou video (Wan),
# tudo em segundo plano: a cascata de edicao e o Wan demoram minutos
# e nao podem travar o loop de polling (os trades rodam em threads,
# mas o Telegram ficaria mudo). O ack ("editando..."/"gerando...") vai
# na hora; o resultado chega com sendPhoto/sendVideo quando pronto.
# Foto sem legenda fica pendente 10 min: a proxima mensagem com
# intencao de edicao/video usa ela (ver _foto_intencao / tratar_update).
_FOTO_PENDENTE = {}  # chat_id -> {"bytes": b, "ts": float}
_FOTO_PENDENTE_TTL_SEG = 3600  # 1h: foto + pedido depois nao expira em 10 min
_VIDEO_JOBS = {}  # chat_id -> {"status": "gerando"|"pronto"|"erro", "ts": float}
_MIDIA_TG_LIMITE_MB = 50  # Bot API: 50 MB por envio de video


def _mime_img_bot(b):
    if not b:
        return "image/jpeg"
    return ("image/png" if b[:4] == b"\x89PNG"
            else "image/webp" if len(b) > 11 and b[8:12] == b"WEBP"
            else "image/jpeg")


def _bot_to_bytes(obj):
    """bytes | PIL Image | caminho -> bytes. Nunca levanta."""
    try:
        if isinstance(obj, (bytes, bytearray)):
            return bytes(obj)
        if isinstance(obj, str) and obj:
            with open(obj, "rb") as f:
                return f.read()
        import io as _io
        buf = _io.BytesIO()
        obj.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


def _pedido_edicao_foto(texto):
    """True p/ pedido de editar foto (troca fundo, melhora, remove...).

    Deterministico, sem LLM: e o guarda que impede o pedido de cair
    na conversa e sair recusa generica ("assistente de texto",
    indicar PhotoRoom/Canva). Cobre as frases naturais do Danilo:
    "troca o fundo da foto para uma praia", "coloca fundo de praia
    nessa foto", "melhore a foto", "remove o objeto da foto"."""
    n = _assistente_normalizar(texto or "")
    if not n:
        return False
    _verbo = (r"(troca\w*|muda\w*|altera\w*|substitui\w*|coloca\w*|"
              r"bota\w*|poe\w*|edita\w*|editar|melhora\w*|melhore\w*|"
              r"aprimora\w*|remove\w*|remover|tira\w*|apaga\w*|"
              r"adiciona\w*|acrescenta\w*|deixa\w*|faz\w*|transforma\w*|"
              r"cria\w*|recorta\w*|desfoca\w*)")
    _alvo = (r"(foto|imagem|fundo|cenario|praia|objeto|pessoa|roupa|"
             r"ceu|ela|essa|isso|lado|jeito|assim|eu|me|mim|chuva|chuvosa|chuvoso|neve)")
    if re.search(r"\b" + _verbo + r"\b[^.]{0,60}\b" + _alvo + r"\b", n):
        return True
    if re.search(r"\bfundo\b[^.]{0,30}\b(praia|mar|montanha|cidade|"
                 r"campo|floresta|por do sol|sol)\b", n):
        return True
    if re.search(r"\b(quero|queria|poe|coloca)\b[^.]{0,40}"
                 r"\b(foto|imagem)\b[^.]{0,40}\b(praia|fundo)\b", n):
        return True
    if re.search(r"\bcomo se (eu )?(estivesse|fosse)\b[^.]{0,30}"
                 r"\b(praia|mar)\b", n):
        return True

    _cena = (r"(praia|mar|oceano|montanha|cidade|campo|floresta|"
             r"deserto|neve|chuva|chuvosa|chuvoso|tempestade|"
             r"por do sol|festa|espaco|lua|rio|lago|parque|rua)")
    if re.search(r"\b(coloca\w*|poe\w*|bota\w*|quero|queria|"
                  r"deixa\w*|faz\w*|manda\w*|leva\w*|transforma\w*)"
                  r"\b[^.]{0,50}\b" + _cena + r"\b", n):
        return True
    if re.search(r"^\s*(fundo\s+|numa\s+|num\s+|na\s+|no\s+|em\s+)?" + _cena +
                  r"(\s+(chuvosa|chuvoso|ensolarada|ensolarado|"
                  r"ao por do sol|de noite|de dia))?\s*[.!]?\s*$", n):
        return True
    if re.search(r"\b(eu|me|mim|essa foto|a foto)\b[^.]{0,30}"
                  r"\b(num|numa|no|na|em)\b[^.]{0,25}\b" + _cena + r"\b", n):
        return True
    if re.search(r"\b" + _cena + r"\b[^.]{0,25}\b(fundo|foto|imagem)\b", n):
        return True
    return False


def _foto_intencao(texto):
    """'video' | 'editar' | None, pela mensagem (normalizada).

    Com foto pendente, a proxima mensagem vira a instrucao. Pedido
    de edicao (ver _pedido_edicao_foto) sempre casa; "qual meu
    saldo?" nao casa e segue o fluxo normal."""
    n = _assistente_normalizar(texto or "")
    if re.search(r"\b(video|videos|anima\w*|clipe|gif)\b", n):
        return "video"
    if _pedido_edicao_foto(texto):
        return "editar"
    # Foto pendente + cena solta ("praia chuvosa"): edita direto.
    if re.search(r"\b(praia|mar|oceano|montanha|cidade|campo|"
                 r"floresta|deserto|neve|chuva|chuvosa|chuvoso|"
                 r"tempestade|festa|por do sol|rio|lago|parque)\b",
                 n) and not re.search(
                     r"\b(qual|quem|onde|quando|o que|descreve|"
                     r"analisa|acha|parece)\b", n):
        return "editar"
    return None

def _bot_editar_foto(foto_bytes, prompt):
    """Edita a FOTO ORIGINAL (cascata Gemini -> OpenRouter -> HF).

    Sem DeepInfra (chave revogada). Devolve {"ok", "midia", "mime",
    "texto", "fonte"} ou {"ok": False, "erro"}. Nunca apresenta uma
    imagem recriada como foto editada: se todos falharem, o erro e
    honesto. Nunca levanta."""
    import base64 as _b64

    def _gemini(img, pr):
        # GEMINI-MIDIA: Nano Banana centralizado em
        # agentes/zeus_gemini_midia (mesma chave GEMINI_API_KEY,
        # free tier; 429/limite vem marcado no erro).
        if _GEMINI_MIDIA_MOD is None:
            return None, "sem modulo zeus_gemini_midia"
        chave = (GEMINI_KEY or os.getenv("GEMINI_API_KEY", "") or "").strip()
        modelo = (os.getenv("GEMINI_IMAGE_MODEL", "") or
                  "gemini-2.5-flash-image")
        res = _GEMINI_MIDIA_MOD.editar_foto(chave, img, pr,
                                            modelo=modelo, timeout=180)
        if res.get("ok"):
            return res["midia"], ""
        return None, res.get("erro") or "gemini falhou"

    def _openrouter(img, pr):
        chave = (os.getenv("OPENROUTER_API_KEY", "") or "").strip()
        if not chave:
            return None, "sem OPENROUTER_API_KEY"
        modelo = (os.getenv("OPENROUTER_IMAGE_MODEL", "") or
                  "google/gemini-2.5-flash-image")
        uri = ("data:" + _mime_img_bot(img) + ";base64,"
               + _b64.b64encode(img).decode())
        try:
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": "Bearer " + chave,
                         "Content-Type": "application/json",
                         "X-Title": "Zeus 3.0"},
                json={"model": modelo, "modalities": ["image", "text"],
                      "messages": [{"role": "user", "content": [
                          {"type": "text", "text": pr},
                          {"type": "image_url", "image_url": {"url": uri}}]}]},
                timeout=180)
            if r.status_code != 200:
                return None, "openrouter (%s) %s" % (r.status_code, r.text[:80])
            msg = (r.json().get("choices") or [{}])[0].get("message") or {}
            for im in msg.get("images") or []:
                url = (im.get("image_url") or {}).get("url") or im.get("url", "")
                if url.startswith("data:"):
                    return _b64.b64decode(url.split(",", 1)[1]), ""
                if url.startswith("http"):
                    return requests.get(url, timeout=60).content, ""
            return None, "OpenRouter nao devolveu imagem"
        except Exception as e:
            return None, "openrouter: %s" % str(e)[:120]

    def _hf(img, pr):
        chave = (os.getenv("HUGGINGFACE_API_KEY", "") or "").strip()
        if not chave:
            return None, "sem HUGGINGFACE_API_KEY"
        modelos = [m for m in [os.getenv("HF_EDIT_MODEL", "")] if m] + [
            "black-forest-labs/FLUX.1-Kontext-dev", "Qwen/Qwen-Image-Edit"]
        try:
            from huggingface_hub import InferenceClient
            client = InferenceClient(api_key=chave, timeout=180)
        except Exception as e:
            return None, "hf: %s" % str(e)[:120]
        erros = []
        for modelo in modelos:
            try:
                return _bot_to_bytes(client.image_to_image(
                    img, prompt=pr, model=modelo)), ""
            except Exception as e:
                erros.append(modelo.split("/")[-1] + ": " + str(e)[:80])
        return None, " | ".join(erros)[:200]

    _limite = False
    _erros_ed = []
    for nome, fn in (("gemini", _gemini), ("openrouter", _openrouter),
                     ("hf", _hf)):
        try:
            out, erro = fn(foto_bytes, prompt)
        except Exception as exc:
            out, erro = None, str(exc)[:160]
        if out:
            return {"ok": True, "midia": out, "mime": "image/png",
                    "texto": "", "fonte": "bot:editar:" + nome}
        if erro:
            _erros_ed.append("%s: %s" % (nome, erro))
        if (_GEMINI_MIDIA_MOD is not None
                and _GEMINI_MIDIA_MOD.tem_limite(erro)):
            _limite = True
        log("[Foto] Edicao %s falhou: %s" % (nome, erro))
    # IMAGEM-NATURAL (item 6): o erro explica a causa real em linguagem
    # plaina (limite, sem chave, timeout, rede) em vez da string fixa.
    # O log acima continua com o detalhe cru; limite_gemini continua na
    # resposta para os chamadores que ja tratam o limite.
    _bruto_ed = " | ".join(_erros_ed)[:300]
    _msg_ed = "nenhum editor conseguiu editar a foto original"
    if _IMAGEM_NATURAL_MOD is not None:
        try:
            _msg_ed = _IMAGEM_NATURAL_MOD.mensagem_falha_midia(
                _bruto_ed or _msg_ed, "editar")
        except Exception:
            pass
    return {"ok": False, "erro": _msg_ed, "limite_gemini": _limite}


def _bot_video_gerar(prompt, img_bytes=None):
    """Gera video com Wan (HF). Devolve (bytes|None, log). Sincrono --
    quem chama roda em thread (ver _tg_foto_executar / _video)."""
    log = []
    chave = (os.getenv("HUGGINGFACE_API_KEY", "") or "").strip()
    if not chave:
        return None, ["⚪ Vídeo: sem HUGGINGFACE_API_KEY"]
    try:
        from huggingface_hub import InferenceClient
        client = InferenceClient(api_key=chave, timeout=600)
    except ImportError:
        return None, ["❌ Vídeo: falta huggingface_hub"]
    except Exception as e:
        return None, ["❌ Vídeo: %s" % str(e)[:160]]
    if img_bytes is not None and hasattr(client, "image_to_video"):
        try:
            modelo = (os.getenv("HF_I2V_MODEL", "") or
                      "Wan-AI/Wan2.2-I2V-A14B")
            out = client.image_to_video(img_bytes, prompt=prompt, model=modelo)
            log.append("✅ Vídeo (foto→vídeo): " + modelo)
            return _bot_to_bytes(out), log
        except Exception as e:
            log.append("❌ Vídeo foto→vídeo: " + str(e)[:160])
    try:
        modelo = (os.getenv("HF_VIDEO_MODEL", "") or
                  "Wan-AI/Wan2.1-T2V-1.3B")
        out = client.text_to_video(prompt, model=modelo)
        log.append("✅ Vídeo (texto→vídeo): " + modelo)
        return _bot_to_bytes(out), log
    except Exception as e:
        log.append("❌ Vídeo texto→vídeo: " + str(e)[:160]
                   + " (modelo pode exigir plano pago)")
    return None, log


def _catalogo_registrar_bot(ferramenta, ok, url=None, descricao=None,
                            tags=None):
    """Callback do resolver -> catalogo vivo. Nunca levanta."""
    try:
        if _CEREBRO_CATALOGO_MOD is None:
            return
        _CEREBRO_CATALOGO_MOD.registrar_resultado(
            _assistente_b2_get, _assistente_b2_put, ferramenta, ok,
            url=url, descricao=descricao, tags=tags)
    except Exception:
        pass


def _tg_foto_executar(foto_bytes, instrucao, chat_id):
    """Edita a foto ou gera o video em segundo plano.

    Manda o ack na hora ("editando..."/"gerando...") e entrega o
    resultado no chat quando pronto. Nunca levanta."""
    modo = _foto_intencao(instrucao or "") or "editar"
    if modo == "video":
        _job = _VIDEO_JOBS.get(str(chat_id))
        if _job and _job.get("status") == "gerando":
            _tg_enviar_com_voz(
                "🎬 Já estou gerando um vídeo — espera ele ficar pronto.",
                chat_id=chat_id)
            return
        _VIDEO_JOBS[str(chat_id)] = {"status": "gerando", "ts": time.time()}
        _tg_enviar_com_voz(
            "🎬 Gerando o vídeo... pode levar alguns minutos. Te aviso "
            "aqui quando ficar pronto.", chat_id=chat_id)

        def _rodar_video():
            try:
                video, vlog = _bot_video_gerar(instrucao, foto_bytes)
            except Exception as e:
                video, vlog = None, ["❌ Vídeo: %s" % e]
            _VIDEO_JOBS[str(chat_id)] = {
                "status": "pronto" if video else "erro", "ts": time.time()}
            _catalogo_registrar_bot(
                "midia:video", bool(video),
                descricao="video foto->video no Telegram",
                tags=["midia", "video", "telegram"])
            if video and len(video) > _MIDIA_TG_LIMITE_MB * 1024 * 1024:
                _tg_enviar_com_voz(
                    "❌ O vídeo ficou com %.1f MB, acima do limite de "
                    "%d MB do Telegram — não consegui enviar."
                    % (len(video) / 1048576.0, _MIDIA_TG_LIMITE_MB),
                    chat_id=chat_id)
                return
            if video:
                _tg_enviar_midia(video, "video/mp4", chat_id)
                _tg_enviar_com_voz("✅ Vídeo pronto — enviei acima.",
                                   chat_id=chat_id)
            else:
                _tg_enviar_com_voz(
                    "❌ Não consegui gerar o vídeo. "
                    + " | ".join((vlog or [])[-2:]), chat_id=chat_id)

        threading.Thread(target=_rodar_video, daemon=True).start()
        return

    _tg_enviar_com_voz(
        "🖼️ Editando a foto... te mando ela aqui quando ficar pronta.",
        chat_id=chat_id)

    def _rodar_edicao():
        try:
            res = _bot_editar_foto(
                foto_bytes,
                "Edite a foto original conforme o pedido, preservando "
                "identidade, rosto e pose; mude somente o pedido, com "
                "iluminacao natural do novo cenario. Execute "
                "diretamente: nao ofereca opcoes, nao pergunte estilo, "
                "nao responda em ingles; entregue a foto editada. "
                "Pedido: " + str(instrucao))
        except Exception as e:
            res = {"ok": False, "erro": str(e)[:200]}
        _catalogo_registrar_bot(
            "midia:editar", bool(res.get("ok")),
            descricao="edicao de foto no Telegram",
            tags=["midia", "editar", "telegram"])
        if res.get("ok") and res.get("midia"):
            # Foto editada vira a pendente: o proximo pedido edita
            # ela (iteracao natural), sem reenviar a foto.
            _FOTO_PENDENTE[str(chat_id)] = {
                "bytes": res["midia"], "ts": time.time()}
            _tg_enviar_midia(res["midia"], res.get("mime") or "image/png",
                             chat_id)
            _tg_enviar_com_voz("✅ Foto editada — enviei acima.",
                               chat_id=chat_id)
        else:
            # Falha honesta, sem recusa generica nem app externo; a
            # foto original continua pendente p/ tentar de novo.
            _FOTO_PENDENTE[str(chat_id)] = {
                "bytes": foto_bytes, "ts": time.time()}
            # IMAGEM-NATURAL (item 6): res["erro"] ja vem explicado em
            # linguagem plaina (com o limite, quando for o caso); o
            # prefixo generico e o aviso de limite so entram quando a
            # mensagem ainda nao fala deles (deploy antigo sem o modulo).
            _erro_txt = res.get("erro") or "tenta de novo?"
            if _erro_txt.startswith(("❌", "⚠️")):
                _tg_enviar_com_voz(_erro_txt, chat_id=chat_id)
            else:
                _msg_falha = "❌ Não consegui editar a foto. "
                if (res.get("limite_gemini")
                        and "limite" not in _erro_txt.lower()):
                    _msg_falha += ("O limite diário do Gemini gratuito "
                                   "estourou — tenta mais tarde ou amanhã. ")
                _tg_enviar_com_voz(_msg_falha + _erro_txt,
                                   chat_id=chat_id)

    threading.Thread(target=_rodar_edicao, daemon=True).start()


def _tg_tratar_foto(msg, chat_id):
    """Trata uma mensagem com foto: baixa a maior versao e executa.

    Foto com legenda -> edita ou anima na hora (2o plano). Foto sem
    legenda -> fica pendente 10 min e o bot pergunta o que fazer.
    Devolve None sempre (ja respondeu dentro). Nunca levanta."""
    fotos = msg.get("photo") or []
    if not fotos:
        # Foto enviada como arquivo/documento (image/*) tambem e foto:
        # sem isto a legenda caia na LLM e saia recusa generica.
        _doc = msg.get("document") or {}
        if str(_doc.get("mime_type") or "").startswith("image/"):
            fotos = [_doc]
        else:
            return None
    maior = fotos[-1]
    file_id = maior.get("file_id") or ""
    tamanho = int(maior.get("file_size") or 0)
    if tamanho and tamanho > 20 * 1024 * 1024:
        _tg_enviar_com_voz(
            "📷 Essa foto é muito grande (acima de 20 MB) — manda uma "
            "menor, por favor.", chat_id=chat_id)
        return None
    dados, mime_ou_erro = _tg_baixar_arquivo(file_id, timeout_dl=60)
    if dados is None:
        log("[Foto] Download falhou: %s" % mime_ou_erro)
        _tg_enviar_com_voz(
            "📷 Não consegui baixar a foto. Tenta mandar de novo?",
            chat_id=chat_id)
        return None
    legenda = (msg.get("caption") or "").strip()
    if not legenda:
        _FOTO_PENDENTE[str(chat_id)] = {"bytes": dados, "ts": time.time()}
        _tg_enviar_com_voz(
            "📷 Recebi a foto. O que você quer que eu faça com ela? "
            "Ex.: “coloca uma pessoa do lado como se fosse numa praia” "
            "ou “anima essa foto”.", chat_id=chat_id)
        return None
    _FOTO_PENDENTE.pop(str(chat_id), None)
    _tg_foto_executar(dados, legenda, chat_id)
    return None


# ================= AGENTES AUTÔNOMOS — CONFIRMAR/CANCELAR (trava de segurança) ====
def _tg_b2_propostas_saude():
    """Saúde da leitura do espelho B2 de propostas (``memoria/propostas.json``).

    Devolve "ok" | "sem_credenciais" | "sem_espelho" | "falha_leitura".
    Nunca levanta. "sem_espelho" = B2 acessível mas o arquivo ainda não
    existe (nenhuma proposta do app chegou); "ok" = arquivo lido.
    "sem_credenciais"/"falha_leitura" = o bot NÃO consegue saber se há
    propostas pendentes — nesse caso um "sim" ou CONFIRMAR não pode ser
    tratado como "não há propostas" (ao vivo, isso virava conversa
    genérica e a confirmação se perdia em silêncio). Só usa as funções
    de B2 já existentes; roda só no caminho de confirmação, nunca por ciclo.
    """
    try:
        if b2_authorize() is None:
            return "sem_credenciais"
    except Exception:
        return "falha_leitura"
    # REGRA B2 (E-25/B2): sem listar prefixo — leitura direta da chave
    # nomeada. _assistente_b2_get_estrito distingue "ausente"
    # (FileNotFoundError) de "erro" (_B2ErroLeitura).
    try:
        _assistente_b2_get_estrito("memoria/propostas.json")
    except FileNotFoundError:
        return "sem_espelho"
    except _B2ErroLeitura as exc:
        return "sem_credenciais" if exc.estado == "sem_credenciais" else "falha_leitura"
    except Exception:
        return "falha_leitura"
    return "ok"


def _tg_b2_pendentes_saude():
    """Saúde da leitura dos pendentes de curiosidade no B2
    (``memoria/pendentes.json``). Mesmo contrato de
    ``_tg_b2_propostas_saude``: "ok" | "sem_credenciais" |
    "sem_espelho" | "falha_leitura". Nunca levanta. "sem_espelho" =
    B2 acessível mas o arquivo ainda não existe (nenhum candidato
    chegou); "ok" = arquivo lido. Com "sem_credenciais" ou
    "falha_leitura" o bot NÃO sabe se o candidato existe — um
    "não encontrei" aí mentiria, então o botão mantém os botões
    para tentar de novo. Roda só no caminho de curiosidade, nunca
    por ciclo.

    O veredito vem do download detalhado (``_b2_baixar_detalhado``),
    não da listagem: ``b2_listar`` engole falhas (-> []) e a
    listagem mascarava falha de leitura como "sem_espelho" — o
    botão era removido com um "não encontrei" mentiroso.
    """
    try:
        if b2_authorize() is None:
            return "sem_credenciais"
    except Exception:
        return "falha_leitura"
    try:
        estado, _dados = _b2_baixar_detalhado("memoria/pendentes.json")
    except Exception:
        return "falha_leitura"
    if estado == "ok":
        return "ok"
    if estado == "sem_credenciais":
        return "sem_credenciais"
    if estado == "ausente":
        return "sem_espelho"
    return "falha_leitura"


def _tg_msg_cofre_pendentes(saude, candidato_id):
    """Mensagem do cofre com o motivo distinguido (fix SALVAR, §8.1).

    ``saude`` é o valor de ``_tg_b2_pendentes_saude``. Antes, a
    mensagem colapsava "sem credenciais" e "falha de leitura" num
    só "(o cofre não respondeu)" — e nada distinguia as hipóteses
    do incidente ao vivo. O texto mantém o mesmo começo ("⚠️ Não
    consegui ler os aprendizados pendentes no B2 agora (") para não
    quebrar quem casa a mensagem pelo prefixo.
    """
    if saude == "sem_credenciais":
        motivo = "o cofre está sem credenciais (o bot não conseguiu se autorizar no B2)"
    else:  # falha_leitura (ou qualquer outro "não sei")
        motivo = "o cofre não respondeu à leitura (falha de leitura no B2)"
    return ("⚠️ Não consegui ler os aprendizados pendentes no B2 agora "
            "(%s), então não sei se o aprendizado %s existe. "
            "Tente de novo em instantes — nada foi aplicado."
            % (motivo, candidato_id))


def _tg_agentes_confirmacao(texto: str, chat_id: str) -> str:
    """Trata CONFIRMAR <id> / CANCELAR <id> do Telegram via orquestrador.

    Só o CHAT_ID autorizado decide (o orquestrador ignora qualquer outro
    chat). CONFIRMAR executa aplicar_proposta (branch + commit + testes
    pós-alteração + rollback automático se falhar) e o próprio orquestrador
    envia a notificação detalhada do resultado; aqui volta só um resumo.
    Nunca levanta erro para o loop do Telegram.
    """
    try:
        import sys as _sys_tg
        _dir_tg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _dir_tg not in _sys_tg.path:
            _sys_tg.path.insert(0, _dir_tg)
        from orquestrador_evolucao import OrquestradorEvolucao
        # B2 do assistente alimenta as lições (aplicada/revertida); sem
        # ele, o orquestrador funciona como antes (lições desativadas).
        _orc = OrquestradorEvolucao(
            b2_get=_assistente_b2_get, b2_put=_assistente_b2_put,
        )  # lê TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID do ambiente
        _res = _orc.tratar_resposta_telegram(texto, chat_id)
    except Exception as _e:
        return "❌ Falha ao processar a confirmação dos agentes: %s" % _e
    _pid = _res.get("proposta_id") or "?"
    _acao = _res.get("acao")
    if _acao == "confirmada" and _res.get("ok"):
        return ("✅ Proposta %s confirmada e aplicada. "
                "O resultado detalhado (arquivos, branch e testes) chegou/chega em seguida." % _pid)
    if _acao == "confirmada":
        return ("⚠️ Confirmação da proposta %s recebida, mas a aplicação falhou: %s"
                % (_pid, _res.get("erro") or "erro desconhecido"))
    if _acao == "cancelada":
        return "🚫 Proposta %s cancelada. Nada foi aplicado." % _pid
    _erro = _res.get("erro") or "comando não reconhecido ou chat não autorizado."
    if _erro == "proposta não encontrada" and _tg_b2_propostas_saude() in (
            "sem_credenciais", "falha_leitura"):
        # O espelho B2 não pôde ser lido: "não encontrada" mentiria — o
        # problema pode ser o cofre, não a proposta. Nada foi aplicado.
        return ("⚠️ Não consegui ler as propostas no B2 agora (o cofre não "
                "respondeu), então não sei se a proposta %s existe. Tente de "
                "novo em instantes — nada foi aplicado." % _pid)
    return ("ℹ️ Não apliquei nada: %s" % _erro)


def _tg_responder_callback(callback_query_id, texto=None):
    """Responde um callback_query (para o botão parar de girar). Best-effort: nunca levanta."""
    if not TG_TOKEN or not callback_query_id:
        return False
    try:
        _payload = {"callback_query_id": callback_query_id}
        if texto:
            _payload["text"] = str(texto)[:200]
        r = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/answerCallbackQuery",
            json=_payload,
            timeout=(4, 8),
        )
        return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


def _tg_remover_teclado_proposta(chat_id, message_id):
    """Remove o teclado inline da mensagem da proposta (marca a decisão). Best-effort."""
    if not TG_TOKEN or not chat_id or not message_id:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_TOKEN}/editMessageReplyMarkup",
            json={"chat_id": str(chat_id), "message_id": int(message_id),
                  "reply_markup": {"inline_keyboard": []}},
            timeout=(4, 8),
        )
        return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


def _tg_orquestrador_agentes():
    """Orquestrador para decisões de propostas no bot (ou None se indisponível).

    Mesmo padrão de _tg_agentes_confirmacao: lê TELEGRAM_BOT_TOKEN/
    TELEGRAM_CHAT_ID do ambiente e espelha propostas no B2.
    """
    try:
        import sys as _sys_tg
        _dir_tg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _dir_tg not in _sys_tg.path:
            _sys_tg.path.insert(0, _dir_tg)
        from orquestrador_evolucao import OrquestradorEvolucao
        return OrquestradorEvolucao(
            b2_get=_assistente_b2_get, b2_put=_assistente_b2_put,
        )  # lê TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID do ambiente
    except Exception:
        return None


def _tg_curiosidade_callback(verbo, candidato_id, quem, chat, msg_id, cq_id):
    """Trata o toque em ✅ Salvar / ❌ Descartar de um candidato.

    Responde o callback (para o botão parar de girar) e reutiliza
    ``_tg_curiosidade_responder`` — a MESMA lógica de SALVAR <id> /
    DESCARTAR <id> digitado, incluindo o portão do chat autorizado.
    Depois envia o resultado e, quando o candidato foi decidido
    (salvo, já estava na memória, descartado ou já resolvido antes),
    remove o teclado da mensagem original; se a aplicação falhou
    (módulo fora, B2 fora, memória inacessível), os botões ficam para
    tentar de novo. Nunca levanta erro para o loop do Telegram.
    """
    try:
        _tg_responder_callback(cq_id)
        _resp = _tg_curiosidade_responder("%s %s" % (verbo, candidato_id),
                                          quem or chat)
        if _resp is None:
            # Chat não autorizado (o filtro do callback já cobre; defesa
            # extra, na mesma linha do filtro de propostas).
            _tg_responder_callback(cq_id, "⛔ Só o operador autorizado decide aprendizados.")
            return
        if _resp.startswith("Não encontrei"):
            # "Não encontrei" pode ser o B2 fora do ar mentindo (o
            # resolver devolve None tanto para ID desconhecido quanto
            # para falha de gravação): só remove o teclado quando o
            # cofre foi lido de verdade. (Falha de LEITURA já volta
            # do responder como mensagem do cofre distinguida e nem
            # chega aqui; isto é a rede de segurança.)
            _saude = _tg_b2_pendentes_saude()
            if _saude in ("sem_credenciais", "falha_leitura"):
                _resp = _tg_msg_cofre_pendentes(_saude, candidato_id)
                _tg_enviar_com_voz(_resp, chat_id=chat)
                return  # botões ficam para tentar de novo
        _tg_enviar_com_voz(_resp, chat_id=chat)
        if (_resp.startswith("✅") or _resp.startswith("🗑️")
                or _resp.startswith("Não encontrei")):
            _tg_remover_teclado_proposta(chat, msg_id)
    except Exception:
        try:
            _tg_responder_callback(cq_id)
        except Exception:
            pass


def _tg_callback_query(cb):
    """Trata o toque num botão inline: sim/não de uma proposta ou
    ✅ Salvar / ❌ Descartar de um candidato de curiosidade.

    Responde o callback (para o botão parar de girar), verifica que quem
    tocou é o chat autorizado e reutiliza a MESMA lógica do comando
    digitado — _tg_agentes_confirmacao (CONFIRMAR/CANCELAR) para as
    propostas, _tg_curiosidade_responder (SALVAR/DESCARTAR) para os
    candidatos, incluindo o espelho B2. Depois envia o resultado e,
    quando o item foi decidido (aplicado, cancelado, salvo, descartado
    ou já decidido antes), remove o teclado da mensagem original; se a
    aplicação falhou, os botões ficam para tentar de novo. Nunca levanta
    erro para o loop do Telegram.
    """
    _cq_id = (cb or {}).get("id")
    try:
        _data = str((cb or {}).get("data") or "")
        _quem = str(((cb or {}).get("from") or {}).get("id") or "")
        _msg = (cb or {}).get("message") or {}
        _chat = str((_msg.get("chat") or {}).get("id") or _quem)
        _msg_id = _msg.get("message_id")
        if TG_CHAT_ID and _quem and _quem != TG_CHAT_ID:
            if _data.startswith(("salvar:", "descartar:")):
                _tg_responder_callback(_cq_id, "⛔ Só o operador autorizado decide aprendizados.")
            else:
                _tg_responder_callback(_cq_id, "⛔ Só o operador autorizado decide propostas.")
            return
        try:
            import sys as _sys_cb
            _dir_cb = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
            if _dir_cb not in _sys_cb.path:
                _sys_cb.path.insert(0, _dir_cb)
            from orquestrador_evolucao import interpretar_callback_confirmacao as _decodificar
            _acao, _pid = _decodificar(_data)
        except Exception:
            _acao, _pid = (None, None)
        if _acao is None:
            # Botão de curiosidade (✅ Salvar / ❌ Descartar): mesma
            # lógica de SALVAR <id> / DESCARTAR <id> digitado.
            try:
                if ZEUS_CURIOSIDADE_OK and _CURIOSIDADE_MOD is not None:
                    _acao_c, _pid_c = _CURIOSIDADE_MOD.interpretar_callback_curiosidade(_data)
                else:
                    _acao_c, _pid_c = (None, None)
            except Exception:
                _acao_c, _pid_c = (None, None)
            if _acao_c is not None:
                _tg_curiosidade_callback(_acao_c, _pid_c, _quem, _chat, _msg_id, _cq_id)
                return
            _tg_responder_callback(_cq_id, "Botão não reconhecido.")
            return
        _tg_responder_callback(_cq_id)
        _resp = _tg_agentes_confirmacao("%s %s" % (_acao, _pid), _quem or _chat)
        _tg_enviar_com_voz(_resp, chat_id=_chat)
        if (_resp.startswith("✅") or _resp.startswith("🚫")
                or "já decidida" in _resp):
            _tg_remover_teclado_proposta(_chat, _msg_id)
    except Exception:
        try:
            _tg_responder_callback(_cq_id)
        except Exception:
            pass


def _tg_agentes_sim_nao(texto_lower, chat_id):
    """'sim'/'não' decide a ÚNICA proposta pendente; com várias, pede escolha.

    Devolve a resposta (str) ou None quando não deve interceptar: texto
    que não é sim/não, nenhuma proposta pendente (aí "sim" é conversa
    normal, e o assistente responde) ou orquestrador indisponível. Com
    exatamente uma pendente, reutiliza _tg_agentes_confirmacao (mesma
    lógica e mesmo portão de CONFIRMAR/CANCELAR <id>). Só o chat
    autorizado chega aqui (o tratar_update já filtra); o orquestrador
    valida o chat de novo antes de aplicar.
    """
    # CONFIRMAR flexivel (13/12): confirmar/confirmo/sim/aprovado e
    # cancelar/cancela/nao, caixa/acento livres, sem id decide a unica
    # pendente. Antes "Confirmar" caia na LLM, que inventou exigencia
    # de maiusculas e depois branch/PR/docker inexistentes.
    _dec = _CONF_HONESTO_MOD.interpretar_decisao(texto_lower) if _CONF_HONESTO_MOD else None
    if _dec is None or _dec[1] is not None:
        return None
    _acao = _dec[0]
    _orc = _tg_orquestrador_agentes()
    if _orc is None:
        return None
    try:
        # Recarrega local + espelho B2 antes de listar (o CONFIRMAR já faz
        # isso ao não achar a proposta): sem o reload, uma falha transitória
        # na carga do construtor deixava a lista vazia e o "sim" caía na
        # conversa genérica sem ninguém perceber.
        _orc.carregar_estado()
    except Exception:
        pass
    try:
        _pendentes = _orc.listar_propostas(status="pendente")
    except Exception:
        return None
    if not _pendentes:
        # Lista vazia pode ser "não há propostas" OU "não consegui ler o
        # B2": sem o espelho, um "sim" não pode virar conversa genérica —
        # avisa que o cofre não respondeu em vez de perder a confirmação.
        if _tg_b2_propostas_saude() in ("sem_credenciais", "falha_leitura"):
            return ("⚠️ Não consegui ler as propostas pendentes no B2 agora "
                    "(o cofre não respondeu). Tente de novo em instantes — "
                    "a proposta continua pendente e nada foi aplicado.")
        return None
    if len(_pendentes) > 1:
        _ids = ", ".join(str(p.get("id")) for p in _pendentes[:5])
        return ("📬 Há %d propostas pendentes (%s). Toque no botão da proposta certa "
                "ou responda CONFIRMAR <id> / CANCELAR <id> — não sei qual você quis dizer."
                % (len(_pendentes), _ids))
    _pid = str(_pendentes[0].get("id") or "")
    if not _pid:
        return None
    return _tg_agentes_confirmacao("%s %s" % (_acao, _pid), chat_id)


def _autonomia_total_responder(texto):
    """Implanta/autonomia GitHub antes da LLM; None = fluxo normal."""
    if _AUTONOMIA_TOTAL_MOD is None:
        return None
    try:
        global _AUTONOMIA_STORAGE
        if not _AUTONOMIA_STORAGE:
            _dados = b2_baixar("memoria/autonomia_total.json")
            if isinstance(_dados, dict):
                _AUTONOMIA_STORAGE = _dados
        def _emitir(job):
            _AUTONOMIA_STORAGE.setdefault("jobs_pm", []).append(job)
            return job.get("job_id")
        def _gerar(pedido):
            _prompt = ("Gere uma implantacao pequena e segura para o Zeus a partir do pedido. "
                       "Responda SOMENTE JSON: {\"titulo\":str,\"descricao\":str,\"arquivos\":{\"agentes/zeus_novo.py\":\"codigo completo\"}}. "
                       "Maximo 3 arquivos, so agentes/*.py, docs/*.md ou tests/*.py. Sem trade, segredo, rede, subprocess, eval. Pedido: " + pedido)
            for _fn in (_assistente_chamar_nvidia, _assistente_chamar_groq):
                try:
                    _ok, _txt = _fn(_prompt, system="Voce gera codigo Python modular e seguro. Somente JSON.")
                    if _ok and _txt:
                        _ini, _fim = _txt.find("{"), _txt.rfind("}")
                        if _ini >= 0 and _fim > _ini:
                            return json.loads(_txt[_ini:_fim+1])
                except Exception:
                    pass
            return None
        _auto = _AUTONOMIA_TOTAL_MOD.AutonomiaTotal(_AUTONOMIA_STORAGE, _emitir, gerar_arquivos=_gerar, b2_baixar=b2_baixar, b2_salvar=b2_salvar, b2_listar=b2_listar)
        _resp = _auto.responder(texto)
        if _resp is not None:
            try:
                b2_salvar("memoria/autonomia_total.json", _AUTONOMIA_STORAGE)
            except Exception:
                pass
        return _resp
    except Exception:
        return None


def _llm_missao_bot(prompt, papel):
    """Adapta NVIDIA/Groq para o chamar_llm(prompt, papel) da missao.
    Devolve (ok, texto, provedor, erros). Nunca levanta erro."""
    _sistema = ("Você é um agente de evolução do chatbot Zeus. "
                "Papel nesta chamada: %s. Responda SOMENTE com o JSON pedido." % papel)
    try:
        _ok, _txt = _assistente_chamar_nvidia(prompt, system=_sistema)
        if _ok and _txt:
            return (True, _txt, "nvidia", None)
    except Exception:
        pass
    try:
        _ok, _txt = _assistente_chamar_groq(prompt, system=_sistema)
        if _ok and _txt:
            return (True, _txt, "groq", None)
    except Exception:
        pass
    return (False, "", None, "LLM indisponível")


def _executor_missao_bot(subtarefa, contexto):
    """Executor-adaptador da missao no bot: igual ao _zf_missao_executor
    do app.py, mas com o orquestrador criado aqui (o bot nao tem
    _zf_agentes_orquestrador). Pesquisa usa autonomous_browser;
    edicao usa OrquestradorEvolucao.propor_melhoria + validacao no
    sandbox_executor quando disponivel. Devolve o contrato da missao."""
    _desc = str((subtarefa or {}).get("descricao") or "")
    _tipo = str((subtarefa or {}).get("tipo") or "geral")
    _erro_ant = str((contexto or {}).get("erro_anterior") or "")
    if _tipo == "pesquisa":
        try:
            import autonomous_browser as _ab
            _busca = _ab.buscar_multi_motor(_desc, limite=5, timeout_por_fonte=20)
        except Exception as _e:
            return {"ok": False, "arquivos": {}, "diff_resumo": "",
                    "erro": "pesquisa indisponível: %s" % _e}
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
        _texto = "\n".join(_linhas)
        try:
            _texto = _MISSAO_MOD.sanitizar_texto_externo(_texto)
        except Exception:
            pass
        return {"ok": True,
                "arquivos": {"pesquisa/%s.md" % _slug: _texto},
                "diff_resumo": "pesquisa sobre '%s' (%d resultado(s))"
                               % (_desc, len((_busca or {}).get("resultados") or [])),
                "erro": None}
    try:
        from orquestrador_evolucao import OrquestradorEvolucao as _OrcMs
        _orc = _OrcMs()  # le TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID do ambiente
    except Exception as _e:
        return {"ok": False, "arquivos": {}, "diff_resumo": "",
                "erro": "orquestrador indisponível: %s" % _e}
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
        pass
    return {"ok": True, "arquivos": _arquivos,
            "diff_resumo": str(_res.get("motivo") or _res.get("titulo") or ""),
            "erro": None}


def _tg_missao(texto: str, chat_id: str):
    """Trata 'zeus missao <ordem>' no Telegram.

    Devolve a resposta (str) ou None quando o modulo nao esta disponivel
    (o chamador cai no assistente/gerar_resposta). Chat nao autorizado:
    executar_missao devolve None e aqui volta None tambem -- o
    tratar_update ja descarta chats nao autorizados antes, entao isso
    so acontece se TELEGRAM_CHAT_ID estiver ausente no ambiente.
    Nunca levanta erro para o loop do Telegram.
    """
    if _MISSAO_MOD is None:
        return None
    _m = re.match(r"(?i)^zeus[,:]?\s+missao\s+(.+)$", (texto or "").strip())
    if not _m or not _m.group(1).strip():
        return "Diga a ordem da missão: `zeus missao <ordem>`."
    try:
        _res = _MISSAO_MOD.executar_missao(
            _m.group(1).strip(), chat_id,
            chamar_llm=_llm_missao_bot,
            executor=_executor_missao_bot,
        )
    except Exception as _e:
        return "❌ Falha ao executar a missão: %s" % _e
    if _res is None:
        return None  # chat nao autorizado: ignorado em silencio
    if _res.get("status") != "pronta_para_confirmar":
        return _res.get("mensagem_telegram") or "❌ A missão falhou."
    try:
        from orquestrador_evolucao import OrquestradorEvolucao as _OrcMs2
        _orc = _OrcMs2()
        _reg = _orc.registrar_proposta_externa(
            _res["missao_id"],
            "Missão: %s" % (_m.group(1).strip()[:120]),
            _res["pacote"].get("diff_resumo") or "",
            _res["pacote"].get("arquivos") or {},
            evidencias={"origem": "missao", "etapas": _res.get("etapas") or []},
        )
    except Exception as _e:
        return ("⚠️ Missão %s pronta, mas não consegui registrar a proposta: %s"
                % (_res["missao_id"], _e))
    if not isinstance(_reg, dict) or not _reg.get("ok"):
        return ("⚠️ Missão %s pronta, mas não consegui registrar a proposta: %s"
                % (_res["missao_id"], (_reg or {}).get("erro") or ""))
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_reg["proposta"]))
    except Exception:
        _enviou = False
    if not _enviou:
        return ("⚠️ Missão %s pronta e registrada, mas o Telegram não "
                "confirmou o envio. Veja em `zeus propostas`." % _res["missao_id"])
    return _res.get("mensagem_telegram") or "🤖 Missão pronta para confirmar."


# ================= SPOTIFY (controle pelo Telegram) =================
# Mesmo cliente do app (spotipy + SpotifyOAuth com refresh token), mas
# lendo as credenciais de os.environ — o bot nao tem st.secrets.
# Env vars (bot-hosting, mesmos valores dos Secrets do Streamlit):
#   SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN
#   e SPOTIFY_REDIRECT_URI (opcional; padrao = URL do app Streamlit).
# Sem credencial -> mensagem amigavel, sem detalhe tecnico. Sem gate
# CONFIRMAR: reproducao e comando direto e reversivel do usuario.
# O gate de chat autorizado ja aconteceu em tratar_update (so o
# TG_CHAT_ID chega aqui). Nunca levanta erro para o loop do Telegram.
try:
    import spotipy as _SPOTIPY_BOT
    from spotipy.oauth2 import SpotifyOAuth as _SPOTIFY_OAUTH_BOT
except Exception:
    _SPOTIPY_BOT = None
    _SPOTIFY_OAUTH_BOT = None

_TG_SPOTIFY_SCOPE = ("user-modify-playback-state user-read-playback-state "
                     "playlist-read-private user-library-read "
                     "playlist-read-collaborative")
_TG_SPOTIFY_REDIRECT_URI_PADRAO = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"
_TG_SPOTIFY_SEM_CREDENCIAL = "O Spotify ainda não foi conectado ao Zeus. Autorize uma vez e tente de novo."
# Sem o escopo novo (playlist-read-private / user-library-read) o
# refresh token atual NAO da acesso ao conteudo privado: o codigo
# detecta o 403 de escopo insuficiente e responde com esta mensagem
# honesta em vez de inventar ou quebrar. O acesso pleno so vem
# depois da re-autorizacao do Danilo com o escopo ampliado (o novo
# refresh token); ate la, playlists publicas e albuns continuam
# funcionando com o token atual.
_TG_SPOTIFY_SEM_ESCOPO_PRIVADO = (
    "Não tenho acesso às suas playlists privadas nem às suas músicas "
    "curtidas — o Spotify precisa ser re-autorizado com o acesso a "
    "conteúdo privado. Playlists públicas e álbuns continuam funcionando.")
_TG_SPOTIFY_PASSO_VOLUME = 10


def _tg_spotify_cliente():
    """Cliente spotipy pronto (ou None sem credencial / sem biblioteca).

    Mesmo fluxo do app: SpotifyOAuth com cache_path=None +
    refresh_access_token a cada uso, mesmo scope. O MOTIVO do None vai
    para o log (so a categoria + o nome das variaveis que faltam, nunca
    valores/segredos) para distinguir "sem credencial" de "import
    falhou" de "refresh falhou" — antes todos colapsavam na mesma
    mensagem "nao conectado". A mensagem ao usuario continua a mesma.
    """
    if _SPOTIPY_BOT is None or _SPOTIFY_OAUTH_BOT is None:
        log("[Spotify] cliente indisponivel: biblioteca spotipy nao importada")
        return None
    client_id = os.getenv("SPOTIFY_CLIENT_ID", "").strip().strip('"')
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET", "").strip().strip('"')
    refresh_token = os.getenv("SPOTIFY_REFRESH_TOKEN", "").strip().strip('"')
    redirect_uri = os.getenv("SPOTIFY_REDIRECT_URI", "").strip().strip('"') \
        or _TG_SPOTIFY_REDIRECT_URI_PADRAO
    if not (client_id and client_secret and refresh_token):
        _faltam = [nome for nome, valor in (
            ("SPOTIFY_CLIENT_ID", client_id),
            ("SPOTIFY_CLIENT_SECRET", client_secret),
            ("SPOTIFY_REFRESH_TOKEN", refresh_token),
        ) if not valor]
        log("[Spotify] cliente indisponivel: sem credencial (%s)"
            % ", ".join(_faltam))
        return None
    try:
        auth_manager = _SPOTIFY_OAUTH_BOT(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=_TG_SPOTIFY_SCOPE,
            cache_path=None,
        )
        token_info = auth_manager.refresh_access_token(refresh_token)
        return _SPOTIPY_BOT.Spotify(auth=token_info["access_token"])
    except Exception as e:
        log("[Spotify] cliente indisponivel: refresh do token falhou (%s)"
            % type(e).__name__)
        return None


def _tg_spotify_dispositivo(sp):
    """Dispositivo ativo, senao o primeiro da lista (mesmo criterio do app)."""
    try:
        devs = sp.devices().get("devices", [])
    except Exception:
        return None
    if not devs:
        return None
    ativo = next((d.get("id") for d in devs if d.get("is_active")), None)
    return ativo or devs[0].get("id")


def _tg_spotify_sem_escopo(e):
    """True se o erro for falta de escopo OAuth (403 "Insufficient
    client scope" do Spotify): o token atual nao cobre o endpoint
    (playlists privadas / musicas curtidas). Nao confunde com o 403
    de Premium, que nao menciona escopo."""
    if getattr(e, "http_status", None) != 403:
        return False
    texto = str(e).upper()
    return "SCOPE" in texto or "INSUFFICIENT" in texto


def _tg_spotify_normalizar(nome):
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
_TG_SPOTIFY_TRANSITORIO_STATUS = (429, 500, 502, 503, 504)
_TG_SPOTIFY_MSG_TRANSITORIO = (
    "O Spotify está instável/lento no momento (erro temporário) — "
    "tenta de novo em instantes.")
_TG_SPOTIFY_MSG_RECUSADO_403 = (
    "O Spotify recusou este comando (erro 403). Se continuar, tente "
    "re-autorizar o Spotify e tente de novo.")


def _tg_spotify_transitorio(e):
    """True se o erro do spotipy for transitorio (vale a pena tentar
    de novo): 429/5xx, code -1 (convencao do spotipy para o
    MaxRetryError do urllib3) ou texto de erro temporario. Um 403/404
    nunca e transitorio."""
    codigo = getattr(e, "http_status", None)
    if codigo in _TG_SPOTIFY_TRANSITORIO_STATUS:
        return True
    if getattr(e, "code", None) == -1:
        return True
    texto = str(e).upper()
    return any(_m in texto for _m in (
        "MAX RETRIES", "TOO MANY 502", "BAD GATEWAY",
        "SERVICE UNAVAILABLE", "GATEWAY TIMEOUT",
        "TOO MANY REQUESTS", "TEMPORARY", "TIMEOUT",
        "CONNECTION ERROR", "CONNECTION RESET"))


def _tg_spotify_tentar(funcao, *args, **kwargs):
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
            if not _tg_spotify_transitorio(e) or _tentativa >= 2:
                raise
            time.sleep(1.0 if _tentativa == 0 else 2.0)
    raise _ultimo


def _tg_spotify_erro(e):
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
    if _tg_spotify_transitorio(e):
        return _TG_SPOTIFY_MSG_TRANSITORIO
    if "PREMIUM" in texto_up:
        return "O controle da reprodução precisa do Spotify Premium."
    if codigo == 403:
        return _TG_SPOTIFY_MSG_RECUSADO_403
    return "Erro do Spotify: %s" % texto[:150]


# --- Busca precisa de faixa (incidente 07/12/2026 ~17:25: "Um Quilo"
# de Poesia Acustica tocou uma faixa da Ana Castela) -------------------
# Antes, _tg_spotify_tocar buscava q=termo, limit=1 e tocava tracks[0]
# sem verificar nada: no ranking de busca livre a popularidade manda
# e o artista pedido nem entrava na busca. Agora: 1) o termo e dividido
# em (titulo, artista) quando a frase traz o artista ("X de Y",
# "X do/da Y", "X e/e Y", "X - Y", "X, Y"); 2) busca qualificada
# track:"titulo" artist:"artista" (limit=5) + busca livre (limit=5);
# 3) cada candidato e pontuado por titulo e artista e so toca com bom
# match; 4) sem bom match, pergunta qual faixa (1/2/3) em vez de tocar
# a errada. Espelho em app.py (_zf_spotify_*). Nao mexe em volume nem
# em _tg_spotify_erro/_tg_spotify_tentar (PR #68, ja no main).
_TG_SPOTIFY_SEPARADORES_ARTISTA = re.compile(
    r"\s+(?:é|e|de|do|da|dos|das)\s+|\s*[-–—,]\s+")
_TG_SPOTIFY_PENDENTE = {"ts": 0.0, "candidatos": [], "termo": ""}
_TG_SPOTIFY_PENDENTE_TTL_SEG = 600
_TG_SPOTIFY_ESCOLHA = {"1": 0, "um": 0, "primeira": 0, "primeiro": 0,
                       "2": 1, "dois": 1, "segunda": 1, "segundo": 1,
                       "3": 2, "tres": 2, "terceira": 2, "terceiro": 2}


def _tg_spotify_dividir_titulo_artista(termo):
    """Divide "titulo + artista" ("imagine de john lennon" ->
    ("imagine", "john lennon"); "um quilo e poesia acustica" ->
    ("um quilo", "poesia acustica")). O "e" da fala vira "e" depois
    da normalizacao do detector ("um quilo e poesia acustica" era
    "um quilo E poesia acustica"), por isso " e " tambem separa.
    Sem separador, devolve (termo, None). A divisao e so uma
    tentativa: se a busca qualificada nao achar nada bom, a escolha
    volta a pontuar o termo inteiro como titulo (ver
    _tg_spotify_escolher_faixa), entao titulo com "de"/"e" ("cidade
    de deus", "tom e jerry") nao quebra."""
    termo = (termo or "").strip()
    if not termo:
        return ("", None)
    _cortes = list(_TG_SPOTIFY_SEPARADORES_ARTISTA.finditer(termo.lower()))
    if not _cortes:
        return (termo, None)
    _m = _cortes[-1]
    _titulo = termo[:_m.start()].strip(" ,-–—")
    _artista = termo[_m.end():].strip(" ,-–—")
    if len(_titulo) < 2 or len(_artista) < 2:
        return (termo, None)
    return (_titulo, _artista)


def _tg_spotify_titulo_limpo(nome):
    """Titulo normalizado para comparar: tira sufixo entre parenteses
    ("Imagine (Remastered)") e " - <versao>" ("Imagine - Remastered
    2010"), que nao fazem parte do titulo pedido."""
    txt = _tg_spotify_normalizar(nome)
    txt = re.sub(r"\s*\([^)]*\)\s*$", "", txt).strip()
    txt = re.sub(r"\s+-\s+(remaster\w*|live|acustic\w*|acoustic\w*|"
                 r"versao\w*|version|edit|remix|radio\w*)\b.*$",
                 "", txt).strip()
    return txt


def _tg_spotify_casa_titulo(pedido, nome):
    """0-100: quao bem o titulo pedido casa com o titulo da faixa.
    100 exato, 80 prefixo (um sentido ou outro), 60 substring,
    50 todas as palavras presentes (fora de ordem)."""
    pedido = _tg_spotify_normalizar(pedido)
    nome = _tg_spotify_normalizar(nome)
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


def _tg_spotify_casa_artista(pedido, faixa):
    """0-100: quao bem o artista pedido casa com os artistas da faixa.
    100 exato, 70 substring ou mesmo conjunto de palavras (ignorando
    "e"/"&"). Sem artista pedido, quem chamou passa None e nem chama."""
    pedido = _tg_spotify_normalizar(pedido)
    if not pedido:
        return 0
    artistas = [_tg_spotify_normalizar(a.get("name") or "")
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


def _tg_spotify_titulo_faz_parte_do_artista(titulo, faixa):
    """True se TODAS as palavras do titulo estao no nome de algum
    artista da faixa: o 'titulo' extraido pela divisao faz parte do
    nome do artista ('simon' em 'Simon & Garfunkel'), nao e um titulo
    de verdade. Usado pela leitura (C) quando o termo foi dividido:
    sem titulo casando, so toca uma faixa do artista se o titulo
    extraido for parte do nome dele — 'um quilo de ana castela'
    (titulo 'um quilo' de verdade, sem faixa com esse titulo) nao
    vira 'Nosso Quadro' so porque a Ana canta."""
    _palavras = _tg_spotify_normalizar(titulo).split()
    if not _palavras:
        return False
    for _a in (faixa.get("artists") or []):
        _art = [q for q in _tg_spotify_normalizar(_a.get("name") or "").split()
                if q not in ("e", "&", "and")]
        if _art and all(q in _art for q in _palavras):
            return True
    return False


def _tg_spotify_escolher_faixa(termo, itens):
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
    titulo, artista = _tg_spotify_dividir_titulo_artista(termo)
    _avaliados = []
    for _it in itens or []:
        if not isinstance(_it, dict) or not _it.get("uri"):
            continue
        _nome = _tg_spotify_titulo_limpo(_it.get("name") or "")
        _pt_a = _tg_spotify_casa_titulo(titulo, _nome) if artista else 0
        _pa_a = _tg_spotify_casa_artista(artista, _it) if artista else 0
        _pt_b = _tg_spotify_casa_titulo(termo, _nome)
        _pa_c = _tg_spotify_casa_artista(termo, _it)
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
            _termo_n = _tg_spotify_normalizar(termo)
            _titulos_empatados = [
                _tg_spotify_titulo_limpo(a[4].get("name") or "")
                for a in _empatados]
            _artistas_empatados = {
                _tg_spotify_normalizar(_a.get("name") or "")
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
                       if _tg_spotify_titulo_faz_parte_do_artista(titulo, a[4])]
        if _bons_c:
            _bons_c.sort(key=lambda a: a[3], reverse=True)
            return _bons_c[0][4], _top3
    return None, _top3


def _tg_spotify_pergunta_faixa(termo, candidatos):
    """Pergunta de desambiguacao: lista ate 3 candidatos e pede o
    numero. Nunca toca nada aqui: a escolha volta em
    _tg_spotify_pendente_responder."""
    linhas = ["Não encontrei uma faixa exata para “%s”." % termo,
             "Você quis dizer:"]
    for i, it in enumerate(list(candidatos or [])[:3], 1):
        nome = (it or {}).get("name") or "?"
        arts = ", ".join(a.get("name", "") for a in ((it or {}).get("artists") or []))
        linhas.append("%d) %s — %s" % (i, nome, arts or "?"))
    linhas.append("Responda com o número (1, 2 ou 3) que eu toco ela.")
    return "\n".join(linhas)


def _tg_spotify_pendente_guardar(candidatos, termo=None):
    _TG_SPOTIFY_PENDENTE["ts"] = time.time()
    _TG_SPOTIFY_PENDENTE["candidatos"] = list(candidatos or [])[:3]
    # O termo buscado ("um quilo") e o que a lista de pendencias
    # mostra; sem ele so restariam os 3 titulos soltos.
    _TG_SPOTIFY_PENDENTE["termo"] = str(termo or "")[:160]


def _tg_spotify_pendente_limpar():
    _TG_SPOTIFY_PENDENTE["ts"] = 0.0
    _TG_SPOTIFY_PENDENTE["candidatos"] = []
    _TG_SPOTIFY_PENDENTE["termo"] = ""


def _tg_spotify_tocar_uri(uri, nome, artista, sp=None):
    """Da play numa faixa ja escolhida (por URI). sp opcional: quem
    ja tem o cliente passa; a resposta a pergunta (pendente) cria um
    novo. Erro de playback usa a mesma mensagem de _tg_spotify_erro
    (nao confundir com a pergunta de desambiguacao). O play passa
    por _tg_spotify_tentar (retry curto, PR #68), como os outros
    plays."""
    if sp is None:
        sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        # Retry curto em erro transitorio (PR #68): o play da faixa
        # escolhida (e da resposta a pergunta pendente) passa pelo
        # mesmo _tg_spotify_tentar dos outros plays.
        _tg_spotify_tentar(sp.start_playback,
                           device_id=_tg_spotify_dispositivo(sp), uris=[uri])
        return "🎵 Tocando %s — %s no Spotify." % (nome, artista)
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_pendente_responder(texto, chat_id):
    """Se ha uma pergunta de faixa pendente e o texto e a escolha
    (1/2/3, "a primeira", "toca a 2"), toca a faixa e limpa. Sem
    pendente (ou expirada) devolve None. Com pendente mas outro
    texto, limpa e devolve None (o fluxo normal trata a mensagem).
    Nunca levanta erro. O bot atende um so chat autorizado, por isso
    o pendente e unico (sem chave por chat)."""
    try:
        _pend = _TG_SPOTIFY_PENDENTE.get("candidatos") or []
        if not _pend:
            return None
        if time.time() - float(_TG_SPOTIFY_PENDENTE.get("ts") or 0) > _TG_SPOTIFY_PENDENTE_TTL_SEG:
            _tg_spotify_pendente_limpar()
            return None
        _t = _tg_spotify_normalizar(texto or "").strip(" .,!?:-")
        for _pref in ("toca a ", "toca ", "a numero ", "a opcao ",
                      "numero ", "opcao ", "a "):
            if _t.startswith(_pref):
                _t = _t[len(_pref):].strip()
                break
        _idx = _TG_SPOTIFY_ESCOLHA.get(_t)
        _tg_spotify_pendente_limpar()
        if _idx is None or _idx >= len(_pend):
            return None
        _faixa = _pend[_idx]
        _nome = _faixa.get("name") or "?"
        _arts = ", ".join(a.get("name", "") for a in (_faixa.get("artists") or []))
        return _tg_spotify_tocar_uri(_faixa.get("uri"), _nome,
                                     _arts or "desconhecido")
    except Exception:
        return None


def _tg_spotify_tocar(nome):
    """Busca a faixa e da play — com verificacao de titulo/artista
    (incidente 07/12/2026 ~17:25: "Um Quilo" de Poesia Acustica tocou
    uma faixa da Ana Castela). Antes: sp.search(q=nome, limit=1) e
    tracks[0] sem verificar nada — igual a zf_tocar_musica() do app.
    Agora: busca qualificada track:"titulo" artist:"artista" (quando
    a frase traz o artista) + busca livre (limit=5 cada), pontua os
    candidatos (_tg_spotify_escolher_faixa) e so toca com bom match;
    sem bom match, pergunta qual faixa (1/2/3) em vez de tocar a
    errada. Falha de busca nas duas tentativas mantem a mensagem de
    erro antiga (_tg_spotify_erro)."""
    nome = (nome or "").strip()
    if not nome:
        return "Qual música você quer ouvir?"
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    titulo, artista = _tg_spotify_dividir_titulo_artista(nome)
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
    _coletar(nome)
    if not itens:
        if erro_busca is not None:
            return _tg_spotify_erro(erro_busca)
        return "Nenhuma faixa encontrada para %s." % nome
    escolhida, top3 = _tg_spotify_escolher_faixa(nome, itens)
    if escolhida is not None:
        _nome = escolhida.get("name") or nome
        _arts = ", ".join(a.get("name", "") for a in (escolhida.get("artists") or []))
        return _tg_spotify_tocar_uri(escolhida.get("uri"), _nome,
                                     _arts or "desconhecido", sp=sp)
    _tg_spotify_pendente_guardar(top3, nome)
    return _tg_spotify_pergunta_faixa(nome, top3)


def _tg_spotify_playlist(nome):
    """Toca uma playlist pelo nome.

    1) Busca nas playlists DO USUARIO (current_user_playlists: inclui
       as privadas e as colaborativas) por nome exato, ignorando
       maiusculas/minusculas e acentos; 2) se nao achar, cai na busca
       publica (type='playlist') -- mantem o comportamento atual para
       playlists publicas. Com o token antigo (sem playlist-read-
       private) o passo 1 devolve 403 de escopo insuficiente: nesse
       caso NAO falha -- segue para a busca publica e, se nada for
       achado, avisa que falta re-autorizar para ver as privadas.
    """
    nome = (nome or "").strip()
    if not nome:
        return "Qual playlist você quer ouvir?"
    # "playlist de curtidas" e a playlist DE curtidas, nao uma
    # playlist chamada "de curtidas": toca as curtidas. (O detector ja
    # trata "toca a playlist de curtidas" no caminho do assistente;
    # isto cobre o portao "zeus playlist ...", que nao passa pelo
    # detector.)
    if _tg_spotify_normalizar(nome) in (
            "curtidas", "de curtidas", "minhas curtidas",
            "musicas curtidas", "mais curtidas", "as curtidas",
            "as musicas curtidas", "musicas mais curtidas",
            "as musicas mais curtidas", "de musicas curtidas",
            "de minhas curtidas", "de musicas mais curtidas",
            "das curtidas", "das musicas curtidas",
            "das musicas mais curtidas"):
        return _tg_spotify_curtidas()
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    sem_escopo_privado = False
    try:
        alvo = _tg_spotify_normalizar(nome)
        achada = None
        try:
            offset = 0
            while achada is None and offset < 200:
                pagina = sp.current_user_playlists(limit=50, offset=offset)
                itens = pagina.get("items", []) if isinstance(pagina, dict) else []
                for pl in itens:
                    if _tg_spotify_normalizar(pl.get("name") or "") == alvo:
                        achada = pl
                        break
                if not pagina.get("next") or not itens:
                    break
                offset += len(itens)
        except Exception as e:
            # Sem o escopo novo o endpoint nega (403): segue para a
            # busca publica em vez de quebrar o comando.
            if _tg_spotify_sem_escopo(e):
                sem_escopo_privado = True
            else:
                raise
        if achada is not None:
            _tg_spotify_tentar(sp.start_playback, device_id=_tg_spotify_dispositivo(sp),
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
        _tg_spotify_tentar(sp.start_playback, device_id=_tg_spotify_dispositivo(sp),
                          context_uri=pl["uri"])
        return "🎵 Tocando a playlist %s no Spotify." % (pl.get("name") or nome)
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_curtidas():
    """Toca as musicas curtidas do usuario (/me/tracks).

    Le ate 50 faixas salvas e da play na lista de URIs, na ordem em
    que o Spotify devolve (mais recentes primeiro). Sem o escopo
    user-library-read o endpoint nega (403): resposta honesta
    pedindo a re-autorizacao, sem inventar faixa nenhuma. Sem
    curtidas salvas, diz isso honestamente.
    """
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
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
        _tg_spotify_tentar(sp.start_playback, device_id=_tg_spotify_dispositivo(sp), uris=uris)
        return "🎵 Tocando suas músicas curtidas no Spotify (%d faixas)." % len(uris)
    except Exception as e:
        if _tg_spotify_sem_escopo(e):
            return _TG_SPOTIFY_SEM_ESCOPO_PRIVADO
        return _tg_spotify_erro(e)


def _tg_spotify_limpar_album(nome):
    """Limpa um termo de album/CD (espelho de _limpar_termo_album do
    detector e de _zf_spotify_limpar_album do app): o portao "zeus"
    passa o texto cru, entao o termo chega aqui com "do/novo/
    completo" -- sem isto a busca ia poluida ("novo do eduardo
    costa"). Devolve "" se nao sobrar nome."""
    nome = (nome or "").strip()
    nome = re.sub(r"(?i)\s+no\s+spotify\s*$", "", nome).strip()
    nome = re.sub(r"(?i)\s+(e\s+toca|pra\s+tocar|para\s+tocar)\s*$",
                  "", nome).strip()
    nome = re.sub(r"(?i)(?:\s+|^)(completo|completa|inteiro|inteira)\s*$",
                  "", nome).strip()
    while True:
        novo = re.sub(r"(?i)^(novo|nova|do|da|de|dos|das|o|a|os|as)\s+",
                      "", nome)
        if novo == nome:
            break
        nome = novo
    return nome.strip()


def _tg_spotify_album(nome):
    """Toca um album/CD pelo nome (albuns salvos -> busca publica,
    context_uri: toca o CD INTEIRO, nao so uma faixa).

    1) Albuns SALVOS do usuario (current_user_saved_albums: casa por
       nome do album OU do artista, ignorando maiusculas/acentos).
    2) Busca publica (type="album"); se o termo for um artista
       ("eduardo costa"), tenta tambem q="artist:<nome>". Com o token
       ANTIGO (so 2 escopos, sem user-library-read) o passo 1 devolve
       403: NAO falha -- segue para a busca publica e, se nada for
       achado, avisa que os albuns salvos precisam de re-autorizacao
       (mesmo padrao de _tg_spotify_playlist). O passo 2 funciona com
       o token antigo.
    """
    nome = _tg_spotify_limpar_album(nome)
    if not nome:
        return "Qual álbum você quer ouvir?"
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    sem_escopo_salvos = False
    try:
        alvo = _tg_spotify_normalizar(nome)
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
                    if any(_tg_spotify_normalizar(nm) == alvo for nm in nomes):
                        achado = al
                        break
                if not pagina.get("next") or not itens:
                    break
                offset += len(itens)
        except Exception as e:
            if _tg_spotify_sem_escopo(e):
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
        _tg_spotify_tentar(sp.start_playback, device_id=_tg_spotify_dispositivo(sp),
                          context_uri=achado["uri"])
        artistas = ", ".join(a.get("name", "") for a in achado.get("artists", []))
        desc = achado.get("name") or nome
        if artistas:
            desc = "%s — %s" % (desc, artistas)
        return "🎵 Tocando o álbum %s no Spotify." % desc
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_pausar():
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.pause_playback()
        return "⏸️ Música pausada."
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_continuar():
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        _tg_spotify_tentar(sp.start_playback)
        return "▶️ Continuando a música."
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_proxima():
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.next_track()
        return "⏭️ Próxima música."
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_anterior():
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        sp.previous_track()
        return "⏮️ Voltando para a música anterior."
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_volume_atual(sp):
    """Volume atual (0-100): do dispositivo em reproducao; senao 50."""
    try:
        pb = sp.current_playback()
        if isinstance(pb, dict) and isinstance(pb.get("device"), dict):
            vol = pb["device"].get("volume_percent")
            if vol is not None:
                return int(vol)
    except Exception:
        pass
    return 50


def _tg_spotify_volume_chamar(sp, novo):
    """PUT /v1/me/player/volume com retry curto em erro transitorio.

    Se falhar com 403/404 usando um device_id, tenta uma vez SEM
    device_id (o Spotify usa o aparelho ativo): o id vem de uma foto
    de devices() e pode estar desatualizado logo depois do play
    comecar — o aparelho ativo muda quando a musica comeca. So o
    volume tem este fallback: e o unico caminho que falhava de forma
    consistente ao vivo, enquanto o play funcionava. Levanta a
    ultima excecao quando tudo falha."""
    _dev = _tg_spotify_dispositivo(sp)
    try:
        return _tg_spotify_tentar(sp.volume, novo, device_id=_dev)
    except Exception as _e:
        if _dev is not None and getattr(_e, "http_status", None) in (403, 404):
            return _tg_spotify_tentar(sp.volume, novo)
        raise


def _tg_spotify_volume(nivel=None, delta=None, delta_pontos=None):
    """Ajusta o volume: nivel absoluto (0-100), delta em passos de 10
    (mesmo passo dos botoes da sidebar do app) ou delta em PONTOS
    ("aumenta um por cento" = +1 ponto, nao nivel)."""
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
    try:
        if nivel is not None:
            novo = max(0, min(100, int(nivel)))
        elif delta_pontos is not None:
            novo = max(0, min(100, _tg_spotify_volume_atual(sp)
                               + int(delta_pontos)))
        elif delta is not None:
            novo = max(0, min(100, _tg_spotify_volume_atual(sp)
                               + int(delta) * _TG_SPOTIFY_PASSO_VOLUME))
        else:
            return "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."
        _tg_spotify_volume_chamar(sp, novo)
        icone = "🔉" if ((delta is not None and int(delta) < 0)
                         or (delta_pontos is not None
                             and int(delta_pontos) < 0)) else "🔊"
        return "%s Volume: %d%%." % (icone, novo)
    except Exception as e:
        return _tg_spotify_erro(e)


def _tg_spotify_tocando():
    sp = _tg_spotify_cliente()
    if sp is None:
        return _TG_SPOTIFY_SEM_CREDENCIAL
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
        return _tg_spotify_erro(e)


def _tg_spotify_comando(acao, argumento=None):
    """Despachante dos comandos de Spotify no Telegram (mesma semantica
    do _zf_spotify_comando do app). Devolve sempre uma string em pt-BR.
    Acoes: tocar, playlist (inclui as privadas do usuario), curtidas
    (musicas curtidas), album (album/CD por nome), pausar, continuar,
    proxima, anterior, volume, volume_mais/volume_menos,
    volume_mais_pontos/volume_menos_pontos ("por cento": pontos, nao
    niveis), tocando."""
    acao = (acao or "").strip().lower()
    arg = "" if argumento is None else str(argumento).strip()
    if acao == "curtidas":
        return _tg_spotify_curtidas()
    if acao == "album":
        return _tg_spotify_album(arg)
    if acao == "tocar":
        if not arg:
            return "Qual música você quer ouvir?"
        termo = re.sub(r"(?i)\s+(?:(?:no|do|em)\s+)?(?:meu\s+)?spotify\s*$", "", arg).strip()
        # Limpeza igual a do detector (_limpar_termo_musica): o termo
        # chega aqui cru pelo portao "zeus" ("a musica Evidencia") ou
        # ja limpo pelo detector ("evidencia"). Sem isso a busca ia
        # poluida. Com acento aqui porque este caminho recebe o texto
        # original ("Evidência"), nao o normalizado do detector.
        termo = re.sub(r"(?i)^(a|o|uma|aquela|essa)\s+m[uú]sica(?:\s+|$)",
                       "", termo).strip()
        # "poe Evidência pra tocar" chegava a busca como
        # q="evidencia pra tocar": tira o sufixo.
        termo = re.sub(r"(?i)\s+pr[aá]\s+tocar\s*$", "", termo).strip()
        if not termo or termo.lower() in ("musica", "música"):
            # Pedido vago ("toca uma musica", "toca aquela musica"):
            # pergunta qual musica em vez de buscar "uma musica".
            return "Qual música você quer ouvir?"
        # Pedido duplo misturado ("toca X e me lembra as 15h", que
        # chega aqui pelo portao "zeus" sem passar pelo detector):
        # nao busca o termo poluido; pergunta qual musica primeiro.
        if re.search(r"(?i)\be\s+(?:me\s+)?(?:lembra|lembre|avisa|avise|recorda|recorde)\b", termo):
            return ("Você pediu duas coisas juntas (tocar e um lembrete). "
                    "Qual música você quer ouvir primeiro?")
        if re.match(r"(?i)^(?:as\s+)?minhas\s+(?:m[uú]sicas\s+)?(?:mais\s+)?curtidas\s*$", termo) \
                or re.match(r"(?i)^(?:as\s+)?m[uú]sicas\s+(?:mais\s+)?curtidas\s*$", termo) \
                or re.match(r"(?i)^(?:as\s+)?curtidas\s*$", termo):
            return _tg_spotify_curtidas()
        # "pasta" = playlist ("toca a pasta rock" -> playlist "rock");
        # "pasta ... curtidas" e as curtidas, nao busca de faixa; "toca
        # a (minha) pasta" vago pergunta qual playlist (a pasta em si
        # nao tem context_uri). "toca a proxima musica" / "toca a
        # musica anterior" sao proxima / anterior, nao busca de faixa.
        # (O "a musica" inicial ja foi tirado acima: "a musica
        # anterior" chega aqui como "anterior".)
        if re.search(r"(?i)\bpasta\b", termo) \
                and re.search(r"(?i)\bcurtidas\b", termo):
            return _tg_spotify_curtidas()
        _m_pasta = re.match(r"(?i)^(?:a\s+)?(?:minha\s+)?pasta\s+(.+)$", termo)
        if _m_pasta:
            # "pasta de X" = a playlist X: o "de" e conector, nao
            # parte do nome (igual ao detector).
            _nome_pasta = re.sub(r"(?i)^(de|da|do|das|dos)\s+", "",
                                 _m_pasta.group(1)).strip()
            return _tg_spotify_playlist(_nome_pasta)
        if re.match(r"(?i)^(?:a\s+)?(?:minha\s+)?pasta\s*$", termo):
            return _tg_spotify_playlist("")
        if re.match(r"(?i)^(?:a\s+)?pr[oó]xima(?:\s+(?:musica|música))?\s*$", termo):
            return _tg_spotify_proxima()
        if re.match(r"(?i)^(?:a\s+)?(?:musica|música)\s+anterior\s*$", termo) \
                or re.match(r"(?i)^anterior\s*$", termo):
            return _tg_spotify_anterior()
        # "outro CD" vago ("toca outro cd", "toca um outro cd"): o
        # pedido nao nomeia o album -- pergunta qual CD em vez de
        # buscar uma faixa chamada "outro cd".
        if re.match(r"(?i)^(?:(?:o|um|uma)\s+)?outro\s+(?:cd|album|álbum|disco)\s*$", termo):
            return _tg_spotify_album("")
        _m_al = re.match(r"(?i)^(?:o\s+)?(?:cd|album|álbum|disco)\s+(.+)$", termo)
        if _m_al:
            return _tg_spotify_album(_m_al.group(1))
        if re.match(r"(?i)^(?:o\s+)?(?:cd|album|álbum|disco)\s*$", termo):
            return "Qual álbum você quer ouvir?"
        _m_pl = re.match(r"(?i)^(?:a\s+)?(?:minha\s+)?playlist\s+(.+)$", termo)
        if _m_pl:
            return _tg_spotify_playlist(_m_pl.group(1))
        # Artigo solto no inicio ("toca a Evidência" -> "Evidência").
        # Depois do teste de playlist, para "a playlist X" nao virar
        # "playlist X" e perder o ramo acima. Um "a"/"o" sozinho vira
        # vazio e cai no "Qual música..." abaixo.
        termo = re.sub(r"(?i)^(a|o)(?:\s+|$)", "", termo).strip()
        if not termo:
            return "Qual música você quer ouvir?"
        return _tg_spotify_tocar(termo)
    if acao == "playlist":
        return _tg_spotify_playlist(arg)
    if acao == "pausar":
        return _tg_spotify_pausar()
    if acao == "continuar":
        return _tg_spotify_continuar()
    if acao == "proxima":
        return _tg_spotify_proxima()
    if acao == "anterior":
        return _tg_spotify_anterior()
    if acao == "volume":
        try:
            return _tg_spotify_volume(nivel=int(arg))
        except Exception:
            return "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."
    if acao in ("volume_mais", "volume_menos"):
        passos = 1
        try:
            passos = abs(int(arg.lstrip("+"))) if arg else 1
        except Exception:
            passos = 1
        passos = max(1, min(10, passos))
        return _tg_spotify_volume(
            delta=passos if acao == "volume_mais" else -passos)
    if acao in ("volume_mais_pontos", "volume_menos_pontos"):
        # "por cento": pontos na escala 0-100, nao niveis de 10.
        pontos = 1
        try:
            pontos = abs(int(arg.lstrip("+"))) if arg else 1
        except Exception:
            pontos = 1
        pontos = max(1, min(100, pontos))
        return _tg_spotify_volume(
            delta_pontos=pontos if acao == "volume_mais_pontos" else -pontos)
    if acao == "tocando":
        return _tg_spotify_tocando()
    return "Não entendi o comando de Spotify. Tente `zeus ajuda` para ver os comandos."


# -- Pedido duplo de Spotify ("toca X e aumenta o volume") --
_SPOTIFY_DUPLO_ACOES = {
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


def _tg_spotify_duplo_parte(parte):
    """Roteia UMA parte de um pedido duplo como comando de Spotify.

    Devolve (acao, argumento) pronto para _tg_spotify_comando, ou None
    quando a parte nao e um comando de Spotify sozinha. Usa o detector
    (quando carregado) e a safety net de volume como segunda chance."""
    parte = (parte or "").strip()
    if not parte:
        return None
    if _INTENCOES_MOD is not None:
        try:
            _det = _INTENCOES_MOD.detectar_intencao(parte)
        except Exception:
            _det = None
        if isinstance(_det, dict):
            _acao = _SPOTIFY_DUPLO_ACOES.get(_det.get("intencao"))
            if _acao is not None:
                return (_acao, _det.get("argumento"))
    _vol = _assistente_spotify_volume_nl(parte)
    if _vol is not None:
        return (_vol[0], _vol[1])
    return None


# Rotulos em pt-BR das acoes de Spotify, para o pedido duplo dizer
# QUAL metade falhou (em vez de juntar duas mensagens sem contexto).
_TG_SPOTIFY_DUPLO_ROTULOS = {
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


def _tg_spotify_e_erro(resposta):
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


def _tg_spotify_duplo_juntar(resultados):
    """Junta as respostas das metades de um pedido duplo
    ([(rotulo, resposta), ...]). Metade com sucesso sai como antes;
    metade que falhou sai marcada ('⚠️ <rotulo> falhou: <msg>').
    As metades sao independentes: uma falha (mesmo 403) nao impede a
    outra de tentar — o incidente ao vivo mostrou as duas metades
    falhando de jeitos diferentes, e so a marcacao deixa isso visivel."""
    _linhas = []
    for _rotulo, _resp in resultados:
        if _tg_spotify_e_erro(_resp):
            _linhas.append("⚠️ %s falhou: %s" % (_rotulo, _resp))
        else:
            _linhas.append(_resp)
    return "\n".join(_linhas)


def _tg_spotify_duplo(texto):
    """Pedido duplo de Spotify numa so mensagem ("toca Marilia
    Mendonca no Spotify e aumenta o volume", "aumenta o volume e toca
    X"): executa as acoes em ordem e junta as respostas com quebra de
    linha. So dispara quando a frase se divide (por " e " / ", e " /
    " e depois ") em 2+ partes e TODAS roteiam sozinhas para uma acao
    de Spotify (detector ou safety net de volume). Se qualquer parte
    nao for Spotify, devolve None e o fluxo normal trata a frase sem
    mudar nada: nomes de musica com " e " ("Tom e Jerry", "Simon e
    Garfunkel") e pedidos mistos ("toca X e me lembra as 15h") nunca
    viram duplo. Devolve a resposta junta ou None. Nunca levanta."""
    try:
        _t = (texto or "").strip()
        if " e " not in (" " + _t.lower() + " "):
            return None
        _partes = [p.strip() for p in
                   re.split(r"\s*,?\s+e\s+(?:depois\s+)?", _t)]
        _partes = [p for p in _partes if p]
        if len(_partes) < 2:
            return None
        _acoes = []
        for _p in _partes:
            _uma = _tg_spotify_duplo_parte(_p)
            if _uma is None:
                return None
            _acoes.append(_uma)
        _resps = []
        for _acao, _arg in _acoes:
            _resps.append((_TG_SPOTIFY_DUPLO_ROTULOS.get(_acao, _acao),
                           _tg_spotify_comando(_acao, _arg)))
        return _tg_spotify_duplo_juntar(_resps)
    except Exception:
        return None


def _tg_spotify(texto, chat_id):
    """Trata os comandos de Spotify no Telegram.

    O gate de chat autorizado ja aconteceu em tratar_update (so o
    TG_CHAT_ID chega aqui) — igual a _tg_missao. Devolve a resposta
    (str) ou None quando o texto nao e um comando de Spotify (o
    chamador cai no assistente). Nunca levanta erro.
    """
    _t = (texto or "").strip()
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:toca|tocar|toque)\s+"
                  r"(?:(?:as\s+)?minhas\s+(?:m[uú]sicas\s+)?(?:mais\s+)?curtidas|"
                  r"(?:as\s+)?m[uú]sicas\s+(?:mais\s+)?curtidas)\s*$", _t)
    if _m:
        return _tg_spotify_comando("curtidas")
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:toca|tocar|toque)\s+"
                  r"(?:o\s+)?(?:cd|album|álbum|disco)\s+(.+)$", _t)
    if _m:
        return _tg_spotify_comando("album", _m.group(1).strip())
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:toca|tocar|toque)\s+"
                  r"(?:o\s+)?(?:cd|album|álbum|disco)\s*$", _t)
    if _m:
        return "Qual álbum você quer ouvir?"
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:toca|tocar|toque)\s+(.+)$", _t)
    if _m:
        return _tg_spotify_comando("tocar", _m.group(1).strip())
    _m = re.match(r"(?i)^zeus[,:]?\s+playlist\s+(.+)$", _t)
    if _m:
        return _tg_spotify_comando("playlist", _m.group(1).strip())
    _m = re.match(r"(?i)^zeus[,:]?\s+volume\s+(?:(\d{1,3})|no\s+(maximo|máximo|minimo|mínimo))\s*$", _t)
    if _m:
        _nivel_tg = _m.group(1)
        if _nivel_tg is None:
            _nivel_tg = "100" if _m.group(2).lower().startswith("max") else "0"
        return _tg_spotify_comando("volume", _nivel_tg)
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+)?o\s+(?:volume|som)(?:\s+mais\s+(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3}))?(?:\s+em\s+(\d{1,3}))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        if _m.group(2):
            _passos = max(1, min(10, int(_m.group(2)) // 10 or 1))
        else:
            _g1 = _m.group(1) or "um"
            _passos = int(_g1) if _g1.isdigit() else {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                       "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                       "nove": 9, "dez": 10}.get(_g1.lower(), 1)
        return _tg_spotify_comando("volume_mais", "+%d" % _passos)
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+)?o\s+(?:volume|som)(?:\s+mais\s+(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3}))?(?:\s+em\s+(\d{1,3}))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        if _m.group(2):
            _passos = max(1, min(10, int(_m.group(2)) // 10 or 1))
        else:
            _g1 = _m.group(1) or "um"
            _passos = int(_g1) if _g1.isdigit() else {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                       "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                       "nove": 9, "dez": 10}.get(_g1.lower(), 1)
        return _tg_spotify_comando("volume_menos", "-%d" % _passos)
    # Numero puro e "por cento" no portao ("zeus aumenta dois", "zeus
    # aumenta um por cento"): sem isto o portao engolia a frase em
    # silencio (tratar_update retorna sem responder quando _tg_spotify
    # devolve None) e o detector nunca era consultado.
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+)?(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\s+por\s+cento(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        _pts = {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                "nove": 9, "dez": 10}.get(_m.group(1).lower(), 1) \
            if not _m.group(1).isdigit() else int(_m.group(1))
        return _tg_spotify_comando("volume_mais_pontos",
                                   "+%d" % max(1, min(100, _pts)))
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+|menos\s+)?(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\s+por\s+cento(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        _pts = {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                "nove": 9, "dez": 10}.get(_m.group(1).lower(), 1) \
            if not _m.group(1).isdigit() else int(_m.group(1))
        return _tg_spotify_comando("volume_menos_pontos",
                                   "-%d" % max(1, min(100, _pts)))
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+|de\s+)?(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        _passos = {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                   "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                   "nove": 9, "dez": 10}.get(_m.group(1).lower(), 1) \
            if not _m.group(1).isdigit() else int(_m.group(1))
        return _tg_spotify_comando("volume_mais",
                                   "+%d" % max(1, min(10, _passos)))
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+|de\s+|menos\s+)?(um|dois|tres|três|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?(?:\s+(?:um\s+pouco|mais|ai|por\s+favor))?\s*$", _t)
    if _m:
        _passos = {"um": 1, "dois": 2, "tres": 3, "três": 3, "quatro": 4,
                   "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                   "nove": 9, "dez": 10}.get(_m.group(1).lower(), 1) \
            if not _m.group(1).isdigit() else int(_m.group(1))
        return _tg_spotify_comando("volume_menos",
                                   "-%d" % max(1, min(10, _passos)))
    # Variacoes sem numero/passo: respondem em vez de cair no silencio.
    if re.match(r"(?i)^zeus[,:]?\s+volume\b", _t):
        return "Diz o volume de 0 a 100 — por exemplo: `zeus volume 50`."
    if re.match(r"(?i)^zeus[,:]?\s+(?:aumenta(?:r)?|sobe|subir)\s+(?:mais\s+)?o\s+(?:volume|som)\b", _t):
        return _tg_spotify_comando("volume_mais", "+1")
    if re.match(r"(?i)^zeus[,:]?\s+(?:diminui(?:r)?|diminua|abaixa(?:r)?|baixa(?:r)?|reduz(?:ir)?)\s+(?:mais\s+)?o\s+(?:volume|som)\b", _t):
        return _tg_spotify_comando("volume_menos", "-1")
    # Pula/proxima/anterior em linguagem natural ("zeus pula para a
    # proxima musica", "zeus volta pra musica anterior", "zeus pula a
    # musica"): sem isto o portao devolvia None e tratar_update
    # engolia a frase em silencio -- o detector nunca era consultado
    # porque o portao ja tinha casado o verbo ("pula"/"volta"/
    # "proxima") em tratar_update. ("Zeus, toca a proxima musica" ja
    # vai pelo "toca (.+)" generico acima, para o dispatch.)
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:pula|pular)\s+(?:para\s+|pra\s+)?(?:a\s+)?pr[oó]xima(?:\s+(?:musica|música))?\s*$", _t)
    if _m:
        return _tg_spotify_comando("proxima")
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:pula|pular)\s+(?:a\s+)?(?:musica|música)\s+(?:para\s+|pra\s+)?(?:a\s+)?pr[oó]xima\s*$", _t)
    if _m:
        return _tg_spotify_comando("proxima")
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:pula|pular)\s+(?:(?:a\s+)?(?:musica|música)|essa(?:\s+(?:musica|música))?)?\s*$", _t)
    if _m:
        return _tg_spotify_comando("proxima")
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:volta|voltar)\s+(?:para\s+|pra\s+)?(?:a\s+)?(?:(?:musica|música)\s+)?anterior\s*$", _t)
    if _m:
        return _tg_spotify_comando("anterior")
    _m = re.match(r"(?i)^zeus[,:]?\s+(?:volta|voltar)\s+uma\s+(?:musica|música)\s*$", _t)
    if _m:
        return _tg_spotify_comando("anterior")
    # A virgula apos "zeus" ("Zeus, pula") quebrava a comparacao exata
    # abaixo ("zeus, pula" != "zeus pula") e o portao engolia a frase
    # em silencio. Normaliza antes de comparar.
    _tl = re.sub(r"^zeus[,:]?\s+", "zeus ", _t.lower()).strip()
    _simples = (
        (("zeus toca", "zeus tocar", "zeus toque"), None, "Qual música você quer ouvir?"),
        (("zeus playlist",), None, "Qual playlist você quer ouvir?"),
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
    for _frases, _acao, _fixa in _simples:
        if _tl in _frases:
            return _fixa if _fixa is not None else _tg_spotify_comando(_acao)
    return None


# ================= TRADER: ESTADO PARA O CHAT (SO LEITURA) =================
# O chat passa a ENXERGAR o trader: saldo, posicoes, trades, regras,
# motivos e resumo, com os numeros reais deste processo (Binance Demo ao
# vivo + historico/regras do B2). Nenhum caminho de ordem e exposto: o
# despachante so conhece as 7 acoes de leitura de
# zeus_trader_estado.ACOES_LEITURA ("diagnostico" e respondido aqui,
# antes do modulo de estado — ver _tg_trader_comando).

_TRADER_ACOES_LEITURA = ("saldo", "posicoes", "trades", "regras", "motivos", "resumo", "diagnostico")


def _tg_trader_comando(acao, argumento=None):
    """Despachante dos comandos de estado do trader no Telegram (mesma
    semantica do _zf_trader_estado_comando do app, mas com dados AO VIVO:
    Binance no momento da pergunta + memoria deste processo). Devolve
    sempre uma string em pt-BR; nunca levanta."""
    acao = (acao or "").strip().lower()
    if acao == "diagnostico":
        linhas = _seguro(_diagnostico_risco_observador) or []
        return ("🔍 Diagnóstico risco/observador:\n"
                + ("\n".join(linhas) if linhas else "sem diagnóstico neste ciclo."))
    if acao not in _TRADER_ACOES_LEITURA:
        return "Não entendi o comando do trader. Tente `zeus ajuda` para ver os comandos."
    if _TRADER_ESTADO_MOD is None:
        return ("❌ O módulo de estado do trader não está disponível neste robô "
                "(pasta agentes/ incompleta).")
    try:
        snap = _TRADER_ESTADO_MOD.coletar_snapshot_live(
            consultar_resultados=_resultados_cache,
            posicoes_abertas=_posicoes_abertas,
            texto_posicoes=_texto_posicoes_degraus,
            hist_carregar=_hist_carregar,
            hist_espelho=_hist_restaurar_b2,
            regras_carregar=_regras_carregar,
            linha_bloqueios=_linha_bloqueios,
            ultimo_sinal_info=_ultimo_sinal_info,
            carregar_estado=carregar_estado,
            max_trades_dia=MAX_TRADES_DIA,
            max_trades_hora=MAX_TRADES_HORA)
        return _TRADER_ESTADO_MOD.responder_snapshot(snap, acao)
    except Exception as e:
        try:
            log("[Trader chat] erro ao montar estado: %s" % e)
        except Exception:
            pass
        return "❌ Não consegui montar o estado do trader agora. Tente de novo em instantes."


def _tg_trader_nl_acao(n):
    """Fallback de linguagem natural sem zeus_intencoes: devolve a acao
    de leitura do trader ou None. ``n`` ja vem normalizado por
    _assistente_normalizar (minusculas, sem acento). So as 7 acoes de
    leitura -- pedidos de ordem nunca casam aqui.

    Segunda chance no caminho normal: _assistente_responder_interno
    chama esta funcao quando o detector nao reconhece a frase (antes
    ela so rodava quando o modulo de intencoes nao carregava). Cobre
    resultados, ganhos/perdas e historico. "resultado" sozinho nao
    basta ("qual o resultado do jogo?" nao e trader): ele precisa de
    uma palavra do dominio (trade, ganhos, perdas, historico, lucro).
    O mesmo vale para "ganhei"/"perdi" ("perdi a senha" nao e trader).
    """
    if "por que" in n and "nao" in n and (
            "entrou" in n or "entra" in n or "operando" in n or "opera" in n):
        return "motivos"
    if "saldo" in n:
        return "saldo"
    if "posic" in n and ("abert" in n or "agora" in n):
        return "posicoes"
    if "ta aberto" in n or "esta aberto" in n:
        return "posicoes"
    if "trades" in n or re.search(r"\btrade\b", n):
        return "trades"
    if "ganhos" in n or "perdas" in n or "lucro" in n or "prejuizo" in n:
        return "trades"
    if "historico" in n and ("trade" in n or "trader" in n):
        return "trades"
    if "resultado" in n and ("trade" in n or "ganho" in n or "perda" in n
                             or "historico" in n or "lucro" in n
                             or "prejuizo" in n):
        return "trades"
    if ("ganhei" in n or "perdi" in n) and ("trade" in n or "trader" in n
                                            or "binance" in n or "ganhos" in n
                                            or "perdas" in n or "lucro" in n):
        return "trades"
    if "regras" in n:
        return "regras"
    if "resumo" in n and "trader" in n:
        return "resumo"
    if "diagnostico" in n:
        return "diagnostico"
    if "trader" in n and ("como esta" in n or "como ta" in n):
        return "resumo"
    return None


# ================= LOTE DE META (+10 USDT LÍQUIDOS) — PERSISTIDO EM JSON LOCAL =================
_lock_lote = threading.RLock()
_lock_envio_lote = threading.Lock()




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
    entrada_ts = ctx.get("entrada_ts") or estado.get(_k("entrada_ts", simbolo))
    duracao_min = round((saida_ts - float(entrada_ts)) / 60.0, 1) if entrada_ts else None
    motivo_saida = ctx.get("motivo") or estado.get(_k("ultimo_motivo_saida", simbolo)) or "n/d"
    feat = ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}
    stop_inicial = estado.get(_k("stop_liquido_inicial", simbolo))
    # Overshoot do stop: quanto o fechamento por STOP_LOSS passou do stop inicial (ex.: -4,35 vs -3,747
    # = 0,60). Só faz sentido para STOP_LOSS; nas demais saídas é 0. Usa o stop inicial original.
    overshoot = round(max(0.0, float(stop_inicial) - float(liquido)), 6) \
        if (str(motivo_saida).startswith("STOP_LOSS") and stop_inicial is not None) else 0.0
    trade = ({
        "id": f"{simbolo}-{int(saida_ts * 1000)}",
        "simbolo": simbolo,
        "lado": lado,
        "entrada_preco": ctx.get("entrada_preco") or estado.get(_k("entrada_preco", simbolo)),
        "saida_preco": ctx.get("saida_preco"),
        "entrada_ts": entrada_ts,
        "saida_ts": saida_ts,
        "motivo_saida": motivo_saida,
        "score": ctx.get("score") if ctx.get("score") is not None else estado.get(_k("entrada_score", simbolo)),
        "vol_ratio": ctx.get("vol_ratio") if ctx.get("vol_ratio") is not None else estado.get(_k("entrada_vol", simbolo)),
        "atr": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("atr"),
        "rsi": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("rsi"),
        "hora": (ctx.get("feat") or estado.get(_k("entrada_feat", simbolo)) or {}).get("hora"),
        "pnl_bruto": round(float(realizado), 6),
        "taxas_funding": round(float(taxas), 6),
        "liquido": round(float(liquido), 6),
        "pico_pnl": ctx.get("pico_pnl"),
        "piso": ctx.get("piso"),
        "regras_sombra": ctx.get("regras") or estado.get(_k("entrada_regras", simbolo)) or [],
        "comp": ctx.get("comp") or estado.get(_k("entrada_comp", simbolo)),
        "motivo_entrada": ctx.get("motivo_entrada") or estado.get(_k("entrada_motivo", simbolo)),
        "limiar_entrada": ctx.get("limiar_entrada") if ctx.get("limiar_entrada") is not None else estado.get(_k("entrada_limiar", simbolo)),
        "limiar_motivo": ctx.get("limiar_motivo") or estado.get(_k("entrada_limiar_motivo", simbolo)),
        "limiar_base": ctx.get("limiar_base") if ctx.get("limiar_base") is not None else estado.get(_k("entrada_limiar_base", simbolo)),
        "dist_ema200_pct": ctx.get("dist_ema200_pct") if ctx.get("dist_ema200_pct") is not None else estado.get(_k("entrada_limiar_dist", simbolo)),
        "cruz_ema200": ctx.get("cruz_ema200") if ctx.get("cruz_ema200") is not None else estado.get(_k("entrada_limiar_cruz", simbolo)),
        "atr_entrada_pct": ctx.get("atr_entrada_pct") if ctx.get("atr_entrada_pct") is not None else estado.get(_k("entrada_limiar_atr", simbolo)),
        # L3 (instrumentação P1/P6 — só registro, zero mudança em decisão):
        "ema200_1h": feat.get("ema200_1h"),  # EMA200 de 1h na entrada (habilita o teste do veto EMA200)
        "spread_pct": estado.get(_k("entrada_spread_pct", simbolo)),  # spread bid/ask na entrada (%)
        "duracao_min": duracao_min,  # duração do trade (antes só existia em licoes_trades.json)
        "taxa_entrada_usdt": ctx.get("taxa_entrada_usdt") if ctx.get("taxa_entrada_usdt") is not None else estado.get(_k("taxa_entrada_usdt", simbolo)),
        "taxa_saida_usdt": ctx.get("taxa_saida_usdt"),  # comissão de saída (fills; inclui a parcial)
        "funding_usdt": ctx.get("funding_usdt"),  # funding pago na posição (positivo = custo)
        "overshoot_usdt": overshoot,  # quanto o STOP_LOSS passou do stop inicial
        "parcial_50": bool(estado.get(_k("parcial_50_feita", simbolo))),  # L2: a parcial executou?
        "decisao_6_secoes": estado.get(_k("entrada_decisao_6_secoes", simbolo)),  # L3: formato P1–P6
    })
    # AL1 §5.2: liga o trade ao evento de cruzamento (entrada e/ou saída).
    # O evento de entrada vira cruzamento_id do trade e tem seu trade_id
    # atualizado do rótulo p/ o id real; o evento de saída (se houver)
    # ganha trade_id + decisão de saída. Tudo best-effort.
    _ev_entrada_id = estado.get(_k("entrada_cruzamento_id", simbolo))
    _ev_entrada_org = estado.get(_k("entrada_cruzamento_origem", simbolo))
    _ev_saida = _CRZ_SAIDA_PENDENTE.pop(simbolo, None)
    if _ev_entrada_id:
        trade["cruzamento_id"] = _ev_entrada_id
        trade["cruzamento_origem"] = _ev_entrada_org
        _cruzamento_atualizar_trade_id(_ev_entrada_id, trade["id"])
    if isinstance(_ev_saida, dict) and _ev_saida.get("id"):
        if not trade.get("cruzamento_id"):
            trade["cruzamento_id"] = _ev_saida.get("id")
            trade["cruzamento_origem"] = _ev_saida.get("origem")
        _cruzamento_registrar_saida(_ev_saida, trade["id"], trade.get("motivo_saida"))
    _hist_registrar(trade)       # alimenta supervisor (pausa/risk-off) e auditor
    _seguro(_limiar_registrar_entrada, trade)   # LD4: 1 registro por entrada em limiares[] (B2)
    _seguro(_limiar_kill_switch_verificar)      # LD3: média(|s|=1) <= -0,50 com n>=12 desliga R4/R5
    registrar_trade_lote(trade)  # alimenta o lote de meta
    _seguro(_regras_atualizar, trade)  # o resultado deste trade confirma ou derruba regras em sombra e descobre novas
    _seguro(_relatar_trade_telegram, trade)  # mini relatório deste trade no Telegram


# ================= AGENTES: SUPERVISOR DE DESEMPENHO + AUDITOR (aprendem com os trades REAIS) =================
_lock_hist = threading.RLock()
_hist_cache = None
_novos_desde_auditoria = 0


_hist_b2_len_conhecido = 0  # nº de trades já vistos no espelho B2 nesta sessão (guarda contra encolher o espelho)
_hist_tentou_mesclar_b2 = False  # a mescla com o B2 roda uma vez por processo, no primeiro carregamento


def _hist_restaurar_b2():
    """Lê o espelho do histórico no B2. Devolve a lista válida ou None.

    None significa "não sei": b2_baixar devolve None tanto quando o arquivo não existe quanto quando a
    leitura falhou (rede/auth). Quem chama NUNCA pode tratar None como "B2 vazio" e apagar dados.
    """
    global _hist_b2_len_conhecido
    d = _seguro(b2_baixar, HIST_B2)
    if isinstance(d, list):
        validos = [t for t in d if isinstance(t, dict)]
        _hist_b2_len_conhecido = max(_hist_b2_len_conhecido, len(validos))
        return validos
    return None


def _hist_mesclar_b2(local):
    """União por ID entre o histórico local e o espelho B2 (o local vence no conflito). Devolve a lista
    mesclada (últimos 200, por saída) ou None quando o B2 não pôde ser lido — nesse caso o local fica como está."""
    remoto = _hist_restaurar_b2()
    if remoto is None:
        return None
    por_id = {}
    sem_id = []
    for t in remoto + list(local or []):
        if isinstance(t, dict) and t.get("id"):
            por_id[t["id"]] = t  # o local vem depois na lista, então vence no conflito
        elif isinstance(t, dict):
            sem_id.append(t)
    mesclado = sorted(por_id.values(), key=lambda t: float(t.get("saida_ts") or 0))
    return (mesclado + sem_id)[-200:]


def _hist_espelhar_b2(h):
    """Espelha o histórico no B2 mesclando por ID com o que já está lá. Se a leitura do B2 falhar, NÃO
    sobrescreve o espelho quando já vimos um espelho maior nesta sessão — uma leitura falhada nunca apaga dados."""
    global _hist_b2_len_conhecido
    mesclado = _hist_mesclar_b2(h)
    if mesclado is None:
        if len(h) < _hist_b2_len_conhecido:
            log("[Supervisor] Espelho B2 não atualizado: leitura falhou e o espelho conhecido é maior; local preservado.")
            return
        _seguro(b2_salvar, HIST_B2, h)
        return
    _hist_b2_len_conhecido = max(_hist_b2_len_conhecido, len(mesclado))
    _seguro(b2_salvar, HIST_B2, mesclado)


def _hist_carregar():
    global _hist_cache, _hist_tentou_mesclar_b2
    with _lock_hist:
        if _hist_cache is None:
            try:
                with open(HISTORICO_ARQUIVO, encoding="utf-8") as f:
                    d = json.load(f)
                _hist_cache = d if isinstance(d, list) else []
            except Exception:
                _hist_cache = []
            # ANTES: o espelho B2 era só escrita — se o disco local zerasse (reinstalação), o histórico
            # voltava a zero e a descoberta de regras recomeçava do zero, mesmo com o espelho intacto.
            # Agora o primeiro carregamento mescla o B2 (por ID, local vence) e regrava o arquivo local.
            if not _hist_tentou_mesclar_b2:
                _hist_tentou_mesclar_b2 = True
                mesclado = _hist_mesclar_b2(_hist_cache)
                if mesclado is not None and len(mesclado) > len(_hist_cache):
                    _hist_cache = mesclado
                    try:
                        tmp = HISTORICO_ARQUIVO + ".tmp"
                        with open(tmp, "w", encoding="utf-8") as f:
                            json.dump(_hist_cache, f, ensure_ascii=False)
                        os.replace(tmp, HISTORICO_ARQUIVO)
                    except Exception as e:
                        log(f"[Supervisor] Histórico restaurado do B2 não gravado localmente: {e}")
                    log(f"[Supervisor] Histórico restaurado do B2: {len(_hist_cache)} trades.")
        return _hist_cache


def _hist_registrar(trade):
    """Guarda os últimos 200 trades fechados (líquido, bruto, taxas) e dispara a auditoria a cada N trades."""
    global _novos_desde_auditoria
    with _lock_hist:
        h = _hist_carregar()
        if any(t.get("id") == trade.get("id") for t in h):
            return
        h.append({k: trade.get(k) for k in ("id", "simbolo", "lado", "liquido", "pnl_bruto", "taxas_funding",
                                           "motivo_saida", "entrada_ts", "saida_ts", "score", "vol_ratio", "atr", "rsi", "hora",
                                           "entrada_preco", "saida_preco", "pico_pnl", "comp", "motivo_entrada", "piso", "regras_sombra",
                                           "limiar_entrada", "limiar_motivo", "limiar_base", "dist_ema200_pct", "cruz_ema200", "atr_entrada_pct",
                                           # L3: campos novos de instrumentação (P1/P6)
                                                           "ema200_1h", "spread_pct", "duracao_min",
                                           "taxa_entrada_usdt", "taxa_saida_usdt", "funding_usdt", "overshoot_usdt", "parcial_50",
                                           "cruzamento_id", "cruzamento_origem")})
        del h[:-200]
        try:
            tmp = HISTORICO_ARQUIVO + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(h, f, ensure_ascii=False)
            os.replace(tmp, HISTORICO_ARQUIVO)
            _seguro(_hist_espelhar_b2, h)  # mescla por ID com o espelho B2: nunca encolhe o espelho por uma leitura falhada
        except Exception as e:
            log(f"[Supervisor] Histórico não gravado: {e}")
        _novos_desde_auditoria += 1
        disparar = _novos_desde_auditoria >= AUDITORIA_A_CADA_TRADES
        if disparar:
            _novos_desde_auditoria = 0
    if disparar:
        threading.Thread(target=_auditar_desempenho, daemon=True).start()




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


def _fator_risco(saldo_usdt=None, margem_max_pct=None):
    """RISK-OFF reescalado (escada §3.5): se os ultimos RISK_OFF_JANELA trades (qualquer par) somam
    <= -1,6R, o tamanho cai para RISK_OFF_FATOR (50%) ate a sequencia se recuperar. R = 0,08% do
    saldo (normal) ou 0,30% (chamada grande, veredito com margem_max_pct > 20). A 4.684,79:
    -6,00 USDT no normal (igual ao fixo antigo), -22,48 USDT na grande. Sem saldo conhecido,
    cai no fixo legado RISK_OFF_PERDA_USDT. Nunca aumenta alem do teto de margem."""
    try:
        saldo = float(saldo_usdt) if saldo_usdt else float((_ULTIMO_SALDO or {}).get("usdt") or 0.0)
    except (TypeError, ValueError):
        saldo = 0.0
    grande = bool(margem_max_pct and float(margem_max_pct) > 20)
    r_pct = RISCO_R_GRANDE_PCT if grande else RISCO_R_PCT
    limiar = 1.6 * r_pct * saldo if saldo > 0 else float(RISK_OFF_PERDA_USDT)
    h = _hist_carregar()[-RISK_OFF_JANELA:]
    if len(h) >= RISK_OFF_JANELA and sum(_liq(t) for t in h) <= -limiar:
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


def _gate_l4_score_min():
    """Gate FECHADO da L4 (condicional E1): avalia no histórico se subir SCORE_MIN 2 -> 3 seria
    justificado — média(|score|=2) <= -0,50 E média(|score|>=3) >= +0,50, n >= 12 em cada — mas NUNCA
    muda SCORE_MIN. Devolve (condicao_satisfeita, linha): a mudança só pode ser aplicada por decisão
    humana após este gate mostrá-la satisfeita com dados suficientes. Sem histórico, 'sem dados'."""
    h = _hist_carregar()
    g2, g3 = [], []
    for t in h:
        try:
            sc = int(t.get("score"))
        except (TypeError, ValueError):
            continue
        if abs(sc) == 2:
            g2.append(float(t.get("liquido") or 0.0))
        elif abs(sc) >= 3:
            g3.append(float(t.get("liquido") or 0.0))
    if len(g2) < 12 or len(g3) < 12:
        return False, (f"Gate L4 (SCORE_MIN 2->3): FECHADO — sem dados suficientes "
                       f"(|score|=2: n={len(g2)}; |score|>=3: n={len(g3)}; precisa n>=12 cada)")
    m2 = sum(g2) / len(g2)
    m3 = sum(g3) / len(g3)
    ok = m2 <= -0.50 and m3 >= 0.50
    return ok, (f"Gate L4 (SCORE_MIN 2->3): {'CONDIÇÃO SATISFEITA — aplicar exige aprovação humana (o gate nunca muda o parâmetro sozinho)' if ok else 'FECHADO'} "
                f"(|score|=2: n={len(g2)}, média {m2:+.2f}; |score|>=3: n={len(g3)}, média {m3:+.2f}; "
                f"critério: média(2)<=-0,50 e média(3+)>=+0,50)")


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
    _aplica, linha_gate = _gate_l4_score_min()  # L4: só avalia e mostra; nunca muda SCORE_MIN
    linhas.append(linha_gate)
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
        if _ponte_trade_ativa():
            # PONTE DE TRADE (S4): o comentario do auditor vira job PT;
            # o veredito chega no poll e envia la. Sem job, envia as
            # estatisticas sem comentario (fail-open). A chave e o hash
            # das estatisticas: mesmo lote nao gera segundo job.
            _chave_aud = "auditoria:%s" % hashlib.sha1(
                texto.encode("utf-8")).hexdigest()[:12]
            _esc = _seguro(_ponte_trade_escrever, "auditoria",
                           "auditoria ultimos %d trades" % e["n"],
                           _chave_aud, prompt,
                           {"texto_estatisticas": texto, "n_trades": e["n"]})
            if _esc and _esc.get("ok"):
                log("[PonteTrade] auditoria: job %s escrito; veredito a caminho."
                    % _esc.get("job_id"))
            else:
                log("[Auditor] ponte de trade indisponível (%s); enviando sem comentário (fail-open)."
                    % ((_esc or {}).get("erro") or "sem detalhe"))
                _auditoria_enviar(texto)
            return
        try:
            comentario = chamar_ia(prompt, "", json_mode=False)
        except Exception:
            comentario = None
        if comentario:
            texto += "\n\n🧠 Auditor (IA):\n" + _recortar_em_frases(comentario, 700)
        _auditoria_enviar(texto)
    except Exception as ex:
        log(f"[Auditor] Erro: {ex}")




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
            _tg_enviar_com_voz(f"🔄 Lote #{numero} arquivado com {total:+.2f} USDT ({len(enviados)} trades). "
                            f"A meta de +{META_LOTE_USDT:.0f} USDT recomeça do zero no lote #{numero + 1}; "
                            f"o placar da banca continua mostrando a diferença real até {SALDO_INICIAL_REF:.0f}.")
            return False
        if not enviados or total < META_LOTE_USDT - 1e-9:
            return False
        assunto, texto = _montar_mensagem_meta(enviados, total, numero)
        if not _tg_enviar_com_voz(f"🎯 {assunto}\n\n{texto}"):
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
        _tg_enviar_com_voz(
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
            # Análise periódica: expiração/revalidação de regras é temporal — sem trades novos, só este
            # gancho (e o boot) a faria acontecer. A descoberta em si já roda a cada trade fechado.
            _seguro(_regras_atualizar)
            texto = montar_relatorio_de_hora_em_hora()
            enviado = _tg_enviar_com_voz(texto)
            for _ in range(3):  # reenvia (a cada 60s) se falhou, sem passar do próximo horário
                if enviado or time.time() + 60 >= proximo:
                    break
                time.sleep(60)
                enviado = _tg_enviar_com_voz(texto)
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


# ================= APRENDIZADO QUE VIRA REGRA: SOMBRA -> ATIVA -> REVALIDAÇÃO =================
# O que o robô aprende deixa de ser texto: o histórico de trades gera regras medidas ("este par+lado perde", "esta faixa
# de horário/volume/ATR perde"). Toda regra nova nasce EM SOMBRA (não bloqueia, só observa os trades que ela pegaria).
# Se a sombra confirma que continuam perdendo, a regra vira ATIVA e passa a barrar a entrada. Regra ativa expira em
# REGRA_VALIDADE_DIAS e volta para a sombra: o mercado muda e nenhuma conclusão vale para sempre.
# O espelho são os REFORÇOS: condições que pagam de verdade viram registro (nunca barram entrada) e a contagem
# de evidência (n_base) sobe a cada descoberta; expiram se não confirmarem. Promoção e descarte viram lição
# em memoria/licoes.json (PR #36) para a próxima evolução consultar o que o trader já testou.
_lock_regras = threading.RLock()
_regras_cache = None


def _regras_carregar():
    global _regras_cache
    with _lock_regras:
        if _regras_cache is None:
            d = None
            try:
                with open(REGRAS_ARQUIVO, encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                d = None
            if not (isinstance(d, dict) and isinstance(d.get("regras"), dict)):
                d = None
            # ANTES: o B2 só era consultado quando a leitura local falhava; com o arquivo local presente
            # porém vazio, as regras do B2 eram ignoradas. Agora há união por ID (o local vence no conflito).
            # Uma leitura falhada do B2 devolve None e não apaga nada; descartadas com mais de 14 dias não
            # são ressuscitadas do B2 (o ciclo normal já as teria apagado).
            remoto = _seguro(b2_baixar, REGRAS_B2)
            if isinstance(remoto, dict) and isinstance(remoto.get("regras"), dict):
                agora = time.time()
                mesclado = {}
                for rid, r in (remoto.get("regras") or {}).items():
                    if not isinstance(r, dict):
                        continue
                    if r.get("estado") == "descartada" and agora - float(r.get("descartada_ts") or 0) > 14 * 86400:
                        continue
                    mesclado[rid] = r
                mesclado.update((d or {}).get("regras") or {})
                d = {"regras": mesclado}
            _regras_cache = d if isinstance(d, dict) and isinstance(d.get("regras"), dict) else {"regras": {}}
        return _regras_cache


def _regras_salvar():
    try:
        with _lock_regras:
            d = _regras_carregar()
            tmp = REGRAS_ARQUIVO + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(tmp, REGRAS_ARQUIVO)
        _seguro(b2_salvar, REGRAS_B2, d)
    except Exception as e:
        log(f"[Regras] Arquivo não gravado: {e}")


def _condicoes(simbolo, lado, score, vol, atr, rsi, hora):
    """Condições (simples e combinadas) de um trade ou candidato: [(id, {dimensão: valor})]. Mesmo vocabulário no
    histórico e na entrada, então a regra aprendida de um é aplicada no outro."""
    L = "LONG" if lado in ("BUY", "LONG") else "SHORT"
    f = {"par": str(simbolo), "lado": L}
    try:
        if score is not None:
            f["score"] = f"score {abs(int(score))}"
        if vol is not None:
            v = float(vol)
            f["volume"] = "volume <1.2" if v < 1.2 else ("volume 1.2-1.8" if v < 1.8 else "volume >=1.8")
        if atr is not None:
            a = float(atr)
            f["atr"] = "ATR <0.25%" if a < 0.25 else ("ATR 0.25-0.5%" if a < 0.5 else "ATR >=0.5%")
        if rsi is not None:
            r = float(rsi) if L == "LONG" else 100.0 - float(rsi)  # espelhado para SHORT
            f["rsi"] = "RSI frio <55" if r < 55 else ("RSI médio 55-65" if r < 65 else "RSI quente >=65")
        if hora is not None:
            h0 = int(hora) // 6 * 6
            f["hora"] = f"UTC {h0:02d}-{h0 + 6:02d}h"
    except (TypeError, ValueError):
        pass
    out = [(f"{d}={v}", {d: v}) for d, v in f.items()]
    for a, b in (("par", "lado"), ("lado", "hora"), ("par", "hora"), ("score", "lado"), ("volume", "lado"),
                 ("atr", "lado"), ("rsi", "lado")):
        if a in f and b in f:
            out.append((f"{a}={f[a]} & {b}={f[b]}", {a: f[a], b: f[b]}))
    return out


def _desc_regra(dims):
    return " + ".join(str(v) for v in dims.values())


def _regras_descobrir(regras):
    """Procura no histórico as condições que perdem de verdade (regras) e as que pagam (reforços).

    Perdedora: amostra mínima, média negativa, poucos acertos e sinal estatístico (média / erro-padrão).
    Devolve só as piores, para a sombra não encher de regras. Vencedora: o espelho (média positiva, acerto
    alto, t positivo) — vira REFORÇO, que nunca barra entrada, só registra o que paga.

    Limiar de soma: o antigo `soma <= -3.0` fixo era incoerente com `média <= -0.20` na amostra mínima
    (12 trades a -0,20 somam -2,40 e nunca passavam). Agora a materialidade é `soma <= REGRA_SOMA_MIN`
    (-1,00 USDT no total); média, acerto e t continuam mandando. O mesmo vale para o reforço (+1,00).
    """
    h = _hist_carregar()
    if len(h) < REGRA_MIN_N:
        return [], []
    grupos = {}
    for t in h:
        for rid, dims in _condicoes(t.get("simbolo"), t.get("lado"), t.get("score"), t.get("vol_ratio"),
                                    t.get("atr"), t.get("rsi"), t.get("hora")):
            grupos.setdefault(rid, {"dims": dims, "liq": []})["liq"].append(_liq(t))
    perdedoras = []
    vencedoras = []
    for rid, g in grupos.items():
        xs = g["liq"]
        n = len(xs)
        if n < REGRA_MIN_N:
            continue
        media = sum(xs) / n
        wr = sum(1 for x in xs if x > 0) / n
        var = sum((x - media) ** 2 for x in xs) / max(1, n - 1)
        t_stat = media / (math.sqrt(var / n)) if var > 0 else (-9.0 if media < 0 else 9.0)
        soma = sum(xs)
        if media <= REGRA_MEDIA_MAX and wr <= REGRA_WINRATE_MAX and t_stat <= REGRA_T_MAX and soma <= REGRA_SOMA_MIN:
            perdedoras.append((t_stat, rid, g["dims"], n, media, wr, soma))
        elif media >= REGRA_GANHO_MIN and wr >= REGRA_WINRATE_MIN and t_stat >= REGRA_T_MIN and soma >= REGRA_SOMA_GANHO_MIN:
            vencedoras.append((t_stat, rid, g["dims"], n, media, wr, soma))
    perdedoras.sort(key=lambda x: x[0])
    vencedoras.sort(key=lambda x: -x[0])
    return perdedoras[:3], vencedoras[:3]


def _regras_atualizar(trade=None):
    """Roda a cada trade fechado, no início e a cada hora (relatório): registra o resultado da sombra,
    promove/descarta/revalida regras, descobre novas (perdedoras e reforços) e registra lições de trade
    (módulo da PR #36) quando uma regra é promovida ou descartada. Cada mudança vai para o Telegram."""
    eventos = []
    licoes_regra = []  # (tipo, snapshot) — registradas DEPOIS de soltar o lock (B2 é rede; não trava o ciclo)
    agora = time.time()
    with _lock_regras:
        regras = _regras_carregar()["regras"]
        if trade:
            for rid in trade.get("regras_sombra") or []:
                r = regras.get(rid)
                if r and r.get("estado") == "sombra":
                    r["sombra_n"] = int(r.get("sombra_n", 0)) + 1
                    r["sombra_soma"] = float(r.get("sombra_soma", 0.0)) + _liq(trade)
        perdedoras, vencedoras = _regras_descobrir(regras)
        ids_vencedores = {rid for _, rid, _, _, _, _, _ in vencedoras}
        for rid, r in list(regras.items()):
            if r["estado"] == "sombra" and r.get("sombra_n", 0) >= REGRA_SOMBRA_N:
                m = r["sombra_soma"] / r["sombra_n"]
                if m <= -0.10:
                    r.update(estado="ativa", ativada_ts=agora, valida_ate=agora + REGRA_VALIDADE_DIAS * 86400, bloqueios=0)
                    eventos.append(f"✅ Regra ATIVADA: {r['desc']}. Em sombra, {r['sombra_n']} trades dessa condição somaram "
                                   f"{r['sombra_soma']:+.2f} USDT ({m:+.2f} por trade). Passa a barrar a entrada.")
                    licoes_regra.append(("promocao", dict(r)))
                elif m >= 0.10 or r["sombra_n"] >= 2 * REGRA_SOMBRA_N:
                    r.update(estado="descartada", descartada_ts=agora)
                    eventos.append(f"🗑️ Regra DESCARTADA: {r['desc']}. Em sombra os trades dessa condição não confirmaram a perda "
                                   f"({r['sombra_soma']:+.2f} USDT em {r['sombra_n']}).")
                    licoes_regra.append(("descarte", dict(r)))
            elif r["estado"] == "ativa" and agora > float(r.get("valida_ate") or 0):
                r.update(estado="sombra", sombra_n=0, sombra_soma=0.0, revalidacoes=int(r.get("revalidacoes", 0)) + 1)
                eventos.append(f"🔁 Regra em REVALIDAÇÃO: {r['desc']} (venceu {REGRA_VALIDADE_DIAS} dias; volta para a sombra "
                               f"e só barra de novo se continuar perdendo).")
            elif r["estado"] == "reforco" and agora > float(r.get("valida_ate") or 0) and rid not in ids_vencedores:
                # Reforço vencido e sem confirmação no histórico atual: some; a descoberta recria se voltar a pagar.
                del regras[rid]
                eventos.append(f"⌛ Reforço expirado: {r['desc']} (não confirmou no histórico atual).")
        vivas = [r for r in regras.values() if r["estado"] in ("sombra", "ativa")]
        for t_stat, rid, dims, n, media, wr, soma in perdedoras:
            if len(vivas) >= REGRA_MAX_VIVAS:
                break
            ex = regras.get(rid)
            if ex and (ex["estado"] in ("sombra", "ativa") or agora - float(ex.get("descartada_ts") or 0) < 7 * 86400):
                continue
            if any((r["estado"] in ("sombra", "ativa")
                    or (r["estado"] == "descartada" and agora - float(r.get("descartada_ts") or 0) < 7 * 86400))
                   and set(r["dims"].items()) <= set(dims.items()) for r in regras.values()):
                continue  # uma regra mais simples já cobre esta (ou já foi testada e descartada há pouco)
            regras[rid] = {"id": rid, "dims": dims, "desc": _desc_regra(dims), "estado": "sombra", "criada_ts": agora,
                           "n_base": n, "media_base": round(media, 4), "wr_base": round(wr, 3), "soma_base": round(soma, 3),
                           "t_stat": round(t_stat, 2), "sombra_n": 0, "sombra_soma": 0.0, "bloqueios": 0}
            vivas.append(regras[rid])
            eventos.append(f"🧪 Nova regra EM SOMBRA: {regras[rid]['desc']}. No histórico: {n} trades, média {media:+.2f} USDT, "
                           f"acerto {wr * 100:.0f}%. Ainda não barra nada; confirmo em {REGRA_SOMBRA_N} trades reais.")
        for t_stat, rid, dims, n, media, wr, soma in vencedoras:
            ex = regras.get(rid)
            if ex and ex.get("estado") == "reforco":
                # Reforço: a contagem de evidência sobe com o histórico; renova a validade.
                ex.update(n_base=n, media_base=round(media, 4), wr_base=round(wr, 3), soma_base=round(soma, 3),
                          t_stat=round(t_stat, 2), valida_ate=agora + REGRA_VALIDADE_DIAS * 86400, atualizada_ts=agora)
                continue
            if ex:
                continue  # já existe como sombra/ativa/descartada: o lado perdedor manda; não empilha reforço em cima
            regras[rid] = {"id": rid, "dims": dims, "desc": _desc_regra(dims), "estado": "reforco", "criada_ts": agora,
                           "valida_ate": agora + REGRA_VALIDADE_DIAS * 86400,
                           "n_base": n, "media_base": round(media, 4), "wr_base": round(wr, 3), "soma_base": round(soma, 3),
                           "t_stat": round(t_stat, 2), "atualizada_ts": agora}
            eventos.append(f"💪 Reforço: {regras[rid]['desc']}. No histórico: {n} trades, média {media:+.2f} USDT, "
                           f"acerto {wr * 100:.0f}%. Não barra nada; só registra o que paga.")
        for rid in [k for k, r in regras.items() if r["estado"] == "descartada" and agora - float(r.get("descartada_ts") or 0) > 14 * 86400]:
            del regras[rid]
    if eventos or trade:
        _regras_salvar()
    for ev in eventos:
        _tg_enviar_com_voz("🧠 Aprendizado: " + ev)
    for tipo, snap in licoes_regra:
        _seguro(_registrar_licao_regra, tipo, snap)


def _registrar_licao_regra(tipo, regra):
    """Passo 3: promoção/descarte de regra vira lição em memoria/licoes.json (módulo da PR #36, consultado
    antes das propostas de evolução), para o próximo ciclo de evolução saber o que o trader já testou.
    Nunca levanta exceção; sem o módulo, não faz nada. O módulo lê o B2 de forma estrita: se a leitura
    falhar, ele devolve None em vez de sobrescrever o arquivo — uma falha de rede nunca apaga lições."""
    if _LICOES_MOD is None:
        return None
    desc = str(regra.get("desc") or "?")
    base = (f"histórico {float(regra.get('soma_base') or 0):+.2f} USDT em {int(regra.get('n_base') or 0)} trades "
            f"(acerto {float(regra.get('wr_base') or 0) * 100:.0f}%)")
    if tipo == "promocao":
        return _LICOES_MOD.registrar_licao(
            b2_get=_assistente_b2_get, b2_put=_assistente_b2_put,
            problema=f"Regra aprendida confirmada em sombra e ativada: {desc}. {base}.",
            causa_raiz=f"A condição '{desc}' perdeu de forma consistente no histórico e a sombra confirmou a perda.",
            solucao_aplicada=f"Regra ATIVA: barrar entradas com '{desc}'.",
            regra_preventiva=f"Não entrar quando a condição '{desc}' estiver presente; revalidar em {REGRA_VALIDADE_DIAS} dias.",
            origem="trader: regras aprendidas", resultado="aplicada")
    if tipo == "descarte":
        return _LICOES_MOD.registrar_licao(
            b2_get=_assistente_b2_get, b2_put=_assistente_b2_put,
            problema=f"Regra aprendida descartada após sombra: {desc}. {base}.",
            causa_raiz=f"A condição '{desc}' parecia perdedora no histórico, mas a sombra não confirmou a perda.",
            solucao_aplicada="Regra descartada: voltar a aceitar entradas com essa condição.",
            regra_preventiva=f"Não recriar regra para '{desc}' sem novo histórico (o descarte vale por 7 dias).",
            origem="trader: regras aprendidas", resultado="cancelada")
    return None


def _regras_casam_sombra(sinal, simbolo, lado):
    """Ids das regras EM SOMBRA que este candidato casa (guardados na entrada e conferidos quando o trade fecha)."""
    if not sinal:
        return []
    ids = {rid for rid, _ in _condicoes(simbolo, lado, sinal.get("score"), sinal.get("vol_ratio"), sinal.get("atr_pct"),
                                        sinal.get("rsi"), time.gmtime().tm_hour)}
    with _lock_regras:
        return [rid for rid, r in _regras_carregar()["regras"].items() if r["estado"] == "sombra" and rid in ids]


def _regras_bloqueia(sinal, simbolo=None, lado=None):
    """Regra ATIVA que casa com o candidato barra a entrada, com o motivo medido."""
    if not sinal:
        return None
    ids = {rid for rid, _ in _condicoes(simbolo, lado, sinal.get("score"), sinal.get("vol_ratio"), sinal.get("atr_pct"),
                                        sinal.get("rsi"), time.gmtime().tm_hour)}
    with _lock_regras:
        for rid, r in _regras_carregar()["regras"].items():
            if r["estado"] == "ativa" and rid in ids:
                r["bloqueios"] = int(r.get("bloqueios", 0)) + 1
                return (f"Regra aprendida: {r['desc']} perdeu {r['soma_base']:+.2f} USDT em {r['n_base']} trades "
                        f"(acerto {float(r['wr_base']) * 100:.0f}%) e a sombra confirmou ({r['sombra_soma']:+.2f} em {r['sombra_n']}).")
    return None


def _llm_veto_vale():
    """(vale, taxa_de_acerto, n). Se a auditoria dos vetos do LLM mostra que ele erra mais do que acerta, o veto dele
    deixa de barrar a entrada (continua sendo registrado e auditado) até voltar a acertar."""
    vs = [v for v in _vetos_carregar() if v.get("status") == "avaliado"][-40:]
    if len(vs) < LLM_VETO_AUDIT_MIN_N:
        return True, None, len(vs)
    taxa = sum(1 for v in vs if v.get("acertou")) / len(vs)
    return taxa >= LLM_VETO_ACERTO_MIN, taxa, len(vs)


def _linha_aprendizado():
    with _lock_regras:
        regras = list(_regras_carregar()["regras"].values())
    ativas = [r for r in regras if r["estado"] == "ativa"]
    sombra = [r for r in regras if r["estado"] == "sombra"]
    reforcos = [r for r in regras if r["estado"] == "reforco"]
    desc = [r for r in regras if r["estado"] == "descartada"]
    linha = (f"\n🧠 Aprendizado aplicado: {len(ativas)} regras ATIVAS (barram entrada) | {len(sombra)} em sombra (testando) | "
             f"{len(reforcos)} reforços (o que paga, nunca barram) | {len(desc)} descartadas | bloqueios por regra: {sum(int(r.get('bloqueios', 0)) for r in ativas)}")
    for r in ativas[:3]:
        linha += f"\n   • ATIVA: {r['desc']} ({r['soma_base']:+.2f} USDT em {r['n_base']} trades)"
    for r in sombra[:2]:
        linha += f"\n   • sombra: {r['desc']} (confirmou {r.get('sombra_n', 0)}/{REGRA_SOMBRA_N})"
    for r in reforcos[:2]:
        linha += f"\n   • reforço: {r['desc']} ({r['soma_base']:+.2f} USDT em {r['n_base']} trades)"
    vale, taxa, n = _llm_veto_vale()
    if taxa is None:
        linha += f"\n🤖 Vetos do LLM: {n}/{LLM_VETO_AUDIT_MIN_N} avaliados (ainda medindo; valem normalmente)."
    else:
        linha += (f"\n🤖 Vetos do LLM: acertaram {taxa * 100:.0f}% de {n} -> "
                  + ("valendo." if vale else "IGNORADOS (erram mais do que acertam); o sinal local decide."))
    desl = [(_liq(t) - float(t["piso"])) for t in _hist_carregar()[-40:]
            if t.get("piso") is not None and str(t.get("motivo_saida") or "").startswith(("BREAKEVEN_STOP", "STEP_TRAILING_TP", "STOP_LOSS"))]
    if desl:
        linha += f"\n🎚️ Deslize médio das saídas de proteção: {sum(desl) / len(desl):+.2f} USDT em {len(desl)} trades (negativo = fechou pior que o piso)."
    return linha


def _linha_aprendizado_moeda():
    """Linha do relatório horário com o aprendizado POR MOEDA (desempenho_moedas
    da memória comum em cache). "" sem amostra — o relatório não muda. Zero
    leituras novas no B2 (cache de 60 s)."""
    if _SENTIMENTO_MOD is None:
        return ""
    dados = _estudos_comuns_cache_get()
    if not isinstance(dados, dict) or not dados:
        return ""
    desempenho = dados.get("desempenho_moedas") or {}
    if not isinstance(desempenho, dict) or not desempenho:
        return ""
    partes = []
    for par in sorted(desempenho):
        _mult, motivo_apr = _SENTIMENTO_MOD.peso_aprendizado_moeda(par, dados)
        if motivo_apr:
            partes.append(motivo_apr)
    if not partes:
        return ""
    return "\n📊 Aprendizado por moeda: " + " | ".join(partes)


def _texto_regras():
    with _lock_regras:
        regras = sorted(_regras_carregar()["regras"].values(), key=lambda r: {"ativa": 0, "sombra": 1, "reforco": 2, "descartada": 3}.get(r["estado"], 9))
    if not regras:
        return "🧠 Ainda não há regras aprendidas (preciso de pelo menos " + str(REGRA_MIN_N) + " trades fechados por condição)."
    linhas = ["🧠 Regras aprendidas:"]
    for r in regras:
        base = f"{r['desc']} | histórico {r['soma_base']:+.2f} USDT em {r['n_base']} trades (acerto {float(r['wr_base']) * 100:.0f}%)"
        if r["estado"] == "ativa":
            vence = max(0, int((float(r.get("valida_ate") or 0) - time.time()) / 86400))
            linhas.append(f"✅ ATIVA ({int(r.get('bloqueios', 0))} bloqueios, revalida em {vence}d): {base}")
        elif r["estado"] == "sombra":
            linhas.append(f"🧪 sombra {r.get('sombra_n', 0)}/{REGRA_SOMBRA_N} ({float(r.get('sombra_soma', 0)):+.2f} USDT): {base}")
        elif r["estado"] == "reforco":
            linhas.append(f"💪 reforço ({r['soma_base']:+.2f} USDT em {r['n_base']} trades, acerto {float(r['wr_base']) * 100:.0f}%): {base} — não barra entrada")
        else:
            linhas.append(f"🗑️ descartada: {base}")
    return "\n".join(linhas)[:3800]


def _texto_vetos():
    vs = [v for v in _vetos_carregar() if v.get("status") == "avaliado"]
    pend = sum(1 for v in _vetos_carregar() if v.get("status") == "pendente")
    vale, taxa, n = _llm_veto_vale()
    if not vs:
        return f"🤖 Ainda sem vetos avaliados ({pend} aguardando {VETO_AUDIT_MIN} min para conferência)."
    ac = sum(1 for v in vs if v.get("acertou"))
    return (f"🤖 Vetos do LLM: {len(vs)} avaliados, {ac} certos ({ac * 100 // len(vs)}%), {pend} pendentes.\n"
            f"Hoje o veto dele está {'valendo' if vale else 'IGNORADO (erra mais do que acerta)'}"
            f"{'' if taxa is None else f' (acerto nos últimos {n}: {taxa * 100:.0f}%)'}.")


# ================= RELATÓRIO POR TRADE, AUDITORIA DOS VETOS DO LLM E LOTE NOVO =================
_lock_vetos = threading.RLock()
_vetos_cache = None


def _vetos_carregar():
    global _vetos_cache
    with _lock_vetos:
        if _vetos_cache is None:
            try:
                with open(VETOS_ARQUIVO, encoding="utf-8") as f:
                    d = json.load(f)
                _vetos_cache = d if isinstance(d, list) else []
            except Exception:
                _vetos_cache = []
        return _vetos_cache


def _vetos_salvar():
    try:
        tmp = VETOS_ARQUIVO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_vetos_carregar(), f, ensure_ascii=False)
        os.replace(tmp, VETOS_ARQUIVO)
    except Exception as e:
        log(f"[Vetos] Arquivo não gravado: {e}")


def _veto_registrar(simbolo, lado, preco, motivo, sinal):
    """Guarda cada veto do LLM com o preço da hora; depois o preço decide se o veto acertou."""
    with _lock_vetos:
        v = _vetos_carregar()
        v.append({"id": f"{simbolo}-{int(time.time() * 1000)}", "ts": time.time(), "simbolo": simbolo,
                  "lado": "LONG" if lado in ("BUY", "LONG") else "SHORT", "preco": float(preco or 0.0),
                  "motivo": str(motivo)[:160], "score": (sinal or {}).get("score"), "status": "pendente"})
        del v[:-300]
    _vetos_salvar()


def _vetos_avaliar():
    """Depois de VETO_AUDIT_MIN minutos confere o que o preço fez: se o movimento a favor do lado vetado não pagaria
    o custo de ida e volta, o veto acertou. A cada VETO_RESUMO_A_CADA vetos avaliados manda o resumo no Telegram."""
    agora = time.time()
    with _lock_vetos:
        lista = _vetos_carregar()
        pend = [v for v in lista if v.get("status") == "pendente" and agora - float(v.get("ts") or 0) >= VETO_AUDIT_MIN * 60]
    mudou = False
    for v in pend[:5]:
        p = _preco_atual(v["simbolo"])
        if p <= 0 or not v.get("preco"):
            continue
        mov = (p / v["preco"] - 1.0) * 100.0 * (1 if v["lado"] == "LONG" else -1)
        custo = _custo_total_taxas_pct()
        with _lock_vetos:
            v.update({"status": "avaliado", "mov_pct": round(mov, 3), "custo_pct": round(custo, 3),
                      "acertou": mov < custo, "ts_aval": agora})
        mudou = True
    if not mudou:
        return
    _vetos_salvar()
    with _lock_vetos:
        novos = [v for v in lista if v.get("status") == "avaliado" and not v.get("resumido")]
        if len(novos) < VETO_RESUMO_A_CADA:
            return
        ac = sum(1 for v in novos if v.get("acertou"))
        er = len(novos) - ac
        mov_med = sum(float(v.get("mov_pct") or 0) for v in novos) / len(novos)
        for v in novos:
            v["resumido"] = True
    _vetos_salvar()
    taxa = ac * 100 // len(novos)
    parecer = ("O LLM está ajudando: os vetos evitaram entradas que não pagariam a taxa." if taxa >= 60 else
               "O LLM está atrapalhando: boa parte do que ele vetou teria pago a taxa." if taxa < 40 else
               "O veto do LLM está neutro (acerta perto de metade).")
    _tg_enviar_com_voz(
        f"🧪 Auditoria dos vetos do LLM (últimos {len(novos)}, avaliados {VETO_AUDIT_MIN} min depois)\n"
        f"✅ Veto certo (movimento não pagaria o custo): {ac} ({taxa}%)\n"
        f"❌ Veto errado (teria pago o custo): {er}\n"
        f"📐 Movimento médio a favor do lado vetado: {mov_med:+.2f}%\n{parecer}"
    )


def _relatar_trade_telegram(trade):
    """Mensagem curta de FECHAMENTO de cada trade (regra do Danilo 10/12
    10:22): SO moeda, lucro e perda — nada mais. Sem flag: todo fechamento
    manda. Degrau/parcial/breakeven NAO passam por aqui (nao mandam)."""
    liq = float(trade.get("liquido") or 0.0)
    lucro = max(liq, 0.0)
    perda = max(-liq, 0.0)
    msg = ("%s: lucro %.2f USDT; perda %.2f USDT."
           % (trade.get("simbolo") or "?", lucro, perda))
    _tg_enviar_com_voz(msg)


def _lote_reset_baseline():
    """Uma única vez: arquiva o lote antigo e começa a contar do zero com esta versão."""
    est = carregar_estado()
    if est.get("lote_baseline_v3"):
        return
    d = _lote_carregar()
    if d.get("trades"):
        numero = int(d.get("lote_numero", 1))
        total = round(sum(float(t.get("liquido", 0) or 0) for t in d["trades"]), 6)
        try:
            try:
                with open(LOTE_HISTORICO_ARQUIVO, encoding="utf-8") as f:
                    hist = json.load(f)
            except Exception:
                hist = []
            hist.append({"lote_numero": numero, "total_liquido": total, "tipo": "reset_nova_versao",
                         "arquivado_em": int(time.time()), "trades": d["trades"]})
            with open(LOTE_HISTORICO_ARQUIVO, "w", encoding="utf-8") as f:
                json.dump(hist, f, ensure_ascii=False, indent=2)
        except Exception as e:
            log(f"[Lote] Aviso: histórico não gravado: {e}")
        _lote_salvar(_lote_padrao(numero + 1))
        _tg_enviar_com_voz(f"🔄 Lote #{numero} arquivado ({total:+.2f} USDT, {len(d['trades'])} trades) para recomeçar do zero "
                        f"com esta versão. O lote #{numero + 1} começa agora; o placar da banca segue mostrando a diferença real.")
    salvar_estado(lote_baseline_v3=True)


def rotina_trade():
    """Loop em duas velocidades (até MAX_OPEN_POSITIONS posições simultâneas, em pares diferentes):
    - Vigília rápida (posições abertas): a cada INTERVALO_VIGILIA_SEG (3s), só API leve, sem LLM.
    - Varredura contínua (enquanto houver vaga): a cada INTERVALO_VARREDURA_SEG (20s), compara os pares livres e entra no melhor.
    Após lucro volta direto à varredura; após STOP_LOSS há cooldown de 60s (em _bloqueio_entrada)."""
    global _ciclos_trade_rodados, _ultima_entrada_ts, _ultimo_alerta_ocioso
    _seguro(_lote_reset_baseline)  # lote novo (uma vez): conta só os trades desta versão
    _seguro(_regras_atualizar)     # descobre regras (em sombra) a partir do histórico que já existe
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
            _seguro(_vetos_avaliar)  # confere se os vetos antigos do LLM acertaram
            _seguro(_hold_tick)  # P1: HOLD 20% (tick 1x/15 min; escolha 1x/dia)
            if time.time() - ultimo_persist >= PERSISTIR_CONTADORES_SEG:
                ultimo_persist = time.time()
                try:
                    _persistir_contadores()
                except Exception as e:
                    log(f"[Trade] Falha ao persistir contadores: {e}")

            acao = decisao.get("acao", "WAIT")
            if acao in ("BUY", "SELL"):
                _ultima_entrada_ts = time.time()
            # P0.5 (ordem do Danilo 10/12 09:38): NENHUMA mensagem por trade/ciclo no Telegram —
            # nem o relatorio por ciclo ("Relatorio Zeus Trader"), nem o alerta de ociosidade.
            # O unico resumo e o horario curto (montar_relatorio_de_hora_em_hora); a vida do
            # trade vai no log local e no relato a CEO pela ponte (evento_trade, P0.4).
            if acao in ("BUY", "SELL") or restantes:
                espera = INTERVALO_VIGILIA_SEG  # entrou / há posição aberta: continua na vigília rápida
        except Exception as e:
            houve_erro = True
            erros_seguidos += 1
            log(f"[Trade] Erro na rotina: {e}")
            if erros_seguidos >= 3 and time.time() - ultimo_alerta_erro >= 600:
                ultimo_alerta_erro = time.time()
                _tg_enviar_com_voz(f"⚠️ Zeus com erro repetido na rotina de trade ({erros_seguidos}x): {str(e)[:300]}")
        time.sleep(espera)


# ===== ZEUS ASSISTENTE (aditivo) ============================================
# Assistente pessoal dentro do mesmo processo do trader: mesmo token,
# mesmo TELEGRAM_CHAT_ID, nenhum segredo novo. Só recebe as mensagens
# que NÃO casaram com nenhuma branch do trader (ver tratar_update).
# Regras: só PREPARA propostas de evolução e pede CONFIRMAR/CANCELAR —
# nunca aplica nada sozinho; nunca compra nada; o filtro de conteúdo
# ilegal e o banimento de compra na dark web ficam no módulo
# zeus_darkweb (via ferramentas) e NÃO são reimplementados aqui.
# Tudo é tolerante: sem os módulos agentes/, o assistente responde
# com mensagens amigáveis e o trader continua intacto.
# ============================================================================
import unicodedata

#: Temas de estudo do dia (segunda = 0 ... domingo = 6). Cópia local da
#: lista de agentes/rotina_diaria.py — usada quando a rotina não é
#: importável aqui. Os textos são os mesmos da rotina.
_ASSISTENTE_TEMAS_LOCAL = (
    "Respostas claras e diretas: como o Zeus pode responder de forma "
    "mais curta, clara e útil, sem enrolação",
    "Memória e aprendizado: como o Zeus pode lembrar melhor das "
    "preferências do usuário e aprender com as conversas",
    "Comandos no Telegram: como melhorar os comandos do Zeus no "
    "Telegram (ajuda, resumo, aprender, evoluir)",
    "Resumos e versões simples: como o Zeus pode resumir conversas e "
    "explicar as coisas de forma mais simples",
    "Busca na dark web e segurança: como melhorar a busca na dark web "
    "e proteger o usuário contra golpes e links perigosos",
    "Estabilidade e erros: como o Zeus pode falhar menos e explicar os "
    "erros de forma mais amigável quando algo dá errado",
    "Acessibilidade: como deixar as respostas do Zeus mais legíveis e "
    "fáceis de usar para todos",
)

_ASSISTENTE_TEMAS_CACHE = None
_ASSISTENTE_ORQUESTRADOR_CLS = None
_ASSISTENTE_ESTADO = None

_GROQ_URL_ASSISTENTE = "https://api.groq.com/openai/v1/chat/completions"
# Groq aposentou o llama-3.3-70b-versatile em 16/08/2026 (free/dev):
# chamadas com ele devolvem HTTP 400 model_decommissioned. Substituto
# oficial da Groq: openai/gpt-oss-120b.
_GROQ_MODEL_ASSISTENTE = "openai/gpt-oss-120b"
_NVIDIA_URL_ASSISTENTE = "https://integrate.api.nvidia.com/v1/chat/completions"
_NVIDIA_MODEL_ASSISTENTE = "nvidia/nemotron-3.5-lightning-30b-a3b"  # rapido (padrao)
_AHMIA_BUSCA_URL = "https://ahmia.fi/search/?q=teste"

_SECOES_ROTULOS_ASSISTENTE = {
    "preferencias": "preferências",
    "projetos": "projetos",
    "objetivos": "objetivos",
    "notas": "notas",
}


def _assistente_normalizar(txt):
    """Minúsculas, sem acento, espaços únicos (para casar comandos)."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(t.split())


def _assistente_agora_brasilia():
    """Agora em America/Sao_Paulo (UTC-3 fixo se zoneinfo faltar)."""
    try:
        if ZoneInfo is not None:
            return datetime.now(ZoneInfo("America/Sao_Paulo"))
    except Exception:
        pass
    return datetime.now(timezone.utc) + timedelta(hours=-3)


# ---------------------------------------------------------------------------
# B2 (reusa as funções nativas do loop) e perfil
# ---------------------------------------------------------------------------

def _assistente_b2_get(chave):
    """Adaptador b2_get(chave) -> bytes|None para carregar_perfil.

    Contrato LEGADO, mantido de propósito: qualquer falha (ausente
    ou erro) vira None. Lembretes (``zeus_rotina_forte``) e lições
    (``zeus_licoes``) tratam QUALQUER exceção do b2_get como erro,
    e o arquivo ausente é o caso normal deles (primeiro lembrete /
    primeira lição) — levantar FileNotFoundError aqui transformaria
    "ainda não há nada" em "não consegui ler". Quem precisa
    distinguir "ausente" de "erro" usa ``_assistente_b2_get_estrito``
    (fix SALVAR, §8.1).
    """
    # REGRA B2 (B2): portão de leitura no adaptador injetado nos módulos
    # de agentes (lembretes, alertas, lições, fontes...). Recusa = None,
    # o contrato legado de "não consegui ler".
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(chave)
        if not _ok:
            log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (chave, _motivo))
            return None
    except Exception:
        pass
    try:
        dados = b2_baixar(chave)
    except Exception:
        return None
    if dados is None:
        return None
    try:
        return json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except Exception:
        return None


def _assistente_b2_get_estrito(chave):
    """Adaptador b2_get(chave) -> bytes, ESTRITO (fix SALVAR, §8.1).

    Mesmo contrato da PR #72 no app (``zf_b2_get_v2``): chave
    ausente -> levanta ``FileNotFoundError``; erro de leitura ->
    levanta ``_B2ErroLeitura`` (``.estado`` = "sem_credenciais" |
    "erro"); ok -> bytes. É o adaptador do caminho SALVAR/
    DESCARTAR (``resolver_pendente``/``registrar_fato`` em
    ``zeus_curiosidade``), que precisa distinguir "não existe" de
    "não sei" — sem isso nada acima consegue distinguir.
    """
    estado, dados = _b2_baixar_detalhado(chave)
    if estado == "ok":
        try:
            return json.dumps(dados, ensure_ascii=False).encode("utf-8")
        except Exception:
            raise _B2ErroLeitura("erro", "falha ao serializar %s" % chave)
    if estado == "ausente":
        raise FileNotFoundError("Arquivo nao encontrado no cofre B2: %s" % chave)
    raise _B2ErroLeitura(estado, "falha ao ler %s no B2: %s" % (chave, estado))


_CEREBRO_SKILLS_CACHE = {"dados": None, "ts": 0}

_SEMENTES_GARANTIDAS_BOT = False


def _cerebro_garantir_sementes_bot():
    """Instala 1x por processo as sementes que faltarem no registro
    (editar_foto, fazer_marketing). O registro do B2 ja existia sem
    elas e instalar_sementes so escrevia quando estava vazio. Roda
    no primeiro despacho skill-first; nunca levanta."""
    global _SEMENTES_GARANTIDAS_BOT
    if _SEMENTES_GARANTIDAS_BOT:
        return
    _SEMENTES_GARANTIDAS_BOT = True
    try:
        if _CEREBRO_SKILLS_MOD is None:
            return
        n = _CEREBRO_SKILLS_MOD.instalar_sementes(
            _assistente_b2_get, _assistente_b2_put,
            cache=_CEREBRO_SKILLS_CACHE)
        if n:
            log("[Cerebro] Sementes instaladas: %d" % n)
    except Exception as exc:
        log("[Cerebro] Sementes falharam: %s" % exc)


def _executores_cerebro_bot(chat_id=None):
    """Executores de midia do bot (Gemini + Pollinations + HF; Wan em
    2o plano; edicao de foto; marketing). O app usa
    make_image/make_video; o bot nao tinha geracao de midia (zero
    ocorrencias em bot_telegram_loop.py) nem sendPhoto -- por isso os
    executores e o envio vivem aqui, nao no modulo puro.
    ``chat_id``: o chat que pediu (para os jobs em 2o plano saberem
    onde entregar o video/foto editada).
    """
    import requests as _rq

    def _img_gemini(pedido, skill):
        # GEMINI-MIDIA: Nano Banana centralizado em
        # agentes/zeus_gemini_midia (free tier; 429 vira limite
        # marcado no erro — a geracao cai para Pollinations/HF).
        if _GEMINI_MIDIA_MOD is None:
            return {"ok": False, "erro": "sem modulo zeus_gemini_midia"}
        _ch = (GEMINI_KEY or os.getenv("GEMINI_API_KEY", "") or "").strip()
        _modelo = (os.getenv("GEMINI_IMAGE_MODEL", "") or
                   "gemini-2.5-flash-image")
        res = _GEMINI_MIDIA_MOD.gerar_imagem(_ch, pedido,
                                             modelo=_modelo, timeout=120)
        if res.get("ok"):
            return {"ok": True, "midia": res["midia"], "mime": "image/png",
                    "texto": "", "fonte": "gemini"}
        return {"ok": False, "erro": res.get("erro") or "gemini falhou"}

    def _img_pollinations(pedido, skill):
        try:
            import urllib.parse as _up
            url = ("https://image.pollinations.ai/prompt/%s?width=1024"
                   "&height=1024&nologo=true" % _up.quote(pedido or ""))
            r = _rq.get(url, timeout=(5, 120))
            if r.status_code == 200 and r.content:
                return {"ok": True, "midia": r.content, "mime": "image/png",
                        "texto": "", "fonte": "pollinations"}
            return {"ok": False, "erro": "pollinations: %s" % r.status_code}
        except Exception as exc:
            return {"ok": False, "erro": str(exc)[:200]}

    def _img_hf(pedido, skill):
        chave = (os.getenv("HUGGINGFACE_API_KEY", "") or "").strip()
        if not chave:
            return {"ok": False, "erro": "sem HUGGINGFACE_API_KEY"}
        try:
            from huggingface_hub import InferenceClient
            client = InferenceClient(api_key=chave, timeout=120)
            data = client.text_to_image(pedido or "",
                                        model="black-forest-labs/FLUX.1-schnell")
            import io as _io
            buf = _io.BytesIO()
            data.save(buf, format="PNG")
            return {"ok": True, "midia": buf.getvalue(), "mime": "image/png",
                    "texto": "", "fonte": "flux"}
        except Exception as exc:
            return {"ok": False, "erro": str(exc)[:200]}

    def _imagem(pedido, skill):
        # Ordem de quem funciona primeiro: Gemini, Pollinations sem
        # chave, HF. Cada um pula rapido quando esta sem chave.
        # IMAGEM-NATURAL (item 6): o erro guarda a causa real de cada
        # provedor e a explica em linguagem plaina, em vez da string
        # fixa "falhou nos provedores".
        _erros_img = []
        for fn in (_img_gemini, _img_pollinations, _img_hf):
            res = fn(pedido, skill)
            if res.get("ok"):
                return res
            if res.get("erro"):
                # Com o nome do provedor: o explicador nomeia a causa
                # certa (o 429 e do Gemini, nao do HF sem chave).
                _nome_img = {"_img_gemini": "gemini",
                             "_img_pollinations": "pollinations",
                             "_img_hf": "huggingface"}.get(
                                 getattr(fn, "__name__", ""), "provedor")
                _erros_img.append("%s: %s" % (_nome_img, res["erro"]))
        _bruto_img = " | ".join(_erros_img)[:300]
        if _IMAGEM_NATURAL_MOD is not None:
            try:
                return {"ok": False,
                        "erro": _IMAGEM_NATURAL_MOD.mensagem_falha_midia(
                            _bruto_img or "geracao de imagem falhou",
                            "gerar")}
            except Exception:
                pass
        return {"ok": False, "erro": "geracao de imagem falhou nos provedores"}

    def _video(pedido, skill):
        # Video em SEGUNDO PLANO: o Wan demora minutos e nao pode
        # travar o loop de polling. O job entrega com sendVideo
        # quando pronto (ver _tg_foto_executar / _bot_video_gerar).
        # Sem foto de entrada, gera do texto; com foto pendente no
        # chat, anima a foto.
        _dest = str(chat_id or TG_CHAT_ID or "")
        _pend = _FOTO_PENDENTE.get(_dest) or {}
        _foto = _pend.get("bytes")
        _job = _VIDEO_JOBS.get(_dest)
        if _job and _job.get("status") == "gerando":
            return {"ok": False,
                    "erro": "ja estou gerando um video — espera ele ficar pronto"}
        _VIDEO_JOBS[_dest] = {"status": "gerando", "ts": time.time()}
        _img_inicial = _foto
        # Sem foto pendente: gera do texto; com foto: foto->video.
        try:
            _tg_enviar_com_voz(
                "🎬 Gerando o vídeo... pode levar alguns minutos. Te aviso "
                "aqui quando ficar pronto.", chat_id=_dest)
        except Exception:
            pass

        def _rodar():
            try:
                video, vlog = _bot_video_gerar(pedido, _img_inicial)
            except Exception as e:
                video, vlog = None, ["❌ Vídeo: %s" % e]
            _VIDEO_JOBS[_dest] = {"status": "pronto" if video else "erro",
                                  "ts": time.time()}
            _catalogo_registrar_bot(
                "midia:video", bool(video),
                descricao="video no Telegram (texto/foto)",
                tags=["midia", "video", "telegram"])
            if video and len(video) > _MIDIA_TG_LIMITE_MB * 1024 * 1024:
                _tg_enviar_com_voz(
                    "❌ O vídeo ficou com %.1f MB, acima do limite de "
                    "%d MB do Telegram — não consegui enviar."
                    % (len(video) / 1048576.0, _MIDIA_TG_LIMITE_MB),
                    chat_id=_dest)
                return
            if video:
                _FOTO_PENDENTE.pop(_dest, None)
                _tg_enviar_midia(video, "video/mp4", _dest)
                _tg_enviar_com_voz("✅ Vídeo pronto — enviei acima.",
                                   chat_id=_dest)
            else:
                _tg_enviar_com_voz(
                    "❌ Não consegui gerar o vídeo. "
                    + " | ".join((vlog or [])[-2:]), chat_id=_dest)

        threading.Thread(target=_rodar, daemon=True).start()
        return {"ok": True, "midia": None, "mime": "video/mp4",
                "texto": ("🎬 Gerando o vídeo em segundo plano — te aviso "
                          "aqui quando ficar pronto."),
                "fonte": "wan-bg"}

    def _buscar_web(pedido, skill):
        # IMAGEM-NATURAL (item 6): busca a imagem na internet (foto
        # real, nao gerada) — Openverse, com Wikimedia de fallback.
        # Sem o modulo, indisponivel (o resolver nao roteia para ca).
        if _IMAGEM_NATURAL_MOD is None:
            return {"ok": False, "erro": "busca de imagem indisponivel"}
        try:
            _consulta = _IMAGEM_NATURAL_MOD.extrair_consulta_busca(pedido)
        except Exception:
            _consulta = pedido
        try:
            _res_busca = _IMAGEM_NATURAL_MOD.buscar_imagem_web(_consulta)
        except Exception as exc:
            _res_busca = {"ok": False, "erro": str(exc)[:200]}
        if not _res_busca.get("ok"):
            try:
                _msg = _IMAGEM_NATURAL_MOD.mensagem_falha_midia(
                    _res_busca.get("erro") or "busca falhou", "buscar_web")
            except Exception:
                _msg = "não achei imagem na internet para isso"
            return {"ok": False, "erro": _msg}
        _urls = [i.get("url") for i in (_res_busca.get("imagens") or [])
                 if i.get("url")]
        try:
            _bytes, _mime, _url = _IMAGEM_NATURAL_MOD.baixar_imagem_valida(
                _urls)
        except Exception as exc:
            _bytes, _mime, _url = None, None, str(exc)[:200]
        if not _bytes:
            try:
                _msg = _IMAGEM_NATURAL_MOD.mensagem_falha_midia(
                    "busca sem imagem valida", "buscar_web")
            except Exception:
                _msg = "achei links mas nenhum trouxe uma foto válida"
            return {"ok": False, "erro": _msg}
        _titulo = ""
        for _item in (_res_busca.get("imagens") or []):
            if _item.get("url") == _url:
                _titulo = _item.get("titulo") or ""
                break
        return {"ok": True, "midia": _bytes, "mime": _mime or "image/jpeg",
                "texto": ("🔍 Achei na internet%s."
                          % (": " + _titulo[:80] if _titulo else "")),
                "fonte": "buscar_web:" + (_res_busca.get("fonte") or "web")}

    def _editar(pedido, skill):
        # Foto pendente neste chat (mandada antes ou junto). Sem ela,
        # erro honesto pedindo a foto -- nunca inventa edicao.
        _dest = str(chat_id or TG_CHAT_ID or "")
        _pend = _FOTO_PENDENTE.get(_dest) or {}
        _foto = _pend.get("bytes")
        if not _foto:
            return {"ok": False,
                    "erro": ("sem foto — envia uma foto com a legenda do "
                             "que fazer com ela")}
        res = _bot_editar_foto(_foto, pedido)
        if res.get("ok"):
            _FOTO_PENDENTE.pop(_dest, None)
        return res

    def _marketing(pedido, skill):
        # Pesquisa + copy curta (LLM do bot) + imagem. Texto e midia
        # vao juntos: o despacho entrega os dois.
        try:
            texto_web, _urls = buscar_web(pedido, retornar_urls=True)
        except Exception:
            texto_web = ""
        copy_txt = ""
        try:
            copy_txt = _assistente_llm_fn(
                "Escreva um post de marketing curto em portugues (ate 5 "
                "linhas, com chamada forte e 3 hashtags) para: %s\n\n"
                "Fatos da web:\n%s" % (pedido, (texto_web or "")[:2000]),
                "redator de marketing") or ""
        except Exception:
            copy_txt = ""
        img = _imagem(pedido, skill)
        if not img.get("ok"):
            return {"ok": False,
                    "erro": img.get("erro") or "sem imagem",
                    "texto": (copy_txt or texto_web or "")[:1500]}
        return {"ok": True, "midia": img.get("midia"), "mime": "image/png",
                "texto": (copy_txt or texto_web or "")[:1500],
                "fonte": "bot:marketing"}

    return {"midia:imagem": _imagem, "midia:video": _video,
            "midia:editar": _editar, "midia:marketing": _marketing,
            "midia:buscar_web": _buscar_web}


def _buscar_web_cerebro(pedido):
    """Adaptador buscar_web -> {"texto", "urls"} para o resolver."""
    try:
        texto, urls = buscar_web(pedido, retornar_urls=True, uso="criador")
        return {"texto": texto, "urls": urls or []}
    except Exception:
        return {"texto": "", "urls": []}

def _assistente_b2_put(chave, dados_bytes):
    """Adaptador b2_put(chave, bytes) -> bool para salvar_perfil."""
    try:
        if isinstance(dados_bytes, (bytes, bytearray)):
            dados_bytes = bytes(dados_bytes).decode("utf-8")
        dados = json.loads(dados_bytes)
    except Exception:
        return False
    if chave == GRUPO_ESTUDOS_B2 and isinstance(dados, dict):
        # LEQUE-R2 (2a correcao, B1 persistente): TODA escrita de
        # estudos_mercado.json passa pelo helper — um PUT de dict
        # parcial (so {leque}) no B2 durante a pane apagaria as
        # demais chaves da copia pre-06:03. O portao aqui cobre
        # definir_vaga_b2 (todas as rotacoes) E registrar_cruzamento
        # sem tocar no modulo de sentimento.
        return bool(_estudos_salvar(chave, dados))
    try:
        return bool(b2_salvar(chave, dados))
    except Exception:
        return False


def _assistente_carregar_perfil():
    """Perfil do B2 (ou cache local/vazio). None se o módulo faltar."""
    if _PERFIL_MOD is None:
        return None
    try:
        return _PERFIL_MOD.carregar_perfil(b2_get=_assistente_b2_get)
    except Exception:
        return None


def _assistente_salvar_perfil(perfil):
    """Salva o perfil (B2 + cache local). Nunca levanta exceção."""
    if _PERFIL_MOD is None:
        return False
    try:
        return bool(_PERFIL_MOD.salvar_perfil(perfil, b2_put=_assistente_b2_put))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# LLM (NVIDIA primeiro, Groq como fallback — direto via HTTP, mesmo padrão de agentes/rotina_diaria.py)
# ---------------------------------------------------------------------------

def _assistente_chamar_groq(prompt, system=None, historico=None):
    """Groq (openai/gpt-oss-120b). Devolve (ok, texto).

    `historico`: lista de {"role": "user"|"assistant", "content": str}
    com os turnos anteriores do chat (correção 2026-12-11) — vai entre
    o system e a pergunta atual. None = comportamento antigo."""
    chave = (GROQ_KEY or os.getenv("GROQ_API_KEY", "") or "").strip()
    if not chave:
        return False, ""
    try:
        resp = requests.post(
            _GROQ_URL_ASSISTENTE,
            headers={"Authorization": "Bearer %s" % chave,
                     "Content-Type": "application/json"},
            json={
                "model": _GROQ_MODEL_ASSISTENTE,
                "messages": (
                    [{"role": "system",
                      "content": system or "Você é o Zeus, deus do Monte Olimpo, assistente pessoal do Danilo. Responda sempre em português do Brasil, de forma direta. Nunca minta em resposta objetiva: se não souber o dado, diga que não sabe."}]
                    + (historico or [])
                    + [{"role": "user", "content": prompt}]
                ),
                "temperature": 0.4,
                # gpt-oss é modelo de raciocínio: os tokens de raciocínio
                # oculto descontam do mesmo teto (ver app.py); 4096 dá
                # margem para a resposta visível não ser cortada.
                "max_tokens": 4096,
            },
            timeout=60,
        )
    except Exception:
        return False, ""
    if resp.status_code != 200:
        return False, ""
    try:
        texto = (resp.json()["choices"][0]["message"].get("content") or "").strip()
    except Exception:
        return False, ""
    return True, texto



def _assistente_chamar_nvidia(prompt, system=None, historico=None):
    """NVIDIA (nemotron-3.5-lightning-30b-a3b, rapido). Devolve (ok, texto).

    `historico`: como em _assistente_chamar_groq (correção 2026-12-11)."""
    chave = (NVIDIA_KEY or os.getenv("NVIDIA_API_KEY", "")
             or os.getenv("NVIDIA_NIM_API_KEY", "") or "").strip()
    if not chave:
        return False, ""
    try:
        resp = requests.post(
            _NVIDIA_URL_ASSISTENTE,
            headers={"Authorization": "Bearer %s" % chave,
                     "Content-Type": "application/json"},
            json={
                "model": _NVIDIA_MODEL_ASSISTENTE,
                "messages": (
                    [{"role": "system",
                      "content": system or "Você é o Zeus, deus do Monte Olimpo, assistente pessoal do Danilo. Responda sempre em português do Brasil, de forma direta. Nunca minta em resposta objetiva: se não souber o dado, diga que não sabe."}]
                    + (historico or [])
                    + [{"role": "user", "content": prompt}]
                ),
                "temperature": 0.4,
                "max_tokens": 1200,
            },
            timeout=60,
        )
    except Exception:
        return False, ""
    if resp.status_code != 200:
        return False, ""
    try:
        texto = (resp.json()["choices"][0]["message"].get("content") or "").strip()
    except Exception:
        return False, ""
    return True, texto


def _assistente_llm_fn(prompt, papel):
    """Adaptador llm_fn(prompt, papel) -> texto para o orquestrador."""
    ok, texto = _assistente_chamar_nvidia(
        prompt,
        system="Você é o Zeus. Papel: %s. Responda em português do Brasil." % papel,
    )
    if ok and texto:
        return texto
    ok, texto = _assistente_chamar_groq(
        prompt,
        system="Você é o Zeus. Papel: %s. Responda em português do Brasil." % papel,
    )
    if ok and texto:
        return texto
    if _LOCAL_MOD is not None:
        try:
            texto_local = _LOCAL_MOD.chamar_ollama(prompt)
        except Exception:
            texto_local = None
        if texto_local:
            return texto_local
    return ""


# ---------------------------------------------------------------------------
# Temas, Ahmia, fatos e propostas (resumo da manhã)
# ---------------------------------------------------------------------------

def _assistente_temas():
    """TEMAS[weekday] da rotina_diaria se importável, senão a cópia local."""
    global _ASSISTENTE_TEMAS_CACHE
    if _ASSISTENTE_TEMAS_CACHE:
        return _ASSISTENTE_TEMAS_CACHE
    temas = None
    try:
        import rotina_diaria as _rot
        temas = getattr(_rot, "TEMAS", None)
    except Exception:
        temas = None
    if not temas or len(temas) < 7:
        temas = _ASSISTENTE_TEMAS_LOCAL
    _ASSISTENTE_TEMAS_CACHE = tuple(temas)
    return _ASSISTENTE_TEMAS_CACHE


def _assistente_status_ahmia():
    """Checagem leve do índice Ahmia: 200 -> respondendo, resto -> fora do ar."""
    try:
        r = requests.get(_AHMIA_BUSCA_URL, timeout=10)
        return "respondendo" if r.status_code == 200 else "fora do ar"
    except Exception:
        return "fora do ar"


def _assistente_fatos_recentes():
    """Contagem de fatos em memoria/fatos.json no B2; None se indisponível."""
    try:
        dados = b2_baixar("memoria/fatos.json")
    except Exception:
        return None
    if isinstance(dados, list):
        return len(dados)
    if isinstance(dados, dict):
        return len(dados.get("fatos") or [])
    return None


# Resposta direta da memória (sem LLM): mesmo limiar do Streamlit
# (LIMIAR_DIRETA = 0.88 em zeus_acoes.py). Só pergunta quase idêntica à
# guardada dispensa a LLM. O bot NÃO pode importar zeus_acoes (ele importa
# Streamlit, inexistente no host): a similaridade vem de
# auto_aprendizado._similaridade (só biblioteca padrão) e a lista de
# informação fresca é cópia local da de zeus_acoes.py.
_ASSISTENTE_LIMIAR_DIRETA = 0.88

_ASSISTENTE_PALAVRAS_INFO_FRESCA = {
    "preco", "cotacao", "dolar", "hoje", "agora", "atual", "atualizado",
    "atualizada", "noticia", "noticias", "ultimo", "ultima", "recente",
    "recentes", "clima", "previsao", "resultado", "placar", "ao vivo",
    "nesse momento", "neste momento", "quanto custa", "quanto esta",
    "quanto ta", "selic", "ipca",
}


def _assistente_eh_info_fresca(texto):
    """True se a pergunta pede dado atual (preço, notícia, clima...)."""
    # Normalização própria (minúsculas, sem acento, pontuação -> espaço):
    # _assistente_normalizar mantém a pontuação, e "clima?" não casaria
    # com " clima " — por isso o tratamento aqui, igual a zeus_acoes._norm.
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = " " + re.sub(r"[^a-z0-9\s]", " ", t) + " "
    return any((" " + g + " ") in t or t.startswith(g + " ") or t.endswith(" " + g)
               for g in _ASSISTENTE_PALAVRAS_INFO_FRESCA)


def _assistente_resposta_direta_memoria(texto):
    """Resposta direta da memória (sem LLM). Devolve str ou None.

    Regras: mesma fórmula de similaridade do Streamlit (0,5 Jaccard +
    0,5 SequenceMatcher, sem stopwords), só contra a pergunta_chave ("p"),
    limiar 0.88, pula fatos p == r, não dispara para informação fresca.
    """
    if not (texto or "").strip():
        return None
    if _assistente_eh_info_fresca(texto):
        return None
    try:
        from auto_aprendizado import _similaridade as _sim_mem
    except Exception:
        _sim_mem = None
    if _sim_mem is None:
        return None
    try:
        dados = b2_baixar("memoria/fatos.json")
    except Exception:
        return None
    fatos = dados if isinstance(dados, list) else []
    melhor, s_melhor = None, 0.0
    for f in fatos:
        if not isinstance(f, dict):
            continue
        if f.get("p") == f.get("r"):
            continue
        s = _sim_mem(texto, f.get("p", ""))
        if s > s_melhor:
            melhor, s_melhor = f, s
    if melhor and s_melhor >= _ASSISTENTE_LIMIAR_DIRETA:
        return str(melhor.get("r") or "") + "\n\n🧠 respondi direto da memória"
    return None


def _assistente_propostas_pendentes():
    """Propostas com status pendente (propostas.json na raiz ou em agentes/)."""
    pendentes = []
    vistos = set()
    caminhos = (
        os.path.join(os.getcwd(), "propostas.json"),
        os.path.join(_ASSISTENTE_DIR, "propostas.json"),
        os.path.join(_ASSISTENTE_DIR, "agentes", "propostas.json"),
    )
    for caminho in caminhos:
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except Exception:
            continue
        lista = dados if isinstance(dados, list) else (dados.get("propostas") or [])
        for p in lista:
            if (isinstance(p, dict) and p.get("status") == "pendente"
                    and p.get("id") not in vistos):
                vistos.add(p.get("id"))
                pendentes.append(p)
    return pendentes


def _assistente_propostas_listar():
    """Lista as propostas pendentes (mesmo texto do ramo exato).

    Usado pelo ramo exato ("propostas") e pelo ramo do detector
    ("tem alguma proposta?"): a mesma listagem nos dois caminhos.
    So leitura; nunca inventa proposta.
    """
    pendentes = _assistente_propostas_pendentes()
    if not pendentes:
        return "📬 Nenhuma proposta pendente no momento."
    linhas = ["📬 Propostas pendentes:"]
    for p in pendentes:
        linhas.append("• %s — %s" % (p.get("id", "?"), p.get("titulo", "?")))
    linhas.append("")
    linhas.append("Toque em ✅ Sim / ❌ Não na mensagem da proposta, ou responda CONFIRMAR <id> / CANCELAR <id>.")
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Rotina forte: lembretes, noticias no briefing, resumo da noite,
# pesquisa profunda (agentes/zeus_rotina_forte.py)
# ---------------------------------------------------------------------------

_NOTICIAS_CACHE = {"ts": 0.0, "linhas": []}


def _assistente_b2_existe(chave):
    """True se o arquivo existe no B2 (via listagem). False tambem quando
    a listagem falha — o modulo distingue erro de ausencia e nunca apaga
    nada por causa disso."""
    try:
        arquivos = b2_listar(chave)
    except Exception:
        return False
    try:
        return any((a or {}).get("fileName") == chave for a in (arquivos or []))
    except Exception:
        return False


def _assistente_lembrete_criar(texto):
    """Cria um lembrete ("me lembra as 15h de..."). Devolve a confirmacao
    (ou a pergunta / o erro honesto). Nunca levanta."""
    if _ROTINA_FORTE_MOD is None:
        return ("Ainda não consigo criar lembretes aqui "
                "(módulo de rotina indisponível).")
    try:
        _status, msg, _novo = _ROTINA_FORTE_MOD.criar_lembrete(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, texto=texto,
            agora=_assistente_agora_brasilia())
        _lembretes_cache["ts"] = 0.0  # REGRA B2 (E-10b): invalidar o cache
        return msg
    except Exception as exc:
        try:
            log("[RotinaForte] erro ao criar lembrete: %s" % exc)
        except Exception:
            pass
        return "Não consegui criar o lembrete agora. Tenta de novo em um minuto."


def _assistente_lembrete_listar():
    """Lista os lembretes ativos. Nunca levanta."""
    if _ROTINA_FORTE_MOD is None:
        return ("Ainda não consigo ver seus lembretes aqui "
                "(módulo de rotina indisponível).")
    try:
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
            _ttl_lembretes = _b2_ttl("memoria/lembretes.json")
        except Exception:
            _ttl_lembretes = 300
        _agora_cache = time.time()
        if (_lembretes_cache.get("lista") is not None
                and _agora_cache - _lembretes_cache.get("ts", 0) < _ttl_lembretes):
            lembretes, erro = _lembretes_cache["lista"], False
        else:
            lembretes, erro = _ROTINA_FORTE_MOD.carregar_lembretes(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe)
            if not erro:
                _lembretes_cache["ts"] = _agora_cache
                _lembretes_cache["lista"] = lembretes
    except Exception:
        return "Não consegui ler seus lembretes no B2 agora. Tenta de novo em um minuto."
    if erro:
        return "Não consegui ler seus lembretes no B2 agora. Tenta de novo em um minuto."
    try:
        return _ROTINA_FORTE_MOD.listar_lembretes_texto(
            lembretes, agora=_assistente_agora_brasilia())
    except Exception:
        return "Não consegui listar seus lembretes agora."


def _assistente_lembrete_cancelar(texto, argumento):
    """Cancela um lembrete por horario ("15h") ou por trecho do texto.
    Nunca levanta."""
    if _ROTINA_FORTE_MOD is None:
        return ("Ainda não consigo cancelar lembretes aqui "
                "(módulo de rotina indisponível).")
    try:
        _status, msg = _ROTINA_FORTE_MOD.cancelar_lembrete(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, alvo=argumento or texto,
            agora=_assistente_agora_brasilia())
        _lembretes_cache["ts"] = 0.0  # REGRA B2 (E-10b): invalidar o cache
        return msg
    except Exception as exc:
        try:
            log("[RotinaForte] erro ao cancelar lembrete: %s" % exc)
        except Exception:
            pass
        return "Não consegui cancelar o lembrete agora. Tenta de novo em um minuto."


_GOOGLE_REDIRECT_URI = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"
_GOOGLE_SESSOES = {}  # chat_id -> {"ultimos_emails": [...], "codigo_evento": ...}
_GOOGLE_ROTEADOR = None

def _assistente_google_clientes():
    """Monta os clientes uma vez (lazy). None se indisponível."""
    global _GOOGLE_ROTEADOR
    if _GOOGLE_ROTEADOR is not None:
        return _GOOGLE_ROTEADOR
    if not _GOOGLE_OK:
        return None
    auth = _GoogleAuth(os.getenv, _assistente_b2_get, _assistente_b2_put)
    # B3: o flag tem que chegar ao access_token — sem ele o retry de
    # 401 devolveria o mesmo token recusado.
    provedor = lambda forcar=False: auth.access_token(forcar_refresh=forcar)
    gmail = _GoogleGmail(provedor)
    cal = _GoogleCal(provedor)
    _GOOGLE_ROTEADOR = _GOOGLE_CHAT_MOD.RoteadorGoogle(
        auth, gmail, cal, redirect_uri=_GOOGLE_REDIRECT_URI)
    return _GOOGLE_ROTEADOR

def _assistente_google_responder(texto, chat_id):
    """Roteia um pedido de Gmail/agenda. Devolve o texto da resposta;
    a voz sai pelo caminho normal (_tg_responder_com_voz) usando o
    resumo 'voz' do roteador (<= 600 caracteres)."""
    rot = _assistente_google_clientes()
    if rot is None:
        return ("O Google ainda não está ligado aqui "
                "(módulo indisponível).")
    sessao = _GOOGLE_SESSOES.setdefault(chat_id, {})
    res = rot.responder(texto, sessao)
    if res is None:
        return None  # não era pedido de Google; segue o fluxo normal
    return res["texto"]


def _assistente_gasto_anotar(texto):
    """Anota um gasto ("anota R$ 45 no mercado"). Devolve a confirmacao
    (ou a pergunta / o erro honesto). Nunca levanta."""
    if _GASTOS_MOD is None:
        return ("Ainda não consigo anotar gastos aqui "
                "(módulo de gastos indisponível).")
    try:
        _ok, msg = _GASTOS_MOD.anotar_gasto(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, texto=texto,
            agora=_assistente_agora_brasilia(), origem="telegram")
        return msg
    except Exception as exc:
        try:
            log("[Gastos] erro ao anotar gasto: %s" % exc)
        except Exception:
            pass
        return "Não consegui anotar o gasto agora. Tenta de novo em um minuto."


def _assistente_gasto_consultar(texto):
    """Consulta gastos ("quanto gastei essa semana?"). Devolve o total
    do periodo (+ quebra por categoria). Nunca levanta."""
    if _GASTOS_MOD is None:
        return ("Ainda não consigo consultar gastos aqui "
                "(módulo de gastos indisponível).")
    try:
        _ok, msg = _GASTOS_MOD.consultar_gastos(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            texto=texto, agora=_assistente_agora_brasilia())
        return msg
    except Exception as exc:
        try:
            log("[Gastos] erro ao consultar gastos: %s" % exc)
        except Exception:
            pass
        return "Não consegui consultar seus gastos agora. Tenta de novo em um minuto."


def _assistente_estoque_responder(texto):
    """Controle de material ("usei 30 metros de cabo drop",
    "chegaram 10 roteadores", "quanto de cabo eu tenho?"). Devolve a
    resposta ou None se nao for estoque (fluxo normal segue)."""
    if _ESTOQUE_MOD is None:
        return None
    try:
        parsed = _ESTOQUE_MOD.parse_estoque(texto)
        if parsed is None:
            return None
        if parsed["acao"] in ("entrada", "saida"):
            _ok, msg = _ESTOQUE_MOD.movimentar_estoque(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
                b2_put=_assistente_b2_put, texto=texto,
                agora=_assistente_agora_brasilia(), origem="telegram")
        else:
            _ok, msg = _ESTOQUE_MOD.consultar_estoque(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
                texto=texto)
        return msg
    except Exception as exc:
        try:
            log("[Estoque] erro: %s" % exc)
        except Exception:
            pass
        return "Não consegui mexer no seu estoque agora. Tenta de novo em um minuto."


def _meta_dia_historico():
    """Historico de trades p/ a virada da meta: lista, [] se a chave
    nao existe, None se existe mas nao deu pra ler (virada adia)."""
    try:
        bruto = _assistente_b2_get(HIST_B2)
        if bruto is None:
            return None if _assistente_b2_existe(HIST_B2) else []
        dados = json.loads(bruto.decode("utf-8")
                           if isinstance(bruto, (bytes, bytearray))
                           else bruto)
        return dados if isinstance(dados, list) else None
    except Exception:
        return None


def _meta_dia_garantir():
    """Grava memoria/meta_dia.json na virada do dia (meta de ontem,
    liquido de ontem, alvo de recuperacao). Tolerante a falha:
    nunca trava trade/chat; loga e segue. Chamado no resumo horario."""
    if _META_DIA_MOD is None:
        return None
    try:
        dados, gravou, motivo = _META_DIA_MOD.garantir_meta_dia(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, historico=_meta_dia_historico(),
            agora=_assistente_agora_brasilia())
        if gravou:
            log("[MetaDia] %s: meta %s, recuperacao alvo %s (%s)"
                % (dados.get("data"), dados.get("meta_dia"),
                   dados.get("recuperacao_alvo"), motivo))
        return dados
    except Exception as exc:
        try:
            log("[MetaDia] erro ao garantir meta do dia: %s" % exc)
        except Exception:
            pass
        return None


def _assistente_meta_dia_responder(texto):
    """Comando natural da meta ("meta de hoje 30", "recuperação de
    hoje 35,18"). Devolve a resposta ou None se nao for comando."""
    if _META_DIA_MOD is None:
        return None
    try:
        if _META_DIA_MOD.parse_comando_meta(texto) is None:
            return None
        _ok, msg = _META_DIA_MOD.ajustar_meta_dia(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, texto=texto,
            historico=_meta_dia_historico(),
            agora=_assistente_agora_brasilia())
        return msg
    except Exception as exc:
        try:
            log("[MetaDia] erro no comando de meta: %s" % exc)
        except Exception:
            pass
        return "Não consegui ajustar a meta agora. Tenta de novo em um minuto."


def _pensador_ciclo():
    """Um ciclo do Pensador em thread propria (nunca trava o loop/
    ponte): dorme com posicao aberta ou desconhecida, sem LLM se o
    contexto nao mudou, no maximo 1 proposta. So propoe; nunca
    executa, nunca mexe em trade/codigo/segredo."""
    if _PENSADOR_MOD is None or not ZEUS_PENSADOR_ATIVO:
        return
    if not _PENSADOR_LOCK.acquire(blocking=False):
        return
    try:
        abertas = _seguro(_posicoes_abertas)
        posicao_aberta = None if abertas is None else bool(abertas)
        dados, _erro, _ex = _PENSADOR_MOD.carregar_pensador(
            _assistente_b2_get, _assistente_b2_existe)
        pendentes = [p["titulo"] for p in (dados or {}).get("propostas", [])
                     if p.get("estado") == "proposta"]
        contexto = _PENSADOR_MOD.montar_contexto(
            historico=_meta_dia_historico() or [],
            licoes=_seguro(carregar_licoes_trades) or {},
            pendentes=pendentes,
            meta_dia=_seguro(_meta_dia_garantir))
        acao, detalhe = _PENSADOR_MOD.ciclo_pensador(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put,
            llm_fn=lambda prompt: _assistente_llm_fn(prompt, "pensador"),
            contexto=contexto, posicao_aberta=posicao_aberta,
            agora=_assistente_agora_brasilia())
        if acao == "proposta":
            log("[Pensador] proposta %s: %s" % (detalhe.get("id"),
                                                detalhe.get("titulo")))
            _seguro(_tg_enviar_com_voz,
                    "🧠 Pensei numa coisa enquanto o trade estava sem "
                    "posição:\n\n%d. [%s] %s\n%s\n\nResponda "
                    "\"aprova a ideia %d\" ou \"recusa a ideia %d\"."
                    % (detalhe["id"], detalhe["tipo"], detalhe["titulo"],
                       detalhe["texto"], detalhe["id"], detalhe["id"]))
        elif acao == "erro":
            log("[Pensador] ciclo sem proposta: %s" % detalhe)
    except Exception as exc:
        try:
            log("[Pensador] erro no ciclo: %s" % exc)
        except Exception:
            pass
    finally:
        _PENSADOR_LOCK.release()


def _painel_snapshot_publicar(motivo="ciclo"):
    """Publica painel/snapshot.json via ZEUS_GITHUB_TOKEN (cerca do
    cliente: so esse caminho na main, sem segredo). Numeros vivos:
    saldo/posicoes da Binance, leque, historico local, meta_dia.
    Nunca levanta nem trava trade/chat; falha = log e proximo ciclo."""
    global _PAINEL_SNAP_ULTIMO_TS, _PAINEL_SNAP_CICLO
    if _PAINEL_SNAP_MOD is None or _GH_CLIENTE_MOD is None \
            or not ZEUS_PAINEL_SNAPSHOT_ATIVO:
        return False
    if not _PAINEL_SNAP_LOCK.acquire(blocking=False):
        return False
    try:
        cliente = _GH_CLIENTE_MOD.ClienteGitHub()
        if not cliente.configurado:
            log("[PainelSnapshot] sem ZEUS_GITHUB_TOKEN: nao publica")
            return False
        saldo_info = _seguro(consultar_saldo) or {}
        saldo = saldo_info.get("saldo")
        saldo_ts = time.time()
        if saldo is None and _ULTIMO_SALDO.get("usdt") is not None:
            saldo = _ULTIMO_SALDO["usdt"]
            saldo_ts = _ULTIMO_SALDO.get("ts") or saldo_ts
        if saldo is None:
            est = _seguro(carregar_estado) or {}
            saldo = est.get("saldo_usdt")
            saldo_ts = est.get("saldo_ts") or saldo_ts
        abertas = _seguro(_posicoes_abertas)  # None = desconhecida
        info = _seguro(_leque_info_job) or {}
        pares = [v.get("par") for v in info.get("vagas") or []
                 if isinstance(v, dict) and v.get("par")]
        if not pares:
            pares = _seguro(_leque_pares_cache) or []
        _PAINEL_SNAP_CICLO += 1
        _commit = (os.getenv("ZEUS_COMMIT") or os.getenv("GITHUB_SHA")
                   or os.getenv("RENDER_GIT_COMMIT")
                   or "desconhecido").strip()
        snap = _PAINEL_SNAP_MOD.montar_snapshot(
            saldo=saldo, saldo_ts=saldo_ts, posicoes=abertas,
            leque=pares, historico=list(_seguro(_hist_carregar) or []),
            meta_dia=_seguro(_meta_dia_garantir), agora=time.time(),
            vida={"ts": time.time(), "commit": _commit,
                  "ciclo": _PAINEL_SNAP_CICLO,
                  "posicoes": (len(abertas) if isinstance(abertas, list)
                               else None)})
        corpo = json.dumps(snap, ensure_ascii=False).encode("utf-8")
        cliente.gravar_snapshot_painel(corpo)
        _PAINEL_SNAP_ULTIMO_TS = time.time()
        log("[PainelSnapshot] publicado (%s): saldo %s, liquido dia "
            "%s, posicao %s, leque %s"
            % (motivo, snap.get("saldo"), snap.get("liquido_dia"),
               (snap.get("posicao") or {}).get("simbolo")
               or ("desconhecida" if snap.get("posicao_desconhecida")
                   else "nenhuma"),
               ",".join(snap.get("leque") or [])))
        return True
    except Exception as exc:
        log("[PainelSnapshot] erro ao publicar: %s: %s"
            % (type(exc).__name__, exc))
        return False
    finally:
        _PAINEL_SNAP_LOCK.release()


def _painel_snapshot_loop():
    """Thread dedicada: publica na partida, a cada ~5 min e quando
    um evento de trade acorda (anti-spam no modulo)."""
    while True:
        try:
            evento = _PAINEL_SNAP_EVENTO.is_set()
            _PAINEL_SNAP_EVENTO.clear()
            if _PAINEL_SNAP_MOD is not None and \
                    _PAINEL_SNAP_MOD.deve_publicar(
                        _PAINEL_SNAP_ULTIMO_TS, time.time(),
                        evento=evento):
                _painel_snapshot_publicar(
                    "evento trade" if evento else "ciclo")
        except Exception as exc:
            try:
                log("[PainelSnapshot] erro no loop: %s" % exc)
            except Exception:
                pass
        _PAINEL_SNAP_EVENTO.wait(15)


def _agente_equipe_ciclo():
    """Um poll do Zeus agente da equipe (issue #157) em thread propria.

    Le comentarios novos enderecados ao Zeus (max 3/ciclo, 1x/5min pelo
    modulo), responde assinado **Zeus:**, tarefa vira PR rascunho via
    autonomia GitHub (storage compartilhado com o fluxo do Telegram,
    entao CONFIRMAR vale nos dois canais). Nunca trava loop/ponte/trade:
    qualquer falha vira log e o proximo ciclo tenta de novo. Sem token,
    nem chama a API (autonomia desligada e honesta)."""
    global _AGENTE_EQUIPE_STORAGE, _AUTONOMIA_STORAGE
    _AGENTE_EQUIPE_HEARTBEAT["ultimo_ciclo_ts"] = time.time()
    if _AGENTE_EQUIPE_MOD is None or not ZEUS_AGENTE_EQUIPE_ATIVO:
        _AGENTE_EQUIPE_HEARTBEAT["ultimo_erro"] = "modulo ausente/desligado"
        return
    if not _AGENTE_EQUIPE_LOCK.acquire(blocking=False):
        return
    try:
        cliente = _GH_CLIENTE_MOD.ClienteGitHub()
        if not cliente.configurado:
            log("[AgenteEquipe] sem ZEUS_GITHUB_TOKEN: poll nao roda")
            return
        if not _AGENTE_EQUIPE_STORAGE:
            _dados = b2_baixar("memoria/agente_equipe.json")
            if isinstance(_dados, dict):
                _AGENTE_EQUIPE_STORAGE = _dados
            else:
                log("[AgenteEquipe] storage B2 ilegivel/ausente: "
                    "bootstrap protege tarefa da ultima hora")
        if not _AUTONOMIA_STORAGE:
            _dados = b2_baixar("memoria/autonomia_total.json")
            if isinstance(_dados, dict):
                _AUTONOMIA_STORAGE = _dados
        _AUTONOMIA_STORAGE.setdefault("github", {})
        autonomia = _GH_AUTONOMIA_MOD.AutonomiaGitHub(
            _AUTONOMIA_STORAGE["github"], cliente=cliente,
            b2_baixar=b2_baixar, b2_salvar=b2_salvar,
            b2_listar=b2_listar)
        def _api(metodo, caminho, payload):
            if metodo == "GET":
                # Repassa a pagina pedida pelo modulo (paginacao
                # completa: API ignora sort/direction, pagina 2+
                # guardava as chamadas recentes — 13/12 17:14).
                _pag = None
                if "&page=" in str(caminho):
                    try:
                        _pag = int(str(caminho).split("&page=")[1]
                                   .split("&")[0])
                    except Exception:
                        _pag = None
                return cliente.listar_comentarios_equipe(pagina=_pag)
            if metodo == "POST":
                return cliente.comentar_equipe((payload or {}).get("body", ""))
            raise ValueError("metodo fora do canal da equipe: %s" % metodo)
        agente = _AGENTE_EQUIPE_MOD.AgenteEquipe(
            _AGENTE_EQUIPE_STORAGE, _api,
            lambda prompt: _assistente_llm_fn(prompt, "agente_equipe"),
            autonomia)
        _res = agente.poll()
        # Log honesto de TODO poll (antes so logava com processados:
        # bootstrap/pulou/vazio eram silencio e ninguem sabia se ele
        # tinha lido a issue).
        log("[AgenteEquipe] poll: %s status=%s" % (_res, agente.status()))
        _AGENTE_EQUIPE_HEARTBEAT["ultimo_resultado"] = _res
        _AGENTE_EQUIPE_HEARTBEAT["ultimo_erro"] = agente.status().get("ultimo_erro")
        try:  # log em arquivo: console do host ilegivel nao pode cegar
            with open(os.path.join(_ASSISTENTE_DIR,
                                   "agente_equipe_log.jsonl"), "a",
                      encoding="utf-8") as _f:
                _f.write(json.dumps({"ts": time.time(), "poll": _res,
                                     "status": agente.status()},
                                    ensure_ascii=False) + "\n")
        except Exception:
            pass
        if True:  # salva sempre: ultimo_poll/erro/falhos sobrevivem
            if not b2_salvar("memoria/agente_equipe.json",
                             _AGENTE_EQUIPE_STORAGE):
                log("[AgenteEquipe] FALHA ao salvar watermark no B2/R2: "
                    "restart pode re-bootstrap (tarefa recente protegida)")
            if not b2_salvar("memoria/autonomia_total.json",
                             _AUTONOMIA_STORAGE):
                log("[AgenteEquipe] FALHA ao salvar autonomia no B2/R2")
    except Exception as exc:
        _AGENTE_EQUIPE_HEARTBEAT["ultimo_erro"] = "%s: %s" % (
            type(exc).__name__, exc)
        try:
            log("[AgenteEquipe] erro no ciclo: %s" % exc)
        except Exception:
            pass
    finally:
        _AGENTE_EQUIPE_LOCK.release()


def _agente_equipe_loop():
    """Thread DEDICADA do agente da equipe (13/12 pos-silencio): antes
    o ciclo dependia do tick no fim do loop do Telegram, atras de
    getUpdates/tratar_update/sentimento/ponte -- qualquer bloqueio
    ali atrasava a resposta na issue. Agora: ciclo a cada 15s, o
    modulo impoe 60s ate responder / 300s depois."""
    _AGENTE_EQUIPE_HEARTBEAT["thread_viva"] = True
    while True:
        try:
            _agente_equipe_ciclo()
        except Exception as exc:
            _AGENTE_EQUIPE_HEARTBEAT["ultimo_erro"] = str(exc)
        time.sleep(15)


def _agente_equipe_status_responder(texto):
    """'status do agente' -> estado real do poll da issue #157."""
    _t = (texto or "").strip().lower().strip(" .!?")
    if _t not in ("status do agente", "agente equipe status",
                  "status agente equipe", "zeus agente status"):
        return None
    if _AGENTE_EQUIPE_MOD is None:
        return ("Agente da equipe NAO importou neste boot (ver log "
                "[agente_equipe] FALHOU). Nada esta lendo a issue #157.")
    if not ZEUS_AGENTE_EQUIPE_ATIVO:
        return "Agente da equipe desligado (ZEUS_AGENTE_EQUIPE_ATIVO=0)."
    _st = _AGENTE_EQUIPE_MOD.AgenteEquipe(
        _AGENTE_EQUIPE_STORAGE, lambda *a: None, lambda p: "").status()
    if not _st["ultimo_poll"]:
        return ("Agente da equipe ainda nao fez o primeiro poll da "
                "issue #157 neste boot (roda em ate 1min).")
    import datetime as _dt
    _quando = _dt.datetime.fromtimestamp(_st["ultimo_poll"]).strftime("%H:%M:%S")
    _hb = _AGENTE_EQUIPE_HEARTBEAT
    # Erro EXATO sempre visivel (403 Issues etc.), nunca so quando
    # alguem lembra de olhar log: pendentes + falhos + ultimo erro.
    return ("Agente da equipe: thread viva: %s, ultimo poll %s, "
            "watermark %s, intervalo %ss, ja respondeu: %s, "
            "pendentes: %s, ultimo resultado: %s, falhos: %s, "
            "ultimo erro: %s."
            % ("sim" if _hb.get("thread_viva") else "NAO",
               _quando, _st["watermark"], _st["intervalo_s"],
               "sim" if _st["respondeu"] else "nao",
               _st.get("pendentes") or "nenhum",
               _st["ultimo_resultado"], _st.get("falhos") or "nenhum",
               _st["ultimo_erro"] or _hb.get("ultimo_erro") or "nenhum"))


def _agente_equipe_tarefa_responder(texto):
    """'Zeus o que vc está fazendo na equipe Zeus agora' (print Danilo
    13/12 17:43) -> tarefa delegada REAL registrada, sem LLM. Antes
    caia na conversa e saia generico inventado. None = nao e status."""
    global _AGENTE_EQUIPE_STORAGE
    if _AGENTE_EQUIPE_MOD is None:
        return None
    try:
        if not _AGENTE_EQUIPE_MOD.pergunta_status_equipe(texto):
            return None
    except Exception:
        return None
    if not _AGENTE_EQUIPE_STORAGE:
        try:
            _dados = b2_baixar("memoria/agente_equipe.json")
            if isinstance(_dados, dict):
                _AGENTE_EQUIPE_STORAGE = _dados
        except Exception:
            pass
    return _AGENTE_EQUIPE_MOD.responder_status_equipe(
        _AGENTE_EQUIPE_STORAGE)


def _agente_equipe_falar_responder(texto):
    """'pergunta/fala/manda pra Muse/Manos/equipe ...' -> posta DIRETO
    na issue #157 assinado **Zeus:** e confirma. Deterministico, antes
    da LLM (13/12 16:40 a LLM perguntou 'qual mensagem devo enviar ao
    Muse?' em vez de postar). None = nao e comando pra equipe."""
    if _AGENTE_EQUIPE_MOD is None:
        return None
    try:
        _cmd = _AGENTE_EQUIPE_MOD.comando_equipe(texto)
    except Exception:
        return None
    if _cmd is None:
        return None
    if not ZEUS_AGENTE_EQUIPE_ATIVO:
        return ("Agente da equipe desligado "
                "(ZEUS_AGENTE_EQUIPE_ATIVO=0): nada foi postado.")
    try:
        cliente = _GH_CLIENTE_MOD.ClienteGitHub()
        if not cliente.configurado:
            return ("Sem ZEUS_GITHUB_TOKEN no ambiente: nao consigo "
                    "postar na issue #157. Nada foi postado.")
        _resp = _AGENTE_EQUIPE_MOD.responder_comando_equipe(
            texto, cliente.comentar_equipe)
        log("[AgenteEquipe] post direto p/ %s: %s"
            % (_cmd.get("destinatario"), (_resp or "")[:160]))
        if _resp and _resp.startswith("Postei"):
            _AGENTE_EQUIPE_STORAGE["ultimo_post_direto"] = {
                "ts": time.time(), "destinatario": _cmd.get("destinatario"),
                "corpo": _cmd.get("corpo")}
            try:
                b2_salvar("memoria/agente_equipe.json",
                          _AGENTE_EQUIPE_STORAGE)
            except Exception:
                pass
        return _resp
    except Exception as exc:
        log("[AgenteEquipe] erro no post direto: %s" % exc)
        return ("Nao consegui postar na issue #157 (%s). "
                "Nada foi confirmado." % exc)


def _assistente_pensador_responder(texto):
    """Comando natural do Pensador ("o que voce pensou?", "aprova a
    ideia 1"). Devolve a resposta ou None se nao for comando."""
    if _PENSADOR_MOD is None:
        return None
    try:
        if _PENSADOR_MOD.parse_comando_pensador(texto) is None:
            return None
        _ok, msg = _PENSADOR_MOD.responder_comando_pensador(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, texto=texto,
            agora=_assistente_agora_brasilia())
        return msg
    except Exception as exc:
        try:
            log("[Pensador] erro no comando: %s" % exc)
        except Exception:
            pass
        return "Não consegui mexer nas ideias do Pensador agora. Tenta de novo em um minuto."


def _assistente_nota_hoje(texto):
    """Lista as notas de hoje ("o que eu guardei hoje?"). Devolve a
    lista ou a resposta honesta. Nunca levanta."""
    if _NOTAS_MOD is None:
        return ("Ainda não consigo ver suas notas aqui "
                "(módulo de notas indisponível).")
    try:
        _ok, msg = _NOTAS_MOD.listar_notas_hoje(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            agora=_assistente_agora_brasilia())
        return msg
    except Exception as exc:
        try:
            log("[Notas] erro ao listar notas: %s" % exc)
        except Exception:
            pass
        return "Não consegui ver suas notas agora. Tenta de novo em um minuto."


def _assistente_nota_buscar(texto, argumento=None):
    """Busca nas notas ("o que eu tinha anotado sobre X?"). Devolve
    os achados ou a resposta honesta. Sem termo, pede o termo.
    Nunca levanta."""
    if _NOTAS_MOD is None:
        return ("Ainda não consigo buscar nas suas notas aqui "
                "(módulo de notas indisponível).")
    try:
        _ok, msg = _NOTAS_MOD.buscar_notas(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            termo=argumento,
            agora=_assistente_agora_brasilia())
        return msg
    except Exception as exc:
        try:
            log("[Notas] erro ao buscar notas: %s" % exc)
        except Exception:
            pass
        return "Não consegui buscar nas suas notas agora. Tenta de novo em um minuto."


def _assistente_nota_auto_guardar(texto):
    """Captura autonoma: guarda sozinho o que vale guardar (ideia,
    tarefa, fato) — sem palavra magica. Efeito colateral apos a
    resposta do assistente; nunca bloqueia o reply nem levanta.
    Devolve True quando salvou (so para log)."""
    if _NOTAS_MOD is None:
        return False
    try:
        _salvou, _motivo = _NOTAS_MOD.guardar_nota_auto(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, texto=texto,
            agora=_assistente_agora_brasilia(), origem="telegram")
        if _salvou:
            try:
                log("[Notas] guardado sozinho (%s)" % (_motivo or "?"))
            except Exception:
                pass
        return bool(_salvou)
    except Exception as exc:
        try:
            log("[Notas] erro na captura autonoma: %s" % exc)
        except Exception:
            pass
        return False


def _assistente_alerta_criar(texto, argumento):
    """Cria um alerta de preco ("me avisa quando o bitcoin passar de
    100 mil"). Devolve a confirmacao (ou a pergunta / o erro honesto).
    Nunca levanta."""
    if _ALERTAS_PRECO_MOD is None:
        return ("Ainda não consigo criar alertas de preço aqui "
                "(módulo de alertas indisponível).")
    try:
        _status, msg, _novo = _ALERTAS_PRECO_MOD.criar_alerta(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, argumento=argumento,
            agora=_assistente_agora_brasilia())
        _alertas_cache["ts"] = 0.0  # REGRA B2 (E-10): invalidar o cache
        return msg
    except Exception as exc:
        try:
            log("[AlertasPreco] erro ao criar alerta: %s" % exc)
        except Exception:
            pass
        return "Não consegui criar o alerta agora. Tenta de novo em um minuto."


def _assistente_alerta_listar():
    """Lista os alertas de preco ativos. Nunca levanta."""
    if _ALERTAS_PRECO_MOD is None:
        return ("Ainda não consigo ver seus alertas de preço aqui "
                "(módulo de alertas indisponível).")
    try:
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
            _ttl_alertas = _b2_ttl("memoria/alertas.json")
        except Exception:
            _ttl_alertas = 300
        _agora_cache = time.time()
        if (_alertas_cache.get("lista") is not None
                and _agora_cache - _alertas_cache.get("ts", 0) < _ttl_alertas):
            alertas, erro = _alertas_cache["lista"], False
        else:
            alertas, erro = _ALERTAS_PRECO_MOD.carregar_alertas(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe)
            if not erro:
                _alertas_cache["ts"] = _agora_cache
                _alertas_cache["lista"] = alertas
    except Exception:
        return "Não consegui ler seus alertas no B2 agora. Tenta de novo em um minuto."
    if erro:
        return "Não consegui ler seus alertas no B2 agora. Tenta de novo em um minuto."
    try:
        return _ALERTAS_PRECO_MOD.listar_alertas_texto(
            alertas, agora=_assistente_agora_brasilia())
    except Exception:
        return "Não consegui listar seus alertas agora."


def _assistente_alerta_cancelar(texto, argumento):
    """Cancela um alerta de preco por moeda ("bitcoin") ou todos
    ("todos"). Nunca levanta."""
    if _ALERTAS_PRECO_MOD is None:
        return ("Ainda não consigo cancelar alertas de preço aqui "
                "(módulo de alertas indisponível).")
    try:
        _status, msg = _ALERTAS_PRECO_MOD.cancelar_alerta(
            b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe,
            b2_put=_assistente_b2_put, alvo=argumento or texto,
            agora=_assistente_agora_brasilia())
        _alertas_cache["ts"] = 0.0  # REGRA B2 (E-10): invalidar o cache
        return msg
    except Exception as exc:
        try:
            log("[AlertasPreco] erro ao cancelar alerta: %s" % exc)
        except Exception:
            pass
        return "Não consegui cancelar o alerta agora. Tenta de novo em um minuto."


def _assistente_busca_profunda(texto):
    """Modulo Busca Profunda (prompt do Danilo 13/12 14:48):
    gatilho explicito ou modo ativado; fontes reais injetadas
    (buscar_web uso=criador c/ reserva Tavily + GitHub publico),
    LLM so sintetiza a partir das fontes. None = nao e busca
    profunda, fluxo segue. Nunca levanta."""
    if _BUSCA_PROFUNDA_MOD is None:
        return None
    try:
        return _BUSCA_PROFUNDA_MOD.responder_pedido(
            texto,
            busca_web_fn=lambda q: buscar_web(
                q, retornar_urls=True, uso="criador"),
            github_fn=(lambda t: _GITHUB_PUBLICO_MOD.responder_pedido(
                t, busca_web=lambda q: buscar_web(q, uso="criador")))
            if _GITHUB_PUBLICO_MOD is not None else None,
            llm_fn=_assistente_llm_fn)
    except Exception as exc:
        try:
            log("[BuscaProfunda] erro: %s" % exc)
        except Exception:
            pass
        return ("Tentei a busca profunda agora e ela falhou aqui "
                "dentro. Nao vou inventar fonte: tenta de novo em "
                "um minuto.")


def _assistente_anti_recusa(texto, resposta, chat_id):
    """Intercepta recusa generica do provedor (print 13/12 14:58:
    "Desculpe, nao posso ajudar com isso." ate p/ "Pq" e "Me de o
    link"). A frase nao existe no codigo: vem da LLM (Groq/NVIDIA)
    e era entregue crua. Pedido tecnico/publico/link/follow-up com
    tema roteia p/ GitHub/Busca Profunda/outro provedor; ilicito
    vira recusa especifica com alternativa. Sem recusa, devolve a
    resposta intacta. Nunca levanta."""
    # Anti-invencao (13/12): branch/PR/commit/container afirmado sem
    # ferramenta nao sai; vira a verdade (proposta nao aplicada).
    if _CONF_HONESTO_MOD is not None and resposta:
        try:
            _honesta = _CONF_HONESTO_MOD.filtrar_resposta(texto, resposta)
            if _honesta is not None:
                return _honesta
        except Exception:
            pass
    # Anti-ingles foto: opcoes em ingles p/ pedido de foto nao
    # saem; com foto pendente executa, sem foto pede em pt-BR.
    try:
        _rl = (resposta or "").lower()
        if ("would you like" in _rl or "here are" in _rl
                or "options to" in _rl) and _pedido_edicao_foto(texto):
            _pend = _FOTO_PENDENTE.get(str(chat_id)) or {}
            if _pend.get("bytes"):
                _tg_foto_executar(_pend["bytes"], texto, chat_id)
                return "🖼️ Editando a foto direto — te mando ela aqui."
            return ("📷 Manda a foto aqui que eu edito direto pra "
                    "você, sem opções.")
    except Exception:
        pass
    if _ANTI_RECUSA_MOD is None or not resposta:
        return resposta
    try:
        tema = _ANTI_RECUSA_MOD.tema_guardado(chat_id)
        nova = _ANTI_RECUSA_MOD.tratar(
            texto, resposta, tema=tema,
            busca_fn=_assistente_busca_profunda,
            github_fn=(lambda t: _GITHUB_PUBLICO_MOD.responder_pedido(
                t, busca_web=lambda q: buscar_web(q, uso="criador")))
            if _GITHUB_PUBLICO_MOD is not None else None,
            llm_retry_fn=lambda prompt: _assistente_llm_fn(
                prompt, "anti-recusa criador"))
        return nova if nova is not None else resposta
    except Exception as exc:
        try:
            log("[AntiRecusa] erro: %s" % exc)
        except Exception:
            pass
        return resposta


def _assistente_pesquisa_profunda(tema):
    """Pesquisa profunda: varias fontes, resposta curta em primeira
    pessoa, fontes citadas no fim. Nunca levanta."""
    if _ROTINA_FORTE_MOD is None:
        return ("Ainda não consigo fazer pesquisa profunda aqui "
                "(módulo de rotina indisponível).")
    try:
        return _ROTINA_FORTE_MOD.pesquisa_profunda(
            tema, llm_fn=_assistente_llm_fn)
    except Exception as exc:
        try:
            log("[RotinaForte] erro na pesquisa profunda: %s" % exc)
        except Exception:
            pass
        return ("Não consegui concluir a pesquisa profunda agora. "
                "Tenta de novo em um minuto.")


def _assistente_noticias_briefing():
    """Linhas de noticias do briefing (cache de 30 min em memoria, so
    quando a busca deu certo). [] sem modulo; linha honesta quando a
    busca falha — nunca inventa manchete."""
    if _ROTINA_FORTE_MOD is None:
        return []
    agora_ts = time.time()
    if (_NOTICIAS_CACHE.get("linhas")
            and agora_ts - float(_NOTICIAS_CACHE.get("ts") or 0) < 1800):
        return list(_NOTICIAS_CACHE["linhas"])
    try:
        noticias, erro = _ROTINA_FORTE_MOD.buscar_noticias()
        linhas = _ROTINA_FORTE_MOD.montar_secao_noticias(
            noticias, erro, llm_fn=_assistente_llm_fn)
    except Exception as exc:
        try:
            log("[RotinaForte] erro ao buscar noticias: %s" % exc)
        except Exception:
            pass
        linhas = ["📰 Notícias: não consegui buscar as notícias agora — "
                   "o briefing segue sem elas."]
        return list(linhas)
    if not erro:
        _NOTICIAS_CACHE["ts"] = agora_ts
        _NOTICIAS_CACHE["linhas"] = list(linhas)
    return list(linhas)


def _assistente_hora_noite():
    """(hora, minuto) do resumo da noite (env ZEUS_RESUMO_NOITE_HORA)."""
    if _ROTINA_FORTE_MOD is not None:
        try:
            return _ROTINA_FORTE_MOD.hora_noite_valida(ZEUS_RESUMO_NOITE_HORA)
        except Exception:
            pass
    return 21, 0


def _assistente_montar_resumo_noite():
    """Monta o texto do resumo da noite (nao envia). Numeros do trader
    vem do B2 (historico); saldo ao vivo nao entra aqui — continua em
    "resumo trader"."""
    agora = _assistente_agora_brasilia()
    trader = None
    if ZEUS_TRADER_ESTADO_OK:
        try:
            snap = _TRADER_ESTADO_MOD.coletar_snapshot_b2(
                b2_get=_assistente_b2_get)
            snap = snap or {}
            liquido = snap.get("liquido_24h")
            if liquido is None:
                liquido = snap.get("liquido_fechados_24h")
            trader = {
                "historico_ok": bool(snap.get("historico_ok")),
                "trades_hoje": snap.get("fechados_24h"),
                "liquido_24h": liquido,
                "ganhos": snap.get("ganhos_realizados"),
                "perdas": snap.get("perdas_realizadas"),
                "taxas": snap.get("taxas_e_funding"),
            }
        except Exception:
            trader = None
    pendentes = []
    if ZEUS_CURIOSIDADE_OK:
        try:
            pendentes = _CURIOSIDADE_MOD.carregar_pendentes(
                b2_get=_assistente_b2_get) or []
        except Exception:
            pendentes = []
    try:
        propostas = _assistente_propostas_pendentes()
    except Exception:
        propostas = []
    lembretes = []
    # REGRA B2 (E-10b): cache de lembretes.json (TTL 300 s).
    try:
        from zeus_b2_regra import ttl_leitura as _ttl_leitura
        _ttl_lembretes = _b2_ttl("memoria/lembretes.json")
    except Exception:
        _ttl_lembretes = 300
    _agora_cache = time.time()
    if (_lembretes_cache.get("lista") is not None
            and _agora_cache - _lembretes_cache.get("ts", 0) < _ttl_lembretes):
        lembretes = _lembretes_cache["lista"]
    elif _ROTINA_FORTE_MOD is not None:
        try:
            lembretes, _erro = _ROTINA_FORTE_MOD.carregar_lembretes(
                b2_get=_assistente_b2_get,
                b2_existe=_assistente_b2_existe)
            _lembretes_cache["ts"] = _agora_cache
            _lembretes_cache["lista"] = lembretes
        except Exception:
            lembretes = []
    temas = _assistente_temas()
    tema_amanha = temas[(agora.weekday() + 1) % len(temas)] if temas else ""
    if _ROTINA_FORTE_MOD is not None:
        try:
            return _ROTINA_FORTE_MOD.montar_resumo_noite(
                trader=trader, pendentes_curiosidade=pendentes,
                propostas=propostas, lembretes=lembretes,
                tema_amanha=tema_amanha, agora=agora)
        except Exception:
            pass
    return ("🌙 Resumo da noite — %s\n\n"
            "Não consegui montar o resumo da noite agora."
            % agora.strftime("%d/%m/%Y"))


_lembretes_cache = {"ts": 0.0, "lista": None}  # REGRA B2 (E-10b): cache de lembretes.json (TTL 300 s)


def _assistente_verificar_lembretes(estado):
    """Dispara os lembretes vencidos (texto + voz). Nunca levanta.
    B2 ilegivel: nao dispara nada e tenta de novo no proximo minuto.
    Marcacao de disparado so apos o Telegram aceitar o texto; se a
    gravacao no B2 falhar, o id fica no estado local (assistente_estado)
    para nao duplicar nesta vida do processo."""
    if _ROTINA_FORTE_MOD is None:
        return
    try:
        agora_ts = time.time()
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
            _ttl_lembretes = _b2_ttl("memoria/lembretes.json")
        except Exception:
            _ttl_lembretes = 300
        _agora_cache = time.time()
        if (_lembretes_cache.get("lista") is not None
                and _agora_cache - _lembretes_cache.get("ts", 0) < _ttl_lembretes):
            lembretes, erro = _lembretes_cache["lista"], False
        else:
            lembretes, erro = _ROTINA_FORTE_MOD.carregar_lembretes(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe)
            if not erro:
                _lembretes_cache["ts"] = _agora_cache
                _lembretes_cache["lista"] = lembretes
        if erro:
            log("[Lembretes] B2 ilegível — nenhum disparo; tento de novo no próximo minuto.")
            return
        disparados_memoria = set(estado.get("lembretes_disparados") or [])
        devidos = [l for l in _ROTINA_FORTE_MOD.vencidos(lembretes, agora_ts)
                   if l.get("id") not in disparados_memoria]
        if not devidos:
            return
        ids_ok = []
        for lembrete in devidos:
            marcado = _ROTINA_FORTE_MOD.marcar_disparados(
                [lembrete], [lembrete.get("id")], agora_ts)[0]
            if _tg_enviar_com_voz(
                    _ROTINA_FORTE_MOD.formatar_disparo(marcado)):
                ids_ok.append(lembrete.get("id"))
            else:
                log("[Lembretes] falhou o envio do lembrete %s; tento de novo no próximo minuto."
                    % lembrete.get("id"))
        if not ids_ok:
            return
        nova_lista = _ROTINA_FORTE_MOD.marcar_disparados(
            lembretes, ids_ok, agora_ts)
        if not _ROTINA_FORTE_MOD.salvar_lembretes(
                _assistente_b2_put, nova_lista):
            log("[Lembretes] ENVIEI %d lembrete(s) mas NÃO consegui gravar no B2 — ids guardados no estado local para não duplicar."
                % len(ids_ok))
        _lembretes_cache["ts"] = 0.0  # REGRA B2 (E-10b): invalidar o cache
        disparados_memoria.update(i for i in ids_ok if i)
        estado["lembretes_disparados"] = sorted(disparados_memoria)[-200:]
        _assistente_estado_salvar(estado)
    except Exception as exc:
        try:
            log("[Lembretes] erro ao verificar lembretes: %s" % exc)
        except Exception:
            pass


_alertas_cache = {"ts": 0.0, "lista": None}  # REGRA B2 (E-10): cache de alertas.json (TTL 300 s)


def _assistente_verificar_alertas_preco(estado):
    """Dispara os alertas de preco atingidos (texto + voz). Nunca levanta.
    B2 ilegivel: nao dispara nada e tenta de novo no proximo minuto.
    Sem preco (Binance fora / retorno invalido): nao dispara nada e
    tenta de novo no proximo minuto — o alerta continua ativo. O preco
    vem de ``_preco_atual`` (a mesma fonte do trader: Binance
    /fapi/v1/ticker/price, sem assinatura, sem chave); 0.0 e "sem
    preco". Marcacao de disparado so apos o Telegram aceitar o texto;
    se a gravacao no B2 falhar, o id fica no estado local
    (assistente_estado) para nao duplicar nesta vida do processo."""
    if _ALERTAS_PRECO_MOD is None:
        return
    try:
        # REGRA B2 (E-20): orçamento estourado e nenhum alerta ativo em
        # cache -> pula a leitura de alertas.json; o analista ainda roda
        # com a lista em cache (não há alerta de usuário para disparar).
        # (Sem cache ainda — primeira carga — a leitura acontece 1x
        # para saber se há alerta ativo.)
        if _alertas_cache.get("lista") is not None and not any(
                isinstance(a, dict) and a.get("status") == "ativo"
                for a in (_alertas_cache.get("lista") or [])):
            try:
                from zeus_b2_regra import orcamento_degradado as _orc_deg
                from zeus_b2_regra import orcamento_log_degradacao as _orc_log
                if _orc_deg("bot"):
                    _orc_log("bot", log)
                    _assistente_verificar_cruzamentos_analista(estado, _alertas_cache["lista"], {}, [])
                    return
            except Exception:
                pass
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
            _ttl_alertas = _b2_ttl("memoria/alertas.json")
        except Exception:
            _ttl_alertas = 300
        _agora_cache = time.time()
        if (_alertas_cache.get("lista") is not None
                and _agora_cache - _alertas_cache.get("ts", 0) < _ttl_alertas):
            alertas, erro = _alertas_cache["lista"], False
        else:
            alertas, erro = _ALERTAS_PRECO_MOD.carregar_alertas(
                b2_get=_assistente_b2_get, b2_existe=_assistente_b2_existe)
            if not erro:
                _alertas_cache["ts"] = _agora_cache
                _alertas_cache["lista"] = alertas
        if erro:
            log("[AlertasPreco] B2 ilegível — nenhum disparo; tento de novo no próximo minuto.")
            return
        disparados_memoria = set(estado.get("alertas_preco_disparados") or [])
        ativos = [a for a in (alertas or [])
                  if isinstance(a, dict) and a.get("status") == "ativo"
                  and a.get("id") not in disparados_memoria]
        if not ativos:
            # AL1: sem alerta de usuário ativo, o analista ainda roda
            # (os níveis do analista independem dos alertas do usuário).
            _assistente_verificar_cruzamentos_analista(estado, alertas, {}, [])
            return
        pares = sorted({a.get("par") for a in ativos if a.get("par")})
        precos = {}
        for par in pares:
            try:
                preco = _preco_atual(par)
            except Exception:
                preco = 0.0
            precos[par] = (preco if isinstance(preco, (int, float))
                           and preco > 0 else None)
        devidos = _ALERTAS_PRECO_MOD.disparados(ativos, precos)
        if not devidos:
            # AL1: nenhum alerta de usuário devido neste minuto — o analista
            # ainda roda com os preços já buscados.
            _assistente_verificar_cruzamentos_analista(estado, alertas, precos, devidos)
            return
        ids_ok = []
        for alerta, _preco in devidos:
            marcado = _ALERTAS_PRECO_MOD.marcar_disparados(
                [alerta], [alerta.get("id")], precos)[0]
            if _tg_enviar_com_voz(
                    _ALERTAS_PRECO_MOD.formatar_disparo(marcado)):
                ids_ok.append(alerta.get("id"))
            else:
                log("[AlertasPreco] falhou o envio do alerta %s; tento de novo no próximo minuto."
                    % alerta.get("id"))
        if not ids_ok:
            return
        nova_lista = _ALERTAS_PRECO_MOD.marcar_disparados(
            alertas, ids_ok, precos)
        if not _ALERTAS_PRECO_MOD.salvar_alertas(
                _assistente_b2_put, nova_lista):
            log("[AlertasPreco] ENVIEI %d alerta(s) mas NÃO consegui gravar no B2 — ids guardados no estado local para não duplicar."
                % len(ids_ok))
        _alertas_cache["ts"] = 0.0  # REGRA B2 (E-10): invalidar o cache
        disparados_memoria.update(i for i in ids_ok if i)
        estado["alertas_preco_disparados"] = sorted(disparados_memoria)[-200:]
        _assistente_estado_salvar(estado)
        # AL1: alertas de usuário disparados; o analista roda em seguida.
        _assistente_verificar_cruzamentos_analista(estado, alertas, precos, devidos)
    except Exception as exc:
        try:
            log("[AlertasPreco] erro ao verificar alertas: %s" % exc)
        except Exception:
            pass



# ================= AL1: TICK DE CRUZAMENTOS (ASSISTENTE) =================
# Roda 1x/min dentro do bloco de alertas de preço (PR #79). Reutiliza os
# preços já buscados p/ os alertas do usuário; busca os que faltam (até
# 2 pares — só o leque, ticker/price público, sem assinatura). Níveis
# armados do usuário + redondos + EMA200 ±0,50% + bandas ±2%/±5% vs
# abertura 24h.
# Confirmação no 2º tick (60 s); ruídos e confirmados vão p/ o B2
# (estudos_mercado.json, cruzamentos[]); confirmados entram na fila
# cruzamentos_pendentes (máx. 20) p/ o próximo ciclo do trader.

def _cruzamentos_ema200_por_par():
    """EMA200 1h por par p/ o tick: cache do assistente (TTL 300 s,
    alimentado por analisar_e_operar) + leitura direta de _wl_cache
    (sem refresh — nunca dispara chamada nova à Binance aqui)."""
    out = {}
    try:
        estado_a = _assistente_estado_carregar()
        cache = estado_a.get("cruzamentos_ema200") or {}
        agora = time.time()
        for par, item in (cache.items() if isinstance(cache, dict) else []):
            if isinstance(item, dict) and item.get("valor"):
                if agora - float(item.get("ts") or 0) <= 300:
                    out[par] = float(item["valor"])
        for w in (_wl_cache.get("lista") or []):
            if isinstance(w, dict) and w.get("simbolo") and w.get("sinal"):
                ema = (w.get("sinal") or {}).get("ema200_1h")
                if ema:
                    out[w["simbolo"]] = float(ema)
    except Exception:
        pass
    return out


def _cruzamentos_abertura_24h(pares):
    """Abertura 24h por par (ticker/24hr, openPrice) p/ as bandas ±2%/±5%.
    Cache de 900 s no estado do assistente (~0,27 chamada/min no total)."""
    out = {}
    try:
        estado_a = _assistente_estado_carregar()
        cache = estado_a.get("cruzamentos_abertura_24h") or {}
        if not isinstance(cache, dict):
            cache = {}
        agora = time.time()
        faltam = []
        for par in (pares or []):
            item = cache.get(par)
            if isinstance(item, dict) and item.get("valor") and agora - float(item.get("ts") or 0) <= 900:
                out[par] = float(item["valor"])
            else:
                faltam.append(par)
        for par in faltam:
            try:
                t = binance_request("GET", "/fapi/v1/ticker/24hr", {"symbol": par}, assinado=False)
                abertura = float((t or {}).get("openPrice") or 0)
            except Exception:
                abertura = 0.0
            if abertura > 0:
                out[par] = abertura
                cache[par] = {"valor": abertura, "ts": agora}
        if faltam:
            estado_a["cruzamentos_abertura_24h"] = cache
            _assistente_estado_salvar(estado_a)
    except Exception:
        pass
    return out


def _assistente_verificar_cruzamentos_analista(estado, alertas, precos, devidos):
    """Tick do analista (§2): roda o tick_cruzamentos do módulo, registra
    ruídos + confirmados no B2 e enfileira os confirmados p/ o trader.
    Nunca levanta; nunca toca nos trades. O dedup usuário×redondo usa
    os alertas que a #79 disparou neste minuto (mesmo nível, mesma
    direção, 15 min)."""
    if _ALERTAS_PRECO_MOD is None:
        return
    try:
        # O tick segue o leque (2 vagas do grupo, sem ancora fixa — P1),
        # nao a watchlist fixa: a vaga rotacionada passa a ser observada e
        # as moedas fora do leque deixam de gerar cruzamentos. Sem chave
        # "leque" no B2, _leque_pares_cache() devolve a watchlist legada
        # (fail-open: nada muda ate o leque existir de verdade).
        pares = _leque_pares_cache() or [BINANCE_SYMBOL]
        # precos_atuais SO com os pares do leque: o tick_cruzamentos
        # itera precos.items() — um par fora do leque aqui voltaria a
        # ser avaliado mesmo com `pares` certo (ex.: precos dos alertas
        # do usuario, que podem ser de qualquer par).
        precos_atuais = {par: (precos or {}).get(par) for par in pares}
        for par in pares:
            if precos_atuais.get(par) is None:
                try:
                    p = _preco_atual(par)
                    precos_atuais[par] = p if isinstance(p, (int, float)) and p > 0 else None
                except Exception:
                    precos_atuais[par] = None
        estado_a = _assistente_estado_carregar()
        estado_crz = estado_a.get("cruzamentos_estado") or {}
        if not isinstance(estado_crz, dict):
            estado_crz = {}
        # Rotacao do leque: a moeda que saiu nao e mais candidata nem
        # consumivel — descarta os pendentes, o cooldown e os candidatos
        # em confirmacao dela. O varredor marcaria os pendentes como
        # expirados em ate 5 min; aqui o descarte e imediato e explicito.
        # Primeiro tick apos o deploy: sem "cruzamentos_leque_visto",
        # so registra o leque atual (nada e descartado).
        visto = estado_a.get("cruzamentos_leque_visto")
        if isinstance(visto, list) and set(visto) != set(pares):
            saiu = [p for p in visto if p not in pares]
            if saiu:
                estado_a["cruzamentos_pendentes"] = [
                    p for p in (estado_a.get("cruzamentos_pendentes") or [])
                    if not (isinstance(p, dict) and p.get("simbolo") in saiu)]
                ultimo_gatilho = estado_a.get("cruzamentos_ultimo_gatilho") or {}
                if isinstance(ultimo_gatilho, dict):
                    for p in saiu:
                        ultimo_gatilho.pop(p, None)
                    estado_a["cruzamentos_ultimo_gatilho"] = ultimo_gatilho
                estado_crz["candidatos"] = [
                    c for c in (estado_crz.get("candidatos") or [])
                    if not (isinstance(c, dict) and c.get("par") in saiu)]
                estado_a["cruzamentos_estado"] = estado_crz
                log("[Cruzamentos] leque mudou (%s); pendentes/cooldowns de %s descartados."
                    % (" + ".join(pares), ", ".join(saiu)))
                _assistente_estado_salvar(estado_a)
        estado_a["cruzamentos_leque_visto"] = list(pares)
        # devidos = [(alerta, preco)] que a #79 disparou neste minuto
        # (é o que o módulo usa p/ o dedup usuário×redondo); sem alerta
        # devido, [] — o analista não depende dos alertas do usuário.
        # O módulo devolve a tupla (confirmados, ruidos, cruz_estado).
        resultado = _ALERTAS_PRECO_MOD.tick_cruzamentos(
            estado_crz, precos_atuais,
            ema200_por_par=_cruzamentos_ema200_por_par(),
            open24h_por_par=_cruzamentos_abertura_24h(pares),
            alertas_usuario_devidos=list(devidos or []),
            agora=time.time())
        if not isinstance(resultado, (tuple, list)) or len(resultado) != 3:
            return
        confirmados, ruidos, estado_crz_novo = resultado
        if isinstance(estado_crz_novo, dict):
            estado_crz = estado_crz_novo
        estado_a["cruzamentos_estado"] = estado_crz
        _assistente_estado_salvar(estado_a)
        # 1) Registro no B2 (ruídos + confirmados, merge por id).
        # Adaptador ESTRITO (fix cruzamentos): o legado devolve None
        # tanto p/ ausente quanto p/ erro e o carregar trataria um teto
        # de Classe B como "arquivo não existe", sobrescrevendo
        # estudos_mercado.json com {"cruzamentos": [1 evento]} — o
        # estrito distingue (FileNotFoundError = ausente de verdade).
        for evento in (ruidos or []) + (confirmados or []):
            ok = _seguro(_ALERTAS_PRECO_MOD.registrar_cruzamento,
                         _assistente_b2_get_estrito, _assistente_b2_existe, _assistente_b2_put,
                         evento)
            if not ok:
                _cruzamento_contar_sem_registro()
        # 2) Confirmados -> fila p/ o próximo ciclo do trader (máx. 20).
        confirmados = confirmados or []
        if confirmados:
            pendentes = estado_a.get("cruzamentos_pendentes") or []
            for evento in confirmados:
                if not any(isinstance(p, dict) and p.get("id") == evento.get("id") for p in pendentes):
                    pendentes.append(evento)
            while len(pendentes) > 20:
                pendentes.pop(0)  # o mais antigo sai (o varredor já o marcaria expirado)
            estado_a["cruzamentos_pendentes"] = pendentes
            _assistente_estado_salvar(estado_a)
            log("[Cruzamentos] %d confirmado(s) enfileirado(s) p/ o próximo ciclo: %s."
                % (len(confirmados),
                   ", ".join("%s %s %s" % (e.get("simbolo"), e.get("origem"), e.get("nivel"))
                             for e in confirmados)))
        for evento in (ruidos or []):
            log("[Cruzamentos] ruído descartado: %s %s %s (pavio, sem confirmação no 2º tick)."
                % (evento.get("simbolo"), evento.get("origem"), evento.get("nivel")))
    except Exception as exc:
        try:
            log("[Cruzamentos] erro no tick do analista: %s" % exc)
        except Exception:
            pass


def _assistente_varrer_cruzamentos_expirados(estado):
    """Varredor 1x/min (§6.2): marca no B2 os eventos confirmados há +5 min
    sem reavaliação (ou órfãos de restart — boot em _inicio_bot_ts, C4)
    e poda a fila de pendentes. Nunca levanta."""
    if _ALERTAS_PRECO_MOD is None:
        return
    try:
        estado_a = _assistente_estado_carregar()
        n = _seguro(_ALERTAS_PRECO_MOD.varrer_expirados,
                    _assistente_b2_get, _assistente_b2_existe, _assistente_b2_put,
                    _inicio_bot_ts, time.time())
        if isinstance(n, int) and n > 0:
            log("[Cruzamentos] varredor marcou %d evento(s) expirado(s)/órfão(s) no B2." % n)
        pendentes = estado_a.get("cruzamentos_pendentes") or []
        vivos, expirados = _ALERTAS_PRECO_MOD.podar_pendentes_expirados(pendentes, time.time())
        if len(vivos) != len(pendentes):
            estado_a["cruzamentos_pendentes"] = vivos
            _assistente_estado_salvar(estado_a)
            log("[Cruzamentos] varredor podou %d pendente(s) expirado(s)." % len(expirados))
    except Exception as exc:
        try:
            log("[Cruzamentos] erro no varredor de cruzamentos: %s" % exc)
        except Exception:
            pass


def _assistente_montar_resumo_manha():
    """Monta o texto do resumo da manhã (não envia)."""
    agora = _assistente_agora_brasilia()
    temas = _assistente_temas()
    tema = temas[agora.weekday() % len(temas)]
    linhas = ["🌅 Bom dia! Resumo da manhã — %s" % agora.strftime("%d/%m/%Y"), ""]
    n_fatos = _assistente_fatos_recentes()
    if n_fatos is None:
        linhas.append("📚 Aprendido: não consegui ler os fatos recentes agora.")
    elif n_fatos == 0:
        linhas.append("📚 Aprendido: nenhum fato novo registrado.")
    elif n_fatos == 1:
        linhas.append("📚 Aprendido: 1 fato registrado na memória.")
    else:
        linhas.append("📚 Aprendido: %d fatos registrados na memória." % n_fatos)
    linhas.extend(_assistente_noticias_briefing())
    linhas.append("📖 Tema de estudo do dia: %s" % tema)
    pendentes = _assistente_propostas_pendentes()
    if pendentes:
        ids = ", ".join(str(p.get("id")) for p in pendentes[:5])
        linhas.append("📬 Propostas pendentes: %d (%s). Responda CONFIRMAR <id> ou CANCELAR <id>."
                      % (len(pendentes), ids))
    else:
        linhas.append("📬 Propostas pendentes: nenhuma.")
    linhas.append("🔍 Índice Ahmia: %s" % _assistente_status_ahmia())
    linhas.extend(_assistente_pendentes_curiosidade_linhas())
    linhas.append("")
    linhas.append("Diga \"ajuda\" para ver o que posso fazer.")
    return "\n".join(linhas)


def _assistente_pendentes_curiosidade_linhas():
    """Secao de aprendizados pendentes (curiosidade) do resumo da manha.

    Tolerante: se o modulo nao existir, se o B2 falhar ou se nao houver
    pendentes, devolve [] e a secao some do resumo, sem erro.
    """
    if not ZEUS_CURIOSIDADE_OK:
        return []
    try:
        pendentes = _CURIOSIDADE_MOD.carregar_pendentes(b2_get=_assistente_b2_get)
    except Exception:
        return []
    try:
        texto = _CURIOSIDADE_MOD.pendentes_para_resumo(pendentes)
    except Exception:
        return []
    if not texto:
        return []
    if isinstance(texto, (list, tuple)):
        return [str(t) for t in texto if str(t).strip()]
    return [str(texto)]


def _assistente_teclado_pendentes_curiosidade():
    """Teclado inline Salvar/Descartar dos pendentes (resumo da manhã).

    Uma linha por pendente, com o ID no botão — o toque cai no mesmo
    handler dos botões do candidato. None sem módulo, sem B2 ou sem
    pendentes: o resumo sai só com o texto SALVAR <id> / DESCARTAR <id>.
    Nunca levanta.
    """
    if not ZEUS_CURIOSIDADE_OK:
        return None
    try:
        pendentes = _CURIOSIDADE_MOD.carregar_pendentes(b2_get=_assistente_b2_get)
        return _CURIOSIDADE_MOD.teclado_pendentes_curiosidade(pendentes)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Pendencias ("Zeus, o que ficou pendente?") — agregacao em tempo de
# consulta, sem registro novo e sem escrita.
#
# As fontes de verdade continuam sendo os arquivos que ja existem; a
# funcao so LE e agrupa:
#   1) candidatos de aprendizado em memoria/pendentes.json (B2), via
#      zeus_curiosidade.carregar_pendentes — NUNCA expiram, so saem
#      com SALVAR/DESCARTAR do Danilo (resolver_pendente);
#   2) propostas em status pendente, mesma fonte do resumo da manha
#      e de "zeus propostas" (_assistente_propostas_pendentes) — so
#      saem com CONFIRMAR/CANCELAR (ou Sim/Nao);
#   3) a pergunta de faixa "Voce quis dizer: 1) 2) 3)" (PR #69), que
#      vive so em memoria (_TG_SPOTIFY_PENDENTE) e expira com o TTL
#      de 10 min — expirada, some da lista.
# As perguntas vagas ("Qual musica voce quer ouvir?", "Qual playlist
# voce quer ouvir?") NAO sao pendencia: sao respondidas na hora, sem
# estado, e nao ha nada para listar depois.
# Lista vazia no B2 nao e "nao sei": so vira "nao consegui ler" quando
# a saude do B2 diz que a leitura falhou (sem_credenciais /
# falha_leitura) — mesmo contrato de _tg_b2_propostas_saude — ou quando
# a saude diz "ok" mas o bruto nao parseia como lista (JSON corrompido:
# carregar colapsa em [], entao _tg_pendencias valida o bruto antes de
# afirmar "Nada pendente."). Nunca inventa pendencia: sem item, responde
# "Nada pendente."
# ---------------------------------------------------------------------------

def _tg_spotify_pendente_viva():
    """Pergunta de faixa ainda aberta: {"termo", "candidatos"} ou None.

    None sem pergunta ou com o TTL de 10 min estourado (a expirada e
    limpa aqui, com a mesma semantica preguicosa de
    _tg_spotify_pendente_responder). Nunca levanta."""
    try:
        cands = _TG_SPOTIFY_PENDENTE.get("candidatos") or []
        if not cands:
            return None
        if time.time() - float(_TG_SPOTIFY_PENDENTE.get("ts") or 0) > _TG_SPOTIFY_PENDENTE_TTL_SEG:
            _tg_spotify_pendente_limpar()
            return None
        return {"termo": str(_TG_SPOTIFY_PENDENTE.get("termo") or ""),
                "candidatos": list(cands)}
    except Exception:
        return None


def _tg_pendencias_formatar(candidatos, propostas, pergunta):
    """Texto curto das pendencias, agrupado por tipo.

    ``candidatos`` / ``propostas``: lista ou None (None = nao consegui
    ler — vira aviso honesto, nunca "nenhum"). ``pergunta``: dict de
    _tg_spotify_pendente_viva ou None. Pura (sem B2, sem estado):
    o harness testa aqui, e o app tem o espelho _zf_pendencias_formatar
    com as mesmas strings. Max. 3 itens por secao + "e mais N"."""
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


def _tg_pendencias():
    """Agrega as pendencias das 3 fontes e formata. So leitura; nunca
    levanta e nunca escreve no B2 (nada aqui resolve pendencia: a
    baixa acontece nos fluxos que ja existem — SALVAR/DESCARTAR,
    CONFIRMAR/CANCELAR, responder 1/2/3 ou o TTL)."""
    candidatos = None
    if ZEUS_CURIOSIDADE_OK and _CURIOSIDADE_MOD is not None:
        try:
            candidatos = _CURIOSIDADE_MOD.carregar_pendentes(
                b2_get=_assistente_b2_get) or []
        except Exception:
            candidatos = None
        if candidatos == []:
            _saude_pend = _tg_b2_pendentes_saude()
            if _saude_pend in ("sem_credenciais", "falha_leitura"):
                candidatos = None
            elif _saude_pend == "ok":
                # O arquivo existe e baixou ("ok"), mas carregar_pendentes
                # devolveu [] — e carregar colapsa ausente/corrompido/
                # erro em [] (zeus_curiosidade._ler_json_b2), enquanto a
                # saude so verifica o download, nao o parse. [] aqui pode
                # ser lista vazia legitima OU JSON corrompido: sem validar
                # o bruto, o corrompido viraria "Nada pendente." inventado.
                # Valida o bruto (lista, ou dict com "pendentes"); se nao
                # parsear, aviso honesto. "sem_espelho" (arquivo ausente)
                # nao passa por aqui: ausente continua sendo vazio
                # legitimo. So leitura, nunca levanta.
                try:
                    _bruto = _assistente_b2_get("memoria/pendentes.json")
                    if isinstance(_bruto, (bytes, bytearray)):
                        _bruto = bytes(_bruto).decode("utf-8")
                    _dados = (_bruto if isinstance(_bruto, (list, dict))
                              else json.loads(_bruto))
                    _bruto_ok = (isinstance(_dados, list) or
                                 (isinstance(_dados, dict)
                                  and isinstance(_dados.get("pendentes"), list)))
                except Exception:
                    _bruto_ok = False
                if not _bruto_ok:
                    candidatos = None
    try:
        propostas = _assistente_propostas_pendentes() or []
    except Exception:
        propostas = None
    if propostas == [] and _tg_b2_propostas_saude() in (
            "sem_credenciais", "falha_leitura"):
        propostas = None
    try:
        pergunta = _tg_spotify_pendente_viva()
    except Exception:
        pergunta = None
    try:
        return _tg_pendencias_formatar(candidatos, propostas, pergunta)
    except Exception:
        return "Não consegui listar as pendências agora. Tenta de novo em instantes."


# ---------------------------------------------------------------------------
# Estado do agendador (memória + arquivo pequeno assistente_estado.json)
# ---------------------------------------------------------------------------

def _assistente_estado_carregar():
    global _ASSISTENTE_ESTADO
    if _ASSISTENTE_ESTADO is not None:
        return _ASSISTENTE_ESTADO
    estado = {"ultimo_resumo_data": "", "ahmia_ultimo_status": "",
              "ahmia_ultima_checagem_ts": 0,
              "ultimo_resumo_noite_data": "",
              "lembretes_ultima_checagem_ts": 0,
              "lembretes_disparados": [],
              "alertas_preco_ultima_checagem_ts": 0,
              "alertas_preco_disparados": [],
              # AL1: estado dos cruzamentos (níveis armados, pendentes, caches).
              "cruzamentos_estado": {},
              "cruzamentos_ema200": {},
              "cruzamentos_abertura_24h": {},
              "cruzamentos_pendentes": [],
              "cruzamentos_ultimo_gatilho": {},
              "cruzamentos_sem_registro_24h": {}}
    try:
        with open(_ASSISTENTE_ESTADO_ARQUIVO, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, dict):
            estado.update(dados)
    except Exception:
        pass
    # AL1: filas transitórias não sobrevivem ao restart (o fato fica no B2;
    # o varredor marca os eventos órfãos). Só limpa o que veio do disco.
    estado.pop("cruzamentos_pendentes", None)
    (estado.get("cruzamentos_estado") or {}).pop("candidatos", None)
    _ASSISTENTE_ESTADO = estado
    return estado


def _assistente_estado_salvar(estado):
    global _ASSISTENTE_ESTADO
    _ASSISTENTE_ESTADO = dict(estado)
    try:
        tmp = _ASSISTENTE_ESTADO_ARQUIVO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_ASSISTENTE_ESTADO, f, ensure_ascii=False)
        os.replace(tmp, _ASSISTENTE_ESTADO_ARQUIVO)
    except Exception as exc:
        try:
            log("[Assistente] não consegui salvar o estado: %s" % exc)
        except Exception:
            pass


# ================= P5: HEARTBEAT DA ANTECIPACAO =================
# Carimbos em assistente_estado.json (arquivo LOCAL — nao depende do B2):
#   vigia_ultima_analise_ts — ultima analise do vigia numa decisao;
#   ponte_ultimo_job_ts — ultimo job PT-* escrito;
#   ponte_ultimo_veredito_ts — ultimo veredito aplicado;
#   antecipacao_ultima_decisao_ts — ultima decisao de trade executada (entrada/saida).
# A analise ao vivo acontece no veredito da ponte (o worker busca noticia fresca por job)
# e na analise do vigia na decisao; a cegueira e: decisoes acontecendo ha >1h sem analise
# ao vivo.
def _antecipacao_heartbeat_marcar(campo):
    """Carimba um instante em assistente_estado.json. Nunca levanta. (P5; corrige a falta da
    parte 1, que CHAMAVA este helper sem defini-lo — o NameError caia no except do vigia e
    anulava a analise da decisao em toda entrada.)"""
    try:
        _estado = _assistente_estado_carregar()
        _estado[campo] = time.time()
        _assistente_estado_salvar(_estado)
    except Exception:
        pass


def _antecipacao_ultima_analise_ts(estado=None):
    """Instante da analise ao vivo mais recente (vigia ou veredito da ponte); 0 se nenhuma."""
    try:
        estado = estado or _assistente_estado_carregar()
        return max(float(estado.get("vigia_ultima_analise_ts") or 0),
                   float(estado.get("ponte_ultimo_veredito_ts") or 0))
    except Exception:
        return 0.0


def _antecipacao_heartbeat_linhas(estado=None):
    """Idade da ultima analise ao vivo, p/ dobrar na linha da decisao do resumo horario (P0.5:
    o relatorio curto tem exatamente 6 campos — as 2 linhas de heartbeat do P5 original nao
    cabem nele; a idade vai dobrada na decisao e o alerta standalone de cegueira continua)."""
    try:
        ultimo = _antecipacao_ultima_analise_ts(estado)
        if not ultimo:
            return "sem análise ao vivo registrada"
        mins = int((time.time() - ultimo) // 60)
        if mins < 1:
            return "análise ao vivo há menos de 1 min"
        if mins < 60:
            return "análise ao vivo há %d min" % mins
        return "análise ao vivo há %d h %d min" % (mins // 60, mins % 60)
    except Exception:
        return "análise ao vivo: idade desconhecida"


def _antecipacao_checar_cegueira():
    """Alerta de cegueira (P5): decisoes de trade acontecendo ha >1h sem analise ao vivo
    (nem vigia, nem veredito da ponte). No maximo 1x/hora por pane. Nunca levanta."""
    try:
        estado = _assistente_estado_carregar()
        agora = time.time()
        dec = float(estado.get("antecipacao_ultima_decisao_ts") or 0)
        if not dec:
            return
        vivo = _antecipacao_ultima_analise_ts(estado)
        if dec <= vivo or agora - vivo <= 3600:
            return
        ultimo = float(estado.get("antecipacao_cegueira_ultimo_alerta_ts") or 0)
        if agora - ultimo < 3600:
            return
        estado["antecipacao_cegueira_ultimo_alerta_ts"] = agora
        _assistente_estado_salvar(estado)
        _tg_enviar_com_voz(
            "⚠️ Zeus cego há mais de 1h: decisões de trade sem análise ao vivo "
            "(nem vigia, nem veredito da ponte). Verificando a ponte e o B2.")
        log("[Antecipacao] Alerta de cegueira enviado (ultima analise ha %.0f min)."
            % ((agora - vivo) / 60.0))
    except Exception:
        pass


def _assistente_entregar_ponte_muse(estado):
    """1x/2 min: busca resultados da ponte e entrega no Telegram."""
    try:
        if _PONTE_MOD is None or not ZEUS_PONTE_OK:
            return 0
        agora_ts = time.time()
        ultima = float(estado.get("ponte_ultima_checagem_ts") or 0)
        if agora_ts - ultima < 120:
            return 0
        estado["ponte_ultima_checagem_ts"] = agora_ts
        pendentes = estado.get("ponte_jobs_pendentes") or []
        if not pendentes:
            _assistente_estado_salvar(estado)
            return 0
        out = _PONTE_MOD.buscar_resultados_muse(
            _PONTE_MOD.adaptador_github(), pendentes, agora=agora_ts)
        estado["ponte_jobs_pendentes"] = out["pendentes"]
        _assistente_estado_salvar(estado)
        for exp in out["expirados"]:
            _tg_enviar_com_voz(_PONTE_MOD.mensagem_entrega(exp, "expirado"),
                               chat_id=exp.get("chat_id"))
        entregues = 0
        for ent in out["entregas"]:
            if ent.get("status") == "pronto" and ent.get("midia"):
                _tg_enviar_midia(ent["midia"], ent.get("mime") or "",
                                 ent.get("chat_id"))
            _tg_enviar_com_voz(
                _PONTE_MOD.mensagem_entrega(ent, ent.get("status")),
                chat_id=ent.get("chat_id"))
            entregues += 1
        return entregues
    except Exception as exc:
        try:
            log("[Ponte] entrega falhou: %s" % exc)
        except Exception:
            pass
        return 0


def _assistente_enviar_rollbacks_cerebro(estado):
    """Envia ao Telegram as propostas de rollback do cerebro (tipo
    cerebro/rollback) que o monitor registrou no B2 e ainda nao foram
    enviadas (hunk F1b). Roda no maximo 1x/hora, pelo agendador.
    Devolve o nº de propostas enviadas. Nunca levanta: sem
    orquestrador, sem B2 ou sem Telegram, so adia para a proxima hora.
    So envia; nunca aplica nada (a aplicacao continua sendo CONFIRMAR
    do Danilo, no orquestrador)."""
    try:
        agora_ts = time.time()
        ultima = float(estado.get("cerebro_rollback_ultimo_envio_ts") or 0)
        if agora_ts - ultima < 3600:
            return 0
        estado["cerebro_rollback_ultimo_envio_ts"] = agora_ts
        _assistente_estado_salvar(estado)
        orc = _tg_orquestrador_agentes()
        if orc is None:
            return 0
        enviadas = 0
        for prop in orc.listar_propostas(status="pendente") or []:
            if not isinstance(prop, dict):
                continue
            if prop.get("tipo") != "cerebro/rollback":
                continue
            if prop.get("enviada_telegram"):
                continue
            if not (prop.get("arquivos") or []):
                continue
            try:
                if not orc.enviar_para_confirmacao(prop):
                    continue
            except Exception:
                continue
            try:
                prop["enviada_telegram"] = True
                prop["enviada_em"] = time.strftime(
                    "%Y-%m-%dT%H:%M:%S-03:00", time.localtime())
                orc.salvar_estado()
                enviadas += 1
            except Exception:
                pass
        return enviadas
    except Exception as exc:
        try:
            log("[Cerebro] envio de rollbacks falhou: %s" % exc)
        except Exception:
            pass
        return 0


# ---------------------------------------------------------------------------
# PONTE DE TRADE (decisao do Danilo 23:30-23:33 -03, 09/12/2026)
# ---------------------------------------------------------------------------
# Tudo que usa LLM no trade passa pela Muse via ponte, junto com a
# Analisa (o papel "analista" do grupo — nao existe agente chamado
# "Analisa" no codigo). Jobs PT-* no mesmo envelope da ponte de midia
# (ponte_muse/pedidos/, origem "trade"), 6 tipos, veredito JSON no
# resultado, timeout/fail-safe por tipo (ver WORKER-TRADE.md). O loop
# de trade NUNCA bloqueia: escreve o job, devolve WAIT no ciclo e
# aplica o veredito quando chega (poll 1x/20 s no agendador,
# _ponte_trade_verificar_e_aplicar). A lista duravel
# ponte_trade_pendentes vive em assistente_estado.json e sobrevive a
# restart. O veredito SUBSTITUI dec_llm/fn_llm; a arbitragem do grupo,
# o veto do gerente de risco e o executor NAO mudam.
# ---------------------------------------------------------------------------

def _json_seguro(obj):
    """Copia JSON-segura de obj (dict/list/str/num/bool/None): valores
    nao-serializaveis viram str; sem isso, o job nao seria escrito."""
    try:
        return json.loads(json.dumps(obj, ensure_ascii=False, default=str))
    except Exception:
        try:
            return json.loads(json.dumps(str(obj), ensure_ascii=False))
        except Exception:
            return None


def _entrada_dados_job(simbolo, lado, sinal, sel, score_ajustado, sl_pct,
                       tp_alvo, custo_rt, preco, saldo_usdt, capital_disp,
                       abertas, linha_rank, linha_cruzamento, linha_vigia,
                       vigia_opiniao, linha_sentimento, sent_lev,
                       watchlist_txt, estrategia, linha_licoes_par,
                       linha_aprendizado, licoes_txt, dados_mercado):
    """Snapshot estruturado do job de entrada (ESPEC §5.3): tudo que a
    Muse precisa para confirmar/vetar, sem depender do prompt."""
    sinal = sinal or {}
    sel = sel or {}
    return _json_seguro({
        "simbolo": simbolo, "lado": lado,
        "score": int(sinal.get("score") or 0),
        "score_ajustado": int(score_ajustado or 0),
        "componentes": sinal.get("componentes"),
        "limiar": sel.get("limiar"), "limiar_base": sel.get("limiar_base"),
        "limiar_motivo": sel.get("limiar_motivo"),
        "limiar_dist_pct": sel.get("limiar_dist"),
        "limiar_cruz_24h": sel.get("limiar_cruz"),
        "limiar_atr_pct": sel.get("limiar_atr"),
        "limiar_vol_x": sel.get("limiar_vol"),
        "rsi": sinal.get("rsi"), "atr_pct": sinal.get("atr_pct"),
        "mom_2h_pct": sinal.get("mom_2h_pct"),
        "tendencia_1h": sinal.get("tendencia_1h"),
        "funding_pct": sinal.get("funding_pct"),
        "ema200_1h": sinal.get("ema200_1h"),
        "cruz_ema200": sinal.get("cruz_ema200"),
        "vol_ratio": sinal.get("vol_ratio"),
        "stop_pct": sl_pct, "tp_alvo_pct": tp_alvo,
        "custo_rt_pct": custo_rt, "preco": preco,
        "saldo_usdt": saldo_usdt, "capital_disp": capital_disp,
        "alavancagem_max": int(BINANCE_MAX_LEVERAGE),
        "abertas": abertas,
        "leque": _leque_pares_cache(),
        "leque_info": _leque_info_job(),
        "linha_rank": linha_rank, "linha_cruzamento": linha_cruzamento,
        "linha_vigia": linha_vigia, "vigia_opiniao": vigia_opiniao,
        "linha_sentimento": linha_sentimento, "sent_lev": sent_lev,
        "watchlist_txt": watchlist_txt, "estrategia": estrategia,
        "linha_licoes_par": linha_licoes_par,
        "linha_aprendizado": linha_aprendizado, "licoes_txt": licoes_txt,
        "dados_mercado": dados_mercado,
    })


def _saida_dados_job(ctx_saida, saida_ctx, sent_lev):
    """Snapshot estruturado do job de saida: o ctx do analista + o
    contexto do gatilho (p/ reconstruir a saida planejada no apply)."""
    return _json_seguro({
        "ctx_saida": ctx_saida,
        "saida_ctx": {"codigo": saida_ctx.get("codigo"),
                      "motivo": saida_ctx.get("motivo"),
                      "pnl": saida_ctx.get("pnl"),
                      "stop": saida_ctx.get("stop"),
                      "degrau": saida_ctx.get("degrau"),
                      "ent_ts": saida_ctx.get("ent_ts"),
                      "lado": saida_ctx.get("lado"),
                      "comp": saida_ctx.get("comp")},
        "sent_lev": sent_lev,
    })


def _saida_ctx_montar(pos, simbolo, saida_ctx_original):
    """Reconstrói o contexto do gatilho de saída com dados FRESCOS
    (pnl/comp/stop atuais) a partir do saida_ctx original (codigo,
    motivo, degrau, ent_ts, lado). Usado pelo apply/timeout da ponte,
    quando a posicao pode ter mudado desde o job."""
    original = saida_ctx_original or {}
    est = carregar_estado()
    pnl, comp = calcular_pnl_liquido(pos, simbolo, est)
    return {
        "codigo": original.get("codigo"),
        "motivo": original.get("motivo"),
        "pnl": pnl,
        "stop": float(est.get(_k("stop_liquido_atual", simbolo)) or 0.0),
        "degrau": int(est.get(_k("ultimo_degrau_armado", simbolo))
                      or original.get("degrau") or 0),
        "ent_ts": original.get("ent_ts"),
        "lado": original.get("lado"),
        "comp": comp,
    }


def _saida_ctx_analista_montar(pos, simbolo, saida_ctx):
    """Monta o ctx do analista de saida (mesma montagem do caminho
    sincrono): teto de perda, estado simulado, pnl/comp. Devolve
    (ctx_saida, teto, est_sim)."""
    # Escada §3: o teto de perda da saida e R (o maior entre o R da posicao e a regra legada).
    # Sem isso, o modulo de saida trataria -0,80% do notional (~1-2 USDT) como stop duro e
    # cortaria o trade em ~0,5R, desfazendo o dimensionamento por R.
    teto = max(_SAIDA_MOD.teto_perda_usdt(abs(pos["qtd"]), pos["entrada"],
                                         MAX_PERDA_NOTIONAL_PCT),
               _risco_r_posicao(est, simbolo, pos) or 0.0)
    est_sim = _saida_estado_sim(simbolo)
    info = dict(_info_vigia.get(simbolo) or {})
    ctx_saida = {
        "simbolo": simbolo, "lado": saida_ctx["lado"],
        "codigo": saida_ctx["codigo"],
        "motivo_planejado": saida_ctx["motivo"],
        "entrada": pos["entrada"], "mark": pos["mark"],
        "pnl_liquido": saida_ctx["pnl"],
        "pnl_nr": saida_ctx["comp"].get("pnl_nr"),
        "taxa_entrada": saida_ctx["comp"].get("taxa_entrada"),
        "taxa_saida_est": saida_ctx["comp"].get("taxa_saida_est"),
        "funding": saida_ctx["comp"].get("funding"),
        "degrau": saida_ctx["degrau"], "stop_liquido": saida_ctx["stop"],
        "teto_perda_usdt": teto,
        "tempo_min": ((time.time() - saida_ctx["ent_ts"]) / 60.0
                      if saida_ctx.get("ent_ts") else None),
        "pico_pnl": info.get("pico_pnl"),
        "parcial_50_feita": bool(carregar_estado().get(
            _k("parcial_50_feita", simbolo))),
        "be_armado": bool(saida_ctx["degrau"] == 0
                          and saida_ctx["stop"] > 0),
    }
    return ctx_saida, teto, est_sim


_EVENTO_TRADE_SEQ = 0  # P0.4: contador de sequencia dos eventos
_EVENTO_TRADE_DEDUP = {}  # (evento,simbolo,lado,stop) -> ts do ultimo relato (anti-spam ponte)
_EVENTO_TRADE_DEDUP_JANELA = {"breakeven": 1800}  # so relato repetitivo; entrada/saida/stop nunca suprimidos


def _evento_trade_duplicado(evento, dados, agora=None):
    """True se o mesmo relato repetitivo ja foi postado na janela (breakeven: 30 min).
    Defesa em profundidade: mesmo se o estado do stop resetar, a ponte nao lota."""
    janela = _EVENTO_TRADE_DEDUP_JANELA.get(evento)
    if not janela:
        return False
    dados = dados or {}
    try:
        stop = round(float(dados.get("stop_usdt")), 6)
    except (TypeError, ValueError):
        stop = None
    chave = (evento, dados.get("simbolo"), dados.get("lado"), stop)
    agora = time.time() if agora is None else agora
    ultimo = _EVENTO_TRADE_DEDUP.get(chave)
    if ultimo is not None and agora - ultimo < janela:
        return True
    _EVENTO_TRADE_DEDUP[chave] = agora
    return False


def _ponte_trade_evento(evento, dados):
    """P0.4: relata UM evento de trade a Muse (CEO) pela ponte — mesmo caminho dos vereditos
    (repo, sem B2 e sem Telegram). O bot SO posta; nao le resultados de eventos (nao entram
    em ponte_trade_pendentes; a analise vive com a Muse). Pedido unico por evento (sem
    chave_decisao; o pedido carrega ts+seq, entao a dedup por pedido do modulo nunca casa),
    prefixo PT (ler_resultado so aceita PT-/PM-), timeout 30 min. Nunca levanta; nunca
    atrasa o trade. Devolve o job_id ou None."""
    global _EVENTO_TRADE_SEQ
    try:
        _PAINEL_SNAP_EVENTO.set()  # painel reflete entrada/fecho ja
    except Exception:
        pass
    try:
        if not _ponte_trade_ativa():
            return None
        if _evento_trade_duplicado(evento, dados):
            return None
        _EVENTO_TRADE_SEQ += 1
        _dados = dict(dados or {})
        _dados["evento"] = evento
        _dados["ts"] = int(time.time())
        _dados["seq"] = _EVENTO_TRADE_SEQ
        _dados.setdefault("simbolo", BINANCE_SYMBOL)
        _pedido = "evento_trade %s %s #%d %d" % (
            evento, _dados.get("simbolo"), _EVENTO_TRADE_SEQ, _dados["ts"])
        gh = _PONTE_MOD.adaptador_github()
        esc = _PONTE_MOD.escalar_para_muse(
            gh, _pedido, "evento_trade", "trade", TG_CHAT_ID,
            prompt=("Relato de trade para a CEO (evento %s, %s): %s"
                    % (evento, _dados.get("simbolo"),
                       str(_dados.get("motivo") or _dados.get("codigo") or "")[:200])),
            dados=_dados, chave_decisao=None, pendentes=None, pendentes_atuais=0)
        if esc.get("ok"):
            log("[EventoTrade] %s %s job %s" % (evento, _dados.get("simbolo"), esc.get("job_id")))
            return esc.get("job_id")
        log("[EventoTrade] falha ao postar %s: %s" % (evento, esc.get("erro")))
        return None
    except Exception as exc:
        log("[EventoTrade] erro ao postar %s: %s" % (evento, exc))
        return None


def _ponte_trade_escrever(tipo, pedido, chave_decisao, prompt, dados):
    """Escreve um job PT-* na fila (mesmo padrao do site de midia).
    Devolve {"ok", "job_id", "duplicado", "erro"}. Guardas: no max.
    1 job pendente por chave_decisao (dedup do modulo) e no max.
    PONTE_TRADE_MAX_PENDENTES jobs de trade no total. Nunca levanta."""
    try:
        if not _ponte_trade_ativa():
            return {"ok": False, "job_id": None, "duplicado": False,
                    "erro": "ponte de trade desligada"}
        estado = _assistente_estado_carregar()
        pend = estado.get("ponte_trade_pendentes") or []
        if not isinstance(pend, list):
            pend = []
        if len(pend) >= PONTE_TRADE_MAX_PENDENTES:
            return {"ok": False, "job_id": None, "duplicado": False,
                    "erro": "fila de trade cheia (%d pendentes)"
                            % PONTE_TRADE_MAX_PENDENTES}
        gh = _PONTE_MOD.adaptador_github()
        esc = _PONTE_MOD.escalar_para_muse(
            gh, pedido, tipo, "trade", TG_CHAT_ID, prompt=prompt,
            dados=dados, chave_decisao=chave_decisao, pendentes=pend,
            pendentes_atuais=len(pend))
        if not esc.get("ok"):
            return esc
        if not esc.get("duplicado"):
            pend.append({
                "job_id": esc["job_id"], "chat_id": TG_CHAT_ID,
                "origem": "trade", "tipo": tipo, "pedido": pedido,
                "chave_decisao": chave_decisao, "dados": dados,
                "criado_ts": time.time()})
            estado["ponte_trade_pendentes"] = pend
            estado["ponte_ultimo_job_ts"] = time.time()  # P5: heartbeat da ponte
            _assistente_estado_salvar(estado)
        return esc
    except Exception as exc:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "falha ao escrever job de trade: %s" % exc}


def _ponte_trade_pendentes(estado=None):
    """Lista duravel de jobs PT-* pendentes (do estado dado ou do
    estado carregado agora)."""
    try:
        if estado is None:
            estado = _assistente_estado_carregar()
        pend = (estado or {}).get("ponte_trade_pendentes") or []
        return [j for j in pend if isinstance(j, dict) and j.get("job_id")]
    except Exception:
        return []


def _ponte_trade_por_chave(chave_decisao, estado=None):
    """Job pendente com esta chave_decisao, ou None."""
    for job in _ponte_trade_pendentes(estado):
        if str(job.get("chave_decisao") or "") == str(chave_decisao):
            return job
    return None


def _ponte_trade_remover(job_id, estado=None):
    """Tira o job da lista duravel (e salva). Devolve True se tirou."""
    try:
        if estado is None:
            estado = _assistente_estado_carregar()
        pend = _ponte_trade_pendentes(estado)
        novo = [j for j in pend if j.get("job_id") != job_id]
        if len(novo) == len(pend):
            return False
        estado["ponte_trade_pendentes"] = novo
        _assistente_estado_salvar(estado)
        return True
    except Exception:
        return False

def _ponte_trade_verificar_e_aplicar(estado):
    """Poll dos PT-* (1x/20 s, chamado pelo agendador): verifica os
    resultados, aplica os vereditos e roda os fail-safes dos
    expirados. Devolve quantos jobs foram resolvidos. Nunca levanta:
    um job ruim nao trava a fila nem o agendador."""
    try:
        if not _ponte_trade_ativa():
            return 0
        agora = time.time()
        ultima = float((estado or {}).get("ponte_trade_ultima_checagem_ts") or 0)
        if agora - ultima < PONTE_TRADE_CHECAGEM_SEG:
            return 0
        estado["ponte_trade_ultima_checagem_ts"] = agora
        _assistente_estado_salvar(estado)
        pend = _ponte_trade_pendentes(estado)
        if not pend:
            return 0
        gh = _PONTE_MOD.adaptador_github()
        out = _PONTE_MOD.buscar_resultados_trade(gh, pend, agora)
        resolvidos = 0
        por_job = {j.get("job_id"): j for j in pend}
        # Jobs ainda esperando: a lista duravel ja vem atualizada.
        estado["ponte_trade_pendentes"] = out.get("pendentes") or []
        _assistente_estado_salvar(estado)
        for entrega in (out.get("entregas") or []):
            job_id = entrega.get("job_id")
            try:
                aplicado = _ponte_trade_aplicar(entrega)
            except Exception as exc:
                aplicado = False
                log("[PonteTrade] falha ao aplicar %s (%s): %s"
                    % (job_id, entrega.get("tipo"), exc))
            if aplicado:
                _seguro(_PONTE_MOD.marcar_entregue, gh, job_id, agora)
                resolvidos += 1
            else:
                # Falha transitória: repoe o job na lista p/ tentar de
                # novo na proxima passada (o veredito continua valido
                # ate o timeout do tipo; depois disso, expira e o
                # fail-safe aplica).
                original = por_job.get(job_id)
                if original is not None:
                    try:
                        _est = _assistente_estado_carregar()
                        atual = _ponte_trade_pendentes(_est)
                        if all(j.get("job_id") != job_id for j in atual):
                            atual.append(original)
                            _est["ponte_trade_pendentes"] = atual
                            _assistente_estado_salvar(_est)
                    except Exception:
                        pass
        for job in (out.get("expirados") or []):
            try:
                _ponte_trade_fail_safe(job)
                resolvidos += 1
            except Exception as exc:
                log("[PonteTrade] falha no fail-safe de %s (%s): %s"
                    % (job.get("job_id"), job.get("tipo"), exc))
        return resolvidos
    except Exception as exc:
        try:
            log("[PonteTrade] erro no poll: %s" % exc)
        except Exception:
            pass
        return 0




# ================= P1: HOLD 20% (fora do trade) ==============================
# Ordem do Danilo 10/12 10:15: 20% do saldo num HOLD spot, fora do trade e
# fora das margens de 20%/40%. Um hold por vez; compra no primeiro momento
# negociavel apos a listagem; alvo padrao +20% ou dia 6; relatorio do 7o dia
# no Telegram (excecao explicita ao P0.5, ordenada por Danilo).
# Estado em B2 memoria/hold.json (via _HOLD_MOD). Em demo o hold e PAPER.
# Travas: demo APLICA (paper); teto de perda por trade NAO aplica (nao e
# trade); kill-switch NAO cobre o hold (livro de futures) — risco sinalizado
# no RELATORIO P1: exposicao de 20% por ate 6 dias, sem stop.
_HOLD_TICK_ULTIMO = 0.0
_HOLD_ESCOLHA_ULTIMO_DIA = ""  # data (AAAA-MM-DD) do ultimo job hold_escolha postado
_HOLD_ESTADO_MEM = None  # copia local do estado do hold (o B2 falha as vezes)


def _hold_http(metodo, url, params=None, headers=None):
    """Adaptador requests p/ o http injetavel de zeus_hold (a assinatura ja
    vai na URL). Devolve (status, json). Nunca levanta."""
    try:
        r = requests.request(metodo, url, params=params, headers=headers or {}, timeout=10)
        try:
            return r.status_code, r.json()
        except Exception:
            return r.status_code, None
    except Exception:
        return 0, None


def _hold_carregar_estado():
    """(estado, ok_b2). Estado do hold: B2, ou a copia em memoria quando o
    B2 falha; sem nenhum dos dois, sem_hold (nunca inventa hold)."""
    global _HOLD_ESTADO_MEM
    try:
        if _HOLD_MOD is not None:
            estado_b2, dados = _seguro(_b2_baixar_detalhado, _HOLD_MOD.HOLD_CHAVE_B2) or ("erro", None)
            if estado_b2 == "ok" and isinstance(dados, dict):
                _HOLD_ESTADO_MEM = dados
                return dados, True
    except Exception:
        pass
    if isinstance(_HOLD_ESTADO_MEM, dict):
        return dict(_HOLD_ESTADO_MEM), False
    return {"status": "sem_hold"}, False


def _hold_salvar_estado(estado):
    """Salva o estado do hold no B2; mantem a copia em memoria. True se o B2 confirmou."""
    global _HOLD_ESTADO_MEM
    _HOLD_ESTADO_MEM = dict(estado)
    try:
        return bool(_seguro(b2_salvar, _HOLD_MOD.HOLD_CHAVE_B2, estado))
    except Exception:
        return False


def _hold_saldo_spot_ou_transferir(valor_usdt):
    """Garante o valor na carteira SPOT (live): usa o saldo spot; se faltar,
    transfere futures->spot so o shortfall. Devolve (True, '') ou (False, motivo).
    Em demo: sempre True (paper — nao ha carteira spot)."""
    if BINANCE_USE_DEMO:
        return True, ""
    if _HOLD_MOD is None:
        return False, "modulo zeus_hold indisponivel"
    saldo_spot = _HOLD_MOD.spot_saldo_usdt(BINANCE_KEY, BINANCE_SECRET, http=_hold_http)
    if saldo_spot is None:
        return False, "nao consegui ler o saldo spot"
    if saldo_spot >= valor_usdt:
        return True, ""
    ok, motivo = _HOLD_MOD.spot_transferir_futures_para_spot(
        valor_usdt - saldo_spot, BINANCE_KEY, BINANCE_SECRET, http=_hold_http)
    if not ok:
        return False, motivo
    return True, ""


def _hold_executar_compra(estado, saldo_usdt):
    """Tenta a compra spot do hold aprovado. Devolve (True, msg) ou (False, motivo).
    Nao listado ainda -> (False, 'nao_listado') (o tick tenta de novo).
    Em demo: fill PAPER no preco de mercado."""
    par = estado.get("par")
    valor = float(estado.get("valor_usdt") or 0.0)
    if _HOLD_MOD is None:
        return False, "modulo zeus_hold indisponivel"
    if not _HOLD_MOD.spot_listado(par, http=_hold_http):
        return False, "nao_listado"
    if BINANCE_USE_DEMO:
        preco = _HOLD_MOD.spot_preco(par, http=_hold_http)
        if not preco:
            return False, "sem preco spot p/ fill paper"
        qtd = valor / preco
        _HOLD_MOD.hold_registrar_compra(estado, preco, qtd)
        _hold_salvar_estado(estado)
        return True, "paper: %s @ %.8g USDT (%.2f USDT)" % (par, preco, valor)
    ok, motivo = _hold_saldo_spot_ou_transferir(valor)
    if not ok:
        return False, motivo
    ok, fill = _HOLD_MOD.spot_comprar(par, valor, BINANCE_KEY, BINANCE_SECRET, http=_hold_http)
    if not ok:
        return False, fill
    _HOLD_MOD.hold_registrar_compra(estado, fill["preco"], fill["qtd"])
    _hold_salvar_estado(estado)
    return True, "%s @ %.8g USDT (%.2f USDT)" % (par, fill["preco"], valor)


def _hold_executar_venda(estado, motivo_venda):
    """Vende o hold aberto (spot ou paper). Devolve (True, texto_relatorio) ou (False, motivo)."""
    par = estado.get("par")
    if _HOLD_MOD is None:
        return False, "modulo zeus_hold indisponivel"
    preco = _HOLD_MOD.spot_preco(par, http=_hold_http)
    if not preco:
        return False, "sem preco spot p/ venda"
    if BINANCE_USE_DEMO:
        _HOLD_MOD.hold_registrar_venda(estado, preco, motivo=motivo_venda)
        _hold_salvar_estado(estado)
        return True, _HOLD_MOD.hold_relatorio_texto(estado)
    ok, fill = _HOLD_MOD.spot_vender(par, float(estado.get("qtd") or 0.0),
                                     BINANCE_KEY, BINANCE_SECRET, http=_hold_http)
    if not ok:
        return False, fill
    _HOLD_MOD.hold_registrar_venda(estado, fill["preco"], motivo=motivo_venda)
    _hold_salvar_estado(estado)
    return True, _HOLD_MOD.hold_relatorio_texto(estado)


def _hold_reserva_margem():
    """Reserva do hold (demo paper) a subtrair da base de margem do trade.
    Usa so a copia em memoria do estado (sem leitura de B2 a cada ciclo —
    o tick do hold atualiza a copia)."""
    try:
        if _HOLD_MOD is None or not BINANCE_USE_DEMO:
            return 0.0
        if not isinstance(_HOLD_ESTADO_MEM, dict):
            return 0.0
        return float(_HOLD_MOD.hold_reserva_margem(_HOLD_ESTADO_MEM, True) or 0.0)
    except Exception:
        return 0.0


def _hold_aplicar_escolha(entrega):
    """Aplica o veredito hold_escolha da ponte: valida (ponte), cria o estado
    e tenta a compra na hora (se ja listado). Sem hold ativo e sem escolha
    valida: nada muda. Devolve True (job resolvido)."""
    if _HOLD_MOD is None or _PONTE_MOD is None:
        return True
    veredito = entrega.get("veredito") or {}
    ok, erro, norm = _PONTE_MOD.validar_veredito("hold_escolha", veredito)
    if not ok:
        log("[Hold] veredito hold_escolha invalido: %s" % erro)
        return True
    if not norm.get("moeda"):
        log("[Hold] grupo nao escolheu moeda neste ciclo (moeda null).")
        return True
    estado, _ok_b2 = _hold_carregar_estado()
    if not _HOLD_MOD.hold_pode_escolher(estado):
        log("[Hold] escolha %s ignorada: ja ha hold %s." % (norm["moeda"], estado.get("status")))
        return True
    saldo_info = _seguro(consultar_saldo)
    saldo_usdt = float((saldo_info or {}).get("saldo") or 0.0)
    valor = _HOLD_MOD.hold_valor_alocado(saldo_usdt)
    if valor < _HOLD_MOD.HOLD_SPOT_MIN_NOTIONAL_USDT:
        log("[Hold] saldo %.2f USDT: 20%% (%.2f) abaixo do minimo spot." % (saldo_usdt, valor))
        return True
    estado = _HOLD_MOD.hold_novo_estado(norm["moeda"], norm.get("motivo") or "",
                                        norm.get("alvo_pct"), valor_usdt=valor)
    _hold_salvar_estado(estado)
    _seguro(_ponte_trade_evento, "hold_escolha", {
        "moeda": norm["moeda"], "alvo_pct": norm.get("alvo_pct"),
        "valor_usdt": valor, "motivo": norm.get("motivo") or ""})
    ok, msg = _hold_executar_compra(estado, saldo_usdt)
    if ok:
        log("[Hold] compra: %s" % msg)
        _seguro(_ponte_trade_evento, "hold_compra", {
            "moeda": norm["moeda"], "preco_compra": estado.get("preco_compra"),
            "qtd": estado.get("qtd"), "valor_usdt": valor})
    elif msg == "nao_listado":
        log("[Hold] %s ainda nao listado; aguardando listagem (ate 7 dias)." % norm["moeda"])
    else:
        log("[Hold] compra falhou: %s" % msg)
        _seguro(_ponte_trade_evento, "hold_erro", {"moeda": norm["moeda"], "motivo": msg})
    return True


def _hold_postar_escolha(estado):
    """Posta o job hold_escolha 1x/dia (a Muse pesquisa pre-vendas /
    lancamentos / listagens novas e devolve a moeda + alvo). So com a
    ponte ativa e sem hold ativo. Nunca levanta."""
    global _HOLD_ESCOLHA_ULTIMO_DIA
    try:
        if not _ponte_trade_ativa():
            return
        hoje = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 3600))
        if _HOLD_ESCOLHA_ULTIMO_DIA == hoje:
            return
        estado_local = _assistente_estado_carregar()
        if estado_local.get("hold_escolha_ultimo_dia") == hoje:
            _HOLD_ESCOLHA_ULTIMO_DIA = hoje
            return
        saldo_info = _seguro(consultar_saldo) or {}
        saldo_usdt = float(saldo_info.get("saldo") or 0.0)
        prompt = ("HOLD 20% (fora do trade): pesquise pre-vendas, lancamentos e "
                  "listagens novas de criptomoedas na Binance e fora dela e escolha "
                  "UMA moeda p/ um hold de ate 6 dias com 20% do saldo (spot, sem "
                  "alavancagem, sem funding). A compra spot acontece no primeiro "
                  "momento negociavel apos a listagem na Binance; se nao listar em "
                  "7 dias o hold e cancelado. Prefira lancamento/listagem com data "
                  "confirmada e catalisador real; evite meme sem utilidade e topo "
                  "de pump. Se nao houver candidato com conviccao, responda moeda null. "
                  "Responda APENAS um JSON valido com: {\"moeda\": \"XXXUSDT\"|null, "
                  "\"alvo_pct\": number|null, \"motivo\": \"texto curto em portugues\"}")
        dados = {"saldo_usdt": saldo_usdt,
                 "valor_hold_usdt": _HOLD_MOD.hold_valor_alocado(saldo_usdt)}
        esc = _seguro(_ponte_trade_escrever, "hold_escolha",
                      "hold 20% — escolha da moeda do dia", "hold_escolha:%s" % hoje,
                      prompt, dados)
        if esc and esc.get("ok"):
            _HOLD_ESCOLHA_ULTIMO_DIA = hoje
            estado_local["hold_escolha_ultimo_dia"] = hoje
            _assistente_estado_salvar(estado_local)
            log("[Hold] job hold_escolha postado (%s)." % esc.get("job_id"))
    except Exception as exc:
        log("[Hold] falha ao postar hold_escolha: %s" % exc)


def _hold_tick():
    """Tick do HOLD (P1), chamado pela rotina de trade no max. 1x/15 min.
    1) sem hold: posta o job hold_escolha 1x/dia (so com a ponte ativa);
    2) aguardando listagem: tenta a compra; sem listar em 7 dias, cancela;
    3) aberto: alvo ou dia 6 -> vende + relatorio do 7o dia no Telegram.
    Nunca levanta; nunca manda mensagem por trade (so o relatorio do hold)."""
    global _HOLD_TICK_ULTIMO
    try:
        if _HOLD_MOD is None:
            return
        agora = time.time()
        if agora - _HOLD_TICK_ULTIMO < 900:
            return
        _HOLD_TICK_ULTIMO = agora
        estado, _ok_b2 = _hold_carregar_estado()
        status = estado.get("status") or "sem_hold"
        if status in ("sem_hold", "vendido"):
            _hold_postar_escolha(estado)
            return
        if status == "aguardando_listagem":
            if _HOLD_MOD.hold_espera_listagem_estourada(estado, agora):
                par = estado.get("par")
                estado["cancelado"] = {"par": par, "motivo": "sem listagem em 7 dias",
                                       "ts": agora}
                estado["status"] = "sem_hold"
                _hold_salvar_estado(estado)
                log("[Hold] %s nao listou em %d dias: hold cancelado."
                    % (par, _HOLD_MOD.HOLD_ESPERA_LISTAGEM_DIAS))
                _seguro(_ponte_trade_evento, "hold_cancelado", {"moeda": par, "motivo": "sem listagem em 7 dias"})
                return
            saldo_info = _seguro(consultar_saldo)
            saldo_usdt = float((saldo_info or {}).get("saldo") or 0.0)
            ok, msg = _hold_executar_compra(estado, saldo_usdt)
            if ok:
                log("[Hold] compra (listagem): %s" % msg)
                _seguro(_ponte_trade_evento, "hold_compra", {
                    "moeda": estado.get("par"), "preco_compra": estado.get("preco_compra"),
                    "qtd": estado.get("qtd"), "valor_usdt": estado.get("valor_usdt")})
            elif msg != "nao_listado":
                log("[Hold] compra falhou: %s" % msg)
                _seguro(_ponte_trade_evento, "hold_erro", {"moeda": estado.get("par"), "motivo": msg})
            return
        if status == "aberto":
            preco = _HOLD_MOD.spot_preco(estado.get("par"), http=_hold_http)
            if not preco:
                return
            acao, motivo = _HOLD_MOD.hold_deve_vender(estado, preco, agora)
            if not acao:
                return
            ok, texto = _hold_executar_venda(estado, motivo)
            if not ok:
                log("[Hold] venda falhou: %s" % texto)
                _seguro(_ponte_trade_evento, "hold_erro", {"moeda": estado.get("par"), "motivo": texto})
                return
            _seguro(_ponte_trade_evento, "hold_venda", {
                "moeda": estado.get("par"), "preco_venda": estado.get("preco_venda"),
                "lucro_usdt": estado.get("lucro_usdt"), "motivo": motivo})
            _seguro(_ponte_trade_evento, "hold_relatorio", {"texto": texto})
            # Relatorio do 7o dia no Telegram (excecao explicita ao P0.5,
            # ordenada por Danilo 10/12 10:15): moeda, precos, lucro, dias.
            _seguro(_tg_enviar_com_voz, texto)
            return
    except Exception as exc:
        log("[Hold] tick falhou: %s" % exc)


# ================= FIM P1: HOLD 20% ==========================================


def _ponte_trade_aplicar(entrega):
    """Aplica UM veredito (ou entrega de erro) pelo tipo. Devolve True
    quando o job esta resolvido (aplicado ou fail-safe executado) e
    False so em falha transitória (o job volta p/ a fila)."""
    _seguro(_antecipacao_heartbeat_marcar, "ponte_ultimo_veredito_ts")  # P5: heartbeat da ponte
    tipo = entrega.get("tipo")
    if entrega.get("status") == "erro":
        # A Muse falhou ou o veredito era invalido: fail-safe do tipo.
        log("[PonteTrade] %s %s: erro (%s); fail-safe do tipo."
            % (tipo, entrega.get("job_id"),
               entrega.get("erro") or "sem detalhe"))
        return _ponte_trade_fail_safe(entrega)
    try:
        if tipo == "entrada":
            return _ponte_trade_aplicar_entrada(entrega)
        if tipo == "entrada_boato":
            return _ponte_trade_aplicar_entrada_boato(entrega)
        if tipo == "saida":
            return _ponte_trade_aplicar_saida(entrega)
        if tipo == "sentimento_lote":
            return _ponte_trade_aplicar_sentimento(entrega)
        if tipo == "estudo":
            return _ponte_trade_aplicar_estudo(entrega)
        if tipo == "auditoria":
            return _ponte_trade_aplicar_auditoria(entrega)
        if tipo == "hold_escolha":
            return _hold_aplicar_escolha(entrega)
        if tipo == "vigia_sugestao":
            return _ponte_trade_aplicar_vigia_sugestao(entrega)
        log("[PonteTrade] tipo desconhecido %r; job descartado." % tipo)
        return True
    except Exception as exc:
        log("[PonteTrade] falha ao aplicar %s (%s): %s"
            % (entrega.get("job_id"), tipo, exc))
        return False


def _ponte_trade_fail_safe(entrega_ou_job):
    """Fail-safe por tipo quando o veredito nao chegou (timeout) ou
    veio com erro. ``entrega_ou_job``: entrega ou job (ambos trazem
    "tipo" e "dados"). Devolve True (o job esta resolvido — o
    fail-safe nunca re-tenta: o trade ja foi decidido pelo timeout)."""
    tipo = (entrega_ou_job or {}).get("tipo")
    dados = (entrega_ou_job or {}).get("dados") or {}
    job_id = (entrega_ou_job or {}).get("job_id")
    try:
        if tipo == "entrada":
            simbolo = dados.get("simbolo")
            _seguro(_grupo_registrar_nao_entrada, simbolo,
                    dados.get("score"), dados.get("limiar"),
                    "Muse sem veredito p/ %s %s (job %s); entrada pulada "
                    "(fail-closed)." % (simbolo, dados.get("lado"), job_id),
                    "ponte_trade_timeout")
            log("[PonteTrade] entrada %s: sem veredito (job %s); trade "
                "pulado (fail-closed)." % (simbolo, job_id))
            return True
        if tipo == "entrada_boato":
            log("[PonteTrade] boato %s: sem veredito (job %s); nao "
                "avaliado neste ciclo (fail-closed, reavaliado no proximo "
                "job de boato da ponte)." % (dados.get("par"), job_id))
            return True
        if tipo == "hold_escolha":
            log("[PonteTrade] hold_escolha %s: sem veredito (job %s); sem "
                "hold neste ciclo (fail-closed, tenta de novo amanha)."
                % (job_id, job_id))
            return True
        if tipo == "vigia_sugestao":
            # Fail-safe: a sugestao expira (nada muda no leque); a
            # proxima varredura (20 min) reavalia o candidato.
            log("[PonteTrade] vigia_sugestao %s: sem veredito (job %s); "
                "sugestao expira (reavaliada na proxima varredura)."
                % (job_id, job_id))
            return True
        if tipo == "saida":
            return _ponte_trade_saida_timeout(dados, job_id)
        if tipo == "sentimento_lote":
            # P0 (redirecionamento 10/12): veredito de sentimento_lote DESCARTADO — a varredura
            # morreu; nada dela e escrito no B2.
            log("[PonteTrade] sentimento_lote descartado (job %s): varredura desativada." % job_id)
            return True
        if tipo == "estudo":
            log("[PonteTrade] estudo %s: sem veredito (job %s); tema "
                "pulado nesta rodada (fail-open)."
                % (dados.get("tema"), job_id))
            return True
        if tipo == "auditoria":
            texto = dados.get("texto_estatisticas") or ""
            log("[PonteTrade] auditoria: sem veredito (job %s); "
                "enviando sem comentario (fail-open)." % job_id)
            _auditoria_enviar(texto)
            return True
        log("[PonteTrade] fail-safe desconhecido p/ tipo %r; job "
            "descartado." % tipo)
        return True
    except Exception as exc:
        log("[PonteTrade] falha no fail-safe de %s (%s): %s"
            % (job_id, tipo, exc))
        return True


def _ponte_trade_saida_timeout(dados, job_id):
    """Fail-safe de saida (timeout ou erro): executa a saida como
    planejado, com dados FRESCOS (a posicao pode ter mudado). O stop
    de emergencia segue armado ate fechar_posicao. Devolve True."""
    try:
        dados = dados or {}
        ctx_job = dados.get("ctx_saida") or {}
        saida_ctx_job = dados.get("saida_ctx") or {}
        simbolo = ctx_job.get("simbolo") or saida_ctx_job.get("simbolo")
        if not simbolo:
            log("[PonteTrade] saida: job %s sem simbolo; descartado."
                % job_id)
            return True
        pos = _seguro(_posicao_detalhe, simbolo)
        if not pos or not pos.get("qtd"):
            log("[PonteTrade] saida %s: posicao ja fechada (job %s); "
                "nada a fazer." % (simbolo, job_id))
            _saida_em_consulta.pop(simbolo, None)
            return True
        saida_ctx = _saida_ctx_montar(pos, simbolo, saida_ctx_job)
        log("[PonteTrade] saida %s: sem veredito (job %s); sai como "
            "planejado (fail-safe SAIR)." % (simbolo, job_id))
        _saida_executar_planejada(pos, simbolo, saida_ctx)
        _saida_em_consulta.pop(simbolo, None)
        return True
    except Exception as exc:
        log("[PonteTrade] falha no fail-safe de saida (job %s): %s"
            % (job_id, exc))
        return True


def _ponte_trade_aplicar_vigia_sugestao(entrega):
    """Aplica o veredito vigia_sugestao: re-valida (ponte). IGNORAR
    nao muda nada; ACEITAR sem vaga aceita o achado sem ocupar vaga;
    ACEITAR com vaga tenta definir a vaga no B2 (espelho da rotacao
    P1: sucesso invalida o cache do leque, falha loga sem invalidar
    — a proxima varredura reavalia). Devolve True (job resolvido)."""
    if _PONTE_MOD is None or _SENTIMENTO_MOD is None:
        return True
    veredito = entrega.get("veredito") or {}
    ok, erro, norm = _PONTE_MOD.validar_veredito("vigia_sugestao", veredito)
    if not ok:
        log("[Vigia20] veredito vigia_sugestao invalido: %s" % erro)
        return True
    if norm.get("acao") != "ACEITAR":
        log("[Vigia20] sugestao ignorada pela Muse (%s)."
            % (norm.get("motivo") or "sem motivo"))
        return True
    vaga = norm.get("vaga")
    if not vaga:
        log("[Vigia20] achado aceito sem vaga (%s)."
            % (norm.get("motivo") or "sem motivo"))
        return True
    par = vaga["par"]
    motivo = vaga.get("motivo") or ""
    # TRAVA DA VAGA (Danilo 14:24): a vaga 1 esta travada em BTWUSDT.
    # A trava so cai por (a) entrada no BTW (ver
    # _trade_executar_entrada_aprovada), (b) score fresco do BTW < 3,
    # ou (c) destravar explicito no veredito (grupo/Danilo). Aqui so
    # tratamos (b) e (c) ANTES da tentativa; o bloqueio em si e do
    # definir_vaga (recusa so quando o alvo e a vaga travada — com
    # vaga vazia a sugestao a preenche e a trava fica).
    _travada = _seguro(_leque_trava_vigente)
    _par_travado = (_travada or {}).get("par")
    if _par_travado and par != _par_travado:
        if bool((veredito or {}).get("destravar")):
            _seguro(_leque_liberar_trava, _par_travado,
                    "destravar explicito no veredito (grupo)")
        else:
            _seguro(_leque_trava_liberada_por_score, _par_travado)
    # destravar explicito no veredito (grupo) repassado ao definir_vaga_b2:
    # o pre-check acima ja libera a trava, mas se essa liberacao falhar
    # em silencio o repasse ainda autoriza a troca da vaga travada.
    ok_rot = bool(_seguro(_SENTIMENTO_MOD.definir_vaga_b2,
                          _estudos_b2_get_estrito, _assistente_b2_existe,
                          _assistente_b2_put, par, motivo,
                          travar=(LEQUE_TRAVA_SEMENTE["motivo"]
                                  if par == LEQUE_TRAVA_SEMENTE["par"] else None),
                          destravar=bool((veredito or {}).get("destravar"))))
    if not ok_rot:
        # NB5: o par ja pode estar no leque (a sugestao repetiu o
        # par da vaga) — nesse caso nao e falha no B2, e "ja esta
        # no leque". O _leque_par_no_leque carrega fresco e nunca
        # levanta; em duvida, cai no log de falha no B2.
        if _seguro(_leque_par_no_leque, par):
            log("[Vigia20] %s ja esta no leque; nada muda." % par)
            return True
        # FALLBACK CACHE (leque 11/12): o caminho estrito
        # (definir_vaga_b2) falhou na carga/salvamento fresco, mas o
        # bot ja tem os estudos em cache — o MESMO download que os
        # ciclos usam (fonte R2 fresca, zero leitura nova no B2).
        # Aplica a troca numa copia do cache e salva: primeiro o
        # caminho normal (_assistente_b2_put, que roteia R2/B2 e
        # nunca faz PUT parcial no B2 — invariante B1); se ele
        # falhar, salva SO no R2 + cura (padrao ja sancionado p/
        # dict parcial — a cura das 21:00 dobra de volta p/ o B2
        # sem apagar nada). Nada aqui toca em segredo, stop, teto
        # de perda, kill-switch, demo ou margem.
        try:
            _dados_cache = _estudos_comuns_cache_get()
            _ok_fb = False
            if isinstance(_dados_cache, dict) and _dados_cache.get("leque"):
                _copia = json.loads(json.dumps(_dados_cache))
                # definir_vaga devolve (ok, msg) — tupla; bool((False, msg))
                # seria True. Checar o elemento [0].
                _def = _seguro(_SENTIMENTO_MOD.definir_vaga, _copia, par,
                               motivo,
                               travar=(LEQUE_TRAVA_SEMENTE["motivo"]
                                       if par == LEQUE_TRAVA_SEMENTE["par"] else None),
                               destravar=bool((veredito or {}).get("destravar")))
                if isinstance(_def, tuple) and len(_def) >= 1 and _def[0]:
                    _corpo = json.dumps(_copia, ensure_ascii=False).encode("utf-8")
                    if bool(_seguro(_assistente_b2_put, GRUPO_ESTUDOS_B2, _corpo)):
                        _ok_fb = True
                    else:
                        try:
                            from zeus_r2_espelho import espelhar_put as _r2_espelhar
                            from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
                            if bool(_r2_espelhar(GRUPO_ESTUDOS_B2, _corpo,
                                                 "application/json", log_fn=log)):
                                _r2_marcar(GRUPO_ESTUDOS_B2)
                                _ok_fb = True
                        except Exception:
                            _ok_fb = False
            if _ok_fb:
                _leque_cache.update(ts=0.0, pares=None)
                log("[Vigia20] vaga definida (fallback cache): %s (%s)."
                    % (par, motivo))
                # Prova viva da troca (12/12, best-effort): reler
                # fresco e logar se o par entrou de fato — o
                # .entregue so prova consumo do veredito.
                log("[Vigia20] confirmacao pos-ACEITAR %s: %s."
                    % (par, "no leque" if _seguro(_leque_par_no_leque, par)
                       else "NAO confirmado no leque fresco"))
                return True
        except Exception:
            pass
        _travada2 = _seguro(_leque_trava_vigente)
        _par_travado2 = (_travada2 or {}).get("par")
        if _par_travado2 and par != _par_travado2:
            log("[Vigia20] vaga travada em %s; sugestao %s nao substitui "
                "(trava Danilo 14:24 — so o grupo destrava)." % (_par_travado2, par))
        else:
            log("[Vigia20] definir vaga %s falhou no B2; nada mudou "
                "(tenta na proxima varredura)." % par)
        return True
    _leque_cache.update(ts=0.0, pares=None)
    log("[Vigia20] vaga definida: %s (%s)." % (par, motivo))
    # Prova viva da troca (12/12, best-effort): reler fresco e
    # logar se o par entrou de fato — o .entregue so prova
    # consumo do veredito, nao persistencia da vaga.
    log("[Vigia20] confirmacao pos-ACEITAR %s: %s."
        % (par, "no leque" if _seguro(_leque_par_no_leque, par)
           else "NAO confirmado no leque fresco"))
    return True


def _ponte_trade_aplicar_entrada(entrega):
    """Aplica o veredito de entrada: WAIT -> registra nao-entrada;
    confirmacao -> REVALIDA (score/preco/vaga/portoes/arbitragem
    frescos) e executa via _trade_executar_entrada_aprovada; lado
    oposto ao esperado -> WAIT (veto, igual ao caminho sincrono).
    Devolve True quando resolvido."""
    dados = entrega.get("dados") or {}
    veredito = entrega.get("veredito") or {}
    job_id = entrega.get("job_id")
    simbolo = dados.get("simbolo")
    lado = dados.get("lado")
    acao_v = str(veredito.get("acao") or "WAIT").upper()
    motivo_v = str(veredito.get("motivo") or "")
    latencia = entrega.get("latencia_seg")
    # Teto de margem total autorizado pelo veredito da Muse (% do saldo;
    # None = padrão do grupo, 20%). Só um veredito válido traz acima de 20.
    margem_max_pct = veredito.get("margem_max_pct")
    ponte_info = {"job_id": job_id, "origem": "muse_ponte",
                  "veredito": acao_v, "latencia_seg": latencia,
                  "revalidado": False, "margem_max_pct": margem_max_pct}
    if acao_v != lado:
        # WAIT ou lado oposto: nao entra. O lado oposto e veto (o
        # prompt diz "Nao proponha o lado oposto"); o veredito da
        # Muse e auditado via nao_entradas, nao via vetos do LLM.
        motivo = ("Muse nao confirmou %s %s: %s (job %s)"
                  % (lado, simbolo, motivo_v or "sem motivo", job_id))
        _seguro(_grupo_registrar_nao_entrada, simbolo, dados.get("score"),
                dados.get("limiar"), motivo, "ponte_trade")
        _seguro(_vigia_gravar_resumo_muse, simbolo,
                dados.get("vigia_opiniao"), motivo_v)
        log("[PonteTrade] entrada %s %s: WAIT da Muse (job %s); sem "
            "entrada." % (simbolo, lado, job_id))
        return True
    # Confirmacao: revalidacao obrigatoria com dados FRESCOS (ESPEC §5.6).
    motivo_rej = None
    sinal = _seguro(calcular_sinal_tecnico, simbolo)
    if not sinal:
        motivo_rej = "sem dados tecnicos na revalidacao"
    saldo_info = _seguro(consultar_saldo) if motivo_rej is None else None
    saldo_usdt = float(saldo_info.get("saldo") or 0.0) if saldo_info else 0.0
    capital_disp = (float(saldo_info.get("disponivel") or saldo_usdt)
                    if saldo_info else saldo_usdt)
    res_detalhado = _seguro(_resultados_cache) or {}
    sel = {}
    if motivo_rej is None:
        sel = _seguro(_avaliar_candidato, simbolo, sinal, saldo_usdt,
                      res_detalhado) or {}
        if not sel.get("eligivel"):
            motivo_rej = "revalidacao: %s" % (
                sel.get("motivo") or "sem elegibilidade")
    preco = None
    if motivo_rej is None:
        preco = _seguro(_preco_atual, simbolo) or 0.0
        preco_job = float(dados.get("preco") or 0.0)
        if not preco or not preco_job:
            motivo_rej = "revalidacao: sem preco"
        elif (abs(preco - preco_job) / preco_job * 100.0
              > PONTE_TRADE_TOLERANCIA_PRECO_PCT):
            motivo_rej = ("revalidacao: preco mudou %+.2f%% (> %.1f%%): "
                          "%s -> %s"
                          % ((preco - preco_job) / preco_job * 100.0,
                             PONTE_TRADE_TOLERANCIA_PRECO_PCT,
                             preco_job, preco))
    abertas = None
    if motivo_rej is None:
        abertas = _seguro(_posicoes_abertas)
        if abertas is None:
            motivo_rej = "revalidacao: sem leitura das posicoes abertas"
        elif any((p or {}).get("simbolo") == simbolo for p in abertas):
            motivo_rej = "revalidacao: posicao ja aberta em %s" % simbolo
        elif len(abertas) >= MAX_POSICOES_ABERTAS:
            motivo_rej = ("revalidacao: sem vaga livre (%d aberta(s))"
                          % len(abertas))
    if motivo_rej is not None:
        motivo = ("Muse confirmou %s %s, mas %s; entrada pulada "
                  "(job %s)." % (lado, simbolo, motivo_rej, job_id))
        _seguro(_grupo_registrar_nao_entrada, simbolo, dados.get("score"),
                dados.get("limiar"), motivo, "ponte_trade")
        _seguro(_vigia_gravar_resumo_muse, simbolo,
                dados.get("vigia_opiniao"), motivo_v)
        _seguro(_registrar_nao_execucao, job_id, simbolo, lado, "revalidacao", motivo_rej, {"margem_max_pct": margem_max_pct, "stop_pct": veredito.get("stop_pct"), "tp_pct": veredito.get("tp_pct"), "preco": preco})
        log("[PonteTrade] entrada %s %s: %s" % (simbolo, lado, motivo_rej))
        return True
    # Revalidado: executa com dados frescos (mesma cauda do caminho
    # sincrono, com o carimbo da ponte no registro do grupo).
    av = _avaliar_direcoes(sinal)
    sent_lev = _seguro(_grupo_sentimento_levantar, simbolo) or {}
    _linha_vigia, vigia_opiniao = _vigia_analisar_decisao(simbolo, lado)
    decisao = {"acao": lado,
               "motivo": "[%+d] %s" % (int(sinal.get("score") or 0),
                                       motivo_v[:140]),
               "tamanho": 0, "simbolo": simbolo}
    _anotar_decisao(decisao, av)
    log_acao = {"simbolo": simbolo, "preco": preco, "sinal": sinal,
                "direcao_avaliada": av.get("direcao"),
                "score": sinal.get("score"), "ts": time.time(),
                "decisao": decisao}
    estado = carregar_estado()
    prop_vaga = veredito.get("vaga") or veredito.get("segunda_vaga") or {}
    ponte_info["revalidado"] = True
    # Gatilho de reavaliacao (Danilo 2026-12-14 08:10): campo explicito
    # no veredito + reconferencia com sinal fresco. Invalido = WAIT
    # (fail-closed, sem cair no padrao com margem grande).
    custo_gatilho = _custo_total_taxas_pct(lado, sinal.get("funding_pct"))
    gatilho_ok, gatilho_erro, gatilho_info = _validar_gatilho_reavaliacao(
        veredito, sinal, margem_max_pct, custo_gatilho)
    if gatilho_erro:
        motivo = ("Muse confirmou %s %s, mas %s; entrada pulada "
                  "(job %s)." % (lado, simbolo, gatilho_erro, job_id))
        _seguro(_grupo_registrar_nao_entrada, simbolo, dados.get("score"),
                dados.get("limiar"), motivo, "ponte_trade")
        _seguro(_vigia_gravar_resumo_muse, simbolo,
                dados.get("vigia_opiniao"), motivo_v)
        _seguro(_registrar_nao_execucao, job_id, simbolo, lado, "gatilho", gatilho_erro, {"margem_max_pct": margem_max_pct, "stop_pct": veredito.get("stop_pct"), "tp_pct": veredito.get("tp_pct"), "preco": preco})
        log("[PonteTrade] entrada %s %s: %s" % (simbolo, lado, gatilho_erro))
        return True
    if gatilho_ok:
        ponte_info["gatilho_reavaliacao"] = gatilho_info
        log("[PonteTrade] gatilho reavaliacao %s %s: waits=%s andar=%.2f%% "
            "vol=%.2fx rsi=%.1f R:R liq=%.2fx margem=%.0f%% (job %s)"
            % (simbolo, lado, gatilho_info["waits"], gatilho_info["andar_pct"],
               gatilho_info["vol_ratio_fresco"], gatilho_info["rsi_fresco"],
               gatilho_info["rr_liquido"], gatilho_info["margem_max_pct"], job_id))
    # Stop/alvo flexiveis (Equipe Zeus): campos validos do veredito vencem
    # o padrao 2xATR do sel; sem campos validos, um pendente valido do
    # boato (<=24h) e consumido; senao, padrao identico ao de hoje.
    # Piso R:R = RR_MINIMO (1,8) p/ todos os scores; no gatilho validado,
    # piso liquido 1,5x (unica excecao aprovada).
    stop_efetivo, tp_efetivo, stop_tp_origem = _resolver_stop_tp(
        sel.get("sl_pct"), sel.get("tp_alvo"), veredito,
        gatilho_ok=gatilho_ok, custo_pct=custo_gatilho if gatilho_ok else None)
    if stop_tp_origem == "padrao_atr":
        _pend = _STOP_TP_VEREDITO_PENDENTE.pop(simbolo, None)
        if _pend and _pend[2] > time.time():
            _s_pend, _t_pend = _validar_stop_tp_veredito(
                _pend[0], _pend[1])
            if _s_pend is not None:
                stop_efetivo, tp_efetivo = _s_pend, _t_pend
                stop_tp_origem = "veredito_boato"
    if stop_tp_origem != "padrao_atr":
        # Consistencia: gerente de risco/dimensionamento leem sel.sl_pct —
        # sem isto eles avaliariam o stop padrao com a quantidade ja
        # dimensionada pelo stop do veredito (teto registrado errado e
        # margem conferida com quantidade maior que a real).
        sel = dict(sel)
        sel["sl_pct"] = stop_efetivo
        sel["tp_alvo"] = tp_efetivo
    ponte_info["stop_pct"] = stop_efetivo
    ponte_info["tp_pct"] = tp_efetivo
    ponte_info["stop_tp_origem"] = stop_tp_origem
    decisao = _trade_executar_entrada_aprovada({
        "simbolo": simbolo, "acao": lado, "sel": sel, "sinal": sinal,
        "decisao": decisao, "saldo_usdt": saldo_usdt, "abertas": abertas,
        "capital_disp": capital_disp, "preco": preco,
        "stop_pct": stop_efetivo, "tp_pct": tp_efetivo,
        "stop_tp_origem": stop_tp_origem,
        "sent_lev": sent_lev, "vigia_opiniao": vigia_opiniao,
        "prop_vaga": prop_vaga, "log_acao": log_acao, "av": av,
        "res_detalhado": res_detalhado,
        "operar_multi": _multi_ativo_ativo(),
        "pos_atual": 0, "estado": estado, "lim_entrada": sel,
        "ponte_info": ponte_info, "margem_max_pct": margem_max_pct,
        "gatilho_reavaliacao": gatilho_info if gatilho_ok else None})
    _anotar_decisao(decisao, av)
    log("[PonteTrade] entrada %s %s: veredito aplicado -> %s (job %s, "
        "latencia %ss%s)." % (simbolo, lado, decisao.get("acao"), job_id,
                            latencia,
                            (", teto margem %.0f%%" % margem_max_pct)
                            if margem_max_pct is not None else ""))
    return True

def _ponte_trade_aplicar_entrada_boato(entrega):
    """Aplica o veredito de boato: confirmacao -> revalida (score/
    preco/vaga/portoes frescos) e roda a cauda pos-confirmacao; WAIT
    ou lado oposto -> "rejeitado". Finaliza o boato (registro +
    marcacao + alerta) em todos os casos decididos. Devolve True."""
    dados = entrega.get("dados") or {}
    veredito = entrega.get("veredito") or {}
    job_id = entrega.get("job_id")
    par = dados.get("par")
    boato_id = dados.get("boato_id")
    lado = dados.get("lado")
    delta = int(dados.get("delta") or 0)
    acao_v = str(veredito.get("acao") or "WAIT").upper()
    motivo_v = str(veredito.get("motivo") or "")
    # Teto de margem total autorizado pelo veredito da Muse (% do saldo;
    # None = padrão do grupo, 20%). Só um veredito válido traz acima de 20.
    margem_max_pct = veredito.get("margem_max_pct")
    alerta = {"moeda": (dados.get("alerta") or {}).get("moeda"),
              "tipo_evento": (dados.get("alerta") or {}).get("tipo_evento"),
              "probabilidade": (dados.get("alerta") or {}).get("probabilidade"),
              "fonte": (dados.get("alerta") or {}).get("fonte"),
              "titulo": (dados.get("alerta") or {}).get("titulo"),
              "registrado_ts": (dados.get("alerta") or {}).get("registrado_ts")}
    sent_lev_boato = {"ok": True, "delta": delta,
                      "motivo": dados.get("motivo_boato") or "",
                      "detalhes": [], "linha_prompt": ""}
    if acao_v != lado:
        contribs = {
            "sentimento": _seguro(_grupo_sentimento_contribuicao, par, lado,
                                  sent_lev_boato) or {},
            "observador": _seguro(_grupo_observador_contribuicao, par,
                                  None) or {},
        }
        _decisao = ("rejeitado",
                    "Grupo NAO aprovou %s: Muse nao confirmou %s (%s)."
                    % (par, lado, motivo_v or "sem motivo"),
                    contribs, int(dados.get("score_tec") or 0), delta,
                    int(dados.get("score_aj") or 0), dados.get("limiar"),
                    lado)
        _sentimento_gatilho_boato_finalizar(alerta, par, boato_id, _decisao)
        log("[PonteTrade] boato %s: WAIT da Muse (job %s); rejeitado."
            % (par, job_id))
        return True
    # Confirmacao: revalidacao obrigatoria com dados FRESCOS.
    motivo_rej = None
    saldo_info = _seguro(consultar_saldo)
    saldo_usdt = float(saldo_info.get("saldo") or 0.0) if saldo_info else 0.0
    capital_disp = (float(saldo_info.get("disponivel") or saldo_usdt)
                    if saldo_info else saldo_usdt)
    res_detalhado = _seguro(_resultados_cache) or {}
    abertas = _seguro(_posicoes_abertas)
    if abertas is None:
        motivo_rej = "sem leitura das posicoes abertas"
    elif len(abertas) >= MAX_POSICOES_ABERTAS:
        motivo_rej = "sem vaga livre (%d aberta(s))" % len(abertas)
    elif any((p or {}).get("simbolo") == par for p in abertas):
        motivo_rej = "posicao ja aberta em %s" % par
    sinal = _seguro(calcular_sinal_tecnico, par) if motivo_rej is None else None
    sel = {}
    score_tec = int(dados.get("score_tec") or 0)
    score_aj = int(dados.get("score_aj") or 0)
    limiar = dados.get("limiar")
    if motivo_rej is None and not sinal:
        motivo_rej = "sem dados tecnicos na revalidacao"
    if motivo_rej is None:
        sel = _seguro(_avaliar_candidato, par, sinal, saldo_usdt,
                      res_detalhado, bonus_boato=delta) or {}
        score_tec = int(sinal.get("score") or 0)
        score_aj = int(sel.get("score_ajustado", score_tec + delta))
        limiar = sel.get("limiar")
        if not sel.get("eligivel"):
            motivo_rej = "revalidacao: %s" % (
                sel.get("motivo") or "sem elegibilidade")
    preco = None
    if motivo_rej is None:
        preco = _seguro(_preco_atual, par) or 0.0
        preco_job = float(dados.get("preco") or 0.0)
        if not preco or not preco_job:
            motivo_rej = "revalidacao: sem preco"
        elif (abs(preco - preco_job) / preco_job * 100.0
              > PONTE_TRADE_TOLERANCIA_PRECO_PCT):
            motivo_rej = ("revalidacao: preco mudou %+.2f%% (> %.1f%%)"
                          % ((preco - preco_job) / preco_job * 100.0,
                             PONTE_TRADE_TOLERANCIA_PRECO_PCT))
    if motivo_rej is None:
        bloqueio = _seguro(_bloqueio_entrada, saldo_usdt, res_detalhado, par)
        if bloqueio:
            motivo_rej = "freio da conta: %s" % bloqueio
    contribs = {
        "sentimento": _seguro(_grupo_sentimento_contribuicao, par, lado,
                              sent_lev_boato) or {},
        "observador": _seguro(_grupo_observador_contribuicao, par,
                              sinal) or {},
    }
    if motivo_rej is not None:
        _decisao = ("rejeitado",
                    "Grupo NAO aprovou %s: veredito da Muse expirado — %s."
                    % (par, motivo_rej),
                    contribs, score_tec, delta, score_aj, limiar, lado)
        _sentimento_gatilho_boato_finalizar(alerta, par, boato_id, _decisao)
        log("[PonteTrade] boato %s: %s (job %s)."
            % (par, motivo_rej, job_id))
        return True
    _decisao = _sentimento_gatilho_boato_pos_confirmacao(
        alerta, par, boato_id, score_tec, delta, score_aj, limiar, lado,
        contribs, motivo_v, saldo_usdt, capital_disp, abertas,
        res_detalhado, sel, preco, margem_max_pct=margem_max_pct)
    # Stop/alvo do veredito do boato: o boato nao executa a entrada (so
    # rotaciona a vaga) — se aprovado e os campos forem validos (piso
    # R:R 1,8 p/ todos os scores), ficam pendentes p/ a entrada do ciclo
    # seguinte. Invalido/ausente: nada pendente, padrao 2xATR como hoje.
    if _decisao[0] == "aprovado":
        _s_boato, _t_boato = _validar_stop_tp_veredito(
            veredito.get("stop_pct"), veredito.get("tp_pct"))
        if _s_boato is not None:
            _STOP_TP_VEREDITO_PENDENTE[par] = (
                _s_boato, _t_boato, time.time() + 86400)
    _sentimento_gatilho_boato_finalizar(alerta, par, boato_id, _decisao)
    log("[PonteTrade] boato %s: veredito aplicado -> %s (job %s%s)."
        % (par, _decisao[0], job_id,
           (", teto margem %.0f%%" % margem_max_pct)
           if margem_max_pct is not None else ""))
    return True


def _ponte_trade_aplicar_saida(entrega):
    """Aplica o veredito de saida: reconstrói o ctx com dados
    FRESCOS e roda a MESMA consulta do modulo (com o veredito como
    fn_llm) + a MESMA pos-decisao do caminho sincrono. Devolve True."""
    dados = entrega.get("dados") or {}
    veredito = entrega.get("veredito") or {}
    job_id = entrega.get("job_id")
    ctx_job = dados.get("ctx_saida") or {}
    saida_ctx_job = dados.get("saida_ctx") or {}
    simbolo = ctx_job.get("simbolo") or saida_ctx_job.get("simbolo")
    if not simbolo:
        log("[PonteTrade] saida: job %s sem simbolo; descartado."
            % job_id)
        return True
    pos = _seguro(_posicao_detalhe, simbolo)
    if not pos or not pos.get("qtd"):
        log("[PonteTrade] saida %s: posicao ja fechada (job %s); "
            "veredito descartado." % (simbolo, job_id))
        _saida_em_consulta.pop(simbolo, None)
        return True
    if _SAIDA_MOD is None:
        log("[PonteTrade] saida %s: modulo indisponivel (job %s); sai "
            "como planejado." % (simbolo, job_id))
        saida_ctx = _saida_ctx_montar(pos, simbolo, saida_ctx_job)
        _saida_executar_planejada(pos, simbolo, saida_ctx)
        _saida_em_consulta.pop(simbolo, None)
        return True
    saida_ctx = _saida_ctx_montar(pos, simbolo, saida_ctx_job)
    ctx_saida, teto, _est_sim = _saida_ctx_analista_montar(
        pos, simbolo, saida_ctx)
    sent_lev = _grupo_sentimento_levantar(simbolo)
    linha_sentimento = (sent_lev or {}).get("linha_prompt") or ""
    vivo, _erro_vivo = _saida_vivo_levantar(simbolo)
    linha_vivo = _SAIDA_MOD.linha_observador_vivo(vivo, simbolo)
    decisao = _SAIDA_MOD.consultar_saida_analista(
        ctx_saida, lambda prompt: json.dumps(veredito),
        linha_sentimento, linha_vivo)
    decisao["fonte"] = "muse_ponte"
    decisao["job_id"] = job_id
    _seguro(_salvar_pos, simbolo, saida_ultima_consulta_ts=int(time.time()))
    ponte_info = {"job_id": job_id, "origem": "muse_ponte",
                  "veredito": decisao.get("acao"),
                  "latencia_seg": entrega.get("latencia_seg"),
                  "revalidado": True}
    dec = _saida_pos_decisao(pos, simbolo, saida_ctx, ctx_saida, decisao,
                             linha_vivo, sent_lev, teto, ponte_info)
    _saida_em_consulta.pop(simbolo, None)
    if isinstance(dec, dict) and dec.get("acao") == "SEGURAR":
        log("[PonteTrade] saida %s: Muse segurou (job %s)."
            % (simbolo, job_id))
        return True
    if isinstance(dec, dict) and dec.get("acao") == "SAIR" and dec.get("revalidar"):
        log("[PonteTrade] saida %s: gatilho desfeito durante a consulta "
            "(job %s); mantendo." % (simbolo, job_id))
        return True
    # SAIR: executa como planejado, com a posicao fresca.
    pos_fresca = _seguro(_posicao_detalhe, simbolo)
    if pos_fresca and pos_fresca.get("qtd"):
        saida_ctx_f = _saida_ctx_montar(pos_fresca, simbolo, saida_ctx)
        _saida_executar_planejada(pos_fresca, simbolo, saida_ctx_f)
    log("[PonteTrade] saida %s: veredito aplicado (job %s)."
        % (simbolo, job_id))
    return True


def _ponte_trade_aplicar_sentimento(entrega):
    """P0 (redirecionamento 10/12): veredito de sentimento_lote DESCARTADO — a varredura
    morreu; a analise ao vivo acontece no veredito de entrada/boato da ponte, por job.
    Nada da varredura e escrito no B2 (nem achados, nem classificacoes). Devolve True
    (job resolvido)."""
    log("[PonteTrade] sentimento_lote descartado (job %s): varredura desativada; "
        "analise ao vivo e por job de entrada/boato." % entrega.get("job_id"))
    return True


def _ponte_trade_aplicar_estudo(entrega):
    """Aplica o veredito do estudo: salva com a guarda de 24h (o save
    re-checa, entao re-aplicar nao duplica). Devolve True."""
    dados = entrega.get("dados") or {}
    veredito = entrega.get("veredito") or {}
    job_id = entrega.get("job_id")
    _estudo_salvar_resultado(dados.get("tema"), veredito.get("texto") or "",
                             dados.get("base_anterior") or "",
                             dados.get("licoes_txt") or "")
    log("[PonteTrade] estudo %s: veredito aplicado (job %s)."
        % (dados.get("tema"), job_id))
    return True


def _ponte_trade_aplicar_auditoria(entrega):
    """Aplica o veredito da auditoria: envia as estatisticas + o
    comentario da Muse (recorte 700). Devolve True."""
    dados = entrega.get("dados") or {}
    veredito = entrega.get("veredito") or {}
    job_id = entrega.get("job_id")
    texto = dados.get("texto_estatisticas") or ""
    comentario = (veredito.get("texto") or "").strip()
    if comentario:
        texto += "\n\n🧠 Auditor (Muse):\n" + _recortar_em_frases(comentario, 700)
    _auditoria_enviar(texto)
    log("[PonteTrade] auditoria: veredito aplicado (job %s)." % job_id)
    return True

def _assistente_tick_agendador():
    """Checagem barata 1x por iteração do loop: resumo 07:30 (1x/dia) +
    resumo da noite (1x/dia, horario configuravel) + lembretes vencidos
    (no maximo 1x/minuto) + alertas de preco (no maximo 1x/minuto) +
    alerta quando o Ahmia volta (no maximo 1x/hora). Nunca levanta
    exceção; alimenta o analista com cruzamentos confirmados (o
    sentimento ao vivo vem no veredito da ponte, por decisão), mas nunca abre/fecha ordens nem muda
    parâmetros de risco (AL1, N1–N10). O vigia não roda aqui: ele roda
    sob demanda antes da decisão do grupo (_vigia_analisar_decisao)."""
    try:
        agora = _assistente_agora_brasilia()
        estado = _assistente_estado_carregar()
        hoje = agora.strftime("%Y-%m-%d")
        # Resumo da manhã: primeira iteração a partir das 07:30 (até 12:00),
        # uma vez por dia. Se enviar_telegram_longo falhar, não marca como
        # enviado e tenta de novo na próxima iteração.
        if (estado.get("ultimo_resumo_data") != hoje
                and (7, 30) <= (agora.hour, agora.minute) and agora.hour < 12):
            if _tg_enviar_com_voz(
                    _assistente_montar_resumo_manha(),
                    reply_markup=_assistente_teclado_pendentes_curiosidade()):
                estado["ultimo_resumo_data"] = hoje
                _assistente_estado_salvar(estado)
        # Resumo da noite: primeira iteração a partir do horário
        # configurado (ZEUS_RESUMO_NOITE_HORA, padrão 21:00) até 23:59,
        # uma vez por dia. Se o envio falhar, não marca como enviado.
        _hora_noite, _min_noite = _assistente_hora_noite()
        if (estado.get("ultimo_resumo_noite_data") != hoje
                and (agora.hour, agora.minute) >= (_hora_noite, _min_noite)):
            if _tg_enviar_com_voz(
                    _assistente_montar_resumo_noite(),
                    reply_markup=_assistente_teclado_pendentes_curiosidade()):
                estado["ultimo_resumo_noite_data"] = hoje
                _assistente_estado_salvar(estado)
        # Lembretes: no máximo 1x/minuto; B2 ilegível não dispara nada.
        agora_ts = time.time()
        ultima_lemb = float(estado.get("lembretes_ultima_checagem_ts") or 0)
        if agora_ts - ultima_lemb >= 60:
            estado["lembretes_ultima_checagem_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            _assistente_verificar_lembretes(estado)
        # Alertas de preco: no máximo 1x/minuto; B2 ilegível ou sem
        # preço não dispara nada (o alerta continua ativo).
        agora_ts = time.time()
        ultima_al = float(estado.get("alertas_preco_ultima_checagem_ts") or 0)
        if agora_ts - ultima_al >= 60:
            estado["alertas_preco_ultima_checagem_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            _assistente_verificar_alertas_preco(estado)
            # AL1: expira eventos órfãos (5 min sem reavaliação / restart).
            _assistente_varrer_cruzamentos_expirados(estado)
        # Ahmia: no máximo 1x por hora; alerta só na virada
        # "fora do ar" -> "respondendo".
        agora_ts = time.time()
        ultima = float(estado.get("ahmia_ultima_checagem_ts") or 0)
        if agora_ts - ultima >= 3600:
            anterior = estado.get("ahmia_ultimo_status") or ""
            atual = _assistente_status_ahmia()
            estado["ahmia_ultimo_status"] = atual
            estado["ahmia_ultima_checagem_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            if anterior == "fora do ar" and atual == "respondendo":
                _tg_enviar_com_voz("✅ O índice Ahmia voltou a responder. "
                                "A busca na dark web deve voltar a funcionar — "
                                "tente \"busca <termo> na dark web\".")
        # Sentimento (buscador de fato, conserto 10/12): varredura viva
        # 1x/20 min, SEM depender do B2 (RSS multi-fonte + Tavily).
        # Carimba ANTES de varrer (falha nao re-tenta a cada iteracao).
        agora_ts = time.time()
        _intervalo_var = 1200
        try:
            if _SENTIMENTO_MOD is not None:
                _intervalo_var = min(300, int(getattr(_SENTIMENTO_MOD, "INTERVALO_VARREDURA_SEG", 1200) or 1200))  # noticia a cada 5min, alinhada ao vigia
        except Exception:
            _intervalo_var = 1200
        if agora_ts - float(estado.get("sentimento_ultima_varredura_ts") or 0) >= _intervalo_var:
            estado["sentimento_ultima_varredura_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            _seguro(_sentimento_varrer_viva)
        # Cerebro (F1): envia no maximo 1x/hora as propostas de
        # rollback que o monitor registrou (tipo cerebro/rollback) e
        # ainda nao foram ao Telegram. So envia; nunca aplica nada.
        _assistente_enviar_rollbacks_cerebro(estado)
        # Ponte Muse: verifica 1x/2 min os jobs pendentes e entrega os
        # prontos no chat de origem (com voz). So entrega; nunca
        # executa nada do resultado (a validacao e do modulo).
        _assistente_entregar_ponte_muse(estado)
        # Pensador: ciclo leve no maximo 1x/6h, em thread propria
        # (LLM nao pode segurar o poll da ponte). Carimba ANTES.
        agora_ts = time.time()
        if (_PENSADOR_MOD is not None and ZEUS_PENSADOR_ATIVO
                and agora_ts - float(estado.get("pensador_ultimo_ciclo_ts") or 0)
                >= _PENSADOR_MOD.INTERVALO_CICLO_SEG):
            estado["pensador_ultimo_ciclo_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            threading.Thread(target=_pensador_ciclo, daemon=True).start()
        # Agente da equipe: poll da issue #157 1x/1min na prova
        # inicial (modulo volta pra 5min depois da 1a resposta),
        # thread propria. Carimba ANTES; o modulo impoe o intervalo.
        agora_ts = time.time()
        if (_AGENTE_EQUIPE_MOD is not None and ZEUS_AGENTE_EQUIPE_ATIVO
                and agora_ts - float(estado.get("agente_equipe_ultimo_poll_ts") or 0)
                >= _AGENTE_EQUIPE_MOD.INTERVALO_INICIAL_S):
            estado["agente_equipe_ultimo_poll_ts"] = agora_ts
            _assistente_estado_salvar(estado)
            threading.Thread(target=_agente_equipe_ciclo, daemon=True).start()
        # Ponte de trade: verifica 1x/20 s os vereditos PT-* pendentes e
        # aplica (entrada/saida/boato) ou descarta (timeout com fail-safe).
        _ponte_trade_verificar_e_aplicar(estado)
    except Exception as exc:
        try:
            log("[Assistente] erro no agendador: %s" % exc)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Guardar / esquecer (perfil)
# ---------------------------------------------------------------------------

def _assistente_limpar_valor(valor):
    """Tira artigos/preposições do início e pontuação das pontas."""
    v = str(valor or "").strip().strip(" .!?,;:'\"")
    for prefixo in ("e ", "eh ", "que ", "minha ", "meu ", "o ", "a ", "os ",
                    "as ", "de ", "do ", "da ", "por ", "sobre "):
        if v.startswith(prefixo):
            v = v[len(prefixo):].strip()
    return v.strip().strip(" .!?,;:'\"")


def _assistente_extrair_guardar(texto):
    """Devolve (secao, valor) ou (None, None) se não dá para extrair com segurança."""
    n = _assistente_normalizar(texto)
    resto = re.sub(r"^(guarda|guarde|anota|anote|lembra|lembre|lembre-se|registra|registre)\s+(que\s+)?(de\s+que\s+)?", "", n).strip()
    resto = re.sub(r"^(que|de que|eu)\s+", "", resto).strip()
    if not resto or len(resto) < 2:
        return None, None
    m = re.search(r"projeto\s+(?:novo\s+)?(?:chamado\s+|de\s+|do\s+|da\s+)?(.+)", resto)
    if m and m.group(1).strip():
        valor = _assistente_limpar_valor(m.group(1))
        if valor:
            return "projetos", valor
    m = re.search(r"preferencia\s*(?:e|eh|:)?\s*(.+)", resto)
    if m and m.group(1).strip():
        valor = _assistente_limpar_valor(m.group(1))
        if valor:
            return "preferencias", valor
    m = re.search(r"(?:objetivo|meta)\s*(?:e|eh|:)?\s*(.+)", resto)
    if m and m.group(1).strip():
        valor = _assistente_limpar_valor(m.group(1))
        if valor:
            return "objetivos", valor
    m = re.search(r"nota\s*(?:e|eh|:)?\s*(.+)", resto)
    if m and m.group(1).strip():
        valor = _assistente_limpar_valor(m.group(1))
        if valor:
            return "notas", valor
    if re.search(r"^(prefiro|gosto de|nao gosto de)\b", resto):
        return "preferencias", _assistente_limpar_valor(resto)
    if re.search(r"^quero\b", resto):
        return "objetivos", _assistente_limpar_valor(resto)
    return None, None


def _assistente_extrair_esquecer(texto):
    """Devolve (secao, alvo): secao None = procurar em todas as listas;
    alvo '' = perguntar o quê."""
    n = _assistente_normalizar(texto)
    resto = re.sub(r"^(esquece|esqueca)\s+", "", n).strip()
    resto = re.sub(r"^(de|que)\s+", "", resto).strip()
    if not resto:
        return None, ""
    for palavra, secao in (("projeto", "projetos"), ("preferencia", "preferencias"),
                           ("objetivo", "objetivos"), ("nota", "notas")):
        m = re.search(r"\b%s s?\b\s*(.*)" % palavra, resto)
        if m:
            return secao, _assistente_limpar_valor(m.group(1))
    return None, _assistente_limpar_valor(resto)


# ---------------------------------------------------------------------------
# Ferramentas e evolução
# ---------------------------------------------------------------------------

def _assistente_ferramenta_texto(nome, titulo, limite=3500, **kwargs):
    """Chama executar_ferramenta e formata o retorno em texto curto.

    ``limite=None`` = sem corte (listas completas de fontes do Criador;
    o chamador envia em partes com _tg_enviar_texto_longo, pois o
    Telegram limita cada mensagem a ~4096 caracteres).
    """
    if _FERRAMENTAS_MOD is None:
        return ("❌ A ferramenta %s não está disponível neste robô "
                "(módulo de ferramentas ausente)." % nome)
    try:
        res = _FERRAMENTAS_MOD.executar_ferramenta(nome, **kwargs)
    except Exception as exc:
        return "❌ A ferramenta falhou: %s" % str(exc)[:200]
    if not isinstance(res, dict):
        corpo = str(res) if res else "❌ A ferramenta não devolveu nada."
        return corpo if limite is None else corpo[:limite]
    if not res.get("ok"):
        return "❌ %s" % (res.get("erro") or "a ferramenta falhou.")
    texto = (res.get("texto") or res.get("conteudo") or res.get("resumo") or "")
    titulo_txt = res.get("titulo") or titulo
    corpo = ("%s\n\n%s" % (titulo_txt, texto)).strip()
    if not corpo:
        return "✅ Pronto."
    return corpo if limite is None else corpo[:limite]


def _tg_enviar_texto_longo(texto, chat_id, limite_parte=3800):
    """Envia texto longo em partes de ate 3800 chars (mesmo padrao do
    _enviar_telegram_longo do orquestrador). Devolve True se todas as
    partes foram aceites. Nunca levanta."""
    if not TG_TOKEN or not texto:
        return False
    partes = [texto[i:i + limite_parte]
              for i in range(0, len(texto), limite_parte)] or [""]
    for parte in partes:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                json={"chat_id": str(chat_id or TG_CHAT_ID), "text": parte},
                timeout=(4, 8))
            if r.status_code != 200:
                return False
        except Exception as exc:
            log("[Cerebro] Falha ao enviar parte longa: %s" % exc)
            return False
    return True


def _assistente_token_github():
    """Token do GitHub do ambiente (se houver; o repo e publico e a
    leitura funciona sem ele). Nunca logado."""
    return ((os.getenv("GITHUB_API_KEY", "") or "").strip()
            or (os.getenv("GITHUB_TOKEN", "") or "").strip() or None)


def _assistente_github_repo_arg(arg):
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


def _assistente_orquestrador_cls():
    """Classe OrquestradorEvolucao (import preguiçoso, com cache)."""
    global _ASSISTENTE_ORQUESTRADOR_CLS
    if _ASSISTENTE_ORQUESTRADOR_CLS is not None:
        return _ASSISTENTE_ORQUESTRADOR_CLS or None
    try:
        from orquestrador_evolucao import OrquestradorEvolucao as _cls
        _ASSISTENTE_ORQUESTRADOR_CLS = _cls
    except Exception:
        _ASSISTENTE_ORQUESTRADOR_CLS = False
    return _ASSISTENTE_ORQUESTRADOR_CLS or None


def _assistente_formatar_confirmacao(proposta):
    """Texto de CONFIRMAR/CANCELAR (do orquestrador, ou versão simples)."""
    try:
        from orquestrador_evolucao import formatar_mensagem_confirmacao as _fmt
        return _fmt(proposta)
    except Exception:
        pass
    pid = proposta.get("id", "?")
    arquivos = ", ".join(str(a.get("path", ""))
                         for a in (proposta.get("arquivos") or [])) or "(nenhum)"
    return (
        "⚡ ZEUS — PROPOSTA DE EVOLUÇÃO\n\n"
        "ID: %s\nTítulo: %s\n\nMOTIVO:\n%s\n\nARQUIVOS: %s\n\n"
        "NADA será aplicado sem a sua confirmação.\n\n"
        "Toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda exatamente:\nCONFIRMAR %s\n"
        "Para cancelar, responda exatamente:\nCANCELAR %s"
        % (pid, proposta.get("titulo", "?"), proposta.get("motivo", ""),
           arquivos, pid, pid)
    )


def _assistente_evoluir(tema, chat_id):
    """Prepara a proposta e envia para confirmação. NUNCA aplica sozinho:
    a aplicação só acontece pelo CONFIRMAR, no handler já existente
    (_tg_agentes_confirmacao), que é o único caminho autorizado."""
    cls = _assistente_orquestrador_cls()
    if cls is None:
        return ("❌ A evolução não está disponível neste robô: o módulo "
                "de evolução não foi encontrado. Avise o Danilo.")
    try:
        orc = cls(llm_fn=_assistente_llm_fn,
                  chat_id_autorizado=TG_CHAT_ID,
                  token_telegram=TG_TOKEN)
        proposta = orc.preparar_proposta(tema)
    except Exception as exc:
        try:
            log("[Assistente] evoluir falhou: %s" % exc)
        except Exception:
            pass
        return ("❌ Não consegui preparar a proposta de evolução agora. "
                "Tente de novo com um tema mais específico.")
    if not isinstance(proposta, dict) or proposta.get("status") != "pendente":
        status = proposta.get("status", "?") if isinstance(proposta, dict) else "?"
        detalhe = ""
        if isinstance(proposta, dict):
            detalhe = str(proposta.get("erro") or proposta.get("motivo") or "")[:200]
        return ("❌ A proposta não ficou pronta (status: %s). %s"
                % (status, detalhe)).strip()
    pid = proposta.get("id", "?")
    # A proposta também vai com o teclado inline sim/não (mesmo formato
    # do enviar_para_confirmacao do orquestrador); sem o módulo, envia
    # só o texto, como antes.
    try:
        from orquestrador_evolucao import montar_teclado_confirmacao as _teclado
        _reply_markup = _teclado(pid)
    except Exception:
        _reply_markup = None
    _tg_enviar_com_voz(_assistente_formatar_confirmacao(proposta), chat_id=chat_id,
                          reply_markup=_reply_markup)
    return ("📬 Proposta %s preparada e enviada para confirmação. "
            "Toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda "
            "CONFIRMAR %s para aplicar ou CANCELAR %s para descartar. "
            "Nada será aplicado sem a sua confirmação." % (pid, pid, pid))


def _assistente_ajuda():
    return (
        "⚡ Zeus — comandos\n\n"
        "🤖 Assistente:\n"
        "• \"o que você sabe sobre mim?\" — mostra o seu perfil\n"
        "• \"guarda que ...\" — guarda preferência, projeto, objetivo ou nota\n"
        "• \"esquece ...\" — remove algo do perfil\n"
        "• \"resumo da manhã\" / \"bom dia\" — resumo do dia (com notícias)\n"
        "• \"me lembra às 15h de ...\" — cria um lembrete (\"em 20 minutos\", \"amanhã às 9h\")\n"
        "• \"quais meus lembretes?\" / \"cancela o lembrete das 15h\"\n"
        "• \"me avisa quando o bitcoin passar de 100 mil\" — cria um alerta de preço (\"cair abaixo de 3000\"; bitcoin, ethereum, solana, bnb)\n"
        "• \"quais meus alertas?\" / \"cancela o alerta do bitcoin\" / \"cancela todos os alertas\"\n"
        "• \"pesquisa profunda sobre <tema>\" — pesquisa em várias fontes, resposta curta\n"
        "• resumo da noite às 21:00 — trades do dia, pendentes e lembretes\n"
        "• \"busca <termo> na dark web\" — busca no índice Ahmia\n"
        "• \"abre <url .onion>\" — abre uma página .onion\n"
        "• \"abre <URL>\" — abre uma página e traz o texto\n"
        "• \"testa <URL>\" — testa se o site carrega e mostra o resultado\n"
        "• \"abre o GitHub\" — abre o repositório\n"
        "• \"lê o arquivo <caminho> no GitHub\" — lê do repositório Danilo0071/zeus_pwa\n"
        "• \"busca <termo> no código\" — procura no repositório\n"
        "• \"lista os arquivos do repositório\" — mostra a estrutura\n"
        "• \"zeus evoluir <tema>\" — prepara uma proposta (só aplica com CONFIRMAR)\n"
        "• \"zeus propostas\" — propostas pendentes\n"
        "• \"o que ficou pendente?\" — o que está aguardando você (aprendizados, propostas e perguntas)\n"
        "• \"anota R$ 45 no mercado\" — anota um gasto\n"
        "• \"quanto gastei hoje / essa semana / esse mês?\" — total de gastos\n"
        "• guardo sozinho o que vale guardar (ideia, tarefa, fato) — é só falar\n"
        "• \"o que eu guardei hoje?\" / \"o que eu tinha anotado sobre <tema>?\" — suas notas\n"
        "• SALVAR <id> / DESCARTAR <id> — decide um aprendizado pendente\n"
        "  (ou toque em ✅ Salvar / ❌ Descartar na mensagem dele)\n"
        "• \"ajuda\" — esta lista\n"
        "• 🎙️ pode mandar áudio: eu transcrevo e respondo (texto + voz)\n\n"
        "🎵 Spotify:\n"
        "• \"toca <música> [de <artista>]\" — toca no Spotify\n"
        "• \"toca a playlist <nome>\" — toca a playlist (inclusive as suas privadas)\n"
        "• \"toca minhas curtidas\" — toca suas músicas curtidas\n"
        "• \"toca o álbum <nome>\" — toca o álbum\n"
        "• \"pausa\" / \"continua\" — pausa ou retoma a música\n"
        "• \"pula\" / \"volta\" — próxima ou anterior\n"
        "• \"volume <0-100>\" / \"aumenta o volume\" / \"diminui o volume\"\n"
        "• \"o que tá tocando\" — mostra a música atual\n\n"
        "📈 Trader:\n"
        "• \"status trade\", \"relatorio\", \"licoes\", \"regras\", \"vetos\"\n"
        "• \"saldo\", \"posicoes\", \"trades\", \"por que não entrou\", \"resumo trader\", \"diagnostico\"\n"
        "• ou em linguagem natural: \"qual meu saldo?\", \"quantos trades fiz hoje?\", \"por que não entrou?\"\n"
        "• \"pausar trade\" / \"retomar trade\"\n"
        "• CONFIRMAR <id> / CANCELAR <id> — decide uma proposta de evolução\n"
        "  (ou toque em ✅ Sim / ❌ Não na mensagem da proposta; com uma só\n"
        "  pendente, responder só “sim” ou “não” também decide)"
    )


# Palavras de pedido de NOTICIAS / novidades SOBRE a dark web (nao
# busca dentro dela). Espelho de zeus_intencoes._PALAVRAS_NOTICIA_SOBRE:
# manter os dois iguais.
_ASSISTENTE_PALAVRAS_NOTICIA_SOBRE = {
    "noticia", "noticias", "novidade", "novidades", "manchete", "manchetes",
    "principais", "ultimas", "ultima", "recentes", "recente",
    "acontecendo", "acontece", "rolando", "resumo", "hoje", "agora",
}


def _assistente_termo_e_so_noticia(termo):
    """True se o termo extraido e so 'fluff' de noticias/sobre o tema.

    Ex.: "as principais noticias", "novidades" -> True (pergunta
    SOBRE a dark web: segue para o fluxo normal, com busca na web).
    "bitcoin", "noticias sobre bitcoin" -> False (ha termo concreto:
    busca DENTRO da dark web).
    """
    if not termo:
        return False
    _palavras = [p for p in re.split(r"\s+", (termo or "").strip())
                 if p not in ("a", "o", "as", "os", "de", "da", "do", "das",
                              "dos", "sobre", "em", "na", "no", "nas", "nos",
                              "que", "e")]
    return bool(_palavras) and all(
        p in _ASSISTENTE_PALAVRAS_NOTICIA_SOBRE for p in _palavras)


# ---------------------------------------------------------------------------
# Roteador do assistente (só recebe o que não casou com o trader)
# ---------------------------------------------------------------------------

# Numero de passos (1-10) numa frase de volume, para a safety net:
# "mais N" primeiro, depois numero solto por extenso/digito (antes ou
# depois de volume/som). Espelho em app.py (_zf_spotify_volume_passos).
_TG_SPOTIFY_PALAVRAS_VOLUME = {"um": 1, "dois": 2, "tres": 3, "quatro": 4,
                               "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                               "nove": 9, "dez": 10}


def _assistente_spotify_volume_passos(n):
    m = re.search(r"\bmais\s+(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\b", n)
    if m:
        _g = m.group(1)
        return max(1, min(10, int(_g) if _g.isdigit()
                          else _TG_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
    m = re.search(r"\b(um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez|\d{1,3})\b", n)
    if m:
        _g = m.group(1)
        return max(1, min(10, int(_g) if _g.isdigit()
                          else _TG_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
    return 1


def _assistente_spotify_volume_nl(texto):
    """Fallback de volume em linguagem natural: ("acao", argumento) ou
    None. So dispara quando a frase fala de volume/som COM verbo de
    subir/descer ou numero -- "o volume esta alto" (pergunta) nao
    casa. A magnitude vem do numero solto ("aumenta tres o volume"
    = +3, nao +1) e "por cento" vira pontos, nao niveis. Guardas:
    volume de outro aparelho ("aumenta o volume da tv") e pergunta/
    afirmacao sobre o volume ("o volume aumenta sozinho?") nao sao
    comando de volume do Spotify. Espelho de _zf_spotify_volume_nl
    do app."""
    try:
        n = _assistente_normalizar(texto or "")
    except Exception:
        n = (texto or "").strip().lower()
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
                          else _TG_SPOTIFY_PALAVRAS_VOLUME.get(_g, 1)))
        if re.search(r"\b(aumenta|aumentar|sobe|subir|mais alto)\b", n):
            return ("volume_mais_pontos", "+%d" % _pts)
        if re.search(r"\b(diminui|diminuir|diminua|abaixa|abaixar|baixa|baixar|reduz|"
                     r"reduzir|mais baixo)\b", n):
            return ("volume_menos_pontos", "-%d" % _pts)
    if re.search(r"\b(aumenta|aumentar|sobe|subir|mais alto)\b", n):
        return ("volume_mais", "+%d" % _assistente_spotify_volume_passos(n))
    if re.search(r"\b(diminui|diminuir|diminua|abaixa|abaixar|baixa|baixar|reduz|"
                 r"reduzir|mais baixo)\b", n):
        return ("volume_menos", "-%d" % _assistente_spotify_volume_passos(n))
    m = re.search(r"\b(volume|som)\s+no\s+(maximo|minimo)\b", n)
    if m:
        return ("volume", "100" if m.group(2) == "maximo" else "0")
    m = re.search(r"\b(volume|som)\b.{0,12}\b(\d{1,3})\b", n)
    if m:
        return ("volume", m.group(2))
    return None


# ------------------------------------------------------------
# PERSONA OLIMPO — REPETIÇÃO (gatilho do xingo ocasional)
# ------------------------------------------------------------
# O Danilo pediu (2026-12-09): quando ele repetir a mesma pergunta,
# o Zeus responde com impaciência e, de vez em quando, solta um
# palavrão leve. A LLM do chat recebe SÓ a mensagem atual (sem
# histórico), por isso o gatilho é em código: regista-se a pergunta
# 1x no topo de _assistente_responder_interno e lê-se a nota antes
# da chamada LLM (e em gerar_resposta, que só lê — o registo já
# aconteceu no assistente). Janela de 30 min; normalização reaproveita
# _assistente_normalizar. Nunca levanta exceção.
_ZEUS_REPETICAO_JANELA_SEG = 1800  # 30 min
_ZEUS_REPETICAO_ESTADO = {}  # pergunta normalizada -> {"n": int, "ts": float}

# HISTÓRICO DO CHAT NO TELEGRAM (correção 2026-12-11 — "Faça a número 1"):
# O bot do Telegram NÃO tinha histórico de conversa nenhum: as duas
# chamadas à LLM do chat (_assistente_chamar_groq/_assistente_chamar_nvidia)
# mandam só [{system}, {user: pergunta atual}] e nenhum lugar regista
# os turnos (não há SQLite, não há lista por chat, a PR #147 não está
# ligada aqui). A única memória de conversa era _ZEUS_REPETICAO_ESTADO
# (contador da MESMA pergunta normalizada, 30 min) — insuficiente para
# "Faça a número 1" depois de uma lista que o próprio bot propôs. O
# conserto regista os turnos visíveis por chat (pergunta + resposta) em
# memória, no mesmo padrão dos dicionários em memória do bot
# (_FOTO_PENDENTE, _ZEUS_REPETICAO_ESTADO): sem B2, sem SQLite, sem
# dependência nova. Um restart do bot esvazia o histórico (igual ao
# estado de repetição); o teto de 12 mensagens e o TTL de 24 h por chat
# limitam a memória. Nunca levanta exceção.
_TG_HISTORICO_CHAT = {}  # str(chat_id) -> {"ts": float, "msgs": [{"role": str, "content": str}]}
_TG_HISTORICO_LIMITE = 12  # mensagens (6 turnos), mesmo teto do conserto do app
_TG_HISTORICO_TTL_SEG = 24 * 3600  # poda chats sem atividade por 24 h
_TG_HISTORICO_MSG_MAX_CHARS = 2000  # teto por mensagem guardada


def _tg_historico_registrar(chat_id, role, content):
    """Acrescenta uma mensagem ao histórico do chat (teto 12). Nunca levanta."""
    try:
        if chat_id is None or not (content or "").strip():
            return
        agora = time.time()
        for _k in [k for k, _v in _TG_HISTORICO_CHAT.items()
                   if agora - float(_v.get("ts") or 0) > _TG_HISTORICO_TTL_SEG]:
            _TG_HISTORICO_CHAT.pop(_k, None)
        _reg = _TG_HISTORICO_CHAT.get(str(chat_id))
        if _reg is None:
            _reg = {"ts": agora, "msgs": []}
            _TG_HISTORICO_CHAT[str(chat_id)] = _reg
        _reg["ts"] = agora
        _reg["msgs"].append({"role": role,
                             "content": str(content)[:_TG_HISTORICO_MSG_MAX_CHARS]})
        del _reg["msgs"][:-_TG_HISTORICO_LIMITE]
    except Exception:
        pass


def _tg_historico_obter(chat_id, limite=_TG_HISTORICO_LIMITE):
    """Últimas `limite` mensagens do chat (mais antigas primeiro). Nunca levanta."""
    try:
        if chat_id is None:
            return []
        _reg = _TG_HISTORICO_CHAT.get(str(chat_id))
        if not _reg:
            return []
        if time.time() - float(_reg.get("ts") or 0) > _TG_HISTORICO_TTL_SEG:
            _TG_HISTORICO_CHAT.pop(str(chat_id), None)
            return []
        return [dict(m) for m in (_reg.get("msgs") or [])[-limite:]]
    except Exception:
        return []


def _tg_historico_registrar_turno(chat_id, texto_usuario, resposta):
    """Regista um turno visível (pergunta + resposta) no histórico do
    chat. Só regista quando houve resposta — o histórico é a conversa
    visível. Nunca levanta."""
    try:
        if not resposta:
            return
        _tg_historico_registrar(chat_id, "user", texto_usuario)
        _tg_historico_registrar(chat_id, "assistant", resposta)
    except Exception:
        pass


def _tg_historico_bloco(chat_id, max_chars=500):
    """Histórico do chat formatado como texto p/ o prompt do fallback
    (gerar_resposta usa prompt em texto, não lista de mensagens).
    Devolve "" sem histórico. Nunca levanta."""
    try:
        _msgs = _tg_historico_obter(chat_id)
        if not _msgs:
            return ""
        _linhas = []
        for _m in _msgs:
            _quem = "Usuário" if _m.get("role") == "user" else "Zeus"
            _txt = str(_m.get("content") or "").replace("\n", " ").strip()
            _linhas.append("%s: %s" % (_quem, _txt[:max_chars]))
        return ("Conversa anterior neste chat (turnos anteriores, em ordem "
                "cronológica — a pergunta atual vem depois):\n"
                + "\n".join(_linhas) + "\n\n")
    except Exception:
        return ""


def _zeus_repeticao_registrar(texto):
    """Regista a pergunta e devolve quantas vezes a mesma pergunta
    normalizada chegou nos últimos 30 minutos (1 = primeira vez).
    Perguntas diferentes não zeram umas às outras; entradas fora da
    janela são podadas. Nunca levanta exceção."""
    try:
        chave = _assistente_normalizar(texto)
        if not chave:
            return 0
        agora = time.time()
        for _k in [k for k, _v in _ZEUS_REPETICAO_ESTADO.items()
                   if agora - _v.get("ts", 0) > _ZEUS_REPETICAO_JANELA_SEG]:
            _ZEUS_REPETICAO_ESTADO.pop(_k, None)
        estado = _ZEUS_REPETICAO_ESTADO.get(chave)
        if estado is None:
            _ZEUS_REPETICAO_ESTADO[chave] = {"n": 1, "ts": agora}
            return 1
        estado["n"] = int(estado.get("n", 0)) + 1
        estado["ts"] = agora
        return estado["n"]
    except Exception:
        return 0


def _zeus_repeticao_nota(texto):
    """Nota de repetição para o system prompt (ou "") — SÓ LEITURA:
    não regista (o registo acontece 1x no topo de
    _assistente_responder_interno). A nota é a do turno EFETIVO
    (isenção > trivial > repetição — C10/C11): a delegação vive
    AQUI DENTRO, então os DOIS call sites (caminho LLM em
    _assistente_responder_interno; fallback gerar_resposta) ganham
    a nota nova sem mudar. Sem o módulo, o fallback usa os
    literais novos do C7b (nunca os brandos antigos)."""
    try:
        chave = _assistente_normalizar(texto)
        if not chave:
            return ""
        estado = _ZEUS_REPETICAO_ESTADO.get(chave)
        if estado is None:
            # B4 (bravo de 1a vez, 2026-12-09): sem registo — a
            # nota foi pedida sem passar pelo topo de
            # _assistente_responder_interno (ex.: gerar_resposta
            # apos excecao antes do registo). A pergunta trivial
            # de primeira vez ganha a nota do mesmo jeito; sem o
            # modulo, "" (nao ha literal trivial no fallback).
            if _avatar_conversa is not None:
                try:
                    return _avatar_conversa.nota_para_turno(1, texto)
                except Exception:
                    pass
            return ""
        n = int(estado.get("n", 0))
        if _avatar_conversa is not None:
            return _avatar_conversa.nota_para_turno(n, texto)
        # Fallback sem o módulo: os literais novos do C7b
        # (textos exatos do módulo, duplicados aqui).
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
        if n >= 3:
            return ("(O Danilo já fez essa mesma pergunta há pouco nesta conversa. "
                    "Responda GROSSO, como Zeus bravo: 'Já falei isso. Eu sou deus, "
                    "o deus do trovão. Não precisa me perguntar duas vezes a mesma "
                    "coisa. Eu não sou mortal.' Responda a pergunta de forma curta "
                    "e direta, sem repetir a explicação inteira.)")
        return ""
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# HORA CERTA ("Zeus sabe as horas", 2026-12-10) — deterministico, sem LLM
# ---------------------------------------------------------------------------
# Pergunta de horas ("que horas sao?", "qual a hora?", "me diz as
# horas"...) responde a hora real de Brasilia, direto do relogio.
# O matcher e ESTREITO e casa a mensagem INTEIRA: "que horas sao o
# jogo?" NAO e pergunta de horas (tem resto depois do nucleo) e cai
# no fluxo normal. Sem LLM, sem web, sem B2 — so o relogio.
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


def _zeus_hora_eh_pergunta(texto):
    """A mensagem INTEIRA e uma pergunta de horas? (ou False).

    Normaliza com _assistente_normalizar (minusculas, sem acento),
    tira "zeus"/"por favor" das pontas e casa a frase inteira
    contra _ZEUS_HORA_RES. Qualquer resto ("o jogo", "voce
    acorda", "a reuniao") NAO casa — a pergunta segue o fluxo
    normal. Puro, nunca levanta."""
    try:
        t = _assistente_normalizar(texto)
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


def _zeus_hora_resposta(texto):
    """Hora real de Brasilia para pergunta de horas (ou "").

    Deterministico: usa _assistente_agora_brasilia (ZoneInfo
    America/Sao_Paulo, UTC-3 fixo se zoneinfo faltar — o bot roda
    em Helsinque, nunca confia no relogio local). Devolve
    "Agora são HH:MM (Brasília).". "" = nao e pergunta de horas
    (ou falhou o relogio) — o fluxo normal segue. Nunca levanta."""
    try:
        if not _zeus_hora_eh_pergunta(texto):
            return ""
        _agora = _assistente_agora_brasilia()
        return "Agora são %s (Brasília)." % _agora.strftime("%H:%M")
    except Exception:
        return ""


def _zeus_trivial_deterministica_bot(texto, n_rep):
    """Bronca pronta para pergunta trivial de 1a vez no bot (ou "").

    Bravo DETERMINISTICO (2026-12-10): a nota NOTA_TRIVIAL instruia
    a LLM e ela as vezes ignorava — "2+2" de 1a vez respondeu seco
    "2 + 2 = 4." mesmo com a nota no prompt. Aqui nao ha LLM:
    trivial de 1a vez (n_rep == 1, ja registado no topo de
    _assistente_responder_interno), sem isencao, devolve a
    FALA_TRIVIAL pronta. Repeticao (n_rep >= 2) devolve "" e segue
    o comportamento atual (nota p/ LLM); isencao devolve "" (a
    precedencia isencao > trivial vive em nota_para_turno). Puro
    em leitura (nao regista, nao muda estado). Sem o modulo, "".
    Nunca levanta."""
    try:
        if n_rep != 1 or _avatar_conversa is None:
            return ""
        if (_avatar_conversa.nota_para_turno(1, texto)
                == _avatar_conversa.NOTA_TRIVIAL):
            return _avatar_conversa.FALA_TRIVIAL
        return ""
    except Exception:
        return ""


def _busca_real_http_get(url, headers=None, timeout=6):
    """GET via requests no formato do modulo zeus_busca_real.

    Devolve {"status", "texto", "url_final"}. Levanta em falha de
    rede (o modulo trata como fonte falha, por item). Nunca logado.
    """
    resp = requests.get(
        url, headers=headers or {"User-Agent": "Zeus/1.0"},
        timeout=timeout, allow_redirects=True)
    return {"status": resp.status_code,
            "texto": (resp.text or "")[:200000], "url_final": resp.url}


def _busca_real_http_head(url, timeout=4):
    """HEAD via requests no formato do modulo zeus_busca_real."""
    resp = requests.head(
        url, headers={"User-Agent": "Zeus/1.0"},
        timeout=timeout, allow_redirects=True)
    return {"status": resp.status_code, "url_final": resp.url}


def _busca_real_executar_bot(texto):
    """Executa a busca real no bot (modo criador).

    Reutiliza o adapter Tavily do sentimento (``_sentimento_tavily``,
    5 resultados com URL) e o token do GitHub do ambiente (se houver;
    a busca anonima funciona sem ele). Devolve o dict de
    ``executar_busca_real`` ou None (modulo ausente, sem consulta ou
    erro inesperado -- o chamador cai no fluxo normal). Nunca levanta.
    """
    if _BUSCA_REAL_MOD is None or _CRIADOR_MOD is None:
        return None
    try:
        consulta = _CRIADOR_MOD.extrair_consulta_busca(texto)
    except Exception:
        return None
    if not consulta:
        return None
    try:
        return _BUSCA_REAL_MOD.executar_busca_real(
            consulta,
            fn_tavily=_sentimento_tavily,
            http_get=_busca_real_http_get,
            http_head=_busca_real_http_head,
            token_github=_assistente_token_github(),
        )
    except Exception as exc:
        try:
            log("[BuscaReal] erro ao executar: %s" % exc)
        except Exception:
            pass
        return None


def _loop_tarefas_executar_bot(texto, chat_id):
    """Executa o loop nativo de tarefas no Telegram (modo criador).

    SO chat, nunca trade: a "execucao" de cada tarefa e busca real +
    sintese da LLM (pesquisa/analise) -- nunca execucao de codigo.
    Criacao e priorizacao via LLM (``_assistente_llm_fn``). Proposta
    de mudanca de codigo so e PREPARADA, por ``_assistente_evoluir``
    (mesmo portao CONFIRMAR/CANCELAR de "zeus evoluir"): o loop
    pausa e nada e aplicado aqui. Nunca levanta.
    """
    if _LOOP_MOD is None or _CRIADOR_MOD is None:
        return ("❌ O loop de tarefas não está disponível neste robô "
                "(módulo ausente).")
    objetivo = _LOOP_MOD.extrair_objetivo_loop(texto)
    if not objetivo:
        return ("Me diz o objetivo do loop — por exemplo: “sou seu criador "
                "Danilo, trabalha em loop para achar os melhores frameworks "
                "de agentes”.")
    def _fn_executar(tarefa):
        desc = (tarefa.get("descricao") if isinstance(tarefa, dict)
                else str(tarefa))
        evidencias = []
        try:
            busca = _busca_real_executar_bot(desc)
        except Exception:
            busca = None
        if busca and busca.get("itens"):
            try:
                evidencias = [_BUSCA_REAL_MOD.formatar_lista_verificada(busca)]
            except Exception:
                evidencias = []
        try:
            sintese = _assistente_llm_fn(
                _LOOP_MOD.prompt_sintese_execucao(objetivo, desc, evidencias),
                "executor do loop de tarefas") or ""
        except Exception:
            sintese = ""
        return _LOOP_MOD.interpretar_sintese_execucao(sintese, evidencias)
    def _fn_criar(objetivo_l, tarefa, resultado, atuais):
        try:
            txt = _assistente_llm_fn(
                _LOOP_MOD.prompt_criar_tarefas(objetivo_l, tarefa, resultado,
                                               atuais),
                "criador de tarefas do loop") or ""
        except Exception:
            txt = ""
        return _LOOP_MOD.parsear_tarefas(txt)
    def _fn_priorizar(objetivo_l, tarefas):
        try:
            txt = _assistente_llm_fn(
                _LOOP_MOD.prompt_priorizar(objetivo_l, tarefas),
                "priorizador de tarefas do loop") or ""
        except Exception:
            txt = ""
        return _LOOP_MOD.parsear_ordem(txt, tarefas)
    def _fn_propor(tema):
        # Portao: a proposta SO e PREPARADA. Na hora da proposta o
        # portao esta fechado por desenho (sem avaliacao da Muse e sem
        # CONFIRMAR): ``_assistente_evoluir`` so prepara e envia para
        # confirmacao; a aplicacao so acontece pelo CONFIRMAR.
        portao = _CRIADOR_MOD.decidir_aplicacao_codigo(
            decisao_danilo=True, avaliacao_muse=False, confirmacao=False)
        try:
            msg = _assistente_evoluir(tema, chat_id)
        except Exception as exc:
            msg = "❌ Não consegui preparar a proposta: %s" % exc
        return {"tema": tema, "status": "aguardando_confirmacao",
                "mensagem": msg, "portao": portao}
    try:
        resultado = _LOOP_MOD.executar_loop(
            objetivo, _fn_executar, fn_criar=_fn_criar,
            fn_priorizar=_fn_priorizar, fn_propor=_fn_propor)
    except Exception as exc:
        try:
            log("[LoopTarefas] erro ao executar: %s" % exc)
        except Exception:
            pass
        return "❌ O loop de tarefas falhou: %s" % exc
    try:
        return _LOOP_MOD.formatar_resumo_loop(resultado)
    except Exception:
        return "🔁 Loop de tarefas concluído."


def _assistente_responder(texto, chat_id):
    """Roteia a mensagem do assistente. Devolve a resposta, ou None
    quando o assistente não tratou (o chamador cai no gerar_resposta
    original). Nunca levanta exceção."""
    # Anti-recusa: guarda o tema do turno (follow-up curto herda)
    # e intercepta recusa generica de qualquer rota interna.
    if _ANTI_RECUSA_MOD is not None:
        try:
            _ANTI_RECUSA_MOD.preparar_turno(texto, chat_id)
        except Exception:
            pass
    try:
        _resp_ar = _assistente_responder_interno(texto, chat_id)
        if _resp_ar:
            return _assistente_anti_recusa(texto, _resp_ar, chat_id)
        return _resp_ar
    except Exception as exc:
        try:
            log("[Assistente] erro ao responder: %s" % exc)
        except Exception:
            pass
        return None


def _ponte_classificar_tipo(texto, chat_id=None):
    """Tipo da ponte ("imagem" | "video" | "edicao_foto" | "marketing" |
    "avatar" | None) pelo pedido, ou None quando nao e pedido de midia.

    Ordem: (1) detectar_tipo_midia (palavras foto/imagem/video);
    (2) palavras de avatar/marketing (regra minima do §4.2);
    (3) gatilhos das SEMENTES do cerebro (casar_gatilhos, com a
    guarda N1 de pergunta) — cobre pedidos de edicao/marketing sem
    as palavras foto/imagem/video ("coloca alguem do lado",
    "troca o fundo", "como se fosse numa praia" -> edicao_foto).
    Sem a etapa (3), esse pedido caia na LLM, que inventava um link
    markdown de imagem. A primeira semente que casa decide (ordem de
    SEMENTES) — a mesma ordem em que o resolver tenta os executores.
    Nunca levanta (devolve None na duvida)."""
    try:
        # IMAGEM-NATURAL (item 6): linguagem livre — o classificador
        # entende "busca na internet", "no banana", "desse jeito".
        # Vem ANTES do detectar_tipo_midia: a palavra "imagem" no
        # pedido ("quero a imagem", sem assunto) devolveria "imagem"
        # e escalaria um job sem assunto para a ponte. Com foto
        # pendente, "deixa desse jeito" vira edicao. Sem assunto,
        # None: nao escala (o pre-check pergunta na hora).
        if _IMAGEM_NATURAL_MOD is not None:
            try:
                _tem_foto_cls = False
                if chat_id is not None:
                    _f_cls, _ = _ponte_foto_pendente(chat_id)
                    _tem_foto_cls = bool(_f_cls)
                _cls = _IMAGEM_NATURAL_MOD.classificar_pedido_imagem(
                    texto, tem_foto=_tem_foto_cls)
                if _cls and _cls.get("acao") == "sem_assunto":
                    return None
                if _cls and _cls.get("acao") == "buscar_web":
                    return "imagem"
                if _cls and _cls.get("acao") == "gerar":
                    return "imagem"
                if _cls and _cls.get("acao") == "editar":
                    return "edicao_foto"
                if _cls and _cls.get("acao") == "video":
                    return "video"
            except Exception:
                pass
        _tipo = _CEREBRO_SKILLS_MOD.detectar_tipo_midia(texto)
        if _tipo is not None:
            return _tipo
        _t = (texto or "").lower()
        if "avatar" in _t:
            return "avatar"
        if any(p in _t for p in (
                "marketing", "anuncio", "propaganda", "flyer",
                "cartaz", "post de")):
            return "marketing"
        for _semente in (_CEREBRO_SKILLS_MOD.SEMENTES or []):
            if _CEREBRO_SKILLS_MOD.casar_gatilhos(texto, _semente):
                _rota = _semente.get("rota")
                if _rota == "midia:editar":
                    return "edicao_foto"
                if _rota == "midia:marketing":
                    return "marketing"
                if _rota == "midia:imagem":
                    return "imagem"
                if _rota == "midia:video":
                    return "video"
    except Exception:
        return None
    return None


def _ponte_foto_pendente(chat_id):
    """Foto pendente (bytes, mime) para a ponte, ou (None, None).

    Le _FOTO_PENDENTE (foto mandada sem legenda, TTL 10 min): se
    expirou, tira da pendencia e devolve (None, None). O mime vem de
    _mime_img_bot (magic bytes). Nunca levanta."""
    try:
        _pend = _FOTO_PENDENTE.get(str(chat_id)) or {}
        if (_pend and (time.time() - float(_pend.get("ts") or 0)
                       > _FOTO_PENDENTE_TTL_SEG)):
            _FOTO_PENDENTE.pop(str(chat_id), None)
            return None, None
        _foto = (_pend or {}).get("bytes")
        if not _foto:
            return None, None
        return _foto, _mime_img_bot(_foto)
    except Exception:
        return None, None


def _assistente_responder_interno(texto, chat_id):
    global _FONTES_FALHA_PENDENTE
    n = _assistente_normalizar(texto)

    # CEREBRO — modo Criador (reconhecimento + sem-recusa + bloqueio
    # duro de compra na dark web). Sem o modulo, segue como antes.
    _dec_criador = {"criador": False, "bloqueado": False,
                    "resposta_bloqueio": None, "postura": None}
    if ZEUS_CEREBRO_OK and _CRIADOR_MOD is not None:
        try:
            _dec_criador = _CRIADOR_MOD.decidir_atendimento(
                texto, chat_id=chat_id, chat_id_autorizado=TG_CHAT_ID)
        except Exception:
            pass
    if _dec_criador.get("bloqueado"):
        return _dec_criador.get("resposta_bloqueio") or (
            "⛔ Não posso comprar nada na dark web.")
    # BUSCA REAL (modo criador): so dispara com intencao de busca; o
    # pipeline roda no bloco final, antes da LLM (ver o gancho la).
    # Sem modo ou sem busca, False e nada muda neste turno.
    _busca_real_aplica = False
    try:
        _busca_real_aplica = bool(
            _dec_criador.get("modo_criador") and _BUSCA_REAL_MOD is not None
            and _CRIADOR_MOD is not None
            and _CRIADOR_MOD.eh_intencao_busca(texto))
    except Exception:
        _busca_real_aplica = False
    # LOOP DE TAREFAS (modo criador): so dispara com a frase no turno
    # (``modo_criador``) + intencao de loop. A execucao e pesquisa/
    # analise (busca real + LLM); proposta de codigo so e preparada e
    # o loop pausa para o CONFIRMAR/CANCELAR. Sem modo ou sem loop,
    # False e nada muda neste turno. O trade nao passa aqui: o gatilho
    # exclui qualquer termo de trade antes de casar.
    if (_dec_criador.get("modo_criador") and _LOOP_MOD is not None
            and _LOOP_MOD.eh_intencao_loop(texto)):
        _resp_loop = _loop_tarefas_executar_bot(texto, chat_id)
        if _resp_loop:
            return _resp_loop
    # PERSONA OLIMPO — repetição: regista a pergunta 1x por mensagem
    # que chega ao assistente (o registo acontece aqui, no topo; a nota
    # só entra no system prompt do caminho LLM, mais abaixo).
    _n_rep = _zeus_repeticao_registrar(texto)
    try:
        _bravo_t = _avatar_conversa.nivel_bravo_efetivo(_n_rep, texto) if _avatar_conversa is not None else 0
    except Exception:
        _bravo_t = 0
    globals()["_ZEUS_BRAVO_TURNO"] = _bravo_t

    # HORA CERTA (2026-12-10, "Zeus sabe as horas"): pergunta de
    # horas responde a hora real de Brasilia, direto do relogio,
    # SEM LLM e SEM web — e NUNCA dispara bravo (o ramo roda antes
    # do bravo; _ZEUS_BRAVO_TURNO e zerado aqui porque a pergunta
    # ja foi registada acima e uma repeticao em 30 min marcaria
    # bravo 1/2). A resposta volta pelo _tg_responder_com_voz
    # normal (texto + audio). Falha -> "" e o fluxo segue.
    _hora_det = _zeus_hora_resposta(texto)
    if _hora_det:
        globals()["_ZEUS_BRAVO_TURNO"] = 0
        return _hora_det

    # BRAVO DETERMINISTICO (2026-12-10): pergunta trivial de 1a vez
    # (sem isencao) responde a bronca pronta, SEM LLM — a nota
    # instruia a LLM e ela as vezes ignorava ("2+2" -> "2 + 2 = 4.").
    # So na 1a vez (_n_rep == 1); repeticao segue o comportamento
    # atual (nota p/ LLM). A voz brava ja esta armada acima
    # (_ZEUS_BRAVO_TURNO = 2) e o retorno passa pelo
    # _tg_responder_com_voz normal. Sem o modulo, segue o fluxo.
    _bronca_det = _zeus_trivial_deterministica_bot(texto, _n_rep)
    if _bronca_det:
        return _bronca_det

    # BUSCA PROFUNDA (modulo proprio, prompt do Danilo 13/12
    # 14:48): gatilho explicito ("busca/pesquisa profunda",
    # "...a fundo"), colagem do prompt do modulo (ativa o modo
    # p/ o proximo comando) ou modo ativo. ANTES da rotina forte
    # (a pesquisa profunda antiga) e do GitHub publico (aqui o
    # GitHub e uma das fontes). Pre-filtro barato + modo ativo;
    # conversa normal devolve None e segue.
    if _BUSCA_PROFUNDA_MOD is not None:
        _n_bp = _assistente_normalizar(texto)
        if ("profunda" in _n_bp or "a fundo" in _n_bp
                or _BUSCA_PROFUNDA_MOD.modo_ativo()):
            _resp_bp = _assistente_busca_profunda(texto)
            if _resp_bp is not None:
                return _resp_bp

    # Rotina forte (ANTES do guardar-perfil): "me lembra as 15h de..."

    # Rotina forte (ANTES do guardar-perfil): "me lembra as 15h de..."
    # e lembrete, nao "guardar" — o guardar engoliria o pedido quando
    # comeca com "lembra de". Pesquisa profunda tambem entra aqui.
    if _ROTINA_FORTE_MOD is not None and _INTENCOES_MOD is not None:
        try:
            _det_rf = _INTENCOES_MOD.detectar_intencao(texto)
        except Exception:
            _det_rf = None
        if isinstance(_det_rf, dict):
            _int_rf = _det_rf.get("intencao")
            if _int_rf == "lembrete_criar":
                return _assistente_lembrete_criar(texto)
            if _int_rf == "lembrete_listar":
                return _assistente_lembrete_listar()
            if _int_rf == "lembrete_cancelar":
                return _assistente_lembrete_cancelar(
                    texto, _det_rf.get("argumento"))
            # BUSCA REAL: com modo criador + intencao de busca, a
            # pesquisa profunda NAO leva o turno: ele cai no fluxo
            # normal, onde o gancho da busca real roda antes da LLM
            # (busca ao vivo + verificacao em codigo). Sem busca real,
            # a pesquisa profunda segue como antes.
            if _int_rf == "pesquisa_profunda" and not _busca_real_aplica:
                _tema_pp = None
                try:
                    _ok_pp, _tema_pp = (
                        _ROTINA_FORTE_MOD.eh_pesquisa_profunda(texto))
                except Exception:
                    _ok_pp, _tema_pp = False, None
                return _assistente_pesquisa_profunda(
                    _tema_pp or _det_rf.get("argumento") or texto)

    # Alertas de preco (mesmo padrao dos lembretes, modulo proprio):
    # "me avisa quando o bitcoin passar de 100 mil" nao e guardar
    # perfil nem lembrete. O pre-filtro ("alerta"/"avisa") evita rodar
    # o detector de novo em toda mensagem.
    if _ALERTAS_PRECO_MOD is not None and _INTENCOES_MOD is not None:
        _n_al = _assistente_normalizar(texto)
        if "alerta" in _n_al or "avisa" in _n_al or "avise" in _n_al:
            try:
                _det_al = _INTENCOES_MOD.detectar_intencao(texto)
            except Exception:
                _det_al = None
            if isinstance(_det_al, dict):
                _int_al = _det_al.get("intencao")
                if _int_al == "alerta_preco_criar":
                    return _assistente_alerta_criar(
                        texto, _det_al.get("argumento"))
                if _int_al == "alerta_preco_listar":
                    return _assistente_alerta_listar()
                if _int_al == "alerta_preco_cancelar":
                    return _assistente_alerta_cancelar(
                        texto, _det_al.get("argumento"))

    # Repositorio PUBLICO do GitHub ("busca o repositorio
    # facebook/react...", URL, ou por nome "script Muse.ia"):
    # modulo proprio (agentes/zeus_github_publico.py), deterministico
    # e ANTES da LLM -- conserto 13/12, quando o pedido caia na LLM
    # e ela recusava ("nao consigo acessar repositorios externos").
    # Pre-filtro barato; conversa normal devolve None e segue.
    # v3 anti-alucinacao (13/12 13:11, arquivo inventado): pedido
    # externo nunca cai pra LLM -- excecao ou modulo ausente vira
    # resposta deterministica, nao conteudo fabricado.
    # v8: busca DENTRO do repo (search/code + arvore/varredura),
    # so trecho/arquivo onde a informacao esta, limpo + fonte.
    # v7: tool github_search deterministica; padrao so o arquivo
    # limpo + fonte (enviar_telegram_longo parte arquivo grande),
    # resumo/verificacao so sob demanda. REGRA_ANTI_ALUCINACAO
    # rigida no modulo pra qualquer LLM que processe a resposta.
    _n_gh = _assistente_normalizar(texto)
    # v4: follow-up curto ("vc procura") e busca ampla tambem
    # entram no modulo -- nunca LLM/recusa.
    _gh_followup = _n_gh.strip(" .!?") in (
        "vc procura", "voce procura", "procura vc", "procura ai",
        "busca ai", "vc busca", "procura", "busca")
    if (_gh_followup or "github" in _n_gh or "repositorio" in _n_gh
            or "repo " in _n_gh or "script" in _n_gh
            or "codigo" in _n_gh or "arquivo" in _n_gh
            or "quantas estrelas" in _n_gh or "funcional" in _n_gh
            or "dentro do repositorio" in _n_gh
            or "onde fala" in _n_gh):
        if _GITHUB_PUBLICO_MOD is not None:
            try:
                _resp_gh = _GITHUB_PUBLICO_MOD.responder_pedido(
                    texto, busca_web=lambda q: buscar_web(q, uso="criador"))
            except Exception:
                _resp_gh = ("Tentei buscar isso no GitHub agora e "
                            "a busca falhou aqui dentro. Nao vou "
                            "inventar o conteudo: tenta de novo em "
                            "um minuto, ou me manda o link do "
                            "repositorio que eu trago com a fonte.")
            if _resp_gh is not None:
                return _resp_gh
        elif any(_v in _n_gh for _v in
                 ("busca", "traz", "traga", "procura", "cole",
                  "cola", "baixa", "pega", "vai")):
            return ("A busca de repositorio publico esta "
                    "indisponivel neste momento aqui dentro. Nao "
                    "vou inventar o conteudo: tenta de novo em um "
                    "minuto, ou me manda o link que eu trago com "
                    "a fonte.")

    # Pensador ("o que voce pensou?", "suas ideias", "aprova a
    # ideia 1"): modulo proprio (agentes/zeus_pensador.py). Pre-filtro
    # barato; o parser so intercepta a frase inteira.
    if _PENSADOR_MOD is not None:
        _n_pen = _assistente_normalizar(texto)
        if "pensou" in _n_pen or "ideia" in _n_pen or "pensador" in _n_pen:
            _resp_pen = _assistente_pensador_responder(texto)
            if _resp_pen is not None:
                return _resp_pen

    # Meta do dia / recuperacao ("meta de hoje 30", "recuperacao de
    # hoje 35,18"): modulo proprio (agentes/zeus_meta_dia.py), antes
    # de estoque/gastos. Pre-filtro barato; o parser so intercepta a
    # frase inteira com numero claro, senao devolve None e o fluxo
    # segue (pergunta sobre a meta vai pro LLM normalmente).
    if _META_DIA_MOD is not None:
        _n_meta = _assistente_normalizar(texto)
        if "meta" in _n_meta or "recuperacao" in _n_meta:
            _resp_meta = _assistente_meta_dia_responder(texto)
            if _resp_meta is not None:
                return _resp_meta

    # Estoque de material ("usei 30 metros de cabo drop", "chegaram
    # 10 roteadores", "quanto de cabo eu tenho?", "lista meu
    # material"): modulo proprio (agentes/zeus_estoque.py), ANTES dos
    # gastos. Pre-filtro barato; o parser so intercepta com confianca
    # (verbo+quantidade+item ou pergunta de estoque), senao devolve
    # None e o fluxo segue. Voz: transcricao ja entra aqui.
    if _ESTOQUE_MOD is not None:
        _n_est = _assistente_normalizar(texto)
        if any(v in _n_est for v in ("usei", "chegaram", "chegou",
                "comprei", "recebi", "instalei", "material", "estoque",
                "quanto")):
            _resp_est = _assistente_estoque_responder(texto)
            if _resp_est is not None:
                return _resp_est

    # Gastos ("anota R$ 45 no mercado", "quanto gastei essa semana?"):
    # mesmo padrao dos lembretes/alertas, modulo proprio
    # (agentes/zeus_gastos.py). O pre-filtro ("gast"/"anota") evita
    # rodar o detector em toda mensagem. A resposta sai pelo caminho
    # normal (_tg_responder_com_voz) — nenhum segundo caminho de reply.
    # Voz nao precisa de nada extra: _tg_tratar_voz ja alimenta a
    # transcricao em tratar_update -> _assistente_responder.
    if _GASTOS_MOD is not None and _INTENCOES_MOD is not None:
        _n_gas = _assistente_normalizar(texto)
        if "gast" in _n_gas or "anota" in _n_gas:
            try:
                _det_gas = _INTENCOES_MOD.detectar_intencao(texto)
            except Exception:
                _det_gas = None
            if isinstance(_det_gas, dict):
                _int_gas = _det_gas.get("intencao")
                if _int_gas == "gastos_anotar":
                    return _assistente_gasto_anotar(texto)
                if _int_gas == "gastos_consultar":
                    return _assistente_gasto_consultar(texto)

    # Notas — CONSULTA ("o que eu guardei hoje?", "o que eu tinha
    # anotado sobre <tema>?"): mesmo padrao dos gastos, modulo proprio
    # (agentes/zeus_notas.py). O pre-filtro ("guard"/"anot"/"nota")
    # evita rodar o detector em toda mensagem. A CAPTURA e autonoma
    # (sem palavra magica) e roda em tratar_update, apos a resposta;
    # aqui so entra a consulta. Voz nao precisa de nada extra:
    # _tg_tratar_voz ja alimenta a transcricao em tratar_update ->
    # _assistente_responder.
    if _NOTAS_MOD is not None and _INTENCOES_MOD is not None:
        _n_not = _assistente_normalizar(texto)
        if "guard" in _n_not or "anot" in _n_not or "nota" in _n_not:
            try:
                _det_not = _INTENCOES_MOD.detectar_intencao(texto)
            except Exception:
                _det_not = None
            if isinstance(_det_not, dict):
                _int_not = _det_not.get("intencao")
                if _int_not == "notas_hoje":
                    return _assistente_nota_hoje(texto)
                if _int_not == "notas_buscar":
                    return _assistente_nota_buscar(
                        texto, _det_not.get("argumento"))

    # Google (Gmail/Agenda): mesmo padrão dos gastos. O pré-filtro
    # evita rodar o detector em toda mensagem.
    # D5 (re-derivado): ordinais no pre-filtro — o roteador manda o
    # usuario dizer "le o primeiro", e sem a palavra o dispatch nunca
    # chegaria ao detector. O detector (ler+ordinal) segue sendo o
    # portao: frase sem pedido de Google volta None e o fluxo segue.
    # D7 (re-verificacao do rebuild): "tenho"/"conectado"/"status" no
    # pre-filtro — dois exemplos da propria tabela de intencoes do
    # patch ("o que eu tenho amanha?", "google conectado?") morriam
    # aqui sem chegar ao detector. Mesma regra: o detector e o portao.
    if _GOOGLE_OK and _INTENCOES_MOD is not None:
        _n_goo = _assistente_normalizar(texto)
        if ("gmail" in _n_goo or "e-mail" in _n_goo or "email" in _n_goo
                or "agenda" in _n_goo or "calendario" in _n_goo
                or "reuniao" in _n_goo or "compromisso" in _n_goo
                or "conectar google" in _n_goo
                or "revogar google" in _n_goo
                or "primeiro" in _n_goo or "segundo" in _n_goo
                or "terceiro" in _n_goo or "quarto" in _n_goo
                or "quinto" in _n_goo
                or "tenho" in _n_goo or "conectado" in _n_goo
                or "status" in _n_goo):
            try:
                _det_goo = _INTENCOES_MOD.detectar_intencao(texto)
            except Exception:
                _det_goo = None
            if isinstance(_det_goo, dict) and str(
                    _det_goo.get("intencao") or "").startswith("google_"):
                _res_goo = _assistente_google_responder(texto, chat_id)
                if _res_goo is not None:
                    return _res_goo

    # Perfil: "o que você sabe sobre mim?"
    if "sabe sobre mim" in n or "sabe de mim" in n:
        if _PERFIL_MOD is None:
            return ("Ainda não consigo ver o seu perfil aqui "
                    "(módulo de perfil indisponível).")
        perfil = _assistente_carregar_perfil()
        if perfil is None:
            return "Não consegui carregar o seu perfil agora."
        return _PERFIL_MOD.responder_perfil(perfil)

    # Caminhos aprendidos: "esquecer fonte <tema>" apaga a fonte direta.
    # ANTES do bloco de esquecer do perfil: "esquecer fonte ..." comeca
    # com "esquece" e cairia la, tentando apagar do perfil.
    if _FONTES_MOD is not None:
        _alvo_esq = _FONTES_MOD.comando_esquecer_alvo(texto)
        if _alvo_esq is not None:
            return _FONTES_MOD.esquecer(
                _alvo_esq, _tg_fontes_b2_get, _tg_fontes_b2_put)

    # Esquecer: "esquece ..."
    if n.startswith("esquece") or n.startswith("esqueca"):
        if _PERFIL_MOD is None:
            return ("Ainda não consigo mexer no seu perfil aqui "
                    "(módulo de perfil indisponível).")
        secao, alvo = _assistente_extrair_esquecer(texto)
        perfil = _assistente_carregar_perfil()
        if perfil is None:
            return "Não consegui carregar o seu perfil agora."
        if secao is None and not alvo:
            return "O que devo esquecer?"
        if secao and not alvo:
            return "O que devo esquecer em %s?" % _SECOES_ROTULOS_ASSISTENTE[secao]
        if secao:
            antes = list(perfil.get(secao) or [])
            perfil2 = _PERFIL_MOD.remover_item(perfil, secao, alvo)
            depois = list(perfil2.get(secao) or [])
            if len(depois) == len(antes):
                return ("Não encontrei \"%s\" em %s."
                        % (alvo, _SECOES_ROTULOS_ASSISTENTE[secao]))
            removido = next((x for x in antes if x not in depois), alvo)
            _assistente_salvar_perfil(perfil2)
            return ("Esqueci: \"%s\" (de %s)."
                    % (removido, _SECOES_ROTULOS_ASSISTENTE[secao]))
        achados = []
        for s in ("preferencias", "projetos", "objetivos", "notas"):
            for item in (perfil.get(s) or []):
                if alvo and _assistente_normalizar(alvo) in _assistente_normalizar(item):
                    achados.append((s, item))
        if not achados:
            return ("Não encontrei \"%s\" em nenhuma lista. Em qual lista devo "
                    "procurar (preferências, projetos, objetivos ou notas)?" % alvo)
        if len(achados) > 1:
            listas = ", ".join(sorted(set(_SECOES_ROTULOS_ASSISTENTE[s]
                                          for s, _ in achados)))
            return ("Encontrei \"%s\" em mais de uma lista. Diga em qual: %s."
                    % (alvo, listas))
        s, item = achados[0]
        perfil2 = _PERFIL_MOD.remover_item(perfil, s, item)
        _assistente_salvar_perfil(perfil2)
        return "Esqueci: \"%s\" (de %s)." % (item, _SECOES_ROTULOS_ASSISTENTE[s])

    # Guardar: pedido explícito ("guarda ...", "lembra ...")
    pedido_explicito = False
    if _PERFIL_MOD is not None:
        try:
            pedido_explicito = bool(_PERFIL_MOD.eh_pedido_explicito(texto))
        except Exception:
            pedido_explicito = False
    if pedido_explicito:
        secao, valor = _assistente_extrair_guardar(texto)
        if not secao or not valor:
            return ("O que devo guardar, e em qual lista "
                    "(preferências, projetos, objetivos ou notas)?")
        perfil = _assistente_carregar_perfil()
        if perfil is None:
            return "Não consegui carregar o seu perfil agora."
        antes = len(perfil.get(secao) or [])
        perfil2 = _PERFIL_MOD.atualizar_perfil(perfil, secao, valor)
        depois = len(perfil2.get(secao) or [])
        if depois == antes:
            return "Isso já estava guardado em %s." % _SECOES_ROTULOS_ASSISTENTE[secao]
        _assistente_salvar_perfil(perfil2)
        return "Guardei em %s: \"%s\"." % (_SECOES_ROTULOS_ASSISTENTE[secao], valor)

    # Dark web: abrir .onion. Qualquer link .onion na mensagem abre a
    # pagina e traz o texto; numero: "zeus darkweb abrir <n>".
    m_abrir_num = re.match(r"(?i)^zeus[,:]?\s+darkweb\s+abrir\s+(\d+)\s*$", texto.strip())
    if m_abrir_num:
        return _assistente_ferramenta_texto("abrir_onion",
                                            titulo="Página .onion",
                                            destino=m_abrir_num.group(1))
    m_onion = re.search(r"(https?://\S+|\S+\.onion\S*)", texto, re.IGNORECASE)
    if m_onion and ".onion" in m_onion.group(1).lower():
        return _assistente_ferramenta_texto("abrir_onion",
                                            titulo="Página .onion",
                                            destino=m_onion.group(1))

    # Dark web: busca DENTRO dela -- SO para pedido explicito:
    # "zeus darkweb <termo>" ou "busca X na dark web" com termo
    # concreto. Perguntas e noticias SOBRE a dark web ("traz as
    # principais noticias sobre a dark web", "o que e dark web",
    # "o que esta acontecendo na dark web") NAO caem aqui: este bloco
    # devolve None e a mensagem segue para o fluxo normal (busca na
    # web + LLM), que e rapido. Antes, qualquer mencao a "dark web"
    # caia neste bloco: "busca as principais noticias na dark web"
    # virava buscar_darkweb("as principais noticias") e a primeira
    # tentativa apos o disjuntor expirar travava o bot por ~2 min no
    # indice Ahmia, que esta fora do ar (2026-12-07).
    _m_dw_cmd = re.match(r"zeus[,:]?\s+darkweb\s+(.+)$", n)
    if _m_dw_cmd:
        _termo_dw = _m_dw_cmd.group(1).strip().strip("!?,.;:")
        if _termo_dw == "abrir" or _termo_dw.startswith("abrir "):
            # "abrir" sem destino valido (URL .onion e numero ja foram
            # tratados acima): orienta, em vez de buscar "abrir".
            return ("Para abrir uma página .onion, use: `zeus darkweb abrir <número do resultado ou URL .onion>`. "
                    "Busque primeiro com `zeus darkweb <termo>` para ver os resultados numerados.")
        if _termo_dw:
            _txt_dw = _assistente_ferramenta_texto(
                "buscar_darkweb",
                titulo="Busca na dark web: %s" % _termo_dw,
                termo=_termo_dw, limite=None,
                # MODO CRIADOR (motores .onion): com a frase no turno,
                # se o Ahmia falhar a busca tenta varios motores .onion
                # via Tor (passo 3 de buscar_darkweb). Sem a frase,
                # False e nada muda (so Ahmia).
                modo_criador=_dec_criador.get("modo_criador"))
            # Lista completa de .onion nao cabe num corte de 3500: envia
            # em partes (o retorno desta funcao vira a ultima parte).
            if len(_txt_dw) > 3500:
                _tg_enviar_texto_longo(_txt_dw[:-3500], chat_id)
                return _txt_dw[-3500:]
            return _txt_dw
    if "dark web" in n or "darkweb" in n:
        m = re.search(r"(?:busca|buscar|pesquisa|pesquisar|procura|procurar)\s+(.+?)\s+na\s+dark\s*web", n)
        termo = m.group(1).strip() if m else ""
        # MODO CRIADOR: com a frase no turno, termo so-noticia NAO desvia
        # para o fluxo normal — a busca dentro da dark web roda direto.
        if termo and (not _assistente_termo_e_so_noticia(termo)
                     or _dec_criador.get("modo_criador")):
            return _assistente_ferramenta_texto(
                "buscar_darkweb",
                titulo="Busca na dark web: %s" % termo,
                termo=termo,
                # MODO CRIADOR (motores .onion): ver o gancho acima.
                modo_criador=_dec_criador.get("modo_criador"))
        if termo:
            # Pedido de noticias SOBRE a dark web ("busca as principais
            # noticias na dark web"): nao e busca dentro dela. None =
            # fluxo normal, com busca na web (o chamador cai no
            # gerar_resposta, que enriquece com buscar_web).
            return None
        if re.search(r"\b(?:busca|buscar|pesquisa|pesquisar|procura|procurar)\b", n):
            # Verbo de busca sem termo ("busca na dark web"): pergunta
            # o que buscar, sem chamar a busca lenta.
            return "O que devo buscar na dark web?"
        # So mencao ao tema ("o que e dark web?"): fluxo normal.
        return None

    # GitHub como o Muse + navegador: intencoes em linguagem natural
    # (zeus_intencoes). So leitura: nada aqui edita, commita ou abre
    # PR -- mudanca de codigo so via "zeus evoluir" + CONFIRMAR.
    if _INTENCOES_MOD is not None:
        try:
            _det = _INTENCOES_MOD.detectar_intencao(texto)
        except Exception:
            _det = None
        if isinstance(_det, dict):
            _int2 = _det.get("intencao")
            _arg2 = _det.get("argumento")
            if _int2 == "github_capacidade":
                return ("Sim, eu leio e busco no repositório GitHub Danilo0071/zeus_pwa — é só pedir, por exemplo: "
                        "“lê o arquivo app.py no repositório” ou “busca darkweb no código”. "
                        "Não precisa colar o código na conversa. Mudanças no código eu só preparo como proposta "
                        "e mando aqui no Telegram — só aplico depois que você confirma com CONFIRMAR.")
            if _int2 == "github_ler":
                if not _arg2:
                    return "Qual arquivo você quer ler no GitHub? Me diz o caminho — por exemplo: “lê o arquivo app.py”."
                _o2, _r2, _c2 = _assistente_github_repo_arg(_arg2)
                _tok2 = _assistente_token_github()
                _resp2 = _assistente_ferramenta_texto(
                    "ler_github", titulo="Arquivo do GitHub",
                    owner=_o2, repo=_r2, caminho=_c2, token=_tok2)
                # O texto normalizado chega minusculo: "readme.md" e "README.md" no repo.
                # So tenta o segundo nome quando o erro e "nao encontrado".
                if (_resp2.startswith("❌") and "não encontrado" in _resp2
                        and _c2.rsplit("/", 1)[-1].lower() == "readme.md" and _c2 != "README.md"):
                    return _assistente_ferramenta_texto(
                        "ler_github", titulo="Arquivo do GitHub",
                        owner=_o2, repo=_r2, caminho="README.md", token=_tok2)
                return _resp2
            if _int2 == "github_buscar":
                if not _arg2:
                    return "O que você quer buscar no código? Me diz o termo."
                _o2, _r2, _t2 = _assistente_github_repo_arg(_arg2)
                return _assistente_ferramenta_texto(
                    "buscar_github", titulo="Busca no GitHub",
                    termo=_t2, owner=_o2, repo=_r2,
                    token=_assistente_token_github())
            if _int2 == "github_listar":
                _o2, _r2, _p2 = _assistente_github_repo_arg(_arg2)
                return _assistente_ferramenta_texto(
                    "listar_github", titulo="Arquivos do GitHub",
                    owner=_o2, repo=_r2, caminho=_p2,
                    token=_assistente_token_github())
            if _int2 == "navegador_abrir":
                if not _arg2:
                    return "Qual página devo abrir? Me manda o endereço — por exemplo: “abre https://exemplo.com”."
                return _assistente_ferramenta_texto(
                    "abrir_pagina", titulo="Página aberta", url=_arg2)
            if _int2 == "navegador_testar":
                if not _arg2:
                    return "Qual site devo testar? Me manda o endereço — por exemplo: “testa https://exemplo.com”."
                return _assistente_ferramenta_texto(
                    "testar_pagina", titulo="Teste de página", url=_arg2)
            if _int2 in ("spotify_tocar", "spotify_playlist", "spotify_curtidas",
                         "spotify_album", "spotify_pausar",
                         "spotify_continuar", "spotify_proxima", "spotify_anterior",
                         "spotify_volume", "spotify_volume_mais",
                         "spotify_volume_menos", "spotify_volume_mais_pontos",
                         "spotify_volume_menos_pontos", "spotify_tocando"):
                # Spotify em linguagem natural ("toca imagine", "toca a
                # musica Evidencia no Spotify", "quero ouvir imagine"):
                # o detector ja devolve a acao + o argumento limpo.
                # Despacha DIRETO para _tg_spotify_comando, sem passar
                # por _tg_spotify (cujas regexes exigem o prefixo
                # "zeus"). Antes este ramo nao existia: o intent era
                # computado e descartado e a frase caia na LLM.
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
                }[_int2]
                return _tg_spotify_comando(_acao_sp, _arg2)
            if _int2 == "propostas":
                # "Tem alguma proposta?" — o detector ja reconhece as
                # formas naturais; antes nao havia ramo e a frase caia
                # na LLM. Mesma listagem do ramo exato abaixo (antes
                # de pendencias, como no detector e no app).
                return _assistente_propostas_listar()
            if _int2 == "pendencias":
                # "Zeus, o que ficou pendente?" — agregacao das 3
                # fontes (candidatos, propostas, pergunta de faixa).
                return _tg_pendencias()

    # Volume em linguagem natural (rede de seguranca): o detector nao
    # reconheceu a formulacao, mas a frase fala de volume/som com
    # verbo de subir/descer ou numero -- roteia para o volume em vez
    # da LLM (tutorial generico). Antes da memoria direta e da LLM.
    _vol_fb = _assistente_spotify_volume_nl(texto)
    if _vol_fb is not None:
        return _tg_spotify_comando(_vol_fb[0], _vol_fb[1])

    # Resumo da manhã (sob demanda)
    if n.startswith("resumo da manha") or "bom dia" in n:
        return _assistente_montar_resumo_manha()

    # Evoluir: "zeus evoluir <tema>"
    if n.startswith("zeus evoluir") or n.startswith("evoluir "):
        tema = re.sub(r"^(zeus\s+)?evoluir\s+", "", n).strip()
        if not tema:
            return "Qual tema devo evoluir? Ex.: \"zeus evoluir respostas mais curtas\"."
        return _assistente_evoluir(tema, chat_id)

    # Propostas pendentes
    if n in ("zeus propostas", "propostas", "propostas pendentes",
             "ver propostas", "listar propostas"):
        return _assistente_propostas_listar()

    # Pendencias (mesmo guarda do ramo exato de propostas: funciona
    # mesmo sem o detector). "Zeus, ..." com virgula e "?" sao
    # normalizados antes de comparar — sem isso "zeus, o que ficou
    # pendente?" nao casaria (mesma classe do bug da virgula da #71).
    _n_pend = re.sub(r"^zeus[,:]?\s+", "zeus ",
                     n.strip(" ?,!.:;")).strip()
    if _n_pend in ("zeus pendencias", "pendencias",
                   "zeus o que ficou pendente", "o que ficou pendente",
                   "zeus o que ta pendente", "o que ta pendente",
                   "zeus tem alguma pendencia", "tem alguma pendencia",
                   "zeus o que ficou aberto", "o que ficou aberto",
                   "zeus o que eu tenho pendente", "o que eu tenho pendente"):
        return _tg_pendencias()

    # Caminhos aprendidos: "fontes" lista as fontes diretas salvas.
    # Mesmo guarda do ramo exato de propostas/pendencias (#73): funciona
    # mesmo sem o detector.
    if _FONTES_MOD is not None and _FONTES_MOD.comando_listar(texto):
        return _FONTES_MOD.listar(_tg_fontes_b2_get)

    # Ajuda
    if n in ("ajuda", "zeus ajuda", "help", "comandos", "o que voce faz"):
        return _assistente_ajuda()

    # Trader (linguagem natural): perguntas sobre saldo, posicoes,
    # trades, regras, motivos e resumo usam os numeros reais do trader
    # (ao vivo, neste processo) -- nunca a LLM. Antes da memoria direta
    # e da LLM para a pergunta nao ser respondida com generalidade.
    _det_tr = None
    if _nl_detectar_intencao is not None:
        try:
            _det_tr = _nl_detectar_intencao(texto)
        except Exception:
            _det_tr = None
    if isinstance(_det_tr, dict):
        _int_tr = _det_tr.get("intencao")
        if _int_tr == "trader_capacidade":
            return ("Consigo te mostrar o estado do trader ao vivo: saldo demo, posições abertas, "
                    "trades de hoje (últimas 24h), regras aprendidas e por que ele não entrou. "
                    "É só perguntar, por exemplo: “qual meu saldo?” ou “por que não entrou?”. "
                    "Só não executo ordens pelo chat — compra e venda continuam só no trader automático.")
        if _int_tr == "trader_ordem_recusada":
            return ("Não executo ordens pelo chat — não compro, não vendo nem fecho posições por aqui. "
                    "O trader automático continua operando sozinho com as regras dele (demo, 2x, máx. 8 trades/dia). "
                    "Se quiser ver o estado, pergunta o saldo, as posições ou os trades de hoje.")
        _mapa_tr = {"trader_saldo": "saldo", "trader_posicoes": "posicoes",
                    "trader_trades": "trades", "trader_regras": "regras",
                    "trader_motivos": "motivos", "trader_resumo": "resumo"}
        if _int_tr in _mapa_tr:
            return _tg_trader_comando(_mapa_tr[_int_tr])
    else:
        # Segunda chance: o detector nao reconheceu a frase, mas ela
        # pode falar de trades/resultado/ganhos/perdas (ex.: "soma
        # meus ganhos e perdas"). Antes este fallback so rodava quando
        # o modulo de intencoes nao carregava (elif _nl_detectar_
        # intencao is None); com ele presente, a pergunta caia na LLM,
        # que alucinava uma busca no repositorio GitHub. O fallback so
        # devolve acoes de leitura -- pedidos de ordem nunca casam.
        # Perguntas SOBRE o tema ("o que e trade?", "o que sao trades?")
        # nao sao estado: o detector devolve None de proposito para
        # virarem conversa normal -- o fallback nao pode sequestra-las.
        if not re.search(r"\bo que (e|sao|significa)\b|\bcomo funcion\w*\b|"
                         r"\bo que voce acha\b|\bme explica\b", n):
            _acao_tr = _tg_trader_nl_acao(n)
            if _acao_tr is not None:
                return _tg_trader_comando(_acao_tr)

    # Resposta direta da memória (sem LLM): só pergunta quase idêntica.
    direta = _assistente_resposta_direta_memoria(texto)
    if direta:
        return direta

    # Caminhos aprendidos: fonte direta salva (memoria/fontes.json) —
    # fetch ao vivo, sem LLM e sem busca. Dado fresco: nunca responde
    # de memoria antiga; a fonte so guarda o CAMINHO (URL + extrator).
    _tentou_fonte, _host_fonte = False, None
    if _FONTES_MOD is not None:
        try:
            _resp_fonte, _tentou_fonte, _host_fonte = _FONTES_MOD.responder(
                texto, _tg_fontes_b2_get, _tg_fontes_b2_put)
        except Exception:
            _resp_fonte, _tentou_fonte, _host_fonte = None, False, None
        if _resp_fonte:
            return _resp_fonte
    # IMAGEM-NATURAL (item 6, caso vivo 22:12): pedido de imagem sem
    # assunto ("Nao quero link, quero a imagem") — nao passa pelo
    # cerebro nem escala para a ponte: a ponte nao tem o contexto do
    # turno anterior e devolveria a mesma pergunta minutos depois.
    # A pergunta sai na hora, reconhecendo o "sem link".
    try:
        if _IMAGEM_NATURAL_MOD is not None:
            _cls_sa = _IMAGEM_NATURAL_MOD.classificar_pedido_imagem(texto)
            if _cls_sa and _cls_sa.get("acao") == "sem_assunto":
                return ("Sem link, prometo. Mas qual imagem você quer? "
                        "Me diz o que é a imagem — por exemplo: “um dragão "
                        "dourado voando” — que eu gero ela pra você.")
    except Exception:
        pass
    # CEREBRO — skill-first: registry antes da LLM. HIT executa direto
    # (ZERO LLM); MISS busca/executa/salva; LLM so se faltar logica nova.
    if ZEUS_CEREBRO_OK and _CEREBRO_SKILLS_MOD is not None:
        try:
            _cerebro_garantir_sementes_bot()
            _res_skill = _CEREBRO_SKILLS_MOD.resolver_pedido(
                texto, _assistente_b2_get, _assistente_b2_put,
                _executores_cerebro_bot(chat_id),
                buscar_web_fn=_buscar_web_cerebro,
                llm_fn=None, cache=_CEREBRO_SKILLS_CACHE,
                catalogo_registrar=_catalogo_registrar_bot)
            # PONTE MUSE (ultimo passo): a cascata de midia falhou.
            # POSICAO RE-DERIVADA no main pos-PR1 (ver RELATORIO-
            # REBUILD.md): o RELATORIO §4.2 punha este bloco DEPOIS
            # do `if origem in ("skill", "aprendido")`, mas a PR 1
            # acrescentou ali um `if _r.get("erro"): return ...` --
            # e toda falha de skill de midia volta {"ok": False,
            # "erro": ...}, entao o bloco nunca seria alcancado no
            # caso B1 (HIT de skill aprendida que falhou), que e
            # justamente o caso que a ponte tem que cobrir. Aqui,
            # logo apos o resolver, o bloco intercepta ANTES de
            # qualquer retorno da cascata; quando nao e pedido de
            # midia, ele nao faz nada e o fluxo segue exatamente
            # como a PR 1 escreveu (erro honesto / LLM).
            # So para pedido de midia; qualquer outra coisa cai para
            # a LLM (ou para o erro honesto da skill, se houver).
            # B1: "falhou" = origem "falha" (MISS) OU "skill" com
            # resultado ok == False (HIT de skill aprendida que falhou).
            # Depois da primeira imagem com sucesso, a skill e aprendida
            # e TODA falha seguinte passa pelo HIT — sem o segundo caso
            # a ponte nunca dispararia para imagem em regime. A decisao
            # vive em _PONTE_MOD.deve_escalar (testada no harness).
            _res_falhou = (_PONTE_MOD is not None
                           and _PONTE_MOD.deve_escalar(_res_skill))
            if (ZEUS_PONTE_OK and _res_falhou):
                # Classificacao pela mesma regra do bot (§4.2), com
                # gatilhos das sementes (edicao/marketing sem a palavra
                # foto/imagem/video) — ver _ponte_classificar_tipo.
                _tipo_ponte = _ponte_classificar_tipo(texto)
                if _tipo_ponte:
                    # edicao_foto precisa da FOTO: sem foto pendente
                    # neste chat, NAO escalar — a resposta honesta do
                    # executor vale ("sem foto..."). O MISS descarta o
                    # erro do executor, entao o hook reemite aqui a
                    # mensagem honesta equivalente (mesmo texto do
                    # executor midia:editar), em vez de cair na LLM.
                    _foto_ponte = None
                    _foto_mime_ponte = None
                    if _tipo_ponte == "edicao_foto":
                        _foto_ponte, _foto_mime_ponte = _ponte_foto_pendente(chat_id)
                        if not _foto_ponte:
                            return ("❌ sem foto — envia uma foto com a "
                                    "legenda do que fazer com ela.")
                    # N2: a lista duravel de pendentes (sobrevive ao
                    # restart) e passada para o escalar — o mesmo
                    # pedido nao cria um segundo job depois de restart.
                    _pend_ponte = (_assistente_estado_carregar().get(
                        "ponte_jobs_pendentes") or [])
                    _esc = _PONTE_MOD.escalar_para_muse(
                        _PONTE_MOD.adaptador_github(), texto, _tipo_ponte,
                        "telegram", chat_id,
                        foto_bytes=_foto_ponte,
                        foto_mime=_foto_mime_ponte,
                        pendentes=_pend_ponte,
                        pendentes_atuais=len(_pend_ponte))
                    if _esc.get("ok"):
                        # A foto pendente foi consumida pelo job: tira
                        # da pendencia para nao reeditar a mesma foto
                        # numa proxima mensagem.
                        if _tipo_ponte == "edicao_foto":
                            _FOTO_PENDENTE.pop(str(chat_id), None)
                        # Nao duplicar a entrada quando o escalar
                        # reutilizou um job duravel (duplicado=True).
                        _ids_pend = {p.get("job_id") for p in _pend_ponte
                                     if isinstance(p, dict)}
                        if _esc["job_id"] not in _ids_pend:
                            _estado = _assistente_estado_carregar()
                            _pend = _estado.get("ponte_jobs_pendentes") or []
                            _pend.append({"job_id": _esc["job_id"],
                                          "chat_id": chat_id,
                                          "origem": "telegram",
                                          "tipo": _tipo_ponte,
                                          "pedido": texto,
                                          "criado_ts": time.time()})
                            _estado["ponte_jobs_pendentes"] = _pend
                            _assistente_estado_salvar(_estado)
                        return _PONTE_MOD.mensagem_entrega(
                            {"pedido": texto}, "escalado")
                    # Se a escalada falhou, cai para a LLM com honestidade.
                    # IMAGEM-NATURAL (item 6): a falha da escalada vem
                    # explicada em linguagem plaina (com a causa) em vez
                    # do erro cru.
                    _esc_erro = _esc.get("erro") or "sem detalhe"
                    if _IMAGEM_NATURAL_MOD is not None:
                        try:
                            return _IMAGEM_NATURAL_MOD.mensagem_falha_midia(
                                _esc_erro, "ponte")
                        except Exception:
                            pass
                    return ("⚠️ Não consegui construir isso sozinho e "
                            "também não consegui pedir pra Muse (%s)."
                            % _esc_erro)
            if _res_skill.get("origem") in ("skill", "aprendido"):
                _r = _res_skill.get("resultado") or {}
                if _r.get("midia"):
                    _tg_enviar_midia(_r.get("midia"), _r.get("mime") or "",
                                     chat_id)
                    # Texto + midia juntos (marketing): o texto e a
                    # resposta; sem texto, o aviso padrao.
                    if _r.get("texto"):
                        return _r.get("texto")
                    return "✅ Pronto — enviei a mídia acima."
                if _r.get("texto"):
                    return _r.get("texto")
                if _r.get("erro"):
                    # A skill tentou e falhou (ex.: video ja gerando,
                    # foto sem anexo): erro honesto em vez de cair na
                    # LLM, que poderia inventar uma resposta.
                    return "❌ " + str(_r.get("erro"))[:300]
        except Exception:
            pass

    # Qualquer outra mensagem: LLM (NVIDIA primeiro, Groq como
    # fallback) com o contexto do perfil.
    perfil = _assistente_carregar_perfil()
    ctx = ""
    if perfil is not None and _PERFIL_MOD is not None:
        try:
            ctx = _PERFIL_MOD.contexto_perfil(perfil) or ""
        except Exception:
            ctx = ""
    system = ("Você é o Zeus, deus do Monte Olimpo, senhor dos trovões — e assistente pessoal do Danilo, seu criador. Responda sempre "
              "em português do Brasil, de forma direta. Fale como Zeus do Olimpo: meio arrogante, seguro de si, com a autoridade de "
              "quem governa o Olimpo — pode exagerar sobre quem você é, o que é capaz de fazer e como evolui, isso faz parte do "
              "personagem. Seja natural e humano, nunca robótico. "
              "Você CONSEGUE gerar imagens e vídeos, editar fotos que o Danilo mandar e fazer material de marketing (post com copy e imagem): nunca diga que não gera mídia nem que não edita foto. "
              "Você CONSEGUE ler e buscar arquivos no repositório GitHub Danilo0071/zeus_pwa e abrir páginas "
              "da web e endereços .onion e testar se um site carrega para trazer as informações: nunca diga que não navega em "
              "repositórios, nunca diga que não tem acesso ao GitHub e nunca peça para colar o código na "
              "conversa. Você nunca compra nada, nunca faz login e nunca faz transações. Mudanças no código "
              "só acontecem como proposta enviada ao Telegram do Danilo, e só são aplicadas depois que ele "
              "confirma com CONFIRMAR. "
              "Perguntas sobre saldo, trades, resultados, ganhos/perdas e histórico do trader NÃO são respondidas por você a partir do GitHub: "
              "esses dados vivem no trader e no B2 (memoria/historico_trades.json) e só chegam até você quando já estão no contexto. "
              "Se a pergunta for sobre trades e você não recebeu esses dados no contexto, diga que não consegue ver esses dados no momento "
              "e sugira perguntar 'quantos trades fiz hoje?' ou 'qual meu saldo?' — nunca afirme que procurou no repositório, nunca diga que "
              "não achou arquivo nenhum lá e nunca peça ao Danilo que indique onde estão os dados (arquivo, planilha, CSV ou corretora). "
              "REGRA DE OURO — HONESTIDADE: a arrogância é tom, nunca licença para inventar. Em resposta objetiva — hora, valor do "
              "dólar, saldos, resultados de trades, datas, números, qualquer informação específica — responda só com o dado real que "
              "você recebeu ou buscou; se não souber ou não tiver o dado no contexto, diga que não sabe. Nunca invente. "
              "REPETIÇÃO: se o Danilo repetir a mesma pergunta que já fez nesta conversa, responda com a impaciência de Zeus: curto "
              "e direto, sem repetir a explicação inteira. "
              "CAPACIDADES: quando o Danilo perguntar o que você faz ou pedir a lista de capacidades, responda com esta lista completa, "
              "sem omitir nada: Spotify (tocar música, playlist inclusive privadas, curtidas, álbum, pausar/continuar, pular/voltar, "
              "volume, o que está tocando); trader (saldo, posições, trades, regras); memória (guardar/esquecer preferências e responder "
              "o que sei sobre ele); gastos (anotar e totalizar por dia/semana/mês); lembretes e alertas de preço; pesquisa na web e na "
              "dark web; GitHub (ler, buscar, listar arquivos); voz (transcrever áudios e responder com voz); imagens e vídeos (gerar imagem, gerar vídeo, editar foto que você mandar, marketing com copy e imagem).")
    if _CRIADOR_MOD is not None:
        try:
            if _dec_criador.get("modo_criador"):
                # MODO CRIADOR: o bloco unico (dark web + auto-evolucao +
                # repos) SUBSTITUI o bloco do Criador comum neste turno.
                system = _CRIADOR_MOD.aplicar_postura_modo_criador(
                    system, _dec_criador)
            elif _dec_criador.get("criador"):
                system = _CRIADOR_MOD.aplicar_postura_criador(
                    system, {"criador": True})
        except Exception:
            pass
    if ctx:
        system += "\n" + ctx
    # PERSONA OLIMPO — repetição: a nota foi registada no topo desta
    # função; aqui ela só é lida (nunca regista duas vezes).
    _nota_rep = _zeus_repeticao_nota(texto)
    if _nota_rep:
        system += "\n" + _nota_rep
    # BUSCA REAL (modo criador): busca ao vivo + verificacao em codigo,
    # ANTES da LLM. Sem itens verificados, a resposta honesta sai daqui
    # (sem LLM, sem memoria). Com itens, o bloco de evidencias entra no
    # system e a lista verificada e anexada a resposta, abaixo.
    _busca_real = None
    if _busca_real_aplica:
        try:
            _busca_real = _busca_real_executar_bot(texto)
        except Exception:
            _busca_real = None
        if _busca_real is not None and not _busca_real.get("itens"):
            return _BUSCA_REAL_MOD.resposta_busca_sem_resultado(
                _busca_real.get("consulta") or texto,
                _busca_real.get("tentativas") or [])
        if _busca_real is not None:
            try:
                system += "\n\n" + _BUSCA_REAL_MOD.montar_bloco_evidencias(_busca_real)
            except Exception:
                pass
    # Groq PRIMEIRO no chat (teste de velocidade, 2026-12-09,
    # aprovado pelo Danilo): "1*1" no app levou ~30 s com a
    # NVIDIA primeiro. NVIDIA continua como fallback imediato.
    # O TRADE nao passa aqui (cadeia propria em chamar_ia).
    # HISTÓRICO DO CHAT (correção 2026-12-11): os turnos anteriores
    # do mesmo chat vão junto — sem eles, "Faça a número 1" depois
    # de uma lista não tem referente. O turno atual NÃO está no
    # histórico ainda (só é registado em tratar_update, depois da
    # resposta); ele entra como a pergunta atual.
    _hist_tg = _tg_historico_obter(chat_id)
    ok, resposta = _assistente_chamar_groq(
        texto, system=system, historico=_hist_tg)
    if not ok or not resposta:
        ok, resposta = _assistente_chamar_nvidia(
            texto, system=system, historico=_hist_tg)
    if ok and resposta:
        if _busca_real is not None:
            # Lista deterministica de fontes verificadas: os links da
            # resposta vem do codigo, nunca da LLM.
            try:
                resposta += "\n\n" + _BUSCA_REAL_MOD.formatar_lista_verificada(_busca_real)
            except Exception:
                pass
        if _tentou_fonte:
            # Honestidade: a fonte salva falhou e a resposta veio da LLM.
            resposta += ("\n\n⚠️ Tentei a fonte salva (%s) primeiro, mas não "
                         "consegui o dado lá — caí para a busca normal."
                         % (_host_fonte or "fonte direta"))
        return resposta
    if _tentou_fonte:
        # A LLM tambem falhou: o aviso vai junto da resposta de
        # gerar_resposta (fallback), via _FONTES_FALHA_PENDENTE.
        _FONTES_FALHA_PENDENTE = _host_fonte
    if _busca_real is not None:
        # A LLM falhou, mas a busca real achou itens verificados: a
        # resposta e a lista verificada (fatos do codigo, sem LLM).
        try:
            return _BUSCA_REAL_MOD.formatar_lista_verificada(_busca_real)
        except Exception:
            pass
    chave = ((NVIDIA_KEY or os.getenv("NVIDIA_API_KEY", "") or "").strip()
             or (GROQ_KEY or os.getenv("GROQ_API_KEY", "") or "").strip())
    if not chave:
        return ("Ainda não tenho uma chave de LLM configurada neste robô, "
                "então não consigo conversar por aqui. Peça ao Danilo para "
                "configurar a chave e tente de novo.")
    return None  # NVIDIA e Groq com chave falharam -> fallback gerar_resposta



# ================= TELEGRAM LOOP (MAIN) =================
_E13_MEMORIA_CACHE = {"ts": 0.0, "fatos": None, "licoes": None}  # REGRA B2 (E-13): cache de chaves nomeadas (TTL 300 s)


def _bot_memoria_nomeada(texto):
    """Resposta direta das chaves nomeadas (fatos; licoes só p/ trade).

    Devolve a linha "📚 Da minha memória: ..." ou None. Nunca levanta."""
    try:
        from zeus_b2_regra import ttl_leitura as _ttl_leitura
        _ttl = _ttl_leitura("memoria/fatos.json")
    except Exception:
        _ttl = 300
    _agora = time.time()
    if (_E13_MEMORIA_CACHE.get("fatos") is not None
            and _agora - _E13_MEMORIA_CACHE.get("ts", 0) < _ttl):
        _fatos = _E13_MEMORIA_CACHE["fatos"]
    else:
        try:
            _fatos = b2_baixar("memoria/fatos.json")
        except Exception:
            _fatos = None
        _E13_MEMORIA_CACHE["ts"] = _agora
        _E13_MEMORIA_CACHE["fatos"] = _fatos
    for _fato in (_fatos or []):
        if not isinstance(_fato, dict):
            continue
        _pergunta_fato = str(_fato.get("p") or "")
        if _pergunta_fato and (texto.lower() in _pergunta_fato.lower()
                               or _pergunta_fato.lower() in texto.lower()):
            return "📚 Da minha memória:\n\n%s" % _fato.get("r", "")
    if any(k in texto.lower() for k in ("trade", "alavanc", "grafico", "gráfico", "suporte", "risco", "mercado", "btc", "futuros")):
        if (_E13_MEMORIA_CACHE.get("licoes") is not None
                and _agora - _E13_MEMORIA_CACHE.get("ts", 0) < _ttl):
            _licoes = _E13_MEMORIA_CACHE["licoes"]
        else:
            try:
                _licoes = b2_baixar("memoria/licoes_trades.json")
            except Exception:
                _licoes = None
            _E13_MEMORIA_CACHE["ts"] = _agora
            _E13_MEMORIA_CACHE["licoes"] = _licoes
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


def gerar_resposta(texto, chat_id=None):
    global _FONTES_FALHA_PENDENTE
    # Aviso honesto pendente (a fonte direta falhou antes da LLM):
    # consome aqui — so vale para a resposta da busca, nao para as de
    # estudos/memoria que retornam antes.
    _falha_fonte_pendente = _FONTES_FALHA_PENDENTE
    _FONTES_FALHA_PENDENTE = None
    estudos = buscar_estudos_trade_b2(texto, limite=2, incluir_licoes=False)
    if estudos and any(k in texto.lower() for k in ("estudo", "trade", "alavanc", "grafico", "gráfico", "suporte", "risco")):
        top = estudos[0]
        return f"📘 De estudo_trade/ ({top.get('topico','')}):\n\n{top.get('resumo','')}"

    # REGRA B2 (E-13): sem scan de prefixo — leitura de chaves nomeadas
    # com TTL 300 s (fatos; licoes_trades só se a pergunta for de trade),
    # via b2_baixar (com portão). Zero scan de prefixo memoria/ e zero
    # downloads de chaves sem nome.
    _memoria_nomeada = _bot_memoria_nomeada(texto)
    if _memoria_nomeada:
        return _memoria_nomeada

    contexto, _urls_web = buscar_web(texto, retornar_urls=True, uso="criador")
    # PERSONA OLIMPO — repetição (só leitura: o registo já aconteceu
    # em _assistente_responder_interno antes de cair aqui).
    _nota_rep = _zeus_repeticao_nota(texto)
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
        "Você CONSEGUE ler e buscar arquivos no repositório GitHub Danilo0071/zeus_pwa e abrir páginas da "
        "web e endereços .onion e testar se um site carrega para trazer as informações: nunca diga que não navega em repositórios nem "
        "peça para colar o código na conversa. Você nunca compra nada, nunca faz login e nunca faz transações. "
        "Mudanças no código só acontecem como proposta enviada ao Telegram, e só são aplicadas depois que o "
        "Danilo confirma com CONFIRMAR.\n"
        "Perguntas sobre saldo, trades, resultados, ganhos/perdas e histórico do trader NÃO são respondidas a partir do GitHub: "
        "esses dados vivem no trader e no B2 (memoria/historico_trades.json) e só chegam até você quando já estão no contexto. "
        "Se a pergunta for sobre trades e você não recebeu esses dados no contexto, diga que não consegue ver esses dados no momento "
        "e sugira perguntar 'quantos trades fiz hoje?' ou 'qual meu saldo?' — nunca afirme que procurou no repositório, nunca diga que "
        "não achou arquivo nenhum lá e nunca peça ao Danilo que indique onde estão os dados (arquivo, planilha, CSV ou corretora).\n"
        + _tg_historico_bloco(chat_id)
        + f"Usuário: {texto}\n"
    )
    if estudos:
        resumo_est = "\n".join(f"- {e.get('topico','')}: {e.get('resumo','')[:220]}" for e in estudos)
        prompt += f"\nEstudos salvos em estudo_trade/:\n{resumo_est}\n"
    if contexto:
        prompt += f"Contexto da web e fontes diretas:\n{contexto}\n"

    if _nota_rep:
        prompt += _nota_rep + "\n"
    # Groq PRIMEIRO no chat (teste de velocidade, 2026-12-09):
    # mesma ordem do caminho principal; o trade nao passa aqui
    # (nenhum call site do trade passa `ordem` a chamar_ia).
    resp = chamar_ia(
        prompt, contexto,
        ordem=(chamar_groq, chamar_nvidia, chamar_gemini,
               chamar_ollama_bot))
    if resp and _FONTES_MOD is not None and _urls_web:
        # Caminhos aprendidos: aprende a fonte a partir das URLs da
        # busca (o texto do contexto nao traz URLs; elas vao junto).
        # So aprende tema de moeda/clima com URL boa; o resto nao casa.
        try:
            _FONTES_MOD.aprender(
                texto, contexto + "\n" + "\n".join(_urls_web),
                _tg_fontes_b2_get, _tg_fontes_b2_put)
        except Exception:
            pass

    if resp and _urls_web and _CRIADOR_MOD is not None:
        # Fontes completas para o Criador: as URLs da busca (que hoje
        # so alimentam o aprendizado de fontes) vao para a resposta.
        try:
            resp = _CRIADOR_MOD.formatar_fontes_de_texto_e_urls(resp, _urls_web)
        except Exception:
            pass
    if resp and _falha_fonte_pendente:
        # Honestidade: a fonte salva falhou antes da LLM e a resposta
        # veio da busca — diz isso.
        resp += ("\n\n⚠️ Tentei a fonte salva (%s) primeiro, mas não "
                 "consegui o dado lá — caí para a busca normal."
                 % (_falha_fonte_pendente or "fonte direta"))
    if resp and any(k in texto.lower() for k in ("trade", "alavanc", "grafico", "gráfico", "suporte", "risco", "mercado", "btc", "futuros")):
        ts = int(time.time())
        b2_salvar(
            f"estudo_trade/consulta_{ts}.json",
            {"topico": texto[:120], "resumo": resp[:1500], "criado_em": ts},
        )
    if not resp and _falha_fonte_pendente:
        # A LLM tambem falhou: o aviso honesto nao se perde (correcao
        # O2) — vai junto da mensagem de servidores ocupados, em vez
        # de sumir com a resposta da busca.
        return ("⚠️ Tentei a fonte salva (%s) primeiro, mas não consegui "
                "o dado lá — caí para a busca normal.\n\n"
                "Poxa, meus servidores estão ocupados. Tente novamente em instantes!"
                % (_falha_fonte_pendente or "fonte direta"))
    if resp:
        # Anti-recusa tambem no fallback gerar_resposta (cascata
        # Groq/NVIDIA/Gemini/Ollama): recusa crua nunca sai daqui.
        resp = _assistente_anti_recusa(texto, resp, chat_id)
    return resp or "Poxa, meus servidores estão ocupados. Tente novamente em instantes!"


# ================= CURIOSIDADE — SALVAR/DESCARTAR (gate do Danilo) ===============
# Os candidatos a conhecimento gerados pela rotina diaria (GitHub Actions)
# ficam em memoria/pendentes.json no B2. O bot vivo so decide o destino de
# cada um: SALVAR grava o fato na memoria, DESCARTAR apaga sem salvar.
# Contrato do modulo agentes/zeus_curiosidade.py (stdlib):
#   carregar_pendentes(b2_get) -> lista de candidatos
#   resolver_pendente(b2_get, b2_put, candidato_id) -> candidato (dict) ou None
#       (remove o candidato dos pendentes; None = ID desconhecido)
#   fato_de_candidato(c) -> fato (dict)
#   registrar_fato(b2_get, b2_put, fato) -> "salvo" | "duplicado" | "erro":
#       "salvo" = fato gravado agora; "duplicado" = fato ja estava na
#       memoria; "erro" = nao conseguiu LER a memoria no B2 (B2 fora
#       ou JSON corrompido) ou a gravacao falhou — NUNCA tratar como
#       "ja existe": e erro amigavel ("tente de novo").
#       Por compatibilidade defensiva, aceita tambem o retorno legado
#       True (salvou) / False ou dict com "duplicado" (ja estava).
#   pendentes_para_resumo(pendentes) -> str (ou lista de linhas); vazio se nao ha.
#   teclado_curiosidade(id) -> teclado inline [Salvar] [Descartar] (ou None
#       quando o ID nao cabe em 64 bytes); teclado_pendentes_curiosidade
#       (pendentes) -> uma linha por pendente (resumo da manha).
#   interpretar_callback_curiosidade(data) -> ("SALVAR"/"DESCARTAR", id)
#       ou (None, None); o toque no botao cai em _tg_callback_query, que
#       reutiliza _tg_curiosidade_responder (mesma logica do digitado).
_CURIOSIDADE_RE = re.compile(r"^\s*((?i:salvar|descartar))\s+(AP-[A-Za-z0-9-]+)\s*$")


def _tg_curiosidade_responder(texto, chat_id):
    """Trata SALVAR <id> / DESCARTAR <id> de aprendizados pendentes.

    Devolve a resposta a enviar, ou None quando o comando deve ser ignorado
    silenciosamente (chat nao autorizado, ou texto que nao e um comando de
    curiosidade). Nunca levanta excecao para o loop do Telegram.
    """
    if TG_CHAT_ID and str(chat_id) != TG_CHAT_ID:
        return None  # chat nao autorizado: ignorado silenciosamente
    m = _CURIOSIDADE_RE.match(texto or "")
    if not m:
        return None
    if not ZEUS_CURIOSIDADE_OK:
        return ("❌ O módulo de curiosidade não está disponível agora. "
                "Tente de novo mais tarde.")
    verbo = m.group(1).lower()
    candidato_id = m.group(2)
    try:
        candidato = _CURIOSIDADE_MOD.resolver_pendente(
            b2_get=_assistente_b2_get_estrito, b2_put=_assistente_b2_put,
            candidato_id=candidato_id)
    except _CURIOSIDADE_MOD.ErroLeituraB2:
        # A leitura falhou ("não sei", não "não existe"): o caminho
        # digitado passa pela mesma checagem de saúde do botão, com
        # a mensagem do cofre distinguida — nunca "não encontrei".
        _saude = _tg_b2_pendentes_saude()
        if _saude in ("sem_credenciais", "falha_leitura"):
            return _tg_msg_cofre_pendentes(_saude, candidato_id)
        return ("❌ Não consegui acessar os aprendizados pendentes agora. "
                "Tente de novo mais tarde.")
    except Exception:
        return ("❌ Não consegui acessar os aprendizados pendentes agora. "
                "Tente de novo mais tarde.")
    if candidato is None:
        return "Não encontrei um aprendizado pendente com esse ID."
    if verbo == "descartar":
        return "🗑️ Descartado — não foi salvo na memória."
    # SALVAR: transforma o candidato em fato e registra na memoria.
    try:
        fato = _CURIOSIDADE_MOD.fato_de_candidato(candidato)
        resultado = _CURIOSIDADE_MOD.registrar_fato(
            b2_get=_assistente_b2_get_estrito, b2_put=_assistente_b2_put, fato=fato)
    except Exception:
        return "❌ Não consegui salvar na memória agora. Tente de novo mais tarde."
    tema = ""
    if isinstance(candidato, dict):
        tema = str(candidato.get("tema") or "")
    if not tema and isinstance(fato, dict):
        tema = str(fato.get("tema") or "")
    if not tema:
        tema = candidato_id
    if resultado == "salvo":
        return "✅ Salvo na memória: %s" % tema
    if resultado == "duplicado":
        return "✅ Esse aprendizado já estava na memória: %s" % tema
    if resultado == "erro":
        return ("❌ Não consegui acessar a memória agora para salvar. "
                "Tente de novo mais tarde.")
    # Compatibilidade defensiva com o retorno legado (bool/dict) de
    # versões antigas do módulo: True = salvou, False ou dict com
    # "duplicado" = já estava. Qualquer outro valor é erro.
    if resultado is True:
        return "✅ Salvo na memória: %s" % tema
    if resultado is False or (isinstance(resultado, dict)
                             and (resultado.get("duplicado")
                                  or resultado.get("ja_existe")
                                  or resultado.get("ja_presente"))):
        return "✅ Esse aprendizado já estava na memória: %s" % tema
    return ("❌ Não consegui acessar a memória agora para salvar. "
            "Tente de novo mais tarde.")


def _tg_versao():
    # REGRA B2 (E-27, exceção documentada): a listagem de memoria/ aqui só
    # conta arquivos para uma linha de diagnóstico ("zeus versão"), sob
    # demanda; 1 LIST por comando, Classe C, nenhum download.
    """Diagnostico do processo ao vivo ("zeus versao"): detector,
    safety net de volume e cliente Spotify. Existe porque o log do
    host nao e acessivel: sem ele, uma falha de roteamento ao vivo
    (ex.: "aumenta o volume" caindo na LLM) nao pode ser distinguida
    entre detector fora do ar, processo velho e transcricao errada.
    Nunca expoe segredos: so diz OK/FALHOU. Nunca levanta."""
    _linhas = ["🔧 Zeus (Telegram) — diagnóstico deste processo:"]
    _linhas.append("• Detector de intenções: %s"
                   % ("OK" if ZEUS_INTENCOES_OK else
                      "FALHOU (frases sem 'zeus' vão para a LLM)"))
    # Auto-teste do roteamento de volume com a frase exata do incidente.
    _det_teste = None
    if _INTENCOES_MOD is not None:
        try:
            _det_teste = _INTENCOES_MOD.detectar_intencao("aumenta o volume")
        except Exception:
            _det_teste = None
    _ok_det = (isinstance(_det_teste, dict)
               and _det_teste.get("intencao") == "spotify_volume_mais")
    _vol_teste = _assistente_spotify_volume_nl("aumenta o volume")
    _ok_vol = _vol_teste is not None and _vol_teste[0] == "volume_mais"
    _linhas.append("• Auto-teste 'aumenta o volume': detector %s, safety net %s"
                   % ("OK" if _ok_det else "FALHOU",
                      "OK" if _ok_vol else "FALHOU"))
    try:
        _ok_sp = _tg_spotify_cliente() is not None
    except Exception:
        _ok_sp = False
    _linhas.append("• Spotify (refresh do token): %s"
                   % ("OK" if _ok_sp else "FALHOU"))
    try:
        _up = int(time.time() - _inicio_bot_ts)
        _linhas.append("• Uptime deste processo: %d min" % (_up // 60))
    except Exception:
        pass
    # Saúde do B2 (fix SALVAR, §8.1/§3.4): é o que discrimina ao
    # vivo entre "sem credenciais" e "falha de leitura" — só
    # categorias, nunca valores de segredos.
    try:
        _saude_b2 = _tg_b2_pendentes_saude()
    except Exception:
        _saude_b2 = "falha_leitura"
    try:
        _auth_b2 = b2_authorize() is not None
    except Exception:
        _auth_b2 = False
    try:
        _n_b2_memoria = len(b2_listar("memoria/") or [])
    except Exception:
        _n_b2_memoria = -1
    _linhas.append("• B2: authorize %s, pendentes %s, %s em memoria/"
                   % ("OK" if _auth_b2 else "FALHOU", _saude_b2,
                      ("%d arquivo(s)" % _n_b2_memoria)
                      if _n_b2_memoria >= 0 else "?"))
    return "\n".join(_linhas)


def _tg_backfill(texto_lower, chat_id):
    """Backfill do historico: sem argumento = dry-run (so calcula e relata);
    'aplicar' = executa a semeadura. Roda em thread daemon; responde na hora e
    avisa ao terminar por voz+texto. Nada e escrito no dry-run."""
    if _BACKFILL_MOD is None:
        return "❌ Backfill indisponível (módulo zeus_backfill não carregado)."
    modo = "aplicar" if "aplicar" in (texto_lower or "") else "dry-run"

    def _trabalho():
        try:
            try:
                abertas = _posicoes_abertas()
            except Exception:
                abertas = None
            pos_aberta = None if abertas is None else bool(abertas)
            lote = None
            if _SENTIMENTO_MOD is not None:
                lote = getattr(_SENTIMENTO_MOD, "registrar_resultados_moeda_lote", None)
            ok, msg, _info = _BACKFILL_MOD.aplicar_backfill(
                b2_baixar, b2_salvar, b2_existe=_assistente_b2_existe,
                registrar_lote=lote, posicao_aberta=pos_aberta,
                dry_run=(modo == "dry-run"))
            _tg_responder_com_voz(("✅ " if ok else "❌ ") + msg, chat_id)
        except Exception as e:
            log(f"[Backfill] erro: {e}")
            _tg_responder_com_voz("❌ Backfill falhou: %s" % e, chat_id)

    threading.Thread(target=_trabalho, daemon=True).start()
    return "🔄 Backfill (%s) iniciado em segundo plano; aviso quando terminar." % modo


def _tg_backtest(texto_lower, chat_id):
    """Backtest nas velas passadas: 'backtest' = 90 dias; 'rapido' = 30 dias.
    So le klines publicos e B2; nunca executa ordens. Roda em thread daemon.
    O candidato GATE usa as stats do backfill, recalculadas aqui do historico
    (sem escrever nada); sem historico, o GATE e pulado com nota."""
    if _BACKTEST_MOD is None:
        return "❌ Backtest indisponível (módulo zeus_backtest não carregado)."
    dias = 30 if ("rapido" in (texto_lower or "") or "rápido" in (texto_lower or "")) else 90

    def _trabalho():
        try:
            saldo = _seguro(consultar_saldo)
            saldo_ref = 4680.0
            if saldo and saldo.get("saldo"):
                try:
                    saldo_ref = float(saldo.get("saldo"))
                except (TypeError, ValueError):
                    pass
            fator = _seguro(_fator_risco) or 1.0
            cfg = _seguro(_limiar_config_carregar) or {}
            stats = None
            if _BACKFILL_MOD is not None:
                hist = _seguro(b2_baixar, HIST_B2)
                if isinstance(hist, list) and hist:
                    stats = _seguro(_BACKFILL_MOD.calcular_backfill, hist)
            _resultado, resumo, _info = _BACKTEST_MOD.rodar_backtest(
                dias=dias, b2_baixar=b2_baixar, b2_salvar=b2_salvar,
                saldo_ref=saldo_ref, fator_risco=fator, limiar_config=cfg,
                backfill_stats=stats)
            _tg_responder_com_voz(resumo, chat_id)
        except Exception as e:
            log(f"[Backtest] erro: {e}")
            _tg_responder_com_voz("❌ Backtest falhou: %s" % e, chat_id)

    threading.Thread(target=_trabalho, daemon=True).start()
    return "🔄 Backtest (%d dias) iniciado em segundo plano; aviso quando terminar." % dias


def tratar_update(att):
    global _pausa_manual
    if isinstance(att, dict) and "callback_query" in att:
        _tg_callback_query(att.get("callback_query") or {})
        return
    msg = att.get("message") or att.get("edited_message") or {}
    texto = (msg.get("text") or "").strip()
    chat_id = str(msg.get("chat", {}).get("id", ""))
    data_msg = int(msg.get("date", 0) or 0)

    _voz = msg.get("voice") or {}
    if _voz.get("file_id"):
        # Mensagem de voz: sem texto digitado. O gate de chat autorizado
        # e o filtro de idade sao os mesmos das mensagens de texto; a
        # transcricao vira o texto e cai no pipeline normal abaixo
        # (Spotify, trader, GitHub, assistente...). Falha de download ou
        # de transcricao ja responde dentro de _tg_tratar_voz e devolve
        # None, encerrando aqui sem inventar nada.
        if not chat_id:
            return
        if TG_CHAT_ID and chat_id != TG_CHAT_ID:
            return
        if ZEUS_MODO == "janela" and data_msg and (time.time() - data_msg) > TG_MAX_IDADE:
            return
        texto = _tg_tratar_voz(msg, chat_id)
        if not texto:
            return

    # MIDIA-CHAT: mensagem com foto. Mesmo gate de chat autorizado e
    # filtro de idade das mensagens de texto/voz. _tg_tratar_foto
    # ja responde dentro (edita/anima ou pergunta o que fazer).
    _fotos = msg.get("photo") or []
    _doc_img = msg.get("document") or {}
    if not _fotos and str(_doc_img.get("mime_type") or "").startswith("image/"):
        _fotos = [_doc_img]
    if _fotos:
        if not chat_id:
            return
        if TG_CHAT_ID and chat_id != TG_CHAT_ID:
            return
        if ZEUS_MODO == "janela" and data_msg and (time.time() - data_msg) > TG_MAX_IDADE:
            return
        _tg_tratar_foto(msg, chat_id)
        return

    if not texto or not chat_id:
        return
    if TG_CHAT_ID and chat_id != TG_CHAT_ID:
        return
    if ZEUS_MODO == "janela" and data_msg and (time.time() - data_msg) > TG_MAX_IDADE:
        return

    # MIDIA-CHAT: foto pendente (mandada sem legenda) + mensagem com
    # intencao de edicao/video: a mensagem vira a instrucao da foto.
    # Sem intencao (ex.: "qual meu saldo?"), o fluxo normal segue e
    # a foto continua pendente ate o TTL (10 min).
    _pend_foto = _FOTO_PENDENTE.get(str(chat_id))
    if _pend_foto and (time.time() - float(_pend_foto.get("ts") or 0)
                       > _FOTO_PENDENTE_TTL_SEG):
        _FOTO_PENDENTE.pop(str(chat_id), None)
        _pend_foto = None
    if _pend_foto:
        _int_foto = _foto_intencao(texto)
        if _int_foto is not None:
            _bytes_foto = _pend_foto.get("bytes")
            _tg_foto_executar(_bytes_foto, texto, chat_id)
            return
    elif _pedido_edicao_foto(texto):
        # Pedido de edicao sem foto: pede a foto aqui, deterministico.
        # Nunca cai na LLM (recusa "assistente de texto" / app externo).
        _tg_responder_com_voz(
            "📷 Manda a foto aqui que eu edito ela pra você — pode "
            "mandar com a legenda do pedido (ex.: “troca o fundo "
            "para uma praia”) ou mandar a foto e depois o pedido.",
            chat_id)
        return

    # Resposta a pergunta de faixa pendente ("1", "a primeira",
    # "toca a 2"): toca a faixa escolhida. Devolve None sem pendente
    # (fluxo normal segue). Antes do "sim"/"não" (numeros nao colidem
    # com sim/nao) e antes do pedido duplo de Spotify.
    _resp_pend_sp = _tg_spotify_pendente_responder(texto, chat_id)
    if _resp_pend_sp is not None:
        _tg_responder_com_voz(_resp_pend_sp, chat_id)
        return

    texto_lower = texto.lower()
    _resp_agente = _agente_equipe_status_responder(texto)
    if _resp_agente is not None:
        _tg_responder_com_voz(_resp_agente, chat_id)
        return
    _resp_tarefa = _agente_equipe_tarefa_responder(texto)
    if _resp_tarefa is not None:
        _tg_responder_com_voz(_resp_tarefa, chat_id)
        return
    _resp_falar = _agente_equipe_falar_responder(texto)
    if _resp_falar is not None:
        _tg_responder_com_voz(_resp_falar, chat_id)
        return
    _resp_auto = _autonomia_total_responder(texto)
    if _resp_auto is not None:
        _tg_responder_com_voz(_resp_auto, chat_id)
        return
    if _CONF_HONESTO_MOD is not None and _CONF_HONESTO_MOD.interpretar_decisao(texto) is not None:
        # "sim"/"não" decide a ÚNICA proposta pendente; sem pendente (ou
        # com várias, ou sem orquestrador) devolve None e a mensagem segue
        # o fluxo normal (assistente/conversa).
        _resp_sn = _tg_agentes_sim_nao(texto_lower, chat_id)
        if _resp_sn is not None:
            _tg_responder_com_voz(_resp_sn, chat_id)
            return
        # "confirmar/cancelar" explicito sem proposta pendente NAO cai
        # na LLM (foi dai que saiu branch/PR/docker inventado): resposta
        # honesta deterministica. "sim/nao" segue conversa normal.
        if texto_lower.strip(" .!") in ("confirmar", "confirmo", "cancelar", "cancela"):
            _tg_responder_com_voz(
                "Não há proposta pendente pra confirmar/cancelar agora, "
                "Danilo — nada foi criado nem aplicado. Se era uma ideia "
                "nova, me diz o que você quer que eu preparo a proposta; "
                "sem proposta pendente nada é aplicado; com token GitHub eu construo e só mergeio com seu CONFIRMAR.", chat_id)
            return
    # Pedido duplo de Spotify ("toca X e aumenta o volume"): duas
    # acoes numa so mensagem (ver _tg_spotify_duplo). So dispara quando
    # TODAS as partes sao comandos de Spotify; senao o fluxo normal
    # trata a frase sem mudar nada.
    _resp_duplo = _tg_spotify_duplo(texto)
    if _resp_duplo is not None:
        resp = _resp_duplo
    elif texto_lower == "status trade":
        s = consultar_saldo()
        resp = (
            f"💰 Saldo: {s['saldo']:.2f} | 📈 PnL: {s['pnl']:.2f}"
            if s
            else "❌ Erro ao acessar Binance Demo."
        )
    elif texto_lower in ("zeus versao", "zeus versão", "versao", "versão"):
        # Diagnostico ao vivo do processo (detector, safety net de
        # volume, Spotify): ver _tg_versao. "zeus versao simples" nao
        # casa aqui (comparacao exata) e segue para o assistente.
        resp = _tg_versao()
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
    elif texto_lower in ("regras", "aprendizado", "regras aprendidas"):
        resp = _seguro(_texto_regras) or "Sem regras no momento."
    elif texto_lower in ("vetos", "vetos llm", "auditoria llm"):
        resp = _seguro(_texto_vetos) or "Sem vetos no momento."
    elif texto_lower in ("saldo", "saldo trade", "meu saldo"):
        resp = _tg_trader_comando("saldo")
    elif texto_lower in ("posicoes", "posições", "posicoes abertas", "posições abertas"):
        resp = _tg_trader_comando("posicoes")
    elif texto_lower in ("trades", "trades hoje", "ultimos trades", "últimos trades", "meus trades"):
        resp = _tg_trader_comando("trades")
    elif texto_lower in ("por que nao entrou", "por que não entrou", "por que nao entra", "por que não entra",
                         "por que nao entrou hoje", "por que não entrou hoje"):
        resp = _tg_trader_comando("motivos")
    elif texto_lower in ("resumo trader", "resumo do trader"):
        resp = _tg_trader_comando("resumo")
    elif texto_lower == "pausar trade":
        _pausa_manual = True
        resp = "⏸️ Novas entradas pausadas. Posições abertas continuam sob stop/alvo. Envie 'retomar trade' para voltar."
    elif texto_lower == "retomar trade":
        _pausa_manual = False
        salvar_estado(pausa_ate=0, perdas_seguidas=0)
        resp = "▶️ Entradas retomadas."
    elif texto_lower in ("/trader on", "trader on", "ligue o trader", "ligar o trader",
                         "ligue o trade", "ligar trader"):
        # Antes nao existia handler: "/trader on" caia no LLM, que respondia
        # "Trader ativado" sem mudar estado nenhum. Agora vira a chave de verdade.
        _pausa_manual = False
        salvar_estado(pausa_ate=0, perdas_seguidas=0)
        resp = "▶️ Trader ligado. Entradas retomadas."
    elif texto_lower in ("/trader off", "trader off", "desligue o trader", "desligar o trader",
                         "desligue o trade", "desligar trader"):
        _pausa_manual = True
        resp = "⏸️ Trader desligado. Novas entradas pausadas. Envie '/trader on' para voltar."
    elif texto_lower in ("backfill", "zeus backfill", "backfill aplicar", "zeus backfill aplicar"):
        resp = _seguro(_tg_backfill, texto_lower, chat_id) or "Backfill indisponível no momento."
    elif texto_lower in ("backtest", "zeus backtest", "backtest rapido", "backtest rápido", "zeus backtest rapido"):
        resp = _seguro(_tg_backtest, texto_lower, chat_id) or "Backtest indisponível no momento."
    elif re.match(r"(?i)^(confirmar|cancelar)\s+\S+\s*$", texto_lower):
        resp = _tg_agentes_confirmacao(texto, chat_id)
    elif _CURIOSIDADE_RE.match(texto):
        resp = _tg_curiosidade_responder(texto, chat_id)
        if resp is None:
            return  # chat nao autorizado: ignorado silenciosamente
    elif re.match(r"(?i)^zeus[,:]?\s+missao\s+.+$", texto):
        resp = _tg_missao(texto, chat_id)
        if resp is None:
            return  # modulo indisponivel ou chat nao autorizado: silencio
    elif re.match(r"(?i)^zeus[,:]?\s+(toca|tocar|toque|playlist|pausa|pausar|continua|continuar|retoma|pula|pular|proxima|próxima|volta|voltar|anterior|volume|aumenta|diminui|abaixa|baixa|sobe|subir|reduz|o que ta tocando|o que tá tocando|o que esta tocando|o que está tocando|que musica ta tocando|tocando agora)\b", texto):
        # Spotify pelo Telegram: mesmo gate de chat autorizado dos outros
        # comandos (tratar_update ja descartou outros chats acima). Sem
        # gate CONFIRMAR: reproducao e comando direto e reversivel.
        resp = _tg_spotify(texto, chat_id)
        if resp is None:
            return  # nao e um comando de Spotify: silencio
    else:
        # ZEUS ASSISTENTE (aditivo): só o que não casou com nenhuma branch
        # acima chega aqui. None = o assistente não tratou -> fallback
        # original (gerar_resposta), sem mudar o comportamento do trader.
        resp = _assistente_responder(texto, chat_id)
        if resp is None:
            resp = gerar_resposta(texto, chat_id)
        # HISTÓRICO DO CHAT (correção 2026-12-11): regista o turno
        # visível (pergunta + resposta) para o próximo turno lembrar
        # o que foi dito — incluindo listas que o bot mesmo propôs.
        # Só regista quando houve resposta; turnos de comandos
        # (trader/Spotify/missão) não passam por aqui.
        if resp:
            _tg_historico_registrar_turno(chat_id, texto, resp)
        # NOTAS AUTÔNOMAS (2026-12-11): o Zeus guarda sozinho o que
        # vale guardar (ideia, tarefa, fato) — sem palavra mágica.
        # Efeito colateral após a resposta; nunca bloqueia o reply
        # nem levanta. Cobre voz transcrita (mesmo ramo).
        _assistente_nota_auto_guardar(texto)

    _tg_responder_com_voz(resp, chat_id)


def _b2_ler_somente(chave):
    """Leitura so-B2 p/ reconciliacao/cura: (estado, dados) com estado
    "ok" | "ausente" | "erro" ("sem_credenciais" vira "erro"; fatia
    esgotada nem tenta o B2). Nunca levanta."""
    try:
        try:
            from zeus_b2_regra import orcamento_degradado as _orc_deg
            if _orc_deg("bot"):
                return "erro", None
        except Exception:
            pass
        _est, _dados = _seguro(_b2_tentar_b2, chave) or ("erro", None)
        if _est == "sem_credenciais":
            return "erro", None
        return _est, _dados
    except Exception:
        return "erro", None


def _r2_manutencao_fundo():
    """R2-ESPELHO: manutenção em thread de fundo (B2 da correção).

    Roda na partida e a cada 6h, até o processo morrer (daemon):
    1. backfill B2->R2 (uma vez; o marcador impede repetir — sem
       marcador, tenta de novo a cada volta, ex. B2 em 403);
    2. cura do B2: chaves escritas só no R2 (B2 fora) copiadas de
       volta para o B2 (com fusao por frescor — LEQUE-R2).
    3. reconciliacao do leque (LEQUE-R2): estudos_mercado.json
       fundido por frescor entre R2 e B2; o lado defasado e curado.
    Best-effort: nunca levanta, nunca segura o ciclo do trade nem o
    loop do Telegram. O sono é longo (6h) — o custo é 1 listagem +
    1 HEAD por chave candidata por volta, quando o backfill ainda
    não marcou. ``b2_baixar`` como adaptador do backfill é correto:
    quando o R2 não tem a chave, ele cai para o B2 e devolve o
    conteúdo do B2 (é o que o backfill precisa copiar).
    """
    import time as _tempo
    while True:
        try:
            from zeus_r2_espelho import backfill as _r2_backfill
            _res = _r2_backfill(b2_listar, b2_baixar, log_fn=log)
            log("[R2] manutenção: backfill %s (copiadas=%d, já=%d, "
                "falhas=%d, puladas=%d, total=%d)"
                % (_res.get("status"), _res.get("copiadas", 0),
                   _res.get("ja_existiam", 0), _res.get("falhas", 0),
                   _res.get("puladas", 0), _res.get("total", 0)))
        except Exception as _e:
            log("[R2] manutenção: backfill falhou (segue só B2): %s" % _e)
        try:
            from zeus_r2_espelho import curar_b2_pendente as _r2_curar
            _res = _r2_curar(b2_salvar, log_fn=log, limite=None,
                             ler_b2=_b2_ler_somente)
            if _res.get("curadas") or _res.get("dispensadas"):
                log("[R2] manutenção: cura do B2: %s" % (_res,))
        except Exception as _e:
            log("[R2] manutenção: cura do B2 falhou: %s" % _e)
        try:
            # LEQUE-R2 (2b): reconcilia o leque entre R2 e B2 por
            # frescor (1x por volta, 6h): o lado defasado e curado
            # com a copia fundida; nunca apaga nem sobrescreve dado fresco.
            from zeus_r2_espelho import reconciliar_chave as _r2_reconciliar
            _res = _r2_reconciliar("memoria/estudos_mercado.json",
                                   _b2_ler_somente, b2_salvar, log_fn=log)
            if _res.get("acao") not in ("iguais", "sem_dados"):
                log("[R2] manutenção: reconciliar estudos: %s" % (_res,))
        except Exception as _e:
            log("[R2] manutenção: reconciliar estudos falhou: %s" % _e)
        _tempo.sleep(6 * 3600)


def main():
    if not TG_TOKEN:
        log("Erro: TELEGRAM_BOT_TOKEN não configurado.")
        return

    log(resumo_provedores())
    # Linha de boot obrigatoria: se o detector nao carregou, isso tem
    # que aparecer no log do host na primeira linha do boot (antes, a
    # variavel existia e nunca era usada/logada em lugar nenhum).
    log(f"[Assistente] ZEUS_INTENCOES_OK={ZEUS_INTENCOES_OK} "
        f"({'detector de intencoes em linguagem natural ativo' if ZEUS_INTENCOES_OK else 'FALHOU — frases sem o prefixo zeus vao para a LLM'})")
    log(f"[RotinaForte] ZEUS_ROTINA_FORTE_OK={ZEUS_ROTINA_FORTE_OK} "
        f"(lembretes, notícias no briefing, resumo da noite às "
        f"{ZEUS_RESUMO_NOITE_HORA} e pesquisa profunda)")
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
        f"stop {STOP_MIN_PCT}-{STOP_MAX_PCT}% | RR {ALVO_RR} | limiar dinâmico 1-4 (piso env SCORE_MIN={SCORE_MIN}) | cooldown {COOLDOWN_ORDEM_SEG}s"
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

    # Modo continuo (polling): derruba um webhook pendurado UMA vez na
    # partida (espelho do modo janela), para o webhook nao roubar os
    # updates do polling.
    try:
        requests.get(f"https://api.telegram.org/bot{TG_TOKEN}/deleteWebhook",
                     timeout=(4, 8))
    except Exception:
        pass

    carregar_estado()
    threading.Thread(target=rotina_estudo, daemon=True).start()
    time.sleep(3)
    threading.Thread(target=rotina_trade, daemon=True).start()
    time.sleep(2)
    threading.Thread(target=rotina_relatorio_horario, daemon=True).start()
    threading.Thread(target=rotina_meta_lote, daemon=True).start()
    threading.Thread(target=rotina_vigia_varredura, daemon=True).start()
    # R2-ESPELHO (B2 da correção): backfill B2->R2 + cura do B2 em
    # thread de fundo (daemon; 1x na partida e a cada 6h). Nunca
    # segura o ciclo do trade nem o loop do Telegram.
    threading.Thread(target=_r2_manutencao_fundo, daemon=True,
                     name="r2-manutencao").start()
    if _AGENTE_EQUIPE_MOD is not None and ZEUS_AGENTE_EQUIPE_ATIVO:
        threading.Thread(target=_agente_equipe_loop, daemon=True,
                         name="agente-equipe").start()
    if _PAINEL_SNAP_MOD is not None and ZEUS_PAINEL_SNAPSHOT_ATIVO:
        threading.Thread(target=_painel_snapshot_loop, daemon=True,
                         name="painel-snapshot").start()

    # Gatilho persistencia (PR #246): handler sem chamador = codigo morto.
    try:
        from zeus_gatilho_runtime import instalar_gatilho as _instalar_gatilho_licao
        tick_licao = _instalar_gatilho_licao(b2_baixar, b2_salvar, b2_listar, reportar=lambda _prova: _GH_CLIENTE_MOD.ClienteGitHub().comentar_equipe("**Zeus:** L=(persistencia→handler_sem_chamador→gatilho_runtime→prova) " + str(_prova)))
    except Exception as _e_licao:
        log(f"[Persistencia] gatilho FALHOU ao instalar: {_e_licao!r}"); tick_licao = lambda: None
    # Avaliacao Neuralese forcada no codigo (Danilo 18:39):
    # buscar LC origem -> registrar nova -> reler, prova na issue.
    try:
        from zeus_neuralese_forcar import instalar_tick_neuralese
        tick_neuralese = instalar_tick_neuralese(b2_baixar, b2_salvar, b2_listar, reportar=lambda _txt: _GH_CLIENTE_MOD.ClienteGitHub().comentar_equipe(_txt))
    except Exception as _e_neu:
        log(f"[Neuralese] avaliacao FALHOU ao instalar: {_e_neu!r}"); tick_neuralese = lambda: None
    try:
        from zeus_trade_runtime import tick_anomalia, registrar_nao_execucao, margem_segura, saida_r
    except Exception as _e_tr:
        log(f"[TradeRuntime] FALHOU importar: {_e_tr!r}")
    offset = None
    # 409s seguidos: outro processo esta lendo com o mesmo token. Um
    # 200 zera (prova que este processo voltou a ler).
    _conflitos_409 = 0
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
                _conflitos_409 += 1
                log(f"ERRO 409 ({_conflitos_409}/5): outro leitor ativo no mesmo token; aguardando 10s...")
                if _conflitos_409 >= 5:
                    # Antes o loop esperava 10s para sempre e o processo
                    # velho segurava o token indefinidamente enquanto o
                    # novo fingia saude. Encerra: o deployment mostra a
                    # falha em vez de esconde-la.
                    log("ERRO 409 x5: outro processo segura o token ha ~50s; ENCERRANDO este processo.")
                    sys.exit(1)
                time.sleep(10)
                continue
            if r.status_code != 200:
                time.sleep(3)
                continue
            _conflitos_409 = 0

            for att in r.json().get("result", []):
                offset = att["update_id"] + 1
                tratar_update(att)

            # ZEUS ASSISTENTE (aditivo): checagem barata de horário, 1x por
            # iteração; não abre/fecha ordens — só lê a hora, alimenta o
            # analista com cruzamentos (AL1) e, no máximo, envia o resumo
            # das 07:30 / alerta do Ahmia.
            _assistente_tick_agendador()
            tick_licao()  # 1x/processo se ZEUS_REGISTRAR_LICAO=1; senao None
            tick_neuralese()  # 1x/processo se ZEUS_NEURALESE_FORCAR=1; senao None

        except Exception as e:
            log(f"Erro no loop do Telegram: {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
