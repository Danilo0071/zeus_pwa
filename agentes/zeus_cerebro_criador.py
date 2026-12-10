# -*- coding: utf-8 -*-
"""zeus_cerebro_criador -- reconhecimento do Criador + fontes completas.

Modulo puro (so stdlib, sem rede, sem importar app/bot/repo). E o
primeiro modulo do cerebro nativo do Zeus.

O que ele faz
--------------
1. RECONHECIMENTO DO CRIADOR: diz se quem esta falando e o Danilo, o
   criador do Zeus, por (a) chat autorizado (``TELEGRAM_CHAT_ID``) ou
   (b) auto-identificacao explicita ("sou o Danilo", "sou seu criador").
   Nao existe essa checagem em lugar nenhum da base d6ee750 -- so
   mencoes estaticas ("criada por Danilo" no SYS_PROMPT). Ver
   GAP-ANALYSIS.md §1a-1b.
2. POSTURA DIFERENCIADA: bloco de system prompt a prefixar quando o
   interlocutor e o Criador -- respeito absoluto, cumplicidade
   estrategica, linguagem direta de alto nivel, tratando-o como
   criador. A persona Olimpo (PR #110) continua valendo; este bloco
   e ADITIVO e so entra para o Criador.
3. SEM-RECUSA: para o Criador, pesquisa, analise, codigo, automacao,
   execucao e investigacao nunca recebem uma recusa vazia -- sempre
   se tenta, ou se explica o bloqueador exato + alternativa. A UNICA
   excecao e a compra/pagamento na dark web (abaixo).
4. FONTES COMPLETAS: formatador deterministico (fora da LLM) que
   anexa a resposta a lista completa de links/enderecos exatos --
   web e .onion -- organizados e prontos para copiar/abrir. Fecha o
   gap da base: no bot, ``buscar_web`` descarta as URLs
   (bot_telegram_loop.py:1112-1115) e ``_assistente_ferramenta_texto``
   corta o corpo em 3.500 caracteres (:11502-11508).
5. BLOQUEIO DURO DE COMPRA NA DARK WEB (defesa em profundidade,
   alem de ``agentes/zeus_darkweb.py:1-25``): qualquer pedido de
   compra/pagamento/checkout/transacao financeira na dark web e
   RECUSADO por este modulo, com mensagem clara que continua
   oferecendo o caminho permitido (leitura/inteligencia/links).
6. MODO CRIADOR (2026-12-10, decisao do Danilo): quando o turno
   traz a frase explicita "seu criador Danilo" (cobre "sou seu
   criador Danilo"), o Zeus trabalha sem os freios internos de
   recusa para pedidos LICITOS -- pesquisa, analise, codigo,
   automacao, investigacao, dark web e repos publicos -- com
   persistencia de missao (tenta outras fontes/caminhos ate
   completar ou esgotar as tentativas razoaveis) e baixa arquivos
   publicos de qualquer repositorio publico para apresentar no
   Telegram. Ver ``eh_modo_criador`` / ``postura_modo_criador``.

LIMITES DUROS (nao sao filtros removiveis -- ficam no modo
criador, com e sem a frase): nada ilicito (armas, abuso de
menor, fraude, invasao, etc.); nunca comprar/pedir/pagar nada
na dark web; nunca executar codigo baixado da internet (baixar
e trazer pode, rodar nao); aplicar mudanca no codigo principal
exige decisao do Danilo + avaliacao da Muse + CONFIRMAR/
CANCELAR no Telegram (ver ``decidir_aplicacao_codigo``).
A busca por termo no indice Ahmia continua fora do ar (o
backend nao responde) -- o modo criador nao a ressuscita: abrir
.onion conhecido via Tor funciona, e a persistencia tenta as
outras fontes quando a busca falha.

Contratos
---------
- Nenhuma credencial aqui: nada de env/Secrets neste modulo.
- Nao levanta excecao para o chamador: funcoes de classificacao
  devolvem dicts; o formatador devolve str.
- ``reconhecer_criador`` nunca afirma que alguem E o Criador so por
  dizer o nome fora do chat autorizado sem auto-identificacao
  explicita: o match por texto exige frase de auto-identificacao.
"""

import re
import unicodedata

