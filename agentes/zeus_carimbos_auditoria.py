import agentes.zeus_carimbos_fluxo as fluxo


def auditar_fluxo(preco_entrada, pico, preco_atual, **kw):
    """Audita o fluxo chamando :func:`agentes.zeus_carimbos_fluxo.registrar_fluxo`.

    O retorno contém o registro original e uma linha *Neuralese* curta que
    inclui ``dt_ms``, ``limite_dt_ms``, ``dentro_limite`` (0 ou 1) e
    ``devolucao_pct``. Nenhuma exceção é lançada caso ``dentro_limite`` seja
    ``False`` – o fluxo apenas é registrado.
    """
    registro = fluxo.registrar_fluxo(preco_entrada, pico, preco_atual, **kw)
    dt_ms = registro.get("dt_ms")
    limite_dt_ms = registro.get("limite_dt_ms")
    dentro = registro.get("dentro_limite")
    devolucao = registro.get("devolucao_pct")
    neuralese = (
        f"dt_ms={dt_ms};"
        f"limite_dt_ms={limite_dt_ms};"
        f"dentro_limite={int(bool(dentro))};"
        f"devolucao_pct={devolucao}"
    )
    return {"registro": registro, "neuralese": neuralese}
