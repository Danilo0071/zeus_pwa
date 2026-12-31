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
    assert p1["tipo"] == "artista" and p1["termo"] == "raca negra"
    assert p1["depois"]["tipo"] == "curtidas"
    p2 = z["_plano_spotify_composto"](
        "coloca Eduardo Costa música tal, entende e volta depois")
    assert p2["tipo"] == "faixa" and p2["termo"] == "tal eduardo costa"
    assert p2["depois"]["tipo"] == "curtidas"
    p3 = z["_plano_spotify_composto"](
        "coloca as cinco melhores do Roberto Carlos e depois volta "
        "pras músicas curtidas")
    assert p3["tipo"] == "melhores" and p3["quantidade"] == 5
    assert p3["depois"]["tipo"] == "curtidas"


def test_plano_nao_dispara_sem_volta():
    z = _servidor()
    assert z["_plano_spotify_composto"]("toca quadros no Spotify") is None
    assert z["_plano_spotify_composto"](
        "volta a musica anterior no Spotify") is None
    assert z["_plano_spotify_composto"](
        "toca minhas curtidas no Spotify") is None
    p = z["_plano_spotify_composto"](
        "coloca as cinco melhores do Roberto Carlos")
    assert p["tipo"] == "melhores" and p["depois"] is None  # nunca playlist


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


