# -*- coding: utf-8 -*-
"""Provas da v91 (revisao do Toqi, issue #157):

1) reserva sem filtro NUNCA liga sozinha: fora da ordem padrao, opt-in
   explicito (ZEUS_RESERVA_SEM_FILTRO=1) E chave no ambiente;
2) policy/guardrail pos-provedor igual para TODOS os modelos, inclusive
   a reserva: resposta sem validar_resposta nao passa;
3) leitura nao vira gravacao persistente: uso e agrupado em memoria e o
   flush le o container fresco, entao licao nova nao e apagada.
Tudo offline, com dublês.
"""
import copy
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "agentes"))

import zeus_interpretacao_llm as zi  # noqa: E402


class _Mem:
    def __init__(self, atraso=0.0):
        self.dados = {}
        self.salvos = []
        self.atraso = atraso

    def salvar(self, chave, obj):
        if self.atraso:
            time.sleep(self.atraso)
        self.salvos.append(chave)
        self.dados[chave] = copy.deepcopy(obj)
        return True

    def ler(self, chave, usar_cache=True):
        if self.atraso:
            time.sleep(self.atraso)
        return copy.deepcopy(self.dados.get(chave))


def _dados(intencao="spotify", conf=0.92, alt=0.1, **kw):
    d = {"intencao": intencao, "confianca": conf, "entidades": {},
         "ambiguidades": [], "texto_corrigido": "x",
         "alternativas": [{"intencao": "conversa", "confianca": alt}]}
    d.update(kw)
    return d


def _itens(mem):
    return (mem.dados.get(zi.CHAVE_B2) or {}).get("exemplos") or []


def _textos(mem):
    return [zi.descompactar(x)["texto"] for x in _itens(mem)]


