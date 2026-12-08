"""
ZEUS :: CAMINHOS APRENDIDOS (fontes diretas)
============================================

Quando o Zeus responde uma pergunta buscando na web, ele APRENDE o caminho:
o tema da pergunta -> a melhor URL-fonte + como extrair o dado. Na proxima
pergunta do mesmo tema, ele tenta a fonte registrada PRIMEIRO (fetch direto,
sem LLM e sem busca no Google). Se o fetch falhar, o dado vier vazio ou a
fonte sumir, cai de volta para a busca normal + LLM e marca a fonte como
suspeita (nunca apaga sozinho sem evidencia repetida).

O registro e PREFERENCIA DE ROTA, nao fato: guarda so o caminho (URL +
extrator) e contadores. O VALOR nunca e guardado — a resposta e sempre
buscada ao vivo. Por isso o registro e automatico e NAO passa pelo portao
SALVAR/DESCARTAR do Danilo; o que e conteudo importante continua exigindo
o portao (o aprendizado de fatos vive em memoria/fatos.json e os
candidatos em memoria/pendentes.json — este modulo nunca escreve la).

REGRA DURA (correcao das divergencias D1-D4, 2026-12-07): so se aprende
uma fonte cuja extracao funcione AO VIVO. aprender() faz fetch real da
URL candidata e so grava o registro se o dado sair da pagina. Uma fonte
que nao extrai (SPA sem JS, HTTP 403, manchete sem cotacao ao vivo)
nunca entra em memoria/fontes.json — e uma fonte desativada por falhas
nunca volta por reaprender enquanto continuar sem extrair: o ciclo
desativar -> reaprender -> falhar nao existe mais.

Para moeda, a fonte canonica e a API PTAX do Banco Central (Olinda):
dado ESTRUTURADO em JSON, nao HTML de portal. aprender() tenta a PTAX
primeiro (dolar, euro e libra); so cai para as URLs da busca quando a
PTAX nao responde. O extrator de moeda exige contexto de cotacao ao
vivo (marcador de cotacao perto do valor, nunca o primeiro R$ solto) e
rejeita manchete (linhas de noticia: "fecha em alta", "beira os",
"Selic", "fechou", "maxima/minima"...). Como segunda defesa, um valor
de moeda extraido de HTML e conferido com a PTAX quando ela responde:
se destoar mais de 10% da cotacao oficial, e tratado como falha, nao
como resposta.

Contrato de B2 (injecao, igual a zeus_curiosidade.py):
  b2_get(chave) -> bytes
      FileNotFoundError quando a chave nao existe (comeca vazio);
      qualquer outra excecao = leitura falhou de verdade (nao tenta,
      nao aprende, nao sobrescreve — nunca confundir com "ausente").
  b2_put(chave, dados: bytes, ctype="application/json") -> None
      Levanta excecao quando a gravacao falha.
  fetch(url) -> str (texto da pagina, ja decodificado)
      Padrao: urllib com UA de navegador, timeout curto, teto de tamanho.
      Levanta excecao quando nao consegue buscar.

So biblioteca padrao. Nao importa Streamlit, requests nem nenhum modulo
do Zeus: app.py e bot_telegram_loop.py importam este arquivo com
try/except tolerante.
"""

import html as _html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

FONTES_KEY = "memoria/fontes.json"
FONTES_VERSAO = 1

# Apos N falhas CONSECUTIVAS a fonte e desativada (ativo=False).
# Nunca apagada sozinha: o Danilo pode ver (comando "fontes") e apagar
# ("esquecer fonte ...") quando quiser. Reaprender a mesma URL zera as
# falhas e reativa.
MAX_FALHAS_CONSECUTIVAS = 3

_TIMEOUT_FETCH_SEG = 8
_MAX_HTML_BYTES = 300_000
_ESCORE_MINIMO_APRENDER = 30

_UA = {"User-Agent": "Mozilla/5.0 (Zeus/3.0)"}


