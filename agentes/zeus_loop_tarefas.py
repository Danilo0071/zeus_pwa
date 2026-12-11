# -*- coding: utf-8 -*-
"""zeus_loop_tarefas -- loop nativo criar -> executar -> priorizar (chat).

Item 4 do mapa de evolucao do Zeus (2026-12-10): um loop de tarefas
PEQUENO, nativo, SO no chat -- nunca no trader.

Blueprint: ``babyagi.py`` (BabyAGI original, arquivo ``babyagi_archive``):
``main()`` / ``execution_agent()`` / ``task_creation_agent()`` /
``prioritization_agent()`` -- COM limite de iteracoes e condicao de
parada, que o original NAO tem (o loop dele e ``while True`` sem fim).
Padroes adaptados (nao importados) da pesquisa
``research_notes/loop-autonomia-assistentes-20261210-2232/report.md`` §2:

- BabyAGI: lista de tarefas em ``deque``; executar a tarefa do topo,
  guardar o resultado, a LLM cria tarefas novas, a LLM reprioriza.
- AutoGPT Classic: ``self-criticism`` por turno -- aqui a autocritica
  e REGISTRADA por iteracao (texto, nao imposicao mecanica).
- LangGraph: checkpoint -- o estado do loop e serializavel
  (``estado()`` / ``de_estado()``) e o loop PAUSA quando surge uma
  proposta de codigo, retomavel depois do CONFIRMAR/CANCELAR.
- Hermes Agent: revisao/curadoria -- aqui so o que ganhou/perdeu
  vira licao (``licoes``), nada de log verboso.
- LoopX: quota antes do turno -- aqui o teto e ``max_iteracoes``
  (padrao 10, absoluto 10) + teto de tarefas (20).

REGRAS DURAS (nao saem nem no modo criador):

1. O passo de "execucao" e PESQUISA/ANALISE usando a busca real
   existente -- NUNCA execucao de codigo (nem do repo, nem baixado).
2. O loop PROPÕE; o Danilo CONFIRMA (CONFIRMAR/CANCELAR no Telegram)
   antes de qualquer mudanca de codigo. O loop NUNCA aplica mudanca
   sozinho: a proposta so e PREPARADA, pelo caminho existente
   ("zeus evoluir" / orquestrador), que ja exige o portao.
3. Parada: maximo de iteracoes, objetivo atingido, sem tarefas novas,
   parada do usuario (``parar``), proposta aguardando confirmacao.
4. SO chat, no modo criador (frase "sou seu criador Danilo" no turno).
   Nenhuma funcao aqui toca trade, leque, HOLD, funding ou kill-switch
   -- o modulo nem conhece esses nomes.

Contratos
---------
- Modulo puro (so stdlib: ``re``, ``unicodedata``, ``collections``,
  ``copy``). Sem rede, sem importar app/bot/repo, sem credencial.
- A LLM e a busca real entram INJETADAS pelo chamador (``fn_executar``,
  ``fn_criar``, ``fn_priorizar``, ``fn_propor``): o modulo nunca chama
  rede nem LLM direto -- por isso e testavel com mocks.
- Nenhuma funcao levanta para o chamador no caminho principal:
  ``executar_loop`` devolve o resultado mesmo quando tudo falha
  (``motivo_parada`` explica). ``de_estado`` devolve None se o
  estado for invalido.
"""

import copy
import re
import unicodedata
from collections import deque

__all__ = [
    "MAX_ITERACOES_PADRAO",
    "MAX_ITERACOES_ABSOLUTO",
    "MAX_TAREFAS",
    "MAX_TAREFAS_NOVAS_POR_ITERACAO",
    "MOTIVOS_PARADA",
    "eh_intencao_loop",
    "extrair_objetivo_loop",
    "prompt_sintese_execucao",
    "interpretar_sintese_execucao",
    "prompt_criar_tarefas",
    "parsear_tarefas",
    "prompt_priorizar",
    "parsear_ordem",
    "decidir_portao_proposta",
    "motivo_parada_texto",
    "formatar_resumo_loop",
    "LoopTarefas",
    "executar_loop",
]

# Teto ABSOLUTO de iteracoes por rodada do loop. Nao ha como pedir
# mais: ``executar_loop`` clamp o valor pedido para [1, 10].
MAX_ITERACOES_PADRAO = 10
MAX_ITERACOES_ABSOLUTO = 10
# Teto de tarefas vivas na fila (evita crescimento sem fim quando a
# criacao inventa tarefas a cada iteracao).
MAX_TAREFAS = 20
# Teto de tarefas novas aceitas por iteracao.
MAX_TAREFAS_NOVAS_POR_ITERACAO = 5

