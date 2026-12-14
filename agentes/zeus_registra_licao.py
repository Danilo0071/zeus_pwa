# -*- coding: utf-8 -*-
"""agentes/zeus_registra_licao.py

Script de demonstração que registra uma lição usando a API correta
`registrar_licao_com_prova` e, em seguida, verifica a persistência
consultando a lição recém‑criada por ID.

A implementação segue a assinatura esperada em
`agentes/zeus_licoes.py`:

    registrar_licao_com_prova(b2_get, b2_put, problema, causa_raiz,
                              solucao_aplicada, fonte)

O script pode ser executado diretamente (`python -m agentes.zeus_registra_licao`).
"""

import json
import sys
from typing import Any, Dict

# Importações dos adaptadores reais – aqui usamos placeholders que devem ser
# substituídos pelos adaptadores R2/B2 da aplicação.
try:
    from adapters.r2 import R2Adapter  # type: ignore
    from adapters.b2 import B2Adapter  # type: ignore
except Exception:  # pragma: no cover
    # Fallback simples para permitir que o módulo seja importado em ambientes de
    # teste onde os adaptadores reais não estejam disponíveis.
    class _DummyAdapter:
        def __init__(self, *_, **__):
            pass

        def get(self, *_, **__):  # pragma: no cover
            raise NotImplementedError("Adapter get() não implementado")

        def put(self, *_, **__):  # pragma: no cover
            raise NotImplementedError("Adapter put() não implementado")

    R2Adapter = B2Adapter = _DummyAdapter

# Funções de domínio – importamos da implementação oficial.
try:
    from agentes.zeus_licoes import (
        registrar_licao_com_prova,
        consultar_licao_por_id,
    )
except Exception as e:  # pragma: no cover
    print("Erro ao importar funções de registro/consulta: ", e, file=sys.stderr)
    sys.exit(1)


def registrar_e_verificar() -> Dict[str, Any]:
    """Registra a lição de persistência e verifica a gravação.

    Returns
    -------
    dict
        Dicionário contendo ``status`` ("ok" ou "erro"), ``fonte`` e ``id``.
    """
    # Instancia os adaptadores – na prática devem ser configurados com
    # credenciais e bucket corretos.
    b2_get = R2Adapter()
    b2_put = B2Adapter()

    # Dados da lição a ser registrada.
    problema = "Persistência falha ao salvar lições"
    causa_raiz = "Assinatura incorreta da função registrar_licao"
    solucao_aplicada = (
        "Usar registrar_licao_com_prova com adaptadores corretos R2/B2"
    )
    fonte = "Muse"

    # Registro da lição.
    registro = registrar_licao_com_prova(
        b2_get,
        b2_put,
        problema,
        causa_raiz,
        solucao_aplicada,
        fonte,
    )

    lesson_id = registro.get("id")
    if lesson_id is None:
        raise RuntimeError("Registro não retornou campo 'id'")

    # Consulta para validar a persistência.
    lição = consultar_licao_por_id(b2_get, lesson_id)

    # Verifica se o texto armazenado corresponde ao que foi enviado.
    ok = lição.get("texto") == registro.get("texto")
    status = "ok" if ok else "erro"

    return {"status": status, "fonte": fonte, "id": lesson_id}


def main() -> None:
    result = registrar_e_verificar()
    # Saída JSON amigável para pipelines ou logs.
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
