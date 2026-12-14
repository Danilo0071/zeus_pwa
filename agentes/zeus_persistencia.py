'''agentes/zeus_persistencia.py

Módulo responsável por registrar a lição aprendida "antes de abrir PR novo, confere se já existe PR aprovado aguardando merge".
Utiliza as funções já existentes em ``agentes.zeus_licoes`` que manipulam o arquivo
``memoria/licoes.json``.

A implementação segue as regras de negócio descritas nas instruções:

1. Verifica se já existe uma lição que indica que há um PR aprovado pendente de merge.
2. Caso exista, devolve o identificador desse PR (simulando o *merge* implícito).
3. Caso não exista, registra uma nova lição contendo o ``pr_id`` recebido e devolve
   esse mesmo identificador, indicando que um novo PR deve ser aberto.

O código usa apenas a biblioteca padrão do Python.
''' 

import json
import os
from datetime import datetime
from typing import Optional, Dict, Any

# Importa as funções de persistência já existentes no projeto.
# Elas trabalham com o arquivo ``memoria/licoes.json`` que fica na raiz do repositório.
from agentes.zeus_licoes import registrar_licao, consultar_licoes

# Constante que identifica a lição que devemos observar.
LICAO_CHAVE = "pr_antes_abrir_novo"


def _buscar_pr_aprovado() -> Optional[str]:
    """Busca, entre as lições já registradas, um PR aprovado que ainda não foi mergeado.

    Retorna o ``pr_id`` se encontrado, caso contrário ``None``.
    """
    licoes = consultar_licoes()
    for licao in licoes:
        if (
            licao.get("chave") == LICAO_CHAVE
            and licao.get("status") == "aprovado_aguardando_merge"
        ):
            return licao.get("pr_id")
    return None


def registrar_licao_antes_pr_novo(pr_id: str) -> str:
    """Registra ou reutiliza a lição de "antes de abrir PR novo".

    - Se já houver um PR aprovado pendente, devolve seu identificador.
    - Caso contrário, cria uma nova lição com status ``aprovado_aguardando_merge``
      e devolve o ``pr_id`` passado.
    """
    pr_existente = _buscar_pr_aprovado()
    if pr_existente:
        # Já existe PR aprovado, reutilizamos.
        return pr_existente

    # Não há PR aprovado; registramos a nova lição.
    nova_licao = {
        "chave": LICAO_CHAVE,
        "descricao": "Antes de abrir PR novo, confere se já existe PR aprovado aguardando merge.",
        "pr_id": pr_id,
        "status": "aprovado_aguardando_merge",
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }
    registrar_licao(nova_licao)
    return pr_id


# Exemplo de uso (não executado em produção, apenas para demonstração).
if __name__ == "__main__":
    exemplo_pr = "#230"
    pr_usado = registrar_licao_antes_pr_novo(exemplo_pr)
    print(f"PR a ser utilizado: {pr_usado}")
