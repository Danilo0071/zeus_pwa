# -*- coding: utf-8 -*-
"""Mnemosine 301c9593 v160: 66,67,69,70,73,75,78,79,99,100.

Um estado so (compartilhado com v158/v159), guardar/aplicar sem
loop: pendencia unica, item explicito novo expira pendencia antiga,
repetir o pedido devolve leitura de volta (nao re-pergunta o ja
dado), lista 69 coleta ate 3 sem recomecar, numeros ficticios 70
montam no formato aprendido, resumo 100 le tudo que esta guardado
e aponta o que falta / nao guarda (volatil/sensivel).
Stdlib pura, sem rede/segredo/trade. Memoria = sessao em processo.
Fora do escopo retorna None.
"""
from __future__ import annotations

import re
import unicodedata

try:
    import zeus_rota_v159_mnemosine as _v159
except Exception:  # pragma: no cover
    _v159 = None

__all__ = ["responder_v160", "detectar_v160", "resumo_guardado"]
_ESCOPO = (66, 67, 69, 70, 73, 75, 78, 79, 99, 100)


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _estado(sessao):
    if _v159 is not None:
        return _v159._estado(sessao)
    return {}


def _r(est, resposta, item, curto=None):
    est["ultima"] = {"item": item, "resposta": resposta,
                     "curto": curto or resposta}
    return {"resposta": resposta, "acao": f"memoria_{item}_v160",
            "fonte": "v160-mnemosine", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}


def detectar_v160(texto):
    n = _n(texto)
    for item, padrao in [
            (100, r"junta tudo que voce aprendeu|resumo organizado do "
                  r"que voce guardou|o que voce guardou.*conversa|"
                  r"resume tudo que voce guardou"),
            (99, r"plano de emergencia.*internet|emergencia.*"
                 r"(internet|trabalho remoto)|internet cair.*"
                 r"(trabalho|equipe|pendente)"),
            (66, r"ensinar um procedimento|procedimento meu|"
                 r"internet caiu.*roteador|roteador reiniciou"),
            (67, r"resposta curta de manha|prefiro.*manha.*noite|"
                 r"preferencia.*(manha|noite)"),
            (69, r"lista de tres coisas|preciso fazer essa semana|"
                 r"minha lista|lista da semana|o que faltava|"
                 r"o que falta.*lista"),
            (70, r"resumo do trade.*(saldo|ordem|formato)|"
                 r"formato.*resumo do trade|aprende.*resumo.*trade"),
            (73, r"projeto ficticio|nome.*projeto.*objetivo|"
                 r"projeto guardado"),
            (75, r"procedimento que voce.*salvou|executa.*procedimento|"
                 r"procedimento.*passo a passo"),
            (78, r"churrasco|cardapio.*(nao come|restricao|quem)"),
            (79, r"apelido.*ferramenta|ferramenta.*apelido")]:
        if re.search(padrao, n):
            return item
    return None


# ------------------------------------------------------------------ 69
def _itens_lista(texto):
    t = str(texto or "").strip()
    t = re.sub(r"^(zeus,?\s*)?(guarda|anota|lista|sao|é|e)\b[^:;]*[:;]\s*",
               "", t, flags=re.I)
    partes = [p.strip(" .-") for p in
              re.split(r";|\n|(?:^|\s)\d[.)]\s*", t) if p.strip(" .-")]
    if len(partes) < 3 and "," in t:
        partes = [p.strip(" .-") for p in t.split(",") if p.strip(" .-")]
    if len(partes) == 2 and " e " in partes[1]:
        a, b = partes[1].rsplit(" e ", 1)
        partes = [partes[0], a.strip(), b.strip()]
    if len(partes) == 1 and partes[0].count(" e ") >= 2:
        partes = [p.strip() for p in partes[0].split(" e ")]
    itens = []
    for p in partes:
        p = re.sub(r"^e\s+", "", p.strip(" ."))
        if 1 <= len(p.split()) <= 8 and not any(
                w in _n(p) for w in ("zeus", "lista", "semana",
                                     "tres coisas", "preciso fazer",
                                     "outro assunto", "pergunto",
                                     "guarda", "depois eu")):
            itens.append(p)
    return itens[:3]


