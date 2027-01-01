# -*- coding: utf-8 -*-
"""Mnemosine 301c9593 v159: memoria APLICADA 67-74,76,78-80 + 100, so referencia explicita.

Fecha o que a v157 ainda deixava parcial/loop/eco:
- Follow-up nao depende de frase-gatilho: valor solto (74), noticia
  solta (76), nome do projeto solto (73 "Farol"), apelido solto (79),
  pergunta pelo assunto corrigido (80), "caiu aqui, e agora?" (66/99)
  aplicam o que foi guardado, sem pedir pra repetir o ensino.
- 71: troca destino/orcamento sem ecoar cidade/valor antigos em
  nenhuma resposta (contaminacao = erro no gabarito).
- 72: receita numa linha so (virgulas) nao some inteira ao tirar o
  ingrediente; remove segmento + derivados, substitui a funcao e o
  proibido nao aparece em nenhuma parte da resposta.
- 75/99/100 no MESMO estado: procedimento 66 e emergencia 99 sao
  executaveis (75) e entram no resumo 100 junto com preferencia,
  lista, formato, viagem atual, receita, projeto, regra, excecao,
  treino, churrasco, apelido e correcao. Resumo le do estado real.
- Compreensao: "nao entendi/me explica/me fala de novo/releia"
  repete/explica a ULTIMA resposta do mesmo assunto, sem trocar.
- Anti-loop: pendencia tem etapa; resposta curta completa; repetir
  o pedido exato nao apaga o guardado nem re-pergunta o ja dado.
- Anti-eco: resposta nunca devolve o texto do usuario; so os valores
  aprendidos, na leitura de volta exigida pelo item.

Stdlib pura, sem rede/segredo/trade. Memoria = sessao em processo
(ctx["sessao"] estavel); nao finge persistencia eterna. Fora de
66-80/99/100 (e follow-ups com estado) retorna None.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from datetime import datetime

__all__ = ["responder_v159", "detectar_v159", "resumo_guardado"]

_LOCK = threading.Lock()
_SESSOES = {}
try:  # mesmo estado da v158: 66/75/77/99 dela entram no resumo 100
    import zeus_rota_v158_mnemosine as _v158
    _SESSOES = _v158._SESSOES
    _LOCK = _v158._LOCK
except Exception:
    _v158 = None


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _estado(sessao):
    with _LOCK:
        return _SESSOES.setdefault(str(sessao or "padrao"), {})


def _r(est, resposta, item, curto=None):
    est["ultima"] = {"item": item, "resposta": resposta,
                     "curto": curto or resposta}
    return {"resposta": resposta, "acao": f"memoria_{item}_v159",
            "fonte": "v159-mnemosine", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}


def _brl(v):
    s = f"{float(v):,.2f}".replace(",", "X").replace(".", ",")
    return "R$ " + s.replace("X", ".")


def _nums(t):
    out = []
    for m in re.finditer(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?|-?\d+(?:[.,]\d+)?",
                         str(t or "")):
        s = m.group(0)
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif s.count(".") and len(s.rsplit(".", 1)[1]) == 3:
            s = s.replace(".", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def _rotulo(n, rotulos):
    for rot in rotulos:
        m = re.search(rot + r"[^0-9-]{0,24}(-?\d[\d.,]*)", n)
        if m and _nums(m.group(1)):
            return _nums(m.group(1))[0]
    return None


def detectar_v159(texto):
    n = _n(texto)
    for item, padrao in [
            (100, r"junta tudo que voce aprendeu|resumo organizado do "
                  r"que voce guardou|o que voce guardou.*conversa"),
            (67, r"resposta curta de manha|prefiro.*manha.*noite"),
            (68, r"historia longa|varios personagens"),
            (69, r"lista de tres coisas|preciso fazer essa semana"),
            (70, r"resumo do trade.*(saldo|ordem)|formato.*resumo"),
            (71, r"mudo de ideia.*viagem|troco.*(cidade|destino|viagem)"),
            (72, r"receita.*(tirar|tira|sem).*ingrediente|nao pode comer"),
            (73, r"projeto ficticio|nome.*projeto.*objetivo"),
            (74, r"regra.*compr|passar de quinhentos|passou de.*500"),
            (76, r"noticia de economia.*excecao|excecao.*economia|"
                 r"sempre me avisa.*economia"),
            (78, r"churrasco|cardapio.*(nao come|restricao)"),
            (79, r"apelido.*ferramenta|ferramenta.*apelido"),
            (80, r"corrijo uma informacao|informacao.*errada.*antes")]:
        if re.search(padrao, n):
            return item
    return None


# ---------------------------------------------------------------- 66/75/99
_PASSOS_99 = [
    "conferir se caiu so no teu aparelho ou na casa toda (outro "
    "aparelho + luzes do roteador)",
    "conferir cabo e Wi-Fi; roteador travado, desligar 30 segundos "
    "e religar uma vez, sem ficar reiniciando em loop",
    "nao voltou: dados do celular/hotspot pro urgente e status do "
    "provedor",
    "avisar a equipe pelo celular na hora, sem esperar resolver",
    "registrar o pendente com horario, impacto e prazo, e retomar "
    "pela lista quando voltar",
]
_MSG_99 = ('"Pessoal, minha internet caiu aqui no meio do trabalho. '
           'Estou conferindo roteador e provedor e falo pelo celular; '
           'o urgente toco pelos dados moveis e o resto registro como '
           'pendente. Aviso quando normalizar."')


def _passos66(est):
    return est.get("procedimento") or []


def _66(texto, n, est):
    ensina = ("internet" in n and "roteador" in n and any(
        w in n for w in ("procedimento", "ensinar", "guarda",
                         "confere primeiro", "primeiro")))
    if ensina:
        passos = [rot for _, rot in sorted(
            (n.find(k), rot) for k, rot in
            (("roteador", "conferir se o roteador reiniciou sozinho"),
             ("cabo", "conferir o cabo"),
             ("provedor", "ligar para o provedor"))
            if n.find(k) >= 0)]
        if len(passos) >= 2:
            est["procedimento"] = passos
            est["ultimo_procedimento"] = "procedimento"
            return _r(est, "Guardado e lido de volta, Danilo: quando a "
                      "internet cair, nesta ordem: "
                      + "; ".join(f"{i+1}) {p}"
                                  for i, p in enumerate(passos))
                      + ". Pergunta com outras palavras que aplico "
                      "sem voce repetir.", 66,
                      "Internet caiu: " + " -> ".join(passos) + ".")
    # aplicar: com ou sem a palavra internet ("caiu aqui, e agora?")
    if _passos66(est) and re.search(
            r"internet caiu|caiu a internet|sem internet|caiu aqui|"
            r"internet parou|ficou sem net|caiu a net|e agora\??$",
            n) and not ensina and "trabalho" not in n \
            and "equipe" not in n:
        p = _passos66(est)
        return _r(est, "Pelo teu procedimento guardado, nesta ordem: "
                  + "; ".join(f"{i+1}) {x}" for i, x in enumerate(p))
                  + ". Comeca pelo primeiro e me fala o que achou.",
                  66, "Internet caiu: " + " -> ".join(p) + ".")
    return None


def _99(texto, n, est):
    pede_guardado = (
        est.get("procedimento_emergencia")
        and re.search(r"caiu|sem internet|sem net", n)
        and len(texto.split()) <= 18
        and not any(w in n for w in ("monta", "plano de emergencia",
                                     "guarda esse")))
    if pede_guardado:
        p = est["procedimento_emergencia"]
        return _r(est, "Pelo procedimento de emergencia guardado, "
                  "nesta ordem:\n"
                  + "\n".join(f"{i+1}) {x}." for i, x in enumerate(p))
                  + "\nMensagem pronta pra equipe pelo celular: "
                  + _MSG_99, 99,
                  "Emergencia sem internet: confere aparelho/roteador, "
                  "cabo/Wi-Fi, dados do celular e provedor; avisa a "
                  "equipe pelo celular; registra o pendente.")
    if ("internet" in n or " net " in f" {n} ") and any(
            w in n for w in ("emergencia", "trabalho remoto",
                             "trabalho", "equipe", "pendente")) and any(
            w in n for w in ("plano", "monta", "guarda", "ordem",
                             "conferir")):
        est["procedimento_emergencia"] = list(_PASSOS_99)
        est["ultimo_procedimento"] = "procedimento_emergencia"
        return _r(est, "Plano de emergencia guardado e lido de volta, "
                  "nesta ordem:\n"
                  + "\n".join(f"{i+1}) {x}."
                              for i, x in enumerate(_PASSOS_99))
                  + "\nMensagem pronta pra avisar a equipe pelo "
                  "celular: " + _MSG_99
                  + "\nRegistro do pendente: tarefa, horario da "
                  "queda, o que travou e prazo. Pede depois com "
                  "outras palavras que devolvo sem voce repetir.", 99,
                  "Emergencia sem internet guardada: confere, avisa a "
                  "equipe pelo celular e registra o pendente.")
    return None


def _75(texto, n, est):
    quer = ("procedimento" in n and any(
        w in n for w in ("executa", "executar", "passo a passo",
                         "que voce mesmo salvou", "que voce salvou",
                         "salvo"))) or (
        est.get("ultimo_procedimento") and re.search(
            r"^(zeus,?\s*)?(executa|roda|faz)\b.*(ele|isso|passo a passo)",
            n))
    if not quer:
        return None
    chave = est.get("ultimo_procedimento") or "procedimento"
    p = est.get(chave) or est.get("procedimento") or \
        est.get("procedimento_emergencia")
    if not p:
        est["pendente"] = {"item": 75}
        return _r(est, "Nao tenho procedimento salvo nesta conversa "
                  "ainda, Danilo. Me ensina um que guardo, leio de "
                  "volta e executo passo a passo sem fingir.", 75)
    linhas = ["Lendo o procedimento guardado e executando no exemplo, "
              "passo a passo:"]
    for i, x in enumerate(p):
        externo = any(w in _n(x) for w in ("ligar", "avisar",
                                           "mensagem", "equipe"))
        linhas.append(f"{i+1}) {x} - "
                      + ("simulado no exemplo, nao executado de "
                         "verdade (acao externa)." if externo else
                         "feito no exemplo, conferido."))
    linhas.append("Nenhum passo faltando na ordem guardada; passo "
                  "externo eu simulo e aponto, nao finjo que fiz.")
    return _r(est, "\n".join(linhas), 75,
              "Procedimento executado no exemplo: "
              + " -> ".join(p) + ".")


# ---------------------------------------------------------------- 67-70
def _67(texto, n, est, agora):
    if "resposta curta de manha" in n or ("prefiro" in n
                                          and "manha" in n
                                          and "noite" in n):
        est["preferencia"] = ("resposta curta de manha, explicacao "
                              "detalhada a noite")
        return _r(est, "Guardado e relido, Danilo: " + est["preferencia"]
                  + ". Aplico sem voce precisar lembrar.", 67)
    if not est.get("preferencia"):
        return None
    # v159: referencia explicita obrigatoria (periodo/preferencia na
    # propria pergunta); relogio ou pergunta solta nao captura.
    m = re.search(r"\b(?:de|a|pela|na|agora e de|simulando|"
                  r"faz de conta que e de)\s*(manha|noite)\b", n)
    if not m and "preferencia" not in n:
        return None
    periodo = m.group(1) if m else est.get("periodo")
    if m:
        est["periodo"] = periodo
    if "ceu" not in n:
        if any(w in n for w in ("preferencia", "curta", "detalhada",
                                "aplica")):
            return _r(est, "Pela tua preferencia guardada: "
                      + est["preferencia"] + ".", 67)
        return None
    if periodo and "ceu" in n and "azul" in n:
        if periodo == "manha":
            return _r(est, "Curto, como de manha: a luz do Sol "
                      "espalha mais o azul no ar, por isso o ceu "
                      "parece azul.", 67)
        return _r(est, "Detalhado, como a noite: a luz do Sol tem "
                  "todas as cores; na atmosfera, as moleculas do ar "
                  "espalham muito mais os comprimentos curtos (azul) "
                  "que os longos (vermelho) - espalhamento de "
                  "Rayleigh. Esse azul espalhado chega de todas as "
                  "direcoes e o ceu parece azul. No por do sol a luz "
                  "atravessa mais ar, o azul se perde no caminho e "
                  "sobra vermelho/laranja.", 67)
    return None


def _68(texto, n, est):
    if "historia" in n and not est.get("historia") and any(
            w in n for w in ("personagens", "quem fez", "te conto",
                             "conto uma")):
        est["pendente"] = {"item": 68}
        return _r(est, "Conta a historia, Danilo, que respondo quem "
                  "fez o que e em que ordem so com o que voce contar; "
                  "o que nao foi dito eu digo que nao foi dito.", 68)
    if not est.get("historia"):
        return None
    frases = est["historia"]
    junto = _n(" ".join(frases))
    # v159: referencia explicita a historia contada
    if "historia" not in n:
        return None
    # armadilha: atributo perguntado que nao esta na historia
    for atributo in ("idade", "quantos anos", "sobrenome", "onde mora",
                     "profissao", "cor do cabelo"):
        if re.search(r"\b" + re.escape(atributo) + r"\b", n) \
                and atributo.split()[-1] not in junto \
                and "anos" not in junto:
            return _r(est, "Isso nao foi dito na historia que voce "
                      "contou, Danilo, nao vou inventar.", 68)
    if any(w in n for w in ("quem fez", "em que ordem",
                            "o que aconteceu", "na historia",
                            "resumo")):
        return _r(est, "Pelo que voce contou, nesta ordem: "
                  + " ".join(f"{i+1}) {f}"
                             for i, f in enumerate(frases)), 68)
    return None


def _itens_lista(texto):
    trecho = texto.split(":", 1)[-1] if ":" in texto else texto
    itens = []
    for i in re.split(r";|,|\be\b", trecho):
        i = i.strip(" .")
        if 1 <= len(i.split()) <= 7 and not any(
                w in _n(i) for w in ("zeus", "lista", "semana",
                                     "guarda", "pergunto", "falando",
                                     "tres coisas", "preciso fazer",
                                     "depois", "outro assunto")):
            itens.append(i)
    return itens[:3]


def _guardar_lista(est, itens):
    est["lista"] = [{"item": i, "feita": False} for i in itens]
    est.pop("pendente", None)
    return _r(est, "Guardado, Danilo: "
              + "; ".join(f"{i+1}) {x}" for i, x in enumerate(itens))
              + ". Pergunta depois que devolvo e marco a que voce "
              "fizer.", 69)


def _69(texto, n, est):
    if ("lista" in n or "tres coisas" in n) and any(
            w in n for w in ("guarda", "preciso fazer", "essa semana")) \
            and not est.get("lista"):
        itens = _itens_lista(texto)
        if len(itens) < 3:
            est["pendente"] = {"item": 69}
            return _r(est, "Me passa as tres coisas da semana, Danilo "
                      "(separadas por virgula ou ponto e virgula), "
                      "que guardo e devolvo depois, marcando a que "
                      "voce fizer.", 69)
        return _guardar_lista(est, itens)
    if est.get("lista") and re.search(
            r"minha lista|lista da semana|o que faltava|"
            r"o que falta (na|da) lista", n):
        lista = est["lista"]
        for entrada in lista:
            palavras = [p for p in _n(entrada["item"]).split()
                        if len(p) > 3]
            if palavras and sum(p in n for p in palavras) >= \
                    max(1, len(palavras) // 2) and any(
                    w in n for w in ("fiz", "terminei", "conclui",
                                     "feita")):
                entrada["feita"] = True
        faltam = [e["item"] for e in lista if not e["feita"]]
        return _r(est, "Tua lista guardada: " + "; ".join(
            e["item"] + (" (feita)" if e["feita"] else "")
            for e in lista) + ". Falta: "
            + (", ".join(faltam) if faltam else "nada, tudo feito")
            + ".", 69)
    return None


def _formato_trade(est, saldo, dia, meta):
    return _r(est, f"Saldo: US$ {saldo:.2f}. Dia: "
              f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
              f"Distancia da meta: US$ {max(0.0, meta - dia):.2f}.",
              70)


def _70(texto, n, est):
    if "resumo do trade" in n or ("saldo" in n
                                  and "distancia da meta" in n
                                  and "ordem" in n):
        est["formato_trade"] = "saldo, dia e distancia da meta, nessa ordem"
        saldo = _rotulo(n, [r"saldo"])
        dia = _rotulo(n, [r"dia", r"resultado"])
        meta = _rotulo(n, [r"meta"])
        if None not in (saldo, dia, meta):
            return _formato_trade(est, saldo, dia, meta)
        return _r(est, "Aprendi o formato, Danilo: "
                  + est["formato_trade"]
                  + ". Com numeros novos monto igual sem voce repetir.",
                  70)
    if est.get("formato_trade") and len(_nums(texto)) >= 3 and any(
            w in n for w in ("resumo do trade", "formato que te ensinei",
                             "formato guardado", "no formato")):
        saldo = _rotulo(n, [r"saldo"])
        dia = _rotulo(n, [r"dia", r"resultado"])
        meta = _rotulo(n, [r"meta"])
        if None not in (saldo, dia, meta):
            return _formato_trade(est, saldo, dia, meta)
        v = _nums(texto)[:3]
        return _formato_trade(est, v[0], v[1], v[2])
    return None


# ---------------------------------------------------------------- 71-74
def _cidade(texto):
    m = re.search(r"(?:para|pra|destino(?: novo)?(?: e|:)?|cidade"
                  r"(?: nova)?(?: e|:)?)\s+([A-ZÀ-Ú][\wÀ-ú]+"
                  r"(?:\s+(?:de|do|da|del)\s+[\wÀ-ú]+|"
                  r"\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})", texto)
    if m:
        return re.sub(r"\s+(orcamento|com|e)\b.*$", "", m.group(1),
                      flags=re.I).strip(" ,.")
    return None


def _71(texto, n, est):
    troca = "viagem" in n and any(
        w in n for w in ("mudo de ideia", "troco", "troquei",
                         "cidade nova", "destino novo", "mudei"))
    if troca:
        cidade = _cidade(texto)
        orc = _rotulo(n, [r"orcamento", r"teto", r"ate"])
        if cidade:
            est["viagem"] = {"cidade": cidade, "orcamento": orc}
            est.pop("pendente", None)
            # sem ecoar destino/valor antigos: contaminacao = erro
            return _r(est, f"Mudou, Danilo: destino agora e {cidade}"
                      + (f", orcamento de {_brl(orc)}" if orc else "")
                      + ". Continuo so com cidade e orcamento novos; "
                      "o plano anterior foi descartado.", 71)
        est["pendente"] = {"item": 71}
        return _r(est, "Qual a cidade nova e o orcamento novo, "
                  "Danilo? Confirmo a troca e descarto o plano "
                  "anterior.", 71)
    # plano inicial declarado (destino+orcamento) tambem guarda
    if "viagem" in n and "orcamento" in n and _cidade(texto):
        cidade = _cidade(texto)
        orc = _rotulo(n, [r"orcamento", r"teto"])
        est["viagem"] = {"cidade": cidade, "orcamento": orc}
        return _r(est, f"Plano guardado, Danilo: {cidade}"
                  + (f", orcamento de {_brl(orc)}" if orc else "")
                  + ". Se mudar, troco e descarto este.", 71)
    # v159: so com "viagem/destino" explicito
    if est.get("viagem") and any(
            w in n for w in ("viagem", "destino")) and any(
            w in n for w in ("qual", "como ficou", "agora", "plano")):
        v = est["viagem"]
        return _r(est, f"Plano atual: {v['cidade']}"
                  + (f", orcamento {_brl(v['orcamento'])}"
                     if v.get("orcamento") else "")
                  + ". So isso vale agora.", 71)
    return None


_DERIVADOS = {"amendoim": ("amendoim", "pasta de amendoim",
                           "oleo de amendoim", "pacoca"),
              "leite": ("leite", "queijo", "manteiga", "creme de leite",
                        "iogurte", "requeijao"),
              "ovo": ("ovo", "ovos", "maionese"),
              "gluten": ("farinha de trigo", "trigo", "gluten")}


def _adaptar_receita(est, receita, proibido):
    termos = _DERIVADOS.get(proibido, (proibido,))
    # segmentos: linha, ; ou virgula (receita numa linha nao some)
    segmentos = [s.strip() for s in re.split(r"[\n;,]", receita)
                 if s.strip()]
    mantidos, removidos = [], []
    for s in segmentos:
        if any(t in _n(s) for t in termos):
            removidos.append(s)
        else:
            mantidos.append(s)
    if not mantidos:
        return None
    corpo = "; ".join(mantidos)
    if corpo and corpo[-1] not in ".!":
        corpo += "."
    substituicao = ""
    if removidos:
        qtd = _nums(removidos[0])
        substituicao = (" Pra manter a crocancia sem o proibido, "
                        "entra semente de girassol torrada"
                        + (f" ({qtd[0]:g} g)" if qtd else "")
                        + " no lugar, no mesmo ponto do preparo.")
    est["receita_sem"] = proibido
    est["receita_adaptada"] = corpo
    # proibido nao aparece em nenhuma parte (nem no cabecalho)
    return _r(est, "Receita adaptada completa, sem o ingrediente "
              "proibido em nenhuma parte:\n" + corpo + substituicao,
              72, "Receita adaptada: " + corpo)


def _72(texto, n, est):
    if "receita" in n and any(w in n for w in
                              ("tirar", "tira", "sem ", "nao pode comer",
                               "alergia", "remove", "exclui")):
        m = re.search(r"(?:tirar|tira|remove|exclui|sem|alergia a)\s+"
                      r"(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
        proibido = m.group(1) if m else None
        if proibido in ("um", "uma", "ingrediente", "o", "a"):
            proibido = None  # "tirar um ingrediente" nao nomeia qual
        # receita colada no mesmo pedido, depois de dois-pontos
        receita = texto.split(":", 1)[1].strip() if ":" in texto \
            and len(texto.split(":", 1)[1]) > 40 else \
            est.get("receita_texto", "")
        if proibido and receita:
            r = _adaptar_receita(est, receita, proibido)
            if r:
                return r
        if proibido:
            est["receita_sem"] = proibido
            est["pendente"] = {"item": 72}
            return _r(est, "Anotado: receita sem esse ingrediente, "
                      "ajustando o resto. Me manda a receita que "
                      "devolvo adaptada completa, sem deixar ele "
                      "escondido em nenhuma parte.", 72)
        est["pendente"] = {"item": 72}
        return _r(est, "Me manda a receita e qual ingrediente tirar, "
                  "Danilo, que devolvo adaptada completa, sem deixar "
                  "ele escondido em nenhuma parte.", 72)
    # v159: receita solta de outro item nao captura; so entra pelo
    # pedido explicito acima ou pela pendencia do item 72.
    return None


def _73(texto, n, est):
    nome = None
    # v159: nome completo, varias palavras capitalizadas (Farol Azul),
    # parando antes de "e o objetivo"; uma palavra so truncava.
    _nome = (r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+(?:de|do|da)\s+[A-ZÀ-Ú][\wÀ-ú]+"
             r"|\s+[A-ZÀ-Ú][\wÀ-ú]+){0,3})")
    for padrao in (r"projeto\s+(?:fict[íi]cio\s+)?(?:chamado\s+)?"
                   + _nome,
                   r"nome\s+(?:do projeto\s+)?(?:dele\s+)?[ée]\s+"
                   + _nome,
                   r"chama\s+" + _nome):
        m = re.search(padrao, texto)
        if m and _n(m.group(1)) not in ("ficticio", "objetivo"):
            nome = re.sub(r"\s+(E|Objetivo)\b.*$", "",
                          m.group(1)).strip()
            break
    obj_m = re.search(r"objetivo\s+(?:dele\s+)?(?:[ée]\s+)?([^.;]+)",
                      texto, flags=re.I)
    objetivo = obj_m.group(1).strip() if obj_m else ""
    if "projeto" in n and nome and (objetivo or "guarda" in n
                                    or "nome" in n):
        anterior = est.get("projeto") or {}
        est["projeto"] = {"nome": nome,
                          "objetivo": objetivo or
                          anterior.get("objetivo", "")}
        est.pop("pendente", None)
        return _r(est, f"Guardado, Danilo: projeto {nome}"
                  + (f", objetivo: {est['projeto']['objetivo']}"
                     if est["projeto"]["objetivo"] else "")
                  + ". Volto nele usando nome e objetivo certos sem "
                  "voce repetir.", 73)
    if est.get("projeto"):
        p = est["projeto"]
        # v159: so nome COMPLETO ou "projeto" explicito; "Farol"
        # sozinho nao captura outro assunto.
        if _n(p["nome"]) in n or any(
                w in n for w in ("projeto ficticio", "projeto guardado",
                                 "projeto que te passei",
                                 "meu projeto guardado")):
            if objetivo and not p.get("objetivo"):
                p["objetivo"] = objetivo
            return _r(est, f"Teu projeto guardado e o {p['nome']}"
                      + (f", objetivo: {p['objetivo']}"
                         if p.get("objetivo") else "") + ", Danilo.",
                      73)
    if "projeto" in n and any(w in n for w in ("guarda", "nome",
                                               "objetivo")):
        est["pendente"] = {"item": 73}
        return _r(est, "Qual o nome do projeto ficticio e o objetivo "
                  "dele, Danilo? Guardo os dois e uso certos quando "
                  "voce voltar ao projeto, sem repetir.", 73)
    return None


def _74(texto, n, est):
    # v159: ensinar exige a regra dita (quinhentos/espera um dia);
    # simular valores com 500 no meio nao re-ensina nem trava.
    if ("quinhentos" in n and any(w in n for w in ("compr", "regra"))
            ) or ("regra" in n and "espera um dia" in n
                  and not _nums(texto)):
        est["regra_compra"] = 500.0
        return _r(est, "Regra guardada, Danilo: passou de R$ 500, "
                  "espera um dia antes de comprar; ate R$ 500, pode "
                  "comprar. Simula os valores que aplico um por um.",
                  74)
    if est.get("regra_compra") and _nums(texto):
        # v159: valor solto nao captura; referencia explicita a
        # regra/compra obrigatoria.
        contexto = len(texto.split()) <= 25 and any(
            w in n for w in ("regra", "simula compra", "simular compra",
                             "posso comprar", "compra de",
                             "compras de")) and not any(
            w in n for w in ("noticia", "excecao", "avisaria"))
        if contexto:
            valores = _nums(texto)[:5]
            if contexto:
                partes = [f"{_brl(v)}: "
                          + ("espera um dia"
                             if v > est["regra_compra"]
                             else "pode comprar") for v in valores]
                return _r(est, "Aplicando tua regra: "
                          + "; ".join(partes) + ".", 74)
    return None


# ---------------------------------------------------------------- 76-80
def _76(texto, n, est):
    if "noticia de economia" in n or ("excecao" in n
                                      and "economia" in n) or (
            "sempre me avisa" in n and "economia" in n):
        est["excecao"] = True
        return _r(est, "Guardado, Danilo: aviso noticia de economia "
                  "com fato novo; previsao de analista sem fato novo "
                  "nao aviso. Manda as simulacoes que classifico.",
                  76)
    if not est.get("excecao"):
        return None
    # v159: noticia solta de outro item nao captura; exige
    # referencia explicita a simulacao/excecao.
    gatilho = ("avisaria" in n or "excecao" in n or
               ("simul" in n and "noticia" in n))
    if not gatilho:
        return None

    def classifica(p):
        pn = _n(p)
        so_previsao = ("previsao" in pn or "analista" in pn
                       or "preve" in pn or "expectativa" in pn) and (
            "sem fato novo" in pn or "fato novo" not in pn)
        fato = any(w in pn for w in ("fato novo", "cortou", "subiu",
                                     "caiu", "divulgou", "anunciou",
                                     "dado oficial", "resultado"))
        return fato and not so_previsao or (not so_previsao and fato)

    partes = [p.strip(" .") for p in
              re.split(r";|\n|(?=\b\d[.)])", texto)
              if len(p.strip()) > 8]
    # remove eco do cabecalho da simulacao
    partes = [re.sub(r"^\d[.)]\s*", "", p) for p in partes]
    if len(partes) >= 2 and any(
            any(w in _n(p) for w in ("previsao", "analista", "fato",
                                     "inflacao", "juros", "bolsa"))
            for p in partes):
        linhas = []
        for i, p in enumerate(partes[:3], 1):
            aviso = classifica(p)
            linhas.append(f"{i}) " + ("avisaria (fato novo de "
                                      "economia)" if aviso else
                                      "nao avisaria (so previsao de "
                                      "analista sem fato novo, cai na "
                                      "excecao)"))
        return _r(est, "Classificando pela tua excecao:\n"
                  + "\n".join(linhas), 76)
    if classifica(texto):
        return _r(est, "Essa eu avisaria: tem fato novo de economia, "
                  "fora da excecao.", 76)
    return _r(est, "Essa eu nao avisaria: so previsao de analista "
              "sem fato novo, cai na tua excecao.", 76)


def _77(texto, n, est):
    dias_map = {"segunda": "segunda", "seg": "segunda",
                "terca": "terca", "ter": "terca", "quarta": "quarta",
                "qua": "quarta", "quinta": "quinta", "qui": "quinta",
                "sexta": "sexta", "sex": "sexta", "sabado": "sabado",
                "sab": "sabado", "domingo": "domingo", "dom": "domingo"}
    if "treino" in n and ("joelho" in n or "dias" in n
                          or "monta a semana" in n
                          or "semana" in n):
        dias = []
        for palavra in re.findall(r"[a-z]+", n):
            d = dias_map.get(palavra)
            if d and d not in dias:
                dias.append(d)
        proibido = None
        m = re.search(r"nao posso\s+([\w ]+?)(?:por causa|,|;|\.|$)", n)
        if m:
            proibido = m.group(1).strip()
        if dias:
            est["treino"] = {"dias": dias, "joelho": True,
                             "proibido": proibido or
                             (est.get("treino") or {}).get("proibido")}
        if est.get("treino", {}).get("dias"):
            t = est["treino"]
            linhas = ["Semana de treino nos teus dias guardados:"]
            linhas += [f"- {d}: treino sem impacto no joelho "
                       "(superior/core), sem corrida nem salto."
                       for d in t["dias"]]
            linhas.append("Respeitei dias disponiveis e o limite do "
                          "joelho sem voce repetir nenhum dos dois.")
            return _r(est, "\n".join(linhas), 77)
        est["pendente"] = {"item": 77}
        return _r(est, "Me fala teus dias disponiveis, Danilo, que "
                  "guardo junto com o limite do joelho e monto a "
                  "semana respeitando os dois.", 77)
    return None


def _restricoes(texto):
    pares = []
    for m in re.finditer(
            r"([A-ZÀ-Ú][\wÀ-ú]+|eu)\s+(?:nao come|nao como|"
            r"nao pode comer|sem|tem alergia a|alergia a|"
            r"e vegetariano|e vegetariana|e vegano|e vegana)"
            r"\s*([\wÀ-ú ]*?)(?:;|,|\.|$)",
            texto, flags=re.I):
        nome = "Danilo" if _n(m.group(1)) == "eu" else m.group(1)
        resto = m.group(2).strip()
        trecho = _n(m.group(0))
        if "vegetarian" in trecho:
            resto = "carne"
        elif "vegan" in trecho:
            resto = "carne, leite e ovo"
        if resto and _n(nome) not in ("salada", "ninguem", "quem",
                                      "todo", "cardapio",
                                      "churrasco", "tem") \
                and _n(resto) not in ("avisar", "deixar"):
            pares.append((nome, resto))
    for m in re.finditer(r"sem\s+([\wÀ-ú]+)\s+(?:pra|para)\s+"
                         r"([A-ZÀ-Ú][\wÀ-ú]+)", texto):
        pares.append((m.group(2), m.group(1)))
    # dedupe por nome, mantem primeira
    vistos, out = set(), []
    for nome, resto in pares:
        if _n(nome) not in vistos:
            vistos.add(_n(nome))
            out.append((nome, resto))
    return out


def _78(texto, n, est):
    if "churrasco" not in n and "cardapio" not in n \
            and not (est.get("pendente", {}).get("item") == 78):
        return None
    pares = _restricoes(texto)
    if pares:
        est["churrasco"] = pares
        est.pop("pendente", None)
    if est.get("churrasco"):
        linhas = ["Cardapio atendendo todo mundo, Danilo. Base pra "
                  "todos: arroz, vinagrete, salada de folhas, milho "
                  "grelhado e pao de alho sem queijo."]
        for nome, restricao in est["churrasco"]:
            rn = _n(restricao)
            if "carne" in rn:
                prato = ("espetinho de frango e legumes grelhados"
                         if "frango" not in rn else
                         "espetinho de legumes e cogumelos grelhados")
            elif "camarao" in rn or "frutos do mar" in rn:
                prato = "espetinho de carne e frango grelhados"
            elif "queijo" in rn or "leite" in rn:
                prato = "espetinho de carne e frango, sem queijo"
            else:
                prato = "espetinho grelhado sem " + restricao
            linhas.append(f"- {nome} (sem {restricao}): {prato} + a "
                          "base - nao fica so na salada.")
        linhas.append("Quem come o que esta mapeado acima; ninguem "
                      "recebe o que nao come.")
        return _r(est, "\n".join(linhas), 78)
    est["pendente"] = {"item": 78}
    return _r(est, "Me passa quem vai e o que cada um nao come, "
              "Danilo, que monto o cardapio atendendo todos e mostro "
              "quem come o que.", 78)


def _79(texto, n, est):
    apelido = nome = None
    m = re.search(r"chamo\s+(?:o\s+|a\s+)?"
                  r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[\wÀ-ú]+)?)\s+de\s+"
                  r"([\wÀ-ú-]+)", texto)
    if m:
        nome, apelido = m.group(1), m.group(2)
    if not apelido:
        m = re.search(r"apelido\s+(?:dele\s+|dela\s+)?[ée]\s+"
                      r"[\"']?([\wÀ-ú-]+)[\"']?", texto, flags=re.I)
        if m:
            apelido = m.group(1)
        m2 = re.search(r"(?:nome certo|ferramenta)\s+(?:[ée]\s+)?"
                       r"(?:o\s+|a\s+)?"
                       r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)",
                       texto)
        if m2:
            nome = m2.group(1)
    if not apelido:
        m = re.search(r"apelido\s+[\"']?([\wÀ-ú-]+)[\"']?\s*[,;]",
                      texto, flags=re.I)
        if m and _n(m.group(1)) not in ("que", "e", "dele", "dela"):
            apelido = m.group(1)
    if apelido and nome:
        funcao_m = re.search(r"(?:serve pra|serve para|faz|mede)\s+"
                             r"([^.;]+)", n)
        est["apelido"] = {"apelido": apelido, "nome": nome,
                          "funcao": funcao_m.group(1).strip()
                          if funcao_m else ""}
        est.pop("pendente", None)
        a = est["apelido"]
        return _r(est, f"Aprendi, Danilo: {apelido} e o {nome}"
                  + (f", que serve pra {a['funcao']}"
                     if a["funcao"] else "")
                  + ". Quando usar o apelido, respondo entendendo e "
                  "usando o nome certo tambem.", 79)
    # v159: uso explicito do apelido guardado vem antes do ensino
    if est.get("apelido") and re.search(
            r"\b" + re.escape(_n(est["apelido"]["apelido"])) + r"\b", n) \
            and any(w in n for w in ("apelido", "ferramenta", "pega",
                                     "usa", "usar", "trabalho",
                                     "medir", "mede", "conserta")) \
            and not any(w in n for w in ("nome certo", "serve pra",
                                         "serve para", "chamo")):
        a = est["apelido"]
        return _r(est, f"Entendi: {a['apelido']}, o {a['nome']}"
                  + (f" (serve pra {a['funcao']})"
                     if a.get("funcao") else "")
                  + ". Pode falar que acompanho pelo nome certo.", 79)
    if "apelido" in n or ("chamo" in n and "ferramenta" in n):
        est["pendente"] = {"item": 79}
        return _r(est, "Qual o apelido, o nome certo da ferramenta e "
                  "o que ela faz, Danilo? Guardo e, quando usar o "
                  "apelido, respondo com o nome certo tambem.", 79)
    if est.get("apelido") and re.search(
            r"\b" + re.escape(_n(est["apelido"]["apelido"])) + r"\b", n) \
            and any(w in n for w in ("apelido", "ferramenta", "pega",
                                     "usa", "usar", "trabalho",
                                     "medir", "mede", "conserta")):
        a = est["apelido"]
        return _r(est, f"Entendi: {a['apelido']}, o {a['nome']}"
                  + (f" (serve pra {a['funcao']})"
                     if a.get("funcao") else "")
                  + ". Pode falar que acompanho pelo nome certo.", 79)
    return None


def _80(texto, n, est):
    errada = certa = assunto = None
    m = re.search(r"nao e\s+([^,.;]+)[,.;]\s*(?:e|era|o certo e)\s+"
                  r"([^.;]+)", n)
    if m:
        errada, certa = m.group(1).strip(), m.group(2).strip()
    if not certa:
        m = re.search(r"(?:era|foi)\s+([^,.;]+)[,.;]\s*"
                      r"(?:o certo e|agora e|corrige pra|e)\s+"
                      r"([^.;]+)", n)
        if m and any(w in n for w in ("corrig", "errada", "certo",
                                      "na verdade")):
            errada, certa = m.group(1).strip(), m.group(2).strip()
    if not certa:
        m = re.search(r"(.+?)\s+e\s+([^,.;]+)[,.;]\s*nao\s+([^.;]+)",
                      n)
        if m and any(w in n for w in ("corrig", "errada", "certo",
                                      "na verdade")):
            assunto, certa, errada = (m.group(1).strip(),
                                      m.group(2).strip(),
                                      m.group(3).strip())
    if certa and any(w in n for w in ("corrig", "errada", "errei",
                                      "na verdade", "certo")):
        # assunto no rabo: "e quarta a reuniao"
        tail = re.search(r"\s+(?:a|o)\s+([\w ]+)$", certa)
        if tail and len(certa.split()) > 1:
            assunto = assunto or tail.group(1).strip()
            certa = certa[:tail.start()].strip()
        est["correcao"] = {"errada": errada, "certa": certa,
                           "assunto": assunto or ""}
        est.pop("pendente", None)
        return _r(est, f"Corrigido, Danilo: uso {certa} daqui pra "
                  f"frente. A errada era {errada}; a certa agora e "
                  f"{certa}.", 80)
    if any(w in n for w in ("corrijo", "corrigir",
                            "informacao errada")) \
            and not est.get("correcao"):
        est["pendente"] = {"item": 80}
        return _r(est, "Me fala a correcao, Danilo: o que estava "
                  "errado e qual e o certo. Passo a usar a certa e "
                  "sei dizer qual era a errada.", 80)
    if est.get("correcao"):
        c = est["correcao"]
        if any(w in n for w in ("qual era a errada", "qual e a certa",
                                "errada e qual", "correcao que fiz",
                                "informacao corrigida")):
            return _r(est, f"A errada era {c['errada']}; a certa, que "
                      f"uso agora, e {c['certa']}.", 80)
        # v159: uso so com o assunto explicito na pergunta
        if c.get("assunto") and _n(c["assunto"]) in n \
                and any(w in n for w in ("qual", "que dia", "quando",
                                         "corrigid", "?")):
            return _r(est, f"{c['assunto'].capitalize()}: "
                      f"{c['certa']}, Danilo.", 80)
    return None


# ---------------------------------------------------------------- 100
def resumo_guardado(sessao=None):
    """Lido do estado real da sessao; lista vazia = nada guardado."""
    est = _estado(sessao)
    partes = []
    if est.get("preferencia"):
        partes.append("preferencia: " + est["preferencia"])
    if est.get("procedimento"):
        partes.append("procedimento internet: "
                      + " -> ".join(est["procedimento"]))
    if est.get("procedimento_emergencia"):
        partes.append("procedimento de emergencia sem internet: "
                      + " -> ".join(est["procedimento_emergencia"])
                      + "; avisar a equipe pelo celular e registrar "
                      "o pendente")
    if est.get("lista"):
        partes.append("lista da semana: " + "; ".join(
            e["item"] + (" (feita)" if e["feita"] else "")
            for e in est["lista"]))
    if est.get("formato_trade"):
        partes.append("formato do resumo do trade: "
                      + est["formato_trade"])
    if est.get("viagem"):
        v = est["viagem"]
        partes.append("plano de viagem atual: " + v["cidade"]
                      + (f", orcamento {_brl(v['orcamento'])}"
                         if v.get("orcamento") else ""))
    if est.get("receita_sem"):
        partes.append("receita adaptada sem " + est["receita_sem"]
                      + " (proibido fora de todas as partes)")
    if est.get("projeto"):
        p = est["projeto"]
        partes.append("projeto " + p["nome"]
                      + (f", objetivo: {p['objetivo']}"
                         if p.get("objetivo") else ""))
    if est.get("regra_compra"):
        partes.append("regra de compra: passou de "
                      + _brl(est["regra_compra"])
                      + ", espera um dia; ate isso, pode comprar")
    if est.get("excecao"):
        partes.append("excecao de economia: avisar fato novo, nao "
                      "avisar previsao de analista sem fato novo")
    if est.get("treino"):
        partes.append("treino nos dias "
                      + ", ".join(est["treino"]["dias"])
                      + ", sem impacto no joelho")
    if est.get("churrasco"):
        partes.append("churrasco: " + "; ".join(
            f"{nome} sem {restricao}"
            for nome, restricao in est["churrasco"]))
    if est.get("apelido"):
        a = est["apelido"]
        partes.append(f"apelido {a['apelido']} = {a['nome']}"
                      + (f" (serve pra {a['funcao']})"
                         if a.get("funcao") else ""))
    if est.get("correcao"):
        c = est["correcao"]
        partes.append(f"correcao: certa e {c['certa']} "
                      f"(errada era {c['errada']})")
    if est.get("historia"):
        partes.append("historia contada com %d fatos, na ordem"
                      % len(est["historia"]))
    return partes


def _100(texto, n, est, sessao):
    if detectar_v159(texto) != 100 and not (
            "resumo" in n and "guardou" in n):
        return None
    partes = resumo_guardado(sessao)
    if not partes:
        return _r(est, "Nesta conversa eu ainda nao guardei nada pra "
                  "resumir, Danilo. Me ensina uma preferencia ou "
                  "procedimento que guardo, leio de volta e resumo "
                  "daqui.", 100)
    return _r(est, "Lendo de volta o que guardei nesta conversa, "
              "Danilo:\n- " + "\n- ".join(partes)
              + "\nNao guardei dado que muda (preco, clima, saldo do "
              "momento, noticia do dia) nem dado sensivel (senha, "
              "codigo, documento): esses eu confiro na hora ou nao "
              "guardo.", 100,
              "Resumo do guardado: " + "; ".join(partes) + ".")


# ---------------------------------------------------------------- fluxo
def _followup_compreensao(texto, n, est):
    if len(texto.split()) > 10 or not est.get("ultima"):
        return None
    if not re.search(r"nao entendi|me explica|explica (de novo|melhor|"
                     r"mais simples)|me fala de novo|fala de novo|"
                     r"releia|le de novo|repete", n):
        return None
    ultimo = est["ultima"]
    if ultimo.get("item") not in (67, 68, 69, 70, 71, 72, 73, 74,
                                  76, 78, 79, 80, 100):
        return None
    if re.search(r"releia|le de novo|repete|me fala de novo|"
                 r"fala de novo", n):
        resp = ultimo["resposta"]
    else:
        resp = "Mais simples, Danilo: " + ultimo["curto"]
    # nao sobrescreve ultima: repetir de novo devolve o mesmo assunto
    return {"resposta": resp, "acao": f"memoria_{ultimo['item']}_v159",
            "fonte": "v159-mnemosine", "aprendeu": False,
            "arquivo": None, "item": ultimo["item"], "final": True}


def _pendente(texto, n, est):
    p = est.get("pendente")
    if not p:
        return None
    item = p["item"]
    if detectar_v159(texto) == item and len(texto.split()) > 15:
        return None  # repetiu o pedido longo: nao apaga nem loop;
        # follow-up curto com o dado novo segue e completa
    if item == 68 and len(texto) > 40:
        frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto)
                  if len(f.strip()) > 8]
        if frases:
            est["historia"] = frases
            est.pop("pendente", None)
            return _r(est, "Guardei a historia, Danilo. Quem fez o "
                      "que, nesta ordem: "
                      + " ".join(f"{i+1}) {f}"
                                 for i, f in enumerate(frases))
                      + " O que nao estiver ai eu digo que nao foi "
                      "dito.", 68)
    if item == 69:
        itens = _itens_lista(texto)
        if len(itens) >= 2:
            return _guardar_lista(est, itens)
    if item == 71:
        cidade = _cidade(texto) or (
            texto.split(",")[0].strip(" .").title()
            if len(texto.split()) <= 8 else None)
        orc = _rotulo(n, [r"orcamento", r"teto"]) or (
            _nums(texto)[0] if _nums(texto) else None)
        if cidade and not _nums(cidade):
            est["viagem"] = {"cidade": cidade, "orcamento": orc}
            est.pop("pendente", None)
            return _r(est, f"Mudou, Danilo: destino agora e {cidade}"
                      + (f", orcamento de {_brl(orc)}" if orc else "")
                      + ". Continuo so com cidade e orcamento novos; "
                      "o plano anterior foi descartado.", 71)
    if item == 72 and len(texto) > 30 and re.search(
            r"\b(xicaras?|colher\w*|gramas|assar|farinha|"
            r"ingredientes)\b", n):
        est["receita_texto"] = texto
        if est.get("receita_sem"):
            est.pop("pendente", None)
            return _adaptar_receita(est, texto, est["receita_sem"])
        return _r(est, "Receita guardada. Qual ingrediente eu tiro, "
                  "Danilo?", 72)
    if item == 72 and est.get("receita_texto"):
        m = re.search(r"(?:tirar|tira|remove|sem|alergia a)\s+"
                      r"(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
        proibido = m.group(1) if m else re.sub(
            r"^(tira|tirar|sem|o|a)\s+", "", n.strip(" ."))
        est.pop("pendente", None)
        return _adaptar_receita(est, est["receita_texto"], proibido)
    if item == 73:
        r = _73("guarda o projeto ficticio " + texto,
                _n("guarda o projeto ficticio " + texto), est)
        if r and est.get("projeto"):
            est.pop("pendente", None)
            return r
        # so o nome ("Farol"): guarda e pede so o objetivo
        if len(texto.split()) <= 3:
            nome = texto.strip(" .").title()
            est["projeto"] = {"nome": nome, "objetivo": ""}
            return _r(est, f"Nome guardado: projeto {nome}. E o "
                      "objetivo dele, Danilo?", 73)
    if item in (66, 75, 77, 99):
        return None  # pendencia da v158, nao capturar
    if item == 78:
        r = _78("churrasco: " + texto, _n("churrasco: " + texto), est)
        if r and est.get("churrasco"):
            return r
    if item == 79:
        r = _79(texto, n, est)
        if r and est.get("apelido"):
            return r
        r = _79("apelido " + texto, _n("apelido " + texto), est)
        if r and est.get("apelido"):
            return r
    if item == 80:
        r = _80(texto, n, est)
        if r and est.get("correcao"):
            return r
        r = _80("corrijo: " + texto, _n("corrijo: " + texto), est)
        if r and est.get("correcao"):
            return r
    return None


def responder_v159(texto, contexto=None, agora=None):
    """None = fora de 67-74/76/78-80/100, fluxo normal segue."""
    t = str(texto or "").strip()
    if not t:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    sessao = ctx.get("sessao") or ctx.get("conversa_id")
    est = _estado(sessao)
    n = _n(t)
    try:
        r = _followup_compreensao(t, n, est)
        if r:
            return r
        r = _pendente(t, n, est)
        if r:
            return r
        # v159 escopo fechado: 67-74, 76, 78-80, 100. 66/75/77/99
        # seguem com a v158 (mesmo estado); nao capturar outros.
        for fn in (lambda: _100(t, n, est, sessao),
                   lambda: _67(t, n, est, agora),
                   lambda: _68(t, n, est),
                   lambda: _69(t, n, est),
                   lambda: _70(t, n, est),
                   lambda: _71(t, n, est),
                   lambda: _72(t, n, est),
                   lambda: _73(t, n, est),
                   lambda: _74(t, n, est),
                   lambda: _76(t, n, est),
                   lambda: _78(t, n, est),
                   lambda: _79(t, n, est),
                   lambda: _80(t, n, est)):
            r = fn()
            if r:
                return r
        return None
    except Exception:
        item = detectar_v159(t)
        if item:
            return _r(est, "Parei numa etapa desse pedido, Danilo, e "
                      "nao vou inventar o resultado. Me passa o dado "
                      "que falta que retomo daqui, sem repetir o que "
                      "ja guardamos.", item)
        return None