# ======================================================================
# Normalizacao e deteccao de tema
# ======================================================================
def _norm(txt):
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _agora_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Moedas com cotacao em R$ (o extrator "moeda" procura R$ perto da
# palavra da moeda). Sem cripto aqui: bitcoin & cia. sao tema do trader
# e nunca devem cair neste atalho.
_MOEDAS = {
    "dolar": ("dolar", "dólar", "usd"),
    "euro": ("euro", "eur"),
    "libra": ("libra", "gbp"),
}

_MOEDA_ROTULOS = {"dolar": "Dólar", "euro": "Euro", "libra": "Libra"}

# Palavras que indicam pedido do VALOR (e nao, por ex., "o que e dolar").
_MOEDA_GATILHOS = {
    "valor", "preco", "cotacao", "quanto", "hoje", "agora", "atual",
    "esta", "ta", "subiu", "caiu", "consulta", "consultar", "ver",
}

_CLIMA_GATILHOS = {"clima", "tempo", "previsao", "temperatura"}

# Palavras que encerram o nome da cidade ("clima de ipatinga hoje" ->
# cidade "ipatinga"; "tempo em sao paulo agora" -> "sao paulo").
_CLIMA_FIM_CIDADE = {
    "hoje", "agora", "amanha", "ontem", "ai", "por", "para", "pra", "pro",
    "favor", "pf",
    "ta", "esta", "vai", "fica", "como", "qual", "quando", "sera",
    "sera?", "depois", "essa", "semana", "fim", "proximo", "proxima",
}

# Temas que nunca sao atalho de fonte (o trader e o Spotify tem o
# caminho deles; uma pergunta de trade nao pode virar "fonte de dolar").
_BLOQUEIO_TEMA = {
    "trade", "trader", "binance", "bitcoin", "btc", "ethereum", "eth",
    "comprar", "compra", "vender", "venda", "ordem", "posicao",
    "spotify", "toca", "tocar", "musica", "playlist", "volume", "som",
    "pausa", "pausar", "pula", "pular", "proxima", "anterior",
    "saldo", "ganhos", "perdas", "lucro", "prejuizo",
}


def detectar_tema(pergunta):
    """Devolve o tema da pergunta ou None.

    {"tema": "moeda"|"clima", "alvo": "dolar"|"ipatinga",
     "rotulo": "Dólar"|"Ipatinga", "chave": "moeda:dolar"|"clima:ipatinga"}
    ou None quando nao e um tema de fonte direta.
    """
    if not (pergunta or "").strip():
        return None
    norm = _norm(pergunta)
    toks = set(norm.split())
    if toks & _BLOQUEIO_TEMA:
        return None
    # Moeda: palavra da moeda + gatilho de valor.
    for alvo, palavras in _MOEDAS.items():
        if toks & set(palavras):
            if toks & _MOEDA_GATILHOS:
                return {
                    "tema": "moeda",
                    "alvo": alvo,
                    "rotulo": _MOEDA_ROTULOS[alvo],
                    "chave": "moeda:%s" % alvo,
                }
            return None
    # Clima: gatilho + cidade (1 a 3 palavras depois do gatilho ou da
    # preposicao). Sem cidade nao ha fonte estavel para aprender.
    # "tempo" sozinho e ambiguo ("quanto tempo leva..."): sem outro
    # termo de clima, so vale com preposicao antes da cidade
    # ("tempo em sao paulo").
    if toks & _CLIMA_GATILHOS:
        cidade, via_prep = _extrair_cidade(norm)
        if cidade:
            so_tempo = (toks & _CLIMA_GATILHOS) == {"tempo"}
            if not so_tempo or via_prep or toks & _CLIMA_CONTEXTO:
                return {
                    "tema": "clima",
                    "alvo": cidade,
                    "rotulo": " ".join(p.title() for p in cidade.split()),
                    "chave": "clima:%s" % cidade,
                }
    return None


_CLIMA_CONTEXTO = {
    "clima", "previsao", "temperatura", "chuva", "chuvoso", "sol",
    "nublado", "graus", "frio", "calor", "vento", "neblina",
}


def _extrair_cidade(norm):
    """Cidade apos o gatilho de clima ("clima de ipatinga",
    "tempo em sao paulo", "previsao do tempo em ipatinga").
    Devolve (cidade, via_preposicao)."""
    palavras = norm.split()
    for i, w in enumerate(palavras):
        if w in _CLIMA_GATILHOS:
            resto = palavras[i + 1:]
            via_prep = False
            # Pula preposicao/artigo, a palavra "tempo" ("previsao do
            # tempo em ...") e marcadores de tempo ("hoje", "agora").
            while resto and resto[0] in (
                "de", "do", "da", "dos", "das", "em", "no", "na", "nos",
                "nas", "para", "pro", "pra", "o", "a", "os", "as",
                "tempo", "hoje", "agora", "amanha",
            ):
                if resto[0] in (
                    "de", "do", "da", "dos", "das", "em", "no", "na",
                    "nos", "nas", "para", "pro", "pra",
                ):
                    via_prep = True
                resto = resto[1:]
            cidade, conteudo = [], 0
            for j, w2 in enumerate(resto):
                if w2 in _CLIMA_FIM_CIDADE or conteudo >= 3:
                    break
                if w2 in ("de", "do", "da", "dos", "das"):
                    # Conector dentro do nome ("rio de janeiro"): so
                    # vale se vier outra palavra de cidade depois.
                    if j + 1 < len(resto) and resto[j + 1] not in _CLIMA_FIM_CIDADE:
                        cidade.append(w2)
                    continue
                cidade.append(w2)
                conteudo += 1
            if cidade:
                return " ".join(cidade), via_prep
    return None, False


# ======================================================================
# Leitura / gravacao da memoria de fontes (B2)
# ======================================================================
def _estrutura_vazia():
    return {"versao": FONTES_VERSAO, "fontes": []}


def _normalizar_dados(dados):
    """Aceita o formato atual (dict com "fontes") e o legado defensivo
    (lista solta). Qualquer outra coisa vira estrutura vazia."""
    if isinstance(dados, dict) and isinstance(dados.get("fontes"), list):
        return dados
    if isinstance(dados, list):
        return {"versao": FONTES_VERSAO, "fontes": dados}
    return _estrutura_vazia()


def carregar(b2_get):
    """Le memoria/fontes.json. Devolve dict (vazio se a chave nao existe)
    ou None quando a leitura falhou de verdade (B2 fora, JSON
    corrompido). None NUNCA vira "sem fontes": quem chama deve desistir
    de tentar/aprender nessa pergunta, sem sobrescrever nada."""
    try:
        raw = b2_get(FONTES_KEY)
    except FileNotFoundError:
        return _estrutura_vazia()
    except Exception:
        return None
    try:
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8")
        return _normalizar_dados(json.loads(raw))
    except Exception:
        return None


def _salvar(b2_put, dados):
    b2_put(
        FONTES_KEY,
        json.dumps(dados, ensure_ascii=False, indent=1).encode("utf-8"),
        "application/json",
    )


def _buscar_registro(dados, chave):
    for f in dados.get("fontes", []):
        if isinstance(f, dict) and f.get("chave") == chave:
            return f
    return None


# ======================================================================
# Escolha da URL-fonte a partir do texto da busca
# ======================================================================
# Hosts preferidos do tema (a escolha final passa pela validacao ao
# vivo em aprender(): so aprende quem extrai de verdade). FORA da lista
# de moeda, de proposito (correcao D1/D2/D4):
#   - bcb.gov.br (pagina fechamentodolar): casco de SPA Angular, zero
#     R$ no HTML sem JS — a autoridade do dolar agora e a API PTAX
#     (dado estruturado, ver _url_ptax), nao a pagina.
#   - investing.com: HTTP 403 ao fetch do modulo — falha sempre.
#   - melhorcambio.com: valores renderizados por JS, zero R$ no HTML.
# A lista abaixo so tem hosts que ja extrairam ao vivo (dolarhoje,
# remessaonline) ou portais cujo widget pode extrair (infomoney, uol,
# g1) — sempre com a validacao ao vivo como gate final.
_HOSTS_PREFERIDOS = {
    "moeda": (
        "infomoney", "uol.com.br", "g1.globo.com", "dolarhoje",
        "remessaonline", "wise.com", "economia.uol",
    ),
    "clima": (
        "climatempo.com.br", "tempo.com", "meteored", "accuweather",
        "weather.com", "inmet.gov.br", "windguru", "meteoblue",
        "tempoagora", "clima.com",
    ),
}

# Fonte oficial do tema (desempate a favor da autoridade: o INMET para
# o clima). Para moeda nao ha autoridade por URL de busca: a autoridade
# e a API PTAX, que aprender() tenta antes das URLs da busca.
_HOSTS_AUTORIDADE = {
    "moeda": (),
    "clima": ("inmet.gov.br",),
}

_HOSTS_BLOQUEADOS = (
    "google.", "duckduckgo.com", "bing.com", "yahoo.com",
    "wikipedia.org", "tavily.com", "search.yahoo",
)

_PALAVRAS_HOST = {
    "moeda": ("dolar", "euro", "libra", "cambio", "moeda", "cotacao", "economia", "real"),
    "clima": ("clima", "tempo", "weather", "meteo", "previsao"),
}

_RE_URL = re.compile(r"https?://[^\s\)\]\}\"'<>]+")


def _host_de(url):
    try:
        return (urllib.parse.urlparse(url).netloc or "").lower()
    except Exception:
        return ""


def _limpar_url(url):
    return (url or "").strip().rstrip(".,;:!?)]}")


def extrair_urls(texto):
    """Todas as URLs http(s) do texto, limpas e sem duplicar."""
    vistas, urls = set(), []
    for m in _RE_URL.finditer(texto or ""):
        u = _limpar_url(m.group(0))
        if u and u not in vistas:
            vistas.add(u)
            urls.append(u)
    return urls


def escolher_urls(texto_resultados, tema, limite=3):
    """URLs-fonte candidatas do texto da busca, em ordem de escore
    (maior primeiro, empate: a primeira — a busca ja ordena por
    relevancia). So entram URLs com escore >= 30. A escolha final NAO
    e aqui: aprender() valida cada candidata com fetch+extracao reais
    e so aprende a primeira que extrair ao vivo."""
    if not texto_resultados:
        return []
    palavras = _PALAVRAS_HOST.get(tema, ())
    preferidos = _HOSTS_PREFERIDOS.get(tema, ())
    autoridades = _HOSTS_AUTORIDADE.get(tema, ())
    linhas = (texto_resultados or "").split("\n")
    pontuadas = []
    vistas = set()
    for linha in linhas:
        for url in extrair_urls(linha):
            host = _host_de(url)
            if not host or url in vistas:
                continue
            if any(b in host for b in _HOSTS_BLOQUEADOS):
                continue
            escore = 5  # https
            preferido = any(p in host for p in preferidos)
            if preferido:
                escore += 60
            if any(a in host for a in autoridades):
                escore += 15
            if not preferido and any(p in host for p in palavras):
                escore += 25
            low_linha = linha.lower()
            if any(p in low_linha for p in palavras):
                escore += 15
            if escore >= _ESCORE_MINIMO_APRENDER:
                vistas.add(url)
                pontuadas.append((escore, len(pontuadas), url))
    pontuadas.sort(key=lambda t: (-t[0], t[1]))
    return [u for _, _, u in pontuadas[:limite]]


def escolher_url(texto_resultados, tema):
    """Melhor URL-fonte do texto da busca, ou None.

    Escore: +60 host preferido do tema; +15 host autoridade do tema
    (INMET p/ clima); +25 host com palavra do tema (so quando nao e
    preferido); +15 linha (titulo/snippet) com palavra do tema; +5 https.
    Hosts de busca e Wikipedia sao descartados. So aprende com escore
    >= 30: sem sinal nenhum, nao aprende (a pergunta segue como hoje).
    Empate: vence a primeira (a busca ja ordena por relevancia).
    """
    urls = escolher_urls(texto_resultados, tema, limite=1)
    return urls[0] if urls else None


# ======================================================================
# Fetch + extracao do dado (sem LLM)
# ======================================================================
def _fetch_padrao(url):
    req = urllib.request.Request(url, headers=_UA)
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_FETCH_SEG) as r:
            corpo = r.read(_MAX_HTML_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s" % e.code)
    except Exception as e:
        raise RuntimeError("%s: %s" % (type(e).__name__, e))
    if len(corpo) > _MAX_HTML_BYTES:
        corpo = corpo[:_MAX_HTML_BYTES]
    return corpo.decode("utf-8", "replace")


def _texto_limpo(html_texto):
    txt = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html_texto or "")
    txt = re.sub(r"(?is)<[^>]+>", "\n", txt)
    txt = _html.unescape(txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


def _numero_br(valor_txt):
    """'5,43' / '1.234,56' -> float. None se nao for numero valido."""
    try:
        return float(valor_txt.replace(".", "").replace(",", "."))
    except Exception:
        return None


_RE_VALOR_RS = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})(?!\d)")

