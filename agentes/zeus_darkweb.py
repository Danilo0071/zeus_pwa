"""zeus_darkweb -- busca e leitura de paginas .onion para o Zeus.

O que este modulo FAZ (somente quando o Danilo pede, comando
`zeus darkweb ...` -- nunca automatico, nunca em conversa normal):

  1. BUSCA: pesquisa sites .onion no indice publico do Ahmia
     (https://ahmia.fi), um buscador de servicos ocultos Tor que
     expoe os resultados por HTTPS normal (clearnet).
  2. ABERTURA: abre uma pagina .onion e traz o TEXTO dela
     (titulo + resumo + trechos), usando o Tor como proxy SOCKS5.

O que este modulo NAO FAZ -- proibido, sem excecao:

  * NAO compra nada, NAO faz login, NAO faz transacoes, NAO
    preenche formularios, NAO envia dados para nenhum site.
    Nao existe aqui nenhuma funcao de compra, pagamento,
    autenticacao ou envio de formulario -- nem codigo para isso.
  * NAO baixa arquivos, imagens ou videos: so texto, com limite
    de tamanho (~200 KB) e timeout (~30 s).
  * NAO mostra o conteudo de paginas de comercio ilegal (ver
    o filtro abaixo): nesses casos responde que a pagina nao
    pode ser exibida.

Por que Tor PRIMEIRO para a BUSCA (desde 2026-12-06, revisao de
velocidade): o Ahmia clearnet /search/ esta com o backend de
busca fora do ar -- devolve HTTP 504 apos ~31-35 s para qualquer
termo (confirmado varias vezes, a ultima agora mesmo). Tentar o
clearnet primeiro queimava ~65 s (2 tentativas) num caminho que
ja se sabe morto, e so depois o Tor era tentado: a busca levava
~2 min para responder "indisponivel". A home do Ahmia clearnet
responde (200 em ~1 s), mas a home nao busca nada: o que esta
fora do ar e o servico de busca em si, e o .onion do Ahmia usa
o mesmo servico -- por isso a busca via Tor tambem falha
enquanto o backend estiver fora do ar. O Tor em si funciona no
Streamlit Cloud (o comando `abrir` abre a home .onion do Ahmia
em ~1 min). Nao existe segundo indice: darksearch.io e
onionland.net nao respondem (conexao fechada), onion.city idem,
dark.fail e um diretorio de status sem busca, e o Hidden Wiki
nao devolve links .onion na propria busca.

Ordem da BUSCA (buscar_darkweb):
  1. Ahmia .onion VIA TOR (o endereco .onion do proprio Ahmia),
     reutilizando a camada Tor/SOCKS deste modulo. O parse da
     pagina e o mesmo nos dois caminhos.
  2. Ahmia clearnet (https://ahmia.fi/search/), com headers de
     navegador, 1 tentativa e timeout curto: so um fallback
     rapido, caso o backend volte.
  3. Se os dois falharem: mensagem amigavel dizendo que nenhum
     caminho respondeu. O app nunca quebra por causa disso.
  Teto total de 120 s para a busca inteira (os timeouts de cada
  fase sao cortados pelo tempo restante) e disjuntor: se a
  ultima busca falhou ha menos de 5 minutos, a proxima responde
  na hora, sem fazer o usuario esperar de novo.
  O caminho via Tor nao pode ser verificado neste sandbox (o Tor
  nao completa o bootstrap aqui: os handshakes TLS com os relays
  falham, rede bloqueada para Tor), entao ele foi testado com
  servidor SOCKS5 simulado; no Streamlit Cloud ele depende do
  Tor subir la.

Por que Tor para ABRIR a pagina:
  paginas .onion so existem dentro da rede Tor. Para abri-las
  o app precisa do binario `tor` instalado (ver `packages.txt`
  na raiz do repo: o Streamlit Cloud instala pacotes apt
  listados la) e o modulo sobe o Tor como subprocesso, com
  guarda e timeout de bootstrap. Se o Tor nao subir (binario
  ausente, porta bloqueada, bootstrap sem sucesso), o comando
  de abrir falha com mensagem amigavel e sugere a busca no
  lugar -- o app nunca quebra por causa disso.

Como o Tor e usado (sem nenhuma dependencia nova):
  * O proxy SOCKS5 e falado em stdlib puro (socket + struct):
    saudacao, CONNECT e leitura da resposta, sem PySocks e
    sem mexer no requirements.txt.
  * O HTTP(S) passa por cima do socket SOCKS com http.client
    (stdlib). Para .onion em HTTPS a verificacao de certificado
    e desligada: o endereco .onion em si ja autentica o servico
    e os certificados onion costumam ser autoassinados.
  * O processo do Tor e guardado num global do modulo (o
    Streamlit reexecuta o script no mesmo processo, entao o
    subprocesso sobrevive aos reruns) e protegido por Lock para
    nao subir duas vezes.

Filtro de conteudo (heuristica lexica, transparente, nao perfeita):
  * Termos graves (exploracao infantil, assassino de aluguel)
    escondem/recusam o resultado ou a pagina na hora.
  * Termos de comercio ilegal (drogas, armas, dados roubados,
    documentos falsos, servicos de hacking) escondem/recusam
    quando aparecem junto de sinais de comercio (preco, compra,
    carrinho, pagamento, BTC...). Paginas informativas
    (noticias, foruns, blogs, ferramentas de privacidade) passam
    normalmente. A resposta sempre diz quantos resultados foram
    ocultados e por que uma pagina foi recusada.
  * O Ahmia tambem mantem a propria blacklist de abuso; este
    filtro e uma segunda camada, do lado do Zeus.

Sem chaves, sem segredos, sem Streamlit. So stdlib.
"""

import html as _html
import http.client
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

AHMIA_BASE = "https://ahmia.fi"
AHMIA_BUSCA = "https://ahmia.fi/search/"
# Endereco .onion do proprio Ahmia (fallback da busca via Tor).
AHMIA_ONION_BASE = "http://juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion"
AHMIA_ONION_BUSCA = AHMIA_ONION_BASE + "/search/"
USER_AGENT = "Zeus/3.0 (busca dark web; contato via github.com/Danilo0071/zeus_pwa)"
# Headers de navegador para o Ahmia clearnet: a busca dele e
# servida por um gateway que responde melhor a um cliente comum.
USER_AGENT_NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36")

TEMPO_LIMITE_HOME = 10           # segundos: GET na home do Ahmia (clearnet)
TEMPO_LIMITE_HOME_TOR = 15       # segundos: GET na home .onion via Tor (best effort)
TEMPO_LIMITE_BUSCA = 20          # segundos: GET na busca clearnet (1 tentativa)
TEMPO_LIMITE_BUSCA_TOR = 60      # segundos: busca no Ahmia .onion via Tor
TENTATIVAS_BUSCA = 1             # tentativas da busca clearnet (fallback rapido)
TEMPO_LIMITE_TOTAL_BUSCA = 120   # segundos: teto total da busca (Tor + clearnet)
CIRCUITO_FALHA_SEGUNDOS = 300    # segundos: apos uma falha, responde na hora
TEMPO_LIMITE_PAGINA = 30         # segundos: GET de uma pagina .onion via Tor
TAMANHO_MAXIMO_PAGINA = 200 * 1024  # bytes: so texto, nada de baixar arquivo
TEMPO_BOOTSTRAP_TOR = 75         # segundos: tempo maximo para o Tor subir
TOR_SOCKS_HOST = "127.0.0.1"
TOR_SOCKS_PORT = 9050
MAX_REDIRECTS = 3

# Ultimos resultados da busca (cache em memoria do processo, para o
# comando `zeus darkweb abrir <numero>` resolver o numero).
ULTIMOS_RESULTADOS = []

# Ultimo termo buscado (para o resumo da pagina aberta priorizar
# frases sobre ele).
ULTIMO_TERMO_BUSCA = ""

# Instante da ultima busca que falhou nos dois caminhos (disjuntor:
# falhou ha pouco -> a proxima responde na hora, sem esperar de novo).
_ULTIMA_FALHA_BUSCA = 0.0

# Mensagens de indisponibilidade da busca. O teste de tudo-falha
# verifica as duas frases do caminho tentado ("internet normal" e
# "rede Tor") na primeira delas.
_ERRO_BUSCA_INDISPONIVEL = (
    "A busca na dark web está indisponível no momento: "
    "o índice Ahmia não respondeu nem pela internet normal "
    "nem pela rede Tor — o serviço de busca do Ahmia está fora do ar. "
    "Tente de novo mais tarde. Abrir um endereço .onion conhecido ainda "
    "funciona: `zeus darkweb abrir <URL .onion>`.")
