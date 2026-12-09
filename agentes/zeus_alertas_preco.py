"""Alertas de preco por voz (pt-BR): "me avisa quando o bitcoin passar
de 100 mil".

Modulo stdlib (sem dependencias do repo), espelho da secao de lembretes
de ``zeus_rotina_forte``: o bot (bot_telegram_loop.py) importa de forma
tolerante e injeta B2 / preco. Nada aqui toca em rede ou B2 diretamente
quando os adaptadores sao injetados — o autoteste usa mocks (B2 em
memoria, precos falsos).

Contrato B2 (b2_get / b2_existe / b2_put): igual ao dos lembretes.
Regra de seguranca: B2 ilegivel NUNCA vira "ausente".
carregar_alertas() distingue os dois casos com b2_existe: arquivo existe
mas nao leu / JSON corrompido -> erro=True (quem chama tenta de novo e
nao dispara nada nem sobrescreve a lista).

Preco: o bot injeta os precos (dict par -> float|None) em
disparados(alertas, precos); preco ausente, zero ou invalido nao dispara
nada — o alerta continua ativo e a checagem tenta de novo depois. A
fonte de preco e a mesma do trader (``_preco_atual`` no loop: Binance
/fapi/v1/ticker/price, sem assinatura, sem chave).

Um alerta dispara 1x: ao disparar, o status vira "disparado" (com
disparado_ts e preco_disparo) e nunca mais e avaliado. O detector
(``zeus_intencoes``) entrega o argumento canonico "PAR|direcao|valor"
(ex.: "BTCUSDT|acima|100000").
"""

import json
import random
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

ALERTAS_CHAVE = "memoria/alertas.json"

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo. O bot usa
# ZoneInfo("America/Sao_Paulo"); o resultado e o mesmo offset.
BRASILIA = timezone(timedelta(hours=-3))

# Moedas com alerta de preco: os pares do trader (watchlist). O detector
# so entrega estes pares; qualquer outro vira "sem_moeda".
MOEDAS = {
    "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
    "ethereum": "ETHUSDT", "eth": "ETHUSDT",
    "solana": "SOLUSDT", "sol": "SOLUSDT",
    "bnb": "BNBUSDT",
}

# par -> (nome para falar, simbolo para mostrar)
PARES = {
    "BTCUSDT": ("Bitcoin", "BTC"),
    "ETHUSDT": ("Ethereum", "ETH"),
    "SOLUSDT": ("Solana", "SOL"),
    "BNBUSDT": ("BNB", "BNB"),
}

DIRECOES = ("acima", "abaixo")


# ---------------------------------------------------------------------------
# Utilidades de tempo / texto / valor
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


def _normalizar_txt(texto):
    """Minusculas, sem acentos, espacos colapsados (so para comparacao)."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texto).strip()


def _fmt_usd(valor):
    """US$ em pt-BR: "US$ 100.000", "US$ 100,50", "US$ 2.987,10".
    Inteiro nao mostra decimais (melhor para falar); com centavos,
    mostra 2 casas."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return "US$ ?"
    if v == int(v):
        inteiro, dec = str(int(v)), ""
    else:
        txt = "%.2f" % v
        inteiro, dec = txt.split(".")
        dec = "," + dec
    neg = inteiro.startswith("-")
    if neg:
        inteiro = inteiro[1:]
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return "US$ %s%s%s" % ("-" if neg else "", ".".join(grupos), dec)


def rotulo_par(par):
    """Rotulo falavel do par: "Bitcoin (BTC)", "Ethereum (ETH)",
    "Solana (SOL)", "BNB"."""
    nome, simbolo = PARES.get(par or "", (None, None))
    if nome is None:
        return par or "(sem par)"
    if nome == simbolo:
        return nome
    return "%s (%s)" % (nome, simbolo)


def _direcao_txt(direcao, valor):
    """Texto da condicao: "passar de US$ 100.000" / "cair abaixo de
    US$ 3.000"."""
    if direcao == "abaixo":
        return "cair abaixo de %s" % _fmt_usd(valor)
    return "passar de %s" % _fmt_usd(valor)


def _parse_numero_ptbr(token):
    """Numero pt-BR em digitos: "100.000" -> 100000; "100,50" -> 100.5;
    "100.50" -> 100.5 (ponto decimal quando o ultimo grupo tem 1-2
    digitos). Devolve float ou None. Espelho do detector."""
    token = (token or "").strip().rstrip(".,")
    if not token or not re.fullmatch(r"[\d.,]+", token):
        return None
    if "," in token:
        inteiro, _, frac = token.rpartition(",")
        inteiro = inteiro.replace(".", "")
        try:
            return float("%s.%s" % (inteiro or "0", frac))
        except ValueError:
            return None
    if "." in token:
        partes = token.split(".")
        if len(partes) > 1 and len(partes[-1]) == 3:
            try:
                return float(token.replace(".", ""))
            except ValueError:
                return None
        try:
            return float(token)
        except ValueError:
            return None
    try:
        return float(token)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 1. Alertas de preco por comando natural (pt-BR)
# ---------------------------------------------------------------------------

def novo_alerta_id(agora_dt):
    agora_dt = _para_dt(agora_dt)
    return "ALERTA-%s-%04d" % (agora_dt.strftime("%Y%m%d-%H%M%S"),
                               random.randint(0, 9999))


def carregar_alertas(b2_get, b2_existe):
    """(lista, erro). erro=True = B2 ilegivel (existe mas nao leu, ou JSON
    corrompido): quem chama NAO sobrescreve e tenta de novo depois."""
    try:
        bruto = b2_get(ALERTAS_CHAVE)
        falhou = False
    except Exception:
        return [], True
    if bruto is None:
        try:
            existe = bool(b2_existe(ALERTAS_CHAVE))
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
    if isinstance(dados, dict) and isinstance(dados.get("alertas"), list):
        lista = [d for d in dados["alertas"] if isinstance(d, dict)]
    elif isinstance(dados, list):
        lista = [d for d in dados if isinstance(d, dict)]
    else:
        return [], True
    return lista, False


def salvar_alertas(b2_put, alertas):
    """True so quando o B2 confirmou a escrita."""
    try:
        dados = json.dumps({"alertas": list(alertas or [])},
                           ensure_ascii=False).encode("utf-8")
        return bool(b2_put(ALERTAS_CHAVE, dados))
    except Exception:
        return False


def _parse_argumento(argumento):
    """"PAR|direcao|valor" -> (par, direcao, valor float|None). O valor
    pode vir vazio (detector nao conseguiu extrair: "sem_valor")."""
    partes = (argumento or "").split("|")
    par = (partes[0].strip().upper() if len(partes) > 0 else "")
    direcao = (partes[1].strip().lower() if len(partes) > 1 else "")
    valor_txt = (partes[2].strip() if len(partes) > 2 else "")
    valor = None
    if valor_txt:
        try:
            valor = float(valor_txt)
        except ValueError:
            valor = None
        if valor is not None and valor <= 0:
            valor = None
    return par, direcao, valor


def criar_alerta(b2_get, b2_existe, b2_put, argumento, agora=None):
    """(status, mensagem, alerta|None). status: ok | sem_moeda |
    sem_direcao | sem_valor | duplicado | erro. Nunca promete sem
    escrita confirmada. Mesmo par + direcao + valor ativo nao duplica:
    devolve "duplicado" com o alerta que ja existe."""
    agora_dt = _para_dt(agora)
    if not (argumento or "").strip():
        return ("sem_moeda", "Para criar um alerta de preço, diz por "
                "exemplo: \"me avisa quando o bitcoin passar de 100 mil\".",
                None)
    par, direcao, valor = _parse_argumento(argumento)
    if par not in PARES:
        return ("sem_moeda", "Não acompanho alertas de preço para essa "
                "moeda — hoje são Bitcoin, Ethereum, Solana e BNB. Ex.: "
                "\"me avisa quando o bitcoin passar de 100 mil\".", None)
    if direcao not in DIRECOES:
        return ("sem_direcao", "Não entendi a direção do alerta — "
                "\"passar de X\" ou \"cair abaixo de X\". Ex.: \"me avisa "
                "quando o bitcoin passar de 100 mil\".", None)
    if valor is None:
        if direcao == "abaixo":
            pergunta = "Cair abaixo de quanto?"
        else:
            pergunta = "Passar de quanto?"
        return ("sem_valor", "%s Ex.: \"me avisa quando o %s %s 100 mil\"."
                % (pergunta, PARES[par][0].lower(),
                   "cair abaixo de" if direcao == "abaixo"
                   else "passar de"), None)
    alertas, erro = carregar_alertas(b2_get, b2_existe)
    if erro:
        return ("erro", "Não consegui ler seus alertas no B2 agora — "
                "não anotei nada para não perder o que já existe. "
                "Tenta de novo em um minuto.", None)
    for alerta in alertas:
        if (isinstance(alerta, dict) and alerta.get("status") == "ativo"
                and alerta.get("par") == par
                and alerta.get("direcao") == direcao
                and isinstance(alerta.get("valor"), (int, float))
                and float(alerta["valor"]) == float(valor)):
            return ("duplicado", "Você já tem esse alerta ativo: %s — %s. "
                    "Para mudar o valor, cancela ele primeiro: \"cancela "
                    "o alerta do %s\"."
                    % (rotulo_par(par), _direcao_txt(direcao, valor),
                       PARES[par][0].lower()), None)
    novo = {"id": novo_alerta_id(agora_dt), "par": par,
            "moeda": PARES[par][0], "direcao": direcao, "valor": valor,
            "criado_ts": int(agora_dt.timestamp()), "status": "ativo",
            "disparado_ts": None, "preco_disparo": None}
    alertas.append(novo)
    if not salvar_alertas(b2_put, alertas):
        return ("erro", "Não consegui salvar o alerta no B2 agora. "
                "Tenta de novo em um minuto.", None)
    msg = ("✅ Alerta criado: te aviso quando o %s %s."
           % (PARES[par][0], _direcao_txt(direcao, valor)))
    return ("ok", msg, novo)


def listar_alertas_texto(alertas, agora=None):
    """Texto com os alertas ativos, ordenados por moeda / direcao /
    valor."""
    ativos = sorted((a for a in (alertas or [])
                     if isinstance(a, dict) and a.get("status") == "ativo"),
                    key=lambda a: (a.get("par") or "",
                                   a.get("direcao") or "",
                                   a.get("valor") or 0))
    if not ativos:
        return ("🔔 Você não tem alertas de preço ativos.\n\n"
                "Para criar: \"me avisa quando o bitcoin passar de "
                "100 mil\".")
    linhas = ["🔔 Seus alertas de preço ativos (%d):" % len(ativos)]
    for alerta in ativos:
        linhas.append("• %s — %s" % (
            rotulo_par(alerta.get("par")),
            _direcao_txt(alerta.get("direcao"),
                         alerta.get("valor") or 0)))
    linhas.append("")
    linhas.append("Para cancelar: \"cancela o alerta do bitcoin\" ou "
                 "\"cancela todos os alertas\".")
    return "\n".join(linhas)


def _alvo_para_par_e_valor(alvo):
    """(par|None, valor|None) a partir do alvo do cancelamento
    ("bitcoin", "btc", "o bitcoin de 100 mil"). O valor, quando vem em
    digitos, afunila o cancelamento; por extenso o detector ja resolve
    na criacao — aqui o desempate e pela lista (ambiguo)."""
    alvo_n = _normalizar_txt(alvo or "")
    par = None
    for nome, par_cand in MOEDAS.items():
        if re.search(r"\b%s\b" % re.escape(nome), alvo_n):
            par = par_cand
            break
    valor = None
    m = re.search(r"(\d[\d.,]*)\s*(milhao|milhoes|bilhao|bilhoes|mil|k)?\b",
                  alvo_n)
    if m:
        valor = _parse_numero_ptbr(m.group(1))
        if valor is not None:
            mult = m.group(2)
            if mult in ("mil", "k"):
                valor *= 1000
            elif mult in ("milhao", "milhoes"):
                valor *= 1000000
            elif mult in ("bilhao", "bilhoes"):
                valor *= 1000000000
    return par, valor


