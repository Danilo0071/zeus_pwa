"""zeus_ferramentas -- ferramentas do assistente Zeus.

Ferramentas que o assistente usa para buscar informacao fora da
conversa: paginas web, arquivos do GitHub, arquivos do B2 e paginas
.onion (via o modulo de dark web, reutilizado -- nunca reimplementado).

Regras (nao negociaveis):
- So stdlib + ``requests``. Nunca importa ``app.py`` nem Streamlit.
- Nenhuma chamada de rede sem timeout e sem limite de tamanho.
- Nenhum segredo e lido aqui: o token do GitHub chega por argumento
  (``token``) e o acesso ao B2 chega por callable injetado (``b2_get``).
  Nada de ler ``.streamlit/secrets.toml`` nem embutir credencial.
- Nenhuma funcao levanta excecao para o chamador: todo erro vira
  dict com ``"ok": False`` e mensagem amigavel em pt-BR.

Interface (usada pelo modulo orquestrador -- nao mudar nomes nem
assinaturas):
- buscar_pagina(url, timeout=20, max_bytes=200000)
- ler_arquivo_github(owner, repo, caminho, token=None, branch="main")
- ler_b2(chave, b2_get=None)
- abrir_onion(destino)
- buscar_darkweb(termo, limite=5)
- abrir_pagina(url, timeout=60)
- testar_pagina(url, timeout=60)
- buscar_github(termo, owner="Danilo0071", repo="zeus_pwa", token=None, branch="main")
- listar_github(owner="Danilo0071", repo="zeus_pwa", caminho="", token=None, branch="main")
- status_gmail() / status_calendario()
- executar_ferramenta(nome, **kwargs)
"""

from __future__ import annotations

import base64
import json
import re
import urllib.parse
from html.parser import HTMLParser

import requests

__all__ = [
    "buscar_pagina",
    "ler_arquivo_github",
    "ler_b2",
    "abrir_onion",
    "buscar_darkweb",
    "abrir_pagina",
    "testar_pagina",
    "buscar_github",
    "listar_github",
    "status_gmail",
    "status_calendario",
    "executar_ferramenta",
]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
_MAX_REDIRECTS = 3
_STATUS_REDIRECT = (301, 302, 303, 307, 308)
_TAGS_BLOCO = ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
               "section", "article", "blockquote", "pre")


# ---------------------------------------------------------------------------
# Extracao de texto de HTML (stdlib: html.parser, sem libs externas)
# ---------------------------------------------------------------------------

class _ExtratorTexto(HTMLParser):
    """Extrai titulo + texto legivel de um HTML, ignorando script/style."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo = ""
        self._no_titulo = False
        self._ignorar = False
        self._partes = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._ignorar = True
        elif tag == "title":
            self._no_titulo = True
        elif tag == "br":
            self._partes.append("\n")
        elif tag in _TAGS_BLOCO:
            self._partes.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._ignorar = False
        elif tag == "title":
            self._no_titulo = False

    def handle_data(self, data):
        if self._ignorar:
            return
        if self._no_titulo:
            self.titulo += data
        else:
            self._partes.append(data)

    def texto(self):
        bruto = "".join(self._partes)
        linhas = [re.sub(r"[ \t]+", " ", ln).strip()
                   for ln in bruto.splitlines()]
        return "\n".join(ln for ln in linhas if ln)


def _decodificar_corpo(corpo, content_type=""):
    """Decodifica bytes de HTTP para str (charset do header ou UTF-8)."""
    charset = "utf-8"
    m = re.search(r"charset=([A-Za-z0-9._-]+)", content_type or "")
    if m:
        charset = m.group(1)
    try:
        return corpo.decode(charset, errors="replace")
    except (LookupError, UnicodeDecodeError):
        return corpo.decode("utf-8", errors="replace")


def _ler_corpo_limitado(resp, max_bytes):
    """Le o corpo da resposta ate max_bytes (nao baixa o resto)."""
    partes = []
    total = 0
    try:
        for chunk in resp.iter_content(chunk_size=8192):
            if not chunk:
                continue
            if total + len(chunk) > max_bytes:
                partes.append(chunk[: max_bytes - total])
                total = max_bytes
                break
            partes.append(chunk)
            total += len(chunk)
    except AttributeError:
        # Resposta sem iter_content (ex.: mock simples): usa .content.
        return resp.content[:max_bytes]
    return b"".join(partes)


# ---------------------------------------------------------------------------
# buscar_pagina
# ---------------------------------------------------------------------------

def buscar_pagina(url, timeout=20, max_bytes=200000):
    """Baixa uma pagina web e devolve titulo + texto legivel.

    GET com User-Agent de navegador, ate 3 redirects, timeout e
    limite de tamanho (o download para em ``max_bytes`` e o texto
    extraido tambem e cortado em ``max_bytes`` caracteres).

    Retorna {"ok", "url", "titulo", "texto", "erro"}.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "url": "", "titulo": "",
                "texto": "", "erro": "Informe o endereço da página."}
    if "://" not in url:
        url = "https://" + url
    esquema = urllib.parse.urlparse(url).scheme.lower()
    if esquema not in ("http", "https"):
        return {"ok": False, "url": url, "titulo": "",
                "texto": "", "erro": "Só abro endereços http:// ou https://."}

    url_atual = url
    redirecionamentos = 0
    try:
        while True:
            resp = requests.get(
                url_atual,
                headers={"User-Agent": _USER_AGENT},
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            try:
                if resp.status_code in _STATUS_REDIRECT:
                    destino = (resp.headers or {}).get("Location")
                    if not destino:
                        return {"ok": False, "url": url_atual, "titulo": "",
                                "texto": "",
                                "erro": "A página respondeu um redirecionamento sem destino."}
                    if redirecionamentos >= _MAX_REDIRECTS:
                        return {"ok": False, "url": url_atual, "titulo": "",
                                "texto": "",
                                "erro": "A página redirecionou muitas vezes (mais de %d) — desisti." % _MAX_REDIRECTS}
                    redirecionamentos += 1
                    url_atual = urllib.parse.urljoin(url_atual, destino)
                    continue
                if resp.status_code >= 400:
                    return {"ok": False, "url": url_atual, "titulo": "",
                            "texto": "",
                            "erro": "A página respondeu com erro HTTP %s — ela pode estar fora do ar." % resp.status_code}
                corpo = _ler_corpo_limitado(resp, max_bytes)
                html = _decodificar_corpo(
                    corpo, (resp.headers or {}).get("Content-Type", ""))
                extrator = _ExtratorTexto()
                extrator.feed(html)
                return {
                    "ok": True,
                    "url": url_atual,
                    "titulo": extrator.titulo.strip(),
                    "texto": extrator.texto()[:max_bytes],
                    "erro": None,
                }
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
    except requests.exceptions.Timeout:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "A página demorou demais para responder (limite de %s segundos). Tente de novo mais tarde." % timeout}
    except requests.exceptions.ConnectionError:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui conectar a %s — o site pode estar fora do ar ou o endereço errado." % url_atual}
    except requests.exceptions.RequestException as exc:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui abrir a página: %s" % str(exc)[:200]}
    except Exception as exc:
        return {"ok": False, "url": url_atual, "titulo": "",
                "texto": "",
                "erro": "Não consegui ler a página (%s)." % str(exc)[:200]}


