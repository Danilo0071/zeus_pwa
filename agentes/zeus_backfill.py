"""Backfill do historico de trades fechados (aprendizado acelerado).

Ensina com TODO o historico fechado que ja existe
(``memoria/historico_trades.json`` no B2): agrega por moeda/lado e por
bucket de score e semeia nos formatos que os agentes JA leem
(``desempenho_moedas``, ``licoes_trades.json``, poucos arquivos-resumo
em ``estudo_trade/``). Idempotente, com dry-run obrigatorio.

REGRAS DESTE MODULO:
- Todo acesso ao B2 chega por callables injetados (``b2_baixar`` /
  ``b2_salvar``, e opcionalmente ``b2_existe`` e o helper em lote
  ``registrar_resultados_moeda_lote`` de ``zeus_sentimento``) — o modulo
  NUNCA importa o bot e nunca acessa o B2 por conta propria.
- Nunca escreve ``decisoes_grupo`` / ``limiar_config`` / ``limiares[]`` /
  ``noticias`` / ``boatos`` / ``leque``; nunca reescreve arquivos
  ``acerto_/erro_`` existentes; nunca apaga nada.
- Regras de qualidade dos dados (RELATORIO §3.2): ``entrada_ts`` depois
  de ``saida_ts`` -> ``duracao_min=None`` + anomalia (o trade continua
  nas stats de PnL); ``motivo_saida`` que discorda do ``liquido`` -> vale
  o ``liquido`` (numerico); split de taxas ausente -> lump
  ``taxas_funding`` (ou ``taxas_usdt``); ``score=None`` -> fora dos
  buckets por score, dentro das stats por moeda/lado.
"""

import hashlib
import json
import time

HIST_B2 = "memoria/historico_trades.json"
ESTUDOS_CHAVE = "memoria/estudos_mercado.json"
LICOES_CHAVE = "memoria/licoes_trades.json"
MAX_RESUMOS = 8
MAX_LICOES_LISTA = 25
MAX_IDS_ESTADO = 200

_LADO_MAP = {"BUY": "BUY", "LONG": "BUY", "SELL": "SELL", "SHORT": "SELL"}


def normalizar_lado(lado):
    """(lado_normalizado, mapeado). BUY/LONG -> BUY, SELL/SHORT -> SELL."""
    up = (lado or "").strip().upper()
    if up in _LADO_MAP:
        return _LADO_MAP[up], up != _LADO_MAP[up]
    return up or "BUY", False


def _fnum(valor, padrao=None):
    try:
        if valor is None:
            return padrao
        return float(valor)
    except (TypeError, ValueError):
        return padrao


def _fint(valor, padrao=None):
    try:
        if valor is None:
            return padrao
        return int(valor)
    except (TypeError, ValueError):
        return padrao


def _ts_segundos(valor):
    """Normaliza um epoch p/ segundos (float|None, ambiguo).
    O espelho mistura unidades: segundos (#28), milissegundos (a maioria)
    e um valor de 12 digitos (#1, centissegundos — ou ms com o zero final
    perdido). Regra por magnitude: enquanto |ts| > 1e10, divide por 10.
    Ambiguo = 12 digitos (1e11 <= |ts| < 1e12): unidade incerta, vale a
    pena sinalizar. Nao corrige o trade — so interpreta a unidade para
    ordenar e datar; sem isso o #28 (segundos) ordenaria antes dos demais."""
    num = _fnum(valor)
    if num is None:
        return None, False
    ambiguo = 1e11 <= abs(num) < 1e12
    while abs(num) > 1e10:
        num /= 10.0
    return num, ambiguo


def _campo_taxa(trade, *nomes):
    """Primeiro valor nao-None entre os nomes (alias): o espelho vivo usa
    os nomes da whitelist do bot (``taxa_entrada_usdt``...); o arquivo de
    extracao usa os nomes curtos (``taxa_entrada``...). Ambos valem."""
    for nome in nomes:
        if trade.get(nome) is not None:
            return trade.get(nome)
    return None


