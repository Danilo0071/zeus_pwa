"""Agente navegador autônomo do Zeus (roda no Codespace dele).

Danilo pede em linguagem natural -> plano de passos -> daemon executa no
Chromium visível do desktop (noVNC): navega, clica, preenche, busca,
extrai resultado e devolve. Para em login/senha/captcha/pagamento e pede
autorização (cartão): Danilo autoriza na tela, sessão fica no perfil
persistente do Chromium. Nunca digita senha/cartão, nunca compra sozinho.
"""
import re
from urllib.parse import quote_plus

SITES = {
    "github": "https://github.com", "gmail": "https://mail.google.com",
    "youtube": "https://www.youtube.com", "spotify": "https://open.spotify.com",
    "amazon": "https://www.amazon.com.br",
    "mercado livre": "https://www.mercadolivre.com.br",
    "n8n": "https://community.n8n.io", "google": "https://www.google.com",
    "duckduckgo": "https://duckduckgo.com", "bing": "https://www.bing.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "streamlit": "https://share.streamlit.io",
    "bot-hosting": "https://bot-hosting.net", "bot hosting": "https://bot-hosting.net",
    "binance": "https://www.binance.com", "wikipedia": "https://pt.wikipedia.org",
}
_VERBOS = (r"entra|entre|acessa|acesse|abre|abra|abrir|vai|vá|navega|navegue|"
           r"busca|busque|pesquisa|pesquise|procura|procure|verifica|verifique|"
           r"confere|confira|olha|olhe|preenche|preencha|clica|clique|faz|faça|"
           r"login|loga|logue")
_SINAIS_LOGIN = ("password", "senha", "sign in", "log in", "entrar na sua conta",
                 "fazer login", "captcha", "não sou um robô", "verify you are human",
                 "código de verificação", "two-factor", "autenticação")
_SINAIS_PAGAMENTO = ("checkout", "finalizar compra", "pagar agora", "número do cartão",
                     "card number", "cvv", "pix copia")

def _norm(t):
    return re.sub(r"\s+", " ", (t or "").strip().lower())

def interpretar_pedido(texto):
    """Pedido natural -> plano {objetivo, url_inicial, passos[]} ou None."""
    t = (texto or "").strip()
    baixo = _norm(t)
    if len(baixo) < 4 or not re.search(r"\b(%s)\b" % _VERBOS, baixo):
        return None
    url = None
    m = re.search(r"(https?://\S+|www\.\S+)", t)
    if m:
        url = m.group(1).rstrip(".,)")
        if not url.startswith("http"):
            url = "https://" + url
    site = None
    if not url:
        for nome in sorted(SITES, key=len, reverse=True):
            if re.search(r"\b%s\b" % re.escape(nome), baixo):
                site, url = nome, SITES[nome]
                break
    # consulta: depois de busca/procura/pesquisa ... (por|de)? X (no|na site)?
    consulta = None
    m = re.search(r"(?:busca|busque|pesquisa|pesquise|procura|procure)\s+"
                  r"(?:por\s+|de\s+)?(.+?)(?:\s+(?:no|na|em)\s+(?:%s)\b.*)?$"
                  % "|".join(re.escape(s) for s in SITES), baixo)
    if m:
        consulta = m.group(1).strip(" .\"'")
        consulta = consulta.split(" e me traz")[0].split(" e traz")[0].strip()
    quer_login = bool(re.search(r"\b(login|loga|logue|entra na minha conta|"
                                r"acessa minha conta)\b", baixo))
    if not url and not consulta:
        return None
    if not url:
        url = "https://duckduckgo.com/?q=" + quote_plus(consulta)
        passos = [{"acao": "abrir", "url": url}, {"acao": "extrair"}]
    else:
        passos = [{"acao": "abrir", "url": url}]
        if consulta and site not in ("google", "duckduckgo", "bing"):
            passos.append({"acao": "buscar_no_site", "consulta": consulta})
        if quer_login:
            passos.append({"acao": "abrir", "url": url.rstrip("/") + "/login"})
        passos.append({"acao": "extrair"})
    return {"objetivo": t, "site": site, "url_inicial": url,
            "consulta": consulta, "quer_login": quer_login, "passos": passos}