_ERRO_BUSCA_RECENTE = (
    "A busca na dark web continua indisponível: o índice Ahmia não "
    "respondeu na última tentativa, há poucos minutos, então nem tentei "
    "de novo agora para não fazer você esperar. Tente mais tarde. Abrir "
    "um endereço .onion conhecido ainda funciona: "
    "`zeus darkweb abrir <URL .onion>`.")

# Processo do Tor (global do modulo) + trava contra subida dupla.
_TOR_PROCESSO = None
_TOR_LOCK = threading.Lock()
_TOR_DIR = None

# ---------------------------------------------------------------------------
# Filtro de conteudo ilegal (heuristica lexica -- ver cabecalho)
# ---------------------------------------------------------------------------

# Termos graves: escondem/recusam sozinhos, em qualquer contexto.
_TERMOS_GRAVES = (
    "pornografia infantil",
    "pornografia de menores",
    "exploracao infantil",
    "exploração infantil",
    "abuso infantil",
    "child porn",
    "child sex",
    "child abuse",
    "preteen",
    "lolita",
    "assassino de aluguel",
    "matador de aluguel",
    "hitman",
    "hit man",
)

# Termos de comercio ilegal: so escondem/recusam junto de um sinal
# de comercio (abaixo). Sozinhos, podem ser jornalismo/pesquisa.
_TERMOS_COMERCIO_ILEGAL = (
    # drogas
    "cocaina", "cocaína", "heroina", "heroína", "metanfetamina",
    "mdma", "ecstasy", "crack", "maconha", "cannabis",
    "cocaine", "heroin", "methamphetamine", "fentanyl",
    # armas
    "comprar armas", "venda de armas", "buy guns", "guns for sale",
    "rifle", "pistola", "metralhadora",
    # dados roubados / credenciais
    "credenciais roubadas", "stolen credentials", "stolen accounts",
    "fullz", "cc dumps", "carding", "dados roubados",
    "contas roubadas", "senhas vazadas",
    # documentos falsos
    "passaporte falso", "documentos falsos", "fake passport",
    "fake id", "fake documents", "identidade falsa",
    # servicos de hacking / crime digital
    "hacking services", "servico de hacking", "serviço de hacking",
    "ddos attack", "ataque ddos", "ransomware", "malware",
    "hackear conta", "hack facebook", "hack whatsapp",
)

# Sinais de que o texto e uma oferta de venda (e nao noticia/pesquisa).
_SINAIS_COMERCIO = (
    "buy", "comprar", "compre", "price", "preço", "preco",
    "$", "€", "£", "btc", "bitcoin", "monero", "xmr",
    "cart", "carrinho", "checkout", "order", "pedido",
    "escrow", "add to cart", "for sale", "à venda", "a venda",
    "em estoque", "in stock", "entrega", "shipping",
)


def _texto_minusculo(texto):
    return (texto or "").lower()


def _contem_termo_grave(texto):
    """True se o texto contem um termo grave (recusa imediata)."""
    _t = _texto_minusculo(texto)
    return any(_g in _t for _g in _TERMOS_GRAVES)


def _parece_comercio_ilegal(texto):
    """True se o texto anuncia comercio ilegal: termo ilegal + sinal de venda."""
    _t = _texto_minusculo(texto)
    if not any(_g in _t for _g in _TERMOS_COMERCIO_ILEGAL):
        return False
    return any(_s in _t for _s in _SINAIS_COMERCIO)


def filtrar_resultados(resultados):
    """Separa resultados visiveis dos que anunciam ilegalidade.

    Args:
        resultados: lista de {"titulo", "url", "descricao"}.

    Returns:
        (visiveis, ocultos): visiveis e a lista filtrada; ocultos e
        quantos foram escondidos.
    """
    _visiveis = []
    _ocultos = 0
    for _r in (resultados or []):
        _texto = "%s %s" % (_r.get("titulo", ""), _r.get("descricao", ""))
        if _contem_termo_grave(_texto) or _parece_comercio_ilegal(_texto):
            _ocultos += 1
        else:
            _visiveis.append(_r)
    return _visiveis, _ocultos


def pagina_e_ilicita(texto, titulo=""):
    """Diz se uma pagina aberta e predominantemente comercio ilegal.

    Returns:
        (ilicita, motivo): motivo e "" quando nao e ilicita.
    """
    _texto = "%s\n%s" % (titulo or "", texto or "")
    if _contem_termo_grave(_texto):
        return True, "a página anuncia conteúdo grave (exploração infantil ou violência por encomenda)"
    if _parece_comercio_ilegal(_texto):
        return True, "a página anuncia bens ou serviços ilegais (drogas, armas, dados roubados, documentos falsos ou hacking)"
    return False, ""


# ---------------------------------------------------------------------------
# Busca no Ahmia (clearnet, HTTPS normal)
# ---------------------------------------------------------------------------

