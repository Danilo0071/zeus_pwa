"""Chamador Rust da linguistica (Hefesto d80f4271, troca 1, 01/01/2027).

Um bloco por vez (ordem Danilo): so decompor()/bloco_prompt() passam
pelo binario Rust zeus-chat-linguistica-sombra; contexto/historico/
lista/memoria/correcao continuam no Python zeus_linguistica (proxima
troca compara de novo). Qualquer falha do binario (ausente, timeout,
JSON invalido, exit != 0) cai no Python puro: o servidor nunca fica
sem linguistica por causa do Rust.

Rollback sem publicar codigo novo: ZEUS_LINGUISTICA_RUST=0 no ambiente
(ou apagar este arquivo: _linguistica() do servidor volta ao Python).
Binario: ZEUS_LINGUISTICA_RUST_BIN ou agentes/zeus-chat-linguistica-sombra
ao lado deste modulo. Nao toca trade, nao grava nada, sem rede.
"""
import functools
import json
import os
import subprocess

try:
    from agentes import zeus_linguistica as _py
except Exception:  # host roda com agentes/ no sys.path
    import zeus_linguistica as _py

_TIMEOUT_S = 0.5


def _ligado():
    return os.getenv("ZEUS_LINGUISTICA_RUST", "1").strip() != "0"


def _binario():
    caminho = os.getenv("ZEUS_LINGUISTICA_RUST_BIN", "").strip()
    if caminho:
        return caminho
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "zeus-chat-linguistica-sombra")


@functools.lru_cache(maxsize=256)
def _rust(texto):
    """JSON do binario ou None (fallback). Cache: o servidor chama
    decompor varias vezes na mesma frase."""
    if not _ligado() or not (texto or "").strip():
        return None
    try:
        r = subprocess.run([_binario()], input=texto + "\n",
                           capture_output=True, text=True,
                           timeout=_TIMEOUT_S)
        if r.returncode != 0:
            return None
        dados = json.loads(r.stdout.strip().splitlines()[0])
        return dados if isinstance(dados, dict) else None
    except Exception:
        return None


def fonte(texto):
    """'rust' se o binario respondeu esta frase, senao 'python'."""
    return "rust" if _rust(texto) else "python"


def decompor(texto, contexto=None):
    """Python como base (contexto/referencias resolvidas/regras) e
    Rust mandando nos campos da troca 1 quando responde. Campo que
    o Rust nao tem nao apaga o do Python."""
    d = dict(_py.decompor(texto, contexto))
    r = _rust(texto)
    if not r:
        d["fonte_linguistica"] = "python"
        return d
    if r.get("intencoes"):
        # uniao na ordem do Rust + o que so o Python viu (multi)
        d["intencoes"] = list(r["intencoes"]) + [
            i for i in d.get("intencoes", []) if i not in r["intencoes"]]
        d["multi"] = len(d["intencoes"]) >= 2
    if r.get("sequencia"):
        d["sequencia"] = list(r["sequencia"])
    if r.get("continuacao"):
        d["continuacao"] = r["continuacao"]
    if r.get("correcao") and not d.get("correcao"):
        d["correcao"] = (texto or "").strip()[:90]
    if r.get("pagar_apagar"):
        d["pagar_apagar"] = r["pagar_apagar"]
    if r.get("recuperar"):
        d["recuperar"] = True
    if r.get("referencias"):
        d["referencias"] = sorted(set(d.get("referencias", []))
                                   | set(r["referencias"]))
    d["intencao_rust"] = r.get("intencao", "")
    d["pragmatica"] = r.get("pragmatica", {})
    d["fonte_linguistica"] = "rust"
    return d


def bloco_prompt(texto, contexto=None):
    bloco = _py.bloco_prompt(texto, contexto)
    r = _rust(texto)
    if not r:
        return bloco
    p = r.get("pragmatica") or {}
    extras = []
    if p.get("clarificar"):
        extras.append("- CLARIFICAR (ambiguo+destrutivo): pergunta o que "
                      "e antes de executar; nao apaga/envia no chute")
    if p.get("ack") == "sim":
        extras.append("- ACK: Danilo confirmou (beleza/bora); executa o "
                      "combinado, nao repergunta")
    elif p.get("ack") == "segurar":
        extras.append("- SEGURAR: Danilo pediu pausa/correcao; para e "
                      "ouve a correcao antes de agir")
    if p.get("humor") == "desabafo":
        extras.append("- DESABAFO: so acolhe, nao propoe conserto nem "
                      "executa nada")
    if p.get("ops"):
        extras.append("- OPS %s: estado do sistema dito por ele; "
                      "confere no contexto recente antes de concluir"
                      % p["ops"])
    if p.get("precisa_contexto_recente") and not p.get("clarificar"):
        extras.append("- REFERENCIA ao contexto recente: resolve pelo "
                      "historico desta conversa, nao inventa")
    if not extras:
        return bloco
    if not bloco:
        bloco = "LINGUISTICA (estrutura do pedido do Danilo, respeite tudo):"
    return bloco + "\n" + "\n".join(extras)


# --- resto da API que o servidor usa: Python, intacto nesta troca ---
resposta_continuacao = _py.resposta_continuacao
resposta_lista_contexto = _py.resposta_lista_contexto
resposta_memoria_contexto = _py.resposta_memoria_contexto
resposta_memoria_geral = _py.resposta_memoria_geral
resposta_correcao_contexto = _py.resposta_correcao_contexto
_historico = _py._historico
_itens_lista = _py._itens_lista
_feitos_lista = _py._feitos_lista
_projeto_objetivo = _py._projeto_objetivo
