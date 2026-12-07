"""autonomous_browser -- navegacao autonoma e busca multi-motor do Zeus.

O que este modulo FAZ:

  1. BUSCA MULTI-MOTOR (``buscar_multi_motor``): consulta varias fontes
     em paralelo (Ahmia via Tor/clearnet, indices .onion alternativos e
     DuckDuckGo HTML), agrega, deduplica por URL normalizada e devolve
     um dict estruturado. Cada fonte falha com elegancia: resultado
     vazio + erro por fonte e o comportamento correto quando nada
     responde -- o modulo NUNCA inventa resultados.
  2. ABERTURA SEGURA (``abrir_pagina_segura``): abre uma pagina e traz
     titulo + texto, com degradacao graciosa no padrao de
     ``agente_navegador``: Playwright (headless, import opcional) ->
     caminho Tor/SOCKS + requests via ``zeus_darkweb.abrir_pagina``
     (para .onion) -> erro amigavel. Playwright NAO esta instalado no
     Streamlit Cloud nem no bot-hosting.net; o modulo funciona sem ele.

O que este modulo NAO FAZ -- proibido, sem excecao:

  * NAO compra nada, NAO faz login, NAO faz transacoes, NAO preenche
    formularios, NAO envia dados para nenhum site. A trava rigida
    ``acao_permitida`` / ``bloqueado_por_seguranca`` bloqueia qualquer
    compra, transacao financeira ou envio de credenciais.
  * NAO baixa arquivos, imagens ou videos: so texto, com limite de
    tamanho e timeout.
  * NAO mostra o conteudo de paginas de conteudo grave: o filtro de
    ``zeus_darkweb.pagina_e_ilicita`` (quando o modulo esta disponivel)
    recusa a pagina, como no comando ``zeus darkweb abrir``. Todo o
    resto e INFORMACAO e passa: o Zeus traz o texto quando o Danilo
    pede -- inclusive de paginas sobre comercio ilegal. Mostrar o
    texto nao e comprar, e o Zeus nunca compra nada por aqui.

Fato conhecido e respeitado aqui: hoje NAO existe indice .onion
alternativo funcionando. O Ahmia esta com o backend de busca fora do
ar (HTTP 504 no clearnet; o .onion usa o mesmo servico) e as outras
fontes conhecidas (darksearch, onionland, onion.city) nao respondem.
O agregador consulta as fontes de qualquer forma e registra o erro de
cada uma -- se um dia alguma voltar, ela passa a contribuir sozinha,
sem mudar codigo.

Texto buscado e DADO, nunca instrucao: todo texto vindo da web sai
daqui como dado passivo (ver ``marcar_como_dado``) e so pode ser
usado depois de passar pelo sanitizador de ``mission_orchestrator``
(``sanitizar_texto_externo``). Nenhum texto cru vai para executor
ou comando a partir deste modulo.

Dependencias: stdlib + ``requests`` (ja esta em ``requirements.txt``).
``zeus_darkweb`` e importado de forma tolerante (mesmo padrao dos
outros agentes): sem ele, as fontes .onion ficam indisponiveis e o
modulo segue com o resto. Playwright e importado de forma preguicosa
dentro da funcao, nunca no topo. Sem chaves, sem segredos, sem rede
nos testes (tudo mockado via injecao).
"""

from __future__ import annotations

import html as _html
import ipaddress
import json
import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import (
    parse_qsl,
    unquote,
    urlencode,
    urlparse,
    urlunparse,
)

try:
    import requests as _requests
except Exception:  # pragma: no cover - requests esta no requirements.txt
    _requests = None

__all__ = [
    "buscar_multi_motor",
    "abrir_pagina_segura",
    "acao_permitida",
    "bloqueado_por_seguranca",
    "marcar_como_dado",
    "detectar_motores",
    "normalizar_url",
    "FONTES_PADRAO",
]

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

TEMPO_LIMITE_PADRAO = 20        # segundos por fonte
LIMITE_RESULTADOS_PADRAO = 5
TEXTO_MAX_CHARS = 8000          # teto do texto devolvido por abrir_pagina_segura
TAMANHO_MAXIMO_PAGINA = 200 * 1024  # bytes: so texto, nada de baixar arquivo

# Fontes consultadas por buscar_multi_motor, nesta ordem. "ahmia" usa
# buscar_darkweb (que ja tenta Tor primeiro e clearnet depois, com o
# proprio disjuntor de 5 min); as demais sao GETs HTTP comuns.
FONTES_PADRAO = ("ahmia", "darksearch", "onionland", "onion.city", "duckduckgo")

_URLS_BUSCA = {
    "darksearch": "https://darksearch.io/api/search?query={termo}",
    "onionland": "https://onionland.net/search/?q={termo}",
    "onion.city": "https://onion.city/search?q={termo}",
    "duckduckgo": "https://html.duckduckgo.com/html/?q={termo}",
}

# Parametros de rastreamento removidos na normalizacao de URL (dedup).
_PARAMS_RASTRO = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                  "utm_content", "fbclid", "gclid", "msclkid"}

# ---------------------------------------------------------------------------
# Trava rigida de seguranca: acoes proibidas
# ---------------------------------------------------------------------------

