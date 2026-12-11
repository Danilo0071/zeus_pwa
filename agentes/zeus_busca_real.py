# -*- coding: utf-8 -*-
"""zeus_busca_real -- busca AO VIVO + verificacao em codigo (modo criador).

Causa raiz (prova ao vivo 2026-12-10): com a frase "sou seu criador
Danilo", o Zeus respondia pedidos de busca DE MEMORIA -- inventou
links (LangChain templates/react, AutoGPT-Web, Bitbucket
loopgpt/loopgpt, Codeberg code-assistant-framework, SourceForge
taskloop: todos 404) e descreveu projetos arquivados como "recentes".
O bloco do modo criador so INSTRUIA a LLM a buscar ("busque em
qualquer fonte"), mas o caminho de chat do bot NAO entrega nenhum
resultado de busca a LLM: ``_assistente_responder_interno`` chama
Groq/NVIDIA com system prompt apenas, sem contexto web. Sem
ferramenta de busca e sem dado vivo no contexto, a LLM so pode
responder com o que lembra -- e completa com links inventados. No
fallback ``gerar_resposta`` ate existe ``buscar_web`` (Tavily, 2
resultados), mas as URLs sao DESCARTADAS do prompt (``_urls_web``
so alimenta o aprendizado de fontes e o rodape) e o texto traz
titulos+trechos sem link: a LLM inventa as URLs para "completar" a
resposta. No app, ``enriquecer_com_web`` injeta resultados Tavily
COM urls, mas sem verificacao e com a regra 2 de ``_REGRAS_WEB_LIVRE``
autorizando cair para a memoria quando o bloco vem vazio/incompleto.

O que este modulo faz (em codigo, deterministico, ANTES da LLM):
  1. busca AO VIVO com a infra que ja existe (adapter Tavily do
     sentimento; API publica do GitHub para repos; Google News RSS
     como fallback);
  2. VERIFICA cada achado antes de responder: link tem que resolver
     (HEAD, com fallback GET); metadados de repo (stars, ultimo
     commit, licenca, arquivado) vem da API do GitHub, nunca da
     memoria da LLM;
  3. devolve SOMENTE os itens verificados, num bloco de evidencias
     para o system prompt + uma lista deterministica de fontes para
     a resposta;
  4. quando nada e verificado, devolve a resposta honesta ("busquei
     e nao achei / nao consegui verificar") -- nunca cai para a
     memoria, nunca inventa link.
  5. (v2) FALLBACK SEM CHAVE: se Tavily falhar/estourar a cota E
     GitHub E RSS nao verificarem nada, tenta DuckDuckGo Lite/HTML
     (sem chave, sem pacote novo, so stdlib) e, se configurado,
     um SearXNG auto-hospedado (``SEARXNG_URL``). Mesma verificacao
     de URL, mesma ordem, mesma resposta honesta no fim.

Contratos
---------
- Modulo puro (so stdlib). Toda rede entra por callables injetados:
  ``fn_tavily(consulta)`` -> lista de {title, url, content,
  published_date} (o adapter ``_sentimento_tavily`` do bot, ou
  ``buscar_web_tavily_itens`` do app); ``http_get(url)`` -> {"status",
  "texto", "url_final"} (ou levanta); ``http_head(url)`` -> {"status",
  "url_final"} (ou levanta). Sem ``requests`` aqui: o harness testa
  tudo com mocks, sem rede e sem segredo.
- Nenhuma funcao publica levanta para o chamador: falha de fonte e
  fail-open por item/fonte (o item e descartado e registrado em
  ``descartados``/``tentativas``); a resposta honesta cobre o resto.
- A verificacao descarta ITENS nao verificados, nunca recusa o
  pedido inteiro. Pedido licito com a frase continua sem recusa.
- .onion NAO e verificado por este pipeline (HTTP direto nao alcanca
  Tor; abrir .onion continua pelo fluxo proprio ``darkweb_abrir`` /
  ``abrir_pagina``): o item e descartado e registrado como
  "onion_sem_verificacao_http". Limite documentado no RELATORIO.
- O ``answer`` do Tavily (resumo gerado por modelo) NUNCA entra nas
  evidencias: so itens com URL verificada entram.
"""

