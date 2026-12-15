import unittest
from agentes.zeus_neuralese import (
    codificar,
    decodificar,
    registrar_licao,
    buscar_licao,
)

class TestZeusNeuralese(unittest.TestCase):
    def setUp(self):
        # Garantir estado limpo antes de cada teste
        # O módulo usa um dicionário interno; vamos limpá‑lo diretamente.
        from agentes import zeus_neuralese
        zeus_neuralese._B2_R2_STORE.clear()

    def test_codec_strito(self):
        id_ = "LC-20261214-195050-F226"
        fonte = "texto original"
        sentido = "reconstrução correta"
        cod = codificar(id_, fonte, sentido)
        # O codec deve ser um JSON compacto
        self.assertEqual(cod, f'{{"id":"{id_}","fonte":"{fonte}","sentido":"{sentido}"}}')
        dec = decodificar(cod)
        self.assertEqual(dec, {"id": id_, "fonte": fonte, "sentido": sentido})

    def test_registro_e_busca(self):
        id_ = "LC-20261214-195050-F226"
        fonte = "texto original"
        sentido = "reconstrução correta"
        registrar_licao(id_, fonte, sentido)
        registro = buscar_licao(id_)
        self.assertEqual(registro, {"id": id_, "fonte": fonte, "sentido": sentido})

    def test_decodificar_erro_campo_extra(self):
        # Simular um codec que contém campo inesperado
        cod = '{"id":"x","fonte":"y","sentido":"z","extra":1}'
        with self.assertRaises(ValueError):
            decodificar(cod)

    def test_buscar_licao_inexistente(self):
        with self.assertRaises(KeyError):
            buscar_licao("ID_INEXISTENTE")

if __name__ == "__main__":
    unittest.main()
