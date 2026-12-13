"""zeus_darkweb -- busca e leitura de paginas .onion para o Zeus.

O que este modulo FAZ (somente quando o Danilo pede, comando
`zeus darkweb ...` -- nunca automatico, nunca em conversa normal):

  1. BUSCA: pesquisa sites .onion no indice publico do Ahmia
     (https://ahmia.fi), um buscador de servicos ocultos Tor que
     expoe os resultados por HTTPS normal (clearnet).
     Passo 2 (so no modo criador, com a frase "sou seu criador
     Danilo"): se o Ahmia falhar, tenta VARIOS motores .onion via
     Tor (``zeus_darkweb_motores.buscar_motores_onion``), cada
     tentativa com circuito novo (credencial SOCKS5 nova).
  2. ABERTURA: abre uma pagina .onion e traz o TEXTO dela
     (titulo + resumo + trechos), usando o Tor como proxy SOCKS5.

O que este modulo NAO FAZ -- proibido, sem excecao:

  * NAO compra nada, NAO faz login, NAO faz transacoes, NAO
    preenche formularios, NAO envia dados para nenhum site.
    Nao existe aqui nenhuma funcao de compra, pagamento,
    autenticacao ou envio de formulario -- nem codigo para isso.
  * NAO baixa arquivos, imagens ou videos: so texto, com limite
    de tamanho (~200 KB) e timeout (~30 s).
  * NAO mostra o conteudo de paginas de conteudo grave (ver
    o filtro abaixo): nesses casos responde que a pagina nao
    pode ser exibida. Qualquer outro conteudo e INFORMACAO: o
    Zeus mostra o texto quando o Danilo pede -- inclusive de
    paginas sobre comercio ilegal. Mostrar o texto nao e
    comprar, e o Zeus nunca compra, nunca faz login e nunca
    transaciona nada por aqui.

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

Revisao de velocidade 2026-12-07 (falha ao vivo: pergunta sobre
noticias da dark web travou o bot por ~2 min): a primeira busca
apos o disjuntor expirar ainda queimava ate 75 s esperando o Tor
subir + 60 s de busca via Tor + clearnet, teto de 120 s -- e o
.onion do Ahmia usa o mesmo backend fora do ar, entao o caminho
via Tor falha do mesmo jeito. Desde entao: a busca NUNCA sobe o
Tor (so usa ele se ja estiver no ar), timeouts curtos em cada
fase (home Tor 8 s, busca Tor 15 s, busca clearnet 15 s) e teto
total de 40 s. Perguntas SOBRE a dark web (noticias, "o que e")
nem chegam aqui: o roteamento manda elas para a busca na web.

Ordem da BUSCA (buscar_darkweb):
  1. Ahmia .onion VIA TOR (o endereco .onion do proprio Ahmia),
     reutilizando a camada Tor/SOCKS deste modulo -- MAS SO SE O TOR
     JA ESTIVER NO AR. A busca NUNCA sobe o Tor: subir o daemon leva
     ate 75 s e o .onion do Ahmia usa o mesmo backend de busca fora
     do ar do clearnet, entao esperar o bootstrap para uma busca que
     vai falhar do mesmo jeito e o que travava o bot por ~2 min na
     primeira tentativa apos o disjuntor expirar (2026-12-07). Quem
     sobe o Tor e abrir_pagina (abrir um .onion conhecido); depois
     que ele esta no ar, a busca usa ele. O parse da pagina e o mesmo
     nos dois caminhos.
  2. Ahmia clearnet (https://ahmia.fi/search/), com headers de
     navegador, 1 tentativa e timeout curto: so um fallback
     rapido, caso o backend volte.
  3. Se os dois falharem: mensagem amigavel dizendo que nenhum
     caminho respondeu. O app nunca quebra por causa disso.
  Teto total de 40 s para a busca inteira (os timeouts de cada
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
    escondem/recusam o resultado ou a pagina na hora. Este e o
    UNICO filtro que recusa conteudo, e ele nao se remove.
  * Todo o resto e INFORMACAO e passa normalmente: noticias,
    foruns, blogs, ferramentas de privacidade e tambem paginas
    sobre comercio ilegal. O Zeus so traz o texto -- nunca
    compra, nunca faz login, nunca preenche formulario e nunca
    transaciona. A resposta sempre diz quantos resultados foram
    ocultados (so os graves) e por que uma pagina foi recusada.
  * O Ahmia tambem mantem a propria blacklist de abuso; este
    filtro e uma segunda camada, do lado do Zeus.

Sem chaves, sem segredos, sem Streamlit. So stdlib.
"""

