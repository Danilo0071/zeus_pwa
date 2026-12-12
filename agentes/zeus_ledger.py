"""Ledger append-only de trades do Zeus (aprovado pelo Danilo em 2026-12-12).

Desenho (Manos, issue #157, comentário 7652282036): cada evento do trade
vira um objeto imutável separado em ``trades/<trade_id>/<event_id>.json``
no armazenamento existente (B2 + espelho R2 best-effort, via ``b2_salvar``
injetado pelo bot), evitando read-modify-write do estado único. O
``evento_trade`` da ponte continua sendo relato para a CEO — NÃO é o
livro-caixa; este módulo é.

Regras duras deste módulo:
  * NUNCA levanta exceção para o caminho de execução: ``emitir`` captura
    tudo, loga curto e devolve False. Falha de escrita do ledger nunca
    bloqueia nem atrasa entrada/saída (o bot só emite DEPOIS de executar).
  * ``event_id`` é determinístico (hash de trade_id + evento + chave de
    idempotência): reemitir o mesmo evento grava a MESMA chave — não
    duplica objeto.
  * ACK só significa ordem aceita/criada. NEW com zero executado não é
    fill; PARTIALLY_FILLED registra a fração. Sem confirmação, o status
    é UNKNOWN/RECONCILIATION_REQUIRED — nunca presumir sucesso nem falha.
  * PnL realizado vem dos fills (``realizedPnl`` por fill do
    /fapi/v1/userTrades), nunca do PnL marcado da posição. Consulta de
    fills que falha (ou fills ainda não visíveis) = pendente/desconhecido.
  * Comissão em ativo que não é USDT/BUSD/USDC NÃO é somada como USDT:
    vai separada em ``comissao_outro_ativo``. Funding é lançamento
    separado, sem atribuição inventada.

Módulo puro (só stdlib), sem I/O próprio e sem credencial: quem escreve
é o ``writer`` injetado pelo bot (``b2_salvar``). Se o módulo não estiver
no host, o import tolerante do bot deixa o ledger desligado e o PnL
realizado é reportado como pendente — nunca como número errado.
"""

import hashlib
import time
from datetime import datetime, timezone

SCHEMA_VERSION = 1
PREFIXO = "trades"

# Status terminais de ordem na Binance Futures.
STATUS_TERMINAIS = ("FILLED", "CANCELED", "EXPIRED", "REJECTED")
# Ativos de comissão tratados como dólar (mesmo critério de _resumo_fills).
ATIVOS_DOLAR = ("USDT", "BUSD", "USDC")


def _iso_utc(ts=None):
    """ISO-8601 UTC a partir de epoch em segundos (agora, se None)."""
    t = time.time() if ts is None else float(ts)
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def novo_trade_id(simbolo, ts_ms=None, job_id=None):
    """ID do trade: símbolo + instante da entrada + hash curto do job.

    Determinístico o bastante para o bot guardar no estado na entrada e
    reusar em parcial/saída/fechamento (inclusive após restart, porque o
    estado persiste no B2)."""
    ts = int(ts_ms if ts_ms is not None else time.time() * 1000)
    base = "%s|%d|%s" % (simbolo, ts, job_id or "")
    sufixo = hashlib.sha1(base.encode("utf-8")).hexdigest()[:6]
    return "%s-%d-%s" % (str(simbolo).upper(), ts, sufixo)


def trade_id_legado(simbolo, entrada_ts):
    """trade_id para posição aberta antes deste módulo (sem ID no estado):
    derivado do entrada_ts guardado — estável entre restarts."""
    try:
        ts_ms = int(float(entrada_ts) * 1000)
    except (TypeError, ValueError):
        ts_ms = 0
    return "%s-%d-legado" % (str(simbolo).upper(), ts_ms)


def event_id(trade_id, evento, chave_idempotencia):
    """ID determinístico do evento. A chave de idempotência é o que torna
    o evento único: order_id (ACK/fills), job_id (decisão), fill id,
    código+motivo (saída) etc. Mesmo evento reemitido = mesmo event_id =
    mesma chave no cofre = nenhum objeto duplicado."""
    base = "%s|%s|%s" % (trade_id, evento, chave_idempotencia)
    return "%s-%s" % (evento, hashlib.sha1(base.encode("utf-8")).hexdigest()[:16])


def chave_objeto(trade_id, eid):
    return "%s/%s/%s.json" % (PREFIXO, trade_id, eid)


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def normalizar_fill(t):
    """Um fill do /fapi/v1/userTrades no formato do ledger (ou None)."""
    if not isinstance(t, dict):
        return None
    ts_ms = t.get("time")
    return {
        "exchange_trade_id": t.get("id"),
        "order_id": t.get("orderId"),
        "simbolo": t.get("symbol"),
        "lado": t.get("side"),
        "position_side": t.get("positionSide"),
        "preco": _float(t.get("price")),
        "qty": _float(t.get("qty")),
        "comissao": _float(t.get("commission")),
        "comissao_moeda": t.get("commissionAsset"),
        "realized_pnl_usdt": _float(t.get("realizedPnl")),
        "maker": t.get("maker"),
        "ts_exchange_utc": _iso_utc(ts_ms / 1000.0) if ts_ms else None,
    }


