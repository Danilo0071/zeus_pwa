"""Item 32 — ferramentas de seguranca nativas do Zeus (linguagem natural).

Nmap, Burp Suite, Wireshark/tshark, Hashcat, Bug Hunter, OSINT e Shodan
acionados por frases normais, sem palavra magica:
  "escaneia meu servidor 192.168.0.10"
  "captura pacotes na rede"
  "procura esse IP no Shodan: 8.8.8.8"
  "quebra esse hash meu: 5d41402abc4b2a76b9719d911017c592"
  "caca bug nesse site meu https://exemplo.com"
  "faz OSINT do dominio exemplo.com"
  "testa meu site no Burp https://exemplo.com"

Seguranca de execucao:
- subprocess SEM shell, lista de argumentos, timeout e saida limitada;
- alvo ativo (nmap/burp/bug hunter/hashcat) so com afirmacao de que e
  proprio/autorizado na frase ("meu", "minha", "autorizado", "tenho
  permissao"); sem isso, pergunta e nao executa;
- sem exploracao: nmap sem scripts de exploit, bug hunter so checagens
  seguras (headers, cookies, robots/security.txt, TLS), nada de payload;
- segredos so por variavel de ambiente (SHODAN_API_KEY, BURP_API_URL,
  BURP_API_KEY), nunca no codigo nem na resposta;
- binario ausente vira diagnostico com comando de instalacao, sem
  inventar resultado.
"""
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import time as _time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

TIMEOUT_PADRAO = 90
SAIDA_MAX = 3500

_INSTALACAO = {
    "nmap": "sudo apt install nmap  (ou: brew install nmap)",
    "tshark": "sudo apt install tshark  (Wireshark CLI; ou: brew install wireshark)",
    "hashcat": "sudo apt install hashcat  (ou: brew install hashcat)",
    "burpsuite": "instale o Burp Suite (portswigger.net) e configure BURP_API_URL",
}


def _norm(texto):
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _extrair_alvo(texto):
    """IP, dominio ou URL da frase (None se nao houver)."""
    m = re.search(r"https?://[^\s\"'<>]+", texto or "")
    if m:
        return m.group(0).rstrip(".,;)")
    m = re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b", texto or "")
    if m:
        return m.group(0)
    m = re.search(r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|dev|app|br|info|xyz|site|online|tech|me|co)\b",
                  _norm(texto))
    if m:
        return m.group(0)
    if re.search(r"\blocalhost\b", _norm(texto)):
        return "localhost"
    return None


def _extrair_hash(texto):
    m = re.search(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}", texto or "")
    if m:
        return m.group(0)
    m = re.search(r"\b[0-9a-fA-F]{128}\b|\b[0-9a-fA-F]{64}\b|\b[0-9a-fA-F]{40}\b|\b[0-9a-fA-F]{32}\b",
                  texto or "")
    return m.group(0) if m else None


def _autorizado(n):
    return bool(re.search(
        r"\b(meu|minha|meus|minhas|autorizad\w*|permissao|proprio|propria|"
        r"de teste|lab|homologacao)\b", n))


