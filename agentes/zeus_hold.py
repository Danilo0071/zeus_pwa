"""HOLD de 20% do saldo (P1) — fora do trade.

Ordem do Danilo (10/12 10:15): 20% do saldo numa posicao HOLD, SEPARADA
do trade — fora dos 20% de margem do grupo e fora dos 40% de margem da
ponte. O grupo escolhe uma criptomoeda, compra na pre-venda ou no
lancamento (de alguma forma) e vende no lucro quando lancar; prazo maximo
6 dias segurando; no 7o dia o Danilo quer o resultado do lucro da venda.

LIMITACAO HONESTA (o bot e so futures): nao existe codigo spot no bot
(``BINANCE_BASE_URL`` aponta p/ demo-fapi/fapi; ``consultar_saldo`` le
``/fapi/v2/account`` — carteira de futures). Pre-venda em si NAO e
compravel pelo bot: ocorre fora da Binance e exige carteira/interacao
manual. O implementavel e: o grupo identifica um candidato de
lancamento/pre-venda/listagem; o bot compra SPOT na Binance no primeiro
momento negociavel (poll de exchangeInfo); se nao listar em 7 dias,
cancela e reporta. A compra spot usa a API REST da Binance (mesmo HMAC
das chaves do bot) e a carteira spot; em demo (``BINANCE_USE_DEMO``) o
hold e PAPER — fill simulado no preco de mercado, sem chamada de API
(nao existe spot demo com as mesmas chaves).

TRAVAS:
- demo APLICA (paper em demo; spot real so em live, com as chaves do bot);
- teto de perda por trade NAO aplica (o hold nao e trade: nao tem R, stop
  nem tamanho por risco);
- kill-switch NAO cobre o hold (e calculado sobre o livro de futures —
  ``liq24`` de ``/fapi/v1/income``; o PnL spot nao entra). RISCO SINALIZADO:
  exposicao maxima de 20% do saldo por ate 6 dias, sem stop-loss. Padrao
  (ponto aberto p/ o Danilo): se nao estiver no lucro no dia 6, fecha no
  dia 6 e mostra o resultado.
- o HOLD (spot) NAO tem funding — registrar isso no relatorio.

Estado em B2 ``memoria/hold.json`` (arquivo minusculo; leituras/escritas
so em eventos do hold). Um hold por vez. Ciclo: escolha (job
``hold_escolha`` da ponte, 1x/dia, so sem hold ativo) -> compra spot no
primeiro momento negociavel apos a listagem -> alvo ou dia 6 -> venda +
relatorio do 7o dia.

Este modulo e stdlib-only e nao importa o bot (sem import circular). As
funcoes de rede recebem um ``http`` injetavel
``http(metodo, url, params=None, headers=None) -> (status, json)`` — o
bot passa um adaptador sobre ``requests``; o harness passa um fake.
"""

import hashlib
import hmac
import json
import math
import time
import urllib.parse
import urllib.request

# --- constantes (P1) -------------------------------------------------------
HOLD_PCT = 0.20                      # 20% do saldo
HOLD_MAX_DIAS = 6                    # prazo maximo segurando
HOLD_ALVO_PADRAO_PCT = 20.0          # alvo padrao de lucro
HOLD_ESPERA_LISTAGEM_DIAS = 7        # sem listar em 7 dias: cancela
HOLD_SPOT_MIN_NOTIONAL_USDT = 10.0   # minimo da Binance p/ ordem spot
HOLD_CHAVE_B2 = "memoria/hold.json"
HOLD_TAXA_SPOT_PCT = 0.001           # taker 0,1% por lado (compra e venda)
HOLD_PCT_MAX = 0.50                  # teto duro da escolha (Danilo: 30%)
HOLD_PRAZO_MAX_DIAS = 90             # holder: 30 dias planejado, max. 90
HOLD_LIMITE_DESCONTO_PCT = 0.2       # limite colado no bid/mercado
HOLD_LIMITE_JANELA_SEG = 300         # janela curta; depois acompanha
HOLD_LIMITE_CHASE_SEG = 300          # +5 min: posiciona a mercado paper

HOLD_STATUS = ("sem_hold", "aguardando_listagem", "aguardando_limite", "aberto", "vendido")

# --- funcoes puras ---------------------------------------------------------

