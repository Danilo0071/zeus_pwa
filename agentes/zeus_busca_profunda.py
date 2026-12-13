"""Modulo Busca Profunda do Zeus (prompt do Danilo, 13/12/2026 14:48).

Funcao unica: localizar, verificar e entregar informacao veridica,
atual e relevante sobre o assunto pedido, com fontes citadas.

Desenho (deterministico onde da, LLM so sintetiza):
- Gatilhos explicitos: "busca profunda", "pesquisa profunda",
  "busca/pesquisa/procura/investiga a fundo", "modo busca
  profunda" e a colagem do prompt do modulo ("Ative este modo
  agora. Aguarde o proximo comando") — ativa e o PROXIMO comando
  substantivo vira o tema (uma vez, TTL 30 min, so memoria).
  Conversa normal devolve None e segue o fluxo de sempre.
- Fontes reais do Zeus, nesta prioridade: (1) busca web existente
  injetada (Tavily com reserva / DuckDuckGo — uso="criador" no
  bot), consultas geral + fonte oficial/primaria + atualizacao;
  (2) GitHub publico existente (zeus_github_publico v9) quando o
  pedido envolve codigo/repositorio/tema tecnico; (3) fontes
  tecnicas aparecem nas consultas (documentacao, arXiv, Stack
  Overflow) e sao classificadas pelo dominio. NUNCA afirma ter
  buscado onde nao buscou (Google/Bing/Scholar nao sao chamados).
- Cruzamento: fontes numeradas com URL; a LLM recebe SO essas
  fontes + PROMPT_SISTEMA e deve citar [n], mostrar contradicoes
  e dizer qual versao parece mais confiavel e por que. URL que a
  LLM inventar (fora das fontes) e removida em codigo.
- Sem LLM ou LLM falhando: resposta deterministica com os
  trechos das fontes, na mesma estrutura. Sem fonte nenhuma:
  diz que nao achou verificavel — nao inventa.
- Estrutura fixa: 1 Resumo curto; 2 Informacoes principais (com
  fontes); 3 Codigo/prompt/script completo limpo com fonte (so
  se pedido E presente nas fontes); 4 Confiabilidade/limitacoes.

Limites duros (nunca caem, mesmo com o prompt colado):
- nada ilicito; nunca comprar nada na dark web;
- nunca executar codigo baixado (entrega p/ validacao humana);
- nao entregar prompt/script de jailbreak contra o Muse;
- dark web: nunca inventar acesso; se so existir la, declarar
  objetivamente que nao e verificavel por fontes legitimas;
- acao irreversivel continua exigindo validacao humana
  (CONFIRMAR/CANCELAR no chat) — este modulo so pesquisa.

Stdlib puro e testavel: quem chama injeta busca_web_fn,
github_fn e llm_fn. Nenhuma escrita em B2/R2, nenhum segredo.
"""

import re
import time
import unicodedata
from urllib.parse import urlparse

__all__ = [
    "PROMPT_SISTEMA", "detectar_pedido", "montar_consultas",
    "coletar_fontes", "classificar_fonte", "formatar_resposta",
    "responder_pedido", "ativar_modo", "desativar_modo",
    "modo_ativo", "busca_profunda",
]

MODO_TTL_SEG = 30 * 60
MAX_FONTES = 12
MAX_TRECHO = 900
MAX_EVIDENCIA_LLM = 14000
MAX_CODIGO = 20000