MOTIVOS_PARADA = (
    "objetivo_atingido",
    "max_iteracoes",
    "sem_tarefas_novas",
    "parada_usuario",
    "proposta_aguardando_confirmacao",
    "execucao_indisponivel",
    "estado_invalido",
)

_MOTIVO_TEXTO = {
    "objetivo_atingido": "objetivo atingido ✅",
    "max_iteracoes": "teto de iterações atingido (%d)" % MAX_ITERACOES_ABSOLUTO,
    "sem_tarefas_novas": "sem tarefas novas — fila esvaziou",
    "parada_usuario": "parada pedida",
    "proposta_aguardando_confirmacao": "pausado — proposta aguardando CONFIRMAR/CANCELAR",
    "execucao_indisponivel": "execução indisponível",
    "estado_invalido": "estado salvo inválido",
}


def motivo_parada_texto(motivo):
    """Rotulo humano do motivo de parada (ou o motivo cru)."""
    return _MOTIVO_TEXTO.get(str(motivo or ""), str(motivo or "?"))


# ---------------------------------------------------------------------------
# Normalizacao (mesmo padrao de zeus_cerebro_criador.normalizar)
# ---------------------------------------------------------------------------

def _normalizar(texto):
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
# 1. Gatilho: intencao de loop (modo criador exigido pelo CHAMADOR)
# ---------------------------------------------------------------------------
# O modulo so detecta a intencao; o modo criador (frase explicita no
# turno) e verificado pelo chamador (bot/app) com
# ``zeus_cerebro_criador.eh_modo_criador`` -- sem a frase, o gancho
# nem chega aqui. "loop infinito" NAO e sinal: o loop tem teto.

_SINAIS_LOOP = (
    "loop de tarefas",
    "ciclo de tarefas",
    "em loop",
    "loop ate",
    "vai em loop",
    "trabalha em loop",
    "trabalhe em loop",
    "modo loop",
    "loop de trabalho",
    "ate resolver",
    "resolve em etapas",
    "resolver em etapas",
    "em etapas ate",
    "trabalha nisso ate resolver",
)

# Exclusoes (checam primeiro): trade em qualquer forma, dark web,
# fluxos proprios (evoluir, ler arquivo, abrir/testar URL) e
# autodescricao. Um loop sobre "mercado" e ambiguo com trade e fica
# fora por seguranca -- o Danilo pede o tema sem a palavra.
_EXCLUIR_LOOP = (
    "trade", "trader", "moeda", "posicao", "posição", "saldo",
    "alavancagem", "futuros", "comprar", "vender", "compra ",
    "venda ", "btc", "eth", "solana", "mercado", "grafico",
    "gráfico", "leque", "hold", "funding", "kill-switch",
    "kill switch", "dark web", "darkweb", ".onion", "onion", "ahmia",
    "rede tor", "evoluir", "zeus evoluir", "quem e voce", "quem é você",
    "o que voce pode fazer", "o que você pode fazer",
    "o que voce faz", "o que você faz", "se apresenta",
    "le o arquivo", "lê o arquivo", "no codigo", "no código",
    "no repositorio", "no repositório", "no zeus", "abre o site",
    "abre a pagina", "abre a página", "abrir o site", "testa o site",
    "testa essa", "abre esse link", "abre esse site",
)

# Filler de comando removido na extracao do objetivo (sobre o texto
# NORMALIZADO, sem acento -- por isso "faca", nao "faça").
_FILTRO_OBJETIVO = (
    r"\bsou seu criador danilo\b",
    r"\bseu criador danilo\b",
    r"\bsou seu criador\b",
    r"\b(loop de tarefas|ciclo de tarefas|loop de trabalho|modo loop)\b",
    r"\b(em loop|vai em loop|trabalha em loop|trabalhe em loop)\b",
    r"\bloop (ate|até)\b",
    r"\b(ate resolver|resolve em etapas|resolver em etapas|em etapas ate)\b",
    r"\btrabalha nisso ate resolver\b",
    r"\b(cria|criar|faca|faz|fazer|rode|roda|rodar|executa|executar|inicia|iniciar|comeca|comece)\b",
    r"\b(um|uma|o|a|esse|essa|isso)\b",
    r"\b(por favor|agora|pra mim|para mim)\b",
    r"\b(trabalha|trabalhe)\b",
)


