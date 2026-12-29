"""Agentes internos do Zeus: cada IA e um especialista acionado por tarefa.

Danilo 29/12: conversa fluida igual Muse, Zeus aciona a IA certa quando
precisa, como Muse aciona agentes. Mapa (gratuito primeiro, pago nunca
default):
  conversa/curta  -> Groq (rapido) -> Nemotron -> Gemini
  codigo/complexa -> Nemotron Ultra (NVIDIA) -> Groq -> Gemini
  estruturada     -> Nemotron Ultra -> Groq -> Gemini
  midia/visao     -> Gemini -> Groq -> Nemotron
  Heretic (sem travas, AI Horde) SO opt-in ZEUS_HERETIC=1 e SEMPRE o
  ultimo da fila, fora do prazo curto (voluntario lento), nunca segredo
  (trava em zeus_app_servidor._enviar_llm). Venice pago so opt-in.
Pedido explicito ("usa o nemotron/groq/gemini") vence a classificacao;
heretic pedido explicitamente continua ultimo (regra do Danilo).

Protecao: prazo total de RELOGIO com fatia por provedor (thread
abandonada: provedor pendurado nao trava a conversa, 29/12 >17min),
reserva p/ fallback, 1 retry so transitorio e com tempo, circuit
breaker, cache leve, log rota/agente/latencia SEM conteudo. Travas
duras (ilicito/segredo/gasto/demo/kill) sao de codigo, nao do provedor.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, TimeoutError as _FutTimeout

TIMEOUTS = {"groq": 10, "gemini": 10, "nvidia": 12, "heretic": 90,
            "venice": 15}
AGENTES = {
    "groq": ("Groq", "conversa rapida"),
    "nvidia": ("Nemotron Ultra", "codigo e tarefa pesada"),
    "gemini": ("Gemini", "reserva e midia/visao"),
    "heretic": ("Heretic", "sem travas, ultimo recurso"),
    "venice": ("Venice", "reserva paga opt-in"),
}
_ORDENS = {
    "curta": ["groq", "nvidia", "gemini"],
    "conversa": ["groq", "nvidia", "gemini"],
    "codigo": ["nvidia", "groq", "gemini"],
    "complexa": ["nvidia", "groq", "gemini"],
    "estruturada": ["nvidia", "groq", "gemini"],
    "midia": ["gemini", "groq", "nvidia"],
}
_RE_CODIGO = re.compile(
    r"codigo|autoconsert|corrig|debug|traceback|refator|implement|"
    r"bug|erro no (app|zeus|bot)|stack|funcao|script|programa",
    re.IGNORECASE)
_RE_COMPLEXA = re.compile(
    r"analis|planej|arquitetura|explica.*detalh|passo a passo|"
    r"estrategia|compara|pesquisa profunda|relatorio", re.IGNORECASE)
_RE_MIDIA = re.compile(
    r"imagem|foto|video|audio|transcrev|descreve.*(foto|imagem)|"
    r"gera.*(imagem|video)", re.IGNORECASE)
_RE_TRANSITORIO = re.compile(
    r"429|500|502|503|504|timeout|demorou|temporari|rate|quota|cota",
    re.IGNORECASE)
_RE_PEDIDO = re.compile(
    r"\b(usa|usar|chama|aciona|pergunta (pro|para o|ao))\s+"
    r"(o\s+)?(nemotron|nvidia|groq|gemini|heretic)\b", re.IGNORECASE)
_ALIAS = {"nemotron": "nvidia", "nvidia": "nvidia", "groq": "groq",
          "gemini": "gemini", "heretic": "heretic"}


def _norm(texto):
    return "".join(c for c in unicodedata.normalize(
        "NFKD", str(texto or "").lower()) if not unicodedata.combining(c))


def classificar(texto: str, json_mode: bool = False) -> str:
    t = _norm(texto)
    if json_mode:
        return "estruturada"
    if _RE_CODIGO.search(t):
        return "codigo"
    if _RE_MIDIA.search(t):
        return "midia"
    if len(t) > 600 or _RE_COMPLEXA.search(t):
        return "complexa"
    return "curta"


def provedor_pedido(texto):
    """Pedido explicito de IA no texto, ou None. Heretic nunca fura fila."""
    m = _RE_PEDIDO.search(_norm(texto))
    return _ALIAS[m.group(4)] if m else None


def ordem_provedores(classe: str, heretic_ligado: bool = False,
                     venice_ligado: bool = False, texto: str = "") -> list:
    base = list(_ORDENS.get(classe, _ORDENS["curta"]))
    pedido = provedor_pedido(texto) if texto else None
    if pedido and pedido != "heretic" and pedido in base:
        base.remove(pedido)
        base.insert(0, pedido)
    if venice_ligado:
        base.append("venice")
    if heretic_ligado:
        base.append("heretic")
    return base


def ordem_para(texto, escolha_manual=None, disponiveis=None,
               heretic_ligado=False, venice_ligado=False):
    """Ordem p/ app.py: especialista primeiro; escolha manual fora do
    padrao (groq) respeitada na frente; pedido explicito vence (exceto
    heretic, ultimo). Fora do mapa (github/cloudflare/local) = reserva
    depois dos especialistas, heretic continua ultimo absoluto."""
    classe = classificar(texto)
    ordem = ordem_provedores(classe, heretic_ligado, venice_ligado,
                             texto=texto)
    pedido = provedor_pedido(texto)
    manual = str(escolha_manual or "").lower()
    if not pedido and manual and manual != "groq" and manual in ordem:
        ordem.remove(manual)
        ordem.insert(0, manual)
    if disponiveis:
        extras = [p for p in disponiveis if p not in ordem]
        if ordem and ordem[-1] == "heretic":
            ordem = ordem[:-1] + extras + ["heretic"]
        else:
            ordem = ordem + extras
    return classe, ordem


class CircuitBreaker:
    def __init__(self, limiar=3, cooldown_s=120, relogio=time.time):
        self.limiar, self.cooldown_s, self.relogio = limiar, cooldown_s, relogio
        self._estado = {}

    def permite(self, provedor: str) -> bool:
        _falhas, aberto_ate = self._estado.get(provedor, [0, 0.0])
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
    nome = re.sub(r"[^a-z0-9_-]", "", str(nome or "").lower())
    raiz = base or os.path.join(os.path.dirname(__file__), "skills")
    caminho = os.path.join(raiz, nome + ".md")
    try:
        with open(caminho, encoding="utf-8") as f:
            return f.read()[:4000]
    except OSError:
        return ""


def _fatia(provedor, restante, faltam):
    if provedor == "heretic":
        try:
            teto = float(os.getenv("ZEUS_HERETIC_TIMEOUT_S", "") or 90)
        except Exception:
            teto = 90.0
        return max(5.0, min(teto, 180.0))
    teto = TIMEOUTS.get(provedor, 10)
    if faltam > 0 and restante > 2:
        teto = min(teto, max(1.0, restante * 0.6))
    return max(0.05, min(teto, restante))


def rotear(texto, enviar, json_mode=False, heretic_ligado=False,
           venice_ligado=False, breaker=None, log=None, cache=None,
           prazo_total_s=20.0):
    """enviar(provedor, timeout)->(texto, erro). Devolve (texto, rota).
    Prazo total de relogio; pendurado e abandonado na fatia e o proximo
    especialista entra com tempo reservado."""
    classe = classificar(texto, json_mode)
    if cache is not None and classe == "curta" and not json_mode:
        hit = cache.obter(texto)
        if hit:
            return hit, {"classe": classe, "provedor": "cache",
                         "agente": "cache", "tentativas": []}
    breaker = breaker if breaker is not None else CircuitBreaker()
    ordem = ordem_provedores(classe, heretic_ligado, venice_ligado,
                             texto=texto)
    tentativas, inicio = [], time.monotonic()
    for idx, provedor in enumerate(ordem):
        if not breaker.permite(provedor):
            tentativas.append((provedor, "breaker_aberto"))
            continue
        for tentativa in (1, 2):
            restante = prazo_total_s - (time.monotonic() - inicio)
            if provedor != "heretic" and restante < 0.05:
                tentativas.append((provedor, "prazo total estourado"))
                break
            timeout = _fatia(provedor, restante, len(ordem) - idx - 1)
            t0 = time.monotonic()
            pool = ThreadPoolExecutor(max_workers=1)
            fut = pool.submit(enviar, provedor, timeout)
            try:
                resposta, erro = fut.result(timeout=timeout)
            except _FutTimeout:
                resposta, erro = "", provedor + ": timeout"
            except Exception as e:
                resposta, erro = "", provedor + ": " + str(e)[:120]
            pool.shutdown(wait=False)
            if log is not None:
                log({"provedor": provedor, "agente": AGENTES.get(
                    provedor, (provedor, ""))[0], "classe": classe,
                    "latencia_s": round(time.monotonic() - t0, 3),
                    "ok": bool(resposta), "tentativa": tentativa})
            if resposta:
                breaker.registrar(provedor, True)
                tentativas.append((provedor, "ok"))
                if cache is not None and classe == "curta":
                    cache.guardar(texto, resposta)
                return resposta, {"classe": classe, "provedor": provedor,
                                  "agente": AGENTES.get(
                                      provedor, (provedor, ""))[0],
                                  "tentativas": tentativas}
            breaker.registrar(provedor, False)
            tentativas.append((provedor, erro or "vazio"))
            restante = prazo_total_s - (time.monotonic() - inicio)
            if (tentativa == 1 and _RE_TRANSITORIO.search(erro or "")
                    and breaker.permite(provedor) and restante > 2):
                continue
            break
    return "", {"classe": classe, "provedor": None, "agente": None,
                "tentativas": tentativas}
