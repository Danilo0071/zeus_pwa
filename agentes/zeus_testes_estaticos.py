"""Testes estáticos permitidos para proposta do Zeus.

NUNCA executa o código proposto: só ast.parse + compile() (sem exec),
varredura de padrões proibidos e limites.

Correção 14/12 (propostas reprovando sem erro visível):
- Padrões proibidos detectados na AST (uso real), não por regex no
  texto cru: mencionar eval/subprocess/socket/token em comentário,
  docstring ou string de teste NÃO reprova — falso positivo clássico
  (tarefa que cita a cerca reprovava). Uso real segue barrado:
  eval/exec/__import__, import subprocess/socket/paramiko,
  os.system/popen, segredo via os.environ/os.getenv,
  demo=False/kill_switch=False/loss_cap.
- Allowlist alinhada ao prompt do agente: casca web na raiz
  (html/webmanifest/js/json/css) e whatsapp/*.go (whatsmeow)
  entraram; antes o LLM gerava esses arquivos e reprovava sempre.
- Erro estruturado: `detalhes` [{arquivo,regra,linha,mensagem}]
  além de `erros` (compat) e por_arquivo[c].erros. Conteúdo
  não-bytes vira erro, não exceção.
- Docs com maiúsculas (docs/README.md) e README.md na raiz
  entraram na allowlist: a regex antiga só aceitava minúsculas
  em docs/, então README caía fora_allowlist por construção.
  Raiz é só README exato; cercas de caminho proibido intactas.
"""
from __future__ import annotations

import ast
import re

MAX_ARQUIVOS = 6
MAX_BYTES_ARQUIVO = 1_500_000
MAX_BYTES_TOTAL = 3_000_000

CAMINHO_PROIBIDO = re.compile(
    r"(^|/)(\.env|.*segredo.*|.*secret.*|.*token.*|.*credencia.*|"
    r"ponte_muse/.*|\.github/workflows/.*|.*trader.*|.*trade.*|"
    r"agentes/zeus_(ponte|vigia|sentimento).*)$", re.IGNORECASE)
CAMINHO_PERMITIDO = re.compile(
    r"^(agentes/[a-z0-9_/]+\.py|app\.py|bot_telegram_loop\.py|"
    r"tests/[a-z0-9_/]+\.py|"
    r"docs/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9][A-Za-z0-9_.-]*\.[Mm][Dd]|"
    r"README\.[Mm][Dd]|"
    r"whatsapp/[a-z0-9_/]+\.(go|mod|md)|"
    r"[a-z0-9][a-z0-9_.-]*\.(html|webmanifest|js|json|css))$")

PADROES_PROIBIDOS = []  # compat; detecção agora é via AST

_SEGREDOS_ENV = {"ZEUS_GITHUB_TOKEN", "GITHUB_TOKEN",
                 "TELEGRAM_BOT_TOKEN"}
_MODULOS_PROIBIDOS = {"subprocess", "socket", "paramiko"}
_CHAMADAS_PROIBIDAS = {"eval", "exec", "__import__"}


def _detalhe(arquivo, regra, mensagem, linha=None):
    return {"arquivo": arquivo, "regra": regra,
            "linha": linha, "mensagem": mensagem}


def validar_caminhos(arquivos: dict) -> list:
    return [d["mensagem"] for d in _validar_caminhos(arquivos)]


def _validar_caminhos(arquivos: dict) -> list:
    detalhes = []
    if not arquivos:
        return [_detalhe(None, "sem_arquivos", "proposta sem arquivos")]
    if len(arquivos) > MAX_ARQUIVOS:
        detalhes.append(_detalhe(
            None, "arquivos_demais",
            f"arquivos demais: {len(arquivos)} > {MAX_ARQUIVOS}"))
    total = 0
    for caminho, conteudo in arquivos.items():
        if isinstance(conteudo, str):
            conteudo = conteudo.encode()
        if not isinstance(conteudo, (bytes, bytearray)):
            detalhes.append(_detalhe(
                caminho, "conteudo_invalido",
                f"{caminho}: conteúdo não é texto/bytes "
                f"({type(conteudo).__name__})"))
            continue
        total += len(conteudo)
        if len(conteudo) > MAX_BYTES_ARQUIVO:
            detalhes.append(_detalhe(
                caminho, "arquivo_grande",
                f"{caminho}: {len(conteudo)} bytes > teto"))
        if ".." in caminho or caminho.startswith("/"):
            detalhes.append(_detalhe(
                caminho, "caminho_invalido",
                f"{caminho}: caminho inválido"))
        elif CAMINHO_PROIBIDO.search(caminho):
            detalhes.append(_detalhe(
                caminho, "caminho_proibido",
                f"{caminho}: caminho proibido (segredo/trade/ponte/CI)"))
        elif not CAMINHO_PERMITIDO.match(caminho):
            detalhes.append(_detalhe(
                caminho, "fora_allowlist",
                f"{caminho}: fora da allowlist de caminhos "
                "(agentes/*.py, tests/*.py, docs/*.md, README.md, "
                "whatsapp/*.go, casca web na raiz)"))
    if total > MAX_BYTES_TOTAL:
        detalhes.append(_detalhe(
            None, "total_grande",
            f"total {total} bytes > teto {MAX_BYTES_TOTAL}"))
    return detalhes


def _eh_segredo_env(nome: str) -> bool:
    return (nome in _SEGREDOS_ENV
            or (nome.startswith("BINANCE")
                and ("KEY" in nome or "SECRET" in nome)))


