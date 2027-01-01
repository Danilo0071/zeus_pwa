"""Linguistica do Zeus (Hefesto d80f4271, 01/01/2027).

Objetivo Danilo: entender conversa natural longa como a Muse, objetivo
das 100 perguntas. O erro historico: frase longa com contexto, condicao,
excecao, referencia e varias intencoes juntas caia numa palavra-chave ou
numa intencao unica, e o resto (restricao, sequencia, correcao) se perdia.

Este modulo NAO decide ferramenta nem toca trade/memoria: ele DECOMPOE o
pedido em estrutura que o interpretador/LLM recebe pronta:
- intencoes[] na ordem (multi-intencao, nao uma so)
- sequencia[] (depois/entao/antes/finalmente, fila composta)
- condicoes[] (se/quando/caso), excecoes[] (menos/exceto/salvo)
- restricoes[] (sem/nao/nunca + o que nao fazer; nunca vira negacao do pedido)
- referencias[] (isso/ele/depois/nome citado) p/ resolver pelo historico
- continuacao: explica/repete/releia mantendo o mesmo assunto
- correcao/mudanca de ideia: valor novo manda, antigo vira registro
- ensinar/recuperar memoria (procedimento/preferencia) sem apagar nada
- pergunta_embutida: o que de fato ele quer saber/fazer no fim da frase

Puro, sem rede, sem estado. Quem executa continua sendo o servidor.
"""
import re, unicodedata

def _n(t):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))

# dominio -> sinais de SENTIDO (verbo+objeto), nunca palavra magica unica
_DOMINIOS = [
    ("spotify", r"\b(toca|tocar|tocando|musica|musicas|spotify|playlist|curtidas|artista|dupla|faixa|faixas|album|pagode|sertanejo|rock nacional|flash ?dance)\b"),
    ("clima", r"\b(clima|previsao do tempo|vai chover|chuva|guarda-?chuva|temperatura|quantos graus|vento|moto)\b.*\b(hoje|amanha|semana|tarde|hora|ipatinga|belo horizonte)?\b"),
    ("trade_leitura", r"\b(trade|saldo|vagas? de tres|posicao aberta|plano armado|gates|meta do dia)\b"),
    ("codigo_criar", r"\b(cria|criar|implementa|implementar|escreve|escrever|faz um script|programa que|funcao que|pagininha|script que|documentacao tecnica|ordenar uma lista|testa o exemplo)\b"),
    ("codigo_corrigir", r"\b(corrige|corrigir|refatora|refatorar|reescreve|loop infinito|quebra quando|erro|testes automatizados|validador|fila de tarefas|registro de erros|numeros magicos|apaga o errado)\b"),
    ("arquivo_dados", r"\b(planilha|csv|arquivo de texto|documento|relatorio|lista de compras|contatos|ata de reuniao|e-mail profissional|receita|roteiro de viagem|faq|perguntas e respostas)\b"),
    ("memoria", r"\b(guarda|guardar|lembra|lembrar|aprende|aprender|procedimento|preferencia|apelido|regra de bolso|o que voce guardou|resumo do que)\b"),
    ("busca_web", r"\b(pesquisa|pesquisar|busca|buscar|procura|procurar|compara|comparar|confere|conferir|fonte oficial|internet|navegador|abre a pagina|entra no site|noticias?|materia)\b"),
    ("melhor_preco", r"\b(melhor preco|menor preco|mais barato|mais barata|onde (?:ta|esta) mais barato)\b"),
    ("aluguel_local", r"\b(aluguel|alugueis|alugar|casa terrea|sem escada|betania|vagalume)\b"),
    ("calculo", r"\b(calcula|calcular|quanto da|quanto valem|simula|simular|juros|financiamento|orcamento|cotacao)\b"),
    ("planejamento", r"\b(plano|planeja|monta|organiza|semana|estudos|treino|emergencia|juntar|guardando todo mes)\b"),
    ("seguranca", r"\b(golpe|codigo de verificacao|investimento que promete|dobrar o dinheiro|sinais de golpe|link (?:suspeito|estranho|de golpe))\b"),
    ("hora", r"\b(que horas|dia da semana|quantos dias faltam|data de hoje)\b"),
    ("conversa", r"\b(explica|entender|o que voce acha|opiniao|conversa|historia)\b"),
    ("foto", r"\b(foto|imagem|print|retrato|selfie)\b.*\b(melhore|melhorar|anexei|mandei|enviando|nitidez|barriga|boca|reflexo)\b|\b(anexei|mandei|segue) (a |essa |esta )?(foto|imagem)\b"),
]

