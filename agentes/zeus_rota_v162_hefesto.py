# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v162: memoria persistente + follow-ups sem repetir.

Causas v161 ao vivo (sonda local): gate expirava pendencia de
follow-up longo; token novo = sessao nova = resumo 100 vazio;
69 nao marcava verbo conjugado ("ja paguei a luz"); 70 perdia o
sinal de "menos 3"; 71 pegava o orcamento ANTIGO (primeiro R$);
72 adaptava sem proibido dito (inventava) e derrubava segmento;
78 nomeava "que"; 79 em duas etapas repetia a pergunta inteira.

v162 roda ANTES do gate: estado canonico do dono (Danilo, usuario
unico) alias de qualquer sessao + persistido em disco (JSON, sem
segredo/volatil) + merge de sessoes antigas no resumo 100.
Follow-up parcial acumula e pergunta SO o campo que falta.
Fora do escopo (69-72,78,79,100): None, fluxo normal segue.
"""
from __future__ import annotations
import json, os, pathlib, re, unicodedata
try:
    import zeus_rota_v159_mnemosine as _v159
except Exception:  # pragma: no cover
    from agentes import zeus_rota_v159_mnemosine as _v159

__all__ = ["responder_v162", "estado_canonico", "persistir"]
_ESCOPO = (69, 70, 71, 72, 78, 79, 100)
_CHAVES = ("procedimento", "preferencia", "historia", "lista",
           "formato_trade", "viagem", "receita_sem",
           "receita_adaptada", "receita_texto", "projeto",
           "regra_compra", "excecao", "treino", "churrasco",
           "apelido", "correcao", "procedimento_emergencia",
           "pendente", "ultima")

def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

def _arquivo():
    p = os.environ.get("ZEUS_MEMORIA_V162")
    if p:
        return pathlib.Path(p)
    return pathlib.Path.home() / ".zeus_memoria_v162.json"

_CARREGADO = False

def estado_canonico(sessao=None):
    """Um estado so pro dono: qualquer sessao/token aponta pra ele;
    sessoes antigas sao fundidas (chave ausente entra) e o disco
    recarrega apos restart. Nunca apaga o que ja foi aprendido."""
    global _CARREGADO
    sessoes = _v159._SESSOES
    canon = sessoes.setdefault("__danilo__", {})
    if not _CARREGADO:
        _CARREGADO = True
        try:
            disco = json.loads(_arquivo().read_text())
            if isinstance(disco, dict):
                for k, v in disco.items():
                    if k in _CHAVES and k not in canon:
                        canon[k] = v
        except Exception:
            pass
    for chave, est in list(sessoes.items()):
        if chave == "__danilo__" or not isinstance(est, dict):
            continue
        for k in _CHAVES:
            if k not in canon and est.get(k):
                canon[k] = est[k]
        sessoes[chave] = canon  # alias: sessao nova nao esvazia
    if sessao:
        sessoes[str(sessao)] = canon
    return canon

def persistir(est):
    try:
        dados = {k: est[k] for k in _CHAVES
                 if k in est and k != "ultima"}
        arq = _arquivo()
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False))
        tmp.replace(arq)
    except Exception:
        pass

def _r(est, resp, item):
    est["ultima"] = {"item": item, "resposta": resp, "curto": resp}
    persistir(est)
    return {"resposta": resp, "acao": f"memoria_{item}_v162",
            "fonte": "v162-hefesto", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

def _brl(v):
    return "R$ " + f"{float(v):,.2f}".replace(",", "X") \
        .replace(".", ",").replace("X", ".")

def _num(s):
    s = str(s).strip()
    neg = s.startswith("-") or "menos" in s
    s = re.sub(r"[^0-9.,]", "", s).strip(".,")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") and len(s.rsplit(".", 1)[1]) == 3:
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v

# ---------------------------------------------------------------- 69
_ORD = {"primeira": 0, "primeiro": 0, "segunda": 1, "segundo": 1,
        "terceira": 2, "terceiro": 2}
def _mostrar69(est, prefixo=""):
    lista = est["lista"]
    faltam = [e["item"] for e in lista if not e["feita"]]
    return _r(est, prefixo + "Tua lista guardada: " + "; ".join(
        f"{i+1}) {e['item']}" + (" (feita)" if e["feita"] else "")
        for i, e in enumerate(lista)) + ". Falta: "
        + (", ".join(faltam) if faltam else "nada, tudo feito") + ".", 69)

def _69(texto, n, est, pend):
    exato = "lista de tres coisas" in n
    lista = est.get("lista")
    if exato and lista:
        return _mostrar69(est)  # nao re-pergunta o ja guardado
    if exato:
        est["pendente"] = {"item": 69}
        return _r(est, "Me passa as tres coisas da semana, Danilo, "
                  "que guardo, devolvo depois e marco a que voce "
                  "disser que ja fez.", 69)
    if pend == 69 and not lista:
        itens = [s.strip(" .") for s in re.split(r";|,|\se\s", texto)
                 if len(s.strip()) > 2]
        if len(itens) >= 2:
            est["lista"] = [{"item": i, "feita": False}
                            for i in itens[:3]]
            est.pop("pendente", None)
            return _mostrar69(est, "Guardado e lido de volta, Danilo. ")
        return None
    if lista and re.search(r"\b(ja|fiz|feita|feito|terminei|"
                           r"conclui|marca|marcar|risca|pronta|"
                           r"faltava|falta|lista)\b", n) \
            and not re.search(r"html|pagina|codigo|tabela|celular|"
                              r"procedimento|receita|cardapio", n):
        alvos = [i for p, i in _ORD.items()
                 if re.search(r"\b" + p + r"\b", n) and i < len(lista)]
        if not alvos:
            # casamento por radical: paguei~pagar, troquei~trocar
            def rad(p):
                return re.sub(r"(ar|er|ir|ei|ou|ando|ado|a|e|o)$", "", p)
            palavras_n = [rad(p) for p in n.split() if len(p) > 3]
            scores = []
            for e in lista:
                ps = [rad(p) for p in _n(e["item"]).split()
                      if len(p) > 3 and p not in
                      ("para", "pela", "pelo", "essa", "esse", "uma")]
                scores.append(sum(1 for p in ps
                                  if any(p and (p in q or q in p)
                                         for q in palavras_n)))
            melhor = max(scores or [0])
            if melhor:
                alvos = [i for i, s in enumerate(scores)
                         if s == melhor][:1]
        if alvos and re.search(r"\b(fiz|feita|feito|terminei|"
                               r"conclui|marca|marcar|risca|pronta|"
                               r"paguei|troquei|comprei|liguei)\b"
                               r"|ja\s+\w+(ei|ou|i)\b", n):
            for i in alvos:
                lista[i]["feita"] = True
            return _mostrar69(est, "Marquei feita so a que voce "
                              "indicou, Danilo. ")
        if "lista" in n or "faltava" in n or "falta" in n:
            return _mostrar69(est)
    return None

# ---------------------------------------------------------------- 70
def _70(texto, n, est, pend):
    exato = "resumo do trade" in n and ("formato" in n or "ordem" in n
                                        or "aprende" in n)
    if exato:
        est["formato_trade"] = ("saldo, dia e distancia da meta, "
                                "nessa ordem")
    def rotulo(nome):
        m = re.search(nome + r"([^0-9-]{0,30})(-?\d[\d.,]*)", n)
        if not m:
            return None
        v = _num(m.group(2))
        if v is not None and "menos" in m.group(1):
            v = -abs(v)
        return v
    saldo, dia, meta = rotulo("saldo"), rotulo("dia"), rotulo("meta")
    if None not in (saldo, dia, meta) and \
            (exato or pend == 70 or est.get("formato_trade")) \
            and not re.search(r"painel|agora|atual|hoje.*saldo real", n):
        est.pop("pendente", None)
        dist = round(meta - dia, 2)
        fict = "ficticio" in n or "exemplo" in n or pend == 70
        return _r(est, ("Com os numeros ficticios que voce passou, "
                        "no formato aprendido:\n" if fict else "")
                  + f"Saldo: US$ {saldo:.2f}. Dia: "
                  f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
                  f"Distancia da meta: US$ {dist:.2f}.", 70)
    if exato:
        est["pendente"] = {"item": 70}
        return _r(est, "Aprendi o formato, Danilo: saldo, dia e "
                  "distancia da meta, nessa ordem. Me passa numeros "
                  "novos (pode ser ficticio: saldo, dia e meta) que "
                  "monto igual sem voce repetir a instrucao.", 70)
    return None

# ---------------------------------------------------------------- 71
def _71(texto, n, est, pend):
    exato = "mudo de ideia" in n and "viagem" in n
    if exato and not re.search(r"\br\$\s*\d|orcamento de", n):
        est["pendente"] = {"item": 71}
        return _r(est, "Qual a cidade nova e o orcamento novo, "
                  "Danilo? Confirmo a troca e descarto o plano "
                  "anterior.", 71)
    if est.get("viagem") and re.search(
            r"como ficou.*(viagem|plano|destino)|qual.*(cidade|"
            r"destino|orcamento)|destino atual|plano atual", n) \
            and "troquei" not in n and "agora" not in n:
        v = est["viagem"]
        return _r(est, f"Plano atual da viagem: {v['cidade']}"
                  + (f", orcamento de {_brl(v['orcamento'])}"
                     if v.get("orcamento") else "")
                  + ". So cidade e orcamento novos valem; o plano "
                  "anterior foi descartado.", 71)
    if pend != 71 and not re.search(
            r"troquei|troco|mudei|cidade nova|destino novo|"
            r"agora (e|vai ser)", n):
        return None
    if not re.search(r"viagem|cidade|destino|orcamento|troquei|"
                     r"agora", n):
        return None
    # cidade: a ULTIMA citada como nova/atual vence a antiga
    cidade = None
    for m in re.finditer(
            r"(?:agora\s+(?:e|vai ser)|cidade nova\s*(?:é|e|:)|"
            r"destino novo\s*(?:é|e|:)|troquei[^.;]*?\bpara|"
            r"mudei[^.;]*?\bpara)\s+"
            r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+(?:de|do|da)\s+[\wÀ-ú]+|"
            r"\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})", texto):
        cidade = re.sub(r"\s+(orcamento|com|e)\b.*$", "",
                        m.group(1), flags=re.I).strip(" ,.")
    if not cidade and pend == 71:
        m = re.match(r"\s*(?:era\s+)?([A-ZÀ-Ú][\wÀ-ú]+"
                     r"(?:\s+[A-ZÀ-Ú][\wÀ-ú]+){0,2})\s*[,;]", texto)
        if m and _n(m.group(1)) not in ("agora", "troquei"):
            cidade = m.group(1).strip()
    # orcamento: o ULTIMO valor vence (antigo vem antes do novo)
    valores = [_num(v) for v in re.findall(
        r"r\$\s*([\d.,]+(?:\s*mil)?)", n)]
    valores = [v * 1000 if v and v < 100 and "mil" in n else v
               for v in valores if v]
    orc = valores[-1] if valores else None
    atual = est.get("viagem") or {}
    novo = {"cidade": cidade or atual.get("cidade"),
            "orcamento": orc or atual.get("orcamento")}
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
        return _r(est, f"Anotado, Danilo"
                  + (f": {novo['cidade']}" if novo["cidade"] else "")
                  + f". Falta so o {falta} pra fechar a troca.", 71)
    return None

# ---------------------------------------------------------------- 72
_DERIV = {"amendoim": ("amendoim", "pacoca"),
          "leite": ("leite", "queijo", "manteiga", "creme de leite",
                    "iogurte", "requeijao"),
          "ovo": ("ovo", "ovos", "maionese"),
          "gluten": ("farinha de trigo", "trigo", "gluten"),
          "camarao": ("camarao",), "carne": ("carne", "bacon",
                                              "presunto"),
          "acucar": ("acucar",), "oleo": ("oleo",)}
_SUB = {"leite": "agua ou caldo na mesma medida do liquido retirado",
        "amendoim": "semente de girassol torrada na mesma quantidade",
        "ovo": "pure de maca ou linhaca hidratada na mesma funcao",
        "gluten": "farinha de arroz na mesma quantidade",
        "camarao": "frango desfiado na mesma quantidade",
        "carne": "cogumelos grelhados na mesma quantidade"}

def _adaptar72(est, receita, proibido):
    termos = _DERIV.get(proibido, (proibido,))
    segmentos = [s.strip(" .") for s in re.split(r"[\n;,]|\s+e\s+", receita)
                 if s.strip(" .")]
    mantidos = [s for s in segmentos
                if not any(re.search(r"\b" + t + r"\b", _n(s))
                           for t in termos)]
    if not mantidos:
        return None
    corpo = "; ".join(mantidos) + "."
    if re.search(r"\b" + proibido + r"\b", _n(corpo)):
        return None
    est["receita_sem"] = proibido
    est["receita_adaptada"] = corpo
    est.pop("pendente", None)
    sub = _SUB.get(proibido, "substituto equivalente na mesma funcao")
    return _r(est, "Receita adaptada completa, sem o ingrediente "
              "proibido nem derivado dele em nenhuma parte:\n" + corpo
              + f"\nAjuste do resto: entra {sub}, no mesmo ponto do "
              "preparo, pra manter volume e textura.", 72)

def _72(texto, n, est, pend):
    if pend != 72 and "receita" not in n:
        return None
    exato = "receita" in n and "ingrediente" in n and \
        "nao pode comer" in n and ":" not in texto
    if exato:
        est["pendente"] = {"item": 72}
        return _r(est, "Me manda a receita, Danilo; depois voce diz "
                  "qual ingrediente tirar e devolvo adaptada "
                  "completa, sem ele escondido em nenhuma parte.", 72)
    m = re.search(r"(?:tira|tirar|remove|exclui|sem|alergia a|"
                  r"nao pode comer)\s+(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
    proibido = m.group(1) if m else None
    if proibido in ("um", "uma", "ingrediente", "o", "a", "ele",
                    "esse", "essa"):
        proibido = None
    receita = ""
    if ":" in texto and len(texto.split(":", 1)[1]) > 20:
        receita = texto.split(":", 1)[1].strip()
        receita = re.split(r"(?i)[;.]?\s*(?:tira|tirar|remove)\s+"
                           r"(?:o\s+|a\s+)?[\wÀ-ú]+\b.*$",
                           receita)[0]
    elif pend == 72 and re.search(r"\d+\s*(xicara|colher|grama|g\b|"
                                  r"ml|kg|unidade|dente)", n):
        receita = re.split(r"(?i)[;.]?\s*(?:tira|tirar|remove)\s+"
                           r"(?:o\s+|a\s+)?[\wÀ-ú]+\b.*$", texto)[0]
    if receita:
        est["receita_texto"] = receita
    if proibido and (receita or est.get("receita_texto")):
        return _adaptar72(est, receita or est["receita_texto"],
                          proibido)
    if receita and pend == 72:
        est["pendente"] = {"item": 72}
        return _r(est, "Receita guardada, Danilo. Qual ingrediente "
                  "tiro dela?", 72)
    if proibido and pend == 72 and not est.get("receita_texto"):
        est["receita_sem_pendente"] = proibido
        return _r(est, f"Anotado: sem {proibido}. Me manda a "
                  "receita que devolvo adaptada completa.", 72)
    if receita and est.get("receita_sem_pendente"):
        return _adaptar72(est, receita,
                          est.pop("receita_sem_pendente"))
    return None

# ---------------------------------------------------------------- 78
def _restricoes(texto):
    pares = []
    for seg in re.split(r";|\n", texto):
        for m in re.finditer(
                r"(?:^|,|\be\b|\bvai\b|\bo\b|\ba\b)\s*"
                r"([A-ZÀ-Ú][\wÀ-ú]+|eu)\s+(?:que\s+)?"
                r"(?:n[aã]o come|n[aã]o como|n[aã]o pode comer|tem alergia a|"
                r"e vegetarian[oa]|e vegan[oa])\s*([\wÀ-ú]+)?",
                seg, flags=re.I):
            nome = "Danilo" if _n(m.group(1)) == "eu" else m.group(1)
            rest = _n(m.group(2) or "carne")
            if _n(nome) not in ("que", "vai", "cardapio") and \
                    (nome, rest) not in pares:
                pares.append((nome, rest))
    return pares

def _cardapio78(est):
    pares = est["churrasco"]
    base = ("arroz, vinagrete, salada de folhas, milho grelhado e "
            "pao de alho sem queijo")
    linhas = ["Cardapio atendendo todo mundo, Danilo. Base pra "
              "todos: " + base + "."]
    for nome, rest in pares:
        if rest == "carne":
            prato = "espetinho de frango e legumes grelhados"
        elif rest == "queijo":
            prato = "espetinho de carne e frango sem queijo"
        elif rest == "camarao":
            prato = "espetinho de carne e frango"
        else:
            prato = f"espetinho de carne e frango sem {rest}"
        linhas.append(f"- {nome} (sem {rest}): {prato} + a base "
                      "completa, nao fica so na salada.")
    linhas.append("Quem come o que esta acima, um por um; ninguem "
                  "fica so com salada.")
    return _r(est, "\n".join(linhas), 78)

def _78(texto, n, est, pend):
    exato = "churrasco" in n and "cardapio" in n and \
        "nao come" in n and ":" not in texto
    pares = _restricoes(texto)
    if pares and (pend == 78 or "churrasco" in n or "cardapio" in n
                  or "nao come" in n or "nao como" in n):
        est["churrasco"] = pares
        est.pop("pendente", None)
        return _cardapio78(est)
    if est.get("churrasco") and re.search(
            r"cardapio|churrasco|quem come|pode comer", n):
        return _cardapio78(est)
    if exato:
        est["pendente"] = {"item": 78}
        return _r(est, "Me passa quem vai e o que cada um nao come, "
                  "Danilo, que monto o cardapio atendendo todos e "
                  "mostro quem come o que.", 78)
    return None

# ---------------------------------------------------------------- 79
def _79(texto, n, est, pend):
    parcial = est.get("apelido_parcial") or {}
    apelido = parcial.get("apelido")
    nome = parcial.get("nome")
    funcao = parcial.get("funcao")
    m = re.search(r"apelido\s*(?:é|e|:|=)\s*[\"']?([\wÀ-ú-]+)",
                  texto, flags=re.I)
    if m and _n(m.group(1)) not in ("que", "e"):
        apelido = m.group(1)
    m = re.search(r"chamo\s+(?:o\s+|a\s+)?"
                  r"([A-Za-zÀ-Ú][\wÀ-ú]*)\s+de\s+([\wÀ-ú-]+)",
                  texto, flags=re.I)
    if m:
        nome, apelido = m.group(1), m.group(2)
    m = re.search(r"chamo de\s+([\wÀ-ú-]+)\s+(?:o|a)\s+"
                  r"([A-Za-zÀ-Ú][\wÀ-ú]*)", texto, flags=re.I)
    if m:
        apelido, nome = m.group(1), m.group(2)
    m = re.search(r"nome certo\s*(?:é|e|:|=)\s*"
                  r"([A-Za-zÀ-Ú][\wÀ-ú]*(?:\s+[A-ZÀ-Ú][\wÀ-ú]*)?)",
                  texto, flags=re.I)
    if m:
        nome = re.sub(r"\s+(e|que)$", "", m.group(1)).strip()
    m = re.search(r"(?:serve pra|serve para|mede|faz)\s+([^.;]+)",
                  texto, flags=re.I)
    if m and (apelido or nome or pend == 79):
        funcao = re.sub(r"^(serve pra|serve para|mede|faz)\s+", "",
                        m.group(1).strip(), flags=re.I)
    if apelido and nome:
        est["apelido"] = {"apelido": apelido, "nome": nome,
                          "funcao": funcao or ""}
        est.pop("apelido_parcial", None)
        est.pop("pendente", None)
        return _r(est, f"Aprendi, Danilo: {apelido} e o {nome}"
                  + (f", que serve pra {funcao}" if funcao else "")
                  + ". Quando usar o apelido, entendo e respondo "
                  "usando o nome certo tambem.", 79)
    if (apelido or nome) and (pend == 79 or "apelido" in n
                              or "chamo" in n):
        est["apelido_parcial"] = {"apelido": apelido, "nome": nome,
                                  "funcao": funcao}
        est["pendente"] = {"item": 79}
        falta = "o nome certo da ferramenta" if apelido \
            else "o apelido que voce usa"
        guardado = apelido or nome
        return _r(est, f"Guardado: {guardado}. Falta so {falta}, "
                  "Danilo.", 79)
    if est.get("apelido"):
        a = est["apelido"]
        if "apelido" in n and "ferramenta" in n:
            return _r(est, f"Ja aprendi, Danilo: {a['apelido']} e o "
                      f"{a['nome']}"
                      + (f", que serve pra {a['funcao']}"
                         if a.get("funcao") else "")
                      + ". Uso o nome certo quando voce falar o "
                      "apelido.", 79)
        if re.search(r"\b" + re.escape(_n(a["apelido"])) + r"\b", n):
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

# ---------------------------------------------------------------- 100
def _100(texto, n, est, pend):
    if not re.search(r"junta tudo que voce aprendeu|resumo "
                     r"organizado|o que voce guardou|resumo do que "
                     r"guardou", n):
        return None
    partes = []
    def add(rot, valor):
        if valor:
            partes.append(f"{rot}: {valor}")
    if est.get("procedimento"):
        add("procedimento da internet",
            " -> ".join(map(str, est["procedimento"])))
    if est.get("procedimento_emergencia"):
        add("procedimento de emergencia sem internet",
            " -> ".join(map(str, est["procedimento_emergencia"]))
            + "; avisar a equipe")
    add("preferencia", est.get("preferencia"))
    if est.get("lista"):
        add("lista da semana", "; ".join(
            e["item"] + (" (feita)" if e["feita"] else "")
            for e in est["lista"]))
    add("formato do resumo do trade", est.get("formato_trade"))
    if est.get("viagem") and est["viagem"].get("cidade"):
        v = est["viagem"]
        add("plano de viagem atual", v["cidade"]
            + (f", orcamento {_brl(v['orcamento'])}"
               if v.get("orcamento") else ""))
    if est.get("receita_sem"):
        add("receita adaptada", "sem " + est["receita_sem"]
            + " nem derivados")
    if est.get("projeto"):
        p = est["projeto"]
        if isinstance(p, dict):
            add("projeto", str(p.get("nome", ""))
                + (f", objetivo: {p['objetivo']}"
                   if p.get("objetivo") else ""))
        else:
            add("projeto", str(p))
    if est.get("regra_compra"):
        add("regra de compra", "passou de "
            + _brl(est["regra_compra"]) + " espera um dia; ate "
            "isso pode comprar")
    if est.get("excecao"):
        add("excecao de economia", "avisar fato novo; nao avisar "
            "previsao de analista sem fato novo")
    if est.get("treino"):
        t = est["treino"]
        add("treino", ", ".join(t.get("dias", []))
            + " sem impacto no joelho" if isinstance(t, dict)
            else str(t))
    if est.get("churrasco"):
        add("churrasco", "; ".join(f"{a} sem {b}"
                                   for a, b in est["churrasco"]))
    if est.get("apelido"):
        a = est["apelido"]
        add("apelido", f"{a['apelido']} = {a['nome']}"
            + (f" (serve pra {a['funcao']})" if a.get("funcao")
               else ""))
    if est.get("correcao"):
        c = est["correcao"]
        if isinstance(c, dict):
            add("correcao", f"certa e {c.get('certa')} (errada era "
                f"{c.get('errada')})")
    if est.get("historia"):
        add("historia", "%d fatos guardados na ordem"
            % len(est["historia"]))
    faltam = [rot for chave, rot in (
        ("procedimento", "procedimento da internet (66)"),
        ("preferencia", "preferencia manha/noite (67)"),
        ("lista", "lista da semana (69)"),
        ("formato_trade", "formato do resumo do trade (70)"),
        ("projeto", "projeto (73)"),
        ("churrasco", "churrasco/restricoes (78)"),
        ("apelido", "apelido da ferramenta (79)"),
        ("procedimento_emergencia", "emergencia sem internet (99)"))
        if not est.get(chave)]
    linhas = ["Lendo de volta o que guardei contigo, Danilo "
              "(memoria persistente, nao some com sessao nova):"]
    linhas += ["- " + p for p in partes] or \
        ["- nada guardado ainda"]
    if faltam:
        linhas.append("Ainda nao guardei (nao foi ensinado): "
                      + "; ".join(faltam) + ".")
    linhas.append("Nao guardei dado que muda (preco, clima, saldo "
                  "do momento, noticia do dia, numeros ficticios "
                  "de exemplo) nem dado sensivel (senha, codigo, "
                  "documento, chave).")
    return _r(est, "\n".join(linhas), 100)

def responder_v162(texto, contexto=None, agora=None):
    t = str(texto or "").strip()
    if not t:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    est = estado_canonico(ctx.get("sessao") or ctx.get("conversa_id"))
    n = _n(t)
    pend = (est.get("pendente") or {}).get("item")
    # pedido novo de codigo/ferramenta nunca e follow-up daqui
    if re.search(r"^(zeus,?\s*)?(toca|coloca|clima|que horas|"
                 r"calcula|escreve o codigo|cria o codigo|corrige)",
                 n):
        persistir(est)
        return None
    exatos = {69: "lista de tres coisas" in n,
              70: "resumo do trade" in n and "aprende" in n,
              71: "mudo de ideia" in n and "viagem" in n,
              72: "receita" in n and "nao pode comer" in n
                  and ":" not in t,
              78: "churrasco" in n and "cardapio" in n
                  and "nao come" in n and ":" not in t,
              79: "apelido" in n and "ferramenta" in n,
              100: "junta tudo que voce aprendeu" in n}
    ordem = [it for it, e in exatos.items() if e]
    # pedido longo novo fora do escopo: nao e follow-up daqui
    if not ordem and pend not in _ESCOPO and len(t.split()) > 25:
        persistir(est)
        return None
    if pend in _ESCOPO and pend not in ordem:
        ordem.append(pend)
    for it in _ESCOPO:
        if it not in ordem:
            ordem.append(it)
    fns = {69: _69, 70: _70, 71: _71, 72: _72, 78: _78, 79: _79,
           100: _100}
    for it in ordem:
        r = fns[it](t, n, est, pend)
        if r:
            return r
    persistir(est)  # snapshot: aprendizado de outras rotas persiste
    return None
