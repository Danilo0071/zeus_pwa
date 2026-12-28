# -*- coding: utf-8 -*-
"""ZEUS :: ENTENDIMENTO NATURAL (v85) — modulo puro.

POR QUE EXISTE (pedido do Danilo, 21/12/2026):
"quero que o Zeus entenda a linguagem natural como uma pessoa de
verdade". O bot do Telegram comparava o texto com comando fixo
(`texto_lower == "licoes"`) e, no que sobrava, mandava um prompt sem
contexto e devolvia "Poxa, meus servidores estao ocupados" quando
nenhum modelo respondia. O app ja tinha o v83/v84; o bot nao.

O QUE ESTE MODULO ENTREGA (stdlib puro, sem rede, sem segredo):
- `normalizar` / `corrigir_voz`: acento, caixa, giria e erro tipico
  de transcricao ("pitinga" -> "ipatinga", "q horas" -> "que horas").
- `EstadoDialogo`: turnos recentes, topico, correcao no meio,
  pendencia e licoes. E o contexto que o bot nao tinha.
- `classificar`: intencao por SOMA DE SINAIS (acao + objeto + lugar
  + data + contexto). Nenhuma palavra isolada e gatilho.
- `plano`: pedido composto vira passos, sem o Danilo separar.
- `escolher_camada` / `responder_em_camadas`: cerebros em camadas
  (Groq rapido, Gemini contexto/arquivo, Claude raciocinio/codigo)
  com fallback e erro especifico em portugues.
- `licao_salvar` / `licao_ler` / `licao_reusar`: licao em adaptador
  injetado (B2/R2 no chamador), lida de volta e reusada sem lembrete.

LIMITES: o modulo DECIDE; quem executa e o bot/app com as funcoes
que ja existem. Nao toca em trader, kill-switch, teto de 0,40%,
plano HYPE nem Spotify. Nunca levanta excecao para o chamador.
"""

import hashlib
import json
import re
import time
import unicodedata

# v87: interpretacao natural com LLM (NVIDIA primaria) + politica de
# confianca + exemplo aprendido no B2. Modulo separado e testavel; se
# faltar, o resto da v85 continua igual.
try:
    import zeus_interpretacao_llm as _ZI
except Exception:
    _ZI = None

VERSAO = "v85-entendimento"
VERSAO_INTERPRETACAO = "v87-interpretacao"

# ------------------------------------------------------------------
# Normalizacao + correcao de voz
# ------------------------------------------------------------------

_GIAS = (
    (r"\bq\s+horas?\b", "que horas"),
    (r"\bq\s+dia\b", "que dia"),
    (r"\bpq\b", "porque"),
    (r"\bvc\b|\bvcs\b|\bce\b", "voce"),
    (r"\bta\b|\bsta\b", "esta"),
    (r"\btô\b|\bto\b(?=\s)", "estou"),
    (r"\bto\b$", "estou"),
    (r"\bblz\b", "beleza"),
    (r"\bvlw\b", "valeu"),
    (r"\bhj\b", "hoje"),
    (r"\bamnh\b|\bamanh\b", "amanha"),
    (r"\bmsg\b", "mensagem"),
    (r"\bcel\b", "celular"),
    (r"\baparelho do zap\b", "telefone"),
    (r"\bpor cento\b", "porcento"),
)

# Erros de transcricao de voz que o Danilo ja mandou de verdade.
_VOZ = (
    (r"\bpitinga\b|\bpatinho\b|\bipatinga mg\b", "ipatinga"),
    (r"\bipatinga minas\b", "ipatinga"),
    (r"\bbiticoin\b|\bbit coin\b|\bbt coin\b", "bitcoin"),
    (r"\bspotifai\b|\bspotifi\b", "spotify"),
    (r"\btik toque\b|\btique toque\b|\btic toc\b", "tiktok"),
    (r"\bslaco\b|\beslaco\b", "slack"),
    (r"\bguit hub\b|\bgit hub\b", "github"),
    (r"\bquisa\b|\bpesquiza\b", "pesquisa"),
    (r"\bjoaleria\b|\bjoalheria\b|\bjoelheria\b", "joalheria"),
    (r"\btemperatura de hoje\b", "temperatura hoje"),
)


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in t if not unicodedata.combining(c))


def normalizar(texto):
    """Minusculas, sem acento, sem pontuacao final, espaco unico."""
    try:
        t = _sem_acento(texto).lower()
    except Exception:
        return ""
    t = t.replace("÷", "/")
    t = re.sub(r"[?.!,;:]+$", "", t.strip())
    t = re.sub(r"\s+", " ", t).strip()
    return t


def corrigir_voz(texto):
    """Corrige giria/transcricao antes de classificar. Nunca inventa."""
    t = normalizar(texto)
    if not t:
        return ""
    for padrao, troca in _GIAS + _VOZ:
        t = re.sub(padrao, troca, t)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------
# Polaridade por sentido (pedido da Muse, 21/12)
# ------------------------------------------------------------------
# "Nao anote isso" NAO pode virar memoria_salvar. Mas "nao esquece"
# e afirmativo: bloquear todo "nao" quebraria o entendimento.
_AFIRMATIVAS = (
    r"\bnao esquec\w*",
    r"\bnao deixa\w* (de|eu esquecer)",
    r"\bnao deixe (de|eu esquecer)",
    r"\bnem pensar em esquecer\b",
)

# "nao sei/nao lembro" nao nega a acao: sao duvida ou pergunta.
_NEUTRAS = (
    r"\bnao (sei|sabia|sabemos|lembro|lembrava|entendi|tenho certeza|consigo ver)\b",
    r"\bnao (e|eh) que\b",
)

_NEG = r"\b(nao|nunca|jamais|nem)\b"

_NEG_IMPERATIVA = (
    r"\b(esquece|esqueca|deixa (pra la|quieto|isso)|deixa la|para com isso|deixa de lado)\b"
)

_VERBO_ACAO = (
    r"\b(anot\w*|registr\w*|memoriz\w*|decor\w*|guard\w*|salv\w*|grav\w*"
    r"|pesquis\w*|busc\w*|procur\w*|compr\w*|avis\w*|lembr\w*|record\w*"
    r"|paus\w*|par\w*|deslig\w*|retom\w*|volt\w*|lig\w*|toc\w*|mex\w*"
    r"|melhor\w*|edit\w*|mud\w*|troc\w*|apag\w*|envi\w*|mand\w*)\b"
)


def polaridade(texto):
    """Sentido da frase: negacao de acao x idioma afirmativo.

    Devolve {sentido, negativa, marcador, motivo}. Nunca levanta excecao.
    Regras: idioma afirmativo ("nao esquece") ganha; "nao sei" e neutro;
    dupla negacao afirma; so conta negacao que cai sobre verbo de acao.
    """
    r = {"sentido": "afirmacao", "negativa": False, "marcador": "",
         "motivo": ""}
    try:
        t = corrigir_voz(texto)
    except Exception:
        return r
    if not t:
        return r
    for padrao in _AFIRMATIVAS:
        m = re.search(padrao, t)
        if m:
            r["motivo"] = "idioma afirmativo: " + m.group(0)
            return r
    for padrao in _NEUTRAS:
        t = re.sub(padrao, " ", t)
    m = re.search(_NEG_IMPERATIVA, t)
    if m and re.search(_VERBO_ACAO, t):
        r.update(sentido="negacao", negativa=True, marcador=m.group(0),
                 motivo="imperativo negativo")
        return r
    marcas = re.findall(_NEG, t)
    if not marcas:
        return r
    if len(marcas) % 2 == 0:
        r["motivo"] = "dupla negacao: " + "+".join(marcas)
        return r
    if re.search(_VERBO_ACAO, t):
        r.update(sentido="negacao", negativa=True, marcador=marcas[0],
                 motivo="negacao de acao")
    return r


