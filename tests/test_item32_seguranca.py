import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_seguranca as seg


def runner_ok(cmd, timeout):
    return SimpleNamespace(returncode=0, stdout="saida de " + cmd[0], stderr="")


def test_intencoes_naturais():
    casos = {
        "escaneia meu servidor 192.168.0.10": "nmap",
        "quais portas abertas no meu host exemplo.com": "nmap",
        "captura pacotes na rede": "wireshark",
        "procura esse IP no Shodan: 8.8.8.8": "shodan",
        "quebra esse hash meu: 5d41402abc4b2a76b9719d911017c592": "hashcat",
        "caça bug nesse site meu https://exemplo.com": "bug_hunter",
        "faz OSINT do domínio exemplo.com": "osint",
        "testa meu site no Burp https://exemplo.com": "burp",
        "oi Zeus, como você está?": None,
        "qual o saldo do trade?": None,
    }
    for frase, esperado in casos.items():
        det = seg.detectar_intencao(frase)
        assert (det or {}).get("ferramenta") == esperado, frase


def test_nmap_comando_seguro_sem_shell():
    cmds = []
    def runner(cmd, timeout):
        cmds.append(cmd)
        return SimpleNamespace(returncode=0, stdout="22/tcp open ssh", stderr="")
    resp = seg.responder("escaneia meu servidor 192.168.0.10", runner=runner, env={})
    assert "22/tcp" in resp
    assert cmds[0][0] == "nmap" and cmds[0][-1] == "192.168.0.10"
    assert not any(";" in a or "&&" in a for a in cmds[0])


def test_alvo_sem_autorizacao_nao_executa():
    chamou = []
    resp = seg.responder("escaneia o servidor 8.8.8.8",
                         runner=lambda c, t: chamou.append(c), env={})
    assert "autorizado" in resp and not chamou


def test_binario_ausente_diagnostico(monkeypatch):
    monkeypatch.setattr(seg.shutil, "which", lambda b: None)
    resp = seg.responder("captura pacotes na rede", env={})
    assert "tshark" in resp and "apt install" in resp


def test_shodan_sem_chave_e_com_chave():
    resp = seg.responder("procura esse IP no Shodan: 8.8.8.8", env={})
    assert "SHODAN_API_KEY" in resp
    def http(url, headers, timeout):
        assert "key=segredo" in url
        return 200, {}, json.dumps({"ip_str": "8.8.8.8", "org": "Google",
                                     "country_name": "US", "ports": [53, 443],
                                     "hostnames": ["dns.google"]})
    resp = seg.responder("procura esse IP no Shodan: 8.8.8.8",
                         env={"SHODAN_API_KEY": "segredo"}, http_get=http)
    assert "53, 443" in resp and "segredo" not in resp


def test_hashcat_modo_e_resultado():
    h = "5d41402abc4b2a76b9719d911017c592"
    def runner(cmd, timeout):
        assert cmd[0] == "hashcat" and cmd[2] == "0"
        return SimpleNamespace(returncode=0, stdout=h + ":hello", stderr="")
    resp = seg.responder("quebra esse hash meu: " + h, runner=runner,
                         env={"HASHCAT_WORDLIST": "/tmp/wl"})
    assert "hello" in resp


def test_bug_hunter_headers():
    def http(url, headers, timeout):
        return 200, {"Server": "nginx/1.0", "Set-Cookie": "sid=1"}, "<html></html>"
    resp = seg.responder("caça bug nesse site meu https://exemplo.com",
                         env={}, http_get=http)
    assert "content-security-policy" in resp and "HttpOnly" in resp


def test_burp_sem_api_diagnostico():
    resp = seg.responder("testa meu site no Burp https://exemplo.com",
                         env={}, runner=lambda c, t: SimpleNamespace(
                             returncode=1, stdout="", stderr=""))
    assert "BURP_API_URL" in resp


def test_ligacao_chat_app_e_bot():
    raiz = os.path.join(os.path.dirname(__file__), "..")
    for nome in ("app.py", "bot_telegram_loop.py"):
        caminho = os.path.join(raiz, nome)
        if os.path.exists(caminho):
            texto = open(caminho, encoding="utf-8", errors="ignore").read()
            assert "zeus_seguranca" in texto and "ITEM 32" in texto, nome
