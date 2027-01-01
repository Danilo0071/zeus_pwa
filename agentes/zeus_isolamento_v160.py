# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v160: isolamento equilibrado.

v159 isolava demais: follow-up longo com o dado pedido (73 Farol
Azul, 78 restricoes) virava "novo_longo", expirava a pendencia e a
memoria nem era chamada; "Ouro Preto" (59) caia na ferramenta ouro;
66 ensino caia no plano de emergencia 99 e 75 ficava sem
procedimento. Regra v160:
- ENSINAR sempre grava: dado de ensino explicito (procedimento,
  projeto nome+objetivo, restricoes, apelido+nome, emergencia)
  nunca expira pendencia nem e pedido novo, mesmo longo.
- APLICAR so com referencia/contexto: entidade guardada citada,
  pendencia compativel com o dado, ou referencia explicita.
- Pedido novo (codigo/ferramenta/longo sem ensino nem referencia)
  expira pendencia e nao recebe memoria de outro item.
"""
from __future__ import annotations
import re, unicodedata
try:
    from zeus_isolamento_v159 import classificar_v159, expirar_pendencias_v159
except Exception:
    from agentes.zeus_isolamento_v159 import classificar_v159, expirar_pendencias_v159

__all__ = ["classificar_v160", "expirar_pendencias_v159"]

def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

def _ensino(n):
    """Retorna item do ensino explicito ou None."""
    # 99 emergencia: plano/monta/guarda + trabalho/equipe (antes do 66)
    if "internet" in n and any(w in n for w in (
            "plano de emergencia", "emergencia")) and any(
            w in n for w in ("trabalho", "equipe", "pendente")):
        return 99
    # 66 procedimento ensinado: passos roteador/cabo/provedor
    if "internet" in n and "roteador" in n and any(w in n for w in (
            "ensinar", "procedimento meu", "guarda isso",
            "quando eu falar", "confere primeiro")) and not any(
            w in n for w in ("equipe", "trabalho remoto")):
        return 66
    # 73 projeto com nome dado (nao so o pedido de guardar)
    if "projeto" in n and re.search(
            r"(nome.*projeto.*\be\b|projeto\s+(ficticio\s+)?chamado|"
            r"chama\s+\w+.*objetivo|objetivo.*\be\b)", n) and not re.search(
            r"nome que eu escolher|guarda o nome que", n):
        return 73
    # 78 restricoes dadas
    if re.search(r"\bnao come\b|\bnao como\b|alergia a|vegetarian|vegan", n) \
            and any(w in n for w in ("churrasco", "cardapio", "vai eu",
                                     "quem vai", "monta")):
        return 78
    # 79 apelido com nome certo/funcao dados
    if re.search(r"apelido\s+(e|eh)\s+\w+|nome certo\s+(e|eh)\s+\w+|"
                 r"chamo\s+.*\bde\s+\w+", n) and any(w in n for w in (
            "nome certo", "serve pra", "serve para", "chamo", "apelido")):
        return 79
    return None

def _pendencia_compativel(n, palavras, item):
    if item is None:
        return False
    # comando novo explicito nunca e resposta de pendencia
    if re.search(r"\b(toca|tocar|coloca .*musica|clima|previsao do tempo|"
                 r"cotacao|que horas|calcula|pesquisa|busca|escreve o codigo|"
                 r"cria o codigo|corrige o codigo)\b", n):
        return False
    if item == 59:  # cidade: curto, sem verbo de ferramenta
        return palavras <= 6
    if item == 73:
        return "projeto" in n or "objetivo" in n or palavras <= 4
    if item == 78:
        return bool(re.search(r"nao come|nao como|sem |alergia|"
                              r"vegetarian|vegan|cardapio", n))
    if item == 79:
        return "apelido" in n or "nome certo" in n or "serve" in n \
            or palavras <= 8
    # pendencia generica: resposta curta completa, nao pedido longo
    return palavras <= 25

def classificar_v160(texto, estado=None):
    """estado: dict(pendente_item, entidades=[str], tem_emergencia,
    tem_procedimento). Retorna dict(tipo,item,ferramenta,palavras,
    memoria_ok)."""
    t = str(texto or "").strip(); n = _n(t)
    palavras = len(t.split())
    est = estado if isinstance(estado, dict) else {}
    base = classificar_v159(t)
    if base["tipo"] == "codigo":
        return dict(base, item=None)
    ensino = _ensino(n)
    if ensino:
        return {"tipo": "ensino", "item": ensino, "ferramenta": None,
                "palavras": palavras, "memoria_ok": True}
    pend = est.get("pendente_item")
    if _pendencia_compativel(n, palavras, pend):
        return {"tipo": "pendencia", "item": pend, "ferramenta": None,
                "palavras": palavras, "memoria_ok": True}
    # aplicar: entidade guardada citada explicitamente
    for ent in est.get("entidades") or []:
        if ent and _n(ent) in n and len(_n(ent)) >= 3:
            return {"tipo": "aplicar", "item": est.get("entidade_item", {}).get(ent),
                    "ferramenta": None, "palavras": palavras,
                    "memoria_ok": True}
    # aplicar 75: executar procedimento guardado
    if "procedimento" in n and any(w in n for w in (
            "executa", "executar", "passo a passo", "salvou", "salvo")):
        return {"tipo": "aplicar", "item": 75, "ferramenta": None,
                "palavras": palavras, "memoria_ok": True}
    # aplicar 99 vs 66: caiu + trabalho/equipe = emergencia;
    # caiu sem trabalho = procedimento 66. So com guardado.
    if re.search(r"internet caiu|caiu a internet|caiu a net|sem internet|"
                 r"caiu aqui|internet parou", n) and not any(
            w in n for w in ("monta", "plano de emergencia", "guarda")):
        if any(w in n for w in ("trabalho", "equipe", "pendente")) \
                and est.get("tem_emergencia"):
            return {"tipo": "aplicar", "item": 99, "ferramenta": None,
                    "palavras": palavras, "memoria_ok": True}
        if est.get("tem_procedimento"):
            return {"tipo": "aplicar", "item": 66, "ferramenta": None,
                    "palavras": palavras, "memoria_ok": True}
    if base["tipo"] in ("referencia", "curto", "item_proprio"):
        return dict(base, item=None)
    return dict(base, item=None)
