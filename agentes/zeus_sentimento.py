"""Agente Sentimento / Noticias + Boatos para o trader do Zeus (pt-BR).

Duas pernas, um mesmo arquivo de estudos (``memoria/estudos_mercado.json``
no B2, o mesmo da #83 — as outras chaves, ex.: ``cruzamentos``, sao
preservadas na escrita):

  (a) NOTICIAS CONFIRMADAS — RSS publico de fontes confiaveis, so
      leitura, sem login, sem pagar. Verificado em 08/12/2026:
      CoinTelegraph (https://cointelegraph.com/rss — OK) e Binance Blog
      (https://www.binance.com/en/blog/rss — OK). Conserto 10/12:
      Google News RSS (2 consultas: Bitcoin/cripto e hack/breach —
      cobre NYT/Reuters e a imprensa geral) + Tavily (busca na web,
      chave ja no env do bot; no max. 1 rodada/90 min, 2 consultas).
      CoinDesk SAIU (403 confirmado em 08/12) e o RSS do CryptoPanic
      devolve 410 (verificado 10/12) — fora. Reddit (.rss) nao foi
      verificavel neste ambiente e fica opcional do mesmo jeito.
      Fonte que falha vira entrada em fontes_falha e a varredura
      segue (fail-open). Nada de noticia ou sentimento sem fonte:
      cada item guarda fonte + URL + horario.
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
cap, nunca pula o LLM: a cadeia
normal (score >= limiar + gerente de risco com veto) continua
decidindo. Limiar e contagem sao decisoes do grupo desde a #86 (os
tetos fixos de trades/dia cairam em 08/12); os unicos freios fixos
sao demo, kill-switch e teto de perda por trade. O que muda e so o
peso do sinal, nunca o tamanho da aposta.

TAXONOMIA DE EVENTOS (esta PR): cada noticia/boato ganha ``tipo_evento``
— queima_token, seguranca, vazamento_dados, lancamento_ia, parceria,
listagem, upgrade, fan_token ou outro — com a moeda afetada e o motivo.
Conserto 10/12: hack/breach (ex.: o hack ligado a China) e vazamento
de dados (ex.: o leilao 'Isaac') SAO alto impacto — antes caiam em
"outro" e nunca alertavam. Cada tipo tem sua logica
de impacto documentada em TIPOS_EVENTO (ex.: queima reduz oferta ->
pressao de alta; lancamento de IA -> atencao no token ligado ao
projeto). O padrao "comprar o boato, ganhar no fato" vale para todos
os tipos, nao so fan token. Tipo e ortogonal a direcao: um upgrade
adiado e tipo upgrade com sentimento negativo.

LEQUE (decisao do Danilo, 08/12): o universo fixo BTC/ETH/SOL/BNB
CAIU. O grupo escolhe as moedas entre as listadas na Binance
(futures, onde o trader opera). Regras do leque: BTC e a ANCORA
fixa — sempre no leque, nunca sai; UMA vaga rotativa e do grupo
(segunda moeda, com motivo registrado, trocavel quando a analise
mudar); NO MAXIMO 2 moedas por vez em trade (uma delas sempre o
BTC; operar so o BTC por um tempo tambem vale; nunca 3). O
sentimento pesa para qualquer moeda DO LEQUE (noticia confirmada e
boato >=60% como fato, igual); fora do leque o peso e ZERO e o
evento forte vira ALERTA para o Danilo (abaixo). Sem chave "leque"
em estudos_mercado.json, o modulo mantem o leque legado
(BTC/ETH/SOL/BNB) para nao mudar o comportamento ao vivo antes da
ligacao (PR 2).

ALERTA FORA DO LEQUE: evento forte (boato p>=60% ou noticia
confirmada de alto impacto) numa moeda fora do leque e registrado
com fonte + URL + horario + probabilidade e devolvido em
resumo["alertas_fora_do_leque"] com texto pronto para Telegram
(texto + voz, caminho unico _tg_enviar_com_voz — o envio em si e
gancho do bot, PR 2). Dedup por id em "alertas_enviados" (teto
200). O alerta e SO UM AVISO: o Danilo nao decide nem age (o chat
do trader e so leitura). O que o alerta dispara e o GATILHO BOATO
(abaixo): o grupo avalia a moeda para a segunda vaga NA HORA.
GATILHO BOATO (esta PR): boato com p>=60% numa moeda fora do
leque FORCA a avaliacao imediata da moeda para a segunda vaga
(rotacao + entrada) pelo grupo, sem esperar a proxima varredura
de 20 min. O gatilho em si nao entra: ele convoca o grupo, e o
grupo decide (analista + gerente de risco com veto + executor).
Cada boato so dispara o gatilho UMA vez (ids em
"gatilhos_boato_avaliados", teto 200); "adiado" (sem vaga livre,
sem dados, B2 falhou) NAO marca como avaliado e tenta de novo na
proxima varredura, enquanto o boato estiver fresco (24h).
LEQUE INICIAL (esta PR): sem chave "leque" em estudos_mercado.json
o modulo inicializava o leque LEGADO (BTC/ETH/SOL/BNB) — e nada
nunca escrevia a chave, entao o leque "aberto" (BTC + 1 vaga) nunca
existiu ao vivo. Agora a varredura CRIA a chave na primeira vez
(garantir_leque_inicial): leque VAZIO — o grupo escolhe as 2 vagas
(P1: sem ancora fixa; o BTC perdeu a protecao, nao o slot).

APRENDIZADO POR MOEDA (esta PR, API no modulo; ligacao no fechamento
do trade na PR 2): cada trade fechado e registrado em
"desempenho_moedas"[par] (n, vitorias, derrotas, pnl_total), junto
com "decisoes_grupo". ``peso_aprendizado_moeda`` devolve um
multiplicador 0,5-1,5 a partir da taxa de acerto — so com n>=5
(sem amostra, 1,0: nunca inventa confianca) — aplicado ao fator
do sentimento em ``efeito_sentimento``. Moedas que dao certo ganham
mais peso; as que dao errado perdem.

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

VARREDURA VIVA (conserto 10/12, buscador de fato): a varredura
periodica do P0 morreu sem o B2 e a do P0 foi DESLIGADA (a coleta
antiga — coletar_varredura/varredura_sentimento — fica dormindo).
A varredura viva (coletar_varredura_viva) roda 1x/20 min SEM ler
o B2 e SEM persistir achados (ordem do Danilo 09/24: noticia e
transitoria — ouvir, analisar, usar na hora, descartar). O que
ela entrega e o boato >=60% ao grupo NA HORA (gatilho de
entrada_boato pela ponte) + o alerta resumido no Telegram quando
o grupo decide. Dedup de avaliados vive em assistente_estado.json
(local) + memoria — nunca no B2.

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
~30 dias e teto de tamanho (200 noticias + 200 boatos + 200 ids de
alertas enviados + 50 trocas no historico do leque).

UNIVERSO + EVENTOS POR MOEDA (11/12, ordem do Danilo): a varredura
viva (`coletar_varredura_viva`) tambem coleta eventos por moeda via
`zeus_sentimento_universo` (modulo novo, stdlib + requests): o
universo vem do `exchangeInfo` da Binance (todos os pares USDT de
futuros — nao so majors e nao so o leque); as fontes sao anuncios
da Binance (CMS, 1 chamada/varredura), hacks (DeFiLlama, 1x/hora)
e fluxo/baleia (proxy OI + taker, so para os pares do leque — 2
chamadas por par). NADA de consulta por moeda no Tavily (nao cabe
no free tier de 1.000/mes). So vira evento o item que nomeia moeda
especifica do universo, tem tipo acionavel (listagem, delistagem,
seguranca, fluxo_baleia, queima_token, parceria, upgrade,
lancamento_ia, vazamento_dados), e fresco (anuncio 6h, hack 48h,
fluxo 1h) e passa dedup por chave estavel. Os eventos vao para o
job `vigia_sugestao` (lista `eventos`, para a Muse veredictar
ACEITAR + vaga por moeda) e o lote fora do leque com probabilidade
vai para o job `sentimento_lote`. Sem o modulo universo, a
varredura segue exatamente como antes (fail-open, sem eventos).
"""

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

try:
    import requests
except Exception:  # pragma: no cover - requests ausente: http padrao falha
    requests = None

# UNIVERSO/EVENTOS (11/12): modulo novo com universo da Binance
# (exchangeInfo) + eventos por moeda (anuncios, hacks, fluxo).
# Import tolerante: sem ele, a varredura viva segue exatamente como
# antes (sem eventos) — fail-open, nunca trava o sentimento.
try:
    import zeus_sentimento_universo as _UNIVERSO_MOD
except Exception:
    _UNIVERSO_MOD = None

# Cache do universo (6h) e dedup de eventos ja entregues (teto 500 —
# ao encher, limpa; o evento continua valendo so dentro da janela
# de frescor). Vivem no processo do bot, nunca no B2.
_UNIVERSO_CACHE = {}
_EVENTOS_VISTOS = set()

ESTUDOS_CHAVE = "memoria/estudos_mercado.json"

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo.
BRASILIA = timezone(timedelta(hours=-3))

# Mapa dos majors (nomes -> par). A deteccao de moedas e generica
# (moedas_no_texto): qualquer moeda citada vira par XXXUSDT; quem
# decide o peso e o LEQUE (2 vagas do grupo, sem ancora fixa) — ver
# leque_pares / efeito_sentimento. Fora do leque: peso zero + alerta.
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

# Nomes de projeto conhecidos (palavras-chave; $TICKER e XXXUSDT cobrem
# o resto). So entram nomes sem ambiguidade com palavra comum — ex.:
# "optimism" e "ripple" estao FORA de proposito ("otimismo" do mercado
# e "ripple effects" marcariam o token errado).
NOMES_MOEDAS = {
    "fetch.ai": "FET", "render network": "RENDER", "bittensor": "TAO",
    "chainlink": "LINK", "filecoin": "FIL", "arbitrum": "ARB",
    "uniswap": "UNI", "avalanche": "AVAX", "polkadot": "DOT",
    "cardano": "ADA", "dogecoin": "DOGE", "litecoin": "LTC",
    "polygon": "MATIC", "cosmos": "ATOM", "near protocol": "NEAR",
    "the sandbox": "SAND", "decentraland": "MANA", "aave": "AAVE",
    "pepe": "PEPE", "shiba inu": "SHIB", "worldcoin": "WLD",
    "ethena": "ENA",
    # "tether" fica FORA de proposito: Tether e stablecoin (USDT),
    # nao alvo de trade — mapeado, viraria o par invalido USDTUSDT.
}

# Siglas comuns que NAO sao moeda (o ticker em CAIXA ALTA no texto
# original so vira moeda se nao estiver aqui — ex.: "FED anuncia
# juros" nao marca FEDUSDT; "US Bitcoin ETFs" nao marca USUSDT).
STOPLIST_TICKER = {
    "AI", "IA", "US", "USA", "UK", "EU", "UN", "ETF", "SEC", "FED", "CPI",
    "GDP", "IPO", "CEO", "CFO", "CTO", "AMA", "FAQ", "FBI", "IRS",
    "NFT", "USDT", "USDC", "BUSD", "DAI", "TUSD", "TV", "WWW",
    "HTTP", "HTTPS", "IOS", "API", "PDF", "RSI", "MACD", "ATH", "ATL",
    "KYC", "AML",
}

# --- Taxonomia de eventos -------------------------------------------------
# Cada tipo tem sua logica de impacto documentada: e ela que justifica
# por que o evento move (ou nao) o token. O tipo NAO muda o teto do
# peso (+/-1 no score): ele diz QUAL historia o mercado esta
# precificando, e decide o que e "alto impacto" para o alerta.
TIPOS_EVENTO = {
    "queima_token": {
        "rotulo": "Queima de token",
        "logica": ("Queima reduz a oferta circulante: com a demanda "
                   "mantida, a pressao e de alta. Efeito maior quando a "
                   "queima e grande frente a oferta e confirmada "
                   "(anuncio oficial/on-chain). Boato de queima: no boato "
                   "o token esta barato; na confirmacao, o mercado precifica."),
    },
    "lancamento_ia": {
        "rotulo": "Lançamento de IA/produto",
        "logica": ("Lançamento de IA ou produto ligado ao projeto traz "
                   "atencao e demanda para o token (ex.: cripto ligada a "
                   "IA da Meta ou a um lançamento de IA). Vale o padrao "
                   "boato -> fato: no boato o token esta barato, no "
                   "anuncio ele sobe; apos o anuncio, o efeito esvazia."),
    },
    "parceria": {
        "rotulo": "Parceria",
        "logica": ("Parceria amplia uso/distribuicao do projeto e a "
                   "base de demanda do token. Parceria com nome grande "
                   "pesa mais; parceria vaga ou sem detalhe pesa menos."),
    },
    "listagem": {
        "rotulo": "Listagem em corretora",
        "logica": ("Listagem (sobretudo em corretora grande) abre acesso "
                   "e liquidez: mais gente pode comprar, pressao de alta "
                   "no curto prazo. Boato de listagem e o classico "
                   "comprar-o-boato: o anuncio costuma ser o topo local."),
    },
    "upgrade": {
        "rotulo": "Upgrade / hard fork",
        "logica": ("Upgrade ou hard fork melhora tecnica, escala ou "
                   "seguranca e atrai atencao; o efeito e de alta quando "
                   "o upgrade destrava uso. Risco: bug no fork ou "
                   "adiamento vira o sinal (mesmo tipo, sentimento "
                   "negativo)."),
    },
    "fan_token": {
        "rotulo": "Fan token",
        "logica": ("Evento de fan token (contratacao/transferencia, jogo "
                   "decisivo, anuncio do clube): o token reage ao fato "
                   "esportivo, nao ao fundamento da rede. Um em um milhao "
                   "vira o caso Messi — por isso o agente registra e "
                   "avisa, mas o trader so opera se a moeda estiver no "
                   "leque."),
    },
    "seguranca": {
        "rotulo": "Seguranca (hack/breach)",
        "logica": ("Hack, breach ou exploit em agencia, corretora ou "
                   "protocolo: o mercado precifica o risco de roubo e "
                   "de venda forcada — um hack que derruba o BTC 30% "
                   "e alto impacto por qualquer definicao. Boato de "
                   "ataque: no boato o preco ainda nao precificou; "
                   "na confirmacao, a queda (ou o repique) vem."),
    },
    "vazamento_dados": {
        "rotulo": "Vazamento de dados",
        "logica": ("Vazamento ou leilao de dados (cartoes, clientes) "
                   "pago em cripto: a moeda de pagamento (geralmente "
                   "BTC/XMR) e o alvo do evento — o grupo avalia a "
                   "moeda pelo mesmo gatilho >=60% de qualquer "
                   "boato."),
    },
    "delistagem": {
        "rotulo": "Delistagem em corretora",
        "logica": ("Delistagem (sobretudo em corretora grande) fecha "
                   "acesso e liquidez: quem tem o token precisa vender "
                   "— pressao de baixa no curto prazo. O anuncio de "
                   "delistagem e o espelho da listagem: o fato e o "
                   "topo do short, nao da compra."),
    },
    "fluxo_baleia": {
        "rotulo": "Fluxo/baleia (OI + taker)",
        "logica": ("Open Interest subindo forte com taker dominado "
                   "para um lado = baleia/fluxo entrando naquele lado "
                   "(proxy, nao fato: OI + taker nao dizem QUEM "
                   "comprou). Direcao pelo taker: compra -> long, "
                   "venda -> short. Confianca 60, abaixo de fato "
                   "confirmado."),
    },
    "outro": {
        "rotulo": "Outro",
        "logica": "Evento sem tipo especifico na taxonomia.",
    },
}