def pnl_de_fills(fills):
    """PnL realizado a partir dos fills de uma ou mais ordens.

    ``fills=None`` significa consulta que falhou (ou fills ainda não
    visíveis para uma ordem que executou): devolve status "pendente" com
    valores None — NUNCA um número inventado nem o PnL marcado copiado.
    Lista (mesmo vazia, quando o chamador sabe que não executou nada)
    devolve status "ok" com as somas reais."""
    if fills is None:
        return {
            "status": "pendente",
            "pnl_realizado_bruto_usdt": None,
            "comissao_usdt": None,
            "comissao_outro_ativo": None,
            "pnl_realizado_liquido_usdt": None,
            "qty_executada": None,
            "preco_medio": None,
            "fills": [],
        }
    norm = [f for f in (normalizar_fill(t) for t in fills) if f]
    bruto = 0.0
    comissao_usdt = 0.0
    comissao_outro = []
    qtd = 0.0
    notional = 0.0
    for f in norm:
        if f["realized_pnl_usdt"] is not None:
            bruto += f["realized_pnl_usdt"]
        if f["comissao"] is not None:
            if str(f["comissao_moeda"] or "USDT").upper() in ATIVOS_DOLAR:
                comissao_usdt += f["comissao"]
            else:
                comissao_outro.append({"moeda": f["comissao_moeda"],
                                       "valor": f["comissao"]})
        if f["qty"] is not None:
            qtd += f["qty"]
            if f["preco"] is not None:
                notional += f["qty"] * f["preco"]
    return {
        "status": "ok",
        "pnl_realizado_bruto_usdt": round(bruto, 6),
        "comissao_usdt": round(comissao_usdt, 6),
        "comissao_outro_ativo": comissao_outro or None,
        # Líquido = realizado bruto - comissão em USDT. Funding NÃO entra
        # aqui: é lançamento separado, sem atribuição por fill.
        "pnl_realizado_liquido_usdt": round(bruto - comissao_usdt, 6),
        "qty_executada": qtd,
        "preco_medio": (notional / qtd) if qtd else None,
        "fills": norm,
    }


def status_ordem_ledger(status_exchange, qty_executada):
    """Traduz o estado da ordem para o vocabulário do ledger.

    ACK != fill. Sem status conhecido da exchange, o evento é
    UNKNOWN/RECONCILIATION_REQUIRED (não presumir sucesso nem falha)."""
    st = str(status_exchange or "").upper()
    try:
        executado = float(qty_executada or 0)
    except (TypeError, ValueError):
        executado = 0.0
    if st == "FILLED":
        return "FILLED"
    if st == "PARTIALLY_FILLED":
        return "PARTIALLY_FILLED"
    if st in ("CANCELED", "EXPIRED", "REJECTED"):
        # Cancelada/expirada com fração executada: a fração conta.
        return "PARTIALLY_FILLED" if executado > 0 else st
    if st in ("NEW", "PENDING_NEW"):
        return "ACK" if executado <= 0 else "PARTIALLY_FILLED"
    return "UNKNOWN/RECONCILIATION_REQUIRED"


def montar_evento(evento, trade_id, simbolo, chave_idempotencia, **kw):
    """Monta o dict do evento com todos os campos mínimos do desenho.

    Campos ausentes vão como None (schema estável para quem lê depois):
    schema_version, event_id, trade_id, parent_event_id, job_id,
    order_id, client_order_id, exchange_trade_id, timestamps UTC do bot
    e da exchange, símbolo, lado/positionSide, evento/status, quantidades
    pedida/acumulada/executada, preço médio, motivo terminal, fills e
    lançamentos separados (REALIZED_PNL, comissão, funding)."""
    eid = event_id(trade_id, evento, chave_idempotencia)
    fills = kw.get("fills") or []
    ev = {
        "schema_version": SCHEMA_VERSION,
        "event_id": eid,
        "trade_id": trade_id,
        "parent_event_id": kw.get("parent_event_id"),
        "job_id": kw.get("job_id"),
        "evento": evento,
        "status": kw.get("status"),
        "simbolo": simbolo,
        "lado": kw.get("lado"),
        "position_side": kw.get("position_side"),
        "order_id": kw.get("order_id"),
        "client_order_id": kw.get("client_order_id"),
        "exchange_trade_id": kw.get("exchange_trade_id"),
        "qty_pedida": kw.get("qty_pedida"),
        "qty_acumulada": kw.get("qty_acumulada"),
        "qty_executada": kw.get("qty_executada"),
        "preco_medio": kw.get("preco_medio"),
        "motivo": kw.get("motivo"),
        "motivo_terminal": kw.get("motivo_terminal"),
        "fills": fills,
        "lancamentos": {
            "realized_pnl_usdt": kw.get("realized_pnl_usdt"),
            "comissao_usdt": kw.get("comissao_usdt"),
            "comissao_outro_ativo": kw.get("comissao_outro_ativo"),
            "funding_usdt": kw.get("funding_usdt"),
        },
        "pnl_marcado_liquido_posicao_usdt": kw.get("pnl_marcado_liquido_posicao_usdt"),
        "pnl_status": kw.get("pnl_status"),
        "ts_bot_utc": _iso_utc(kw.get("ts_bot")),
        "ts_exchange_utc": kw.get("ts_exchange_utc"),
        "codigo_versao": kw.get("codigo_versao"),
        "parametros_versao": kw.get("parametros_versao"),
        "extras": kw.get("extras") or {},
    }
    return ev


def emitir(writer, evento_dict, log_fn=None):
    """Grava UM objeto do ledger via writer(chave, dict) -> bool.

    Best-effort absoluto: qualquer exceção vira log curto + False.
    Nunca levanta — falha de ledger não bloqueia entrada/saída."""
    try:
        chave = chave_objeto(evento_dict["trade_id"], evento_dict["event_id"])
        ok = bool(writer(chave, evento_dict))
        if not ok and log_fn:
            log_fn("[Ledger] escrita recusada/falhou: %s" % chave)
        return ok
    except Exception as e:
        if log_fn:
            try:
                log_fn("[Ledger] erro ao gravar evento: %s" % e)
            except Exception:
                pass
        return False