def _taxas_do_trade(trade):
    """Taxas totais do trade: split quando existe, senao o lump
    ``taxas_funding`` (ou ``taxas_usdt``). Devolve (taxas, funding,
    tem_campo, nota). ``tem_campo`` = algum campo de taxas presente;
    sem nenhum campo, taxas = 0.0 (o split NAO e computavel — ver o
    resumo agregado em calcular_backfill). ``funding_usdt=None`` soma 0,
    com nota so quando algum outro campo de taxas existe."""
    chaves = ("taxas_funding", "taxas_usdt", "taxa_entrada_usdt", "taxa_entrada",
              "taxa_saida_usdt", "taxa_saida", "funding_usdt", "funding",
              "overshoot_usdt", "overshoot")
    tem_campo = any(trade.get(k) is not None for k in chaves)
    taxas = _fnum(_campo_taxa(trade, "taxas_funding", "taxas_usdt"))
    nota = None
    if taxas is None:
        te = _fnum(_campo_taxa(trade, "taxa_entrada_usdt", "taxa_entrada"), 0.0) or 0.0
        ts = _fnum(_campo_taxa(trade, "taxa_saida_usdt", "taxa_saida"), 0.0) or 0.0
        funding = _campo_taxa(trade, "funding_usdt", "funding")
        if funding is None:
            if tem_campo:
                nota = "funding_usdt ausente (somado como 0)"
            funding = 0.0
        else:
            funding = _fnum(funding, 0.0) or 0.0
        taxas = te + ts + funding
        if _campo_taxa(trade, "overshoot_usdt", "overshoot") is not None:
            taxas += _fnum(_campo_taxa(trade, "overshoot_usdt", "overshoot"), 0.0) or 0.0
    funding = _fnum(_campo_taxa(trade, "funding_usdt", "funding"))
    return taxas or 0.0, funding, tem_campo, nota


def _duracao_do_trade(entrada, saida, duracao_registrada):
    """(duracao_min, anomalia_ou_None) a partir de timestamps JA
    normalizados p/ segundos. entrada > saida -> duracao None + anomalia
    (trade mantido nas stats de PnL)."""
    if duracao_registrada is not None:
        d = _fnum(duracao_registrada)
        if entrada is not None and saida is not None and entrada > saida:
            return None, "entrada_ts depois de saida_ts"
        return d, None
    if entrada is not None and saida is not None:
        if entrada > saida:
            return None, "entrada_ts depois de saida_ts"
        return round((saida - entrada) / 60.0, 1), None
    return None, None


def _motivo_discorda(trade, liquido):
    """True se o texto de motivo_saida sugere ganho mas o liquido e <= 0
    (ou o inverso). O liquido vale para as stats; o motivo fica como
    registrado."""
    motivo = (trade.get("motivo_saida") or "").upper()
    if liquido is None:
        return False
    sugere_ganho = ("STEP_TRAILING_TP" in motivo or "BREAKEVEN_STOP" in motivo
                    or "ALVO" in motivo or "TAKE_PROFIT" in motivo or "TP" in motivo)
    sugere_perda = "STOP_LOSS" in motivo
    if sugere_ganho and not sugere_perda and liquido <= 0:
        return True
    if sugere_perda and not sugere_ganho and liquido > 0:
        return True
    return False


def _agregar(lista):
    """Agregados de uma lista de (liquido, taxas): n/vitorias/derrotas/
    pnl_total/media/winrate/melhor/pior/taxas_total/taxas_media."""
    if not lista:
        return {"n": 0, "vitorias": 0, "derrotas": 0, "pnl_total": 0.0,
                "media": 0.0, "winrate": None, "melhor": None, "pior": None,
                "taxas_total": 0.0, "taxas_media": 0.0}
    liqs = [x[0] for x in lista]
    taxas = [x[1] for x in lista]
    n = len(lista)
    vit = sum(1 for v in liqs if v > 0)
    der = sum(1 for v in liqs if v < 0)
    total = sum(liqs)
    return {"n": n, "vitorias": vit, "derrotas": der,
            "pnl_total": round(total, 4), "media": round(total / n, 4),
            "winrate": round(vit / n, 4), "melhor": round(max(liqs), 4),
            "pior": round(min(liqs), 4),
            "taxas_total": round(sum(taxas), 4),
            "taxas_media": round(sum(taxas) / n, 4)}