def extrair_objetivo_loop(texto):
    """Extrai o objetivo do loop do turno (sem frase, sem filler).

    "sou seu criador Danilo, trabalha em loop para achar os melhores
    frameworks de agentes" -> "achar os melhores frameworks de
    agentes". "" sem tema. Nunca levanta.
    """
    try:
        norm = _normalizar(texto)
        norm = re.sub(r"^zeus[,:]?\s+", "", norm)
        for padrao in _FILTRO_OBJETIVO:
            norm = re.sub(padrao, " ", norm)
        norm = re.sub(r"[^a-z0-9 ]+", " ", norm)
        norm = re.sub(r"\s+", " ", norm).strip()
        return norm
    except Exception:
        return ""


def eh_intencao_loop(texto):
    """True quando o turno pede um LOOP DE TAREFAS.

    Exige sinal de loop + objetivo (tema extraido nao vazio).
    Exclusoes (trade, dark web, fluxos proprios, autodescricao)
    desligam antes de tudo. O modo criador NAO e verificado aqui:
    o chamador exige a frase antes de chamar. Nunca levanta.
    """
    try:
        norm = _normalizar(texto)
        if any(s in norm for s in _EXCLUIR_LOOP):
            return False
        if not any(s in norm for s in _SINAIS_LOOP):
            return False
        return bool(extrair_objetivo_loop(texto))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 2. Prompts (a LLM entra injetada; o modulo so MONTA o texto)
# ---------------------------------------------------------------------------
# A sintese de execucao pede dois marcadores no fim da resposta, em
# linhas proprias, para o parse deterministico (``interpretar_...``):
#   OBJETIVO_ATINGIDO: sim | nao
#   PROPOSTA_CODIGO: <tema curto> | nenhuma
# Sem os marcadores, o padrao e conservador: objetivo NAO atingido,
# nenhuma proposta de codigo.

def prompt_sintese_execucao(objetivo, tarefa, evidencias):
    """Prompt da execucao: sintetiza a tarefa com as evidencias.

    ``evidencias``: lista de textos ja verificados pela busca real
    (ou [] -- a sintese diz entao que nao ha evidencia verificada).
    A execucao e pesquisa/analise; o prompt PROIBE executar codigo.
    """
    linhas = [
        "Você é o executor do loop de tarefas do Zeus. Objetivo do loop:",
        str(objetivo or ""),
        "",
        "Tarefa desta iteração:",
        str(tarefa or ""),
        "",
    ]
    if evidencias:
        linhas.append("Evidências VERIFICADAS ao vivo (use SOMENTE elas "
                      "para fatos, links, números e datas):")
        for ev in (evidencias or []):
            linhas.append(str(ev or "")[:2000])
        linhas.append("")
    else:
        linhas.append("Não há evidências verificadas para esta tarefa: "
                      "diga o que conseguiu apurar e marque a falta de "
                      "evidência. Nunca invente link, número ou data.")
        linhas.append("")
    linhas.append(
        "Responda em português, direto: o que foi apurado nesta tarefa, "
        "com as fontes quando houver. NUNCA execute código, nunca proponha "
        "executar código, nunca mude código por conta própria: se o "
        "resultado pedir uma mudança no código do Zeus, apenas DESCREVA a "
        "mudança como proposta, sem aplicar nada. No fim, em linhas "
        "próprias, responda exatamente:")
    linhas.append("OBJETIVO_ATINGIDO: sim | nao")
    linhas.append("PROPOSTA_CODIGO: <tema curto da mudança> | nenhuma")
    return "\n".join(linhas)


