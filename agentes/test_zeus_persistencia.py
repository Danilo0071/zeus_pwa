"""Testes da persistência correta (salvar+reler, R2-first).

Mocks injetáveis contando chamadas: prova que leitura com R2
presente NÃO toca o B2, que fallback só acontece com R2
ausente/falho, e que a prova salvar+reler confere texto exato
por ID e falha fechado. Sem rede, sem segredo, sem arquivo local.
Rodar: python agentes/test_zeus_persistencia.py
"""
import inspect
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zeus_licoes as zl  # noqa: E402

FALHAS = []


def check(nome, cond, detalhe=""):
    print("[%s] %s%s" % ("OK  " if cond else "FALHOU", nome,
                         (" — " + str(detalhe)) if detalhe else ""))
    if not cond:
        FALHAS.append(nome)


class Armazenamento:
    """Mock b2/r2: dict + contadores de get/put."""

    def __init__(self, inicial=None, quebrar_get=False, quebrar_put=False):
        self.dados = dict(inicial or {})
        self.gets = 0
        self.puts = 0
        self.quebrar_get = quebrar_get
        self.quebrar_put = quebrar_put

    def get(self, chave):
        self.gets += 1
        if self.quebrar_get:
            raise RuntimeError("get fora do ar")
        return self.dados.get(chave)

    def put(self, chave, dados):
        self.puts += 1
        if self.quebrar_put:
            raise RuntimeError("put fora do ar")
        self.dados[chave] = dados if isinstance(dados, bytes) \
            else dados.encode("utf-8")


# 1. Assinaturas reais preservadas (nada de registrar_licao(dict)).
check("assinatura registrar_licao intacta",
      str(inspect.signature(zl.registrar_licao)) ==
      "(b2_get, b2_put, problema, causa_raiz, solucao_aplicada, "
      "regra_preventiva, origem='', resultado='aplicada', "
      "caminho_local=None)",
      inspect.signature(zl.registrar_licao))
check("assinatura consultar_licoes intacta",
      str(inspect.signature(zl.consultar_licoes)) ==
      "(tema, b2_get=None, caminho_local=None, n=3)",
      inspect.signature(zl.consultar_licoes))
check("assinatura listar_licoes intacta",
      str(inspect.signature(zl.listar_licoes)) ==
      "(b2_get=None, caminho_local=None, n=10)",
      inspect.signature(zl.listar_licoes))

# 2. Prova salvar+reler: grava, espelha R2, relê do R2 texto exato.
b2, r2 = Armazenamento(), Armazenamento()
prova = zl.registrar_licao_com_prova(
    b2.get, b2.put,
    "cerca por palavra solta recusava tarefa legitima",
    "lista de palavras proibidas casava mencao, nao acao",
    "cerca decide pelo sentido da acao pedida",
    "nunca barrar por palavra solta citada ou negada",
    origem="equipe:correcao-mostrada", r2_get=r2.get, r2_put=r2.put)
check("prova ok", prova["ok"] is True, prova)
check("releitura veio do R2", prova["fonte_releitura"] == "r2")
lic = prova["licao"]
relida, fonte = zl.buscar_licao_por_id(lic["id"], r2_get=r2.get,
                                       b2_get=b2.get)
check("releitura por id confere todos os campos",
      relida == lic and fonte == "r2")
check("espelho R2 tem a mesma chave",
      json.loads(r2.dados[zl.CHAVE_LICOES])[0]["id"] == lic["id"])

# 3. R2-first não queima B2: leitura com R2 presente, b2_get 0x.
b2_antes = b2.gets
achadas = zl.consultar_licoes_r2_primeiro("cerca palavra solta tarefa",
                                          r2_get=r2.get, b2_get=b2.get)
check("consultar R2-first acha a licao",
      len(achadas) == 1 and achadas[0]["id"] == lic["id"])
check("consultar R2-first nao leu B2", b2.gets == b2_antes, b2.gets)
lista = zl.listar_licoes_r2_primeiro(r2_get=r2.get, b2_get=b2.get)
check("listar R2-first nao leu B2",
      len(lista) == 1 and b2.gets == b2_antes)

# 4. Fallback: R2 ausente/vazio/falho -> B2 responde.
r2_vazio = Armazenamento()
lista_fb = zl.listar_licoes_r2_primeiro(r2_get=r2_vazio.get, b2_get=b2.get)
check("fallback R2 vazio le do B2", len(lista_fb) == 1)
r2_quebrado = Armazenamento(quebrar_get=True)
relida_fb, fonte_fb = zl.buscar_licao_por_id(
    lic["id"], r2_get=r2_quebrado.get, b2_get=b2.get)
check("fallback R2 falho le do B2",
      relida_fb == lic and fonte_fb == "b2")

# 5. Fail-closed: espelho falho / releitura divergente -> ok False.
b2b, r2b = Armazenamento(), Armazenamento(quebrar_put=True)
prova_falha = zl.registrar_licao_com_prova(
    b2b.get, b2b.put, "problema diferente um", "causa diferente um",
    "solucao diferente um", "regra diferente um",
    r2_get=r2b.get, r2_put=r2b.put)
check("espelho falho = prova nao ok",
      prova_falha["ok"] is False and "espelho" in prova_falha["erro"],
      prova_falha)

b2c = Armazenamento()
adulterado = json.dumps([{"id": "LC-X", "problema": "outro"}]).encode()
r2c = Armazenamento({zl.CHAVE_LICOES: adulterado})
prova_div = zl.registrar_licao_com_prova(
    b2c.get, b2c.put, "problema diferente dois", "causa diferente dois",
    "solucao diferente dois", "regra diferente dois",
    r2_get=r2c.get, r2_put=None)
check("releitura sem o id = prova nao ok", prova_div["ok"] is False,
      prova_div)

# 6. Sem R2: prova relê do próprio B2 (fallback natural).
b2d = Armazenamento()
prova_b2 = zl.registrar_licao_com_prova(
    b2d.get, b2d.put, "problema diferente tres", "causa diferente tres",
    "solucao diferente tres", "regra diferente tres")
check("sem R2 prova ok relendo do B2",
      prova_b2["ok"] is True and prova_b2["fonte_releitura"] == "b2")

# 7. Registro recusado (sensível) não vira prova ok nem grava.
b2e, r2e = Armazenamento(), Armazenamento()
prova_sens = zl.registrar_licao_com_prova(
    b2e.get, b2e.put, "a senha vazou", "log sem filtro",
    "filtrar", "nunca logar", r2_get=r2e.get, r2_put=r2e.put)
check("sensivel recusado, nada gravado",
      prova_sens["ok"] is False and b2e.puts == 0 and r2e.puts == 0)

print()
if FALHAS:
    print("RESULTADO: %d falharam: %s" % (len(FALHAS), ", ".join(FALHAS)))
    raise SystemExit(1)
print("RESULTADO: todos os testes passaram.")
