import ast, math, os
from pathlib import Path
SRC=(Path(__file__).parents[1]/"bot_telegram_loop.py").read_text()
tree=ast.parse(SRC)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_calcular_quantidade_demo"]
ns={"math":math,"os":os,"LEVERAGE":2,"LIQ_BUFFER_FATOR":1.0,
"RISCO_R_PCT":0.0008,"RISCO_R_GRANDE_PCT":0.0030,"MAX_CAPITAL_PCT":0.05,
"MARGEM_GRANDE_MAX_PCT":0.10,"MARGEM_MANUAL_NORMAL_PCT":0.0267,
"RISCO_MANUAL_NORMAL_MAX_PCT":0.0016,
"_filtros_simbolo":lambda s:{"notional":5,"qty_dec":8},
"_seguro":lambda f,*a,**k:f(*a,**k),"_fator_risco":lambda *a,**k:0.5,
"carregar_filtros_exchange":lambda *a,**k:None}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"bot","exec"),ns)
calc=ns["_calcular_quantidade_demo"]
SALDO=4674.54
def margem(q,preco): return q*preco/2
def risco(q,preco,stop): return q*preco*stop/100

def test_fil_manual_normal_margem_playbook_sem_riskoff():
    q=calc(SALDO,0.3777,2.4,"FILUSDT",20,plano_manual=True)
    assert 120 <= margem(q,0.3777) <= 126
    assert risco(q,0.3777,2.4) <= SALDO*0.0016+0.01

def test_auto_continua_riskoff_e_pequeno():
    q=calc(SALDO,0.3777,2.4,"FILUSDT",20,plano_manual=False)
    assert 37 <= margem(q,0.3777) <= 40

def test_manual_grande_r030_sem_corte():
    q=calc(SALDO,0.0982,3.0,"ENAUSDT",40,plano_manual=True)
    assert 225 <= margem(q,0.0982) <= 240
    assert abs(risco(q,0.0982,3.0)-SALDO*0.003) < 0.05

def test_stop_largo_respeita_teto_r_manual():
    q=calc(SALDO,6.85,3.4,"LINKUSDT",20,plano_manual=True)
    assert risco(q,6.85,3.4) <= SALDO*0.0016+0.01
    assert margem(q,6.85) < 125

def test_ctx_passa_plano_manual():
    assert 'plano_manual=bool(ctx.get("plano_manual"))' in SRC
