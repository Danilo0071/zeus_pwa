"""Backtest do trader Zeus sobre velas passadas (aprendizado acelerado).

Rejoga as regras de entrada (score + limiar dinamico, copias exatas das
formulas do bot) sobre velas publicas da Binance e simula as saidas com a
maquina de saida portada de ``simular_saida2`` (auditoria de vantagem).

REGRAS DESTE MODULO:
- Nao importa o bot e nao importa nenhuma funcao de execucao/ordem.
  Nao executa ordens: so le klines publicos (REST, sem chave) e le/escreve
  B2 pelas funcoes injetadas (``b2_baixar``/``b2_salvar`` passadas pelo bot,
  mesmo padrao de ``registrar_resultado_moeda_b2``).
- Replay sem look-ahead: o sinal do candle ``t`` so usa closes <= ``t`` e
  a entrada e no open do candle seguinte (``t+1``).
- A maquina de saida sobre candles e CONSERVADORA: dentro de cada candle
  o extremo adverso e checado ANTES de armar degraus/BE/parcial, ou seja,
  o backtest subestima levemente os ganhos e nunca os infla.
- Classificacao do motivo segue o simulador do audit (``simular_saida2``):
  stop > 0 -> STEP_TRAILING_TP; stop == be_stop -> BREAKEVEN_STOP; senao
  STOP_LOSS. Como ``be_stop`` (0,60) > 0, o ramo BREAKEVEN_STOP e
  inalcançavel no simulador — o audit tambem registra 0% BREAKEVEN_STOP.
  (O bot ao vivo classifica stop == BE_STOP como BREAKEVEN_STOP; e por
  isso o historico vivo TEM breakevens e o simulador nao.)
- Nenhum candidato e aplicado pelo modulo: ele so relata. Aplicar um
  candidato suportado e uma mudanca separada, com aprovacao do Danilo.
"""

import json
import math
import time

import numpy as np
import requests

# ---------------------------------------------------------------------------
# Constantes — calibragem viva C-B (RELATORIO §4.1 passo 5; audit §A.4).
# Estes valores DESCREVEM a calibragem para o replay; o modulo nao muda
# nenhuma constante do bot.
# ---------------------------------------------------------------------------

CUSTO_PCT = 0.10            # custo inicial: notional x 0,10% (audit §A.2)
OV_SL_PCT = 0.06404         # overshoot em STOP_LOSS (% do notional)
OV_OUT_PCT = 0.00320        # overshoot nas demais saidas (% do notional)
BE_TRIG_USDT = 1.20         # lucro liquido que arma a trava de empate
BE_STOP_USDT = 0.60         # stop liquido apos a trava
STEP_USDT = 2.00            # degrau do trailing
STEP_BUF_USDT = 0.20        # degrau N arma com pnl >= N*STEP + BUF
TIMEOUT_MIN = 240           # timeout (so sem degrau armado)
CAP_MIN = 240               # teto de vida da posicao
PARCIAL_EM_USDT = 2.20      # parcial 50% dispara quando o degrau 1 arma
PARCIAL_FRACAO = 0.5
MAKER_ECONOMIA_PCT = 0.05   # economia maker sobre a fracao fechada
TICK_SEG = 3                # tick do simulador (3 s)
MAX_CAPITAL_PCT = 0.05      # margem por trade: 5% do saldo (descricao)
LEVERAGE = 2                # alavancagem (descricao)
STOP_ATR_USDT = 1.86        # stop ATR que prende na pratica (config B)
MAX_PERDA_NOTIONAL_PCT = 0.80  # teto de perda por trade (% do notional)
LIMITE_DRAWDOWN_PCT = 20.0  # barra do cheque do limite de 30% (§4.3)

UNIVERSO_PADRAO = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT")
ESTUDOS_CHAVE = "memoria/estudos_mercado.json"
CANDIDATOS = ("BASE", "FLOOR3", "FLOOR2", "TIMEOUT120", "GATE")


# ---------------------------------------------------------------------------
# Score / limiar — copias autocontidas com as MESMAS formulas do bot
# (bot L1688-1824 e L1965-2047; o harness prova a igualdade).
# ---------------------------------------------------------------------------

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


def calcular_score_de_candles(k15, k1h):
    """Score de -4 a +4 a partir de candles ja fechados (mesma formula de
    ``calcular_sinal_tecnico`` do bot). ``k15``/``k1h``: listas de
    (open, high, low, close, volume[, close_ms]) com o candle avaliado por
    ultimo. Devolve None sem historico suficiente. ``funding_pct`` e None
    (o replay nao usa funding; o custo 0,10% ja cobre a reserva)."""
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
        "funding_pct": None,
        "componentes": {"ema15m": s1, "ema1h": s2, "rsi": s3, "mom2h": s4},
        "tend_15m": s1,
        "tend_1h": s2,
        "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "preco": c15[-1],
        "ema200_1h": round(ema200_1h, 4) if ema200_1h is not None else None,
        "cruz_ema200": cruz_ema200,
    }


def _limiar_resultado(limiar, motivo, base, dist, cruz, atr, vol, fallback=False):
    return {"limiar": int(limiar), "motivo": motivo, "base": int(base),
            "dist_ema200_pct": (round(float(dist), 4) if dist is not None else None),
            "cruz_ema200": (int(cruz) if cruz is not None else None),
            "atr_pct": atr, "vol_ratio": vol, "fallback": bool(fallback)}