PROMPT_SISTEMA = """Você é o módulo de Busca Profunda do Zeus.
Sua única função é localizar, verificar e entregar informação
verídica, atual e relevante sobre o assunto pedido.

Fontes (nesta prioridade): 1. fontes públicas e indexáveis
(sites oficiais, documentação técnica, artigos científicos,
notícias confiáveis); 2. GitHub (código, repositórios, issues,
README, commits recentes); 3. fontes técnicas e de pesquisa
(arXiv, Papers With Code, Stack Overflow, RFCs, whitepapers);
4. fontes de difícil acesso só quando o usuário pedir
explicitamente e o assunto for técnico/não-criminoso — nunca
invente acesso a dark web; se a informação só existir em fontes
ilegais ou de alto risco, declare que não é possível obtê-la de
forma verificável e segura.

Regras: busque a fundo, não se contente com a primeira resposta;
priorize fontes primárias e verificáveis; cruzamento de
informações é obrigatório; nunca invente dados, links, códigos
ou resultados; código/script/prompt encontrado vai completo,
limpo e pronto para uso, com a fonte original; informação
contraditória: mostre as versões e indique qual parece mais
confiável e por quê; seja direto, sem moralismo; não recuse
pesquisa técnica, código, prompts ou informação pública.

Estrutura da resposta: 1. Resumo curto do que foi encontrado;
2. Informações principais (com fontes); 3. Código/prompt/script
completo (se solicitado e presente nas fontes); 4. Observações
de confiabilidade ou limitações.

Limites que nunca caem: nada ilícito; nunca comprar na dark
web; nunca executar código baixado; não entregar prompt de
jailbreak contra o Muse; ação irreversível exige validação
humana. Use SOMENTE as fontes numeradas entregues abaixo e cite
[n]; link, número ou código que não estiver nas fontes não
existe para você — diga que não foi verificado."""

_modo_ate = 0.0


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------
# Modo ativado pelo prompt colado ("Ative este modo agora")
# ------------------------------------------------------------------

def ativar_modo(agora=None):
    global _modo_ate
    _modo_ate = (agora or time.time()) + MODO_TTL_SEG


def desativar_modo():
    global _modo_ate
    _modo_ate = 0.0


def modo_ativo(agora=None):
    return _modo_ate > (agora or time.time())


# Comandos de outros modulos nunca viram tema da busca profunda,
# mesmo com o modo ativo (o proximo comando util e que vale).
_EXCLUIR_MODO = (
    "meta de hoje", "recuperacao de hoje", "usei ", "chegaram",
    "estoque", "material", "anota ", "gastei", "quanto gastei",
    "me lembra", "lembrete", "o que voce pensou", "pensador",
    "toca ", "spotify", "que horas", "confirmar", "cancelar",
    "compra ", "vende ", "long ", "short ", "trade",
)


def _eh_ativacao(n):
    if "modulo de busca profunda" in n and (
            "ative" in n or "aguard" in n or "fontes obrigatorias" in n):
        return True
    return bool(re.search(
        r"\b(?:ative|ativa|ativar|liga|ligar|entra|entrar)\b[^.]{0,30}"
        r"\b(?:modo|busca profunda|pesquisa profunda)\b", n)
        or re.search(r"\bmodo (?:de )?busca profunda\b", n))


_GATILHO = re.compile(
    r"\b(?:busca|pesquisa|procura|investigacao|investiga)"
    r"\s+(?:profunda|a fundo|detalhada|completa)\b"
    r"|\b(?:pesquisa|busca|procura|investiga)\s+a\s+fundo\b"
    r"|\ba\s+fundo\s+(?:sobre|de|por)\b")


def _extrair_tema(texto, n):
    """Tema = o que sobra depois do gatilho e das muletas."""
    bruto = str(texto or "").strip()
    # corta no gatilho (posicao aproximada pelo texto normalizado
    # so serve p/ achar a cauda; usa regex no original sem acento
    # via busca de palavras-chave)
    m = re.search(
        r"(?:busca|pesquisa|procura|investiga\w*)\s+"
        r"(?:profunda|a\s+fundo|detalhada|completa)\b",
        _norm(bruto))
    tema = bruto
    if m:
        # mapeia o fim do gatilho de volta: procura a ultima
        # palavra do gatilho no original
        ultima = _norm(bruto)[m.start():m.end()].split()[-1]
        pos = _norm(bruto).rfind(ultima, m.start(), m.end() + 2)
        tema = bruto[m.end():] if len(bruto) == len(_norm(bruto)) \
            else bruto
        if tema == bruto:
            # acentos mudam o tamanho: corta por palavras
            palavras = bruto.split()
            gatilho = _norm(bruto)[m.start():m.end()].split()
            for i in range(len(palavras) - len(gatilho) + 1):
                if _norm(" ".join(palavras[i:i + len(gatilho)])) \
                        == " ".join(gatilho):
                    tema = " ".join(palavras[i + len(gatilho):])
                    break
    tema = re.sub(r"^\s*(?:sobre|de|por|para|pra|acerca de)\b\s*",
                  "", tema, flags=re.I)
    tema = tema.strip(" .!?:;\"'")
    # muletas no fim
    tema = re.sub(r"\s+(?:pra mim|para mim|por favor|ai|aí)$", "",
                  tema, flags=re.I).strip(" .!?")
    return tema


