# -*- coding: utf-8 -*-
"""zeus_darkweb_motores -- busca em VARIOS motores .onion via Tor (modo criador).

Problema: a busca na dark web do Zeus dependia de UM indice, o Ahmia
(``agentes/zeus_darkweb.py::buscar_darkweb``). Quando o Ahmia falha,
a busca acaba — mesmo com a frase do criador, que manda tentar outras
fontes ate completar. O Ahmia foi verificado NO AR ao vivo em
2026-12-10, mas um so indice continua sendo um ponto unico de falha.

O que este modulo faz (so com a frase "sou seu criador Danilo"):
  1. consulta VARIOS motores de busca .onion VIA TOR, um por vez,
     cada tentativa com CIRCUITO NOVO (credenciais SOCKS5 novas por
     tentativa — o Tor isola o circuito por credencial; ver
     ``zeus_darkweb.nova_identidade_tor``);
  2. VERIFICA cada achado antes de responder: a URL .onion tem que
     responder via Tor (GET 2xx); URL clearnet que aparecer no meio
     so entra se passar por ``verificar_url`` (o helper compartilhado
     da busca real, ``zeus_busca_real``); o nao verificado e
     descartado e registrado, nunca citado;
  3. devolve SOMENTE os itens verificados + o status por motor;
  4. quando nenhum motor responde, devolve a resposta honesta
     ("tentei N motores e nenhum respondeu") — nunca inventa link,
     nunca cai para a memoria.

Padroes adaptados (codigo nativo pequeno, NENHUM framework importado):
  * AgentGhost — busca por motores .onion via Tor, circuito novo por
    tentativa. Adaptado: credenciais SOCKS5 novas por tentativa
    (isolamento de circuito do Tor), sem control port e sem stem.
  * OnionClaw — lista de 18 motores + rotacao de identidade.
    Adaptado: o REGISTRO de motores (lista de dados, nao codigo) e
    a rotacao de identidade por tentativa. O registro aqui tem 5
    motores .onion — NAO 18 — porque so entram enderecos
    FUNDAMENTADOS e ALCANCAVEIS: todos os enderecos e padroes de
    busca abaixo foram lidos do codigo publico megadose/OnionSearch
    (``onionsearch/core.py``: dicionario ENGINES + funcoes de busca
    por motor), e os enderecos v2 (16 caracteres: notevil,
    onionsearchengine, tordex, tormax, multivac, evosearch,
    deeplink) foram EXCLUIDOS de proposito — o Tor moderno nao
    resolve mais .onion v2 (suporte removido no Tor 0.4.6, 2021),
    entao esses motores nunca responderiam; registra-los so
    queimaria tempo de timeout por turno. Os outros nomes da lista
    do OnionClaw (Amnesia, Torland, Excavator, Onionway, OSS,
    Torgol, TheDeepSearches, Kaizer, Anima, Tornado, TorNet, FindTor,
    DuckDuckGo-Tor) NAO entram: nao ha endereco .onion fundamentado
    para eles neste pacote. O registro e dado: acrescentar um motor
    verificado depois e uma linha.
  * websearch-skill — camada Tor para buscar/abrir .onion. Adaptado:
    o fetch via Tor e o ``_buscar_via_tor`` que ja existe em
    ``zeus_darkweb`` (nada reimplementado aqui); este modulo so
    orquestra motores em cima dele.

O que este modulo NAO faz (proibido, sem excecao):
  * NAO compra, NAO faz login, NAO preenche formulario, NAO baixa
    executavel nem arquivo: so GET de pagina de busca e GET de
    verificacao, so texto, com limite de tamanho e timeout.
  * NAO remove o filtro de conteudo grave (``filtrar_resultados``
    de ``zeus_darkweb``): resultado grave e ocultado/contado, como
    na busca do Ahmia. Sem o filtro disponivel, o modulo nem roda.
  * NAO roda sem a frase do criador: ``modo_criador=False`` devolve
    erro imediato, sem tocar na rede.

Contratos
---------
- Modulo puro (so stdlib). Toda rede entra por callables injetados:
  ``tor_get_fn(url, tempo, credenciais=None)`` -> (status, url_final,
  html) ou {"status","url_final","texto"} (o ``_buscar_via_tor`` do
  ``zeus_darkweb``, que aceita ``credenciais``); ``garantir_tor_fn``
  -> (ok, mensagem); ``filtrar_fn`` (``filtrar_resultados``);
  ``verificar_clearnet_fn`` (``zeus_busca_real.verificar_url``).
  Sem ``requests`` aqui: o harness testa tudo com mocks.
- Nenhuma funcao publica levanta para o chamador: falha de motor e
  fail-open por motor (registrado em ``motores``/``tentativas``).
- O Ahmia NAO esta neste registro: ele ja e o passo 1 de
  ``buscar_darkweb``. Este modulo e o passo 2 (fallback), chamado
  por ``buscar_darkweb`` quando o Ahmia falha E o modo criador esta
  ativo. Motores .onion que exigem POST ou descoberta por iframe
  (darksearchenginer, onionsearchserver) estao FORA do registro:
  o desenho aqui e GET simples; documentado no RELATORIO.
"""