def test_caminho_cliente_servidor_bot_plano():
    """v116: frase como o cliente manda (com ' no Spotify' no fim)
    -> executar_comando do servidor -> _tg_spotify_comando do bot
    (injetado em iniciar). Antes caia na ajuda generica porque o
    despachante do bot nao conhecia plano_curtidas/buscar."""
    bot_src = (RAIZ / "bot_telegram_loop.py").read_text() \
        if (RAIZ / "bot_telegram_loop.py").exists() else None
    if bot_src is None:
        import pathlib as _pl
        bot_src = _pl.Path(__file__).resolve().parents[1].joinpath(
            "bot_telegram_loop.py").read_text()
    assert 'iniciar(_tg_spotify_comando)' in bot_src
    tocadas = {}

    class FakeSp:
        def search(self, q, limit=5, type="track"):
            if type == "artist":
                return {"artists": {"items": [
                    {"id": q.replace(" ", "-"), "name": q.title()}]}}
            return {"tracks": {"items": [
                {"uri": "spotify:track:faixa1", "name": "Tal",
                 "artists": [{"name": "Eduardo Costa"}]}]}}

        def artist_top_tracks(self, aid, country="BR"):
            return {"tracks": [
                {"uri": "spotify:track:%s-top%d" % (aid, i),
                 "name": "Top %d" % i,
                 "artists": [{"name": aid}]} for i in range(10)]}

        def current_user_saved_tracks(self, limit=50, offset=0):
            return {"items": [
                {"track": {"uri": "spotify:track:curtida%d" % i}}
                for i in range(3)], "next": None}

        def devices(self):
            return {"devices": [{"id": "tv", "is_active": True}]}

        def start_playback(self, device_id=None, uris=None):
            tocadas["uris"] = list(uris or [])

    ns = {
        "_tg_spotify_cliente": lambda: FakeSp(),
        "_tg_spotify_normalizar": lambda n: (n or "").lower().strip(),
        "_tg_spotify_dispositivo": lambda sp: "tv",
        "_tg_spotify_log_erro": lambda etapa, e: None,
        "_tg_spotify_tentar": lambda fn, *a, **k: fn(
            *a, **{kk: vv for kk, vv in k.items() if kk != "etapa"}),
        "_tg_spotify_sem_escopo": lambda e: False,
        "_tg_spotify_erro": lambda e: "erro %s" % e,
        "_TG_SPOTIFY_SEM_CREDENCIAL": "sem credencial",
        "_TG_SPOTIFY_SEM_ESCOPO_PRIVADO": "sem escopo",
        "_tg_spotify_dividir_titulo_artista": lambda t: (t, None),
        "_tg_spotify_escolher_faixa": lambda termo, itens: (itens[0], itens[:3]),
        "_tg_spotify_pergunta_faixa": lambda termo, top: "qual?",
        "re": __import__("re"),
    }
    bloco = _extrair(bot_src, "def _tg_spotify_curtidas_uris",
                     "# -- Pedido duplo de Spotify")
    exec(bloco, ns)
    despachante = ns["_tg_spotify_comando"]
    # servidor: executar_comando inteiro com o despachante do bot
    z = _servidor()
    ns_srv = dict(z)
    bloco_srv = _extrair(SERV, "def executar_comando",
                         "# v64: DonatoNeural")
    ns_srv.update({"json": json, "datetime": __import__("datetime").datetime,
                   "_identidade_acao": lambda t: None,
                   "_ambiguidade_acao": lambda t: None,
                   "github_acao": lambda t: None,
                   "google_acao": lambda t: None,
                   "tiktok_acao": lambda t: None,
                   "discord_acao": lambda t: None,
                   "slack_enviar": lambda t: None,
                   "status_conectores": lambda: []})
    exec(bloco_srv, ns_srv)
    frase_cliente = ("coloca as cinco melhores do Roberto Carlos e "
                     "depois volta pras músicas curtidas no Spotify")
    r = ns_srv["executar_comando"](frase_cliente, despachante,
                                   _so_spotify=True)
    assert r["acao"] == "spotify_plano_curtidas", r
    assert "Não entendi" not in r["resposta"], r
    assert r["resposta"].startswith("🎵"), r
    assert tocadas["uris"][:5] == [
        "spotify:track:roberto-carlos-top%d" % i for i in range(5)]
    assert tocadas["uris"][5:] == ["spotify:track:curtida%d" % i
                                    for i in range(3)]
    # Danilo 21:55: N melhores X depois Y artista (nunca playlist)
    r3 = ns_srv["executar_comando"](
        "coloca as três melhores do Alan e Aladim e depois toca "
        "Barreirito no Spotify", despachante, _so_spotify=True)
    assert r3["acao"] == "spotify_plano_curtidas", r3
    assert r3["plano"]["quantidade"] == 3, r3
    assert r3["plano"]["depois"] == {"tipo": "artista",
                                     "termo": "barreirito",
                                     "quantidade": 5}, r3
    assert "3 melhores de Alan E Aladim" in r3["resposta"], r3
    assert "depois toco Barreirito" in r3["resposta"], r3
    assert tocadas["uris"][:3] == [
        "spotify:track:alan-e-aladim-top%d" % i for i in range(3)]
    assert tocadas["uris"][3:8] == [
        "spotify:track:barreirito-top%d" % i for i in range(5)]
    assert not any("gusttavo" in u or "curtida" in u
                   for u in tocadas["uris"])
    # buscar tambem chega no bot sem tocar
    tocadas.clear()
    r2 = despachante("buscar", "tal eduardo costa")
    assert "Achei no Spotify" in r2 and "uris" not in tocadas


def test_alan_aladim_tres_melhores_volta_curtidas():
    # Danilo 21:44: cauda "depois coloca as musicas curtidas de novo"
    # e transcricao "Alan geladinho" = Alan e Aladim.
    z = _servidor()
    esperado = {"tipo": "melhores", "termo": "alan e aladim",
                "quantidade": 3,
                "depois": {"tipo": "curtidas", "termo": "curtidas",
                           "quantidade": 20}}
    assert z["_plano_spotify_composto"](
        "coloca as três melhores do Alan e Aladim depois coloca "
        "as músicas curtidas de novo") == esperado
    assert z["_plano_spotify_composto"](
        "coloca as três melhores do Alan geladinho depois coloca "
        "as músicas curtidas de novo no Spotify") == esperado