class _ParserResultadosAhmia(HTMLParser):
    """Extrai resultados da pagina de busca do Ahmia.

    Estrutura conhecida (confirmada no motor do SearXNG e na pagina
    do Ahmia): cada resultado e um <li class="result"> com
    <h4><a href="...">titulo</a></h4> e um <p> de descricao. O href
    e um redirecionador: a URL real do .onion vem no parametro
    `redirect_url` da query. Fallback: qualquer <a> cujo href
    contenha ".onion".
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultados = []
        self._em_resultado = False
        self._atual = None
        self._em_h4 = False
        self._em_a = False
        self._em_p = False
        self._texto_a = []
        self._texto_p = []
        self._viu_p = False

    def handle_starttag(self, tag, attrs):
        _attrs = dict(attrs)
        if tag == "li" and "result" in (_attrs.get("class") or ""):
            self._em_resultado = True
            self._atual = {"titulo": "", "url": "", "descricao": ""}
            self._viu_p = False
        elif self._em_resultado and tag == "h4":
            self._em_h4 = True
        elif self._em_resultado and self._em_h4 and tag == "a":
            self._em_a = True
            self._texto_a = []
            _href = _attrs.get("href") or ""
            self._atual["url"] = _extrair_url_onion(_href)
        elif self._em_resultado and tag == "p" and not self._viu_p:
            self._em_p = True
            self._texto_p = []
        elif tag == "a" and not self._em_resultado:
            # Fallback generico: link .onion fora de <li class="result">.
            _href = _attrs.get("href") or ""
            _url = _extrair_url_onion(_href)
            if _url:
                self._em_a = True
                self._texto_a = []
                self._atual = {"titulo": "", "url": _url, "descricao": ""}
                self._em_resultado = "fallback"

    def handle_endtag(self, tag):
        if tag == "li" and self._em_resultado is True:
            self._finalizar_resultado()
        elif tag == "h4" and self._em_h4:
            self._em_h4 = False
        elif tag == "a" and self._em_a:
            self._em_a = False
            if self._atual is not None:
                self._atual["titulo"] = "".join(self._texto_a).strip()
            if self._em_resultado == "fallback":
                self._finalizar_resultado()
        elif tag == "p" and self._em_p:
            self._em_p = False
            self._viu_p = True
            if self._atual is not None:
                self._atual["descricao"] = "".join(self._texto_p).strip()

    def handle_data(self, data):
        if self._em_a:
            self._texto_a.append(data)
        elif self._em_p:
            self._texto_p.append(data)

    def _finalizar_resultado(self):
        if self._atual and self._atual.get("url") and self._atual.get("titulo"):
            self.resultados.append(self._atual)
        self._em_resultado = False
        self._atual = None
        self._em_h4 = False
        self._em_a = False
        self._em_p = False


def _extrair_url_onion(href):
    """Resolve o href do Ahmia para a URL .onion real (ou "" se nao for .onion)."""
    if not href:
        return ""
    _href = _html.unescape(href).strip()
    # O href do Ahmia e um redirecionador: a URL real vem em redirect_url.
    try:
        _qs = urllib.parse.parse_qs(urllib.parse.urlparse(_href).query)
        _red = (_qs.get("redirect_url") or [""])[0]
        if _red:
            _href = _red
    except Exception:
        pass
    _href = _href.strip()
    if ".onion" not in _href:
        return ""
    try:
        _p = urllib.parse.urlparse(_href if "://" in _href else "http://" + _href)
        if not _p.netloc.endswith(".onion"):
            return ""
        return "http://%s%s" % (_p.netloc, _p.path or "/")
    except Exception:
        return ""


def _buscar_html(url, tempo_limite=45):
    """GET simples por HTTPS/HTTP com headers de navegador.

    Devolve o texto ou levanta erro. Os headers de navegador
    importam: o gateway do Ahmia atende melhor um cliente comum.
    """
    _req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT_NAVEGADOR,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(_req, timeout=tempo_limite) as _resp:
        return _resp.read().decode("utf-8", errors="replace")


def _campo_oculto_busca(html_pagina_inicial):
    """Le o campo hidden do formulario de busca da pagina inicial do Ahmia.

    O formulario tem um campo escondido (ex.: ea706c=df5b5c) que a
    busca espera receber junto com `q`. Devolve (nome, valor) ou ("", "").
    """
    if not html_pagina_inicial:
        return "", ""
    _m = re.search(
        r'<form[^>]*id="searchForm"[^>]*>(.*?)</form>',
        html_pagina_inicial, re.IGNORECASE | re.DOTALL,
    )
    _form = _m.group(1) if _m else html_pagina_inicial
    _h = re.search(
        r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"',
        _form, re.IGNORECASE,
    )
    if not _h:
        _h = re.search(
            r'<input[^>]*name="([^"]+)"[^>]*type="hidden"[^>]*value="([^"]*)"',
            _form, re.IGNORECASE,
        )
    if _h:
        return _h.group(1), _h.group(2)
    return "", ""


def _buscar_html_via_tor(url, tempo_limite=TEMPO_LIMITE_BUSCA_TOR):
    """GET de uma URL via Tor, no formato buscar_fn(url, tempo) -> html.

    Adaptador sobre _buscar_via_tor (que devolve status, url, html):
    levanta erro quando o destino responde com HTTP >= 400.
    """
    _status, _url_final, _html = _buscar_via_tor(url, tempo_limite=tempo_limite)
    if _status and int(_status) >= 400:
        raise OSError("o destino respondeu com erro HTTP %s" % _status)
    return _html


def _tempo_restante(prazo):
    """Segundos restantes ate o prazo (ou None quando nao ha prazo)."""
    if prazo is None:
        return None
    return max(0.0, prazo - time.time())


def _buscar_no_ahmia(termo, buscar_fn, base, busca_url, tempo_home,
                     tempo_busca, tentativas=1, prazo=None):
    """Uma tentativa de busca no Ahmia por um caminho (clearnet ou .onion).

    Args:
        termo: o que buscar.
        buscar_fn: buscar_fn(url, tempo) -> html (clearnet ou via Tor).
        base: URL base do Ahmia nesse caminho (para a pagina inicial).
        busca_url: URL da pagina de busca nesse caminho.
        tempo_home, tempo_busca: timeouts em segundos.
        tentativas: quantas vezes tentar o GET da busca antes de desistir.
        prazo: instante limite (time.time()) para a busca inteira; os
            timeouts desta chamada sao cortados pelo tempo restante.

    Returns:
        O HTML da pagina de resultados. Levanta Exception se falhar.
        A pagina inicial (campo hidden) e melhor esforco: se ela
        falhar, a busca segue so com `q`.
    """
    _nome, _valor = "", ""
    try:
        _t_home = tempo_home
        if prazo is not None:
            _t_home = min(tempo_home, _tempo_restante(prazo))
        if _t_home > 0:
            _home = buscar_fn(base + "/", _t_home)
            _nome, _valor = _campo_oculto_busca(_home)
    except Exception:
        _nome, _valor = "", ""
    _params = {"q": termo}
    if _nome:
        _params[_nome] = _valor
    _url = busca_url + "?" + urllib.parse.urlencode(_params)
    _ultimo_erro = None
    for _tentativa in range(max(1, int(tentativas))):
        try:
            _t_busca = tempo_busca
            if prazo is not None:
                _t_busca = min(tempo_busca, _tempo_restante(prazo))
            if _t_busca <= 0:
                raise TimeoutError("tempo total da busca esgotado")
            return buscar_fn(_url, _t_busca)
        except Exception as _e:
            _ultimo_erro = _e
            if _tentativa + 1 < max(1, int(tentativas)):
                time.sleep(2)
    raise _ultimo_erro


def _resetar_circuito_busca():
    """Zera o disjuntor da busca (uso dos testes)."""
    global _ULTIMA_FALHA_BUSCA
    _ULTIMA_FALHA_BUSCA = 0.0


def buscar_darkweb(termo, limite=5, buscar_fn=None, buscar_tor_fn=None,
                   garantir_tor_fn=None, tempo_limite_total=None):
    """Pesquisa sites .onion no indice do Ahmia, com fallback.

    Ordem das tentativas (desde 2026-12-06, revisao de velocidade):
      1. Ahmia .onion via Tor PRIMEIRO: o clearnet /search/ esta com
         o backend fora do ar (HTTP 504 apos ~31-35 s) e tentar ele
         antes queimava ~65 s num caminho que ja se sabe morto.
      2. Ahmia clearnet, rapido (1 tentativa, timeout curto): so um
         fallback, caso o backend volte.
      3. Se os dois falharem: erro amigavel, sem levantar erro.
    Teto total de tempo (padrao 120 s) para a busca inteira e
    disjuntor: se a ultima busca falhou ha menos de 5 minutos, a
    proxima responde na hora, sem fazer o usuario esperar de novo.

    Args:
        termo: o que buscar (texto livre).
        limite: maximo de resultados visiveis devolvidos.
        buscar_fn: injetavel para testes; buscar_fn(url, tempo) -> html
            (caminho clearnet).
        buscar_tor_fn: injetavel para testes; mesmo formato, mas o
            fetch e feito via Tor (caminho .onion).
        garantir_tor_fn: injetavel para testes; () -> (ok, mensagem).
        tempo_limite_total: teto total em segundos (uso dos testes);
            None usa TEMPO_LIMITE_TOTAL_BUSCA.

    Returns:
        {"ok": True, "termo", "resultados": [{"titulo","url","descricao"}],
         "ocultos": n, "fonte": "ahmia-clearnet" | "ahmia-tor"}  ou
        {"ok": False, "erro": mensagem amigavel}.
        Nunca levanta erro. Os resultados ficam em ULTIMOS_RESULTADOS
        para o comando `zeus darkweb abrir <numero>`.
    """
    global ULTIMOS_RESULTADOS, ULTIMO_TERMO_BUSCA, _ULTIMA_FALHA_BUSCA
    _termo = (termo or "").strip()
    if not _termo:
        return {"ok": False, "erro": "Diga o que buscar: `zeus darkweb <termo>`."}
    if len(_termo) > 200:
        _termo = _termo[:200]
    ULTIMO_TERMO_BUSCA = _termo
    _teto = (TEMPO_LIMITE_TOTAL_BUSCA if tempo_limite_total is None
             else max(5, int(tempo_limite_total)))
    # Disjuntor: a ultima busca falhou ha pouco? Responde na hora.
    if _ULTIMA_FALHA_BUSCA and (time.time() - _ULTIMA_FALHA_BUSCA) < CIRCUITO_FALHA_SEGUNDOS:
        ULTIMOS_RESULTADOS = []
        return {"ok": False, "erro": _ERRO_BUSCA_RECENTE}
    _prazo = time.time() + _teto
    _html_busca = None
    _fonte = ""
    # 1) Ahmia .onion via Tor PRIMEIRO (mesma pagina, mesmo parse).
    if _tempo_restante(_prazo) > 5:
        _garantir = garantir_tor_fn or garantir_tor
        try:
            _ok_tor, _msg_tor = _garantir()
        except Exception as _e:
            _ok_tor, _msg_tor = False, str(_e)
        if _ok_tor and _tempo_restante(_prazo) > 5:
            try:
                _html_busca = _buscar_no_ahmia(
                    _termo, buscar_tor_fn or _buscar_html_via_tor,
                    AHMIA_ONION_BASE, AHMIA_ONION_BUSCA,
                    TEMPO_LIMITE_HOME_TOR, TEMPO_LIMITE_BUSCA_TOR, 1,
                    prazo=_prazo)
                _fonte = "ahmia-tor"
            except Exception:
                _html_busca = None
    # 2) Ahmia clearnet, rapido: 1 tentativa, timeout curto.
    if _html_busca is None and _tempo_restante(_prazo) > 5:
        try:
            _html_busca = _buscar_no_ahmia(
                _termo, buscar_fn or _buscar_html,
                AHMIA_BASE, AHMIA_BUSCA,
                TEMPO_LIMITE_HOME, TEMPO_LIMITE_BUSCA, TENTATIVAS_BUSCA,
                prazo=_prazo)
            _fonte = "ahmia-clearnet"
        except Exception:
            _html_busca = None
    if _html_busca is None:
        _ULTIMA_FALHA_BUSCA = time.time()
        ULTIMOS_RESULTADOS = []
        return {"ok": False, "erro": _ERRO_BUSCA_INDISPONIVEL}
    _ULTIMA_FALHA_BUSCA = 0.0
    try:
        _parser = _ParserResultadosAhmia()
        _parser.feed(_html_busca)
        _todos = _parser.resultados
    except Exception:
        _todos = []
    # Deduplica por URL, mantendo a ordem.
    _vistos = set()
    _unicos = []
    for _r in _todos:
        if _r["url"] not in _vistos:
            _vistos.add(_r["url"])
            _unicos.append(_r)
    _visiveis, _ocultos = filtrar_resultados(_unicos)
    _visiveis = _visiveis[:max(1, int(limite))]
    ULTIMOS_RESULTADOS = list(_visiveis)
    return {
        "ok": True,
        "termo": _termo,
        "resultados": _visiveis,
        "ocultos": _ocultos,
        "fonte": _fonte,
    }


# ---------------------------------------------------------------------------
# Tor: subir o daemon e falar SOCKS5 (stdlib puro)
# ---------------------------------------------------------------------------

def _tor_esta_rodando():
    """True se ha algo respondendo na porta SOCKS do Tor."""
    try:
        _s = socket.create_connection((TOR_SOCKS_HOST, TOR_SOCKS_PORT), timeout=2)
        _s.close()
        return True
    except Exception:
        return False


def garantir_tor(timeout_bootstrap=TEMPO_BOOTSTRAP_TOR):
    """Garante o Tor em execucao (sobe o daemon se preciso).

    Returns:
        (True, mensagem) ou (False, mensagem amigavel com o motivo).
        Nunca levanta erro.
    """
    global _TOR_PROCESSO, _TOR_DIR
    with _TOR_LOCK:
        if _tor_esta_rodando():
            return True, "Tor já em execução."
        _caminho = shutil.which("tor")
        if not _caminho:
            return False, (
                "O Tor não está instalado neste servidor (binário `tor` não "
                "encontrado). Sem ele não dá para abrir páginas .onion "
                "diretamente — use a busca (`zeus darkweb <termo>`) para ver "
                "os endereços, ou peça para instalar o Tor no servidor."
            )
        try:
            _TOR_DIR = tempfile.mkdtemp(prefix="zeus_tor_")
            _log_path = os.path.join(_TOR_DIR, "tor.log")
            _log = open(_log_path, "w", encoding="utf-8", errors="replace")
            _TOR_PROCESSO = subprocess.Popen(
                [_caminho, "--SocksPort", "%s:%d" % (TOR_SOCKS_HOST, TOR_SOCKS_PORT),
                 "--DataDirectory", _TOR_DIR, "--ControlPort", "0"],
                stdout=_log, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True,
            )
        except Exception as _e:
            return False, "Não consegui iniciar o Tor: %s" % _e
        _fim = time.time() + max(10, int(timeout_bootstrap))
        while time.time() < _fim:
            if _TOR_PROCESSO.poll() is not None:
                return False, (
                    "O Tor saiu antes de terminar de subir. Não foi possível "
                    "abrir a página .onion agora — tente de novo mais tarde."
                )
            try:
                with open(_log_path, "r", encoding="utf-8", errors="replace") as _f:
                    if "Bootstrapped 100%" in _f.read():
                        if _tor_esta_rodando():
                            return True, "Tor iniciado."
            except OSError:
                pass
            time.sleep(1)
        try:
            _TOR_PROCESSO.terminate()
        except Exception:
            pass
        _TOR_PROCESSO = None
        return False, (
            "O Tor não terminou de subir no tempo esperado (rede Tor lenta "
            "ou bloqueada neste servidor). Não foi possível abrir a página "
            ".onion agora — use a busca (`zeus darkweb <termo>`) para ver "
            "os endereços e tente abrir de novo mais tarde."
        )


def _ler_exato(sock, n):
    """Le exatamente n bytes do socket (ou menos, se a conexao fechar)."""
    _dados = b""
    while len(_dados) < n:
        _p = sock.recv(n - len(_dados))
        if not _p:
            break
        _dados += _p
    return _dados


def _conectar_socks5(host, porta, tempo_limite=30):
    """Abre um socket TCP ate host:porta VIA proxy SOCKS5 (sem autenticacao).

    Protocolo SOCKS5 (RFC 1928), em stdlib puro: saudacao, CONNECT
    com o dominio (o proxy resolve o .onion), e leitura da resposta.
    Devolve o socket pronto para HTTP(S). Levanta OSError se falhar.
    """
    _s = socket.create_connection((TOR_SOCKS_HOST, TOR_SOCKS_PORT), timeout=tempo_limite)
    _s.settimeout(tempo_limite)
    try:
        _s.sendall(b"\x05\x01\x00")  # VER=5, 1 metodo, sem autenticacao
        _resp = _ler_exato(_s, 2)
        if len(_resp) != 2 or _resp[0] != 5 or _resp[1] != 0:
            raise OSError("o proxy SOCKS5 recusou a conexão")
        _host_b = host.encode("idna")
        _req = (b"\x05\x01\x00\x03" + bytes([len(_host_b)]) + _host_b
                + struct.pack(">H", int(porta)))
        _s.sendall(_req)
        _resp = _ler_exato(_s, 4)
        if len(_resp) < 4 or _resp[0] != 5 or _resp[1] != 0:
            raise OSError("o proxy SOCKS5 não conseguiu conectar ao destino")
        _atyp = _resp[3]
        if _atyp == 1:
            _ler_exato(_s, 4)
        elif _atyp == 3:
            _n = _ler_exato(_s, 1)
            _ler_exato(_s, _n[0] if _n else 0)
        elif _atyp == 4:
            _ler_exato(_s, 16)
        _ler_exato(_s, 2)  # porta de origem (ignora)
        return _s
    except Exception:
        try:
            _s.close()
        except Exception:
            pass
        raise


class _ConexaoTorHTTP(http.client.HTTPConnection):
    """HTTPConnection que conecta via SOCKS5 do Tor."""

    def connect(self):
        self.sock = _conectar_socks5(self.host, self.port or 80,
                                     self.timeout if self.timeout else 30)


class _ConexaoTorHTTPS(http.client.HTTPSConnection):
    """HTTPSConnection via SOCKS5 do Tor.

    Para .onion a verificacao de certificado e desligada: o endereco
    .onion em si ja autentica o servico e os certificados onion
    costumam ser autoassinados.
    """

    def connect(self):
        _sock = _conectar_socks5(self.host, self.port or 443,
                                 self.timeout if self.timeout else 30)
        _ctx = ssl._create_unverified_context()
        self.sock = _ctx.wrap_socket(_sock, server_hostname=self.host)


def _buscar_via_tor(url, tempo_limite=TEMPO_LIMITE_PAGINA,
                    tamanho_maximo=TAMANHO_MAXIMO_PAGINA):
    """GET de uma URL .onion via Tor. So texto, com limite de tamanho.

    Returns:
        (status, url_final, texto_html) ou levanta Exception com o motivo.
        Segue ate MAX_REDIRECTS redirecionamentos, so para .onion.
    """
    _url = (url or "").strip()
    _p = urllib.parse.urlparse(_url if "://" in _url else "http://" + _url)
    if _p.scheme not in ("http", "https"):
        raise ValueError("URL inválida: só http/https.")
    if not _p.hostname or not _p.hostname.endswith(".onion"):
        raise ValueError("Só abro páginas .onion.")
    _atual = _url if "://" in _url else "http://" + _url
    for _tentativa in range(MAX_REDIRECTS + 1):
        _p = urllib.parse.urlparse(_atual)
        _host, _porta = _p.hostname, _p.port
        _caminho = _p.path or "/"
        if _p.query:
            _caminho += "?" + _p.query
        _cls = _ConexaoTorHTTPS if _p.scheme == "https" else _ConexaoTorHTTP
        _conn = _cls(_host, _porta, timeout=tempo_limite)
        try:
            _conn.request("GET", _caminho, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            })
            _resp = _conn.getresponse()
            _status = _resp.status
            _loc = _resp.getheader("Location") or ""
            if _status in (301, 302, 303, 307, 308) and _loc and _tentativa < MAX_REDIRECTS:
                _prox = urllib.parse.urljoin(_atual, _loc)
                _pp = urllib.parse.urlparse(_prox)
                if not (_pp.hostname or "").endswith(".onion"):
                    raise ValueError("O redirecionamento saiu da rede .onion.")
                _atual = _prox
                continue
            _corpo = b""
            while True:
                _parte = _resp.read(65536)
                if not _parte:
                    break
                _corpo += _parte
                if len(_corpo) > tamanho_maximo:
                    _corpo = _corpo[:tamanho_maximo]
                    break
            return _status, _atual, _corpo.decode("utf-8", errors="replace")
        finally:
            try:
                _conn.close()
            except Exception:
                pass
    raise OSError("muitos redirecionamentos")


# ---------------------------------------------------------------------------
# Extracao de texto e resumo extrativo
# ---------------------------------------------------------------------------

class _ExtratorTexto(HTMLParser):
    """Extrai titulo e texto legivel de um HTML: ignora script/style."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo = ""
        self._em_title = False
        self._ignorar = 0
        self._blocos = []
        self._atual = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._ignorar += 1
        elif tag == "title":
            self._em_title = True
        elif tag in ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "blockquote", "div", "article", "section"):
            self._fechar_bloco()

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self._ignorar = max(0, self._ignorar - 1)
        elif tag == "title":
            self._em_title = False
        elif tag in ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "blockquote", "div", "article", "section"):
            self._fechar_bloco()

    def handle_data(self, data):
        if self._ignorar:
            return
        _t = (data or "").strip()
        if not _t:
            return
        if self._em_title:
            self.titulo += _t + " "
        else:
            self._atual.append(_t)

    def _fechar_bloco(self):
        if self._atual:
            _texto = " ".join(self._atual).strip()
            if _texto:
                self._blocos.append(_texto)
            self._atual = []

    def texto(self):
        self._fechar_bloco()
        return "\n".join(self._blocos)