# ------------------------------------------------------------------
# Estado da conversa
# ------------------------------------------------------------------

class EstadoDialogo:
    """Memoria curta por chat: turnos, topico, pendencia e licoes."""

    def __init__(self, max_turnos=12):
        self.max_turnos = max(6, int(max_turnos or 12))
        self.turnos = []
        self.topico = ""
        self.pendencia = ""
        self.correcao = ""
        self.licoes = {}
        self.ultima_intencao = ""
        # v87: confirmacao curta pedida pela politica de confianca
        self.confirmacao = None

    def registrar(self, papel, texto, intencao=""):
        self.turnos.append({"papel": papel, "texto": str(texto or "")[:400],
                            "intencao": intencao, "ts": int(time.time())})
        self.turnos = self.turnos[-self.max_turnos:]
        if intencao and intencao not in ("conversa", "clarificacao", "negacao"):
            self.topico = intencao
            self.ultima_intencao = intencao
        return self

    def ultimas(self, n=4):
        return [t for t in self.turnos[-int(n):]]

    def texto_recente(self):
        return " ".join(t["texto"] for t in self.turnos[-4:])


# ------------------------------------------------------------------
# Sinais (soma, nunca palavra magica)
# ------------------------------------------------------------------

_SINAIS = (
    ("clima", 3, r"\b(clima|temperatura|previsao|chuva|chov\w*|calor|frio|quente|gelado|graus|nublado|sol|vento|umidade)\b"),
    ("clima", 2, r"\b(vale sair|da pra sair|levar guarda|guarda chuva|agasalho|esquenta)\b"),
    ("clima", 2, r"\b(tempo)\b"),
    ("clima", 3, r"\b(como (esta|ta) o tempo|que tempo (esta|ta)|tempo (ai|hoje|amanha))\b"),
    ("noticia", 3, r"\b(noticia|noticias|manchete|novidade|aconteceu|rolou|jornal|ultimas)\b"),
    ("noticia", 2, r"\b(ta pegando|o que ta rolando|mexeu|subiu|caiu)\b"),
    ("noticia", 2, r"\b(bitcoin|btc|cripto|baleia|mercado|bolsa|dolar)\b.*\b(hoje|agora|subiu|caiu|mexeu)\b"),
    ("trade", 3, r"\b(saldo|meta|trade|trades|posicao|posicoes|vaga|vagas|pnl)\b"),
    ("trade", 3, r"\b(ganhando|perdendo|lucro|prejuizo|batemos|bateu|faltam|falta pra|quanto falta)\b"),
    ("trade", 2, r"\b(nosso dinheiro|minha grana|dinheiro hoje|grana hoje|tamo como|como ta o dinheiro)\b"),
    ("pausar_trade", 4, r"\b(pausa|pausar|para|parar|segura|segurar|desliga|desligar|suspende|suspender)\b.*\b(trade|trades|entradas|robo|operacao|operacoes)\b"),
    ("pausar_trade", 4, r"\b(trade|entradas|robo)\b.*\b(pausa|pausar|para|parar|segura|desliga)\b"),
    ("retomar_trade", 4, r"\b(retoma|retomar|volta|voltar|liga|ligar|religa|religar|continua|continuar)\b.*\b(trade|trades|entradas|robo|operacao)\b"),
    ("spotify", 3, r"\b(spotify|playlist|curtidas)\b"),
    ("spotify", 2, r"\b(toca|tocar|toque|poe|coloca|pula|pular|proxima faixa|volume|musica|musicas)\b"),
    ("github", 4, r"\b(github|repositorio|repositorios|issue|issues|pull request|commit|branch)\b"),
    ("google", 3, r"\b(gmail|email|emails|agenda|calendario|evento|reuniao|compromisso)\b"),
    ("slack", 4, r"\b(slack)\b"),
    ("tiktok", 3, r"\b(tiktok)\b"),
    ("tiktok", 3, r"\b(meu|teu|ultimo) (video|post|postagem)\b"),
    ("hora", 4, r"\b(que horas|hora agora|que dia|data de hoje|dia da semana)\b"),
    ("identidade", 4, r"\b(seu nome|meu nome|quem e voce|quem sou eu|como voce se chama|quem te criou|se apresenta)\b"),
    ("memoria_listar", 4, r"\b(o que (voce )?aprendeu|suas licoes|o que sabe sobre mim|sua memoria|mostra a memoria)\b"),
    ("memoria_listar", 5, r"\bo que (voce )?(guardou|memorizou|anotou|registrou|lembra|gravou)\b"),
    ("memoria_listar", 5, r"\b(o que (tem|ta|esta) (na|nessa|na sua) memoria|minhas? (memorias|licoes)|meus lembretes|lista de lembretes)\b"),
    ("memoria_listar", 4, r"\b(lembra|recorda) (o que|do que|daquele|daquilo|daquela)\b"),
    ("lembrete", 7, r"\b(me )?(lembra|lembre|recorda|recorde|avisa|avise)\b.{0,14}\b(de|para|pra|quando|daqui)\b"),
    ("lembrete", 7, r"\b(nao deixa\w* eu esquecer|marca (um )?lembrete|poe um lembrete|cria um lembrete|me acorda)\b"),
    ("memoria_salvar", 4, r"\b(anota|anote|registra|registre|memoriza|nao esquec\w*|aprende que)\b"),
    ("memoria_salvar", 5, r"\b(pode|da pra|consegue|podia|poderia)\s+(memorizar|anotar|guardar|registrar|salvar|decorar)\b"),
    ("memoria_salvar", 5, r"\b(memoriza|memorize|memorizar|decora|decore|decorar|grave isso|registra isso|anota isso|aponta isso)\b"),
    ("memoria_salvar", 4, r"\b(guarda|guarde|salva|salve)\s+(isso|isto|que|ai|aqui|esse|essa|pra mim)\b"),
    ("memoria_salvar", 4, r"\b(guarda|guarde|salva|salve|poe|coloca)\b.{0,24}\b(na memoria|na cabeca|nas ideias|pra depois|para depois)\b"),
    ("memoria_salvar", 4, r"\b(lembra|lembre) (disso|desse|dessa|deste)\b|\btenha em mente\b"),
    ("busca", 2, r"\b(pesquisa|pesquisar|procura|procurar|busca|buscar|quanto custa|quanto ta|onde fica|onde compra|o que e|o que significa|quem foi|distancia|quanto tempo leva)\b"),
    ("busca", 2, r"\b(preco|valor|mais barato|mais em conta|promocao|desconto)\b"),
    ("busca", 3, r"\b(cotacao|quanto esta|preco do|valor do|quanto saiu)\b"),
)

_SOCIAL = r"^(oi|ola|e ai|fala ai|bom dia|boa tarde|boa noite|obrigado|valeu|tudo bem|como voce esta|beleza|tchau|ate mais|sim|nao|ok|blz|kkk+|haha+|entendi)[.!? ]*$"

_CORRECAO = r"\b(nao|errado|nao e isso|corrige|corrigindo|na verdade|quis dizer|me expressei mal|outra coisa)\b"

_REFERENCIA = r"^(e|e o|e a|e sobre|sobre|isso|isto|aquilo|aquele|aquela|ele|ela|e la|e dele|e dela|e agora|e depois|e amanha|e hoje)\b"

_ENTIDADES = (
    ("lugar", r"\b(?:em|de|no|na)\s+([a-z][a-z ]{2,28}?)(?:\s+(?:hoje|amanha|agora|essa semana))?$"),
    ("contexto", r"\b(?:sobre|a respeito de|do|da)\s+([a-z0-9][a-z0-9 ]{2,40})$"),
)

