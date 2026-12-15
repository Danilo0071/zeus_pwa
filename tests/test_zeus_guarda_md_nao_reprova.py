"""Guarda anti-store-local (zeus_neuralese_forcar.avaliar_proposta) so olha .py.

Buffy 15/12: teste ao vivo do item 6 mostrou que docs/*.md (allowlist)
reprovava como "sintaxe invalida"; a guarda fazia ast.parse em todo arquivo.
"""
import sys

sys.path.insert(0, "agentes")
import zeus_neuralese_forcar as zf


def test_md_nao_reprova_e_py_lixo_reprova():
    r = zf.avaliar_proposta({"docs/prova_item6_licao.md": "prova item 6 ok\n"})
    assert r["ok"], r
    r2 = zf.avaliar_proposta({"agentes/quebrado.py": "def (:\n"})
    assert not r2["ok"]
    r3 = zf.avaliar_proposta({"agentes/ok.py": "VALOR = 1\n"})
    assert r3["ok"], r3


if __name__ == "__main__":
    test_md_nao_reprova_e_py_lixo_reprova()
    print("guarda-md ok")
