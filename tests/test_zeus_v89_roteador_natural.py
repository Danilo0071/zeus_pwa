# -*- coding: utf-8 -*-
"""Provas da v89: roteador hibrido (rota rapida local sem LLM -> LLM
estruturada -> busca/recusa honesta). Tudo offline com dublês.
"""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_roteador_natural as rn  # noqa: E402
import zeus_interpretacao_llm as zi  # noqa: E402

ACHADO = ("Joalheria Ouro Real, centro de Ipatinga: alianca de ouro 18k a "
          "partir de R$ 1.190, em ate 10 vezes sem juros. FONTE: exemplo.com.br")


class _Mem:
    def __init__(self):
        self.dados = {}
        self.salvos = []

    def salvar(self, chave, obj):
        self.salvos.append(chave)
        self.dados[chave] = obj
        return True

    def ler(self, chave, usar_cache=True):
        return self.dados.get(chave)


def _dados(intencao="hora", conf=0.9, **kw):
    d = {"intencao": intencao, "confianca": conf, "entidades": {},
         "ambiguidades": [], "texto_corrigido": "x",
         "alternativas": [{"intencao": "conversa", "confianca": 0.1}]}
    d.update(kw)
    return d


class TestRotaRapida(unittest.TestCase):
    def test_frases_comuns_roteiam_sem_llm(self):
        lex = zi.carregar_lexico()
        casos = {
            "que horas sao": "hora",
            "que horas e agora?": "hora",
            "como ta o tempo": "clima",
            "vai chover amanha em ipatinga": "clima",
            "o que voce guardou sobre mim ate agora?": "memoria_listar",
            "me lembra de ligar amanha": "lembrete",
            "me avisa quando o trade bater a meta": "lembrete",
            "quanto custa alianca de ouro em Ipatinga?": "pesquisa_local",
            "toca uma musica no spotify": "spotify",
            "meus emails de hoje": "google",
            "pausa as entradas do robo": "pausar_trade",
        }
        for frase, esperado in casos.items():
            with self.subTest(frase=frase):
                rota = rn.rotar(frase, lex)
                self.assertIsInstance(rota, dict, rn.diagnosticar(frase))
                self.assertEqual(rota["intencao"], esperado)
                self.assertEqual(rota["proveniencia"], "roteador_rapido")
                self.assertGreaterEqual(rota["confianca"], 0.6)
                self.assertTrue(rota["alternativas"])
                self.assertNotEqual(rota["alternativas"][0]["intencao"],
                                    esperado)
                ok, erros = zi.validar_saida(rota, lex)
                self.assertTrue(ok, erros)
                diag = rn.diagnosticar(frase)
                self.assertTrue(diag["rotou"])
                self.assertGreaterEqual(diag["margem"], rn.MARGEM_MIN)

    def test_interpretar_nao_chama_llm_quando_rota_rapida_decide(self):
        chamadas = []

        def llm(_msgs):
            chamadas.append(1)
            return {"ok": True, "dados": _dados(), "erro": ""}

        r = zi.interpretar("que horas sao", llm=llm, permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "roteador_rapido")
        self.assertTrue(r.get("sem_llm"))
        self.assertEqual(r["dados"]["intencao"], "hora")
        self.assertEqual(chamadas, [], "LLM foi chamada a toa")
        self.assertFalse(r["dados"].get("aprendeu"))

    def test_duvida_chama_llm_e_nao_rota(self):
        chamadas = []

        def llm(_msgs):
            chamadas.append(1)
            return {"ok": True, "dados": _dados("conversa", 0.6), "erro": ""}

        self.assertIsNone(rn.rotar("e aquilo de agora"))
        diag = rn.diagnosticar("e aquilo de agora")
        self.assertFalse(diag["rotou"])
        # v96: frase sem intencao classificada so vai a LLM com opt-in
        self.assertEqual(os.environ.get(zi.LLM_CLASSIFICAR_ENV), None)
        self.assertFalse(zi.interpretar("e aquilo de agora", llm=llm, permitir_callback_teste=True)["ok"])
        self.assertEqual(chamadas, [])
        antes = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        antes_nv = os.environ.get("NVIDIA_API_KEY")
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"
        os.environ["NVIDIA_API_KEY"] = "nk"
        posts = []
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("conversa", 0.6))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            posts.append(corpo.get("messages"))
            return (200, payload)

        try:
            with mock.patch.object(zi, "_http_post_json", transporte):
                r = zi.interpretar("e aquilo de agora", llm=llm, permitir_callback_teste=True)
        finally:
            if antes is None:
                os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
            else:
                os.environ[zi.LLM_CLASSIFICAR_ENV] = antes
            if antes_nv is None:
                os.environ.pop("NVIDIA_API_KEY", None)
            else:
                os.environ["NVIDIA_API_KEY"] = antes_nv
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "nvidia")
        self.assertEqual(len(posts), 1,
                         "LLM nativa tinha de ser chamada na duvida")
        self.assertEqual(chamadas, [],
                         "callback injetado nao e usado na classificacao")

    def test_ambiguidade_sem_margem_nao_rota(self):
        protos = {"clima": ("como ta o tempo",),
                  "hora": ("como ta o tempo",)}
        diag = rn.diagnosticar("como ta o tempo", protos)
        self.assertFalse(diag["rotou"])
        self.assertEqual(diag["motivo"], "ambiguo")
        self.assertIsNone(rn.rotar("como ta o tempo", prototipos=protos))

    def test_negacao_nunca_rota_nem_executa(self):
        lex = zi.carregar_lexico()
        for frase in ("nao pesquisa isso", "nao anota isso",
                      "nao quero pesquisar onde comprar celular"):
            with self.subTest(frase=frase):
                self.assertIsNone(rn.rotar(frase, lex))
                self.assertFalse(rn.diagnosticar(frase)["rotou"])
                r = zi.interpretar(frase, llm=lambda _m: {
                    "ok": False, "dados": None, "erro": "http 503"}, permitir_callback_teste=True)
                self.assertFalse(r["ok"])
                self.assertNotEqual(r.get("fonte"), "roteador_rapido")

    def test_fora_de_escopo_nao_rota(self):
        for frase in ("blablabla xyz", "qual a capital da xpto",
                      "e aquilo de agora"):
            with self.subTest(frase=frase):
                self.assertIsNone(rn.rotar(frase))

    def test_sem_margem_real_nunca_grava(self):
        mem = _Mem()
        # rota rapida nao chama aprender; sem top-2 nao ha margem e nao grava
        sem_alt = _dados("spotify", 0.9)
        sem_alt.pop("alternativas")
        self.assertFalse(zi.pode_gravar(sem_alt, "toca algo"))
        self.assertFalse(zi.aprender(mem, "toca algo", sem_alt))
        self.assertEqual(mem.salvos, [])

    def test_confianca_media_parafraseia_e_nao_executa(self):
        rota = rn.rotar("como ta o clima em ipatinga amanha",
                        zi.carregar_lexico())
        self.assertIsNotNone(rota)
        self.assertEqual(rota["intencao"], "clima")
        self.assertLess(rota["confianca"], rn.EXECUTAR_A_PARTIR)
        pol = zi.decidir(rota)
        self.assertEqual(pol["acao"], "confirmar")
        self.assertIn("Voce quis", pol["frase"])
        self.assertIn("clima", pol["frase"])
        self.assertTrue(pol["frase"].endswith("?"))

    def test_alta_confianca_executa(self):
        rota = rn.rotar("que horas sao", zi.carregar_lexico())
        self.assertEqual(zi.decidir(rota)["acao"], "executar")


