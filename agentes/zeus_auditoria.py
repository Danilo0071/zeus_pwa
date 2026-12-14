'''agentes/zeus_auditoria.py

Script de auditoria do consumo B2/R2.
Ele exibe os percentuais de consumo já conhecidos e tenta listar as fontes
de maior consumo. Como o projeto não dispõe de métricas reais, a função
``obter_consumo_por_fonte`` retorna um dicionário vazio, indicando que a
coleta ainda não está implementada.

O objetivo é cumprir a demanda de "responder aqui com números" e indicar
o que ainda falta medir.
''' 

from typing import Dict

# Dados estáticos fornecidos nas instruções.
B2_CAP_DIARIO = 100  # percentual de capacidade total
B2_CONSUMO_ONTEM = 100  # 20:52
B2_CONSUMO_HOJE = 75    # 05:44


def obter_consumo_por_fonte() -> Dict[str, int]:
    """Retorna um dicionário ``fonte -> quantidade de operações``.

    No contexto atual não há fonte de dados disponível, portanto retornamos
    um dicionário vazio. Essa função serve como ponto de extensão para que,
    futuramente, métricas reais sejam inseridas.
    """
    # TODO: integrar com o monitoramento real (ex.: Prometheus, CloudWatch).
    return {}


def relatorio_auditoria() -> str:
    """Gera o texto do relatório de auditoria.
    """
    linhas = []
    linhas.append("--- Auditoria B2/R2 ---")
    linhas.append(f"Consumo ontem (20:52): {B2_CONSUMO_ONTEM}% do cap ({B2_CAP_DIARIO}%).")
    linhas.append(f"Consumo hoje (05:44): {B2_CONSUMO_HOJE}% do cap ({B2_CAP_DIARIO}%).")
    linhas.append("")
    linhas.append("Consumo por fonte (operções):")
    consumo_fonte = obter_consumo_por_fonte()
    if consumo_fonte:
        for fonte, qtd in sorted(consumo_fonte.items(), key=lambda x: x[1], reverse=True):
            linhas.append(f"- {fonte}: {qtd}")
        # Identifica a maior fonte
        maior_fonte = max(consumo_fonte, key=consumo_fonte.get)
        linhas.append(f"\nA fonte que mais consumiu foi '{maior_fonte}'.")
        linhas.append("Para cortar custos sem impactar a operação, recomenda‑se revisar")
        linhas.append("caches ou leituras redundantes nas áreas de maior consumo.")
    else:
        linhas.append("- Dados de consumo por fonte ainda não coletados.")
        linhas.append("Falta implementar a coleta de métricas de leitura/escrita por")
        linhas.append("fonte (ponte, vigia, fila do agente, app, chat, robô).")
        linhas.append("Quando disponíveis, analisar quais fontes podem ser otimizadas")
        linhas.append("sem gerar custo adicional.")
    return "\n".join(linhas)


if __name__ == "__main__":
    print(relatorio_auditoria())
