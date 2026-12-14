"""Arquitetura agentes trade Zeus v2 — chefe Equipe Zeus, 14/12.
Puro/deterministico: sem rede, segredo, ordem ou LLM. Travas intactas:
demo, kill-switch, teto perda 0.40%/trade. Neuralese:
E=p*TP-(1-p)*SL-C ; RR=(TP-C)/(SL+C) ; L=(erro->causa->regra->prova).
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

CUSTO_PCT = 0.10          # taxas+slippage ida/volta, pp
RR_MIN, RR_GATILHO = 1.8, 1.5
VOL_MIN, VOL_GATILHO = 0.85, 1.0
TETO_PERDA_PCT = 0.40    # trava fixa Danilo

# ---------- matematica de decisao ----------
def rr_liquido(tp_pct, sl_pct, custo=CUSTO_PCT):
    if sl_pct is None or tp_pct is None or sl_pct + custo <= 0: return None
    return round((tp_pct - custo) / (sl_pct + custo), 4)

def ev_pct(p, tp_pct, sl_pct, custo=CUSTO_PCT):
    """E liquido em pp do nocional. p em [0,1]."""
    if p is None or not (0 <= p <= 1): return None
    return round(p * (tp_pct - custo) - (1 - p) * (sl_pct + custo), 4)

def p_minimo(tp_pct, sl_pct, custo=CUSTO_PCT):
    """p de breakeven: abaixo disso E<0 mesmo com RR alto."""
    return round((sl_pct + custo) / (tp_pct + sl_pct), 4)

def kelly_fracao(p, tp_pct, sl_pct, custo=CUSTO_PCT, teto=0.25):
    """Kelly fracionario capado — so teto de conviccao, nunca ordem.
    Sizing real continua margem 20-40% + teto perda 0.40%."""
    rr = rr_liquido(tp_pct, sl_pct, custo)
    if rr is None or rr <= 0 or p is None: return 0.0
    k = p - (1 - p) / rr
    return round(max(0.0, min(k, teto)), 4)

def risco_usdt(saldo, margem_pct, alavancagem, sl_pct):
    """Perda se stop bater, antes do teto. Deve ser <=0.40% saldo."""
    return round(saldo * margem_pct/100 * alavancagem * sl_pct/100, 2)

def margem_maxima_pelo_teto(saldo, alavancagem, sl_pct, teto_pct=TETO_PERDA_PCT):
    """Maior margem% que respeita o teto de perda — o teto manda, nao a vontade."""
    if sl_pct <= 0 or alavancagem <= 0: return 0.0
    return round(teto_pct / (alavancagem * sl_pct) * 100, 2)

# ---------- deteccao: anomalia em 2 vias, com qualidade ----------
@dataclass
class Anomalia:
    par: str; lado: str; score: float; tier: str; motivos: tuple

def avaliar_anomalia(par, vol5_ratio, delta15_pct, oi1h_pct=None,
                     funding_pct=None, delta24_pct=None, spread_pct=None):
    """Tier A=avaliar ja; B=watchlist 5min; None=ignorar.
    Long: fluxo comprador nascendo. Short: dump nascendo (delta15<0) —
    mas short pos-dump esticado continua proibido (delta24 muito negativo)."""
    if vol5_ratio is None or delta15_pct is None: return None
    if spread_pct is not None and spread_pct > 0.15: return None  # iliquido
    lado = "BUY" if delta15_pct > 0 else "SELL"
    ad = abs(delta15_pct)
    if ad > 12: return None                      # ja esticado: nao perseguir
    if delta24_pct is not None and abs(delta24_pct) > 25: return None
    fluxo = (oi1h_pct is not None and oi1h_pct >= 5) or \
            (funding_pct is not None and ((lado=="BUY" and funding_pct <= -0.02)
                                          or (lado=="SELL" and funding_pct >= 0.02)))
    score = 0.0; motivos = []
    if vol5_ratio >= 5: score += 3; motivos.append(f"V5={vol5_ratio}x")
    elif vol5_ratio >= 3: score += 2; motivos.append(f"V5={vol5_ratio}x")
    elif vol5_ratio >= 2: score += 1
    if 2 <= ad <= 10: score += 3; motivos.append(f"d15={delta15_pct}%")
    elif 1 <= ad < 2: score += 1
    if fluxo: score += 2; motivos.append("OI/funding")
    if score >= 7 and vol5_ratio >= 5 and 2 <= ad <= 10 and fluxo:
        return Anomalia(par, lado, score, "A", tuple(motivos))
    if score >= 4:
        return Anomalia(par, lado, score, "B", tuple(motivos))
    return None

def cooldown_ok(ultimo_alerta_iso, agora_iso, minutos=15):
    """Anti-spam: mesma moeda nao gera job a cada ciclo (hoje: pumps repetidos)."""
    if not ultimo_alerta_iso: return True
    return (datetime.fromisoformat(agora_iso)
            - datetime.fromisoformat(ultimo_alerta_iso)) >= timedelta(minutes=minutos)

def latencia_ok(sinal_iso, agora_iso, orcamento_min=6):
    """Orcamento sinal->job. Hoje: AIA 3.5h, MIRA 4.5h, BR 2.3h. Meta <=6min."""
    d = (datetime.fromisoformat(agora_iso) - datetime.fromisoformat(sinal_iso)).total_seconds()/60
    return d <= orcamento_min

# ---------- vaga: trocar so se EV novo >> EV atual ----------
def deve_trocar_vaga(ev_nova, ev_atual, margem_seguranca=0.15):
    """Troca exige EV nova superar atual + folga (pp). Sem churn de leque."""
    if ev_nova is None: return False
    if ev_atual is None: return ev_nova > 0
    return ev_nova > ev_atual + margem_seguranca

# ---------- P0 nao-execucao: maquina de estados ----------
PORTÕES = ("sinal_fresco","risco","alavancagem","sizing","preco","spread","demo","desconhecido")
def evento_nao_execucao(job_id, portao, motivo, valores=None, agora=None):
    if portao not in PORTÕES: portao = "desconhecido"
    return {"tipo":"nao_execucao","job_id":job_id,"portao":portao,"motivo":motivo,
            "valores":valores or {},"executou":False,
            "criado_em":(agora or datetime.now(timezone.utc)).isoformat(),
            "alerta":f"Entrada aprovada NAO executou {job_id} portao={portao}: {motivo}"}

def deve_reavaliar(rejeicoes, desvio_preco_pct, rr):
    return rejeicoes == 1 and abs(desvio_preco_pct) <= 0.5 and rr is not None and rr >= RR_MIN

def entregue_executou(resultado):
    """.entregue so prova execucao se executou=True explicito (bug 14/12)."""
    return isinstance(resultado, dict) and resultado.get("executou") is True

# ---------- saida em R + simulador honesto ----------
def protecao_r(lucro_r):
    return {"be_arma_r":0.50,"be_trava_r":0.25,"parcial_pct":30,"parcial_em_r":1.0,
            "trailing_atr":1.0,"degrau_r":0.50,"trava_degrau_r":0.10,
            "armado":lucro_r>=0.50,"parcial_devida":lucro_r>=1.0}

def simular_saida(trajetoria_r, parcial_pct=30, parcial_em_r=1.0,
                  be_arma=0.50, be_trava=0.25, trail_r=0.50):
    """trajetoria_r: lucros em R ao longo do tempo. Retorna (saida_r, pico_r, captura).
    Parcial trava fracao em parcial_em_r; resto sai no trailing de trail_r do pico
    ou no be_trava, o maior. Compara politicas sem backtest de mercado."""
    pico = 0.0; parcial_feita = False; travado = 0.0; resto = 1.0
    for r in trajetoria_r:
        pico = max(pico, r)
        if not parcial_feita and r >= parcial_em_r:
            travado += parcial_pct/100 * parcial_em_r
            resto -= parcial_pct/100; parcial_feita = True
        piso = be_trava if pico >= be_arma else -1.0
        stop_trail = max(piso, pico - trail_r) if pico >= be_arma else -1.0
        if r <= stop_trail and pico >= be_arma:
            saida = travado + resto * stop_trail
            return round(saida,4), round(pico,4), (round(saida/pico,4) if pico>0 else None)
        if r <= -1.0:
            saida = travado + resto * -1.0
            return round(saida,4), round(pico,4), (round(saida/pico,4) if pico>0 else None)
    ultimo = trajetoria_r[-1] if trajetoria_r else 0.0
    saida = travado + resto * ultimo
    return round(saida,4), round(pico,4), (round(saida/pico,4) if pico>0 else None)

# ---------- fantasmas: calibracao com incerteza ----------
def wilson(alvos, total, z=1.96):
    """IC95 da taxa de alvo dos vetos. 5/5 != 100% provado: IC inferior ~0.57."""
    if total == 0: return (None, None)
    p = alvos/total; d = 1 + z*z/total
    centro = (p + z*z/(2*total)) / d
    meia = z * math.sqrt(p*(1-p)/total + z*z/(4*total*total)) / d
    return round(max(0,centro-meia),4), round(min(1,centro+meia),4)

def calibrar(alvos, stops, min_amostra=10):
    """So propoe mexer em trava com amostra e IC que exclui 50%."""
    n = alvos + stops
    lo, hi = wilson(alvos, n)
    return {"n":n,"taxa_alvo":round(alvos/n,4) if n else None,"ic95":(lo,hi),
            "propor_revisao": bool(n>=min_amostra and lo is not None and lo>0.5)}

def fantasma(par, lado, preco, hora_iso, alvo_pct=2.4, stop_pct=1.2, origem="entrada"):
    s = 1 if lado=="BUY" else -1
    h = datetime.fromisoformat(hora_iso)
    return {"par":par,"lado":lado,"origem":origem,"preco":preco,"hora":hora_iso,
            "conferir_em":(h+timedelta(hours=4)).isoformat(),
            "alvo":round(preco*(1+s*alvo_pct/100),8),
            "stop":round(preco*(1-s*stop_pct/100),8),"resultado":None}

def conferir_fantasma(f, preco):
    if f["lado"]=="BUY":
        return "alvo" if preco>=f["alvo"] else "stop" if preco<=f["stop"] else "aberto"
    return "alvo" if preco<=f["alvo"] else "stop" if preco>=f["stop"] else "aberto"

# ---------- funil: onde o lucro vaza ----------
def funil(detectadas, avaliadas, aprovadas, executadas, lucrativas):
    def taxa(a,b): return round(a/b,4) if b else None
    return {"deteccao->avaliacao":taxa(avaliadas,detectadas),
            "avaliacao->aprovacao":taxa(aprovadas,avaliadas),
            "aprovacao->execucao":taxa(executadas,aprovadas),
            "execucao->lucro":taxa(lucrativas,executadas)}

def decisao_final(p, tp_pct, sl_pct, vol_ratio, funding_contra=False,
                  catalisador=True, gatilho=False):
    """Portao unico Neuralese. Retorna (acao, margem_max, motivos)."""
    rr = rr_liquido(tp_pct, sl_pct); e = ev_pct(p, tp_pct, sl_pct)
    piso = RR_GATILHO if gatilho else RR_MIN
    vol_min = VOL_GATILHO if gatilho else VOL_MIN
    motivos = [f"p={p}",f"E={e}pp",f"RR={rr}",f"V={vol_ratio}x"]
    if funding_contra: return "WAIT", None, motivos+["funding_contra"]
    if vol_ratio is None or vol_ratio < vol_min: return "WAIT", None, motivos+["volume"]
    if rr is None or rr < piso: return "WAIT", None, motivos+["rr"]
    if e is None or e <= 0: return "WAIT", None, motivos+["ev<=0"]
    if gatilho: margem = 20
    elif not catalisador: margem = 20
    elif p >= 0.55 and e >= 0.8: margem = 40
    elif p >= 0.45: margem = 30
    else: margem = 20
    return "ENTRAR", margem, motivos
