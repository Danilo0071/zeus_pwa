'''Agente Lotse.

Este módulo define a classe ``Lotse`` que serve como exemplo de agente
simples dentro do repositório.  A implementação é mínima mas
funcional, permitindo que os testes verifiquem a presença da classe e
de seu método principal ``executar``.
'''

from __future__ import annotations


class Lotse:
    """Representa o agente Lotse.

    O método :meth:`executar` devolve uma string fixa que pode ser usada
    pelos testes para confirmar que o agente está operante.
    """

    def __init__(self) -> None:
        self.nome = "Lotse"

    def executar(self) -> str:
        """Executa a lógica do agente.

        Returns
        -------
        str
            Mensagem fixa indicando que o agente foi chamado.
        """
        return f"{self.nome} executado com sucesso"
