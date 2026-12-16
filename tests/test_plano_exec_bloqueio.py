"""Regressao Buffy: bloqueio de um plano nao mata o ciclo plano_exec.

Extrai _plano_exec_ciclo do bot por AST e roda com mocks puros
(sem rede, sem importar o bot inteiro).
"""
import ast
import time
import types
import unittest
from pathlib import Path


def _seguro(fn, *a, **k):
    # Mesma semantica do _seguro real (agentes/zeus_nucleo_comum):
    # excecao vira None, nunca propaga. Sem ele no ns, o ciclo pos-#326
    # morria em NameError antes do loop e avisava "PLANOS" (plano_excecao)
    # em vez de AAAUSDT/BBBUSDT.
    try:
        return fn(*a, **k)
    except Exception:
        return None


def _plano(par):
    return {"par": par, "lado": "BUY", "zona_min": 90.0,
            "zona_max": 110.0, "margem_max_pct": 20,
            "stop_pct": 1.5, "tp_pct": 3.3}


def _carregar_ciclo(bloqueios):
    arquivo = Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    nos = [n for n in arvore.body
           if isinstance(n, ast.FunctionDef)
           and n.name in ("_plano_replano_motivo", "_plano_exec_ciclo")]
    assert len(nos) == 2, [n.name for n in nos]
    planos = [_plano("AAAUSDT"), _plano("BBBUSDT")]
    avisos, executados, avaliados = [], [], []

    def avaliar(plano, preco, vol, funding, custo, score=None, catalisador=False):
        avaliados.append(plano["par"])
        return True, "na zona", 1.97

    modulo = types.SimpleNamespace(
        carregar_planos_exec=lambda txt, agora: planos,
        avaliar_plano=avaliar)
    ns = {
        "time": time,
        "_seguro": _seguro,
        "_PLANO_EXEC_MOD": modulo,
        "TESTE_AUTO_DEMO": False,
        "_PLANO_EXEC_CACHE": {"ts": 0.0, "planos": []},
        "_PLANO_VAZIO_LOG_TS": [0.0],
        "_PLANO_REPLANO_TS": [0.0],
        "_PLANO_VAGA_TROCA_TS": [0.0],
        "_SENTIMENTO_MOD": None,
        "_leque_cache": {"b2_ok": True},
        "_leque_trava_vigente": lambda: {},
        "_estudos_b2_get_estrito": None,
        "_assistente_b2_existe": None,
        "_assistente_b2_put": None,
        "_registrar_nao_execucao": lambda *a, **k: None,
        "_vigia_planos_texto": lambda: "planos",
        "_leque_pares_cache": lambda: ["AAAUSDT", "BBBUSDT"],
        "MAX_POSICOES_ABERTAS": 2,
        "_PLANO_EXEC_TENTATIVA": {},
        "_bloqueio_entrada": lambda saldo, res, par: bloqueios.get(par),
        "log": lambda *a: None,
        "_plano_aviso_visivel": lambda par, *a: avisos.append(par),
        "_PLANO_SINAL_CACHE": {},
        "calcular_sinal_tecnico": lambda par: None,
        "_plano_sinal_real": lambda par: {},
        "_preco_atual": lambda par: 100.0,
        "_custo_total_taxas_pct": lambda lado, funding: 0.10,
        "_trade_executar_entrada_aprovada":
            lambda ctx: executados.append(ctx["simbolo"]) or {"ok": ctx["simbolo"]},
    }
    exec(compile(ast.fix_missing_locations(
        ast.Module(body=nos, type_ignores=[])), str(arquivo), "exec"), ns)
    sinais = {p: {"preco": 100.0, "vol_ratio": 1.0,
                  "funding_pct": 0.0, "score": 0}
              for p in ("AAAUSDT", "BBBUSDT")}
    resultado = ns["_plano_exec_ciclo"](
        4680.77, 4680.77, [], None, {}, True, sinais)
    return resultado, avisos, executados, avaliados


class PlanoExecBloqueio(unittest.TestCase):
    def test_bloqueio_do_primeiro_nao_impede_segundo(self):
        resultado, avisos, executados, avaliados = _carregar_ciclo(
            {"AAAUSDT": "bloqueio teste"})
        self.assertEqual(avisos, ["AAAUSDT"])
        self.assertEqual(avaliados, ["BBBUSDT"])
        self.assertEqual(executados, ["BBBUSDT"])
        self.assertEqual(resultado, {"ok": "BBBUSDT"})

    def test_todos_bloqueados_retorna_none_e_avisa_todos(self):
        resultado, avisos, executados, avaliados = _carregar_ciclo(
            {"AAAUSDT": "bloqueio A", "BBBUSDT": "bloqueio B"})
        self.assertIsNone(resultado)
        self.assertEqual(avisos, ["AAAUSDT", "BBBUSDT"])
        self.assertEqual(avaliados, [])
        self.assertEqual(executados, [])


if __name__ == "__main__":
    unittest.main()