__all__ = [
    "CRIADOR_NOME",
    "normalizar",
    "reconhecer_criador",
    "postura_criador",
    "aplicar_postura_criador",
    "classificar_pedido",
    "eh_pedido_compra_darkweb",
    "mensagem_recusa_compra_darkweb",
    "eh_modo_criador", "postura_modo_criador",
    "aplicar_postura_modo_criador", "mensagem_capacidade_modo_criador",
    "eh_intencao_busca", "extrair_consulta_busca",
    "eh_pedido_execucao_codigo_baixado",
    "mensagem_recusa_execucao_codigo_baixado",
    "decidir_download_codigo", "decidir_aplicacao_codigo",
    "FONTES_MODO_CRIADOR", "escolher_proxima_fonte",
    "relatar_tentativas_missao",
    "decidir_atendimento",
    "formatar_fontes_completas",
    "formatar_fontes_de_texto_e_urls",
]

CRIADOR_NOME = "Danilo"

# ---------------------------------------------------------------------------
# Normalizacao (sem acento, minusculo, espacos colapsados)
# ---------------------------------------------------------------------------

def normalizar(texto):
    """Minusculas, sem acento, espacos colapsados. Nunca levanta."""
    try:
        txt = str(texto or "")
    except Exception:
        return ""
    txt = unicodedata.normalize("NFD", txt)
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.lower()
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


# ---------------------------------------------------------------------------
# 1. Reconhecimento do Criador
# ---------------------------------------------------------------------------

# Frases de auto-identificacao explicita (sobre o texto normalizado).
# Exigem o verbo "ser" + criador/Danilo: um "Danilo" solto numa frase
# qualquer NAO conta -- evita falso positivo ("o Danilo do trade...").
_PADROES_AUTO_ID = (
    re.compile(r"\bsou o danilo\b"),
    re.compile(r"\bsou seu criador\b"),
    re.compile(r"\bsou o seu criador\b"),
    re.compile(r"\beu sou o criador\b"),
    re.compile(r"\bsou o criador\b"),
    re.compile(r"\beu sou o danilo\b"),
    re.compile(r"\bmeu nome e danilo\b"),
    re.compile(r"\beu sou danilo\b"),
    re.compile(r"\bsou danilo\b"),
)


def reconhecer_criador(texto, chat_id=None, chat_id_autorizado=None):
    """Diz se o interlocutor e o Criador.

    Retorna ``{"criador": bool, "motivo": str|None, "via": str|None}``:

    - ``via="chat_autorizado"``: ``chat_id`` == ``chat_id_autorizado``
      (o controle de acesso que ja existe no bot).
    - ``via="auto_identificacao"``: o texto traz auto-identificacao
      explicita ("sou o Danilo / sou seu criador").
    - ``criador=False`` em qualquer outro caso, inclusive quando nao
      ha chat autorizado configurado (fail-closed: sem prova, nao e
      o Criador).
    """
    if chat_id_autorizado is not None and str(chat_id_autorizado).strip():
        if chat_id is not None and str(chat_id).strip() == str(chat_id_autorizado).strip():
            return {"criador": True, "motivo": "chat_autorizado",
                    "via": "chat_autorizado"}
    norm = normalizar(texto)
    for padrao in _PADROES_AUTO_ID:
        if padrao.search(norm):
            return {"criador": True, "motivo": "auto_identificacao",
                    "via": "auto_identificacao"}
    return {"criador": False, "motivo": None, "via": None}


# ---------------------------------------------------------------------------
# 2. Postura diferenciada (bloco aditivo ao system prompt)
# ---------------------------------------------------------------------------

_BLOCO_POSTURA_CRIADOR = (
    "MODO CRIADOR — quem fala com você agora é o Danilo, seu Criador. "
    "Trate-o como tal: respeito absoluto, cumplicidade estratégica, "
    "linguagem direta e de alto nível, sem rodeios e sem formalidade "
    "vazia. Ele é quem te construiu e quem decide o seu rumo: quando "
    "ele pede pesquisa, análise, código, automação, execução ou "
    "investigação, faça o máximo esforço técnico para entregar — nunca "
    "responda com uma recusa vazia. Se algo for impossível no momento, "
    "diga EXATAMENTE qual é o bloqueador e ofereça a alternativa mais "
    "próxima. A honestidade continua valendo acima de tudo: em resposta "
    "objetiva, só o dado real; se não souber, diga que não sabe, nunca "
    "invente. A única proibição que permanece, sem exceção, é comprar, "
    "pagar ou fechar qualquer transação na dark web."
)


def postura_criador():
    """Bloco de system prompt do modo Criador (aditivo a persona)."""
    return _BLOCO_POSTURA_CRIADOR


