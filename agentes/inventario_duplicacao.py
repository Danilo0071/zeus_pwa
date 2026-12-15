# inventario_duplicacao.py — pares bot/app mesmo nome (Buffy 15/12).
"""AST: lista funcoes top-level com mesmo nome em bot e app,
classifica identicas (dump AST igual) vs divergentes. So leitura."""
import ast, json, sys
from pathlib import Path

def _funcs(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    out = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[n.name] = ast.dump(n)
    return out

def inventario(bot="bot_telegram_loop.py", app="app.py"):
    b, a = _funcs(bot), _funcs(app)
    comuns = sorted(set(b) & set(a))
    iguais = [n for n in comuns if b[n] == a[n]]
    divergentes = [n for n in comuns if b[n] != a[n]]
    return {"bot_defs": len(b), "app_defs": len(a),
            "comuns": len(comuns), "identicas": iguais,
            "divergentes": divergentes}

if __name__ == "__main__":
    print(json.dumps(inventario(*(sys.argv[1:3] or [])), indent=1))
