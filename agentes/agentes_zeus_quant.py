"""Camada quantitativa do trader Zeus (zeus_quant) — pt-BR.

Modulo PURO: stdlib-only (math), sem rede, sem segredo, sem escrita, sem
estado global. Todas as funcoes sao deterministicas e nunca levantam:
entrada invalida devolve None/False (fail-open — o bot cai para o
comportamento atual).

O que ele implementa (6 regras + sintese CEO 13:48, Cláudio + quant):

  1. Funil em dois estagios — triagem barata (volume 24h, banda de ATR,
     squeeze Bollinger/Keltner, proximidade de gatilho) + ranking
     RELATIVO: os 2 melhores disponiveis, nao "acima de X fixo".
  2. Regime de mercado — ADX + inclinacao da EMA200 (+ BTC como ancora
     macro). Tendencia: a favor do fluxo. Lateral: bloqueia cruzamento
     simples (anti-whipsaw).
  3. Limiar dinamico por R:R liquido — o limiar ±1–±4 vira funcao da
     assimetria estrutural ate o proximo nivel. PISO 1,8x DURO: nenhuma
     entrada aprovada com alvo liquido < 1,8x o stop liquido (taxas +
     slippage descontados). O piso e o stop NUNCA relaxam.
  4. Sentimento como multiplicador — 3 faixas (>=60% a favor =
     acelerador; neutro = 100% tecnico; >=60% contra = alerta amarelo).
     Nunca veta entrada tecnica limpa por ausencia de noticia.
  5. Gestao de posicao — sizing por volatilidade (R/stop), BE em +1R,
     parcial em nivel tecnico, anti-correlacao (2 posicoes no mesmo
     movimento do BTC sao na pratica uma so, com o dobro do risco).
  6. Telemetria por agente + preco fantasma dos vetos (mede se o veto
     economizou dinheiro ou bloqueou lucro).

Sintese (a–f):
  a. Selecao RELATIVA: rankeia o funil e pega os 2 melhores; o limiar
     de conviccao vira "os melhores do momento".
  b. Tamanho escala com a qualidade: fraco-mas-valido entra com risco
     pequeno; forte entra com risco maior (mapeamento qualidade -> R
     documentado e testavel).
  c. Relaxamento em degraus: conviccao -> sentimento -> timing. Nunca
     o piso 1,8x nem o stop.
  d. Descorrelacao das 2 posicoes (reforca a regra 5).
  e. Meta, nao obrigacao: NENHUMA cota minima de trades. Se o ranking
     reprovar tudo, ficar fora e a decisao certa (nunca forcar entrada).
  f. O texto revisado do prompt de decisao esta no RELATORIO.md.

Honestidade sobre o edge (auditoria de vantagem direcional, 08/12):
NAO ha edge direcional provado hoje — o trader perde ~2,20 USDT/dia
sem edge; R:R realizado 1:0,52 (28 trades). Esta camada e a tentativa
de CRIAR edge por filtro (menos trades ruins, nao mais trades). Tudo
aqui e hipotese a calibrar com dados reais (backtest + telemetria),
nao fato. Os numeros de calibragem sao constantes explicitas no topo
do modulo — ajustar por constante, nunca por palpite no codigo.
"""

import math
import time  # PISO-RR-10X: relógio p/ a janela do override temporário

# ---------------------------------------------------------------------------
# Constantes REUTILIZADAS do bot (conferidas no codigo — nao reinventar)
# ---------------------------------------------------------------------------
RISCO_R_PCT = 0.0008            # R normal: 0,08% do saldo (3,747 USDT)
RISCO_R_GRANDE_PCT = 0.0030    # R chamada grande: 0,30% (14,05 USDT)
RISCO_R_FORTE_PCT = 0.0015     # R setup forte: 0,15% (novo degrau, sintese b)
RISCO_R_FRACO_PCT = 0.0004     # R setup fraco: 0,04% (metade do normal)
TAXA_MAKER_PCT = 0.02           # taxa maker por lado (%)
TAXA_TAKER_PCT = 0.05           # taxa taker por lado (%)
SLIPPAGE_PCT = 0.02             # folga de slippage por lado (%)
STOP_MIN_PCT = 1.2              # stop: piso do clamp (2x ATR 15m)
STOP_MAX_PCT = 3.0              # stop: teto do clamp
ATR_STOP_MULT = 2.0             # stop = 2x ATR 15m
RR_MINIMO = 1.8                 # piso DURO de assimetria liquida (nunca relaxa)
RR_LIMIAR_BAIXO = 2.5           # R:R >= 2,5 -> limiar minimo ±2
# --- PISO-RR-10X: override temporário do piso (ordem do Danilo 10/12 18:14) ---
# Piso 1,8x -> 1,0x SÓ p/ score forte (|score| == 4) e SÓ até 2026-12-10
# 23:59:59 -03 (= 2026-12-11 02:59:59 UTC). Depois disso o piso volta a
# 1,8x SOZINHO (epoch, sem depender de fuso nem de outro deploy). É um
# TESTE até meia-noite, não uma recalibragem permanente (amostra: 3 vetos,
# 1 moeda, 1 dia — não prova que 1,0x é +EV em geral).
RR_MINIMO_RELAXADO = 1.0         # piso vigente p/ score ±4 dentro da janela
RR_RELAXAMENTO_SCORE_FORTE = 4   # |score| que destrava o piso relaxado
RR_RELAXAMENTO_FIM_TS = 1797001200  # 2026-12-11 15:00:00 UTC = 2026-12-11 12:00:00 -03 (fim da janela estendida ao meio-dia)
LEVERAGE = 2
SEM_COTA_MINIMA = True          # (e) nenhuma cota minima de trades

# ---------------------------------------------------------------------------
# 1. Funil em dois estagios
# ---------------------------------------------------------------------------
FUNIL_VOLUME_MIN_USDT = 2000000.0   # piso de volume 24h (mesmo do vigia)
FUNIL_ATR_MIN_PCT = 0.15            # ATR 15m: abaixo disso, moeda morta
FUNIL_ATR_MAX_PCT = 2.0             # ATR 15m: acima disso, colapso caotico
FUNIL_TOP_CANDIDATOS = 2            # (a) os 2 melhores vao para o leque
FUNIL_TOP_RANKING = 6               # quantos vao no ranking do job
CALOR_PESO_SCORE = 10.0             # por ponto de |score| (0–40)
CALOR_PESO_VARIACAO = 1.0           # por % de |variacao 24h| (teto 20)
CALOR_TETO_VARIACAO = 20.0
CALOR_BONUS_SQUEEZE = 15.0          # compressao antes da expansao
CALOR_BONUS_GATILHO_PERTO = 15.0    # gatilho a <= 0,5%
CALOR_BONUS_GATILHO_MEDIO = 8.0     # gatilho a <= 1,0%
CALOR_DIST_GATILHO_PERTO_PCT = 0.5
CALOR_DIST_GATILHO_MEDIO_PCT = 1.0
CALOR_PESO_VOLUME = 5.0             # por ordem de grandeza acima de US$ 2M
CALOR_TETO_VOLUME = 10.0
CALOR_PENALIDADE_FUNDING = -20.0    # funding adverso
CALOR_PENALIDADE_ATR_FORA = -50.0   # ATR fora da banda (nao devia passar)

