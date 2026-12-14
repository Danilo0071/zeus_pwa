# -*- coding: utf-8 -*-
"""Registra lição com prova usando adaptadores reais (corrige PR #239).

Sem dummy, sem assinatura inventada: registrar_licao_com_prova real
de agentes/zeus_licoes.py + adaptadores de
agentes/zeus_adaptadores_licoes.py. Quem chama injeta b2_baixar /
b2_salvar / b2_listar já existentes do bot; o R2 vem de
agentes/zeus_r2_espelho.py. Sem segredo novo neste arquivo.
"""

try:
    from agentes.zeus_adaptadores_licoes import registrar_licao_real
    from agentes.zeus_licoes import buscar_licao_por_id
except Exception:
    from zeus_adaptadores_licoes import registrar_licao_real  # type: ignore
    from zeus_licoes import buscar_licao_por_id  # type: ignore


def registrar_e_verificar(b2_baixar, b2_salvar, b2_listar=None,
                          espelho=None, getenv=None):
    """Registra a lição de persistência e confere relendo por ID."""
    prova = registrar_licao_real(
        b2_baixar, b2_salvar,
        problema="Persistencia falhava ao salvar licoes",
        causa_raiz="Adaptadores dummy e assinatura inventada no PR 239",
        solucao_aplicada="Adaptadores reais R2/B2 com prova salvar+reler",
        regra_preventiva="Licao so conta aprendida com releitura por ID",
        b2_listar=b2_listar, espelho=espelho, getenv=getenv,
        origem="equipe-zeus")
    if not prova["ok"]:
        return {"status": "erro", "fonte": prova["fonte_releitura"],
                "id": (prova["licao"] or {}).get("id"),
                "erro": prova["erro"]}
    return {"status": "ok", "fonte": prova["fonte_releitura"],
            "id": prova["licao"]["id"], "erro": None}
