'''agentes/zeus_cerca_encolhimento_utils.py

Módulo de utilidades usado pelos componentes de cerca e encolhimento.

Contém apenas funções puras e independentes da infraestrutura da aplicação,
para que possam ser importadas em testes sem necessidade de mocks.
'''

from typing import Dict, Any


def cortar_ordem(texto: str, limite: int = 2000) -> str:
    """Retorna ``texto`` truncado para no máximo ``limite`` caracteres.

    Se ``texto`` já estiver dentro do limite, ele é retornado sem alterações.
    Caso contrário, a string é cortada no ponto de corte e um sufixo
    ``'…'`` é adicionado para indicar que o conteúdo foi abreviado.
    """
    if len(texto) <= limite:
        return texto
    return texto[:limite] + "…"


def gerar_arquivo_completo(conteudo: str) -> str:
    """Gera o conteúdo completo de um arquivo a partir de ``conteudo``.

    A função simplesmente devolve o texto recebido, mas está presente para
    manter compatibilidade com chamadas legadas que esperam um "gerador de
    arquivo inteiro".
    """
    return conteudo


def avaliar_encolhimento(dados: Dict[str, Any]) -> Dict[str, Any]:
    """Avalia se o conjunto de ``dados`` está dentro dos limites esperados.

    O retorno segue o contrato usado pelos testes existentes:

    ``{"ok": bool, "erro_codigo": int, "piso": int, "teto": int}``

    - ``ok``: ``True`` quando ``piso <= len(dados) <= teto``.
    - ``erro_codigo``: ``0`` quando tudo está correto; caso contrário um
      código arbitrário (ex.: ``1``).
    - ``piso`` e ``teto``: limites usados na avaliação (valores padrão 0 e
      ``len(dados)`` quando não informados).
    """
    piso = dados.get("piso", 0)
    teto = dados.get("teto", len(dados))
    quantidade = len(dados)
    ok = piso <= quantidade <= teto
    return {
        "ok": ok,
        "erro_codigo": 0 if ok else 1,
        "piso": piso,
        "teto": teto,
    }

# Funções auxiliares adicionais que podem ser úteis em outros módulos

def dedup_chaves(dicionario: Dict[Any, Any]) -> Dict[Any, Any]:
    """Remove chaves duplicadas mantendo a primeira ocorrência.

    Como dicionários Python já garantem unicidade de chaves, a função apenas
    retorna uma cópia superficial para deixar explícito o comportamento
    esperado nos fluxos que manipulam listas de pares ``(chave, valor)``.
    """
    return dict(dicionario)

__all__ = [
    "cortar_ordem",
    "gerar_arquivo_completo",
    "avaliar_encolhimento",
    "dedup_chaves",
]
