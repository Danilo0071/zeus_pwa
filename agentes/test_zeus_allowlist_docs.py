"""Testes: docs/README.md e README.md na allowlist, cercas intactas.
Roda com python3 direto (sem pytest)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zeus_testes_estaticos import testar_estatico  # noqa: E402


def ok(arquivos):
    return testar_estatico(arquivos)["ok"]


def regras(arquivos):
    return {d["regra"] for d in testar_estatico(arquivos)["detalhes"]}


MD = b"# titulo\n"
CASOS = [
    # o travamento reportado + variantes de doc
    ("docs_readme", ok({"docs/README.md": MD}), True),
    ("readme_raiz", ok({"README.md": MD}), True),
    ("docs_guia", ok({"docs/guia.md": MD}), True),
    ("docs_maiusculas", ok({"docs/Guia_Uso.md": MD}), True),
    ("docs_subdir", ok({"docs/guias/WhatsApp.md": MD}), True),
    ("docs_readme_md_maiusc", ok({"docs/README.MD": MD}), True),
    ("readme_com_codigo", ok({"README.md": MD,
                              "agentes/zeus_x.py": b"x=1\n"}), True),
    # raiz continua fechada: só README exato
    ("raiz_outro_md", "fora_allowlist" in regras({"NOTAS.md": MD}), True),
    ("raiz_readme_txt", "fora_allowlist" in regras({"README.txt": MD}), True),
    ("docs_nao_md", "fora_allowlist" in regras({"docs/x.py": b"x=1\n"}), True),
    ("docs_oculto", "fora_allowlist" in regras({"docs/.oculto.md": MD}), True),
    ("docs_barra_dupla", "fora_allowlist" in regras({"docs//README.md": MD}), True),
    ("docs_traversal", "caminho_invalido" in regras({"docs/../README.md": MD}), True),
    # cercas de caminho proibido valem também dentro de docs/
    ("docs_token", "caminho_proibido" in regras({"docs/token.md": MD}), True),
    ("docs_segredo", "caminho_proibido" in regras({"docs/segredo.md": MD}), True),
    ("docs_trade", "caminho_proibido" in regras({"docs/trade.md": MD}), True),
    ("readme_token", "caminho_proibido" in regras({"docs/README-token.md": MD}), True),
    # regressão: cercas de código intactas
    ("eval_real", "execucao_dinamica" in regras({"agentes/zeus_x.py": b"eval('1')\n"}), True),
    ("import_subprocess", "import_proibido" in regras({"agentes/zeus_x.py": b"import subprocess\n"}), True),
    ("caminho_trade", "caminho_proibido" in regras({"agentes/zeus_trade.py": b"x=1\n"}), True),
    ("ponte", "caminho_proibido" in regras({"ponte_muse/x.json": b"{}"}), True),
    ("fora_allowlist", "fora_allowlist" in regras({"scripts/x.py": b"x=1\n"}), True),
    ("casca_html", ok({"zeus-app.html": b"<html></html>"}), True),
    ("whatsapp_go", ok({"whatsapp/main.go": b"package main\n"}), True),
]

falhas = [n for n, obtido, esperado in CASOS if obtido != esperado]
for n, obtido, esperado in CASOS:
    print(("PASS" if obtido == esperado else "FAIL"), n)
print(f"{len(CASOS) - len(falhas)}/{len(CASOS)} PASS")
sys.exit(1 if falhas else 0)