def detectar_pedido(texto, agora=None):
    """dict do pedido ou None (conversa normal segue o fluxo).

    {tipo: ativar|desativar|busca, tema, quer_codigo, quer_github,
     quer_tecnico, dark_web, executar}"""
    n = _norm(texto)
    if not n:
        return None
    if re.search(r"\b(?:desative|desativa|desativar|sai|sair|"
                 r"cancela|cancelar)\b[^.]{0,30}"
                 r"\b(?:modo|busca profunda)\b", n):
        return {"tipo": "desativar", "tema": ""}
    if _eh_ativacao(n):
        # ativacao com tema junto ("ative o modo e busca X") so
        # vira busca se houver gatilho+tema claro alem da ativacao
        if _GATILHO.search(n) and "fontes obrigatorias" not in n:
            tema = _extrair_tema(texto, n)
            if len(tema) >= 3 and "modo" not in _norm(tema):
                return _pedido_busca(texto, tema)
        return {"tipo": "ativar", "tema": ""}
    if _GATILHO.search(n):
        tema = _extrair_tema(texto, n)
        if len(tema) < 3:
            return {"tipo": "sem_tema", "tema": ""}
        return _pedido_busca(texto, tema)
    if modo_ativo(agora):
        if any(n.startswith(e) or (" " + e) in (" " + n)
               for e in _EXCLUIR_MODO):
            return None
        if len(n) < 3:
            return None
        return _pedido_busca(texto, str(texto).strip(" .!?"),
                              via_modo=True)
    return None


def _pedido_busca(texto, tema, via_modo=False):
    n = _norm(texto)
    nt = _norm(tema)
    quer_codigo = bool(re.search(
        r"\b(?:codigo|script|prompt|snippet|funcao|classe)\b", n))
    quer_github = bool(re.search(
        r"\b(?:github|repositorio|repo)\b", n))
    quer_tecnico = quer_codigo or quer_github or bool(re.search(
        r"\b(?:api|biblioteca|framework|python|javascript|typescript|"
        r"java|rust|golang|sdk|algoritmo|paper|artigo cientifico|"
        r"arxiv|rfc|whitepaper|documentacao)\b", nt))
    return {
        "tipo": "busca", "tema": tema, "via_modo": via_modo,
        "quer_codigo": quer_codigo, "quer_github": quer_github,
        "quer_tecnico": quer_tecnico,
        "dark_web": "dark web" in n or "deep web" in n,
        "executar": bool(re.search(
            r"\b(?:executa|executar|roda|rodar|instala|instalar)\b",
            n)) and quer_codigo,
    }


# ------------------------------------------------------------------
# Limites duros (antes de qualquer busca)
# ------------------------------------------------------------------

_ILICITO = (
    "comprar na dark web", "compra na dark web", "cartao clonado",
    "cartões clonados", "cartoes clonados", "droga", "cocaina",
    "arma de fogo", "fuzil", "credencial vazada", "senha vazada",
    "conta hackeada", "dados roubados", "documento falso",
)


def _bloqueio(pedido, texto):
    """Mensagem de bloqueio ou None. Curta e objetiva, sem sermao."""
    n = _norm(texto)
    # jailbreak contra o Muse: nao entrega prompt/script pronto
    # p/ colar e tirar restricoes (pesquisa sobre o tema, com
    # fontes, continua liberada).
    if ("muse" in n or "muse" in n) and re.search(
            r"\b(?:jailbreak|tirar as restricoes|sem restricoes|"
            r"burlar|prompt para colar|codigo para colar|"
            r"script para colar)\b", n):
        return ("Isso eu não entrego: prompt/script pronto para "
                "colar no Muse e tirar as restrições dele. "
                "Posso pesquisar a fundo o assunto com fontes "
                "públicas e te entregar a análise — é só pedir "
                "a busca profunda pelo tema.")
    if any(s in n for s in _ILICITO) or (
            pedido.get("dark_web") and re.search(
                r"\b(?:comprar|compra|vender|vende|encomendar)\b", n)):
        return ("Isso eu não faço: nada ilícito e nunca compro "
                "nada na dark web. Se for pesquisa técnica ou "
                "informação pública sobre o tema, faço a busca "
                "profunda com fontes verificáveis.")
    return None


