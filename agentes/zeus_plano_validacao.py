"""Trava de validacao do plano armado (Danilo 19/12: fecha o furo).

Plano AUTO-armado pelo bot (origem auto/auto_replanejado) ou plano
antigo SEM origem validada NAO executa sozinho: so executa com
ACEITAR arquivado da ponte para o mesmo par/direcao dentro da
validade. IGNORAR recente do mesmo par/direcao bloqueia. Plano
manual validado pela Muse (origem manual/manual_muse/muse/
ponte_muse ou validado_muse=True) segue executando na zona com
todos os gates atuais. Funcoes puras, fail-closed, nunca levantam.
"""
import math
import time

ORIGENS_MANUAIS_VALIDADAS = frozenset(
    {"manual", "manual_muse", "muse", "ponte_muse"})
VEREDITO_VALIDADE_SEG = 90 * 60  # mesma validade do plano auto


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def plano_manual_validado(plano):
    """True so p/ plano manual validado pela Muse. Sem origem,
    origem auto ou qualquer outra = nao validado (fail-closed)."""
    if not isinstance(plano, dict):
        return False
    if plano.get("validado_muse") is True:
        return True
    # Auto-aceite interno (Danilo 30/12 19:14): Argos qualifica nos
    # gates e arma sem esperar ponte; IGNORAR recente segue vencendo.
    if (plano.get("validado_interno") is True
            and str(plano.get("origem") or "").strip().lower()
            == "auto_aceite_interno"):
        return True
    origem = str(plano.get("origem") or "").strip().lower()
    return origem in ORIGENS_MANUAIS_VALIDADAS


def motivo_validacao_plano(plano, vereditos=None, agora_ts=None):
    """None = pode executar (demais gates seguem valendo); texto =
    motivo do bloqueio. vereditos: lista de dicts {par, lado, acao,
    ts} arquivados/aplicados da ponte; o mais recente do mesmo
    par/direcao dentro da validade manda."""
    if not isinstance(plano, dict):
        return "validacao_ponte: plano invalido"
    par = str(plano.get("par") or "").upper().strip()
    lado = str(plano.get("lado") or "").upper().strip()
    agora = _num(agora_ts)
    if agora is None:
        agora = time.time()
    ultimo = None
    for v in (vereditos or []):
        if not isinstance(v, dict):
            continue
        if str(v.get("par") or "").upper().strip() != par:
            continue
        if str(v.get("lado") or "").upper().strip() != lado:
            continue
        acao = str(v.get("acao") or "").upper().strip()
        if acao not in ("ACEITAR", "IGNORAR"):
            continue
        ts = _num(v.get("ts"))
        if ts is None or ts > agora or agora - ts > VEREDITO_VALIDADE_SEG:
            continue
        if ultimo is None or ts >= ultimo[0]:
            ultimo = (ts, acao)
    if ultimo is not None and ultimo[1] == "IGNORAR":
        return ("validacao_ponte: IGNORAR arquivado recente p/ %s %s; "
                "vence qualquer plano (manual/auto)" % (par, lado))
    if plano_manual_validado(plano):
        return None
    if ultimo is not None and ultimo[1] == "ACEITAR":
        return None
    return ("validacao_ponte: plano %s %s origem=%s sem ACEITAR "
            "arquivado da ponte; plano automatico nao executa sozinho"
            % (par, lado, plano.get("origem") or "sem_origem"))
