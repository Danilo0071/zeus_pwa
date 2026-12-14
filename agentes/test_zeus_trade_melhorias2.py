import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from zeus_trade_melhorias2 import *

def t(nome, cond):
    print(("PASS " if cond else "FAIL ")+nome); assert cond, nome

# casos reais 14/12
t("AIA 06:09 tier A", avaliar_anomalia("AIA",12.3,5.0,oi1h_pct=12.43,funding_pct=-0.0219,delta24_pct=15.57).tier=="A")
t("MIRA 06:53 tier A/B", avaliar_anomalia("MIRA",6.7,4.0,funding_pct=-0.0223,delta24_pct=10.66) is not None)
t("BR rompimento esticado nao persegue", avaliar_anomalia("BR",33,12.1,oi1h_pct=33.8) is None)
t("pump +42%24h fora", avaliar_anomalia("MIRA",9,5,oi1h_pct=9,delta24_pct=42) is None)
t("spread iliquido fora", avaliar_anomalia("X",9,5,oi1h_pct=9,spread_pct=0.4) is None)
t("dump nascendo SELL", avaliar_anomalia("Y",8,-4,oi1h_pct=6).lado=="SELL")
t("latencia AIA estourou", not latencia_ok("2026-12-14T06:09:00-03:00","2026-12-14T09:42:00-03:00"))
t("latencia meta ok", latencia_ok("2026-12-14T06:09:00-03:00","2026-12-14T06:14:00-03:00"))
t("cooldown anti-spam", not cooldown_ok("2026-12-14T09:42:00-03:00","2026-12-14T09:58:00-03:00",30))
# LTC BUY 17:25: tp3.05 sl1.53
t("LTC rr 1.81", rr_liquido(3.05,1.53)==1.8098)
t("LTC p_min", p_minimo(3.05,1.53)==0.3559)
t("EV positivo p.5", ev_pct(0.5,3.05,1.53)>0)
t("EV negativo p.3", ev_pct(0.3,3.05,1.53)<0)
t("teto manda margem", margem_maxima_pelo_teto(4680.77,2,1.53)==13.07)
t("risco margem25 estoura teto", risco_usdt(4680.77,25,2,1.53)>4680.77*0.004)
t("kelly cap", kelly_fracao(0.9,6,1.5)<=0.25)
t("troca vaga exige folga", deve_trocar_vaga(0.5,0.2) and not deve_trocar_vaga(0.3,0.2))
# P0
ev=evento_nao_execucao("PT-1","risco","veto")
t("nao_execucao executou false", ev["executou"] is False and "NAO executou" in ev["alerta"])
t("portao invalido normaliza", evento_nao_execucao("PT-1","x","m")["portao"]=="desconhecido")
t("entregue nao prova", not entregue_executou({"status":"entregue"}) and entregue_executou({"executou":True}))
t("reavalia 1x", deve_reavaliar(1,0.3,1.9) and not deve_reavaliar(2,0.3,1.9))
# saida: trajetoria tipo ENA pico alto devolve
traj=[0.2,0.6,1.0,1.6,2.0,1.7,1.4,1.1]
s_velha=simular_saida(traj,parcial_pct=50,parcial_em_r=1.0,trail_r=1.0)
s_nova=simular_saida(traj,parcial_pct=30,parcial_em_r=1.0,trail_r=0.5)
t("saida nova captura mais", s_nova[0]>s_velha[0])
t("captura calculada", s_nova[2] is not None and s_nova[1]==2.0)
t("stop -1R", simular_saida([0.1,-0.5,-1.0])[0]==-1.0)
t("be trava", simular_saida([0.6,0.2])[0]>=0.1)
# fantasmas
t("wilson 5/5 nao e certeza", wilson(5,5)[0]<0.6)
t("calibrar exige amostra", not calibrar(5,0)["propor_revisao"])
t("calibrar 18/20 propoe", calibrar(18,2)["propor_revisao"])
f=fantasma("ENA","SELL",0.1001,"2026-12-14T18:45:00-03:00",origem="vigia")
t("fantasma sell alvo", conferir_fantasma(f,0.0970)=="alvo")
t("fantasma aberto", conferir_fantasma(f,0.1000)=="aberto")
# funil + decisao
t("funil execucao vazando", funil(10,8,4,2,1)["aprovacao->execucao"]==0.5)
t("decisao forte margem40", decisao_final(0.6,4.0,1.8,1.5)[1]==40)
t("sem catalisador margem20", decisao_final(0.6,4.0,1.8,1.5,catalisador=False)[1]==20)
t("volume BARD wait", decisao_final(0.7,4.0,1.8,0.57)[0]=="WAIT")
t("funding contra wait", decisao_final(0.7,4.0,1.8,2.0,funding_contra=True)[0]=="WAIT")
t("gatilho margem20", decisao_final(0.5,2.6,1.53,1.1,gatilho=True)[1]==20)
print("TODOS PASS")