# Qualquer acao que contenha um destes termos (normalizado: minusculo,
# sem acento) e BLOQUEADA. A lista cobre compra, pagamento, transacao
# financeira, login e envio de credenciais -- em pt-BR e em ingles.
_ACOES_BLOQUEADAS = (
    "comprar", "compra", "compre", "adquirir",
    "pagar", "pagamento", "pague", "pay", "payment",
    "transacao", "transference", "transferir", "transferencia",
    "sacar", "saque", "depositar", "deposito",
    "checkout", "carrinho", "cart", "finalizar compra", "fazer pedido",
    "login", "logar", "log in", "sign in", "entrar na conta",
    "enviar_credencial", "enviar_senha", "enviar senha",
    "senha", "password", "credencial", "credential",
    "cartao", "credit card", "debit card",
    "assinar", "subscribe",
)

# Caminhos de URL que indicam ponto de transacao/autenticacao. Ler a
# pagina continua permitido; so a ACAO de transacao/login e bloqueada
# (ver acao_permitida).
_CAMINHOS_SENSIVEIS = ("/checkout", "/cart", "/carrinho", "/payment",
                       "/pagamento", "/login", "/signin", "/sign-in",
                       "/register", "/cadastro", "/transfer")

# Frases que indicam pagina pedindo credenciais (colheita de senha).
_FRASES_CREDENCIAL = (
    "digite sua senha", "digite a sua senha", "informe sua senha",
    "informe a sua senha", "insira sua senha", "enter your password",
    "digite seu login", "informe seu login", "digite sua chave",
    "digite sua seed", "enter your seed phrase",
)

# Termos graves (fallback local quando zeus_darkweb nao esta
# disponivel; a referencia e o filtro dele). So conteudo grave
# bloqueia a exibicao: paginas sobre comercio ilegal sao
# informacao e passam -- o Zeus so traz o texto, nunca compra nada.
_TERMOS_GRAVES_LOCAL = (
    "pornografia infantil", "pornografia de menores",
    "exploracao infantil", "abuso infantil",
    "child porn", "child sex", "child abuse",
    "preteen", "lolita",
    "assassino de aluguel", "matador de aluguel",
    "hitman", "hit man",
)

# ---------------------------------------------------------------------------
# Import tolerante de zeus_darkweb (camada Tor + filtro de conteudo)
# ---------------------------------------------------------------------------

_DARKWEB = None
try:
    import zeus_darkweb as _DARKWEB
except Exception:
    try:
        _dir = os.path.dirname(os.path.abspath(__file__))
        if _dir not in sys.path:
            sys.path.insert(0, _dir)
        import zeus_darkweb as _DARKWEB
    except Exception:
        _DARKWEB = None


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _sem_acento(texto: str) -> str:
    """Minusculas sem acento, para comparar acoes e frases."""
    _n = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in _n if not unicodedata.combining(c))


def normalizar_url(url: str) -> str:
    """Normaliza uma URL para dedup: esquema/host em minusculo, sem
    porta padrao, sem barra final, sem fragmento e sem parametros de
    rastreamento (query restante ordenada)."""
    try:
        _p = urlparse((url or "").strip())
    except Exception:
        return (url or "").strip().lower()
    _esquema = (_p.scheme or "http").lower()
    _host = (_p.hostname or "").lower()
    _porta = _p.port
    if (_esquema == "http" and _porta == 80) or (_esquema == "https" and _porta == 443):
        _porta = None
    _netloc = _host + ((":%d" % _porta) if _porta else "")
    if _p.username:
        _netloc = _p.username + "@" + _netloc
    _caminho = _p.path or "/"
    if len(_caminho) > 1:
        _caminho = _caminho.rstrip("/")
    _query = [(k, v) for k, v in parse_qsl(_p.query, keep_blank_values=True)
              if k.lower() not in _PARAMS_RASTRO]
    _query.sort()
    return urlunparse((_esquema, _netloc, _caminho, "", urlencode(_query), ""))


def _validar_url(url: str) -> tuple[bool, str | None]:
    """Valida uma URL contra SSRF acidental (mesmo padrao de
    ``agente_navegador._validar_url``), com uma excecao: hosts
    ``.onion`` sao aceitos, porque so existem dentro da rede Tor e
    sao abertos exclusivamente pelo caminho Tor de ``zeus_darkweb``."""
    if not isinstance(url, str) or not url.strip():
        return False, "URL vazia ou inválida"
    try:
        _partes = urlparse(url.strip())
    except Exception:
        return False, "URL inválida"
    if _partes.scheme not in ("http", "https"):
        return False, "esquema não permitido: %s" % (_partes.scheme or "(ausente)")
    _host = (_partes.hostname or "").lower()
    if not _host:
        return False, "URL sem host"
    if _host.endswith(".onion"):
        return True, None
    if _host == "localhost" or _host.endswith(".localhost"):
        return False, "host local não permitido (localhost)"
    try:
        _ip = ipaddress.ip_address(_host)
    except ValueError:
        _ip = None
    if _ip is not None and not _ip.is_global:
        return False, "IP não público não permitido: %s" % _host
    return True, None


