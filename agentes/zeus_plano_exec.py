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
RR_LIQUIDO_MIN = 1.8  # playbook 15/12 vencedor
RR_LIQUIDO_MIN_GRANDE = 1.45  # Danilo 21/12 20:23: A+ regua baixa direto, criterio maior = catalisador/anomalia+vol+zona+tamanho
RR_LIQUIDO_MIN_CACA_8H = 1.45  # compat: nao espera mais 8h
CACA_8H_HORAS = 8.0
# Danilo 21/12 (historia do vendedor): balcao pinga = peixe pequeno,
# bateu US$2 liquidos (taxas pagas) fecha e busca a proxima; vaga
# grande deixa correr lucro alto. Pinga aceita RR menor porque o
# alvo e curto e a saida e rapida (PINGA_TP no bot).
RR_LIQUIDO_MIN_PINGA = 2.50 / 1.50  # geometria CEO/Danilo 21/12
ALVO_LIQUIDO_PINGA_USD = 2.50
RISCO_LIQUIDO_MAX_PINGA_USD = 1.50
STOP_MIN_PINGA_PCT = 0.5  # stop fora do ruido; sem geometria nao pinga
BALCOES = ("pinga", "grande", "forte")
# Danilo 28/12 19:04 (Sim expresso): as 3 vagas com margem 10% so na
# melhor oportunidade. Forte nao e 1/dia: dispara varias vezes quando
# os gates fortes batem; candidato mediano nao arma maior.
MARGEM_FORTE_PCT = 10.0
VOL_MIN_FORTE = 1.20
RR_LIQUIDO_MIN_FORTE = 2.2
VOL_ANOMALIA_FORTE = 1.50  # catalisador OU anomalia OU vol>=1,50
SPREAD_MAX_FORTE_PCT = 0.10  # aplicado no loop (spread demo medido)
# Danilo 28/12 19:21 (Sim): regra 2R nas 3 vagas. Ganho sempre maior
# que a perda: R = perda maxima real (menor entre cerca US$6, teto
# 0,40% do notional e stop tecnico c/ custo). So arma com alvo
# liquido >=2,5R e ganho travavel >=2R (trailing 0,5R: pico 2,5R
# trava 2R). Saida de lucro abaixo de +1R proibida (exceto
# invalidacao); BE so apos +1R; trailing arma +1,5R dist 0,5R.
CERCA_PREJUIZO_MAX_USD = 6.00
TETO_PERDA_NOTIONAL_PCT = 0.40
ALVO_LIQUIDO_MIN_R = 2.5
GANHO_TRAVAVEL_MIN_R = 2.0
BE_ARMA_R = 1.0
TRAILING_ARMA_R = 1.5
TRAILING_DISTANCIA_R = 0.5


def risco_maximo_real_usd(notional_usd, stop_pct, custo_pct=0.10):
    """R real: menor cerca/teto0,40%/stop tecnico. None sem dados."""
    notional, stop, custo = _num(notional_usd), _num(stop_pct), _num(custo_pct)
    if notional is None or notional <= 0 or stop is None or custo is None:
        return None
    return min(CERCA_PREJUIZO_MAX_USD,
               notional * TETO_PERDA_NOTIONAL_PCT / 100.0,
               notional * (stop + custo) / 100.0)


def validar_regra_2r(plano, custo_pct, saldo_usdt=None, alavancagem=4.0):
    """(ok, motivo, info). Com saldo, calcula R/alvo em USD; sem
    saldo, valida campos alvo_liquido_r/ganho_travavel_r se o plano
    os trouxer (CEO), senao nao inventa denominador."""
    custo = _num(custo_pct)
    if custo is None:
        return False, "regra 2R: sem custo fresco", {}
    alvo_r = _num((plano or {}).get("alvo_liquido_r"))
    travavel_r = _num((plano or {}).get("ganho_travavel_r"))
    saldo = _num(saldo_usdt)
    margem = _num((plano or {}).get("margem_max_pct"))
    if margem is None:
        margem = _num((plano or {}).get("margem_pct"))
    info = {}
    if saldo is not None and saldo > 0 and margem is not None:
        notional = saldo * margem / 100.0 * float(alavancagem or 4.0)
        r_usd = risco_maximo_real_usd(notional, plano.get("stop_pct"), custo)
        if r_usd is None or r_usd <= 0:
            return False, "regra 2R: R real invalido", {}
        alvo_usd = notional * (_num(plano.get("tp_pct")) - custo) / 100.0
        alvo_r = alvo_usd / r_usd
        if travavel_r is None:
            travavel_r = alvo_r - TRAILING_DISTANCIA_R
        info = {"r_usd": round(r_usd, 6), "alvo_usd": round(alvo_usd, 6),
                "alvo_r": round(alvo_r, 6),
                "ganho_travavel_r": round(travavel_r, 6),
                "notional_usd": round(notional, 6)}
    if alvo_r is None and travavel_r is None:
        return True, "regra 2R sem saldo/campos: RR do balcao manda", info
    if alvo_r is not None and alvo_r < ALVO_LIQUIDO_MIN_R - 1e-9:
        return False, ("regra 2R: alvo liquido %.2fR < 2,5R "
                       "(ganho tem que ser maior que a perda)" % alvo_r), info
    if travavel_r is not None and travavel_r < GANHO_TRAVAVEL_MIN_R - 1e-9:
        return False, ("regra 2R: ganho travavel %.2fR < 2R" % travavel_r), info
    return True, "regra 2R ok alvo %.2fR travavel %.2fR" % (
        alvo_r or 0.0, travavel_r or 0.0), info