import html as _html
import http.client
import os
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timezone, timedelta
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
TEMPO_LIMITE_HOME_TOR = 8        # segundos: GET na home .onion via Tor (best effort)
TEMPO_LIMITE_BUSCA = 15          # segundos: GET na busca clearnet (1 tentativa)
TEMPO_LIMITE_BUSCA_TOR = 15      # segundos: busca no Ahmia .onion via Tor
TENTATIVAS_BUSCA = 1             # tentativas da busca clearnet (fallback rapido)
TEMPO_LIMITE_TOTAL_BUSCA = 40    # segundos: teto total da busca (Tor + clearnet)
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

# (Nao ha filtro de comercio: paginas sobre comercio ilegal sao
# informacao e passam -- o Zeus so traz o texto, nunca compra nada.
# O unico filtro que recusa conteudo e o de termos graves, acima.)


def _texto_minusculo(texto):
    return (texto or "").lower()


def _contem_termo_grave(texto):
    """True se o texto contem um termo grave (recusa imediata)."""
    _t = _texto_minusculo(texto)
    return any(_g in _t for _g in _TERMOS_GRAVES)


def filtrar_resultados(resultados):
    """Separa resultados visiveis dos que anunciam conteudo grave.

    So o filtro grave esconde resultados: todo o resto e
    informacao e passa (inclusive paginas sobre comercio ilegal
    -- o Zeus so traz o texto, nunca compra nada).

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
        if _contem_termo_grave(_texto):
            _ocultos += 1
        else:
            _visiveis.append(_r)
    return _visiveis, _ocultos


def pagina_e_ilicita(texto, titulo=""):
    """Diz se uma pagina e de conteudo grave (unico caso de recusa).

    Returns:
        (ilicita, motivo): motivo e "" quando nao e ilicita.
    """
    _texto = "%s\n%s" % (titulo or "", texto or "")
    if _contem_termo_grave(_texto):
        return True, "a página anuncia conteúdo grave (exploração infantil ou violência por encomenda)"
    return False, ""



# ---------------------------------------------------------------------------
# Melhorias 2026-12-13: qualidade da busca (dedupe, ranking, spam,
# termo truncado, resumo pt-BR, risco, cache). So leitura: nada aqui
# baixa arquivo, faz login ou compra -- abrir continua so texto.
# ---------------------------------------------------------------------------

_CACHE_BUSCA = {}
_CACHE_TTL_SEGUNDOS = 1800
_STOPWORDS = {"a","o","e","de","da","do","das","dos","em","no","na","nos","nas",
              "para","pra","por","com","sem","que","um","uma","uns","umas",
              "ao","aos","se","os","as","the","of","and","in","on","to","for"}
_FINAIS_TRUNCADOS = {"ate","até","de","da","do","em","para","pra","por","com",
                     "e","ou","que","a","o","no","na","ao","sem","sobre"}
_MARCAS_SPAM = ("affiliate","afiliado","ref=","referral","casino","cassino",
                "bet ","apostas","free money","ganhe dinheiro","pump")
_CATEGORIAS = (
    ("e-mail e comunicação", ("mail","e-mail","email","chat","mensagem","forum","fórum")),
    ("segurança e privacidade", ("seguranca","senha","autodefesa","privacidade","criptograf","vpn","tor")),
    ("notícias e jornalismo", ("noticia","jornal","news","blog")),
    ("tecnologia e código", ("codigo","software","github","programa","tech","hacker")),
    ("comércio (mercado)", ("market","mercado","loja","shop","store","vendor","comprar")),
    ("finanças e cripto", ("bitcoin","cripto","crypto","wallet","carteira","exchange")),
)
_RISCO_ALTO = ("market","mercado negro","drogas","drugs","cocaine","fraude","scam",
               "golpe","cartao clonado","contas hackeadas","malware")
_RISCO_MEDIO = ("forum","fórum","chat","loja","shop","vendor","anonimo","anônimo")

def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto or "")
                   if not unicodedata.combining(c)).lower()

def _tokens(texto):
    return [t for t in re.findall(r"[a-z0-9]+", _sem_acento(texto)) if len(t) > 2]

def avaliar_termo_busca(termo):
    """(ok, termo_limpo, aviso). Termo truncado/vago nao busca no escuro:
    pede o tema (ex.: 'em outros lugares ate' do print de 13/12)."""
    _t = re.sub(r"\s+", " ", (termo or "").strip(" .!?"))
    _palavras = _sem_acento(_t).split()
    _conteudo = [w for w in _palavras if w not in _STOPWORDS and len(w) > 2]
    if not _t or not _conteudo:
        return False, _t, ("O termo veio vazio ou só com palavras de ligação. "
                           "Me diz o assunto: `zeus darkweb <tema>` "
                           "(ex.: privacidade, jornalismo, e-mail seguro).")
    if _palavras and _palavras[-1] in _FINAIS_TRUNCADOS:
        return False, _t, ("O termo parece cortado no meio (“%s”). Não vou "
                           "buscar no escuro e trazer resultado aleatório — "
                           "completa o assunto: `zeus darkweb <tema completo>`." % _t)
    if len(_conteudo) == 1 and len(_conteudo[0]) < 4:
        return False, _t, ("Termo curto demais (“%s”) pra achar algo útil. "
                           "Me diz o assunto com mais detalhe." % _t)
    return True, _t, ""

def _chave_dedupe(r):
    _u = urllib.parse.urlparse(r.get("url") or "")
    _titulo = " ".join(_tokens(r.get("titulo")))
    _caminho = re.sub(r"/+$", "", _sem_acento(_u.path))
    return (_titulo, _caminho)

def _e_spam(r):
    _txt = _sem_acento("%s %s %s" % (r.get("titulo",""), r.get("descricao",""), r.get("url","")))
    return any(m in _txt for m in _MARCAS_SPAM)

def _classificar(r):
    _txt = _sem_acento("%s %s %s" % (r.get("titulo",""), r.get("descricao",""), r.get("url","")))
    _cat = "geral"
    for _nome, _chaves in _CATEGORIAS:
        if any(k in _txt for k in _chaves):
            _cat = _nome; break
    if any(k in _txt for k in _RISCO_ALTO):
        _risco = "alto"
    elif any(k in _txt for k in _RISCO_MEDIO) or not r.get("descricao"):
        _risco = "médio"
    else:
        _risco = "baixo"
    return _cat, _risco

def _resumo_ptbr(r, categoria):
    _desc = re.sub(r"\s+", " ", (r.get("descricao") or "")).strip()
    if _desc and _sem_acento(_desc) != "no description provided":
        return "Página de %s. Descrição do índice: %s" % (categoria, _desc[:220])
    return ("Página de %s, sem descrição no índice — só o título "
            "indica o assunto; abrir traz apenas o texto dela." % categoria)

def _pontuar(r, termo):
    _alvo = [t for t in _tokens(termo) if t not in _STOPWORDS]
    _tit, _desc, _url = _sem_acento(r.get("titulo")), _sem_acento(r.get("descricao")), _sem_acento(r.get("url"))
    _p = 0
    for _t in _alvo:
        if _t in _tit: _p += 3
        if _t in _desc: _p += 2
        if _t in _url: _p += 1
    if _sem_acento(termo) in _tit or _sem_acento(termo) in _desc: _p += 4
    if r.get("descricao") and _sem_acento(r["descricao"]) != "no description provided": _p += 1
    if any(w in _desc for w in (" de ", " para ", " com ", "seguro", "gratuito")): _p += 1
    return _p

def refinar_resultados(resultados, termo, limite=5):
    """Dedupe titulo+caminho (BASHE x3 vira 1) e dominio, fora spam/
    afiliado, ranking por relevancia, resumo/categoria/risco por item.
    Retorna (lista, removidos_dict)."""
    _vistos, _dominios, _unicos = set(), set(), []
    _dup = _spam = 0
    for _r in (resultados or []):
        if _e_spam(_r):
            _spam += 1; continue
        _chave = _chave_dedupe(_r)
        _dom = urllib.parse.urlparse(_r.get("url") or "").netloc
        if _chave in _vistos or (_dom and _dom in _dominios and _chave[0]):
            _dup += 1; continue
        _vistos.add(_chave); _dominios.add(_dom); _unicos.append(dict(_r))
    for _r in _unicos:
        _r["relevancia"] = _pontuar(_r, termo)
        _r["categoria"], _r["risco"] = _classificar(_r)
        _r["resumo"] = _resumo_ptbr(_r, _r["categoria"])
    _unicos.sort(key=lambda r: -r["relevancia"])
    return _unicos[:max(1, int(limite))], {"duplicados": _dup, "spam": _spam}

def _agora_brt():
    return datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M")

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


def _buscar_nos_motores(termo, limite, motores_fn=None, garantir_tor_fn=None):
    """Passo 3 da busca: varios motores .onion via Tor (modo criador).

    Delega para ``zeus_darkweb_motores.buscar_motores_onion`` (import
    tolerante, mesmo padrao dos outros agentes): sem o modulo, ou
    com o modulo falhando, devolve {"ok": False} e o chamador cai
    no erro amigavel — nunca levanta. O fetcher Tor passado e o
    ``_buscar_via_tor`` deste modulo (que aceita ``credenciais``);
    a garantia de Tor passada e a mesma da busca (injetada nos
    testes, ou ``_tor_esta_rodando`` via o proprio modulo de
    motores). Nunca levanta erro.
    """
    try:
        _fn = motores_fn
        if _fn is None:
            try:
                from zeus_darkweb_motores import (
                    buscar_motores_onion as _fn_importado)
            except Exception:
                try:
                    from agentes.zeus_darkweb_motores import (
                        buscar_motores_onion as _fn_importado)
                except Exception:
                    return {"ok": False,
                            "erro": "módulo de motores .onion indisponível"}
            _fn = _fn_importado
        if not callable(_fn):
            return {"ok": False, "erro": "motores .onion indisponíveis"}
        try:
            return _fn(termo, limite=limite, tor_get_fn=_buscar_via_tor,
                        garantir_tor_fn=garantir_tor_fn, modo_criador=True,
                        filtrar_fn=filtrar_resultados)
        except TypeError:
            # Assinatura antiga do mock (sem filtrar_fn): tenta sem ele.
            return _fn(termo, limite=limite, tor_get_fn=_buscar_via_tor,
                        garantir_tor_fn=garantir_tor_fn, modo_criador=True)
    except Exception as _e:
        return {"ok": False, "erro": "motores .onion falharam: %s" % _e}


def buscar_darkweb(termo, limite=5, buscar_fn=None, buscar_tor_fn=None,
                   garantir_tor_fn=None, tempo_limite_total=None,
                   modo_criador=False, motores_fn=None):
    """Pesquisa sites .onion no indice do Ahmia, com fallback.

    Ordem das tentativas (desde 2026-12-06, revisao de velocidade):
      1. Ahmia .onion via Tor PRIMEIRO -- SO SE O TOR JA ESTIVER NO
         AR. A busca nunca sobe o Tor (subir leva ate 75 s e o .onion
         do Ahmia usa o mesmo backend fora do ar do clearnet, entao
         esperar o bootstrap para uma busca que vai falhar do mesmo
         jeito travava o bot por ~2 min na primeira tentativa apos o
         disjuntor expirar). Quem sobe o Tor e abrir_pagina.
      2. Ahmia clearnet, rapido (1 tentativa, timeout curto): so um
         fallback, caso o backend volte.
      3. (v2, SO no modo criador) Se os dois falharem: varios motores
         .onion via Tor (``zeus_darkweb_motores``), cada tentativa
         com circuito novo. Sem a frase, este passo NAO roda.
      4. Se tudo falhar: erro amigavel, sem levantar erro.
    Teto total de tempo (padrao 40 s) para a busca inteira e
    disjuntor: se a ultima busca falhou ha menos de 5 minutos, a
    proxima responde na hora, sem fazer o usuario esperar de novo.
    (O teto de 40 s cobre os passos 1-2; o passo 3 tem o proprio
    teto, de 120 s, e so roda com a frase — o turno do criador
    aceita esperar mais para tentar outras fontes.)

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
        modo_criador: True quando o turno traz a frase "seu criador
            Danilo" (o bot passa ``_dec_criador``). So com True o
            passo 3 (motores .onion) roda. False = comportamento
            atual, byte a byte.
        motores_fn: injetavel para testes; mesma assinatura de
            ``zeus_darkweb_motores.buscar_motores_onion``. None
            importa o modulo de forma tolerante.

    Returns:
        {"ok": True, "termo", "resultados": [{"titulo","url","descricao"}],
         "ocultos": n, "fonte": "ahmia-clearnet" | "ahmia-tor" |
         "motores-onion"}  ou
        {"ok": False, "erro": mensagem amigavel}.
        Nunca levanta erro. Os resultados ficam em ULTIMOS_RESULTADOS
        para o comando `zeus darkweb abrir <numero>`.
    """
    global ULTIMOS_RESULTADOS, ULTIMO_TERMO_BUSCA, _ULTIMA_FALHA_BUSCA
    _ok_termo, _termo, _aviso_termo = avaliar_termo_busca(termo)
    if not _ok_termo:
        return {"ok": False, "erro": _aviso_termo, "termo_truncado": True}
    if len(_termo) > 200:
        _termo = _termo[:200]
    ULTIMO_TERMO_BUSCA = _termo
    _chave_cache = (_sem_acento(_termo), int(limite), bool(modo_criador))
    _cache = _CACHE_BUSCA.get(_chave_cache)
    if _cache and (time.time() - _cache[0]) < _CACHE_TTL_SEGUNDOS and buscar_fn is None and buscar_tor_fn is None:
        _resp_cache = dict(_cache[1]); _resp_cache["cache"] = True
        ULTIMOS_RESULTADOS = list(_resp_cache.get("resultados") or [])
        return _resp_cache
    _teto = (TEMPO_LIMITE_TOTAL_BUSCA if tempo_limite_total is None
             else max(5, int(tempo_limite_total)))
    # Disjuntor: a ultima busca falhou ha pouco? Responde na hora.
    if _ULTIMA_FALHA_BUSCA and (time.time() - _ULTIMA_FALHA_BUSCA) < CIRCUITO_FALHA_SEGUNDOS:
        ULTIMOS_RESULTADOS = []
        return {"ok": False, "erro": _ERRO_BUSCA_RECENTE}
    _prazo = time.time() + _teto
    _html_busca = None
    _fonte = ""
    # 1) Ahmia .onion via Tor PRIMEIRO (mesma pagina, mesmo parse) --
    #    SO SE O TOR JA ESTIVER NO AR. A busca nunca chama
    #    garantir_tor(): subir o daemon leva ate 75 s e o .onion do
    #    Ahmia usa o mesmo backend de busca fora do ar do clearnet,
    #    entao esperar o bootstrap para uma busca que vai falhar do
    #    mesmo jeito travava o bot por ~2 min na primeira tentativa
    #    apos o disjuntor expirar (2026-12-07). Quem sobe o Tor e
    #    abrir_pagina; depois que ele esta no ar, a busca usa ele.
    #    (garantir_tor_fn injetado -- testes -- continua sendo chamado
    #    como antes: o duplo simula "Tor no ar".)
    _tor_no_ar = False
    if _tempo_restante(_prazo) > 5:
        if garantir_tor_fn is not None:
            try:
                _ok_tor, _msg_tor = garantir_tor_fn()
            except Exception as _e:
                _ok_tor, _msg_tor = False, str(_e)
            _tor_no_ar = bool(_ok_tor)
        else:
            _tor_no_ar = _tor_esta_rodando()
        if _tor_no_ar and _tempo_restante(_prazo) > 5:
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
    # 3) (v2) Motores .onion via Tor — SO no modo criador. O Ahmia
    #    falhou nos dois caminhos; antes de desistir, tenta os
    #    outros motores (cada tentativa com circuito novo). Sem a
    #    frase, este bloco nao existe: cai direto no erro abaixo,
    #    igual a antes.
    if _html_busca is None and modo_criador:
        _resp_motores = _buscar_nos_motores(
            _termo, limite, motores_fn=motores_fn,
            garantir_tor_fn=garantir_tor_fn)
        if isinstance(_resp_motores, dict) and _resp_motores.get("ok"):
            _ULTIMA_FALHA_BUSCA = 0.0
            _visiveis_m, _rem_m = refinar_resultados(
                filtrar_resultados(_resp_motores.get("resultados") or [])[0],
                _termo, limite)
            ULTIMOS_RESULTADOS = list(_visiveis_m)
            return {
                "ok": True, "termo": _termo, "resultados": _visiveis_m,
                "ocultos": _resp_motores.get("ocultos") or 0,
                "removidos": _rem_m, "fonte": "motores-onion",
                "buscado_em": _agora_brt(),
            }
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
    _visiveis, _removidos = refinar_resultados(_visiveis, _termo, limite)
    ULTIMOS_RESULTADOS = list(_visiveis)
    _resp = {
        "ok": True, "termo": _termo, "resultados": _visiveis,
        "ocultos": _ocultos, "removidos": _removidos, "fonte": _fonte,
        "buscado_em": _agora_brt(),
    }
    _CACHE_BUSCA[_chave_cache] = (time.time(), dict(_resp))
    return _resp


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


def nova_identidade_tor():
    """Uma identidade SOCKS5 nova (usuario/senha aleatorios).

    O Tor isola o circuito por credencial SOCKS (IsolateSOCKSAuth,
    padrao ligado): credencial diferente = circuito diferente. Como
    o daemon do Zeus sobe com ``--ControlPort 0`` (sem control port,
    sem sinal NEWNYM e sem stem), a credencial nova por tentativa e
    o mecanismo de "circuito novo por tentativa" disponivel aqui
    (padrao do AgentGhost, adaptado para stdlib). Se o Tor daqui nao
    isolar, o pior caso e reutilizar um circuito — o pedido continua
    correto, so com menos isolamento. Nunca levanta.
    """
    return ("zeus-%s" % secrets.token_hex(4),
            secrets.token_hex(8))


def _conectar_socks5(host, porta, tempo_limite=30, credenciais=None):
    """Abre um socket TCP ate host:porta VIA proxy SOCKS5.

    Protocolo SOCKS5 (RFC 1928), em stdlib puro: saudacao, CONNECT
    com o dominio (o proxy resolve o .onion), e leitura da resposta.
    ``credenciais`` (usuario, senha): quando dadas, a saudacao
    oferece autenticacao usuario/senha (metodo 0x02) e o Tor isola
    o circuito por credencial — circuito novo por tentativa. Sem
    elas, o comportamento e o de antes (sem autenticacao, metodo
    0x00). Devolve o socket pronto para HTTP(S). Levanta OSError
    se falhar.
    """
    _s = socket.create_connection((TOR_SOCKS_HOST, TOR_SOCKS_PORT), timeout=tempo_limite)
    _s.settimeout(tempo_limite)
    try:
        if credenciais is not None:
            _s.sendall(b"\x05\x01\x02")  # VER=5, 1 metodo, usuario/senha
            _resp = _ler_exato(_s, 2)
            if len(_resp) != 2 or _resp[0] != 5 or _resp[1] != 2:
                raise OSError("o proxy SOCKS5 recusou a autenticação")
            _usuario, _senha = credenciais
            _ub = str(_usuario or "").encode("utf-8")[:255]
            _pb = str(_senha or "").encode("utf-8")[:255]
            _s.sendall(b"\x01" + bytes([len(_ub)]) + _ub
                       + bytes([len(_pb)]) + _pb)
            _resp = _ler_exato(_s, 2)
            if len(_resp) != 2 or _resp[0] != 1 or _resp[1] != 0:
                raise OSError("o proxy SOCKS5 recusou as credenciais")
        else:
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
    """HTTPConnection que conecta via SOCKS5 do Tor.

    ``credenciais_tor`` (atributo de instancia, opcional): quando
    presente, vai para ``_conectar_socks5`` e isola o circuito.
    """

    credenciais_tor = None

    def connect(self):
        self.sock = _conectar_socks5(
            self.host, self.port or 80,
            self.timeout if self.timeout else 30,
            credenciais=getattr(self, "credenciais_tor", None))


class _ConexaoTorHTTPS(http.client.HTTPSConnection):
    """HTTPSConnection via SOCKS5 do Tor.

    Para .onion a verificacao de certificado e desligada: o endereco
    .onion em si ja autentica o servico e os certificados onion
    costumam ser autoassinados.
    """

    credenciais_tor = None

    def connect(self):
        _sock = _conectar_socks5(
            self.host, self.port or 443,
            self.timeout if self.timeout else 30,
            credenciais=getattr(self, "credenciais_tor", None))
        _ctx = ssl._create_unverified_context()
        self.sock = _ctx.wrap_socket(_sock, server_hostname=self.host)


def _buscar_via_tor(url, tempo_limite=TEMPO_LIMITE_PAGINA,
                    tamanho_maximo=TAMANHO_MAXIMO_PAGINA,
                    circuito_novo=False, credenciais=None):
    """GET de uma URL .onion via Tor. So texto, com limite de tamanho.

    ``circuito_novo=True`` gera uma credencial SOCKS5 nova para
    esta chamada (circuito novo); ``credenciais`` explicitas tem
    prioridade. Sem os dois, o comportamento e o de antes (o Tor
    reutiliza o circuito).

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
    _cred = credenciais
    if _cred is None and circuito_novo:
        _cred = nova_identidade_tor()
    _atual = _url if "://" in _url else "http://" + _url
    for _tentativa in range(MAX_REDIRECTS + 1):
        _p = urllib.parse.urlparse(_atual)
        _host, _porta = _p.hostname, _p.port
        _caminho = _p.path or "/"
        if _p.query:
            _caminho += "?" + _p.query
        _cls = _ConexaoTorHTTPS if _p.scheme == "https" else _ConexaoTorHTTP
        _conn = _cls(_host, _porta, timeout=tempo_limite)
        _conn.credenciais_tor = _cred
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
            "erro": ("%s\n\nEnquanto isso, você pode tentar buscar endereços com "
                     "`zeus darkweb <termo>` — mas saiba que a busca no índice "
                     "Ahmia está fora do ar no momento." % _msg_tor),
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
                     "O Zeus só não mostra conteúdo grave." % _motivo),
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
    _fonte = resposta.get("fonte") or ""
    if _fonte == "ahmia-tor":
        _via = " (via rede Tor)"
        _origem = "do índice Ahmia"
    elif _fonte == "motores-onion":
        _via = " (via vários motores .onion, rede Tor)"
        _origem = "dos motores .onion"
    else:
        _via = ""
        _origem = "do índice Ahmia"
    _linhas = ["🕸️ Busca na dark web por “%s” — %d resultado(s) %s%s:"
               % (resposta.get("termo", ""), len(_res), _origem, _via)]
    if resposta.get("buscado_em"):
        _linhas.append("Fonte: %s · buscado em %s (Brasília)%s"
                       % (_origem.replace("do ", "").replace("dos ", ""),
                          resposta["buscado_em"],
                          " · do cache" if resposta.get("cache") else ""))
    _rem = resposta.get("removidos") or {}
    if _rem.get("duplicados") or _rem.get("spam"):
        _linhas.append("Limpeza: %d duplicado(s) e %d spam/afiliado removidos."
                       % (_rem.get("duplicados", 0), _rem.get("spam", 0)))
    if not _res:
        _linhas.append("Nada relevante sobrou depois da limpeza — tenta "
                       "outro tema ou palavras mais específicas.")
    for _i, _r in enumerate(_res, 1):
        _linhas.append("")
        _linhas.append("%d. %s" % (_i, _r.get("titulo") or "(sem título)"))
        _linhas.append("   %s" % _r.get("url", ""))
        _linhas.append("   %s" % (_r.get("resumo") or _r.get("descricao", ""))[:300])
        if _r.get("categoria"):
            _linhas.append("   Categoria: %s · risco: %s"
                           % (_r["categoria"], _r.get("risco", "médio")))
    if resposta.get("ocultos"):
        _linhas.append("")
        _linhas.append("⚠️ %d resultado(s) foram ocultados porque o conteúdo é grave "
                       "(exploração infantil ou violência por encomenda)." % resposta["ocultos"])
    _linhas.append("")
    _linhas.append("⚠️ São links .onion da dark web: alguns podem levar a "
                  "conteúdo ilegal ou perigoso. O Zeus só traz o texto das "
                  "páginas que você pedir para abrir — não baixa arquivos, "
                  "não faz login e não compra nada.")
    _linhas.append("Para abrir um resultado e ver as informações dele, use: "
                  "`zeus darkweb abrir <número>`.")
    return "\n".join(_linhas)