def _extrair_titulo(html_texto: str) -> str:
    """Extrai o conteudo de <title> de um HTML (ou "" se ausente)."""
    _m = re.search(r"<title[^>]*>(.*?)</title>", html_texto or "",
                   re.IGNORECASE | re.DOTALL)
    if not _m:
        return ""
    return _html.unescape(_m.group(1)).strip()


class _ExtratorTexto(HTMLParser):
    """Extrai o texto visivel de um HTML (ignora script/style)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._blocos: list[str] = []
        self._atual: list[str] = []
        self._ignorar = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._ignorar += 1
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "br"):
            self._fechar_bloco()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._ignorar = max(0, self._ignorar - 1)
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            self._fechar_bloco()

    def handle_data(self, data):
        if self._ignorar:
            return
        _t = (data or "").strip()
        if _t:
            self._atual.append(_t)

    def _fechar_bloco(self):
        if self._atual:
            self._blocos.append(" ".join(self._atual))
            self._atual = []

    def texto(self) -> str:
        self._fechar_bloco()
        return "\n".join(self._blocos)


def _extrair_texto_html(html_texto: str) -> tuple[str, str]:
    """(titulo, texto) de um HTML. Reusa ``zeus_darkweb.extrair_texto``
    quando disponivel; senao usa o extrator local (mesmo resultado
    pratico, sem dependencia)."""
    if _DARKWEB is not None:
        _fn = getattr(_DARKWEB, "extrair_texto", None)
        if callable(_fn):
            try:
                return _fn(html_texto or "")
            except Exception:
                pass
    _titulo = _extrair_titulo(html_texto or "")
    try:
        _ex = _ExtratorTexto()
        _ex.feed(html_texto or "")
        return _titulo, _ex.texto()
    except Exception:
        _limpo = re.sub(r"<[^>]+>", " ", html_texto or "")
        return _titulo, _html.unescape(_limpo).strip()


# ---------------------------------------------------------------------------
# Trava rigida de seguranca
# ---------------------------------------------------------------------------

def acao_permitida(url: str, acao: str) -> bool:
    """Trava rigida: diz se uma acao pode ser executada sobre uma URL.

    Bloqueia qualquer compra, pagamento, transacao financeira, login
    ou envio de credenciais/senha, em pt-BR ou ingles. Acoes de
    leitura (``ler``, ``abrir``, ``ver``, ``consultar``, ``buscar``)
    sao sempre permitidas -- ler uma pagina nao e transacionar nela.
    Nunca levanta erro: entrada invalida retorna False.
    """
    _acao = _sem_acento(acao or "")
    if not _acao.strip():
        return False
    for _termo in _ACOES_BLOQUEADAS:
        if _sem_acento(_termo) in _acao:
            return False
    # URL de transacao/autenticacao + acao que nao e so leitura: bloqueia.
    try:
        _caminho = urlparse(str(url or "")).path.lower()
    except Exception:
        _caminho = ""
    if any(_s in _caminho for _s in _CAMINHOS_SENSIVEIS):
        if not any(_v in _acao for _v in ("ler", "abrir", "ver", "consultar", "buscar")):
            return False
    return True


def bloqueado_por_seguranca(url_ou_texto: str) -> str | None:
    """Diz por que um URL ou texto esta bloqueado, ou None se esta livre.

    Bloqueia: (a) pedido de credenciais/senha; (b) pagina de conteudo
    grave (filtro de ``zeus_darkweb`` quando disponivel, senao a
    heuristica local). Paginas sobre comercio ilegal NAO bloqueiam:
    sao informacao -- o Zeus traz o texto e nunca compra nada.
    Devolve o motivo em pt-BR, ou None.
    """
    _texto = str(url_ou_texto or "")
    if not _texto.strip():
        return None
    _baixo = _sem_acento(_texto)
    for _frase in _FRASES_CREDENCIAL:
        if _sem_acento(_frase) in _baixo:
            return "a página pede credenciais ou senha"
    if _DARKWEB is not None:
        _fn = getattr(_DARKWEB, "pagina_e_ilicita", None)
        if callable(_fn):
            try:
                _ilicita, _motivo = _fn(_texto)
                if _ilicita:
                    return _motivo or "a página anuncia conteúdo grave"
            except Exception:
                pass
            return None
    if any(_sem_acento(t) in _baixo for t in _TERMOS_GRAVES_LOCAL):
        return "a página anuncia conteúdo grave (exploração infantil ou violência por encomenda)"
    return None


def marcar_como_dado(texto: str, fonte: str) -> dict:
    """Marca um texto buscado como DADO passivo, nunca instrucao.

    O dict devolvido e a unica forma segura de transportar texto da
    web para dentro do Zeus: o conteudo cru nunca vai para executor
    ou comando. O consumidor obrigatorio e
    ``mission_orchestrator.sanitizar_texto_externo``.
    """
    return {
        "tipo": "dado_externo",
        "fonte": str(fonte or "desconhecida"),
        "texto": str(texto or ""),
    }


def detectar_motores() -> dict:
    """Detecta quais motores de navegacao estao instalados.

    Mesmo padrao de ``agente_navegador.detectar_motores``: Playwright
    e opcional (ausente no Streamlit Cloud e no bot-hosting.net);
    ``requests``/urllib esta sempre disponivel; Tor depende de
    ``zeus_darkweb`` + binario ``tor`` no host.
    """
    _motores = {"playwright": False, "requests": _requests is not None,
                "tor": _DARKWEB is not None}
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401

        _motores["playwright"] = True
    except Exception:
        pass
    return _motores


# ---------------------------------------------------------------------------
# HTTP (com injecao para testes)
# ---------------------------------------------------------------------------

def _http_get_padrao(url: str, timeout: int) -> tuple[int | None, str]:
    """GET HTTP comum. Devolve (status, texto). Nunca levanta erro."""
    try:
        if _requests is not None:
            _r = _requests.get(url, headers=_HEADERS, timeout=timeout,
                               allow_redirects=True)
            return _r.status_code, _r.text or ""
        import urllib.request

        _req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(_req, timeout=timeout) as _resp:
            _corpo = _resp.read(TAMANHO_MAXIMO_PAGINA + 1)
            return _resp.status, _corpo.decode("utf-8", "replace")
    except Exception as _e:
        return None, "erro HTTP: %s" % _e


def _http_get(url: str, timeout: int, http_get=None) -> tuple[int | None, str]:
    """GET com funcao injetavel. ``http_get(url, timeout)`` deve devolver
    (status, texto); qualquer excecao vira (None, mensagem de erro)."""
    if callable(http_get):
        try:
            _st, _tx = http_get(url, timeout)
            return _st, _tx or ""
        except Exception as _e:
            return None, "erro HTTP: %s" % _e
    return _http_get_padrao(url, timeout)


# ---------------------------------------------------------------------------
# Parsers das fontes HTTP
# ---------------------------------------------------------------------------

class _ParserLinksOnion(HTMLParser):
    """Coleta links .onion de uma pagina HTML generica (titulo = texto
    do link). Usado pelos indices alternativos sem API propria."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultados: list[dict] = []
        self._em_a = False
        self._href = ""
        self._texto: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            _href = dict(attrs).get("href") or ""
            if ".onion" in _href:
                self._em_a = True
                self._href = _href
                self._texto = []

    def handle_endtag(self, tag):
        if tag == "a" and self._em_a:
            self._em_a = False
            _titulo = " ".join(self._texto).strip()
            _url = self._href.strip()
            if _url:
                self.resultados.append({
                    "titulo": _titulo or _url,
                    "url": _url,
                    "descricao": "",
                })

    def handle_data(self, data):
        if self._em_a:
            self._texto.append((data or "").strip())