def _pct_fracao(pct_capital=None):
    try:
        pct = float(pct_capital) if pct_capital is not None else HOLD_PCT
    except (TypeError, ValueError):
        pct = HOLD_PCT
    if pct > 1.0:
        pct /= 100.0
    return min(HOLD_PCT_MAX, max(0.01, pct))


def hold_valor_alocado(saldo_usdt, pct_capital=None):
    """Percentual escolhido do saldo (padrao 20%; ordem Danilo: 30%)."""
    try:
        saldo = float(saldo_usdt or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if saldo <= 0:
        return 0.0
    return round(saldo * _pct_fracao(pct_capital), 2)


def hold_limite_preco(mercado, bid=None, desconto_pct=None):
    """Limite colado: min(bid, mercado - desconto pequeno realista)."""
    try:
        m = float(mercado or 0.0)
        d = float(desconto_pct) if desconto_pct is not None else HOLD_LIMITE_DESCONTO_PCT
    except (TypeError, ValueError):
        return 0.0
    d = min(0.3, max(0.0, d))
    limite = m * (1.0 - d / 100.0)
    try:
        b = float(bid or 0.0)
    except (TypeError, ValueError):
        b = 0.0
    if b > 0:
        limite = min(limite, b)
    return limite


def hold_stake_acumulado(estado, agora_ts=None):
    """Stake simulado acumulado (ETH), separado do PnL de preco."""
    if not isinstance(estado, dict) or not estado.get("comprado_ts"):
        return 0.0
    stake = estado.get("stake") or {}
    try:
        apy = float(stake.get("apy_pct") or 0.0)
        qtd = float(estado.get("qtd") or 0.0)
        dias = max(0.0, (float(agora_ts or time.time()) - float(estado["comprado_ts"])) / 86400.0)
    except (TypeError, ValueError):
        return 0.0
    return qtd * apy / 100.0 * dias / 365.0


def hold_alvo_preco(preco_compra, alvo_pct=None):
    """Preco-alvo de venda (padrao +20% sobre o preco de compra)."""
    try:
        alvo = float(alvo_pct) if alvo_pct is not None else HOLD_ALVO_PADRAO_PCT
    except (TypeError, ValueError):
        alvo = HOLD_ALVO_PADRAO_PCT
    if alvo <= 0:
        alvo = HOLD_ALVO_PADRAO_PCT
    try:
        return float(preco_compra or 0.0) * (1.0 + alvo / 100.0)
    except (TypeError, ValueError):
        return 0.0


def hold_idade_dias(comprado_ts, agora_ts):
    """Dias (float) desde a compra; -1 se os instantes forem invalidos."""
    try:
        return (float(agora_ts) - float(comprado_ts)) / 86400.0
    except (TypeError, ValueError):
        return -1.0


def hold_novo_estado(par, motivo, alvo_pct=None, agora_ts=None, valor_usdt=None,
                     pct_capital=None, prazo_dias=None, stake=None, ordem=None):
    """Estado inicial de um hold aprovado pelo grupo: aguardando a
    listagem (a compra spot acontece no primeiro momento negociavel)."""
    agora = float(agora_ts or time.time())
    try:
        prazo = int(prazo_dias) if prazo_dias else HOLD_MAX_DIAS
    except (TypeError, ValueError):
        prazo = HOLD_MAX_DIAS
    prazo = min(HOLD_PRAZO_MAX_DIAS, max(1, prazo))
    ordem = dict(ordem or {})
    if ordem.get("tipo") not in ("limite", "mercado"):
        ordem["tipo"] = "limite"
    ordem.setdefault("desconto_pct", HOLD_LIMITE_DESCONTO_PCT)
    ordem.setdefault("janela_seg", HOLD_LIMITE_JANELA_SEG)
    ordem.setdefault("chase_seg", HOLD_LIMITE_CHASE_SEG)
    return {"status": "aguardando_listagem",
            "par": par,
            "motivo": motivo or "",
            "alvo_pct": float(alvo_pct) if alvo_pct else HOLD_ALVO_PADRAO_PCT,
            "pct_capital": round(_pct_fracao(pct_capital) * 100.0, 2),
            "prazo_dias": prazo,
            "revisao_ts": agora + prazo * 86400.0,
            "stake": dict(stake or {}),
            "ordem": ordem,
            "valor_usdt": float(valor_usdt or 0.0),
            "criado_ts": agora,
            "comprado_ts": None,
            "preco_compra": None,
            "qtd": None,
            "alvo_preco": None,
            "vendido_ts": None,
            "preco_venda": None,
            "lucro_usdt": None,
            "motivo_venda": None}


def hold_registrar_compra(estado, preco, qtd, agora_ts=None):
    """Marca a compra spot: status 'aberto', alvo calculado. Devolve o
    estado atualizado (o mesmo dict)."""
    agora = float(agora_ts or time.time())
    estado["status"] = "aberto"
    estado["comprado_ts"] = agora
    estado["preco_compra"] = float(preco)
    estado["qtd"] = float(qtd)
    estado["alvo_preco"] = hold_alvo_preco(preco, estado.get("alvo_pct"))
    ordem = estado.get("ordem") or {}
    ref = float(ordem.get("preco_referencia_usdt") or 0.0)
    if ref > 0:
        ordem["economia_vs_mercado_usdt"] = round((ref - float(preco)) * float(qtd), 4)
        estado["ordem"] = ordem
    return estado


def hold_deve_vender(estado, preco_atual, agora_ts=None):
    """('alvo'|'prazo'|None, motivo). Alvo: preco >= alvo. Prazo: 6 dias
    corridos desde a compra — fecha mesmo sem lucro (padrao do ponto
    aberto; o Danilo pode mudar a regra). Sem hold aberto: (None, '')."""
    if not isinstance(estado, dict) or estado.get("status") != "aberto":
        return None, ""
    try:
        preco = float(preco_atual or 0.0)
    except (TypeError, ValueError):
        return None, ""
    if preco <= 0:
        return None, ""
    alvo = float(estado.get("alvo_preco") or 0.0)
    if alvo > 0 and preco >= alvo:
        alvo_pct = float(estado.get("alvo_pct") or HOLD_ALVO_PADRAO_PCT)
        return ("alvo",
                "alvo de +%.1f%% atingido: %.8g >= %.8g"
                % (alvo_pct, preco, alvo))
    idade = hold_idade_dias(estado.get("comprado_ts"), agora_ts if agora_ts is not None else time.time())
    try:
        prazo = int(estado.get("prazo_dias") or HOLD_MAX_DIAS)
    except (TypeError, ValueError):
        prazo = HOLD_MAX_DIAS
    prazo = min(HOLD_PRAZO_MAX_DIAS, max(1, prazo))
    if idade >= prazo:
        return ("prazo",
                "prazo de %d dias esgotado (%.1f dias segurado)"
                % (prazo, idade))
    return None, ""


def hold_registrar_venda(estado, preco_venda, agora_ts=None, motivo=None):
    """Marca a venda: status 'vendido', lucro liquido de taxas (0,1% por
    lado). Devolve o estado atualizado (o mesmo dict)."""
    agora = float(agora_ts or time.time())
    try:
        preco_v = float(preco_venda or 0.0)
    except (TypeError, ValueError):
        preco_v = 0.0
    qtd = float(estado.get("qtd") or 0.0)
    preco_c = float(estado.get("preco_compra") or 0.0)
    bruto = qtd * (preco_v - preco_c)
    taxas = qtd * (preco_c + preco_v) * HOLD_TAXA_SPOT_PCT
    estado["status"] = "vendido"
    estado["vendido_ts"] = agora
    estado["preco_venda"] = preco_v
    estado["lucro_usdt"] = round(bruto - taxas, 4)
    estado["motivo_venda"] = motivo or ""
    return estado


def hold_espera_listagem_estourada(estado, agora_ts=None):
    """True quando o candidato nao listou em 7 dias: cancela o hold."""
    if not isinstance(estado, dict) or estado.get("status") != "aguardando_listagem":
        return False
    try:
        idade = (float(agora_ts if agora_ts is not None else time.time())
                 - float(estado.get("criado_ts") or 0.0)) / 86400.0
    except (TypeError, ValueError):
        return False
    return idade >= HOLD_ESPERA_LISTAGEM_DIAS


def hold_reserva_margem(estado, demo):
    """USDT reservado da base de margem do trade. Em DEMO (paper) o hold
    nao saiu da carteira de futures de verdade — a reserva e subtraida da
    base de margem p/ o grupo nao contar o mesmo dinheiro duas vezes. Em
    LIVE a transferencia futures->spot ja encolheu o saldo de futures, entao
    a reserva e 0 (o saldo real ja reflete o hold). Sem hold ativo: 0."""
    if not demo:
        return 0.0
    if not isinstance(estado, dict):
        return 0.0
    if estado.get("status") not in ("aguardando_listagem", "aguardando_limite", "aberto"):
        return 0.0
    try:
        return float(estado.get("valor_usdt") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def hold_pode_escolher(estado):
    """True quando nao ha hold ativo (sem_hold ou vendido): o grupo pode
    postar um novo job hold_escolha."""
    if not isinstance(estado, dict):
        return True
    return estado.get("status") in ("sem_hold", "vendido", None)


def _data_br(ts):
    try:
        return time.strftime("%d/%m", time.gmtime(float(ts)))
    except (TypeError, ValueError):
        return "?"


def hold_relatorio_texto(estado):
    """Relatorio do 7o dia (moeda, preco de compra, preco de venda, lucro
    em USDT, dias segurado). Texto curto, p/ Telegram + voz. Sem hold
    vendido: devolve ''."""
    if not isinstance(estado, dict) or estado.get("status") != "vendido":
        return ""
    try:
        lucro = float(estado.get("lucro_usdt") or 0.0)
    except (TypeError, ValueError):
        lucro = 0.0
    try:
        comprado = float(estado.get("comprado_ts") or 0.0)
        vendido = float(estado.get("vendido_ts") or 0.0)
        dias = max(0, int((vendido - comprado) // 86400)) if comprado and vendido else 0
    except (TypeError, ValueError):
        dias = 0
    try:
        base = float(estado.get("qtd") or 0.0) * float(estado.get("preco_compra") or 0.0)
        pct = (lucro / base * 100.0) if base > 0 else 0.0
    except (TypeError, ValueError):
        pct = 0.0
    linhas = ["HOLD 20% — resultado do 7º dia",
             "Moeda: %s" % (estado.get("par") or "?"),
             "Compra: %.8g USDT em %s" % (float(estado.get("preco_compra") or 0.0),
                                          _data_br(estado.get("comprado_ts"))),
             "Venda: %.8g USDT em %s" % (float(estado.get("preco_venda") or 0.0),
                                         _data_br(estado.get("vendido_ts"))),
             "Dias segurado: %d" % dias,
             "Lucro: %+.2f USDT (%+.1f%%)" % (lucro, pct)]
    motivo = str(estado.get("motivo_venda") or "")
    if motivo.startswith("prazo") and lucro <= 0:
        linhas.append("(fechado no prazo de 6 dias, sem lucro — padrão do ponto aberto)")
    linhas.append("(spot, sem funding; fora do trade e fora das margens de 20%/40%)")
    return "\n".join(linhas)


# --- spot na Binance (REST publica + assinada) ------------------------------

BINANCE_SPOT_BASE = "https://api.binance.com"


def _http_padrao(metodo, url, params=None, headers=None):
    """Adaptador stdlib (urllib) p/ o ``http`` injetavel. Devolve
    (status, json_ou_None). Nunca levanta."""
    try:
        qs = urllib.parse.urlencode(params or {})
        req_url = url + ("?" + qs if qs else "")
        req = urllib.request.Request(req_url, method=metodo.upper(),
                                     headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "null")
    except Exception:
        return 0, None


def _spot_assinar(params, secret):
    """Assina params (HMAC SHA256) p/ endpoints privados da Binance."""
    p = dict(params or {})
    p["timestamp"] = int(time.time() * 1000)
    p["recvWindow"] = 5000
    qs = urllib.parse.urlencode(p)
    sig = hmac.new(str(secret or "").encode("utf-8"), qs.encode("utf-8"),
                   hashlib.sha256).hexdigest()
    return qs + "&signature=" + sig


def spot_listado(par, http=None):
    """True quando o par esta TRADING na Binance (listado e negociavel)."""
    http = http or _http_padrao
    try:
        status, dados = http("GET", BINANCE_SPOT_BASE + "/api/v3/exchangeInfo",
                             params={"symbol": par})
        if status != 200 or not isinstance(dados, dict):
            return False
        for s in dados.get("symbols", []):
            if s.get("symbol") == par:
                return s.get("status") == "TRADING"
        return False
    except Exception:
        return False


def spot_preco(par, http=None):
    """Preco spot atual (float) ou None."""
    http = http or _http_padrao
    try:
        status, dados = http("GET", BINANCE_SPOT_BASE + "/api/v3/ticker/price",
                             params={"symbol": par})
        if status != 200 or not isinstance(dados, dict):
            return None
        return float(dados.get("price") or 0.0) or None
    except Exception:
        return None


def spot_book_ticker(par, http=None):
    """(bid, ask) spot ou (None, None)."""
    http = http or _http_padrao
    try:
        status, dados = http("GET", BINANCE_SPOT_BASE + "/api/v3/ticker/bookTicker",
                             params={"symbol": par})
        if status != 200 or not isinstance(dados, dict):
            return None, None
        return (float(dados.get("bidPrice") or 0.0) or None,
                float(dados.get("askPrice") or 0.0) or None)
    except Exception:
        return None, None


def spot_passo_qtd(par, http=None):
    """stepSize (LOT_SIZE) do par, p/ arredondar a quantidade de venda."""
    http = http or _http_padrao
    try:
        status, dados = http("GET", BINANCE_SPOT_BASE + "/api/v3/exchangeInfo",
                             params={"symbol": par})
        if status != 200 or not isinstance(dados, dict):
            return None
        for s in dados.get("symbols", []):
            if s.get("symbol") == par:
                for f in s.get("filters", []):
                    if f.get("filterType") == "LOT_SIZE":
                        return float(f.get("stepSize") or 0.0) or None
        return None
    except Exception:
        return None


def _arredondar_baixo(qtd, passo):
    if not passo or passo <= 0:
        return float(qtd)
    return math.floor(float(qtd) / passo) * passo


def spot_saldo_usdt(api_key, secret, http=None):
    """Saldo USDT livre na carteira SPOT (float) ou None se a leitura
    falhar. (A carteira de futures do bot nao serve: o hold e spot.)"""
    http = http or _http_padrao
    try:
        qs = _spot_assinar({}, secret)
        url = BINANCE_SPOT_BASE + "/api/v3/account?" + qs
        status, dados = http("GET", url,
                             headers={"X-MBX-APIKEY": api_key or ""})
        if status != 200 or not isinstance(dados, dict):
            return None
        for b in dados.get("balances", []):
            if b.get("asset") == "USDT":
                return float(b.get("free") or 0.0)
        return 0.0
    except Exception:
        return None


def spot_transferir_futures_para_spot(valor_usdt, api_key, secret, http=None):
    """Universal Transfer futures->spot (UMFUTURE_MAIN), limitada ao valor
    pedido. Devolve (True, '') ou (False, motivo). Sem permissao na chave
    (o mais provavel), devolve False com o erro da Binance — o hold aborta
    com relatorio claro, sem retry a cada ciclo."""
    http = http or _http_padrao
    try:
        params = {"type": "UMFUTURE_MAIN", "asset": "USDT",
                  "amount": "%.2f" % float(valor_usdt)}
        qs = _spot_assinar(params, secret)
        url = BINANCE_SPOT_BASE + "/sapi/v1/asset/transfer?" + qs
        status, dados = http("POST", url,
                             headers={"X-MBX-APIKEY": api_key or ""})
        if status == 200 and isinstance(dados, dict) and dados.get("tranId"):
            return True, ""
        msg = ""
        if isinstance(dados, dict):
            msg = str(dados.get("msg") or dados.get("code") or "")
        return False, ("transferencia futures->spot recusada (HTTP %s): %s"
                       % (status, msg))
    except Exception as exc:
        return False, "transferencia futures->spot falhou: %s" % exc


def spot_comprar(par, valor_usdt, api_key, secret, http=None):
    """Ordem MARKET spot com quoteOrderQty (o valor em USDT). Devolve
    (True, {'preco': float, 'qtd': float}) ou (False, motivo)."""
    http = http or _http_padrao
    try:
        if float(valor_usdt) < HOLD_SPOT_MIN_NOTIONAL_USDT:
            return False, ("valor %.2f USDT abaixo do minimo spot (%.2f USDT)"
                           % (float(valor_usdt), HOLD_SPOT_MIN_NOTIONAL_USDT))
        params = {"symbol": par, "side": "BUY", "type": "MARKET",
                  "quoteOrderQty": "%.2f" % float(valor_usdt)}
        qs = _spot_assinar(params, secret)
        url = BINANCE_SPOT_BASE + "/api/v3/order?" + qs
        status, dados = http("POST", url,
                             headers={"X-MBX-APIKEY": api_key or ""})
        if status == 200 and isinstance(dados, dict):
            fills = dados.get("fills") or []
            if fills:
                qtd = sum(float(f.get("qty") or 0.0) for f in fills)
                custo = sum(float(f.get("qty") or 0.0) * float(f.get("price") or 0.0)
                            for f in fills)
                if qtd > 0:
                    return True, {"preco": custo / qtd, "qtd": qtd}
            qtd = float(dados.get("executedQty") or 0.0)
            custo = float(dados.get("cummulativeQuoteQty") or 0.0)
            if qtd > 0 and custo > 0:
                return True, {"preco": custo / qtd, "qtd": qtd}
        msg = ""
        if isinstance(dados, dict):
            msg = str(dados.get("msg") or dados.get("code") or "")
        return False, "compra spot recusada (HTTP %s): %s" % (status, msg)
    except Exception as exc:
        return False, "compra spot falhou: %s" % exc


def spot_vender(par, qtd, api_key, secret, http=None):
    """Ordem MARKET spot da quantidade (arredondada p/ baixo pelo
    stepSize). Devolve (True, {'preco': float, 'qtd': float}) ou
    (False, motivo)."""
    http = http or _http_padrao
    try:
        passo = spot_passo_qtd(par, http=http)
        qtd_v = _arredondar_baixo(qtd, passo)
        if qtd_v <= 0:
            return False, "quantidade apos arredondamento e 0 (stepSize %s)" % passo
        params = {"symbol": par, "side": "SELL", "type": "MARKET",
                  "quantity": ("%.8f" % qtd_v).rstrip("0").rstrip(".")}
        qs = _spot_assinar(params, secret)
        url = BINANCE_SPOT_BASE + "/api/v3/order?" + qs
        status, dados = http("POST", url,
                             headers={"X-MBX-APIKEY": api_key or ""})
        if status == 200 and isinstance(dados, dict):
            fills = dados.get("fills") or []
            if fills:
                qtd_f = sum(float(f.get("qty") or 0.0) for f in fills)
                custo = sum(float(f.get("qty") or 0.0) * float(f.get("price") or 0.0)
                            for f in fills)
                if qtd_f > 0:
                    return True, {"preco": custo / qtd_f, "qtd": qtd_f}
            qtd_f = float(dados.get("executedQty") or 0.0)
            custo = float(dados.get("cummulativeQuoteQty") or 0.0)
            if qtd_f > 0 and custo > 0:
                return True, {"preco": custo / qtd_f, "qtd": qtd_f}
        msg = ""
        if isinstance(dados, dict):
            msg = str(dados.get("msg") or dados.get("code") or "")
        return False, "venda spot recusada (HTTP %s): %s" % (status, msg)
    except Exception as exc:
        return False, "venda spot falhou: %s" % exc


if __name__ == "__main__":
    # Sanidade rapida (sem rede): constantes + funcoes puras.
    assert hold_valor_alocado(4684.79) == 936.96
    assert hold_alvo_preco(1.0) == 1.2
    est = hold_novo_estado("FETUSDT", "lancamento", 20.0, 1000000, 936.96)
    assert est["status"] == "aguardando_listagem"
    hold_registrar_compra(est, 1.0, 936.96, 1000000)
    assert est["alvo_preco"] == 1.2
    assert hold_deve_vender(est, 1.2, 1000000 + 3600)[0] == "alvo"
    assert hold_deve_vender(est, 1.1, 1000000 + 6 * 86400)[0] == "prazo"
    assert hold_deve_vender(est, 1.1, 1000000 + 3600)[0] is None
    hold_registrar_venda(est, 1.2, 1000000 + 5 * 86400, "alvo")
    assert est["lucro_usdt"] > 0
    assert "Lucro:" in hold_relatorio_texto(est) and "Dias segurado: 5" in hold_relatorio_texto(est)
    assert hold_reserva_margem(est, True) == 0.0  # vendido: sem reserva
    print("zeus_hold: sanidade OK")