def stop_regra_2r(pico_pnl_usd, stop_atual_usd, r_usd):
    """Trava de lucro 2R: pico<1R nao trava lucro (stop<=0); BE em
    +1R (stop 0); trailing arma +1,5R dist 0,5R trava min +1R.
    Nunca recua trava ja salva acima do teto calculado."""
    pico, stop, r = _num(pico_pnl_usd), _num(stop_atual_usd), _num(r_usd)
    if pico is None or stop is None or r is None or r <= 0:
        return stop_atual_usd
    if pico < BE_ARMA_R * r:
        return min(stop, 0.0) if stop > 0 else stop
    if pico < TRAILING_ARMA_R * r:
        return max(stop, 0.0) if stop <= 0 else stop
    return max(stop, BE_ARMA_R * r, pico - TRAILING_DISTANCIA_R * r)

VOL_MIN_PADRAO = 0.85
VOL_FATOR_TAMANHO_BAIXO = 0.5  # Danilo 18/12: vol<0,85 c/ catalisador = metade do tamanho, nao veto


def fator_tamanho_volume(vol_ratio, vol_min, catalisador):
    """0,5 se volume abaixo do piso COM catalisador fresco; 1,0 caso
    contrario (vol ok, ou sem catalisador = barrado em avaliar_plano)."""
    vol, vmin = _num(vol_ratio), _num(vol_min)
    if vol is not None and vmin is not None and vol < vmin and catalisador is True:
        return 1.0  # rollback 15/12: sem lane metade
    return 1.0
FUNDING_ADVERSO_MAX_PCT = 0.05  # mesmo veto do bot (por 8h)
FUNDING_EXTREMO_ABS_PCT = 0.10  # EUL 15/12: -0,2557% pagando long = squeeze lotado, nao vantagem
SCORE_CONTRA_FORTE = 3  # INJ 15/12: plano BUY executou com score -4, sem catalisador
SCORE_PLANO_MIN = 1  # Danilo 21/12 20:23: score>=2 pos-15/12 revertido; score e direcao, nao veto
STOP_MIN, STOP_MAX = 0.3, 5.0
STOP_MIN_PRINCIPAL_PCT = 1.0  # Danilo 21/12 20:25: principal/A+ sem stop de ruido 0,6% (XMR 15/12 stop1,5%)
TP_MIN, TP_MAX = 0.6, 15.0
TP_MIN_PINGA = 0.3  # alvo US$2 em notional grande = tp_pct curto
MARGEM_MIN, MARGEM_MAX = 5.0, 40.0
# Auto-replanejo/auto-arme (16/12): plano fora da zona alem disto nao
# espera vencer em silencio; com candidato fresco passando nos gates
# (score/vol/RR/funding) a zona e recentrada no preco fresco. Dentro
# de 1% segue mira (perto, nao perseguir ruido). Validade curta: plano
# auto nao vira tese velha; a cada varredura reconcilia de novo.
REPLANEJO_DIST_ZONA_PCT = 1.0


def tp_minimo_geometria(stop_pct, rr_min=1.8, custo=0.10):
    return min(TP_MAX, math.ceil((rr_min * (stop_pct + custo) + custo) / 0.05) * 0.05)
PLANO_AUTO_VALIDADE_MIN = 90
PLANO_AUTO_ZONA_MEIA_PCT = 0.35  # +-0,35%: +-0,2% vencia em minutos
SCORE_AUTO_MIN = 1
CUSTO_PADRAO_PCT = 0.10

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


def _salvar_objetos_json(texto):
    """Objetos JSON validos embutidos num texto malformado, na ordem.
    Varre cada '{' com raw_decode; o que nao parseia e pulado.
    Nunca levanta; teto de objetos p/ texto gigante nao travar."""
    objetos, dec, i = [], json.JSONDecoder(), 0
    try:
        while i < len(texto) and len(objetos) < 200:
            i = texto.find("{", i)
            if i < 0:
                break
            try:
                obj, fim = dec.raw_decode(texto, i)
            except Exception:
                i += 1
                continue
            if isinstance(obj, dict) and obj.get("par"):
                objetos.append(obj)
                i = fim
            else:
                i += 1
    except Exception:
        pass
    return objetos


