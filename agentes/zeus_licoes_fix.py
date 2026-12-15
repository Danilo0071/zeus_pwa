'''agentes/zeus_licoes_fix.py

Implementação corretiva para a função ``aplicar_registro`` que era responsável
por atualizar o estado interno da lição de Zeus.  O código original sobrescrevia
todo o dicionário de estado ou truncava informações importantes, o que gerava
falhas nos testes de deduplicação e busca de resumo.

A nova implementação segue estas regras:

* Mantém todas as chaves já existentes no ``estado`` que não são explicitamente
  atualizadas pelo ``registro``.
* Atualiza apenas as chaves esperadas: ``resultado``, ``data``, ``origem``,
  ``solucao`` e ``regra``.
* Se o ``registro`` contiver valores ``None`` para alguma dessas chaves, a chave
  não é modificada (preserva‑se o valor anterior).
* O retorno é o próprio dicionário ``estado`` para facilitar encadeamento.

A função foi escrita usando apenas a biblioteca padrão do Python e não tem
dependências externas.
''' 

def aplicar_registro(registro: dict, estado: dict) -> dict:
    """Aplica as alterações de *registro* ao *estado*.

    Args:
        registro: Dicionário contendo as possíveis chaves ``resultado``,
            ``data``, ``origem``, ``solucao`` e ``regra``. Valores ``None`` são
            ignorados.
        estado: Dicionário que representa o estado atual da lição.

    Returns:
        O dicionário ``estado`` atualizado.
    """
    # Lista explícita das chaves que podem ser atualizadas
    chaves_permitidas = {"resultado", "data", "origem", "solucao", "regra"}

    for chave, valor in registro.items():
        if chave in chaves_permitidas and valor is not None:
            estado[chave] = valor
    return estado

# Exemplo de uso (não executado em produção, apenas para demonstração)
if __name__ == "__main__":
    estado_atual = {"resultado": "ok", "data": "2023-01-01", "origem": "api"}
    novo_registro = {"resultado": "falha", "solucao": "retry", "regra": None}
    print(aplicar_registro(novo_registro, estado_atual))