# Marcadores de COTACAO AO VIVO (o valor so vale se a janela ao redor
# dele — a propria linha +- 2 linhas — tiver um deles). Sem marcador,
# o R$ e lixo de pagina (preco de produto, conversao, rodape) e nao e
# aceito: nunca mais o primeiro R$ solto.
_MOEDA_MARCADORES_COTACAO = (
    "cotacao", "dolar hoje", "euro hoje", "libra hoje",
    "dolar comercial", "euro comercial", "libra comercial",
    "dolar americano", "compra", "venda", "fechamento",
    "cotado", "tempo real", "atualizada", "atualizado",
    "valor do dolar", "valor do euro", "valor da libra", "turismo",
)

# Marcadores de MANCHETE / NOTICIA (veto: se a janela tiver qualquer
# um deles, o valor e descartado mesmo com marcador de cotacao por
# perto). E o que mata a manchete velha do InfoMoney ("Dolar fecha em
# alta de 1,94% e beira os R$ 4,90 com Selic a 13,25% ao ano") e o
# corpo da materia ("fechou com avanco de 1,94%, a R$ 4,898 na compra
# e R$ 4,899 na venda, chegando a R$ 4,90 na maxima do dia"):
# "fecha em alta", "beira", "selic" e "ao ano" vetam o titulo/h1;
# "fechou" e "maxima" vetam o corpo. "minima/maxima/grafico/historico"
# vetam tambem linhas de faixa de grafico ("Minima de R$ 5,57 e maxima
# de R$ 5,70"), que nao sao a cotacao.
_MOEDA_MARCADORES_MANCHETE = (
    "fecha em alta", "fecha em queda", "fecha em baixa",
    "fechou", "beira", "ronda", "se aproxima", "selic",
    "ao ano", "maxima", "minima", "grafico", "historico",
    "corte de juros", "aversao a risco",
)


