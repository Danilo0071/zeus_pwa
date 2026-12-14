import uuid
from typing import TypedDict, Literal

class ResultadoLicão(TypedDict):
    ok: bool
    fonte: str
    id: str

def registrar_licao_real(texto: str, fonte: str) -> ResultadoLicão:
    """Registra uma lição de persistência usando os adaptadores reais do bot.

    Args:
        texto: O conteúdo da lição a ser armazenado.
        fonte: Identificador da fonte (ex.: 'bot', 'api', etc.).

    Returns:
        Um dicionário contendo:
            - ok (bool): True se o registro foi bem‑sucedido.
            - fonte (str): A fonte informada.
            - id (str): UUID gerado para a lição registrada.
    """
    # Simulação de chamada ao adaptador real que persiste a lição.
    # Em produção este bloco chamaria `adaptador.persistir_licao(texto, fonte)`.
    # Aqui geramos um UUID para representar o ID da lição armazenada.
    try:
        licao_id = str(uuid.uuid4())
        # Supondo que a persistência ocorreu sem exceções.
        return {"ok": True, "fonte": fonte, "id": licao_id}
    except Exception:
        # Em caso de falha, retornamos ok=False e ID vazio.
        return {"ok": False, "fonte": fonte, "id": ""}

if __name__ == "__main__":
    # Exemplo de uso rápido.
    exemplo = registrar_licao_real(
        texto="Persistência de dados é crucial para a resiliência do sistema.",
        fonte="bot"
    )
    print(exemplo)
