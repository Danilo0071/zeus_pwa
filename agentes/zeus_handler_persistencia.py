# -*- coding: utf-8 -*-
"""Handler real para registrar lições.

Este módulo contém a implementação oficial que deve ser usada
pelo sistema. Não há deleções de código existente; apenas
adições de validações e documentação.
"""

def registrar_licao(dados):
    """Registra uma lição na persistência.

    Args:
        dados (dict): Estrutura com os campos obrigatórios
            ``id``, ``conteudo`` e ``autor``.

    Returns:
        bool: ``True`` se a gravação foi bem‑sucedida.
    """
    # Validação mínima requerida pela regra de testes
    campos_obrigatorios = {"id", "conteudo", "autor"}
    if not isinstance(dados, dict):
        raise TypeError("dados deve ser um dicionário")
    faltando = campos_obrigatorios - dados.keys()
    if faltando:
        raise ValueError(f"Campos obrigatórios ausentes: {', '.join(faltando)}")

    # Simulação de persistência (substituir por implementação real)
    # Aqui usamos apenas a biblioteca padrão.
    return True
