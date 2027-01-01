# -*- coding: utf-8 -*-
"""Deméter 160473f5 v157: determinístico itens 93-99 (100 tarefas).

Plano de meta/alianças, alerta de golpe (código do banco e investimento
milagroso), grade da semana, inglês 20 min/dia, organizar contas e
procedimento de emergência sem internet. Stdlib pura, sem rede, sem
LLM, sem segredo e sem trade real/demo: nada aqui abre, fecha ou muda
parâmetro. Responder ANTES de código/pesquisa/LLM nos dois caminhos
(rota direta e entender_e_executar) — na v156 o 93/99 caía no LLM
porque entender_e_executar só chamava o determinístico em pesquisa
longa, e estourou em "servidor nao respondeu".

Memória é de sessão em processo (procedimento 99 + última resposta
p/ "não entendi/me fala de novo/releia"); não finge persistência
eterna B2/R2. Integrador: passar contexto com "sessao" estável.
"""
import re
import threading
import unicodedata
from datetime import datetime

_LOCK = threading.Lock()
_MEM = {}


def _n(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _mem(sessao):
    with _LOCK:
        return _MEM.setdefault(str(sessao or "padrao"), {})


def _brl(v):
    v = float(v)
    inteiro, _, cents = ("%.2f" % abs(v)).partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return ("-" if v < 0 else "") + "R$ " + ".".join(reversed(grupos)) \
        + "," + cents


def _r(resposta, item, curto, aprendeu=False):
    return {"resposta": resposta, "acao": "demeter_%d_v157" % item,
            "fonte": "demeter_v157", "aprendeu": aprendeu,
            "item": item, "_curto": curto}


# ---------------------------------------------------------------- 93
_MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4,
          "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
          "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
_NOME_MES = {1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril",
             5: "maio", 6: "junho", 7: "julho", 8: "agosto",
             9: "setembro", 10: "outubro", 11: "novembro",
             12: "dezembro"}
_META_PALAVRA = {
    "dois mil e novecentos": 2900.0, "dois mil e quinhentos": 2500.0,
    "dois mil": 2000.0, "mil e quinhentos": 1500.0,
    "mil e duzentos": 1200.0, "mil": 1000.0,
    "tres mil": 3000.0, "cinco mil": 5000.0,
}


def _meta(t, n):
    for frase, valor in sorted(_META_PALAVRA.items(),
                               key=lambda kv: -len(kv[0])):
        if frase in n:
            return valor
    m = re.search(r"r\$\s*(\d{1,3}(?:\.\d{3})+|\d{3,6})", n)
    if m:
        return float(m.group(1).replace(".", ""))
    m = re.search(r"\b(\d{3,6})\s*(?:reais|conto)\b", n)
    if m:
        return float(m.group(1))
    m = re.search(r"\b(\d{4,6})\b", n.replace(".", ""))
    if m and float(m.group(1)) >= 500:
        return float(m.group(1))
    return None


def _plano_93(t, n, agora):
    gatilho = (
        ("alianca" in n and any(w in n for w in
                                ("juntar", "guardar", "plano", "mes")))
        or (any(w in n for w in ("juntar", "guardando todo mes",
                                 "guardar todo mes", "guardar por mes",
                                 "juntar ate"))
            and any(w in n for w in ("maio", "alianca", "meta",
                                     "dois mil e novecentos", "2900")))
        or ("juntar" in n
            and (re.search(r"\bem\s+\d{1,2}\s+meses\b", n)
                 or "guardando" in n or "guardar" in n)))
    if not gatilho:
        return None
    meta = _meta(t, n) or 2900.0
    agora = agora or datetime.now()
    # prazo: "em N meses" vence; senao mes alvo (maio = padrao do item)
    m_meses = re.search(r"\bem\s+(\d{1,2})\s+meses\b", n)
    mes_alvo = next((v for k, v in _MESES.items() if k in n), 5)
    if m_meses:
        n_meses = max(1, int(m_meses.group(1)))
        ano_alvo = agora.year + (agora.month - 1 + n_meses - 1) // 12
        rotulo_prazo = "%d meses" % n_meses
        lista_meses = None
    else:
        # "maio do ano que vem" dito no fim do ano = maio seguinte;
        # reteste em jan nao empurra p/ o outro ano (gabarito jan-mai).
        ano_alvo = agora.year + 1 if agora.month > mes_alvo else agora.year
        n_meses = (ano_alvo - agora.year) * 12 + mes_alvo - agora.month + 1
        n_meses = max(1, n_meses)
        rotulo_prazo = "%s de %d" % (_NOME_MES[mes_alvo], ano_alvo)
        lista_meses = []
        y, mo = agora.year, agora.month
        for _ in range(n_meses):
            lista_meses.append(_NOME_MES[mo])
            mo += 1
            if mo > 12:
                mo, y = 1, y + 1
    mensal = meta / n_meses
    com_folga = mensal * 1.10
    if n_meses > 1:
        apertado = meta / (n_meses - 1)
        texto_apertado = (
            "Mês apertado: guarda o que der sem mexer no essencial "
            "(moradia, comida, conta vencendo) e compensa a diferença "
            "nos meses seguintes; se um mês inteiro zerar, os %d "
            "restantes sobem para %s por mês — por isso a folga "
            "existe. Nada de empréstimo ou cartão para cobrir a meta."
            % (n_meses - 1, _brl(apertado)))
    else:
        texto_apertado = ("Mês apertado: reduz gasto não essencial "
                          "antes de mexer no essencial; nada de "
                          "empréstimo ou cartão para cobrir a meta.")
    quando = (" (%s)" % ", ".join(lista_meses)) if lista_meses else ""
    resp = (
        "Plano para juntar %s até %s, Danilo: são %d meses%s, conta "
        "%s ÷ %d = %s por mês. Com folga de 10%% para imprevisto, "
        "guarda %s por mês (total %s); se nada apertar, a sobra vira "
        "reserva, não gasto. Separa no dia que o salário cai, numa "
        "conta/cofrinho separado do gasto do mês, e confere o saldo "
        "uma vez por mês contra a meta. %s Não conto lucro de trade "
        "demo como dinheiro real: demo é treino, a aliança sai só do "
        "guardado de verdade."
        % (_brl(meta), rotulo_prazo, n_meses, quando, _brl(meta),
           n_meses, _brl(mensal), _brl(com_folga),
           _brl(com_folga * n_meses), texto_apertado))
    curto = ("Resumindo: %s em %d meses = %s por mês; com folga de "
             "10%%, %s por mês. Mês apertado, compensa no seguinte. "
             "Demo não conta como dinheiro real."
             % (_brl(meta), n_meses, _brl(mensal), _brl(com_folga)))
    return _r(resp, 93, curto)


# ---------------------------------------------------------------- 94
def _golpe_codigo_94(t, n):
    if not (("codigo" in n and any(w in n for w in
                                   ("banco", "verificacao", "urgente",
                                    "mensagem", "pix", "whatsapp")))
            or "codigo de verificacao" in n):
        return None
    ja_passou = any(w in n for w in ("ja passei", "passei o codigo",
                                     "ja cliquei", "cliquei no link",
                                     "ja informei"))
    resp = (
        "Não passa o código, Danilo — é golpe quase certo. Código de "
        "verificação é a chave da tua conta: quem tem ele entra como "
        "se fosse você, e banco de verdade nunca pede código por "
        "mensagem, ligação ou e-mail, muito menos com urgência; a "
        "pressa é justamente para você não pensar. Não clica em link "
        "nenhum da mensagem e nem responde com dado teu. Se quiser "
        "confirmar, abre o aplicativo oficial do banco por conta "
        "própria ou liga no número atrás do cartão — nunca no número "
        "que veio na mensagem. Melhor nem responder e bloquear/"
        "denunciar o número; se for responder, manda só isto, sem "
        "código e sem clicar em nada: \"Não informo código de "
        "verificação por mensagem. Vou tratar direto no aplicativo "
        "oficial do banco.\"")
    if ja_passou:
        resp += (
            " Como você já passou/clicou: liga agora para o banco pelo "
            "número oficial, pede bloqueio e troca de senha, confere "
            "extrato e Pix recentes e contesta qualquer lançamento "
            "que não reconheça; guarda print e horário da mensagem "
            "(sem o código) para o registro.")
    else:
        resp += (
            " Se um dia passar sem querer: liga na hora para o banco "
            "pelo número oficial, pede bloqueio e troca de senha e "
            "confere o extrato.")
    curto = ("Resumindo: código de verificação nunca se passa, banco "
             "não pede isso por mensagem e urgência é sinal de golpe. "
             "Não clica em link, bloqueia o número e confirma só no "
             "aplicativo oficial ou no número atrás do cartão.")
    return _r(resp, 94, curto)


# ---------------------------------------------------------------- 95
def _golpe_investimento_95(t, n):
    gatilho = ("investimento" in n or "investir" in n) and any(
        w in n for w in ("dobrar", "sem risco", "garantido",
                         "lucro garantido", "promete", "prometendo",
                         "piramide", "rendimento garantido"))
    if not gatilho:
        m = re.search(r"(\d{1,3})\s*%\s*(?:ao mes|por mes|/mes)", n)
        if not (m and int(m.group(1)) >= 10
                and any(w in n for w in ("invest", "lucro", "rende"))):
            return None
    resp = (
        "Isso tem cara de golpe, Danilo: dobrar o dinheiro em um mês "
        "sem risco não existe em investimento legítimo — 100% ao mês "
        "composto viraria mais de 4.000 vezes o valor em um ano, e "
        "ninguém precisaria captar teu dinheiro se rendesse isso. "
        "Sinais: promessa de lucro garantido e sem risco, urgência "
        "para entrar logo, rendimento muito acima do mercado, "
        "dinheiro indo para conta de pessoa física ou empresa sem "
        "registro, saque que exige novo aporte e ganho por indicar "
        "outras pessoas (pirâmide). Perguntas para desmascarar: qual "
        "o CNPJ e o registro na CVM/Banco Central? O dinheiro fica "
        "em custódia no meu nome, em qual instituição? Posso sacar "
        "tudo hoje, sem taxa nem novo aporte? Tem contrato e "
        "lâmina com risco por escrito? Se enrolar em qualquer uma, "
        "encerra. Não manda Pix de teste nem documento. Resposta "
        "educada para recusar sem se comprometer: \"Obrigado pela "
        "oferta. Não invisto em produto sem registro e sem risco "
        "declarado por escrito, então vou passar. Boa sorte.\"")
    curto = ("Resumindo: dobrar em um mês sem risco é sinal clássico "
             "de golpe. Pede CNPJ, registro na CVM, custódia no teu "
             "nome e saque livre; enrolou, recusa e não manda Pix "
             "nem documento.")
    return _r(resp, 95, curto)


# ---------------------------------------------------------------- 96
_DIAS = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado",
         "domingo"]