_FERRAMENTAS = ("clima", "noticia", "trade", "spotify", "tiktok",
                "github", "google", "slack", "hora", "identidade",
                "busca", "conversa", "clarificacao", "pausar_trade",
                "retomar_trade", "memoria_salvar", "memoria_listar",
                "lembrete", "pesquisa_local", "negacao")

# Acoes que nao podem nascer de frase negada.
_ACOES = ("memoria_salvar", "lembrete", "busca", "pesquisa_local",
          "pausar_trade", "retomar_trade", "spotify", "trade", "github",
          "google", "slack", "tiktok", "clima")

_FOTO = (r"\b(foto|imagem|retrato|selfie)\b.{0,20}\b(melhora|edita|muda|troca|apaga|tira)\b"
         r"|\b(melhora|edita|muda|troca|apaga|tira)\w*\b.{0,20}\b(foto|imagem|retrato)\b")

# O que responder quando o Danilo nega a acao. Curto e sem fingir.
_RESPOSTA_NEGACAO = {
    "memoria_salvar": "Certo, Danilo. Nao anotei nada.",
    "lembrete": "Certo, Danilo. Nao marquei lembrete.",
    "busca": "Certo, Danilo. Nao vou pesquisar isso.",
    "pesquisa_local": "Certo, Danilo. Nao vou pesquisar isso.",
    "pausar_trade": "Certo, Danilo. Nao mexi no trade; ele segue como estava.",
    "retomar_trade": "Certo, Danilo. Nao mexi no trade; ele segue como estava.",
    "trade": "Certo, Danilo. Nao toquei no trade.",
    "spotify": "Certo, Danilo. Nao mexi no Spotify.",
    "foto": "Certo, Danilo. Nao mexi na foto.",
    "clima": "Certo, Danilo. Nao vou olhar o clima agora.",
}


def _intencao_negada(pontos, texto):
    """Qual acao a negacao bloqueia (ou '' se nao ha acao na frase)."""
    if re.search(_FOTO, texto or ""):
        return "foto"
    for chave, nota in sorted(pontos.items(), key=lambda kv: -kv[1]):
        if chave in _ACOES and nota >= 2:
            return chave
    return ""


# ------------------------------------------------------------------
# Pesquisa/compra local por sentido (reprovacao do Danilo, 21/12)
# ------------------------------------------------------------------
# "Faz uma varredura pra mim de preco em Ipatinga de joalheria, onde
# divide mais vezes com menos juros" nao e clima, musica nem noticia:
# e pesquisa de preco local com criterio de compra. O sentido vem da
# COMBINACAO: acao de pesquisar + lugar + produto/servico + criterio.
# Uma palavra so, como "preco", nunca decide.

_LOCAL_ACAO = (r"\b(varredura|varrer|pesquis\w*|busc\w*|procur\w*|acha\w*"
               r"|encontr\w*|olhad\w*|consulta\w*|ver pra mim|ve pra mim"
               r"|me ve|me mostra|quanto custa|onde comprar|onde tem"
               r"|onde achar|melhor lugar)\b")

_LOCAL_COMPRA = r"\b(comprar|compro|compra|adquirir|sair mais em conta)\b"

_LOCAL_CRITERIO = (r"\bparcel\w*|\bvezes\b|\bjuros?\b|\bsem juros\b"
                   r"|\bmais barat\w*|\bmais em conta\b|\bmelhor preco\b"
                   r"|\bmelhor lugar\b|\bonde comprar\b|\bpromo\w*"
                   r"|\bdesconto\b|\bfinanciament\w*|\borcamento\b"
                   r"|\bquanto custa\b|\bpreco\b|\bvalor\b")

_LOCAL_PRODUTO = (r"\b(joalheria|alianca|ouro|prata|anel|brinco|relogio"
                  r"|celular|telefone|loja|mercado|farmacia|oficina|mecanica"
                  r"|restaurante|hotel|pizzaria|gas|material de construcao"
                  r"|peca|aparelho|movel|colchao|oculos|tenis|roupa|servico"
                  r"|pneu|bateria)\b")

_CIDADES_LOCAL = ("ipatinga", "timoteo", "caratinga", "governador valadares",
                  "valadares", "coronel fabriciano", "fabriciano", "ipaba",
                  "santana do paraiso", "bom jesus do galho", "pocrane",
                  "virginopolis", "sao paulo", "rio de janeiro",
                  "belo horizonte", "contagem", "betim", "uberlandia",
                  "juiz de fora", "montes claros")


def _local_lugar(n):
    """Cidade ou bairro dito na frase. Vazio quando nao ha lugar."""
    for cidade in _CIDADES_LOCAL:
        if re.search(r"\b" + re.escape(cidade) + r"\b", n):
            return cidade.title()
    m = re.search(r"\b(?:bairro|distrito)\s+([a-z][a-z ]{2,24})\b", n)
    if m:
        return m.group(1).strip().title()
    return ""


def _sentido_pesquisa_local(n):
    """Entidades do pedido de pesquisa/compra local, ou {}.

    Exige lugar + (acao de pesquisar ou compra) + (produto ou criterio).
    Sem isso, nao e pesquisa local: segue o caminho normal.
    """
    if not n:
        return {}
    lugar = _local_lugar(n)
    if not lugar:
        return {}
    if not (re.search(_LOCAL_ACAO, n) or re.search(_LOCAL_COMPRA, n)):
        return {}
    produtos, criterios = [], []
    for m in re.finditer(_LOCAL_PRODUTO, n):
        if m.group(0) not in produtos:
            produtos.append(m.group(0))
    for m in re.finditer(_LOCAL_CRITERIO, n):
        if m.group(0) not in criterios:
            criterios.append(m.group(0))
    if not produtos and not criterios:
        return {}
    termo = " ".join(produtos[:3])
    # "preco" ja vai na frente: nao repete no criterio
    extras = [c for c in criterios[:3] if c != "preco"]
    consulta = " ".join(x for x in ("preco", termo, "em " + lugar,
                                    " ".join(extras)) if x)
    return {"lugar": lugar, "produto": termo, "criterio": criterios,
            "consulta_pesquisa": re.sub(r"\s+", " ", consulta).strip()[:140]}


def consulta_pesquisa_local(ent, texto=""):
    """Consulta de busca do pedido local. Sempre devolve texto."""
    ent = ent if isinstance(ent, dict) else {}
    q = str(ent.get("consulta_pesquisa") or "").strip()
    if q:
        return q
    partes = ["preco", str(ent.get("produto") or ent.get("objeto") or "").strip(),
              ("em " + str(ent.get("lugar").strip())) if ent.get("lugar") else ""]
    q = " ".join(p for p in partes if p).strip()
    if len(q) > len("preco"):
        return q[:140]
    return (str(texto or ent.get("consulta") or "")).strip()[:140]


def _primeiras_frases(texto, limite=260):
    """Resumo falavel: limpa marcacao e corta em frase inteira."""
    t = re.sub(r"[#*`>_|]", " ", str(texto or ""))
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limite:
        return t
    corte = t[:limite]
    ponto = max(corte.rfind(". "), corte.rfind("; "), corte.rfind(" - "))
    if ponto > 80:
        corte = corte[:ponto + 1]
    else:
        espaco = corte.rfind(" ")
        corte = corte[:espaco] if espaco > 80 else corte
    return corte.strip(" ,;.-")