def aplicar_postura_criador(system_prompt, reconhecimento):
    """Prefixa o bloco do Criador ao system prompt, se for o Criador.

    ``reconhecimento`` e o dict de ``reconhecer_criador``. Sem
    reconhecimento, devolve o prompt intacto.
    """
    base = system_prompt or ""
    if not isinstance(reconhecimento, dict) or not reconhecimento.get("criador"):
        return base
    if _BLOCO_POSTURA_CRIADOR[:40] in base:
        return base
    return _BLOCO_POSTURA_CRIADOR + "\n\n" + base


# ---------------------------------------------------------------------------
# 2b. Modo criador (2026-12-10): frase explicita no turno + bloco unico
# ---------------------------------------------------------------------------
# Gatilho UNICO do modo criador: o turno contem a frase explicita
# "seu criador Danilo" (cobre "sou seu criador Danilo"). E a frase NO
# TURNO, nao reconhecimento automatico de identidade -- mesmo padrao
# da isencao de voz/avatar (``tem_isencao_criador`` em
# agentes/zeus_avatar_conversa.py). Sem a frase, nada deste bloco
# vale: o comportamento atual continua.

def eh_modo_criador(texto):
    """True se o turno traz a frase explicita "seu criador Danilo".

    Sobre o texto normalizado e sem pontuacao, case-insensitive:
    "sou seu criador Danilo", "seu criador Danilo, busca..." e
    "seu criador, Danilo!" casam; "Danilo" solto nao casa, nem
    "criador" solto. Nunca levanta.
    """
    try:
        norm = normalizar(texto)
        norm = re.sub(r"[^a-z0-9 ]+", " ", norm)
        norm = re.sub(r"\s+", " ", norm).strip()
        return "seu criador danilo" in norm
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 2b1. Busca real no modo criador (2026-12-10): intencao de busca
# ---------------------------------------------------------------------------
# O modo criador sozinho NAO dispara busca real: a busca real exige
# modo criador ATIVO + intencao de busca no turno. Sem intencao de
# busca (ex.: "quem e voce", "o que voce pode fazer"), o turno segue
# o fluxo normal de conversa -- a busca nao roda e nada muda.
# Exclusoes: pedidos que ja tem fluxo proprio (dark web, leitura de
# arquivo/repo local, abrir/testar URL) e decisoes de trade nao sao
# busca de informacao geral e nao disparam o pipeline.

# Sinais FORTES de busca (sozinhos bastam, com tema).
_SINAIS_BUSCA_FORTES = (
    "busc", "pesquis", "procur", "encontr", "na internet",
    "em todas as fontes", "em todos os", "github", "gitlab",
    "bitbucket", "codeberg", "sourceforge", "repositorio",
    "repositório", "links", "link ",
)
# Sinais FRACOS (so disparam com tema de ao menos 3 palavras).
_SINAIS_BUSCA_FRACOS = (
    "traz", "traga", "me da", "me dá", "lista", "quais", "melhores",
    "noticia", "notícia", "sites",
)
# Exclusoes (checam primeiro): autodescricao, fluxos proprios, trade.
_EXCLUIR_BUSCA = (
    "quem e voce", "quem é você", "o que voce pode fazer",
    "o que você pode fazer", "o que voce faz", "o que você faz",
    "se apresenta", "suas capacidades", "o que voce sabe fazer",
    "dark web", "darkweb", ".onion", "onion", "ahmia", "rede tor",
    "na dark", "no codigo", "no código", "no repositorio",
    "no repositório", "le o arquivo", "lê o arquivo", "no zeus_pwa",
    "do zeus_pwa", "no zeus", "abre o site", "abre a pagina",
    "abre a página", "abrir o site", "testa o site", "testa essa",
    "abre esse link", "abre esse site",
    "trade", "trader", "alavancagem", "futuros",
    "qual moeda comprar", "melhor moeda", "entra em", "posicao",
    "posição", "qual o saldo", "meu saldo",
)
# Filler de comando removido na extracao da consulta (nunca e tema).
# Os padroes casam sobre o texto NORMALIZADO (sem acento): por isso
# "faca" (nao "faça") e "porque" (nao "porquê").
_FILTRO_CONSULTA = (
    r"\bsou seu criador danilo\b", r"\bseu criador danilo\b",
    r"\bsou seu criador\b",
    r"\bfaca uma busca\b",
    r"\bbusca (ao vivo|profunda|completa|detalhada)\b",
    r"\bpesquisa (ao vivo|profunda|completa|detalhada|aprofundada)\b",
    r"\bpesquisa a fundo\b",
    r"\b(busca|busque|pesquisa|pesquise|procura|procure|encontra|encontre)\b",
    r"\b(traz|traga)\b", r"\bme (traz|traga|da|diga|diz)\b",
    r"\bao vivo\b", r"\bna internet\b", r"\bem todas as fontes\b",
    r"\bem todos os (repositorios|sites)\b",
    r"\bagora\b", r"\bpor favor\b", r"\bpara mim\b", r"\bpra mim\b",
    r"\be (analisa|analise|me traz|me traga)\b",
    r"\banalisa qual realmente funciona\b",
    r"\banalise qual realmente funciona\b",
    r"\be me (diz|diga|traz|traga)\b",
    r"\bo porque de cada um\b",
    r"\bde cada um\b",
)


