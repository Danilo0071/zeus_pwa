# -*- coding: utf-8 -*-
"""Testes do handler real de persistência (backend falso, sem rede).

Ida-e-volta de verdade: grava pelo handler, RECRIA o backend a
partir do mesmo armazenamento (restart simulado), relê por ID e
confere o texto exato. Falha em qualquer ponto = ok=False, sem
id inventado (o erro do PR #241).
"""
import inspect
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from zeus_handler_persistencia import (  # noqa: E402
    LICAO_PERSISTENCIA, formatar_prova, handler_registrar_licao)
import zeus_handler_persistencia as handler_mod  # noqa: E402
from zeus_adaptadores_licoes import criar_adaptadores  # noqa: E402
from zeus_licoes import buscar_licao_por_id  # noqa: E402

FALHAS = []


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome, detalhe)
    if not cond:
        FALHAS.append(nome)


class BackendFalso:
    """B2 (dict) + espelho R2 falso, interface do bot/espelho."""

    def __init__(self, b2=None, r2=None, r2_configurado=True,
                 r2_put_ok=True, b2_salvar_ok=True, corromper=False):
        self.b2 = {"memoria/outro.json": {"x": 1}} if b2 is None else b2
        self.r2 = {} if r2 is None else r2
        self.r2_configurado = r2_configurado
        self.r2_put_ok = r2_put_ok
        self.b2_salvar_ok = b2_salvar_ok
        self.corromper = corromper

    # funções do bot (bot_telegram_loop.py)
    def b2_baixar(self, chave):
        return self.b2.get(chave)

    def b2_salvar(self, chave, obj):
        if not self.b2_salvar_ok:
            return False
        if self.corromper and isinstance(obj, list) and obj:
            obj = [dict(obj[0], problema="TEXTO ADULTERADO")] + obj[1:]
        self.b2[chave] = obj
        return True

    def b2_listar(self, prefixo):
        return [{"fileName": k} for k in self.b2
                if k.startswith(prefixo)]

    # interface zeus_r2_espelho
    def configurado(self, getenv=None):
        return self.r2_configurado

    def baixar(self, chave, getenv=None):
        if chave in self.r2:
            return "ok", self.r2[chave]
        return "ausente", None

    def baixar_com_etag(self, chave, etag_conhecido=None, getenv=None):
        estado, dados = self.baixar(chave, getenv=getenv)
        if estado != "ok":
            return estado, None, None
        import hashlib
        return "ok", dados, "etag:" + hashlib.sha256(bytes(dados)).hexdigest()[:16]

    def espelhar_put_condicional(self, chave, dados, etag_esperado,
                                 ctype=None, getenv=None):
        import hashlib
        store = self.r2 if hasattr(self, "r2") else self.objetos
        atual = store.get(chave)
        etag_atual = (None if atual is None else
                      "etag:" + hashlib.sha256(bytes(atual)).hexdigest()[:16])
        if etag_atual != etag_esperado:
            return "conflito", None
        if not getattr(self, "r2_put_ok", True):
            return "falha", None
        store[chave] = bytes(dados)
        return "ok", "etag:" + hashlib.sha256(bytes(dados)).hexdigest()[:16]

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        if not self.r2_put_ok:
            return False
        self.r2[chave] = bytes(dados)
        return True

    def registrar(self, **kw):
        return handler_registrar_licao(
            self.b2_baixar, self.b2_salvar, self.b2_listar,
            espelho=self, **kw)


# 1. Ida-e-volta completa: grava B2, espelha R2, relê por ID.
b = BackendFalso()
r = b.registrar()
check("handler ok=True", r["ok"] is True, str(r))
check("fonte r2", r["fonte"] == "r2", str(r))
check("id real LC-...", bool(r["id"]) and re.fullmatch(
    r"LC-\d{8}-\d{6}-[0-9A-F]{4}", r["id"]) is not None, str(r["id"]))
