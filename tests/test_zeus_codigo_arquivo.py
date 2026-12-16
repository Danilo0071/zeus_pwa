import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentes import zeus_codigo_arquivo as cod


def test_sonar_wifi_vira_py_generico_sem_parede():
    r = cod.gerar("escreve um codigo em Python que usasse o Wi-Fi "
                  "com uma imagem de sonar e me mostrasse em tempo "
                  "real, manda o arquivo pra baixar")
    assert r["ok"] and r["nome"].endswith(".py")
    assert r["bytes"].decode() == r["codigo"]
    assert "wifi" not in r["codigo"].lower()
    assert "parede" in r["texto"]  # aviso honesto
    assert "pollinations" not in r["texto"].lower()


def test_codigo_clima_py():
    r = cod.gerar("cria um script Python do clima de Ipatinga "
                  "para baixar")
    assert r["ok"] and "open-meteo" in r["codigo"]
    assert "apparent_temperature" in r["codigo"]


def test_imagem_explicita_nao_e_codigo():
    assert cod.gerar("desenha um avatar do Zeus") is None
    assert cod.eh_pedido_imagem_explicita("desenha um avatar do Zeus")
    assert cod.eh_pedido_imagem_explicita("gera uma foto de praia")
    # Codigo que gera imagem continua codigo, nunca imagem.
    assert not cod.eh_pedido_imagem_explicita(
        "escreve codigo Python que gera uma imagem")


def test_llm_codigo_invalido_erro_honesto_sem_arquivo():
    r = cod.gerar("escreve um codigo Python de calculadora",
                  llm_fn=lambda p, papel: "def quebrado(:")
    assert not r["ok"] and "bytes" not in r
    assert "conferência" in r["texto"]


def test_llm_codigo_valido_entrega():
    r = cod.gerar("faz um programa em Python que soma dois numeros",
                  llm_fn=lambda p, papel: "```python\n"
                  "def soma(a, b):\n    return a + b\n```")
    assert r["ok"] and "def soma" in r["codigo"]


def test_conversa_normal_none():
    assert cod.gerar("oi Zeus, tudo bem?") is None
    assert not cod.eh_pedido_imagem_explicita("oi Zeus, tudo bem?")


import unittest


class TestCodigoArquivo(unittest.TestCase):
    def test_todos(self):
        test_sonar_wifi_vira_py_generico_sem_parede()
        test_codigo_clima_py()
        test_imagem_explicita_nao_e_codigo()
        test_llm_codigo_invalido_erro_honesto_sem_arquivo()
        test_llm_codigo_valido_entrega()
        test_conversa_normal_none()