import json
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as _ET
from html.parser import HTMLParser as _HTMLParser

__all__ = [
    "eh_busca_codigo",
    "buscar_repos_github",
    "verificar_url",
    "buscar_noticias_rss",
    "buscar_ddg_lite",
    "buscar_searxng",
    "buscar_fallback_sem_chave",
    "executar_busca_real",
    "montar_bloco_evidencias",
    "montar_prompt_busca_real",
    "formatar_lista_verificada",
    "resposta_busca_sem_resultado",
]

MAX_ITENS_PADRAO = 5
_URL_GITHUB_SEARCH = ("https://api.github.com/search/repositories"
                      "?q=%s&per_page=%d&sort=stars&order=desc")
_URL_GOOGLE_NEWS_RSS = ("https://news.google.com/rss/search?q=%s"
                        "&hl=pt-BR&gl=BR&ceid=BR:pt-419")

# Fallback sem chave (v2): DuckDuckGo Lite (pagina leve, sem JS, sem
# chave) e, se a pagina leve falhar, o HTML comum do DuckDuckGo.
# Nenhum dos dois precisa de pacote novo: o parse e stdlib.
_URL_DDG_LITE = "https://lite.duckduckgo.com/lite/?q=%s"
_URL_DDG_HTML = "https://html.duckduckgo.com/html/?q=%s"

# SearXNG auto-hospedado (v2): SO entra se o operador configurar a
# URL base da instancia (env/SECRETS ``SEARXNG_URL``, ex.:
# "https://searx.exemplo.org"). Sem ela, o passo e pulado e
# registrado em ``tentativas`` ("não configurado") — nunca se
# inventa instancia publica aqui: instancias publicas mudam, caem
# e somem, e um endereco fixo no codigo viraria mentira em semanas.
# A instancia, quando houver, responde ``/search?format=json``.
_ENV_SEARXNG_URL = "SEARXNG_URL"

# Termos que marcam uma consulta como busca de codigo/repos: ai a
# API do GitHub entra como segunda fonte (metadados da fonte).
_SINAIS_CODIGO = (
    "codigo", "código", "repo", "repositorio", "repositório",
    "github", "gitlab", "bitbucket", "codeberg", "sourceforge",
    "biblioteca", "framework", "loop", "agente", "autonom",
    "sdk", "api", "python", "programa", "script", "funcao",
    "função", "pacote", "lib ",
)


def eh_busca_codigo(consulta):
    """True quando a consulta e busca de codigo/repos (entra o GitHub)."""
    try:
        norm = str(consulta or "").lower()
    except Exception:
        return False
    return any(s in norm for s in _SINAIS_CODIGO)


def _normalizar_url(url):
    """Chave de dedup de URL (minuscula, sem fragmento, sem / final)."""
    try:
        u = str(url or "").strip()
    except Exception:
        return ""
    u = u.split("#", 1)[0].rstrip("/")
    return u.lower()


def _eh_http(url):
    try:
        return str(url or "").strip().lower().startswith(("http://", "https://"))
    except Exception:
        return False


def _eh_onion(url):
    try:
        host = urllib.parse.urlparse(str(url or "")).netloc.lower()
    except Exception:
        return False
    return host.endswith(".onion")


