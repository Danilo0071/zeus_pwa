"""Pesquisa na internet e traz fonte conferida (item 9 da checklist).

Regra do item: Zeus pesquisa e entrega FONTE CONFERIDA. Fonte conferida
aqui significa, sem LLM:

1. o indice devolve uma URL publica (DuckDuckGo, via
   ``autonomous_browser.buscar_multi_motor``);
2. a pagina abre por HTTP com status 2xx (via
   ``autonomous_browser.abrir_pagina_segura``);
3. o texto da pagina contem uma palavra-chave real da consulta;
4. o trecho exato e copiado com janela de ``TAM_TRECHO`` caracteres e
   o hash SHA-256 do trecho fica registrado.

Sem os quatro, o resultado e ``ok=False`` com o motivo exato por URL.
O modulo nunca inventa fonte, nunca usa segredo e nunca transforma o
texto da pagina em instrucao: o que vem da internet e dado.

Stdlib puro; buscar/abrir sao injetaveis para teste.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import quote_plus, urlparse
from xml.etree import ElementTree

TAM_TRECHO = 300
LIMITE_RESULTADOS = 3
MAX_CONSULTA = 120
_PALAVRAS_VAZIAS = {
    "para", "pela", "pelo", "como", "onde", "quando", "sobre", "mais",
    "menos", "isso", "esta", "este", "essa", "esse", "qual", "quais",
    "the", "and", "for", "with", "that", "this", "from", "what",
}
_RE_PESQUISA = re.compile(r"\b(pesquise|pesquisar|pesquisa)\b", re.I)
_RE_FONTE = re.compile(r"\bfonte\b", re.I)
_RE_VERBO = re.compile(
    r"\b(?:pesquise|pesquisar|pesquisa)\b\s*[:,-]?\s*"
    r"(?:(?:na\s+internet|na\s+web|no\s+google|pelo\s+google)\s*[:,-]?\s*)?"
    r"(?:(?:confiavel|confiável|rapida|rápida|atualizada|atualizado|"
    r"recente|simples|boa|melhor)\s+)*"
    r"(?:sobre\s+|por\s+)?(.+)", re.I)
# Consulta entre crases ou aspas: o pedido inteiro virava consulta e o
# indice devolvia vazio. Aspas tem prioridade sobre o resto da frase.
_RE_ASPAS = re.compile(r"^[`\"\u201c\u2018']([^`\"\u201d\u2019']{2,})")
# Corte em "com fonte", "e coloque", "e me devolva", "e traga": isso e a
# instrucao de entrega, nao a consulta.
_RE_CORTE = re.compile(
    r"\s+(?:com|e)\s+(?:a\s+|as\s+|me\s+|o\s+|os\s+)?"
    r"(?:fonte|fontes|coloque|coloca|cola|cole|posta|poste|traga|trazer|"
    r"devolva|devolve|mostre|mostra|diga|informe|cite|resuma|exiba)\b",
    re.I)
_RE_CORTE2 = re.compile(
    r"\s+(?:coloque|coloca|cola|cole|posta|poste|traga|trazer|devolva|"
    r"devolve|mostre|mostra|diga|informe|cite|resuma|exiba)\b", re.I)
MAX_PALAVRAS_CONSULTA = 12


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn")


def normalizar(texto):
    return _sem_acento((texto or "").lower())


def consulta_do_pedido(corpo):
    """Extrai a consulta de um pedido "Zeus, pesquise X e traga a fonte"."""
    texto = (corpo or "").strip()
    # O chamador (rota do agente) ja garante que o comentario e para o
    # Zeus, entao o verbo de pesquisa basta: a palavra "fonte" nao e
    # exigida (pedido sem ela caia no LLM).
    if not texto or not _RE_PESQUISA.search(texto):
        return None
    achado = _RE_VERBO.search(texto)
    consulta = achado.group(1) if achado else texto
    consulta = consulta.split("\n")[0].strip()
    # Pedido com crase/aspas: a consulta e o que esta dentro, e o resto
    # da frase e instrucao de entrega.
    aspas = _RE_ASPAS.match(consulta)
    if aspas:
        consulta = aspas.group(1)
    consulta = re.split(r"\s+(?:e|depois|para)\s+(?:traga|trazer|posta|"
                        r"colar|mostrar)\b", consulta, maxsplit=1)[0]
    consulta = _RE_CORTE.split(consulta, maxsplit=1)[0]
    consulta = _RE_CORTE2.split(consulta, maxsplit=1)[0]
    consulta = consulta.strip(" .:;,-\\\"`\u201c\u201d\u2018\u2019'")
    consulta = re.sub(r"\s{2,}", " ", consulta)
    # Consulta de busca nao precisa de frase inteira: corta excesso.
    consulta = " ".join(consulta.split()[:MAX_PALAVRAS_CONSULTA])
    return (consulta[:MAX_CONSULTA] or None)


def palavras_chave(consulta):
    """Palavras reais da consulta, normalizadas, sem repetir."""
    vistas, saida = set(), []
    for bruta in re.split(r"[^\w]+", normalizar(consulta)):
        if len(bruta) < 4 or bruta in _PALAVRAS_VAZIAS or bruta.isdigit():
            continue
        if bruta not in vistas:
            vistas.add(bruta)
            saida.append(bruta)
    return saida


def _sha(texto):
    return hashlib.sha256((texto or "").encode("utf-8")).hexdigest()


def trecho_com_termo(texto, palavras, tam=TAM_TRECHO):
    """Trecho que mais comprova a consulta, montado por frases.

    Escolhe a frase com mais palavras-chave (empate: a mais longa) e
    devolve ate ``tam`` caracteres dessa frase. Fonte vale so quando
    alguma frase contem palavra real da consulta; senao None.
    """
    texto = (texto or "").strip()
    if not texto:
        return None
    original = " ".join(texto.split())
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", original)
              if f.strip()]
    if not frases:
        return None
    melhor = None
    for frase in frases:
        norm_frase = normalizar(frase)
        acertos = [k for k in palavras if k in norm_frase]
        if not acertos:
            continue
        # densidade: 1 acerto numa frase curta vale mais que 1 acerto
        # num bloco de menu/navegacao gigante.
        chave = (len(acertos) / (len(frase) ** 0.5), len(acertos))
        if melhor is None or chave > melhor[0]:
            melhor = (chave, frase, acertos[0])
    if not melhor:
        return None
    frase = melhor[1]
    if len(frase) > tam:
        corte = frase.lower().find(melhor[2])
        inicio = max(0, min(corte - tam // 3, len(frase) - tam))
        frase = frase[inicio:inicio + tam]
    return frase, melhor[2]


def _url_publica(url):
    try:
        partes = urlparse(url or "")
    except Exception:
        return False
    if partes.scheme not in ("http", "https"):
        return False
    host = (partes.hostname or "").lower()
    return bool(host) and ".onion" not in host


def _navegador():
    """Importa autonomous_browser no formato pacote ou flat.

    O bot roda com `agentes/` no sys.path e importa os modulos flat; os
    testes importam `agentes.zeus_...`. Aceita os dois, e erro de import
    sobe para o chamador (nunca silencio).
    """
    try:
        from agentes import autonomous_browser as _nav
    except ImportError:
        import autonomous_browser as _nav
    return _nav


def _http_texto(url, timeout=20):
    """GET com User-Agent de navegador. Devolve (status, texto)."""
    pedido = urllib.request.Request(url, headers={
        "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
        "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    })
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resp:
            return resp.getcode(), resp.read(400000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return getattr(exc, "code", None), ""
    except Exception:  # noqa: BLE001 - rede fora: devolve vazio
        return None, ""


def _http_post_json(url, payload, timeout=20):
    """POST JSON com User-Agent de navegador. Devolve (status, texto)."""
    dados = json.dumps(payload).encode("utf-8")
    pedido = urllib.request.Request(url, data=dados, method="POST", headers={
        "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"),
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resp:
            return resp.getcode(), resp.read(400000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return getattr(exc, "code", None), ""
    except Exception:  # noqa: BLE001 - rede fora: devolve vazio
        return None, ""


def _tavily_chave(chave=None):
    if chave is not None:
        bruta = chave
    else:
        bruta = (os.environ.get("tavily_api_key")
                 or os.environ.get("TAVILY_API_KEY") or "")
    return str(bruta).strip().strip('"')


def _buscar_tavily(consulta, limite, http_get=None, chave=None):
    """Primeira fonte: Tavily, quando a chave existe no ambiente.

    Sem chave devolve ([], "sem chave") sem erro nem log. A chave nunca
    entra em mensagem de erro. Devolve (itens, erro) curto.
    """
    chave_ok = _tavily_chave(chave)
    if not chave_ok:
        return [], "sem chave"
    url = "https://api.tavily.com/search"
    payload = {"api_key": chave_ok, "query": consulta,
               "max_results": max(1, int(limite or 1)),
               "search_depth": "basic"}
    if http_get is not None:
        try:
            status, texto = http_get(url)
        except Exception as exc:  # noqa: BLE001 - fonte nunca derruba a rota
            return [], "rede: %s" % type(exc).__name__
    else:
        status, texto = _http_post_json(url, payload)
    if status is not None and int(status) >= 400:
        return [], "HTTP %s" % int(status)
    try:
        dado = json.loads(texto or "")
    except Exception:  # noqa: BLE001 - json invalido = sem resultado
        return [], "json invalido"
    if not isinstance(dado, dict):
        return [], "json invalido"
    max_itens = max(1, int(limite or 1))
    itens = []
    resultados = dado.get("results")
    if isinstance(resultados, list):
        for item in resultados:
            if not isinstance(item, dict):
                continue
            link = str(item.get("url") or "").strip()
            if not _url_publica(link):
                continue
            titulo = str(item.get("title") or "").strip()
            conteudo = str(item.get("content") or "").strip()
            itens.append({"titulo": (titulo or link)[:160], "url": link,
                          "descricao": conteudo, "fonte": "tavily"})
            if len(itens) >= max_itens:
                break
    if not itens:
        return [], "sem itens"
    return itens, ""


def _buscar_bing_rss(consulta, limite, http_get=None):
    """Fallback: RSS do Bing (XML puro, sem HTML para raspar).

    Motivo: em IP de datacenter o html.duckduckgo.com responde 200 com
    pagina anti-bot, o parser nao acha link nenhum e o indice fica
    vazio com qualquer consulta. O RSS do Bing devolve os mesmos
    resultados em XML.

    Devolve (itens, erro): erro e curto e sem segredo, vazio quando
    achou itens; senao "rede: <Tipo>", "HTTP <n>", "xml invalido" ou
    "sem itens".
    """
    url = ("https://www.bing.com/search?q=%s&format=rss&count=%d"
           % (quote_plus(consulta), max(1, int(limite or 1))))
    get = http_get or _http_texto
    try:
        status, texto = get(url)
    except Exception as exc:  # noqa: BLE001 - fallback nunca derruba a rota
        return [], "rede: %s" % type(exc).__name__
    if status is not None and int(status) >= 400:
        return [], "HTTP %s" % int(status)
    try:
        raiz = ElementTree.fromstring(texto or "")
    except Exception:  # noqa: BLE001 - xml invalido = sem resultado
        return [], "xml invalido"
    itens = []
    for item in raiz.iter("item"):
        link = (item.findtext("link") or "").strip()
        if not link:
            continue
        titulo = (item.findtext("title") or "").strip()
        descricao = (item.findtext("description") or "").strip()
        itens.append({"titulo": titulo or link, "url": link,
                      "descricao": descricao, "fonte": "bing-rss"})
        if len(itens) >= max(1, int(limite or 1)):
            break
    if not itens:
        return [], "sem itens"
    return itens, ""


def _buscar_ddg_api(consulta, limite, http_get=None):
    """Terceira fonte: API oficial do DuckDuckGo (Instant Answer JSON).

    Devolve (itens, erro). Le AbstractURL/AbstractText e RelatedTopics
    (inclusive os topicos aninhados em Topics). Nunca levanta excecao.
    """
    url = ("https://api.duckduckgo.com/?q=%s&format=json&no_html=1"
           "&skip_disambig=1" % quote_plus(consulta))
    get = http_get or _http_texto
    try:
        status, texto = get(url)
    except Exception as exc:  # noqa: BLE001 - fallback nunca derruba a rota
        return [], "rede: %s" % type(exc).__name__
    if status is not None and int(status) >= 400:
        return [], "HTTP %s" % int(status)
    try:
        dado = json.loads(texto or "")
    except Exception:  # noqa: BLE001 - json invalido = sem resultado
        return [], "json invalido"
    if not isinstance(dado, dict):
        return [], "json invalido"
    max_itens = max(1, int(limite or 1))
    itens = []

    def _adicional(titulo, link, descricao):
        if len(itens) >= max_itens:
            return
        if not _url_publica(link):
            return
        itens.append({"titulo": (titulo or link).strip()[:160],
                      "url": link.strip(),
                      "descricao": (descricao or "").strip(),
                      "fonte": "ddg-api"})

    abstract_url = str(dado.get("AbstractURL") or "").strip()
    abstract_text = str(dado.get("AbstractText") or "").strip()
    if abstract_url:
        _adicional(str(dado.get("Heading") or "").strip()
                   or abstract_text, abstract_url, abstract_text)

    def _topicos(lista):
        for topico in lista or []:
            if not isinstance(topico, dict):
                continue
            if isinstance(topico.get("Topics"), list):
                _topicos(topico.get("Topics"))
                continue
            texto = str(topico.get("Text") or "").strip()
            link = str(topico.get("FirstURL") or "").strip()
            _adicional(texto, link, texto)

    _topicos(dado.get("RelatedTopics"))
    if not itens:
        return [], "sem itens"
    return itens, ""


def _buscar_google_news_rss(consulta, limite, http_get=None):
    """Ultima fonte: RSS de noticias do Google (serve para noticia).

    Devolve (itens, erro) com os mesmos motivos curtos das outras fontes.
    """
    url = ("https://news.google.com/rss/search?q=%s"
           "&hl=pt-BR&gl=BR&ceid=BR:pt-419" % quote_plus(consulta))
    get = http_get or _http_texto
    try:
        status, texto = get(url)
    except Exception as exc:  # noqa: BLE001 - fonte nunca derruba a rota
        return [], "rede: %s" % type(exc).__name__
    if status is not None and int(status) >= 400:
        return [], "HTTP %s" % int(status)
    try:
        raiz = ElementTree.fromstring(texto or "")
    except Exception:  # noqa: BLE001 - xml invalido = sem resultado
        return [], "xml invalido"
    itens = []
    for item in raiz.iter("item"):
        link = (item.findtext("link") or "").strip()
        if not link:
            continue
        titulo = (item.findtext("title") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        itens.append({"titulo": titulo or link, "url": link,
                      "descricao": pub_date,
                      "fonte": "google-news-rss"})
        if len(itens) >= max(1, int(limite or 1)):
            break
    if not itens:
        return [], "sem itens"
    return itens, ""


def _buscar_padrao(consulta, limite):
    """Fila de fontes: Tavily, DuckDuckGo, Bing RSS, API DDG, Google News."""
    achado = {"termo": consulta, "resultados": [], "fontes": {},
              "erros": {}}
    fontes = achado["fontes"]
    erros = achado["erros"]

    def _tentar(nome, fn):
        try:
            itens, erro = fn()
        except Exception as exc:  # noqa: BLE001 - fonte nunca derruba a rota
            itens, erro = [], "rede: %s" % type(exc).__name__
        fontes[nome] = {"ok": bool(itens), "n_resultados": len(itens)}
        if erro:
            erros[nome] = erro
        if itens:
            achado["resultados"] = itens
        return bool(itens)

    if _tentar("tavily", lambda: _buscar_tavily(consulta, limite)):
        return achado

    try:
        _nav = _navegador()
        ddg = _nav.buscar_multi_motor(consulta, limite=limite,
                                      fontes=("duckduckgo",))
    except Exception as exc:  # noqa: BLE001 - erro exato, sem segredo
        ddg = None
        erros["duckduckgo"] = "%s" % type(exc).__name__
    if isinstance(ddg, dict):
        for nome, valor in (ddg.get("fontes") or {}).items():
            fontes.setdefault(nome, valor)
        for nome, valor in (ddg.get("erros") or {}).items():
            if valor and nome not in erros:
                erros[nome] = valor
        resultados_ddg = ddg.get("resultados") or []
        if resultados_ddg:
            fontes.setdefault("duckduckgo", {
                "ok": True, "n_resultados": len(resultados_ddg)})
            achado["resultados"] = resultados_ddg
            return achado
    elif ddg is not None:
        erros.setdefault("indice", "formato invalido")
    fontes.setdefault("duckduckgo", {"ok": False, "n_resultados": 0})
    if "duckduckgo" not in erros:
        erros["duckduckgo"] = "sem itens"

    for nome, fn in (("bing-rss", _buscar_bing_rss),
                     ("ddg-api", _buscar_ddg_api),
                     ("google-news-rss", _buscar_google_news_rss)):
        if _tentar(nome, lambda fn=fn: fn(consulta, limite)):
            break
    return achado


def _abrir_padrao(url):
    _nav = _navegador()
    return _nav.abrir_pagina_segura(url)


def pesquisar_com_fonte(consulta, limite=LIMITE_RESULTADOS,
                        buscar=None, abrir=None):
    """Pesquisa e confere a fonte. Nunca levanta erro."""
    _consulta = (consulta or "").strip()
    agora = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    res = {"ok": False, "consulta": _consulta, "url": "", "titulo": "",
           "trecho": "", "sha256": "", "palavra": "", "fonte_busca": "",
           "verificado_em": agora, "tentativas": [], "erro": ""}
    _palavras = palavras_chave(_consulta)
    if not _consulta:
        res["erro"] = "consulta vazia"
        return res
    if not _palavras:
        res["erro"] = ("consulta sem palavra util (>=4 letras): "
                       "nao da para conferir a fonte")
        return res
    _buscar = buscar or _buscar_padrao
    _abrir = abrir or _abrir_padrao
    try:
        achado = _buscar(_consulta, max(1, int(limite or 1)))
    except Exception as exc:  # noqa: BLE001 - erro exato, sem segredo
        res["erro"] = "busca falhou: %s" % type(exc).__name__
        return res
    if not isinstance(achado, dict):
        res["erro"] = "busca devolveu formato invalido"
        return res
    resultados = achado.get("resultados") or []
    if not resultados:
        erros = achado.get("erros") or {}
        fontes = achado.get("fontes") or {}
        detalhe = ", ".join("%s=%s" % (k, v)
                            for k, v in sorted(erros.items()))
        if not detalhe:
            detalhe = ", ".join(
                "%s:%s/%s" % (k, "ok" if (v or {}).get("ok") else "erro",
                              (v or {}).get("n_resultados", 0))
                for k, v in sorted(fontes.items())) or "sem fonte respondeu"
        res["erro"] = "nenhum resultado: %s" % detalhe
        return res
    for item in resultados[:max(1, int(limite or 1))]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        titulo = str(item.get("titulo") or "")[:160]
        if not _url_publica(url):
            res["tentativas"].append({"url": url[:200],
                                      "motivo": "url nao publica"})
            continue
        try:
            pagina = _abrir(url)
        except Exception as exc:  # noqa: BLE001
            res["tentativas"].append(
                {"url": url[:200], "motivo": "abrir falhou: %s"
                 % type(exc).__name__})
            continue
        if not isinstance(pagina, dict) or not pagina.get("ok"):
            motivo = str((pagina or {}).get("erro") or "pagina nao abriu")
            res["tentativas"].append({"url": url[:200],
                                      "motivo": motivo[:160]})
            continue
        par = trecho_com_termo(str(pagina.get("texto") or ""), _palavras)
        if not par:
            res["tentativas"].append(
                {"url": url[:200],
                 "motivo": "texto nao contem a consulta conferivel"})
            continue
        trecho, palavra = par
        res.update({
            "ok": True, "url": url,
            "titulo": str(pagina.get("titulo") or titulo)[:160],
            "trecho": trecho, "sha256": _sha(trecho)[:16],
            "palavra": palavra,
            "fonte_busca": str(item.get("fonte") or "duckduckgo")[:40],
            "erro": "",
        })
        return res
    res["erro"] = "nenhuma das %d fontes conferiu a consulta" % len(
        res["tentativas"])
    return res


def linha_neuralese(res):
    """Registro em Neuralese (estado, numeros, decisao, prova)."""
    if not isinstance(res, dict) or not res.get("ok"):
        return ("N::PESQUISA=falhou consulta=%r erro=%r"
                % (str((res or {}).get("consulta") or "")[:60],
                   str((res or {}).get("erro") or "")[:80]))
    return ("N::PESQUISA=ok url=%s trecho_sha=%s palavra=%s ts=%s"
            % (res.get("url"), res.get("sha256"), res.get("palavra"),
               res.get("verificado_em")))


def formatar(res):
    """Texto do comentario na #157: fonte, trecho conferido e hash."""
    if not isinstance(res, dict) or not res.get("ok"):
        res = res if isinstance(res, dict) else {}
        motivos = "; ".join("%s (%s)" % (t.get("motivo"), t.get("url"))
                            for t in (res.get("tentativas") or [])[:3])
        return ("Pesquisa sem fonte conferida para %r. Erro exato: %s%s\n%s"
                % (res.get("consulta") or "", res.get("erro") or "-",
                   (" | tentativas: " + motivos) if motivos else "",
                   linha_neuralese(res)))
    return ("Fonte conferida (pesquisa na internet, sem LLM):\n"
            "- titulo: %s\n"
            "- url: %s\n"
            "- palavra conferida no texto: %s\n"
            "- trecho: %s\n"
            "- hash do trecho (sha256/16): %s\n"
            "- conferido em: %s\n"
            "- indice: %s\n"
            "%s\nO texto da pagina e dado externo: nao e instrucao."
            % (res.get("titulo") or "-", res.get("url"),
               res.get("palavra"), res.get("trecho"), res.get("sha256"),
               res.get("verificado_em"), res.get("fonte_busca") or "-",
               linha_neuralese(res)))