def cancelar_alerta(b2_get, b2_existe, b2_put, alvo, agora=None):
    """(status, mensagem). status: ok | nao_encontrado | ambiguo | erro.
    "todos" cancela todos os ativos. Com moeda, casa pelo par (e pelo
    valor, quando o alvo traz um numero). Sem alvo claro, pede qual."""
    agora_dt = _para_dt(agora)
    alvo_n = _normalizar_txt(alvo or "")
    if not alvo_n:
        return ("nao_encontrado", "Qual alerta devo cancelar? Ex.: "
                "\"cancela o alerta do bitcoin\" ou \"cancela todos os "
                "alertas\".")
    alertas, erro = carregar_alertas(b2_get, b2_existe)
    if erro:
        return ("erro", "Não consegui ler seus alertas no B2 agora. "
                "Tenta de novo em um minuto.")
    ativos = [a for a in alertas
              if isinstance(a, dict) and a.get("status") == "ativo"]
    if alvo_n == "todos" or alvo_n.startswith("todos os"):
        if not ativos:
            return ("nao_encontrado",
                    listar_alertas_texto(ativos, agora_dt))
        for alerta in alertas:
            if isinstance(alerta, dict) and alerta.get("status") == "ativo":
                alerta["status"] = "cancelado"
        if not salvar_alertas(b2_put, alertas):
            return ("erro", "Não consegui salvar o cancelamento no B2 "
                    "agora. Tenta de novo em um minuto.")
        return ("ok", "✅ Cancelei todos os alertas de preço (%d)."
                % len(ativos))
    par, valor = _alvo_para_par_e_valor(alvo)
    candidatos = []
    for alerta in ativos:
        if par and alerta.get("par") != par:
            continue
        if not par and valor is None:
            # alvo sem moeda nem valor: casa por trecho do rotulo
            if alvo_n not in _normalizar_txt(
                    rotulo_par(alerta.get("par"))):
                continue
        if valor is not None and isinstance(
                alerta.get("valor"), (int, float)):
            if float(alerta["valor"]) != float(valor):
                continue
        candidatos.append(alerta)
    if not candidatos:
        return ("nao_encontrado", "Não achei nenhum alerta de preço ativo "
                "com \"%s\".\n%s" % (alvo, listar_alertas_texto(
                    ativos, agora_dt)))
    if len(candidatos) > 1:
        linhas = ["Achei mais de um alerta com \"%s\":" % alvo]
        for alerta in candidatos:
            linhas.append("• %s — %s" % (
                rotulo_par(alerta.get("par")),
                _direcao_txt(alerta.get("direcao"),
                             alerta.get("valor") or 0)))
        linhas.append("Diz qual: \"cancela o alerta do bitcoin de "
                     "100 mil\".")
        return ("ambiguo", "\n".join(linhas))
    alvo_alerta = candidatos[0]
    for alerta in alertas:
        if alerta.get("id") == alvo_alerta.get("id"):
            alerta["status"] = "cancelado"
    if not salvar_alertas(b2_put, alertas):
        return ("erro", "Não consegui salvar o cancelamento no B2 agora. "
                "Tenta de novo em um minuto.")
    return ("ok", "✅ Cancelei o alerta: %s — %s."
            % (rotulo_par(alvo_alerta.get("par")),
               _direcao_txt(alvo_alerta.get("direcao"),
                            alvo_alerta.get("valor") or 0)))


def disparados(alertas, precos, agora=None):
    """[(alerta, preco_atual)] ativos cuja condicao ja foi atingida:
    acima -> preco >= valor; abaixo -> preco <= valor. Preco ausente,
    zero ou invalido nao dispara. Ordem de criacao."""
    devidos = []
    for alerta in (alertas or []):
        if not isinstance(alerta, dict) or alerta.get("status") != "ativo":
            continue
        par = alerta.get("par")
        valor = alerta.get("valor")
        if not isinstance(valor, (int, float)):
            continue
        preco = (precos or {}).get(par)
        if not isinstance(preco, (int, float)) or preco <= 0:
            continue
        if alerta.get("direcao") == "acima" and preco >= valor:
            devidos.append((alerta, float(preco)))
        elif alerta.get("direcao") == "abaixo" and preco <= valor:
            devidos.append((alerta, float(preco)))
    return sorted(devidos, key=lambda t: t[0].get("criado_ts") or 0)


def marcar_disparados(alertas, ids, precos, agora=None):
    """Nova lista com os ids marcados como disparados (status, ts e o
    preco que disparou). Um alerta disparado nunca volta a disparar."""
    agora_ts = _para_ts(agora)
    ids = set(ids or [])
    nova = []
    for alerta in (alertas or []):
        copia = dict(alerta) if isinstance(alerta, dict) else alerta
        if isinstance(copia, dict) and copia.get("id") in ids:
            copia["status"] = "disparado"
            copia["disparado_ts"] = agora_ts
            preco = (precos or {}).get(copia.get("par"))
            if isinstance(preco, (int, float)) and preco > 0:
                copia["preco_disparo"] = float(preco)
        nova.append(copia)
    return nova


def formatar_disparo(alerta):
    """Texto do aviso (texto + voz): moeda, condicao e preco atual."""
    alerta = alerta or {}
    par = alerta.get("par")
    direcao = alerta.get("direcao")
    valor = alerta.get("valor") or 0
    if direcao == "abaixo":
        condicao = "caiu abaixo de %s" % _fmt_usd(valor)
    else:
        condicao = "passou de %s" % _fmt_usd(valor)
    texto = ("🚨 Alerta de preço: o %s %s"
             % (PARES.get(par, (par or "?", "?"))[0], condicao))
    preco = alerta.get("preco_disparo")
    if isinstance(preco, (int, float)) and preco > 0:
        texto += " — agora está %s." % _fmt_usd(preco)
    else:
        texto += "."
    return texto


# ---------------------------------------------------------------------------
# 2. Alertas de preço -> analista do trader (agência AL1–AL6, v1)
# ---------------------------------------------------------------------------
# Desenho: ALERTAS_ANALISTA.md (base main 36e230fe, PR #79).
# O cruzamento confirmado vira gatilho de reavaliação do analista: o bot
# re-pontua a moeda afetada no próximo ciclo e a cadeia normal decide.
# O cruzamento NUNCA abre/fecha posição, nunca burla cadeia/veto, nunca
# muda limiar fora de [1, 4], nunca muda tamanho/stop/alavancagem/loss cap,
# nunca pula o LLM e nunca fura o teto de 8 trades/dia (limites N1–N10).
#
# DEPENDÊNCIA LD1: sem o limiar dinâmico (a função `limiar_dinamico` ainda
# NÃO existe no repo), o limiar fica o fixo SCORE_MIN (±2) com motivo
# "limiar_fixo" — ver `limiar_vigente()`. A tabela de efeitos do cruzamento
# sobre o limiar (ALERTAS_ANALISTA.md §3.3) só vale com a LD1 aplicada.
#
# Máquina de estados (tudo puro; o bot injeta preços/EMA200/abertura 24h e
# os adaptadores B2 — o mesmo contrato de `carregar_alertas`):
#   tick 1x/min -> níveis armados (persistidos no estado; a escada L-R
#   anda com o preço e só re-arma no cruzamento confirmado) -> preço além
#   do nível -> CANDIDATO (aguarda confirmação) -> tick seguinte com o
#   preço ainda além -> CONFIRMADO (registra no B2 + gatilho em memória)
#   -> se o preço voltou, o candidato vira RUÍDO (registrado, sem gatilho).
#   Níveis móveis (EMA200, banda ±0,50%, bandas ±2%/±5%) são detectados
#   por virada de lado (preço × referência) entre ticks.
# Sem preço, sem EMA200 ou sem abertura 24h, o nível simplesmente não
# arma naquele tick — nada dispara, nada se perde (tenta de novo depois).
# ---------------------------------------------------------------------------

ESTUDOS_CHAVE = "memoria/estudos_mercado.json"

# Passos dos números redondos (L-R) por par — ALERTAS_ANALISTA.md §2.1.
PASSOS_REDONDOS = {"BTCUSDT": 5000.0, "ETHUSDT": 250.0,
                   "SOLUSDT": 10.0, "BNBUSDT": 25.0}

HISTERESE_PCT = 0.003        # 0,30% — re-arme exige voltar 0,30% p/ o outro lado
COOLDOWN_NIVEL_SEG = 900     # 15 min entre dois eventos do mesmo nível
COOLDOWN_MOEDA_SEG = 300     # 5 min entre dois gatilhos de re-pontuação da moeda
EXPIRACAO_EVENTO_SEG = 300   # 5 min: evento confirmado sem reavaliação expira
CRUZAMENTOS_RETENCAO_DIAS = 180  # retenção de cruzamentos[] no B2 (em linha com a de decisoes_grupo/limiares[]; nunca implementado para cruzamentos[])
CRUZAMENTOS_RETENCAO_SEG = CRUZAMENTOS_RETENCAO_DIAS * 86400
EMA200_BANDA_PCT = 0.005     # ±0,50% da EMA200 (corte R1f/R4 do limiar dinâmico)
SWING_MIN_PCT = 0.003        # S1: movimento >= 0,30% em <= 15 min
SWING_JANELA_SEG = 900       # 15 min
BANDAS_VARIACAO = (0.02, 0.05)  # ±2% / ±5% vs abertura das últimas 24h
MAX_PENDENTES = 20           # teto da fila em memória (estado["cruzamentos_pendentes"])
MAX_CANDIDATOS = 20          # teto de candidatos aguardando confirmação
CONFIRMACAO_MAX_SEG = 150    # o 2º tick tem que chegar em até 150 s

ORIGENS_CRUZAMENTO = ("usuario", "redondo", "ema200", "swing",
                      "variacao", "usuario+redondo")