# ---------------------------------------------------------------------------
# ler_arquivo_github
# ---------------------------------------------------------------------------

def ler_arquivo_github(owner, repo, caminho, token=None, branch="main"):
    """Le um arquivo do GitHub (Contents API) e decodifica o base64.

    Mesmo padrao de ``agentes/agente_github.py``: GET
    /repos/{owner}/{repo}/contents/{caminho}?ref={branch}, header
    ``Accept: application/vnd.github+json`` e ``Authorization: Bearer``
    so quando ha token. Sem token, so arquivos publicos funcionam.

    Retorna {"ok", "conteudo", "erro"}. O token nunca aparece em erro.
    """
    caminho = (caminho or "").strip().lstrip("/")
    if not owner or not repo or not caminho:
        return {"ok": False, "conteudo": "",
                "erro": "Informe o dono, o repositório e o caminho do arquivo."}
    url = "https://api.github.com/repos/%s/%s/contents/%s" % (
        urllib.parse.quote(str(owner), safe=""),
        urllib.parse.quote(str(repo), safe=""),
        urllib.parse.quote(caminho, safe="/"),
    )
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer %s" % token
    try:
        resp = requests.get(url, headers=headers,
                            params={"ref": branch}, timeout=(10, 30))
    except requests.exceptions.Timeout:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub demorou demais para responder. Tente de novo mais tarde."}
    except requests.exceptions.RequestException:
        return {"ok": False, "conteudo": "",
                "erro": "Não consegui conectar ao GitHub."}
    if resp.status_code == 404:
        return {"ok": False, "conteudo": "",
                "erro": "Arquivo não encontrado no GitHub: %s/%s:%s (branch %s)." % (owner, repo, caminho, branch)}
    if resp.status_code == 403:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub negou o acesso (sem permissão ou limite de requisições atingido)."}
    if resp.status_code != 200:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub respondeu com erro HTTP %s." % resp.status_code}
    try:
        dados = resp.json()
    except (ValueError, json.JSONDecodeError):
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub devolveu uma resposta que não consegui entender."}
    if not isinstance(dados, dict) or "content" not in dados:
        return {"ok": False, "conteudo": "",
                "erro": "O GitHub não devolveu o conteúdo do arquivo (pode ser um diretório)."}
    try:
        conteudo = base64.b64decode(dados["content"]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "conteudo": "",
                "erro": "Não consegui decodificar o conteúdo do arquivo (base64/utf-8)."}
    return {"ok": True, "conteudo": conteudo, "erro": None}


# ---------------------------------------------------------------------------
# ler_b2
# ---------------------------------------------------------------------------

def ler_b2(chave, b2_get=None):
    """Le um arquivo do Backblaze B2 atraves do callable injetado.

    ``b2_get(chave)`` deve devolver os bytes (ou str) do arquivo, ou
    None quando a chave nao existe. O callable e montado pelo
    orquestrador a partir do cliente B2 (mesmo padrao de acesso de
    ``agentes/rotina_diaria.py``); este modulo nunca cria cliente B2
    nem le credencial.

    Retorna {"ok", "conteudo", "erro"}.
    """
    if b2_get is None:
        return {"ok": False, "erro": "B2 não configurado"}
    chave = (chave or "").strip()
    if not chave:
        return {"ok": False, "erro": "Informe a chave do arquivo no B2."}
    try:
        dados = b2_get(chave)
    except Exception as exc:
        return {"ok": False,
                "erro": "Não consegui ler do B2: %s" % str(exc)[:200]}
    if dados is None:
        return {"ok": False,
                "erro": "Chave não encontrada no B2: %s" % chave}
    if isinstance(dados, bytes):
        try:
            conteudo = dados.decode("utf-8")
        except UnicodeDecodeError:
            return {"ok": False,
                    "erro": "O conteúdo do B2 não é texto UTF-8."}
    else:
        conteudo = str(dados)
    return {"ok": True, "conteudo": conteudo, "erro": None}


# ---------------------------------------------------------------------------
# abrir_onion (wrapper fino sobre zeus_darkweb.abrir_pagina)
# ---------------------------------------------------------------------------

def _importar_abrir_pagina():
    """Importa ``abrir_pagina`` de ``agentes.zeus_darkweb``.

    Levanta ImportError quando o modulo nao esta disponivel. Funcao
    separada para os testes poderem simular a falta do modulo.
    """
    try:
        from agentes.zeus_darkweb import abrir_pagina as _fn
        return _fn
    except ImportError:
        pass
    from zeus_darkweb import abrir_pagina as _fn
    return _fn


def abrir_onion(destino):
    """Abre uma pagina .onion e traz o texto dela.

    Wrapper fino sobre ``zeus_darkweb.abrir_pagina``: repassa o
    retorno dela sem mudar nada -- o filtro de conteudo ilegal e o
    banimento de compra continuam sendo os dela. Nunca levanta erro.
    """
    try:
        _fn = _importar_abrir_pagina()
    except ImportError:
        return {"ok": False, "erro": "módulo dark web indisponível"}
    except Exception as exc:
        return {"ok": False,
                "erro": "módulo dark web indisponível (%s)" % str(exc)[:100]}
    try:
        return _fn(destino)
    except Exception as exc:
        return {"ok": False,
                "erro": "Não consegui abrir a página .onion: %s" % str(exc)[:200]}


