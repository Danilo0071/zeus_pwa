'''
Módulo Zeus: intenção natural sem LLM.

Fornece a função `classificar_intencao` que, a partir de uma frase,
retorna uma das categorias: "saudacao", "despedida", "pedido", "outro".
A classificação usa regras simples baseadas em palavras‑chave.
'''

from typing import Literal

Intencao = Literal["saudacao", "despedida", "pedido", "outro"]

_SAUDACAO = {"olá", "oi", "bom dia", "boa tarde", "boa noite", "e aí"}
_DESPEDIDA = {"tchau", "adeus", "até logo", "até mais", "flw"}
_PEDIDO = {"por favor", "poderia", "preciso", "necessito", "quero", "me dê"}

def classificar_intencao(texto: str) -> Intencao:
    """Classifica a intenção do `texto` usando regras de palavras‑chave.

    Normaliza o texto para minúsculo e verifica a presença de palavras
    de cada categoria. A primeira correspondência encontrada determina
    a intenção; caso nenhuma corresponda, retorna ``"outro"``.
    """
    txt = texto.lower()
    if any(p in txt for p in _SAUDACAO):
        return "saudacao"
    if any(p in txt for p in _DESPEDIDA):
        return "despedida"
    if any(p in txt for p in _PEDIDO):
        return "pedido"
    return "outro"