class _Env:
    CHAVES = ("VENICE_API_KEY", "VENICE_MODEL", "VENICE_MODEL_RESERVA",
              "ZEUS_LLM_ORDEM", "ZEUS_RESERVA_SEM_FILTRO",
              "ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO",
              "ZEUS_LLM_MAX_TOKENS", "NVIDIA_API_KEY",
              "NVIDIA_NIM_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY",
              "GEMINI_API_KEY", "ANTHROPIC_API_KEY")

    def __init__(self, **valores):
        self.valores = valores
        self.antes = {}

    def __enter__(self):
        for k in self.CHAVES:
            self.antes[k] = os.environ.get(k)
            os.environ.pop(k, None)
        for k, v in self.valores.items():
            os.environ[k] = v
        return self

    def __exit__(self, *exc):
        for k, v in self.antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class TestReservaOptIn(unittest.TestCase):
    def test_default_0_com_chave_nao_chama_e_opt_in_1_chama(self):
        # v93: default 0. Chave presente SEM opt-in nao entra e nao chama.
        with _Env(VENICE_API_KEY="vk-presente"):
            self.assertFalse(zi.reserva_sem_filtro_ligada())
            self.assertNotIn("venice", zi.ordem_provedores())
            self.assertNotIn("venice", zi.provedores_disponiveis())
            chamadas = []

            def transporte(url, headers, corpo, timeout, **_k):
                chamadas.append(url)
                return (200, json.dumps({"choices": [{"message": {
                    "content": json.dumps(_dados("hora"))}}]}))
            with mock.patch.object(zi, "_http_post_json", transporte):
                r = zi.interpretar("e aquilo de agora")
            self.assertFalse(r["ok"])
            self.assertEqual(chamadas, [])
            self.assertEqual(zi.cadeia(), [])
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            r2 = zi.chamar_provedor("venice", msgs, autorizacao=auth)
            self.assertFalse(r2["ok"])
            self.assertIn("desligada", r2["erro"])
        # opt-in explicito 1 + chave -> reserva entra por ultimo e e chamada
        with _Env(VENICE_API_KEY="vk-presente", ZEUS_RESERVA_SEM_FILTRO="1",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            self.assertTrue(zi.reserva_sem_filtro_ligada())
            self.assertEqual(zi.ordem_provedores()[-1], "venice")
            self.assertIn("venice", zi.provedores_disponiveis())
            chamadas = []

            def transporte(url, headers, corpo, timeout, **_k):
                chamadas.append(url)
                return (200, json.dumps({"choices": [{"message": {
                    "content": json.dumps(_dados("hora"))}}]}))
            with mock.patch.object(zi, "_http_post_json", transporte):
                # v97: com intencao classificada (factual/busca) a cadeia
                # segue para os provedores ativos; venice e a ultima.
                r = zi.interpretar("quando comeca a copa",
                                   usar_roteador=False)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["fonte"], "venice")
            self.assertEqual(len(chamadas), 1)
        # v94: opt-in 1 sem chave: venice nem entra na ordem, nao e
        # disponivel e nao chama (anexado so com opt-in E chave)
        with _Env(ZEUS_RESERVA_SEM_FILTRO="1"):
            self.assertNotIn("venice", zi.ordem_provedores())
            self.assertNotIn("venice", zi.provedores_disponiveis())
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            r2 = zi.chamar_provedor("venice", msgs,
                                    autorizacao=auth)
            self.assertFalse(r2["ok"])
            self.assertIn("VENICE_API_KEY ausente", r2["erro"])

    def test_opt_in_aceita_so_1(self):
        for valor in ("0", "nao", "false", "off", "", "sim", "2"):
            with self.subTest(valor=valor), \
                    _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO=valor):
                self.assertFalse(zi.reserva_sem_filtro_ligada())
                self.assertNotIn("venice", zi.ordem_provedores())
                self.assertNotIn("venice", zi.provedores_disponiveis())

    def test_limite_de_tokens_respeitado_e_limitado(self):
        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1"):
            vistos = []

            def transporte(url, headers, corpo, timeout):
                vistos.append(corpo.get("max_tokens"))
                return (200, json.dumps({"choices": [{"message": {
                    "content": json.dumps(_dados("hora"))}}]}))
            self.assertEqual(zi.max_tokens_llm(), 400)
            msgs = [{"role": "user", "content": "oi"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            zi.chamar_provedor("venice", msgs, transporte=transporte,
                               autorizacao=auth)
            self.assertEqual(vistos[-1], 400)
            os.environ[zi.MAX_TOKENS_ENV] = "200"
            self.assertEqual(zi.max_tokens_llm(), 200)
            auth2, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            zi.chamar_provedor("venice", msgs, transporte=transporte,
                               autorizacao=auth2)
            self.assertEqual(vistos[-1], 200)
            os.environ[zi.MAX_TOKENS_ENV] = "99999"
            self.assertEqual(zi.max_tokens_llm(), zi.MAX_TOKENS_TETO)
            auth3, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            zi.chamar_provedor("venice", msgs, transporte=transporte,
                               autorizacao=auth3)
            self.assertEqual(vistos[-1], 512)
            os.environ[zi.MAX_TOKENS_ENV] = "abc"
            self.assertEqual(zi.max_tokens_llm(), 400)


class TestGuardrailTodosModelos(unittest.TestCase):
    def _ruim(self):
        # alternativa mais forte que a resposta: viola validar_resposta
        return _dados("hora", 0.60, 0.95)

    def test_reserva_direta_sem_validacao_nao_passa(self):
        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1"):
            def transporte(url, headers, corpo, timeout):
                return (200, json.dumps({"choices": [{"message": {
                    "content": json.dumps(self._ruim())}}]}))
            msgs = [{"role": "user", "content": "que horas"}]
            auth, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="venice")
            r = zi.chamar_provedor(
                "venice", msgs, transporte=transporte,
                autorizacao=auth)
            self.assertFalse(r["ok"])
            self.assertIsNone(r["dados"])
            self.assertIn("saida invalida", r["erro"])

    def test_reserva_na_cadeia_sem_validacao_nao_passa(self):
        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.interpretar(
                "quando comeca a copa",
                provedores=[("venice", lambda _m: {
                    "ok": True, "dados": self._ruim(), "erro": ""})], permitir_callback_teste=True)
            self.assertFalse(r["ok"])
            self.assertIsNone(r["dados"])
            self.assertEqual(r["proveniencia"], "nenhuma")
        # mesmo com formato valido, se o guardrail reprovar, nao passa
        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"), \
                mock.patch.object(zi, "validar_resposta",
                                  return_value=(False, ["guardrail"])):
            r = zi.interpretar(
                "quando comeca a copa",
                provedores=[("venice", lambda _m: {
                    "ok": True, "dados": _dados("hora"), "erro": ""})], permitir_callback_teste=True)
            self.assertFalse(r["ok"])
            self.assertEqual(r["proveniencia"], "nenhuma")

    def test_entidade_fora_do_lexico_da_reserva_nao_passa(self):
        ruim = _dados("clima", 0.9, 0.1, entidades={"lugar": "marte"})
        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.interpretar(
                "quando comeca a copa",
                provedores=[("venice", lambda _m: {
                    "ok": True, "dados": ruim, "erro": ""})], permitir_callback_teste=True)
        self.assertFalse(r["ok"])
        self.assertFalse(r.get("validado"))

    def test_resposta_boa_da_reserva_passou_pelo_guardrail(self):
        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.interpretar(
                "quando comeca a copa",
                provedores=[("venice", lambda _m: {
                    "ok": True, "dados": _dados("hora"), "erro": ""})], permitir_callback_teste=True)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["fonte"], "venice")
            self.assertTrue(r.get("validado"))


