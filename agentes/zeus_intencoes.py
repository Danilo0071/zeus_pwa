"""Deteccao de intencao em linguagem natural (pt-BR) para o chatbot Zeus.

Este modulo APENAS detecta a intencao de uma frase do usuario e extrai o
argumento. Ele nao executa nenhuma acao, nao importa nada do ``app.py`` nem
de outros modulos do Zeus e usa somente a biblioteca padrao (``re`` e
``unicodedata``).

Uso::

    from zeus_intencoes import detectar_intencao

    detectar_intencao("busca bitcoin na dark web")
    # {"intencao": "darkweb_buscar", "argumento": "bitcoin",
    #  "confianca": 0.95, "comando": "zeus darkweb bitcoin"}

    detectar_intencao("o que e dark web?")
    # None  (pergunta sobre o tema: conversa normal, sem acao)

O retorno de :func:`detectar_intencao` e ``None`` (sem intencao de acao) ou
um dicionario com as chaves ``intencao``, ``argumento``, ``confianca`` (0..1)
e ``comando`` (o comando canonico ``"zeus ..."`` equivalente, ou ``None``
quando nao ha argumento claro -- nesse caso o integrador resolve, por
exemplo pedindo o termo ou usando a ultima resposta).

Ordem de checagem (importante):

1. perguntas SOBRE o tema -- bloqueiam (ex.: "o que e dark web?");
   noticias SOBRE a dark web tambem bloqueiam a busca dentro dela
   (ex.: "busca as principais noticias na dark web" -> None: o termo
   e so fluff de noticia, e a pergunta vai para a busca na web);
2. frases condicionais -- "se eu pedir pra ..." (perguntas sobre o que o
   Zeus faz, nao pedidos de acao imediatos);
3. perguntas sobre a CAPACIDADE da dark web ("voce consegue acessar...?");
4. acoes: abrir ``.onion``, buscar na dark web, GitHub (capacidade,
   ler arquivo, buscar no codigo, listar arquivos), testar se um site
   carrega, abrir pagina na web, estudar, aprender (memoria), evoluir
   (editar codigo), resumo, versao simples, propostas, ajuda, lembretes,
   gastos (anotar/consultar: "anota R$ 45 no mercado",
   "quanto gastei essa semana?"),
   notas (consultar: "o que eu guardei hoje?",
   "o que eu tinha anotado sobre X?" — a captura e autonoma,
   sem palavra magica, e nao passa pelo detector),
   alertas de preco (só leitura de preco: "me avisa quando o bitcoin
   passar de 100 mil"), Spotify (tocar, playlist -- inclusive a playlist privada do usuario por
   nome --, musicas curtidas, album/CD, pausar, continuar, proxima,
   anterior, volume, o que esta tocando), trader (saldo, posicoes, trades, resultados /
   ganhos / perdas / historico, regras, motivos, resumo -- SO LEITURA:
   o estado real do trader; pedidos de compra/venda sao recusados com
   ``trader_ordem_recusada``).

Um pedido de acao claro sempre vence uma mencao casual ao tema.

GitHub (intencoes ``github_*``): o repositorio padrao do Zeus e
``Danilo0071/zeus_pwa``. O argumento das intencoes de leitura,
busca e listagem e sempre ``"dono/repo|resto"`` -- ``resto`` e o
caminho do arquivo (``github_ler``), o termo (``github_buscar``)
ou o prefixo de pasta, vazio para a raiz (``github_listar``).
O texto normalizado e minusculo, entao caminhos chegam em
minusculas (ex.: ``readme.md``): o integrador tenta o caminho
exato e, se o GitHub responder 404, tenta ``README.md``.
"""

from __future__ import annotations

import re
import sys
import unicodedata

__all__ = ["normalizar", "detectar_intencao"]


# ---------------------------------------------------------------------------
# Normalizacao
# ---------------------------------------------------------------------------

_CARACTERES_URL = set("./:-_")


def normalizar(texto):
    """Normaliza uma frase: minusculas, sem acentos, espacos colapsados.

    A pontuacao vira espaco (inclusive nas bordas); os caracteres uteis em
    URLs (``.`` ``/`` ``:`` ``-`` ``_``) sao preservados para nao quebrar
    enderecos ``.onion``.

    Exemplo:
        >>> normalizar("Busca ISSO na Dark Web!")
        'busca isso na dark web'
    """
    if texto is None:
        return ""
    texto = str(texto).lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = "".join(
        c if (c.isalnum() or c in _CARACTERES_URL or c.isspace()) else " "
        for c in texto
    )
    texto = re.sub(r"\s+", " ", texto).strip()
    texto = texto.strip("!?,;:()[]{}\"'")
    texto = texto.rstrip(".")
    return texto.strip()


# ---------------------------------------------------------------------------
# Constantes e padroes
# ---------------------------------------------------------------------------

# Mencao a dark web / deep web / rede Tor / .onion. O "darkweb" exige
# comeco de palavra: "zeus_darkweb" (nome de arquivo) nao e mencao.
_DARKWEB = r"(?:dark\s*web|deep\s*web|(?<![a-z0-9_])darkweb|dark\s*net|rede\s*tor|\.onion\b)"

# Mencao ao GitHub / repositorio.
_GITHUB = r"(?:github|repositorios?|repos?\b)"

# Repositorio padrao do Zeus (o proprio repo do projeto).
_REPO_PADRAO_OWNER = "Danilo0071"
_REPO_PADRAO_NOME = "zeus_pwa"
_URL_REPO_PADRAO = "https://github.com/Danilo0071/zeus_pwa"

# Verbos de leitura/abertura de arquivo.
_VERBOS_LER = r"\b(?:le|leia|ler|mostra|mostre|abre|abrir|ver|veja|tem)\b"

# Verbos de busca no codigo.
_VERBOS_BUSCAR_CODIGO = (
    r"\b(?:busca|buscar|busque|pesquisa|pesquisar|procura|procurar)\b"
)

_VERBOS_BUSCA = (
    r"\b(?:buscar|busca|busque|pesquisar|pesquisa|pesquise|procurar|procura|"
    r"procure|achar|acha|ache|encontrar|encontra|encontre|mostrar|mostra|"
    r"mostre|listar|lista|liste)\b"
)

_VERBOS_EDITAR = (
    r"\b(?:editar|edita|edite|mudar|muda|mude|corrigir|corrige|corrija|"
    r"melhorar|melhora|melhore|arrumar|arruma|arrume|consertar|conserta|"
    r"conserte)\b"
)

# Alvo de codigo: sem ele, o verbo de edicao nao roteia
# (ex.: "melhora esse texto" -> None).
_ALVOS_CODIGO = r"\b(?:codigo|app|bot|programa|arquivo|zeus|script|sistema|funcao)\b"

# Termos anaforicos / vagos demais para serem argumento: o integrador
# resolve pelo contexto (ultima resposta, ultimo tema).
_ANAFORICOS = {
    "isso", "isto", "aquilo", "esse", "essa", "esses", "essas",
    "este", "esta", "isso ai", "esse negocio", "essa coisa",
}

# Palavras que sozinhas nao sao termo valido.
_TERMO_INVALIDO = _ANAFORICOS | {
    "a", "o", "e", "de", "do", "da", "em", "na", "no", "pra", "por",
    "mim", "ai",
}

# Descricao de edicao trivial demais para virar argumento.
_DESCRICAO_TRIVIAL = {"ai", "isso", "isto", "por favor", "pra mim", "isso ai", "tudo"}

# Perguntas SOBRE um tema (bloqueiam o roteamento: sao conversa normal).
_BLOQUEADORES = [
    r"\bo que e\b",
    r"\bo que sao\b",
    r"\bo que significa\b",
    r"\bcomo funciona\b",
    r"\bcomo funcionam\b",
    r"\bo que voce acha\b",
    r"\bvoce sabe o que e\b",
    r"\bvoce sabe o que sao\b",
    r"\bme explica o que e\b",
    r"\bme explica a\b",
    r"\bme explica o\b",
    r"\bme explique\b",
    r"\bvoce lembra\b",
]

_RESUMO_PADROES = [
    r"\bresume\b",
    r"\bfaz(er)? um resumo\b",
    r"\bfaca um resumo\b",
    r"\bcria um resumo\b",
    r"\bme (?:da|de|faz) um resumo\b",
    r"\bresumo\b",
]

_VERSAO_SIMPLES_PADROES = [
    r"\bversao simples\b",
    r"\bexplica\b.{0,25}\bde forma (?:mais )?simples\b",
    r"\bexplica mais simples\b",
    r"\bde um jeito mais simples\b",
    r"\bde forma (?:mais )?simples\b",
    r"\bsimplifica\b",
    r"\b(?:explica|fala|diz|escreve) mais simples\b",
]

_PROPOSTAS_PADROES = [
    r"\btem (?:alguma )?proposta",
    r"\btem propostas\b",
    r"\bmostr[ae] (?:as )?propostas\b",
    r"\bpropostas pendentes\b",
    r"\balguma proposta de evolucao\b",
    r"\bver (?:as )?propostas\b",
    r"\bquais (?:as )?propostas\b",
    r"\blista (?:as )?propostas\b",
]

# Pendencias: o que ficou aberto aguardando o Danilo (candidatos de
# aprendizado, propostas de evolucao e perguntas sem resposta).
# "propostas pendentes" NAO casa aqui: _PROPOSTAS_PADROES e checado
# antes (ver detectar_intencao) e fica com "propostas". "o que e
# pendente?" tambem nao casa: e pergunta SOBRE o tema e os
# bloqueadores devolvem None antes. "o que ta aberto" e do trader
# (posicoes): o padrao do trader exige "ta/esta aberto", e "ficou
# aberto" nao casa la.
_PENDENCIAS_PADROES = [
    r"\bo que (ficou|esta|ta|tem|ha) (de )?pendente",
    r"\bo que (ficou|esta) aberto",
    r"\bo que eu tenho pendente",
    r"\bo que tem de pendente",
    r"\btem alguma pendencia",
    r"\btem pendencia",
    r"\bficou alguma pendencia",
    r"\bficou algo pendente",
    r"\balguma pendencia\b",
    r"\bmostr[ae] (?:as )?(?:minhas )?pendencias\b",
    r"\blista (?:as )?(?:minhas )?pendencias\b",
    r"\bquais (?:as )?(?:minhas )?pendencias\b",
    r"\bminhas pendencias\b",
    r"\bpendencias\b",
]

_AJUDA_PADROES = [
    r"\bme ajuda\b",
    r"\bme ajude\b",
    r"\bo que voce (?:sabe|pode) fazer\b",
    r"\bo que voce faz\b",
    r"\bquais sao (?:seus|os) comandos\b",
    r"\bme mostra os comandos\b",
    r"\bcomo voce funciona\b",
    r"\bcomo funciona voce\b",
    r"\bquais sao (?:suas|as suas) funcoes\b",
]


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------

def _resultado(intencao, argumento, comando, confianca):
    """Monta o dicionario de retorno padrao."""
    return {
        "intencao": intencao,
        "argumento": argumento,
        "confianca": confianca,
        "comando": comando,
    }


def _casa(padroes, texto):
    """True se algum dos padroes (regex) casa com o texto."""
    return any(re.search(p, texto) for p in padroes)


def _tem_darkweb(texto):
    return re.search(_DARKWEB, texto) is not None


def _eh_pergunta_sobre_tema(texto):
    """Pergunta SOBRE um tema, nao pedido de acao.

    Ex.: "o que e dark web?", "como funciona o aprendizado de maquina?",
    "voce sabe o que e memoria?". Devolve True -> conversa normal (None).
    """
    return _casa(_BLOQUEADORES, texto)


def _limpar_termo(termo):
    """Limpa um termo buscado extraido da frase.

    Remove mencoes a dark web que sobraram, preposicoes/artigos no inicio
    ("por", "sobre", "alguma coisa sobre", ...) e complementos no fim
    ("pra mim", "por favor"). Devolve None se nao sobrar termo claro.
    """
    termo = (termo or "").strip()
    termo = re.sub(_DARKWEB, "", termo)
    termo = re.sub(r"\.onion\b", "", termo)
    termo = re.sub(r"\s+", " ", termo).strip()
    termo = re.sub(r"\s*(pra mim|por favor|por gentileza|ai)\s*$", "", termo).strip()
    while True:
        novo = re.sub(
            r"^(por|para|pra|sobre|de|em|na|no|a|o|um|uma|os|as|alguma|coisa|algo|mim)\s+",
            "",
            termo,
        )
        if novo == termo:
            break
        termo = novo
    termo = termo.strip()
    if not termo or termo in _TERMO_INVALIDO:
        return None
    return termo


def _limpar_tema(tema):
    """Limpa um tema de estudo ("o mercado de acoes" -> "mercado de acoes")."""
    tema = (tema or "").strip()
    tema = re.sub(r"\s+", " ", tema)
    while True:
        novo = re.sub(r"^(o|a|os|as|um|uma)\s+", "", tema)
        if novo == tema:
            break
        tema = novo
    tema = re.sub(r"\s*(pra mim|por favor|por gentileza)\s*$", "", tema).strip()
    if not tema or tema in _TERMO_INVALIDO:
        return None
    return tema


# Palavras de pedido de NOTICIAS / novidades SOBRE um tema (nao busca
# dentro da dark web): "as principais noticias", "novidades", "o que
# esta acontecendo", "noticias de hoje". Sozinhas, nao formam um termo
# de busca na dark web: a pergunta vai para a conversa normal (que usa
# a busca na web, rapida), nunca para o indice Ahmia (fora do ar).
# Espelho em bot_telegram_loop.py (_ASSISTENTE_PALAVRAS_NOTICIA_SOBRE):
# manter os dois iguais.
_PALAVRAS_NOTICIA_SOBRE = {
    "noticia", "noticias", "novidade", "novidades", "manchete", "manchetes",
    "principais", "ultimas", "ultima", "recentes", "recente",
    "acontecendo", "acontece", "rolando", "resumo", "hoje", "agora",
}

# Palavras que nao contam como conteudo de um termo (artigos,
# preposicoes e ligacoes): ignoradas ao decidir se o termo e so noticia.
_PALAVRAS_VAZIAS_TERMO = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "sobre",
    "em", "na", "no", "nas", "nos", "que", "e",
}


def _termo_e_so_noticia(termo):
    """True se o termo extraido e so 'fluff' de noticias/sobre o tema.

    Ex.: "principais noticias", "novidades", "noticias de hoje" ->
    True (pergunta SOBRE a dark web: vai para a busca na web).
    "bitcoin", "noticias sobre bitcoin" -> False (ha termo concreto:
    busca DENTRO da dark web). None -> False ("busca isso na dark web"
    continua pedindo o termo, como antes).
    """
    if not termo:
        return False
    _palavras = [p for p in re.split(r"\s+", termo.strip())
                 if p not in _PALAVRAS_VAZIAS_TERMO]
    return bool(_palavras) and all(p in _PALAVRAS_NOTICIA_SOBRE for p in _palavras)


# ---------------------------------------------------------------------------
# Deteccao por intencao
# ---------------------------------------------------------------------------

def _detectar_condicional(texto):
    """Frases "se eu pedir pra ..." sao perguntas sobre o que o Zeus faz.

    Nao sao pedidos de acao imediatos: nao ha termo nem descricao para
    executar, entao o argumento e o comando ficam None e o integrador
    responde explicando a capacidade.
    """
    if not re.search(r"\bse eu pedir\b", texto):
        return None
    if _tem_darkweb(texto):
        return _resultado("darkweb_capacidade", None, None, 0.7)
    if re.search(_GITHUB, texto):
        return _resultado("github_capacidade", None, None, 0.7)
    if re.search(r"\baprender\b|\baprende\b|\baprenda\b", texto):
        return _resultado("aprender_memoria", None, None, 0.7)
    if re.search(r"\b(trade|trader|saldo|posic|regras? aprendidas|binance)\b", texto):
        return _resultado("trader_capacidade", None, None, 0.7)
    if re.search(_VERBOS_EDITAR, texto) and re.search(_ALVOS_CODIGO, texto):
        return _resultado("evoluir", None, None, 0.7)
    if re.search(r"\bresum", texto):
        return _resultado("resumo", None, None, 0.7)
    if re.search(r"\bsimplific|\bversao simples\b|\bmais simples\b", texto):
        return _resultado("versao_simples", None, "zeus versao simples", 0.7)
    return None


def _extrair_termo_busca(texto):
    """Extrai o termo de uma busca na dark web, ou None se nao houver termo.

    Estrategias, nesta ordem:
    1. verbo + termo + "na dark web" ("busca bitcoin na dark web");
    2. "na dark web" + termo ("pesquisa na dark web por drogas");
    3. verbo + resto da frase ("busca bitcoin, dark web").
    """
    if re.search(r"\bo que tem\b", texto):
        # "o que tem na dark web?" / "mostra o que tem na dark web"
        return None
    m = re.search(
        _VERBOS_BUSCA + r"\s+(?:por\s+|sobre\s+|de\s+)?(.+?)\s+na\s+" + _DARKWEB,
        texto,
    )
    if m:
        return _limpar_termo(m.group(1))
    m = re.search(r"na\s+" + _DARKWEB + r"\s+(?:por\s+|sobre\s+|de\s+)?(.+)", texto)
    if m and re.search(_VERBOS_BUSCA, texto):
        return _limpar_termo(m.group(1))
    m = re.search(_VERBOS_BUSCA + r"\s+(?:por\s+|sobre\s+|de\s+)?(.+)", texto)
    if m:
        return _limpar_termo(m.group(1))
    return None


def _detectar_capacidade(texto):
    """Pergunta sobre a CAPACIDADE de acessar a dark web (nao e busca)."""
    if not _tem_darkweb(texto):
        return None
    if re.search(
        r"\bvoce (?:consegue (?:acessar|entrar|usar|navegar)|tem acesso|"
        r"acessa|entra na|conhece|e capaz de acessar|pode acessar)\b",
        texto,
    ):
        return _resultado("darkweb_capacidade", None, None, 0.9)
    # "da pra buscar...?" / "tem como...?" / "e possivel buscar...?":
    # so e capacidade quando nao ha termo claro para buscar.
    if re.search(r"\be possivel (?:acessar|entrar|usar|buscar|pesquisar|procurar)\b", texto):
        if _extrair_termo_busca(texto) is None:
            return _resultado("darkweb_capacidade", None, None, 0.85)
    if re.search(r"\b(?:da (?:pra|para)|tem como)\b", texto):
        if _extrair_termo_busca(texto) is None:
            return _resultado("darkweb_capacidade", None, None, 0.85)
    return None


