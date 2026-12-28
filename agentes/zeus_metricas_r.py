# -*- coding: utf-8 -*-
"""Metricas em R real por fechamento (Danilo 28/12, corte 10-15 trades).

R real = risco liquido planejado na entrada (risco_r_usdt, teto 0,40% do
notional), tipicamente US$2,4-6 — NAO 0,40% do saldo (~US$20). Modulo puro:
nao abre/fecha nada, nao muda cerca/escada/travas. So mede, p/ decidir com
numero se a saida atual tem expectativa positiva.
"""


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def metricas_fechamento(pnl_liquido_usdt, risco_r_usdt, pico_pnl_usdt=None,
                        vale_pnl_usdt=None):
    """Devolve dict em R ou None sem R valido (nunca inventa denominador)."""
    pnl, r = _num(pnl_liquido_usdt), _num(risco_r_usdt)
    if pnl is None or r is None or r <= 0:
        return None
    pico, vale = _num(pico_pnl_usdt), _num(vale_pnl_usdt)
    return {
        "risco_r_usdt": round(r, 6),
        "pnl_r": round(pnl / r, 6),
        "mfe_r": round(pico / r, 6) if pico is not None else None,
        "mae_r": round(vale / r, 6) if vale is not None else None,
        "devolucao_pico_r": (round((pico - pnl) / r, 6)
                             if pico is not None else None),
    }


def agregar_expectativa(fechamentos, limite=15):
    """Expectativa dos ultimos `limite` fechamentos com pnl_r valido.

    Corte Danilo 28/12: 10-15 trades provam execucao/cerca/escada e dao a
    primeira leitura de expectativa; nao provam lucro consistente.
    """
    rs = []
    for f in (fechamentos or []):
        v = _num((f or {}).get("pnl_r")) if isinstance(f, dict) else _num(f)
        if v is not None:
            rs.append(v)
    rs = rs[-int(limite):] if limite else rs
    if not rs:
        return {"n": 0, "expectativa_r": None, "ganho_medio_r": None,
                "perda_media_r": None, "acerto": None, "soma_r": 0.0}
    ganhos = [x for x in rs if x > 0]
    perdas = [x for x in rs if x < 0]
    return {
        "n": len(rs),
        "expectativa_r": round(sum(rs) / len(rs), 6),
        "ganho_medio_r": round(sum(ganhos) / len(ganhos), 6) if ganhos else None,
        "perda_media_r": round(sum(perdas) / len(perdas), 6) if perdas else None,
        "acerto": round(len(ganhos) / len(rs), 6),
        "soma_r": round(sum(rs), 6),
    }


def shadow_saida_r(caminho_pnl_r, be_em_r=1.0, trailing_r=0.6, stop_r=-1.0):
    """Shadow (sem ordem real): BE em +1R, depois trailing de 0,6R do pico.

    caminho_pnl_r: pnl marcado em R, tick a tick. Devolve pnl_r de saida
    simulado e o motivo. Mesmo risco em dolar de hoje: so a regra de saida
    muda, p/ comparar com a escada atual no mesmo caminho.
    """
    pico = None
    armado = False
    ultimo = None
    for bruto in (caminho_pnl_r or []):
        pnl = _num(bruto)
        if pnl is None:
            continue
        ultimo = pnl
        pico = pnl if pico is None else max(pico, pnl)
        if pnl <= stop_r:
            return {"pnl_r": round(stop_r, 6), "motivo": "shadow_stop"}
        if pico >= be_em_r:
            armado = True
        if armado:
            trava = max(0.0, pico - trailing_r)
            if pnl <= trava:
                return {"pnl_r": round(trava, 6), "motivo": "shadow_trailing"}
    if ultimo is None:
        return {"pnl_r": None, "motivo": "shadow_sem_dados"}
    return {"pnl_r": round(ultimo, 6), "motivo": "shadow_fim_caminho"}
