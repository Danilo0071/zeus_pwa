# Danilo 30/12 21:25-21:26: Spotify nao respondeu (token curto fora
# de /comando), ansiedade sem resposta, voz AbortError/Luciana e
# ordem de plano composto com volta automatica pras curtidas.
import json
import pathlib
import threading
import time

RAIZ = pathlib.Path(__file__).resolve().parents[1]
SERV = (RAIZ / "agentes/zeus_app_servidor.py").read_text()
APP = (RAIZ / "app.py").read_text()
JS = (RAIZ / "zeus-app-fix.js").read_text()
LOADER = (RAIZ / "zeus-v35.html").read_text()


def _extrair(fonte, inicio, fim):
    i = fonte.index(inicio)
    j = fonte.index(fim, i)
    return fonte[i:j]


def _servidor():
    """Executa so o bloco v115 do servidor (snapshot parcial nao
    importa o modulo inteiro: faltam modulos irmaos do repo)."""
    import unicodedata

    def _sem_acento(t):
        return "".join(c for c in unicodedata.normalize(
            "NFKD", (t or "").lower()) if not unicodedata.combining(c))

    ns = {"threading": threading, "time": time, "json": json,
          "_sem_acento": _sem_acento,
          "_llm_diag": lambda *a, **k: ("", "sem llm no teste")}
    bloco = _extrair(SERV, "_ACOES_SPOTIFY_SEGURAS",
                     "def executar_comando")
    exec(bloco, ns)
    return ns


def test_tres_exemplos_compostos_danilo():
    z = _servidor()
    p1 = z["_plano_spotify_composto"](
        "coloca pra mim Raça Negra e depois volta pras músicas curtidas")
    assert p1 == {"tipo": "artista", "termo": "raca negra",
                  "quantidade": 5}
    p2 = z["_plano_spotify_composto"](
        "coloca Eduardo Costa música tal, entende e volta depois")
    assert p2 == {"tipo": "faixa", "termo": "tal eduardo costa",
                  "quantidade": 1}
    p3 = z["_plano_spotify_composto"](
        "coloca as cinco melhores do Roberto Carlos e depois volta "
        "pras músicas curtidas")
    assert p3 == {"tipo": "melhores", "termo": "roberto carlos",
                  "quantidade": 5}


def test_plano_nao_dispara_sem_volta():
    z = _servidor()
    assert z["_plano_spotify_composto"]("toca quadros no Spotify") is None
    assert z["_plano_spotify_composto"](
        "volta a musica anterior no Spotify") is None
    assert z["_plano_spotify_composto"](
        "toca minhas curtidas no Spotify") is None
    assert z["_plano_spotify_composto"](
        "coloca as cinco melhores do Roberto Carlos") is None


def test_escopo_seguro_so_spotify_com_rate():
    z = _servidor()
    chamadas = []
    seguro = z["_spotify_seguro"](
        lambda a, arg=None: chamadas.append((a, arg)) or "ok")
    assert seguro("tocar", "quadros") == "ok"
    assert seguro("plano_curtidas", "{}") == "ok"
    assert seguro("buscar", "quadros") == "ok"
    assert "nao e do Spotify" in seguro("slack_enviar", "oi")
    assert "nao e do Spotify" in seguro("github", "x")
    assert chamadas == [("tocar", "quadros"), ("plano_curtidas", "{}"),
                        ("buscar", "quadros")]
    # handler: /comando no escopo curto forcando _so_spotify
    assert '"/comando")' in SERV
    assert "executar_comando(dados.get(\"texto\", \"\"),\n" \
           "                                        _spotify_req, _so_spotify=True)" in SERV
    assert "_spotify_seguro(spotify_comando)" in SERV
    assert "_spotify_req = None if _escopo_st" not in SERV


def test_ansiedade_responde_sem_diagnostico_sem_estourar():
    z = _servidor()
    assert z["_saude_geral"]("que acabar com a ansiedade") is not None
    assert z["_saude_geral"]("qual o preco do bitcoin hoje") is None
    t0 = time.monotonic()
    r = z["_responder_saude_geral"]("o que fazer pra acabar com a ansiedade",
                                    prazo_s=0.2)
    assert time.monotonic() - t0 < 5
    assert r["final"] is True and r["acao"] == "saude_geral"
    assert "diagnostico" in r["resposta"]
    assert "servidor nao respondeu" not in r["resposta"]