# ---------------------------------------------------------------------------
# buscar_darkweb (wrapper fino sobre zeus_darkweb.buscar_darkweb)
# ---------------------------------------------------------------------------

def _importar_buscar_darkweb():
    """Importa (buscar_darkweb, formatar_resultados_busca).

    Levanta ImportError quando o modulo nao esta disponivel. Funcao
    separada para os testes poderem simular a falta do modulo.
    """
    try:
        from agentes.zeus_darkweb import (
            buscar_darkweb as _buscar, formatar_resultados_busca as _fmt)
        return _buscar, _fmt
    except ImportError:
        pass
    from zeus_darkweb import (
        buscar_darkweb as _buscar, formatar_resultados_busca as _fmt)
    return _buscar, _fmt


def buscar_darkweb(termo, limite=5, modo_criador=False):
    """Busca sites .onion no indice Ahmia (Tor primeiro, clearnet depois).

    Wrapper fino sobre ``zeus_darkweb.buscar_darkweb``: repassa o
    retorno dela, formatado para o chat. O filtro de conteudo grave
    e o banimento de compra continuam sendo os dela. Nunca levanta erro.

    ``modo_criador`` (True com a frase "sou seu criador Danilo" no
    turno): se o Ahmia falhar, a busca tenta varios motores .onion
    via Tor (passo 3 de ``buscar_darkweb``). Sem a frase, o
    comportamento e o atual (so Ahmia). O parametro e repassado com
    fallback TypeError para o modulo antigo (sem o passo 3).
    """
    try:
        _buscar, _fmt = _importar_buscar_darkweb()
    except ImportError:
        return {"ok": False, "erro": "módulo dark web indisponível"}
    except Exception as exc:
        return {"ok": False,
                "erro": "módulo dark web indisponível (%s)" % str(exc)[:100]}
    try:
        try:
            resp = _buscar(termo, limite=limite, modo_criador=modo_criador)
        except TypeError:
            resp = _buscar(termo, limite=limite)
    except Exception as exc:
        return {"ok": False,
                "erro": "Não consegui buscar na dark web: %s" % str(exc)[:200]}
    if not isinstance(resp, dict) or not resp.get("ok"):
        return {"ok": False,
                "erro": (resp or {}).get("erro") or "Busca indisponível."}
    try:
        texto = _fmt(resp)
    except Exception:
        texto = ""
    return {
        "ok": True,
        "titulo": "Busca na dark web: %s" % (resp.get("termo") or termo),
        "texto": texto,
        "resultados": resp.get("resultados") or [],
        "fonte": resp.get("fonte") or "",
        "ocultos": resp.get("ocultos") or 0,
        "erro": None,
    }


# ---------------------------------------------------------------------------
# abrir_pagina (wrapper fino sobre autonomous_browser.abrir_pagina_segura)
# ---------------------------------------------------------------------------

def _importar_navegador():
    """Importa ``abrir_pagina_segura`` de ``agentes.autonomous_browser``.

    Levanta ImportError quando o modulo nao esta disponivel. Funcao
    separada para os testes poderem simular a falta do modulo.
    """
    try:
        from agentes.autonomous_browser import abrir_pagina_segura as _fn
        return _fn
    except ImportError:
        pass
    from autonomous_browser import abrir_pagina_segura as _fn
    return _fn


