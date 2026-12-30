"""Agente Vigia (TradingView numerico, v1) para o trader do Zeus (pt-BR).

VEREDITO DE VIABILIDADE (pesquisa ~/workspace/zeus-vigia-tradingview/
research/ANCHOR-REPORT.md, secoes 5-6): leitura VISUAL de grafico do
TradingView, no host ao vivo, NAO e factivel — nao ha endpoint publico
da TradingView de imagem/dados, nao ha navegador/Playwright no
bot-hosting.net e nenhum servico de renderizacao foi contratado. Esta
v1 e o "vigia numerico": le klines 15m/1h/4h publicos da Binance (os
mesmos dados que a TradingView mostraria, da mesma fonte), calcula
indicadores com os helpers que ja existem e manda TEXTO estruturado
para o LLM da cadeia atual — sem nenhuma mudanca de provedor. Visao
(Gemini inlineData / Groq Llama 4 / NVIDIA Llama 3.2 Vision) existe
como caminho tecnico, mas precisaria de uma imagem que hoje nao ha
como produzir no host; fica para uma v2 fora do host.

O QUE O VIGIA FAZ (e o que NAO faz):
  - observa SOMENTE o leque (2 vagas do grupo, sem ancora fixa — P1),
    lido de memoria/estudos_mercado.json; segue a rotacao quando
    leque.vagas muda (o par novo passa a ser vigiado na proxima
    varredura; o par antigo sai do leque e some do prompt);
  - estuda a estrutura do grafico por par: tendencia 15m/1h/4h,
    padroes de candle (engulfing, martelo, estrela cadente, doji),
    suporte/resistencia (1h, 20 candles), contexto da EMA200 (1h),
    score tecnico de -4 a +4 (os mesmos 4 componentes do bot);
  - classifica o padrao dominante pelo CATALOGO DO MONITOR
    (agentes/zeus_monitor_ao_vivo.py: classificar_padrao — rsi_extremo,
    spike_volume, funding_extremo, spread_alargando,
    cruzamento_ema9_21_15m/1h, swing, nenhum), importado quando
    disponivel; sem o monitor no host, o catalogo degrada para
    "nenhum" e o vigia segue com vela + tendencia (nunca inventa o
    catalogo com uma copia local);
  - resume o padrao novo com no maximo 1 chamada de LLM por rodada,
    SOMENTE quando ha padrao novo; sem padrao novo, zero chamada;
  - devolve os registros novos em resumo["novos_registros"]; QUEM
    ESCREVE e o bot, via _grupo_anexar_lista_estudos("vigia_padroes",
    registro, 50) — o modulo NUNCA chama b2_put (o parametro existe
    so pelo molde da casa). Motivo: o monitor tambem escreve o arquivo
    inteiro; dois escritores do arquivo inteiro sem lock entre
    processos = risco de perda. O helper do bot baixa fresco, trava
    com _lock_limiar e capa em 50. A escrita so acontece quando algo
    mudou (dedup: mesmo (padrao, direcao, tendencia 1h, tendencia 4h)
    do ultimo registro do par dentro de 6h nao e registrado de novo).

GUARDRAILS (mesmos do sentimento): o vigia NUNCA veta sozinho, NUNCA
cria entrada, NUNCA muda limiar, tamanho, stop, alavancagem ou loss
cap; fail-open (qualquer falha vira log no bot e o ciclo segue);
B2 ilegivel nunca vira "ausente" (carregar_estudos devolve erro=True
e a varredura aborta sem escrever nada).

CUSTO: por rodada e par, 5 GETs publicos na Binance (klines 15m/1h/4h
+ premiumIndex + bookTicker) — HTTP publico, nao conta no cap B2.
B2: 1 GET fresco por varredura (a leitura do modulo) + 1 GET + 1 PUT
por registro novo (o helper do bot); PUT e Classe A (gratis). LLM:
teto 1/rodada, 15 min -> 96/dia no pior caso (~1% da cota NVIDIA),
na pratica bem menos (so ha chamada com padrao novo).
"""

import json
import re
import time
from datetime import datetime, timedelta, timezone

try:
    import requests
except Exception:  # pragma: no cover - ambiente sem requests
    requests = None

# Catalogo de padroes do monitor (reuso, nao duplicacao): o modulo
# importa a funcao e monta o snapshot no formato exato que ela espera.
# Sem o monitor no host, _CLASSIFICAR_MONITOR fica None e o catalogo
# degrada para "nenhum" (a vela e a tendencia continuam funcionando).
try:
    from zeus_monitor_ao_vivo import classificar_padrao as _CLASSIFICAR_MONITOR
except Exception:
    _CLASSIFICAR_MONITOR = None

BRASILIA = timezone(timedelta(hours=-3))
BINANCE_REST = "https://fapi.binance.com"

ESTUDOS_CHAVE = "memoria/estudos_mercado.json"
CHAVE_VIGIA = "vigia_padroes"
VIGIA_MAX = 50                 # teto da lista (mesmo molde de nao_entradas/diagnosticos)
RETENCAO_SEG = 30 * 86400      # ~30 dias
JANELA_LINHA_SEG = 6 * 3600    # linha do prompt so vale por 6h
JANELA_DEDUP_SEG = 6 * 3600    # mesmo padrao dentro de 6h nao e registrado de novo
RESUMO_LLM_MAX = 600

# Leque (espelho de zeus_sentimento.leque_pares — acesso a formato de
# dado, nao logica duplicada: 2 vagas do grupo, sem ancora fixa (P1),
# legado sem a chave; formato antigo migra em leitura).
LEQUE_LEGADO = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT")
LEQUE_MAX_MOEDAS = 3  # Danilo 21/12: 2 pinga + 1 grande exclusiva

# Limiares do catalogo do monitor (monitor L156-163) — usados SO para
# montar o snapshot / detectar swing em resolucao 15m; a decisao do
# catalogo continua sendo a funcao importada, nunca estes numeros.
LIMIAR_SWING_PCT = 0.30
LIMIAR_RSI_EXTREMO_ALTO = 75
LIMIAR_RSI_EXTREMO_BAIXO = 25

# Varredura do leque a cada 20 min (ordem do Danilo, 10/12/2026): o VIGIA
# (agente do bot) varre o mercado e o leque; a Muse so valida o que o bot
# trouxer pela ponte (job vigia_sugestao). Nao salva informacao de
# varredura (so analisa e descarta); so o que for importante vai para
# o grupo. Triagem em 2 estagios: 1) universo barato (ticker 24h +
# premiumIndex, 2 chamadas) -> pares liquidos ordenados por |variacao
# 24h|; 2) analise funda (o motor analisar_par) so nos top movers +
# nas vagas do leque.
VARREDURA_VOLUME_MIN_USDT = 0.0       # escaneia TODAS as 562 demo (corte escondia moeda quieta pre-catalisador)
VARREDURA_LIQUIDEZ_MIN_USDT = 500000.0  # liquidez minima so p/ analise funda por triagem (plano/catalisador/leque forcados)
VARREDURA_MIRA_MAX = 6                # moedas na mira (quase la) sempre no resumo, nunca silencio
VARREDURA_CANDIDATOS_MAX = 6          # candidatos no resumo: leque tem 2 vagas, mas cortar em 2 escondia candidato fresco atras de plano sem gate (15/12 EUL+FHE)
VARREDURA_CATALISADOR_JANELA_SEG = 6*3600  # noticia velha nao antecipa nada
VARREDURA_TOP_ANALISE = 40             # analise funda ampla: 2 vagas livres nao esperam top12 esticado
VARREDURA_TOP_MOVERS = 6               # quantos top movers entram no relatorio e na deteccao de mudanca brusca
VARREDURA_MOV_24H_MAX_PCT = 12.0       # |variacao 24h| acima disso = pump/dump esticado, fora da analise funda
VARREDURA_SCORE_MIN = 1                # Danilo 21/12 20:23: score>=2 pos-15/12 revertido; |score|>=1 da direcao
VARREDURA_VOL_RATIO_MIN = 0.85         # volume confirmando (licao BARD) ja na triagem
VARREDURA_RR_LIQ_MIN = 1.8             # RR liquido estrutural minimo, sem excecao
VARREDURA_CUSTO_PCT = 0.10             # taxas ida/volta + funding estimado
VARREDURA_MOV_24H_MIN_PCT = 1.0        # |variacao 24h| minima p/ candidato (movimento real, nao ruido)
VARREDURA_MOV_BRUSCO_24H_PCT = 10.0    # |variacao 24h| p/ "mudanca brusca" de mercado
VARREDURA_FUNDING_VETO_PCT = 0.05      # veto de entrada do bot (por 8h): funding adverso alem disso desclassifica

# Planos armados (15/12/2026): moeda de plano estudado (ex. ARB short em
# repique rejeitado por unlock) quase nunca e top mover — a triagem por
# |variacao 24h| so analisa os VARREDURA_TOP_ANALISE maiores movimentos
# (pumps/dumps), entao o plano nunca vira candidato e a vaga nunca troca.
# Correcao: o chamador pode passar ``planos`` (lista validada por
# carregar_planos, ex. lida de ponte_muse/planos.json); par de plano fora
# do leque entra SEMPRE na analise funda e, com preco dentro da zona e
# funding sem veto adverso, vira candidato origem="plano_armado" mesmo
# sem |score| >= VARREDURA_SCORE_MIN (repique p/ short tem score misto
# por construcao). Quem decide vaga/entrada continua sendo a Muse pela
# ponte (ACEITAR/IGNORAR, depois BUY/SELL/WAIT): plano NAO cria entrada,
# nao muda limiar/stop/tamanho e nao toca demo/kill-switch/teto.
PLANOS_MAX = 8                         # teto de planos armados por rodada
# Auto-replanejo/auto-arme (16/12): plano vencido ou fora da zona
# alem disto e replanejado com candidato fresco (gates score/vol/
# RR/funding em zeus_plano_exec.reconciliar_planos); vaga livre arma
# o top candidato sozinho. Antes: vencido era descartado em silencio
# (carregar_planos), fora-da-zona virava mira eterna e plano_sugerido
# usava margem_pct (executor exige margem_max_pct) sem expira_em/
# vol_min — candidato nunca virava plano executavel sozinho.
REPLANEJO_DIST_ZONA_PCT = 1.0
PLANO_AUTO_VALIDADE_MIN = 90