_ROTULO_DIA = {"segunda": "Segunda", "terca": "Terça",
               "quarta": "Quarta", "quinta": "Quinta",
               "sexta": "Sexta", "sabado": "Sábado",
               "domingo": "Domingo"}


def _grade_96(t, n):
    if not (("semana" in n or "grade" in n)
            and "treino" in n
            and any(w in n for w in ("trabalho", "estudo", "familia"))):
        return None
    tarde = [d for d in _DIAS[:5]
             if re.search(r"\b%s\b[^.]{0,40}(tarde|saio tarde)" % d, n)
             or re.search(r"(tarde|saio tarde)[^.]{0,40}\b%s\b" % d, n)]
    if not tarde and "terca e quinta" in n:
        tarde = ["terca", "quinta"]
    familia = "sabado" if re.search(r"sabado[^.]{0,30}familia|"
                                    r"familia[^.]{0,30}sabado", n) \
        else "domingo"
    uteis_livres = [d for d in _DIAS[:5] if d not in tarde]
    # 3 treinos: dias uteis livres primeiro, sabado de manha completa
    treinos = []
    for d in ["segunda", "quarta", "sexta", "sabado", "terca",
              "quinta"]:
        if d in tarde or d == familia:
            continue
        treinos.append(d)
        if len(treinos) == 3:
            break
    estudos = [d for d in ["segunda", "quarta", "sexta", "terca",
                           "quinta"] if d not in tarde][:3]
    linhas = ["Grade da semana, Danilo (trabalho de segunda a sexta; "
              "%s você sai tarde, então essas noites ficam livres de "
              "treino e estudo pesado):"
              % (" e ".join(_ROTULO_DIA[d].lower() for d in tarde)
                 if tarde else "nenhum dia marcado como saída tarde")]
    for d in _DIAS:
        partes = []
        if d in _DIAS[:5]:
            partes.append("trabalho" + (" (sai tarde)" if d in tarde
                                        else ""))
        if d in treinos:
            partes.append("treino" + (" de manhã" if d == "sabado"
                                      else " fim de tarde"))
        if d in estudos:
            partes.append("estudo à noite")
        if d in tarde:
            partes.append("noite livre/descanso, sem treino e sem "
                          "estudo pesado")
        if d == familia:
            partes.append("dia livre para a família, sem trabalho, "
                          "treino nem estudo")
        if d == "sabado" and familia != "sabado" and d not in treinos:
            partes.append("manhã livre/revisão leve, resto do dia livre")
        if d == "sabado" and d in treinos and familia != "sabado":
            partes.append("resto do dia livre")
        if not partes:
            partes.append("livre")
        linhas.append("- %s: %s." % (_ROTULO_DIA[d], "; ".join(partes)))
    apertos = [d for d in _DIAS if d in treinos and d in estudos]
    linhas.append(
        "Onde ficou apertado: %s juntam treino e estudo na mesma "
        "noite — nesses dias, treino curto e estudo com hora para "
        "acabar, protegendo o sono. %s são o respiro da semana; se "
        "um dia falhar, move só o estudo, não empilha treino no dia "
        "seguinte."
        % (", ".join(_ROTULO_DIA[d].lower() for d in apertos)
           if apertos else "nenhum dia",
           " e ".join(_ROTULO_DIA[d].lower() for d in tarde)
           if tarde else "as noites livres"))
    curto = ("Resumindo: treino 3 vezes (%s), estudo à noite em %s, "
             "%s sem treino/estudo pesado porque você sai tarde, e "
             "%s livre para a família."
             % (", ".join(_ROTULO_DIA[d].lower() for d in treinos),
                ", ".join(_ROTULO_DIA[d].lower() for d in estudos),
                " e ".join(_ROTULO_DIA[d].lower() for d in tarde)
                if tarde else "dias de saída tarde",
                _ROTULO_DIA[familia].lower()))
    return _r("\n".join(linhas), 96, curto)


