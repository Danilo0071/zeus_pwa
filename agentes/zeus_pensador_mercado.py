"""Pensador de Mercado: antecipacao com numero, nao relatorio generico.

Modulo NOVO e isolado (stdlib puro, sem rede, sem B2, sem ordem).
Ele NAO substitui zeus_pensador.py (ideias a cada 6h, dorme com
posicao) nem toca trader/parametro/risco/sizing/stop. Quem chama
injeta um snapshot fresco; ele devolve UMA tese ou WAIT, sempre com
probabilidade, gatilho numerico, invalidacao, moeda/direcao/zona e
tamanho SUGERIDO (sugestao para o grupo/Muse; quem dimensiona e o
trader, dentro das travas vigentes).

Principios (ordem Danilo 19/12/2026):
* mercado envolve tudo: baleia/stablecoin, ETF, funding/OI/
  liquidacao, DXY/juros/ouro/petroleo, sessoes, guerra/sancoes,
  leis com data, unlock e catalisador por moeda;
* comprar no boato COM fonte/hora, vender/reduzir no fato;
* sem fonte ou velho = nao antecipa nada (confianca cortada);
* probabilidade honesta com teto: nunca >78% num ciclo de 20 min;
* toda tese nasce com invalidacao e entra no placar (Brier) para
  calibrar depois com fantasmas/resultado, nao com opiniao.
"""

import json
import math
from datetime import datetime, timedelta, timezone

BRASILIA = timezone(timedelta(hours=-3))
CADENCIA_ATIVA_SEG = 20 * 60
CADENCIA_CALMA_SEG = 60 * 60
CADENCIA_ANOMALIA_SEG = 5 * 60
PROB_TETO = 0.78
RR_MIN = 1.8
SPREAD_MAX_PCT = 0.150

# Leis/eventos datados conhecidos (fato publico; atualizar com fonte).
# direcao: efeito esperado em cripto se o evento apertar como previsto.
CALENDARIO_FIXO = (
    {"data": "2027-01-08", "tipo": "lei", "moeda": "USDT",
     "titulo": "UE/ESMA: fim de servico/custodia USDT nao-MiCA",
     "fonte": "ESMA 08/10/2026", "direcao": -1, "probabilidade": 0.9},
    {"data": "2027-01-18", "tipo": "lei", "moeda": "USDT",
     "titulo": "EUA/GENIUS Act: vigencia emissor estrangeiro",
     "fonte": "GENIUS Act PL 119-27", "direcao": -1,
     "probabilidade": 0.9},
)

__all__ = ["avaliar_antecipacao", "cadencia_seg", "sessoes_abertas",
           "score_macro", "prompt_sintese", "parsear_sintese_llm",
           "placar_brier", "CALENDARIO_FIXO"]


def _num(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _dt(v):
    if isinstance(v, datetime):
        d = v
    elif isinstance(v, (int, float)):
        d = datetime.fromtimestamp(v, tz=timezone.utc)
    elif isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=BRASILIA)
    return d.astimezone(BRASILIA)


def sessoes_abertas(agora=None):
    """Sessoes relevantes em horario de Brasilia (aprox. uteis)."""
    d = _dt(agora) or datetime.now(BRASILIA)
    h = d.hour + d.minute / 60.0
    uteis = d.weekday() < 5
    return {
        "asia_japao": h >= 21 or h < 3,
        "russia_moscou": 4 <= h < 13,
        "europa": uteis and 5 <= h < 13.5,
        "eua_etf_bolsa": uteis and 11.5 <= h < 18,
        "fim_de_semana_sem_etf": not uteis,
    }


def cadencia_seg(snapshot):
    """20 min com vaga/posicao/evento perto; 5 min em anomalia;
    60 min calmo. Nunca bloqueia o trader: e so o relogio do ciclo."""
    s = snapshot if isinstance(snapshot, dict) else {}
    m = s.get("mercado") or {}
    peg = _num(m.get("usdt_peg"))
    if peg is not None and (peg < 0.995 or peg > 1.002):
        return CADENCIA_ANOMALIA_SEG
    if _num(m.get("volume_5m_x")) is not None and _num(m.get("volume_5m_x")) >= 5:
        return CADENCIA_ANOMALIA_SEG
    if s.get("vaga_livre") or s.get("posicao_aberta"):
        return CADENCIA_ATIVA_SEG
    agora = _dt(s.get("agora")) or datetime.now(BRASILIA)
    for ev in list(s.get("eventos") or []) + list(CALENDARIO_FIXO):
        d = _dt(ev.get("data")) if isinstance(ev, dict) else None
        if d and 0 <= (d - agora).total_seconds() <= 24 * 3600:
            return CADENCIA_ATIVA_SEG
    return CADENCIA_CALMA_SEG


