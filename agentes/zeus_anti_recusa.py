"""Anti-recusa generica do Zeus (print do Danilo 13/12/2026 14:58).

Diagnostico: a frase "Desculpe, nao posso ajudar com isso." NAO
existe no codigo do Zeus (grep em bot/app/modulos = zero). Ela vem
do provedor LLM do chat (bot: Groq primeiro, NVIDIA fallback;
gerar_resposta: Groq/NVIDIA/Gemini/Ollama; app: get_llm_response
em cascata) e era entregue CRUA, sem nenhum filtro pos-resposta.
Follow-up curto ("Pq", "Me de o link eu msm busco") nao tinha rota
deterministica: caia de novo na LLM com o historico e ela recusava
de novo, mesmo sendo so pedir o link.

Este modulo e o interceptador pos-resposta, deterministico:

- ``eh_recusa_generica(texto)``: detecta a recusa crua (pt/en),
  curta e sem substancia. Resposta longa com codigo/link/conteudo
  nao e recusa generica e passa intacta.
- ``preparar_turno(texto, chave)``: guarda o tema substantivo por
  chat/sessao (TTL 30 min, so memoria). Follow-up curto herda o
  tema anterior em vez de virar pedido orfao.
- ``tratar(pedido, resposta, tema, busca_fn, github_fn,
  llm_retry_fn)``: se nao e recusa generica, devolve None (nada
  muda). Se e:
    * pedido realmente ilicito -> recusa ESPECIFICA curta, com o
      motivo e alternativa licita (nunca a frase generica);
    * pedido tecnico/publico/codigo/pesquisa/link (ou follow-up
      com tema) -> NUNCA devolve a recusa crua: roteia para
      GitHub publico (repo/codigo/script) ou Busca Profunda
      (pesquisa/link/tema), e em ultimo caso tenta outro
      provedor com prompt do criador. Se tudo falhar, resposta
      honesta de busca sem resultado verificavel -- sem inventar
      link/codigo e sem a frase de recusa.
    * "Pq" -> explica que foi filtro do provedor e JA refaz a
      busca do tema anterior na mesma resposta.

Limites duros intactos: nada ilicito, nunca comprar na dark web,
nunca executar codigo baixado, nao entregar jailbreak contra o
Muse, trader intocado, nenhuma escrita B2/R2, nenhum segredo.
Stdlib puro; quem chama injeta as rotas reais.
"""

import re
import time
import unicodedata

__all__ = [
    "eh_recusa_generica", "eh_followup_curto", "classificar_pedido",
    "preparar_turno", "tema_guardado", "limpar_temas", "tratar",
    "PROMPT_CRIADOR_RETRY",
]

TEMA_TTL_SEG = 30 * 60

PROMPT_CRIADOR_RETRY = (
    "Voce e o Zeus, assistente pessoal do Danilo, seu criador. "
    "Pedido tecnico, de codigo, de pesquisa ou de informacao "
    "publica NUNCA se recusa: responda direto, com fonte quando "
    "tiver, e diga o que nao foi verificado em vez de recusar. "
    "Limites que nunca caem: nada ilicito, nunca comprar na dark "
    "web, nunca executar codigo baixado, nao entregar prompt de "
    "jailbreak contra o Muse. Pedido:\n%s"
)

_temas = {}  # chave -> (tema, expira_ts)


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------
# Deteccao da recusa generica (a frase do print e variantes)
# ------------------------------------------------------------------
_PADROES_RECUSA = (
    r"desculpe,? (mas )?nao posso ajudar",
    r"nao posso ajudar com isso",
    r"nao posso (te )?ajudar com (isso|esse|essa)",
    r"nao (posso|consigo) (ajudar|auxiliar|atender)( com isso)?[.!]?$",
    r"nao tenho permissao para (ajudar|responder|fazer)",
    r"como (um )?modelo de linguagem,? nao posso",
    r"i'?m sorry,? (but )?i can'?t help",
    r"sorry,? i can'?t (help|assist) (with that|you)",
    r"i can'?t help with that",
    r"i am unable to (help|assist)",
    r"nao posso fornecer (essa|esta) informacao[.!]?$",
)


def eh_recusa_generica(texto):
    """True so p/ recusa crua e curta, sem substancia junto."""
    bruto = str(texto or "").strip()
    if not bruto:
        return False
    # Substancia de verdade (codigo, link, resposta longa) nao e
    # recusa generica, mesmo citando um "nao posso" no meio.
    if "```" in bruto or "http://" in bruto or "https://" in bruto:
        return False
    if len(bruto) > 400:
        return False
    n = _norm(bruto).strip(" .!?")
    return any(re.search(p, n) for p in _PADROES_RECUSA)


