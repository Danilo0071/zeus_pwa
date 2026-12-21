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


class TestPolaridadePorSentido(unittest.TestCase):
    """Pedido da Muse (21/12): negacao nao vira acao; "nao esquece" afirma."""

    def test_negacao_nao_vira_acao(self):
        casos = (
            ("Não anote isso.", "memoria_salvar"),
            ("Não quero pesquisar onde comprar celular.", "busca"),
            ("Nunca pausa o trade agora.", "pausar_trade"),
            ("Não me avisa agora, deixa pra depois.", "lembrete"),
            ("Não melhora essa foto, só estou descrevendo.", "foto"),
        )
        for frase, esperado in casos:
            with self.subTest(frase=frase):
                r = ze.classificar(frase)
                self.assertTrue(ze.polaridade(frase)["negativa"], frase)
                self.assertEqual(r["intencao"], "negacao", (frase, r))
                self.assertEqual(r["entidades"]["negada"], esperado, (frase, r))
                self.assertTrue(r["resposta_negacao"].strip())
                self.assertFalse(ze.eh_generico(r["resposta_negacao"]))

    def test_idioma_afirmativo_continua_afirmando(self):
        for frase in ("Não esquece esse fato.",
                      "Não esqueça de anotar isso.",
                      "Não deixa eu esquecer de pagar a conta dia 5."):
            with self.subTest(frase=frase):
                self.assertFalse(ze.polaridade(frase)["negativa"], frase)
        r = ze.classificar("Não esquece esse fato: a senha do wifi é 1234")
        self.assertIn(r["intencao"], ("memoria_salvar", "lembrete"), r)

    def test_duvida_nao_e_negacao_de_acao(self):
        for frase in ("Não sei se vai chover amanhã",
                      "Não lembro se vai chover hoje"):
            with self.subTest(frase=frase):
                self.assertFalse(ze.polaridade(frase)["negativa"], frase)
                self.assertEqual(ze.classificar(frase)["intencao"], "clima", frase)

    def test_dupla_negacao_afirma(self):
        self.assertFalse(ze.polaridade("Não é para não anotar isso")["negativa"])

    def test_licao_nao_grava_frase_negada(self):
        mem = AdaptadorMemoria()
        self.assertFalse(ze.licao_salvar(mem, "Não anote isso", "memoria_salvar"))
        self.assertEqual(mem.dados, {})


class TestParafrasesDeMemoria(unittest.TestCase):
    """Parafrases de memorizar, lembrete e consulta de memoria (Toqi)."""

    def test_parafrases_de_memorizar(self):
        for frase in ("Pode memorizar esse detalhe para depois?",
                      "Memoriza isso pra mim",
                      "Decora esse endereço",
                      "Tenha em mente que eu odeio fila"):
            with self.subTest(frase=frase):
                self.assertEqual(ze.classificar(frase)["intencao"],
                                 "memoria_salvar", frase)

    def test_parafrases_de_lembrete(self):
        for frase in ("Me recorda de ligar amanhã",
                      "Me lembra de pagar a conta dia 5",
                      "Me avisa quando o trade bater a meta",
                      "Não deixa eu esquecer de buscar o carro"):
            with self.subTest(frase=frase):
                r = ze.classificar(frase)
                ferramentas = {p["ferramenta"] for p in r["plano"]}
                ferramentas.add(r["intencao"])
                self.assertIn("lembrete", ferramentas, (frase, r))

    def test_parafrases_de_consulta_de_memoria(self):
        for frase in ("O que você guardou sobre mim até agora?",
                      "Lembra o que eu te falei do carro?",
                      "O que tem na sua memória?"):
            with self.subTest(frase=frase):
                self.assertEqual(ze.classificar(frase)["intencao"],
                                 "memoria_listar", frase)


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


