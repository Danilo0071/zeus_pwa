"""zeus_ferramentas -- ferramentas do assistente Zeus.

Ferramentas que o assistente usa para buscar informacao fora da
conversa: paginas web, arquivos do GitHub, arquivos do B2 e paginas
.onion (via o modulo de dark web, reutilizado -- nunca reimplementado).

Regras (nao negociaveis):
- So stdlib + ``requests``. Nunca importa ``app.py`` nem Streamlit.
- Nenhuma chamada de rede sem timeout e sem limite de tamanho.
- Nenhum segredo e lido aqui: o token do GitHub chega por argumento
  (``token``) e o acesso ao B2 chega por callable injetado (``b2_get``).
  Nada de ler ``.streamlit/secrets.toml`` nem embutir credencial.
- Nenhuma funcao levanta excecao para o chamador: todo erro vira
  dict com ``"ok": False`` e mensagem amigavel em pt-BR.

Interface (usada pelo modulo orquestrador -- nao mudar nomes nem
assinaturas):
- buscar_pagina(url, timeout=20, max_bytes=200000)
- ler_arquivo_github(owner, repo, caminho, token=None, branch="main")
- ler_b2(chave, b2_get=None)
- abrir_onion(destino)
- status_gmail() / status_calendario()
- executar_ferramenta(nome, **kwargs)
"""

from __future__ import annotations

import base64
import json
import re
import urllib.parse
from html.parser import HTMLParser

import requests

__all__ = [
    "buscar_pagina",
    "ler_arquivo_github",
    "ler_b2",
    "abrir_onion",
    "status_gmail",
    "status_calendario",
    "executar_ferramenta",
]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
_MAX_REDIRECTS = 3
_STATUS_REDIRECT = (301, 302, 303, 307, 308)
_TAGS_BLOCO = ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
               "section", "article", "blockquote", "pre")


# ---------------------------------------------------------------------------
# Extracao de texto de HTML (stdlib: html.parser, sem libs externas)
# ---------------------------------------------------------------------------