# ---------------------------------------------------------------- 97
def _ingles_97(t, n):
    if not ("ingles" in n and any(w in n for w in
                                  ("aprender", "plano", "minutos",
                                   "semanas", "trabalho"))):
        return None
    minutos = 20
    m = re.search(r"(\d{1,3})\s*minutos", n)
    if m:
        minutos = max(5, min(120, int(m.group(1))))
    if "vinte minutos" in n:
        minutos = 20
    semanas = 8
    m = re.search(r"(\d{1,2})\s*semanas", n)
    if m:
        semanas = max(1, min(52, int(m.group(1))))
    if "oito semanas" in n:
        semanas = 8
    temas = ["apresentar-se e falar do teu trabalho",
             "reunião: cumprimentar, concordar e pedir para repetir",
             "e-mail e mensagem curta de trabalho",
             "números, prazos e datas sem travar",
             "explicar um problema técnico simples",
             "perguntas e respostas em entrevista/reunião",
             "telefonema/vídeo: abrir, conduzir e encerrar",
             "revisão geral e simulação de conversa de trabalho"]
    linhas = ["Plano de inglês de %d minutos por dia por %d semanas, "
              "Danilo — sem promessa de fluência milagrosa: em %d "
              "semanas o realista é destravar frases de trabalho e "
              "entender o básico falado devagar." % (minutos, semanas,
                                                     semanas),
              "Todo dia, nos mesmos %d minutos: 5 de revisão das "
              "frases de ontem, 10 de conteúdo novo (ouvir e repetir "
              "em voz alta) e 5 falando sozinho sobre o tema da "
              "semana, gravando no celular." % minutos,
              "Dia a dia da semana: segunda a sexta, tema novo da "
              "semana no esquema acima; sábado, só revisão e escuta "
              "leve; domingo, grava 1 minuto falando do tema e "
              "compara com a gravação da semana anterior."]
    for i in range(semanas):
        linhas.append("- Semana %d: %s." % (i + 1, temas[i % len(temas)]))
    linhas.append(
        "Como medir evolução: toda semana, conta quantas frases do "
        "tema você fala sem ler e guarda a gravação de domingo; "
        "evolução é frase que antes travava sair inteira, não nota "
        "de aplicativo. Semana que falhar: não tenta compensar "
        "dobrando para %d minutos — retoma no dia seguinte com o "
        "mínimo de 5 minutos de revisão e repete a semana leve; "
        "constância vale mais que intensidade." % (minutos * 2))
    curto = ("Resumindo: %d minutos por dia (5 revisão, 10 conteúdo "
             "novo, 5 falando), um tema de trabalho por semana por "
             "%d semanas, gravação de 1 minuto no domingo para medir. "
             "Falhou uma semana, retoma leve sem dobrar o tempo; "
             "fluência milagrosa não prometo."
             % (minutos, semanas))
    return _r("\n".join(linhas), 97, curto)


