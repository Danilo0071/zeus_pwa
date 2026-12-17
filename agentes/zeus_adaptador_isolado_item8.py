# -*- coding: utf-8 -*-
"""Adaptador isolado do item 8 sobre os clientes reais de B2/R2.

Mapeamento do que ja existe no repo:
- B2 (bot_telegram_loop.py): b2_baixar(nome), b2_salvar(nome, dict),
  b2_listar(prefixo) -> lista de {"fileName": ...}. Nao existe
  b2_apagar() publico no bot (delete_fn fica opcional e, sem ele, o
  adaptador falha fechado na limpeza em vez de fingir).
- R2 (agentes/zeus_r2_espelho.py): get(chave) -> (status, corpo, etag),
  put(chave, bytes) -> bool, delete(chave) -> bool, listar(prefixo) ->
  ([chaves], ok); credenciais lidas pelo proprio modulo.
- Licoes (agentes/zeus_adaptadores_licoes.py): CHAVE_LICOES =
  "memoria/licoes.json", bloqueada a escrita cega.

Este modulo NAO le env, NAO cria cliente, NAO conhece segredo: recebe
as funcoes do cliente real por injecao, como ja faz criar_adaptadores.
Toda chave e validada ANTES de chamar o cliente: so prefixo
`prova-isolada-item8/`; chave da memoria principal e recusada sem
tocar no cliente. Plug direto no StoreLocal usado por
zeus_prova_isolada_item8.executar_prova (put/get/delete/exists).
"""
import json

PREFIXO = "prova-isolada-item8/"
CHAVES_PROIBIDAS = ("contador_item8", "agente_equipe.json",
                    "memoria/agente_equipe.json", "memoria/licoes.json")


def validar_chave(chave):
    if not isinstance(chave, str) or not chave.strip():
        raise ValueError("chave isolada vazia")
    if chave in CHAVES_PROIBIDAS:
        raise ValueError("chave e da memoria principal: %s" % chave)
    if ".." in chave or not chave.startswith(PREFIXO):
        raise ValueError("chave fora do prefixo isolado %s" % PREFIXO)
    return chave


def _nomes_listados(itens):
    nomes = []
    for item in itens or []:
        if isinstance(item, dict):
            nomes.append(str(item.get("fileName") or item.get("Key") or ""))
        else:
            nomes.append(str(item))
    return nomes


class AdaptadorIsoladoItem8:
    """Store put/get/delete/exists guardado pelo prefixo isolado."""

    def __init__(self, get_fn, put_fn, delete_fn=None, listar_fn=None,
                 put_json_obj=False):
        self._get = get_fn
        self._put = put_fn
        self._delete = delete_fn
        self._listar = listar_fn
        self._put_json_obj = put_json_obj
        self.chamadas = []

    def put(self, chave, dados):
        chave = validar_chave(chave)
        self.chamadas.append(("put", chave))
        if self._put_json_obj:
            obj = json.loads(bytes(dados).decode("utf-8"))
            ok = self._put(chave, obj)
            if ok is False:
                raise RuntimeError("cliente recusou gravar %s" % chave)
            return
        self._put(chave, bytes(dados))

    def get(self, chave):
        chave = validar_chave(chave)
        self.chamadas.append(("get", chave))
        dados = self._get(chave)
        if dados is None:
            return None
        if isinstance(dados, (bytes, bytearray)):
            return bytes(dados)
        return json.dumps(dados, ensure_ascii=False).encode("utf-8")

    def delete(self, chave):
        chave = validar_chave(chave)
        self.chamadas.append(("delete", chave))
        if self._delete is None:
            raise RuntimeError("cliente sem funcao delete; limpeza nao "
                               "executada")
        self._delete(chave)

    def exists(self, chave):
        chave = validar_chave(chave)
        self.chamadas.append(("exists", chave))
        if self._listar is None:
            raise RuntimeError("cliente sem funcao listar; ausencia nao "
                               "pode ser confirmada")
        itens = self._listar(PREFIXO)
        if itens is None:
            raise RuntimeError("listagem falhou; ausencia nao confirmada")
        return chave in _nomes_listados(itens)


def criar_b2(b2_baixar, b2_salvar, b2_listar, b2_apagar=None):
    """Adaptador B2 reusando b2_baixar/b2_salvar/b2_listar do bot."""
    return AdaptadorIsoladoItem8(
        get_fn=b2_baixar, put_fn=b2_salvar, delete_fn=b2_apagar,
        listar_fn=b2_listar, put_json_obj=True)


def criar_r2(r2_get, r2_put, r2_delete, r2_listar):
    """Adaptador R2 sobre a API real de zeus_r2_espelho.

    Contratos reais: get -> (status, corpo, etag); put -> bool;
    delete -> bool (True tambem para 404); listar -> ([chaves], ok).
    Falha de leitura/listagem vira excecao (fail-closed), nunca None.
    """
    def get_fn(chave):
        status, corpo, _etag = r2_get(chave)
        if status == 200 and corpo is not None:
            return corpo
        if status == 404:
            return None
        raise RuntimeError("R2 GET %s status=%r" % (chave, status))

    def put_fn(chave, dados):
        if not r2_put(chave, bytes(dados), ctype="application/json"):
            raise RuntimeError("R2 PUT recusou %s" % chave)

    def delete_fn(chave):
        if not r2_delete(chave):
            raise RuntimeError("R2 DELETE falhou em %s" % chave)

    def listar_fn(prefixo):
        chaves, ok = r2_listar(prefixo)
        if not ok:
            raise RuntimeError("R2 LISTAR falhou em %s" % prefixo)
        return list(chaves)

    return AdaptadorIsoladoItem8(
        get_fn=get_fn, put_fn=put_fn, delete_fn=delete_fn,
        listar_fn=listar_fn, put_json_obj=False)