def resposta_pesquisa_local(ent, achados, fonte="busca web"):
    """Resposta curta, falavel e com fonte para pesquisa/compra local.

    Sem achado util devolve "" (quem chamou responde a verdade).
    """
    ent = ent if isinstance(ent, dict) else {}
    corpo = str(achados or "")
    m = re.search(r"FONTE\s*:\s*([^\n]+)", corpo, re.I)
    if m:
        nome = m.group(1).strip()[:80]
        corpo = corpo[:m.start()]
        if nome:
            fonte = nome
    resumo = _primeiras_frases(corpo, 250).rstrip(" ,;.-")
    if len(normalizar(resumo)) < 20:
        return ""
    lugar = str(ent.get("lugar") or "").strip()
    produto = str(ent.get("produto") or ent.get("objeto") or "").strip()
    onde = produto or "o que voce pediu"
    if lugar:
        onde += " em " + lugar
    # v87: variar o inicio de vez em quando (amigo no WhatsApp, nao
    # formulario). Mesma frase sempre cairia igual para o mesmo pedido.
    aberturas = ("Pesquisei", "Cotei", "Dei uma olhada e cotei")
    idx = int(hashlib.sha256(normalizar(onde).encode()).hexdigest(), 16) % 3
    inicio = ("Tudo bem? " if idx == 2 else "") + aberturas[idx]
    txt = "%s %s, Danilo. %s. Fonte: %s." % (inicio, onde, resumo, fonte)
    return re.sub(r"\s+", " ", txt).strip()

# Camada preferida por sentido: Groq = velocidade; Gemini = contexto
# longo/arquivo/foto; Claude = raciocinio, codigo e conferencia.
_CAMADA_POR_SENTIDO = {
    "hora": ("groq", "gemini", "claude"),
    "clima": ("groq", "gemini", "claude"),
    "trade": ("groq", "gemini", "claude"),
    "spotify": ("groq", "gemini", "claude"),
    "pausar_trade": ("groq", "gemini", "claude"),
    "retomar_trade": ("groq", "gemini", "claude"),
    "memoria_listar": ("groq", "gemini", "claude"),
    "memoria_salvar": ("groq", "gemini", "claude"),
    "lembrete": ("groq", "gemini", "claude"),
    "negacao": ("groq", "gemini", "claude"),
    "identidade": ("groq", "gemini", "claude"),
    "conversa": ("groq", "gemini", "claude"),
    "noticia": ("gemini", "claude", "groq"),
    "busca": ("gemini", "claude", "groq"),
    "pesquisa_local": ("gemini", "claude", "groq"),
    "clima_longo": ("gemini", "groq", "claude"),
    "tiktok": ("gemini", "groq", "claude"),
    "google": ("gemini", "claude", "groq"),
    "github": ("claude", "gemini", "groq"),
    "slack": ("claude", "gemini", "groq"),
    "codigo": ("claude", "gemini", "groq"),
    "conferencia": ("claude", "gemini", "groq"),
}


def escolher_camada(intencao, texto=""):
    """Ordem de cerebros pelo sentido. Nunca devolve lista vazia."""
    n = normalizar(texto)
    if re.search(r"\b(codigo|script|patch|revisa|conferi|confere|planeja|plano|arquitetura|teste)\b", n):
        return _CAMADA_POR_SENTIDO["codigo"]
    return _CAMADA_POR_SENTIDO.get(intencao, ("groq", "gemini", "claude"))


# ------------------------------------------------------------------
# Classificacao por sentido
# ------------------------------------------------------------------

def _pontuar(n):
    pontos = {}
    sinais = []
    for intencao, peso, padrao in _SINAIS:
        if re.search(padrao, n):
            pontos[intencao] = pontos.get(intencao, 0) + peso
            sinais.append(intencao)
    # pausar/retomar o trade ganha do status: a acao e o pedido
    if pontos.get("pausar_trade") or pontos.get("retomar_trade"):
        pontos.pop("trade", None)
    return pontos, sinais


def _extrair_entidades(texto, n):
    ent = {"data_offset": 0, "lugar": "", "objeto": "", "acao": "",
           "consulta": texto.strip(), "alvo": ""}
    if "depois de amanha" in n:
        ent["data_offset"] = 2
    elif "amanha" in n:
        ent["data_offset"] = 1
    if re.search(r"\b(meu nome|quem sou eu|danilo)\b", n):
        ent["alvo"] = "danilo"
    elif re.search(r"\b(seu nome|quem e voce|se apresenta|quem te criou)\b", n):
        ent["alvo"] = "zeus"
    m = re.search(r"\b(?:em|de|no|na)\s+(ipatinga|sao paulo|rio|belo horizonte|governador valadares|caratinga|timoteo)\b", n)
    if m:
        ent["lugar"] = m.group(1).title()
    m = re.search(r"\b(toca|tocar|poe|coloca)\s+(?:a\s+)?(?:musica\s+)?(.+)$", n)
    if m:
        ent["acao"] = "tocar"
        ent["objeto"] = m.group(2).strip()
    return ent


