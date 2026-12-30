# Hefesto d80f4271 — publicar/provar (main/navegador logado)

Sem parâmetro trade, sem app.py completo, sem gasto/segredo.
Não esperar agentes internos; frente paralela enquanto Danilo testa voz.

1. Branch própria a partir de main atual. Adicionar
   `agentes/zeus_cerebro_guard.py` + `tests/test_zeus_cerebro_guard.py`
   (arquivos desta pasta, idênticos).
2. Em `agentes/zeus_app_servidor.py`:
   - trocar toda chamada `_buscar_web_v90(...)` por `_buscar_web(...)`;
   - executor toolcall: `"busca_web": executor_busca_web(globals())`
     (import de `agentes.zeus_cerebro_guard`);
   - modelo NVIDIA: usar `modelo_nvidia()` no lugar de ler
     `NVIDIA_MODEL` direto (Lightning não sobrescreve Ultra);
   - ordem tarefa/código: `ordem_provedores("tarefa")`
     (nvidia→groq→gemini→heretic); conversa curta groq primeiro;
   - log de cada resposta: `log_prova(provedor, modelo, inicio, ferramenta)`.
3. PR, merge, pull+restart `zeuz_bot` no bot-hosting.
4. Prova viva no servidor (log, sem segredo):
   - conversa tarefa: log `provedor=nvidia modelo=nvidia/nemotron-3-ultra-550b-a55b ms=...`
     — fallback de outro provedor NÃO conta como Nemotron;
   - busca: pedido fato atual com link → ferramenta=busca_web no log e
     resposta com URL; erro `_buscar_web_v90` ausente;
   - rodar `tests/test_zeus_cerebro_guard.py` no servidor: 5/5.
5. Se NVIDIA timeout / Gemini 404 / Groq 403 persistirem: reportar
   provedor+erro+ms de cada um, sem expor chave; não chamar pronto.

Prova local já feita: py_compile OK, unittest 5/5 PASS (guard) e
toolcall 6/6 PASS. Prova viva no servidor ainda NÃO feita por este
subagente (sem navegador logado) — main publica/prova pelos passos acima.
