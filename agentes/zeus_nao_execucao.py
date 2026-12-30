"""Evento nao_execucao: BUY/SELL aprovado que nao virou ordem.

Puro/mockavel: monta o evento; quem grava/notifica e o bot (B2/Telegram
injetados). Nunca levanta por valor invalido — gate/motivo viram texto.
"""
import time

TETO_PERDA_PCT_SALDO = 0.004  # 0,40% fixo (Danilo)


def risco_limitado_ao_teto(saldo_usdt, risco_usdt, teto_pct=TETO_PERDA_PCT_SALDO):
    """Grampeia o orcamento de risco R ao teto de perda por trade.

    Em vez de rejeitar a entrada quando margem x alav x stop estoura o
    teto, o tamanho nasce limitado: R_efetivo = min(R, saldo*0,40%).
    """
    try:
        saldo = float(saldo_usdt); risco = float(risco_usdt)
    except (TypeError, ValueError):
        return 0.0
    if saldo <= 0 or risco <= 0:
        return 0.0
    return min(risco, saldo * float(teto_pct))


def margem_segura_pct(saldo_usdt, stop_pct, alavancagem=2.0,
                      teto_pct=TETO_PERDA_PCT_SALDO):
    """Margem (% do saldo) maxima p/ risco no stop == teto."""
    try:
        stop = float(stop_pct); alav = float(alavancagem)
    except (TypeError, ValueError):
        return 0.0
    if stop <= 0 or alav <= 0:
        return 0.0
    return (teto_pct / (alav * stop / 100.0)) * 100.0


def montar_evento(job_id, simbolo, lado, gate, motivo, valores=None, ts=None):
    return {
        "tipo": "nao_execucao",
        "job_id": str(job_id or ""),
        "simbolo": str(simbolo or ""),
        "lado": str(lado or "").upper(),
        "gate": str(gate or "desconhecido"),
        "motivo": str(motivo or "")[:500],
        "valores": dict(valores or {}),
        "ts": float(ts if ts is not None else time.time()),
    }


def registrar(job_id, simbolo, lado, gate, motivo, valores=None,
              gravar=None, notificar=None):
    """Monta e entrega o evento aos callbacks injetados. Best-effort:
    falha de um callback nao impede o outro nem levanta."""
    ev = montar_evento(job_id, simbolo, lado, gate, motivo, valores)
    for cb in (gravar, notificar):
        if cb is None:
            continue
        try:
            cb(ev)
        except Exception:
            pass
    return ev


# --- Erebo (PR599): observabilidade/aprendizado, sem mudar parametro ---
def fantasma_erebo(par,lado,motivo,preco=None,zona=None,score=None,vol=None,rrliq=None,stop_pct=None,tp_pct=None,agora=None):
    return {"tipo":"fantasma_erebo","par":par,"lado":lado,"motivo":motivo,"preco":preco,"zona":zona,"score":score,"vol":vol,"rrliq":rrliq,"stop_pct":stop_pct,"tp_pct":tp_pct,"ts":agora if agora is not None else time.time(),"muda_parametro":False}

def classificar_fantasma(fantasma,preco_depois):
    preco=fantasma.get("preco"); stop=fantasma.get("stop_pct") or 0; tp=fantasma.get("tp_pct") or 0
    if not preco or preco_depois is None:
        return {**fantasma,"resultado":"inconclusivo","pnl_hipotetico_pct":None}
    var=(float(preco_depois)-float(preco))/float(preco)*100
    if str(fantasma.get("lado")).upper() in ("SELL","SHORT"):
        var=-var
    resultado="alvo_batido" if tp and var>=tp else ("stop_batido" if stop and var<=-stop else "inconclusivo")
    return {**fantasma,"resultado":resultado,"pnl_hipotetico_pct":round(var,4),"rotulo":"hipotetico"}

def pnl_fechado_rotulado(par,lado,pnl_liquido,fechado=True):
    return {"tipo":"pnl_fechado","par":par,"lado":lado,"pnl_liquido":pnl_liquido if fechado else None,"fechado":bool(fechado),"rotulo":"fechado" if fechado else "parcial_nao_somar"}

def heartbeat_erebo(agora=None,fantasmas=0,licoes=0):
    return {"agente":"Erebo","ts":agora if agora is not None else time.time(),"fantasmas":fantasmas,"licoes":licoes,"muda_parametro":False}

def agrupar_erros_erebo(registros):
    grupos={}
    for r in registros or []:
        chave=(r.get("motivo"),r.get("lado"))
        grupos[chave]=grupos.get(chave,0)+1
    return grupos

def licao_erebo(padrao,evidencias):
    n=len(evidencias or [])
    return {"padrao":padrao,"amostra":n,"proposta":"revisar prioridade" if n>=3 else "coletar mais","aplica_parametro_duro":False,"precisa_sim":True}

def ajuste_prioridade_erebo(prioridade,repeticoes,gates_ok=True):
    if repeticoes>=3 and gates_ok:
        return {"antes":prioridade,"depois":round(prioridade-0.05,4),"reversivel":True,"muda_parametro_duro":False}
    return {"antes":prioridade,"depois":prioridade,"reversivel":True,"muda_parametro_duro":False}

def rollback_se_piorar(ajuste,piorou):
    return ajuste["antes"] if piorou else ajuste["depois"]