def classificar(texto, estado=None):
    """Devolve dict com intencao/confianca/entidades/plano.

    Ordem: licao salva -> correcao -> referencia -> sinais somados.
    Nunca levanta excecao.
    """
    bruto = texto if isinstance(texto, str) else ("" if texto is None else str(texto))
    n = corrigir_voz(bruto)
    est = estado if isinstance(estado, EstadoDialogo) else EstadoDialogo()
    base = {"intencao": "conversa", "confianca": 0.3, "entidades": {},
            "plano": [], "pergunta": "", "opcoes": [], "sinais": [],
            "correcao": False, "reusou_licao": False, "texto_normalizado": n}
    if not n:
        base["intencao"] = "clarificacao"
        base["confianca"] = 0.2
        base["pergunta"] = "Fala comigo, Danilo. O que voce quer agora?"
        return base

    # 0) polaridade pelo sentido, antes de qualquer acao ou licao
    pol = polaridade(bruto)
    base["polaridade"] = pol["sentido"]

    # 1) licao aprendida antes (depende menos de LLM com o tempo).
    # Frase negada nao reusa licao: o pedido e o contrario.
    licao = None if pol["negativa"] else licao_reusar(n, est.licoes)
    if licao:
        r = dict(base)
        r["intencao"] = licao.get("intencao") or "conversa"
        r["confianca"] = 0.97
        r["entidades"] = dict(licao.get("entidades") or {})
        r["reusou_licao"] = True
        r["sinais"] = ["licao:" + hashlib.sha256(n.encode()).hexdigest()[:8]]
        return r

    # 2) correcao no meio da conversa: o resto da frase e o novo assunto
    correcao = bool(re.search(_CORRECAO, n)) and est.topico
    alvo = n
    if correcao:
        m = re.search(r"\b(?:na verdade|quis dizer|corrige|corrigindo)[,: ]+(.+)$", n)
        alvo = (m.group(1) if m else n).strip()
        if not alvo:
            alvo = n

    # 3) referencia a assunto anterior: herda o topico
    herdou = False
    if re.search(_REFERENCIA, n) and est.topico and len(n.split()) <= 8:
        alvo = (est.topico + " " + alvo).strip()
        herdou = True

    pontos, sinais = _pontuar(alvo)
    # pesquisa/compra local pelo sentido: lugar + acao de pesquisar ou
    # compra + produto ou criterio. Vence clima/musica/noticia, mas a
    # polaridade continua barrando frase negada (abaixo).
    local_ent = _sentido_pesquisa_local(alvo)
    if local_ent:
        pontos = {"pesquisa_local": 8}
    # pedido de cotacao/preco/valor e fato pontual: busca com fonte,
    # nao manchete (senao "cotacao do dolar hoje" virava noticia).
    if re.search(r"\b(cotacao|preco|valor)\b", alvo) and pontos.get("busca"):
        pontos["busca"] += 2
        if pontos.get("noticia", 0) <= 3:
            pontos.pop("noticia", None)
    # contexto soma, nunca decide sozinho
    if herdou and est.topico in pontos:
        pontos[est.topico] += 3
    recente = normalizar(est.texto_recente())
    if est.topico:
        if est.topico == "clima" and re.search(r"\b(chuva|graus|quente|frio|sair)\b", n):
            pontos["clima"] = pontos.get("clima", 0) + 2
        if est.topico == "trade" and re.search(r"\b(dinheiro|quanto|falta|meta)\b", n):
            pontos["trade"] = pontos.get("trade", 0) + 2
    if re.search(_SOCIAL, n):
        pontos["conversa"] = pontos.get("conversa", 0) + 6
    if re.search(r"\b(manda|mandar|envia|enviar|posta|postar|escreve)\b", n) and re.search(r"\bslack\b", recente + " " + n):
        pontos["slack"] = pontos.get("slack", 0) + 3

    ent = _extrair_entidades(bruto, alvo)
    ent["consulta"] = (bruto or "").strip()
    if local_ent:
        ent.update(local_ent)
    if correcao:
        ent["consulta"] = bruto.strip()

    # 4) frase negada nao vira acao nem grava licao
    if pol["negativa"]:
        bloqueada = _intencao_negada(pontos, alvo)
        if bloqueada:
            r = dict(base)
            r.update(intencao="negacao", confianca=0.93, sinais=sinais,
                     entidades=dict(ent), correcao=correcao)
            r["entidades"]["negada"] = bloqueada
            r["entidades"]["polaridade"] = pol["sentido"]
            r["entidades"]["marcador"] = pol["marcador"]
            r["resposta_negacao"] = _RESPOSTA_NEGACAO.get(
                bloqueada, "Certo, Danilo. Nao fiz nada disso.")
            return r

    # pesquisa/compra local: resposta natural com fonte, nunca menu
    if local_ent and not pol["negativa"]:
        r = dict(base)
        r.update(intencao="pesquisa_local", confianca=0.9, sinais=sinais,
                 entidades=dict(ent), correcao=correcao,
                 plano=[{"ferramenta": "pesquisa_local",
                         "objetivo": local_ent["consulta_pesquisa"]}])
        return r

    # conversa social clara responde curto, sem LLM
    if pontos.get("conversa"):
        r = dict(base)
        r.update(intencao="conversa", confianca=0.9, sinais=sinais,
                 entidades=ent)
        return r

    ordenado = sorted(pontos.items(), key=lambda kv: -kv[1])
    if not ordenado:
        r = dict(base)
        r["pergunta"] = ("Danilo, isso e uma pergunta pra eu buscar agora "
                         "ou e um recado pra eu guardar?")
        r["opcoes"] = ["buscar agora", "guardar recado"]
        r["intencao"] = "clarificacao"
        return r

    melhor, nota = ordenado[0]
    segunda, nota2 = (ordenado[1] if len(ordenado) > 1 else ("", 0))
    if melhor not in _FERRAMENTAS:
        melhor, nota = "conversa", 0
    conf = min(0.95, 0.42 + 0.1 * nota)
    if nota2 and nota - nota2 <= 1 and melhor != segunda:
        conf = min(conf, 0.54)
    plano = []
    fortes = [k for k, v in ordenado if v >= 3 and k in _FERRAMENTAS
              and k not in ("conversa", "clarificacao")]
    if len(fortes) >= 2:
        # pedido composto: passos na ordem, sem o Danilo separar
        plano = [{"ferramenta": k, "objetivo": ""} for k in fortes[:3]]
        conf = max(conf, 0.86)
    if not plano and melhor not in ("clarificacao", "conversa"):
        plano = [{"ferramenta": melhor, "objetivo": ""}]

    r = dict(base)
    r.update(intencao=melhor, confianca=round(conf, 2), entidades=ent,
             plano=plano, sinais=sinais, correcao=correcao)
    if conf < 0.55 and melhor != "conversa":
        r["intencao"] = "clarificacao"
        r["pergunta"] = ("Danilo, isso e sobre o que a gente tava falando "
                         "(%s) ou e outra coisa?" % (est.topico or "o assunto"))
        r["opcoes"] = ["assunto anterior", "outra coisa"]
    return r


def para_v83(interp, texto=""):
    """Converte a classificacao para o formato que o servidor v83 usa."""
    if not isinstance(interp, dict):
        return None
    intencao = interp.get("intencao") or "conversa"
    if intencao == "negacao":
        # negacao nao e ferramenta: o chamador responde com resposta_negacao
        return None
    if intencao not in _FERRAMENTAS:
        return None
    ent = dict(interp.get("entidades") or {})
    ent.setdefault("consulta", (texto or ent.get("consulta") or "").strip())
    return {"intencao": intencao, "confianca": float(interp.get("confianca") or 0),
            "entidades": ent, "plano": interp.get("plano") or [],
            "pergunta": interp.get("pergunta") or "",
            "opcoes": interp.get("opcoes") or [],
            "resposta_conversa": interp.get("resposta_conversa") or "",
            "fonte_entendimento": VERSAO}


# ------------------------------------------------------------------
# Cerebros em camadas + fallback que nunca e generico
# ------------------------------------------------------------------

_GENERICOS = (
    "como posso ajudar", "poxa, meus servidores", "aham, to acompanhando",
    "aham, tô acompanhando", "desculpe, nao posso ajudar",
    "desculpe, não posso ajudar", "nao posso ajudar com isso",
)


def eh_generico(texto):
    """True para resposta vazia/chata/genérica que nao ensina nada."""
    t = normalizar(texto)
    if not t or len(t) < 3:
        return True
    return any(g in t for g in _GENERICOS)


def _erro_pt(nome, erro):
    return "%s falhou: %s" % (nome, str(erro)[:120] or "sem detalhe")


def responder_em_camadas(pedido, camadas=None, busca_fn=None,
                         local_fn=None, pergunta_fn=None, tentativas=2):
    """LLM -> LLM reserva -> entendimento local -> busca com fonte ->
    pergunta curta. Nunca devolve texto generico.

    camadas: lista de (nome, fn(prompt)->str). O chamador monta na
    ordem de `escolher_camada`.
    Devolve {resposta, camada, fonte, erros} (resposta sempre cheia).
    """
    erros = []
    pedido = str(pedido or "").strip()
    for nome, fn in (camadas or []):
        for tentativa in range(max(1, int(tentativas))):
            try:
                out = fn(pedido)
            except Exception as e:  # erro de provedor nao trava o chat
                erros.append(_erro_pt(nome, e))
                break
            if isinstance(out, (tuple, list)):
                out = out[0] if out else ""
            if isinstance(out, str) and not eh_generico(out):
                return {"resposta": out.strip(), "camada": nome,
                        "fonte": nome, "erros": erros}
            erros.append("%s devolveu resposta vazia/generica" % nome)
            if tentativa + 1 >= tentativas:
                break
    if local_fn is not None:
        try:
            local = local_fn(pedido)
        except Exception as e:
            erros.append(_erro_pt("entendimento local", e))
            local = None
        if isinstance(local, str) and not eh_generico(local):
            return {"resposta": local.strip(), "camada": "local",
                    "fonte": "local", "erros": erros}
    if busca_fn is not None:
        try:
            r = busca_fn(pedido)
        except Exception as e:
            erros.append(_erro_pt("busca", e))
            r = None
        texto, fonte = (r if isinstance(r, tuple) else (r, "busca"))
        if isinstance(texto, str) and not eh_generico(texto):
            return {"resposta": texto.strip(), "camada": "busca",
                    "fonte": fonte or "busca", "erros": erros}
    if pergunta_fn is not None:
        try:
            p = pergunta_fn(pedido)
        except Exception:
            p = ""
        if isinstance(p, str) and p.strip():
            return {"resposta": p.strip(), "camada": "pergunta",
                    "fonte": "clarificacao", "erros": erros}
    return {"resposta": ("Nao consegui responder isso agora, Danilo. "
                         "Me fala de outro jeito que eu resolvo."),
            "camada": "honesto", "fonte": "honesto", "erros": erros}