def _padroes_ast(caminho: str, arvore: ast.AST) -> list:
    detalhes = []
    for no in ast.walk(arvore):
        linha = getattr(no, "lineno", None)
        if isinstance(no, ast.Import):
            for alias in no.names:
                raiz = alias.name.split(".")[0]
                if raiz in _MODULOS_PROIBIDOS:
                    detalhes.append(_detalhe(
                        caminho, "import_proibido",
                        f"{caminho}: import proibido ({raiz})", linha))
        elif isinstance(no, ast.ImportFrom):
            raiz = (no.module or "").split(".")[0]
            if raiz in _MODULOS_PROIBIDOS:
                detalhes.append(_detalhe(
                    caminho, "import_proibido",
                    f"{caminho}: import proibido ({raiz})", linha))
        elif isinstance(no, ast.Call):
            func = no.func
            if isinstance(func, ast.Name) and \
                    func.id in _CHAMADAS_PROIBIDAS:
                detalhes.append(_detalhe(
                    caminho, "execucao_dinamica",
                    f"{caminho}: chamada proibida ({func.id})", linha))
            elif isinstance(func, ast.Attribute):
                dono = func.value.id if isinstance(
                    func.value, ast.Name) else ""
                if dono == "os" and func.attr in ("system", "popen"):
                    detalhes.append(_detalhe(
                        caminho, "shell",
                        f"{caminho}: shell proibido (os.{func.attr})",
                        linha))
                if func.attr in ("getenv", "get") and no.args and \
                        isinstance(no.args[0], ast.Constant) and \
                        isinstance(no.args[0].value, str) and \
                        _eh_segredo_env(no.args[0].value):
                    detalhes.append(_detalhe(
                        caminho, "leitura_segredo",
                        f"{caminho}: leitura de segredo do ambiente",
                        linha))
            for kw in no.keywords:
                if kw.arg in ("demo", "kill_switch", "killswitch") and \
                        isinstance(kw.value, ast.Constant) and \
                        kw.value.value is False:
                    detalhes.append(_detalhe(
                        caminho, "trava_trade",
                        f"{caminho}: trava de trade desligada "
                        f"({kw.arg}=False)", linha))
                if kw.arg in ("loss_cap", "cap_usdt"):
                    detalhes.append(_detalhe(
                        caminho, "trava_trade",
                        f"{caminho}: trava de trade ({kw.arg})", linha))
        elif isinstance(no, ast.Subscript):
            valor = no.value
            if isinstance(valor, ast.Attribute) and \
                    valor.attr == "environ" and \
                    isinstance(no.slice, ast.Constant) and \
                    isinstance(no.slice.value, str) and \
                    _eh_segredo_env(no.slice.value):
                detalhes.append(_detalhe(
                    caminho, "leitura_segredo",
                    f"{caminho}: leitura de segredo do ambiente", linha))
        elif isinstance(no, (ast.Assign, ast.AnnAssign)):
            alvos = no.targets if isinstance(no, ast.Assign) \
                else [no.target]
            valor = no.value
            for alvo in alvos:
                nome = alvo.id if isinstance(alvo, ast.Name) else \
                    alvo.attr if isinstance(alvo, ast.Attribute) else ""
                if nome in ("demo", "kill_switch", "killswitch") and \
                        isinstance(valor, ast.Constant) and \
                        valor.value is False:
                    detalhes.append(_detalhe(
                        caminho, "trava_trade",
                        f"{caminho}: trava de trade desligada "
                        f"({nome}=False)", linha))
                if nome in ("loss_cap", "cap_usdt"):
                    detalhes.append(_detalhe(
                        caminho, "trava_trade",
                        f"{caminho}: trava de trade ({nome})", linha))
    return detalhes


def testar_estatico(arquivos: dict) -> dict:
    """{ok, erros, detalhes, por_arquivo}. Não executa nada."""
    detalhes = _validar_caminhos(arquivos)
    por_arquivo = {}
    for caminho, conteudo in (arquivos or {}).items():
        if isinstance(conteudo, str):
            conteudo = conteudo.encode()
        info = {"bytes": len(conteudo)
                if isinstance(conteudo, (bytes, bytearray)) else 0,
                "ok": True, "erros": []}
        por_arquivo[caminho] = info
        if not caminho.endswith(".py") or \
                not isinstance(conteudo, (bytes, bytearray)):
            continue
        try:
            texto = bytes(conteudo).decode("utf-8")
        except UnicodeDecodeError:
            detalhes.append(_detalhe(
                caminho, "nao_utf8", f"{caminho}: não é UTF-8"))
            continue
        try:
            arvore = ast.parse(texto, filename=caminho)
            compile(arvore, caminho, "exec")
            info["funcoes"] = sum(
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                for n in ast.walk(arvore))
        except SyntaxError as e:
            detalhes.append(_detalhe(
                caminho, "sintaxe",
                f"{caminho}: sintaxe linha {e.lineno}: {e.msg}",
                e.lineno))
            continue
        if caminho.startswith("agentes/"):
            detalhes.extend(_padroes_ast(caminho, arvore))
    for d in detalhes:
        if d["arquivo"] in por_arquivo:
            por_arquivo[d["arquivo"]]["ok"] = False
            por_arquivo[d["arquivo"]]["erros"].append(d["mensagem"])
    return {"ok": not detalhes,
            "erros": [d["mensagem"] for d in detalhes],
            "detalhes": detalhes,
            "por_arquivo": por_arquivo}
