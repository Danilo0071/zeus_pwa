# agentes/zeus_neuralese.py
"""Módulo principal para codificação/decodificação e registro de lições Neuralese."""

# Store em memória simples para fins de teste
_licoes = {}

def codificar(texto: str) -> str:
    """Codifica texto em Neuralese (simplesmente reverte a string)."""
    return texto[::-1]

def decodificar(codigo: str) -> str:
    """Decodifica Neuralese (reverte novamente)."""
    return codigo[::-1]

def registrar_licao_neuralese(id_licao: str, conteudo: str) -> None:
    """Registra a lição no armazenamento interno."""
    _licoes[id_licao] = conteudo

def buscar_licao_neuralese(id_licao: str) -> str | None:
    """Busca a lição pelo ID, retornando None se não existir."""
    return _licoes.get(id_licao)