# (tipo, palavras-chave normalizadas). Ordem = prioridade quando mais
# de um tipo casa (ex.: parceria de IA -> lancamento_ia; queima em
# listagem -> queima_token). O LLM refina quando disponivel.
PALAVRAS_TIPO_EVENTO = (
    ("queima_token", ("queima", "burn", "burned", "token burn",
                      "queimado", "queimados")),
    ("vazamento_dados", ("vazamento de dados", "data breach", "data leak",
                        "dados vazados", "leaked data", "leilao de dados",
                        "credit cards", "cartoes de credito",
                        "dados de clientes", "dark web", "darkweb")),
    ("seguranca", ("hack", "hacked", "breach", "exploit", "ataque",
                  "attack", "roubo", "stolen", "invadido", "invadir",
                  "ransomware", "phishing", "vulnerabilidade",
                  "vulnerability", "seguranca cibernetica",
                  "cybersecurity", "vazamento")),
    ("fluxo_baleia", ("baleia", "whale", "whales",
                      "compra demais", "venda demais",
                      "open interest dispara", "oi dispara")),
    ("lancamento_ia", ("inteligencia artificial", "artificial intelligence",
                       "lancamento de ia", "modelo de ia", "agente de ia",
                       "meta ai", "openai", "chatgpt", "ia generativa",
                       "generative ai")),
    # "delistagem" ANTES de "listagem" de proposito: "delisted" contem
    # "listed" e "delistagem" contem "listagem" — se listagem viesse
    # primeiro, toda delistagem seria classificada como listagem.
    ("delistagem", ("delistagem", "delist", "delisted", "delisting",
                    "remocao", "removal", "will delist")),
    ("listagem", ("listagem", "listing", "listed", "listada", "listado")),
    ("parceria", ("parceria", "partnership", "partner")),
    ("upgrade", ("upgrade", "hard fork", "fork", "atualizacao", "mainnet")),
    ("fan_token", ("fan token", "fan-token", "token do clube",
                   "token de torcedor")),
)

# Tipos que contam como "alto impacto" para o alerta fora do leque
# (quando a noticia e confirmada e o sentimento nao e neutro).
TIPOS_ALTO_IMPACTO = ("queima_token", "seguranca", "vazamento_dados",
                      "lancamento_ia", "parceria", "listagem",
                      "delistagem", "fluxo_baleia",
                      "upgrade", "fan_token")

# --- Leque ------------------------------------------------------------------
# P1 (10/12): SEM ancora fixa — as 2 vagas sao as melhores moedas do
# mercado, escolhidas/rotacionadas pelo grupo; qualquer par pode ocupar
# qualquer vaga, inclusive o BTC. No maximo 2 moedas.
LEQUE_LEGADO = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT")
LEQUE_MAX_MOEDAS = 2
LEQUE_HISTORICO_MAX = 50
ALERTAS_ENVIADOS_MAX = 200
GATILHOS_BOATO_AVALIADOS_MAX = 200
DESEMPENHO_MIN_AMOSTRA = 5

# --- Fontes ---------------------------------------------------------------
# (nome, url, confiavel, tipo). "confiavel" = fonte de noticia estabelecida.
# Conserto 10/12: CoinDesk REMOVIDO (403 confirmado em 08/12); entram
# Google News RSS x2 (agregador da imprensa geral — NYT/Reuters — que o
# RSS de nicho nao cobre). Google News nao foi verificavel neste
# ambiente (fetch bloqueado por politica): fail-open como as outras.
# Reddit segue opcional (nao verificavel). Fonte que falha vira
# entrada em fontes_falha e a varredura segue.
FONTES = (
    {"nome": "CoinTelegraph", "url": "https://cointelegraph.com/rss",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "Binance Blog", "url": "https://www.binance.com/en/blog/rss",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "Google News (Bitcoin)",
     "url": "https://news.google.com/rss/search?q=Bitcoin%20OR%20cryptocurrency&hl=en-US&gl=US&ceid=US:en",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "Google News (hack)",
     "url": "https://news.google.com/rss/search?q=crypto%20hack%20OR%20breach%20OR%20exploit&hl=en-US&gl=US&ceid=US:en",
     "confiavel": True, "tipo": "noticia"},
    {"nome": "Reddit r/CryptoCurrency",
     "url": "https://www.reddit.com/r/CryptoCurrency/.rss",
     "confiavel": False, "tipo": "comunidade", "opcional": True},
    {"nome": "Reddit r/Bitcoin", "url": "https://www.reddit.com/r/Bitcoin/.rss",
     "confiavel": False, "tipo": "comunidade", "opcional": True},
)

# Tavily (busca na web; chave ja existe no env do bot): 2 consultas
# por rodada, no max. 1 rodada/90 min no bot (teto ~32 buscas/dia,
# ~960/mes — abaixo do free tier de 1.000/mes). Sem chave, a
# varredura segue so com RSS (fail-open).
CONSULTAS_TAVILY = (
    "Bitcoin cryptocurrency news rumor",
    "crypto hack breach exploit data leak dark web",
)
TAVILY_MAX_RESULTADOS = 5