def _frescor(sinal, agora):
    """Peso 0..1 por idade e fonte. Sem fonte/hora nao antecipa."""
    if not isinstance(sinal, dict):
        return 0.0
    ts = _dt(sinal.get("ts") or sinal.get("publicado_em"))
    if ts is None or not (sinal.get("fonte") or sinal.get("url")):
        return 0.25
    idade_h = max(0.0, (agora - ts).total_seconds() / 3600.0)
    if idade_h <= 2:
        return 1.0
    if idade_h <= 6:
        return 0.8
    if idade_h <= 24:
        return 0.45
    return 0.0


def score_macro(mercado):
    """Score -1..+1 (risk-on cripto) + motivos numericos.

    Cada termo e limitado: nenhum indicador sozinho manda na tese.
    Ausente = 0 e entra em 'faltando' (nunca inventa o numero)."""
    m = mercado if isinstance(mercado, dict) else {}
    termos, faltando = [], []

    def add(nome, valor, peso, escala, motivo):
        if valor is None:
            faltando.append(nome)
            return
        t = _clamp(valor / escala, -1.0, 1.0) * peso
        termos.append({"nome": nome, "contribuicao": round(t, 4),
                       "valor": valor, "motivo": motivo})

    add("usdt_supply_7d_pct", _num(m.get("usdt_supply_7d_pct")), .18, 1.0,
        "emissao stablecoin = polvora nova; queima = drenagem")
    peg = _num(m.get("usdt_peg"))
    if peg is None:
        faltando.append("usdt_peg")
    elif peg < 0.995:
        termos.append({"nome": "usdt_peg", "contribuicao": -0.20,
                       "valor": peg, "motivo": "peg <0,995: pressao de saida"})
    elif peg > 1.002:
        termos.append({"nome": "usdt_peg", "contribuicao": -0.10,
                       "valor": peg, "motivo": "peg >1,002: demanda desesperada"})
    add("etf_btc_eth_3d_usd_mi", _num(m.get("etf_btc_eth_3d_usd_mi")),
        .18, 500.0, "fluxo ETF 3d: dinheiro institucional")
    dxy = _num(m.get("dxy_1d_pct"))
    add("dxy_1d_pct", -dxy if dxy is not None else None, .12, 0.7,
        "DXY caindo ajuda cripto; subindo aperta")
    juros = _num(m.get("juros10a_1d_bp"))
    add("juros10a_1d_bp", -juros if juros is not None else None,
        .10, 10.0, "juro longo subindo = desconto maior p/ risco")
    add("ouro_1d_pct", _num(m.get("ouro_1d_pct")), .05, 1.5,
        "ouro forte com DXY fraco = fuga do dolar; sozinho e neutro")
    petro = _num(m.get("petroleo_1d_pct"))
    add("petroleo_1d_pct", -abs(petro) if petro is not None else None,
        .07, 4.0, "choque de petroleo/Hormuz aperta risco no curto prazo")
    liq_short = _num(m.get("liquidacoes_short_pct_24h"))
    if liq_short is not None:
        # Squeeze ja queimou short: combustivel menor, nao euforia.
        c = -0.08 if liq_short >= 75 else (0.05 if liq_short >= 55 else 0.0)
        termos.append({"nome": "liquidacoes_short_pct_24h",
                       "contribuicao": c, "valor": liq_short,
                       "motivo": "short liquidado = squeeze gasto ou vivo"})
    else:
        faltando.append("liquidacoes_short_pct_24h")
    fund = _num(m.get("funding_btc_pct_8h"))
    if fund is not None:
        c = -0.10 if fund > 0.05 else (0.08 if fund < -0.02 else 0.0)
        termos.append({"nome": "funding_btc_pct_8h", "contribuicao": c,
                       "valor": fund,
                       "motivo": "funding extremo = posicao lotada"})
    else:
        faltando.append("funding_btc_pct_8h")
    total = _clamp(sum(t["contribuicao"] for t in termos), -1.0, 1.0)
    return {"score": round(total, 4), "termos": termos,
            "faltando": faltando}


def _eventos(snapshot, agora):
    evs = []
    for ev in list(snapshot.get("eventos") or []) + list(CALENDARIO_FIXO):
        if not isinstance(ev, dict):
            continue
        d = _dt(ev.get("data"))
        if d is None:
            continue
        dias = (d.date() - agora.date()).days
        if dias < -1 or dias > 45:
            continue
        prob = _clamp(_num(ev.get("probabilidade")) or 0.5, 0.0, 1.0)
        # Boato/fato: 14..2 dias antes = janela de antecipacao;
        # dia do fato = realizar/reduzir, nao perseguir.
        if 2 <= dias <= 14:
            fase, peso = "boato", 1.0
        elif -1 <= dias <= 1:
            fase, peso = "fato", -0.7
        elif dias > 14:
            fase, peso = "longe", 0.35
        else:
            fase, peso = "passado", 0.0
        evs.append({
            "data": d.date().isoformat(), "dias": dias, "fase": fase,
            "tipo": str(ev.get("tipo") or "evento")[:30],
            "moeda": str(ev.get("moeda") or "")[:20].upper(),
            "titulo": str(ev.get("titulo") or "")[:160],
            "fonte": str(ev.get("fonte") or "")[:120],
            "direcao": _clamp(_num(ev.get("direcao")) or 0.0, -1, 1),
            "probabilidade": prob,
            "peso": round(peso * prob, 4),
        })
    return sorted(evs, key=lambda e: abs(e["dias"]))