def _mostrar_lista(est):
    lista = est["lista"]
    faltam = [e["item"] for e in lista if not e["feita"]]
    return _r(est, "Tua lista guardada: " + "; ".join(
        e["item"] + (" (feita)" if e["feita"] else "") for e in lista)
        + ". Falta: " + (", ".join(faltam) if faltam
                         else "nada, tudo feito") + ".", 69)


def _guardar_lista(est, itens):
    est["lista"] = [{"item": i, "feita": False} for i in itens]
    est.pop("lista_parcial", None)
    est.pop("pendente", None)
    return _r(est, "Guardado e lido de volta, Danilo: " + "; ".join(
        f"{i+1}) {x}" for i, x in enumerate(itens))
        + ". Fala de outro assunto e pergunta depois que devolvo a "
        "lista certa e marco a que voce fizer.", 69)


def _69(texto, n, est):
    # marcar feita: referencia pelo nome do item basta
    if est.get("lista") and any(w in n for w in
                                ("ja fiz", "terminei", "conclui",
                                 "feita", "fiz ")):
        marcou = False
        for entrada in est["lista"]:
            palavras = [p for p in _n(entrada["item"]).split()
                        if len(p) > 3]
            if palavras and sum(p in n for p in palavras) >= \
                    max(1, (len(palavras) + 1) // 2):
                entrada["feita"] = True
                marcou = True
        if marcou or "lista" in n or "faltava" in n:
            return _mostrar_lista(est)
    if est.get("lista") and re.search(
            r"minha lista|lista da semana|o que faltava|o que falta|"
            r"lista de tres coisas|preciso fazer essa semana", n):
        return _mostrar_lista(est)  # repetir nao apaga nem re-pergunta
    if detectar_v160(texto) == 69 or \
            (est.get("pendente", {}).get("item") == 69):
        itens = list(est.get("lista_parcial") or [])
        for i in _itens_lista(texto):
            if _n(i) not in [_n(x) for x in itens]:
                itens.append(i)
        itens = itens[:3]
        if len(itens) >= 3:
            return _guardar_lista(est, itens)
        est["lista_parcial"] = itens
        est["pendente"] = {"item": 69}
        falta = 3 - len(itens)
        return _r(est, ("Me passa as tres coisas da semana, Danilo "
                        "(separadas por virgula ou ponto e virgula), "
                        "que guardo e devolvo depois."
                        if not itens else
                        "Guardado ate aqui: " + "; ".join(itens)
                        + f". Falta{'m' if falta > 1 else ''} "
                        f"{falta} pra fechar as tres; nao recomeco "
                        "a lista."), 69)
    return None


# ------------------------------------------------------------------ 70
def _nums(t):
    return _v159._nums(t) if _v159 else []


def _rotulo(n, rotulos):
    return _v159._rotulo(n, rotulos) if _v159 else None


def _montar70(est, saldo, dia, meta, ficticio=False):
    dist = meta - dia
    return _r(est, ("Com os numeros ficticios que voce passou, no "
                    "formato aprendido:\n" if ficticio else "")
              + f"Saldo: US$ {saldo:.2f}. Dia: "
              f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
              f"Distancia da meta: US$ {dist:.2f}"
              + (" (meta ja passada nesse exemplo)." if dist < 0
                 else "."), 70)


def _70(texto, n, est):
    ensina = detectar_v160(texto) == 70
    if ensina:
        est["formato_trade"] = ("saldo, dia e distancia da meta, "
                                "nessa ordem")
    saldo = _rotulo(n, [r"saldo"])
    dia = _rotulo(n, [r"dia", r"resultado"])
    meta = _rotulo(n, [r"meta"])
    ficticio = any(w in n for w in ("ficticio", "ficticios",
                                    "exemplo", "inventado"))
    if None not in (saldo, dia, meta) and (
            ensina or est.get("formato_trade")):
        est.pop("pendente", None)
        return _montar70(est, saldo, dia, meta, ficticio)
    # numeros ficticios soltos depois de ensinar: saldo, dia, meta
    if est.get("formato_trade") and len(_nums(texto)) >= 3 and (
            est.get("pendente", {}).get("item") == 70 or ficticio
            or any(w in n for w in ("formato", "resumo", "monta",
                                    "numeros novos"))):
        v = _nums(texto)[:3]
        est.pop("pendente", None)
        return _montar70(est, v[0], v[1], v[2], ficticio=True)
    if ensina:
        est["pendente"] = {"item": 70}
        return _r(est, "Aprendi o formato, Danilo: saldo, dia e "
                  "distancia da meta, nessa ordem. Me passa numeros "
                  "novos (pode ser ficticio: saldo, dia e meta) que "
                  "monto igual sem voce repetir a instrucao.", 70)
    return None


# ------------------------------------------------------- 73/78/79 extras
def _73(texto, n, est):
    if _v159:
        r = _v159._73(texto, n, est)
        if r and est.get("projeto", {}).get("nome"):
            # nome de uma palavra so + objetivo: completa, nao loop
            if est["projeto"].get("objetivo"):
                est.pop("pendente", None)
                return _r(est, r["resposta"], 73)
            return r
    m = re.search(r"nome(?: do projeto)?\s*(?:e|:)\s*([^,.;]+)"
                  r"(?:[,.;]\s*objetivo\s*(?:e|:)\s*([^.;]+))?", n)
    if m and ("projeto" in n or
              est.get("pendente", {}).get("item") == 73):
        nome = m.group(1).strip().title()
        objetivo = (m.group(2) or "").strip()
        est["projeto"] = {"nome": nome, "objetivo": objetivo}
        if objetivo:
            est.pop("pendente", None)
            return _r(est, f"Guardado, Danilo: projeto {nome}, "
                      f"objetivo: {objetivo}. Volto nele usando nome "
                      "e objetivo certos sem voce repetir.", 73)
        est["pendente"] = {"item": 73}
        return _r(est, f"Nome guardado: projeto {nome}. E o "
                  "objetivo dele, Danilo?", 73)
    if est.get("projeto") and _n(est["projeto"]["nome"]) in n:
        p = est["projeto"]
        return _r(est, f"Teu projeto guardado e o {p['nome']}"
                  + (f", objetivo: {p['objetivo']}"
                     if p.get("objetivo") else "") + ", Danilo.", 73)
    return None


def _78(texto, n, est):
    if _v159:
        r = _v159._78(texto, n, est)
        if r and est.get("churrasco"):
            return _r(est, r["resposta"], 78)
        if r and detectar_v160(texto) == 78 and \
                est.get("pendente", {}).get("item") == 78:
            return r
    # nomes minusculos / "sem X pra Y" ja no v159; aqui: "ana: sem carne"
    pares = []
    for m in re.finditer(r"([a-z]+)\s*[:\-]\s*sem\s+([a-z ]+?)"
                         r"(?:;|,|\.|$)", n):
        if m.group(1) not in ("cardapio", "churrasco", "base"):
            pares.append((m.group(1).capitalize(),
                          m.group(2).strip()))
    if pares:
        est["churrasco"] = pares
        est.pop("pendente", None)
        if _v159:
            r = _v159._78("cardapio do churrasco",
                          "cardapio do churrasco", est)
            if r:
                return _r(est, r["resposta"], 78)
    return None


def _79(texto, n, est):
    m = re.search(r"apelido\s*[:=]\s*([\w-]+).*?nome certo\s*[:=]\s*"
                  r"([A-Za-zÀ-Ú][\wÀ-ú]*(?:\s+[A-ZÀ-Ú][\wÀ-ú]*)?)"
                  r"(?:.*?funcao\s*[:=]\s*([^.;]+))?", texto,
                  flags=re.I | re.S)
    if not m:
        m2 = re.search(r"chamo de\s+([\w-]+)\s+(?:o|a)\s+"
                       r"([A-Za-zÀ-Ú][\wÀ-ú]*(?:\s+[A-ZÀ-Ú][\wÀ-ú]*)?)"
                       r"(?:,?\s*que\s+([^.;]+))?", texto, flags=re.I)
        if m2:
            m = m2
    if m:
        apelido, nome = m.group(1), m.group(2).strip()
        funcao = (m.group(3) or "").strip()
        funcao = re.sub(r"^(serve pra|serve para|mede|faz)\s+", "",
                        funcao, flags=re.I)
        est["apelido"] = {"apelido": apelido, "nome": nome,
                          "funcao": funcao}
        est.pop("pendente", None)
        return _r(est, f"Aprendi, Danilo: {apelido} e o {nome}"
                  + (f", que serve pra {funcao}" if funcao else "")
                  + ". Quando usar o apelido, respondo entendendo e "
                  "usando o nome certo tambem.", 79)
    if _v159:
        r = _v159._79(texto, n, est)
        if r:
            return _r(est, r["resposta"], 79)
    return None


# ------------------------------------------------------------------ 100
def resumo_guardado(sessao=None):
    est = _estado(sessao)
    partes = []
    if _v159:
        partes += _v159.resumo_guardado(sessao)
    # garante os itens v160 mesmo se vieram de estado parcial
    extras = []
    if est.get("lista_parcial") and not est.get("lista"):
        extras.append("lista da semana (incompleta): "
                      + "; ".join(est["lista_parcial"]))
    for e in extras:
        if e not in partes:
            partes.append(e)
    return partes


_FALTAM = [(66, "procedimento", "procedimento da internet (66)"),
           (67, "preferencia", "preferencia manha/noite (67)"),
           (69, "lista", "lista da semana (69)"),
           (70, "formato_trade", "formato do resumo do trade (70)"),
           (73, "projeto", "projeto ficticio (73)"),
           (78, "churrasco", "churrasco/restricoes (78)"),
           (79, "apelido", "apelido da ferramenta (79)"),
           (99, "procedimento_emergencia",
            "plano de emergencia sem internet (99)")]


def _100(texto, n, est, sessao):
    if detectar_v160(texto) != 100:
        return None
    partes = resumo_guardado(sessao)
    faltam = [rot for _, chave, rot in _FALTAM if not est.get(chave)]
    linhas = ["Lendo de volta o que guardei nesta conversa, Danilo:"]
    linhas += ["- " + p for p in partes] or \
        ["- nada guardado ainda nesta conversa"]
    if faltam:
        linhas.append("Ainda nao guardei (nao foi ensinado nesta "
                      "conversa): " + "; ".join(faltam) + ".")
    linhas.append("Nao guardei dado que muda (preco, clima, saldo do "
                  "momento, noticia do dia, numeros ficticios de "
                  "exemplo) nem dado sensivel (senha, codigo, "
                  "documento): esses eu confiro na hora ou nao "
                  "guardo.")
    return _r(est, "\n".join(linhas), 100,
              "Resumo do guardado: " + "; ".join(partes) + ".")


# ---------------------------------------------------------------- fluxo
def _followup(texto, n, est):
    if len(texto.split()) > 10 or not est.get("ultima"):
        return None
    if not re.search(r"nao entendi|me explica|explica (de novo|"
                     r"melhor|mais simples)|me fala de novo|"
                     r"fala de novo|releia|le de novo|repete", n):
        return None
    ultimo = est["ultima"]
    if ultimo.get("item") not in _ESCOPO:
        return None
    resp = ultimo["resposta"] if re.search(
        r"releia|le de novo|repete|me fala de novo|fala de novo",
        n) else "Mais simples, Danilo: " + ultimo["curto"]
    return {"resposta": resp, "acao": f"memoria_{ultimo['item']}_v160",
            "fonte": "v160-mnemosine", "aprendeu": False,
            "arquivo": None, "item": ultimo["item"], "final": True}


def responder_v160(texto, contexto=None, agora=None):
    """None = fora do escopo v160, fluxo normal segue."""
    t = str(texto or "").strip()
    if not t or _v159 is None:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    sessao = ctx.get("sessao") or ctx.get("conversa_id")
    est = _estado(sessao)
    n = _n(t)
    try:
        r = _followup(t, n, est)
        if r:
            return r
        item = detectar_v160(t)
        pend = est.get("pendente", {}).get("item")
        # anti-loop: item explicito novo expira pendencia antiga
        if item and pend and item != pend:
            est.pop("pendente", None)
            pend = None
        # pendencia aberta completa com a resposta curta
        if pend in _ESCOPO and not item:
            fn = {69: lambda: _69(t, n, est),
                  70: lambda: _70(t, n, est),
                  73: lambda: _73(t, n, est),
                  78: lambda: _78(t, n, est),
                  79: lambda: _79(t, n, est)}.get(pend)
            if fn:
                r = fn()
                if r:
                    return r
            if pend == 75:
                r = _v159._75(t, n, est)
                if r:
                    return _r(est, r["resposta"], 75)
        if item == 100:
            return _100(t, n, est, sessao)
        if item == 99 or (est.get("procedimento_emergencia")
                          and re.search(r"caiu|sem internet|sem net", n)
                          and any(w in n for w in
                                  ("trabalho", "equipe", "emergencia",
                                   "pendente"))
                          and len(t.split()) <= 18):
            r = _v159._99(t, n, est)
            if r:
                return _r(est, r["resposta"], 99)
        if item == 66 or (est.get("procedimento") and re.search(
                r"internet caiu|caiu a internet|sem internet|"
                r"caiu aqui|internet parou|ficou sem net", n)
                and "trabalho" not in n and "equipe" not in n):
            r = _v159._66(t, n, est)
            if r:
                return _r(est, r["resposta"], 66)
        if item == 67 or (est.get("preferencia") and "ceu" in n
                          and "azul" in n):
            tt, nn = t, n
            if item != 67 and not re.search(r"\b(manha|noite)\b", n) \
                    and agora is not None:
                periodo = "manha" if getattr(agora, "hour", 12) < 18 \
                    else "noite"
                tt = f"de {periodo}, " + t
                nn = _n(tt)
            r = _v159._67(tt, nn, est, agora)
            if r:
                return _r(est, r["resposta"], 67)
            if item == 67 and est.get("preferencia"):
                return _r(est, "Guardado e relido, Danilo: "
                          + est["preferencia"]
                          + ". Aplico sem voce precisar lembrar.", 67)
        if item == 69 or (est.get("lista") and any(
                w in n for w in ("ja fiz", "terminei", "conclui"))):
            r = _69(t, n, est)
            if r:
                return r
        if item == 70 or (est.get("formato_trade")
                          and len(_nums(t)) >= 3 and any(
                              w in n for w in ("ficticio", "exemplo",
                                               "formato", "resumo",
                                               "monta"))):
            r = _70(t, n, est)
            if r:
                return r
        if item == 73 or (est.get("projeto") and
                          _n(est["projeto"].get("nome", "")) in n
                          and est["projeto"].get("nome")):
            r = _73(t, n, est)
            if r:
                return r
        if item == 75:
            r = _v159._75(t, n, est)
            if r:
                return _r(est, r["resposta"], 75)
        if item == 78 or (est.get("churrasco")
                          and "cardapio" in n):
            r = _78(t, n, est)
            if r:
                return r
        if item == 79 or (est.get("apelido") and re.search(
                r"\b" + re.escape(_n(est["apelido"]["apelido"]))
                + r"\b", n) and any(
                    w in n for w in ("apelido", "ferramenta", "pega",
                                     "usa", "trabalho", "medir"))):
            r = _79(t, n, est)
            if r:
                return r
        return None
    except Exception:
        item = detectar_v160(t)
        if item:
            return _r(est, "Parei numa etapa desse pedido, Danilo, e "
                      "nao vou inventar o resultado. Me passa o dado "
                      "que falta que retomo daqui, sem repetir o que "
                      "ja guardamos.", item)
        return None