# Dominios tratados como fonte confiavel nos resultados do Tavily
# (o estimador soma +15 para fonte confiavel). A fonte do item
# Tavily e o dominio do resultado — nao "Tavily".
FONTES_CONFIAVEIS_DOMINIOS = (
    "coindesk.com", "cointelegraph.com", "theblock.co", "decrypt.co",
    "reuters.com", "bloomberg.com", "nytimes.com", "cnbc.com",
    "binance.com", "coinbase.com", "kraken.com", "bitstamp.net",
    "theguardian.com", "forbes.com", "wsj.com", "ft.com",
    "coinjournal.net", "beincrypto.com", "cryptonews.com",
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
    "integra", "listagem", "listing", "reserva", "reserve", "queima",
    "burn", "pump",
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


def dominio_de_url(url):
    """Dominio (sem www.) de uma URL, ou ''."""
    try:
        host = (urlparse(str(url or "")).netloc or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def eh_dominio_confiavel(url):
    """True se o dominio (ou o dominio-pai) esta na allowlist."""
    dom = dominio_de_url(url)
    if not dom:
        return False
    return any(dom == d or dom.endswith("." + d)
               for d in FONTES_CONFIAVEIS_DOMINIOS)


def itens_tavily(resultados, consulta, agora_ts):
    """Normaliza resultados do Tavily p/ itens da varredura (mesmo
    formato dos itens RSS): titulo, url, resumo, fonte=dominio,
    publicado_ts. A fonte e o dominio do resultado (nao 'Tavily'):
    e o dominio que decide a confiabilidade no estimador. Sem data
    no resultado, vale o instante da coleta. Nunca levanta."""
    itens = []
    for res in (resultados or []):
        if not isinstance(res, dict):
            continue
        titulo = str(res.get("title") or "").strip()
        url = str(res.get("url") or "").strip()
        if not titulo and not url:
            continue
        data = None
        if res.get("published_date"):
            data = _parse_data(str(res.get("published_date")))
        itens.append({
            "titulo": titulo,
            "url": url,
            "resumo": str(res.get("content") or "")[:400],
            "fonte": dominio_de_url(url) or "Tavily",
            "fonte_busca": "tavily",
            "consulta": consulta,
            "publicado_ts": data or agora_ts,
        })
    return itens


# ---------------------------------------------------------------------------
# Classificacao por regras (fallback quando o LLM falha — fail-open)
# ---------------------------------------------------------------------------

def moedas_no_texto(texto):
    """Pares mencionados no texto (ordem de aparicao) — QUALQUER moeda,
    nao so as do leque: mapa dos majors + nomes de projeto + $TICKER
    e XXXUSDT + ticker em CAIXA ALTA no texto original (com stoplist
    de siglas comuns). O leque decide o peso depois
    (efeito_sentimento); aqui so se detecta a moeda afetada."""
    norm = _normalizar_txt(texto)
    achados = []

    def _add(par):
        # E-S03: so entra par valido (formato + base nao-stablecoin,
        # _par_valido pos-E-S02). "$USDT" / "USDTUSDT" no texto nao
        # vira par — o caso ENA nasceu de um par invalido aceito aqui
        # e na lista da LLM. Nenhum teste espera USDTUSDT.
        if par and _par_valido(par) and par not in achados:
            achados.append(par)

    for palavra, par in MOEDAS.items():
        if re.search(r"\b%s\b" % re.escape(palavra), norm):
            _add(par)
    for nome, simbolo in NOMES_MOEDAS.items():
        if re.search(r"\b%s\b" % re.escape(nome), norm):
            _add(simbolo + "USDT")
    for simbolo in re.findall(r"\$([a-z]{2,10})\b", norm):
        if simbolo.upper() not in STOPLIST_TICKER:
            _add(simbolo.upper() + "USDT")
    for simbolo in re.findall(r"\b([a-z]{2,12})usdt\b", norm):
        _add(simbolo.upper() + "USDT")
    # Ticker em caixa alta no texto original ("FET anuncia queima...").
    # Palpite, nao certeza: o LLM pode corrigir a moeda depois.
    for simbolo in re.findall(r"\b([A-Z]{2,10})\b", str(texto or "")):
        if simbolo not in STOPLIST_TICKER:
            # "RENDERUSDT" ja e o par; "FET" vira FETUSDT.
            _add(simbolo if simbolo.endswith("USDT") else simbolo + "USDT")
    return achados


def moeda_no_texto(texto):
    """Simbolo da moeda afetada (sem USDT), ex. 'FET', 'ARG', 'BTC' —
    ou None quando o texto nao identifica nenhuma moeda."""
    pares = moedas_no_texto(texto)
    if not pares:
        return None
    return pares[0].replace("USDT", "")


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


def classificar_evento(item):
    """(tipo_evento, motivo). Regras por palavras-chave na ordem de
    prioridade de PALAVRAS_TIPO_EVENTO; o LLM refina quando disponivel.
    Tipo e ortogonal a direcao: 'upgrade adiado' e upgrade negativo."""
    texto = "%s %s" % (item.get("titulo") or "", item.get("resumo") or "")
    norm = _normalizar_txt(texto)
    for tipo, palavras in PALAVRAS_TIPO_EVENTO:
        if _contem(norm, palavras):
            return tipo, "regras: pista de %s" % TIPOS_EVENTO[tipo]["rotulo"].lower()
    return "outro", "regras: sem pista de tipo de evento"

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


def _chave_boato_str(item):
    """Chave ESTAVEL de um boato p/ dedup entre varreduras:
    "PAR|palavras" (par + 4 primeiras palavras significativas do
    titulo normalizado — a mesma de ``_chave_boato``). O id do
    registro ("BOATO-<ts>-<n>") muda a cada rodada, entao o id
    sozinho nunca casa entre varreduras; a chave casa enquanto o
    boato for o mesmo. Sem par ou sem palavras, devolve ""
    (nao dedupavel — nao entra no conjunto)."""
    par, palavras = _chave_boato(item)
    if not par or not palavras:
        return ""
    return "%s|%s" % (par, palavras)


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
# Leque: 2 vagas do grupo, sem ancora fixa (P1; max. 2 moedas por vez)
# ---------------------------------------------------------------------------

# Bases que nunca sao alvo de trade: stablecoins (e vazio). Um par como
# USDTUSDT ("USDT" + "USDT") passa no regex de formato mas nao e uma moeda.
_BASES_INVALIDAS_PAR = {"USDT", "USDC", "BUSD", "DAI", "TUSD", "USD", ""}


def par_valido(par):
    """Par de trade valido: formato XXXUSDT com base de ao menos 2 letras
    que nao seja stablecoin. Publico para o bot validar o par do gatilho
    de boato antes de avaliar (E-F1)."""
    if not isinstance(par, str):
        return False
    if re.fullmatch(r"[A-Z]{2,12}USDT", par) is None:
        return False
    base = par[:-4]
    return len(base) >= 2 and base not in _BASES_INVALIDAS_PAR


def _par_valido(par):
    return par_valido(par)


# Bases que nunca podem ser a moeda de um par (mesmo conjunto de E-S02
# — manter sincronizado se a lista mudar): a base nunca pode ser a
# propria moeda de cotacao.
_BASES_INVALIDAS = ("USDT", "USDC", "DAI", "BUSD", "FDUSD", "TUSD", "USD")


def normalizar_par_candidato(valor):
    """Par XXXUSDT valido a partir de um candidato bruto (LLM ou texto)
    — ou None. Aceita "ENA", "ENAUSDT", "enausdt", " ENAUSDT ";
    rejeita base stablecoin/fiat e qualquer formato fora de
    [A-Z]{2,12}USDT. A validacao final e _par_valido (pos-E-S02).
    Nunca levanta."""
    try:
        v = str(valor or "").strip().upper()
    except Exception:
        return None
    if not v:
        return None
    if v.endswith("USDT"):
        v = v[:-4]
    if not v or v in _BASES_INVALIDAS:
        return None
    par = v + "USDT"
    return par if _par_valido(par) else None

def _leque_migrar_antigo(leque):
    """Migra o formato antigo {'ancora': ..., 'segunda_vaga': ...} p/ o
    novo {'vagas': [...], 'historico': [...]}. Devolve a lista de vagas
    (o BTC perde a protecao, nao o slot)."""
    vagas = []
    antiga = (leque or {}).get("ancora")
    if _par_valido(antiga):
        vagas.append({"par": antiga, "motivo": "ancora antiga (migrada P1)",
                      "decidido_ts": 0, "decidido_por": "migracao"})
    seg = (leque or {}).get("segunda_vaga")
    if isinstance(seg, dict) and _par_valido(seg.get("par")):
        vagas.append({"par": seg["par"], "motivo": seg.get("motivo") or "",
                      "decidido_ts": seg.get("decidido_ts") or 0,
                      "decidido_por": seg.get("decidido_por") or "grupo"})
    return vagas[:LEQUE_MAX_MOEDAS]


def leque_pares(dados):
    """Pares do leque (P1: 2 vagas do grupo, sem ancora fixa). Sem chave
    'leque' valida: o leque legado (BTC/ETH/SOL/BNB) — fail-open, nao e
    escolha do grupo. Leque antigo ({'ancora': ..., 'segunda_vaga': ...})
    migra em leitura: a ancora vira vaga 1 e a segunda vira vaga 2 (o BTC
    perde a protecao, nao o slot)."""
    leque = (dados or {}).get("leque")
    if not isinstance(leque, dict):
        return list(LEQUE_LEGADO)
    vagas = leque.get("vagas")
    if isinstance(vagas, list):
        pares = []
        for v in vagas:
            par = v.get("par") if isinstance(v, dict) else v
            if _par_valido(par) and par not in pares:
                pares.append(par)
        return pares[:LEQUE_MAX_MOEDAS]
    # Formato antigo: migra e projeta p/ pares (strings — leque_pares
    # devolve pares, nao dicts de vaga).
    return [v.get("par") for v in _leque_migrar_antigo(leque)
            if isinstance(v, dict) and _par_valido(v.get("par"))][:LEQUE_MAX_MOEDAS]


def leque_contem(par, dados):
    return par in leque_pares(dados)


def leque_resumo(dados):
    """Linha curta para relatorios: 'FETUSDT + NEARUSDT (2 vagas do grupo)'.

    Sem chave 'leque' valida (B2 ilegivel ou arquivo sem a chave),
    NAO renderiza o legado como se fosse escolha do grupo: o 2o item
    do legado (ETHUSDT) nao e uma vaga decidida. Devolve uma linha
    honesta — as vagas sao desconhecidas, nao vazias nem ETH."""
    leque = (dados or {}).get("leque")
    if not isinstance(leque, dict):
        return "vagas do grupo desconhecidas — B2 ilegível"
    pares = leque_pares(dados)
    if len(pares) > 1:
        return "%s + %s (2 vagas do grupo)" % (pares[0], pares[1])
    if len(pares) == 1:
        return "%s (1 vaga; outra vazia)" % pares[0]
    return "leque vazio (o grupo ainda nao escolheu as 2 vagas)"


def definir_vaga(dados, par, motivo, agora=None, vaga=None, travar=None,
                destravar=False):
    """O grupo escolhe (ou troca) UMA vaga do leque (P1: sem ancora fixa;
    qualquer par pode ocupar qualquer vaga, inclusive o BTC). (ok, msg).
    Regras: par XXXUSDT valido; motivo obrigatorio (fica registrado).
    vaga: indice 0/1 da vaga a trocar; None = preenche a vazia, ou troca
    a mais antiga NAO travada (nunca despeja vaga travada por sugestao;
    se todas travadas, recusa). A troca vai para 'historico' (teto 50).
    Nao salva no B2 — quem chama salva (ver definir_vaga_b2).
    TRAVA (Danilo 14:24): vaga com travada=True nao e substituida
    por outro par (a trava e contra a troca a cada varredura, nao
    contra moeda melhor — o grupo decide a troca via ponte);
    destravar=True autoriza a substituicao (decisao explicita do
    grupo). travar (str, motivo) semeia a trava na vaga colocada,
    SO quando o leque nasceu vazio nesta chamada."""
    if not _par_valido(par):
        return False, "par invalido: %r (esperado XXXUSDT)" % (par,)
    if not (motivo or "").strip():
        return False, "motivo obrigatorio para escolher a vaga"
    if not isinstance(dados, dict):
        return False, "dados invalidos"
    agora_ts = _para_ts(agora)
    leque = dados.get("leque")
    if not isinstance(leque, dict):
        leque = {"vagas": [], "historico": []}
        dados["leque"] = leque
    vagas = leque.get("vagas")
    if not isinstance(vagas, list):
        # Migra o formato antigo em escrita: ancora -> vaga 1, segunda -> vaga 2.
        vagas = _leque_migrar_antigo(leque)
        leque["vagas"] = vagas
        leque.pop("ancora", None)
        leque.pop("segunda_vaga", None)
    _tinha_vagas = len(vagas) > 0
    if par in [v.get("par") for v in vagas if isinstance(v, dict)]:
        return False, "%s ja esta no leque" % par
    if vaga is None:
        if len(vagas) < LEQUE_MAX_MOEDAS:
            idx = len(vagas)
        else:
            # Leque cheio: troca a mais antiga entre as NAO travadas.
            # Nunca despejar vaga travada por sugestao (bug do leque
            # 10-11/12: a mais antiga era o BTW travado e a troca era
            # recusada antes de qualquer escrita — 5 ACEITARs perdidos).
            # destravar=True (decisao explicita do grupo) suspende o
            # filtro: todas as vagas voltam a ser elegiveis.
            livres = [i for i, v in enumerate(vagas)
                      if destravar
                      or not (isinstance(v, dict) and v.get("travada"))]
            if not livres:
                return False, ("todas as vagas travadas — so o grupo "
                               "destrava (entrada, score < 3 ou decisao explicita)")
            idx = min(livres,
                      key=lambda i: (vagas[i] or {}).get("decidido_ts") or 0)
    else:
        try:
            idx = int(vaga)
        except (TypeError, ValueError):
            return False, "vaga invalida: %r (0 ou 1)" % (vaga,)
        if idx < 0 or idx >= LEQUE_MAX_MOEDAS:
            return False, "vaga invalida: %r (0 ou 1)" % (vaga,)
    anterior = vagas[idx] if idx < len(vagas) else None
    if (isinstance(anterior, dict) and anterior.get("travada")
            and not destravar):
        # TRAVA DA VAGA (Danilo 14:24): a vaga travada nao e
        # substituida por sugestao de outra moeda — so o grupo
        # destrava (entrada no par, score < 3 ou decisao explicita).
        return False, ("vaga %d travada em %s desde %s (%s) — so o grupo "
                       "destrava (entrada, score < 3 ou decisao explicita)"
                       % (idx, anterior.get("par"),
                          anterior.get("travada_em") or 0,
                          str(anterior.get("motivo_trava") or "")[:80]))
    if isinstance(anterior, dict) and _par_valido(anterior.get("par")):
        hist = leque.get("historico")
        if not isinstance(hist, list):
            hist = []
            leque["historico"] = hist
        hist.append({"par": anterior["par"], "motivo": anterior.get("motivo") or "",
                     "decidido_ts": anterior.get("decidido_ts") or 0,
                     "saiu_ts": agora_ts,
                     "motivo_saida": "trocada por %s: %s" % (par, motivo)})
        leque["historico"] = hist[-LEQUE_HISTORICO_MAX:]
    nova = {"par": par, "motivo": motivo, "decidido_ts": agora_ts,
            "decidido_por": "grupo"}
    if idx < len(vagas):
        vagas[idx] = nova
    else:
        vagas.append(nova)
    leque["vagas"] = vagas[:LEQUE_MAX_MOEDAS]
    if travar and not _tinha_vagas and idx < len(leque["vagas"]):
        # TRAVA-SEMENTE (Danilo 14:24): semeia a trava SO no
        # nascimento do leque (vagas vazias antes desta chamada)
        # — a vaga colocada agora fica travada ate o grupo decidir
        # a entrada ou o score deteriorar. Nunca trava vaga de
        # leque ja existente.
        leque["vagas"][idx]["travada"] = True
        leque["vagas"][idx]["travada_em"] = agora_ts
        leque["vagas"][idx]["motivo_trava"] = str(travar)[:200]
    return True, "vaga %d: %s (%s)" % (idx, par, motivo)


def definir_segunda_vaga(dados, par, motivo, agora=None):
    """DEPRECIADO (P1): a 'segunda vaga' nao existe mais — o leque tem 2
    vagas sem ancora. Delega p/ definir_vaga (preenche a vazia ou troca
    a mais antiga). Mantido p/ compatibilidade com chamadores antigos."""
    return definir_vaga(dados, par, motivo, agora)


def vaga_travada(dados):
    """A vaga travada do leque (dict), ou None. Puro: nao toca rede."""
    leque = (dados or {}).get("leque")
    if not isinstance(leque, dict):
        return None
    for vaga in (leque.get("vagas") or []):
        if isinstance(vaga, dict) and vaga.get("travada"):
            return vaga
    return None


def liberar_trava(dados, par, motivo):
    """Libera a trava da vaga de `par` (a vaga CONTINUA no leque).
    Devolve (ok, msg): ok=True e msg='sem trava' quando a vaga nao
    estava travada (nada a fazer — o chamador NAO precisa salvar);
    ok=True e msg='liberada: ...' quando limpou as flags (o chamador
    SALVA); ok=False quando o par nao esta no leque. Puro."""
    if not _par_valido(par):
        return False, "par invalido: %r" % (par,)
    leque = (dados or {}).get("leque")
    if not isinstance(leque, dict):
        return False, "sem chave 'leque'"
    for vaga in (leque.get("vagas") or []):
        if isinstance(vaga, dict) and vaga.get("par") == par:
            if not vaga.get("travada"):
                return True, "sem trava"
            vaga.pop("travada", None)
            vaga.pop("travada_em", None)
            vaga.pop("motivo_trava", None)
            return True, "liberada: %s (%s)" % (par, motivo or "")
    return False, "%s nao esta no leque" % par


def definir_vaga_b2(b2_get, b2_existe, b2_put, par, motivo, agora=None,
                    vaga=None, travar=None, destravar=False):
    """Versao com B2 de definir_vaga. True so quando o B2 confirmou a
    escrita. B2 ilegivel -> False, nada escrito. Ausente nos DOIS
    lados (FileNotFoundError do get) -> CRIA a chave do zero (o
    leque nasce no R2 via b2_salvar, que espelha). Vaga travada
    -> False, salvo destravar=True (decisao explicita do grupo)."""
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return False
    ok, _msg = definir_vaga(dados, par, motivo, agora, vaga,
                            travar=travar, destravar=destravar)
    if not ok:
        return False
    return _salvar_estudos(b2_put, dados)


def definir_segunda_vaga_b2(b2_get, b2_existe, b2_put, par, motivo, agora=None):
    """DEPRECIADO (P1): delega p/ definir_vaga_b2. Ver definir_vaga."""
    return definir_vaga_b2(b2_get, b2_existe, b2_put, par, motivo, agora)


# ---------------------------------------------------------------------------
# Gatilho boato >=60% -> vaga do leque (P1: sem ancora fixa)
# ---------------------------------------------------------------------------

def garantir_leque_inicial(dados, agora=None, travar=None):
    """Cria a chave "leque" quando ela nao existe (ou e invalida):
    leque VAZIO (2 vagas a escolher pelo grupo — P1, sem ancora fixa).
    travar (dict {"par", "motivo"} ou None): semeia a vaga 1 TRAVADA
    no par (LEQUE-R2, Danilo 14:24) — SO no nascimento do leque;
    na migracao do formato antigo a trava e ignorada.
    Devolve True so quando CRIOU (ou MIGROU o formato antigo).
    Sem isso o leque "aberto" nunca existia ao vivo: leque_pares
    caia no LEGADO (BTC/ETH/SOL/BNB) para sempre, porque o unico
    escritor da chave era a rotacao pos-entrada aprovada — e a
    rotacao so acontecia para moeda que ja estava no leque.
    Quem chama salva no B2 (a varredura ja salva no fim)."""
    if not isinstance(dados, dict):
        return False
    leque = dados.get("leque")
    if isinstance(leque, dict) and isinstance(leque.get("vagas"), list):
        return False
    if isinstance(leque, dict) and (_par_valido(leque.get("ancora"))
                                    or isinstance(leque.get("segunda_vaga"), dict)):
        # Formato antigo: migra em escrita (ancora -> vaga 1, segunda -> vaga 2).
        dados["leque"] = {"vagas": _leque_migrar_antigo(leque),
                          "historico": leque.get("historico")
                          if isinstance(leque.get("historico"), list) else []}
        return True
    vagas = []
    if isinstance(travar, dict) and _par_valido(travar.get("par")):
        # TRAVA-SEMENTE (Danilo 14:24): o leque nasce com a vaga 1
        # travada no par do veredito vigente (BTWUSDT) — a trava
        # nasce junto com a chave, via R2. A 2a vaga fica aberta.
        vagas.append({"par": travar["par"],
                      "motivo": str(travar.get("motivo") or "")[:200],
                      "decidido_ts": _para_ts(agora),
                      "decidido_por": "grupo",
                      "travada": True,
                      "travada_em": _para_ts(agora),
                      "motivo_trava": str(travar.get("motivo") or "")[:200]})
    dados["leque"] = {"vagas": vagas, "historico": []}
    return True


def efeito_boato(par, dados, agora=None):
    """(delta, motivo, detalhes) do BOATO de um par, IGNORANDO o
    leque. Efeito_sentimento devolve 0 fora do leque — certo para o
    ciclo normal, errado para o gatilho: o boato >=60% de uma moeda
    fora do leque precisa pesar (+/-1) na avaliacao imediata dela.
    Mesma matematica (janela 24h, fator_peso, aprendizado por moeda,
    trava +/-1); so nao aplica o corte "fora do leque"."""
    agora_ts = _para_ts(agora)
    soma = 0.0
    detalhes = []
    mult_apr, motivo_apr = peso_aprendizado_moeda(par, dados)
    lista = (dados or {}).get("boatos")
    if isinstance(lista, list):
        for item in lista:
            if not isinstance(item, dict) or item.get("par") != par:
                continue
            ts = item.get("publicado_ts") or item.get("registrado_ts") or 0
            if agora_ts - int(ts) > JANELA_BOATO_SEG:
                continue
            direcao = 1 if item.get("sentimento") == "positivo" else (
                -1 if item.get("sentimento") == "negativo" else 0)
            if not direcao:
                continue
            fator = float(item.get("fator_peso") or 0.0) * mult_apr
            soma += direcao * fator
            detalhes.append(("BOATO %d%% %s [%s] (%s, %s)"
                             % (int(item.get("probabilidade") or 0),
                                item.get("sentimento"),
                                TIPOS_EVENTO.get(
                                    item.get("tipo_evento") or "outro",
                                    TIPOS_EVENTO["outro"])["rotulo"],
                                item.get("fonte") or "?",
                                item.get("titulo") or ""))[:140])
    soma = max(-2.0, min(2.0, soma))
    delta = 1 if soma >= 1.0 else (-1 if soma <= -1.0 else 0)
    motivo = ("boato %+d (soma ponderada %+.2f, %d sinal(is) recente(s)%s)"
              % (delta, soma, len(detalhes),
                 "; " + motivo_apr if motivo_apr else "") if detalhes
              else "sem boato recente para %s" % par)
    return delta, motivo, detalhes


def boatos_fortes_pendentes(dados, agora=None):
    """Boatos que DISPARAM o gatilho agora: tipo boato, p>=60%,
    sentimento positivo ou negativo, par valido, FORA do leque,
    fresco (24h) e ainda nao avaliado pelo grupo (id fora de
    "gatilhos_boato_avaliados"). Ordem: maior p primeiro. Nao
    marca nada como avaliado — quem marca e o bot, DEPOIS de
    registrar a decisao do grupo (ver marcar_boato_avaliado)."""
    agora_ts = _para_ts(agora)
    avaliados = (dados or {}).get("gatilhos_boato_avaliados")
    vistos = set(avaliados) if isinstance(avaliados, list) else set()
    lista = (dados or {}).get("boatos")
    fortes = []
    if isinstance(lista, list):
        for item in lista:
            if not isinstance(item, dict):
                continue
            if item.get("tipo") != "boato":
                continue
            if (item.get("probabilidade") or 0) < LIMIAR_BOATO_FATO:
                continue
            if (item.get("sentimento") or "") not in ("positivo", "negativo"):
                continue
            par = item.get("par")
            if not _par_valido(par):
                continue
            if leque_contem(par, dados):
                continue
            ts = item.get("publicado_ts") or item.get("registrado_ts") or 0
            if agora_ts - int(ts) > JANELA_BOATO_SEG:
                continue
            item_id = item.get("id")
            if not item_id or item_id in vistos:
                continue
            fortes.append(item)
    fortes.sort(key=lambda i: int(i.get("probabilidade") or 0), reverse=True)
    return fortes


def marcar_boato_avaliado(dados, boato_id):
    """Marca um boato como avaliado pelo grupo (teto 200). So chamar
    DEPOIS de registrar a decisao em decisoes_grupo. "Adiado" (sem
    vaga livre, sem dados, B2 falhou) NAO marca: tenta de novo na
    proxima varredura, enquanto o boato estiver fresco."""
    if not isinstance(dados, dict) or not boato_id:
        return False
    lista = dados.get("gatilhos_boato_avaliados")
    if not isinstance(lista, list):
        lista = []
        dados["gatilhos_boato_avaliados"] = lista
    if boato_id not in lista:
        lista.append(boato_id)
    dados["gatilhos_boato_avaliados"] = lista[-GATILHOS_BOATO_AVALIADOS_MAX:]
    return True


def montar_registro_rotacao_boato(par, lado, score_tecnico, delta_boato,
                                  score_ajustado, limiar, boato, contribs,
                                  consenso, motivo, agora=None, fontes=None):
    """Monta o registro de decisoes_grupo da avaliacao do gatilho
    (tipo "rotacao_boato") — mesmo envelope da decisao de entrada
    (GRUPO_DECIDE.md §5), com o boato que disparou e o score
    ajustado. Quem grava e o bot (_grupo_registrar_decisao)."""
    agora_ts = _para_ts(agora)
    return {
        "tipo": "rotacao_boato",
        "ts": _ts_iso(agora_ts),
        "ts_epoch": agora_ts,
        "simbolo": par,
        "lado": lado,
        "score": score_tecnico,
        "score_ajustado": score_ajustado,
        "delta_boato": delta_boato,
        "limiar": limiar,
        "boato": {
            "id": (boato or {}).get("id"),
            "titulo": (boato or {}).get("titulo"),
            "probabilidade": (boato or {}).get("probabilidade"),
            "fonte": (boato or {}).get("fonte"),
            "url": (boato or {}).get("url"),
            "tipo_evento": (boato or {}).get("tipo_evento"),
            "fontes": list(fontes or []),
            "sentimento": (boato or {}).get("sentimento"),
        },
        "contribuicoes": contribs or {},
        "agentes": {(_n): ((_c or {}).get("voto") if isinstance(_c, dict) else None)
                    for _n, _c in (contribs or {}).items()},
        "veto": next((_n for _n, _c in (contribs or {}).items()
                      if isinstance(_c, dict) and _c.get("voto") == "veto"), None),
        "consenso": consenso,
        "motivo": motivo,
    }


# ---------------------------------------------------------------------------
# Aprendizado por moeda: erros e acertos calibram o peso do sentimento
# ---------------------------------------------------------------------------

def peso_aprendizado_moeda(par, dados):
    """(multiplicador 0,5-1,5, motivo). Taxa de acerto da moeda em
    trades fechados: 0,5 + taxa (50% -> 1,0; 100% -> 1,5; 0% -> 0,5).
    Com menos de 5 trades fechados, 1,0 — sem amostra, sem confianca
    inventada. Moeda sem registro: 1,0."""
    desempenho = (dados or {}).get("desempenho_moedas") or {}
    reg = desempenho.get(par) if isinstance(desempenho, dict) else None
    if not isinstance(reg, dict):
        return 1.0, ""
    n = int(reg.get("n") or 0)
    if n < DESEMPENHO_MIN_AMOSTRA:
        return 1.0, ""
    vitorias = int(reg.get("vitorias") or 0)
    taxa = vitorias / float(n)
    mult = max(0.5, min(1.5, 0.5 + taxa))
    return mult, ("aprendizado %s: %d trades, %d vitorias (%.0f%%), "
                  "multiplicador x%.2f" % (par, n, vitorias, 100.0 * taxa, mult))


def registrar_resultado_moeda(dados, par, pnl, resultado, agora=None):
    """Registra UM trade fechado da moeda em 'desempenho_moedas'
    (junto com 'decisoes_grupo' no mesmo estudos_mercado.json).
    resultado: 'ganho' | 'perda' | 'zero'; pnl em USDT (negativo na
    perda). (ok, msg). Nao salva no B2 — ver
    registrar_resultado_moeda_b2."""
    if not _par_valido(par):
        return False, "par invalido: %r" % (par,)
    if resultado not in ("ganho", "perda", "zero"):
        return False, "resultado invalido: %r" % (resultado,)
    try:
        pnl = float(pnl)
    except (TypeError, ValueError):
        return False, "pnl invalido: %r" % (pnl,)
    if not isinstance(dados, dict):
        return False, "dados invalidos"
    desempenho = dados.get("desempenho_moedas")
    if not isinstance(desempenho, dict):
        desempenho = {}
        dados["desempenho_moedas"] = desempenho
    reg = desempenho.get(par)
    if not isinstance(reg, dict):
        reg = {"n": 0, "vitorias": 0, "derrotas": 0, "pnl_total": 0.0}
        desempenho[par] = reg
    reg["n"] = int(reg.get("n") or 0) + 1
    if resultado == "ganho":
        reg["vitorias"] = int(reg.get("vitorias") or 0) + 1
    elif resultado == "perda":
        reg["derrotas"] = int(reg.get("derrotas") or 0) + 1
    reg["pnl_total"] = float(reg.get("pnl_total") or 0.0) + pnl
    reg["ultimo_resultado"] = resultado
    reg["ultimo_pnl"] = pnl
    reg["atualizado_ts"] = _para_ts(agora)
    return True, "desempenho %s: %d trades, pnl total %+.2f USDT" % (
        par, reg["n"], reg["pnl_total"])


def registrar_resultados_moeda_lote(b2_get, b2_existe, b2_put, resultados, agora=None):
    """Aplica N resultados de trades fechados a 'desempenho_moedas' e salva UMA vez.
    Mesma aritmética de registrar_resultado_moeda por trade (n/vitorias/derrotas/
    pnl_total/ultimo_resultado/ultimo_pnl/atualizado_ts). Usado só pelo backfill;
    o caminho ao vivo (um trade por vez) não muda. resultados: lista de
    (par, pnl, resultado) em ordem cronológica. Devolve (ok, msg)."""
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or not isinstance(dados, dict):
        return False, "estudos ilegíveis; nada escrito"
    for par, pnl, resultado in resultados:
        registrar_resultado_moeda(dados, par, pnl, resultado, agora)
    ok = _salvar_estudos(b2_put, dados)
    return bool(ok), ("desempenho atualizado em lote: %d trades" % len(resultados)) if ok else "falha ao salvar estudos"


def registrar_resultado_moeda_b2(b2_get, b2_existe, b2_put, par, pnl,
                                 resultado, agora=None):
    """Versao com B2 de registrar_resultado_moeda. True so quando o B2
    confirmou a escrita; B2 ilegivel -> False, nada escrito."""
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return False
    ok, _msg = registrar_resultado_moeda(dados, par, pnl, resultado, agora)
    if not ok:
        return False
    return _salvar_estudos(b2_put, dados)


# ---------------------------------------------------------------------------
# Alerta fora do leque: evento forte numa moeda que o trader nao opera
# ---------------------------------------------------------------------------

def evento_eh_forte(item):
    """Evento forte = boato com p>=60% OU noticia confirmada de alto
    impacto (tipo da taxonomia, sem ser 'outro'), com sentimento
    positivo ou negativo. Neutro nunca alerta."""
    if (item.get("sentimento") or "") not in ("positivo", "negativo"):
        return False
    if item.get("tipo") == "boato":
        return (item.get("probabilidade") or 0) >= LIMIAR_BOATO_FATO
    return (item.get("tipo_evento") or "outro") in TIPOS_ALTO_IMPACTO


def texto_alerta_fora_do_leque(item):
    """Texto pronto para Telegram (texto + voz): curto, com moeda,
    tipo de evento, fonte, probabilidade e URL. SO UM AVISO: o
    Danilo nao decide nem age (o chat do trader e so leitura) — o
    texto diz o que o grupo vai fazer, nunca pergunta nada."""
    moeda = item.get("moeda") or (item.get("par") or "").replace("USDT", "") or "?"
    tipo = TIPOS_EVENTO.get(item.get("tipo_evento") or "outro", TIPOS_EVENTO["outro"])
    if item.get("tipo") == "boato":
        forca = "boato com p=%d%% (≥60%%: tratado como fato)" % int(item.get("probabilidade") or 0)
        acao = ("O grupo vai avaliar %s para a segunda vaga agora "
                "e avisa aqui o que decidiu." % moeda)
    else:
        forca = "noticia confirmada de alto impacto"
        acao = ("O grupo vai avaliar %s para a segunda vaga agora "
                "e avisa aqui o que decidiu." % moeda)
    ts = item.get("publicado_ts") or item.get("registrado_ts") or 0
    quando = _ts_iso(ts) if ts else "horario nao informado"
    texto = ("🚨 Sentimento fora do leque: %s — %s: %s (%s, %s, %s). "
             "%s %s"
             % (tipo["rotulo"], moeda, (item.get("titulo") or "")[:120],
                forca, item.get("fonte") or "?", quando,
                acao, item.get("url") or ""))
    return texto[:600]


def alertas_fora_do_leque(itens, dados, agora=None):
    """Alertas novos para eventos fortes fora do leque. (lista de
    alertas). Cada alerta: item_id, texto, moeda, par, tipo_evento,
    probabilidade, fonte, url, titulo. Dedup por id em
    dados['alertas_enviados'] (teto 200): o mesmo evento nunca alerta
    duas vezes. Itens sem moeda identificada nao alertam (sem alvo).
    NAO envia nada: quem envia e o bot (gancho na PR 2), com
    _tg_enviar_com_voz (texto + voz)."""
    agora_ts = _para_ts(agora)
    enviados = (dados or {}).get("alertas_enviados")
    if not isinstance(enviados, list):
        enviados = []
        if isinstance(dados, dict):
            dados["alertas_enviados"] = enviados
    vistos = set(enviados)
    # Dedup por CONTEUDO: o mesmo boato em 2 fontes vira 2 registros
    # (comportamento da #85), mas o Danilo recebe UM alerta por evento.
    vistos_conteudo = set()
    alertas = []
    for item in itens or []:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if not item_id or item_id in vistos:
            continue
        par = item.get("par")
        if par and leque_contem(par, dados):
            continue
        if not (item.get("moeda") or par):
            continue
        if not evento_eh_forte(item):
            continue
        chave_conteudo = ((item.get("moeda") or par or "?"),
                          item.get("tipo_evento") or "outro",
                          _normalizar_txt(item.get("titulo") or "")[:80])
        if chave_conteudo in vistos_conteudo:
            # Mesmo evento ja alertado nesta leva: marca o id como
            # enviado (nao alerta de novo) e segue sem duplicar.
            vistos.add(item_id)
            enviados.append(item_id)
            continue
        vistos_conteudo.add(chave_conteudo)
        alertas.append({
            "item_id": item_id,
            "texto": texto_alerta_fora_do_leque(item),
            "moeda": item.get("moeda") or (par or "").replace("USDT", ""),
            "par": par,
            "tipo_evento": item.get("tipo_evento") or "outro",
            "probabilidade": int(item.get("probabilidade") or 0),
            "fonte": item.get("fonte") or "?",
            "url": item.get("url") or "",
            "titulo": (item.get("titulo") or "")[:160],
            "registrado_ts": agora_ts,
        })
        vistos.add(item_id)
        enviados.append(item_id)
    if isinstance(dados, dict):
        dados["alertas_enviados"] = enviados[-ALERTAS_ENVIADOS_MAX:]
    return alertas


# ---------------------------------------------------------------------------
# B2: carregar/salvar estudos_mercado.json (mesmo envelope da #83)
# ---------------------------------------------------------------------------

def carregar_estudos(b2_get, b2_existe):
    """(dados, erro): o dict inteiro de estudos_mercado.json (as outras
    chaves — cruzamentos, limiar — sao preservadas na escrita). Ausente
    -> ({}, False) — FileNotFoundError do get tambem vira ({}, False)
    (LEQUE-R2: ausente nos DOIS lados nao e erro, e "criar do zero").
    Ilegivel/corrompido -> (None, True): quem chama NAO sobrescreve
    e tenta de novo depois (mesma regra da #79/#83)."""
    try:
        bruto = b2_get(ESTUDOS_CHAVE)
    except FileNotFoundError:
        # LEQUE-R2: ausente nos DOIS lados (o adaptador estrito do
        # bot levanta FileNotFoundError quando R2 404 + B2 404) —
        # o arquivo ainda nao existe em lugar nenhum, nao e erro
        # de leitura: o chamador parte de {} e CRIA a chave.
        return {}, False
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
    enviados = dados.get("alertas_enviados")
    if isinstance(enviados, list):
        dados["alertas_enviados"] = enviados[-ALERTAS_ENVIADOS_MAX:]
    leque = dados.get("leque")
    if isinstance(leque, dict) and isinstance(leque.get("historico"), list):
        leque["historico"] = leque["historico"][-LEQUE_HISTORICO_MAX:]


# ---------------------------------------------------------------------------
# Efeito no analista (o que a #83 faz com cruzamento, aqui com sentimento)
# ---------------------------------------------------------------------------

def efeito_sentimento(par, dados, agora=None):
    """(delta, motivo, detalhes). delta em -1/0/+1: soma por par os
    sinais recentes — noticia (6h) e boato (24h) — direcao x fator, e
    trava em +/-1. Delta 0 = sem sinal liquido. Nunca decide sozinho:
    a entrada continua exigindo score >= limiar + cadeia + veto."""
    agora_ts = _para_ts(agora)
    if not leque_contem(par, dados):
        return 0, ("fora do leque (peso zero): %s nao esta no leque atual (%s)"
                   % (par, leque_resumo(dados))), []
    soma = 0.0
    detalhes = []
    mult_apr, motivo_apr = peso_aprendizado_moeda(par, dados)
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
            fator = float(item.get("fator_peso") or 0.0) * mult_apr
            soma += direcao * fator
            rotulo = "BOATO %d%%" % int(item.get("probabilidade") or 0) \
                if item.get("tipo") == "boato" else "noticia"
            tipo_rot = TIPOS_EVENTO.get(
                item.get("tipo_evento") or "outro",
                TIPOS_EVENTO["outro"])["rotulo"]
            detalhes.append(("%s %s [%s] (%s, %s)"
                             % (rotulo, item.get("sentimento"), tipo_rot,
                                item.get("fonte") or "?",
                                item.get("titulo") or ""))[:140])
    soma = max(-2.0, min(2.0, soma))
    delta = 1 if soma >= 1.0 else (-1 if soma <= -1.0 else 0)
    motivo = ("sentimento %+d (soma ponderada %+.2f, %d sinal(is) recente(s)%s)"
              % (delta, soma, len(detalhes),
                 "; " + motivo_apr if motivo_apr else "") if detalhes
              else "sem sinal de sentimento recente")
    return delta, motivo, detalhes


def linha_sentimento_prompt(par, dados, agora=None):
    """Linha somada ao prompt do LLM do analista (espelho de
    linha_cruzamento_prompt da #83). "" sem sinal — o prompt nao muda.
    Boato aparece com probabilidade e fonte; nunca como fato."""
    delta, motivo, detalhes = efeito_sentimento(par, dados, agora)
    if delta == 0 or not detalhes:
        return ""
    base = (par or "?").replace("USDT", "")
    nome, simbolo = PARES.get(par, (base, base))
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
        return ("📰 Sentimento — 24h\nSem noticias/boatos nas ultimas 24h."
                "\nLeque: %s" % leque_resumo(dados))
    total_linhas.append("Leque: %s" % leque_resumo(dados))
    tipos = {}
    for chave in ("noticias", "boatos"):
        lista = (dados or {}).get(chave) or []
        for item in lista:
            if isinstance(item, dict) and (item.get("registrado_ts") or 0) >= corte:
                tipo = item.get("tipo_evento") or "outro"
                tipos[tipo] = tipos.get(tipo, 0) + 1
    if tipos:
        total_linhas.append("Eventos por tipo: " + ", ".join(
            "%s %d" % (TIPOS_EVENTO.get(t, TIPOS_EVENTO["outro"])["rotulo"], n)
            for t, n in sorted(tipos.items())))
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
        "(lista com os pares XXXUSDT citados — qualquer moeda da Binance, "
        "nao so BTC/ETH/SOL/BNB), tipo_evento (queima_token|seguranca|vazamento_dados|lancamento_ia|"
        "parceria|listagem|upgrade|fan_token|outro), moeda (simbolo sem "
        "USDT, ex. BTC, FET, ARG — '' quando nao identificada), "
        "boato (true quando o texto especula algo nao confirmado, false "
        "quando e fato noticiado), probabilidade (0-100: chance de o boato "
        "virar fato; 0 quando nao e boato), motivo (curto, em pt-BR).",
        "Regras: sem moeda citada, moedas=[]. Boato SEMPRE marcado como "
        "boato, nunca como fato. Probabilidade com base em fonte, "
        "corroboracao e plausibilidade — nunca 0 ou 100 para boato. "
        "Tipo de evento pela taxonomia: queima de token, lançamento de "
        "IA/produto, parceria, listagem em corretora, upgrade/hard fork, "
        "fan token, seguranca (hack/breach), vazamento de dados, outro.",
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
        moedas_llm_brutas = [m for m in (entrada.get("moedas") or [])
                             if isinstance(m, str)]
        moedas = []
        for _m in moedas_llm_brutas:
            _p = normalizar_par_candidato(_m)
            if _p and _p not in moedas:
                moedas.append(_p)
        prob = entrada.get("probabilidade")
        try:
            prob = int(prob) if prob is not None else 0
        except (TypeError, ValueError):
            prob = 0
        tipo_ev = entrada.get("tipo_evento")
        if tipo_ev not in TIPOS_EVENTO:
            tipo_ev = None  # invalido: as regras decidem o tipo depois
        moeda_llm = entrada.get("moeda")
        _m = str(moeda_llm or "").strip().upper()
        if _m.endswith("USDT"):
            _m = _m[:-4]
        moeda_llm = _m[:12] or None
        if moeda_llm in _BASES_INVALIDAS:
            moeda_llm = None  # a LLM devolveu a stablecoin, nao a moeda do boato
        resultados[idx] = {
            "sentimento": sentimento,
            "moedas": moedas,
            "moedas_llm": moedas_llm_brutas,
            "boato": bool(entrada.get("boato")),
            "probabilidade": max(0, min(100, prob)),
            "motivo": str(entrada.get("motivo") or "llm")[:200],
            "tipo_evento": tipo_ev,
            "moeda": moeda_llm,
        }
    if not resultados:
        return {}, 0, "llm_sem_resultado_valido"
    return resultados, 1, None


# ---------------------------------------------------------------------------
# Varredura periodica (o bot chama a cada ~20 min, 24h)
# ---------------------------------------------------------------------------

def coletar_varredura(http_get, b2_get, b2_existe, agora=None):
    """Fase 1 da varredura (SEM LLM): busca os feeds, separa os itens
    novos/relevantes para o lote e classifica por regras o resto.

    Devolve ``(candidatos_llm, novos_registros, resumo_base, erro)``.
    ``erro=True`` = B2 ilegivel (nada foi escrito, a varredura
    aborta). ``candidatos_llm`` sao os itens para o lote (cada um
    com ``par`` e ``eh_boato_candidato`` ja resolvidos);
    ``novos_registros`` sao os itens classificados por regras (com
    id ja atribuido); ``resumo_base`` traz ``fontes_ok``,
    ``fontes_falha`` e ``falhas`` da coleta. A fase 2
    (``aplicar_resultado_lote``) faz o merge + salvamento com dados
    FRESCOS do B2 — e a fase que roda quando o veredito da ponte
    chega. Ponte de trade (S1): o bot chama esta fase, escreve o
    job PT ``sentimento_lote`` com os candidatos e so aplica quando
    o veredito chega; sem candidatos, aplica direto com regras.
    Nunca levanta (falha de fonte vira entrada em ``falhas``)."""
    agora_ts = _para_ts(agora)
    resumo_base = {"falhas": [], "fontes_ok": [], "fontes_falha": []}
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return [], [], resumo_base, True
    # O leque inicial e criado na fase 2 (aplicar), sobre os dados
    # frescos — aqui os dados so servem para ja_vistos.
    ja_vistos = set()
    for chave in ("noticias", "boatos"):
        lista = dados.get(chave)
        if isinstance(lista, list):
            for item in lista:
                if isinstance(item, dict):
                    ja_vistos.add(_chave_dedup(item))
    candidatos_llm = []
    novos_registros = []
    http = http_get or http_get_padrao
    for fonte in FONTES:
        try:
            texto = http(fonte["url"])
            itens, erro_feed = parse_feed(texto, fonte["nome"])
        except Exception as exc:
            erro_feed = True
            itens = []
            resumo_base["falhas"].append("%s: %s" % (fonte["nome"], exc))
        if erro_feed:
            resumo_base["fontes_falha"].append(fonte["nome"])
            resumo_base["falhas"].append("%s: feed ilegivel/fora do ar"
                                         % fonte["nome"])
            continue
        resumo_base["fontes_ok"].append(fonte["nome"])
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
            # So vai para o LLM o que e relevante: tem moeda citada
            # (qualquer uma, nao so do leque) ou e candidato a boato.
            # O resto classifica por regras.
            if pares or item["eh_boato_candidato"]:
                candidatos_llm.append(item)
            else:
                sentimento, motivo = classificar_regras(item)
                tipo_ev, _mot_tipo = classificar_evento(item)
                item.update({"tipo": "noticia", "sentimento": sentimento,
                             "motivo": motivo, "probabilidade": 0,
                             "tipo_evento": tipo_ev,
                             "moeda": moeda_no_texto(texto_item),
                             "fator_peso": 1.0 if sentimento != "neutro" else 0.0,
                             "registrado_ts": agora_ts,
                             "id": "NOT-%d-%d" % (agora_ts, len(novos_registros))})
                novos_registros.append(item)
    return candidatos_llm, novos_registros, resumo_base, False


def aplicar_resultado_lote(b2_get, b2_existe, b2_put, candidatos_llm,
                           resultados_llm, novos_registros,
                           resumo_base=None, chamadas=0, agora=None):
    """Fase 2 da varredura: merge do lote (LLM ou veredito da ponte)
    com as regras, dedup, alertas e salvamento no B2.

    ``resultados_llm``: dict ``{idx: analise}`` no mesmo formato de
    ``analisar_lote_llm`` (``sentimento``, ``motivo``, ``boato``,
    ``moedas``, ``probabilidade``, ``tipo_evento``, ``moeda``).
    ``chamadas``: quantas chamadas de LLM o lote custou (0 quando o
    veredito veio da ponte). Devolve ``(resumo, erro)``; ``erro=True``
    = B2 ilegivel (nada foi escrito — os itens NAO foram salvos e
    serao re-coletados na proxima varredura). A escrita e idempotente
    (dedup por ``_chave_dedup`` contra os dados FRESCOS): re-aplicar
    o mesmo lote nao duplica registros. Falha de LLM ja vem como
    entrada em ``resumo_base["falhas"]``."""
    agora_ts = _para_ts(agora)
    resumo = {"novas_noticias": 0, "novos_boatos": 0, "llm_chamadas": chamadas,
              "falhas": list((resumo_base or {}).get("falhas") or []),
              "fontes_ok": list((resumo_base or {}).get("fontes_ok") or []),
              "fontes_falha": list((resumo_base or {}).get("fontes_falha") or []),
              "alertas_fora_do_leque": [], "boatos_fortes_pendentes": [],
              "leque": []}
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro or dados is None:
        return resumo, True
    # Leque aberto de verdade: sem a chave, a primeira varredura apos
    # o deploy cria o leque VAZIO (P1: o grupo escolhe as 2 vagas; antes,
    # o leque legado BTC/ETH/SOL/BNB valia para sempre — ver
    # garantir_leque_inicial).
    garantir_leque_inicial(dados, agora_ts)
    calib = dados.get("calibracao_boatos") if isinstance(
        dados.get("calibracao_boatos"), dict) else None
    # Dedup contra os dados FRESCOS (a coleta foi ha minutos e outro
    # processo pode ter salvo os mesmos itens; re-aplicar tambem nao
    # pode duplicar).
    ja_vistos = set()
    for chave in ("noticias", "boatos"):
        lista = dados.get(chave)
        if isinstance(lista, list):
            for item in lista:
                if isinstance(item, dict):
                    ja_vistos.add(_chave_dedup(item))
    # Corroboracao de boatos: mesma chave em 2+ fontes.
    chaves_boato = {}
    for item in (candidatos_llm or []):
        if item.get("eh_boato_candidato"):
            chave = _chave_boato(item)
            chaves_boato.setdefault(chave, set()).add(item.get("fonte"))
    for idx, item in enumerate(candidatos_llm or []):
        analise = resultados_llm.get(idx)
        if analise is not None:
            sentimento = analise["sentimento"]
            motivo = "llm: %s" % analise["motivo"]
            eh_boato_item = analise["boato"]
            pares = [p for p in (analise["moedas"] or []) if _par_valido(p)]
            if not pares:
                # LLM vazia ou so lixo (ex.: ["USDTUSDT"]): volta para
                # o par das regras, que ja acertou "Ethena" -> ENAUSDT.
                pares = [item["par"]] if item.get("par") and _par_valido(item["par"]) else []
            prob_llm = analise["probabilidade"]
            tipo_ev = analise.get("tipo_evento")
            moeda_llm = analise.get("moeda")
        else:
            sentimento, motivo = classificar_regras(item)
            motivo = "regras (sem LLM): " + motivo
            eh_boato_item = item["eh_boato_candidato"]
            pares = [item["par"]] if item["par"] else []
            prob_llm = None
            tipo_ev = None
            moeda_llm = None
        if tipo_ev not in TIPOS_EVENTO:
            tipo_ev, _mot_tipo = classificar_evento(item)
        texto_item2 = "%s %s" % (item.get("titulo") or "",
                                 item.get("resumo") or "")
        moeda_item = moeda_llm or moeda_no_texto(texto_item2) or (
            pares[0].replace("USDT", "") if pares else None)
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
                         "tipo_evento": tipo_ev, "moeda": moeda_item,
                         "fator_peso": fator_peso(prob, True),
                         "fontes_n": n_fontes,
                         "registrado_ts": agora_ts,
                         "id": "BOATO-%d-%d" % (agora_ts, idx)})
        else:
            item.update({"tipo": "noticia", "sentimento": sentimento,
                         "motivo": motivo, "probabilidade": 0,
                         "tipo_evento": tipo_ev, "moeda": moeda_item,
                         "fator_peso": 1.0 if sentimento != "neutro" else 0.0,
                         "registrado_ts": agora_ts,
                         "id": "NOT-%d-%d" % (agora_ts, idx)})
        item["par"] = pares[0] if pares and _par_valido(pares[0]) else None
        if analise is not None:
            # Simbolos brutos da LLM (p/ diagnostico do E-B14): a lista
            # original, antes da normalizacao — ex.: ["USDTUSDT"].
            # _sem_chaves_privadas (L411) so tira chaves "_" — o campo
            # sobrevive ao B2 dentro de boatos[].
            item["moedas_llm"] = list(analise.get("moedas_llm") or [])
        if item.get("tipo") == "boato" and (item.get("probabilidade") or 0) >= LIMIAR_BOATO_FATO and not item.get("par"):
            # Boato forte sem moeda resolvivel: nao ha o que o grupo
            # avaliar — e nao some em silencio: vai para o log da
            # varredura (resumo["falhas"], lido pelo bot em
            # _sentimento_varrer, bot L4179-4183). Nenhum registro
            # "rotacao_boato" e criado.
            resumo["falhas"].append("boato sem moeda: %r (p=%d%%, %s) — simbolo nao extraido do titulo/resumo nem pela LLM; sem avaliacao do grupo."
                                    % ((item.get("titulo") or "")[:80], int(item.get("probabilidade") or 0), item.get("fonte") or "?"))
        novos_registros.append(item)
    for item in novos_registros:
        # Dedup contra os dados frescos: re-aplicar o mesmo lote
        # (ou um item salvo por outra passada) nao duplica.
        if _chave_dedup(item) in ja_vistos:
            continue
        ja_vistos.add(_chave_dedup(item))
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
    # Alertas fora do leque: gerados aqui, enviados pelo bot (PR 2).
    # Os ids entram em dados["alertas_enviados"] e sao salvos junto —
    # o mesmo evento nunca alerta duas vezes.
    resumo["alertas_fora_do_leque"] = alertas_fora_do_leque(
        novos_registros, dados, agora_ts)
    # Gatilho boato: fortes (p>=60%) fora do leque e ainda nao
    # avaliados — o bot avalia cada um NA HORA (rotacao + entrada
    # pelo grupo), sem esperar a proxima varredura de 20 min.
    resumo["boatos_fortes_pendentes"] = boatos_fortes_pendentes(
        dados, agora_ts)
    resumo["leque"] = leque_pares(dados)
    _podar_e_capar(dados, agora_ts)
    if not _salvar_estudos(b2_put, dados):
        return resumo, True
    return resumo, False


