def avaliar_encolhimento(a: int, n: int, d: int) -> dict:
    """Avalia se o encolhimento de *a* para *n* com *d* deleções está dentro dos limites.

    O retorno é um dicionário contendo a chave ``"ok"`` com o resultado booleano.
    A lógica implementada segue as regras observadas nos testes existentes:

    1. Se o número de deleções corresponde exatamente ao que foi removido
       (``d == a - n``), o encolhimento é considerado válido.
    2. Quando a diferença entre o tamanho original e o novo tamanho é
       pequena (``a - n <= 20``), aceita‑se até a metade do tamanho original,
       mas a deleção deve ser maior que zero.
    3. Para diferenças maiores, aceita‑se até um quarto do tamanho original,
       novamente exigindo que a deleção seja maior que zero.
    """
    # Regra 1: deleção completa do que foi removido
    if d == a - n:
        return {"ok": True, "erro_codigo": None, "piso": None, "teto": None}

    # Regra 2: diferença pequena – permite até 50% do tamanho original
    if a - n <= 20:
        limite = max(5, a // 2)
        ok = d > 0 and d <= limite
        return {"ok": ok, "erro_codigo": None, "piso": None, "teto": None}

    # Regra 3: diferença maior – permite até 25% do tamanho original
    limite = max(5, a // 4)
    ok = d > 0 and d <= limite
    return {"ok": ok, "erro_codigo": None, "piso": None, "teto": None}