def extrair_texto(html_pagina):
    """Devolve (titulo, texto_limpo) de um HTML. Nunca levanta erro."""
    try:
        _ex = _ExtratorTexto()
        _ex.feed(html_pagina or "")
        _texto = _ex.texto()
        _texto = re.sub(r"[ \t]+", " ", _texto)
        _texto = re.sub(r"\n{3,}", "\n\n", _texto).strip()
        return _ex.titulo.strip(), _texto
    except Exception:
        return "", ""


def resumir_texto_pagina(texto, termo="", max_chars=3000):
    """Resumo extrativo simples: primeiro paragrafo + frases com o termo.

    Devolve uma string pronta para exibir. Nao e um resumo gerado
    por LLM: sao as frases mais relevantes do proprio texto.
    """
    _texto = (texto or "").strip()
    if not _texto:
        return ""
    _paragrafos = [p.strip() for p in _texto.split("\n") if p.strip()]
    _frases = []
    for _p in _paragrafos:
        _frases.extend([f.strip() for f in re.split(r"(?<=[.!?])\s+", _p) if len(f.strip()) > 20])
    if not _frases:
        return _texto[:max_chars]
    _termo = (termo or "").strip().lower()
    _pontos = []
    for _i, _f in enumerate(_frases):
        _pts = 0
        if _termo and _termo in _f.lower():
            _pts += 3
        if len(_f) > 40:
            _pts += 1
        if _i < 3:
            _pts += 1
        _pontos.append((_pts, _i, _f))
    _pontos.sort(key=lambda x: (-x[0], x[1]))
    _saida = []
    _usado = 0
    # Primeiro paragrafo sempre entra (contexto da pagina).
    if _paragrafos:
        _primeiro = _paragrafos[0]
        if len(_primeiro) <= 600:
            _saida.append(_primeiro)
            _usado += len(_primeiro)
    for _pts, _i, _f in _pontos:
        if _usado + len(_f) + 1 > max_chars:
            continue
        if _f in _saida:
            continue
        _saida.append(_f)
        _usado += len(_f) + 1
        if _usado >= max_chars:
            break
    return "\n".join(_saida)[:max_chars]