def _sinais_moeda(snapshot, par, agora):
    moeda = par.replace("USDT", "")
    total, usados = 0.0, []
    for s in snapshot.get("sinais") or []:
        if not isinstance(s, dict):
            continue
        alvo = str(s.get("moeda") or s.get("par") or "").upper()
        if alvo and alvo not in (moeda, par, "MERCADO", "BTC", "ETH"):
            continue
        peso = _frescor(s, agora)
        if peso == 0:
            continue
        conf = _clamp(_num(s.get("confianca")) or 0.5, 0.0, 1.0)
        if not (s.get("fonte") or s.get("url")):
            conf = min(conf, 0.4)
        direcao = _clamp(_num(s.get("direcao")) or 0.0, -1, 1)
        forca = _clamp(_num(s.get("forca")) or 0.5, 0.0, 1.0)
        contrib = direcao * forca * conf * peso
        # Sinal de mercado vale metade para moeda especifica.
        if alvo in ("MERCADO", "BTC", "ETH") and moeda not in ("BTC", "ETH"):
            contrib *= 0.5
        total += contrib
        usados.append({"titulo": str(s.get("titulo") or "")[:140],
                       "fonte": str(s.get("fonte") or "")[:100],
                       "contribuicao": round(contrib, 4)})
    return _clamp(total, -1.0, 1.0), usados


def _gates(cand, direcao):
    """Gates duros existentes. Falhou = WAIT, sem excecao nova."""
    falhas = []
    preco, zmin, zmax = (_num(cand.get("preco")), _num(cand.get("zona_min")),
                         _num(cand.get("zona_max")))
    if preco is None or zmin is None or zmax is None:
        falhas.append("sem preco/zona")
    elif not (zmin <= preco <= zmax):
        falhas.append("fora da zona (nao perseguir)")
    rr = _num(cand.get("rr_liquido"))
    if rr is None or rr < RR_MIN:
        falhas.append("RR liquido <1,8")
    spread = _num(cand.get("spread_pct"))
    if spread is None or spread > SPREAD_MAX_PCT:
        falhas.append("spread demo >0,150% ou ausente")
    funding = _num(cand.get("funding_pct_8h"))
    if funding is None:
        falhas.append("funding ausente (fail-closed)")
    elif direcao > 0 and funding > 0.10:
        falhas.append("funding contra long >0,10%/8h")
    elif direcao < 0 and funding < -0.10:
        falhas.append("funding contra short <-0,10%/8h")
    vol = _num(cand.get("volume_ratio"))
    if vol is not None and vol < 0.85 and not cand.get("catalisador"):
        falhas.append("volume <0,85 sem catalisador")
    return falhas