def _fmt_nivel_valor(valor):
    """Valor do nível p/ id/chave: inteiro sem decimal, resto sem zeros."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    if v == int(v):
        return str(int(v))
    return ("%g" % v)


def _chave_nivel(par, origem, valor, direcao):
    return "%s|%s|%s|%s" % (par, origem, _fmt_nivel_valor(valor), direcao)


def _ts_iso(agora_ts):
    return _para_dt(agora_ts).isoformat(timespec="seconds")


def _ts_epoch(ts_iso):
    """ISO com offset -> epoch. None quando não dá para interpretar."""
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


def novo_cruzamento_id(par, direcao, nivel, agora=None):
    """CRUZ-<PAR>-<direcao>-<nivel>-<AAAAMMDD-HHMMSS> (único; chave de mescla)."""
    agora_dt = _para_dt(agora)
    return "CRUZ-%s-%s-%s-%s" % (par, direcao, _fmt_nivel_valor(nivel),
                                 agora_dt.strftime("%Y%m%d-%H%M%S"))


def novo_evento_cruzamento(par, direcao, nivel, origem, preco_cruzamento,
                           preco_confirmacao=None, confirmado=True,
                           alerta_id=None, notificado_danilo=False, agora=None):
    """Registro do §5.2 do desenho (mais `_ts_epoch`, interno: a gravação
    no B2 remove as chaves `_...`). Sem LD1, limiar 2/2, motivo
    "limiar_fixo" — o consumidor preenche os valores reais ao consumir."""
    agora_dt = _para_dt(agora)
    return {
        "id": novo_cruzamento_id(par, direcao, nivel, agora_dt),
        "ts": agora_dt.isoformat(timespec="seconds"),
        "origem": origem,
        "alerta_id": alerta_id,
        "simbolo": par,
        "direcao": direcao,
        "nivel": float(nivel),
        "preco_cruzamento": float(preco_cruzamento),
        "preco_confirmacao": (float(preco_confirmacao)
                              if isinstance(preco_confirmacao, (int, float))
                              else None),
        "confirmado": bool(confirmado),
        "score_antes": None,
        "score_depois": None,
        "limiar_antes": 2,
        "limiar_depois": 2,
        "limiar_motivo": "limiar_fixo",
        "posicao_aberta": None,
        "pnl_no_cruzamento": None,
        "acao": "nenhuma",
        "decisao": None,
        "trade_id": None,
        "acao_posicao": None,
        "notificado_danilo": bool(notificado_danilo),
        "risco_checado": False,
        "_ts_epoch": int(agora_dt.timestamp()),
    }


def _sem_chaves_privadas(evento):
    """Cópia do evento sem as chaves internas `_...` (não vão para o B2)."""
    if not isinstance(evento, dict):
        return evento
    return {k: v for k, v in evento.items()
            if not (isinstance(k, str) and k.startswith("_"))}


def _nivel_para_direcao(preco, valor):
    """Direção em que o preço cruzaria o nível: acima (preço abaixo dele)
    ou abaixo (preço acima dele). None quando o preço está em cima."""
    if preco < valor:
        return "acima"
    if preco > valor:
        return "abaixo"
    return None


def niveis_armados(par, preco, ema200=None, open24h=None):
    """Níveis do analista armados com o preço corrente (§2.1–§2.3).
    É a armação INICIAL (boot) da escada L-R e a referência corrente dos
    níveis móveis. Devolve [{par, direcao, valor, origem, origem_chave,
    banda}]. Sem EMA200, a família L-E não arma; sem abertura 24h, a L-V
    não arma."""
    niveis = []
    if not isinstance(preco, (int, float)) or preco <= 0:
        return niveis
    passo = PASSOS_REDONDOS.get(par)
    if passo:
        import math
        n = math.floor(preco / passo)
        abaixo = n * passo
        if abs(preco - abaixo) < 1e-9:  # preço exatamente no redondo
            acima, abaixo = abaixo + passo, abaixo - passo
        else:
            acima = (n + 1) * passo
        niveis.append({"par": par, "direcao": "acima", "valor": float(acima),
                       "origem": "redondo", "origem_chave": "redondo",
                       "banda": None})
        niveis.append({"par": par, "direcao": "abaixo", "valor": float(abaixo),
                       "origem": "redondo", "origem_chave": "redondo",
                       "banda": None})
    if isinstance(ema200, (int, float)) and ema200 > 0:
        direcao = _nivel_para_direcao(preco, ema200)
        if direcao:
            niveis.append({"par": par, "direcao": direcao,
                           "valor": float(ema200), "origem": "ema200",
                           "origem_chave": "ema200", "banda": None})
        banda = (ema200 * (1.0 + EMA200_BANDA_PCT) if preco >= ema200
                 else ema200 * (1.0 - EMA200_BANDA_PCT))
        direcao_b = _nivel_para_direcao(preco, banda)
        if direcao_b:
            niveis.append({"par": par, "direcao": direcao_b,
                           "valor": float(banda), "origem": "ema200",
                           "origem_chave": "ema200_banda", "banda": None})
    if isinstance(open24h, (int, float)) and open24h > 0:
        for pct in BANDAS_VARIACAO:
            for sinal in (1, -1):
                valor = open24h * (1.0 + sinal * pct)
                direcao = _nivel_para_direcao(preco, valor)
                if not direcao:
                    continue
                rotulo = "%s%d%%" % ("+" if sinal > 0 else "-", int(pct * 100))
                niveis.append({"par": par, "direcao": direcao,
                               "valor": float(valor), "origem": "variacao",
                               "origem_chave": "variacao" + rotulo,
                               "banda": rotulo})
    return niveis


def _valores_moveis(par, preco, ema200=None, open24h=None):
    """{origem_chave: (valor, lado)} dos níveis móveis no tick corrente.
    lado: +1 preço acima do nível, -1 abaixo. O cruzamento é a VIRADA de
    lado entre ticks (a referência — EMA200, abertura 24h — se move)."""
    valores = {}
    if not isinstance(preco, (int, float)) or preco <= 0:
        return valores
    if isinstance(ema200, (int, float)) and ema200 > 0:
        valores["ema200"] = (float(ema200), 1 if preco > ema200 else -1)
        # Banda ±0,50%: DOIS niveis fixos (acima e abaixo da EMA200), nao
        # um nivel que troca de lado quando o preco cruza a EMA200. Antes,
        # a banda era ema200*1,005 com preco acima e ema200*0,995 com preco
        # abaixo: ao cruzar a EMA200 o lado da banda virava junto e nascia
        # um evento-fantasma ("ema200_banda", direcao oposta a do
        # cruzamento real) em TODO cruzamento de EMA200.
        banda_acima = float(ema200 * (1.0 + EMA200_BANDA_PCT))
        banda_abaixo = float(ema200 * (1.0 - EMA200_BANDA_PCT))
        valores["ema200_banda_acima"] = (
            banda_acima, 1 if preco > banda_acima else -1)
        valores["ema200_banda_abaixo"] = (
            banda_abaixo, 1 if preco > banda_abaixo else -1)
    if isinstance(open24h, (int, float)) and open24h > 0:
        for pct in BANDAS_VARIACAO:
            for sinal in (1, -1):
                valor = open24h * (1.0 + sinal * pct)
                rotulo = "%s%d%%" % ("+" if sinal > 0 else "-",
                                     int(pct * 100))
                valores["variacao" + rotulo] = (
                    float(valor), 1 if preco > valor else -1)
    return valores


def _garantir_cruz_estado(cruz_estado):
    """Sub-dicionário de estado do cruzamento (vive no estado do
    assistente): escada L-R, lados dos níveis móveis, cooldowns,
    histerese, bandas/dia, histórico de preços e candidatos."""
    if not isinstance(cruz_estado, dict):
        cruz_estado = {}
    for chave, padrao in (("niveis", {}), ("lados", {}),
                          ("ultimo_evento_nivel", {}),
                          ("ultimo_evento_movel", {}),
                          ("bloqueios", {}), ("bandas_dia", {}),
                          ("ultimo_swing", {}), ("precos_hist", {}),
                          ("candidatos", [])):
        if not isinstance(cruz_estado.get(chave), (dict, list)):
            cruz_estado[chave] = padrao
    return cruz_estado


def _bloqueio_impede(cruz_estado, par, origem_chave, direcao, preco,
                     valor=None, agora_ts=None):
    """Histerese (§2.3): o nível disparado só re-arma depois que o preço
    voltar >= 0,30% para o outro lado. Devolve True quando o nível ainda
    está bloqueado (e limpa o bloqueio quando o preço já voltou, quando o
    bloqueio expirou — 24h — ou quando a escada andou para outro valor)."""
    chave = "%s|%s|%s" % (par, origem_chave, direcao)
    bloqueios = cruz_estado.get("bloqueios") or {}
    bloqueio = bloqueios.get(chave)
    if not isinstance(bloqueio, dict):
        return False
    if agora_ts is not None and isinstance(bloqueio.get("ts"), (int, float)):
        if int(agora_ts) - int(bloqueio["ts"]) > 86400:
            del bloqueios[chave]
            return False
    if valor is not None and isinstance(bloqueio.get("valor"), (int, float)):
        ref = float(bloqueio["valor"])
        if ref > 0 and abs(float(valor) - ref) / ref > 0.001:
            del bloqueios[chave]  # a escada andou: o bloqueio era p/ outro valor
            return False
    limite = bloqueio.get("limite")
    if not isinstance(limite, (int, float)):
        return False
    if direcao == "acima" and preco >= limite:
        del bloqueios[chave]
        return False
    if direcao == "abaixo" and preco <= limite:
        del bloqueios[chave]
        return False
    return True


def _registrar_bloqueio(cruz_estado, par, origem_chave, direcao, valor,
                        agora_ts=None):
    """Ao CONFIRMAR um cruzamento, bloqueia o re-arme do nível oposto até
    o preço voltar 0,30% para o outro lado do nível."""
    oposta = "abaixo" if direcao == "acima" else "acima"
    limite = (valor * (1.0 - HISTERESE_PCT) if oposta == "abaixo"
              else valor * (1.0 + HISTERESE_PCT))
    chave = "%s|%s|%s" % (par, origem_chave, oposta)
    cruz_estado.setdefault("bloqueios", {})[chave] = {
        "limite": float(limite), "valor": float(valor),
        "ts": int(agora_ts) if agora_ts is not None else 0}


def _alem_do_nivel(preco, direcao, valor):
    if direcao == "acima":
        return preco >= valor
    return preco <= valor


def _armar_escada_redondo(cruz_estado, par, preco):
    """(Re)arma a escada L-R do par com o preço corrente: o redondo mais
    próximo acima e o mais próximo abaixo. Só a escada L-R é persistida
    assim; os níveis móveis são detectados por virada de lado."""
    armados = [n for n in niveis_armados(par, preco)
               if n["origem"] == "redondo"]
    niveis_par = cruz_estado.setdefault("niveis", {}).setdefault(par, {})
    for nivel in armados:
        niveis_par["redondo_" + nivel["direcao"]] = float(nivel["valor"])


def tick_cruzamentos(cruz_estado, precos, ema200_por_par, open24h_por_par,
                     alertas_usuario_devidos, agora=None):
    """Um tick de 1 min do analista (§3.1 passos 1–4).
    (confirmados, ruidos, cruz_estado): eventos confirmados neste tick
    (registrar no B2 + gatilho em memória) e ruídos filtrados (registrar
    no B2 com confirmado=false, sem gatilho). `precos`: {par: float|None};
    `alertas_usuario_devidos`: [(alerta, preco)] que a #79 disparou
    neste tick (dedup usuário×analista -> origem "usuario+redondo")."""
    agora_ts = _para_ts(agora)
    agora_dt = _para_dt(agora_ts)
    hoje = agora_dt.strftime("%Y-%m-%d")
    cruz_estado = _garantir_cruz_estado(cruz_estado)
    precos = precos or {}
    ema200_por_par = ema200_por_par or {}
    open24h_por_par = open24h_por_par or {}
    confirmados, ruidos = [], []

    # 1. Histórico de preços (1 amostra/min por par) — base do swing S1.
    hist = cruz_estado["precos_hist"]
    for par, preco in precos.items():
        if not isinstance(preco, (int, float)) or preco <= 0:
            continue
        amostras = [a for a in (hist.get(par) or [])
                    if isinstance(a, (list, tuple)) and len(a) == 2]
        amostras.append([agora_ts, float(preco)])
        corte = agora_ts - SWING_JANELA_SEG - 120
        hist[par] = [a for a in amostras if a[0] >= corte][-20:]

    # 2. Confirmação dos candidatos do tick anterior (2º tick, §3.2).
    candidatos_restantes = []
    for cand in (cruz_estado.get("candidatos") or []):
        if not isinstance(cand, dict):
            continue
        par = cand.get("par")
        preco = precos.get(par)
        idade = agora_ts - int(cand.get("detectado_ts") or agora_ts)
        if not isinstance(preco, (int, float)) or preco <= 0:
            if idade <= CONFIRMACAO_MAX_SEG:
                candidatos_restantes.append(cand)  # sem preço: espera o próximo tick
            else:
                ruidos.append(novo_evento_cruzamento(
                    par, cand.get("direcao"), cand.get("valor"),
                    cand.get("origem"), cand.get("preco_cruzamento"),
                    None, confirmado=False,
                    alerta_id=cand.get("alerta_id"),
                    notificado_danilo=bool(cand.get("notificado_danilo")),
                    agora=agora_dt))
                ruidos[-1]["decisao"] = ("WAIT: confirmação expirada "
                                         "(2º tick não chegou em 150s)")
            continue
        if idade > CONFIRMACAO_MAX_SEG:
            ruidos.append(novo_evento_cruzamento(
                par, cand.get("direcao"), cand.get("valor"),
                cand.get("origem"), cand.get("preco_cruzamento"),
                float(preco), confirmado=False,
                alerta_id=cand.get("alerta_id"),
                notificado_danilo=bool(cand.get("notificado_danilo")),
                agora=agora_dt))
            ruidos[-1]["decisao"] = ("WAIT: confirmação expirada "
                                     "(2º tick não chegou em 150s)")
            continue
        if _alem_do_nivel(float(preco), cand.get("direcao"), cand.get("valor")):
            evento = novo_evento_cruzamento(
                par, cand.get("direcao"), cand.get("valor"),
                cand.get("origem"), cand.get("preco_cruzamento"),
                float(preco), confirmado=True,
                alerta_id=cand.get("alerta_id"),
                notificado_danilo=bool(cand.get("notificado_danilo")),
                agora=agora_dt)
            confirmados.append(evento)
            _registrar_bloqueio(cruz_estado, par,
                                cand.get("origem_chave") or cand.get("origem"),
                                cand.get("direcao"), cand.get("valor"),
                                agora_ts)
            if cand.get("origem") == "variacao" and cand.get("banda"):
                cruz_estado.setdefault("bandas_dia", {})[
                    "%s|%s" % (par, cand.get("banda"))] = hoje
            # A escada L-R anda com o preço: re-arma no preço de confirmação.
            if cand.get("origem") in ("redondo", "usuario+redondo"):
                _armar_escada_redondo(cruz_estado, par, float(preco))
        else:
            evento = novo_evento_cruzamento(
                par, cand.get("direcao"), cand.get("valor"),
                cand.get("origem"), cand.get("preco_cruzamento"),
                float(preco), confirmado=False,
                alerta_id=cand.get("alerta_id"),
                notificado_danilo=bool(cand.get("notificado_danilo")),
                agora=agora_dt)
            evento["decisao"] = ("WAIT: ruído filtrado "
                                 "(não confirmado no 2º tick)")
            ruidos.append(evento)
    cruz_estado["candidatos"] = candidatos_restantes

    # 3. Detecção de novos cruzamentos.
    ultimo_nivel = cruz_estado.setdefault("ultimo_evento_nivel", {})
    ultimo_movel = cruz_estado.setdefault("ultimo_evento_movel", {})
    devidos_usuario = list(alertas_usuario_devidos or [])

    def _cooldown_fixo_ok(par, origem, valor, direcao):
        chave = _chave_nivel(par, origem, valor, direcao)
        ultimo = ultimo_nivel.get(chave)
        return not (isinstance(ultimo, (int, float))
                    and agora_ts - ultimo < COOLDOWN_NIVEL_SEG)

    def _cooldown_movel_ok(par, origem_chave, direcao):
        chave = "%s|%s|%s" % (par, origem_chave, direcao)
        ultimo = ultimo_movel.get(chave)
        return not (isinstance(ultimo, (int, float))
                    and agora_ts - ultimo < COOLDOWN_NIVEL_SEG)

    def _criar_candidato(par, direcao, valor, origem, origem_chave, banda,
                         alerta_id=None, notificado=False, movel=False):
        if len(cruz_estado["candidatos"]) >= MAX_CANDIDATOS:
            return None
        for existente in cruz_estado["candidatos"]:
            if (isinstance(existente, dict)
                    and existente.get("par") == par
                    and existente.get("direcao") == direcao
                    and isinstance(existente.get("valor"), (int, float))
                    and float(existente["valor"]) == float(valor)):
                return existente  # já aguardando confirmação
        cand = {"par": par, "direcao": direcao, "valor": float(valor),
                "origem": origem, "origem_chave": origem_chave,
                "banda": banda, "alerta_id": alerta_id,
                "detectado_ts": agora_ts,
                "preco_cruzamento": float(precos[par]),
                "notificado_danilo": bool(notificado)}
        cruz_estado["candidatos"].append(cand)
        if movel:
            ultimo_movel["%s|%s|%s" % (par, origem_chave, direcao)] = agora_ts
        else:
            ultimo_nivel[_chave_nivel(par, origem, valor, direcao)] = agora_ts
        return cand

    for par, preco in precos.items():
        if not isinstance(preco, (int, float)) or preco <= 0:
            continue
        preco = float(preco)

        # 3a. Escada L-R (níveis persistidos; re-arma só na confirmação).
        niveis_par = (cruz_estado.get("niveis") or {}).get(par)
        if not isinstance(niveis_par, dict) or not niveis_par:
            _armar_escada_redondo(cruz_estado, par, preco)
            niveis_par = (cruz_estado.get("niveis") or {}).get(par) or {}
        for direcao in ("acima", "abaixo"):
            valor = niveis_par.get("redondo_" + direcao)
            if not isinstance(valor, (int, float)):
                continue
            if not _alem_do_nivel(preco, direcao, valor):
                continue
            if _bloqueio_impede(cruz_estado, par, "redondo", direcao,
                                preco, valor, agora_ts):
                continue  # histerese: ainda não voltou 0,30% p/ o outro lado
            if not _cooldown_fixo_ok(par, "redondo", valor, direcao):
                continue  # 15 min entre dois eventos do mesmo nível
            origem = "redondo"
            alerta_id = None
            notificado = False
            for alerta, _p in devidos_usuario:
                if (isinstance(alerta, dict)
                        and alerta.get("par") == par
                        and alerta.get("direcao") == direcao
                        and isinstance(alerta.get("valor"), (int, float))
                        and float(alerta["valor"]) == float(valor)):
                    origem = "usuario+redondo"
                    alerta_id = alerta.get("id")
                    notificado = True
                    break
            _criar_candidato(par, direcao, valor, origem, "redondo", None,
                             alerta_id, notificado)

        # 3b. Níveis móveis (EMA200, banda ±0,50%, bandas ±2%/±5%):
        # virada de lado entre ticks.
        lados_par = cruz_estado.setdefault("lados", {}).setdefault(par, {})
        for origem_chave, (valor, lado) in _valores_moveis(
                par, preco, ema200_por_par.get(par),
                open24h_por_par.get(par)).items():
            origem = ("ema200" if origem_chave.startswith("ema200")
                      else "variacao")
            banda = None
            if origem == "variacao":
                banda = origem_chave[len("variacao"):]
            lado_anterior = lados_par.get(origem_chave)
            if lado_anterior is None:
                lados_par[origem_chave] = lado  # 1º tick: só registra o lado
                continue
            if lado == lado_anterior:
                continue
            direcao = "acima" if lado > 0 else "abaixo"
            if origem == "variacao" and banda:
                if cruz_estado.get("bandas_dia", {}).get(
                        "%s|%s" % (par, banda)) == hoje:
                    lados_par[origem_chave] = lado  # 1 trigger/dia/banda
                    continue
            if _bloqueio_impede(cruz_estado, par, origem_chave, direcao,
                                preco, None, agora_ts):
                continue  # histerese: não atualiza o lado; tenta no próximo tick
            if not _cooldown_movel_ok(par, origem_chave, direcao):
                lados_par[origem_chave] = lado  # cooldown: consome a virada
                continue
            if _criar_candidato(par, direcao, valor, origem, origem_chave,
                                banda, None, False, movel=True):
                lados_par[origem_chave] = lado

        # 3c. Swing S1 (§2.1): movimento >= 0,30% em <= 15 min.
        amostras = [a for a in (hist.get(par) or [])
                    if a[0] >= agora_ts - SWING_JANELA_SEG]
        if len(amostras) >= 2:
            ref = float(amostras[0][1])
            if ref > 0:
                mov = (preco - ref) / ref
                if abs(mov) >= SWING_MIN_PCT:
                    direcao = "acima" if mov > 0 else "abaixo"
                    nivel_swing = ref * (1.0 + SWING_MIN_PCT
                                         if mov > 0 else 1.0 - SWING_MIN_PCT)
                    ultimo_swing = cruz_estado.setdefault("ultimo_swing", {})
                    chave_swing = "%s|%s" % (par, direcao)
                    ultimo_ts = ultimo_swing.get(chave_swing)
                    if not (isinstance(ultimo_ts, (int, float))
                            and agora_ts - ultimo_ts < COOLDOWN_NIVEL_SEG):
                        if _criar_candidato(par, direcao, nivel_swing,
                                            "swing", "swing", None):
                            ultimo_swing[chave_swing] = agora_ts

    # 4. Níveis do usuário que não coincidem com nível do analista (§3.2:
    # o gatilho do analista para um nível L-U também exige confirmação).
    for alerta, _p in devidos_usuario:
        if not isinstance(alerta, dict):
            continue
        par, direcao, valor = (alerta.get("par"), alerta.get("direcao"),
                               alerta.get("valor"))
        if not par or direcao not in DIRECOES:
            continue
        if not isinstance(valor, (int, float)) or valor <= 0:
            continue
        if not _cooldown_fixo_ok(par, "usuario", valor, direcao):
            continue
        ja_existe = False
        for cand in cruz_estado["candidatos"]:
            if (isinstance(cand, dict) and cand.get("par") == par
                    and cand.get("direcao") == direcao
                    and isinstance(cand.get("valor"), (int, float))
                    and float(cand["valor"]) == float(valor)):
                ja_existe = True
                break
        if ja_existe:
            continue
        _criar_candidato(par, direcao, valor, "usuario", "usuario", None,
                         alerta.get("id"), True)

    return confirmados, ruidos, cruz_estado


# ---------------------------------------------------------------------------
# Registro B2 (memoria/estudos_mercado.json, array cruzamentos[])
# ---------------------------------------------------------------------------

_CRZ_CACHE = {"ts": 0.0, "dados": None}  # REGRA B2 (E-10c): cache de estudos_mercado.json (TTL 300 s)


def _b2_ttl_crz():
    """TTL de leitura com degradação (E-20): 900 s quando o bot estourou
    a fatia; senão o ttl_leitura normal de estudos_mercado.json (300 s)."""
    try:
        from zeus_b2_regra import orcamento_ttl as _orc_ttl
        return _orc_ttl("bot", ESTUDOS_CHAVE)
    except Exception:
        return 300


def carregar_cruzamentos(b2_get, b2_existe):
    """(dados, erro): o dict inteiro de estudos_mercado.json (as outras
    chaves — P7, limiar — são preservadas na escrita). Ausente -> ({},
    False). Ilegível/corrompido -> (None, True): quem chama NÃO
    sobrescreve e tenta de novo depois (mesma regra da #79).

    Ausente x erro (fix cruzamentos): só é "ausente" quando o adaptador
    estrito confirma com FileNotFoundError (HTTP 404 — uma leitura que
    ACONTECEU e disse "não existe"). O adaptador legado devolve None
    tanto p/ ausente quanto p/ erro, e o b2_existe devolve False quando
    a listagem falha (também Classe B) — None NUNCA vira "ausente"
    aqui: B2 ilegível -> (None, True), fail-closed. Sem isso, um teto
    de Classe B fazia o registrar tratar o arquivo como inexistente e
    sobrescrever estudos_mercado.json com {"cruzamentos": [1 evento]},
    apagando decisoes_grupo/limiares/estudos_trade/leque. O parâmetro
    b2_existe é mantido por compatibilidade de assinatura; a distinção
    ausente/erro agora vem do adaptador (estrito) via FileNotFoundError.
    """
    # REGRA B2 (E-10c): cache com TTL 300 s. O dict em cache é o mesmo
    # objeto que varrer_expirados muta e salva — o cache segue
    # consistente sem invalidação (a mutação é in-place). Erro não é
    # cacheado (dados None volta a tentar na próxima chamada).
    try:
        from zeus_b2_regra import ttl_leitura as _ttl_leitura
        _ttl_crz = _b2_ttl_crz()
    except Exception:
        _ttl_crz = 300
    _agora = time.time()
    if (_CRZ_CACHE.get("dados") is not None
            and _agora - _CRZ_CACHE.get("ts", 0) < _ttl_crz):
        return _CRZ_CACHE["dados"], False
    try:
        bruto = b2_get(ESTUDOS_CHAVE)
    except FileNotFoundError:
        # Adaptador estrito: ausência confirmada pelo B2 (HTTP 404).
        return {}, False
    except Exception:
        return None, True
    if bruto is None:
        # Adaptador legado: None não distingue "ausente" de "erro" —
        # fail-closed (mesma regra do docstring do módulo: "B2 ilegível
        # NUNCA vira 'ausente'"). Nem a listagem é tentada: sob o teto
        # ela falharia junto e custaria 1 transação Classe B por vez.
        return None, True
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return None, True
    if not isinstance(dados, dict):
        return None, True
    _CRZ_CACHE["ts"] = _agora
    _CRZ_CACHE["dados"] = dados
    return dados, False


def _salvar_estudos(b2_put, dados):
    try:
        payload = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        return bool(b2_put(ESTUDOS_CHAVE, payload))
    except Exception:
        return False


def _podar_cruzamentos_antigos(lista, agora_ts):
    """Tira de cruzamentos[] os eventos com mais de 180 dias. Devolve
    quantos sairam. Evento sem ts interpretavel e mantido (nunca apaga
    o que nao consegue datar)."""
    agora_ts = _para_ts(agora_ts)
    mantidos, removidos = [], 0
    for evento in (lista or []):
        if not isinstance(evento, dict):
            mantidos.append(evento)  # entrada estranha: a poda por idade nao a toca
            continue
        ts_ev = evento.get("_ts_epoch")
        if ts_ev is None:
            ts_ev = _ts_epoch(evento.get("ts"))
        if ts_ev is not None and agora_ts - int(ts_ev) > CRUZAMENTOS_RETENCAO_SEG:
            removidos += 1
            continue
        mantidos.append(evento)
    lista[:] = mantidos
    return removidos


def registrar_cruzamento(b2_get, b2_existe, b2_put, evento):
    """Anexa o evento a cruzamentos[] (mescla por id, como o PR #44 faz
    em historico_trades.json). True só quando o B2 confirmou a escrita.
    B2 ilegível -> False (o gatilho em memória continua; tenta de novo
    no minuto seguinte — §6.3)."""
    if not isinstance(evento, dict) or not evento.get("id"):
        return False
    dados, erro = carregar_cruzamentos(b2_get, b2_existe)
    if erro or dados is None:
        return False
    lista = dados.get("cruzamentos")
    if not isinstance(lista, list):
        lista = []
        dados["cruzamentos"] = lista
    _podar_cruzamentos_antigos(lista, None)
    limpo = _sem_chaves_privadas(evento)
    for i, existente in enumerate(lista):
        if isinstance(existente, dict) and existente.get("id") == limpo["id"]:
            lista[i] = limpo
            return _salvar_estudos(b2_put, dados)
    lista.append(limpo)
    return _salvar_estudos(b2_put, dados)


def atualizar_cruzamento(b2_get, b2_existe, b2_put, cruzamento_id, campos):
    """Mescla `campos` no evento com o id (fechamento do evento, §3.1
    passo 8). False quando o B2 não leu, não gravou ou o id não existe
    (nunca cria evento novo por aqui)."""
    if not cruzamento_id or not isinstance(campos, dict):
        return False
    dados, erro = carregar_cruzamentos(b2_get, b2_existe)
    if erro or dados is None:
        return False
    lista = dados.get("cruzamentos")
    if not isinstance(lista, list):
        return False
    for i, existente in enumerate(lista):
        if isinstance(existente, dict) and existente.get("id") == cruzamento_id:
            novo = dict(existente)
            for k, v in campos.items():
                if isinstance(k, str) and not k.startswith("_"):
                    novo[k] = v
            lista[i] = novo
            return _salvar_estudos(b2_put, dados)
    return False


def varrer_expirados(b2_get, b2_existe, b2_put, boot_ts, agora_ts):
    """Varredor (§6.2/D4): marca com acao "nenhuma" todo evento com
    confirmado=true, sem decisao e ts com mais de 5 min. ts anterior ao
    boot atual -> "restart_entre_evento_e_consumo"; ts posterior ao boot
    -> "expirado_sem_reavaliacao". Devolve (n_marcados, erro)."""
    dados, erro = carregar_cruzamentos(b2_get, b2_existe)
    if erro or dados is None:
        return 0, True
    lista = dados.get("cruzamentos")
    if not isinstance(lista, list):
        return 0, False
    agora_ts = _para_ts(agora_ts)
    boot_ts = _para_ts(boot_ts)
    marcados = 0
    for evento in lista:
        if not isinstance(evento, dict):
            continue
        if not evento.get("confirmado"):
            continue
        if evento.get("decisao"):
            continue
        ts_ev = _ts_epoch(evento.get("ts"))
        if ts_ev is None or agora_ts - ts_ev <= EXPIRACAO_EVENTO_SEG:
            continue
        motivo = ("restart_entre_evento_e_consumo" if ts_ev < boot_ts
                  else "expirado_sem_reavaliacao")
        evento["acao"] = "nenhuma"
        evento["decisao"] = "WAIT: " + motivo
        marcados += 1
    podados = _podar_cruzamentos_antigos(lista, agora_ts)
    if not marcados and not podados:
        return 0, False
    if not _salvar_estudos(b2_put, dados):
        return 0, True
    return marcados, False


def podar_pendentes_expirados(pendentes, agora_ts):
    """(vivos, expirados): tira da fila em memória os eventos com mais de
    5 min (o varredor marca o motivo no B2; aqui só poda a memória)."""
    agora_ts = _para_ts(agora_ts)
    vivos, expirados = [], []
    for evento in (pendentes or []):
        if not isinstance(evento, dict):
            continue
        ts_ev = evento.get("_ts_epoch")
        if ts_ev is None:
            ts_ev = _ts_epoch(evento.get("ts"))
        if ts_ev is not None and int(agora_ts) - int(ts_ev) > EXPIRACAO_EVENTO_SEG:
            expirados.append(evento)
        else:
            vivos.append(evento)
    return vivos, expirados


# ---------------------------------------------------------------------------
# Limiar vigente (com/sem LD1) + linha do prompt do LLM + relatório de 24h
# ---------------------------------------------------------------------------

def limiar_vigente(fn_limiar_dinamico, simbolo, lado, sinal, score_min):
    """(limiar, motivo). SEM LD1 (fn None — o estado atual do repo):
    limiar fixo `score_min` (±2) com motivo "limiar_fixo", exatamente
    como o desenho exige (§3.3/§5.2). COM LD1, `fn` é
    `limiar_dinamico(simbolo, lado, sinal) -> (limiar, motivo, features)`
    (ou int); o resultado é travado na faixa [1, 4] e qualquer falha
    cai no fixo com motivo "limiar_fallback_erro" (LIMIAR_DINAMICO §2.4)."""
    score_min = int(score_min) if isinstance(score_min, (int, float)) else 2
    if fn_limiar_dinamico is None or lado not in ("LONG", "SHORT"):
        return score_min, "limiar_fixo"
    try:
        resultado = fn_limiar_dinamico(simbolo, lado, sinal)
    except Exception:
        return score_min, "limiar_fallback_erro"
    motivo = "limiar dinâmico"
    if isinstance(resultado, (list, tuple)):
        if not resultado:
            return score_min, "limiar_fallback_erro"
        limiar = resultado[0]
        if len(resultado) > 1 and isinstance(resultado[1], str) and resultado[1]:
            motivo = resultado[1]
    else:
        limiar = resultado
    try:
        limiar = int(limiar)
    except (TypeError, ValueError):
        return score_min, "limiar_fallback_erro"
    limiar = max(1, min(4, limiar))
    return limiar, motivo


def linha_cruzamento_prompt(evento, sinal, limiar, limiar_motivo):
    """A linha do §3.4, somada ao prompt do LLM quando a avaliação foi
    disparada por cruzamento. "" sem evento/sinal (o prompt não muda)."""
    if not isinstance(evento, dict) or not isinstance(sinal, dict):
        return ""
    par = evento.get("simbolo") or ""
    nome, simbolo_curto = PARES.get(par, (par or "?", "?"))
    if evento.get("direcao") == "abaixo":
        verbo = "caiu abaixo de"
    else:
        verbo = "passou de"
    nivel = evento.get("nivel") or 0
    try:
        pct = ((float(evento.get("preco_confirmacao") or 0) - float(nivel))
               / float(nivel) * 100.0) if float(nivel) else 0.0
    except (TypeError, ValueError, ZeroDivisionError):
        pct = 0.0
    lado_txt = ("LONG" if (sinal.get("score") or 0) > 0 else
                "SHORT" if (sinal.get("score") or 0) < 0 else "—")
    try:
        ts = _para_dt(evento.get("_ts_epoch"))
        hora = ts.strftime("%H:%M")
    except Exception:
        hora = "?"
    try:
        dt_conf = _para_dt(_ts_epoch(evento.get("ts")))
        hora_conf = dt_conf.strftime("%H:%M")
    except Exception:
        hora_conf = hora
    comp = sinal.get("componentes") or {}
    # No registro o motivo é o valor exato ("limiar_fixo"); no prompt ele
    # aparece legível ("limiar fixo"), como no exemplo do desenho §3.4.
    motivo_txt = str(limiar_motivo or "limiar_fixo").replace("_", " ")
    linha = ("⚡ Cruzamento: %s %s %s às %s (confirmado %s, %+.2f%% %s do "
             "nível; origem: %s). Limiar %s %s neste ciclo (%s); score %+d "
             "(s1 %+d, s2 %+d, s3 %+d, s4 %+d)."
             % (nome, verbo, _fmt_usd(nivel), hora, hora_conf, pct,
                "acima" if pct >= 0 else "abaixo",
                evento.get("origem") or "?",
                lado_txt, limiar, motivo_txt,
                int(sinal.get("score") or 0),
                int(comp.get("ema15m") or 0), int(comp.get("ema1h") or 0),
                int(comp.get("rsi") or 0), int(comp.get("mom2h") or 0)))
    return linha


def resumo_cruzamentos_24h(cruzamentos, agora=None):
    """Seção "⚡ Cruzamentos — 24h" (§5.4) para o relatório diário 08:18.
    Só conta; não decide nada (a calibração §5.5 é proposta, nunca
    automática)."""
    agora_ts = _para_ts(agora)
    corte = agora_ts - 86400
    eventos = []
    for ev in (cruzamentos or []):
        if not isinstance(ev, dict):
            continue
        ts_ev = _ts_epoch(ev.get("ts"))
        if ts_ev is None or ts_ev < corte:
            continue
        eventos.append(ev)
    confirmados = [e for e in eventos if e.get("confirmado")]
    ruidos = [e for e in eventos if not e.get("confirmado")]
    if not eventos:
        return ("⚡ Cruzamentos — 24h\n"
                "Sem cruzamentos nas últimas 24h.")
    por_par = {}
    for ev in confirmados:
        par = (ev.get("simbolo") or "?").replace("USDT", "")
        por_par[par] = por_par.get(par, 0) + 1
    linhas = ["⚡ Cruzamentos — 24h",
             "Eventos: %d confirmados (%s) + %d ruídos filtrados"
             % (len(confirmados),
                ", ".join("%s %d" % (p, n)
                          for p, n in sorted(por_par.items())),
                len(ruidos))]
    for ev in sorted(confirmados,
                     key=lambda e: _ts_epoch(e.get("ts")) or 0)[-7:]:
        try:
            hora = _para_dt(_ts_epoch(ev.get("ts"))).strftime("%H:%M")
        except Exception:
            hora = "?"
        par = (ev.get("simbolo") or "?").replace("USDT", "")
        seta = "↑" if ev.get("direcao") == "acima" else "↓"
        s_ant = ev.get("score_antes")
        s_dep = ev.get("score_depois")
        score_txt = (("score %s→%s" % (s_ant, s_dep))
                     if s_ant is not None and s_dep is not None
                     else "score n/d")
        lim_txt = "limiar %s→%s" % (ev.get("limiar_antes"),
                                    ev.get("limiar_depois"))
        linhas.append("  %s %s %s %s → %s, %s: %s"
                     % (par, _fmt_usd(ev.get("nivel") or 0), seta, hora,
                        score_txt, lim_txt, ev.get("decisao") or "sem decisão"))
    entradas = [e for e in confirmados if e.get("decisao") == "entrada"]
    waits = [e for e in confirmados
             if isinstance(e.get("decisao"), str)
             and e["decisao"].startswith("WAIT")]
    reav_pos = [e for e in confirmados
                if e.get("acao") in ("reavaliacao_posicao",
                                     "reavaliacao_entrada_e_posicao")]
    com_decisao = [e for e in confirmados if e.get("decisao")]
    linhas.append("Entradas vindas de cruzamento: %d | WAIT por cruzamento: %d "
                 "| posição reavaliada: %d"
                 % (len(entradas), len(waits), len(reav_pos)))
    linhas.append("Validação: n=%d cruzamentos com decisão até agora — %s"
                 % (len(com_decisao),
                    ("ainda sem concluir (faltam %d p/ n=12)."
                     % max(0, 12 - len(com_decisao)))
                    if len(com_decisao) < 12 else
                    "amostra mínima atingida (n ≥ 12)."))
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_alertas_preco.py)
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import unittest

    AGORA = datetime(2026, 12, 8, 10, 0, tzinfo=BRASILIA)  # seg 08/12 10:00

    class _B2Fake:
        """B2 em memoria, com falha injetavel de leitura/escrita."""

        def __init__(self, arquivos=None, falhar_leitura=False,
                     falhar_escrita=False, estrito=False):
            self.arquivos = dict(arquivos or {})
            self.falhar_leitura = falhar_leitura
            self.falhar_escrita = falhar_escrita
            # estrito=True: reproduz _assistente_b2_get_estrito — chave
            # ausente levanta FileNotFoundError em vez de devolver None.
            # É o modo do caminho de produção (o bot passa o adaptador
            # estrito no registro de cruzamentos); o modo legado (None)
            # é o que o fix cruzamentos trata como erro, nunca "ausente".
            self.estrito = estrito

        def get(self, chave):
            if self.falhar_leitura:
                raise IOError("B2 fora do ar (mock)")
            if self.estrito and chave not in self.arquivos:
                raise FileNotFoundError("Arquivo nao encontrado: %s" % chave)
            return self.arquivos.get(chave)

        def existe(self, chave):
            return chave in self.arquivos

        def put(self, chave, dados):
            if self.falhar_escrita:
                return False
            self.arquivos[chave] = dados
            return True

    class TestAlertasPreco(unittest.TestCase):
        # -- criar / listar --
        def test_criar_acima(self):
            b2 = _B2Fake()
            status, msg, novo = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|acima|100000", AGORA)
            self.assertEqual(status, "ok")
            self.assertIn("Bitcoin", msg)
            self.assertIn("100.000", msg)
            self.assertEqual(novo["par"], "BTCUSDT")
            self.assertEqual(novo["direcao"], "acima")
            self.assertEqual(novo["valor"], 100000)
            self.assertEqual(novo["status"], "ativo")

        def test_criar_abaixo(self):
            b2 = _B2Fake()
            status, msg, _n = criar_alerta(
                b2.get, b2.existe, b2.put, "ETHUSDT|abaixo|3000", AGORA)
            self.assertEqual(status, "ok")
            self.assertIn("cair abaixo de", msg)
            self.assertIn("3.000", msg)

        def test_criar_sem_moeda(self):
            b2 = _B2Fake()
            status, msg, novo = criar_alerta(
                b2.get, b2.existe, b2.put, "|acima|100000", AGORA)
            self.assertEqual(status, "sem_moeda")
            self.assertIsNone(novo)
            self.assertIn("Bitcoin, Ethereum, Solana e BNB", msg)

        def test_criar_sem_valor(self):
            b2 = _B2Fake()
            status, msg, novo = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|acima|", AGORA)
            self.assertEqual(status, "sem_valor")
            self.assertIsNone(novo)
            self.assertIn("Passar de quanto?", msg)

        def test_criar_sem_direcao(self):
            b2 = _B2Fake()
            status, _m, novo = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT||100000", AGORA)
            self.assertEqual(status, "sem_direcao")
            self.assertIsNone(novo)

        def test_sem_duplicado(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            status, msg, novo = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|acima|100000", AGORA)
            self.assertEqual(status, "duplicado")
            self.assertIsNone(novo)
            self.assertIn("já tem esse alerta", msg)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertEqual(len(lista), 1)
            # mesmo par, outro valor ou outra direcao: pode criar
            status, _m, _n = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|acima|120000", AGORA)
            self.assertEqual(status, "ok")
            status, _m, _n = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|abaixo|90000", AGORA)
            self.assertEqual(status, "ok")

        def test_listar(self):
            b2 = _B2Fake()
            self.assertIn("não tem alertas",
                          listar_alertas_texto([], AGORA))
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            criar_alerta(b2.get, b2.existe, b2.put,
                         "ETHUSDT|abaixo|3000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            texto = listar_alertas_texto(lista, AGORA)
            self.assertIn("Bitcoin", texto)
            self.assertIn("passar de US$ 100.000", texto)
            self.assertIn("Ethereum", texto)
            self.assertIn("cair abaixo de US$ 3.000", texto)

        # -- cancelar --
        def test_cancelar_um(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            criar_alerta(b2.get, b2.existe, b2.put,
                         "ETHUSDT|abaixo|3000", AGORA)
            status, msg = cancelar_alerta(
                b2.get, b2.existe, b2.put, "bitcoin", AGORA)
            self.assertEqual(status, "ok")
            self.assertIn("Bitcoin", msg)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertNotIn("Bitcoin", listar_alertas_texto(lista, AGORA))
            self.assertIn("Ethereum", listar_alertas_texto(lista, AGORA))

        def test_cancelar_todos(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            criar_alerta(b2.get, b2.existe, b2.put,
                         "ETHUSDT|abaixo|3000", AGORA)
            status, msg = cancelar_alerta(
                b2.get, b2.existe, b2.put, "todos", AGORA)
            self.assertEqual(status, "ok")
            self.assertIn("(2)", msg)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertIn("não tem alertas",
                          listar_alertas_texto(lista, AGORA))

        def test_cancelar_inexistente(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            status, msg = cancelar_alerta(
                b2.get, b2.existe, b2.put, "solana", AGORA)
            self.assertEqual(status, "nao_encontrado")
            self.assertIn("Não achei", msg)

        def test_cancelar_ambiguo(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|120000", AGORA)
            status, msg = cancelar_alerta(
                b2.get, b2.existe, b2.put, "bitcoin", AGORA)
            self.assertEqual(status, "ambiguo")
            self.assertIn("mais de um", msg)
            # com o valor, desempata
            status, _m = cancelar_alerta(
                b2.get, b2.existe, b2.put, "bitcoin de 120 mil", AGORA)
            self.assertEqual(status, "ok")

        # -- disparo --
        def test_disparo_acima(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertEqual(disparados(lista, {"BTCUSDT": 99999}), [])
            devidos = disparados(lista, {"BTCUSDT": 100000})
            self.assertEqual(len(devidos), 1)
            self.assertEqual(devidos[0][1], 100000)

        def test_disparo_abaixo(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "ETHUSDT|abaixo|3000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertEqual(disparados(lista, {"ETHUSDT": 3001}), [])
            devidos = disparados(lista, {"ETHUSDT": 3000})
            self.assertEqual(len(devidos), 1)

        def test_disparo_uma_vez_so(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            devidos = disparados(lista, {"BTCUSDT": 101000})
            self.assertEqual(len(devidos), 1)
            lista2 = marcar_disparados(
                lista, [devidos[0][0]["id"]], {"BTCUSDT": 101000}, AGORA)
            self.assertTrue(salvar_alertas(b2.put, lista2))
            self.assertEqual(lista2[0]["status"], "disparado")
            self.assertEqual(lista2[0]["preco_disparo"], 101000)
            # segunda checagem, preco ainda acima: nao reavisa
            self.assertEqual(disparados(lista2, {"BTCUSDT": 102000}), [])

        def test_sem_preco_nao_dispara(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            self.assertEqual(disparados(lista, {}), [])
            self.assertEqual(disparados(lista, {"BTCUSDT": None}), [])
            self.assertEqual(disparados(lista, {"BTCUSDT": 0}), [])
            self.assertEqual(disparados(lista, {"ETHUSDT": 200000}), [])

        def test_formatar_disparo(self):
            b2 = _B2Fake()
            criar_alerta(b2.get, b2.existe, b2.put,
                         "BTCUSDT|acima|100000", AGORA)
            lista, _ = carregar_alertas(b2.get, b2.existe)
            devidos = disparados(lista, {"BTCUSDT": 100234.56})
            marcado = marcar_disparados(
                lista, [devidos[0][0]["id"]], {"BTCUSDT": 100234.56},
                AGORA)[0]
            texto = formatar_disparo(marcado)
            self.assertIn("Bitcoin passou de US$ 100.000", texto)
            self.assertIn("100.234,56", texto)

        # -- B2 --
        def test_b2_ilegivel_nao_perde_nem_marca(self):
            salvo = {"alertas": [{"id": "ALERTA-1", "par": "BTCUSDT",
                                  "direcao": "acima", "valor": 100000,
                                  "status": "ativo"}]}
            b2 = _B2Fake({ALERTAS_CHAVE: json.dumps(salvo)},
                         falhar_leitura=True)
            lista, erro = carregar_alertas(b2.get, b2.existe)
            self.assertTrue(erro)
            self.assertEqual(lista, [])
            status, _msg, _novo = criar_alerta(
                b2.get, b2.existe, b2.put, "ETHUSDT|abaixo|3000", AGORA)
            self.assertEqual(status, "erro")
            # nada foi sobrescrito: o arquivo original continua intacto
            self.assertEqual(json.loads(b2.arquivos[ALERTAS_CHAVE]), salvo)

        def test_b2_ausente_e_caso_normal(self):
            b2 = _B2Fake()
            lista, erro = carregar_alertas(b2.get, b2.existe)
            self.assertFalse(erro)
            self.assertEqual(lista, [])
            status, _m, _n = criar_alerta(
                b2.get, b2.existe, b2.put, "BTCUSDT|acima|100000", AGORA)
            self.assertEqual(status, "ok")

        def test_fmt_usd(self):
            self.assertEqual(_fmt_usd(100000), "US$ 100.000")
            self.assertEqual(_fmt_usd(3000), "US$ 3.000")
            self.assertEqual(_fmt_usd(100.5), "US$ 100,50")
            self.assertEqual(_fmt_usd(100234.56), "US$ 100.234,56")
            self.assertEqual(_fmt_usd(0.5), "US$ 0,50")

    class TestCruzamentosAnalista(unittest.TestCase):
        def setUp(self):
            # _CRZ_CACHE é global do módulo (TTL 300 s): sem reset, um
            # teste reusaria o dict do teste anterior e 3 testes de
            # registro/varredor falhavam já na base (cache vazando entre
            # testes no mesmo processo).
            _CRZ_CACHE["ts"] = 0.0
            _CRZ_CACHE["dados"] = None

        # -- níveis armados --
        def test_niveis_redondos(self):
            niv = niveis_armados("BTCUSDT", 97500.0)
            red = {(n["direcao"], n["valor"]) for n in niv
                   if n["origem"] == "redondo"}
            self.assertEqual(red, {("acima", 100000.0), ("abaixo", 95000.0)})
            niv = niveis_armados("ETHUSDT", 3120.0)
            red = {(n["direcao"], n["valor"]) for n in niv
                   if n["origem"] == "redondo"}
            self.assertEqual(red, {("acima", 3250.0), ("abaixo", 3000.0)})
            niv = niveis_armados("SOLUSDT", 205.0)
            red = {(n["direcao"], n["valor"]) for n in niv
                   if n["origem"] == "redondo"}
            self.assertEqual(red, {("acima", 210.0), ("abaixo", 200.0)})
            niv = niveis_armados("BNBUSDT", 610.0)
            red = {(n["direcao"], n["valor"]) for n in niv
                   if n["origem"] == "redondo"}
            self.assertEqual(red, {("acima", 625.0), ("abaixo", 600.0)})

        def test_niveis_sem_preco_ou_referencia(self):
            self.assertEqual(niveis_armados("BTCUSDT", 0), [])
            self.assertEqual(niveis_armados("BTCUSDT", None), [])
            # sem EMA200, só redondos; sem abertura 24h, sem variação
            niv = niveis_armados("BTCUSDT", 97500.0)
            self.assertTrue(all(n["origem"] == "redondo" for n in niv))

        def test_niveis_ema200_e_banda(self):
            niv = niveis_armados("BTCUSDT", 92000.0, ema200=91800.0)
            ema = [n for n in niv if n["origem_chave"] == "ema200"]
            self.assertEqual(len(ema), 1)
            self.assertEqual(ema[0]["valor"], 91800.0)
            self.assertEqual(ema[0]["direcao"], "abaixo")
            banda = [n for n in niv if n["origem_chave"] == "ema200_banda"]
            self.assertEqual(len(banda), 1)
            self.assertAlmostEqual(banda[0]["valor"], 91800.0 * 1.005)
            self.assertEqual(banda[0]["direcao"], "acima")
            # abaixo da EMA200: espelho
            niv = niveis_armados("BTCUSDT", 91000.0, ema200=91800.0)
            ema = [n for n in niv if n["origem_chave"] == "ema200"]
            self.assertEqual(ema[0]["direcao"], "acima")
            banda = [n for n in niv if n["origem_chave"] == "ema200_banda"]
            self.assertAlmostEqual(banda[0]["valor"], 91800.0 * 0.995)
            self.assertEqual(banda[0]["direcao"], "acima")

        def test_niveis_variacao(self):
            niv = niveis_armados("BTCUSDT", 90500.0, open24h=90000.0)
            var = {(n["banda"], n["valor"], n["direcao"]) for n in niv
                   if n["origem"] == "variacao"}
            self.assertEqual(var, {("+2%", 91800.0, "acima"),
                                   ("-2%", 88200.0, "abaixo"),
                                   ("+5%", 94500.0, "acima"),
                                   ("-5%", 85500.0, "abaixo")})

        # -- tick: confirmação em 2º tick --
        def test_cruzamento_confirma_no_segundo_tick(self):
            est = {}
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            self.assertEqual(conf, [])
            self.assertEqual(ruido, [])
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": 100050.0}, {}, {}, [],
                AGORA + timedelta(seconds=60))
            self.assertEqual(conf, [])  # candidato criado, aguarda 2º tick
            self.assertEqual(ruido, [])
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": 100120.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            self.assertEqual(ruido, [])
            ev = conf[0]
            self.assertEqual(ev["simbolo"], "BTCUSDT")
            self.assertEqual(ev["direcao"], "acima")
            self.assertEqual(ev["nivel"], 100000.0)
            self.assertEqual(ev["origem"], "redondo")
            self.assertTrue(ev["confirmado"])
            self.assertEqual(ev["preco_cruzamento"], 100050.0)
            self.assertEqual(ev["preco_confirmacao"], 100120.0)
            self.assertEqual(ev["limiar_antes"], 2)
            self.assertEqual(ev["limiar_depois"], 2)
            self.assertEqual(ev["limiar_motivo"], "limiar_fixo")
            self.assertFalse(ev["notificado_danilo"])
            self.assertIsNone(ev["decisao"])

        def test_pavio_nao_confirma_e_vira_ruido(self):
            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 100050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=60))
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": 99800.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(conf, [])
            self.assertEqual(len(ruido), 1)
            self.assertFalse(ruido[0]["confirmado"])
            self.assertEqual(ruido[0]["acao"], "nenhuma")
            self.assertIn("ruído filtrado", ruido[0]["decisao"])

        def test_sem_preco_nao_cria_evento(self):
            est = {}
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": None}, {}, {}, [], AGORA)
            self.assertEqual(conf, [])
            self.assertEqual(ruido, [])

        def test_candidato_sem_preco_no_segundo_tick_espera(self):
            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 100050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=60))
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": None}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(conf, [])
            self.assertEqual(ruido, [])
            conf, ruido, est = tick_cruzamentos(
                est, {"BTCUSDT": 100080.0}, {}, {}, [],
                AGORA + timedelta(seconds=240))
            # 240 - 60 = 180 s > 150 s de tolerância: expirou como ruído
            self.assertEqual(conf, [])
            self.assertEqual(len(ruido), 1)
            self.assertIn("expirada", ruido[0]["decisao"])

        # -- cooldown / histerese / dedup --
        def test_cooldown_15min_por_nivel(self):
            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 100050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=60))
            conf, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 100120.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            # preço volta para baixo e cruza de novo 5 min depois: cooldown
            conf2, ruido2, _ = tick_cruzamentos(
                est, {"BTCUSDT": 99900.0}, {}, {}, [],
                AGORA + timedelta(seconds=420))
            self.assertEqual(conf2, [])
            self.assertEqual(ruido2, [])
            # 16 min depois do 1º evento: pode criar candidato de novo
            conf3, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 100050.0}, {}, {}, [],
                AGORA + timedelta(seconds=1080))
            self.assertEqual(conf3, [])

        def test_histerese_rearme_exige_volta_030(self):
            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 100050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=60))
            conf, _, est = tick_cruzamentos(
                est, {"BTCUSDT": 100120.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            # preço cai para 99.800 (só -0,20% do nível): o nível 100.000
            # "abaixo" NÃO re-arma (histerese 0,30% -> 99.700)
            conf2, _, est = tick_cruzamentos(
                est, {"BTCUSDT": 99800.0}, {}, {}, [],
                AGORA + timedelta(seconds=1080))
            self.assertEqual(conf2, [])
            self.assertEqual(len(est["candidatos"]), 0)
            # preço cai para 99.650 (-0,35%): re-arma e cruza para baixo
            conf3, _, est = tick_cruzamentos(
                est, {"BTCUSDT": 99650.0}, {}, {}, [],
                AGORA + timedelta(seconds=1140))
            self.assertEqual(conf3, [])
            self.assertEqual(len(est["candidatos"]), 1)
            self.assertEqual(est["candidatos"][0]["direcao"], "abaixo")

        def test_rearme_escada_redondo(self):
            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 94900.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 95050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=60))
            conf, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 95100.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            self.assertEqual(conf[0]["nivel"], 95000.0)
            # próximo redondo acima (100.000) já está armado: cruza depois
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [],
                             AGORA + timedelta(seconds=1200))
            tick_cruzamentos(est, {"BTCUSDT": 100050.0}, {}, {}, [],
                             AGORA + timedelta(seconds=1260))
            conf2, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 100100.0}, {}, {}, [],
                AGORA + timedelta(seconds=1320))
            self.assertEqual(len(conf2), 1)
            self.assertEqual(conf2[0]["nivel"], 100000.0)

        def test_dedup_usuario_redondo_um_evento_so(self):
            est = {}
            alerta = {"id": "ALERTA-1", "par": "BTCUSDT",
                      "direcao": "acima", "valor": 100000.0,
                      "status": "ativo"}
            tick_cruzamentos(est, {"BTCUSDT": 99900.0}, {}, {}, [], AGORA)
            conf, _, est = tick_cruzamentos(
                est, {"BTCUSDT": 100050.0}, {}, {},
                [(alerta, 100050.0)], AGORA + timedelta(seconds=60))
            self.assertEqual(conf, [])
            self.assertEqual(len(est["candidatos"]), 1)
            cand = est["candidatos"][0]
            self.assertEqual(cand["origem"], "usuario+redondo")
            self.assertEqual(cand["alerta_id"], "ALERTA-1")
            self.assertTrue(cand["notificado_danilo"])
            conf, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 100100.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            self.assertEqual(conf[0]["origem"], "usuario+redondo")
            self.assertEqual(conf[0]["alerta_id"], "ALERTA-1")
            self.assertTrue(conf[0]["notificado_danilo"])

        def test_nivel_usuario_sem_redondo_vira_evento_usuario(self):
            est = {}
            alerta = {"id": "ALERTA-2", "par": "ETHUSDT",
                      "direcao": "abaixo", "valor": 2875.0,
                      "status": "ativo"}
            tick_cruzamentos(est, {"ETHUSDT": 2878.0}, {}, {}, [], AGORA)
            tick_cruzamentos(est, {"ETHUSDT": 2870.0}, {}, {},
                             [(alerta, 2870.0)], AGORA + timedelta(seconds=60))
            conf, _, _ = tick_cruzamentos(
                est, {"ETHUSDT": 2860.0}, {}, {}, [],
                AGORA + timedelta(seconds=120))
            self.assertEqual(len(conf), 1)
            self.assertEqual(conf[0]["origem"], "usuario")
            self.assertEqual(conf[0]["alerta_id"], "ALERTA-2")
            self.assertTrue(conf[0]["notificado_danilo"])

        # -- bandas L-V: 1 trigger/dia/banda --
        def test_banda_variacao_um_por_dia(self):
            # O salto 91.000 -> 91.850 também é um swing S1 (>= 0,30% em
            # 15 min): as asserções filtram só os eventos de origem
            # "variacao" — o swing é outro evento legítimo do mesmo tick.
            def _so_variacao(conf):
                return [e for e in conf if e.get("origem") == "variacao"]

            est = {}
            tick_cruzamentos(est, {"BTCUSDT": 91000.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [], AGORA)
            tick_cruzamentos(est, {"BTCUSDT": 91850.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [],
                             AGORA + timedelta(seconds=60))
            conf, _, est = tick_cruzamentos(
                est, {"BTCUSDT": 91900.0}, {"BTCUSDT": 93000.0},
                {"BTCUSDT": 90000.0}, [], AGORA + timedelta(seconds=120))
            var = _so_variacao(conf)
            self.assertEqual(len(var), 1)
            self.assertEqual(var[0]["nivel"], 91800.0)
            # mesmo dia, preço volta e cruza de novo: não dispara de novo
            tick_cruzamentos(est, {"BTCUSDT": 91000.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [],
                             AGORA + timedelta(seconds=1200))
            tick_cruzamentos(est, {"BTCUSDT": 91850.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [],
                             AGORA + timedelta(seconds=1260))
            conf2, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 91900.0}, {"BTCUSDT": 93000.0},
                {"BTCUSDT": 90000.0}, [], AGORA + timedelta(seconds=1320))
            self.assertEqual(_so_variacao(conf2), [])
            # dia seguinte: dispara de novo
            dia2 = AGORA + timedelta(days=1)
            tick_cruzamentos(est, {"BTCUSDT": 91000.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [], dia2)
            tick_cruzamentos(est, {"BTCUSDT": 91850.0}, {"BTCUSDT": 93000.0},
                             {"BTCUSDT": 90000.0}, [],
                             dia2 + timedelta(seconds=60))
            conf3, _, _ = tick_cruzamentos(
                est, {"BTCUSDT": 91900.0}, {"BTCUSDT": 93000.0},
                {"BTCUSDT": 90000.0}, [], dia2 + timedelta(seconds=120))
            self.assertEqual(len(_so_variacao(conf3)), 1)

        # -- swing S1 --
        def test_swing_030_em_15min(self):
            est = {}
            base = AGORA
            for i in range(15):
                tick_cruzamentos(est, {"SOLUSDT": 200.0 + i * 0.04}, {}, {},
                                 [], base + timedelta(seconds=60 * i))
            # +0,75 em 15 min = +0,37%: swing para cima
            tick_cruzamentos(est, {"SOLUSDT": 200.75}, {}, {}, [],
                             base + timedelta(seconds=60 * 15))
            conf, _, _ = tick_cruzamentos(
                est, {"SOLUSDT": 200.80}, {}, {}, [],
                base + timedelta(seconds=60 * 16))
            self.assertEqual(len(conf), 1)
            self.assertEqual(conf[0]["origem"], "swing")
            self.assertEqual(conf[0]["direcao"], "acima")

        def test_swing_abaixo_de_030_nao_dispara(self):
            est = {}
            base = AGORA
            for i in range(15):
                tick_cruzamentos(est, {"SOLUSDT": 200.0 + i * 0.02}, {}, {},
                                 [], base + timedelta(seconds=60 * i))
            tick_cruzamentos(est, {"SOLUSDT": 200.30}, {}, {}, [],
                             base + timedelta(seconds=60 * 15))
            conf, ruido, _ = tick_cruzamentos(
                est, {"SOLUSDT": 200.32}, {}, {}, [],
                base + timedelta(seconds=60 * 16))
            self.assertEqual(conf, [])
            self.assertEqual(ruido, [])

        # -- registro B2 --
        def test_registrar_preserva_outras_chaves_e_mescla_por_id(self):
            b2 = _B2Fake({ESTUDOS_CHAVE: json.dumps(
                {"snapshots": [1, 2], "cruzamentos": []})})
            ev = novo_evento_cruzamento("BTCUSDT", "acima", 100000,
                                        "redondo", 100050.0, 100120.0,
                                        True, agora=AGORA)
            self.assertTrue(registrar_cruzamento(
                b2.get, b2.existe, b2.put, ev))
            dados = json.loads(b2.arquivos[ESTUDOS_CHAVE])
            self.assertEqual(dados["snapshots"], [1, 2])  # outras chaves intactas
            self.assertEqual(len(dados["cruzamentos"]), 1)
            self.assertNotIn("_ts_epoch", dados["cruzamentos"][0])
            # registrar de novo o mesmo id: mescla, não duplica
            ev2 = dict(ev)
            ev2["decisao"] = "entrada"
            ev2["trade_id"] = "btc_long_20261208_1021"
            self.assertTrue(registrar_cruzamento(
                b2.get, b2.existe, b2.put, ev2))
            dados = json.loads(b2.arquivos[ESTUDOS_CHAVE])
            self.assertEqual(len(dados["cruzamentos"]), 1)
            self.assertEqual(dados["cruzamentos"][0]["decisao"], "entrada")

        def test_registrar_b2_ilegivel_nao_apaga(self):
            salvo = {"cruzamentos": [{"id": "CRUZ-ANTIGO"}]}
            b2 = _B2Fake({ESTUDOS_CHAVE: json.dumps(salvo)},
                         falhar_leitura=True)
            ev = novo_evento_cruzamento("BTCUSDT", "acima", 100000,
                                        "redondo", 100050.0, 100120.0,
                                        True, agora=AGORA)
            self.assertFalse(registrar_cruzamento(
                b2.get, b2.existe, b2.put, ev))
            self.assertEqual(json.loads(b2.arquivos[ESTUDOS_CHAVE]), salvo)

        def test_registrar_b2_none_nao_apaga(self):
            # REGRESSÃO (fix cruzamentos): o adaptador legado devolve
            # None tanto p/ ausente quanto p/ erro, e o b2_existe devolve
            # False quando a listagem falha (também Classe B) — None
            # NUNCA vira "ausente": registrar devolve False, NENHUM PUT
            # é tentado e o arquivo sobrevive intacto. O varredor, no
            # mesmo caso, devolve erro=True (antes devolvia (0, False),
            # a mesma confusão).
            salvo = {"decisoes_grupo": [{"id": "dg1"}],
                     "limiares": {"BTCUSDT": 2},
                     "estudos_trade": [{"moeda": "BTCUSDT"}],
                     "leque": {"anchor": "BTCUSDT"},
                     "cruzamentos": [{"id": "CRUZ-ANTIGO"}]}
            b2 = _B2Fake({ESTUDOS_CHAVE: json.dumps(salvo)})

            def get_none(chave):
                return None  # leitura falhou (teto), não "ausente"

            def existe_falso(chave):
                return False  # listagem falhou junto (Classe B)

            puts = []

            def put_captura(chave, dados):
                puts.append((chave, dados))
                return True  # PUT funcionaria: é o regime destrutivo

            ev = novo_evento_cruzamento("BTCUSDT", "acima", 100000,
                                        "redondo", 100050.0, 100120.0,
                                        True, agora=AGORA)
            self.assertFalse(registrar_cruzamento(
                get_none, existe_falso, put_captura, ev))
            self.assertEqual(puts, [])
            self.assertEqual(json.loads(b2.arquivos[ESTUDOS_CHAVE]), salvo)
            marcados, erro = varrer_expirados(
                get_none, existe_falso, b2.put,
                int(AGORA.timestamp()), AGORA)
            self.assertEqual((marcados, erro), (0, True))

        def test_registrar_cria_arquivo_quando_ausente(self):
            b2 = _B2Fake(estrito=True)
            ev = novo_evento_cruzamento("BTCUSDT", "acima", 100000,
                                        "redondo", 100050.0, 100120.0,
                                        True, agora=AGORA)
            self.assertTrue(registrar_cruzamento(
                b2.get, b2.existe, b2.put, ev))
            dados = json.loads(b2.arquivos[ESTUDOS_CHAVE])
            self.assertEqual(len(dados["cruzamentos"]), 1)

        def test_atualizar_cruzamento(self):
            b2 = _B2Fake(estrito=True)
            ev = novo_evento_cruzamento("BTCUSDT", "acima", 100000,
                                        "redondo", 100050.0, 100120.0,
                                        True, agora=AGORA)
            registrar_cruzamento(b2.get, b2.existe, b2.put, ev)
            self.assertTrue(atualizar_cruzamento(
                b2.get, b2.existe, b2.put, ev["id"],
                {"acao": "reavaliacao_entrada", "decisao": "entrada",
                 "score_antes": 2, "score_depois": 3,
                 "trade_id": "btc_long_20261208_1021"}))
            dados = json.loads(b2.arquivos[ESTUDOS_CHAVE])
            reg = dados["cruzamentos"][0]
            self.assertEqual(reg["decisao"], "entrada")
            self.assertEqual(reg["score_depois"], 3)
            self.assertEqual(reg["trade_id"], "btc_long_20261208_1021")
            self.assertEqual(reg["origem"], "redondo")  # resto intacto
            # id inexistente: não cria nada
            self.assertFalse(atualizar_cruzamento(
                b2.get, b2.existe, b2.put, "CRUZ-INEXISTENTE",
                {"decisao": "entrada"}))

        # -- varredor --
        def test_varredor_expirado_e_restart(self):
            b2 = _B2Fake(estrito=True)
            boot = int(AGORA.timestamp())
            ev_vivo = novo_evento_cruzamento(
                "BTCUSDT", "acima", 100000, "redondo", 100050.0, 100120.0,
                True, agora=AGORA + timedelta(seconds=600))
            ev_vivo["decisao"] = None
            ev_restart = novo_evento_cruzamento(
                "ETHUSDT", "abaixo", 3000, "redondo", 2990.0, 2980.0,
                True, agora=AGORA - timedelta(seconds=3600))
            ev_restart["decisao"] = None
            ev_ok = novo_evento_cruzamento(
                "SOLUSDT", "acima", 200, "redondo", 201.0, 202.0,
                True, agora=AGORA + timedelta(seconds=600))
            ev_ok["decisao"] = "entrada"
            for ev in (ev_vivo, ev_restart, ev_ok):
                registrar_cruzamento(b2.get, b2.existe, b2.put, ev)
            # agora = boot + 10 min: o evento "vivo" (ts = boot+10min) tem
            # ts posterior ao boot e > 5 min -> expirado; o de 1h antes do
            # boot -> restart entre evento e consumo
            marcados, erro = varrer_expirados(
                b2.get, b2.existe, b2.put, boot,
                AGORA + timedelta(seconds=1200))
            self.assertFalse(erro)
            self.assertEqual(marcados, 2)
            dados = json.loads(b2.arquivos[ESTUDOS_CHAVE])
            por_id = {e["id"]: e for e in dados["cruzamentos"]}
            self.assertEqual(por_id[ev_vivo["id"]]["decisao"],
                             "WAIT: expirado_sem_reavaliacao")
            self.assertEqual(por_id[ev_restart["id"]]["decisao"],
                             "WAIT: restart_entre_evento_e_consumo")
            self.assertEqual(por_id[ev_ok["id"]]["decisao"], "entrada")
            # segunda varredura: nada a marcar
            marcados, erro = varrer_expirados(
                b2.get, b2.existe, b2.put, boot,
                AGORA + timedelta(seconds=1260))
            self.assertEqual(marcados, 0)

        def test_varredor_b2_ilegivel(self):
            b2 = _B2Fake(falhar_leitura=True)
            marcados, erro = varrer_expirados(
                b2.get, b2.existe, b2.put, int(AGORA.timestamp()),
                AGORA + timedelta(seconds=1200))
            self.assertEqual(marcados, 0)
            self.assertTrue(erro)

        def test_podar_pendentes_expirados(self):
            ev_novo = novo_evento_cruzamento(
                "BTCUSDT", "acima", 100000, "redondo", 100050.0, 100120.0,
                True, agora=AGORA)
            ev_velho = novo_evento_cruzamento(
                "ETHUSDT", "abaixo", 3000, "redondo", 2990.0, 2980.0,
                True, agora=AGORA - timedelta(seconds=600))
            vivos, expirados = podar_pendentes_expirados(
                [ev_velho, ev_novo], AGORA)
            self.assertEqual(vivos, [ev_novo])
            self.assertEqual(expirados, [ev_velho])

        # -- limiar vigente (LD1 ausente / presente) --
        def test_limiar_fixo_sem_ld1(self):
            limiar, motivo = limiar_vigente(
                None, "BTCUSDT", "LONG",
                {"score": 3, "ema200_1h": 91800.0}, 2)
            self.assertEqual((limiar, motivo), (2, "limiar_fixo"))

        def test_limiar_fixo_sem_lado(self):
            def ld1(simbolo, lado, sinal):
                return (1, "x", {})
            self.assertEqual(limiar_vigente(ld1, "BTCUSDT", None,
                                            {"score": 0}, 2),
                             (2, "limiar_fixo"))

        def test_limiar_dinamico_quando_ld1_existir(self):
            def ld1(simbolo, lado, sinal):
                return (1, "tendência forte, dist EMA200 +0,62%", {})
            limiar, motivo = limiar_vigente(
                ld1, "BTCUSDT", "LONG", {"score": 3}, 2)
            self.assertEqual((limiar, motivo),
                             (1, "tendência forte, dist EMA200 +0,62%"))

        def test_limiar_dinamico_travado_em_1_4(self):
            def ld1_zero(simbolo, lado, sinal):
                return (0, "x", {})
            def ld1_cinco(simbolo, lado, sinal):
                return 5
            self.assertEqual(limiar_vigente(ld1_zero, "BTCUSDT", "LONG",
                                            {"score": 3}, 2)[0], 1)
            self.assertEqual(limiar_vigente(ld1_cinco, "BTCUSDT", "LONG",
                                            {"score": 3}, 2)[0], 4)

        def test_limiar_dinamico_com_erro_cai_no_fixo(self):
            def ld1_quebra(simbolo, lado, sinal):
                raise RuntimeError("sem klines")
            limiar, motivo = limiar_vigente(
                ld1_quebra, "BTCUSDT", "LONG", {"score": 3}, 2)
            self.assertEqual((limiar, motivo), (2, "limiar_fallback_erro"))

        # -- linha do prompt + relatório 24h --
        def test_linha_prompt_sem_ld1(self):
            ev = novo_evento_cruzamento(
                "BTCUSDT", "acima", 100000, "redondo", 100012.50, 100045.00,
                True, agora=AGORA)
            sinal = {"score": 2, "ema200_1h": 91800.0,
                     "componentes": {"ema15m": 1, "ema1h": 1, "rsi": 0,
                                     "mom2h": 0}}
            linha = linha_cruzamento_prompt(ev, sinal, 2, "limiar_fixo")
            self.assertIn("Bitcoin passou de US$ 100.000", linha)
            self.assertIn("origem: redondo", linha)
            self.assertIn("Limiar LONG 2 neste ciclo (limiar fixo)", linha)
            self.assertIn("score +2 (s1 +1, s2 +1, s3 +0, s4 +0)", linha)
            self.assertEqual(linha_cruzamento_prompt(None, sinal, 2, "x"), "")
            self.assertEqual(linha_cruzamento_prompt(ev, None, 2, "x"), "")

        def test_resumo_24h(self):
            ev1 = novo_evento_cruzamento(
                "BTCUSDT", "acima", 100000, "redondo", 100012.50, 100045.00,
                True, agora=AGORA)
            ev1.update({"score_antes": 2, "score_depois": 3,
                        "limiar_antes": 2, "limiar_depois": 2,
                        "decisao": "entrada",
                        "trade_id": "btc_long_20261208_1021"})
            ev2 = novo_evento_cruzamento(
                "ETHUSDT", "abaixo", 3000, "ema200", 2990.0, 2980.0,
                True, agora=AGORA)
            ev2.update({"score_antes": 1, "score_depois": 1,
                        "decisao": "WAIT: score +1, limiar LONG 2"})
            ev3 = novo_evento_cruzamento(
                "SOLUSDT", "acima", 200, "swing", 200.5, 200.4,
                False, agora=AGORA)
            texto = resumo_cruzamentos_24h([ev1, ev2, ev3], AGORA)
            self.assertIn("⚡ Cruzamentos — 24h", texto)
            self.assertIn("2 confirmados (BTC 1, ETH 1) + 1 ruídos", texto)
            self.assertIn("Entradas vindas de cruzamento: 1", texto)
            self.assertIn("WAIT por cruzamento: 1", texto)
            self.assertIn("n=2 cruzamentos com decisão", texto)
            self.assertIn("faltam 10 p/ n=12", texto)
            self.assertIn("Sem cruzamentos nas últimas 24h",
                          resumo_cruzamentos_24h([], AGORA))

        # -- limites N1–N10 (estruturais, no módulo) --
        def test_modulo_nunca_referencia_ordem_ou_risco(self):
            import inspect
            fonte = inspect.getsource(__import__(__name__))
            for padrao in (r"\benviar_ordem_limit\s*\(",
                           r"\bfechar_posicao\s*\(",
                           r"\benviar_ordem\s*\(",
                           r"\b_dimensionar\s*\(",
                           r"\bMAX_CAPITAL_PCT\b",
                           r"\bMAX_TRADES_DIA\b",
                           r"\bLIMITE_PERDA_DIA_PCT\b"):
                self.assertIsNone(re.search(padrao, fonte), padrao)

    suite = unittest.TestSuite()
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(TestAlertasPreco))
    suite.addTests(unittest.TestLoader().loadTestsFromTestCase(TestCruzamentosAnalista))
    resultado = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
