# zeus_painel_trader.py — PROPOSTO (novo arquivo: agentes/zeus_painel_trader.py)
"""Painel do trader para o chat do app — bloco de contexto deterministico.

Proposta do desenho app-side (base main 4117c1c1). Modulo PURO: nao importa
streamlit nem boto3; recebe os 4 JSONs ja lidos do B2 (via zf_b2_get_v2, com
o cache TTL compartilhado definido em app.py) e devolve um bloco de fatos
+ respostas deterministicas para as perguntas do trader.

Fontes (todas allowlist REGRA-B2 v1.4, nenhuma chave nova):
  estudos  = memoria/estudos_mercado.json  (leque, decisoes_grupo,
             nao_entradas [NOVO, bot], diagnosticos [NOVO, bot],
             noticias/boatos, estudos_trade, cruzamentos, limiares)
  vivo     = memoria/posicoes_abertas.json (MESMA fonte do painel Fase C)
  historico= memoria/historico_trades.json
  estado   = memoria/estado_trade.json     (entradas, stops, saldo_usdt/
             saldo_ts [NOVOS CAMPOS, bot — precisam do OK do Danilo])

Regra de ouro: o chat NUNCA afirma um fato do trader que nao esteja neste
bloco. Sem dado no bloco -> "nao consigo ver" + o que falta.
"""

AGENTES_REAIS = (
    "observador",
    "analista de grafico",
    "gerente de risco",
    "executor",
    "sentimento",
    "monitor",
)

# Pergunta do trader -> acao deterministica (ordem importa: motivos antes
# de posicoes, igual ao fallback de _zf_trader_estado_acao, app.py L6509).
_REGRAS_ACAO = (
    ("leque", ("leque", "quais moedas", "moedas o grupo", "segunda vaga",
               "segunda moeda", "vaga do grupo")),
    ("decisao", ("ultima decisao", "decisao do grupo", "por que entrou",
                 "por que o grupo", "decidiu entrar")),
    ("boato", ("boato", "rumor", "ena", "ethena", "tether")),
    ("posicao", ("posicao aberta", "posicoes abertas", "ta aberto",
                 "esta aberto", "pnl", "stop")),
    ("resultado", ("resultado de hoje", "resultado do dia", "quanto ganhei",
                  "quanto perdi", "trades de hoje", "trades hoje",
                  "fechados hoje", "liquido de hoje")),
    ("aprendizado", ("o que o monitor aprendeu", "monitor aprendeu",
                    "aprendizado", "aprendeu nas ultimas")),
    ("agentes", ("cada agente", "o que cada agente", "agentes fizeram",
                 "o que os agentes")),
)

DISCIPLINA_TRADER = (
    "VOCE E O ZEUS. Responda SEMPRE em portugues do Brasil, de forma direta.\n"
    "REGRA DO PAINEL DO TRADER (obrigatoria, acima de qualquer outro contexto):\n"
    "para perguntas sobre o trader, responda SOMENTE com os fatos do bloco "
    "[PAINEL DO TRADER] abaixo. Nunca invente numeros, motivos, agentes ou "
    "aprendizados que nao estejam no bloco. Nunca use a busca na web, a "
    "memoria ensinada (fatos.json) nem o estudo_trade/ para afirmar um fato "
    "do trader de hoje — essas fontes nao sabem o estado atual do trader.\n"
    "Se o bloco nao tiver o dado pedido, responda exatamente: \"nao consigo "
    "ver isso aqui — [o que falta]\", sem completar com palpite. Se o bloco "
    "disser que a 2a vaga esta vazia, diga que esta vazia: nunca afirme que "
    "uma moeda ocupa a vaga sem o registro do leque. Os unicos agentes sao: "
    "observador, analista de grafico, gerente de risco, executor, sentimento "
    "e monitor. Nunca liste outros nomes de agentes.\n"
    "\"Hoje\" e o dia civil (00:00–23:59 -03), nao a janela movel de 24h.\n"
    "Cite a hora da leitura do bloco (campo lido_as) quando der um numero."
)


