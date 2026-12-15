import pathlib
from agentes.revisor import RevisorPR

def test_analisar_diff_simples():
    diff = """
- assinatura_inventada_de_novo()
+ assinatura_real()
- codificar()
+ codificar_real()
"""
    revisor = RevisorPR(diff)
    veredictos = revisor.analisar()
    assert any(v['erro'] == 'assinatura_inventada_de_novo' for v in veredictos)
    assert any(v['erro'] == 'remocao_codec_real' for v in veredictos)
