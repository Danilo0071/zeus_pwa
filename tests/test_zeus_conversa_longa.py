import pathlib
import agentes.zeus_app_servidor as srv
def test_historico_conversa_com_memoria():
    msgs = srv._historico_conversa({"ultimas": [{"de": "danilo", "texto": "assunto Lua"}, {"de": "zeus", "texto": "resposta anterior"}], "resumo_memoria": "gosta de astronomia"})
    assert any("astronomia" in m["content"] for m in msgs)
    assert msgs[-1] == {"role": "assistant", "content": "resposta anterior"}
def test_nemotron_primeiro_conversa_longa():
    assert srv._ordem_provedores("conversa", 1200)[0] == "nvidia"
def test_sem_corte_curto():
    src = pathlib.Path("agentes/zeus_app_servidor.py").read_text(encoding="utf-8")
    assert "tokens=1200" in src and "_historico_conversa(contexto)" in src
    assert "frases[:5]" not in src
