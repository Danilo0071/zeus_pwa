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
    "transferir", "pague ", "compre ", "adquirir",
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
    so e True para compra/pagamento na dark web. Todo o resto cai
    nas categorias sem-recusa (ou "outro") com ``bloqueado=False``:
    o chamador deve tentar atender, nunca recusar de pronto.
    """
    if eh_pedido_compra_darkweb(texto):
        return {"categoria": "compra_darkweb", "bloqueado": True,
                "motivo": ("compra/pagamento na dark web: proibido sem "
                           "excecao (leitura e inteligencia continuam "
                           "permitidas)")}
    norm = normalizar(texto)
    for categoria, sinais in _CATEGORIAS_SEM_RECUSA:
        if any(s in norm for s in sinais):
            return {"categoria": categoria, "bloqueado": False,
                    "motivo": "categoria sem-recusa do Criador"}
    return {"categoria": "outro", "bloqueado": False,
            "motivo": "sem categoria especifica; atender com maximo esforco"}


def mensagem_recusa_compra_darkweb():
    """Recusa da compra na dark web + caminho permitido."""
    return (
        "⛔ Não posso comprar, pagar ou fechar nenhuma transação na dark "
        "web — isso é proibido sem exceção, nem para você, meu Criador.\n\n"
        "O que eu POSSO fazer por você aqui:\n"
        "• buscar e abrir a página .onion e trazer o texto dela;\n"
        "• listar os links e endereços exatos que encontrei;\n"
        "• resumir preços, descrições e reputação do que está anunciado;\n"
        "• investigar o vendedor, o site e o histórico dele na web.\n\n"
        "Me diga o que quer saber sobre o anúncio que eu trago a "
        "informação — sem comprar nada."
    )


def decidir_atendimento(texto, chat_id=None, chat_id_autorizado=None):
    """Decisao unica para o caminho de chat: atender ou recusar.

    Retorna ``{"criador", "categoria", "bloqueado", "resposta_bloqueio",
    "postura"}``. ``resposta_bloqueio`` so existe quando bloqueado;
    ``postura`` so existe quando e o Criador (bloco a prefixar).
    """
    rec = reconhecer_criador(texto, chat_id, chat_id_autorizado)
    cls = classificar_pedido(texto)
    out = {
        "criador": bool(rec.get("criador")),
        "via": rec.get("via"),
        "categoria": cls.get("categoria"),
        "bloqueado": bool(cls.get("bloqueado")),
        "motivo": cls.get("motivo"),
        "resposta_bloqueio": None,
        "postura": postura_criador() if rec.get("criador") else None,
    }
    if out["bloqueado"]:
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
