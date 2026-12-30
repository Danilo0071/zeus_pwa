"""Auto-aceite interno do vigia (Danilo 30/12 19:14).

Candidato qualificado nao espera rodada da Muse nem lote: Argos
(vigia) gera ACEITAR (vaga objeto) + plano completo na mesma
varredura; Angelo/bot alimenta o executor no mesmo ciclo.
Gates identicos aos vigentes (22/12 + localizacao): score alinhado
>=3 no sentido do lado, vol>=0,85, RRliq>=1,8, funding adverso
<=0,05%/8h, spread demo<=0,15% quando medido, sem localizacao
esticada. Margem comum 5 (grande A+ segue caminho proprio).
Funcoes puras, fail-closed, nunca levantam.
"""
import math
from datetime import datetime, timedelta, timezone

BRASILIA = timezone(timedelta(hours=-3))
SCORE_MIN = 3
VOL_MIN = 0.85
RR_MIN = 1.8
FUNDING_ADVERSO_MAX = 0.05
SPREAD_MAX = 0.15
MARGEM_COMUM = 5
VALIDADE_MIN = 90


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def motivo_desqualifica(cand):
    """None = qualificado p/ auto-aceite; texto = gate que barrou."""
    if not isinstance(cand, dict):
        return "candidato invalido"
    par = str(cand.get("par") or "").upper().strip()
    lado = str(cand.get("lado") or "").upper().strip()
    if not par.endswith("USDT") or lado not in ("BUY", "SELL"):
        return "par/lado invalido"
    if cand.get("origem") == "plano_armado":
        return "plano armado segue caminho proprio"
    score = _num(cand.get("score_tecnico"))
    alinhado = score if lado == "BUY" else (-score if score is not None else None)
    if alinhado is None or alinhado < SCORE_MIN:
        return "score alinhado %s < %d" % (alinhado, SCORE_MIN)
    vol = _num(cand.get("vol_ratio"))
    if vol is None or vol < VOL_MIN:
        return "volume %s < %.2f" % (vol, VOL_MIN)
    rr = _num(cand.get("rr_liq"))
    if rr is None or rr < RR_MIN:
        return "RRliq %s < %.1f" % (rr, RR_MIN)
    funding = _num(cand.get("funding_pct"))
    if funding is None:
        return "sem funding fresco"
    adverso = funding if lado == "BUY" else -funding
    if adverso > FUNDING_ADVERSO_MAX:
        return "funding adverso %+.4f%%" % funding
    spread = _num(cand.get("spread_pct"))
    if spread is not None and spread > SPREAD_MAX:
        return "spread demo %.3f%% > %.2f%%" % (spread, SPREAD_MAX)
    # Localizacao (mesmos numeros de zeus_plano_exec.motivo_localizacao)
    var, rsi, dist = (_num(cand.get("variacao_24h_pct")),
                      _num(cand.get("rsi_15m")),
                      _num(cand.get("ema200_dist_pct")))
    cat = cand.get("catalisador")
    if not (isinstance(cat, dict) and cat.get("forte")):
        if lado == "BUY" and ((var is not None and rsi is not None
                               and var > 5.0 and rsi > 65)
                              or (dist is not None and dist > 3.0)):
            return "localizacao LONG esticado"
        if lado == "SELL" and ((var is not None and rsi is not None
                                and var < -5.0 and rsi < 35)
                               or (dist is not None and dist < -3.0)):
            return "localizacao SHORT esticado"
    preco = _num(cand.get("preco"))
    stop, tp = _num(cand.get("stop_pct")), _num(cand.get("tp_pct"))
    if preco is None or preco <= 0 or stop is None or tp is None:
        return "sem preco/stop/tp"
    if not (1.0 <= stop <= 3.0 and tp > 0):
        return "stop fora da faixa larga"
    return None


def montar_auto_aceite(cand, agora_ts):
    """(acao_auto, plano) ou (None, motivo). Plano completo p/
    executor: zona no preco +-0,2%, margem 5, vol_min 0,85,
    origem auto_aceite_interno + validado_interno (ordem Danilo
    30/12; IGNORAR arquivado continua bloqueando a jusante)."""
    motivo = motivo_desqualifica(cand)
    if motivo:
        return None, motivo
    par, lado = cand["par"].upper(), cand["lado"].upper()
    preco = float(cand["preco"])
    agora = datetime.fromtimestamp(float(agora_ts), BRASILIA)
    texto = ("auto-aceite interno Argos: score %+d vol %.2fx RRliq %.2fx "
             "funding %+.4f%% preco %.6g na zona; vaga morta/expirada "
             "troca sem esperar ponte" % (
                 int(cand["score_tecnico"]), cand["vol_ratio"],
                 cand["rr_liq"], cand["funding_pct"], preco))
    plano = {"par": par, "lado": lado,
             "zona_min": round(preco * 0.998, 8),
             "zona_max": round(preco * 1.002, 8),
             "stop_pct": float(cand["stop_pct"]),
             "tp_pct": float(cand["tp_pct"]),
             "margem_max_pct": MARGEM_COMUM, "margem_pct": MARGEM_COMUM,
             "vol_min": VOL_MIN, "motivo": texto[:200],
             "origem": "auto_aceite_interno", "validado_interno": True,
             "criado_em": agora.isoformat(),
             "expira_em": (agora + timedelta(minutes=VALIDADE_MIN)).isoformat()}
    acao = {"acao": "ACEITAR", "par": par,
            "vaga": {"par": par, "motivo": texto[:200]},
            "destravar": True, "motivo": texto}
    return (acao, plano), None


def auto_aceitar_candidatos(candidatos, agora_ts, vagas_livres,
                            ja_tem_plano=None, abertos=None):
    """Top qualificados ate vagas_livres -> (acoes, planos).
    Nao desloca plano vigente nem posicao aberta."""
    acoes, planos = [], []
    ocupados = set(ja_tem_plano or []) | set(abertos or [])
    limite = max(0, int(vagas_livres or 0))
    for cand in (candidatos or []):
        if len(planos) >= limite:
            break
        if not isinstance(cand, dict) or cand.get("par") in ocupados:
            continue
        resultado, _motivo = montar_auto_aceite(cand, agora_ts)
        if resultado is None:
            continue
        acao, plano = resultado
        acoes.append(acao)
        planos.append(plano)
        ocupados.add(plano["par"])
    return acoes, planos