class TestControleDoTrade(unittest.TestCase):
    """Interpretacao nao autoriza mutacao de controle (revisao do Toqi)."""

    def setUp(self):
        self.estado_salvo = []
        self.mem = {}
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}
        ze.instalar({
            "consultar_saldo": lambda: {"saldo": 100.0, "pnl": 0.0},
            "salvar_estado": lambda **kw: self.estado_salvo.append(kw) or True,
            "b2_salvar": lambda chave, obj: self.mem.__setitem__(chave, obj) or True,
            "b2_baixar": lambda chave, usar_cache=False: self.mem.get(chave),
            "chamar_groq": lambda p: "resposta do modelo",
        })

    def test_pausar_pede_confirmacao_e_nao_mexe(self):
        r = ze.responder("pausa o trade agora", "chat-1")
        self.assertIn("Confirma", r)
        self.assertNotIn("_pausa_manual", ze._G)
        r2 = ze.responder("sim", "chat-1")
        self.assertTrue(ze._G.get("_pausa_manual"))
        self.assertIn("Pausado", r2)

    def test_retomar_nao_zera_travas_do_bot(self):
        ze._G["_pausa_manual"] = True
        r = ze.responder("volta o trade", "chat-2")
        self.assertIn("Confirma", r)
        self.assertTrue(ze._G.get("_pausa_manual"))
        ze.responder("sim", "chat-2")
        self.assertFalse(ze._G.get("_pausa_manual"))
        self.assertEqual(self.estado_salvo, [])

    def test_negacao_deixa_tudo_como_estava(self):
        ze._G["_pausa_manual"] = True
        ze.responder("pausa o trade", "chat-3")
        r = ze.responder("nao", "chat-3")
        self.assertTrue(ze._G.get("_pausa_manual"))
        self.assertIn("Nada mudou", r)

    def test_memoria_salvar_grava_de_verdade(self):
        r = ze.responder("anota que eu gosto de cafe sem acucar", "chat-4")
        self.assertIn("Anotado", r)
        licoes = ze.carregar_licoes(ze._MemoriaB2()).get("licoes") or []
        self.assertEqual(len(licoes), 1)
        self.assertEqual(licoes[0]["intencao"], "memoria_salvar")


class SessaoDoServidor(unittest.TestCase):
    """Revisao do Toqi 21/12 05:26Z: identidade e limite do estado no
    servidor. A chave vem do token autenticado (servidor), nunca de um
    balde \"app\" compartilhado, e o limite descarta so a mais antiga."""

    def setUp(self):
        import zeus_app_servidor as srv
        self.srv = srv
        srv._ZE_ESTADO_SERVIDOR.clear()

    def tearDown(self):
        self.srv._ZE_ESTADO_SERVIDOR.clear()

    def test_sem_identidade_nao_guarda_nada(self):
        self.srv._entendimento_local_v84("como ta o tempo amanha", {})
        self.assertEqual(dict(self.srv._ZE_ESTADO_SERVIDOR), {})

    def test_identidades_diferentes_nao_se_misturam(self):
        self.srv._entendimento_local_v84("como ta o tempo amanha", {"sessao": "a"})
        self.srv._entendimento_local_v84("como ta o tempo amanha", {"sessao": "b"})
        self.assertEqual(sorted(self.srv._ZE_ESTADO_SERVIDOR), ["a", "b"])

    def test_limite_descarta_so_a_mais_antiga(self):
        for i in range(25):
            self.srv._entendimento_local_v84("como ta o tempo amanha",
                                             {"sessao": "s%d" % i})
        chaves = list(self.srv._ZE_ESTADO_SERVIDOR)
        self.assertEqual(len(chaves), 20)
        self.assertEqual(chaves[0], "s5")
        self.assertEqual(chaves[-1], "s24")

    def test_chave_da_sessao_vem_do_token(self):
        a = self.srv._sessao_servidor("token-a")
        self.assertEqual(a, self.srv._sessao_servidor("token-a"))
        self.assertNotEqual(a, self.srv._sessao_servidor("token-b"))
        self.assertEqual(self.srv._sessao_servidor(""), "")
        self.assertNotIn("token-a", a)