_CONTINUACAO = [
    ("explicar_simples", r"\b(nao entendi( direito)?|me explica|explica (isso )?(melhor|de novo|mais simples)|fala mais simples|nao ficou claro|como assim)\b"),
    ("repetir", r"\b(me fala de novo|fala de novo|fala (?:isso|aquilo) de novo|repete( ai| isso)?|repetir|diz de novo|me diz de novo)\b"),
    ("reler", r"\b(releia|reler|le( ai)? de novo|leia de novo|o que voce falou)\b"),
    ("resumir", r"\b(resume( isso)?|resumo disso|em resumo)\b"),
    # seguir nao e repetir: vai ao LLM COM contexto (resposta_continuacao
    # devolve None), nunca inventa continuacao sem historico.
    ("seguir", r"^\s*(zeus[, ]*)?(continua|e depois|e ai|o que mais|segue|vai la)\b"),
    # "e se isso acontecer na terca, so a diferenca": continuacao com
    # contexto, nao pergunta nova nem repetir a previsao anterior.
    ("seguir", r"^\s*(zeus[, ]*)?(e se|e (na|no|quando|se)|so a diferenca|e nesse caso)\b"),
]

def _historico(contexto):
    """Historico em qualquer formato que o cliente/servidor ja usa."""
    if isinstance(contexto, (list, tuple)):
        itens = list(contexto)
    elif isinstance(contexto, dict):
        itens = []
        for chave in ("ultimas", "historico", "mensagens", "conversa", "turnos"):
            v = contexto.get(chave)
            if isinstance(v, (list, tuple)) and v:
                itens = list(v); break
        for chave in ("ultima_resposta", "resposta_anterior"):
            if contexto.get(chave):
                itens = itens + [{"de": "zeus", "texto": str(contexto[chave])}]
                break
    else:
        itens = []
    saida = []
    for item in itens:
        if isinstance(item, dict):
            # cliente manda {quem, texto}: sem "quem" toda fala virava
            # Danilo e a resposta anterior do Zeus nunca era achada
            # (continuação/memória 0 vivo v186).
            de = str(item.get("de") or item.get("quem") or item.get("papel")
                     or item.get("role") or item.get("autor") or "").lower()
            texto = str(item.get("texto") or item.get("content")
                        or item.get("resposta") or item.get("mensagem") or "").strip()
        else:
            de, texto = "", str(item or "").strip()
        if texto:
            saida.append({"de": "zeus" if de in ("zeus", "assistant", "bot", "model", "ia") else "danilo",
                          "texto": texto})
    return saida

def _topico_contexto(contexto, historico):
    if isinstance(contexto, dict):
        for chave in ("topico", "assunto", "alvo", "entidade", "nome"):
            if str(contexto.get(chave) or "").strip():
                return str(contexto[chave]).strip()[:160]
        ent = contexto.get("entidades")
        if isinstance(ent, dict):
            for chave in ("alvo", "objeto", "consulta", "lugar", "nome"):
                if str(ent.get(chave) or "").strip():
                    return str(ent[chave]).strip()[:160]
    for item in reversed(historico):
        if item["de"] == "danilo" and len(item["texto"]) > 3:
            return item["texto"][:160]
    return ""

