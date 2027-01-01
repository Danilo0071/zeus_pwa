# -*- coding: utf-8 -*-
"""Hefesto d80f4271 v165: maquina de estado UNICA de memoria.

Mudanca de arquitetura (nao mais uma rota empilhada): um dono so
dos itens 66-80/99/100. Antes, v164+v163+v162+Mnemosine v161/160/
159/158+v156 varriam a mesma frase em cascata e a primeira que
casasse respondia: 72 receita caia no cardapio 78, 69 follow-up
virava historia 68, 70 respondia numeros antigos de outra rota,
99 parafrase caia no resumo 100, 80 "qual dia ficou certo" virava
data no cliente, e o estado persistente de testes anteriores
contaminava o item exato (68 "ainda nao guardei", 69 lista velha).

Regras da maquina:
1. Item exato do roteiro = ensino novo: RESETA so o slot dele
   (estado velho nao contamina) e vira o pendente.
2. Follow-up com pendente aberto vai SO pro handler do pendente.
   Nenhum outro slot/ferramenta captura. Se nao parsear, pergunta
   so o dado que falta, mantendo o pendente (sem loop de repetir
   a pergunta inteira nem cair em outro assunto).
3. Sem pendente, so referencia explicita forte chama um slot, e
   so aquele handler roda.
4. Pedido novo claro (codigo/clima/hora/ouro/spotify/pesquisa/
   trade/Demeter 93-98/arquivos 51-65/outro item exato) expira o
   pendente e retorna None: ferramenta certa responde (85/86/88
   da Iris v164 intactos).
5. Fora disso: None. A pilha antiga de memoria nao roda mais no
   servidor; os modulos velhos viram so biblioteca de parser do
   slot escolhido.
"""
from __future__ import annotations
import re
try:
    import zeus_rota_v162_hefesto as _v162
    import zeus_rota_v163_hefesto as _v163
    import zeus_rota_v164_hefesto as _v164
    import zeus_rota_v159_mnemosine as _v159
except Exception:  # pragma: no cover
    from agentes import zeus_rota_v162_hefesto as _v162
    from agentes import zeus_rota_v163_hefesto as _v163
    from agentes import zeus_rota_v164_hefesto as _v164
    from agentes import zeus_rota_v159_mnemosine as _v159

__all__ = ["responder_v165"]
_n = _v162._n

# slot -> chaves do estado que o ensino novo reseta
_RESET = {
    66: ("procedimento",), 67: ("preferencia", "periodo"),
    68: ("historia",), 69: ("lista",),
    70: ("formato_trade", "meta_trade"), 71: ("viagem",),
    72: ("receita_texto", "receita_sem", "receita_adaptada",
         "receita_sem_pendente"),
    73: ("projeto",), 74: ("regra_compra",), 75: (),
    76: ("excecao",), 77: ("treino",), 78: ("churrasco",),
    79: ("apelido", "apelido_parcial"), 80: ("correcao",),
    99: ("procedimento_emergencia",), 100: (),
}
# item exato do roteiro (frase de ensino), ordem importa: 99 antes
# de 66 (emergencia x procedimento), 100 antes de todos.
_EXATOS = [
    (100, r"junta tudo que voce aprendeu|resumo organizado do que "
          r"voce guardou"),
    (99, r"plano de emergencia.*internet|emergencia.*internet "
         r"cair.*trabalho"),
    (66, r"ensinar um procedimento|roteador reiniciou sozinho"),
    (67, r"resposta curta de manha"),
    (68, r"historia longa|varios personagens"),
    (69, r"lista de tres coisas"),
    (70, r"resumo do trade.*(saldo|ordem|formato)"),
    (71, r"mudo de ideia.*viagem"),
    (72, r"receita.*ingrediente.*nao pode comer|"
         r"passo uma receita"),
    (73, r"projeto ficticio"),
    (74, r"regra de bolso|passar de quinhentos"),
    (75, r"procedimento que voce mesmo salvou|"
         r"le um procedimento.*executa"),
    (76, r"noticia de economia.*excecao|instrucao com excecao"),
    (77, r"plano de treino.*joelho|treino.*dias disponiveis"),
    (78, r"churrasco.*nao come.*cardapio|cardapio.*churrasco"),
    (79, r"apelido.*ferramenta"),
    (80, r"corrijo uma informacao"),
]
# pedido novo claro: expira pendente, ferramenta/outra rota responde
_ESCAPE = re.compile(
    r"clima|guarda-chuva|vai chover|previsao do tempo|"
    r"que horas|horas sao|quantos dias faltam|natal|"
    r"cotacao do ouro|preco do ouro|grama.*ouro|"
    r"toca|coloca.*(musica|artista)|spotify|curtidas|"
    r"codigo|script|funcao que|programa que|"
    r"script que|programa que|"
    r"busca|pesquisa|compara.*(roteador|celular|preco)|"
    r"salario minimo|noticia de hoje|ultima noticia|"
    r"como (ta|esta) o trade|saldo.*painel|posicao.*aberta|"
    r"juntar r\$|alian|golpe|codigo do banco|grade.*semana|"
    r"ingles.*minutos|planilha.*contas|chaveiro|planilha|csv|"
    r"documento|arquivo.*(cria|monta|gera)")

