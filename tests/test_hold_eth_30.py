import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))
import zeus_hold as h
import zeus_ponte_muse as p

def test_hold_30_prazo_stake_limite():
    assert h.hold_valor_alocado(4690.47, 30) == 1407.14
    assert h.hold_valor_alocado(4690.47) == 938.09
    est = h.hold_novo_estado("ETHUSDT", "ordem Danilo", 20, agora_ts=1000000,
                             valor_usdt=1407.14, pct_capital=30, prazo_dias=30,
                             stake={"referencia": "Lido stETH", "apy_pct": 3.01},
                             ordem={"tipo": "limite", "desconto_pct": 0.2})
    assert est["pct_capital"] == 30 and est["prazo_dias"] == 30
    assert abs(h.hold_limite_preco(1563.17, 1562.0, 0.2) - 1560.04366) < 0.01
    h.hold_registrar_compra(est, 1560.04, 0.900184, agora_ts=1000000)
    assert h.hold_deve_vender(est, 1500, 1000000 + 6 * 86400)[0] is None
    assert h.hold_deve_vender(est, 1500, 1000000 + 30 * 86400)[0] == "prazo"
    assert abs(h.hold_stake_acumulado(est, 1000000 + 86400) - 0.00007423) < 1e-8
    ok, erro, norm = p.validar_veredito("hold_escolha", {
        "moeda": "ETHUSDT", "alvo_pct": 20, "pct_capital": 30,
        "stake": {"referencia": "Lido stETH", "apy_pct": 2.29, "prazo_maximo_dias": 30},
        "preco_referencia_usdt": 1563.17})
    assert ok and norm["pct_capital"] == 30 and norm["prazo_dias"] == 30
    assert norm["stake"]["apy_pct"] == 3.01 and norm["ordem"]["desconto_pct"] == 0.2
