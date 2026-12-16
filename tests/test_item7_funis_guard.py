"""Regressao do bloqueio de memoria/licoes.json nos funis genéricos.

AST-only de propósito: o teste não importa app/bot/monitor nem depende de
zeus_b2_regra, cuja política legada pode falhar aberta se faltar o módulo.
"""
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHAVE = "memoria/licoes.json"


def _tree(relpath):
    return ast.parse((ROOT / relpath).read_text(encoding="utf-8"))


def _named_function(tree, name, parent=None):
    nodes = ast.walk(parent if parent is not None else tree)
    matches = [n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and n.name == name]
    assert len(matches) == 1, f"esperava uma definição de {name}, encontrei {len(matches)}"
    return matches[0]


def _is_direct_key_guard(node, arg_name):
    test = node.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq) or len(test.comparators) != 1:
        return False
    if not isinstance(test.comparators[0], ast.Constant) or test.comparators[0].value != CHAVE:
        return False
    call = test.left
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "str":
        return False
    if len(call.args) != 1 or not isinstance(call.args[0], ast.BoolOp) or not isinstance(call.args[0].op, ast.Or):
        return False
    values = call.args[0].values
    return (len(values) == 2 and isinstance(values[0], ast.Name)
            and values[0].id == arg_name and isinstance(values[1], ast.Constant)
            and values[1].value == "")


def _assert_local_guard(function, arg_name):
    guards = [n for n in function.body if isinstance(n, ast.If)
              and _is_direct_key_guard(n, arg_name)]
    assert guards, f"{function.name} precisa testar a chave diretamente"
    guard = guards[0]
    assert any(isinstance(n, ast.Return) for n in ast.walk(guard)), "recusa deve retornar antes do funil"
    first_try = next((i for i, n in enumerate(function.body) if isinstance(n, ast.Try)), None)
    assert first_try is None or function.body.index(guard) < first_try, "guarda deve preceder imports/gates opcionais"
    # Avalia somente a expressão AST, sem importar o módulo de produção.
    expression = compile(ast.Expression(guard.test), "<item7-guard>", "eval")
    assert eval(expression, {"str": str}, {arg_name: CHAVE}) is True
    assert eval(expression, {"str": str}, {arg_name: CHAVE + ".bak"}) is False


def test_b2_write_funnels_block_key_without_optional_imports():
    cases = [
        ("app.py", "zf_b2_put_v2", "chave"),
        ("app.py", "b2_salvar", "nome_arquivo"),
        ("bot_telegram_loop.py", "b2_salvar", "nome_arquivo"),
    ]
    for relpath, name, arg in cases:
        _assert_local_guard(_named_function(_tree(relpath), name), arg)

    monitor = _tree("monitor_ao_vivo.py")
    client = next(n for n in ast.walk(monitor)
                  if isinstance(n, ast.ClassDef) and n.name == "ClienteB2")
    _assert_local_guard(_named_function(monitor, "put", client), "chave")


def test_r2_blind_paths_are_guarded_but_cas_api_remains_distinct():
    tree = _tree("agentes/zeus_r2_espelho.py")
    constants = [n.value for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "CHAVE_CAS_OBRIGATORIO"
                         for t in n.targets)]
    assert constants and isinstance(constants[0], ast.Constant) and constants[0].value == CHAVE
    helper = _named_function(tree, "_bloqueado_fora_do_cas")
    direct = [n for n in helper.body if isinstance(n, ast.If)
              and isinstance(n.test, ast.Compare)
              and isinstance(n.test.comparators[0], ast.Name)
              and n.test.comparators[0].id == "CHAVE_CAS_OBRIGATORIO"]
    assert direct, "choke point R2 deve comparar a chave sem import opcional"

    for name in ("put", "delete", "espelhar_put", "espelhar_delete",
                 "marcar_cura_b2", "curar_b2_pendente", "reconciliar_chave"):
        fn = _named_function(tree, name)
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name)
                 and n.func.id == "_bloqueado_fora_do_cas"]
        assert calls, f"{name} deve consultar o choke point antes de gravar"

    backfill = _named_function(tree, "backfill")
    assert any(isinstance(n, ast.Compare)
               and isinstance(n.left, ast.Name) and n.left.id == "CHAVE_CAS_OBRIGATORIO"
               and any(isinstance(c, ast.Name) and c.id == "candidatas" for c in n.comparators)
               for n in ast.walk(backfill)), "backfill deve filtrar a chave antes da cópia"
    # CAS é o caminho deliberado, não o PUT cego protegido acima.
    cas = _named_function(tree, "put_condicional")
    assert not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id == "_bloqueado_fora_do_cas" for n in ast.walk(cas))
