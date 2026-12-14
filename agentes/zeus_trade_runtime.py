"""Runtime integracao decisao reuniao: callbacks injetados, sem segredo/ordem direta.
P0, anomalia5, margem teto, saida R/MFE, fantasma, calendario, zonas."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
try:
    from zeus_trade_melhorias2 import *
    import zeus_trade_melhorias2 as m
except Exception:
    from agentes import zeus_trade_melhorias2 as m
    from agentes.zeus_trade_melhorias2 import *

def tick_anomalia(candidatas, criar_job, agora=None, ultimo=None):
    """candidatas: dicts par/vol5/d15/oi/funding/d24/spread. Tier A cria job."""
    ultimo=ultimo or {}; criados=[]
    for c in candidatas or []:
        a=m.avaliar_anomalia(c.get('par'),c.get('vol5'),c.get('d15'),c.get('oi'),c.get('funding'),c.get('d24'),c.get('spread'))
        if not a or a.tier!='A': continue
        if ultimo.get(a.par) and agora and not m.cooldown_ok(ultimo[a.par],agora): continue
        criar_job({'tipo':'anomalia','par':a.par,'lado':a.lado,'score':a.score,'motivos':a.motivos})
        criados.append(a.par)
    return criados

def registrar_nao_execucao(job_id,portao,motivo,valores,emitir,alertar):
    ev={'tipo':'nao_execucao','job_id':job_id,'portao':portao,'motivo':motivo,'valores':valores or {},'executou':False}
    emitir(ev); alertar(f"NAO EXECUTOU {job_id} {portao}: {motivo}")
    return ev

def margem_segura(pedida,saldo,lev,stop):
    teto=m.margem_maxima_pelo_teto(saldo,lev,stop)
    return min(float(pedida),teto)

def saida_r(entrada,preco,lado,r_pct,mfe_pct=None):
    """Retorna acao protecao em R + captura."""
    sinal=1 if lado=='BUY' else -1
    lucro=(preco-entrada)/entrada*100*sinal
    r=lucro/r_pct if r_pct else 0
    mfe=max(mfe_pct or lucro,lucro)
    acao='SEGURAR'
    if r>=1: acao='PARCIAL_30_TRAIL'
    elif r>=0.5: acao='BE_TRAVA_0.25R'
    captura=round(lucro/mfe,4) if mfe>0 else None
    return {'r':round(r,4),'lucro_pct':round(lucro,4),'mfe_pct':round(mfe,4),'captura':captura,'acao':acao}

def fantasma_vigia(par,preco,agora_iso):
    return {'par':par,'preco':preco,'hora':agora_iso,'conferir_apos_h':4,'alvo_pct':2.4,'stop_pct':1.2}

def calendario(eventos,agora):
    """eventos [(nome,datetime)] -> marcos T-24/2h/35min devidos."""
    out=[]
    for nome,quando in eventos or []:
        for rotulo,delta in [('T-24h',timedelta(hours=24)),('T-2h',timedelta(hours=2)),('T-35min',timedelta(minutes=35))]:
            if quando-delta <= agora < quando: out.append((nome,rotulo))
    return out

def zona_tocada(preco,zona):
    return zona['min']<=preco<=zona['max'] and m.rr_liquido(zona['tp'],zona['stop'])>=1.8