# ------------------------------------------------------------------
# Licoes (B2/R2 no chamador)
# ------------------------------------------------------------------

LICOES_CHAVE = "memoria/ensino/entendimento.json"


def _chave_licao(texto):
    return hashlib.sha256(corrigir_voz(texto).encode("utf-8")).hexdigest()[:24]


def licao_salvar(adaptador, texto, intencao, entidades=None, resposta="",
                 agora=None):
    """Salva e LE DE VOLTA. adaptador precisa de salvar(chave, obj) e
    ler(chave). Sem adaptador ou falha: False (nunca finge).
    Frase negada nao vira licao: o pedido foi o contrario."""
    if adaptador is None or not texto:
        return False
    if polaridade(texto)["negativa"]:
        return False
    chave = _chave_licao(texto)
    atual = licao_ler(adaptador) or {}
    itens = list(atual.get("licoes") or [])
    item = {"chave": chave, "texto": str(texto)[:200],
            "intencao": str(intencao or ""),
            "entidades": dict(entidades or {}),
            "resposta": str(resposta)[:240],
            "ts": int(agora or time.time())}
    itens = [x for x in itens if x.get("chave") != chave][-199:] + [item]
    try:
        if not adaptador.salvar(LICOES_CHAVE, {"licoes": itens, "versao": VERSAO}):
            return False
        lido = licao_ler(adaptador)
    except Exception:
        return False
    return bool(lido and any(x.get("chave") == chave for x in lido.get("licoes") or []))


def licao_ler(adaptador):
    if adaptador is None:
        return None
    try:
        dados = adaptador.ler(LICOES_CHAVE)
    except Exception:
        return None
    if isinstance(dados, dict) and isinstance(dados.get("licoes"), list):
        return dados
    return None


def _sim(a, b):
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def licao_reusar(texto, licoes):
    """Licao equivalente (>=0.75) e reusada sem o Danilo repetir."""
    n = corrigir_voz(texto)
    if not n or not isinstance(licoes, dict):
        return None
    for item in licoes.get("licoes") or []:
        alvo = corrigir_voz(item.get("texto") or "")
        if not alvo:
            continue
        if alvo == n or _sim(alvo, n) >= 0.75:
            return item
    return None


def carregar_licoes(adaptador):
    dados = licao_ler(adaptador)
    return dados or {"licoes": []}


# ------------------------------------------------------------------
# Ligacao no bot do Telegram (adaptadores injetados)
# ------------------------------------------------------------------
# O bot passa o proprio globals() uma vez. Este modulo NAO importa o
# bot: usa so o que existir la (b2, modelos, saldo). Assim a regra do
# sentido fica num arquivo so e o bot fica um gancho fino.
_G = {}
_ESTADOS = {}
_LICOES = {"ts": 0.0, "dados": {"licoes": []}}

# Mutacao de controle (pausar/retomar) NUNCA sai de interpretacao: sempre
# passa por confirmacao explicita do Danilo na mensagem seguinte.
_CONTROLE = ("pausar_trade", "retomar_trade")

_SIM = r"^(sim|s|confirmo|confirmado|pode|pode sim|manda|isso|claro|ok|beleza|vai|executa)[.!? ]*$"
_NAO = r"^(nao|n|nao quero|cancela|cancelar|deixa|para|espera|depois)[.!? ]*$"

ATALHOS = {
    "status trade": "trade", "relatorio": "relatorio",
    "estudos trade": "estudos", "ver estudos": "estudos",
    "estudo trade": "estudos", "licoes": "licoes",
    "licoes trade": "licoes",
}


def instalar(globais):
    """Liga o modulo ao bot atual. True quando o dicionario veio ok."""
    global _G
    _G = globais if isinstance(globais, dict) else {}
    return True


def _d(nome, padrao=None):
    return _G.get(nome, padrao)


class _MemoriaB2:
    """Adaptador de licao no B2 emprestado do bot."""

    def salvar(self, chave, obj):
        try:
            return bool(_d("b2_salvar")(chave, obj))
        except Exception:
            return False

    def ler(self, chave):
        try:
            return _d("b2_baixar")(chave, usar_cache=True)
        except Exception:
            return None


def estado_do_chat(chat_id):
    """Contexto recente por chat. O bot antes nao tinha nenhum."""
    chave = str(chat_id or "padrao")
    est = _ESTADOS.get(chave)
    if est is None:
        est = EstadoDialogo()
        _ESTADOS[chave] = est
    return est


def licoes_bot(forcar=False):
    agora = time.time()
    if not forcar and agora - _LICOES["ts"] < 120:
        return _LICOES["dados"]
    dados = carregar_licoes(_MemoriaB2())
    _LICOES["ts"] = agora
    _LICOES["dados"] = dados
    return dados


def _aprender_bot(texto, interp, resposta):
    """Guarda a licao e deixa pronta para reusar sem lembrete.
    Nunca grava de frase negada ("nao anote isso" nao vira licao)."""
    intencao = (interp or {}).get("intencao")
    # gate central de escrita (v87): so grava fato explicito do Danilo
    # (memoria_salvar/lembrete). Leitura nunca grava; exemplo vindo de
    # duvida resolvida pela LLM e gravado em zeus_interpretacao_llm.
    if intencao not in ("memoria_salvar", "lembrete"):
        return
    if (interp or {}).get("negada") or (interp or {}).get("entidades", {}).get("negada"):
        return
    if polaridade(texto)["negativa"]:
        return
    if licao_salvar(_MemoriaB2(), texto, intencao,
                    (interp or {}).get("entidades"), resposta or ""):
        _LICOES["ts"] = 0.0


def _clima_bot(ent):
    """Clima real na data pedida (Open-Meteo, sem chave)."""
    from urllib.parse import quote
    requests = _d("requests")
    cidade = str((ent or {}).get("lugar") or "Ipatinga").strip()
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search?name=" + quote(cidade)
            + "&count=1&language=pt&format=json", timeout=(4, 8)).json()
        local = (geo.get("results") or [None])[0]
        if not local:
            return "Nao achei %s, Danilo. Me fala a cidade de novo?" % cidade
        try:
            offset = int((ent or {}).get("data_offset") or 0)
        except Exception:
            offset = 0
        d = requests.get(
            "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
            "&timezone=America%%2FSao_Paulo&forecast_days=%d"
            % (local["latitude"], local["longitude"], offset + 1),
            timeout=(4, 8)).json().get("daily") or {}

        def _v(chave):
            serie = d.get(chave) or []
            return serie[offset] if offset < len(serie) else None

        tmax, tmin = _v("temperature_2m_max"), _v("temperature_2m_min")
        chuva = _v("precipitation_probability_max")
        rotulo = {0: "Hoje", 1: "Amanha", 2: "Depois de amanha"}.get(
            offset, "Daqui a %d dias" % offset)
        txt = "%s em %s: maxima de %s graus, minima de %s." % (
            rotulo, local.get("name") or cidade,
            round(tmax) if tmax is not None else "?",
            round(tmin) if tmin is not None else "?")
        if chuva is not None:
            txt += " Chance de chuva de %s por cento." % round(chuva)
        return txt
    except Exception as e:
        return ("Tentei ver o clima e a fonte nao respondeu agora (%s). "
                "Nao vou inventar." % str(e)[:80])


