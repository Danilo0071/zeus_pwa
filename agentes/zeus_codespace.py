"""Ponte Zeus -> Codespace: pedido de busca abre o navegador no desktop.
Bloco31 correcao14: daemon COMPLETO com ferramenta anuncio31 neste
arquivo (sync do restart nao reverte mais; snippet solto apagado)."""
import html, json, os, re, socket, subprocess, sys, time, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

NOVNC_URL = os.environ.get("ZEUS_CODESPACES_NOVNC_URL", "https://special-train-7v7gvwp546rwhrxxw-6080.app.github.dev/vnc.html?autoconnect=true&resize=scale")
CLONE = Path(os.environ.get("ZEUS_PONTE_CLONE", "/tmp/zeus-ponte-codespace"))

def _orcamento31(inicio, total_s=45.0):  # correcao14: cabe na sonda 55s + push
    # correcao13: orcamento unico do job anuncio31. Servidor sonda
    # o daemon por 60s (start403); daemon devolve em <=50s p/
    # sobrar fila/poll/push. Playwright oficial: timeout por
    # chamada (goto/locator) limita cada operacao, nao o job
    # inteiro -- o teto do job e este deadline cooperativo.
    # https://playwright.dev/python/docs/api/class-page
    return inicio + total_s

def _restante31(deadline):
    return max(0.0, deadline - time.monotonic())

def extrair_busca(texto):
    t = (texto or "").strip()
    m = re.match(r"(?is)^(?:zeus[, ]*)?(?:abre|abra|abrir)\s+(https?://\S+|www\.\S+)\s*$", t)
    if m:
        u = m.group(1)
        return {"acao": "abrir_url", "url": u if u.startswith("http") else "https://" + u, "consulta": u}
    m = re.match(r"(?is)^(?:zeus[, ]*)?(?:abre|abra|abrir)\s+(?:o navegador\s+)?(?:e\s+)?(?:busca|busque|pesquisa|pesquise|procura|procure)\s+(?:por\s+)?(.+)$", t)
    if not m:
        m = re.match(r"(?is)^(?:zeus[, ]*)?(?:busca|busque|pesquisa|pesquise|procura|procure)(?:\s+(?:na web|na internet|no navegador|no google|no computador|no codespace))?\s*[:\-]?\s+(?:por\s+)?(.+)$", t)
    if not m:
        return None
    q = m.group(1).strip().strip(chr(34))
    if len(q) < 3:
        return None
    return {"acao": "buscar", "consulta": q, "url": "https://duckduckgo.com/?q=" + quote_plus(q)}

def pedir_busca_codespace(texto, origem="zeus"):
    dados = extrair_busca(texto)
    if not dados:
        return None
    dados.update({"destino": "codespace", "origem": origem, "novnc_url": NOVNC_URL})
    try:
        from agentes.zeus_ponte_muse import adaptador_github, escalar_para_muse
    except Exception:
        from zeus_ponte_muse import adaptador_github, escalar_para_muse
    r = escalar_para_muse(adaptador_github(), dados["consulta"], tipo="busca_codespace", origem=origem, chat_id="zeus_chat", dados=dados, prefixo="ZC")
    if r.get("ok"):
        return ("🌐 Navegador aberto no Codespace (busca_codespace) para: **" + dados["consulta"] + "**. "
                "Ele abre sozinho em segundos, sem abrir o GitHub. Tela do computador: " + NOVNC_URL + " (pedido " + str(r.get("job_id")) + ").")
    return "⚠️ Não consegui mandar a busca para o Codespace agora: " + str(r.get("erro") or r)

def pedir_tarefa_navegador(texto, origem="zeus_chat"):
    """Pedido natural -> agente navegador autônomo no Codespace do Zeus."""
    try:
        from agentes.zeus_navegador_agente import interpretar_pedido
        from agentes.zeus_ponte_muse import adaptador_github, escalar_para_muse
    except Exception:
        from zeus_navegador_agente import interpretar_pedido
        from zeus_ponte_muse import adaptador_github, escalar_para_muse
    plano = interpretar_pedido(texto)
    if not plano:
        return None
    dados = {"destino": "codespace", "origem": origem, "novnc_url": NOVNC_URL,
             "plano": plano, "consulta": plano.get("consulta") or texto,
             "url": plano["url_inicial"]}
    r = escalar_para_muse(adaptador_github(), texto[:500],
                          tipo="tarefa_navegador", origem=origem,
                          chat_id="zeus_chat", dados=dados, prefixo="ZC")
    if r.get("ok"):
        return ("🤖 Eu mesmo vou fazer no meu computador (Codespace): **"
                + texto.strip() + "**. Navego, clico e busco sozinho; se "
                "pedir login, paro e te mando o cartão de autorização. "
                "Tela ao vivo: " + NOVNC_URL + " (pedido "
                + str(r.get("job_id")) + ").")
    return "⚠️ Não consegui acionar meu navegador agora: " + str(r.get("erro") or r)