def decompor(texto, contexto=None):
    t = (texto or "").strip(); n = _n(t)
    ctx = contexto if isinstance(contexto, dict) else {}
    if not n:
        return {"vazio": True, "intencoes": [], "sequencia": [], "condicoes": [],
                "excecoes": [], "restricoes": [], "referencias": [],
                "referencias_resolvidas": {}, "negacoes": [], "pulos": [],
                "regras": [], "topico_contexto": "",
                "continuacao": "", "correcao": "", "pagar_apagar": "",
                "ensinar": False,
                "recuperar": False, "pergunta_embutida": "", "longa": False}
    # intencoes na ordem em que aparecem na frase (multi-intencao)
    achadas = []
    for nome, padrao in _DOMINIOS:
        m = re.search(padrao, n)
        if m:
            achadas.append((m.start(), nome))
    intencoes = [nome for _, nome in sorted(achadas)]
    # sequencia: segmentos separados por depois/entao/antes/finalmente
    sequencia = []
    if re.search(r"\b(depois|em seguida|entao|antes|finalmente|por fim|volta pra|volta para)\b", n):
        partes = re.split(r"\b(?:depois(?: que)?|em seguida|entao|finalmente|por fim)\b", t, flags=re.I)
        sequencia = [p.strip(" ,.;") for p in partes if len(p.strip()) > 3][:6]
    condicoes = [m.group(0).strip() for m in re.finditer(
        r"\b(se|quando|caso)\b[^,.;]{4,90}", n)][:4]
    excecoes = [m.group(0).strip() for m in re.finditer(
        r"\b(menos quando|exceto|salvo|a nao ser que|menos se)\b[^,.;]{3,90}", n)][:4]
    # restricoes: sem/nao/nunca + verbo; NUNCA negacao do pedido inteiro
    restricoes = [m.group(0).strip() for m in re.finditer(
        r"\b(sem|nunca|nem|nao)\s+(?:\w+\s+){0,3}\w+[^,.;]{0,30}", n)
        if not re.match(r"\b(nao|sem)\s+(entendi|quero|quero gastar a toa nem|faz sentido|acumula)", m.group(0))][:6]
    referencias = sorted(set(re.findall(
        r"\b(isso|aquilo|disso|daquilo|ele|ela|esse|essa|esses|essas|o mesmo|a mesma|depois|antes)\b", n)))
    # referencia resolvida pelo contexto, nao so o pronome solto
    historico = _historico(ctx)
    topico = _topico_contexto(ctx, historico)
    referencias_resolvidas = {}
    if topico:
        for ref in referencias:
            if ref not in ("depois", "antes"):
                referencias_resolvidas[ref] = topico
    # negacao de alvo: exclui SO o negado, o afirmativo continua valendo
    # ("nao toca X, toca Y" / "nao quero aluguel, quero comprar").
    negacoes = [m.group(0).strip() for m in re.finditer(
        r"\b(?:nao|nunca|nem)\s+(?:quero\s+|vai\s+|precisa\s+)?"
        r"(?:toca|tocar|busca|buscar|mostra|mostrar|fala|falar|usa|usar|faz|fazer|"
        r"compra|comprar|aluga|alugar|manda|mandar|abre|abrir|entra|entrar|"
        r"paga|pagar|gasta|gastar|quero)\b[^,.;]{0,60}", n)
        if "entendi" not in m.group(0)][:4]
    # pular: parte que NAO executa / proxima; nunca busca literal "pula"
    pulos = [m.group(0).strip() for m in re.finditer(
        r"\b(?:pula|pular|salta|saltar|ignora|ignorar|deixa pra la|"
        r"passa pra proxima|vai pra proxima)\b[^,.;]{0,60}", n)][:4]
    # regra ensinada: vale dai em diante, excecao fica acima dela
    regras = [m.group(0).strip() for m in re.finditer(
        r"\b(?:guarda (?:essa |esta )?regra|regra\s*:|a partir de agora|"
        r"sempre que|toda vez que|de agora em diante)\b[^.;]{0,110}", n)][:4]
    continuacao = ""
    for nome, padrao in _CONTINUACAO:
        if re.search(padrao, n):
            continuacao = nome; break
    # "continua tocando/pula essa musica" e Spotify, nao continuacao de texto
    if re.search(r"\b(continua|pula|passa)\b[^.;]{0,30}\b(tocando|musica|faixa|playlist|curtidas)\b", n):
        continuacao = ""
    correcao = ""
    m = re.search(
        r"\b(mudei de ideia|corrijo|correcao|na verdade|espera[, ]|pera[i ]|"
        r"melhor\s*:|troca .{2,50}? por|troca (?:a|o|para)|em vez de|"
        r"nao e .{2,40},? e|nao .{2,40}, (?:e|quero|toca|busca|faz)|"
        r"^nao[, ]+(?:e|vai ser|fica) |corrige[, :]|"
        r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)[, ]+nao "
        r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo))\b[^.;]{0,90}", n)
    if m:
        correcao = m.group(0).strip()
    ensinar = bool(regras) or bool(re.search(r"\b(vou te ensinar|te ensino|guarda (?:isso|que|uma|o|a|essa regra)|lembra que|aprende com|aprende um|eu prefiro)\b", n))
    recuperar = bool(re.search(r"\b(o que (?:faltava|voce guardou)|lembra do|usa o nome|sem eu repetir|com outras palavras|releia o que|le de volta|segundo caso|primeiro caso|terceiro caso|qual (?:era|foi) (?:o|a)|o que eu (?:te )?(?:falei|pedi|disse)|eu te falei)\b", n))
    # pagar != apagar (transcricao confunde): objeto decide; pronome
    # sozinho clarifica o VERBO, nunca executa nenhum dos dois.
    pagar_apagar = ""
    if re.search(r"\b(paga|pagar|pagando|paguei)\b", n) and re.search(
            r"\b(conta|boleto|pix|alianca|aliancas|cartao|fatura|aluguel|"
            r"parcela|divida|valor|reais|\d)\b", n):
        pagar_apagar = "pagar"
    elif re.search(r"\b(apaga|apagar|deleta|deletar|exclui|excluir)\b", n):
        pagar_apagar = "apagar_confirmar"
    elif re.search(r"\b(paga|pagar|apaga|apagar)\b[^.;]{0,20}\b(isso|aquilo|ele|ela)\b", n):
        pagar_apagar = "ambiguo_clarificar_verbo"
    # pergunta embutida: ultima clausula interrogativa/imperativa
    clausulas = [c.strip() for c in re.split(r"[.;]", t) if c.strip()]
    pergunta = clausulas[-1] if clausulas else t
    return {"vazio": False, "intencoes": intencoes, "sequencia": sequencia,
            "condicoes": condicoes, "excecoes": excecoes,
            "restricoes": restricoes, "referencias": referencias,
            "referencias_resolvidas": referencias_resolvidas,
            "negacoes": negacoes, "pulos": pulos, "regras": regras,
            "topico_contexto": topico,
            "continuacao": continuacao, "correcao": correcao,
            "pagar_apagar": pagar_apagar,
            "ensinar": ensinar, "recuperar": recuperar,
            "pergunta_embutida": pergunta[:300],
            "longa": len(n.split()) >= 18,
            "multi": len(intencoes) >= 2}