def avaliar_antecipacao(snapshot):
    """Snapshot fresco -> tese unica ou WAIT. Nunca levanta excecao."""
    try:
        s = snapshot if isinstance(snapshot, dict) else {}
        agora = _dt(s.get("agora")) or datetime.now(BRASILIA)
        macro = score_macro(s.get("mercado"))
        eventos = _eventos(s, agora)
        avaliados = []
        for cand in s.get("candidatos") or []:
            if not isinstance(cand, dict) or not cand.get("par"):
                continue
            par = str(cand["par"]).upper()
            sinal, usados = _sinais_moeda(s, par, agora)
            moeda = par.replace("USDT", "")
            ev_moeda = sum(e["direcao"] * e["peso"] for e in eventos
                           if e["moeda"] in (moeda, "MERCADO"))
            ev_moeda = _clamp(ev_moeda, -1.0, 1.0)
            tecnico = _clamp(_num(cand.get("score_tecnico")) or 0.0,
                             -4, 4) / 4.0
            conviccao = _clamp(0.35 * macro["score"] + 0.30 * sinal
                               + 0.20 * ev_moeda + 0.15 * tecnico,
                               -1.0, 1.0)
            direcao = 1 if conviccao >= 0 else -1
            falhas = _gates(cand, direcao)
            # Probabilidade calibrada e com teto; gate falho nao vira tese.
            prob = _clamp(0.50 + 0.35 * abs(conviccao), 0.50, PROB_TETO)
            if macro["faltando"]:
                prob -= min(0.08, 0.01 * len(macro["faltando"]))
            avaliados.append({
                "par": par, "direcao": "LONG" if direcao > 0 else "SHORT",
                "conviccao": round(conviccao, 4),
                "probabilidade": round(_clamp(prob, 0.45, PROB_TETO), 4),
                "falhas_gate": falhas, "sinais": usados,
                "zona": [_num(cand.get("zona_min")),
                         _num(cand.get("zona_max"))],
                "preco": _num(cand.get("preco")),
                "volume_ratio": _num(cand.get("volume_ratio")),
                "catalisador": bool(cand.get("catalisador")),
            })
        avaliados.sort(key=lambda a: abs(a["conviccao"]), reverse=True)
        base = {
            "gerado_em": agora.isoformat(timespec="seconds"),
            "cadencia_seg": cadencia_seg(s),
            "sessoes": sessoes_abertas(agora),
            "macro": macro, "eventos_proximos": eventos[:8],
            "avaliados": avaliados,
        }
        vivos = [a for a in avaliados if not a["falhas_gate"]
                 and abs(a["conviccao"]) >= 0.18]
        if not vivos:
            melhor = avaliados[0] if avaliados else None
            base.update({
                "acao": "WAIT", "tese": None,
                "motivo": ("nenhum candidato passou gate+conviccao; "
                           "melhor=%s falhas=%s" % (
                               melhor["par"] if melhor else "nenhum",
                               melhor["falhas_gate"] if melhor else [])),
                "gatilho": "candidato na zona, RR>=1,8, spread<=0,150%, "
                           "funding ok e |conviccao|>=0,18",
                "invalidacao": "WAIT cai se gatilho acima aparecer "
                               "com fonte fresca",
                "tamanho_sugerido_margem_pct": 0,
            })
            return base
        a = vivos[0]
        # Tamanho e SUGESTAO ao grupo; lane volume baixo+catalisador
        # metade, como aprovado. Trader continua dono do sizing.
        tamanho = 40 if abs(a["conviccao"]) >= 0.55 else (
            20 if abs(a["conviccao"]) >= 0.32 else 10)
        if (a["volume_ratio"] is not None and a["volume_ratio"] < 0.85
                and a["catalisador"]):
            tamanho //= 2
        base.update({
            "acao": a["direcao"],
            "tese": "%s %s na zona %s-%s: macro %.2f, sinais %d, "
                    "eventos %d" % (a["par"], a["direcao"], a["zona"][0],
                                    a["zona"][1], macro["score"],
                                    len(a["sinais"]), len(eventos)),
            "par": a["par"], "direcao": a["direcao"],
            "probabilidade": a["probabilidade"],
            "zona": a["zona"], "preco": a["preco"],
            "gatilho": "preco dentro da zona + gates verdes no ciclo",
            "invalidacao": "sair da zona contra a tese, peg USDT "
                           "<0,995, funding extremo contra, ou fonte "
                           "do catalisador desmentida",
            "tamanho_sugerido_margem_pct": tamanho,
            "realizar_no_fato": "evento datado a <=1 dia: reduzir/"
                                "realizar parcial, nao aumentar",
        })
        return base
    except Exception as exc:  # antecipacao nunca derruba o bot
        return {"acao": "WAIT", "tese": None,
                "motivo": "erro interno: %s" % str(exc)[:140],
                "tamanho_sugerido_margem_pct": 0}


def prompt_sintese(snapshot, avaliacao):
    """Prompt opcional p/ LLM explicar; numero vem do codigo, nao dele."""
    return (
        "Voce e o Pensador de Mercado do Zeus. Explique em ate 5 linhas "
        "a avaliacao deterministica abaixo. PROIBIDO inventar fonte, "
        "insider, dark web ou numero fora do JSON. Se faltar dado, diga "
        "que falta. Separe fato, inferencia e boato. Termine com "
        "gatilho e invalidacao.\n"
        "Snapshot: " + json.dumps(snapshot, ensure_ascii=False)[:5000]
        + "\nAvaliacao: " + json.dumps(avaliacao, ensure_ascii=False)[:5000]
    )


def parsear_sintese_llm(texto):
    t = str(texto or "").strip()
    return t[:1200] if t else None


def placar_brier(registros):
    """Calibracao: registros [{probabilidade, acertou: bool}]."""
    vals = []
    for r in registros or []:
        if not isinstance(r, dict):
            continue
        p, ok = _num(r.get("probabilidade")), r.get("acertou")
        if p is None or not isinstance(ok, bool):
            continue
        vals.append((p - (1.0 if ok else 0.0)) ** 2)
    if not vals:
        return {"n": 0, "brier": None}
    return {"n": len(vals), "brier": round(sum(vals) / len(vals), 4)}