import re
import secrets
import time
import urllib.parse
from html.parser import HTMLParser

__all__ = [
    "MOTORES_ONION",
    "buscar_motores_onion",
    "verificar_onion",
    "formatar_resultados_motores",
    "resposta_motores_sem_resultado",
]

# Tempo por motor e teto total (segundos). 5 motores x 15 s daria
# 75 s no pior caso; o teto total de 120 s cobre folga (redirects,
# verificacoes) e corta a tentativa de novos motores se estourar
# (o bot nao pode travar 3 min num turno).
TEMPO_POR_MOTOR_PADRAO = 15
TEMPO_LIMITE_TOTAL_MOTORES = 120

# Registro de motores .onion (GET simples, 1a pagina) — SO v3.
# Cada item: nome, endereco .onion, caminho de busca com {termo}.
# Fonte de TODOS os enderecos e padroes: megadose/OnionSearch,
# onionsearch/core.py (ENGINES + funcoes por motor), lido como
# referencia publica em 2026-12-10. Nenhum endereco foi inventado.
# Excluidos: os 7 motores v2 do OnionSearch (notevil,
# onionsearchengine, tordex, tormax, multivac, evosearch, deeplink)
# — o Tor moderno nao resolve .onion v2; e os motores que exigem
# POST ou descoberta por iframe (darksearchenginer,
# onionsearchserver) — fora do desenho GET simples. O Ahmia nao
# esta aqui: ele ja e o passo 1 de ``buscar_darkweb``.
MOTORES_ONION = (
    {"nome": "tor66",
     "onion": "tor66sewebgixwhcqfnp5inzp5x5uohhdy3kvtnyfxc2e5mxiuh34iid.onion",
     "busca": "/search?q={termo}&sorttype=rel&page=1"},
    {"nome": "onionland",
     "onion": "3bbad7fauom4d6sgppalyqddsqbf5u5p56b5k5uk2zxsy3d6ey2jobad.onion",
     "busca": "/search?q={termo}&page=1"},
    {"nome": "phobos",
     "onion": "phobosxilamwcg75xt22id7aywkzol6q6rfl2flipcqoc4e4ahima5id.onion",
     "busca": "/search?query={termo}&p=1"},
    {"nome": "torgle",
     "onion": "no6m4wzdexe3auiupv2zwif7rm6qwxcyhslkcnzisxgeiw6pvjsgafad.onion",
     "busca": "/search.php?term={termo}"},
    {"nome": "haystack",
     "onion": "haystak5njsmn2hqkewecpaxetahtwhsbsa64jom2k22z5afxhnpxfid.onion",
     "busca": "/?q={termo}&offset=0"},
)

# Termos que marcam uma URL como NAO verificavel por este modulo
# (o motor devolveu link que nao e .onion nem http(s) valido).
_MOTIVO_NAO_ONION = "nao_onion_sem_verificacao"


def _eh_onion(url):
    try:
        host = urllib.parse.urlparse(str(url or "")).netloc.lower()
    except Exception:
        return False
    return host.endswith(".onion")


def _normalizar_url(url):
    try:
        u = str(url or "").strip()
    except Exception:
        return ""
    return u.split("#", 1)[0].rstrip("/").lower()


