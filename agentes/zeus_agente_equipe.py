"""Zeus agente da equipe — canal GitHub issue #157, igual ao Manos.

Poll leve de comentários novos endereçados ao Zeus, resposta assinada
**Zeus:**, tarefa de código vira branch zeus/proposta-* + PR rascunho
via autonomia existente, revisão Muse/Manos, merge só com CONFIRMAR
do Danilo. Memória de lições, watermark/dedupe, economia de token.
Limites duros: trade, segredos e gasto fora do fluxo.
Stdlib; api/llm/autonomia/storage injetados (mockável).
"""
from __future__ import annotations

import json
import re
import time
import unicodedata

ISSUE = 157
INTERVALO_MIN_S = 300          # regime normal: no máximo 1x/5min
INTERVALO_INICIAL_S = 60       # prova inicial: 1x/1min até responder
JANELA_INICIAL_S = 1800        # ...ou por 30min do primeiro poll
JANELA_BOOTSTRAP_S = 3600      # bootstrap só engole o que é velho (>1h)
JANELA_RECUPERACAO_S = 6*3600  # chamada endereçada sem resposta é
                               # recuperada mesmo atrás do watermark
ISSUE_URL = "https://github.com/Danilo0071/zeus_pwa/issues/157"
MAX_TENTATIVAS = 3             # erro num comentário não trava a fila
MAX_POR_CICLO = 3              # economia de token
MAX_CHARS_COMENTARIO = 2000
MAX_LICOES = 30

_PROIBIDO = re.compile(
    r"\b(trade|trader|comprar|vender|long|short|stop|alavancagem|"
    r"segredo|token|senha|chave|api[_ ]?key|gastar|gasto|pagar|"
    r"assinatura|demo|kill[- ]?switch|docker|sandbox)\b", re.I)
_TAREFA = re.compile(
    r"\b(implanta|implementa|cria|constr[oó]i|corrige|adiciona|"
    r"refatora)\b", re.I)
# "sem trade, sem segredo" é a cerca sendo citada, não pedido proibido
_NEGACAO = re.compile(
    r"\bsem\s+(mexer\s+(no|com)\s+|tocar\s+(no|em)\s+)?"
    r"(trade|trader|segredo|token|senha|chave|gasto|docker|sandbox)\b",
    re.I)
_ENDERECO = re.compile(
    r"(\bzeus\s*[:,]|\b@zeus\b|\bpara o zeus\b|"
    r"\btarefa (para|pro) zeus\b|^\s*zeus\b)", re.I | re.M)
_LICAO = re.compile(r"\b(li[çc][aã]o|aprovado|reprovado|erro foi|"
                    r"nunca mais|da pr[oó]xima)\b", re.I)
# Prova/status NUNCA depende de LLM (13/12: conversa caia na LLM,
# que segurava o lock ate ~2min NVIDIA+Groq e podia falhar muda).
_PROVA = re.compile(
    r"\b(prova|confirmando|confirma que|esta ouvindo|t[aá] ouvindo|"
    r"responda aqui|responde aqui|bem-vindo|status|"
    r"o que (voce|vc) esta fazendo|proxima tarefa)\b", re.I)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def assinatura(corpo: str) -> str:
    m = re.match(r"\s*\*\*(Muse|Manos|Zeus|Danilo):\*\*", corpo or "")
    return m.group(1) if m else "Danilo"


def enderecado_ao_zeus(corpo: str) -> bool:
    return bool(_ENDERECO.search(corpo or ""))


# -- comando direto do Danilo no Telegram -> issue #157 --------------
# "pergunta/fala/manda pra Muse/Manos/equipe ..." posta DIRETO na
# issue, assinado **Zeus:**, sem perguntar qual texto enviar (foi o
# que a LLM fez 13/12 16:40: "Qual a mensagem que devo enviar ao
# Muse?" em vez de postar). Deterministico, antes da LLM.
_DESTINATARIOS = {"muse": "Muse", "manos": "Manos",
                  "equipe": "Muse e Manos", "equipe zeus": "Muse e Manos",
                  # "pergunta ele o que vc deve fazer" (print 16:40):
                  # no contexto da equipe, ele/ela = Muse
                  "ele": "Muse", "ela": "Muse"}