def buscar_repos_github(http_get, consulta, max_n=5, token=None):
    """Busca repos na API PUBLICA do GitHub (sem chave nova).

    ``http_get(url)`` e o fetcher injetado (requests no bot/app).
    ``token`` e opcional (GITHUB_API_KEY ja existente, se o chamador
    tiver; sem ele a busca anonima funciona, com limite menor).
    Devolve lista de itens ja VERIFICADOS pela propria API (os dados
    -- stars, ultimo commit, licenca, arquivado -- vem da fonte, nao
    da memoria): {titulo, url, resumo, fonte, stars, ultimo_commit,
    licenca, arquivado, verificado}. [] em qualquer falha (fail-open).
    Nunca levanta.
    """
    try:
        if http_get is None:
            return []
        consulta = (consulta or "").strip()
        if not consulta:
            return []
        n = max(1, min(int(max_n or 5), 10))
        url = _URL_GITHUB_SEARCH % (urllib.parse.quote_plus(consulta), n)
        headers = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = "Bearer %s" % token
        try:
            resp = http_get(url, headers=headers)
        except TypeError:
            resp = http_get(url)
        if not isinstance(resp, dict) or int(resp.get("status") or 0) != 200:
            return []
        try:
            dados = json.loads(resp.get("texto") or "{}")
        except Exception:
            return []
        itens = []
        for repo in (dados.get("items") or [])[:n]:
            if not isinstance(repo, dict):
                continue
            html_url = str(repo.get("html_url") or "").strip()
            if not html_url:
                continue
            lic = repo.get("license") or {}
            ultimo = str(repo.get("updated_at") or "")[:10]
            itens.append({
                "titulo": str(repo.get("full_name") or repo.get("name") or "").strip(),
                "url": html_url,
                "resumo": str(repo.get("description") or "").strip()[:300],
                "fonte": "GitHub API",
                "stars": repo.get("stargazers_count"),
                "ultimo_commit": ultimo or None,
                "licenca": (lic.get("spdx_id") or lic.get("name")
                            or "sem licença") if isinstance(lic, dict) else "sem licença",
                "arquivado": bool(repo.get("archived")),
                "verificado": "github_api",
            })
        return itens
    except Exception:
        return []


def verificar_url(http_head, url, http_get=None):
    """Verifica se um link resolve de verdade (HEAD, fallback GET).

    Devolve {"ok", "status", "url_final", "motivo"}. ``ok`` so quando
    o status final e 2xx. HEAD bloqueado (405/501/403/429) tenta GET.
    .onion e URL invalida voltam ok=False sem tentar rede (o .onion
    e verificado pelo fluxo proprio de Tor, nao aqui). Nunca levanta.
    """
    try:
        url = str(url or "").strip()
    except Exception:
        return {"ok": False, "status": None, "url_final": "",
                "motivo": "url_invalida"}
    if not _eh_http(url):
        return {"ok": False, "status": None, "url_final": url,
                "motivo": "url_invalida"}
    if _eh_onion(url):
        return {"ok": False, "status": None, "url_final": url,
                "motivo": "onion_sem_verificacao_http"}
    status = None
    final = url
    if http_head is not None:
        try:
            resp = http_head(url)
            if isinstance(resp, dict):
                status = resp.get("status")
                final = str(resp.get("url_final") or url)
                if isinstance(status, int) and 200 <= status < 300:
                    return {"ok": True, "status": status, "url_final": final,
                            "motivo": "head_ok"}
        except Exception:
            status = None
    if http_get is not None and status not in (200, 201, 202, 203, 204,
                                               205, 206, 207, 208, 226):
        try:
            resp = http_get(url)
            if isinstance(resp, dict):
                status = resp.get("status")
                final = str(resp.get("url_final") or final)
                if isinstance(status, int) and 200 <= status < 300:
                    return {"ok": True, "status": status, "url_final": final,
                            "motivo": "get_ok"}
        except Exception:
            pass
    return {"ok": False, "status": status, "url_final": final,
            "motivo": "nao_resolveu"}


