import importlib.util, pathlib
spec=importlib.util.spec_from_file_location('p',pathlib.Path(__file__).parents[1]/'agentes/zeus_plano_exec.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
plano={'par':'EULUSDT','lado':'BUY','zona_min':0.714,'zona_max':0.724,'stop_pct':1.57,'tp_pct':4.5,'margem_max_pct':20,'vol_min':0.85}
def test_funding_extremo_veta():
 ok,mot,_=m.avaliar_plano(plano,0.721,1.64,-0.2557,0.1,score=2); assert not ok and 'squeeze' in mot
def test_funding_normal_passa():
 ok,_,_=m.avaliar_plano(plano,0.721,1.64,-0.02,0.1,score=2); assert ok
def test_be_025():
 t=(pathlib.Path(__file__).parents[1]/'bot_telegram_loop.py').read_text()
 assert 'be_gatilho = 0.25 * r_usdt' in t and 'be_stop = 0.10 * r_usdt' in t