class TestCadeiaEHonestidade(unittest.TestCase):
    def setUp(self):
        # v96: rota minima de classificacao com opt-in explicito.
        self._antes_optin = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"

    def tearDown(self):
        if self._antes_optin is None:
            os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
        else:
            os.environ[zi.LLM_CLASSIFICAR_ENV] = self._antes_optin

    def test_memoria_e_consultada_antes_de_tudo(self):
        mem = _Mem()
        dados = _dados("spotify", 0.92,
                       alternativas=[{"intencao": "conversa",
                                      "confianca": 0.1}])
        self.assertTrue(zi.aprender(mem, "toca aquela la", dados))
        chamadas = []

        def llm(_msgs):
            chamadas.append(1)
            raise AssertionError("nao podia chamar LLM")

        r = zi.interpretar("toca aquela la", memoria=mem, llm=llm, permitir_callback_teste=True)
        self.assertTrue(r["ok"])
        self.assertEqual(r["fonte"], "b2")
        self.assertEqual(chamadas, [])

    def test_provedor_com_json_ou_schema_invalido_passa_para_o_proximo(self):
        invalidos = [
            lambda _m: {"ok": True, "dados": {"intencao": "xpto"},
                        "erro": ""},
            lambda _m: {"ok": True, "dados": _dados(conf=9), "erro": ""},
        ]
        bom = lambda _m: {"ok": True, "dados": _dados("hora"), "erro": ""}
        for i, ruim in enumerate(invalidos):
            with self.subTest(caso=i):
                r = zi.interpretar("quando comeca a copa",
                                   provedores=[("nvidia", ruim), ("groq", bom)], permitir_callback_teste=True)
                self.assertTrue(r["ok"], r)
                self.assertEqual(r["fonte"], "groq")
                self.assertEqual(len(r["erros"]), 1)

    def test_timeout_passa_para_o_proximo_sem_vazar_chave(self):
        visto = {}

        def transporte_timeout(url, headers, corpo, timeout):
            visto["timeout"] = timeout
            raise TimeoutError("estourou")

        def transporte_ok(url, headers, corpo, timeout):
            return (200, json.dumps({"choices": [{"message": {
                "content": json.dumps(_dados("hora"))}}]}))
        import os
        antes = os.environ.get("GROQ_API_KEY")
        os.environ["GROQ_API_KEY"] = "gsk-teste-nao-vaza"
        try:
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="groq")
            r = zi.chamar_provedor("groq", msgs,
                                   transporte=transporte_ok,
                                   autorizacao=auth)
            self.assertTrue(r["ok"])
            self.assertLessEqual(visto.get("timeout", 0) or 10, 10)
            self.assertNotIn("gsk-teste-nao-vaza", json.dumps(r))
            auth_t, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="groq")
            timeout_r = zi.chamar_provedor(
                "groq", msgs, transporte=transporte_timeout,
                autorizacao=auth_t)
            self.assertFalse(timeout_r["ok"])
            self.assertIn("TimeoutError", timeout_r["erro"])
            self.assertNotIn("gsk-teste-nao-vaza", json.dumps(timeout_r))
        finally:
            if antes is None:
                os.environ.pop("GROQ_API_KEY", None)
            else:
                os.environ["GROQ_API_KEY"] = antes

    def test_todas_llms_falham_busca_com_fonte_e_factual(self):
        mem = _Mem()
        buscadas = []

        def busca(q):
            buscadas.append(q)
            return ACHADO

        falha = lambda _m: {"ok": False, "dados": None, "erro": "http 503"}
        r = zi.interpretar("quanto custa alianca de ouro em Ipatinga?",
                           memoria=mem, buscar=busca,
                           provedores=[("nvidia", falha), ("groq", falha)], permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "busca")
        self.assertIn("Fonte:", r["resposta"])
        self.assertIn("exemplo.com.br", r["resposta"])
        self.assertEqual(len(buscadas), 1)

    def test_todas_llms_falham_fora_do_factual_e_honesto(self):
        falha = lambda _m: {"ok": False, "dados": None, "erro": "http 503"}
        r = zi.interpretar("e aquilo de agora", buscar=lambda q: ACHADO,
                           provedores=[("nvidia", falha), ("groq", falha)], permitir_callback_teste=True)
        self.assertFalse(r["ok"])
        self.assertEqual(zi.sem_llm(),
                         "Nao consegui pensar nisso agora, tenta de novo em "
                         "instantes.")


