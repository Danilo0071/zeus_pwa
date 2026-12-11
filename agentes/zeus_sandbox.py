# -*- coding: utf-8 -*-
"""zeus_sandbox -- execucao isolada de codigo em Docker (item 5 do mapa).

ESPECIFICACAO + CODIGO PRONTO, nao uma promessa de que o host atual
suporta. O bot do Zeus roda no bot-hosting.net (um conteiner, em
Helsinque): Docker-dentro-de-Docker provavelmente NAO existe la, e
este modulo foi desenhado para FALHAR FECHADO nesse caso -- recusar
a execucao, registrar a recusa na auditoria e explicar o motivo.
Nada aqui promete que o host atual roda Docker.

Regras que este modulo NAO negocia (fail-closed em todas):

  1. NUNCA executar codigo baixado da internet. A origem
     ``baixado_internet`` e rejeitada pelo portao mesmo que alguem
     marque as duas aprovacoes. Baixar pode; executar, nao.
  2. So roda codigo com aprovacao EXPLICITA de Danilo E da Muse,
     registrada antes da execucao (``registrar_aprovacao``).
     Sem as duas, o portao recusa -- sem excecao, sem atalho.
  3. Sem Docker disponivel, nao ha execucao. Nao existe fallback
     para rodar no host (``subprocess`` direto, ``eval`` ou
     ``exec``): a ausencia do Docker e recusa, nao degradacao.
  4. Isolamento fixo, nao configuravel por quem pede a execucao:
     sem rede, filesystem so-leitura exceto o diretorio de
     trabalho, sem privilegios, sem novos privilegios, usuario
     ``nobody``, limites de CPU/memoria/processos e timeout.
  5. Toda tentativa -- permitida, recusada ou com erro -- deixa
     uma linha na auditoria (JSONL, so hash do codigo, nunca o
     conteudo). Se a auditoria nao puder ser gravada ANTES de
     rodar, a execucao e recusada.

Este modulo e DORMENTE por desenho: nada no bot ou no app o chama
ainda. Ligar a execucao a qualquer fluxo do Zeus e um passo
separado, que exige aprovacao propria (Danilo + Muse) e teste ao
vivo no host real. So stdlib; nenhuma dependencia nova.

Uso (quando ligado, com portao):

    aprovacao = registrar_aprovacao(
        codigo, origem="local",
        aprovado_por_danilo=True, aprovado_por_muse=True,
        descricao="trecho revisado por Danilo + Muse em ...")
    resultado = executar_codigo_sandbox(
        codigo, aprovacao, diretorio_auditoria="dados/auditoria_sandbox")
    if not resultado.executado:
        print("recusado:", resultado.motivo)
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field

__all__ = [
    "Aprovacao",
    "ResultadoSandbox",
    "registrar_aprovacao",
    "executar_codigo_sandbox",
    "montar_comando_docker",
    "docker_disponivel",
    "verificar_suporte_host",
    "auditar",
    "ORIGEM_LOCAL",
    "ORIGEM_BAIXADO_INTERNET",
    "ORIGEM_DESCONHECIDA",
    "IMAGENS_PERMITIDAS",
    "LIMITE_TAMANHO_CODIGO_BYTES",
    "TIMEOUT_MIN_S",
    "TIMEOUT_MAX_S",
    "HOST_ATUAL_DESCRICAO",
]

# ---------------------------------------------------------------------------
# Constantes do isolamento (fixas; quem pede a execucao nao as altera)
# ---------------------------------------------------------------------------

#: Unica imagem permitida na v1. Trocar a imagem exige mudar o codigo
#: e aprovar de novo -- nao e parametro livre de quem chama.
IMAGENS_PERMITIDAS = frozenset({"python:3.12-slim"})

#: Diretorio de trabalho DENTRO do conteiner (o unico gravavel).
DIRETORIO_TRABALHO_CONTEINER = "/trabalho"

#: Nome do arquivo com o codigo, dentro do diretorio de trabalho.
NOME_ARQUIVO_CODIGO = "codigo.py"

#: Limites de recursos do conteiner.
LIMITE_CPUS = "0.5"
LIMITE_MEMORIA = "256m"
LIMITE_MEMORIA_SWAP = "256m"  # igual a memoria: sem swap extra
LIMITE_PROCESSOS = "64"
LIMITE_TMPFS_TMP = "64m"

#: Limites do pedido.
LIMITE_TAMANHO_CODIGO_BYTES = 64 * 1024  # 64 KiB
LIMITE_SAIDA_CHARS = 8192
TIMEOUT_PADRAO_S = 30
TIMEOUT_MIN_S = 1
TIMEOUT_MAX_S = 120

#: Linguagem suportada na v1 (o conteiner roda ``python codigo.py``).
LINGUAGEM = "python"

# ---------------------------------------------------------------------------
# Origens do codigo -- o portao decide por elas
# ---------------------------------------------------------------------------

ORIGEM_LOCAL = "local"
ORIGEM_BAIXADO_INTERNET = "baixado_internet"
ORIGEM_DESCONHECIDA = "desconhecida"
ORIGENS_VALIDAS = frozenset(
    {ORIGEM_LOCAL, ORIGEM_BAIXADO_INTERNET, ORIGEM_DESCONHECIDA}
)

# ---------------------------------------------------------------------------
# Limite honesto do host atual
# ---------------------------------------------------------------------------

HOST_ATUAL_DESCRICAO = (
    "bot-hosting.net (conteiner, Helsinque) -- hospedagem atual do bot "
    "do Zeus"
)

HOST_ATUAL_LIMITE = (
    "O host atual e um conteiner alugado e provavelmente NAO oferece "
    "Docker-dentro-de-Docker (sem socket /var/run/docker.sock e sem "
    "privilegio para rodar o daemon). Este modulo NAO promete que a "
    "execucao funciona la: quando o Docker nao esta disponivel, a "
    "execucao e recusada (fail-closed) e a recusa e auditada. Para "
    "rodar codigo de verdade um dia, o Zeus precisaria de um host "
    "com Docker (VPS propria ou servico com Docker) -- essa mudanca "
    "de hospedagem NAO faz parte deste pacote."
)


def verificar_suporte_host():
    """Devolve a avaliacao honesta do host atual (sem prometer nada).

    Nao tenta detectar Docker aqui: a deteccao real acontece em
    ``docker_disponivel`` no momento da execucao. Esta funcao so
    documenta o limite conhecido para quem for ligar o sandbox.
    """
    return {
        "host": HOST_ATUAL_DESCRICAO,
        "suportado": False,
        "motivo": HOST_ATUAL_LIMITE,
        "acao_necessaria": (
            "Hospedar o executor em um host com Docker antes de "
            "ligar a execucao; ate la, toda tentativa e recusada."
        ),
    }


# ---------------------------------------------------------------------------
# Aprovacao (o portao)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Aprovacao:
    """Registro explicito de aprovacao para UM codigo (por hash).

    O hash amarra a aprovacao ao conteudo exato: mudar um byte do
    codigo invalida a aprovacao (o hash nao bate mais).
    """

    codigo_sha256: str
    origem: str
    aprovado_por_danilo: bool
    aprovado_por_muse: bool
    descricao: str = ""
    registrado_em: str = ""


def _sha256_texto(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def registrar_aprovacao(codigo, origem, aprovado_por_danilo,
                        aprovado_por_muse, descricao=""):
    """Cria o registro de aprovacao de um codigo.

    Registrar NAO e aprovar: o registro so vale quando as duas
    flags sao True e a origem e ``local`` -- o portao verifica isso
    em ``executar_codigo_sandbox``. ``origem`` invalida levanta
    ``ValueError`` (falha na hora de registrar, nao na execucao).
    """
    if origem not in ORIGENS_VALIDAS:
        raise ValueError("origem invalida: %r" % (origem,))
    return Aprovacao(
        codigo_sha256=_sha256_texto(codigo),
        origem=origem,
        aprovado_por_danilo=bool(aprovado_por_danilo),
        aprovado_por_muse=bool(aprovado_por_muse),
        descricao=descricao or "",
        registrado_em=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )


def _portao(codigo_sha256, aprovacao):
    """O portao. Devolve (permitido, motivo).

    Ordem rigida: origem proibida primeiro (nem com as duas
    aprovacoes o codigo baixado passa), depois origem desconhecida,
    depois as aprovacoes. Nada aqui tem excecao.
    """
    if aprovacao is None:
        return False, "sem_aprovacao"
    if aprovacao.codigo_sha256 != codigo_sha256:
        return False, "aprovacao_nao_corresponde_ao_codigo"
    if aprovacao.origem == ORIGEM_BAIXADO_INTERNET:
        return False, "codigo_baixado"
    if aprovacao.origem != ORIGEM_LOCAL:
        return False, "origem_desconhecida"
    if not aprovacao.aprovado_por_danilo:
        return False, "aprovacao_danilo_faltando"
    if not aprovacao.aprovado_por_muse:
        return False, "aprovacao_muse_faltando"
    return True, "aprovado"


# ---------------------------------------------------------------------------
# Auditoria (JSONL; hash do codigo, nunca o conteudo)
# ---------------------------------------------------------------------------


def auditar(diretorio_auditoria, evento):
    """Acrescenta UMA linha JSON a ``sandbox.jsonl``. Devolve True/False.

    ``evento`` nunca deve conter o codigo -- so o hash, a decisao e
    o motivo. False significa que a auditoria falhou (disco cheio,
    diretorio sem escrita): quem chama decide falhar fechado.
    """
    if not diretorio_auditoria:
        return False
    try:
        os.makedirs(diretorio_auditoria, exist_ok=True)
        caminho = os.path.join(diretorio_auditoria, "sandbox.jsonl")
        linha = dict(evento)
        linha.setdefault(
            "ts", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        with open(caminho, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")
        return True
    except (OSError, ValueError, TypeError):
        return False


def _evento_base(codigo_sha256, aprovacao, decisao, motivo, **extra):
    evento = {
        "evento": "tentativa_execucao_sandbox",
        "codigo_sha256": codigo_sha256,
        "origem": aprovacao.origem if aprovacao is not None else None,
        "aprovado_por_danilo": (
            aprovacao.aprovado_por_danilo if aprovacao is not None
            else False),
        "aprovado_por_muse": (
            aprovacao.aprovado_por_muse if aprovacao is not None else False),
        "decisao": decisao,
        "motivo": motivo,
    }
    evento.update(extra)
    return evento


# ---------------------------------------------------------------------------
# Docker: disponibilidade (fail-closed) e comando de isolamento
# ---------------------------------------------------------------------------


def _executar_runner(runner, argv, timeout):
    """Roda ``argv`` pelo runner (default: subprocess.run real)."""
    if runner is None:
        return subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout,
            stdin=subprocess.DEVNULL)
    return runner(argv, timeout)


def docker_disponivel(runner=None):
    """True so se ``docker info`` responder com sucesso.

    Qualquer falha -- binario ausente, daemon fora do ar, timeout,
    saida diferente de zero -- e False. Nao ha meio-termo.
    """
    try:
        resultado = _executar_runner(runner, ["docker", "info"], 10)
    except (OSError, subprocess.SubprocessError):
        return False
    except Exception:  # noqa: BLE001 -- fail-closed para qualquer erro
        return False
    return getattr(resultado, "returncode", 1) == 0


def montar_comando_docker(diretorio_trabalho_host, imagem):
    """Monta o ``docker run`` com TODAS as flags de isolamento.

    ``diretorio_trabalho_host`` e o unico diretorio do host visivel
    dentro do conteiner, montado em ``/trabalho`` (leitura+escrita).
    Nada mais do host e montado; nenhuma variavel de ambiente e
    passada (segredos nunca entram no conteiner); nenhum comando
    passa por shell (lista, nao string).

    Flags (todas obrigatorias; faltar uma e bug, coberto por teste):

      --rm                  conteiner some ao terminar
      --network none        sem rede nenhuma
      --read-only           filesystem raiz so-leitura
      --tmpfs /tmp:...      /tmp gravavel, sem execucao, 64 MB
      --cap-drop ALL        sem capabilities Linux
      --security-opt no-new-privileges
      --user 65534:65534    roda como nobody, nunca como root
      --cpus 0.5 / --memory 256m / --memory-swap 256m
      --pids-limit 64       sem fork-bomb
    """
    if imagem not in IMAGENS_PERMITIDAS:
        raise ValueError("imagem nao permitida: %r" % (imagem,))
    return [
        "docker", "run", "--rm",
        "--network", "none",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=%s" % LIMITE_TMPFS_TMP,
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--cpus", LIMITE_CPUS,
        "--memory", LIMITE_MEMORIA,
        "--memory-swap", LIMITE_MEMORIA_SWAP,
        "--pids-limit", LIMITE_PROCESSOS,
        "-v", "%s:%s:rw" % (diretorio_trabalho_host,
                            DIRETORIO_TRABALHO_CONTEINER),
        "-w", DIRETORIO_TRABALHO_CONTEINER,
        imagem,
        "python", "%s/%s" % (DIRETORIO_TRABALHO_CONTEINER,
                             NOME_ARQUIVO_CODIGO),
    ]


# ---------------------------------------------------------------------------
# Execucao (portao -> auditoria -> Docker -> auditoria)
# ---------------------------------------------------------------------------


@dataclass
class ResultadoSandbox:
    """Resultado de UMA tentativa (permitida ou recusada)."""

    permitido: bool
    executado: bool
    motivo: str
    codigo_sha256: str
    saida: str = ""
    erro: str = ""
    duracao_s: float = 0.0
    codigo_saida: object = None
    comando: list = field(default_factory=list)


def executar_codigo_sandbox(codigo, aprovacao, imagem="python:3.12-slim",
                            timeout_s=TIMEOUT_PADRAO_S,
                            diretorio_auditoria=None, runner=None):
    """Executa ``codigo`` no sandbox, se (e somente se) o portao deixar.

    Ordem: portao -> tamanho/timeout/imagem -> Docker disponivel
    (fail-closed) -> auditoria do "permitido" (fail-closed se nao
    gravar) -> Docker -> auditoria do fim. Recusas tambem sao
    auditadas (melhor esforco: a recusa vale mesmo se a auditoria
    falhar; a EXECUCAO nao vale sem auditoria).

    ``runner`` e injetavel para testes (recebe ``(argv, timeout)`` e
    devolve algo com ``returncode``/``stdout``/``stderr``). Sem ele,
    usa ``subprocess.run`` de verdade. Nunca usa shell.
    """
    inicio = time.monotonic()
    codigo_sha256 = _sha256_texto(codigo if codigo is not None else "")

    def recusar(motivo, auditoria_obrigatoria=False):
        if diretorio_auditoria:
            auditar(diretorio_auditoria, _evento_base(
                codigo_sha256, aprovacao, "recusado", motivo))
        return ResultadoSandbox(
            permitido=False, executado=False, motivo=motivo,
            codigo_sha256=codigo_sha256,
            duracao_s=time.monotonic() - inicio)

    # 1. Portao (origem + aprovacoes + hash). Sem aprovacao, nem olha
    #    para o Docker.
    if not isinstance(codigo, str) or not codigo.strip():
        return recusar("codigo_vazio")
    permitido, motivo = _portao(codigo_sha256, aprovacao)
    if not permitido:
        return recusar(motivo)

    # 2. Limites do pedido (antes de tocar no Docker).
    if len(codigo.encode("utf-8")) > LIMITE_TAMANHO_CODIGO_BYTES:
        return recusar("codigo_muito_grande")
    if imagem not in IMAGENS_PERMITIDAS:
        return recusar("imagem_nao_permitida")
    if not isinstance(timeout_s, (int, float)) or not (
            TIMEOUT_MIN_S <= timeout_s <= TIMEOUT_MAX_S):
        return recusar("timeout_invalido")

    # 3. Docker disponivel? Nao -> fail-closed (nunca roda no host).
    if not docker_disponivel(runner=runner):
        return recusar("docker_indisponivel")

    # 4. Auditoria do "permitido" ANTES de rodar. Se nao gravar, nao
    #    roda: execucao sem rastro e pior que recusa.
    if diretorio_auditoria:
        ok = auditar(diretorio_auditoria, _evento_base(
            codigo_sha256, aprovacao, "permitido", "aprovado"))
        if not ok:
            return recusar("auditoria_falhou")
    else:
        return recusar("auditoria_falhou")

    # 5. Rodar isolado. O diretorio temporario some sempre (finally).
    diretorio_trabalho = tempfile.mkdtemp(prefix="zeus_sandbox_")
    try:
        caminho_codigo = os.path.join(
            diretorio_trabalho, NOME_ARQUIVO_CODIGO)
        with open(caminho_codigo, "w", encoding="utf-8") as fh:
            fh.write(codigo)
        comando = montar_comando_docker(diretorio_trabalho, imagem)
        try:
            resultado = _executar_runner(runner, comando, timeout_s)
        except subprocess.TimeoutExpired:
            if diretorio_auditoria:
                auditar(diretorio_auditoria, _evento_base(
                    codigo_sha256, aprovacao, "erro", "tempo_esgotado",
                    duracao_s=round(time.monotonic() - inicio, 3)))
            return ResultadoSandbox(
                permitido=True, executado=False,
                motivo="tempo_esgotado", codigo_sha256=codigo_sha256,
                erro="timeout de %ss estourado; conteiner descartado "
                     "(--rm)" % (timeout_s,),
                duracao_s=time.monotonic() - inicio, comando=comando)
        saida = (getattr(resultado, "stdout", "") or "")[:LIMITE_SAIDA_CHARS]
        erro = (getattr(resultado, "stderr", "") or "")[:LIMITE_SAIDA_CHARS]
        codigo_saida = getattr(resultado, "returncode", None)
        duracao = time.monotonic() - inicio
        if diretorio_auditoria:
            auditar(diretorio_auditoria, _evento_base(
                codigo_sha256, aprovacao, "executado",
                "ok" if codigo_saida == 0 else "saida_nao_zero",
                duracao_s=round(duracao, 3),
                codigo_saida=codigo_saida))
        return ResultadoSandbox(
            permitido=True, executado=True,
            motivo="ok" if codigo_saida == 0 else "saida_nao_zero",
            codigo_sha256=codigo_sha256, saida=saida, erro=erro,
            duracao_s=duracao, codigo_saida=codigo_saida,
            comando=comando)
    finally:
        shutil.rmtree(diretorio_trabalho, ignore_errors=True)
