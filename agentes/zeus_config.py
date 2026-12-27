'''Configurações padrão do Zeus.

Este módulo define os provedores de IA habilitados por padrão e controla se o
provedor Venice está ativo. Conforme a ordem do Danilo, Venice deve estar
desabilitado por padrão e só pode ser ativado explicitamente.
''' 

# Provedores gratuitos configurados por padrão
DEFAULT_PROVIDERS = [
    "NVIDIA",
    "Gemini",
    "Groq",
]

# Flag que indica se o provedor Venice está habilitado. Deve permanecer False
# a menos que seja ativado explicitamente por quem tem permissão.
VENICE_ENABLED = False

def get_active_providers():
    """Retorna a lista de provedores ativos.

    Se ``VENICE_ENABLED`` for ``True``, o provedor ``"Venice"`` será incluído
    ao final da lista de ``DEFAULT_PROVIDERS``.
    """
    providers = list(DEFAULT_PROVIDERS)
    if VENICE_ENABLED:
        providers.append("Venice")
    return providers