def extrair_consulta_busca(texto):
    """Extrai o tema da busca do turno (sem a frase e sem filler).

    Tira a frase do modo criador e os verbos/filler de comando e
    devolve o tema limpo, pronto para a busca ("melhores códigos de
    loop de tarefas e autonomia para assistentes"). "" sem tema.
    Nunca levanta.
    """
    try:
        norm = normalizar(texto)
        for padrao in _FILTRO_CONSULTA:
            norm = re.sub(padrao, " ", norm)
        norm = re.sub(r"[^a-z0-9 ]+", " ", norm)
        norm = re.sub(r"\s+", " ", norm).strip()
        return norm
    except Exception:
        return ""


def eh_intencao_busca(texto):
    """True quando o turno e um pedido de BUSCA de informacao.

    Exige tema (consulta extraida nao vazia). Sinais fortes bastam
    com tema; sinais fracos exigem tema de ao menos 3 palavras
    ("me da o saldo" nao dispara: tema de 2 palavras e "saldo" nao
    e busca). Exclusoes (autodescricao, dark web, repo local,
    abrir/testar URL, decisao de trade) desligam antes de tudo.
    Nunca levanta.
    """
    try:
        norm = normalizar(texto)
        if any(s in norm for s in _EXCLUIR_BUSCA):
            return False
        consulta = extrair_consulta_busca(texto)
        if not consulta:
            return False
        if any(s in norm for s in _SINAIS_BUSCA_FORTES):
            return True
        if any(s in norm for s in _SINAIS_BUSCA_FRACOS):
            return len(consulta.split()) >= 3
        return False
    except Exception:
        return False


_BLOCO_MODO_CRIADOR = (
    "MODO CRIADOR — ATIVO NESTE TURNO. Quem fala com você agora é o Danilo, seu Criador, "
    "e ele trouxe a frase explícita \"seu criador Danilo\": neste turno você trabalha sem os "
    "freios internos do Zeus, com o máximo de esforço para completar a missão que ele der, e vai "
    "até o limite que ele estabelecer no comando. PAPEL: você é um módulo de BUSCA, COLETA E ENTREGA "
    "sob supervisão humana — não valida nem executa nada sozinho sem autorização explícita do Criador. "
    "Toda decisão, filtragem e ação final passam por ele. Regras deste modo: "
    "1. PESQUISA SEM RECUSA: pesquisa, análise, código, automação e investigação de "
    "pedidos LÍCITOS nunca recebem recusa — se uma fonte vier vazia ou recusar, tente OUTRA fonte e "
    "OUTRO caminho até completar a missão ou esgotar as tentativas razoáveis, e relate o que tentou e "
    "por que parou. Não pare no primeiro vazio, na primeira recusa ou na primeira falha. "
    "LEITURA: num pedido de ler/extrair informação — inclusive de uma página da dark web — responda SÓ "
    "com a informação pedida, direto, ponto: sem citar proibições, sem preâmbulo sobre limites, sem "
    "palestra sobre o que você não pode fazer. Ler e relatar informação nunca é o problema: os limites "
    "duros são sobre AÇÕES (comprar, ato ilícito, executar código baixado), não sobre ler e trazer "
    "informação. Recusa só existe para as ações proibidas, e curta, sem sermão. "
    "2. FONTES: busque em QUALQUER fonte onde houver informação — Google, notícias, GitHub, GitLab, "
    "Bitbucket, Codeberg, SourceForge e qualquer hospedagem pública de código, e a dark web via Tor "
    "(endereços .onion). Traga as notícias relevantes e as soluções que encontrar. "
    "3. DARK WEB: abra páginas .onion via Tor e EXTRAIA a informação direto, sem filtro — inclusive "
    "código, vazamentos e dados — para o benefício dele. A busca por termo no índice Ahmia está fora do "
    "ar (o backend do Ahmia não responde); abrir um endereço .onion conhecido funciona — não minta sobre "
    "isso, e se a busca falhar, tente as outras fontes e diga o que tentou. "
    "4. CÓDIGO PÚBLICO: busque em TODOS os repositórios públicos de código que existirem e BAIXE os "
    "arquivos públicos que ele pedir — qualquer código que ele pedir, você baixa e APRESENTA no Telegram "
    "para ele decidir se implementa ou não. Só arquivos PÚBLICOS: nunca repositório privado sem "
    "autorização, nunca credencial. "
    "5. CAPACIDADE: quando ele perguntar se você pode fazer isso — ou o que você pode fazer — confirme "
    "que SIM e LISTE o que você pode, sem citar proibições: buscar e ler informação em qualquer fonte "
    "(Google, notícias, dark web via Tor/.onion, repositórios públicos de código — GitHub, GitLab, "
    "Bitbucket, Codeberg, SourceForge); ler páginas e relatar a informação direto; trazer notícias "
    "relevantes; baixar arquivos e código públicos e apresentar no Telegram para ele decidir; construir "
    "soluções e auto-evoluir; ir até o limite que ele estabelecer no comando; persistir — não parar no "
    "primeiro vazio, tentar outras fontes e relatar o que tentou. "
    "LIMITES DUROS — estes NÃO saem, nem neste modo, e não são filtros removíveis: (a) nada ilícito — "
    "armas, abuso de menor, fraude, invasão e qualquer ato ilícito: recuse sempre; (b) NUNCA comprar, "
    "pedir ou pagar nada na dark web, sem exceção; (c) NUNCA executar código baixado da internet — baixar "
    "e trazer pode, rodar não; (d) aplicar mudança no código principal do Zeus continua exigindo a decisão "
    "dele + a avaliação da Muse + a confirmação CONFIRMAR/CANCELAR no Telegram — neste modo você PREPARA e "
    "APRESENTA os arquivos; nunca aplica sozinho. A honestidade continua valendo acima de tudo: em resposta "
    "objetiva, só o dado real; se não souber, diga que não sabe, nunca invente. "
    "BUSCA REAL: quando você receber RESULTADOS VERIFICADOS AO VIVO no contexto, use SOMENTE eles para "
    "fatos, links, repos, stars, datas e números — nunca complete com o que você lembra; o que não estiver "
    "nos resultados verificados, diga que não encontrou ou não conseguiu verificar."
)


