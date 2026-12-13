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


def saldo_inicio_dia(saldo, liquido):
    """Saldo do inicio do dia derivado: saldo conhecido (atual de
    hoje ou fecho gravado) menos o liquido do dia. Sem saldo ou sem
    liquido = None (sem registro, nada reconstruido por chute)."""
    s, liq = _num(saldo), _num(liquido)
    if s is None or liq is None:
        return None
    return round(s - liq, 2)


def conta_meta(liquido, saldo_inicio, meta=META_PISO_USDT):
    """Conta do painel da Muse (pedido do Danilo 13/12 11:57).

    margem_falta = quanto falta em US$ para bater a meta (diminui
    conforme o lucro entra; sobe em dia negativo). margem_pct e
    meta_pct sao essa margem e a meta como % do saldo do inicio do
    dia (2 casas); pct_atingido e quanto da meta ja entrou (1 casa);
    variacao_pct e o liquido como % do saldo inicial. Sem saldo
    inicial, os % sobre saldo vao None (sem registro). Sem liquido,
    tudo None.
    """
    liq = _num(liquido)
    if liq is None or not meta:
        return {"margem_falta": None, "margem_pct": None,
                "meta_pct": None, "pct_atingido": None,
                "variacao_pct": None}
    margem = round(max(0.0, meta - liq), 2)
    inicio = _num(saldo_inicio)
    def pct_saldo(v):
        if inicio is None or inicio <= 0:
            return None
        return round(100.0 * v / inicio, 2)
    return {
        "margem_falta": margem,
        "margem_pct": pct_saldo(margem),
        "meta_pct": pct_saldo(meta),
        "pct_atingido": round(100.0 * liq / meta, 1),
        "variacao_pct": pct_saldo(liq),
    }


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
                  meta=META_PISO_USDT, meta_dia=None):
    """Dict completo do painel para ``dia`` (date).

    ``historico``: lista de trades ou None (leitura falhou).
    ``bloco_hoje``: dict de zeus_painel_trader.montar_bloco (saldo,
    leque, posicao_aberta, lido_as) — so usado quando dia == hoje.
    ``meta_dia``: registro de memoria/meta_dia.json (meta do dia e
    recuperacao real gravadas pelo bot, agentes/zeus_meta_dia.py) ou
    None. Quando e do dia exibido, a meta exibida e a dele e a
    recuperacao e o alvo gravado (13/12: faltam 32,20 de 35,18,
    igual ao painel da Muse); sem registro, vale o calculo pelo
    piso do dia anterior com registro.
    """
    hoje = hoje or hoje_br()
    eh_hoje = (dia == hoje)
    bloco = bloco_hoje if isinstance(bloco_hoje, dict) else {}
    historico_ok = isinstance(historico, list)
    resumo = agregar_dia(historico, dia) if historico_ok else {
        "dia": dia, "n": 0, "liquido": None, "trades": [],
        "saldo_fecho": None}
    registro = None
    if isinstance(meta_dia, dict) \
            and str(meta_dia.get("data") or "")[:10] == dia.isoformat():
        meta_reg = _num(meta_dia.get("meta_dia"))
        alvo_reg = _num(meta_dia.get("recuperacao_alvo"))
        if meta_reg is not None and meta_reg > 0 \
                and alvo_reg is not None and alvo_reg >= 0:
            registro = {"meta_dia": round(meta_reg, 2),
                        "recuperacao_alvo": round(alvo_reg, 2)}
            meta = registro["meta_dia"]
    dist = distancia_meta(resumo["liquido"], meta)
    if registro is not None:
        # Mesmo formato de recuperacao(): montar_html faz
        # resta = max(0, falta_anterior - max(0, liquido do dia)).
        rec = ({"dia_anterior": dia - timedelta(days=1),
                "liquido_anterior": _num(meta_dia.get("liquido_ontem")),
                "falta_anterior": registro["recuperacao_alvo"]}
               if registro["recuperacao_alvo"] > 0 else None)
    else:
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
        "meta_dia_registro": registro,
        "saldo_inicio": saldo_inicio_dia(saldo, resumo["liquido"]),
        "conta": conta_meta(resumo["liquido"],
                            saldo_inicio_dia(saldo,
                                             resumo["liquido"]),
                            meta),
        "leque": leque,
        "posicao_aberta": posicao,
        # Leitura do vivo falhou = posicao DESCONHECIDA, nunca
        # "Nenhuma" (13/12 17:06: LTC aberta e painel dizia nenhuma).
        "posicao_desconhecida": bool(
            eh_hoje and not posicao
            and (bloco.get("leitura") or {}).get("vivo") == "falha"),
        "stale_ts": bloco.get("_stale_ts") if eh_hoje else None,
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