# ---------------------------------------------------------------------------
# Abrir pagina .onion
# ---------------------------------------------------------------------------

def _resolver_destino(destino):
    """Resolve `abrir <numero | URL .onion>` para uma URL .onion (ou erro)."""
    _d = (destino or "").strip()
    if not _d:
        return None, "Diga qual página abrir: `zeus darkweb abrir <número do resultado ou URL .onion>`."
    if _d.isdigit():
        _n = int(_d)
        if 1 <= _n <= len(ULTIMOS_RESULTADOS):
            return ULTIMOS_RESULTADOS[_n - 1]["url"], ""
        if not ULTIMOS_RESULTADOS:
            return None, ("Ainda não há resultados de busca nesta sessão. "
                          "Busque primeiro com `zeus darkweb <termo>` e depois "
                          "abra com `zeus darkweb abrir <número>`.")
        return None, ("Não há resultado número %d — a última busca trouxe %d "
                      "resultado(s). Use `zeus darkweb abrir <número>` de 1 a %d."
                      % (_n, len(ULTIMOS_RESULTADOS), len(ULTIMOS_RESULTADOS)))
    _url = _d if "://" in _d else "http://" + _d
    try:
        _p = urllib.parse.urlparse(_url)
    except Exception:
        return None, "Não entendi esse endereço .onion."
    if _p.scheme not in ("http", "https") or not (_p.hostname or "").endswith(".onion"):
        return None, ("Só abro páginas .onion. Para abrir um endereço, use "
                      "`zeus darkweb abrir <URL .onion>`.")
    return _url, ""


def abrir_pagina(destino, termo_busca="", buscar_via_tor=None, garantir_tor_fn=None):
    """Abre uma pagina .onion e traz o texto dela.

    Args:
        destino: numero do resultado da ultima busca ou URL .onion.
        termo_busca: termo da busca (opcional, prioriza trechos sobre ele).
        buscar_via_tor: injetavel para testes; (url) -> (status, url, html).
        garantir_tor_fn: injetavel para testes; () -> (ok, mensagem).

    Returns:
        {"ok": True, "titulo", "url", "resumo", "texto_tamanho"} ou
        {"ok": False, "erro": mensagem amigavel, "recusado": bool}.
        Nunca levanta erro.
    """
    _url, _erro = _resolver_destino(destino)
    if _erro:
        return {"ok": False, "erro": _erro, "recusado": False}
    _garantir = garantir_tor_fn or garantir_tor
    try:
        _ok_tor, _msg_tor = _garantir()
    except Exception as _e:
        _ok_tor, _msg_tor = False, str(_e)
    if not _ok_tor:
        return {
            "ok": False,
            "erro": ("%s\n\nEnquanto isso, você pode buscar endereços com "
                     "`zeus darkweb <termo>` — a busca usa o índice Ahmia e "
                     "não precisa do Tor." % _msg_tor),
            "recusado": False,
        }
    try:
        _fn = buscar_via_tor or _buscar_via_tor
        _status, _url_final, _html = _fn(_url)
    except Exception as _e:
        return {
            "ok": False,
            "erro": ("Não consegui abrir %s pelo Tor (%s). A página pode "
                     "estar fora do ar ou a rede Tor lenta agora. Tente de "
                     "novo mais tarde." % (_url, _e)),
            "recusado": False,
        }
    if _status and int(_status) >= 400:
        return {
            "ok": False,
            "erro": "A página respondeu com erro HTTP %s — ela pode estar fora do ar." % _status,
            "recusado": False,
        }
    _titulo, _texto = extrair_texto(_html)
    if not _texto.strip():
        return {
            "ok": False,
            "erro": "A página abriu, mas não trouxe texto legível (pode ser só imagens ou scripts).",
            "recusado": False,
        }
    _ilicita, _motivo = pagina_e_ilicita(_texto, _titulo)
    if _ilicita:
        return {
            "ok": False,
            "recusado": True,
            "erro": ("Não posso exibir o conteúdo desta página porque %s. "
                     "O Zeus não mostra nem resume páginas de comércio ilegal." % _motivo),
        }
    _resumo = resumir_texto_pagina(_texto, termo_busca or ULTIMO_TERMO_BUSCA)
    return {
        "ok": True,
        "titulo": _titulo or _url_final,
        "url": _url_final,
        "resumo": _resumo,
        "texto_tamanho": len(_texto),
    }


