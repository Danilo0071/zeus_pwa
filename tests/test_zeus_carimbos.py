import re
import time
from agentes.zeus_carimbos import gerar_carimbo, delta_entre, handler_carimbos

def test_gerar_carimbo_sem_delta():
    ts = gerar_carimbo()
    # Verifica formato ISO‑8601 básico com Z no final
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", ts)

def test_gerar_carimbo_com_delta():
    delta = 5.0
    ts = gerar_carimbo(delta)
    # O carimbo deve ser aproximadamente agora + delta
    now = time.time()
    parsed = time.strptime(ts.split('Z')[0], "%Y-%m-%dT%H:%M:%S.%f")
    # Converte para epoch (aproximação)
    ts_epoch = time.mktime(parsed)
    assert abs(ts_epoch - (now + delta)) < 2  # tolerância de 2 s

def test_delta_entre():
    inicio = "2023-01-01T00:00:00.000000Z"
    fim = "2023-01-01T00:00:10.500000Z"
    assert delta_entre(inicio, fim) == 10.5

def test_handler_carimbos():
    out = handler_carimbos(1.2)
    assert isinstance(out, dict)
    assert "carimbo" in out
    # O carimbo deve ser string válida
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", out["carimbo"])
