"""Rotina diaria mais forte: lembretes, noticias no briefing, resumo da noite
e pesquisa profunda.

Modulo stdlib (sem dependencias do repo): o bot (bot_telegram_loop.py)
importa de forma tolerante e injeta B2 / HTTP / LLM. Nada aqui toca em rede,
B2 ou LLM diretamente quando os adaptadores sao injetados — o autoteste usa
mocks (B2 em memoria, HTTP e LLM falsos).

Contrato B2 (b2_get / b2_existe / b2_put):
  b2_get(chave) -> bytes|str|dict|None (None = ausente OU ilegivel)
  b2_existe(chave) -> bool (True = o arquivo existe no B2)
  b2_put(chave, dados_bytes) -> bool
Regra de seguranca dos lembretes: B2 ilegivel NUNCA vira "ausente".
carregar_lembretes() distingue os dois casos com b2_existe: arquivo existe
mas nao leu / JSON corrompido -> erro=True (quem chama tenta de novo e nao
marca nada como disparado nem sobrescreve a lista).

Pesquisa profunda — formato da resposta (refinamento do Danilo, 07/12/2026
14:30): CURTA, poucas linhas, direto ao ponto, em primeira pessoa com o
jeito do Zeus (nada de relatorio seco e longo), fontes citadas no fim.
validar_resposta_profunda() prova isso: resposta longa / relatorio nao
passa; o modulo sempre re-formata ou cai no fallback curto.
"""

import html
import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

LEMBRETES_CHAVE = "memoria/lembretes.json"

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo. O bot usa
# ZoneInfo("America/Sao_Paulo"); o resultado e o mesmo offset.
BRASILIA = timezone(timedelta(hours=-3))

# Disparo "atrasado": venceu ha mais de 5 minutos (offline / reinicio).
ATRASADO_APOS_SEG = 300


# ---------------------------------------------------------------------------
# Utilidades de tempo / texto
# ---------------------------------------------------------------------------

def _para_dt(agora):
    """Aceita datetime, epoch ou None -> datetime ciente (Brasilia)."""
    if agora is None:
        return datetime.now(BRASILIA)
    if isinstance(agora, datetime):
        return agora if agora.tzinfo is not None else agora.replace(tzinfo=BRASILIA)
    if isinstance(agora, (int, float)):
        return datetime.fromtimestamp(agora, tz=BRASILIA)
    raise TypeError("agora deve ser datetime, epoch ou None")


def _para_ts(agora):
    return int(_para_dt(agora).timestamp())


def _fmt_hora(dt):
    return _para_dt(dt).strftime("%H:%M")


def _fmt_data(dt):
    return _para_dt(dt).strftime("%d/%m/%Y")


