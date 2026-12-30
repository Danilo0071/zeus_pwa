"""Rodadas internas do Zeus (sem token Muse): registro, devidas, execucao, heartbeat.
Agentes internos do Zeus (dele, nao Muse): Angelo=ponte, Argos=vigia leque,
Talos=anti-travamento/resiliencia, Cronos=painel/meta, Helios=monitor diario,
Erebo=fantasmas/licoes, Hestia=HOLD."""
RODADAS=[{'cron': 'zeus-ponte-trade-worker', 'agente': 'agentes/zeus_ponte_muse.py', 'funcao': 'ponte trade vereditos', 'cadencia_min': 3}, {'cron': 'zeus-ponte-muse-worker', 'agente': 'agentes/zeus_ponte_muse.py', 'funcao': 'ponte fila geral', 'cadencia_min': 5}, {'cron': 'trader-varredura-leque-20min', 'agente': 'agentes/zeus_vigia.py', 'funcao': 'varredura leque', 'cadencia_min': 10}, {'cron': 'zeus-ponte-vigia-anti-travamento', 'agente': 'agentes/zeus_resiliencia.py+zeus_monitor_ao_vivo.py', 'funcao': 'anti-travamento heartbeat', 'cadencia_min': 10}, {'cron': 'painel-meta-trade-horario', 'agente': 'agentes/zeus_painel_meta.py+zeus_painel_snapshot.py', 'funcao': 'painel meta', 'cadencia_min': 60}, {'cron': 'trader-monitor-diario', 'agente': 'agentes/zeus_monitor_ao_vivo.py+zeus_meta_dia.py', 'funcao': 'monitor diario', 'cadencia_min': 1440}, {'cron': 'zeus-fantasmas-analise-3dias', 'agente': 'agentes/zeus_nao_execucao.py+zeus_licoes.py', 'funcao': 'fantasmas 3 dias', 'cadencia_min': 4320}, {'cron': 'hold-eth-analise-2-3dias', 'agente': 'agentes/zeus_hold.py', 'funcao': 'HOLD ETH', 'cadencia_min': 3600}]
NOMES_INTERNOS=[("anti","Talos"),("resiliencia","Talos"),("ponte","Ângelo"),("leque","Argos"),("monitor","Hélios"),("painel","Cronos"),("meta","Cronos"),("fantasma","Érebo"),("licoe","Érebo"),("nao_execucao","Érebo"),("hold","Héstia"),("vigia","Argos")]
def nome_interno(rodada):
    alvo=(str(rodada.get("cron",""))+" "+str(rodada.get("agente",""))).lower()
    for chave,nome in NOMES_INTERNOS:
        if chave in alvo: return nome
    return rodada.get("agente","")
for _r in RODADAS: _r["nome"]=nome_interno(_r)
def _intervalo_seg(r):
    if r.get("intervalo_seg"): return r["intervalo_seg"]
    if r.get("intervalo_min"): return r["intervalo_min"]*60
    if r.get("cada_min"): return r["cada_min"]*60
    if r.get("intervalo"): return r["intervalo"]
    if r.get("cada_seg"): return r["cada_seg"]
    return 1800
def devidas(ultima_ts, agora):
    ultima_ts=ultima_ts or {}
    return [r for r in RODADAS if agora-ultima_ts.get(r["cron"],0)>=_intervalo_seg(r)]
def rodar(executores, ultima_ts, agora):
    feitos=[]
    for r in devidas(ultima_ts, agora):
        fn=(executores or {}).get(r["cron"])
        registro={"cron":r["cron"],"nome":r.get("nome") or nome_interno(r),"agente":r.get("agente"),"ts":agora,"ok":False,"detalhe":""}
        try:
            if fn is None: raise LookupError("executor nao ligado: "+r["cron"])
            resultado=fn()
            registro["ok"]=True; registro["detalhe"]=str(resultado)[:300] if resultado is not None else "ok"
        except Exception as e:
            registro["detalhe"]=type(e).__name__+": "+str(e)[:200]
        ultima_ts[r["cron"]]=agora
        feitos.append(registro)
    return feitos
def propor_desligar_crons(provas):
    provas=provas or {}
    return [r["cron"] for r in RODADAS if provas.get(r["cron"])] if all(provas.get(r["cron"]) for r in RODADAS) else []
