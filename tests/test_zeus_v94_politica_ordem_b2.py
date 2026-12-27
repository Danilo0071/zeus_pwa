# -*- coding: utf-8 -*-
"""Provas da v94 (revisao do Toqi, issue #157):

1) ORDEM: `venice` nunca fica na ordem, nem em ZEUS_LLM_ORDEM custom com
   `venice` dentro; so e anexado por ultimo com opt-in=1 E VENICE_API_KEY;
2) B2: trava local de processo (nao e CAS distribuido). Com adaptador que
   tem ler_com_versao/salvar_se_versao ha CAS real com retry; conflito de
   versao e detectado e nenhum escritor perde atualizacao;
3) POLITICA: gate deterministico unico no limite de execucao, antes de
   B2, rota, LLM (inclusive Venice), busca e resposta. Acao sem politica
   nao passa por nenhum caminho.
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
    """Adaptador simples: so ler/salvar (sem CAS real)."""

    def __init__(self):
        self.dados = {}
        self.salvos = []

    def salvar(self, chave, obj):
        self.salvos.append(chave)
        self.dados[chave] = copy.deepcopy(obj)
        return True

    def ler(self, chave, usar_cache=True):
        return copy.deepcopy(self.dados.get(chave))


class _MemCAS(_Mem):
    """Adaptador com CAS real: versao monotonica + conflito explicito."""

    def __init__(self):
        super().__init__()
        self.versoes = {}
        self.conflitos = 0

    def ler_com_versao(self, chave):
        return copy.deepcopy(self.dados.get(chave)), self.versoes.get(chave, 0)

    def salvar_se_versao(self, chave, obj, versao):
        if self.versoes.get(chave, 0) != versao:
            self.conflitos += 1
            return False
        self.dados[chave] = copy.deepcopy(obj)
        self.versoes[chave] = versao + 1
        return True


def _dados(intencao="spotify", conf=0.92, alt=0.1, **kw):
    d = {"intencao": intencao, "confianca": conf, "entidades": {},
         "ambiguidades": [], "texto_corrigido": "x",
         "alternativas": [{"intencao": "conversa", "confianca": alt}]}
    d.update(kw)
    return d


def _textos(mem):
    itens = (mem.dados.get(zi.CHAVE_B2) or {}).get("exemplos") or []
    return [zi.descompactar(x)["texto"] for x in itens]


class _Env:
    CHAVES = ("VENICE_API_KEY", "VENICE_MODEL", "VENICE_MODEL_RESERVA",
              "ZEUS_LLM_ORDEM", "ZEUS_RESERVA_SEM_FILTRO",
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


class TestOrdemVeniceCustom(unittest.TestCase):
    def test_venice_dentro_da_ordem_custom_sai_e_so_anexa_por_ultimo(self):
        with _Env(ZEUS_LLM_ORDEM="venice,groq,nvidia",
                  ZEUS_RESERVA_SEM_FILTRO="1",
                  VENICE_API_KEY="vk", GROQ_API_KEY="gk"):
            self.assertEqual(zi.ordem_provedores(),
                             ["groq", "nvidia", "venice"])
            self.assertEqual(zi.provedores_disponiveis(),
                             ["groq", "venice"])
        # sem chave: venice nem aparece, mesmo com opt-in=1
        with _Env(ZEUS_LLM_ORDEM="venice,groq,nvidia",
                  ZEUS_RESERVA_SEM_FILTRO="1", GROQ_API_KEY="gk"):
            self.assertEqual(zi.ordem_provedores(), ["groq", "nvidia"])
            self.assertEqual(zi.provedores_disponiveis(), ["groq"])
        # com chave e sem opt-in: continua fora
        with _Env(ZEUS_LLM_ORDEM="venice,groq,nvidia",
                  VENICE_API_KEY="vk", GROQ_API_KEY="gk"):
            self.assertEqual(zi.ordem_provedores(), ["groq", "nvidia"])
        # ordem custom so com venice: cai na ordem padrao sem venice
        # quando falta chave/opt-in, e fica ["venice"] quando tem os dois
        with _Env(ZEUS_LLM_ORDEM="venice"):
            self.assertNotIn("venice", zi.ordem_provedores())
        with _Env(ZEUS_LLM_ORDEM="venice",
                  ZEUS_RESERVA_SEM_FILTRO="1", VENICE_API_KEY="vk"):
            self.assertEqual(zi.ordem_provedores(), ["venice"])
            r = zi.chamar_provedor(
                "venice", [{"role": "user", "content": "oi"}])
            self.assertFalse(r["ok"])
            # nao chegou a rede: dublê ausente, falha controlada


class TestB2ConflitoCAS(unittest.TestCase):
    def test_conflito_de_versao_detectado_e_retry_sem_lost_update(self):
        mem = _MemCAS()
        mem.dados[zi.CHAVE_B2] = {"exemplos": []}
        mem.versoes[zi.CHAVE_B2] = 1
        # Escritor A le a versao 1.
        dados_a, versao_a = zi._ler_b2(mem)
        self.assertEqual(versao_a, 1)
        # Escritor B le a versao 1 e grava primeiro -> versao 2.
        dados_b, versao_b = zi._ler_b2(mem)
        itens_b = [zi.compactar(zi.exemplo_legivel(
            "toca musica b", _dados("spotify", 0.92)))]
        self.assertTrue(zi._salvar_exemplos(mem, itens_b, uso={},
                                            versao=versao_b))
        self.assertEqual(mem.versoes[zi.CHAVE_B2], 2)
        # Escritor A tenta gravar com a versao velha: conflito detectado.
        itens_a = [zi.compactar(zi.exemplo_legivel(
            "toca musica a", _dados("spotify", 0.92)))]
        self.assertFalse(zi._salvar_exemplos(mem, itens_a, uso={},
                                             versao=versao_a))
        self.assertEqual(mem.conflitos, 1)
        self.assertEqual(_textos(mem), ["toca musica b"],
                         "conflito nao pode sobrescrever B")
        # Retry: A relê versao 2, mescla e grava versao 3. Ninguem perde.
        dados_a, versao_a = zi._ler_b2(mem)
        atuais = list((dados_a.get("exemplos") or [])) + itens_a
        self.assertTrue(zi._salvar_exemplos(mem, atuais, uso={},
                                            versao=versao_a))
        self.assertEqual(sorted(_textos(mem)),
                         ["toca musica a", "toca musica b"])

    def test_aprender_com_cas_sobrevive_a_escritor_concorrente(self):
        mem = _MemCAS()

        class _Corrida(_MemCAS):
            """Na 1a tentativa simula outro processo gravando antes."""

            def __init__(self):
                super().__init__()
                self.primeira = True

            def salvar_se_versao(self, chave, obj, versao):
                if self.primeira:
                    self.primeira = False
                    # Outro escritor grava "toca musica b" na versao atual.
                    outros = list((self.dados.get(chave) or {}).get(
                        "exemplos") or [])
                    outros.append(zi.compactar(zi.exemplo_legivel(
                        "toca musica b", _dados("spotify", 0.92))))
                    self.dados[chave] = {"exemplos": outros}
                    self.versoes[chave] = self.versoes.get(chave, 0) + 1
                    # Agora a versao esperada ficou velha -> conflito.
                return super().salvar_se_versao(chave, obj, versao)

        mem = _Corrida()
        ok = zi.aprender(mem, "toca musica a", _dados("spotify", 0.92))
        self.assertTrue(ok)
        self.assertGreaterEqual(mem.conflitos, 1)
        self.assertEqual(sorted(_textos(mem)),
                         ["toca musica a", "toca musica b"],
                         "retry do CAS nao pode apagar licao do outro")

    def test_trava_local_de_processo_nao_e_chamada_de_cas(self):
        # Nome honesto: existe _TRAVA_B2_LOCAL, nao um "_TRAVA_B2" que
        # sugira CAS distribuido.
        self.assertTrue(hasattr(zi, "_TRAVA_B2_LOCAL"))
        self.assertIsInstance(zi._TRAVA_B2_LOCAL, type(threading.RLock()))
        self.assertFalse(hasattr(zi, "_TRAVA_B2"))
        src = Path(zi.__file__).read_text(encoding="utf-8")
        self.assertNotIn("CAS otimista", src)
        self.assertIn("NAO e CAS distribuido", src)

    def test_dois_threads_sem_cas_nao_perdem_licao(self):
        mem = _Mem()
        largada = threading.Barrier(2)
        erros = []

        def escritor(nome):
            try:
                largada.wait()
                for i in range(4):
                    if not zi.aprender(
                            mem, "toca musica %s%d" % (nome, i),
                            _dados("spotify", 0.92)):
                        erros.append("nao aprendeu %s%d" % (nome, i))
            except Exception as e:  # pragma: no cover
                erros.append(e)

        t1 = threading.Thread(target=escritor, args=("a",))
        t2 = threading.Thread(target=escritor, args=("b",))
        t1.start()
        t2.start()
        t1.join(10)
        t2.join(10)
        self.assertEqual(erros, [])
        textos = _textos(mem)
        for nome in "ab":
            for i in range(4):
                self.assertIn("toca musica %s%d" % (nome, i), textos)


class TestPoliticaGate(unittest.TestCase):
    def test_gate_deterministico_e_acao_sem_politica_bloqueada(self):
        self.assertEqual(zi.politica_acao("voar", texto="oi"),
                         (False, "acao sem politica: voar"))
        self.assertFalse(zi.politica_acao("llm", texto="")[0])
        self.assertEqual(zi.politica_acao("llm", texto="oi"), (True, "ok"))
        self.assertEqual(zi.politica_acao("llm", texto="oi"),
                         zi.politica_acao("llm", texto="oi"))
        self.assertFalse(zi.politica_acao(
            "responder", dados={"intencao": "apagar_tudo"})[0])
        # b2_gravar nao aceita intencao de leitura nem sensivel
        self.assertFalse(zi.politica_acao(
            "b2_gravar", dados=_dados("hora"))[0])
        self.assertFalse(zi.politica_acao(
            "b2_gravar", dados=_dados("pausar_trade"))[0])
        self.assertTrue(zi.politica_acao(
            "b2_gravar", dados=_dados("spotify"))[0])

    def test_acao_sem_politica_nao_passa_por_nenhum_caminho(self):
        # 1) B2: licao valida existe, mas o gate nega -> nao reusa
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        # 2) LLM: dublê devolve resposta valida (inclusive Venice)
        chamadas = {"llm": 0, "busca": 0}
        dados_llm = _dados("hora")

        def llm(mensagens):
            chamadas["llm"] += 1
            return {"ok": True, "dados": dict(dados_llm)}

        def buscar(consulta):
            chamadas["busca"] += 1
            return "achado factual com mais de vinte caracteres", "fonte"

        def negar(*args, **kwargs):
            return False, "sem politica"

        with mock.patch.object(zi, "politica_acao", negar):
            # caminho LLM + busca (texto factual: "cotacao do dolar hoje")
            r = zi.interpretar("cotacao do dolar hoje", memoria=mem,
                               llm=llm, provedores=[], buscar=buscar)
            self.assertFalse(r["ok"], r)
            self.assertEqual(chamadas, {"llm": 0, "busca": 0})
            # caminho B2
            r_b2 = zi.interpretar("toca musica a", memoria=mem,
                                  llm=llm, provedores=[],
                                  buscar=buscar)
            self.assertFalse(r_b2["ok"])
            self.assertEqual(chamadas, {"llm": 0, "busca": 0})
            # nenhuma gravacao nova no B2
            self.assertEqual(_textos(mem), ["toca musica a"])
            # decidir_validado tambem nao manda executar
            pol = zi.decidir_validado(dados_llm)
            self.assertNotEqual(pol["acao"], "executar")
            self.assertIn("sem politica", pol["motivo"])

    def test_intencao_fora_da_tabela_bloqueia_mesmo_com_schema_valido(self):
        # validar_resposta aceita "hora"; a politica remove "hora" da
        # tabela -> o portao bloqueia (politica e independente do schema).
        tabela = dict(zi.POLITICA_ACOES)
        tabela["responder"] = tuple(
            x for x in tabela["responder"] if x != "hora")
        chamadas = []

        def llm(mensagens):
            chamadas.append(1)
            return {"ok": True, "dados": _dados("hora")}

        with _Env():
            with mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("que horas sao", llm=llm,
                                   provedores=[], usar_roteador=False)
            self.assertFalse(r["ok"], r)
            self.assertEqual(len(chamadas), 1,
                             "LLM rodou, mas a resposta nao passou")
            self.assertTrue(any("sem politica" in e for e in r["erros"]))

    def test_chamar_provedor_tambem_respeita_o_gate(self):
        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1"):
            with mock.patch.object(zi, "politica_acao",
                                   lambda *a, **k: (False, "sem politica")):
                r = zi.chamar_provedor(
                    "venice", [{"role": "user", "content": "oi"}])
            self.assertFalse(r["ok"])
            self.assertIn("sem politica", r["erro"])

    def test_interpretar_continua_ok_com_politica_padrao(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        r = zi.interpretar("toca musica a", memoria=mem,
                           provedores=[], usar_roteador=False)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "b2")
        self.assertTrue(r["validado"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