def _extrair_moeda(texto, alvo):
    """Valor em R$ com contexto de cotacao ao vivo. Devolve a string ja
    formatada ("R$ 5,69" ou "R$ 5,68 (compra) / R$ 5,69 (venda)") ou
    None. Regras (correcao D3):
      - o valor precisa estar numa janela (linha +- 2) com marcador de
        cotacao ("cotacao", "dolar hoje", "compra", "venda"...);
      - qualquer marcador de manchete na janela veta o valor
        ("fecha em alta", "beira", "selic", "fechou", "maxima"...);
      - sem marcador de cotacao, NAO ha fallback para "qualquer R$":
        manchete velha nao vira cotacao, e pagina sem widget de
        cotacao ao vivo (ex.: InfoMoney, que hoje so tem a materia de
        2023) devolve None em vez de um valor errado;
      - o regex nao casa prefixo de decimal longa ("R$ 4,898" nao vira
        "R$ 4,89"): exige que apos as 2 casas nao venha outro digito.
    Faixa de sanidade 0,5–100: fora disso nao e cotacao, e lixo."""
    if not texto:
        return None
    linhas = [ln.strip() for ln in texto.split("\n") if ln.strip()]
    for i, ln in enumerate(linhas):
        for m in _RE_VALOR_RS.finditer(ln):
            v = _numero_br(m.group(1))
            if v is None or not (0.5 <= v <= 100):
                continue
            janela = " ".join(
                _norm(l) for l in linhas[max(0, i - 2):i + 3]
            )
            if any(mk in janela for mk in _MOEDA_MARCADORES_MANCHETE):
                continue
            if not any(mk in janela for mk in _MOEDA_MARCADORES_COTACAO):
                continue
            return _formatar_moeda(ln, m.group(1))
    return None