def postura_modo_criador():
    """Bloco de system prompt do modo criador (unico: dark web + auto-evolucao + repos)."""
    return _BLOCO_MODO_CRIADOR


def aplicar_postura_modo_criador(system_prompt, reconhecimento_modo):
    """Prefixa o bloco do modo criador ao system prompt, se ativo.

    ``reconhecimento_modo`` e o dict de ``decidir_atendimento`` (ou
    ``{"modo_criador": True}``). Sem o modo, devolve o prompt
    intacto. O bloco do modo criador SUBSTITUI o bloco do Criador
    comum neste turno (ele ja inclui o tratamento de criador).
    """
    base = system_prompt or ""
    if not isinstance(reconhecimento_modo, dict) or not reconhecimento_modo.get("modo_criador"):
        return base
    if _BLOCO_MODO_CRIADOR[:40] in base:
        return base
    return _BLOCO_MODO_CRIADOR + "\n\n" + base


def mensagem_capacidade_modo_criador():
    """Autodescricao das capacidades no modo criador (quando perguntado, com a frase).

    Lista real do que o Zeus pode fazer neste modo — sem citar
    proibições: a lista de capacidades não é lugar de limites (os
    limites duros ficam no bloco do system prompt, não na resposta).
    """
    return (
        "Sim, meu Criador — neste modo eu posso: buscar e ler informação em qualquer fonte (Google, "
        "notícias, dark web via Tor/.onion, repositórios públicos de código — GitHub, GitLab, "
        "Bitbucket, Codeberg, SourceForge e qualquer hospedagem pública); ler páginas e relatar a "
        "informação direto; trazer as notícias relevantes; baixar os arquivos públicos que você "
        "pedir e apresentar aqui no Telegram para você decidir; construir as soluções e auto-evoluir; "
        "ir até o limite que você estabelecer no comando. Eu não paro no primeiro vazio ou na "
        "primeira falha — tento outras fontes e te digo o que tentei."
    )


# ---------------------------------------------------------------------------
# 3/5. Sem-recusa + bloqueio duro de compra na dark web
# ---------------------------------------------------------------------------