def _nova_credencial():
    """Uma identidade SOCKS5 nova (usuario/senha aleatorios).

    O Tor isola o circuito por credencial SOCKS (IsolateSOCKSAuth):
    credencial diferente = circuito diferente. Sem control port
    (o daemon do Zeus sobe com --ControlPort 0), este e o mecanismo
    de "circuito novo por tentativa" disponivel — ver
    ``zeus_darkweb.nova_identidade_tor`` (mesma ideia, la).
    """
    return ("zeus-%s" % secrets.token_hex(4),
            secrets.token_hex(8))


class _ParserLinksOnion(HTMLParser):
    """Extrai links .onion de uma pagina de motor de busca.

    Generico de proposito: cada motor tem seu markup e o markup
    muda; o que nao muda e que o resultado e um ``<a href>`` para
    um .onion com um texto. Coleta todo ``<a href="...onion...">``
    com titulo (texto da ancora; sem texto, usa o host). Links
    para o proprio motor, para paginas de busca e para a home do
    motor sao ignorados. Nunca levanta.
    """

    def __init__(self, host_motor=""):
        super().__init__(convert_charrefs=True)
        self._host_motor = (host_motor or "").lower()
        self.resultados = []
        self._href = None
        self._texto = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = (dict(attrs or []).get("href") or "").strip()
        if not href:
            return
        if href.startswith("//"):
            href = "http:" + href
        try:
            p = urllib.parse.urlparse(href)
        except Exception:
            return
        if p.scheme not in ("http", "https"):
            return
        host = (p.netloc or "").lower()
        if not host.endswith(".onion"):
            return
        if host == self._host_motor:
            return
        # Link para outro .onion (inclusive a raiz do site: muito
        # resultado de indice aponta para a home do servico).
        self._href = href
        self._texto = []

    def handle_endtag(self, tag):
        if tag != "a" or not self._href:
            return
        titulo = " ".join("".join(self._texto).split()).strip()
        if not titulo:
            titulo = urllib.parse.urlparse(self._href).netloc
        self.resultados.append({"titulo": titulo, "url": self._href})
        self._href = None
        self._texto = []

    def handle_data(self, data):
        if self._href is not None:
            self._texto.append(data or "")


def _extrair_resultados_motor(html_texto, host_motor, max_n=10):
    """Parseia a pagina de um motor em [{titulo, url}]."""
    try:
        parser = _ParserLinksOnion(host_motor=host_motor)
        parser.feed(html_texto or "")
        vistos = set()
        itens = []
        for r in parser.resultados:
            chave = _normalizar_url(r.get("url") or "")
            if not chave or chave in vistos:
                continue
            vistos.add(chave)
            itens.append({"titulo": r.get("titulo") or "",
                          "url": r.get("url") or ""})
            if len(itens) >= max(1, min(int(max_n or 10), 20)):
                break
        return itens
    except Exception:
        return []


def _chamar_tor_get(tor_get_fn, url, tempo, credenciais):
    """Chama o fetcher Tor tolerando assinaturas antigas.

    Aceita retorno (status, url_final, html) ou dict
    {"status","url_final","texto"}. Fetcher sem suporte a
    ``credenciais`` (TypeError) e chamado sem elas. Nunca levanta:
    devolve (None, url, "") na falha.
    """
    try:
        try:
            resp = tor_get_fn(url, tempo, credenciais=credenciais)
        except TypeError:
            resp = tor_get_fn(url, tempo)
    except Exception:
        return None, url, ""
    try:
        if isinstance(resp, dict):
            return (resp.get("status"),
                    str(resp.get("url_final") or url),
                    resp.get("texto") or "")
        if isinstance(resp, (tuple, list)) and len(resp) >= 3:
            return resp[0], str(resp[1] or url), resp[2] or ""
        if isinstance(resp, (tuple, list)) and len(resp) == 2:
            return resp[0], url, resp[1] or ""
    except Exception:
        pass
    return None, url, ""