def _norm(txt):
    import unicodedata
    import re
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def eh_pergunta_trader(texto):
    """(acao|None): acao deterministica, 'trader_geral' ou None."""
    n = _norm(texto)
    for acao, gatilhos in _REGRAS_ACAO:
        if any(g in n for g in gatilhos):
            return acao
    if any(k in n for k in ("trade", "trader", "binance", "btc", "eth",
                            "futuros", "alavanc", "grafico", "mercado")):
        return "trader_geral"
    return None


def _ts_epoch(valor):
    from datetime import datetime
    try:
        if valor is None:
            return None
        if isinstance(valor, (int, float)):
            return float(valor)
        texto = str(valor).strip()
        if not texto:
            return None
        try:
            return float(texto)
        except (TypeError, ValueError):
            pass
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _fmt_ts_br(ts):
    from datetime import datetime, timezone, timedelta
    if ts is None:
        return None
    try:
        return (datetime.fromtimestamp(float(ts), tz=timezone.utc)
                - timedelta(hours=3)).strftime("%d/%m %H:%M")
    except Exception:
        return None


def montar_bloco(estudos, vivo, historico, estado, agora=None):
    """Monta o bloco a partir dos 4 JSONs (dicts/listas ou None)."""
    import time
    from datetime import datetime, timezone, timedelta
    agora = float(agora) if agora is not None else time.time()
    hoje_br = (datetime.fromtimestamp(agora, tz=timezone.utc)
               - timedelta(hours=3)).date()
    estudos = estudos if isinstance(estudos, dict) else {}
    vivo = vivo if isinstance(vivo, dict) else {}
    historico = historico if isinstance(historico, list) else []
    estado = estado if isinstance(estado, dict) else {}

    # Leque (mesma leitura do bot: zeus_sentimento.leque_pares).
    leque = estudos.get("leque")
    leque_existe = isinstance(leque, dict)
    ancora = leque.get("ancora") if leque_existe else None
    segunda = leque.get("segunda_vaga") if leque_existe else None
    par2 = segunda.get("par") if isinstance(segunda, dict) else None

    decisoes = [d for d in (estudos.get("decisoes_grupo") or [])
                if isinstance(d, dict)]
    decisoes.sort(key=lambda d: _ts_epoch(d.get("ts_epoch") or d.get("ts"))
                  or 0)
    ultima = decisoes[-1] if decisoes else None

    nao_ent = [d for d in (estudos.get("nao_entradas") or [])
               if isinstance(d, dict)][-5:]
    diags = [d for d in (estudos.get("diagnosticos") or [])
             if isinstance(d, dict)][-6:]

    # Posicao aberta — MESMA fonte do painel (_grafico_painel_linhas).
    posicoes = vivo.get("posicoes") if isinstance(vivo.get("posicoes"), list) else []
    aberta = None
    if posicoes:
        p = posicoes[0]
        simbolo = p.get("simbolo")
        sufixo = "@" + simbolo if simbolo and simbolo != "BTCUSDT" else ""
        aberta = {
            "simbolo": simbolo, "lado": p.get("lado"),
            "pnl_pct": p.get("pnl_pct"), "pnl_usdt": p.get("pnl_usdt"),
            "entrada_ts": _ts_epoch(p.get("entrada_ts"))
                          or _ts_epoch(estado.get("entrada_ts" + sufixo)),
            "stop_pct": estado.get("stop_ex_pct" + sufixo),
            "stop_usdt": p.get("stop_usdt"),
            "fonte": "memoria/posicoes_abertas.json",
        }

    # Resultado — DIA CIVIL (-03), nao janela movel de 24h.
    fechados = []
    for t in historico:
        if not isinstance(t, dict):
            continue
        sai = _ts_epoch(t.get("saida_ts"))
        if sai is None:
            continue
        fechados.append((sai, t))
    fechados.sort(key=lambda x: x[0])
    hoje_lista = [(s, t) for s, t in fechados
                  if (datetime.fromtimestamp(s, tz=timezone.utc)
                      - timedelta(hours=3)).date() == hoje_br]
    hoje_liq = sum(float(t.get("liquido") or 0.0) for _, t in hoje_lista
                   if isinstance(t.get("liquido"), (int, float)))
    ult = fechados[-1][1] if fechados else None
    ult_sai = fechados[-1][0] if fechados else None

    # Aprendizados do monitor, ultimas 24h (estudos_trade da Fase A/B).
    estudos_trade = [e for e in (estudos.get("estudos_trade") or [])
                     if isinstance(e, dict)]
    aprend_24h = [e for e in estudos_trade
                  if (_ts_epoch(e.get("ts")) or 0) >= agora - 86400]

    # Boatos (para o caso ENA): lista "boatos" do sentimento.
    boatos = [b for b in (estudos.get("boatos") or [])
              if isinstance(b, dict)]

    # Ultima acao por agente: decisoes_grupo.contribuicoes + diagnosticos.
    agentes = {nome: None for nome in AGENTES_REAIS}
    if ultima and isinstance(ultima.get("contribuicoes"), dict):
        mapa = {"analista": "analista de grafico",
                "gerente_risco": "gerente de risco",
                "observador": "observador", "executor": "executor",
                "sentimento": "sentimento"}
        for chave, nome in mapa.items():
            c = ultima["contribuicoes"].get(chave)
            if isinstance(c, dict):
                agentes[nome] = {"ts": ultima.get("ts"),
                                 "voto": c.get("voto"),
                                 "motivo": c.get("motivo")}
    for d in diags:
        nome = (d.get("agente") or "").strip().lower()
        if nome in agentes:
            agentes[nome] = {"ts": d.get("ts"), "decisao": d.get("decisao"),
                             "motivo": d.get("motivo")}

    saldo = estado.get("saldo_usdt")
    return {
        "lido_as": _fmt_ts_br(agora),
        "leque": {"existe": leque_existe, "ancora": ancora or "BTCUSDT",
                  "segunda": par2, "segunda_motivo":
                      (segunda or {}).get("motivo") if isinstance(segunda, dict) else None,
                  "historico_n": len(leque.get("historico") or [])
                                 if leque_existe else 0},
        "ultima_decisao": ultima,
        "nao_entradas": nao_ent,
        "diagnosticos": diags,
        "posicao_aberta": aberta,
        "hoje": {"liquido": round(hoje_liq, 4), "n": len(hoje_lista),
                 "ultimo": ult, "ultimo_ts": ult_sai},
        "aprendizados_24h": aprend_24h,
        "boatos": boatos,
        "agentes": agentes,
        "saldo": {"valor": saldo, "ts": estado.get("saldo_ts"),
                  "disponivel": saldo is not None},
    }