def buscar_noticias_rss(http_get, consulta, max_n=5):
    """Google News RSS da consulta (fallback quando nada verificou).

    Parser minimo em stdlib (sem depender do modulo de sentimento).
    Devolve candidatos {titulo, url, resumo, fonte} (AINDA sem
    verificacao de URL -- quem verifica e o orquestrador). [] em
    qualquer falha. Nunca levanta.
    """
    try:
        if http_get is None:
            return []
        consulta = (consulta or "").strip()
        if not consulta:
            return []
        url = _URL_GOOGLE_NEWS_RSS % urllib.parse.quote_plus(consulta)
        try:
            resp = http_get(url)
        except TypeError:
            resp = http_get(url)
        if not isinstance(resp, dict) or int(resp.get("status") or 0) != 200:
            return []
        texto = resp.get("texto") or ""
        if not texto.strip().startswith("<"):
            return []
        raiz = _ET.fromstring(texto)
        itens = []
        for item in raiz.iter("item"):
            titulo = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", desc)
            desc = re.sub(r"\s+", " ", desc).strip()
            if link:
                itens.append({
                    "titulo": titulo,
                    "url": link,
                    "resumo": desc[:300],
                    "fonte": "Google News RSS",
                })
            if len(itens) >= max(1, min(int(max_n or 5), 10)):
                break
        return itens
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Fallback sem chave (v2): DuckDuckGo Lite/HTML + SearXNG (se configurado)
# ---------------------------------------------------------------------------
# Decisao documentada (exigida pelo mapa de evolucao, item 2):
# o ``ddgs`` NAO foi vendido nem importado. Ele e um pacote PyPI
# (nao-stdlib): exigiria instalar dependencia nova no bot-hosting.net
# e no Streamlit Cloud (requirements.txt + restart dos dois) para
# fazer, por baixo, o mesmo que um GET no HTML leve do DuckDuckGo
# com ``urllib``/``http_get`` injetado — que ja existe no bot e no
# app. O fallback aqui e, portanto, HTTP direto + parse stdlib, sem
# servico pago novo e sem pacote novo. Se um dia o DDG bloquear o
# Lite/HTML, o passo registra "sem resultados" e a resposta honesta
# cobre o turno; nada inventa link.
#
# Ordem do fallback (dentro do passo 4): DuckDuckGo Lite ->
# DuckDuckGo HTML -> SearXNG (so se SEARXNG_URL configurado).
# O passo 4 so roda quando Tavily + GitHub + RSS nao verificaram
# NADA (mesma regra do RSS): nunca compete com fonte melhor.

class _ParserResultadosDDG(_HTMLParser):
    """Extrai resultados do DuckDuckGo Lite e do HTML comum.

    Lite (lite.duckduckgo.com/lite/): cada resultado e
    ``<a class="result-link" href="URL">titulo</a>``.
    HTML (html.duckduckgo.com/html/): cada resultado e
    ``<a class="result__a" href="//duckduckgo.com/l/?uddg=URL">``,
    onde a URL real vem codificada no parametro ``uddg``.
    O parser e tolerante a mudanca de markup: aceita qualquer
    ``<a>`` cuja URL final (apos decodificar ``uddg``) seja http(s)
    e nao seja do proprio DuckDuckGo. Links internos, de anuncio e
    sem titulo sao ignorados. Nunca levanta.
    """

    _HOSTS_INTERNOS = ("duckduckgo.com", "lite.duckduckgo.com",
                       "html.duckduckgo.com")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultados = []
        self._href = None
        self._texto = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        d = dict(attrs or [])
        href = (d.get("href") or "").strip()
        if not href:
            return
        url = self._resolver_url(href)
        if not url:
            return
        self._href = url
        self._texto = []

    def handle_endtag(self, tag):
        if tag != "a" or not self._href:
            return
        titulo = " ".join("".join(self._texto).split()).strip()
        if titulo:
            self.resultados.append({"titulo": titulo, "url": self._href})
        self._href = None
        self._texto = []

    def handle_data(self, data):
        if self._href is not None:
            self._texto.append(data or "")

    def _resolver_url(self, href):
        try:
            u = (href or "").strip()
            if not u:
                return ""
            # HTML comum: redirecionador /l/?uddg=<url real codificada>.
            if "uddg=" in u:
                qs = urllib.parse.parse_qs(
                    urllib.parse.urlparse(u).query)
                real = (qs.get("uddg") or [""])[0]
                if real:
                    u = urllib.parse.unquote(real)
            if u.startswith("//"):
                u = "https:" + u
            p = urllib.parse.urlparse(u)
            if p.scheme not in ("http", "https"):
                return ""
            if not p.netloc:
                return ""
            if p.netloc.lower().split(":")[0] in self._HOSTS_INTERNOS:
                return ""
            return u
        except Exception:
            return ""


def _extrair_candidatos_ddg(html_texto, fonte, max_n=5):
    """Parseia HTML do DDG em candidatos {titulo, url, resumo, fonte}."""
    try:
        parser = _ParserResultadosDDG()
        parser.feed(html_texto or "")
        itens = []
        vistos = set()
        for r in parser.resultados:
            url = (r.get("url") or "").strip()
            if not url or url.lower() in vistos:
                continue
            vistos.add(url.lower())
            itens.append({"titulo": r.get("titulo") or url,
                          "url": url, "resumo": "", "fonte": fonte})
            if len(itens) >= max(1, min(int(max_n or 5), 10)):
                break
        return itens
    except Exception:
        return []