def carregar_planos_exec(bruto, agora_ts=None):
    """Texto/dict de ponte_muse/planos.json -> lista limpa fail-closed.

    Exige campos numericos de execucao; plano so com motivo em texto
    (formato antigo) e DESCARTADO p/ execucao (segue valendo p/ vaga
    no vigia). Nunca levanta."""
    try:
        if isinstance(bruto, str):
            try:
                bruto = json.loads(bruto)
            except Exception:
                # Danilo 23/12 (destrave tecnico): planos.json
                # malformado (falta ]}, aspa, virgula) NAO mata todos
                # os planos. Salva cada objeto {...} que parseia
                # sozinho; o objeto quebrado e descartado e os
                # validos seguem p/ os mesmos gates de sempre.
                bruto = _salvar_objetos_json(bruto)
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
        stop = _num(item.get("stop_pct"))
        tp = _num(item.get("tp_pct"))
        if tp is None:  # alias legado: aceitar, nunca descartar em silencio
            tp = _num(item.get("alvo_pct"))
        margem = _num(item.get("margem_max_pct"))
        if margem is None:
            margem = _num(item.get("margem_pct"))
        vol_min = _num(item.get("vol_min"))
        if vol_min is None:
            vol_min = VOL_MIN_PADRAO
        vol_min = max(VOL_MIN_PADRAO, vol_min)  # clamp piso, nao descarte
        balcao = str(item.get("balcao") or "").lower().strip() or None
        if balcao not in BALCOES:
            balcao = None
        if balcao == "forte":
            vol_min = max(VOL_MIN_FORTE, vol_min)
        alvo_liq = _num(item.get("alvo_liquido_usd"))
        if balcao == "pinga" and (alvo_liq is None or alvo_liq <= 0):
            alvo_liq = ALVO_LIQUIDO_PINGA_USD
        risco_max = _num(item.get("risco_liquido_max_usd"))
        if balcao == "pinga" and (risco_max is None or risco_max <= 0):
            risco_max = RISCO_LIQUIDO_MAX_PINGA_USD
        tp_min = TP_MIN_PINGA if balcao == "pinga" else TP_MIN
        if (eh_tradfi_sem_acordo(par)
                or not par.endswith("USDT") or par in vistos
                or lado not in ("BUY", "SELL")
                or zmin is None or zmax is None or not (0 < zmin <= zmax)
                or stop is None or not (STOP_MIN <= stop <= STOP_MAX)
                or tp is None or not (tp_min <= tp <= TP_MAX)
                or margem is None or not (MARGEM_MIN <= margem <= MARGEM_MAX)
                or not (VOL_MIN_PADRAO <= vol_min <= 3.0)):  # piso 0,85 nao fura
            continue
        if balcao == "forte" and (abs(margem - MARGEM_FORTE_PCT) > 1e-9
                                  or stop < STOP_MIN_PRINCIPAL_PCT):
            continue  # forte: margem 10 exata e stop >=1,0, sem escalar
        exp = item.get("expira_em") or item.get("expira")
        if not exp:
            continue  # fail-closed: plano sem validade nao executa
        if exp:
            try:
                ts = datetime.fromisoformat(str(exp).replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            if ts <= agora:
                continue
        # Danilo 21/12 20:23: pinga legado com geometria do playbook
        # (RRliq>=1,8) vira vaga principal e usa escada; pinga abaixo
        # disso segue rejeitado visivel em avaliar_plano, sem silencio.
        if balcao == "pinga":
            _rr_legado = rr_liquido(stop, tp, CUSTO_PADRAO_PCT)
            if _rr_legado is not None and _rr_legado >= RR_LIQUIDO_MIN - 1e-9:
                balcao, alvo_liq, risco_max = None, None, None
        if balcao != "pinga" and stop < STOP_MIN_PRINCIPAL_PCT:
            _fator_stop = STOP_MIN_PRINCIPAL_PCT / stop
            stop, tp = STOP_MIN_PRINCIPAL_PCT, min(TP_MAX, tp * _fator_stop); tp = max(tp, tp_minimo_geometria(stop, 1.45 if balcao == "grande" else 1.8))
        vistos.add(par)
        planos.append({"par": par, "lado": lado, "zona_min": zmin,
                       "zona_max": zmax, "stop_pct": stop, "tp_pct": tp,
                       "margem_max_pct": margem, "vol_min": vol_min,
                       "motivo": str(item.get("motivo") or "")[:200],
                       "expira_em": exp or None,
                       "origem": str(item.get("origem") or "")[:40] or None,
                       "balcao": balcao, "alvo_liquido_usd": alvo_liq,
                       "risco_liquido_max_usd": risco_max,
                       "validado_muse": item.get("validado_muse") is True,
                       "alvo_liquido_r": _num(item.get("alvo_liquido_r")),
                       "ganho_travavel_r": _num(item.get("ganho_travavel_r")),
                       "catalisador": item.get("catalisador") is True,
                       "anomalia": item.get("anomalia") is True,
                       "fallback_caca": item.get("fallback_caca") is True,
                       "caca_8h": item.get("caca_8h") is True,
                       "criado_em": (item.get("criado_em")
                                     or item.get("registrado_em")
                                     or item.get("ts"))})
    return planos


def rr_liquido(stop_pct, tp_pct, custo_pct):
    stop, tp, custo = _num(stop_pct), _num(tp_pct), _num(custo_pct)
    if stop is None or tp is None or custo is None or stop + custo <= 0:
        return None
    return (tp - custo) / (stop + custo)


def tp_pct_para_alvo_liquido(alvo_usd, notional_usd, custo_pct):
    """tp_pct (% de preco) p/ liquido ~= alvo_usd: movimento bruto
    precisa pagar alvo + custo ida/volta (% do notional)."""
    alvo, notional, custo = _num(alvo_usd), _num(notional_usd), _num(custo_pct)
    if alvo is None or notional is None or custo is None or notional <= 0:
        return None
    return alvo / notional * 100.0 + custo


def pnl_liquido_estimado(notional_usd, movimento_pct, custo_pct,
                         funding_usd=0.0):
    """Liquido estimado: notional x (movimento - custo)% - funding pago.
    funding_usd > 0 = pagou; < 0 = recebeu."""
    notional, mov, custo = _num(notional_usd), _num(movimento_pct), _num(custo_pct)
    fund = _num(funding_usd)
    if notional is None or mov is None or custo is None or fund is None:
        return None
    return notional * (mov - custo) / 100.0 - fund


def margem_para_risco(risco_usd, alavancagem, stop_pct, custo_pct=0.0):
    """Margem (USD) p/ risco liquido = risco_usd:
    margem = risco / (alavancagem x (stop+custo)%)."""
    risco, lev = _num(risco_usd), _num(alavancagem)
    stop, custo = _num(stop_pct), _num(custo_pct)
    if None in (risco, lev, stop, custo) or lev <= 0 or stop + custo <= 0:
        return None
    return risco * 100.0 / (lev * (stop + custo))


def geometria_pinga(stop_pct, custo_pct, alavancagem=2.0,
                    alvo_usd=ALVO_LIQUIDO_PINGA_USD,
                    risco_max_usd=RISCO_LIQUIDO_MAX_PINGA_USD):
    """(margem_usd, tp_pct, rr_liq) da geometria pinga ou None se a
    estrutura nao der (stop no ruido <0,5%)."""
    stop = _num(stop_pct)
    if stop is None or stop < STOP_MIN_PINGA_PCT:
        return None
    margem = margem_para_risco(risco_max_usd, alavancagem, stop, custo_pct)
    if margem is None:
        return None
    tp = tp_pct_para_alvo_liquido(alvo_usd, margem * alavancagem, custo_pct)
    return margem, tp, rr_liquido(stop, tp, custo_pct)


def deve_fechar_pinga(pnl_liquido_usd, alvo_usd=ALVO_LIQUIDO_PINGA_USD):
    """Gatilho pinga: liquido (ja sem taxas/funding) >= alvo fecha."""
    pnl, alvo = _num(pnl_liquido_usd), _num(alvo_usd)
    return bool(pnl is not None and alvo is not None and alvo > 0
                and pnl >= alvo)


def motivo_localizacao(lado, var_24h_pct=None, rsi=None,
                       ema200_dist_pct=None, catalisador=False):
    """LONG alto / SHORT fundo barra sem catalisador (Danilo 16/12).
    LONG: (var24h>+5% e RSI>65) ou EMA200>+3%. SHORT espelho."""
    if catalisador is True:
        return None
    var, r, dist = _num(var_24h_pct), _num(rsi), _num(ema200_dist_pct)
    lado = str(lado or "").upper()
    if lado == "BUY":
        if var is not None and r is not None and var > 5.0 and r > 65:
            return ("localizacao: LONG no topo var24h %+.2f%% (>+5%%) "
                    "e RSI %.1f (>65) sem catalisador" % (var, r))
        if dist is not None and dist > 3.0:
            return ("localizacao: LONG esticado EMA200 %+.2f%% (>+3%%) "
                    "sem catalisador" % dist)
    elif lado == "SELL":
        if var is not None and r is not None and var < -5.0 and r < 35:
            return ("localizacao: SHORT no fundo var24h %+.2f%% (<-5%%) "
                    "e RSI %.1f (<35) sem catalisador" % (var, r))
        if dist is not None and dist < -3.0:
            return ("localizacao: SHORT esticado EMA200 %+.2f%% (<-3%%) "
                    "sem catalisador" % dist)
    return None


def motivo_anti_churn(stops_hoje=None, catalisador=False):
    """2 stops mesma moeda no dia = fora ate virar o dia ou
    catalisador novo (INJ 16/12: 5 entradas, churn)."""
    if catalisador is True:
        return None
    n = _num(stops_hoje)
    if n is not None and n >= 2:
        return ("anti_churn: %d stops hoje na moeda; fora ate virar "
                "o dia ou catalisador novo" % int(n))
    return None


def motivo_segunda_direcao(lado, abertas_lados=None, score=None,
                           catalisador=False):
    """2a posicao mesma direcao so score confirmando >=3 ou
    catalisador (correlacao: nao dobrar aposta fraca)."""
    if catalisador is True:
        return None
    lado = str(lado or "").upper()
    abertas = [str(x or "").upper() for x in (abertas_lados or [])]
    # aceita BUY/SELL e LONG/SHORT
    norm = {"LONG": "BUY", "SHORT": "SELL"}
    abertas = [norm.get(x, x) for x in abertas]
    if lado not in abertas:
        return None
    sc = _num(score)
    a_favor = (sc if lado == "BUY" else -sc) if sc is not None else None
    if a_favor is None or a_favor < 3:
        return ("segunda_direcao: ja ha posicao %s; 2a mesma direcao "
                "exige score confirmando >=3 ou catalisador "
                "(score %s)" % (lado, sc))
    return None


def avaliar_plano(plano, preco, vol_ratio, funding_pct, custo_pct,
                  score=None, catalisador=False, var_24h_pct=None,
                  rsi=None, ema200_dist_pct=None, stops_hoje=None,
                  abertas_lados=None, agora_ts=None, saldo_usdt=None,
                  alavancagem=4.0):
    """(ok, motivo, rr_liq). Plano e pre-aprovacao, mas score fresco
    fortemente contra o lado veta sem catalisador fresco (INJ -4).
    Score fraco/contra nao executa sem catalisador (16/12 churn).
    Sem score fresco = fail-closed. catalisador=True (arg ou plano)
    libera contra forte: noticia manda, tecnico atrasa."""
    if eh_tradfi_sem_acordo(str(plano.get("par") or "")):
        return False, "perp TradFi sem acordo na demo (-4411)", None
    _exp_ts = _expira_ts(plano) if "_expira_ts" in globals() else None
    if agora_ts is not None and _exp_ts is None:
        return False, "plano sem expira_em valido (fail-closed)", None
    if agora_ts is not None and _exp_ts <= agora_ts:
        return False, "plano expirado (fail-closed, cache nao executa)", None
    preco, vol = _num(preco), _num(vol_ratio)
    if preco is None or preco <= 0:
        return False, "sem preco fresco", None
    if not (plano["zona_min"] <= preco <= plano["zona_max"]):
        return False, "fora da zona %.6g-%.6g (preco %.6g)" % (
            plano["zona_min"], plano["zona_max"], preco), None
    tem_catalisador = catalisador is True or plano.get("catalisador") is True
    if vol is None:
        return False, "sem volume fresco", None
    if vol < plano["vol_min"]:
        # ROLLBACK 15/12 (Danilo 19/12): lane vol->tamanho de 18/12
        # revertida; vol<0,85 volta a ser veto, com ou sem catalisador.
        return False, ("volume %s < %.2fx (rollback 15/12: veto)"
                       % (vol, plano["vol_min"])), None
    funding = _num(funding_pct)
    if funding is None:
        return False, "sem funding fresco p/ plano armado", None
    adverso = funding if plano["lado"] == "BUY" else -funding
    if abs(funding) > FUNDING_EXTREMO_ABS_PCT:
        return False, "funding extremo squeeze %+.4f%%/8h" % funding, None
    if adverso > FUNDING_ADVERSO_MAX_PCT:
        return False, "funding adverso %+.4f%%/8h" % funding, None
    # Danilo 23/12 12:07: segunda etapa religada igual ontem -
    # score/localizacao FRESCOS revalidados na execucao.
    sc = _num(score)
    if sc is None and not tem_catalisador:
        return False, "sem score fresco (fail-closed 23/12)", None
    if sc is not None and not tem_catalisador:
        _a_favor = sc if plano["lado"] == "BUY" else -sc
        if _a_favor < 0:
            return False, ("score fresco contra %s: %s "
                           "(segunda etapa 23/12)"
                           % (plano["lado"], sc)), None
    _loc = motivo_localizacao(plano["lado"], var_24h_pct, rsi,
                              ema200_dist_pct, tem_catalisador)
    if _loc:
        return False, _loc, None
    # Danilo 21/12 16:26: volta playbook 15/12, esquece pinga p/
    # ENTRADA NOVA. Posicao pinga ja aberta nao passa por aqui e
    # segue saida PINGA_TP/stop no bot (transicao segura LDO/ZIL).
    if plano.get("balcao") == "pinga":
        return False, ("pinga aposentado 21/12: entrada nova so "
                       "playbook 15/12 (RR>=1,8) ou grande A+ "
                       "(RR>=1,45 c/ catalisador/anomalia)"), None
    if plano.get("balcao") == "grande" and not (
            tem_catalisador or plano.get("anomalia") is True):
        return False, ("grande A+ exige catalisador datado ou "
                       "anomalia forte (RR>=1,45)"), None
    if plano.get("balcao") == "forte":
        if vol < VOL_MIN_FORTE:
            return False, "forte exige vol>=1,20 (vol %.2f)" % vol, None
        if not (tem_catalisador or plano.get("anomalia") is True
                or vol >= VOL_ANOMALIA_FORTE):
            return False, ("forte exige catalisador datado, anomalia "
                           "ou vol>=1,50"), None
        pass  # teto 2 mesma direcao: gate geral abaixo (3 vagas)
    _norm = {"LONG": "BUY", "SHORT": "SELL"}
    _mesma = sum(1 for x in (abertas_lados or [])
                 if _norm.get(str(x or "").upper(),
                              str(x or "").upper()) == plano["lado"])
    if _mesma >= 2:
        return False, ("teto 2 posicoes mesma direcao "
                       "(terceira so oposta)"), None
    _ok2r, _mot2r, _info2r = validar_regra_2r(
        plano, custo_pct, saldo_usdt=saldo_usdt, alavancagem=alavancagem)
    if not _ok2r:
        return False, _mot2r, None
    rr = rr_liquido(plano["stop_pct"], plano["tp_pct"], custo_pct)
    rr_min = (RR_LIQUIDO_MIN_GRANDE if plano.get("balcao") == "grande"
              else RR_LIQUIDO_MIN_FORTE if plano.get("balcao") == "forte"
              else RR_LIQUIDO_MIN)
    if rr is None or rr < rr_min - 1e-9:
        return False, "RR liquido %s < %sx" % (
            round(rr, 3) if rr is not None else None,
            ("1,45" if rr_min == RR_LIQUIDO_MIN_GRANDE else "2,2" if rr_min == RR_LIQUIDO_MIN_FORTE else "1,8")), rr
    _fator = fator_tamanho_volume(vol, plano["vol_min"], tem_catalisador)
    return True, ("plano pre-aprovado na zona: preco %.6g vol %.2fx "
                  "funding %s RRliq %.2fx%s" % (
                      preco, vol,
                      ("%+.4f%%" % funding) if funding is not None else "n/d",
                      rr, " vol baixo c/ catalisador: metade do tamanho"
                      if _fator < 1.0 else "")), rr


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


# ---------------------------------------------------------------------------
# Auto-replanejo + auto-arme (16/12): fecha o buraco "plano vence/fora
# da zona -> mira eterna; vaga livre -> candidato nunca vira plano".
# Funcoes PURAS (sem rede/escrita): o chamador (bot) passa candidatos
# frescos da varredura + precos + vagas livres/abertos e persiste o
# resultado (planos.json) / alimenta avaliar_plano no mesmo ciclo.
# Gates identicos aos da entrada: |score|>=2 no sentido do lado,
# vol>=vol_min, RR liquido>=1,8, funding nao adverso nem extremo,
# TradFi fora. Demo/kill/teto/spread seguem nos portoes do bot.
# ---------------------------------------------------------------------------

def _expira_ts(plano):
    exp = (plano or {}).get("expira_em")
    if not exp:
        return None
    try:
        return datetime.fromisoformat(
            str(exp).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def distancia_zona_pct(plano, preco):
    """% ate a borda da zona (0 dentro). None sem preco/zona validos."""
    preco = _num(preco)
    zmin, zmax = _num((plano or {}).get("zona_min")), _num(
        (plano or {}).get("zona_max"))
    if preco is None or preco <= 0 or zmin is None or zmax is None:
        return None
    if zmin <= preco <= zmax:
        return 0.0
    borda = zmin if preco < zmin else zmax
    return abs(borda - preco) / preco * 100.0


def _qualidade_candidato(c):
    rr = _num(c.get("rr_liq"))
    if rr is None:  # candidato sem rr_liq: deriva de stop/tp
        sug = c.get("plano_sugerido") if isinstance(
            c.get("plano_sugerido"), dict) else {}
        rr = rr_liquido(_num(c.get("stop_pct")) or _num(sug.get("stop_pct")),
                        _num(c.get("tp_pct")) or _num(sug.get("tp_pct")),
                        CUSTO_PADRAO_PCT) or 0.0
    return (rr
            * (_num(c.get("vol_ratio")) or 0.0)
            * max(1.0, abs(_num(c.get("score_tecnico")) or 0.0)))


def candidato_para_plano(candidato, agora_ts=None,
                         validade_min=PLANO_AUTO_VALIDADE_MIN,
                         custo_pct=CUSTO_PADRAO_PCT, saldo_usdt=None):
    """Candidato fresco -> plano executavel (formato carregar_planos_
    exec) ou (None, motivo_gate). Fail-closed em todo gate.

    Aceita o plano_sugerido do vigia (inclusive margem_pct legado,
    que carregar_planos_exec descartava por exigir margem_max_pct —
    causa direta de candidato nunca virar plano sozinho). Zona e
    recentrada no preco fresco se a sugerida ja nasceu fora."""
    c = candidato if isinstance(candidato, dict) else {}
    sug = c.get("plano_sugerido") if isinstance(
        c.get("plano_sugerido"), dict) else {}
    par = str(c.get("par") or sug.get("par") or "").upper().strip()
    lado = str(c.get("lado") or sug.get("lado") or "").upper().strip()
    preco = _num(c.get("preco"))
    score = _num(c.get("score_tecnico"))
    vol = _num(c.get("vol_ratio"))
    funding = _num(c.get("funding_pct"))
    if eh_tradfi_sem_acordo(par) or not par.endswith("USDT"):
        return None, "par nao executavel na demo"
    if lado not in ("BUY", "SELL") or preco is None or preco <= 0:
        return None, "sem lado/preco fresco"
    if score is None or abs(score) < SCORE_AUTO_MIN or (
            (lado == "BUY") != (score > 0)):
        return None, "score %s sem direcao p/ %s (|score|>=%d)" % (
            score, lado, SCORE_AUTO_MIN)
    _cat_c = c.get("catalisador")
    _tem_cat = bool(isinstance(_cat_c, dict) and _cat_c.get("forte")) or _cat_c is True
    _grande_pre = str(c.get("balcao") or sug.get("balcao") or "").lower() == "grande"
    if _grande_pre:
        # A+ criterio um pouco maior: localizacao segue; principal nao.
        _loc = motivo_localizacao(
            lado, c.get("variacao_24h_pct"),
            c.get("rsi_15m") if c.get("rsi_15m") is not None else c.get("rsi"),
            c.get("ema200_dist_pct"), _tem_cat)
        if _loc:
            return None, _loc
        if not (_tem_cat or c.get("anomalia") is True):
            return None, "grande A+ exige catalisador datado ou anomalia forte (RR>=1,45)"
    vol_min = max(VOL_MIN_PADRAO, _num(sug.get("vol_min")) or VOL_MIN_PADRAO)
    if vol is None or vol < vol_min:
        return None, "volume %s < %.2fx (playbook 15/12: veto)" % (vol, vol_min)
    if funding is None:
        return None, "sem funding fresco p/ auto-plano"
    adverso = funding if lado == "BUY" else -funding
    if abs(funding) > FUNDING_EXTREMO_ABS_PCT:
        return None, "funding extremo squeeze %+.4f%%/8h" % funding
    if adverso > FUNDING_ADVERSO_MAX_PCT:
        return None, "funding adverso %+.4f%%/8h" % funding
    stop = _num(c.get("stop_pct"))
    if stop is None:
        stop = _num(sug.get("stop_pct"))
    tp = _num(c.get("tp_pct"))
    if tp is None:
        tp = _num(sug.get("tp_pct"))
    if stop is None or not (STOP_MIN <= stop <= STOP_MAX):
        return None, "stop_pct %s fora de %.1f-%.1f" % (stop, STOP_MIN, STOP_MAX)
    if tp is None or not (TP_MIN <= tp <= TP_MAX):
        return None, "tp_pct %s fora de %.1f-%.1f" % (tp, TP_MIN, TP_MAX)
    if stop < STOP_MIN_PRINCIPAL_PCT:
        _fator_stop = STOP_MIN_PRINCIPAL_PCT / stop
        stop, tp = STOP_MIN_PRINCIPAL_PCT, min(TP_MAX, tp * _fator_stop); tp = max(tp, tp_minimo_geometria(stop, 1.45 if _grande_pre else 1.8))
    rr = rr_liquido(stop, tp, custo_pct)
    _grande = str(c.get("balcao") or sug.get("balcao") or "").lower() == "grande"
    _rr_min = RR_LIQUIDO_MIN_GRANDE if _grande else RR_LIQUIDO_MIN
    if rr is None or rr < _rr_min - 1e-9:
        return None, "RR liquido %s < %sx" % (
            round(rr, 3) if rr is not None else None,
            "1,45" if _grande else "1,8")
    margem = _num(sug.get("margem_max_pct"))
    if margem is None:
        margem = _num(sug.get("margem_pct"))
    if margem is None:
        margem = _num(c.get("margem_max_pct")) or 20.0
    margem = min(MARGEM_MAX, max(MARGEM_MIN, margem))
    if _grande:
        margem = max(margem, 25.0)  # A+ tamanho maior (risco/teto no bot)
    margem *= fator_tamanho_volume(vol, vol_min, _tem_cat)
    _ok2r, _mot2r, _info2r = validar_regra_2r(
        {"stop_pct": stop, "tp_pct": tp, "margem_max_pct": margem,
         "alvo_liquido_r": _num(c.get("alvo_liquido_r")) or _num(sug.get("alvo_liquido_r")),
         "ganho_travavel_r": _num(c.get("ganho_travavel_r")) or _num(sug.get("ganho_travavel_r"))},
        custo_pct, saldo_usdt=saldo_usdt)
    if not _ok2r:
        return None, _mot2r
    meia = PLANO_AUTO_ZONA_MEIA_PCT / 100.0
    agora = agora_ts if agora_ts is not None else datetime.now(
        timezone.utc).timestamp()
    expira = datetime.fromtimestamp(
        agora + validade_min * 60, timezone.utc).isoformat()
    cat = c.get("catalisador")
    plano = {"par": par, "lado": lado,
             "zona_min": round(preco * (1 - meia), 8),
             "zona_max": round(preco * (1 + meia), 8),
             "stop_pct": stop, "tp_pct": tp,
             "margem_max_pct": margem, "vol_min": vol_min,
             "expira_em": expira, "origem": "auto",
             "catalisador": _tem_cat,
             "balcao": "grande" if _grande else None,
             "anomalia": c.get("anomalia") is True,
             "fallback_caca": c.get("fallback_caca") is True,
             "caca_8h": c.get("caca_8h") is True,
             "motivo": ("auto score %+g vol %.2fx RRliq %.2fx funding %s"
                        % (score, vol, rr,
                           ("%+.4f%%" % funding) if funding is not None
                           else "n/d"))[:200]}
    return plano, "ok RRliq %.2fx" % rr


def _pontos_caca_a_mais(c, calendario=None, rr_min=RR_LIQUIDO_MIN_GRANDE):
    """Pontos caca diaria A+ (Danilo 21/12): calendario unlock/listing
    datado + anomalia vol5m/OI/funding + localizacao. None = lixo."""
    par = str(c.get("par") or "").upper()
    lado = str(c.get("lado") or "").upper()
    score = _num(c.get("score_tecnico"))
    vol = _num(c.get("vol_ratio"))
    funding = _num(c.get("funding_pct"))
    preco = _num(c.get("preco"))
    if eh_tradfi_sem_acordo(par) or not par.endswith("USDT"):
        return None
    if lado not in ("BUY", "SELL") or not preco or preco <= 0:
        return None
    if score is None or abs(score) < 2 or (lado == "BUY") != (score > 0):
        return None
    if vol is None or vol < VOL_MIN_PADRAO or funding is None:
        return None
    adverso = funding if lado == "BUY" else -funding
    if abs(funding) > FUNDING_EXTREMO_ABS_PCT or adverso > FUNDING_ADVERSO_MAX_PCT:
        return None
    sug = c.get("plano_sugerido") if isinstance(c.get("plano_sugerido"), dict) else {}
    stop = _num(c.get("stop_pct")) or _num(sug.get("stop_pct"))
    tp = _num(c.get("tp_pct")) or _num(sug.get("tp_pct"))
    rr = rr_liquido(stop, tp, CUSTO_PADRAO_PCT)
    if rr is None or rr < rr_min - 1e-9:
        return None
    cat = c.get("catalisador")
    tem_cat = bool(isinstance(cat, dict) and cat.get("forte")) or cat is True
    if motivo_localizacao(lado, c.get("variacao_24h_pct"),
                          c.get("rsi_15m") if c.get("rsi_15m") is not None else c.get("rsi"),
                          c.get("ema200_dist_pct"), tem_cat):
        return None
    pontos, gatilho = rr * 10 + vol * 5 + abs(score) * 2, None
    ev = (calendario or {}).get(par) if isinstance(calendario, dict) else None
    tipo = str((ev or {}).get("tipo") or c.get("evento_calendario") or "").lower()
    if tipo in ("unlock", "listing", "mainnet", "upgrade"):
        pontos += 40; gatilho = "calendario:" + tipo
    vol5 = _num(c.get("vol_5m_ratio")) or 0
    oi = _num(c.get("oi_var_1h_pct")) or 0
    if vol5 >= 5 or oi >= 5 or (abs(funding) >= 0.02 and adverso < 0):
        pontos += 30; gatilho = gatilho or "anomalia"
    if tem_cat:
        pontos += 25; gatilho = gatilho or "catalisador"
    if not gatilho:
        return None  # A+ sem catalisador datado/anomalia nao entra
    return pontos, gatilho, rr


def escolher_caca_a_mais(candidatos, calendario=None, agora_ts=None,
                         horas_sem_grande=None):
    """Melhor plano grande do dia (zona no preco) ou (None, motivo).
    Fallback: melhor setup RR>=1,6 limpo, sem forcar lixo.
    Danilo 21/12 16:44: >=8h sem entrar nem armar a 3a vaga, RR
    afrouxa p/ 1,45 SO nela (vol>=0,85/localizacao/funding/score
    intactos); outras vagas playbook 15/12 nao mudam."""
    forcar_8h = False  # Danilo 21/12 20:23: RR1,45 direto, sem esperar 8h
    rr_min = RR_LIQUIDO_MIN_GRANDE
    melhor = None
    for c in (candidatos or []):
        if not isinstance(c, dict):
            continue
        r = _pontos_caca_a_mais(c, calendario, rr_min)
        if r and (melhor is None or r[0] > melhor[0][0]):
            melhor = (r, c)
    if melhor is None:
        return None, "caca A+: nenhum setup RR>=1,45 com catalisador/anomalia limpo (nao forcar lixo)"
    (pontos, gatilho, rr), c = melhor
    cand = dict(c)
    cand["balcao"] = "grande"
    cand["caca_8h"] = forcar_8h
    if gatilho == "anomalia":
        cand["anomalia"] = True
    elif gatilho:
        cand["catalisador"] = {"forte": True, "tipo": gatilho}
    else:
        return None, "caca A+: sem catalisador datado/anomalia"
    plano, motivo = candidato_para_plano(cand, agora_ts)
    if plano is None:
        return None, "caca A+ nao armou: " + motivo
    plano["motivo"] = ("caca A+ RR>=1,45 %s pontos %.0f RRliq %.2f" % (
        gatilho, pontos, rr))[:200]
    return plano, plano["motivo"]



def reconciliar_planos(planos, candidatos, precos=None, vagas_livres=0,
                       abertos=None, agora_ts=None, calendario=None,
                       horas_sem_grande=None,
                       dist_replanejo_pct=REPLANEJO_DIST_ZONA_PCT):
    """(planos_finais, acoes). Uma passada por varredura:

    1. Plano AUTO vencido OU fora da zona > dist_replanejo_pct: se ha
       candidato fresco do MESMO par passando nos gates, replana
       (zona nova no preco fresco, validade renovada; lado pode
       virar se o score virou). Sem candidato fresco: vencido sai,
       fora-da-zona fica como mira mas NAO conta como vaga armada.
       Plano MANUAL (ponte_muse/planos.json, sem origem auto) NUNCA
       recentra sozinho: fora da zona fica mira aguardando a zona
       da tese (ex.: FIL correcao 0,375-0,378 replanejado p/ 0,3845
       no alto em 16/12, apesar do IGNORAR na ponte); vencido sai
       sem rearmar o mesmo par na mesma passada.
    2. Vaga livre sem plano vigente-perto: arma o top candidato
       fresco (qualidade RR*vol*|score|) ate cobrir vagas_livres
       (top2 com 2 vagas livres), sem duplicar par/aberto/TradFi.
    Plano dentro da zona ou a <=1% nunca e mexido (tese viva).
    acoes: [{acao: replanejado|expirado|auto_armado|sem_candidato,
    par, motivo}] p/ log/nao_execucao — nunca silencio."""
    agora = agora_ts if agora_ts is not None else datetime.now(
        timezone.utc).timestamp()
    precos = precos or {}
    abertos = {str(p).upper() for p in (abertos or [])}
    cand_por_par = {}
    for c in (candidatos or []):
        if isinstance(c, dict) and c.get("par"):
            par = str(c["par"]).upper()
            if par not in cand_por_par or _qualidade_candidato(c) > \
                    _qualidade_candidato(cand_por_par[par]):
                cand_por_par[par] = c
    finais, acoes, armados = [], [], 0
    pares_plano_manual = set()
    for plano in (planos or []):
        if not isinstance(plano, dict) or not plano.get("par"):
            continue
        par = str(plano["par"]).upper()
        exp_ts = _expira_ts(plano)
        vencido = exp_ts is not None and exp_ts <= agora
        preco = _num(precos.get(par))
        if preco is None:
            cand = cand_por_par.get(par)
            preco = _num(cand.get("preco")) if cand else None
        dist = distancia_zona_pct(plano, preco)
        longe = dist is not None and dist > dist_replanejo_pct
        manual = not str(plano.get("origem") or "").startswith("auto")
        if manual:
            pares_plano_manual.add(par)
        if manual and (vencido or longe):
            acoes.append({"acao": "expirado" if vencido else "sem_candidato",
                          "par": par,
                          "motivo": ("plano manual %s: nao recentra sozinho, "
                                     "aguarda zona da tese" % (
                                         "vencido" if vencido else
                                         "fora da zona %.2f%%" % (dist or 0)))})
            if not vencido:
                finais.append(plano)  # mira na zona da tese
            continue
        if vencido or longe:
            cand = cand_por_par.get(par)
            novo, motivo = (candidato_para_plano(cand, agora)
                            if cand else (None, "sem candidato fresco"))
            if novo is not None:
                novo["origem"] = "auto_replanejado"
                novo["motivo"] = ("replanejado (%s, dist %s): %s" % (
                    "vencido" if vencido else "fora da zona",
                    ("%.2f%%" % dist) if dist is not None else "n/d",
                    novo["motivo"]))[:200]
                finais.append(novo)
                armados += 1
                acoes.append({"acao": "replanejado", "par": par,
                              "motivo": novo["motivo"]})
                continue
            acoes.append({"acao": "expirado" if vencido else "sem_candidato",
                          "par": par,
                          "motivo": "%s; nao replanejou: %s" % (
                              "vencido" if vencido else
                              "fora da zona %.2f%%" % (dist or 0), motivo)})
            if vencido:
                continue  # vencido sem fresco: sai (nao mira eterna)
            finais.append(plano)  # longe sem fresco: mira, nao arma vaga
            continue
        finais.append(plano)
        if par not in abertos and (dist is None or dist <= 1.0):
            armados += 1
    vagas = max(0, int(vagas_livres or 0))
    if armados < vagas:
        ja = {str(p["par"]).upper() for p in finais}
        ordenados = sorted(cand_por_par.values(),
                           key=_qualidade_candidato, reverse=True)
        for cand in ordenados:
            if armados >= vagas:
                break
            if len(finais) >= PLANOS_MAX:
                # Vaga livre tem prioridade: mira velha longe sai p/
                # top fresco armar (antes teto 8 travava a vaga).
                _idx = next((i for i, x in enumerate(finais)
                             if str(x.get("par") or "").upper() not in abertos
                             and (distancia_zona_pct(x, _num(precos.get(str(x.get("par") or "").upper()))) or 0) > 1.0), None)
                if _idx is None:
                    break
                acoes.append({"acao": "mira_removida_vaga",
                              "par": finais[_idx].get("par"),
                              "motivo": "teto planos: vaga livre prioridade"})
                finais.pop(_idx)
            par = str(cand.get("par") or "").upper()
            if par in ja or par in abertos or par in pares_plano_manual:
                continue
            novo, motivo = candidato_para_plano(cand, agora)
            if novo is None:
                acoes.append({"acao": "sem_candidato", "par": par,
                              "motivo": "top nao armou: %s" % motivo})
                continue
            finais.append(novo)
            ja.add(par)
            armados += 1
            acoes.append({"acao": "auto_armado", "par": par,
                          "motivo": novo["motivo"]})
    # Caca diaria A+: pelo menos 1 plano grande armado na zona.
    if vagas > 0 and not any(p.get("balcao") == "grande" for p in finais):
        ja = {str(p["par"]).upper() for p in finais}
        cands = [c for c in cand_por_par.values()
                 if str(c.get("par") or "").upper() not in ja | abertos]
        plano_caca, motivo_caca = escolher_caca_a_mais(cands, calendario, agora, horas_sem_grande=horas_sem_grande)
        if plano_caca is not None and len(finais) < PLANOS_MAX:
            finais.append(plano_caca)
            acoes.append({"acao": "caca_a_mais_armado",
                          "par": plano_caca["par"], "motivo": motivo_caca})
        else:
            acoes.append({"acao": "caca_a_mais_sem_setup", "par": None,
                          "motivo": motivo_caca})
    return finais[:PLANOS_MAX], acoes