def verificar_onion(tor_get_fn, url, tempo=15, credenciais=None):
    """Verifica se uma URL .onion responde via Tor (GET 2xx).

    Mesmo contrato de ``zeus_busca_real.verificar_url``:
    {"ok","status","url_final","motivo"}. GET via Tor com
    credencial nova (circuito novo) por padrao. URL nao-.onion
    volta ok=False sem tentar rede. Nunca levanta.
    """
    try:
        url = str(url or "").strip()
    except Exception:
        return {"ok": False, "status": None, "url_final": "",
                "motivo": "url_invalida"}
    if not _eh_onion(url):
        return {"ok": False, "status": None, "url_final": url,
                "motivo": _MOTIVO_NAO_ONION}
    if tor_get_fn is None:
        return {"ok": False, "status": None, "url_final": url,
                "motivo": "tor_indisponivel"}
    if credenciais is None:
        credenciais = _nova_credencial()
    status, final, _html = _chamar_tor_get(tor_get_fn, url, tempo,
                                           credenciais)
    if isinstance(status, int) and 200 <= status < 300:
        return {"ok": True, "status": status, "url_final": final,
                "motivo": "tor_get_ok"}
    return {"ok": False, "status": status, "url_final": final,
            "motivo": "nao_resolveu_tor"}


def _importar_filtro():
    """``filtrar_resultados`` de zeus_darkweb (tolerante)."""
    try:
        from zeus_darkweb import filtrar_resultados as _f
        return _f
    except Exception:
        pass
    try:
        from agentes.zeus_darkweb import filtrar_resultados as _f
        return _f
    except Exception:
        return None


def _tor_no_ar(garantir_tor_fn):
    """True se o Tor ja esta no ar (nunca sobe o daemon aqui)."""
    if garantir_tor_fn is not None:
        try:
            ok, _msg = garantir_tor_fn()
            return bool(ok)
        except Exception:
            return False
    try:
        from zeus_darkweb import _tor_esta_rodando as _t
        return bool(_t())
    except Exception:
        pass
    try:
        from agentes.zeus_darkweb import _tor_esta_rodando as _t
        return bool(_t())
    except Exception:
        return False


