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
INTERVALO_MIN_S = 300          # poll leve: no máximo 1x/5min
MAX_POR_CICLO = 3              # economia de token
MAX_CHARS_COMENTARIO = 2000
MAX_LICOES = 30

_PROIBIDO = re.compile(
    r"\b(trade|trader|comprar|vender|long|short|stop|alavancagem|"
    r"segredo|token|senha|chave|api[_ ]?key|gastar|gasto|pagar|"
    r"assinatura|demo|kill[- ]?switch|docker|sandbox)\b", re.I)
_TAREFA = re.compile(
    r"\b(implanta|implementa|cria|constr[oó]i|corrige|adiciona|"
    r"melhora|refatora|tarefa)\b", re.I)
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
        self.s["processados"] = (self.s["processados"] + [cid])[-200:]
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
        if _PROIBIDO.search(corpo):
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
    def poll(self, forcar: bool = False) -> dict:
        agora = self.relogio()
        if not forcar and agora - self.s["ultimo_poll"] < INTERVALO_MIN_S:
            return {"pulou": "intervalo"}
        self.s["ultimo_poll"] = agora
        comentarios = self.api(
            "GET", f"/issues/{ISSUE}/comments?per_page=30&sort=created"
                   "&direction=desc", None) or []
        if not self.s.get("inicializado"):
            # Primeira vez: nao responder comentario velho da issue
            # (sao centenas). Watermark nasce no mais recente; so
            # tarefa nova, depois do deploy, entra no fluxo.
            self.s["inicializado"] = True
            if comentarios:
                self.s["watermark"] = max(
                    self.s["watermark"],
                    max(c.get("id", 0) for c in comentarios))
            return {"inicializado": True, "watermark": self.s["watermark"]}
        novos = [c for c in comentarios
                 if c.get("id", 0) > self.s["watermark"]]
        novos.sort(key=lambda c: c.get("id", 0))
        feitos = []
        for c in novos[:MAX_POR_CICLO]:
            feitos.append(self.processar(c))
            self.s["watermark"] = max(self.s["watermark"], c.get("id", 0))
        return {"novos": len(novos), "processados": feitos,
                "watermark": self.s["watermark"]}