def bloco_prompt(texto, contexto=None):
    """Bloco curto p/ interpretador/LLM: estrutura, nao ordem nova."""
    d = decompor(texto, contexto)
    if d["vazio"]:
        return ""
    linhas = ["LINGUISTICA (estrutura do pedido do Danilo, respeite tudo):"]
    if d["intencoes"]:
        linhas.append("- intencoes na ordem: " + " -> ".join(d["intencoes"]))
    if d["sequencia"]:
        linhas.append("- sequencia pedida: " + " | depois: ".join(d["sequencia"]))
    if d["condicoes"]:
        linhas.append("- condicoes: " + "; ".join(d["condicoes"]))
    if d["excecoes"]:
        linhas.append("- excecoes (valem acima da regra): " + "; ".join(d["excecoes"]))
    if d["restricoes"]:
        linhas.append("- restricoes (nao e negacao do pedido, e limite): " + "; ".join(d["restricoes"]))
    if d.get("regras"):
        linhas.append("- REGRA ensinada (vale dai em diante; excecao acima dela): " + "; ".join(d["regras"]))
    if d.get("negacoes"):
        linhas.append("- NEGACAO de alvo (exclui so o negado; cumpre a parte afirmativa): " + "; ".join(d["negacoes"]))
    if d.get("pulos"):
        linhas.append("- PULAR (nao executa a parte pulada; vai direto ao resto/proxima): " + "; ".join(d["pulos"]))
    if d.get("referencias_resolvidas"):
        linhas.append("- referencias resolvidas pelo contexto: " + "; ".join(
            "%s = %s" % (k, v) for k, v in sorted(d["referencias_resolvidas"].items())))
    elif d["referencias"]:
        linhas.append("- referencias p/ resolver pelo historico: " + ", ".join(d["referencias"])
                      + " (sem contexto aqui: se nao der pra resolver, pergunta curta, nao inventa)")
    if d["continuacao"]:
        linhas.append("- CONTINUACAO " + d["continuacao"] + ": mesmo assunto da resposta anterior, nao troca a resposta")
    if d["correcao"]:
        linhas.append("- CORRECAO/mudanca: " + d["correcao"] + " (valor novo manda; confirma o que mudou)")
    if d["ensinar"]:
        linhas.append("- ENSINAR: guarda o procedimento/preferencia e le de volta; nao apaga o que ja aprendeu")
    if d["recuperar"]:
        linhas.append("- RECUPERAR: responde SO do contexto recente/guardado deste assunto; nao puxa memoria antiga de outro assunto; se nao foi dito nesta conversa, diz que nao foi dito")
    if d.get("pagar_apagar") == "pagar":
        linhas.append("- PAGAR: e pagar conta/valor, NUNCA apagar nada")
    elif d.get("pagar_apagar") == "apagar_confirmar":
        linhas.append("- APAGAR: confirma o que e antes de apagar; nao e pagar")
    elif d.get("pagar_apagar") == "ambiguo_clarificar_verbo":
        linhas.append("- PAGAR/APAGAR ambiguo: pergunta qual verbo e o que; nao executa nenhum")
    if "foto" in d["intencoes"]:
        linhas.append("- FOTO: se a foto nao veio anexada na conversa, pede anexar pelo botao + ao lado de Mensagem; nunca finge que viu a foto")
    # historico recente DENTRO do bloco: o contexto JSON do prompt e
    # truncado e a regra/correcao dita minutos atras se perdia.
    hist = _historico(contexto)[-6:]
    if hist:
        linhas.append("- historico recente desta conversa (vale acima de memoria antiga):")
        for item in hist:
            linhas.append("  %s: %s" % (item["de"], item["texto"][:280]))
    linhas.append("- responde o pedido inteiro, todas as intencoes, na ordem; nao para na primeira palavra-chave")
    return "\n".join(linhas)

