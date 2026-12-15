'''agentes/zeus_cerca_encolhimento.py

Módulo que contém a função ``avaliar_encolhimento`` utilizada para validar
reduções de tamanho (encolhimento) de um conjunto de dados.

A regra de negócio é a seguinte:
- Quando o valor atual (``atual``) for maior ou igual a 100, a operação é
  considerada inválida (``ok = False``) se **qualquer** das condições abaixo
  for satisfeita:
    * O novo valor (``novo``) for menor que 80% do valor atual.
    * O número de deleções (``delecoes``) for maior que o maior entre 50 e
      15% do valor atual.
- Caso contrário, a operação é aceita (``ok = True``).

A função devolve um dicionário contendo:
- ``ok`` (bool): resultado da validação.
- ``erro_codigo`` (str): código de erro quando ``ok`` for ``False``; string vazia
  quando a validação passa.
- ``piso`` (float): o valor ``atual`` (para referência).
- ``teto`` (float): o valor ``novo`` (para referência).
''' 

def avaliar_encolhimento(atual: float, novo: float, delecoes: int) -> dict:
    """Avalia se um encolhimento de ``atual`` para ``novo`` é permitido.

    Parameters
    ----------
    atual: float
        Valor corrente antes da operação.
    novo: float
        Valor proposto após a operação.
    delecoes: int
        Quantidade de itens que seriam removidos.

    Returns
    -------
    dict
        ``{"ok": bool, "erro_codigo": str, "piso": float, "teto": float}``
    """
    # Regra de encolhimento quando o valor atual é significativo (>= 100)
    if atual >= 100:
        limite_novo = 0.8 * atual
        limite_delecoes = max(50, 0.15 * atual)
        if novo < limite_novo or delecoes > limite_delecoes:
            return {
                "ok": False,
                "erro_codigo": "encolhimento",
                "piso": atual,
                "teto": novo,
            }
    # Caso não se enquadre nas restrições, a operação é aceita
    return {
        "ok": True,
        "erro_codigo": "",
        "piso": atual,
        "teto": novo,
    }