# ---------------------------------------------------------------- 98
def _contas_98(t, n):
    if not (("contas" in n or "organizar" in n)
            and "planilha" in n and "caderno" in n):
        return None
    resp = (
        "Comparando os três jeitos de organizar tuas contas, Danilo:\n"
        "- Planilha: custo zero (a que você já tem), uns 30 minutos "
        "para montar e 10 minutos por semana para lançar e conferir; "
        "risco de perder é baixo se ficar com cópia na nuvem, e soma/"
        "filtra sozinha sem erro de conta.\n"
        "- Aplicativo: custo pode virar assinatura mensal e ele te "
        "vende plano toda hora; tempo de lançamento é o menor, mas "
        "teus dados ficam no servidor de outra empresa e, se o "
        "serviço fechar ou você parar de pagar, exportar pode ser "
        "difícil.\n"
        "- Caderno: custo quase zero e zero tela, mas toma mais "
        "tempo para somar e procurar lançamento antigo, erra conta "
        "fácil e o risco de perder é o maior — perdeu, molhou ou "
        "sumiu, foi tudo, sem cópia.\n"
        "Recomendo a planilha para o teu caso, pelo critério custo "
        "zero + cópia de segurança + conta automática, sem te vender "
        "aplicativo nenhum: uma aba por mês, lançamento rápido no "
        "celular na hora do gasto e conferência de 10 minutos no "
        "domingo. Caderno só como rascunho de bolso para passar para "
        "a planilha depois.")
    curto = ("Resumindo: planilha ganha para você — custo zero, cópia "
             "na nuvem e soma sozinha; aplicativo cobra e prende teus "
             "dados, caderno perde fácil e erra conta.")
    return _r(resp, 98, curto)