def interpretar_sintese_execucao(sintese, evidencias=None):
    """Interpreta a sintese da LLM (marcadores) -> dict de execucao.

    Devolve ``{"ok", "resumo", "evidencias", "objetivo_atingido",
    "propoe_codigo", "tema_proposta"}``. Sem sintese, ``ok=False``.
    Sem marcador, o padrao conservador vale (nao atingido, sem
    proposta). Nunca levanta.
    """
    texto = str(sintese or "").strip()
    evs = [str(e) for e in (evidencias or []) if str(e or "").strip()]
    if not texto:
        return {"ok": False, "resumo": "síntese vazia (LLM não respondeu)",
                "evidencias": evs, "objetivo_atingido": False,
                "propoe_codigo": False, "tema_proposta": None}
    m_obj = re.search(r"OBJETIVO_ATINGIDO:\s*(sim|nao|não)\b",
                      texto, re.IGNORECASE)
    atingido = bool(m_obj and _normalizar(m_obj.group(1)).startswith("sim"))
    m_prop = re.search(r"PROPOSTA_CODIGO:\s*(.+)", texto, re.IGNORECASE)
    tema = None
    if m_prop:
        cand = m_prop.group(1).strip().splitlines()[0].strip()
        if cand and _normalizar(cand) not in ("nenhuma", "nenhum", "nao", "não", "-"):
            tema = cand[:200]
    resumo = re.sub(r"OBJETIVO_ATINGIDO:.*", "", texto, flags=re.IGNORECASE)
    resumo = re.sub(r"PROPOSTA_CODIGO:.*", "", resumo, flags=re.IGNORECASE)
    resumo = re.sub(r"\n\s*\n+", "\n\n", resumo).strip()
    return {"ok": True, "resumo": resumo[:3000],
            "evidencias": evs, "objetivo_atingido": atingido,
            "propoe_codigo": tema is not None, "tema_proposta": tema}


def prompt_criar_tarefas(objetivo, tarefa, resultado, tarefas_atuais):
    """Prompt da criacao (task_creation_agent): tarefas novas.

    Pede no maximo 5 tarefas curtas, uma por linha, sem numeracao
    obrigatoria (o parse aceita com ou sem). Tarefa que pede execucao
    de codigo ou trade e descartada pelo parse do chamador? Nao -- o
    parse aqui NAO filtra tema; o filtro de trade vive no gatilho e
    na execucao (a execucao e so pesquisa). O prompt diz o que NAO
    criar: nada de executar codigo, nada de trade.
    """
    linhas = [
        "Você é o criador de tarefas do loop do Zeus. Objetivo do loop:",
        str(objetivo or ""),
        "",
        "Tarefa recém-executada:",
        str((tarefa or {}).get("descricao") if isinstance(tarefa, dict)
            else tarefa),
        "",
        "Resultado dela:",
        str((resultado or {}).get("resumo") or "")[:1500],
        "",
        "Tarefas já na fila:",
    ]
    atuais = [str(t) for t in (tarefas_atuais or [])]
    linhas.append("\n".join("- %s" % t for t in atuais) if atuais
                 else "(fila vazia)")
    linhas.append("")
    linhas.append(
        "Crie no máximo 5 tarefas NOVAS, curtas, concretas, que aproximem "
        "o objetivo -- uma por linha, sem numerar se preferir. Não repita "
        "as que já estão na fila. NÃO crie tarefa de executar/rodar código, "
        "nada de trade/moeda/saldo/posição, nada de comprar nada. Se nada "
        "novo fizer sentido, responda só: NENHUMA.")
    return "\n".join(linhas)


def parsear_tarefas(texto_llm):
    """Parseia a criacao da LLM -> lista de descricoes (max 5).

    Aceita linhas numeradas ("1. ..."), com bullet ("- ...") ou
    cruas; ignora "NENHUMA" e linhas vazias/curtas; dedup por texto
    normalizado, ordem mantida. Nunca levanta.
    """
    try:
        out = []
        vistos = set()
        for linha in str(texto_llm or "").splitlines():
            s = linha.strip()
            s = re.sub(r"^(\d+[.)\-]|\-|\*|•)\s*", "", s).strip()
            if not s or len(s) < 4:
                continue
            if _normalizar(s) in ("nenhuma", "nenhuma tarefa",
                                  "sem novas tarefas"):
                continue
            chave = _normalizar(s)
            if chave in vistos:
                continue
            vistos.add(chave)
            out.append(s[:200])
            if len(out) >= MAX_TAREFAS_NOVAS_POR_ITERACAO:
                break
        return out
    except Exception:
        return []


def prompt_priorizar(objetivo, tarefas):
    """Prompt da priorizacao (prioritization_agent): reordena a fila.

    Pede a ordem como uma descricao por linha, na ordem de execucao.
    """
    linhas = [
        "Você é o priorizador de tarefas do loop do Zeus. Objetivo:",
        str(objetivo or ""),
        "",
        "Tarefas na fila (reordene por valor para o objetivo, a mais "
        "urgente/útil primeiro):",
    ]
    for i, t in enumerate(tarefas or [], 1):
        desc = t.get("descricao") if isinstance(t, dict) else str(t)
        linhas.append("%d. %s" % (i, desc))
    linhas.append("")
    linhas.append("Responda só com as descrições, uma por linha, na ordem "
                  "em que devem ser executadas. Não crie tarefas novas, "
                  "não mude o texto delas.")
    return "\n".join(linhas)