def _formatar_moeda(linha, valor_principal):
    """Se a linha traz compra e venda diferentes, mostra os dois."""
    valores = [m.group(1) for m in _RE_VALOR_RS.finditer(linha)]
    nums = [_numero_br(v) for v in valores]
    if len(valores) >= 2 and nums[0] is not None and nums[1] is not None \
            and nums[0] != nums[1] and 0.5 <= nums[0] <= 100 \
            and 0.5 <= nums[1] <= 100:
        low = linha.lower()
        if "compra" in low and "venda" in low:
            return "R$ %s (compra) / R$ %s (venda)" % (valores[0], valores[1])
    return "R$ %s" % valor_principal


# ======================================================================
# PTAX / Banco Central (API Olinda) — dado ESTRUTURADO em JSON
# ======================================================================
# A pagina do BCB e uma SPA (sem dado no HTML); a API publica PTAX
# devolve a cotacao oficial em JSON e e a fonte canonica de moeda.
# URL gravada no registro (extrator "ptax"): template com {data}, que
# e substituido pela data (BRT) no fetch, voltando ate 7 dias para
# alcancar o ultimo dia util (fim de semana/feriado devolve value=[]).
_PTAX_BASE = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/"
              "odata/")
_PTAX_MOEDA_CODIGO = {"euro": "EUR", "libra": "GBP"}
_PTAX_DIAS_VOLTA = 7
_PTAX_DESVIO_MAX = 0.10  # 10%: valor HTML que destoa disso da PTAX e falha


def _url_ptax(alvo):
    """Template da URL PTAX para o alvo ("{data}" = MM-DD-AAAA)."""
    if alvo == "dolar":
        return (_PTAX_BASE
                + "CotacaoDolarDia(dataCotacao='{data}')?$format=json")
    codigo = _PTAX_MOEDA_CODIGO.get(alvo)
    if not codigo:
        return None
    return (_PTAX_BASE
            + "CotacaoMoedaDia(moeda='%s',dataCotacao='{data}')"
            "?$format=json" % codigo)


def _datas_ptax():
    """Datas (MM-DD-AAAA, BRT = UTC-3) de hoje ate 7 dias atras."""
    hoje = datetime.now(timezone.utc) - timedelta(hours=3)
    return [(hoje - timedelta(days=d)).strftime("%m-%d-%Y")
            for d in range(_PTAX_DIAS_VOLTA + 1)]


def _formatar_br(valor):
    """5.67 -> "5,67" (2 casas, virgula brasileira)."""
    return ("%.2f" % valor).replace(".", ",")


def _extrair_ptax(texto_json):
    """Valor da resposta JSON da PTAX ("R$ 5,67") ou None. Pega o
    ultimo boletim do dia (o mais recente); venda, senao compra."""
    if not texto_json:
        return None
    try:
        dados = json.loads(texto_json)
    except Exception:
        return None
    valores = dados.get("value") if isinstance(dados, dict) else None
    if not valores:
        return None
    ultimo = valores[-1]
    if not isinstance(ultimo, dict):
        return None
    try:
        v = float(ultimo.get("cotacaoVenda")
                  if ultimo.get("cotacaoVenda") is not None
                  else ultimo.get("cotacaoCompra"))
    except (TypeError, ValueError):
        return None
    if not (0.5 <= v <= 100):
        return None
    return "R$ %s" % _formatar_br(v)


def _buscar_ptax_url(template, fetch):
    """Fetch da PTAX pelo template (com {data}): tenta hoje e volta
    ate 7 dias ate achar um dia com cotacao. Devolve "R$ 5,67" ou None.
    Nunca levanta excecao."""
    if not template:
        return None
    fetch = fetch or _fetch_padrao
    if "{data}" not in template:
        try:
            return _extrair_ptax(fetch(template))
        except Exception:
            return None
    for data in _datas_ptax():
        try:
            valor = _extrair_ptax(fetch(template.replace("{data}", data)))
        except Exception:
            valor = None
        if valor:
            return valor
    return None


def _buscar_ptax(alvo, fetch):
    """Valor PTAX do alvo ("R$ 5,67") ou None (API fora / sem dado)."""
    return _buscar_ptax_url(_url_ptax(alvo), fetch)