def varredura_sentimento(http_get, fn_llm, b2_get, b2_existe, b2_put,
                         agora=None):
    """Uma varredura: busca os feeds, classifica (LLM em lote para os
    itens novos/relevantes; regras como fallback), salva no B2.
    Devolve (resumo, erro). erro=True = B2 ilegivel (nada foi escrito).
    Falha de fonte ou de LLM vira entrada em resumo["falhas"] e a
    varredura segue — fail-open, o trader nunca trava por aqui.

    Wrapper sincrono sobre coletar_varredura + analisar_lote_llm +
    aplicar_resultado_lote (o caminho da ponte usa as fases
    separadas: coletar, job PT ``sentimento_lote``, aplicar quando o
    veredito chega)."""
    candidatos_llm, novos_registros, resumo_base, erro = coletar_varredura(
        http_get, b2_get, b2_existe, agora=agora)
    if erro:
        resumo = {"novas_noticias": 0, "novos_boatos": 0, "llm_chamadas": 0,
                  "falhas": list(resumo_base.get("falhas") or []),
                  "fontes_ok": list(resumo_base.get("fontes_ok") or []),
                  "fontes_falha": list(resumo_base.get("fontes_falha") or []),
                  "alertas_fora_do_leque": [],
                  "boatos_fortes_pendentes": [], "leque": []}
        return resumo, True
    # Lote unico de LLM (no maximo 1 chamada por varredura).
    resultados_llm, chamadas, falha_llm = analisar_lote_llm(
        fn_llm, candidatos_llm)
    if falha_llm:
        resumo_base["falhas"].append(falha_llm)
    return aplicar_resultado_lote(
        b2_get, b2_existe, b2_put, candidatos_llm, resultados_llm,
        novos_registros, resumo_base=resumo_base, chamadas=chamadas,
        agora=agora)