def parsear_ordem(texto_llm, tarefas):
    """Reordena ``tarefas`` pela ordem da LLM (casamento por texto).

    Linhas que nao casam com nenhuma tarefa sao ignoradas; tarefas
    nao citadas voltam no fim, na ordem original. Nunca levanta.
    """
    try:
        fila = list(tarefas or [])
        if len(fila) <= 1:
            return fila
        norm_desc = [_normalizar(
            t.get("descricao") if isinstance(t, dict) else str(t))
            for t in fila]
        ordem = []
        usados = set()
        for linha in str(texto_llm or "").splitlines():
            s = re.sub(r"^(\d+[.)\-]|\-|\*|•)\s*", "", linha.strip()).strip()
            if not s:
                continue
            chave = _normalizar(s)
            for i, nd in enumerate(norm_desc):
                if i in usados:
                    continue
                if chave and (chave == nd or chave in nd or nd in chave):
                    ordem.append(fila[i])
                    usados.add(i)
                    break
        for i, t in enumerate(fila):
            if i not in usados:
                ordem.append(t)
        return ordem
    except Exception:
        return list(tarefas or [])


# ---------------------------------------------------------------------------
# 3. Portao de proposta (espelho de decidir_aplicacao_codigo)
# ---------------------------------------------------------------------------

def decidir_portao_proposta(decisao_danilo=False, avaliacao_muse=False,
                            confirmacao=False):
    """Portao de aplicacao de codigo (CONFIRMAR/CANCELAR).

    Espelho puro de ``zeus_cerebro_criador.decidir_aplicacao_codigo``:
    so aplica com os TRES -- decisao do Danilo + avaliacao da Muse +
    confirmacao no Telegram. Na hora da PROPOSTA o portao esta sempre
    fechado (``confirmacao=False``): preparar nao e aplicar. O loop
    registra o portao na proposta e PAUSA; a aplicacao so acontece
    fora daqui, pelo CONFIRMAR. Nunca levanta.
    """
    try:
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
        return {"aplicar": True,
                "motivo": "portão aberto: os três requisitos presentes"}
    except Exception:
        return {"aplicar": False, "motivo": "portão fechado: erro interno"}


# ---------------------------------------------------------------------------
# 4. O loop (BabyAGI: main / execution / creation / prioritization)
# ---------------------------------------------------------------------------

def _chamar_seguro(fn, *args):
    """Chama um injetado sem deixar excecao vazar (devolve None)."""
    try:
        return fn(*args)
    except Exception:
        return None


