"""Plano armado PRE-APROVADO: avaliacao deterministica p/ entrada imediata.

Causa que isto corrige (15/12): plano armado so gerava candidato de
VAGA no vigia (zeus_vigia.py: plano nao cria entrada) e, depois do
ACEITAR, o par no leque era pulado na varredura; a entrada dependia
do score tecnico do ciclo (lado = sinal do score) + ponte lenta.
XMR plano BUY na zona com score -2 nunca gerava pedido BUY.

Aqui: plano com campos numericos (stop/tp/margem/vol) + preco na
zona + volume >= vol_min + funding nao adverso + RR liquido >= 1,8
= aprovado na hora, sem ponte/score. Fail-closed: campo faltando,
expirado, fora da zona, vol/funding/RR ruins = nao entra (motivo).
Demo/kill/teto/spread/margem continuam nos portoes do bot
(_trade_executar_entrada_aprovada + _bloqueio_entrada).

V2 velocidade (15/12): plano aprovado FORA do leque (ex.: ENA na
zona com leque XMR+STRK) nao espera vigia/ponte ACEITAR: o bot
troca a vaga mais fraca (escolher_vaga_troca) e executa no MESMO
ciclo. Nunca troca moeda com posicao aberta nem vaga travada.
"""
import json
import math
from datetime import datetime, timezone

PLANOS_MAX = 8  # = vigia; 4 truncava ARB/LTC dos 6 planos (mira sem execucao)
RR_LIQUIDO_MIN = 1.8
VOL_MIN_PADRAO = 0.85
FUNDING_ADVERSO_MAX_PCT = 0.05  # mesmo veto do bot (por 8h)
FUNDING_EXTREMO_ABS_PCT = 0.10  # EUL 15/12: -0,2557% pagando long = squeeze lotado, nao vantagem
SCORE_CONTRA_FORTE = 3  # INJ 15/12: plano BUY executou com score -4, sem catalisador
STOP_MIN, STOP_MAX = 0.3, 5.0
TP_MIN, TP_MAX = 0.6, 15.0
MARGEM_MIN, MARGEM_MAX = 5.0, 40.0

# Perps TradFi (acoes/ETFs/commodities/pre-IPO) que EXISTEM na demo mas
# a conta demo NAO executa: ordem recusada com -4411 "Please sign
# TradFi-Perps agreement contract" (MU 16/12 06:36, vaga morta no
# leque). Causa: o snapshot DEMO_TRADING_USDT so filtrou
# quoteAsset=USDT + status=TRADING, sem olhar contractType/
# underlyingType do exchangeInfo. Lista = tickers TradFi presentes no
# snapshot; o filtro dinamico por contractType em buscar_universo_24h
# cobre listagens novas. Se o Danilo assinar o acordo um dia, esvaziar
# esta lista (decisao dele) reabilita tudo.
TRADFI_PERPS_SEM_ACORDO = frozenset({
    "AMZNUSDT", "COINUSDT", "CRCLUSDT", "EWJUSDT", "GOOGLUSDT",
    "HOODUSDT", "INTCUSDT", "KORUUSDT", "METAUSDT", "MSTRUSDT",
    "MUUSDT", "NVDAUSDT", "OPENAIUSDT", "PAYPUSDT", "PLTRUSDT",
    "QQQUSDT", "SAMSUNGUSDT", "SKHYNIXUSDT", "SOXLUSDT", "SOXSUSDT",
    "SPCXUSDT", "SPYUSDT", "TSLAUSDT", "XAGUSDT", "XAUUSDT",
    "XPDUSDT", "XPTUSDT",
})


def eh_tradfi_sem_acordo(par):
    """True p/ perp TradFi nao executavel na conta demo (-4411)."""
    return isinstance(par, str) and par.upper() in TRADFI_PERPS_SEM_ACORDO