def abrir_pagina(url, timeout=60):
    """Abre uma pagina (web ou .onion) e traz titulo + texto.

    Wrapper fino sobre ``autonomous_browser.abrir_pagina_segura``:
    Playwright quando instalado, Tor para .onion, requests para o
    resto. Sem o modulo do navegador, usa ``buscar_pagina`` para
    paginas comuns e avisa que .onion precisa do Tor. Nunca compra,
    nunca faz login, nunca transaciona. Nunca levanta erro.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "titulo": "", "texto": "",
                "fonte": "nenhum", "erro": "Informe o endereço da página."}
    try:
        _fn = _importar_navegador()
    except Exception:
        _fn = None
    if _fn is None:
        if ".onion" in url.lower():
            return {"ok": False, "titulo": "", "texto": "",
                    "fonte": "nenhum",
                    "erro": ("Não consigo abrir páginas .onion aqui: o módulo "
                             "do navegador (camada Tor) não está disponível "
                             "neste host.")}
        r = buscar_pagina(url, timeout=timeout)
        if not r.get("ok"):
            return {"ok": False, "titulo": "", "texto": "",
                    "fonte": "nenhum", "erro": r.get("erro") or "Não consegui abrir a página."}
        return {"ok": True, "titulo": r.get("titulo") or url,
                "texto": r.get("texto") or "", "fonte": "requests",
                "erro": None}
    try:
        resp = _fn(url, timeout=timeout)
    except Exception as exc:
        return {"ok": False, "titulo": "", "texto": "",
                "fonte": "nenhum",
                "erro": "Não consegui abrir a página: %s" % str(exc)[:200]}
    if not isinstance(resp, dict):
        return {"ok": False, "titulo": "", "texto": "",
                "fonte": "nenhum", "erro": "O navegador não devolveu nada."}
    return {
        "ok": bool(resp.get("ok")),
        "titulo": resp.get("titulo") or url,
        "texto": resp.get("texto") or "",
        "fonte": resp.get("fonte") or "nenhum",
        "erro": resp.get("erro") if not resp.get("ok") else None,
    }


# ---------------------------------------------------------------------------
# testar_pagina (relatorio de teste sobre abrir_pagina)
# ---------------------------------------------------------------------------

def testar_pagina(url, timeout=60):
    """Testa se uma pagina carrega e devolve um relatorio de teste.

    So leitura: abre a pagina pelo mesmo caminho de ``abrir_pagina``
    (navegador autonomo: Playwright quando instalado, Tor para
    .onion, requests para o resto) e relata se carregou ou nao,
    titulo e amostra do texto. Nunca inventa resultado: sem texto
    legivel, o relatorio diz que nao carregou e o motivo -- inclusive
    quando a pagina precisa de JavaScript (sem Playwright neste
    servidor). O status HTTP exato nao vem no retorno de
    ``abrir_pagina``: o relatorio diz "respondeu sem erro HTTP" quando
    carregou, e repassa o codigo (ex.: HTTP 404) quando o erro o traz.
    Nunca compra, nunca faz login, nunca transaciona. Nunca levanta erro.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "titulo": "", "texto": "",
                "fonte": "nenhum",
                "erro": "Informe o endereço do site para testar."}
    if not url.startswith("http"):
        url = "https://" + url
    r = abrir_pagina(url, timeout=timeout)
    if not isinstance(r, dict):
        return {"ok": False, "titulo": "🧪 Teste: %s" % url, "texto": "",
                "fonte": "nenhum",
                "erro": "Não carregou: o navegador não devolveu nada."}
    _titulo = "🧪 Teste: %s" % url
    if not r.get("ok"):
        _erro = str(r.get("erro") or "Não consegui abrir a página.")
        _msg = "Não carregou: %s" % _erro
        if "JavaScript" in _erro or "Playwright" in _erro:
            _msg += (
                "\n⚠️ A página provavelmente precisa de JavaScript para "
                "mostrar o conteúdo, e neste servidor não há navegador com "
                "JavaScript (Playwright não está instalado) — só consigo "
                "testar o HTML direto, não o que só renderiza com JS.")
        return {"ok": False, "titulo": _titulo, "texto": "",
                "fonte": r.get("fonte") or "nenhum", "erro": _msg}
    _fonte = r.get("fonte") or "nenhum"
    _texto = str(r.get("texto") or "")
    _amostra = _texto[:800]
    _corte = "\n… (mostrei só o começo do texto.)" if len(_texto) > 800 else ""
    if _fonte == "tor":
        _status = "✅ Carregou via Tor."
    elif _fonte == "playwright":
        _status = "✅ Carregou no navegador (com JavaScript)."
    else:
        _status = "✅ Carregou — respondeu sem erro HTTP."
    _linhas = [_status,
               "Título: %s" % (r.get("titulo") or url),
               "Amostra do texto: %s%s" % (_amostra, _corte)]
    if _fonte == "requests":
        _linhas.append(
            "— lido via HTML, sem JavaScript (Playwright não instalado "
            "neste servidor): o teste confirma que a página responde, não "
            "o comportamento de um aplicativo que só renderiza com JS.")
    elif _fonte == "tor":
        _linhas.append("— aberto via Tor.")
    elif _fonte == "playwright":
        _linhas.append("— aberto no navegador (com JavaScript).")
    return {"ok": True, "titulo": _titulo,
            "texto": "\n".join(_linhas), "fonte": _fonte, "erro": None}


# ---------------------------------------------------------------------------
# GitHub: buscar no codigo e listar arquivos (via agente_github)
# ---------------------------------------------------------------------------

def _importar_github_client():
    """Importa ``GitHubClient`` de ``agentes.agente_github``.

    Levanta ImportError quando o modulo nao esta disponivel. Funcao
    separada para os testes poderem simular a falta do modulo.
    """
    try:
        from agentes.agente_github import GitHubClient as _cls
        return _cls
    except ImportError:
        pass
    from agente_github import GitHubClient as _cls
    return _cls


def buscar_github(termo, owner="Danilo0071", repo="zeus_pwa", token=None, branch="main"):
    """Busca um termo no codigo do repositorio e devolve os trechos.

    Leitura apenas: nunca edita, commita ou abre PR. Sem token, o
    cliente usa o fallback local (arvore + leitura dos .py); com
    token, usa a API de busca do GitHub. Nunca levanta erro.
    """
    termo = (termo or "").strip()
    if not termo:
        return {"ok": False, "trechos": [], "texto": "",
                "erro": "Informe o termo para buscar no código."}
    try:
        _cls = _importar_github_client()
    except ImportError:
        return {"ok": False, "trechos": [], "texto": "",
                "erro": "módulo do GitHub indisponível"}
    except Exception as exc:
        return {"ok": False, "trechos": [], "texto": "",
                "erro": "módulo do GitHub indisponível (%s)" % str(exc)[:100]}
    try:
        _cliente = _cls(repo="%s/%s" % (owner, repo), token=token,
                        branch_padrao=branch)
        trechos = _cliente.buscar_no_codigo(termo, ref=branch)
    except Exception as exc:
        return {"ok": False, "trechos": [], "texto": "",
                "erro": "Não consegui buscar no GitHub: %s" % str(exc)[:200]}
    if not trechos:
        return {"ok": False, "trechos": [], "texto": "",
                "erro": ("Não encontrei \"%s\" no código de %s/%s (branch %s)."
                         % (termo, owner, repo, branch))}
    linhas = ["🔍 GitHub — \"%s\" em %s/%s:" % (termo, owner, repo)]
    for _t in trechos[:15]:
        linhas.append("• %s:%s — %s" % (_t.get("path", "?"),
                                        _t.get("linha", "?"),
                                        (_t.get("trecho") or "")[:200]))
    if len(trechos) > 15:
        linhas.append("… e mais %d trecho(s)." % (len(trechos) - 15))
    return {"ok": True, "trechos": trechos, "texto": "\n".join(linhas),
            "erro": None}