# ---------------------------------------------------------------------------
# Varredura VIVA (conserto 10/12, buscador de fato): coleta SEM B2,
# em memoria, sem persistir achados. A coleta antiga (acima) fica
# como esta — dormindo junto com a varredura do P0; nada dela muda.
# ---------------------------------------------------------------------------

def efeito_boato_vivo(item):
    """(delta, motivo, detalhes) de UM boato em memoria (sem B2, sem
    aprendizado por moeda: multiplicador 1,0 — nunca inventa
    confianca). p>=60% -> fator 1,0 (arrisca como fato); direcao
    pelo sentimento. Usado pelo gatilho quando a varredura viva
    entrega o boato."""
    prob = int(item.get("probabilidade") or 0)
    sentimento = item.get("sentimento") or ""
    direcao = 1 if sentimento == "positivo" else (-1 if sentimento == "negativo" else 0)
    fator = fator_peso(prob, True)
    soma = direcao * fator
    delta = 1 if soma >= 1.0 else (-1 if soma <= -1.0 else 0)
    detalhe = ("BOATO %d%% %s [%s] (%s, %s)"
               % (prob, sentimento,
                  TIPOS_EVENTO.get(item.get("tipo_evento") or "outro",
                                   TIPOS_EVENTO["outro"])["rotulo"],
                  item.get("fonte") or "?",
                  (item.get("titulo") or "")[:80]))[:140]
    motivo = ("boato %+d (p=%d%%, fator %.2f, %s)"
              % (delta, prob, fator, (item.get("motivo") or "")[:80]))
    return delta, motivo, [detalhe] if direcao else []