def _multiplicador(winrate):
    if winrate is None:
        return 1.0
    return max(0.5, min(1.5, 0.5 + winrate))


def hash_historico(historico):
    """Hash estavel do historico (por id, campos relevantes)."""
    linhas = []
    for t in historico or []:
        if not isinstance(t, dict):
            continue
        linhas.append(json.dumps({
            "id": t.get("id"), "simbolo": t.get("simbolo"),
            "lado": t.get("lado"), "liquido": t.get("liquido"),
            "saida_ts": t.get("saida_ts"), "entrada_ts": t.get("entrada_ts"),
            "motivo_saida": t.get("motivo_saida"),
            "score": t.get("score"),
        }, ensure_ascii=False, sort_keys=True))
    linhas.sort()
    return hashlib.sha256("\n".join(linhas).encode("utf-8")).hexdigest()


def calcular_backfill(historico, agora=None):
    """Calcula TUDO a partir de trades fechados reais, sem escrever nada
    (dry-run). Devolve o plano de escrita. ``historico``: lista de dicts
    no formato de ``historico_trades.json``."""
    agora_ts = int(agora) if agora is not None else int(time.time())
    trades = []
    anomalias = []
    mapeamento_lado = {}
    n_sem_taxas = 0
    for t in historico or []:
        if not isinstance(t, dict):
            continue
        liquido = _fnum(t.get("liquido"))
        if liquido is None:
            anomalias.append({"id": t.get("id"), "anomalia": "sem liquido; trade ignorado"})
            continue
        simbolo = (t.get("simbolo") or "").strip().upper()
        if not simbolo:
            anomalias.append({"id": t.get("id"), "anomalia": "sem simbolo; trade ignorado"})
            continue
        lado, mapeado = normalizar_lado(t.get("lado"))
        if mapeado:
            mapeamento_lado[(t.get("lado") or "")] = lado
        taxas, funding, tem_campo_taxas, nota_taxa = _taxas_do_trade(t)
        if not tem_campo_taxas:
            n_sem_taxas += 1
        if nota_taxa:
            anomalias.append({"id": t.get("id"), "anomalia": nota_taxa})
        entrada, amb_e = _ts_segundos(t.get("entrada_ts"))
        saida, amb_s = _ts_segundos(t.get("saida_ts"))
        if amb_e or amb_s:
            anomalias.append({"id": t.get("id"),
                              "anomalia": "timestamp com 12 digitos (unidade ambigua); normalizado p/ segundos"})
        tem_anomalia_origem = isinstance(t.get("anomalia"), str) and t["anomalia"].strip()
        if tem_anomalia_origem:
            anomalias.append({"id": t.get("id"),
                              "anomalia": "origem: " + t["anomalia"][:200]})
        elif isinstance(t.get("entrada_ts"), str) and entrada is None:
            anomalias.append({"id": t.get("id"),
                              "anomalia": "entrada_ts nao numerica (%r); duracao None" % (t.get("entrada_ts"),)})
        duracao, anom_dur = _duracao_do_trade(entrada, saida, t.get("duracao_min"))
        if anom_dur:
            anomalias.append({"id": t.get("id"), "anomalia": anom_dur})
        if _motivo_discorda(t, liquido):
            anomalias.append({"id": t.get("id"),
                              "anomalia": "motivo_saida discorda do liquido (vale o liquido)"})
        score = t.get("score")
        if isinstance(score, dict):
            score = score.get("score")
        score = _fint(score)
        trades.append({
            "id": t.get("id"), "simbolo": simbolo, "lado": lado,
            "liquido": liquido, "taxas": taxas, "score": score,
            "motivo": t.get("motivo_saida"),
            "entrada_ts": entrada,
            "saida_ts": saida,
            "entrada_preco": _fnum(t.get("entrada_preco")),
            "duracao_min": duracao,
            "sl_pct": t.get("sl_pct"), "tp_pct": t.get("tp_pct"),
            "limiar_entrada": _fint(t.get("limiar_entrada")),
        })
    if n_sem_taxas:
        anomalias.append({"id": None,
                          "anomalia": "split/lump de taxas ausente em %d de %d trades; "
                                      "taxas somadas como 0 — o split de taxas NAO e "
                                      "computavel para a amostra" % (n_sem_taxas, len(trades))})
    taxas_resumo = {"n_com_taxas": len(trades) - n_sem_taxas,
                    "n_sem_taxas": n_sem_taxas,
                    "total_taxas": round(sum(tr["taxas"] for tr in trades), 6)}
    trades.sort(key=lambda x: (x["saida_ts"] is None, x["saida_ts"] or 0, str(x["id"])))

    por_moeda, por_lado, por_moeda_lado = {}, {}, {}
    por_score, por_motivo = {}, {}
    for tr in trades:
        item = (tr["liquido"], tr["taxas"])
        por_moeda.setdefault(tr["simbolo"], []).append(item)
        por_lado.setdefault(tr["lado"], []).append(item)
        por_moeda_lado.setdefault("%s|%s" % (tr["simbolo"], tr["lado"]), []).append(item)
        if tr["score"] is not None:
            por_score.setdefault(abs(int(tr["score"])), []).append(item)
        por_motivo.setdefault(str(tr["motivo"] or "n/d"), []).append(item)

    agg_moeda = {k: _agregar(v) for k, v in por_moeda.items()}
    agg_lado = {k: _agregar(v) for k, v in por_lado.items()}
    agg_ml = {}
    for k, v in por_moeda_lado.items():
        a = _agregar(v)
        a["multiplicador"] = round(_multiplicador(a["winrate"]), 2)
        a["moeda_ruim"] = bool(a["n"] >= 5 and (a["winrate"] or 0) < 0.35 and a["media"] < 0)
        agg_ml[k] = a
    agg_score = {k: _agregar(v) for k, v in por_score.items()}
    sem_score = [(tr["liquido"], tr["taxas"]) for tr in trades if tr["score"] is None]
    if sem_score:
        agg_score["None"] = _agregar(sem_score)
    agg_motivo = {k: _agregar(v) for k, v in por_motivo.items()}

    # desempenho_moedas derivado (mesma forma de registrar_resultado_moeda).
    desempenho = {}
    for simbolo, a in agg_moeda.items():
        ultimo = None
        for tr in reversed(trades):
            if tr["simbolo"] == simbolo:
                ultimo = tr
                break
        desempenho[simbolo] = {
            "n": a["n"], "vitorias": a["vitorias"], "derrotas": a["derrotas"],
            "pnl_total": a["pnl_total"],
            "ultimo_resultado": ("ganho" if (ultimo and ultimo["liquido"] > 0)
                                 else ("perda" if (ultimo and ultimo["liquido"] < 0) else "zero")),
            "ultimo_pnl": ultimo["liquido"] if ultimo else 0.0,
            "atualizado_ts": int(ultimo["saida_ts"]) if (ultimo and ultimo["saida_ts"]) else agora_ts,
            "fonte": "backfill",
        }

    # Entradas novas para licoes_trades.json (formato exato do registro).
    licoes_novas = []
    for tr in trades:
        ts = int(tr["saida_ts"]) if tr["saida_ts"] else (
            int(tr["entrada_ts"]) if tr["entrada_ts"] else agora_ts)
        reg = {
            "ts": ts, "simbolo": tr["simbolo"], "lado": tr["lado"],
            "preco": round(tr["entrada_preco"], 2) if tr["entrada_preco"] is not None else 0.0,
            "resultado_liquido_usdt": round(tr["liquido"], 4),
            "taxas_usdt": round(tr["taxas"], 4),
            "motivo": str(tr["motivo"] or "")[:160],
            "score": tr["score"],
            "duracao_min": tr["duracao_min"],
            "saida": tr["motivo"],
        }
        if tr.get("sl_pct") is not None:
            reg["sl_pct"] = tr["sl_pct"]
        if tr.get("tp_pct") is not None:
            reg["tp_pct"] = tr["tp_pct"]
        licoes_novas.append(reg)

    # Arquivos-resumo (ate 8, um por moeda+lado com n>=1, maiores primeiro).
    resumos = []
    ordenados = sorted(agg_ml.items(), key=lambda kv: (-kv[1]["n"], kv[0]))
    for chave, a in ordenados[:MAX_RESUMOS]:
        simbolo, lado = chave.split("|")
        media = a["media"]
        winrate = a["winrate"] or 0.0
        ok = media > 0
        prefixo = "acerto" if ok else "erro"
        data_ini = data_fim = "n/d"
        saidas = [tr["saida_ts"] for tr in trades
                  if tr["simbolo"] == simbolo and tr["lado"] == lado and tr["saida_ts"]]
        if saidas:
            import datetime as _dt
            f = lambda ts: _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc).strftime("%d/%m")
            data_ini, data_fim = f(min(saidas)), f(max(saidas))
        buckets = []
        for b in (1, 2, 3, 4):
            bb = [tr for tr in trades if tr["simbolo"] == simbolo
                  and tr["lado"] == lado and tr["score"] is not None
                  and abs(int(tr["score"])) == b]
            if bb:
                buckets.append("|s|=%d: n=%d media %+.2f" % (
                    b, len(bb), sum(x["liquido"] for x in bb) / len(bb)))
        resumos.append({
            "chave": "estudo_trade/%s_backfill_%s_%s_%d.json" % (
                prefixo, simbolo, lado, agora_ts),
            "doc": {
                "topico": "Backfill %s (%s): %d trades, %.0f%% acerto, média %+.2f USDT" % (
                    simbolo, lado, a["n"], winrate * 100.0, media),
                "resumo": ("Backfill: %d trades fechados de %s (%s), %s..%s. "
                           "Acerto %.0f%%, media %+.2f USDT/trade, total %+.2f USDT, "
                           "taxas medias %.2f USDT, melhor %+.2f, pior %+.2f. %s" % (
                               a["n"], simbolo, lado, data_ini, data_fim,
                               winrate * 100.0, media, a["pnl_total"],
                               a["taxas_media"], a["melhor"], a["pior"],
                               ("Buckets de score: " + "; ".join(buckets) + ".")
                               if buckets else "Sem scores registrados.")),
                "tipo": "padrao_positivo" if ok else "alerta_negativo",
                "criado_em": agora_ts,
                "simbolo": simbolo, "lado": lado,
                "resultado_liquido_usdt": round(media, 4),
                "taxas_usdt": round(a["taxas_media"], 4),
                "motivo": "backfill: agregado de %d trades fechados (%s..%s)" % (
                    a["n"], data_ini, data_fim),
                "score": None, "duracao_min": None,
                "fonte": "backfill", "n_trades": a["n"],
                "ate_saida_ts": int(max(saidas)) if saidas else None,
            },
        })

    saidas_ts = [tr["saida_ts"] for tr in trades if tr["saida_ts"]]
    estado = {
        "ultimo_ts": agora_ts,
        "ate_saida_ts": int(max(saidas_ts)) if saidas_ts else None,
        "n_processados": len(trades),
        "ids_processados": [str(tr["id"]) for tr in trades if tr.get("id") is not None][:MAX_IDS_ESTADO],
        "hash_historico": hash_historico(historico),
        "janela_min_ts": int(min(saidas_ts)) if saidas_ts else None,
        "janela_max_ts": int(max(saidas_ts)) if saidas_ts else None,
    }
    totais = {
        "n": len(trades),
        "soma_liquida": round(sum(tr["liquido"] for tr in trades), 4),
        "vitorias": sum(1 for tr in trades if tr["liquido"] > 0),
        "derrotas": sum(1 for tr in trades if tr["liquido"] < 0),
        "taxas_total": round(sum(tr["taxas"] for tr in trades), 4),
    }
    return {
        "agora_ts": agora_ts, "totais": totais,
        "por_moeda": agg_moeda, "por_lado": agg_lado,
        "por_moeda_lado": agg_ml, "por_score": agg_score,
        "por_motivo": agg_motivo, "desempenho": desempenho,
        "licoes_novas": licoes_novas, "resumos": resumos,
        "estado": estado, "anomalias": anomalias,
        "mapeamento_lado": mapeamento_lado,
        "taxas_resumo": taxas_resumo,
        "trades": trades,
    }