def resultado_agente(texto):
    """'resultado do agente' no app -> ultimo resultado ZC da ponte."""
    t=(texto or "").lower()
    if not re.search(r"(resultado|status|resposta).{0,30}(agente|navegador|codespace)", t):
        return None
    try:
        from agentes.zeus_ponte_muse import adaptador_github
        gh=adaptador_github()
        if not gh: return "Resultado do agente: ponte sem token agora."
        m=re.search(r"ZC-\d{8}-\d{6}-[A-Z0-9]+", texto or "")
        if m:
            nome=m.group(0)+".json"
        else:
            st,corpo=gh._req("GET", gh._url_conteudo("ponte_muse/resultados")+"?ref="+gh.branch)
            try: corpo=json.loads(corpo) if isinstance(corpo,(bytes,str)) else corpo
            except Exception: corpo=[]
            nomes=sorted([x.get("name","") for x in corpo if isinstance(x,dict) and x.get("name","").startswith("ZC-")], reverse=True) if st==200 and isinstance(corpo,list) else []
            if not nomes: return "Resultado do agente: ainda nao ha resultado gravado."
            nome=nomes[0]
        r=gh.ler_texto("ponte_muse/resultados/"+nome)
        if not r.get("ok"): return "Resultado do agente: nao consegui ler "+nome
        d=json.loads(r.get("texto") or r.get("conteudo") or "{}"); res=d.get("resultado") or d
        linhas=["Resultado do agente ("+nome[:-5]+"): status="+str(res.get("status") or d.get("status") or "?")]
        if res.get("resumo"): linhas.append(str(res["resumo"]))
        if res.get("titulo"): linhas.append("Titulo: "+str(res["titulo"]))
        if res.get("url_final"): linhas.append("URL final: "+str(res["url_final"]))
        for lk in (res.get("links") or [])[:8]:
            if isinstance(lk,dict): linhas.append("- "+str(lk.get("texto") or "link")+": "+str(lk.get("href") or lk.get("url") or ""))
        if res.get("cartao"): linhas.append("Autorizacao na tela: "+NOVNC_URL)
        if res.get("erro"): linhas.append("Erro: "+str(res["erro"]))
        return chr(10).join(linhas)
    except Exception as e:
        return "Resultado do agente: erro ao consultar: "+str(e)


def interceptar(texto):
    return resultado_agente(texto) or pedir_tarefa_navegador(texto) or pedir_busca_codespace(texto, origem="zeus_chat")

def interceptar_app(texto):
    """App iPhone (/conversa): pedido natural de entrar em site/pagina
    vai DIRETO pro navegador do Zeus, antes de memoria/LLM (rapido e
    sem cair no 'nao achei a acao exata' do classificador github).
    Busca comum sem site continua no fluxo normal do app."""
    r = resultado_agente(texto)
    if r:
        return r
    try:
        from agentes.zeus_navegador_agente import interpretar_pedido
    except Exception:
        from zeus_navegador_agente import interpretar_pedido
    plano = interpretar_pedido(texto)
    if plano and (plano.get("site") or plano.get("quer_login")
                  or "://" in (plano.get("url_inicial") or "")
                  and "duckduckgo.com/?q=" not in plano["url_inicial"]):
        return pedir_tarefa_navegador(texto, origem="app")  # v108: "zeus_app" nao esta em ORIGENS da ponte; toda tarefa do app falhava
    return None

def _porta_aberta(p):
    s = socket.socket(); s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", p)) == 0
    finally:
        s.close()

def garantir_desktop():
    if not _porta_aberta(5901):
        Path.home().joinpath(".vnc").mkdir(exist_ok=True)
        xs = Path.home() / ".vnc" / "xstartup"
        xs.write_text("#!/bin/sh\nunset SESSION_MANAGER\nunset DBUS_SESSION_BUS_ADDRESS\nexec dbus-launch --exit-with-session startxfce4\n")
        xs.chmod(0o755)
        subprocess.run(["vncserver", ":1", "-geometry", "1280x800", "-depth", "24", "-localhost", "yes", "-SecurityTypes", "None"], check=False)
    if not _porta_aberta(6080):
        with open("/tmp/novnc.log", "ab") as log:
            subprocess.Popen(["websockify", "--web=/usr/share/novnc", "6080", "localhost:5901"], stdout=log, stderr=log, start_new_session=True)
    for _ in range(30):
        if _porta_aberta(5901) and _porta_aberta(6080):
            return True
        time.sleep(0.5)
    return False

def abrir_no_navegador(url):
    garantir_desktop()
    env = dict(os.environ, DISPLAY=":1")
    with open("/tmp/chromium-zeus.log", "ab") as log:
        subprocess.Popen(["chromium", "--no-sandbox", "--disable-dev-shm-usage", "--start-maximized", "--no-first-run", "--remote-debugging-port=9222", "--user-data-dir=/tmp/chrome-zeus", url], env=env, stdout=log, stderr=log, start_new_session=True)
    time.sleep(3)
    return url


def _nome_codespace():
    # correcao10: ZEUS_CODESPACES_NAME ausente no host (diag c9) e a
    # lista /user/codespaces exige escopo codespace; o nome ja esta
    # no host do noVNC (<nome>-6080.app.github.dev). So o nome, sem
    # segredo. Env explicito continua mandando.
    nome=os.environ.get("ZEUS_CODESPACES_NAME","").strip().strip('"').strip("'")
    if nome: return nome,"env"
    m=re.match(r"https://([a-z0-9][a-z0-9-]*)-\d+\.app\.github\.dev",NOVNC_URL or "")
    return (m.group(1),"novnc") if m else ("","ausente")