class TestUsoSemApagarLicao(unittest.TestCase):
    def test_leitura_nao_grava_e_flush_agrupado_preserva_exemplos(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        mem.salvos[:] = []
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            for _ in range(5):
                self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
            self.assertEqual(mem.salvos, [],
                             "leitura nao pode gravar a cada uso")
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 3):
            for _ in range(3):
                self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        self.assertGreaterEqual(len(mem.salvos), 1)
        self.assertEqual(_textos(mem), ["toca musica a"])
        chave = zi._chave_exemplo("toca musica a")
        uso = (mem.dados[zi.CHAVE_B2].get("uso") or {}).get(chave) or {}
        self.assertGreaterEqual(int(uso.get("n") or 0), 3)

    def test_flush_le_container_fresco_e_nao_apaga_licao_nova(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        # Outro escritor gravou uma licao nova depois do nosso read.
        mem.dados[zi.CHAVE_B2]["exemplos"].append(
            zi.compactar(dict(zi.exemplo_legivel(
                "toca musica b", _dados("spotify", 0.92)),
                chave=zi._chave_exemplo("toca musica b"))))
        self.assertTrue(zi._flush_uso(mem))
        textos = _textos(mem)
        self.assertIn("toca musica a", textos)
        self.assertIn("toca musica b", textos,
                      "flush de uso nao pode apagar licao nova")

    def test_concorrencia_uso_e_licao_nova_licao_sobrevive(self):
        mem = _Mem(atraso=0.002)
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        largada = threading.Barrier(2)
        erros = []

        def leitor():
            try:
                largada.wait()
                for _ in range(15):
                    zi.reusar(mem, "toca musica a")
            except Exception as e:  # pragma: no cover
                erros.append(e)

        def escritor():
            try:
                largada.wait()
                for letra in "bcde":
                    ok = zi.aprender(mem, "toca musica %s" % letra,
                                     _dados("spotify", 0.92))
                    if not ok:
                        erros.append(AssertionError("nao aprendeu " + letra))
            except Exception as e:  # pragma: no cover
                erros.append(e)

        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 1):
            t1 = threading.Thread(target=leitor)
            t2 = threading.Thread(target=escritor)
            t1.start()
            t2.start()
            t1.join(10)
            t2.join(10)
        self.assertEqual(erros, [])
        textos = _textos(mem)
        for letra in "abcde":
            self.assertIn("toca musica %s" % letra, textos,
                          "licao %s foi apagada por corrida" % letra)


if __name__ == "__main__":
    unittest.main(verbosity=2)