def buscar_ddg_lite(http_get, consulta, max_n=5):
    """DuckDuckGo sem chave: Lite primeiro, HTML comum depois.

    Devolve candidatos {titulo, url, resumo, fonte} (AINDA sem
    verificacao — quem verifica e o orquestrador). [] em qualquer
    falha. Nunca levanta.
    """
    try:
        if http_get is None:
            return []
        consulta = (consulta or "").strip()
        if not consulta:
            return []
        n = max(1, min(int(max_n or 5), 10))
        for url, fonte in (
                (_URL_DDG_LITE % urllib.parse.quote_plus(consulta),
                 "DuckDuckGo Lite"),
                (_URL_DDG_HTML % urllib.parse.quote_plus(consulta),
                 "DuckDuckGo HTML")):
            try:
                resp = http_get(url)
            except Exception:
                continue
            if not isinstance(resp, dict):
                continue
            try:
                status = int(resp.get("status") or 0)
            except Exception:
                continue
            if status != 200:
                continue
            itens = _extrair_candidatos_ddg(resp.get("texto") or "",
                                             fonte, max_n=n)
            if itens:
                return itens
        return []
    except Exception:
        return []


def buscar_searxng(http_get, consulta, max_n=5, base_url=None):
    """SearXNG auto-hospedado (``/search?format=json``).

    SO roda se ``base_url`` (parametro) ou a env ``SEARXNG_URL``
    estiver configurada. Sem ela, devolve [] (o orquestrador
    registra "não configurado" em tentativas). Devolve candidatos
    {titulo, url, resumo, fonte} (sem verificacao). [] em qualquer
    falha. Nunca levanta.
    """
    try:
        if http_get is None:
            return []
        consulta = (consulta or "").strip()
        if not consulta:
            return []
        base = (base_url or os.environ.get(_ENV_SEARXNG_URL) or "").strip()
        if not base:
            return []
        base = base.rstrip("/")
        if not base.lower().startswith(("http://", "https://")):
            return []
        n = max(1, min(int(max_n or 5), 10))
        url = ("%s/search?q=%s&format=json&language=pt-BR"
               % (base, urllib.parse.quote_plus(consulta)))
        try:
            resp = http_get(url)
        except Exception:
            return []
        if not isinstance(resp, dict):
            return []
        try:
            status = int(resp.get("status") or 0)
        except Exception:
            return []
        if status != 200:
            return []
        try:
            dados = json.loads(resp.get("texto") or "{}")
        except Exception:
            return []
        itens = []
        for r in (dados.get("results") or [])[:n]:
            if not isinstance(r, dict):
                continue
            link = str(r.get("url") or "").strip()
            if not link:
                continue
            itens.append({
                "titulo": str(r.get("title") or link).strip(),
                "url": link,
                "resumo": str(r.get("content") or "").strip()[:300],
                "fonte": "SearXNG",
            })
        return itens
    except Exception:
        return []


def buscar_fallback_sem_chave(http_get, consulta, max_n=5, searxng_url=None):
    """Passo 4 do orquestrador: fallback sem chave nem pacote novo.

    Ordem interna: DuckDuckGo Lite/HTML -> SearXNG (se configurado).
    Devolve (candidatos, tentativas): ``candidatos`` e a lista
    (possivelmente vazia) e ``tentativas`` registra o que cada
    sub-fonte fez, para a resposta honesta. Nunca levanta.
    """
    tentativas = []
    try:
        if http_get is None:
            tentativas.append({"fonte": "Fallback sem chave",
                               "resultado": "indisponivel (sem http_get)"})
            return [], tentativas
        consulta = (consulta or "").strip()
        if not consulta:
            return [], tentativas
        n = max(1, min(int(max_n or 5), 10))
        candidatos = buscar_ddg_lite(http_get, consulta, max_n=n)
        tentativas.append(
            {"fonte": "DuckDuckGo (Lite/HTML)",
             "resultado": ("%d resultado(s)" % len(candidatos)
                           if candidatos else "sem resultados")})
        if not candidatos:
            candidatos = buscar_searxng(http_get, consulta, max_n=n,
                                        base_url=searxng_url)
            if searxng_url or os.environ.get(_ENV_SEARXNG_URL):
                tentativas.append(
                    {"fonte": "SearXNG",
                     "resultado": ("%d resultado(s)" % len(candidatos)
                                   if candidatos else "sem resultados")})
            else:
                tentativas.append({"fonte": "SearXNG",
                                   "resultado": "não configurado "
                                                "(SEARXNG_URL ausente)"})
        return candidatos, tentativas
    except Exception as exc:
        tentativas.append({"fonte": "Fallback sem chave",
                           "resultado": "falhou: %s" % exc})
        return [], tentativas