def acordar_codespace_diag():
    """correcao10: start com diagnostico so de codigos/nomes.
    Oficial GitHub: POST /user/codespaces/{name}/start exige
    token com escopo codespace (classic/OAuth); token so de repo
    (ZEUS_GITHUB_TOKEN da ponte) recebe 403/404 e o c9 engolia
    isso num False, enfileirava job e queimava 28s. Aqui volta
    {ok,token_env,nome_fonte,estado,get_status,start_status,erro}
    sem valor de token. 409 = ja iniciando/disponivel."""
    import urllib.error, urllib.request
    token_env=token=""
    for nome_env in ("ZEUS_CODESPACES_TOKEN","ZEUS_GITHUB_TOKEN",
                     "GITHUB_API_KEY","GITHUB_TOKEN"):
        bruto=(os.environ.get(nome_env,"") or "").strip().strip('"').strip("'")
        if bruto.lower().startswith("bearer "): bruto=bruto[7:].strip()
        if bruto: token_env,token=nome_env,bruto; break
    nome,nome_fonte=_nome_codespace()
    diag={"ok":False,"token_env":token_env or "ausente",
          "nome_fonte":nome_fonte,"estado":"","get_status":0,
          "start_status":0,"erro":""}
    if not token: diag["erro"]="sem_token"; return diag
    headers={"Authorization":"Bearer "+token,
             "Accept":"application/vnd.github+json",
             "X-GitHub-Api-Version":"2022-11-28","User-Agent":"zeus"}
    def _req(metodo,url,corpo=None):
        req=urllib.request.Request(url,data=corpo,method=metodo,headers=headers)
        try:
            with urllib.request.urlopen(req,timeout=6) as resp:
                bruto=resp.read() or b"{}"
                try: dados=json.loads(bruto)
                except Exception: dados={}
                return resp.status,dados if isinstance(dados,dict) else {}
        except urllib.error.HTTPError as e:
            return e.code,{}
        except Exception:
            return 0,{}
    if not nome:
        st,dados=_req("GET","https://api.github.com/user/codespaces?per_page=20")
        diag["get_status"]=st
        lista=dados.get("codespaces") or []
        alvo=next((c for c in lista if "zeus_pwa" in str(
            (c.get("repository") or {}).get("full_name") or "")),None)
        alvo=alvo or (lista[0] if lista else None)
        if not alvo:
            diag["erro"]="lista_http%s_sem_codespace"%st; return diag
        nome=str(alvo.get("name") or ""); nome_fonte="lista"
        diag["nome_fonte"]=nome_fonte; diag["estado"]=str(alvo.get("state") or "")
    else:
        st,dados=_req("GET","https://api.github.com/user/codespaces/%s"%nome)
        diag["get_status"]=st; diag["estado"]=str(dados.get("state") or "")
    if diag["estado"]=="Available":
        diag["ok"]=True; diag["erro"]="ja_disponivel"; return diag
    if not nome:
        diag["erro"]="sem_nome"; return diag
    st,dados=_req("POST","https://api.github.com/user/codespaces/%s/start"%nome,b"{}")
    diag["start_status"]=st
    if dados.get("state"): diag["estado"]=str(dados["state"])
    if st in (200,201,202):
        diag["ok"]=True; diag["erro"]="start_aceito"; return diag
    if st==409:
        diag["ok"]=True; diag["erro"]="start_409_ja_iniciando"; return diag
    diag["erro"]=("start_http%s_escopo_codespace"%st if st in (401,403,404)
                  else "start_http%s"%st)
    return diag

def acordar_codespace():
    return bool(acordar_codespace_diag().get("ok"))


def pedir_ferramenta_computador(texto, ferramenta, dados_extra=None, origem="app"):
    """ARQUITETURA (Danilo 30/12): o computador e FERRAMENTA que o Zeus
    acessa como agente; o Zeus nao existe dentro dele. Cerebro,
    memoria e persona ficam FORA (servidor /conversa); o computador
    so EXECUTA (navegador, dark web via Tor, varredura de rede) e
    devolve o resultado pela fila ZC. Aqui o cerebro so valida e
    enfileira — nada executa neste processo."""
    try:
        from agentes.zeus_ponte_muse import adaptador_github, escalar_para_muse
    except Exception:
        from zeus_ponte_muse import adaptador_github, escalar_para_muse
    dados = {"destino": "codespace", "origem": origem,
             "novnc_url": NOVNC_URL, "ferramenta": ferramenta,
             "consulta": texto[:500]}
    dados.update(dados_extra or {})
    r = escalar_para_muse(adaptador_github(), texto[:500],
                          tipo="tarefa_navegador", origem=origem,
                          chat_id="zeus_chat", dados=dados, prefixo="ZC")
    if r.get("ok"):
        return {"ok": True, "job_id": r.get("job_id"),
                "resposta": ("Mandei pro meu computador executar, Danilo: "
                             "**" + texto.strip() + "**. Eu fico de fora "
                             "comandando; ele executa e me devolve o "
                             "resultado. Tela ao vivo: " + NOVNC_URL +
                             " (pedido " + str(r.get("job_id")) +
                             "). Me pergunta 'resultado do agente' que "
                             "eu leio pra voce.")}
    return {"ok": False, "job_id": None,
            "resposta": ("Nao consegui acionar meu computador agora: " +
                         str(r.get("erro") or r) +
                         ". Ele precisa estar ligado (Codespace).")}