def acao_do_bot(intencao, ent, texto):
    """Executa a acao que o bot ja tem. None = deixa a camada LLM/web.

    Trava de polaridade: entidade negada nunca executa nada.
    """
    ent = ent or {}
    if ent.get("negada") or intencao == "negacao":
        return None
    if intencao == "hora":
        agora = _agora_bot()
        return "Agora sao %s de %s." % (agora.strftime("%H:%M"),
                                        agora.strftime("%d/%m/%Y"))
    if intencao == "clima":
        return _clima_bot(ent)
    if intencao == "identidade":
        if ent.get("alvo") == "danilo":
            return ("Voce e o Danilo, meu criador, de Ipatinga. Construo o "
                    "Zeus contigo.")
        return ("Sou o Zeus, Danilo. Teu agente criado por voce: guardo "
                "memoria, cuido do trade e executo o que voce manda.")
    if intencao == "trade":
        s = _d("consultar_saldo")()
        return ("Saldo %.2f e PnL %.2f na Demo agora." % (s["saldo"], s["pnl"])
                if s else "Nao consegui ler a Binance Demo agora; nada foi alterado.")
    # Controle de entradas: so executa depois de confirmacao explicita.
    # Nunca zera pausa_ate nem perdas_seguidas: essas travas sao da gestao
    # do bot, nao de uma frase classificada (revisao do Toqi, 21/12).
    if intencao == "pausar_trade":
        _G["_pausa_manual"] = True
        return ("Pausado. Nenhuma entrada nova; as posicoes abertas seguem "
                "com stop e alvo. Fala 'volta o trade' quando quiser.")
    if intencao == "retomar_trade":
        _G["_pausa_manual"] = False
        return "Voltei. Entradas liberadas, do mesmo jeito de antes."
    if intencao == "relatorio":
        return _d("montar_relatorio_de_hora_em_hora")()
    if intencao == "estudos":
        estudos = _d("buscar_estudos_trade_b2")("", limite=5, incluir_licoes=False)
        if not estudos:
            return "Ainda nao tem estudo salvo. O proximo ciclo grava e eu te mostro."
        return "Estudos salvos:\n" + "\n".join(
            "- %s: %s" % (e.get("topico", ""), e.get("resumo", "")[:140])
            for e in estudos)
    if intencao == "licoes":
        return "Diario de trades:\n" + (_d("resumo_licoes_para_prompt")()
                                       or "Ainda sem trade fechado avaliado.")
    if intencao == "memoria_salvar":
        salvo = False
        try:
            salvo = licao_salvar(_MemoriaB2(), texto, "memoria_salvar", ent, "")
        except Exception:
            salvo = False
        if not salvo:
            return ("Nao consegui gravar isso agora, Danilo. Nada foi perdido: "
                    "me fala de novo em um minuto que eu guardo.")
        _LICOES["ts"] = 0.0
        return "Anotado e lido de volta, Danilo. Vou lembrar sem voce repetir."
    if intencao == "lembrete":
        texto = str(ent.get("consulta") or "").strip()
        if licao_salvar(_MemoriaB2(), texto, "lembrete", ent, "lembrete"):
            _LICOES["ts"] = 0.0
            return ("Combinado, Danilo. Guardei o lembrete: %s. Te aviso quando "
                    "chegar a hora." % texto[:160])
        return ("Combinado, Danilo: %s. So nao consegui gravar agora, entao me "
                "lembra de novo daqui a pouco." % texto[:160])
    if intencao == "memoria_listar":
        licoes = (licoes_bot(forcar=True).get("licoes") or [])[-5:]
        if not licoes:
            return "Ainda nao tenho licao guardada. Me ensina uma e eu leio de volta."
        return "O que eu ja aprendi:\n" + "\n".join(
            "- %s -> %s" % (x.get("texto", "")[:60], x.get("intencao", ""))
            for x in licoes)
    if intencao == "pesquisa_local":
        return _pesquisa_local_bot(ent, texto)
    if intencao == "spotify":
        return ("No Telegram eu nao mexo no teu Spotify, Danilo. Abre o app "
                "que la eu toco, pulo faixa e ajusto o volume.")
    if intencao in ("github", "google", "slack", "tiktok"):
        return ("Essa acao eu executo no app pareado, Danilo. Aqui no Telegram "
                "eu leio, respondo e cuido do trade; a acao em %s fica no app."
                % {"github": "GitHub", "google": "email/agenda",
                   "slack": "Slack", "tiktok": "TikTok"}[intencao])
    return None


def camadas_do_bot(intencao, texto):
    """Cerebros em camadas: ordem pelo sentido, o que existe assume."""
    disponiveis = {
        "groq": lambda p: _d("chamar_groq")(p),
        "gemini": lambda p: _d("chamar_gemini")(p),
        "claude": lambda p: _d("chamar_claude")(p),
        "openrouter": lambda p: _d("chamar_openrouter")(p),
        "mistral": lambda p: _d("chamar_mistral")(p),
    }
    ordem = list(escolher_camada(intencao, texto))
    ordem += [n for n in ("openrouter", "mistral") if n not in ordem]
    return [(n, disponiveis[n]) for n in ordem if n in disponiveis]


def _contexto_bot(estado):
    linhas = []
    for t in (estado.ultimas(4) if estado else []):
        quem = "Danilo" if t.get("papel") == "user" else "Zeus"
        linhas.append("%s: %s" % (quem, str(t.get("texto") or "")[:160]))
    return "\n".join(linhas)


def _agora_bot():
    """Agora em Brasilia usando o datetime que o bot ja importa."""
    return _d("datetime").now(_d("timezone")(_d("timedelta")(hours=-3)))


def _prompt_bot(texto, estado):
    agora = _agora_bot()
    return (
        "Voce e o Zeus, agente do Danilo (Ipatinga/MG), criado por ele. "
        "Hoje e " + agora.strftime("%d/%m/%Y %H:%M") + ".\n"
        "Fala como amigo de verdade: curto, natural, 1 a 3 frases, sem lista, "
        "sem 'como posso ajudar', sem 'certamente', sem texto de manual.\n"
        "Resolve referencia pelo contexto. Correcao nova e a verdade atual. "
        "Nunca invente fato, numero ou fonte: se nao sabe, diz que vai olhar.\n"
        "Nao mexe em trade, kill-switch nem teto de 0,40%: isso nao muda por conversa.\n"
        "Contexto recente:\n" + (_contexto_bot(estado) or "(conversa nova)") +
        "\nFrase do Danilo: " + texto)


def _pesquisa_local_bot(ent, texto):
    """Busca web primeiro e responde curto, com fonte e opcoes.
    Sem achado: fala a verdade, sem menu e sem inventar preco."""
    consulta = consulta_pesquisa_local(ent, texto)
    try:
        achados = _d("buscar_web")(consulta)
    except Exception:
        achados = ""
    resp = resposta_pesquisa_local(ent, achados or "")
    if resp:
        return resp
    lugar = str((ent or {}).get("lugar") or "").strip() or "ai"
    return ("Procurei preco em %s, Danilo, e a fonte nao respondeu agora. "
            "Nao vou inventar valor. Me pergunta de novo em um minuto." % lugar)


def _busca_com_fonte(pedido):
    """Pesquisa com fonte citada. Sem fonte: vazio (nao inventa)."""
    try:
        ctx = _d("buscar_web")(pedido)
    except Exception:
        ctx = ""
    if not ctx or len(str(ctx).strip()) < 20:
        return ""
    return ("Pesquisei, Danilo. %s\n\nFonte: busca web (Tavily/DuckDuckGo)."
            % str(ctx).strip()[:1200])


def _pergunta_curta(interp):
    def _p(_pedido):
        return (interp or {}).get("pergunta") or (
            "Me fala so uma coisa, Danilo: isso e pergunta pra eu buscar "
            "agora ou recado pra eu guardar?")
    return _p


