# -*- coding: utf-8 -*-
"""Prova de ligacao: bot, servidor e app usam o entendimento v85.

Le o codigo-fonte (sem subir bot, servidor ou rede) e confirma que o
comando fixo virou atalho, que o texto generico saiu do caminho e que
o selo de versao aparece no app.
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_entendimento as ze  # noqa: E402


def _ler(rel):
    return (R / rel).read_text(encoding="utf-8", errors="ignore")


class TestBotTelegram(unittest.TestCase):
    def test_bot_usa_o_entendimento_compartilhado(self):
        src = _ler("bot_telegram.py")
        self.assertIn("import zeus_entendimento as _ze", src)
        self.assertIn("_ze.instalar(globals())", src)
        self.assertIn("def _zeus_responder", src)
        self.assertIn("resp = _zeus_responder(texto, chat_id)", src)
        mod = _ler("agentes/zeus_entendimento.py")
        self.assertIn("def responder(texto, chat_id=None)", mod)
        self.assertIn("responder_em_camadas", mod)
        self.assertIn("licao_salvar", mod)

    def test_comando_fixo_deixou_de_ser_porta(self):
        src = _ler("bot_telegram.py")
        self.assertNotIn('if texto_lower == "status trade":', src)
        self.assertNotIn('elif texto_lower == "pausar trade":', src)
        self.assertIn("ATALHOS", _ler("agentes/zeus_entendimento.py"))

    def test_texto_generico_nao_aparece_mais(self):
        src = _ler("bot_telegram.py")
        self.assertNotIn("Poxa, meus servidores estão ocupados", src)
        self.assertIn("Nao consegui responder agora, Danilo", src)

    def test_trava_de_confirmacao_continua_antes_do_chat(self):
        src = _ler("bot_telegram.py")
        trecho = src[src.index("def tratar_update"):]
        i_conf = trecho.index("_tg_agentes_confirmacao")
        i_chat = trecho.index("_zeus_responder(texto, chat_id)")
        self.assertLess(i_conf, i_chat)


class TestServidorDoApp(unittest.TestCase):
    def test_servidor_usa_o_mesmo_entendimento(self):
        src = _ler("agentes/zeus_app_servidor.py")
        self.assertIn("classificar as _ze_classificar", src)
        self.assertIn("_ze_classificar(t, est)", src)
        self.assertIn('"versao_entendimento": _ZE_VERSAO', src)


class TestAppSemFallbackGenerico(unittest.TestCase):
    def test_previas_nao_respondem_mais_generico(self):
        for rel in ("zeus-previa.html", "ios/Zeus/Sources/preview.html",
                    "ios/Zeus/Resources/preview/index.html"):
            with self.subTest(arquivo=rel):
                html = _ler(rel)
                self.assertNotIn("Aham, tô acompanhando", html)
                self.assertIn("Pra eu não chutar", html)

    def test_selo_mostra_o_entendimento(self):
        js = _ler("zeus-app-fix.js")
        self.assertIn("ZEUS_ENT_VERSAO", js)
        self.assertIn("v85-entendimento", js)


class _Memoria:
    """B2 de teste: mesmo contrato salvar/ler do bot."""

    def __init__(self):
        self.dados = {}

    def salvar(self, chave, obj):
        self.dados[chave] = obj
        return True

    def ler(self, chave, usar_cache=True):
        return self.dados.get(chave)


class TestDezCasosDaToqiNaRotaReal(unittest.TestCase):
    """Os 10 casos da Toqi (#157) na rota real responder(), com efeitos
    mockados: nada de rede, B2, Telegram, trade ou modelo de verdade."""

    def setUp(self):
        self.mem = _Memoria()
        self.chamadas = []
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

        def llm(_p):
            self.chamadas.append("llm")
            return "Resposta de modelo para o teste."

        ze.instalar({
            "b2_salvar": self.mem.salvar,
            "b2_baixar": self.mem.ler,
            "chamar_groq": llm,
            "chamar_gemini": llm,
            "chamar_claude": llm,
            "chamar_openrouter": llm,
            "chamar_mistral": llm,
            "buscar_web": lambda _p: "",
            "consultar_saldo": lambda: {"saldo": 100.0, "pnl": 0.0},
            "datetime": datetime,
            "timezone": timezone,
            "timedelta": timedelta,
        })

    def tearDown(self):
        ze._G.clear()
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

    def _responder(self, frase, chat="toqi"):
        self.chamadas.clear()
        return ze.responder(frase, chat_id=chat)

    def _licoes(self):
        return (self.mem.dados.get(ze.LICOES_CHAVE) or {}).get("licoes") or []

    # 1-3: negacao nao executa nada
    def test_1_nao_anote_nao_grava(self):
        resp = self._responder("Não anote isso.")
        self.assertIn("Nao anotei", resp)
        self.assertEqual(self._licoes(), [])
        self.assertEqual(self.chamadas, [])

    def test_2_nao_pesquisar_nao_busca(self):
        resp = self._responder("Não quero pesquisar onde comprar celular.")
        self.assertIn("Nao vou pesquisar", resp)
        self.assertEqual(self._licoes(), [])

    def test_3_nao_melhorar_foto_nao_executa(self):
        resp = self._responder("Não melhora essa foto, só estou descrevendo.")
        self.assertIn("Nao mexi na foto", resp)
        self.assertEqual(self._licoes(), [])

    # 4: idioma afirmativo grava
    def test_4_nao_esquece_e_afirmativo_e_grava(self):
        resp = self._responder(
            "Não esquece esse fato: a oficina do carro é a do Zé.", chat="toqi-4")
        self.assertIn("Anotado", resp)
        licoes = self._licoes()
        self.assertEqual(len(licoes), 1, licoes)
        self.assertEqual(licoes[0]["intencao"], "memoria_salvar")

    # 5-8: parafrases de memorizar e de lembrete
    def test_5_pode_memorizar_grava(self):
        resp = self._responder("Pode memorizar esse detalhe para depois?",
                               chat="toqi-5")
        self.assertIn("Anotado", resp)
        self.assertEqual(len(self._licoes()), 1)
        self.assertEqual(self._licoes()[0]["intencao"], "memoria_salvar")

    def test_6_me_recorda_vira_lembrete(self):
        resp = self._responder("Me recorda de ligar amanhã.", chat="toqi-6")
        self.assertIn("lembrete", resp.lower())
        self.assertEqual(self._licoes()[0]["intencao"], "lembrete")

    def test_7_me_avisa_com_trade_vira_lembrete(self):
        resp = self._responder("Me avisa quando o trade bater a meta.",
                               chat="toqi-7")
        self.assertIn("lembrete", resp.lower())
        intencoes = {x["intencao"] for x in self._licoes()}
        self.assertIn("lembrete", intencoes)

    def test_8_nao_deixa_eu_esquecer_vira_lembrete(self):
        resp = self._responder("Não deixa eu esquecer de pagar a conta dia 5.",
                               chat="toqi-8")
        self.assertIn("lembrete", resp.lower())
        self.assertIn("lembrete", {x["intencao"] for x in self._licoes()})

    # 9-10: consulta de memoria le de volta o que foi gravado
    def test_9_o_que_guardou_le_de_volta(self):
        self._responder("Não esquece esse fato: a oficina do carro é a do Zé.",
                        chat="toqi-9")
        resp = self._responder("O que você guardou sobre mim até agora?",
                               chat="toqi-9")
        self.assertIn("aprendi", resp.lower())
        self.assertIn("oficina", resp)

    def test_10_lembra_o_que_falei_le_de_volta(self):
        self._responder("Pode memorizar esse detalhe: odeio fila de banco.",
                        chat="toqi-10")
        resp = self._responder("Lembra o que eu te falei do carro?", chat="toqi-10")
        self.assertIn("aprendi", resp.lower())
        self.assertIn("fila", resp)

    def test_bateria_de_10_casos_nunca_responde_generico(self):
        casos = (
            "Não anote isso.",
            "Não quero pesquisar onde comprar celular.",
            "Não melhora essa foto, só estou descrevendo.",
            "Não esquece esse fato: a oficina do carro é a do Zé.",
            "Pode memorizar esse detalhe para depois?",
            "Me recorda de ligar amanhã.",
            "Me avisa quando o trade bater a meta.",
            "Não deixa eu esquecer de pagar a conta dia 5.",
            "O que você guardou sobre mim até agora?",
            "Lembra o que eu te falei do carro?",
        )
        self.assertEqual(len(casos), 10)
        for i, frase in enumerate(casos):
            with self.subTest(frase=frase):
                resp = self._responder(frase, chat="bateria-%d" % i)
                self.assertTrue(resp.strip(), frase)
                self.assertFalse(ze.eh_generico(resp), (frase, resp))


# Busca web de teste: dois lojas/opcoes e a fonte. Nada de rede.
ACHADO_LOCAL = (
    "Joalheria Ouro Real, centro de Ipatinga: alianca de ouro 18k a partir "
    "de R$ 1.190, em ate 10 vezes sem juros. Outra opcao: Joalheria Central, "
    "12 vezes com juros de 1,99 por cento. FONTE: exemplo.com.br")


class TestPesquisaLocalNaRotaReal(unittest.TestCase):
    """Reprovacao do Danilo (21/12 09:36): pedido de pesquisa de preco
    local tem que ser entendido e respondido com fonte, sem menu."""

    # a frase exata do Danilo + 4 variantes do jeito dele
    FRASES = (
        ("Faz uma varredura pra mim de preço em Ipatinga de joalheria, é onde "
         "divide mais vezes com menos juros pra comprar uma aliança de ouro"),
        ("faz uma varredura pra mim de preco em ipatinga de joalheria onde "
         "divide mais vezes com menos juros pra comprar uma alianca de ouro"),
        ("me vê aí onde tem joaleria em Ipatinga que parcela em mais vezes "
         "com juros menor pra comprar aliança de ouro"),
        ("pesquisa onde comprar aliança de ouro em Ipatinga parcelando no "
         "maior número de vezes"),
        ("quanto custa aliança de ouro em Ipatinga parcelada?"),
    )

    def setUp(self):
        self.mem = _Memoria()
        self.chamadas = []
        self.buscas = []
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

        def llm(_p):
            self.chamadas.append("llm")
            return "Resposta de modelo para o teste."

        def busca(consulta):
            self.buscas.append(consulta)
            return ACHADO_LOCAL

        ze.instalar({
            "b2_salvar": self.mem.salvar,
            "b2_baixar": self.mem.ler,
            "chamar_groq": llm,
            "chamar_gemini": llm,
            "chamar_claude": llm,
            "chamar_openrouter": llm,
            "chamar_mistral": llm,
            "buscar_web": busca,
            "consultar_saldo": lambda: {"saldo": 100.0, "pnl": 0.0},
            "datetime": datetime,
            "timezone": timezone,
            "timedelta": timedelta,
        })

    def tearDown(self):
        ze._G.clear()
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

    def _responder(self, frase, chat):
        self.chamadas.clear()
        self.buscas.clear()
        return ze.responder(frase, chat_id=chat)

    def test_frase_exata_e_variantes_na_rota_real(self):
        for i, frase in enumerate(self.FRASES):
            with self.subTest(frase=frase):
                r = ze.classificar(frase)
                self.assertEqual(r["intencao"], "pesquisa_local", (frase, r))
                self.assertEqual(r["entidades"]["lugar"], "Ipatinga", (frase, r))
                self.assertIn("ipatinga", r["entidades"]["consulta_pesquisa"].lower())
                resp = self._responder(frase, chat="local-%d" % i)
                self.assertTrue(self.buscas, (frase, resp))
                self.assertIn("ipatinga", self.buscas[0].lower())
                self.assertNotIn("llm", self.chamadas, (frase, resp))
                self.assertNotIn("Nao consegui interpretar", resp)
                self.assertNotIn("1)", resp)
                self.assertNotIn("2)", resp)
                self.assertIn("fonte", resp.lower())
                self.assertIn("exemplo.com.br", resp)
                self.assertIn("Joalheria Ouro Real", resp)
                self.assertLessEqual(len(resp), 400, resp)
                self.assertFalse(ze.eh_generico(resp), resp)

    def test_negacao_de_pesquisa_local_nao_busca(self):
        frase = "Não quero pesquisar preço de aliança em Ipatinga."
        r = ze.classificar(frase)
        self.assertEqual(r["intencao"], "negacao")
        self.assertEqual(r["entidades"]["negada"], "pesquisa_local")
        resp = self._responder(frase, chat="local-neg")
        self.assertEqual(self.buscas, [])
        self.assertIn("Nao vou pesquisar", resp)

    def test_servidor_executa_a_mesma_intencao(self):
        src = _ler("agentes/zeus_app_servidor.py")
        self.assertIn('"pesquisa_local"', src)
        self.assertIn("_ze_resposta_local", src)
        self.assertIn("consulta_pesquisa_local as _ze_consulta_local", src)

    def test_painel_mostra_tres_vagas(self):
        js = _ler("zeus-app-fix.js")
        self.assertIn("de 3 vagas", js)
        self.assertNotIn("de 2 posições", js)


if __name__ == "__main__":
    unittest.main(verbosity=2)