class LoopTarefas:
    """Estado + driver do loop de tarefas.

    ``fila`` e um ``deque`` de dicts ``{"id", "descricao", "status",
    "resultado", "autocritica"}``. O driver (``executar``) e o
    ``main()`` do BabyAGI com parada garantida: a cada iteracao UMA
    tarefa sai da fila, e o loop termina por um dos motivos de
    ``MOTIVOS_PARADA`` -- nunca roda sem fim.
    """

    def __init__(self, objetivo, max_iteracoes=MAX_ITERACOES_PADRAO,
                 estado=None):
        self.objetivo = str(objetivo or "").strip()
        try:
            mi = int(max_iteracoes)
        except Exception:
            mi = MAX_ITERACOES_PADRAO
        self.max_iteracoes = max(1, min(mi, MAX_ITERACOES_ABSOLUTO))
        self.fila = deque()
        self.historico = []
        self.licoes = []
        self.propostas = []
        self.iteracao = 0
        self.proximo_id = 1
        self.motivo_parada = None
        if isinstance(estado, dict):
            self._restaurar(estado)

    # -- estado (checkpoint, padrao LangGraph) -------------------------
    def estado(self):
        """Estado serializavel (JSON) para pausar/retomar o loop."""
        return {
            "versao": 1,
            "objetivo": self.objetivo,
            "max_iteracoes": self.max_iteracoes,
            "iteracao": self.iteracao,
            "proximo_id": self.proximo_id,
            "fila": [copy.deepcopy(t) for t in self.fila],
            "historico": copy.deepcopy(self.historico),
            "licoes": copy.deepcopy(self.licoes),
            "propostas": copy.deepcopy(self.propostas),
            "motivo_parada": self.motivo_parada,
        }

    def _restaurar(self, estado):
        try:
            if estado.get("versao") != 1:
                return False
            self.objetivo = str(estado.get("objetivo") or self.objetivo)
            mi = int(estado.get("max_iteracoes") or self.max_iteracoes)
            self.max_iteracoes = max(1, min(mi, MAX_ITERACOES_ABSOLUTO))
            self.iteracao = int(estado.get("iteracao") or 0)
            self.proximo_id = int(estado.get("proximo_id") or 1)
            fila = estado.get("fila") or []
            self.fila = deque([dict(t) for t in fila
                               if isinstance(t, dict)
                               and str(t.get("descricao") or "").strip()])
            self.historico = list(estado.get("historico") or [])
            self.licoes = list(estado.get("licoes") or [])
            self.propostas = list(estado.get("propostas") or [])
            self.motivo_parada = estado.get("motivo_parada")
            return True
        except Exception:
            return False

    @classmethod
    def de_estado(cls, estado):
        """Restaura um loop de ``estado()``; None se invalido."""
        try:
            if not isinstance(estado, dict) or estado.get("versao") != 1:
                return None
            loop = cls(estado.get("objetivo") or "",
                       max_iteracoes=estado.get("max_iteracoes")
                       or MAX_ITERACOES_PADRAO)
            if not loop._restaurar(estado):
                return None
            return loop
        except Exception:
            return None

    # -- tarefas ---------------------------------------------------------
    def _adicionar_tarefa(self, descricao):
        """Enfileira (dedup por texto normalizado, teto MAX_TAREFAS)."""
        desc = str(descricao or "").strip()
        if not desc:
            return False
        chave = _normalizar(desc)
        if any(_normalizar(t.get("descricao")) == chave for t in self.fila):
            return False
        if any(_normalizar(h.get("descricao")) == chave
               for h in self.historico):
            return False
        if len(self.fila) >= MAX_TAREFAS:
            return False
        self.fila.append({"id": self.proximo_id, "descricao": desc,
                          "status": "pendente", "resultado": None,
                          "autocritica": None})
        self.proximo_id += 1
        return True

    def _autocritica(self, tarefa, resultado):
        """Autocritica da iteracao (AutoGPT self-criticism, registrada).

        Deterministica: nao e imposicao mecanica, e registro honesto
        do que a iteracao deixou a desejar.
        """
        if not isinstance(resultado, dict) or not resultado.get("ok"):
            motivo = ""
            if isinstance(resultado, dict):
                motivo = str(resultado.get("resumo") or "")[:160]
            return ("execução falhou: %s — tentar outra fonte ou "
                    "reformular a tarefa" % (motivo or "sem detalhe"))
        if not resultado.get("evidencias"):
            return ("executou sem evidências verificadas — o resumo é "
                    "síntese da LLM, não fato verificado")
        extra = ""
        if isinstance(resultado, dict):
            extra = str(resultado.get("autocritica") or "").strip()
        base = "ok — com evidências verificadas"
        return (base + "; " + extra[:200]) if extra else base

    def _registrar_licao(self, tarefa, resultado):
        """Licao win/loss (Hermes review/curator, so o que ganhou/perdeu)."""
        desc = str(tarefa.get("descricao") or "")[:120]
        if isinstance(resultado, dict) and resultado.get("ok") \
                and resultado.get("objetivo_atingido"):
            self.licoes.append({"tipo": "ganhou", "tarefa": desc,
                                "nota": "objetivo atingido nesta tarefa"})
        elif not isinstance(resultado, dict) or not resultado.get("ok"):
            motivo = ""
            if isinstance(resultado, dict):
                motivo = str(resultado.get("resumo") or "")[:160]
            self.licoes.append({"tipo": "perdeu", "tarefa": desc,
                                "nota": motivo or "execução falhou"})
        if len(self.licoes) > MAX_TAREFAS:
            self.licoes = self.licoes[-MAX_TAREFAS:]

    # -- driver (main) ---------------------------------------------------
    def executar(self, fn_executar, fn_criar=None, fn_priorizar=None,
                 fn_propor=None, parar=None):
        """Roda o loop ate um motivo de parada. Nunca levanta.

        ``fn_executar(tarefa)`` -> dict de execucao (ver
        ``interpretar_sintese_execucao``). ``fn_criar(objetivo, tarefa,
        resultado, atuais)`` -> lista de descricoes. ``fn_priorizar
        (objetivo, tarefas)`` -> lista reordenada. ``fn_propor(tema)``
        -> dict da proposta PREPARADA (nunca aplica nada). ``parar()``
        -> True pede a parada (usuario).
        """
        if not callable(fn_executar):
            self.motivo_parada = "execucao_indisponivel"
            return self._resultado()
        if self.iteracao == 0 and not self.fila and self.objetivo:
            self._adicionar_tarefa(self.objetivo)
        while self.fila:
            if callable(parar):
                try:
                    if parar():
                        self.motivo_parada = "parada_usuario"
                        break
                except Exception:
                    pass
            if self.iteracao >= self.max_iteracoes:
                self.motivo_parada = "max_iteracoes"
                break
            tarefa = self.fila.popleft()
            tarefa["status"] = "em_execucao"
            self.iteracao += 1
            resultado = _chamar_seguro(fn_executar, tarefa)
            if not isinstance(resultado, dict):
                resultado = {"ok": False,
                             "resumo": "execução não devolveu resultado",
                             "evidencias": [], "objetivo_atingido": False,
                             "propoe_codigo": False, "tema_proposta": None}
            tarefa["resultado"] = resultado
            tarefa["status"] = ("concluida" if resultado.get("ok")
                                else "falhou")
            tarefa["autocritica"] = self._autocritica(tarefa, resultado)
            self.historico.append(copy.deepcopy(tarefa))
            self._registrar_licao(tarefa, resultado)
            if resultado.get("objetivo_atingido"):
                self.motivo_parada = "objetivo_atingido"
                break
            if resultado.get("propoe_codigo") and callable(fn_propor):
                tema = (str(resultado.get("tema_proposta") or "").strip()
                        or str(tarefa.get("descricao") or ""))
                portao = decidir_portao_proposta(
                    decisao_danilo=True, avaliacao_muse=False,
                    confirmacao=False)
                proposta = _chamar_seguro(fn_propor, tema)
                if not isinstance(proposta, dict):
                    proposta = {"tema": tema,
                                "status": "aguardando_confirmacao",
                                "mensagem": str(proposta or "")}
                proposta.setdefault("tema", tema)
                proposta.setdefault("status", "aguardando_confirmacao")
                proposta.setdefault("portao", portao)
                self.propostas.append(proposta)
                # PAUSA com checkpoint: nada mais roda ate o Danilo
                # decidir CONFIRMAR/CANCELAR no Telegram.
                self.motivo_parada = "proposta_aguardando_confirmacao"
                break
            # Criacao (task_creation_agent) -- novas tarefas da LLM.
            novas = []
            if callable(fn_criar):
                atuais = [t.get("descricao") for t in self.fila]
                cru = _chamar_seguro(fn_criar, self.objetivo, tarefa,
                                     resultado, atuais)
                if isinstance(cru, str):
                    novas = parsear_tarefas(cru)
                elif isinstance(cru, (list, tuple)):
                    novas = [str(x)[:200] for x in cru
                             if str(x or "").strip()]
                novas = novas[:MAX_TAREFAS_NOVAS_POR_ITERACAO]
            for desc in novas:
                self._adicionar_tarefa(desc)
            # Priorizacao (prioritization_agent) -- reordena a fila.
            if callable(fn_priorizar) and len(self.fila) > 1:
                ordem = _chamar_seguro(fn_priorizar, self.objetivo,
                                       list(self.fila))
                if isinstance(ordem, str):
                    ordem = parsear_ordem(ordem, list(self.fila))
                elif isinstance(ordem, (list, tuple)):
                    ordem = parsear_ordem(
                        "\n".join(str(
                            t.get("descricao") if isinstance(t, dict)
                            else t) for t in ordem), list(self.fila))
                if isinstance(ordem, list) and ordem:
                    self.fila = deque([t for t in ordem
                                       if isinstance(t, dict)])
        if self.motivo_parada is None:
            self.motivo_parada = ("sem_tarefas_novas" if not self.fila
                                  else "max_iteracoes")
        return self._resultado()

    def _resultado(self):
        concluidas = [t for t in self.historico
                      if t.get("status") == "concluida"]
        falhas = [t for t in self.historico
                  if t.get("status") == "falhou"]
        return {
            "objetivo": self.objetivo,
            "iteracoes": self.iteracao,
            "max_iteracoes": self.max_iteracoes,
            "motivo_parada": self.motivo_parada,
            "tarefas_concluidas": concluidas,
            "tarefas_pendentes": [dict(t) for t in self.fila],
            "tarefas_falhas": falhas,
            "propostas": copy.deepcopy(self.propostas),
            "licoes": copy.deepcopy(self.licoes),
            "historico": copy.deepcopy(self.historico),
            "estado": self.estado(),
        }


