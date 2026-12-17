# -*- coding: utf-8 -*-
"""Prova isolada do item 8 (pronta para executar; nao roda sozinha).

Fluxo provado, sempre em chave ISOLADA (nunca a memoria principal
`contador_item8` / `agente_equipe.json`):
  1. grava uma licao no contador e persiste o estado na chave isolada;
  2. le de volta de forma independente (novo objeto a partir dos bytes)
     e confere campos ok/fonte/id/versao/registrar_ok;
  3. consome no retry usando a MESMA fonte, id e texto (hash sha256);
  4. le de volta de novo e confere criterio_atingido + correlacao;
  5. limpa a chave (sempre, inclusive em falha) e confere ausencia.

Backends:
  - local: diretorio isolado em disco (para ensaio/teste, sem segredo).
  - b2/r2: bloqueio explicito. O adaptador real de armazenamento isolado
    nao esta ligado aqui; sem acesso/autorizacao a prova real nao e
    inventada.
"""
import argparse
import json
import os
import sys

from agentes.zeus_contador_uso_licao import (
    ContadorUsoLicao, VERSAO_PROVA)

PREFIXO_CHAVE = "prova-isolada-item8/"
CHAVES_PROIBIDAS = ("contador_item8", "agente_equipe.json",
                    "memoria/agente_equipe.json")
ID_PADRAO = "LC-20261216-054935-2FE3"
TEXTO_PADRAO = "LIC|erro>regra"
FONTE_PADRAO = "r2"


class StoreLocal:
    """Armazenamento isolado em diretorio proprio (um JSON por chave)."""

    def __init__(self, raiz):
        self.raiz = os.path.abspath(raiz)
        os.makedirs(self.raiz, exist_ok=True)

    def _caminho(self, chave):
        seguro = chave.replace("/", "__")
        if ".." in seguro or seguro.startswith("."):
            raise ValueError("chave invalida")
        return os.path.join(self.raiz, seguro + ".json")

    def put(self, chave, dados):
        with open(self._caminho(chave), "wb") as f:
            f.write(dados)

    def get(self, chave):
        with open(self._caminho(chave), "rb") as f:
            return f.read()

    def delete(self, chave):
        try:
            os.remove(self._caminho(chave))
        except FileNotFoundError:
            pass

    def exists(self, chave):
        return os.path.exists(self._caminho(chave))


def validar_chave(chave):
    if not isinstance(chave, str) or not chave.strip():
        raise ValueError("chave isolada vazia")
    if chave in CHAVES_PROIBIDAS:
        raise ValueError("chave e da memoria principal: %s" % chave)
    if not chave.startswith(PREFIXO_CHAVE):
        raise ValueError("chave fora do prefixo isolado %s" % PREFIXO_CHAVE)
    return chave


def executar_prova(store, chave, licao_id=ID_PADRAO, texto_licao=TEXTO_PADRAO,
                   fonte=FONTE_PADRAO, ts=100):
    """Executa o ciclo completo na chave isolada; retorna dict de prova."""
    chave = validar_chave(chave)
    resultado = {"ok": False, "chave": chave, "fonte": fonte,
                 "id": licao_id, "limpo": False}
    try:
        c = ContadorUsoLicao()
        if not c.registrar_resultado(True, fonte=fonte, licao_id=licao_id,
                                     texto_licao=texto_licao, ts=ts):
            resultado["erro"] = "registrar_resultado recusou a licao"
            return resultado
        store.put(chave, json.dumps(c.to_dict()).encode("utf-8"))

        # Read-back independente: novo objeto a partir dos bytes gravados.
        bruto = json.loads(store.get(chave).decode("utf-8"))
        reg = bruto.get("ultimo_registrar") or {}
        if (bruto.get("versao_prova") != VERSAO_PROVA
                or bruto.get("registrar_ok") != 1
                or reg.get("fonte") != fonte or reg.get("id") != licao_id
                or not reg.get("texto_sha256")):
            resultado["erro"] = "read-back do registro nao confere"
            return resultado
        hash_reg = reg.get("texto_sha256")
        resultado["hash_registro"] = hash_reg
        resultado["readback_registro_ok"] = True

        # Consumo no retry em objeto reconstruido (sem usar o original).
        c2 = ContadorUsoLicao(bruto)
        if not c2.consumir_no_retry(fonte=fonte, licao_id=licao_id,
                                    texto_licao=texto_licao, ts=ts + 1):
            resultado["erro"] = "consumo no retry recusado"
            return resultado
        store.put(chave, json.dumps(c2.to_dict()).encode("utf-8"))

        final = json.loads(store.get(chave).decode("utf-8"))
        uso = final.get("ultima_consumida") or {}
        if (final.get("licao_consumida_no_retry") != 1
                or uso.get("fonte") != fonte or uso.get("id") != licao_id
                or uso.get("texto_sha256") != hash_reg
                or not final.get("criterio_atingido")):
            resultado["erro"] = "read-back do consumo nao correlaciona"
            return resultado
        resultado.update({
            "ok": True,
            "readback_consumo_ok": True,
            "hash_consumo": uso.get("texto_sha256"),
            "mesmo_hash": uso.get("texto_sha256") == hash_reg,
            "criterio_atingido": True,
        })
        return resultado
    except Exception as exc:
        resultado["erro"] = "%s: %s" % (type(exc).__name__, exc)
        return resultado
    finally:
        try:
            store.delete(chave)
            resultado["limpo"] = not store.exists(chave)
        except Exception as exc:
            resultado["erro_limpeza"] = "%s: %s" % (type(exc).__name__, exc)
            resultado["limpo"] = False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Prova isolada item 8")
    ap.add_argument("--backend", default="local",
                    choices=("local", "b2", "r2"))
    ap.add_argument("--store-dir", default=os.environ.get(
        "PROVA_ISOLADA_DIR", ""))
    ap.add_argument("--chave", default=PREFIXO_CHAVE + "manual/contador")
    ap.add_argument("--id", dest="licao_id", default=ID_PADRAO)
    ap.add_argument("--texto", default=TEXTO_PADRAO)
    ap.add_argument("--fonte", default=FONTE_PADRAO)
    args = ap.parse_args(argv)
    if args.backend in ("b2", "r2"):
        print(json.dumps({
            "ok": False,
            "bloqueio": "back-end real %s nao ligado/sem credencial "
                        "isolada; prova real nao executada" % args.backend,
        }, ensure_ascii=False))
        return 2
    if not args.store_dir:
        print(json.dumps({
            "ok": False,
            "bloqueio": "informe --store-dir ou PROVA_ISOLADA_DIR "
                        "(diretorio isolado, fora da memoria principal)",
        }, ensure_ascii=False))
        return 2
    store = StoreLocal(args.store_dir)
    try:
        res = executar_prova(store, args.chave, licao_id=args.licao_id,
                             texto_licao=args.texto, fonte=args.fonte)
    except ValueError as exc:
        print(json.dumps({"ok": False, "erro": str(exc)},
                         ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False))
    return 0 if (res.get("ok") and res.get("limpo")) else 1


if __name__ == "__main__":
    sys.exit(main())
