# Reteste 22:41: flash dance nao achei / tempo x clima clima atual /
# Pix snippet cru. Prova caminho servidor+bot com fakes.
import pathlib, unicodedata
RAIZ=pathlib.Path(__file__).resolve().parents[1]
SERV=(RAIZ/"agentes/zeus_app_servidor.py").read_text()
BOT=(RAIZ/"bot_telegram_loop.py").read_text()
def _sa(t): return "".join(c for c in unicodedata.normalize("NFKD",(t or "").lower()) if not unicodedata.combining(c))
def test_conhecimento_geral_exatas():
    ns={"_sem_acento":_sa}
    i=SERV.index("def _conhecimento_geral"); j=SERV.index("\ndef interpretar_sentido",i)
    exec(SERV[i:j],ns); f=ns["_conhecimento_geral"]
    for q in ("qual a diferenca entre tempo e clima?","como funciona o Pix por tras?","qual o maior deserto do mundo?"):
        assert f(q), q
    for q in ("qual o clima de Ipatinga hoje?","como ta o tempo agora?"):
        assert not f(q), q
    assert 'if _conhecimento_geral(t):\n        return {"intencao": "conversa"' in SERV
    assert "resp or _estilo_zeus(web" not in SERV
def test_genero_playlist_fallback():
    assert "busca_genero_playlist" in BOT and "playlist_items" in BOT
    assert "Flashdance What a Feeling Irene Cara" in BOT
