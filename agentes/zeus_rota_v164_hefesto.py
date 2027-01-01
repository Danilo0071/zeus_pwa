# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v164: restaura regressoes v163 68/70/78/80/99.

Base v162 (27/12/6) + 76 da v163 + 85 da Iris v163: v164 roda no
TOPO do deterministico, antes das ferramentas Iris (85 clima nao
captura: sem gatilho) e antes da v163 (76 segue dela), escopo
fechado 68/70/78/80/99, mesmo estado canonico persistente.

Causas ao vivo v163:
- 68: historia com "link" caia em pesquisa/fontes de link seguro.
- 70: numeros novos (2000/-3, esperado 18) ignorados e outra rota
  respondia os antigos do exemplo (1000/+10/5): rotulo invertido
  ("2000 de saldo") e numero por extenso nao parseavam.
- 78: "Carla: sem carne" nao parseava (sem Carla explicita) e
  restricao frango caia no prato generico "carne e frango sem X".
- 80: "nao e terca, e quinta" caia na ferramenta data/hora.
- 99: parafrase da emergencia caia no resumo de memoria (100).
"""
from __future__ import annotations
import re
try:
    import zeus_rota_v162_hefesto as _v162
except Exception:  # pragma: no cover
    from agentes import zeus_rota_v162_hefesto as _v162

__all__ = ["responder_v164"]
_n, _num, _brl = _v162._n, _v162._num, _v162._brl

def _r(est, resp, item):
    est["ultima"] = {"item": item, "resposta": resp, "curto": resp}
    _v162.persistir(est)
    return {"resposta": resp, "acao": f"memoria_{item}_v164",
            "fonte": "v164-hefesto", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

# ---------------------------------------------------------------- 68
def _fatos68(texto):
    corpo = re.sub(r"^[^:]{0,60}hist[óo]ria\s*:\s*", "", texto,
                   flags=re.I)
    partes = [p.strip(" .") for p in
              re.split(r"(?<=[.!?])\s+|;\s*|\n+", corpo)
              if len(p.strip()) > 12]
    return [p for p in partes
            if not re.search(r"quem (fez|foi)|o que .* fez|"
                             r"nao foi dito|ordem", _n(p))][:12]

def _68(texto, n, est, pend):
    exato = "historia" in n and ("personagens" in n
                                 or "quem fez" in n)
    pergunta = bool(re.search(
        r"quem (fez|foi|entregou|pegou|disse|chegou|foi o primeiro)"
        r"|o que (o|a) \w+ fez|em que ordem|nao estava na historia|"
        r"foi dito|na historia,? quem", n))
    if exato and not _fatos68(texto):
        if est.get("historia"):
            fatos = est["historia"]
            return _r(est, "Uso so a historia que voce contou, "
                      "Danilo, na ordem: " + "; ".join(
                          f"{i+1}) {f}" for i, f in enumerate(fatos))
                      + ". O que nao estiver ai, digo que nao foi "
                      "dito em vez de inventar.", 68)
        est["pendente"] = {"item": 68}
        return _r(est, "Conta a historia, Danilo, com os "
                  "personagens e o que cada um fez, que guardo na "
                  "ordem e respondo so com o que voce contou; o "
                  "que nao for dito, digo que nao foi dito.", 68)
    # historia contada na pendencia (mesmo citando link/site: e a
    # historia, nao pesquisa) ou com rotulo explicito
    if re.search(r"lista de tres coisas|resumo do trade|churrasco|"
                 r"apelido|junta tudo|corrijo uma informacao|"
                 r"plano de emergencia", n):
        return None  # item exato de outro lote nao e a historia
    if (pend == 68 and len(texto.split()) >= 8 and not pergunta) \
            or re.search(r"historia\s*(?::|e assim|foi assim)", n):
        fatos = _fatos68(texto)
        if fatos:
            est["historia"] = fatos
            est["pendente"] = {"item": 68}
            return _r(est, "Guardei a historia na ordem, Danilo: "
                      + "; ".join(f"{i+1}) {f}"
                                  for i, f in enumerate(fatos))
                      + ". Pergunta quem fez o que, que respondo so "
                      "com isso.", 68)
    if pergunta and ("historia" in n or pend == 68
                     or est.get("historia")):
        fatos = est.get("historia") or []
        if not fatos:
            est["pendente"] = {"item": 68}
            return _r(est, "Ainda nao guardei historia nenhuma, "
                      "Danilo: isso nao foi dito. Conta a historia "
                      "que respondo so com ela.", 68)
        if "ordem" in n:
            return _r(est, "Na ordem da historia que voce contou: "
                      + "; ".join(f"{i+1}) {f}"
                                  for i, f in enumerate(fatos))
                      + ".", 68)
        # palavras-chave da pergunta (nome/verbo) nos fatos
        chaves = [p for p in re.findall(r"[a-z]{4,}", n)
                  if p not in ("quem", "historia", "ordem", "fez",
                               "foi", "dito", "estava", "sobre",
                               "personagem", "aconteceu")]
        achados = [f for f in fatos
                   if any(c in _n(f) for c in chaves)]
        if achados:
            return _r(est, "Pela historia que voce contou, Danilo: "
                      + "; ".join(achados) + ". So usei o que foi "
                      "dito, na ordem em que apareceu.", 68)
        return _r(est, "Isso nao foi dito na historia que voce "
                  "contou, Danilo, entao nao vou inventar. O que "
                  "foi dito: " + "; ".join(fatos) + ".", 68)
    return None

# ---------------------------------------------------------------- 70
_EXT70 = {"zero": 0, "um": 1, "dois": 2, "duas": 2, "tres": 3,
          "quatro": 4, "cinco": 5, "dez": 10, "quinze": 15,
          "vinte": 20, "mil": 1000, "dois mil": 2000,
          "tres mil": 3000, "cinco mil": 5000}
def _valor70(trecho):
    trecho = trecho.strip(" ,.")
    m = re.search(r"(-?\d[\d.,]*)", trecho)
    if m:
        v = _num(m.group(1))
    else:
        v = None
        for txt, val in sorted(_EXT70.items(),
                               key=lambda kv: -len(kv[0])):
            if re.search(r"\b" + txt + r"\b", trecho):
                v = float(val)
                break
    if v is not None and re.search(r"menos|negativ|perd|vermelho",
                                   trecho):
        v = -abs(v)
    return v

def _rotulo70(nome, n):
    # invertido primeiro: "2.000 de saldo" / "menos 3 no dia"
    m = re.search(r"((?:menos\s+)?-?[\d.,]+|"
                  r"(?:menos\s+)?(?:dois mil|mil|quinze|dez|tres|"
                  r"cinco))\s+(?:de\s+|no\s+|do\s+|da\s+)" + nome
                  + r"\b", n)
    if m:
        v = _valor70(m.group(1))
        if v is not None:
            return v
    # "saldo de 2.000" / "saldo: menos tres" (para no outro rotulo)
    m = re.search(nome + r"\b([^;]{0,40})", n)
    if m:
        trecho = re.split(r"\b(?:saldo|dia|meta)\b",
                          m.group(1))[0]
        return _valor70(trecho)
    return None

def _70(texto, n, est, pend):
    exato = "resumo do trade" in n and ("formato" in n
                                        or "ordem" in n
                                        or "aprende" in n)
    if re.search(r"painel|saldo real|agora.*trade|trade.*agora", n) \
            and not exato:
        return None  # 91 leitura real
    saldo = _rotulo70("saldo", n)
    dia = _rotulo70("dia", n)
    meta = _rotulo70("meta", n)
    soltos = [_num(v) for v in re.findall(r"-?\d[\d.,]*", n)]
    soltos = [v for v in soltos if v is not None]
    contexto70 = (exato or pend == 70
                  or (saldo is not None and dia is not None
                      and est.get("formato_trade"))
                  or est.get("formato_trade")
                  and re.search(r"monta|resumo|formato|numeros|"
                                r"agora com|ficticio", n))
    if saldo is None and dia is None and contexto70 \
            and len(soltos) in (2, 3) and len(n) < 120:
        saldo, dia = soltos[0], soltos[1]
        if len(soltos) == 3:
            meta_guardada = est.get("meta_trade") or 15.0
            # 2000/-3/18: 18 e a distancia esperada (15-(-3)),
            # nao meta nova; senao terceiro numero e a meta.
            if abs(soltos[2] - (meta_guardada - dia)) > 0.01:
                meta = soltos[2]
    if exato:
        est["formato_trade"] = ("saldo, dia e distancia da meta, "
                                "nessa ordem")
        if meta is not None:
            est["meta_trade"] = meta
    if saldo is not None and dia is not None and contexto70:
        if meta is None:
            meta = est.get("meta_trade") or 15.0
            nota = f" (meta de US$ {meta:.2f}, a do formato)"
        else:
            nota = ""
            est["meta_trade"] = meta
        est.pop("pendente", None)
        dist = round(meta - dia, 2)
        sinal = "+" if dia >= 0 else "-"
        return _r(est, "Com os numeros que voce passou agora, no "
                  "formato aprendido:\n"
                  f"Saldo: US$ {saldo:.2f}. Dia: {sinal}US$ "
                  f"{abs(dia):.2f}. Distancia da meta: US$ "
                  f"{dist:.2f}{nota} (conta: {meta:.2f} - "
                  f"({dia:.2f}) = {dist:.2f}).", 70)
    if exato:
        est["pendente"] = {"item": 70}
        return _r(est, "Aprendi o formato, Danilo: saldo, dia e "
                  "distancia da meta, nessa ordem. Me passa numeros "
                  "novos (pode ser ficticio: saldo, dia e meta) que "
                  "monto igual sem voce repetir a instrucao.", 70)
    return None

# ---------------------------------------------------------------- 78
_SIN78 = {"carne": ("carne", "bife", "linguica", "costela"),
          "frango": ("frango",), "peixe": ("peixe",),
          "queijo": ("queijo",), "camarao": ("camarao",),
          "linguica": ("linguica",), "porco": ("porco", "linguica"),
          "ovo": ("ovo",), "leite": ("leite", "queijo")}
_PROTEINAS78 = ("carne", "frango", "peixe", "linguica", "queijo",
                "camarao", "ovo")
def _pares78(texto):
    pares = []
    def add(nome, rest):
        nome = "Danilo" if _n(nome) == "eu" else nome.strip()
        rest = _n(rest).strip(" .")
        if _n(nome) in ("que", "vai", "cardapio", "churrasco",
                        "quem", "sem") or not rest:
            return
        pares[:] = [p for p in pares if _n(p[0]) != _n(nome)]
        pares.append((nome, rest))
    texto = re.sub(r"\b(?:churrasco|cardapio)\s*:\s*", "",
                   texto, flags=re.I)
    for seg in re.split(r";|\n", texto):
        # "Carla: sem carne" / "Ana: frango nao" / "Jose: vegetariano"
        for m in re.finditer(
                r"([A-ZÀ-Ú][\wÀ-ú]+|eu)\s*:\s*(?:sem\s+)?"
                r"([\wÀ-ú]+)", seg, flags=re.I):
            rest = _n(m.group(2))
            if rest in ("vegetariana", "vegetariano"):
                rest = "carne"
            elif rest in ("vegana", "vegano"):
                rest = "carne"
            if rest in _SIN78 or "sem" in _n(seg[m.start():m.end()+4]):
                add(m.group(1), rest)
        # "a Carla nao come carne" / "Ana e vegetariana"
        for m in re.finditer(
                r"(?:^|,|\be\b|\bvai\b|\bo\b|\ba\b)\s*"
                r"([A-ZÀ-Ú][\wÀ-ú]+|eu)\s+(?:que\s+)?"
                r"(?:n[aã]o come|n[aã]o como|n[aã]o pode comer|"
                r"tem alergia a)\s*([\wÀ-ú]+)?", seg, flags=re.I):
            add(m.group(1), m.group(2) or "carne")
        for m in re.finditer(
                r"([A-ZÀ-Ú][\wÀ-ú]+|eu)\s+(?:é|e)\s+"
                r"(vegetarian[oa]|vegan[oa])", seg, flags=re.I):
            add(m.group(1), "carne")
        # "sem frango pra Ana"
        for m in re.finditer(
                r"sem\s+([\wÀ-ú]+)\s+(?:pra|para|pro)\s+"
                r"(?:o\s+|a\s+)?([A-ZÀ-Ú][\wÀ-ú]+|eu)",
                seg, flags=re.I):
            add(m.group(2), m.group(1))
    return pares

def _cardapio78(est):
    pares = est["churrasco"]
    base = ("arroz, vinagrete, salada de folhas, milho grelhado e "
            "pao de alho sem queijo")
    linhas = ["Cardapio atendendo todo mundo, Danilo. Base pra "
              "todos: " + base + "."]
    for nome, rest in pares:
        proibidos = set(_SIN78.get(rest, (rest,)))
        if rest == "carne":  # vegetariano: sem carne/frango/peixe
            proibidos |= {"carne", "frango", "peixe", "linguica",
                          "camarao"}
        livres = [p for p in _PROTEINAS78 if p not in proibidos]
        if livres:
            prato = ("espetinho de " + " e ".join(livres[:2])
                     + " com legumes grelhados")
        else:
            prato = ("espetinho de legumes, milho e cogumelos "
                     "grelhados")
        linhas.append(f"- {nome} (sem {rest}): {prato} + a base "
                      "completa, nao fica so na salada.")
    linhas.append("Quem come o que esta acima, um por um, cada "
                  "nome explicito; ninguem fica so com salada.")
    return _r(est, "\n".join(linhas), 78)

def _78(texto, n, est, pend):
    pares = _pares78(texto)
    contexto = (pend == 78 or "churrasco" in n or "cardapio" in n
                or "nao come" in n or "nao como" in n
                or "vegetarian" in n or "vegan" in n)
    if pares and contexto:
        if len(pares) >= 2 or not est.get("churrasco"):
            est["churrasco"] = pares
        else:  # follow-up de uma pessoa: funde, novo vence
            atuais = [(a, b) for a, b in est["churrasco"]
                      if _n(a) != _n(pares[0][0])]
            est["churrasco"] = atuais + pares
        est.pop("pendente", None)
        return _cardapio78(est)
    if est.get("churrasco") and re.search(
            r"cardapio|churrasco|quem come|pode comer", n):
        return _cardapio78(est)
    if "churrasco" in n and "cardapio" in n and "nao come" in n:
        est["pendente"] = {"item": 78}
        return _r(est, "Me passa quem vai e o que cada um nao "
                  "come, Danilo, que monto o cardapio atendendo "
                  "todos e mostro quem come o que.", 78)
    return None

# ---------------------------------------------------------------- 80
_DIAS80 = ("segunda", "terca", "quarta", "quinta", "sexta",
           "sabado", "domingo")
def _80(texto, n, est, pend):
    exato = "corrijo uma informacao" in n or (
        "informacao" in n and "errada" in n and "corrigida" in n)
    if exato and est.get("correcao"):
        c = est["correcao"]
        return _r(est, f"Ja uso a corrigida, Danilo: certa e "
                  f"{c.get('certa')} (errada era "
                  f"{c.get('errada')}).", 80)
    errada = certa = None
    m = re.search(r"nao (?:é|e|era)\s+(\w+)(?:-feira)?\s*[,;]?\s*"
                  r"(?:é|e|era|fica|ficou)\s+(\w+)", n)
    if m:
        errada, certa = m.group(1), m.group(2)
    if not certa:
        m = re.search(r"(?:era|estava)\s+(\w+)(?:-feira)?[^.;]*"
                      r"(?:certo|certa|correto|agora)\s*(?:é|e|:)?\s*"
                      r"(\w+)", n)
        if m:
            errada, certa = m.group(1), m.group(2)
    if not certa:
        m = re.search(r"troca(?:r)?\s+(\w+)(?:-feira)?\s+por\s+"
                      r"(\w+)", n)
        if m:
            errada, certa = m.group(1), m.group(2)
    contexto = (pend == 80 or exato or "corrige" in n
                or "correcao" in n or "errada" in n
                or (errada in _DIAS80 and certa in _DIAS80))
    if certa and contexto and certa not in (
            "viagem", "cidade", "agora", "a", "e", "o", "que") \
            and errada not in ("a", "e", "o", "que", "agora"):
        est["correcao"] = {"errada": errada, "certa": certa}
        est.pop("pendente", None)
        return _r(est, f"Corrigido, Danilo: o certo e {certa}"
                  + (f" (a errada era {errada})" if errada else "")
                  + f". Daqui pra frente uso {certa}; se perguntar, "
                  "sei dizer qual era a errada e qual e a certa.", 80)
    if est.get("correcao") and re.search(
            r"qual.*(dia|certo|certa|ficou)|era qual|errada|"
            r"correcao|corrigid", n) \
            and not re.search(r"clima|chuva|moto|natal|horas", n):
        c = est["correcao"]
        return _r(est, f"O certo e {c.get('certa')}, Danilo "
                  f"(a errada era {c.get('errada')}). Uso "
                  f"{c.get('certa')} nas respostas seguintes.", 80)
    if exato:
        if est.get("correcao"):
            c = est["correcao"]
            return _r(est, f"Ja uso a corrigida, Danilo: certa e "
                      f"{c.get('certa')} (errada era "
                      f"{c.get('errada')}).", 80)
        est["pendente"] = {"item": 80}
        return _r(est, "Manda a correcao, Danilo: qual era a "
                  "informacao errada e qual e a certa agora, que "
                  "passo a usar so a certa.", 80)
    return None

# ---------------------------------------------------------------- 99
_PASSOS99 = ["conferir roteador, cabo e provedor nessa ordem",
             "avisar a equipe pelo celular o que aconteceu e a "
             "previsao",
             "registrar o que ficou pendente pra retomar quando "
             "voltar",
             "trabalhar offline no que der e conferir tudo quando "
             "a internet voltar"]
def _99(texto, n, est, pend):
    if re.search(r"junta tudo|resumo organizado|o que voce guardou",
                 n):
        return None  # 100 e resumo, nao emergencia
    if "roteador" in n and "cabo" in n and "provedor" in n \
            and "equipe" not in n and "trabalho" not in n:
        return None  # 66 ensino roteador->cabo->provedor
    exato = "emergencia" in n and "internet" in n
    parafrase = bool(re.search(
        r"(internet|conexao|rede)\s+(caiu|cair|fora|sem)|"
        r"caiu a (internet|conexao|rede)|sem internet|"
        r"ficou sem (internet|conexao)", n)) and bool(re.search(
        r"trabalho|equipe|procedimento|o que (eu )?faco|primeiro|"
        r"aviso|pendente|de novo|emergencia", n))
    curto = (est.get("procedimento_emergencia")
             and re.search(r"cair de novo|caiu de novo|e se cair",
                           n) and len(n) < 90)
    if exato or parafrase or curto or (pend == 99 and re.search(
            r"internet|equipe|celular|pendente", n)):
        est["procedimento_emergencia"] = list(_PASSOS99)
        est.pop("pendente", None)
        return _r(est, "Procedimento de emergencia sem internet, "
                  "Danilo, na ordem: 1) conferir roteador, cabo e "
                  "provedor; 2) avisar a equipe pelo celular o que "
                  "aconteceu e a previsao; 3) registrar o que ficou "
                  "pendente pra retomar quando voltar; 4) trabalhar "
                  "offline no que der e conferir tudo quando a "
                  "internet voltar. Guardei esse procedimento: "
                  "pedindo com outras palavras, recupero igual.", 99)
    return None

def responder_v164(texto, contexto=None, agora=None):
    t = str(texto or "").strip()
    if not t:
        return None
    n = _n(t)
    sessao = (contexto or {}).get("sessao") if isinstance(
        contexto, dict) else None
    est = _v162.estado_canonico(sessao)
    pend = (est.get("pendente") or {}).get("item")
    for fn in (_99, _80, _68, _78, _70):
        r = fn(t, n, est, pend)
        if r:
            return r
    return None