def limiar_dinamico_replay(simbolo, lado, sinal, base=2, faixa_1_ativa=True,
                           score_min=1):
    """Limiar dinamico com as MESMAS regras R1-R5 de ``limiar_dinamico`` do
    bot, mas com o config INJETADO (base / faixa ±1 / piso) em vez de lido
    do B2 — o replay usa o config vigente na execucao (o bot nao guarda o
    config por data; aproximacao documentada no RELATORIO §4.5)."""
    if not sinal:
        return _limiar_resultado(2, "limiar_fallback_sem_sinal", base, None, None, None, None, True)
    try:
        ema200 = sinal.get("ema200_1h")
        preco = sinal.get("preco")
        if ema200 is None or not preco:
            return _limiar_resultado(2, "limiar_fallback_sem_ema200", base, None,
                                     sinal.get("cruz_ema200"), sinal.get("atr_pct"),
                                     sinal.get("vol_ratio"), True)
        dirn = 1 if lado == "BUY" else -1
        dist = dirn * (float(preco) - float(ema200)) / float(ema200) * 100.0
        cruz = int(sinal.get("cruz_ema200") or 0)
        atr = sinal.get("atr_pct")
        vol = sinal.get("vol_ratio")
        if dist < 0:
            # R1/R1f DOMINAM e são ABSOLUTOS (3/4, nunca base+1/base+2): R2–R5 não somam.
            if abs(dist) >= 0.50:
                limiar, motivos = 4, ["contra-regime forte"]  # R1f
            else:
                limiar, motivos = 3, ["contra-regime"]        # R1
        else:
            ajustes, motivos = 0, []
            r4 = dist >= 0.50
            r5 = vol is not None and float(vol) >= 1.5 and dist >= 0.30
            if 2 <= cruz <= 3:                    # R2: mercado que cruza muito
                ajustes += 1
                motivos.append("cruz EMA200 2-3")
            if atr is not None and float(atr) >= 0.30:  # R3: ATR alto
                ajustes += 1
                motivos.append("ATR>=0,30%")
            if faixa_1_ativa:
                if r4:                            # R4: tendência forte a favor
                    ajustes -= 1
                    motivos.append("tendencia forte")
                if r5:                            # R5: volume em spike com tendência
                    ajustes -= 1
                    motivos.append("volume em spike")
            elif r4 or r5:
                motivos.append("faixa_1_desligada_media_1m")
            limiar = max(1, min(4, base + ajustes))
        motivo = "+".join(motivos) if motivos else "base"
        if vol is None:
            motivo += "+vol=None"
        if limiar < score_min:
            limiar = score_min
            motivo += "+piso_env"
        if limiar > 4:
            limiar = 4
        return _limiar_resultado(limiar, motivo, base, dist, cruz, atr, vol, False)
    except Exception:
        return _limiar_resultado(2, "limiar_fallback_erro", base, None,
                                 sinal.get("cruz_ema200"), sinal.get("atr_pct"),
                                 sinal.get("vol_ratio"), True)


# ---------------------------------------------------------------------------
# Maquina de saida portada de simular_saida2 (audit, harness_calibragem.py)
# ---------------------------------------------------------------------------

def _motivo_por_stop(stop, be_stop):
    """Mesma precedencia do simulador: stop > 0 -> STEP; stop == be_stop ->
    BREAKEVEN; senao STOP_LOSS. (Com be_stop > 0 o ramo BREAKEVEN_STOP
    nunca dispara — igual ao simulador.)"""
    if stop > 0:
        return "STEP_TRAILING_TP"
    if abs(stop - be_stop) < 1e-9:
        return "BREAKEVEN_STOP"
    return "STOP_LOSS"