# Lista de moedas da Binance DEMO (ordem do Danilo 11/12/2026): o vigia
# so pesquisa/sugere moedas que existem na demo, para nao trazer
# informacao falsa (sugerir moeda sem preco na demo). Fonte:
# demo-fapi.binance.com/fapi/v1/exchangeInfo, snapshot 11/12/2026
# (serverTime 1796639586287): 744 simbolos no total, menos 43 com
# quoteAsset diferente de USDT e menos 139 com status diferente de
# TRADING (62 SETTLING, 64 PENDING_TRADING, 12 DELIVERING, 1 PRE_SETTLE,
# 1 TRADING_HALT) = 562 simbolos TRADING+USDT. Fora da lista, por
# exemplo: BTWUSDT e PONSUSDT (ausentes do endpoint), ALLOUSDT, EVAAUSDT
# e ZKCUSDT (PENDING_TRADING). Os 4 simbolos com caracteres nao-ASCII
# (teste em chines) estao na lista mas sao inertes: _par_valido ja os
# rejeita pelo regex. Se a Binance mudar a lista da demo, atualizar
# este conjunto (o analista continua validando o preco na demo antes de
# ACEITAR, entao um simbolo removido da demo e barrado a jusante).
DEMO_TRADING_USDT = frozenset({
    "0GUSDT", "1000000BOBUSDT", "1000000MOGUSDT", "1000BONKUSDT", "1000CATUSDT", "1000CHEEMSUSDT", "1000FLOKIUSDT", "1000LUNCUSDT",
    "1000PEPEUSDT", "1000RATSUSDT", "1000SATSUSDT", "1000SHIBUSDT", "1000WHYUSDT", "1000XECUSDT", "1000XUSDT", "1INCHUSDT",
    "1MBABYDOGEUSDT", "42USDT", "4USDT", "AAVEUSDT", "ACEUSDT", "ACHUSDT", "ACTUSDT", "ACUUSDT",
    "ACXUSDT", "ADAUSDT", "AEROUSDT", "AEVOUSDT", "AGLDUSDT", "AGTUSDT", "AIAUSDT", "AINUSDT",
    "AIOTUSDT", "AIOUSDT", "AIUSDT", "AIXBTUSDT", "AKEUSDT", "AKTUSDT", "ALCHUSDT", "ALGOUSDT",
    "ALICEUSDT", "ALLUSDT", "ALPINEUSDT", "ALTUSDT", "AMZNUSDT", "ANIMEUSDT", "ANKRUSDT", "APEUSDT",
    "API3USDT", "APRUSDT", "APTUSDT", "ARBUSDT", "ARCUSDT", "ARIAUSDT", "ARKMUSDT", "ARKUSDT",
    "ARPAUSDT", "ARUSDT", "ASRUSDT", "ASTERUSDT", "ASTRUSDT", "ATAUSDT", "ATHUSDT", "ATOMUSDT",
    "ATUSDT", "AUCTIONUSDT", "AUSDT", "AVAAIUSDT", "AVAUSDT", "AVAXUSDT", "AVNTUSDT", "AWEUSDT",
    "AXLUSDT", "AXSUSDT", "AZTECUSDT", "B2USDT", "BABYUSDT", "BANANAS31USDT", "BANANAUSDT", "BANDUSDT",
    "BANKUSDT", "BANUSDT", "BARDUSDT", "BASUSDT", "BATUSDT", "BBUSDT", "BCHUSDT", "BEAMXUSDT",
    "BEATUSDT", "BELUSDT", "BERAUSDT", "BICOUSDT", "BIDUSDT", "BIGTIMEUSDT", "BIOUSDT", "BIRBUSDT",
    "BLESSUSDT", "BLURUSDT", "BMTUSDT", "BNBUSDT", "BNTUSDT", "BOBUSDT", "BOMEUSDT", "BRETTUSDT",
    "BREVUSDT", "BROCCOLI714USDT", "BROCCOLIF3BUSDT", "BRUSDT", "BSBUSDT", "BSBUSDT_260618", "BSBUSDT_260625", "BSVUSDT",
    "BTCDOMUSDT", "BTCUSDT", "BTCUSDT_261225", "BTRUSDT", "BULLAUSDT", "BUSDT", "C98USDT", "CAKEUSDT",
    "CARVUSDT", "CATIUSDT", "CCUSDT", "CELOUSDT", "CELRUSDT", "CETUSUSDT", "CFXUSDT", "CGPTUSDT",
    "CHESSUSDT", "CHILLGUYUSDT", "CHRUSDT", "CHZUSDT", "CKBUSDT", "CLANKERUSDT", "COAIUSDT", "COINUSDT",
    "COLLECTUSDT", "COMMONUSDT", "COMPUSDT", "COOKIEUSDT", "COSUSDT", "COTIUSDT", "COWUSDT", "CRCLUSDT",
    "CROSSUSDT", "CRVUSDT", "CTSIUSDT", "CUDISUSDT", "CUSDT", "CYBERUSDT", "CYSUSDT", "DAMUSDT",
    "DASHUSDT", "DEEPUSDT", "DEFUSDT", "DEGENUSDT", "DENTUSDT", "DEXEUSDT", "DFUSDT", "DIAUSDT",
    "DMCUSDT", "DODOXUSDT", "DOGEUSDT", "DOGSUSDT", "DOLOUSDT", "DOODUSDT", "DOTUSDT", "DRIFTUSDT",
    "DUSDT", "DUSKUSDT", "DYDXUSDT", "DYMUSDT", "EDUUSDT", "EGLDUSDT", "EIGENUSDT", "ENAUSDT",
    "ENJUSDT", "ENSUSDT", "EPICUSDT", "EPTUSDT", "ERAUSDT", "ESPORTSUSDT", "ESPUSDT", "ETCUSDT",
    "ETHFIUSDT", "ETHUSDT", "ETHUSDT_261225", "ETHWUSDT", "EULUSDT", "EWJUSDT", "FARTCOINUSDT", "FETUSDT",
    "FHEUSDT", "FIDAUSDT", "FIGHTUSDT", "FILUSDT", "FIOUSDT", "FISUSDT", "FLOCKUSDT", "FLOWUSDT",
    "FLUIDUSDT", "FLUXUSDT", "FOGOUSDT", "FORMUSDT", "FORTHUSDT", "FRAXUSDT", "FUNUSDT", "FUSDT",
    "FXSUSDT", "GALAUSDT", "GASUSDT", "GHSTUSDT", "GIGGLEUSDT", "GLMUSDT", "GMTUSDT", "GMXUSDT",
    "GOATUSDT", "GOOGLUSDT", "GPSUSDT", "GRASSUSDT", "GRIFFAINUSDT", "GRTUSDT", "GTCUSDT", "GUAUSDT",
    "GUNUSDT", "GUSDT", "GWEIUSDT", "HAEDALUSDT", "HANAUSDT", "HBARUSDT", "HEIUSDT", "HEMIUSDT",
    "HFTUSDT", "HIGHUSDT", "HIPPOUSDT", "HIVEUSDT", "HMSTRUSDT", "HOLOUSDT", "HOMEUSDT", "HOODUSDT",
    "HOOKUSDT", "HOTUSDT", "HUMAUSDT", "HUSDT", "HYPERUSDT", "HYPEUSDT", "ICNTUSDT", "ICXUSDT",
    "IDOLUSDT", "IDUSDT", "ILVUSDT", "IMXUSDT", "INITUSDT", "INJUSDT", "INTCUSDT", "INUSDT",
    "INXUSDT", "IOSTUSDT", "IOTAUSDT", "IOTXUSDT", "IOUSDT", "IPUSDT", "IRUSDT", "JASMYUSDT",
    "JCTUSDT", "JELLYJELLYUSDT", "JOEUSDT", "JSTUSDT", "JTOUSDT", "JUPUSDT", "KAIAUSDT", "KAITOUSDT",
    "KASUSDT", "KAVAUSDT", "KERNELUSDT", "KITEUSDT", "KMNOUSDT", "KNCUSDT", "KOMAUSDT", "KORUUSDT",
    "KSMUSDT", "LABUSDT", "LAUSDT", "LAYERUSDT", "LDOUSDT", "LIGHTUSDT", "LINEAUSDT", "LINKUSDT",
    "LISTAUSDT", "LPTUSDT", "LQTYUSDT", "LRCUSDT", "LSKUSDT", "LTCUSDT", "LUMIAUSDT", "LUNA2USDT",
    "MAGICUSDT", "MAGMAUSDT", "MANAUSDT", "MANTAUSDT", "MASKUSDT", "MAVUSDT", "MBOXUSDT", "MEGAUSDT",
    "MELANIAUSDT", "MEMEUSDT", "MERLUSDT", "METAUSDT", "METISUSDT", "METUSDT", "MEUSDT", "MEWUSDT",
    "MILKUSDT", "MINAUSDT", "MIRAUSDT", "MITOUSDT", "MLNUSDT", "MOCAUSDT", "MONUSDT", "MOODENGUSDT",
    "MORPHOUSDT", "MOVEUSDT", "MOVRUSDT", "MSTRUSDT", "MTLUSDT", "MUBARAKUSDT", "MUSDT", "MUUSDT",
    "MVLLUSDT", "MYROUSDT", "MYXUSDT", "NAORISUSDT", "NEARUSDT", "NEIROUSDT", "NEOUSDT", "NEWTUSDT",
    "NIGHTUSDT", "NILUSDT", "NMRUSDT", "NOTUSDT", "NTRNUSDT", "NVDAUSDT", "NXPCUSDT", "OBOLUSDT",
    "OGNUSDT", "OGUSDT", "OMUSDT", "ONDOUSDT", "ONEUSDT", "ONGUSDT", "ONTUSDT", "ONUSDT",
    "OPENAIUSDT", "OPUSDT", "ORCAUSDT", "ORDERUSDT", "ORDIUSDT", "PARTIUSDT", "PAXGUSDT", "PAYPUSDT",
    "PENDLEUSDT", "PENGUUSDT", "PEOPLEUSDT", "PHAUSDT", "PHBUSDT", "PIPPINUSDT", "PIXELUSDT", "PLAYUSDT",
    "PLTRUSDT", "PLUMEUSDT", "PNUTUSDT", "POLUSDT", "POLYXUSDT", "PONKEUSDT", "POPCATUSDT", "PORT3USDT",
    "PORTALUSDT", "POWERUSDT", "POWRUSDT", "PROMPTUSDT", "PROMUSDT", "PROVEUSDT", "PTBUSDT", "PUFFERUSDT",
    "PUMPBTCUSDT", "PUNDIXUSDT", "PYTHUSDT", "QNTUSDT", "QNTXUSDT", "QQQUSDT", "QTUMUSDT", "QUICKUSDT",
    "QUSDT", "RAREUSDT", "RAVEUSDT", "RAYSOLUSDT", "RDNTUSDT", "REDUSDT", "REIUSDT", "RENDERUSDT",
    "RESOLVUSDT", "REZUSDT", "RIFUSDT", "RIVERUSDT", "RLCUSDT", "RONINUSDT", "ROSEUSDT", "RPLUSDT",
    "RSRUSDT", "RUNEUSDT", "RVNUSDT", "SAFEUSDT", "SAGAUSDT", "SAHARAUSDT", "SAMSUNGUSDT", "SANDUSDT",
    "SANTOSUSDT", "SAPIENUSDT", "SCRTUSDT", "SCRUSDT", "SEIUSDT", "SENTUSDT", "SFPUSDT", "SHELLUSDT",
    "SIGNUSDT", "SIRENUSDT", "SKATEUSDT", "SKHYNIXUSDT", "SKLUSDT", "SKRUSDT", "SKYAIUSDT", "SKYUSDT",
    "SLERFUSDT", "SLPUSDT", "SNXUSDT", "SOLUSDT", "SOLVUSDT", "SONICUSDT", "SOONUSDT", "SOPHUSDT",
    "SOXLUSDT", "SOXSUSDT", "SPACEUSDT", "SPCXUSDT", "SPELLUSDT", "SPKUSDT", "SPORTFUNUSDT", "SPXUSDT",
    "SPYUSDT", "SQDUSDT", "SSVUSDT", "STABLEUSDT", "STBLUSDT", "STEEMUSDT", "STGUSDT", "STORJUSDT",
    "STOUSDT", "STRKUSDT", "STXUSDT", "SUIUSDT", "SUNUSDT", "SUPERUSDT", "SUSDT", "SUSHIUSDT",
    "SWARMSUSDT", "SWELLUSDT", "SXPUSDT", "SXTUSDT", "SYNUSDT", "SYRUPUSDT", "SYSUSDT", "TACUSDT",
    "TAGUSDT", "TAIKOUSDT", "TAKEUSDT", "TAOUSDT", "TAUSDT", "THETAUSDT", "THEUSDT", "TIAUSDT",
    "TNSRUSDT", "TOKENUSDT", "TONUSDT", "TOSHIUSDT", "TOWNSUSDT", "TRADOORUSDT", "TRBUSDT", "TREEUSDT",
    "TRIAUSDT", "TRUMPUSDT", "TRUUSDT", "TRXUSDT", "TSLAUSDT", "TSTUSDT", "TURBOUSDT", "TUSDT",
    "TUTUSDT", "TWTUSDT", "UBUSDT", "UMAUSDT", "UNIUSDT", "USDCUSDT", "USELESSUSDT", "USTCUSDT",
    "USUALUSDT", "USUSDT", "VANAUSDT", "VANRYUSDT", "VELODROMEUSDT", "VELVETUSDT", "VETUSDT", "VICUSDT",
    "VINEUSDT", "VIRTUALUSDT", "VOXELUSDT", "VTHOUSDT", "VVVUSDT", "WALUSDT", "WAXPUSDT", "WCTUSDT",
    "WETUSDT", "WIFUSDT", "WLDUSDT", "WLFIUSDT", "WOOUSDT", "WUSDT", "XAGUSDT", "XAIUSDT",
    "XANUSDT", "XAUUSDT", "XLMUSDT", "XMRUSDT", "XNYUSDT", "XPDUSDT", "XPINUSDT", "XPLUSDT",
    "XPTUSDT", "XRPUSDT", "XTZUSDT", "XVGUSDT", "XVSUSDT", "YALAUSDT", "YBUSDT", "YFIUSDT",
    "YGGUSDT", "ZAMAUSDT", "ZECUSDT", "ZENUSDT", "ZEREBROUSDT", "ZETAUSDT", "ZILUSDT", "ZKJUSDT",
    "ZKPUSDT", "ZKUSDT", "ZORAUSDT", "ZRCUSDT", "ZROUSDT", "ZRXUSDT", "币安人生USDT", "我踏马来了USDT",
    "测试测试USDT", "牛来USDT",
})


# Perps TradFi (acoes/ETFs/commodities/pre-IPO) que EXISTEM na demo mas
# a conta demo NAO executa: ordem recusada com -4411 "Please sign
# TradFi-Perps agreement contract" (MU 16/12 06:36, vaga morta no
# leque). Causa: o snapshot DEMO_TRADING_USDT so filtrou
# quoteAsset=USDT + status=TRADING, sem olhar contractType/
# underlyingType do exchangeInfo. Lista = tickers TradFi presentes no
# snapshot; o filtro dinamico por contractType em buscar_universo_24h
# cobre listagens novas. Se o Danilo assinar o acordo um dia, esvaziar
# esta lista (decisao dele) reabilita tudo.
TRADFI_PERPS_SEM_ACORDO = frozenset({
    "AMZNUSDT", "COINUSDT", "CRCLUSDT", "EWJUSDT", "GOOGLUSDT",
    "HOODUSDT", "INTCUSDT", "KORUUSDT", "METAUSDT", "MSTRUSDT",
    "MUUSDT", "NVDAUSDT", "OPENAIUSDT", "PAYPUSDT", "PLTRUSDT",
    "QQQUSDT", "SAMSUNGUSDT", "SKHYNIXUSDT", "SOXLUSDT", "SOXSUSDT",
    "SPCXUSDT", "SPYUSDT", "TSLAUSDT", "XAGUSDT", "XAUUSDT",
    "XPDUSDT", "XPTUSDT",
})