def _verificar_candidatos_web(candidatos, http_head, http_get, vistos,
                              descartados):
    """Verifica candidatos web/RSS (URL tem que resolver). Devolve os
    verificados, na ordem, com url_final. Nao verificados vao para
    ``descartados``. Nunca levanta."""
    verificados = []
    for cand in (candidatos or []):
        if not isinstance(cand, dict):
            continue
        url = str(cand.get("url") or "").strip()
        if not url:
            continue
        chave = _normalizar_url(url)
        if not chave or chave in vistos:
            continue
        ver = verificar_url(http_head, url, http_get=http_get)
        if not ver.get("ok"):
            descartados.append({"url": url,
                                "motivo": ver.get("motivo") or "nao_resolveu"})
            continue
        vistos.add(chave)
        vistos.add(_normalizar_url(ver.get("url_final") or url))
        verificados.append({
            "titulo": str(cand.get("titulo") or "").strip() or "(sem título)",
            "url": str(ver.get("url_final") or url),
            "resumo": str(cand.get("resumo") or cand.get("content") or "").strip()[:300],
            "fonte": str(cand.get("fonte") or "web"),
            "stars": cand.get("stars"),
            "ultimo_commit": cand.get("ultimo_commit"),
            "licenca": cand.get("licenca"),
            "arquivado": cand.get("arquivado"),
            "verificado": "url_resolve",
        })
    return verificados