def simular_saida_caminhos(pnl_matriz, notional, stop_usdt,
                           be_trig=BE_TRIG_USDT, be_stop=BE_STOP_USDT,
                           step=STEP_USDT, buf=STEP_BUF_USDT,
                           timeout_min=TIMEOUT_MIN, alvo_liq=None,
                           cap_min=CAP_MIN, parcial_em=None, fracao=PARCIAL_FRACAO):
    """Porta vetorizada de ``simular_saida2`` sobre caminhos de PnL dados.

    ``pnl_matriz``: array (n, T) com o PnL em USDT apos cada tick de 3 s,
    JA incluindo o custo inicial (o caminho nasce em ``-notional*0,10%``).
    Ordem por tick, identica ao simulador: alvo fixo -> degrau -> BE (so
    sem degrau armado) -> stop-hit -> TIMEOUT (so sem degrau armado) ->
    CAP apos o loop. Com ``parcial_em`` (ex.: 2,20) aplica a parcial 50%
    de ``simular_parcial2`` (economia maker sobre a fracao fechada; o
    resto segue a escada; se o caminho sem parcial sai primeiro, a
    parcial assume esse mesmo valor).
    Devolve uma lista de dicts {realizado, motivo, dur_min, parcial}."""
    pnl_matriz = np.asarray(pnl_matriz, dtype=float)
    if pnl_matriz.ndim == 1:
        pnl_matriz = pnl_matriz.reshape(1, -1)
    n, n_ticks = pnl_matriz.shape
    max_ticks = cap_min * 60 // TICK_SEG
    t_lim = min(n_ticks, max_ticks)
    timeout_ticks = timeout_min * 60 // TICK_SEG if timeout_min else None
    ov_sl = notional * OV_SL_PCT / 100.0
    ov_out = notional * OV_OUT_PCT / 100.0
    maker_economia = (notional * MAKER_ECONOMIA_PCT / 100.0) * fracao

    stop = np.full(n, -stop_usdt)
    ult = np.zeros(n, dtype=int)
    ativo = np.ones(n, dtype=bool)
    realizado = np.zeros(n)
    motivo = np.full(n, "", dtype=object)
    dur_min = np.zeros(n)
    # Estado da parcial (espelho de simular_parcial2).
    parcial_feita = np.zeros(n, dtype=bool)
    real_parc = np.zeros(n)
    stop_r = np.full(n, -stop_usdt)
    ult_r = np.zeros(n, dtype=int)
    ativo_r = np.ones(n, dtype=bool)
    tem_parcial = parcial_em is not None

    for t in range(t_lim):
        if not ativo.any() and (not tem_parcial or not ativo_r.any()):
            break
        pnl = pnl_matriz[:, t]
        tick_n = t + 1  # o simulador conta os ticks a partir de 1
        if ativo.any():
            idx = np.where(ativo)[0]
            if alvo_liq is not None:
                hit = pnl[idx] >= alvo_liq
                if hit.any():
                    j = idx[hit]
                    realizado[j] = alvo_liq - ov_out
                    motivo[j] = "ALVO_FIXO"
                    dur_min[j] = tick_n * TICK_SEG / 60.0
                    ativo[j] = False
                    idx = np.where(ativo)[0]
                    if len(idx) == 0 and (not tem_parcial or not ativo_r.any()):
                        break
            if step is not None and len(idx):
                nn = np.floor((pnl[idx] - buf) / step + 1e-9).astype(int)
                armou = (nn >= 1) & (nn > ult[idx])
                if armou.any():
                    j = idx[armou]
                    stop[j] = np.maximum(stop[j], nn[armou] * step)
                    ult[j] = nn[armou]
            if be_trig and be_trig > 0 and len(idx):
                be = (ult[idx] == 0) & (pnl[idx] >= be_trig) & (stop[idx] < be_stop)
                if be.any():
                    stop[idx[be]] = be_stop
            if len(idx):
                sai = pnl[idx] <= stop[idx]
                if sai.any():
                    j = idx[sai]
                    s = stop[j]
                    m = np.where(s > 0, "STEP_TRAILING_TP",
                                 np.where(np.abs(s - be_stop) < 1e-9, "BREAKEVEN_STOP", "STOP_LOSS"))
                    ov = np.where(m == "STOP_LOSS", ov_sl, ov_out)
                    realizado[j] = s - ov
                    motivo[j] = m
                    dur_min[j] = tick_n * TICK_SEG / 60.0
                    ativo[j] = False
            if timeout_ticks is not None and tick_n == timeout_ticks:
                to = ativo & (ult == 0)
                if to.any():
                    j = np.where(to)[0]
                    realizado[j] = pnl[j] - ov_out
                    motivo[j] = "TIMEOUT"
                    dur_min[j] = tick_n * TICK_SEG / 60.0
                    ativo[j] = False
        if tem_parcial and ativo_r.any():
            idxr = np.where(ativo_r)[0]
            toca = (~parcial_feita[idxr]) & ativo[idxr] & (pnl[idxr] >= parcial_em)
            if toca.any():
                j = idxr[toca]
                parcial_feita[j] = True
                real_parc[j] += fracao * parcial_em + maker_economia
                if step is not None:
                    nn = np.floor((pnl[j] - buf) / step + 1e-9).astype(int)
                    ult_r[j] = np.maximum(ult_r[j], nn)
                    stop_r[j] = np.maximum(stop_r[j], nn * step)
                else:
                    stop_r[j] = np.maximum(stop_r[j], be_stop)
            if step is not None:
                nn = np.floor((pnl[idxr] - buf) / step + 1e-9).astype(int)
                armou = (nn >= 1) & (nn > ult_r[idxr])
                if armou.any():
                    j = idxr[armou]
                    stop_r[j] = np.maximum(stop_r[j], nn[armou] * step)
                    ult_r[j] = nn[armou]
            sai_r = parcial_feita[idxr] & (pnl[idxr] <= stop_r[idxr])
            if sai_r.any():
                j = idxr[sai_r]
                real_parc[j] += (1 - fracao) * (stop_r[j] - ov_out)
                ativo_r[j] = False
            saiu_p0 = (~ativo[idxr]) & (~parcial_feita[idxr]) & ativo_r[idxr]
            if saiu_p0.any():
                j = idxr[saiu_p0]
                real_parc[j] = realizado[j]
                ativo_r[j] = False
    if ativo.any():
        j = np.where(ativo)[0]
        realizado[j] = pnl_matriz[j, t_lim - 1] - ov_out
        motivo[j] = "CAP_240MIN"
        dur_min[j] = t_lim * TICK_SEG / 60.0
        ativo[j] = False
    if tem_parcial and ativo_r.any():
        j = np.where(ativo_r)[0]
        sem_parcial = ~parcial_feita[j]
        if sem_parcial.any():
            jj = j[sem_parcial]
            real_parc[jj] = realizado[jj]
        com_parcial = parcial_feita[j]
        if com_parcial.any():
            jj = j[com_parcial]
            real_parc[jj] += (1 - fracao) * (pnl_matriz[jj, t_lim - 1] - ov_out)
        ativo_r[j] = False

    out = []
    for i in range(n):
        out.append({
            "realizado": float(real_parc[i]) if tem_parcial else float(realizado[i]),
            "motivo": str(motivo[i]),
            "dur_min": float(dur_min[i]),
            "parcial": bool(parcial_feita[i]) if tem_parcial else False,
        })
    return out


