'''Zeus - Agente de exibição da hora atual.

Este módulo define o agente `ZeusTimeAgent` que, ao ser invocado,
retorna a hora corrente formatada como string.
'''

from datetime import datetime
from typing import Dict, Any

class ZeusTimeAgent:
    """Agente responsável por retornar a hora atual."""

    name = "time"
    description = "Retorna a hora atual do sistema no formato HH:MM:SS."

    @staticmethod
    def execute(params: Dict[str, Any] = None) -> str:
        """Retorna a hora atual.

        Args:
            params: Dicionário opcional de parâmetros (não utilizado).

        Returns:
            String formatada com a hora atual.
        """
        now = datetime.now()
        return now.strftime("%H:%M:%S")

def main():
    """Exemplo de uso direto."""
    print(ZeusTimeAgent.execute())

if __name__ == "__main__":
    main()