def _reservas_interpretacao():
    """Outros provedores como RESERVA, so se a NVIDIA falhar."""
    reservas = []
    if _ZI is None:
        return reservas
    for nome in ("chamar_gemini", "chamar_groq", "chamar_claude"):
        fn = _d(nome)
        if callable(fn):
            reservas.append(_ZI.reserva_texto(fn))
    return reservas


def _executar_interp_llm(dados, texto, estado):
    """Executa o que a LLM entendeu usando as acoes que ja existem."""
    dados = dados if isinstance(dados, dict) else {}
    intencao = str(dados.get("intencao") or "")
    ent = dict(dados.get("entidades") or {})
    ent.setdefault("consulta", texto)
    if intencao in _CONTROLE:
        estado.pendencia = intencao
        return ("Isso mexe no trade, Danilo. Confirma que eu %s? "
                "Responde sim ou nao." % ("pauso as entradas"
                                          if intencao == "pausar_trade"
                                          else "volto as entradas"))
    if intencao == "conversa":
        r = responder_em_camadas(
            _prompt_bot(texto, estado),
            camadas=camadas_do_bot("conversa", texto),
            pergunta_fn=lambda p: (_ZI.frase_pergunta(dados) if _ZI else ""))
        return r["resposta"]
    feito = acao_do_bot(intencao, ent, texto)
    if feito:
        return feito
    r = responder_em_camadas(
        _prompt_bot(texto, estado), camadas=camadas_do_bot(intencao, texto),
        busca_fn=_busca_com_fonte,
        pergunta_fn=lambda p: (_ZI.frase_pergunta(dados) if _ZI else ""))
    return r["resposta"]


def _resolver_clarificacao_bot(texto, estado, interp):
    """Sinais locais nao bastaram: pensa com a LLM em vez de dar menu.

    Ordem: exemplo do B2 -> NVIDIA -> reservas -> frase honesta.
    """
    if _ZI is None:
        return (interp or {}).get("pergunta") or (
            "Me fala um detalhe a mais, Danilo.")
    # v87b: cadeia NVIDIA -> proximas LLMs (env) -> busca na web.
    # `chamar_nvidia_estruturado` so existe quando alguem injeta (testes/
    # app); sem ele a cadeia usa as chaves do ambiente.
    _llm_prod = None
    _cb = _d("chamar_nvidia_estruturado")
    # Callback injetado so existe em teste/app; em producao nao ha adapter
    # arbitrario. Quando presente, segue o caminho explicito de teste.
    if callable(_cb):
        _llm_prod = _cb
    # v99: rota rapida local desligada na producao (mesma razao do app:
    # decidia antes da LLM e cortava a busca na web).
    r = _ZI.interpretar(
        texto, contexto=_contexto_bot(estado),
        llm=_llm_prod,
        reservas=_reservas_interpretacao(), memoria=_MemoriaB2(),
        canal="telegram", aprender_em=_MemoriaB2(),
        buscar=_d("buscar_web"), usar_roteador=False,
        permitir_callback_teste=(_llm_prod is not None))
    if not r.get("ok"):
        return _ZI.sem_llm()
    if r.get("resposta"):
        return r["resposta"]
    dados = r.get("dados") or {}
    # v90: validacao obrigatoria antes de decidir (pergunta se invalida)
    decidir = (getattr(_ZI, "decidir_validado", None) or _ZI.decidir)
    pol = decidir(dados)
    if pol["acao"] == "perguntar":
        return pol["frase"]
    if pol["acao"] == "confirmar":
        estado.confirmacao = dict(dados)
        return pol["frase"]
    return _executar_interp_llm(dados, texto, estado)


def responder(texto, chat_id=None):
    """Porta unica do chat do Telegram: sentido -> acao -> camadas."""
    t = (texto or "").strip()
    if not _G:
        return "Nao consegui carregar meu entendimento agora, Danilo. Me chama de novo em um minuto."
    if re.search(r"(?i)\b(versao|versão)\b", t):
        return ("Zeus %s no ar. Entendo pelo sentido, guardo contexto e "
                "executo as acoes que ja existem." % VERSAO)
    estado = estado_do_chat(chat_id)
    estado.licoes = licoes_bot()
    atalho = ATALHOS.get(normalizar(t))
    if atalho:
        feito = acao_do_bot(atalho, {}, t)
        if feito:
            estado.registrar("user", t, atalho)
            estado.registrar("assistant", feito, atalho)
            return feito
    # Confirmacao pendente de controle (pausar/retomar): decide aqui.
    pendente = estado.pendencia if estado.pendencia in _CONTROLE else ""
    if pendente:
        n = normalizar(t)
        if re.search(_SIM, n):
            estado.pendencia = ""
            feito = acao_do_bot(pendente, {}, t) or "Feito, Danilo."
            estado.registrar("user", t, pendente)
            estado.registrar("assistant", feito, pendente)
            return feito
        if re.search(_NAO, n):
            estado.pendencia = ""
            estado.registrar("user", t, "conversa")
            return "Deixei como estava, Danilo. Nada mudou."
        estado.registrar("user", t, pendente)
        return ("Ainda esperando seu ok, Danilo: %s. Responde sim ou nao."
                % ("pausar as entradas" if pendente == "pausar_trade"
                   else "voltar as entradas"))

    # v87: confirmacao curta da politica de confianca (frase duvidosa
    # resolvida pela LLM entre 0.5 e 0.85).
    conf_pend = getattr(estado, "confirmacao", None)
    if conf_pend:
        n = normalizar(t)
        if re.search(_SIM, n):
            estado.confirmacao = None
            dados = dict(conf_pend)
            resp = _executar_interp_llm(dados, t, estado)
            estado.registrar("user", t, dados.get("intencao"))
            estado.registrar("assistant", resp, dados.get("intencao"))
            return resp
        if re.search(_NAO, n):
            estado.confirmacao = None
            estado.registrar("user", t, "conversa")
            return "Deixei como estava, Danilo. Nada mudou."

    interp = classificar(t, estado)
    estado.registrar("user", t, interp.get("intencao"))
    intencao = interp.get("intencao")
    if intencao in _CONTROLE:
        # interpretar nao autoriza: pede confirmacao e nao toca no controle.
        estado.pendencia = intencao
        resp = ("Isso mexe no trade, Danilo. Confirma que eu %s? "
                "Responde sim ou nao." % ("pauso as entradas"
                                          if intencao == "pausar_trade"
                                          else "volto as entradas"))
        estado.registrar("assistant", resp, "clarificacao")
        return resp
    if intencao == "negacao":
        resp = (interp.get("resposta_negacao")
                or "Certo, Danilo. Nao fiz nada disso.")
    elif intencao == "clarificacao":
        resp = _resolver_clarificacao_bot(t, estado, interp)
    elif intencao == "conversa":
        r = responder_em_camadas(
            _prompt_bot(t, estado), camadas=camadas_do_bot("conversa", t),
            local_fn=lambda p: "", pergunta_fn=_pergunta_curta(interp))
        resp = r["resposta"]
    else:
        partes = []
        plano = interp.get("plano") or [{"ferramenta": intencao, "objetivo": ""}]
        for passo in plano[:3]:
            feito = acao_do_bot(passo.get("ferramenta"),
                                interp.get("entidades"), t)
            if feito and feito not in partes:
                partes.append(feito)
        if partes:
            resp = "\n".join(partes)
        else:
            r = responder_em_camadas(
                _prompt_bot(t, estado), camadas=camadas_do_bot(intencao, t),
                busca_fn=_busca_com_fonte, pergunta_fn=_pergunta_curta(interp))
            resp = r["resposta"]
    estado.registrar("assistant", resp, intencao)
    try:
        _aprender_bot(t, interp, resp)
    except Exception:
        pass
    return resp