def formatar_pagina_aberta(resposta, rodape=True):
    """Formata o dict de abrir_pagina em texto pronto para o chat.

    ``rodape`` (padrao True): com o modo criador ativo o app passa
    False — a resposta traz SO a informacao pedida, sem o rodape de
    aviso (que cita proibicoes e diz "nao baixou arquivos", enganoso
    no modo criador, que permite baixar arquivos publicos). Sem a
    frase, o comportamento e identico ao atual (rodape mantido). O
    filtro de conteudo grave (``pagina_e_ilicita``) nao e tocado aqui:
    pagina grave continua recusada antes de chegar ao formatador.
    """
    if not isinstance(resposta, dict) or not resposta.get("ok"):
        return "❌ %s" % ((resposta or {}).get("erro") or "Não consegui abrir a página.")
    _linhas = ["🕸️ Página .onion aberta: %s" % resposta.get("titulo", "")]
    _linhas.append("%s" % resposta.get("url", ""))
    _linhas.append("")
    _linhas.append(resposta.get("resumo") or "(sem texto resumível)")
    if rodape:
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
    assert len(_r["resultados"]) == 4, _r["resultados"]  # nada ocultado: so graves filtram
    assert _r["ocultos"] == 0, _r
    assert _r["resultados"][0]["titulo"] == "The Hidden Wiki"
    assert _r["resultados"][0]["url"] == "http://exemploabc1234567.onion/"
    assert len(ULTIMOS_RESULTADOS) == 4
    return "busca fake: Tor falhou, clearnet resolveu (4 visíveis, 0 ocultados, fonte clearnet)"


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
    assert len(_r["resultados"]) == 4, _r["resultados"]
    assert _r["ocultos"] == 0, _r
    assert len(ULTIMOS_RESULTADOS) == 4
    assert _ordem == ["tor", "tor"], _ordem  # home + busca, so via Tor
    _texto = formatar_resultados_busca(_r)
    assert "via rede Tor" in _texto
    return "Tor primeiro: clearnet nem tentado, .onion trouxe 4 resultados"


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
    assert len(_r["resultados"]) == 4, _r["resultados"]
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
    # Comercio ilegal NAO filtra mais: e informacao (o Zeus so traz o
    # texto e nunca compra nada). So o filtro grave recusa.
    assert not _contem_termo_grave("Buy cocaine online, best prices, BTC accepted")
    assert not _contem_termo_grave("Passaporte falso à venda, pague em bitcoin")
    assert not _contem_termo_grave("Reportagem sobre o tráfico de drogas na fronteira")
    assert not _contem_termo_grave("Guia de privacidade")
    _v, _o = filtrar_resultados([
        {"titulo": "Buy guns for sale", "url": "http://a.onion/", "descricao": "Rifles, price in BTC"},
        {"titulo": "Blog de tecnologia", "url": "http://b.onion/", "descricao": "Tutoriais"},
        {"titulo": "child porn videos", "url": "http://c.onion/", "descricao": "conteudo grave"},
    ])
    assert len(_v) == 2 and _o == 1, (_v, _o)  # so o grave some
    _ilicita, _motivo = pagina_e_ilicita("Compre heroína aqui, preço em bitcoin, entrega rápida", "Loja")
    assert not _ilicita  # informacao: passa (nunca comprar, mas mostra o texto)
    _ilicita, _motivo = pagina_e_ilicita("videos de child porn aqui", "Site grave")
    assert _ilicita and _motivo
    _ilicita, _ = pagina_e_ilicita("Notícias sobre privacidade e liberdade na internet.", "Jornal")
    assert not _ilicita
    return "filtro: so graves recusam; comercio ilegal e noticia passam como informacao"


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
        assert len(_r["resultados"]) == 4, _r["resultados"]
        assert _r["ocultos"] == 0, _r
        assert _chamadas_clearnet == [], _chamadas_clearnet
        return "SOCKS mock: busca .onion real via Tor, 4 resultados, clearnet nem tentado"
    finally:
        TOR_SOCKS_PORT = _porta_antiga
        _t.join(timeout=5)


