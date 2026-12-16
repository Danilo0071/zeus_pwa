"""NEAR 16/12: leque NEAR+FHE, FHE posicao, planos.json 8/8 sem NEAR.
Helper puro extraido por AST (sem importar o bot inteiro)."""
import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[1] / "bot_telegram_loop.py"
tree = ast.parse(SRC.read_text())
fn = next(n for n in tree.body
          if isinstance(n, ast.FunctionDef)
          and n.name == "_plano_replano_motivo")
ns = {}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(SRC), "exec"), ns)
motivo = ns["_plano_replano_motivo"]

PLANOS = [{"par": p, "lado": "BUY"} for p in
          ("XMRUSDT", "ENAUSDT", "EULUSDT", "INJUSDT",
           "ARBUSDT", "LTCUSDT", "FHEUSDT", "BTCUSDT")]
FORA = ["%s fora" % p["par"] for p in PLANOS if p["par"] != "FHEUSDT"]


def test_near_sem_plano_com_fhe_aberto_avisa():
    m = motivo(PLANOS, {"FHEUSDT"}, ["NEARUSDT", "FHEUSDT"], FORA, 2)
    assert m and "NEARUSDT" in m and "1/2" in m


def test_sem_vaga_nao_avisa():
    assert motivo(PLANOS, {"FHEUSDT", "NEARUSDT"},
                  ["NEARUSDT", "FHEUSDT"], FORA, 2) is None


def test_plano_avaliavel_na_zona_nao_avisa():
    # um avaliavel nao esta em fora => esta na zona/sendo tentado
    assert motivo(PLANOS, {"FHEUSDT"}, ["NEARUSDT", "FHEUSDT"],
                  FORA[:-1], 2) is None


def test_todos_fora_sem_posicao_avisa():
    fora = ["%s fora" % p["par"] for p in PLANOS]
    m = motivo(PLANOS, set(), ["NEARUSDT", "FHEUSDT"], fora, 2)
    assert m and "NEARUSDT" in m


if __name__ == "__main__":
    test_near_sem_plano_com_fhe_aberto_avisa()
    test_sem_vaga_nao_avisa()
    test_plano_avaliavel_na_zona_nao_avisa()
    test_todos_fora_sem_posicao_avisa()
    print("4/4 PASS")
