# -*- coding: utf-8 -*-
"""Imagem em linguagem natural + entendimento plaino dos erros (item 6,
2026-12-10 22:13).

Modulo PURO: stdlib-only (re, unicodedata, urllib, json), sem rede
obrigatoria (a rede so acontece em buscar_imagem_web/baixar_imagem_valida,
com http_get/baixar injetaveis para teste), sem segredo, sem escrita, sem
estado global. Nenhuma funcao levanta: entrada invalida devolve None /
{"ok": False}.

O que ele resolve (diagnostico em tests/diagnostico_falhas.py, 27/27):
  F1. "buscar imagem na internet" nao tinha caminho: o roteador via a
      palavra "imagem" e GERAVA (Banana) em vez de buscar na web.
  F2. Pedido de imagem sem a palavra "imagem/foto" e sem gatilho de
      semente ("quero ver como e um leao", "faz desse jeito: ...") caia
      no MISS e ia para a LLM em texto — miss silencioso, sem imagem.
  F3. Transcricao de voz imprecisa ("imagen", "fotu") quebrava os
      regexes, que exigem "imagem"/"foto" exatos.
  F4/F5. Falha de geracao/edicao devolvia erro generico fixo
      ("geracao de imagem falhou nos provedores" /
      "nenhum editor conseguiu editar a foto original") — a causa real
      (limite 429, sem chave, timeout, rede) era descartada.
  F7. "no banana" nao era gatilho: sem a palavra "imagem", o pedido
      nao roteava.
  F8. Falha da escalada para a ponte devolvia o erro cru.
  F10. Pedido de imagem sem assunto ("Nao quero link, quero a imagem",
      22:12, job PM-20261210-221223-E3EE): escalava para a ponte um job
      sem foto/prompt/dados — a ponte nao tem o contexto do turno
      anterior e so podia devolver a mesma pergunta, 6 min depois.
  F11. A guarda de imagem do Telegram so entende markdown ![alt](url):
      link solto (URL nua) chegava ao Danilo como texto.

A guarda de link solto (F11) nao vive neste modulo: fica em
``_tg_enviar_com_voz`` (bot), junto da guarda de markdown — ver
RELATORIO.md.

O que ele NAO faz (limites honestos, ver RELATORIO.md):
  - Nao gera imagem sozinho: ele classifica e busca; a geracao continua
    na cascata existente (Banana/Pollinations/HF) e a edicao na cascata
    existente (Gemini/OpenRouter/HF).
  - Nao faz busca reversa por imagem (foto anexada + "acha uma igual"):
    a busca na web e por TEXTO (a consulta extraida do pedido).
  - Nao encadeia geracao -> busca automaticamente quando a geracao
    falha: a mensagem de erro explica e oferece a busca ("me pede pra
    buscar na internet"), mas nao troca o pedido sozinha.
  - Nao entende "me mostra aquele carro vermelho" (sem a palavra
    imagem/foto e sem "como e"): cai na LLM como antes.
"""
import json
import re
import unicodedata
import urllib.parse
import urllib.request

__all__ = [
    "normalizar",
    "classificar_pedido_imagem",
    "extrair_consulta_busca",
    "extrair_prompt_gerar",
    "buscar_imagem_web",
    "baixar_imagem_valida",
    "explicar_erro",
    "mensagem_falha_midia",
]

# ---------------------------------------------------------------------------
# Normalizacao + tolerancia a transcricao de voz
# ---------------------------------------------------------------------------
# Erros comuns de transcricao (voz -> texto) que quebram os regexes de
# "imagem"/"foto": a palavra certa so existe numa das formas. Substituicao
# por palavra inteira, DEPOIS de tirar os acentos. "imagi" (truncado) NAO
# entra: pode ser "imaginacao". "image"/"photo" entram: o Danilo as vezes
# mistura ingles no meio da frase.
_MAPA_TRANSCRICAO = {
    "imagen": "imagem",
    "fotu": "foto",
    "image": "imagem",
    "photo": "foto",
    "bananna": "banana",
    "banna": "banana",
    "banan": "banana",
}


def normalizar(texto):
    """Minusculas, sem acento, espacos colapsados + mapa de transcricao.

    Mesmo contrato de zeus_cerebro_skills.normalizar, com o mapa a mais.
    Nunca levanta."""
    try:
        txt = str(texto or "")
    except Exception:
        return ""
    txt = unicodedata.normalize("NFD", txt)
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.lower()
    txt = re.sub(r"\s+", " ", txt).strip()
    if not txt:
        return ""
    palavras = []
    for palavra in txt.split(" "):
        palavras.append(_MAPA_TRANSCRICAO.get(palavra, palavra))
    return " ".join(palavras)


