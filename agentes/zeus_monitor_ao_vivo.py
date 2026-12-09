"""Monitor Ao Vivo (P7) da agencia de trade Zeus — FASES A + B.

Observa o mercado ao vivo nos 4 pares do trader (BTC/ETH/SOL/BNB),
registra por transacao o que o grafico mostrava na entrada e na saida,
estuda padroes e swings continuamente e salva tudo no B2 — sem nunca
vetar, aprovar, abrir, fechar ou alterar nenhuma ordem, parametro ou
limite de risco. Quem decide continua sendo a cadeia P1–P6 + o Danilo.

Desenho: ``~/workspace/zeus-trader-vantagem-direcional/MONITOR_AO_VIVO.md``
(verificado; correcao R1 aplicada). Base do repo: main 98dcdf91.
FASE B construida sobre main 66f0b04b (merge da #88), branch proprio.

Correcao D1/D2 (pre-segunda-implantacao, PR #80): OI em USDT via
markPrice do ``premiumIndex`` (a resposta real de ``openInterest``
NAO traz markPrice); ``book_imbalance_entrada`` = None na Fase A
(nao ha fonte honesta para o livro no momento da entrada).

FASE A (este modulo, sem tocar no trader):
- poll de 5 min em ``memoria/historico_trades.json`` (B2) para detectar
  fechamentos; contexto de entrada reconstruido do snapshot mais
  proximo (erro maximo ±30 min) e contexto de saida reconstruido
  (erro maximo ±5 min — na Fase A NAO existe "contexto de saida ao
  vivo"; ver D3 da correcao do desenho).
- snapshot 1x/hora por simbolo + evento de swing sob deteccao.
- ``movimento_pos_saida_15m_pct`` preenchido 15 min apos o fechamento.
- tudo em ``memoria/estudos_mercado.json`` (chave nova, sem colisao
  com as 12 chaves existentes), teto 10 MB, retencao 180 dias
  (estudos de trade) / 30 dias (snapshots) / 365 dias (agregados).
- validacao nos MESMOS limiares do sistema PR #44 (n >= 12;
  media <= -0,20 + acerto <= 40% + t <= -1,0 -> ``refutado``;
  espelho -> ``validado``). ``validado``/``refutado`` NAO mudam o
  trader: viram evidencia no relatorio diario e insumo para P2/P3/P4.
- relatorio 24h em ``gerar_relatorio_24h`` (08:18 -03, junto ao
  monitor diario do trader, chat principal, pt-BR, <= 20 linhas max
  (Fase A ~15 + Fase B ~5);
  1 linha se nada novo; 1 linha se o monitor estiver fora do ar).
  O relatorio e SO LEITURA: nao executa, nao aprova, nao aplica nada.

FASE B (posicao aberta ao vivo, ``memoria/posicoes_abertas.json``):
- tick rapido de 20 s (``TICK_FASE_B_SEG``): le ``memoria/estado_trade.json``
  (o estado do trader no B2) e detecta aberturas/fechamentos; a cada tick
  amostra mark price, PnL% ao vivo, degrau, stop movel, funding e spread
  da posicao aberta. O ``ciclo()`` de 5 min da Fase A continua identico,
  rodando a cada 15 ticks.
- posicao aberta <=> ``entrada_ts`` presente E ``entrada_ts >=
  ultima_ordem_ts`` (na entrada os dois sao gravados juntos, entrada_ts
  depois; no fechamento so ``ultima_ordem_ts`` avanca — o fechamento NAO
  apaga ``entrada_*``; verificado no bot, ``fechar_posicao`` /
  ``_conciliar_saida_exchange``). Ausencia de ``entrada_*`` NAO significa
  fechado: o fechamento tambem e cruzado com o historico (mesmo simbolo
  + entrada_ts).
- PnL ao vivo SO em % (``pnl_usdt`` sempre None): a quantidade NAO existe
  no B2 — o USDT real so chega no fechamento, via ``liquido`` do historico.
- BE armado <=> ``stop_liquido_atual > 0`` E ``ultimo_degrau_armado == 0``
  (o unico caminho que deixa o stop positivo com degrau 0 e a trava; o
  VALOR da trava e lido do proprio estado, nunca hardcodado). Parcial de
  50% detectada por ``parcial_50_feita`` / ``parcial_fator``.
- ao fechar, o resumo (MFE/MAE, tempo por degrau, tempo ate o BE, motivo,
  liquido quando o historico ja trouxe) vai para ``acompanhamentos`` em
  ``estudos_mercado.json`` (retencao 180 dias) e a posicao sai do vivo.
A secao ``[MONITOR]`` vive, na Fase A, SO no B2 e no relatorio diario —
nao entra no log de decisao nem no relatorio por trade do trader (ver
D2 da correcao).

Fonte de dados — Binance PUBLICA (sem chave, sem assinatura):
os simbolos ``BINANCE:*`` do TradingView usam dados da Binance, a
venue onde o trader opera. O TradingView NAO tem API publica gratuita
de dados em tempo real; ele fica so como widget de grafico no app
(Fase C, separada). Nenhum endpoint aqui usa a chave da Binance.

Roteamento WebSocket (obrigatorio; R1 corrigido contra a fonte
primaria da Binance, "Important WebSocket Change Notice", 27/11/2026):
- ``/market``: ``kline_1m``, ``markPrice@1s``, ``aggTrade``.
- ``/public``: ``bookTicker``, ``depth20``.
- Conexao sem rota so recebe ``/public`` — ``kline_1m``/``markPrice``/
  ``aggTrade`` ficariam silenciosamente sem dados. O caminho sem rota
  (``/stream``) e legado e sera desativado em 23/04/2026: nunca usar.
- Uma conexao WS dura no maximo 24h: reconexao automatica (antes de
  23h) com backoff. Sem fallback de espelho para futuros
  (``data-api.binance.vision`` serve so spot: ``/fapi/v1/*`` -> 404);
  se ``fapi.binance.com`` falhar, registra a indisponibilidade e
  retoma no proximo ciclo — sem inventar dados.

Deployment (checagem no bot-hosting.net, 08/12/2026 10:34, so leitura):
segundo PROCESSO dentro do mesmo deployment NAO e suportado (um
deployment = um programa, um unico arquivo de entrada e comando).
Segunda IMPLANTACAO e a via prevista: o plano Starter+ permite 4
deployments, so 1 em uso, 3 vagas livres. A Fase B roda NO MESMO processo
da Fase A (o tick de 20 s vive dentro de ``MonitorAoVivo.rodar()``);
quando a segunda implantacao for criada, ela roda A+B juntas.
WebSocket de saida nao esta
na lista de bloqueios do host (SMTP 25/465/587, SSH 22, faixas
privadas, BitTorrent, tuneis) — mas nao ha afirmacao explicita de que
e permitido, so a regra geral de conexao livre a internet. A Fase A
(poll de 5 min) NAO depende disso. Entry point: ``monitor_ao_vivo.py``
na raiz do repo (processo separado; comunicacao com o trader so via B2).

Seguranca / honestidade (mesmo padrao dos modulos de agentes):
- B2 por injecao de dependencias (``b2_get``/``b2_existe``/``b2_put``).
  B2 ilegivel NUNCA vira "ausente" e NUNCA sobrescreve nada: leitura
  com erro -> ciclo pula a escrita e tenta de novo depois.
- Sem dado, sem invencao: campo sem fonte vira ``None`` (e o
  relatorio diz "sem dados"), nunca zero ou chute.
- Este modulo nao importa o bot nem o app, nao chama Telegram, nao
  le segredo nenhum (os unicos identificadores sao as chaves B2 e as
  URLs publicas da Binance) e nao escreve em nenhuma outra chave B2.

Robustez contra quedas (correcao pos-#89): excecao dentro de um
tick/ciclo e logada com traceback e o loop continua; so
KeyboardInterrupt/parada explicita encerram o processo. O entry
point (``monitor_ao_vivo.py``) reinicia o loop com backoff quando
``rodar()`` morre e grava o traceback em
``memoria/monitor_erro.json`` (chave so de diagnostico, escrita pelo
entry point via callback — este modulo nunca escreve nela direto).
"""

import json
import math
import re
import threading
import time
import traceback
import unicodedata
from datetime import datetime, timedelta, timezone

try:
    import requests
except Exception:  # pragma: no cover - ambiente sem requests nao roda o loop
    requests = None

BRASILIA = timezone(timedelta(hours=-3))

# ---------------------------------------------------------------------------
# Constantes do desenho (MONITOR_AO_VIVO.md §2–§4, §9 M1–M6)
# ---------------------------------------------------------------------------

CHAVE_ESTUDOS = "memoria/estudos_mercado.json"
CHAVE_HISTORICO = "memoria/historico_trades.json"
VERSAO_ESQUEMA = 1

PARES = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT")
NOMES_PARES = {"BTCUSDT": "BTC", "ETHUSDT": "ETH", "SOLUSDT": "SOL", "BNBUSDT": "BNB"}

POLL_SEG = 300                    # poll de historico_trades.json a cada 5 min
SNAPSHOT_MIN = 60                 # snapshot 1x/hora por simbolo
TETO_BYTES = 10 * 1024 * 1024     # teto do arquivo estudos_mercado.json
RETENCAO_ESTUDOS_DIAS = 180       # estudos por trade
RETENCAO_SNAPSHOTS_DIAS = 30      # snapshots detalhados
RETENCAO_AGREGADOS_DIAS = 365     # agregados diarios
JANELA_ENTRADA_SEG = 1800         # snapshot mais proximo da entrada (±30 min)
JANELA_SAIDA_SEG = 300            # contexto de saida reconstruido (±5 min)
MOVIMENTO_POS_SAIDA_MIN = 15      # preencher 15 min apos o fechamento
MONITOR_PARADO_MIN = 120          # sem snapshots ha > 2h -> "sem dados"

# Limiares do catalogo de padroes (§3.4) — definicoes operacionais exatas.
LIMIAR_SWING_PCT = 0.30           # S1: movimento >= 0,30% em <= 15 min
LIMIAR_SWING_MIN = 15
LIMIAR_RSI_EXTREMO_ALTO = 75      # S5
LIMIAR_RSI_EXTREMO_BAIXO = 25     # S5
LIMIAR_REVERSAO_RSI_PCT = 0.20    # S5: reversao >= 0,20% em 30 min
LIMIAR_SPIKE_VOL = 1.5            # S6: vol_ratio >= 1,5
LIMIAR_FUNDING_EXTREMO_PCT = 0.05  # S7: funding >= +0,05% ou <= -0,05%
LIMIAR_SPREAD_ALARGANDO_PCT = 0.06  # S8: spread > 0,06% (2x o teto de entrada)
LIMIAR_LIDERANCA_PCT = 0.20       # S9: par se moveu >= 0,20% antes dos outros
CRUZ_LATERAL_MIN = 4              # lateral = >= 4 cruz. da EMA200 em 24h
BE_ARMADO_USD = 0.60              # S2: trade armou BE em +0,60 (gatilho do trader)
BE_CALIBRAGEM_USD = 1.20          # C-B: gatilho 1,20 do BE da calibragem

# Validacao — MESMOS limiares do sistema PR #44 (bot_telegram_loop.py
# REGRA_MIN_N / REGRA_MEDIA_MAX / REGRA_WINRATE_MAX / REGRA_T_MAX e espelho).
VALID_MIN_N = 12
VALID_MEDIA_MAX = -0.20
VALID_WINRATE_MAX = 0.40
VALID_T_MAX = -1.0
VALID_MEDIA_MIN = 0.20
VALID_WINRATE_MIN = 0.60
VALID_T_MIN = 1.0
VALID_MAX_HIPOTESES = 20

# Binance publica (sem chave). Peso: 2.400/min/IP (futuros USD-M);
# o monitor usa < 1% mesmo so com REST (ver §1.2 do desenho).
BINANCE_REST = "https://fapi.binance.com"
BINANCE_WS_MARKET = "wss://fstream.binance.com/market"
BINANCE_WS_PUBLIC = "wss://fstream.binance.com/public"
WS_MAX_HORAS = 23                 # reconectar antes do limite de 24h
WS_BACKOFF_SEG = (1, 2, 5, 10, 30)

# Streams por rota (R1 — nao inverter: bookTicker e /public, aggTrade e /market).
WS_STREAMS_MARKET = ("kline_1m", "markPrice@1s", "aggTrade")
WS_STREAMS_PUBLIC = ("bookTicker", "depth20")

MOTIVOS_REVERSAO_POS_BE = ("BREAKEVEN_STOP", "STEP_TRAILING_TP")

# --- FASE B: posicao aberta ao vivo (posicoes_abertas.json) ---
CHAVE_ESTADO = "memoria/estado_trade.json"
CHAVE_VIVO = "memoria/posicoes_abertas.json"
SIMBOLO_ANCORA = "BTCUSDT"   # chaves simples no estado sao do BTC (_k do bot)
TICK_FASE_B_SEG = 20          # tick rapido da Fase B (min. 10)
TICK_FASE_B_MIN_SEG = 10
AMOSTRAS_MAX = 360            # ring buffer por posicao (~2 h a 20 s)

# --- F1: health-check do cerebro (auto-heal) ---
CHAVE_PROPOSTAS = "memoria/propostas.json"
GITHUB_REPO = "Danilo0071/zeus_pwa"
SAUDE_CEREBRO_INTERVALO_SEG = 3600   # health-check no maximo 1x/hora
SAUDE_CEREBRO_ERROS_HORA = 3         # >= 3 erros de loop/hora = falha
SAUDE_CEREBRO_JANELA_ROLLBACK_SEG = 4 * 3600  # janela do avaliar_rollback
VERSAO_ESTAVEL_INTERVALO_SEG = 6 * 3600  # re-registrar versao estavel no max. 1x/6h
VERSAO_ESTAVEL_IDADE_MIN_SEG = 1800  # HEAD precisa ter >= 30 min (merge sem restart nao vira "estavel")
MODULOS_CEREBRO = {
    # modulo (chave de saude) -> (chave B2, campo no JSON, tipo do campo,
    # arquivo no repo). ATENCAO: "modulos" em cerebro_versoes.json e um
    # DICT (modulo -> {sha}), nao lista — checar com o tipo errado
    # marcaria o estado saudavel como falha para sempre.
    "cerebro_skills": ("memoria/cerebro_skills.json", "skills", list,
                       "agentes/zeus_cerebro_skills.py"),
    "cerebro_catalogo": ("memoria/cerebro_catalogo.json", "ferramentas", list,
                         "agentes/zeus_cerebro_catalogo.py"),
    "cerebro_falhas": ("memoria/cerebro_falhas.json", "falhas", list,
                       "agentes/zeus_cerebro_cura.py"),
    "cerebro_versoes": ("memoria/cerebro_versoes.json", "modulos", dict,
                        "agentes/zeus_cerebro_cura.py"),
}
TETO_VIVO_BYTES = 100 * 1024  # teto de posicoes_abertas.json
SAVE_VIVO_SEG = 60            # escrita no B2 no max. 1x/60 s (+ imediata em eventos)
WS_MARK_FRESCO_SEG = 5        # markPrice WS vale se chegou ha < 5 s
FUNDING_CACHE_SEG = 900       # funding muda a cada 8 h: cache de 15 min
ALAVANCAGEM_PADRAO = 2        # ZEUS_LEVERAGE padrao do bot; rotulo de pnl_margem_pct
TOL_ENTRADA_HIST_SEG = 60     # casa historico com estado pela entrada_ts
SEM_AMOSTRA_MIN = 5           # posicao aberta sem amostra com preco ha > 5 min
MAX_EVENTOS_POSICAO = 64      # eventos guardados por posicao no arquivo vivo


# ---------------------------------------------------------------------------
# Utilidades de tempo / texto / numero
# ---------------------------------------------------------------------------

def _para_dt(agora):
    """Aceita datetime, epoch ou None -> datetime ciente (Brasilia)."""
    if agora is None:
        return datetime.now(BRASILIA)
    if isinstance(agora, datetime):
        return agora if agora.tzinfo is not None else agora.replace(tzinfo=BRASILIA)
    if isinstance(agora, (int, float)):
        return datetime.fromtimestamp(agora, tz=BRASILIA)
    raise TypeError("agora deve ser datetime, epoch ou None")


def _para_ts(agora):
    return _para_dt(agora).timestamp()


def _para_epoch(valor):
    """Epoch (float) a partir de epoch, ISO com offset ou None -> None."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        try:
            return datetime.fromisoformat(valor).timestamp()
        except Exception:
            return None
    return None


def _iso(ts_epoch):
    """Epoch -> ISO com offset -03:00 (formato do §4.2). None -> None."""
    if ts_epoch is None:
        return None
    return datetime.fromtimestamp(float(ts_epoch), tz=BRASILIA).isoformat()


def _fmt_num(valor, casas=2):
    """Numero em pt-BR: 0,63 / -0,03 / 1.234,56. None -> '-'.
    (ASCII '-' para nao depender de encoding; a virgula e o pt-BR.)"""
    if valor is None:
        return "-"
    try:
        v = float(valor)
    except Exception:
        return "-"
    texto = f"{v:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_usdt(valor, casas=2):
    if valor is None:
        return "-"
    sinal = "+" if float(valor) >= 0 else ""
    return f"{sinal}{_fmt_num(valor, casas)} USDT"


def _sem_acento(texto):
    texto = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# Indicadores — MESMAS formulas do trader (bot_telegram_loop.py:
# _ema, _rsi, _atr_pct, _ema200_e_cruzamentos). Copiadas aqui para o
# modulo ser autonomo (processo separado; nao importa o bot).
# ---------------------------------------------------------------------------

def _ema(valores, n):
    k = 2.0 / (n + 1.0)
    e = valores[0]
    for v in valores[1:]:
        e = v * k + e * (1.0 - k)
    return e


def _ema_serie(valores, n):
    """Serie completa da EMA (para detectar cruzamento entre candles)."""
    k = 2.0 / (n + 1.0)
    e = valores[0]
    serie = [e]
    for v in valores[1:]:
        e = v * k + e * (1.0 - k)
        serie.append(e)
    return serie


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
    """candles: lista de (open, high, low, close, volume). Em %."""
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i][1], candles[i][2], candles[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n or candles[-1][3] <= 0:
        return None
    return (sum(trs[-n:]) / n) / candles[-1][3] * 100.0


def _ema200_e_cruzamentos(c1h, janela=24):
    """(EMA200 de 1h, nº de vezes que o preco cruzou a EMA200 nas
    ultimas `janela` horas). (None, 0) sem historico."""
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


def regime_de(preco, ema200_1h, cruz_ema200_24h):
    """acima_ema200 / abaixo_ema200 / lateral (>= 4 cruz./24h)."""
    if preco is None or ema200_1h is None:
        return None
    if (cruz_ema200_24h or 0) >= CRUZ_LATERAL_MIN:
        return "lateral"
    return "acima_ema200" if preco > ema200_1h else "abaixo_ema200"


def _t_stat(valores):
    """t = media / (desvio-padrao amostral / sqrt(n)). 0,0 sem amostra.
    Variancia zero com media != 0: todos os valores sao iguais — a
    evidencia e conclusiva (t infinito com o sinal da media)."""
    n = len(valores)
    if n < 2:
        return 0.0
    media = sum(valores) / n
    var = sum((v - media) ** 2 for v in valores) / (n - 1)
    desvio = math.sqrt(var)
    if desvio == 0:
        if media > 0:
            return math.inf
        if media < 0:
            return -math.inf
        return 0.0
    return media / (desvio / math.sqrt(n))


# ---------------------------------------------------------------------------
# Binance publica (REST, sem chave) — http_get injetavel para testes.
# Endpoints e pesos: ver §1.2 do desenho. Sem fallback de espelho para
# futuros (data-api.binance.vision so serve spot: /fapi/v1/* -> 404);
# falha -> None (registra indisponibilidade, retoma no proximo ciclo).
# ---------------------------------------------------------------------------

def _http_get_padrao(url, params=None, timeout=(4, 7)):
    if requests is None:
        return None
    try:
        r = requests.get(url, params=params, timeout=timeout)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except Exception:
        return None


def buscar_klines(http_get, simbolo, intervalo, limite=100):
    """Candles FECHADOS: lista de (open, high, low, close, volume).
    Descarta o ultimo, ainda em formacao (mesmo padrao do trader)."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/klines",
                     {"symbol": simbolo, "interval": intervalo, "limit": limite})
    if not isinstance(dados, list) or not dados:
        return None
    try:
        return [(float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                for k in dados[:-1]]
    except Exception:
        return None


def buscar_klines_com_ts(http_get, simbolo, intervalo, limite=100):
    """Como buscar_klines, mas com (open_ts_ms, close, volume) — para
    swings e para o movimento pos-saida (precisa do tempo do candle)."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/klines",
                     {"symbol": simbolo, "interval": intervalo, "limit": limite})
    if not isinstance(dados, list) or not dados:
        return None
    try:
        return [(int(k[0]), float(k[4]), float(k[5])) for k in dados[:-1]]
    except Exception:
        return None


def buscar_premium_index(http_get, simbolo):
    """(funding_pct_em_%, proximo_funding_ts_epoch|None, mark_price|None).
    O premiumIndex real traz ``markPrice`` — e ele que converte o OI
    de unidades-base para USDT (ver D1 em buscar_open_interest)."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/premiumIndex", {"symbol": simbolo})
    if not isinstance(dados, dict):
        return None, None, None
    try:
        funding = float(dados.get("lastFundingRate", 0.0) or 0.0) * 100.0
    except Exception:
        funding = None
    proximo = dados.get("nextFundingTime")
    try:
        proximo = int(proximo) / 1000.0 if proximo is not None else None
    except Exception:
        proximo = None
    try:
        mark_price = float(dados.get("markPrice"))
    except Exception:
        mark_price = None
    return funding, proximo, mark_price


def buscar_book_ticker(http_get, simbolo):
    """(spread_pct, bid, ask). spread = (ask-bid)/mid * 100."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/ticker/bookTicker", {"symbol": simbolo})
    if not isinstance(dados, dict):
        return None, None, None
    try:
        bid = float(dados["bidPrice"])
        ask = float(dados["askPrice"])
    except Exception:
        return None, None, None
    if bid <= 0 or ask <= bid:
        return None, bid, ask
    mid = (bid + ask) / 2.0
    return (ask - bid) / mid * 100.0, bid, ask


def buscar_depth_imbalance(http_get, simbolo, limite=20):
    """(bid-ask)/(bid+ask) no top `limite` do livro, -1 a +1. None sem dado.
    Fase A NAO o chama (D2): sem ring buffer de depth, nao ha leitura
    honesta do livro no momento da entrada — fica para a Fase B."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/depth",
                     {"symbol": simbolo, "limit": limite})
    if not isinstance(dados, dict):
        return None
    try:
        soma_bid = sum(float(p) * float(q) for p, q in dados.get("bids", []))
        soma_ask = sum(float(p) * float(q) for p, q in dados.get("asks", []))
    except Exception:
        return None
    total = soma_bid + soma_ask
    if total <= 0:
        return None
    return (soma_bid - soma_ask) / total


