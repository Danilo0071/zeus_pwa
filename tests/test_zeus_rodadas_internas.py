import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
from agentes.zeus_rodadas_internas import RODADAS,devidas,rodar,propor_desligar_crons
NOMES={"Ângelo","Argos","Talos","Cronos","Hélios","Érebo","Héstia"}
def test_registro_nomes_internos():
    assert len(RODADAS)==8 and {r["nome"] for r in RODADAS}==NOMES
def test_devidas_respeita_ultima():
    agora=10**9
    assert devidas({r["cron"]:agora for r in RODADAS},agora)==[]
    assert len(devidas({},agora))==8
def test_rodar_heartbeat_erro_isolado():
    ex={r["cron"]:(lambda:"ok") for r in RODADAS}; alvo=RODADAS[0]["cron"]; ex[alvo]=lambda:1/0
    feitos=rodar(ex,{},10**9)
    assert len(feitos)==8 and all(f["nome"] in NOMES for f in feitos)
    assert [f for f in feitos if f["cron"]==alvo][0]["ok"] is False
    assert sum(1 for f in feitos if f["ok"])==7
def test_propor_desligar_exige_prova_todas():
    assert propor_desligar_crons({})==[]
    assert len(propor_desligar_crons({r["cron"]:True for r in RODADAS}))==8