def _normalizar_txt(texto):
    """Minusculas, sem acentos, espacos colapsados (so para comparacao)."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texto).strip()


def _cortar_frase(texto, max_chars):
    """Corta no ultimo fim de frase antes do limite (ou corta seco)."""
    texto = (texto or "").strip()
    if len(texto) <= max_chars:
        return texto
    janela = texto[:max_chars]
    for marca in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
        pos = janela.rfind(marca)
        if pos > max_chars // 2:
            return janela[:pos + 1].strip()
    return janela.rsplit(" ", 1)[0].strip() + "…"


def _limpar_html(texto):
    texto = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", texto or "")
    texto = re.sub(r"(?s)<[^>]+>", " ", texto)
    texto = html.unescape(texto)
    return re.sub(r"\s+", " ", texto).strip()


def _dominio(url):
    try:
        host = urllib.parse.urlparse(url or "").netloc.lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


# ---------------------------------------------------------------------------
# 1. Lembretes por comando natural (pt-BR)
# ---------------------------------------------------------------------------

_VERBOS_LEMBRETE = r"(?:me\s+)?(?:lembra|lembre|avisa|avise|recorda|recorde)"
_RE_TRIGGER_LEMBRETE = re.compile(
    r"(?:^|[.!?,;]\s*)(?:zeus\s*[:,]?\s*)?" + _VERBOS_LEMBRETE + r"\b", re.I)
_RE_RELATIVO = re.compile(
    r"\b(?:daqui(?:\s+a)?|em)\s+(\d+)\s*(minutos?|mins?|min|horas?|hrs?|h)\b", re.I)
_RE_AMANHA = re.compile(r"\bamanh[ãa]\b", re.I)
_RE_HOJE = re.compile(r"\bhoje\b", re.I)
_RE_HORA = re.compile(r"\b[aà]s\s+(\d{1,2})(?::(\d{2})|[hH](\d{2})?)?\b")
_RE_CONTEUDO_NAO_LEMBRETE = ("disso", "disto", "isso", "isto", "dessa", "desta")


def extrair_lembrete(texto, agora=None):
    """Extrai (quando, o que) de um pedido de lembrete em pt-BR.

    Devolve None quando nao e um pedido de lembrete (ex.: "lembra que..."
    e guardar perfil; "voce lembra de mim?" e pergunta). Quando e pedido
    mas falta o horario, devolve o dict com quando_ts=None (o bot pergunta
    "quando?"). Horario passado hoje sem "hoje" explicito -> amanha.
    """
    if texto is None or not str(texto).strip():
        return None
    texto = str(texto)
    m_trig = _RE_TRIGGER_LEMBRETE.search(texto)
    if not m_trig:
        return None
    resto = texto[m_trig.end():]
    resto_limpo = resto.strip()
    if re.match(r"(?i)que\b", resto_limpo):
        return None  # "lembra que..." = guardar perfil, nao lembrete
    if _normalizar_txt(resto_limpo) in _RE_CONTEUDO_NAO_LEMBRETE:
        return None  # "lembra disso" = memorizar, nao lembrete
    agora_dt = _para_dt(agora)
    quando_ts = None
    quando_txt = None
    reagendado = False

    m_rel = _RE_RELATIVO.search(resto)
    if m_rel:
        qtd = int(m_rel.group(1))
        unidade = m_rel.group(2).lower()
        minutos = qtd * 60 if unidade.startswith(("hora", "hr")) or unidade == "h" else qtd
        quando = agora_dt + timedelta(minutes=minutos)
        quando_ts = int(quando.timestamp())
        unidade_txt = "hora" if minutos == 60 else ("horas" if minutos > 60 and minutos % 60 == 0
                                                    else "minutos")
        if minutos > 60 and minutos % 60:
            unidade_txt = "%dh%02d" % (minutos // 60, minutos % 60)
            quando_txt = "em %s (%s)" % (unidade_txt, _fmt_hora(quando))
        elif minutos == 60:
            quando_txt = "em 1 hora (%s)" % _fmt_hora(quando)
        elif minutos % 60 == 0:
            quando_txt = "em %d horas (%s)" % (minutos // 60, _fmt_hora(quando))
        else:
            quando_txt = "em %d minutos (%s)" % (minutos, _fmt_hora(quando))
    else:
        m_hora = _RE_HORA.search(resto)
        if m_hora:
            hh = int(m_hora.group(1))
            mm = int(m_hora.group(2) or m_hora.group(3) or 0)
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                eh_amanha = bool(_RE_AMANHA.search(resto))
                eh_hoje = bool(_RE_HOJE.search(resto))
                base = agora_dt.date()
                if eh_amanha:
                    base = base + timedelta(days=1)
                elif not eh_hoje:
                    alvo = datetime(base.year, base.month, base.day,
                                    hh, mm, tzinfo=BRASILIA)
                    if int(alvo.timestamp()) <= int(agora_dt.timestamp()):
                        base = base + timedelta(days=1)
                        reagendado = True
                quando = datetime(base.year, base.month, base.day,
                                  hh, mm, tzinfo=BRASILIA)
                quando_ts = int(quando.timestamp())
                dia_txt = "amanhã" if base > agora_dt.date() else "hoje"
                quando_txt = "%s às %s" % (dia_txt, _fmt_hora(quando))

    # "o que": tira o horario / dia do resto e o conector ("de", "pra"...).
    conteudo = resto
    conteudo = _RE_RELATIVO.sub(" ", conteudo, count=1)
    conteudo = _RE_HORA.sub(" ", conteudo, count=1)
    conteudo = _RE_AMANHA.sub(" ", conteudo, count=1)
    conteudo = _RE_HOJE.sub(" ", conteudo, count=1)
    conteudo = re.sub(r"^[\s,;:\-]+", "", conteudo)
    conteudo = re.sub(r"(?i)^(de|que|para|pra|em)\s+", "", conteudo)
    conteudo = re.sub(r"\s+", " ", conteudo).strip(" .!?,;:")
    return {"quando_ts": quando_ts, "quando_txt": quando_txt,
            "conteudo": conteudo, "reagendado": reagendado}


def novo_lembrete_id(agora_dt):
    agora_dt = _para_dt(agora_dt)
    return "LEM-%s-%04d" % (agora_dt.strftime("%Y%m%d-%H%M%S"),
                            random.randint(0, 9999))


def carregar_lembretes(b2_get, b2_existe):
    """(lista, erro). erro=True = B2 ilegivel (existe mas nao leu, ou JSON
    corrompido): quem chama NAO sobrescreve e tenta de novo depois."""
    try:
        bruto = b2_get(LEMBRETES_CHAVE)
        falhou = False
    except Exception:
        return [], True
    if bruto is None:
        try:
            existe = bool(b2_existe(LEMBRETES_CHAVE))
        except Exception:
            return [], True  # nem listar conseguiu: trata como erro
        if existe:
            return [], True
        return [], False
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return [], True
    if isinstance(dados, dict) and isinstance(dados.get("lembretes"), list):
        lista = [d for d in dados["lembretes"] if isinstance(d, dict)]
    elif isinstance(dados, list):
        lista = [d for d in dados if isinstance(d, dict)]
    else:
        return [], True
    return lista, False


def salvar_lembretes(b2_put, lembretes):
    """True so quando o B2 confirmou a escrita."""
    try:
        dados = json.dumps({"lembretes": list(lembretes or [])},
                           ensure_ascii=False).encode("utf-8")
        return bool(b2_put(LEMBRETES_CHAVE, dados))
    except Exception:
        return False


def criar_lembrete(b2_get, b2_existe, b2_put, texto, agora=None):
    """(status, mensagem, lembrete|None). status: ok | sem_hora |
    sem_texto | sem_trigger | erro. Nunca promete sem escrita confirmada."""
    agora_dt = _para_dt(agora)
    ext = extrair_lembrete(texto, agora_dt)
    if ext is None:
        return ("sem_trigger", "Não entendi como lembrete. Ex.: "
                "\"me lembra às 15h de ligar pra fulano\".", None)
    if not ext["conteudo"]:
        return ("sem_texto", "Anotei o horário, mas lembrar de quê? "
                "Ex.: \"me lembra às 15h de ligar pra fulano\".", None)
    if ext["quando_ts"] is None:
        return ("sem_hora", "Anotei \"%s\" — quando devo te lembrar? "
                "Ex.: \"às 15h\", \"em 20 minutos\" ou \"amanhã às 9h\"."
                % ext["conteudo"], None)
    lembretes, erro = carregar_lembretes(b2_get, b2_existe)
    if erro:
        return ("erro", "Não consegui ler seus lembretes no B2 agora — "
                "não anotei nada para não perder o que já existe. "
                "Tenta de novo em um minuto.", None)
    novo = {"id": novo_lembrete_id(agora_dt), "texto": ext["conteudo"],
            "quando_ts": ext["quando_ts"], "quando_txt": ext["quando_txt"],
            "criado_ts": int(agora_dt.timestamp()), "status": "ativo",
            "disparado_ts": None, "atrasado": False}
    lembretes.append(novo)
    if not salvar_lembretes(b2_put, lembretes):
        return ("erro", "Não consegui salvar o lembrete no B2 agora. "
                "Tenta de novo em um minuto.", None)
    msg = "✅ Anotei: te lembro de %s %s." % (novo["texto"], novo["quando_txt"])
    if ext["reagendado"]:
        msg += " (esse horário já passou hoje, marquei para amanhã)"
    return ("ok", msg, novo)


def _quando_txt_curto(lembrete, agora_dt):
    quando_txt = (lembrete or {}).get("quando_txt") or ""
    if quando_txt:
        return quando_txt
    ts = (lembrete or {}).get("quando_ts")
    if not ts:
        return "sem horário"
    dt = datetime.fromtimestamp(ts, tz=BRASILIA)
    if dt.date() == agora_dt.date():
        return "hoje às %s" % _fmt_hora(dt)
    if dt.date() == agora_dt.date() + timedelta(days=1):
        return "amanhã às %s" % _fmt_hora(dt)
    return "%s às %s" % (_fmt_data(dt), _fmt_hora(dt))


def listar_lembretes_texto(lembretes, agora=None):
    agora_dt = _para_dt(agora)
    ativos = sorted((l for l in (lembretes or [])
                     if isinstance(l, dict) and l.get("status") == "ativo"),
                    key=lambda l: l.get("quando_ts") or 0)
    if not ativos:
        return ("⏰ Você não tem lembretes ativos.\n\n"
                "Para criar: \"me lembra às 15h de ligar pra fulano\".")
    linhas = ["⏰ Seus lembretes ativos (%d):" % len(ativos)]
    for lembrete in ativos:
        linhas.append("• %s — %s" % (lembrete.get("texto") or "(sem texto)",
                                     _quando_txt_curto(lembrete, agora_dt)))
    linhas.append("")
    linhas.append("Para cancelar: \"cancela o lembrete das 15h\".")
    return "\n".join(linhas)


def cancelar_lembrete(b2_get, b2_existe, b2_put, alvo, agora=None):
    """(status, mensagem). status: ok | nao_encontrado | ambiguo | erro.
    Casa por horario (\"15h\", \"15:30\") ou por trecho do texto."""
    agora_dt = _para_dt(agora)
    alvo_n = _normalizar_txt(alvo or "")
    if not alvo_n:
        return ("nao_encontrado", "Qual lembrete devo cancelar? Ex.: "
                "\"cancela o lembrete das 15h\".")
    lembretes, erro = carregar_lembretes(b2_get, b2_existe)
    if erro:
        return ("erro", "Não consegui ler seus lembretes no B2 agora. "
                "Tenta de novo em um minuto.")
    ativos = [l for l in lembretes
              if isinstance(l, dict) and l.get("status") == "ativo"]
    candidatos = []
    m_hora = re.search(r"(\d{1,2})(?::(\d{2})|[hH](\d{2})?)?\b", alvo_n)
    if m_hora:
        hh = int(m_hora.group(1))
        mm = int(m_hora.group(2) or m_hora.group(3) or 0)
        for lembrete in ativos:
            ts = lembrete.get("quando_ts")
            if not ts:
                continue
            dt = datetime.fromtimestamp(ts, tz=BRASILIA)
            if dt.hour == hh and dt.minute == mm:
                candidatos.append(lembrete)
    if not candidatos and alvo_n:
        for lembrete in ativos:
            if alvo_n in _normalizar_txt(lembrete.get("texto") or ""):
                candidatos.append(lembrete)
    if not candidatos:
        return ("nao_encontrado", "Não achei nenhum lembrete ativo com "
                "\"%s\".\n%s" % (alvo, listar_lembretes_texto(ativos, agora_dt)))
    if len(candidatos) > 1:
        linhas = ["Achei mais de um lembrete com \"%s\":" % alvo]
        for lembrete in candidatos:
            linhas.append("• %s — %s" % (lembrete.get("texto") or "(sem texto)",
                                         _quando_txt_curto(lembrete, agora_dt)))
        linhas.append("Diz qual: \"cancela o lembrete de <o quê>\".")
        return ("ambiguo", "\n".join(linhas))
    alvo_lembrete = candidatos[0]
    for lembrete in lembretes:
        if lembrete.get("id") == alvo_lembrete.get("id"):
            lembrete["status"] = "cancelado"
    if not salvar_lembretes(b2_put, lembretes):
        return ("erro", "Não consegui salvar o cancelamento no B2 agora. "
                "Tenta de novo em um minuto.")
    return ("ok", "✅ Cancelei o lembrete: %s (%s)."
            % (alvo_lembrete.get("texto") or "(sem texto)",
               _quando_txt_curto(alvo_lembrete, agora_dt)))


def vencidos(lembretes, agora=None):
    """Lembretes ativos cujo horario ja chegou, do mais antigo primeiro."""
    agora_ts = _para_ts(agora)
    devidos = [l for l in (lembretes or [])
               if isinstance(l, dict) and l.get("status") == "ativo"
               and isinstance(l.get("quando_ts"), (int, float))
               and l["quando_ts"] <= agora_ts]
    return sorted(devidos, key=lambda l: l["quando_ts"])


def marcar_disparados(lembretes, ids, agora=None):
    """Nova lista com os ids marcados como disparados. atrasado=True quando
    o disparo sai mais de 5 minutos depois do horario (offline/reinicio)."""
    agora_ts = _para_ts(agora)
    ids = set(ids or [])
    nova = []
    for lembrete in (lembretes or []):
        copia = dict(lembrete) if isinstance(lembrete, dict) else lembrete
        if isinstance(copia, dict) and copia.get("id") in ids:
            copia["status"] = "disparado"
            copia["disparado_ts"] = agora_ts
            quando = copia.get("quando_ts")
            copia["atrasado"] = bool(
                isinstance(quando, (int, float))
                and agora_ts - quando > ATRASADO_APOS_SEG)
        nova.append(copia)
    return nova


def formatar_disparo(lembrete):
    texto = "⏰ Lembrete: %s" % ((lembrete or {}).get("texto") or "(sem texto)")
    if (lembrete or {}).get("atrasado"):
        texto += " (atrasado — era para %s)" % (
            (lembrete or {}).get("quando_txt") or "o horário marcado")
    return texto


def resumo_lembretes_noite(lembretes, agora=None):
    """Linhas de lembretes para o resumo da noite."""
    agora_dt = _para_dt(agora)
    hoje = agora_dt.date()
    amanha = hoje + timedelta(days=1)
    cumpridos = [l for l in (lembretes or [])
                 if isinstance(l, dict) and l.get("status") == "disparado"
                 and l.get("disparado_ts")
                 and datetime.fromtimestamp(l["disparado_ts"],
                                            tz=BRASILIA).date() == hoje]
    ativos = [l for l in (lembretes or [])
              if isinstance(l, dict) and l.get("status") == "ativo"]
    de_amanha = [l for l in ativos
                 if l.get("quando_ts")
                 and datetime.fromtimestamp(l["quando_ts"],
                                            tz=BRASILIA).date() == amanha]
    if not cumpridos and not ativos:
        return ["⏰ Lembretes: nenhum registrado."]
    linhas = []
    if cumpridos:
        exemplos = ", ".join((l.get("texto") or "") for l in cumpridos[:3])
        linhas.append("⏰ Lembretes cumpridos hoje: %d (%s)"
                     % (len(cumpridos), exemplos))
    else:
        linhas.append("⏰ Lembretes cumpridos hoje: nenhum.")
    if ativos:
        proximos = sorted(ativos, key=lambda l: l.get("quando_ts") or 0)[:3]
        detalhes = "; ".join("%s (%s)" % (l.get("texto") or "",
                                          _quando_txt_curto(l, agora_dt))
                             for l in proximos)
        linhas.append("⏰ Lembretes pendentes: %d — %s" % (len(ativos), detalhes))
    else:
        linhas.append("⏰ Lembretes pendentes: nenhum.")
    if de_amanha:
        linhas.append("⏰ Amanhã: %d lembrete(s) — %s"
                     % (len(de_amanha),
                        ", ".join((l.get("texto") or "") for l in de_amanha[:3])))
    return linhas


# ---------------------------------------------------------------------------
# 2. Noticias no briefing da manha (DDG html — mesmo mecanismo do buscar_web)
# ---------------------------------------------------------------------------

NOTICIAS_CONSULTAS = (
    ("Brasil", "notícias Brasil hoje"),
    ("Cripto", "notícias criptomoedas bitcoin hoje"),
    ("Tecnologia", "notícias tecnologia hoje"),
)


def _http_get_padrao(url, timeout=6):
    """GET simples com User-Agent (stdlib). Levanta excecao se falhar."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def _desembrulhar_ddg(url):
    """Links do DDG html vem como /l/?uddg=<url codificada>."""
    url = html.unescape(url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    try:
        partes = urllib.parse.urlparse(url)
        if "uddg" in (urllib.parse.parse_qs(partes.query) or {}):
            alvo = urllib.parse.parse_qs(partes.query)["uddg"][0]
            return urllib.parse.unquote(alvo)
    except Exception:
        pass
    return url


def _extrair_links_ddg(pagina):
    """(titulo, url, trecho) dos resultados do html.duckduckgo.com."""
    itens = []
    for m in re.finditer(r'<a[^>]*class="result__a"[^>]*>', pagina or ""):
        tag = m.group(0)
        hm = re.search(r'href="([^"]+)"', tag)
        if not hm:
            continue
        fim = pagina.find("</a>", m.end())
        if fim < 0:
            continue
        titulo = _limpar_html(pagina[m.end():fim])
        url = _desembrulhar_ddg(hm.group(1))
        if titulo and url:
            itens.append((titulo, url))
    trechos = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>',
                         pagina or "", re.S)
    saida = []
    for i, (titulo, url) in enumerate(itens):
        trecho = _limpar_html(trechos[i]) if i < len(trechos) else ""
        saida.append((titulo, url, trecho))
    return saida


def buscar_noticias(consultas=None, http_get=None, por_consulta=3):
    """(noticias, erro). noticia = {tema, titulo, fonte, url, trecho}.
    erro=True so quando NADA veio (nenhum tema respondeu): o briefing
    sai sem noticias e diz isso honestamente, sem inventar manchete."""
    http_get = http_get or _http_get_padrao
    consultas = consultas if consultas is not None else NOTICIAS_CONSULTAS
    noticias = []
    vistos = set()
    for tema, consulta in consultas:
        try:
            url = ("https://html.duckduckgo.com/html/?q="
                   + urllib.parse.quote_plus(consulta))
            pagina = http_get(url, timeout=6)
        except Exception:
            continue
        try:
            itens = _extrair_links_ddg(pagina)[:por_consulta]
        except Exception:
            continue
        for titulo, link, trecho in itens:
            if link in vistos:
                continue
            vistos.add(link)
            noticias.append({"tema": tema, "titulo": titulo,
                             "fonte": _dominio(link), "url": link,
                             "trecho": trecho})
    return noticias, not noticias


def montar_secao_noticias(noticias, erro, llm_fn=None):
    """Linhas da secao de noticias do briefing. Com LLM: resumo curto com
    as fontes citadas. Sem LLM / LLM falhou: manchetes com fonte. Sem
    noticias: linha honesta — nunca inventa manchete."""
    if erro or not noticias:
        return ["📰 Notícias: não consegui buscar as notícias agora — "
                "o briefing segue sem elas."]
    linhas = ["📰 Notícias:"]
    if llm_fn is not None:
        try:
            titulos = "\n".join(
                "- [%s] %s (%s)" % (n.get("tema") or "", n.get("titulo") or "",
                                    n.get("fonte") or "")
                for n in noticias[:9])
            prompt = ("Resuma em no máximo 4 linhas as notícias abaixo, "
                      "uma frase curta por tema (Brasil, cripto, "
                      "tecnologia), em pt-BR, sem inventar nada além do "
                      "que está nos títulos:\n%s" % titulos)
            resumo = llm_fn(prompt, "resumo de notícias") or ""
        except Exception:
            resumo = ""
        resumo = (resumo or "").strip()
        if resumo:
            linhas.append(_cortar_frase(resumo, 600))
            fontes = sorted({n.get("fonte") for n in noticias if n.get("fonte")})
            if fontes:
                linhas.append("   Fontes: %s" % ", ".join(fontes))
            return linhas
    for tema in ("Brasil", "Cripto", "Tecnologia"):
        for noticia in [n for n in noticias if n.get("tema") == tema][:2]:
            linhas.append("• [%s] %s (%s)" % (tema, noticia.get("titulo") or "",
                                              noticia.get("fonte") or ""))
    return linhas


# ---------------------------------------------------------------------------
# 4. Pesquisa profunda — CURTA, em primeira pessoa, fontes no fim
# ---------------------------------------------------------------------------

_RE_PP_EXPLICITA = (
    re.compile(r"pesquisa\s+profunda\s+(?:sobre\s+|de\s+|a\s+respeito\s+de\s+)?(.+)$", re.I),
    re.compile(r"pesquisa\s+a\s+fundo\s+(?:sobre\s+|de\s+)?(.+)$", re.I),
    re.compile(r"pesquisa\s+(?:completa|detalhada|aprofundada)\s+(?:sobre\s+|de\s+)?(.+)$", re.I),
    re.compile(r"(?:investiga|investigue|investigar)\s+(?:sobre\s+|a\s+respeito\s+de\s+)?(.+)$", re.I),
    re.compile(r"faz\s+uma\s+pesquisa\b(?:\s+profunda)?\s*(?:sobre\s+|de\s+)?(.+)$", re.I),
)
_RE_PP_COMPLEXA_MARCADORES = (
    r"\bcompar",
    r"\bdiferenca",
    r"\bpros e contras",
    r"\bvantagens e desvantagens",
    r"\bo que mudou",
    r"\bquais (sao|seriam|foram) os\b",
    r"\bpor que\b.{0,80}\be\b.{0,80}\bo que\b",
)
_RE_PP_COMPLEXA_EXCLUIR = re.compile(
    r"\b(meu saldo|meus trades|minhas trades|quantos trades|"
    r"por que nao entrou|posicoes abertas|minhas posicoes)\b")


def _limpar_tema_pesquisa(tema):
    tema = re.sub(r"\s+", " ", str(tema or "")).strip(" .!?,;:")
    tema = re.sub(r"(?i)^(sobre|de|a respeito de)\s+", "", tema).strip()
    return tema


def eh_pesquisa_profunda(texto):
    """(True, tema) para pesquisa profunda. Gatilho explicito
    ("pesquisa profunda sobre X", "pesquisa a fundo", "investiga X") ou
    pergunta complexa (longa, pedindo comparacao / causas / "o que
    mudou"). Pergunta simples ("qual o preço do bitcoin?") -> (False, None).
    Perguntas sobre o estado do trader nunca disparam aqui."""
    if texto is None or not str(texto).strip():
        return False, None
    texto = str(texto).strip()
    for padrao in _RE_PP_EXPLICITA:
        m = padrao.search(texto)
        if m:
            tema = _limpar_tema_pesquisa(m.group(1))
            if len(tema) >= 3 and _normalizar_txt(tema) not in (
                    "isso", "isto", "esse assunto", "esse tema"):
                return True, tema
    n = _normalizar_txt(texto)
    if len(n) >= 80 and not _RE_PP_COMPLEXA_EXCLUIR.search(n):
        if re.match(r"\s*o que (e|sao|significa)\b", n):
            return False, None
        if any(re.search(p, n) for p in _RE_PP_COMPLEXA_MARCADORES):
            return True, texto
    return False, None


def buscar_fontes_ddg(tema, http_get=None, max_fontes=5):
    """Fontes da busca web DDG: [{titulo, fonte, url, trecho}]. [] se falhar."""
    http_get = http_get or _http_get_padrao
    try:
        url = ("https://html.duckduckgo.com/html/?q="
               + urllib.parse.quote_plus(tema))
        pagina = http_get(url, timeout=6)
        itens = _extrair_links_ddg(pagina)[:max_fontes]
    except Exception:
        return []
    return [{"titulo": t, "fonte": _dominio(u), "url": u, "trecho": s}
            for (t, u, s) in itens if t and u]


def _texto_de_html(pagina, max_chars=6000):
    texto = _limpar_html(pagina or "")
    if len(texto) > max_chars:
        texto = _cortar_frase(texto, max_chars)
    return texto


def abrir_fonte_texto(url, http_get=None, max_chars=6000):
    """Texto limpo de uma pagina. "" quando nao abre (nunca levanta)."""
    http_get = http_get or _http_get_padrao
    try:
        pagina = http_get(url, timeout=6)
    except Exception:
        return ""
    try:
        return _texto_de_html(pagina, max_chars)
    except Exception:
        return ""


def validar_resposta_profunda(texto, fontes):
    """(ok, motivos). A resposta profunda tem que ser CURTA, em primeira
    pessoa (jeito do Zeus) e com as fontes citadas no fim. Relatorio
    longo / seco NAO passa — o motivo diz por que."""
    motivos = []
    texto = str(texto or "")
    if not texto.strip():
        motivos.append("resposta vazia")
        return False, motivos
    linhas = [l for l in texto.splitlines() if l.strip()]
    if len(linhas) > 12:
        motivos.append("longa demais (%d linhas, máximo 12)" % len(linhas))
    if len(texto) > 1400:
        motivos.append("longa demais (%d caracteres, máximo 1400)" % len(texto))
    if not re.search(r"\b(eu|meu|minha|meus|minhas|achei|conferi|descobri)\b",
                     texto, re.I):
        motivos.append("sem primeira pessoa (tom do Zeus)")
    if "fontes" not in texto.lower():
        motivos.append("sem seção de fontes")
    else:
        citadas = 0
        for fonte in (fontes or []):
            dom = (fonte or {}).get("fonte") or ""
            url = (fonte or {}).get("url") or ""
            if (dom and dom in texto) or (url and url in texto):
                citadas += 1
        if not citadas:
            motivos.append("nenhuma fonte citada")
    if any(l.strip().startswith("#") for l in linhas):
        motivos.append("formato de relatório (títulos #)")
    if re.search(r"(?im)^\s*(introdução|introducao|conclusão|conclusao|"
                 r"resumo executivo)\s*[:\-]", texto):
        motivos.append("formato de relatório (seções)")
    return (not motivos), motivos


def formatar_resposta_profunda(tema, sintese, fontes):
    """Monta a resposta final: corpo curto em primeira pessoa + fontes no
    fim. Corta o corpo (6 linhas / 700 chars) e garante o "eu" do Zeus."""
    corpo = (sintese or "").strip()
    linhas = [l.strip() for l in corpo.splitlines()
               if l.strip() and not l.strip().startswith("#")][:6]
    texto = "\n".join(linhas)
    if len(texto) > 700:
        texto = _cortar_frase(texto, 700)
    if texto and not re.search(r"\b(eu|meu|minha|meus|minhas)\b", texto, re.I):
        texto = "Eu pesquisei %s e olha o que achei:\n%s" % (tema, texto)
    if not texto:
        texto = "Eu pesquisei %s, mas não consegui resumir agora." % tema
    linhas_fontes = ["", "📎 Fontes:"]
    for fonte in (fontes or [])[:5]:
        titulo = ((fonte or {}).get("titulo") or "").strip()
        nome = ((fonte or {}).get("fonte") or "").strip()
        url = ((fonte or {}).get("url") or "").strip()
        if titulo and nome and url:
            linhas_fontes.append("• %s — %s (%s)" % (titulo[:90], nome, url))
        elif url:
            linhas_fontes.append("• %s" % url)
    if len(linhas_fontes) <= 2:
        linhas_fontes.append("não consegui abrir as páginas das fontes — "
                              "os títulos vieram da busca.")
    return (texto + "\n" + "\n".join(linhas_fontes)).strip()


def _primeiras_frases(texto, n_frases=2):
    """Primeiras N frases de um texto (para encurtar sintese longa)."""
    partes = re.split(r"(?<=[.!?])\s+", (texto or "").strip())
    partes = [p.strip() for p in partes if p.strip()]
    return " ".join(partes[:n_frases])


def sintetizar_pesquisa(tema, fontes, llm_fn, abrir_fn=None):
    """(texto_final, info). Busca o conteudo das fontes, pede a sintese
    ao LLM e impoe o formato curto em primeira pessoa. Sem fontes
    confiaveis: diz isso honestamente em vez de inventar."""
    if not fontes:
        return ("Não achei fonte confiável sobre %s agora — prefiro não "
                "inventar do que te passar algo furado. Quer que eu tente "
                "buscar de outro jeito?" % tema,
                {"fontes": 0, "modo": "sem_fontes"})
    trechos = []
    for i, fonte in enumerate(fontes[:3]):
        texto_fonte = ""
        if abrir_fn is not None:
            try:
                texto_fonte = abrir_fn(fonte.get("url") or "") or ""
            except Exception:
                texto_fonte = ""
        trechos.append(texto_fonte)
    blocos = []
    for i, fonte in enumerate(fontes):
        conteudo = trechos[i] if i < len(trechos) and trechos[i] else (
            fonte.get("trecho") or "")
        blocos.append("[%d] %s (%s):\n%s" % (
            i + 1, fonte.get("titulo") or "", fonte.get("fonte") or "",
            (conteudo or "")[:1200]))
    prompt = (
        "Você é o Zeus, assistente pessoal do Danilo. Responda em "
        "português do Brasil, em PRIMEIRA PESSOA, como se fosse você "
        "falando com ele — direto, sem enrolação, no máximo 6 linhas. "
        "Use SÓ o que está nas fontes abaixo, citando-as como [1], [2]. "
        "Se as fontes discordarem entre si, diga isso claramente. Se "
        "não houver informação suficiente, diga que não sabe — nunca "
        "invente.\n\nTema: %s\n\nFontes:\n%s"
        % (tema, "\n\n".join(blocos)))
    sintese = ""
    if llm_fn is not None:
        try:
            sintese = llm_fn(prompt, "pesquisa profunda") or ""
        except Exception:
            sintese = ""
    if (sintese or "").strip():
        final = formatar_resposta_profunda(tema, sintese, fontes)
        ok, _motivos = validar_resposta_profunda(final, fontes)
        if ok:
            return final, {"fontes": len(fontes), "modo": "llm"}
        # A LLM respondeu longa / em formato de relatorio: encurta com
        # forca (primeiras frases) e revalida; se ainda nao passar, cai
        # no fallback curto com os titulos das fontes.
        final2 = formatar_resposta_profunda(
            tema, _primeiras_frases(sintese, 2), fontes)
        ok2, _m2 = validar_resposta_profunda(final2, fontes)
        if ok2:
            return final2, {"fontes": len(fontes), "modo": "llm_curtado"}
    titulos = "; ".join("«%s» (%s)" % ((f.get("titulo") or "")[:80],
                                       f.get("fonte") or "")
                        for f in fontes[:3])
    corpo = ("Eu olhei %d fontes sobre %s e não consegui resumir agora, "
             "mas os destaques são: %s." % (len(fontes), tema, titulos))
    return (formatar_resposta_profunda(tema, corpo, fontes),
            {"fontes": len(fontes), "modo": "fallback"})


def pesquisa_profunda(tema, llm_fn, http_get=None, abrir_fn=None):
    """Orquestra: busca DDG (varias fontes) + abre as paginas + sintetiza
    curto, em primeira pessoa, com fontes citadas. Nunca inventa fonte."""
    tema = _limpar_tema_pesquisa(tema)
    if not tema:
        return ("Sobre o quê você quer a pesquisa profunda? "
                "Ex.: \"pesquisa profunda sobre o preço do bitcoin\".")
    fontes = buscar_fontes_ddg(tema, http_get=http_get, max_fontes=5)
    if abrir_fn is None:
        abrir_fn = (lambda url: abrir_fonte_texto(url, http_get=http_get))
    texto, _info = sintetizar_pesquisa(tema, fontes, llm_fn, abrir_fn=abrir_fn)
    return texto


# ---------------------------------------------------------------------------
# 3. Resumo da noite (21:00 Brasilia, configuravel por ZEUS_RESUMO_NOITE_HORA)
# ---------------------------------------------------------------------------

def hora_noite_valida(valor, padrao="21:00"):
    """(hora, minuto) de "HH:MM"; invalido -> padrao (21:00)."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(valor or ""))
    if m:
        hora, minuto = int(m.group(1)), int(m.group(2))
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            return hora, minuto
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(padrao or "21:00"))
    if m:
        return int(m.group(1)), int(m.group(2))
    return 21, 0


def montar_resumo_noite(trader=None, pendentes_curiosidade=None,
                        propostas=None, lembretes=None, tema_amanha="",
                        agora=None):
    """Texto do resumo da noite. trader = dict com historico_ok,
    trades_hoje, liquido_24h, ganhos, perdas, taxas (do B2). Tudo que
    nao foi possivel ler aparece como tal — nunca inventa numero."""
    agora_dt = _para_dt(agora)
    linhas = ["🌙 Resumo da noite — %s" % _fmt_data(agora_dt), ""]
    tr = trader or {}
    if tr.get("historico_ok"):
        n_trades = tr.get("trades_hoje")
        liquido = tr.get("liquido_24h")
        if n_trades is not None and liquido is not None:
            linhas.append("📈 Trades hoje: %d | resultado do dia: %+.2f USDT"
                         % (n_trades, liquido))
            ganhos = tr.get("ganhos")
            perdas = tr.get("perdas")
            taxas = tr.get("taxas")
            if ganhos is not None or perdas is not None:
                linhas.append("   (ganhos %+.2f / perdas %+.2f / taxas e "
                             "funding %+.2f USDT)"
                             % (ganhos or 0.0, perdas or 0.0, taxas or 0.0))
        elif n_trades is not None:
            linhas.append("📈 Trades hoje: %d (resultado do dia não "
                         "disponível no B2)." % n_trades)
        else:
            linhas.append("📈 Trades hoje: não consegui contar os trades "
                         "no B2 agora.")
    else:
        linhas.append("📈 Trades hoje: não consegui ler os trades no B2 "
                     "agora.")
    pendentes = [p for p in (pendentes_curiosidade or [])
                 if isinstance(p, dict)]
    if pendentes:
        temas = ", ".join((str(p.get("tema") or "(sem tema)")[:40])
                          for p in pendentes[:3])
        linhas.append("🧠 Pendentes SALVAR/DESCARTAR: %d — %s"
                     % (len(pendentes), temas))
    else:
        linhas.append("🧠 Pendentes SALVAR/DESCARTAR: nenhum.")
    if propostas:
        linhas.append("📬 Propostas de evolução pendentes: %d."
                     % len(propostas))
    linhas.extend(resumo_lembretes_noite(lembretes or [], agora_dt))
    if tema_amanha:
        linhas.append("📅 Amanhã: tema de estudo — %s." % tema_amanha)
    linhas.append("")
    linhas.append("Boa noite! 🌙")
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Harness (python3 zeus_rotina_forte.py) — mocks, sem rede / B2 / LLM
# ---------------------------------------------------------------------------

_DDG_HTML_BRASIL = """
<html><body>
<a rel="nofollow" class="result__a" href="https://exemplo.com/a">Bitcoin sobe com fluxo institucional</a>
<a class="result__snippet" href="https://exemplo.com/a">O bitcoin subiu hoje com entrada de fundos.</a>
</body></html>
"""

_DDG_HTML_CRIPTO = """
<html><body>
<a rel="nofollow" class="result__a" href="https://noticias.exemplo.br/b">Brasil aprova marco de criptoativos</a>
<a class="result__snippet" href="https://noticias.exemplo.br/b">O Congresso aprovou novas regras para cripto.</a>
</body></html>
"""

_DDG_HTML_TEC = """
<html><body>
<a rel="nofollow" class="result__a" href="https://tech.exemplo.com/c">IA generativa cresce no Brasil</a>
<a class="result__snippet" href="https://tech.exemplo.com/c">Empresas brasileiras adotam IA generativa.</a>
</body></html>
"""

_DDG_HTML_FAKE = _DDG_HTML_BRASIL + _DDG_HTML_CRIPTO + _DDG_HTML_TEC

_PAGINA_A_FAKE = ("<html><head><style>.x{display:none}</style></head><body>"
                  "<h1>Bitcoin sobe</h1><p>O bitcoin subiu 3% hoje, dizem "
                  "analistas ouvidos pela reportagem. O fluxo institucional "
                  "segue forte.</p><script>var x = 1;</script></body></html>")

_RELATORIO_LONGO_FAKE = """# Relatório de Pesquisa Profunda

## Introdução
Este relatório apresenta uma análise detalhada e abrangente sobre o tema pesquisado, com base em múltiplas fontes.

## Metodologia
Foram consultadas diversas fontes na web, com análise comparativa dos dados coletados ao longo do período.

## Resultados
1. O primeiro resultado indica uma tendência de alta no mercado.
2. O segundo resultado mostra divergência entre os analistas.
3. O terceiro resultado confirma o movimento observado.
4. O quarto resultado aponta riscos relevantes no curto prazo.
5. O quinto resultado sugere cautela adicional para investidores.

## Conclusão
Em conclusão, o tema apresenta múltiplas dimensões que merecem atenção contínua e monitoramento permanente.
Fontes: exemplo.com
"""


def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import ast
    import os
    import unittest

    AGORA = datetime(2026, 12, 7, 10, 0, tzinfo=BRASILIA)  # seg 07/12 10:00

    class _B2Fake:
        """B2 em memoria, com falha injetavel de leitura/escrita."""

        def __init__(self, arquivos=None, falhar_leitura=False,
                     falhar_escrita=False):
            self.arquivos = dict(arquivos or {})
            self.falhar_leitura = falhar_leitura
            self.falhar_escrita = falhar_escrita

        def get(self, chave):
            if self.falhar_leitura:
                raise IOError("B2 fora do ar (mock)")
            return self.arquivos.get(chave)

        def existe(self, chave):
            return chave in self.arquivos

        def put(self, chave, dados):
            if self.falhar_escrita:
                return False
            self.arquivos[chave] = dados
            return True

    def _http_fake(url, timeout=6):
        if "duckduckgo" in url:
            # Cada consulta de noticia devolve so o seu tema (como na
            # vida real); busca generica devolve os 3 resultados.
            if "criptomoedas" in url:
                return _DDG_HTML_CRIPTO
            if "tecnologia" in url:
                return _DDG_HTML_TEC
            if "Brasil" in url:
                return _DDG_HTML_BRASIL
            return _DDG_HTML_FAKE
        if "exemplo.com/a" in url:
            return _PAGINA_A_FAKE
        if "exemplo.br/b" in url or "exemplo.com/c" in url:
            return "<html><body><p>Texto da pagina.</p></body></html>"
        raise IOError("offline (mock)")

    def _http_falha(url, timeout=6):
        raise IOError("sem rede (mock)")

    def _llm_curto(prompt, papel):
        return ("Eu li 3 fontes e o consenso é de alta, mas duas fontes "
                "divergem sobre a força da tendência nesta semana. "
                "Eu vou ficar de olho e te aviso se mudar. [1] [2] [3]")

    def _llm_longo(prompt, papel):
        return _RELATORIO_LONGO_FAKE

    class TestRotinaForte(unittest.TestCase):
        # -- parsing de lembrete --
        def test_parse_as_15h(self):
            ext = extrair_lembrete("Zeus, me lembra às 15h de ligar pra fulano", AGORA)
            self.assertIsNotNone(ext)
            self.assertEqual(ext["conteudo"], "ligar pra fulano")
            dt = datetime.fromtimestamp(ext["quando_ts"], tz=BRASILIA)
            self.assertEqual((dt.day, dt.hour, dt.minute), (7, 15, 0))
            self.assertEqual(ext["quando_txt"], "hoje às 15:00")

        def test_parse_em_20_minutos(self):
            ext = extrair_lembrete("me lembra em 20 minutos de tirar o frango do forno", AGORA)
            self.assertEqual(ext["conteudo"], "tirar o frango do forno")
            dt = datetime.fromtimestamp(ext["quando_ts"], tz=BRASILIA)
            self.assertEqual((dt.hour, dt.minute), (10, 20))

        def test_parse_amanha_as_9h(self):
            ext = extrair_lembrete("me lembra amanhã às 9h de tomar o remédio", AGORA)
            dt = datetime.fromtimestamp(ext["quando_ts"], tz=BRASILIA)
            self.assertEqual((dt.day, dt.hour, dt.minute), (8, 9, 0))
            self.assertEqual(ext["quando_txt"], "amanhã às 09:00")
            self.assertEqual(ext["conteudo"], "tomar o remédio")

        def test_parse_as_15h30(self):
            ext = extrair_lembrete("me lembra às 15:30 de regar as plantas", AGORA)
            dt = datetime.fromtimestamp(ext["quando_ts"], tz=BRASILIA)
            self.assertEqual((dt.hour, dt.minute), (15, 30))

        def test_parse_hora_passada_vai_amanha(self):
            tarde = datetime(2026, 12, 7, 16, 0, tzinfo=BRASILIA)
            ext = extrair_lembrete("me lembra às 15h de ligar pra fulano", tarde)
            dt = datetime.fromtimestamp(ext["quando_ts"], tz=BRASILIA)
            self.assertEqual(dt.day, 8)
            self.assertTrue(ext["reagendado"])

        def test_parse_sem_hora(self):
            ext = extrair_lembrete("me lembra de comprar pão", AGORA)
            self.assertIsNotNone(ext)
            self.assertIsNone(ext["quando_ts"])
            self.assertEqual(ext["conteudo"], "comprar pão")

        def test_parse_nao_e_lembrete(self):
            self.assertIsNone(extrair_lembrete("lembra que meu aniversário é em maio", AGORA))
            self.assertIsNone(extrair_lembrete("você lembra de mim?", AGORA))
            self.assertIsNone(extrair_lembrete("qual o preço do bitcoin?", AGORA))

        # -- criar / disparar / sem duplicar --
        def test_criar_dispara_na_hora_sem_duplicar(self):
            b2 = _B2Fake()
            status, msg, novo = criar_lembrete(
                b2.get, b2.existe, b2.put,
                "me lembra às 15h de ligar pra fulano", AGORA)
            self.assertEqual(status, "ok")
            self.assertIn("15:00", msg)
            lista, erro = carregar_lembretes(b2.get, b2.existe)
            self.assertFalse(erro)
            self.assertEqual(len(lista), 1)
            as_15h = datetime(2026, 12, 7, 15, 0, tzinfo=BRASILIA)
            self.assertEqual(vencidos(lista, datetime(2026, 12, 7, 14, 59, tzinfo=BRASILIA)), [])
            devidos = vencidos(lista, as_15h)
            self.assertEqual(len(devidos), 1)
            lista2 = marcar_disparados(lista, [devidos[0]["id"]], as_15h)
            self.assertTrue(salvar_lembretes(b2.put, lista2))
            self.assertEqual(vencidos(lista2, as_15h), [])  # nao dispara 2x

        def test_disparo_atrasado_apos_reinicio(self):
            b2 = _B2Fake()
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 15h de ligar pra fulano", AGORA)
            lista, _ = carregar_lembretes(b2.get, b2.existe)
            # "reinicio": 2h depois, o lembrete ainda esta ativo no B2
            depois = datetime(2026, 12, 7, 17, 0, tzinfo=BRASILIA)
            devidos = vencidos(lista, depois)
            self.assertEqual(len(devidos), 1)
            lista2 = marcar_disparados(lista, [devidos[0]["id"]], depois)
            self.assertTrue(lista2[0]["atrasado"])
            self.assertIn("atrasado", formatar_disparo(lista2[0]))
            self.assertEqual(vencidos(lista2, depois), [])

        def test_b2_ilegivel_nao_perde_nem_marca(self):
            salvo = {"lembretes": [{"id": "LEM-1", "texto": "ligar pra fulano",
                                    "quando_ts": 1765120800, "status": "ativo"}]}
            b2 = _B2Fake({LEMBRETES_CHAVE: json.dumps(salvo)},
                         falhar_leitura=True)
            lista, erro = carregar_lembretes(b2.get, b2.existe)
            self.assertTrue(erro)
            self.assertEqual(lista, [])
            status, _msg, _novo = criar_lembrete(
                b2.get, b2.existe, b2.put,
                "me lembra às 15h de regar as plantas", AGORA)
            self.assertEqual(status, "erro")
            # nada foi sobrescrito: o arquivo original continua intacto
            self.assertEqual(json.loads(b2.arquivos[LEMBRETES_CHAVE]), salvo)

        def test_listar_cancelar(self):
            b2 = _B2Fake()
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 15h de ligar pra fulano", AGORA)
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 18h de regar as plantas", AGORA)
            lista, _ = carregar_lembretes(b2.get, b2.existe)
            texto = listar_lembretes_texto(lista, AGORA)
            self.assertIn("ligar pra fulano", texto)
            self.assertIn("regar as plantas", texto)
            status, msg = cancelar_lembrete(b2.get, b2.existe, b2.put,
                                            "15h", AGORA)
            self.assertEqual(status, "ok")
            lista2, _ = carregar_lembretes(b2.get, b2.existe)
            self.assertNotIn("ligar pra fulano",
                             listar_lembretes_texto(lista2, AGORA))
            status, _m = cancelar_lembrete(b2.get, b2.existe, b2.put,
                                           "15h", AGORA)
            self.assertEqual(status, "nao_encontrado")

        def test_cancelar_ambiguo(self):
            b2 = _B2Fake()
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 15h de ligar pra fulano", AGORA)
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 15h de regar as plantas", AGORA)
            status, msg = cancelar_lembrete(b2.get, b2.existe, b2.put,
                                            "15h", AGORA)
            self.assertEqual(status, "ambiguo")
            self.assertIn("ligar pra fulano", msg)
            self.assertIn("regar as plantas", msg)

        # -- briefing com / sem noticias --
        def test_briefing_com_noticias(self):
            noticias, erro = buscar_noticias(http_get=_http_fake)
            self.assertFalse(erro)
            self.assertGreaterEqual(len(noticias), 3)
            temas = {n["tema"] for n in noticias}
            self.assertEqual(temas, {"Brasil", "Cripto", "Tecnologia"})
            linhas = montar_secao_noticias(noticias, erro, llm_fn=_llm_curto)
            texto = "\n".join(linhas)
            self.assertIn("consenso", texto)
            self.assertIn("Fontes:", texto)
            self.assertNotIn("não consegui buscar", texto)

        def test_briefing_sem_noticias_falha_honesta(self):
            noticias, erro = buscar_noticias(http_get=_http_falha)
            self.assertTrue(erro)
            self.assertEqual(noticias, [])
            linhas = montar_secao_noticias(noticias, erro, llm_fn=_llm_curto)
            texto = "\n".join(linhas)
            self.assertIn("não consegui buscar as notícias", texto)
            self.assertNotIn("Bitcoin", texto)  # nada inventado

        # -- resumo da noite --
        def test_resumo_noite_com_numeros_do_dia(self):
            b2 = _B2Fake()
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra às 15h de ligar pra fulano", AGORA)
            criar_lembrete(b2.get, b2.existe, b2.put,
                           "me lembra amanhã às 9h de tomar o remédio", AGORA)
            lista, _ = carregar_lembretes(b2.get, b2.existe)
            as_15h = datetime(2026, 12, 7, 15, 0, tzinfo=BRASILIA)
            lista = marcar_disparados(lista, [lista[0]["id"]], as_15h)
            noite = datetime(2026, 12, 7, 21, 0, tzinfo=BRASILIA)
            texto = montar_resumo_noite(
                trader={"historico_ok": True, "trades_hoje": 3,
                        "liquido_24h": 12.5, "ganhos": 20.0,
                        "perdas": -5.0, "taxas": -2.5},
                pendentes_curiosidade=[{"tema": "Futuros de Bitcoin",
                                        "id": "AP-1"}],
                lembretes=lista, tema_amanha="Análise de dados em Python",
                agora=noite)
            self.assertIn("3", texto)
            self.assertIn("+12.50", texto)
            self.assertIn("Futuros de Bitcoin", texto)
            self.assertIn("ligar pra fulano", texto)
            self.assertIn("tomar o remédio", texto)
            self.assertIn("Análise de dados em Python", texto)

        def test_resumo_noite_sem_b2_honesto(self):
            texto = montar_resumo_noite(trader={"historico_ok": False},
                                        agora=AGORA)
            self.assertIn("não consegui ler os trades", texto)
            self.assertNotIn("Trades hoje: 0", texto)

        # -- pesquisa profunda --
        def test_pesquisa_profunda_varias_fontes(self):
            texto, info = sintetizar_pesquisa(
                "preço do bitcoin",
                buscar_fontes_ddg("preço do bitcoin", http_get=_http_fake),
                _llm_curto,
                abrir_fn=lambda url: abrir_fonte_texto(url, http_get=_http_fake))
            self.assertEqual(info["fontes"], 3)
            ok, motivos = validar_resposta_profunda(
                texto, buscar_fontes_ddg("x", http_get=_http_fake))
            self.assertTrue(ok, motivos)
            self.assertIn("diverg", texto)  # discordancia relatada
            self.assertIn("Fontes:", texto)
            self.assertLessEqual(len([l for l in texto.splitlines() if l.strip()]), 12)
            self.assertRegex(texto, r"(?i)\beu\b")

        def test_pesquisa_profunda_llm_longo_e_encurtado(self):
            texto = pesquisa_profunda("preço do bitcoin", _llm_longo,
                                      http_get=_http_fake)
            ok, motivos = validar_resposta_profunda(
                texto, buscar_fontes_ddg("x", http_get=_http_fake))
            self.assertTrue(ok, motivos)  # o modulo impoe o formato curto
            self.assertNotIn("##", texto)
            self.assertLessEqual(len(texto), 1400)

        def test_pesquisa_profunda_sem_fonte_honesta(self):
            texto = pesquisa_profunda("tema obscuro xyz", _llm_curto,
                                      http_get=_http_falha)
            self.assertIn("não achei fonte confiável", texto.lower())
            self.assertNotIn("exemplo.com", texto)

        def test_pergunta_simples_nao_dispara_profunda(self):
            self.assertEqual(eh_pesquisa_profunda("qual o preço do bitcoin?"),
                             (False, None))
            self.assertEqual(eh_pesquisa_profunda("o que é bitcoin?"),
                             (False, None))
            self.assertEqual(eh_pesquisa_profunda("me lembra às 15h de ligar pra fulano"),
                             (False, None))

        def test_gatilhos_explicitos_profunda(self):
            ok, tema = eh_pesquisa_profunda("pesquisa profunda sobre o preço do bitcoin")
            self.assertTrue(ok)
            self.assertIn("bitcoin", tema)
            ok, tema = eh_pesquisa_profunda("investiga a alta do dólar")
            self.assertTrue(ok)
            self.assertIn("dólar", tema)
            ok, tema = eh_pesquisa_profunda("pesquisa a fundo sobre inteligência artificial")
            self.assertTrue(ok)

        def test_pergunta_complexa_dispara_profunda(self):
            ok, _tema = eh_pesquisa_profunda(
                "o que mudou no mercado de cripto essa semana, quais moedas "
                "subiram e por que o bitcoin caiu tanto?")
            self.assertTrue(ok)

        def test_resposta_longa_relatorio_nao_passa(self):
            ok, motivos = validar_resposta_profunda(
                _RELATORIO_LONGO_FAKE,
                [{"titulo": "T", "fonte": "exemplo.com",
                  "url": "https://exemplo.com/a"}])
            self.assertFalse(ok)
            self.assertTrue(motivos)

        def test_resposta_curta_primeira_pessoa_passa(self):
            texto = ("Eu pesquisei o preço do bitcoin em 3 fontes e o "
                     "consenso é de alta, mas duas divergem sobre a força "
                     "da tendência.\n\n📎 Fontes:\n"
                     "• Bitcoin sobe com fluxo institucional — exemplo.com "
                     "(https://exemplo.com/a)")
            fontes = [{"titulo": "Bitcoin sobe com fluxo institucional",
                       "fonte": "exemplo.com", "url": "https://exemplo.com/a"}]
            ok, motivos = validar_resposta_profunda(texto, fontes)
            self.assertTrue(ok, motivos)

        def test_hora_noite_env(self):
            self.assertEqual(hora_noite_valida("21:00"), (21, 0))
            self.assertEqual(hora_noite_valida("22:30"), (22, 30))
            self.assertEqual(hora_noite_valida("25:99"), (21, 0))
            self.assertEqual(hora_noite_valida(""), (21, 0))

        def test_ast_funcoes_publicas_existem(self):
            caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "zeus_rotina_forte.py")
            with open(caminho, "r", encoding="utf-8") as f:
                arvore = ast.parse(f.read())
            definidas = {n.name for n in ast.walk(arvore)
                         if isinstance(n, ast.FunctionDef)}
            for nome in ("extrair_lembrete", "criar_lembrete",
                         "carregar_lembretes", "salvar_lembretes",
                         "cancelar_lembrete", "listar_lembretes_texto",
                         "vencidos", "marcar_disparados", "formatar_disparo",
                         "buscar_noticias", "montar_secao_noticias",
                         "eh_pesquisa_profunda", "buscar_fontes_ddg",
                         "abrir_fonte_texto", "validar_resposta_profunda",
                         "formatar_resposta_profunda", "sintetizar_pesquisa",
                         "pesquisa_profunda", "montar_resumo_noite",
                         "hora_noite_valida"):
                self.assertIn(nome, definidas)

    suite = unittest.TestLoader().loadTestsFromTestCase(TestRotinaForte)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