def coletar_varredura_viva(http_get, fn_tavily, agora=None, tavily_vez=False,
                           pares_fluxo=None):
    """Fase 1 VIVA (SEM B2): busca RSS multi-fonte (+ Tavily quando
    tavily_vez=True e fn_tavily dado), classifica por regras e estima
    a probabilidade dos boatos com corroboracao multi-fonte.

    UNIVERSO/EVENTOS (11/12): quando o modulo universo esta presente,
    tambem coleta eventos por moeda (anuncios da Binance, hacks,
    fluxo OI/taker dos `pares_fluxo` — o bot passa os pares do
    leque) e registra os eventos vivos para o job vigia_sugestao.
    Fail-open: qualquer falha -> sem eventos, e a varredura segue
    com RSS/Tavily como antes.

    Devolve ``(registros, resumo_base)``. ``registros`` sao os itens
    classificados (noticias + boatos, com id, probabilidade,
    fator_peso, par, moeda, tipo_evento, fonte). NADA e persistido:
    os registros vivem so nesta chamada; o bot entrega os boatos
    fortes ao grupo na hora e descarta o resto (ordem do Danilo
    09/24). ``resumo_base`` traz ``fontes_ok``, ``fontes_falha`` e
    ``falhas``. Falha de fonte nunca aborta a varredura (fail-open);
    sem http_get usa ``http_get_padrao``. Nunca levanta."""
    agora_ts = _para_ts(agora)
    resumo_base = {"falhas": [], "fontes_ok": [], "fontes_falha": []}
    brutos = []  # (item, fonte_confiavel)
    http = http_get or http_get_padrao
    for fonte in FONTES:
        try:
            texto = http(fonte["url"])
            itens, erro_feed = parse_feed(texto, fonte["nome"])
        except Exception as exc:
            erro_feed = True
            itens = []
            resumo_base["falhas"].append("%s: %s" % (fonte["nome"], exc))
        if erro_feed:
            resumo_base["fontes_falha"].append(fonte["nome"])
            resumo_base["falhas"].append("%s: feed ilegivel/fora do ar"
                                         % fonte["nome"])
            continue
        resumo_base["fontes_ok"].append(fonte["nome"])
        for bruto in itens:
            brutos.append(({
                "titulo": bruto.get("titulo") or "",
                "url": bruto.get("url") or "",
                "resumo": bruto.get("resumo") or "",
                "fonte": fonte["nome"],
                "publicado_ts": bruto.get("publicado_ts") or agora_ts,
            }, bool(fonte.get("confiavel"))))
    if tavily_vez and callable(fn_tavily):
        for consulta in CONSULTAS_TAVILY:
            try:
                resultados = fn_tavily(consulta)
            except Exception as exc:
                resumo_base["falhas"].append("Tavily (%s): %s" % (consulta, exc))
                continue
            if not resultados:
                resumo_base["falhas"].append("Tavily (%s): sem resultados" % consulta)
                continue
            resumo_base["fontes_ok"].append("Tavily: %s" % consulta)
            for item in itens_tavily(resultados, consulta, agora_ts):
                brutos.append((item, eh_dominio_confiavel(item.get("url"))))
    # Corroboracao de boatos: mesma chave em 2+ fontes (antes do
    # dedup — o mesmo boato em 2 fontes sao 2 registros, e a
    # contagem de fontes distintas decide o +20 do estimador).
    chaves_boato = {}
    for item, _conf in brutos:
        if eh_boato("%s %s" % (item.get("titulo") or "", item.get("resumo") or "")):
            chave = _chave_boato(item)
            chaves_boato.setdefault(chave, set()).add(item.get("fonte"))
    ja_vistos = set()
    registros = []
    for item, conf in brutos:
        chave = _chave_dedup(item)
        if chave in ja_vistos:
            continue
        ja_vistos.add(chave)
        texto_item = "%s %s" % (item.get("titulo") or "", item.get("resumo") or "")
        pares = moedas_no_texto(texto_item)
        item["par"] = pares[0] if pares else None
        item["eh_boato_candidato"] = eh_boato(texto_item)
        sentimento, motivo = classificar_regras(item)
        tipo_ev, _mot_tipo = classificar_evento(item)
        if item["eh_boato_candidato"]:
            n_fontes = len(chaves_boato.get(_chave_boato(item), {item.get("fonte")}))
            prob, evidencias = estimar_probabilidade_boato(
                item, n_fontes=n_fontes, fonte_confiavel=conf)
            item.update({"tipo": "boato", "sentimento": sentimento,
                         "motivo": motivo + "; " + "; ".join(evidencias),
                         "probabilidade": prob,
                         "tipo_evento": tipo_ev,
                         "moeda": moeda_no_texto(texto_item),
                         "fator_peso": fator_peso(prob, True),
                         "fontes_n": n_fontes,
                         "registrado_ts": agora_ts,
                         "id": "BOATO-%d-%d" % (agora_ts, len(registros))})
        else:
            item.update({"tipo": "noticia", "sentimento": sentimento,
                         "motivo": motivo, "probabilidade": 0,
                         "tipo_evento": tipo_ev,
                         "moeda": moeda_no_texto(texto_item),
                         "fator_peso": 1.0 if sentimento != "neutro" else 0.0,
                         "registrado_ts": agora_ts,
                         "id": "NOT-%d-%d" % (agora_ts, len(registros))})
        registros.append(item)
    # UNIVERSO/EVENTOS (11/12): eventos por moeda (anuncios, hacks,
    # fluxo) — o universo e todas as moedas da Binance, nao so o
    # leque. Fail-open: qualquer falha -> sem eventos, e o resto da
    # varredura segue. O http daqui devolve TEXTO (RSS); os
    # coletores de evento usam o proprio GET de JSON (http_get=None).
    if _UNIVERSO_MOD is not None:
        try:
            if len(_EVENTOS_VISTOS) > 500:
                _EVENTOS_VISTOS.clear()
            eventos, resumo_ev = _UNIVERSO_MOD.coletar_eventos(
                http_get=None, pares_fluxo=pares_fluxo, agora=agora_ts,
                ja_vistos=_EVENTOS_VISTOS, cache=_UNIVERSO_CACHE)
            _UNIVERSO_MOD.registrar_eventos_vivos(eventos, agora_ts)
            resumo_base["eventos"] = eventos
            resumo_base["fontes_ok"].extend(resumo_ev.get("fontes_ok") or [])
            resumo_base["fontes_falha"].extend(
                resumo_ev.get("fontes_falha") or [])
            resumo_base["universo_n"] = resumo_ev.get("universo_n") or 0
            resumo_base["eventos_rejeitados"] = (
                resumo_ev.get("rejeitados_n") or 0)
        except Exception as exc:
            resumo_base["falhas"].append("universo/eventos: %s" % exc)
    return registros, resumo_base


def boatos_fortes_vivos(itens, ja_avaliados, pares_leque=None, agora=None):
    """Boatos que DISPARAM o gatilho agora, a partir de itens EM
    MEMORIA (varredura viva): tipo boato, p>=60%, sentimento
    positivo ou negativo, par valido, fresco (24h) e ainda nao
    avaliado (id OU chave estavel fora de ``ja_avaliados`` — ver
    B1). ``pares_leque`` None =
    leque desconhecido: o filtro de leque e pulado (fail-open — o
    gatilho avalia e a rotacao decide); lista = exclui pares do
    leque. Mesmo boato em 2 fontes vira 1 (maior p). Ordem: maior p
    primeiro. Nao marca nada como avaliado — quem marca e o bot,
    DEPOIS de registrar a decisao do grupo."""
    agora_ts = _para_ts(agora)
    vistos = set(ja_avaliados or [])
    por_chave = {}
    for item in (itens or []):
        if not isinstance(item, dict):
            continue
        if item.get("tipo") != "boato":
            continue
        if (item.get("probabilidade") or 0) < LIMIAR_BOATO_FATO:
            continue
        if (item.get("sentimento") or "") not in ("positivo", "negativo"):
            continue
        par = item.get("par")
        if not _par_valido(par):
            continue
        if pares_leque is not None and par in pares_leque:
            continue
        ts = item.get("publicado_ts") or item.get("registrado_ts") or 0
        if agora_ts - int(ts) > JANELA_BOATO_SEG:
            continue
        item_id = item.get("id")
        # Dedup por chave ESTAVEL (correcao B1, 10/12): o id muda a
        # cada rodada ("BOATO-<ts>-<n>"), entao o id sozinho nunca
        # casa entre varreduras — o mesmo boato re-disparava o
        # gatilho (e o alerta) a cada 20 min. A chave (par + 4
        # palavras do titulo) e a mesma enquanto o boato for o
        # mesmo. O id continua valendo p/ o caminho antigo (B2:
        # ids persistidos e estaveis).
        chave_estavel = _chave_boato_str(item)
        if not item_id or item_id in vistos or (chave_estavel and chave_estavel in vistos):
            continue
        chave = _chave_boato(item)
        atual = por_chave.get(chave)
        if atual is None or int(item.get("probabilidade") or 0) > int(atual.get("probabilidade") or 0):
            por_chave[chave] = item
    fortes = sorted(por_chave.values(),
                    key=lambda i: int(i.get("probabilidade") or 0), reverse=True)
    return fortes


