"""Carimbos no fluxo sinal -> aprovacao -> posicao (so registra, nao bloqueia).

Usa as assinaturas REAIS de agentes/zeus_carimbos.py:
  carimbar_sinal(agora: datetime | None = None) -> {t_sinal, t_sinal_sp}
  carimbar_aprovacao(t_sinal_iso: str, agora=None)
      -> {t_aprovacao, t_aprovacao_sp, dt_ms, dentro_limite}  (LIMITE_DT_MS=1000)
  carimbar_posicao(t_sinal_iso, t_aprovacao_iso, preco_entrada, pico,
                   preco_atual, agora=None)
      -> {t_posicao, t_posicao_sp, pico, devolucao_pct, dt_ms}
"""
try:
    from agentes.zeus_carimbos import (
        LIMITE_DT_MS,
        carimbar_aprovacao,
        carimbar_posicao,
        carimbar_sinal,
    )
except ImportError:  # execucao direta dentro de agentes/
    from zeus_carimbos import (  # type: ignore
        LIMITE_DT_MS,
        carimbar_aprovacao,
        carimbar_posicao,
        carimbar_sinal,
    )


def registrar_fluxo(preco_entrada, pico, preco_atual,
                    agora_sinal=None, agora_aprovacao=None, agora_posicao=None,
                    sink=None):
    """Registra dt_ms/dentro_limite/devolucao_pct do fluxo completo.

    Nunca bloqueia: dentro_limite=False e so registro. `sink` opcional
    recebe o dict (ex.: log/auditoria); falha do sink nao propaga.
    """
    sinal = carimbar_sinal(agora_sinal)
    aprovacao = carimbar_aprovacao(sinal["t_sinal"], agora_aprovacao)
    posicao = carimbar_posicao(
        sinal["t_sinal"], aprovacao["t_aprovacao"],
        preco_entrada, pico, preco_atual, agora_posicao,
    )
    registro = {
        **sinal,
        **aprovacao,
        **posicao,
        "limite_dt_ms": LIMITE_DT_MS,
        "dentro_limite": abs(aprovacao["dt_ms"]) <= LIMITE_DT_MS,
    }
    if sink is not None:
        try:
            sink(registro)
        except Exception:
            pass
    return registro