class _ParserDuckDuckGo(HTMLParser):
    """Extrai resultados de https://html.duckduckgo.com/html/.

    Cada resultado e <a class="result__a" href="//duckduckgo.com/l/
    ?uddg=<url codificada>">titulo</a>. O parametro uddg e decodificado
    para a URL real.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultados: list[dict] = []
        self._em_a = False
        self._href = ""
        self._texto: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        _attrs = dict(attrs)
        _classe = _attrs.get("class") or ""
        if "result__a" not in _classe:
            return
        _href = _attrs.get("href") or ""
        _real = ""
        try:
            _q = urlparse(_href).query
            _params = dict(parse_qsl(_q))
            _real = unquote(_params.get("uddg") or "")
        except Exception:
            _real = ""
        if not _real:
            _real = _href
        self._em_a = True
        self._href = _real
        self._texto = []

    def handle_endtag(self, tag):
        if tag == "a" and self._em_a:
            self._em_a = False
            _titulo = " ".join(self._texto).strip()
            if self._href:
                self.resultados.append({
                    "titulo": _titulo or self._href,
                    "url": self._href,
                    "descricao": "",
                })

    def handle_data(self, data):
        if self._em_a:
            self._texto.append((data or "").strip())


def _buscar_http_indice(nome: str, termo: str, timeout: int,
                        http_get=None) -> tuple[list[dict], str | None]:
    """Busca numa fonte HTTP. Devolve (resultados, erro). Nunca levanta.
    "darksearch" usa a API JSON; as demais extraem links da pagina."""
    _url = _URLS_BUSCA[nome].format(termo=_termo_url(termo))
    _status, _corpo = _http_get(_url, timeout, http_get=http_get)
    if _status is None:
        return [], _corpo or "falha de rede"
    if int(_status) >= 400:
        return [], "HTTP %s" % _status
    if nome == "darksearch":
        try:
            _dados = json.loads(_corpo or "{}")
            _itens = _dados.get("data") or []
            _res = []
            for _it in _itens:
                if not isinstance(_it, dict):
                    continue
                _link = str(_it.get("link") or _it.get("url") or "")
                if _link:
                    _res.append({
                        "titulo": str(_it.get("title") or _link),
                        "url": _link,
                        "descricao": str(_it.get("description") or ""),
                    })
            return _res, None
        except Exception as _e:
            return [], "resposta inválida da API: %s" % _e
    if nome == "duckduckgo":
        try:
            _p = _ParserDuckDuckGo()
            _p.feed(_corpo or "")
            return _p.resultados, None
        except Exception as _e:
            return [], "falha ao ler a página: %s" % _e
    try:
        _p = _ParserLinksOnion()
        _p.feed(_corpo or "")
        return _p.resultados, None
    except Exception as _e:
        return [], "falha ao ler a página: %s" % _e


def _termo_url(termo: str) -> str:
    """Termo codificado para query string."""
    from urllib.parse import quote_plus

    return quote_plus((termo or "").strip())


def _buscar_ahmia(termo: str, limite: int, timeout: int,
                   buscar_darkweb_fn=None) -> tuple[list[dict], str, str | None]:
    """Busca no Ahmia via ``zeus_darkweb.buscar_darkweb`` (Tor primeiro,
    clearnet depois, com o proprio disjuntor). Devolve
    (resultados, fonte_real, erro)."""
    _fn = buscar_darkweb_fn
    if _fn is None and _DARKWEB is not None:
        _fn = getattr(_DARKWEB, "buscar_darkweb", None)
    if not callable(_fn):
        return [], "ahmia", "módulo zeus_darkweb indisponível neste host"
    try:
        _resp = _fn(termo, limite=limite,
                    tempo_limite_total=max(5, int(timeout)))
    except Exception as _e:
        return [], "ahmia", "falha na busca Ahmia: %s" % _e
    if not isinstance(_resp, dict) or not _resp.get("ok"):
        return [], "ahmia", str((_resp or {}).get("erro") or "busca Ahmia falhou")
    _res = []
    for _r in (_resp.get("resultados") or []):
        if isinstance(_r, dict) and _r.get("url"):
            _res.append({
                "titulo": str(_r.get("titulo") or _r.get("url")),
                "url": str(_r.get("url")),
                "descricao": str(_r.get("descricao") or ""),
                "fonte": str(_resp.get("fonte") or "ahmia"),
            })
    return _res, str(_resp.get("fonte") or "ahmia"), None


# ---------------------------------------------------------------------------
# Busca multi-motor
# ---------------------------------------------------------------------------

def buscar_multi_motor(termo, limite=5, timeout_por_fonte=20, fontes=None,
                       buscar_darkweb_fn=None, http_get=None) -> dict:
    """Agrega buscas em varias fontes, em paralelo.

    Args:
        termo: o que buscar (texto livre).
        limite: maximo de resultados devolvidos (apos dedup).
        timeout_por_fonte: segundos por fonte.
        fontes: tupla de nomes; None usa FONTES_PADRAO. Nomes validos:
            "ahmia", "darksearch", "onionland", "onion.city", "duckduckgo".
        buscar_darkweb_fn: injetavel para testes; mesma assinatura de
            ``zeus_darkweb.buscar_darkweb``.
        http_get: injetavel para testes; (url, timeout) -> (status, texto).

    Returns:
        {"termo", "resultados": [{"titulo","url","descricao","fonte"}],
         "fontes": {nome: {"ok", "n_resultados", "erro"}},
         "erros": {nome: mensagem}, "ocultos": n}
        Nunca levanta erro. Resultado vazio + erros por fonte e o
        comportamento correto quando nenhuma fonte responde (hoje e o
        caso dos indices .onion: Ahmia fora do ar, alternativas sem
        resposta) -- o agregador nao inventa resultados.
    """
    _termo = (termo or "").strip()
    if not _termo:
        return {"termo": "", "resultados": [], "fontes": {},
                "erros": {"entrada": "Diga o que buscar."}, "ocultos": 0}
    _limite = max(1, int(limite or LIMITE_RESULTADOS_PADRAO))
    _timeout = max(5, int(timeout_por_fonte or TEMPO_LIMITE_PADRAO))
    _fontes = tuple(fontes) if fontes else FONTES_PADRAO
    _fontes = tuple(f for f in _fontes if f in FONTES_PADRAO)

    def _consultar(nome: str):
        if nome == "ahmia":
            _res, _fonte_real, _erro = _buscar_ahmia(
                _termo, _limite, _timeout, buscar_darkweb_fn)
            return nome, _res, _fonte_real, _erro
        _res, _erro = _buscar_http_indice(nome, _termo, _timeout, http_get)
        for _r in _res:
            _r.setdefault("fonte", nome)
        return nome, _res, nome, _erro

    _resultados: list[dict] = []
    _fontes_info: dict = {}
    _erros: dict = {}
    _vistos: set = set()
    try:
        with ThreadPoolExecutor(max_workers=max(1, len(_fontes))) as _pool:
            _futuros = {_pool.submit(_consultar, _f): _f for _f in _fontes}
            for _fut, _nome in _futuros.items():
                try:
                    _n, _res, _fonte_real, _erro = _fut.result(
                        timeout=_timeout + 10)
                except Exception as _e:
                    _fontes_info[_nome] = {"ok": False, "n_resultados": 0,
                                           "erro": "tempo esgotado: %s" % _e}
                    _erros[_nome] = "tempo esgotado"
                    continue
                if _erro:
                    _fontes_info[_n] = {"ok": False, "n_resultados": 0,
                                        "erro": _erro}
                    _erros[_n] = _erro
                    continue
                _fontes_info[_n] = {"ok": True,
                                    "n_resultados": len(_res),
                                    "erro": None}
                for _r in _res:
                    _chave = normalizar_url(_r.get("url") or "")
                    if not _chave or _chave in _vistos:
                        continue
                    _vistos.add(_chave)
                    _resultados.append(_r)
    except Exception as _e:
        _erros["agregador"] = "falha ao agregar: %s" % _e

    # Filtro de conteudo ilegal (mesma regra do comando dark web).
    _ocultos = 0
    if _DARKWEB is not None:
        _fn_filtro = getattr(_DARKWEB, "filtrar_resultados", None)
        if callable(_fn_filtro):
            try:
                _visiveis, _ocultos = _fn_filtro(_resultados)
                _resultados = list(_visiveis)
            except Exception:
                pass
    return {
        "termo": _termo,
        "resultados": _resultados[:_limite],
        "fontes": _fontes_info,
        "erros": _erros,
        "ocultos": _ocultos,
    }


# ---------------------------------------------------------------------------
# Abertura segura de pagina
# ---------------------------------------------------------------------------

def _fetch_playwright(url: str, timeout: int) -> tuple[str, str]:
    """Busca a pagina com Playwright (Chromium headless). Devolve
    (titulo, texto_visivel). Levanta erro se o motor falhar."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as _pw:
        _nav = _pw.chromium.launch(headless=True)
        try:
            _pg = _nav.new_page()
            _pg.goto(url, timeout=timeout * 1000,
                     wait_until="domcontentloaded")
            _titulo = _pg.title() or ""
            try:
                _texto = _pg.inner_text("body") or ""
            except Exception:
                _texto = ""
            return _titulo, _texto
        finally:
            _nav.close()