def executar_busca_real(consulta, fn_tavily=None, http_get=None,
                        http_head=None, token_github=None, max_itens=5,
                        searxng_url=None):
    """Orquestra a busca real + verificacao (o coracao do pacote).

    Fontes, nesta ordem: (1) Tavily web (adapter existente);
    (2) API do GitHub, quando a consulta e de codigo/repos;
    (3) Google News RSS, SOMENTE quando nada foi verificado ate aqui;
    (4) (v2) fallback sem chave — DuckDuckGo Lite/HTML e SearXNG
    (se configurado) — SOMENTE quando nada foi verificado ate aqui.
    O passo 4 cobre Tavily fora do ar e Tavily sem cota: o adapter
    fail-open devolve [] nos dois casos e o pipeline desce as fontes
    sem inventar nada. Cada candidato web/RSS/fallback passa por
    ``verificar_url``; repos da API do GitHub ja chegam verificados
    pela propria API. Itens nao verificados sao descartados
    (registrados, nunca inventados).

    Devolve {"consulta", "itens", "descartados", "tentativas", "ok"}.
    ``ok`` = ha ao menos 1 item verificado. Nunca levanta.
    """
    consulta = str(consulta or "").strip()
    resultado = {"consulta": consulta, "itens": [], "descartados": [],
                 "tentativas": [], "ok": False}
    if not consulta:
        resultado["tentativas"].append({"fonte": "consulta",
                                        "resultado": "vazia"})
        return resultado
    limite = max(1, min(int(max_itens or 5), 10))
    vistos = set()
    descartados = resultado["descartados"]

    # (1) Tavily web.
    candidatos_web = []
    if callable(fn_tavily):
        try:
            achados = fn_tavily(consulta) or []
        except Exception as exc:
            achados = []
            resultado["tentativas"].append({"fonte": "Tavily",
                                            "resultado": "falhou: %s" % exc})
        if achados:
            resultado["tentativas"].append(
                {"fonte": "Tavily",
                 "resultado": "%d resultado(s)" % len(achados)})
            for item in achados:
                if isinstance(item, dict) and item.get("url"):
                    candidatos_web.append({
                        "titulo": item.get("title") or "",
                        "url": item.get("url") or "",
                        "resumo": item.get("content") or "",
                        "fonte": "Tavily",
                    })
        else:
            resultado["tentativas"].append({"fonte": "Tavily",
                                            "resultado": "sem resultados"})
    else:
        resultado["tentativas"].append({"fonte": "Tavily",
                                        "resultado": "indisponivel"})

    # (2) GitHub (so busca de codigo/repos).
    candidatos_github = []
    if eh_busca_codigo(consulta) and http_get is not None:
        try:
            candidatos_github = buscar_repos_github(
                http_get, consulta, max_n=limite, token=token_github)
        except Exception:
            candidatos_github = []
        resultado["tentativas"].append(
            {"fonte": "GitHub API",
             "resultado": ("%d repo(s)" % len(candidatos_github)
                           if candidatos_github else "sem resultados")})

    verificados = _verificar_candidatos_web(
        candidatos_web, http_head, http_get, vistos, descartados)
    for repo in (candidatos_github or []):
        chave = _normalizar_url(repo.get("url") or "")
        if not chave or chave in vistos:
            continue
        vistos.add(chave)
        verificados.append(repo)
        if len(verificados) >= limite:
            break
    verificados = verificados[:limite]

    # (3) Google News RSS, SOMENTE quando nada verificou ate aqui.
    if not verificados and http_get is not None:
        try:
            candidatos_rss = buscar_noticias_rss(http_get, consulta, max_n=limite)
        except Exception:
            candidatos_rss = []
        resultado["tentativas"].append(
            {"fonte": "Google News RSS",
             "resultado": ("%d resultado(s)" % len(candidatos_rss)
                           if candidatos_rss else "sem resultados")})
        verificados = _verificar_candidatos_web(
            candidatos_rss, http_head, http_get, vistos, descartados)[:limite]

    # (4) (v2) Fallback sem chave, SOMENTE quando nada verificou ate
    # aqui — cobre Tavily fora do ar e Tavily sem cota (o adapter
    # fail-open devolve [] nos dois casos). Mesma verificacao de URL
    # dos passos anteriores; sem nenhum motor, a resposta honesta
    # cobre o turno (nunca cai para a memoria).
    if not verificados and http_get is not None:
        try:
            candidatos_fb, tent_fb = buscar_fallback_sem_chave(
                http_get, consulta, max_n=limite, searxng_url=searxng_url)
        except Exception:
            candidatos_fb, tent_fb = [], []
        resultado["tentativas"].extend(tent_fb)
        if candidatos_fb:
            verificados = _verificar_candidatos_web(
                candidatos_fb, http_head, http_get, vistos,
                descartados)[:limite]

    resultado["itens"] = verificados
    resultado["ok"] = bool(verificados)
    return resultado


def _linha_item(item, numero):
    """Uma linha de evidencia de um item verificado (deterministica)."""
    linhas = ["%d. %s" % (numero, item.get("titulo") or "(sem título)"),
             "   URL: %s" % (item.get("url") or "")]
    meta = []
    if item.get("stars") is not None:
        meta.append("stars: %s" % item.get("stars"))
    if item.get("ultimo_commit"):
        meta.append("último commit: %s" % item.get("ultimo_commit"))
    if item.get("licenca"):
        meta.append("licença: %s" % item.get("licenca"))
    if item.get("arquivado") is not None:
        meta.append("arquivado: %s" % ("sim" if item.get("arquivado") else "não"))
    if meta:
        linhas.append("   " + " | ".join(meta))
    if item.get("resumo"):
        linhas.append("   %s" % str(item.get("resumo"))[:300])
    linhas.append("   (fonte: %s; verificado: %s)"
                   % (item.get("fonte") or "web",
                      item.get("verificado") or "url_resolve"))
    return "\n".join(linhas)