def eh_tradfi_sem_acordo(par):
    """True p/ perp TradFi nao executavel na conta demo (-4411)."""
    return isinstance(par, str) and par.upper() in TRADFI_PERPS_SEM_ACORDO


# ---------------------------------------------------------------------------
# Utilidades de tempo / texto (mesmo molde de zeus_sentimento.py)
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


def _par_valido(par):
    return isinstance(par, str) and re.fullmatch(r"[A-Z0-9]{2,12}USDT", par or "") is not None


def _leque_migrar_antigo(leque):
    """Migra o formato antigo {'ancora': ..., 'segunda_vaga': ...} p/ o
    novo {'vagas': [...]}. Devolve a lista de vagas (o BTC perde a
    protecao, nao o slot). Espelho de zeus_sentimento."""
    vagas = []
    antiga = (leque or {}).get("ancora")
    if _par_valido(antiga):
        vagas.append(antiga)
    seg = (leque or {}).get("segunda_vaga")
    if isinstance(seg, dict) and _par_valido(seg.get("par")):
        if seg["par"] not in vagas:
            vagas.append(seg["par"])
    return vagas[:LEQUE_MAX_MOEDAS]


def _leque_pares(dados):
    """Pares do leque (P1: 2 vagas do grupo, sem ancora fixa). Sem chave
    'leque' valida: o leque legado (BTC/ETH/SOL/BNB) — fail-open.
    Formato antigo migra em leitura (ancora -> vaga 1, segunda -> vaga 2)."""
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
    return _leque_migrar_antigo(leque)


# ---------------------------------------------------------------------------
# HTTP publico (Binance) — http_get(url, params) -> json | None
# ---------------------------------------------------------------------------

def http_get_padrao(url, params=None, timeout=(4, 7)):
    """GET publico com requests (molde do monitor). None em falha."""
    if requests is None:
        return None
    try:
        r = requests.get(url, params=params or {}, timeout=timeout)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


def buscar_klines(http_get, simbolo, intervalo, limite=100):
    """Candles FECHADOS: lista de (open, high, low, close, volume).
    Descarta o ultimo, ainda em formacao (mesmo padrao do trader e do
    monitor)."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/klines",
                     {"symbol": simbolo, "interval": intervalo, "limit": limite})
    if not isinstance(dados, list) or not dados:
        return None
    try:
        return [(float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]))
                for k in dados[:-1]]
    except Exception:
        return None


def _buscar_premium_index(http_get, simbolo):
    """(funding_pct, mark_price). None em falha — o padrao de funding
    e pulado, nunca inventado."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/premiumIndex", {"symbol": simbolo})
    if not isinstance(dados, dict):
        return None, None
    try:
        funding = float(dados.get("lastFundingRate", 0.0) or 0.0) * 100.0
    except Exception:
        funding = None
    try:
        mark = float(dados.get("markPrice"))
    except Exception:
        mark = None
    return funding, mark


def _buscar_spread(http_get, simbolo):
    """spread_pct = (ask-bid)/mid * 100. None em falha."""
    dados = http_get(f"{BINANCE_REST}/fapi/v1/ticker/bookTicker", {"symbol": simbolo})
    if not isinstance(dados, dict):
        return None
    try:
        bid, ask = float(dados["bidPrice"]), float(dados["askPrice"])
        mid = (bid + ask) / 2.0
        if mid <= 0:
            return None
        return (ask - bid) / mid * 100.0
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Matematica (mesmas formulas do bot/monitor — a casa ja duplica estes
# helpers entre bot_telegram_loop.py e zeus_monitor_ao_vivo.py)
# ---------------------------------------------------------------------------

def _ema(valores, n):
    k = 2.0 / (n + 1.0)
    e = valores[0]
    for v in valores[1:]:
        e = v * k + e * (1.0 - k)
    return e


def _rsi(fechamentos, n=14):
    if len(fechamentos) < n + 1:
        return None
    ganhos = perdas = 0.0
    for i in range(1, n + 1):
        d = fechamentos[i] - fechamentos[i - 1]
        ganhos += max(d, 0.0)
        perdas += max(-d, 0.0)
    mg, mp = ganhos / n, perdas / n
    for i in range(n + 1, len(fechamentos)):
        d = fechamentos[i] - fechamentos[i - 1]
        mg = (mg * (n - 1) + max(d, 0.0)) / n
        mp = (mp * (n - 1) + max(-d, 0.0)) / n
    if mp == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + mg / mp)


