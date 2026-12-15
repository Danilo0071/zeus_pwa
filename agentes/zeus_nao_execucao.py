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
