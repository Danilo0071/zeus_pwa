'''agentes/zeus_licoes.py
Módulo responsável por aplicar registros de lições aprendidas.
''' 

from typing import Dict, Any


def _aplicar_registro(atualizada: Dict[str, Any], nova: Dict[str, Any]) -> Dict[str, Any]:
    """Atualiza o dicionário ``atualizada`` com os campos de ``nova``.

    Os campos ``origem``, ``problema`` e ``causa_raiz`` são copiados quando
    presentes em ``nova``.  O retorno é o próprio dicionário ``atualizada``
    para permitir encadeamento.
    """
    # Atualiza campo obrigatório
    atualizada["origem"] = nova["origem"]

    # --- início da modificação solicitada ---
    if nova.get("problema"):
        atualizada["problema"] = nova["problema"]
    if nova.get("causa_raiz"):
        atualizada["causa_raiz"] = nova["causa_raiz"]
    # --- fim da modificação ---

    # Copia demais campos que existam em ``nova`` mas que ainda não estejam
    # presentes em ``atualizada``.  Isso mantém o comportamento original
    # sem introduzir dependências externas.
    for chave, valor in nova.items():
        if chave not in atualizada:
            atualizada[chave] = valor
    return atualizada