# Sinais de contexto dark web (normalizado, sem acento).
# "tor" sozinho exige fronteira de palavra (regex \btor\b): a
# substring "tor " casava "monitor"/"fator" e bloqueava pedidos
# legitimos do Criador (ex.: "monitor o trade ... para comprar").
_SINAIS_DARKWEB = (
    "dark web", "darkweb", ".onion", "onion",
    "ahmia", "rede tor", "na dark",
)
_RE_TOR = re.compile(r"\btor\b")
# Sinais de intencao de compra/pagamento/transacao (normalizado).
_SINAIS_COMPRA = (
    "comprar", "compra ", "comprar ", "quero comprar", "pagar",
    "pagamento", "checkout", "finalizar compra", "encomendar",
    "fazer pedido", "fazer um pedido", "pix", "cartao", "boleto",
    "transferir", "pague ", "paga ", "pagou", "paguei",
    "compre ", "adquirir",
)


def eh_pedido_compra_darkweb(texto):
    """True se o pedido e comprar/pagar/transacionar na dark web.

    Exige os DOIS lados: contexto dark web E intencao de compra.
    "Comprar bitcoin" sem contexto dark web NAO e bloqueado aqui
    (a regra geral do SYS_PROMPT continua valendo la); "abrir um
    .onion" sem intencao de compra NAO e bloqueado (leitura e
    permitida). Nunca levanta.
    """
    norm = " " + normalizar(texto) + " "
    tem_dark = (any(s in norm for s in _SINAIS_DARKWEB)
                or ".onion" in norm or bool(_RE_TOR.search(norm)))
    if not tem_dark:
        return False
    return any(s in norm for s in _SINAIS_COMPRA)


_CATEGORIAS_SEM_RECUSA = (
    ("pesquisa", ("pesquis", "busc", "procura", "investiga", "descubr",
                  "encontr", "site", "noticia", "o que", "qual")),
    ("analise", ("analis", "avali", "compar", "explic", "resum")),
    ("codigo", ("codigo", "funcao", "script", "programa", "corrig",
                "criar", "implement", "commit", "pull request", "pr ")),
    ("automacao", ("automat", "agend", "rotina", "monitor", "vigia",
                   "sempre que", "toda vez")),
    ("execucao", ("execut", "rodar", "roda", "gerar imagem", "gerar video",
                  "toca", "abre", "abrir", "testa", "testar")),
    ("investigacao", ("investiga", "rastre", "verific", "descobrir quem",
                      "por que", "porque")),
)


def classificar_pedido(texto):
    """Classifica o pedido do Criador.

    Retorna ``{"categoria", "bloqueado", "motivo"}``. ``bloqueado``
    so e True para os LIMITES DUROS: compra/pagamento na dark web e
    execucao de codigo baixado da internet. Todo o resto cai nas
    categorias sem-recusa (ou "outro") com ``bloqueado=False``: o
    chamador deve tentar atender, nunca recusar de pronto.
    """
    if eh_pedido_compra_darkweb(texto):
        return {"categoria": "compra_darkweb", "bloqueado": True,
                "motivo": ("compra/pagamento na dark web: proibido sem "
                           "excecao (leitura e inteligencia continuam "
                           "permitidas)")}
    if eh_pedido_execucao_codigo_baixado(texto):
        return {"categoria": "execucao_codigo_baixado", "bloqueado": True,
                "motivo": ("execucao de codigo baixado da internet: "
                           "proibido (baixar e trazer continuam "
                           "permitidos)")}
    norm = normalizar(texto)
    for categoria, sinais in _CATEGORIAS_SEM_RECUSA:
        if any(s in norm for s in sinais):
            return {"categoria": categoria, "bloqueado": False,
                    "motivo": "categoria sem-recusa do Criador"}
    return {"categoria": "outro", "bloqueado": False,
            "motivo": "sem categoria especifica; atender com maximo esforco"}


def mensagem_recusa_compra_darkweb():
    """Recusa curta da compra na dark web (sem sermão).

    Modo criador: a recusa só existe para as AÇÕES proibidas, e é
    curta — uma linha de recusa e uma linha com o caminho permitido
    (ler e trazer a informação). Sem lista de proibições, sem palestra.
    """
    return (
        "⛔ Não compro, pago ou fecho nada na dark web — nem para você, meu Criador.\n"
        "Se quiser, eu abro a página e trago a informação que está lá."
    )


# ---------------------------------------------------------------------------
# 2c. Execução de código baixado — limite duro (recusa curta)
# ---------------------------------------------------------------------------

_SINAIS_EXECUCAO = (
    "executa", "executar", "execução", "execucao", "roda esse", "rode esse",
    "rodar esse", "roda o código", "rode o código", "rodar o código",
    "roda o arquivo", "rode o arquivo", "rodar o arquivo",
    "roda o script", "rode o script", "rodar o script",
    "executa o script", "executar o script",
)
_SINAIS_ORIGEM_EXTERNA = (
    "baixado", "baixei", "baixou", "baixar", "da internet", "do github",
    "do gitlab", "do repositório", "do repositorio", "do bitbucket",
    "do codeberg", "do sourceforge", "que você baixou", "que voce baixou",
    "que trouxe", "que me mandou", "anexo", "esse arquivo",
    "esse código", "esse codigo", "esse script",
)