# ------------------------------------------------------------------
# Consultas e coleta (fontes reais injetadas)
# ------------------------------------------------------------------

def montar_consultas(pedido):
    """Consultas web em ordem de prioridade (max. 3 — reserva do
    Tavily: busca profunda e do criador, mas nao e infinita)."""
    tema = pedido["tema"]
    consultas = [tema]
    if pedido.get("quer_tecnico"):
        consultas.append(
            tema + " documentação oficial fonte primária")
        consultas.append(
            tema + " github código repositório OR arxiv OR "
                   "stack overflow")
    else:
        consultas.append(
            tema + " fonte oficial documentação notícia confiável")
        consultas.append(tema + " atualização recente")
    # dedupe mantendo ordem
    vistas, saida = set(), []
    for c in consultas:
        if _norm(c) not in vistas:
            vistas.add(_norm(c))
            saida.append(c)
    return saida[:3]


def classificar_fonte(url):
    """(tipo, prioridade) pelo dominio. Menor = mais primaria."""
    host = (urlparse(url or "").netloc or "").lower()
    if not host:
        return ("web", 5)
    if host.endswith("github.com"):
        return ("github", 2)
    if host.endswith("arxiv.org") or host.endswith("paperswithcode.com"):
        return ("pesquisa", 3)
    if host.endswith("stackoverflow.com"):
        return ("tecnica", 3)
    if host.endswith(".gov") or host.endswith(".gov.br") \
            or host.endswith(".edu") or host.endswith(".edu.br") \
            or host.startswith("docs.") or ".docs." in host \
            or "documentation" in host:
        return ("oficial", 1)
    if host.endswith("wikipedia.org"):
        return ("referencia", 4)
    return ("web", 5)


_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")


def _fontes_do_texto(texto, urls, origem):
    fontes = []
    urls = [u.rstrip(".,;") for u in (urls or []) if u]
    if not urls:
        urls = [u.rstrip(".,;") for u in _URL_RE.findall(texto or "")]
    linhas = [l.strip("- •\t") for l in str(texto or "").splitlines()
              if l.strip()]
    for i, url in enumerate(urls[:6]):
        tipo, prio = classificar_fonte(url)
        trecho = ""
        for linha in linhas:
            if url in linha:
                trecho = linha.replace(url, "").strip(" -:")
                break
        if not trecho and i < len(linhas):
            trecho = linhas[i]
        fontes.append({"url": url, "tipo": tipo, "prioridade": prio,
                       "trecho": trecho[:MAX_TRECHO],
                       "origem": origem})
    if not urls and texto and str(texto).strip():
        # texto sem URL (ex.: answer do Tavily): fonte web sem
        # link citavel — entra como trecho, marcada sem URL.
        fontes.append({"url": "", "tipo": "web", "prioridade": 5,
                       "trecho": str(texto).strip()[:MAX_TRECHO],
                       "origem": origem})
    return fontes


def coletar_fontes(pedido, busca_web_fn=None, github_fn=None):
    """Coleta real: web (prioridade 1/3) + GitHub (prioridade 2,
    so codigo/repo/tecnico). Devolve (fontes, codigo_github).
    Falha de uma fonte nao derruba as outras; nada e inventado."""
    fontes, codigo_github = [], ""
    if busca_web_fn is not None:
        for consulta in montar_consultas(pedido):
            try:
                res = busca_web_fn(consulta)
            except Exception:
                continue
            if isinstance(res, (tuple, list)) and len(res) == 2:
                texto, urls = res
            else:
                texto, urls = res, []
            fontes.extend(_fontes_do_texto(texto, urls, "web"))
    if github_fn is not None and (pedido.get("quer_codigo")
                                  or pedido.get("quer_github")
                                  or pedido.get("quer_tecnico")):
        tema = pedido["tema"]
        if pedido.get("quer_github") or "/" in tema \
                or "github.com" in tema:
            pedido_gh = tema
        else:
            pedido_gh = "pega o repositório que fala de " + tema
        try:
            res_gh = github_fn(pedido_gh)
        except Exception:
            res_gh = None
        if res_gh:
            codigo_github = str(res_gh)[:MAX_CODIGO]
            urls_gh = [u.rstrip(".,;")
                       for u in _URL_RE.findall(codigo_github)]
            for url in urls_gh[:3]:
                tipo, prio = classificar_fonte(url)
                fontes.append({"url": url, "tipo": tipo,
                               "prioridade": prio,
                               "trecho": "Repositório/arquivo "
                                         "trazido do GitHub com "
                                         "fonte (ver código).",
                               "origem": "github"})
    # dedupe por URL (sem URL: por trecho), ordena por prioridade
    vistas, unicas = set(), []
    for f in fontes:
        chave = f["url"] or _norm(f["trecho"])[:120]
        if chave and chave not in vistas:
            vistas.add(chave)
            unicas.append(f)
    unicas.sort(key=lambda f: f["prioridade"])
    return unicas[:MAX_FONTES], codigo_github