def _detectar_abrir(texto):
    """URL .onion presente na frase -> abrir."""
    m = re.search(r"((?:https?://)?[a-z0-9][a-z0-9\-]*\.onion(?:/[^\s]*)?)", texto)
    if not m:
        return None
    url = m.group(1)
    if not url.startswith("http"):
        url = "http://" + url
    return _resultado("darkweb_abrir", url, "zeus darkweb abrir " + url, 0.95)


def _detectar_busca_darkweb(texto, modo_criador=False):
    """Busca na dark web: mencao a dark web + verbo de busca.

    So dispara para busca DENTRO da dark web com termo concreto
    ("busca bitcoin na dark web"). Pedido de noticias SOBRE a dark web
    ("busca as principais noticias na dark web", "pesquisa novidades
    na dark web") NAO e busca dentro dela: o termo e so fluff de
    noticia, entao devolve None e a frase segue para a conversa normal
    (busca na web, rapida) em vez de travar ~2 min no indice Ahmia,
    que esta fora do ar. MODO CRIADOR: com a frase no turno, o desvio
    de noticias NAO acontece — a busca dentro da dark web roda direto.
    """
    if not _tem_darkweb(texto):
        return None
    if not re.search(_VERBOS_BUSCA, texto) and not re.search(r"\bo que tem\b", texto):
        return None
    termo = _extrair_termo_busca(texto)
    if termo is not None and _termo_e_so_noticia(termo) and not modo_criador:
        return None
    if termo is None:
        return _resultado("darkweb_buscar", None, None, 0.85)
    return _resultado("darkweb_buscar", termo, "zeus darkweb " + termo, 0.95)


# ---------------------------------------------------------------------------
# GitHub (ler arquivo, buscar no codigo, listar arquivos) e navegador
# ---------------------------------------------------------------------------

def _extrair_repo(texto):
    """(owner, repo) de um link github.com na frase, ou o repo padrao.

    O texto normalizado e minusculo: o repo padrao volta com a
    caixa original (Danilo0071/zeus_pwa); outro repo volta como
    aparece (a API do GitHub aceita dono/repo sem diferenciar
    maiusculas e minusculas).
    """
    m = re.search(r"github\.com/([a-z0-9_.\-]+)/([a-z0-9_.\-]+)", texto)
    if m:
        _owner, _repo = m.group(1), m.group(2)
        if _owner == "danilo0071" and _repo == "zeus_pwa":
            return _REPO_PADRAO_OWNER, _REPO_PADRAO_NOME
        return _owner, _repo
    return _REPO_PADRAO_OWNER, _REPO_PADRAO_NOME


def _repo_arg(owner, repo, resto):
    """Argumento padrao das intencoes github_*: "dono/repo|resto"."""
    return "%s/%s|%s" % (owner, repo, resto or "")


def _limpar_termo_github(termo):
    """Limpa um termo de busca no codigo (sem tirar "dark web": aqui
    "darkweb" pode ser o proprio termo buscado no codigo)."""
    termo = (termo or "").strip()
    termo = re.sub(r"\s+", " ", termo).strip()
    termo = re.sub(r"\s*(pra mim|por favor|por gentileza|ai)\s*$", "", termo).strip()
    while True:
        novo = re.sub(
            r"^(por|para|pra|sobre|de|em|na|no|a|o|um|uma|os|as)\s+",
            "",
            termo,
        )
        if novo == termo:
            break
        termo = novo
    termo = termo.strip()
    if not termo or termo in _TERMO_INVALIDO:
        return None
    return termo


def _extrair_caminho_github(texto):
    """Caminho de arquivo numa frase sobre o GitHub, ou None.

    Ordem: link blob/tree/raw (github.com/dono/repo/blob/<ref>/caminho),
    "arquivo <caminho>", verbo de leitura + <caminho.ext>, "o que tem
    no arquivo <caminho>".
    """
    m = re.search(
        r"github\.com/[a-z0-9_.\-]+/[a-z0-9_.\-]+/(?:blob|tree|raw)/[^/\s]+/(\S+)",
        texto,
    )
    if m:
        return m.group(1).rstrip(".,;")
    m = re.search(r"\barquivo\s+([a-z0-9_.\-/]+)", texto)
    if m:
        return m.group(1).rstrip(".,;")
    m = re.search(
        r"\b(?:le|leia|mostra|mostre|abre|abrir|ver|veja)\s+(?:o\s+|a\s+)?"
        r"(?:arquivo\s+)?([a-z0-9_.\-/]+\.[a-z0-9]{1,10})\b",
        texto,
    )
    if m:
        return m.group(1)
    return None


def _detectar_github_capacidade(texto):
    """Pergunta sobre a CAPACIDADE de mexer no GitHub (nao e acao)."""
    if not re.search(_GITHUB, texto):
        return None
    if re.search(
        r"\bvoce (?:consegue|pode|sabe|tem como)\b.{0,40}"
        r"\b(?:mexer|acessar|entrar|navegar|ler|usar|buscar|ver)\b",
        texto,
    ):
        return _resultado("github_capacidade", None, None, 0.9)
    if re.search(
        r"\bvoce (?:navega|mexe|acessa|le|entra|trabalha)\b.{0,30}" + _GITHUB,
        texto,
    ):
        return _resultado("github_capacidade", None, None, 0.9)
    if re.search(r"\bvoce tem acesso\b.{0,20}" + _GITHUB, texto):
        return _resultado("github_capacidade", None, None, 0.9)
    return None


def _detectar_github_ler(texto):
    """Ler um arquivo do repositorio: "le o arquivo X no GitHub" ou
    um link blob/tree/raw do GitHub (com verbo de leitura, ou sozinho
    quando e o texto inteiro). "mostra/le o arquivo <caminho>" sem
    mencionar o repo tambem vale quando o caminho indica o repo
    (pasta ou extensao de codigo)."""
    _caminho = _extrair_caminho_github(texto)
    if _caminho is None:
        return None
    _eh_blob = bool(re.search(
        r"github\.com/[a-z0-9_.\-]+/[a-z0-9_.\-]+/(?:blob|tree|raw)/", texto))
    if not _eh_blob and not re.search(_VERBOS_LER, texto):
        return None
    _tem_repo = "github.com" in texto or re.search(_GITHUB, texto) is not None
    if not _tem_repo:
        if "/" not in _caminho and not re.search(
                r"\.(py|md|txt|json|toml|yaml|yml|js|ts|html|css|sh|sql|lock)$",
                _caminho):
            return None
    _owner, _repo = _extrair_repo(texto)
    return _resultado("github_ler", _repo_arg(_owner, _repo, _caminho),
                      "zeus github ler " + _caminho, 0.9)


def _detectar_github_buscar(texto):
    """Buscar um termo no codigo: "busca X no codigo/repositorio/GitHub"."""
    if not re.search(_GITHUB, texto) and "no codigo" not in texto:
        return None
    m = re.search(
        _VERBOS_BUSCAR_CODIGO + r"\s+(?:por\s+|sobre\s+)?(.+?)\s+no\s+"
        r"(?:codigo|repositorio|github|repo)\b",
        texto,
    )
    if not m:
        return None
    termo = _limpar_termo_github(m.group(1))
    if termo is None:
        return _resultado("github_buscar", None, None, 0.7)
    _owner, _repo = _extrair_repo(texto)
    return _resultado("github_buscar", _repo_arg(_owner, _repo, termo),
                      "zeus github buscar " + termo, 0.9)


def _detectar_github_listar(texto):
    """Listar arquivos do repositorio: "lista os arquivos do repo" /
    "o que tem no repositorio" / "quais arquivos tem no repo"."""
    if not re.search(_GITHUB, texto):
        return None
    _owner, _repo = _extrair_repo(texto)
    if re.search(
        r"\b(?:lista|listar|liste|mostra|mostre)\b.{0,30}"
        r"\b(?:arquivos|estrutura)\b",
        texto,
    ):
        _prefixo = ""
        m = re.search(r"\b(?:pasta|diretorio)\s+([a-z0-9_.\-/]+)", texto)
        if m:
            _prefixo = m.group(1)
        return _resultado("github_listar", _repo_arg(_owner, _repo, _prefixo),
                          "zeus github listar", 0.9)
    if re.search(r"\bo que tem no\s+" + _GITHUB, texto):
        return _resultado("github_listar", _repo_arg(_owner, _repo, ""),
                          "zeus github listar", 0.85)
    if re.search(r"\bquais (?:arquivos|pastas)\b.{0,20}" + _GITHUB, texto):
        return _resultado("github_listar", _repo_arg(_owner, _repo, ""),
                          "zeus github listar", 0.85)
    return None


# Verbos de teste de site (navegador_testar).
_VERBOS_TESTAR = (
    r"\b(?:testa|testar|teste|verifica|verificar|checa|checar|confere|"
    r"conferir)\b"
)

# Alvo vago de teste ("o site", "o app"): sem URL, o integrador pede o
# endereco. "o codigo" NAO esta aqui: "testa o codigo" nao e teste de site.
_ALVOS_TESTAR = r"\b(?:site|app|pagina|aplicativo)\b"

# Sinais de que o site deveria estar funcionando.
_SINAIS_FUNCIONANDO = r"\b(?:funcionando|no ar|carrega|carregando|abre|online)\b"


def _detectar_navegador_testar(texto):
    """Testar se um site carrega: "testa <url>", "testa o GitHub",
    "ve se o site esta funcionando", "abre e testa o app".

    Devolve a intencao ``navegador_testar`` com a URL (ou a URL do
    repositorio padrao para "testa o github"), ou com argumento None
    quando o alvo e vago ("testa o site", "ve se esta funcionando")
    -- o integrador pede o endereco. URLs .onion nao chegam aqui
    (``_detectar_abrir`` roda antes e trata qualquer .onion).
    """
    if re.match(
        r"^(?:zeus\s+)?(?:por favor\s+)?(?:testa|testar|teste|verifica|"
        r"verificar|checa|checar)\s+(?:o\s+)?(?:github|repositorio|repo)\s*$",
        texto,
    ):
        return _resultado("navegador_testar", _URL_REPO_PADRAO,
                          "zeus testar " + _URL_REPO_PADRAO, 0.9)
    m = re.search(
        _VERBOS_TESTAR + r"\b.{0,30}?"
        r"((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9\-]*\.[a-z]{2,}(?:/[^\s]*)?)",
        texto,
    )
    if m:
        _url = m.group(1)
        if ".onion" in _url:
            return None
        if not _url.startswith("http"):
            _url = "https://" + _url
        return _resultado("navegador_testar", _url, "zeus testar " + _url, 0.9)
    if re.search(_VERBOS_TESTAR + r"\b.{0,30}?" + _ALVOS_TESTAR, texto):
        return _resultado("navegador_testar", None, None, 0.7)
    if re.search(
        r"\b(?:ve|ver)\b.{0,30}" + _ALVOS_TESTAR + r".{0,20}"
        + _SINAIS_FUNCIONANDO,
        texto,
    ):
        return _resultado("navegador_testar", None, None, 0.7)
    return None


def _detectar_navegador_abrir(texto):
    """Abrir uma pagina na web: "abre <url>", "abre o GitHub",
    "abre essa pagina" ou so a URL como mensagem inteira.

    URLs .onion nao chegam aqui (``_detectar_abrir`` roda antes) e
    links blob do GitHub tambem nao (``_detectar_github_ler`` roda
    antes). "abre o 1" nao casa: nao ha URL nem pagina anaforica.
    """
    if re.match(
        r"^(?:zeus\s+)?(?:por favor\s+)?(?:abre|abrir)\s+(?:o\s+)?"
        r"(?:github|repositorio|repo)\s*$",
        texto,
    ):
        return _resultado("navegador_abrir", _URL_REPO_PADRAO,
                          "zeus abrir " + _URL_REPO_PADRAO, 0.9)
    if re.search(r"\b(?:abre|abrir)\s+(?:essa|esta|a)\s+pagina\b", texto):
        return _resultado("navegador_abrir", None, None, 0.7)
    m = re.search(
        r"\b(?:abre|abrir|vai|entra)\b.{0,20}?"
        r"((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9\-]*\.[a-z]{2,}(?:/[^\s]*)?)",
        texto,
    )
    if m:
        _url = m.group(1)
        if ".onion" in _url:
            return None
        if not _url.startswith("http"):
            _url = "https://" + _url
        return _resultado("navegador_abrir", _url, "zeus abrir " + _url, 0.9)
    m = re.fullmatch(
        r"((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9\-]*\.[a-z]{2,}(?:/[^\s]*)?)",
        texto,
    )
    if m:
        _url = m.group(1)
        if ".onion" in _url:
            return None
        if not _url.startswith("http"):
            _url = "https://" + _url
        return _resultado("navegador_abrir", _url, "zeus abrir " + _url, 0.85)
    return None


def _detectar_estudar(texto):
    """Estudar um tema: "aprende sobre X", "estuda X", "pesquisa e aprende sobre X"."""
    m = re.search(
        r"(?:pesquisa e aprende|pesquise e aprenda|aprende|aprender|aprenda|"
        r"estuda|estudar|estude)\s+(?:sobre|a respeito de|mais sobre)\s*(.*)",
        texto,
    )
    if m:
        tema = _limpar_tema(m.group(1))
        comando = "zeus estudar " + tema if tema else None
        return _resultado("estudar", tema, comando, 0.9)
    m = re.match(r"(?:por favor\s+)?(?:zeus\s+)?(?:estuda|estudar|estude)\s+(.+)", texto)
    if m:
        tema = _limpar_tema(m.group(1))
        comando = "zeus estudar " + tema if tema else None
        return _resultado("estudar", tema, comando, 0.85)
    m = re.search(r"\bvoce (?:pode )?(?:estuda|estudar)\s+(.+)", texto)
    if m:
        tema = _limpar_tema(m.group(1))
        comando = "zeus estudar " + tema if tema else None
        return _resultado("estudar", tema, comando, 0.85)
    return None