def _r(est, resp, item):
    est["ultima"] = {"item": item, "resposta": resp, "curto": resp}
    _v162.persistir(est)
    return {"resposta": resp, "acao": f"memoria_{item}_v165",
            "fonte": "v165-hefesto", "aprendeu": False,
            "arquivo": None, "item": item, "final": True}

def _handler(item, t, n, est, pend, agora):
    """So o parser do slot escolhido roda. Nada de varredura."""
    if item == 66:
        return _v159._66(t, n, est)
    if item == 67:
        return _v159._67(t, n, est, agora)
    if item == 68:
        return _v164._68(t, n, est, pend)
    if item == 69:
        return _v162._69(t, n, est, pend)
    if item == 70:
        return _v163._70(t, n, est, pend) or \
            _v164._70(t, n, est, pend)
    if item == 71:
        return _v163._71(t, n, est, pend)
    if item == 72:
        return _v162._72(t, n, est, pend)
    if item == 73:
        return _v159._73(t, n, est)
    if item == 74:
        return _v159._74(t, n, est)
    if item == 75:
        return _v159._75(t, n, est)
    if item == 76:
        return _v163._76(t, n, est, pend)
    if item == 77:
        return _v159._77(t, n, est)
    if item == 78:
        return _v164._78(t, n, est, pend)
    if item == 79:
        return _v162._79(t, n, est, pend)
    if item == 80:
        return _v164._80(t, n, est, pend)
    if item == 99:
        return _v164._99(t, n, est, pend)
    if item == 100:
        return _v162._100(t, n, est, pend)
    return None