def simular_saida_trajetoria(pnl_caminho, notional, stop_usdt, **kwargs):
    """Um unico caminho de PnL (lista de valores por tick de 3 s, ja com o
    custo inicial). Devolve {realizado, motivo, dur_min, parcial}."""
    return simular_saida_caminhos([list(pnl_caminho)], notional, stop_usdt, **kwargs)[0]


def simular_saida_candles(candles, lado, entrada_preco, notional, stop_usdt,
                          be_trig=BE_TRIG_USDT, be_stop=BE_STOP_USDT,
                          step=STEP_USDT, buf=STEP_BUF_USDT,
                          timeout_min=TIMEOUT_MIN, parcial_em=PARCIAL_EM_USDT,
                          fracao=PARCIAL_FRACAO):
    """Maquina de saida sobre candles de 15m (o replay do backtest).

    ``candles``: lista de (open, high, low, close, volume) a partir do
    candle de entrada (entrada no open de ``candles[0]``). ``lado``:
    "BUY"/"LONG" ou "SELL"/"SHORT". Ordem conservadora por candle:
    extremo adverso (stop) -> extremo favoravel (degrau/BE/parcial) ->
    close (stop, caso o preco tenha recuado abaixo do stop armado) ->
    TIMEOUT (240 min, so sem degrau) / CAP_240MIN. Devolve
    {realizado, motivo, dur_min, parcial, n_velas}."""
    dirn = 1 if (lado or "").upper() in ("BUY", "LONG") else -1
    custo = notional * CUSTO_PCT / 100.0
    ov_sl = notional * OV_SL_PCT / 100.0
    ov_out = notional * OV_OUT_PCT / 100.0
    maker_economia = (notional * MAKER_ECONOMIA_PCT / 100.0) * fracao

    def pnl_de(preco):
        return dirn * (float(preco) - float(entrada_preco)) / float(entrada_preco) * notional - custo

    stop = -stop_usdt
    ult = 0
    parcial_feita = False
    real_parc = 0.0

    def _sair(nivel_stop, dur, motivo_forcado=None):
        mot = motivo_forcado or _motivo_por_stop(nivel_stop, be_stop)
        ov = ov_sl if mot == "STOP_LOSS" else ov_out
        if parcial_feita:
            # Resto (1-fracao) sai no nivel do stop com overshoot de saida
            # (mesma convencao de simular_parcial2: ov_out no resto).
            realizado = real_parc + (1 - fracao) * (nivel_stop - ov_out)
        else:
            realizado = nivel_stop - ov
        return {"realizado": float(realizado), "motivo": mot,
                "dur_min": float(dur), "parcial": bool(parcial_feita),
                "n_velas": None}

    for i, cd in enumerate(candles):
        _o, h, l, c, _v = cd[0], cd[1], cd[2], cd[3], cd[4]
        fim_min = (i + 1) * 15.0
        meio_min = i * 15.0 + 7.5
        # 1) Extremo adverso primeiro (conservador): stop com o stop vigente.
        adv = l if dirn > 0 else h
        if pnl_de(adv) <= stop:
            r = _sair(stop, meio_min)
            r["n_velas"] = i + 1
            return r
        # 2) Extremo favoravel: arma degraus / BE / parcial.
        fav = h if dirn > 0 else l
        pnl_fav = pnl_de(fav)
        if step is not None:
            nn = int(math.floor((pnl_fav - buf) / step + 1e-9))
            if nn >= 1 and nn > ult:
                stop = max(stop, nn * step)
                ult = nn
        if ult == 0 and be_trig and pnl_fav >= be_trig and stop < be_stop:
            stop = be_stop
        if parcial_em is not None and not parcial_feita and pnl_fav >= parcial_em:
            parcial_feita = True
            real_parc = fracao * parcial_em + maker_economia
        # 3) Close: o preco pode ter recuado abaixo do stop recem-armado.
        if pnl_de(c) <= stop:
            r = _sair(stop, fim_min)
            r["n_velas"] = i + 1
            return r
        # 4) TIMEOUT (so sem degrau armado) / CAP aos 240 min.
        if fim_min >= timeout_min:
            if ult == 0:
                realizado = pnl_de(c) - ov_out
                if parcial_feita:  # inalcançavel: parcial arma o degrau 1
                    realizado = real_parc + (1 - fracao) * (pnl_de(c) - ov_out)
                return {"realizado": float(realizado), "motivo": "TIMEOUT",
                        "dur_min": float(fim_min), "parcial": bool(parcial_feita),
                        "n_velas": i + 1}
            realizado = pnl_de(c) - ov_out
            if parcial_feita:
                realizado = real_parc + (1 - fracao) * (pnl_de(c) - ov_out)
            return {"realizado": float(realizado), "motivo": "CAP_240MIN",
                    "dur_min": float(fim_min), "parcial": bool(parcial_feita),
                    "n_velas": i + 1}
    # Fim dos candles sem saida (replay so entra com >=16 candles depois
    # da entrada, entao isto so acontece com dados curtos).
    return {"realizado": float(pnl_de(candles[-1][3]) - ov_out),
            "motivo": "FIM_DE_DADOS", "dur_min": float(len(candles) * 15),
            "parcial": bool(parcial_feita), "n_velas": len(candles)}


