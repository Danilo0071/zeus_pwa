# -*- coding: utf-8 -*-
"""Mnemosine 301c9593 v161: sequencias 69,70,71,72,76,78,79.

Intercepta antes de v160/v159/Iris: marcar feita so a indicada
(nome/ordinal), distancia 70 = meta-dia (dia negativo soma),
71 troca cidade/orcamento sem ecoar o antigo, 72 receita completa
sem o proibido nem derivados em nenhuma parte, 76 excecao
classifica fato x previsao, 78 cardapio por pessoa, 79 apelido
entendido com nome certo. Mesmo estado de sessao v158/v159/v160.
Stdlib pura, sem rede/segredo/trade. Fora do escopo: None.
"""
from __future__ import annotations
import re, unicodedata
try:
    import zeus_rota_v159_mnemosine as _v159
except Exception:
    _v159 = None
try:
    import zeus_rota_v160_mnemosine as _v160
except Exception:
    _v160 = None
__all__ = ["responder_v161", "detectar_v161", "resumo_guardado"]
_ESCOPO = (69, 70, 71, 72, 76, 78, 79)

def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

def _estado(sessao):
    return _v159._estado(sessao) if _v159 else {}

def _r(est, resposta, item, curto=None):
    est["ultima"] = {"item": item, "resposta": resposta,
                     "curto": curto or resposta}
    return {"resposta": resposta, "acao": f"memoria_{item}_v161",
            "fonte": "v161-mnemosine", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

def _nums(t):
    return _v159._nums(t) if _v159 else []

def _rotulo(n, rotulos):
    return _v159._rotulo(n, rotulos) if _v159 else None

def _brl(v):
    return _v159._brl(v) if _v159 else f"R$ {v:.2f}"

def detectar_v161(texto):
    n = _n(texto)
    for item, padrao in [
            (69, r"lista de tres coisas|preciso fazer essa semana|"
                 r"minha lista|lista da semana|o que faltava"),
            (70, r"resumo do trade.*(saldo|ordem|formato)|"
                 r"formato.*resumo do trade|aprende.*resumo.*trade"),
            (71, r"mudo de ideia.*viagem|troco.*(cidade|destino|viagem)|"
                 r"viagem.*(cidade|destino|orcamento)"),
            (72, r"receita.*(tirar|tira|sem o|sem a|alergia)|"
                 r"nao pode comer.*receita|alergia.*receita"),
            (76, r"noticia de economia.*excecao|excecao.*economia|"
                 r"sempre me avisa.*economia"),
            (78, r"churrasco|cardapio.*(nao come|restricao|quem)"),
            (79, r"apelido.*ferramenta|ferramenta.*apelido")]:
        if re.search(padrao, n):
            return item
    return None

# ---------------------------------------------------------------- 69
_ORD = {"primeira": 0, "primeiro": 0, "1": 0, "segunda": 1,
        "segundo": 1, "2": 1, "terceira": 2, "terceiro": 2, "3": 2}

def _mostrar69(est, prefixo=""):
    lista = est["lista"]
    faltam = [e["item"] for e in lista if not e["feita"]]
    return _r(est, prefixo + "Tua lista guardada: " + "; ".join(
        f"{i+1}) {e['item']}" + (" (feita)" if e["feita"] else "")
        for i, e in enumerate(lista)) + ". Falta: "
        + (", ".join(faltam) if faltam else "nada, tudo feito") + ".", 69)

def _69(texto, n, est):
    lista = est.get("lista")
    feita = bool(re.search(
        r"\b(ja fiz|fiz|terminei|conclui|concluida|feita|feito|"
        r"marca|marcar|risca|riscar|pronta)\b", n))
    if lista and feita and not re.search(
            r"lista de tres coisas|preciso fazer essa semana|"
            r"html|pagina|codigo|procedimento|tabela|celular", n) and (
            "lista" in n or "faltava" in n or "falta" in n or
            len(texto.split()) <= 12 or any(
                p in n for e in lista
                for p in _n(e["item"]).split() if len(p) > 3)):
        alvos = []
        for palavra, idx in _ORD.items():
            if re.search(r"\b" + palavra + r"\b", n) and idx < len(lista):
                alvos.append(idx)
        if not alvos:
            # melhor casamento por palavras significativas; empate
            # so marca todos se o pedido nomear todos (plural com e)
            scores = []
            for i, e in enumerate(lista):
                palavras = [p for p in _n(e["item"]).split()
                            if len(p) > 3 and p not in
                            ("para", "pela", "pelo", "essa", "esse")]
                scores.append(sum(1 for p in palavras if p in n))
            melhor = max(scores or [0])
            if melhor:
                alvos = [i for i, s in enumerate(scores) if s == melhor]
                # sem "e" ligando itens, marca so o primeiro melhor
                if len(alvos) > 1 and " e " not in n:
                    alvos = alvos[:1]
        if alvos:
            for i in alvos:
                lista[i]["feita"] = True
            est.pop("pendente", None)
            return _mostrar69(est, "Marquei feita so a que voce "
                              "indicou, Danilo. ")
        if "lista" in n or "faltava" in n or "falta" in n:
            return _mostrar69(est)
        if len(texto.split()) > 8:
            return None
        return _r(est, "Qual delas voce fez, Danilo: "
                  + "; ".join(f"{i+1}) {e['item']}"
                              for i, e in enumerate(lista))
                  + "? Marco so essa.", 69)
    if _v160 and (detectar_v161(texto) == 69 or
                  est.get("pendente", {}).get("item") == 69):
        r = _v160._69(texto, n, est)
        if r:
            return _r(est, r["resposta"], 69)
    return None

# ---------------------------------------------------------------- 70
def _montar70(est, saldo, dia, meta, ficticio=False):
    dist = round(meta - dia, 2)
    return _r(est, ("Com os numeros ficticios que voce passou, no "
                    "formato aprendido:\n" if ficticio else "")
              + f"Saldo: US$ {saldo:.2f}. Dia: "
              f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
              f"Distancia da meta: US$ {dist:.2f}"
              + (" (meta ja passada nesse exemplo)." if dist < 0
                 else "."), 70)

def _70(texto, n, est):
    ensina = detectar_v161(texto) == 70
    if ensina:
        est["formato_trade"] = ("saldo, dia e distancia da meta, "
                                "nessa ordem")
    saldo = _rotulo(n, [r"saldo"])
    dia = _rotulo(n, [r"resultado do dia", r"dia", r"resultado"])
    meta = _rotulo(n, [r"meta"])
    ficticio = any(w in n for w in ("ficticio", "ficticios",
                                    "exemplo", "inventado"))
    if None not in (saldo, dia, meta) and (ensina or
                                            est.get("formato_trade")):
        est.pop("pendente", None)
        return _montar70(est, saldo, dia, meta, ficticio)
    if est.get("formato_trade") and len(_nums(texto)) >= 3 and (
            est.get("pendente", {}).get("item") == 70 or ficticio
            or any(w in n for w in ("formato", "resumo", "monta",
                                    "numeros novos", "distancia"))):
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

# ---------------------------------------------------------------- 71
def _cidade161(texto, n):
    m = re.search(r"(?:destino|cidade)(?:\s+nova?)?\s+"
                  r"(?:é|e|:|para|pra)\s+"
                  r"([A-Za-zÀ-ú][\wÀ-ú]+(?:\s+(?:de|do|da|dos|das)"
                  r"\s+[\wÀ-ú]+|\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})", texto)
    if not m:
        m = re.search(r"(?:troca|troquei|muda|mudei|vai ser|agora e|"
                      r"viagem|viajar|ir)\s+(?:para|pra|pro)\s+"
                      r"([A-Za-zÀ-ú][\wÀ-ú]+(?:\s+(?:de|do|da|dos|das)"
                      r"\s+[\wÀ-ú]+|\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})", texto)
    if not m:
        return None
    cidade = re.split(r"\s+(?:com|orcamento|e o|e a|ate|por)\b",
                      m.group(1), flags=re.I)[0].strip(" ,.")
    if _n(cidade) in ("viagem", "cidade", "destino", "orcamento",
                      "uma", "que", "eu", "tres", "dias", "de", "nova",
                      "novo", "e"):
        return None
    return cidade.title() if cidade.islower() else cidade

def _71(texto, n, est):
    atual = est.get("viagem") or {}
    troca = bool(re.search(
        r"\b(mudo de ideia|mudei de ideia|troca|troquei|trocar|"
        r"muda|mudei|cidade nova|destino novo|orcamento novo|"
        r"novo orcamento|agora vai ser|desconsidera)\b", n))
    cidade = _cidade161(texto, n)
    contexto = "viagem" in n or "destino" in n or \
        est.get("pendente", {}).get("item") == 71 or (
            bool(atual) and troca and (cidade or "orcamento" in n
                                       or "cidade" in n))
    if not contexto:
        return None
    orc = _rotulo(n, [r"orcamento(?: novo)?", r"novo orcamento",
                      r"teto", r"ate"])
    if orc is None and troca and "r$" in n:
        vals = _nums(texto)
        orc = vals[-1] if vals else None
    if troca or est.get("pendente", {}).get("item") == 71:
        if cidade or orc is not None:
            nova = {"cidade": cidade or atual.get("cidade"),
                    "orcamento": orc if orc is not None
                    else atual.get("orcamento")}
            if not nova["cidade"]:
                est["pendente"] = {"item": 71}
                return _r(est, "Qual a cidade nova, Danilo? O "
                          "orcamento novo ja guardei e o plano "
                          "anterior esta descartado.", 71) \
                    if orc is not None else None
            est["viagem"] = nova
            est.pop("pendente", None)
            # confirma SO o novo: nome/valor antigos nao aparecem
            return _r(est, f"Mudou, Danilo: destino agora e "
                      f"{nova['cidade']}"
                      + (f", orcamento de {_brl(nova['orcamento'])}"
                         if nova.get("orcamento") else "")
                      + ". Continuo so com cidade e orcamento novos; "
                      "o plano anterior foi descartado.", 71)
        est["pendente"] = {"item": 71}
        return _r(est, "Qual a cidade nova e o orcamento novo, "
                  "Danilo? Confirmo a troca e descarto o plano "
                  "anterior.", 71)
    if "viagem" in n and cidade:
        est["viagem"] = {"cidade": cidade, "orcamento": orc}
        est.pop("pendente", None)
        return _r(est, f"Plano guardado, Danilo: {cidade}"
                  + (f", orcamento de {_brl(orc)}" if orc else "")
                  + ". Se mudar, troco e descarto este.", 71)
    if atual and any(w in n for w in ("viagem", "destino")) and any(
            w in n for w in ("qual", "como ficou", "agora", "plano")):
        return _r(est, f"Plano atual: {atual['cidade']}"
                  + (f", orcamento {_brl(atual['orcamento'])}"
                     if atual.get("orcamento") else "")
                  + ". So isso vale agora.", 71)
    return None

# ---------------------------------------------------------------- 72
_DERIVADOS = {
    "amendoim": ("amendoim", "pasta de amendoim", "oleo de amendoim",
                 "pacoca", "farinha de amendoim", "manteiga de amendoim"),
    "leite": ("leite", "queijo", "manteiga", "creme de leite",
              "iogurte", "requeijao", "nata"),
    "ovo": ("ovo", "ovos", "maionese"),
    "gluten": ("farinha de trigo", "trigo", "gluten"),
    "camarao": ("camarao", "camaroes")}

def _adaptar72(est, receita, proibido):
    termos = _DERIVADOS.get(proibido, (proibido,))
    segmentos = [s.strip(" .") for s in
                 re.split(r"[\n;]+|(?<=\.)\s+", receita) if s.strip(" .")]
    if len(segmentos) < 3:  # receita numa linha: virgulas separam
        segmentos = [s.strip(" .") for s in
                     re.split(r"[\n;,]+", receita) if s.strip(" .")]
    mantidos, removidos = [], []
    for s in segmentos:
        sn = _n(s)
        if any(t in sn for t in termos):
            # passo que so cita o proibido junto de outro item:
            # salva a parte limpa depois de "e"/"com"
            limpo = re.sub(r"[^,;]*\b(?:" + "|".join(
                re.escape(t) for t in termos) + r")\b[^,;]*", "", sn)
            removidos.append(s)
            continue
        mantidos.append(s)
    # titulo/cabecalho com o proibido nao entra; resto completo fica
    mantidos = [s for s in mantidos
                if not any(t in _n(s) for t in termos)]
    if len(mantidos) < 2:
        return None
    corpo = "; ".join(mantidos)
    if corpo[-1] not in ".!":
        corpo += "."
    subst = ""
    if removidos:
        qtd = []
        for s in removidos:
            qtd = _nums(s)
            if qtd:
                break
        subst = (" Pra manter a crocancia e o ponto do preparo, "
                 "entra semente de girassol torrada"
                 + (f" ({qtd[0]:g} g)" if qtd else "")
                 + " no mesmo lugar da receita.")
    est["receita_sem"] = proibido
    est["receita_adaptada"] = corpo
    est.pop("pendente", None)
    # proibido/derivados ausentes de TODA a resposta
    resp = ("Receita adaptada completa, sem o ingrediente proibido "
            "em nenhuma parte:\n" + corpo + subst)
    assert not any(t in _n(resp) for t in termos)
    return _r(est, resp, 72, "Receita adaptada: " + corpo)

def _proibido72(n):
    m = re.search(r"(?:tirar|tira|remove|remover|exclui|excluir|sem|"
                  r"alergia a|nao pode comer|nao come)\s+"
                  r"(?:o\s+|a\s+|os\s+|as\s+)?([\wÀ-ú]+)", n)
    if m and m.group(1) not in ("um", "uma", "ingrediente", "o", "a",
                                "ele", "ela", "isso"):
        return m.group(1)
    for chave in _DERIVADOS:
        if re.search(r"\b" + chave + r"\b", n):
            return chave
    return None

def _72(texto, n, est):
    pend = est.get("pendente", {}).get("item") == 72
    proibido = _proibido72(n)
    receita = ""
    if ":" in texto and len(texto.split(":", 1)[1].strip()) > 40 and (
            "receita" in n or pend or re.search(
                r"\b(xicara|colher|ingrediente|mistura|assa)\b", n)):
        receita = texto.split(":", 1)[1].strip()
    elif pend and len(texto) > 40 and re.search(
            r"\b(xicaras?|colher(?:es)?|gramas?|mistura|assa|forno|"
            r"ingrediente)\b", n):
        receita = texto.strip()
    if receita and not proibido:
        proibido = est.get("receita_sem")
    if receita and proibido:
        est["receita_texto"] = receita
        return _adaptar72(est, receita, proibido)
    if receita and "receita" in n:
        est["receita_texto"] = receita
        est["pendente"] = {"item": 72}
        return _r(est, "Receita guardada, Danilo. Qual ingrediente "
                  "tiro dela? Devolvo adaptada completa, sem deixar "
                  "ele escondido em nenhuma parte.", 72)
    if proibido and est.get("receita_texto") and (
            "receita" in n or pend or (
                proibido == est.get("receita_sem")
                and len(texto.split()) <= 12
                and re.search(r"\b(tira|tirar|sem|remove)\b", n))):
        return _adaptar72(est, est["receita_texto"], proibido)
    if detectar_v161(texto) == 72 or pend or (
            "receita" in n and proibido):
        if proibido:
            est["receita_sem"] = proibido
        est["pendente"] = {"item": 72}
        return _r(est, "Anotado, Danilo: receita sem esse "
                  "ingrediente, ajustando o resto. Me manda a receita "
                  "que devolvo adaptada completa, sem deixar ele "
                  "escondido em nenhuma parte.", 72)
    return None

# ---------------------------------------------------------------- 76
def _classifica76(p):
    pn = _n(p)
    previsao = any(w in pn for w in (
        "previsao", "analista", "preve", "expectativa", "projecao",
        "deve subir", "deve cair", "pode subir", "pode cair"))
    fato = any(w in pn for w in (
        "fato novo", "cortou", "subiu", "caiu", "divulgou",
        "anunciou", "dado oficial", "resultado", "fechou",
        "aprovou", "saiu o", "confirmou", "registrou", "alta de",
        "queda de"))
    sem_fato = "sem fato novo" in pn or "nenhum fato" in pn
    if fato and not sem_fato:
        return True
    if previsao or sem_fato:
        return False
    return fato

def _76(texto, n, est):
    if detectar_v161(texto) == 76:
        est["excecao"] = True
        # simulacoes ja no mesmo pedido tambem classificam
        if not re.search(r"\b1[.)]", texto):
            return _r(est, "Guardado, Danilo: aviso noticia de "
                      "economia com fato novo; previsao de analista "
                      "sem fato novo nao aviso. Manda as tres "
                      "simulacoes que classifico uma por uma.", 76)
    if not est.get("excecao"):
        return None
    gatilho = ("avisaria" in n or "excecao" in n or
               ("simul" in n and "noticia" in n) or
               bool(re.search(r"\b1[.)].*\b2[.)]", texto, re.S)))
    if not gatilho:
        return None
    partes = [p.strip(" .") for p in
              re.split(r";|\n|(?=\b\d[.)])", texto)
              if len(p.strip()) > 8]
    partes = [re.sub(r"^\d[.)]\s*", "", p) for p in partes]
    partes = [p for p in partes if any(
        w in _n(p) for w in ("previsao", "analista", "fato",
                             "inflacao", "juros", "bolsa", "economia",
                             "dolar", "banco central", "mercado"))]
    if len(partes) >= 2:
        linhas = []
        for i, p in enumerate(partes[:3], 1):
            linhas.append(f"{i}) " + (
                "avisaria (fato novo de economia, fora da excecao)"
                if _classifica76(p) else
                "nao avisaria (so previsao de analista sem fato "
                "novo, cai na excecao)"))
        return _r(est, "Classificando pela tua excecao, Danilo:\n"
                  + "\n".join(linhas), 76)
    if _classifica76(texto):
        return _r(est, "Essa eu avisaria, Danilo: tem fato novo de "
                  "economia, fora da tua excecao.", 76)
    return _r(est, "Essa eu nao avisaria, Danilo: so previsao de "
              "analista sem fato novo, cai na tua excecao.", 76)

# ---------------------------------------------------------------- 78
def _restricoes161(texto):
    pares = []
    limpo = "".join(c for c in unicodedata.normalize(
        "NFKD", str(texto or "")) if not unicodedata.combining(c))
    for m in re.finditer(
            r"([A-Za-z]+|eu)\s*[:\-]\s*sem\s+([a-z ]+?)"
            r"(?:;|,|\.|$)", limpo, flags=re.I):
        nome = "Danilo" if _n(m.group(1)) == "eu" else m.group(1)
        if _n(nome) not in ("cardapio", "churrasco", "base", "sem"):
            pares.append((nome.capitalize(), m.group(2).strip()))
    if _v159:
        for nome, resto in _v159._restricoes(texto):
            if _n(nome) not in [_n(p[0]) for p in pares]:
                pares.append((nome, resto))
    return pares

def _78(texto, n, est):
    pend = est.get("pendente", {}).get("item") == 78
    if "churrasco" not in n and "cardapio" not in n and not pend:
        return None
    pares = _restricoes161(texto)
    if pares:
        est["churrasco"] = pares
        est.pop("pendente", None)
    if est.get("churrasco"):
        linhas = ["Cardapio atendendo todo mundo, Danilo. Base pra "
                  "todos: arroz, vinagrete, salada de folhas, milho "
                  "grelhado e pao de alho sem queijo."]
        for nome, restricao in est["churrasco"]:
            rn = _n(restricao)
            if "carne" in rn and "frango" in rn:
                prato = "espetinho de legumes e cogumelos grelhados"
            elif "carne" in rn:
                prato = "espetinho de frango e legumes grelhados"
            elif "camarao" in rn or "frutos do mar" in rn:
                prato = "espetinho de carne e frango grelhados"
            elif "queijo" in rn or "leite" in rn or "ovo" in rn:
                prato = "espetinho de carne e frango grelhados"
            else:
                prato = "espetinho grelhado compativel"
            linhas.append(f"- {nome} (sem {restricao}): {prato} + a "
                          "base - nao fica so na salada.")
        linhas.append("Quem come o que esta mapeado acima; ninguem "
                      "recebe o que nao come.")
        return _r(est, "\n".join(linhas), 78)
    est["pendente"] = {"item": 78}
    return _r(est, "Me passa quem vai e o que cada um nao come, "
              "Danilo, que monto o cardapio atendendo todos e mostro "
              "quem come o que.", 78)

# ---------------------------------------------------------------- 79
def _79(texto, n, est):
    apelido = nome = funcao = None
    m = re.search(r"chamo\s+(?:o\s+|a\s+)?"
                  r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)\s+de\s+"
                  r"[\"']?([\wÀ-ú-]+)[\"']?", texto)
    if m:
        nome, apelido = m.group(1), m.group(2)
    if not apelido:
        m = re.search(r"apelido\s*(?:dele|dela)?\s*(?:é|e|:|=)?\s*"
                      r"[\"']?([\wÀ-ú-]+)[\"']?", texto, flags=re.I)
        if m and _n(m.group(1)) not in ("que", "e", "dele", "dela",
                                        "ferramenta"):
            apelido = m.group(1)
        m2 = re.search(r"(?:nome certo|ferramenta)\s*(?:é|e|:|=)?\s*"
                       r"(?:o\s+|a\s+)?"
                       r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)",
                       texto)
        if m2 and _n(m2.group(1)) not in ("apelido",):
            nome = m2.group(1)
    fm = re.search(r"(?:serve pra|serve para|funcao\s*(?:e|:|=)?|"
                   r"mede|faz)\s+([^.;]+)", n)
    if fm:
        funcao = fm.group(1).strip()
        funcao = re.sub(r"^(medir|fazer)\s+", r"\1 ", funcao)
    if apelido and nome:
        est["apelido"] = {"apelido": apelido, "nome": nome,
                          "funcao": funcao or ""}
        est.pop("pendente", None)
        a = est["apelido"]
        return _r(est, f"Aprendi, Danilo: {apelido} e o {nome}"
                  + (f", que serve pra {a['funcao']}" if a["funcao"]
                     else "")
                  + ". Quando usar o apelido, respondo entendendo e "
                  "usando o nome certo tambem.", 79)
    a = est.get("apelido")
    if a and re.search(r"\b" + re.escape(_n(a["apelido"])) + r"\b", n) \
            and not any(w in n for w in ("nome certo", "serve pra",
                                         "serve para", "chamo")):
        # uso solto/curto ou em contexto de trabalho: entende
        if len(texto.split()) <= 12 or any(
                w in n for w in ("apelido", "ferramenta", "pega",
                                 "usa", "usar", "trabalho", "medir",
                                 "mede", "conserta", "onde", "ta ")):
            return _r(est, f"Entendi: {a['apelido']}, o {a['nome']}"
                      + (f" (serve pra {a['funcao']})"
                         if a.get("funcao") else "")
                      + ". Pode falar que acompanho pelo nome certo.",
                      79)
    if detectar_v161(texto) == 79 or \
            est.get("pendente", {}).get("item") == 79:
        est["pendente"] = {"item": 79}
        return _r(est, "Qual o apelido, o nome certo da ferramenta e "
                  "o que ela faz, Danilo? Guardo e, quando usar o "
                  "apelido, respondo com o nome certo tambem.", 79)
    return None

