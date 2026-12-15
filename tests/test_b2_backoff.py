import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_b2_backoff as b
def test_cap_bloqueia():
    b.limpar(); b.registrar_falha_b2("403 download_cap_exceeded B2", agora=1000)
    assert b.bloqueado(agora=1001) and not b.bloqueado(agora=2000)
def test_erro_comum_nao_bloqueia():
    b.limpar(); b.registrar_falha_b2("timeout rede", agora=1000)
    assert not b.bloqueado(agora=1001)
def test_estado_r2_registrado():
    b.limpar(); b.registrar_estado_r2("nao_configurado")
    assert b.estado_r2() == "nao_configurado"
