"""Testes da correção 14/12: falso positivo fora, cerca intacta,
erro estruturado visível. Roda com python3 direto (sem pytest)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zeus_testes_estaticos import testar_estatico  # noqa: E402
from zeus_agente_equipe import formatar_erros_proposta  # noqa: E402


def ok(arquivos):
    return testar_estatico(arquivos)["ok"]


def regras(arquivos):
    return {d["regra"] for d in testar_estatico(arquivos)["detalhes"]}


CASOS = [
    # falso positivo antigo: menção em comentário/docstring/string
    ("mencao_comentario", ok({"agentes/zeus_x.py": b"# nunca usar eval( nem subprocess\nx=1\n"}), True),
    ("mencao_string", ok({"agentes/zeus_x.py": b'S="socket ZEUS_GITHUB_TOKEN loss_cap"\n'}), True),
    ("mencao_docstring", ok({"agentes/zeus_x.py": b'"""sem exec( aqui"""\ndef f():\n return 1\n'}), True),
    # casca web e whatsapp go: prompt prometia, allowlist barrava
    ("casca_html", ok({"zeus-app.html": b"<html></html>"}), True),
    ("casca_manifest", ok({"zeus-app.webmanifest": b"{}"}), True),
    ("whatsapp_go", ok({"whatsapp/main.go": b"package main\n"}), True),
    ("agentes_subdir", ok({"agentes/sub/mod.py": b"x=1\n"}), True),
    # cercas reais intactas
    ("eval_real", "execucao_dinamica" in regras({"agentes/zeus_x.py": b"eval('1')\n"}), True),
    ("import_subprocess", "import_proibido" in regras({"agentes/zeus_x.py": b"import subprocess\n"}), True),
    ("import_socket", "import_proibido" in regras({"agentes/zeus_x.py": b"from socket import socket\n"}), True),
    ("os_system", "shell" in regras({"agentes/zeus_x.py": b"import os\nos.system('x')\n"}), True),
    ("segredo_env", "leitura_segredo" in regras({"agentes/zeus_x.py": b"import os\nx=os.environ['ZEUS_GITHUB_TOKEN']\n"}), True),
    ("segredo_getenv", "leitura_segredo" in regras({"agentes/zeus_x.py": b"import os\nx=os.getenv('TELEGRAM_BOT_TOKEN')\n"}), True),
    ("demo_false", "trava_trade" in regras({"agentes/zeus_x.py": b"demo=False\n"}), True),
    ("caminho_trade", "caminho_proibido" in regras({"agentes/zeus_trade.py": b"x=1\n"}), True),
    ("caminho_token", "caminho_proibido" in regras({"agentes/zeus_token.py": b"x=1\n"}), True),
    ("ponte", "caminho_proibido" in regras({"ponte_muse/x.json": b"{}"}), True),
    ("fora_allowlist", "fora_allowlist" in regras({"scripts/x.py": b"x=1\n"}), True),
    ("sintaxe", "sintaxe" in regras({"agentes/zeus_x.py": b"def f(:\n"}), True),
    ("conteudo_dict", "conteudo_invalido" in regras({"agentes/zeus_x.py": {"a": 1}}), True),
    ("sem_arquivos", "sem_arquivos" in regras({}), True),
]

# erro estruturado: arquivo/regra/linha visíveis
r = testar_estatico({"agentes/zeus_x.py": b"x=1\neval('2')\n"})
d = r["detalhes"][0]
CASOS.append(("detalhe_linha", (d["arquivo"], d["linha"]) ==
              ("agentes/zeus_x.py", 2), True))
CASOS.append(("por_arquivo_erros",
              bool(r["por_arquivo"]["agentes/zeus_x.py"]["erros"]), True))
txt = formatar_erros_proposta({"detalhes": r["detalhes"]})
CASOS.append(("formatado_visivel",
              "agentes/zeus_x.py:2" in txt and "execucao_dinamica" in txt,
              True))

falhas = [n for n, obtido, esperado in CASOS if obtido != esperado]
for n, obtido, esperado in CASOS:
    print(("PASS" if obtido == esperado else "FAIL"), n)
print(f"{len(CASOS) - len(falhas)}/{len(CASOS)} PASS")
sys.exit(1 if falhas else 0)
