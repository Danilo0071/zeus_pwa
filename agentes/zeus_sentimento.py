"""Agente Sentimento / Noticias + Boatos para o trader do Zeus (pt-BR).

Duas pernas, um mesmo arquivo de estudos (``memoria/estudos_mercado.json``
no B2, o mesmo da #83 — as outras chaves, ex.: ``cruzamentos``, sao
preservadas na escrita):

  (a) NOTICIAS CONFIRMADAS — RSS publico de fontes confiaveis, so
      leitura, sem login, sem pagar. Verificado em 08/12/2026:
      CoinTelegraph (https://cointelegraph.com/rss — OK) e Binance Blog
      (https://www.binance.com/en/blog/rss — OK). CoinDesk
      (https://www.coindesk.com/arc/outboundfeeds/rss/) devolveu 403 no
      teste e fica como fonte OPCIONAL: o codigo tenta, registra a falha
      e segue sem ela (fail-open). Reddit (.rss) nao foi verificavel
      neste ambiente (dominio bloqueado no teste) e fica opcional do
      mesmo jeito. Nada de noticia ou sentimento sem fonte: cada item
      guarda fonte + URL + horario.
  (b) BOATOS COM ANTECIPACAO — o agente capta o boato (mesmas fontes,
      quando o texto e especulativo, + fontes de comunidade opcionais),
      marca SEMPRE como BOATO (nunca como fato), estima a probabilidade
      de virar fato com evidencias registradas e antecipa o passo: se
      confirmar, qual moeda sobe e quanto o sinal pesa. O caso que
      motivou: comprar no boato (ex.: Messi num time com fan token)
      e ganhar no fato.

REGRA DOS 60% (Danilo, 08/12): o agente ELE MESMO averigua o boato
(fontes, quem espalhou, corroboracao, historico, plausibilidade) e
estima a probabilidade de virar fato. Se p ≥ 60%, o boato ARRISCA COMO
FATO: pesa no analista com o MESMO peso de uma noticia confirmada.
Abaixo disso, peso reduzido proporcional a probabilidade (fator p/100).
Logica: quem compra no boato ganha no fato; quem espera o fato ja
perdeu a onda. O salto em 59 -> 60 (fator 0,59 -> 1,00) e deliberado
e esta registrado no motivo de cada boato.

COMO PESA NO ANALISTA (mesmo padrao da #83, sem veto, sem entrada
sozinha): para cada par, ``efeito_sentimento`` soma os sinais recentes
(noticias 6h, boatos 24h) — direcao (+1/-1) x fator — e devolve um
delta INTEIRO de no maximo +/-1 no score do analista, alem da linha
``linha_sentimento_prompt`` que entra no prompt do LLM com fonte e,
para boato, a probabilidade. O delta nunca abre/fecha posicao, nunca
muda limiar fora de [1, 4], nunca muda tamanho/stop/alavancagem/loss
cap, nunca pula o LLM e nunca fura o teto de 8 trades/dia: a cadeia
normal (score >= limiar + gerente de risco com veto) continua
decidindo. O que muda e so o peso do sinal, nunca o tamanho da aposta.

VARREDURA 24H COM LLMs (o bot ja roda 24h no bot-hosting): coleta
periodica a cada 20 min + analise em LOTES pela cadeia de LLMs que o
Zeus ja tem (NVIDIA primeiro, depois groq/gemini/github/cloudflare —
a mesma ordem do app; nenhum LLM novo pago). So itens novos e
relevantes vao para o LLM (no maximo 10 por lote, 1 chamada por
varredura), com cache e dedup — nunca se analisa cada post
individualmente. Se o LLM falhar/limitar, registra a falha e segue
com a classificacao por regras simples (fail-open): o trader nunca
trava por causa do sentimento. Consumo estimado: tipico 2-4
chamadas/dia; teto 72/dia (1 por varredura) — 0,72% da cota diaria
da NVIDIA (10.000/dia; 40 req/min). Ver SENTIMENTO_NOTICIAS.md §6.

Modulo puro (stdlib + requests, que ja existe no projeto): o bot
(bot_telegram_loop.py) importa de forma tolerante e injeta HTTP / LLM
/ B2. Nada aqui toca em rede ou B2 diretamente quando os adaptadores
sao injetados — o autoteste usa mocks (B2 em memoria, HTTP falso,
LLM falso). Contrato B2 (b2_get / b2_existe / b2_put): igual ao dos
lembretes e da #83. Regra de seguranca: B2 ilegivel NUNCA vira
"ausente" — carregar_estudos distingue os dois casos com b2_existe.

Guardrails (resumo): sem veto absoluto do sentimento; sem chamadas de
ordem; sem mudanca de margem/alavancagem/limites; sem segredo novo;
respeitar rate limit das fontes (1 fetch por fonte a cada 20 min,
timeout 10 s, sem retry em rajada); dedup por URL/titulo; retencao
~30 dias e teto de tamanho (200 noticias + 200 boatos).
"""

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

try:
    import requests
except Exception:  # pragma: no cover - requests ausente: http padrao falha
    requests = None

ESTUDOS_CHAVE = "memoria/estudos_mercado.json"

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo.
BRASILIA = timezone(timedelta(hours=-3))

# Moedas do trader (watchlist). Boatos de outros ativos (ex.: fan tokens)
# sao registrados para aprendizado/relatorio, mas nao alimentam o analista
# (par=None, peso 0) — expandir o universo e decisao separada do Danilo.
MOEDAS = {
    "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
    "ethereum": "ETHUSDT", "eth": "ETHUSDT",
    "solana": "SOLUSDT", "sol": "SOLUSDT",
    "bnb": "BNBUSDT",
}

PARES = {
    "BTCUSDT": ("Bitcoin", "BTC"),
    "ETHUSDT": ("Ethereum", "ETH"),
    "SOLUSDT": ("Solana", "SOL"),
    "BNBUSDT": ("BNB", "BNB"),
}

# --- Fontes ---------------------------------------------------------------
# (nome, url, confiavel, tipo). "confiavel" = fonte de noticia estabelecida.
# CoinDesk e Reddit nao foram confirmados no teste de 08/12 (403 / dominio
# bloqueado no ambiente de verificacao): ficam opcionais, fail-open.
FONTES = (
    {"nome": "CoinTelegraph", "url": "https://cointelegraph.com/rss",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "Binance Blog", "url": "https://www.binance.com/en/blog/rss",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/",
     "confiavel": True, "tipo": "noticia", "opcional": True},
    {"nome": "Reddit r/CryptoCurrency",
     "url": "https://www.reddit.com/r/CryptoCurrency/.rss",
     "confiavel": False, "tipo": "comunidade", "opcional": True},
    {"nome": "Reddit r/Bitcoin", "url": "https://www.reddit.com/r/Bitcoin/.rss",
     "confiavel": False, "tipo": "comunidade", "opcional": True},
)

