"""Nano Banana (gemini-2.5-flash-image) — geracao e edicao de imagem, free tier.

Um so lugar para a chamada de imagem do Gemini, usado pelo bot
(Telegram) e pelo app (chat): mesma chave (GEMINI_API_KEY, ja
existente), mesmo modelo, mesmo tratamento de erro. Stdlib-only
(urllib); `post` injetavel para testes (assinatura requests.post).

Sem video: o Veo nao tem faixa gratuita na API (pago por segundo) —
fora do escopo por decisao do Danilo (2026-12-10). Video continua
com o que ja existe (Wan gratuito no app / ponte de midia da Muse).

Limite do free tier: 429 (ou 403 de cota) volta marcado
(MARCADOR_LIMITE) e com `limite=True`, para o chamador responder com
honestidade ("limite diario estourou") em vez de um erro generico.
Nunca levanta: todo retorno e {"ok", "midia", "erro", "limite",
"fonte"}.
"""

import base64 as _b64
import json as _json
import urllib.error as _uerr
import urllib.request as _ureq

MODELO_PADRAO = "gemini-2.5-flash-image"
URL_MODELO = ("https://generativelanguage.googleapis.com/v1beta/models/"
              "%s:generateContent")
MARCADOR_LIMITE = "LIMITE_DIARIO_GEMINI"
TEXTO_LIMITE = ("O limite diário do Gemini gratuito estourou — "
                "tenta mais tarde ou amanhã.")