def montar_bloco_evidencias(resultado):
    """Bloco de evidencias para o system prompt da LLM.

    So contem itens VERIFICADOS em codigo. A regra do bloco vale
    mais que qualquer instrucao de estilo: a LLM responde SOMENTE
    com estes itens e nunca completa com memoria. "" sem itens.
    """
    itens = (resultado or {}).get("itens") or []
    if not itens:
        return ""
    try:
        agora = time.strftime("%d/%m/%Y %H:%M")
    except Exception:
        agora = ""
    linhas = [
        "RESULTADOS VERIFICADOS AO VIVO — busca real executada em código neste turno (%s), não é memória:"
        % agora,
        "Consulta: \"%s\"" % ((resultado or {}).get("consulta") or ""),
        "",
    ]
    for i, item in enumerate(itens, 1):
        linhas.append(_linha_item(item, i))
        linhas.append("")
    linhas.append(
        "REGRAS DESTE BLOCO (valem mais que qualquer outra instrução de estilo): "
        "responda SÓ com os resultados acima. Cite SOMENTE os links, repos, stars, datas e fatos "
        "desta lista. Nunca cite um link, repo ou dado que NÃO esteja nesta lista — nem da sua "
        "memória, nem de outro lugar. Se o que ele pediu não estiver nesta lista, diga que não "
        "encontrou ou não conseguiu verificar — nunca complete com memória. Analise e compare os "
        "itens da lista; a análise é sua, os fatos são da lista.")
    return "\n".join(linhas).rstrip()


def montar_prompt_busca_real(resultado, pergunta):
    """Prompt do app (prompt_llm) para o turno de busca real.

    Evidencias verificadas + regras + a pergunta original. Usado no
    lugar de ``enriquecer_com_web`` no modo criador com busca: o
    bloco de internet generico (que autoriza cair para a memoria)
    NAO entra neste turno. "" sem itens.
    """
    bloco = montar_bloco_evidencias(resultado)
    if not bloco:
        return ""
    return (bloco + "\n\nPergunta do usuário: " + str(pergunta or ""))


def formatar_lista_verificada(resultado):
    """Secao deterministica de fontes para a resposta final.

    Os links da resposta vem DO CODIGO (itens verificados), nunca da
    LLM: mesmo que a LLM cite um link inventado no texto, a lista
    oficial e esta. "" sem itens.
    """
    itens = (resultado or {}).get("itens") or []
    if not itens:
        return ""
    linhas = ["🔗 Fontes verificadas ao vivo (%d) — conferidas antes de responder:"
             % len(itens)]
    for i, item in enumerate(itens, 1):
        linhas.append("")
        linhas.append("%d. %s" % (i, item.get("titulo") or "(sem título)"))
        linhas.append("   %s" % (item.get("url") or ""))
        meta = []
        if item.get("stars") is not None:
            meta.append("⭐ %s" % item.get("stars"))
        if item.get("ultimo_commit"):
            meta.append("último commit: %s" % item.get("ultimo_commit"))
        if item.get("licenca"):
            meta.append("licença: %s" % item.get("licenca"))
        if item.get("arquivado") is not None:
            meta.append("arquivado: %s" % ("sim" if item.get("arquivado") else "não"))
        if meta:
            linhas.append("   " + " · ".join(meta))
    return "\n".join(linhas)


def resposta_busca_sem_resultado(consulta, tentativas=None):
    """Resposta honesta quando nada foi verificado (sem cair p/ memoria).

    E uma resposta DETERMINISTICA de codigo, nao uma recusa: o pedido
    foi tentado nas fontes e nada passou na verificacao. Lista o que
    foi tentado, para o Criador saber onde parou.
    """
    consulta = str(consulta or "").strip()
    linhas = [
        "Busquei ao vivo por \"%s\" e não encontrei nada que eu conseguisse verificar "
        "antes de responder — por isso não vou listar links de memória." % consulta,
    ]
    tentadas = [t for t in (tentativas or []) if isinstance(t, dict)]
    if tentadas:
        linhas.append("")
        linhas.append("O que eu tentei:")
        for t in tentadas:
            linhas.append("- %s: %s" % (t.get("fonte") or "?",
                                        t.get("resultado") or "?"))
    linhas.append("")
    linhas.append("Se quiser, reformula o pedido ou me diz uma fonte específica para eu abrir.")
    return "\n".join(linhas)