class TestLatenciaRotaRapida(unittest.TestCase):
    def setUp(self):
        # v96: rota minima de classificacao com opt-in explicito.
        self._antes_optin = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"

    def tearDown(self):
        if self._antes_optin is None:
            os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
        else:
            os.environ[zi.LLM_CLASSIFICAR_ENV] = self._antes_optin

    def test_latencia_media_do_caminho_comum_com_dubles(self):
        lex = zi.carregar_lexico()
        frases = ("que horas sao", "o que voce guardou sobre mim ate agora?",
                  "me lembra de ligar amanha", "como ta o tempo",
                  "vai chover amanha em ipatinga")

        def llm(_m):
            raise AssertionError("rota rapida nao podia chamar LLM")

        # aquecimento
        for f in frases:
            r = zi.interpretar(f, lexico=lex, llm=llm, permitir_callback_teste=True)
            self.assertEqual(r["fonte"], "roteador_rapido")
        n = 400
        t0 = time.perf_counter()
        for i in range(n):
            zi.interpretar(frases[i % len(frases)], lexico=lex, llm=llm, permitir_callback_teste=True)
        media_ms = (time.perf_counter() - t0) * 1000.0 / n
        print("\nLATENCIA_ROTA_RAPIDA_MS=%.4f" % media_ms)
        self.assertLess(media_ms, 5.0,
                        "rota rapida lenta demais: %.4f ms" % media_ms)

        # Drubles tambem provam que a LLM so e chamada quando o rota falha
        # v98: a rota de classificacao so usa o helper nativo; o dublê fica
        # na borda de rede (_http_post_json).
        chamadas = []
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(1)
            time.sleep(0.01)
            return (200, payload)

        antes_nv = os.environ.get("NVIDIA_API_KEY")
        os.environ["NVIDIA_API_KEY"] = "nk"
        try:
            with mock.patch.object(zi, "_http_post_json", transporte):
                t0 = time.perf_counter()
                for i in range(20):
                    zi.interpretar("e aquilo de agora", lexico=lex)
                media_llm_ms = (time.perf_counter() - t0) * 1000.0 / 20
        finally:
            if antes_nv is None:
                os.environ.pop("NVIDIA_API_KEY", None)
            else:
                os.environ["NVIDIA_API_KEY"] = antes_nv
        print("LATENCIA_CAMINHO_LLM_DUBLÊ_MS=%.2f" % media_llm_ms)
        self.assertEqual(len(chamadas), 20)
        self.assertGreater(media_llm_ms, media_ms)


class TestServidorRoteador(unittest.TestCase):
    def test_servidor_marca_fonte_roteador(self):
        import zeus_app_servidor as srv
        original = srv._zi_interpretar
        try:
            base = {"ok": True, "fonte": "roteador_rapido", "erros": [],
                    "dados": {"intencao": "hora", "confianca": 0.95,
                              "entidades": {}, "ambiguidades": [],
                              "texto_corrigido": "que horas sao"}}
            srv._zi_interpretar = lambda *a, **k: base
            r = srv._interpretacao_v87("que horas sao", {})
            self.assertEqual(r["intencao"], "hora")
            self.assertEqual(r["fonte_entendimento"], "v87_roteador")
        finally:
            srv._zi_interpretar = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
