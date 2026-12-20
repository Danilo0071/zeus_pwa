"""ENA 0,0987 na zona sem evento pos-#321: nenhum caminho silencioso.

Extrai _plano_sinal_real/_plano_aviso_visivel/_plano_exec_ciclo do bot
via AST com mocks (bot nao executado, sem rede/cofre).
"""
import ast
import importlib.util
import json
import pathlib
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOT = ROOT / "bot_telegram_loop.py"
# modulo real de plano, do proprio repo (layout CI, sem caminho local)
_spec = importlib.util.spec_from_file_location(
    "zeus_plano_exec", ROOT / "agentes" / "zeus_plano_exec.py")
PLANO_MOD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PLANO_MOD)
_spec2 = importlib.util.spec_from_file_location(
    "zeus_plano_validacao", ROOT / "agentes" / "zeus_plano_validacao.py")
VALIDACAO_MOD = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(VALIDACAO_MOD)

PLANOS_TXT = json.dumps({"planos": [{
    "par": "ENAUSDT", "lado": "BUY", "zona_min": 0.0978, "zona_max": 0.0992,
    "stop_pct": 1.5, "tp_pct": 3.3, "margem_max_pct": 25, "vol_min": 0.85,
    "expira_em": "2027-01-01T00:00:00-03:00",
    "origem": "manual_muse", "validado_muse": True}]})


def _seguro(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception:
        return None


def carregar(**over):
    tree = ast.parse(BOT.read_text())
    nomes = {"_plano_sinal_real", "_plano_aviso_visivel",
             "_plano_replano_motivo", "_plano_exec_ciclo"}
    nodes = [n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name in nomes]
    assert len(nodes) == 4, [n.name for n in nodes]
    eventos, execucoes = [], []
    g = {
        "time": time, "log": lambda *a: None, "_seguro": _seguro,
        "requests": over.pop("requests", None),
        "_PLANO_EXEC_MOD": PLANO_MOD, "TESTE_AUTO_DEMO": False,
        "_PLANO_VALIDACAO_MOD": VALIDACAO_MOD, "_VEREDITOS_PLANO": [],
        "_PLANO_EXEC_CACHE": {"ts": 0.0, "planos": []},
        "_PLANO_EXEC_TENTATIVA": {}, "_PLANO_VAGA_TROCA_TS": [0.0],
        "_PLANO_SINAL_CACHE": {}, "_PLANO_AVISO_TS": {},
        "_PLANO_VAZIO_LOG_TS": [0.0], "_PLANO_REAL_CACHE": {},
        "_PLANO_REPLANO_TS": [0.0],
        "_vigia_planos_texto": lambda: PLANOS_TXT,
        "_leque_pares_cache": lambda: ["ENAUSDT", "STRKUSDT"],
        "MAX_POSICOES_ABERTAS": 2,
        "_preco_atual": lambda par: 0.0987,
        "_bloqueio_entrada": lambda *a, **k: None,
        "_stops_hoje": lambda par: 0,
        "_abertas_lados": lambda abertas: [],
        "calcular_sinal_tecnico": lambda par: {"score": -2, "preco": 0.0987},
        "_custo_total_taxas_pct": lambda lado, f: 0.13,
        "_registrar_nao_execucao": lambda job, par, lado, gate, mot, val=None:
            eventos.append((par, gate, mot)) or {"gate": gate},
        "_SENTIMENTO_MOD": None, "_leque_cache": {"b2_ok": True},
        "_leque_trava_vigente": lambda: {},
        "_estudos_b2_get_estrito": None, "_assistente_b2_existe": None,
        "_assistente_b2_put": None,
        "_trade_executar_entrada_aprovada": lambda ctx:
            execucoes.append(ctx) or {"tamanho": 1},
    }
    g.update(over)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "bot", "exec"), g)
    return g, eventos, execucoes


def ciclo(g):
    return g["_plano_exec_ciclo"](4680.77, 4680.77, [], {}, {}, True, {})