class _ExtratorTexto(HTMLParser):
    """Extrai titulo + texto legivel de um HTML, ignorando script/style."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo = ""
        self._no_titulo = False
        self._ignorar = False
        self._partes = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._ignorar = True
        elif tag == "title":
            self._no_titulo = True
        elif tag == "br":
            self._partes.append("\n")
        elif tag in _TAGS_BLOCO:
            self._partes.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._ignorar = False
        elif tag == "title":
            self._no_titulo = False

    def handle_data(self, data):
        if self._ignorar:
            return
        if self._no_titulo:
            self.titulo += data
        else:
            self._partes.append(data)

    def texto(self):
        bruto = "".join(self._partes)
        linhas = [re.sub(r"[ \t]+", " ", ln).strip()
                   for ln in bruto.splitlines()]
        return "\n".join(ln for ln in linhas if ln)


def _decodificar_corpo(corpo, content_type=""):
    """Decodifica bytes de HTTP para str (charset do header ou UTF-8)."""
    charset = "utf-8"
    m = re.search(r"charset=([A-Za-z0-9._-]+)", content_type or "")
    if m:
        charset = m.group(1)
    try:
        return corpo.decode(charset, errors="replace")
    except (LookupError, UnicodeDecodeError):
        return corpo.decode("utf-8", errors="replace")


def _ler_corpo_limitado(resp, max_bytes):
    """Le o corpo da resposta ate max_bytes (nao baixa o resto)."""
    partes = []
    total = 0
    try:
        for chunk in resp.iter_content(chunk_size=8192):
            if not chunk:
                continue
            if total + len(chunk) > max_bytes:
                partes.append(chunk[: max_bytes - total])
                total = max_bytes
                break
            partes.append(chunk)
            total += len(chunk)
    except AttributeError:
        # Resposta sem iter_content (ex.: mock simples): usa .content.
        return resp.content[:max_bytes]
    return b"".join(partes)


# ---------------------------------------------------------------------------
# buscar_pagina
# ---------------------------------------------------------------------------

def buscar_pagina(url, timeout=20, max_bytes=200000):
    """Baixa uma pagina web e devolve titulo + texto legivel.

    GET com User-Agent de navegador, ate 3 redirects, timeout e
    limite de tamanho (o download para em ``max_bytes`` e o texto
    extraido tambem e cortado em ``max_bytes`` caracteres).

    Retorna {"ok", "url", "titulo", "texto", "erro"}.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "url": "", "titulo": "",
                "texto": "", "erro": "Informe o endereço da página."}
    if "://" not in url:
        url = "https://" + url
    esquema = urllib.parse.urlparse(url).scheme.lower()
    if esquema not in ("http", "https"):
        return {"ok": False, "url": url, "titulo": "",
                "texto": "", "erro": "Só abro endereços http:// ou https://."}

    url_atual = url
    redirecionamentos = 0
    try:
        while True:
            resp = requests.get(
                url_atual,
                headers={"User-Agent": _USER_AGENT},
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            try:
                if resp.status_code in _STATUS_REDIRECT:
                    destino = (resp.headers or {}).get("Location")
                    if not destino:
                        return {"ok": False, "url": url_atual, "titulo": "",
                                "texto": "",
                                "erro": "A página respondeu um redirecionamento sem destino."}
                    if redirecionamentos >= _MAX_REDIRECTS:
                        return {"ok": False, "url": url_atual, "titulo": "",
                                "texto": "",
                                "erro": "A página redirecionou muitas vezes (mais de %d) — desisti." % _MAX_REDIRECTS}
                    redirecionamentos += 1
                    url_atual = urllib.parse.urljoin(url_atual, destino)
                    continue
                if resp.status_code >= 400:
                    return {"ok": False, "url": url_atual, "titulo": "",
                            "texto": "",
                            "erro": "A página respondeu com erro HTTP %s — ela pode estar fora do ar." % resp.status_code}
                corpo = _ler_corpo_limitado(resp, max_bytes)
                html = _decodificar_corpo(
                    corpo, (resp.headers or {}).get("Content-Type", ""))
                extrator = _ExtratorTexto()
                extrator.feed(html)
                return {
                    "ok": True,
                    "url": url_atual,
                    "titulo": extrator.titulo.strip(),
                    "texto": extrator.texto()[:max_bytes],
                    "erro": None,
                }
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
    except requests.exceptions.Timeout:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "A página demorou demais para responder (limite de %s segundos). Tente de novo mais tarde." % timeout}
    except requests.exceptions.ConnectionError:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui conectar a %s — o site pode estar fora do ar ou o endereço errado." % url_atual}
    except requests.exceptions.RequestException as exc:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui abrir a página: %s" % str(exc)[:200]}
    except Exception as exc:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui ler a página (%s)." % str(exc)[:200]}


# ---------------------------------------------------------------------------
# ler_arquivo_github
# ---------------------------------------------------------------------------

