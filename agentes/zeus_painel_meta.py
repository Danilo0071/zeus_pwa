# zeus_painel_meta.py — painel da meta do trade (app Streamlit do Zeus).
"""Logica PURA do painel da meta: agregacao por dia civil (-03),
distancia da meta-piso e navegacao entre dias.

Nao importa streamlit nem boto3 e nao faz I/O: recebe o historico de
trades ja lido (memoria/historico_trades.json) e o bloco de hoje ja
montado por zeus_painel_trader.montar_bloco (saldo/leque/posicao), e
devolve um dict pronto para o app renderizar.

Honestidade:
* O liquido do dia e a soma do campo ``liquido`` dos trades FECHADOS
  naquele dia civil — o mesmo campo que o bot grava por trade fechado
  (ja liquido de taxas/funding). Nunca soma de parciais/breakeven.
* Saldo so existe para HOJE (estado_trade.json guarda o ultimo saldo
  salvo, sem snapshot diario). Para dias anteriores, o saldo so e
  mostrado se algum trade do dia trouxer ``saldo_apos``/``saldo``;
  senao vai None e o app mostra "sem registro" — nunca um numero
  reconstruido por chute.
* Dia sem trade fechado = sem registro (liquido None), nao zero
  inventado. Historico ilegivel (None) idem, com flag propria.
"""

from datetime import date, datetime, timedelta, timezone

META_PISO_USDT = 15.0
# Teto de margem por entrada (regra poucas entradas/valores altos:
# setup estudado entra com ate 40% do saldo). So exibicao no painel;
# quem executa e o bot, com as travas dele.
MARGEM_TETO_PCT = 0.40


