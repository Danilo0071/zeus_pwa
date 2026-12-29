"""Roteador LLM leve do Zeus (ponte fina, sem modelo local).

Peso no GitHub (codigo/skills), cerebro em API externa, memoria pesada
B2/R2 sob demanda com teto. Este modulo so decide rota e protege:
classifica tarefa, ordem de provedores gratuitos, timeout por rota,
1 retry em erro transitorio, circuit breaker por provedor, cache leve
com teto, log de rota/motivo/latencia SEM conteudo.

Rotas: curta/latencia -> Groq; longa/complexa/codigo/autoconserto ->
Nemotron 3 Ultra (NVIDIA); estruturada/JSON -> NVIDIA Ultra -> Gemini;
Heretic (AI Horde) so opt-in ZEUS_HERETIC=1, ultimo fallback gratuito,
nunca dado confidencial (trava em zeus_app_servidor._enviar_llm);
Venice pago nunca default. Travas duras (ilicito/segredo/gasto/demo)
sao de codigo, nao do provedor: roteador nao as remove.
"""
from __future__ import annotations

import hashlib
import os
import re
import time

TIMEOUTS = {"groq": 10, "gemini": 10, "nvidia": 30, "heretic": 20,
            "venice": 15}
_RE_COMPLEXA = re.compile(
    r"codigo|autoconsert|corrig|debug|traceback|analis|planej|arquitetura"
    r"|refator|implement|explica.*detalh|passo a passo", re.IGNORECASE)
_RE_TRANSITORIO = re.compile(
    r"429|500|502|503|504|timeout|demorou|temporari|rate|quota|cota",
    re.IGNORECASE)


def classificar(texto: str, json_mode: bool = False) -> str:
    t = str(texto or "")
    if json_mode:
        return "estruturada"
    if len(t) > 600 or _RE_COMPLEXA.search(t):
        return "complexa"
    return "curta"


def ordem_provedores(classe: str, heretic_ligado: bool = False,
                     venice_ligado: bool = False) -> list:
    base = {"curta": ["groq", "nvidia", "gemini"],
            "complexa": ["nvidia", "gemini", "groq"],
            "estruturada": ["nvidia", "gemini", "groq"]}[classe]
    if heretic_ligado:
        base = base + ["heretic"]
    if venice_ligado:
        base = base + ["venice"]
    return base


class CircuitBreaker:
    """Falhas seguidas abrem; apos cooldown, meia-abertura (1 tentativa)."""

    def __init__(self, limiar=3, cooldown_s=120, relogio=time.time):
        self.limiar, self.cooldown_s, self.relogio = limiar, cooldown_s, relogio
        self._estado = {}  # provedor -> [falhas, aberto_ate]

    def permite(self, provedor: str) -> bool:
        falhas, aberto_ate = self._estado.get(provedor, [0, 0.0])
        return self.relogio() >= aberto_ate

    def registrar(self, provedor: str, ok: bool) -> None:
        if ok:
            self._estado[provedor] = [0, 0.0]
            return
        falhas = self._estado.get(provedor, [0, 0.0])[0] + 1
        aberto_ate = (self.relogio() + self.cooldown_s
                      if falhas >= self.limiar else 0.0)
        self._estado[provedor] = [falhas, aberto_ate]


class CacheLeve:
    """Cache de respostas com teto de itens/chars (ponte leve)."""

    def __init__(self, max_itens=32, max_chars=2000, ttl_s=300,
                 relogio=time.time):
        self.max_itens, self.max_chars = max_itens, max_chars
        self.ttl_s, self.relogio = ttl_s, relogio
        self._itens = {}

    def _chave(self, texto):
        return hashlib.sha256(str(texto).encode()).hexdigest()[:16]

    def obter(self, texto):
        item = self._itens.get(self._chave(texto))
        if item and self.relogio() - item[0] <= self.ttl_s:
            return item[1]
        return None

    def guardar(self, texto, resposta):
        if len(resposta or "") > self.max_chars:
            return
        if len(self._itens) >= self.max_itens:
            self._itens.pop(next(iter(self._itens)))
        self._itens[self._chave(texto)] = (self.relogio(), resposta)


def contexto_minimo(itens, max_itens=5, max_chars=1500) -> str:
    """Memoria B2/R2 sob demanda: so top itens, teto duro de chars."""
    partes, total = [], 0
    for item in list(itens or [])[:max_itens]:
        trecho = str(item)[:max_chars - total]
        if not trecho:
            break
        partes.append(trecho)
        total += len(trecho)
        if total >= max_chars:
            break
    return "\n".join(partes)


def carregar_skill(nome: str, base=None) -> str:
    """Skill = arquivo texto versionado no GitHub, lido so sob demanda."""
    nome = re.sub(r"[^a-z0-9_-]", "", str(nome or "").lower())
    raiz = base or os.path.join(os.path.dirname(__file__), "skills")
    caminho = os.path.join(raiz, nome + ".md")
    try:
        with open(caminho, encoding="utf-8") as f:
            return f.read()[:4000]
    except OSError:
        return ""


def rotear(texto, enviar, json_mode=False, heretic_ligado=False,
           venice_ligado=False, breaker=None, log=None, cache=None):
    """enviar(provedor, timeout)->(texto, erro). Devolve (texto, rota).

    429/cota/timeout/5xx: 1 retry no mesmo provedor, depois proximo.
    Log: provedor/classe/latencia/resultado, nunca conteudo."""
    classe = classificar(texto, json_mode)
    if cache is not None and classe == "curta" and not json_mode:
        hit = cache.obter(texto)
        if hit:
            return hit, {"classe": classe, "provedor": "cache",
                         "tentativas": []}
    breaker = breaker if breaker is not None else CircuitBreaker()
    tentativas = []
    for provedor in ordem_provedores(classe, heretic_ligado, venice_ligado):
        if not breaker.permite(provedor):
            tentativas.append((provedor, "breaker_aberto"))
            continue
        for tentativa in (1, 2):
            inicio = time.time()
            resposta, erro = enviar(provedor, TIMEOUTS[provedor])
            latencia = round(time.time() - inicio, 3)
            if log is not None:
                log({"provedor": provedor, "classe": classe,
                     "latencia_s": latencia, "ok": bool(resposta),
                     "tentativa": tentativa})
            if resposta:
                breaker.registrar(provedor, True)
                tentativas.append((provedor, "ok"))
                if cache is not None and classe == "curta":
                    cache.guardar(texto, resposta)
                return resposta, {"classe": classe, "provedor": provedor,
                                  "tentativas": tentativas}
            breaker.registrar(provedor, False)
            tentativas.append((provedor, erro or "vazio"))
            if tentativa == 1 and _RE_TRANSITORIO.search(erro or "") \
                    and breaker.permite(provedor):
                continue  # 1 retry so transitorio
            break
    return "", {"classe": classe, "provedor": None,
                "tentativas": tentativas}
