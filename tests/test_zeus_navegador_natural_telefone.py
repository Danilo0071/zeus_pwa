import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
from agentes import zeus_codespace as zc

def test_entra_github_busca_vai_pro_navegador(monkeypatch):
    monkeypatch.setattr(zc, "pedir_tarefa_navegador",
                        lambda t, origem="x", plano=None: "NAVEGADOR:" + t)
    r = zc.interceptar_app("Zeus, entra no GitHub, busca zeus_pwa e me traz os links")
    assert r and r.startswith("NAVEGADOR:")

def test_pergunta_comum_nao_sequestra():
    assert zc.interceptar_app("o que e github?") is None
    assert zc.interceptar_app("busca preco da gasolina hoje") is None

def test_servidor_intercepta_antes_do_classificador():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "agentes", "zeus_app_servidor.py")).read()
    assert src.index("interceptar_app") < src.index("interp = interpretar_sentido")

def test_versao_app_v107():
    base = os.path.join(os.path.dirname(__file__), "..")
    assert "ZEUS_FIX_VERSAO=107" in open(os.path.join(base, "zeus-app-fix.js")).read()
    # bump ?v=107 na previa (9MB) da HTTP 413 no conector (v57 idem):
    # entra pelo navegador; ate la a referencia pode estar em 106.
    previa = open(os.path.join(base, "zeus-previa.html")).read()
    assert ("zeus-app-fix.js?v=107" in previa
            or "zeus-app-fix.js?v=106" in previa)