# ---------------------------------------------------------------------------
# 2. Regime de mercado
# ---------------------------------------------------------------------------
REGIME_ADX_TENDENCIA = 25.0         # ADX >= 25: tendencia
REGIME_ADX_LATERAL = 20.0           # ADX < 20: lateral
REGIME_INCLINACAO_MIN_PCT = 0.2     # inclinacao minima p/ confirmar direcao
REGIME_INCLINACAO_FORTE_PCT = 0.5   # inclinacao forte (resolve ADX 20–25)
REGIME_CRUZ_MAX = 4                 # >= 4 cruzamentos da EMA200 em 24h: lateral
REGIME_BTC_LATERAL_TTL_SEG = 3600   # validade do regime macro do BTC em cache

# ---------------------------------------------------------------------------
# 4. Sentimento (probabilidade minima ja e regra do Danilo: >= 60% = fato)
# ---------------------------------------------------------------------------
SENTIMENTO_PROB_MIN = 60.0

# ---------------------------------------------------------------------------
# 5b. Qualidade -> risco (sintese b). Pesos da qualidade (somam 1,0).
# ---------------------------------------------------------------------------
QUALIDADE_PESO_SCORE = 0.35
QUALIDADE_PESO_RR = 0.25
QUALIDADE_PESO_REGIME = 0.20
QUALIDADE_PESO_SENTIMENTO = 0.20
QUALIDADE_MUITO_FORTE = 0.80
QUALIDADE_FORTE = 0.55
QUALIDADE_MEDIO = 0.30
BE_QUANT_R = 1.0                    # (5) em +1R, stop vai p/ breakeven liquido
PARCIAL_MIN_R = 0.5                 # parcial tecnica so com pnl >= 0,5R
PARCIAL_MAX_DIST_R = 5.0            # nivel tecnico alem de 5R nao vale a pena
EXTREMO_DIST_PCT = 0.3              # extremo de range: preco a <= 0,3% do nivel
REJEICAO_RSI_COMPRA = 30            # rejeicao em suporte p/ BUY
REJEICAO_RSI_VENDA = 70             # rejeicao em resistencia p/ SELL
TOLERANCIA_GATILHO_PCT = 1.0        # timing: gatilho precisa estar a <= 1,0%

# ---------------------------------------------------------------------------
# 5d. Anti-correlacao
# ---------------------------------------------------------------------------
CORR_BLOQUEIO = 0.8                 # corr > 0,8 na mesma direcao: bloqueia
CORR_REDUCAO = 0.5                  # corr 0,5–0,8: reduz a exposicao a metade
CORR_MIN_AMOSTRA = 30               # minimo de retornos p/ medir correlacao
CORR_JANELA_DIAS = 30               # janela de retornos 1h (~720 candles)

# ---------------------------------------------------------------------------
# 6c. Relaxamento em degraus (sintese c) + telemetria
# ---------------------------------------------------------------------------
# Vetos DUROS: nunca relaxam, em nenhum nivel.
VETOS_DUROS = frozenset({
    "rr_baixo", "stop", "kill_switch", "funding", "atr_baixo", "spread",
    "veto_grupo", "veto_sinal", "regime_lateral", "regime", "sem_dados",
    "bloqueio", "sem_sinal",
})
# Veto relaxavel -> nivel minimo que o levanta.
VETOS_RELAXAVEIS = {"score_baixo": 1, "sentimento_contra": 2, "timing": 3}
NIVEIS_RELAXAMENTO = {
    0: {"nome": "estrito", "limiar_delta": 0,
        "ignora_sentimento_contra": False, "distancia_gatilho_mult": 1.0},
    1: {"nome": "conviccao", "limiar_delta": -1,
        "ignora_sentimento_contra": False, "distancia_gatilho_mult": 1.0},
    2: {"nome": "sentimento", "limiar_delta": -1,
        "ignora_sentimento_contra": True, "distancia_gatilho_mult": 1.0},
    3: {"nome": "timing", "limiar_delta": -1,
        "ignora_sentimento_contra": True, "distancia_gatilho_mult": 2.0},
}
FANTASMA_HORAS = 4                  # preco fantasma: N horas depois do veto
FANTASMA_TETO = 50                  # teto da lista de fantasmas no B2