def test_plano_sobrevive_falha_transitoria_com_log():
    # v117: top_tracks/curtidas/start_playback falhando transitorio
    # nao mascara tudo em "instavel": reserva de busca, pedido toca
    # na escada curta, log com etapa+status exato, sem segredo.
    bot_src = (RAIZ / "bot_telegram_loop.py").read_text()
    logs = []

    class ErroSpot(Exception):
        http_status = 502
        code = -1

    tocadas = {}
    tentativas = {"play": 0}

    class FakeSp:
        def search(self, q, limit=5, type="track"):
            if type == "artist":
                return {"artists": {"items": [
                    {"id": "art1", "name": "Alan e Aladim"}]}}
            return {"tracks": {"items": [
                {"uri": "spotify:track:top%d" % i, "name": "Top %d" % i,
                 "artists": [{"name": "Alan e Aladim"}]}
                for i in range(6)]}}

        def artist_top_tracks(self, aid, country="BR"):
            raise ErroSpot("http status: 502 bad gateway")

        def current_user_saved_tracks(self, limit=50, offset=0):
            raise ErroSpot("http status: 502 bad gateway")

        def devices(self):
            return {"devices": [{"id": "tv", "is_active": True,
                                 "name": "TV", "type": "TV"}]}

        def start_playback(self, device_id=None, uris=None):
            tentativas["play"] += 1
            if tentativas["play"] == 1:
                raise ErroSpot("http status: 502 bad gateway")
            tocadas["uris"] = list(uris or [])
            tocadas["device"] = device_id

    ns = {
        "_tg_spotify_cliente": lambda: FakeSp(),
        "_tg_spotify_normalizar": lambda n: (n or "").lower().strip(),
        "_tg_spotify_log_erro": lambda etapa, e: logs.append(
            (etapa, getattr(e, "http_status", None))),
        "_tg_spotify_tentar": lambda fn, *a, **k: fn(
            *a, **{kk: vv for kk, vv in k.items() if kk != "etapa"}),
        "_tg_spotify_sem_escopo": lambda e: False,
        "_tg_spotify_erro": lambda e: "erro %s" % e,
        "_TG_SPOTIFY_SEM_CREDENCIAL": "sem credencial",
        "_TG_SPOTIFY_SEM_ESCOPO_PRIVADO": "sem escopo",
        "_tg_spotify_dividir_titulo_artista": lambda t: (t, None),
        "_tg_spotify_escolher_faixa": lambda termo, itens: (
            itens[0], itens[:3]),
        "_tg_spotify_pergunta_faixa": lambda termo, top: "qual?",
        "log": lambda m: logs.append(("log", m)),
        "re": __import__("re"),
    }
    bloco = _extrair(bot_src, "def _tg_spotify_log_erro",
                     "def _tg_spotify_sem_escopo")
    exec(bloco, ns)
    bloco = _extrair(bot_src, "def _tg_spotify_curtidas_uris",
                     "# -- Pedido duplo de Spotify")
    exec(bloco, ns)
    r = ns["_tg_spotify_comando"](
        "plano_curtidas",
        json.dumps({"tipo": "melhores", "termo": "alan e aladim",
                    "quantidade": 3}))
    assert r.startswith("🎵"), r
    assert "3 melhores de Alan e Aladim" in r, r
    assert "nao programei" in r, r  # curtidas falharam: aviso honesto
    assert tocadas["uris"] == ["spotify:track:top%d" % i
                                for i in range(3)], tocadas
    assert tocadas["device"] == "tv"
    etapas = [str(v) for _, v in logs]
    assert any("top_tracks" in str(e) for e in etapas), logs
    assert any("curtidas" in str(e) for e in etapas), logs
    assert any("start_playback" in str(e) for e in etapas), logs
    assert all(v in (502, None) or isinstance(v, str)
               for _, v in logs), logs
    # timeout maior no cliente + fila limitada no play
    assert "requests_timeout=15" in bot_src
    assert "fila[:50]" not in bot_src