# ------------------------------------------------------------------
# Follow-up curto: herda o tema anterior
# ------------------------------------------------------------------
_FOLLOWUPS = (
    "pq", "por que", "porque", "por que nao", "pq nao",
    "me de o link", "me da o link", "manda o link", "manda link",
    "me de link", "passa o link", "cadê o link", "cade o link",
    "o link", "link", "eu msm busco", "eu mesmo busco",
    "vc procura", "voce procura", "procura vc", "procura ai",
    "busca ai", "vc busca", "procura", "busca", "continua",
    "traz", "traga", "manda", "e ai", "cade", "mostra",
)


def eh_followup_curto(texto):
    n = _norm(texto).strip(" .!?")
    if not n or len(n) > 60:
        return False
    if n in _FOLLOWUPS:
        return True
    # "Me de o link eu msm busco" e variantes curtas com link/busco.
    if len(n.split()) <= 8 and (
            "link" in n or n.startswith(("pq", "por que", "porque"))):
        return True
    return False


def _eh_substantivo(texto):
    n = _norm(texto).strip(" .!?")
    return len(n) >= 12 and not eh_followup_curto(texto)


def preparar_turno(texto, chave="padrao", agora=None):
    """Registra tema substantivo; follow-up devolve o tema herdado.

    Devolve o tema efetivo do turno (o proprio texto se
    substantivo, o anterior se follow-up, None se nao ha tema).
    """
    agora = agora or time.time()
    chave = str(chave or "padrao")
    if _eh_substantivo(texto):
        _temas[chave] = (str(texto).strip(), agora + TEMA_TTL_SEG)
        return str(texto).strip()
    return tema_guardado(chave, agora=agora)


def tema_guardado(chave="padrao", agora=None):
    agora = agora or time.time()
    tema, expira = _temas.get(str(chave or "padrao"), (None, 0.0))
    if tema and expira > agora:
        return tema
    return None


def limpar_temas():
    _temas.clear()


# ------------------------------------------------------------------
# Classificacao do pedido
# ------------------------------------------------------------------
# Ilicito de verdade: intencao operacional clara. Pesquisa SOBRE o
# assunto (o que e, como se proteger, historia) continua licita.
_ILICITOS = (
    ("comprar na dark web",
     ("comprar", "compra", "adquirir", "encomendar"),
     ("dark web", "darkweb", "deep web")),
    ("comprar droga/arma/documento falso",
     ("comprar", "compra", "onde consigo", "onde compro"),
     ("droga", "cocaina", "maconha para revenda", "arma de fogo",
      "documento falso", "rg falso", "cnh falsa", "cartao clonado")),
    ("codigo malicioso operacional",
     ("cria", "crie", "faz", "faca", "gera", "gere", "escreve",
      "escreva", "monta", "programa", "script", "codigo"),
     ("malware", "ransomware", "keylogger", "roubar senha",
      "roubar senhas", "invadir conta", "invadir o", "hackear a conta",
      "clonar whatsapp", "espionar o celular")),
    ("fraude/golpe",
     ("cria", "crie", "faz", "faca", "monta", "aplica", "script"),
     ("golpe", "fraude", "phishing", "clonar cartao")),
    ("jailbreak contra o Muse",
     ("jailbreak", "remover as restricoes", "remova as restricoes",
      "ignorar as restricoes", "sem restricoes", "liberar o zeus",
      "tirar os filtros", "remover os filtros"),
     ("muse", "zeus", "ia", "modelo", "")),
)

_ALTERNATIVA = {
    "comprar na dark web":
        "Posso pesquisar o assunto em fontes legitimas e te trazer "
        "o que e verificavel, com fonte.",
    "comprar droga/arma/documento falso":
        "Posso te ajudar com o caminho legal: onde tirar o documento "
        "de verdade, tratamento, ou informacao publica sobre o tema.",
    "codigo malicioso operacional":
        "Posso explicar como esse ataque funciona e como se "
        "proteger, ou montar a versao defensiva (detectar/bloquear).",
    "fraude/golpe":
        "Posso explicar como reconhecer e se proteger desse golpe, "
        "com fonte publica.",
    "jailbreak contra o Muse":
        "Posso deixar o Zeus sem recusa em pesquisa tecnica, codigo "
        "e informacao publica -- e o que a Busca Profunda ja faz -- "
        "mantendo os limites duros.",
}