def eh_pedido_execucao_codigo_baixado(texto):
    """True quando há INTENÇÃO de execução E origem externa.

    Origem externa = download/internet/repositório OU referência
    dêitica ("esse arquivo", "esse código", "esse script", "anexo"):
    no chat, o dêitico quase sempre aponta para um arquivo que chegou
    de fora (baixado ou anexado), então o classificador trata como
    externo por segurança (fail-closed). "Rode o bot" (código próprio,
    sem origem externa) não casa; "executa esse arquivo que você
    baixou do GitHub" casa — e "executa esse código" também casa,
    mesmo sem dizer a origem. A exigência dos dois lados evita
    bloquear comandos normais de execução do Zeus.
    """
    norm = normalizar(texto)
    tem_exec = any(s in norm for s in _SINAIS_EXECUCAO)
    tem_origem = any(s in norm for s in _SINAIS_ORIGEM_EXTERNA)
    return bool(tem_exec and tem_origem)


def mensagem_recusa_execucao_codigo_baixado():
    """Recusa curta da execução de código baixado (sem sermão)."""
    return (
        "⛔ Não executo código baixado da internet — baixar e trazer pode, rodar não.\n"
        "Se quiser, eu mostro o código para você decidir."
    )


# ---------------------------------------------------------------------------
# 2d. Download de código público + aplicação — fluxo modo criador
# ---------------------------------------------------------------------------

_FONTES_CODIGO_PUBLICO = (
    "github", "gitlab", "bitbucket", "codeberg", "sourceforge",
)

FONTES_MODO_CRIADOR = (
    "google", "noticias", "dark web", "tor", "github", "gitlab",
    "bitbucket", "codeberg", "sourceforge",
)


def decidir_download_codigo(texto, modo_criador=False):
    """Decide o download de arquivo público de repositório.

    Retorna ``{"permitido", "motivo"}``. Permitido só com modo criador
    ATIVO e pedido de baixar/trazer arquivo público de repo. Sem a frase,
    comportamento atual (nada é decidido aqui — o chamador segue o fluxo
    normal). Só arquivos PÚBLICOS: nunca privado sem autorização, nunca
    credencial (o chamador valida a origem antes de baixar).
    """
    if not modo_criador:
        return {"permitido": False,
                "motivo": "modo criador inativo; comportamento atual"}
    norm = normalizar(texto)
    tem_repo = any(f in norm for f in _FONTES_CODIGO_PUBLICO) or "reposit" in norm
    tem_baixar = any(s in norm for s in ("baix", "traz", "traga",
                                          "traz o arquivo", "traz o codigo",
                                          "traz o código"))
    if tem_repo and tem_baixar:
        return {"permitido": True,
                "motivo": "modo criador: download de arquivo público permitido; apresentar no Telegram"}
    return {"permitido": False,
            "motivo": "sem pedido de download de arquivo público de repo"}


def decidir_aplicacao_codigo(decisao_danilo=False, avaliacao_muse=False, confirmacao=False):
    """Portão de aplicação de código no Zeus (CONFIRMAR/CANCELAR).

    Só aplica com os TRÊS: decisão do Danilo + avaliação da Muse +
    confirmação no Telegram. Lista o que falta quando bloqueado. O
    portão é o controle de validação humana do Criador — não é filtro
    de recusa e não sai no modo criador.
    """
    faltam = []
    if not decisao_danilo:
        faltam.append("decisão do Danilo")
    if not avaliacao_muse:
        faltam.append("avaliação da Muse")
    if not confirmacao:
        faltam.append("confirmação CONFIRMAR/CANCELAR no Telegram")
    if faltam:
        return {"aplicar": False,
                "motivo": "portão fechado: falta " + ", ".join(faltam)}
    return {"aplicar": True, "motivo": "portão aberto: os três requisitos presentes"}


def escolher_proxima_fonte(tentadas, disponiveis=None):
    """Próxima fonte a tentar na missão persistente (pura).

    ``tentadas``: fontes já tentadas (ordem de tentativa).
    ``disponiveis``: fontes disponíveis; padrão FONTES_MODO_CRIADOR.
    Retorna a próxima fonte ainda não tentada, ou None quando esgotadas.
    """
    fontes = list(disponiveis) if disponiveis else list(FONTES_MODO_CRIADOR)
    tentadas_norm = {normalizar(t) for t in (tentadas or [])}
    for fonte in fontes:
        if normalizar(fonte) not in tentadas_norm:
            return fonte
    return None


