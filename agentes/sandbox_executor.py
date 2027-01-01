# v154 deploy conjunto Hefesto d80f4271: publicado junto com zeus_app_servidor.py+zeus_rota_codigo.py; /prova confere sha16 deste arquivo.
"""Zeus — execução e síntese de código em sandbox.

Módulo isolado e desacoplado: não importa nada de ``app.py`` nem de
``bot_telegram_loop.py`` e não depende de nenhum outro módulo
``agentes/``. Só stdlib.

O que faz
--------
1. ``validar_sintaxe`` — checa a sintaxe sem executar nada.
2. ``executar_codigo`` — roda o código numa sandbox e devolve
   ``{"stdout", "stderr", "exit_code", "modo", "ok"}``.
3. ``empacotar_modulo`` — monta o pacote de arquivos de um módulo novo
   para o fluxo de aprovação CONFIRMAR do Telegram. NUNCA escreve no
   repo, nunca aplica e nunca commita nada sozinho: só devolve o dict.

Duas vias de execução (a melhor disponível no host vence)
---------------------------------------------------------
- **Docker (``modo="docker"``)** — quando há Docker com daemon ativo:
  contêiner efêmero (``--rm``), sem rede (``--network none``), com
  limite de memória (``-m 256m``) e CPU (``--cpus 0.5``), limite de
  processos (``--pids-limit 64``), imagem ``python:3.11-slim``,
  workspace montado SÓ-LEITURA (``-v <dir>:/work:ro``) e código passado
  por arquivo nesse volume. NENHUMA variável de ambiente do host é
  repassada: o comando não usa ``-e`` nem ``--env`` — o contêiner nasce
  só com o ambiente mínimo da própria imagem. O contêiner recebe um
  nome único e, se o timeout estourar, é morto com ``docker kill``.
- **Subprocesso restrito (``modo="subprocesso"``)** — quando NÃO há
  Docker (é o caso do Streamlit Cloud e do bot-hosting.net): o código
  roda num processo filho, num diretório temporário próprio (apagado
  depois), com ``timeout``, ambiente VAZIO (``env={}`` + PATH mínimo —
  nenhuma secret do host chega ao filho), limites de recurso do Linux
  via ``resource`` (``RLIMIT_AS`` 512 MB, ``RLIMIT_CPU``, ``RLIMIT_FSIZE``
  16 MB, ``RLIMIT_NPROC`` 64, ``RLIMIT_CORE`` 0) e nova sessão
  (``start_new_session=True``) para matar o grupo inteiro no timeout.

  HONESTIDADE: essa via é MAIS FRACA que o Docker. Ela limita CPU,
  memória, disco e tempo, e esvazia o ambiente, mas NÃO isola o
  sistema de arquivos nem a rede por namespace: o processo filho roda
  com o mesmo usuário do processo pai e, em tese, pode ler arquivos
  que esse usuário pode ler e abrir conexões de rede. Mitigações
  aplicadas: diretório de trabalho temporário e próprio, ``cwd`` dentro
  dele, ambiente vazio, sem segredos no ambiente, limites de recurso
  e timeout com morte do grupo de processos. Mesmo assim, código
  arbitrário NÃO CONFIÁVEL só deve rodar aqui se vier de fonte
  confiável (o próprio Zeus / o Danilo) — para código de terceiros,
  exija Docker. Nunca execute código vindo de um usuário não
  autorizado sem a aprovação do fluxo CONFIRMAR.

Segredos
--------
Nenhum segredo neste módulo e nenhum segredo é repassado ao código
executado: nem via ambiente (vazio), nem via volume (só o código),
nem via argumento de linha de comando.

Uso pelo integrador (ver ``WIRING_A.md`` para o código exato)::

    from sandbox_executor import executar_codigo, empacotar_modulo
    resultado = executar_codigo(codigo, linguagem="python", timeout=30)
    # {"stdout": ..., "stderr": ..., "exit_code": 0, "modo": "docker", "ok": True}
"""

import ast
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

try:
    import resource as _resource
except Exception:  # Windows / ambientes sem o módulo resource
    _resource = None

__all__ = [
    "docker_disponivel",
    "empacotar_modulo",
    "executar_codigo",
    "validar_sintaxe",
]

IMAGEM_DOCKER = "python:3.11-slim"
MEMORIA_DOCKER = "256m"
CPUS_DOCKER = "0.5"