def _confere_ptax(dado, alvo, fetch):
    """Segunda defesa (D3): o valor extraido de HTML confere com a
    PTAX oficial? True quando confere OU quando a PTAX nao respondeu
    (fail-open: sem referencia, confia no extrator). False SO quando
    a PTAX respondeu e o valor destoa mais de 10% — ai o valor e
    tratado como falha, nunca como resposta. Nunca levanta excecao."""
    try:
        m = _RE_VALOR_RS.search(dado or "")
        if not m:
            return True
        v = _numero_br(m.group(1))
        if v is None:
            return True
        ref_txt = _buscar_ptax(alvo, fetch)
        if not ref_txt:
            return True
        m2 = _RE_VALOR_RS.search(ref_txt)
        if not m2:
            return True
        ref = _numero_br(m2.group(1))
        if ref is None or ref <= 0:
            return True
        return abs(v - ref) / ref <= _PTAX_DESVIO_MAX
    except Exception:
        return True


_RE_TEMP = re.compile(r"(-?\d{1,2})\s*[°º]\s*C", re.I)

_CONDICOES_CLIMA = (
    "ensolarado", "nublado", "chuvoso", "chuva", "limpo", "claro",
    "parcialmente", "tempestade", "garoa", "neblina", "nevoeiro",
    "sol", "vento",
)


def _extrair_clima(texto, cidade):
    """Temperatura perto do nome da cidade. Devolve "28°C" (ou
    "28°C, céu claro") ou None. So vale temperatura de -10 a 50."""
    if not texto:
        return None
    cidade_norm = _norm(cidade or "")
    # 1) temperatura perto da cidade (nome da cidade na janela de
    # 200 caracteres ao redor do valor).
    for m in _RE_TEMP.finditer(texto):
        try:
            t = int(m.group(1))
        except Exception:
            continue
        if not (-10 <= t <= 50):
            continue
        # Janela de contexto: 200 caracteres ao redor.
        janela = texto[max(0, m.start() - 200):m.end() + 200]
        if cidade_norm and cidade_norm in _norm(janela):
            return _formatar_clima(m.group(1), janela)
    # 2) primeira temperatura valida da pagina (so quando a pagina e
    # de clima — o host ja foi validado na escolha da URL).
    for m in _RE_TEMP.finditer(texto):
        try:
            t = int(m.group(1))
        except Exception:
            continue
        if -10 <= t <= 50:
            janela = texto[max(0, m.start() - 200):m.end() + 200]
            return _formatar_clima(m.group(1), janela)
    return None


def _formatar_clima(temp_txt, janela):
    low = _norm(janela)
    for cond in _CONDICOES_CLIMA:
        if cond in low.split():
            return "%s°C, %s" % (temp_txt, cond)
    return "%s°C" % temp_txt


_EXTRATORES = {"moeda": _extrair_moeda, "clima": _extrair_clima}


def extrair_dado(html_texto, tema, alvo, extrator=None):
    """Extrai o dado da pagina (HTML bruto, ou JSON da PTAX quando
    extrator="ptax"). Devolve str ou None."""
    if extrator == "ptax":
        try:
            return _extrair_ptax(html_texto)
        except Exception:
            return None
    extrator_fn = _EXTRATORES.get(tema)
    if extrator_fn is None:
        return None
    try:
        return extrator_fn(_texto_limpo(html_texto), alvo)
    except Exception:
        return None


# ======================================================================
# Resposta direta pela fonte (2a vez em diante)
# ======================================================================
def _formatar_resposta(tema, rotulo, dado, host):
    if tema == "moeda":
        return ("💵 %s hoje: %s (fonte direta: %s — consultado agora, "
                "sem busca)" % (rotulo, dado, host))
    if tema == "clima":
        return ("🌤️ %s agora: %s (fonte direta: %s — consultado agora, "
                "sem busca)" % (rotulo, dado, host))
    return "%s: %s (fonte direta: %s)" % (rotulo, dado, host)


