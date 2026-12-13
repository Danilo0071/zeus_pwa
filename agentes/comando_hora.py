import datetime
from zoneinfo import ZoneInfo


class ComandoHoraBrasilia:
    """Comando que devolve a hora atual de Brasília."""

    nome = "hora_brasilia"

    @staticmethod
    def executar():
        agora = datetime.datetime.now(ZoneInfo("America/Sao_Paulo"))
        return agora.strftime("%Y-%m-%d %H:%M:%S %Z")