check("gravado no B2", "memoria/licoes.json" in b.b2)
check("espelhado no R2", "memoria/licoes.json" in b.r2)
for campo in ("problema", "causa_raiz", "solucao_aplicada",
              "regra_preventiva", "origem", "resultado"):
    check("texto exato %s" % campo,
          r["licao"][campo] == LICAO_PERSISTENCIA[campo])

# 2. Restart: backend recriado do mesmo armazenamento relê por ID.
b2 = BackendFalso(b2=b.b2, r2=b.r2)
ad = criar_adaptadores(b2.b2_baixar, b2.b2_salvar, b2.b2_listar,
                       espelho=b2)
relida, fonte = buscar_licao_por_id(
    r["id"], r2_get=ad["r2_get"], b2_get=ad["b2_get"])
check("restart relê por ID", relida is not None
      and relida["id"] == r["id"] and fonte == "r2", str(fonte))
check("restart texto exato",
      relida["problema"] == LICAO_PERSISTENCIA["problema"]
      and relida["regra_preventiva"]
      == LICAO_PERSISTENCIA["regra_preventiva"])
check("formatar_prova ok", formatar_prova(r)
      == "ok=True fonte=r2 id=%s" % r["id"], formatar_prova(r))

# 3. R2 não configurado: fail-closed (item 7: sem prova só-B2).
b = BackendFalso(r2_configurado=False)
r = b.registrar(problema="problema so b2", causa_raiz="causa",
                solucao_aplicada="solucao", regra_preventiva="regra")
check("so B2 fail-closed ok=False", r["ok"] is False, str(r))
check("so B2 nada no B2", "memoria/licoes.json" not in b.b2)
check("so B2 nada no R2", b.r2 == {})

# 4. B2 salvar falha: ok=False, sem id inventado, nada gravado.
b = BackendFalso(b2_salvar_ok=False)
r = b.registrar()
check("b2 salvar falhou ok=False", r["ok"] is False, str(r))
check("b2 salvar falhou erro B2 CAS",
      "B2 CAS falhou" in (r["erro"] or ""), str(r))
check("b2 salvar falhou nada no B2", "memoria/licoes.json" not in b.b2)
check("formatar_prova falha", formatar_prova(r).startswith("ok=False"))

# 5. Espelho R2 falha: fail-closed ok=False.
b = BackendFalso(r2_put_ok=False)
r = b.registrar()
check("espelho falhou ok=False", r["ok"] is False
      and "R2" in (r["erro"] or ""), str(r))

# 6. Cofre vazio/sem evidência: ok=False, nada sobrescrito.
b = BackendFalso(b2={})
r = b.registrar()
check("cofre vazio ok=False", r["ok"] is False, str(r))
check("cofre vazio nada gravado", b.b2 == {} and b.r2 == {})

# 7. Texto adulterado na gravação: releitura diverge, ok=False.
b = BackendFalso(corromper=True)
r = b.registrar()
check("divergencia ok=False", r["ok"] is False, str(r))

# 8. Funções do bot não injetadas: ok=False, sem id.
r = handler_registrar_licao(None, None)
check("sem injecao ok=False sem id",
      r["ok"] is False and r["id"] is None, str(r))

# 9. Anti-simulação (PR #241): chama a função real, sem dummy.
fonte_codigo = inspect.getsource(handler_mod)
check("sem uuid inventado", "uuid" not in fonte_codigo)
check("sem NotImplemented", "NotImplemented" not in fonte_codigo)
check("chama registrar_licao_real",
      "registrar_licao_real(" in fonte_codigo)
check("registrar_licao_real e a do PR240",
      handler_mod.registrar_licao_real.__module__.endswith(
          "zeus_adaptadores_licoes"),
      handler_mod.registrar_licao_real.__module__)
params = list(inspect.signature(handler_registrar_licao).parameters)
check("assinatura recebe b2 do bot",
      params[:3] == ["b2_baixar", "b2_salvar", "b2_listar"], str(params))

print("FALHAS:", FALHAS or "nenhuma")
if __name__ == "__main__":
    sys.exit(1 if FALHAS else 0)