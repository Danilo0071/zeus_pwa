# -*- coding: utf-8 -*-
"""Provas do entendimento natural v85 (pedido da Muse, 21/12/2026).

Cobre: mesma intencao dita de 5 jeitos, correcao no meio da conversa,
referencia a assunto anterior, pedido composto em passos, queda de um
modelo com fallback e licao salva/lida/reusada.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentes"))

import zeus_entendimento as ze  # noqa: E402


class AdaptadorMemoria:
    """Adaptador de teste: mesmo contrato do B2/R2 do bot."""

    def __init__(self):
        self.dados = {}

    def salvar(self, chave, obj):
        self.dados[chave] = obj
        return True

    def ler(self, chave):
        return self.dados.get(chave)


class TestMesmaIntencaoCincoJeitos(unittest.TestCase):
    def test_clima_dito_de_cinco_formas(self):
        frases = [
            "vai chover hoje?",
            "ta chovendo em pitinga?",
            "como ta o tempo ai hoje",
            "preciso levar guarda chuva amanha",
            "que calor hoje hein",
        ]
        for f in frases:
            with self.subTest(frase=f):
                r = ze.classificar(f)
                self.assertEqual(r["intencao"], "clima", (f, r))
                self.assertGreater(r["confianca"], 0.5)

    def test_erro_de_voz_e_corrigido(self):
        self.assertIn("ipatinga", ze.corrigir_voz("ta chovendo em pitinga"))
        self.assertIn("que horas", ze.corrigir_voz("q horas sao"))

    def test_trade_dito_de_cinco_formas(self):
        frases = [
            "como ta o saldo?",
            "tamo ganhando hoje?",
            "quanto falta pra meta",
            "qual o pnl do trade",
            "me fala a posicao do robo",
        ]
        for f in frases:
            with self.subTest(frase=f):
                r = ze.classificar(f)
                self.assertIn(r["intencao"], ("trade", "clarificacao"), (f, r))


class TestCorrecaoEReferencia(unittest.TestCase):
    def test_correcao_no_meio_da_conversa(self):
        est = ze.EstadoDialogo()
        est.registrar("user", "vai chover amanha?", "clima")
        r = ze.classificar("nao, na verdade quero saber o saldo do trade", est)
        self.assertTrue(r["correcao"])
        self.assertEqual(r["intencao"], "trade")

    def test_referencia_a_assunto_anterior(self):
        est = ze.EstadoDialogo()
        est.registrar("user", "vai chover amanha em ipatinga?", "clima")
        est.registrar("zeus", "Amanha tem chuva de 70 por cento.", "clima")
        r = ze.classificar("e depois de amanha?", est)
        self.assertEqual(r["intencao"], "clima")
        self.assertEqual(r["entidades"]["data_offset"], 2)

    def test_referencia_herda_trade(self):
        est = ze.EstadoDialogo()
        est.registrar("user", "como ta o saldo do trade?", "trade")
        r = ze.classificar("e amanha?", est)
        self.assertEqual(r["intencao"], "trade")


class TestPedidoComposto(unittest.TestCase):
    def test_dois_pedidos_viram_passos(self):
        r = ze.classificar("ta chovendo em ipatinga e como ta o saldo do trade?")
        ferramentas = [p["ferramenta"] for p in r["plano"]]
        self.assertIn("clima", ferramentas)
        self.assertIn("trade", ferramentas)
        self.assertGreaterEqual(len(ferramentas), 2)


class TestCamadasEFallback(unittest.TestCase):
    def test_escolha_de_camada_por_sentido(self):
        self.assertEqual(ze.escolher_camada("noticia")[0], "gemini")
        self.assertEqual(ze.escolher_camada("github")[0], "claude")
        self.assertEqual(ze.escolher_camada("hora")[0], "groq")

    def test_modelo_cai_e_outro_assume(self):
        def cai(_p):
            raise RuntimeError("429 quota")

        def vazio(_p):
            return ""

        r = ze.responder_em_camadas(
            "quanto custa uma alianca de ouro",
            camadas=[("groq", cai), ("gemini", vazio)],
            local_fn=lambda p: "",
            busca_fn=lambda p: ("Achei na web: alianca a partir de 900 reais (fonte: exemplo.com.br)", "web"),
        )
        self.assertEqual(r["camada"], "busca")
        self.assertIn("fonte", r["resposta"])
        self.assertTrue(any("groq" in e for e in r["erros"]))
        self.assertFalse(ze.eh_generico(r["resposta"]))

    def test_sem_modelo_sem_busca_pergunta_uma_coisa(self):
        r = ze.responder_em_camadas(
            "aquilo la", camadas=[("groq", lambda p: "")],
            pergunta_fn=lambda p: "Qual assunto, Danilo: o do clima ou o do trade?")
        self.assertEqual(r["camada"], "pergunta")
        self.assertIn("?", r["resposta"])

    def test_nunca_aceita_texto_generico(self):
        for t in ("", "  ", "Como posso ajudar?", "Poxa, meus servidores estão ocupados. Tente novamente em instantes!"):
            with self.subTest(texto=t):
                self.assertTrue(ze.eh_generico(t))


class TestLicao(unittest.TestCase):
    def test_salva_le_e_reusa(self):
        mem = AdaptadorMemoria()
        frase = "vai chover em pitinga amanha"
        ok = ze.licao_salvar(mem, frase, "clima",
                             {"lugar": "Ipatinga", "data_offset": 1})
        self.assertTrue(ok)
        lidas = ze.carregar_licoes(mem)
        self.assertEqual(len(lidas["licoes"]), 1)
        est = ze.EstadoDialogo()
        est.licoes = lidas
        r = ze.classificar("vai chover em ipatinga amanha", est)
        self.assertTrue(r["reusou_licao"])
        self.assertEqual(r["intencao"], "clima")
        self.assertEqual(r["entidades"]["data_offset"], 1)

    def test_sem_memoria_nao_finge(self):
        self.assertFalse(ze.licao_salvar(None, "oi", "conversa"))
        self.assertIsNone(ze.licao_ler(None))

    def test_para_v83_mantem_formato_do_servidor(self):
        r = ze.para_v83(ze.classificar("vai chover hoje?"), "vai chover hoje?")
        self.assertEqual(r["intencao"], "clima")
        self.assertIn("entidades", r)
        self.assertEqual(r["fonte_entendimento"], ze.VERSAO)


if __name__ == "__main__":
    unittest.main(verbosity=2)