# N1: inicios de pergunta (mesma lista de zeus_cerebro_skills): o pedido
# que comeca assim pede explicacao, nao execucao.
_PERGUNTAS_INICIO = (
    "o que", "como", "por que", "porque", "qual", "quais", "quando",
    "onde", "quem", "quantos", "quantas", "de onde", "pra que",
    "para que", "e se",
)

_RE_VIDEO = re.compile(r"\b(video|videos|anima\w*|clipe|gif)\b")
_RE_IMAGEM_SUBST = re.compile(
    r"\b(imagem|imagens|foto|fotos|desenho|desenhos|ilustracao|"
    r"ilustracoes|figura|figuras|capa|capas|avatar|avatares|"
    r"thumbnail|thumbnails)\b")
_RE_GERAR_VERBO = re.compile(
    r"\b(gera|gerar|cria|criar|desenha|desenhar|inventa|inventar|"
    r"imagina|imaginar|faz uma imagem|faz a imagem|gera uma imagem|"
    r"cria uma imagem)\b")
_RE_BUSCAR_VERBO = re.compile(
    r"\b(busca|buscar|procura|procurar|acha|achar|pesquisa|pesquisar)\b")
_RE_WEB = re.compile(
    r"\b(na internet|no google|da internet|pela internet|na web|"
    r"no bing|no duckduckgo)\b")
_RE_EDITAR_VERBO = re.compile(
    r"\b(edita|editar|coloca|bota|troca|muda|melhora|melhore|tira|"
    r"remove|adiciona|poe|deixa|faz|cria|transforma)\b")
_RE_FOTO_REF = re.compile(
    r"\b(foto|fotos|imagem|imagens|ela|essa|nela|nessa|dessa|"
    r"praia|lado|fundo)\b")
_RE_FOTO_REF_COM_FOTO = re.compile(
    r"\b(foto|fotos|imagem|imagens|ela|essa|nela|nessa|dessa|"
    r"praia|lado|fundo|jeito|assim)\b")
_RE_MOSTRA = re.compile(r"\b(mostra|mostrar|me mostra|exibe|exibir)\b")
_RE_QUERO_VER = re.compile(r"\bquero ver\b")
_RE_REAL = re.compile(r"\b(foto real|imagem real|de verdade)\b")
_RE_BANANA = re.compile(r"\b(nano banana|no banana|banana)\b")
_RE_DESSE_JEITO = re.compile(r"\b(desse jeito|assim)\b")


def _eh_pergunta(norm):
    if not norm:
        return True
    for inicio in _PERGUNTAS_INICIO:
        if norm == inicio or norm.startswith(inicio + " "):
            return True
    return False


def extrair_consulta_busca(texto):
    """Consulta de busca na web a partir do pedido em linguagem livre.

    Tira a moldura ("busca uma imagem na internet de", "me mostra uma
    foto real de", "quero ver como e") e devolve o que buscar. Se nao
    sobrar nada, devolve o texto normalizado sem os marcadores de web.
    Nunca levanta."""
    norm = normalizar(texto)
    if not norm:
        return ""
    resto = norm
    # As remocoes se repetem ate estabilizar: a ordem das partes varia
    # ("procura na internet uma foto do X" vs "busca uma imagem na
    # internet de X") e uma so passada deixaria resto ("foto do X").
    for _ in range(4):
        antes = resto
        # Marcadores de web PRIMEIRO: se o ^(de|...|na) rodar antes,
        # ele come o "na" de "na internet" e sobra "internet" solta.
        resto = re.sub(r"\b(na internet|no google|da internet|pela internet|"
                       r"na web|no bing|no duckduckgo)\b", "", resto)
        resto = re.sub(r"\b(real|de verdade)\b", "", resto)
        for padrao in (
                r"^(busca|buscar|procura|procurar|acha|achar|pesquisa|pesquisar)\s+",
                r"^(me mostra|mostra|mostrar|exibe|exibir)\s+",
                r"^quero ver\s+",
                r"^traz\s+",
                r"^(uma?|a|o)\s+(imagem|foto|desenho|figura|ilustracao)\s+",
                r"^(imagem|foto|desenho|figura|ilustracao)\s+",
                r"^como e\s+",
                r"^(de|do|da|dos|das|em|no|na|um|uma)\s+",
        ):
            resto = re.sub(padrao, "", resto)
        resto = re.sub(r"\s+", " ", resto).strip(" .,")
        if resto == antes:
            break
    if len(resto) < 2:
        resto = re.sub(r"\b(na internet|no google|da internet|pela internet|"
                       r"na web)\b", "", norm)
        resto = re.sub(r"\s+", " ", resto).strip(" .,")
    return resto