def ler_arquivo_github(owner, repo, caminho, token=None, branch="main"):
    """Le um arquivo do GitHub (Contents API) e decodifica o base64.

    Mesmo padrao de ``agentes/agente_github.py``: GET
    /repos/{owner}/{repo}/contents/{caminho}?ref={branch}, header
    ``Accept: application/vnd.github+json`` e ``Authorization: Bearer``
    so quando ha token. Sem token, so arquivos publicos funcionam.

    Retorna {"ok", "conteudo", "erro"}. O token nunca aparece em erro.
    """
    caminho = (caminho or "").strip().lstrip("/")
    if not owner or not repo or not caminho:
        return {"ok": False, "conteudo": "",
                "erro": "Informe o dono, o repositório e o caminho do arquivo."}
    url = "https://api.github.com/repos/%s/%s/contents/%s" % (
        urllib.parse.quote(str(owner), safe=""),
        urllib.parse.quote(str(repo), safe=""),
        urllib.parse.quote(caminho, safe="/"),
    )
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer %s" % token
    try:
        resp = requests.get(url, headers=headers,
                            params={"ref": branch}, timeout=(10, 30))
    except requests.exceptions.Timeout:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub demorou demais para responder. Tente de novo mais tarde."}
    except requests.exceptions.RequestException:
        return {"ok": False, "conteudo": "",
                "erro": "Não consegui conectar ao GitHub."}
    if resp.status_code == 404:
        return {"ok": False, "conteudo": "",
                "erro": "Arquivo não encontrado no GitHub: %s/%s:%s (branch %s)." % (owner, repo, caminho, branch)}
    if resp.status_code == 403:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub negou o acesso (sem permissão ou limite de requisições atingido)."}
    if resp.status_code != 200:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub respondeu com erro HTTP %s." % resp.status_code}
    try:
        dados = resp.json()
    except (ValueError, json.JSONDecodeError):
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub devolveu uma resposta que não consegui entender."}
    if not isinstance(dados, dict) or "content" not in dados:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub não devolveu o conteúdo do arquivo (pode ser um diretório)."}
    try:
        conteudo = base64.b64decode(dados["content"]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "conteudo": "",
                "erro": "Não consegui decodificar o conteúdo do arquivo (base64/utf-8)."}
    return {"ok": True, "conteudo": conteudo, "erro": None}


# ---------------------------------------------------------------------------
# ler_b2
# ---------------------------------------------------------------------------

def ler_b2(chave, b2_get=None):
    """Le um arquivo do Backblaze B2 atraves do callable injetado.

    ``b2_get(chave)`` deve devolver os bytes (ou str) do arquivo, ou
    None quando a chave nao existe. O callable e montado pelo
    orquestrador a partir do cliente B2 (mesmo padrao de acesso de
    ``agentes/rotina_diaria.py``); este modulo nunca cria cliente B2
    nem le credencial.

    Retorna {"ok", "conteudo", "erro"}.
    """
    if b2_get is None:
        return {"ok": False, "erro": "B2 não configurado"}
    chave = (chave or "").strip()
    if not chave:
        return {"ok": False, "erro": "Informe a chave do arquivo no B2."}
    try:
        dados = b2_get(chave)
    except Exception as exc:
        return {"ok": False,
                "erro": "Não consegui ler do B2: %s" % str(exc)[:200]}
    if dados is None:
        return {"ok": False,
                "erro": "Chave não encontrada no B2: %s" % chave}
    if isinstance(dados, bytes):
        try:
            conteudo = dados.decode("utf-8")
        except UnicodeDecodeError:
            return {"ok": False,
                    "erro": "O conteúdo do B2 não é texto UTF-8."}
    else:
        conteudo = str(dados)
    return {"ok": True, "conteudo": conteudo, "erro": None}


# ---------------------------------------------------------------------------
# abrir_onion (wrapper fino sobre zeus_darkweb.abrir_pagina)
# ---------------------------------------------------------------------------

def _importar_abrir_pagina():
    """Importa ``abrir_pagina`` de ``agentes.zeus_darkweb``.

    Levanta ImportError quando o modulo nao esta disponivel. Funcao
    separada para os testes poderem simular a falta do modulo.
    """
    try:
        from agentes.zeus_darkweb import abrir_pagina as _fn
        return _fn
    except ImportError:
        pass
    from zeus_darkweb import abrir_pagina as _fn
    return _fn


def abrir_onion(destino):
    """Abre uma pagina .onion e traz o texto dela.

    Wrapper fino sobre ``zeus_darkweb.abrir_pagina``: repassa o
    retorno dela sem mudar nada -- o filtro de conteudo ilegal e o
    banimento de compra continuam sendo os dela. Nunca levanta erro.
    """
    try:
        _fn = _importar_abrir_pagina()
    except ImportError:
        return {"ok": False, "erro": "módulo dark web indisponível"}
    except Exception as exc:
        return {"ok": False,
                "erro": "módulo dark web indisponível (%s)" % str(exc)[:100]}
    try:
        return _fn(destino)
    except Exception as exc:
        return {"ok": False,
                "erro": "Não consegui abrir a página .onion: %s" % str(exc)[:200]}