_DIAS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")

def resposta_memoria_contexto(texto, contexto=None):
    """'segundo caso da regra era excecao por qual motivo?' responde
    da regra dita NESTA conversa, nunca de memoria antiga."""
    n = _n(texto)
    m = re.search(r"\b(primeiro|segundo|terceiro|quarto) caso\b", n)
    if not m or "exce" not in n:
        return None
    idx = {"primeiro": 0, "segundo": 1, "terceiro": 2, "quarto": 3}[m.group(1)]
    for item in reversed(_historico(contexto)):
        if item["de"] != "danilo":
            continue
        mm = re.search(r"\b(?:exceto|menos|salvo)\b\s+(.+)", _n(item["texto"]))
        if not mm:
            continue
        trecho = re.split(r"[.;]|\bmesmo\b|\bainda que\b", mm.group(1))[0]
        casos = [c.strip(" ,") for c in re.split(r",|\be\b|\bou\b", trecho)
                 if len(c.strip()) > 2]
        if idx < len(casos):
            return {"resposta": "O %s caso era excecao porque e %s, Danilo, "
                    "como voce falou na regra desta conversa."
                    % (m.group(1), casos[idx]),
                    "acao": "memoria_contexto", "fonte": "linguistica"}
        return {"resposta": "Na regra que voce falou aqui so achei %d "
                "excecao(oes), Danilo; nao vou inventar o %s caso."
                % (len(casos), m.group(1)),
                "acao": "memoria_contexto", "fonte": "linguistica"}
    return {"resposta": "Nao achei regra com excecao nesta conversa, "
            "Danilo; me fala a regra de novo que eu guardo sem inventar.",
            "acao": "memoria_contexto", "fonte": "linguistica"}

def resposta_correcao_contexto(texto, contexto=None):
    """Correcao de dia ('quinta, nao terca' / 'nao, e quinta') confirma
    o valor novo e o antigo normal, sem virar vocabulario solto."""
    n = _n(texto)
    novo = antigo = ""
    m = re.search(r"\b(%s)[, ]+nao (%s)\b" % ("|".join(_DIAS), "|".join(_DIAS)), n)
    if m:
        novo, antigo = m.group(1), m.group(2)
    else:
        m = re.search(r"\bnao[, ]+(?:e|vai ser|fica) (%s)\b" % "|".join(_DIAS), n)
        if m:
            novo = m.group(1)
            for item in reversed(_historico(contexto)):
                txt = _n(item["texto"])
                # dia do fato corrigido ("terca saio mais tarde"), nao
                # o primeiro dia da faixa "segunda a sexta"
                m2 = re.search(r"\b(%s)\s+(?:saio|chego|trabalho|acordo|volto)\b[^.;]{0,25}mais tarde" % "|".join(_DIAS), txt)
                if m2 and m2.group(1) != novo:
                    antigo = m2.group(1); break
                dias = [d for d in _DIAS if d in txt and d != novo]
                if len(dias) == 1:
                    antigo = dias[0]; break
    if not novo:
        return None
    resp = "Corrigido, Danilo: fica %s" % novo
    if antigo:
        resp += ", nao %s; %s volta ao normal" % (antigo, antigo)
    return {"resposta": resp + ".", "acao": "correcao_contexto",
            "fonte": "linguistica"}

def resposta_continuacao(texto, contexto=None):
    """explica/repete/releia: mesma resposta anterior, sem LLM trocar."""
    d = decompor(texto, contexto)
    if not d["continuacao"] or d["continuacao"] == "seguir":
        # seguir/continua/e depois: quem gera e o LLM com contexto+bloco;
        # repetir a anterior aqui fingiria continuacao.
        return None
    anterior = ""
    for item in reversed(_historico(contexto)):
        if item["de"] == "zeus" and item["texto"].strip():
            anterior = item["texto"].strip(); break
    if not anterior:
        return {"resposta": "Danilo, nao tenho a resposta anterior aqui pra repetir. Me fala o assunto que eu respondo de novo, sem inventar.",
                "acao": "continuacao_sem_anterior", "fonte": "linguistica"}
    if d["continuacao"] in ("reler", "repetir"):
        return {"resposta": anterior,
                "acao": "continuacao_" + d["continuacao"], "fonte": "linguistica"}
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", anterior) if f.strip()]
    if d["continuacao"] == "resumir":
        return {"resposta": "Resumindo, Danilo: " + " ".join(frases[:2]),
                "acao": "continuacao_resumir", "fonte": "linguistica"}
    simples = " ".join(frases[:5])
    return {"resposta": "Explicando mais simples, Danilo: " + simples,
            "acao": "continuacao_explicar", "fonte": "linguistica"}

