# Wiring em agentes/zeus_app_servidor.py (publicação, main/navegador)

Ordem preservada: atalhos determinísticos v108 (calculadora/relógio/clima/
persona/busca explícita) rodam ANTES, sem LLM. Só a conversa livre
(`_conversa_livre_v100`) passa a usar function calling + histórico.

```python
def _conversa_toolcall(mensagem, historico, llm_fn):
    try:
        from agentes.zeus_toolcall import executar_loop
    except Exception:
        return None  # fallback: caminho atual, nunca quebra a conversa
    executores = {
        "busca_web": lambda a: _busca_web_texto(a.get("consulta", "")),
        "memoria_ler": lambda a: _memoria_ler_texto(a.get("tema", "")),
        "calculadora_relogio": lambda a: _calc_relogio_texto(a.get("expressao", "")),
        "clima": lambda a: _clima_texto(a.get("cidade", ""), a.get("quando", "agora")),
        "navegador_computador": lambda a: _enfileirar_navegador(a.get("tarefa", "")),
        "github_ler": lambda a: github_acao(a.get("pedido", "")),
    }
    # llm_fn(mensagens, ferramentas): roteador por classe existente
    # (Groq conversa / Nemotron tarefa / Gemini mídia / Heretic último),
    # devolvendo {"content": ...} ou {"tool_calls": [...]}.
    return executar_loop(mensagem, historico, llm_fn, executores,
                         system_persona=_persona_system(mensagem))
```

Ligar os executores às funções já existentes no servidor (busca web,
memória R2/B2 leitura, calculadora/clima v108, fila do computador,
`github_acao` leitura). Histórico: passar as últimas mensagens da sessão
do app que o servidor já recebe/guarda. Log por passo: ferramenta+ms+
provedor. Ação séria volta `aguardando_confirmacao` e o app mostra
CONFIRMAR/CANCELAR antes de reexecutar com `confirmado=True`.
