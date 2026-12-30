# Roteador por classe: Groq conversa, Nemotron codigo, Gemini
# midia, Heretic sempre ultimo. Sem rede: _enviar_llm mockado.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_app_servidor as srv  # noqa: E402


def _mock(monkeypatch, respostas):
    chamadas = []

    def fake(provedor, mensagens, tokens, temperatura, json_mode=False,
             timeout=10, classe=None):
        chamadas.append((provedor, classe, timeout))
        return respostas.get(provedor, ("", "falha " + provedor))

    monkeypatch.setattr(srv, "_enviar_llm", fake)
    return chamadas


def test_classe_conversa_codigo_midia():
    assert srv._classe_llm("e ai zeus, como voce ta hoje?") == "conversa"
    assert srv._classe_llm(
        "corrige esse codigo python, deu traceback") == "codigo"
    assert srv._classe_llm("descreve a foto que te mandei") == "midia"


def test_conversa_nemotron_primeiro_com_meta(monkeypatch):
    chamadas = _mock(monkeypatch, {"nvidia": ("To bem, Danilo.", "")})
    meta = {}
    texto, erro = srv._llm_diag("como voce ta?", tokens=350,
                                classe="conversa", meta=meta)
    assert texto and not erro
    assert chamadas[0][0] == "nvidia" and chamadas[0][2] >= 20
    assert meta["provedor"] == "nvidia"
    assert meta["modelo"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert meta["classe"] == "conversa" and meta["ms"] >= 0


def test_codigo_nemotron_primeiro(monkeypatch):
    chamadas = _mock(monkeypatch, {"nvidia": ("def f(): pass", "")})
    meta = {}
    texto, _ = srv._llm_diag("escreve uma funcao python de soma",
                             tokens=800, meta=meta)
    assert texto and chamadas[0][0] == "nvidia"
    assert meta["modelo"] == "nvidia/nemotron-3-ultra-550b-a55b"


def test_midia_gemini_primeiro_e_heretic_ultimo(monkeypatch):
    monkeypatch.setenv("ZEUS_HERETIC", "1")
    assert srv._ordem_provedores("midia")[0] == "gemini"
    for classe in ("conversa", "codigo", "midia", "interpretacao"):
        assert srv._ordem_provedores(classe)[-1] == "heretic"


def test_conversa_natural_nao_busca_web():
    assert not srv._precisa_web_conversa("como voce ta se sentindo?")
    assert srv._precisa_web_conversa("qual o preco do bitcoin hoje?")
