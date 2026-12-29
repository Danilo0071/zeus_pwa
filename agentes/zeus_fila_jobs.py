"""Fila de jobs minima do Zeus (menor passo p/ computador proprio).

Gap provado 29/12: nao existe executor geral persistente (workspace+
navegador+fila sandbox); bot-hosting/Streamlit/Actions nao sao isso.
Isto e so o embriao local: fila em arquivo JSONL + runner com timeout
e allowlist. Sem deploy, sem gasto, sem segredo, nunca trade/stop/cerca
(stop/cerca nunca so no notebook sem failover provado).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid

_TIPOS = {"unittest": [sys.executable, "-m", "unittest"],
          "py_compile": [sys.executable, "-m", "py_compile"]}


def enfileirar(caminho_fila: str, tipo: str, alvo: str) -> dict:
    if tipo not in _TIPOS:
        return {"ok": False, "erro": "tipo fora da allowlist: %s" % tipo}
    if ".." in alvo or alvo.startswith("/") or "trade" in alvo \
            or "plano_exec" in alvo:
        return {"ok": False, "erro": "alvo recusado: %s" % alvo}
    job = {"id": uuid.uuid4().hex[:8], "tipo": tipo, "alvo": alvo,
           "estado": "pendente", "criado_em": time.time()}
    with open(caminho_fila, "a", encoding="utf-8") as f:
        f.write(json.dumps(job) + "\n")
    return {"ok": True, "job": job}


def executar_proximo(caminho_fila: str, cwd: str, timeout=60) -> dict:
    try:
        with open(caminho_fila, encoding="utf-8") as f:
            linhas = f.read().splitlines()
    except OSError:
        return {"ok": False, "erro": "fila vazia/inexistente"}
    jobs = [json.loads(l) for l in linhas if l.strip()]
    pendente = next((j for j in jobs if j["estado"] == "pendente"), None)
    if not pendente:
        return {"ok": False, "erro": "nenhum job pendente"}
    inicio = time.time()
    try:
        r = subprocess.run(_TIPOS[pendente["tipo"]] + [pendente["alvo"]],
                           cwd=cwd, capture_output=True, text=True,
                           timeout=timeout)
        pendente.update(estado="ok" if r.returncode == 0 else "falhou",
                        codigo=r.returncode,
                        saida=(r.stdout + r.stderr)[-800:])
    except subprocess.TimeoutExpired:
        pendente.update(estado="timeout", codigo=None, saida="timeout")
    pendente["duracao_s"] = round(time.time() - inicio, 3)
    with open(caminho_fila, "w", encoding="utf-8") as f:
        for j in jobs:
            f.write(json.dumps(j) + "\n")
    return {"ok": pendente["estado"] == "ok", "job": pendente}
