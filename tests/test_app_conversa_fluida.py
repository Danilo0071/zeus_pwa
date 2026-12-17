# -*- coding: utf-8 -*-
"""App: veto joalheria/foto (#496) + intencao por sentido."""
import ast, sys
from pathlib import Path
sys.path.insert(0, "agentes")
from zeus_conversa_fluida import EstadoConversa, intencao

def _foto_guard():
    src = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)
           and n.name in ("_normalizar_foto", "_pedido_edicao_foto")]
    ns = {}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "app", "exec"), ns)
    return ns["_pedido_edicao_foto"]

F = _foto_guard()
FRASE = "Faz uma buscas nas joalherias e me diga qual Vende aliança de ouro mas barato"

def test_frase_exata_joalheria_nao_e_foto():
    assert F(FRASE) is False
    assert intencao(EstadoConversa(), FRASE) == "busca_preco_loja"

def test_ouro_ipatinga_e_busca():
    assert F("Valor do ouro em Ipatinga") is False
    assert intencao(EstadoConversa(), "Valor do ouro em Ipatinga") == "busca_preco_loja"

def test_foto_legitima_continua():
    assert F("melhore a foto") is True
    assert F("troca o fundo da foto para uma praia") is True
    assert intencao(EstadoConversa(), "melhora essa foto pra mim") == "foto_edicao"

def test_conversa_comum():
    assert intencao(EstadoConversa(), "Fala, tudo certo por aí?") == "conversa"
    assert F("Fala, tudo certo por aí?") is False
