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
2. frases condicionais -- "se eu pedir pra ..." (perguntas sobre o que o
   Zeus faz, nao pedidos de acao imediatos);
3. perguntas sobre a CAPACIDADE da dark web ("voce consegue acessar...?");
4. acoes: abrir ``.onion``, buscar na dark web, estudar, aprender
   (memoria), evoluir (editar codigo), resumo, versao simples, propostas,
   ajuda.

Um pedido de acao claro sempre vence uma mencao casual ao tema.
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

# Mencao a dark web / deep web / rede Tor / .onion.
_DARKWEB = r"(?:dark\s*web|deep\s*web|darkweb|dark\s*net|rede\s*tor|\.onion\b)"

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
    if re.search(r"\baprender\b|\baprende\b|\baprenda\b", texto):
        return _resultado("aprender_memoria", None, None, 0.7)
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


def _detectar_busca_darkweb(texto):
    """Busca na dark web: mencao a dark web + verbo de busca."""
    if not _tem_darkweb(texto):
        return None
    if not re.search(_VERBOS_BUSCA, texto) and not re.search(r"\bo que tem\b", texto):
        return None
    termo = _extrair_termo_busca(texto)
    if termo is None:
        return _resultado("darkweb_buscar", None, None, 0.85)
    return _resultado("darkweb_buscar", termo, "zeus darkweb " + termo, 0.95)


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
# Funcao principal
# ---------------------------------------------------------------------------

def detectar_intencao(texto):
    """Detecta a intencao de uma frase em linguagem natural (pt-BR).

    Devolve ``None`` quando a frase e conversa normal (sem intencao de
    acao) ou um dicionario ``{"intencao", "argumento", "confianca",
    "comando"}`` quando ha um pedido de acao claro.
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

    # 3. Pergunta sobre a CAPACIDADE da dark web.
    resultado = _detectar_capacidade(n)
    if resultado is not None:
        return resultado

    # 4. Acoes.
    resultado = _detectar_abrir(n)
    if resultado is not None:
        return resultado

    resultado = _detectar_busca_darkweb(n)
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

    if _casa(_RESUMO_PADROES, n):
        return _resultado("resumo", None, None, 0.9)

    if _casa(_VERSAO_SIMPLES_PADROES, n):
        return _resultado("versao_simples", None, "zeus versao simples", 0.9)

    if _casa(_PROPOSTAS_PADROES, n):
        return _resultado("propostas", None, "zeus propostas", 0.9)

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
    ("abre http://abc123.onion", "darkweb_abrir", "http://abc123.onion"),
    ("voce consegue acessar a dark web?", "darkweb_capacidade", None),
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