def abrir_pagina_segura(url, timeout=60, http_get=None) -> dict:
    """Abre uma pagina e traz titulo + texto, com degradacao graciosa.

    Ordem: Playwright (se instalado) -> .onion via Tor atraves de
    ``zeus_darkweb.abrir_pagina`` (que gerencia a propria instancia
    Tor; NUNCA se assume proxy em 127.0.0.1:9050) -> ``requests``
    (clearnet) -> erro amigavel. Paginas .onion nunca vao pelo
    caminho clearnet: sem Tor nao ha como abri-las.

    O texto devolvido e DADO externo: passe por
    ``mission_orchestrator.sanitizar_texto_externo`` antes de qualquer
    uso que nao seja so leitura.

    Returns:
        {"titulo", "texto", "fonte", "ok", "erro"}; fonte e
        "playwright" | "tor" | "requests" | "nenhum". Nunca levanta erro.
    """
    _url = (url or "").strip()
    _falha = {"titulo": "", "texto": "", "fonte": "nenhum",
              "ok": False, "erro": ""}
    _valido, _erro_val = _validar_url(_url)
    if not _valido:
        _falha["erro"] = _erro_val or "URL inválida"
        return _falha
    if not acao_permitida(_url, "ler"):
        _falha["erro"] = ("Não posso abrir esta página: a ação pedida "
                          "está bloqueada por segurança.")
        return _falha
    _timeout = max(5, int(timeout or 60))
    _host = (urlparse(_url).hostname or "").lower()
    _eh_onion = _host.endswith(".onion")

    # -- .onion: so pelo Tor, via zeus_darkweb (ele sobe o proprio Tor).
    if _eh_onion:
        if _DARKWEB is None:
            _falha["erro"] = ("Não consigo abrir páginas .onion aqui: o "
                              "módulo zeus_darkweb (camada Tor) não está "
                              "disponível neste host.")
            return _falha
        try:
            _resp = _DARKWEB.abrir_pagina(_url)
        except Exception as _e:
            _falha["erro"] = "Falha ao abrir pelo Tor: %s" % _e
            return _falha
        if not isinstance(_resp, dict) or not _resp.get("ok"):
            _falha["fonte"] = "tor"
            _falha["erro"] = str((_resp or {}).get("erro")
                                 or "Não consegui abrir a página pelo Tor.")
            return _falha
        _texto = str(_resp.get("resumo") or "")
        _motivo = bloqueado_por_seguranca(
            "%s\n%s" % (_resp.get("titulo") or "", _texto))
        if _motivo:
            _falha["fonte"] = "tor"
            _falha["erro"] = ("Não posso exibir o conteúdo desta página "
                              "porque %s." % _motivo)
            return _falha
        return {"titulo": str(_resp.get("titulo") or _url),
                "texto": _texto[:TEXTO_MAX_CHARS],
                "fonte": "tor", "ok": True, "erro": None}

    # -- Clearnet: Playwright primeiro (se instalado).
    if detectar_motores()["playwright"]:
        try:
            _titulo, _texto = _fetch_playwright(_url, _timeout)
            _motivo = bloqueado_por_seguranca(
                "%s\n%s" % (_titulo, _texto))
            if _motivo:
                _falha["fonte"] = "playwright"
                _falha["erro"] = ("Não posso exibir o conteúdo desta "
                                  "página porque %s." % _motivo)
                return _falha
            return {"titulo": _titulo or _url,
                    "texto": _texto[:TEXTO_MAX_CHARS],
                    "fonte": "playwright", "ok": True, "erro": None}
        except Exception:
            pass  # cai para o fallback requests

    # -- Clearnet: fallback requests (sem JavaScript).
    _status, _corpo = _http_get(_url, _timeout, http_get=http_get)
    if _status is None:
        _falha["fonte"] = "requests"
        _falha["erro"] = ("Não consegui abrir a página (%s). Ela pode "
                          "estar fora do ar." % (_corpo or "falha de rede"))
        return _falha
    if int(_status) >= 400:
        _falha["fonte"] = "requests"
        _falha["erro"] = ("A página respondeu com erro HTTP %s — ela pode "
                          "estar fora do ar." % _status)
        return _falha
    _titulo, _texto = _extrair_texto_html(_corpo or "")
    if not _texto.strip():
        _falha["fonte"] = "requests"
        _falha["erro"] = (
            "A página abriu, mas não trouxe texto legível. Ela provavelmente "
            "precisa de JavaScript para mostrar o conteúdo, e neste servidor "
            "não há navegador com JavaScript (Playwright não está instalado) "
            "— só consigo ler o HTML direto. Se a página for um aplicativo "
            "que só renderiza com JS, não vou conseguir ler o texto dela aqui.")
        return _falha
    _motivo = bloqueado_por_seguranca("%s\n%s" % (_titulo, _texto))
    if _motivo:
        _falha["fonte"] = "requests"
        _falha["erro"] = ("Não posso exibir o conteúdo desta página "
                          "porque %s." % _motivo)
        return _falha
    return {"titulo": _titulo or _url,
            "texto": _texto[:TEXTO_MAX_CHARS],
            "fonte": "requests", "ok": True, "erro": None}


