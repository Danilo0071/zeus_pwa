import re
import importlib

# Importa o módulo original que contém a implementação real
zeus_mod = importlib.import_module('agentes.zeus_agente_equipe')

# ---------------------------------------------------------------------------
# 1) Amplia a lista de destinatários reconhecidos fora da seta
# ---------------------------------------------------------------------------
# Caso a constante já exista, preservamos seu padrão e apenas acrescentamos
# os novos valores. Como não temos acesso ao padrão original, criamos um novo
# padrão que contém os itens solicitados.
_new_outros = r"lotse|claude|code"
zeus_mod._OUTRO_DESTINATARIO = re.compile(_new_outros, re.I)

# ---------------------------------------------------------------------------
# 2) Nova expressão regular para detectar a seta "→" ou "->" seguida de
#    um dos destinatários permitidos (incluindo Zeus)
# ---------------------------------------------------------------------------
zeus_mod._DESTINATARIO_SETA = re.compile(
    r"^\s*\*\*[^*]*?(?:→|->)\s*"
    r"(manos|toqi|buffy|muse|danilo|lotse|claude|code|zeus)\b"
    r"[^*]*:\*\*",
    re.I
)

# ---------------------------------------------------------------------------
# 3) Monkey‑patch da função enderecado_ao_zeus
# ---------------------------------------------------------------------------
_original_func = zeus_mod.enderecado_ao_zeus

def _patched_enderecado_ao_zeus(corpo: str) -> bool:
    """Versão estendida de ``enderecado_ao_zeus``.

    - Primeiro verifica se a mensagem contém a seta com um destinatário.
    - Se o destinatário for ``zeus`` (qualquer capitalização) retorna ``True``.
    - Se for outro destinatário e a flag ``_ZEUS_VOCATIVO`` não estiver ativa,
      retorna ``False``.
    - Caso nenhum dos casos acima se aplique, delega ao comportamento original.
    """
    # Verifica a nova expressão de seta
    m = zeus_mod._DESTINATARIO_SETA.match(corpo)
    if m:
        if m.group(1).lower() == "zeus":
            return True
        # Outro destinatário – se Zeus não estiver vocativo, não gera ack
        if not getattr(zeus_mod, "_ZEUS_VOCATIVO", False):
            return False

    # Mantém o tratamento original para _OUTRO_DESTINATARIO e demais casos
    return _original_func(corpo)

# Substitui a implementação no módulo original
zeus_mod.enderecado_ao_zeus = _patched_enderecado_ao_zeus
