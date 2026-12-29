"""Autoconserto do Zeus: erro real -> diagnostico -> patch -> teste -> gate.

Elo que faltava (auditoria Hefesto 29/12): zeus_cerebro_cura so registra
falha/rollback e AutonomiaGitHub so recebe arquivos prontos; ninguem
ligava traceback a geracao de patch nem rodava teste executavel antes
da proposta (propor() so faz teste estatico). Este modulo liga:

  traceback + fonte -> diagnosticar() -> llm(prompt)->fonte corrigida
  -> validar (sintaxe/diff/cerca) -> teste antes/depois em subprocesso
  isolado -> SO com teste depois verde chama autonomia.propor()
  (branch zeus/proposta-* + PR rascunho). NUNCA mergeia: merge segue
  no gate CONFIRMAR/APROVADO + ZEUS_GH_MODO=completo de decidir().

Cercas: caminho de trade/segredo/app.py completo recusado aqui
(fail-closed); llm injetado pelo chamador (producao: Nemotron 3 Ultra
via cadeia NVIDIA; sem chave, chamador nao injeta e nada roda).
"""
from __future__ import annotations

import ast
import difflib
import os
import re
import subprocess
import sys
import tempfile

_RECUSAR = re.compile(
    r"(^|/)(app\.py|bot_telegram.*\.py)$|trade|plano_exec|vigia|ponte_muse"
    r"|segredo|token|secret", re.IGNORECASE)
_RE_FRAME = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
_RE_EXC = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Warning)):\s*(.*)$",
                     re.MULTILINE)


def diagnosticar(traceback_texto: str, fontes: dict) -> dict:
    """Causa estruturada a partir do traceback + fonte conhecida."""
    frames = _RE_FRAME.findall(traceback_texto or "")
    exc = _RE_EXC.findall(traceback_texto or "")
    tipo, mensagem = exc[-1] if exc else ("Desconhecido", "")
    # Ultimo frame cujo arquivo esta nas fontes = ponto do conserto.
    alvo = None
    for caminho, linha, funcao in reversed(frames):
        for conhecido in fontes:
            if caminho.endswith(conhecido) or conhecido.endswith(caminho):
                alvo = (conhecido, int(linha), funcao)
                break
        if alvo:
            break
    if not alvo:
        return {"ok": False, "erro": "traceback sem frame em fonte conhecida",
                "tipo": tipo, "mensagem": mensagem}
    caminho, linha, funcao = alvo
    linhas = fontes[caminho].splitlines()
    trecho = "\n".join(
        "%d: %s" % (i + 1, linhas[i])
        for i in range(max(0, linha - 3), min(len(linhas), linha + 2)))
    return {"ok": True, "tipo": tipo, "mensagem": mensagem,
            "arquivo": caminho, "linha": linha, "funcao": funcao,
            "trecho": trecho,
            "causa": "%s em %s:%d (%s): %s" % (tipo, caminho, linha,
                                               funcao, mensagem)}


def _validar_patch(caminho: str, antes: str, depois: str) -> list:
    erros = []
    if _RECUSAR.search(caminho):
        erros.append("caminho fora do autoconserto (trade/segredo/app): "
                     + caminho)
    if not depois or depois.strip() == antes.strip():
        erros.append("patch vazio ou identico a fonte")
    try:
        ast.parse(depois)
    except SyntaxError as e:
        erros.append("sintaxe invalida: %s" % e)
    if len(depois.splitlines()) < 0.8 * max(1, len(antes.splitlines())):
        erros.append("patch encolhe o arquivo >20% (regressao)")
    return erros


def _rodar_teste(fonte_modulo: str, nome_modulo: str, fonte_teste: str,
                 timeout=30) -> dict:
    """Teste executavel isolado: modulo+teste em tmp, subprocesso limpo."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, nome_modulo), "w") as f:
            f.write(fonte_modulo)
        with open(os.path.join(tmp, "test_autoconserto.py"), "w") as f:
            f.write(fonte_teste)
        try:
            r = subprocess.run(
                [sys.executable, "-m", "unittest", "test_autoconserto", "-v"],
                cwd=tmp, capture_output=True, text=True, timeout=timeout)
            saida = (r.stdout + r.stderr).strip()
            return {"ok": r.returncode == 0, "codigo": r.returncode,
                    "saida": saida[-800:]}
        except subprocess.TimeoutExpired:
            return {"ok": False, "codigo": None, "saida": "timeout"}


def autoconsertar(traceback_texto, fontes, llm, fonte_teste,
                  autonomia=None, titulo=None) -> dict:
    """Ponta a ponta ate o gate. llm(prompt)->fonte corrigida (str).

    Devolve evidencia completa; proposta so e aberta com teste depois
    verde e autonomia injetada. Merge NUNCA aqui."""
    diag = diagnosticar(traceback_texto, fontes)
    if not diag["ok"]:
        return {"ok": False, "etapa": "diagnostico", "diagnostico": diag}
    caminho = diag["arquivo"]
    antes = fontes[caminho]
    prompt = (
        "Corrija o erro abaixo. Devolva SOMENTE o arquivo completo "
        "corrigido, sem explicacao, sem markdown.\n\nErro: %s\n"
        "Trecho:\n%s\n\nArquivo %s:\n%s"
        % (diag["causa"], diag["trecho"], caminho, antes))
    try:
        depois = llm(prompt)
    except Exception as e:  # LLM fora = honesto, nada proposto
        return {"ok": False, "etapa": "llm", "diagnostico": diag,
                "erro": "llm falhou: %s" % type(e).__name__}
    depois = re.sub(r"^```(?:python)?\n|```\s*$", "",
                    str(depois or "").strip(), flags=re.MULTILINE)
    erros = _validar_patch(caminho, antes, depois)
    if erros:
        return {"ok": False, "etapa": "validacao", "diagnostico": diag,
                "erros": erros}
    diff = "\n".join(difflib.unified_diff(
        antes.splitlines(), depois.splitlines(),
        fromfile="a/" + caminho, tofile="b/" + caminho, lineterm=""))
    nome_modulo = os.path.basename(caminho)
    teste_antes = _rodar_teste(antes, nome_modulo, fonte_teste)
    teste_depois = _rodar_teste(depois, nome_modulo, fonte_teste)
    resultado = {"ok": bool(teste_depois["ok"] and not teste_antes["ok"]),
                 "diagnostico": diag, "diff": diff,
                 "teste_antes": teste_antes, "teste_depois": teste_depois,
                 "proposta": None, "gate": "aguardando CONFIRMAR"}
    if not teste_depois["ok"]:
        resultado.update(etapa="teste_depois",
                         erro="patch nao passou no teste; nada proposto")
        return resultado
    if teste_antes["ok"]:
        resultado.update(etapa="teste_antes",
                         erro="teste ja passava antes: erro nao reproduzido")
        return resultado
    if autonomia is not None:
        proposta = autonomia.propor(
            titulo or ("autoconserto: corrigir %s em %s"
                       % (diag["tipo"], caminho)),
            "Autoconserto: %s. Teste antes falhou, depois passou. "
            "Corrigir %s." % (diag["causa"], caminho),
            {caminho: depois.encode()})
        resultado["proposta"] = proposta
        resultado["ok"] = bool(proposta.get("ok"))
        resultado["gate"] = ("PR rascunho aberto; merge so com CONFIRMAR"
                             " + ZEUS_GH_MODO=completo"
                             if proposta.get("ok") else "proposta recusada")
    return resultado
