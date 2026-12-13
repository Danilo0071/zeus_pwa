# zeus_painel_meta.py — painel da meta do trade (app Streamlit do Zeus).
"""Logica PURA do painel da meta: agregacao por dia civil (-03),
distancia da meta-piso e navegacao entre dias.

Nao importa streamlit nem boto3 e nao faz I/O: recebe o historico de
trades ja lido (memoria/historico_trades.json) e o bloco de hoje ja
montado por zeus_painel_trader.montar_bloco (saldo/leque/posicao), e
devolve um dict pronto para o app renderizar.

Honestidade:
* O liquido do dia e a soma do campo ``liquido`` dos trades FECHADOS
  naquele dia civil — o mesmo campo que o bot grava por trade fechado
  (ja liquido de taxas/funding). Nunca soma de parciais/breakeven.
* Saldo so existe para HOJE (estado_trade.json guarda o ultimo saldo
  salvo, sem snapshot diario). Para dias anteriores, o saldo so e
  mostrado se algum trade do dia trouxer ``saldo_apos``/``saldo``;
  senao vai None e o app mostra "sem registro" — nunca um numero
  reconstruido por chute.
* Dia sem trade fechado = sem registro (liquido None), nao zero
  inventado. Historico ilegivel (None) idem, com flag propria.
"""

from datetime import date, datetime, timedelta, timezone

META_PISO_USDT = 15.0


def _num(valor):
    try:
        if valor is None or isinstance(valor, bool):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _ts_epoch(valor):
    if valor is None:
        return None
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        return float(texto)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(
            texto.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def dia_civil_br(ts_epoch):
    """date do dia civil America/Sao_Paulo (-03) de um epoch, ou None."""
    ts = _num(ts_epoch)
    if ts is None:
        return None
    return (datetime.fromtimestamp(ts, tz=timezone.utc)
            - timedelta(hours=3)).date()


def hoje_br(agora_epoch=None):
    import time
    agora = float(agora_epoch) if agora_epoch is not None else time.time()
    return dia_civil_br(agora)


def trades_do_dia(historico, dia):
    """Trades fechados no dia civil ``dia`` (date), ordenados por saida."""
    if not isinstance(historico, list):
        return []
    fora = []
    for t in historico:
        if not isinstance(t, dict):
            continue
        sai = _ts_epoch(t.get("saida_ts"))
        if sai is None or dia_civil_br(sai) != dia:
            continue
        fora.append({
            "simbolo": t.get("simbolo") or "?",
            "lado": t.get("lado") or "?",
            "liquido": _num(t.get("liquido")),
            "saida_ts": sai,
            "motivo_saida": t.get("motivo_saida"),
            "saldo_apos": _num(t.get("saldo_apos"))
            if _num(t.get("saldo_apos")) is not None
            else _num(t.get("saldo")),
        })
    fora.sort(key=lambda x: x["saida_ts"])
    return fora


def agregar_dia(historico, dia):
    """Resumo de um dia: {dia, n, liquido|None, trades, saldo_fecho|None}.

    liquido None = sem registro naquele dia (nenhum fechamento ou
    nenhum liquido legivel). saldo_fecho so vem de saldo_apos/saldo
    gravado no ultimo trade do dia; sem isso, None (sem registro).
    """
    trades = trades_do_dia(historico, dia)
    liquidos = [t["liquido"] for t in trades if t["liquido"] is not None]
    saldo_fecho = None
    for t in reversed(trades):
        if t["saldo_apos"] is not None:
            saldo_fecho = t["saldo_apos"]
            break
    return {
        "dia": dia,
        "n": len(trades),
        "liquido": round(sum(liquidos), 4) if liquidos else None,
        "trades": trades,
        "saldo_fecho": saldo_fecho,
    }


def dias_com_registro(historico):
    """Lista ordenada de dates com pelo menos um fechamento."""
    dias = set()
    if isinstance(historico, list):
        for t in historico:
            if isinstance(t, dict):
                d = dia_civil_br(_ts_epoch(t.get("saida_ts")))
                if d is not None:
                    dias.add(d)
    return sorted(dias)


def navegar(dia, delta, hoje):
    """Dia anterior/proximo, nunca alem de hoje."""
    novo = dia + timedelta(days=int(delta))
    return min(novo, hoje)


def distancia_meta(liquido, meta=META_PISO_USDT):
    """{meta, falta, bateu} — falta 0 quando bateu; None sem liquido."""
    if liquido is None:
        return {"meta": meta, "falta": None, "bateu": None}
    falta = round(max(0.0, meta - liquido), 4)
    return {"meta": meta, "falta": falta, "bateu": liquido >= meta}


def recuperacao(historico, dia, meta=META_PISO_USDT):
    """Quanto o dia anterior com registro ficou abaixo da meta.

    Devolve {dia_anterior, liquido_anterior, falta_anterior} ou None
    quando nao ha dia anterior com registro ou ele bateu a meta.
    E a leitura honesta da "recuperacao": so com numeros do historico,
    sem meta dobrada hardcoded de nenhum dia especifico.
    """
    anteriores = [d for d in dias_com_registro(historico) if d < dia]
    if not anteriores:
        return None
    ant = agregar_dia(historico, anteriores[-1])
    if ant["liquido"] is None or ant["liquido"] >= meta:
        return None
    return {
        "dia_anterior": anteriores[-1],
        "liquido_anterior": ant["liquido"],
        "falta_anterior": round(meta - ant["liquido"], 4),
    }


def montar_painel(historico, bloco_hoje, dia, hoje=None,
                  meta=META_PISO_USDT):
    """Dict completo do painel para ``dia`` (date).

    ``historico``: lista de trades ou None (leitura falhou).
    ``bloco_hoje``: dict de zeus_painel_trader.montar_bloco (saldo,
    leque, posicao_aberta, lido_as) — so usado quando dia == hoje.
    """
    hoje = hoje or hoje_br()
    eh_hoje = (dia == hoje)
    bloco = bloco_hoje if isinstance(bloco_hoje, dict) else {}
    historico_ok = isinstance(historico, list)
    resumo = agregar_dia(historico, dia) if historico_ok else {
        "dia": dia, "n": 0, "liquido": None, "trades": [],
        "saldo_fecho": None}
    dist = distancia_meta(resumo["liquido"], meta)
    rec = recuperacao(historico, dia, meta) if historico_ok else None

    saldo = None
    saldo_ts = None
    if eh_hoje:
        s = bloco.get("saldo") or {}
        saldo = _num(s.get("valor"))
        saldo_ts = s.get("ts")
    if saldo is None:
        saldo = resumo["saldo_fecho"]

    leque = []
    posicao = None
    if eh_hoje:
        vagas = (bloco.get("leque") or {}).get("vagas") or []
        for v in vagas:
            par = v.get("par") if isinstance(v, dict) else v
            if par:
                leque.append(str(par))
        posicao = bloco.get("posicao_aberta")

    return {
        "dia": dia,
        "eh_hoje": eh_hoje,
        "historico_ok": historico_ok,
        "saldo": saldo,
        "saldo_ts": saldo_ts,
        "liquido": resumo["liquido"],
        "n_trades": resumo["n"],
        "trades": resumo["trades"],
        "meta": dist["meta"],
        "falta_meta": dist["falta"],
        "bateu_meta": dist["bateu"],
        "recuperacao": rec,
        "leque": leque,
        "posicao_aberta": posicao,
        "lido_as": bloco.get("lido_as") if eh_hoje else None,
    }
