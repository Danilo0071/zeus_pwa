import datetime
from zoneinfo import ZoneInfo

def hora_brasilia(agora: datetime.datetime | None = None) -> datetime.datetime:
    """Retorna a hora atual em Brasília (fuso America/Sao_Paulo).

    Se ``agora`` for fornecido, ele deve ser um ``datetime`` em UTC ou já
    com fuso definido; o retorno será convertido para o fuso de São Paulo.
    Caso ``agora`` seja ``None``, usa ``datetime.datetime.utcnow()``.
    """
    if agora is None:
        agora = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)
    elif agora.tzinfo is None:
        # Assume que o datetime passado está em UTC se não houver tzinfo
        agora = agora.replace(tzinfo=datetime.timezone.utc)
    return agora.astimezone(ZoneInfo('America/Sao_Paulo'))

# Exemplo de uso (não executado em produção)
if __name__ == "__main__":
    print("Hora em Brasília:", hora_brasilia())