def _atr_pct(candles, n=14):
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i][1], candles[i][2], candles[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n or candles[-1][3] <= 0:
        return None
    return (sum(trs[-n:]) / n) / candles[-1][3] * 100.0


def _ema200_e_cruzamentos(c1h, janela=24):
    """(EMA200 de 1h, nº de vezes que o preco cruzou a EMA200 nas
    ultimas `janela` horas). (None, 0) sem historico."""
    if len(c1h) < 200 + janela:
        return None, 0
    k = 2.0 / 201.0
    e = sum(c1h[:200]) / 200.0
    serie = []
    for v in c1h[200:]:
        e = v * k + e * (1.0 - k)
        serie.append(e)
    ult = c1h[-janela:]
    lado_prev, cruz = None, 0
    for v, em in zip(ult, serie[-janela:]):
        lado_atual = 1 if v > em else -1
        if lado_prev is not None and lado_atual != lado_prev:
            cruz += 1
        lado_prev = lado_atual
    return serie[-1], cruz


def _tendencia(preco, ema9, ema21):
    """alta / baixa / lateral, por EMA9 x EMA21 e preco x EMA21."""
    if preco is None or ema9 is None or ema21 is None:
        return "lateral"
    if preco > ema21 and ema9 > ema21:
        return "alta"
    if preco < ema21 and ema9 < ema21:
        return "baixa"
    return "lateral"


# ---------------------------------------------------------------------------
# Padroes de candle (15m, 2 ultimos candles fechados)
# ---------------------------------------------------------------------------

def detectar_padrao_candle(k15):
    """engulfing_alta / engulfing_baixa / martelo / estrela_cadente /
    doji / None. Corpo minimo de 0,05% para nao classificar ruido."""
    if not k15 or len(k15) < 2:
        return None
    o1, h1, l1, c1, _v1 = k15[-2]
    o2, h2, l2, c2, _v2 = k15[-1]
    if c1 <= 0 or c2 <= 0:
        return None
    corpo1 = abs(c1 - o1) / c1
    corpo2 = abs(c2 - o2) / c2
    # Doji: corpo quase inexistente no ultimo candle.
    if corpo2 < 0.0005 and (h2 - l2) / c2 >= 0.002:
        return "doji"
    if corpo2 < 0.0005:
        return None
    # Engulfing: o corpo do ultimo cobre o corpo do anterior.
    if c1 < o1 and c2 > o2 and o2 <= c1 and c2 >= o1 and corpo2 > corpo1:
        return "engulfing_alta"
    if c1 > o1 and c2 < o2 and o2 >= c1 and c2 <= o1 and corpo2 > corpo1:
        return "engulfing_baixa"
    # Martelo: corpo pequeno no topo, pavio inferior >= 2x o corpo.
    pavio_inf = min(o2, c2) - l2
    pavio_sup = h2 - max(o2, c2)
    corpo_abs = abs(c2 - o2)
    if corpo_abs > 0 and pavio_inf >= 2 * corpo_abs and pavio_sup <= corpo_abs:
        if c2 > o2:
            return "martelo"
    # Estrela cadente: corpo pequeno embaixo, pavio superior >= 2x.
    if corpo_abs > 0 and pavio_sup >= 2 * corpo_abs and pavio_inf <= corpo_abs:
        if c2 < o2:
            return "estrela_cadente"
    return None


# ---------------------------------------------------------------------------
# Direcao de um padrao (para o registro e para a linha do prompt)
# ---------------------------------------------------------------------------

def _direcao_padrao(padrao, vela, analise):
    """LONG / SHORT / None. RSI extremo e funding extremo sao lidos
    como reversao (topo -> SHORT, fundo -> LONG); cruzamento e vela
    seguem a direcao do movimento; spike segue a tendencia de 1h;
    spread e doji nao tem direcao."""
    if padrao == "rsi_extremo":
        rsi = (analise or {}).get("rsi_15m")
        if rsi is not None:
            return "SHORT" if rsi >= LIMIAR_RSI_EXTREMO_ALTO else "LONG"
        return None
    if padrao == "funding_extremo":
        funding = (analise or {}).get("funding_pct")
        if funding is not None:
            return "SHORT" if funding > 0 else "LONG"
        return None
    if padrao in ("cruzamento_ema9_21_15m", "cruzamento_ema9_21_1h"):
        tf = "15m" if padrao.endswith("15m") else "1h"
        tfs = (analise or {}).get("timeframes") or {}
        ema9 = (tfs.get(tf) or {}).get("ema9")
        ema21 = (tfs.get(tf) or {}).get("ema21")
        if ema9 is not None and ema21 is not None:
            return "LONG" if ema9 > ema21 else "SHORT"
        return None
    if padrao == "spike_volume":
        tfs = (analise or {}).get("timeframes") or {}
        tend = ((tfs.get("1h") or {}).get("tendencia"))
        return "LONG" if tend == "alta" else ("SHORT" if tend == "baixa" else None)
    if padrao == "swing":
        swing = (analise or {}).get("swing") or {}
        return "LONG" if swing.get("direcao") == "alta" else (
            "SHORT" if swing.get("direcao") == "baixa" else None)
    if vela in ("engulfing_alta", "martelo"):
        return "LONG"
    if vela in ("engulfing_baixa", "estrela_cadente"):
        return "SHORT"
    return None


# ---------------------------------------------------------------------------
# Analise de um par (klines 15m + 1h + 4h)
# ---------------------------------------------------------------------------

def analisar_par(http_get, par, agora=None):
    """Analise completa de um par. None sem dados suficientes (o
    chamador conta como falha e segue — fail-open)."""
    try:
        k15 = buscar_klines(http_get, par, "15m", 100)
        k1h = buscar_klines(http_get, par, "1h", 260)
        k4h = buscar_klines(http_get, par, "4h", 100)
        if not k15 or not k1h or not k4h:
            return None
        if len(k15) < 30 or len(k1h) < 30 or len(k4h) < 30:
            return None
        c15 = [c[3] for c in k15]
        c1h_full = [c[3] for c in k1h]
        c1h = c1h_full[-100:]
        c4h = [c[3] for c in k4h]
        ema9_15, ema21_15 = _ema(c15, 9), _ema(c15, 21)
        ema9_1h, ema21_1h = _ema(c1h, 9), _ema(c1h, 21)
        ema9_4h, ema21_4h = _ema(c4h, 9), _ema(c4h, 21)
        # EMAs do candle anterior (para o cruzamento do catalogo).
        ema9_15_ant = _ema(c15[:-1], 9) if len(c15) > 30 else None
        ema21_15_ant = _ema(c15[:-1], 21) if len(c15) > 30 else None
        ema9_1h_ant = _ema(c1h[:-1], 9) if len(c1h) > 30 else None
        ema21_1h_ant = _ema(c1h[:-1], 21) if len(c1h) > 30 else None
        ema200_1h, cruz_ema200 = _ema200_e_cruzamentos(c1h_full)
        rsi = _rsi(c15, 14)
        atr = _atr_pct(k15, 14)
        if rsi is None or atr is None:
            return None
        vols = [c[4] for c in k15]
        vol_ratio = None
        if len(vols) >= 22:
            media_vol = sum(vols[-22:-2]) / 20.0
            if media_vol > 0:
                vol_ratio = (sum(vols[-2:]) / 2.0) / media_vol
                # Volume fresco do candle atual pro-rata (buscar_klines
                # descarta o candle em formacao: confirmacao chegava
                # 15-30min atrasada, gate volume barrou 36/46). Gate
                # segue >=0,85; fracao minima 0,2 evita spike inicial.
                try:
                    import time as _time
                    _raw = http_get(f"{BINANCE_REST}/fapi/v1/klines",
                                    {"symbol": par, "interval": "15m",
                                     "limit": 2})
                    if isinstance(_raw, list) and _raw:
                        _frac = ((_time.time() * 1000.0
                                  - float(_raw[-1][0])) / 900000.0)
                        if _frac >= 0.2:
                            vol_ratio = max(vol_ratio, (
                                float(_raw[-1][5]) / min(_frac, 1.0))
                                / media_vol)
                except Exception:
                    pass
        funding, _mark = _buscar_premium_index(http_get, par)
        spread = _buscar_spread(http_get, par)
        # Score tecnico: os mesmos 4 componentes do bot
        # (calcular_sinal_tecnico): EMA 15m, EMA 1h, RSI 15m, momentum 2h.
        mom_2h = (c15[-1] / c15[-9] - 1.0) * 100.0 if len(c15) >= 9 and c15[-9] > 0 else 0.0
        s1 = 1 if ema9_15 > ema21_15 else -1
        s2 = 1 if ema9_1h > ema21_1h else -1
        s3 = 1 if 52 <= rsi <= 68 else (-1 if 32 <= rsi <= 48 else 0)
        s4 = 1 if mom_2h > 0.3 else (-1 if mom_2h < -0.3 else 0)
        score = s1 + s2 + s3 + s4
        # Swing em resolucao 15m (S1 do catalogo: >= 0,30% em <= 15 min).
        swing = None
        if len(c15) >= 2 and c15[-2] > 0:
            mov = (c15[-1] / c15[-2] - 1.0) * 100.0
            if abs(mov) >= LIMIAR_SWING_PCT:
                swing = {"direcao": "alta" if mov > 0 else "baixa",
                         "amplitude_pct": round(abs(mov), 3)}
        # Suporte / resistencia: min/max dos ultimos 20 candles de 1h.
        ult_1h = k1h[-20:]
        suporte = min(c[2] for c in ult_1h)
        resistencia = max(c[1] for c in ult_1h)
        ult_72h = k1h[-72:]
        suporte_72h = min(c[2] for c in ult_72h)
        resistencia_72h = max(c[1] for c in ult_72h)
        preco = c15[-1]
        tfs = {
            "15m": {"rsi": round(rsi, 1), "ema9": round(ema9_15, 4),
                    "ema21": round(ema21_15, 4),
                    "tendencia": _tendencia(preco, ema9_15, ema21_15)},
            "1h": {"ema9": round(ema9_1h, 4), "ema21": round(ema21_1h, 4),
                   "tendencia": _tendencia(preco, ema9_1h, ema21_1h)},
            "4h": {"ema9": round(ema9_4h, 4), "ema21": round(ema21_4h, 4),
                   "tendencia": _tendencia(preco, ema9_4h, ema21_4h)},
        }
        analise = {
            "simbolo": par,
            "preco": round(preco, 4),
            "timeframes": tfs,
            "score_tecnico": score,
            "componentes": {"ema15m": s1, "ema1h": s2, "rsi": s3, "mom2h": s4},
            "rsi_15m": round(rsi, 1),
            "atr_15m_pct": round(atr, 3),
            "mom_2h_pct": round(mom_2h, 3),
            "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
            "funding_pct": round(funding, 4) if funding is not None else None,
            "spread_pct": round(spread, 4) if spread is not None else None,
            "ema200_1h": round(ema200_1h, 4) if ema200_1h is not None else None,
            "ema200_dist_pct": (round((preco / ema200_1h - 1.0) * 100.0, 2)
                                if ema200_1h else None),
            "cruz_ema200_24h": cruz_ema200,
            "regime": ("acima_ema200" if ema200_1h and preco > ema200_1h else
                       "abaixo_ema200" if ema200_1h else None),
            "suporte": round(suporte, 4),
            "resistencia": round(resistencia, 4),
            "dist_suporte_pct": round((preco / suporte - 1.0) * 100.0, 2) if suporte > 0 else None,
            "dist_resistencia_pct": round((resistencia / preco - 1.0) * 100.0, 2) if preco > 0 else None,
            "dist_suporte_72h_pct": round((preco / suporte_72h - 1.0) * 100.0, 2) if suporte_72h > 0 else None,
            "dist_resistencia_72h_pct": round((resistencia_72h / preco - 1.0) * 100.0, 2) if preco > 0 else None,
            "swing": swing,
        }
        # Catalogo do monitor (snapshot no formato exato dele).
        snapshot = {
            "simbolo": par,
            "preco": analise["preco"],
            "ema9_15m": round(ema9_15, 4), "ema21_15m": round(ema21_15, 4),
            "ema9_1h": round(ema9_1h, 4), "ema21_1h": round(ema21_1h, 4),
            "ema200_1h": analise["ema200_1h"],
            "rsi_15m": analise["rsi_15m"],
            "atr_15m_pct": analise["atr_15m_pct"],
            "vol_ratio": analise["vol_ratio"],
            "funding_pct": analise["funding_pct"],
            "spread_pct": analise["spread_pct"],
            "cruz_ema200_24h": cruz_ema200,
        }
        if _CLASSIFICAR_MONITOR is not None:
            try:
                padrao = _CLASSIFICAR_MONITOR(
                    snapshot, swing_recente=swing,
                    ema9_15m_ant=ema9_15_ant, ema21_15m_ant=ema21_15_ant,
                    ema9_1h_ant=ema9_1h_ant, ema21_1h_ant=ema21_1h_ant)
            except Exception:
                padrao = "nenhum"
        else:
            padrao = "nenhum"
        vela = detectar_padrao_candle(k15)
        analise["padrao"] = padrao if padrao not in (None, "") else "nenhum"
        analise["vela"] = vela
        analise["direcao"] = _direcao_padrao(analise["padrao"], vela, analise)
        analise["tem_sinal"] = bool(
            analise["padrao"] != "nenhum" or vela is not None)
        return analise
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Registro (formato do ANCHOR-REPORT §7) e linha do prompt
# ---------------------------------------------------------------------------

def montar_resumo(analise):
    """Frase curta pt-BR com o essencial do padrao (vai para o registro
    e para a linha do prompt)."""
    if not analise:
        return ""
    tfs = analise.get("timeframes") or {}
    t15 = (tfs.get("15m") or {}).get("tendencia", "?")
    t1h = (tfs.get("1h") or {}).get("tendencia", "?")
    t4h = (tfs.get("4h") or {}).get("tendencia", "?")
    partes = []
    padrao = analise.get("padrao") or "nenhum"
    if padrao != "nenhum":
        partes.append("padrão %s" % padrao.replace("_", " "))
    if analise.get("vela"):
        partes.append("vela %s" % analise["vela"].replace("_", " "))
    partes.append("RSI15m %s" % analise.get("rsi_15m"))
    partes.append("15m %s / 1h %s / 4h %s" % (t15, t1h, t4h))
    if analise.get("ema200_1h") is not None:
        partes.append("EMA200 1h %s (%+.2f%%, %s cruz./24h)"
                      % ("acima" if analise.get("regime") == "acima_ema200" else "abaixo",
                         analise.get("ema200_dist_pct") or 0.0, analise.get("cruz_ema200_24h")))
    if analise.get("dist_suporte_pct") is not None:
        partes.append("suporte %s (+%s%%)" % (analise.get("suporte"), analise.get("dist_suporte_pct")))
    if analise.get("dist_resistencia_pct") is not None:
        partes.append("resistência %s (+%s%%)" % (analise.get("resistencia"), analise.get("dist_resistencia_pct")))
    return "; ".join(partes) + "."


def montar_registro(par, analise, resumo_llm=None, agora=None):
    """Registro de vigia_padroes (ANCHOR-REPORT §7)."""
    agora_ts = _para_ts(agora)
    tfs = analise.get("timeframes") or {}
    return {
        "ts": _ts_iso(agora_ts),
        "ts_epoch": agora_ts,
        "simbolo": par,
        "padrao": analise.get("padrao") or "nenhum",
        "vela": analise.get("vela"),
        "direcao": analise.get("direcao"),
        "timeframes": tfs,
        "score_tecnico": analise.get("score_tecnico"),
        "componentes": analise.get("componentes"),
        "suporte": analise.get("suporte"),
        "resistencia": analise.get("resistencia"),
        "dist_suporte_pct": analise.get("dist_suporte_pct"),
        "dist_resistencia_pct": analise.get("dist_resistencia_pct"),
        "ema200_1h": analise.get("ema200_1h"),
        "ema200_dist_pct": analise.get("ema200_dist_pct"),
        "cruz_ema200_24h": analise.get("cruz_ema200_24h"),
        "regime": analise.get("regime"),
        "vol_ratio": analise.get("vol_ratio"),
        "funding_pct": analise.get("funding_pct"),
        "spread_pct": analise.get("spread_pct"),
        "atr_15m_pct": analise.get("atr_15m_pct"),
        "resumo": montar_resumo(analise),
        "resumo_llm": (resumo_llm or None),
        "origem": "vigia",
    }


def _ultimo_registro_par(lista, par):
    """Registro mais recente de `vigia_padroes` para o par (ou None)."""
    melhor = None
    for item in (lista or []):
        if not isinstance(item, dict) or item.get("simbolo") != par:
            continue
        ts = item.get("ts_epoch") or _ts_epoch(item.get("ts"))
        if ts is None:
            continue
        if melhor is None or ts > (melhor.get("ts_epoch") or 0):
            melhor = dict(item)
            melhor["ts_epoch"] = ts
    return melhor


def _mesmo_sinal(registro, analise, agora_ts):
    """True quando o registro ja cobre este sinal (dedup): mesmo
    (padrao, direcao, tendencia 1h, tendencia 4h) dentro de 6h."""
    if not registro or not analise:
        return False
    if agora_ts - int(registro.get("ts_epoch") or 0) > JANELA_DEDUP_SEG:
        return False
    tfs = (analise.get("timeframes") or {})
    reg_tfs = (registro.get("timeframes") or {})
    return (
        registro.get("padrao") == analise.get("padrao")
        and registro.get("direcao") == analise.get("direcao")
        and (reg_tfs.get("1h") or {}).get("tendencia") == (tfs.get("1h") or {}).get("tendencia")
        and (reg_tfs.get("4h") or {}).get("tendencia") == (tfs.get("4h") or {}).get("tendencia")
    )


def linha_vigia_prompt(par, dados, agora=None):
    """Linha somada ao prompt do LLM do analista (espelho de
    linha_sentimento_prompt). "" sem sinal — o prompt nao muda.
    So vale o registro mais recente do par, dentro de 6h — e so se o
    par ainda esta no leque (vaga antiga nao vaza para o prompt)."""
    try:
        lista = (dados or {}).get(CHAVE_VIGIA)
        if not isinstance(lista, list):
            return ""
        if par not in _leque_pares(dados):
            return ""
        agora_ts = _para_ts(agora)
        reg = _ultimo_registro_par(lista, par)
        if not reg:
            return ""
        if agora_ts - int(reg.get("ts_epoch") or 0) > JANELA_LINHA_SEG:
            return ""
        if (reg.get("padrao") or "nenhum") == "nenhum" and not reg.get("vela"):
            return ""
        base = (par or "?").replace("USDT", "")
        direcao = reg.get("direcao")
        dir_txt = "LONG" if direcao == "LONG" else ("SHORT" if direcao == "SHORT" else "sem direção")
        resumo = (reg.get("resumo") or "").strip()
        if len(resumo) > 200:
            resumo = resumo[:197].rstrip() + "…"
        score = reg.get("score_tecnico")
        score_txt = ("%+d" % score) if isinstance(score, int) else "n/d"
        return ("📈 Vigia %s: %s (%s) — %s Score técnico %s/4."
                % (base, (reg.get("padrao") or "nenhum").replace("_", " "),
                   dir_txt, resumo, score_txt))
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Leitura do B2 (mesmo contrato de carregar_estudos do sentimento)
# ---------------------------------------------------------------------------

def carregar_estudos(b2_get, b2_existe):
    """(dados, erro): o dict inteiro de estudos_mercado.json. Ausente
    -> ({}, False). Ilegivel/corrompido -> (None, True): quem chama NAO
    sobrescreve e tenta de novo depois."""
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


# ---------------------------------------------------------------------------
# Varredura
# ---------------------------------------------------------------------------

def _montar_prompt_llm(novos):
    """Prompt unico da rodada (no maximo 1 chamada de LLM): resume os
    padroes novos em pt-BR, sem decidir entrada/saida."""
    linhas = []
    for par, analise in novos:
        linhas.append("- %s: padrão %s, vela %s, direção %s; %s"
                      % (par, analise.get("padrao"),
                         analise.get("vela") or "—",
                         analise.get("direcao") or "—",
                         montar_resumo(analise)))
    return ("Você resume padrões de gráfico para o trader Zeus (só "
            "resumo, nunca decida entrada ou saída). Para cada padrão "
            "novo abaixo, escreva 1 frase curta em português com o que "
            "ele significa para o trader (tendência, risco de reversão, "
            "nível de suporte/resistência próximo). Responda só o "
            "resumo, sem JSON.\n" + "\n".join(linhas))


def varredura_vigia(http_get, fn_llm, b2_get, b2_existe, b2_put, agora=None):
    """Uma varredura do leque. -> (resumo, erro).

    resumo: pares, analisados, novos_padroes, novos_registros (lista
    de registros prontos p/ _grupo_anexar_lista_estudos), llm_chamadas,
    falhas, sem_sinal, duplicados, leque.
    erro=True -> B2 ilegivel: NADA foi escrito e nada deve ser escrito
    (o bot aborta antes de gravar).
    b2_put e recebido pelo molde da casa e NAO e chamado: a escrita e
    do bot, via _grupo_anexar_lista_estudos (download fresco + lock +
    teto 50), para nao disputar o arquivo inteiro com o monitor.
    """
    agora_ts = _para_ts(agora)
    if http_get is None:
        http_get = http_get_padrao
    dados, erro = carregar_estudos(b2_get, b2_existe)
    if erro:
        return {"pares": [], "analisados": 0, "novos_padroes": 0,
                "novos_registros": [], "llm_chamadas": 0, "falhas": 0,
                "sem_sinal": 0, "duplicados": 0, "leque": []}, True
    pares = _leque_pares(dados)
    lista_vigia = dados.get(CHAVE_VIGIA)
    if not isinstance(lista_vigia, list):
        lista_vigia = []
    novos = []
    falhas = 0
    sem_sinal = 0
    duplicados = 0
    for par in pares:
        analise = analisar_par(http_get, par, agora_ts)
        if analise is None:
            falhas += 1
            continue
        if not analise.get("tem_sinal"):
            sem_sinal += 1
            continue
        ultimo = _ultimo_registro_par(lista_vigia, par)
        if _mesmo_sinal(ultimo, analise, agora_ts):
            duplicados += 1
            continue
        novos.append((par, analise))
    llm_chamadas = 0
    resumo_llm = None
    if novos and fn_llm is not None:
        try:
            texto = fn_llm(_montar_prompt_llm(novos))
        except Exception:
            texto = None
        if isinstance(texto, str) and texto.strip():
            llm_chamadas = 1
            resumo_llm = texto.strip()[:RESUMO_LLM_MAX]
    registros = [montar_registro(par, analise, resumo_llm, agora_ts)
                 for par, analise in novos]
    return {"pares": list(pares), "analisados": len(pares) - falhas,
            "novos_padroes": len(novos), "novos_registros": registros,
            "llm_chamadas": llm_chamadas, "falhas": falhas,
            "sem_sinal": sem_sinal, "duplicados": duplicados,
            "leque": list(pares)}, False


# ---------------------------------------------------------------------------
# Varredura do leque a cada 20 min (ordem do Danilo, 10/12/2026)
# ---------------------------------------------------------------------------

def _eh_token_alavancado(par):
    """True p/ tokens alavancados (UP/DOWN/BULL/BEAR): decaem com o tempo
    e nao cabem no modelo de risco do trader — fora do universo.
    Exige um nome antes do sufixo ("BTCUPUSDT" sim; "UPUSDT" sozinho
    nao e token alavancado — nao existe esse par)."""
    if not isinstance(par, str):
        return False
    for suf in ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT"):
        if par.endswith(suf) and len(par) > len(suf):
            return True
    return False


def buscar_universo_24h(http_get, volume_min_usdt=None):
    """Triagem do universo (2 chamadas publicas, sem B2, sem LLM).
    -> (lista, erro): lista de {par, preco, variacao_24h_pct,
    volume_24h_usdt, funding_pct}, ordenada por |variacao 24h|
    (desempate por volume). So pares USDT validos, volume >= minimo,
    sem token alavancado. erro=True -> sem dados (o chamador aborta
    a rodada)."""
    if http_get is None:
        http_get = http_get_padrao
    volume_min = float(volume_min_usdt if volume_min_usdt is not None
                       else VARREDURA_VOLUME_MIN_USDT)
    try:
        tickers = http_get(f"{BINANCE_REST}/fapi/v1/ticker/24hr")
    except Exception:
        tickers = None
    if not isinstance(tickers, list) or not tickers:
        return [], True
    # TradFi dinamico: contractType != PERPETUAL no exchangeInfo
    # (ex. TRADFI_PERPETUAL) = nao executavel sem acordo (-4411).
    # Falha na leitura = so a denylist estatica (fail-open parcial,
    # nunca inventa bloqueio de cripto).
    tradfi_dinamico = set()
    try:
        info = http_get(f"{BINANCE_REST}/fapi/v1/exchangeInfo")
        for simb in (info or {}).get("symbols") or []:
            if isinstance(simb, dict) and simb.get("symbol"):
                ct = str(simb.get("contractType") or "PERPETUAL").upper()
                if ct != "PERPETUAL":
                    tradfi_dinamico.add(str(simb["symbol"]).upper())
    except Exception:
        pass
    funding = {}
    try:
        premios = http_get(f"{BINANCE_REST}/fapi/v1/premiumIndex")
        if isinstance(premios, list):
            for item in premios:
                if isinstance(item, dict) and item.get("symbol"):
                    try:
                        funding[str(item["symbol"])] = float(
                            item.get("lastFundingRate") or 0.0) * 100.0
                    except Exception:
                        pass
    except Exception:
        pass
    movers = []
    for t in tickers:
        try:
            if not isinstance(t, dict):
                continue
            par = str(t.get("symbol") or "")
            if not _par_valido(par) or _eh_token_alavancado(par):
                continue
            if par not in DEMO_TRADING_USDT:
                continue  # so moedas que existem na Binance demo (ordem do Danilo 11/12)
            if eh_tradfi_sem_acordo(par) or par in tradfi_dinamico:
                continue  # TradFi sem acordo na demo: ordem recusada -4411 (MU 16/12)
            volume = float(t.get("quoteVolume") or 0.0)
            if volume < volume_min:
                continue
            variacao = float(t.get("priceChangePercent") or 0.0)
            preco = float(t.get("lastPrice") or 0.0)
            if preco <= 0:
                continue
            movers.append({
                "par": par, "preco": preco,
                "variacao_24h_pct": round(variacao, 2),
                "volume_24h_usdt": round(volume, 2),
                "funding_pct": (round(funding[par], 4)
                                if par in funding else None),
            })
        except Exception:
            continue
    movers.sort(key=lambda m: (abs(m["variacao_24h_pct"]),
                               m["volume_24h_usdt"]), reverse=True)
    return movers, False


def carregar_planos(bruto, agora=None):
    """Valida planos armados -> lista limpa (fail-closed: item invalido
    sai, nunca inventa plano). ``bruto``: lista de dicts ou texto JSON
    ({"planos": [...]} ou [...]). Cada plano: {par, lado BUY|SELL,
    zona_min, zona_max, motivo, expira_em ISO opcional}. So par valido
    presente na demo (DEMO_TRADING_USDT), zona 0 < min <= max, no maximo
    PLANOS_MAX, sem par repetido, expirado fora."""
    agora_ts = _para_ts(agora)
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return []
    if isinstance(bruto, dict):
        bruto = bruto.get("planos")
    if not isinstance(bruto, list):
        return []
    planos, vistos = [], set()
    for item in bruto:
        if len(planos) >= PLANOS_MAX:
            break
        if not isinstance(item, dict):
            continue
        par = str(item.get("par") or "").upper()
        lado = str(item.get("lado") or "").upper()
        try:
            zmin = float(item.get("zona_min"))
            zmax = float(item.get("zona_max"))
        except Exception:
            continue
        if (par in vistos or not _par_valido(par)
                or eh_tradfi_sem_acordo(par)
                or par not in DEMO_TRADING_USDT
                or lado not in ("BUY", "SELL")
                or not (0 < zmin <= zmax)):
            continue
        expira = item.get("expira_em") or item.get("expira")
        if expira:
            exp_ts = _ts_epoch(str(expira))
            if exp_ts is None or exp_ts < agora_ts:
                continue
        vistos.add(par)
        plano = {"par": par, "lado": lado, "zona_min": zmin,
                 "zona_max": zmax,
                 "motivo": str(item.get("motivo") or "")[:200],
                 "expira_em": expira,
                 "catalisador": item.get("catalisador") is True,
                 "balcao": item.get("balcao") if item.get("balcao") in ("pinga", "grande") else None,
                 "anomalia": item.get("anomalia") is True,
                 "fallback_caca": item.get("fallback_caca") is True,
                 "caca_8h": item.get("caca_8h") is True,
                 "origem": str(item.get("origem") or "")[:40] or None,
                 "validado_muse": item.get("validado_muse") is True,
                 "validado_interno": item.get("validado_interno") is True,
                 "criado_em": item.get("criado_em")}
        # Preserva execucao (antes descartava: plano que passava pelo
        # vigia perdia stop/tp/margem e morria no carregar_planos_exec).
        if item.get("tp_pct") is None and item.get("alvo_pct") is not None:
            item = dict(item, tp_pct=item.get("alvo_pct"))
        for campo in ("stop_pct", "tp_pct", "margem_max_pct", "vol_min"):
            try:
                plano[campo] = float(item.get(campo))
            except Exception:
                plano[campo] = None
        if plano["margem_max_pct"] is None:
            try:
                plano["margem_max_pct"] = float(item.get("margem_pct"))
            except Exception:
                pass
        planos.append(plano)
    return planos


def _planos_vencidos_brutos(bruto, agora_ts):
    """Planos vencidos do bruto (carregar_planos os descarta): voltam
    so p/ reconciliar_planos tentar replanejar com candidato fresco
    em vez de sumirem em silencio. Fail-closed, nunca levanta."""
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return []
    if isinstance(bruto, dict):
        bruto = bruto.get("planos")
    if not isinstance(bruto, list):
        return []
    out = []
    for item in bruto:
        if not isinstance(item, dict) or not item.get("expira_em"):
            continue
        exp_ts = _ts_epoch(str(item["expira_em"]))
        par = str(item.get("par") or "").upper()
        if (exp_ts is None or exp_ts >= agora_ts or not _par_valido(par)
                or eh_tradfi_sem_acordo(par)
                or par not in DEMO_TRADING_USDT):
            continue
        try:
            zmin, zmax = float(item["zona_min"]), float(item["zona_max"])
        except Exception:
            continue
        out.append({"par": par, "lado": str(item.get("lado") or "").upper(),
                    "zona_min": zmin, "zona_max": zmax,
                    "expira_em": item["expira_em"],
                    "motivo": str(item.get("motivo") or "")[:200]})
    return out


def _qualidade_triagem(m):
    """Rank de triagem: movimento util (1-8%) + liquidez, nao o mais
    esticado. Ordenar so por |var24h| enchia a analise funda de
    pump/dump perto do corte de 12% e escondia correcao/armacao."""
    var = abs(float(m.get("variacao_24h_pct") or 0.0))
    vol = float(m.get("volume_24h_usdt") or 0.0)
    import math
    mov = var if var <= 8.0 else max(0.0, 8.0 - (var - 8.0))
    return mov + min(4.0, max(0.0, math.log10(vol) - 6.0)) if vol > 0 else mov


def _rr_estrutural(lado, analise):
    """(rr_liq, stop_pct, tp_pct): stop por ATR, alvo no nivel
    estrutural (resistencia p/ BUY, suporte p/ SELL), custo incluso."""
    atr = analise.get("atr_15m_pct")
    try:
        stop = min(2.5, max(1.2, 1.5 * float(atr))) if atr else 1.5
    except Exception:
        stop = 1.5
    tp = (analise.get("dist_resistencia_72h_pct") if lado == "BUY"
          else analise.get("dist_suporte_72h_pct"))
    if tp is None:
        tp = (analise.get("dist_resistencia_pct") if lado == "BUY"
              else analise.get("dist_suporte_pct"))
    try:
        tp = float(tp)
    except Exception:
        return None, round(stop, 2), None
    tp = min(tp, 4.5)
    if tp <= VARREDURA_CUSTO_PCT:
        return None, round(stop, 2), round(tp, 2)
    rr = (tp - VARREDURA_CUSTO_PCT) / (stop + VARREDURA_CUSTO_PCT)
    return round(rr, 2), round(stop, 2), round(tp, 2)


def carregar_catalisadores(bruto, agora=None):
    """Noticias/boatos vivos -> {par: catalisador} fail-closed.
    Aceita registros do sentimento (par/moeda/moedas/simbolo,
    sentimento, probabilidade, tipo/tipo_evento, motivo/titulo, ts).
    So demo, fresco (<=6h se ts presente), forte = noticia ou
    probabilidade>=60. Catalisador NUNCA cria entrada: forca analise
    funda e dispensa mov24h (antecipar antes do preco andar);
    vol/RR/funding/anti-esticar seguem barrando."""
    agora_ts=_para_ts(agora); out={}
    for item in (bruto or []):
        if not isinstance(item,dict): continue
        pares=[]
        for k in ("par","moeda","simbolo"):
            if item.get(k): pares.append(str(item[k]).upper())
        for m in (item.get("moedas") or []): pares.append(str(m).upper())
        pares=[x if x.endswith("USDT") else x+"USDT" for x in pares]
        ts=item.get("ts") or item.get("criado_em") or item.get("timestamp")
        try: ts=float(ts) if ts else None
        except Exception: ts=None
        if ts and agora_ts-ts>VARREDURA_CATALISADOR_JANELA_SEG: continue
        sent=str(item.get("sentimento") or "").lower()
        lado="BUY" if sent.startswith("pos") else ("SELL" if sent.startswith("neg") else None)
        try: prob=float(item.get("probabilidade")) if item.get("probabilidade") is not None else None
        except Exception: prob=None
        tipo=str(item.get("tipo_evento") or item.get("tipo") or "noticia").lower()
        forte=(tipo!="boato") or (prob is not None and prob>=60)
        for par in pares:
            if par in DEMO_TRADING_USDT and _par_valido(par) and not eh_tradfi_sem_acordo(par):
                novo={"par":par,"lado":lado,"sentimento":sent or None,
                      "probabilidade":prob,"tipo_evento":tipo,"forte":forte,
                      "motivo":str(item.get("motivo") or item.get("titulo") or "")[:200],"ts":ts}
                if par not in out or (forte and not out[par]["forte"]): out[par]=novo
    return out


def varredura_leque_20min(http_get, leque_pares, leque_origem, agora=None,
                          memoria=None, planos=None, catalisadores=None,
                          abertos=None, vagas_livres=None):
    """Uma varredura do leque e do mercado (20 min). -> resumo (dict).

    O VIGIA procura candidatos PARA o leque (o ciclo so avalia as vagas;
    uma moeda fora do leque nunca vira entrada ate entrar numa vaga).
    Puro: so HTTP publico (triagem + analisar_par); sem B2, sem LLM,
    sem escrita — a analise e descartada; so o resumo volta (o bot
    decide se posta o job vigia_sugestao). ``memoria`` (dict do bot,
    so em memoria): {"ultimo_score": {par: score}} — p/ detectar
    mudanca brusca; atualizado aqui (nada e salvo em disco/B2).

    ``abertos``: pares com posicao aberta (vagas_livres = 2-len).
    Sem abertos/vagas_livres assume 2 livres p/ ARMAR plano (armar
    nao e entrar: demo/kill/teto/posicoes seguem nos portoes do bot;
    o chamador deve passar abertos p/ contagem exata e persistir
    ``planos_finais_auto``/alimentar zeus_plano_exec no mesmo ciclo).
    resumo: {leque: {vagas, origem}, escaneados_n, analisados_n,
    falhas, top_movers, candidatos, mudancas, motivo_tipo, importante}.
    Cada candidato: {par, lado, score_tecnico, componentes, preco,
    variacao_24h_pct, volume_24h_usdt, funding_pct, funding_adverso,
    motivo}. ``motivo_tipo``: "candidato_forte" | "leque_vazio" |
    "mudanca_brusca" | None. ``importante``: True quando ha algo para
    o grupo (o bot posta o job); False -> nada a trazer.
    """
    agora_ts = _para_ts(agora)
    if http_get is None:
        http_get = http_get_padrao
    vagas = [p for p in (leque_pares or []) if _par_valido(p) and not eh_tradfi_sem_acordo(p)][:LEQUE_MAX_MOEDAS]  # vaga TradFi morta (-4411) nao vira candidato
    origem = str(leque_origem or "desconhecido")
    mem = memoria if isinstance(memoria, dict) else {}
    ultimos = mem.get("ultimo_score")
    if not isinstance(ultimos, dict):
        ultimos = {}
        mem["ultimo_score"] = ultimos
    universo, erro = buscar_universo_24h(http_get)
    if erro:
        return {"leque": {"vagas": list(vagas), "origem": origem},
                "escaneados_n": 0, "universo_demo_n": len(DEMO_TRADING_USDT),
                "sem_ticker_n": len(DEMO_TRADING_USDT),
                "analisados_n": 0, "falhas": 1,
                "top_movers": [], "candidatos": [], "mudancas": [], "mira": [], "gate_contagem": {}, "catalisadores_n": 0,
                "planos_finais_auto": [], "acoes_auto": [],
                "vagas_livres": 0,
                "motivo_tipo": None, "importante": False}
    # Alvos da analise funda: top movers fora do leque + vagas (re-checar)
    # + pares de plano armado (sempre, mesmo fora do top movers).
    planos_limpos = carregar_planos(planos, agora_ts)
    plano_por_par = {pl["par"]: pl for pl in planos_limpos}
    # Triagem em vias (letal, nao so top mover): momentum util +
    # moeda QUIETA liquida acumulando (pre-catalisador, var 0,3-3%) +
    # liquidez bruta. Plano/catalisador/leque forcados alem do teto.
    cat_por_par = carregar_catalisadores(catalisadores, agora_ts)
    liquidos=[m for m in universo
              if m["volume_24h_usdt"]>=VARREDURA_LIQUIDEZ_MIN_USDT
              and abs(m["variacao_24h_pct"])<=VARREDURA_MOV_24H_MAX_PCT
              and m["par"] not in vagas]
    alvos=[]
    def _via(lista, cota):
        n=0
        for m in lista:
            if n>=cota or len(alvos)>=VARREDURA_TOP_ANALISE: break
            if m["par"] not in alvos:
                alvos.append(m["par"]); n+=1
    _via(sorted(liquidos,key=_qualidade_triagem,reverse=True),18)
    _via(sorted([m for m in liquidos if 0.3<=abs(m["variacao_24h_pct"])<=3.0],
                key=lambda m:m["volume_24h_usdt"],reverse=True),12)
    _via(sorted(liquidos,key=lambda m:m["volume_24h_usdt"],reverse=True),10)
    for par in list(vagas)+list(plano_por_par)+list(cat_por_par):
        if par not in alvos:
            alvos.append(par)
    mov_por_par = {m["par"]: m for m in universo}
    candidatos = []
    pool_caca = []  # 3a vaga A+: RR>=1,45, gates finais em zeus_plano_exec
    preco_por_par = {}
    mira = []
    mudancas = []
    gate_contagem = {}
    falhas = 0
    analisados = 0
    for par in alvos:
        analise = analisar_par(http_get, par, agora_ts)
        if analise is None:
            falhas += 1
            continue
        analisados += 1
        if analise.get("preco"):
            preco_por_par[par] = analise["preco"]
        score = int(analise.get("score_tecnico") or 0)
        anterior = ultimos.get(par)
        ultimos[par] = score
        lado = "BUY" if score > 0 else ("SELL" if score < 0 else None)
        # Mudanca brusca de vaga: o score virou de sinal desde a ultima
        # varredura (o ciclo avalia entradas, nao viradas de tese).
        if par in vagas and lado is not None:
            if (isinstance(anterior, int) and anterior != 0
                    and (anterior > 0) != (score > 0)):
                mudancas.append({"par": par, "tipo": "virada_score",
                                 "score_anterior": anterior, "score": score,
                                 "lado": lado})
        # Plano armado de moeda DO LEQUE sem posicao (2a vaga livre)
        # tambem vira candidato: pular a vaga escondia a ENA na zona.
        # Plano armado NAO depende de score: correcao/repique tem score
        # misto ou ZERO por construcao (ENA na zona 15/12 score 0 era
        # pulado aqui pelo 'lado is None' antes do bloco do plano).
        # O bloco do plano abaixo roda mesmo com lado None; so o
        # candidato por score exige lado.
        # Candidato: fora do leque, |score| >= minimo, movimento real
        # em 24h, funding sem veto adverso.
        mov = mov_por_par.get(par) or {}
        variacao = abs(mov.get("variacao_24h_pct") or 0.0)
        funding = analise.get("funding_pct")
        adverso = False
        if funding is not None:
            if lado == "BUY" and funding > VARREDURA_FUNDING_VETO_PCT:
                adverso = True
            elif lado == "SELL" and funding < -VARREDURA_FUNDING_VETO_PCT:
                adverso = True
        # Candidato de plano armado: preco na zona + funding sem veto.
        # Score/variacao nao barram (repique p/ short / correcao p/ long
        # tem score misto); a Muse valida rejeicao/volume/R:R no ACEITAR.
        plano = plano_por_par.get(par)
        if plano is not None:
            preco_plano = analise.get("preco") or mov.get("preco")
            adv_plano = False
            if funding is not None:
                if plano["lado"] == "BUY" and funding > VARREDURA_FUNDING_VETO_PCT:
                    adv_plano = True
                elif plano["lado"] == "SELL" and funding < -VARREDURA_FUNDING_VETO_PCT:
                    adv_plano = True
            rr_plano = _rr_estrutural(plano["lado"], analise)[0]
            vol_plano = analise.get("vol_ratio")
            gate_plano = None
            if vol_plano is None or vol_plano < VARREDURA_VOL_RATIO_MIN:
                gate_plano = "volume"
            elif rr_plano is None or rr_plano < VARREDURA_RR_LIQ_MIN:
                gate_plano = "rr"
            # Plano NA zona sem volume/RR estrutural continua candidato
            # VISIVEL (sinal do plano: ARB repique/ENA score 0, testes
            # antigos), mas marcado nao-executavel com gate exato e
            # ordenado atras dos executaveis no corte de 6 -- nao
            # esconde candidato fresco (FHE vol 0,73x 15/12) e a
            # entrada segue barrada pelos gates vol>=0,85/RR>=1,8.
            if (preco_plano and plano["zona_min"] <= preco_plano <= plano["zona_max"]
                    and not adv_plano):
                candidatos.append({
                    "par": par, "lado": plano["lado"],
                    "score_tecnico": score,
                    "componentes": analise.get("componentes"),
                    "preco": preco_plano,
                    "variacao_24h_pct": mov.get("variacao_24h_pct"),
                    "volume_24h_usdt": mov.get("volume_24h_usdt"),
                    "funding_pct": funding, "funding_adverso": False,
                    "vol_ratio": analise.get("vol_ratio"),
                    "rsi_15m": analise.get("rsi_15m"),
                    "rr_liq": rr_plano,
                    "executavel": gate_plano is None,
                    "gate_faltante": gate_plano,
                    "origem": "plano_armado",
                    "plano": plano,
                    "motivo": ("plano armado: preco %.6g na zona %.6g-%.6g "
                               "%s; %s" % (preco_plano, plano["zona_min"],
                                           plano["zona_max"], plano["lado"],
                                           plano["motivo"])),
                })
                continue
            elif preco_plano:
                # Plano fora da zona NAO some: mira com distancia exata.
                dist=((plano["zona_min"]-preco_plano)/preco_plano*100
                      if preco_plano<plano["zona_min"] else
                      (preco_plano-plano["zona_max"])/preco_plano*100)
                mira.append({"par":par,"lado":plano["lado"],"origem":"plano_armado",
                             "preco":preco_plano,"zona_min":plano["zona_min"],
                             "zona_max":plano["zona_max"],
                             "distancia_zona_pct":round(abs(dist),2),
                             "gate_faltante":"funding" if adv_plano else "zona",
                             "catalisador":cat_por_par.get(par),
                             "motivo":plano["motivo"]})
        if par in vagas:
            continue
        if lado is None:
            gate_contagem["sem_lado"] = gate_contagem.get("sem_lado", 0) + 1
            continue
        vol_ratio = analise.get("vol_ratio")
        rsi = analise.get("rsi_15m")
        dist200 = analise.get("ema200_dist_pct")
        esticado = bool(
            (lado == "BUY" and ((rsi is not None and rsi > 70)
                                or (dist200 is not None and dist200 > 5.0)))
            or (lado == "SELL" and ((rsi is not None and rsi < 30)
                                    or (dist200 is not None and dist200 < -5.0))))
        rr_liq, stop_pct, tp_pct = _rr_estrutural(lado, analise)
        cat = cat_por_par.get(par)
        cat_forte = bool(cat and cat["forte"] and cat["lado"] in (None, lado))
        if (abs(score) >= 2 and not adverso and not esticado  # A+ criterio maior: score>=2 + catalisador/anomalia no plano_exec
                and vol_ratio is not None and vol_ratio >= VARREDURA_VOL_RATIO_MIN
                and rr_liq is not None and rr_liq >= 1.45):
            pool_caca.append({"par": par, "lado": lado, "preco": analise.get("preco"),
                "score_tecnico": score, "vol_ratio": vol_ratio,
                "funding_pct": funding, "stop_pct": stop_pct, "tp_pct": tp_pct,
                "variacao_24h_pct": mov.get("variacao_24h_pct"),
                "rsi_15m": rsi, "ema200_dist_pct": dist200,
                "catalisador": {"forte": True} if cat_forte else None})
        if (abs(score) >= VARREDURA_SCORE_MIN
                and (variacao >= VARREDURA_MOV_24H_MIN_PCT or cat_forte)
                and not adverso
                and vol_ratio is not None
                and vol_ratio >= VARREDURA_VOL_RATIO_MIN  # rollback 15/12: vol<0,85 veto, sem lane
                and not esticado
                and rr_liq is not None and rr_liq >= VARREDURA_RR_LIQ_MIN):
            candidatos.append({
                "par": par, "lado": lado, "score_tecnico": score,
                "componentes": analise.get("componentes"),
                "preco": analise.get("preco"),
                "variacao_24h_pct": mov.get("variacao_24h_pct"),
                "volume_24h_usdt": mov.get("volume_24h_usdt"),
                "vol_ratio": vol_ratio, "rsi_15m": rsi,
                "ema200_dist_pct": dist200,
                "rr_liq": rr_liq, "stop_pct": stop_pct, "tp_pct": tp_pct,
                "funding_pct": funding, "funding_adverso": False,
                "catalisador": cat,
                "plano_sugerido": {"par": par, "lado": lado,
                    "zona_min": round((analise.get("preco") or 0)*0.998, 8),
                    "zona_max": round((analise.get("preco") or 0)*1.002, 8),
                    "stop_pct": stop_pct, "tp_pct": tp_pct,
                    # margem_max_pct = nome que o executor exige
                    # (margem_pct legado descartava o plano inteiro);
                    # expira/vol_min p/ nao nascer vencido/sem gate.
                    "margem_max_pct": 25 if cat_forte else 20,
                    "margem_pct": 25 if cat_forte else 20,
                    "vol_min": VARREDURA_VOL_RATIO_MIN,
                    "catalisador": bool(cat_forte),
                    "expira_em": _ts_iso(agora_ts
                                         + PLANO_AUTO_VALIDADE_MIN * 60)},
                "motivo": ("score %+d, var24h %+.2f%%, vol %.2fx, "
                           "RRliq %.2fx stop %.2f%% tp %.2f%%" % (
                               score, mov.get("variacao_24h_pct") or 0.0,
                               vol_ratio, rr_liq, stop_pct, tp_pct)),
            })
        else:
            for nome, falhou in (
                    ("score", abs(score) < VARREDURA_SCORE_MIN),
                    ("mov24h", variacao < VARREDURA_MOV_24H_MIN_PCT),
                    ("funding", adverso),
                    ("volume", vol_ratio is None
                     or vol_ratio < VARREDURA_VOL_RATIO_MIN),
                    ("esticado", esticado),
                    ("rr", rr_liq is None or rr_liq < VARREDURA_RR_LIQ_MIN)):
                if falhou:
                    gate_contagem[nome] = gate_contagem.get(nome, 0) + 1
            _falhas=[n for n,f in (("score",abs(score)<VARREDURA_SCORE_MIN),
                ("mov24h",variacao<VARREDURA_MOV_24H_MIN_PCT and not cat_forte),
                ("funding",adverso),
                ("volume",vol_ratio is None or vol_ratio<VARREDURA_VOL_RATIO_MIN),
                ("esticado",esticado),
                ("rr",rr_liq is None or rr_liq<VARREDURA_RR_LIQ_MIN)) if f]
            if len(_falhas)==1:
                mira.append({"par":par,"lado":lado,"origem":"quase_la",
                             "score_tecnico":score,"preco":analise.get("preco"),
                             "vol_ratio":vol_ratio,"rr_liq":rr_liq,
                             "gate_faltante":_falhas[0],"catalisador":cat,
                             "motivo":"falta so %s" % _falhas[0]})
    # Mudanca brusca de mercado: top mover com |variacao 24h| grande.
    for m in universo[:VARREDURA_TOP_MOVERS]:
        if abs(m["variacao_24h_pct"]) >= VARREDURA_MOV_BRUSCO_24H_PCT:
            mudancas.append({"par": m["par"], "tipo": "movimento_brusco_24h",
                             "variacao_24h_pct": m["variacao_24h_pct"],
                             "volume_24h_usdt": m["volume_24h_usdt"]})
    # Executavel primeiro (vol>=0,85 e RR>=1,8); plano nao tem
    # prioridade absoluta nem corte em 2 vagas do leque.
    candidatos.sort(key=lambda c: (
        (c.get("vol_ratio") or 0) >= VARREDURA_VOL_RATIO_MIN
        and (c.get("rr_liq") or 0) >= VARREDURA_RR_LIQ_MIN,
        (c.get("rr_liq") or 0.0) * (c.get("vol_ratio") or 0.85)
        * max(1, abs(c["score_tecnico"]))), reverse=True)
    mira.sort(key=lambda m:(m.get("distancia_zona_pct") is None,
                            m.get("distancia_zona_pct") or 99,
                            not bool((m.get("catalisador") or {}).get("forte"))))
    # Cota por origem: mira de plano nao esconde quase_la de 1 gate.
    _mira_plano=[m for m in mira if m.get("origem")=="plano_armado"][:3]
    _mira_quase=[m for m in mira if m.get("origem")!="plano_armado"][:3]
    mira = (_mira_plano + _mira_quase)[:VARREDURA_MIRA_MAX]
    mira_perto = any((m.get("distancia_zona_pct") or 99) <= 1.0 for m in mira)
    # Auto-replanejo + auto-arme top vagas_livres (16/12): candidato
    # fresco vira plano sozinho; plano vencido/longe da zona replana.
    if vagas_livres is None:
        vagas_livres = (max(0, LEQUE_MAX_MOEDAS - len(abertos))
                        if abertos is not None else LEQUE_MAX_MOEDAS)
    # ROLLBACK 15/12 (Danilo 19/12 23:33): auto-arme/auto-replanejo
    # DESLIGADO. Plano so nasce manual/ponte validado; candidato do
    # vigia vira sugestao p/ veredito, nunca plano executavel sozinho.
    # Danilo 21/12 16:44: auto-plano das 2 vagas segue DESLIGADO
    # (playbook 15/12); SO a 3a vaga caca A+ arma aqui. Relogio 8h na
    # memoria do bot: sem plano grande armado, conta; armou, reseta.
    # AUTO-ACEITE INTERNO (Danilo 30/12 19:14): candidato qualificado
    # nao espera rodada da Muse/lote (AAVE ficou 10min sem veredito).
    # Argos gera ACEITAR (vaga objeto) + plano completo na varredura;
    # bot alimenta executor no mesmo ciclo e troca vaga morta.
    # Gates em zeus_auto_aceite; IGNORAR arquivado segue bloqueando.
    planos_finais_auto = [dict(pl) for pl in planos_limpos]
    acoes_auto = []
    try:
        try:
            from zeus_auto_aceite import auto_aceitar_candidatos as _auto
        except Exception:
            from agentes.zeus_auto_aceite import auto_aceitar_candidatos as _auto
        _acoes, _planos_auto = _auto(
            candidatos, agora_ts, vagas_livres,
            ja_tem_plano={pl["par"] for pl in planos_limpos},
            abertos=set(abertos or []))
        acoes_auto.extend(_acoes)
        planos_finais_auto.extend(_planos_auto)
    except Exception as _e:
        acoes_auto.append({"acao": "auto_aceite_erro", "par": None,
                           "motivo": str(_e)[:120]})
    try:
        from zeus_plano_exec import escolher_caca_a_mais as _caca
    except Exception:
        try:
            from agentes.zeus_plano_exec import escolher_caca_a_mais as _caca
        except Exception:
            _caca = None
    tem_grande = any(pl.get("balcao") == "grande" for pl in planos_limpos)
    if tem_grande or vagas_livres <= 0:
        mem.pop("caca_grande_desde_ts", None)
    elif _caca is not None:
        desde = mem.get("caca_grande_desde_ts")
        if not isinstance(desde, (int, float)):
            desde = agora_ts; mem["caca_grande_desde_ts"] = desde
        horas = max(0.0, (agora_ts - desde) / 3600.0)
        ja = {pl["par"] for pl in planos_limpos} | set(abertos or [])
        plano_caca, motivo_caca = _caca(
            [c for c in pool_caca if c["par"] not in ja],
            agora_ts=agora_ts, horas_sem_grande=horas)
        if plano_caca is not None:
            planos_finais_auto.append(plano_caca)
            mem.pop("caca_grande_desde_ts", None)
            acoes_auto.append({"acao": "caca_a_mais_armado",
                               "par": plano_caca["par"], "motivo": motivo_caca})
        else:
            acoes_auto.append({"acao": "caca_a_mais_sem_setup", "par": None,
                               "motivo": "%s (%.1fh sem grande)" % (motivo_caca, horas)})
    motivo_tipo = None
    if candidatos and origem != "grupo":
        motivo_tipo = "leque_vazio"
    elif candidatos:
        motivo_tipo = "candidato_forte"
    elif mudancas:
        motivo_tipo = "mudanca_brusca"
    elif any(a.get("acao") in ("auto_armado", "replanejado")
             for a in acoes_auto):
        motivo_tipo = "plano_auto_armado"
    elif mira_perto:
        motivo_tipo = "mira_perto_zona"
    return {"leque": {"vagas": list(vagas), "origem": origem},
            # escaneados = demo com ticker real no fapi; o resto do
            # universo demo (554 no set, nao 562) nao tem ticker
            # publico (testnet-only/contrato datado) e nao e escaneavel.
            "escaneados_n": len(universo),
            "universo_demo_n": len(DEMO_TRADING_USDT),
            "sem_ticker_n": max(0, len(DEMO_TRADING_USDT) - len(universo)),
            "analisados_n": analisados,
            "falhas": falhas,
            "top_movers": universo[:VARREDURA_TOP_MOVERS],
            "candidatos": candidatos[:VARREDURA_CANDIDATOS_MAX],
            "gate_contagem": gate_contagem, "mira": mira,
            "planos_finais_auto": planos_finais_auto,
            "acoes_auto": acoes_auto, "vagas_livres": vagas_livres,
            "catalisadores_n": len(cat_por_par),
            "mudancas": mudancas, "motivo_tipo": motivo_tipo,
            "importante": motivo_tipo is not None}


# ---------------------------------------------------------------------------
# Autoteste (molde de zeus_sentimento._autoteste; roda com
# `python agentes/zeus_vigia.py`). Sem rede e sem segredo.
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import unittest

    AGORA = datetime(2026, 12, 9, 12, 0, tzinfo=BRASILIA)
    AGORA_TS = int(AGORA.timestamp())

    def _closes_base(n):
        """Serie neutra (sem padrao): deriva suave +0,01/candle com
        oscilacao de +-0,05 (RSI ~55, sem cruzamento, sem swing) e os
        2 ultimos candles com corpo igual e verde (+0,02), para a vela
        tambem nao disparar. NOTA: serie constante daria RSI 100 no
        helper _rsi compartilhado (mp == 0 -> 100.0); por isso a
        oscilacao."""
        closes = [100.0 + 0.01 * i + (0.05 if i % 2 else -0.05) for i in range(n)]
        if n >= 3:
            closes[-2] = closes[-3] + 0.02
            closes[-1] = closes[-2] + 0.02
        return closes

    def _klines_de_closes(closes, vol=100.0, vol_ultimos=None):
        """Serie de klines brutos da Binance a partir dos closes: open
        = close anterior, pavio de 0,01% (menor que o corpo da serie
        neutra, para nao virar martelo/doji por artefato). Devolve N+1
        raws para que buscar_klines (que descarta o ultimo) retorne N."""
        raws = []
        prev = closes[0]
        for i, c in enumerate(closes):
            o = prev if i else c
            h = max(o, c) * 1.0001
            l = min(o, c) * 0.9999
            v = vol
            if vol_ultimos is not None and i >= len(closes) - len(vol_ultimos):
                v = vol_ultimos[i - (len(closes) - len(vol_ultimos))]
            raws.append([1700000000000 + i * 900000, "%.4f" % o, "%.4f" % h,
                         "%.4f" % l, "%.4f" % c, "%.2f" % v,
                         1700000000000 + (i + 1) * 900000, "0", 0, "0", "0", "0"])
            prev = c
        # +1 candle em formacao (descartado por buscar_klines)
        raws.append([1700000000000 + len(closes) * 900000, "%.4f" % closes[-1],
                     "%.4f" % (closes[-1] * 1.0005), "%.4f" % (closes[-1] * 0.9995),
                     "%.4f" % closes[-1], "%.2f" % vol,
                     1700000000000 + (len(closes) + 1) * 900000, "0", 0, "0", "0", "0"])
        return raws

    def _flat(n, preco=100.0, vol=100.0):
        return _klines_de_closes([preco] * n, vol=vol)

    class _B2Fake:
        """B2 em memoria, com falha injetavel de leitura/escrita."""

        def __init__(self, arquivos=None, falhar_leitura=False):
            self.arquivos = dict(arquivos or {})
            self.falhar_leitura = falhar_leitura
            self.puts = []

        def get(self, chave):
            if self.falhar_leitura:
                raise IOError("B2 fora do ar (mock)")
            return self.arquivos.get(chave)

        def existe(self, chave):
            return chave in self.arquivos

        def put(self, chave, dados):
            self.puts.append((chave, dados))
            self.arquivos[chave] = dados
            return True

    def _http_fabrica(series, funding=0.0001, spread_bps=1.0):
        """series: {(par, intervalo): raws}. funding em fracao
        (0.001 = 0,10%); spread em bps sobre preco 100."""
        chamadas = {"klines": [], "simbolos": []}

        def _http(url, params=None):
            params = params or {}
            if "klines" in url:
                chamadas["klines"].append((params.get("symbol"), params.get("interval")))
                chamadas["simbolos"].append(params.get("symbol"))
                return series.get((params.get("symbol"), params.get("interval")))
            if "premiumIndex" in url:
                return {"lastFundingRate": funding, "markPrice": "100.0"}
            if "bookTicker" in url:
                mid = 100.0
                d = spread_bps / 10000.0 * mid / 2.0
                return {"bidPrice": "%.4f" % (mid - d), "askPrice": "%.4f" % (mid + d)}
            return None

        _http.chamadas = chamadas
        return _http

    def _series_padrao(par="BTCUSDT", closes15=None, closes1h=None, closes4h=None):
        closes15 = closes15 if closes15 is not None else _closes_base(100)
        closes1h = closes1h if closes1h is not None else _closes_base(260)
        closes4h = closes4h if closes4h is not None else _closes_base(100)
        return {(par, "15m"): _klines_de_closes(closes15),
                (par, "1h"): _klines_de_closes(closes1h),
                (par, "4h"): _klines_de_closes(closes4h)}

    def _llm_ok(prompt):
        _llm_ok.chamadas.append(prompt)
        return "Resumo: padrão de alta com RSI elevado; atenção à resistência próxima."
    _llm_ok.chamadas = []

    def _b2_com_leque(segunda=None):
        # P1: formato novo (2 vagas do grupo, sem ancora fixa).
        vagas = [{"par": "BTCUSDT", "motivo": "teste", "decidido_ts": AGORA_TS}]
        if segunda:
            vagas.append({"par": segunda, "motivo": "teste", "decidido_ts": AGORA_TS})
        dados = {"leque": {"vagas": vagas, "historico": []}}
        return _B2Fake({ESTUDOS_CHAVE: json.dumps(dados, ensure_ascii=False).encode("utf-8")})

    CATALOGO_OK = _CLASSIFICAR_MONITOR is not None

    class TestVigia(unittest.TestCase):
        # -- catalogo do monitor (positivos e negativos) --
        def test_rsi_extremo_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            closes = [100.0 * (1.01 ** i) for i in range(100)]
            http = _http_fabrica(_series_padrao(closes15=closes))
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "rsi_extremo")
            self.assertGreaterEqual(a["rsi_15m"], 75)

        def test_rsi_extremo_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao())
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "rsi_extremo")

        def test_spike_volume_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            raws = _klines_de_closes(_closes_base(100), vol=100.0,
                                     vol_ultimos=[300.0, 300.0])
            series = _series_padrao()
            series[("BTCUSDT", "15m")] = raws
            http = _http_fabrica(series)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "spike_volume")
            self.assertGreaterEqual(a["vol_ratio"], 1.5)

        def test_spike_volume_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao())
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "spike_volume")

        def test_funding_extremo_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao(), funding=0.001)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "funding_extremo")

        def test_funding_extremo_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao(), funding=0.0001)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "funding_extremo")

        def test_spread_alargando_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao(), spread_bps=20.0)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "spread_alargando")

        def test_spread_alargando_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao(), spread_bps=1.0)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "spread_alargando")

        def test_cruzamento_ema15m_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            # Queda suave longa (EMA9 < EMA21) + salto final moderado.
            # Oscilacao previa para o RSI nao disparar antes do cruzamento.
            closes = [100.0 + (0.3 if i % 2 else -0.3) - 0.05 * i for i in range(99)] + [100.0]
            http = _http_fabrica(_series_padrao(closes15=closes))
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "cruzamento_ema9_21_15m")

        def test_cruzamento_ema15m_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao())
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "cruzamento_ema9_21_15m")

        def test_cruzamento_ema1h_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            # 15m parado (sem cruzamento) + 1h com cruzamento.
            closes1h = [100.0 + (0.3 if i % 2 else -0.3) - 0.05 * i for i in range(259)] + [100.0]
            http = _http_fabrica(_series_padrao(closes1h=closes1h))
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "cruzamento_ema9_21_1h")

        def test_swing_positivo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            base99 = _closes_base(99)
            closes = base99 + [base99[-1] + 0.6]
            http = _http_fabrica(_series_padrao(closes15=closes))
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["padrao"], "swing")
            self.assertEqual((a.get("swing") or {}).get("direcao"), "alta")

        def test_swing_negativo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            http = _http_fabrica(_series_padrao())
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertNotEqual(a["padrao"], "swing")

        # -- velas (padrao proprio do vigia) --
        def test_engulfing_alta_positivo(self):
            closes = [100.0 + (0.5 if i % 2 else -0.5) for i in range(98)]
            # Penultimo candle vermelho, ultimo verde engolfando.
            series = _series_padrao(closes15=closes + [99.0, 101.0])
            # Ajusta OHLC dos 2 ultimos: vermelho (100->99), verde (98.5->101).
            raw = series[("BTCUSDT", "15m")]
            raw[-3] = [raw[-3][0], "100.0000", "100.0500", "98.9500", "99.0000", "100.00",
                       raw[-3][6], "0", 0, "0", "0", "0"]
            raw[-2] = [raw[-2][0], "98.5000", "101.0500", "98.4500", "101.0000", "100.00",
                       raw[-2][6], "0", 0, "0", "0", "0"]
            http = _http_fabrica(series)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["vela"], "engulfing_alta")
            self.assertEqual(a["direcao"], "LONG")

        def test_engulfing_negativo(self):
            http = _http_fabrica(_series_padrao())
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertIsNone(a["vela"])

        def test_martelo_positivo(self):
            closes = [100.0 + (0.5 if i % 2 else -0.5) for i in range(99)] + [100.4]
            series = _series_padrao(closes15=closes)
            raw = series[("BTCUSDT", "15m")]
            # Ultimo: abre 100.0, fecha 100.4, minima 99.0 (pavio 1.0),
            # maxima 100.45 (pavio sup. 0.05).
            raw[-2] = [raw[-2][0], "100.0000", "100.4500", "99.0000", "100.4000", "100.00",
                       raw[-2][6], "0", 0, "0", "0", "0"]
            http = _http_fabrica(series)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["vela"], "martelo")

        def test_estrela_cadente_positivo(self):
            closes = [100.0 + (0.5 if i % 2 else -0.5) for i in range(99)] + [99.6]
            series = _series_padrao(closes15=closes)
            raw = series[("BTCUSDT", "15m")]
            raw[-2] = [raw[-2][0], "100.0000", "101.0000", "99.5500", "99.6000", "100.00",
                       raw[-2][6], "0", 0, "0", "0", "0"]
            http = _http_fabrica(series)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["vela"], "estrela_cadente")

        def test_doji_positivo(self):
            closes = [100.0 + (0.5 if i % 2 else -0.5) for i in range(99)] + [100.0]
            series = _series_padrao(closes15=closes)
            raw = series[("BTCUSDT", "15m")]
            raw[-2] = [raw[-2][0], "100.0000", "100.3000", "99.7000", "100.0200", "100.00",
                       raw[-2][6], "0", 0, "0", "0", "0"]
            http = _http_fabrica(series)
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["vela"], "doji")

        # -- leque, dedup, LLM, B2 --
        def test_varredura_sem_sinal_nao_chama_llm_nem_escreve(self):
            b2 = _b2_com_leque("SOLUSDT")
            series = _series_padrao("BTCUSDT")
            series.update(_series_padrao("SOLUSDT"))
            http = _http_fabrica(series)
            _llm_ok.chamadas.clear()
            resumo, erro = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro)
            self.assertEqual(resumo["novos_padroes"], 0)
            self.assertEqual(resumo["llm_chamadas"], 0)
            self.assertEqual(len(_llm_ok.chamadas), 0)
            self.assertEqual(b2.puts, [])  # o modulo nunca escreve direto

        def test_varredura_com_padrao_uma_chamada_llm(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            b2 = _b2_com_leque("SOLUSDT")
            closes = [100.0 * (1.01 ** i) for i in range(100)]
            series = _series_padrao("BTCUSDT", closes15=closes)
            series.update(_series_padrao("SOLUSDT", closes15=closes))
            http = _http_fabrica(series)
            _llm_ok.chamadas.clear()
            resumo, erro = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro)
            self.assertEqual(resumo["novos_padroes"], 2)
            self.assertEqual(resumo["llm_chamadas"], 1)
            self.assertEqual(len(_llm_ok.chamadas), 1)
            self.assertEqual(len(resumo["novos_registros"]), 2)
            self.assertEqual(resumo["novos_registros"][0]["padrao"], "rsi_extremo")
            self.assertEqual(b2.puts, [])

        def test_dedup_mesmo_padrao_nao_registra_de_novo(self):
            if not CATALOGO_OK:
                self.skipTest("zeus_monitor_ao_vivo indisponivel neste host")
            b2 = _b2_com_leque("SOLUSDT")
            closes = [100.0 * (1.01 ** i) for i in range(100)]
            series = _series_padrao("BTCUSDT", closes15=closes)
            series.update(_series_padrao("SOLUSDT"))
            http = _http_fabrica(series)
            resumo1, erro1 = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro1)
            self.assertEqual(resumo1["novos_padroes"], 1)
            # Simula o bot gravando o registro (o modulo nao grava).
            dados = json.loads(b2.get(ESTUDOS_CHAVE).decode("utf-8"))
            dados[CHAVE_VIGIA] = resumo1["novos_registros"]
            b2.arquivos[ESTUDOS_CHAVE] = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            resumo2, erro2 = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro2)
            self.assertEqual(resumo2["novos_padroes"], 0)
            self.assertEqual(resumo2["duplicados"], 1)

        def test_b2_ilegivel_aborta_sem_escrever(self):
            b2 = _B2Fake(falhar_leitura=True)
            http = _http_fabrica(_series_padrao())
            resumo, erro = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertTrue(erro)
            self.assertEqual(resumo["novos_registros"], [])
            self.assertEqual(b2.puts, [])

        def test_leque_rotacao_muda_pares_vigiados(self):
            b2 = _b2_com_leque("SOLUSDT")
            series = _series_padrao("BTCUSDT")
            series.update(_series_padrao("SOLUSDT"))
            series.update(_series_padrao("ETHUSDT"))
            http = _http_fabrica(series)
            resumo, erro = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro)
            self.assertEqual(resumo["pares"], ["BTCUSDT", "SOLUSDT"])
            self.assertNotIn("ETHUSDT", http.chamadas["simbolos"])
            # Rotacao: SOL -> ETH.
            dados = json.loads(b2.get(ESTUDOS_CHAVE).decode("utf-8"))
            dados["leque"]["vagas"] = [
                {"par": "BTCUSDT", "motivo": "teste", "decidido_ts": AGORA_TS},
                {"par": "ETHUSDT", "motivo": "rotacao", "decidido_ts": AGORA_TS}]
            b2.arquivos[ESTUDOS_CHAVE] = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            http.chamadas["simbolos"].clear()
            resumo2, erro2 = varredura_vigia(http, _llm_ok, b2.get, b2.existe, b2.put, AGORA_TS)
            self.assertFalse(erro2)
            self.assertEqual(resumo2["pares"], ["BTCUSDT", "ETHUSDT"])
            self.assertNotIn("SOLUSDT", http.chamadas["simbolos"])

        def test_leque_migracao_formato_antigo(self):
            # Formato antigo (ancora + segunda_vaga) migra em leitura (P1).
            dados = {"leque": {"ancora": "BTCUSDT",
                               "segunda_vaga": {"par": "SOLUSDT", "motivo": "x", "decidido_ts": 1}}}
            self.assertEqual(_leque_pares(dados), ["BTCUSDT", "SOLUSDT"])
            self.assertEqual(_leque_pares({}), list(LEQUE_LEGADO))
            self.assertEqual(
                _leque_pares({"leque": {"vagas": [{"par": "FETUSDT", "motivo": "x",
                                                   "decidido_ts": 1}]}}),
                ["FETUSDT"])

        def test_linha_prompt_vazia_sem_sinal_e_com_registro(self):
            self.assertEqual(linha_vigia_prompt("BTCUSDT", {}), "")
            self.assertEqual(linha_vigia_prompt("BTCUSDT", {"vigia_padroes": []}), "")
            reg = {"ts": _ts_iso(AGORA_TS), "ts_epoch": AGORA_TS, "simbolo": "BTCUSDT",
                   "padrao": "rsi_extremo", "vela": None, "direcao": "SHORT",
                   "timeframes": {"15m": {"tendencia": "alta"}, "1h": {"tendencia": "alta"},
                                  "4h": {"tendencia": "alta"}},
                   "score_tecnico": 3, "resumo": "padrão rsi extremo; RSI15m 82.0."}
            linha = linha_vigia_prompt("BTCUSDT", {"vigia_padroes": [reg]}, AGORA_TS)
            self.assertTrue(linha.startswith("📈 Vigia BTC:"))
            self.assertIn("SHORT", linha)
            # Par errado nao vaza para o prompt.
            self.assertEqual(linha_vigia_prompt("SOLUSDT", {"vigia_padroes": [reg]}, AGORA_TS), "")
            # Registro velho (> 6h) some do prompt.
            velho = dict(reg, ts_epoch=AGORA_TS - 7 * 3600)
            self.assertEqual(linha_vigia_prompt("BTCUSDT", {"vigia_padroes": [velho]}, AGORA_TS), "")

        def test_analisar_par_sem_dados_retorna_none(self):
            def _http_vazio(url, params=None):
                return None
            self.assertIsNone(analisar_par(_http_vazio, "BTCUSDT", AGORA_TS))

        def test_score_tecnico_componentes(self):
            closes = [100.0 + 0.02 * i + (0.15 if i % 2 else -0.15) for i in range(100)]
            http = _http_fabrica(_series_padrao(closes15=closes))
            a = analisar_par(http, "BTCUSDT", AGORA_TS)
            self.assertIsNotNone(a)
            self.assertEqual(a["componentes"]["ema15m"], 1)
            self.assertEqual(a["componentes"]["rsi"], 1)
            self.assertEqual(a["score_tecnico"], sum(a["componentes"].values()))

    suite = unittest.TestLoader().loadTestsFromTestCase(TestVigia)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())