# ---------------------------------------------------------------------------
# Gmail / Calendario (ainda nao ligados -- so status)
# ---------------------------------------------------------------------------

def status_gmail():
    """Status da integracao com o Gmail (ainda nao ligada)."""
    return {
        "conectado": False,
        "mensagem": (
            "O Gmail ainda não está ligado ao Zeus. Para ligar, é preciso "
            "conectar a conta Google do Danilo com OAuth (login no Google, "
            "sem salvar senha no código) e autorizar a leitura de e-mails. "
            "Próximo passo: criar as credenciais OAuth no Google Cloud e "
            "fazer o primeiro login para gerar o token de acesso."
        ),
    }


def status_calendario():
    """Status da integracao com o Google Agenda (ainda nao ligada)."""
    return {
        "conectado": False,
        "mensagem": (
            "A agenda ainda não está ligada ao Zeus. Para ligar, é preciso "
            "conectar a conta Google do Danilo com OAuth (login no Google, "
            "sem salvar senha no código) e autorizar a leitura da agenda. "
            "Próximo passo: criar as credenciais OAuth no Google Cloud e "
            "fazer o primeiro login para gerar o token de acesso."
        ),
    }


# ---------------------------------------------------------------------------
# Despachante
# ---------------------------------------------------------------------------

_FERRAMENTAS = {
    "buscar_pagina": buscar_pagina,
    "ler_github": ler_arquivo_github,
    "ler_b2": ler_b2,
    "abrir_onion": abrir_onion,
    "gmail": lambda **_kw: status_gmail(),
    "calendario": lambda **_kw: status_calendario(),
}


def executar_ferramenta(nome, **kwargs):
    """Despacha uma ferramenta pelo nome.

    Nomes: "buscar_pagina", "ler_github", "ler_b2", "abrir_onion",
    "gmail", "calendario". Nome desconhecido devolve erro. Nunca
    levanta excecao.
    """
    fn = _FERRAMENTAS.get(nome)
    if fn is None:
        return {"ok": False, "erro": "ferramenta desconhecida: %s" % nome}
    try:
        return fn(**kwargs)
    except TypeError as exc:
        return {"ok": False,
                "erro": "Parâmetros inválidos para a ferramenta %s: %s" % (nome, exc)}
    except Exception as exc:
        return {"ok": False,
                "erro": "A ferramenta %s falhou: %s" % (nome, str(exc)[:200])}


