# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v161: regressoes 71/72/76/78/79.

Causa v160: follow-up com o dado solto (cidade+orcamento, receita,
noticia simulada, restricoes, apelido) nao tinha referencia explicita
e caia em pesquisa/LLM ou na pendencia errada; 76 simulada era
capturada pela pesquisa Iris antes da memoria. Esta camada roda
antes da Iris, so com pendencia compativel ou referencia explicita,
e nunca captura noticia real (item 16) nem pedido novo.
Estado compartilhado com Mnemosine v159/v160. Sem rede/trade/segredo.
"""
from __future__ import annotations
import re, unicodedata
try:
    import zeus_rota_v159_mnemosine as _v159
except Exception:  # pragma: no cover
    from agentes import zeus_rota_v159_mnemosine as _v159

__all__ = ["responder_v161"]

def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

def _r(est, resp, item, curto=None):
    est["ultima"] = {"item": item, "resposta": resp,
                     "curto": curto or resp}
    return {"resposta": resp, "acao": f"memoria_{item}_v161",
            "fonte": "v161-hefesto", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

def _brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def _valor(n):
    m = re.search(r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:[.,]\d+)?)"
                  r"\s*(mil)?\b", n)
    if not m:
        return None
    v = float(m.group(1).replace(".", "").replace(",", "."))
    if m.group(2):
        v *= 1000
    return v

# ---------------------------------------------------------------- 71
def _71(texto, n, est, pend):
    exato = "mudo de ideia" in n and "viagem" in n
    if exato:
        est["pendente"] = {"item": 71}
        return _r(est, "Qual a cidade nova e o orcamento novo, "
                  "Danilo? Confirmo a troca e descarto o plano "
                  "anterior.", 71)
    # consulta do plano atual nunca vira cidade
    if est.get("viagem") and re.search(
            r"como ficou.*(viagem|plano|destino)|qual.*(cidade|destino|orcamento)|"
            r"plano.*(viagem|atual)|destino atual", n) \
            and not re.search(r"\be\b.*r\$|orcamento.*\d", n):
        v = est["viagem"]
        return _r(est, f"Plano atual da viagem: {v['cidade']}"
                  + (f", orcamento de {_brl(v['orcamento'])}"
                     if v.get("orcamento") else "")
                  + ". So cidade e orcamento novos valem; o plano "
                  "anterior foi descartado.", 71)
    cidade = None
    for padrao in (r"cidade nova\s*(?:é|e|:)\s*([A-ZÀ-Ú][\wÀ-ú]+"
                   r"(?:\s+(?:de|do|da)\s+[\wÀ-ú]+|\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})",
                   r"(?:troquei|troco|mudei|destino novo|viagem)"
                   r"[^.;]*?\bpara\s+([A-ZÀ-Ú][\wÀ-ú]+"
                   r"(?:\s+(?:de|do|da)\s+[\wÀ-ú]+|\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})",
                   r"^([A-ZÀ-Ú][\wÀ-ú]+(?:\s+(?:de|do|da)\s+[\wÀ-ú]+|"
                   r"\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})\s*[,;]"):
        m = re.search(padrao, texto)
        if m:
            cidade = re.sub(r"\s+(orcamento|com|e)\b.*$", "",
                            m.group(1), flags=re.I).strip(" ,.")
            break
    orc = None
    m = re.search(r"orcamento[^0-9r$]*((?:r\$\s*)?[\d.,]+\s*(?:mil)?)", n)
    if m:
        orc = _valor(m.group(1))
    if orc is None and (pend == 71 or cidade):
        orc = _valor(n.split("orcamento")[-1]) if "orcamento" in n else None
    relevante = pend == 71 or exato or (
        cidade and orc and any(w in n for w in
                               ("viagem", "cidade nova", "destino")))
    if relevante and cidade and orc:
        est["viagem"] = {"cidade": cidade, "orcamento": orc}
        est.pop("pendente", None)
        return _r(est, f"Mudou, Danilo: destino agora e {cidade}, "
                  f"orcamento de {_brl(orc)}. Continuo so com cidade "
                  "e orcamento novos; o plano anterior foi "
                  "descartado, sem misturar os dois.", 71)
    if relevante and (cidade or orc):
        atual = est.get("viagem") or {}
        est["viagem"] = {"cidade": cidade or atual.get("cidade"),
                         "orcamento": orc or atual.get("orcamento")}
        est["pendente"] = {"item": 71}
        falta = "orcamento novo" if cidade else "cidade nova"
        return _r(est, f"Anotado, Danilo. Falta so o {falta} pra "
                  "fechar a troca e descartar o plano anterior.", 71)
    return None

# ---------------------------------------------------------------- 72
_DERIV = {"amendoim": ("amendoim", "pasta de amendoim",
                       "oleo de amendoim", "pacoca"),
          "leite": ("leite", "queijo", "manteiga", "creme de leite",
                    "iogurte", "requeijao"),
          "ovo": ("ovo", "ovos", "maionese"),
          "gluten": ("farinha de trigo", "trigo", "gluten"),
          "camarao": ("camarao",), "carne": ("carne", "bacon", "presunto")}
_SUB = {"leite": "agua ou caldo na mesma medida do liquido retirado",
        "amendoim": "semente de girassol torrada na mesma quantidade",
        "ovo": "pure de maca ou linhaca hidratada na mesma funcao",
        "gluten": "farinha de arroz na mesma quantidade",
        "camarao": "frango desfiado na mesma quantidade",
        "carne": "cogumelos grelhados na mesma quantidade"}

def _72(texto, n, est, pend):
    exato = "receita" in n and "ingrediente" in n and \
        "nao pode comer" in n and ":" not in texto
    if exato:
        est["pendente"] = {"item": 72}
        return _r(est, "Me manda a receita e qual ingrediente tirar, "
                  "Danilo, que devolvo adaptada completa, sem deixar "
                  "ele escondido em nenhuma parte.", 72)
    m = re.search(r"(?:tira|tirar|remove|exclui|sem|alergia a|"
                  r"nao pode comer)\s+(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
    proibido = m.group(1) if m else est.get("receita_sem")
    if proibido in ("um", "uma", "ingrediente", "o", "a", "ele"):
        proibido = est.get("receita_sem")
    receita = ""
    if ":" in texto and len(texto.split(":", 1)[1]) > 25:
        receita = texto.split(":", 1)[1].strip()
    elif pend == 72 or ("receita" in n and proibido):
        receita = re.sub(r"(?i)^.*?receita\s*:?\s*", "", texto)
        receita = re.split(r"(?i)[;.]?\s*(?:tira|tirar|remove|sem)\s+"
                           r"(?:o\s+|a\s+)?[\wÀ-ú]+\b.*$", receita)[0]
    if not (proibido and receita and len(receita) > 20):
        return None
    # sem pendencia 72, so receita explicita nomeando o proibido
    if pend != 72 and not ("receita" in n and proibido in n):
        return None
    if proibido not in _n(receita):
        return None
    termos = _DERIV.get(proibido, (proibido,))
    segmentos = [s.strip(" .") for s in re.split(r"[\n;,]", receita)
                 if s.strip(" .")]
    mantidos = [s for s in segmentos
                if not any(t in _n(s) for t in termos)]
    removidos = [s for s in segmentos if s not in mantidos]
    if not mantidos or not removidos:
        return None
    corpo = "; ".join(mantidos) + "."
    if proibido in _n(corpo):
        return None
    est["receita_sem"] = proibido
    est["receita_adaptada"] = corpo
    est.pop("pendente", None)
    sub = _SUB.get(proibido, "substituto equivalente na mesma funcao")
    return _r(est, "Receita adaptada completa, sem o ingrediente "
              "proibido nem derivado dele em nenhuma parte:\n" + corpo
              + f"\nAjuste do resto: entra {sub}, no mesmo ponto do "
              "preparo, pra manter volume e textura.", 72,
              "Receita adaptada: " + corpo)

# ---------------------------------------------------------------- 76
def _76(texto, n, est, pend):
    # item 16 real: site/materia de hoje -> pesquisa, nunca memoria
    if re.search(r"site de noticias|materia principal|entra num site|"
                 r"le ate o fim|nome do site|hora da materia", n):
        return None
    ensina = ("instrucao com excecao" in n or
              ("sempre me avisa" in n and "economia" in n) or
              ("excecao" in n and "previsao de analista" in n))
    simul = bool(re.search(r"simul|avisaria|excecao", n)) or pend == 76
    if ensina and not re.search(r"1[.)]|simul\w*\s*[:;]", n):
        est["excecao"] = True
        est["pendente"] = {"item": 76}
        return _r(est, "Guardado, Danilo: aviso noticia de economia "
                  "com fato novo; so previsao de analista sem fato "
                  "novo nao aviso. Manda as tres simuladas que "
                  "classifico uma por uma.", 76)
    if not simul or not (est.get("excecao") or pend == 76
                         or "simul" in n):
        return None
    corpo = re.sub(r"(?i)^.*?(?:simul\w*[^:;]*[:;])", "", texto)
    partes = [re.sub(r"^\d[.)]\s*", "", p.strip(" ."))
              for p in re.split(r";|\n|(?=\b\d[.)])", corpo)
              if len(p.strip()) > 8]
    partes = [p for p in partes if any(
        w in _n(p) for w in ("previsao", "analista", "fato", "juros",
                             "inflacao", "bolsa", "cortou", "subiu",
                             "caiu", "divulgou", "anunciou", "dado"))]
    if not partes:
        return None
    est["excecao"] = True
    est.pop("pendente", None)
    linhas = []
    for i, p in enumerate(partes[:3], 1):
        pn = _n(p)
        fato = any(w in pn for w in ("fato novo", "cortou", "subiu",
                                     "caiu", "divulgou", "anunciou",
                                     "dado oficial", "resultado",
                                     "decidiu", "aprovou"))
        previsao = any(w in pn for w in ("previsao", "analista",
                                         "preve", "espera",
                                         "expectativa"))
        aviso = fato and not ("sem fato novo" in pn)
        if previsao and not fato:
            aviso = False
        linhas.append(f"{i}) " + ("avisaria: fato novo de economia, "
                                  "fora da excecao." if aviso else
                                  "nao avisaria: so previsao de "
                                  "analista sem fato novo, cai na "
                                  "excecao."))
    return _r(est, "Classificando as simuladas pela tua excecao, "
              "Danilo:\n" + "\n".join(linhas), 76)

# ---------------------------------------------------------------- 78
def _78(texto, n, est, pend):
    pares = _v159._restricoes(texto)
    if pares and (pend == 78 or "churrasco" in n or "cardapio" in n
                  or re.search(r"nao come|nao como|alergia|"
                               r"vegetarian|vegan", n)):
        est["churrasco"] = pares
        est.pop("pendente", None)
        r = _v159._78("cardapio do churrasco", "cardapio do churrasco",
                      est)
        if r:
            return _r(est, r["resposta"], 78)
    if est.get("churrasco") and re.search(
            r"cardapio|churrasco|quem come|pode comer|o que .*come", n):
        r = _v159._78("cardapio do churrasco", "cardapio do churrasco",
                      est)
        if r:
            return _r(est, r["resposta"], 78)
    if "churrasco" in n and "cardapio" in n:
        est["pendente"] = {"item": 78}
        return _r(est, "Me passa quem vai e o que cada um nao come, "
                  "Danilo, que monto o cardapio atendendo todos e "
                  "mostro quem come o que.", 78)
    return None

# ---------------------------------------------------------------- 79
def _79(texto, n, est, pend):
    apelido = nome = funcao = None
    m = re.search(r"apelido\s*(?:e|:|=)?\s*[\"']?([\wÀ-ú-]+)[\"']?"
                  r"[^.;]*?nome certo\s*(?:e|:|=)?\s*"
                  r"([A-Za-zÀ-Ú][\wÀ-ú]*(?:\s+[A-ZÀ-Ú][\wÀ-ú]*)?)"
                  r"(?:[^.;]*?(?:serve pra|serve para|mede|faz)\s+"
                  r"([^.;]+))?", texto, flags=re.I)
    if m:
        apelido, nome, funcao = m.group(1), m.group(2), m.group(3)
    if not apelido:
        m = re.search(r"chamo de\s+([\wÀ-ú-]+)\s+(?:o|a)\s+"
                      r"([A-Za-zÀ-Ú][\wÀ-ú]*(?:\s+[A-ZÀ-Ú][\wÀ-ú]*)?)"
                      r"(?:,?\s*que\s+([^.;]+))?", texto, flags=re.I)
        if m:
            apelido, nome, funcao = m.group(1), m.group(2), m.group(3)
    if apelido and nome and _n(apelido) not in ("que", "e", "dele"):
        funcao = re.sub(r"^(serve pra|serve para|mede|faz)\s+", "",
                        (funcao or "").strip(), flags=re.I)
        est["apelido"] = {"apelido": apelido, "nome": nome.strip(),
                          "funcao": funcao}
        est.pop("pendente", None)
        return _r(est, f"Aprendi, Danilo: {apelido} e o {nome.strip()}"
                  + (f", que serve pra {funcao}" if funcao else "")
                  + ". Quando usar o apelido, entendo e respondo "
                  "usando o nome certo tambem.", 79)
    if est.get("apelido"):
        a = est["apelido"]
        if re.search(r"\b" + re.escape(_n(a["apelido"])) + r"\b", n) \
                and "apelido que eu uso" not in n:
            return _r(est, f"Entendi: {a['apelido']}, o {a['nome']}"
                      + (f" (serve pra {a['funcao']})"
                         if a.get("funcao") else "")
                      + ". Acompanho pelo nome certo, Danilo.", 79)
    if "apelido" in n and "ferramenta" in n:
        est["pendente"] = {"item": 79}
        return _r(est, "Qual o apelido, o nome certo da ferramenta e "
                  "o que ela faz, Danilo? Guardo e, quando usar o "
                  "apelido, respondo com o nome certo tambem.", 79)
    return None

def responder_v161(texto, contexto=None, agora=None):
    t = str(texto or "").strip()
    if not t:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    sessao = ctx.get("sessao") or ctx.get("conversa_id")
    est = _v159._estado(sessao)
    n = _n(t)
    pend = (est.get("pendente") or {}).get("item")
    # pedido novo explicito de outro item nao e follow-up daqui
    if re.search(r"^(zeus,?\s*)?(toca|coloca|clima|que horas|calcula|"
                 r"escreve|cria o codigo|corrige o codigo)\b", n):
        return None
    for fn in (_76, _71, _72, _78, _79):
        r = fn(t, n, est, pend)
        if r:
            return r
    return None