def responder(pergunta, b2_get, b2_put, fetch=None):
    """Tenta responder pela fonte aprendida.

    Devolve (resposta, tentou_fonte, host):
      - (str, True, host): dado extraido ao vivo da fonte.
      - (None, True, host): tema conhecido e fonte ativa, mas o fetch
        ou a extracao falhou — a fonte foi marcada como suspeita e quem
        chama deve cair para a busca normal e avisar com honestidade.
      - (None, False, None): sem tema ou sem fonte ativa — segue o fluxo
        normal, sem tocar em nada.
    Nunca levanta excecao e nunca inventa o dado.
    """
    fetch = fetch or _fetch_padrao
    try:
        tema_info = detectar_tema(pergunta)
    except Exception:
        return None, False, None
    if not tema_info:
        return None, False, None
    dados = carregar(b2_get)
    if dados is None:
        return None, False, None
    reg = _buscar_registro(dados, tema_info["chave"])
    if not reg or not reg.get("ativo", True):
        return None, False, None
    url = reg.get("url") or ""
    host = reg.get("host") or _host_de(url) or "fonte salva"
    extrator_reg = reg.get("extrator") or tema_info["tema"]
    dado = None
    try:
        if extrator_reg == "ptax":
            # PTAX: a URL gravada e um template com {data} — tenta hoje
            # e volta ate 7 dias ate achar um dia util com cotacao.
            dado = _buscar_ptax_url(url, fetch)
        else:
            dado = extrair_dado(fetch(url), tema_info["tema"],
                                tema_info["alvo"], extrator_reg)
            if dado and tema_info["tema"] == "moeda":
                # Segunda defesa (D3): valor de HTML que destoa mais de
                # 10% da cotacao oficial (PTAX) e falha, nunca resposta.
                if not _confere_ptax(dado, tema_info["alvo"], fetch):
                    dado = None
    except Exception:
        dado = None
    if dado:
        try:
            reg["usos"] = int(reg.get("usos") or 0) + 1
            reg["acertos"] = int(reg.get("acertos") or 0) + 1
            reg["falhas"] = 0
            reg["ultimo_uso"] = _agora_iso()
            _salvar(b2_put, dados)
        except Exception:
            pass
        return (
            _formatar_resposta(tema_info["tema"], tema_info["rotulo"], dado, host),
            True,
            host,
        )
    # Falhou: marca suspeita (desativa apos N falhas seguidas).
    try:
        reg["falhas"] = int(reg.get("falhas") or 0) + 1
        reg["ultima_falha"] = _agora_iso()
        if reg["falhas"] >= MAX_FALHAS_CONSECUTIVAS:
            reg["ativo"] = False
        _salvar(b2_put, dados)
    except Exception:
        pass
    return None, True, host


# ======================================================================
# Aprendizado da fonte (1a vez: apos a busca normal responder)
# ======================================================================
def aprender(pergunta, texto_resultados, b2_get, b2_put, fetch=None):
    """Aprende a fonte a partir do texto da busca (com URLs).

    REGRA DURA (correcao D1/D2/D4): so aprende o que extrai AO VIVO.
    O fetch e real (fetch injetado, ou _fetch_padrao): a URL candidata
    so e gravada se o dado sair da pagina. SPA sem JS (BCB), HTTP 403
    (investing), JS sem dado (melhorcambio) e pagina sem cotacao ao
    vivo (InfoMoney) nunca sao aprendidos — e uma fonte desativada por
    falhas nunca volta por reaprender enquanto continuar sem extrair.
    Para moeda, a PTAX (JSON estruturado) e tentada primeiro e nem
    depende das URLs da busca; as URLs so sao usadas se a PTAX falhar.

    Devolve a URL aprendida ou None (sem tema, sem URL que extraia, B2
    indisponivel ou gravacao falhou). Nunca levanta excecao. Nunca
    escreve em memoria/fatos.json nem memoria/pendentes.json.
    """
    fetch = fetch or _fetch_padrao
    try:
        tema_info = detectar_tema(pergunta)
    except Exception:
        return None
    if not tema_info:
        return None
    tema, alvo = tema_info["tema"], tema_info["alvo"]
    url, extrator = None, tema
    if tema == "moeda":
        # 1) PTAX/Banco Central (dado estruturado): autoridade do tema,
        # sem depender da busca. So aprende se o JSON trouxer cotacao.
        template = _url_ptax(alvo)
        if template and _buscar_ptax_url(template, fetch):
            url, extrator = template, "ptax"
    if url is None:
        # 2) Candidatos da busca, em ordem de escore: o primeiro que
        # extrair AO VIVO vence. Quem nao extrai e descartado — e a
        # proxima pergunta tenta de novo, sem gravar nada quebrado.
        for cand in escolher_urls(texto_resultados, tema):
            try:
                dado = extrair_dado(fetch(cand), tema, alvo)
            except Exception:
                dado = None
            if dado:
                url, extrator = cand, tema
                break
    if not url:
        return None
    dados = carregar(b2_get)
    if dados is None:
        return None
    agora = _agora_iso()
    reg = _buscar_registro(dados, tema_info["chave"])
    if reg is None:
        reg = {
            "chave": tema_info["chave"],
            "tema": tema_info["tema"],
            "alvo": tema_info["alvo"],
            "rotulo": tema_info["rotulo"],
            "url": url,
            "host": _host_de(url),
            "extrator": extrator,
            "criado_em": agora,
            "usos": 0,
            "acertos": 0,
            "falhas": 0,
            "ativo": True,
            "ultimo_uso": None,
            "ultima_falha": None,
        }
        dados.setdefault("fontes", []).append(reg)
    else:
        # Reaprender: nova evidencia — troca a URL, zera falhas e reativa.
        # So chega aqui quem extraiu ao vivo (validacao acima): fonte
        # quebrada nao reativa por reaprender.
        reg["url"] = url
        reg["host"] = _host_de(url)
        reg["extrator"] = extrator
        reg["falhas"] = 0
        reg["ativo"] = True
        reg["ultimo_uso"] = reg.get("ultimo_uso")
    reg["atualizado_em"] = agora
    try:
        _salvar(b2_put, dados)
    except Exception:
        return None
    return url


