# -*- coding: utf-8 -*-
"""Testes adaptadores reais com backend mock completo (sem rede)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from zeus_adaptadores_licoes import (criar_adaptadores,  # noqa: E402
                                     registrar_licao_real)

FALHAS = []


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome, detalhe)
    if not cond:
        FALHAS.append(nome)


class BackendMock:
    """B2 (dict) + R2 espelho fake, contando chamadas."""

    def __init__(self, r2_configurado=True, r2_put_ok=True,
                 b2_salvar_ok=True):
        self.b2 = {"memoria/outro.json": {"x": 1}}
        self.r2 = {}
        self.r2_configurado = r2_configurado
        self.r2_put_ok = r2_put_ok
        self.b2_salvar_ok = b2_salvar_ok
        self.b2_gets = 0

    def b2_baixar(self, chave):
        self.b2_gets += 1
        return self.b2.get(chave)

    def b2_salvar(self, chave, obj):
        if not self.b2_salvar_ok:
            return False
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


def registrar(backend):
    return registrar_licao_real(
        backend.b2_baixar, backend.b2_salvar,
        "problema teste adaptador", "causa teste", "solucao teste",
        "regra teste", b2_listar=backend.b2_listar, espelho=backend,
        origem="teste")


# 1. caminho completo: grava B2, espelha R2, relê R2 primeiro
b = BackendMock()
p = registrar(b)
check("prova ok completa", p["ok"] is True, str(p))
check("fonte releitura r2", p["fonte_releitura"] == "r2")
check("gravado no B2", "memoria/licoes.json" in b.b2)
check("espelhado no R2", "memoria/licoes.json" in b.r2)
licoes_r2 = json.loads(b.r2["memoria/licoes.json"].decode())
check("texto exato no R2",
      licoes_r2[-1]["problema"] == "problema teste adaptador")

# 2. R2 não configurado: prova só B2, sem fingir espelho
b = BackendMock(r2_configurado=False)
ad = criar_adaptadores(b.b2_baixar, b.b2_salvar, b.b2_listar, espelho=b)
check("r2 None sem config", ad["r2_get"] is None and ad["r2_put"] is None)
p = registrar(b)
check("prova so B2 fail-closed", p["ok"] is False
      and "sem R2" in (p["erro"] or ""), str(p))

# 3. espelho R2 falha: fail-closed ok=False
b = BackendMock(r2_put_ok=False)
p = registrar(b)
check("espelho falhou ok=False", p["ok"] is False and "R2" in p["erro"],
      str(p))

# 4. B2 salvar falha: fail-closed
b = BackendMock(b2_salvar_ok=False)
p = registrar(b)
check("b2 salvar falhou ok=False", p["ok"] is False, str(p))

# 5. b2_get: ausência provada vs pane (fail-closed)
b = BackendMock()
ad = criar_adaptadores(b.b2_baixar, b.b2_salvar, b.b2_listar, espelho=b)
check("ausente provado devolve None",
      ad["b2_get"]("memoria/licoes.json") is None)
b2 = BackendMock()
b2.b2 = {}
ad2 = criar_adaptadores(b2.b2_baixar, b2.b2_salvar, b2.b2_listar,
                        espelho=b2)
try:
    ad2["b2_get"]("memoria/licoes.json")
    check("cofre vazio fail-closed", False)
except RuntimeError:
    check("cofre vazio fail-closed", True)
except Exception:
    check("cofre vazio fail-closed", False, "excecao errada")

# 6. r2_get erro levanta (fallback B2 na releitura é do zeus_licoes)
class EspelhoErro(BackendMock):
    def baixar(self, chave, getenv=None):
        return "erro", None

b = EspelhoErro()
ad = criar_adaptadores(b.b2_baixar, b.b2_salvar, b.b2_listar, espelho=b)
try:
    ad["r2_get"]("memoria/licoes.json")
    check("r2 erro levanta", False)
except RuntimeError:
    check("r2 erro levanta", True)

print("FALHAS:", FALHAS or "nenhuma")
if __name__ == "__main__":
    sys.exit(1 if FALHAS else 0)