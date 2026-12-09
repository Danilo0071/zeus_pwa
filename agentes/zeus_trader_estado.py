"""Estado do trader para o chat do Zeus (app + Telegram). SOMENTE LEITURA.

Este modulo monta as respostas do chat com os numeros REAIS do trader --
saldo, posicoes abertas, trades de hoje, regras aprendidas e motivos de
nao-entrada -- sem nunca executar nada: ele nao importa o bot nem o app,
nao chama a Binance, nao escreve no B2 e nao muda nenhuma global. Tudo o
que ele precisa chega por injecao de dependencias (``b2_get`` e leitores
do bot), no mesmo padrao de ``zeus_ferramentas.ler_b2`` e de
``zeus_curiosidade.carregar_pendentes``.

Uso no bot (ao vivo, neste processo)::

    from zeus_trader_estado import coletar_snapshot_live, responder_snapshot

    snap = coletar_snapshot_live(
        consultar_resultados=_resultados_cache,
        posicoes_abertas=_posicoes_abertas,
        texto_posicoes=_texto_posicoes_degraus,
        hist_carregar=_hist_carregar,
        hist_espelho=_hist_restaurar_b2,
        regras_carregar=_regras_carregar,
        linha_bloqueios=_linha_bloqueios,
        ultimo_sinal_info=_ultimo_sinal_info,
        carregar_estado=carregar_estado)
    responder_snapshot(snap, "saldo")

Uso no app (so o B2; o processo do app nao opera)::

    from zeus_trader_estado import coletar_snapshot_b2, responder_snapshot

    snap = coletar_snapshot_b2(_zf_trader_b2_get)
    responder_snapshot(snap, "trades")

Regras de honestidade (valem para os dois lados):

* ``b2_get`` devolve ``None`` quando a leitura falhou -- isso vira
  "nao sei" (erro ``sem_resposta``), nunca "zero trades" ou "sem
  regras". Quando a chave comprovadamente NAO EXISTE no B2, o
  ``b2_get`` pode levantar ``FileNotFoundError`` (e o app propaga):
  isso vira "ausente" (erro ``ausente``) e o leitor devolve o vazio
  honesto -- [] para o historico, {} para regras/estado/licoes/lote --
  porque um arquivo nunca escrito significa "nada registrado ainda",
  nao "nao sei". Quem formata a resposta diz que nao conseguiu ler
  so quando o erro e real.
* "Hoje" e sempre a janela movel das ultimas 24h, nao o dia civil --
  e a resposta diz isso.
* Saldo, posicoes abertas e motivos de nao-entrada da ultima hora so
  existem ao vivo no bot. No app, a resposta diz isso explicitamente
  e mostra o que o B2 prova (ultimos trades fechados, regras, estado
  salvo), sem inventar numero nenhum.

O retorno de :func:`responder_snapshot` e sempre uma string em pt-BR.
Nenhuma funcao deste modulo levanta excecao para o chamador quando os
dados faltam: ela devolve a mensagem honesta correspondente.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
except Exception:  # Python < 3.9
    ZoneInfo = None

__all__ = [
    "ACOES_LEITURA",
    "CHAVE_ESTADO",
    "CHAVE_HISTORICO",
    "CHAVE_LICOES",
    "CHAVE_LOTE",
    "CHAVE_REGRAS",
    "JANELA_24H_SEG",
    "coletar_snapshot_b2",
    "coletar_snapshot_live",
    "formatar_dt_brt",
    "formatar_hora_brt",
    "formatar_motivos",
    "formatar_motivos_b2",
    "formatar_posicoes",
    "formatar_posicoes_b2",
    "formatar_regras",
    "formatar_resumo_trader",
    "formatar_rodape_b2",
    "formatar_saldo",
    "formatar_saldo_b2",
    "formatar_trades",
    "ler_estado_b2",
    "ler_historico_b2",
    "ler_licoes_b2",
    "ler_lote_b2",
    "ler_regras_b2",
    "responder_snapshot",
]

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

CHAVE_HISTORICO = "memoria/historico_trades.json"
CHAVE_REGRAS = "memoria/regras_aprendidas.json"
CHAVE_ESTADO = "memoria/estado_trade.json"
CHAVE_LICOES = "memoria/licoes_trades.json"
CHAVE_LOTE = "memoria/lote_atual.json"

JANELA_24H_SEG = 86400  # "hoje" = ultimas 24h (janela movel, nao dia civil)

# As UNICAS acoes que o chat conhece sobre o trader. Qualquer outra acao
# devolve "nao entendi" -- nao existe fallback para execucao.
ACOES_LEITURA = ("saldo", "posicoes", "trades", "regras", "motivos", "resumo")

_ERRO_SEM_RESP = "sem_resposta"  # b2_get devolveu None ou levantou
_ERRO_AUSENTE = "ausente"          # b2_get levantou FileNotFoundError: chave nao existe
_ERRO_INVALIDO = "invalido"          # bytes nao sao JSON valido
_ERRO_FORMATO = "formato"            # JSON valido, mas nao tem o formato esperado

try:
    _TZ_BR = ZoneInfo("America/Sao_Paulo")
except Exception:
    _TZ_BR = timezone(timedelta(hours=-3))


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------

def _num(valor, padrao=None):
    """float(valor) ou padrao quando nao for numero."""
    try:
        if valor is None:
            return padrao
        return float(valor)
    except (TypeError, ValueError):
        return padrao


def _chamar(fn, *args):
    """Chama um leitor injetado. Devolve None quando nao ha leitor ou
    quando ele falha -- falha de leitura nunca e lida como 'sem dados'."""
    if not callable(fn):
        return None
    try:
        return fn(*args)
    except Exception:
        return None


def _eh_ts_24h(ts, agora):
    """True quando o timestamp esta dentro da janela movel de 24h."""
    ts = _num(ts)
    if ts is None:
        return False
    return 0 <= agora - ts < JANELA_24H_SEG


def _ordenar_historico(historico):
    """Historico ordenado por saida_ts (crescente). So dicts validos."""
    validos = [t for t in (historico or []) if isinstance(t, dict)]
    validos.sort(key=lambda t: _num(t.get("saida_ts")) or 0.0)
    return validos


# ---------------------------------------------------------------------------
# Datas (BRT, sem depender do bot)
# ---------------------------------------------------------------------------

def formatar_dt_brt(ts):
    """Epoch -> 'dd/mm/aaaa HH:MM' em America/Sao_Paulo ('-' se invalido)."""
    try:
        return datetime.fromtimestamp(float(ts), _TZ_BR).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return "-"


def formatar_hora_brt(ts):
    """Epoch -> 'HH:MM' em America/Sao_Paulo ('-' se invalido)."""
    try:
        return datetime.fromtimestamp(float(ts), _TZ_BR).strftime("%H:%M")
    except Exception:
        return "-"


# ---------------------------------------------------------------------------
# Leitura do B2 (puras; nunca levantam: devolvem (dados, erro))
# ---------------------------------------------------------------------------

def _ler_json_b2(b2_get, chave):
    """Le e decodifica um JSON do B2 via ``b2_get``.

    ``b2_get(chave)`` pode devolver bytes, str, dict/list ou None, ou
    levantar ``FileNotFoundError`` quando a chave comprovadamente nao
    existe. Devolve (dados, None) quando ok, ou (None, erro) com erro
    em ``sem_resposta`` | ``ausente`` | ``invalido``. Ausencia
    (``ausente``) e falha (``sem_resposta``) sao coisas diferentes:
    ausencia significa "nunca escrito, nada registrado"; falha
    significa "nao sei". O chamador nunca pode tratar None como
    "vazio" -- so o erro ``ausente`` vira vazio, no leitor especifico.
    """
    try:
        bruto = b2_get(chave)
    except FileNotFoundError:
        return None, _ERRO_AUSENTE
    except Exception:
        return None, _ERRO_SEM_RESP
    if bruto is None:
        return None, _ERRO_SEM_RESP
    if isinstance(bruto, (dict, list)):
        return bruto, None
    try:
        if isinstance(bruto, (bytes, bytearray)):
            texto = bytes(bruto).decode("utf-8")
        else:
            texto = str(bruto)
        return json.loads(texto), None
    except Exception:
        return None, _ERRO_INVALIDO


def ler_historico_b2(b2_get, limite=200):
    """Historico de trades do B2 (lista de dicts, ordenada por saida_ts).

    Devolve (lista, None) ou (None, erro). Lista vazia significa
    "sem trades registrados" quando o B2 respondeu com uma lista
    vazia valida OU quando a chave nao existe (``ausente``: o espelho
    so e escrito ao fechar um trade, entao 0 trades = chave ausente);
    (None, erro) significa "nao sei".
    """
    dados, erro = _ler_json_b2(b2_get, CHAVE_HISTORICO)
    if erro == _ERRO_AUSENTE:
        return [], None
    if erro is not None:
        return None, erro
    if not isinstance(dados, list):
        return None, _ERRO_FORMATO
    return _ordenar_historico(dados)[-int(limite):], None


def ler_regras_b2(b2_get):
    """Regras aprendidas do B2: {"regras": {id: regra}}.

    Devolve (dict_regras, None) ou (None, erro). Chave ausente
    (``ausente``) significa "nenhuma regra aprendida ainda" -- as
    regras so sao salvas apos trades -- e devolve ({}, None).
    """
    dados, erro = _ler_json_b2(b2_get, CHAVE_REGRAS)
    if erro == _ERRO_AUSENTE:
        return {}, None
    if erro is not None:
        return None, erro
    if not isinstance(dados, dict) or not isinstance(dados.get("regras"), dict):
        return None, _ERRO_FORMATO
    return dados["regras"], None


def ler_estado_b2(b2_get):
    """Estado do trader do B2 (entradas_ts, pausas, contexto da entrada).

    Devolve (dict, None) ou (None, erro). Chave ausente devolve
    ({}, None): nenhum estado salvo ainda.
    """
    dados, erro = _ler_json_b2(b2_get, CHAVE_ESTADO)
    if erro == _ERRO_AUSENTE:
        return {}, None
    if erro is not None:
        return None, erro
    if not isinstance(dados, dict):
        return None, _ERRO_FORMATO
    return dados, None


def ler_licoes_b2(b2_get):
    """Licoes de trade do B2 (padroes positivos / alertas negativos).

    Devolve (dict, None) ou (None, erro). Chave ausente devolve
    ({}, None): nenhuma licao registrada ainda.
    """
    dados, erro = _ler_json_b2(b2_get, CHAVE_LICOES)
    if erro == _ERRO_AUSENTE:
        return {}, None
    if erro is not None:
        return None, erro
    if not isinstance(dados, dict):
        return None, _ERRO_FORMATO
    return dados, None


def ler_lote_b2(b2_get):
    """Lote de meta do B2 (lote_numero, lucro, trades do lote).

    Devolve (dict, None) ou (None, erro). Chave ausente devolve
    ({}, None): nenhum lote registrado ainda.
    """
    dados, erro = _ler_json_b2(b2_get, CHAVE_LOTE)
    if erro == _ERRO_AUSENTE:
        return {}, None
    if erro is not None:
        return None, erro
    if not isinstance(dados, dict):
        return None, _ERRO_FORMATO
    return dados, None


# ---------------------------------------------------------------------------
# Formatadores (texto pronto em pt-BR; sem I/O)
# ---------------------------------------------------------------------------

def formatar_saldo(res, variacao_sessao=None):
    """Saldo + PnL aberto a partir do resultado da Binance.

    ``res`` e o dict de ``consultar_resultados_binance`` (ou do cache);
    ``None`` significa "a Binance nao respondeu" -- e a resposta diz
    isso, em vez de inventar um saldo.
    """
    if not isinstance(res, dict):
        return ("❌ Não consegui ler a Binance Demo agora — saldo indisponível. "
                "Tente de novo em instantes.")
    saldo = _num(res.get("saldo"))
    pnl = _num(res.get("pnl_aberto"))
    linhas = ["💰 Saldo Demo: %s USDT" % ("%.2f" % saldo if saldo is not None else "indisponível")]
    if pnl is not None:
        linhas.append("📈 PnL aberto agora: %+.4f USDT" % pnl)
    if variacao_sessao is not None:
        linhas.append("📊 Variação da sessão: %s" % variacao_sessao)
    return "\n".join(linhas)


def formatar_posicoes(posicoes):
    """Posicoes abertas.

    ``posicoes`` pode ser a lista de dicts de ``_montar_posicao``
    (simbolo, qtd, entrada, mark, pnl_nr) ou a lista de strings
    prontas de ``consultar_resultados_binance``. ``None`` significa
    "a Binance nao respondeu" -- e a resposta diz isso.
    """
    if posicoes is None:
        return ("❌ Não consegui ler as posições abertas na Binance agora. "
                "Tente de novo em instantes.")
    if not posicoes:
        return "📌 Nenhuma posição aberta agora."
    linhas = ["📌 Posições abertas:"]
    for p in posicoes:
        if isinstance(p, str):
            linhas.append("• %s" % p)
            continue
        if not isinstance(p, dict):
            continue
        simbolo = p.get("simbolo") or "?"
        qtd = _num(p.get("qtd")) or 0.0
        lado = "LONG" if qtd > 0 else "SHORT"
        entrada = _num(p.get("entrada")) or 0.0
        pnl = _num(p.get("pnl_nr"))
        detalhe = " @ %.4f" % entrada if entrada else ""
        if pnl is not None:
            detalhe += " | PnL não realizado %+.4f USDT" % pnl
        linhas.append("• %s %s %s%s" % (simbolo, lado, abs(qtd), detalhe))
    if len(linhas) == 1:
        return "📌 Nenhuma posição aberta agora."
    return "\n".join(linhas)


def _linha_trade(t):
    """Uma linha de trade fechado: data/hora BRT, lado, liquido, saida."""
    simbolo = t.get("simbolo") or "?"
    lado = t.get("lado") or "?"
    liquido = _num(t.get("liquido"))
    motivo = t.get("motivo_saida") or "?"
    data = formatar_dt_brt(t.get("saida_ts"))
    texto_liq = ("%+.4f USDT" % liquido) if liquido is not None else "líquido ?"
    return "• %s — %s %s | líquido %s | saída: %s" % (
        data, simbolo, lado, texto_liq, motivo)


def formatar_trades(historico, n=5, agora=None, entradas_24h=None,
                    entradas_1h=None, max_trades_dia=8, max_trades_hora=2):
    """Ultimos trades fechados + contagem da janela de 24h.

    ``historico`` None = "nao consegui ler" (honesto); [] = "sem
    trades registrados". ``entradas_24h``/``entradas_1h`` (quando
    conhecidos, via ``entradas_ts`` do estado) mostram a contagem;
    sem eles, so os fechados sao mostrados. Sem teto de contagem
    (grupo decide): a contagem continua, mas nao ha mais "/8 por
    dia" nem "/2 na hora" — quem decide e o grupo.
    """
    if historico is None:
        return ("❌ Não consegui ler o histórico de trades agora. "
                "Tente de novo em instantes.")
    agora = agora if agora is not None else time.time()
    fechados_24h = [t for t in historico if _eh_ts_24h(t.get("saida_ts"), agora)]
    liquido_24h = sum(_num(t.get("liquido")) or 0.0 for t in fechados_24h)
    linhas = ["📉 Trades — hoje (dia civil) + últimas 24h:"]
    if entradas_24h is not None:
        linhas.append("• Entradas nas últimas 24h: %d (sem teto — decide o grupo)"
                     % entradas_24h)
        if entradas_1h is not None:
            linhas[-1] += " | %d na última hora" % entradas_1h
    linhas.append("• Fechados nas últimas 24h: %d (líquido %+.4f USDT)"
                 % (len(fechados_24h), liquido_24h))
    if not historico:
        linhas.append("Ainda não há trades fechados registrados.")
        return "\n".join(linhas)
    linhas.append("Últimos %d fechados:" % min(int(n), len(historico)))
    for t in _ordenar_historico(historico)[-int(n):][::-1]:
        linhas.append(_linha_trade(t))
    return "\n".join(linhas)


def formatar_regras(regras, min_n=12, sombra_n=6):
    """Regras aprendidas (ativas, sombra, reforcos, descartadas).

    ``regras`` e o dict {id: regra} de ``ler_regras_b2`` /
    ``_regras_carregar``. None = "nao consegui ler"; {} = "ainda
    nao ha regras". Mesma ordem e tom do ``_texto_regras`` do bot.
    """
    if regras is None:
        return ("❌ Não consegui ler as regras aprendidas agora. "
                "Tente de novo em instantes.")
    if not regras:
        return ("🧠 Ainda não há regras aprendidas (preciso de pelo menos "
                "%d trades fechados por condição)." % int(min_n))
    ordem = {"ativa": 0, "sombra": 1, "reforco": 2, "descartada": 3}
    ordenadas = sorted(regras.values(),
                       key=lambda r: ordem.get(r.get("estado"), 9)
                       if isinstance(r, dict) else 9)
    linhas = ["🧠 Regras aprendidas:"]
    for r in ordenadas:
        if not isinstance(r, dict):
            continue
        desc = r.get("desc") or "?"
        soma = _num(r.get("soma_base")) or 0.0
        n_base = r.get("n_base", "?")
        wr = _num(r.get("wr_base"))
        acerto = ("%.0f%%" % (wr * 100)) if wr is not None else "?"
        base = ("%s | histórico %+.2f USDT em %s trades (acerto %s)"
                % (desc, soma, n_base, acerto))
        estado = r.get("estado")
        if estado == "ativa":
            vence = 0
            valida_ate = _num(r.get("valida_ate"))
            if valida_ate:
                vence = max(0, int((valida_ate - time.time()) / 86400))
            linhas.append("✅ ATIVA (%d bloqueios, revalida em %dd): %s"
                         % (int(r.get("bloqueios") or 0), vence, base))
        elif estado == "sombra":
            linhas.append("🧪 sombra %s/%d (%+.2f USDT): %s"
                         % (r.get("sombra_n", 0), int(sombra_n),
                            _num(r.get("sombra_soma")) or 0.0, base))
        elif estado == "reforco":
            linhas.append("💪 reforço (%+.2f USDT em %s trades, acerto %s): %s — não barra entrada"
                         % (soma, n_base, acerto, base))
        else:
            linhas.append("🗑️ descartada: %s" % base)
    return "\n".join(linhas)[:3800]


def formatar_motivos(bloqueios_txt, ultimo_sinal):
    """Por que nao entrou (ultima hora, ao vivo no bot).

    ``bloqueios_txt`` e a string de ``_linha_bloqueios`` ("" quando nao
    ha eventos); ``ultimo_sinal`` e o dict de ``_ultimo_sinal_info``.
    Os dois vazios significam "sem registros na ultima hora" -- e a
    resposta diz isso, em vez de inventar um motivo.
    """
    linhas = ["🚧 Por que não entrou — agora (%s BRT):"
             % formatar_hora_brt(time.time())]
    if bloqueios_txt:
        linhas.append(bloqueios_txt.strip())
    if isinstance(ultimo_sinal, dict) and ultimo_sinal:
        resumo = ultimo_sinal.get("resumo") or ""
        detalhe = ultimo_sinal.get("detalhe") or ""
        motivo = ultimo_sinal.get("motivo") or ""
        ultimo = "🧭 Último ciclo: %s" % resumo if resumo else ""
        if detalhe:
            ultimo += " [%s]" % detalhe
        if ultimo:
            linhas.append(ultimo)
        if motivo:
            linhas.append("📝 Motivo: %s" % motivo)
    if len(linhas) == 1:
        linhas.append("Sem bloqueios registrados na última hora — ou o bot "
                     "acabou de iniciar, ou a última varredura entrou em "
                     "trade. Pergunte de novo após a próxima varredura.")
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Snapshot canonico (mesmo formato ao vivo e no B2)
# ---------------------------------------------------------------------------

def _snapshot_vazio(fonte, agora, max_trades_dia=8, max_trades_hora=2):
    return {
        "fonte": fonte,
        "ts": agora,
        "saldo": None,
        "pnl_aberto": None,
        "disponivel": None,
        "ganhos_realizados": None,
        "perdas_realizadas": None,
        "taxas_e_funding": None,
        "liquido_24h": None,
        "binance_ok": False,
        "posicoes": None,
        "posicoes_txt": None,
        "trades_hoje": None,
        "entradas_24h": None,
        "entradas_1h": None,
        "fechados_24h": None,
        "liquido_fechados_24h": None,
        "ultimos_trades": [],
        "historico_ok": False,
        "historico_erro": None,
        "regras": None,
        "regras_ok": False,
        "regras_erro": None,
        "bloqueios_1h": "",
        "ultimo_sinal": None,
        "estado": None,
        "estado_ok": False,
        "lote": None,
        "licoes": None,
        "ultimo_trade_ts": None,
        "max_trades_dia": max_trades_dia,
        "max_trades_hora": max_trades_hora,
    }


def _preencher_historico(snap, historico, agora):
    """Preenche os campos de historico do snapshot a partir da lista."""
    if not isinstance(historico, list):
        return
    hist = _ordenar_historico(historico)
    snap["ultimos_trades"] = hist[-200:]
    snap["historico_ok"] = True
    snap["historico_erro"] = None
    fechados = [t for t in hist if _eh_ts_24h(t.get("saida_ts"), agora)]
    snap["fechados_24h"] = len(fechados)
    snap["liquido_fechados_24h"] = sum(_num(t.get("liquido")) or 0.0
                                       for t in fechados)

    # Dia civil (-03), ao lado da janela movel de 24h (que continua
    # existindo). "Hoje" do chat e o dia civil — e o que o painel mostra.
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    _hoje = (_dt.fromtimestamp(agora, tz=_tz.utc) - _td(hours=3)).date()
    _fech_hoje = [t for t in hist
                  if (_dt.fromtimestamp(_num(t.get("saida_ts")) or 0,
                                        tz=_tz.utc) - _td(hours=3)).date()
                  == _hoje] if hist else []
    snap["fechados_hoje_civil"] = len(_fech_hoje)
    snap["liquido_hoje_civil"] = sum(_num(t.get("liquido")) or 0.0
                                     for t in _fech_hoje)
    if hist:
        snap["ultimo_trade_ts"] = _num(hist[-1].get("saida_ts"))


def _preencher_entradas(snap, estado, agora):
    """Preenche entradas_24h/1h a partir de entradas_ts do estado."""
    if not isinstance(estado, dict):
        return
    snap["estado"] = estado
    snap["estado_ok"] = True
    try:
        tss = [float(t) for t in (estado.get("entradas_ts") or [])]
    except (TypeError, ValueError):
        tss = []
    snap["entradas_24h"] = sum(1 for t in tss if agora - t < JANELA_24H_SEG)
    snap["entradas_1h"] = sum(1 for t in tss if agora - t < 3600)


def coletar_snapshot_live(consultar_resultados=None, posicoes_abertas=None,
                          texto_posicoes=None, hist_carregar=None,
                          hist_espelho=None, regras_carregar=None,
                          linha_bloqueios=None, ultimo_sinal_info=None,
                          carregar_estado=None, agora=None,
                          max_trades_dia=8, max_trades_hora=2):
    """Snapshot ao vivo (SO para o bot; recebe os leitores injetados).

    Cada leitor e chamado com protecao: falha vira "nao sei" no campo
    correspondente, nunca excecao e nunca zero inventado. ``texto_posicoes``
    e um callable ``fn(res) -> str`` (o ``_texto_posicoes_degraus`` do
    bot); ``hist_espelho`` e o leitor do espelho B2 do historico, usado
    so quando o historico local vem vazio, para distinguir "sem trades"
    de "B2 sem resposta".
    """
    agora = agora if agora is not None else time.time()
    snap = _snapshot_vazio("live", agora, max_trades_dia, max_trades_hora)

    res = _chamar(consultar_resultados)
    if isinstance(res, dict):
        snap["binance_ok"] = True
        snap["saldo"] = _num(res.get("saldo"))
        snap["pnl_aberto"] = _num(res.get("pnl_aberto"))
        snap["ganhos_realizados"] = _num(res.get("ganhos_realizados"))
        snap["perdas_realizadas"] = _num(res.get("perdas_realizadas"))
        snap["taxas_e_funding"] = _num(res.get("taxas_e_funding"))
        if None not in (snap["ganhos_realizados"], snap["perdas_realizadas"],
                        snap["taxas_e_funding"]):
            snap["liquido_24h"] = (snap["ganhos_realizados"]
                                   + snap["perdas_realizadas"]
                                   + snap["taxas_e_funding"])
        if texto_posicoes is not None:
            snap["posicoes_txt"] = _chamar(texto_posicoes, res)

    pos = _chamar(posicoes_abertas)
    if isinstance(pos, list):
        snap["posicoes"] = pos

    hist = _chamar(hist_carregar)
    if isinstance(hist, list) and hist:
        _preencher_historico(snap, hist, agora)
    elif isinstance(hist, list):
        # Historico local vazio: confirma no espelho B2 antes de dizer
        # "sem trades" -- espelho sem resposta significa "nao sei".
        espelho = _chamar(hist_espelho) if hist_espelho is not None else []
        if isinstance(espelho, list) and espelho:
            _preencher_historico(snap, espelho, agora)
        elif espelho is None and hist_espelho is not None:
            snap["historico_ok"] = False
            snap["historico_erro"] = "espelho_sem_resposta"
        else:
            _preencher_historico(snap, hist, agora)
    else:
        snap["historico_ok"] = False
        snap["historico_erro"] = "sem_resposta"

    regras = _chamar(regras_carregar)
    if isinstance(regras, dict) and isinstance(regras.get("regras"), dict):
        snap["regras"] = regras["regras"]
        snap["regras_ok"] = True
    elif regras is not None:
        snap["regras_erro"] = "formato"
    else:
        snap["regras_erro"] = "sem_resposta"

    bloqueios = _chamar(linha_bloqueios)
    if isinstance(bloqueios, str):
        snap["bloqueios_1h"] = bloqueios
    if isinstance(ultimo_sinal_info, dict):
        snap["ultimo_sinal"] = dict(ultimo_sinal_info)

    _preencher_entradas(snap, _chamar(carregar_estado), agora)
    if snap["entradas_24h"] is not None:
        snap["trades_hoje"] = snap["entradas_24h"]
    return snap


def coletar_snapshot_b2(b2_get, agora=None, max_trades_dia=8, max_trades_hora=2):
    """Snapshot a partir do B2 (SO para o app).

    Saldo existe no B2 desde a E-B11 (``saldo_usdt``/``saldo_ts`` em
    estado_trade.json, escrito pelo bot a cada ciclo); posicoes abertas
    e motivos da ultima hora NAO existem neste snapshot e ficam None:
    quem formata diz isso explicitamente. O snapshot carrega a hora da
    leitura (``ts``) e o ultimo trade fechado, para a resposta mostrar
    o frescor dos dados.
    """
    agora = agora if agora is not None else time.time()
    snap = _snapshot_vazio("b2", agora, max_trades_dia, max_trades_hora)

    hist, hist_erro = ler_historico_b2(b2_get)
    if hist is not None:
        _preencher_historico(snap, hist, agora)
    else:
        snap["historico_ok"] = False
        snap["historico_erro"] = hist_erro

    regras, regras_erro = ler_regras_b2(b2_get)
    if regras is not None:
        snap["regras"] = regras
        snap["regras_ok"] = True
    else:
        snap["regras_erro"] = regras_erro

    estado, _estado_erro = ler_estado_b2(b2_get)
    _preencher_entradas(snap, estado, agora)

    lote, _lote_erro = ler_lote_b2(b2_get)
    if isinstance(lote, dict):
        snap["lote"] = lote
    licoes, _licoes_erro = ler_licoes_b2(b2_get)
    if isinstance(licoes, dict):
        snap["licoes"] = licoes

    if snap["fechados_24h"] is not None:
        snap["trades_hoje"] = snap["fechados_24h"]
    return snap


# ---------------------------------------------------------------------------
# Respostas do app (B2): honestas sobre o que o B2 nao tem
# ---------------------------------------------------------------------------

def _linha_saldo_b2(snap):
    """Linha do saldo no rodape/resumo B2 (E-B11): o ultimo saldo SALVO
    no B2, com a hora — ou a honestidade sobre por que nao ha saldo.

    ``saldo_usdt``/``saldo_ts`` vivem em estado_trade.json (o bot
    escreve a cada ciclo, sem PUT novo). Sem estado lido -> "nao
    consegui ler"; estado lido sem saldo -> "nenhum saldo salvo ainda".
    """
    estado = snap.get("estado") if isinstance(snap.get("estado"), dict) else None
    saldo = _num(estado.get("saldo_usdt")) if estado else None
    if saldo is not None:
        quando = formatar_hora_brt(_num(estado.get("saldo_ts")))
        return ("💰 Último saldo salvo no B2: %.2f USDT (às %s)."
                % (saldo, quando))
    if snap.get("estado_ok") is False and estado is None:
        return "💰 Saldo: não consegui ler o estado no B2."
    return ("⚠️ Saldo ao vivo só no Telegram — nenhum saldo salvo "
            "no B2 ainda.")


def formatar_rodape_b2(snapshot, com_saldo=True):
    """Rodape de frescor: hora da leitura + ultimo trade + saldo salvo.

    Nunca afirma "nenhum trade fechado" quando a leitura do historico
    falhou (``historico_ok`` False): nesse caso diz que nao conseguiu
    ler — era essa a contradicao do Q5 ("nao consegui ler" no texto e
    "nenhum trade fechado ainda" no rodape). ``com_saldo=False`` omite
    a linha do saldo (para quem ja a mostra no corpo da resposta).
    """
    snap = snapshot or {}
    lido = formatar_hora_brt(snap.get("ts"))
    ultimo = snap.get("ultimo_trade_ts")
    linha_saldo = ("\n%s" % _linha_saldo_b2(snap)) if com_saldo else ""
    if not snap.get("historico_ok"):
        return ("📅 Leitura do B2 às %s (BRT) • histórico de trades: "
                "não consegui ler.%s" % (lido, linha_saldo))
    if ultimo:
        return ("📅 Lido do B2 às %s (BRT) • último trade fechado em %s.%s"
                % (lido, formatar_dt_brt(ultimo), linha_saldo))
    return ("📅 Lido do B2 às %s (BRT) • nenhum trade fechado ainda.%s"
            % (lido, linha_saldo))


def formatar_saldo_b2(snapshot):
    """Saldo no app (E-B11): o ultimo saldo SALVO no B2
    (``saldo_usdt``/``saldo_ts`` em estado_trade.json, escrito pelo bot
    a cada ciclo) — ou a honestidade sobre por que nao ha saldo. Mostra
    tambem o resultado dos fechados das ultimas 24h que o B2 prova."""
    snap = snapshot or {}
    linhas = [_linha_saldo_b2(snap)]
    if snap.get("historico_ok"):
        fechados = snap.get("fechados_24h") or 0
        liquido = snap.get("liquido_fechados_24h")
        texto_liq = ("%+.4f USDT" % liquido) if liquido is not None else "?"
        linhas.append("📊 Pelos trades fechados salvos no B2 (últimas 24h): "
                     "%d fechados, líquido %s." % (fechados, texto_liq))
    else:
        linhas.append("❌ Não consegui ler o histórico de trades no B2 agora, "
                     "então nem o resultado das últimas 24h eu sei.")
    linhas.append("")
    linhas.append(formatar_rodape_b2(snap, com_saldo=False))
    return "\n".join(linhas)


def _entradas_abertas_estado(estado):
    """Entradas registradas no estado (sugestao de posicao aberta).

    As chaves sao ``entrada_lado``/``entrada_preco``/``entrada_ts``
    para o simbolo principal e ``...@SIMBOLO`` para os demais. So
    prova que uma entrada foi registrada -- nao prova que a posicao
    ainda esta aberta.
    """
    if not isinstance(estado, dict):
        return []
    achadas = []
    for chave in list(estado.keys()):
        m = re.match(r"^entrada_lado(?:@([A-Z0-9]+))?$", str(chave))
        if not m:
            continue
        simbolo = m.group(1) or "BTCUSDT"
        sufixo = "@" + simbolo if m.group(1) else ""
        lado = estado.get("entrada_lado" + sufixo)
        preco = _num(estado.get("entrada_preco" + sufixo))
        ts = _num(estado.get("entrada_ts" + sufixo))
        if lado:
            achadas.append((simbolo, str(lado), preco, ts))
    return achadas


def formatar_posicoes_b2(snapshot):
    """Posicoes no app: nao existem no B2 -- diz isso e mostra a
    entrada registrada no ultimo estado salvo, como sugestao (nao
    como certeza)."""
    snap = snapshot or {}
    linhas = ["📌 Posições abertas ao vivo: só no Telegram — aqui vejo só "
             "o último estado salvo no B2."]
    entradas = _entradas_abertas_estado(snap.get("estado"))
    if entradas:
        for simbolo, lado, preco, ts in entradas:
            detalhe = " @ %.4f" % preco if preco else ""
            quando = formatar_dt_brt(ts) if ts else "data ?"
            linhas.append("• Último estado salvo indica uma entrada em %s %s%s "
                         "(registrada em %s), mas não dá pra confirmar se "
                         "ainda está aberta." % (simbolo, lado, detalhe, quando))
    else:
        linhas.append("• O último estado salvo não indica nenhuma entrada "
                     "em aberto.")
    linhas.append("")
    linhas.append(formatar_rodape_b2(snap))
    return "\n".join(linhas)


def formatar_motivos_b2(snapshot):
    """Motivos de nao-entrada no app: so existem na memoria do bot.

    Mostra as regras ativas (que barram entradas quando casam) como o
    unico dado de bloqueio que o B2 prova.
    """
    snap = snapshot or {}
    linhas = ["🚧 Por que não entrou (última hora): só o bot ao vivo tem "
             "esse dado — ele vive na memória do Telegram e não é salvo "
             "no B2."]
    regras = snap.get("regras") if snap.get("regras_ok") else None
    if regras:
        ativas = [r for r in regras.values()
                  if isinstance(r, dict) and r.get("estado") == "ativa"]
        if ativas:
            linhas.append("🧠 Regras ativas agora (%d) — elas barram a "
                         "entrada quando casam:" % len(ativas))
            for r in ativas:
                linhas.append("• %s (%d bloqueios)"
                             % (r.get("desc") or "?",
                                int(r.get("bloqueios") or 0)))
        else:
            linhas.append("🧠 Nenhuma regra ativa no momento — nenhuma "
                         "condição aprendida está barrando entradas.")
    elif snap.get("regras_ok"):
        linhas.append("🧠 Ainda não há regras aprendidas no B2 — nenhuma "
                     "condição aprendida está barrando entradas.")
    elif snap.get("regras_erro"):
        linhas.append("❌ Não consegui ler as regras no B2 agora.")
    linhas.append("")
    linhas.append(formatar_rodape_b2(snap))
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Resumo unico + despachante por snapshot
# ---------------------------------------------------------------------------

def formatar_resumo_trader(snapshot):
    """Resumo unico: saldo + 24h + posicoes + trades do dia + regras.

    Funciona para as duas fontes: ao vivo traz os numeros do momento;
    no B2 traz o ultimo estado salvo e o aviso de frescor.
    """
    snap = snapshot or {}
    agora = snap.get("ts") or time.time()
    fonte_b2 = snap.get("fonte") == "b2"
    titulo = ("📈 Resumo do trader — dados do B2 (lido às %s BRT)"
              % formatar_hora_brt(agora) if fonte_b2
              else "📈 Resumo do trader — agora (%s BRT)"
              % formatar_hora_brt(agora))
    linhas = [titulo]
    if fonte_b2:
        linhas.append(_linha_saldo_b2(snap))
    elif snap.get("binance_ok"):
        saldo = _num(snap.get("saldo"))
        linhas.append("💰 Saldo Demo: %s USDT"
                     % ("%.2f" % saldo if saldo is not None else "indisponível"))
        pnl = _num(snap.get("pnl_aberto"))
        if pnl is not None:
            linhas[-1] += " | PnL aberto %+.4f USDT" % pnl
    else:
        linhas.append("💰 Saldo: não consegui ler a Binance Demo agora.")
    liquido = _num(snap.get("liquido_24h"))
    if liquido is not None:
        linhas.append("📊 Últimas 24h: líquido realizado %+.4f USDT "
                     "(ganhos %+.4f / perdas %+.4f / taxas e funding %+.4f)"
                     % (liquido,
                        _num(snap.get("ganhos_realizados")) or 0.0,
                        _num(snap.get("perdas_realizadas")) or 0.0,
                        _num(snap.get("taxas_e_funding")) or 0.0))
    elif snap.get("historico_ok"):
        linhas.append("📊 Últimas 24h (fechados no B2): %d trades, líquido %+.4f USDT"
                     % (snap.get("fechados_24h") or 0,
                        _num(snap.get("liquido_fechados_24h")) or 0.0))
    if fonte_b2:
        linhas.append("📌 Posições abertas ao vivo: só no Telegram.")
    elif snap.get("posicoes_txt"):
        linhas.append("📌 Posições abertas: %s" % snap["posicoes_txt"])
    elif snap.get("posicoes") is not None:
        linhas.append(formatar_posicoes(snap["posicoes"]))
    else:
        linhas.append("📌 Posições abertas: não consegui ler a Binance agora.")
    entradas = snap.get("entradas_24h")
    fechados = snap.get("fechados_24h")
    if entradas is not None:
        # Sem teto de contagem (grupo decide): só a contagem; o "/dia" e
        # "/hora" antigos (8/2) não limitam mais nada.
        linhas.append("🔢 Trades (24h): %d entradas (sem teto de contagem — decide o grupo)%s"
                     % (entradas,
                        (" | %d fechados" % fechados)
                        if fechados is not None else ""))
    elif fechados is not None:
        linhas.append("🔢 Trades (24h): %d fechados" % fechados)
    if snap.get("ultimo_trade_ts"):
        linhas.append("🕐 Último trade fechado: %s"
                     % formatar_dt_brt(snap["ultimo_trade_ts"]))
    regras = snap.get("regras") if snap.get("regras_ok") else None
    if regras:
        ativas = sum(1 for r in regras.values()
                     if isinstance(r, dict) and r.get("estado") == "ativa")
        sombra = sum(1 for r in regras.values()
                     if isinstance(r, dict) and r.get("estado") == "sombra")
        reforcos = sum(1 for r in regras.values()
                       if isinstance(r, dict) and r.get("estado") == "reforco")
        linhas.append("🧠 Regras: %d ativas, %d em sombra, %d reforços"
                     % (ativas, sombra, reforcos))
    elif snap.get("regras_erro"):
        linhas.append("🧠 Regras: não consegui ler no B2 agora.")
    else:
        linhas.append("🧠 Regras: ainda nenhuma aprendida.")
    lote = snap.get("lote")
    if isinstance(lote, dict) and lote.get("trades") is not None:
        linhas.append("🎯 Lote atual (meta +10 USDT): nº %s, lucro líquido "
                     "%+.4f USDT em %d trades"
                     % (lote.get("lote_numero", "?"),
                        _num(lote.get("lucro_liquido_lote_atual")) or 0.0,
                        len(lote.get("trades") or [])))
    if fonte_b2:
        linhas.append("🚧 Motivos de não-entrada (última hora): só ao vivo "
                     "no Telegram.")
        linhas.append("")
        linhas.append(formatar_rodape_b2(snap, com_saldo=False))
    else:
        bloqueios = snap.get("bloqueios_1h") or ""
        if bloqueios:
            linhas.append(bloqueios.strip())
        ultimo = snap.get("ultimo_sinal")
        if isinstance(ultimo, dict) and ultimo.get("motivo"):
            linhas.append("📝 Último ciclo: %s" % ultimo["motivo"])
    return "\n".join(linhas)


def responder_snapshot(snapshot, acao):
    """Despachante unico por snapshot (ao vivo ou B2).

    So conhece as 6 acoes de leitura de :data:`ACOES_LEITURA`.
    Qualquer outra acao devolve "nao entendi" -- sem fallback para
    execucao. Nunca levanta: snapshot None vira mensagem honesta.
    """
    acao = (acao or "").strip().lower()
    if acao not in ACOES_LEITURA:
        return ("Não entendi o comando do trader. "
                "Tente `zeus ajuda` para ver os comandos.")
    snap = snapshot if isinstance(snapshot, dict) else {}
    fonte_b2 = snap.get("fonte") == "b2"
    if acao == "saldo":
        if fonte_b2:
            return formatar_saldo_b2(snap)
        if not snap.get("binance_ok"):
            return formatar_saldo(None)
        return formatar_saldo({
            "saldo": snap.get("saldo"),
            "pnl_aberto": snap.get("pnl_aberto"),
            "disponivel": snap.get("disponivel"),
        })
    if acao == "posicoes":
        if fonte_b2:
            return formatar_posicoes_b2(snap)
        if snap.get("posicoes_txt"):
            return ("📌 Posições abertas (agora %s BRT):\n%s"
                    % (formatar_hora_brt(snap.get("ts")), snap["posicoes_txt"]))
        return formatar_posicoes(snap.get("posicoes"))
    if acao == "trades":
        hist = snap.get("ultimos_trades") if snap.get("historico_ok") else None
        texto = formatar_trades(
            hist, agora=snap.get("ts"),
            entradas_24h=snap.get("entradas_24h"),
            entradas_1h=snap.get("entradas_1h"),
            max_trades_dia=snap.get("max_trades_dia", 8),
            max_trades_hora=snap.get("max_trades_hora", 2))
        if snap.get("fechados_hoje_civil") is not None:
            # Dia civil (E-11) ao lado da janela movel de 24h: os dois
            # numeros vem do snap, sem tocar na assinatura de
            # formatar_trades (alternativa segura de E-12).
            _linha_hoje = ("• Hoje (dia civil): %d fechados, líquido %+.4f USDT"
                           % (snap["fechados_hoje_civil"],
                              snap["liquido_hoje_civil"]))
            if "\n" in texto:
                _primeira, _resto = texto.split("\n", 1)
                texto = _primeira + "\n" + _linha_hoje + "\n" + _resto
            else:
                texto = texto + "\n" + _linha_hoje
        if fonte_b2:
            texto += "\n\n" + formatar_rodape_b2(snap)
        return texto
    if acao == "regras":
        regras = snap.get("regras") if snap.get("regras_ok") else None
        texto = formatar_regras(regras)
        if fonte_b2:
            texto += "\n\n" + formatar_rodape_b2(snap)
        return texto
    if acao == "motivos":
        if fonte_b2:
            return formatar_motivos_b2(snap)
        return formatar_motivos(snap.get("bloqueios_1h") or "",
                                snap.get("ultimo_sinal"))
    return formatar_resumo_trader(snap)


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_trader_estado.py)
# ---------------------------------------------------------------------------

def _b2_fake(arquivos):
    """b2_get falso a partir de um dict {chave: objeto} (para testes)."""
    def _get(chave):
        valor = arquivos.get(chave)
        if valor is None:
            return None
        return json.dumps(valor, ensure_ascii=False).encode("utf-8")
    return _get


_AUTOTESTE_HISTORICO = [
    {"id": "BTCUSDT-1", "simbolo": "BTCUSDT", "lado": "LONG",
     "entrada_preco": 90000.0, "saida_preco": 90100.0,
     "entrada_ts": 1765000000.0, "saida_ts": 1765100000.0,
     "motivo_saida": "STOP_LOSS", "liquido": -1.5},
    {"id": "ETHUSDT-2", "simbolo": "ETHUSDT", "lado": "SHORT",
     "entrada_preco": 3000.0, "saida_preco": 2990.0,
     "entrada_ts": 1765101000.0, "saida_ts": 1765102000.0,
     "motivo_saida": "STEP_TRAILING_TP", "liquido": 2.25},
]

_AUTOTESTE_REGRAS = {
    "par=BTCUSDT & lado=LONG": {
        "id": "par=BTCUSDT & lado=LONG", "desc": "BTCUSDT + LONG",
        "estado": "ativa", "n_base": 12, "media_base": -0.2,
        "wr_base": 0.25, "soma_base": -2.4, "bloqueios": 3,
        "valida_ate": 1766000000.0},
    "hora=UTC 06-12h": {
        "id": "hora=UTC 06-12h", "desc": "hora UTC 06-12h",
        "estado": "sombra", "n_base": 12, "media_base": -0.3,
        "wr_base": 0.3, "soma_base": -3.6,
        "sombra_n": 2, "sombra_soma": -0.5},
}


def _autoteste():
    """Roda o autoteste interno (so com dados falsos) e devolve 0/1."""
    agora = 1765103000.0  # 07/12/2026 ~09:43 BRT
    falhas = []
    total = [0]

    def _ok(nome, condicao, detalhe=""):
        total[0] += 1
        print("[%s] %s%s" % ("PASS" if condicao else "FAIL", nome,
                             (" -- " + detalhe) if detalhe and not condicao else ""))
        if not condicao:
            falhas.append(nome)

    print("Autoteste de zeus_trader_estado.py")
    print("-" * 70)

    # -- Leitores B2 --
    b2 = _b2_fake({CHAVE_HISTORICO: _AUTOTESTE_HISTORICO,
                   CHAVE_REGRAS: {"regras": _AUTOTESTE_REGRAS},
                   CHAVE_ESTADO: {"entradas_ts": [agora - 3600, agora - 90000]},
                   CHAVE_LOTE: {"lote_numero": 2, "lucro_liquido_lote_atual": 3.5,
                                "trades": [{"liquido": 1.0}]}})
    hist, erro = ler_historico_b2(b2)
    _ok("ler_historico_b2 ordena e devolve lista",
        erro is None and len(hist) == 2 and hist[-1]["id"] == "ETHUSDT-2")
    hist_none, erro_none = ler_historico_b2(_b2_fake({}))
    _ok("ler_historico_b2 sem resposta -> (None, sem_resposta)",
        hist_none is None and erro_none == "sem_resposta")
    hist_bad, erro_bad = ler_historico_b2(lambda c: b"{nao json")
    _ok("ler_historico_b2 JSON invalido -> (None, invalido)",
        hist_bad is None and erro_bad == "invalido")
    hist_fmt, erro_fmt = ler_historico_b2(_b2_fake({CHAVE_HISTORICO: {"a": 1}}))
    _ok("ler_historico_b2 formato errado -> (None, formato)",
        hist_fmt is None and erro_fmt == "formato")
    regras, erro_r = ler_regras_b2(b2)
    _ok("ler_regras_b2 devolve dict de regras",
        erro_r is None and len(regras) == 2)

    # -- Chave ausente (FileNotFoundError) != erro real --
    def _b2_ausente(chave):
        raise FileNotFoundError("Arquivo nao encontrado no cofre B2.")
    hist_aus, erro_aus = ler_historico_b2(_b2_ausente)
    _ok("ler_historico_b2 chave ausente -> ([], None)",
        hist_aus == [] and erro_aus is None)
    regras_aus, erro_ra = ler_regras_b2(_b2_ausente)
    _ok("ler_regras_b2 chave ausente -> ({}, None)",
        regras_aus == {} and erro_ra is None)
    estado_aus, erro_ea = ler_estado_b2(_b2_ausente)
    _ok("ler_estado_b2 chave ausente -> ({}, None)",
        estado_aus == {} and erro_ea is None)
    lote_aus, erro_la = ler_lote_b2(_b2_ausente)
    licoes_aus, erro_li = ler_licoes_b2(_b2_ausente)
    _ok("ler_lote_b2/ler_licoes_b2 chave ausente -> ({}, None)",
        lote_aus == {} and erro_la is None
        and licoes_aus == {} and erro_li is None)

    def _b2_erro(chave):
        raise RuntimeError("rede caiu")
    hist_err, erro_err = ler_historico_b2(_b2_erro)
    _ok("ler_historico_b2 erro real -> (None, sem_resposta)",
        hist_err is None and erro_err == "sem_resposta")
    regras_err, erro_re = ler_regras_b2(_b2_erro)
    _ok("ler_regras_b2 erro real -> (None, sem_resposta)",
        regras_err is None and erro_re == "sem_resposta")
    hist_vazia, erro_vazia = ler_historico_b2(_b2_fake({CHAVE_HISTORICO: []}))
    _ok("ler_historico_b2 lista vazia valida -> ([], None)",
        hist_vazia == [] and erro_vazia is None)

    # -- Formatadores honestos --
    _ok("formatar_saldo(None) diz que nao conseguiu ler",
        "Não consegui ler" in formatar_saldo(None))
    _ok("formatar_saldo com numeros mostra saldo e PnL",
        "4680.46" in formatar_saldo({"saldo": 4680.46, "pnl_aberto": 1.25}))
    _ok("formatar_posicoes(None) diz que nao conseguiu ler",
        "Não consegui ler" in formatar_posicoes(None))
    _ok("formatar_posicoes([]) diz que nao ha posicao",
        "Nenhuma posição aberta" in formatar_posicoes([]))
    _ok("formatar_posicoes(dict) mostra lado e PnL",
        "BTCUSDT LONG" in formatar_posicoes(
            [{"simbolo": "BTCUSDT", "qtd": 0.01, "entrada": 90000.0,
              "pnl_nr": 0.5}]))
    _ok("formatar_trades(None) diz que nao conseguiu ler",
        "Não consegui ler" in formatar_trades(None))
    _ok("formatar_trades([]) diz que nao ha trades",
        "Ainda não há trades" in formatar_trades([]))
    txt_trades = formatar_trades(_AUTOTESTE_HISTORICO, agora=agora,
                                 entradas_24h=1, entradas_1h=1)
    _ok("formatar_trades mostra ultimos e janela de 24h",
        "ETHUSDT SHORT" in txt_trades and "últimas 24h" in txt_trades
        and "(sem teto — decide o grupo)" in txt_trades and "STOP_LOSS" in txt_trades)
    _ok("formatar_regras(None) diz que nao conseguiu ler",
        "Não consegui ler" in formatar_regras(None))
    _ok("formatar_regras({}) diz que ainda nao ha regras",
        "Ainda não há regras" in formatar_regras({}))
    txt_regras = formatar_regras(_AUTOTESTE_REGRAS)
    _ok("formatar_regras mostra ATIVA e sombra",
        "ATIVA (3 bloqueios" in txt_regras and "sombra 2/6" in txt_regras)
    _ok("formatar_motivos vazio diz que nao ha registros",
        "Sem bloqueios registrados" in formatar_motivos("", {}))
    txt_mot = formatar_motivos(
        "\n🚧 Por que não entrou (última hora): contra a EMA200 de 1h 72%",
        {"resumo": "LONG 2 | SHORT 1", "motivo": "score neutro"})
    _ok("formatar_motivos mostra bloqueios e ultimo ciclo",
        "EMA200" in txt_mot and "score neutro" in txt_mot)

    # -- Snapshot B2 (janela de 24h) --
    snap_b2 = coletar_snapshot_b2(b2, agora=agora)
    _ok("snapshot_b2: fonte b2, fechados 24h = 2, ultimo trade certo",
        snap_b2["fonte"] == "b2" and snap_b2["fechados_24h"] == 2
        and snap_b2["ultimo_trade_ts"] == 1765102000.0)
    _ok("snapshot_b2: entradas_24h = 1 (a de 25h atras fica fora)",
        snap_b2["entradas_24h"] == 1)
    _ok("snapshot_b2: saldo ao vivo None (o salvo vai em estado)",
        snap_b2["saldo"] is None and snap_b2["posicoes"] is None)
    resp_saldo_b2 = responder_snapshot(snap_b2, "saldo")
    _ok("responder_snapshot b2/saldo: avisa que saldo ao vivo e so no Telegram",
        "só no Telegram" in resp_saldo_b2 and "Lido do B2" in resp_saldo_b2)
    resp_mot_b2 = responder_snapshot(snap_b2, "motivos")
    _ok("responder_snapshot b2/motivos: avisa que motivos sao so ao vivo",
        "só o bot ao vivo" in resp_mot_b2 and "ATIVA" not in resp_mot_b2)
    resp_res_b2 = responder_snapshot(snap_b2, "resumo")
    _ok("responder_snapshot b2/resumo: traz fechados, regras e rodape",
        "2 fechados" in resp_res_b2 and "1 ativas" in resp_res_b2
        and "Lido do B2" in resp_res_b2)

    # -- Snapshot B2 com TODAS as chaves ausentes (0 trades: baseline) --
    snap_aus = coletar_snapshot_b2(_b2_ausente, agora=agora)
    _ok("snapshot_b2 ausente: historico_ok True, 0 fechados, regras_ok True",
        snap_aus["historico_ok"] is True and snap_aus["fechados_24h"] == 0
        and snap_aus["regras_ok"] is True and snap_aus["regras"] == {})
    _ok("snapshot_b2 ausente: entradas 0, estado_ok True, lote/licoes {}",
        snap_aus["entradas_24h"] == 0 and snap_aus["estado_ok"] is True
        and snap_aus["lote"] == {} and snap_aus["licoes"] == {})
    _ok("formatar_rodape_b2 sem trades: 'nenhum trade fechado ainda'",
        "nenhum trade fechado ainda" in formatar_rodape_b2(snap_aus)
        and "sem trades registrados" not in formatar_rodape_b2(snap_aus))
    _ok("responder_snapshot b2/trades ausente: 'Ainda nao ha trades'",
        "Ainda não há trades fechados registrados"
        in responder_snapshot(snap_aus, "trades")
        and "Não consegui ler" not in responder_snapshot(snap_aus, "trades"))
    _ok("responder_snapshot b2/regras ausente: 'Ainda nao ha regras'",
        "Ainda não há regras aprendidas"
        in responder_snapshot(snap_aus, "regras")
        and "Não consegui ler" not in responder_snapshot(snap_aus, "regras"))
    resp_mo_aus = responder_snapshot(snap_aus, "motivos")
    _ok("responder_snapshot b2/motivos ausente: sem erro, avisa ao vivo",
        "só o bot ao vivo" in resp_mo_aus
        and "Não consegui ler" not in resp_mo_aus
        and "Ainda não há regras aprendidas" in resp_mo_aus)
    resp_sa_aus = responder_snapshot(snap_aus, "saldo")
    _ok("responder_snapshot b2/saldo ausente: 0 fechados, sem erro",
        "0 fechados" in resp_sa_aus and "Não consegui ler" not in resp_sa_aus)
    resp_re_aus = responder_snapshot(snap_aus, "resumo")
    _ok("responder_snapshot b2/resumo ausente: 0 trades, sem erro",
        "0 trades" in resp_re_aus
        and "ainda nenhuma aprendida" in resp_re_aus
        and "Não consegui ler" not in resp_re_aus
        and "não consegui ler" not in resp_re_aus)

    # -- Erro real continua "nao consegui ler" --
    snap_erro = coletar_snapshot_b2(_b2_erro, agora=agora)
    _ok("snapshot_b2 erro real: historico_ok False, regras_ok False",
        snap_erro["historico_ok"] is False and snap_erro["regras_ok"] is False)
    _ok("responder_snapshot b2/trades erro real: 'Nao consegui ler'",
        "Não consegui ler" in responder_snapshot(snap_erro, "trades"))
    _ok("responder_snapshot b2/regras erro real: 'Nao consegui ler'",
        "Não consegui ler" in responder_snapshot(snap_erro, "regras"))

    # -- Regressao Q5: rodape nao pode contradizer o texto quando a
    # leitura do historico falhou ("nao consegui ler" + "nenhum trade
    # fechado ainda" na mesma resposta). --
    _ok("rodape erro real: diz que nao leu, nunca 'nenhum trade fechado'",
        "não consegui ler" in formatar_rodape_b2(snap_erro)
        and "nenhum trade fechado ainda" not in formatar_rodape_b2(snap_erro))
    _ok("responder_snapshot b2/trades erro real: sem 'nenhum trade fechado'",
        "Não consegui ler" in responder_snapshot(snap_erro, "trades")
        and "nenhum trade fechado ainda"
        not in responder_snapshot(snap_erro, "trades"))

    # -- Saldo salvo no B2 (E-B11): estado_trade.json com saldo_usdt /
    # saldo_ts responde com o ultimo saldo salvo e a hora; sem estado
    # lido, diz que nao conseguiu ler (nunca "saldo so no Telegram"
    # quando ha saldo salvo). --
    b2_saldo = _b2_fake({CHAVE_HISTORICO: _AUTOTESTE_HISTORICO,
                         CHAVE_REGRAS: {"regras": _AUTOTESTE_REGRAS},
                         CHAVE_ESTADO: {"entradas_ts": [agora - 3600],
                                        "saldo_usdt": 4684.79,
                                        "saldo_ts": agora},
                         CHAVE_LOTE: {"lote_numero": 2,
                                      "lucro_liquido_lote_atual": 3.5,
                                      "trades": [{"liquido": 1.0}]}})
    snap_saldo = coletar_snapshot_b2(b2_saldo, agora=agora)
    resp_saldo_ok = responder_snapshot(snap_saldo, "saldo")
    _ok("responder_snapshot b2/saldo com saldo salvo: mostra valor e hora",
        "4684.79" in resp_saldo_ok
        and "Último saldo salvo no B2" in resp_saldo_ok
        and "só no Telegram" not in resp_saldo_ok)

    def _b2_estado_erro(chave):
        if chave == CHAVE_ESTADO:
            raise RuntimeError("rede caiu")
        return b2(chave)
    snap_est_erro = coletar_snapshot_b2(_b2_estado_erro, agora=agora)
    _ok("responder_snapshot b2/saldo estado sem leitura: 'nao consegui ler o estado'",
        "não consegui ler o estado" in responder_snapshot(snap_est_erro, "saldo"))

    # -- Snapshot live (leitores injetados) --
    snap_live = coletar_snapshot_live(
        consultar_resultados=lambda: {
            "saldo": 4680.46, "pnl_aberto": 0.75,
            "ganhos_realizados": 35.81, "perdas_realizadas": -45.32,
            "taxas_e_funding": -24.54, "posicoes_abertas": []},
        posicoes_abertas=lambda: [],
        texto_posicoes=lambda res: "nenhuma",
        hist_carregar=lambda: list(_AUTOTESTE_HISTORICO),
        hist_espelho=lambda: None,
        regras_carregar=lambda: {"regras": _AUTOTESTE_REGRAS},
        linha_bloqueios=lambda: "\n🚧 Por que não entrou (última hora): score neutro 100%",
        ultimo_sinal_info={"resumo": "WAIT", "motivo": "score neutro"},
        carregar_estado=lambda: {"entradas_ts": [agora - 100]},
        agora=agora)
    _ok("snapshot_live: saldo, liquido 24h e trades_hoje",
        snap_live["saldo"] == 4680.46
        and abs(snap_live["liquido_24h"] - (-34.05)) < 1e-9
        and snap_live["trades_hoje"] == 1)
    _ok("snapshot_live: posicoes_txt e bloqueios vindos dos leitores",
        snap_live["posicoes_txt"] == "nenhuma"
        and "score neutro" in snap_live["bloqueios_1h"])
    resp_live = responder_snapshot(snap_live, "resumo")
    _ok("responder_snapshot live/resumo: traz saldo, liquido e regras",
        "4680.46" in resp_live and "-34.05" in resp_live
        and "1 ativas" in resp_live)
    _ok("responder_snapshot live/saldo: mostra saldo e PnL",
        "4680.46" in responder_snapshot(snap_live, "saldo"))
    _ok("responder_snapshot acao desconhecida -> nao entendi",
        "Não entendi" in responder_snapshot(snap_live, "comprar"))
    _ok("responder_snapshot(None) nao levanta",
        "Não consegui ler" in responder_snapshot(None, "saldo"))

    # -- Historico vazio + espelho sem resposta = "nao sei" --
    snap_vazio = coletar_snapshot_live(
        hist_carregar=lambda: [], hist_espelho=lambda: None, agora=agora)
    _ok("historico vazio + espelho sem resposta -> historico_ok False",
        snap_vazio["historico_ok"] is False
        and snap_vazio["historico_erro"] == "espelho_sem_resposta")
    snap_vazio2 = coletar_snapshot_live(
        hist_carregar=lambda: [], hist_espelho=lambda: [], agora=agora)
    _ok("historico vazio + espelho vazio -> historico_ok True (sem trades)",
        snap_vazio2["historico_ok"] is True
        and snap_vazio2["ultimos_trades"] == [])

    print("-" * 70)
    if not falhas:
        print("%d/%d passaram" % (total[0], total[0]))
    else:
        print("%d/%d passaram; falha(s): %s"
              % (total[0] - len(falhas), total[0], ", ".join(falhas)))
    return 0 if not falhas else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
