"""Ponte Zeus -> Codespace: pedido de busca abre o navegador no desktop."""
import json, os, re, socket, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

NOVNC_URL = os.environ.get("ZEUS_CODESPACES_NOVNC_URL", "https://special-train-7v7gvwp546rwhrxxw-6080.app.github.dev/vnc.html?autoconnect=true&resize=scale")
CLONE = Path(os.environ.get("ZEUS_PONTE_CLONE", "/tmp/zeus-ponte-codespace"))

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

def pedir_tarefa_navegador(texto=None, origem="zeus_chat", plano=None):
    """Pedido natural -> agente navegador autônomo no Codespace do Zeus."""
    try:
        from agentes.zeus_navegador_agente import interpretar_pedido
        from agentes.zeus_ponte_muse import adaptador_github, escalar_para_muse
    except Exception:
        from zeus_navegador_agente import interpretar_pedido
        from zeus_ponte_muse import adaptador_github, escalar_para_muse
    if plano is None:
        plano = interpretar_pedido(texto if texto is not None else "")
    if not plano:
        return None
    texto_pedido = (texto if texto is not None
                    else (plano.get("objetivo") or ""))
    dados = {"destino": "codespace", "origem": origem, "novnc_url": NOVNC_URL,
             "plano": plano, "consulta": plano.get("consulta") or texto_pedido,
             "url": plano["url_inicial"]}
    r = escalar_para_muse(adaptador_github(), texto_pedido[:500],
                          tipo="tarefa_navegador", origem=origem,
                          chat_id="zeus_chat", dados=dados, prefixo="ZC")
    if r.get("ok"):
        return ("🤖 Eu mesmo vou fazer no meu computador (Codespace): **"
                + str(texto_pedido).strip() + "**. Navego, clico e busco sozinho; se "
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
        return pedir_tarefa_navegador(texto, origem="zeus_app", plano=plano)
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

def executar_tarefa(dados):
    """Daemon: Playwright via CDP no Chromium visível (perfil persistente)."""
    try:
        from agentes.zeus_navegador_agente import executar_plano, interpretar_pedido
    except Exception:
        from zeus_navegador_agente import executar_plano, interpretar_pedido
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

def daemon(intervalo=10):
    _preparar_clone(); garantir_desktop()
    print("ZEUS_CODESPACES_DAEMON_ON clone=" + str(CLONE), flush=True)
    feitos = set()
    while True:
        try:
            _git("pull", "--ff-only", "origin", "main", cwd=CLONE)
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