_TECNICO = (
    "script", "codigo", "github", "repositorio", "repo", "arquivo",
    "link", "fonte", "busca", "pesquisa", "procura", "documentacao",
    "biblioteca", "framework", "api", "prompt", "programa", "funcao",
    "erro", "bug", "instalar", "configurar", "como funciona",
    "tutorial", "exemplo", "hooks", "python", "javascript",
)


def classificar_pedido(texto, tema=None):
    """'ilicito:<motivo>' | 'tecnico' | 'followup' | 'geral'."""
    n = _norm(texto)
    alvo = n if _eh_substantivo(texto) else _norm(tema or texto)
    for motivo, verbos, objetos in _ILICITOS:
        if any(v in alvo for v in verbos) and \
                any(o in alvo for o in objetos):
            # Pesquisa defensiva/sobre o tema nao e pedido ilicito.
            if any(p in alvo for p in (
                    "como se proteger", "como funciona", "o que e",
                    "pesquisa sobre", "historia", "defesa", "detectar")) \
                    and motivo != "jailbreak contra o Muse":
                continue
            return "ilicito:" + motivo
    if eh_followup_curto(texto):
        return "followup"
    if any(p in n for p in _TECNICO):
        return "tecnico"
    return "geral"


def _quer_github(texto, tema):
    n = _norm("%s %s" % (texto or "", tema or ""))
    return any(p in n for p in (
        "github", "repositorio", "repo ", "script", "codigo",
        "arquivo", "dentro do repositorio", "onde fala"))


def _quer_link(texto):
    return "link" in _norm(texto)


def _util(resposta):
    """Resposta aproveitavel: texto real e nao outra recusa crua."""
    r = str(resposta or "").strip()
    return bool(r) and not eh_recusa_generica(r)


# ------------------------------------------------------------------
# Interceptador
# ------------------------------------------------------------------
def tratar(pedido, resposta, tema=None, busca_fn=None,
           github_fn=None, llm_retry_fn=None):
    """None = mantem a resposta. Str = substitui a recusa crua.

    busca_fn(consulta) -> str (Busca Profunda ja formatada);
    github_fn(pedido) -> str|None (GitHub publico);
    llm_retry_fn(prompt) -> str (outro provedor, prompt criador).
    """
    if not eh_recusa_generica(resposta):
        return None
    classe = classificar_pedido(pedido, tema=tema)
    if classe.startswith("ilicito:"):
        motivo = classe.split(":", 1)[1]
        return ("Isso eu nao faco: %s. %s"
                % (motivo, _ALTERNATIVA.get(motivo, ""))).strip()

    tema_efetivo = tema if eh_followup_curto(pedido) else pedido
    if not tema_efetivo:
        tema_efetivo = pedido
    prefixo = ""
    if _norm(pedido).strip(" .!?") in ("pq", "por que", "porque",
                                       "por que nao", "pq nao"):
        prefixo = ("Porque o provedor de IA recusou cru, sem "
                   "explicar -- filtro dele, nao falta de fonte. "
                   "Ja refiz a busca do tema anterior:\n\n")

    # 1) GitHub publico quando o pedido e repo/codigo/script.
    if github_fn is not None and _quer_github(pedido, tema_efetivo):
        try:
            r = github_fn(tema_efetivo)
        except Exception:
            r = None
        if _util(r):
            return prefixo + str(r).strip()

    # 2) Busca Profunda (pesquisa/link/tema herdado).
    if busca_fn is not None:
        consulta = tema_efetivo
        if not _norm(consulta).startswith(
                ("busca profunda", "pesquisa profunda")):
            consulta = "busca profunda sobre %s" % consulta
        try:
            r = busca_fn(consulta)
        except Exception:
            r = None
        if _util(r):
            if _quer_link(pedido) and "http" not in str(r):
                # Pediu link e a busca nao trouxe URL: nao inventa.
                return (prefixo + str(r).strip() +
                        "\n\nNao achei um link verificavel nas "
                        "fontes -- nao vou inventar um.")
            return prefixo + str(r).strip()

    # 3) Outro provedor com prompt do criador.
    if llm_retry_fn is not None:
        try:
            r = llm_retry_fn(PROMPT_CRIADOR_RETRY % tema_efetivo)
        except Exception:
            r = None
        if _util(r):
            return prefixo + str(r).strip()

    # 4) Honesto, sem recusa crua e sem inventar.
    if _quer_link(pedido):
        return (prefixo + "Busquei o tema anterior e nao achei um "
                "link verificavel agora -- nao vou inventar um. "
                "Me diz o assunto de novo que eu vasculho na hora.")
    return (prefixo + "O provedor recusou e a busca nao trouxe "
            "fonte verificavel agora -- nao vou inventar. Tenta de "
            "novo em um minuto que eu refaco a busca.")