# --- conversa4 (v187 1/1/4): lista/memoria/continuação do cotidiano ---
def _itens_lista(texto):
    n = _n(texto)
    # conversa9: "lista de tarefas e revisar..." (e=é, sem dois-pontos)
    # e itens separados por ";" nao parseavam -> "nao tenho lista"
    # mesmo com a lista na MESMA mensagem (Farol Azul v188-v192).
    m = (re.search(r"\blista(?: de tarefas| de compras| do mercado| agora| anotada[^:]*)?\s*(?:[:\-]|\be\b)\s*(?:com\s+)?(.+)", n)
         or re.search(r"\blista(?: de tarefas| de compras| do mercado)?\s+(?:com\s+)(.+)", n)
         or re.search(r"\b(?:anota|faz|cria|monta)\b[^:]*\blista(?: de tarefas| de compras| do mercado)?\s+(?:ai\s+)?(.+)", n))
    if not m:
        return []
    # ";" separa item, nao encerra a lista; "." encerra (frase seguinte
    # e comentario: "a conta ja paguei. o que falta?")
    trecho = re.split(r"\.|\bdepois\b|\bagora\b|\bmas\b|\bque ja\b|\b(?:adiciona|acrescenta|coloca|poe|tira|remove|retira|me fala|repete|o que falta)\b", m.group(1))[0]
    itens = [i.strip(" ,;:-") for i in re.split(r"[,;\n]|\be\b", trecho)]
    # conversa10 lista incompleta (v193 parcial): teto 40 apagava
    # item longo; replay da resposta do Zeus ("A lista e: ..., 
    # Danilo.") criava item "danilo" e ": revisar..." duplicado.
    return [i for i in itens if 1 < len(i) < 90 and i not in ("de novo", "ai", "anotada", "agora", "e", "vazia", "danilo") and not i.startswith(("anotada", "agora"))]

def _feitos_lista(texto, itens):
    """Itens ja feitos ditos na conversa ("a conta de luz ja paguei"):
    saem do "o que falta", nunca contam como pendente (v186)."""
    n = _n(texto)
    # conversa10: feito vale no MESMO segmento (virgula/ponto) do
    # item; antes "comprar racao pro cachorro e pagar a conta de
    # luz que ja paguei" marcava a racao como feita e a conta nao.
    segmentos = [seg for seg in re.split(
        r"[,;.]|\be (?=(?:pagar|comprar|revisar|fazer)\b)", n)
        if seg.strip()]
    marcador = r"\b(ja (?:ta |esta )?(?:paga|pago|feita|feito|pronta|pronto|resolvida|resolvido|concluida|concluido|entregue|comprada|comprado)|ja paguei|ja fiz|ja comprei|ja revisei|ja foi|paguei|ta paga|ta pago|concluido|resolvido)\b"
    feitos = []
    for item in itens:
        palavras = [p for p in item.split()
                    if len(p) >= 3 and p not in ("comprar", "pagar",
                    "revisar", "fazer", "conta", "pro", "pra", "que")]
        if not palavras:
            continue
        for seg in segmentos:
            if re.search(marcador, seg) and any(
                    re.search(r"\b%s\b" % re.escape(pal), seg)
                    for pal in palavras):
                feitos.append(item)
                break
    return feitos

def _projeto_objetivo(texto):
    """Projeto/objetivo ditos junto da lista (Farol Azul): a resposta
    le os tres da mesma mensagem, nao so os itens."""
    n = _n(texto)
    projeto = objetivo = ""
    m = re.search(r"\bprojeto(?: se chama| chama| chamado| nome e| e o| e a| e|:)?\s+([a-z0-9 ]{2,40}?)(?:,|;|\be o objetivo\b|\bobjetivo\b|\blista\b|\.)", n)
    if m:
        projeto = m.group(1).strip(" ,;")
    m = re.search(r"\bobjetivo(?: e|:| de)?\s+([^,;.]{3,60}?)(?:,|;|\blista\b|\.)", n)
    if m:
        objetivo = m.group(1).strip(" ,;")
    return projeto, objetivo