def buscar_open_interest(http_get, simbolo, mark_price=None):
    """Open interest em USDT = openInterest [unidades-base] * markPrice.
    A resposta real de GET /fapi/v1/openInterest NAO traz markPrice
    (so ``openInterest``/``symbol``/``time``) — o markPrice vem do
    premiumIndex (D1). Sem markPrice, devolve None: nunca o valor cru
    em unidades-base rotulado como USDT. Quando ``mark_price`` nao e
    passado, busca o premiumIndex aqui (1 chamada REST, peso 1)."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/openInterest", {"symbol": simbolo})
    if not isinstance(dados, dict):
        return None
    try:
        oi_base = float(dados["openInterest"])
    except Exception:
        return None
    mp = mark_price
    if mp is None:
        _funding, _prox, mp = buscar_premium_index(http_get, simbolo)
    try:
        mp = float(mp)
    except Exception:
        return None
    if mp <= 0:
        return None
    return oi_base * mp


# ---------------------------------------------------------------------------
# Snapshot horario por simbolo (§3.2) — campos EXATOS do §4.2 (0 extras).
# ---------------------------------------------------------------------------

def montar_snapshot(http_get, simbolo, agora=None, estado_ws=None):
    """Monta 1 snapshot a partir de klines 15m/1h + premiumIndex +
    openInterest + bookTicker + depth. Sem dado, o campo fica None —
    nunca inventado. `estado_ws` (opcional) traz spread/mark price
    frescos do WebSocket quando disponiveis (< 60 s)."""
    agora_dt = _para_dt(agora)
    k15 = buscar_klines(http_get, simbolo, "15m", 100)
    k1h = buscar_klines(http_get, simbolo, "1h", 260)
    if not k15 or not k1h or len(k15) < 30 or len(k1h) < 30:
        return None
    c15 = [c[3] for c in k15]
    c1h_full = [c[3] for c in k1h]
    c1h = c1h_full[-100:]
    ema9_15, ema21_15 = _ema(c15, 9), _ema(c15, 21)
    ema9_1h, ema21_1h = _ema(c1h, 9), _ema(c1h, 21)
    ema200_1h, cruz = _ema200_e_cruzamentos(c1h_full)
    rsi = _rsi(c15, 14)
    atr = _atr_pct(k15, 14)
    vols = [c[4] for c in k15]
    vol_ratio = None
    if len(vols) >= 22:
        media_vol = sum(vols[-22:-2]) / 20.0
        if media_vol > 0:
            vol_ratio = (sum(vols[-2:]) / 2.0) / media_vol
    funding, _prox, mark_price = buscar_premium_index(http_get, simbolo)
    oi = buscar_open_interest(http_get, simbolo, mark_price=mark_price)
    spread, _bid, _ask = buscar_book_ticker(http_get, simbolo)
    if estado_ws is not None:
        fresco = estado_ws.get("spread_fresco", False)
        if fresco and estado_ws.get("spread_pct") is not None:
            spread = estado_ws["spread_pct"]
    preco = c15[-1]
    snap = {
        "ts": agora_dt.isoformat(),
        "simbolo": simbolo,
        "preco": round(preco, 4) if preco else preco,
        "ema9_15m": round(ema9_15, 4),
        "ema21_15m": round(ema21_15, 4),
        "ema9_1h": round(ema9_1h, 4),
        "ema21_1h": round(ema21_1h, 4),
        "ema200_1h": round(ema200_1h, 4) if ema200_1h is not None else None,
        "rsi_15m": round(rsi, 1) if rsi is not None else None,
        "atr_15m_pct": round(atr, 3) if atr is not None else None,
        "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "funding_pct": round(funding, 4) if funding is not None else None,
        "oi_usdt": int(oi) if oi is not None else None,
        "spread_pct": round(spread, 4) if spread is not None else None,
        "regime": regime_de(preco, ema200_1h, cruz),
        "cruz_ema200_24h": cruz,
    }
    return snap


def snapshot_mais_proximo(snapshots, simbolo, ts_epoch, janela_seg=JANELA_ENTRADA_SEG):
    """Snapshot do simbolo mais proximo de ts_epoch dentro da janela.
    None quando nao ha nenhum (o estudo registra None, sem inventar)."""
    melhor, melhor_dist = None, None
    for s in snapshots or []:
        if not isinstance(s, dict):
            continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
        if s.get("simbolo") != simbolo:
            continue
        ts = _para_epoch(s.get("ts"))
        if ts is None:
            continue
        dist = abs(ts - ts_epoch)
        if dist <= janela_seg and (melhor_dist is None or dist < melhor_dist):
            melhor, melhor_dist = s, dist
    return melhor


# ---------------------------------------------------------------------------
# Swings (S1) e padroes (catalogo §3.4)
# ---------------------------------------------------------------------------

def detectar_swings_em_serie(serie, simbolo):
    """serie: lista de (ts_epoch, close) ordenada, 1 ponto/min.
    Devolve swings: movimento >= 0,30% em <= 15 min. Cada swing e
    (inicio, fim, direcao, amplitude_pct). Sem sobreposicao: apos um
    swing, a janela recomeça do fim dele."""
    swings = []
    i = 0
    n = len(serie)
    while i < n:
        ts0, preco0 = serie[i]
        if preco0 <= 0:
            i += 1
            continue
        j = i + 1
        achou = None
        while j < n and serie[j][0] - ts0 <= LIMIAR_SWING_MIN * 60:
            variacao = (serie[j][1] / preco0 - 1.0) * 100.0
            if abs(variacao) >= LIMIAR_SWING_PCT:
                achou = (serie[j][0], "alta" if variacao > 0 else "baixa",
                         round(abs(variacao), 3))
                break
            j += 1
        if achou:
            swings.append({
                "ts_inicio": _iso(ts0),
                "ts_fim": _iso(achou[0]),
                "simbolo": simbolo,
                "direcao": achou[1],
                "amplitude_pct": achou[2],
                "duracao_min": max(1, int(round((achou[0] - ts0) / 60.0))),
            })
            # recomeça do fim do swing (sem sobrepor o mesmo movimento)
            i = j + 1 if j < n else n
        else:
            i += 1
    return swings


def classificar_padrao(snapshot, swing_recente=None, ema9_15m_ant=None,
                       ema21_15m_ant=None, ema9_1h_ant=None, ema21_1h_ant=None):
    """Classifica o padrao dominante do catalogo §3.4 a partir de UM
    snapshot (+ swing recente, opcional). Ordem de prioridade: o
    primeiro que bate, vence. 'nenhum' quando nada bate. Sem dado
    para um criterio, ele e pulado (nunca inventado)."""
    if not snapshot:
        return "nenhum"
    rsi = snapshot.get("rsi_15m")
    vol = snapshot.get("vol_ratio")
    funding = snapshot.get("funding_pct")
    spread = snapshot.get("spread_pct")
    # S5: RSI extremo + reversao — aqui, so o extremo (a reversao de
    # >= 0,20% em 30 min e confirmada pelo swing, quando houver).
    if rsi is not None and (rsi >= LIMIAR_RSI_EXTREMO_ALTO
                            or rsi <= LIMIAR_RSI_EXTREMO_BAIXO):
        return "rsi_extremo"
    # S6: spike de volume.
    if vol is not None and vol >= LIMIAR_SPIKE_VOL:
        return "spike_volume"
    # S7: funding extremo (os dois lados; o veto do trader so olha um).
    if funding is not None and abs(funding) >= LIMIAR_FUNDING_EXTREMO_PCT:
        return "funding_extremo"
    # S8: spread alargando (2x o teto de entrada).
    if spread is not None and spread > LIMIAR_SPREAD_ALARGANDO_PCT:
        return "spread_alargando"
    # S4: cruzamento EMA9/EMA21 (15m, depois 1h).
    def _cruzou(ema9, ema21, ema9_ant, ema21_ant):
        if None in (ema9, ema21, ema9_ant, ema21_ant):
            return False
        return (ema9 - ema21) * (ema9_ant - ema21_ant) < 0
    if _cruzou(snapshot.get("ema9_15m"), snapshot.get("ema21_15m"),
               ema9_15m_ant, ema21_15m_ant):
        return "cruzamento_ema9_21_15m"
    if _cruzou(snapshot.get("ema9_1h"), snapshot.get("ema21_1h"),
               ema9_1h_ant, ema21_1h_ant):
        return "cruzamento_ema9_21_1h"
    # S1: swing em curso (sem outro padrao mais especifico; a direcao
    # e a amplitude vivem no campo swing_entrada/swing_saida).
    if swing_recente:
        return "swing"
    return "nenhum"


def padrao_saida_de(motivo_saida, snapshot_saida=None, **kwargs):
    """Padrao da saida. S2 (reversao pos-BE): o trade armou BE e voltou
    — motivo BREAKEVEN_STOP ou STEP_TRAILING_TP (a trava armada e o
    preco voltou ate ela; ver memoria: saidas pela trava passam a ser
    rotuladas STEP_TRAILING_TP). Nos demais casos, classifica o
    snapshot da saida com o mesmo catalogo."""
    if motivo_saida in MOTIVOS_REVERSAO_POS_BE:
        return "reversao_pos_be"
    return classificar_padrao(snapshot_saida, **kwargs)


# ---------------------------------------------------------------------------
# Registro por trade (§3.1) — campos EXATOS do §4.2 (0 extras).
# ---------------------------------------------------------------------------

def montar_estudo_trade(trade, snap_entrada=None, snap_saida=None,
                        swing_entrada=None, swing_saida=None,
                        book_imbalance_entrada=None, movimento_pos_saida=None):
    """Monta 1 estudo de trade a partir do registro do historico
    (``historico_trades.json``) + snapshots. Campo sem fonte -> None.
    ``movimento_pos_saida`` (em %) chega depois (15 min apos a saida)
    e e preenchido por ``preencher_movimento_pos_saida``."""
    entrada_ts = _para_epoch(trade.get("entrada_ts"))
    saida_ts = _para_epoch(trade.get("saida_ts"))
    duracao = None
    if entrada_ts is not None and saida_ts is not None:
        duracao = int(round((saida_ts - entrada_ts) / 60.0))
    entrada_preco = trade.get("entrada_preco")
    saida_preco = trade.get("saida_preco")
    motivo = trade.get("motivo_saida")
    preco_entrada = snap_entrada.get("preco") if snap_entrada else None
    ema200 = snap_entrada.get("ema200_1h") if snap_entrada else None
    dist_ema200 = None
    if preco_entrada and ema200:
        dist_ema200 = round((preco_entrada / ema200 - 1.0) * 100.0, 2)
    estudo = {
        "trade_id": trade.get("id"),
        "simbolo": trade.get("simbolo"),
        "lado": trade.get("lado"),
        "entrada_ts": _iso(entrada_ts),
        "saida_ts": _iso(saida_ts),
        "duracao_min": duracao,
        "entrada_preco": entrada_preco,
        "saida_preco": saida_preco,
        "motivo_saida": motivo,
        "liquido": trade.get("liquido"),
        "pico_pnl": trade.get("pico_pnl"),
        "piso": trade.get("piso"),
        "score": trade.get("score"),
        "comp": trade.get("comp"),
        "vol_ratio": trade.get("vol_ratio"),
        "atr": trade.get("atr"),
        "rsi": trade.get("rsi"),
        "regime_entrada": snap_entrada.get("regime") if snap_entrada else None,
        "ema200_1h_dist_pct": dist_ema200,
        "cruz_ema200_24h": snap_entrada.get("cruz_ema200_24h") if snap_entrada else None,
        "padrao_entrada": classificar_padrao(snap_entrada, swing_entrada),
        "swing_entrada": swing_entrada,
        "spread_pct_entrada": snap_entrada.get("spread_pct") if snap_entrada else None,
        "spread_pct_saida": snap_saida.get("spread_pct") if snap_saida else None,
        "funding_pct_entrada": snap_entrada.get("funding_pct") if snap_entrada else None,
        "funding_pct_saida": snap_saida.get("funding_pct") if snap_saida else None,
        "oi_entrada": snap_entrada.get("oi_usdt") if snap_entrada else None,
        "oi_saida": snap_saida.get("oi_usdt") if snap_saida else None,
        "book_imbalance_entrada": book_imbalance_entrada,
        "regime_saida": snap_saida.get("regime") if snap_saida else None,
        "padrao_saida": padrao_saida_de(motivo, snap_saida),
        "swing_saida": swing_saida,
        "movimento_pos_saida_15m_pct": movimento_pos_saida,
        "status": "observacao",
        "notas": _nota_estudo(trade, snap_entrada, snap_saida),
    }
    return estudo


def _nota_estudo(trade, snap_entrada, snap_saida):
    """1 frase, no maximo — sem falacao. Honesta sobre o que faltou."""
    motivo = trade.get("motivo_saida")
    if motivo in MOTIVOS_REVERSAO_POS_BE:
        base = "Armou BE e voltou; saida pela trava."
    elif motivo:
        base = "Saida por %s." % motivo
    else:
        base = "Saida sem motivo registrado."
    if not snap_entrada and not snap_saida:
        base += " Sem snapshot proximo (contexto de mercado indisponivel)."
    elif not snap_entrada:
        base += " Sem snapshot proximo da entrada."
    elif not snap_saida:
        base += " Contexto de saida reconstruido no poll."
    return base


def tamanho_bytes(obj, compacto=False):
    """Tamanho JSON do registro (para o relatorio e o teto de 10 MB).
    compacto=True: separadores minimos; False: separadores padrao."""
    if compacto:
        return len(json.dumps(obj, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8"))
    return len(json.dumps(obj, ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------------------
# B2 — chave nova memoria/estudos_mercado.json (§4.2). B2 por injecao
# (b2_get/b2_existe/b2_put), fail-closed como zeus_alertas_preco:
# B2 ilegivel NUNCA vira "ausente" e NUNCA sobrescreve nada.
# ---------------------------------------------------------------------------

def novo_estudos_vazio(agora=None):
    return {
        "versao": VERSAO_ESQUEMA,
        "atualizado_ts": _para_dt(agora).isoformat(),
        "estudos_trade": [],
        "snapshots": [],
        "swings": [],
        "validacoes": [],
        "agregados_diarios": [],
        "acompanhamentos": [],
    }


def carregar_estudos(b2_get, b2_existe=None):
    """Devolve (dados, erro). erro=True -> NAO usar os dados e NAO
    salvar nada por cima (o ciclo pula a escrita). Chave ausente
    (b2_existe False ou get None + existe False) -> arquivo vazio
    novo, erro=False (caso normal da primeira execucao)."""
    try:
        bruto = b2_get(CHAVE_ESTUDOS)
    except FileNotFoundError:
        return novo_estudos_vazio(), False
    except Exception:
        return None, True
    if bruto is None:
        if b2_existe is not None:
            try:
                if not b2_existe(CHAVE_ESTUDOS):
                    return novo_estudos_vazio(), False
            except Exception:
                return None, True
        # Sem b2_existe nao da para distinguir ausente de erro:
        # fail-closed — trata como erro, nao sobrescreve.
        return None, True
    if isinstance(bruto, dict):
        dados = bruto
    elif isinstance(bruto, (str, bytes)):
        try:
            dados = json.loads(bruto)
        except Exception:
            return None, True
    else:
        return None, True
    if not isinstance(dados, dict) or "estudos_trade" not in dados:
        return None, True
    for chave in ("snapshots", "swings", "validacoes", "agregados_diarios",
                "acompanhamentos"):
        dados.setdefault(chave, [])
    dados.setdefault("versao", VERSAO_ESQUEMA)
    return dados, False


def salvar_estudos(b2_put, dados, agora=None):
    """Escreve o arquivo inteiro (o B2 nao tem update parcial).
    Devolve True quando o put aceitou. Nunca chamado com erro de
    leitura pendente (ver carregar_estudos)."""
    dados = dict(dados)
    dados["atualizado_ts"] = _para_dt(agora).isoformat()
    try:
        return bool(b2_put(CHAVE_ESTUDOS, dados))
    except Exception:
        return False


def detectar_fechamentos(historico, ids_ja_registrados):
    """Trades fechados em `historico` (lista do historico_trades.json)
    cujo id ainda nao tem estudo. Ordem cronologica (saida_ts)."""
    conhecidos = set(ids_ja_registrados or [])
    novos = []
    for t in historico or []:
        if not isinstance(t, dict):
            continue
        tid = t.get("id")
        if tid is None or tid in conhecidos:
            continue
        if _para_epoch(t.get("saida_ts")) is None:
            continue  # sem saida registrada: nao e trade fechado
        novos.append(t)
    novos.sort(key=lambda t: _para_epoch(t.get("saida_ts")) or 0)
    return novos


def preencher_movimento_pos_saida(http_get, estudo, agora=None):
    """Preco 15 min apos a saida vs preco de saida (em %). So quando
    ja passaram os 15 min; antes disso devolve None (fica pendente).
    Fonte: klines 1m (close do candle que cobre saida+15min)."""
    saida_ts = _para_epoch(estudo.get("saida_ts"))
    saida_preco = estudo.get("saida_preco")
    if saida_ts is None or not saida_preco:
        return None
    agora_ts = _para_ts(agora)
    alvo = saida_ts + MOVIMENTO_POS_SAIDA_MIN * 60
    if agora_ts < alvo:
        return None
    serie = buscar_klines_com_ts(http_get, estudo.get("simbolo"), "1m", 30)
    if not serie:
        return None
    for ts_ms, close, _vol in serie:
        ts = ts_ms / 1000.0
        # candle de 1m que cobre o instante alvo: open <= alvo < open+60
        if ts <= alvo < ts + 60:
            return round((close / saida_preco - 1.0) * 100.0, 3)
    # fallback: o close mais proximo do alvo (ate 5 min de erro)
    melhor = min(serie, key=lambda p: abs(p[0] / 1000.0 - alvo))
    if abs(melhor[0] / 1000.0 - alvo) <= 300:
        return round((melhor[1] / saida_preco - 1.0) * 100.0, 3)
    return None


# ---------------------------------------------------------------------------
# Validacao (§4.4) — mesmos limiares do PR #44. Agrupa os estudos por
# hipotese; com n >= 12 calcula media, win rate e t; muda o status.
# `validado`/`refutado` NAO mudam o trader — viram evidencia.
# ---------------------------------------------------------------------------

def _grupos_hipoteses(estudos):
    """(chave, hipotese_txt, [liquidos]) por grupo observado."""
    grupos = {}

    def _add(chave, texto, liquido):
        if liquido is None:
            return
        try:
            valor = float(liquido)
        except Exception:
            return  # liquido nao-numerico no B2: ignora, nao derruba o ciclo
        g = grupos.setdefault(chave, {"hipotese": texto, "valores": []})
        g["valores"].append(valor)

    for e in estudos:
        if not isinstance(e, dict):
            continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
        liq = e.get("liquido")
        regime = e.get("regime_entrada")
        if regime in ("abaixo_ema200", "acima_ema200"):
            _add(("regime", regime),
                 "trades com regime de entrada %s" % regime.replace("_", " "),
                 liq)
        padrao = e.get("padrao_entrada")
        if padrao and padrao != "nenhum":
            _add(("padrao_entrada", padrao),
                 "trades com padrao de entrada %s" % padrao, liq)
        vol = e.get("vol_ratio")
        try:
            vol_num = float(vol) if vol is not None else None
        except Exception:
            vol_num = None
        if vol_num is not None and 0.85 <= vol_num < 1.0:
            _add(("vol_ratio", "0,85-1,0"),
                 "trades com vol_ratio 0,85-1,0", liq)
        if e.get("padrao_saida") == "reversao_pos_be":
            _add(("saida", "reversao_pos_be"),
                 "trades com reversao pos-BE na saida", liq)
    return grupos


def atualizar_validacoes(dados, agora=None):
    """Recalcula `validacoes[]` a partir de `estudos_trade`.
    Mantem o historico de hipoteses ja registradas (o status so muda
    com n >= 12 e os limiares do PR #44). Devolve a lista nova."""
    grupos = _grupos_hipoteses(dados.get("estudos_trade", []))
    anteriores = {v.get("hipotese"): v for v in dados.get("validacoes", [])
                  if isinstance(v, dict) and v.get("hipotese")}
    agora_iso = _para_dt(agora).isoformat()
    novas = []
    for _chave, g in sorted(grupos.items()):
        valores = g["valores"]
        n = len(valores)
        media = sum(valores) / n if n else 0.0
        win = sum(1 for v in valores if v > 0) / n if n else 0.0
        t = _t_stat(valores)
        anterior = anteriores.get(g["hipotese"], {})
        status = anterior.get("status", "observacao")
        if n >= VALID_MIN_N:
            if (media <= VALID_MEDIA_MAX and win <= VALID_WINRATE_MAX
                    and t <= VALID_T_MAX):
                status = "refutado"
            elif (media >= VALID_MEDIA_MIN and win >= VALID_WINRATE_MIN
                    and t >= VALID_T_MIN):
                status = "validado"
            else:
                status = "observacao"
        novas.append({
            "hipotese": g["hipotese"],
            "n": n,
            "media_liquido": round(media, 4),
            "win_rate": round(win, 2),
            "status": status,
            "atualizado_ts": agora_iso,
        })
    novas.sort(key=lambda v: (-v["n"], v["hipotese"]))
    return novas[:VALID_MAX_HIPOTESES]


# ---------------------------------------------------------------------------
# Compactacao / retencao (§3.5): teto 10 MB; snapshots > 30 dias viram
# agregado diario; estudos > 180 dias vao para arquivo mensal.
# Devolve (dados_compactados, arquivos_mensais) onde arquivos_mensais e
# {nome_arquivo: conteudo} para o loop gravar via b2_put.
# ---------------------------------------------------------------------------

def compactar(dados, agora=None):
    """Aplica retencao + teto. Nunca apaga estudo de trade sem
    arquivar: o que sai do arquivo principal vai para o arquivo
    mensal correspondente (o loop grava esses arquivos)."""
    agora_ts = _para_ts(agora)
    dados = dict(dados)
    estudos = list(dados.get("estudos_trade", []))
    snaps = list(dados.get("snapshots", []))
    agregados = list(dados.get("agregados_diarios", []))
    arquivos = {}

    # 1) Estudos > 180 dias -> arquivo mensal memoria/estudos_mercado_arquivo_AAAA-MM.json
    limite_estudos = agora_ts - RETENCAO_ESTUDOS_DIAS * 86400
    manter, arquivar = [], []
    for e in estudos:
        if not isinstance(e, dict):
            manter.append(e)  # corrompido: preserva, nao derruba a compactacao
            continue
        ts = _para_epoch(e.get("saida_ts"))
        if ts is not None and ts < limite_estudos:
            arquivar.append(e)
        else:
            manter.append(e)
    for e in arquivar:
        ts = _para_epoch(e.get("saida_ts"))
        mes = datetime.fromtimestamp(ts, tz=BRASILIA).strftime("%Y-%m")
        nome = "memoria/estudos_mercado_arquivo_%s.json" % mes
        arquivos.setdefault(nome, {"versao": VERSAO_ESQUEMA,
                                   "mes": mes, "estudos_trade": []})
        arquivos[nome]["estudos_trade"].append(e)
    estudos = manter

    # 1b) Acompanhamentos (Fase B) > 180 dias -> mesmo arquivo mensal
    # (chave "acompanhamentos" no arquivo do mes; retencao igual a de
    # estudos_trade).
    limite_acomp = agora_ts - RETENCAO_ESTUDOS_DIAS * 86400
    manter_ac, arquivar_ac = [], []
    for a in dados.get("acompanhamentos", []):
        if not isinstance(a, dict):
            manter_ac.append(a)  # corrompido: preserva, nao derruba a compactacao
            continue
        ts = _para_epoch(a.get("saida_ts"))
        if ts is not None and ts < limite_acomp:
            arquivar_ac.append(a)
        else:
            manter_ac.append(a)
    for a in arquivar_ac:
        ts = _para_epoch(a.get("saida_ts"))
        mes = datetime.fromtimestamp(ts, tz=BRASILIA).strftime("%Y-%m")
        nome = "memoria/estudos_mercado_arquivo_%s.json" % mes
        arquivos.setdefault(nome, {"versao": VERSAO_ESQUEMA,
                                   "mes": mes, "estudos_trade": []})
        arquivos[nome].setdefault("acompanhamentos", []).append(a)
    dados["acompanhamentos"] = manter_ac

    # 2) Snapshots > 30 dias -> agregado diario (1 linha/simbolo/dia)
    limite_snaps = agora_ts - RETENCAO_SNAPSHOTS_DIAS * 86400
    manter_snaps, velhos = [], []
    for s in snaps:
        if not isinstance(s, dict):
            manter_snaps.append(s)  # corrompido: preserva, nao derruba a compactacao
            continue
        ts = _para_epoch(s.get("ts"))
        if ts is not None and ts < limite_snaps:
            velhos.append(s)
        else:
            manter_snaps.append(s)
    por_dia = {}
    for s in velhos:
        dia = datetime.fromtimestamp(_para_epoch(s.get("ts")),
                                     tz=BRASILIA).strftime("%Y-%m-%d")
        chave = (dia, s.get("simbolo"))
        g = por_dia.setdefault(chave, {"dia": dia, "simbolo": s.get("simbolo"),
                                       "precos": [], "regimes": {},
                                       "fundings": [], "n_swings": 0})
        if s.get("preco") is not None:
            g["precos"].append(s["preco"])
        if s.get("regime"):
            g["regimes"][s["regime"]] = g["regimes"].get(s["regime"], 0) + 1
        if s.get("funding_pct") is not None:
            g["fundings"].append(s["funding_pct"])
    for s in dados.get("swings", []):
        if not isinstance(s, dict):
            continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
        ts = _para_epoch(s.get("ts_fim"))
        if ts is None or ts >= limite_snaps:
            continue
        dia = datetime.fromtimestamp(ts, tz=BRASILIA).strftime("%Y-%m-%d")
        g = por_dia.get((dia, s.get("simbolo")))
        if g is not None:
            g["n_swings"] += 1
    for (dia, simbolo), g in sorted(por_dia.items()):
        if any(isinstance(a, dict) and a.get("dia") == dia
               and a.get("simbolo") == simbolo
               for a in agregados):
            continue
        regime_dom = None
        if g["regimes"]:
            regime_dom = max(g["regimes"].items(), key=lambda kv: kv[1])[0]
        agregados.append({
            "dia": dia,
            "simbolo": simbolo,
            "preco_fechamento": g["precos"][-1] if g["precos"] else None,
            "regime_dominante": regime_dom,
            "n_swings": g["n_swings"],
            "funding_medio": (round(sum(g["fundings"]) / len(g["fundings"]), 4)
                              if g["fundings"] else None),
        })
    snaps = manter_snaps

    # 3) Agregados > 365 dias saem (o agregado anual cabe em ~0,44 MB).
    limite_agreg = agora_ts - RETENCAO_AGREGADOS_DIAS * 86400

    def _ts_dia(a):
        dia = a.get("dia") or ""
        return _para_epoch(dia + "T00:00:00-03:00") if dia else None

    agregados = [a for a in agregados
                 if _ts_dia(a) is None or _ts_dia(a) >= limite_agreg]

    dados["estudos_trade"] = estudos
    dados["snapshots"] = snaps
    dados["agregados_diarios"] = sorted(
        agregados, key=lambda a: (a.get("dia", ""), a.get("simbolo", "")))

    # 4) Teto de 10 MB: se ainda estourar, arquiva os meses mais
    # antigos de estudos de trade ate caber; em ultimo caso, descarta
    # os snapshots mais antigos (o dado de trade nunca e descartado
    # sem arquivar).
    while tamanho_bytes(dados) > TETO_BYTES and dados["estudos_trade"]:
        mais_antigo = min(
            (_para_epoch(e.get("saida_ts")) or agora_ts)
            for e in dados["estudos_trade"])
        mes = datetime.fromtimestamp(mais_antigo, tz=BRASILIA).strftime("%Y-%m")
        tirar = [e for e in dados["estudos_trade"]
                 if datetime.fromtimestamp(
                     _para_epoch(e.get("saida_ts")) or agora_ts,
                     tz=BRASILIA).strftime("%Y-%m") == mes]
        nome = "memoria/estudos_mercado_arquivo_%s.json" % mes
        arquivos.setdefault(nome, {"versao": VERSAO_ESQUEMA,
                                   "mes": mes, "estudos_trade": []})
        arquivos[nome]["estudos_trade"].extend(tirar)
        ids_tirar = {id(e) for e in tirar}
        dados["estudos_trade"] = [e for e in dados["estudos_trade"]
                                  if id(e) not in ids_tirar]
    # 4b) Teto de 10 MB: se ainda estourar, arquiva os meses mais
    # antigos de acompanhamentos (mesma regra dos estudos de trade).
    while tamanho_bytes(dados) > TETO_BYTES and dados.get("acompanhamentos"):
        mais_antigo = min(
            (_para_epoch(a.get("saida_ts")) or agora_ts)
            for a in dados["acompanhamentos"])
        mes = datetime.fromtimestamp(mais_antigo, tz=BRASILIA).strftime("%Y-%m")
        tirar = [a for a in dados["acompanhamentos"]
                 if datetime.fromtimestamp(
                     _para_epoch(a.get("saida_ts")) or agora_ts,
                     tz=BRASILIA).strftime("%Y-%m") == mes]
        nome = "memoria/estudos_mercado_arquivo_%s.json" % mes
        arquivos.setdefault(nome, {"versao": VERSAO_ESQUEMA,
                                   "mes": mes, "estudos_trade": []})
        arquivos[nome].setdefault("acompanhamentos", []).extend(tirar)
        ids_tirar = {id(a) for a in tirar}
        dados["acompanhamentos"] = [a for a in dados["acompanhamentos"]
                                    if id(a) not in ids_tirar]
    while tamanho_bytes(dados) > TETO_BYTES and len(dados["snapshots"]) > 24:
        dados["snapshots"] = dados["snapshots"][24:]
    return dados, arquivos


# ---------------------------------------------------------------------------
# Relatorio diario 24h (§8) — 08:18 -03, junto ao monitor do trader,
# chat principal, pt-BR, ~15 linhas max. SO LEITURA. Quem escreve o
# relatorio e a leitura diaria (Muse, a partir do B2); esta funcao so
# formata o texto a partir de `estudos_mercado.json`.
# ---------------------------------------------------------------------------

def gerar_relatorio_24h(dados, agora=None, vivo=None):
    """Texto do relatorio das ultimas 24h. `dados` e o conteudo de
    estudos_mercado.json (ou None, quando a leitura falhou); `vivo` e o
    conteudo de posicoes_abertas.json (opcional — sem ele, a secao da
    Fase B mostra so os acompanhamentos fechados e avisa que o vivo nao
    foi lido)."""
    agora_dt = _para_dt(agora)
    inicio = agora_dt - timedelta(hours=24)
    janela_txt = "%s 08:18 → %s 08:18" % (
        inicio.strftime("%d/%m"), agora_dt.strftime("%d/%m"))
    if dados is None:
        return ("📊 Monitor ao vivo — 24h: sem dados — nao consegui ler "
                "estudos_mercado.json no B2 (verificar o processo).")
    snaps = dados.get("snapshots", []) or []
    ultimo_snap_ts = None
    for s in snaps:
        if not isinstance(s, dict):
            continue  # entrada corrompida no B2: ignora
        ts = _para_epoch(s.get("ts"))
        if ts is not None and (ultimo_snap_ts is None or ts > ultimo_snap_ts):
            ultimo_snap_ts = ts
    # Fase B: o vivo fresco tambem prova que o monitor esta vivo (o
    # processo e o mesmo; snapshots e ticks rodam juntos).
    vivo_fresco = False
    if vivo:
        for p in vivo.get("posicoes", []) or []:
            if not isinstance(p, dict):
                continue  # entrada corrompida no B2: ignora
            ts = _para_epoch(p.get("ultima_amostra_com_preco_ts"))
            if ts is not None and agora_dt.timestamp() - ts <= SEM_AMOSTRA_MIN * 60:
                vivo_fresco = True
    if ultimo_snap_ts is None and not vivo_fresco:
        return ("📊 Monitor ao vivo — 24h: sem dados — monitor sem registro "
                "(nenhum snapshot no B2 — verificar o processo).")
    if (ultimo_snap_ts is not None
            and agora_dt.timestamp() - ultimo_snap_ts > MONITOR_PARADO_MIN * 60
            and not vivo_fresco):
        desde = datetime.fromtimestamp(ultimo_snap_ts, tz=BRASILIA)
        return ("📊 Monitor ao vivo — 24h: sem dados — monitor sem registro "
                "desde %s (verificar o processo)." % desde.strftime("%H:%M"))

    ini_ts, fim_ts = inicio.timestamp(), agora_dt.timestamp()

    def _em_janela(lista, campo):
        out = []
        for item in lista or []:
            ts = _para_epoch(item.get(campo))
            if ts is not None and ini_ts <= ts <= fim_ts:
                out.append(item)
        return out

    estudos_24h = _em_janela(dados.get("estudos_trade", []), "saida_ts")
    snaps_24h = _em_janela(snaps, "ts")
    swings_24h = _em_janela(dados.get("swings", []), "ts_fim")
    acomp_24h = _em_janela(dados.get("acompanhamentos", []), "saida_ts")
    abertas_agora = []
    if vivo:
        abertas_agora = vivo.get("posicoes", []) or []
    # "Nada novo" (§8.5) = nenhum trade fechado, nenhum swing, nenhum
    # estudo novo e nenhum acompanhamento (Fase B). Snapshots de rotina
    # (1x/hora) nao contam como novo: sem eles o relatorio de um dia sem
    # trades nunca seria de 1 linha.
    if not estudos_24h and not swings_24h and not acomp_24h and not abertas_agora:
        return ("📊 Monitor ao vivo — 24h: nada novo — nenhum trade fechado, "
                "nenhum swing registrado, nada salvo no B2.")

    linhas = ["📊 Monitor ao vivo — 24h (%s)" % janela_txt]

    # 1) Trades acompanhados.
    if estudos_24h:
        por_par, liquido_total = {}, 0.0
        for e in estudos_24h:
            nome = NOMES_PARES.get(e.get("simbolo"), e.get("simbolo") or "?")
            por_par[nome] = por_par.get(nome, 0) + 1
            if e.get("liquido") is not None:
                liquido_total += float(e["liquido"])
        detalhe = ", ".join("%s %d" % (p, n)
                            for p, n in sorted(por_par.items()))
        linhas.append("Trades acompanhados: %d (%s) | líquido %s" % (
            len(estudos_24h), detalhe, _fmt_usdt(liquido_total)))
    else:
        linhas.append("Trades acompanhados: nenhum trade fechado nas 24h.")

    # 2) Padroes observados (com n e media).
    padroes = {}
    for e in estudos_24h:
        for campo in ("padrao_entrada", "padrao_saida"):
            p = e.get(campo)
            if p and p != "nenhum":
                g = padroes.setdefault(p, [])
                if e.get("liquido") is not None:
                    g.append(float(e["liquido"]))
    rotulos = {"reversao_pos_be": "reversão pós-BE",
               "falso_rompimento_ema200": "falso rompimento EMA200",
               "cruzamento_ema9_21_15m": "cruz. EMA9/21 15m",
               "cruzamento_ema9_21_1h": "cruz. EMA9/21 1h",
               "rsi_extremo": "RSI extremo",
               "spike_volume": "spike de volume",
               "funding_extremo": "funding extremo",
               "spread_alargando": "spread alargando",
               "swing": "swing ≥0,30%/15min"}
    if padroes or swings_24h:
        partes = []
        for p, valores in sorted(padroes.items(), key=lambda kv: -len(kv[1])):
            rot = rotulos.get(p, p)
            if valores:
                media = sum(valores) / len(valores)
                partes.append("%s %d× (média %s)" % (
                    rot, len(valores), _fmt_num(media)))
            else:
                partes.append("%s %d×" % (rot, len(valores)))
        if swings_24h and "swing" not in padroes:
            partes.append("swing ≥0,30%%/15min %d×" % len(swings_24h))
        linhas.append("Padrões: %s" % "; ".join(partes))
    else:
        linhas.append("Padrões: nenhum padrão do catálogo nas 24h.")

    # 3) O que foi salvo no B2 (+ tamanho somado no dia).
    kb = sum(tamanho_bytes(e) for e in estudos_24h)
    kb += sum(tamanho_bytes(s) for s in snaps_24h)
    kb += sum(tamanho_bytes(s) for s in swings_24h)
    linhas.append("Salvo no B2: %d estudos de trade + %d snapshots + %d swings (+%s KB)" % (
        len(estudos_24h), len(snaps_24h), len(swings_24h),
        _fmt_num(kb / 1024.0, 0)))

    # 4) O que foi validado.
    validacoes = dados.get("validacoes", []) or []
    novos = [v for v in validacoes if v.get("status") in ("validado", "refutado")]
    em_obs = [v for v in validacoes if v.get("status") == "observacao"]
    if novos:
        partes = ["%s (n=%d, média %s, acerto %d%% — %s)" % (
            v["hipotese"], v["n"], _fmt_num(v.get("media_liquido")),
            round((v.get("win_rate") or 0) * 100),
            "validado" if v["status"] == "validado" else "refutado")
            for v in novos]
        linhas.append("Validado: %s" % "; ".join(partes))
    elif em_obs:
        mais_perto = max(em_obs, key=lambda v: v.get("n", 0))
        n_obs = int(mais_perto.get("n", 0))
        if n_obs >= VALID_MIN_N:
            # n suficiente, mas os numeros nao cruzam nenhum limiar do
            # PR #44: avaliada e segue em observacao (nao e "falta n").
            linhas.append("Validado: nada novo. Em observação: %s (n=%d, média %s) — avaliado, segue em observação (não cruza o limiar)." % (
                mais_perto["hipotese"], n_obs,
                _fmt_num(mais_perto.get("media_liquido"))))
        else:
            faltam = VALID_MIN_N - n_obs
            linhas.append("Validado: nada novo. Em observação: %s (n=%d, média %s) — faltam %d p/ concluir" % (
                mais_perto["hipotese"], n_obs,
                _fmt_num(mais_perto.get("media_liquido")), faltam))
    else:
        linhas.append("Validado: nada novo; nenhuma hipótese em observação.")

    # 5) Como isso ajudou a analise (P2/P3/P4 + calibracao) — so o que
    # os numeros das 24h sustentam; sem efeito, escreve "nada muda".
    linhas.extend(_linhas_analise(estudos_24h, validacoes))
    # 6) Fase B: o que aconteceu DURANTE os trades + o que esta aberto
    # agora (max. 5 linhas; o total fica em <= 20 linhas).
    linhas.extend(_linhas_fase_b(acomp_24h, vivo, agora_dt))
    return "\n".join(linhas[:20])


def _linhas_analise(estudos_24h, validacoes):
    """1–3 linhas: o que os estudos das 24h mudaram ou confirmaram
    em P2/P3/P4 e na calibracao, com numero. Sem efeito: 'nada muda'."""
    linhas = []
    abaixo = [float(e["liquido"]) for e in estudos_24h
              if e.get("regime_entrada") == "abaixo_ema200"
              and e.get("liquido") is not None]
    acima = [float(e["liquido"]) for e in estudos_24h
             if e.get("regime_entrada") == "acima_ema200"
             and e.get("liquido") is not None]
    if len(abaixo) >= 3 and len(acima) >= 3:
        m_abaixo = sum(abaixo) / len(abaixo)
        m_acima = sum(acima) / len(acima)
        if m_abaixo < m_acima:
            linhas.append(
                "Análise: confirma P2 — trades abaixo da EMA200 seguem "
                "piores (n=%d, %s vs %s acima)." % (
                    len(abaixo), _fmt_num(m_abaixo), _fmt_num(m_acima)))
        else:
            linhas.append(
                "Análise: P2 — trades abaixo da EMA200 nao foram piores "
                "hoje (n=%d, %s vs %s acima)." % (
                    len(abaixo), _fmt_num(m_abaixo), _fmt_num(m_acima)))
    reversoes = [e for e in estudos_24h
                 if e.get("padrao_saida") == "reversao_pos_be"]
    if reversoes:
        depois = [float(e["movimento_pos_saida_15m_pct"]) for e in reversoes
                  if e.get("movimento_pos_saida_15m_pct") is not None]
        if depois:
            media_depois = sum(depois) / len(depois)
            seguiu = sum(1 for v in depois if v > 0)
            if media_depois > 0.10:
                linhas.append(
                    "P4: preço seguiu subindo após a saída em %d de %d "
                    "reversões pós-BE (média +%s%%) — a trava pode estar "
                    "cedo." % (seguiu, len(depois), _fmt_num(media_depois)))
            else:
                linhas.append(
                    "Nada muda em P4: reversão pós-BE %d×, preço andou em "
                    "média %s%% após a saída." % (
                        len(reversoes), _fmt_num(media_depois)))
    chegaram_be = [e for e in estudos_24h
                   if e.get("pico_pnl") is not None
                   and float(e["pico_pnl"]) >= BE_CALIBRAGEM_USD]
    if chegaram_be:
        voltaram = [e for e in chegaram_be
                    if e.get("motivo_saida") in MOTIVOS_REVERSAO_POS_BE]
        linhas.append(
            "Alimenta a calibração: %d de %d trades chegaram a +1,20 e "
            "%d voltaram para a trava — o gatilho 1,20 seria armado, "
            "não perdido." % (len(chegaram_be), len(estudos_24h),
                              len(voltaram)))
    if not linhas:
        linhas.append("Nada muda em P2/P3/P4 e na calibração hoje.")
    return linhas


def _linhas_fase_b(acomp_24h, vivo, agora_dt):
    """Secao da Fase B (max. 5 linhas): acompanhamentos fechados nas 24h
    (simbolo, lado, duracao, MFE/MAE, desfecho, escada/BE) + posicoes
    abertas AGORA (simbolo, lado, PnL% ao vivo, tempo em posicao, degrau).
    Posicao aberta sem amostra com preco ha > 5 min e sinalizada."""
    linhas = []
    if acomp_24h:
        partes = []
        for a in sorted(acomp_24h,
                        key=lambda x: _para_epoch(x.get("saida_ts")) or 0,
                        reverse=True)[:3]:
            nome = NOMES_PARES.get(a.get("simbolo"), a.get("simbolo") or "?")
            escada = []
            if a.get("be_armado"):
                tbe = a.get("tempo_ate_be_min")
                escada.append("BE aos %d min" % tbe if tbe is not None
                              else "BE armado")
            if (a.get("degrau_max") or 0) >= 1:
                escada.append("degrau %d" % a["degrau_max"])
            if a.get("parcial_50"):
                escada.append("parcial 50%")
            desfecho = a.get("motivo_saida") or "sem motivo"
            # motivo longo do bot ("STEP_TRAILING_TP — degrau 2 travado
            # em ..."): so o codigo antes do " — ".
            desfecho = desfecho.split(" — ")[0].split(" - ")[0]
            liq = a.get("liquido")
            liq_txt = " (%s)" % _fmt_usdt(liq) if liq is not None else ""
            partes.append("%s %s %d min | MFE %s%% / MAE %s%% | %s | %s%s" % (
                nome, a.get("lado"), a.get("duracao_min") or 0,
                _fmt_num(a.get("mfe_pct")), _fmt_num(a.get("mae_pct")),
                "; ".join(escada) if escada else "sem degrau/BE",
                desfecho, liq_txt))
        if len(acomp_24h) > 3:
            partes.append("e mais %d" % (len(acomp_24h) - 3))
        linhas.append("Ao vivo — fechadas: %s" % "; ".join(partes))
    abertas = []
    if vivo:
        abertas = vivo.get("posicoes", []) or []
    if abertas:
        partes = []
        for p in abertas:
            nome = NOMES_PARES.get(p.get("simbolo"), p.get("simbolo") or "?")
            ent_ts = _para_epoch(p.get("entrada_ts"))
            tempo = int((agora_dt.timestamp() - ent_ts) / 60.0) if ent_ts else 0
            pnl = p.get("pnl_pct")
            marg = p.get("pnl_margem_pct")
            if pnl is not None:
                pnl_txt = "%s%% (margem 2x: %s%%)" % (_fmt_num(pnl), _fmt_num(marg))
            else:
                pnl_txt = "PnL sem preco"
            extra = []
            if p.get("be_armado"):
                extra.append("BE armado")
            if p.get("parcial_50_feita"):
                extra.append("parcial 50%")
            ult_ts = _para_epoch(p.get("ultima_amostra_com_preco_ts"))
            if ult_ts is None or agora_dt.timestamp() - ult_ts > SEM_AMOSTRA_MIN * 60:
                desde = (datetime.fromtimestamp(ult_ts, tz=BRASILIA).strftime("%H:%M")
                         if ult_ts else "??:??")
                extra.append("sem acompanhamento ao vivo desde %s" % desde)
            partes.append("%s %s %s · %d min · degrau %d%s" % (
                nome, p.get("lado"), pnl_txt, tempo,
                p.get("degrau") or 0,
                (" · " + ", ".join(extra)) if extra else ""))
        linhas.append("Ao vivo — aberto agora: %s" % "; ".join(partes))
    if not acomp_24h and not abertas:
        if vivo is None:
            linhas.append("Ao vivo: nada fechado acompanhado nas 24h; "
                         "posições abertas agora não lidas "
                         "(ver posicoes_abertas.json).")
        else:
            linhas.append("Ao vivo: nada acompanhado nas 24h e nenhuma "
                         "posição aberta.")
    elif vivo is None:
        # ha fechadas para mostrar, mas sem o vivo nao se sabe o que esta
        # aberto agora: avisar em vez de calar.
        linhas.append("(posições abertas agora não lidas — "
                     "ver posicoes_abertas.json)")
    return linhas[:5]


def formatar_secao_monitor(estudo):
    """Formato [MONITOR] (§5.1) — usado no B2 e no relatorio diario.
    Na Fase A NAO entra no log de decisao nem no relatorio por trade."""
    if not estudo:
        return ""
    ent = estudo.get("entrada_ts", "")[11:16] if estudo.get("entrada_ts") else "??:??"
    sai = estudo.get("saida_ts", "")[11:16] if estudo.get("saida_ts") else "??:??"
    linhas = [
        "[MONITOR] %s %s | entrada %s saída %s (%s min) | %s %s" % (
            estudo.get("simbolo"), estudo.get("lado"), ent, sai,
            estudo.get("duracao_min"), estudo.get("motivo_saida"),
            _fmt_num(estudo.get("liquido"))),
        "  entrada: %s, %s cruz./24h, %s, RSI %s, vol %s, spread %s%%, funding %s%%, OI %s" % (
            estudo.get("regime_entrada"),
            estudo.get("cruz_ema200_24h"),
            estudo.get("padrao_entrada"),
            estudo.get("rsi"),
            _fmt_num(estudo.get("vol_ratio")),
            _fmt_num(estudo.get("spread_pct_entrada"), 3),
            _fmt_num(estudo.get("funding_pct_entrada"), 2),
            estudo.get("oi_entrada")),
        "  saída: %s; preço %s%% nos 15 min após a saída" % (
            estudo.get("padrao_saida"),
            _fmt_num(estudo.get("movimento_pos_saida_15m_pct"))),
        "  status: %s" % estudo.get("status"),
    ]
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# WebSocket Binance (ao vivo) — rotas /market e /public (R1).
# `websocket-client` e opcional: sem ele, o monitor roda SO com REST
# (a Fase A continua completa: poll + snapshots + swings via klines).
# ---------------------------------------------------------------------------

def streams_ws_market(pares=PARES):
    """Streams da rota /market, em minusculo, para multistream."""
    out = []
    for p in pares:
        s = p.lower()
        for nome in WS_STREAMS_MARKET:
            out.append("%s@%s" % (s, nome))
    return out


def streams_ws_public(pares=PARES):
    """Streams da rota /public, em minusculo, para multistream."""
    out = []
    for p in pares:
        s = p.lower()
        for nome in WS_STREAMS_PUBLIC:
            out.append("%s@%s" % (s, nome))
    return out


def url_ws_market(pares=PARES):
    return "%s/stream?streams=%s" % (
        BINANCE_WS_MARKET, "/".join(streams_ws_market(pares)))


def url_ws_public(pares=PARES):
    return "%s/stream?streams=%s" % (
        BINANCE_WS_PUBLIC, "/".join(streams_ws_public(pares)))


class EstadoWS:
    """Estado vivo compartilhado entre as threads WS e o loop: ultimo
    mark price, spread (bookTicker), closes 1m (anel de 120 min) e
    imbalance por simbolo. Tudo com timestamp; dado velho nao e usado."""

    def __init__(self):
        self._trava = threading.Lock()
        self.mark_price = {}
        self.mark_price_ts = {}
        self.spread_pct = {}
        self.spread_ts = {}
        self.imbalance = {}
        self.fechamentos_1m = {p: [] for p in PARES}  # (ts, close)

    def ao_receber(self, msg):
        """Processa 1 mensagem WS (dict ja decodificado)."""
        try:
            dados = msg.get("data") or msg
            stream = str(msg.get("stream") or dados.get("e") or "")
            if "kline" in stream or dados.get("e") == "kline":
                k = dados.get("k", dados)
                simbolo = str(k.get("s") or "").upper()
                if simbolo in PARES and k.get("x"):
                    self._anotar_fechamento(simbolo, int(k["t"]) / 1000.0,
                                            float(k["c"]))
            elif "markPrice" in stream or dados.get("e") == "markPriceUpdate":
                simbolo = str(dados.get("s") or "").upper()
                if simbolo in PARES:
                    with self._trava:
                        self.mark_price[simbolo] = float(dados["p"])
                        self.mark_price_ts[simbolo] = time.time()
            elif "bookTicker" in stream or dados.get("e") == "bookTicker":
                simbolo = str(dados.get("s") or "").upper()
                if simbolo in PARES:
                    bid = float(dados["b"])
                    ask = float(dados["a"])
                    if bid > 0 and ask > bid:
                        mid = (bid + ask) / 2.0
                        with self._trava:
                            self.spread_pct[simbolo] = (ask - bid) / mid * 100.0
                            self.spread_ts[simbolo] = time.time()
        except Exception:
            pass

    def _anotar_fechamento(self, simbolo, ts, close):
        with self._trava:
            serie = self.fechamentos_1m.setdefault(simbolo, [])
            if not serie or serie[-1][0] < ts:
                serie.append((ts, close))
            del serie[:-120]

    def spread_fresco(self, simbolo, agora=None, max_idade_seg=60):
        """(spread_pct, fresco?) — fresco = atualizado ha < 60 s."""
        agora = agora or time.time()
        with self._trava:
            ts = self.spread_ts.get(simbolo)
            if ts is None or agora - ts > max_idade_seg:
                return self.spread_pct.get(simbolo), False
            return self.spread_pct.get(simbolo), True

    def mark_price_fresco(self, simbolo, agora=None,
                          max_idade_seg=WS_MARK_FRESCO_SEG):
        """(mark_price, fresco?) — fresco = chegou ha < 5 s (Fase B).
        Sem timestamp (nunca chegou), devolve (None, False)."""
        agora = agora or time.time()
        with self._trava:
            ts = self.mark_price_ts.get(simbolo)
            if ts is None or agora - ts > max_idade_seg:
                return self.mark_price.get(simbolo), False
            return self.mark_price.get(simbolo), True

    def serie_1m(self, simbolo):
        with self._trava:
            return list(self.fechamentos_1m.get(simbolo, []))


class ClienteWSBinance:
    """Duas conexoes (market + public) com reconexao automatica e
    limite de 24h por conexao (reconecta antes de 23h). Roda em
    threads daemon; falhar aqui NUNCA derruba o loop principal."""

    def __init__(self, estado=None, pares=PARES, log=None):
        self.estado = estado or EstadoWS()
        self.pares = tuple(pares)
        self.log = log or (lambda *a: None)
        self._parar = threading.Event()
        self._threads = []
        self.disponivel = False
        try:
            import websocket  # websocket-client (opcional)
            self._websocket = websocket
            self.disponivel = True
        except Exception:
            self._websocket = None

    def iniciar(self):
        if not self.disponivel:
            self.log("WS indisponivel (websocket-client ausente): modo REST.")
            return False
        for rota, url in (("market", url_ws_market(self.pares)),
                          ("public", url_ws_public(self.pares))):
            t = threading.Thread(target=self._loop_rota, args=(rota, url),
                                 daemon=True, name="monitor-ws-%s" % rota)
            t.start()
            self._threads.append(t)
        return True

    def parar(self):
        self._parar.set()

    def _loop_rota(self, rota, url):
        tentativa = 0
        while not self._parar.is_set():
            inicio = time.time()
            try:
                ws = self._websocket.create_connection(url, timeout=10)
                tentativa = 0
                while not self._parar.is_set():
                    if time.time() - inicio > WS_MAX_HORAS * 3600:
                        break  # limite de 24h: reconectar antes do prazo
                    try:
                        ws.settimeout(30)
                        msg = ws.recv()
                    except Exception:
                        break
                    if not msg:
                        continue
                    try:
                        self.estado.ao_receber(json.loads(msg))
                    except Exception:
                        continue
                try:
                    ws.close()
                except Exception:
                    pass
            except Exception as e:
                self.log("WS %s erro: %s" % (rota, e))
            tentativa += 1
            espera = WS_BACKOFF_SEG[min(tentativa - 1, len(WS_BACKOFF_SEG) - 1)]
            self._parar.wait(espera)


# ---------------------------------------------------------------------------
# FASE B — posicao aberta ao vivo (posicoes_abertas.json).
#
# Leitura do estado do trader (``memoria/estado_trade.json``, dict plano
# que o bot grava com ``salvar_estado``): o bot escreve, na entrada,
# ``ultima_ordem_ts`` e DEPOIS ``entrada_ts`` (no mesmo update); no
# fechamento (``fechar_posicao`` / ``_conciliar_saida_exchange``) ele
# grava SO ``ultima_ordem_ts`` + ``ultimo_motivo_saida`` + ``pico_pct=0.0``
# — ``entrada_*`` NAO e apagado. Portanto:
#   aberta <=> entrada_ts presente E entrada_ts >= ultima_ordem_ts
#   fechada <=> ultima_ordem_ts > entrada_ts (prova positiva)
# Ausencia de ``entrada_*`` NAO significa fechado: sem prova positiva de
# fechamento, a posicao continua acompanhada (o fechamento tambem e
# cruzado com o historico). Chaves por simbolo: espelho de ``_k`` do bot
# (o ancora BTCUSDT usa a chave simples; os demais, ``@SIMBOLO``).
#
# PnL ao vivo SO em %: a quantidade NAO existe no B2 (nem no estado nem
# no historico) — ``pnl_usdt`` e sempre None e o USDT real so chega no
# fechamento, via ``liquido`` do historico. Nunca estimar notional/margem.
# ``pnl_margem_pct`` assume a alavancagem padrao 2x do bot (ZEUS_LEVERAGE)
# e e ROTULADA como tal; o estado nao registra a alavancagem por trade.
#
# BE armado <=> stop_liquido_atual > 0 E ultimo_degrau_armado == 0.
# Derivacao (bot ``vigiar_posicao_rapida``, main 66f0b04b, sem hardcodar
# a calibragem C-B): o stop inicial e negativo; a escada so sobe o stop
# para N*step quando arma o degrau N (>= 1); o UNICO caminho que deixa o
# stop positivo com degrau 0 e a trava de empate. O VALOR da trava e lido
# do proprio estado (stop no momento do evento). A parcial de 50% e
# detectada por ``parcial_50_feita`` / ``parcial_fator``
# (``_fechar_parcial_50``: no degrau 1, stop e taxa x fracao restante).
# Divergencia honesta do bot (verificada): em ``decidir_saida_degraus``
# o teste ``stop > 0`` vem ANTES do teste de igualdade com a trava, entao
# uma saida com a trava armada sai rotulada STEP_TRAILING_TP (nao
# BREAKEVEN_STOP) — o monitor registra o EVENTO "BE armado" pela
# transicao de estado e o motivo de saida como registrado.
# ---------------------------------------------------------------------------

def _k_estado(chave, simbolo=None):
    """Espelho de _k do bot (bot_telegram_loop.py): o ancora BTCUSDT usa
    a chave simples; os demais simbolos usam ``chave@SIMBOLO``."""
    simbolo = simbolo or SIMBOLO_ANCORA
    return chave if simbolo == SIMBOLO_ANCORA else "%s@%s" % (chave, simbolo)


def simbolos_com_entrada(estado):
    """Simbolos com entrada registrada no estado (chaves ``entrada_ts`` /
    ``entrada_ts@SIMBOLO``). O leque pode trazer qualquer moeda da
    Binance — nao se limita a PARES."""
    simbolos = []
    for chave in (estado or {}):
        if chave == "entrada_ts":
            simbolos.append(SIMBOLO_ANCORA)
        elif chave.startswith("entrada_ts@"):
            simbolos.append(chave[len("entrada_ts@"):])
    return sorted(set(simbolos))


def _num_estado(estado, chave, simbolo):
    try:
        valor = estado.get(_k_estado(chave, simbolo))
        return float(valor) if valor is not None else None
    except Exception:
        return None


def ler_posicao_estado(estado, simbolo):
    """Le a posicao de UM simbolo do estado. None sem ``entrada_ts``.
    ``entrada_vol`` e o vol_ratio (NAO e quantidade)."""
    estado = estado or {}
    entrada_ts = _para_epoch(estado.get(_k_estado("entrada_ts", simbolo)))
    if entrada_ts is None:
        return None
    lado_raw = estado.get(_k_estado("entrada_lado", simbolo))
    lado = {"BUY": "LONG", "SELL": "SHORT"}.get(str(lado_raw or "").upper())
    try:
        # o estado vem do B2: valor nao-numerico nao pode derrubar o tick
        degrau = int(estado.get(_k_estado("ultimo_degrau_armado", simbolo)) or 0)
    except Exception:
        degrau = 0
    return {
        "simbolo": simbolo,
        "entrada_ts": entrada_ts,
        "lado": lado,
        "entrada_preco": _num_estado(estado, "entrada_preco", simbolo),
        "entrada_motivo": estado.get(_k_estado("entrada_motivo", simbolo)),
        "entrada_score": estado.get(_k_estado("entrada_score", simbolo)),
        "degrau": degrau,
        "stop_liquido_atual": _num_estado(estado, "stop_liquido_atual", simbolo),
        "parcial_50_feita": bool(estado.get(_k_estado("parcial_50_feita", simbolo))),
        "parcial_fator": _num_estado(estado, "parcial_fator", simbolo),
        "ultima_ordem_ts": _para_epoch(estado.get(_k_estado("ultima_ordem_ts", simbolo))),
        "ultimo_motivo_saida": estado.get(_k_estado("ultimo_motivo_saida", simbolo)),
    }


def posicao_aberta(reg):
    """Aberta <=> entrada_ts presente E entrada_ts >= ultima_ordem_ts.
    Sem ultima_ordem_ts nao ha prova de fechamento: trata como aberta."""
    if reg is None:
        return False
    ult = reg.get("ultima_ordem_ts")
    if ult is None:
        return True
    return reg["entrada_ts"] >= ult


def be_armado_por_estado(stop_liquido_atual, ultimo_degrau_armado):
    """BE armado <=> stop > 0 E degrau == 0 (derivacao no cabecalho da
    secao; o valor da trava vem do estado, nunca hardcodado)."""
    if stop_liquido_atual is None:
        return False
    try:
        stop = float(stop_liquido_atual)
        degrau = int(ultimo_degrau_armado or 0)
    except Exception:
        return False
    return stop > 0 and degrau == 0


def calcular_pnl_pct(lado, entrada_preco, mark):
    """(pnl_pct, pnl_margem_pct). pnl_usdt e None SEMPRE na Fase B (sem
    quantidade no B2). pnl_margem_pct assume 2x (rotulado)."""
    if not entrada_preco or not mark:
        return None, None
    try:
        sinal = 1.0 if lado == "LONG" else -1.0
        pnl = sinal * (float(mark) - float(entrada_preco)) / float(entrada_preco) * 100.0
    except Exception:
        return None, None
    return pnl, pnl * ALAVANCAGEM_PADRAO


def casar_historico(historico, simbolo, entrada_ts,
                    tolerancia_seg=TOL_ENTRADA_HIST_SEG):
    """Trade fechado do historico com o mesmo simbolo e entrada_ts
    proxima (o historico registra a mesma entrada_ts do estado)."""
    melhor = None
    for t in historico or []:
        if not isinstance(t, dict):
            continue
        if t.get("simbolo") != simbolo:
            continue
        ets = _para_epoch(t.get("entrada_ts"))
        if ets is None or abs(ets - entrada_ts) > tolerancia_seg:
            continue
        if melhor is None or (_para_epoch(t.get("saida_ts")) or 0) > (_para_epoch(melhor.get("saida_ts")) or 0):
            melhor = t
    return melhor


def novo_vivo_vazio(agora=None):
    return {"versao": VERSAO_ESQUEMA,
            "atualizado_ts": _para_dt(agora).isoformat(),
            "estado_b2_ok": True, "posicoes": []}


def carregar_vivo(b2_get, b2_existe=None):
    """Espelho de carregar_estudos para posicoes_abertas.json: (dados,
    erro). Erro -> NAO usar e NAO salvar por cima (fail-closed)."""
    try:
        bruto = b2_get(CHAVE_VIVO)
    except FileNotFoundError:
        return novo_vivo_vazio(), False
    except Exception:
        return None, True
    if bruto is None:
        if b2_existe is not None:
            try:
                if not b2_existe(CHAVE_VIVO):
                    return novo_vivo_vazio(), False
            except Exception:
                return None, True
        return None, True
    if isinstance(bruto, dict):
        dados = bruto
    elif isinstance(bruto, (str, bytes)):
        try:
            dados = json.loads(bruto)
        except Exception:
            return None, True
    else:
        return None, True
    if not isinstance(dados, dict) or not isinstance(dados.get("posicoes"), list):
        return None, True
    dados.setdefault("versao", VERSAO_ESQUEMA)
    dados.setdefault("estado_b2_ok", True)
    for p in dados["posicoes"]:
        if not isinstance(p, dict):
            continue
        # posicao sem o esquema completo (ex.: escrita a mao ou de
        # versao antiga): normaliza em vez de derrubar o tick
        if not isinstance(p.get("amostras"), list):
            p["amostras"] = []
        if not isinstance(p.get("eventos"), list):
            p["eventos"] = []
    return dados, False


def salvar_vivo(b2_put, dados, agora=None):
    """Escreve o arquivo vivo inteiro. Nunca chamado com erro de
    leitura pendente (ver carregar_vivo)."""
    dados = dict(dados)
    dados["atualizado_ts"] = _para_dt(agora).isoformat()
    try:
        return bool(b2_put(CHAVE_VIVO, dados))
    except Exception:
        return False


def nova_posicao_acompanhada(reg, agora=None):
    """Registro vivo de uma posicao recem-detectada. Apos restart, o
    registro vem do arquivo vivo (retomado), nao daqui — sem duplicar."""
    return {
        "simbolo": reg["simbolo"],
        "lado": reg.get("lado"),
        "entrada_ts": _iso(reg["entrada_ts"]),
        "entrada_preco": reg.get("entrada_preco"),
        "entrada_motivo": reg.get("entrada_motivo"),
        "entrada_score": reg.get("entrada_score"),
        "abertura_detectada_ts": _iso(_para_ts(agora)),
        "retomado": False,
        "ultimo_mark": None,
        "pnl_pct": None,
        "pnl_margem_pct": None,
        "pnl_usdt": None,  # sem quantidade no B2: nunca estimado
        "degrau": int(reg.get("degrau") or 0),
        "stop_liquido_atual": reg.get("stop_liquido_atual"),
        "be_armado": False,
        "be_trava_usdt": None,
        "be_armado_ts": None,
        "parcial_50_feita": bool(reg.get("parcial_50_feita")),
        "parcial_fator": reg.get("parcial_fator"),
        "amostras": [],
        "eventos": [{"ts": _iso(_para_ts(agora)), "tipo": "abertura",
                     "detalhe": "entrada %s @ %s" % (
                         reg.get("lado"),
                         _fmt_num(reg.get("entrada_preco"), 4))}],
        "ultima_amostra_ts": None,
        "ultima_amostra_com_preco_ts": None,
    }


def downsample_amostras(amostras):
    """Ring buffer no teto: a metade mais antiga vira 1/min (1 a cada 3
    amostras); a metade recente mantem 20 s. Repete a cada teto: a
    resolucao antiga degrada (1 min -> 3 min), a recente fica fina."""
    n = len(amostras)
    metade = n // 2
    antigas = [a for i, a in enumerate(amostras[:metade]) if i % 3 == 0]
    return antigas + amostras[metade:]


def finalizar_acompanhamento(pos, motivo_saida=None, liquido=None,
                             trade_id=None, saida_ts=None, agora=None):
    """Resumo compacto do que aconteceu DURANTE o trade (MFE/MAE, tempo
    por degrau, tempo ate o BE). ``liquido``/``trade_id`` so quando o
    historico ja trouxe — senao None (preenchido depois)."""
    amostras = [a for a in (pos.get("amostras", []) or [])
                if isinstance(a, dict)]
    pnls = [a["pnl_pct"] for a in amostras if a.get("pnl_pct") is not None]
    entrada_ts = _para_epoch(pos.get("entrada_ts"))
    fim_ts = saida_ts if saida_ts is not None else _para_ts(agora)
    eventos = sorted([e for e in (pos.get("eventos", []) or [])
                      if isinstance(e, dict)],
                     key=lambda e: _para_epoch(e.get("ts")) or 0)
    # tempo por degrau: do evento que arma o nivel ate o proximo evento
    # de degrau (ou o fechamento); nivel 0 = da entrada ate o 1o evento.
    tempo_por_degrau = {}
    nivel_atual, inicio_nivel = 0, entrada_ts
    for ev in eventos:
        if ev.get("tipo") != "degrau":
            continue
        ts_ev = _para_epoch(ev.get("ts"))
        if ts_ev is None or inicio_nivel is None:
            continue
        try:
            nivel_novo = int(ev.get("nivel"))
        except Exception:
            continue
        tempo_por_degrau[str(nivel_atual)] = tempo_por_degrau.get(
            str(nivel_atual), 0) + max(0, int(round((ts_ev - inicio_nivel) / 60.0)))
        nivel_atual, inicio_nivel = nivel_novo, ts_ev
    if inicio_nivel is not None and fim_ts is not None:
        tempo_por_degrau[str(nivel_atual)] = tempo_por_degrau.get(
            str(nivel_atual), 0) + max(0, int(round((fim_ts - inicio_nivel) / 60.0)))
    be_ts = _para_epoch(pos.get("be_armado_ts"))
    fontes = {a.get("fonte") for a in amostras if a.get("fonte")}
    if fontes == {"ws"}:
        fonte_preco = "ws"
    elif fontes == {"rest"}:
        fonte_preco = "rest"
    elif fontes:
        fonte_preco = "misto"
    else:
        fonte_preco = None
    notas = []
    if pos.get("be_armado"):
        if be_ts is not None and entrada_ts is not None:
            notas.append("BE armou aos %d min." % int(round((be_ts - entrada_ts) / 60.0)))
        else:
            notas.append("BE armado durante o trade.")
    if (pos.get("degrau") or 0) >= 1:
        notas.append("Escada chegou ao degrau %d." % pos["degrau"])
    if pos.get("parcial_50_feita"):
        notas.append("Parcial de 50% realizada.")
    if not notas:
        notas.append("Sem degrau, BE ou parcial durante o trade.")
    return {
        "trade_id": trade_id,
        "simbolo": pos.get("simbolo"),
        "lado": pos.get("lado"),
        "entrada_ts": pos.get("entrada_ts"),
        "saida_ts": _iso(fim_ts),
        "duracao_min": (int(round((fim_ts - entrada_ts) / 60.0))
                        if entrada_ts is not None and fim_ts is not None else None),
        "mfe_pct": round(max(pnls), 3) if pnls else None,
        "mae_pct": round(min(pnls), 3) if pnls else None,
        "degrau_max": pos.get("degrau") or 0,
        "tempo_por_degrau_min": tempo_por_degrau,
        "tempo_ate_be_min": (int(round((be_ts - entrada_ts) / 60.0))
                             if be_ts is not None and entrada_ts is not None else None),
        "be_armado": bool(pos.get("be_armado")),
        "be_trava_usdt": pos.get("be_trava_usdt"),
        "parcial_50": bool(pos.get("parcial_50_feita")),
        "motivo_saida": motivo_saida,
        "liquido": liquido,
        "n_amostras": len(amostras),
        "fonte_preco": fonte_preco,
        "notas": " ".join(notas),
    }

# ---------------------------------------------------------------------------
# Loop do monitor (Fase A) — 1 ciclo = poll + snapshots devidos + swings
# + movimento pos-saida + validacao + compactacao + save (so se mudou).
# `rodar_monitor` repete o ciclo a cada POLL_SEG ate parar. Sem veto,
# sem ordem, sem escrita em nenhuma outra chave B2.
# ---------------------------------------------------------------------------

def _http_get_texto(url, timeout=(4, 30)):
    """GET que devolve o corpo como texto, ou None. Para buscar o
    conteudo estavel de um modulo no GitHub raw (F1). Nunca levanta;
    sem ``requests`` ou fora do ar, devolve None."""
    if requests is None:
        return None
    try:
        r = requests.get(url, timeout=timeout,
                         headers={"User-Agent": "zeus-monitor"})
        if r.status_code != 200:
            return None
        return r.text
    except Exception:
        return None


class _OrquestradorB2Minimo:
    """Adaptador minimo do OrquestradorEvolucao, so para o gate (F1).

    So o que ``zeus_cerebro_gate.propor_mudanca`` usa:
    ``registrar_proposta_externa`` + ``salvar_estado`` +
    ``enviar_para_confirmacao``. O monitor nao tem Telegram nem
    orquestrador de verdade, entao:
    - registrar escreve a proposta em ``memoria/propostas.json`` (B2)
      no MESMO esquema do orquestrador (o bot a mescla no
      ``carregar_estado`` e a envia — hunk F1b);
    - enviar devolve False (sem Telegram aqui; o bot envia depois);
    - salvar re-persiste a lista e LEVANTA se o B2 recusar (o gate
      engole a falha do segundo save; o chamador verifica depois).
    Nada aqui commita, aplica ou envia nada. O ``b2_put`` recebido
    deve aceitar dict (o do monitor) e devolver bool.
    """

    def __init__(self, b2_get, b2_put, log=None):
        self.b2_get = b2_get
        self.b2_put = b2_put
        self.log = log or (lambda *a: None)
        self._doc = None        # documento inteiro de propostas.json
        self._propostas = None  # lista (referencia dentro de _doc)

    def _carregar(self):
        try:
            bruto = self.b2_get(CHAVE_PROPOSTAS)
        except FileNotFoundError:
            bruto = None
        if bruto is None:
            self._doc = {"propostas": [], "backups": {}}
            self._propostas = self._doc["propostas"]
            return
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8", "replace")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
        if not isinstance(dados, dict):
            raise ValueError("memoria/propostas.json com formato inesperado")
        self._doc = dados
        if not isinstance(self._doc.get("propostas"), list):
            self._doc["propostas"] = []
        if not isinstance(self._doc.get("backups"), dict):
            self._doc["backups"] = {}
        self._propostas = self._doc["propostas"]

    def registrar_proposta_externa(self, proposta_id, titulo, motivo,
                                   arquivos, evidencias=None):
        """Mesmo contrato do orquestrador: cria a proposta pendente e
        persiste. Levanta se o B2 recusar (propor_mudanca trata como
        ok=False)."""
        if self._propostas is None:
            self._carregar()
        for _p in self._propostas:
            if isinstance(_p, dict) and _p.get("id") == proposta_id:
                return {"ok": False,
                        "erro": "proposta já existe: %s" % proposta_id}
        _prop = {
            "id": str(proposta_id),
            "titulo": str(titulo or ""),
            "motivo": str(motivo or ""),
            "arquivos": [{"path": str(p), "acao": "criar",
                          "conteudo": str(c or "")}
                         for p, c in (arquivos or {}).items()],
            "branch": "zeus-evolucao/%s" % proposta_id,
            "status": "pendente",
            "evidencias": evidencias or {"origem": "externa"},
            "criada_em": _iso(time.time()),
            "decidida_em": None,
            "resultado": None,
        }
        self._propostas.append(_prop)
        self.salvar_estado()
        return {"ok": True, "proposta": _prop}

    def salvar_estado(self):
        """Re-persiste a lista em memoria no B2. Levanta se o B2
        recusar."""
        if self._doc is None:
            self._carregar()
        _ok = self.b2_put(CHAVE_PROPOSTAS, self._doc)
        if not _ok:
            raise RuntimeError("b2_put recusou %s" % CHAVE_PROPOSTAS)

    def enviar_para_confirmacao(self, proposta):
        # O monitor nao tem Telegram: o bot envia (hunk F1b). False =
        # "registrada, mas nao enviada" (propor_mudanca ja trata).
        return False

    def buscar_proposta(self, proposta_id):
        if self._propostas is None:
            self._carregar()
        for _p in self._propostas:
            if isinstance(_p, dict) and _p.get("id") == proposta_id:
                return _p
        return None


def _b2_ttl_monitor(chave, posicao_aberta=False):
    """TTL de leitura com degradação (E-20): 900 s quando o monitor
    estourou a fatia (1200/dia); senão o ttl_leitura normal da chave."""
    try:
        from zeus_b2_regra import orcamento_ttl as _orc_ttl
        return _orc_ttl("monitor", chave, posicao_aberta=posicao_aberta)
    except Exception:
        if chave == CHAVE_HISTORICO:
            return 900
        return 60 if (chave == CHAVE_ESTADO and posicao_aberta) else 300


class MonitorAoVivo:
    """Estado do loop. `http_get` injetavel (padrao: REST real);
    `agora_fn`/`dormir` injetaveis para testes."""

    def __init__(self, b2_get, b2_existe, b2_put, http_get=None,
                 usar_ws=True, pares=PARES, log=None,
                 agora_fn=None, dormir=None,
                 fase_b=True, tick_seg=TICK_FASE_B_SEG, ao_erro=None,
                 http_get_texto=None):
        self.b2_get = b2_get
        self.b2_existe = b2_existe
        self.b2_put = b2_put
        self.http_get = http_get or _http_get_padrao
        self.http_get_texto = http_get_texto or _http_get_texto
        self.pares = tuple(pares)
        self.log = log or (lambda *a: None)
        self.agora_fn = agora_fn or time.time
        self.dormir = dormir or time.sleep
        self.estado_ws = EstadoWS()
        self.ws = ClienteWSBinance(self.estado_ws, self.pares, self.log) \
            if usar_ws else None
        self._parar = threading.Event()
        self._ultimo_snapshot = {}   # simbolo -> epoch do ultimo snapshot
        self._ultimo_swing_ts = {}   # simbolo -> epoch do ultimo swing emitido
        self.ciclos = 0
        # -- Fase B: tick rapido da posicao aberta --
        self.fase_b = bool(fase_b)
        try:
            self.tick_seg = max(TICK_FASE_B_MIN_SEG,
                                int(tick_seg or TICK_FASE_B_SEG))
        except Exception:
            self.tick_seg = TICK_FASE_B_SEG
        self.ticks_fase_b = 0
        self._vivo = None            # None = ainda nao carregado do B2
        self._vivo_ok = False        # False = leitura do vivo falhou (nao salvar por cima)
        self._estado_b2_ok = True
        self._ultimo_save_vivo = 0.0
        self._ultimo_ciclo_ts = 0.0
        self._estado_cache = {"ts": 0.0, "valor": None}      # REGRA B2 (E-08)
        self._historico_cache = {"ts": 0.0, "valor": None}   # REGRA B2 (E-08)
        self._funding_cache = {}
        # ao_erro(contexto, traceback_str): callback opcional (ex.: o
        # entry point grava o traceback no B2). Fail-open, nunca levanta.
        self.ao_erro = ao_erro
        self._acompanhamentos_pendentes = []  # resumos a gravar em estudos_mercado.json
        self._retro_pendente = True  # 1a passada cobre restos de execucao anterior
        self._ultimo_retro_ts = 0.0
        # -- F1: health-check do cerebro (auto-heal) --
        self._erros_recentes = []       # timestamps de erros de ciclo/tick
        self._ultima_saude_cerebro_ts = 0.0   # throttle do health-check
        self._ultima_versao_estavel_ts = 0.0  # throttle do registro de versao
        self._ultimo_head_sha = None          # HEAD ja registrada

    def _registrar_erro(self, contexto, tb):
        """Entrega o traceback ao callback de erro. Fail-open: nunca
        levanta (o callback e o B2 nao podem derrubar o loop)."""
        # F1: conta o erro para o health-check do cerebro (loop com
        # >= 3 erros/hora e falha) — independente do callback.
        try:
            _agora = self.agora_fn()
            self._erros_recentes.append(_agora)
            _corte = _agora - 3600
            self._erros_recentes = [t for t in self._erros_recentes
                                    if t >= _corte]
        except Exception:
            pass
        if self.ao_erro is None:
            return
        try:
            self.ao_erro(contexto, tb)
        except Exception:
            pass

    def parar(self):
        self._parar.set()
        if self.ws is not None:
            self.ws.parar()

    def iniciar_ws(self):
        if self.ws is not None:
            return self.ws.iniciar()
        return False

    # -- um ciclo ---------------------------------------------------------
    def ciclo(self):
        """Executa 1 ciclo completo. Devolve dict com o que foi feito
        (para logs e testes). Nunca levanta: qualquer excecao dentro do
        ciclo vira ``erro_ciclo=True`` (com traceback no log) e o
        proximo ciclo continua — um ciclo ruim nao derruba o processo."""
        try:
            return self._ciclo_impl()
        except Exception:
            tb = traceback.format_exc()
            self.log("monitor ciclo erro:\n%s" % tb)
            self._registrar_erro("ciclo", tb)
            return {"ciclo": self.ciclos + 1, "novos_estudos": 0,
                    "snapshots": 0, "swings": 0, "movimentos_preenchidos": 0,
                    "salvou": False, "erro_b2": False, "erro_ciclo": True}

    def _ciclo_impl(self):
        """Corpo do ciclo (ver ``ciclo``)."""
        agora = self.agora_fn()
        feito = {"ciclo": self.ciclos + 1, "novos_estudos": 0,
                 "snapshots": 0, "swings": 0, "movimentos_preenchidos": 0,
                 "salvou": False, "erro_b2": False}
        try:
            dados, erro = carregar_estudos(self.b2_get, self.b2_existe)
        except Exception:
            return dict(feito, erro_b2=True)
        if erro or dados is None:
            return dict(feito, erro_b2=True)
        mudou = False

        # 1) Snapshots horarios + swings ANTES do poll: sem isso, os
        # trades detectados no primeiro ciclo (ou apos um restart)
        # nasceriam sem nenhum snapshot proximo da entrada — o
        # contexto de entrada seria None para sempre.
        for simbolo in self.pares:
            ultimo = self._ultimo_snapshot.get(simbolo, 0)
            if agora - ultimo >= SNAPSHOT_MIN * 60:
                snap = self._snapshot(simbolo, agora)
                if snap is not None:
                    dados["snapshots"].append(snap)
                    self._ultimo_snapshot[simbolo] = agora
                    feito["snapshots"] += 1
                    mudou = True
                n_sw = self._detectar_swings(simbolo, dados, agora)
                feito["swings"] += n_sw
                if n_sw:
                    mudou = True
        # 2) Poll do historico: detectar fechamentos novos.
        try:
            historico = self.b2_get(CHAVE_HISTORICO)
        except Exception:
            historico = None
        if isinstance(historico, dict):
            historico = historico.get("trades") or historico.get("historico") or []
        if isinstance(historico, list):
            ids = [e.get("trade_id") for e in dados.get("estudos_trade", [])
                   if isinstance(e, dict)]
            novos = detectar_fechamentos(historico, ids)
            for trade in novos:
                estudo = self._estudo_para_trade(trade, dados, agora)
                if estudo is not None:
                    dados["estudos_trade"].append(estudo)
                    feito["novos_estudos"] += 1
                    mudou = True
        # 3) Movimento pos-saida (15 min apos o fechamento).
        for estudo in dados.get("estudos_trade", []):
            if not isinstance(estudo, dict):
                continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
            if estudo.get("movimento_pos_saida_15m_pct") is not None:
                continue
            valor = preencher_movimento_pos_saida(
                self.http_get, estudo, agora)
            if valor is not None:
                estudo["movimento_pos_saida_15m_pct"] = valor
                feito["movimentos_preenchidos"] += 1
                mudou = True
        # 4) Validacao + compactacao.
        novas_validacoes = atualizar_validacoes(dados, agora)
        if novas_validacoes != dados.get("validacoes", []):
            dados["validacoes"] = novas_validacoes
            mudou = True
        if (tamanho_bytes(dados) > TETO_BYTES
                or self._ha_retencao_vencida(dados, agora)):
            dados, arquivos = compactar(dados, agora)
            for nome, conteudo in arquivos.items():
                try:
                    self.b2_put(nome, conteudo)
                except Exception:
                    pass
            mudou = True
        # 5) Save (so se mudou; nunca com erro de leitura pendente).
        if mudou:
            feito["salvou"] = salvar_estudos(self.b2_put, dados, agora)
        self.ciclos += 1
        feito["ciclo"] = self.ciclos
        return feito

    def _ha_retencao_vencida(self, dados, agora):
        limite_e = agora - RETENCAO_ESTUDOS_DIAS * 86400
        for e in dados.get("estudos_trade", []):
            if not isinstance(e, dict):
                continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
            ts = _para_epoch(e.get("saida_ts"))
            if ts is not None and ts < limite_e:
                return True
        for a in dados.get("acompanhamentos", []):
            if not isinstance(a, dict):
                continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
            ts = _para_epoch(a.get("saida_ts"))
            if ts is not None and ts < limite_e:
                return True
        limite_s = agora - RETENCAO_SNAPSHOTS_DIAS * 86400
        for s in dados.get("snapshots", []):
            if not isinstance(s, dict):
                continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
            ts = _para_epoch(s.get("ts"))
            if ts is not None and ts < limite_s:
                return True
        return False

    def _snapshot(self, simbolo, agora):
        estado_ws = None
        if self.estado_ws is not None:
            spread, fresco = self.estado_ws.spread_fresco(simbolo, agora)
            estado_ws = {"spread_pct": spread, "spread_fresco": fresco}
        return montar_snapshot(self.http_get, simbolo, agora, estado_ws)

    def _estudo_para_trade(self, trade, dados, agora):
        entrada_ts = _para_epoch(trade.get("entrada_ts"))
        saida_ts = _para_epoch(trade.get("saida_ts"))
        if entrada_ts is None or saida_ts is None:
            return None
        simbolo = trade.get("simbolo")
        snap_e = snapshot_mais_proximo(
            dados.get("snapshots", []), simbolo, entrada_ts)
        # Contexto de saida RECONSTRUIDO (poll de 5 min; erro ±5 min):
        # snapshot mais proximo da saida + leitura REST atual.
        snap_s = snapshot_mais_proximo(
            dados.get("snapshots", []), simbolo, saida_ts,
            janela_seg=JANELA_SAIDA_SEG)
        if snap_s is None:
            snap_s = self._snapshot(simbolo, agora)
        swing_e = self._swing_proximo(dados, simbolo, entrada_ts)
        swing_s = self._swing_proximo(dados, simbolo, saida_ts)
        # D2 (correcao pre-segunda-implantacao): book_imbalance_entrada
        # = None. Na Fase A nao ha fonte honesta para o livro NO MOMENTO
        # DA ENTRADA: nao existe ring buffer de depth e os snapshots nao
        # guardam imbalance — a leitura ao vivo aqui seria o livro do
        # ciclo que detecta o fechamento (ate 5 min DEPOIS da saida),
        # nao o da entrada. Campo sem fonte vira None (padrao do
        # modulo); preencher de verdade fica para a Fase B / ring
        # buffer (decisao separada).
        return montar_estudo_trade(
            trade, snap_e, snap_s, swing_e, swing_s,
            book_imbalance_entrada=None)

    def _swing_proximo(self, dados, simbolo, ts_epoch, janela_seg=1800):
        melhor = None
        for s in dados.get("swings", []):
            if not isinstance(s, dict):
                continue  # entrada corrompida no B2: ignora, nao derruba o ciclo
            if s.get("simbolo") != simbolo:
                continue
            ts_fim = _para_epoch(s.get("ts_fim"))
            if ts_fim is None:
                continue
            if abs(ts_fim - ts_epoch) <= janela_seg:
                if melhor is None or ts_fim > _para_epoch(melhor.get("ts_fim")):
                    melhor = s
        if melhor is None:
            return None
        return {"direcao": melhor.get("direcao"),
                "amplitude_pct": melhor.get("amplitude_pct"),
                "duracao_min": melhor.get("duracao_min")}

    def _detectar_swings(self, simbolo, dados, agora):
        """Swings a partir da serie 1m: WS quando ha dados, senao
        klines 1m via REST (limit 120). Deduplica por ts_inicio."""
        serie = []
        if self.estado_ws is not None:
            serie = self.estado_ws.serie_1m(simbolo)
        if len(serie) < 16:
            k = buscar_klines_com_ts(self.http_get, simbolo, "1m", 120)
            if k:
                serie = [(ts / 1000.0, close) for ts, close, _v in k]
        if len(serie) < 16:
            return 0
        novos = detectar_swings_em_serie(serie, simbolo)
        existentes = {(s.get("simbolo"), s.get("ts_inicio"))
                      for s in dados.get("swings", [])
                      if isinstance(s, dict)}
        n = 0
        for sw in novos:
            chave = (sw["simbolo"], sw["ts_inicio"])
            if chave in existentes:
                continue
            dados["swings"].append({
                "ts_inicio": sw["ts_inicio"],
                "ts_fim": sw["ts_fim"],
                "simbolo": sw["simbolo"],
                "direcao": sw["direcao"],
                "amplitude_pct": sw["amplitude_pct"],
                "duracao_min": sw["duracao_min"],
                "vol_ratio_medio": None,
                "padrao": "swing",
                "trade_afetado": None,
            })
            existentes.add(chave)
            n += 1
        return n

    # -- Fase B: tick rapido (20 s) -------------------------------------
    def tick_fase_b(self, agora=None):
        """1 tick da Fase B: le o estado do trader, detecta aberturas/
        fechamentos, amostra o preco ao vivo das posicoes abertas e
        mantem posicoes_abertas.json (max. 1 escrita/60 s + imediata em
        eventos). Devolve dict com o que foi feito. Nunca levanta:
        qualquer excecao dentro do tick vira ``erro_tick=True`` (com
        traceback no log) e o proximo tick continua."""
        try:
            return self._tick_fase_b_impl(agora)
        except Exception:
            tb = traceback.format_exc()
            self.log("monitor tick fase B erro:\n%s" % tb)
            self._registrar_erro("tick_fase_b", tb)
            self.ticks_fase_b += 1
            return {"tick": self.ticks_fase_b, "aberturas": [],
                    "fechamentos": [], "eventos": 0, "amostras": 0,
                    "salvou_vivo": False, "erro_b2": False,
                    "estado_b2_ok": self._estado_b2_ok, "erro_tick": True}

    def _tick_fase_b_impl(self, agora=None):
        """Corpo do tick (ver ``tick_fase_b``)."""
        agora = _para_ts(agora) if agora is not None else self.agora_fn()
        # REGRA B2 (E-08): TTLs do portao (fail-open: sem o modulo, valem os literais).
        try:
            from zeus_b2_regra import ttl_leitura as _ttl_leitura
        except Exception:
            _ttl_leitura = None
        feito = {"tick": self.ticks_fase_b + 1, "aberturas": [],
                 "fechamentos": [], "eventos": 0, "amostras": 0,
                 "salvou_vivo": False, "erro_b2": False,
                 "estado_b2_ok": True}
        if not self.fase_b:
            return feito
        # 1) Arquivo vivo (1a vez: carrega do B2 — o restart no meio da
        # posicao retoma o registro sem duplicar).
        if self._vivo is None:
            vivo, erro = carregar_vivo(self.b2_get, self.b2_existe)
            if erro or vivo is None:
                feito["erro_b2"] = True
                self.ticks_fase_b += 1
                feito["tick"] = self.ticks_fase_b
                return feito
            self._vivo = vivo
            self._vivo_ok = True
        # 2) Estado do trader (fail-closed: erro = mantem o ultimo
        # registro, sinaliza, e so amostra preco — sem detectar nada).
        # REGRA B2 (E-08): cache com TTL — 300 s, 60 s com posicao aberta.
        estado = None
        estado_ok = True
        _pos_aberta = bool(self._vivo and self._vivo.get("posicoes"))
        _ttl_estado = (_b2_ttl_monitor(CHAVE_ESTADO, posicao_aberta=_pos_aberta)
                       if _ttl_leitura is not None else (60 if _pos_aberta else 300))
        if (self._estado_cache.get("valor") is not None
                and agora - self._estado_cache.get("ts", 0) < _ttl_estado):
            estado = self._estado_cache["valor"]
        else:
            try:
                estado = self.b2_get(CHAVE_ESTADO)
                self._estado_cache = {"ts": agora, "valor": estado}
            except Exception:
                estado_ok = False
        if estado is not None and not isinstance(estado, dict):
            estado_ok = False
            estado = None
        self._estado_b2_ok = estado_ok
        feito["estado_b2_ok"] = estado_ok
        self._vivo["estado_b2_ok"] = estado_ok
        # 3) Historico (para fechar por historico e preencher liquido).
        # REGRA B2 (E-08): cache com TTL 900 s; baixa imediato quando o
        # estado indica que uma posicao fechou (o vivo acompanhava um
        # simbolo que sumiu do estado).
        historico = None
        _simbolos_vivo = {p.get("simbolo") for p in (self._vivo.get("posicoes") or [])
                          if isinstance(p, dict)}
        _simbolos_estado = (set(simbolos_com_entrada(estado))
                            if estado is not None else set())
        _fechou = bool(_simbolos_vivo - _simbolos_estado) and estado is not None
        _ttl_hist = (_b2_ttl_monitor(CHAVE_HISTORICO)
                     if _ttl_leitura is not None else 900)
        if (self._historico_cache.get("valor") is not None
                and not _fechou
                and agora - self._historico_cache.get("ts", 0) < _ttl_hist):
            historico = self._historico_cache["valor"]
        else:
            try:
                historico = self.b2_get(CHAVE_HISTORICO)
                self._historico_cache = {"ts": agora, "valor": historico}
            except Exception:
                historico = None
        if isinstance(historico, dict):
            historico = historico.get("trades") or historico.get("historico") or []
        if not isinstance(historico, list):
            historico = None
        # 4) Detectar aberturas/fechamentos e amostrar.
        evento_agora = False
        posicoes = self._vivo.get("posicoes", [])
        if not isinstance(posicoes, list):
            posicoes = []
            self._vivo["posicoes"] = posicoes
        # filtra IN PLACE (mesma lista): _finalizar_registro remove
        # posicoes desta lista — uma copia quebraria a remocao
        posicoes[:] = [p for p in posicoes
                       if isinstance(p, dict)
                       and isinstance(p.get("simbolo"), str)]
        por_simbolo = {p.get("simbolo"): p for p in posicoes}
        simbolos = set(por_simbolo)
        if estado_ok and estado is not None:
            simbolos |= set(simbolos_com_entrada(estado))
        for simbolo in sorted(simbolos):
            reg = ler_posicao_estado(estado, simbolo) if estado_ok else None
            pos = por_simbolo.get(simbolo)
            if reg is not None and posicao_aberta(reg):
                if pos is None:
                    pos = nova_posicao_acompanhada(reg, agora)
                    posicoes.append(pos)
                    por_simbolo[simbolo] = pos
                    feito["aberturas"].append(simbolo)
                    evento_agora = True
                elif abs((_para_epoch(pos.get("entrada_ts")) or 0)
                         - reg["entrada_ts"]) > 1:
                    # entrada nova no mesmo simbolo sem fechamento
                    # observado (ex.: monitor parado no fechamento):
                    # finaliza o registro antigo como nao observado.
                    self._finalizar_registro(
                        pos, motivo_saida="fechamento_nao_observado",
                        saida_ts=_para_epoch(pos.get("ultima_amostra_ts")) or agora,
                        historico=historico, agora=agora)
                    feito["fechamentos"].append(simbolo)
                    evento_agora = True
                    pos = nova_posicao_acompanhada(reg, agora)
                    posicoes.append(pos)
                    por_simbolo[simbolo] = pos
                    feito["aberturas"].append(simbolo)
                n_ev = self._atualizar_estado_posicao(pos, reg, agora)
                feito["eventos"] += n_ev
                evento_agora = evento_agora or n_ev > 0
            elif reg is not None and pos is not None:
                # prova positiva de fechamento pelo estado
                trade_hist = (casar_historico(
                    historico, simbolo,
                    _para_epoch(pos.get("entrada_ts")) or reg["entrada_ts"])
                    if historico else None)
                motivo = ((trade_hist or {}).get("motivo_saida")
                          or reg.get("ultimo_motivo_saida"))
                self._finalizar_registro(
                    pos, motivo_saida=motivo,
                    saida_ts=reg.get("ultima_ordem_ts") or agora,
                    liquido=(trade_hist or {}).get("liquido"),
                    trade_id=(trade_hist or {}).get("id"),
                    historico=historico, agora=agora)
                feito["fechamentos"].append(simbolo)
                evento_agora = True
                pos = None
            elif reg is None and pos is not None and historico:
                # sem chaves de entrada no estado: so o historico prova
                trade_hist = casar_historico(
                    historico, simbolo, _para_epoch(pos.get("entrada_ts")) or 0)
                if trade_hist is not None:
                    self._finalizar_registro(
                        pos, motivo_saida=trade_hist.get("motivo_saida"),
                        saida_ts=_para_epoch(trade_hist.get("saida_ts")) or agora,
                        liquido=trade_hist.get("liquido"),
                        trade_id=trade_hist.get("id"),
                        historico=historico, agora=agora)
                    feito["fechamentos"].append(simbolo)
                    evento_agora = True
                    pos = None
            # 5) Amostra de preco da posicao aberta (mesmo com o estado
            # ilegivel: o preco continua sendo acompanhado).
            if pos is not None and any(p is pos for p in posicoes):
                self._amostrar_posicao(pos, agora)
                feito["amostras"] += 1
        self._vivo["posicoes"] = posicoes
        # 6) Retro-preencher liquido/trade_id dos acompanhamentos que
        # fecharam antes do historico trazer o trade (no max. 1x/60 s).
        if historico and self._retro_pendente \
                and agora - self._ultimo_retro_ts >= 60:
            self._ultimo_retro_ts = agora
            res = self._retro_preencher(historico, agora)
            if res is False:
                self._retro_pendente = False
        # 7) Salvar o vivo (max. 1x/60 s + imediato em eventos).
        if self._vivo_ok:
            if evento_agora or agora - self._ultimo_save_vivo >= SAVE_VIVO_SEG:
                feito["salvou_vivo"] = self._salvar_vivo(agora)
        self.ticks_fase_b += 1
        feito["tick"] = self.ticks_fase_b
        return feito

    def _atualizar_estado_posicao(self, pos, reg, agora):
        """Compara o estado novo com o registro; devolve nº de eventos
        novos (degrau, BE, parcial). O stop/degrau do registro passam a
        ser os do estado."""
        n = 0
        degrau_novo = int(reg.get("degrau") or 0)
        if degrau_novo > (pos.get("degrau") or 0):
            pos.setdefault("eventos", []).append({
                "ts": _iso(agora), "tipo": "degrau", "nivel": degrau_novo,
                "detalhe": "degrau %d armado (stop %s USDT)" % (
                    degrau_novo, _fmt_num(reg.get("stop_liquido_atual")))})
            n += 1
        pos["degrau"] = degrau_novo
        if be_armado_por_estado(reg.get("stop_liquido_atual"),
                                reg.get("degrau")) and not pos.get("be_armado"):
            pos["be_armado"] = True
            pos["be_trava_usdt"] = reg.get("stop_liquido_atual")
            pos["be_armado_ts"] = _iso(agora)
            pos.setdefault("eventos", []).append({
                "ts": _iso(agora), "tipo": "be_armado",
                "detalhe": "trava de empate armada (stop %s USDT)" % (
                    _fmt_num(reg.get("stop_liquido_atual")))})
            n += 1
        if reg.get("parcial_50_feita") and not pos.get("parcial_50_feita"):
            pos["parcial_50_feita"] = True
            pos.setdefault("eventos", []).append({
                "ts": _iso(agora), "tipo": "parcial_50",
                "detalhe": "parcial 50%% realizada (fator restante %s)" % (
                    _fmt_num(reg.get("parcial_fator")))})
            n += 1
        pos["parcial_fator"] = reg.get("parcial_fator")
        pos["stop_liquido_atual"] = reg.get("stop_liquido_atual")
        if len(pos.get("eventos", [])) > MAX_EVENTOS_POSICAO:
            pos["eventos"] = pos["eventos"][-MAX_EVENTOS_POSICAO:]
        return n

    def _amostrar_posicao(self, pos, agora):
        """1 amostra do tick: mark (WS fresco < 5 s ou REST), PnL% (+
        margem 2x rotulada), degrau/stop do registro, funding (cache
        15 min), spread se disponivel. Sem preco, os campos de PnL
        ficam None (nunca inventados)."""
        mark, fonte, funding, spread = self._preco_ao_vivo(pos["simbolo"], agora)
        pnl_pct, pnl_marg = calcular_pnl_pct(pos.get("lado"),
                                             pos.get("entrada_preco"), mark)
        amostra = {
            "ts": _iso(agora),
            "mark": round(mark, 4) if mark else None,
            "fonte": fonte,
            "pnl_pct": round(pnl_pct, 3) if pnl_pct is not None else None,
            "pnl_margem_pct": round(pnl_marg, 3) if pnl_marg is not None else None,
            "degrau": pos.get("degrau") or 0,
            "stop_liquido_atual": pos.get("stop_liquido_atual"),
            "funding_pct": round(funding, 4) if funding is not None else None,
            "spread_pct": round(spread, 4) if spread is not None else None,
            "estado_ok": bool(self._estado_b2_ok),
        }
        pos.setdefault("amostras", []).append(amostra)
        if len(pos["amostras"]) > AMOSTRAS_MAX:
            pos["amostras"] = downsample_amostras(pos["amostras"])
        if mark is not None:
            pos["ultimo_mark"] = round(mark, 4)
            pos["pnl_pct"] = amostra["pnl_pct"]
            pos["pnl_margem_pct"] = amostra["pnl_margem_pct"]
            pos["ultima_amostra_com_preco_ts"] = _iso(agora)
        pos["ultima_amostra_ts"] = _iso(agora)
        return amostra

    def _preco_ao_vivo(self, simbolo, agora):
        """(mark, fonte, funding_pct, spread_pct). WS markPrice@1s fresco
        (< 5 s) para simbolos em PARES; senao REST premiumIndex (mark +
        funding, peso 1). Simbolos fora de PARES vao SO por REST — o WS
        do monitor so assina PARES (o leque pode trazer qualquer moeda).
        Funding em cache de 15 min quando o preco vem do WS."""
        mark = fonte = None
        if simbolo in self.pares and self.estado_ws is not None:
            mark, fresco = self.estado_ws.mark_price_fresco(simbolo, agora)
            if fresco and mark:
                fonte = "ws"
            else:
                mark = None
        funding = None
        cache = self._funding_cache.get(simbolo)
        if cache and agora - cache[0] <= FUNDING_CACHE_SEG:
            funding = cache[1]
        spread = None
        if self.estado_ws is not None:
            spread, _fresco = self.estado_ws.spread_fresco(simbolo, agora)
        if fonte != "ws" or funding is None:
            f2, _prox, mp = buscar_premium_index(self.http_get, simbolo)
            if funding is None and f2 is not None:
                funding = f2
                self._funding_cache[simbolo] = (agora, f2)
            if fonte != "ws" and mp:
                mark, fonte = mp, "rest"
        return mark, fonte, funding, spread

    def _finalizar_registro(self, pos, motivo_saida=None, saida_ts=None,
                            liquido=None, trade_id=None, historico=None,
                            agora=None):
        """Tira a posicao do arquivo vivo e enfileira o resumo para
        ``acompanhamentos`` (a gravacao em estudos_mercado.json tenta
        agora e, se falhar, fica pendente para os proximos ticks)."""
        vivo_pos = self._vivo.get("posicoes", []) if self._vivo else []
        if any(p is pos for p in vivo_pos):
            vivo_pos.remove(pos)
        entrada_ts = _para_epoch(pos.get("entrada_ts")) or 0
        if (liquido is None or trade_id is None) and historico:
            trade_hist = casar_historico(historico, pos.get("simbolo"), entrada_ts)
            if trade_hist is not None:
                if liquido is None:
                    liquido = trade_hist.get("liquido")
                if trade_id is None:
                    trade_id = trade_hist.get("id")
                if motivo_saida in (None, "fechamento_nao_observado"):
                    motivo_saida = trade_hist.get("motivo_saida") or motivo_saida
        resumo = finalizar_acompanhamento(pos, motivo_saida=motivo_saida,
                                          liquido=liquido, trade_id=trade_id,
                                          saida_ts=saida_ts, agora=agora)
        self._acompanhamentos_pendentes.append(resumo)
        if resumo.get("trade_id") is None:
            self._retro_pendente = True
        self._gravar_acompanhamentos_pendentes(agora)
        return resumo

    def _gravar_acompanhamentos_pendentes(self, agora=None):
        """Anexa os resumos pendentes a estudos_mercado.json (fail-closed:
        erro de leitura/escrita = tenta de novo no proximo tick)."""
        if not self._acompanhamentos_pendentes:
            return False
        try:
            dados, erro = carregar_estudos(self.b2_get, self.b2_existe)
        except Exception:
            return False
        if erro or dados is None:
            return False
        dados.setdefault("acompanhamentos", [])
        vistos = {(a.get("simbolo"), a.get("entrada_ts"))
                  for a in dados["acompanhamentos"]
                  if isinstance(a, dict)}
        for resumo in self._acompanhamentos_pendentes:
            chave = (resumo.get("simbolo"), resumo.get("entrada_ts"))
            if chave in vistos:
                continue
            dados["acompanhamentos"].append(resumo)
            vistos.add(chave)
        ok = salvar_estudos(self.b2_put, dados, agora)
        if ok:
            self._acompanhamentos_pendentes = []
        return ok

    def _retro_preencher(self, historico, agora=None):
        """Preenche liquido/trade_id/motivo dos acompanhamentos ja salvos
        que fecharam antes do historico trazer o trade. Devolve True
        (escreveu ou ainda ha pendentes), False (nada pendente) ou
        None (erro — tenta depois)."""
        try:
            dados, erro = carregar_estudos(self.b2_get, self.b2_existe)
        except Exception:
            return None
        if erro or dados is None:
            return None
        pendentes = [a for a in dados.get("acompanhamentos", [])
                     if isinstance(a, dict) and a.get("trade_id") is None]
        if not pendentes:
            return False
        mudou = False
        for a in pendentes:
            trade_hist = casar_historico(historico, a.get("simbolo"),
                                         _para_epoch(a.get("entrada_ts")) or 0)
            if trade_hist is None:
                continue
            a["trade_id"] = trade_hist.get("id")
            if a.get("liquido") is None:
                a["liquido"] = trade_hist.get("liquido")
            if not a.get("motivo_saida"):
                a["motivo_saida"] = trade_hist.get("motivo_saida")
            mudou = True
        if mudou:
            return salvar_estudos(self.b2_put, dados, agora) or None
        return True

    def _salvar_vivo(self, agora):
        """Escreve posicoes_abertas.json (fail-closed: nunca com erro de
        leitura pendente). Antes de estourar o teto de 100 KB, faz
        downsample das amostras antigas para 1/min."""
        if not self._vivo_ok or self._vivo is None:
            return False
        vivo = dict(self._vivo)
        vivo["estado_b2_ok"] = self._estado_b2_ok
        tentativas = 0
        while tamanho_bytes(vivo) > TETO_VIVO_BYTES and tentativas < 5:
            houve = False
            for p in vivo.get("posicoes", []):
                if len(p.get("amostras", [])) > 60:
                    p["amostras"] = downsample_amostras(p["amostras"])
                    houve = True
            tentativas += 1
            if not houve:
                break
        ok = salvar_vivo(self.b2_put, vivo, agora)
        if ok:
            self._ultimo_save_vivo = agora
        return ok

    # -- loop continuo ----------------------------------------------------
    # -- F1: health-check do cerebro (auto-heal) -------------------------
    def _b2_put_cerebro(self, chave, dados):
        """b2_put para os modulos do cerebro: aceita bytes (o padrao do
        cura/skills) e LEVANTA quando o put e recusado. O cura confia
        em 'sem excecao = ok' (o retorno bool e ignorado no _salvar);
        sem o raise, uma recusa da REGRA B2 viraria sucesso silencioso
        e a falha nunca seria registrada."""
        if isinstance(dados, (bytes, bytearray)):
            dados = json.loads(bytes(dados).decode("utf-8", "replace"))
        _ok = self.b2_put(chave, dados)
        if not _ok:
            raise RuntimeError("b2_put recusou %s" % chave)
        return _ok

    def _saude_cerebro_checar_chave(self, chave, campo, tipo_esperado=list):
        """Uma checagem do verificar_saude: a chave do cerebro existe e
        tem o formato esperado. Devolve (ok, detalhe). Nunca levanta.

        - Ausente (404) = o cerebro ainda nao escreveu: NAO e falha.
        - B2 ilegivel (outro erro) = adiado, NAO e falha do cerebro
          (a falha e do cofre; registrar falha mentiria e, sob o teto
          Classe B, proporia rollback a cada hora).
        - So JSON corrompido / formato inesperado e falha de verdade.
        """
        try:
            bruto = self.b2_get(chave)
        except FileNotFoundError:
            return True, "ausente (cerebro ainda nao escreveu)"
        except Exception as exc:
            return True, "adiado (B2 ilegivel: %s)" % str(exc)[:120]
        if bruto is None:
            return True, "ausente (cerebro ainda nao escreveu)"
        try:
            if isinstance(bruto, (bytes, bytearray)):
                bruto = bytes(bruto).decode("utf-8", "replace")
            dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
        except Exception:
            return False, "JSON corrompido"
        if not isinstance(dados, dict) or not isinstance(
                dados.get(campo), tipo_esperado):
            return False, "formato inesperado (sem %s em %s)" % (
                tipo_esperado.__name__, campo)
        return True, "ok"

    def _saude_cerebro_checar_loop(self, agora):
        """Checagem monitor_loop: < 3 erros de ciclo/tick na ultima
        hora (contados em _registrar_erro). Devolve (ok, detalhe)."""
        _n = len([t for t in self._erros_recentes if agora - t <= 3600])
        if _n < SAUDE_CEREBRO_ERROS_HORA:
            return True, "%d erro(s) de loop na ultima hora" % _n
        return False, "%d erros de loop na ultima hora (>= %d)" % (
            _n, SAUDE_CEREBRO_ERROS_HORA)

    def _github_head_sha(self):
        """(sha, idade_seg) da HEAD da main, via API publica do GitHub
        (sem auth, limite 60/h). Devolve (None, None) sem rede/auth.
        Nunca levanta."""
        try:
            dados = self.http_get(
                "https://api.github.com/repos/%s/commits/main" % GITHUB_REPO)
        except Exception:
            return None, None
        if not isinstance(dados, dict):
            return None, None
        sha = dados.get("sha") or ""
        data = ((dados.get("commit") or {}).get("committer") or {}).get("date") or ""
        idade = None
        try:
            _dt = datetime.strptime(data[:19], "%Y-%m-%dT%H:%M:%S").replace(
                tzinfo=timezone.utc)
            idade = self.agora_fn() - _dt.timestamp()
        except Exception:
            idade = None
        return (sha or None), idade

    def _saude_cerebro_registrar_versao_estavel(self, registrar_versao_estavel,
                                                versao_estavel):
        """Registra a HEAD como versao estavel dos 4 modulos do cerebro,
        quando saudavel. So 1x/6h, so se o commit tem >= 30 min (merge
        sem restart ainda nao virou deploy) e so para modulos cuja
        versao registrada mudou. Nunca levanta."""
        agora = self.agora_fn()
        if agora - self._ultima_versao_estavel_ts < VERSAO_ESTAVEL_INTERVALO_SEG:
            return
        sha, idade = self._github_head_sha()
        if not sha:
            return
        if idade is not None and idade < VERSAO_ESTAVEL_IDADE_MIN_SEG:
            return  # HEAD muito fresca: pode ser merge ainda sem restart
        self._ultima_versao_estavel_ts = agora
        self._ultimo_head_sha = sha
        for modulo in MODULOS_CEREBRO:
            try:
                if versao_estavel(self.b2_get, modulo) == sha:
                    continue
                registrar_versao_estavel(self.b2_get, self._b2_put_cerebro,
                                         modulo, sha)
            except Exception:
                pass

    def _saude_cerebro_ler_propostas(self):
        """Lista de propostas em memoria/propostas.json (B2), ou [].
        None quando o B2 esta ilegivel (o dedup nao pode afirmar nada).
        Nunca levanta."""
        try:
            bruto = self.b2_get(CHAVE_PROPOSTAS)
        except FileNotFoundError:
            return []
        except Exception:
            return None
        if bruto is None:
            return []
        try:
            if isinstance(bruto, (bytes, bytearray)):
                bruto = bytes(bruto).decode("utf-8", "replace")
            dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
        except Exception:
            return None
        if not isinstance(dados, dict):
            return None
        _lista = dados.get("propostas")
        return _lista if isinstance(_lista, list) else None

    def _saude_cerebro_propor_rollback(self, gate, modulo, arquivo, decisao):
        """Propoe o rollback de um modulo pelo gate. Devolve o id da
        proposta ou None. Nunca levanta e nunca aplica nada: a proposta
        fica pendente em memoria/propostas.json (B2) e o bot a envia ao
        Telegram (hunk F1b); so CONFIRMAR aplica, via orquestrador."""
        sha = decisao.get("versao_estavel") or ""
        titulo = "Rollback cerebro: %s -> %s" % (modulo, (sha or "?")[:7])
        # Dedup: ja existe pendente igual? (mesmo titulo)
        try:
            _lista = self._saude_cerebro_ler_propostas()
            for _p in (_lista or []):
                if (isinstance(_p, dict) and _p.get("status") == "pendente"
                        and _p.get("titulo") == titulo):
                    self.log("monitor saude cerebro: rollback de %s ja "
                             "proposto (%s)" % (modulo, _p.get("id")))
                    return _p.get("id")
        except Exception:
            pass
        # Conteudo estavel do modulo, no SHA conhecido (GitHub raw,
        # publico, sem auth). Sem ele, nao ha o que reverter.
        conteudo = None
        if sha:
            conteudo = self.http_get_texto(
                "https://raw.githubusercontent.com/%s/%s/%s"
                % (GITHUB_REPO, sha, arquivo))
        if not conteudo:
            self.log("monitor saude cerebro: sem conteudo estavel de %s "
                     "em %s — rollback nao proposto"
                     % (arquivo, (sha or "?")[:7]))
            return None
        try:
            import ast as _ast
            _ast.parse(conteudo)
        except Exception:
            self.log("monitor saude cerebro: conteudo estavel de %s "
                     "invalido — rollback nao proposto" % arquivo)
            return None
        _orc = _OrquestradorB2Minimo(self.b2_get, self.b2_put, self.log)
        try:
            _res = gate.propor_mudanca(
                _orc, titulo,
                ("Auto-heal do cerebro: %s. %s"
                 % (modulo, decisao.get("motivo") or "")),
                [{"path": arquivo, "acao": "modificar",
                  "conteudo": conteudo}],
                tipo="cerebro/rollback", antes=None, enviar=True)
        except Exception as exc:
            self.log("monitor saude cerebro: propor rollback falhou: %s" % exc)
            return None
        if not _res.get("ok"):
            self.log("monitor saude cerebro: rollback nao proposto: %s"
                     % (_res.get("erro") or "?"))
            return None
        # O gate engole a falha do segundo save: verifica se a proposta
        # aterrissou no B2 com o tipo certo (senao o bot nunca a envia).
        try:
            _lista = self._saude_cerebro_ler_propostas()
            _ok = any(isinstance(_p, dict)
                      and _p.get("id") == _res.get("proposta_id")
                      and _p.get("tipo") == "cerebro/rollback"
                      for _p in (_lista or []))
        except Exception:
            _ok = False
        if not _ok:
            self.log("monitor saude cerebro: proposta %s nao confirmada "
                     "no B2 — rollback nao proposto"
                     % _res.get("proposta_id"))
            return None
        self.log("monitor saude cerebro: rollback de %s proposto (%s, "
                 "enviada=%s)" % (modulo, _res.get("proposta_id"),
                                  _res.get("enviada")))
        return _res.get("proposta_id")

    def _verificar_saude_cerebro(self, agora=None):
        """Health-check do cerebro (F1), 1x/hora. Devolve dict com o
        resultado ou None quando adiado/indisponivel. Nunca levanta e
        nunca bloqueia o loop: qualquer erro interno vira log + None.

        - Import tolerante do cerebro (ausente = indisponivel, o
          monitor segue como antes).
        - Checagens: as 4 chaves do cerebro legiveis e bem-formadas +
          loop do monitor com < 3 erros/hora.
        - Saudavel (tudo ok): registra a HEAD como versao estavel
          (1x/6h, so se o commit tem >= 30 min).
        - Falha: registra no anel de falhas; se avaliar_rollback
          recomendar (>= 3 falhas em 4h + versao estavel conhecida),
          propoe o rollback pelo gate (proposta em B2, nunca
          automatico; o bot envia ao Telegram — hunk F1b).
        """
        try:
            return self._verificar_saude_cerebro_impl(agora)
        except Exception:
            tb = traceback.format_exc()
            try:
                self.log("monitor saude cerebro erro:\n%s" % tb)
            except Exception:
                pass
            return None

    def _verificar_saude_cerebro_impl(self, agora=None):
        agora = agora if agora is not None else self.agora_fn()
        if agora - self._ultima_saude_cerebro_ts < SAUDE_CEREBRO_INTERVALO_SEG:
            return None  # throttle: 1x/hora
        self._ultima_saude_cerebro_ts = agora
        try:
            from zeus_cerebro_cura import (
                verificar_saude, registrar_falha, avaliar_rollback,
                registrar_versao_estavel, versao_estavel)
            import zeus_cerebro_gate as _gate
        except Exception:
            self.log("monitor saude cerebro: modulo do cerebro ausente "
                     "(indisponivel, monitor segue)")
            return {"ok": None, "motivo": "cerebro indisponivel"}
        checagens = {}
        for modulo, (chave, campo, tipo, _arq) in MODULOS_CEREBRO.items():
            checagens[modulo] = (
                lambda chave=chave, campo=campo, tipo=tipo:
                self._saude_cerebro_checar_chave(chave, campo, tipo))
        checagens["monitor_loop"] = (
            lambda: self._saude_cerebro_checar_loop(agora))
        saude = verificar_saude(checagens)
        if saude.get("ok"):
            self._saude_cerebro_registrar_versao_estavel(
                registrar_versao_estavel, versao_estavel)
            return {"ok": True, "modulos": saude.get("modulos") or {}}
        # Falha: registra cada modulo com falha no anel.
        for nome, res in (saude.get("modulos") or {}).items():
            if res.get("ok"):
                continue
            try:
                registrar_falha(self.b2_get, self._b2_put_cerebro, nome,
                                res.get("erro") or "falha")
            except Exception:
                pass
        # Rollback: so para modulos com arquivo estavel conhecido.
        propostas = []
        for nome, res in (saude.get("modulos") or {}).items():
            if res.get("ok"):
                continue
            _arq = MODULOS_CEREBRO.get(nome)
            if not _arq:
                continue  # monitor_loop: registra, nao propoe rollback
            try:
                decisao = avaliar_rollback(
                    self.b2_get, nome,
                    janela_seg=SAUDE_CEREBRO_JANELA_ROLLBACK_SEG, limiar=3)
            except Exception:
                continue
            if not decisao.get("recomendar"):
                continue
            _prop = self._saude_cerebro_propor_rollback(
                _gate, nome, _arq[3], decisao)
            if _prop:
                propostas.append(_prop)
        return {"ok": False, "modulos": saude.get("modulos") or {},
                "propostas": propostas}

    def rodar(self, max_ciclos=None):
        """Loop 24h: tick rapido da Fase B a cada tick_seg (20 s padrao)
        + ciclo da Fase A a cada POLL_SEG (a cada 15 ticks nos padroes).
        Para com parar() ou com max_ciclos (testes: nº de ciclos da
        Fase A). Excecao dentro de um tick/ciclo e logada COM traceback
        e o loop continua — so KeyboardInterrupt (ou parada explicita)
        encerra o processo. A partida do WebSocket tambem nao derruba
        o loop: se falhar, o monitor segue em modo REST."""
        try:
            self.iniciar_ws()
        except Exception:
            tb = traceback.format_exc()
            self.log("monitor WS nao iniciou (segue em REST):\n%s" % tb)
            self._registrar_erro("iniciar_ws", tb)
        self._ultimo_ciclo_ts = 0.0
        while not self._parar.is_set():
            agora = self.agora_fn()
            try:
                if self.fase_b:
                    feito_b = self.tick_fase_b(agora)
                    if (feito_b.get("aberturas") or feito_b.get("fechamentos")
                            or feito_b.get("eventos")):
                        self.log("monitor fase B: %s" % feito_b)
                    elif feito_b.get("erro_b2"):
                        self.log("monitor fase B: erro B2 (mantem o ultimo registro)")
                if agora - self._ultimo_ciclo_ts >= POLL_SEG:
                    self._ultimo_ciclo_ts = agora
                    feito = self.ciclo()
                    self.log("monitor ciclo %s: %s" % (feito["ciclo"], feito))
                    # CEREBRO (F1) — health-check do cerebro 1x/hora, apos
                    # o ciclo da Fase A. Nunca levanta nem bloqueia o tick.
                    self._verificar_saude_cerebro(agora)
            except Exception:
                tb = traceback.format_exc()
                self.log("monitor erro:\n%s" % tb)
                self._registrar_erro("rodar", tb)
            if max_ciclos is not None and self.ciclos >= max_ciclos:
                break
            try:
                self._parar.wait(self.tick_seg if self.fase_b else POLL_SEG)
            except Exception:
                pass


def rodar_monitor(b2_get, b2_existe, b2_put, http_get=None, usar_ws=True,
                  max_ciclos=None, log=None, fase_b=True,
                  tick_seg=TICK_FASE_B_SEG, ao_erro=None):
    """Atalho: cria o MonitorAoVivo e roda o loop. Para testes."""
    monitor = MonitorAoVivo(b2_get, b2_existe, b2_put, http_get=http_get,
                            usar_ws=usar_ws, log=log, fase_b=fase_b,
                            tick_seg=tick_seg, ao_erro=ao_erro)
    try:
        monitor.rodar(max_ciclos=max_ciclos)
    finally:
        monitor.parar()
    return monitor


# ---------------------------------------------------------------------------
# Autoteste (padrao dos modulos de agentes): mocks de B2/HTTP/WS, sem
# rede e sem segredo. Roda com: python agentes/zeus_monitor_ao_vivo.py
# ---------------------------------------------------------------------------

def _autoteste():
    import unittest

    AGORA = datetime(2026, 12, 8, 12, 0, tzinfo=BRASILIA)
    AGORA_TS = AGORA.timestamp()

    class _B2Fake:
        """B2 em memoria. get devolve o objeto; put grava."""
        def __init__(self, arquivos=None, falhar_leitura=False):
            self.arquivos = dict(arquivos or {})
            self.falhar_leitura = falhar_leitura
            self.puts = []

        def get(self, chave):
            if self.falhar_leitura:
                raise RuntimeError("B2 fora do ar (mock)")
            return self.arquivos.get(chave)

        def existe(self, chave):
            if self.falhar_leitura:
                raise RuntimeError("B2 fora do ar (mock)")
            return chave in self.arquivos

        def put(self, chave, dados):
            self.puts.append(chave)
            self.arquivos[chave] = dados
            return True

    def _klines(n, preco0, passo=1.0, vol=10.0):
        """n candles fechados + 1 em formacao (descartado)."""
        out = []
        for i in range(n + 1):
            p = preco0 + i * passo
            out.append([0, p - 1, p + 1, p - 2, p, vol])
        return out

    class _HTTPFake:
        """Binance publica falsa: klines estaveis + funding/OI/spread."""
        def __init__(self, preco=None):
            self.preco = preco or {"BTCUSDT": 91234.5, "ETHUSDT": 3200.0,
                                   "SOLUSDT": 210.0, "BNBUSDT": 640.0}
            self.chamadas = []

        def __call__(self, url, params=None, timeout=None):
            self.chamadas.append((url, params or {}))
            simbolo = (params or {}).get("symbol", "BTCUSDT")
            base = self.preco.get(simbolo, 100.0)
            if url.endswith("/fapi/v1/klines"):
                intervalo = (params or {}).get("interval")
                limite = int((params or {}).get("limit", 100))
                if intervalo == "1h":
                    return _klines(min(limite, 260), base, passo=0.5)
                if intervalo == "1m":
                    return [[int((AGORA_TS - (limite - i) * 60) * 1000),
                             base, base + 1, base - 1, base, 10.0]
                            for i in range(limite + 1)]
                return _klines(min(limite, 100), base, passo=1.0)
            if url.endswith("/fapi/v1/premiumIndex"):
                return {"lastFundingRate": "0.0001",
                        "nextFundingTime": int((AGORA_TS + 3600) * 1000),
                        "markPrice": str(base)}
            if url.endswith("/fapi/v1/ticker/bookTicker"):
                return {"bidPrice": str(base - 0.5), "askPrice": str(base + 0.5)}
            if url.endswith("/fapi/v1/depth"):
                return {"bids": [[str(base - 1), "10"], [str(base - 2), "5"]],
                        "asks": [[str(base + 1), "8"], [str(base + 2), "4"]]}
            if url.endswith("/fapi/v1/openInterest"):
                # formato REAL: sem markPrice (a API nunca o devolve)
                return {"openInterest": "13500"}
            return None

    def _trade(n=1, **kw):
        t = {"id": "trade_%d" % n, "simbolo": "BTCUSDT", "lado": "LONG",
             "entrada_ts": AGORA_TS - 1800, "saida_ts": AGORA_TS - 60,
             "entrada_preco": 91234.5, "saida_preco": 91280.1,
             "motivo_saida": "BREAKEVEN_STOP", "liquido": -0.0271,
             "pico_pnl": 0.62, "piso": -0.10, "score": 2,
             "comp": {"s1": 1, "s2": 1, "s3": 0, "s4": 0},
             "vol_ratio": 1.12, "atr": 0.0019, "rsi": 58}
        t.update(kw)
        return t

    def _snap(ts, simbolo="BTCUSDT", **kw):
        s = {"ts": _iso(ts), "simbolo": simbolo, "preco": 91234.5,
             "ema9_15m": 91200.0, "ema21_15m": 91150.0,
             "ema9_1h": 91000.0, "ema21_1h": 90900.0, "ema200_1h": 91800.0,
             "rsi_15m": 58, "atr_15m_pct": 0.19, "vol_ratio": 1.12,
             "funding_pct": 0.01, "oi_usdt": 1235000000, "spread_pct": 0.014,
             "regime": "abaixo_ema200", "cruz_ema200_24h": 3}
        s.update(kw)
        return s

    class TestMonitorAoVivo(unittest.TestCase):
        # -- esquema / tamanhos (medidos; desenho §3.5/D4) --
        def test_esquema_exato_e_tamanho(self):
            snap_e = _snap(AGORA_TS - 1800)
            snap_s = _snap(AGORA_TS - 60)
            estudo = montar_estudo_trade(
                _trade(), snap_e, snap_s,
                swing_entrada={"direcao": "alta", "amplitude_pct": 0.34,
                               "duracao_min": 12},
                book_imbalance_entrada=0.18, movimento_pos_saida=0.22)
            esperado = ["trade_id", "simbolo", "lado", "entrada_ts", "saida_ts",
                        "duracao_min", "entrada_preco", "saida_preco",
                        "motivo_saida", "liquido", "pico_pnl", "piso", "score",
                        "comp", "vol_ratio", "atr", "rsi", "regime_entrada",
                        "ema200_1h_dist_pct", "cruz_ema200_24h",
                        "padrao_entrada", "swing_entrada",
                        "spread_pct_entrada", "spread_pct_saida",
                        "funding_pct_entrada", "funding_pct_saida",
                        "oi_entrada", "oi_saida", "book_imbalance_entrada",
                        "regime_saida", "padrao_saida", "swing_saida",
                        "movimento_pos_saida_15m_pct", "status", "notas"]
            self.assertEqual(sorted(estudo.keys()), sorted(esperado))
            # tamanhos na ordem dos medidos no desenho (978 B compacto /
            # 1.059 B padrao p/ trade; 319/350 snapshot; 251/268 swing)
            self.assertLessEqual(tamanho_bytes(estudo, compacto=True), 1400)
            self.assertLessEqual(tamanho_bytes(snap_e, compacto=True), 600)
            swing = {"ts_inicio": _iso(AGORA_TS - 720),
                     "ts_fim": _iso(AGORA_TS), "simbolo": "BTCUSDT",
                     "direcao": "alta", "amplitude_pct": 0.34,
                     "duracao_min": 12, "vol_ratio_medio": 1.35,
                     "padrao": "cruzamento_ema9_21_15m",
                     "trade_afetado": "trade_1"}
            self.assertLessEqual(tamanho_bytes(swing, compacto=True), 600)
            self.assertEqual(estudo["duracao_min"], 29)
            self.assertEqual(estudo["padrao_saida"], "reversao_pos_be")
            self.assertEqual(estudo["status"], "observacao")

        def test_sem_snapshot_nao_inventa(self):
            estudo = montar_estudo_trade(_trade())
            self.assertIsNone(estudo["regime_entrada"])
            self.assertIsNone(estudo["spread_pct_entrada"])
            self.assertEqual(estudo["padrao_entrada"], "nenhum")
            self.assertIn("Sem snapshot", estudo["notas"])

        # -- D1: OI em USDT via markPrice do premiumIndex --
        def test_oi_em_usdt_d1(self):
            http = _HTTPFake()
            # formato REAL de /fapi/v1/openInterest: sem markPrice —
            # o valor vem do premiumIndex (13500 * 91234.5 USDT)
            oi = buscar_open_interest(http, "BTCUSDT")
            self.assertAlmostEqual(oi, 13500 * 91234.5, places=1)
            # com markPrice explicito (o que montar_snapshot passa)
            oi2 = buscar_open_interest(http, "BTCUSDT", mark_price=100000.0)
            self.assertAlmostEqual(oi2, 13500 * 100000.0, places=1)
            # sem markPrice em lugar nenhum -> None (nunca o valor cru
            # em unidades-base rotulado como USDT)
            def http_sem_mark(url, params=None, timeout=None):
                if url.endswith("/fapi/v1/openInterest"):
                    return {"openInterest": "13500"}
                if url.endswith("/fapi/v1/premiumIndex"):
                    return {"lastFundingRate": "0.0001",
                            "nextFundingTime": int((AGORA_TS + 3600) * 1000)}
                return None
            self.assertIsNone(buscar_open_interest(http_sem_mark, "BTCUSDT"))
            # snapshot carrega o OI em USDT (nao em unidades-base)
            snap = montar_snapshot(_HTTPFake(), "BTCUSDT")
            self.assertEqual(snap["oi_usdt"], int(13500 * 91234.5))

        # -- D2: imbalance de entrada = None na Fase A --
        def test_imbalance_entrada_none_d2(self):
            # o helper continua funcionando (para a Fase B), mas o
            # estudo nao usa a leitura ao vivo do ciclo de deteccao
            http = _HTTPFake()
            imb = buscar_depth_imbalance(http, "BTCUSDT")
            self.assertIsNotNone(imb)
            self.assertGreater(imb, -1.0)
            self.assertLess(imb, 1.0)
            b2 = _B2Fake({CHAVE_HISTORICO: [_trade(1)]})
            http2 = _HTTPFake()  # http novo: so as chamadas do ciclo contam
            monitor = MonitorAoVivo(b2.get, b2.existe, b2.put,
                                    http_get=http2, usar_ws=False,
                                    agora_fn=lambda: AGORA_TS,
                                    dormir=lambda s: None)
            feito = monitor.ciclo()
            self.assertEqual(feito["novos_estudos"], 1)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            estudo = dados["estudos_trade"][0]
            self.assertIsNone(estudo["book_imbalance_entrada"])
            # nenhuma chamada de depth no ciclo (nada de livro ao vivo)
            self.assertFalse(any(u.endswith("/fapi/v1/depth")
                                 for u, _p in http2.chamadas))

        # -- indicadores (mesmas formulas do trader) --
        def test_indicadores(self):
            self.assertAlmostEqual(_ema([1, 2, 3, 4, 5], 2), 4.5, places=1)
            self.assertIsNone(_rsi([100.0] * 5))
            self.assertAlmostEqual(_rsi([100.0] * 20), 100.0)
            serie = [100.0] * 224 + [101.0] * 24
            ema200, cruz = _ema200_e_cruzamentos(serie)
            self.assertIsNotNone(ema200)
            self.assertEqual(regime_de(101.0, ema200, 0), "acima_ema200")
            self.assertEqual(regime_de(99.0, ema200, 0), "abaixo_ema200")
            self.assertEqual(regime_de(101.0, ema200, 5), "lateral")

        # -- swings e padroes --
        def test_swing_s1(self):
            # um salto unico de +0,35% e depois plano: exatamente 1 swing
            precos = [100.0] * 10 + [100.35] * 6
            serie = [(AGORA_TS - (15 - i) * 60, precos[i])
                     for i in range(16)]
            swings = detectar_swings_em_serie(serie, "BTCUSDT")
            self.assertEqual(len(swings), 1)
            self.assertEqual(swings[0]["direcao"], "alta")
            self.assertGreaterEqual(swings[0]["amplitude_pct"], 0.30)
            serie_plana = [(AGORA_TS - (15 - i) * 60, 100.0)
                           for i in range(16)]
            self.assertEqual(detectar_swings_em_serie(serie_plana, "BTCUSDT"), [])

        def test_classificar_padrao_prioridade(self):
            base = _snap(AGORA_TS)
            self.assertEqual(classificar_padrao(base), "nenhum")
            self.assertEqual(classificar_padrao(
                _snap(AGORA_TS, rsi_15m=80)), "rsi_extremo")
            self.assertEqual(classificar_padrao(
                _snap(AGORA_TS, vol_ratio=1.8)), "spike_volume")
            self.assertEqual(classificar_padrao(
                _snap(AGORA_TS, funding_pct=0.08)), "funding_extremo")
            self.assertEqual(classificar_padrao(
                _snap(AGORA_TS, spread_pct=0.09)), "spread_alargando")
            self.assertEqual(classificar_padrao(
                base, swing_recente={"direcao": "alta"}), "swing")

        # -- WS: roteamento R1 (nao inverter) --
        def test_ws_roteamento_r1(self):
            market = streams_ws_market()
            public = streams_ws_public()
            self.assertIn("btcusdt@kline_1m", market)
            self.assertIn("btcusdt@markPrice@1s", market)
            self.assertIn("btcusdt@aggTrade", market)
            self.assertNotIn("btcusdt@bookTicker", market)
            self.assertIn("btcusdt@bookTicker", public)
            self.assertIn("btcusdt@depth20", public)
            self.assertNotIn("btcusdt@aggTrade", public)
            self.assertTrue(url_ws_market().startswith(
                "wss://fstream.binance.com/market/stream?streams="))
            self.assertTrue(url_ws_public().startswith(
                "wss://fstream.binance.com/public/stream?streams="))
            self.assertNotIn("/stream?streams=", url_ws_market().replace(
                "market/stream", "market/XX").replace("public/stream", "public/XX")
                .replace("wss://fstream.binance.com/", ""))
            # sem rota legada em lugar nenhum
            self.assertNotIn("fstream.binance.com/stream",
                             url_ws_market() + url_ws_public())

        def test_estado_ws_mensagens(self):
            estado = EstadoWS()
            estado.ao_receber({"stream": "btcusdt@bookTicker",
                               "data": {"e": "bookTicker", "s": "BTCUSDT",
                                        "b": "91234.0", "a": "91235.0"}})
            spread, fresco = estado.spread_fresco("BTCUSDT", AGORA_TS)
            self.assertIsNotNone(spread)
            self.assertAlmostEqual(spread, 0.0011, places=3)
            estado.ao_receber({"stream": "btcusdt@kline_1m",
                               "data": {"e": "kline", "k": {
                                   "s": "BTCUSDT", "t": int(AGORA_TS * 1000),
                                   "c": "91240.0", "x": True}}})
            self.assertEqual(len(estado.serie_1m("BTCUSDT")), 1)

        # -- B2 fail-closed: ilegivel nunca sobrescreve --
        def test_b2_ilegivel_nao_sobrescreve(self):
            b2 = _B2Fake({CHAVE_ESTUDOS: {"versao": 1, "estudos_trade": []}},
                         falhar_leitura=True)
            dados, erro = carregar_estudos(b2.get, b2.existe)
            self.assertTrue(erro)
            self.assertIsNone(dados)
            self.assertEqual(b2.puts, [])

        def test_b2_ausente_e_caso_normal(self):
            b2 = _B2Fake()
            dados, erro = carregar_estudos(b2.get, b2.existe)
            self.assertFalse(erro)
            self.assertEqual(dados["estudos_trade"], [])
            self.assertTrue(salvar_estudos(b2.put, dados, AGORA))
            self.assertIn(CHAVE_ESTUDOS, b2.arquivos)

        def test_b2_corrompido_e_erro(self):
            b2 = _B2Fake({CHAVE_ESTUDOS: "{json quebrado"})
            dados, erro = carregar_estudos(b2.get, b2.existe)
            self.assertTrue(erro)
            self.assertIsNone(dados)

        # -- poll 5 min: detecta fechamento, nao duplica, nao toca o trader --
        def test_poll_detecta_fechamento(self):
            b2 = _B2Fake({CHAVE_HISTORICO: [_trade(1), _trade(2, id="trade_2",
                                                   saida_ts=AGORA_TS - 30)]})
            http = _HTTPFake()
            agora = [AGORA_TS]
            monitor = MonitorAoVivo(b2.get, b2.existe, b2.put,
                                    http_get=http, usar_ws=False,
                                    agora_fn=lambda: agora[0],
                                    dormir=lambda s: None)
            feito = monitor.ciclo()
            self.assertEqual(feito["novos_estudos"], 2)
            self.assertTrue(feito["salvou"])
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados["estudos_trade"]), 2)
            self.assertEqual(len(dados["snapshots"]), 4)  # 1/hora x 4 pares
            # segundo ciclo: nada novo (sem duplicata)
            feito2 = monitor.ciclo()
            self.assertEqual(feito2["novos_estudos"], 0)
            dados2, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados2["estudos_trade"]), 2)
            # nenhuma escrita em outra chave B2 alem de estudos (+arquivos)
            self.assertNotIn(CHAVE_HISTORICO, b2.puts)
            self.assertEqual(set(b2.puts), {CHAVE_ESTUDOS})

        def test_poll_sem_historico_nao_apaga(self):
            salvo = {"versao": 1, "estudos_trade": [
                {"trade_id": "trade_1", "saida_ts": _iso(AGORA_TS - 3600)}],
                "snapshots": [], "swings": [], "validacoes": [],
                "agregados_diarios": []}
            b2 = _B2Fake({CHAVE_ESTUDOS: salvo})
            http = _HTTPFake()
            monitor = MonitorAoVivo(b2.get, b2.existe, b2.put,
                                    http_get=http, usar_ws=False,
                                    agora_fn=lambda: AGORA_TS,
                                    dormir=lambda s: None)
            monitor.ciclo()
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados["estudos_trade"]), 1)

        def test_movimento_pos_saida(self):
            trade = _trade(saida_ts=AGORA_TS - 1200,
                           entrada_ts=AGORA_TS - 3000)
            estudo = montar_estudo_trade(trade)
            valor = preencher_movimento_pos_saida(_HTTPFake(), estudo, AGORA)
            self.assertIsNotNone(valor)
            # preco 1m falso = base (91234.5) vs saida 91280.1
            self.assertAlmostEqual(
                valor, (91234.5 / 91280.1 - 1.0) * 100.0, places=2)
            # antes dos 15 min: fica pendente (None)
            cedo = preencher_movimento_pos_saida(
                _HTTPFake(), estudo, AGORA_TS - 1200 + 900 - 60)
            self.assertIsNone(cedo)

        # -- validacao n >= 12 (limiares PR #44) --
        def test_validacao_n12(self):
            dados = novo_estudos_vazio(AGORA)
            for i in range(12):
                e = montar_estudo_trade(_trade(i, id="t%d" % i, liquido=-0.61,
                                               vol_ratio=0.9))
                e["regime_entrada"] = "abaixo_ema200"
                dados["estudos_trade"].append(e)
            valid = atualizar_validacoes(dados, AGORA)
            alvo = [v for v in valid if "abaixo" in v["hipotese"]]
            self.assertEqual(len(alvo), 1)
            self.assertEqual(alvo[0]["n"], 12)
            self.assertEqual(alvo[0]["status"], "refutado")
            self.assertAlmostEqual(alvo[0]["media_liquido"], -0.61)
            # com n=11, continua observacao
            dados["estudos_trade"] = dados["estudos_trade"][:11]
            valid = atualizar_validacoes(dados, AGORA)
            alvo = [v for v in valid if "abaixo" in v["hipotese"]]
            self.assertEqual(alvo[0]["status"], "observacao")

        # -- compactacao / retencao --
        def test_compactacao_retencao(self):
            dados = novo_estudos_vazio(AGORA)
            velho = _trade(1, id="velho",
                           saida_ts=AGORA_TS - 200 * 86400,
                           entrada_ts=AGORA_TS - 200 * 86400 - 1800)
            dados["estudos_trade"].append(montar_estudo_trade(velho))
            dados["snapshots"].append(
                _snap(AGORA_TS - 40 * 86400, regime="acima_ema200"))
            dados, arquivos = compactar(dados, AGORA)
            self.assertEqual(dados["estudos_trade"], [])
            self.assertEqual(dados["snapshots"], [])
            self.assertEqual(len(dados["agregados_diarios"]), 1)
            self.assertEqual(len(arquivos), 1)
            nome = list(arquivos.keys())[0]
            self.assertTrue(nome.startswith(
                "memoria/estudos_mercado_arquivo_"))

        # -- relatorio 24h (§8) --
        def test_relatorio_formato(self):
            dados = novo_estudos_vazio(AGORA)
            for i in range(8):
                e = montar_estudo_trade(_trade(
                    i, id="t%d" % i, liquido=0.08,
                    motivo_saida="BREAKEVEN_STOP", pico_pnl=0.62))
                e["regime_entrada"] = "abaixo_ema200"
                e["movimento_pos_saida_15m_pct"] = 0.22
                dados["estudos_trade"].append(e)
            dados["snapshots"] = [_snap(AGORA_TS - 3600)]
            dados["validacoes"] = atualizar_validacoes(dados, AGORA)
            texto = gerar_relatorio_24h(dados, AGORA)
            linhas = texto.split("\n")
            self.assertLessEqual(len(linhas), 15)
            self.assertIn("Trades acompanhados: 8", texto)
            self.assertIn("Salvo no B2:", texto)
            self.assertIn("reversão pós-BE", texto)
            self.assertTrue(texto.startswith("📊 Monitor ao vivo — 24h"))

        def test_relatorio_nada_novo_uma_linha(self):
            dados = novo_estudos_vazio(AGORA)
            dados["snapshots"] = [_snap(AGORA_TS - 3600)]
            texto = gerar_relatorio_24h(dados, AGORA)
            self.assertEqual(len(texto.split("\n")), 1)
            self.assertIn("nada novo", texto)

        def test_relatorio_monitor_parado(self):
            dados = novo_estudos_vazio(AGORA)
            dados["snapshots"] = [_snap(AGORA_TS - 3 * 3600)]
            texto = gerar_relatorio_24h(dados, AGORA)
            self.assertEqual(len(texto.split("\n")), 1)
            self.assertIn("sem dados", texto)
            self.assertIn("sem registro desde", texto)

        def test_relatorio_sem_b2(self):
            texto = gerar_relatorio_24h(None, AGORA)
            self.assertIn("sem dados", texto)

        def test_secao_monitor_formato(self):
            estudo = montar_estudo_trade(_trade(), _snap(AGORA_TS - 1800),
                                         _snap(AGORA_TS - 60))
            texto = formatar_secao_monitor(estudo)
            self.assertTrue(texto.startswith("[MONITOR] BTCUSDT LONG"))

    # -- FASE B: helpers de teste ---------------------------------------
    class _HTTPFaseB:
        """Binance falsa com preco mutavel por simbolo (para o PnL ao vivo)
        + klines estaveis para o ciclo da Fase A."""
        def __init__(self):
            self.preco = {"BTCUSDT": 90000.0, "ETHUSDT": 3200.0,
                          "SOLUSDT": 210.0, "BNBUSDT": 640.0}
            self.chamadas = []

        def __call__(self, url, params=None, timeout=None):
            self.chamadas.append((url, params or {}))
            simbolo = (params or {}).get("symbol", "BTCUSDT")
            base = self.preco.get(simbolo, 100.0)
            if url.endswith("/fapi/v1/premiumIndex"):
                return {"lastFundingRate": "0.0001",
                        "nextFundingTime": int((AGORA_TS + 3600) * 1000),
                        "markPrice": str(base)}
            if url.endswith("/fapi/v1/ticker/bookTicker"):
                return {"bidPrice": str(base - 0.5), "askPrice": str(base + 0.5)}
            if url.endswith("/fapi/v1/klines"):
                intervalo = (params or {}).get("interval")
                limite = int((params or {}).get("limit", 100))
                if intervalo == "1m":
                    return [[int((AGORA_TS - (limite - i) * 60) * 1000),
                             base, base + 1, base - 1, base, 10.0]
                            for i in range(limite + 1)]
                n = min(limite, 260 if intervalo == "1h" else 100)
                passo = 0.5 if intervalo == "1h" else 1.0
                return _klines(n, base, passo=passo)
            if url.endswith("/fapi/v1/openInterest"):
                return {"openInterest": "13500"}
            if url.endswith("/fapi/v1/depth"):
                return {"bids": [[str(base - 1), "10"]],
                        "asks": [[str(base + 1), "8"]]}
            return None

    def _estado_posicao(simbolo="BTCUSDT", lado="BUY", entrada_preco=90000.0,
                        entrada_ago=600, ultima_ordem_ago=601, degrau=0,
                        stop=None, parcial=False, fator=1.0, motivo=None):
        """Estado do trader (dict plano) com 1 posicao. Sufixo @SIMBOLO
        para nao-BTC (espelho de _k do bot)."""
        def k(chave):
            return chave if simbolo == "BTCUSDT" else "%s@%s" % (chave, simbolo)
        est = {
            k("entrada_ts"): AGORA_TS - entrada_ago,
            k("entrada_lado"): lado,
            k("entrada_preco"): entrada_preco,
            k("entrada_motivo"): "teste",
            k("entrada_score"): 2,
            k("entrada_vol"): 1.12,
            k("ultima_ordem_ts"): AGORA_TS - ultima_ordem_ago,
            k("ultimo_degrau_armado"): degrau,
            k("stop_liquido_atual"): stop,
            k("parcial_50_feita"): parcial,
            k("parcial_fator"): fator,
        }
        if motivo is not None:
            est[k("ultimo_motivo_saida")] = motivo
        return est

    def _monitor_fase_b(b2, http):
        return MonitorAoVivo(b2.get, b2.existe, b2.put, http_get=http,
                             usar_ws=False, agora_fn=lambda: AGORA_TS,
                             dormir=lambda s: None)

    class TestMonitorFaseB(unittest.TestCase):
        def test_abertura_btc_e_sol(self):
            est = {}
            est.update(_estado_posicao("BTCUSDT", "BUY", 90000.0))
            est.update(_estado_posicao("SOLUSDT", "SELL", 210.0))
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            feito = m.tick_fase_b(AGORA_TS)
            self.assertEqual(sorted(feito["aberturas"]), ["BTCUSDT", "SOLUSDT"])
            self.assertEqual(feito["amostras"], 2)
            self.assertTrue(feito["salvou_vivo"])
            vivo, erro = carregar_vivo(b2.get, b2.existe)
            self.assertFalse(erro)
            self.assertEqual(len(vivo["posicoes"]), 2)
            btc = [p for p in vivo["posicoes"] if p["simbolo"] == "BTCUSDT"][0]
            self.assertEqual(btc["lado"], "LONG")
            self.assertIsNone(btc["pnl_usdt"])
            self.assertEqual(len(btc["eventos"]), 1)
            self.assertEqual(btc["eventos"][0]["tipo"], "abertura")
            # SOL usa chaves @SOLUSDT — lado SELL vira SHORT
            sol = [p for p in vivo["posicoes"] if p["simbolo"] == "SOLUSDT"][0]
            self.assertEqual(sol["lado"], "SHORT")

        def test_fechamento_por_estado(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            http.preco["BTCUSDT"] = 90900.0
            m.tick_fase_b(AGORA_TS + 20)
            http.preco["BTCUSDT"] = 89500.0
            m.tick_fase_b(AGORA_TS + 40)
            est["ultima_ordem_ts"] = AGORA_TS + 60
            est["ultimo_motivo_saida"] = "STOP_LOSS — pnl líquido -5,00 <= stop -4,00 USDT"
            feito = m.tick_fase_b(AGORA_TS + 60)
            self.assertEqual(feito["fechamentos"], ["BTCUSDT"])
            vivo, _ = carregar_vivo(b2.get, b2.existe)
            self.assertEqual(vivo["posicoes"], [])
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados["acompanhamentos"]), 1)
            a = dados["acompanhamentos"][0]
            self.assertEqual(a["simbolo"], "BTCUSDT")
            self.assertTrue(a["motivo_saida"].startswith("STOP_LOSS"))
            self.assertAlmostEqual(a["mfe_pct"], 1.0, places=2)
            self.assertAlmostEqual(a["mae_pct"], -0.556, places=2)
            self.assertEqual(a["duracao_min"], 11)
            self.assertEqual(a["n_amostras"], 3)
            self.assertIsNone(a["liquido"])  # historico ainda nao trouxe
            self.assertIsNone(a["trade_id"])

        def test_fechamento_por_historico(self):
            # estado sem chaves de entrada + historico com o trade: fecha
            # pelo historico (com liquido e trade_id)
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            b2.arquivos[CHAVE_ESTADO] = {}
            trade = _trade(9, id="trade_9", simbolo="BTCUSDT", lado="LONG",
                           entrada_ts=AGORA_TS - 600, saida_ts=AGORA_TS + 60,
                           entrada_preco=90000.0, saida_preco=90100.0,
                           motivo_saida="STEP_TRAILING_TP", liquido=0.63)
            b2.arquivos[CHAVE_HISTORICO] = [trade]
            feito = m.tick_fase_b(AGORA_TS + 60)
            self.assertEqual(feito["fechamentos"], ["BTCUSDT"])
            dados, _ = carregar_estudos(b2.get, b2.existe)
            a = dados["acompanhamentos"][0]
            self.assertEqual(a["trade_id"], "trade_9")
            self.assertEqual(a["liquido"], 0.63)
            self.assertEqual(a["motivo_saida"], "STEP_TRAILING_TP")

        def test_restart_retoma_sem_duplicar(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m1 = _monitor_fase_b(b2, http)
            for i in range(4):
                m1.tick_fase_b(AGORA_TS + i * 20)
            # restart: novo Monitor, mesmo B2 — o vivo vem do B2
            m2 = _monitor_fase_b(b2, http)
            feito = m2.tick_fase_b(AGORA_TS + 100)
            self.assertEqual(feito["aberturas"], [])
            vivo, _ = carregar_vivo(b2.get, b2.existe)
            self.assertEqual(len(vivo["posicoes"]), 1)
            pos = vivo["posicoes"][0]
            self.assertEqual(len(pos["amostras"]), 5)
            self.assertEqual(len(pos["eventos"]), 1)  # so a abertura original
            self.assertEqual(pos["eventos"][0]["tipo"], "abertura")

        def test_preco_ws_fresco_vs_rest(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            # WS fresco (< 5 s): vale o mark do WS
            m.estado_ws.mark_price["BTCUSDT"] = 91000.0
            m.estado_ws.mark_price_ts["BTCUSDT"] = AGORA_TS
            m.tick_fase_b(AGORA_TS)
            pos = m._vivo["posicoes"][0]
            self.assertEqual(pos["amostras"][-1]["fonte"], "ws")
            self.assertEqual(pos["amostras"][-1]["mark"], 91000.0)
            self.assertAlmostEqual(pos["amostras"][-1]["pnl_pct"], 1.111, places=2)
            # WS velho (> 5 s): cai para o REST (premiumIndex)
            m.estado_ws.mark_price_ts["BTCUSDT"] = AGORA_TS - 10
            http.preco["BTCUSDT"] = 90500.0
            m.tick_fase_b(AGORA_TS + 20)
            pos = m._vivo["posicoes"][0]
            self.assertEqual(pos["amostras"][-1]["fonte"], "rest")
            self.assertEqual(pos["amostras"][-1]["mark"], 90500.0)

        def test_pnl_long_short_e_margem(self):
            pnl, marg = calcular_pnl_pct("LONG", 100.0, 101.0)
            self.assertAlmostEqual(pnl, 1.0)
            self.assertAlmostEqual(marg, 2.0)  # margem 2x rotulada
            pnl, marg = calcular_pnl_pct("SHORT", 100.0, 99.0)
            self.assertAlmostEqual(pnl, 1.0)
            pnl, marg = calcular_pnl_pct("SHORT", 100.0, 101.0)
            self.assertAlmostEqual(pnl, -1.0)
            self.assertAlmostEqual(marg, -2.0)
            self.assertEqual(calcular_pnl_pct("LONG", 100.0, None), (None, None))
            self.assertEqual(calcular_pnl_pct("LONG", None, 100.0), (None, None))

        def test_eventos_degrau_be_parcial(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0, stop=-4.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            # trava de empate: stop positivo com degrau 0 — o VALOR vem
            # do estado (0,60 aqui; 0,75 no SOL prova que nao e hardcoded)
            est["stop_liquido_atual"] = 0.60
            m.tick_fase_b(AGORA_TS + 20)
            pos = m._vivo["posicoes"][0]
            self.assertTrue(pos["be_armado"])
            self.assertEqual(pos["be_trava_usdt"], 0.60)
            self.assertEqual(pos["be_armado_ts"], _iso(AGORA_TS + 20))
            self.assertEqual([e["tipo"] for e in pos["eventos"]],
                             ["abertura", "be_armado"])
            # degrau 1 arma (stop 2,00) e a parcial de 50% executa
            est["stop_liquido_atual"] = 2.00
            est["ultimo_degrau_armado"] = 1
            m.tick_fase_b(AGORA_TS + 40)
            est["parcial_50_feita"] = True
            est["parcial_fator"] = 0.5
            est["stop_liquido_atual"] = 1.00
            m.tick_fase_b(AGORA_TS + 60)
            pos = m._vivo["posicoes"][0]
            self.assertEqual([e["tipo"] for e in pos["eventos"]],
                             ["abertura", "be_armado", "degrau", "parcial_50"])
            self.assertEqual(pos["degrau"], 1)
            self.assertTrue(pos["parcial_50_feita"])
            # BE com outro valor (0,75): a regra le o estado, nao a calibragem
            est2 = _estado_posicao("SOLUSDT", "SELL", 210.0, stop=0.75)
            b2.arquivos[CHAVE_ESTADO].update(est2)
            m.tick_fase_b(AGORA_TS + 80)
            sol = [p for p in m._vivo["posicoes"] if p["simbolo"] == "SOLUSDT"][0]
            self.assertTrue(sol["be_armado"])
            self.assertEqual(sol["be_trava_usdt"], 0.75)

        def test_ring_buffer_teto_downsample(self):
            amostras = [{"ts": _iso(AGORA_TS + i * 20), "pnl_pct": 0.1}
                        for i in range(361)]
            reduzidas = downsample_amostras(amostras)
            self.assertLess(len(reduzidas), 361)
            self.assertEqual(reduzidas[0]["ts"], amostras[0]["ts"])
            self.assertEqual(reduzidas[-1]["ts"], amostras[-1]["ts"])
            # integracao: o tick corta o buffer ao passar de 360
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            pos = m._vivo["posicoes"][0]
            pos["amostras"] = [{"ts": _iso(AGORA_TS + i * 20), "pnl_pct": 0.1,
                                "fonte": "rest", "degrau": 0,
                                "stop_liquido_atual": None, "funding_pct": None,
                                "spread_pct": None, "estado_ok": True,
                                "mark": 90000.0, "pnl_margem_pct": 0.2}
                               for i in range(360)]
            m.tick_fase_b(AGORA_TS + 20)
            self.assertEqual(len(pos["amostras"]), 241)

        def test_finalizacao_resumo_e_remocao(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0, stop=-4.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            est["stop_liquido_atual"] = 0.60
            m.tick_fase_b(AGORA_TS + 20)  # BE aos ~10 min de trade
            est["stop_liquido_atual"] = 2.00
            est["ultimo_degrau_armado"] = 1
            http.preco["BTCUSDT"] = 90900.0
            m.tick_fase_b(AGORA_TS + 40)
            http.preco["BTCUSDT"] = 90450.0
            m.tick_fase_b(AGORA_TS + 60)
            trade = _trade(9, id="trade_9", simbolo="BTCUSDT", lado="LONG",
                           entrada_ts=AGORA_TS - 600, saida_ts=AGORA_TS + 120,
                           entrada_preco=90000.0, saida_preco=90450.0,
                           motivo_saida="STEP_TRAILING_TP — degrau 1 travado em +1,00 USDT líquidos (pnl líquido +1,00)",
                           liquido=0.63)
            b2.arquivos[CHAVE_HISTORICO] = [trade]
            est["ultima_ordem_ts"] = AGORA_TS + 120
            est["ultimo_motivo_saida"] = "STEP_TRAILING_TP — degrau 1 travado em +1,00 USDT líquidos (pnl líquido +1,00)"
            feito = m.tick_fase_b(AGORA_TS + 120)
            self.assertEqual(feito["fechamentos"], ["BTCUSDT"])
            self.assertEqual(m._vivo["posicoes"], [])
            dados, _ = carregar_estudos(b2.get, b2.existe)
            a = dados["acompanhamentos"][0]
            self.assertEqual(a["trade_id"], "trade_9")
            self.assertEqual(a["liquido"], 0.63)
            self.assertTrue(a["motivo_saida"].startswith("STEP_TRAILING_TP"))
            self.assertEqual(a["degrau_max"], 1)
            self.assertTrue(a["be_armado"])
            self.assertEqual(a["be_trava_usdt"], 0.60)
            self.assertEqual(a["tempo_ate_be_min"], 10)
            self.assertEqual(a["duracao_min"], 12)
            self.assertAlmostEqual(a["mfe_pct"], 1.0, places=2)
            self.assertAlmostEqual(a["mae_pct"], 0.0, places=2)
            self.assertEqual(a["tempo_por_degrau_min"], {"0": 11, "1": 1})
            self.assertEqual(a["n_amostras"], 4)
            self.assertIn("BE armou", a["notas"])

        def test_fail_closed(self):
            # (a) vivo ilegivel: o tick nao escreve nada por cima
            b2 = _B2Fake({CHAVE_ESTADO: _estado_posicao("BTCUSDT")},
                         falhar_leitura=True)
            m = _monitor_fase_b(b2, _HTTPFaseB())
            feito = m.tick_fase_b(AGORA_TS)
            self.assertTrue(feito["erro_b2"])
            self.assertEqual(b2.puts, [])
            # (b) estado ilegivel no meio do acompanhamento: mantem o
            # ultimo registro, sinaliza e continua amostrando o preco
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2b = _B2Fake({CHAVE_ESTADO: est})
            m2 = _monitor_fase_b(b2b, _HTTPFaseB())
            m2.tick_fase_b(AGORA_TS)
            self.assertEqual(len(m2._vivo["posicoes"]), 1)
            orig_get = b2b.get

            def get_falha_estado(chave):
                if chave == CHAVE_ESTADO:
                    raise RuntimeError("B2 fora do ar (mock)")
                return orig_get(chave)

            m2.b2_get = get_falha_estado
            feito = m2.tick_fase_b(AGORA_TS + 20)
            self.assertFalse(feito["estado_b2_ok"])
            self.assertEqual(feito["fechamentos"], [])
            self.assertEqual(len(m2._vivo["posicoes"]), 1)
            self.assertFalse(m2._vivo["posicoes"][0]["amostras"][-1]["estado_ok"])
            self.assertEqual(len(m2._vivo["posicoes"][0]["amostras"]), 2)

        def test_vivo_teto_bytes_downsample(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            b2 = _B2Fake({CHAVE_ESTADO: est})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            m.tick_fase_b(AGORA_TS)
            pos = m._vivo["posicoes"][0]
            pos["amostras"] = [{"ts": _iso(AGORA_TS + i * 20),
                                "mark": 90000.0, "fonte": "rest",
                                "pnl_pct": 0.1, "pnl_margem_pct": 0.2,
                                "degrau": 0, "stop_liquido_atual": -4.0,
                                "funding_pct": 0.01, "spread_pct": 0.014,
                                "estado_ok": True}
                               for i in range(360)]
            # 2a posicao cheia tambem (SOL)
            est2 = _estado_posicao("SOLUSDT", "SELL", 210.0)
            b2.arquivos[CHAVE_ESTADO].update(est2)
            m.tick_fase_b(AGORA_TS + 20)
            sol = [p for p in m._vivo["posicoes"] if p["simbolo"] == "SOLUSDT"][0]
            sol["amostras"] = [dict(a) for a in m._vivo["posicoes"][0]["amostras"]]
            ok = m._salvar_vivo(AGORA_TS + 20)
            self.assertTrue(ok)
            salvo = b2.arquivos[CHAVE_VIVO]
            self.assertLessEqual(tamanho_bytes(salvo), TETO_VIVO_BYTES)

        def test_relatorio_fase_b(self):
            dados = novo_estudos_vazio(AGORA)
            dados["snapshots"] = [_snap(AGORA_TS - 3600)]
            a = finalizar_acompanhamento(
                {"simbolo": "BTCUSDT", "lado": "LONG",
                 "entrada_ts": _iso(AGORA_TS - 3600),
                 "degrau": 2, "be_armado": True,
                 "be_trava_usdt": 0.60, "be_armado_ts": _iso(AGORA_TS - 3000),
                 "parcial_50_feita": True,
                 "amostras": [{"pnl_pct": 0.85}, {"pnl_pct": -0.31},
                              {"pnl_pct": 0.40}],
                 "eventos": [{"ts": _iso(AGORA_TS - 3000), "tipo": "be_armado",
                              "detalhe": "trava"},
                             {"ts": _iso(AGORA_TS - 2400), "tipo": "degrau",
                              "nivel": 1, "detalhe": "degrau 1 armado"},
                             {"ts": _iso(AGORA_TS - 1200), "tipo": "degrau",
                              "nivel": 2, "detalhe": "degrau 2 armado"}]},
                motivo_saida="STEP_TRAILING_TP", liquido=0.63,
                trade_id="trade_9", saida_ts=AGORA_TS - 60, agora=AGORA)
            dados["acompanhamentos"] = [a]
            vivo = novo_vivo_vazio(AGORA)
            vivo["posicoes"] = [{
                "simbolo": "SOLUSDT", "lado": "SHORT",
                "entrada_ts": _iso(AGORA_TS - 2100),
                "pnl_pct": -0.42, "pnl_margem_pct": -0.84, "degrau": 1,
                "be_armado": True, "parcial_50_feita": False,
                "ultima_amostra_com_preco_ts": _iso(AGORA_TS - 60)}]
            texto = gerar_relatorio_24h(dados, AGORA, vivo=vivo)
            linhas = texto.split("\n")
            self.assertLessEqual(len(linhas), 20)
            self.assertIn("Ao vivo — fechadas: BTC LONG", texto)
            self.assertIn("MFE 0,85%", texto)
            self.assertIn("MAE -0,31%", texto)
            self.assertIn("BE aos 10 min", texto)
            self.assertIn("degrau 2", texto)
            self.assertIn("parcial 50%", texto)
            self.assertIn("Ao vivo — aberto agora: SOL SHORT", texto)
            self.assertIn("-0,42% (margem 2x: -0,84%)", texto)
            # sem acompanhamento: amostra com preco ha > 5 min
            vivo["posicoes"][0]["ultima_amostra_com_preco_ts"] = _iso(AGORA_TS - 600)
            texto2 = gerar_relatorio_24h(dados, AGORA, vivo=vivo)
            self.assertIn("sem acompanhamento ao vivo desde", texto2)

        def test_tick_e_ciclo_ritmo(self):
            # rodar(): tick de 20 s + ciclo da Fase A a cada 300 s
            # (15 ticks). Relogio simulado: o wait avancado pelo teste.
            b2 = _B2Fake()
            http = _HTTPFaseB()
            relogio = [AGORA_TS]
            m = MonitorAoVivo(b2.get, b2.existe, b2.put, http_get=http,
                              usar_ws=False, agora_fn=lambda: relogio[0],
                              dormir=lambda s: None)
            m._parar.wait = lambda t: (relogio.__setitem__(0, relogio[0] + t),
                                       False)[1]
            m.rodar(max_ciclos=2)
            self.assertEqual(m.ciclos, 2)
            self.assertEqual(m.ticks_fase_b, 16)

        # -- robustez contra quedas (correcao pos-#89): excecao num
        # ciclo/tick nao derruba o processo; dado corrompido no B2 e
        # ignorado por entrada, nao pelo arquivo inteiro --
        def test_ciclo_nao_morre_com_entrada_corrompida(self):
            dados = novo_estudos_vazio(AGORA)
            dados["estudos_trade"] = ["lixo", {"trade_id": "x"}]
            dados["snapshots"] = ["lixo"]
            dados["swings"] = ["lixo"]
            dados["acompanhamentos"] = ["lixo"]
            b2 = _B2Fake({CHAVE_ESTUDOS: dados,
                          CHAVE_HISTORICO: {"trades": []}})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            feito = m.ciclo()
            self.assertNotIn("erro_ciclo", feito)
            self.assertEqual(m.ciclos, 1)

        def test_tick_nao_morre_com_posicao_corrompida(self):
            vivo = novo_vivo_vazio(AGORA)
            vivo["posicoes"] = ["lixo", {"simbolo": "BTCUSDT"}]
            b2 = _B2Fake({CHAVE_VIVO: vivo, CHAVE_ESTADO: {},
                          CHAVE_HISTORICO: {"trades": []}})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            feito = m.tick_fase_b()
            self.assertNotIn("erro_tick", feito)

        def test_tick_degrau_texto_no_estado(self):
            est = _estado_posicao("BTCUSDT", "BUY", 90000.0)
            est["ultimo_degrau_armado"] = "abc"  # nao-numerico no B2
            b2 = _B2Fake({CHAVE_ESTADO: est,
                          CHAVE_HISTORICO: {"trades": []}})
            http = _HTTPFaseB()
            m = _monitor_fase_b(b2, http)
            feito = m.tick_fase_b()
            self.assertNotIn("erro_tick", feito)
            self.assertIn("BTCUSDT", feito["aberturas"])

        def test_rodar_sobrevive_a_erro_no_ciclo(self):
            b2 = _B2Fake()
            http = _HTTPFaseB()
            relogio = [AGORA_TS]
            logs = []
            m = MonitorAoVivo(b2.get, b2.existe, b2.put, http_get=http,
                              usar_ws=False, agora_fn=lambda: relogio[0],
                              dormir=lambda s: None,
                              log=lambda *a: logs.append(" ".join(str(x) for x in a)))
            m._parar.wait = lambda t: (relogio.__setitem__(0, relogio[0] + t),
                                       False)[1]
            original = m._ciclo_impl
            chamadas = []

            def flaky():
                chamadas.append(1)
                if len(chamadas) == 1:
                    raise RuntimeError("ciclo quebrado (teste)")
                return original()

            m._ciclo_impl = flaky
            m.rodar(max_ciclos=1)
            self.assertEqual(m.ciclos, 1)
            self.assertTrue(any("Traceback" in l for l in logs))

        def test_rodar_sobrevive_a_falha_no_ws(self):
            b2 = _B2Fake()
            http = _HTTPFaseB()
            relogio = [AGORA_TS]
            m = MonitorAoVivo(b2.get, b2.existe, b2.put, http_get=http,
                              usar_ws=False, agora_fn=lambda: relogio[0],
                              dormir=lambda s: None)
            m._parar.wait = lambda t: (relogio.__setitem__(0, relogio[0] + t),
                                       False)[1]

            def quebrado():
                raise RuntimeError("thread WS nao sobe (teste)")

            m.iniciar_ws = quebrado
            m.rodar(max_ciclos=1)
            self.assertEqual(m.ciclos, 1)

        def test_compactar_acompanhamentos(self):
            dados = novo_estudos_vazio(AGORA)
            velho = {"trade_id": "velho", "simbolo": "BTCUSDT",
                     "saida_ts": _iso(AGORA_TS - 200 * 86400)}
            dados["acompanhamentos"] = [velho]
            dados, arquivos = compactar(dados, AGORA)
            self.assertEqual(dados["acompanhamentos"], [])
            self.assertEqual(len(arquivos), 1)
            nome = list(arquivos.keys())[0]
            self.assertEqual(arquivos[nome]["acompanhamentos"][0]["trade_id"],
                             "velho")


    suite = unittest.TestSuite()
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(TestMonitorAoVivo))
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(TestMonitorFaseB))
    resultado = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