def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def carregar_planos_exec(bruto, agora_ts=None):
    """Texto/dict de ponte_muse/planos.json -> lista limpa fail-closed.

    Exige campos numericos de execucao; plano so com motivo em texto
    (formato antigo) e DESCARTADO p/ execucao (segue valendo p/ vaga
    no vigia). Nunca levanta."""
    try:
        if isinstance(bruto, str):
            bruto = json.loads(bruto)
        if isinstance(bruto, dict):
            bruto = bruto.get("planos")
        if not isinstance(bruto, list):
            return []
    except Exception:
        return []
    agora = agora_ts if agora_ts is not None else datetime.now(timezone.utc).timestamp()
    planos, vistos = [], set()
    for item in bruto:
        if len(planos) >= PLANOS_MAX or not isinstance(item, dict):
            continue
        par = str(item.get("par") or "").upper().strip()
        lado = str(item.get("lado") or "").upper().strip()
        zmin, zmax = _num(item.get("zona_min")), _num(item.get("zona_max"))
        stop, tp = _num(item.get("stop_pct")), _num(item.get("tp_pct"))
        margem = _num(item.get("margem_max_pct"))
        vol_min = _num(item.get("vol_min"))
        if vol_min is None:
            vol_min = VOL_MIN_PADRAO
        if (eh_tradfi_sem_acordo(par)
                or not par.endswith("USDT") or par in vistos
                or lado not in ("BUY", "SELL")
                or zmin is None or zmax is None or not (0 < zmin <= zmax)
                or stop is None or not (STOP_MIN <= stop <= STOP_MAX)
                or tp is None or not (TP_MIN <= tp <= TP_MAX)
                or margem is None or not (MARGEM_MIN <= margem <= MARGEM_MAX)
                or not (0.5 <= vol_min <= 3.0)):
            continue
        exp = item.get("expira_em")
        if exp:
            try:
                ts = datetime.fromisoformat(str(exp).replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            if ts <= agora:
                continue
        vistos.add(par)
        planos.append({"par": par, "lado": lado, "zona_min": zmin,
                       "zona_max": zmax, "stop_pct": stop, "tp_pct": tp,
                       "margem_max_pct": margem, "vol_min": vol_min,
                       "motivo": str(item.get("motivo") or "")[:200],
                       "catalisador": item.get("catalisador") is True})
    return planos


def rr_liquido(stop_pct, tp_pct, custo_pct):
    stop, tp, custo = _num(stop_pct), _num(tp_pct), _num(custo_pct)
    if stop is None or tp is None or custo is None or stop + custo <= 0:
        return None
    return (tp - custo) / (stop + custo)


def avaliar_plano(plano, preco, vol_ratio, funding_pct, custo_pct,
                  score=None, catalisador=False):
    """(ok, motivo, rr_liq). Plano e pre-aprovacao, mas score fresco
    fortemente contra o lado veta sem catalisador fresco (INJ -4).
    Score fraco contra (-2..0 BUY) nao barra: plano antecipa virada.
    Sem score fresco = fail-closed. catalisador=True (arg ou plano)
    libera contra forte: noticia manda, tecnico atrasa."""
    if eh_tradfi_sem_acordo(str(plano.get("par") or "")):
        return False, "perp TradFi sem acordo na demo (-4411)", None
    preco, vol = _num(preco), _num(vol_ratio)
    if preco is None or preco <= 0:
        return False, "sem preco fresco", None
    if not (plano["zona_min"] <= preco <= plano["zona_max"]):
        return False, "fora da zona %.6g-%.6g (preco %.6g)" % (
            plano["zona_min"], plano["zona_max"], preco), None
    if vol is None or vol < plano["vol_min"]:
        return False, "volume %s < %.2fx" % (vol, plano["vol_min"]), None
    funding = _num(funding_pct)
    if funding is not None:
        adverso = funding if plano["lado"] == "BUY" else -funding
        if abs(funding) > FUNDING_EXTREMO_ABS_PCT:
            return False, "funding extremo squeeze %+.4f%%/8h" % funding, None
        if adverso > FUNDING_ADVERSO_MAX_PCT:
            return False, "funding adverso %+.4f%%/8h" % funding, None
    sc = _num(score)
    if sc is None:
        return False, "sem score fresco p/ plano armado", None
    contra = -sc if plano["lado"] == "BUY" else sc
    tem_catalisador = catalisador is True or plano.get("catalisador") is True
    if contra >= SCORE_CONTRA_FORTE and not tem_catalisador:
        return False, ("score fresco %+g contra %s sem catalisador"
                       % (sc, plano["lado"])), None
    rr = rr_liquido(plano["stop_pct"], plano["tp_pct"], custo_pct)
    if rr is None or rr < RR_LIQUIDO_MIN - 1e-9:
        return False, "RR liquido %s < 1,8x" % (
            round(rr, 3) if rr is not None else None), rr
    return True, ("plano pre-aprovado na zona: preco %.6g vol %.2fx "
                  "funding %s RRliq %.2fx" % (
                      preco, vol,
                      ("%+.4f%%" % funding) if funding is not None else "n/d",
                      rr)), rr


def escolher_vaga_troca(leque, abertos, travados, scores, pares_com_plano):
    """Vaga mais fraca p/ plano aprovado fora do leque entrar JA.

    leque: lista ordenada de pares (2 vagas). abertos/travados:
    conjuntos que NUNCA sao despejados (posicao aberta / trava do
    grupo). scores: {par: score fresco} (ausente = desconhecido,
    tratado como forte p/ nao despejar no escuro). pares_com_plano:
    pares do leque com plano armado vigente (pre-aprovados: so sao
    despejados se nao houver vaga sem plano). Fraqueza = menor
    |score| dentro da faixa (sem plano primeiro). Devolve o par a
    sair ou None (fail-closed: sem vaga elegivel, nao troca)."""
    leque = [p for p in (leque or []) if isinstance(p, str) and p]
    abertos = set(abertos or [])
    travados = set(travados or [])
    scores = scores or {}
    com_plano = set(pares_com_plano or [])
    elegiveis = [p for p in leque if p not in abertos and p not in travados]
    if not elegiveis:
        return None
    def _fraqueza(par):
        s = _num(scores.get(par))
        return (1 if par in com_plano else 0,
                abs(s) if s is not None else 99.0,
                leque.index(par))
    return min(elegiveis, key=_fraqueza)