class TestEnaZona(unittest.TestCase):
    def test_vol_baixo_na_zona_aviso_com_fonte(self):
        g, ev, ex = carregar()
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 0.70, "vol_fonte": "real", "funding_pct": 0.005,
            "funding_fonte": "real", "preco_real": 0.0987})
        ciclo(g)
        self.assertEqual(ex, [])
        self.assertEqual([e[1] for e in ev], ["plano_condicao"])
        self.assertIn("vol 0.7", ev[0][2])
        self.assertIn("fonte real", ev[0][2])

    def test_throttle_por_gate_nao_mascara(self):
        g, ev, ex = carregar()
        agora = time.time()
        g["_plano_aviso_visivel"]("ENAUSDT", "BUY", "bloqueio", "x", {}, agora)
        g["_plano_aviso_visivel"]("ENAUSDT", "BUY", "plano_condicao", "y", {}, agora)
        g["_plano_aviso_visivel"]("ENAUSDT", "BUY", "plano_condicao", "y", {}, agora)
        self.assertEqual([e[1] for e in ev], ["bloqueio", "plano_condicao"])

    def test_anti_spam_na_zona_visivel(self):
        g, ev, ex = carregar()
        g["_PLANO_EXEC_TENTATIVA"]["ENAUSDT"] = time.time() - 60
        ciclo(g)
        self.assertEqual([e[1] for e in ev], ["anti_spam"])
        self.assertIn("faltam", ev[0][2])

    def test_demo_fora_real_na_zona_divergente(self):
        g, ev, ex = carregar(_preco_atual=lambda par: 0.1005)
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 1.2, "funding_pct": 0.005, "preco_real": 0.0987})
        ciclo(g)
        self.assertEqual(ex, [])
        self.assertIn("preco_demo_divergente", [e[1] for e in ev])

    def test_planos_fetch_falha_limpa_cache_failclosed(self):
        g, ev, ex = carregar()
        ciclo(g)  # carrega cache (vol sem real -> condicao ou execucao)
        g["_PLANO_EXEC_CACHE"]["ts"] = 0.0
        g["_PLANO_AVISO_TS"].clear()
        g["_vigia_planos_texto"] = lambda: None
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 0.70, "vol_fonte": "real", "funding_pct": 0.005,
            "funding_fonte": "real", "preco_real": 0.0987})
        ev.clear()
        ciclo(g)
        gates = [e[1] for e in ev]
        self.assertIn("planos_indisponivel", gates)
        # fail-closed 20/12: ilegivel nao mantem plano executavel
        self.assertNotIn("plano_condicao", gates)
        self.assertEqual(g["_PLANO_EXEC_CACHE"]["planos"], [])
        self.assertEqual(ex, [])

    def test_sinal_demo_excecao_plano_manual_sem_score_executa(self):
        def boom(par):
            raise RuntimeError("klines demo caiu")
        g, ev, ex = carregar(calcular_sinal_tecnico=boom)
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 1.20, "vol_fonte": "real", "funding_pct": 0.005,
            "funding_fonte": "real", "preco_real": 0.0987})
        dec = ciclo(g)
        # playbook 15/12: plano MANUAL na zona+vol+funding+RR nao
        # depende de score; excecao do sinal demo nao mata o ciclo.
        self.assertEqual(len(ex), 1)
        self.assertIsNotNone(dec)

    def test_vaga_cooldown_visivel_retry_180(self):
        g, ev, ex = carregar(
            _leque_pares_cache=lambda: ["XMRUSDT", "STRKUSDT"])
        g["_PLANO_VAGA_TROCA_TS"][0] = time.time() - 10
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 1.20, "vol_fonte": "real", "funding_pct": 0.005,
            "funding_fonte": "real", "preco_real": 0.0987})
        antes = time.time()
        ciclo(g)
        self.assertIn("vaga_cooldown", [e[1] for e in ev])
        # tentativa recuada p/ retry em ~180s, nao trava 900s
        self.assertLess(g["_PLANO_EXEC_TENTATIVA"]["ENAUSDT"], antes - 700)

    def test_excecao_visivel(self):
        class Mod:
            carregar_planos_exec = staticmethod(PLANO_MOD.carregar_planos_exec)
            @staticmethod
            def avaliar_plano(*a):
                raise ValueError("boom avaliar")
        g, ev, ex = carregar(_PLANO_EXEC_MOD=Mod)
        g["_PLANO_REAL_CACHE"]["ENAUSDT"] = (time.time(), {
            "vol_ratio": 1.2, "funding_pct": 0.005, "preco_real": 0.0987})
        self.assertIsNone(ciclo(g))
        self.assertIn("plano_excecao", [e[1] for e in ev])

    def test_sinal_real_preco_funding_e_cache_negativo(self):
        chamadas = []
        class Resp:
            def __init__(self, code, payload):
                self.status_code, self._p = code, payload
            def json(self):
                return self._p
        class Req:
            @staticmethod
            def get(url, params=None, timeout=None):
                chamadas.append(url)
                if "klines" in url:
                    return Resp(200, [[0, 0, 0, 0, 0, "100"]] * 30)
                return Resp(200, {"lastFundingRate": "0.00005",
                                  "markPrice": "0.0987"})
        g, ev, ex = carregar(requests=Req)
        out = g["_plano_sinal_real"]("ENAUSDT")
        self.assertEqual(out["preco_real"], 0.0987)
        self.assertEqual(out["funding_fonte"], "real")
        self.assertAlmostEqual(out["funding_pct"], 0.005)
        # falha vira cache negativo 60s (nao martela a cada ciclo)
        class ReqFalha:
            @staticmethod
            def get(url, params=None, timeout=None):
                chamadas.append(url)
                return Resp(500, {})
        g2, _, _ = carregar(requests=ReqFalha)
        self.assertEqual(g2["_plano_sinal_real"]("ENAUSDT"), {})
        n = len(chamadas)
        self.assertEqual(g2["_plano_sinal_real"]("ENAUSDT"), {})
        self.assertEqual(len(chamadas), n)


if __name__ == "__main__":
    unittest.main()

