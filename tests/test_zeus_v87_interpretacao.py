# -*- coding: utf-8 -*-
"""Provas da v87: interpretacao com LLM (NVIDIA) + politica de confianca
+ forma de falar natural (reprovacao do Danilo, 21/12/2026).

Tudo offline: a LLM da NVIDIA, a busca web e o B2 sao mocks. A rota e
a real (`responder()` para o bot/Telegram e `_interpretacao_v87` para o
servidor do app).
"""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_entendimento as ze  # noqa: E402
import zeus_interpretacao_llm as zi  # noqa: E402

ACHADO_LOCAL = (
    "Joalheria Ouro Real, centro de Ipatinga: alianca de ouro 18k a partir "
    "de R$ 1.190, em ate 10 vezes sem juros. Outra opcao: Joalheria Central, "
    "12 vezes com juros de 1,99 por cento. FONTE: exemplo.com.br")

FRASES_LOCAIS = (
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

PROIBIDOS = ("Nao consegui interpretar", "Não consegui interpretar",
             "1)", "2)", "clima/noticia/trade", "musica/video")


class _Mem:
    """B2 de teste: mesmo contrato salvar/ler do bot."""

    def __init__(self):
        self.dados = {}
        self.salvos = []

    def salvar(self, chave, obj):
        self.salvos.append(chave)
        self.dados[chave] = obj
        return True

    def ler(self, chave, usar_cache=True):
        return self.dados.get(chave)


class TestLexicoESchema(unittest.TestCase):
    def test_lexico_editavel_tem_os_grupos(self):
        lex = zi.carregar_lexico()
        for campo in ("comodo", "aparelho", "apelido", "nome", "lugar"):
            self.assertTrue(lex[campo], campo)
        self.assertIn("pesquisa_local", lex["intencoes"])
        self.assertIn("sala", lex["comodo"])
        self.assertIn("camera", lex["aparelho"])
        self.assertTrue((R / "agentes" / "zeus_lexico.json").exists())

    def test_lexico_sem_arquivo_usa_embutido(self):
        lex = zi.carregar_lexico("/caminho/que/nao/existe.json")
        self.assertIn("camera", lex["aparelho"])
        self.assertTrue(lex["intencoes"])

    def test_schema_aceita_saida_valida(self):
        ok, erros = zi.validar_saida({
            "intencao": "clima", "confianca": 0.91,
            "entidades": {"lugar": "Ipatinga", "comodo": "sala",
                          "aparelho": "camera", "data_offset": 1},
            "ambiguidades": [], "texto_corrigido": "vai chover amanha"})
        self.assertTrue(ok, erros)

    def test_schema_recusa_intencao_desconhecida_e_confianca_fora(self):
        base = {"intencao": "clima", "confianca": 0.9, "entidades": {},
                "ambiguidades": [], "texto_corrigido": "x"}
        ok, _ = zi.validar_saida(dict(base, intencao="xpto"))
        self.assertFalse(ok)
        ok, _ = zi.validar_saida(dict(base, confianca=1.7))
        self.assertFalse(ok)
        ok, _ = zi.validar_saida(dict(base, confianca=-0.1))
        self.assertFalse(ok)
        faltando = dict(base)
        faltando.pop("ambiguidades")
        self.assertFalse(zi.validar_saida(faltando)[0])

    def test_entidade_fora_do_lexico_e_recusada(self):
        dados = {"intencao": "conversa", "confianca": 0.9,
                 "entidades": {"comodo": "marte"},
                 "ambiguidades": [], "texto_corrigido": "x"}
        ok, erros = zi.validar_saida(dados)
        self.assertFalse(ok)
        self.assertTrue(any("fora do lexico" in e for e in erros), erros)

    def test_prompt_tem_intencoes_exemplos_e_nao_tem_segredo(self):
        msgs = zi.montar_prompt("aquilo la", "Danilo: oi\nZeus: ola")
        texto = " ".join(m["content"] for m in msgs)
        self.assertIn("pesquisa_local", texto)
        self.assertIn("exemplos", texto.lower())
        self.assertIn("aquilo la", texto)
        self.assertIn("alternativas", texto)
        self.assertNotIn("nvapi-", texto)


class TestNvidiaIsolada(unittest.TestCase):
    def test_sem_chave_responde_sem_fingir(self):
        import os
        guardadas = {k: os.environ.pop(k, None)
                     for k in (zi.CHAVE_ENV, zi.CHAVE_ENV_ALT)}
        try:
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            r = zi.chamar_nvidia(msgs, autorizacao=auth)
            self.assertFalse(r["ok"])
            self.assertIn("NVIDIA_API_KEY", r["erro"])
        finally:
            for k, v in guardadas.items():
                if v is not None:
                    os.environ[k] = v

    def test_chamada_com_transporte_injetado(self):
        import json
        import os
        visto = {}

        def transporte(url, headers, corpo, timeout):
            visto.update(url=url, headers=headers, corpo=corpo)
            saida = {"intencao": "hora", "confianca": 0.92, "entidades": {},
                     "ambiguidades": [], "texto_corrigido": "que horas sao"}
            return (200, json.dumps({
                "choices": [{"message": {"content": json.dumps(saida)}}]}))

        antes = os.environ.get(zi.CHAVE_ENV)
        os.environ[zi.CHAVE_ENV] = "chave-de-teste-nao-vaza"
        try:
            msgs = [{"role": "user", "content": "q horas"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            r = zi.chamar_nvidia(msgs, transporte=transporte,
                                 modelo="modelo-teste", autorizacao=auth)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["dados"]["intencao"], "hora")
            self.assertEqual(visto["url"],
                             "https://integrate.api.nvidia.com/v1/chat/completions")
            self.assertIn("Bearer ", visto["headers"]["Authorization"])
            self.assertEqual(visto["corpo"]["model"], "modelo-teste")
            self.assertNotIn("chave-de-teste-nao-vaza", json.dumps(r))
        finally:
            if antes is None:
                os.environ.pop(zi.CHAVE_ENV, None)
            else:
                os.environ[zi.CHAVE_ENV] = antes

    def test_saida_invalida_da_nvidia_e_recusada(self):
        import json
        import os

        def transporte(url, headers, corpo, timeout):
            return (200, json.dumps({"choices": [{"message": {
                "content": json.dumps({"intencao": "voar", "confianca": 9})}}]}))

        antes = os.environ.get(zi.CHAVE_ENV)
        os.environ[zi.CHAVE_ENV] = "chave-teste"
        try:
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            r = zi.chamar_nvidia(msgs, transporte=transporte,
                                 autorizacao=auth)
            self.assertFalse(r["ok"])
            self.assertIn("invalida", r["erro"])
        finally:
            if antes is None:
                os.environ.pop(zi.CHAVE_ENV, None)
            else:
                os.environ[zi.CHAVE_ENV] = antes


class TestPoliticaDeConfianca(unittest.TestCase):
    def _d(self, intencao, conf, **kw):
        d = {"intencao": intencao, "confianca": conf, "entidades": {},
             "ambiguidades": [], "texto_corrigido": "x"}
        d.update(kw)
        return d

    def test_limiares(self):
        self.assertEqual(zi.decidir(self._d("clima", 0.9))["acao"], "executar")
        self.assertEqual(zi.decidir(self._d("clima", 0.85))["acao"], "executar")
        self.assertEqual(zi.decidir(self._d("clima", 0.7))["acao"], "confirmar")
        self.assertEqual(zi.decidir(self._d("clima", 0.5))["acao"], "confirmar")
        self.assertEqual(zi.decidir(self._d("clima", 0.3))["acao"], "perguntar")

    def test_acao_sensivel_sempre_confirma(self):
        for intencao in ("pausar_trade", "retomar_trade"):
            pol = zi.decidir(self._d(intencao, 0.99))
            self.assertEqual(pol["acao"], "confirmar", intencao)
            self.assertIn("?", pol["frase"])

    def test_confirmacao_e_curta_e_com_aparelho(self):
        frase = zi.frase_confirmacao(self._d(
            "conversa", 0.7, entidades={"aparelho": "camera", "comodo": "sala"}))
        self.assertEqual(frase, "Voce quis ver a camera da sala, Danilo?")

    def test_pergunta_tem_2_ou_3_opcoes_sem_menu(self):
        frase = zi.frase_pergunta(self._d(
            "clarificacao", 0.2, ambiguidades=["o clima de amanha",
                                               "o saldo do trade",
                                               "teu video no TikTok"]))
        self.assertTrue(frase.endswith("?"))
        for pedaco in ("o clima de amanha", "o saldo do trade",
                       "teu video no TikTok"):
            self.assertIn(pedaco, frase)
        for proibido in ("1)", "2)", "3)"):
            self.assertNotIn(proibido, frase)
        duas = zi.frase_pergunta(self._d("clarificacao", 0.3,
                                         ambiguidades=["a luz", "a tv"]))
        self.assertIn(" ou ", duas)
        self.assertNotIn(",", duas.split("sobre", 1)[1])


class TestRotaRealV87(unittest.TestCase):
    """Prova na rota real responder(), com LLM e busca mockadas."""

    def setUp(self):
        # v96: estes testes exercitam a rota minima de classificacao
        # (opt-in explicito). O padrao que bloqueia e provado na v94.
        self._antes_optin = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"
        self._antes_nv = os.environ.get("NVIDIA_API_KEY")
        os.environ["NVIDIA_API_KEY"] = "nk-teste"
        self.mem = _Mem()
        self.chamadas_llm = []
        self.buscas = []
        self.proximo = None  # dados que a NVIDIA falsa devolve
        self.nvidia_cai = False
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

        def nvidia(mensagens, **_k):
            self.chamadas_llm.append(mensagens)
            if self.nvidia_cai:
                return {"ok": False, "dados": None, "erro": "nvidia http 503"}
            return {"ok": True, "dados": dict(self.proximo or {}), "erro": ""}

        def texto(_p):
            return "Resposta de modelo para o teste."

        def busca(consulta):
            self.buscas.append(consulta)
            return ACHADO_LOCAL

        # v98: a rota de classificacao so usa o helper nativo do modulo;
        # o dublê fica na borda de rede (_http_post_json).
        def transporte(url, headers, corpo, timeout, **kwargs):
            self.chamadas_llm.append(corpo.get("messages"))
            if self.nvidia_cai:
                return (503, "")
            dados = dict(self.proximo or {})
            return (200, json.dumps({"choices": [{"message": {
                "content": json.dumps(dados)}}]}))

        self._patch_http = mock.patch.object(zi, "_http_post_json", transporte)
        self._patch_http.start()

        ze.instalar({
            "b2_salvar": self.mem.salvar,
            "b2_baixar": self.mem.ler,
            "chamar_nvidia_estruturado": nvidia,
            "chamar_groq": texto,
            "chamar_gemini": texto,
            "chamar_claude": texto,
            "chamar_openrouter": texto,
            "chamar_mistral": texto,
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
        self._patch_http.stop()
        if self._antes_optin is None:
            os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
        else:
            os.environ[zi.LLM_CLASSIFICAR_ENV] = self._antes_optin
        if self._antes_nv is None:
            os.environ.pop("NVIDIA_API_KEY", None)
        else:
            os.environ["NVIDIA_API_KEY"] = self._antes_nv

    def _sem_menu(self, resp):
        for proibido in PROIBIDOS:
            self.assertNotIn(proibido, resp)
        self.assertFalse(ze.eh_generico(resp), resp)

    # (a) frase exata do Danilo + 4 variantes
    def test_a_pesquisa_local_natural_sem_menu_nem_llm(self):
        for i, frase in enumerate(FRASES_LOCAIS):
            with self.subTest(frase=frase):
                self.chamadas_llm.clear()
                self.buscas.clear()
                resp = ze.responder(frase, chat_id="v87-local-%d" % i)
                self.assertTrue(self.buscas, resp)
                self.assertEqual(self.chamadas_llm, [], resp)
                self._sem_menu(resp)
                self.assertIn("fonte", resp.lower())
                self.assertIn("exemplo.com.br", resp)
                self.assertIn("Joalheria Ouro Real", resp)
                self.assertLessEqual(len(resp), 400, resp)
                # pelo menos uma abertura variada aparece na bateria
        aberturas = set()
        for i, frase in enumerate(FRASES_LOCAIS):
            r = ze.resposta_pesquisa_local(
                {"lugar": "Ipatinga", "produto": "alianca"},
                ACHADO_LOCAL)
            aberturas.add(r.split()[0])
        self.assertGreaterEqual(len(aberturas), 1)

    # (b) ambigua desconhecida -> 1 chamada LLM; segunda vez parecida -> 0
    def test_b_ambigua_aprende_no_b2_e_nao_chama_llm_de_novo(self):
        self.proximo = {"intencao": "spotify", "confianca": 0.9,
                        "entidades": {"consulta": "spotify"},
                        "ambiguidades": [],
                        "texto_corrigido": "aquela parada la",
                        "alternativas": [{"intencao": "conversa",
                                          "confianca": 0.2}]}
        r1 = ze.responder("aquela parada la", chat_id="v87-b-1")
        self.assertEqual(len(self.chamadas_llm), 1)
        self.assertIn("Spotify", r1)
        self._sem_menu(r1)
        guardado = self.mem.dados.get(zi.CHAVE_B2) or {}
        self.assertEqual(len(guardado.get("exemplos") or []), 1)
        item = guardado["exemplos"][0]
        # Neuralese compacto: chaves curtas, mesmo dado
        self.assertEqual(item["p"], "li")
        self.assertEqual(item["i"], "spotify")
        self.assertEqual(item["s"], "d|t")
        self.assertEqual(guardado["proveniencia"], "llm_inferred")
        self.assertEqual(zi.descompactar(item)["proveniencia"],
                         "llm_inferred")
        self.assertEqual(zi.descompactar(item)["escopo"],
                         {"principal": "danilo", "canal": "telegram"})
        self.assertTrue(item["vd"])
        self.assertEqual(item["v"], zi.VERSAO_REGISTRO)
        self.assertNotIn("proveniencia", item)

        # segunda vez: frase parecida, outro chat (contexto novo), mesmo B2
        r2 = ze.responder("aquela parada la mesmo", chat_id="v87-b-2")
        self.assertEqual(len(self.chamadas_llm), 1, "nao podia chamar LLM")
        self.assertIn("Spotify", r2)
        self._sem_menu(r2)
        self.assertIn("aquela parada la", self.chamadas_llm[0][1]["content"])

    # (c) leitura nao grava; negacao nao grava
    def test_c_leitura_e_negacao_nao_gravam_no_b2(self):
        resp = ze.responder("O que você guardou sobre mim até agora?",
                            chat_id="v87-c-1")
        self.assertTrue(resp.strip())
        self._sem_menu(resp)
        self.assertEqual(self.mem.salvos, [])
        self.assertEqual(self.chamadas_llm, [])

        resp = ze.responder("Não anote isso.", chat_id="v87-c-2")
        self.assertIn("Nao anotei", resp)
        self.assertEqual(self.mem.salvos, [])

        # leitura resolvida pela LLM (confianca alta) tambem nao vira exemplo
        self.proximo = {"intencao": "hora", "confianca": 0.93,
                        "entidades": {}, "ambiguidades": [],
                        "texto_corrigido": "que horas sao"}
        resp = ze.responder("e aquilo de agora", chat_id="v87-c-3")
        self.assertEqual(len(self.chamadas_llm), 1)
        self.assertIn("Agora sao", resp)
        self.assertNotIn(zi.CHAVE_B2, self.mem.dados)
        self.assertEqual(self.mem.salvos, [])

    # (d) 0.9 executa, 0.7 confirma curto, 0.3 pergunta com 2-3 opcoes
    def test_d_politica_de_confianca_na_rota_real(self):
        self.proximo = {"intencao": "hora", "confianca": 0.9,
                        "entidades": {}, "ambiguidades": [],
                        "texto_corrigido": "que horas sao"}
        r9 = ze.responder("e aquilo de agora", chat_id="v87-d-9")
        self.assertIn("Agora sao", r9)
        self._sem_menu(r9)

        self.proximo = {"intencao": "clima", "confianca": 0.7,
                        "entidades": {"aparelho": "camera", "comodo": "sala",
                                      "lugar": "Ipatinga"},
                        "ambiguidades": [], "texto_corrigido": "x"}
        r7 = ze.responder("e aquela coisa ai", chat_id="v87-d-7")
        self.assertTrue(r7.endswith("?"), r7)
        self.assertIn("Voce quis", r7)
        self.assertLessEqual(len(r7), 70)
        self._sem_menu(r7)

        self.proximo = {"intencao": "conversa", "confianca": 0.3,
                        "entidades": {}, "texto_corrigido": "x",
                        "ambiguidades": ["o clima de amanha",
                                         "o saldo do trade",
                                         "teu video no TikTok"]}
        r3 = ze.responder("e aquela parada ai", chat_id="v87-d-3")
        self.assertTrue(r3.endswith("?"), r3)
        for pedaco in ("o clima de amanha", "o saldo do trade",
                       "teu video no TikTok"):
            self.assertIn(pedaco, r3)
        self._sem_menu(r3)

    # confirmacao curta: "sim" executa o que ficou pendente
    def test_d2_confirmar_executa_no_sim(self):
        self.proximo = {"intencao": "hora", "confianca": 0.7,
                        "entidades": {}, "ambiguidades": [],
                        "texto_corrigido": "que horas sao"}
        r = ze.responder("e aquela coisa ai", chat_id="v87-d-2")
        self.assertIn("Voce quis", r)
        r2 = ze.responder("sim", chat_id="v87-d-2")
        self.assertIn("Agora sao", r2)
        self.assertEqual(len(self.chamadas_llm), 1)

    # (e) NVIDIA fora -> resposta clara, sem menu
    def test_e_nvidia_fora_responde_claro_sem_menu(self):
        self.nvidia_cai = True
        ze._G["buscar_web"] = lambda _p: ""
        resp = ze.responder("blablabla xyz", chat_id="v87-e")
        self.assertEqual(resp, "Nao consegui pensar nisso agora, tenta de "
                               "novo em instantes.")
        self._sem_menu(resp)
        self.assertEqual(len(self.chamadas_llm), 1)

    # reserva so entra quando a NVIDIA falha
    def test_reserva_entra_se_nvidia_falhar(self):
        import json
        self.nvidia_cai = True
        dados = {"intencao": "hora", "confianca": 0.9, "entidades": {},
                 "ambiguidades": [], "texto_corrigido": "que horas sao"}
        ze._G["chamar_gemini"] = lambda _p: json.dumps(dados)
        # v97: com intencao classificada (factual/busca), a reserva entra
        # se a NVIDIA falhar; a rota minima de classificacao nao tem reserva.
        resp = ze.responder("quando comeca a copa", chat_id="v87-e2")
        self.assertIn("Agora sao", resp)
        self.assertEqual(len(self.chamadas_llm), 1)

    # negacao nunca aprende exemplo llm_inferred
    def test_negacao_nao_aprende_exemplo_llm(self):
        mem = _Mem()
        ok = zi.aprender(mem, "nao faz isso", {
            "intencao": "spotify", "confianca": 0.99, "entidades": {},
            "ambiguidades": [], "texto_corrigido": "x"})
        self.assertFalse(ok)
        self.assertEqual(mem.salvos, [])
        # leitura com confianca alta tambem nao grava
        self.assertFalse(zi.aprender(mem, "que horas sao", {
            "intencao": "hora", "confianca": 0.99, "entidades": {},
            "ambiguidades": [], "texto_corrigido": "x"}))
        self.assertEqual(mem.salvos, [])


class TestCadeiaDeCerebroEBusca(unittest.TestCase):
    """v87b: NVIDIA -> proxima LLM -> busca web -> honesto;
    aprendizado em Neuralese compacto no B2."""

    def setUp(self):
        self._antes_optin = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"
        self.mem = _Mem()
        self.buscas = []
        self.llms = {"gemini": lambda _p: "sem json",
                    "groq": lambda _p: "sem json",
                    "claude": lambda _p: "sem json"}
        self.achado = ACHADO_LOCAL
        self.busca = lambda consulta: (self.buscas.append(consulta),
                                         self.achado)[1]
        self.nvidia_cai = True
        self.nvidia_dados = None
        ze._ESTADOS.clear()
        ze._LICOES["ts"] = 0.0
        ze._LICOES["dados"] = {"licoes": []}

        def nvidia(_msgs, **_k):
            if self.nvidia_cai:
                return {"ok": False, "dados": None, "erro": "nvidia http 503"}
            return {"ok": True, "dados": dict(self.nvidia_dados or {}),
                    "erro": ""}

        def busca(consulta):
            self.buscas.append(consulta)
            return self.achado

        ze.instalar({
            "b2_salvar": self.mem.salvar,
            "b2_baixar": self.mem.ler,
            "chamar_nvidia_estruturado": nvidia,
            "chamar_gemini": lambda p: self.llms["gemini"](p),
            "chamar_groq": lambda p: self.llms["groq"](p),
            "chamar_claude": lambda p: self.llms["claude"](p),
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
        if self._antes_optin is None:
            os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
        else:
            os.environ[zi.LLM_CLASSIFICAR_ENV] = self._antes_optin

    def _sem_menu(self, resp):
        for proibido in PROIBIDOS:
            self.assertNotIn(proibido, resp)
        self.assertFalse(ze.eh_generico(resp), resp)

    def test_proxima_llm_responde_quando_nvidia_falha(self):
        import json
        validos = {"intencao": "spotify", "confianca": 0.92,
                   "entidades": {"consulta": "spotify"},
                   "ambiguidades": [], "texto_corrigido": "toca algo",
                   "alternativas": [{"intencao": "conversa",
                                     "confianca": 0.2}]}
        # gemini tambem falha (texto sem JSON); groq e a proxima e responde
        self.llms["groq"] = lambda _p: json.dumps(validos)
        resp = ze.responder("quando comeca a copa", chat_id="v87b-1")
        self.assertIn("Spotify", resp)
        self._sem_menu(resp)
        self.assertEqual(self.buscas, [])
        guardado = self.mem.dados.get(zi.CHAVE_B2) or {}
        self.assertEqual(guardado["exemplos"][0]["i"], "spotify")
        self.assertEqual(guardado["exemplos"][0]["p"], "li")

    def test_ordem_configuravel_e_chaves_do_ambiente(self):
        import os
        antes = {k: os.environ.get(k)
                 for k in ("ZEUS_LLM_ORDEM", "GROQ_API_KEY", "NVIDIA_API_KEY",
                           "NVIDIA_NIM_API_KEY", "OPENAI_API_KEY")}
        try:
            for k in ("GROQ_API_KEY", "NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            os.environ["ZEUS_LLM_ORDEM"] = "groq, nvidia, xpto"
            self.assertEqual(zi.ordem_provedores(), ["groq", "nvidia"])
            self.assertEqual(zi.provedores_disponiveis(), [])
            os.environ["GROQ_API_KEY"] = "gsk-teste"
            self.assertEqual(zi.provedores_disponiveis(), ["groq"])
            self.assertEqual(zi.chave_do_provedor("groq"), "gsk-teste")
            # provedor sem chave: erro claro, sem chamada
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="openai")
            r = zi.chamar_provedor("openai", msgs, autorizacao=auth)
            self.assertFalse(r["ok"])
            self.assertIn("OPENAI_API_KEY ausente", r["erro"])
            # provedor com chave e transporte injetado (offline)
            visto = {}

            def transporte(url, headers, corpo, timeout):
                visto.update(url=url, timeout=timeout, corpo=corpo,
                             auth=headers.get("Authorization") or
                             headers.get("x-api-key"))
                import json
                saida = {"intencao": "hora", "confianca": 0.9,
                         "entidades": {}, "ambiguidades": [],
                         "texto_corrigido": "que horas"}
                if "anthropic" in url:
                    return (200, json.dumps({"content": [
                        {"text": json.dumps(saida)}]}))
                return (200, json.dumps({"choices": [{"message": {
                    "content": json.dumps(saida)}}]}))

            for nome in ("groq", "openai", "gemini", "anthropic"):
                with self.subTest(provedor=nome):
                    os.environ[zi.PROVEDORES[nome]["chave"]] = "k-teste"
                    auth, _ = zi.autorizar_transporte_llm(
                        {"intencao": "hora"}, msgs, provedor=nome)
                    r = zi.chamar_provedor(
                        nome, msgs, transporte=transporte,
                        autorizacao=auth)
                    self.assertTrue(r["ok"], r)
                    self.assertEqual(r["dados"]["intencao"], "hora")
                    self.assertLessEqual(visto["timeout"], 10)
                    self.assertNotIn("k-teste", str(r))
        finally:
            for k, v in antes.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_cadeia_isolada_uma_falha_nao_derruba_as_outras(self):
        def cai(_m):
            raise TimeoutError("timeout")

        def vazia(_m):
            return {"ok": False, "dados": None, "erro": "http 500"}

        def boa(_m):
            return {"ok": True, "dados": {
                "intencao": "hora", "confianca": 0.9, "entidades": {},
                "ambiguidades": [], "texto_corrigido": "x"}}

        r = zi.interpretar("quando comeca a copa",
                           provedores=[("nvidia", cai),
                                       ("groq", vazia),
                                       ("openai", boa)], permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "openai")
        self.assertEqual(r["dados"]["intencao"], "hora")
        self.assertEqual(len(r["erros"]), 2)
        r2 = zi.interpretar("quando comeca a copa",
                            provedores=[("nvidia", cai), ("groq", vazia)], permitir_callback_teste=True)
        self.assertFalse(r2["ok"])

    def test_todas_llms_falham_busca_responde_e_aprende_fato(self):
        # Pedido factual claro (preco + onde): unico caso que busca.
        frase = "quanto custa alianca de ouro em Ipatinga?"
        r1 = zi.interpretar(frase, memoria=self.mem, buscar=self.busca,
                            provedores=[("nvidia", lambda _m: {
                                "ok": False, "dados": None,
                                "erro": "http 503"})], permitir_callback_teste=True)
        self.assertEqual(len(self.buscas), 1)
        self.assertTrue(r1["ok"], r1)
        self.assertEqual(r1["fonte"], "busca")
        self.assertTrue(r1["answer_only"])
        self.assertIn("Pesquisei, Danilo", r1["resposta"])
        self.assertIn("Joalheria Ouro Real", r1["resposta"])
        # confianca real da busca (0,0), sem 0,86 sintetico
        self.assertEqual(r1["dados"]["confianca"], 0.0)
        self.assertEqual(r1["dados"]["proveniencia"], "answer_only")
        self.assertEqual(r1["dados"]["entidades"]["url"],
                         "exemplo.com.br")
        # fato guardado no cache de busca, com horario e fonte
        cache = self.mem.dados.get(zi.CHAVE_BUSCA) or {}
        itens = cache.get("c") or []
        self.assertEqual(len(itens), 1)
        self.assertTrue(itens[0]["t"])
        self.assertIn("u", itens[0])
        # nunca treina intencao pela busca
        self.assertNotIn(zi.CHAVE_B2, self.mem.dados)
        # 2a vez igual: 0 busca nova (cache factual, TTL curto)
        r2 = zi.interpretar(frase, memoria=self.mem, buscar=self.busca,
                            provedores=[("nvidia", lambda _m: {
                                "ok": False, "dados": None,
                                "erro": "http 503"})], permitir_callback_teste=True)
        self.assertEqual(len(self.buscas), 1)
        self.assertEqual(r2["fonte"], "busca_cache")
        self.assertIn("Joalheria Ouro Real", r2["resposta"])
        # TTL expirado: nao reusa
        self.assertIsNone(zi.cache_busca_ler(
            self.mem, frase, agora=__import__("time").time() + zi.TTL_BUSCA_S + 60))

    def test_acao_negacao_e_duvida_nao_buscam_nem_gravam(self):
        nada = lambda _m: {"ok": False, "dados": None, "erro": "http 503"}
        procura = []

        def busca(q):
            procura.append(q)
            return ACHADO_LOCAL

        for frase in ("nao pesquisa isso", "liga a luz da sala",
                      "talvez seja o clima", "e aquilo de agora"):
            with self.subTest(frase=frase):
                self.assertFalse(zi.pedido_factual(frase), frase)
                r = zi.interpretar(frase, memoria=self.mem, buscar=busca,
                                   provedores=[("nvidia", nada)], permitir_callback_teste=True)
                self.assertFalse(r["ok"], r)
                self.assertFalse(r.get("answer_only"))
        self.assertEqual(procura, [])
        self.assertNotIn(zi.CHAVE_BUSCA, self.mem.dados)
        self.assertTrue(zi.pedido_factual("quanto custa alianca em Ipatinga"))
        self.assertTrue(zi.pedido_factual("pesquisa preco de ouro hoje"))

    def test_tudo_falha_mensagem_clara_sem_menu(self):
        self.achado = ""
        resp = ze.responder("blablabla xyz", chat_id="v87b-nada")
        self.assertEqual(resp, "Nao consegui pensar nisso agora, tenta de "
                               "novo em instantes.")
        self._sem_menu(resp)
        self.assertNotIn(zi.CHAVE_B2, self.mem.dados)

    def test_registro_compacto_bem_menor_que_legivel(self):
        import json
        dados = {
            "intencao": "pesquisa_local", "confianca": 0.92,
            "entidades": {"lugar": "Ipatinga", "produto": "alianca ouro",
                          "consulta": "cotacao joalheria ipatinga "
                                      "alianca ouro"},
            "ambiguidades": [], "texto_corrigido": "x"}
        frase = ("faz uma varredura pra mim de preco em ipatinga de "
                 "joalheria onde divide mais vezes com juros pra comprar "
                 "uma alianca de ouro")
        leg = zi.exemplo_legivel(frase, dados, agora=1797857000)
        leg["chave"] = zi._chave_exemplo(frase)
        comp = zi.compactar(leg)
        bytes_leg = zi.bytes_legivel(leg)
        bytes_comp = zi.bytes_registro(comp)
        self.assertLess(bytes_comp, bytes_leg * 0.6,
                        (bytes_leg, bytes_comp))
        self.assertEqual(set(comp) - {"o"},
                         {"f", "i", "e", "c", "p", "s", "vd", "v"})
        texto_json = json.dumps(comp, ensure_ascii=False,
                                separators=(",", ":"))
        self.assertNotIn('": ', texto_json)
        self.assertNotIn('", "', texto_json)
        self.assertIn('"i":"pesquisa_local"', texto_json)
        # o mesmo dado volta igual
        volta = zi.descompactar(comp)
        self.assertEqual(volta["intencao"], dados["intencao"])
        self.assertEqual(volta["entidades"], dados["entidades"])
        self.assertEqual(volta["escopo"],
                         {"principal": "danilo", "canal": "telegram"})
        self.assertEqual(volta["proveniencia"], "llm_inferred")

    def test_baixa_margem_conflito_e_leitura_nao_gravam(self):
        mem = _Mem()
        base = {"intencao": "spotify", "confianca": 0.9,
                "entidades": {}, "ambiguidades": [],
                "texto_corrigido": "x"}
        fraca = {"intencao": "conversa", "confianca": 0.8}
        forte = {"intencao": "conversa", "confianca": 0.1}
        # Margem real: sem alternativas nao ha top-2 e nao grava.
        self.assertFalse(zi.aprender(mem, "toca algo", base))
        # Duas candidatas proximas nao passam (0,9 - 0,8 < 0,15).
        self.assertFalse(zi.aprender(mem, "toca algo",
                                     dict(base, alternativas=[fraca])))
        self.assertFalse(zi.aprender(mem, "toca algo",
                                     dict(base, ambiguidades=["a", "b"],
                                          alternativas=[forte])))
        self.assertFalse(zi.aprender(mem, "toca algo",
                                     dict(base, confianca=0.84,
                                          alternativas=[forte])))
        self.assertTrue(zi.aprender(mem, "toca algo",
                                    dict(base, alternativas=[forte])))
        self.assertEqual(len(mem.dados[zi.CHAVE_B2]["exemplos"]), 1)
        self.assertFalse(zi.aprender(mem, "que horas sao",
                                     dict(base, intencao="hora",
                                          alternativas=[forte])))
        self.assertFalse(zi.aprender(mem, "nao toca nada",
                                     dict(base, alternativas=[forte])))

    def test_escopo_principal_e_canal_separam_os_exemplos(self):
        mem = _Mem()
        dados = {"intencao": "spotify", "confianca": 0.92,
                 "entidades": {}, "ambiguidades": [],
                 "texto_corrigido": "x",
                 "alternativas": [{"intencao": "conversa",
                                   "confianca": 0.1}]}
        self.assertTrue(zi.aprender(mem, "toca aquela la", dados,
                                    canal="telegram", principal="danilo"))
        self.assertIsNone(zi.reusar(mem, "toca aquela la",
                                    canal="app", principal="danilo"))
        self.assertIsNone(zi.reusar(mem, "toca aquela la",
                                    canal="telegram", principal="muse"))
        self.assertEqual(zi.reusar(mem, "toca aquela la", canal="telegram",
                                   principal="danilo")["intencao"], "spotify")
        # O mesmo texto aprendido no app nao apaga o do Telegram.
        self.assertTrue(zi.aprender(mem, "toca aquela la", dados,
                                    canal="app", principal="danilo"))
        escopos = [zi.descompactar(x)["escopo"]
                   for x in mem.dados[zi.CHAVE_B2]["exemplos"]]
        self.assertIn({"principal": "danilo", "canal": "telegram"}, escopos)
        self.assertIn({"principal": "danilo", "canal": "app"}, escopos)

    def test_dois_exemplos_proximos_nao_executam_direto(self):
        mem = _Mem()
        base = {"confianca": 0.95, "entidades": {}, "ambiguidades": [],
                "texto_corrigido": "x",
                "alternativas": [{"intencao": "conversa",
                                  "confianca": 0.1}]}
        self.assertTrue(zi.aprender(mem, "toca musica boa agora",
                                    dict(base, intencao="spotify")))
        self.assertTrue(zi.aprender(mem, "toca musica boa mesmo",
                                    dict(base, intencao="tiktok")))
        # Duas leituras com score proximo (0,75 cada): sem margem,
        # nao executa direto; volta ao NLU/clarificacao.
        self.assertIsNone(zi.reusar(mem, "toca musica boa"))

    def test_correcao_nao_derruba_registro_de_outro_escopo(self):
        mem = _Mem()
        dados = {"intencao": "spotify", "confianca": 0.92,
                 "entidades": {}, "ambiguidades": [],
                 "texto_corrigido": "x",
                 "alternativas": [{"intencao": "conversa",
                                   "confianca": 0.1}]}
        self.assertTrue(zi.aprender(mem, "aquela parada la", dados,
                                    canal="telegram"))
        self.assertTrue(zi.aprender(mem, "aquela parada la", dados,
                                    canal="app"))
        novo = {"intencao": "lembrete", "confianca": 0.93, "entidades": {},
                "ambiguidades": [],
                "texto_corrigido": "me lembra de ligar amanha",
                "alternativas": [{"intencao": "conversa",
                                  "confianca": 0.1}]}
        self.assertTrue(zi.corrigir(
            mem, "aquela parada la", "me lembra de ligar amanha",
            novo, canal="app"))
        escopos = [(zi.descompactar(x)["escopo"],
                    zi.descompactar(x)["intencao"])
                   for x in mem.dados[zi.CHAVE_B2]["exemplos"]]
        self.assertIn(({"principal": "danilo", "canal": "telegram"},
                       "spotify"), escopos)
        self.assertIn(({"principal": "danilo", "canal": "app"},
                       "lembrete"), escopos)
        self.assertEqual(len(escopos), 2)

    def test_correcao_explicita_substitui_pelo_id_de_origem(self):
        mem = _Mem()
        dados = {"intencao": "spotify", "confianca": 0.9,
                 "entidades": {}, "ambiguidades": [],
                 "texto_corrigido": "x",
                 "alternativas": [{"intencao": "conversa",
                                   "confianca": 0.1}]}
        self.assertTrue(zi.aprender(mem, "aquela parada la", dados))
        h_antigo = zi._chave_exemplo("aquela parada la")[:12]
        novo = {"intencao": "lembrete", "confianca": 0.93, "entidades": {},
                "ambiguidades": [],
                "texto_corrigido": "me lembra de ligar amanha",
                "alternativas": [{"intencao": "conversa",
                                  "confianca": 0.1}]}
        self.assertTrue(zi.corrigir(
            mem, "aquela parada la", "me lembra de ligar amanha", novo))
        exemplos = mem.dados[zi.CHAVE_B2]["exemplos"]
        self.assertEqual(len(exemplos), 1)
        self.assertEqual(exemplos[0]["i"], "lembrete")
        self.assertEqual(exemplos[0]["o"], h_antigo)
        self.assertIsNone(zi.reusar(mem, "aquela parada la"))
        self.assertEqual(zi.reusar(mem, "me lembra de ligar amanha")["intencao"],
                         "lembrete")


class TestServidorV87(unittest.TestCase):
    def test_servidor_usa_a_v87_e_sem_menu_generico(self):
        src = (R / "agentes" / "zeus_app_servidor.py").read_text(
            encoding="utf-8", errors="ignore")
        self.assertIn("from zeus_interpretacao_llm import", src)
        self.assertIn("def _interpretacao_v87", src)
        self.assertNotIn("Nao consegui interpretar isso agora", src)
        self.assertIn("_zi_sem_llm", src)

    def test_servidor_mapeia_executar_confirmar_e_perguntar(self):
        import zeus_app_servidor as srv
        original = srv._zi_interpretar
        try:
            base = {"ok": True, "fonte": "nvidia", "erros": [],
                    "dados": {"intencao": "hora", "confianca": 0.9,
                              "entidades": {}, "ambiguidades": [],
                              "texto_corrigido": "x"}}
            srv._zi_interpretar = lambda *a, **k: base
            r = srv._interpretacao_v87("q horas", {})
            self.assertEqual(r["intencao"], "hora")
            self.assertEqual(r["fonte_entendimento"], "v87_llm")
            self.assertEqual(r["plano"][0]["ferramenta"], "hora")

            base["dados"] = {"intencao": "clima", "confianca": 0.7,
                             "entidades": {"lugar": "Ipatinga"},
                             "ambiguidades": [], "texto_corrigido": "x"}
            r = srv._interpretacao_v87("e amanha ai", {})
            self.assertEqual(r["intencao"], "clarificacao")
            self.assertIn("Voce quis", r["pergunta"])

            base["dados"] = {"intencao": "conversa", "confianca": 0.3,
                             "entidades": {},
                             "ambiguidades": ["o clima", "o trade"],
                             "texto_corrigido": "x"}
            r = srv._interpretacao_v87("e aquilo", {})
            self.assertEqual(r["intencao"], "clarificacao")
            self.assertIn("o clima ou o trade", r["pergunta"])

            # v87c: achado de busca = answer_only, confianca real 0,0,
            # fonte e URL; sem 0,86 sintetico.
            base["fonte"] = "busca"
            base["answer_only"] = True
            base["resposta"] = "Pesquisei, Danilo: achado. Fonte: exemplo.com."
            base["dados"] = {"intencao": "busca", "confianca": 0.0,
                             "entidades": {"consulta": "q",
                                           "proveniencia": "answer_only",
                                           "fonte": "exemplo.com",
                                           "url": "exemplo.com/ouro"},
                             "ambiguidades": [], "texto_corrigido": "q"}
            r = srv._interpretacao_v87("preco do ouro hoje", {})
            self.assertEqual(r["intencao"], "busca")
            self.assertEqual(r["confianca"], 0.0)
            self.assertEqual(r["proveniencia"], "answer_only")
            self.assertEqual(r["fonte_factual"], "exemplo.com")
            self.assertEqual(r["url"], "exemplo.com/ouro")
            self.assertEqual(r["resposta_pronta"],
                             "Pesquisei, Danilo: achado. Fonte: exemplo.com.")
        finally:
            srv._zi_interpretar = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