def ultimos_eventos_vivos(max_idade_s=1200, agora=None):
    """Eventos frescos da ultima varredura viva (para o job
    vigia_sugestao). [] sem o modulo universo ou sem varredura
    recente. Nunca levanta."""
    if _UNIVERSO_MOD is None:
        return []
    try:
        return _UNIVERSO_MOD.ultimos_eventos_vivos(max_idade_s, agora)
    except Exception:
        return []


def lote_fora_do_leque(registros, pares_leque=None, agora=None,
                       max_itens=10):
    """Lote fora do leque com probabilidade (para o job
    sentimento_lote): boato com a probabilidade estimada, noticia
    confirmada com 100. O grupo usa para girar a segunda vaga. []
    sem o modulo universo. Nunca levanta."""
    if _UNIVERSO_MOD is None:
        return []
    try:
        return _UNIVERSO_MOD.lote_fora_do_leque(
            registros, pares_leque, agora, max_itens)
    except Exception:
        return []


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


        # -- taxonomia de eventos --
        def test_classificar_evento_cada_tipo(self):
            casos = [
                ("Exchange burns 1B tokens in quarterly burn", "queima_token"),
                ("Projeto anuncia queima de 10 milhoes de tokens", "queima_token"),
                ("Meta AI lanca novo modelo e token de IA dispara", "lancamento_ia"),
                ("Startup de inteligencia artificial lanca agente de IA", "lancamento_ia"),
                ("Projeto fecha parceria com grande exchange", "parceria"),
                ("Token anuncia partnership com banco", "parceria"),
                ("Corretora confirma listagem do token na segunda", "listagem"),
                ("Token gets listed on major exchange", "listagem"),
                ("Rede ativa upgrade com hard fork na mainnet", "upgrade"),
                ("Fan token do clube dispara com rumor de contratacao", "fan_token"),
                ("Agenda da semana no mercado", "outro"),
            ]
            for titulo, esperado in casos:
                tipo, _mot = classificar_evento({"titulo": titulo, "resumo": ""})
                self.assertEqual(tipo, esperado, titulo)

        def test_moedas_genericas(self):
            self.assertEqual(moedas_no_texto("Rumores sobre $FET e IA"), ["FETUSDT"])
            self.assertEqual(moedas_no_texto("RENDERUSDT dispara apos anuncio"), ["RENDERUSDT"])
            self.assertEqual(moedas_no_texto("Fan token $ARG em alta"), ["ARGUSDT"])
            self.assertEqual(moedas_no_texto("Chainlink fecha parceria"), ["LINKUSDT"])
            self.assertEqual(moedas_no_texto("FET anuncia queima de tokens"), ["FETUSDT"])
            self.assertEqual(moedas_no_texto("FED anuncia juros e Bitcoin ETFs sobem"), ["BTCUSDT"])
            self.assertEqual(moeda_no_texto("Rumores sobre $FET e IA"), "FET")
            self.assertIsNone(moeda_no_texto("nada aqui"))

        # -- leque: 2 vagas do grupo, sem ancora fixa (P1) --
        def test_leque_sem_ancora(self):
            self.assertEqual(leque_pares({}), list(LEQUE_LEGADO))
            self.assertTrue(leque_contem("BTCUSDT", {}))
            # Formato novo: 2 vagas do grupo; BTC nao tem protecao.
            dados = {"leque": {"vagas": [
                {"par": "FETUSDT", "motivo": "IA", "decidido_ts": 1},
                {"par": "NEARUSDT", "motivo": "volume", "decidido_ts": 2}],
                     "historico": []}}
            self.assertEqual(leque_pares(dados), ["FETUSDT", "NEARUSDT"])
            self.assertEqual(leque_resumo(dados),
                             "FETUSDT + NEARUSDT (2 vagas do grupo)")
            # 1 vaga: a outra esta vazia (nao e BTC por padrao).
            dados["leque"]["vagas"] = dados["leque"]["vagas"][:1]
            self.assertEqual(leque_resumo(dados), "FETUSDT (1 vaga; outra vazia)")
            # Leque vazio: o grupo ainda nao escolheu.
            self.assertEqual(leque_resumo({"leque": {"vagas": [], "historico": []}}),
                             "leque vazio (o grupo ainda nao escolheu as 2 vagas)")
            # Sem chave: vagas desconhecidas (nao o legado como escolha).
            self.assertEqual(leque_resumo({}),
                             "vagas do grupo desconhecidas — B2 ilegível")
            # Migracao do formato antigo em leitura: BTC vira vaga 1, sem protecao.
            self.assertEqual(leque_pares({"leque": {"ancora": "BTCUSDT", "segunda_vaga": None}}),
                             ["BTCUSDT"])
            self.assertEqual(leque_pares({"leque": {"ancora": "BTCUSDT",
                                                    "segunda_vaga": {"par": "SOLUSDT", "motivo": "x", "decidido_ts": 1}}}),
                             ["BTCUSDT", "SOLUSDT"])

        def test_par_valido_rejeita_base_stablecoin(self):
            # ENA -> USDTUSDT (3x "adiado", 08/12): a base nunca pode ser
            # a propria moeda de cotacao (stablecoin/fiat).
            self.assertFalse(_par_valido("USDTUSDT"))
            self.assertFalse(_par_valido("USDCUSDT"))
            self.assertFalse(_par_valido("DAIUSDT"))
            self.assertFalse(_par_valido("BUSDUSDT"))
            self.assertTrue(_par_valido("BTCUSDT"))
            self.assertTrue(_par_valido("ENAUSDT"))

        def test_definir_vaga(self):
            dados = {}
            ok, _ = definir_vaga(dados, "SOLUSDT", "volume e sinal forte", AGORA)
            self.assertTrue(ok)
            self.assertEqual(leque_pares(dados), ["SOLUSDT"])
            # P1: o BTC PODE ocupar uma vaga (perdeu a protecao, nao o slot).
            ok, _ = definir_vaga(dados, "BTCUSDT", "btc entre as melhores", AGORA)
            self.assertTrue(ok)
            self.assertEqual(leque_pares(dados), ["SOLUSDT", "BTCUSDT"])
            self.assertFalse(definir_vaga(dados, "SOLUSDT", "duplicada", AGORA)[0])
            self.assertFalse(definir_vaga(dados, "SOL", "sem usdt", AGORA)[0])
            self.assertFalse(definir_vaga(dados, "FETUSDT", "", AGORA)[0])
            ok, _ = definir_vaga(dados, "FETUSDT", "lancamento de IA", AGORA)
            self.assertTrue(ok)
            # Sem vaga vazia: troca a mais antiga (SOLUSDT).
            self.assertEqual(leque_pares(dados), ["FETUSDT", "BTCUSDT"])
            self.assertEqual(len(dados["leque"]["historico"]), 1)
            self.assertEqual(dados["leque"]["historico"][0]["par"], "SOLUSDT")
            # Troca por indice: vaga 1 (BTC) vira NEAR.
            ok, msg = definir_vaga(dados, "NEARUSDT", "rotacao", AGORA, vaga=1)
            self.assertTrue(ok)
            self.assertIn("vaga 1", msg)
            self.assertEqual(leque_pares(dados), ["FETUSDT", "NEARUSDT"])
            self.assertFalse(definir_vaga(dados, "DOGEUSDT", "x", AGORA, vaga=2)[0])
            # Wrapper depreciado delega (mesmo comportamento, sem ancora).
            dados2 = {}
            ok, _ = definir_segunda_vaga(dados2, "SOLUSDT", "teste", AGORA)
            self.assertTrue(ok)
            self.assertEqual(leque_pares(dados2), ["SOLUSDT"])

        def test_efeito_sentimento_fora_do_leque_zero(self):
            dados = {"leque": {"ancora": "BTCUSDT",
                               "segunda_vaga": {"par": "SOLUSDT", "motivo": "x", "decidido_ts": 1}},
                     "noticias": [
                         {"par": "FETUSDT", "tipo": "noticia", "sentimento": "positivo",
                          "fator_peso": 1.0, "fonte": "CT", "titulo": "IA",
                          "publicado_ts": AGORA_TS - 60}],
                     "boatos": []}
            delta, motivo, _d = efeito_sentimento("FETUSDT", dados, AGORA)
            self.assertEqual(delta, 0)
            self.assertIn("fora do leque", motivo)
            dados["noticias"][0]["par"] = "SOLUSDT"
            self.assertEqual(efeito_sentimento("SOLUSDT", dados, AGORA)[0], 1)

        # -- aprendizado por moeda --
        def test_aprendizado_peso(self):
            mult, _ = peso_aprendizado_moeda("SOLUSDT", {})
            self.assertEqual(mult, 1.0)
            dados = {"desempenho_moedas": {"SOLUSDT": {"n": 3, "vitorias": 3, "derrotas": 0, "pnl_total": 5.0}}}
            mult, _ = peso_aprendizado_moeda("SOLUSDT", dados)
            self.assertEqual(mult, 1.0)  # n<5: sem amostra
            dados["desempenho_moedas"]["SOLUSDT"] = {"n": 8, "vitorias": 7, "derrotas": 1, "pnl_total": 9.0}
            mult, mot = peso_aprendizado_moeda("SOLUSDT", dados)
            self.assertAlmostEqual(mult, 1.375)
            self.assertIn("88%", mot)
            dados["desempenho_moedas"]["SOLUSDT"] = {"n": 8, "vitorias": 1, "derrotas": 7, "pnl_total": -9.0}
            mult, _ = peso_aprendizado_moeda("SOLUSDT", dados)
            self.assertAlmostEqual(mult, 0.625)

        def test_registrar_resultado_moeda(self):
            b2 = _B2Fake()
            self.assertTrue(registrar_resultado_moeda_b2(
                b2.get, b2.existe, b2.put, "SOLUSDT", 2.5, "ganho", AGORA))
            dados, _ = carregar_estudos(b2.get, b2.existe)
            reg = dados["desempenho_moedas"]["SOLUSDT"]
            self.assertEqual((reg["n"], reg["vitorias"], reg["pnl_total"]), (1, 1, 2.5))
            self.assertTrue(registrar_resultado_moeda_b2(
                b2.get, b2.existe, b2.put, "SOLUSDT", -1.0, "perda", AGORA))
            dados, _ = carregar_estudos(b2.get, b2.existe)
            reg = dados["desempenho_moedas"]["SOLUSDT"]
            self.assertEqual((reg["n"], reg["derrotas"], reg["pnl_total"]), (2, 1, 1.5))
            self.assertFalse(registrar_resultado_moeda_b2(
                b2.get, b2.existe, b2.put, "SOLUSDT", 1.0, "talvez", AGORA))
            self.assertFalse(registrar_resultado_moeda_b2(
                b2.get, b2.existe, b2.put, "SOL", 1.0, "ganho", AGORA))

        # -- alertas fora do leque --
        def test_alertas_fora_do_leque(self):
            dados = {"leque": {"ancora": "BTCUSDT", "segunda_vaga": None}}
            itens = [
                {"id": "BOATO-1", "tipo": "boato", "tipo_evento": "fan_token",
                 "par": "ARGUSDT", "moeda": "ARG", "sentimento": "positivo",
                 "probabilidade": 75, "fonte": "CoinTelegraph",
                 "url": "https://x/arg", "titulo": "Messi pode ir para o clube",
                 "publicado_ts": AGORA_TS, "registrado_ts": AGORA_TS},
                {"id": "NOT-1", "tipo": "noticia", "tipo_evento": "queima_token",
                 "par": "FETUSDT", "moeda": "FET", "sentimento": "positivo",
                 "probabilidade": 0, "fonte": "Binance Blog",
                 "url": "https://x/fet", "titulo": "FET queima 10 milhoes de tokens",
                 "publicado_ts": AGORA_TS, "registrado_ts": AGORA_TS},
                {"id": "NOT-2", "tipo": "noticia", "tipo_evento": "lancamento_ia",
                 "par": "BTCUSDT", "moeda": "BTC", "sentimento": "positivo",
                 "probabilidade": 0, "fonte": "CT",
                 "url": "https://x/btc", "titulo": "BTC e IA",
                 "publicado_ts": AGORA_TS, "registrado_ts": AGORA_TS},
            ]
            alertas = alertas_fora_do_leque(itens, dados, AGORA)
            self.assertEqual(len(alertas), 2)  # ARG e FET; BTC esta no leque
            self.assertIn("ARG", alertas[0]["texto"])
            # Texto novo (esta PR): so aviso — o grupo avalia, sem pergunta
            self.assertIn("grupo vai avaliar", alertas[0]["texto"].lower())
            self.assertNotIn("voce decide", alertas[0]["texto"].lower())
            self.assertIn("75%", alertas[0]["texto"])
            # dedup: segunda chamada nao repete
            self.assertEqual(alertas_fora_do_leque(itens, dados, AGORA), [])

        def test_alertas_dedup_por_conteudo(self):
            dados = {"leque": {"ancora": "BTCUSDT", "segunda_vaga": None}}
            base = {"tipo": "boato", "tipo_evento": "fan_token",
                    "par": "ARGUSDT", "moeda": "ARG", "sentimento": "positivo",
                    "probabilidade": 75, "fonte": "CoinTelegraph",
                    "url": "https://x/arg", "titulo": "Messi pode ir para o clube",
                    "publicado_ts": AGORA_TS, "registrado_ts": AGORA_TS}
            item_a = dict(base, id="BOATO-1")
            item_b = dict(base, id="BOATO-2", fonte="Binance Blog",
                          url="https://y/arg")
            alertas = alertas_fora_do_leque([item_a, item_b], dados, AGORA)
            self.assertEqual(len(alertas), 1)  # 1 alerta, nao 2
            self.assertEqual(set(dados["alertas_enviados"]),
                             {"BOATO-1", "BOATO-2"})

        def test_evento_forte_regras(self):
            self.assertTrue(evento_eh_forte({"tipo": "boato", "sentimento": "positivo", "probabilidade": 60}))
            self.assertFalse(evento_eh_forte({"tipo": "boato", "sentimento": "positivo", "probabilidade": 59}))
            self.assertTrue(evento_eh_forte({"tipo": "noticia", "tipo_evento": "listagem", "sentimento": "negativo"}))
            self.assertFalse(evento_eh_forte({"tipo": "noticia", "tipo_evento": "outro", "sentimento": "positivo"}))
            self.assertFalse(evento_eh_forte({"tipo": "noticia", "tipo_evento": "listagem", "sentimento": "neutro"}))

        def test_llm_tipo_evento_validado(self):
            def _llm_tipo(prompt):
                return ('[{"i": 0, "sentimento": "positivo", "moedas": ["FETUSDT"], '
                        '"boato": false, "probabilidade": 0, "tipo_evento": "lancamento_ia", '
                        '"moeda": "FET", "motivo": "novo modelo de IA"}, '
                        '{"i": 1, "sentimento": "positivo", "moedas": [], '
                        '"boato": true, "probabilidade": 50, "tipo_evento": "tipo_inventado", '
                        '"moeda": "XXX", "motivo": "x"}]')
            itens = [{"titulo": "FET lanca IA", "resumo": "", "fonte": "CT"},
                     {"titulo": "rumor x", "resumo": "", "fonte": "CT"}]
            res, chamadas, falha = analisar_lote_llm(_llm_tipo, itens)
            self.assertEqual(chamadas, 1)
            self.assertIsNone(falha)
            self.assertEqual(res[0]["tipo_evento"], "lancamento_ia")
            self.assertEqual(res[0]["moeda"], "FET")
            self.assertEqual(res[0]["moedas"], ["FETUSDT"])
            self.assertIsNone(res[1]["tipo_evento"])  # invalido -> regras decidem
            self.assertIn("tipo_evento", montar_prompt_lote(itens))

        def test_resumo_24h_leque_e_tipos(self):
            dados = {"leque": {"ancora": "BTCUSDT",
                               "segunda_vaga": {"par": "FETUSDT", "motivo": "IA", "decidido_ts": 1}},
                     "noticias": [{"par": "FETUSDT", "sentimento": "positivo",
                                   "tipo_evento": "lancamento_ia",
                                   "registrado_ts": AGORA_TS - 3600}],
                     "boatos": []}
            texto = resumo_sentimento_24h(dados, AGORA)
            self.assertIn("BTCUSDT + FETUSDT (2 vagas do grupo)", texto)
            self.assertIn("Lançamento de IA", texto)

        # -- gatilho boato >=60% -> segunda vaga (esta PR) --
        def test_leque_inicial_criado_na_varredura(self):
            # Sem chave "leque": a varredura cria o leque VAZIO (P1 — o
            # grupo escolhe as 2 vagas; antes, criava ancora BTC + vaga
            # vazia, e o leque legado valia para sempre — causa raiz).
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(
                _http_ok, _llm_ok, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(dados["leque"], {"vagas": [], "historico": []})
            self.assertEqual(resumo["leque"], [])
            # segunda varredura: nao recria (nao apaga a vaga do grupo)
            definir_segunda_vaga(dados, "SOLUSDT", "teste", AGORA)
            _salvar_estudos(b2.put, dados)
            varredura_sentimento(_http_ok, _llm_ok, b2.get, b2.existe,
                                 b2.put, AGORA)
            dados2, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(dados2["leque"]["vagas"][0]["par"], "SOLUSDT")

        def test_garantir_leque_inicial(self):
            dados = {}
            self.assertTrue(garantir_leque_inicial(dados))
            self.assertEqual(dados["leque"], {"vagas": [], "historico": []})
            # Ja existe (formato novo): nao recria.
            self.assertFalse(garantir_leque_inicial(dados))
            # Formato antigo: migra em escrita (BTC vira vaga 1).
            dados = {"leque": {"ancora": "BTCUSDT",
                               "segunda_vaga": {"par": "SOLUSDT", "motivo": "x", "decidido_ts": 1},
                               "historico": []}}
            self.assertTrue(garantir_leque_inicial(dados))
            self.assertEqual(leque_pares(dados), ["BTCUSDT", "SOLUSDT"])
            self.assertFalse(garantir_leque_inicial(None))

        def test_boatos_fortes_pendentes(self):
            dados = {"leque": {"ancora": "BTCUSDT", "segunda_vaga": None},
                     "boatos": [
                         {"id": "BOATO-ENA", "tipo": "boato", "par": "ENAUSDT",
                          "moeda": "ENA", "sentimento": "positivo",
                          "probabilidade": 62, "fator_peso": 1.0,
                          "fonte": "CoinTelegraph", "titulo": "Tether e Ethena",
                          "publicado_ts": AGORA_TS - 3600,
                          "registrado_ts": AGORA_TS - 3600},
                         {"id": "BOATO-FRACO", "tipo": "boato", "par": "FETUSDT",
                          "moeda": "FET", "sentimento": "positivo",
                          "probabilidade": 59, "fator_peso": 0.59,
                          "fonte": "CT", "titulo": "talvez",
                          "publicado_ts": AGORA_TS - 3600,
                          "registrado_ts": AGORA_TS - 3600},
                         {"id": "BOATO-BTC", "tipo": "boato", "par": "BTCUSDT",
                          "moeda": "BTC", "sentimento": "positivo",
                          "probabilidade": 80, "fator_peso": 1.0,
                          "fonte": "CT", "titulo": "btc",
                          "publicado_ts": AGORA_TS - 3600,
                          "registrado_ts": AGORA_TS - 3600},
                         {"id": "BOATO-VELHO", "tipo": "boato", "par": "DOGEUSDT",
                          "moeda": "DOGE", "sentimento": "positivo",
                          "probabilidade": 90, "fator_peso": 1.0,
                          "fonte": "CT", "titulo": "velho",
                          "publicado_ts": AGORA_TS - 25 * 3600,
                          "registrado_ts": AGORA_TS - 25 * 3600},
                     ]}
            pendentes = boatos_fortes_pendentes(dados, AGORA)
            self.assertEqual([b["id"] for b in pendentes], ["BOATO-ENA"])
            # 59% nao dispara; BTC ja esta no leque; velho expirou (24h)
            self.assertTrue(marcar_boato_avaliado(dados, "BOATO-ENA"))
            self.assertEqual(boatos_fortes_pendentes(dados, AGORA), [])

        def test_efeito_boato_ignora_leque(self):
            dados = {"leque": {"ancora": "BTCUSDT", "segunda_vaga": None},
                     "boatos": [
                         {"par": "ENAUSDT", "tipo": "boato",
                          "sentimento": "positivo", "probabilidade": 62,
                          "fator_peso": 1.0, "fonte": "CT", "titulo": "x",
                          "publicado_ts": AGORA_TS - 60}]}
            # efeito_sentimento (ciclo normal) zera fora do leque...
            self.assertEqual(efeito_sentimento("ENAUSDT", dados, AGORA)[0], 0)
            # ...mas o gatilho pesa o boato mesmo fora do leque
            delta, _m, _d = efeito_boato("ENAUSDT", dados, AGORA)
            self.assertEqual(delta, 1)

        def test_alerta_novo_sem_pergunta(self):
            item = {"tipo": "boato", "tipo_evento": "parceria",
                    "par": "ENAUSDT", "moeda": "ENA", "sentimento": "positivo",
                    "probabilidade": 62, "fonte": "CoinTelegraph",
                    "url": "https://x/ena", "titulo": "Tether e Ethena",
                    "publicado_ts": AGORA_TS, "registrado_ts": AGORA_TS}
            texto = texto_alerta_fora_do_leque(item)
            self.assertNotIn("voce decide", texto.lower())
            self.assertNotIn("você decide", texto.lower())
            self.assertNotIn("quer agir", texto.lower())
            self.assertNotIn("?", texto)
            self.assertIn("grupo vai avaliar", texto.lower())
            self.assertIn("62%", texto)

        def test_ethena_detectada(self):
            self.assertEqual(moedas_no_texto("Ethena anuncia parceria"),
                             ["ENAUSDT"])
            self.assertEqual(moeda_no_texto("Tether e Ethena fecham acordo"),
                             "ENA")
            # Tether sozinho nao vira par invalido
            self.assertEqual(moedas_no_texto("Tether anuncia reserva"), [])

        def test_llm_moeda_lixo_nao_vira_par(self):
            # E-S03 (caso ENA): a LLM devolveu ["USDTUSDT"] / "USDT"
            # para "Tether plans stake in Ethena Labs" — o par tem de
            # sair das regras (ENAUSDT), nunca USDTUSDT.
            def _llm_lixo(prompt):
                return ('[{"i": 0, "sentimento": "positivo", "moedas": ["USDTUSDT"], '
                        '"boato": true, "probabilidade": 62, "tipo_evento": "parceria", '
                        '"moeda": "USDT", "motivo": "tether stake"}]')
            itens = [{"titulo": "Tether plans stake in Ethena Labs",
                      "resumo": "", "fonte": "CoinTelegraph"}]
            res, chamadas, falha = analisar_lote_llm(_llm_lixo, itens)
            self.assertIsNone(falha)
            self.assertEqual(res[0]["moedas"], [])  # lixo descartado
            self.assertEqual(res[0]["moedas_llm"], ["USDTUSDT"])  # bruto p/ diagnostico
            self.assertIsNone(res[0]["moeda"])  # stablecoin rejeitada
            self.assertIsNone(normalizar_par_candidato("USDTUSDT"))
            self.assertEqual(normalizar_par_candidato("ENA"), "ENAUSDT")
            self.assertEqual(normalizar_par_candidato("ENAUSDT"), "ENAUSDT")
            self.assertIsNone(normalizar_par_candidato("usdt"))
            self.assertEqual(moedas_no_texto("preco do $USDT sobe"), [])

        def test_varredura_ena_llm_lixo_vira_enausdt(self):
            # E-S03 fim-a-fim no modulo: feed com o titulo da ENA +
            # LLM devolvendo lixo => boatos[0]["par"] == "ENAUSDT" e o
            # boato entra em boatos_fortes_pendentes (vai ao gatilho).
            feed = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>CT</title>
<item><title>Tether plans stake in Ethena Labs</title>
<link>https://ct/x/ena-tether</link>
<description>Tether plans to take a stake in Ethena Labs in a new partnership, sources say; documento interno citado.</description>
<pubDate>Mon, 08 Dec 2026 16:36:00 +0000</pubDate></item>
</channel></rss>"""
            # ("partnership" + "documento interno citado" elevam a
            # estimativa das regras para p>=60, como no caso ao vivo —
            # la foi a corroboracao em 2+ fontes; aqui o teste e sobre
            # a EXTRACAO, nao sobre a calibracao de probabilidade.)
            def _http(url):
                if "cointelegraph" in url:
                    return feed
                raise IOError("fonte fora do ar (mock)")
            def _llm_lixo(prompt):
                return ('[{"i": 0, "sentimento": "positivo", "moedas": ["USDTUSDT"], '
                        '"boato": true, "probabilidade": 62, "tipo_evento": "parceria", '
                        '"moeda": "USDT", "motivo": "tether stake"}]')
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(_http, _llm_lixo, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(len(dados["boatos"]), 1)
            boato = dados["boatos"][0]
            self.assertEqual(boato["par"], "ENAUSDT")
            self.assertEqual(boato["moeda"], "ENA")
            self.assertEqual(boato["moedas_llm"], ["USDTUSDT"])
            self.assertIn(boato, resumo.get("boatos_fortes_pendentes") or [])

        def test_registro_rotacao_boato(self):
            boato = {"id": "BOATO-ENA", "titulo": "Tether e Ethena",
                     "probabilidade": 62, "fonte": "CT",
                     "url": "https://x", "tipo_evento": "parceria",
                     "sentimento": "positivo"}
            reg = montar_registro_rotacao_boato(
                "ENAUSDT", "BUY", 1, 1, 2, 2, boato,
                {"sentimento": {"voto": "a favor"}},
                "aprovado", "Grupo aprovou ENA para a segunda vaga.", AGORA)
            self.assertEqual(reg["tipo"], "rotacao_boato")
            self.assertEqual(reg["simbolo"], "ENAUSDT")
            self.assertEqual(reg["score_ajustado"], 2)
            self.assertEqual(reg["boato"]["probabilidade"], 62)
            self.assertEqual(reg["consenso"], "aprovado")

        # -- varredura com eventos: tipos + alertas no resumo --
        def test_varredura_eventos_e_alertas(self):
            feed = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>CT</title>
<item><title>FET anuncia queima de 10 milhoes de tokens</title>
<link>https://ct/x/fet-burn</link>
<description>Projeto de IA queima tokens e reduz oferta.</description>
<pubDate>Mon, 08 Dec 2026 09:30:00 +0000</pubDate></item>
<item><title>Sources say $ARG fan token may pump as Messi rumors grow</title>
<link>https://ct/x/arg-rumor</link>
<description>Sources say the star reportedly could sign; documento interno citado.</description>
<pubDate>Mon, 08 Dec 2026 09:40:00 +0000</pubDate></item>
<item><title>Bitcoin upgrade ativa hard fork na mainnet</title>
<link>https://ct/x/btc-upgrade</link>
<description>Upgrade melhora a rede Bitcoin.</description>
<pubDate>Mon, 08 Dec 2026 09:50:00 +0000</pubDate></item>
</channel></rss>"""
            def _http(url):
                if "cointelegraph" in url:
                    return feed
                raise IOError("fonte fora do ar (mock)")
            b2 = _B2Fake()
            resumo, erro = varredura_sentimento(_http, None, b2.get, b2.existe, b2.put, AGORA)
            self.assertFalse(erro)
            dados, _ = carregar_estudos(b2.get, b2.existe)
            self.assertEqual(dados["noticias"][0]["tipo_evento"], "queima_token")
            self.assertEqual(dados["noticias"][0]["moeda"], "FET")
            self.assertEqual(dados["noticias"][0]["par"], "FETUSDT")
            self.assertEqual(dados["boatos"][0]["tipo_evento"], "fan_token")
            self.assertEqual(dados["noticias"][1]["tipo_evento"], "upgrade")
            # FET fora do leque -> alerta de queima; BTC TAMBEM fora (P1: o
            # leque nasce vazio e o BTC nao tem mais protecao — o grupo
            # avalia o evento como qualquer outro ate escolher as 2 vagas).
            alertas = resumo.get("alertas_fora_do_leque") or []
            self.assertTrue(any(a["moeda"] == "FET" for a in alertas))
            self.assertTrue(any(a["moeda"] == "BTC" for a in alertas))
            # o boato ARG ficou com p<60 (fonte unica) -> sem alerta, peso reduzido
            self.assertFalse(any(a["moeda"] == "ARG" for a in alertas))
            self.assertLess(dados["boatos"][0]["probabilidade"], 60)
            self.assertLess(dados["boatos"][0]["fator_peso"], 1.0)

    suite = unittest.TestLoader().loadTestsFromTestCase(TestSentimento)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