def _num(valor):
    try:
        if valor is None or isinstance(valor, bool):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _ts_epoch(valor):
    if valor is None:
        return None
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        return float(texto)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(
            texto.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def dia_civil_br(ts_epoch):
    """date do dia civil America/Sao_Paulo (-03) de um epoch, ou None."""
    ts = _num(ts_epoch)
    if ts is None:
        return None
    return (datetime.fromtimestamp(ts, tz=timezone.utc)
            - timedelta(hours=3)).date()


def hoje_br(agora_epoch=None):
    import time
    agora = float(agora_epoch) if agora_epoch is not None else time.time()
    return dia_civil_br(agora)


def trades_do_dia(historico, dia):
    """Trades fechados no dia civil ``dia`` (date), ordenados por saida."""
    if not isinstance(historico, list):
        return []
    fora = []
    for t in historico:
        if not isinstance(t, dict):
            continue
        sai = _ts_epoch(t.get("saida_ts"))
        if sai is None or dia_civil_br(sai) != dia:
            continue
        fora.append({
            "simbolo": t.get("simbolo") or "?",
            "lado": t.get("lado") or "?",
            "liquido": _num(t.get("liquido")),
            "saida_ts": sai,
            "motivo_saida": t.get("motivo_saida"),
            "saldo_apos": _num(t.get("saldo_apos"))
            if _num(t.get("saldo_apos")) is not None
            else _num(t.get("saldo")),
        })
    fora.sort(key=lambda x: x["saida_ts"])
    return fora


def agregar_dia(historico, dia):
    """Resumo de um dia: {dia, n, liquido|None, trades, saldo_fecho|None}.

    liquido None = sem registro naquele dia (nenhum fechamento ou
    nenhum liquido legivel). saldo_fecho so vem de saldo_apos/saldo
    gravado no ultimo trade do dia; sem isso, None (sem registro).
    """
    trades = trades_do_dia(historico, dia)
    liquidos = [t["liquido"] for t in trades if t["liquido"] is not None]
    saldo_fecho = None
    for t in reversed(trades):
        if t["saldo_apos"] is not None:
            saldo_fecho = t["saldo_apos"]
            break
    return {
        "dia": dia,
        "n": len(trades),
        "liquido": round(sum(liquidos), 4) if liquidos else None,
        "trades": trades,
        "saldo_fecho": saldo_fecho,
    }


def dias_com_registro(historico):
    """Lista ordenada de dates com pelo menos um fechamento."""
    dias = set()
    if isinstance(historico, list):
        for t in historico:
            if isinstance(t, dict):
                d = dia_civil_br(_ts_epoch(t.get("saida_ts")))
                if d is not None:
                    dias.add(d)
    return sorted(dias)


def navegar(dia, delta, hoje):
    """Dia anterior/proximo, nunca alem de hoje."""
    novo = dia + timedelta(days=int(delta))
    return min(novo, hoje)


def distancia_meta(liquido, meta=META_PISO_USDT):
    """{meta, falta, bateu} — falta 0 quando bateu; None sem liquido."""
    if liquido is None:
        return {"meta": meta, "falta": None, "bateu": None}
    falta = round(max(0.0, meta - liquido), 4)
    return {"meta": meta, "falta": falta, "bateu": liquido >= meta}


def percentual_meta(liquido, meta=META_PISO_USDT):
    """{pct_atingido, pct_falta} da meta-piso, em % (1 casa).

    Dia zerado = falta 100%; liquido sobe, pct_falta diminui; liquido
    negativo = pct_falta > 100 (mostra o extra a recuperar); meta
    batida = pct_falta 0. Sem liquido (sem registro) = None/None.
    """
    liq = _num(liquido)
    if liq is None or not meta:
        return {"pct_atingido": None, "pct_falta": None}
    atingido = round(100.0 * liq / meta, 1)
    falta = round(max(0.0, 100.0 * (meta - liq) / meta), 1) \
        if liq < meta else 0.0
    return {"pct_atingido": atingido, "pct_falta": falta}


def margem_dia(saldo, posicao=None):
    """{teto, em_uso, livre} em USDT, ou None sem saldo.

    teto = saldo x 40% (teto por entrada). em_uso so vem da posicao
    aberta se ela trouxer margem gravada (margem/margin/margem_usdt);
    sem esse dado, em_uso None e livre = teto (nunca chute).
    """
    s = _num(saldo)
    if s is None:
        return None
    teto = round(s * MARGEM_TETO_PCT, 2)
    em_uso = None
    if isinstance(posicao, dict):
        for chave in ("margem", "margin", "margem_usdt", "margem_em_uso"):
            em_uso = _num(posicao.get(chave))
            if em_uso is not None:
                break
    livre = round(teto - em_uso, 2) if em_uso is not None else teto
    return {"teto": teto, "em_uso": em_uso, "livre": livre,
            "teto_pct": MARGEM_TETO_PCT}


def recuperacao(historico, dia, meta=META_PISO_USDT):
    """Quanto o dia anterior com registro ficou abaixo da meta.

    Devolve {dia_anterior, liquido_anterior, falta_anterior} ou None
    quando nao ha dia anterior com registro ou ele bateu a meta.
    E a leitura honesta da "recuperacao": so com numeros do historico,
    sem meta dobrada hardcoded de nenhum dia especifico.
    """
    anteriores = [d for d in dias_com_registro(historico) if d < dia]
    if not anteriores:
        return None
    ant = agregar_dia(historico, anteriores[-1])
    if ant["liquido"] is None or ant["liquido"] >= meta:
        return None
    return {
        "dia_anterior": anteriores[-1],
        "liquido_anterior": ant["liquido"],
        "falta_anterior": round(meta - ant["liquido"], 4),
    }


def montar_painel(historico, bloco_hoje, dia, hoje=None,
                  meta=META_PISO_USDT):
    """Dict completo do painel para ``dia`` (date).

    ``historico``: lista de trades ou None (leitura falhou).
    ``bloco_hoje``: dict de zeus_painel_trader.montar_bloco (saldo,
    leque, posicao_aberta, lido_as) — so usado quando dia == hoje.
    """
    hoje = hoje or hoje_br()
    eh_hoje = (dia == hoje)
    bloco = bloco_hoje if isinstance(bloco_hoje, dict) else {}
    historico_ok = isinstance(historico, list)
    resumo = agregar_dia(historico, dia) if historico_ok else {
        "dia": dia, "n": 0, "liquido": None, "trades": [],
        "saldo_fecho": None}
    dist = distancia_meta(resumo["liquido"], meta)
    rec = recuperacao(historico, dia, meta) if historico_ok else None

    saldo = None
    saldo_ts = None
    if eh_hoje:
        s = bloco.get("saldo") or {}
        saldo = _num(s.get("valor"))
        saldo_ts = s.get("ts")
    if saldo is None:
        saldo = resumo["saldo_fecho"]

    leque = []
    posicao = None
    if eh_hoje:
        vagas = (bloco.get("leque") or {}).get("vagas") or []
        for v in vagas:
            par = v.get("par") if isinstance(v, dict) else v
            if par:
                leque.append(str(par))
        posicao = bloco.get("posicao_aberta")

    return {
        "dia": dia,
        "eh_hoje": eh_hoje,
        "historico_ok": historico_ok,
        "saldo": saldo,
        "saldo_ts": saldo_ts,
        "liquido": resumo["liquido"],
        "n_trades": resumo["n"],
        "trades": resumo["trades"],
        "meta": dist["meta"],
        "falta_meta": dist["falta"],
        "bateu_meta": dist["bateu"],
        "recuperacao": rec,
        "percentual": percentual_meta(resumo["liquido"], meta),
        "margem": margem_dia(saldo, posicao if eh_hoje else None),
        "leque": leque,
        "posicao_aberta": posicao,
        "lido_as": bloco.get("lido_as") if eh_hoje else None,
    }


# ---------------------------------------------------------------------
# Visual (HTML/CSS) — mesmo desenho do painel aprovado pelo Danilo
# (print 13/12 11:41): tema escuro, cards arredondados, numero
# gigante verde/vermelho, barra amarela da meta, cards Saldo/Posicao
# lado a lado e chips do leque. Funcao PURA: recebe o dict de
# montar_painel e devolve HTML; todo valor dinamico e escapado.
# ---------------------------------------------------------------------

_DIAS_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


def _fmt_br(valor, casas=2):
    """4679.59 -> '4.679,59' (pt-BR)."""
    if valor is None:
        return None
    txt = "%.*f" % (casas, abs(float(valor)))
    inteiro, _, frac = txt.partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return ".".join(reversed(grupos)) + ("," + frac if casas else "")


def _fmt_usd(valor, sinal=False):
    if valor is None:
        return None
    prefixo = ""
    if valor < 0:
        prefixo = "−"
    elif sinal:
        prefixo = "+"
    return "%sUS$ %s" % (prefixo, _fmt_br(valor))


def _fmt_pct(valor):
    """80.133 -> '80,1%'; -34.5 -> '−34,5%'."""
    if valor is None:
        return "—"
    sinal = "−" if valor < 0 else ""
    return "%s%s%%" % (sinal, _fmt_br(valor, casas=1))


def _pct(parte, todo):
    if parte is None or not todo:
        return 0.0
    return max(0.0, min(100.0, 100.0 * float(parte) / float(todo)))


def titulo_dia(p):
    """'Hoje · dom, 13/12' ou 'sáb, 12/12' para dia anterior."""
    dia = p["dia"]
    base = "%s, %s" % (_DIAS_SEMANA[dia.weekday()],
                       dia.strftime("%d/%m"))
    return ("Hoje · " + base) if p.get("eh_hoje") else base


_CSS_PAINEL = """
<style>
.zpm{font-family:-apple-system,'Segoe UI',Roboto,sans-serif;color:#e8ecf4;
 max-width:640px;margin:0 auto}
.zpm-topo{display:flex;justify-content:space-between;align-items:flex-start;
 gap:12px}
.zpm-titulo{font-size:clamp(22px,6vw,30px);font-weight:700;line-height:1.15}
.zpm-leitura{color:#8b94a9;font-size:15px;margin-top:4px}
.zpm-card{background:#141c2e;border-radius:22px;padding:20px 22px;
 margin-top:16px}
.zpm-rotulo{color:#8b94a9;font-size:15px}
.zpm-numero{font-size:clamp(44px,13vw,68px);font-weight:800;line-height:1.1;
 margin:6px 0 14px;letter-spacing:-1px}
.zpm-verde{color:#2fdc5c}.zpm-vermelho{color:#ff5252}.zpm-cinza{color:#8b94a9}
.zpm-trilho{background:#232f4a;border-radius:99px;height:12px;overflow:hidden}
.zpm-barra{background:#ffb300;height:100%;border-radius:99px}
.zpm-trilho-fino{height:7px;margin-top:10px}
.zpm-barra-rec{background:#7d8aa8;height:100%;border-radius:99px}
.zpm-falta{font-size:clamp(17px,4.6vw,21px);margin-top:14px;color:#8b94a9}
.zpm-falta b{color:#fff}
.zpm-divisoria{border-top:1px solid #232f4a;margin:18px 0 14px}
.zpm-rec{display:flex;justify-content:space-between;gap:16px;
 font-size:15px;color:#8b94a9}
.zpm-rec .zpm-rec-val{text-align:right;color:#c6cddd}
.zpm-dupla{display:flex;gap:14px}
.zpm-dupla .zpm-card{flex:1 1 0;min-width:0}
.zpm-valor{font-size:clamp(24px,7vw,34px);font-weight:700;margin:6px 0 2px;
 white-space:nowrap}
.zpm-sub{color:#8b94a9;font-size:14px}
.zpm-chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}
.zpm-chip{background:#1d2740;border-radius:99px;padding:8px 18px;
 font-weight:600;font-size:15px}
.zpm-trade{display:flex;justify-content:space-between;gap:12px;
 padding:9px 0;border-top:1px solid #232f4a;font-size:15px}
.zpm-trade:first-of-type{border-top:none}
.zpm-barra-neg{background:#ff5252;height:100%;border-radius:99px}
.zpm-barra-ok{background:#2fdc5c;height:100%;border-radius:99px}
.zpm-pct{display:flex;justify-content:space-between;align-items:baseline;
 gap:16px;margin-top:14px}
.zpm-pct-num{font-size:clamp(30px,9vw,42px);font-weight:800;line-height:1.1}
.zpm-pct-sub{color:#8b94a9;font-size:14px;text-align:right}
</style>
"""


def montar_html(p):
    """HTML completo do painel (sem topo/botoes: o app poe o titulo,
    o Atualizar e a navegacao; aqui vai leitura + cards)."""
    import html as _html
    esc = _html.escape
    liquido = p.get("liquido")
    meta = p.get("meta") or META_PISO_USDT
    partes = [_CSS_PAINEL, '<div class="zpm">']

    if p.get("eh_hoje") and p.get("lido_as"):
        lido = str(p["lido_as"])
        hora = lido.split()[-1] if " " in lido else lido
        partes.append('<div class="zpm-leitura">Leitura das %s · '
                      'registros do Zeus</div>' % esc(hora))
    if not p.get("historico_ok", True):
        partes.append('<div class="zpm-leitura">⚠️ Não consegui ler o '
                      'histórico de trades agora — sem número '
                      'inventado.</div>')

    # Card principal: liquido do dia + barra da meta + recuperacao.
    if liquido is None:
        numero = '<div class="zpm-numero zpm-cinza">sem registro</div>'
        falta_html = ('<div class="zpm-falta">Nenhum trade fechado '
                      'neste dia.</div>')
        pct_meta = 0.0
    else:
        cor = "zpm-verde" if liquido >= 0 else "zpm-vermelho"
        numero = ('<div class="zpm-numero %s">%s</div>'
                  % (cor, esc(_fmt_usd(liquido, sinal=True))))
        pct_meta = _pct(liquido, meta)
        if p.get("bateu_meta"):
            falta_html = ('<div class="zpm-falta"><b>Meta batida ✅</b> '
                          'piso de %s</div>' % esc(_fmt_usd(meta)))
        else:
            falta_html = ('<div class="zpm-falta"><b>Faltam %s</b> '
                          'para o piso de %s</div>'
                          % (esc(_fmt_usd(p.get("falta_meta"))),
                             esc(_fmt_usd(meta))))
    # Barra: amarela no caminho, verde meta batida, vermelha discreta
    # (largura do prejuizo sobre a meta) quando o dia esta negativo.
    if liquido is not None and liquido < 0:
        barra_cls, barra_pct = "zpm-barra-neg", _pct(-liquido, meta)
    elif p.get("bateu_meta"):
        barra_cls, barra_pct = "zpm-barra-ok", 100.0
    else:
        barra_cls, barra_pct = "zpm-barra", pct_meta
    partes.append(
        '<div class="zpm-card"><div class="zpm-rotulo">Líquido do '
        'dia</div>%s<div class="zpm-trilho"><div class="%s" '
        'style="width:%.1f%%"></div></div>%s'
        % (numero, barra_cls, barra_pct, falta_html))

    # Falta bater hoje: % da meta que ainda falta (diminui conforme
    # o lucro entra; >100% em dia negativo; 0% meta batida).
    perc = p.get("percentual") or {}
    if perc.get("pct_falta") is not None:
        falta_pct = perc["pct_falta"]
        atingido = perc.get("pct_atingido")
        if p.get("bateu_meta"):
            pct_html = ('<div class="zpm-pct"><div><div class="zpm-rotulo">'
                        'Falta bater hoje</div><div class="zpm-pct-num '
                        'zpm-verde">0%%</div></div><div class="zpm-pct-sub">'
                        'meta batida ✅<br>%s atingido</div></div>'
                        % esc(_fmt_pct(atingido)))
        else:
            cor_pct = "zpm-vermelho" if falta_pct > 100 else ""
            rotulo_pct = ("Falta bater hoje" if p.get("eh_hoje")
                          else "Faltou bater neste dia")
            pct_html = ('<div class="zpm-pct"><div><div class="zpm-rotulo">'
                        '%s</div><div class="zpm-pct-num %s">%s</div></div>'
                        '<div class="zpm-pct-sub">%s atingido<br>da meta '
                        'de %s</div></div>'
                        % (esc(rotulo_pct), cor_pct,
                           esc(_fmt_pct(falta_pct)),
                           esc(_fmt_pct(atingido)),
                           esc(_fmt_usd(meta))))
        partes.append(pct_html)

    rec = p.get("recuperacao")
    if rec and rec.get("falta_anterior"):
        total = rec["falta_anterior"]
        feito = max(0.0, liquido or 0.0)
        resta = max(0.0, total - feito)
        if resta <= 0:
            rec_val = "recuperado ✅ de %s" % _fmt_usd(total)
        else:
            rec_val = "faltam %s de %s" % (_fmt_usd(resta),
                                           _fmt_usd(total))
        partes.append(
            '<div class="zpm-divisoria"></div><div class="zpm-rec">'
            '<div>Recuperação do<br>que faltou</div>'
            '<div class="zpm-rec-val">%s</div></div>'
            '<div class="zpm-trilho zpm-trilho-fino">'
            '<div class="zpm-barra-rec" style="width:%.1f%%"></div>'
            '</div>' % (esc(rec_val), _pct(feito, total)))
    partes.append('</div>')

    # Saldo + Posicao lado a lado.
    saldo = p.get("saldo")
    if saldo is None:
        saldo_html, saldo_cor = "sem registro", ""
    elif saldo < 0:
        saldo_html, saldo_cor = "−" + _fmt_br(saldo), " zpm-vermelho"
    else:
        saldo_html, saldo_cor = _fmt_br(saldo), ""
    pos = p.get("posicao_aberta") if p.get("eh_hoje") else None
    if pos:
        simbolo = str(pos.get("simbolo") or "?").replace("USDT", "")
        pos_html = esc(simbolo)
        pos_sub = esc(str(pos.get("lado") or "posição aberta"))
    elif p.get("eh_hoje"):
        pos_html, pos_sub = "Nenhuma", "aguardando setup"
    else:
        pos_html, pos_sub = "—", "dia anterior"
    partes.append(
        '<div class="zpm-dupla">'
        '<div class="zpm-card"><div class="zpm-rotulo">Saldo</div>'
        '<div class="zpm-valor%s">%s</div><div class="zpm-sub">USDT'
        '</div></div>'
        '<div class="zpm-card"><div class="zpm-rotulo">Posição</div>'
        '<div class="zpm-valor">%s</div><div class="zpm-sub">%s</div>'
        '</div></div>' % (saldo_cor, esc(saldo_html), pos_html, pos_sub))

    # Margem do dia: teto por entrada (40% do saldo) e margem livre;
    # com posicao aberta e margem gravada, mostra em uso x livre.
    margem = p.get("margem")
    if margem:
        if margem.get("em_uso") is not None:
            marg_val = _fmt_usd(margem["livre"])
            marg_sub = ("livre · em uso %s de teto %s (40%% por entrada)"
                        % (_fmt_usd(margem["em_uso"]),
                           _fmt_usd(margem["teto"])))
            marg_rotulo = "Margem livre"
        else:
            marg_val = _fmt_usd(margem["teto"])
            marg_sub = "teto de 40% do saldo por entrada"
            marg_rotulo = "Margem livre"
        partes.append(
            '<div class="zpm-card"><div class="zpm-rotulo">%s</div>'
            '<div class="zpm-valor">%s</div><div class="zpm-sub">%s'
            '</div></div>' % (esc(marg_rotulo), esc(marg_val),
                              esc(marg_sub)))
    elif p.get("eh_hoje"):
        partes.append(
            '<div class="zpm-card"><div class="zpm-rotulo">Margem '
            'livre</div><div class="zpm-valor zpm-cinza">sem '
            'registro</div><div class="zpm-sub">sem saldo lido'
            '</div></div>')

    # Leque (hoje) em chips.
    if p.get("eh_hoje") and p.get("leque"):
        chips = "".join(
            '<span class="zpm-chip">%s</span>'
            % esc(str(x).replace("USDT", "")) for x in p["leque"])
        partes.append(
            '<div class="zpm-card"><div class="zpm-rotulo">Leque</div>'
            '<div class="zpm-chips">%s</div></div>' % chips)

    # Trades do dia (dias anteriores): lista simples em card.
    if not p.get("eh_hoje") and p.get("trades"):
        linhas = []
        for t in p["trades"]:
            liq = t.get("liquido")
            cor = ("zpm-verde" if (liq or 0) >= 0 else "zpm-vermelho")
            val = (_fmt_usd(liq, sinal=True) if liq is not None
                   else "líquido ?")
            linhas.append(
                '<div class="zpm-trade"><div>%s %s</div>'
                '<div class="%s"><b>%s</b></div></div>'
                % (esc(str(t.get("simbolo") or "?")
                       .replace("USDT", "")),
                   esc(str(t.get("lado") or "")), cor, esc(val)))
        partes.append(
            '<div class="zpm-card"><div class="zpm-rotulo">Trades do '
            'dia</div>%s</div>' % "".join(linhas))

    partes.append('</div>')
    return "".join(partes)
