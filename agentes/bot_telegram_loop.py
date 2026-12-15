# bot_telegram_loop.py
# Loop do bot Telegram com fiação do gatilho de persistência.

# Imports tolerantes
try:
    from agentes.zeus_gatilho_runtime import instalar_gatilho
except Exception:  # pragma: no cover
    instalar_gatilho = None

try:
    from agentes.b2_modulos import b2_baixar, b2_salvar, b2_listar
except Exception:  # pragma: no cover
    b2_baixar = b2_salvar = b2_listar = None

try:
    from agentes.reportar import reportar_issue_157 as reportar
except Exception:  # pragma: no cover
    reportar = None

# Configura o gatilho, tolerante a falhas
if instalar_gatilho and b2_baixar and b2_salvar and b2_listar and reportar:
    tick_licao = instalar_gatilho(
        b2_baixar,
        b2_salvar,
        b2_listar,
        reportar=reportar,
    )
else:
    # fallback no‑op para que o bot continue funcionando
    def tick_licao():  # type: ignore
        pass

def run_bot_loop():
    """Executa o loop principal do bot com intervalo de 20 minutos."""
    import time

    while True:
        # ... (outras tarefas do bot) ...

        # Executa o gatilho de persistência
        tick_licao()

        # Aguarda 20 minutos antes da próxima iteração
        time.sleep(20 * 60)

if __name__ == "__main__":
    run_bot_loop()
