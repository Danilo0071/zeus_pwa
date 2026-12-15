import importlib

# Importa o módulo original que contém a função calcula_falta
_original = importlib.import_module('agentes.rotina_0700')

def calcula_falta_corrigido(dados):
    """Calcula a diferença entre meta e resultado.

    Se *meta* ou *resultado* estiverem ausentes ou não forem numéricos,
    a função devolve ``None`` indicando falta de dado válido.
    """
    meta = dados.get('meta')
    resultado = dados.get('resultado')

    # Verifica presença e tipo numérico
    if meta is None or not isinstance(meta, (int, float)):
        return None
    if resultado is None or not isinstance(resultado, (int, float)):
        return None

    return float(meta) - float(resultado)

# Substitui a implementação original pela versão corrigida
_original.calcula_falta = calcula_falta_corrigido

# Exporta o nome esperado para que ``from agentes.rotina_0700 import calcula_falta``
# continue funcionando com a lógica corrigida.
calcula_falta = calcula_falta_corrigido
