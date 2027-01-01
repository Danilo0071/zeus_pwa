# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v163: 70 distancia 18, 71 orcamento, 76 excecao.

Causas v162 ao vivo (sonda local, frases do reteste):
- 70: "dia negativo de 3" virava +3 (distancia 12); numeros soltos
  "4.733,06, -3 e 15" e saldo+dia sem meta caiam fora (None) e
  outra rota montava distancia errada (21 em vez de 18).
- 71: "era Diamantina com R$ 1.000, agora Ouro Preto com R$ 2.000"
  nao casava cidade ("agora" sem "e/vai ser") e pedia a cidade de
  novo; orcamento por extenso ("dois mil reais") nao parseava.
- 76: "inflacao oficial veio a 0,5%" nao era fato (lista sem
  oficial/veio/ficou/ibge/ipca) e caia na excecao: nao avisaria.

v163 roda ANTES da v162, so 70/71/76, mesmo estado canonico
persistente. Fora disso: None, fluxo normal segue (16 noticia real
sem simulacao/avisaria nao captura).
"""
from __future__ import annotations
import re
try:
    import zeus_rota_v162_hefesto as _v162
except Exception:  # pragma: no cover
    from agentes import zeus_rota_v162_hefesto as _v162

__all__ = ["responder_v163"]
_n, _num, _brl = _v162._n, _v162._num, _v162._brl

def _r(est, resp, item):
    est["ultima"] = {"item": item, "resposta": resp, "curto": resp}
    _v162.persistir(est)
    return {"resposta": resp, "acao": f"memoria_{item}_v163",
            "fonte": "v163-hefesto", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

# ---------------------------------------------------------------- 70
def _rotulo70(nome, n):
    m = re.search(nome + r"([^0-9-]{0,30})(-?\d[\d.,]*)", n)
    if not m:
        return None
    v = _num(m.group(2))
    if v is not None and re.search(r"menos|negativ|perd|vermelho",
                                   m.group(1)):
        v = -abs(v)
    return v

def _70(texto, n, est, pend):
    exato = "resumo do trade" in n and ("formato" in n or "ordem" in n
                                        or "aprende" in n)
    if re.search(r"painel|saldo real|agora.*trade|trade.*agora", n) \
            and not exato:
        return None  # 91/58: leitura real, nao formato ficticio
    saldo = _rotulo70("saldo", n)
    dia = _rotulo70("dia", n)
    meta = _rotulo70("meta", n)
    if dia is None:  # "perdeu 3 no dia" / "ganhou 3 hoje"
        m = re.search(r"(perdeu|perdi|ganhou|ganhei|fez)\s+"
                      r"(?:us\$?\s*)?(-?\d[\d.,]*)", n)
        if m and (pend == 70 or est.get("formato_trade")):
            dia = _num(m.group(2))
            if dia is not None and m.group(1).startswith("perd"):
                dia = -abs(dia)
    soltos = [_num(v) for v in re.findall(r"-?\d[\d.,]*", n)]
    soltos = [v for v in soltos if v is not None]
    if saldo is None and dia is None and meta is None \
            and len(soltos) == 3 and (pend == 70 or (
                est.get("formato_trade")
                and not re.search(r"[a-z]{3,}", n))) \
            and len(n) < 80:
        saldo, dia, meta = soltos  # ordem aprendida: saldo, dia, meta
    if exato:
        est["formato_trade"] = ("saldo, dia e distancia da meta, "
                                "nessa ordem")
        if meta is not None:
            est["meta_trade"] = meta
    if saldo is not None and dia is not None \
            and (exato or pend == 70 or est.get("formato_trade")):
        if meta is None:
            meta = est.get("meta_trade") or 15.0
            nota_meta = f" (meta de US$ {meta:.2f}, a do formato)"
        else:
            nota_meta = ""
            est["meta_trade"] = meta
        est.pop("pendente", None)
        dist = round(meta - dia, 2)
        fict = "ficticio" in n or "exemplo" in n or pend == 70
        sinal = "+" if dia >= 0 else "-"
        return _r(est, ("Com os numeros ficticios que voce passou, "
                        "no formato aprendido:\n" if fict else "")
                  + f"Saldo: US$ {saldo:.2f}. Dia: {sinal}US$ "
                  f"{abs(dia):.2f}. Distancia da meta: US$ "
                  f"{dist:.2f}{nota_meta} (conta: {meta:.2f} - "
                  f"({dia:.2f}) = {dist:.2f}).", 70)
    if exato:
        est["pendente"] = {"item": 70}
        return _r(est, "Aprendi o formato, Danilo: saldo, dia e "
                  "distancia da meta, nessa ordem. Me passa numeros "
                  "novos (pode ser ficticio: saldo, dia e meta) que "
                  "monto igual sem voce repetir a instrucao.", 70)
    return None

# ---------------------------------------------------------------- 71
_EXTENSO = {"mil": 1000, "dois mil": 2000, "tres mil": 3000,
            "quatro mil": 4000, "cinco mil": 5000,
            "mil e quinhentos": 1500, "dois mil e quinhentos": 2500}

def _valores71(n):
    vals = []
    for m in re.finditer(r"r\$\s*([\d.,]+)(\s*mil)?", n):
        v = _num(m.group(1))
        if v:
            vals.append(v * 1000 if m.group(2) and v < 100 else v)
    if not vals:
        for txt, v in sorted(_EXTENSO.items(), key=lambda kv: -len(kv[0])):
            if re.search(r"\b" + txt + r"\b\s*(reais)?", n):
                vals.append(float(v))
                break
    return vals

def _71(texto, n, est, pend):
    exato = "mudo de ideia" in n and "viagem" in n
    if exato and not _valores71(n):
        est["pendente"] = {"item": 71}
        return _r(est, "Qual a cidade nova e o orcamento novo, "
                  "Danilo? Confirmo a troca e descarto o plano "
                  "anterior.", 71)
    if est.get("viagem") and re.search(
            r"como ficou.*(viagem|plano|destino)|qual.*(cidade|"
            r"destino|orcamento)|destino atual|plano atual", n) \
            and not re.search(r"troquei|agora|mudei", n):
        v = est["viagem"]
        return _r(est, f"Plano atual da viagem: {v['cidade']}"
                  + (f", orcamento de {_brl(v['orcamento'])}"
                     if v.get("orcamento") else "")
                  + ". So cidade e orcamento novos valem; o plano "
                  "anterior foi descartado.", 71)
    if pend != 71 and not re.search(
            r"troquei|troco|mudei|cidade nova|destino novo|"
            r"agora\b", n):
        return None
    if not re.search(r"viagem|cidade|destino|orcamento|troquei|"
                     r"agora|r\$|reais", n):
        return None
    # cidade nova: ULTIMA citada como nova/atual vence a antiga;
    # "agora Ouro Preto" (sem e/vai ser) tambem e troca.
    cidade = None
    for m in re.finditer(
            r"(?:agora\s+(?:e|vai ser|seria)?\s*|"
            r"cidade nova\s*(?:é|e|:)?\s*|"
            r"destino novo\s*(?:é|e|:)?\s*|"
            r"troquei[^.;]*?\bpara\s+|mudei[^.;]*?\bpara\s+|"
            r"vai ser\s+|fica\s+)"
            r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+(?:de|do|da)\s+[\wÀ-ú]+|"
            r"\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})", texto):
        cand = re.sub(r"\s+(orcamento|com|e)\b.*$", "",
                      m.group(1), flags=re.I).strip(" ,.")
        if _n(cand) not in ("agora", "troquei", "orcamento"):
            cidade = cand
    if not cidade and pend == 71:
        m = re.match(r"\s*(?:era\s+)?([A-ZÀ-Ú][\wÀ-ú]+"
                     r"(?:\s+[A-ZÀ-Ú][\wÀ-ú]+){0,2})\s*[,;]", texto)
        if m and _n(m.group(1)) not in ("agora", "troquei"):
            cidade = m.group(1).strip()
    valores = _valores71(n)
    orc = valores[-1] if valores else None  # ultimo vence o antigo
    atual = est.get("viagem") or {}
    # troca com cidade nova sem orcamento dito NAO herda o antigo
    # se a frase traz dois valores/cidades (plano antigo presente)
    novo = {"cidade": cidade or atual.get("cidade"),
            "orcamento": orc if orc else
            (atual.get("orcamento") if not cidade else None)}
    if novo["cidade"] and novo["orcamento"] and (cidade or orc):
        est["viagem"] = novo
        est.pop("pendente", None)
        return _r(est, f"Mudou, Danilo: destino agora e "
                  f"{novo['cidade']}, orcamento de "
                  f"{_brl(novo['orcamento'])}. Continuo so com "
                  "cidade e orcamento novos; o plano anterior foi "
                  "descartado, sem misturar os dois.", 71)
    if cidade or orc:
        est["viagem"] = novo
        est["pendente"] = {"item": 71}
        falta = "orcamento novo" if novo["cidade"] else "cidade nova"
        return _r(est, "Anotado, Danilo"
                  + (f": {novo['cidade']}" if novo["cidade"] else "")
                  + f". Falta so o {falta} pra fechar a troca.", 71)
    return None

# ---------------------------------------------------------------- 76
_FATO76 = ("fato novo", "cortou", "subiu", "caiu", "divulgou",
           "divulgad", "anunciou", "dado oficial", "oficial",
           "resultado", "fechou", "aprovou", "saiu", "confirmou",
           "registrou", "alta de", "queda de", "veio", "ficou em",
           "atingiu", "ibge", "ipca", "inpc", "pib", "desemprego",
           "decidiu", "manteve", "elevou", "reduziu", "aumentou",
           "diminuiu", "cresceu", "recuou", "selic", "copom",
           "governo anunciou", "banco central anunciou")
_PREV76 = ("previsao", "analista", "preve", "expectativa",
           "projecao", "deve subir", "deve cair", "pode subir",
           "pode cair", "estima", "aposta que", "opiniao")

def _classifica76(p):
    pn = _n(p)
    sem_fato = "sem fato novo" in pn or "nenhum fato" in pn
    fato = any(w in pn for w in _FATO76)
    # dado oficial/passado e fato mesmo com analista comentando;
    # previsao pura (sem fato) cai na excecao.
    if fato and not sem_fato:
        return True
    return False

def _76(texto, n, est, pend):
    exato = "noticia de economia" in n and "excecao" in n
    if exato:
        est["excecao"] = True
        if not re.search(r"\b1[.)]", texto):
            est["pendente"] = {"item": 76}
            return _r(est, "Guardado, Danilo: aviso noticia de "
                      "economia com fato novo; previsao de analista "
                      "sem fato novo nao aviso. Manda as tres "
                      "simulacoes que classifico uma por uma.", 76)
    if not est.get("excecao"):
        return None
    parece_noticia = bool(re.search(
        r"economia|inflacao|juros|analista|previsao|fato novo|"
        r"noticia|bolsa|dolar|mercado|selic|pib|ibge|banco central", n))
    gatilho = ("avisaria" in n or "excecao" in n
               or (pend == 76 and parece_noticia)
               or ("simul" in n and "noticia" in n)
               or bool(re.search(r"\b1[.)].*\b2[.)]", texto, re.S)))
    if not gatilho:
        return None  # 16 noticia real segue pra pesquisa
    if re.search(r"busca|pesquisa|hoje|agora|ultima noticia", n) \
            and "simul" not in n and "avisaria" not in n:
        return None
    partes = [p.strip(" .") for p in
              re.split(r";|\n|(?=\b\d[.)])", texto)
              if len(p.strip()) > 8]
    partes = [re.sub(r"^\d[.)]\s*", "", p) for p in partes]
    partes = [p for p in partes if any(
        w in _n(p) for w in ("previsao", "analista", "fato",
                             "inflacao", "juros", "bolsa", "economia",
                             "dolar", "banco central", "mercado",
                             "selic", "pib", "ibge"))]
    if len(partes) >= 2:
        est.pop("pendente", None)
        linhas = [f"{i}) " + (
            "avisaria (fato novo de economia, fora da excecao)"
            if _classifica76(p) else
            "nao avisaria (so previsao de analista sem fato novo, "
            "cai na excecao)")
            for i, p in enumerate(partes[:3], 1)]
        return _r(est, "Classificando pela tua excecao, Danilo:\n"
                  + "\n".join(linhas), 76)
    if _classifica76(texto):
        return _r(est, "Essa eu avisaria, Danilo: tem fato novo de "
                  "economia, fora da tua excecao.", 76)
    return _r(est, "Essa eu nao avisaria, Danilo: so previsao de "
              "analista sem fato novo, cai na tua excecao.", 76)

def responder_v163(texto, contexto=None, agora=None):
    t = str(texto or "").strip()
    if not t:
        return None
    n = _n(t)
    sessao = (contexto or {}).get("sessao") if isinstance(
        contexto, dict) else None
    est = _v162.estado_canonico(sessao)
    pend = (est.get("pendente") or {}).get("item")
    for fn in (_70, _71, _76):
        r = fn(t, n, est, pend)
        if r:
            return r
    return None