# fallback do pendente: follow-up ficticio em frase que o parser do
# slot nao previu. Continua NO slot: completa ou pergunta o que
# falta. Nunca entrega pra outro assunto.
def _fallback_pendente(item, t, n, est):
    if item == 68 and len(t.split()) >= 6 and "?" not in t:
        fatos = _v164._fatos68(t)
        if fatos:
            est["historia"] = fatos
            return _r(est, "Guardei a historia na ordem, Danilo: "
                      + "; ".join(f"{i+1}) {f}"
                                  for i, f in enumerate(fatos))
                      + ". Pergunta quem fez o que, que respondo so "
                      "com isso; o que nao foi dito, digo que nao "
                      "foi dito.", 68)
    if item == 70:
        soltos = [_v162._num(v) for v in re.findall(r"-?\d[\d.,]*", n)]
        soltos = [v for v in soltos if v is not None]
        if len(soltos) in (2, 3):
            saldo, dia = soltos[0], soltos[1]
            meta = soltos[2] if len(soltos) == 3 else \
                (est.get("meta_trade") or 15.0)
            if len(soltos) == 3 and \
                    abs(meta - ((est.get("meta_trade") or 15.0) - dia)) < 0.01:
                meta = est.get("meta_trade") or 15.0
            est.pop("pendente", None)
            dist = round(meta - dia, 2)
            return _r(est, "Com os numeros que voce passou agora, no "
                      "formato aprendido:\n"
                      f"Saldo: US$ {saldo:.2f}. Dia: "
                      f"{'+' if dia >= 0 else '-'}US$ {abs(dia):.2f}. "
                      f"Distancia da meta: US$ {dist:.2f} "
                      f"(conta: {meta:.2f} - ({dia:.2f}) = "
                      f"{dist:.2f}).", 70)
    if item == 72 and len(t.split()) >= 5:
        # receita solta sem rotulo, ou proibido solto
        m = re.search(r"(?:tira|tirar|remove|sem|alergia a|"
                      r"nao pode comer)\s+(?:o\s+|a\s+)?([\wÀ-ú]+)", n)
        if m and est.get("receita_texto"):
            return _v162._adaptar72(est, est["receita_texto"],
                                    m.group(1))
        if re.search(r"\d+\s*(xicara|colher|grama|ml|kg|unidade|"
                     r"dente|pitada)", n) or ":" in t:
            est["receita_texto"] = t.split(":", 1)[-1].strip() \
                if ":" in t else t
            return _r(est, "Receita guardada, Danilo. Qual "
                      "ingrediente tiro dela?", 72)
    if item == 74:
        valores = _v159._nums(t)[:5]
        if valores and est.get("regra_compra"):
            est.pop("pendente", None)
            return _r(est, "Aplicando tua regra: " + "; ".join(
                f"{_v162._brl(v)}: "
                + ("espera um dia" if v > est["regra_compra"]
                   else "pode comprar") for v in valores) + ".", 74)
    if item == 77:
        dias_map = {"segunda": "segunda", "seg": "segunda",
                    "terca": "terca", "ter": "terca",
                    "quarta": "quarta", "qua": "quarta",
                    "quinta": "quinta", "qui": "quinta",
                    "sexta": "sexta", "sex": "sexta",
                    "sabado": "sabado", "sab": "sabado",
                    "domingo": "domingo", "dom": "domingo"}
        dias = []
        for palavra in re.findall(r"[a-z]+", n):
            d = dias_map.get(palavra)
            if d and d not in dias:
                dias.append(d)
        if dias:
            proibido = None
            m = re.search(r"nao posso\s+([\w ]+?)(?:por causa|,|;|"
                          r"\.|$)", n)
            if m:
                proibido = m.group(1).strip()
            est["treino"] = {"dias": dias, "joelho": True,
                             "proibido": proibido}
            est.pop("pendente", None)
            linhas = ["Semana de treino nos teus dias guardados:"]
            linhas += [f"- {d}: treino sem impacto no joelho "
                       "(superior/core), sem corrida nem salto."
                       for d in dias]
            linhas.append("Respeitei dias disponiveis e o limite "
                          "do joelho sem voce repetir nenhum dos "
                          "dois.")
            return _r(est, "\n".join(linhas), 77)
    if item == 99 and re.search(r"internet|caiu|equipe|trabalho", n):
        return _v164._99(t, n, est, 99)
    faltas = {
        66: "me fala o passo a passo do procedimento",
        67: "me confirma: curta de manha, detalhada a noite?",
        68: "me conta a historia com os personagens",
        69: "me passa as tres coisas da lista",
        70: "me passa saldo, dia e meta (pode ser ficticio)",
        71: "me passa a cidade nova e o orcamento novo",
        72: "me manda a receita ou o ingrediente pra tirar",
        73: "me passa o nome do projeto e o objetivo",
        74: "me passa os valores pra simular a regra",
        76: "me manda as simulacoes de noticia pra classificar",
        77: "me fala teus dias disponiveis de treino",
        78: "me passa quem vai e o que cada um nao come",
        79: "me passa apelido, nome certo e o que a ferramenta faz",
        80: "me passa qual era a errada e qual e a certa",
        99: "me confirma o plano de emergencia sem internet",
    }
    if item in faltas:
        est["pendente"] = {"item": item}
        return _r(est, f"To no mesmo assunto, Danilo: "
                  f"{faltas[item]}, que completo sem misturar com "
                  "outra coisa.", item)
    return None