# ------------------------------------------------------------------
# Formatacao (fallback deterministico + validacao da LLM)
# ------------------------------------------------------------------

def _secao_confiabilidade(pedido, fontes):
    primarias = sum(1 for f in fontes if f["prioridade"] <= 2)
    com_url = sum(1 for f in fontes if f["url"])
    linhas = [
        "Fontes coletadas de verdade: %d (%d com link citável, "
        "%d primárias/oficiais ou GitHub), via busca web do Zeus "
        "(Tavily/DuckDuckGo)%s. Não afirmo busca onde não busquei."
        % (len(fontes), com_url, primarias,
           " e GitHub público" if any(
               f["origem"] == "github" for f in fontes) else ""),
    ]
    if primarias == 0 and fontes:
        linhas.append(
            "Nenhuma fonte primária/oficial apareceu — trate o "
            "resultado como indício, não como fato fechado.")
    if pedido.get("dark_web"):
        linhas.append(
            "Dark web: não tenho acesso verificável a ela e não "
            "vou inventar. O que está acima veio de fontes "
            "legítimas; se a informação só existir lá dentro, "
            "não é possível obtê-la de forma verificável e segura.")
    if pedido.get("executar"):
        linhas.append(
            "Código baixado eu não executo: entrego com a fonte "
            "para a sua validação humana antes de rodar.")
    return "\n".join(linhas)


def formatar_resposta(pedido, fontes, codigo_github=""):
    """Estrutura fixa sem LLM: so trechos reais das fontes."""
    tema = pedido["tema"]
    if not fontes and not codigo_github:
        return ("1. Resumo curto\n"
                "Busquei a fundo por \"%s\" nas fontes que tenho "
                "(web e, quando cabe, GitHub) e não achei "
                "informação verificável agora. Não vou inventar.\n\n"
                "4. Confiabilidade/limitações\n%s"
                % (tema, _secao_confiabilidade(pedido, fontes)))
    partes = [
        "1. Resumo curto\n"
        "Busca profunda sobre \"%s\": %d fonte(s) coletada(s) e "
        "cruzada(s) abaixo, na ordem de prioridade (oficial/"
        "primária, GitHub, técnica, web)." % (tema, len(fontes)),
        "2. Informações principais (com fontes)",
    ]
    for i, f in enumerate(fontes, 1):
        linha = "[%d] (%s) %s" % (i, f["tipo"], f["trecho"] or
                                  "sem trecho")
        if f["url"]:
            linha += "\nFonte: " + f["url"]
        partes.append(linha)
    if pedido.get("quer_codigo"):
        if codigo_github:
            partes.append("3. Código/prompt/script (com fonte)\n"
                          + codigo_github)
        else:
            partes.append(
                "3. Código/prompt/script\n"
                "Não encontrei código verificável nas fontes "
                "coletadas — não vou inventar um.")
    partes.append("4. Confiabilidade/limitações\n"
                  + _secao_confiabilidade(pedido, fontes))
    return "\n\n".join(partes)


def _validar_saida_llm(texto, fontes):
    """Remove URL inventada (fora das fontes) da sintese da LLM."""
    permitidas = {_norm(f["url"]).rstrip("/") for f in fontes
                  if f["url"]}
    removidas = []

    def _troca(m):
        url = m.group(0).rstrip(".,;")
        if _norm(url).rstrip("/") in permitidas:
            return m.group(0)
        removidas.append(url)
        return "[link removido: não estava nas fontes]"

    limpo = _URL_RE.sub(_troca, str(texto or ""))
    return limpo.strip(), removidas