_CMD_EQUIPE = re.compile(
    r"^\s*(?:zeus\s*[,\:\-]?\s*)?(?:por favor\s*[, ]*)?"
    r"(?:(?:voc\u00ea|voce|vc)\s+(?:pode|consegue)\s+|pode\s+|consegue\s+|"
    r"quero que (?:voc\u00ea|voce|vc)\s+)?"
    r"(pergunta|pergunte|perguntar|fala|fale|falar|conversa|converse|"
    r"conversar|manda|mande|mandar|envia|envie|enviar|avisa|avise|"
    r"avisar|chama|chame|chamar|responde|responda|responder)\b\s*"
    r"(?:pra|para|pro|com|a|ao|\u00e0)?\s*(?:a\s+|o\s+)?"
    r"(Muse|manos|equipe(?:\s+zeus)?|ele|ela)\b\s*[,\:\-]?\s*(.*)$",
    re.I | re.S)
_SEGREDO_POST = re.compile(
    r"\b(segredo|token|senha|password|api[_ ]?key|chave de acesso)\b|"
    r"\b(github_pat_|ghp_|gho_|sk-)[A-Za-z0-9_\-]{8,}", re.I)


def comando_equipe(texto: str):
    """Parse deterministico; None = nao e comando pra equipe.

    Devolve {destinatario, verbo, mensagem, corpo} pronto pra postar,
    ou {bloqueado: True} se a mensagem carrega segredo (issue e
    publica: nunca postar). Sem mensagem ditada, o corpo e a chamada
    padrao -- Zeus NUNCA pergunta ao Danilo qual texto enviar."""
    m = _CMD_EQUIPE.match((texto or "").strip())
    if not m:
        return None
    verbo = _norm(m.group(1))
    dest = _DESTINATARIOS[_norm(m.group(2))]
    msg = " ".join((m.group(3) or "").split()).strip(" \"'")[:1000]
    if _SEGREDO_POST.search(msg):
        return {"bloqueado": True, "destinatario": dest}
    if verbo.startswith(("pergunta", "pergunte")):
        # "o que vc deve fazer" -> pergunta do Zeus, nao do Danilo
        msg = re.sub(r"\bo que (?:vc|voc\u00ea|voce) deve\b",
                     "o que eu devo", msg, flags=re.I)
        corpo_msg = ("Danilo mandou perguntar: " + msg) if msg else ""
        if corpo_msg and not corpo_msg.endswith("?"):
            corpo_msg += "?"
    elif verbo.startswith(("avisa", "avise")):
        corpo_msg = "Danilo mandou avisar: " + re.sub(
            r"^que\s+", "", msg, flags=re.I) if msg else ""
    elif verbo.startswith(("fala", "fale", "conversa", "converse")):
        if re.match(r"(sobre|de|do|da|dos|das)\b", msg, re.I):
            corpo_msg = ("Danilo pediu pra conversarmos " + msg +
                         ". Qual sua posicao e qual a proxima tarefa "
                         "pra mim?")
        elif msg:
            corpo_msg = "Danilo mandou falar: " + re.sub(
                r"^que\s+", "", msg, flags=re.I)
        else:
            corpo_msg = ""
    else:  # manda/envia/chama/responde: texto ditado vai como esta
        corpo_msg = msg
    if not corpo_msg:
        corpo_msg = ("Danilo pediu pra eu falar com voce aqui na "
                     "equipe. Qual e a proxima tarefa pra mim / "
                     "o que eu devo fazer?")
    return {"destinatario": dest, "verbo": verbo, "mensagem": msg,
            "corpo": f"**Zeus:** {dest}: {corpo_msg}"}