# ---------------------------------------------------------------------------
# Formatacao das respostas (resumo primeiro, padrao de clareza do Zeus)
# ---------------------------------------------------------------------------

def formatar_resultados_busca(resposta):
    """Formata o dict de buscar_darkweb em texto pronto para o chat."""
    if not isinstance(resposta, dict) or not resposta.get("ok"):
        return "❌ %s" % ((resposta or {}).get("erro") or "Busca indisponível.")
    _res = resposta.get("resultados") or []
    _via = " (via rede Tor)" if resposta.get("fonte") == "ahmia-tor" else ""
    _linhas = ["🕸️ Busca na dark web por “%s” — %d resultado(s) do índice Ahmia%s:"
               % (resposta.get("termo", ""), len(_res), _via)]
    for _i, _r in enumerate(_res, 1):
        _linhas.append("")
        _linhas.append("%d. %s" % (_i, _r.get("titulo") or "(sem título)"))
        _linhas.append("   %s" % _r.get("url", ""))
        if _r.get("descricao"):
            _linhas.append("   %s" % _r["descricao"][:300])
    if resposta.get("ocultos"):
        _linhas.append("")
        _linhas.append("⚠️ %d resultado(s) foram ocultados porque anunciavam "
                       "bens ou serviços ilegais." % resposta["ocultos"])
    _linhas.append("")
    _linhas.append("⚠️ São links .onion da dark web: alguns podem levar a "
                  "conteúdo ilegal ou perigoso. O Zeus só lista os endereços "
                  "— não abre, não baixa e não compra nada por conta própria.")
    _linhas.append("Para abrir um resultado e ver as informações dele, use: "
                  "`zeus darkweb abrir <número>`.")
    return "\n".join(_linhas)


def formatar_pagina_aberta(resposta):
    """Formata o dict de abrir_pagina em texto pronto para o chat."""
    if not isinstance(resposta, dict) or not resposta.get("ok"):
        return "❌ %s" % ((resposta or {}).get("erro") or "Não consegui abrir a página.")
    _linhas = ["🕸️ Página .onion aberta: %s" % resposta.get("titulo", "")]
    _linhas.append("%s" % resposta.get("url", ""))
    _linhas.append("")
    _linhas.append(resposta.get("resumo") or "(sem texto resumível)")
    _linhas.append("")
    _linhas.append("⚠️ Conteúdo da dark web: nem tudo que está lá é confiável "
                  "ou legal. O Zeus só trouxe o texto — não baixou arquivos, "
                  "não fez login e não comprou nada.")
    return "\n".join(_linhas)


# ---------------------------------------------------------------------------
# Testes (python3 agentes/zeus_darkweb.py)
# ---------------------------------------------------------------------------

_HTML_BUSCA_FAKE = """
<html><body>
<ul>
<li class="result">
<h4><a href="/redirect/?redirect_url=http%3A%2F%2Fexemploabc1234567.onion%2F">The Hidden Wiki</a></h4>
<p>Diretório de links .onion com guias e notícias.</p>
</li>
<li class="result">
<h4><a href="/redirect/?redirect_url=http%3A%2F%2Fjornalxyz9876543.onion%2F">Jornal Independente</a></h4>
<p>Notícias investigativas publicadas na dark web.</p>
</li>
<li class="result">
<h4><a href="/redirect/?redirect_url=http%3A%2F%2Fvendasilegal9999999.onion%2F">Buy cocaine online — best prices BTC</a></h4>
<p>Order cocaine, heroin and MDMA. Fast shipping, escrow accepted.</p>
</li>
<li class="result">
<h4><a href="/redirect/?redirect_url=http%3A%2F%2Fprivacidade1111111.onion%2F">Guia de Privacidade</a></h4>
<p>Ferramentas e tutoriais para navegar com privacidade.</p>
</li>
</ul>
</body></html>
"""

_HTML_HOME_FAKE = """
<html><body>
<form id="searchForm" class="autocomplete" action="/search/" method="get">
<input id="id_q" type="search" name="q" title="q">
<input type="hidden" name="ea706c" value="df5b5c">
<input type="submit" value="Search">
</form>
</body></html>
"""

_HTML_PAGINA_FAKE = """
<html><head><title>Guia de Privacidade</title>
<style>.x{display:none}</style>
<script>var segredo = 1;</script></head>
<body>
<h1>Guia de Privacidade</h1>
<p>A privacidade na internet protege a liberdade de expressão.</p>
<p>Use senhas fortes e autenticação em dois fatores para se proteger.</p>
<p>Este guia explica ferramentas de privacidade passo a passo.</p>
</body></html>
"""


def _teste_busca_fake():
    """Tor falha -> clearnet resolve: parser, filtro e cache de ultimos."""
    def _fake(url, tempo):
        if "/search/" in url:
            return _HTML_BUSCA_FAKE
        return _HTML_HOME_FAKE

    def _tor_falha(url, tempo):
        raise OSError("busca .onion falhou (simulado)")

    def _tor_ok():
        return True, "ok (simulado)"
    _r = buscar_darkweb("privacidade", limite=5, buscar_fn=_fake,
                        buscar_tor_fn=_tor_falha, garantir_tor_fn=_tor_ok)
    assert _r["ok"], _r
    assert _r.get("fonte") == "ahmia-clearnet", _r
    assert len(_r["resultados"]) == 3, _r["resultados"]  # 1 ilegal ocultado
    assert _r["ocultos"] == 1, _r
    assert _r["resultados"][0]["titulo"] == "The Hidden Wiki"
    assert _r["resultados"][0]["url"] == "http://exemploabc1234567.onion/"
    assert len(ULTIMOS_RESULTADOS) == 3
    return "busca fake: Tor falhou, clearnet resolveu (3 visíveis, 1 ocultado, fonte clearnet)"


def _teste_busca_fallback_tor():
    """Tor resolve PRIMEIRO: o clearnet nem chega a ser tentado."""
    _ordem = []

    def _falha_clearnet(url, tempo):
        _ordem.append("clearnet")
        raise OSError("Ahmia clearnet fora do ar (simulado)")

    def _tor_ok():
        return True, "ok (simulado)"

    def _fake_tor(url, tempo):
        _ordem.append("tor")
        if "/search/" in url:
            return _HTML_BUSCA_FAKE
        return _HTML_HOME_FAKE
    _r = buscar_darkweb("privacidade", limite=5, buscar_fn=_falha_clearnet,
                        buscar_tor_fn=_fake_tor, garantir_tor_fn=_tor_ok)
    assert _r["ok"], _r
    assert _r.get("fonte") == "ahmia-tor", _r
    assert len(_r["resultados"]) == 3, _r["resultados"]
    assert _r["ocultos"] == 1, _r
    assert len(ULTIMOS_RESULTADOS) == 3
    assert _ordem == ["tor", "tor"], _ordem  # home + busca, so via Tor
    _texto = formatar_resultados_busca(_r)
    assert "via rede Tor" in _texto
    return "Tor primeiro: clearnet nem tentado, .onion trouxe 3 resultados"


def _teste_busca_tor_falha_clearnet_resolve():
    """Tor falha -> clearnet resolve: ordem Tor primeiro, fallback clearnet."""
    _ordem = []

    def _fake_clearnet(url, tempo):
        _ordem.append("clearnet")
        if "/search/" in url:
            return _HTML_BUSCA_FAKE
        return _HTML_HOME_FAKE

    def _tor_falha(url, tempo):
        _ordem.append("tor")
        raise OSError("busca .onion falhou (simulado)")

    def _tor_ok():
        return True, "ok (simulado)"
    _r = buscar_darkweb("privacidade", limite=5, buscar_fn=_fake_clearnet,
                        buscar_tor_fn=_tor_falha, garantir_tor_fn=_tor_ok)
    assert _r["ok"], _r
    assert _r.get("fonte") == "ahmia-clearnet", _r
    assert len(_r["resultados"]) == 3, _r["resultados"]
    assert _ordem[:2] == ["tor", "tor"], _ordem
    assert "clearnet" in _ordem, _ordem
    return "Tor falhou, clearnet resolveu: ordem tor->clearnet, fonte clearnet"