def _bot_fake():
    """app.py plano/buscar com cliente Spotify falso."""
    ns = {}
    bloco = _extrair(APP, "def _zf_spotify_curtidas_uris",
                     "def _zf_spotify_comando")
    tocadas = {}

    class FakeSp:
        def search(self, q, limit=5, type="track"):
            if type == "artist":
                nome = q.title()
                return {"artists": {"items": [
                    {"id": "art1", "name": nome}]}}
            return {"tracks": {"items": [
                {"uri": "spotify:track:faixa1", "name": "Tal",
                 "artists": [{"name": "Eduardo Costa"}]}]}}

        def artist_top_tracks(self, aid, country="BR"):
            return {"tracks": [
                {"uri": "spotify:track:top%d" % i, "name": "Top %d" % i,
                 "artists": [{"name": "Artista"}]} for i in range(10)]}

        def current_user_saved_tracks(self, limit=50, offset=0):
            return {"items": [
                {"track": {"uri": "spotify:track:curtida%d" % i}}
                for i in range(3)], "next": None}

        def devices(self):
            return {"devices": [{"id": "tv", "is_active": True}]}

        def start_playback(self, device_id=None, uris=None):
            tocadas["device_id"] = device_id
            tocadas["uris"] = list(uris or [])

    ns.update({
        "_zf_spotify_cliente": lambda: FakeSp(),
        "_zf_spotify_normalizar": lambda n: (n or "").lower().strip(),
        "_zf_spotify_dispositivo": lambda sp: "tv",
        "_zf_spotify_tentar": lambda fn, *a, **k: fn(*a, **k),
        "_zf_spotify_sem_escopo": lambda e: False,
        "_zf_spotify_erro": lambda e: "erro %s" % e,
        "_ZF_SPOTIFY_SEM_CREDENCIAL": "sem credencial",
        "_ZF_SPOTIFY_SEM_ESCOPO_PRIVADO": "sem escopo",
        "_zf_spotify_dividir_titulo_artista": lambda t: (t, None),
        "_zf_spotify_escolher_faixa": lambda termo, itens: (itens[0], itens[:3]),
        "_zf_spotify_pergunta_faixa": lambda termo, top: "qual?",
    })
    exec(bloco, ns)
    return ns, tocadas


def test_fila_pedido_depois_curtidas_tres_exemplos():
    bot, tocadas = _bot_fake()
    # cinco melhores -> 5 top + curtidas na mesma fila
    r = bot["_zf_spotify_plano_curtidas"](json.dumps(
        {"tipo": "melhores", "termo": "roberto carlos", "quantidade": 5}))
    assert r.startswith("🎵") and "depois volto pras tuas musicas curtidas" in r
    assert tocadas["uris"][:5] == ["spotify:track:top%d" % i
                                    for i in range(5)]
    assert tocadas["uris"][5:] == ["spotify:track:curtida%d" % i
                                    for i in range(3)]
    # artista -> top e depois curtidas
    r = bot["_zf_spotify_plano_curtidas"](json.dumps(
        {"tipo": "artista", "termo": "raca negra", "quantidade": 5}))
    assert r.startswith("🎵") and tocadas["uris"][-1].endswith("curtida2")
    # faixa especifica -> 1 + curtidas
    r = bot["_zf_spotify_plano_curtidas"](json.dumps(
        {"tipo": "faixa", "termo": "tal eduardo costa", "quantidade": 1}))
    assert r.startswith("🎵") and "Tal" in r
    assert tocadas["uris"][0] == "spotify:track:faixa1"
    assert tocadas["uris"][1:] == ["spotify:track:curtida%d" % i
                                    for i in range(3)]
    # buscar nao toca
    tocadas.clear()
    r = bot["_zf_spotify_buscar"]("tal eduardo costa")
    assert "Achei no Spotify" in r and "uris" not in tocadas


def test_voz_chunk_abort_luciana_status():
    assert "var txtAparelho=String(atual.text||'');" in JS
    assert "u&&u.text||atual.text" not in JS
    assert "tts_abort_retry" in JS
    assert "function vigente(t)" in JS
    # Luciana nunca entra como masculina
    assert "masc=_vs[0]" not in JS
    assert "a voz masculina '+masc.name" not in JS
    assert "sem voz masculina pt" in JS
    # destrave nao interrompe fala; status sem tecnico cru
    assert "if(typeof tocandoTts!=='undefined'&&tocandoTts)return;" in JS
    assert "status('voz indisponível agora — resposta no texto')" in JS
    # plano confirma falando
    assert "if(r&&r.falar)" in JS and "vigiaGlobalTxt=resp" in JS
    assert "VERSAO_FIX='115'" in LOADER