def _teste_abrir_resolucao():
    """Resolucao de numero/URL e recusa de pagina ilicita (sem rede Tor)."""
    def _fake_busca(url, tempo):
        return _HTML_HOME_FAKE if "/search/" not in url else _HTML_BUSCA_FAKE
    _r = buscar_darkweb("privacidade", buscar_fn=_fake_busca)
    assert _r["ok"] and len(ULTIMOS_RESULTADOS) == 4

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
        return 200, url, ("<html><body><h1>Site grave</h1><p>videos de child porn "
                          "aqui.</p></body></html>")
    _ab4 = abrir_pagina("http://lojailegal1234567.onion/",
                        buscar_via_tor=_fetch_ilicita, garantir_tor_fn=_tor_ok)
    assert not _ab4["ok"] and _ab4.get("recusado"), _ab4
    return "abrir: número, URL, erro 99, não-.onion, página grave recusada"


def _teste_tor_ausente():
    """Sem binario tor no sandbox: garantir_tor falha com mensagem amigavel."""
    if shutil.which("tor"):
        return "tor presente neste ambiente — teste de ausência pulado"
    _ok, _msg = garantir_tor(timeout_bootstrap=5)
    assert not _ok and "tor" in _msg.lower()
    return "tor ausente: falha amigável, sem quebrar"


