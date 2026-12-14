'''tests/test_zeus_neuralese.py

Conjunto de testes para validar o codificador/decodificador
implementado em ``agentes/zeus_neuralese.py``.
''' 

import pytest
from agentes.zeus_neuralese import (
    codificar_licao,
    decodificar_licao,
    gerar_id,
)


def test_campos_vazios():
    # Cada campo vazio deve disparar ValueError
    with pytest.raises(ValueError):
        codificar_licao("", "prova", "fonte", gerar_id())
    with pytest.raises(ValueError):
        codificar_licao("texto", "", "fonte", gerar_id())
    with pytest.raises(ValueError):
        codificar_licao("texto", "prova", "", gerar_id())
    with pytest.raises(ValueError):
        codificar_licao("texto", "prova", "fonte", "")


def test_escape_desconhecido():
    # "\\x" não é permitido
    texto = "texto\\x"
    with pytest.raises(ValueError, match="Escape desconhecido"):
        codificar_licao(texto, "prova", "fonte", gerar_id())


def test_escape_incompleto():
    # String que termina com barra invertida
    texto = "texto\\"
    with pytest.raises(ValueError, match="Escape incompleto"):
        codificar_licao(texto, "prova", "fonte", gerar_id())


def test_round_trip_adversarial():
    # Campos contendo "|" e "\\" em diversas combinações
    original = {
        "texto": "a|b\\c|d",
        "prova": "\\|\\",
        "fonte": "fonte|com|pipes",
        "id": gerar_id(),
    }
    codificado = codificar_licao(
        original["texto"], original["prova"], original["fonte"], original["id"]
    )
    decodificado = decodificar_licao(codificado)
    assert decodificado == original


def test_corrompido_numero_de_campos():
    # Remove um separador – deve gerar erro de contagem de campos
    cod = codificar_licao("t", "p", "f", "i")
    corrompido = cod.replace("|", "", 1)  # elimina o primeiro separador
    with pytest.raises(ValueError, match="Número inesperado de campos"):
        decodificar_licao(corrompido)


def test_corrompido_escape_desconhecido_no_decoder():
    # Codifica corretamente e depois injeta escape desconhecido
    cod = codificar_licao("t", "p", "f", "i")
    # injeta "\\x" dentro do primeiro campo (após o escape já processado)
    corrompido = "\\x" + cod[1:]
    with pytest.raises(ValueError, match="Escape desconhecido"):
        decodificar_licao(corrompido)


def test_corrompido_escape_incompleto_no_decoder():
    cod = codificar_licao("t", "p", "f", "i")
    corrompido = cod + "\\"  # adiciona barra ao final
    with pytest.raises(ValueError, match="Escape incompleto"):
        decodificar_licao(corrompido)