def _resultado_texto(resultado):
    return "ganho" if resultado > 0 else ("perda" if resultado < 0 else "zero")


def _registrar_em_memoria(dados, par, pnl, resultado, agora=None):
    """Mesma aritmetica de registrar_resultado_moeda (zeus_sentimento):
    usada quando o helper em lote nao foi injetado. Nao salva no B2."""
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
    reg["atualizado_ts"] = int(agora) if agora is not None else int(time.time())
    return True


def aplicar_backfill(b2_baixar, b2_salvar, historico=None, b2_existe=None,
                     registrar_lote=None, posicao_aberta=False,
                     dry_run=False, agora=None):
    """Executa o plano de ``calcular_backfill`` via os callables injetados.

    ``registrar_lote``: opcional, o helper ``registrar_resultados_moeda_lote``
    de ``zeus_sentimento`` — usado para as moedas sem registro vivo (um so
    save); sem ele, a mesma aritmetica e aplicada em memoria.
    Devolve (ok, mensagem, info): ``info`` traz ``escritas`` (chaves B2),
    ``ja_aplicado`` e o plano. Dry-run nao escreve nada."""
    agora_ts = int(agora) if agora is not None else int(time.time())
    if historico is None:
        historico = b2_baixar(HIST_B2)
    if not isinstance(historico, list) or not historico:
        return False, "Sem histórico de trades no B2; nada a semear.", {"escritas": []}
    plano = calcular_backfill(historico, agora=agora_ts)
    if dry_run:
        return True, _resumo_plano(plano), {"escritas": [], "plano": plano}

    estudos = b2_baixar(ESTUDOS_CHAVE)
    if estudos is None:
        estudos = {}
    if not isinstance(estudos, dict):
        return False, "estudos_mercado.json ilegível; nada escrito.", {"escritas": []}
    estado_ant = estudos.get("backfill")
    if (isinstance(estado_ant, dict)
            and estado_ant.get("hash_historico") == plano["estado"]["hash_historico"]
            and estado_ant.get("ate_saida_ts") == plano["estado"]["ate_saida_ts"]):
        return True, "Backfill já aplicado (mesmo histórico, até %s); nada escrito." % (
            estado_ant.get("ate_saida_ts"),), {"escritas": [], "ja_aplicado": True, "plano": plano}
    if posicao_aberta is None:
        return False, "Não consegui verificar se há posição aberta; nada escrito.", {"escritas": [], "plano": plano}
    if posicao_aberta:
        return False, "Há posição aberta; tente após o fechamento.", {"escritas": [], "plano": plano}

    licoes = b2_baixar(LICOES_CHAVE)
    if licoes is None:
        licoes = {}
    if not isinstance(licoes, dict):
        return False, "licoes_trades.json ilegível; nada escrito.", {"escritas": []}

    escritas = []
    # 1) desempenho_moedas: regra anti-dupla-contagem por moeda.
    desempenho_vivo = estudos.get("desempenho_moedas")
    if not isinstance(desempenho_vivo, dict):
        desempenho_vivo = {}
    lote_triples = []  # (par, pnl, resultado) em ordem cronologica
    direto = {}        # moedas com registro vivo: regra aplicada em memoria
    for simbolo, derivado in plano["desempenho"].items():
        vivo = desempenho_vivo.get(simbolo)
        n_vivo = int(vivo.get("n") or 0) if isinstance(vivo, dict) else 0
        if isinstance(vivo, dict) and n_vivo > 0 and derivado["n"] < n_vivo:
            # O vivo tem mais trades que o historico: mantem o vivo, marca parcial.
            vivo["parcial"] = True
            vivo["fonte"] = "backfill_parcial"
            vivo["backfill_ate_ts"] = plano["estado"]["ate_saida_ts"]
            direto[simbolo] = vivo
        elif isinstance(vivo, dict) and n_vivo > 0 and derivado["n"] == n_vivo:
            # Mesmo n: presume-se o mesmo conjunto; mantem o vivo e marca.
            vivo["fonte"] = "backfill"
            vivo["backfill_ate_ts"] = plano["estado"]["ate_saida_ts"]
            direto[simbolo] = vivo
        else:
            # Sem registro vivo (ou historico >= vivo): semeia do historico.
            for tr in plano["trades"]:
                if tr["simbolo"] == simbolo:
                    lote_triples.append((simbolo, tr["liquido"],
                                         _resultado_texto(tr["liquido"])))
    if lote_triples and registrar_lote is not None:
        b2_get = lambda chave: _b2_get_bytes(b2_baixar, chave)
        b2_put = lambda chave, payload: b2_salvar(chave, json.loads(payload.decode("utf-8")))
        b2_ex = b2_existe or (lambda chave: b2_baixar(chave) is not None)
        ok_lote, _msg = registrar_lote(b2_get, b2_ex, b2_put, lote_triples, agora_ts)
        if not ok_lote:
            return False, "Falha ao semear desempenho_moedas; nada mais escrito.", {"escritas": escritas}
        escritas.append(ESTUDOS_CHAVE)
        estudos = b2_baixar(ESTUDOS_CHAVE)
        if not isinstance(estudos, dict):
            return False, "estudos_mercado.json ilegível após o lote; nada mais escrito.", {"escritas": escritas}
    elif lote_triples:
        for par, pnl, res in lote_triples:
            _registrar_em_memoria(estudos, par, pnl, res, agora_ts)
    # Marca fonte/ate nos regs semeados e aplica os casos "direto".
    desempenho_atual = estudos.get("desempenho_moedas")
    if not isinstance(desempenho_atual, dict):
        desempenho_atual = {}
        estudos["desempenho_moedas"] = desempenho_atual
    for simbolo, derivado in plano["desempenho"].items():
        if simbolo in direto:
            desempenho_atual[simbolo] = direto[simbolo]
        elif simbolo in desempenho_atual and isinstance(desempenho_atual[simbolo], dict):
            reg = desempenho_atual[simbolo]
            reg["fonte"] = "backfill"
            reg["backfill_ate_ts"] = plano["estado"]["ate_saida_ts"]

    # 2) licoes_trades.json: acrescenta SO as entradas ausentes.
    for chave in ("padroes_positivos", "alertas_negativos"):
        if not isinstance(licoes.get(chave), list):
            licoes[chave] = []
    vistos = set()
    for chave in ("padroes_positivos", "alertas_negativos"):
        for e in licoes[chave]:
            if isinstance(e, dict):
                vistos.add((e.get("ts"), e.get("simbolo"), e.get("lado")))
    novos = 0
    for reg in plano["licoes_novas"]:
        chave_dedupe = (reg["ts"], reg["simbolo"], reg["lado"])
        if chave_dedupe in vistos:
            continue
        vistos.add(chave_dedupe)
        lista = "padroes_positivos" if reg["resultado_liquido_usdt"] > 0 else "alertas_negativos"
        licoes[lista].append(reg)
        licoes[lista] = licoes[lista][-MAX_LICOES_LISTA:]
        novos += 1
    licoes["total_avaliados"] = int(licoes.get("total_avaliados") or 0) + novos

    # 3) Estado do backfill + escrita unica de estudos e licoes.
    estudos["backfill"] = plano["estado"]
    if b2_salvar(ESTUDOS_CHAVE, estudos):
        if ESTUDOS_CHAVE not in escritas:
            escritas.append(ESTUDOS_CHAVE)
    else:
        return False, "Falha ao salvar estudos_mercado.json.", {"escritas": escritas}
    if b2_salvar(LICOES_CHAVE, licoes):
        escritas.append(LICOES_CHAVE)
    else:
        return False, "Falha ao salvar licoes_trades.json.", {"escritas": escritas}

    # 4) Arquivos-resumo (ate 8). Nomes novos por execucao; nunca reescreve.
    for r in plano["resumos"]:
        if b2_salvar(r["chave"], r["doc"]):
            escritas.append(r["chave"])

    msg = ("Backfill aplicado: %d trades (%d vitorias, %d derrotas), soma %+.2f USDT; "
           "%d entradas novas em licoes_trades.json; %d arquivos-resumo; "
           "%d anomalias de dados. desempenho_moedas passa a valer em ate 60 s; "
           "licoes e resumos so apos restart do bot."
           % (plano["totais"]["n"], plano["totais"]["vitorias"],
              plano["totais"]["derrotas"], plano["totais"]["soma_liquida"],
              novos, len(plano["resumos"]), len(plano["anomalias"])))
    return True, msg, {"escritas": escritas, "plano": plano}


