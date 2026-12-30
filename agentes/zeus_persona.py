"""Zeus Persona Engine — Python puro, sem dependência nova.

Montador único de prompt para /conversa (app iPhone), Streamlit e Telegram.
Card (Character Card V2/V3) + lorebook por gatilho, JSON de poucos KB,
cache em memória. Bot-hosting só monta e chama a API: nada pesado aqui.
"""
import json
import os
import re
import unicodedata

_BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "persona")
_cache = {}


def _carregar(nome):
    if nome not in _cache:
        with open(os.path.join(_BASE, nome), encoding="utf-8") as f:
            _cache[nome] = json.load(f)
    return _cache[nome]


def card():
    return _carregar("zeus_card.json")["data"]


def lorebook():
    return _carregar("lorebook.json")["entries"]


def _norm(texto):
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def lore_relevante(mensagem, limite=3):
    """Entradas do lorebook cujos gatilhos aparecem na mensagem."""
    m = _norm(mensagem)
    achadas = []
    for e in sorted(lorebook(), key=lambda x: x.get("insertion_order", 99)):
        if not e.get("enabled", True):
            continue
        if any(_norm(k) in m for k in e.get("keys", [])):
            achadas.append(e["content"])
        if len(achadas) >= limite:
            break
    return achadas


def exemplos(limite=4):
    """Diálogos de exemplo do card como pares (user, char)."""
    pares = []
    for bloco in card().get("mes_example", "").split("<START>"):
        u = re.search(r"\{\{user\}\}:\s*(.+)", bloco)
        c = re.search(r"\{\{char\}\}:\s*(.+)", bloco, re.S)
        if u and c:
            pares.append((u.group(1).strip(), c.group(1).strip()))
    return pares[:limite]


def montar_prompt(mensagem, canal="app", historico=None, memoria=None):
    """Prompt único dos três canais. Retorna (system, mensagens)."""
    c = card()
    partes = [c["system_prompt"], f"Personalidade: {c['personality']}.",
              f"Apresentação: {c['first_mes']}"]
    lore = lore_relevante(mensagem)
    if lore:
        partes.append("Fatos relevantes:\n- " + "\n- ".join(lore))
    if memoria:
        partes.append("Memória do Danilo:\n" + str(memoria)[:2000])
    partes.append(c.get("post_history_instructions", ""))
    mensagens = []
    for u, r in exemplos():
        mensagens.append({"role": "user", "content": u})
        mensagens.append({"role": "assistant", "content": r})
    for h in (historico or [])[-10:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant"):
            mensagens.append({"role": h["role"], "content": str(h.get("content", ""))[:2000]})
    mensagens.append({"role": "user", "content": mensagem})
    return "\n\n".join(p for p in partes if p), mensagens


def frase_apresentacao():
    return card()["first_mes"]
