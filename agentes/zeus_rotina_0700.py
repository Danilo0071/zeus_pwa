import math


def montar_resumo_0700(dados: dict) -> str:
    """
    Monta um resumo curto em PT‑BR a partir dos dados fornecidos.

    Espera‑se as chaves:
        - saldo_usdt
        - resultado_dia_usdt
        - meta_dia_usdt
        - licoes (lista de str)
        - posicoes (lista de str)

    Caso alguma chave esteja ausente, o texto indica "sem dado".
    Se os valores numéricos não forem convertíveis, são tratados como ausentes.
    """
    if not isinstance(dados, dict):
        return "dados inválidos"

    # Só números finitos são dados válidos; zero continua sendo válido.
    def numero(val):
        if isinstance(val, bool):
            return None
        try:
            num = float(val)
        except (TypeError, ValueError, OverflowError):
            return None
        return num if math.isfinite(num) else None

    def fmt(val):
        num = numero(val)
        if num is None:
            return "sem dado"
        return f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    saldo = fmt(dados.get("saldo_usdt"))
    resultado = fmt(dados.get("resultado_dia_usdt"))
    meta = fmt(dados.get("meta_dia_usdt"))

    # Não inferir zero quando qualquer um dos valores estiver ausente.
    meta_val = numero(dados.get("meta_dia_usdt"))
    resultado_val = numero(dados.get("resultado_dia_usdt"))
    if meta_val is None or resultado_val is None:
        faltam_str = "sem dado"
    else:
        diferenca = meta_val - resultado_val
        faltam_str = fmt(max(0, diferenca)) if math.isfinite(diferenca) else "sem dado"

    licoes = dados.get("licoes")
    if isinstance(licoes, list):
        licoes_str = "; ".join(str(i) for i in licoes) if licoes else "nenhuma"
    else:
        licoes_str = "sem dado"

    posicoes = dados.get("posicoes")
    if isinstance(posicoes, list):
        posicoes_str = "; ".join(str(p) for p in posicoes) if posicoes else "nenhuma"
    else:
        posicoes_str = "sem dado"

    resumo = (
        f"Saldo: {saldo} USDT | Resultado do dia: {resultado} USDT | "
        f"Meta do dia: {meta} USDT | Falta para meta: {faltam_str} USDT\n"
        f"Lições: {licoes_str}\n"
        f"Posições: {posicoes_str}"
    )
    return resumo