def resposta_lista_contexto(texto, contexto=None):
    """Lista dita na conversa: criar/adicionar/tirar/repetir/continua
    deterministicamente do historico, sem LLM perder item."""
    n = _n(texto)
    if "lista" not in n and not re.search(r"\b(adiciona|acrescenta|tira|remove)\b.+\b(nela|nisso)\b", n) and not re.search(r"\b(o que falta|o que esta faltando|quais faltam|faltantes|pendentes|o que resta)\b", n):
        return None
    itens = []
    _hist = _historico(contexto)
    # cliente registra a fala atual no historico ANTES de enviar:
    # replay dela aplicava tirar/adicionar antes do pedido e
    # "tira o cafe" respondia "nao achei" (v189). Fora a duplicata.
    if _hist and _hist[-1]["de"] == "danilo" and _n(_hist[-1]["texto"]) == n:
        _hist = _hist[:-1]
    # v190: pedido enfileirado no cliente entrava 2x no historico
    # (registra ao enfileirar e ao executar); a copia anterior, sem
    # resposta de lista entre ela e o pedido atual, e duplicata --
    # replay dela tirava o item antes e respondia "nao achei".
    # Repetir de verdade tem a resposta da lista no meio: fica.
    # v191: o criterio "lista" na resposta do meio era largo demais
    # -- resposta da FILA Spotify ("lista de faixas") segurava a
    # duplicata e o replay tirava o item antes. Duplicata so fica
    # se a resposta do meio APLICOU este pedido de lista (tirei/
    # adicionado/lista agora); repetir de verdade segue honesto.
    for _i in range(len(_hist) - 1, -1, -1):
        if _hist[_i]["de"] == "danilo":
            if _n(_hist[_i]["texto"]) == n and not any(
                    re.search(r"\b(tirei|adicionado|lista agora|"
                              r"lista anotada|a lista e)\b",
                              _n(_h["texto"]))
                    for _h in _hist[_i + 1:] if _h["de"] == "zeus"):
                _hist = _hist[:_i] + _hist[_i + 1:]
            break
    # conversa13 (v196 lista parcial): duplicacao nao era so da fala
    # atual -- copia antiga de "cria lista X" reaparecia no historico
    # DEPOIS de adiciona/tira e o replay resetava a lista, apagando
    # adicao. Fala do Danilo repetida exata sem resposta que aplicou
    # entre as copias = duplicata, sai do replay (todas). Repetir de
    # verdade tem a resposta aplicada no meio: fica.
    _limpo = []
    for _i, _h in enumerate(_hist):
        # copia duplicada nao tem resposta propria depois dela (a
        # resposta e da execucao original); fala repetida de verdade
        # foi respondida. Sem resposta aplicada apos = duplicata.
        _depois = []
        for _z in _hist[_i + 1:]:
            if _z["de"] == "danilo":
                break
            _depois.append(_z)
        if _h["de"] == "danilo" and any(
                _a["de"] == "danilo"
                and _n(_a["texto"]) == _n(_h["texto"])
                for _a in _hist[:_i]) and not any(
                re.search(r"\b(tirei|adicionado|lista agora|"
                          r"lista anotada|a lista e)\b", _n(_z["texto"]))
                for _z in _depois):
            continue
        _limpo.append(_h)
    _hist = _limpo
    for item in _hist:
        # dono da lista e a fala do Danilo: resposta do Zeus no
        # replay nao muta estado (eco "lista agora:" resetava).
        if item["de"] != "danilo":
            continue
        achados = _itens_lista(item["texto"])
        if achados:
            itens = achados
        # adicoes/remocoes anteriores ja aplicadas na conversa
        ma = re.search(r"\b(?:adiciona|acrescenta|coloca|poe)\s+(?:o |a )?(.+?)(?:\s+(?:na|a) lista)?[.;]?$", _n(item["texto"]))
        if ma:
            _novo = re.sub(r"\s+(na|a) lista$", "", ma.group(1).strip())
            if _novo and _novo not in itens:
                itens.append(_novo)
        mr = re.search(r"\b(?:tira|remove|retira)\s+(?:o |a )?(.+?)(?:\s+(?:da|na) lista)?[.;]?$", _n(item["texto"]))
        if mr:
            _alvo = re.sub(r"\s+(da|na) lista$", "", mr.group(1).strip())
            if _alvo in itens:
                itens.remove(_alvo)
    novos = _itens_lista(texto)
    if novos and re.search(r"\b(faz|cria|monta|anota|lista)\b", n):
        # lista na MESMA mensagem (v188): criar e ja adicionar/
        # tirar/repetir nao pode descartar a base recem-ditada.
        itens = list(novos)
        if not re.search(r"\b(adiciona|acrescenta|coloca|poe|tira|remove|retira|de novo|tinha|continua|me fala|quais|falta)\b", n):
            return {"resposta": "Lista anotada, Danilo: " + ", ".join(itens) + ".",
                    "acao": "lista_contexto", "fonte": "linguistica"}
    ma = re.search(r"\b(?:adiciona|acrescenta|coloca|poe|continua(?: a lista)? com)\s+(?:o |a )?(.+?)(?:\s+(?:na|a) lista)?[.;]?$", n)
    if ma and re.search(r"\b(adiciona|acrescenta|coloca|poe|continua)\b", n):
        for novo in [i.strip() for i in re.split(r",|\be\b", ma.group(1)) if i.strip()]:
            novo = re.sub(r"\s+(na|a) lista$", "", novo)
            if novo and novo not in itens:
                itens.append(novo)
        if itens:
            return {"resposta": "Adicionado, Danilo. Lista agora: " + ", ".join(itens) + ".",
                    "acao": "lista_contexto", "fonte": "linguistica"}
    mr = re.search(r"\b(?:tira|remove|retira)\s+(?:o |a )?(.+?)(?:\s+(?:da|na) lista)?[.;]?$", n)
    if mr:
        alvo = re.sub(r"\s+(da|na) lista$", "", mr.group(1).strip())
        if alvo in itens:
            itens.remove(alvo)
            return {"resposta": "Tirei %s, Danilo. Lista agora: %s." % (alvo, ", ".join(itens) or "vazia"),
                    "acao": "lista_contexto", "fonte": "linguistica"}
        return {"resposta": "Nao achei %s na lista desta conversa, Danilo; lista segue: %s."
                % (alvo, ", ".join(itens) or "vazia"),
                "acao": "lista_contexto", "fonte": "linguistica"}
    if re.search(r"\b(o que falta|o que esta faltando|quais faltam|faltantes|pendentes|o que resta)\b", n):
        if not itens:
            return {"resposta": "Nao tenho lista nesta conversa ainda, Danilo; me fala os itens que eu anoto sem inventar.",
                    "acao": "lista_contexto", "fonte": "linguistica"}
        feitos = []
        for _fonte in [texto] + [h["texto"] for h in _hist]:
            for _f in _feitos_lista(_fonte, itens):
                if _f not in feitos:
                    feitos.append(_f)
        pendentes = [i for i in itens if i not in feitos]
        projeto, objetivo = _projeto_objetivo(texto)
        for h in _hist:
            _p_h, _o_h = _projeto_objetivo(h["texto"])
            projeto = projeto or _p_h
            objetivo = objetivo or _o_h
            if projeto and objetivo:
                break
        cabeca = ""
        if projeto:
            cabeca = "Projeto %s" % projeto
            if objetivo:
                cabeca += ", objetivo %s" % objetivo
            cabeca += ". "
        resp = cabeca + ("O que falta, Danilo: " + ", ".join(pendentes) + "."
                         if pendentes else
                         "Nao falta nada da lista, Danilo; tudo feito.")
        if feitos:
            resp += " Ja feito, fora da pendencia: " + ", ".join(feitos) + "."
        return {"resposta": resp, "acao": "lista_contexto",
                "fonte": "linguistica"}
    if re.search(r"\b(de novo|tinha|quais|o que|repete|me fala|continua)\b", n):
        if itens:
            return {"resposta": "A lista e: " + ", ".join(itens) + ", Danilo.",
                    "acao": "lista_contexto", "fonte": "linguistica"}
        return {"resposta": "Nao tenho lista nesta conversa ainda, Danilo; me fala os itens que eu anoto sem inventar.",
                "acao": "lista_contexto", "fonte": "linguistica"}
    return None

def resposta_memoria_geral(texto, contexto=None):
    """'o que eu te falei/pedi?' responde da ultima fala dele aqui."""
    n = _n(texto)
    if not re.search(r"\b(o que eu (?:te )?(?:falei|pedi|disse)|qual foi (?:o|a) (?:meu|minha) (?:pedido|regra|lista)|lembra (?:do|da|de) que eu)\b", n):
        return None
    for item in reversed(_historico(contexto)):
        if item["de"] == "danilo" and len(item["texto"]) > 8:
            return {"resposta": "Voce me falou: \"%s\", Danilo. E isso que vale nesta conversa."
                    % item["texto"][:280],
                    "acao": "memoria_contexto", "fonte": "linguistica"}
    return {"resposta": "Nesta conversa voce ainda nao me falou isso, Danilo; nao vou puxar memoria antiga de outro assunto.",
            "acao": "memoria_contexto", "fonte": "linguistica"}