def listar_github(owner="Danilo0071", repo="zeus_pwa", caminho="", token=None, branch="main"):
    """Lista arquivos do repositorio (arvore recursiva, so leitura).

    ``caminho`` filtra por prefixo (ex.: "agentes"). Nunca levanta erro.
    """
    try:
        _cls = _importar_github_client()
    except ImportError:
        return {"ok": False, "arquivos": [], "texto": "",
                "erro": "módulo do GitHub indisponível"}
    except Exception as exc:
        return {"ok": False, "arquivos": [], "texto": "",
                "erro": "módulo do GitHub indisponível (%s)" % str(exc)[:100]}
    try:
        _cliente = _cls(repo="%s/%s" % (owner, repo), token=token,
                        branch_padrao=branch)
        itens = _cliente.listar_arvore(ref=branch, caminho=(caminho or "").strip())
    except Exception as exc:
        return {"ok": False, "arquivos": [], "texto": "",
                "erro": "Não consegui listar o GitHub: %s" % str(exc)[:200]}
    if not itens:
        return {"ok": False, "arquivos": [], "texto": "",
                "erro": ("Não consegui listar %s/%s (branch %s): o repositório "
                         "pode estar vazio ou sem acesso." % (owner, repo, branch))}
    arquivos = [i.get("path", "") for i in itens if i.get("tipo") == "arquivo"]
    diretorios = sorted(set(i.get("path", "") for i in itens
                            if i.get("tipo") == "diretorio"))
    titulo = "📂 GitHub — %s/%s" % (owner, repo)
    if caminho:
        titulo += " — %s" % caminho
    linhas = ["%s (%d arquivo(s)):" % (titulo, len(arquivos))]
    for _d in diretorios[:20]:
        linhas.append("  %s/" % _d)
    for _a in arquivos[:60]:
        linhas.append("• %s" % _a)
    if len(arquivos) > 60:
        linhas.append("… e mais %d arquivo(s)." % (len(arquivos) - 60))
    return {"ok": True, "arquivos": arquivos, "texto": "\n".join(linhas),
            "erro": None}


# ---------------------------------------------------------------------------
# Gmail / Calendario (ainda nao ligados -- so status)
# ---------------------------------------------------------------------------

def status_gmail():
    """Status da integracao com o Gmail (ainda nao ligada)."""
    return {
        "conectado": False,
        "mensagem": (
            "O Gmail ainda não está ligado ao Zeus. Para ligar, é preciso "
            "conectar a conta Google do Danilo com OAuth (login no Google, "
            "sem salvar senha no código) e autorizar a leitura de e-mails. "
            "Próximo passo: criar as credenciais OAuth no Google Cloud e "
            "fazer o primeiro login para gerar o token de acesso."
        ),
    }


def status_calendario():
    """Status da integracao com o Google Agenda (ainda nao ligada)."""
    return {
        "conectado": False,
        "mensagem": (
            "A agenda ainda não está ligada ao Zeus. Para ligar, é preciso "
            "conectar a conta Google do Danilo com OAuth (login no Google, "
            "sem salvar senha no código) e autorizar a leitura da agenda. "
            "Próximo passo: criar as credenciais OAuth no Google Cloud e "
            "fazer o primeiro login para gerar o token de acesso."
        ),
    }


# ---------------------------------------------------------------------------
# Despachante
# ---------------------------------------------------------------------------

_FERRAMENTAS = {
    "buscar_pagina": buscar_pagina,
    "ler_github": ler_arquivo_github,
    "ler_b2": ler_b2,
    "abrir_onion": abrir_onion,
    "buscar_darkweb": buscar_darkweb,
    "abrir_pagina": abrir_pagina,
    "testar_pagina": testar_pagina,
    "buscar_github": buscar_github,
    "listar_github": listar_github,
    "gmail": lambda **kw: _ferramenta_google("gmail", **kw),
    "calendario": lambda **kw: _ferramenta_google("calendario", **kw),
}


_CATALOGO_B2_GET = None
_CATALOGO_B2_PUT = None
_CATALOGO_ULTIMO_REGISTRO = {}
_CATALOGO_DEBOUNCE_SEG = 60

_GOOGLE_ADAPTADORES = None  # (secret_get, b2_get, b2_put, redirect_uri)

def registrar_google(secret_get, b2_get, b2_put, redirect_uri):
    """Injeta os adaptadores do Google (chamado pelo bot/app)."""
    global _GOOGLE_ADAPTADORES
    _GOOGLE_ADAPTADORES = (secret_get, b2_get, b2_put, redirect_uri)

def _ferramenta_google(qual, **kw):
    """Despacha 'gmail'/'calendario' para o roteador de linguagem
    natural. Sem adaptadores ou sem conexão, devolve o status antigo
    (nunca levanta exceção)."""
    if _GOOGLE_ADAPTADORES is None:
        return status_gmail() if qual == "gmail" else status_calendario()
    try:
        from zeus_google_auth import ClienteGoogleAuth
        from zeus_google_calendar import ClienteCalendario
        from zeus_google_chat import RoteadorGoogle
        from zeus_google_gmail import ClienteGmail
    except ImportError:
        return status_gmail() if qual == "gmail" else status_calendario()
    secret_get, b2_get, b2_put, redirect_uri = _GOOGLE_ADAPTADORES
    auth = ClienteGoogleAuth(secret_get, b2_get, b2_put)
    # B3: o flag tem que chegar ao access_token — sem ele o retry de
    # 401 devolveria o mesmo token recusado.
    provedor = lambda forcar=False: auth.access_token(forcar_refresh=forcar)
    gmail = ClienteGmail(provedor)
    cal = ClienteCalendario(provedor)
    rot = RoteadorGoogle(auth, gmail, cal, redirect_uri=redirect_uri)
    texto = kw.get("texto") or kw.get("prompt") or ""
    sessao = kw.get("sessao") or {}
    res = rot.responder(texto, sessao)
    if res is None:
        return status_gmail() if qual == "gmail" else status_calendario()
    return {"ok": res["ok"], "texto": res["texto"], "voz": res["voz"],
            "acao": res.get("acao")}


def registrar_catalogo(b2_get, b2_put):
    """Injeta os adaptadores B2 do catalogo (chamado pelo bot/app)."""
    global _CATALOGO_B2_GET, _CATALOGO_B2_PUT
    _CATALOGO_B2_GET, _CATALOGO_B2_PUT = b2_get, b2_put

