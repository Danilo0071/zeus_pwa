"""Módulo de inspeção de páginas web do agente autônomo do chatbot Zeus.

Lê páginas/aplicações web públicas (ex.: conferir se o app subiu após um
deploy, ler títulos, detectar erros visíveis) para gerar evidências reais
antes de propor mudanças. Não faz login em nome do usuário e nunca recebe
segredos: só lê páginas públicas.

Contratos compartilhados com os demais módulos do agente:

* Só stdlib + ``requests`` no topo. Playwright e Selenium são opcionais e
  importados de forma preguiçosa (lazy) dentro das funções, nunca no topo.
* Todo acesso tem timeout (padrão 15 s) e tratamento de erro.
* Todas as funções retornam dicts estruturados com ``"ok"`` (bool) e
  ``"erro"`` (str | None). Nenhuma função levanta exceção para o chamador
  em caso de página fora do ar, timeout ou motor ausente: o fallback seguro
  é o comportamento esperado, não um erro fatal.
"""

from __future__ import annotations

import html as _html
import ipaddress
import os
import re
import sys
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

__all__ = [
    "detectar_motores",
    "abrir_url",
    "verificar_pagina",
    "extrair_evidencia",
    "capturar_screenshot",
    "verificar_endpoint",
]

# Headers de navegador comum, para o fallback via requests não ser
# bloqueado como bot por servidores que filtram o User-Agent padrão.
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

# Sinais de erro procurados no HTML (comparação em minúsculas).
# Cada item é (nome do sinal, trecho a procurar).
_SINAIS_ERRO = [
    ("Application error", "application error"),
    ("This app has encountered an error", "this app has encountered an error"),
    ("Traceback", "traceback"),
    ("Internal Server Error", "internal server error"),
    ("Bad Gateway", "bad gateway"),
    ("Service Unavailable", "service unavailable"),
    ("HTTP 404", "404"),
    ("HTTP 500", "500"),
    ("HTTP 502", "502"),
    ("HTTP 503", "503"),
]