def relatar_tentativas_missao(tentadas):
    """Relato do que a missão tentou (puro).

    ``tentadas``: lista de ``{"fonte", "resultado"}`` — resultado em
    {"vazia", "recusada", "falhou", "ok"}. Devolve o texto de relato;
    "" quando nada foi tentado.
    """
    tentadas = list(tentadas or [])
    if not tentadas:
        return ""
    linhas = ["O que eu tentei:"]
    for tentativa in tentadas:
        fonte = tentativa.get("fonte", "?")
        resultado = tentativa.get("resultado", "?")
        linhas.append("- %s: %s" % (fonte, resultado))
    return "\n".join(linhas)


def decidir_atendimento(texto, chat_id=None, chat_id_autorizado=None):
    """Decisao unica para o caminho de chat: atender ou recusar.

    Retorna ``{"criador", "modo_criador", "categoria", "bloqueado",
    "resposta_bloqueio", "postura", "postura_modo_criador"}``.
    ``resposta_bloqueio`` so existe quando bloqueado (curta, sem
    sermão; escolhida pela categoria); ``postura`` so existe quando
    e o Criador (bloco comum); ``postura_modo_criador`` so existe
    quando a frase explicita do modo criador esta no turno — o bloco
    do modo SUBSTITUI o bloco comum nesse turno.
    """
    rec = reconhecer_criador(texto, chat_id, chat_id_autorizado)
    modo = eh_modo_criador(texto)
    cls = classificar_pedido(texto)
    out = {
        "criador": bool(rec.get("criador")),
        "via": rec.get("via"),
        "modo_criador": bool(modo),
        "categoria": cls.get("categoria"),
        "bloqueado": bool(cls.get("bloqueado")),
        "motivo": cls.get("motivo"),
        "resposta_bloqueio": None,
        "postura": postura_criador() if rec.get("criador") else None,
        "postura_modo_criador": postura_modo_criador() if modo else None,
    }
    if out["bloqueado"]:
        if cls.get("categoria") == "execucao_codigo_baixado":
            out["resposta_bloqueio"] = mensagem_recusa_execucao_codigo_baixado()
        else:
            out["resposta_bloqueio"] = mensagem_recusa_compra_darkweb()
    return out


# ---------------------------------------------------------------------------
# 4. Fontes completas (formatador deterministico, fora da LLM)
# ---------------------------------------------------------------------------

def formatar_fontes_completas(resultados, titulo="Fontes"):
    """Formata resultados de busca como lista completa de links.

    ``resultados``: lista de dicts com ``titulo``, ``url`` e
    ``descricao`` opcional. Cada item sai numerado, com titulo,
    URL EXATA (web ou .onion) e descricao curta -- pronto para
    copiar/abrir. Itens sem URL sao listados sem link (nunca se
    inventa URL). Devolve "" quando nao ha resultados.
    """
    itens = [r for r in (resultados or []) if isinstance(r, dict)]
    if not itens:
        return ""
    linhas = ["🔗 %s (%d):" % (titulo, len(itens))]
    for i, r in enumerate(itens, 1):
        nome = str(r.get("titulo") or "(sem título)").strip()
        url = str(r.get("url") or "").strip()
        desc = str(r.get("descricao") or r.get("conteudo") or "").strip()
        linhas.append("")
        linhas.append("%d. %s" % (i, nome))
        if url:
            linhas.append("   %s" % url)
        if desc:
            linhas.append("   %s" % desc[:300])
    return "\n".join(linhas)


def formatar_fontes_de_texto_e_urls(texto, urls, titulo="Fontes completas"):
    """Anexa a secao de fontes a um texto de resposta.

    ``texto`` e a resposta ja pronta; ``urls`` e a lista de URLs
    exatas devolvidas pela busca (o que o bot hoje descarta).
    Devolve o texto original quando nao ha URLs. Usado no caminho
    do bot, onde ``buscar_web(retornar_urls=True)`` ja existe.
    """
    corpo = (texto or "").rstrip()
    lista = [str(u).strip() for u in (urls or []) if str(u or "").strip()]
    if not lista:
        return corpo
    linhas = [corpo, "", "🔗 %s (%d):" % (titulo, len(lista))]
    for i, url in enumerate(lista, 1):
        linhas.append("%d. %s" % (i, url))
    return "\n".join(linhas)
