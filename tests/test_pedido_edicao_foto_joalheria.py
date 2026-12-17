# -*- coding: utf-8 -*-
"""Print Danilo 17/12 08:56: joalheria/alianca nao pede foto."""
import ast, re, unicodedata
from pathlib import Path

def _carregar():
    src = (Path(__file__).resolve().parents[1] / "bot_telegram_loop.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_pedido_edicao_foto")
    def _assistente_normalizar(t):
        t = unicodedata.normalize("NFD", str(t or ""))
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        return re.sub(r"\s+", " ", t.lower()).strip()
    ns = {"re": re, "_assistente_normalizar": _assistente_normalizar}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "bot", "exec"), ns)
    return ns["_pedido_edicao_foto"]

F = _carregar()

def test_frase_exata_nao_e_foto():
    assert F("Faz uma buscas nas joalherias e me diga qual Vende aliança de ouro mas barato") is False

def test_variantes_comercio_nao_sao_foto():
    assert F("faz uma busca nas joalherias de Ipatinga") is False
    assert F("me diga qual loja vende alianca mais barato") is False
    assert F("procura preco do ouro pra mim") is False

def test_foto_legitima_continua():
    assert F("troca o fundo da foto para uma praia") is True
    assert F("melhore a foto") is True
    assert F("coloca fundo de praia nessa foto") is True
    assert F("remove o objeto da foto") is True