def detectar_parada(url, titulo, texto):
    u=(url or "").lower(); t=((titulo or "")+" "+(texto or "")).lower()
    if any(x in u for x in ("/checkout","/pagamento","/payment")) or any(x in t for x in ("numero do cartao","número do cartão","card number","dados do cartao","dados do cartão","cartao de credito","cartão de crédito")):
        return {"tipo":"pagamento","motivo":"tela de pagamento/cartao detectada"}
    if any(x in u for x in ("/login","/signin","/sign-in","/entrar")) or (("senha" in t or "password" in t) and any(x in t for x in ("entrar","sign in","login","acessar"))):
        return {"tipo":"login","motivo":"tela de login detectada"}
    return None

def _texto_pagina(page):
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''") or ""
    except Exception:
        try:
            return page.inner_text("body")
        except Exception:
            return ""

def _links(page, limite=8):
    try:
        brutos = page.evaluate(
            "() => Array.from(document.querySelectorAll('a[href]'))"
            ".slice(0,60).map(a=>[a.innerText.trim().slice(0,90), a.href])")
    except Exception:
        return []
    vistos, saida = set(), []
    for titulo, href in brutos or []:
        if titulo and href.startswith("http") and href not in vistos:
            vistos.add(href)
            saida.append({"titulo": titulo, "url": href})
            if len(saida) >= limite:
                break
    return saida

def _buscar_no_site(page, consulta):
    seletores = ("input[type=search]", "input[name=q]", "input[name=query]",
                 "input[placeholder*='usca' i]", "input[placeholder*='earch' i]",
                 "input[type=text]")
    for sel in seletores:
        try:
            campo = page.locator(sel).first
            if campo.count() and campo.is_visible():
                campo.fill(consulta)
                campo.press("Enter")
                page.wait_for_timeout(2500)
                return True
        except Exception:
            continue
    return False

def executar_plano(page, plano, novnc_url=""):
    """Executa no Chromium visível. Devolve resultado p/ responder ao Danilo."""
    passos_feitos = []
    for passo in plano.get("passos", []):
        acao = passo.get("acao")
        if acao == "abrir":
            page.goto(passo["url"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(1500)
            passos_feitos.append("abriu " + passo["url"])
        elif acao == "buscar_no_site":
            _url_antes = page.url
            ok = _buscar_no_site(page, passo["consulta"])
            if ok and page.url == _url_antes:
                ok = False
            if not ok:
                from urllib.parse import quote_plus, urlparse
                host=urlparse(page.url).netloc; q=quote_plus(passo["consulta"])
                alvo=("https://github.com/search?q="+q+"&type=repositories") if "github.com" in host else ("https://"+host+"/search?q="+q)
                page.goto(alvo, wait_until="domcontentloaded", timeout=45000); page.wait_for_timeout(2500); ok=True
            passos_feitos.append(("buscou no site: " if ok else
                                  "campo de busca não achado p/: ")
                                 + passo["consulta"])
        elif acao == "clicar":
            page.get_by_text(passo["texto"], exact=False).first.click(timeout=8000)
            page.wait_for_timeout(1500)
            passos_feitos.append("clicou: " + passo["texto"])
        parada = detectar_parada(page.url, page.title(), _texto_pagina(page))
        if parada:
            return {"status": "aguardando_autorizacao", "parada": parada,
                    "url_final": page.url, "titulo": page.title(),
                    "passos_feitos": passos_feitos,
                    "cartao": {"tipo": parada["tipo"], "tela": novnc_url,
                               "instrucao": "Danilo: abre a tela do computador, "
                               "autoriza/faz login aí; a sessão fica salva no "
                               "Zeus e ele continua sozinho depois."},
                    "resumo": "Parei em %s (%s). Preciso da sua autorização "
                              "na tela do computador." % (parada["tipo"], page.url)}
    texto = re.sub(r"\n{3,}", "\n\n", _texto_pagina(page)).strip()
    return {"status": "concluido", "url_final": page.url,
            "titulo": page.title(), "passos_feitos": passos_feitos,
            "trecho": texto[:2500], "links": _links(page),
            "resumo": "Tarefa feita no navegador do Zeus: " + page.title()
                      + " (" + page.url + ")"}