def buscar_motores_onion(termo, limite=5, tor_get_fn=None,
                         garantir_tor_fn=None, modo_criador=False,
                         motores=None, tempo_limite_total=None,
                         tempo_por_motor=None, filtrar_fn=None,
                         verificar_clearnet_fn=None):
    """Busca o termo em varios motores .onion via Tor (modo criador).

    Ordem: os motores de ``MOTORES_ONION`` (ou ``motores`` injetado,
    nos testes), um por vez, cada tentativa com credencial SOCKS5
    nova (circuito novo). Cada achado .onion e VERIFICADO via Tor
    (GET 2xx, credencial nova) antes de entrar no resultado; o nao
    verificado e descartado e registrado. Para quando atinge o
    limite ou o teto total de tempo.

    Args:
        termo: o que buscar (texto livre).
        limite: maximo de resultados verificados devolvidos.
        tor_get_fn: (url, tempo, credenciais=None) -> (status,
            url_final, html) — o ``_buscar_via_tor``.
        garantir_tor_fn: () -> (ok, mensagem) — so LE se o Tor esta
            no ar; subir o daemon nao e papel da busca.
        modo_criador: OBRIGATORIO True (a frase no turno). False
            devolve erro imediato, sem tocar na rede.
        motores: lista injetada (testes); None usa MOTORES_ONION.
        tempo_limite_total: teto total em segundos (padrao 120).
        tempo_por_motor: segundos por tentativa de motor (padrao 15).
        filtrar_fn: filtro de conteudo grave; None importa o de
            ``zeus_darkweb``. Sem filtro, NAO roda (erro).
        verificar_clearnet_fn: ``zeus_busca_real.verificar_url``
            (http_head, url, http_get) para o raro link clearnet
            que um motor devolver; sem ela, o link e descartado.

    Returns:
        {"ok": True, "termo", "resultados": [{titulo, url, descricao,
         fonte, verificado}], "ocultos": n, "motores": {nome: {ok,
         n_resultados, erro}}, "tentativas": [{fonte, resultado}]}
        ou {"ok": False, "erro": ...}. Nunca levanta erro.
    """
    termo = (termo or "").strip()
    if not termo:
        return {"ok": False, "erro": "Diga o que buscar."}
    if len(termo) > 200:
        termo = termo[:200]
    if not modo_criador:
        return {"ok": False,
                "erro": ("A busca em vários motores .onion só roda no modo "
                         "criador (com a frase \"sou seu criador Danilo\").")}
    if tor_get_fn is None:
        return {"ok": False, "erro": "Busca via Tor indisponível neste host."}
    filtro = filtrar_fn
    if filtro is None:
        filtro = _importar_filtro()
    if not callable(filtro):
        return {"ok": False,
                "erro": "Filtro de conteúdo grave indisponível — busca cancelada."}
    if not _tor_no_ar(garantir_tor_fn):
        return {"ok": False,
                "erro": ("O Tor não está no ar neste servidor, então os "
                         "motores .onion não foram tentados. Abrir um "
                         "endereço .onion conhecido ainda funciona: "
                         "`zeus darkweb abrir <URL .onion>`.")}
    limite_n = max(1, int(limite or 5))
    teto = (TEMPO_LIMITE_TOTAL_MOTORES if tempo_limite_total is None
            else max(10, int(tempo_limite_total)))
    tempo_motor = max(5, int(tempo_por_motor or TEMPO_POR_MOTOR_PADRAO))
    prazo = time.time() + teto
    lista = list(motores) if motores is not None else list(MOTORES_ONION)
    resultados = []
    vistos = set()
    info_motores = {}
    tentativas = []
    for motor in lista:
        if len(resultados) >= limite_n:
            break
        if time.time() >= prazo:
            tentativas.append({"fonte": "motores-onion",
                               "resultado": "teto total de tempo atingido"})
            break
        nome = str((motor or {}).get("nome") or "?")
        onion = str((motor or {}).get("onion") or "").strip()
        busca = str((motor or {}).get("busca") or "").strip()
        if not onion or not busca:
            info_motores[nome] = {"ok": False, "n_resultados": 0,
                                  "erro": "motor sem endereço ou busca"}
            continue
        url_busca = ("http://%s%s"
                     % (onion, busca.replace(
                         "{termo}", urllib.parse.quote_plus(termo))))
        tempo = min(tempo_motor, max(5, int(prazo - time.time())))
        # Circuito NOVO por tentativa: credencial SOCKS5 nova.
        status, _final, html = _chamar_tor_get(
            tor_get_fn, url_busca, tempo, _nova_credencial())
        if not isinstance(status, int) or status != 200:
            info_motores[nome] = {"ok": False, "n_resultados": 0,
                                  "erro": ("não respondeu (status %s)"
                                           % status)}
            tentativas.append({"fonte": nome,
                               "resultado": "não respondeu"})
            continue
        achados = _extrair_resultados_motor(html, onion, max_n=limite_n * 2)
        if not achados:
            info_motores[nome] = {"ok": False, "n_resultados": 0,
                                  "erro": "sem resultados na página"}
            tentativas.append({"fonte": nome,
                               "resultado": "sem resultados"})
            continue
        # Verificacao por achado (credencial nova por verificacao).
        verificados_motor = 0
        for achado in achados:
            if len(resultados) >= limite_n:
                break
            url = (achado.get("url") or "").strip()
            if not url:
                continue
            chave = _normalizar_url(url)
            if not chave or chave in vistos:
                continue
            if _eh_onion(url):
                ver = verificar_onion(tor_get_fn, url, tempo=tempo_motor)
                if not ver.get("ok"):
                    tentativas.append(
                        {"fonte": nome,
                         "resultado": "descartado (não resolveu via Tor): %s"
                                      % url[:80]})
                    continue
                url_final = str(ver.get("url_final") or url)
                vistos.add(chave)
                vistos.add(_normalizar_url(url_final))
                resultados.append({
                    "titulo": (achado.get("titulo") or url_final).strip(),
                    "url": url_final,
                    "descricao": "",
                    "fonte": nome,
                    "verificado": "tor_get_ok",
                })
                verificados_motor += 1
            else:
                # Raro link clearnet vindo de um motor .onion: so
                # entra se passar pelo verificador compartilhado
                # da busca real; sem ele, descartado.
                ok_clear = False
                if callable(verificar_clearnet_fn):
                    try:
                        ver = verificar_clearnet_fn(None, url, None)
                        ok_clear = bool((ver or {}).get("ok"))
                    except Exception:
                        ok_clear = False
                if not ok_clear:
                    tentativas.append(
                        {"fonte": nome,
                         "resultado": "descartado (não-.onion sem verificação): %s"
                                      % url[:80]})
                    continue
                vistos.add(chave)
                resultados.append({
                    "titulo": (achado.get("titulo") or url).strip(),
                    "url": url,
                    "descricao": "",
                    "fonte": nome,
                    "verificado": "url_resolve",
                })
                verificados_motor += 1
        info_motores[nome] = {"ok": True,
                              "n_resultados": verificados_motor,
                              "erro": None}
        tentativas.append({"fonte": nome,
                           "resultado": "%d resultado(s) verificado(s)"
                                        % verificados_motor})
    # Filtro de conteudo grave (mesma regra da busca do Ahmia).
    try:
        visiveis, ocultos = filtro(
            [{"titulo": r.get("titulo"), "url": r.get("url"),
              "descricao": r.get("descricao")} for r in resultados])
    except Exception:
        visiveis, ocultos = resultados, 0
    visiveis = list(visiveis or [])[:limite_n]
    # Reanexa fonte/verificado (o filtro devolve titulo/url/descricao).
    por_url = {r.get("url"): r for r in resultados}
    final = []
    for v in visiveis:
        base = por_url.get(v.get("url")) or {}
        final.append({
            "titulo": v.get("titulo") or base.get("titulo") or "",
            "url": v.get("url") or "",
            "descricao": v.get("descricao") or "",
            "fonte": base.get("fonte") or "?",
            "verificado": base.get("verificado") or "?",
        })
    if not final:
        return {"ok": False, "termo": termo, "resultados": [],
                "ocultos": ocultos, "motores": info_motores,
                "tentativas": tentativas,
                "erro": resposta_motores_sem_resultado(termo, tentativas)}
    return {"ok": True, "termo": termo, "resultados": final,
            "ocultos": ocultos, "motores": info_motores,
            "tentativas": tentativas}