def formatar_bloco(bloco):
    """Texto do bloco para injetar no prompt da LLM (com a disciplina)."""
    b = bloco or {}
    linhas = ["[PAINEL DO TRADER — fatos do B2, lido as %s (-03)]"
               % (b.get("lido_as") or "?")]
    lq = b.get("leque") or {}
    linhas.append("Leque: ancora %s; 2a vaga: %s%s." % (
        lq.get("ancora"),
        lq.get("segunda") or "VAZIA (chave 'leque' %s)" % (
            "existe, segunda_vaga null" if lq.get("existe") else "NAO EXISTE"),
        (" (motivo: %s)" % lq.get("segunda_motivo")) if lq.get("segunda_motivo") else ""))
    ud = b.get("ultima_decisao")
    if ud:
        linhas.append("Ultima decisao do grupo: %s %s %s em %s — %s "
                       "(score %s, limiar %s, consenso %s)." % (
                           ud.get("tipo"), ud.get("lado"), ud.get("simbolo"),
                           ud.get("ts"), ud.get("motivo"), ud.get("score"),
                           ud.get("limiar"), ud.get("consenso") or "?"))
    else:
        linhas.append("Ultima decisao do grupo: SEM REGISTRO em decisoes_grupo.")
    for ne in (b.get("nao_entradas") or []):
        linhas.append("Nao entrou: %s score %s vs limiar %s — %s (%s)." % (
            ne.get("simbolo"), ne.get("score"), ne.get("limiar"),
            ne.get("motivo"), ne.get("ts")))
    if not b.get("nao_entradas"):
        linhas.append("Nao-entradas recentes: SEM REGISTRO em nao_entradas.")
    pa = b.get("posicao_aberta")
    if pa:
        linhas.append("Posicao aberta: %s %s, entrada %s, PnL %s, stop %s "
                       "(fonte: %s)." % (
                           pa.get("simbolo"), pa.get("lado"),
                           _fmt_ts_br(pa.get("entrada_ts")) or "?",
                           ("%.2f%%" % pa["pnl_pct"]) if isinstance(
                               pa.get("pnl_pct"), (int, float)) else "— (sem valor)",
                           (str(pa.get("stop_pct")) + "%") if pa.get("stop_pct") is not None
                           else "sem registro no B2",
                           pa.get("fonte")))
    else:
        linhas.append("Posicao aberta: NENHUMA em posicoes_abertas.json.")
    hj = b.get("hoje") or {}
    linhas.append("Hoje (dia civil): %+.4f USDT, %d fechado(s)." % (
        hj.get("liquido") or 0.0, hj.get("n") or 0))
    if hj.get("ultimo"):
        u = hj["ultimo"]
        linhas.append("Ultimo fechamento: %s %s %+.4f USDT em %s." % (
            u.get("simbolo"), u.get("lado"),
            float(u.get("liquido") or 0.0),
            _fmt_ts_br(hj.get("ultimo_ts")) or "?"))
    ap = b.get("aprendizados_24h") or []
    if ap:
        for e in ap:
            linhas.append("Monitor aprendeu (24h): %s — %s (%s)." % (
                e.get("titulo") or e.get("tema") or "?",
                (e.get("resumo") or "")[:160], e.get("ts")))
    else:
        linhas.append("Monitor aprendeu (24h): NENHUM estudo novo nas ultimas 24h.")
    for boato in (b.get("boatos") or [])[-3:]:
        linhas.append("Boato: %s | p=%s%% | fonte %s | tipo %s | grupo agiu: %s." % (
            boato.get("titulo") or boato.get("moeda"),
            boato.get("probabilidade"), boato.get("fonte"),
            boato.get("tipo"), boato.get("grupo_agiu", "sem registro")))
    for nome in AGENTES_REAIS:
        a = (b.get("agentes") or {}).get(nome)
        if a:
            linhas.append("Agente %s: ultimo: %s — %s (%s)." % (
                nome, a.get("voto") or a.get("decisao") or "?",
                (a.get("motivo") or "")[:120], a.get("ts") or "?"))
        else:
            linhas.append("Agente %s: SEM REGISTRO RECENTE." % nome)
    saldo = b.get("saldo") or {}
    linhas.append("Saldo: %s." % (
        ("%.2f USDT (snapshot %s)" % (saldo["valor"], saldo.get("ts")))
        if saldo.get("disponivel") else
        "NAO DISPONIVEL no B2 (saldo_usdt ausente em estado_trade.json)"))
    return "\n".join(linhas)