def responder_comando_equipe(texto: str, comentar):
    """Posta o comando na issue #157 e confirma. None = nao e comando
    (fluxo normal). comentar(corpo)->dict do GitHub. Erro vira
    resposta honesta, nunca cai pra LLM inventar que postou."""
    cmd = comando_equipe(texto)
    if cmd is None:
        return None
    if cmd.get("bloqueado"):
        return ("Nao postei: a mensagem fala de segredo/token e a "
                "issue #157 e publica. Segredo nunca vai pra la.")
    try:
        r = comentar(cmd["corpo"]) or {}
    except Exception as exc:
        return ("Nao confirmei a postagem na issue #157 "
                f"({type(exc).__name__}: {exc}). Nao vou repetir pra "
                "nao duplicar; me pede de novo se nao tiver postado.")
    url = r.get("html_url") or ISSUE_URL
    return (f"Postei na issue #157 da equipe para {cmd['destinatario']} "
            f"\u26a1\n> {cmd['corpo']}\n{url}\n"
            "Quando responderem, eu leio la no poll e respondo na "
            "issue como agente.")


class AgenteEquipe:
    def __init__(self, storage: dict, api, llm, autonomia=None,
                 relogio=time.time):
        """api(metodo, caminho, payload|None)->dict/list (GitHub REST).
        llm(prompt)->str. autonomia: AutonomiaGitHub ou None."""
        self.s = storage
        self.api = api
        self.llm = llm
        self.autonomia = autonomia
        self.relogio = relogio
        self.s.setdefault("watermark", 0)
        self.s.setdefault("processados", [])
        self.s.setdefault("licoes", [])
        self.s.setdefault("ultimo_poll", 0)
        self.s.setdefault("auditoria", [])

    def intervalo_atual(self) -> int:
        """60s na prova inicial (até a 1ª resposta ou 30min), 300s depois."""
        # 60s ate a PRIMEIRA resposta, sem expirar: expirar aos 30min
        # (13/12) fez a chamada das 16:51 esperar o gate de 5min.
        if self.s.get("respondeu"):
            return INTERVALO_MIN_S
        return INTERVALO_INICIAL_S

    def status(self) -> dict:
        """Status honesto pro log/comando: nunca inventa poll/resposta."""
        return {"inicializado": bool(self.s.get("inicializado")),
                "watermark": self.s.get("watermark", 0),
                "ultimo_poll": self.s.get("ultimo_poll", 0),
                "intervalo_s": self.intervalo_atual(),
                "respondeu": bool(self.s.get("respondeu")),
                "ultimo_resultado": self.s.get("ultimo_resultado"),
                "ultimo_erro": self.s.get("ultimo_erro"),
                "ultimo_post_direto": self.s.get("ultimo_post_direto"),
                "ultimo_erro_llm": self.s.get("ultimo_erro_llm"),
                "falhos": self.s.get("falhos") or {},
                "processados_n": len(self.s.get("processados") or [])}

    # -- memória de lições -------------------------------------------
    def _licao(self, texto: str):
        texto = " ".join((texto or "").split())[:300]
        if texto and texto not in self.s["licoes"]:
            self.s["licoes"] = (self.s["licoes"] + [texto])[-MAX_LICOES:]

    def _contexto(self) -> str:
        if not self.s["licoes"]:
            return ""
        return "Lições aprendidas:\n- " + "\n- ".join(self.s["licoes"][-5:])

    def _comentar(self, texto: str) -> dict:
        corpo = "**Zeus:** " + texto.strip()[:4000]
        r = self.api("POST", f"/issues/{ISSUE}/comments", {"body": corpo})
        self.s["respondeu"] = True
        self.s["auditoria"].append(
            {"ts": self.relogio(), "evento": "comentou",
             "id": (r or {}).get("id")})
        return r or {}

    # -- processamento de um comentário -------------------------------
    def processar(self, comentario: dict) -> str:
        cid = comentario.get("id", 0)
        corpo = (comentario.get("body") or "")[:MAX_CHARS_COMENTARIO]
        autor = assinatura(corpo)
        if cid in self.s["processados"]:
            return "duplicado"
        resultado = self._processar(corpo, autor)
        # Só marca depois do sucesso: se API/LLM falhar no meio, o
        # próximo poll tenta de novo (antes marcava antes e a tarefa
        # morria em silêncio como "duplicado").
        self.s["processados"] = (self.s["processados"] + [cid])[-200:]
        return resultado

    def _processar(self, corpo: str, autor: str) -> str:
        if autor == "Zeus" or not enderecado_ao_zeus(corpo):
            return "ignorado"
        # revisão vira lição
        if _LICAO.search(corpo) and autor in ("Muse", "Manos"):
            self._licao(corpo)
        # CONFIRMAR do Danilo é a única porta de merge
        if autor == "Danilo" and _norm(corpo).strip().startswith(
                ("zeus confirmar", "confirmar", "zeus: confirmar")):
            if self.autonomia is None:
                self._comentar("Sem autonomia ligada, nada a mergear.")
                return "confirmar_sem_autonomia"
            r = self.autonomia.decidir("CONFIRMAR")
            self._comentar(str(r.get("mensagem") or r.get("erro") or r)[:500])
            return "confirmar"
        if _PROIBIDO.search(_NEGACAO.sub("", corpo)):
            self._comentar("Isso está fora do meu fluxo de agente "
                           "(trade, segredo ou gasto). Não executo; "
                           "fica pra Muse/Danilo decidirem.")
            return "proibido"
        if _PROVA.search(corpo):
            self._comentar(
                "Estou ouvindo e estou na Equipe Zeus \u26a1 "
                "Leio esta issue no poll, respondo assinado, tarefa "
                "de codigo vira PR meu pra Muse/Manos revisarem e "
                "o Danilo confirmar. Proxima tarefa de aprendizado: "
                "executar a primeira fatia que a Muse delegar e "
                "salvar a licao na memoria pra depender menos de LLM.")
            return "prova_deterministica"
        if _TAREFA.search(corpo):
            return self._tarefa(corpo, autor)
        # conversa: LLM com fallback deterministico (excecao/vazio
        # nunca vira silencio nem consome tentativa)
        try:
            resp = self.llm(
            "Você é o Zeus, agente da Equipe Zeus na issue #157. "
            "Responda curto e direto em pt-BR, sem inventar fato, "
            "branch ou PR.\n" + self._contexto() +
            f"\n{autor} disse: {corpo}")
        except Exception as exc:
            self.s["ultimo_erro_llm"] = f"{type(exc).__name__}: {exc}"[:200]
            resp = ""
        self._comentar(resp or ("Recebido, " + autor + ". Estou na "
                                "equipe e acompanhando; sem LLM util "
                                "neste ciclo, respondo deterministico "
                                "pra nao ficar em silencio."))
        return "conversa"

    def _tarefa(self, corpo: str, autor: str) -> str:
        if self.autonomia is None:
            self._comentar("Recebi a tarefa, mas minha autonomia "
                           "GitHub está desligada (sem token). "
                           "Nada foi criado.")
            return "tarefa_sem_autonomia"
        try:
            bruto = self.llm(
            "Gere SOMENTE JSON {\"titulo\":str,\"arquivos\":"
            "{\"caminho\":conteudo}} com no máximo 3 arquivos em "
            "agentes/ ou tests/, código Python stdlib, sem segredo, "
            "sem trade. Tarefa:\n" + self._contexto() + "\n" + corpo)
        except Exception as exc:
            self.s["ultimo_erro_llm"] = f"{type(exc).__name__}: {exc}"[:200]
            bruto = ""
        try:
            _ini, _fim = bruto.find("{"), bruto.rfind("}")
            dados = json.loads(bruto[_ini:_fim + 1])
            arquivos = {k: v.encode() if isinstance(v, str) else v
                        for k, v in dados["arquivos"].items()}
            titulo = str(dados.get("titulo", "tarefa da equipe"))[:80]
        except Exception:
            self._comentar("Não consegui gerar arquivos válidos pra "
                           "essa tarefa. Nada foi criado; reformula "
                           "ou divide em fatia menor.")
            return "tarefa_invalida"
        r = self.autonomia.propor(titulo, corpo[:500], arquivos)
        if r.get("ok"):
            self._comentar(
                f"Tarefa construída: PR rascunho #{r.get('pr')} "
                f"({r.get('pr_url') or r.get('url','')}), branch {r.get('branch')}. "
                "Aguardando revisão da Muse/Manos e CONFIRMAR "
                "do Danilo. Nada mergeado.")
            return "tarefa_pr"
        self._comentar("Não consegui abrir a proposta: "
                       + str(r.get("erro", "erro"))[:300]
                       + ". Nada foi aplicado.")
        return "tarefa_erro"

    # -- poll leve ------------------------------------------------------
    @staticmethod
    def _idade_s(comentario: dict, agora: float):
        """Idade pelo created_at do GitHub; None se ausente/ilegível."""
        bruto = str(comentario.get("created_at") or "")
        try:
            from datetime import datetime, timezone
            dt = datetime.strptime(bruto, "%Y-%m-%dT%H:%M:%SZ")
            return agora - dt.replace(tzinfo=timezone.utc).timestamp()
        except Exception:
            return None

    def _buscar_comentarios(self) -> list:
        """TODAS as paginas da issue (per_page=100, teto 20 paginas).

        A API de comentarios de issue ignora sort/direction: o poll
        antigo (per_page=30&direction=desc) lia os 30 mais antigos
        pra sempre; com a issue >100 comentarios as chamadas recentes
        (pagina 2) nunca chegavam — watermark preso, novos=0
        (13/12 17:14). Para quando a pagina vem curta ou sem id novo
        (adapter que ja devolve tudo de uma vez nao duplica)."""
        todos, vistos = [], set()
        for pagina in range(1, 21):
            lote = self.api(
                "GET", f"/issues/{ISSUE}/comments"
                       f"?per_page=100&page={pagina}", None) or []
            if not isinstance(lote, list):
                break
            novos = [c for c in lote if isinstance(c, dict)
                     and c.get("id") not in vistos]
            for c in novos:
                vistos.add(c.get("id"))
            todos.extend(novos)
            if len(lote) < 100 or not novos:
                break
        todos.sort(key=lambda c: c.get("id", 0))
        return todos

    def poll(self, forcar: bool = False) -> dict:
        agora = self.relogio()
        if not self.s.get("primeiro_poll"):
            self.s["primeiro_poll"] = agora
        if not forcar and agora - self.s["ultimo_poll"] < self.intervalo_atual():
            return {"pulou": "intervalo", "intervalo_s": self.intervalo_atual()}
        self.s["ultimo_poll"] = agora
        comentarios = self._buscar_comentarios()
        if not self.s.get("inicializado"):
            # Bootstrap (deploy/restart/B2 ilegível): NÃO engole tarefa
            # recente. Comentário velho (>1h) ou já respondido por um
            # "**Zeus:**" posterior é ignorado; tarefa endereçada da
            # última hora entra no fluxo já neste poll. Era aqui que a
            # tarefa das 16:13 sumia: watermark nascia nela.
            self.s["inicializado"] = True
            ids_zeus = [c.get("id", 0) for c in comentarios
                        if assinatura(c.get("body") or "") == "Zeus"]
            recentes = []
            for c in comentarios:
                idade = self._idade_s(c, agora)
                if (idade is not None and idade <= JANELA_BOOTSTRAP_S
                        and assinatura(c.get("body") or "") != "Zeus"
                        and enderecado_ao_zeus(c.get("body") or "")
                        and not any(z > c.get("id", 0) for z in ids_zeus)):
                    recentes.append(c)
            recentes.sort(key=lambda c: c.get("id", 0))
            recentes = recentes[-MAX_POR_CICLO:]
            if comentarios:
                base = [c.get("id", 0) for c in comentarios
                        if c not in recentes]
                if base:
                    self.s["watermark"] = max(self.s["watermark"], max(base))
            feitos = self._processar_lote(recentes)
            res = {"inicializado": True, "recentes": len(recentes),
                   "processados": feitos, "watermark": self.s["watermark"]}
            self.s["ultimo_resultado"] = res
            return res
        novos = [c for c in comentarios
                 if c.get("id", 0) > self.s["watermark"]]
        # Recuperacao (13/12 pos-PR #202): o watermark ja salvo tinha
        # passado das chamadas das 16:13/16:19 (bootstrap antigo
        # engoliu e persistiu), entao "novos" vinha vazio pra sempre
        # e ele nunca respondia. Chamada enderecada recente (<=6h),
        # sem resposta **Zeus:** posterior e fora de processados,
        # entra mesmo atras do watermark. Dedupe continua valendo:
        # respondido/processado nunca repete.
        recuperados = self._recuperaveis(comentarios, agora)
        ids_novos = {c.get("id", 0) for c in novos}
        candidatos = novos + [c for c in recuperados
                              if c.get("id", 0) not in ids_novos]
        candidatos.sort(key=lambda c: c.get("id", 0))
        feitos = self._processar_lote(candidatos[:MAX_POR_CICLO])
        res = {"novos": len(novos), "recuperados": len(recuperados),
               "processados": feitos, "watermark": self.s["watermark"]}
        self.s["ultimo_resultado"] = res
        return res

    def _recuperaveis(self, comentarios, agora) -> list:
        ids_zeus = [c.get("id", 0) for c in comentarios
                    if assinatura(c.get("body") or "") == "Zeus"]
        fora = []
        for c in comentarios:
            cid = c.get("id", 0)
            idade = self._idade_s(c, agora)
            _falho = (self.s.get("falhos") or {}).get(str(cid)) or {}
            if (idade is not None and idade <= JANELA_RECUPERACAO_S
                    and float(_falho.get("proxima") or 0) <= agora
                    and cid not in self.s["processados"]
                    and assinatura(c.get("body") or "") != "Zeus"
                    and enderecado_ao_zeus(c.get("body") or "")
                    and not any(z > cid for z in ids_zeus)):
                fora.append(c)
        return fora

    def _processar_lote(self, lote: list) -> list:
        feitos = []
        for c in lote:
            cid = c.get("id", 0)
            try:
                feitos.append(self.processar(c))
                self.s["watermark"] = max(self.s["watermark"], cid)
                self.s.pop("ultimo_erro", None)
            except Exception as exc:
                # Erro (ex.: POST 403 sem Issues:write) NUNCA marca
                # processado nem avanca watermark: antes, 3 falhas
                # enterravam a chamada pra sempre (recuperacao exclui
                # processados). Backoff por comentario; fila anda.
                tent = self.s.setdefault("tentativas", {})
                tent[str(cid)] = int(tent.get(str(cid), 0)) + 1
                self.s["ultimo_erro"] = f"{type(exc).__name__}: {exc}"[:300]
                feitos.append(f"erro:{type(exc).__name__}")
                falhos = self.s.setdefault("falhos", {})
                falhos[str(cid)] = {
                    "n": tent[str(cid)],
                    "erro": self.s["ultimo_erro"],
                    "proxima": self.relogio() + min(
                        300, 60 * tent[str(cid)])}
                continue
        return feitos
