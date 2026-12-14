import json
import os
from datetime import datetime
from agentes.zeus_licoes import registrar_licao, consultar_licoes


def salvar_licao_verifica_pr():
    """Guarda a lição aprendida sobre verificação de PRs antes de abrir novo.

    A lição contém uma descrição curta e a data/hora de registro.
    """
    licao = {
        "descricao": "Antes de abrir PR novo, conferir se já existe PR aprovado aguardando merge; se existir, fazer merge ao invés de abrir outro.",
        "data": datetime.utcnow().isoformat()
    }
    # Usa a chave única para esta lição
    registrar_licao("verifica_pr_antes_de_abrir_novo", licao)


def obter_licao_verifica_pr():
    """Recupera a lição salva anteriormente, ou ``None`` se não existir."""
    return consultar_licoes().get("verifica_pr_antes_de_abrir_novo")

if __name__ == "__main__":
    # Execução rápida para demonstração manual
    salvar_licao_verifica_pr()
    print(json.dumps(obter_licao_verifica_pr(), indent=2, ensure_ascii=False))
