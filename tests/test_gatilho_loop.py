import ast
import pathlib

def test_bot_telegram_loop_structure():
    """Verifica que o gatilho é importado e chamado no loop."""
    src_path = pathlib.Path(__file__).parent.parent / "agentes" / "bot_telegram_loop.py"
    tree = ast.parse(src_path.read_text())

    # Busca a importação de instalar_gatilho
    import_found = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "agentes.zeus_gatilho_runtime"
        and any(alias.name == "instalar_gatilho" for alias in node.names)
        for node in ast.walk(tree)
    )
    assert import_found, "instalar_gatilho não foi importado"

    # Busca a definição de tick_licao ou atribuição que usa instalar_gatilho
    tick_assigned = any(
        isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "tick_licao" for t in node.targets)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "instalar_gatilho"
        for node in ast.walk(tree)
    )
    assert tick_assigned, "tick_licao não foi atribuído usando instalar_gatilho"

    # Busca a chamada de tick_licao dentro de um while loop
    call_in_while = False
    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) and inner.func.id == "tick_licao":
                    call_in_while = True
                    break
    assert call_in_while, "tick_licao não é chamado dentro do loop while"