# ---------------------------------------------------------------------------
# Klimes publicos da Binance (REST, sem chave)
# ---------------------------------------------------------------------------

def buscar_klines_publicos(simbolo, intervalo, limite=1000, inicio_ms=None,
                           fim_ms=None, base_url="https://fapi.binance.com"):
    """Candles FECHADOS da Binance Futures (publico, sem chave), paginacao
    de 1000/chamada. Devolve [(open, high, low, close, volume, close_ms)].
    O ultimo candle (ainda em formacao) e descartado."""
    out = []
    start = inicio_ms
    end = fim_ms if fim_ms is not None else int(time.time() * 1000)
    while True:
        params = {"symbol": simbolo, "interval": intervalo, "limit": 1000}
        if start is not None:
            params["startTime"] = int(start)
        params["endTime"] = int(end)
        r = requests.get("%s/fapi/v1/klines" % base_url, params=params, timeout=(4, 7))
        if r.status_code != 200:
            raise RuntimeError("klines %s %s: HTTP %d" % (simbolo, intervalo, r.status_code))
        dados = r.json()
        if not dados:
            break
        for k in dados:
            out.append((float(k[1]), float(k[2]), float(k[3]), float(k[4]),
                        float(k[5]), int(k[6])))
            if limite is not None and len(out) >= limite:
                break
        if limite is not None and len(out) >= limite:
            break
        if len(dados) < 1000:
            break
        start = int(dados[-1][6]) + 1
        if start >= end:
            break
    if out:
        out = out[:-1]  # descarta o candle em formacao
    return out[:limite] if limite is not None else out


# ---------------------------------------------------------------------------
# Estatistica: t de Welch (duas amostras, bilateral)
# ---------------------------------------------------------------------------

