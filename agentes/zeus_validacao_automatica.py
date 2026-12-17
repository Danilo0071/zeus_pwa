"""Validacao automatica do aprendizado do Zeus (ordem Danilo 17/12/2026).

Sim entra AUTOMATICO no aprendizado: o proprio Zeus valida a prova
(ok/fonte/id, read-back, testes) e aprova sozinho, sem esperar Sim/CONFIRMAR
do Danilo. Fail-closed: prova invalida ou ausente bloqueia.

Cercas que NUNCA entram no automatico (continuam do Danilo):
- mudanca direta no app.py
- trader/bot (congelado ate 20/12/2026; regra/parametro/risco)
- segredo, gasto, sair do demo, kill-switch, teto de perda
- qualquer coisa ilicita ou executar codigo baixado
"""
from __future__ import annotations

ESCOPOS_AUTOMATICOS = {"aprendizado", "licao", "codigo_aprendizado"}
FONTES_VALIDAS = {"r2", "b2", "r2+b2", "b2+r2"}

# flags que, se verdadeiras, tiram a proposta do automatico
CERCAS = (
    "toca_app_py",
    "toca_trader",
    "toca_bot_telegram",
    "segredo",
    "gasto",
    "sai_demo",
    "mexe_kill_switch",
    "mexe_teto_perda",
    "ilicito",
    "executa_codigo_baixado",
)


def _testes_ok(prova: dict) -> bool:
    if prova.get("testes_passaram") is True:
        return True
    testes = prova.get("testes")
    if isinstance(testes, dict):
        total = testes.get("total")
        passaram = testes.get("passaram")
        return (
            isinstance(total, int)
            and isinstance(passaram, int)
            and total > 0
            and passaram == total
        )
    return False


def validar_prova_aprendizado(prova, escopo: str = "aprendizado") -> dict:
    """Valida a prova e decide o Sim automatico. Nunca inventa aprovacao."""
    motivos: list[str] = []

    if escopo not in ESCOPOS_AUTOMATICOS:
        motivos.append(f"escopo fora do automatico: {escopo!r} (decisao do Danilo)")
    if not isinstance(prova, dict) or not prova:
        motivos.append("prova ausente")
        return {"aprovado": False, "sim_automatico": False, "motivos": motivos}

    for cerca in CERCAS:
        if prova.get(cerca) is True:
            motivos.append(f"cerca atingida: {cerca} (decisao do Danilo)")

    if prova.get("ok") is not True:
        motivos.append("prova sem ok=True")
    fonte = str(prova.get("fonte") or "").strip().lower()
    if fonte not in FONTES_VALIDAS:
        motivos.append(f"fonte invalida ou ausente: {fonte!r}")
    if not str(prova.get("id") or "").strip():
        motivos.append("prova sem id")
    readback = prova.get("readback_ok", prova.get("readback_registro_ok"))
    if readback is not True:
        motivos.append("sem read-back confirmado")
    if not _testes_ok(prova):
        motivos.append("testes nao provados (passaram != total ou ausentes)")

    aprovado = not motivos
    return {
        "aprovado": aprovado,
        "sim_automatico": aprovado,
        "motivos": motivos or ["prova valida: Sim automatico do Zeus"],
    }
