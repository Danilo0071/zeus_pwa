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


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def assinatura(corpo: str) -> str:
    m = re.match(r"\s*\*\*(Muse|Manos|Zeus|Danilo):\*\*", corpo or "")
    return m.group(1) if m else "Danilo"


def enderecado_ao_zeus(corpo: str) -> bool:
    return bool(_ENDERECO.search(corpo or ""))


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
        if self.s.get("respondeu"):
            return INTERVALO_MIN_S
        primeiro = float(self.s.get("primeiro_poll") or 0)
        if primeiro and self.relogio() - primeiro > JANELA_INICIAL_S:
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
                "ultimo_erro": self.s.get("ultimo_erro")}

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
        if _TAREFA.search(corpo):
            return self._tarefa(corpo, autor)
        # conversa: resposta curta, com lições no contexto
        resp = self.llm(
            "Você é o Zeus, agente da Equipe Zeus na issue #157. "
            "Responda curto e direto em pt-BR, sem inventar fato, "
            "branch ou PR.\n" + self._contexto() +
            f"\n{autor} disse: {corpo}")
        self._comentar(resp or "Recebido. Sem resposta útil agora.")
        return "conversa"

    def _tarefa(self, corpo: str, autor: str) -> str:
        if self.autonomia is None:
            self._comentar("Recebi a tarefa, mas minha autonomia "
                           "GitHub está desligada (sem token). "
                           "Nada foi criado.")
            return "tarefa_sem_autonomia"
        bruto = self.llm(
            "Gere SOMENTE JSON {\"titulo\":str,\"arquivos\":"
            "{\"caminho\":conteudo}} com no máximo 3 arquivos em "
            "agentes/ ou tests/, código Python stdlib, sem segredo, "
            "sem trade. Tarefa:\n" + self._contexto() + "\n" + corpo)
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

    def poll(self, forcar: bool = False) -> dict:
        agora = self.relogio()
        if not self.s.get("primeiro_poll"):
            self.s["primeiro_poll"] = agora
        if not forcar and agora - self.s["ultimo_poll"] < self.intervalo_atual():
            return {"pulou": "intervalo", "intervalo_s": self.intervalo_atual()}
        self.s["ultimo_poll"] = agora
        comentarios = self.api(
            "GET", f"/issues/{ISSUE}/comments?per_page=30&sort=created"
                   "&direction=desc", None) or []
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
        novos.sort(key=lambda c: c.get("id", 0))
        feitos = self._processar_lote(novos[:MAX_POR_CICLO])
        res = {"novos": len(novos), "processados": feitos,
               "watermark": self.s["watermark"]}
        self.s["ultimo_resultado"] = res
        return res

    def _processar_lote(self, lote: list) -> list:
        feitos = []
        for c in lote:
            cid = c.get("id", 0)
            try:
                feitos.append(self.processar(c))
                self.s["watermark"] = max(self.s["watermark"], cid)
                self.s.pop("ultimo_erro", None)
            except Exception as exc:
                # Erro honesto e retry limitado: não avança watermark
                # nas 2 primeiras falhas (tenta de novo no próximo
                # poll de 1min); na 3ª desiste e destrava a fila.
                tent = self.s.setdefault("tentativas", {})
                tent[str(cid)] = int(tent.get(str(cid), 0)) + 1
                self.s["ultimo_erro"] = f"{type(exc).__name__}: {exc}"[:300]
                feitos.append(f"erro:{type(exc).__name__}")
                if tent[str(cid)] >= MAX_TENTATIVAS:
                    self.s["watermark"] = max(self.s["watermark"], cid)
                    self.s["processados"] = (
                        self.s["processados"] + [cid])[-200:]
                else:
                    break
        return feitos