def extrair_prompt_gerar(texto):
    """Prompt de geracao a partir do pedido em linguagem livre.

    Tira a moldura ("gera uma imagem de", "faz no banana", "quero
    assim:") e devolve a descricao. Se nao sobrar nada, devolve o
    texto normalizado. Nunca levanta."""
    norm = normalizar(texto)
    if not norm:
        return ""
    resto = norm
    resto = re.sub(r"\b(nano banana|no banana|banana)\b", "", resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .,")
    # Aplica os padroes em sequencia (cada um tira uma camada da
    # moldura): "faz desse jeito: X" precisa tirar "faz" E "desse
    # jeito". O \b depois dos grupos opcionais impede o grupo de
    # comer o prefixo da palavra seguinte ("de" de "desse",
    # "a" de "assim").
    for padrao in (
            r"^usa\s+(o\s+)?(pra|para)\s+(fazer|criar|gerar)\s+",
            r"^(pra|para)\s+(fazer|criar|gerar)\s+",
            r"^(gera|gerar|cria|criar|desenha|desenhar|inventa|inventar|"
            r"imagina|imaginar)\s+(uma?|a|o)?\b\s*"
            r"(imagem|foto|desenho|ilustracao|figura)?\b\s*(de|do|da|com)?\b\s*",
            r"^faz\s+(uma?|a)?\b\s*(imagem|foto|desenho)?\b\s*(de|do|da|com)?\b\s*",
            r"^quero\s+(assim|desse jeito)\s*:?\s*",
            r"^(faz|cria|gera)\s+(assim|desse jeito)\s*:?\s*",
            r"^(assim|desse jeito)\s*:?\s*",
            r"^quero\s+(uma?|a)?\b\s*(imagem|foto|desenho)?\b\s*(de|do|da|com)?\b\s*",
    ):
        resto = re.sub(padrao, "", resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .,?")
    # Artigo solto no comeco ("um castelo" -> "castelo").
    resto = re.sub(r"^(um|uma|o|a)\s+", "", resto)
    return resto or norm


def classificar_pedido_imagem(texto, tem_foto=False):
    """Classifica um pedido de imagem em linguagem livre.

    Devolve {"acao", "prompt", "confianca", "motivo"} ou None quando nao
    e pedido de imagem. ``tem_foto``: True quando ha foto pendente /
    anexada no chat — ai "deixa desse jeito" / "faz assim" viram edicao
    (a foto e o contexto; sem foto, sao fragmentos sem alvo e voltam
    None). A pergunta (N1) nunca vira acao. Nunca levanta.

    Ordem (o primeiro que casa decide):
      1. video;  2. buscar_web (busca explicita vence a geracao);
      3. editar;  4. gerar.
    """
    try:
        norm = normalizar(texto)
    except Exception:
        return None
    if not norm or _eh_pergunta(norm):
        return None
    if _RE_VIDEO.search(norm):
        return {"acao": "video", "prompt": norm, "confianca": "alta",
                "motivo": "palavra de video"}
    # -- 1b. sem assunto (caso vivo 22:12: "Nao quero link, quero a
    # imagem, Zeus."): pedido de imagem sem descricao do que e a
    # imagem. Nao e gerar nem buscar — e uma pergunta que o bot deve
    # fazer NA HORA ("qual imagem?"), em vez de escalar para a ponte
    # um job sem assunto (a ponte nao tem o contexto do turno anterior
    # e devolveria a mesma pergunta minutos depois). --
    _sem_zeus = re.sub(r",?\s*zeus\s*[.!?]?\s*$", "", norm)
    _sem_zeus = re.sub(r"\s*por favor\s*[.!?]?\s*$", "", _sem_zeus)
    if re.match(
            r"^(nao quero link,?\s*)?"
            r"(quero|manda|mostra|me manda|me mostra|cade|quero ver)"
            r"\s+(a imagem|a foto|essa imagem|essa foto)\s*[.!?]?$",
            _sem_zeus):
        return {"acao": "sem_assunto", "prompt": "", "confianca": "alta",
                "motivo": "pedido de imagem sem assunto"}
    if re.match(r"^(a imagem|a foto)\s*[.!?]?$", _sem_zeus):
        return {"acao": "sem_assunto", "prompt": "", "confianca": "alta",
                "motivo": "pedido de imagem sem assunto"}
    tem_subst_imagem = bool(_RE_IMAGEM_SUBST.search(norm))
    tem_web = bool(_RE_WEB.search(norm))
    tem_buscar = bool(_RE_BUSCAR_VERBO.search(norm))
    tem_gerar = bool(_RE_GERAR_VERBO.search(norm))
    tem_mostra = bool(_RE_MOSTRA.search(norm) or _RE_QUERO_VER.search(norm))
    tem_real = bool(_RE_REAL.search(norm))
    tem_banana = bool(_RE_BANANA.search(norm))
    # -- 2. buscar na internet (explicita vence a geracao) --
    if tem_subst_imagem and (tem_web or tem_real):
        return {"acao": "buscar_web",
                "prompt": extrair_consulta_busca(texto),
                "confianca": "alta",
                "motivo": "busca na internet / foto real"}
    if tem_subst_imagem and tem_buscar and not tem_gerar:
        return {"acao": "buscar_web",
                "prompt": extrair_consulta_busca(texto),
                "confianca": "alta",
                "motivo": "verbo de busca + imagem"}
    if tem_subst_imagem and tem_mostra and not tem_gerar:
        return {"acao": "buscar_web",
                "prompt": extrair_consulta_busca(texto),
                "confianca": "media",
                "motivo": "mostrar/quero ver + imagem"}
    if _RE_QUERO_VER.search(norm) and re.search(r"\bcomo e\b", norm):
        return {"acao": "buscar_web",
                "prompt": extrair_consulta_busca(texto),
                "confianca": "media",
                "motivo": "quero ver como e (aparencia real)"}
    # -- 3. editar (so com referencia a foto; com foto pendente, o
    # fragmento "desse jeito"/"assim" tambem vale) --
    _ref = _RE_FOTO_REF_COM_FOTO if tem_foto else _RE_FOTO_REF
    if _RE_EDITAR_VERBO.search(norm) and _ref.search(norm):
        return {"acao": "editar", "prompt": norm, "confianca": "alta",
                "motivo": "verbo de edicao + referencia a foto"}
    if tem_foto and _RE_DESSE_JEITO.search(norm):
        return {"acao": "editar", "prompt": norm, "confianca": "media",
                "motivo": "foto pendente + 'desse jeito'/'assim'"}
    # -- 4. gerar --
    if tem_banana:
        prompt = extrair_prompt_gerar(texto)
        if not prompt or prompt in ("banana", "no banana", "nano banana"):
            return None
        return {"acao": "gerar", "prompt": prompt,
                "confianca": "alta", "motivo": "pedido no banana"}
    if tem_gerar and tem_subst_imagem:
        return {"acao": "gerar",
                "prompt": extrair_prompt_gerar(texto),
                "confianca": "alta",
                "motivo": "verbo de geracao + imagem"}
    _m_jeito = re.search(
        r"(faz|cria|gera|quero)\s+(desse jeito|assim)\s*:?\s*(.+)$", norm)
    if _m_jeito and _m_jeito.group(3).strip():
        return {"acao": "gerar", "prompt": _m_jeito.group(3).strip(),
                "confianca": "media",
                "motivo": "'desse jeito'/'assim' + descricao"}
    _m_imagem_de = re.search(
        r"\b(imagem|foto|desenho|ilustracao|figura)\s+de\s+(.+)$", norm)
    if _m_imagem_de and _m_imagem_de.group(2).strip():
        return {"acao": "gerar",
                "prompt": _m_imagem_de.group(2).strip(),
                "confianca": "alta", "motivo": "'imagem de ...'"}
    return None


# ---------------------------------------------------------------------------
# Busca de imagem na internet (texto -> URLs de imagem)
# ---------------------------------------------------------------------------
# Openverse (api.openverse.org): imagens Creative Commons, sem chave, sem
# custo. Wikimedia Commons: fallback, sem chave. As duas devolvem URLs
# diretas; o download + validacao (magic bytes) fica em
# baixar_imagem_valida — a busca sozinha nunca devolve bytes.
_OPENVERSE_URL = ("https://api.openverse.org/v1/images/?q=%s&page_size=%d")
_WIKIMEDIA_URL = (
    "https://commons.wikimedia.org/w/api.php?action=query&format=json"
    "&generator=search&gsrsearch=%s&gsrnamespace=6&gsrlimit=%d"
    "&prop=imageinfo&iiprop=url%%7Csize%%7Cmime&iiurlwidth=1024")

_UA = {"User-Agent": "Zeus/3.0 (imagem-natural; +https://github.com/Danilo0071/zeus_pwa)"}


def _http_get_padrao(url, timeout=20):
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return {"status": getattr(resp, "status", 200),
                "corpo": resp.read()}


def _parse_openverse(corpo, limite):
    try:
        dados = json.loads(corpo.decode("utf-8", "replace"))
    except Exception:
        return []
    achados = []
    for item in (dados.get("results") or [])[:limite]:
        url = (item.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        achados.append({
            "url": url,
            "titulo": (item.get("title") or "").strip()[:120],
            "fonte": (item.get("foreign_landing_url") or "").strip()[:200],
            "licenca": (item.get("license") or "").strip(),
        })
    return achados


def _parse_wikimedia(corpo, limite):
    try:
        dados = json.loads(corpo.decode("utf-8", "replace"))
    except Exception:
        return []
    achados = []
    paginas = ((dados.get("query") or {}).get("pages") or {})
    for pagina in list(paginas.values())[:limite]:
        info = ((pagina.get("imageinfo") or [{}])[0] or {})
        url = (info.get("thumburl") or info.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        if not str(info.get("mime") or "").startswith("image/"):
            continue
        achados.append({
            "url": url,
            "titulo": (pagina.get("title") or "").strip()[:120],
            "fonte": "https://commons.wikimedia.org",
            "licenca": "",
        })
    return achados


def buscar_imagem_web(consulta, http_get=None, limite=5):
    """Busca imagens reais na internet pela consulta em texto.

    Openverse primeiro; sem resultado ou com erro, Wikimedia Commons.
    Devolve {"ok", "imagens": [{url, titulo, fonte, licenca}], "fonte",
    "erro"}. ``http_get`` injetavel: callable(url, timeout) ->
    {"status", "corpo"} (ou objeto com .status/.read()); sem ele, usa
    urllib com timeout 20 s. Nunca levanta."""
    consulta = (consulta or "").strip()
    if not consulta:
        return {"ok": False, "imagens": [], "fonte": "",
                "erro": "consulta vazia"}
    get = http_get or _http_get_padrao
    limite = max(1, min(int(limite or 5), 10))
    erros = []
    for nome, url, parse in (
            ("openverse",
             _OPENVERSE_URL % (urllib.parse.quote(consulta), limite),
             _parse_openverse),
            ("wikimedia",
             _WIKIMEDIA_URL % (urllib.parse.quote(consulta), limite),
             _parse_wikimedia)):
        try:
            resp = get(url, timeout=20)
            if isinstance(resp, dict):
                status, corpo = resp.get("status", 200), resp.get("corpo", b"")
            else:
                status, corpo = getattr(resp, "status", 200), resp.read()
            if status != 200:
                erros.append("%s: HTTP %s" % (nome, status))
                continue
            achados = parse(corpo, limite)
            if achados:
                return {"ok": True, "imagens": achados, "fonte": nome,
                        "erro": ""}
            erros.append("%s: sem resultados" % nome)
        except Exception as exc:
            erros.append("%s: %s" % (nome, str(exc)[:100]))
    return {"ok": False, "imagens": [], "fonte": "",
            "erro": " | ".join(erros)[:200] or "busca sem resultado"}


# ---------------------------------------------------------------------------
# Download + validacao (magic bytes)
# ---------------------------------------------------------------------------
_MIME_POR_MAGIC = (
    (b"\x89PNG", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"RIFF", "image/webp"),  # + "WEBP" no offset 8, conferido abaixo
)
_LIMITE_BYTES_IMAGEM = 10 * 1024 * 1024


def _mime_por_magic(dados):
    if not dados:
        return None
    for magic, mime in _MIME_POR_MAGIC:
        if dados.startswith(magic):
            if mime == "image/webp":
                if len(dados) >= 12 and dados[8:12] == b"WEBP":
                    return mime
                return None
            return mime
    return None


def baixar_imagem_valida(urls, baixar=None, limite_bytes=_LIMITE_BYTES_IMAGEM):
    """Baixa a primeira URL valida da lista.

    Valida magic bytes (PNG/JPEG/WebP) e tamanho (<= 10 MB). Devolve
    (bytes, mime, url) ou (None, None, erro-curto). ``baixar`` injetavel:
    callable(url, timeout) -> bytes. Nunca levanta."""
    urls = [u for u in (urls or []) if isinstance(u, str) and u.startswith("http")]
    if not urls:
        return None, None, "sem URLs de imagem"
    erros = []
    for url in urls:
        try:
            if baixar is not None:
                dados = baixar(url, timeout=30)
            else:
                req = urllib.request.Request(url, headers=_UA)
                with urllib.request.urlopen(req, timeout=30) as resp:
                    dados = resp.read()
            if not dados:
                erros.append("vazia")
                continue
            if len(dados) > limite_bytes:
                erros.append("grande demais (>10 MB)")
                continue
            mime = _mime_por_magic(dados)
            if not mime:
                erros.append("nao e imagem valida")
                continue
            return dados, mime, url
        except Exception as exc:
            erros.append(str(exc)[:80])
    return None, None, " | ".join(erros)[:200] or "nenhuma URL trouxe imagem"


# ---------------------------------------------------------------------------
# Entendimento plaino dos erros
# ---------------------------------------------------------------------------
# A causa e classificada pelo texto cru do erro (nunca inventada: o que
# nao casa com nenhum padrao vira "desconhecido" e diz isso). A mensagem
# para o Danilo e sempre: o que falhou + o motivo em linguagem plaina +
# o que tentar agora. O detalhe cru vai para o log, nunca para o chat.
_VERBO_POR_CONTEXTO = {
    "gerar": "gerar a imagem",
    "editar": "editar a foto",
    "buscar_web": "buscar a imagem na internet",
    "video": "gerar o vídeo",
    "ponte": "pedir ajuda pra Muse",
    "comando": "executar isso",
    "chat": "responder a sua pergunta",
}


def _classificar_causa(erro_txt):
    t = (erro_txt or "").lower()
    if any(p in t for p in ("429", "quota", "limite", "rate limit",
                            "too many requests", "resource_exhausted",
                            "limite_diario", "exceed")):
        return "limite"
    if any(p in t for p in ("sem chave", "sem api", "sem openrouter",
                            "sem huggingface", "sem gemini", "unauthorized",
                            "401", "api key", "api_key", "invalid key")):
        return "sem_chave"
    if any(p in t for p in ("sem foto", "no photo", "sem anexo")):
        return "sem_foto"
    if any(p in t for p in ("timeout", "timed out", "demorou", "deadline",
                            "tempo esgotado")):
        return "tempo"
    if any(p in t for p in ("connection", "rede", "unreachable", "dns",
                            "502", "503", "504", "ssl", "network",
                            "failed to establish", "name or service")):
        return "rede"
    if any(p in t for p in ("nao devolveu imagem", "sem imagem",
                            "no image", "empty", "sem midia",
                            "sem resultado", "sem resultados",
                            "nenhum resultado", "retornou imagem",
                            "nenhum provedor retornou", "nao trouxe",
                            "trouxe nada", "veio vazio", "veio vazia")):
        return "vazio"
    if any(p in t for p in ("403", "forbidden", "acesso negado")):
        return "acesso"
    return "desconhecido"


_CAUSA_PLAINA = {
    "limite": "o limite grátis do provedor estourou",
    "sem_chave": "falta a chave desse provedor aqui no robô",
    "sem_foto": "não tem foto pra editar",
    "tempo": "o provedor demorou demais e não respondeu",
    "rede": "a conexão com o provedor falhou na hora",
    "vazio": "o provedor respondeu mas não trouxe nenhuma imagem",
    "acesso": "o provedor recusou o acesso",
    "desconhecido": "deu um erro que eu não reconheci",
}

_PROXIMA_POR_CAUSA = {
    "limite": "Tenta de novo amanhã.",
    "sem_chave": "Pede pra Muse conferir a chave desse provedor.",
    "sem_foto": "Envia a foto com a legenda do que fazer com ela.",
    "tempo": "Tenta de novo com um pedido mais curto.",
    "rede": "Tenta de novo em instantes.",
    "vazio": "Tenta reformular o pedido com outras palavras.",
    "acesso": "Pede pra Muse conferir o acesso desse provedor.",
    "desconhecido": "Tenta de novo; se continuar, me diz que eu tento "
                     "de outro jeito.",
}

_PROXIMA_POR_CONTEXTO = {
    "gerar": "Se quiser, me pede pra buscar a imagem na internet.",
    "editar": "Se preferir, me manda a foto de novo com o pedido.",
    "buscar_web": "Se quiser, me pede pra gerar a imagem.",
    "video": "Se quiser, me pede uma imagem no lugar.",
    "ponte": "Tenta de novo em instantes.",
    "comando": "Tenta de novo.",
    "chat": "Tenta de novo em instantes.",
}


def explicar_erro(erro, contexto="gerar"):
    """Explica um erro em linguagem plaina.

    Devolve {"mensagem", "detalhe", "proxima_acao", "codigo"}.
    ``mensagem`` vai para o Danilo; ``detalhe`` (o erro cru, ate 200
    chars) vai para o log. Nunca levanta; nunca inventa a causa."""
    try:
        bruto = str(erro or "").strip()
    except Exception:
        bruto = ""
    codigo = _classificar_causa(bruto)
    verbo = _VERBO_POR_CONTEXTO.get(contexto, "fazer isso")
    causa = _CAUSA_PLAINA.get(codigo, _CAUSA_PLAINA["desconhecido"])
    if codigo in ("limite", "sem_chave"):
        # O limite / a falta de chave e quase sempre do Gemini gratuito
        # (primeiro da cascata); nomear o provedor so quando o erro diz
        # qual e.
        _t = bruto.lower()
        if "gemini" in _t or "google" in _t:
            causa = ("o limite diário grátis do Gemini estourou"
                     if codigo == "limite"
                     else "falta a chave do Gemini aqui no robô")
        elif "hugging" in _t:
            causa = ("o limite do Hugging Face estourou"
                     if codigo == "limite"
                     else "falta a chave do Hugging Face aqui no robô")
    if contexto == "ponte":
        # A falha aqui e da escalada (GitHub), nao do provedor de
        # midia: a proxima acao e so tentar de novo.
        mensagem = ("⚠️ Não consegui fazer isso sozinho nem pedir ajuda "
                    "pra Muse — %s. Tenta de novo em instantes."
                    % causa)
        return {"mensagem": mensagem,
                "detalhe": bruto[:200],
                "proxima_acao": "Tenta de novo em instantes.",
                "codigo": codigo}
    proxima = _PROXIMA_POR_CAUSA.get(codigo) or ""
    if codigo == "tempo" and contexto in ("buscar_web", "chat"):
        # Numa busca ou numa resposta, "pedido mais curto" nao ajuda
        # (o pedido era uma pergunta de preco, por exemplo): a acao e
        # so tentar de novo.
        proxima = "Tenta de novo em instantes."
    if codigo == "limite" and contexto == "gerar":
        # So na geracao a busca na internet e alternativa real (nao usa
        # o limite do Gemini); na edicao, a foto e o assunto — nao ha
        # alternativa, so esperar.
        proxima = ("Tenta de novo amanhã — ou me pede pra buscar a imagem "
                   "na internet, que não usa esse limite.")
    if codigo == "sem_foto":
        mensagem = ("❌ %s. %s" % (causa[:1].upper() + causa[1:], proxima))
    else:
        mensagem = ("❌ Não consegui %s — %s. %s"
                    % (verbo, causa, proxima))
        if codigo == "desconhecido":
            # Sem causa conhecida, a oferta de trocar o caminho e o
            # unico proximo passo util.
            extra = _PROXIMA_POR_CONTEXTO.get(contexto, "")
            if extra and extra not in mensagem:
                mensagem = mensagem.rstrip(".") + ". " + extra
    return {"mensagem": mensagem,
            "detalhe": bruto[:200],
            "proxima_acao": proxima,
            "codigo": codigo}


def mensagem_falha_midia(erro, contexto="gerar"):
    """Atalho: so a mensagem plaina para o Danilo. Nunca levanta."""
    try:
        return explicar_erro(erro, contexto).get("mensagem") or (
            "❌ Não consegui — tenta de novo?")
    except Exception:
        return "❌ Não consegui — tenta de novo?"