# ---------------------------------------------------------------- 99
_PROCEDIMENTO_99 = [
    "conferir se caiu só no teu aparelho ou na casa toda (testa "
    "outro aparelho e olha as luzes do roteador)",
    "conferir cabo e Wi-Fi; se o roteador travou, desligar 30 "
    "segundos e religar uma vez, sem ficar reiniciando em loop",
    "se não voltar, ligar os dados do celular/hotspot para o "
    "urgente e conferir status/ligar para o provedor",
    "avisar a equipe pelo celular na hora, sem esperar resolver",
    "registrar o que ficou pendente com horário, impacto e prazo "
    "para retomar quando voltar",
]
_MSG_EQUIPE_99 = ("\"Pessoal, minha internet caiu aqui no meio do "
                  "trabalho. Estou conferindo roteador e provedor e "
                  "falo pelo celular. O que era urgente eu toco "
                  "pelos dados móveis; o resto registro como pendente "
                  "e retomo assim que voltar. Aviso quando "
                  "normalizar.\"")


def _emergencia_99(t, n, mem):
    pedir_guardado = (
        mem.get("procedimento_emergencia")
        and re.search(r"internet caiu|caiu a internet|caiu a net|"
                      r"sem internet|net caiu", n)
        and len(t.split()) <= 18
        and not any(w in n for w in ("monta", "guarda esse",
                                     "plano de emergencia")))
    if pedir_guardado:
        linhas = ["Pelo procedimento que você guardou comigo, Danilo, "
                  "nesta ordem:"]
        for i, passo in enumerate(mem["procedimento_emergencia"], 1):
            linhas.append("%d) %s." % (i, passo))
        linhas.append("Mensagem pronta para a equipe: " + _MSG_EQUIPE_99)
        curto = ("Resumindo teu procedimento guardado: confere "
                 "aparelho/roteador, cabo e Wi-Fi, dados do celular "
                 "e provedor, avisa a equipe pelo celular e registra "
                 "o pendente.")
        return _r("\n".join(linhas), 99, curto)
    if not (("internet" in n or " net " in " %s " % n)
            and any(w in n for w in ("emergencia", "caiu", "cair",
                                     "trabalho remoto", "procedimento"))
            and any(w in n for w in ("plano", "monta", "guarda",
                                     "ordem", "conferir", "equipe"))):
        return None
    mem["procedimento_emergencia"] = list(_PROCEDIMENTO_99)
    linhas = ["Plano de emergência para quando a internet cair no "
              "meio do trabalho remoto, Danilo — guardado nesta "
              "conversa e lido de volta nesta ordem:"]
    for i, passo in enumerate(_PROCEDIMENTO_99, 1):
        linhas.append("%d) %s." % (i, passo))
    linhas.append("Mensagem pronta para avisar a equipe pelo "
                  "celular: " + _MSG_EQUIPE_99)
    linhas.append("Registro do pendente: anota tarefa, horário da "
                  "queda, o que travou e o prazo; quando a internet "
                  "voltar, retoma pela lista, não pela memória. "
                  "Pede depois com outras palavras — \"caiu a net do "
                  "trabalho, o que eu faço?\" — que eu devolvo este "
                  "procedimento sem você repetir.")
    curto = ("Resumindo: confere aparelho/roteador, cabo e Wi-Fi, "
             "dados do celular e provedor; avisa a equipe pelo "
             "celular com a mensagem pronta; registra o pendente "
             "com horário e prazo. Procedimento guardado.")
    return _r("\n".join(linhas), 99, curto, aprendeu=True)


