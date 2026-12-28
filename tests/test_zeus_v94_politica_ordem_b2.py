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


class _MemFalha(_Mem):
    """Adaptador sem CAS que falha leitura ou devolve payload invalido."""

    def __init__(self):
        super().__init__()
        self.falhar_ler = False
        self.falhar_payload = False

    def ler(self, chave, usar_cache=True):
        if self.falhar_ler:
            raise RuntimeError("leitura falhou")
        if self.falhar_payload:
            return ["payload", "invalido"]
        return super().ler(chave, usar_cache)


class _MemCASFalha(_MemCAS):
    """Adaptador CAS que falha leitura ou devolve payload invalido."""

    def __init__(self):
        super().__init__()
        self.falhar_ler = False
        self.falhar_payload = False
        self.salvar_simples = 0

    def salvar(self, chave, obj):
        self.salvar_simples += 1
        return super().salvar(chave, obj)

    def ler_com_versao(self, chave):
        if self.falhar_ler:
            raise RuntimeError("leitura falhou")
        if self.falhar_payload:
            return ["payload", "invalido"], 0
        return super().ler_com_versao(chave)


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
        self.assertEqual(zi.politica_acao("voar", dados=_dados("hora")),
                         (False, "acao sem politica: voar"))
        self.assertFalse(zi.texto_presente("")[0])
        self.assertEqual(zi.texto_presente("oi"), (True, "ok"))
        # texto sozinho NAO e politica: politica_acao sem dados e fail-closed
        self.assertFalse(zi.politica_acao("llm", texto="oi")[0])
        self.assertFalse(zi.politica_acao("llm", dados=None)[0])
        self.assertEqual(zi.politica_acao("llm", dados=_dados("hora")),
                         (True, "ok"))
        self.assertEqual(zi.politica_acao("llm", dados=_dados("hora")),
                         zi.politica_acao("llm", dados=_dados("hora")))
        self.assertFalse(zi.politica_acao(
            "responder", dados={"intencao": "apagar_tudo"})[0])
        # b2_gravar nao aceita intencao de leitura nem sensivel
        self.assertFalse(zi.politica_acao(
            "b2_gravar", dados=_dados("hora"))[0])
        self.assertFalse(zi.politica_acao(
            "b2_gravar", dados=_dados("pausar_trade"))[0])
        self.assertTrue(zi.politica_acao(
            "b2_gravar", dados=_dados("spotify"))[0])
        # v96: uso tem politica propria, separada da licao
        self.assertTrue(zi.politica_acao(
            "b2_gravar_uso",
            dados={"intencao": "metadados_uso"})[0])
        self.assertFalse(zi.politica_acao(
            "b2_gravar_uso", dados=_dados("spotify"))[0])
        self.assertIn("b2_gravar_uso", zi.POLITICA_ACOES)
        self.assertIn("llm_entrada", zi.POLITICA_ACOES)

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
            # caminho factual: preflight com intencao classificada (busca)
            # barra LLM e busca antes da rede
            r = zi.interpretar("cotacao do dolar hoje", memoria=mem,
                               llm=llm, provedores=[], buscar=buscar, permitir_callback_teste=True)
            self.assertFalse(r["ok"], r)
            self.assertEqual(chamadas, {"llm": 0, "busca": 0})
            # caminho B2 sem intencao classificada: o provedor pode rodar,
            # mas o dado de saida e barrado no limite da acao e nada e
            # gravado (a busca nao roda).
            r_b2 = zi.interpretar("toca musica a", memoria=mem,
                                  llm=llm, provedores=[],
                                  buscar=buscar, usar_roteador=False, permitir_callback_teste=True)
            self.assertFalse(r_b2["ok"])
            self.assertEqual(chamadas["busca"], 0)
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
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(url)
            return (200, payload)

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk"):
            with mock.patch.object(zi, "_http_post_json", transporte), \
                    mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("que horas sao", provedores=[],
                                   usar_roteador=False, permitir_callback_teste=True)
            self.assertFalse(r["ok"], r)
            self.assertEqual(len(chamadas), 1,
                             "LLM rodou, mas a resposta nao passou")
            self.assertTrue(any("sem politica" in e for e in r["erros"]))

    def test_preflight_busca_usa_intencao_classificada(self):
        tabela = dict(zi.POLITICA_ACOES)
        tabela["busca"] = tuple(
            x for x in tabela["busca"] if x != "busca")
        chamadas = []

        def buscar(consulta):
            chamadas.append(1)
            return "achado factual com mais de vinte caracteres", "fonte"

        with _Env():
            with mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("cotacao do dolar hoje",
                                   provedores=[], buscar=buscar,
                                   usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [])
        self.assertTrue(any("busca: sem politica" in e
                            for e in r["erros"]))

    def test_preflight_llm_usa_intencao_classificada_quando_disponivel(self):
        tabela = dict(zi.POLITICA_ACOES)
        tabela["llm"] = tuple(
            x for x in tabela["llm"] if x != "busca")
        chamadas = []

        def llm(mensagens):
            chamadas.append(1)
            return {"ok": True, "dados": _dados("busca")}

        with _Env():
            with mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("cotacao do dolar hoje", llm=llm,
                                   provedores=[], usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [])
        self.assertTrue(any("llm: entrada sem politica" in e
                            for e in r["erros"]))

    def test_llm_entrada_sem_intencao_bloqueia_por_padrao(self):
        chamadas = []

        def llm(mensagens):
            chamadas.append(1)
            return {"ok": True, "dados": _dados("hora")}

        with _Env():
            r = zi.interpretar("e aquilo de agora", llm=llm,
                               provedores=[], usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [],
                         "sem intencao classificada nao pode enviar a rede")
        self.assertTrue(any("llm: entrada sem politica" in e
                            for e in r["erros"]))
        self.assertFalse(zi.llm_classificar_sem_intencao_ligado())
        self.assertEqual(zi.autoriza_llm_entrada(None)[0], False)
        for valor in ("0", "true", "sim", "yes", "2", ""):
            with self.subTest(valor=valor), \
                    _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO=valor):
                self.assertFalse(zi.llm_classificar_sem_intencao_ligado())
                self.assertFalse(zi.autoriza_llm_entrada(None)[0])

    def test_llm_classificar_sem_intencao_opt_in_explicito(self):
        chamadas = []
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(url)
            return (200, payload)

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk"):
            self.assertTrue(zi.llm_classificar_sem_intencao_ligado())
            with mock.patch.object(zi, "_http_post_json", transporte):
                r = zi.interpretar("e aquilo de agora", provedores=[],
                                   usar_roteador=False, permitir_callback_teste=True)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["fonte"], "nvidia")
            self.assertEqual(len(chamadas), 1)
            # a rota minima e explicitamente autorizada por politica
            permitido, motivo = zi.autoriza_llm_entrada(None)
            self.assertTrue(permitido, motivo)
            p = dict(_dados("hora"))
            self.assertTrue(zi.autoriza_llm_entrada(p)[0])
        # sem a acao de politica, o opt-in nao libera nada
        tabela = dict(zi.POLITICA_ACOES)
        tabela.pop("llm_classificar", None)
        chamadas.clear()
        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk"):
            with mock.patch.object(zi, "_http_post_json", transporte), \
                    mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("e aquilo de agora", provedores=[],
                                   usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [])

    def test_llm_entrada_classificada_exige_politica_antes_da_rede(self):
        tabela = dict(zi.POLITICA_ACOES)
        tabela["llm_entrada"] = tuple(
            x for x in tabela["llm_entrada"] if x != "busca")
        chamadas = []

        def llm(mensagens):
            chamadas.append(1)
            return {"ok": True, "dados": _dados("busca")}

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            with mock.patch.object(zi, "POLITICA_ACOES", tabela):
                r = zi.interpretar("cotacao do dolar hoje", llm=llm,
                                   provedores=[], usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [])
        self.assertTrue(any("sem politica" in e for e in r["erros"]))

    def test_chamar_provedor_checa_texto_e_politica_do_dado_de_saida(self):
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})
        chamadas = []

        def transporte(*args, **kwargs):
            chamadas.append(1)
            return 200, payload

        with _Env(VENICE_API_KEY="vk", ZEUS_RESERVA_SEM_FILTRO="1"):
            msgs_vazio = [{"role": "user", "content": ""}]
            auth_vazio, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs_vazio, provedor="venice")
            r_vazio = zi.chamar_provedor(
                "venice", msgs_vazio, transporte=transporte,
                autorizacao=auth_vazio)
            self.assertFalse(r_vazio["ok"])
            self.assertEqual(chamadas, [])
            msgs_ok = [{"role": "user", "content": "oi"}]
            auth_ok, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs_ok, provedor="venice")
            with mock.patch.object(zi, "politica_acao",
                                   lambda *a, **k: (False, "sem politica")):
                r = zi.chamar_provedor(
                    "venice", msgs_ok, transporte=transporte,
                    autorizacao=auth_ok)
            self.assertFalse(r["ok"])
            self.assertIn("sem politica", r["erro"])
            self.assertEqual(len(chamadas), 1)

    def test_corrigir_usa_gate_central_b2_gravar(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        self.assertFalse(zi.corrigir(
            mem, "toca musica a", "que horas sao",
            _dados("hora", 0.92)))
        self.assertFalse(zi.corrigir(
            mem, "toca musica a", "pausa as entradas",
            _dados("pausar_trade", 0.92)))
        self.assertEqual(_textos(mem), ["toca musica a"])
        with mock.patch.object(zi, "politica_acao",
                               lambda *a, **k: (False, "sem politica")):
            self.assertFalse(zi.corrigir(
                mem, "toca musica a", "toca musica b",
                _dados("spotify", 0.92)))
        self.assertEqual(_textos(mem), ["toca musica a"])

    def test_interpretar_continua_ok_com_politica_padrao(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        r = zi.interpretar("toca musica a", memoria=mem,
                           provedores=[], usar_roteador=False, permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["fonte"], "b2")
        self.assertTrue(r["validado"])


class TestMinimizacaoEDestinoV97(unittest.TestCase):
    """v97/v98 (Toqi): prompts minimizados e gate no limite de transporte."""

    def test_rota_classificacao_envia_so_texto_minimo(self):
        vistas = []
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            vistas.append(corpo.get("messages"))
            return (200, payload)

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk"):
            with mock.patch.object(zi, "_http_post_json", transporte):
                r = zi.interpretar(
                    "e aquilo de agora",
                    contexto="SEGREDO_CONTEXTO_RECENTE " * 40,
                    provedores=[], reservas=[], usar_roteador=False, permitir_callback_teste=True)
            self.assertTrue(r["ok"], r)
            self.assertEqual(len(vistas), 1)
            texto = " ".join(m["content"] for m in vistas[0]).lower()
            self.assertIn("e aquilo de agora", texto)
            self.assertIn("intencoes:", texto)
            self.assertNotIn("segredo_contexto_recente", texto)
            self.assertNotIn("exemplos", texto)
            self.assertNotIn("contexto recente", texto)
            self.assertNotIn("lexico", texto)
            self.assertNotIn("sala de estar", texto)
            self.assertLess(len(texto), 1200)

    def test_rota_classificacao_so_destino_autorizado(self):
        chamadas = []

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(url)
            return (503, "")

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk", GROQ_API_KEY="gk",
                  ZEUS_LLM_ORDEM="groq,nvidia"):
            with mock.patch.object(zi, "_http_post_json", transporte):
                r = zi.interpretar("e aquilo de agora", usar_roteador=False)
            self.assertFalse(r["ok"], r)
            self.assertEqual(len(chamadas), 1,
                             "classificacao nao pode tentar outro provedor")
            self.assertIn("integrate.api.nvidia.com", chamadas[0])
        chamadas.clear()

        def groq(_m):
            chamadas.append("groq")
            return {"ok": True, "dados": _dados("hora"), "erro": ""}

        def nvidia(_m):
            chamadas.append("nvidia")
            return {"ok": False, "dados": None, "erro": "http 503"}

        # v98: sem chave nenhuma, callback injetado nao e verificavel e
        # NAO pode ser chamado (fail-closed).
        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r2 = zi.interpretar("e aquilo de agora",
                                provedores=[("groq", groq)],
                                usar_roteador=False, permitir_callback_teste=True)
            r3 = zi.interpretar(
                "e aquilo de agora",
                provedores=[("nvidia", nvidia), ("groq", groq)],
                usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r2["ok"], r2)
        self.assertFalse(r3["ok"], r3)
        self.assertEqual(chamadas, [],
                         "callback nao verificavel nao pode ir a rede")

    def test_rota_classificada_usa_prompt_minimo_tambem(self):
        vistas = []

        def llm(mensagens):
            vistas.append(mensagens)
            return {"ok": True, "dados": _dados("hora"), "erro": ""}

        with _Env():
            r = zi.interpretar(
                "quando comeca a copa",
                contexto="SEGREDO_RECENTE " * 40,
                llm=llm, provedores=[], reservas=[], usar_roteador=False, permitir_callback_teste=True)
        self.assertTrue(r["ok"], r)
        texto = " ".join(m["content"] for m in vistas[0]).lower()
        self.assertIn("quando comeca a copa", texto)
        self.assertIn("intencao: busca", texto)
        self.assertNotIn("segredo_recente", texto)
        self.assertNotIn("exemplos", texto)
        self.assertNotIn("contexto recente", texto)
        self.assertNotIn("lexico", texto)
        self.assertNotIn("sala de estar", texto)

    def test_transporte_exige_autorizacao_antes_da_rede(self):
        chamadas = []

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(url)
            return (200, "{}")

        msgs = [{"role": "user", "content": "oi"}]
        with self.assertRaises(PermissionError):
            zi._http_post_json("https://exemplo.invalid", {}, {}, 1)
        with _Env(GROQ_API_KEY="gk", NVIDIA_API_KEY="nk",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.chamar_provedor("groq", msgs, transporte=transporte)
            self.assertFalse(r["ok"])
            self.assertIn("autorizacao", r["erro"])
            rn = zi.chamar_nvidia(msgs, transporte=transporte)
            self.assertFalse(rn["ok"])
            self.assertIn("autorizacao", rn["erro"])
            r_f = zi.chamar_provedor(
                "groq", msgs, transporte=transporte,
                autorizacao={"modo": "classificacao",
                             "destino": "nvidia",
                             "hash": zi._hash_mensagens(msgs)})
            self.assertFalse(r_f["ok"])
            auth_c, motivo = zi.autorizar_transporte_llm(None, msgs)
            self.assertIsNotNone(auth_c, motivo)
            r_dest = zi.chamar_provedor(
                "groq", msgs, transporte=transporte,
                autorizacao=auth_c)
            self.assertFalse(r_dest["ok"])
            self.assertIn("destino nao autorizado", r_dest["erro"])
            auth_g, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="groq")
            self.assertIsNotNone(auth_g)
            r_m = zi.chamar_provedor(
                "groq", [{"role": "user", "content": "outra"}],
                transporte=transporte, autorizacao=auth_g)
            self.assertFalse(r_m["ok"])
            self.assertIn("mensagens diferentes", r_m["erro"])
        self.assertEqual(chamadas, [],
                         "nada pode chegar a rede sem autorizacao valida")

    def test_chamar_nvidia_aplica_gate_de_acao_na_saida(self):
        msgs = [{"role": "user", "content": "que horas"}]
        payload = json.dumps({"choices": [{"message": {
            "content": json.dumps(_dados("hora"))}}]})

        def transporte(url, headers, corpo, timeout, **kwargs):
            return (200, payload)

        with _Env(NVIDIA_API_KEY="nk"):
            auth, motivo = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            self.assertIsNotNone(auth, motivo)
            with mock.patch.object(zi, "politica_acao",
                                   lambda *a, **k: (False, "sem politica")):
                r = zi.chamar_nvidia(msgs, transporte=transporte,
                                     autorizacao=auth)
        self.assertFalse(r["ok"], r)
        self.assertIn("sem politica", r["erro"])

    def test_politica_v99_coerente(self):
        import inspect
        self.assertEqual(zi.POLITICA_VERSAO, "v99")
        self.assertEqual(zi.LLM_DESTINO_CLASSIFICACAO, "nvidia")
        self.assertEqual(zi.POLITICA_CLASSIFICACAO["destino_unico"],
                         zi.LLM_DESTINO_CLASSIFICACAO)
        self.assertIn(zi.LLM_DESTINO_CLASSIFICACAO, zi.PROVEDORES)
        self.assertIn("llm_classificar", zi.POLITICA_ACOES)
        self.assertEqual(zi.POLITICA_ACOES["llm_classificar"],
                         ("classificacao_sem_intencao",))
        self.assertIn("autorizacao",
                      inspect.signature(zi.chamar_provedor).parameters)
        self.assertIn("autorizacao",
                      inspect.signature(zi.chamar_nvidia).parameters)


class TestB2LeituraERro(unittest.TestCase):
    def test_no_cas_e_read_error_sao_distintos(self):
        self.assertIsNot(zi._SEM_VERSAO, zi._ERRO_LEITURA)
        mem = _MemFalha()
        dados, versao = zi._ler_b2(mem)
        self.assertEqual(dados, {})
        self.assertIs(versao, zi._SEM_VERSAO)
        mem.falhar_ler = True
        dados, versao = zi._ler_b2(mem)
        self.assertEqual(dados, {})
        self.assertIs(versao, zi._ERRO_LEITURA)
        mem.falhar_ler = False
        mem.falhar_payload = True
        self.assertIs(zi._ler_b2(mem)[1], zi._ERRO_LEITURA)

    def test_leitura_falha_ou_payload_invalido_aborta_aprender_e_corrigir(self):
        for atributo in ("falhar_ler", "falhar_payload"):
            with self.subTest(caso=atributo):
                mem = _MemFalha()
                setattr(mem, atributo, True)
                self.assertFalse(zi.aprender(
                    mem, "toca musica a", _dados("spotify", 0.92)))
                self.assertFalse(zi.corrigir(
                    mem, "toca musica a", "toca musica b",
                    _dados("spotify", 0.92)))
                self.assertEqual(mem.salvos, [])

    def test_cas_anunciado_nunca_rebaixa_para_salvar_simples(self):
        for atributo in ("falhar_ler", "falhar_payload"):
            with self.subTest(caso=atributo):
                mem = _MemCASFalha()
                setattr(mem, atributo, True)
                self.assertFalse(zi.aprender(
                    mem, "toca musica a", _dados("spotify", 0.92)))
                self.assertFalse(zi.corrigir(
                    mem, "toca musica a", "toca musica b",
                    _dados("spotify", 0.92)))
                self.assertEqual(mem.salvar_simples, 0)
                self.assertEqual(mem.versoes, {})
        mem2 = _MemCAS()
        self.assertFalse(zi._salvar_exemplos(
            mem2, [], uso={}, versao=zi._SEM_VERSAO))
        self.assertEqual(mem2.salvos, [])
        self.assertEqual(mem2.versoes, {})

    def test_flush_uso_com_leitura_falha_ou_payload_invalido_nao_grava(self):
        mem = _MemFalha()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        antes = copy.deepcopy(mem.dados[zi.CHAVE_B2])
        mem.salvos[:] = []
        mem.falhar_ler = True
        self.assertFalse(zi._flush_uso(mem))
        self.assertEqual(mem.salvos, [])
        self.assertEqual(mem.dados[zi.CHAVE_B2], antes)
        mem.falhar_ler = False
        mem.falhar_payload = True
        self.assertFalse(zi._flush_uso(mem))
        self.assertEqual(mem.salvos, [])
        self.assertEqual(mem.dados[zi.CHAVE_B2], antes)
        # leitura volta: a pendencia continua e o flush preserva exemplos
        mem.falhar_payload = False
        self.assertTrue(zi._flush_uso(mem))
        self.assertEqual(_textos(mem), ["toca musica a"])
        chave = zi._chave_exemplo("toca musica a")
        uso = (mem.dados[zi.CHAVE_B2].get("uso") or {}).get(chave) or {}
        self.assertGreaterEqual(int(uso.get("n") or 0), 1)

    def test_flush_uso_exige_gate_de_metadados(self):
        mem = _Mem()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        antes = copy.deepcopy(mem.dados[zi.CHAVE_B2])
        mem.salvos[:] = []
        # politica nega b2_gravar_uso: nao grava e mantem exemplos/pendencia
        with mock.patch.object(zi, "_gate_b2_uso",
                               return_value=(False, "sem politica")):
            self.assertFalse(zi._flush_uso(mem))
        self.assertEqual(mem.salvos, [])
        self.assertEqual(mem.dados[zi.CHAVE_B2], antes)
        # metadados invalidos tambem nao gravam
        self.assertEqual(zi._gate_b2_uso({})[0], False)
        self.assertEqual(zi._gate_b2_uso({"": {"n": 1, "t": 1}})[0], False)
        self.assertEqual(zi._gate_b2_uso({"k": {"n": 0, "t": 1}})[0], False)
        self.assertEqual(zi._gate_b2_uso({"k": {"n": True, "t": 1}})[0],
                         False)
        self.assertEqual(zi._gate_b2_uso({"k": {"n": 1, "t": -1}})[0],
                         False)
        self.assertEqual(zi._gate_b2_uso({"k": {"n": 1, "t": 1}}),
                         (True, "ok"))
        pend = zi._estado_pendente(mem)
        pend["chave-ruim"] = {"n": "x", "t": 1}
        self.assertFalse(zi._flush_uso(mem))
        self.assertEqual(mem.salvos, [])
        self.assertEqual(mem.dados[zi.CHAVE_B2], antes)
        pend.pop("chave-ruim", None)
        # com o gate padrao, o flush grava so o uso e preserva exemplos
        self.assertTrue(zi._flush_uso(mem))
        self.assertEqual(_textos(mem), ["toca musica a"])
        self.assertIn("uso", mem.dados[zi.CHAVE_B2])

    def test_flush_uso_com_cas_conflito_preserva_exemplos(self):
        mem = _MemCAS()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        original = mem.salvar_se_versao
        estado = {"primeira": True}

        def salvar_com_conflito(chave, obj, versao):
            if estado["primeira"]:
                estado["primeira"] = False
                atual = copy.deepcopy(mem.dados.get(chave) or {})
                exemplos = list(atual.get("exemplos") or [])
                exemplos.append(zi.compactar(zi.exemplo_legivel(
                    "toca musica b", _dados("spotify", 0.92))))
                atual["exemplos"] = exemplos
                mem.dados[chave] = atual
                mem.versoes[chave] = mem.versoes.get(chave, 0) + 1
            return original(chave, obj, versao)

        mem.salvar_se_versao = salvar_com_conflito
        self.assertTrue(zi._flush_uso(mem))
        self.assertEqual(sorted(_textos(mem)),
                         ["toca musica a", "toca musica b"])
        self.assertGreaterEqual(mem.conflitos, 1)


class TestV98Recusas(unittest.TestCase):
    """v98 (Toqi): token de uso unico, callback verificado, B2 sem
    contagem dupla e gate b2_reusar aplicado antes de contar/devolver."""

    def _payload(self, dados):
        return json.dumps({"choices": [{"message": {
            "content": json.dumps(dados)}}]})

    def test_instancia_fabricada_recusada_antes_da_rede(self):
        self.assertFalse(hasattr(zi, "_AutorizacaoTransporteLLM"))
        msgs = [{"role": "user", "content": "oi"}]
        chamadas = []

        def transporte(*args, **kwargs):
            chamadas.append(1)
            return (200, "{}")

        class _Falsa:
            modo = "classificacao"
            destino = "nvidia"
            hash = zi._hash_mensagens(msgs)

        with _Env(NVIDIA_API_KEY="nk", GROQ_API_KEY="gk",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.chamar_nvidia(msgs, transporte=transporte,
                                 autorizacao=_Falsa())
            self.assertFalse(r["ok"])
            self.assertIn("autorizacao", r["erro"])
            r2 = zi.chamar_provedor("groq", msgs, transporte=transporte,
                                    autorizacao=_Falsa())
            self.assertFalse(r2["ok"])
            self.assertIn("autorizacao", r2["erro"])
            r3 = zi.chamar_provedor(
                "groq", msgs, transporte=transporte,
                autorizacao="tl_fabricado")
            self.assertFalse(r3["ok"])
            with self.assertRaises(PermissionError):
                zi._http_post_json("https://exemplo.invalid", {}, {}, 1,
                                   autorizacao=_Falsa())
        self.assertEqual(chamadas, [])

    def test_token_reusado_recusado_antes_da_rede(self):
        msgs = [{"role": "user", "content": "que horas"}]
        chamadas = []

        def transporte(url, headers, corpo, timeout, **kwargs):
            chamadas.append(url)
            return (503, "")

        with _Env(NVIDIA_API_KEY="nk"):
            auth, motivo = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            self.assertIsInstance(auth, str, motivo)
            r1 = zi.chamar_nvidia(msgs, transporte=transporte,
                                  autorizacao=auth)
            self.assertFalse(r1["ok"])
            self.assertEqual(len(chamadas), 1)
            r2 = zi.chamar_nvidia(msgs, transporte=transporte,
                                  autorizacao=auth)
            self.assertFalse(r2["ok"])
            self.assertIn("ja usada", r2["erro"])
            self.assertEqual(len(chamadas), 1,
                             "token reusado nao pode chegar a rede")

        # consumo tambem dentro do POST real (_http_post_json)
        payload = self._payload(_dados("hora")).encode("utf-8")

        class _Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return payload

        posts = []

        def urlopen(req, timeout=None):
            posts.append(req.full_url)
            return _Resp()

        with _Env(NVIDIA_API_KEY="nk"):
            auth2, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            with mock.patch.object(zi.urllib.request, "urlopen", urlopen):
                r3 = zi.chamar_nvidia(msgs, autorizacao=auth2)
                self.assertTrue(r3["ok"], r3)
                r4 = zi.chamar_nvidia(msgs, autorizacao=auth2)
                self.assertFalse(r4["ok"])
                self.assertIn("ja usada", r4["erro"])
            self.assertEqual(len(posts), 1)

    def test_callback_injetado_recusado_na_classificacao(self):
        chamadas = []

        def llm(_m):
            chamadas.append("llm")
            return {"ok": True, "dados": _dados("hora"), "erro": ""}

        def prov(_m):
            chamadas.append("prov")
            return {"ok": True, "dados": _dados("hora"), "erro": ""}

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            r = zi.interpretar("e aquilo de agora", llm=llm,
                               provedores=[("nvidia", prov)],
                               usar_roteador=False, permitir_callback_teste=True)
        self.assertFalse(r["ok"], r)
        self.assertEqual(chamadas, [])
        self.assertTrue(any("callback nao verificavel" in e
                            for e in r["erros"]))
        # com chave, so o helper nativo vai a rede; callback nao roda
        posts = []
        payload = self._payload(_dados("hora"))

        def transporte(url, headers, corpo, timeout, **kwargs):
            posts.append(url)
            return (200, payload)

        with _Env(ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1",
                  NVIDIA_API_KEY="nk"):
            with mock.patch.object(zi, "_http_post_json", transporte):
                r2 = zi.interpretar(
                    "e aquilo de agora", llm=llm,
                    provedores=[("nvidia", prov)], usar_roteador=False, permitir_callback_teste=True)
        self.assertTrue(r2["ok"], r2)
        self.assertEqual(r2["fonte"], "nvidia")
        self.assertEqual(chamadas, [])
        self.assertEqual(len(posts), 1)
        self.assertIn("integrate.api.nvidia.com", posts[0])

    def test_callback_injetado_recusado_na_intencao_classificada(self):
        # bypass do ramo classificado: injecao nao passa pela borda unica
        chamadas = []

        def llm(_m):
            chamadas.append("llm")
            return {"ok": True, "dados": _dados("busca"), "erro": ""}

        def prov(_m):
            chamadas.append("prov")
            return {"ok": True, "dados": _dados("busca"), "erro": ""}

        # sem opt-in de callback de teste: injecao recusada, callback nao roda
        with _Env():
            r = zi.interpretar("cotacao do dolar hoje", llm=llm,
                               provedores=[("nvidia", prov)],
                               usar_roteador=False)
        self.assertEqual(chamadas, [])
        self.assertTrue(any("injecao" in e or "recusado" in e
                            for e in r.get("erros", [])), r)

    def test_destino_errado_recusado_antes_da_rede(self):
        msgs = [{"role": "user", "content": "oi"}]
        chamadas = []

        def transporte(*args, **kwargs):
            chamadas.append(1)
            return (200, "{}")

        with _Env(NVIDIA_API_KEY="nk", GROQ_API_KEY="gk",
                  ZEUS_LLM_CLASSIFICAR_SEM_INTENCAO="1"):
            auth_n, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="nvidia")
            r1 = zi.chamar_provedor("groq", msgs, transporte=transporte,
                                    autorizacao=auth_n)
            self.assertFalse(r1["ok"])
            self.assertIn("destino nao autorizado", r1["erro"])
            auth_c, _ = zi.autorizar_transporte_llm(None, msgs)
            r2 = zi.chamar_provedor("groq", msgs, transporte=transporte,
                                    autorizacao=auth_c)
            self.assertFalse(r2["ok"])
            self.assertIn("destino nao autorizado", r2["erro"])
            auth_g, _ = zi.autorizar_transporte_llm(
                {"intencao": "hora"}, msgs, provedor="groq")
            r3 = zi.chamar_nvidia(msgs, transporte=transporte,
                                  autorizacao=auth_g)
            self.assertFalse(r3["ok"])
            self.assertIn("destino nao autorizado", r3["erro"])
        self.assertEqual(chamadas, [])

    def test_read_back_falho_nao_soma_uso_de_novo(self):
        class _MemRB(_Mem):
            def __init__(self):
                super().__init__()
                self.armar = False
                self.falhar = False

            def salvar(self, chave, obj):
                ok = super().salvar(chave, obj)
                if self.armar:
                    self.falhar = True
                return ok

            def ler(self, chave, usar_cache=True):
                if self.falhar:
                    raise RuntimeError("read-back falhou")
                return super().ler(chave, usar_cache)

        mem = _MemRB()
        self.assertTrue(zi.aprender(mem, "toca musica a",
                                    _dados("spotify", 0.92)))
        chave_a = zi._chave_exemplo("toca musica a")
        with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
            self.assertIsNotNone(zi.reusar(mem, "toca musica a"))
        self.assertEqual(
            (zi._estado_pendente(mem).get(chave_a) or {}).get("n"), 1)
        # proximo aprender: salva o snapshot pendente, mas o read-back falha
        mem.armar = True
        self.assertFalse(zi.aprender(mem, "toca musica b",
                                     _dados("spotify", 0.92)))
        uso = (mem.dados[zi.CHAVE_B2].get("uso") or {}).get(chave_a) or {}
        self.assertEqual(int(uso.get("n") or 0), 1)
        self.assertNotIn(chave_a, zi._estado_pendente(mem),
                         "snapshot confirmado nao pode ficar no buffer")
        mem.armar = False
        mem.falhar = False
        self.assertTrue(zi._flush_uso(mem))
        uso = (mem.dados[zi.CHAVE_B2].get("uso") or {}).get(chave_a) or {}
        self.assertEqual(int(uso.get("n") or 0), 1,
                         "flush seguinte nao pode somar a contagem de novo")

    def test_b2_reusar_barra_busca_e_pesquisa_local(self):
        self.assertFalse(zi.politica_acao(
            "b2_reusar", dados={"intencao": "busca"})[0])
        self.assertFalse(zi.politica_acao(
            "b2_reusar", dados={"intencao": "pesquisa_local"})[0])
        self.assertTrue(zi.politica_acao(
            "b2_reusar", dados={"intencao": "spotify"})[0])
        achado = ("Joalheria Ouro Real, centro de Ipatinga: alianca de ouro "
                  "a partir de R$ 1.190. FONTE: exemplo.com.br")
        casos = (
            ("busca", "quando comeca a copa"),
            ("pesquisa_local", "quanto custa alianca de ouro em Ipatinga?"),
        )
        for intencao, frase in casos:
            with self.subTest(intencao=intencao):
                mem = _Mem()
                leg = zi.exemplo_legivel(frase, _dados(intencao, 0.95, 0.05))
                leg["chave"] = zi._chave_exemplo(frase)
                mem.salvar(zi.CHAVE_B2, {"exemplos": [zi.compactar(leg)]})
                with mock.patch.object(zi, "USO_FLUSH_A_CADA", 100):
                    self.assertIsNone(zi.reusar(mem, frase))
                chave = zi._chave_exemplo(frase)
                self.assertNotIn(chave, zi._estado_pendente(mem),
                                 "candidato barrado nao pode contar uso")
                self.assertNotIn("uso", mem.dados[zi.CHAVE_B2])
                buscadas = []

                def busca(q):
                    buscadas.append(q)
                    return achado

                with _Env():
                    r = zi.interpretar(frase, memoria=mem, buscar=busca,
                                       provedores=[], usar_roteador=False, permitir_callback_teste=True)
                self.assertTrue(r["ok"], r)
                self.assertEqual(r["fonte"], "busca",
                                 "fallback factual depois do gate")
                self.assertEqual(len(buscadas), 1)
                self.assertIsNone(r["dados"].get("reusado"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