_RE_TITULO = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_RE_SCRIPT_STYLE = re.compile(
    r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_RE_TAG = re.compile(r"<[^>]+>")
_RE_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def _tempo_ms(inicio: float) -> int:
    """Milissegundos decorridos desde ``inicio`` (``time.monotonic()``)."""
    return int((time.monotonic() - inicio) * 1000)


def _validar_url(url: str) -> tuple[bool, str | None]:
    """Valida uma URL contra SSRF acidental.

    Só aceita ``http``/``https`` e rejeita hosts locais (``localhost``,
    ``127.0.0.1``, redes privadas ``10.*``/``172.16-31.*``/``192.168.*``,
    link-local e demais IPs não globais). Nomes de host que resolvem para
    IP privado via DNS não são detectados aqui (não há resolução de DNS);
    a proteção cobre URLs literais e erros de digitação comuns.
    """
    if not isinstance(url, str) or not url.strip():
        return False, "URL vazia ou inválida"
    try:
        partes = urlparse(url.strip())
    except Exception:
        return False, "URL inválida"
    if partes.scheme not in ("http", "https"):
        return False, f"esquema não permitido: {partes.scheme or '(ausente)'}"
    host = (partes.hostname or "").lower()
    if not host:
        return False, "URL sem host"
    if host == "localhost" or host.endswith(".localhost"):
        return False, "host local não permitido (localhost)"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        return False, f"IP não público não permitido: {host}"
    return True, None


def _extrair_titulo(html_texto: str) -> str:
    """Extrai o conteúdo de ``<title>`` de um HTML (ou "" se ausente)."""
    achado = _RE_TITULO.search(html_texto or "")
    if not achado:
        return ""
    return _html.unescape(achado.group(1)).strip()


def detectar_motores() -> dict[str, bool]:
    """Detecta quais motores de navegação estão instalados.

    Tenta importar Playwright e Selenium com try/except; nunca falha.
    O fallback via ``requests``/urllib está sempre disponível.
    """
    motores = {"playwright": False, "selenium": False, "urllib": True}
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401

        motores["playwright"] = True
    except Exception:
        pass
    try:
        from selenium import webdriver  # noqa: F401

        motores["selenium"] = True
    except Exception:
        pass
    return motores


def _fetch_playwright(
    url: str, timeout: int, coletar_console: bool
) -> dict[str, Any]:
    """Busca a página com Playwright (Chromium headless)."""
    from playwright.sync_api import sync_playwright

    erros_console: list[str] = []
    with sync_playwright() as pw:
        navegador = pw.chromium.launch(headless=True)
        try:
            pagina = navegador.new_page()
            if coletar_console:
                try:
                    pagina.on(
                        "console",
                        lambda msg: erros_console.append(msg.text)
                        if msg.type == "error"
                        else None,
                    )
                    pagina.on("pageerror", lambda exc: erros_console.append(str(exc)))
                except Exception:
                    pass
            resposta = pagina.goto(
                url, timeout=timeout * 1000, wait_until="domcontentloaded"
            )
            return {
                "ok": True,
                "status": resposta.status if resposta is not None else None,
                "url_final": pagina.url,
                "titulo": pagina.title() or "",
                "html": pagina.content() or "",
                "erros_console": erros_console,
                "erro": None,
            }
        finally:
            navegador.close()


def _fetch_selenium(
    url: str, timeout: int, coletar_console: bool
) -> dict[str, Any]:
    """Busca a página com Selenium (Chrome headless)."""
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    opcoes = Options()
    opcoes.add_argument("--headless")
    opcoes.add_argument("--no-sandbox")
    opcoes.add_argument("--disable-gpu")
    driver = webdriver.Chrome(options=opcoes)
    try:
        driver.set_page_load_timeout(timeout)
        driver.get(url)
        erros_console: list[str] = []
        if coletar_console:
            try:
                for entrada in driver.get_log("browser"):
                    if entrada.get("level") == "SEVERE":
                        erros_console.append(str(entrada.get("message", "")))
            except Exception:
                # Nem todo driver expõe logs de console; não é fatal.
                pass
        return {
            "ok": True,
            "status": None,  # Selenium não expõe o status HTTP diretamente.
            "url_final": driver.current_url or url,
            "titulo": driver.title or "",
            "html": driver.page_source or "",
            "erros_console": erros_console,
            "erro": None,
        }
    finally:
        driver.quit()


def _fetch_requests(url: str, timeout: int) -> dict[str, Any]:
    """Busca a página com requests (fallback sem JavaScript)."""
    resposta = requests.get(
        url, headers=_HEADERS, timeout=timeout, allow_redirects=True
    )
    html_texto = resposta.text or ""
    return {
        "ok": True,
        "status": resposta.status_code,
        "url_final": str(resposta.url),
        "titulo": _extrair_titulo(html_texto),
        "html": html_texto,
        "erros_console": [],
        "erro": None,
    }


def _fetch(url: str, timeout: int, coletar_console: bool = False) -> dict[str, Any]:
    """Busca interna: tenta Playwright, Selenium e requests, nesta ordem.

    Retorna o dict da busca com as chaves extras ``"html"`` e
    ``"erros_console"`` (usadas por ``verificar_pagina`` e
    ``extrair_evidencia``). Nunca levanta exceção.
    """
    inicio = time.monotonic()
    valido, erro_validacao = _validar_url(url)
    if not valido:
        return {
            "ok": False,
            "status": None,
            "url_final": url,
            "titulo": "",
            "html": "",
            "html_tamanho": 0,
            "tempo_ms": _tempo_ms(inicio),
            "motor": "nenhum",
            "erros_console": [],
            "erro": erro_validacao,
        }
    motores = detectar_motores()
    tentativas: list[tuple[str, Any]] = []
    if motores["playwright"]:
        tentativas.append(("playwright", _fetch_playwright))
    if motores["selenium"]:
        tentativas.append(("selenium", _fetch_selenium))
    tentativas.append(("urllib", _fetch_requests))

    ultimo_erro = "falha desconhecida ao buscar a página"
    ultimo_motor = "urllib"
    for motor, funcao in tentativas:
        ultimo_motor = motor
        try:
            if motor == "urllib":
                resultado = funcao(url, timeout)
            else:
                resultado = funcao(url, timeout, coletar_console)
        except Exception as exc:  # Motor ausente/quebrado: tenta o próximo.
            ultimo_erro = f"motor {motor} falhou: {exc}"
            continue
        if resultado.get("ok"):
            resultado["html_tamanho"] = len(resultado.get("html") or "")
            resultado["tempo_ms"] = _tempo_ms(inicio)
            resultado["motor"] = motor
            return resultado
        ultimo_erro = str(resultado.get("erro") or ultimo_erro)
    return {
        "ok": False,
        "status": None,
        "url_final": url,
        "titulo": "",
        "html": "",
        "html_tamanho": 0,
        "tempo_ms": _tempo_ms(inicio),
        "motor": ultimo_motor,
        "erros_console": [],
        "erro": ultimo_erro,
    }


def abrir_url(url: str, timeout: int = 15) -> dict[str, Any]:
    """Abre uma URL pública e retorna status, título e tamanho do HTML.

    Tenta Playwright (Chromium headless) se instalado, senão Selenium
    headless, senão o fallback ``requests`` (GET com headers de navegador
    comum, seguindo redirects). Rejeita URLs fora de http/https e hosts
    locais. Nunca levanta exceção: falhas viram ``ok=False`` com ``erro``.
    """
    resultado = _fetch(url, timeout=timeout)
    return {
        "ok": resultado["ok"],
        "status": resultado["status"],
        "url_final": resultado["url_final"],
        "titulo": resultado["titulo"],
        "html_tamanho": resultado["html_tamanho"],
        "tempo_ms": resultado["tempo_ms"],
        "motor": resultado["motor"],
        "erro": resultado["erro"],
    }


def verificar_pagina(url: str, timeout: int = 15) -> dict[str, Any]:
    """Verifica uma página e procura sinais visíveis de erro no HTML.

    Além dos sinais textuais (ex.: "Application error", "Traceback",
    "HTTP 500"), coleta erros de console do navegador quando o motor for
    Playwright/Selenium e a API permitir. O sinal "Please wait" só é
    considerado quando há motor de navegador (página renderizada que
    continua exibindo o carregamento após o DOM pronto); no fallback via
    requests ele é ignorado, pois o shell de carregamento do Streamlit o
    contém mesmo em apps saudáveis.
    """
    resultado = _fetch(url, timeout=timeout, coletar_console=True)
    sinais: list[str] = []
    if not resultado["ok"]:
        return {
            "ok": False,
            "status": resultado["status"],
            "titulo": resultado["titulo"],
            "tem_erro_visivel": False,
            "sinais_erro": sinais,
            "tempo_ms": resultado["tempo_ms"],
            "motor": resultado["motor"],
            "erro": resultado["erro"],
        }
    html_min = (resultado["html"] or "").lower()
    for nome, trecho in _SINAIS_ERRO:
        if trecho in html_min:
            sinais.append(nome)
    if "streamlit" in html_min and "error" in html_min:
        sinais.append("Streamlit + error")
    if resultado["motor"] in ("playwright", "selenium") and "please wait" in html_min:
        sinais.append("Please wait (carregamento possivelmente travado)")
    status = resultado["status"]
    if status is not None and status >= 400:
        sinais.append(f"HTTP {status}")
    for erro_console in resultado.get("erros_console") or []:
        sinais.append(f"console: {str(erro_console)[:200]}")
    tem_erro = bool(sinais)
    return {
        "ok": (not tem_erro) and (status is None or status < 400),
        "status": status,
        "titulo": resultado["titulo"],
        "tem_erro_visivel": tem_erro,
        "sinais_erro": sinais,
        "tempo_ms": resultado["tempo_ms"],
        "motor": resultado["motor"],
        "erro": None if not tem_erro else "sinais de erro visíveis na página",
    }


def _extrair_texto_visivel(html_texto: str) -> str:
    """Remove script/style e tags, colapsa espaços em branco."""
    sem_script = _RE_SCRIPT_STYLE.sub(" ", html_texto or "")
    sem_tags = _RE_TAG.sub(" ", sem_script)
    texto = _html.unescape(sem_tags)
    return re.sub(r"\s+", " ", texto).strip()


def _extrair_links(html_texto: str, base_url: str) -> list[str]:
    """Extrai até 20 links href absolutos (http/https), sem duplicatas."""
    links: list[str] = []
    vistos: set[str] = set()
    for href in _RE_HREF.findall(html_texto or ""):
        absoluto = urljoin(base_url, href.strip())
        partes = urlparse(absoluto)
        if partes.scheme not in ("http", "https") or not partes.netloc:
            continue
        if absoluto not in vistos:
            vistos.add(absoluto)
            links.append(absoluto)
        if len(links) >= 20:
            break
    return links


def extrair_evidencia(
    url: str, timeout: int = 15, max_chars: int = 4000
) -> dict[str, Any]:
    """Extrai texto visível e links de uma página pública.

    Remove tags ``script``/``style``, colapsa espaços e corta o texto em
    ``max_chars``. Retorna até 20 links href absolutos.
    """
    resultado = _fetch(url, timeout=timeout)
    if not resultado["ok"]:
        return {
            "ok": False,
            "url": url,
            "titulo": "",
            "texto_resumido": "",
            "links": [],
            "erro": resultado["erro"],
        }
    texto = _extrair_texto_visivel(resultado["html"])[:max_chars]
    return {
        "ok": True,
        "url": resultado["url_final"],
        "titulo": resultado["titulo"],
        "texto_resumido": texto,
        "links": _extrair_links(resultado["html"], resultado["url_final"]),
        "erro": None,
    }


def capturar_screenshot(
    url: str, caminho_saida: str, timeout: int = 20
) -> dict[str, Any]:
    """Captura um screenshot da página em ``caminho_saida``.

    Só funciona com Playwright ou Selenium headless. Sem nenhum motor,
    retorna ``ok=False`` com erro explicativo — o orquestrador registra
    isso como evidência de limitação, não como falha.
    """
    valido, erro_validacao = _validar_url(url)
    if not valido:
        return {
            "ok": False,
            "caminho": None,
            "motor": "nenhum",
            "erro": erro_validacao,
        }
    motores = detectar_motores()
    if not motores["playwright"] and not motores["selenium"]:
        return {
            "ok": False,
            "caminho": None,
            "motor": "nenhum",
            "erro": (
                "nenhum motor headless instalado: instale Playwright "
                "(pip install playwright && playwright install chromium) "
                "ou Selenium para capturar screenshots"
            ),
        }
    diretorio = os.path.dirname(os.path.abspath(caminho_saida))
    try:
        os.makedirs(diretorio, exist_ok=True)
    except Exception as exc:
        return {
            "ok": False,
            "caminho": None,
            "motor": "nenhum",
            "erro": f"não foi possível criar o diretório de saída: {exc}",
        }
    ultimo_erro = ""
    if motores["playwright"]:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                navegador = pw.chromium.launch(headless=True)
                try:
                    pagina = navegador.new_page()
                    pagina.goto(
                        url, timeout=timeout * 1000, wait_until="domcontentloaded"
                    )
                    pagina.screenshot(path=caminho_saida)
                finally:
                    navegador.close()
            return {
                "ok": True,
                "caminho": caminho_saida,
                "motor": "playwright",
                "erro": None,
            }
        except Exception as exc:
            ultimo_erro = f"Playwright falhou: {exc}"
    if motores["selenium"]:
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options

            opcoes = Options()
            opcoes.add_argument("--headless")
            opcoes.add_argument("--no-sandbox")
            opcoes.add_argument("--disable-gpu")
            driver = webdriver.Chrome(options=opcoes)
            try:
                driver.set_page_load_timeout(timeout)
                driver.get(url)
                driver.save_screenshot(caminho_saida)
            finally:
                driver.quit()
            return {
                "ok": True,
                "caminho": caminho_saida,
                "motor": "selenium",
                "erro": None,
            }
        except Exception as exc:
            ultimo_erro = f"{ultimo_erro}; Selenium falhou: {exc}".strip("; ")
    return {
        "ok": False,
        "caminho": None,
        "motor": "nenhum",
        "erro": ultimo_erro or "falha desconhecida ao capturar screenshot",
    }


def verificar_endpoint(url: str, timeout: int = 10) -> dict[str, Any]:
    """Checagem leve de saúde de uma rota/API via HEAD.

    Se o servidor recusar HEAD (405/501), tenta GET sem baixar o corpo
    (``stream=True`` + fechamento imediato). Considera saudável
    (``ok=True``) apenas status 2xx/3xx. Nunca levanta exceção.
    """
    inicio = time.monotonic()
    valido, erro_validacao = _validar_url(url)
    if not valido:
        return {
            "ok": False,
            "status": None,
            "tempo_ms": _tempo_ms(inicio),
            "erro": erro_validacao,
        }
    try:
        resposta = requests.head(
            url, headers=_HEADERS, timeout=timeout, allow_redirects=True
        )
        status = resposta.status_code
        if status in (405, 501):
            resposta_get = requests.get(
                url, headers=_HEADERS, timeout=timeout,
                allow_redirects=True, stream=True,
            )
            status = resposta_get.status_code
            resposta_get.close()
    except requests.RequestException as exc:
        return {
            "ok": False,
            "status": None,
            "tempo_ms": _tempo_ms(inicio),
            "erro": f"falha de rede: {exc}",
        }
    except Exception as exc:  # Defesa extra: nunca vazar exceção.
        return {
            "ok": False,
            "status": None,
            "tempo_ms": _tempo_ms(inicio),
            "erro": f"erro inesperado: {exc}",
        }
    saudavel = 200 <= status < 400
    return {
        "ok": saudavel,
        "status": status,
        "tempo_ms": _tempo_ms(inicio),
        "erro": None if saudavel else f"HTTP {status}",
    }


# ---------------------------------------------------------------------------
# Testes (rodam sem rede real obrigatória e sem segredos, com unittest.mock)
# ---------------------------------------------------------------------------

_HTML_MOCK = """<html><head><title>Zeus — Teste</title>
<style>.x{color:red}</style><script>var segredo = 1;</script>
</head><body><h1>Ola Zeus</h1><p>Application error</p>
<a href="/pagina">Interno</a>
<a href="https://exemplo.com/outro">Externo</a>
</body></html>"""


class _RespostaMock:
    """Resposta mínima compatível com o que o módulo usa de requests."""

    def __init__(self, status_code: int = 200, url: str = "", text: str = ""):
        self.status_code = status_code
        self.url = url
        self.text = text

    def close(self) -> None:
        return None


def _rodar_testes() -> int:
    """Roda os casos mockados, imprime PASS/FAIL e retorna o exit code."""
    from unittest.mock import patch

    resultados: list[tuple[str, bool, str]] = []

    def caso(nome: str, condicao: bool, detalhe: str = "") -> None:
        resultados.append((nome, bool(condicao), detalhe))
        print(f"{'PASS' if condicao else 'FAIL'}: {nome}"
              + (f" — {detalhe}" if detalhe and not condicao else ""))

    sem_motor = {"playwright": False, "selenium": False, "urllib": True}
    alvo = __name__  # "__main__" quando executado como script.

    # 1. detectar_motores() nunca falha e sempre oferece o fallback urllib.
    try:
        motores = detectar_motores()
        caso(
            "detectar_motores retorna urllib=True e não levanta exceção",
            isinstance(motores, dict) and motores.get("urllib") is True,
        )
    except Exception as exc:  # noqa: BLE001 - o teste deve registrar, não quebrar
        caso("detectar_motores retorna urllib=True e não levanta exceção",
             False, str(exc))

    # 2. abrir_url com HTML mockado (sem rede real).
    with patch(f"{alvo}.detectar_motores", return_value=dict(sem_motor)), patch(
        f"{alvo}.requests.get",
        return_value=_RespostaMock(
            200, "https://exemplo.com/", _HTML_MOCK
        ),
    ):
        r = abrir_url("https://exemplo.com/")
        caso(
            "abrir_url com HTML mockado retorna ok, título e motor urllib",
            r["ok"] is True
            and r["status"] == 200
            and r["titulo"] == "Zeus — Teste"
            and r["motor"] == "urllib"
            and r["html_tamanho"] == len(_HTML_MOCK)
            and r["erro"] is None,
            str(r),
        )

    # 3. verificar_pagina sinaliza "Application error" no HTML mockado.
    with patch(f"{alvo}.detectar_motores", return_value=dict(sem_motor)), patch(
        f"{alvo}.requests.get",
        return_value=_RespostaMock(
            200, "https://exemplo.com/", _HTML_MOCK
        ),
    ):
        r = verificar_pagina("https://exemplo.com/")
        caso(
            "verificar_pagina sinaliza tem_erro_visivel=True p/ 'Application error'",
            r["tem_erro_visivel"] is True
            and "Application error" in r["sinais_erro"],
            str(r),
        )

    # 4. extrair_evidencia: texto sem script/style e links absolutos.
    with patch(f"{alvo}.detectar_motores", return_value=dict(sem_motor)), patch(
        f"{alvo}.requests.get",
        return_value=_RespostaMock(
            200, "https://exemplo.com/", _HTML_MOCK
        ),
    ):
        r = extrair_evidencia("https://exemplo.com/")
        caso(
            "extrair_evidencia extrai texto visível e links absolutos",
            r["ok"] is True
            and "Ola Zeus" in r["texto_resumido"]
            and "var segredo" not in r["texto_resumido"]
            and "color:red" not in r["texto_resumido"]
            and "https://exemplo.com/pagina" in r["links"]
            and "https://exemplo.com/outro" in r["links"]
            and len(r["links"]) <= 20,
            str(r),
        )

    # 5. capturar_screenshot sem motor retorna ok=False explicativo.
    with patch(f"{alvo}.detectar_motores", return_value=dict(sem_motor)):
        r = capturar_screenshot("https://exemplo.com/", "/tmp/zeus_teste.png")
        caso(
            "capturar_screenshot sem motor retorna ok=False explicativo",
            r["ok"] is False
            and r["caminho"] is None
            and "nenhum motor headless instalado" in (r["erro"] or ""),
            str(r),
        )

    # 6. Rejeição de URL file:// (sem tocar na rede).
    r = abrir_url("file:///etc/passwd")
    caso(
        "abrir_url rejeita file://",
        r["ok"] is False and r["erro"] is not None,
        str(r),
    )

    # 7. Rejeição de host local (SSRF).
    r = abrir_url("http://localhost:8501/")
    caso(
        "abrir_url rejeita localhost",
        r["ok"] is False and r["erro"] is not None,
        str(r),
    )

    # 8. verificar_endpoint com HEAD 200 mockado.
    with patch(
        f"{alvo}.requests.head",
        return_value=_RespostaMock(200, "https://exemplo.com/saude", ""),
    ):
        r = verificar_endpoint("https://exemplo.com/saude")
        caso(
            "verificar_endpoint com HEAD 200 retorna ok=True",
            r["ok"] is True and r["status"] == 200 and r["erro"] is None,
            str(r),
        )

    # 9. verificar_endpoint com HEAD 405 cai para GET sem baixar o corpo.
    with patch(
        f"{alvo}.requests.head",
        return_value=_RespostaMock(405, "https://exemplo.com/saude", ""),
    ), patch(
        f"{alvo}.requests.get",
        return_value=_RespostaMock(200, "https://exemplo.com/saude", ""),
    ):
        r = verificar_endpoint("https://exemplo.com/saude")
        caso(
            "verificar_endpoint com HEAD 405 usa fallback GET",
            r["ok"] is True and r["status"] == 200,
            str(r),
        )

    # 10. verificar_pagina sem sinais de erro não sinaliza falso positivo.
    html_limpo = "<html><head><title>OK</title></head><body><p>Tudo certo</p></body></html>"
    with patch(f"{alvo}.detectar_motores", return_value=dict(sem_motor)), patch(
        f"{alvo}.requests.get",
        return_value=_RespostaMock(200, "https://exemplo.com/", html_limpo),
    ):
        r = verificar_pagina("https://exemplo.com/")
        caso(
            "verificar_pagina sem sinais de erro retorna tem_erro_visivel=False",
            r["ok"] is True
            and r["tem_erro_visivel"] is False
            and r["sinais_erro"] == [],
            str(r),
        )

    total = len(resultados)
    passaram = sum(1 for _, ok, _ in resultados if ok)
    print(f"\n{passaram}/{total} casos passaram.")
    return 0 if passaram == total else 1


if __name__ == "__main__":
    sys.exit(_rodar_testes())