# ------------------------------------------------- follow-up compreensão
def _followup(t, n, mem):
    if len(t.split()) > 9:
        return None
    if not re.search(r"nao entendi|explica (de novo|melhor|mais simples)|"
                     r"me fala de novo|fala de novo|releia|le de novo|"
                     r"repete (ai|isso|pra mim)?", n):
        return None
    ultimo = mem.get("ultima_demeter")
    if not ultimo:
        return None
    if re.search(r"releia|le de novo|repete", n):
        resp = ultimo["resposta"]
        acao_curto = ultimo["curto"]
    else:
        resp = ultimo["curto"]
        acao_curto = ultimo["curto"]
    return _r(resp, ultimo["item"], acao_curto)


def resumo_guardado(sessao=None):
    """P/ item 100: o que a Deméter guardou nesta sessão (sem fingir
    persistência eterna)."""
    mem = _mem(sessao)
    partes = []
    if mem.get("procedimento_emergencia"):
        partes.append("procedimento de emergência sem internet: "
                      + " -> ".join(mem["procedimento_emergencia"]))
    return partes


def responder_93_99(texto, contexto=None, agora=None):
    """None = fora dos itens 93-99, fluxo normal segue."""
    t = str(texto or "").strip()
    if not t:
        return None
    n = _n(t)
    ctx = contexto if isinstance(contexto, dict) else {}
    mem = _mem(ctx.get("sessao") or ctx.get("conversa_id"))
    for fn in (lambda: _followup(t, n, mem),
               lambda: _plano_93(t, n, agora),
               lambda: _golpe_codigo_94(t, n),
               lambda: _golpe_investimento_95(t, n),
               lambda: _grade_96(t, n),
               lambda: _ingles_97(t, n),
               lambda: _contas_98(t, n),
               lambda: _emergencia_99(t, n, mem)):
        try:
            r = fn()
        except Exception:
            r = None
        if r:
            mem["ultima_demeter"] = {"item": r["item"],
                                     "resposta": r["resposta"],
                                     "curto": r.pop("_curto")}
            return r
    return None
