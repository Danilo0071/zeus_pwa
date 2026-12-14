# -*- coding: utf-8 -*-
"""Handler REAL de persistência das lições (corrige o PR #241).

O PR #241 criou ``registrar_licao_persistencia.py`` com uma função
simulada ``registrar_licao_real(texto, fonte)`` que devolvia
``ok=True`` com um id inventado, sem gravar nada, sombreando a
função real de ``agentes/zeus_adaptadores_licoes.py`` (PR #240).
Este handler é o contrário disso:

1. Recebe injetadas as funções JÁ EXISTENTES do bot
   (``b2_baixar``/``b2_salvar``/``b2_listar`` de
   ``bot_telegram_loop.py``) — não importa o bot, sem ciclo,
   nenhum segredo novo.
2. Chama a ``registrar_licao_real`` REAL do PR #240 com a
   assinatura exata dela:
   ``registrar_licao_real(b2_baixar, b2_salvar, problema,
   causa_raiz, solucao_aplicada, regra_preventiva, b2_listar=...,
   espelho=..., getenv=..., origem=..., resultado=...)``.
3. Depois da prova interna dela, relê DE NOVO por ID
   (``buscar_licao_por_id``, R2 primeiro) com adaptadores
   recriados e confere o texto EXATO dos campos pedidos.
4. Fail-closed: qualquer falha — função ausente, gravação
   recusada, espelho falho, releitura ausente ou divergente —
   devolve ``ok=False`` com o erro, sem id inventado. ``ok=True``
   só existe com gravação + releitura conferindo.

Ligação no bot (onde o agente da equipe for registrar a lição)::

    from agentes.zeus_handler_persistencia import (
        handler_registrar_licao, formatar_prova)
    r = handler_registrar_licao(b2_baixar, b2_salvar, b2_listar)
    # r == {"ok": True, "id": "LC-...", "fonte": "r2"|"b2", ...}
    # reportar formatar_prova(r) na issue #157

Trade intocado: este módulo não lê nem escreve nada do trader.
"""

try:
    from agentes.zeus_adaptadores_licoes import (
        criar_adaptadores, registrar_licao_real)
    from agentes.zeus_licoes import buscar_licao_por_id
except Exception:  # execução direta dentro de agentes/
    from zeus_adaptadores_licoes import (  # type: ignore
        criar_adaptadores, registrar_licao_real)
    from zeus_licoes import buscar_licao_por_id  # type: ignore

# A lição que o Zeus tem de registrar (defaults do handler).
LICAO_PERSISTENCIA = {
    "problema": "Persistencia das licoes falhava: arquivo local, "
                "assinatura inventada, adaptador dummy e ok simulado",
    "causa_raiz": "Registrar sem gravar de verdade no B2/R2 e sem "
                  "reler por ID conferindo o texto exato",
    "solucao_aplicada": "Handler real ligando b2_baixar/b2_salvar/"
                        "b2_listar do bot a registrar_licao_real "
                        "(PR 240), com releitura por ID",
    "regra_preventiva": "Licao so conta aprendida com ok=True, "
                        "fonte real e releitura por ID conferindo "
                        "o texto exato; falha e ok=False",
    "origem": "equipe-zeus",
    "resultado": "aplicada",
}

_CAMPOS_CONFERIDOS = ("problema", "causa_raiz", "solucao_aplicada",
                      "regra_preventiva", "origem", "resultado")


def _falha(erro, licao_id=None, fonte=None):
    return {"ok": False, "id": licao_id, "fonte": fonte,
            "erro": str(erro), "licao": None}


def handler_registrar_licao(b2_baixar, b2_salvar, b2_listar=None,
                            problema=None, causa_raiz=None,
                            solucao_aplicada=None,
                            regra_preventiva=None,
                            origem=None, resultado=None,
                            espelho=None, getenv=None):
    """Registra a lição pelo caminho real e prova relendo por ID.

    Sem os campos, registra a lição de persistência
    (``LICAO_PERSISTENCIA``). Devolve sempre
    ``{"ok", "id", "fonte", "erro", "licao"}``; nunca levanta e
    nunca inventa id/ok — falha é ``ok=False`` com o erro exato.
    """
    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falha("b2_baixar/b2_salvar do bot nao injetados")
    campos = {
        "problema": problema, "causa_raiz": causa_raiz,
        "solucao_aplicada": solucao_aplicada,
        "regra_preventiva": regra_preventiva,
        "origem": origem, "resultado": resultado,
    }
    for nome, valor in campos.items():
        if valor is None:
            campos[nome] = LICAO_PERSISTENCIA[nome]

    try:
        prova = registrar_licao_real(
            b2_baixar, b2_salvar,
            campos["problema"], campos["causa_raiz"],
            campos["solucao_aplicada"], campos["regra_preventiva"],
            b2_listar=b2_listar, espelho=espelho, getenv=getenv,
            origem=campos["origem"], resultado=campos["resultado"])
    except Exception as exc:
        return _falha("registrar_licao_real levantou: %s" % exc)

    licao = (prova or {}).get("licao") or {}
    licao_id = licao.get("id")
    fonte = (prova or {}).get("fonte_releitura")
    if not (prova or {}).get("ok") or not licao_id:
        return _falha((prova or {}).get("erro")
                      or "prova de persistencia nao confirmou",
                      licao_id=licao_id, fonte=fonte)

    # Releitura independente, adaptadores recriados (como um
    # restart): o que vale é o que está gravado, não o retorno.
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar,
            espelho=espelho, getenv=getenv)
        relida, fonte_relida = buscar_licao_por_id(
            licao_id, r2_get=adaptadores["r2_get"],
            b2_get=adaptadores["b2_get"])
    except Exception as exc:
        return _falha("releitura por ID levantou: %s" % exc,
                      licao_id=licao_id, fonte=fonte)
    if relida is None:
        return _falha("releitura nao achou o id %s" % licao_id,
                      licao_id=licao_id, fonte=fonte_relida)
    divergentes = [c for c in _CAMPOS_CONFERIDOS
                   if relida.get(c) != campos[c]]
    if relida.get("id") != licao_id:
        divergentes.append("id")
    if divergentes:
        return _falha("releitura divergiu nos campos: %s"
                      % ", ".join(divergentes),
                      licao_id=licao_id, fonte=fonte_relida)
    return {"ok": True, "id": licao_id, "fonte": fonte_relida,
            "erro": None, "licao": relida}


def formatar_prova(resultado):
    """Linha de prova pra reportar na #157, sem enfeite."""
    resultado = resultado or {}
    if resultado.get("ok"):
        return "ok=True fonte=%s id=%s" % (
            resultado.get("fonte"), resultado.get("id"))
    return "ok=False erro=%s" % (resultado.get("erro")
                                 or "sem detalhe")