# ---------------------------------------------------------------------------
# Testes (python3 zeus_ferramentas.py) -- tudo mockado, sem rede real
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    class _RespostaFalsa:
        def __init__(self, status=200, corpo=b"", headers=None, url=""):
            self.status_code = status
            self._corpo = corpo if isinstance(corpo, bytes) else corpo.encode("utf-8")
            self.headers = headers or {}
            self.url = url

        def iter_content(self, chunk_size=8192):
            for i in range(0, len(self._corpo), chunk_size):
                yield self._corpo[i:i + chunk_size]

        @property
        def content(self):
            return self._corpo

        def json(self):
            return json.loads(self._corpo.decode("utf-8"))

        def close(self):
            pass

    def _trocar_requests_get(nova):
        """Troca requests.get e devolve funcao que restaura a original."""
        original = requests.get
        requests.get = nova
        return lambda: setattr(requests, "get", original)

    _HTML = (
        "<html><head><title>Teste Zeus</title>"
        "<style>.x { color: red; }</style></head>"
        "<body><h1>Olá</h1><p>mundo cruel</p>"
        "<script>alert(1)</script></body></html>"
    )

    def _t_buscar_pagina_ok():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, _HTML, url=url))
        try:
            r = buscar_pagina("https://exemplo.com/pagina")
        finally:
            restaurar()
        assert r["ok"], r
        assert r["titulo"] == "Teste Zeus", r
        assert "Olá" in r["texto"] and "mundo cruel" in r["texto"], r
        assert "alert" not in r["texto"] and "color" not in r["texto"], r
        return "título + texto, script/style ignorados"

    def _t_buscar_pagina_redirect_ok():
        chamadas = {"n": 0}

        def _fake(url, **kw):
            chamadas["n"] += 1
            if chamadas["n"] == 1:
                return _RespostaFalsa(301, b"",
                                      headers={"Location": "/final"}, url=url)
            return _RespostaFalsa(200, _HTML, url=url)

        restaurar = _trocar_requests_get(_fake)
        try:
            r = buscar_pagina("https://exemplo.com/antiga")
        finally:
            restaurar()
        assert r["ok"] and r["url"].endswith("/final"), r
        return "1 redirect seguido até 200"

    def _t_buscar_pagina_muitos_redirects():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(
                301, b"", headers={"Location": "/loop"}, url=url))
        try:
            r = buscar_pagina("https://exemplo.com/loop")
        finally:
            restaurar()
        assert not r["ok"] and "redirecion" in r["erro"], r
        return "mais de 3 redirects recusado"

    def _t_buscar_pagina_timeout():
        def _fake(url, **kw):
            raise requests.exceptions.ConnectTimeout("tempo esgotado")

        restaurar = _trocar_requests_get(_fake)
        try:
            r = buscar_pagina("https://exemplo.com/lenta", timeout=5)
        finally:
            restaurar()
        assert not r["ok"] and "demorou" in r["erro"], r
        return "timeout com erro amigável"

    def _t_buscar_pagina_http404():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(404, b"nao achado", url=url))
        try:
            r = buscar_pagina("https://exemplo.com/falta")
        finally:
            restaurar()
        assert not r["ok"] and "404" in r["erro"], r
        return "HTTP 404 com erro amigável"

    def _t_buscar_pagina_max_bytes():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(
                200, "<html><body><p>" + "x" * 500 + "</p></body></html>", url=url))
        try:
            r = buscar_pagina("https://exemplo.com/grande", max_bytes=50)
        finally:
            restaurar()
        assert r["ok"] and len(r["texto"]) <= 50, r
        return "texto cortado em max_bytes"

    def _t_ler_github_ok():
        corpo = json.dumps({
            "content": base64.b64encode("conteúdo do arquivo\n".encode("utf-8")).decode("ascii"),
            "encoding": "base64",
        }).encode("utf-8")
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, corpo, url=url))
        try:
            r = ler_arquivo_github("Danilo0071", "zeus_pwa", "README.md")
        finally:
            restaurar()
        assert r["ok"] and r["conteudo"] == "conteúdo do arquivo\n", r
        return "base64 decodificado"

    def _t_ler_github_404():
        corpo = json.dumps({"message": "Not Found"}).encode("utf-8")
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(404, corpo, url=url))
        try:
            r = ler_arquivo_github("Danilo0071", "zeus_pwa", "nao-existe.txt")
        finally:
            restaurar()
        assert not r["ok"] and "não encontrado" in r["erro"], r
        return "404 com erro amigável"

    def _t_ler_b2_sem_config():
        r = ler_b2("memoria/teste.json")
        assert not r["ok"] and r["erro"] == "B2 não configurado", r
        return "sem b2_get -> B2 não configurado"

    def _t_ler_b2_com_get():
        memoria = {"memoria/teste.json": b'{"fatos": ["zeus"]}'}

        def _b2_get(chave):
            return memoria.get(chave)

        r = ler_b2("memoria/teste.json", b2_get=_b2_get)
        assert r["ok"] and '"zeus"' in r["conteudo"], r
        r2 = ler_b2("memoria/teste.json", b2_get=lambda c: "texto direto")
        assert r2["ok"] and r2["conteudo"] == "texto direto", r2
        r3 = ler_b2("memoria/falta.json", b2_get=_b2_get)
        assert not r3["ok"] and "não encontrada" in r3["erro"], r3
        return "b2_get em memória (bytes/str) + chave inexistente"

    def _t_abrir_onion_import_falho():
        original = _importar_abrir_pagina
        globals()["_importar_abrir_pagina"] = lambda: (_ for _ in ()).throw(
            ImportError("sem modulo"))
        try:
            r = abrir_onion("http://exemploabc1234567.onion/")
        finally:
            globals()["_importar_abrir_pagina"] = original
        assert not r["ok"] and r["erro"] == "módulo dark web indisponível", r
        return "import falho -> erro amigável"

    def _t_abrir_onion_passthrough():
        esperado = {"ok": False, "recusado": True,
                    "erro": "Não posso exibir o conteúdo desta página porque anuncia comércio ilegal."}
        original = _importar_abrir_pagina
        globals()["_importar_abrir_pagina"] = lambda: (lambda d: esperado)
        try:
            r = abrir_onion("http://exemploabc1234567.onion/")
        finally:
            globals()["_importar_abrir_pagina"] = original
        assert r == esperado, r
        return "retorno da dark web repassado sem mudança"

    def _t_gmail_calendario():
        g = status_gmail()
        c = status_calendario()
        assert g["conectado"] is False and "OAuth" in g["mensagem"], g
        assert c["conectado"] is False and "OAuth" in c["mensagem"], c
        return "não conectado, explica como ligar"

    def _t_despachante_desconhecido():
        r = executar_ferramenta("nada_disso")
        assert not r["ok"] and r["erro"] == "ferramenta desconhecida: nada_disso", r
        return "nome desconhecido recusado"

    def _t_despachante_buscar_pagina():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, _HTML, url=url))
        try:
            r = executar_ferramenta("buscar_pagina", url="https://exemplo.com/x")
            g = executar_ferramenta("gmail")
        finally:
            restaurar()
        assert r["ok"] and r["titulo"] == "Teste Zeus", r
        assert g["conectado"] is False, g
        return "despacha buscar_pagina e gmail"

    _testes = [
        ("buscar_pagina com HTML mockado", _t_buscar_pagina_ok),
        ("buscar_pagina segue redirect", _t_buscar_pagina_redirect_ok),
        ("buscar_pagina muitos redirects", _t_buscar_pagina_muitos_redirects),
        ("buscar_pagina timeout/erro", _t_buscar_pagina_timeout),
        ("buscar_pagina HTTP 404", _t_buscar_pagina_http404),
        ("buscar_pagina corta em max_bytes", _t_buscar_pagina_max_bytes),
        ("ler_github com base64 mockado", _t_ler_github_ok),
        ("ler_github 404", _t_ler_github_404),
        ("ler_b2 sem b2_get", _t_ler_b2_sem_config),
        ("ler_b2 com b2_get em memória", _t_ler_b2_com_get),
        ("abrir_onion com import falho", _t_abrir_onion_import_falho),
        ("abrir_onion repassa retorno", _t_abrir_onion_passthrough),
        ("gmail/calendario não conectado", _t_gmail_calendario),
        ("despachante nome desconhecido", _t_despachante_desconhecido),
        ("despachante buscar_pagina + gmail", _t_despachante_buscar_pagina),
    ]
    _passaram = 0
    for _nome, _fn in _testes:
        try:
            _detalhe = _fn()
            print("PASS  %s — %s" % (_nome, _detalhe))
            _passaram += 1
        except AssertionError as _e:
            print("FAIL  %s — %s" % (_nome, _e))
        except Exception as _e:
            print("ERRO  %s — %s: %s" % (_nome, type(_e).__name__, _e))
    print("%d/%d testes OK" % (_passaram, len(_testes)))
    raise SystemExit(0 if _passaram == len(_testes) else 1)