def mime_da_imagem(b):
    """image/png | image/webp | image/jpeg pelo cabecalho. Nunca levanta."""
    if not b:
        return "image/jpeg"
    if b[:4] == b"\x89PNG":
        return "image/png"
    if len(b) > 11 and b[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def tem_limite(erro):
    """True quando o erro carrega o marcador de limite do free tier."""
    return bool(erro) and MARCADOR_LIMITE in str(erro)


def _eh_limite(status, texto):
    if status == 429:
        return True
    if status == 403 and texto:
        t = texto.lower()
        return ("quota" in t or "resource_exhausted" in t
                or "resourceexhausted" in t)
    return False


class _Resposta(object):
    """Adaptador minimo requests.Response (status_code/text/json)."""

    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return _json.loads(self.text or "{}")


def _post_urllib(url, headers=None, json=None, timeout=120):
    """POST stdlib com a mesma assinatura de requests.post."""
    req = _ureq.Request(url, data=_json.dumps(json or {}).encode("utf-8"),
                        headers=headers or {}, method="POST")
    try:
        with _ureq.urlopen(req, timeout=timeout) as r:
            return _Resposta(r.status, r.read().decode("utf-8", "replace"))
    except _uerr.HTTPError as e:
        return _Resposta(e.code, e.read().decode("utf-8", "replace"))


def _normalizar_parts(parts):
    """A API REST espera `inlineData` (camelCase); o codigo antigo
    mandava `inline_data` (snake_case do SDK Python). Normaliza na
    ida; na volta aceitamos os dois."""
    out = []
    for p in (parts or []):
        if isinstance(p, dict) and "inline_data" in p and "inlineData" not in p:
            p = dict(p)
            p["inlineData"] = p.pop("inline_data")
        out.append(p)
    return out


def chamar_imagem(chave, parts, modelo=None, post=None, timeout=120):
    """Chama o Nano Banana. Devolve {"ok", "midia", "erro", "limite",
    "fonte"}. Nunca levanta."""
    chave = (chave or "").strip()
    if not chave:
        return {"ok": False, "midia": None, "erro": "sem GEMINI_API_KEY",
                "limite": False, "fonte": "gemini"}
    modelo = (modelo or "").strip() or MODELO_PADRAO
    url = URL_MODELO % modelo
    corpo = {"contents": [{"parts": _normalizar_parts(parts)}],
             "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
    post = post or _post_urllib
    try:
        r = post(url, headers={"Content-Type": "application/json",
                               "x-goog-api-key": chave},
                 json=corpo, timeout=timeout)
    except Exception as e:
        return {"ok": False, "midia": None,
                "erro": "gemini: %s" % str(e)[:120],
                "limite": False, "fonte": "gemini"}
    status = getattr(r, "status_code", 0)
    texto = getattr(r, "text", "") or ""
    if status != 200:
        limite = _eh_limite(status, texto)
        erro = "gemini (%s) %s" % (status, texto[:80])
        if limite:
            erro = "%s: %s" % (MARCADOR_LIMITE, erro)
        return {"ok": False, "midia": None, "erro": erro,
                "limite": limite, "fonte": "gemini"}
    try:
        dados = r.json()
    except Exception:
        return {"ok": False, "midia": None,
                "erro": "gemini: resposta sem JSON",
                "limite": False, "fonte": "gemini"}
    for part in ((dados.get("candidates") or [{}])[0]
                 .get("content", {}).get("parts", [])):
        d = part.get("inlineData") or part.get("inline_data")
        if d and d.get("data"):
            try:
                return {"ok": True, "midia": _b64.b64decode(d["data"]),
                        "erro": "", "limite": False, "fonte": "gemini"}
            except Exception as e:
                return {"ok": False, "midia": None,
                        "erro": "gemini: imagem invalida (%s)" % str(e)[:80],
                        "limite": False, "fonte": "gemini"}
    return {"ok": False, "midia": None,
            "erro": "Gemini nao devolveu imagem",
            "limite": False, "fonte": "gemini"}


def gerar_imagem(chave, prompt, modelo=None, post=None, timeout=120):
    """Gera uma imagem do texto. Mesmo retorno de chamar_imagem."""
    return chamar_imagem(chave, [{"text": prompt or ""}], modelo, post,
                         timeout)


def editar_foto(chave, foto_bytes, prompt, modelo=None, post=None,
                timeout=180):
    """Edita a FOTO ORIGINAL com a instrucao. Mesmo retorno."""
    if not foto_bytes:
        return {"ok": False, "midia": None, "erro": "sem foto",
                "limite": False, "fonte": "gemini"}
    parts = [{"text": prompt or ""},
             {"inlineData": {"mime_type": mime_da_imagem(foto_bytes),
                             "data": _b64.b64encode(foto_bytes).decode()}}]
    return chamar_imagem(chave, parts, modelo, post, timeout)


# ===========================================================================
# Testes embutidos (rodam sem chave e sem rede — `post` falso).
# ===========================================================================
import unittest as _unittest


class _FakeResp(object):
    def __init__(self, status, payload):
        self.status_code = status
        self.text = payload if isinstance(payload, str) else _json.dumps(payload)

    def json(self):
        return _json.loads(self.text or "{}")


def _fake_ok(data_b64):
    def _post(url, headers=None, json=None, timeout=120):
        return _FakeResp(200, {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": data_b64}}]}}]})
    return _post


class _Testes(_unittest.TestCase):
    def test_gerar_ok(self):
        r = gerar_imagem("k", "um dragao", post=_fake_ok("aGVsbG8="))
        self.assertTrue(r["ok"])
        self.assertEqual(r["midia"], b"hello")
        self.assertFalse(r["limite"])

    def test_editar_manda_inline_data_camelcase(self):
        visto = {}

        def _post(url, headers=None, json=None, timeout=120):
            visto["json"] = json
            return _fake_ok("aGVsbG8=")(url, headers, json, timeout)

        foto = b"\x89PNGxxxx"
        r = editar_foto("k", foto, "troca o fundo", post=_post)
        self.assertTrue(r["ok"])
        parts = visto["json"]["contents"][0]["parts"]
        self.assertEqual(parts[0], {"text": "troca o fundo"})
        self.assertIn("inlineData", parts[1])
        self.assertNotIn("inline_data", parts[1])
        self.assertEqual(parts[1]["inlineData"]["mime_type"], "image/png")

    def test_429_e_limite(self):
        def _post(url, headers=None, json=None, timeout=120):
            return _FakeResp(429, "quota exceeded")
        r = gerar_imagem("k", "x", post=_post)
        self.assertFalse(r["ok"])
        self.assertTrue(r["limite"])
        self.assertTrue(tem_limite(r["erro"]))

    def test_403_quota_e_limite_400_nao(self):
        def _p403(url, headers=None, json=None, timeout=120):
            return _FakeResp(403, "RESOURCE_EXHAUSTED quota")
        self.assertTrue(gerar_imagem("k", "x", post=_p403)["limite"])

        def _p400(url, headers=None, json=None, timeout=120):
            return _FakeResp(400, "invalid argument")
        r = gerar_imagem("k", "x", post=_p400)
        self.assertFalse(r["limite"])
        self.assertFalse(tem_limite(r["erro"]))

    def test_sem_imagem_e_sem_chave(self):
        def _post(url, headers=None, json=None, timeout=120):
            return _FakeResp(200, {"candidates": [{"content": {"parts": [
                {"text": "so texto"}]}}]})
        r = gerar_imagem("k", "x", post=_post)
        self.assertFalse(r["ok"])
        self.assertIn("nao devolveu", r["erro"])
        self.assertFalse(gerar_imagem("", "x", post=_post)["ok"])

    def test_mime_sniff(self):
        self.assertEqual(mime_da_imagem(b"\x89PNGabc"), "image/png")
        self.assertEqual(mime_da_imagem(b"12345678WEBPxx"), "image/webp")
        self.assertEqual(mime_da_imagem(b"\xff\xd8\xff"), "image/jpeg")
        self.assertEqual(mime_da_imagem(b""), "image/jpeg")


if __name__ == "__main__":
    _unittest.main()