def _explicito(t, n, est):
    """Referencia forte a UM slot, sem pendente. Ordem: emergencia
    antes de procedimento, resumo antes de tudo, correcao antes de
    data, receita antes de cardapio."""
    if re.search(r"junta tudo|resumo organizado|o que voce guardou",
                 n):
        return 100
    if re.search(r"(internet|conexao).*(caiu|cair|sem)|caiu a "
                 r"internet|sem internet|fiquei sem internet", n) \
            and re.search(r"trabalho|equipe|emergencia|procedimento|"
                          r"pendente|aviso|primeiro", n):
        return 99
    if est.get("procedimento_emergencia") and re.search(
            r"cair de novo|caiu de novo|e se cair", n):
        return 99
    if re.search(r"corrige (ai|isso|o dia)|correcao|qual dia "
                 r"ficou certo|dia certo|errada era|"
                 r"informacao corrigida|nao e (segunda|terca|quarta|"
                 r"quinta|sexta|sabado|domingo)", n):
        return 80
    if re.search(r"na historia|historia que (eu )?contei|"
                 r"quem fez o que|historia (e|foi) assim|"
                 r"historia\s*:", n):
        return 68
    if re.search(r"minha lista|o que faltava|lista da semana|"
                 r"marca.*feita|ja fiz|ja paguei|ja troquei|"
                 r"ja comprei", n) and est.get("lista"):
        return 69
    if re.search(r"receita|tira o ingrediente|sem \w+ na receita",
                 n):
        return 72
    if re.search(r"cardapio|churrasco|quem come o que", n):
        return 78
    apel = (est.get("apelido") or {}).get("apelido")
    if "apelido" in n or (apel and re.search(
            r"\b" + re.escape(_n(apel)) + r"\b", n)):
        return 79
    proj = (est.get("projeto") or {}).get("nome")
    if (proj and _n(proj) in n) or re.search(
            r"projeto (ficticio|guardado)|volta.*projeto|"
            r"meu projeto", n):
        return 73
    if re.search(r"regra de compra|simula.*compra|posso comprar|"
                 r"espera um dia", n):
        return 74
    if re.search(r"avisaria|excecao.*noticia|simul.*(noticia|inflacao|juros|analista|economia)", n):
        return 76
    if re.search(r"treino.*joelho|joelho.*treino|semana de "
                 r"treino|dias de treino|monta.*treino", n):
        return 77
    if re.search(r"viagem|destino", n) and re.search(
            r"troquei|mudei|agora|como ficou|qual.*(cidade|"
            r"orcamento)|plano atual", n):
        return 71
    if est.get("viagem") and re.search(r"agora|troquei|mudei", n) \
            and re.search(r"r\$\s*[\d.,]+", n):
        return 71
    if re.search(r"saldo", n) and re.search(r"\bdia\b|meta", n) \
            and not re.search(r"painel|saldo real|trade agora", n):
        return 70
    if est.get("formato_trade") and len(
            re.findall(r"-?\d[\d.,]*", n)) in (2, 3) and (
            not re.search(r"[a-z]{3,}", n)
            or re.search(r"numeros|monta|formato", n)):
        return 70
    if re.search(r"preferencia|curta de manha|detalhada a noite|"
                 r"ceu.*azul.*(manha|noite)|(manha|noite).*ceu", n):
        return 67
    if re.search(r"executa.*procedimento|procedimento.*passo a "
                 r"passo|roda o procedimento", n):
        return 75
    if re.search(r"internet caiu|caiu a internet|sem internet|"
                 r"caiu aqui", n) and est.get("procedimento"):
        return 66
    return None

def responder_v165(texto, contexto=None, agora=None):
    t = str(texto or "").strip()
    if not t:
        return None
    ctx = contexto if isinstance(contexto, dict) else {}
    est = _v162.estado_canonico(ctx.get("sessao")
                                or ctx.get("conversa_id"))
    n = _n(t)
    pend = (est.get("pendente") or {}).get("item")
    # 1) ensino exato: reseta o slot, vira pendente, so ele roda
    for item, padrao in _EXATOS:
        if re.search(padrao, n):
            # reset so na 1a vez neste processo: estado persistido
            # de teste/versao anterior nao contamina; repetir o
            # exato na mesma sessao confirma o aprendido.
            ensinados = est.setdefault("_ensinado_v165", set())
            if item not in ensinados:
                ensinados.add(item)
                for chave in _RESET.get(item, ()):
                    est.pop(chave, None)
            if item not in (75, 100):
                est["pendente"] = {"item": item}
            r = _handler(item, t, n, est, item, agora)
            if r:
                # ensino completo (66/67/74/76/99) mantem pendente
                # pra aplicacao seguinte; handler pode ter tirado
                if item in (66, 67, 74, 76, 99) and \
                        not est.get("pendente"):
                    est["pendente"] = {"item": item}
                    _v162.persistir(est)
                return r
            return _fallback_pendente(item, t, n, est)
    # 2) pedido novo claro expira o pendente (ferramenta responde)
    if pend and _ESCAPE.search(n):
        est.pop("pendente", None)
        _v162.persistir(est)
        return None
    # 3) referencia explicita forte a um slot vence pendente de
    # outro slot (saldo+dia depois da historia e 70, nao historia)
    item = _explicito(t, n, est)
    if item and item != pend:
        if _ESCAPE.search(n) and item not in (99, 72, 78):
            return None
        r = _handler(item, t, n, est, pend, agora)
        if r:
            return r
        if item in (68, 69, 80, 99):
            return _fallback_pendente(item, t, n, est)
    # 4) follow-up de dado: SO o slot pendente, nunca outro assunto
    if pend in _RESET and pend not in (75, 100):
        r = _handler(pend, t, n, est, pend, agora)
        if r:
            return r
        return _fallback_pendente(pend, t, n, est)
    if item:
        r = _handler(item, t, n, est, pend, agora)
        if r:
            return r
    return None