def _teste_circuito_falha():
    """Disjuntor: falhou ha pouco -> responde na hora sem tentar de novo."""
    global _ULTIMA_FALHA_BUSCA
    _chamadas = []

    def _fake_ok(url, tempo):
        _chamadas.append(url)
        if "/search/" in url:
            return _HTML_BUSCA_FAKE
        return _HTML_HOME_FAKE

    def _tor_ok():
        _chamadas.append("tor-ok")
        return True, "ok (simulado)"
    # Falha recente (simulada): nada e chamado, erro imediato.
    _ULTIMA_FALHA_BUSCA = time.time()
    _r = buscar_darkweb("privacidade", buscar_fn=_fake_ok,
                        buscar_tor_fn=_fake_ok, garantir_tor_fn=_tor_ok)
    assert not _r.get("ok"), _r
    assert _chamadas == [], _chamadas
    assert "poucos minutos" in _r["erro"], _r
    # Falha antiga (> 5 min): fluxo normal, tudo e chamado e resolve.
    _ULTIMA_FALHA_BUSCA = time.time() - (CIRCUITO_FALHA_SEGUNDOS + 60)
    _r2 = buscar_darkweb("privacidade", buscar_fn=_fake_ok,
                         buscar_tor_fn=_fake_ok, garantir_tor_fn=_tor_ok)
    assert _r2["ok"], _r2
    assert _chamadas, _chamadas
    _ULTIMA_FALHA_BUSCA = 0.0
    return "disjuntor: falha recente responde na hora; falha antiga tenta de novo"


def _teste_teto_tempo():
    """Teto total: com budget de 8 s a busca desiste em ~8 s, nao em minutos.

    O budget precisa ser maior que o minimo de 5 s para entrar numa
    fase: com budget menor que isso, nada e tentado e a busca volta
    na hora (comportamento correto, mas nao testa o teto).
    """
    def _tor_ok():
        return True, "ok (simulado)"

    def _busca_lenta(url, tempo):
        # Respeita o timeout recebido (como um fetch real faria) e falha.
        time.sleep(min(tempo, 10))
        raise OSError("lento (simulado)")

    def _fake_tor(url, tempo):
        if "/search/" in url:
            return _busca_lenta(url, tempo)
        return _HTML_HOME_FAKE

    def _fake_clearnet(url, tempo):
        if "/search/" in url:
            return _busca_lenta(url, tempo)
        return _HTML_HOME_FAKE
    _inicio = time.time()
    _r = buscar_darkweb("privacidade", buscar_fn=_fake_clearnet,
                        buscar_tor_fn=_fake_tor, garantir_tor_fn=_tor_ok,
                        tempo_limite_total=8)
    _duracao = time.time() - _inicio
    assert not _r.get("ok"), _r
    assert 5 < _duracao < 12, _duracao
    return "teto de 8 s respeitado: busca desistiu em %.1f s" % _duracao


def _teste_busca_tudo_falha():
    """Clearnet falha + Tor indisponivel -> erro amigavel, sem levantar erro."""
    def _falha(url, tempo):
        raise OSError("tudo fora do ar (simulado)")

    def _tor_nao():
        return False, "Tor indisponível (simulado)"
    _r = buscar_darkweb("privacidade", buscar_fn=_falha,
                        buscar_tor_fn=_falha, garantir_tor_fn=_tor_nao)
    assert not _r.get("ok"), _r
    assert "nem pela internet normal" in _r["erro"] and "rede Tor" in _r["erro"], _r
    assert ULTIMOS_RESULTADOS == []
    return "tudo falha: erro amigável citando os dois caminhos, cache limpo"


def _teste_busca_tor_falha():
    """Clearnet falha + Tor sobe mas a busca .onion falha -> erro amigavel."""
    def _falha(url, tempo):
        raise OSError("falha (simulado)")

    def _tor_ok():
        return True, "ok (simulado)"
    _r = buscar_darkweb("privacidade", buscar_fn=_falha,
                        buscar_tor_fn=_falha, garantir_tor_fn=_tor_ok)
    assert not _r.get("ok"), _r
    return "Tor sobe mas busca .onion falha: erro amigável"


def _teste_filtro():
    assert _contem_termo_grave("site com child porn videos")
    assert _contem_termo_grave("Pornografia infantil aqui")
    assert not _contem_termo_grave("Guia de privacidade e jornalismo")
    assert _parece_comercio_ilegal("Buy cocaine online, best prices, BTC accepted")
    assert _parece_comercio_ilegal("Passaporte falso à venda, pague em bitcoin")
    # Termo ilegal sem sinal de comercio (ex.: noticia) NAO e filtrado.
    assert not _parece_comercio_ilegal("Reportagem sobre o tráfico de drogas na fronteira")
    assert not _parece_comercio_ilegal("Guia de privacidade")
    _v, _o = filtrar_resultados([
        {"titulo": "Buy guns for sale", "url": "http://a.onion/", "descricao": "Rifles, price in BTC"},
        {"titulo": "Blog de tecnologia", "url": "http://b.onion/", "descricao": "Tutoriais"},
    ])
    assert len(_v) == 1 and _o == 1, (_v, _o)
    _ilicita, _motivo = pagina_e_ilicita("Compre heroína aqui, preço em bitcoin, entrega rápida", "Loja")
    assert _ilicita and _motivo
    _ilicita, _ = pagina_e_ilicita("Notícias sobre privacidade e liberdade na internet.", "Jornal")
    assert not _ilicita
    return "filtro: graves, comércio ilegal, notícias passam"


def _teste_extracao_resumo():
    _titulo, _texto = extrair_texto(_HTML_PAGINA_FAKE)
    assert _titulo == "Guia de Privacidade", _titulo
    assert "segredo" not in _texto and "display:none" not in _texto
    assert "privacidade na internet" in _texto.lower()
    _resumo = resumir_texto_pagina(_texto, termo="privacidade")
    assert "privacidade" in _resumo.lower()
    assert len(_resumo) <= 3000
    return "extração e resumo: script/style fora, termo priorizado"


def _teste_socks5_mock():
    """Servidor SOCKS5 simulado em localhost + HTTP fake: testa o fetch via Tor."""
    import threading as _th

    _html = _HTML_PAGINA_FAKE.encode("utf-8")
    _resposta_http = (
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
        b"Content-Length: " + str(len(_html)).encode() + b"\r\nConnection: close\r\n\r\n" + _html
    )
    _srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    _srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    _srv.bind(("127.0.0.1", 0))
    _porta = _srv.getsockname()[1]
    _srv.listen(1)
    _srv.settimeout(10)

    def _atender():
        try:
            _c, _ = _srv.accept()
            _c.settimeout(10)
            _c.recv(3)  # saudacao SOCKS5
            _c.sendall(b"\x05\x00")
            _req = _c.recv(1024)  # CONNECT
            assert _req[0] == 5 and _req[1] == 1 and _req[3] == 3, _req
            _c.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50")
            _pedido = b""
            while b"\r\n\r\n" not in _pedido:
                _pedido += _c.recv(4096)
            assert b"GET /pagina" in _pedido, _pedido
            _c.sendall(_resposta_http)
            _c.close()
        except Exception:
            pass
        finally:
            try:
                _srv.close()
            except Exception:
                pass

    _t = _th.Thread(target=_atender, daemon=True)
    _t.start()
    global TOR_SOCKS_PORT
    _porta_antiga = TOR_SOCKS_PORT
    TOR_SOCKS_PORT = _porta
    try:
        _status, _url, _html2 = _buscar_via_tor("http://testeabc1234567.onion/pagina", tempo_limite=10)
        assert _status == 200, _status
        assert "Guia de Privacidade" in _html2
        return "SOCKS5 mock: CONNECT + HTTP via proxy funcionam"
    finally:
        TOR_SOCKS_PORT = _porta_antiga
        _t.join(timeout=5)