def executar_loop(objetivo, fn_executar, fn_criar=None, fn_priorizar=None,
                  fn_propor=None, parar=None,
                  max_iteracoes=MAX_ITERACOES_PADRAO, estado=None):
    """Conveniencia: cria (ou restaura) o loop e roda. Nunca levanta."""
    try:
        loop = None
        if isinstance(estado, dict):
            loop = LoopTarefas.de_estado(estado)
        if loop is None:
            loop = LoopTarefas(objetivo, max_iteracoes=max_iteracoes)
        return loop.executar(fn_executar, fn_criar=fn_criar,
                             fn_priorizar=fn_priorizar,
                             fn_propor=fn_propor, parar=parar)
    except Exception as exc:
        return {"objetivo": str(objetivo or ""), "iteracoes": 0,
                "max_iteracoes": MAX_ITERACOES_PADRAO,
                "motivo_parada": "execucao_indisponivel",
                "tarefas_concluidas": [], "tarefas_pendentes": [],
                "tarefas_falhas": [], "propostas": [], "licoes": [],
                "historico": [],
                "estado": None, "erro": str(exc)[:200]}


# ---------------------------------------------------------------------------
# 5. Resumo para o Telegram
# ---------------------------------------------------------------------------

def _linha_tarefa(tarefa, max_len=120):
    desc = ""
    if isinstance(tarefa, dict):
        desc = str(tarefa.get("descricao") or "")
    else:
        desc = str(tarefa or "")
    desc = desc.strip()
    if len(desc) > max_len:
        desc = desc[:max_len - 1] + "…"
    return desc


