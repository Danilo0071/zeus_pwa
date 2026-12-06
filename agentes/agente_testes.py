"""Módulo de execução e validação de testes do agente autônomo do Zeus.

Valida mudanças de código ANTES de propor e DEPOIS de aplicar, sempre em
ambiente isolado (TemporaryDirectory), sem tocar no repositório real do
Zeus nem no workspace do usuário.

Contratos compartilhados com os demais módulos do agente:
- Só stdlib (+ pytest se instalado, detectado em runtime, nunca importado
  no topo sem try/except). NUNCA importa streamlit, app.py nem
  bot_telegram.py.
- Toda execução acontece em subprocesso com timeout (padrão 120s) e com
  captura de stdout/stderr e exit code.
- Nada roda no diretório do repo real nem no workspace do usuário: sempre
  em tempfile.TemporaryDirectory (ou num diretório de trabalho passado
  explicitamente).
- Todas as funções retornam dicts estruturados com "ok" (bool) e
  "erro" (str | None). Nenhuma função levanta exceção para o chamador em
  caso de teste quebrado — teste quebrado é resultado, não exceção.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

__all__ = [
    "checar_sintaxe",
    "checar_imports",
    "rodar_pytest",
    "rodar_unittest",
    "rodar_smoke",
    "preparar_sandbox",
    "limpar_sandbox",
    "rollback",
    "validar_mudanca",
]

# Tempo padrão (segundos) para subprocessos de teste.
TIMEOUT_PADRAO = 120

# Saída truncada neste tamanho para não estourar os dicts de resultado.
_MAX_SAIDA = 8000


def _resumo(saida: str) -> str:
    """Extrai a última linha não vazia da saída, como resumo legível."""
    linhas = [linha.strip() for linha in saida.splitlines() if linha.strip()]
    if not linhas:
        return ""
    resumo = linhas[-1]
    return resumo[:500]


def _truncar(texto: str) -> str:
    """Limita o tamanho de uma saída capturada."""
    if len(texto) > _MAX_SAIDA:
        return texto[:_MAX_SAIDA] + f"\n... (saída truncada, {len(texto)} caracteres no total)"
    return texto


def checar_sintaxe(codigo_ou_path: str, eh_path: bool = False) -> dict:
    """Valida a sintaxe Python de um código ou arquivo, sem executá-lo.

    Usa ast.parse e, quando for arquivo, também py_compile (que compila
    sem executar). Retorna {"ok", "erro", "linha"}; "linha" é a linha do
    erro de sintaxe, quando conhecida.
    """
    try:
        if eh_path:
            with open(codigo_ou_path, "r", encoding="utf-8") as f:
                codigo = f.read()
        else:
            codigo = codigo_ou_path
        ast.parse(codigo)
        if eh_path:
            py_compile.compile(codigo_ou_path, doraise=True)
        return {"ok": True, "erro": None, "linha": None}
    except FileNotFoundError:
        return {"ok": False, "erro": f"arquivo não encontrado: {codigo_ou_path}", "linha": None}
    except SyntaxError as e:
        return {"ok": False, "erro": f"erro de sintaxe: {e.msg}", "linha": e.lineno}
    except (OSError, UnicodeDecodeError) as e:
        return {"ok": False, "erro": f"não foi possível ler o código: {e}", "linha": None}


def checar_imports(
    codigo_ou_path: str,
    eh_path: bool = False,
    bloqueados: tuple[str, ...] = ("streamlit", "app"),
) -> dict:
    """Lista os imports de nível superior e sinaliza os bloqueados.

    O agente nunca deve gerar código que importe o app.py gigante nem o
    Streamlit dentro dos módulos. Só o nome de nível superior é comparado
    (ex.: "streamlit.web" conta como "streamlit").
    """
    try:
        if eh_path:
            with open(codigo_ou_path, "r", encoding="utf-8") as f:
                codigo = f.read()
        else:
            codigo = codigo_ou_path
        arvore = ast.parse(codigo)
    except FileNotFoundError:
        return {"ok": False, "imports": [], "bloqueados_encontrados": [],
                "erro": f"arquivo não encontrado: {codigo_ou_path}"}
    except SyntaxError as e:
        return {"ok": False, "imports": [], "bloqueados_encontrados": [],
                "erro": f"erro de sintaxe: {e.msg} (linha {e.lineno})"}
    except (OSError, UnicodeDecodeError) as e:
        return {"ok": False, "imports": [], "bloqueados_encontrados": [],
                "erro": f"não foi possível ler o código: {e}"}

    imports: list[str] = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                imports.append(alias.name.split(".")[0])
        elif isinstance(no, ast.ImportFrom):
            if no.module:
                imports.append(no.module.split(".")[0])

    vistos: list[str] = []
    for nome in imports:
        if nome not in vistos:
            vistos.append(nome)
    bloqueados_encontrados = [nome for nome in vistos if nome in bloqueados]
    return {
        "ok": len(bloqueados_encontrados) == 0,
        "imports": vistos,
        "bloqueados_encontrados": bloqueados_encontrados,
        "erro": None,
    }


def _rodar_subprocesso(
    comando: list[str],
    diretorio_trabalho: str,
    timeout: int,
) -> dict:
    """Roda um comando em subprocesso isolado e captura tudo.

    Nunca levanta exceção: timeout, comando inexistente e erro de
    diretório viram resultado com ok=False.
    """
    try:
        processo = subprocess.run(
            comando,
            cwd=diretorio_trabalho,
            timeout=timeout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        stdout = _truncar(processo.stdout or "")
        stderr = _truncar(processo.stderr or "")
        return {
            "ok": processo.returncode == 0,
            "exit_code": processo.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "resumo": _resumo(stdout + "\n" + stderr),
            "erro": None,
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": f"timeout após {timeout}s",
        }
    except FileNotFoundError as e:
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": f"comando não encontrado: {e.filename or comando[0]}",
        }
    except (OSError, ValueError) as e:
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": f"falha ao executar: {e}",
        }


def _pytest_disponivel() -> bool:
    """Detecta pytest em runtime, sem importá-lo no topo do módulo."""
    return importlib.util.find_spec("pytest") is not None


def rodar_pytest(
    caminho_testes: str,
    diretorio_trabalho: str,
    timeout: int = TIMEOUT_PADRAO,
) -> dict:
    """Roda `python -m pytest <caminho> -q` em subprocesso.

    Se pytest não estiver instalado, retorna ok=False com o erro
    "pytest não instalado" — nunca tenta instalar nada.
    """
    if not _pytest_disponivel():
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": "pytest não instalado",
        }
    return _rodar_subprocesso(
        [sys.executable, "-m", "pytest", caminho_testes, "-q"],
        diretorio_trabalho,
        timeout,
    )


def rodar_unittest(
    caminho_testes: str,
    diretorio_trabalho: str,
    timeout: int = TIMEOUT_PADRAO,
) -> dict:
    """Roda `python -m unittest discover -s <caminho> -v` em subprocesso."""
    return _rodar_subprocesso(
        [sys.executable, "-m", "unittest", "discover", "-s", caminho_testes, "-v"],
        diretorio_trabalho,
        timeout,
    )


def rodar_smoke(
    codigo: str,
    diretorio_trabalho: str | None = None,
    timeout: int = 60,
) -> dict:
    """Roda um smoke test: escreve o código num arquivo temporário e executa.

    O script roda dentro de um TemporaryDirectory (ou do diretório de
    trabalho passado explicitamente), sem acesso ao repo real. Usado para
    smoke tests de módulos novos.
    """
    checagem = checar_sintaxe(codigo)
    if not checagem["ok"]:
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": checagem["erro"],
        }

    def _executar(diretorio: str) -> dict:
        caminho = os.path.join(diretorio, "smoke_test.py")
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(codigo)
        return _rodar_subprocesso([sys.executable, caminho], diretorio, timeout)

    try:
        if diretorio_trabalho is not None:
            return _executar(diretorio_trabalho)
        with tempfile.TemporaryDirectory(prefix="zeus_smoke_") as tmp:
            return _executar(tmp)
    except OSError as e:
        return {
            "ok": False,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "resumo": "",
            "erro": f"falha ao criar o ambiente do smoke test: {e}",
        }


def preparar_sandbox(arquivos: dict[str, str]) -> dict:
    """Cria uma sandbox persistente com os arquivos dados (path -> conteúdo).

    Valida a sintaxe de cada .py ANTES de criar qualquer coisa: se algum
    arquivo tiver sintaxe inválida, nada é criado e o erro é retornado.
    O diretório retornado é persistente — o chamador é responsável por
    limpá-lo com limpar_sandbox().
    """
    for caminho, conteudo in arquivos.items():
        if caminho.endswith(".py"):
            checagem = checar_sintaxe(conteudo)
            if not checagem["ok"]:
                return {
                    "ok": False,
                    "diretorio": "",
                    "arquivos": [],
                    "erro": f"sintaxe inválida em {caminho}: {checagem['erro']} "
                            f"(linha {checagem['linha']})",
                }

    try:
        diretorio = tempfile.mkdtemp(prefix="zeus_sandbox_")
        escritos: list[str] = []
        for caminho, conteudo in arquivos.items():
            destino = os.path.join(diretorio, caminho)
            os.makedirs(os.path.dirname(destino) or diretorio, exist_ok=True)
            with open(destino, "w", encoding="utf-8") as f:
                f.write(conteudo)
            escritos.append(caminho)
        return {"ok": True, "diretorio": diretorio, "arquivos": escritos, "erro": None}
    except OSError as e:
        return {"ok": False, "diretorio": "", "arquivos": [],
                "erro": f"falha ao criar a sandbox: {e}"}


def limpar_sandbox(diretorio: str) -> dict:
    """Remove uma sandbox criada por preparar_sandbox()."""
    try:
        shutil.rmtree(diretorio, ignore_errors=False)
        return {"ok": True, "erro": None}
    except (OSError, ValueError) as e:
        return {"ok": False, "erro": f"falha ao limpar a sandbox: {e}"}


def rollback(diretorio_backup: str, diretorio_alvo: str) -> dict:
    """Restaura os arquivos do backup de volta para o alvo.

    O backup é um snapshot feito ANTES da alteração (cópia dos arquivos
    originais). Cada arquivo é restaurado de forma atômica: escreve num
    arquivo temporário no mesmo diretório e depois os.replace(). Cria o
    diretório alvo se ele não existir.
    """
    try:
        if not os.path.isdir(diretorio_backup):
            return {"ok": False, "restaurados": [],
                    "erro": f"diretório de backup não encontrado: {diretorio_backup}"}
        os.makedirs(diretorio_alvo, exist_ok=True)
        restaurados: list[str] = []
        for raiz, _dirs, nomes in os.walk(diretorio_backup):
            for nome in nomes:
                origem = os.path.join(raiz, nome)
                relativo = os.path.relpath(origem, diretorio_backup)
                destino = os.path.join(diretorio_alvo, relativo)
                os.makedirs(os.path.dirname(destino) or diretorio_alvo, exist_ok=True)
                tmp = destino + ".zeus_rollback_tmp"
                shutil.copyfile(origem, tmp)
                os.replace(tmp, destino)
                restaurados.append(relativo)
        return {"ok": True, "restaurados": sorted(restaurados), "erro": None}
    except OSError as e:
        return {"ok": False, "restaurados": [],
                "erro": f"falha no rollback: {e}"}


def validar_mudanca(
    arquivos_antes: dict,
    arquivos_depois: dict,
    testes: list[str] | None = None,
    timeout: int = TIMEOUT_PADRAO,
) -> dict:
    """Orquestra a validação de uma mudança, antes de propor ou depois de aplicar.

    1. Valida a sintaxe de todos os arquivos "depois".
    2. Monta uma sandbox com os arquivos "depois" + os testes (se houver).
    3. Roda pytest (ou unittest, se pytest não estiver instalado).
    4. Retorna o veredicto final.

    `testes`: cada item pode ser o caminho de um arquivo de teste existente
    (copiado para a sandbox) ou o código-fonte de um teste (escrito como
    tests/test_<n>.py). Se não houver testes, só a sintaxe é validada.
    `arquivos_antes` é aceito para simetria com o orquestrador (o snapshot
    "antes" é usado pelo rollback); a validação em si roda sobre os
    arquivos "depois".
    """
    # 1. Sintaxe de todos os arquivos "depois".
    for caminho, conteudo in arquivos_depois.items():
        if caminho.endswith(".py"):
            checagem = checar_sintaxe(conteudo)
            if not checagem["ok"]:
                return {
                    "ok": False,
                    "sintaxe_ok": False,
                    "testes": None,
                    "erro": f"sintaxe inválida em {caminho}: {checagem['erro']} "
                            f"(linha {checagem['linha']})",
                }

    # 2. Monta a sandbox com os arquivos "depois" + testes.
    arquivos_sandbox = dict(arquivos_depois)
    arquivos_teste: list[str] = []
    for i, teste in enumerate(testes or []):
        if os.path.isfile(teste):
            with open(teste, "r", encoding="utf-8") as f:
                conteudo = f.read()
            nome = os.path.join("tests", os.path.basename(teste))
        else:
            conteudo = teste
            nome = os.path.join("tests", f"test_{i}.py")
        arquivos_sandbox[nome] = conteudo
        arquivos_teste.append(nome)

    sandbox = preparar_sandbox(arquivos_sandbox)
    if not sandbox["ok"]:
        return {"ok": False, "sintaxe_ok": True, "testes": None,
                "erro": sandbox["erro"]}

    diretorio = sandbox["diretorio"]
    try:
        # 3. Roda os testes (pytest se disponível, senão unittest).
        if not arquivos_teste:
            return {"ok": True, "sintaxe_ok": True, "testes": None, "erro": None}
        if _pytest_disponivel():
            resultado = rodar_pytest("tests", diretorio, timeout=timeout)
        else:
            resultado = rodar_unittest("tests", diretorio, timeout=timeout)
        # 4. Veredicto final.
        return {
            "ok": resultado["ok"],
            "sintaxe_ok": True,
            "testes": resultado,
            "erro": None if resultado["ok"] else (
                resultado["erro"] or f"testes falharam (exit {resultado['exit_code']})"
            ),
        }
    finally:
        limpar_sandbox(diretorio)


if __name__ == "__main__":
    import traceback

    _passaram = 0
    _falharam = 0

    def _caso(nome: str, condicao: bool, detalhe: str = "") -> None:
        global _passaram, _falharam
        if condicao:
            _passaram += 1
            print(f"PASS: {nome}")
        else:
            _falharam += 1
            print(f"FAIL: {nome}" + (f" — {detalhe}" if detalhe else ""))

    def _rodar_casos() -> None:
        # (a) checar_sintaxe: código válido e código com erro.
        r = checar_sintaxe("def soma(a, b):\n    return a + b\n")
        _caso("checar_sintaxe aceita código válido",
              r["ok"] is True and r["erro"] is None and r["linha"] is None, str(r))
        r = checar_sintaxe("def soma(a, b):\n    return a + \n")
        _caso("checar_sintaxe rejeita erro de sintaxe",
              r["ok"] is False and r["erro"] is not None and r["linha"] == 2, str(r))

        # (b) checar_imports detecta `import streamlit`.
        r = checar_imports("import os\nimport streamlit as st\nfrom json import loads\n")
        _caso("checar_imports detecta import streamlit",
              r["ok"] is False and "streamlit" in r["bloqueados_encontrados"]
              and "os" in r["imports"] and "json" in r["imports"], str(r))
        r = checar_imports("import os\nfrom pathlib import Path\n")
        _caso("checar_imports aceita imports permitidos",
              r["ok"] is True and r["bloqueados_encontrados"] == [], str(r))

        # (c) rodar_smoke: script OK e script que levanta exceção.
        r = rodar_smoke('print("OK")\n')
        _caso("rodar_smoke: script imprime OK e sai 0",
              r["ok"] is True and r["exit_code"] == 0 and "OK" in r["stdout"], str(r))
        r = rodar_smoke('raise RuntimeError("boom")\n')
        _caso("rodar_smoke: exceção dá exit != 0",
              r["ok"] is False and r["exit_code"] not in (0, None)
              and "boom" in r["stderr"], str(r))

        # (d) preparar_sandbox + rollback restaurando um arquivo alterado.
        sandbox = preparar_sandbox({"modulo.py": "VALOR = 1\n"})
        _caso("preparar_sandbox cria diretório com o arquivo",
              sandbox["ok"] is True and os.path.isfile(
                  os.path.join(sandbox["diretorio"], "modulo.py")), str(sandbox))
        if sandbox["ok"]:
            caminho = os.path.join(sandbox["diretorio"], "modulo.py")
            with open(caminho, "w", encoding="utf-8") as f:
                f.write("VALOR = 999\n")
            backup = preparar_sandbox({"modulo.py": "VALOR = 1\n"})
            _caso("preparar_sandbox rejeita sintaxe inválida",
                  preparar_sandbox({"ruim.py": "def f(:\n"})["ok"] is False)
            if backup["ok"]:
                r = rollback(backup["diretorio"], sandbox["diretorio"])
                with open(caminho, "r", encoding="utf-8") as f:
                    conteudo = f.read()
                _caso("rollback restaura o arquivo alterado",
                      r["ok"] is True and "modulo.py" in r["restaurados"]
                      and conteudo == "VALOR = 1\n", str(r))
                limpar_sandbox(backup["diretorio"])
            limpar_sandbox(sandbox["diretorio"])

        # (e) validar_mudanca com módulo válido + teste unittest que passa.
        modulo = "def dobrar(x):\n    return x * 2\n"
        teste = (
            "import unittest\n"
            "from modulo import dobrar\n\n\n"
            "class TestDobrar(unittest.TestCase):\n"
            "    def test_dobrar(self):\n"
            "        self.assertEqual(dobrar(21), 42)\n"
        )
        r = validar_mudanca(
            arquivos_antes={"modulo.py": "def dobrar(x):\n    return x\n"},
            arquivos_depois={"modulo.py": modulo},
            testes=[teste],
        )
        _caso("validar_mudanca aprova módulo válido + teste que passa",
              r["ok"] is True and r["sintaxe_ok"] is True
              and r["testes"] is not None and r["testes"]["ok"] is True, str(r))

        r = validar_mudanca(
            arquivos_antes={},
            arquivos_depois={"modulo.py": "def dobrar(x):\n    return x *\n"},
            testes=None,
        )
        _caso("validar_mudanca rejeita módulo com sintaxe inválida",
              r["ok"] is False and r["sintaxe_ok"] is False, str(r))

    try:
        _rodar_casos()
    except Exception:
        _falharam += 1
        print("FAIL: exceção inesperada nos testes")
        traceback.print_exc()

    print(f"\n{_passaram} PASS, {_falharam} FAIL")
    sys.exit(0 if _falharam == 0 else 1)
