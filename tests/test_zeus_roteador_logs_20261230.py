"""30/12 20:27 logs Streamlit: Groq 403/1010, Gemini contents,
Nemotron ausente dos logs, Heretic 78-85s, Tavily 401."""
import agentes.zeus_app_servidor as srv
from agentes import zeus_roteador_llm as rot


def test_headers_navegador_groq():
    h = srv._headers_http({"Authorization": "Bearer x"})
    assert "Mozilla/5.0" in h["User-Agent"] and "Chrome/" in h["User-Agent"]
    assert h["Accept"] == "application/json"


def test_gemini_contents_so_system():
    corpo = srv._corpo_gemini(
        [{"role": "system", "content": "prompt longo"}], 900, 0.7)
    assert corpo["contents"][0]["parts"][0]["text"] == "prompt longo"
    corpo2 = srv._corpo_gemini(
        [{"role": "system", "content": "persona"},
         {"role": "assistant", "content": "antes"},
         {"role": "user", "content": "e isso?"}], 1200, 0.7)
    assert corpo2["systemInstruction"]["parts"][0]["text"] == "persona"
    assert [c["role"] for c in corpo2["contents"]] == ["model", "user"]
    assert corpo2["contents"][1]["parts"][0]["text"] == "e isso?"


def test_nemotron_primeiro_conversa_longa_e_log_ausente(monkeypatch, capsys):
    assert srv._ordem_provedores("conversa", 1200)[0] == "nvidia"
    for nome in ("NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY", "NEMOTRON_API_KEY"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(srv, "_enviar_llm",
                        lambda *a, **k: ("ok", ""))
    texto, _ = srv._llm_diag(
        [{"role": "user", "content": "conversa longa"}], tokens=1200,
        classe="conversa")
    assert texto == "ok"
    saida = capsys.readouterr().out
    assert "provedor=nvidia" in saida and "chave ausente" in saida


def test_heretic_teto_curto_e_tokens(monkeypatch):
    assert rot.TIMEOUTS["heretic"] <= 25
    assert rot._fatia("heretic", 999, 0) <= 25
    monkeypatch.setenv("ZEUS_HERETIC", "1")
    visto = {}

    def fake_http(url, corpo, headers, timeout=12):
        visto.update(corpo=corpo, timeout=timeout)
        return {"choices": [{"message": {"content": "curto"}}]}

    monkeypatch.setattr(srv, "_http_json", fake_http)
    texto, erro = srv._enviar_llm(
        "heretic", [{"role": "user", "content": "oi"}], 1200, 0.7,
        timeout=20)
    assert texto == "curto" and not erro
    assert visto["corpo"]["max_tokens"] <= 256


def test_tavily_401_cai_pra_reserva(monkeypatch):
    import urllib.error
    monkeypatch.setenv("TAVILY_API_KEY", "invalida")
    chamadas = []

    def fake_http(*a, **k):
        chamadas.append(1)
        raise urllib.error.HTTPError(
            "https://api.tavily.com/search", 401, "unauthorized", {}, None)

    monkeypatch.setattr(srv, "_http_json", fake_http)
    monkeypatch.setattr(srv, "_web_gratis",
                        lambda q: ("reserva duckduckgo", ""))
    texto, erro = srv._buscar_web_diag("noticia de hoje")
    assert texto == "reserva duckduckgo" and not erro
    assert len(chamadas) == 1  # 401 nao repete, reserva na hora