def formatar_resumo_loop(resultado):
    """Resumo do loop para o Telegram (texto, sem LLM). Nunca levanta."""
    try:
        res = resultado or {}
        linhas = ["🔁 Loop de tarefas — %s"
                   % (str(res.get("objetivo") or "(sem objetivo)")[:160])]
        linhas.append("Iterações: %d/%d · Parada: %s"
                       % (int(res.get("iteracoes") or 0),
                          int(res.get("max_iteracoes")
                              or MAX_ITERACOES_PADRAO),
                          motivo_parada_texto(res.get("motivo_parada"))))
        concluidas = res.get("tarefas_concluidas") or []
        linhas.append("")
        linhas.append("✅ Concluídas (%d):" % len(concluidas))
        if concluidas:
            for t in concluidas:
                linhas.append("- %s" % _linha_tarefa(t))
                r = t.get("resultado") if isinstance(t, dict) else None
                if isinstance(r, dict) and r.get("resumo"):
                    linhas.append("  %s" % str(r.get("resumo"))[:300])
        else:
            linhas.append("- nenhuma")
        pendentes = res.get("tarefas_pendentes") or []
        if pendentes:
            linhas.append("")
            linhas.append("⏳ Pendentes (%d):" % len(pendentes))
            for t in pendentes:
                linhas.append("- %s" % _linha_tarefa(t))
        falhas = res.get("tarefas_falhas") or []
        if falhas:
            linhas.append("")
            linhas.append("❌ Falhas (%d):" % len(falhas))
            for t in falhas:
                linhas.append("- %s" % _linha_tarefa(t))
        licoes = res.get("licoes") or []
        if licoes:
            linhas.append("")
            linhas.append("💡 Lições (só o que ganhou/perdeu):")
            for l in licoes[:5]:
                if isinstance(l, dict):
                    linhas.append("- [%s] %s — %s"
                                 % (l.get("tipo") or "?",
                                    str(l.get("tarefa") or "")[:100],
                                    str(l.get("nota") or "")[:160]))
        propostas = res.get("propostas") or []
        if propostas:
            linhas.append("")
            linhas.append("📬 Proposta aguardando confirmação:")
            for p in propostas:
                if isinstance(p, dict):
                    linhas.append("- %s (status: %s)"
                                 % (str(p.get("tema") or "?")[:160],
                                    p.get("status") or "?"))
            linhas.append("Nada foi aplicado. Confirme no Telegram com "
                          "CONFIRMAR <id> ou descarte com CANCELAR <id>.")
        return "\n".join(linhas)
    except Exception:
        return "🔁 Loop de tarefas concluído."