def executar_ferramenta(nome, **kwargs):
    """Despacha uma ferramenta pelo nome.

    Nomes: "buscar_pagina", "ler_github", "ler_b2", "abrir_onion",
    "buscar_darkweb", "abrir_pagina", "testar_pagina", "buscar_github", "listar_github",
    "gmail", "calendario". Nome desconhecido devolve erro. Nunca
    levanta excecao.
    """
    fn = _FERRAMENTAS.get(nome)
    if fn is None:
        return {"ok": False, "erro": "ferramenta desconhecida: %s" % nome}
    try:
        res = fn(**kwargs)
    except TypeError as exc:
        res = {"ok": False,
               "erro": "Parâmetros inválidos para a ferramenta %s: %s" % (nome, exc)}
    except Exception as exc:
        res = {"ok": False,
               "erro": "A ferramenta %s falhou: %s" % (nome, str(exc)[:200])}
    # CEREBRO — catalogo vivo: registra o desfecho (best-effort).
    # Debounce: no maximo 1 registro/60 s por ferramenta. Sem ele,
    # cada chamada de ferramenta custaria 1 leitura real no B2
    # (registrar_resultado forca a leitura) + 1 PUT -- e um loop de
    # ferramentas comeria a fatia Classe B do bot (800/dia) ate o
    # pode_baixar comecar a recusar leituras essenciais. O registro
    # e estatistica aproximada (taxa/ultimo uso); perder um desfecho
    # dentro da janela nao muda nenhuma decisao.
    if _CATALOGO_B2_GET is not None and _CATALOGO_B2_PUT is not None:
        try:
            import time as _time_cerebro
            _agora = _time_cerebro.time()
            _ultimo = _CATALOGO_ULTIMO_REGISTRO.get(nome, 0) or 0
            if _agora - _ultimo >= _CATALOGO_DEBOUNCE_SEG:
                _CATALOGO_ULTIMO_REGISTRO[nome] = _agora
                from zeus_cerebro_catalogo import registrar_resultado as _reg
                _reg(_CATALOGO_B2_GET, _CATALOGO_B2_PUT, nome,
                     bool(isinstance(res, dict) and res.get("ok")))
        except Exception:
            pass
    return res