# Limites da via subprocesso (Linux, módulo resource). RLIMIT_AS é
# memória VIRTUAL (maior que RSS): 512 MB deixa o interpretador subir
# com folga e ainda barra alocação descontrolada; o Docker usa -m 256m
# de RSS via cgroup, que é outro medidor — os números não são iguais
# porque as métricas não são iguais.
_RLIMIT_AS_BYTES = 512 * 1024 * 1024
_RLIMIT_FSIZE_BYTES = 16 * 1024 * 1024
_RLIMIT_NPROC = 64

LINGUAGENS = {
    "python": {"ext": "py", "arquivo": "main.py"},
    "bash": {"ext": "sh", "arquivo": "script.sh"},
}

_NOME_MODULO_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


# ---------------------------------------------------------------------------
# Sintaxe (sem executar)
# ---------------------------------------------------------------------------

def validar_sintaxe(codigo, linguagem="python"):
    """Valida a sintaxe SEM executar. Devolve ``(ok, erro)``.

    - Python: ``ast.parse`` (equivalente a ``py_compile`` para fins de
      sintaxe, sem escrever ``__pycache__`` em disco).
    - Bash: ``bash -n`` num arquivo temporário (só checa, não executa).
    - Outra linguagem: ``(False, "linguagem não suportada: ...")``.

    ``erro`` é ``""`` quando ``ok`` é True; quando False, traz a
    mensagem com linha/coluna (Python) ou a saída do ``bash -n``.
    """
    linguagem = (linguagem or "").strip().lower()
    codigo = codigo or ""
    if linguagem == "python":
        try:
            ast.parse(codigo)
        except SyntaxError as exc:
            return False, "SyntaxError linha %s col %s: %s" % (
                exc.lineno, exc.offset, exc.msg)
        except ValueError as exc:
            return False, "ValueError: %s" % exc
        return True, ""
    if linguagem == "bash":
        if not shutil.which("bash"):
            return False, "bash não encontrado neste host"
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix="zeus_syntax_", suffix=".sh")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(codigo)
            proc = subprocess.run(
                ["bash", "-n", tmp],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0:
                return True, ""
            return False, (proc.stderr or proc.stdout or
                           "bash -n retornou %d" % proc.returncode).strip()
        except subprocess.TimeoutExpired:
            return False, "bash -n excedeu 10s"
        except Exception as exc:
            return False, "falha ao validar bash: %s" % exc
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    return False, "linguagem não suportada: %s (suportadas: python, bash)" % linguagem


# ---------------------------------------------------------------------------
# Docker
# ---------------------------------------------------------------------------

def docker_disponivel():
    """True se há binário ``docker`` E o daemon responde a ``docker info``.

    O ``docker info`` tem timeout curto (5 s): um daemon travado não
    pode segurar o chat. Qualquer falha (sem binário, daemon fora,
    timeout, saída diferente de zero) devolve False.
    """
    if not shutil.which("docker"):
        return False
    try:
        proc = subprocess.run(
            ["docker", "info"],
            capture_output=True, text=True, timeout=5,
        )
    except Exception:
        return False
    return proc.returncode == 0


def _comando_docker(nome_container, diretorio, linguagem):
    """Comando ``docker run`` da sandbox. Sem ``-e``/``--env``: nenhuma
    variável do host é repassada; o contêiner nasce só com o ambiente
    mínimo da imagem ``python:3.11-slim``."""
    if linguagem == "bash":
        executar = ["bash", "/work/script.sh"]
    else:
        executar = ["python", "/work/main.py"]
    return [
        "docker", "run", "--rm",
        "--name", nome_container,
        "--network", "none",
        "-m", MEMORIA_DOCKER,
        "--cpus", CPUS_DOCKER,
        "--pids-limit", "64",
        "-v", "%s:/work:ro" % diretorio,
        "-w", "/work",
        IMAGEM_DOCKER,
    ] + executar


def _executar_docker(codigo, linguagem, timeout):
    """Roda o código no Docker. Devolve o dict de resultado."""
    tmpdir = tempfile.mkdtemp(prefix="zeus_sandbox_")
    nome_container = "zeus-sbx-%s" % uuid.uuid4().hex[:12]
    try:
        caminho = os.path.join(tmpdir, LINGUAGENS[linguagem]["arquivo"])
        with open(caminho, "w", encoding="utf-8") as fh:
            fh.write(codigo)
        comando = _comando_docker(nome_container, tmpdir, linguagem)
        try:
            proc = subprocess.run(
                comando, capture_output=True, text=True, timeout=timeout,
            )
            return {
                "stdout": proc.stdout or "",
                "stderr": proc.stderr or "",
                "exit_code": proc.returncode,
                "modo": "docker",
                "ok": proc.returncode == 0,
            }
        except subprocess.TimeoutExpired as exc:
            # Mata o contêiner pelo nome: matar só o cliente `docker`
            # deixaria o contêiner rodando em segundo plano.
            try:
                subprocess.run(
                    ["docker", "kill", nome_container],
                    capture_output=True, text=True, timeout=5,
                )
            except Exception:
                pass
            return {
                "stdout": (exc.stdout or b"").decode("utf-8", "replace")
                          if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or ""),
                "stderr": "tempo esgotado (%ss); contêiner encerrado." % timeout,
                "exit_code": 124,
                "modo": "docker",
                "ok": False,
            }
    except Exception as exc:
        return {
            "stdout": "",
            "stderr": "falha ao executar no Docker: %s" % exc,
            "exit_code": 1,
            "modo": "docker",
            "ok": False,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Subprocesso restrito (sem Docker)
# ---------------------------------------------------------------------------

def _limites_subprocesso(timeout):
    """``preexec_fn`` do filho: limites de recurso do Linux.

    Só existe no Linux com o módulo ``resource``; noutros sistemas é
    ignorado silenciosamente (o timeout e o ambiente vazio continuam).
    """
    if _resource is None:
        return

    def _aplicar():
        try:
            _resource.setrlimit(_resource.RLIMIT_AS,
                                (_RLIMIT_AS_BYTES, _RLIMIT_AS_BYTES))
        except Exception:
            pass
        try:
            teto_cpu = int(timeout) + 10
            _resource.setrlimit(_resource.RLIMIT_CPU, (teto_cpu, teto_cpu))
        except Exception:
            pass
        try:
            _resource.setrlimit(_resource.RLIMIT_FSIZE,
                                (_RLIMIT_FSIZE_BYTES, _RLIMIT_FSIZE_BYTES))
        except Exception:
            pass
        try:
            _resource.setrlimit(_resource.RLIMIT_NPROC,
                                (_RLIMIT_NPROC, _RLIMIT_NPROC))
        except Exception:
            pass
        try:
            _resource.setrlimit(_resource.RLIMIT_CORE, (0, 0))
        except Exception:
            pass

    return _aplicar


def _executar_subprocesso(codigo, linguagem, timeout):
    """Roda o código num processo filho restrito. Devolve o dict."""
    tmpdir = tempfile.mkdtemp(prefix="zeus_sandbox_")
    try:
        caminho = os.path.join(tmpdir, LINGUAGENS[linguagem]["arquivo"])
        with open(caminho, "w", encoding="utf-8") as fh:
            fh.write(codigo)
        if linguagem == "bash":
            comando = ["bash", caminho]
        else:
            comando = [sys.executable, caminho]
        # Ambiente VAZIO + PATH mínimo: nenhuma secret do host chega
        # ao filho (nem por acidente, via os.environ herdado).
        ambiente = {"PATH": "/usr/bin:/bin"}
        proc = subprocess.Popen(
            comando,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=tmpdir,
            env=ambiente,
            start_new_session=True,
            preexec_fn=_limites_subprocesso(timeout),
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Mata o GRUPO inteiro (o filho pode ter gerado netos).
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            stdout, stderr = proc.communicate()
            return {
                "stdout": stdout or "",
                "stderr": "tempo esgotado (%ss); processo encerrado." % timeout,
                "exit_code": 124,
                "modo": "subprocesso",
                "ok": False,
            }
        return {
            "stdout": stdout or "",
            "stderr": stderr or "",
            "exit_code": proc.returncode,
            "modo": "subprocesso",
            "ok": proc.returncode == 0,
        }
    except Exception as exc:
        return {
            "stdout": "",
            "stderr": "falha ao executar em subprocesso: %s" % exc,
            "exit_code": 1,
            "modo": "subprocesso",
            "ok": False,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Entrada principal
# ---------------------------------------------------------------------------

def executar_codigo(codigo, linguagem="python", timeout=30, usar_docker=None):
    """Executa ``codigo`` na sandbox e devolve o dict de resultado::

        {"stdout": str, "stderr": str, "exit_code": int,
         "modo": "docker" | "subprocesso", "ok": bool}

    - ``linguagem``: ``"python"`` ou ``"bash"``.
    - ``timeout``: segundos (padrão 30). Estouro devolve ``exit_code``
      124 e ``ok`` False.
    - ``usar_docker``: None (padrão) = Docker se disponível, senão
      subprocesso; True = exige Docker (sem Docker, devolve erro sem
      executar); False = sempre subprocesso.
    - Erro de sintaxe: não executa nada; devolve ``ok`` False,
      ``exit_code`` 2, o erro em ``stderr`` e ``modo`` com a via que
      seria usada (o contrato de chaves é sempre o mesmo).
    - Linguagem não suportada: ``ok`` False, ``exit_code`` 2.
    """
    linguagem = (linguagem or "").strip().lower()
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = 30
    if timeout <= 0:
        timeout = 30
    if linguagem not in LINGUAGENS:
        return {
            "stdout": "",
            "stderr": "linguagem não suportada: %s (suportadas: python, bash)" % linguagem,
            "exit_code": 2,
            "modo": "subprocesso",
            "ok": False,
        }
    if usar_docker is True:
        modo = "docker"
    elif usar_docker is False:
        modo = "subprocesso"
    else:
        modo = "docker" if docker_disponivel() else "subprocesso"
    ok, erro = validar_sintaxe(codigo, linguagem)
    if not ok:
        return {
            "stdout": "",
            "stderr": erro,
            "exit_code": 2,
            "modo": modo,
            "ok": False,
        }
    if modo == "docker":
        if not docker_disponivel():
            return {
                "stdout": "",
                "stderr": "Docker exigido (usar_docker=True) mas indisponível "
                          "neste host (sem binário ou daemon fora do ar).",
                "exit_code": 1,
                "modo": "docker",
                "ok": False,
            }
        return _executar_docker(codigo, linguagem, timeout)
    return _executar_subprocesso(codigo, linguagem, timeout)


# ---------------------------------------------------------------------------
# Empacotamento para o fluxo CONFIRMAR
# ---------------------------------------------------------------------------

def empacotar_modulo(nome, codigo, resumo, linguagem="python"):
    """Monta o pacote de um módulo novo para o fluxo CONFIRMAR.

    Devolve::

        {"nome": ..., "linguagem": ..., "arquivos": {"agentes/<nome>.py": codigo},
         "diff_resumo": ..., "linhas": N, "sha256": "..."}

    - ``nome`` precisa ser um identificador Python válido (sem ponto,
      barra, espaço ou ``..``): qualquer outra coisa levanta
      ``ValueError`` — o pacote nunca pode escrever fora de ``agentes/``.
    - O código é validado com ``validar_sintaxe`` antes de empacotar:
      sintaxe inválida levanta ``ValueError`` com o erro.
    - ``resumo`` (obrigatório, não vazio) vai para o ``diff_resumo``
      junto com contagem de linhas e SHA256, para o Danilo decidir no
      Telegram com informação suficiente.
    - NÃO escreve no repo, NÃO aplica, NÃO commita: só devolve o dict.
      A aplicação continua sendo do fluxo CONFIRMAR existente.
    """
    nome = (nome or "").strip()
    linguagem = (linguagem or "").strip().lower()
    if linguagem not in LINGUAGENS:
        raise ValueError("linguagem não suportada: %s" % linguagem)
    if not _NOME_MODULO_RE.match(nome):
        raise ValueError(
            "nome de módulo inválido: %r (use só letras, números e _; "
            "começando por letra ou _)" % nome)
    resumo = (resumo or "").strip()
    if not resumo:
        raise ValueError("resumo obrigatório: descreva o que o módulo faz")
    ok, erro = validar_sintaxe(codigo, linguagem)
    if not ok:
        raise ValueError("código com erro de sintaxe: %s" % erro)
    ext = LINGUAGENS[linguagem]["ext"]
    caminho = "agentes/%s.%s" % (nome, ext)
    corpo = codigo or ""
    linhas = corpo.count("\n") if corpo.endswith("\n") else corpo.count("\n") + 1
    if not corpo.strip():
        linhas = 0
    sha = hashlib.sha256((codigo or "").encode("utf-8")).hexdigest()
    diff_resumo = (
        "%s\n\nArquivo: %s (%d linhas, sha256 %s)"
        % (resumo, caminho, linhas, sha)
    )
    return {
        "nome": nome,
        "linguagem": linguagem,
        "arquivos": {caminho: codigo},
        "diff_resumo": diff_resumo,
        "linhas": linhas,
        "sha256": sha,
    }


# ---------------------------------------------------------------------------
# Testes próprios (``python3 sandbox_executor.py``). Docker é mockado
# (subprocess mockado); a via subprocesso roda de verdade, com código
# inofensivo, ambiente vazio e timeout curto.
# ---------------------------------------------------------------------------

def _testes():
    orig_run = subprocess.run
    orig_which = shutil.which

    def restaurar():
        subprocess.run = orig_run
        shutil.which = orig_which

    def t_validar_python_ok():
        assert validar_sintaxe("x = 1\nprint(x)\n") == (True, "")

    def t_validar_python_erro():
        ok, erro = validar_sintaxe("def quebrou(:\n")
        assert ok is False and "linha" in erro, erro

    def t_validar_bash_ok():
        ok, erro = validar_sintaxe("echo oi\n", linguagem="bash")
        assert (ok, erro) == (True, ""), (ok, erro)

    def t_validar_bash_erro():
        ok, erro = validar_sintaxe("if [ ; then\n", linguagem="bash")
        assert ok is False and erro, erro

    def t_validar_linguagem_desconhecida():
        ok, erro = validar_sintaxe("x", linguagem="ruby")
        assert ok is False and "não suportada" in erro

    def t_docker_disponivel_ok():
        restaurar()
        chamadas = []

        def fake_run(cmd, **kw):
            chamadas.append(cmd)
            class R:  # noqa: D401 - fake mínimo de CompletedProcess
                returncode = 0
                stdout = ""
                stderr = ""
            return R()

        subprocess.run = fake_run
        shutil.which = lambda c: "/usr/bin/docker" if c == "docker" else None
        assert docker_disponivel() is True
        assert chamadas == [["docker", "info"]]

    def t_docker_disponivel_sem_binario():
        restaurar()
        shutil.which = lambda c: None
        assert docker_disponivel() is False

    def t_docker_disponivel_daemon_fora():
        restaurar()

        def fake_run(cmd, **kw):
            class R:
                returncode = 1
                stdout = ""
                stderr = "Cannot connect to the Docker daemon"
            return R()

        subprocess.run = fake_run
        shutil.which = lambda c: "/usr/bin/docker"
        assert docker_disponivel() is False

    def t_executar_subprocesso_ok():
        restaurar()
        res = executar_codigo("print('oi zeus')", timeout=10, usar_docker=False)
        assert res == {"stdout": "oi zeus\n", "stderr": "",
                       "exit_code": 0, "modo": "subprocesso", "ok": True}, res

    def t_executar_subprocesso_saida_erro():
        restaurar()
        res = executar_codigo("import sys; sys.exit(3)", timeout=10, usar_docker=False)
        assert res["exit_code"] == 3 and res["ok"] is False
        assert res["modo"] == "subprocesso"

    def t_executar_subprocesso_timeout():
        restaurar()
        res = executar_codigo("import time; time.sleep(30)", timeout=1, usar_docker=False)
        assert res["exit_code"] == 124 and res["ok"] is False, res
        assert "tempo esgotado" in res["stderr"]

    def t_executar_subprocesso_sintaxe_nao_roda():
        restaurar()
        res = executar_codigo("print('nunca", timeout=10, usar_docker=False)
        assert res["ok"] is False and res["exit_code"] == 2
        assert "SyntaxError" in res["stderr"], res

    def t_executar_subprocesso_sem_segredo_no_ambiente():
        restaurar()
        os.environ["ZEUS_SEGREDO_TESTE"] = "nao-pode-vazar-123"
        try:
            codigo = ("import os; print('tem_segredo' "
                      "if 'ZEUS_SEGREDO_TESTE' in os.environ else 'limpo')")
            res = executar_codigo(codigo, timeout=10, usar_docker=False)
            assert res["stdout"].strip() == "limpo", res
        finally:
            del os.environ["ZEUS_SEGREDO_TESTE"]

    def t_executar_bash_subprocesso():
        restaurar()
        res = executar_codigo("echo bash-ok", linguagem="bash", timeout=10,
                              usar_docker=False)
        assert res["ok"] is True and res["stdout"].strip() == "bash-ok", res

    def t_executar_docker_mockado():
        restaurar()
        vistos = []

        def fake_run(cmd, **kw):
            vistos.append(list(cmd))
            class R:
                returncode = 0
                stdout = "docker-ok\n"
                stderr = ""
            return R()

        subprocess.run = fake_run
        shutil.which = lambda c: "/usr/bin/docker" if c == "docker" else None
        # docker_disponivel() e a execução usam subprocess.run: o fake
        # responde 0 a tudo; o teste valida o COMANDO montado.
        res = executar_codigo("print('x')", timeout=10, usar_docker=True)
        assert res["ok"] is True and res["stdout"] == "docker-ok\n", res
        assert res["modo"] == "docker"
        run = [c for c in vistos if c[:2] == ["docker", "run"]][0]
        assert "--rm" in run and "--network" in run and "none" in run
        assert "-m" in run and "256m" in run
        assert "--cpus" in run and "0.5" in run
        assert "python:3.11-slim" in run
        assert any(a.endswith(":/work:ro") for a in run), run
        assert "-e" not in run and "--env" not in run, run

    def t_executar_docker_exigido_mas_ausente():
        restaurar()
        shutil.which = lambda c: None
        res = executar_codigo("print('x')", timeout=10, usar_docker=True)
        assert res["ok"] is False and res["modo"] == "docker", res
        assert "indisponível" in res["stderr"]

    def t_empacotar_ok():
        restaurar()
        codigo = "def oi():\n    return 1\n"
        pacote = empacotar_modulo("meu_modulo", codigo, "Módulo de teste.")
        assert pacote["arquivos"] == {"agentes/meu_modulo.py": codigo}
        assert pacote["nome"] == "meu_modulo"
        assert "Módulo de teste." in pacote["diff_resumo"]
        assert "agentes/meu_modulo.py" in pacote["diff_resumo"]
        assert pacote["linhas"] == 2
        assert pacote["sha256"] == hashlib.sha256(codigo.encode()).hexdigest()

    def t_empacotar_nome_invalido():
        restaurar()
        for nome in ("../fora", "com-ponto.py", "com espaço", "", "1abc"):
            try:
                empacotar_modulo(nome, "x = 1\n", "r")
            except ValueError:
                continue
            raise AssertionError("nome %r deveria ser rejeitado" % nome)

    def t_empacotar_sintaxe_invalida():
        restaurar()
        try:
            empacotar_modulo("ok_nome", "def quebrou(:\n", "r")
        except ValueError as exc:
            assert "sintaxe" in str(exc), exc
            return
        raise AssertionError("sintaxe inválida deveria levantar ValueError")

    def t_empacotar_sem_resumo():
        restaurar()
        try:
            empacotar_modulo("ok_nome", "x = 1\n", "   ")
        except ValueError:
            return
        raise AssertionError("resumo vazio deveria levantar ValueError")

    return [
        ("validar_python_ok", t_validar_python_ok),
        ("validar_python_erro", t_validar_python_erro),
        ("validar_bash_ok", t_validar_bash_ok),
        ("validar_bash_erro", t_validar_bash_erro),
        ("validar_linguagem_desconhecida", t_validar_linguagem_desconhecida),
        ("docker_disponivel_ok", t_docker_disponivel_ok),
        ("docker_disponivel_sem_binario", t_docker_disponivel_sem_binario),
        ("docker_disponivel_daemon_fora", t_docker_disponivel_daemon_fora),
        ("executar_subprocesso_ok", t_executar_subprocesso_ok),
        ("executar_subprocesso_saida_erro", t_executar_subprocesso_saida_erro),
        ("executar_subprocesso_timeout", t_executar_subprocesso_timeout),
        ("executar_subprocesso_sintaxe_nao_roda", t_executar_subprocesso_sintaxe_nao_roda),
        ("executar_subprocesso_sem_segredo_no_ambiente", t_executar_subprocesso_sem_segredo_no_ambiente),
        ("executar_bash_subprocesso", t_executar_bash_subprocesso),
        ("executar_docker_mockado", t_executar_docker_mockado),
        ("executar_docker_exigido_mas_ausente", t_executar_docker_exigido_mas_ausente),
        ("empacotar_ok", t_empacotar_ok),
        ("empacotar_nome_invalido", t_empacotar_nome_invalido),
        ("empacotar_sintaxe_invalida", t_empacotar_sintaxe_invalida),
        ("empacotar_sem_resumo", t_empacotar_sem_resumo),
    ]


if __name__ == "__main__":
    _passes = 0
    _falhas = []
    for _nome, _fn in _testes():
        try:
            _fn()
            _passes += 1
            print("PASS %s" % _nome)
        except Exception as exc:  # noqa: BLE001 - teste relata e segue
            _falhas.append(_nome)
            print("FAIL %s: %s" % (_nome, exc))
    print("sandbox_executor: %d/%d PASS%s"
          % (_passes, _passes + len(_falhas),
             ("; FALHAS: " + ", ".join(_falhas)) if _falhas else ""))
    raise SystemExit(1 if _falhas else 0)
