'''Módulo comando_hora.

Fornece funcionalidade para obter a hora atual do sistema.
'''

from datetime import datetime

def get_hora_atual() -> int:
    """Retorna a hora atual (0-23) do relógio do sistema."""
    return datetime.now().hour

class ComandoHora:
    """Comando que, ao ser executado, devolve a hora atual formatada."""

    def execute(self) -> str:
        """Retorna a hora atual no formato HH:MM."""
        now = datetime.now()
        return now.strftime("%H:%M")