def detectar_intencao(texto):
    """-> {'ferramenta':..., 'alvo':..., 'hash':..., 'autorizado':bool} | None"""
    n = _norm(texto)
    if not n.strip():
        return None
    alvo = _extrair_alvo(texto)
    h = _extrair_hash(texto)
    aut = _autorizado(n)

    def r(ferramenta):
        return {"ferramenta": ferramenta, "alvo": alvo, "hash": h,
                "autorizado": aut}

    if "shodan" in n:
        return r("shodan")
    if "hashcat" in n or (h and re.search(r"\b(quebra|quebrar|crack|descobre|descobrir|senha)\b", n)):
        return r("hashcat")
    if "burp" in n:
        return r("burp")
    if ("wireshark" in n or "tshark" in n
            or re.search(r"\b(captura|capturar|escuta|escutar|sniff\w*)\b.*\b(pacote|trafego|rede)\b", n)
            or re.search(r"\b(pacote|trafego)\b.*\b(captura|capturar)\b", n)):
        return r("wireshark")
    if ("nmap" in n
            or re.search(r"\b(escaneia|escanear|scan|varre|varrer|mapeia|mapear)\b.*\b(servidor|rede|porta|host|ip|site|maquina)\b", n)
            or re.search(r"\b(portas abertas|quais portas)\b", n)):
        return r("nmap")
    if ("bug hunter" in n or "bughunter" in n
            or re.search(r"\b(caca|cacar|procura|procurar|acha|achar|busca|buscar|testa|testar|audita|auditar)\b.*\b(bug|falha|vulnerabilidade|brecha)\b", n)
            or re.search(r"\b(vulnerabilidade|brecha|falha de seguranca)\b.*\b(site|servidor|sistema|app)\b", n)):
        return r("bug_hunter")
    if ("osint" in n
            or re.search(r"\b(investiga|investigar|levanta|levantar|descobre|descobrir)\b.*\b(dominio|ip|email|empresa|site)\b.*\b(publico|internet|web|osint)?\b", n)
            and re.search(r"\b(osint|publico|internet|informacoes|dados)\b", n)):
        return r("osint")
    return None