def responder_deterministico(bloco, texto):
    """Resposta sem LLM, ou None (precisa da LLM com o bloco)."""
    acao = eh_pergunta_trader(texto)
    b = bloco or {}
    if acao == "leque":
        lq = b.get("leque") or {}
        r = ("📊 Leque atual (lido as %s): âncora %s; 2ª vaga: %s."
             % (b.get("lido_as"), lq.get("ancora"),
                lq.get("segunda") or "vazia — o grupo ainda não escolheu "
                "uma segunda moeda (chave 'leque' %s)." % (
                    "existe, segunda_vaga null" if lq.get("existe")
                    else "não existe no B2")))
        pa = b.get("posicao_aberta")
        if pa:
            r += (" ⚠️ A posição aberta agora é %s %s — ela NÃO é a 2ª vaga "
                  "do leque, é uma entrada do universo anterior." % (
                      pa.get("simbolo"), pa.get("lado")))
        return r
    if acao == "decisao":
        ud = b.get("ultima_decisao")
        if not ud:
            return ("Não consigo ver a última decisão do grupo — não há "
                    "registro em decisoes_grupo no B2.")
        return ("📋 Última decisão do grupo (%s): %s %s %s — %s "
                "(score %s, limiar %s, consenso: %s)." % (
                    ud.get("ts"), ud.get("tipo"), ud.get("lado"),
                    ud.get("simbolo"), ud.get("motivo"), ud.get("score"),
                    ud.get("limiar"), ud.get("consenso") or "?"))
    if acao == "boato":
        n = _norm(texto)
        cands = [x for x in (b.get("boatos") or [])
                 if _norm(x.get("moeda") or "") in n
                 or _norm(x.get("titulo") or "") and
                 any(w in _norm(x.get("titulo") or "") for w in n.split()
                     if len(w) > 3)]
        alvo = None
        for x in (b.get("boatos") or []):
            if "ena" in _norm(x.get("moeda") or "") or "ena" in n and \
               "ethena" in _norm(x.get("titulo") or "").lower():
                alvo = x
        alvo = alvo or (cands[-1] if cands else None)
        if not alvo:
            return ("Não consigo ver nenhum boato com esse nome no B2 — "
                    "não há registro em estudos_mercado.json (boatos).")
        agiu = alvo.get("grupo_agiu")
        return ("🗞️ Boato: %s | probabilidade %s%% de virar fato | fonte %s | "
                "%s. Grupo agiu: %s." % (
                    alvo.get("titulo"), alvo.get("probabilidade"),
                    alvo.get("fonte"), alvo.get("motivo") or "",
                    "sim — ver decisão do grupo" if agiu is True else
                    "NÃO — nenhuma decisão registrada sobre ele"
                    if agiu is False else "sem registro"))
    if acao == "posicao":
        pa = b.get("posicao_aberta")
        if not pa:
            return ("Não há posição aberta em posicoes_abertas.json agora.")
        return ("📌 Posição aberta: %s %s, entrada %s, PnL %s, stop %s." % (
            pa.get("simbolo"), pa.get("lado"),
            _fmt_ts_br(pa.get("entrada_ts")) or "sem horário registrado",
            ("%.2f%%" % pa["pnl_pct"]) if isinstance(
                pa.get("pnl_pct"), (int, float))
            else "— (o painel também mostra sem valor)",
            (str(pa.get("stop_pct")) + "%") if pa.get("stop_pct") is not None
            else "não consigo ver o stop no B2"))
    if acao == "resultado":
        hj = b.get("hoje") or {}
        u = hj.get("ultimo") or {}
        return ("📉 Hoje (dia civil, -03): %+.2f USDT, %d trade(s) fechado(s). "
                "Último fechamento: %s %s %+.2f USDT em %s." % (
                    hj.get("liquido") or 0.0, hj.get("n") or 0,
                    u.get("simbolo") or "—", u.get("lado") or "",
                    float(u.get("liquido") or 0.0),
                    _fmt_ts_br(hj.get("ultimo_ts")) or "?"))
    if acao == "aprendizado":
        ap = b.get("aprendizados_24h") or []
        if not ap:
            return ("Não consigo ver o que o monitor aprendeu — nenhum estudo "
                    "novo nas últimas 24h em estudos_mercado.json.")
        return ("📚 O que o monitor aprendeu nas últimas 24h:\n" + "\n".join(
            "• %s — %s" % (e.get("titulo") or e.get("tema") or "?",
                           (e.get("resumo") or "")[:200])
            for e in ap))
    if acao == "agentes":
        linhas = ["🤖 Última ação por agente (lido as %s):"
                   % b.get("lido_as")]
        for nome in AGENTES_REAIS:
            a = (b.get("agentes") or {}).get(nome)
            if a:
                linhas.append("• %s: %s — %s (%s)" % (
                    nome, a.get("voto") or a.get("decisao") or "?",
                    (a.get("motivo") or "")[:140], a.get("ts") or "?"))
            else:
                linhas.append("• %s: sem registro recente no B2." % nome)
        return "\n".join(linhas)
    return None