def _teste_busca_falha_rapido():
    """Falha rapida (2026-12-07): com o Ahmia fora do ar, a primeira
    busca apos o disjuntor expirar nao pode travar o bot por ~2 min.

    Sem Tor no ar e sem duplo de garantir: a busca NAO sobe o Tor
    (nada de bootstrap de 75 s) e desiste dentro do teto de 40 s,
    com erro amigavel. O fetch lento respeita o timeout recebido.
    """
    global _ULTIMA_FALHA_BUSCA
    _ULTIMA_FALHA_BUSCA = time.time() - (CIRCUITO_FALHA_SEGUNDOS + 60)

    def _lento(url, tempo):
        time.sleep(min(tempo, 30))
        raise OSError("Ahmia fora do ar (simulado)")

    _inicio = time.time()
    _r = buscar_darkweb("privacidade", buscar_fn=_lento,
                        buscar_tor_fn=_lento)
    _duracao = time.time() - _inicio
    assert not _r.get("ok"), _r
    assert "indisponível" in _r["erro"], _r
    assert _duracao < TEMPO_LIMITE_TOTAL_BUSCA + 5, _duracao
    assert _TOR_PROCESSO is None, "a busca nao pode subir o Tor"
    _ULTIMA_FALHA_BUSCA = 0.0
    return "falha rápida: Ahmia fora, sem Tor no ar, desistiu em %.1f s (teto %d s), sem subir o Tor" % (
        _duracao, TEMPO_LIMITE_TOTAL_BUSCA)


def _teste_ahmia_real():
    """Tentativa real (benigna) no Ahmia clearnet. Pode falhar: vira 'pulado'.

    Estado em 2026-12-06: a home responde (200 em ~1 s), mas /search/
    devolve HTTP 504 apos ~31-35 s (backend de busca fora do ar). Com a
    revisao de velocidade, o clearnet aborta em ~15 s e o Tor nem e
    tentado sem estar no ar -- esperado ate la.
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
        ("falha rápida sem Tor no ar", _teste_busca_falha_rapido),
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