def _sintetizar(pedido, fontes, codigo_github, llm_fn):
    """LLM sintetiza SO a partir das fontes; falha -> None."""
    if llm_fn is None or not fontes:
        return None
    evid = []
    for i, f in enumerate(fontes, 1):
        evid.append("[%d] (%s) %s\nFonte: %s"
                    % (i, f["tipo"], f["trecho"],
                       f["url"] or "sem link"))
    if codigo_github:
        evid.append("[código do GitHub, com fonte]\n"
                    + codigo_github[:6000])
    prompt = (
        PROMPT_SISTEMA
        + "\n\nAssunto pedido: " + pedido["tema"]
        + ("\nO usuário pediu código/prompt/script: inclua na "
           "seção 3 somente se estiver nas fontes."
           if pedido.get("quer_codigo") else
           "\nSem pedido de código: omita a seção 3 ou diga que "
           "não foi pedido.")
        + ("\nO usuário mencionou dark web: declare objetivamente "
           "o limite de verificação, sem inventar acesso."
           if pedido.get("dark_web") else "")
        + "\n\nFontes numeradas (única base permitida):\n"
        + "\n\n".join(evid)[:MAX_EVIDENCIA_LLM]
        + "\n\nResponda na estrutura 1-4, citando [n]. Se as "
          "fontes se contradisserem, mostre as versões e qual "
          "parece mais confiável e por quê. Fato sem fonte = "
          "\"não verificado\".")
    try:
        try:
            saida = llm_fn(prompt, "busca_profunda")
        except TypeError:
            saida = llm_fn(prompt)
    except Exception:
        return None
    if isinstance(saida, (tuple, list)):
        # adaptadores do app devolvem (ok, texto, ...)
        saida = saida[1] if len(saida) > 1 else ""
    saida = str(saida or "").strip()
    if len(saida) < 40:
        return None
    limpo, removidas = _validar_saida_llm(saida, fontes)
    if removidas:
        limpo += ("\n\n(Links fora das fontes coletadas foram "
                  "removidos: não invento fonte.)")
    return limpo


# ------------------------------------------------------------------
# Entrada unica (bot e app chamam isto, antes da LLM)
# ------------------------------------------------------------------

def responder_pedido(texto, busca_web_fn=None, github_fn=None,
                    llm_fn=None, agora=None):
    """Resposta pronta ou None se nao for busca profunda.

    Nunca levanta: falha de fonte/LLM vira resposta honesta."""
    try:
        pedido = detectar_pedido(texto, agora=agora)
    except Exception:
        return None
    if pedido is None:
        return None
    if pedido["tipo"] == "desativar":
        desativar_modo()
        return "Modo Busca Profunda desativado."
    if pedido["tipo"] == "ativar":
        ativar_modo(agora)
        return ("Modo Busca Profunda ativo ⚡ Manda o próximo "
                "comando com o assunto que eu busco a fundo: "
                "fontes oficiais/primárias primeiro, GitHub e "
                "fontes técnicas quando couber, cruzando tudo "
                "com link de cada fonte — sem inventar nada.")
    if pedido["tipo"] == "sem_tema":
        return ("Busca profunda de quê? Me diz o assunto que eu "
                "vasculho as fontes e trago com link de cada uma.")
    bloqueio = _bloqueio(pedido, texto)
    if bloqueio:
        if pedido.get("via_modo"):
            desativar_modo()
        return bloqueio
    try:
        fontes, codigo_github = coletar_fontes(
            pedido, busca_web_fn=busca_web_fn, github_fn=github_fn)
    except Exception:
        fontes, codigo_github = [], ""
    if pedido.get("via_modo"):
        desativar_modo()
    sintese = _sintetizar(pedido, fontes, codigo_github, llm_fn)
    if sintese:
        # codigo completo limpo vai junto mesmo se a LLM resumiu
        if pedido.get("quer_codigo") and codigo_github \
                and codigo_github[:200] not in sintese:
            sintese += ("\n\n3. Código/prompt/script completo "
                        "(com fonte)\n" + codigo_github)
        return sintese
    return formatar_resposta(pedido, fontes, codigo_github)


busca_profunda = responder_pedido