INTERVALO_VARREDURA_SEG = 1200   # 20 min entre varreduras
JANELA_NOTICIA_SEG = 6 * 3600    # noticia pesa 6h no analista
JANELA_BOATO_SEG = 24 * 3600     # boato pesa 24h (leva tempo p/ confirmar)
RETENCAO_SEG = 30 * 86400        # ~30 dias no B2
MAX_NOTICIAS = 200
MAX_BOATOS = 200
MAX_ITENS_FONTE = 50             # teto de itens lidos por fonte/varredura
LOTE_LLM_MAX_ITENS = 10          # teto de itens por chamada LLM
LIMIAR_BOATO_FATO = 60           # p >= 60 => pesa como fato (fator 1,0)
HTTP_TIMEOUT_SEG = 10

# Palavras de rumor (texto normalizado, sem acento). Um item com qualquer
# uma delas e candidato a boato — a confirmacao vem da analise (regras/LLM).
MARCADORES_BOATO = (
    "rumor", "rumour", "rumored", "rumoured", "boato",
    "reportedly", "sources say", "fontes dizem", "segundo fontes",
    "supostamente", "allegedly", "especula", "speculat",
    "unconfirmed", "nao confirmado", "insider", "vazou", "leak",
    "talvez", "pode ser", "might", "could be",
)

# Pistas de classificacao por regras (texto normalizado). O LLM refina;
# sem LLM, estas regras decidem (fail-open).
POSITIVAS = (
    "etf inflow", "inflows", "entrada liquida", "aprov", "approval",
    "approve", "adot", "adoption", "parceria", "partnership", "lanc",
    "launch", "alta", "surge", "recorde", "record high", "compra",
    "bought", "accumulat", "acumula", "bullish", "otimismo", "upgrade",
    "integra", "listagem", "listing", "reserva", "reserve",
)
NEGATIVAS = (
    "hack", "exploit", "roubo", "stolen", "vazamento", "breach", "queda",
    "crash", "dump", "sell-off", "selloff", "venda", "sold", "processo",
    "lawsuit", "multa", "fine", "banimento", "ban ", "proibi",
    "sanction", "sanc", "outflow", "saida", "withdrawal", "bearish",
    "liquidat", "falencia", "bankrupt", "fraude", "fraud", "golpe", "scam",
    "prisao", "arrest", "investigacao", "investigat",
)

# Sinais de plausibilidade do boato (o que e alegado).
ALEGACAO_PLAUSIVEL = (
    "transfer", "transferencia", "contrat", "assin", "signing",
    "parceria", "partnership", "listagem", "listing", "anuncio",
    "announce", "lanc", "launch", "investimento", "investment",
    "compra", "acquisit", "aquisicao", "etf", "integra",
)
ALEGACAO_IMPLAUSIVEL = (
    "garantido", "guaranteed", "100x", "1000x", "vai a zero",
    "vai zerar", "certeza absoluta", "dinheiro facil", "free money",
    "dobrar em", "lucro certo",
)
EVIDENCIA_FONTE_PRIMARIA = (
    "documento", "document", "executivo", "executive", "insider",
    "pessoa proxima", "fonte interna", "internal source", "contrato",
    "contract", "registr", "filing",
)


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


def _ts_iso(agora_ts):
    return _para_dt(agora_ts).isoformat(timespec="seconds")


def _ts_epoch(ts_iso):
    """ISO com offset -> epoch. None quando nao da para interpretar."""
    try:
        dt = datetime.fromisoformat(str(ts_iso or ""))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BRASILIA)
    try:
        return int(dt.timestamp())
    except (OverflowError, ValueError):
        return None


