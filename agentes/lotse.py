class Lotse:
    """Agente Lotse – responsável por revisão leve de propostas.

    Esta implementação fornece apenas a funcionalidade de apresentação
    (fatia leve) conforme solicitado.
    """

    def __init__(self, assinatura: str = "Lotse"):
        self.assinatura = assinatura

    def apresentar(self) -> str:
        """Retorna uma mensagem de apresentação em português (pt‑BR).

        Exemplo de saída:
            "Olá, eu sou o Lotse, agente de revisão leve de propostas."
        """
        return f"Olá, eu sou o {self.assinatura}, agente de revisão leve de propostas."

# Instância padrão para uso rápido
lotse = Lotse()
