import sys,os
sys.path.insert(0,os.path.dirname(__file__))
from datetime import datetime,timezone,timedelta
from zeus_trade_runtime import *
ok=0; tot=0
def ck(c):
 global ok,tot; tot+=1; ok+=bool(c); assert c
jobs=[]
ck(tick_anomalia([{'par':'AIAUSDT','vol5':12,'d15':4,'oi':12}],jobs.append)==['AIAUSDT'])
ck(tick_anomalia([{'par':'BRUSDT','vol5':33,'d15':20,'oi':20}],jobs.append)==[])
ev=[]; al=[]
ck(registrar_nao_execucao('PT1','sizing','risco>teto',{},ev.append,al.append)['executou'] is False and al)
ck(margem_segura(25,4680.77,2,1.53)==13.07)
ck(saida_r(100,102,'BUY',2)['acao']=='PARCIAL_30_TRAIL')
ck(saida_r(100,101,'BUY',2)['acao']=='BE_TRAVA_0.25R')
ck(saida_r(100,99,'SELL',2)['r']==0.5)
ck(fantasma_vigia('X',1,'t')['conferir_apos_h']==4)
ag=datetime(2026,12,14,20,tzinfo=timezone.utc)
ck(calendario([('STRK',ag+timedelta(hours=1))],ag))
ck(zona_tocada(10,{'min':9,'max':11,'tp':3.6,'stop':1.8}))
ck(not zona_tocada(12,{'min':9,'max':11,'tp':3.6,'stop':1.8}))
print(f"{ok}/{tot} PASS")