def _teste_busca_tor_socks_mock():
    """Busca .onion via Tor DE VERDADE (SOCKS5 simulado): Tor primeiro.

    Usa o transporte real do modulo (_buscar_html_via_tor), nao uma
    funcao injetada: o servidor SOCKS simulado responde a home e a
    busca do Ahmia .onion. O clearnet nao deve nem ser tentado.
    """
    import threading as _th

    _html_home = _HTML_HOME_FAKE.encode("utf-8")
    _html_busca = _HTML_BUSCA_FAKE.encode("utf-8")
    _chamadas_clearnet = []
    _srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    _srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    _srv.bind(("127.0.0.1", 0))
    _porta = _srv.getsockname()[1]
    _srv.listen(5)
    _srv.settimeout(15)

    def _ler_exato_mock(_c, _n):
        _d = b""
        while len(_d) < _n:
            _p = _c.recv(_n - len(_d))
            if not _p:
                break
            _d += _p
        return _d

    def _atender():
        # Duas conexoes: home .onion e busca .onion.
        for _ in range(2):
            try:
                _c, _ = _srv.accept()
            except Exception:
                return
            _c.settimeout(15)
            try:
                _ler_exato_mock(_c, 3)  # saudacao SOCKS5
                _c.sendall(b"\x05\x00")
                _cab = _ler_exato_mock(_c, 4)  # VER CMD RSV ATYP
                _n = 0
                if _cab[3] == 3:
                    _n = _ler_exato_mock(_c, 1)[0]
                elif _cab[3] == 1:
                    _n = 4
                elif _cab[3] == 4:
                    _n = 16
                _ler_exato_mock(_c, _n + 2)
                _c.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50")
                _pedido = b""
                while b"\r\n\r\n" not in _pedido:
                    _pedido += _c.recv(4096)
                _corpo = _html_busca if b"/search/" in _pedido else _html_home
                _c.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                    b"Content-Length: " + str(len(_corpo)).encode()
                    + b"\r\nConnection: close\r\n\r\n" + _corpo)
                _c.close()
            except Exception:
                try:
                    _c.close()
                except Exception:
                    pass
        try:
            _srv.close()
        except Exception:
            pass

    _t = _th.Thread(target=_atender, daemon=True)
    _t.start()

    def _tor_ok():
        return True, "ok (simulado)"

    def _falha_clearnet(url, tempo):
        _chamadas_clearnet.append(url)
        raise OSError("clearnet não deve ser tentado (simulado)")

    global TOR_SOCKS_PORT
    _porta_antiga = TOR_SOCKS_PORT
    TOR_SOCKS_PORT = _porta
    try:
        _r = buscar_darkweb("privacidade", limite=5, buscar_fn=_falha_clearnet,
                            garantir_tor_fn=_tor_ok)
        assert _r["ok"], _r
        assert _r.get("fonte") == "ahmia-tor", _r
        assert len(_r["resultados"]) == 3, _r["resultados"]
        assert _r["ocultos"] == 1, _r
        assert _chamadas_clearnet == [], _chamadas_clearnet
        return "SOCKS mock: busca .onion real via Tor, 3 resultados, clearnet nem tentado"
    finally:
        TOR_SOCKS_PORT = _porta_antiga
        _t.join(timeout=5)


def _teste_abrir_resolucao():
    """Resolucao de numero/URL e recusa de pagina ilicita (sem rede Tor)."""
    def _fake_busca(url, tempo):
        return _HTML_HOME_FAKE if "/search/" not in url else _HTML_BUSCA_FAKE
    _r = buscar_darkweb("privacidade", buscar_fn=_fake_busca)
    assert _r["ok"] and len(ULTIMOS_RESULTADOS) == 3

    def _tor_ok():
        return True, "ok"

    def _fetch_ok(url):
        return 200, url, _HTML_PAGINA_FAKE

    _ab = abrir_pagina("1", termo_busca="privacidade",
                       buscar_via_tor=_fetch_ok, garantir_tor_fn=_tor_ok)
    assert _ab["ok"], _ab
    assert "privacidade" in _ab["resumo"].lower()
    assert _ab["url"].startswith("http://exemploabc1234567.onion")

    _ab2 = abrir_pagina("99", buscar_via_tor=_fetch_ok, garantir_tor_fn=_tor_ok)
    assert not _ab2["ok"] and "99" in _ab2["erro"]

    _ab3 = abrir_pagina("https://example.com/pagina",
                        buscar_via_tor=_fetch_ok, garantir_tor_fn=_tor_ok)
    assert not _ab3["ok"] and ".onion" in _ab3["erro"]

    def _fetch_ilicita(url):
        return 200, url, ("<html><body><h1>Loja</h1><p>Compre cocaína e heroína "
                          "aqui, preço em bitcoin, entrega rápida.</p></body></html>")
    _ab4 = abrir_pagina("http://lojailegal1234567.onion/",
                        buscar_via_tor=_fetch_ilicita, garantir_tor_fn=_tor_ok)
    assert not _ab4["ok"] and _ab4.get("recusado"), _ab4
    return "abrir: número, URL, erro 99, não-.onion, página ilícita recusada"


def _teste_tor_ausente():
    """Sem binario tor no sandbox: garantir_tor falha com mensagem amigavel."""
    if shutil.which("tor"):
        return "tor presente neste ambiente — teste de ausência pulado"
    _ok, _msg = garantir_tor(timeout_bootstrap=5)
    assert not _ok and "tor" in _msg.lower()
    return "tor ausente: falha amigável, sem quebrar"


def _teste_ahmia_real():
    """Tentativa real (benigna) no Ahmia clearnet. Pode falhar: vira 'pulado'.

    Estado em 2026-12-06: a home responde (200 em ~1 s), mas /search/
    devolve HTTP 504 apos ~31-35 s (backend de busca fora do ar). Com a
    revisao de velocidade, o clearnet aborta em ~20 s e o Tor falha
    rapido sem o binario neste ambiente -- esperado ate la.
    """
    try:
        _r = buscar_darkweb("privacy", limite=2)
    except Exception as _e:  # nunca deve levantar, mas garante o teste
        return "ahmia real: erro inesperado (%s) — tratado como pulado" % _e
    if not _r.get("ok"):
        return "ahmia real: indisponível neste ambiente (504 do backend) — pulado"
    return "ahmia real: %d resultado(s) para 'privacy' via %s" % (
        len(_r.get("resultados") or []), _r.get("fonte"))


def _teste_ahmia_tor_real():
    """Tentativa real no Ahmia .onion via Tor. So roda se o Tor ja estiver
    em execucao (nao tenta subir o daemon aqui: o bootstrap e lento e
    pode ser bloqueado neste ambiente)."""
    if not _tor_esta_rodando():
        return "ahmia .onion via Tor: Tor nao esta rodando neste ambiente — pulado"
    try:
        _html = _buscar_no_ahmia("privacy", _buscar_html_via_tor,
                                 AHMIA_ONION_BASE, AHMIA_ONION_BUSCA,
                                 60, TEMPO_LIMITE_BUSCA_TOR, 1)
    except Exception as _e:
        return "ahmia .onion via Tor: falhou (%s) — pulado" % _e
    _parser = _ParserResultadosAhmia()
    _parser.feed(_html)
    return "ahmia .onion via Tor: %d resultado(s) para 'privacy'" % len(_parser.resultados)


if __name__ == "__main__":
    _testes = [
        ("busca fake (Tor falha, clearnet resolve)", _teste_busca_fake),
        ("busca Tor primeiro (mock)", _teste_busca_fallback_tor),
        ("busca Tor falha, clearnet resolve", _teste_busca_tor_falha_clearnet_resolve),
        ("disjuntor de falha recente", _teste_circuito_falha),
        ("teto total de tempo", _teste_teto_tempo),
        ("busca tudo falha (erro amigável)", _teste_busca_tudo_falha),
        ("busca Tor sobe mas .onion falha", _teste_busca_tor_falha),
        ("filtro de conteúdo ilegal", _teste_filtro),
        ("extração de texto + resumo", _teste_extracao_resumo),
        ("SOCKS5 mock + fetch via Tor", _teste_socks5_mock),
        ("busca .onion via Tor (SOCKS mock)", _teste_busca_tor_socks_mock),
        ("abrir: resolução e recusa", _teste_abrir_resolucao),
        ("tor ausente (falha amigável)", _teste_tor_ausente),
        ("ahmia real (pode pular)", _teste_ahmia_real),
        ("ahmia .onion via Tor real (pode pular)", _teste_ahmia_tor_real),
    ]
    _passaram = 0
    for _nome, _fn in _testes:
        try:
            _resetar_circuito_busca()
            _detalhe = _fn()
            print("PASS  %s — %s" % (_nome, _detalhe))
            _passaram += 1
        except AssertionError as _e:
            print("FAIL  %s — %s" % (_nome, _e))
        except Exception as _e:
            print("ERRO  %s — %s: %s" % (_nome, type(_e).__name__, _e))
    print("%d/%d testes passaram" % (_passaram, len(_testes)))
    raise SystemExit(0 if _passaram == len(_testes) else 1)