# ======================================================================
# Comandos: listar / esquecer (parsers compartilhados por app e bot)
# ======================================================================
_LISTAR_FORMAS = {
    "fontes",
    "zeus fontes",
    "minhas fontes",
    "fontes aprendidas",
    "quais fontes voce aprendeu",
    "quais fontes aprendi",
    "que fontes voce aprendeu",
    "mostre as fontes",
    "mostra as fontes",
    "lista de fontes",
    "listar fontes",
    "quais sites voce usa",
    "de onde voce tira os dados",
    "quais sao suas fontes",
}

_RE_ESQUECER_FONTE = re.compile(
    r"^(?:zeus[,:]?\s+)?(?:esquecer|esquece|apagar|remover)\s+"
    r"(?:a\s+)?fonte\s+(?:do\s+|da\s+|de\s+|o\s+|a\s+)?(.+)$"
)


def comando_listar(pergunta):
    """True se a pergunta pede a lista de fontes aprendidas."""
    t = _norm(pergunta or "").strip()
    t = re.sub(r"^zeus\s+", "", t)
    t = t.strip(" ?!.,;:")
    return t in _LISTAR_FORMAS


def comando_esquecer_alvo(pergunta):
    """Devolve o alvo ("dolar", "ipatinga"…) de "esquecer fonte X",
    ou None quando nao e esse comando."""
    t = _norm(pergunta or "").strip().strip(" ?!.,;:")
    m = _RE_ESQUECER_FONTE.match(t)
    if not m:
        return None
    alvo = (m.group(1) or "").strip()
    alvo = re.sub(r"^(do|da|de|o|a|os|as)\s+", "", alvo).strip()
    return alvo or None


def listar(b2_get):
    """Texto com as fontes aprendidas (ou aviso honesto)."""
    dados = carregar(b2_get)
    if dados is None:
        return ("⚠️ Não consegui ler as fontes aprendidas agora "
                "(o cofre não respondeu). Tenta de novo em instantes.")
    fontes = [f for f in dados.get("fontes", []) if isinstance(f, dict)]
    if not fontes:
        return ("Ainda não aprendi nenhuma fonte direta. Pergunte o valor "
                "do dólar ou o clima de uma cidade que eu busco na web e "
                "aprendo o caminho para a próxima vez.")
    linhas = ["🛡️ Fontes aprendidas (vou direto nelas, sem busca):"]
    for f in fontes:
        estado = "ativa" if f.get("ativo", True) else "desativada"
        linhas.append(
            "• %s — %s (%s, %d uso(s), %d falha(s) seguida(s))"
            % (
                f.get("rotulo") or f.get("alvo") or "?",
                f.get("host") or f.get("url") or "?",
                estado,
                int(f.get("usos") or 0),
                int(f.get("falhas") or 0),
            )
        )
    linhas.append("")
    linhas.append("Para apagar uma: \"esquecer fonte <tema>\" (ex.: esquecer fonte do dólar).")
    return "\n".join(linhas)


def esquecer(alvo_texto, b2_get, b2_put):
    """Remove a fonte do tema (por rotulo/alvo/chave). Devolve a resposta
    para o Danilo. Nunca levanta excecao."""
    dados = carregar(b2_get)
    if dados is None:
        return ("⚠️ Não consegui ler as fontes agora (o cofre não "
                "respondeu). Nada foi apagado — tenta de novo em instantes.")
    alvo = _norm(alvo_texto or "").strip()
    if not alvo:
        return "Qual fonte devo esquecer? Ex.: \"esquecer fonte do dólar\"."
    fontes = dados.get("fontes", [])
    alvo_tokens = set(alvo.split())

    def _remover(i):
        removido = fontes.pop(i)
        try:
            _salvar(b2_put, dados)
        except Exception:
            return ("⚠️ Não consegui gravar no cofre agora. "
                    "Nada foi apagado — tenta de novo em instantes.")
        return ("🗑️ Esqueci a fonte de %s (%s). Na próxima pergunta "
                "eu busco na web de novo e aprendo outro caminho."
                % (removido.get("rotulo") or removido.get("alvo"),
                   removido.get("host") or removido.get("url")))

    def _candidatos(f):
        return {
            _norm(f.get("chave") or ""),
            _norm(f.get("alvo") or ""),
            _norm(f.get("rotulo") or ""),
        }

    # 1) casamento exato (alvo, rotulo ou chave).
    for i, f in enumerate(fontes):
        if isinstance(f, dict) and alvo in _candidatos(f):
            return _remover(i)
    # 2) casamento por palavra ("dolar" casa com "moeda:dolar").
    for i, f in enumerate(fontes):
        if not isinstance(f, dict):
            continue
        if alvo_tokens & set(" ".join(_candidatos(f)).split()):
            return _remover(i)
    return ("Não encontrei fonte de \"%s\". Veja as que eu tenho com "
            "\"fontes\"." % (alvo_texto or "").strip())