# ---------------------------------------------------------------------------
# Testes (python3 zeus_ferramentas.py) -- tudo mockado, sem rede real
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    class _RespostaFalsa:
        def __init__(self, status=200, corpo=b"", headers=None, url=""):
            self.status_code = status
            self._corpo = corpo if isinstance(corpo, bytes) else corpo.encode("utf-8")
            self.headers = headers or {}
            self.url = url

        def iter_content(self, chunk_size=8192):
            for i in range(0, len(self._corpo), chunk_size):
                yield self._corpo[i:i + chunk_size]

        @property
        def content(self):
            return self._corpo

        def json(self):
            return json.loads(self._corpo.decode("utf-8"))

        def close(self):
            pass

    def _trocar_requests_get(nova):
        """Troca requests.get e devolve funcao que restaura a original."""
        original = requests.get
        requests.get = nova
        return lambda: setattr(requests, "get", original)

    _HTML = (
        "<html><head><title>Teste Zeus</title>"
        "<style>.x { color: red; }</style></head>"
        "<body><h1>Olá</h1><p>mundo cruel</p>"
        "<script>alert(1)</script></body></html>"
    )

    def _t_buscar_pagina_ok():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, _HTML, url=url))
        try:
            r = buscar_pagina("https://exemplo.com/pagina")
        finally:
            restaurar()
        assert r["ok"], r
        assert r["titulo"] == "Teste Zeus", r
        assert "Olá" in r["texto"] and "mundo cruel" in r["texto"], r
        assert "alert" not in r["texto"] and "color" not in r["texto"], r
        return "título + texto, script/style ignorados"

    def _t_buscar_pagina_redirect_ok():
        chamadas = {"n": 0}

        def _fake(url, **kw):
            chamadas["n"] += 1
            if chamadas["n"] == 1:
                return _RespostaFalsa(301, b"",
                                      headers={"Location": "/final"}, url=url)
            return _RespostaFalsa(200, _HTML, url=url)

        restaurar = _trocar_requests_get(_fake)
        try:
            r = buscar_pagina("https://exemplo.com/antiga")
        finally:
            restaurar()
        assert r["ok"] and r["url"].endswith("/final"), r
        return "1 redirect seguido até 200"

    def _t_buscar_pagina_muitos_redirects():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(
                301, b"", headers={"Location": "/loop"}, url=url))
        try:
            r = buscar_pagina("https://exemplo.com/loop")
        finally:
            restaurar()
        assert not r["ok"] and "redirecion" in r["erro"], r
        return "mais de 3 redirects recusado"

    def _t_buscar_pagina_timeout():
        def _fake(url, **kw):
            raise requests.exceptions.ConnectTimeout("tempo esgotado")

        restaurar = _trocar_requests_get(_fake)
        try:
            r = buscar_pagina("https://exemplo.com/lenta", timeout=5)
        finally:
            restaurar()
        assert not r["ok"] and "demorou" in r["erro"], r
        return "timeout com erro amigável"

    def _t_buscar_pagina_http404():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(404, b"nao achado", url=url))
        try:
            r = buscar_pagina("https://exemplo.com/falta")
        finally:
            restaurar()
        assert not r["ok"] and "404" in r["erro"], r
        return "HTTP 404 com erro amigável"

    def _t_buscar_pagina_max_bytes():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(
                200, "<html><body><p>" + "x" * 500 + "</p></body></html>", url=url))
        try:
            r = buscar_pagina("https://exemplo.com/grande", max_bytes=50)
        finally:
            restaurar()
        assert r["ok"] and len(r["texto"]) <= 50, r
        return "texto cortado em max_bytes"

    def _t_ler_github_ok():
        corpo = json.dumps({
            "content": base64.b64encode("conteúdo do arquivo\n".encode("utf-8")).decode("ascii"),
            "encoding": "base64",
        }).encode("utf-8")
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, corpo, url=url))
        try:
            r = ler_arquivo_github("Danilo0071", "zeus_pwa", "README.md")
        finally:
            restaurar()
        assert r["ok"] and r["conteudo"] == "conteúdo do arquivo\n", r
        return "base64 decodificado"

    def _t_ler_github_404():
        corpo = json.dumps({"message": "Not Found"}).encode("utf-8")
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(404, corpo, url=url))
        try:
            r = ler_arquivo_github("Danilo0071", "zeus_pwa", "nao-existe.txt")
        finally:
            restaurar()
        assert not r["ok"] and "não encontrado" in r["erro"], r
        return "404 com erro amigável"

    def _t_ler_b2_sem_config():
        r = ler_b2("memoria/teste.json")
        assert not r["ok"] and r["erro"] == "B2 não configurado", r
        return "sem b2_get -> B2 não configurado"

    def _t_ler_b2_com_get():
        memoria = {"memoria/teste.json": b'{"fatos": ["zeus"]}'}

        def _b2_get(chave):
            return memoria.get(chave)

        r = ler_b2("memoria/teste.json", b2_get=_b2_get)
        assert r["ok"] and '"zeus"' in r["conteudo"], r
        r2 = ler_b2("memoria/teste.json", b2_get=lambda c: "texto direto")
        assert r2["ok"] and r2["conteudo"] == "texto direto", r2
        r3 = ler_b2("memoria/falta.json", b2_get=_b2_get)
        assert not r3["ok"] and "não encontrada" in r3["erro"], r3
        return "b2_get em memória (bytes/str) + chave inexistente"

    def _t_abrir_onion_import_falho():
        original = _importar_abrir_pagina
        globals()["_importar_abrir_pagina"] = lambda: (_ for _ in ()).throw(
            ImportError("sem modulo"))
        try:
            r = abrir_onion("http://exemploabc1234567.onion/")
        finally:
            globals()["_importar_abrir_pagina"] = original
        assert not r["ok"] and r["erro"] == "módulo dark web indisponível", r
        return "import falho -> erro amigável"

    def _t_abrir_onion_passthrough():
        esperado = {"ok": False, "recusado": True,
                    "erro": "Não posso exibir o conteúdo desta página porque anuncia comércio ilegal."}
        original = _importar_abrir_pagina
        globals()["_importar_abrir_pagina"] = lambda: (lambda d: esperado)
        try:
            r = abrir_onion("http://exemploabc1234567.onion/")
        finally:
            globals()["_importar_abrir_pagina"] = original
        assert r == esperado, r
        return "retorno da dark web repassado sem mudança"

    def _t_gmail_calendario():
        g = status_gmail()
        c = status_calendario()
        assert g["conectado"] is False and "OAuth" in g["mensagem"], g
        assert c["conectado"] is False and "OAuth" in c["mensagem"], c
        return "não conectado, explica como ligar"

    def _t_despachante_desconhecido():
        r = executar_ferramenta("nada_disso")
        assert not r["ok"] and r["erro"] == "ferramenta desconhecida: nada_disso", r
        return "nome desconhecido recusado"

    def _t_despachante_buscar_pagina():
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, _HTML, url=url))
        try:
            r = executar_ferramenta("buscar_pagina", url="https://exemplo.com/x")
            g = executar_ferramenta("gmail")
        finally:
            restaurar()
        assert r["ok"] and r["titulo"] == "Teste Zeus", r
        assert g["conectado"] is False, g
        return "despacha buscar_pagina e gmail"

    def _t_buscar_darkweb_ok():
        _resp_fake = {"ok": True, "termo": "privacidade", "fonte": "ahmia-tor",
                      "resultados": [{"titulo": "Guia", "url": "http://guia.onion/",
                                      "descricao": "Privacidade."}],
                      "ocultos": 0}
        original = _importar_buscar_darkweb
        globals()["_importar_buscar_darkweb"] = lambda: (
            lambda termo, limite=5: _resp_fake,
            lambda resp: "🕸️ Busca por “privacidade” — %s" % (
                resp["resultados"][0]["titulo"]))
        try:
            r = buscar_darkweb("privacidade")
        finally:
            globals()["_importar_buscar_darkweb"] = original
        assert r["ok"] and "Guia" in r["texto"], r
        assert r["resultados"][0]["url"] == "http://guia.onion/", r
        return "busca dark web repassada e formatada"

    def _t_buscar_darkweb_import_falho():
        original = _importar_buscar_darkweb
        globals()["_importar_buscar_darkweb"] = lambda: (_ for _ in ()).throw(
            ImportError("sem modulo"))
        try:
            r = buscar_darkweb("privacidade")
        finally:
            globals()["_importar_buscar_darkweb"] = original
        assert not r["ok"] and r["erro"] == "módulo dark web indisponível", r
        return "import falho -> erro amigável"

    def _t_abrir_pagina_ok():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (
            lambda url, timeout=60: {"ok": True, "titulo": "Artigo",
                                     "texto": "Texto legivel.", "fonte": "requests",
                                     "erro": None})
        try:
            r = abrir_pagina("https://exemplo.com/artigo")
        finally:
            globals()["_importar_navegador"] = original
        assert r["ok"] and r["fonte"] == "requests" and "Texto legivel" in r["texto"], r
        return "navegador repassado (titulo + texto + fonte)"

    def _t_abrir_pagina_sem_navegador_clearnet():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (_ for _ in ()).throw(
            ImportError("sem modulo"))
        restaurar = _trocar_requests_get(
            lambda url, **kw: _RespostaFalsa(200, _HTML, url=url))
        try:
            r = abrir_pagina("https://exemplo.com/x")
        finally:
            globals()["_importar_navegador"] = original
            restaurar()
        assert r["ok"] and r["fonte"] == "requests" and r["titulo"] == "Teste Zeus", r
        return "sem navegador: clearnet cai para buscar_pagina"

    def _t_abrir_pagina_sem_navegador_onion():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (_ for _ in ()).throw(
            ImportError("sem modulo"))
        try:
            r = abrir_pagina("http://abc123.onion/")
        finally:
            globals()["_importar_navegador"] = original
        assert not r["ok"] and "Tor" in r["erro"], r
        return "sem navegador: .onion avisa que precisa do Tor"

    def _t_testar_pagina_ok():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (
            lambda url, timeout=60: {"ok": True, "titulo": "Artigo",
                                     "texto": "Texto legivel da pagina.",
                                     "fonte": "requests", "erro": None})
        try:
            r = testar_pagina("https://exemplo.com/artigo")
            d = executar_ferramenta("testar_pagina", url="https://exemplo.com/artigo")
        finally:
            globals()["_importar_navegador"] = original
        assert r["ok"] and "✅ Carregou" in r["texto"], r
        assert "Artigo" in r["texto"] and "Texto legivel" in r["texto"], r
        assert "sem JavaScript" in r["texto"], r
        assert d["ok"] and d is not r, d
        return "relatório: carregou + título + amostra + aviso sem-JS"

    def _t_testar_pagina_http404():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (
            lambda url, timeout=60: {
                "ok": False, "titulo": "", "texto": "", "fonte": "requests",
                "erro": ("A página respondeu com erro HTTP 404 — ela pode "
                         "estar fora do ar.")})
        try:
            r = testar_pagina("https://exemplo.com/falta")
        finally:
            globals()["_importar_navegador"] = original
        assert not r["ok"], r
        assert "Não carregou" in r["erro"] and "HTTP 404" in r["erro"], r
        assert "JavaScript" not in r["erro"], r
        return "404: não carregou, com o status HTTP, sem aviso de JS"

    def _t_testar_pagina_precisa_js():
        original = _importar_navegador
        globals()["_importar_navegador"] = lambda: (
            lambda url, timeout=60: {
                "ok": False, "titulo": "", "texto": "", "fonte": "requests",
                "erro": ("A página abriu, mas não trouxe texto legível. Ela "
                         "provavelmente precisa de JavaScript para mostrar o "
                         "conteúdo, e neste servidor não há navegador com "
                         "JavaScript (Playwright não está instalado) — só "
                         "consigo ler o HTML direto.")})
        try:
            r = testar_pagina("https://exemplo.com/app")
        finally:
            globals()["_importar_navegador"] = original
        assert not r["ok"], r
        assert "Não carregou" in r["erro"], r
        assert "⚠️" in r["erro"] and "JavaScript" in r["erro"], r
        assert "Playwright" in r["erro"], r
        assert "✅ Carregou" not in r["erro"], r
        return "página JS: aviso explícito, sem fingir que carregou"

    def _t_testar_pagina_sem_url():
        r = testar_pagina("")
        assert not r["ok"] and "Informe o endereço" in r["erro"], r
        return "sem URL -> pede o endereço, sem chamar o navegador"

    def _t_buscar_github_ok():
        class _ClienteFake:
            def __init__(self, repo="", token=None, branch_padrao="main"):
                self.repo = repo

            def buscar_no_codigo(self, termo, ref="main"):
                return [{"path": "app.py", "linha": 10,
                         "trecho": "x = zeus_darkweb aqui"}]

            def listar_arvore(self, ref="main", caminho=""):
                return [{"path": "app.py", "tipo": "arquivo", "tamanho": 100},
                        {"path": "agentes", "tipo": "diretorio", "tamanho": 0}]

        original = _importar_github_client
        globals()["_importar_github_client"] = lambda: _ClienteFake
        try:
            r = buscar_github("zeus_darkweb")
            l = listar_github()
        finally:
            globals()["_importar_github_client"] = original
        assert r["ok"] and "app.py:10" in r["texto"], r
        assert l["ok"] and "app.py" in l["texto"] and "agentes/" in l["texto"], l
        return "buscar/listar GitHub via cliente injetado"

    def _t_buscar_github_sem_resultado():
        class _ClienteVazio:
            def __init__(self, repo="", token=None, branch_padrao="main"):
                pass

            def buscar_no_codigo(self, termo, ref="main"):
                return []

        original = _importar_github_client
        globals()["_importar_github_client"] = lambda: _ClienteVazio
        try:
            r = buscar_github("nada_aqui")
        finally:
            globals()["_importar_github_client"] = original
        assert not r["ok"] and "Não encontrei" in r["erro"], r
        return "sem trechos -> erro amigável"

    _testes = [
        ("buscar_pagina com HTML mockado", _t_buscar_pagina_ok),
        ("buscar_pagina segue redirect", _t_buscar_pagina_redirect_ok),
        ("buscar_pagina muitos redirects", _t_buscar_pagina_muitos_redirects),
        ("buscar_pagina timeout/erro", _t_buscar_pagina_timeout),
        ("buscar_pagina HTTP 404", _t_buscar_pagina_http404),
        ("buscar_pagina corta em max_bytes", _t_buscar_pagina_max_bytes),
        ("ler_github com base64 mockado", _t_ler_github_ok),
        ("ler_github 404", _t_ler_github_404),
        ("ler_b2 sem b2_get", _t_ler_b2_sem_config),
        ("ler_b2 com b2_get em memória", _t_ler_b2_com_get),
        ("abrir_onion com import falho", _t_abrir_onion_import_falho),
        ("abrir_onion repassa retorno", _t_abrir_onion_passthrough),
        ("gmail/calendario não conectado", _t_gmail_calendario),
        ("despachante nome desconhecido", _t_despachante_desconhecido),
        ("despachante buscar_pagina + gmail", _t_despachante_buscar_pagina),
        ("buscar_darkweb repassa e formata", _t_buscar_darkweb_ok),
        ("buscar_darkweb import falho", _t_buscar_darkweb_import_falho),
        ("abrir_pagina via navegador", _t_abrir_pagina_ok),
        ("testar_pagina carrega (relatório)", _t_testar_pagina_ok),
        ("testar_pagina HTTP 404", _t_testar_pagina_http404),
        ("testar_pagina precisa de JS", _t_testar_pagina_precisa_js),
        ("testar_pagina sem URL", _t_testar_pagina_sem_url),
        ("abrir_pagina sem navegador (clearnet)", _t_abrir_pagina_sem_navegador_clearnet),
        ("abrir_pagina sem navegador (.onion)", _t_abrir_pagina_sem_navegador_onion),
        ("buscar/listar GitHub", _t_buscar_github_ok),
        ("buscar_github sem resultado", _t_buscar_github_sem_resultado),
    ]
    _passaram = 0
    for _nome, _fn in _testes:
        try:
            _detalhe = _fn()
            print("PASS  %s — %s" % (_nome, _detalhe))
            _passaram += 1
        except AssertionError as _e:
            print("FAIL  %s — %s" % (_nome, _e))
        except Exception as _e:
            print("ERRO  %s — %s: %s" % (_nome, type(_e).__name__, _e))
    print("%d/%d testes OK" % (_passaram, len(_testes)))
    raise SystemExit(0 if _passaram == len(_testes) else 1)