def _detectar_aprender_memoria(texto):
    """Aprender / guardar na memoria ("aprende isso", "memoriza", ...)."""
    if re.search(r"^(?:por favor\s+)?aprende\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.9)
    if re.search(r"\baprende (?:isso|isto|aquilo|ai|tudo|essa|esse|o que)\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.9)
    if re.search(r"\baprender (?:isso|isto|aquilo|tudo|essa|esse)\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.85)
    if re.search(r"\bquero que (?:voce )?aprenda\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.85)
    if re.search(r"\baprenda (?:isso|isto|tudo)\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.85)
    if re.search(r"\bguarda\b.{0,30}\bna memoria\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.95)
    if re.search(r"\bsalva\b.{0,30}\bna memoria\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.95)
    if re.search(r"\bmemoriza\b", texto) and not re.search(r"\bvoce memoriza\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.9)
    if re.search(r"\blembra (?:disso|disto|dessa|dessa conversa)\b", texto):
        return _resultado("aprender_memoria", None, "zeus aprender", 0.9)
    return None


def _detectar_evoluir(texto):
    """Editar codigo: verbo de edicao + alvo de codigo.

    Sem alvo de codigo nao roteia ("melhora esse texto" -> None).
    A descricao e o resto da frase apos o verbo.
    """
    # "troca/muda a playlist (por X)" e "troca/muda ... curtidas" sao
    # comandos de Spotify, nao pedidos de edicao de codigo: o "zeus"
    # do inicio e so o prefixo de fala, nao alvo de codigo ("muda a
    # playlist pras curtidas" virava evoluir por causa dele). O
    # Spotify trata essas frases em _detectar_spotify, que roda depois
    # daqui. Outros verbos de edicao ("melhora a playlist") continuam
    # sendo evoluir.
    if (re.search(r"\b(?:troca|trocar|muda|mudar)\b", texto)
            and re.search(r"\b(?:playlist|curtidas)\b", texto)):
        return None
    # "muda a musica" (com ou sem "zeus") e pular de faixa no Spotify,
    # nao edicao de codigo: o "zeus" do inicio casa em _ALVOS_CODIGO
    # e roubaria a frase ("zeus muda a musica" virava evoluir). O
    # Spotify trata a frase em _detectar_spotify, que roda depois.
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:muda|mudar|mude)\s+"
                r"(?:pra\s+mim\s+)?(?:a\s+|de\s+)?musica"
                r"(?:\s+pra\s+mim)?\s*$", texto):
        return None
    if not re.search(_VERBOS_EDITAR, texto):
        return None
    if not re.search(_ALVOS_CODIGO, texto):
        return None
    m = re.search(_VERBOS_EDITAR + r"\s+(.+)", texto)
    descricao = m.group(1).strip() if m else texto
    descricao = re.sub(r"\s*(pra mim|por favor|por gentileza)\s*$", "", descricao).strip()
    if not descricao or descricao in _DESCRICAO_TRIVIAL:
        descricao = texto
    return _resultado("evoluir", descricao, "zeus evoluir " + descricao, 0.9)


_MISSAO_PADROES = (
    r"\bmissao\b.*\b(executa|executa|faca|faz|inicia|roda|realiza)\b",
    r"\b(executa|faca|faz|inicia|roda|realiza)\b.*\bmissao\b",
    r"\bmissao\s*:\s*(.+)",
)


def _detectar_missao(texto):
    """Missao em linguagem natural: "executa a missao de ..." / "faz uma
    missao pra ...". Exige a palavra "missao" + verbo de execucao (ou
    "missao: <ordem>"); sem isso nao roteia ("o que e uma missao?" -> None,
    porque _eh_pergunta_sobre_tema bloqueia antes)."""
    _m = re.search(r"(?i)\bmissao\s*:\s*(.+)$", texto)
    if _m and _m.group(1).strip():
        _ordem = _m.group(1).strip()
        return _resultado("missao", _ordem, "zeus missao " + _ordem, 0.9)
    if not re.search(r"(?i)\bmissao\b", texto):
        return None
    if not re.search(r"(?i)\b(executa|executa|faca|faz|inicia|roda|realiza|cria)\b",
                     texto):
        return None
    _ordem = re.sub(r"(?i)^\s*(executa|faca|faz|inicia|roda|realiza|cria)\s+"
                    r"(a\s+)?(uma\s+)?missao\s*(de\s+|para\s+|pra\s+)?", "",
                    texto).strip()
    _ordem = re.sub(r"(?i)\s*(pra mim|por favor|por gentileza)\s*$", "", _ordem).strip()
    if not _ordem or _ordem in _DESCRICAO_TRIVIAL:
        return None
    return _resultado("missao", _ordem, "zeus missao " + _ordem, 0.9)


_BLUEPRINT_PADROES = [
    r"\bcria (?:um )?(?:novo )?agente\b",
    r"\bcria (?:um )?(?:novo )?bot\b",
    r"\breplica (?:o )?zeus\b",
]


def _detectar_blueprint(texto):
    """Pedir um novo agente: "cria um agente para X" / "replica o Zeus para X".

    O argumento é o DOMÍNIO (depois de "para/pra/de"); o nome explícito
    ("chamado X") o integrador extrai da frase original. Sem domínio nem
    nome, devolve a intenção com argumento None (o integrador pergunta).
    """
    if not _casa(_BLUEPRINT_PADROES, texto):
        return None
    m = re.search(r"\b(?:para|pra|de)\s+(.+)$", texto)
    dominio = m.group(1).strip() if m else ""
    dominio = re.sub(r"\s*(por favor|pra mim)\s*$", "", dominio).strip()
    if not dominio:
        m_nome = re.search(r"\bchamado\s+([a-z0-9_ ]+)$", texto)
        dominio = m_nome.group(1).strip() if m_nome else ""
    if not dominio:
        return _resultado("blueprint", None, None, 0.7)
    return _resultado("blueprint", dominio, "blueprint " + dominio, 0.9)


# ---------------------------------------------------------------------------
# Trader (estado, so leitura)
# ---------------------------------------------------------------------------

_ORDEM_ATIVOS = (r"bitcoin|btc|ethereum|eth|solana|sol|bnb|xrp|ada|doge|"
                 r"cripto|trade|long|short|posicao|tudo")

def _detectar_trader_ordem(texto):
    """Pedido de COMPRA/VENDA (ou abrir/fechar posicao) pelo chat.

    O chat NUNCA executa ordens: devolve ``trader_ordem_recusada`` e o
    integrador responde com a recusa explicita. Sem alvo de trade nao
    roteia ("compra pao" -> None; "o que e comprar bitcoin?" ja foi
    bloqueado antes por _eh_pergunta_sobre_tema).
    """
    if re.search(r"\b(compra|comprar|compre|vende|vender|venda)\b.{0,25}\b("
                 + _ORDEM_ATIVOS + r")\b", texto):
        return _resultado("trader_ordem_recusada", None, None, 0.9)
    if re.search(r"\b(abre|abrir|abra|fecha|fechar|feche|entra|entrar|entre|"
                 r"sai|sair|saia)\b.{0,20}\b(long|short|posicao|trade|"
                 r"comprado|comprada|vendido|vendida)\b", texto):
        return _resultado("trader_ordem_recusada", None, None, 0.9)
    if re.search(r"\bopera\b.{0,20}\b(" + _ORDEM_ATIVOS + r"|pra mim|por mim)\b",
                 texto):
        return _resultado("trader_ordem_recusada", None, None, 0.85)
    return None


def _eh_pergunta_resultado_trader(texto):
    """True quando a frase pede resultado/ganhos/perdas/historico de trades.

    Mesmo com mencao ao repositorio ("... no repositorio"), a pergunta
    e sobre o ESTADO do trader: os dados vivem no B2, nunca no repo.
    Usado em detectar_intencao para dar prioridade ao trader sobre o
    GitHub nesses casos -- sem isso, "me mostra o historico das minhas
    trades no repositorio" iria para github_buscar.
    """
    return re.search(
        r"\btrades?\b.{0,40}\b(resultados?|ganhos|perdas|ganhei|perdi|historico|lucro|prejuizo)\b|"
        r"\b(resultados?|ganhos|perdas|ganhei|perdi|historico|lucro|prejuizo)\b.{0,40}\btrades?\b|"
        r"\b(ganhos e perdas|perdas e ganhos)\b|"
        r"\bmeus? (ganhos|perdas|lucros?|resultados?)\b",
        texto) is not None


def _detectar_trader(texto):
    """Estado do trader em linguagem natural (SO LEITURA).

    Perguntas sobre a capacidade ("voce consegue mostrar meu saldo?")
    devolvem ``trader_capacidade`` (o integrador explica, sem buscar
    dados). Perguntas SOBRE o tema ("o que e trade?") ja foram
    bloqueadas antes por _eh_pergunta_sobre_tema e nao chegam aqui.
    Perguntas sobre resultados, ganhos/perdas e historico tambem sao
    estado (``trader_trades``): os dados vivem no B2, nunca no repo.
    """
    # Capacidade, nao acao: "voce consegue mostrar meu saldo?" -> explica.
    if re.search(r"\bvoce consegue\b.{0,30}\b(mostrar|ver|dizer|me falar|"
                 r"acompanhar)\b.{0,25}\b(saldo|trades|posic|regras|resultado|"
                 r"ganhos|perdas|historico|lucro)\b",
                 texto):
        return _resultado("trader_capacidade", None, None, 0.9)

    # -- Motivos ("por que voce nao entrou hoje?", "por que nao ta operando?") --
    if re.search(r"\bpor que (voce )?nao (entrou|entra|operou|opera|"
                 r"esta operando|ta operando)\b", texto):
        return _resultado("trader_motivos", None, "zeus por que nao entrou", 0.9)
    if re.search(r"\bpor que (o )?trader nao (entrou|entra|opera)\b", texto):
        return _resultado("trader_motivos", None, "zeus por que nao entrou", 0.9)

    # -- Saldo ("qual meu saldo?", "quanto eu tenho na binance?") --
    if re.search(r"\b(saldo|meu saldo|qual o saldo)\b", texto):
        return _resultado("trader_saldo", None, "zeus saldo", 0.9)
    if re.search(r"\bquanto (eu )?tenho\b.{0,20}\b(binance|saldo|na conta|"
                 r"em cripto|investido)\b", texto):
        return _resultado("trader_saldo", None, "zeus saldo", 0.85)

    # -- Posicoes ("tem posicao aberta?", "o que ta aberto agora?") --
    if re.search(r"\bposic\w* (aberta|abertas|aberto|abertos)\b", texto):
        return _resultado("trader_posicoes", None, "zeus posicoes", 0.9)
    if re.search(r"\b(o que )?(ta|esta) aberto(s)?( agora)?\s*$", texto):
        return _resultado("trader_posicoes", None, "zeus posicoes", 0.85)

    # -- Trades ("quantos trades fiz hoje?", "qual o resultado de hoje?") --
    # O limite de distancia do "me mostra" e 40 (nao 20): "me mostra o
    # resultado das minhas trades" tem "trades" a ~28 caracteres -- com
    # 20 nao casava. "mostra ... trades" sem "me" tambem vale. O guarda-
    # chuva no fim cobre formulacoes livres ("e os trades, como
    # ficaram?", "os trades de ontem"): "qual o melhor trade?" NAO casa
    # (pergunta de recomendacao, nao de estado).
    if re.search(r"\bquantos trades\b|\bmeus trades\b|\bultimos trades\b|"
                 r"\btrades (de )?hoje\b|\bcomo foram (os )?meus trades\b|"
                 r"\bme mostra\b.{0,40}\btrades\b|"
                 r"\bmostra\b.{0,30}\btrades?\b|"
                 r"\b(como|quantos|me diz|me fala|me conta)\b.{0,40}\btrades?\b|"
                 r"\btrades?\b.{0,30}\b(ficaram|foram|estao|tiveram)\b|"
                 r"\btrades (de )?(ontem|essa semana|esse mes)\b", texto):
        return _resultado("trader_trades", None, "zeus trades hoje", 0.9)
    if re.search(r"\bqual o resultado\b.{0,15}\b(hoje|do dia|dos trades)\b|"
                 r"\bresultado (de )?hoje\b|\bresultado do dia\b", texto):
        return _resultado("trader_trades", None, "zeus trades hoje", 0.9)

    # -- Resultados ("qual o resultado das minhas trades?", "mostra meus
    # resultados de trades", "quais os resultados das minhas trades?").
    # "de hoje"/"do dia" NAO entram aqui: ja estao no padrao acima, e
    # como companhia fraca ("qual o resultado da reuniao de hoje?")
    # desviariam perguntas que nao sao do trader.
    if re.search(r"\bresultados?\b.{0,35}\b(trades?|minhas|meus)\b|"
                 r"\bmeus resultados\b", texto):
        return _resultado("trader_trades", None, "zeus trades hoje", 0.9)

    # -- Ganhos / perdas / lucro ("soma meus ganhos e perdas", "quais
    # foram meus ganhos e perdas?", "quanto eu ganhei nas trades?"). --
    if re.search(r"\b(ganhos e perdas|perdas e ganhos)\b|"
                 r"\b(meus|minhas) (ganhos|perdas|lucros?|prejuizos?|resultados?)\b|"
                 r"\b(soma|somar|some)\b.{0,30}\b(ganhos|perdas|lucro|trades?)\b|"
                 r"\b(ganhei|perdi)\b.{0,30}\b(trades?|trader|binance)\b|"
                 r"\b(trades?|trader|binance)\b.{0,30}\b(ganhei|perdi|ganhos|perdas|lucro|prejuizo)\b|"
                 r"\b(ganhos|perdas|lucro|prejuizo)\b.{0,25}\b(trades?|trader|binance|hoje|ontem|mes|semana)\b|"
                 r"\bquanto (eu )?(ganhei|perdi)\b.{0,30}\b(trades?|trader|binance)\b", texto):
        return _resultado("trader_trades", None, "zeus trades hoje", 0.9)

    # -- Historico ("historico de trades", "me mostra o historico de
    # trades", "historico das minhas trades"). "historico" sozinho nao
    # basta ("me mostra o historico da conversa" nao e trader). --
    if re.search(r"\bhistorico\b.{0,30}\btrades?\b|"
                 r"\btrades?\b.{0,25}\bhistorico\b|"
                 r"\bhistorico (do|da|de|das|dos) (trader|trade)\b", texto):
        return _resultado("trader_trades", None, "zeus trades hoje", 0.9)

    # -- Regras ("quais regras voce aprendeu?", "o que voce aprendeu com os trades?") --
    if re.search(r"\bquais (as )?regras\b|\bregras aprendidas\b|"
                 r"\bo que voce aprendeu\b.{0,20}\b(trades?|operando)\b|"
                 r"\baprendizados\b.{0,15}\btrades?\b", texto):
        return _resultado("trader_regras", None, "zeus regras", 0.9)

    # -- Resumo ("me da um resumo do trader", "como esta o trader?") --
    if re.search(r"\bresumo (do |da )?(trader|trade|dos trades)\b|"
                 r"\bcomo (esta|ta) o trader\b", texto):
        return _resultado("trader_resumo", None, "zeus resumo trader", 0.9)

    return None


# ---------------------------------------------------------------------------
# Spotify
# ---------------------------------------------------------------------------

_PALAVRAS_VOLUME = {"um": 1, "dois": 2, "tres": 3, "quatro": 4,
                    "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                    "nove": 9, "dez": 10}

# Alternancia de numero por extenso (um..dez) para os ramos de volume
# ("mais N", numero puro, "menos N", "por cento"). A escala de volume
# do Danilo e 1-10: um nivel vale 10 pontos na escala 0-100 do
# Spotify; "por cento" e ponto, nao nivel (ver _detectar_spotify).
_NUMERO_VOLUME = "um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez"


def _numero_volume(token):
    """Numero de volume (1-10) a partir do token casado: digito ou
    palavra por extenso. Fora da escala, devolve 1 (o chamador aplica
    o clamp)."""
    token = (token or "").strip().lower()
    if token.isdigit():
        return int(token)
    return _PALAVRAS_VOLUME.get(token, 1)


def _limpar_termo_musica(termo):
    """Limpa um termo de musica/playlist extraido da frase.

    Remove "a musica" no inicio, o artigo solto inicial ("a"/"o") e
    "pra mim"/"por favor"/"pra tocar" no fim. Devolve None se nao
    sobrar termo claro. O "de <artista>" fica: faz parte da busca
    ("imagine de john lennon"). Termos vagos demais para buscar
    ("uma musica", "aquela musica", "essa musica", "musica" sozinha)
    tambem devolvem None: quem chamou pergunta qual musica.
    """
    termo = (termo or "").strip()
    termo = re.sub(r"^(a|o|uma|aquela|essa)\s+musica(?:\s+|$)", "", termo).strip()
    termo = re.sub(r"\s*(pra mim|por favor|por gentileza)\s*$", "", termo).strip()
    # "poe X pra tocar" chega com o sufixo ("evidencia pra tocar"):
    # tira para a busca nao ir poluida.
    termo = re.sub(r"\s+pra\s+tocar\s*$", "", termo).strip()
    # Artigo solto no inicio ("toca a evidencia" -> "evidencia").
    termo = re.sub(r"^(a|o)\s+", "", termo).strip()
    # Filler de fala ("vc", "no spotify"/"no meu spotify"): nunca faz
    # parte do nome ("coloca X no Spotify vc completo", "toca imagine
    # no spotify vc"). Tira em qualquer posicao do termo.
    termo = re.sub(r"\bno\s+meu\s+spotify\b|\bno\s+spotify\b|\bvc\b",
                   " ", termo)
    termo = re.sub(r"\s+", " ", termo).strip()
    if not termo or termo in _TERMO_INVALIDO or termo == "musica":
        return None
    return termo


def _limpar_termo_album(termo):
    """Limpa um termo de album/CD.

    Alem da limpeza de musica (_limpar_termo_musica), tira o "novo/
    nova" ("o CD novo do Eduardo Costa" -> busca pelo artista) e as
    preposicoes/artigos que sobram no inicio ("do Eduardo Costa" ->
    "eduardo costa"), o "completo/inteiro" no fim e tambem no inicio
    ("toca o CD completo do Eduardo Costa" -> busca pelo artista;
    "toca o CD completo" -> sem nome: quem chamou pergunta qual
    album; com nome, o CD inteiro ja toca via context_uri) e o
    "no meu spotify"/"no spotify" em qualquer posicao ("thriller no
    meu spotify" -> "thriller"). Devolve None se nao sobrar nome.
    """
    termo = (termo or "").strip()
    # "no meu spotify" / "no spotify" e fluff de fala e pode aparecer em
    # qualquer posicao ("thriller no meu spotify"); tira em qualquer
    # lugar, nao so no fim.
    termo = re.sub(r"\s+(?:(?:no|do|em)\s+)?(?:meu\s+)?spotify\b", "",
                   termo).strip()
    termo = re.sub(r"\s+(e\s+toca|pra\s+tocar|para\s+tocar)\s*$",
                   "", termo).strip()
    termo = _limpar_termo_musica(termo)
    if termo is None:
        return None
    # "completo/inteiro" no fim e modificador (CD inteiro), nao nome.
    termo = re.sub(r"(?:\s+|^)(completo|completa|inteiro|inteira)\s*$",
                   "", termo).strip()
    # "novo/nova" e "completo/inteiro" no inicio ("CD completo do X",
    # "CD novo do X") e "do/da/de" + artigo.
    while True:
        novo = re.sub(r"^(completo|completa|inteiro|inteira|novo|nova|do|da|de|dos|das|o|a|os|as)\s+",
                      "", termo)
        if novo == termo:
            break
        termo = novo
    termo = termo.strip()
    if not termo or termo in _TERMO_INVALIDO:
        return None
    return termo


# ---------------------------------------------------------------------------
# Guarda de precedencia MIDIA x Spotify (2026-12-10, follow-up da #121)
# ---------------------------------------------------------------------------
# "coloca alguem do lado como se fosse numa praia" caia no ramo
# generico "toca X" de _detectar_spotify (o verbo "coloca" + o resto
# como nome de faixa) e virava busca no Spotify ("Alguem Me Disse")
# em vez de chegar no resolver de midia, que responde com honestidade
# pedindo a foto. As SEMENTES canonicas sao a fonte da verdade (o
# mesmo casar_gatilhos com a guarda N1 de pergunta que o resolver
# usa); o detector nao duplica a lista de gatilhos.
_SKILLS_MOD = None
_SKILLS_MOD_TENTADO = False


def _skills_mod():
    """Modulo canonico das skills (SEMENTES + casar_gatilhos), lazy.

    Importacao tardia com cache: zeus_cerebro_skills e puro (so
    stdlib) e nao importa zeus_intencoes, entao nao ha ciclo. Sem o
    modulo, a guarda nao existe (fail-open para o Spotify, como
    antes). Nunca levanta.
    """
    global _SKILLS_MOD, _SKILLS_MOD_TENTADO
    if _SKILLS_MOD_TENTADO:
        return _SKILLS_MOD
    _SKILLS_MOD_TENTADO = True
    _m = None
    try:
        import zeus_cerebro_skills as _m
    except Exception:
        try:
            from agentes import zeus_cerebro_skills as _m
        except Exception:
            _m = None
    _SKILLS_MOD = _m
    return _SKILLS_MOD


def _casa_semente_midia(texto, _mod=None):
    """True se a frase casa com alguma SEMENTE de midia.

    Usa o casar_gatilhos canonico (fronteira de palavra + guarda N1:
    pergunta nao dispara). ``_mod`` e injecao para teste; sem ele, o
    modulo e carregado lazy. Nunca levanta.
    """
    mod = _mod if _mod is not None else _skills_mod()
    if mod is None:
        return False
    try:
        for _semente in (getattr(mod, "SEMENTES", None) or []):
            if mod.casar_gatilhos(texto, _semente):
                return True
    except Exception:
        return False
    return False


def _detectar_spotify(texto):
    """Comandos de Spotify em linguagem natural.

    Perguntas SOBRE a capacidade ("voce consegue tocar musica?") nao
    roteiam: sao conversa normal (None). Um pedido de acao claro
    ("toca X", "pausa", "aumenta o volume mais dois") roteia para o
    comando canonico "zeus ..." equivalente.
    """
    # "no meu spotify" / "no spotify" e fluff de fala ("toca o CD do
    # Eduardo Costa no meu Spotify", "aumenta o volume no meu Spotify
    # em mais 2"): tira em qualquer posicao antes de casar os padroes
    # ancorados, para nao quebrar o volume nem poluir os termos de
    # busca. Nenhum nome real de musica/album/playlist e "spotify".
    texto = re.sub(r"\s+(?:(?:no|do|em)\s+)?(?:meu\s+)?spotify\b", "", texto).strip()

    # Precedencia MIDIA x Spotify: um pedido de midia (sementes) nunca
    # e comando de Spotify -- devolve None para o fluxo normal levar a
    # frase ao resolver de midia (skill-first). Sem o modulo de skills,
    # a guarda nao existe e o comportamento e o de antes.
    if _casa_semente_midia(texto):
        return None

    # Capacidade, nao acao: "voce consegue tocar musica?" -> None.
    if re.search(r"\bvoce consegue\b|\bconsegue (?:tocar|pausar|colocar)\b"
                 r"|\bsabe tocar\b", texto):
        return None

    # -- Playlist ("toca a playlist X", "toca minha playlist X",
    # "continua a playlist X"): busca primeiro nas playlists DO
    # USUARIO (inclui as privadas) e depois na busca publica. "Pasta"
    # e sinonimo de playlist em linguagem natural ("toca a pasta
    # rock" = playlist "rock"; a API do Spotify nao expoe pastas, so
    # playlists -- ver _tg_spotify_playlist). --
    m = re.match(
        r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|continua|continuar|"
        r"coloca|colocar|quero\s+ouvir|ouvir)\s+(?:(?:a\s+)?(?:minha\s+)?(?:playlist|pasta))\s+(.+)$", texto)
    if m:
        nome = _limpar_termo_musica(m.group(1))
        if nome is None:
            return _resultado("spotify_playlist", None, None, 0.7)
        # "toca a playlist/pasta de curtidas" e a playlist DE
        # curtidas, nao uma playlist chamada "de curtidas" (que nao
        # existe e cairia numa busca publica aleatoria). O padrao
        # cobre tambem "pasta que eu tenho de musicas curtidas" e
        # "pasta das minhas musicas curtidas".
        if re.match(
                r"^(?:(?:de|das?|da)\s+)?(?:as\s+)?(?:minhas\s+)?"
                r"(?:musicas\s+)?(?:mais\s+)?curtidas$",
                nome) or re.search(
                r"que eu tenho de\s+(?:musicas\s+)?(?:mais\s+)?curtidas$",
                nome):
            return _resultado("spotify_curtidas", None,
                              "zeus toca minhas curtidas", 0.9)
        # "pasta/playlist de X" = a playlist X: o "de" e conector,
        # nao parte do nome ("toca a pasta de rock" -> "rock"). So
        # depois da checagem de curtidas acima, que precisa do "de".
        nome = re.sub(r"^(de|da|do|das|dos)\s+", "", nome)
        return _resultado("spotify_playlist", nome, "zeus playlist " + nome, 0.9)

    # -- Playlist/pasta vaga ("toca a playlist", "toca a minha
    # pasta"): pergunta qual playlist em vez de buscar uma faixa
    # chamada "minha pasta". Uma pasta em si nao pode ser tocada
    # (nao ha context_uri de pasta na API do Spotify). --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar|quero\s+ouvir|ouvir)\s+"
                r"(?:(?:a\s+)?(?:minha\s+)?(?:playlist|pasta))\s*$",
                texto):
        return _resultado("spotify_playlist", None, None, 0.7)

    # -- Musicas curtidas ("toca minhas curtidas", "toca as musicas
    # curtidas"): intencao propria -- usa /me/tracks, nao busca. O
    # "mais" entre "musicas" e "curtidas" ("toca as musicas MAIS
    # curtidas do meu Spotify") tambem vale: sem ele a frase caia no
    # "toca X" generico e buscava uma faixa chamada "as musicas mais
    # curtidas". "toca as curtidas" (sem "musicas"), "mostra as
    # musicas curtidas", "musicas que eu curti/curto" e o sufixo
    # "da minha pasta" valem tambem. --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar|poe|puxa|bota|reproduz|mostra|mostrar|quero\s+ouvir|ouvir)\s+"
                r"(?:(?:as\s+)?minhas\s+(?:musicas\s+)?(?:mais\s+)?curtidas|"
                r"(?:as\s+)?musicas\s+(?:mais\s+)?curtidas|"
                r"(?:as\s+)?curtidas|"
                r"(?:as\s+)?musicas\s+que\s+eu\s+(?:curti|curto|curte))"
                r"(?:\s+(?:da|de)\s+(?:minha\s+)?pasta)?"
                r"\s*(?:no\s+spotify)?\s*$",
                texto):
        return _resultado("spotify_curtidas", None,
                          "zeus toca minhas curtidas", 0.9)

    # -- Curtidas NUAS ("as musicas curtidas", "a pasta das curtidas",
    # "musicas que eu curto"): sem verbo -- e o que sobra quando o
    # Whisper come o verbo ("toca as musicas curtidas" -> "as musicas
    # curtidas"). Sem este ramo a frase caia na LLM (foi assim que
    # veio a alucinacao de Vue/localStorage). "quais sao as musicas
    # curtidas" continua sendo pergunta (None): comeca com "quais" e
    # nao casa aqui. Vem antes do "toca X" generico. --
    if re.match(r"^(?:zeus\s+)?"
                r"(?:(?:a\s+)?(?:minha\s+)?pasta\s+(?:de\s+|das\s+|da\s+)?)?"
                r"(?:(?:as\s+)?(?:minhas\s+)?(?:musicas\s+)?(?:mais\s+)?curtidas|"
                r"(?:as\s+)?musicas\s+que\s+eu\s+(?:curti|curto|curte))"
                r"(?:\s+(?:da|de)\s+(?:minha\s+)?pasta)?"
                r"\s*(?:no\s+spotify)?\s*$",
                texto):
        return _resultado("spotify_curtidas", None,
                          "zeus toca minhas curtidas", 0.9)

    # -- Troca de playlist / curtidas ("troca a playlist pra mim por
    # mais curtidas", "muda a playlist pras curtidas", "troca a
    # playlist por rock"): "troca/muda" e o verbo de trocar de
    # playlist em linguagem natural e nao estava em nenhum ramo -- a
    # frase caia na LLM, que dizia nao ter acesso as curtidas. O ramo
    # de curtidas vem antes do de playlist ("troca a playlist por mais
    # curtidas" senao viraria playlist "mais curtidas"). --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:troca|trocar|muda|mudar)\s+"
                r"(?:(?:a\s+)?(?:minha\s+)?playlist\s+)?"
                r"(?:pra\s+mim\s+)?"
                r"(?:por|para|pra|pras|pros)?\s*"
                r"(?:(?:as\s+)?minhas\s+(?:musicas\s+)?curtidas|"
                r"(?:as\s+)?musicas\s+curtidas|mais\s+curtidas|curtidas)"
                r"(?:\s+(?:pra\s+mim|no\s+spotify))*\s*$", texto):
        return _resultado("spotify_curtidas", None,
                          "zeus toca minhas curtidas", 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:troca|trocar|muda|mudar)\s+"
                 r"(?:(?:a\s+)?(?:minha\s+)?playlist)\s+"
                 r"(?:por|para|pra|pras|pros)\s+(.+)$", texto)
    if m:
        nome = _limpar_termo_musica(m.group(1))
        if nome is None:
            return _resultado("spotify_playlist", None, None, 0.7)
        return _resultado("spotify_playlist", nome, "zeus playlist " + nome, 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:troca|trocar|muda|mudar)\s+"
                r"(?:(?:a\s+)?(?:minha\s+)?playlist)\s*$", texto):
        return _resultado("spotify_playlist", None, None, 0.7)

    # -- Album / CD ("toca o cd X", "toca o album X", "coloca o album
    # X pra tocar"): vem antes do "toca X" generico e do "coloca X
    # pra tocar", que engoliriam o pedido como busca de faixa. --
    # -- Album / CD por busca ("busca o cd X", "procura o album X e
    # toca"): "busca/procura/acha" nao estavam nos verbos do album e
    # a frase caia na LLM, que falava DO album em vez de tocar. --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:busca|buscar|procura|"
                 r"procurar|acha|achar)\s+"
                 r"(?:o\s+)?(?:cd|album|disco)\s+(.+)$", texto)
    if m:
        termo = _limpar_termo_album(m.group(1))
        if termo is None:
            return _resultado("spotify_album", None, None, 0.7)
        return _resultado("spotify_album", termo,
                          "zeus toca o album " + termo, 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+"
                r"(?:o\s+)?(?:cd|album|disco)\s*(?:no\s+spotify)?\s*$",
                texto):
        return _resultado("spotify_album", None, None, 0.7)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                 r"colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+"
                 r"(?:o\s+)?(?:cd|album|disco)\s+(.+)$", texto)
    if m:
        termo = _limpar_termo_album(m.group(1))
        if termo is None:
            return _resultado("spotify_album", None, None, 0.7)
        return _resultado("spotify_album", termo,
                          "zeus toca o album " + termo, 0.9)

    # -- Album / CD SEM a palavra cd/album/disco ("coloca Marilia
    # Mendonca no Spotify vc completo", "toca Marilia Mendonca
    # completo"): o "completo/inteiro" no fim marca obra inteira, nao
    # faixa. Vem antes do "toca X" generico, que engoliria o pedido
    # como busca de faixa ("marilia mendonca completo"). --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                 r"colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+"
                 r"(.+?)\s+(?:no\s+spotify\s+)?(?:vc\s+)?"
                 r"(completo|completa|inteiro|inteira)\s*$", texto)
    if m:
        termo = _limpar_termo_album(m.group(1))
        if termo is None:
            return _resultado("spotify_album", None, None, 0.7)
        return _resultado("spotify_album", termo,
                          "zeus toca o album " + termo, 0.9)

    # -- Album / CD vago ("toca outro CD", "toca um outro CD",
    # "coloca outro CD"): o pedido nao nomeia o album -- pergunta
    # qual CD em vez de buscar uma faixa chamada "outro cd". Vem
    # antes do "toca X" generico, que engoliria a frase como busca de
    # faixa (e antes da safety net de album, inalcançavel quando o
    # generico casa primeiro). --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+"
                r"(?:(?:o|um|uma)\s+)?outro\s+(?:cd|album|disco)"
                r"(?:\s+pra\s+tocar|\s+para\s+tocar)?\s*$", texto):
        return _resultado("spotify_album", None, None, 0.7)

    # -- "coloca X pra tocar" (só com o sufixo: "coloca o volume em 70"
    # continua sendo volume, tratado abaixo). "poe" e "puxa" sao o
    # mesmo pedido ("poe X pra tocar", "puxa X pra tocar"). --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:coloca|colocar|poe|puxa)\s+(.+?)\s+pra\s+tocar\s*$", texto)
    if m:
        termo = _limpar_termo_musica(m.group(1))
        if termo is None:
            return _resultado("spotify_tocar", None, None, 0.7)
        return _resultado("spotify_tocar", termo, "zeus toca " + termo, 0.9)

    # -- "toca a proxima musica" / "toca a musica anterior": proxima /
    # anterior, nao busca de faixa. Vem antes do "toca X" generico,
    # que engoliria o pedido como busca de faixa ("proxima musica"). --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar)\s+(?:a\s+)?proxima(?:\s+musica)?\s*$", texto):
        return _resultado("spotify_proxima", None, "zeus proxima", 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|"
                r"colocar)\s+(?:a\s+)?(?:musica\s+)?anterior\s*$", texto):
        return _resultado("spotify_anterior", None, "zeus anterior", 0.9)

    # -- Tocar ("toca X", "toca X de Y", "toca X no spotify") --
    # "poe" (sem acento: o texto chega normalizado), "puxa", "bota" e
    # "reproduz" sao o mesmo pedido em linguagem natural, assim como
    # "quero ouvir" / "ouvir".
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s*$", texto):
        return _resultado("spotify_tocar", None, None, 0.7)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:toca|tocar|toque|coloca|colocar|poe|puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+(.+)$", texto)
    if m and not re.match(r"^(?:o\s+)?(?:volume|som)\b", m.group(1)):
        # Guarda: "toca X e me lembra as 15h" mistura dois pedidos
        # (tocar + lembrete) -- nao e uma busca de faixa. Devolve None
        # para o fluxo normal tratar (o pedido duplo ja recusou a
        # frase: nem todas as partes sao Spotify).
        if re.search(r"\be\s+(?:me\s+)?(?:lembra|lembre|avisa|avise|recorda|recorde)\b", m.group(1)):
            return None
        # Guarda: "bota/puxa o volume em 70" e "coloca o volume mais
        # alto" nao sao pedido de musica -- deixam cair para o detector
        # de volume abaixo. (A guarda antiga so cobria "volume em N".)
        termo = re.sub(r"\s+no spotify\s*$", "", m.group(1)).strip()
        if termo == "a playlist":
            return _resultado("spotify_playlist", None, None, 0.7)
        termo = _limpar_termo_musica(termo)
        if termo is None:
            return _resultado("spotify_tocar", None, None, 0.7)
        return _resultado("spotify_tocar", termo, "zeus toca " + termo, 0.9)

    # -- Pausar --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:pausa|pausar|pause)"
                r"(?:\s+a musica)?\s*$", texto):
        return _resultado("spotify_pausar", None, "zeus pausa", 0.9)
    if re.match(r"^(?:zeus\s+)?para (?:a|essa) musica\s*$", texto):
        return _resultado("spotify_pausar", None, "zeus pausa", 0.85)

    # -- Continuar / retomar --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:continua|continuar|retoma|retomar)"
                r"(?:\s+(?:a musica|tocando|o som))?\s*$", texto):
        return _resultado("spotify_continuar", None, "zeus continua", 0.9)

    # -- Proxima / pula --
    # "pula para a proxima musica", "pula pra proxima", "vai para a
    # proxima musica", "passa pra proxima": o "para/pra + proxima"
    # nao existia em nenhum padrao e a frase caia na LLM (app) ou no
    # silencio (bot, portao). "pula a musica pra proxima" idem.
    # "avanca/passa a musica" e pular sem dizer "proxima". --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:pula|pular|avanca|avancar|"
                r"passa|passar|vai|ir)\s+(?:para\s+|pra\s+)?(?:a\s+)?proxima"
                r"(?:\s+musica)?\s*$", texto):
        return _resultado("spotify_proxima", None, "zeus proxima", 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:pula|pular|passa|passar)\s+"
                r"(?:a\s+)?musica\s+(?:para\s+|pra\s+)?(?:a\s+)?proxima\s*$",
                texto):
        return _resultado("spotify_proxima", None, "zeus proxima", 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:avanca|avancar|passa|passar)"
                r"\s+(?:a\s+)?musica\s*$", texto):
        return _resultado("spotify_proxima", None, "zeus proxima", 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(pula|pular|proxima|proximo)"
                 r"(?:\s+(?:essa(?:\s+musica|\s+faixa)?|a musica|musica|a faixa|faixa))?\s*$", texto)
    if m:
        _cmd = "zeus pula" if m.group(1) in ("pula", "pular") else "zeus proxima"
        return _resultado("spotify_proxima", None, _cmd, 0.9)

    # -- Anterior / volta --
    # "volta para/pra a musica anterior", "volta uma musica" e
    # "musica anterior" nua nao existiam em nenhum padrao: caiam na
    # LLM (app) ou no silencio (bot, portao). --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:volta|voltar)\s+"
                r"(?:para\s+|pra\s+)?(?:a\s+)?(?:musica\s+)?anterior\s*$",
                texto):
        return _resultado("spotify_anterior", None, "zeus anterior", 0.9)
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:a\s+)?musica\s+anterior\s*$",
                texto):
        return _resultado("spotify_anterior", None, "zeus anterior", 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(volta|voltar|anterior)"
                 r"(?:\s+(?:a musica|uma musica|musica|a faixa|essa musica))?\s*$", texto)
    if m:
        _cmd = "zeus volta" if m.group(1) in ("volta", "voltar") else "zeus anterior"
        return _resultado("spotify_anterior", None, _cmd, 0.9)

    # -- Troca de musica vaga ("troca pra mim a musica", "troca a
    # musica", "muda a musica", "muda de musica"): sem nome de faixa,
    # e pular para a proxima — nao "qual musica?" (o comportamento
    # antigo perguntava qual musica em vez de pular). "troca/muda +
    # playlist/curtidas" ja foi tratado acima (curtidas / playlist);
    # aqui nao ha playlist, curtidas nem nome. --
    if re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:troca|trocar|muda|mudar|mude)\s+"
                r"(?:pra\s+mim\s+)?(?:a\s+|de\s+)?musica"
                r"(?:\s+pra\s+mim)?\s*$", texto):
        return _resultado("spotify_proxima", None, "zeus proxima", 0.9)

    # -- Volume mais alto / mais baixo ("deixa o volume mais alto") --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:deixa|deixar|coloca|"
                 r"colocar|bota)\s+(?:o\s+)?(?:volume|som)\s+mais\s+"
                 r"(alto|baixo)\s*$", texto)
    if m:
        if m.group(1) == "alto":
            return _resultado("spotify_volume_mais", "+1",
                              "zeus aumenta o volume", 0.9)
        return _resultado("spotify_volume_menos", "-1",
                          "zeus diminui o volume", 0.9)

    # -- Volume mais / menos ("aumenta o volume mais dois") --
    # Verbos que o Danilo usa na fala: "abaixa/baixa" nao estavam
    # aqui (so "diminui") e caiam na LLM, que devolvia um tutorial
    # generico em vez de mudar o volume de verdade. "som" e sinonimo
    # de "volume" na fala; "um pouco"/"ai"/"mais" no fim e "mais"
    # antes do volume sao fluff e nao podem quebrar o casamento.
    # "em <n>" apos o volume e o delta em pontos ("aumenta o volume
    # em 20" = +2 passos de 10). "mais <n>" com digito e "em mais <n>"
    # sao N passos, como "mais dois" ("aumenta o volume em mais 2"
    # = +2; antes nao casava em nenhum padrao e caia na LLM).
    _sufixo_vol = r"(?:\s+(?:um\s+pouco|mais|ai|por\s+favor|pra\s+mim))*\s*$"
    _num_vol = r"(" + _NUMERO_VOLUME + r"|\d{1,3})"
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:aumenta|aumentar|sobe|subir)"
                 r"\s+(?:mais\s+)?(?:o\s+)?(?:volume|som)"
                 r"(?:\s+(?:em\s+)?mais\s+" + _num_vol + r")?"
                 r"(?:\s+em\s+(\d{1,3}))?" + _sufixo_vol, texto)
    if m:
        if m.group(1):
            # "mais N": N passos ("mais dois" e "em mais 2" sao +2).
            _n = max(1, min(10, _numero_volume(m.group(1))))
        elif m.group(2):
            # "em N": N pontos ("em 20" = +2 passos de 10).
            _n = max(1, min(10, int(m.group(2)) // 10 or 1))
        else:
            _n = 1
        _cmd = "zeus aumenta o volume"
        if m.group(1):
            _cmd += " mais " + m.group(1)
        return _resultado("spotify_volume_mais", "+%d" % _n, _cmd, 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:diminui|diminuir|diminua|abaixa|"
                 r"abaixar|baixa|baixar|reduz|reduzir)"
                 r"\s+(?:mais\s+)?(?:o\s+)?(?:volume|som)"
                 r"(?:\s+(?:em\s+)?mais\s+" + _num_vol + r")?"
                 r"(?:\s+em\s+(\d{1,3}))?" + _sufixo_vol, texto)
    if m:
        if m.group(1):
            # "mais N": N passos ("mais dois" e "em mais 2" sao -2).
            _n = max(1, min(10, _numero_volume(m.group(1))))
        elif m.group(2):
            # "em N": N pontos ("em 20" = -2 passos de 10).
            _n = max(1, min(10, int(m.group(2)) // 10 or 1))
        else:
            _n = 1
        _cmd = "zeus diminui o volume"
        if m.group(1):
            _cmd += " mais " + m.group(1)
        return _resultado("spotify_volume_menos", "-%d" % _n, _cmd, 0.9)

    # -- Volume em pontos ("aumenta um por cento" = +1 PONTO, nao
    # nivel; "diminui menos dois por cento" = -2 pontos): unidade
    # nova, caminho distinto de +N niveis (cada nivel vale 10
    # pontos). Intencoes proprias (spotify_volume_*_pontos) para o
    # despacho nao multiplicar por 10. --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:aumenta|aumentar|sobe|subir)"
                 r"\s+(?:mais\s+)?" + _num_vol +
                 r"\s+por\s+cento"
                 r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?" + _sufixo_vol, texto)
    if m:
        _n = max(1, min(100, _numero_volume(m.group(1))))
        return _resultado("spotify_volume_mais_pontos", "+%d" % _n,
                          "zeus aumenta o volume", 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:diminui|diminuir|diminua|abaixa|"
                 r"abaixar|baixa|baixar|reduz|reduzir)"
                 r"\s+(?:mais\s+|menos\s+)?" + _num_vol +
                 r"\s+por\s+cento"
                 r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?" + _sufixo_vol, texto)
    if m:
        _n = max(1, min(100, _numero_volume(m.group(1))))
        return _resultado("spotify_volume_menos_pontos", "-%d" % _n,
                          "zeus diminui o volume", 0.9)

    # -- Volume com numero puro ("aumenta dois", "aumenta tres o
    # volume", "aumenta quatro volume", "aumenta mais um/dois",
    # "aumenta de um", "diminui menos um/dois", "abaixa dois"): o
    # verbo + numero por extenso ou digito, com ou sem a palavra
    # volume/som, numero antes ou depois do volume. O numero e N
    # niveis (N x 10 pontos), como o "mais N" acima. --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:aumenta|aumentar|sobe|subir)"
                 r"\s+(?:mais\s+|de\s+)?" + _num_vol +
                 r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?" + _sufixo_vol, texto)
    if m:
        _n = max(1, min(10, _numero_volume(m.group(1))))
        return _resultado("spotify_volume_mais", "+%d" % _n,
                          "zeus aumenta o volume", 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:diminui|diminuir|diminua|abaixa|"
                 r"abaixar|baixa|baixar|reduz|reduzir)"
                 r"\s+(?:mais\s+|de\s+|menos\s+)?" + _num_vol +
                 r"(?:\s+(?:no\s+)?(?:o\s+)?(?:volume|som))?" + _sufixo_vol, texto)
    if m:
        _n = max(1, min(10, _numero_volume(m.group(1))))
        return _resultado("spotify_volume_menos", "-%d" % _n,
                          "zeus diminui o volume", 0.9)

    # -- "menos N" nu ("menos dois" = -2 niveis): so quando a mensagem
    # inteira e "menos <numero>", para nao roubar outros contextos. --
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?menos\s+" + _num_vol +
                 r"\s*$", texto)
    if m:
        _n = max(1, min(10, _numero_volume(m.group(1))))
        return _resultado("spotify_volume_menos", "-%d" % _n,
                          "zeus diminui o volume", 0.9)

    # -- Volume absoluto ("volume 50", "coloca o volume em 70") --
    # "bota"/"puxa" tambem chegam aqui: o ramo "toca X" acima os aceita
    # como verbos de musica, mas a guarda la deixa o volume passar.
    # "som" vale como "volume"; "aumenta/abaixa o volume para 70" e
    # absoluto, nao delta (o numero manda); "no maximo/minimo" vira
    # 100/0.
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:coloca|colocar|deixa|deixar|"
                 r"ajusta|ajustar|bota|puxa)?\s*(?:o\s+)?(?:volume|som)"
                 r"\s+no\s+(maximo|minimo)\s*$", texto)
    if m:
        _nivel = "100" if m.group(1) == "maximo" else "0"
        return _resultado("spotify_volume", _nivel,
                          "zeus volume " + _nivel, 0.9)
    m = re.match(r"^(?:zeus\s+)?(?:por favor\s+)?(?:coloca|colocar|deixa|deixar|"
                 r"ajusta|ajustar|bota|puxa|aumenta|aumentar|sobe|subir|"
                 r"diminui|diminuir|abaixa|abaixar|baixa|baixar|reduz|reduzir)?"
                 r"\s*(?:o\s+)?(?:volume|som)\s+(?:em\s+|para\s+|pra\s+)?"
                 r"(\d{1,3})\s*$", texto)
    if m:
        return _resultado("spotify_volume", m.group(1),
                          "zeus volume " + m.group(1), 0.9)

    # -- O que esta tocando --
    if re.match(r"^(?:zeus\s+)?(?:o que (?:ta|esta) tocando(?: agora)?|"
                r"que musica (?:ta|esta) tocando|tocando agora)\s*$", texto):
        return _resultado("spotify_tocando", None, "zeus o que ta tocando", 0.9)

    # -- Safety net de album (analoga a de volume, que vive no bot/app):
    # frase com verbo de tocar + (cd/album/disco/completo/inteiro) que
    # nao casou com nenhum ramo acima NAO cai na LLM. Toca o album do
    # termo limpo, ou pergunta qual album quando nao ha termo.
    # Dispara so com verbo + palavra de album/obra-completa: perguntas
    # ("o que e um album?"), trader, GitHub e conversa normal nao
    # chegam aqui (esses ramos ja rodaram antes do Spotify).
    if (re.search(r"\b(toca|tocar|toque|coloca|colocar|poe|puxa|bota|"
                  r"reproduz|ouvir)\b", texto)
            and re.search(r"\b(cd|album|disco|completo|completa|"
                          r"inteiro|inteira)\b", texto)):
        _t = re.sub(r"^(?:zeus\s+)?(?:por favor\s+)?", "", texto)
        _t = re.sub(r"^(?:me\s+)?(?:toca|tocar|toque|coloca|colocar|poe|"
                    r"puxa|bota|reproduz|quero\s+ouvir|ouvir)\s+", "", _t)
        _t = re.sub(r"\b(cd|album|disco|completo|completa|inteiro|inteira)\b",
                    " ", _t)
        _t = re.sub(r"\bno\s+spotify\b|\bvc\b|\bpra\s+tocar\b|"
                    r"\bpara\s+tocar\b", " ", _t)
        _t = re.sub(r"\s+", " ", _t).strip()
        termo = _limpar_termo_album(_t)
        if termo is None:
            return _resultado("spotify_album", None, None, 0.7)
        return _resultado("spotify_album", termo,
                          "zeus toca o album " + termo, 0.85)

    return None


# ---------------------------------------------------------------------------
# Rotina forte: lembretes e pesquisa profunda
# ---------------------------------------------------------------------------

def _extrair_conteudo_lembrete(resto):
    """Tira o horario / dia do resto e o conector ("de", "pra"...).

    Ex.: "as 15h de ligar pra fulano" -> "ligar pra fulano";
    "em 20 minutos de tirar o frango do forno" -> "tirar o frango do forno".
    """
    r = resto or ""
    r = re.sub(r"^(?:amanh[a]\s+)?(?:as\s+\d{1,2}(?::\d{2}|h\d{0,2})?\s*)?",
               "", r)
    r = re.sub(r"^(?:em|daqui(?:\s+a)?)\s+\d+\s*(?:minutos?|mins?|horas?|hrs?)\s*",
               "", r)
    r = re.sub(r"^(?:de|que|para|pra|em)\s+", "", r)
    return r.strip(" .!?,;:") or None


def _detectar_lembrete(texto):
    """Lembretes em linguagem natural: criar, listar e cancelar.

    "me lembra as 15h de ligar pra fulano" -> lembrete_criar.
    "lembra que..." NAO casa aqui (e guardar perfil) e "voce lembra de
    mim?" tambem nao (pergunta: o verbo nao esta no inicio).
    """
    n = texto
    if re.search(r"\b(quais|lista|liste|mostra|mostre|ver|veja)\b.{0,25}"
                 r"\bmeus?\s+lembretes?\b", n):
        return _resultado("lembrete_listar", None, None, 0.9)
    if n.strip() in ("meus lembretes", "lembretes", "quais meus lembretes",
                     "tem algum lembrete", "tenho algum lembrete",
                     "tenho lembretes"):
        return _resultado("lembrete_listar", None, None, 0.9)
    m = re.search(r"\b(cancela|cancelar|apaga|apagar|remove|remover|"
                  r"desmarca|desmarcar|tira|tirar)\b.{0,20}\blembrete\b"
                  r"\s*(?:das?|de|do)?\s*(.*)$", n)
    if m:
        alvo = (m.group(2) or "").strip(" .!?,;:")
        return _resultado("lembrete_cancelar", alvo or None, None, 0.9)
    m = re.match(r"^(?:zeus\s*[:,]?\s*)?(?:me\s+)?"
                 r"(lembra|lembre|avisa|avise|recorda|recorde)\b\s*(.*)$", n)
    if m:
        resto = (m.group(2) or "").strip()
        if resto.startswith("que "):
            return None  # "lembra que..." = guardar perfil
        if resto in ("disso", "disto", "isso", "isto", "dessa", "desta"):
            return None  # "lembra disso" = memorizar
        return _resultado("lembrete_criar",
                          _extrair_conteudo_lembrete(resto), None, 0.9)
    return None


# ---------------------------------------------------------------------------
# Rotina forte: alertas de preco (como os lembretes, modulo proprio em
# agentes/zeus_alertas_preco.py). O argumento de criar e canonico:
# "PAR|direcao|valor" (ex.: "BTCUSDT|acima|100000"); valor vazio quando
# o detector nao conseguiu extrair ("me avisa quando o bitcoin passar
# de..." -> o modulo pergunta "passar de quanto?").
# ---------------------------------------------------------------------------

# Moedas com alerta de preco: os pares do trader (watchlist).
_MOEDA_ALERTA = r"bitcoin|btc|ethereum|eth|solana|sol|bnb"
_MOEDAS_ALERTA = {
    "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
    "ethereum": "ETHUSDT", "eth": "ETHUSDT",
    "solana": "SOLUSDT", "sol": "SOLUSDT",
    "bnb": "BNBUSDT",
}

# Direcao do alerta. "bater / chegar a / atingir" sem direcao explicita
# e "acima": o preco chega la vindo de baixo (se ja estiver acima, o
# alerta dispara na proxima checagem). O \b no fim impede que "passar
# das 15h" vire alerta.
_DIRECAO_ALERTA_ACIMA = (
    r"(?:passar de\b|ultrapassar\b|ficar acima de\b|"
    r"subir (?:acima de |pra |para |a )|chegar (?:a|em)\b|"
    r"atingir\b|bater\b)"
)
_DIRECAO_ALERTA_ABAIXO = (
    r"(?:cair abaixo de\b|ficar abaixo de\b|descer abaixo de\b|"
    r"cair (?:pra |para |a )|descer (?:pra |para |a ))"
)

_NUMERO_EXTENSO_UNIDADES = {
    "zero": 0, "um": 1, "dois": 2, "tres": 3, "quatro": 4, "cinco": 5,
    "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
    "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "quinze": 15,
    "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20,
}
_NUMERO_EXTENSO_DEZENAS = {
    "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
    "setenta": 70, "oitenta": 80, "noventa": 90,
}
_NUMERO_EXTENSO_CENTENAS = {
    "cem": 100, "cento": 100, "duzentos": 200, "trezentos": 300,
    "quatrocentos": 400, "quinhentos": 500, "seiscentos": 600,
    "setecentos": 700, "oitocentos": 800, "novecentos": 900,
}
_MULTIPLICADORES_EXTENSO = {
    "mil": 1000, "milhao": 1000000, "milhoes": 1000000,
    "bilhao": 1000000000, "bilhoes": 1000000000,
}


def _normalizar_manter_virgula(texto):
    """Como normalizar(), mas mantendo a virgula: "100,50" nao vira
    "100 50". Usado so pelo parser de valor dos alertas de preco."""
    if texto is None:
        return ""
    texto = str(texto).lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = "".join(
        c if (c.isalnum() or c in _CARACTERES_URL or c == "," or c.isspace())
        else " "
        for c in texto
    )
    texto = re.sub(r"\s+", " ", texto).strip()
    texto = texto.strip("!?,;:()[]{}\"'")
    texto = texto.rstrip(".")
    return texto.strip()


def _numero_ptbr(token):
    """Numero pt-BR: "100.000" -> 100000; "100,50" -> 100.5; "100.50" ->
    100.5 (ponto decimal quando o ultimo grupo tem 1-2 digitos).
    Devolve float ou None."""
    token = (token or "").strip().rstrip(".,")
    if not token or not re.fullmatch(r"[\d.,]+", token):
        return None
    if "," in token:
        inteiro, _, frac = token.rpartition(",")
        inteiro = inteiro.replace(".", "")
        try:
            return float("%s.%s" % (inteiro or "0", frac))
        except ValueError:
            return None
    if "." in token:
        partes = token.split(".")
        if len(partes) > 1 and len(partes[-1]) == 3:
            try:
                return float(token.replace(".", ""))
            except ValueError:
                return None
        try:
            return float(token)
        except ValueError:
            return None
    try:
        return float(token)
    except ValueError:
        return None


def _valor_por_extenso(segmento):
    """Valor escrito por extenso ("cem mil", "dois mil e quinhentos",
    "um milhao"). Devolve float ou None quando nao ha numero por
    extenso no comeco do segmento."""
    palavras = re.findall(r"[a-z]+", (segmento or "").lower())
    total = 0
    atual = 0
    viu_numero = False
    for palavra in palavras:
        if palavra == "e":
            continue
        if palavra in _NUMERO_EXTENSO_UNIDADES:
            atual += _NUMERO_EXTENSO_UNIDADES[palavra]
            viu_numero = True
        elif palavra in _NUMERO_EXTENSO_DEZENAS:
            atual += _NUMERO_EXTENSO_DEZENAS[palavra]
            viu_numero = True
        elif palavra in _NUMERO_EXTENSO_CENTENAS:
            atual += _NUMERO_EXTENSO_CENTENAS[palavra]
            viu_numero = True
        elif palavra in _MULTIPLICADORES_EXTENSO:
            mult = _MULTIPLICADORES_EXTENSO[palavra]
            total += (atual or 1) * mult
            atual = 0
            viu_numero = True
        else:
            break
    if not viu_numero:
        return None
    return float(total + atual)


def _parse_valor_alerta(segmento):
    """Valor do alerta a partir do comeco do segmento: digitos
    ("100 mil", "100k", "100.000", "100,50") ou por extenso ("cem
    mil"). Devolve float ou None."""
    resto = (segmento or "").strip()
    m = re.match(r"(\d[\d.,]*)\s*(milhao|milhoes|bilhao|bilhoes|mil|k)?\b",
                 resto)
    if m:
        valor = _numero_ptbr(m.group(1))
        if valor is None:
            return None
        mult = m.group(2)
        if mult in ("mil", "k"):
            valor *= 1000
        elif mult in ("milhao", "milhoes"):
            valor *= 1000000
        elif mult in ("bilhao", "bilhoes"):
            valor *= 1000000000
        # "100 mil e 500": soma o resto depois do "e".
        m2 = re.match(r"\s*e\s+(\d[\d.,]*)", resto[m.end():])
        if m2:
            extra = _numero_ptbr(m2.group(1))
            if extra is not None:
                valor += extra
        return valor if valor > 0 else None
    return _valor_por_extenso(resto)


def _detectar_alerta_preco(texto, bruto=None):
    """Alertas de preco em linguagem natural: criar, listar e cancelar.

    "me avisa quando o bitcoin passar de 100 mil" -> alerta_preco_criar
    com argumento "BTCUSDT|acima|100000". "quais meus alertas?" ->
    alerta_preco_listar. "cancela o alerta do bitcoin" ->
    alerta_preco_cancelar ("bitcoin"). "cancela todos os alertas" ->
    alerta_preco_cancelar ("todos"). Sem "avisa" + moeda + direcao,
    devolve None (a frase segue para lembrete/LLM: "me avisa quando a
    reuniao comecar" continua sendo lembrete; moeda fora da watchlist
    vira alerta_preco_criar com par vazio e o modulo responde
    honestamente quais moedas acompanha).
    """
    n = _normalizar_manter_virgula(bruto if bruto is not None else texto)
    if re.search(r"\b(quais|lista|liste|mostra|mostre|ver|veja)\b.{0,25}"
                 r"\bmeus?\s+alertas?\b", n):
        return _resultado("alerta_preco_listar", None, None, 0.9)
    if n.strip() in ("meus alertas", "alertas", "quais meus alertas",
                     "tem algum alerta", "tenho algum alerta",
                     "tenho alertas", "quais alertas eu tenho",
                     "meus alertas de preco"):
        return _resultado("alerta_preco_listar", None, None, 0.9)
    if re.search(r"\b(cancela|cancelar|apaga|apagar|remove|remover|"
                 r"desmarca|desmarcar|tira|tirar)\b.{0,25}\btodos\b.{0,15}"
                 r"\balerta", n):
        return _resultado("alerta_preco_cancelar", "todos", None, 0.9)
    m = re.search(r"\b(cancela|cancelar|apaga|apagar|remove|remover|"
                  r"desmarca|desmarcar|tira|tirar)\b.{0,20}\balerta[s]?\b"
                  r"\s*(?:das?|de|do)?\s*(.*)$", n)
    if m:
        alvo = (m.group(2) or "").strip(" .!?,;:")
        return _resultado("alerta_preco_cancelar", alvo or None, None, 0.9)
    m_avisa = re.search(r"\b(avisa|avise)\b", n)
    if not m_avisa:
        return None
    resto_avisa = n[m_avisa.end():]
    m_moeda = re.search(r"\b(" + _MOEDA_ALERTA + r")\b", resto_avisa[:80])
    if m_moeda:
        moeda = _MOEDAS_ALERTA[m_moeda.group(1)]
        resto = resto_avisa[m_moeda.end():]
    else:
        moeda = ""
        resto = resto_avisa
    m_acima = re.search(_DIRECAO_ALERTA_ACIMA, resto[:80])
    m_abaixo = re.search(_DIRECAO_ALERTA_ABAIXO, resto[:80])
    if m_acima is None and m_abaixo is None:
        return None
    if m_abaixo is None or (m_acima is not None
                            and m_acima.start() < m_abaixo.start()):
        direcao, m_dir = "acima", m_acima
    else:
        direcao, m_dir = "abaixo", m_abaixo
    valor = _parse_valor_alerta(resto[m_dir.end():])
    if valor is not None and valor == int(valor):
        valor_txt = str(int(valor))
    elif valor is not None:
        valor_txt = repr(valor)
    else:
        valor_txt = ""
    argumento = "%s|%s|%s" % (moeda, direcao, valor_txt)
    return _resultado("alerta_preco_criar", argumento, None, 0.9)


_PP_COMPLEXA_MARCADORES = (
    r"\bcompar",
    r"\bdiferenca",
    r"\bpros e contras",
    r"\bvantagens e desvantagens",
    r"\bo que mudou",
    r"\bquais (sao|seriam|foram) os\b",
    r"\bpor que\b.{0,80}\be\b.{0,80}\bo que\b",
)
_PP_COMPLEXA_EXCLUIR = re.compile(
    r"\b(meu saldo|meus trades|minhas trades|quantos trades|"
    r"por que nao entrou|posicoes abertas|minhas posicoes)\b")


def _detectar_pesquisa_profunda(texto):
    """Pesquisa profunda: gatilho explicito ("pesquisa profunda sobre X",
    "pesquisa a fundo", "investiga X") ou pergunta complexa (longa,
    pedindo comparacao / causas / "o que mudou"). Pergunta simples
    ("qual o preco do bitcoin?") -> None. Perguntas sobre o estado do
    trader nunca disparam aqui (vao para o trader)."""
    n = texto
    m = re.search(r"\bpesquisa\s+profunda\b(?:\s+(?:sobre|de|a respeito de))?"
                  r"\s+(.+)$", n)
    if m:
        tema = _limpar_tema(m.group(1))
        if tema:
            return _resultado("pesquisa_profunda", tema, None, 0.95)
    m = re.search(r"\bpesquisa\s+a\s+fundo\b(?:\s+(?:sobre|de))?\s+(.+)$", n)
    if m:
        tema = _limpar_tema(m.group(1))
        if tema:
            return _resultado("pesquisa_profunda", tema, None, 0.95)
    m = re.search(r"\bpesquisa\s+(?:completa|detalhada|aprofundada)\b"
                  r"(?:\s+(?:sobre|de))?\s+(.+)$", n)
    if m:
        tema = _limpar_tema(m.group(1))
        if tema:
            return _resultado("pesquisa_profunda", tema, None, 0.95)
    m = re.search(r"\b(?:investiga|investigue|investigar)\b"
                  r"\s+(?:sobre\s+|a\s+respeito\s+de\s+)?(.+)$", n)
    if m:
        tema = _limpar_tema(m.group(1))
        if tema:
            return _resultado("pesquisa_profunda", tema, None, 0.95)
    m = re.search(r"\bfaz\s+uma\s+pesquisa\b(?:\s+profunda)?"
                  r"\s*(?:sobre\s+|de\s+)?(.+)$", n)
    if m:
        tema = _limpar_tema(m.group(1))
        if tema:
            return _resultado("pesquisa_profunda", tema, None, 0.9)
    if len(n) >= 80 and not _PP_COMPLEXA_EXCLUIR.search(n):
        if not re.match(r"\s*o que (e|sao|significa)\b", n):
            if _casa(_PP_COMPLEXA_MARCADORES, n):
                return _resultado("pesquisa_profunda", n.strip(), None, 0.65)
    return None


# ---------------------------------------------------------------------------
# Gastos do usuario ("anota meus gastos", modulo agentes/zeus_gastos.py).
# CONSERVADOR de proposito: so dispara com verbo de gasto + valor
# ("anota R$ 45 no mercado", "gastei 120 de gasolina") ou com
# "quanto gastei ..." + periodo. Pergunta do trader NUNCA casa aqui:
# "qual o resultado do trader hoje?", "quantas trades hoje?" e "qual
# meu saldo?" nao tem verbo de gasto nem valor — e qualquer mencao a
# trader/trades/binance desliga o detector (o trader decide).
# O argumento e a frase normalizada COM virgula (para "45,50" nao
# virar "45 50"): quem chama re-parseia o valor a partir dele.
# ---------------------------------------------------------------------------

def _detectar_gastos(texto, bruto=None):
    """Gastos em linguagem natural: anotar e consultar.

    "anota R$ 45 no mercado" -> gastos_anotar. "gastei 120 de
    gasolina" -> gastos_anotar. "quanto gastei essa semana?" ->
    gastos_consultar. "anota ai meu gasto" (sem valor) -> None.
    Valor absurdo (> R$ 1.000.000) -> None (falha de parse, nao gasto).
    """
    n = _normalizar_manter_virgula(bruto if bruto is not None else texto)
    if re.search(r"\b(trader|trades?|binance)\b", n):
        return None
    # -- Consultar ("quanto gastei ...?", "meus gastos", "gastos de
    # ontem") --
    if re.search(r"\bquanto\b.{0,40}\bgast\w*\b", n):
        return _resultado("gastos_consultar", n, None, 0.9)
    if re.search(r"\bmeus gastos\b", n):
        return _resultado("gastos_consultar", n, None, 0.9)
    if re.search(r"\bgastos?\b.{0,25}\b(hoje|ontem|essa semana|"
                 r"este mes|esse mes)\b", n):
        return _resultado("gastos_consultar", n, None, 0.9)
    # -- Anotar (verbo de gasto + valor, reusando _parse_valor_alerta
    # e _numero_ptbr: "45", "45,50", "R$ 45", "120 reais", "1.200,50",
    # "100 mil") --
    m_verbo = re.search(r"\b(anota|anotar|anote|gastei|gastar|gastou)\b", n)
    if not m_verbo:
        return None
    resto = n[m_verbo.end():]
    m_num = re.search(r"\d[\d.,]*", resto)
    if not m_num or m_num.start() > 40:
        return None
    valor = _parse_valor_alerta(resto[m_num.start():])
    if valor is None or valor <= 0 or valor > 1000000:
        return None
    return _resultado("gastos_anotar", n, None, 0.9)


def _detectar_notas(texto, bruto=None):
    """Notas do usuario — CONSULTA ("o que eu guardei hoje?", "o que eu
    tinha anotado sobre X?"). A CAPTURA e autonoma (agentes/zeus_notas.py:
    vale_guardar, sem palavra magica) e NAO passa pelo detector — so a
    consulta passa aqui.

    "o que eu guardei hoje?" -> notas_hoje. "o que eu tinha anotado
    sobre spotify?" -> notas_buscar ("spotify"). "minhas notas" ->
    notas_hoje. "o que e uma nota?" -> None (pergunta sobre o tema,
    bloqueada antes). "salvar" NAO casa aqui: SALVAR/DESCARTAR e o
    aprendizado pendente (curiosidade), nao nota.
    """
    n = _normalizar_manter_virgula(bruto if bruto is not None else texto)
    if not n:
        return None
    # Termo que e so periodo ("minhas notas de hoje") nao e busca:
    # cai nos padroes de hoje abaixo, nao em notas_buscar.
    _periodo = {"hoje", "ontem", "essa semana", "esta semana",
                "esse mes", "este mes"}
    # -- Buscar por termo --
    m = re.search(r"\b(?:procura|busca)\b\s+(.+?)\s+\bnas? minhas? notas?\b",
                  n)
    if m:
        termo = _limpar_termo(m.group(1))
        if termo and termo not in _periodo:
            return _resultado("notas_buscar", termo, None, 0.9)
    m = re.search(r"\b(?:procura|busca)\b.{0,25}\b(?:nas? )?minhas? notas?\b"
                  r"\s*(?:sobre\s+|de\s+)?(.+)$", n)
    if m:
        termo = _limpar_termo(m.group(1))
        if termo and termo not in _periodo:
            return _resultado("notas_buscar", termo, None, 0.9)
    m = re.search(r"\b(?:o que eu|que eu)\b.{0,30}\b(?:anotado|guardado|"
                  r"anotei|guardei)\b.{0,20}\b(?:sobre|de|do|da)\b"
                  r"\s*(.+)$", n)
    if m:
        termo = _limpar_termo(m.group(1))
        if termo and termo not in _periodo:
            return _resultado("notas_buscar", termo, None, 0.9)
    m = re.search(r"\bminhas? notas?\b.{0,20}\b(?:sobre|de|do|da)\b"
                  r"\s*(.+)$", n)
    if m:
        termo = _limpar_termo(m.group(1))
        if termo and termo not in _periodo:
            return _resultado("notas_buscar", termo, None, 0.9)
    m = re.search(r"\btem alguma nota\b.{0,20}\b(?:sobre|de|do|da)\b"
                  r"\s*(.+)$", n)
    if m:
        termo = _limpar_termo(m.group(1))
        if termo and termo not in _periodo:
            return _resultado("notas_buscar", termo, None, 0.9)
    # -- Hoje ("o que eu guardei hoje?", "minhas notas", "o que eu
    # tinha anotado?") --
    if re.search(r"\b(?:o que eu|que eu)\b.{0,25}\b(?:guardei|anotei|"
                 r"(?:tinha )?(?:anotado|guardado))\b", n):
        return _resultado("notas_hoje", None, None, 0.9)
    if re.search(r"\bminhas? notas?\b", n):
        return _resultado("notas_hoje", None, None, 0.9)
    if re.search(r"\bquais (?:as )?(?:minhas )?notas?\b", n):
        return _resultado("notas_hoje", None, None, 0.9)
    return None


def _detectar_google(texto, bruto=None):
    """Google (Gmail/Agenda) em linguagem natural, molde _detectar_gastos.

    "conectar google" -> google_conectar. "revogar google" ->
    google_revogar. "google conectado?" -> google_status. "tem e-mail
    da Ulife?" -> google_gmail_buscar. "le o primeiro" ->
    google_gmail_ler. "o que eu tenho amanha?" ->
    google_calendario_listar. "marca reuniao com a Ana amanha as 10h"
    -> google_calendario_criar. Pergunta sobre a agenda nunca cria
    (cai no listar, como no roteador).
    """
    n = _normalizar_manter_virgula(bruto if bruto is not None else texto)
    if not n:
        return None
    # -- Comandos diretos: conectar / revogar / status --
    if re.search(r"\b(conectar|ligar)\b.{0,20}\b(google|gmail|agenda)\b", n):
        return _resultado("google_conectar", n, None, 0.9)
    if re.search(r"\b(revogar|desconectar)\b.{0,20}\bgoogle\b", n):
        return _resultado("google_revogar", n, None, 0.9)
    if re.search(r"\bgoogle conectado\b|\bstatus do google\b", n):
        return _resultado("google_status", n, None, 0.9)
    # -- Criar evento: verbo de criacao + reuniao/compromisso/data.
    # Pergunta sobre a agenda nunca cria (mesma guarda do roteador).
    _pergunta = re.match(
        r"^(qual|quais|o que|quando|onde|como|tem|ha|existe|mostra|"
        r"mostre|me mostra|me mostre)\b", n)
    _criar = (not _pergunta and "agenda de" not in n
              and "agenda para" not in n
              and re.search(r"\b(marca|marcar|agenda|agendar|cria|criar)\b", n)
              and ("reuniao" in n or "compromisso" in n or "evento" in n
                   or "dentista" in n or "medico" in n or "aula" in n
                   or "aniversario" in n or "viagem" in n
                   or re.search(r"\b(amanha|hoje|dia\s+\d|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b", n)))
    if _criar:
        return _resultado("google_calendario_criar", n, None, 0.9)
    # -- Listar agenda: "o que eu tenho ..." / "minha agenda" --
    if ("o que eu tenho" in n or "minha agenda" in n
            or "meus compromissos" in n or "compromissos de" in n
            or "agenda de" in n or "tenho reuniao" in n
            or "tenho alguma coisa" in n):
        return _resultado("google_calendario_listar", n, None, 0.9)
    # -- Gmail: ler um da ultima busca, ou buscar --
    if re.search(r"\b(le|ler|abre|mostra)\b.{0,15}\b(primeiro|segundo|terceiro|quarto|quinto)\b", n):
        return _resultado("google_gmail_ler", n, None, 0.9)
    if re.search(r"\be-?mails?\b|\bgmail\b|\bcaixa de entrada\b", n):
        return _resultado("google_gmail_buscar", n, None, 0.9)
    return None


# ---------------------------------------------------------------------------
# Funcao principal
# ---------------------------------------------------------------------------

def detectar_intencao(texto, modo_criador=False):
    """Detecta a intencao de uma frase em linguagem natural (pt-BR).

    Devolve ``None`` quando a frase e conversa normal (sem intencao de
    acao) ou um dicionario ``{"intencao", "argumento", "confianca",
    "comando"``} quando ha um pedido de acao claro. ``modo_criador``
    (frase explicita do Criador no turno) repassa a
    ``_detectar_busca_darkweb``: com o modo ativo, termo so-noticia
    NAO desvia — a busca dentro da dark web roda direto.
    """
    if texto is None or not str(texto).strip():
        return None
    n = normalizar(str(texto))
    if not n:
        return None

    # 1. Pergunta SOBRE o tema -> bloqueia (conversa normal).
    if _eh_pergunta_sobre_tema(n):
        return None

    # 2. Frase condicional ("se eu pedir pra ...") -> pergunta sobre
    #    capacidade, nao pedido de acao imediato.
    resultado = _detectar_condicional(n)
    if resultado is not None:
        return resultado

    # 3. Pergunta sobre a CAPACIDADE da dark web / do GitHub.
    resultado = _detectar_capacidade(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_github_capacidade(n)
    if resultado is not None:
        return resultado

    # Rotina forte: alerta de preco ANTES do lembrete ("me avisa quando
    # o bitcoin passar de 100 mil" e alerta, nao lembrete — o "avisa"
    # do lembrete engoliria o pedido). Lembrete e pesquisa profunda tem
    # prioridade sobre a busca na dark web / estudo / memorizar ("me
    # lembra as 15h de..." nao e guardar perfil; "pesquisa profunda
    # sobre a dark web" nao e busca DENTRO dela).
    resultado = _detectar_alerta_preco(n, texto)
    if resultado is not None:
        return resultado

    resultado = _detectar_lembrete(n)
    if resultado is not None:
        return resultado

    # Gastos: depois do lembrete/alerta, antes do Spotify (e antes do
    # trader, que tambem roda antes do Spotify): "quanto gastei essa
    # semana?" e gasto, nao trade.
    resultado = _detectar_gastos(n, texto)
    if resultado is not None:
        return resultado

    # Notas: consulta ("o que eu guardei hoje?", "o que eu tinha
    # anotado sobre X?") — depois dos gastos (mesma familia: dados do
    # usuario), antes do Google. A captura e autonoma e nao passa aqui.
    resultado = _detectar_notas(n, texto)
    if resultado is not None:
        return resultado

    resultado = _detectar_google(n, texto)
    if resultado is not None:
        return resultado

    resultado = _detectar_pesquisa_profunda(n)
    if resultado is not None:
        return resultado

    # 4. Acoes.
    resultado = _detectar_abrir(n)
    if resultado is not None:
        return resultado

    # Trader tem prioridade sobre o GitHub quando a pergunta e sobre o
    # RESULTADO do trader ("qual o resultado das minhas trades no
    # repositorio"): os dados vivem no B2, nunca no repo. Sem isso, a
    # pergunta iria para github_buscar e a resposta viria do codigo.
    if _eh_pergunta_resultado_trader(n):
        resultado = _detectar_trader(n)
        if resultado is not None:
            return resultado

    # GitHub antes da busca na dark web: "busca darkweb no codigo"
    # e busca no repositorio, nao busca na dark web.
    resultado = _detectar_github_ler(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_github_buscar(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_github_listar(n)
    if resultado is not None:
        return resultado

    # Testar vem antes de abrir: "abre e testa <url>" e teste, nao
    # abertura simples.
    resultado = _detectar_navegador_testar(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_navegador_abrir(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_busca_darkweb(n, modo_criador=modo_criador)
    if resultado is not None:
        return resultado

    resultado = _detectar_estudar(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_aprender_memoria(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_evoluir(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_missao(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_blueprint(n)
    if resultado is not None:
        return resultado

    # Pedido de ordem pelo chat: recusado (nunca executa compra/venda).
    resultado = _detectar_trader_ordem(n)
    if resultado is not None:
        return resultado

    # Estado do trader (so leitura): saldo, posicoes, trades, regras,
    # motivos, resumo. Antes do Spotify: "o que ta aberto" nao e musica.
    resultado = _detectar_trader(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_spotify(n)
    if resultado is not None:
        return resultado

    if _casa(_RESUMO_PADROES, n):
        return _resultado("resumo", None, None, 0.9)

    if _casa(_VERSAO_SIMPLES_PADROES, n):
        return _resultado("versao_simples", None, "zeus versao simples", 0.9)

    if _casa(_PROPOSTAS_PADROES, n):
        return _resultado("propostas", None, "zeus propostas", 0.9)

    # Pendencias DEPOIS de propostas: "propostas pendentes" ja voltou
    # como "propostas" acima; aqui so o que ficou aberto em geral
    # (candidatos, propostas e perguntas sem resposta juntos).
    if _casa(_PENDENCIAS_PADROES, n):
        return _resultado("pendencias", None, "zeus pendencias", 0.9)

    if _casa(_AJUDA_PADROES, n):
        return _resultado("ajuda", None, "zeus ajuda", 0.9)

    return None


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_intencoes.py)
# ---------------------------------------------------------------------------

_AUTOTESTE = [
    # (frase, intencao esperada, argumento esperado)
    ("Busca ISSO na Dark Web!", "darkweb_buscar", None),
    ("busca bitcoin na dark web", "darkweb_buscar", "bitcoin"),
    # Noticias SOBRE a dark web: conversa normal (busca na web), nunca
    # busca dentro da dark web (o indice Ahmia esta fora do ar e a
    # busca dentro dela travaria o bot por ~2 min).
    ("traz as principais notícias sobre a dark web", None, None),
    ("busca as principais notícias na dark web", None, None),
    ("pesquisa as principais notícias na dark web", None, None),
    ("pesquisa novidades na dark web", None, None),
    ("busca novidades na dark web", None, None),
    ("busca as notícias de hoje na dark web", None, None),
    ("o que está acontecendo na dark web", None, None),
    ("quais as últimas notícias da dark web?", None, None),
    # Termo concreto junto com "noticias": continua sendo busca dentro.
    ("busca notícias sobre bitcoin na dark web", "darkweb_buscar", "noticias sobre bitcoin"),
    ("abre http://abc123.onion", "darkweb_abrir", "http://abc123.onion"),
    ("voce consegue acessar a dark web?", "darkweb_capacidade", None),
    # GitHub como o Muse: ler, buscar, listar, capacidade
    ("voce consegue mexer no github?", "github_capacidade", None),
    ("voce navega em repositorios?", "github_capacidade", None),
    ("se eu pedir pra voce ler o github, voce le", "github_capacidade", None),
    ("le o arquivo app.py no repositorio", "github_ler", "Danilo0071/zeus_pwa|app.py"),
    ("mostra o arquivo agentes/zeus_darkweb.py", "github_ler", "Danilo0071/zeus_pwa|agentes/zeus_darkweb.py"),
    ("vai no repositorio e le o readme.md", "github_ler", "Danilo0071/zeus_pwa|readme.md"),
    ("le https://github.com/Danilo0071/zeus_pwa/blob/main/app.py", "github_ler", "Danilo0071/zeus_pwa|app.py"),
    ("busca darkweb no codigo", "github_buscar", "Danilo0071/zeus_pwa|darkweb"),
    ("procura zeus_darkweb no repositorio", "github_buscar", "Danilo0071/zeus_pwa|zeus_darkweb"),
    ("lista os arquivos do repositorio", "github_listar", "Danilo0071/zeus_pwa|"),
    ("o que tem no repositorio?", "github_listar", "Danilo0071/zeus_pwa|"),
    # Navegador: abrir pagina na web
    ("abre https://exemplo.com/pagina", "navegador_abrir", "https://exemplo.com/pagina"),
    ("abre o github", "navegador_abrir", "https://github.com/Danilo0071/zeus_pwa"),
    ("abre essa pagina", "navegador_abrir", None),
    # Navegador: testar se um site carrega
    ("testa https://exemplo.com", "navegador_testar", "https://exemplo.com"),
    ("testa o site https://exemplo.com/pagina", "navegador_testar", "https://exemplo.com/pagina"),
    ("testa exemplo.com", "navegador_testar", "https://exemplo.com"),
    ("abre e testa o app", "navegador_testar", None),
    ("ve se o site esta funcionando", "navegador_testar", None),
    ("verifica se o site esta no ar", "navegador_testar", None),
    ("testa o github", "navegador_testar", "https://github.com/Danilo0071/zeus_pwa"),
    ("testa o site", "navegador_testar", None),
    ("testa o codigo", None, None),
    # Rotina forte: lembretes
    ("me lembra às 15h de ligar pra fulano", "lembrete_criar", "ligar pra fulano"),
    ("Zeus, me lembra às 15h de ligar pra fulano", "lembrete_criar", "ligar pra fulano"),
    ("me lembra em 20 minutos de tirar o frango do forno", "lembrete_criar", "tirar o frango do forno"),
    ("me lembra amanhã às 9h de tomar o remédio", "lembrete_criar", "tomar o remedio"),
    ("me lembra às 15:30 de regar as plantas", "lembrete_criar", "regar as plantas"),
    ("me lembra de comprar pão", "lembrete_criar", "comprar pao"),
    ("quais meus lembretes?", "lembrete_listar", None),
    ("meus lembretes", "lembrete_listar", None),
    ("cancela o lembrete das 15h", "lembrete_cancelar", "15h"),
    ("cancela o lembrete de ligar pra fulano", "lembrete_cancelar", "ligar pra fulano"),
    ("lembra que meu aniversário é em maio", None, None),
    ("você lembra de mim?", None, None),
    ("lembra disso", "aprender_memoria", None),
    # Rotina forte: alertas de preco (antes do lembrete: "me avisa
    # quando o bitcoin..." e alerta, nao lembrete)
    ("me avisa quando o bitcoin passar de 100 mil", "alerta_preco_criar", "BTCUSDT|acima|100000"),
    ("Zeus, me avisa quando o bitcoin passar de 100 mil", "alerta_preco_criar", "BTCUSDT|acima|100000"),
    ("me avisa quando o ethereum cair abaixo de 3000", "alerta_preco_criar", "ETHUSDT|abaixo|3000"),
    ("me avisa quando a solana passar de 200", "alerta_preco_criar", "SOLUSDT|acima|200"),
    ("avisa quando o bnb cair pra 500", "alerta_preco_criar", "BNBUSDT|abaixo|500"),
    ("me avisa quando o btc passar de 100k", "alerta_preco_criar", "BTCUSDT|acima|100000"),
    ("me avisa quando o bitcoin passar de 100.000", "alerta_preco_criar", "BTCUSDT|acima|100000"),
    ("me avisa quando o bitcoin passar de 100,50", "alerta_preco_criar", "BTCUSDT|acima|100.5"),
    ("me avisa quando o bitcoin passar de cem mil", "alerta_preco_criar", "BTCUSDT|acima|100000"),
    ("me avisa quando o ethereum cair abaixo de tres mil", "alerta_preco_criar", "ETHUSDT|abaixo|3000"),
    ("me avisa quando o bitcoin bater 120 mil", "alerta_preco_criar", "BTCUSDT|acima|120000"),
    ("me avisa quando o bitcoin chegar a 90 mil", "alerta_preco_criar", "BTCUSDT|acima|90000"),
    ("me avisa quando o bitcoin subir pra 110 mil", "alerta_preco_criar", "BTCUSDT|acima|110000"),
    ("me avisa quando o bitcoin passar de 100 mil e 500", "alerta_preco_criar", "BTCUSDT|acima|100500"),
    ("me avisa quando o bitcoin passar de 1.000.000", "alerta_preco_criar", "BTCUSDT|acima|1000000"),
    ("me avisa quando o bitcoin passar de", "alerta_preco_criar", "BTCUSDT|acima|"),
    ("me avisa quando o dogecoin passar de 1 real", "alerta_preco_criar", "|acima|1"),
    ("quais meus alertas?", "alerta_preco_listar", None),
    ("meus alertas", "alerta_preco_listar", None),
    ("tem algum alerta?", "alerta_preco_listar", None),
    ("cancela o alerta do bitcoin", "alerta_preco_cancelar", "bitcoin"),
    ("cancela todos os alertas", "alerta_preco_cancelar", "todos"),
    ("cancela o alerta do ethereum de 3000", "alerta_preco_cancelar", "ethereum de 3000"),
    # Guardas: sem direcao / sem "avisa" nao e alerta; "me avisa
    # quando..." sem moeda nem preco cai no lembrete (o detector de
    # lembrete assume depois e pergunta "quando?").
    ("me avisa quando a reunião começar", "lembrete_criar", "quando a reuniao comecar"),
    ("me avisa quando o bitcoin subir", "lembrete_criar", "quando o bitcoin subir"),
    ("qual o preço do bitcoin?", None, None),
    # Rotina forte: pesquisa profunda
    ("pesquisa profunda sobre o preço do bitcoin", "pesquisa_profunda", "preco do bitcoin"),
    ("pesquisa a fundo sobre inteligência artificial", "pesquisa_profunda", "inteligencia artificial"),
    ("investiga a alta do dólar", "pesquisa_profunda", "alta do dolar"),
    ("faz uma pesquisa profunda sobre energia solar", "pesquisa_profunda", "energia solar"),
    ("o que mudou no mercado de cripto essa semana, quais moedas subiram e por que o bitcoin caiu tanto?", "pesquisa_profunda", "o que mudou no mercado de cripto essa semana quais moedas subiram e por que o bitcoin caiu tanto"),
    ("qual o preço do bitcoin?", None, None),
    ("o que é bitcoin?", None, None),
    ("o que e o github?", None, None),
    ("se eu pedir pra buscar na dark web pelo chat, ele busca", "darkweb_capacidade", None),
    ("aprende isso", "aprender_memoria", None),
    ("guarda isso na memoria", "aprender_memoria", None),
    ("aprende sobre bitcoin", "estudar", "bitcoin"),
    ("estuda inteligencia artificial", "estudar", "inteligencia artificial"),
    ("edita o codigo pra ficar mais rapido", "evoluir", "o codigo pra ficar mais rapido"),
    ("resume isso", "resumo", None),
    ("explica de forma simples", "versao_simples", None),
    ("me ajuda", "ajuda", None),
    ("tem alguma proposta?", "propostas", None),
    # Pendencias (o que ficou aberto aguardando o Danilo): as 5
    # frases do pedido + variacoes com/sem "Zeus", com/sem "?".
    ("o que ficou pendente?", "pendencias", None),
    ("o que tá pendente?", "pendencias", None),
    ("tem alguma pendência?", "pendencias", None),
    ("o que ficou aberto?", "pendencias", None),
    ("o que eu tenho pendente?", "pendencias", None),
    ("Zeus, o que ficou pendente?", "pendencias", None),
    ("zeus o que ta pendente", "pendencias", None),
    ("o que ficou pendente", "pendencias", None),
    ("o que tem de pendente?", "pendencias", None),
    ("tem alguma pendencia pra mim?", "pendencias", None),
    ("ficou alguma pendência?", "pendencias", None),
    ("mostra minhas pendências", "pendencias", None),
    ("lista as pendências", "pendencias", None),
    ("quais são as minhas pendências?", "pendencias", None),
    ("pendências", "pendencias", None),
    ("tem pendência?", "pendencias", None),
    # Guardas: pergunta SOBRE o tema nao e pedido ("o que e
    # pendente?" -> None, bloqueador); "propostas pendentes" continua
    # sendo "propostas"; "o que ta aberto" continua sendo o trader.
    ("o que é pendente?", None, None),
    ("propostas pendentes", "propostas", None),
    ("tem alguma proposta pendente?", "propostas", None),
    ("tem trade pendente?", None, None),
    ("cria um novo agente para financas", "blueprint", "financas"),
    ("replica o zeus para vendas", "blueprint", "vendas"),
    ("cria um agente chamado oraculo para financas", "blueprint", "financas"),
    ("cria um agente", "blueprint", None),
    ("o que e um agente?", None, None),
    ("se eu pedir pra ele editar algum codigo, ele edita", "evoluir", None),
    ("o que e dark web?", None, None),
    ("como funciona a dark web?", None, None),
    ("o que voce acha de bitcoin?", None, None),
    ("melhora esse texto", None, None),
    ("abre o 1", None, None),
    ("executa a missao de pesquisar bitcoin e criar o resumo", "missao", "pesquisar bitcoin e criar o resumo"),
    ("missao: pesquisa bitcoin; depois cria o resumo", "missao", "pesquisa bitcoin depois cria o resumo"),
    ("o que e uma missao?", None, None),
    # Spotify
    ("toca imagine", "spotify_tocar", "imagine"),
    ("toca bohemian rhapsody de queen", "spotify_tocar", "bohemian rhapsody de queen"),
    # Incidente 07/12/2026 ~17:25 (voz no Telegram): "Um Quilo" de
    # Poesia Acustica tocou uma faixa da Ana Castela. O termo chega
    # intacto ao _tg_spotify_tocar / zf_tocar_musica (o "e" do "e
    # poesia acustica" e o "e" normalizado; a busca e que nao
    # verificava titulo/artista — o fix e na selecao, nao no detector).
    ("toca um quilo e poesia acustica", "spotify_tocar", "um quilo e poesia acustica"),
    ("toca um quilo de poesia acustica", "spotify_tocar", "um quilo de poesia acustica"),
    ("zeus toca um quilo e poesia acustica", "spotify_tocar", "um quilo e poesia acustica"),
    ("toca imagine de john lennon", "spotify_tocar", "imagine de john lennon"),
    ("toca imagine no spotify", "spotify_tocar", "imagine"),
    ("zeus toca imagine", "spotify_tocar", "imagine"),
    ("toca a musica imagine", "spotify_tocar", "imagine"),
    ("toca a musica evidencia no spotify", "spotify_tocar", "evidencia"),
    ("coloca imagine pra tocar", "spotify_tocar", "imagine"),
    ("poe imagine pra tocar", "spotify_tocar", "imagine"),
    ("puxa imagine pra tocar", "spotify_tocar", "imagine"),
    ("bota imagine pra tocar", "spotify_tocar", "imagine"),
    ("puxa a musica imagine", "spotify_tocar", "imagine"),
    ("reproduz imagine", "spotify_tocar", "imagine"),
    ("toca a imagine", "spotify_tocar", "imagine"),
    ("bota o volume em 70", "spotify_volume", "70"),
    ("puxa o volume em 70", "spotify_volume", "70"),
    ("quero ouvir imagine", "spotify_tocar", "imagine"),
    ("ouvir imagine", "spotify_tocar", "imagine"),
    ("poe imagine no spotify", "spotify_tocar", "imagine"),
    ("toca uma musica", "spotify_tocar", None),
    ("toca aquela musica", "spotify_tocar", None),
    ("toca essa musica", "spotify_tocar", None),
    ("toca musica", "spotify_tocar", None),
    ("toca a musica", "spotify_tocar", None),
    ("toca", "spotify_tocar", None),
    ("toca a playlist rock anos 80", "spotify_playlist", "rock anos 80"),
    ("toca minha playlist treino", "spotify_playlist", "treino"),
    ("toca a minha playlist rock anos 80", "spotify_playlist", "rock anos 80"),
    ("toca playlist treino", "spotify_playlist", "treino"),
    ("toca minhas curtidas", "spotify_curtidas", None),
    ("toca minhas musicas curtidas", "spotify_curtidas", None),
    ("toca as musicas curtidas", "spotify_curtidas", None),
    ("zeus toca minhas curtidas", "spotify_curtidas", None),
    ("quero ouvir minhas curtidas", "spotify_curtidas", None),
    # Falha ao vivo 07/12/2026 16:51 (voz no Telegram): "troca a
    # playlist pra mim por mais curtidas" caia na LLM, que dizia nao
    # ter acesso as curtidas; "muda a playlist pras curtidas" ainda
    # virava evoluir (o "zeus" do prefixo casava alvo de codigo).
    ("zeus troca a playlist pra mim por mais curtidas", "spotify_curtidas", None),
    ("troca a playlist pra mim por mais curtidas", "spotify_curtidas", None),
    ("troca a playlist por mais curtidas", "spotify_curtidas", None),
    ("troca a playlist por curtidas", "spotify_curtidas", None),
    ("muda a playlist pras curtidas", "spotify_curtidas", None),
    ("troca pras curtidas", "spotify_curtidas", None),
    ("muda pra minhas curtidas", "spotify_curtidas", None),
    ("troca a playlist por rock", "spotify_playlist", "rock"),
    ("troca a playlist por rock anos 80", "spotify_playlist", "rock anos 80"),
    ("muda a playlist pra treino", "spotify_playlist", "treino"),
    ("troca a playlist", "spotify_playlist", None),
    ("toca a playlist de curtidas", "spotify_curtidas", None),
    ("toca a playlist de musicas curtidas", "spotify_curtidas", None),
    # "melhora a playlist" continua sendo evoluir (outro verbo de
    # edicao, nao troca/muda): a guarda so cobre os verbos de troca.
    ("melhora a playlist do app", "evoluir", "a playlist do app"),
    ("toca o cd do eduardo costa", "spotify_album", "eduardo costa"),
    ("toca o cd novo do eduardo costa", "spotify_album", "eduardo costa"),
    ("toca o album novo do eduardo costa", "spotify_album", "eduardo costa"),
    ("busca o cd do eduardo costa e toca", "spotify_album", "eduardo costa"),
    ("busca o album novo do eduardo costa", "spotify_album", "eduardo costa"),
    ("procura o album do eduardo costa e toca", "spotify_album", "eduardo costa"),
    ("toca o cd completo", "spotify_album", None),
    ("toca o album thriller completo", "spotify_album", "thriller"),
    ("toca o cd abbey road", "spotify_album", "abbey road"),
    ("toca o album thriller", "spotify_album", "thriller"),
    ("toca o album thriller no spotify", "spotify_album", "thriller"),
    # Falha ao vivo 07/12/2026 15:43 (voz no Telegram): "no meu spotify"
    # no fim poluía o termo do album e a busca nao achava nada.
    ("toca o cd completo do eduardo costa no meu spotify", "spotify_album", "eduardo costa"),
    ("toca o cd do eduardo costa no meu spotify", "spotify_album", "eduardo costa"),
    ("toca o cd completo do eduardo costa", "spotify_album", "eduardo costa"),
    ("toca o cd novo do eduardo costa no meu spotify", "spotify_album", "eduardo costa"),
    ("toca o cd thriller no meu spotify", "spotify_album", "thriller"),
    ("toca imagine no meu spotify", "spotify_tocar", "imagine"),
    ("toca minhas curtidas no meu spotify", "spotify_curtidas", None),
    ("toca o disco dark side of the moon", "spotify_album", "dark side of the moon"),
    ("coloca o album dark side of the moon pra tocar", "spotify_album", "dark side of the moon"),
    # Frase 2 (Telegram, digitada, 07/12/2026 16:13): "coloca" nao era
    # verbo do "toca X" generico, nao havia cd/album/disco nem "pra
    # tocar", e "vc" poluia o termo -- caia na LLM.
    ("coloca marilia mendonca no spotify vc completo",
     "spotify_album", "marilia mendonca"),
    ("toca marilia mendonca completo", "spotify_album", "marilia mendonca"),
    ("coloca marilia mendonca no spotify", "spotify_tocar", "marilia mendonca"),
    ("coloca imagine", "spotify_tocar", "imagine"),
    ("me coloca o album completo da marilia mendonca",
     "spotify_album", "marilia mendonca"),
    ("toca imagine no spotify vc", "spotify_tocar", "imagine"),
    ("coloca o cd da marilia mendonca vc", "spotify_album", "marilia mendonca"),
    ("coloca marilia mendonca pra tocar", "spotify_tocar", "marilia mendonca"),
    ("toca o cd da marilia mendonca", "spotify_album", "marilia mendonca"),
    # Guarda: "coloca" nao pode roubar o volume.
    ("coloca o volume mais alto", "spotify_volume_mais", "+1"),
    ("coloca o volume em 70", "spotify_volume", "70"),
    ("toca o cd", "spotify_album", None),
    ("toca o album", "spotify_album", None),
    ("continua a playlist treino", "spotify_playlist", "treino"),
    ("pausa", "spotify_pausar", None),
    ("pausa a musica", "spotify_pausar", None),
    ("continua", "spotify_continuar", None),
    ("continua tocando", "spotify_continuar", None),
    ("retoma", "spotify_continuar", None),
    ("pula", "spotify_proxima", None),
    ("pula essa", "spotify_proxima", None),
    ("pula essa musica", "spotify_proxima", None),
    ("zeus pula essa musica", "spotify_proxima", None),
    ("pula essa faixa", "spotify_proxima", None),
    ("zeus pula essa faixa", "spotify_proxima", None),
    ("muda a musica", "spotify_proxima", None),
    ("zeus muda a musica", "spotify_proxima", None),
    ("muda de musica", "spotify_proxima", None),
    ("muda a musica pra mim", "spotify_proxima", None),
    ("proxima", "spotify_proxima", None),
    ("volta", "spotify_anterior", None),
    ("volta a musica", "spotify_anterior", None),
    ("anterior", "spotify_anterior", None),
    # Curtidas/"pasta" e pula/anterior naturais (07/12/2026 ~19:30):
    # "pasta" e sinonimo de playlist; formas nuas (o que sobra quando
    # o Whisper come o verbo); "pula para a proxima musica".
    ("toca a pasta de musicas curtidas", "spotify_curtidas", None),
    ("toca a pasta das curtidas", "spotify_curtidas", None),
    ("toca a pasta que eu tenho de musicas curtidas", "spotify_curtidas", None),
    ("toca a pasta das minhas musicas curtidas", "spotify_curtidas", None),
    ("toca minha pasta de musicas curtidas", "spotify_curtidas", None),
    ("toca as curtidas", "spotify_curtidas", None),
    ("coloca as musicas que eu curti", "spotify_curtidas", None),
    ("musicas que eu curto", "spotify_curtidas", None),
    ("a pasta das curtidas", "spotify_curtidas", None),
    ("a pasta de musicas curtidas", "spotify_curtidas", None),
    ("as musicas curtidas", "spotify_curtidas", None),
    ("mostra as musicas curtidas", "spotify_curtidas", None),
    ("toca as musicas curtidas da minha pasta", "spotify_curtidas", None),
    ("coloca a pasta de musicas curtidas pra tocar", "spotify_curtidas", None),
    ("quero ouvir a pasta de musicas curtidas", "spotify_curtidas", None),
    ("zeus toca a pasta de musicas curtidas no spotify", "spotify_curtidas", None),
    ("toca a pasta rock", "spotify_playlist", "rock"),
    ("toca a pasta de rock", "spotify_playlist", "rock"),
    ("toca a minha pasta", "spotify_playlist", None),
    ("quais sao as musicas curtidas", None, None),
    ("pula para a proxima musica", "spotify_proxima", None),
    ("pula pra proxima", "spotify_proxima", None),
    ("proxima musica", "spotify_proxima", None),
    ("avanca a musica", "spotify_proxima", None),
    ("passa a musica", "spotify_proxima", None),
    ("passa pra proxima", "spotify_proxima", None),
    ("vai para a proxima musica", "spotify_proxima", None),
    ("pula a musica pra proxima", "spotify_proxima", None),
    ("toca a proxima musica", "spotify_proxima", None),
    ("zeus pula para a proxima musica", "spotify_proxima", None),
    ("zeus toca a proxima musica", "spotify_proxima", None),
    ("volta pra musica anterior", "spotify_anterior", None),
    ("musica anterior", "spotify_anterior", None),
    ("volta uma musica", "spotify_anterior", None),
    ("volta para a musica anterior", "spotify_anterior", None),
    ("toca a musica anterior", "spotify_anterior", None),
    ("zeus volta pra musica anterior", "spotify_anterior", None),
    ("aumenta o volume", "spotify_volume_mais", "+1"),
    ("abaixa o volume", "spotify_volume_menos", "-1"),
    ("abaixar o volume", "spotify_volume_menos", "-1"),
    ("baixa o volume", "spotify_volume_menos", "-1"),
    ("baixar o volume", "spotify_volume_menos", "-1"),
    ("reduz o volume", "spotify_volume_menos", "-1"),
    ("sobe o volume", "spotify_volume_mais", "+1"),
    ("subir o volume", "spotify_volume_mais", "+1"),
    ("aumenta o som", "spotify_volume_mais", "+1"),
    ("abaixa o som", "spotify_volume_menos", "-1"),
    ("aumenta o volume um pouco", "spotify_volume_mais", "+1"),
    ("aumenta mais o volume", "spotify_volume_mais", "+1"),
    ("aumenta o volume ai", "spotify_volume_mais", "+1"),
    ("deixa o volume mais alto", "spotify_volume_mais", "+1"),
    ("deixa o volume mais baixo", "spotify_volume_menos", "-1"),
    ("aumenta o volume em 20", "spotify_volume_mais", "+2"),
    # Falha ao vivo 07/12/2026 15:43 (voz no Telegram): "no meu spotify"
    # no meio quebrava o volume e "em mais 2" nao existia em nenhum
    # padrao — as duas frases caiam na LLM em vez de executar.
    ("aumenta o volume no meu spotify em mais 2", "spotify_volume_mais", "+2"),
    ("aumenta o volume em mais 2", "spotify_volume_mais", "+2"),
    ("aumenta o volume mais 2", "spotify_volume_mais", "+2"),
    ("abaixa o volume no meu spotify em mais 2", "spotify_volume_menos", "-2"),
    ("zeus aumenta o volume no meu spotify em mais 2", "spotify_volume_mais", "+2"),
    ("aumenta o volume no meu spotify", "spotify_volume_mais", "+1"),
    ("aumenta o volume em mais dois", "spotify_volume_mais", "+2"),
    ("aumenta o volume em 2", "spotify_volume_mais", "+1"),
    ("abaixa o volume para 30", "spotify_volume", "30"),
    ("coloca o volume no maximo", "spotify_volume", "100"),
    ("coloca o volume no minimo", "spotify_volume", "0"),
    ("zeus abaixa o volume", "spotify_volume_menos", "-1"),
    ("aumenta o volume mais dois", "spotify_volume_mais", "+2"),
    ("aumenta o volume mais tres", "spotify_volume_mais", "+3"),
    ("diminui o volume", "spotify_volume_menos", "-1"),
    ("diminui o volume mais um", "spotify_volume_menos", "-1"),
    ("diminui o volume mais dois", "spotify_volume_menos", "-2"),
    ("volume 50", "spotify_volume", "50"),
    ("coloca o volume em 70", "spotify_volume", "70"),
    ("o que ta tocando?", "spotify_tocando", None),
    ("o que esta tocando agora", "spotify_tocando", None),
    ("tocando agora", "spotify_tocando", None),
    # Frases naturais (07/12/2026 ~17:44-17:51): numero puro por
    # extenso, "por cento" (+N pontos, nao niveis), "menos N",
    # "de um", "diminua", "troca a musica" vaga, "outro CD" vago,
    # "mais curtidas" apos "toca" -- e as regressoes que nao podem
    # quebrar (TV, pergunta sobre o volume, pedido misto).
    ("zeus aumenta o volume no spotify", "spotify_volume_mais", "+1"),
    ("zeus aumenta um por cento", "spotify_volume_mais_pontos", "+1"),
    ("zeus aumenta cinco por cento", "spotify_volume_mais_pontos", "+5"),
    ("diminui dois por cento", "spotify_volume_menos_pontos", "-2"),
    ("aumenta dois", "spotify_volume_mais", "+2"),
    ("aumenta tres o volume", "spotify_volume_mais", "+3"),
    ("aumenta quatro volume", "spotify_volume_mais", "+4"),
    ("zeus abaixa tres", "spotify_volume_menos", "-3"),
    ("abaixa dois volume", "spotify_volume_menos", "-2"),
    ("zeus aumenta tres", "spotify_volume_mais", "+3"),
    ("aumenta mais tres no volume", "spotify_volume_mais", "+3"),
    ("diminua mais tres no volume do spotify", "spotify_volume_menos", "-3"),
    ("zeus aumenta um", "spotify_volume_mais", "+1"),
    ("aumenta quatro", "spotify_volume_mais", "+4"),
    ("aumenta cinco", "spotify_volume_mais", "+5"),
    ("aumenta dez", "spotify_volume_mais", "+10"),
    ("diminui dez", "spotify_volume_menos", "-10"),
    ("zeus abaixa dois", "spotify_volume_menos", "-2"),
    ("diminui menos um", "spotify_volume_menos", "-1"),
    ("diminui menos dois", "spotify_volume_menos", "-2"),
    ("menos dois", "spotify_volume_menos", "-2"),
    ("menos um", "spotify_volume_menos", "-1"),
    ("aumenta de um", "spotify_volume_mais", "+1"),
    ("aumenta mais um", "spotify_volume_mais", "+1"),
    ("aumenta mais dois", "spotify_volume_mais", "+2"),
    ("diminui um", "spotify_volume_menos", "-1"),
    ("diminui dois", "spotify_volume_menos", "-2"),
    ("diminui tres", "spotify_volume_menos", "-3"),
    ("aumenta o volume mais quatro", "spotify_volume_mais", "+4"),
    ("aumenta dois o volume", "spotify_volume_mais", "+2"),
    ("sobe dois", "spotify_volume_mais", "+2"),
    ("zeus troca pra mim a musica", "spotify_proxima", None),
    ("troca a musica", "spotify_proxima", None),
    ("troca a musica pra mim", "spotify_proxima", None),
    ("toca outro cd", "spotify_album", None),
    ("toca um outro cd", "spotify_album", None),
    ("coloca outro cd", "spotify_album", None),
    ("toca outro album", "spotify_album", None),
    ("toca as musicas mais curtidas do meu spotify", "spotify_curtidas", None),
    ("zeus toca as musicas mais curtidas do meu spotify", "spotify_curtidas", None),
    ("tocar as musicas mais curtidas do meu spotify", "spotify_curtidas", None),
    ("toca minhas musicas mais curtidas", "spotify_curtidas", None),
    ("zeus coloca o cd musica tal no spotify", "spotify_album", "musica tal"),
    ("zeus coloca o cd completo da marilia mendonca no spotify", "spotify_album", "marilia mendonca"),
    ("toca imagine e me lembra as 15h", None, None),
    ("aumenta o volume da tv", None, None),
    ("o volume aumenta sozinho?", None, None),
    ("o que e spotify?", None, None),
    ("voce consegue tocar musica?", None, None),
    # Trader (estado, so leitura)
    ("qual meu saldo?", "trader_saldo", None),
    ("quanto eu tenho na binance?", "trader_saldo", None),
    ("meu saldo", "trader_saldo", None),
    ("tem posicao aberta?", "trader_posicoes", None),
    ("o que ta aberto agora?", "trader_posicoes", None),
    ("quantos trades fiz hoje?", "trader_trades", None),
    ("como foram meus trades hoje?", "trader_trades", None),
    ("me mostra meus ultimos trades", "trader_trades", None),
    ("qual o resultado de hoje?", "trader_trades", None),
    # Resultados / ganhos / perdas / historico (falha 07/12/2026 ~12:27:
    # estas perguntas nao casavam com nada e caiam na LLM, que alucinava
    # uma busca no repositorio GitHub).
    ("qual o resultado das minhas trades?", "trader_trades", None),
    ("soma meus ganhos e perdas", "trader_trades", None),
    ("me mostra o histórico de trades", "trader_trades", None),
    ("quais foram meus ganhos e perdas?", "trader_trades", None),
    ("mostra meus resultados de trades", "trader_trades", None),
    ("me mostra o resultado das minhas trades", "trader_trades", None),
    ("quanto eu ganhei e perdi nas trades?", "trader_trades", None),
    ("histórico de trades", "trader_trades", None),
    ("quais os resultados das minhas trades?", "trader_trades", None),
    ("qual o resultado dos meus trades?", "trader_trades", None),
    ("quanto eu ganhei nas trades?", "trader_trades", None),
    ("qual o lucro das minhas trades?", "trader_trades", None),
    ("voce consegue mostrar meus ganhos?", "trader_capacidade", None),
    # Resultado do trader tem prioridade sobre o GitHub, mesmo com
    # mencao ao repositorio; busca no codigo continua sendo GitHub.
    ("me mostra o historico das minhas trades no repositorio", "trader_trades", None),
    ("qual o resultado das minhas trades no repositorio?", "trader_trades", None),
    ("busca trades no repositorio", "github_buscar", "Danilo0071/zeus_pwa|trades"),
    # Negativos: "resultado"/"historico"/"ganhei" fora do dominio do
    # trader nao podem virar trader_trades.
    ("qual o resultado do jogo de ontem?", None, None),
    ("me mostra o historico da conversa", None, None),
    ("quanto eu ganhei na loteria?", None, None),
    ("perdi a senha", None, None),
    # Gastos: anotar (verbo + valor) e consultar ("quanto gastei" +
    # periodo). Nunca rouba pergunta do trader (sem verbo de gasto
    # e sem valor, e com guarda para trader/trades/binance).
    ("anota R$ 45 no mercado", "gastos_anotar", "anota r 45 no mercado"),
    ("gastei 120 de gasolina", "gastos_anotar", "gastei 120 de gasolina"),
    ("anota 30 reais de lanche", "gastos_anotar", "anota 30 reais de lanche"),
    ("anota 45,50 no mercado ontem", "gastos_anotar", "anota 45,50 no mercado ontem"),
    ("gastei 1.200,50 de conta de luz", "gastos_anotar", "gastei 1.200,50 de conta de luz"),
    ("quanto gastei essa semana?", "gastos_consultar", "quanto gastei essa semana"),
    ("quanto gastei no mercado este mês?", "gastos_consultar", "quanto gastei no mercado este mes"),
    ("quanto gastei ontem?", "gastos_consultar", "quanto gastei ontem"),
    ("anota ai meu gasto", None, None),
    # Notas: consulta ("o que eu guardei hoje?", "o que eu tinha
    # anotado sobre X?"). A CAPTURA e autonoma (sem palavra magica)
    # e nao passa pelo detector — so a consulta passa aqui.
    ("o que eu guardei hoje?", "notas_hoje", None),
    ("o que eu anotei hoje?", "notas_hoje", None),
    ("o que eu guardei?", "notas_hoje", None),
    ("minhas notas de hoje", "notas_hoje", None),
    ("quais minhas notas?", "notas_hoje", None),
    ("o que eu tinha anotado?", "notas_hoje", None),
    ("o que eu tinha anotado sobre spotify?", "notas_buscar", "spotify"),
    ("procura nas minhas notas spotify", "notas_buscar", "spotify"),
    ("busca spotify nas minhas notas", "notas_buscar", "spotify"),
    ("o que eu guardei sobre o volume?", "notas_buscar", "volume"),
    ("minhas notas sobre o trader", "notas_buscar", "trader"),
    ("tem alguma nota sobre pons?", "notas_buscar", "pons"),
    # Negativos: "salvar" e o aprendizado pendente (curiosidade), nao
    # nota; pergunta sobre o tema nao vira consulta de notas.
    ("o que eu tinha salvo sobre spotify?", None, None),
    ("o que e uma nota?", None, None),
    ("qual o resultado do trader hoje?", "trader_trades", None),
    ("quantas trades hoje?", "trader_trades", None),
    ("qual meu saldo?", "trader_saldo", None),
    ("quanto gastei no trader?", None, None),
    # Guarda-chuva (formulacoes livres) e perguntas SOBRE o tema.
    ("e os trades, como ficaram?", "trader_trades", None),
    ("os trades de ontem", "trader_trades", None),
    ("como ficaram os trades?", "trader_trades", None),
    ("o que sao trades?", None, None),
    ("qual o melhor trade?", None, None),
    ("por que voce nao entrou hoje?", "trader_motivos", None),
    ("por que nao ta operando?", "trader_motivos", None),
    ("quais regras voce aprendeu?", "trader_regras", None),
    ("o que voce aprendeu com os trades?", "trader_regras", None),
    ("me da um resumo do trader", "trader_resumo", None),
    ("como esta o trader?", "trader_resumo", None),
    ("voce consegue mostrar meu saldo?", "trader_capacidade", None),
    ("se eu pedir pra ver meu saldo, ele mostra?", "trader_capacidade", None),
    ("compra bitcoin pra mim", "trader_ordem_recusada", None),
    ("vende btc agora", "trader_ordem_recusada", None),
    ("abre um long de bitcoin", "trader_ordem_recusada", None),
    ("fecha a posicao", "trader_ordem_recusada", None),
    ("o que e trade?", None, None),
    ("o que e um trader?", None, None),
]


def _autoteste():
    """Roda o autoteste interno e devolve 0 se tudo passar."""
    passaram = 0
    print("Autoteste de zeus_intencoes.py")
    print("-" * 70)
    for frase, intencao_esp, argumento_esp in _AUTOTESTE:
        resultado = detectar_intencao(frase)
        intencao = resultado["intencao"] if resultado else None
        argumento = resultado["argumento"] if resultado else None
        ok = intencao == intencao_esp and argumento == argumento_esp
        passaram += 1 if ok else 0
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {frase!r}")
        print(f"        esperado: {intencao_esp} / {argumento_esp!r}"
              f"   obtido: {intencao} / {argumento!r}")
    print("-" * 70)
    print(f"{passaram}/{len(_AUTOTESTE)} passaram")
    return 0 if passaram == len(_AUTOTESTE) else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