def _rodar(cmd, timeout=TIMEOUT_PADRAO, runner=None):
    """Executa sem shell. -> (ok, saida). Binario ausente = diagnostico."""
    binario = cmd[0]
    if runner is None and shutil.which(binario) is None:
        return False, ("⚠️ `%s` não está instalado neste servidor, então não "
                       "rodei nada (não vou inventar resultado).\n"
                       "Instale com: `%s` e me peça de novo."
                       % (binario, _INSTALACAO.get(binario, "instale " + binario)))
    try:
        if runner is not None:
            proc = runner(cmd, timeout)
        else:
            proc = subprocess.run(cmd, shell=False, capture_output=True,
                                  text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "⏱️ `%s` passou de %ss e eu interrompi." % (binario, timeout)
    except Exception as e:
        return False, "⚠️ Falha ao executar `%s`: %s" % (binario, type(e).__name__)
    saida = ((getattr(proc, "stdout", "") or "") + "\n"
             + (getattr(proc, "stderr", "") or "")).strip()
    return getattr(proc, "returncode", 1) == 0, saida[:SAIDA_MAX]


def _host_de(alvo):
    if not alvo:
        return None
    if alvo.startswith("http"):
        return urllib.parse.urlparse(alvo).hostname
    return alvo.split("/")[0]


def _cmd_nmap(alvo):
    return ["nmap", "-Pn", "-sV", "--top-ports", "100", "-T3",
            "--host-timeout", "60s", _host_de(alvo)]


def _cmd_tshark(env):
    iface = (env or {}).get("ZEUS_CAPTURE_INTERFACE") or "any"
    return ["tshark", "-i", iface, "-c", "50", "-a", "duration:10",
            "-T", "fields", "-e", "frame.number", "-e", "ip.src",
            "-e", "ip.dst", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"]


_MODOS_HASH = {32: ("0", "MD5"), 40: ("100", "SHA1"),
               64: ("1400", "SHA256"), 128: ("1700", "SHA512")}


def _modo_hash(h):
    if h.startswith("$2"):
        return "3200", "bcrypt"
    return _MODOS_HASH.get(len(h), (None, None))


def _http_get(url, headers=None, timeout=20, http_get=None):
    if http_get is not None:
        return http_get(url, headers or {}, timeout)
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "Zeus/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, dict(resp.headers), resp.read(200000).decode("utf-8", "replace")


def _shodan(alvo, texto, env, http_get):
    chave = (env or {}).get("SHODAN_API_KEY")
    if not chave:
        return ("⚠️ Shodan não configurado: falta `SHODAN_API_KEY` no ambiente "
                "do servidor (variável de ambiente, nunca no chat/código). "
                "Configure e me peça de novo.")
    host = _host_de(alvo)
    try:
        ipaddress.ip_address(host or "")
        url = "https://api.shodan.io/shodan/host/%s?key=%s" % (
            urllib.parse.quote(host), urllib.parse.quote(chave))
    except ValueError:
        consulta = re.sub(r".*shodan[:\s]*", "", _norm(texto)).strip() or (alvo or "")
        url = "https://api.shodan.io/shodan/host/search?key=%s&query=%s" % (
            urllib.parse.quote(chave), urllib.parse.quote(consulta))
    try:
        status, _h, corpo = _http_get(url, http_get=http_get)
        dados = json.loads(corpo)
    except Exception as e:
        return "⚠️ Shodan falhou (%s). Não vou inventar resultado." % type(e).__name__
    if isinstance(dados, dict) and dados.get("error"):
        return "⚠️ Shodan respondeu: %s" % str(dados["error"])[:200]
    if dados.get("matches") is not None:
        linhas = ["🔎 Shodan: %s resultado(s)" % dados.get("total", len(dados["matches"]))]
        for m in dados["matches"][:10]:
            linhas.append("- %s:%s %s %s" % (m.get("ip_str"), m.get("port"),
                                             m.get("org") or "", m.get("product") or ""))
        return "\n".join(linhas)
    portas = dados.get("ports") or []
    return ("🔎 Shodan %s\nOrganização: %s\nPaís: %s\nPortas abertas: %s\n"
            "Hostnames: %s" % (dados.get("ip_str") or host, dados.get("org") or "-",
                               dados.get("country_name") or "-",
                               ", ".join(str(p) for p in portas) or "-",
                               ", ".join(dados.get("hostnames") or []) or "-"))


def _burp(alvo, env, http_get, runner):
    base = (env or {}).get("BURP_API_URL")
    if not base:
        ok, diag = _rodar(["burpsuite", "--version"], timeout=10, runner=runner)
        return ("⚠️ Burp Suite sem API configurada: defina `BURP_API_URL` "
                "(e `BURP_API_KEY` se a sua instância exigir) no ambiente do "
                "servidor. %s" % ("" if ok else diag))
    headers = {"Content-Type": "application/json"}
    if (env or {}).get("BURP_API_KEY"):
        headers["Authorization"] = "Bearer " + env["BURP_API_KEY"]
    url = base.rstrip("/") + "/burp/scanner/scans/active"
    try:
        if http_get is not None:
            status, _h, corpo = http_get(url, headers, 20)
        else:
            req = urllib.request.Request(
                url, data=json.dumps({"base_url": alvo}).encode(),
                headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=20) as resp:
                status, corpo = resp.status, resp.read(5000).decode("utf-8", "replace")
    except Exception as e:
        return "⚠️ Burp API falhou (%s). Confira BURP_API_URL." % type(e).__name__
    return "🕷️ Burp: scan ativo iniciado para %s (HTTP %s). %s" % (
        alvo, status, (corpo or "")[:300])


def _hashcat(h, env, runner):
    modo, nome = _modo_hash(h)
    if not modo:
        return "⚠️ Não reconheci o tipo desse hash pelo tamanho/formato."
    wordlist = (env or {}).get("HASHCAT_WORDLIST") or "/usr/share/wordlists/rockyou.txt"
    if runner is None and not os.path.exists(wordlist):
        return ("⚠️ Hashcat: wordlist não encontrada em `%s`. Configure "
                "`HASHCAT_WORDLIST` no ambiente ou instale a rockyou." % wordlist)
    with tempfile.TemporaryDirectory() as tmp:
        arq = os.path.join(tmp, "hash.txt")
        with open(arq, "w") as f:
            f.write(h + "\n")
        cmd = ["hashcat", "-m", modo, "-a", "0", "--potfile-disable",
               "--quiet", arq, wordlist]
        ok, saida = _rodar(cmd, timeout=180, runner=runner)
    if not ok and "não está instalado" in saida:
        return saida
    achou = [l for l in saida.splitlines() if ":" in l and h[:12] in l]
    if achou:
        return "🔓 Hashcat (%s): senha encontrada → `%s`" % (nome, achou[0].split(":", 1)[1])
    return ("🔒 Hashcat (%s) rodou com a wordlist configurada e não encontrou "
            "a senha nela. Saída: %s" % (nome, saida[-400:] or "(vazia)"))


def _bug_hunter(alvo, http_get):
    url = alvo if alvo.startswith("http") else "https://" + alvo
    achados = []
    try:
        status, headers, corpo = _http_get(url, http_get=http_get)
    except Exception as e:
        return "⚠️ Bug Hunter: não consegui acessar %s (%s)." % (url, type(e).__name__)
    h = {k.lower(): v for k, v in (headers or {}).items()}
    for nome in ("strict-transport-security", "content-security-policy",
                 "x-frame-options", "x-content-type-options",
                 "referrer-policy"):
        if nome not in h:
            achados.append("header de segurança ausente: %s" % nome)
    cookie = h.get("set-cookie", "")
    if cookie:
        if "httponly" not in cookie.lower():
            achados.append("cookie sem HttpOnly")
        if "secure" not in cookie.lower():
            achados.append("cookie sem Secure")
        if "samesite" not in cookie.lower():
            achados.append("cookie sem SameSite")
    if "server" in h:
        achados.append("header Server expõe: %s" % h["server"][:80])
    for caminho in ("/robots.txt", "/.well-known/security.txt"):
        try:
            st, _hh, _cc = _http_get(urllib.parse.urljoin(url, caminho),
                                     http_get=http_get, timeout=10)
            if st != 200:
                achados.append("%s ausente (HTTP %s)" % (caminho, st))
        except Exception:
            achados.append("%s inacessível" % caminho)
    host = _host_de(url)
    if url.startswith("https") and host:
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((host, 443), timeout=10) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as tls:
                    cert = tls.getpeercert()
            fim = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z")
            dias = (fim.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).days
            if dias < 30:
                achados.append("certificado TLS vence em %s dias" % dias)
        except Exception:
            pass
    if not achados:
        return ("🐞 Bug Hunter em %s (HTTP %s): nenhuma falha nas checagens "
                "seguras (headers, cookies, robots/security.txt, TLS)." % (url, status))
    return ("🐞 Bug Hunter em %s (HTTP %s) — achados:\n- %s"
            % (url, status, "\n- ".join(achados)))


def _osint(alvo, http_get):
    host = _host_de(alvo)
    linhas = ["🌐 OSINT público de %s" % host]
    try:
        nome, _aliases, ips = socket.gethostbyname_ex(host)
        linhas.append("DNS: %s → %s" % (nome, ", ".join(ips)))
    except Exception:
        linhas.append("DNS: não resolveu")
    try:
        st, _h, corpo = _http_get(
            "https://crt.sh/?q=%25." + urllib.parse.quote(host) + "&output=json",
            http_get=http_get, timeout=20)
        subs = sorted({e.get("name_value", "").split("\n")[0]
                       for e in json.loads(corpo) if e.get("name_value")})
        linhas.append("Subdomínios (certificados públicos): %s"
                      % (", ".join(subs[:20]) or "nenhum"))
    except Exception:
        linhas.append("Subdomínios (crt.sh): consulta falhou")
    return "\n".join(linhas)


# v20: contexto por chat. Caso vivo 18:47: "escaneia minha rede"
# pediu alvo, Danilo mandou o IP do roteador e caiu na pesquisa
# generica. Agora o pedido pendente guarda ferramenta+autorizacao
# e o IP solto na proxima mensagem roteia de volta p/ seguranca.
_PENDENTE = {}
_PENDENTE_TTL = 1800


def _chave_chat(chat_id):
    return str(chat_id) if chat_id is not None else "padrao"


def _salvar_pendente(chat_id, ferramenta, autorizado):
    _PENDENTE[_chave_chat(chat_id)] = {
        "ferramenta": ferramenta, "autorizado": bool(autorizado),
        "quando": _time.time()}


def pendente(chat_id=None):
    reg = _PENDENTE.get(_chave_chat(chat_id))
    if not reg or _time.time() - reg.get("quando", 0) > _PENDENTE_TTL:
        _PENDENTE.pop(_chave_chat(chat_id), None)
        return None
    return dict(reg)


def _ip_privado(alvo):
    host = _host_de(alvo or "")
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_unspecified)


def _resposta_ip_privado(alvo):
    return ("Esse IP (%s) é da sua rede de casa, e eu rodo num "
            "servidor fora dela — não enxergo os aparelhos daí "
            "nem vou inventar a lista. Pra eu escanear sua rede: "
            "conecta o servidor no seu Tailscale (aí me passa o IP "
            "100.x do aparelho) ou roda a varredura pelo celular/"
            "PC na rede e me manda o resultado que eu analiso."
            % _host_de(alvo))


def responder(texto, runner=None, env=None, http_get=None, chat_id=None):
    """Resposta do item 32 ou None (conversa normal segue o fluxo)."""
    det = detectar_intencao(texto)
    if not det:
        # IP/dominio solto respondendo ao pedido de alvo pendente.
        pend = pendente(chat_id)
        alvo_solto = _extrair_alvo(texto)
        if pend and alvo_solto and len((texto or "").split()) <= 3:
            det = {"ferramenta": pend["ferramenta"], "alvo": alvo_solto,
                   "hash": None,
                   "autorizado": pend["autorizado"] or _autorizado(_norm(texto))}
            _PENDENTE.pop(_chave_chat(chat_id), None)
        else:
            return None
    env = os.environ if env is None else env
    ferramenta, alvo, h = det["ferramenta"], det["alvo"], det["hash"]

    if ferramenta in ("nmap", "burp", "bug_hunter") and not alvo:
        _salvar_pendente(chat_id, ferramenta, det["autorizado"])
        if ferramenta == "nmap" and re.search(
                r"\b(minha rede|rede de casa|aparelhos conectados)\b",
                _norm(texto)):
            return ("Pra escanear sua rede de casa eu preciso estar "
                    "nela: rodo num servidor fora da sua casa. Me "
                    "passa o IP público/domínio do seu servidor, ou "
                    "conecta o servidor no seu Tailscale e me passa "
                    "o IP 100.x do aparelho que eu varro.")
        return ("Qual é o alvo? Me passa o IP, domínio ou URL do seu "
                "servidor/site que eu rodo %s nele." % ferramenta)
    if ferramenta == "nmap" and alvo and _ip_privado(alvo):
        _PENDENTE.pop(_chave_chat(chat_id), None)
        return _resposta_ip_privado(alvo)
    if ferramenta == "hashcat" and not h:
        return "Me manda o hash (seu/autorizado) que eu tento quebrar no Hashcat."
    if ferramenta in ("nmap", "burp", "bug_hunter", "hashcat") and not det["autorizado"]:
        return ("Isso é teste ativo — só rodo em alvo seu ou autorizado. "
                "Se é seu, fala de novo incluindo \"meu\" ou \"autorizado\" "
                "que eu executo na hora.")
    if ferramenta == "nmap":
        ok, saida = _rodar(_cmd_nmap(alvo), runner=runner)
        return ("🛰️ Nmap em %s:\n```\n%s\n```" % (_host_de(alvo), saida)
                if ok or saida else "🛰️ Nmap em %s: sem saída." % alvo)
    if ferramenta == "wireshark":
        ok, saida = _rodar(_cmd_tshark(env), timeout=30, runner=runner)
        if not ok and "não está instalado" in saida:
            return saida
        return "🦈 Wireshark/tshark (50 pacotes ou 10s):\n```\n%s\n```" % (
            saida or "(nenhum pacote capturado — confira permissão/interface)")
    if ferramenta == "hashcat":
        return _hashcat(h, env, runner)
    if ferramenta == "shodan":
        return _shodan(alvo, texto, env, http_get)
    if ferramenta == "burp":
        return _burp(alvo, env, http_get, runner)
    if ferramenta == "bug_hunter":
        return _bug_hunter(alvo, http_get)
    if ferramenta == "osint":
        if not alvo:
            return "OSINT de quê? Me passa o domínio ou IP."
        return _osint(alvo, http_get)
    return None
