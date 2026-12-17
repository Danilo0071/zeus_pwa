# -*- coding: utf-8 -*-
"""Execucao real isolada da prova do item 8 SO no R2.

Uso (no processo que tem R2_* no ambiente, ex.: Zeus/bot):
    PYTHONPATH=.:agentes python3 -m agentes.zeus_prova_r2_isolada \
        --chave prova-isolada-item8/real/<run>/contador

Nao le segredo, nao imprime credencial, nao toca B2, nao aceita chave
fora de `prova-isolada-item8/`. Sem as 4 variaveis R2_* retorna JSON de
bloqueio exato com rc=2. Sucesso exige ciclo completo + limpeza +
ausencia confirmada por listagem independente.
"""
import argparse
import json
import os
import sys
import time

from agentes import zeus_adaptador_isolado_item8 as adapt
from agentes import zeus_prova_isolada_item8 as prova
from agentes import zeus_r2_espelho as r2

VARIAVEIS = (r2.R2_ENV_ACCOUNT, r2.R2_ENV_ACCESS, r2.R2_ENV_SECRET,
             r2.R2_ENV_BUCKET)


def _faltando():
    return [nome for nome in VARIAVEIS
            if not str(os.getenv(nome) or "").strip().strip("\"'")]


def executar(chave):
    faltando = _faltando()
    if faltando:
        return 2, {"ok": False, "bloqueio": "R2_nao_configurado",
                   "variaveis_ausentes": faltando,
                   "segredo_lido": False, "chave": chave}
    try:
        adapt.validar_chave(chave)
    except ValueError as e:
        return 2, {"ok": False, "bloqueio": "chave_invalida",
                   "erro": str(e), "chave": chave}
    ad = adapt.criar_r2(r2.get, r2.put, r2.delete, r2.listar)
    res = prova.executar_prova(ad, chave)
    ausente = False
    try:
        ausente = not ad.exists(chave)
        res["ausencia_confirmada"] = ausente
    except Exception as e:
        res["erro_ausencia"] = str(e)
    res["backend"] = "r2"
    res["prefixo_isolado"] = adapt.PREFIXO
    res["chaves_tocadas"] = sorted({c[1] for c in ad.chamadas})
    ok = bool(res.get("ok") and res.get("limpo") and ausente)
    res["ok"] = ok
    return (0 if ok else 3), res


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--chave", default=(
        "prova-isolada-item8/real/%d/contador" % int(time.time())))
    args = p.parse_args(argv)
    rc, res = executar(args.chave)
    print(json.dumps(res, ensure_ascii=False, sort_keys=True))
    return rc


if __name__ == "__main__":
    sys.exit(main())
