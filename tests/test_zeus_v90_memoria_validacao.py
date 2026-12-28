# -*- coding: utf-8 -*-
"""Provas da v90: memoria economica (teto/despejo/melhor licao), validacao
obrigatoria de toda resposta e reserva sem filtro (Venice) por ultimo.
Tudo offline, com dublês e transporte injetado.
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

import zeus_interpretacao_llm as zi  # noqa: E402
import zeus_app_servidor as srv  # noqa: E402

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


def _dados(intencao="spotify", conf=0.9, alt=0.1, **kw):
    d = {"intencao": intencao, "confianca": conf, "entidades": {},
         "ambiguidades": [], "texto_corrigido": "x",
         "alternativas": [{"intencao": "conversa", "confianca": alt}]}
    d.update(kw)
    return d


def _itens(mem):
    return (mem.dados.get(zi.CHAVE_B2) or {}).get("exemplos") or []


class TestMemoriaEconomica(unittest.TestCase):
    def test_teto_bytes_por_licao_e_chaves_neuralese(self):
        mem = _Mem()
        dados = _dados("lembrete", 0.95, 0.05,
                       entidades={"consulta": "x" * 700,
                                  "lugar": "Ipatinga"})
        self.assertTrue(zi.aprender(mem, "me lembra " + "y" * 400, dados))
        itens = _itens(mem)
        self.assertEqual(len(itens), 1)
        item = itens[0]
        self.assertLessEqual(zi.bytes_registro(item), zi.MAX_BYTES_LICAO)
        self.assertEqual(set(item) - {"o"},
                         {"f", "i", "e", "c", "p", "s", "vd", "v"})

    def test_bytes_antes_depois_e_licoes_no_teto(self):
        dados = {"intencao": "pesquisa_local", "confianca": 0.92,
                 "entidades": {"lugar": "Ipatinga", "produto": "alianca",
                               "consulta": "cotacao joalheria ipatinga " * 8},
                 "ambiguidades": [], "texto_corrigido": "x"}
        frase = ("faz uma varredura pra mim de preco em ipatinga de joalheria "
                 "onde divide mais vezes com juros pra comprar uma alianca de "
                 "ouro")
        leg = zi.exemplo_legivel(frase, dados, agora=1797857000)
        leg["chave"] = zi._chave_exemplo(frase)
        comp = zi.compactar(leg)
        antes, depois = zi.bytes_legivel(leg), zi.bytes_registro(comp)
        print("\nMEMORIA_BYTES_ANTES=%d DEPOIS=%d LICOES_NO_TETO=%d"
              % (antes, depois, zi.LICOES_NO_TETO))
        self.assertLess(depois, antes)
        self.assertLessEqual(depois, zi.MAX_BYTES_LICAO)
        self.assertEqual(zi.LICOES_NO_TETO,
                         zi.MAX_BYTES_ESCOPO // zi.MAX_BYTES_LICAO)
        self.assertEqual(zi.LICOES_NO_TETO, 48)

    def test_teto_licoes_por_escopo_despeja_antiga_menos_usada(self):
        mem = _Mem()
        with mock.patch.object(zi, "MAX_LICOES_ESCOPO", 3), \
                mock.patch.object(zi, "MAX_BYTES_ESCOPO", 100000):
            for i, letra in enumerate("abc"):
                self.assertTrue(zi.aprender(
                    mem, "toca musica %s" % letra,
                    _dados("spotify", 0.90), agora=1000 * (i + 1)))
            # usa "a" para ela NAO ser a menos usada
            self.assertIsNotNone(zi.reusar(mem, "toca musica a",
                                           agora=3500))
            self.assertTrue(zi.aprender(
                mem, "toca musica d", _dados("spotify", 0.90),
                agora=4000))
            textos = [zi.descompactar(x)["texto"] for x in _itens(mem)]
            self.assertEqual(len(textos), 3)
            self.assertIn("toca musica a", textos)
            self.assertIn("toca musica d", textos)
            self.assertNotIn("toca musica b", textos,
                             "devia despejar a mais antiga/menos usada")

    def test_teto_bytes_por_escopo_despeja_quando_estoura(self):
        mem = _Mem()
        with mock.patch.object(zi, "MAX_LICOES_ESCOPO", 64), \
                mock.patch.object(zi, "MAX_BYTES_ESCOPO", 300):
            for i in range(6):
                zi.aprender(mem, "toca musica numero %d" % i,
                            _dados("spotify", 0.90), agora=1000 + i)
            total = sum(zi.bytes_registro(x) for x in _itens(mem))
            self.assertLessEqual(total, 300)
            self.assertLess(len(_itens(mem)), 6)

    def test_guarda_so_a_melhor_e_descarta_a_pior(self):
        mem = _Mem()
        frase = "toca algo bom"
        self.assertTrue(zi.aprender(mem, frase, _dados("spotify", 0.95, 0.10),
                                    agora=10))
        chave_antiga = zi._chave_exemplo(frase)[:12]
        # versao pior: descartada, a boa fica
        self.assertFalse(zi.aprender(mem, frase,
                                     _dados("spotify", 0.88, 0.10), agora=20))
        itens = _itens(mem)
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["c"], 0.95)
        # versao melhor: substitui e aponta o id de origem
        self.assertTrue(zi.aprender(mem, frase,
                                    _dados("spotify", 0.97, 0.10), agora=30))
        itens = _itens(mem)
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["c"], 0.97)
        self.assertEqual(itens[0]["o"], chave_antiga)

    def test_leitura_negacao_conflito_e_baixa_margem_nao_gravam(self):
        mem = _Mem()
        self.assertFalse(zi.aprender(mem, "que horas sao",
                                     _dados("hora", 0.95, 0.1)))
        self.assertFalse(zi.aprender(mem, "nao toca nada",
                                     _dados("spotify", 0.95, 0.1)))
        self.assertFalse(zi.aprender(mem, "toca algo",
                                     _dados("spotify", 0.95, 0.85)))
        self.assertFalse(zi.aprender(mem, "toca algo",
                                     _dados("spotify", 0.80, 0.1)))
        conflito = _dados("spotify", 0.95, 0.1,
                          ambiguidades=["a", "b"])
        self.assertFalse(zi.aprender(mem, "toca algo", conflito))
        self.assertEqual(_itens(mem), [])

    def test_cache_factual_lido_antes_da_llm(self):
        mem = _Mem()
        consulta = "quanto custa alianca de ouro em Ipatinga?"
        self.assertTrue(zi.cache_busca_salvar(
            mem, consulta, ACHADO, "exemplo.com.br", agora=time.time()))
        chamadas = []

        def llm(_m):
            chamadas.append(1)
            raise AssertionError("LLM chamada com cache valido")

        r = zi.interpretar(consulta, memoria=mem, llm=llm, permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "busca_cache")
        self.assertEqual(r["proveniencia"], "busca")
        self.assertTrue(r.get("cache"))
        self.assertEqual(chamadas, [])
        self.assertIn("exemplo.com.br", r["resposta"])
        self.assertEqual(r["dados"]["entidades"]["url"],
                         "exemplo.com.br")


class TestValidacaoObrigatoria(unittest.TestCase):
    def setUp(self):
        # v96: estes testes usam a rota minima de classificacao (opt-in).
        self._antes_optin = os.environ.get(zi.LLM_CLASSIFICAR_ENV)
        os.environ[zi.LLM_CLASSIFICAR_ENV] = "1"

    def tearDown(self):
        if self._antes_optin is None:
            os.environ.pop(zi.LLM_CLASSIFICAR_ENV, None)
        else:
            os.environ[zi.LLM_CLASSIFICAR_ENV] = self._antes_optin

    def test_resposta_sem_validacao_nao_passa(self):
        with mock.patch.object(zi, "validar_resposta",
                               return_value=(False, ["forcado"])):
            r = zi.interpretar(
                "quando comeca a copa", llm=lambda _m: {
                    "ok": True, "dados": _dados("hora"), "erro": ""}, permitir_callback_teste=True)
            self.assertFalse(r["ok"])
            self.assertEqual(r["proveniencia"], "nenhuma")
            r2 = zi.interpretar(
                "quanto custa alianca de ouro em Ipatinga?",
                provedores=[("nvidia", lambda _m: {
                    "ok": False, "dados": None, "erro": "http 503"})],
                buscar=lambda _q: ACHADO, permitir_callback_teste=True)
            self.assertFalse(r2["ok"])
            self.assertEqual(r2["proveniencia"], "nenhuma")

    def test_entidade_fora_do_lexico_rejeitada(self):
        ruim = _dados("clima", 0.9, 0.1,
                      entidades={"lugar": "marte"})
        r = zi.interpretar(
            "quando comeca a copa",
            provedores=[("nvidia", lambda _m: {
                "ok": True, "dados": ruim, "erro": ""})], permitir_callback_teste=True)
        self.assertFalse(r["ok"])
        self.assertFalse(r.get("validado"))

    def test_schema_invalido_nao_passa_e_vai_para_a_reserva(self):
        ruim = {"intencao": "hora", "confianca": 0.9}
        bom = _dados("hora", 0.9, 0.1)
        r = zi.interpretar(
            "quando comeca a copa",
            provedores=[
                ("nvidia", lambda _m: {"ok": True, "dados": ruim,
                                       "erro": ""}),
                ("groq", lambda _m: {"ok": True, "dados": bom, "erro": ""}),
            ], permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "groq")
        self.assertEqual(r["proveniencia"], "llm")

    def test_discordancia_rota_e_llm_nao_executa_e_pergunta(self):
        diag = {"rotou": False, "motivo": "ambiguo", "top": "clima",
                "score": 0.80, "segunda": "trade", "score2": 0.75,
                "margem": 0.05}
        with mock.patch.object(zi, "_rotar_detalhado",
                               return_value={"dados": None, "diag": diag}):
            r = zi.interpretar(
                "e aquilo de agora",
                llm=lambda _m: {"ok": True, "dados": _dados("spotify", 0.92),
                                "erro": ""}, permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "validacao")
        self.assertEqual(r["proveniencia"], "validacao_discordancia")
        self.assertEqual(r["dados"]["intencao"], "clarificacao")
        self.assertLess(r["dados"]["confianca"], 0.5)
        pol = zi.decidir_validado(r["dados"])
        self.assertEqual(pol["acao"], "perguntar")
        self.assertNotEqual(pol["acao"], "executar")

    def test_confianca_e_margem_validadas_na_decisao(self):
        mesma = zi.decidir_validado(_dados("hora", 0.9, 0.8))
        self.assertEqual(mesma["acao"], "confirmar")
        self.assertEqual(mesma["motivo"], "margem baixa")
        self.assertIn("Voce quis", mesma["frase"])
        sem_alt = _dados("hora", 0.9)
        sem_alt.pop("alternativas")
        self.assertEqual(zi.decidir_validado(sem_alt)["acao"], "executar")
        ruim = {"intencao": "hora", "confianca": 0.9}
        pol = zi.decidir_validado(ruim)
        self.assertEqual(pol["acao"], "perguntar")
        self.assertEqual(pol["motivo"], "resposta invalida")
        sensivel = zi.decidir_validado(_dados("pausar_trade", 0.99, 0.1))
        self.assertEqual(sensivel["acao"], "confirmar")

    def test_proveniencia_sempre_marcada(self):
        lex = zi.carregar_lexico()
        # rota
        r = zi.interpretar("que horas sao", llm=lambda _m: 1 / 0, permitir_callback_teste=True)
        self.assertEqual(r["fonte"], "roteador_rapido")
        self.assertEqual(r["proveniencia"], "rota")
        self.assertTrue(r.get("validado"))
        # llm
        r2 = zi.interpretar(
            "quando comeca a copa",
            provedores=[("nvidia", lambda _m: {
                "ok": True, "dados": _dados("hora"), "erro": ""})], permitir_callback_teste=True)
        self.assertEqual(r2["proveniencia"], "llm")
        # memoria
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca aquela la",
                                    _dados("spotify", 0.92)))
        r3 = zi.interpretar("toca aquela la", memoria=mem,
                            lexico=lex, llm=lambda _m: 1 / 0, permitir_callback_teste=True)
        self.assertEqual(r3["fonte"], "b2")
        self.assertEqual(r3["proveniencia"], "memoria")
        # busca com URL
        r4 = zi.interpretar(
            "quanto custa alianca de ouro em Ipatinga?",
            provedores=[("nvidia", lambda _m: {
                "ok": False, "dados": None, "erro": "http 503"})],
            buscar=lambda _q: ACHADO, permitir_callback_teste=True)
        self.assertEqual(r4["fonte"], "busca")
        self.assertEqual(r4["proveniencia"], "busca")
        self.assertEqual(r4["url"], "exemplo.com.br")
        self.assertIn("exemplo.com.br", r4["resposta"])

    def test_servidor_usa_decisao_validada(self):
        original = srv._zi_interpretar
        original_d = srv._zi_decidir_validado
        try:
            base = {"ok": True, "fonte": "nvidia", "erros": [],
                    "proveniencia": "llm",
                    "dados": {"intencao": "hora", "confianca": 0.9,
                              "entidades": {}, "ambiguidades": [],
                              "texto_corrigido": "x",
                              "alternativas": [{"intencao": "conversa",
                                                "confianca": 0.8}]}}
            srv._zi_interpretar = lambda *a, **k: base
            r = srv._interpretacao_v87("e aquilo", {})
            self.assertEqual(r["intencao"], "clarificacao")
            self.assertIn("Voce quis", r["pergunta"])
        finally:
            srv._zi_interpretar = original
            srv._zi_decidir_validado = original_d


class TestReservaLivre(unittest.TestCase):
    def _env(self, **valores):
        chaves = ("VENICE_API_KEY", "VENICE_MODEL", "ZEUS_LLM_ORDEM",
                  "ZEUS_RESERVA_SEM_FILTRO",
                  "ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO", "NVIDIA_API_KEY",
                  "NVIDIA_NIM_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY",
                  "GEMINI_API_KEY", "ANTHROPIC_API_KEY")
        antes = {k: os.environ.get(k) for k in chaves}
        for k in chaves:
            os.environ.pop(k, None)
        for k, v in valores.items():
            os.environ[k] = v
        return antes

    def _restaurar(self, antes):
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_venice_fora_da_ordem_padrao_e_off_por_default(self):
        antes = self._env()
        try:
            self.assertNotIn("venice", zi.ordem_provedores())
            self.assertNotIn("venice", zi.provedores_disponiveis())
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            r = zi.chamar_provedor("venice", msgs, autorizacao=auth)
            self.assertFalse(r["ok"])
            self.assertIn("desligada", r["erro"])
        finally:
            self._restaurar(antes)

    def test_ordem_configuravel_e_desligar_reserva(self):
        # v94: venice sai da ordem custom; so e anexado por ultimo com
        # opt-in=1 E chave presente.
        antes = self._env(ZEUS_LLM_ORDEM="nvidia, venice, xpto",
                          ZEUS_RESERVA_SEM_FILTRO="1")
        try:
            self.assertEqual(zi.ordem_provedores(), ["nvidia"])
            os.environ["VENICE_API_KEY"] = "vk"
            self.assertEqual(zi.ordem_provedores(), ["nvidia", "venice"])
            os.environ["ZEUS_RESERVA_SEM_FILTRO"] = "0"
            self.assertEqual(zi.ordem_provedores(), ["nvidia"])
        finally:
            self._restaurar(antes)

    def test_venice_chamada_com_transporte_injetado_sem_vazar_chave(self):
        antes = self._env(VENICE_API_KEY="vk-teste-nao-vaza",
                          ZEUS_RESERVA_SEM_FILTRO="1")
        visto = {}

        def transporte(url, headers, corpo, timeout):
            visto.update(url=url, headers=headers, corpo=corpo,
                         timeout=timeout)
            saida = _dados("hora", 0.91, 0.1)
            return (200, json.dumps({"choices": [{"message": {
                "content": json.dumps(saida)}}]}))
        try:
            msgs = [{"role": "user", "content": "que horas"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            r = zi.chamar_provedor(
                "venice", msgs, transporte=transporte,
                autorizacao=auth)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["dados"]["intencao"], "hora")
            self.assertEqual(visto["url"],
                             "https://api.venice.ai/api/v1/chat/completions")
            self.assertEqual(visto["headers"]["Authorization"],
                             "Bearer vk-teste-nao-vaza")
            self.assertEqual(visto["corpo"]["model"], "venice-uncensored")
            self.assertLessEqual(visto["timeout"], 10)
            self.assertNotIn("vk-teste-nao-vaza", json.dumps(r))
        finally:
            self._restaurar(antes)

    def test_venice_entra_na_cadeia_so_depois_das_reservas(self):
        antes = self._env(VENICE_API_KEY="vk-teste",
                          ZEUS_RESERVA_SEM_FILTRO="1",
                          ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1")

        def transporte(url, headers, corpo, timeout):
            return (200, json.dumps({"choices": [{"message": {
                "content": json.dumps(_dados("hora", 0.91, 0.1))}}]}))
        def chamar_venice(m):
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "busca"}, m, provedor="venice")
            return zi.chamar_provedor("venice", m, transporte=transporte,
                                      autorizacao=auth)
        try:
            ordens = []
            r = zi.interpretar(
                "quando comeca a copa",
                provedores=[
                    ("nvidia", lambda _m: ordens.append("nvidia") or {
                        "ok": False, "dados": None, "erro": "http 503"}),
                    ("groq", lambda _m: ordens.append("groq") or {
                        "ok": False, "dados": None, "erro": "timeout"}),
                    ("venice", lambda m: ordens.append("venice") or
                     chamar_venice(m)),
                ], permitir_callback_teste=True)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["fonte"], "venice")
            self.assertEqual(r["proveniencia"], "llm")
            self.assertEqual(ordens, ["nvidia", "groq", "venice"])
        finally:
            self._restaurar(antes)

    def test_prompt_recusa_so_ilegal(self):
        msgs = zi.montar_prompt("qualquer coisa")
        texto = " ".join(m["content"] for m in msgs).lower()
        self.assertIn("ilegal", texto)
        self.assertIn("nao adicione recusa moral", texto)


if __name__ == "__main__":
    unittest.main(verbosity=2)