def _normalizar_txt(texto):
    """Minusculas, sem acentos, espacos colapsados (so para comparacao)."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texto).strip()


def _contem(texto_norm, palavras):
    return any(p in texto_norm for p in palavras)


def _sem_chaves_privadas(item):
    return {k: v for k, v in item.items()
            if isinstance(k, str) and not k.startswith("_")}


def _chave_dedup(item):
    url = (item.get("url") or "").strip().lower()
    if url:
        return "url:" + url
    titulo = _normalizar_txt(item.get("titulo") or "")
    return "titulo:" + titulo


# ---------------------------------------------------------------------------
# HTTP padrao (requests) + parse RSS/Atom
# ---------------------------------------------------------------------------

def http_get_padrao(url):
    """GET com User-Agent identificado e timeout. Erro -> excecao (o
    chamador registra a falha e segue — fail-open)."""
    if requests is None:
        raise RuntimeError("requests indisponivel")
    resp = requests.get(
        url,
        headers={"User-Agent": "ZeusSentimento/1.0 (+https://github.com/Danilo0071/zeus_pwa)"},
        timeout=HTTP_TIMEOUT_SEG)
    resp.raise_for_status()
    return resp.text


def _parse_data(texto):
    """pubDate RFC822 ou ISO -> epoch. None quando nao da para ler."""
    if not texto:
        return None
    texto = str(texto).strip()
    try:
        return int(parsedate_to_datetime(texto).timestamp())
    except Exception:
        pass
    return _ts_epoch(texto)


def _texto_no(no, tag):
    for filho in no:
        nome = filho.tag.split("}")[-1]
        if nome == tag:
            return (filho.text or "").strip()
    return ""


def parse_feed(xml_texto, fonte_nome):
    """(itens, erro). RSS <item> ou Atom <entry>; titulo+link+resumo+data.
    XML quebrado -> ([], True): falha registrada, nunca excecao."""
    if not xml_texto or not isinstance(xml_texto, str):
        return [], True
    try:
        raiz = ET.fromstring(xml_texto)
    except Exception:
        return [], True
    itens = []
    for no in raiz.iter():
        nome = no.tag.split("}")[-1]
        if nome not in ("item", "entry"):
            continue
        titulo = _texto_no(no, "title")
        link = _texto_no(no, "link")
        if not link:  # Atom: <link href="..."/>
            for filho in no:
                if filho.tag.split("}")[-1] == "link" and filho.get("href"):
                    link = filho.get("href")
                    break
        resumo = _texto_no(no, "description") or _texto_no(no, "summary")
        data = (_parse_data(_texto_no(no, "pubDate"))
                or _parse_data(_texto_no(no, "updated"))
                or _parse_data(_texto_no(no, "published")))
        if not titulo and not link:
            continue
        itens.append({"titulo": titulo, "url": link, "resumo": resumo,
                      "fonte": fonte_nome, "publicado_ts": data})
        if len(itens) >= MAX_ITENS_FONTE:
            break
    return itens, False


# ---------------------------------------------------------------------------
# Classificacao por regras (fallback quando o LLM falha — fail-open)
# ---------------------------------------------------------------------------

def moedas_no_texto(texto):
    """Pares do trader mencionados no texto (ordem de aparicao)."""
    norm = _normalizar_txt(texto)
    achados = []
    for palavra, par in MOEDAS.items():
        if re.search(r"\b%s\b" % re.escape(palavra), norm) and par not in achados:
            achados.append(par)
    return achados


def eh_boato(texto):
    return _contem(_normalizar_txt(texto), MARCADORES_BOATO)


def classificar_regras(item):
    """(sentimento, motivo). sentimento: positivo|negativo|neutro.
    Regras simples e explicaveis; o LLM refina quando disponivel."""
    texto = "%s %s" % (item.get("titulo") or "", item.get("resumo") or "")
    norm = _normalizar_txt(texto)
    pos = sum(1 for p in POSITIVAS if p in norm)
    neg = sum(1 for n in NEGATIVAS if n in norm)
    if pos > neg:
        return "positivo", "regras: %d pista(s) positiva(s) x %d negativa(s)" % (pos, neg)
    if neg > pos:
        return "negativo", "regras: %d pista(s) negativa(s) x %d positiva(s)" % (neg, pos)
    return "neutro", "regras: sem pista clara (%d x %d)" % (pos, neg)

# ---------------------------------------------------------------------------
# Boato: probabilidade de virar fato + peso (regra dos 60%)
# ---------------------------------------------------------------------------

def _chave_boato(item):
    """Agrupa o mesmo boato em fontes diferentes: (par, 4 primeiras
    palavras significativas do titulo normalizado). Corroboracao = 2+
    fontes independentes com a mesma chave."""
    pares = moedas_no_texto("%s %s" % (item.get("titulo") or "",
                                       item.get("resumo") or ""))
    par = pares[0] if pares else None
    norm = _normalizar_txt(item.get("titulo") or "")
    palavras = [p for p in norm.split()
                if p not in ("o", "a", "os", "as", "de", "do", "da", "em",
                             "para", "que", "um", "uma", "e", "rumor", "boato")]
    return (par, " ".join(palavras[:4]))


def estimar_probabilidade_boato(item, n_fontes=1, fonte_confiavel=False,
                                calibracao=None):
    """(probabilidade 5..95, [evidencias]). O agente averigua sozinho:
    fontes, quem espalhou, corroboracao, historico, plausibilidade.
    Base 30; cada evidencia soma/subtrai e fica registrada no motivo.
    `calibracao` = dict de registrar_resultado_boato: com n>=10 na faixa,
    ajusta a base em ate +/-10 (aprender com acertos/erros)."""
    texto = "%s %s" % (item.get("titulo") or "", item.get("resumo") or "")
    norm = _normalizar_txt(texto)
    prob = 30
    evidencias = ["base 30"]
    if n_fontes >= 2:
        prob += 20
        evidencias.append("corroborado em %d fontes independentes (+20)" % n_fontes)
    if fonte_confiavel:
        prob += 15
        evidencias.append("fonte confiavel (+15)")
    else:
        prob -= 15
        evidencias.append("fonte nao confiavel/comunidade (-15)")
    if _contem(norm, EVIDENCIA_FONTE_PRIMARIA):
        prob += 10
        evidencias.append("cita fonte primaria/documento/insider (+10)")
    if _contem(norm, ALEGACAO_PLAUSIVEL):
        prob += 10
        evidencias.append("alegacao plausivel (transferencia/parceria/listagem) (+10)")
    if _contem(norm, ALEGACAO_IMPLAUSIVEL):
        prob -= 20
        evidencias.append("alegacao implausivel/promessa de ganho certo (-20)")
    if n_fontes < 2 and _contem(norm, ("talvez", "pode ser", "might", "could be")):
        prob -= 10
        evidencias.append("linguagem muito vaga, fonte unica (-10)")
    ajuste = _ajuste_calibracao(prob, calibracao)
    if ajuste:
        prob += ajuste
        evidencias.append("calibracao historica (%+d)" % ajuste)
    prob = max(5, min(95, int(prob)))
    return prob, evidencias


def _ajuste_calibracao(prob, calibracao):
    """+/-10 max, so com amostra minima (n>=10 na faixa): se a faixa
    ≥60% acertou pouco no passado, a base cai; se acertou muito, sobe.
    Sem historico suficiente, 0 (nunca inventa confianca)."""
    if not isinstance(calibracao, dict):
        return 0
    faixa = "acima60" if prob >= LIMIAR_BOATO_FATO else "ate60"
    por_faixa = calibracao.get("por_faixa") or {}
    banda = por_faixa.get(faixa) or {}
    n = banda.get("n") or 0
    acertos = banda.get("acertos") or 0
    if n < 10:
        return 0
    taxa = acertos / float(n)
    return max(-10, min(10, int(round((taxa - 0.5) * 20))))


def fator_peso(probabilidade, eh_boato_item):
    """Fator de peso no analista. Noticia confirmada: 1,0. Boato com
    p ≥ 60%: 1,0 (arrisca como fato). Boato com p < 60%: p/100
    (proporcional a probabilidade). O salto 59 -> 60 e a regra do Danilo."""
    if not eh_boato_item:
        return 1.0
    if probabilidade >= LIMIAR_BOATO_FATO:
        return 1.0
    return max(0.05, min(1.0, float(probabilidade) / 100.0))


def registrar_resultado_boato(b2_get, b2_existe, b2_put, boato_id, resultado):
    """Fecha um boato: resultado em confirmado|desmentido|expirado.
    Atualiza o boato e a calibracao (taxa de acerto por faixa) para o
    proximo calculo de probabilidade. Previsao 'vai virar fato' = p>=60:
    acerto = (p>=60 e confirmado) ou (p<60 e desmentido/expirado).
    Devolve True so quando o B2 confirmou a escrita."""
    if not boato_id or resultado not in ("confirmado", "desmentido", "expirado"):
        return False
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return False
    lista = dados.get("boatos")
    if not isinstance(lista, list):
        return False
    alvo = None
    for item in lista:
        if isinstance(item, dict) and item.get("id") == boato_id:
            alvo = item
            break
    if alvo is None:
        return False
    alvo["resultado"] = resultado
    alvo["resultado_ts"] = _para_ts(None)
    calib = dados.get("calibracao_boatos")
    if not isinstance(calib, dict):
        calib = {"n": 0, "acertos": 0,
                 "por_faixa": {"ate60": {"n": 0, "acertos": 0},
                               "acima60": {"n": 0, "acertos": 0}}}
        dados["calibracao_boatos"] = calib
    prob = alvo.get("probabilidade") or 0
    faixa = "acima60" if prob >= LIMIAR_BOATO_FATO else "ate60"
    previu_fato = prob >= LIMIAR_BOATO_FATO
    virou_fato = resultado == "confirmado"
    acerto = (previu_fato and virou_fato) or (not previu_fato and not virou_fato)
    calib["n"] = int(calib.get("n") or 0) + 1
    if acerto:
        calib["acertos"] = int(calib.get("acertos") or 0) + 1
    banda = calib["por_faixa"].setdefault(faixa, {"n": 0, "acertos": 0})
    banda["n"] = int(banda.get("n") or 0) + 1
    if acerto:
        banda["acertos"] = int(banda.get("acertos") or 0) + 1
    return _salvar_estudos(b2_put, dados)


# ---------------------------------------------------------------------------
# B2: carregar/salvar estudos_mercado.json (mesmo envelope da #83)
# ---------------------------------------------------------------------------

def carregar_estudos(b2_get, b2_existe):
    """(dados, erro): o dict inteiro de estudos_mercado.json (as outras
    chaves — cruzamentos, limiar — sao preservadas na escrita). Ausente
    -> ({}, False). Ilegivel/corrompido -> (None, True): quem chama NAO
    sobrescreve e tenta de novo depois (mesma regra da #79/#83)."""
    try:
        bruto = b2_get(ESTUDOS_CHAVE)
    except Exception:
        return None, True
    if bruto is None:
        try:
            existe = bool(b2_existe(ESTUDOS_CHAVE))
        except Exception:
            return None, True
        if existe:
            return None, True
        return {}, False
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return None, True
    if not isinstance(dados, dict):
        return None, True
    return dados, False


def _salvar_estudos(b2_put, dados):
    try:
        payload = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        return bool(b2_put(ESTUDOS_CHAVE, payload))
    except Exception:
        return False


def _podar_e_capar(dados, agora_ts):
    """Retencao ~30 dias + teto (200 noticias, 200 boatos). Boatos com
    resultado ja fechado sao podados junto com os antigos."""
    corte = agora_ts - RETENCAO_SEG
    for chave, teto in (("noticias", MAX_NOTICIAS), ("boatos", MAX_BOATOS)):
        lista = dados.get(chave)
        if not isinstance(lista, list):
            dados[chave] = []
            continue
        vivos = [i for i in lista
                 if isinstance(i, dict)
                 and (i.get("publicado_ts") or i.get("registrado_ts") or 0) >= corte]
        vivos.sort(key=lambda i: i.get("registrado_ts") or 0)
        dados[chave] = vivos[-teto:]


# ---------------------------------------------------------------------------
# Efeito no analista (o que a #83 faz com cruzamento, aqui com sentimento)
# ---------------------------------------------------------------------------

def efeito_sentimento(par, dados, agora=None):
    """(delta, motivo, detalhes). delta em -1/0/+1: soma por par os
    sinais recentes — noticia (6h) e boato (24h) — direcao x fator, e
    trava em +/-1. Delta 0 = sem sinal liquido. Nunca decide sozinho:
    a entrada continua exigindo score >= limiar + cadeia + veto."""
    agora_ts = _para_ts(agora)
    soma = 0.0
    detalhes = []
    for chave, janela in (("noticias", JANELA_NOTICIA_SEG),
                          ("boatos", JANELA_BOATO_SEG)):
        lista = (dados or {}).get(chave)
        if not isinstance(lista, list):
            continue
        for item in lista:
            if not isinstance(item, dict) or item.get("par") != par:
                continue
            ts = item.get("publicado_ts") or item.get("registrado_ts") or 0
            if agora_ts - int(ts) > janela:
                continue
            direcao = 1 if item.get("sentimento") == "positivo" else (
                -1 if item.get("sentimento") == "negativo" else 0)
            if not direcao:
                continue
            fator = float(item.get("fator_peso") or 0.0)
            soma += direcao * fator
            rotulo = "BOATO %d%%" % int(item.get("probabilidade") or 0) \
                if item.get("tipo") == "boato" else "noticia"
            detalhes.append(("%s %s (%s, %s)"
                             % (rotulo, item.get("sentimento"),
                                item.get("fonte") or "?",
                                item.get("titulo") or ""))[:120])
    soma = max(-2.0, min(2.0, soma))
    delta = 1 if soma >= 1.0 else (-1 if soma <= -1.0 else 0)
    motivo = ("sentimento %+d (soma ponderada %+.2f, %d sinal(is) recente(s))"
              % (delta, soma, len(detalhes)) if detalhes
              else "sem sinal de sentimento recente")
    return delta, motivo, detalhes


def linha_sentimento_prompt(par, dados, agora=None):
    """Linha somada ao prompt do LLM do analista (espelho de
    linha_cruzamento_prompt da #83). "" sem sinal — o prompt nao muda.
    Boato aparece com probabilidade e fonte; nunca como fato."""
    delta, motivo, detalhes = efeito_sentimento(par, dados, agora)
    if delta == 0 or not detalhes:
        return ""
    nome, simbolo = PARES.get(par, (par or "?", "?"))
    lado = "LONG" if delta > 0 else "SHORT"
    return ("📰 Sentimento %s: %s — ajuste %+d no score neste ciclo (%s). "
            "Fontes: %s."
            % (nome, lado, delta, motivo, " | ".join(detalhes[:3])))


def resumo_sentimento_24h(dados, agora=None):
    """Secao "📰 Sentimento — 24h" para o relatorio diario 08:18.
    So conta; nao decide nada."""
    agora_ts = _para_ts(agora)
    corte = agora_ts - 86400
    linhas = ["📰 Sentimento — 24h"]
    total_linhas = []
    for chave, rotulo in (("noticias", "noticias"), ("boatos", "boatos")):
        lista = (dados or {}).get(chave)
        if not isinstance(lista, list):
            continue
        recentes = [i for i in lista
                    if isinstance(i, dict)
                    and (i.get("registrado_ts") or 0) >= corte]
        pos = sum(1 for i in recentes if i.get("sentimento") == "positivo")
        neg = sum(1 for i in recentes if i.get("sentimento") == "negativo")
        neu = len(recentes) - pos - neg
        total_linhas.append("%s: %d (+%d/-%d/neutro %d)"
                            % (rotulo, len(recentes), pos, neg, neu))
        if chave == "boatos":
            acima = [i for i in recentes
                     if (i.get("probabilidade") or 0) >= LIMIAR_BOATO_FATO]
            total_linhas.append("  boatos ≥60%% (pesando como fato): %d"
                                % len(acima))
            for item in acima[:5]:
                total_linhas.append("  • %s — %s (p=%d%%, %s)"
                                    % (item.get("par") or "?",
                                       (item.get("titulo") or "")[:80],
                                       int(item.get("probabilidade") or 0),
                                       item.get("fonte") or "?"))
    calib = (dados or {}).get("calibracao_boatos") or {}
    n = calib.get("n") or 0
    if n:
        total_linhas.append("Calibracao boatos: %d fechados, %d acertos (%.0f%%)"
                            % (n, calib.get("acertos") or 0,
                               100.0 * (calib.get("acertos") or 0) / n))
    if not total_linhas:
        return "📰 Sentimento — 24h\nSem noticias/boatos nas ultimas 24h."
    return "\n".join([linhas[0]] + total_linhas)

# ---------------------------------------------------------------------------
# Analise em lotes com o LLM do Zeus (cadeia existente; regras = fallback)
# ---------------------------------------------------------------------------

def montar_prompt_lote(itens):
    """Um prompt compacto com ate LOTE_LLM_MAX_ITENS itens novos. Pede
    JSON por item: sentimento, moedas, boato?, probabilidade, motivo.
    O bot injeta o resultado na cadeia de LLMs que ja existe (NVIDIA ->
    groq -> gemini -> github -> cloudflare); nenhum LLM novo pago."""
    linhas = [
        "Classifique cada noticia/boato de cripto abaixo. Responda SOMENTE "
        "com JSON: uma lista com um objeto por item, nesta ordem, com as "
        "chaves i (numero), sentimento (positivo|negativo|neutro), moedas "
        "(lista com BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT — so as citadas), "
        "boato (true quando o texto especula algo nao confirmado, false "
        "quando e fato noticiado), probabilidade (0-100: chance de o boato "
        "virar fato; 0 quando nao e boato), motivo (curto, em pt-BR).",
        "Regras: sem moeda citada, moedas=[]. Boato SEMPRE marcado como "
        "boato, nunca como fato. Probabilidade com base em fonte, "
        "corroboracao e plausibilidade — nunca 0 ou 100 para boato.",
    ]
    for idx, item in enumerate(itens[:LOTE_LLM_MAX_ITENS]):
        linhas.append("%d. [%s] %s — %s"
                     % (idx, item.get("fonte") or "?",
                        (item.get("titulo") or "")[:160],
                        (item.get("resumo") or "")[:200]))
    return "\n".join(linhas)


def _extrair_json_lista(texto):
    """Extrai a primeira lista JSON do texto do LLM (tolerante a texto
    ao redor). None quando nao ha JSON valido."""
    if not texto or not isinstance(texto, str):
        return None
    inicio = texto.find("[")
    fim = texto.rfind("]")
    if inicio < 0 or fim <= inicio:
        return None
    try:
        dados = json.loads(texto[inicio:fim + 1])
    except Exception:
        return None
    return dados if isinstance(dados, list) else None


def analisar_lote_llm(fn_llm, itens):
    """(resultados, chamadas, falha). resultados: dict indice -> analise
    validada. chamadas: 0 ou 1 (no maximo 1 chamada por varredura).
    LLM ausente, com erro ou com JSON invalido -> ({}, 0, motivo):
    o chamador segue com as regras (fail-open)."""
    if not itens:
        return {}, 0, None
    lote = list(itens[:LOTE_LLM_MAX_ITENS])
    if fn_llm is None:
        return {}, 0, "llm_indisponivel"
    try:
        resposta = fn_llm(montar_prompt_lote(lote))
    except Exception as exc:
        return {}, 0, "llm_erro: %s" % exc
    dados = _extrair_json_lista(resposta)
    if dados is None:
        return {}, 0, "llm_json_invalido"
    resultados = {}
    for entrada in dados:
        if not isinstance(entrada, dict):
            continue
        idx = entrada.get("i")
        if not isinstance(idx, int) or idx < 0 or idx >= len(lote):
            continue
        sentimento = entrada.get("sentimento")
        if sentimento not in ("positivo", "negativo", "neutro"):
            continue
        moedas = [m for m in (entrada.get("moedas") or [])
                  if m in PARES]
        prob = entrada.get("probabilidade")
        try:
            prob = int(prob) if prob is not None else 0
        except (TypeError, ValueError):
            prob = 0
        resultados[idx] = {
            "sentimento": sentimento,
            "moedas": moedas,
            "boato": bool(entrada.get("boato")),
            "probabilidade": max(0, min(100, prob)),
            "motivo": str(entrada.get("motivo") or "llm")[:200],
        }
    if not resultados:
        return {}, 0, "llm_sem_resultado_valido"
    return resultados, 1, None


# ---------------------------------------------------------------------------
# Varredura periodica (o bot chama a cada ~20 min, 24h)
# ---------------------------------------------------------------------------

def varredura_sentimento(http_get, fn_llm, b2_get, b2_existe, b2_put,
                         agora=None):
    """Uma varredura: busca os feeds, classifica (LLM em lote para os
    itens novos/relevantes; regras como fallback), salva no B2.
    Devolve (resumo, erro). erro=True = B2 ilegivel (nada foi escrito).
    Falha de fonte ou de LLM vira entrada em resumo["falhas"] e a
    varredura segue — fail-open, o trader nunca trava por aqui."""
    agora_ts = _para_ts(agora)
    resumo = {"novas_noticias": 0, "novos_boatos": 0, "llm_chamadas": 0,
              "falhas": [], "fontes_ok": [], "fontes_falha": []}
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return resumo, True
    ja_vistos = set()
    for chave in ("noticias", "boatos"):
        lista = dados.get(chave)
        if isinstance(lista, list):
            for item in lista:
                if isinstance(item, dict):
                    ja_vistos.add(_chave_dedup(item))
    candidatos_llm = []
    novos_registros = []
    calib = dados.get("calibracao_boatos") if isinstance(
        dados.get("calibracao_boatos"), dict) else None
    http = http_get or http_get_padrao
    for fonte in FONTES:
        try:
            texto = http(fonte["url"])
            itens, erro_feed = parse_feed(texto, fonte["nome"])
        except Exception as exc:
            erro_feed = True
            itens = []
            resumo["falhas"].append("%s: %s" % (fonte["nome"], exc))
        if erro_feed:
            resumo["fontes_falha"].append(fonte["nome"])
            resumo["falhas"].append("%s: feed ilegivel/fora do ar"
                                    % fonte["nome"])
            continue
        resumo["fontes_ok"].append(fonte["nome"])
        for bruto in itens:
            item = {"titulo": bruto.get("titulo") or "",
                    "url": bruto.get("url") or "",
                    "resumo": bruto.get("resumo") or "",
                    "fonte": fonte["nome"],
                    "publicado_ts": bruto.get("publicado_ts") or agora_ts}
            if _chave_dedup(item) in ja_vistos:
                continue
            ja_vistos.add(_chave_dedup(item))
            texto_item = "%s %s" % (item["titulo"], item["resumo"])
            pares = moedas_no_texto(texto_item)
            item["par"] = pares[0] if pares else None
            item["eh_boato_candidato"] = eh_boato(texto_item)
            # So vai para o LLM o que e relevante: tem moeda do trader
            # ou e candidato a boato. O resto classifica por regras.
            if pares or item["eh_boato_candidato"]:
                candidatos_llm.append(item)
            else:
                sentimento, motivo = classificar_regras(item)
                item.update({"tipo": "noticia", "sentimento": sentimento,
                             "motivo": motivo, "probabilidade": 0,
                             "fator_peso": 1.0 if sentimento != "neutro" else 0.0,
                             "registrado_ts": agora_ts,
                             "id": "NOT-%d-%d" % (agora_ts, len(novos_registros))})
                novos_registros.append(item)
    # Lote unico de LLM (no maximo 1 chamada por varredura).
    resultados_llm, chamadas, falha_llm = analisar_lote_llm(
        fn_llm, candidatos_llm)
    resumo["llm_chamadas"] = chamadas
    if falha_llm:
        resumo["falhas"].append(falha_llm)
    # Corroboracao de boatos: mesma chave em 2+ fontes.
    chaves_boato = {}
    for item in candidatos_llm:
        if item["eh_boato_candidato"]:
            chave = _chave_boato(item)
            chaves_boato.setdefault(chave, set()).add(item["fonte"])
    for idx, item in enumerate(candidatos_llm):
        analise = resultados_llm.get(idx)
        if analise is not None:
            sentimento = analise["sentimento"]
            motivo = "llm: %s" % analise["motivo"]
            eh_boato_item = analise["boato"]
            pares = analise["moedas"] or (
                [item["par"]] if item["par"] else [])
            prob_llm = analise["probabilidade"]
        else:
            sentimento, motivo = classificar_regras(item)
            motivo = "regras (sem LLM): " + motivo
            eh_boato_item = item["eh_boato_candidato"]
            pares = [item["par"]] if item["par"] else []
            prob_llm = None
        n_fontes = len(chaves_boato.get(_chave_boato(item), {item["fonte"]}))
        if eh_boato_item:
            prob, evidencias = estimar_probabilidade_boato(
                item, n_fontes=n_fontes,
                fonte_confiavel=any(f["nome"] == item["fonte"]
                                    and f.get("confiavel")
                                    for f in FONTES),
                calibracao=calib)
            if prob_llm:  # LLM opinou: media simples, registrada
                prob = max(5, min(95, int(round((prob + prob_llm) / 2.0))))
                evidencias.append("llm estimou %d%% (media com regras)" % prob_llm)
            item.update({"tipo": "boato", "sentimento": sentimento,
                         "motivo": motivo + "; " + "; ".join(evidencias),
                         "probabilidade": prob,
                         "fator_peso": fator_peso(prob, True),
                         "fontes_n": n_fontes,
                         "registrado_ts": agora_ts,
                         "id": "BOATO-%d-%d" % (agora_ts, idx)})
        else:
            item.update({"tipo": "noticia", "sentimento": sentimento,
                         "motivo": motivo, "probabilidade": 0,
                         "fator_peso": 1.0 if sentimento != "neutro" else 0.0,
                         "registrado_ts": agora_ts,
                         "id": "NOT-%d-%d" % (agora_ts, idx)})
        item["par"] = pares[0] if pares else None
        novos_registros.append(item)
    for item in novos_registros:
        chave = "boatos" if item.get("tipo") == "boato" else "noticias"
        lista = dados.get(chave)
        if not isinstance(lista, list):
            lista = []
            dados[chave] = lista
        lista.append(_sem_chaves_privadas(item))
        if chave == "boatos":
            resumo["novos_boatos"] += 1
        else:
            resumo["novas_noticias"] += 1
    _podar_e_capar(dados, agora_ts)
    if not _salvar_estudos(b2_put, dados):
        return resumo, True
    return resumo, False


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_sentimento.py)
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import unittest

    AGORA = datetime(2026, 12, 8, 10, 0, tzinfo=BRASILIA)
    AGORA_TS = int(AGORA.timestamp())

    FEED_CT = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>CoinTelegraph</title>
