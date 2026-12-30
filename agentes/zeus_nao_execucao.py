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

def fantasma_erebo(job_id, simbolo, lado, motivo, preco=None, zona_min=None, zona_max=None, score=None, volume=None, rr_liq=None, stop_pct=None, tp_pct=None, ts=None):
    return {"tipo":"fantasma_erebo","agente":"Erebo","job_id":str(job_id or ""),"simbolo":str(simbolo or ""),"lado":str(lado or "").upper(),"motivo":str(motivo or "")[:500],"preco_hipotetico":preco,"zona_min":zona_min,"zona_max":zona_max,"score":score,"volume":volume,"rr_liq":rr_liq,"stop_pct":stop_pct,"tp_pct":tp_pct,"ts":float(ts if ts is not None else time.time()),"resultado":"inconclusivo","pnl_hipotetico_rotulado":None}

def classificar_fantasma(fantasma, preco_posterior, margem_usdt=0.0):
    f=dict(fantasma or {}); entrada=f.get("preco_hipotetico")
    try:
        entrada=float(entrada); preco=float(preco_posterior); stop=float(f.get("stop_pct") or 0); tp=float(f.get("tp_pct") or 0); margem=float(margem_usdt or 0)
    except (TypeError,ValueError):
        return f
    if entrada<=0:
        return f
    var=(preco-entrada)/entrada*100.0
    if str(f.get("lado")).upper() in ("SELL","SHORT"):
        var=-var
    f["variacao_pct"]=round(var,6)
    if tp and var>=tp:
        f["resultado"]="alvo_batido"
    elif stop and var<=-stop:
        f["resultado"]="stop_batido"
    else:
        f["resultado"]="inconclusivo"
    f["pnl_hipotetico_rotulado"]={"rotulo":"pnl_hipotetico_fantasma","valor_usdt":round(margem*var/100.0,6) if margem else None,"variacao_pct":round(var,6)}
    return f

def pnl_fechado_rotulado(simbolo, lado, entrada, saida, pnl_liquido_usdt, motivo_saida=""):
    return {"tipo":"pnl_fechado","rotulo":"pnl_liquido_fechado","simbolo":str(simbolo or ""),"lado":str(lado or "").upper(),"entrada":entrada,"saida":saida,"pnl_liquido_usdt":pnl_liquido_usdt,"motivo_saida":str(motivo_saida or "")[:500],"parcial":False}

def heartbeat_erebo(ts=None, ultimo_fantasma=None):
    return {"agente":"Erebo","heartbeat_ts":float(ts if ts is not None else time.time()),"ultimo_fantasma":ultimo_fantasma,"muda_parametro":False}

def licao_erebo(padrao, repeticoes=0):
    return {"tipo":"licao_erebo","padrao":str(padrao or "")[:500],"repeticoes":int(repeticoes or 0),"proposta":"revisar com Danilo","aplica_parametro":False,"requer_sim_danilo":True}
