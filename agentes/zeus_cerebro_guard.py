"""Hefesto d80f4271 — guarda cérebro/busca (30/12/2026).

Corrige dois furos provados no servidor:
1) executor busca_web chamava `_buscar_web_v90` (inexistente) -> `_buscar_web`.
2) NVIDIA_MODEL podia sobrescrever Nemotron 3 Ultra com Lightning (menor),
   derrubando o cérebro principal que Danilo mandou usar (mais token).

Sem segredo, sem gasto, sem parâmetro trade, sem app.py.
"""
import os
import time

MODELO_NEMOTRON_ULTRA = "nvidia/nemotron-3-ultra-550b-a55b"


def modelo_nvidia(env=None):
    """Ultra é o padrão/principal; Lightning nunca sobrescreve."""
    env = os.environ if env is None else env
    modelo = (env.get("NVIDIA_MODEL") or "").strip()
    if not modelo or "lightning" in modelo.lower():
        return MODELO_NEMOTRON_ULTRA
    return modelo


def ordem_provedores(classe="tarefa"):
    """Nemotron principal em tarefa/código; Groq rápido só conversa curta;
    Gemini mídia; Heretic sempre último (sem dado confidencial)."""
    classe = (classe or "tarefa").lower()
    if classe in ("conversa", "chat"):
        return ["groq", "nvidia", "gemini", "heretic"]
    if classe in ("midia", "mídia", "imagem", "audio", "áudio"):
        return ["gemini", "nvidia", "groq", "heretic"]
    return ["nvidia", "groq", "gemini", "heretic"]


def executor_busca_web(namespace):
    """Resolve a função real de busca do servidor.

    Aceita `_buscar_web` (nome provado) e, por compatibilidade, um
    `_busca_web_texto` já existente. Nunca `_buscar_web_v90`.
    """
    for nome in ("_buscar_web", "_busca_web_texto"):
        fn = namespace.get(nome)
        if callable(fn):
            def executar(args, _fn=fn):
                consulta = (args or {}).get("consulta", "")
                try:
                    return _fn(consulta)
                except TypeError:
                    # assinatura antiga do bot: _buscar_web(pedido, skill)
                    return _fn(consulta, None)
            return executar
    raise RuntimeError("busca_web sem executor: _buscar_web ausente no servidor")


def log_prova(provedor, modelo, inicio_monotonic, ferramenta=None):
    ms = int((time.monotonic() - inicio_monotonic) * 1000)
    base = f"llm respondeu: provedor={provedor} modelo={modelo} ms={ms}"
    return base + (f" ferramenta={ferramenta}" if ferramenta else "")