def _b2_get_bytes(b2_baixar, chave):
    """Adaptador: b2_baixar (dict|None) -> bytes|None no contrato de
    carregar_estudos (b2_get)."""
    dados = b2_baixar(chave)
    if dados is None:
        return None
    if isinstance(dados, (bytes, bytearray)):
        return bytes(dados)
    return json.dumps(dados, ensure_ascii=False).encode("utf-8")


def _resumo_plano(plano):
    """Texto do dry-run: o que seria semeado, sem escrever nada."""
    linhas = ["🔍 Backfill (dry-run — nada escrito): %d trades, soma %+.2f USDT "
              "(%d vitorias, %d derrotas), taxas totais %.2f USDT."
              % (plano["totais"]["n"], plano["totais"]["soma_liquida"],
                 plano["totais"]["vitorias"], plano["totais"]["derrotas"],
                 plano["totais"]["taxas_total"])]
    for simbolo, a in sorted(plano["por_moeda"].items()):
        linhas.append("• %s: %d trades, %.0f%% acerto, media %+.2f USDT, total %+.2f"
                      % (simbolo, a["n"], (a["winrate"] or 0) * 100.0,
                         a["media"], a["pnl_total"]))
    for b in sorted(plano["por_score"], key=lambda k: str(k)):
        a = plano["por_score"][b]
        linhas.append("• |score|=%s: %d trades, media %+.2f USDT" % (b, a["n"], a["media"]))
    linhas.append("Seriam escritas: desempenho_moedas (%d moedas), %d entradas novas "
                  "em licoes_trades.json, %d arquivos-resumo."
                  % (len(plano["desempenho"]), len(plano["licoes_novas"]),
                     len(plano["resumos"])))
    tr = plano.get("taxas_resumo") or {}
    if tr.get("n_sem_taxas"):
        linhas.append("Taxas: split de taxas presente em apenas %d de %d trades "
                      "(total %.6f USDT); o split de taxas NAO e computavel para "
                      "a amostra — taxas somadas como 0 nos demais."
                      % (tr.get("n_com_taxas", 0), plano["totais"]["n"],
                         tr.get("total_taxas", 0.0)))
    if plano["anomalias"]:
        linhas.append("%d anomalias de dados (ex.: %s)."
                      % (len(plano["anomalias"]),
                         "; ".join(a["anomalia"] for a in plano["anomalias"][:3])))
    linhas.append("Para executar: 'backfill aplicar'.")
    return "\n".join(linhas)