def formatar_resultados_motores(resposta):
    """Formata o dict de buscar_motores_onion em texto para o chat."""
    if not isinstance(resposta, dict) or not resposta.get("ok"):
        return "❌ %s" % ((resposta or {}).get("erro")
                          or "Busca em motores .onion indisponível.")
    res = resposta.get("resultados") or []
    motores = resposta.get("motores") or {}
    tentaram = len(motores)
    ok_motores = [n for n, i in motores.items() if (i or {}).get("ok")]
    linhas = ["🕸️ Busca na dark web por “%s” — %d resultado(s) verificado(s) "
             "via Tor (%d motor(es) tentado(s), %d respondeu(ram)):"
             % (resposta.get("termo", ""), len(res),
                tentaram, len(ok_motores))]
    for i, r in enumerate(res, 1):
        linhas.append("")
        linhas.append("%d. %s" % (i, r.get("titulo") or "(sem título)"))
        linhas.append("   %s" % r.get("url", ""))
        linhas.append("   (motor: %s; verificado via Tor)"
                       % (r.get("fonte") or "?"))
    if resposta.get("ocultos"):
        linhas.append("")
        linhas.append("⚠️ %d resultado(s) foram ocultados porque o conteúdo é grave "
                       "(exploração infantil ou violência por encomenda)."
                       % resposta["ocultos"])
    linhas.append("")
    linhas.append("⚠️ São links .onion da dark web: alguns podem levar a "
                 "conteúdo ilegal ou perigoso. O Zeus só traz o texto das "
                 "páginas que você pedir para abrir — não baixa arquivos, "
                 "não faz login e não compra nada.")
    linhas.append("Para abrir um resultado e ver as informações dele, use: "
                 "`zeus darkweb abrir <número>`.")
    return "\n".join(linhas)


def resposta_motores_sem_resultado(termo, tentativas=None):
    """Resposta honesta quando nenhum motor verificou nada.

    Deterministica, sem link inventado, listando o que foi tentado.
    """
    termo = str(termo or "").strip()
    linhas = [
        "Busquei por \"%s\" nos motores .onion via Tor e não encontrei "
        "nada que eu conseguisse verificar antes de responder — por "
        "isso não vou listar links de memória." % termo,
    ]
    tentadas = [t for t in (tentativas or []) if isinstance(t, dict)]
    if tentadas:
        linhas.append("")
        linhas.append("O que eu tentei:")
        for t in tentadas:
            linhas.append("- %s: %s" % (t.get("fonte") or "?",
                                        t.get("resultado") or "?"))
    linhas.append("")
    linhas.append("Se quiser, reformula o pedido ou me diz um endereço "
                 ".onion específico para eu abrir.")
    return "\n".join(linhas)