def _executar_ferramenta_no_computador(dados):
    """Lado COMPUTADOR (daemon): executa a ferramenta pedida pelo
    cerebro e devolve resumo. Dark web = leitura via Tor
    (zeus_darkweb, filtros/compra banida dele); rede = zeus_seguranca
    (gates dele). Zeus nao mora aqui: isto e so a mao dele."""
    ferramenta = dados.get("ferramenta")
    try:
        if ferramenta in ("darkweb_buscar", "darkweb_abrir"):
            try:
                from agentes import zeus_darkweb as dw
            except Exception:
                import zeus_darkweb as dw
            if ferramenta == "darkweb_buscar":
                r = dw.buscar_darkweb(dados.get("termo") or "")
                texto = dw.formatar_resultados_busca(r)
            else:
                r = dw.abrir_pagina(dados.get("destino") or "")
                texto = dw.formatar_pagina_aberta(r)
            return {"status": "ok", "resumo": texto[:3500]}
        if ferramenta == "seguranca_rede":
            try:
                from agentes import zeus_seguranca as seg
            except Exception:
                import zeus_seguranca as seg
            resp = seg.responder(dados.get("consulta") or "")
            return {"status": "ok" if resp else "erro",
                    "resumo": (resp or "sem resultado da varredura")[:3500]}

        if ferramenta == "local37":
            # correcao37: OSM sem cadastro (Ipatinga elements=[])
            # nao prova ausencia; computador busca web, abre a
            # pagina do negocio e extrai nome/telefone/endereco/
            # horario da pagina (schema LocalBusiness/telefone/
            # endereco), fonte reserva rotulada no servidor.
            texto = dados.get("texto_local37") or dados.get("consulta") or ""
            cat = dados.get("categoria37") or "chaveiro"
            cidade = dados.get("cidade37") or ""
            consulta = ("%s 24 horas %s MG telefone endereco" % (cat, cidade)).strip()
            etapas = []
            # correcao3 bloco37: urllib primeiro (Bing RSS/DDG/Brave
            # oficiais de busca, sem captcha do navegador); o
            # UnboundLocalError era `html` variavel do anuncio31 na
            # mesma funcao sombreando o modulo html.
            import urllib.request as _ur37
            def _get37(url):
                req=_ur37.Request(url,headers={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Zeus/37","Accept-Language":"pt-BR"})
                with _ur37.urlopen(req,timeout=8) as r:
                    return r.read(600000).decode("utf-8","replace"),r.geturl()
            def _cand37(titulo,link):
                link=html.unescape(link or "").strip()
                if "uddg=" in link: link=urllib.parse.unquote(link.split("uddg=",1)[1].split("&")[0])
                mu=re.search(r"[?&]u=a1([^&]+)",link)
                if mu:
                    try:
                        import base64 as _b64; b=mu.group(1)
                        link=_b64.urlsafe_b64decode(b+"="*(-len(b)%4)).decode("utf-8","replace")
                    except Exception: return
                titulo=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",titulo or ""))).strip()
                if not link.startswith("http") or link in vistos: return
                if any(x in link for x in ("brave.com","bing.com","duckduckgo.com","google.com","facebook.com","instagram.com","youtube.com","meta.ai")): return
                alvo=(titulo+" "+link).lower()
                if cat not in alvo and "chave" not in alvo and "guincho" not in alvo: return
                vistos.add(link); candidatos.append({"titulo":titulo[:120],"url":link})
            def _extrair37(html_pag):
                # correcao4: endereco/geo da pagina: schema.org
                # LocalBusiness (address PostalAddress, geo,
                # telephone, openingHours), meta geo, link Maps
                # com coords, <address> e regex rua+numero.
                # https://schema.org/LocalBusiness
                tel=end=horario=None; lat=lon=None
                def _walk37(o):
                    nonlocal tel,end,horario,lat,lon
                    if isinstance(o,dict):
                        ad=o.get("address")
                        if isinstance(ad,dict) and not end:
                            end=", ".join(str(ad.get(k)) for k in ("streetAddress","addressLocality","addressRegion") if ad.get(k)) or None
                        elif isinstance(ad,str) and len(ad)>8 and not end: end=ad[:120]
                        geo=o.get("geo")
                        if isinstance(geo,dict) and lat is None:
                            try: lat,lon=float(geo["latitude"]),float(geo["longitude"])
                            except Exception: pass
                        if o.get("telephone") and not tel: tel=str(o["telephone"])[:30]
                        oh=o.get("openingHours")
                        if oh and not horario: horario="24 horas" if "00:00" in str(oh) and "23:59" in str(oh) else str(oh)[:60]
                        for v in o.values(): _walk37(v)
                    elif isinstance(o,list):
                        for v in o: _walk37(v)
                for _mj in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>',html_pag,re.S|re.I):
                    try: _walk37(json.loads(_mj.group(1).strip()))
                    except Exception: pass
                if lat is None:
                    _mg=re.search(r'geo\.position"[^>]+content="(-?\d+\.\d+)[;,](-?\d+\.\d+)"',html_pag) or re.search(r'!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)',html_pag) or re.search(r'[?&](?:q|query)=(-?\d+\.\d+),(-?\d+\.\d+)',html_pag)
                    if _mg:
                        try: lat,lon=float(_mg.group(1)),float(_mg.group(2))
                        except Exception: lat=lon=None
                texto_pag=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",html_pag)))
                if not tel:
                    mt=re.search(r"(?:\+?55\s*)?\(?31\)?\s*9?\d{4}[- ]?\d{4}",texto_pag)
                    if mt: tel=mt.group(0).strip()
                if not end:
                    ma=re.search(r"<address[^>]*>(.*?)</address>",html_pag,re.S|re.I)
                    if ma: end=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",ma.group(1)))).strip()[:120] or None
                if not end:
                    me=re.search(r"((?:Av\.?|Avenida|Rua|R\.|Rod\.?|Rodovia|Praca|Alameda|Travessa)\s+[^,;]{3,60},?\s*(?:n[\u00bao.]?\s*)?\d{1,6}(?:\s*[-,]\s*[^,;]{2,50}){0,2})",texto_pag)
                    if me: end=me.group(1).strip()[:120]
                if not horario and re.search(r"24\s*(horas|h)\b",texto_pag,re.I): horario="24 horas"
                if end and not re.search(r"\d",end): end=None  # so cidade nao e endereco
                if tel and re.search(r"0{5,}",re.sub(r"\D","",tel)): tel=None  # telefone falso de agregador
                return tel,end,horario,lat,lon,texto_pag
            def _score37(i):
                # correcao4: item com endereco/geo e DDD local na
                # frente; agregador/diretorio generico atras
                sc=0
                if i.get("endereco"): sc+=4
                if i.get("lat") is not None: sc+=3
                if i.get("telefone") and "31" in re.sub(r"\D","",i["telefone"])[:4]: sc+=2
                if i.get("horario"): sc+=1
                if any(x in i["url"] for x in ("locaisdobrasil","telelistas","guiamais","apontador","solutudo","cylex","hotfrog")): sc-=5
                return -sc
            itens=[]; vistos=set(); candidatos=[]
            _q37=urllib.parse.quote_plus(consulta)
            for _nome37,_url37 in (("bing_rss","https://www.bing.com/search?format=rss&q="+_q37),
                    ("ddg_lite","https://lite.duckduckgo.com/lite/?q="+_q37),
                    ("brave_http","https://search.brave.com/search?q="+_q37)):
                if len(candidatos)>=8: break
                try:
                    _h37,_=_get37(_url37)
                    if re.search(r"captcha|verify you are human",_h37,re.I):
                        etapas.append(_nome37+":captcha_fora"); continue
                    for _m37 in re.finditer(r"<item>.*?<title>(.*?)</title>.*?<link>(.*?)</link>",_h37,re.S):
                        _cand37(_m37.group(1),_m37.group(2))
                    for _m37 in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',_h37,re.S):
                        _cand37(_m37.group(2),_m37.group(1))
                        if len(candidatos)>=8: break
                    etapas.append("%s:cand%d"%(_nome37,len(candidatos)))
                except Exception as _e37:
                    etapas.append("%s:erro_%s"%(_nome37,type(_e37).__name__))
            for cand in candidatos[:8]:
                if len(itens)>=5: break
                try:
                    html_pag,url_final=_get37(cand["url"])
                    if re.search(r"captcha|verify you are human",html_pag,re.I):
                        etapas.append("pagina_captcha_fora"); continue
                    tel,end,horario,lat37,lon37,texto_pag=_extrair37(html_pag)
                    if cidade and cidade.lower() not in texto_pag.lower() and cidade.lower() not in url_final.lower():
                        etapas.append("pagina_sem_cidade"); continue
                    nome=re.split(r"\s*[|\-–—]\s*",cand["titulo"])[0].strip() or cand["url"]
                    if cat not in nome.lower() and "chave" not in nome.lower(): nome=(cat.capitalize()+" "+nome)[:120]
                    itens.append({"nome":nome[:120],"url":url_final,"telefone":tel,"endereco":end,"horario":horario,"lat":lat37,"lon":lon37,
                                  "fonte":re.sub(r"^https?://(www\.)?","",url_final).split("/")[0]})
                    etapas.append("pagina_http_item%d"%len(itens))
                except Exception as _e37:
                    etapas.append("pagina_http_erro_%s"%type(_e37).__name__)
            if itens:
                itens.sort(key=_score37)
                return {"status":"ok","executor":"codespace","itens37":itens[:5],
                        "etapas":";".join(etapas)[:500],
                        "resumo":"; ".join(i["nome"] for i in itens)[:500]}
            if not (_porta_aberta(5901) and _porta_aberta(6080)):
                garantir_desktop()
            if not _porta_aberta(9222):
                abrir_no_navegador("about:blank")
                for _ in range(20):
                    if _porta_aberta(9222): break
                    time.sleep(0.5)
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                nav = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
                ctx = nav.contexts[0] if nav.contexts else nav.new_context()
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                try:
                    page.set_default_timeout(6000)
                    page.set_default_navigation_timeout(10000)
                except Exception:
                    pass
                for nome_busca, url_busca in (
                        ("brave", "https://search.brave.com/search?q=" + urllib.parse.quote_plus(consulta)),
                        ("bing", "https://www.bing.com/search?q=" + urllib.parse.quote_plus(consulta) + "&setlang=pt-BR&cc=BR"),
                        ("ddg", "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote_plus(consulta))):
                    if candidatos: break
                    try:
                        page.goto(url_busca, wait_until="domcontentloaded", timeout=8000)
                        page.wait_for_timeout(800)
                        html_busca = page.content()
                        if re.search(r"captcha|nao sou um robo|verify you are human", html_busca, re.I):
                            etapas.append(nome_busca + ":captcha_fora"); continue
                        for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html_busca, re.S):
                            link = html.unescape(m.group(1)).strip()
                            if "uddg=" in link:
                                link = urllib.parse.unquote(link.split("uddg=", 1)[1].split("&")[0])
                            mu = re.search(r"[?&]u=a1([^&]+)", link)
                            if mu:
                                try:
                                    import base64 as _b64
                                    b = mu.group(1)
                                    link = _b64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "replace")
                                except Exception:
                                    continue
                            titulo = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
                            if not link.startswith("http") or link in vistos: continue
                            if any(x in link for x in ("brave.com", "bing.com", "duckduckgo.com", "google.com", "facebook.com", "instagram.com", "youtube.com")): continue
                            alvo = (titulo + " " + link).lower()
                            if cat not in alvo and "chave" not in alvo and "guincho" not in alvo: continue
                            vistos.add(link)
                            candidatos.append({"titulo": titulo[:120], "url": link})
                            if len(candidatos) >= 8: break
                        etapas.append("%s:cand%d" % (nome_busca, len(candidatos)))
                    except Exception as e:
                        etapas.append("%s:erro_%s" % (nome_busca, type(e).__name__))
                for cand in candidatos[:4]:
                    if len(itens) >= 3: break
                    try:
                        page.goto(cand["url"], wait_until="domcontentloaded", timeout=8000)
                        page.wait_for_timeout(500)
                        html_pag = page.content(); url_final = page.url
                        if re.search(r"captcha|nao sou um robo|verify you are human", html_pag, re.I):
                            etapas.append("pagina_captcha_fora"); continue
                        tel, end, horario, lat37, lon37, texto_pag = _extrair37(html_pag)
                        if cidade and cidade.lower() not in texto_pag.lower() and cidade.lower() not in url_final.lower():
                            etapas.append("pagina_sem_cidade"); continue
                        nome = cand["titulo"]
                        nome = re.split(r"\s*[|\-–—]\s*", nome)[0].strip() or cand["url"]
                        if cat not in nome.lower() and "chave" not in nome.lower():
                            nome = (cat.capitalize() + " " + nome)[:120]
                        itens.append({"nome": nome[:120], "url": url_final,
                                      "telefone": tel, "endereco": end,
                                      "lat": lat37, "lon": lon37,
                                      "horario": horario,
                                      "fonte": re.sub(r"^https?://(www\.)?", "", url_final).split("/")[0]})
                        etapas.append("pagina_item%d" % len(itens))
                    except Exception as e:
                        etapas.append("pagina_erro_%s" % type(e).__name__)
            itens.sort(key=_score37)
            return {"status": "ok" if itens else "sem_local",
                    "executor": "codespace", "itens37": itens[:5],
                    "etapas": ";".join(etapas)[:500],
                    "resumo": "; ".join(i["nome"] for i in itens)[:500]}
        if ferramenta == "anuncio31":
            os.environ["ZEUS_EXECUTOR31"] = "codespace"
            try:
                from agentes import zeus_app_servidor as srv
            except Exception:
                import zeus_app_servidor as srv
            texto = dados.get("texto_anuncio31") or dados.get("consulta") or ""
            def _ok(x):
                u = str(x.get("url") or "")
                return bool(srv._link_direto31(u) and (
                    srv._preco_completo31(str(x.get("trecho") or "") + " " +
                        str(x.get("trecho_pagina") or ""))[0]
                    or srv._preco_url31(u)))
            # correcao9 orcamento: navegador visivel PRIMEIRO
            # (pagina publica do portal/loja); _buscar_rank sequencial
            # so se o navegador nao trouxer anuncio (antes ele comia
            # o prazo do chat e o navegador nem chegava).
            anuncios = []; etapas31 = []
            _inicio31 = time.monotonic()
            _deadline31 = _orcamento31(_inicio31)
            _meta31 = 1  # 1 anuncio preco+link+fonte ja prova; 2o so se vier junto
            if len(anuncios) < 2:
                # correcao12: busca da loja so traz candidato; o
                # anuncio com preco/estoque esta na pagina do
                # produto. Navegador visivel sequencial: ate 6
                # buscas de loja (3 no aluguel) e ate 6 paginas de
                # produto, parada com 2 anuncios. Playwright
                # oficial: esperar o elemento (locator.wait_for
                # visible), nao so domcontentloaded+sleep.
                # https://playwright.dev/python/docs/api/class-elementhandle
                n = srv._sem_acento(texto)
                cat = "aluguel" if re.search(
                    r"aluguel|alugar|imovel|betania|bethania|vagalume", n) else "melhor_preco"
                loc = {"categoria": cat,
                       "cidade": "ipatinga" if "ipatinga" in n else None,
                       "bairros": [x for x in ("bethania", "vagalume")
                                   if x in n or (x == "bethania" and "betania" in n)]}
                paginas = srv._paginas_diretas31(texto, loc)[:3 if cat == "aluguel" else 6]
                if not (_porta_aberta(5901) and _porta_aberta(6080)):
                    garantir_desktop()
                if not _porta_aberta(9222):
                    abrir_no_navegador("about:blank")
                    for _ in range(20):
                        if _porta_aberta(9222): break
                        time.sleep(0.5)
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    nav = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
                    ctx = nav.contexts[0] if nav.contexts else nav.new_context()
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    try:
                        page.set_default_timeout(5000)
                        page.set_default_navigation_timeout(8000)
                    except Exception:
                        pass
                    def _abrir31(url):
                        # correcao13: cada abertura cabe no restante
                        # do orcamento (reserva 10s p/ retorno/push)
                        _r = _restante31(_deadline31) - 10.0
                        if _r < 4.0:
                            raise TimeoutError("orcamento31")
                        page.goto(url, wait_until="domcontentloaded",
                                  timeout=int(min(8000, _r * 1000)))
                        try:
                            page.locator("a[href]").first.wait_for(
                                state="visible",
                                timeout=int(min(2500, max(300, (_restante31(_deadline31) - 10.0) * 1000))))
                        except Exception:
                            pass
                        try: page.mouse.wheel(0, 900)
                        except Exception: pass
                        page.wait_for_timeout(600)
                        return page.content(), page.url
                    candidatos = []; vistos_cand = set(); abertos = 0
                    def _produto31(cand):
                        nonlocal abertos
                        if abertos >= 6 or _restante31(_deadline31) < 14.0:
                            return
                        abertos += 1
                        try:
                            html31, url_final = _abrir31(cand["url"])
                        except Exception as e:
                            etapas31.append("%s:produto_erro_%s" % (cand["fonte"], type(e).__name__))
                            return
                        if re.search(r"captcha|nao sou um robo|verify you are human",
                                     html, re.I):
                            etapas31.append("%s:produto_captcha_fora" % cand["fonte"])
                            return
                        achados = [x for x in srv._extrair_anuncios31(
                            html31, url_final, cat, texto) if _ok(x)]
                        achados = [x for x in achados
                                   if x.get("url", "").split("?")[0] == url_final.split("?")[0]] or achados[:1]
                        for x in achados:
                            if not x.get("titulo") or x["titulo"].startswith("anuncio "):
                                x = dict(x, titulo=cand.get("titulo") or x.get("titulo"))
                            anuncios.append(dict(x, _provedor="codespace_navegador31"))
                        etapas31.append("%s:produto_anuncio%d" % (cand["fonte"], len(achados)))
                    for pag in paginas:
                        if len(anuncios) >= _meta31: break
                        if _restante31(_deadline31) < 16.0:
                            etapas31.append("orcamento31_parada_busca"); break
                        try:
                            html31, url_final = _abrir31(pag["url"])
                        except Exception as e:
                            etapas31.append("%s:busca_erro_%s" % (pag["fonte"], type(e).__name__))
                            continue
                        if re.search(r"captcha|nao sou um robo|verify you are human",
                                     html, re.I):
                            etapas31.append("%s:captcha_fora" % pag["fonte"])
                            continue  # nao contorna, nao resolve captcha
                        achados = [x for x in srv._extrair_anuncios31(
                            html31, url_final, cat, texto) if _ok(x)]
                        for x in achados:
                            anuncios.append(dict(x, _provedor="codespace_navegador31"))
                        cand = srv._candidatos_anuncio31(html31, url_final, texto, cat)
                        novos = []
                        for x in cand:
                            if x["url"] not in vistos_cand:
                                vistos_cand.add(x["url"]); candidatos.append(x); novos.append(x)
                        etapas31.append("%s:busca_cand%d_anuncio%d" % (
                            pag["fonte"], len(cand), len(achados)))
                        # correcao13: produto intercalado -- abre o
                        # candidato desta busca ja, nao depois das 6
                        # buscas (preco cedo, parada cedo, sem timeout)
                        for x in novos[:2]:
                            if len(anuncios) >= _meta31: break
                            _produto31(x)
                    for cand in candidatos:
                        if len(anuncios) >= _meta31: break
                        if any(x.get("url") == cand["url"] for x in anuncios): continue
                        _produto31(cand)
                    etapas31.append("orcamento31_usado_%ds" % int(time.monotonic() - _inicio31))
            if len(anuncios) < _meta31 and _restante31(_deadline31) > 22.0:
                # correcao13: _buscar_rank sequencial sem teto comia
                # o orcamento (aluguel timeout c12); so com folga e
                # com join limitado ao restante menos a reserva.
                import threading as _th31
                _caixa31 = {}
                def _rank31():
                    try: _caixa31["r"] = srv._buscar_rank(texto) or []
                    except Exception: _caixa31["r"] = []
                _t31 = _th31.Thread(target=_rank31, daemon=True)
                _t31.start(); _t31.join(max(1.0, _restante31(_deadline31) - 10.0))
                for x in (_caixa31.get("r") or []):
                    if _ok(x):
                        anuncios.append(dict(x, _provedor="codespace_anuncio31"))
                    if len(anuncios) >= _meta31: break
                etapas31.append("rank31_%s" % ("ok" if "r" in _caixa31 else "orcamento"))
            if cat == "aluguel":
                anuncios = srv._confirmar_anuncios31(anuncios, loc, texto)
            else:
                anuncios = [x for x in anuncios if srv._relevante_anuncio31(
                    x.get("titulo"), x.get("url"), texto, cat)]
                anuncios.sort(key=lambda x: x.get("_preco") or 9e9)
            vistos, saida = set(), []
            for x in anuncios:
                if x.get("url") in vistos: continue
                vistos.add(x.get("url")); saida.append({
                    "titulo": str(x.get("titulo") or "")[:160],
                    "url": x.get("url"), "trecho": str(x.get("trecho") or "")[:700],
                    "fonte": x.get("fonte"), "_provedor": x.get("_provedor"),
                    "_preco": x.get("_preco"), "_preco_conferido": True})
            return {"status": "ok" if saida else "sem_anuncio",
                    "executor": "codespace", "anuncios": saida[:6],
                    "etapas": ";".join(etapas31)[:500],
                    "resumo": srv._anuncios_linhas31(saida)[:3500]}
    except Exception as e:
        return {"status": "erro",
                "resumo": "falha executando %s no computador: %s"
                          % (ferramenta, str(e)[:200])}
    return None


def executar_tarefa(dados):
    """Daemon: Playwright via CDP no Chromium visível (perfil persistente)."""
    try:
        from agentes.zeus_navegador_agente import executar_plano, interpretar_pedido
    except Exception:
        from zeus_navegador_agente import executar_plano, interpretar_pedido
    _ferr = _executar_ferramenta_no_computador(dados)
    if _ferr is not None:
        return _ferr
    plano = dados.get("plano") or interpretar_pedido(dados.get("consulta") or "")
    if not plano:
        return {"status": "erro", "resumo": "pedido sem plano executável"}
    garantir_desktop()
    if not _porta_aberta(9222):
        abrir_no_navegador("about:blank")
        for _ in range(20):
            if _porta_aberta(9222):
                break
            time.sleep(0.5)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        navegador = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = navegador.contexts[0] if navegador.contexts else navegador.new_context()
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return executar_plano(page, plano, novnc_url=NOVNC_URL)

def _git(*args, cwd=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)

def _preparar_clone():
    if not (CLONE / ".git").exists():
        origem = _git("remote", "get-url", "origin").stdout.strip() or "https://github.com/Danilo0071/zeus_pwa.git"
        print(_git("clone", "--depth", "50", origem, str(CLONE)).stderr, flush=True)
    nome = _git("config", "user.name").stdout.strip() or "Danilo0071"
    email = _git("config", "user.email").stdout.strip() or "Danilo0071@users.noreply.github.com"
    _git("config", "user.name", nome, cwd=CLONE); _git("config", "user.email", email, cwd=CLONE)

def _autoatualizar_daemon():
    # correcao11: workspace do Codespace pode estar commits atras
    # (daemon velho sem anuncio31). O clone da ponte puxa main a
    # cada volta; se o daemon do clone mudou, re-executa dele.
    # Nao toca no workspace nem nas alteracoes nao commitadas dele.
    import hashlib
    alvo=CLONE/"agentes"/"zeus_codespace.py"
    try:
        bruto=alvo.read_bytes(); meu=Path(__file__).read_bytes()
    except Exception:
        return
    if bruto==meu: return
    marca=hashlib.sha256(bruto).hexdigest()[:16]
    if os.environ.get("ZEUS_DAEMON_REEXEC")==marca: return
    print("ZEUS_DAEMON_AUTOATUALIZA "+marca, flush=True)
    os.environ["ZEUS_DAEMON_REEXEC"]=marca
    os.execv(sys.executable,[sys.executable,str(alvo)])

def daemon(intervalo=3):  # correcao9: fila ZC responde dentro do orcamento do chat
    _preparar_clone(); garantir_desktop()
    # correcao11: importar agentes do clone atualizado, nunca do
    # workspace defasado do Codespace.
    if str(CLONE) not in sys.path: sys.path.insert(0,str(CLONE))
    print("ZEUS_CODESPACES_DAEMON_ON clone=" + str(CLONE), flush=True)
    feitos = set()
    while True:
        try:
            _git("pull", "--ff-only", "origin", "main", cwd=CLONE)
            _autoatualizar_daemon()
            pedidos = sorted((CLONE / "ponte_muse" / "pedidos").glob("*.json"))
            for arq in pedidos:
                try:
                    p = json.loads(arq.read_text(encoding="utf-8"))
                except Exception:
                    continue
                pid = str(p.get("id") or arq.stem)
                if p.get("tipo") not in ("busca_codespace", "tarefa_navegador") or pid in feitos:
                    continue
                res = CLONE / "ponte_muse" / "resultados" / (pid + ".json")
                if res.exists():
                    feitos.add(pid); continue
                dados = p.get("dados") or {}
                if dados.get("ferramenta") in ("anuncio31","local37"):
                    # correcao11: job despachado com start403 e daemon
                    # dormindo nao executa velho quando acordar.
                    _criado=str(dados.get("criado_em") or p.get("criado_em") or p.get("created_at") or "")
                    try:
                        _dt=datetime.fromisoformat(_criado.replace("Z","+00:00"))
                        if _dt.tzinfo is None: _dt=_dt.replace(tzinfo=timezone.utc)
                        if (datetime.now(timezone.utc)-_dt).total_seconds()>900:
                            feitos.add(pid); continue
                    except Exception:
                        pass
                consulta = dados.get("consulta") or p.get("pedido") or p.get("descricao") or ""
                dados.setdefault("consulta", consulta)
                try:
                    resultado = executar_tarefa(dados)
                except Exception as e:
                    resultado = {"status": "erro", "resumo": "falha no agente navegador: " + repr(e)}
                feitos.add(pid)
                res.parent.mkdir(parents=True, exist_ok=True)
                res.write_text(json.dumps({"id": pid, "tipo": p.get("tipo"), "consulta": consulta, "novnc_url": NOVNC_URL, "concluido_em": datetime.now(timezone.utc).isoformat(), **resultado}, ensure_ascii=False, indent=2), encoding="utf-8")
                url = resultado.get("url_final") or dados.get("url") or ""
                _git("add", str(res.relative_to(CLONE)), cwd=CLONE)
                _git("commit", "-m", "zeus-codespace: tarefa navegador " + pid, cwd=CLONE)
                push = _git("push", "origin", "main", cwd=CLONE)
                print("ABERTO", pid, url, "push=", push.returncode, flush=True)
        except Exception as e:
            print("ERRO_DAEMON", repr(e), flush=True)
        time.sleep(intervalo)

if __name__ == "__main__":
    daemon()
