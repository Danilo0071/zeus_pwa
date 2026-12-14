'''test_zeus_guard_deterministica

Testes unitários que comprovam o comportamento da guarda determinística.
Os testes cobrem dois cenários principais:

1. **Cenário de sucesso** – o handler real (mockado aqui) grava a lição e a
   função ``b2_baixar`` devolve exatamente o mesmo conteúdo. O teste verifica
   que ``registrar_licao_com_guarda`` retorna ``ok=True`` e não levanta exceção.
2. **Cenário de falha** – o mock do ``b2_baixar`` devolve um registro diferente
   (texto ou fonte alterados). Nesse caso a guarda deve levantar ``RuntimeError``.

Os testes não dependem de nenhum recurso externo e utilizam apenas a
biblioteca padrão (unittest e unittest.mock).
''' 

import unittest
from unittest.mock import Mock

from agentes.zeus_guard_deterministica import registrar_licao_com_guarda


class TestZeusGuardDeterministica(unittest.TestCase):
    def setUp(self):
        # Dados de entrada comuns
        self.texto = "Lição de teste"
        self.fonte = "Muse"
        self.id_gerado = "123e4567-e89b-12d3-a456-426614174000"

        # Mock do handler que devolve sucesso
        self.handler_mock = Mock(return_value={
            "ok": True,
            "id": self.id_gerado,
            "fonte": self.fonte,
            "erro": None,
        })
        # Patch temporário do import interno do módulo
        self.patcher = unittest.mock.patch(
            "agentes.zeus_guard_deterministica.handler_registrar_licao",
            self.handler_mock,
        )
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_registro_sucesso_com_guarda(self):
        # Mock de b2_baixar que devolve exatamente o que foi salvo
        b2_baixar = Mock(return_value={
            "id": self.id_gerado,
            "texto": self.texto,
            "fonte": self.fonte,
        })
        b2_salvar = Mock()

        resultado = registrar_licao_com_guarda(
            texto=self.texto,
            fonte=self.fonte,
            b2_baixar=b2_baixar,
            b2_salvar=b2_salvar,
        )

        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["id"], self.id_gerado)
        b2_baixar.assert_called_once_with(self.id_gerado)
        b2_salvar.assert_not_called()  # O handler já persiste; aqui só verificamos a chamada.

    def test_guarda_falha_quando_registro_diferente(self):
        # b2_baixar devolve registro com texto diferente → deve levantar erro
        b2_baixar = Mock(return_value={
            "id": self.id_gerado,
            "texto": "Texto alterado",
            "fonte": self.fonte,
        })
        b2_salvar = Mock()

        with self.assertRaises(RuntimeError) as ctx:
            registrar_licao_com_guarda(
                texto=self.texto,
                fonte=self.fonte,
                b2_baixar=b2_baixar,
                b2_salvar=b2_salvar,
            )
        self.assertIn("Guarda determinística falhou", str(ctx.exception))
        b2_baixar.assert_called_once_with(self.id_gerado)

    def test_handler_falha(self):
        # Simula falha do handler (ok=False)
        self.handler_mock.return_value = {"ok": False, "erro": "Falha interna"}
        b2_baixar = Mock()
        b2_salvar = Mock()

        with self.assertRaises(RuntimeError) as ctx:
            registrar_licao_com_guarda(
                texto=self.texto,
                fonte=self.fonte,
                b2_baixar=b2_baixar,
                b2_salvar=b2_salvar,
            )
        self.assertIn("Handler falhou", str(ctx.exception))
        b2_baixar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
