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
# Autoteste (python3 zeus_alertas_preco.py)
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda os testes mockados. Devolve 0 se tudo passar."""
    import unittest

    AGORA = datetime(2026, 12, 8, 10, 0, tzinfo=BRASILIA)  # seg 08/12 10:00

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

    suite = unittest.TestLoader().loadTestsFromTestCase(TestAlertasPreco)
    resultado = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