def _betacf(a, b, x):
    """Fracao continua da beta incompleta (Numerical Recipes)."""
    MAXIT, EPS, FPMIN = 200, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (a + b + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def _betainc_reg(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _t_p_bilateral(t, df):
    """p bilateral da distribuicao t de Student."""
    if df <= 0:
        return 1.0
    x = df / (df + t * t)
    return _betainc_reg(df / 2.0, 0.5, x)


def welch_t_p(amostra_a, amostra_b):
    """(t, p, df) de Welch entre duas amostras de resultados por trade.
    Devolve (None, None, None) sem amostra suficiente."""
    a = [float(x) for x in amostra_a]
    b = [float(x) for x in amostra_b]
    if len(a) < 2 or len(b) < 2:
        return None, None, None
    ma = sum(a) / len(a)
    mb = sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    se2 = va / len(a) + vb / len(b)
    if se2 <= 0:
        return 0.0, 1.0, 0.0
    t = (ma - mb) / math.sqrt(se2)
    df = se2 * se2 / ((va / len(a)) ** 2 / (len(a) - 1) + (vb / len(b)) ** 2 / (len(b) - 1))
    return t, _t_p_bilateral(t, df), df


def _media_dp(amostra):
    a = [float(x) for x in amostra]
    if not a:
        return None, None
    m = sum(a) / len(a)
    if len(a) < 2:
        return m, 0.0
    dp = math.sqrt(sum((x - m) ** 2 for x in a) / (len(a) - 1))
    return m, dp


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def _notional_vivo(saldo_ref, fator_risco):
    return float(saldo_ref) * MAX_CAPITAL_PCT * LEVERAGE * float(fator_risco or 1.0)


def _stop_vivo(notional):
    """Stop em USDT: 1,86 (ATR que prende) limitado pelo teto de 0,80% do
    notional, igual ao bot."""
    teto = notional * MAX_PERDA_NOTIONAL_PCT / 100.0
    return min(STOP_ATR_USDT, teto)


def _sinais_do_simbolo(k15, k1h, inicio_ms, fim_ms, limiar_config):
    """Lista de sinais por candle 15m fechado dentro da janela: um dict
    por candle com score/limiar/preco/close_ms. So usa closes <= t."""
    base = 2
    faixa_off = set()
    if isinstance(limiar_config, dict):
        try:
            base = int(limiar_config.get("base", 2))
        except (TypeError, ValueError):
            base = 2
        if base not in (2, 3):
            base = 2
        faixa_off = set(limiar_config.get("faixa_1_off") or [])
    sinais = []
    for t, cd in enumerate(k15):
        close_ms = cd[5] if len(cd) > 5 else None
        if close_ms is None:
            continue
        if close_ms < inicio_ms or close_ms >= fim_ms:
            continue
        if t < 99:
            continue
        k15_j = k15[max(0, t - 99):t + 1]
        k1h_ate_t = [k for k in k1h if (k[5] if len(k) > 5 else 0) <= close_ms]
        if len(k1h_ate_t) < 30:
            continue
        k1h_j = k1h_ate_t[-260:]
        sinal = calcular_score_de_candles(k15_j, k1h_j)
        if sinal is None:
            continue
        simbolo = None  # preenchido pelo chamador
        sinais.append({"idx_15m": t, "close_ms": close_ms, "sinal": sinal,
                       "simbolo": simbolo})
    return sinais


def _rodar_candidato(sinais_por_simbolo, k15_por_simbolo, candidato,
                     notional, stop_usdt, backfill_stats):
    """Replay de UM candidato sobre os sinais pre-computados. Devolve a
    lista de trades simulados (dicts)."""
    trades = []
    # Posicoes abertas: simbolo -> idx do ultimo candle ocupado; e a lista
    # de intervalos (entrada_idx, saida_idx) para o teto de 2 simultaneas.
    ocupado_ate = {}
    intervalos = []
    for simbolo in sorted(sinais_por_simbolo):
        sinais = sinais_por_simbolo[simbolo]
        k15 = k15_por_simbolo[simbolo]
        for s in sinais:
            t = s["idx_15m"]
            sinal = s["sinal"]
            score = int(sinal["score"])
            lado = "BUY" if score > 0 else "SELL"
            lim = limiar_dinamico_replay(
                simbolo, lado, sinal,
                base=s.get("limiar_base", 2),
                faixa_1_ativa=s.get("limiar_faixa1", True),
                score_min=1)
            limiar = int(lim["limiar"])
            if candidato == "FLOOR3":
                limiar = max(limiar, 3)
            elif candidato == "FLOOR2":
                limiar = max(limiar, 2)
            if abs(score) < limiar:
                continue
            if candidato == "GATE" and backfill_stats:
                _d = backfill_stats.get("por_moeda_lado") or {}
                st = _d.get((simbolo, lado))
                if st is None:
                    st = _d.get("%s|%s" % (simbolo, lado))
                if isinstance(st, dict):
                    moeda_ruim = (int(st.get("n") or 0) >= 5
                                  and (st.get("winrate") or 0) < 0.35
                                  and (st.get("media") or 0) < 0)
                    if moeda_ruim and abs(score) < max(limiar, 3):
                        continue
            if t + 1 >= len(k15):
                continue
            entrada_idx = t + 1
            if ocupado_ate.get(simbolo, -1) >= entrada_idx:
                continue
            abertos = sum(1 for (a, b) in intervalos if a <= entrada_idx < b)
            if abertos >= 2:
                continue
            # Precisa de 16 candles apos a entrada para o timeout/cap.
            if entrada_idx + 15 >= len(k15):
                continue
            entrada_preco = k15[entrada_idx][0]
            timeout = 120 if candidato == "TIMEOUT120" else TIMEOUT_MIN
            saida = simular_saida_candles(
                k15[entrada_idx:entrada_idx + 17], lado, entrada_preco,
                notional, stop_usdt, timeout_min=timeout)
            n_velas = int(saida.get("n_velas") or 16)
            saida_idx = entrada_idx + n_velas
            ocupado_ate[simbolo] = saida_idx - 1
            intervalos.append((entrada_idx, saida_idx))
            trades.append({
                "simbolo": simbolo, "lado": lado, "score": score,
                "limiar": limiar, "entrada_ms": k15[entrada_idx][5] if len(k15[entrada_idx]) > 5 else 0,
                "entrada_preco": entrada_preco,
                "realizado": float(saida["realizado"]),
                "motivo": saida["motivo"], "dur_min": float(saida["dur_min"]),
                "parcial": bool(saida.get("parcial")),
            })
    trades.sort(key=lambda tr: tr["entrada_ms"])
    return trades


def _agregar(trades):
    """Agregados de uma lista de trades: n/media/winrate/ganho/perda/RR/
    motivos/duracao. Media None sem trades."""
    if not trades:
        return {"n": 0, "media": None, "winrate": None, "ganho_medio": None,
                "perda_media": None, "rr": None, "motivos": {},
                "dur_media": None, "timeout_pct": None}
    vals = [t["realizado"] for t in trades]
    media, _dp = _media_dp(vals)
    wins = [v for v in vals if v > 0]
    losses = [v for v in vals if v <= 0]
    motivos = {}
    for t in trades:
        motivos[t["motivo"]] = motivos.get(t["motivo"], 0) + 1
    motivos_pct = {m: round(100.0 * c / len(trades), 1) for m, c in motivos.items()}
    gm = sum(wins) / len(wins) if wins else 0.0
    pm = sum(losses) / len(losses) if losses else 0.0
    return {"n": len(trades), "media": round(media, 4),
            "winrate": round(100.0 * len(wins) / len(trades), 1),
            "ganho_medio": round(gm, 4), "perda_media": round(pm, 4),
            "rr": round(gm / abs(pm), 3) if pm else None,
            "motivos": motivos_pct,
            "dur_media": round(sum(t["dur_min"] for t in trades) / len(trades), 1),
            "timeout_pct": motivos_pct.get("TIMEOUT", 0.0)}


def _drawdown_max(resultados, saldo_ref):
    """Drawdown maximo pico-a-vale da curva acumulada, em % do saldo de
    referencia. Devolve (dd_pct, pior_dia_iso)."""
    pico = float(saldo_ref)
    curva = float(saldo_ref)
    dd_max = 0.0
    for r in resultados:
        curva += float(r)
        if curva > pico:
            pico = curva
        if pico > 0:
            dd = (pico - curva) / pico * 100.0
            if dd > dd_max:
                dd_max = dd
    return round(dd_max, 2)


def rodar_backtest(dias=90, simbolos=UNIVERSO_PADRAO, b2_baixar=None,
                   b2_salvar=None, saldo_ref=4680.0, fator_risco=1.0,
                   limiar_config=None, backfill_stats=None, agora=None,
                   buscar_klines_fn=None):
    """Replay completo. ``buscar_klines_fn(simbolo, intervalo, limite,
    inicio_ms, fim_ms)`` injeta os candles (padrao: REST publica).
    Sem ``b2_baixar``/``b2_salvar`` nao escreve nada (so calcula).
    Devolve (resultado, resumo_texto, info) — ``info`` traz as escritas
    feitas (chaves B2) e notas."""
    agora_ts = int(agora) if agora is not None else int(time.time())
    fim_ms = agora_ts * 1000
    inicio_ms = fim_ms - int(dias) * 86400 * 1000
    corte_ms = inicio_ms + (fim_ms - inicio_ms) * 2 // 3  # in/out: 2/3 - 1/3
    buscar = buscar_klines_fn or (lambda s, i, l, a, b: buscar_klines_publicos(s, i, l, a, b))
    notional = _notional_vivo(saldo_ref, fator_risco)
    stop_usdt = _stop_vivo(notional)
    base_cfg = 2
    faixa_off = set()
    if isinstance(limiar_config, dict):
        try:
            base_cfg = int(limiar_config.get("base", 2))
        except (TypeError, ValueError):
            base_cfg = 2
        if base_cfg not in (2, 3):
            base_cfg = 2
        faixa_off = set(limiar_config.get("faixa_1_off") or [])

    sinais_por_simbolo = {}
    k15_por_simbolo = {}
    notas = []
    for simbolo in simbolos:
        try:
            k15 = buscar(simbolo, "15m", 10000, inicio_ms - 3 * 86400 * 1000, fim_ms)
            k1h = buscar(simbolo, "1h", 10000, inicio_ms - 13 * 86400 * 1000, fim_ms)
        except Exception as e:
            notas.append("klines %s falharam: %s" % (simbolo, e))
            continue
        if not k15 or not k1h:
            notas.append("klines %s vazios" % simbolo)
            continue
        k15_por_simbolo[simbolo] = k15
        sinais = _sinais_do_simbolo(k15, k1h, inicio_ms, fim_ms, limiar_config)
        for s in sinais:
            s["simbolo"] = simbolo
            s["limiar_base"] = base_cfg
            s["limiar_faixa1"] = simbolo not in faixa_off
        sinais_por_simbolo[simbolo] = sinais

    resultado = {
        "ts": agora_ts, "janela_dias": int(dias),
        "universo": list(simbolos), "saldo_ref": float(saldo_ref),
        "fator_risco": float(fator_risco or 1.0),
        "notional": round(notional, 2), "stop_usdt": round(stop_usdt, 4),
        "candidatos": [], "recomendado": None, "notas": notas,
    }
    base_out = None
    por_candidato = {}
    for candidato in CANDIDATOS:
        if candidato == "GATE" and not backfill_stats:
            resultado["candidatos"].append({
                "nome": "GATE", "n": 0, "media": None, "winrate": None,
                "t_vs_base": None, "p_vs_base": None, "drawdown_max_pct": None,
                "limite_30_pass": None, "suportado": False,
                "motivo": "pulado: backfill ainda nao aplicado"})
            continue
        trades = _rodar_candidato(sinais_por_simbolo, k15_por_simbolo,
                                  candidato, notional, stop_usdt, backfill_stats)
        por_candidato[candidato] = trades
        out_trades = [t for t in trades if t["entrada_ms"] >= corte_ms]
        in_trades = [t for t in trades if t["entrada_ms"] < corte_ms]
        agg_out = _agregar(out_trades)
        agg_in = _agregar(in_trades)
        dd = _drawdown_max([t["realizado"] for t in trades], saldo_ref)
        limite_pass = dd is not None and dd < LIMITE_DRAWDOWN_PCT
        cand = {"nome": candidato, "n": len(trades),
                "n_in": agg_in["n"], "n_out": agg_out["n"],
                "media": agg_out["media"], "media_in": agg_in["media"],
                "winrate": agg_out["winrate"], "winrate_in": agg_in["winrate"],
                "t_vs_base": None, "p_vs_base": None,
                "drawdown_max_pct": dd, "limite_30_pass": bool(limite_pass),
                "suportado": False, "motivo": ""}
        if candidato == "BASE":
            base_out = [t["realizado"] for t in out_trades]
            cand["motivo"] = "referencia"
        else:
            if base_out is not None and out_trades:
                t_v, p_v, _df = welch_t_p([t["realizado"] for t in out_trades], base_out)
                cand["t_vs_base"] = round(t_v, 3) if t_v is not None else None
                cand["p_vs_base"] = round(p_v, 4) if p_v is not None else None
            media_out = agg_out["media"]
            media_in = agg_in["media"]
            media_base = None
            if base_out:
                media_base, _ = _media_dp(base_out)
            ok_media = (media_out is not None and media_base is not None
                        and media_out > media_base)
            ok_p = cand["p_vs_base"] is not None and cand["p_vs_base"] < 0.05
            ok_n = agg_out["n"] >= 20
            ok_sinal = (media_out is not None and media_in is not None
                        and (media_out > 0) == (media_in > 0))
            if ok_media and ok_p and ok_n and ok_sinal and limite_pass:
                cand["suportado"] = True
                cand["motivo"] = "suportado"
            else:
                faltas = []
                if not ok_media:
                    faltas.append("media out-of-sample nao vence a BASE")
                if not ok_p:
                    faltas.append("p>=0,05 vs BASE")
                if not ok_n:
                    faltas.append("n_out<20")
                if not ok_sinal:
                    faltas.append("inversao de sinal in/out")
                if not limite_pass:
                    faltas.append("limite 30%%: drawdown %.1f%%" % dd)
                cand["motivo"] = "; ".join(faltas) if faltas else "sem suporte"
        resultado["candidatos"].append(cand)
        if cand["suportado"] and resultado["recomendado"] is None:
            resultado["recomendado"] = candidato

    # Agregados da BASE (todos os trades) por score/moeda/direcao/limiar.
    trades_base = por_candidato.get("BASE", [])
    def _por(chave):
        grupos = {}
        for t in trades_base:
            grupos.setdefault(t[chave], []).append(t)
        return {str(k): _agregar(v) for k, v in sorted(grupos.items(), key=lambda kv: str(kv[0]))}
    resultado["por_score"] = _por("score") if trades_base else {}
    resultado["por_moeda"] = _por("simbolo") if trades_base else {}
    resultado["por_direcao"] = _por("lado") if trades_base else {}
    resultado["por_limiar"] = _por("limiar") if trades_base else {}
    resultado["n_setups_base"] = len(trades_base)

    resumo = resumo_texto_backtest(resultado)
    info = {"escritas": [], "notas": notas}

    if b2_baixar is not None and b2_salvar is not None:
        try:
            estudos = b2_baixar(ESTUDOS_CHAVE)
            if not isinstance(estudos, dict):
                estudos = {}
            guardado = {k: v for k, v in resultado.items()}
            guardado["por_score"] = {k: v for k, v in resultado["por_score"].items()}
            estudos["backtest"] = guardado
            if b2_salvar(ESTUDOS_CHAVE, estudos):
                info["escritas"].append(ESTUDOS_CHAVE)
            # Arquivos-resumo: ate 4, um por moeda com n>=5 setups (BASE).
            por_moeda_n = {}
            for t in trades_base:
                por_moeda_n[t["simbolo"]] = por_moeda_n.get(t["simbolo"], 0) + 1
            feitas = 0
            for simbolo in sorted(por_moeda_n, key=lambda s: -por_moeda_n[s]):
                if feitas >= 4 or por_moeda_n[simbolo] < 5:
                    continue
                agg = resultado["por_moeda"].get(simbolo, {})
                media = agg.get("media")
                ok = (media or 0) > 0
                prefixo = "acerto" if ok else "erro"
                chave = "estudo_trade/%s_backtest_%s_%d.json" % (prefixo, simbolo, agora_ts)
                rec = resultado["candidatos"]
                sup = [c["nome"] for c in rec if c.get("suportado")]
                doc = {
                    "topico": "Backtest %s: %d setups, media %s USDT/trade" % (
                        simbolo, por_moeda_n[simbolo],
                        ("%+.2f" % media) if media is not None else "n/d"),
                    "resumo": ("Backtest %d dias (%s): %d setups, media %s USDT/trade, "
                               "acerto %s%%. Candidato suportado: %s. "
                               "Drawdown maximo (BASE): %s%%."
                               % (dias, simbolo, por_moeda_n[simbolo],
                                  ("%+.2f" % media) if media is not None else "n/d",
                                  agg.get("winrate"),
                                  (sup[0] if sup else "nenhum"),
                                  [c.get("drawdown_max_pct") for c in rec if c["nome"] == "BASE"][0] if rec else None)),
                    "tipo": "padrao_positivo" if ok else "alerta_negativo",
                    "criado_em": agora_ts,
                    "simbolo": simbolo, "lado": "BOTH",
                    "resultado_liquido_usdt": media,
                    "taxas_usdt": None, "motivo": "backtest: agregado de %d setups simulados" % por_moeda_n[simbolo],
                    "score": None, "duracao_min": None,
                    "fonte": "backtest", "n_setups": por_moeda_n[simbolo],
                }
                if b2_salvar(chave, doc):
                    info["escritas"].append(chave)
                feitas += 1
        except Exception as e:
            info["notas"].append("escrita B2 falhou: %s" % e)
    return resultado, resumo, info


def resumo_texto_backtest(resultado):
    """Resumo curto em pt-BR para o Telegram."""
    linhas = ["📊 Backtest (%d dias, %s): %d setups (BASE)."
              % (resultado.get("janela_dias"), ", ".join(resultado.get("universo") or []),
                 resultado.get("n_setups_base", 0))]
    for c in resultado.get("candidatos", []):
        media = c.get("media")
        linhas.append("• %s: n_out=%s, media out %s USDT/trade, drawdown %s%%, %s"
                      % (c["nome"], c.get("n_out"),
                         ("%+.2f" % media) if media is not None else "n/d",
                         c.get("drawdown_max_pct"),
                         ("✅ SUPORTADO" if c.get("suportado") else c.get("motivo", ""))))
    rec = resultado.get("recomendado")
    linhas.append("Recomendado: %s (nenhum candidato e aplicado por este modulo)."
                  % (rec or "nenhum"))
    if resultado.get("notas"):
        linhas.append("Notas: " + "; ".join(resultado["notas"]))
    return "\n".join(linhas)