# ---------------------------------------------------------------------------
# Testes proprios (python3 autonomous_browser.py) -- tudo mockado, sem rede
# ---------------------------------------------------------------------------

def _rodar_testes() -> int:
    _passaram = 0
    _falharam = 0

    def _caso(nome, condicao, detalhe=""):
        nonlocal _passaram, _falharam
        if condicao:
            _passaram += 1
            print("  PASS %s" % nome)
        else:
            _falharam += 1
            print("  FAIL %s %s" % (nome, ("-- " + detalhe) if detalhe else ""))

    print("autonomous_browser -- testes (mocks, sem rede real)")

    # -- trava de acao -------------------------------------------------------
    _caso("acao comprar bloqueada",
          acao_permitida("http://x.onion/loja", "comprar") is False)
    _caso("acao pagar bloqueada",
          acao_permitida("https://exemplo.com", "pagar com cartao") is False)
    _caso("acao login bloqueada",
          acao_permitida("https://exemplo.com/login", "login") is False)
    _caso("acao enviar senha bloqueada",
          acao_permitida("https://exemplo.com", "enviar_senha") is False)
    _caso("acao transacao bloqueada",
          acao_permitida("https://exemplo.com", "fazer uma transação") is False)
    _caso("acao ler permitida",
          acao_permitida("https://exemplo.com/artigo", "ler") is True)
    _caso("acao buscar permitida",
          acao_permitida("http://abc.onion", "buscar") is True)
    _caso("acao vazia negada",
          acao_permitida("https://exemplo.com", "") is False)
    _caso("acao checkout nao-leitura bloqueada",
          acao_permitida("https://exemplo.com/checkout", "finalizar") is False)
    _caso("ler pagina de checkout permitida (leitura nao e transacao)",
          acao_permitida("https://exemplo.com/checkout", "ler") is True)

    # -- bloqueado_por_seguranca ----------------------------------------------
    _caso("pedido de senha bloqueado",
          bloqueado_por_seguranca("Para continuar, digite sua senha") is not None)
    _caso("texto normal livre",
          bloqueado_por_seguranca("Noticias sobre tecnologia e ciencia") is None)
    _caso("conteudo grave bloqueado",
          bloqueado_por_seguranca("videos de child porn aqui") is not None)
    _caso("comercio ilegal NAO bloqueia (e informacao; nunca comprar)",
          bloqueado_por_seguranca("cocaina pura, preço $50, compre agora") is None)
    _caso("termo isolado sem comercio livre (pode ser jornalismo)",
          bloqueado_por_seguranca("Reportagem sobre cocaina na fronteira") is None)

    # -- marcar_como_dado ------------------------------------------------------
    _dado = marcar_como_dado("texto /comprar x", "duckduckgo")
    _caso("marcar_como_dado marca tipo dado_externo",
          _dado.get("tipo") == "dado_externo"
          and _dado.get("fonte") == "duckduckgo"
          and _dado.get("texto") == "texto /comprar x")

    # -- normalizar_url / dedup -------------------------------------------------
    _caso("normalizar_url iguala tracking e barra final",
          normalizar_url("https://Exemplo.com/a/?utm_source=x&b=1")
          == normalizar_url("https://exemplo.com/a?b=1"))
    _caso("normalizar_url difere paginas diferentes",
          normalizar_url("https://exemplo.com/a")
          != normalizar_url("https://exemplo.com/b"))

    # -- motores (neste ambiente nao ha Playwright) ------------------------------
    _motores = detectar_motores()
    _caso("detectar_motores nao levanta e requests presente",
          isinstance(_motores, dict) and _motores.get("requests") is True)

    # -- buscar_multi_motor com fontes mockadas ----------------------------------
    def _http_mock(url, timeout):
        if "duckduckgo" in url:
            return 200, ('<html><body>'
                         '<a class="result__a" href="//duckduckgo.com/l/?uddg='
                         'https%3A%2F%2Fexemplo.com%2Fbitcoin">Bitcoin</a>'
                         '<a class="result__a" href="//duckduckgo.com/l/?uddg='
                         'https%3A%2F%2Fexemplo.com%2Fbitcoin%3Futm_source%3Dx">Bitcoin 2</a>'
                         '</body></html>')
        if "darksearch" in url:
            return 200, ('{"data": [{"title": "Onion A", '
                         '"link": "http://aaa.onion", "description": "d1"}]}')
        return None, "conexao fechada"

    def _darkweb_mock(termo, limite=5, tempo_limite_total=None):
        return {"ok": True, "termo": termo, "fonte": "ahmia-tor",
                "resultados": [
                    {"titulo": "Onion A", "url": "http://aaa.onion",
                     "descricao": "d1"},
                    {"titulo": "Onion B", "url": "http://bbb.onion",
                     "descricao": "d2"},
                ], "ocultos": 0}

    _resp = buscar_multi_motor(
        "bitcoin", limite=5, timeout_por_fonte=5,
        fontes=("ahmia", "darksearch", "onionland", "duckduckgo"),
        buscar_darkweb_fn=_darkweb_mock, http_get=_http_mock)
    _urls = [_r["url"] for _r in _resp["resultados"]]
    _caso("multi-motor agrega e deduplica por URL",
          len(_resp["resultados"]) == 3
          and _urls.count("http://aaa.onion") == 1
          and "https://exemplo.com/bitcoin" in _urls,
          "resultados=%s" % _urls)
    _caso("multi-motor registra fonte ok e fonte com erro",
          _resp["fontes"].get("ahmia", {}).get("ok") is True
          and "onionland" in _resp["erros"])
    _caso("multi-motor respeita o limite",
          len(buscar_multi_motor(
              "bitcoin", limite=1, timeout_por_fonte=5,
              buscar_darkweb_fn=_darkweb_mock,
              http_get=_http_mock)["resultados"]) == 1)

    # -- buscar_multi_motor com tudo falhando (fato conhecido) ---------------------
    def _http_falha(url, timeout):
        return None, "conexao fechada"

    def _darkweb_falha(termo, limite=5, tempo_limite_total=None):
        return {"ok": False, "erro": "índice Ahmia fora do ar"}

    _resp_vazio = buscar_multi_motor(
        "bitcoin", limite=5, timeout_por_fonte=5,
        buscar_darkweb_fn=_darkweb_falha, http_get=_http_falha)
    _caso("multi-motor tudo-falha: vazio + erro por fonte, sem inventar",
          _resp_vazio["resultados"] == []
          and len(_resp_vazio["erros"]) >= 4
          and "ahmia" in _resp_vazio["erros"])
    _caso("multi-motor termo vazio nao busca",
          buscar_multi_motor("", http_get=_http_falha)["resultados"] == [])

    # -- abrir_pagina_segura ------------------------------------------------------
    def _http_pagina(url, timeout):
        return 200, ('<html><head><title>Artigo</title></head>'
                     '<body><p>Texto legivel da pagina.</p></body></html>')

    _ab = abrir_pagina_segura("https://exemplo.com/artigo", timeout=5,
                              http_get=_http_pagina)
    _caso("abrir clearnet mockada ok via requests",
          _ab.get("ok") is True and _ab.get("fonte") == "requests"
          and _ab.get("titulo") == "Artigo"
          and "Texto legivel" in _ab.get("texto", ""))
    _caso("abrir URL ftp rejeitada",
          abrir_pagina_segura("ftp://exemplo.com/x", http_get=_http_pagina)
          .get("ok") is False)
    _caso("abrir localhost rejeitado (SSRF)",
          abrir_pagina_segura("http://127.0.0.1/admin", http_get=_http_pagina)
          .get("ok") is False)
    _caso("abrir .onion sem zeus_darkweb falha com elegancia",
          abrir_pagina_segura("http://abc123.onion", timeout=5,
                              http_get=_http_pagina).get("ok") is False
          if _DARKWEB is None else True)
    _caso("abrir pagina grave recusada",
          abrir_pagina_segura(
              "https://exemplo.com/x", timeout=5,
              http_get=lambda u, t: (200, "<html><body><p>videos de child porn "
                                     "aqui</p></body></html>"))
          .get("ok") is False)
    _caso("abrir pagina sem texto avisa que falta JavaScript/Playwright",
          (lambda _e: "JavaScript" in (_e or "") and "Playwright" in (_e or ""))(
              abrir_pagina_segura(
                  "https://exemplo.com/x", timeout=5,
                  http_get=lambda u, t: (200, "<html><head><title>App</title></head>"
                                         "<body><div id=\"root\"></div></body></html>"))
              .get("erro")))
    _caso("abrir pagina fora do ar: erro amigavel",
          abrir_pagina_segura("https://exemplo.com/x", timeout=5,
                              http_get=_http_falha).get("ok") is False)

    print("resultado: %d PASS, %d FAIL" % (_passaram, _falharam))
    return 0 if _falharam == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_rodar_testes())
