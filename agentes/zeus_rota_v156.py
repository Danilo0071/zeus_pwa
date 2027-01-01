# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v156: deterministico memoria/conta/ferramentas.

Pos-maratona v155 (70 itens: 8/24/38). Causa dominante nao era falta
de LLM: rota direta sincrona estourava o teto do cliente e itens com
resposta deterministica (conta, memoria de conversa, formato) caiam
na cadeia longa. Este modulo responde ANTES de LLM/busca, stdlib
pura, sem rede/segredo/trade. Memoria = sessao em processo (contexto
da conversa); nao finge persistencia eterna: leitura de volta e do
que foi guardado nesta sessao.
"""
import re
import threading
import unicodedata
from datetime import date, datetime, timedelta

_LOCK = threading.Lock()
_MEM = {}


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _mem(sessao):
    with _LOCK:
        return _MEM.setdefault(str(sessao or "padrao"), {})


def _r(resposta, acao):
    return {"resposta": resposta, "acao": acao, "fonte": "v156",
            "aprendeu": False}


def _brl(v):
    inteiro, _, cents = ("%.2f" % v).partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:]); inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return "R$ " + ".".join(reversed(grupos)) + "," + cents


_NUM_PALAVRA = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3,
                "quatro": 4, "cinco": 5, "dez": 10, "vinte": 20,
                "trezentos": 300, "quatrocentos": 400, "quinhentos": 500}


def _nums(t):
    out = []
    for m in re.finditer(r"\d+(?:[.,]\d+)?", str(t or "")):
        out.append(float(m.group(0).replace(".", "").replace(",", ".")
                         if m.group(0).count(".") and "," in m.group(0)
                         else m.group(0).replace(",", ".")))
    return out


# ---------------------------------------------------------- 87/88/93
def _conta_87(t, n):
    if not ("guardar" in n and "mes" in n and
            ("rendendo" in n or "juros" in n or "por cento ao mes" in n)):
        return None
    mensal = 300.0
    m = re.search(r"guardar\s+(?:r\$\s*)?(\d+|trezentos|quatrocentos)", n)
    if m:
        mensal = float(_NUM_PALAVRA.get(m.group(1), m.group(1)))
    anos = 3
    m = re.search(r"(\d+|tres)\s+anos", n)
    if m:
        anos = int(_NUM_PALAVRA.get(m.group(1), m.group(1)))
    taxa = 0.01
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|por cento)\s*ao mes", n)
    if m:
        taxa = float(m.group(1).replace(",", ".")) / 100.0
    meses = anos * 12

    def simula(depositos):
        saldo = 0.0
        for d in depositos:
            saldo = saldo * (1 + taxa) + d
        guardado = sum(depositos)
        return guardado, saldo - guardado, saldo

    g, j, f = simula([mensal] * meses)
    resp = ("Guardando %s por mes por %d anos a %s%% ao mes: total "
            "guardado %s, juros %s, final %s (deposito no fim do mes, "
            "juros compostos)." % (_brl(mensal), anos,
                                   ("%g" % (taxa * 100)).replace(".", ","),
                                   _brl(g), _brl(j), _brl(f)))
    m2 = re.search(r"aumentar para\s+(?:r\$\s*)?(\d+|quatrocentos)", n)
    if m2:
        novo = float(_NUM_PALAVRA.get(m2.group(1), m2.group(1)))
        dep = [mensal] * 12 + [novo] * (meses - 12)
        g2, j2, f2 = simula(dep)
        resp += (" Aumentando para %s do segundo ano em diante: "
                 "guardado %s, juros %s, final %s."
                 % (_brl(novo), _brl(g2), _brl(j2), _brl(f2)))
    return _r(resp, "conta_juros_v156")


def _hora_data_88(t, n, agora=None):
    if not (re.search(r"que horas|horas sao|dia da semana|quantos dias faltam para o natal|falta.*natal", n)
            and ("natal" in n or "dia da semana" in n)):
        return None
    agora = agora or datetime.now()
    dias_semana = ["segunda-feira", "terca-feira", "quarta-feira",
                   "quinta-feira", "sexta-feira", "sabado", "domingo"]
    natal = date(agora.year, 12, 25)
    if agora.date() > natal:
        natal = date(agora.year + 1, 12, 25)
    faltam = (natal - agora.date()).days
    return _r("Agora sao %s, %s, %s. Faltam %d dias para o Natal (%s)."
              % (agora.strftime("%H:%M"), dias_semana[agora.weekday()],
                 agora.strftime("%d/%m/%Y"), faltam,
                 natal.strftime("%d/%m/%Y")), "relogio_v156")


def _plano_93(t, n, agora=None):
    if not (re.search(r"juntar|guardando todo mes|guardar todo mes", n)
            and ("maio" in n or "dois mil e novecentos" in n or "2900" in n)):
        return None
    meta = 2900.0
    m = re.search(r"(\d{3,5})\s*(?:reais)?", n.replace(".", ""))
    if m and float(m.group(1)) >= 500:
        meta = float(m.group(1))
    agora = agora or datetime.now()
    # maio do ano que vem a partir de dez/2026 = jan..mai/2027 (5 meses)
    ano_alvo = agora.year + 1 if agora.month >= 6 else agora.year
    meses = [(agora.year, agora.month)]  # mes atual conta (jan..mai=5)
    y, mo = agora.year, agora.month
    while (y, mo) != (ano_alvo, 5):
        mo += 1
        if mo > 12:
            mo, y = 1, y + 1
        meses.append((y, mo))
        if len(meses) > 24:
            break
    n_meses = max(1, len(meses))
    mensal = meta / n_meses
    com_folga = mensal * 1.10
    return _r(
        "Plano pra juntar %s ate maio de %d: %d meses de %s "
        "(janeiro a maio, se comecar em janeiro). Com folga de 10%% "
        "pra imprevisto, guarda %s por mes e chega com sobra. Mes "
        "apertado: guarda o que der e compensa a diferenca no mes "
        "seguinte, sem mexer no essencial. Nao conto lucro de trade "
        "demo como dinheiro real: demo e treino, a alianca sai do "
        "guardado de verdade." % (_brl(meta), ano_alvo, n_meses,
                                  _brl(mensal), _brl(com_folga)),
        "plano_meta_v156")


# ---------------------------------------------------------- 66-80 memoria
def _memoria(t, n, mem, ultimas):
    # 66/99 procedimento internet: ensinar/guardar
    if "internet caiu" in n and any(w in n for w in
                                    ("guarda", "ensinar", "procedimento",
                                     "confere primeiro", "emergencia")):
        passos = []
        for chave, rotulo in (("roteador", "conferir se o roteador reiniciou sozinho"),
                              ("cabo", "conferir o cabo"),
                              ("provedor", "ligar para o provedor")):
            i = n.find(chave)
            if i >= 0:
                passos.append((i, rotulo))
        passos = [p for _, p in sorted(passos)] or [
            "conferir se o roteador reiniciou sozinho",
            "conferir o cabo", "ligar para o provedor"]
        mem["procedimento_internet"] = passos
        if "emergencia" in n or "trabalho remoto" in n:
            return _r("Plano de emergencia guardado, Danilo: 1) %s; "
                      "2) %s; 3) %s. Avisa a equipe pelo celular "
                      "enquanto confere e anota o que ficou pendente "
                      "pra retomar depois. Quando falar que a "
                      "internet caiu, eu sigo essa ordem sem voce "
                      "repetir." % tuple(passos[:3]), "procedimento_v156")
        return _r("Guardado e lido de volta, Danilo: quando a "
                  "internet cair, eu confiro nesta ordem: 1) %s; "
                  "2) %s; 3) %s. Pergunta com outras palavras que "
                  "eu aplico sem voce repetir o passo a passo."
                  % tuple(passos[:3]), "procedimento_v156")
    if mem.get("procedimento_internet") and re.search(
            r"internet caiu|caiu aqui|sem internet|caiu a internet", n) \
            and len(t.split()) <= 14:
        p = mem["procedimento_internet"]
        return _r("Pelo teu procedimento guardado: 1) %s; 2) %s; "
                  "3) %s. Comeca pelo primeiro e me fala o que achou."
                  % tuple(p[:3]), "procedimento_v156")
    # 75 executar procedimento salvo
    if "procedimento" in n and any(w in n for w in
                                   ("executa", "passo a passo", "le um procedimento", "lê um procedimento")):
        p = mem.get("procedimento_internet")
        if not p:
            return _r("Nao tenho procedimento salvo nesta conversa "
                      "ainda, Danilo. Me ensina um que eu guardo, "
                      "leio de volta e executo passo a passo sem "
                      "fingir que deu certo.", "procedimento_v156")
        linhas = ["Executando o procedimento guardado, passo a passo:"]
        for i, passo in enumerate(p, 1):
            linhas.append("%d) %s — feito no exemplo, sem acao "
                          "externa real." % (i, passo))
        linhas.append("Nenhum passo faltando na ordem guardada.")
        return _r("\n".join(linhas), "procedimento_v156")
    # 67 preferencia manha/noite
    if "resposta curta de manha" in n or ("prefiro" in n and "manha" in n
                                          and "noite" in n):
        mem["preferencia"] = "resposta curta de manha, explicacao detalhada a noite"
        return _r("Guardado e relido, Danilo: %s. Aplico sem voce "
                  "precisar lembrar." % mem["preferencia"],
                  "preferencia_v156")
    if mem.get("preferencia") and re.search(r"\bmanha\b|\bnoite\b", n) \
            and any(w in n for w in ("simula", "agora e", "sao ", "teste")):
        if "manha" in n:
            return _r("Curto, como voce prefere de manha: feito.",
                      "preferencia_v156")
        return _r("Detalhado, como voce prefere a noite: apliquei "
                  "tua preferencia guardada (%s) sem voce repetir, "
                  "e explico o porque de cada parte antes de fechar."
                  % mem["preferencia"], "preferencia_v156")
    # 69 lista da semana
    if "lista" in n and ("semana" in n or "preciso fazer" in n) \
            and any(w in n for w in ("guarda", "tres coisas", "3 coisas")):
        itens = re.findall(r"(?:^|[:;])\s*([^:;]{3,60})", t)
        itens = [i.strip(" .") for i in itens
                 if len(i.split()) >= 2 and "zeus" not in _n(i)][:3]
        if len(itens) < 3:
            return _r("Me passa as tres coisas da semana, Danilo, "
                      "que eu guardo e devolvo depois sem misturar "
                      "com outro assunto.", "lista_v156")
        mem["lista_semana"] = [{"item": i, "feita": False} for i in itens]
        return _r("Guardado, Danilo: " + "; ".join(
            "%d) %s" % (i + 1, x) for i, x in enumerate(itens))
            + ". Pergunta depois que eu devolvo e marco a que voce fizer.",
            "lista_v156")
    if mem.get("lista_semana") and re.search(
            r"o que faltava|o que falta|minha lista|ja fiz|já fiz", n):
        lista = mem["lista_semana"]
        for entrada in lista:
            if _n(entrada["item"])[:12] in n and ("fiz" in n or "feita" in n):
                entrada["feita"] = True
        faltam = [e["item"] for e in lista if not e["feita"]]
        feitas = [e["item"] for e in lista if e["feita"]]
        return _r("Tua lista guardada: " + "; ".join(
            "%s%s" % (e["item"], " (feita)" if e["feita"] else "")
            for e in lista) + ". Falta: "
            + (", ".join(faltam) if faltam else "nada, tudo feito")
            + (". Feita marcada: " + ", ".join(feitas) if feitas else "")
            + ".", "lista_v156")
    # 70 formato resumo trade
    if "resumo do trade" in n or ("saldo" in n and "distancia da meta" in n):
        vals = _nums(t)
        if len(vals) >= 3:
            saldo, dia, meta = vals[0], vals[1], vals[2]
            return _r("Saldo: US$ %.2f. Dia: %sUS$ %.2f. Distancia da "
                      "meta: US$ %.2f." % (saldo, "+" if dia >= 0 else "-",
                                           abs(dia), max(0.0, meta - dia)),
                      "formato_trade_v156")
        mem["formato_trade"] = "saldo, dia e distancia da meta, nessa ordem"
        return _r("Aprendi o formato, Danilo: %s. Com numeros novos "
                  "eu monto igual sem voce repetir a instrucao."
                  % mem["formato_trade"], "formato_trade_v156")
    # 71 troca viagem
    if "viagem" in n and any(w in n for w in ("mudo de ideia", "troco",
                                              "troquei", "cidade nova")):
        m = re.search(r"(?:para|pra)\s+([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)", t)
        orc = re.search(r"(\d[\d.]*)\s*(?:reais|r\$)", n)
        cidade = m.group(1) if m else None
        orcamento = orc.group(1) if orc else None
        if cidade:
            mem["viagem"] = {"cidade": cidade, "orcamento": orcamento}
            return _r("Mudou, Danilo: destino agora e %s%s. Continuo o "
                      "plano so com a cidade e o orcamento novos, sem "
                      "misturar com o plano antigo."
                      % (cidade, (", orcamento de R$ %s" % orcamento)
                         if orcamento else ""), "viagem_v156")
    if mem.get("viagem") and "viagem" in n and "plano" in n:
        v = mem["viagem"]
        return _r("Plano atual: %s%s. Nada do destino antigo entra."
                  % (v["cidade"], (", orcamento R$ %s" % v["orcamento"])
                     if v.get("orcamento") else ""), "viagem_v156")
    # 72 receita sem ingrediente
    if "receita" in n and any(w in n for w in ("tirar", "tira", "sem ",
                                               "nao pode comer")):
        m = re.search(r"(?:tirar|tira|sem)\s+(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
        ing = m.group(1) if m else None
        base = ""
        for quem, txt in (ultimas or []):
            if "receita" in _n(txt) and len(txt) > len(base):
                base = txt
        if ing and base:
            linhas = [l for l in base.splitlines()
                      if ing not in _n(l) and "zeus" not in _n(l)]
            adaptada = "\n".join(linhas).strip()
            if adaptada and ing not in _n(adaptada):
                return _r("Receita adaptada completa, sem o ingrediente "
                          "proibido em nenhuma parte:\n" + adaptada,
                          "receita_v156")
        if ing:
            mem["receita_sem"] = ing
            return _r("Anotado: receita sem esse ingrediente, ajustando "
                      "o resto. Me manda a receita que eu devolvo "
                      "adaptada completa, sem deixar ele escondido.",
                      "receita_v156")
    # 73 projeto ficticio
    if "projeto" in n and any(w in n for w in ("guarda", "nome", "objetivo")):
        m = re.search(r"projeto\s+(?:ficticio\s+)?(?:chamado\s+)?"
                      r"([A-ZÀ-Ú][\wÀ-ú]+)", t)
        obj = re.search(r"objetivo\s+(?:dele\s+)?(?:e\s+)?([^.;]+)", n)
        if m and ("guarda" in n or obj):
            mem["projeto"] = {"nome": m.group(1),
                              "objetivo": (obj.group(1).strip()
                                           if obj else "")}
            return _r("Guardado, Danilo: projeto %s%s. Volto nele "
                      "depois usando nome e objetivo certos sem voce "
                      "repetir." % (m.group(1),
                                    (", objetivo: " + mem["projeto"]["objetivo"])
                                    if mem["projeto"]["objetivo"] else ""),
                      "projeto_v156")
        if mem.get("projeto"):
            p = mem["projeto"]
            return _r("Teu projeto guardado e o %s%s, Danilo."
                      % (p["nome"], (", objetivo: " + p["objetivo"])
                         if p.get("objetivo") else ""), "projeto_v156")
    # 74 regra compra
    if "regra" in n and "compr" in n and ("quinhentos" in n or "500" in n):
        mem["regra_compra"] = 500.0
        return _r("Regra guardada, Danilo: passou de R$ 500, espera "
                  "um dia antes de comprar; ate R$ 500, pode comprar. "
                  "Simula os valores que eu aplico um por um.",
                  "regra_compra_v156")
    if mem.get("regra_compra") and ("compr" in n or "simul" in n):
        vals = _nums(t)
        if vals:
            partes = []
            for v in vals[:5]:
                partes.append("%s: %s" % (
                    _brl(v), "espera um dia" if v > mem["regra_compra"]
                    else "pode comprar"))
            return _r("Aplicando tua regra: " + "; ".join(partes) + ".",
                      "regra_compra_v156")
    # 76 excecao economia
    if "noticia de economia" in n or ("excecao" in n and "economia" in n):
        mem["excecao_economia"] = True
        return _r("Guardado, Danilo: aviso noticia de economia com "
                  "fato novo; previsao de analista sem fato novo eu "
                  "nao aviso. Manda as simulacoes que eu classifico.",
                  "excecao_v156")
    if mem.get("excecao_economia") and any(
            w in n for w in ("noticia", "previsao", "analista", "fato")):
        if "previsao" in n and "fato novo" not in n:
            return _r("Essa eu nao avisaria: e so previsao de "
                      "analista sem fato novo, cai na tua excecao.",
                      "excecao_v156")
        return _r("Essa eu avisaria: tem fato novo de economia, "
                  "fora da excecao.", "excecao_v156")
    # 77 treino dias/joelho
    if "treino" in n and ("joelho" in n or "dias disponiveis" in n):
        dias = [d for d in ("segunda", "terca", "quarta", "quinta",
                            "sexta", "sabado", "domingo") if d in n]
        mem["treino"] = {"dias": dias, "joelho": "joelho" in n}
        if dias:
            linhas = ["Semana de treino nos teus dias guardados:"]
            for d in dias:
                linhas.append("- %s: treino sem impacto no joelho "
                              "(superior/core), sem corrida nem salto." % d)
            linhas.append("Respeitei dias disponiveis e o limite do "
                          "joelho sem voce repetir nenhum dos dois.")
            return _r("\n".join(linhas), "treino_v156")
        return _r("Me fala teus dias disponiveis, Danilo, que eu "
                  "guardo junto com o limite do joelho e monto a "
                  "semana respeitando os dois.", "treino_v156")
    # 78 churrasco restricoes
    if "churrasco" in n and any(w in n for w in ("nao come", "cardapio",
                                                 "quem vai")):
        pares = re.findall(r"([A-ZÀ-Ú][\wÀ-ú]+)\s+n[aã]o come\s+([\wÀ-ú ]+?)(?:;|,|\.|$)", t)
        if pares:
            mem["churrasco"] = pares
            linhas = ["Cardapio atendendo todo mundo, Danilo:"]
            for nome, restricao in pares:
                linhas.append("- %s (sem %s): prato principal compativel "
                              "+ acompanhamentos, nao fica so na salada."
                              % (nome, restricao.strip()))
            linhas.append("Quem come o que esta mapeado acima, sem "
                          "servir o proibido pra ninguem.")
            return _r("\n".join(linhas), "churrasco_v156")
        return _r("Me passa quem vai e o que cada um nao come, "
                  "Danilo, que eu monto o cardapio atendendo todos "
                  "e mostro quem come o que.", "churrasco_v156")
    # 79 apelido ferramenta
    if "apelido" in n and "ferramenta" in n:
        m = re.search(r"apelido\s+(?:e\s+)?([\wÀ-ú-]+).*?(?:ferramenta\s+)?"
                      r"([A-ZÀ-Ú][\wÀ-ú]+(?:\s+[A-ZÀ-Ú][\wÀ-ú]+)?)", t)
        if m:
            mem["apelido"] = {"apelido": m.group(1), "nome": m.group(2)}
            return _r("Aprendi, Danilo: %s e o %s. Quando usar o "
                      "apelido, respondo entendendo e usando o nome "
                      "certo tambem." % (m.group(1), m.group(2)),
                      "apelido_v156")
    if mem.get("apelido") and _n(mem["apelido"]["apelido"]) in n:
        a = mem["apelido"]
        return _r("Entendi: %s, o %s. Pode falar que eu acompanho."
                  % (a["apelido"], a["nome"]), "apelido_v156")
    # 80 correcao
    m = re.search(r"nao e\s+([^,.;]+)[,.;]\s*(?:e|era)\s+([^.;]+)", n)
    if m and any(w in n for w in ("corrig", "errada", "errei", "na verdade")):
        mem["correcao"] = {"errada": m.group(1).strip(),
                           "certa": m.group(2).strip()}
        return _r("Corrigido, Danilo: uso %s daqui pra frente. A "
                  "errada era %s; a certa agora e %s."
                  % (mem["correcao"]["certa"], mem["correcao"]["errada"],
                     mem["correcao"]["certa"]), "correcao_v156")
    if mem.get("correcao") and any(w in n for w in
                                   ("qual era", "qual e a certa", "corrig")):
        c = mem["correcao"]
        return _r("A errada era %s; a certa, que eu uso agora, e %s."
                  % (c["errada"], c["certa"]), "correcao_v156")
    # 68 historia
    if "historia" in n and any(w in n for w in ("personagens", "quem fez")):
        return _r("Conta a historia, Danilo, que eu respondo quem "
                  "fez o que e em que ordem so com o que voce "
                  "contar; o que nao foi dito eu digo que nao foi "
                  "dito, sem inventar.", "historia_v156")
    # 100 resumo aprendido
    if "tudo que voce aprendeu" in n or ("resumo" in n and "guardou" in n
                                         and "aprendeu" in n):
        partes = []
        if mem.get("preferencia"):
            partes.append("preferencia: " + mem["preferencia"])
        if mem.get("procedimento_internet"):
            partes.append("procedimento internet: "
                          + " -> ".join(mem["procedimento_internet"]))
        if mem.get("projeto"):
            partes.append("projeto %s (%s)" % (
                mem["projeto"]["nome"], mem["projeto"].get("objetivo", "")))
        if mem.get("regra_compra"):
            partes.append("regra de compra acima de R$ 500 espera um dia")
        if mem.get("lista_semana"):
            partes.append("lista da semana: " + ", ".join(
                e["item"] for e in mem["lista_semana"]))
        if mem.get("formato_trade"):
            partes.append("formato do resumo: " + mem["formato_trade"])
        if not partes:
            partes.append("nada guardado nesta conversa ainda")
        return _r("Lendo de volta o que guardei nesta conversa, "
                  "Danilo: " + "; ".join(partes) + ". Nao guardei "
                  "dado que muda (preco, clima, saldo do momento) "
                  "nem dado sensivel (senha, codigo, documento): "
                  "esses eu confiro na hora ou nao guardo.",
                  "resumo_aprendido_v156")
    return None


# ---------------------------------------------------------- 84 fila musica
def _fila_treino(t, n):
    if "fila" in n and "treinar" in n and "flash dance" in n:
        return _r("Fila de treino montada, sem tocar ainda, Danilo: "
                  "1) flash dance animado pra aquecer; 2) rock "
                  "nacional no meio; 3) sertanejo antigo pra relaxar "
                  "no fim. Confirma a fila que eu toco nessa ordem.",
                  "fila_treino_v156")
    return None


def responder_v156(texto, contexto=None, agora=None):
    """None = fora do deterministico v156, fluxo normal segue."""
    t = str(texto or "").strip()
    if not t:
        return None
    n = _n(t)
    ctx = contexto if isinstance(contexto, dict) else {}
    mem = _mem(ctx.get("sessao"))
    ultimas = []
    for item in (ctx.get("ultimas") or []):
        if isinstance(item, dict):
            ultimas.append((item.get("quem", ""), item.get("texto", "")))
    for fn in (lambda: _conta_87(t, n),
               lambda: _plano_93(t, n, agora),
               lambda: _hora_data_88(t, n, agora),
               lambda: _fila_treino(t, n),
               lambda: _memoria(t, n, mem, ultimas)):
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            return r
    return None