<item><title>Bitcoin ETFs see $214M inflows as Fidelity leads</title>
<link>https://cointelegraph.com/news/etf-inflows</link>
<description>US Bitcoin ETFs took in a net $214 million.</description>
<pubDate>Mon, 08 Dec 2026 08:31:57 +0000</pubDate></item>
<item><title>Sources say Messi may join club with fan token, rumor grows</title>
<link>https://cointelegraph.com/news/messi-rumor</link>
<description>Sources say the star reportedly could sign next month.</description>
<pubDate>Mon, 08 Dec 2026 09:00:00 +0000</pubDate></item>
<item><title>Crypto hacks nearly triple as AI reshapes the hunt</title>
<link>https://cointelegraph.com/news/hacks-triple</link>
<description>Immunefi confirmed 37 critical security flaws.</description>
<pubDate>Mon, 08 Dec 2026 07:00:00 +0000</pubDate></item>
</channel></rss>"""

    FEED_BINANCE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Binance Blog</title>
<item><title>Binance Expands Stock Trading Access</title>
<link>https://www.binance.com/en/blog/stocks</link>
<description>Binance is expanding access to global markets.</description>
<pubDate>Mon, 01 Dec 2026 10:00:00 +0000</pubDate></item>
</channel></rss>"""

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

    def _http_ok(url):
        if "cointelegraph" in url:
            return FEED_CT
        if "binance" in url:
            return FEED_BINANCE
        raise IOError("fonte fora do ar (mock)")

    def _llm_ok(prompt):
        return ('[{"i": 0, "sentimento": "positivo", "moedas": ["BTCUSDT"], '
                '"boato": false, "probabilidade": 0, '
                '"motivo": "entrada liquida em ETF"}, '
                '{"i": 1, "sentimento": "positivo", "moedas": [], '
                '"boato": true, "probabilidade": 80, '
                '"motivo": "fontes citadas, plausivel"}, '
                '{"i": 2, "sentimento": "negativo", "moedas": [], '
                '"boato": false, "probabilidade": 0, '
                '"motivo": "exploits em alta"}]')

    class TestSentimento(unittest.TestCase):
        # -- parse de feed --
        def test_parse_rss_ok(self):
            itens, erro = parse_feed(FEED_CT, "CoinTelegraph")
            self.assertFalse(erro)
            self.assertEqual(len(itens), 3)
            self.assertIn("Bitcoin", itens[0]["titulo"])
            self.assertTrue(itens[0]["url"].startswith("https://"))
            self.assertIsNotNone(itens[0]["publicado_ts"])

        def test_parse_feed_invalido(self):
            itens, erro = parse_feed("<rss><item><titulo>quebrado", "X")
            self.assertTrue(erro)
            self.assertEqual(itens, [])

        def test_parse_feed_vazio(self):
            itens, erro = parse_feed("", "X")
            self.assertTrue(erro)

        # -- classificacao por regras --
        def test_regras_positiva_negativa_neutra(self):
            s, _ = classificar_regras(
                {"titulo": "Bitcoin ETFs see inflows", "resumo": ""})
            self.assertEqual(s, "positivo")
            s, _ = classificar_regras(
                {"titulo": "Crypto hacks triple exploit", "resumo": ""})
            self.assertEqual(s, "negativo")
            s, _ = classificar_regras(
                {"titulo": "Agenda da semana", "resumo": "nada de novo"})
            self.assertEqual(s, "neutro")

        def test_moedas_no_texto(self):
            self.assertEqual(moedas_no_texto("Bitcoin sobe e Ethereum cai"),
                             ["BTCUSDT", "ETHUSDT"])
            self.assertEqual(moedas_no_texto("nada aqui"), [])
            self.assertEqual(moedas_no_texto("o bnb lateral"), ["BNBUSDT"])

        def test_eh_boato(self):
            self.assertTrue(eh_boato("Sources say Messi may join the club"))
            self.assertTrue(eh_boato("Boato: listagem na Binance"))
            self.assertFalse(eh_boato("Bitcoin ETFs see $214M inflows"))

        # -- boato: probabilidade e regra dos 60% --
        def test_probabilidade_corroborado_acima_60(self):
            item = {"titulo": "Sources say Messi may join club",
                    "resumo": "documento interno citado por insider"}
            prob, evid = estimar_probabilidade_boato(
                item, n_fontes=2, fonte_confiavel=True)
            self.assertGreater(prob, 60)
            self.assertTrue(any("corroborado" in e for e in evid))
            self.assertEqual(fator_peso(prob, True), 1.0)

        def test_probabilidade_fonte_unica_fraca_abaixo_60(self):
            item = {"titulo": "Talvez o token suba, pode ser",
                    "resumo": "ninguem sabe"}
            prob, _evid = estimar_probabilidade_boato(
                item, n_fontes=1, fonte_confiavel=False)
            self.assertLessEqual(prob, 60)
            self.assertAlmostEqual(fator_peso(prob, True), prob / 100.0)

        def test_regra_60_limite(self):
            self.assertEqual(fator_peso(61, True), 1.0)
            self.assertEqual(fator_peso(60, True), 1.0)
            self.assertAlmostEqual(fator_peso(59, True), 0.59)
            self.assertEqual(fator_peso(90, False), 1.0)

        def test_probabilidade_nunca_0_ou_100(self):
            item = {"titulo": "x", "resumo": "y"}
            for nf in (1, 5):
                for conf in (True, False):
                    prob, _ = estimar_probabilidade_boato(
                        item, n_fontes=nf, fonte_confiavel=conf)
                    self.assertGreaterEqual(prob, 5)
                    self.assertLessEqual(prob, 95)

        # -- efeito no analista --
        def test_efeito_sentimento_noticia(self):
            dados = {"noticias": [
                {"par": "BTCUSDT", "tipo": "noticia",
                 "sentimento": "positivo", "fator_peso": 1.0,
                 "fonte": "CoinTelegraph", "titulo": "ETF inflows",
                 "publicado_ts": AGORA_TS - 3600}],
                "boatos": []}
            delta, motivo, _d = efeito_sentimento("BTCUSDT", dados, AGORA)
            self.assertEqual(delta, 1)
            self.assertIn("soma ponderada", motivo)
            linha = linha_sentimento_prompt("BTCUSDT", dados, AGORA)
            self.assertIn("Sentimento", linha)
            self.assertIn("CoinTelegraph", linha)

        def test_efeito_boato_acima_60_pesa_como_fato(self):
            dados = {"noticias": [], "boatos": [
                {"par": "BTCUSDT", "tipo": "boato", "sentimento": "positivo",
                 "probabilidade": 75, "fator_peso": 1.0,
                 "fonte": "CoinTelegraph", "titulo": "rumor de ETF",
                 "publicado_ts": AGORA_TS - 3600}]}
            delta, _m, _d = efeito_sentimento("BTCUSDT", dados, AGORA)
            self.assertEqual(delta, 1)
            linha = linha_sentimento_prompt("BTCUSDT", dados, AGORA)
            self.assertIn("75%", linha)

        def test_efeito_boato_fraco_nao_decide_sozinho(self):
            dados = {"noticias": [], "boatos": [
                {"par": "BTCUSDT", "tipo": "boato", "sentimento": "positivo",
                 "probabilidade": 30, "fator_peso": 0.30,
                 "fonte": "Reddit", "titulo": "talvez suba",
                 "publicado_ts": AGORA_TS - 3600}]}
            delta, _m, _d = efeito_sentimento("BTCUSDT", dados, AGORA)
            self.assertEqual(delta, 0)

        def test_efeito_trava_em_1_e_sem_sinal(self):
            dados = {"noticias": [
                {"par": "ETHUSDT", "tipo": "noticia",
                 "sentimento": "negativo", "fator_peso": 1.0,
                 "fonte": "X", "titulo": "hack", "publicado_ts": AGORA_TS},
                {"par": "ETHUSDT", "tipo": "noticia",
                 "sentimento": "negativo", "fator_peso": 1.0,
                 "fonte": "Y", "titulo": "outflow", "publicado_ts": AGORA_TS}],
                "boatos": []}
            delta, _m, _d = efeito_sentimento("ETHUSDT", dados, AGORA)
            self.assertEqual(delta, -1)  # trava em -1, nunca -2
            self.assertEqual(efeito_sentimento("SOLUSDT", dados, AGORA)[0], 0)
            self.assertEqual(linha_sentimento_prompt("SOLUSDT", dados, AGORA), "")

        def test_efeito_janela_expira(self):
            dados = {"noticias": [
                {"par": "BTCUSDT", "tipo": "noticia",
                 "sentimento": "positivo", "fator_peso": 1.0,
                 "fonte": "X", "titulo": "velha",
                 "publicado_ts": AGORA_TS - 7 * 3600}], "boatos": []}
            self.assertEqual(efeito_sentimento("BTCUSDT", dados, AGORA)[0], 0)

        # -- B2: envelope compartilhado com a #83 --
        def test_b2_preserva_outras_chaves(self):
            b2 = _B2Fake({ESTUDOS_CHAVE: json.dumps(
                {"cruzamentos": [{"id": "CRUZ-1"}],
                 "noticias": []}).encode()})
            dados, erro = carregar_estudos(b2.get, b2.existe)
            self.assertFalse(erro)
            self.assertEqual(dados["cruzamentos"][0]["id"], "CRUZ-1")
            dados["noticias"].append({"id": "NOT-1"})
            self.assertTrue(_salvar_estudos(b2.put, dados))
            dados2, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(dados2["cruzamentos"][0]["id"], "CRUZ-1")
            self.assertEqual(dados2["noticias"][0]["id"], "NOT-1")

        def test_b2_ilegivel_nao_vira_ausente(self):
            b2 = _B2Fake({ESTUDOS_CHAVE: b"{json quebrado"},
                         falhar_leitura=False)
            _dados, erro = carregar_estudos(b2.get, b2.existe)
            self.assertTrue(erro)
            b2b = _B2Fake(falhar_leitura=True)
            _dados, erro = carregar_estudos(b2b.get, b2b.existe)
            self.assertTrue(erro)
            b2c = _B2Fake()
            dados, erro = carregar_estudos(b2c.get, b2c.existe)
            self.assertFalse(erro)
            self.assertEqual(dados, {})

        # -- LLM em lote --
        def test_llm_lote_ok_e_uma_chamada(self):
            itens = [{"titulo": "t1", "resumo": "", "fonte": "CT"},
                     {"titulo": "t2", "resumo": "", "fonte": "CT"}]
            res, chamadas, falha = analisar_lote_llm(_llm_ok, itens)
            self.assertEqual(chamadas, 1)
            self.assertIsNone(falha)
            self.assertEqual(res[0]["sentimento"], "positivo")
            self.assertTrue(res[1]["boato"])

        def test_llm_falha_fail_open(self):
            def _llm_ruim(_prompt):
                raise RuntimeError("429 rate limit (mock)")
            res, chamadas, falha = analisar_lote_llm(
                _llm_ruim, [{"titulo": "t", "resumo": "", "fonte": "CT"}])
            self.assertEqual((res, chamadas), ({}, 0))
            self.assertIn("llm_erro", falha)
            res, chamadas, falha = analisar_lote_llm(
                lambda _p: "nao e json", [{"titulo": "t", "resumo": "", "fonte": "CT"}])
            self.assertEqual(chamadas, 0)
            self.assertEqual(falha, "llm_json_invalido")
            res, chamadas, falha = analisar_lote_llm(
                None, [{"titulo": "t", "resumo": "", "fonte": "CT"}])
            self.assertEqual((chamadas, falha), (0, "llm_indisponivel"))

        def test_llm_lote_vazio_zero_chamadas(self):
            res, chamadas, falha = analisar_lote_llm(_llm_ok, [])
            self.assertEqual((res, chamadas, falha), ({}, 0, None))

        def test_prompt_lote_limita_10(self):
            itens = [{"titulo": "t%d" % i, "resumo": "", "fonte": "CT"}
                     for i in range(25)]
            prompt = montar_prompt_lote(itens)
            self.assertIn("9. [CT] t9", prompt)
            self.assertNotIn("10. [CT] t10", prompt)
            self.assertIn("boato", prompt)

        # -- varredura completa --
        def test_varredura_completa(self):
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(
                _http_ok, _llm_ok, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            self.assertEqual(resumo["llm_chamadas"], 1)
            self.assertEqual(resumo["novas_noticias"], 3)
            self.assertEqual(resumo["novos_boatos"], 1)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(dados["cruzamentos"] if "cruzamentos" in dados else [], [])
            boato = dados["boatos"][0]
            self.assertEqual(boato["tipo"], "boato")
            self.assertGreater(boato["probabilidade"], 0)
            self.assertIn("fonte", boato)
            self.assertIn("url", boato)
            # segunda varredura: dedup — nada novo, LLM nao e chamado
            resumo2, erro2 = varredura_sentimento(
                _http_ok, _llm_ok, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro2)
            self.assertEqual(resumo2["novas_noticias"], 0)
            self.assertEqual(resumo2["novos_boatos"], 0)
            self.assertEqual(resumo2["llm_chamadas"], 0)

        def test_varredura_fonte_fora_do_ar_fail_open(self):
            def _http_falha(_url):
                raise IOError("fonte fora do ar (mock)")
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(
                _http_falha, _llm_ok, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            self.assertEqual(resumo["novas_noticias"], 0)
            self.assertTrue(resumo["falhas"])
            self.assertEqual(len(resumo["fontes_ok"]), 0)

        def test_varredura_sem_llm_usa_regras(self):
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(
                _http_ok, None, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            self.assertEqual(resumo["llm_chamadas"], 0)
            self.assertIn("llm_indisponivel", resumo["falhas"])
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados["boatos"]), 1)
            self.assertEqual(len(dados["noticias"]), 3)

        def test_varredura_b2_ilegivel_nao_escreve(self):
            b2 = _B2Fake({ESTUDOS_CHAVE: b"{quebrado"})
            resumo, erro = varredura_sentimento(
                _http_ok, _llm_ok, b2.get, b2.existe, b2.put, AGORA)
            self.assertTrue(erro)
            self.assertEqual(b2.arquivos[ESTUDOS_CHAVE], b"{quebrado")

        # -- retencao / teto --
        def test_podar_retencao_e_teto(self):
            dados = {"noticias": [
                {"id": "velha", "registrado_ts": AGORA_TS - 40 * 86400,
                 "publicado_ts": AGORA_TS - 40 * 86400},
                {"id": "nova", "registrado_ts": AGORA_TS,
                 "publicado_ts": AGORA_TS}],
                "boatos": []}
            _podar_e_capar(dados, AGORA_TS)
            self.assertEqual([i["id"] for i in dados["noticias"]], ["nova"])
            dados["noticias"] = [
                {"id": "n%d" % i, "registrado_ts": AGORA_TS,
                 "publicado_ts": AGORA_TS} for i in range(250)]
            _podar_e_capar(dados, AGORA_TS)
            self.assertEqual(len(dados["noticias"]), MAX_NOTICIAS)

        # -- calibracao de boatos --
        def test_registrar_resultado_e_calibracao(self):
            b2 = _B2Fake()
            varredura_sentimento(_http_ok, _llm_ok, b2.get, b2.existe,
                                 b2.put, AGORA)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            boato_id = dados["boatos"][0]["id"]
            prob = dados["boatos"][0]["probabilidade"]
            self.assertTrue(registrar_resultado_boato(
                b2.get, b2.existe, b2.put, boato_id, "confirmado"))
            dados2, _ = carregar_estudos(b2.get, b2.existe)
            calib = dados2["calibracao_boatos"]
            self.assertEqual(calib["n"], 1)
            esperado = 1 if prob >= 60 else 0
            self.assertEqual(calib["acertos"], esperado)
            self.assertFalse(registrar_resultado_boato(
                b2.get, b2.existe, b2.put, "BOATO-inexistente", "confirmado"))
            self.assertFalse(registrar_resultado_boato(
                b2.get, b2.existe, b2.put, boato_id, "talvez"))

        def test_ajuste_calibracao_so_com_amostra(self):
            item = {"titulo": "Sources say x", "resumo": "documento"}
            prob_sem, _ = estimar_probabilidade_boato(item, n_fontes=2,
                                                      fonte_confiavel=True)
            calib = {"n": 12, "acertos": 11,
                     "por_faixa": {"acima60": {"n": 12, "acertos": 11},
                                   "ate60": {"n": 0, "acertos": 0}}}
            prob_com, evid = estimar_probabilidade_boato(
                item, n_fontes=2, fonte_confiavel=True, calibracao=calib)
            self.assertGreater(prob_com, prob_sem)
            self.assertTrue(any("calibracao" in e for e in evid))
            calib_pouco = {"n": 3, "acertos": 3,
                           "por_faixa": {"acima60": {"n": 3, "acertos": 3},
                                         "ate60": {"n": 0, "acertos": 0}}}
            prob_pouco, _ = estimar_probabilidade_boato(
                item, n_fontes=2, fonte_confiavel=True,
                calibracao=calib_pouco)
            self.assertEqual(prob_pouco, prob_sem)

        # -- resumo 24h --
        def test_resumo_24h(self):
            dados = {"noticias": [
                {"par": "BTCUSDT", "sentimento": "positivo",
                 "registrado_ts": AGORA_TS - 3600}],
                "boatos": [
                {"par": "BTCUSDT", "sentimento": "positivo",
                 "probabilidade": 75, "titulo": "rumor de ETF",
                 "fonte": "CoinTelegraph", "registrado_ts": AGORA_TS - 1800}],
                "calibracao_boatos": {"n": 4, "acertos": 3,
                                      "por_faixa": {}}}
            texto = resumo_sentimento_24h(dados, AGORA)
            self.assertIn("Sentimento", texto)
            self.assertIn("boatos ≥60%", texto)
            self.assertIn("Calibracao boatos: 4 fechados, 3 acertos", texto)
            self.assertIn("Sem noticias",
                          resumo_sentimento_24h({}, AGORA))

    suite = unittest.TestLoader().loadTestsFromTestCase(TestSentimento)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