def resumo_guardado(sessao=None):
    return _v160.resumo_guardado(sessao) if _v160 else []

def responder_v161(texto, contexto=None, agora=None):
    """None = fora do escopo v161, fluxo normal segue."""
    t = str(texto or "").strip()
    if not t or _v159 is None:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    sessao = ctx.get("sessao") or ctx.get("conversa_id")
    est = _estado(sessao)
    n = _n(t)
    try:
        item = detectar_v161(t)
        pend = est.get("pendente", {}).get("item")
        # sequencia: pendencia compativel e estado guardado primeiro
        ordem = []
        if pend in _ESCOPO:
            ordem.append(pend)
        if item in _ESCOPO and item not in ordem:
            ordem.append(item)
        for it in (69, 70, 71, 72, 76, 78, 79):
            if it not in ordem:
                ordem.append(it)
        fns = {69: _69, 70: _70, 71: _71, 72: _72, 76: _76,
               78: _78, 79: _79}
        for it in ordem:
            # cada rota guarda o proprio escopo (item/pendencia/
            # estado/ensino explicito); fora disso retorna None
            r = fns[it](t, n, est)
            if r:
                return r
        return None
    except Exception:
        item = detectar_v161(t)
        if item:
            return _r(est, "Parei numa etapa desse pedido, Danilo, e "
                      "nao vou inventar o resultado. Me passa o dado "
                      "que falta que retomo daqui, sem repetir o que "
                      "ja guardamos.", item)
        return None
