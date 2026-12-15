# -*- coding: utf-8 -*-
"""Testes do gatilho de runtime no contrato real do bot.

Backend falso com a interface exata: b2_baixar -> None se ausente,
b2_salvar -> True/False, b2_listar(prefixo) -> dicts fileName,
conteúdo lista JSON em memoria/licoes.json. Sem rede.
"""
import inspect
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from zeus_gatilho_runtime import (  # noqa: E402
    COMANDO, VAR_AMBIENTE, executar_gatilho, instalar_gatilho)
import zeus_gatilho_runtime as mod  # noqa: E402
from zeus_handler_persistencia import LICAO_PERSISTENCIA  # noqa: E402
from zeus_adaptadores_licoes import criar_adaptadores  # noqa: E402
from zeus_licoes import buscar_licao_por_id  # noqa: E402

FALHAS = []


def check(nome, cond, detalhe=""):
    print(("PASS " if cond else "FAIL ") + nome, detalhe)
    if not cond:
        FALHAS.append(nome)


class BackendFalso:
    def __init__(self, b2=None, r2=None, salvar_ok=True):
        self.b2 = {"memoria/outro.json": {"x": 1}} if b2 is None else b2
        self.r2 = {} if r2 is None else r2
        self.salvar_ok = salvar_ok
        self.chamadas = []

    def b2_baixar(self, chave):
        self.chamadas.append(("baixar", chave))
        return self.b2.get(chave)  # None = ausente (contrato real)

    def b2_salvar(self, chave, obj):
        self.chamadas.append(("salvar", chave))
        if not self.salvar_ok:
            return False
        self.b2[chave] = obj
        return True

    def b2_listar(self, prefixo):
        self.chamadas.append(("listar", prefixo))
        return [{"fileName": k} for k in self.b2
                if k.startswith(prefixo)]

    # interface zeus_r2_espelho
    def configurado(self, getenv=None):
        return True

    def baixar(self, chave, getenv=None):
        if chave in self.r2:
            return "ok", self.r2[chave]
        return "ausente", None

    def espelhar_put(self, chave, dados, ctype=None, getenv=None):
        self.r2[chave] = bytes(dados)
        return True

    def tick(self, **kw):
        return instalar_gatilho(
            self.b2_baixar, self.b2_salvar, self.b2_listar,
            espelho=self, **kw)


SEM = lambda nome: None  # noqa: E731
COM = lambda nome: "1" if nome == VAR_AMBIENTE else None  # noqa: E731

# 1. Sem gatilho: None, cofre intocado.
b = BackendFalso()
check("sem gatilho None", b.tick(getenv=SEM)() is None)
check("sem gatilho texto errado None",
      b.tick(getenv=SEM)("oi zeus") is None)
check("sem gatilho cofre intocado", b.chamadas == []
      and "memoria/licoes.json" not in b.b2)

# 2. Gatilho por ambiente: prova completa.
b = BackendFalso()
provas = []
tick = b.tick(getenv=COM, reportar=provas.append)
r = tick()
check("ambiente ok=True", r["ok"] is True, str(r))
check("fonte r2", r["fonte"] == "r2")
check("id real", re.fullmatch(r"LC-\d{8}-\d{6}-[0-9A-F]{4}",
                              r["id"] or "") is not None, str(r["id"]))
check("lista JSON no B2", isinstance(b.b2["memoria/licoes.json"], list)
      and b.b2["memoria/licoes.json"][0]["id"] == r["id"])
check("espelhado R2", "memoria/licoes.json" in b.r2)
for campo in ("problema", "causa_raiz", "solucao_aplicada",
              "regra_preventiva", "origem", "resultado"):
    check("texto exato %s" % campo,
          r["licao"][campo] == LICAO_PERSISTENCIA[campo])
check("prova reportada", provas == ["ok=True fonte=r2 id=%s" % r["id"]],
      str(provas))
check("segundo tick None (1x por processo)", tick() is None)

# 3. Restart: backend recriado relê por ID.
b2 = BackendFalso(b2=b.b2, r2=b.r2)
ad = criar_adaptadores(b2.b2_baixar, b2.b2_salvar, b2.b2_listar,
                       espelho=b2)
relida, fonte = buscar_licao_por_id(
    r["id"], r2_get=ad["r2_get"], b2_get=ad["b2_get"])
check("restart relê por ID", relida is not None
      and relida["problema"] == LICAO_PERSISTENCIA["problema"]
      and fonte == "r2")

# 4. Gatilho por comando exato da equipe.
b = BackendFalso()
r = b.tick(getenv=SEM)("  " + COMANDO.upper() + " ")
check("comando ok=True", r["ok"] is True, str(r))

# 5. Falha de gravação: ok=False, sem id, prova honesta.
b = BackendFalso(salvar_ok=False)
provas = []
r = b.tick(getenv=COM, reportar=provas.append)()
check("falha ok=False", r["ok"] is False and r["id"] is None, str(r))
check("falha nada gravado", "memoria/licoes.json" not in b.b2)
check("falha prova reportada",
      len(provas) == 1 and provas[0].startswith("ok=False"), str(provas))

# 6. Sem injeção das funções do bot: ok=False, sem inventar.
r = executar_gatilho(None, None, getenv=COM)
check("sem injecao ok=False", r["ok"] is False and r["id"] is None)

# 7. Anti-simulação: chama o handler real, sem uuid/dummy.
fonte = inspect.getsource(mod)
check("sem uuid/dummy", "uuid" not in fonte
      and "NotImplemented" not in fonte)
check("handler real importado",
      mod.handler_registrar_licao.__module__
      in ("zeus_handler_persistencia", "agentes.zeus_handler_persistencia"))

print("\n%d falhas" % len(FALHAS))
sys.exit(1 if FALHAS else 0)