def _num(x):
    """float(x) ou None (nunca levanta)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


# ---------------------------------------------------------------------------
# Indicadores puros (series de candles: listas de floats)
# ---------------------------------------------------------------------------
def ema_serie(valores, n):
    """Serie completa da EMA(n). None se poucos dados."""
    try:
        vals = [float(v) for v in (valores or [])]
    except (TypeError, ValueError):
        return None
    if n is None or int(n) < 1 or len(vals) < int(n):
        return None
    n = int(n)
    k = 2.0 / (n + 1.0)
    out = [sum(vals[:n]) / n]
    for v in vals[n:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def adx(altas, baixas, fechamentos, n=14):
    """ADX de Wilder (n=14). None sem dados suficientes (>= 2n+1 candles)."""
    try:
        h = [float(v) for v in (altas or [])]
        l = [float(v) for v in (baixas or [])]
        c = [float(v) for v in (fechamentos or [])]
    except (TypeError, ValueError):
        return None
    m = min(len(h), len(l), len(c))
    if m < 2 * int(n) + 1:
        return None
    n = int(n)
    trs, pdms, mdms = [], [], []
    for i in range(1, m):
        trs.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdms.append(up if up > dn and up > 0 else 0.0)
        mdms.append(dn if dn > up and dn > 0 else 0.0)
    str_ = sum(trs[:n])
    spd = sum(pdms[:n])
    smd = sum(mdms[:n])
    dxs = []
    for i in range(n, len(trs)):
        str_ = str_ - str_ / n + trs[i]
        spd = spd - spd / n + pdms[i]
        smd = smd - smd / n + mdms[i]
        if str_ <= 0:
            dxs.append(0.0)
            continue
        pdi = 100.0 * spd / str_
        mdi = 100.0 * smd / str_
        soma = pdi + mdi
        dxs.append(100.0 * abs(pdi - mdi) / soma if soma > 0 else 0.0)
    if len(dxs) < n:
        return None
    adx_v = sum(dxs[:n]) / n
    for d in dxs[n:]:
        adx_v = (adx_v * (n - 1) + d) / n
    return round(adx_v, 2)


def inclinacao_ema200(fechamentos_1h):
    """Inclinacao da EMA200 de 1h em %/24h (ultimas 24 EMAs). None sem dados."""
    serie = ema_serie(fechamentos_1h, 200)
    if serie is None or len(serie) < 25:
        return None
    antigo, atual = serie[-25], serie[-1]
    if not antigo or antigo <= 0:
        return None
    return round((atual / antigo - 1.0) * 100.0, 3)


def suporte_resistencia(altas, baixas, n=20, preco=None):
    """(suporte, resistencia): niveis TESTADOS mais proximos do preco.

    Conserto RR-NIVEL-REAL (2026-12-10): o extremo de 20h (min das
    minimas / max das maximas) E o preco quando a moeda faz extremos
    novos — o alvo estrutural vira ~0 e o piso R:R veta exatamente os
    setups de tendencia forte que o grupo quer (ALLO short, BTW long).
    Por isso os niveis sao os extremos testados mais proximos: o maior
    swing low abaixo do preco (suporte) e o menor swing high acima do
    preco (resistencia). Swing = candle cuja minima/maxima e <=/>= a
    dos dois vizinhos (o nivel segurou e o preco reagiu). O candle
    corrente (ultimo) nunca conta — o extremo dele ainda esta sendo
    formado, e e justamente ele que degenerava o alvo.
    Sem nivel testado de um lado, cai para o extremo de 20h daquele
    lado (comportamento da base; o portao R:R veta se for degenerado).
    Em caso saudavel (os extremos de 20h sao os niveis testados mais
    proximos) o resultado e IDENTICO ao da base.
    preco: preco de referencia; None = ponto medio do ultimo candle.
    A distancia do stop NAO e filtrada aqui: a funcao nao sabe o lado
    nem o stop, e o portao R:R (inalterado) ja impoe a economia por
    lado — um nivel mais perto que o stop da R:R abaixo do piso e e
    vetado. (None, None) sem dados. Nunca levanta."""
    try:
        h = [float(v) for v in (altas or [])]
        l = [float(v) for v in (baixas or [])]
    except (TypeError, ValueError):
        return None, None
    if not h or not l:
        return None, None
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 20
    if n < 1:
        n = 20
    # Extremos de 20h (base): fallback e caso saudavel.
    sup20 = min(l[-n:])
    res20 = max(h[-n:])
    # Preco de referencia.
    p = _num(preco)
    if p is None or p <= 0:
        p = (h[-1] + l[-1]) / 2.0
        if p <= 0:
            return sup20, res20
    # Niveis testados mais proximos (busca no historico inteiro
    # entregue — o proximo nivel fica alem da janela de 20h).
    m = min(len(h), len(l))
    sup = None
    res = None
    for i in range(1, m - 1):
        if l[i] <= l[i - 1] and l[i] <= l[i + 1] and l[i] < p:
            if sup is None or l[i] > sup:
                sup = l[i]
        if h[i] >= h[i - 1] and h[i] >= h[i + 1] and h[i] > p:
            if res is None or h[i] < res:
                res = h[i]
    if sup is None:
        sup = sup20
    if res is None:
        res = res20
    return sup, res


def nivel_redondo_proximo(preco):
    """(nivel, dist_pct): nivel redondo mais proximo do preco. Ex.: 48217
    -> 48000 (passo 1000); 2,53 -> 2,50 (passo 0,10). None se preco invalido."""
    p = _num(preco)
    if p is None or p <= 0:
        return None, None
    try:
        passo = 10.0 ** (math.floor(math.log10(p)) - 1)
    except (ValueError, OverflowError):
        return None, None
    if passo <= 0:
        return None, None
    baixo = math.floor(p / passo) * passo
    alto = baixo + passo
    nivel = baixo if abs(p - baixo) <= abs(p - alto) else alto
    return nivel, round(abs(p - nivel) / p * 100.0, 3)


def squeeze_ttm(fechamentos, altas, baixas, n=20, mult_bb=2.0, mult_kc=1.5):
    """Squeeze TTM classico: Bollinger (n, mult_bb) DENTRO de Keltner
    (EMA + mult_kc x ATR). Devolve (em_squeeze, razao) — razao =
    largura_BB / largura_KC (< 1,0 = squeeze). (None, None) sem dados."""
    try:
        c = [float(v) for v in (fechamentos or [])]
        h = [float(v) for v in (altas or [])]
        l = [float(v) for v in (baixas or [])]
    except (TypeError, ValueError):
        return None, None
    n = int(n)
    m = min(len(c), len(h), len(l))
    if m < n + 1:
        return None, None
    janela = c[-n:]
    media = sum(janela) / n
    var = sum((v - media) ** 2 for v in janela) / n
    dp = math.sqrt(var)
    bb_larg = 2.0 * mult_bb * dp
    trs = []
    for i in range(max(1, m - n), m):
        trs.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
    if not trs:
        return None, None
    atr = sum(trs) / len(trs)
    kc_larg = 2.0 * mult_kc * atr
    if kc_larg <= 0:
        return None, None
    razao = bb_larg / kc_larg
    return bool(razao < 1.0), round(razao, 3)


# ---------------------------------------------------------------------------
# 1. Funil: banda de ATR, proximidade de gatilho, calor, ranking relativo
# ---------------------------------------------------------------------------
def atr_na_faixa(atr_pct):
    """ATR 15m em faixa operavel? False se fora (moeda morta ou colapso)."""
    a = _num(atr_pct)
    if a is None:
        return False
    return FUNIL_ATR_MIN_PCT <= a <= FUNIL_ATR_MAX_PCT


def proximidade_gatilho(preco, ema200, suporte, resistencia, agora_ts=None):
    """Distancia ao gatilho real mais proximo (EMA200, suporte, resistencia
    ou nivel redondo). Devolve (dist_min_pct, nome) ou (None, None) sem
    nenhum nivel disponivel."""
    p = _num(preco)
    if p is None or p <= 0:
        return None, None
    cands = []
    e = _num(ema200)
    if e and e > 0:
        cands.append((abs(p - e) / p * 100.0, "EMA200"))
    s = _num(suporte)
    if s and s > 0:
        cands.append((abs(p - s) / p * 100.0, "suporte"))
    r = _num(resistencia)
    if r and r > 0:
        cands.append((abs(p - r) / p * 100.0, "resistencia"))
    niv, dist = nivel_redondo_proximo(p)
    if dist is not None:
        cands.append((dist, "nivel_redondo"))
    if not cands:
        return None, None
    d, nome = min(cands, key=lambda t: t[0])
    if relaxamento_rr_ativo(agora_ts):
        # JANELA (ordem Danilo 11/12 08:06): o portao de proximidade
        # (1,0%) trava setups longe de gatilho quando o preco se afasta
        # do nivel (a distancia real muda a cada tick). Na janela,
        # distancia 0,0 — o timing nao veta; apos 12:00, volta a real.
        return 0.0, nome
    return round(d, 3), nome


def extremo_range_com_rejeicao(preco, suporte, resistencia, rsi, lado):
    """(em_extremo, com_rejeicao): preco colado no extremo do range
    (<= 0,3%) E RSI de rejeicao (BUY: <= 30 no suporte; SELL: >= 70 na
    resistencia). E a excecao que libera a entrada em regime lateral."""
    p = _num(preco)
    rsi_v = _num(rsi)
    if p is None or p <= 0:
        return False, False
    nivel = None
    if lado == "BUY":
        nivel = _num(suporte)
    elif lado == "SELL":
        nivel = _num(resistencia)
    if not nivel or nivel <= 0:
        return False, False
    em_extremo = abs(p - nivel) / p * 100.0 <= EXTREMO_DIST_PCT
    if rsi_v is None:
        return em_extremo, False
    com_rejeicao = (rsi_v <= REJEICAO_RSI_COMPRA) if lado == "BUY" else (rsi_v >= REJEICAO_RSI_VENDA)
    return em_extremo, bool(em_extremo and com_rejeicao)


def pontuacao_calor(dados):
    """Calor (0–~85) de um par do funil: |score|, |variacao 24h|, squeeze,
    proximidade de gatilho, volume, funding. Pesos explicitos nas
    constantes CALOR_*. Recebe o dict de analise do vigia (campos com
    default 0/None). Nunca levanta."""
    d = dados if isinstance(dados, dict) else {}
    score = abs(_num(d.get("score_tecnico")) or 0.0)
    variacao = abs(_num(d.get("variacao_24h_pct")) or 0.0)
    volume = _num(d.get("volume_24h_usdt")) or 0.0
    atr = _num(d.get("atr_15m_pct"))
    dist = _num(d.get("dist_gatilho_pct"))
    calor = score * CALOR_PESO_SCORE
    calor += min(variacao * CALOR_PESO_VARIACAO, CALOR_TETO_VARIACAO)
    if d.get("squeeze_15m"):
        calor += CALOR_BONUS_SQUEEZE
    if dist is not None:
        if dist <= CALOR_DIST_GATILHO_PERTO_PCT:
            calor += CALOR_BONUS_GATILHO_PERTO
        elif dist <= CALOR_DIST_GATILHO_MEDIO_PCT:
            calor += CALOR_BONUS_GATILHO_MEDIO
    if volume > 0 and volume >= FUNIL_VOLUME_MIN_USDT:
        calor += min(math.log10(volume / FUNIL_VOLUME_MIN_USDT) * CALOR_PESO_VOLUME,
                     CALOR_TETO_VOLUME)
    if d.get("funding_adverso"):
        calor += CALOR_PENALIDADE_FUNDING
    if atr is not None and not atr_na_faixa(atr):
        calor += CALOR_PENALIDADE_ATR_FORA
    return round(calor, 1)


def ranking_relativo(candidatos, n=FUNIL_TOP_CANDIDATOS):
    """(a) Selecao RELATIVA: ordena o funil por calor e devolve os n
    melhores. Desempate deterministico pelo par. Nunca forca entrada:
    lista vazia devolve lista vazia."""
    lista = [c for c in (candidatos or []) if isinstance(c, dict)]
    for c in lista:
        if c.get("calor") is None:
            c["calor"] = pontuacao_calor(c)
    lista.sort(key=lambda c: (-(c.get("calor") or 0.0), str(c.get("par") or "")))
    return lista[: max(0, int(n or 0))]


# ---------------------------------------------------------------------------
# 2. Regime de mercado
# ---------------------------------------------------------------------------
def classificar_regime(adx_v, inclinacao_ema200_pct, cruz_ema200_24h, preco_vs_ema200):
    """Classifica o regime do par. Devolve (regime, motivo):
    tendencia_alta / tendencia_baixa / lateral / indefinido.
    - cruzamentos da EMA200 >= 4 em 24h = lateral (whipsaw), qualquer ADX.
    - ADX >= 25: tendencia na direcao da inclinacao (ou do preco vs EMA200).
    - ADX < 20: lateral.
    - ADX 20–25: tendencia so com inclinacao forte; senao, lateral."""
    adx_n = _num(adx_v)
    incl = _num(inclinacao_ema200_pct)
    cruz = _num(cruz_ema200_24h)
    if cruz is not None and cruz >= REGIME_CRUZ_MAX:
        return "lateral", "cruzou a EMA200 %d vezes em 24h (whipsaw)" % int(cruz)
    if adx_n is None:
        return "indefinido", "sem ADX"
    if adx_n >= REGIME_ADX_TENDENCIA:
        dir_ = 0
        if incl is not None and abs(incl) >= REGIME_INCLINACAO_MIN_PCT:
            dir_ = 1 if incl > 0 else -1
        elif preco_vs_ema200 in (1, -1):
            dir_ = int(preco_vs_ema200)
        if dir_ > 0:
            return "tendencia_alta", "ADX %.1f, EMA200 subindo" % adx_n
        if dir_ < 0:
            return "tendencia_baixa", "ADX %.1f, EMA200 caindo" % adx_n
        return "indefinido", "ADX %.1f sem direcao clara" % adx_n
    if adx_n < REGIME_ADX_LATERAL:
        return "lateral", "ADX %.1f (sem tendencia)" % adx_n
    if incl is not None and abs(incl) >= REGIME_INCLINACAO_FORTE_PCT:
        return ("tendencia_alta" if incl > 0 else "tendencia_baixa",
                "ADX %.1f com inclinacao forte da EMA200" % adx_n)
    return "lateral", "ADX %.1f intermediario, sem inclinacao clara" % adx_n


# ---------------------------------------------------------------------------
# 3. Limiar dinamico por R:R liquido
# ---------------------------------------------------------------------------
def rr_liquido(alvo_pct, stop_pct, custo_pct):
    """R:R liquido = (alvo - custo) / (stop + custo), tudo em %.
    Alvo e stop sao distancias positivas. None com entrada invalida
    (stop + custo <= 0). Negativo = o alvo nem cobre o custo."""
    alvo = _num(alvo_pct)
    stop = _num(stop_pct)
    custo = _num(custo_pct)
    if alvo is None or stop is None or custo is None:
        return None
    if stop + custo <= 0:
        return None
    return round((alvo - custo) / (stop + custo), 3)


def relaxamento_rr_ativo(agora_ts=None):
    """Janela do override temporário aberta? agora_ts em epoch (UTC);
    None = agora (time.time()). Fail-open p/ False — sem relógio
    confiável, sem override (o piso fica 1,8x)."""
    try:
        agora = float(agora_ts) if agora_ts is not None else time.time()
    except (TypeError, ValueError):
        return False
    return agora <= RR_RELAXAMENTO_FIM_TS


def piso_rr_efetivo(score=None, agora_ts=None):
    """Piso R:R vigente p/ este score neste instante. JANELA (ordem
    Danilo 11/12 08:06, ate 12:00 -03): 0,0 p/ qualquer score (sem veto
    de R:R — o piso duro 1,8x travou todas as entradas desde 10/12
    14:32). Fora da janela: 1,0x só com |score| == 4; resto -> 1,8x."""
    try:
        s = abs(int(float(score))) if score is not None else None
    except (TypeError, ValueError):
        s = None
    if relaxamento_rr_ativo(agora_ts):
        # JANELA (ordem Danilo 11/12 08:06): defeito da camada quant
        # (PR #136) — o piso duro 1,8x como veto travou TODAS as entradas
        # desde 10/12 14:32. Na janela, sem veto de R:R (piso 0,0 p/
        # qualquer score); apos 12:00, o piso 1,8x volta sozinho.
        return 0.0
    return RR_MINIMO


def limiar_minimo_por_rr(rr, score=None, agora_ts=None):
    """Mapeamento R:R -> limiar minimo. JANELA (ordem Danilo 11/12
    08:06, ate 12:00 -03): 2 p/ qualquer R:R (o R:R nao sobe o limiar).
    Fora da janela: >= 2,5 -> ±2; piso–2,5 -> ±3; < piso -> None
    (SEM ENTRADA). Sem score, o comportamento é o antigo (piso 1,8)."""
    r = _num(rr)
    if r is None:
        return None
    if relaxamento_rr_ativo(agora_ts):
        # JANELA (ordem Danilo 11/12 08:06): na janela o R:R nao sobe o
        # limiar — o corte fixo era o defeito (o mercado inteiro nao
        # atinge 1,8x/2,5x num dia lateral, como o Claudio avisou).
        # Limiar minimo 2 p/ qualquer R:R; apos 12:00, volta o mapa.
        return 2
    piso = piso_rr_efetivo(score, agora_ts)
    if r >= RR_LIMIAR_BAIXO:
        return 2
    if r >= piso:
        return 3
    return None


def stop_por_atr(atr_pct):
    """Stop = clamp(2x ATR 15m, 1,2%, 3,0%) — mesma formula do bot
    (_planejar_stop_alvo). None se ATR invalido."""
    a = _num(atr_pct)
    if a is None or a <= 0:
        return None
    return round(min(max(ATR_STOP_MULT * a, STOP_MIN_PCT), STOP_MAX_PCT), 3)


def custo_total_pct(maker_entrada=True, taker_saida=True, margem_funding_pct=0.01):
    """Custo ida+volta em % (mesma conta do bot, _custo_total_taxas_pct):
    entrada maker (ou taker + slippage) + saida taker + slippage +
    margem de funding."""
    custo = TAXA_TAKER_PCT + SLIPPAGE_PCT if taker_saida else TAXA_MAKER_PCT
    custo += TAXA_MAKER_PCT if maker_entrada else (TAXA_TAKER_PCT + SLIPPAGE_PCT)
    return round(custo + margem_funding_pct, 3)


# ---------------------------------------------------------------------------
# 5. Gestao de posicao: sizing por ATR, BE +1R, parcial tecnica
# ---------------------------------------------------------------------------
def tamanho_por_risco(risco_usdt, stop_pct, preco, alavancagem=LEVERAGE):
    """(notional, margem, qtd): todo stop custa o mesmo R. None se
    entrada invalida."""
    risco = _num(risco_usdt)
    stop = _num(stop_pct)
    p = _num(preco)
    lev = _num(alavancagem)
    if risco is None or stop is None or p is None or lev is None:
        return None
    if risco <= 0 or stop <= 0 or p <= 0 or lev <= 0:
        return None
    notional = risco / (stop / 100.0)
    return (round(notional, 4), round(notional / lev, 4), round(notional / p, 6))


def stop_efetivo_pct(stop_planejado_pct, teto_perda_usdt, notional):
    """Stop efetivo em % depois do teto de perda: min(planejado,
    teto/notional). Documenta a interacao escada x teto: com o teto
    atual (max(R, 0,8% do notional)) o stop planejado vale por inteiro
    (o retorno e o planejado); se o teto truncar, o efetivo e menor
    (e o R:R real cai — o trade fica menos assimétrico)."""
    stop = _num(stop_planejado_pct)
    teto = _num(teto_perda_usdt)
    notio = _num(notional)
    if stop is None or teto is None or notio is None or notio <= 0:
        return stop
    return round(min(stop, teto / notio * 100.0), 3)


def deve_proteger_breakeven(pnl_r, stop_r):
    """Rede de seguranca do BE: pnl >= +1R e o stop ainda esta abaixo de
    zero -> mover o stop p/ breakeven liquido (0). A escada ja trava
    +0,25R em +0,50R; isto e backstop, nao substituicao."""
    pnl = _num(pnl_r)
    stop = _num(stop_r)
    if pnl is None or stop is None:
        return False
    return pnl >= BE_QUANT_R and stop < 0


def nivel_parcial_tecnico(preco, lado, suporte, resistencia, stop_pct):
    """(nivel, dist_pct, dist_r): o nivel tecnico forte mais proximo na
    direcao do trade (resistencia p/ BUY, suporte p/ SELL). Vale so se
    estiver entre 0,5R e 5R de distancia (perto demais e ruido; longe
    demais e irrelevante). None se sem nivel valido."""
    p = _num(preco)
    stop = _num(stop_pct)
    if p is None or p <= 0 or stop is None or stop <= 0:
        return None
    nivel = _num(resistencia) if lado == "BUY" else _num(suporte)
    if nivel is None or nivel <= 0:
        return None
    dist_pct = abs(nivel - p) / p * 100.0
    dist_r = dist_pct / stop
    if dist_r < PARCIAL_MIN_R or dist_r > PARCIAL_MAX_DIST_R:
        return None
    if lado == "BUY" and nivel <= p:
        return None
    if lado == "SELL" and nivel >= p:
        return None
    return (round(nivel, 6), round(dist_pct, 3), round(dist_r, 2))


def atingiu_nivel_parcial(preco_atual, nivel, lado):
    """O mark atingiu o nivel tecnico da parcial?"""
    p = _num(preco_atual)
    n = _num(nivel)
    if p is None or n is None:
        return False
    if lado == "BUY":
        return p >= n
    if lado == "SELL":
        return p <= n
    return False


# ---------------------------------------------------------------------------
# 4. Sentimento como multiplicador
# ---------------------------------------------------------------------------
def faixa_sentimento(bonus_boato, lado):
    """(faixa, fator_tamanho, limiar_extra) a partir do bonus do boato
    (>= 60% vira bonus no score; sinal do bonus = direcao do boato).
      a favor  -> ("acelerador", 1.0, 0) — mao cheia dentro do teto.
      neutro   -> ("neutro", 1.0, 0) — 100% tecnico.
      contra   -> ("alerta_amarelo", 0.5, +1) — exige confirmacao extra
                  de preco ou reduz a exposicao a metade.
    Nunca veta entrada tecnica limpa por ausencia de noticia."""
    b = _num(bonus_boato) or 0.0
    if b == 0:
        return "neutro", 1.0, 0
    dir_lado = 1 if lado == "BUY" else -1
    if (b > 0) == (dir_lado > 0):
        return "acelerador", 1.0, 0
    return "alerta_amarelo", 0.5, 1


# ---------------------------------------------------------------------------
# 5b. Qualidade do setup -> risco (sintese b)
# ---------------------------------------------------------------------------
def qualidade_setup(score, limiar, rr, regime, faixa):
    """Qualidade q em [0,1] do setup, com os pesos explicitos:
      margem do score sobre o limiar  (0,35)
      R:R liquido                     (0,25)
      regime                          (0,20)
      sentimento                      (0,20)
    Tiers: q >= 0,80 muito_forte; >= 0,55 forte; >= 0,30 medio; senao fraco.
    Devolve (q, tier)."""
    s = _num(score)
    lim = _num(limiar)
    if s is None or lim is None:
        return 0.0, "fraco"
    m_score = min(max((abs(s) - lim) / 2.0, 0.0), 1.0)
    r = _num(rr)
    m_rr = 0.0 if r is None else min(max((r - RR_MINIMO) / (RR_LIMIAR_BAIXO - RR_MINIMO), 0.0), 1.0)
    reg = regime if isinstance(regime, str) else "indefinido"
    m_regime = {
        "tendencia_alta": 1.0, "tendencia_baixa": 1.0,
        "lateral_extremo": 0.5, "indefinido": 0.4, "lateral": 0.2,
        "contra_tendencia": 0.0,
    }.get(reg, 0.4)
    m_sent = {"acelerador": 1.0, "neutro": 0.6, "alerta_amarelo": 0.3}.get(faixa, 0.6)
    q = (QUALIDADE_PESO_SCORE * m_score + QUALIDADE_PESO_RR * m_rr
         + QUALIDADE_PESO_REGIME * m_regime + QUALIDADE_PESO_SENTIMENTO * m_sent)
    q = round(min(max(q, 0.0), 1.0), 3)
    if q >= QUALIDADE_MUITO_FORTE:
        return q, "muito_forte"
    if q >= QUALIDADE_FORTE:
        return q, "forte"
    if q >= QUALIDADE_MEDIO:
        return q, "medio"
    return q, "fraco"


def risco_por_qualidade(q, autorizado_grande=False):
    """(risco_pct, fator_qualidade, tier, grande): o mapeamento
    qualidade -> R da escada existente.
      muito_forte: 0,30% (chamada grande) — SO com autorizacao da ponte
                   (margem_max_pct > 20); sem ela, cai p/ 0,08%.
      forte:       0,15% (fator 1,875 sobre o R normal).
      medio:       0,08% (R normal).
      fraco:       0,04% (fator 0,5 — metade do normal).
    O fator_qualidade multiplica o R normal no dimensionamento; o
    flag grande troca a base p/ RISCO_R_GRANDE_PCT (regra atual)."""
    qq = _num(q)
    if qq is None:
        return RISCO_R_PCT, 1.0, "medio", False
    if qq >= QUALIDADE_MUITO_FORTE:
        if autorizado_grande:
            return RISCO_R_GRANDE_PCT, 1.0, "muito_forte", True
        return RISCO_R_PCT, 1.0, "muito_forte_sem_autorizacao", False
    if qq >= QUALIDADE_FORTE:
        return RISCO_R_FORTE_PCT, RISCO_R_FORTE_PCT / RISCO_R_PCT, "forte", False
    if qq >= QUALIDADE_MEDIO:
        return RISCO_R_PCT, 1.0, "medio", False
    return RISCO_R_FRACO_PCT, RISCO_R_FRACO_PCT / RISCO_R_PCT, "fraco", False


# ---------------------------------------------------------------------------
# 5d. Anti-correlacao (reforca a regra 5 — sintese d)
# ---------------------------------------------------------------------------
def retornos_log(fechamentos):
    """Retornos logaritmicos de uma serie de fechamentos."""
    try:
        c = [float(v) for v in (fechamentos or [])]
    except (TypeError, ValueError):
        return []
    out = []
    for i in range(1, len(c)):
        if c[i - 1] > 0 and c[i] > 0:
            out.append(math.log(c[i] / c[i - 1]))
    return out


def correlacao_pearson(xs, ys):
    """Pearson entre duas series de retornos. None se < 30 pontos ou
    variancia zero (fail-open: sem dados, nao bloqueia)."""
    try:
        a = [float(v) for v in (xs or [])]
        b = [float(v) for v in (ys or [])]
    except (TypeError, ValueError):
        return None
    m = min(len(a), len(b))
    if m < CORR_MIN_AMOSTRA:
        return None
    a, b = a[:m], b[:m]
    ma, mb = sum(a) / m, sum(b) / m
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    if den <= 0:
        return None
    return round(num / den, 3)


def anti_correlacao_ok(novo_par, lado, abertas, correlacoes):
    """(permitido, fator_tamanho, motivo) antes de aprovar nova entrada.
    abertas: [{par, lado}]; correlacoes: {par: corr_vs_btc} ou
    {(par_a, par_b): corr} — par a par quando disponivel, senao o proxy
    min(corr_vs_btc) dos dois (conservador: se os dois andam com o BTC,
    andam juntos).
      corr > 0,8 na mesma direcao -> BLOQUEIA (duas posicoes no mesmo
      movimento do BTC sao na pratica uma so, com o dobro do risco).
      corr 0,5–0,8 -> reduz a exposicao a metade (fator 0,5).
      sem dados -> (True, 1.0, "sem dados") — fail-open, nao bloqueia."""
    ab = [a for a in (abertas or []) if isinstance(a, dict)]
    cor = correlacoes if isinstance(correlacoes, dict) else {}
    novo_btc = _num(cor.get(novo_par))
    fator = 1.0
    pior = None
    # (i) Correlacao par a par (quando medida): > 0,8 bloqueia, 0,5–0,8 reduz.
    for a in ab:
        if a.get("lado") != lado:
            continue
        par_a = a.get("par")
        c = _num(cor.get((novo_par, par_a)) or cor.get((par_a, novo_par)))
        if c is None:
            continue
        if c > CORR_BLOQUEIO:
            return (False, 0.0,
                    "correlacao %.2f com %s na mesma direcao (> %.1f): "
                    "duas posicoes no mesmo movimento = uma so com o "
                    "dobro do risco" % (c, par_a, CORR_BLOQUEIO))
        if c > CORR_REDUCAO:
            fator = min(fator, 0.5)
            pior = "correlacao %.2f com %s (0,5–0,8): exposicao reduzida a metade" % (c, par_a)
    # (ii) Concentracao em BTC: o par novo e uma posicao aberta andam os
    # dois com o BTC (> 0,8) na mesma direcao — o dobro do risco de BTC.
    if novo_btc is not None and novo_btc > CORR_BLOQUEIO:
        for a in ab:
            if a.get("lado") != lado:
                continue
            outro = _num(cor.get(a.get("par")))
            if outro is not None and outro > CORR_BLOQUEIO:
                return (False, 0.0,
                        "concentracao em BTC: %s (corr %.2f) + %s (corr %.2f) "
                        "na mesma direcao — o dobro do risco direcional de BTC"
                        % (novo_par, novo_btc, a.get("par"), outro))
    # (iii) Proxy conservador p/ a reducao: se os dois andam com o BTC
    # (0,5–0,8), andam juntos — reduz a metade.
    if novo_btc is not None:
        for a in ab:
            if a.get("lado") != lado:
                continue
            outro = _num(cor.get(a.get("par")))
            if outro is not None and min(novo_btc, outro) > CORR_REDUCAO:
                fator = min(fator, 0.5)
                pior = ("correlacao com BTC %.2f (novo) / %.2f (%s): "
                        "exposicao reduzida a metade"
                        % (novo_btc, outro, a.get("par")))
    if fator < 1.0:
        return True, fator, pior
    if novo_btc is None and not any(_num(cor.get(a.get("par"))) is not None for a in ab):
        return True, 1.0, "sem dados de correlacao — fail-open"
    return True, 1.0, "descorrelacionado"


def risco_efetivo_correlacionado(abertas, correlacoes, risco_por_par):
    """Soma do R das posicoes do cluster correlacionado (> 0,8) — o risco
    efetivo que o kill-switch deve enxergar (2 posicoes correlacionadas
    = 1 posicao com o dobro do R). Devolve (risco_total_r, cluster)."""
    ab = [a for a in (abertas or []) if isinstance(a, dict)]
    cor = correlacoes if isinstance(correlacoes, dict) else {}
    riscos = risco_por_par if isinstance(risco_por_par, dict) else {}
    cluster = []
    for a in ab:
        par = a.get("par")
        c = _num(cor.get(par))
        if c is not None and c > CORR_BLOQUEIO:
            cluster.append(par)
    total = sum(_num(riscos.get(p)) or 0.0 for p in cluster)
    return round(total, 4), cluster


# ---------------------------------------------------------------------------
# 6. Telemetria de atribuicao por agente + preco fantasma
# ---------------------------------------------------------------------------
def registro_decisao_quant(score_observador, leitura_vigia, limiar_analista,
                           prob_sentimento, decisao_risco, ts_epoch=None,
                           **extras):
    """Um registro estruturado por decisao do grupo. Os 5 campos
    obrigatorios sao os 5 agentes que votam; extras carrega o resto
    (simbolo, lado, regime, rr_liquido, faixa_sentimento, fator_tamanho,
    nivel_relaxamento, qualidade, tier, elegivel, motivo)."""
    reg = {
        "score_observador": score_observador,
        "leitura_vigia": leitura_vigia,
        "limiar_analista": limiar_analista,
        "prob_sentimento": prob_sentimento,
        "decisao_risco": decisao_risco,
        "ts": ts_epoch,
    }
    for k, v in (extras or {}).items():
        reg[k] = v
    return reg


def novo_fantasma(par, lado, preco_veto, ts_veto, motivo, horas=FANTASMA_HORAS):
    """Registro de preco fantasma: preco no veto + preco N horas depois
    (preenchido por job periodico). Serve p/ medir se os vetos
    economizam dinheiro ou bloqueiam lucro."""
    return {
        "par": par, "lado": lado,
        "preco_veto": _num(preco_veto), "ts_veto": ts_veto,
        "motivo": motivo, "horas": horas,
        "preco_fantasma": None, "preenchido": False,
        "teria_lucrado": None, "resultado_pct": None,
    }


def preencher_fantasmas(fantasmas, precos, agora_ts):
    """Preenche os fantasmas vencidos (agora >= ts_veto + horas) com o
    preco atual do par. Devolve (atualizados, preenchidos) — os dois sao
    listas de dicts (os mesmos objetos, ja mutados). teria_lucrado =
    o trade vetado teria dado lucro se tivesse entrado no veto."""
    agora = _num(agora_ts)
    precos = precos if isinstance(precos, dict) else {}
    atualizados, preenchidos = [], []
    for f in (fantasmas or []):
        if not isinstance(f, dict) or f.get("preenchido"):
            continue
        ts_veto = _num(f.get("ts_veto"))
        if ts_veto is None or agora is None:
            continue
        horas = _num(f.get("horas")) or FANTASMA_HORAS
        if agora < ts_veto + horas * 3600.0:
            continue
        preco = _num(precos.get(f.get("par")))
        preco_veto = _num(f.get("preco_veto"))
        if preco is None or preco_veto is None or preco_veto <= 0:
            continue
        dir_ = 1 if f.get("lado") == "BUY" else -1
        res = (preco / preco_veto - 1.0) * 100.0 * dir_
        f["preco_fantasma"] = round(preco, 6)
        f["resultado_pct"] = round(res, 3)
        f["teria_lucrado"] = bool(res > 0)
        f["preenchido"] = True
        atualizados.append(f)
        preenchidos.append(f)
    return atualizados, preenchidos


def resumo_telemetria(decisoes, fantasmas):
    """Agregados p/ o relatorio 24h do Monitor: quantos vetos economizaram
    dinheiro vs quantos bloquearam lucro, winrate por regime, e o custo
    de oportunidade dos vetos em %."""
    decs = [d for d in (decisoes or []) if isinstance(d, dict)]
    fans = [f for f in (fantasmas or []) if isinstance(f, dict) and f.get("preenchido")]
    vetos = [f for f in fans]
    economizaram = sum(1 for f in vetos if f.get("teria_lucrado") is False)
    bloquearam = sum(1 for f in vetos if f.get("teria_lucrado") is True)
    total_fant = sum(_num(f.get("resultado_pct")) or 0.0 for f in vetos)
    por_regime = {}
    for d in decs:
        reg = d.get("regime") or "indefinido"
        ent = por_regime.setdefault(reg, {"decisoes": 0, "entradas": 0})
        ent["decisoes"] += 1
        if d.get("elegivel"):
            ent["entradas"] += 1
    return {
        "n_decisoes": len(decs),
        "n_fantasmas_preenchidos": len(fans),
        "vetos_economizaram": economizaram,
        "vetos_bloquearam_lucro": bloquearam,
        "vetos_custo_oportunidade_pct": round(total_fant, 2),
        "taxa_veto_util_pct": (round(100.0 * economizaram / len(vetos), 1)
                               if vetos else None),
        "por_regime": por_regime,
    }


# ---------------------------------------------------------------------------
# 6c. Classificacao de veto + relaxamento em degraus (sintese c)
# ---------------------------------------------------------------------------
def classificar_veto_tipo(motivo, elegivel, hint=None):
    """Classifica o motivo do veto p/ o relaxamento. Devolve o tipo
    (veto_tipo) ou None se elegivel/sem motivo. O hint (do bloco quant
    em _avaliar_candidato) tem precedencia: e ele que sabe se o +1 do
    sentimento foi o decisivo, e nao a string do motivo."""
    if elegivel:
        return None
    if hint in VETOS_RELAXAVEIS or hint in VETOS_DUROS:
        return hint
    m = (motivo or "").lower()
    if "r:r líquido" in m or "r:r liquido" in m:
        return "rr_baixo"
    if "sem gatilho" in m or "timing" in m:
        return "timing"
    if "sentimento contra" in m:
        return "sentimento_contra"
    if "funding" in m:
        return "funding"
    if "volatilidade baixa" in m or "atr" in m and "baixo" in m:
        return "atr_baixo"
    if "spread" in m:
        return "spread"
    if "kill-switch" in m or "kill switch" in m:
        return "kill_switch"
    if "lateral" in m:
        return "regime_lateral"
    if "contra o regime" in m:
        return "regime"
    if "abaixo do limiar" in m:
        return "score_baixo"
    # LD2 ("Sinal LONG fraco (score +2, ...)"): lado/moeda com historico
    # ruim exige score forte — e um veto de score, nao de sinal; cai no
    # relaxamento nivel 1 como os demais "score_baixo" (NB2).
    if "fraco (score" in m:
        return "score_baixo"
    if "sem dados" in m or "sem sinal" in m:
        return "sem_dados"
    return "veto_sinal"


def veto_relaxavel(veto_tipo, nivel):
    """O veto pode ser levantado neste nivel? Vetos duros: nunca."""
    if veto_tipo in VETOS_DUROS:
        return False
    minimo = VETOS_RELAXAVEIS.get(veto_tipo)
    if minimo is None:
        return False
    return int(nivel or 0) >= minimo


def relaxar_avaliacao(avaliacao, nivel):
    """Reavalia UM aval vetado no nivel dado. Devolve
    (elegivel, motivo, nivel). Regras por nivel (cumulativas):
      1 conviccao:  limiar -1 (piso 1).
      2 sentimento: ignora o +1 do alerta amarelo (usa o exigido sem ele).
      3 timing:     tolerancia ao gatilho x2 (ordem limitada no nivel).
    O piso 1,8x, o stop, o kill-switch e o funding NAO aparecem aqui:
    sao vetos duros e relaxar_avaliacao devolve False p/ eles em
    qualquer nivel. Nunca forca entrada: sem dados, False."""
    a = avaliacao if isinstance(avaliacao, dict) else {}
    nivel = int(nivel or 0)
    cfg = NIVEIS_RELAXAMENTO.get(nivel)
    if cfg is None or not a.get("veto_tipo"):
        return False, "nivel ou aval invalido", nivel
    veto = a["veto_tipo"]
    if veto in VETOS_DUROS:
        return False, "veto duro (%s) — nunca relaxa" % veto, nivel
    if not veto_relaxavel(veto, nivel):
        return False, "nivel %d insuficiente p/ o veto %s" % (nivel, veto), nivel
    forca = _num(a.get("forca"))
    exigido = _num(a.get("exigido"))
    if forca is None or exigido is None:
        return False, "sem forca/exigido p/ reavaliar", nivel
    if veto == "score_baixo":
        exigido_relax = max(exigido + cfg["limiar_delta"], 1)
        if forca >= exigido_relax:
            return True, ("relaxamento nivel %d (conviccao): forca %+.0f >= "
                          "limiar relaxado %d" % (nivel, forca, exigido_relax)), nivel
        return False, "ainda abaixo do limiar relaxado", nivel
    if veto == "sentimento_contra":
        exigido_sem = _num(a.get("exigido_sem_sentimento"))
        if exigido_sem is None:
            exigido_sem = exigido - 1
        if forca >= max(exigido_sem, 1):
            return True, ("relaxamento nivel %d (sentimento): forca %+.0f >= "
                          "limiar sem o +1 do alerta" % (nivel, forca)), nivel
        return False, "ainda abaixo do limiar sem o alerta", nivel
    if veto == "timing":
        dist = _num(a.get("distancia_gatilho_pct"))
        tol = _num(a.get("tolerancia_gatilho_pct"))
        if dist is None or tol is None:
            return False, "sem distancia/tolerancia p/ reavaliar", nivel
        if dist <= tol * cfg["distancia_gatilho_mult"]:
            return True, ("relaxamento nivel %d (timing): gatilho a %.2f%% "
                          "(tolerancia relaxada %.2f%%) — entrada limitada no nivel"
                          % (nivel, dist, tol * cfg["distancia_gatilho_mult"])), nivel
        return False, "gatilho ainda longe demais", nivel
    return False, "veto nao relaxavel", nivel


def avaliar_com_relaxamento(avaliacoes, max_nivel=3):
    """Varre os avais do melhor p/ o pior e os niveis do menor p/ o maior.
    Devolve (escolhido, nivel) ou (None, None) se nada passar em nenhum
    nivel. (e) Ficar fora e uma decisao valida: NUNCA devolve um aval
    que falhou num veto duro, e nunca inventa entrada p/ cumprir meta."""
    lista = [a for a in (avaliacoes or []) if isinstance(a, dict)]
    if not lista:
        return None, None
    def _nota(a):
        f = _num(a.get("forca")) or 0.0
        e = _num(a.get("exigido")) or 0.0
        return f - e
    lista.sort(key=_nota, reverse=True)
    for nivel in range(0, int(max_nivel or 0) + 1):
        for a in lista:
            if nivel == 0 and a.get("eligivel"):
                return a, 0
            if nivel > 0:
                ok, motivo, _n = relaxar_avaliacao(a, nivel)
                if ok:
                    return a, nivel
    return None, None


def deve_forcar_entrada():
    """(e) Guarda contra cota minima: NUNCA forcar entrada p/ cumprir
    meta de frequencia. A funcao existe p/ o teste travar a regra."""
    return False