def _fmt_pct(valor, casas=1):
    """19.87 -> '19,9%'; 0.257 -> '0,26%' (casas=2)."""
    if valor is None:
        return "—"
    sinal = "−" if valor < 0 else ""
    return "%s%s%%" % (sinal, _fmt_br(valor, casas=casas))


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
 width:100%;max-width:640px;margin:0 auto;box-sizing:border-box}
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
.zpm-selo{background:#3a1620;color:#ff5252;border-radius:99px;
 padding:2px 10px;font-size:12px;font-weight:700;vertical-align:middle;
 margin-left:8px}
.zpm-margem-val{font-size:17px;font-weight:700;color:#fff}
.zpm-margem-sub{color:#8b94a9;font-size:13px;margin-top:2px}

/* Controles do painel (botoes/data do Streamlit) em pill escura,
   escopados SO neste painel: container .st-key-zpm-painel e chaves
   dos widgets painel_meta_* — nao vaza pro resto do app. */
.st-key-zpm-painel{width:100%;max-width:640px;margin:0 auto;
 box-sizing:border-box}
.st-key-zpm-painel [data-testid="stHorizontalBlock"]{gap:10px!important;
 width:100%}
.st-key-zpm-painel [data-testid="stColumn"]{padding:0!important}
.st-key-zpm-painel [data-testid="stButton"],
.st-key-zpm-painel [data-testid="stButton"] button{width:100%!important}
.st-key-zpm-painel [data-testid="stButton"] button,
.st-key-painel_meta_atualizar button,.st-key-painel_meta_ant button,
.st-key-painel_meta_prox button,.st-key-painel_meta_hoje button{
 background:#1d2740!important;color:#e8ecf4!important;
 border:1px solid #2c3a5c!important;border-radius:99px!important;
 padding:6px 14px!important;font-weight:600!important;
 box-shadow:none!important;min-height:38px}
.st-key-zpm-painel [data-testid="stButton"] button:hover,
.st-key-painel_meta_atualizar button:hover,
.st-key-painel_meta_ant button:hover,
.st-key-painel_meta_prox button:hover,
.st-key-painel_meta_hoje button:hover{
 background:#263453!important;color:#fff!important;
 border-color:#3a4c78!important}
.st-key-zpm-painel [data-testid="stButton"] button:disabled,
.st-key-painel_meta_prox button:disabled,
.st-key-painel_meta_hoje button:disabled{
 background:#141c2e!important;color:#5b657d!important;
 border-color:#232f4a!important;opacity:.65}
/* Campo de data: o branco vinha dos divs internos do baseweb
   (wrapper), nao do input — escurecer TODA a arvore interna. */
.st-key-zpm-painel [data-testid="stDateInput"]{width:100%}
.st-key-zpm-painel [data-testid="stDateInput"] div{
 background-color:#1d2740!important;color:#e8ecf4!important;
 border-color:#2c3a5c!important}
.st-key-zpm-painel [data-testid="stDateInput"] > div,
.st-key-zpm-painel [data-testid="stDateInput"] [data-baseweb="input"],
.st-key-zpm-painel [data-testid="stDateInput"] [data-baseweb="base-input"]{
 background:#1d2740!important;border:1px solid #2c3a5c!important;
 border-radius:99px!important;box-shadow:none!important}
.st-key-zpm-painel [data-testid="stDateInput"] input{
 background:transparent!important;color:#e8ecf4!important;
 -webkit-text-fill-color:#e8ecf4!important;caret-color:#e8ecf4;
 color-scheme:dark;border:none!important;box-shadow:none!important}
/* v7: os segmentos da data (2026 / 12 / 13) sao spans/divs internos
   do baseweb com cor propria escura — heranca do pai nao vence a cor
   cascada do filho. Forcar texto claro em TODA a arvore, em todos os
   estados (normal, hover, foco, segmento focado/selecionado). */
.st-key-zpm-painel [data-testid="stDateInput"],
.st-key-zpm-painel [data-testid="stDateInput"] *,
.st-key-zpm-painel [data-testid="stDateInput"]:hover *,
.st-key-zpm-painel [data-testid="stDateInput"]:focus-within *,
.st-key-zpm-painel [data-testid="stDateInput"] *:hover,
.st-key-zpm-painel [data-testid="stDateInput"] *:focus,
.st-key-zpm-painel [data-testid="stDateInput"] [contenteditable],
.st-key-zpm-painel [data-testid="stDateInput"] [role="spinbutton"],
.st-key-zpm-painel [data-testid="stDateInput"] [aria-selected="true"]{
 color:#ffffff!important;-webkit-text-fill-color:#ffffff!important;
 caret-color:#ffffff!important;opacity:1!important;
 text-shadow:none!important}
.st-key-zpm-painel [data-testid="stDateInput"] input::placeholder{
 color:#c6cddd!important;-webkit-text-fill-color:#c6cddd!important;
 opacity:1!important}
.st-key-zpm-painel [data-testid="stDateInput"] ::selection{
 background:#3a4c78!important;color:#ffffff!important;
 -webkit-text-fill-color:#ffffff!important}
.st-key-zpm-painel [data-testid="stDateInput"] svg,
.st-key-zpm-painel [data-testid="stDateInput"] svg *{
 fill:#c6cddd!important;color:#c6cddd!important;
 -webkit-text-fill-color:#c6cddd!important}
</style>
"""


CSS_CONTROLES = _CSS_PAINEL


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
    if p.get("stale_ts"):
        partes.append('<div class="zpm-leitura">⚠️ Leitura ao vivo '
                      'falhou — mostrando a última leitura boa '
                      '(%s).</div>' % esc(str(p["stale_ts"])))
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
    selo = ('<span class="zpm-selo">negativo</span>'
            if liquido is not None and liquido < 0 else "")
    partes.append(
        '<div class="zpm-card"><div class="zpm-rotulo">Líquido do '
        'dia%s</div>%s<div class="zpm-trilho"><div class="%s" '
        'style="width:%.1f%%"></div></div>%s'
        % (selo, numero, barra_cls, barra_pct, falta_html))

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

    # Margem que falta para bater a meta + % sobre o saldo do
    # inicio do dia (conta do painel da Muse): diminui conforme
    # o lucro entra; em dia negativo sobe, em vermelho.
    conta = p.get("conta") or {}
    if conta.get("margem_falta") is not None:
        neg = liquido is not None and liquido < 0
        cor_m = " zpm-vermelho" if neg else (
            " zpm-verde" if p.get("bateu_meta") else "")
        if conta.get("margem_pct") is not None:
            marg_val = "%s · %s do saldo" % (
                _fmt_usd(conta["margem_falta"]),
                _fmt_pct(conta["margem_pct"], casas=2))
        else:
            marg_val = _fmt_usd(conta["margem_falta"])
        atingido = conta.get("pct_atingido")
        if p.get("bateu_meta"):
            marg_sub = "meta batida ✅ · %s da meta" % _fmt_pct(atingido)
        elif atingido is not None and atingido >= 0:
            marg_sub = "%s da meta já entrou" % _fmt_pct(atingido)
        else:
            marg_sub = "%s da meta" % _fmt_pct(atingido)
        if conta.get("meta_pct") is not None:
            marg_sub = ("meta %s = %s do saldo · %s"
                        % (_fmt_usd(meta),
                           _fmt_pct(conta["meta_pct"], casas=2),
                           marg_sub))
        elif not p.get("eh_hoje"):
            marg_sub += " · % do saldo sem registro"
        partes.append(
            '<div class="zpm-divisoria"></div><div class="zpm-rec">'
            '<div>Margem que falta<br>para bater a meta</div>'
            '<div class="zpm-rec-val"><span class="zpm-margem-val%s">'
            '%s</span><div class="zpm-margem-sub">%s</div></div>'
            '</div>' % (cor_m, esc(marg_val), esc(marg_sub)))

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
    elif p.get("posicao_desconhecida"):
        pos_html, pos_sub = "sem leitura", "não consegui ler agora"
    elif p.get("eh_hoje"):
        pos_html, pos_sub = "Nenhuma", "aguardando setup"
    else:
        pos_html, pos_sub = "—", "dia anterior"
    if saldo is not None and liquido is not None:
        var_cor = "zpm-verde" if liquido >= 0 else "zpm-vermelho"
        var_pct = (p.get("conta") or {}).get("variacao_pct")
        var_txt = "%s %s" % (_fmt_usd(liquido, sinal=True),
                             "hoje" if p.get("eh_hoje") else "no dia")
        if var_pct is not None:
            sinal_pct = "+" if var_pct > 0 else ""
            var_txt += " (%s%s)" % (sinal_pct,
                                    _fmt_pct(var_pct, casas=2))
        saldo_sub = ('USDT · <span class="%s">%s</span>'
                     % (var_cor, esc(var_txt)))
    else:
        saldo_sub = "USDT"
    partes.append(
        '<div class="zpm-dupla">'
        '<div class="zpm-card"><div class="zpm-rotulo">Saldo</div>'
        '<div class="zpm-valor%s">%s</div><div class="zpm-sub">%s'
        '</div></div>'
        '<div class="zpm-card"><div class="zpm-rotulo">Posição</div>'
        '<div class="zpm-valor">%s</div><div class="zpm-sub">%s</div>'
        '</div></div>' % (saldo_cor, esc(saldo_html), saldo_sub,
                          pos_html, pos_sub))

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
