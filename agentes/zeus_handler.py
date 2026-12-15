# Handler real utilizado pelos agentes.
# Mantém a interface pública esperada pela aplicação.

def codificar(dado: str) -> str:
    """Codifica o dado em base64 simples (exemplo).
    """
    import base64
    return base64.b64encode(dado.encode('utf-8')).decode('utf-8')

def decodificar(codificado: str) -> str:
    """Decodifica o dado codificado em base64.
    """
    import base64
    return base64.b64decode(codificado.encode('utf-8')).decode('utf-8')

def registrar_licenca(usuario: str, licenca: str) -> bool:
    """Registra a licença de um usuário.
    Implementação placeholder que sempre retorna True.
    """
    # Em produção, persistir em banco ou serviço externo.
    return True
