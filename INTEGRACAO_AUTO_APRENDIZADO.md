# Integração do `auto_aprendizado.py` no Zeus 3.0 — PARA APROVAÇÃO

> **Nada do `app.py` foi alterado ainda.** Este documento é o resumo
> claro das alterações propostas, para o Danilo aprovar antes de
> qualquer escrita no GitHub. O módulo novo já existe, já compila
> e já passou no teste unitário (ver abaixo).

## 1. Arquivo novo (só copiar, sem editar nada existente)

| Arquivo | Linhas | O que é |
|---|---|---|
| `auto_aprendizado.py` | 792 | Módulo isolado, só biblioteca padrão. Sem chave, sem `secrets.toml`, sem Streamlit. |

Copiar para a raiz do repo, ao lado do `app.py`.

## 2. Resumo das alterações propostas no `app.py` (para aprovar)

| # | Onde | Alteração | Linhas |
|---|---|---|---|
| 1 | Topo, depois dos imports de `zeus_acoes` / `zeus_roteador` | `from auto_aprendizado import aprender_com_llm_em_segundo_plano, contexto_para_prompt, processar_aprenda_manual, ciclo_evolucao_llm` | +1 |
| 2 | Dentro de `get_llm_response(session_id, prompt, model_choice, ...)`, antes de `msgs = _normalize(...)` | Injetar o RAG no system prompt: `ctx = contexto_para_prompt(prompt)` e `system = (system or SYS_PROMPT) + ("\n\n" + ctx if ctx else "")` | +2 |
| 3 | No fluxo do chat, logo depois de `add_message(session_id, ...)` com a resposta do LLM | Aprender em segundo plano, sem travar o chat: `aprender_com_llm_em_segundo_plano(prompt_usuario, resposta_llm, fonte_llm=provedor_usado)` | +1 |
| 4 | No tratamento de comandos, antes do fluxo normal | Atalho manual (já existia o formato, agora com dedup): `manual = processar_aprenda_manual(prompt)` — se não for `None`, devolver a confirmação e não seguir para o LLM | +3 |
| 5 | No tratamento de comandos, novo comando opcional | `zeus estudar <tema>`: chama `ciclo_evolucao_llm(tema)` e devolve o consenso salvo | +3 |

**Total no `app.py`: +10 linhas, 0 linhas originais apagadas.**
Nenhuma função existente é reescrita. Se `auto_aprendizado.py`
não estiver ao lado do `app.py`, o import falha — por isso o
passo 1 (copiar o arquivo) vem antes. Avatares, B2, `secrets.toml`
e provedores de LLM não mudam.

## 3. O que cada função faz (contrato)

- `aprender_com_llm(pergunta_usuario, resposta_llm, fonte_llm="") -> {"aprendido": bool, "motivo": str, "item": dict|None}`
  Chama o LLM Extrator com o prompt do módulo. O extrator devolve
  `{"topico", "pergunta_chave", "conhecimento", "fonte_llm", "data"}`
  ou `null`. `null` = nada gravado. Antes de gravar, verifica
  duplicado (similaridade >= 0,65) contra `memoria/fatos.json`.
  Erro de LLM/B2 vira `{"aprendido": False, "motivo": ...}` — o chat
  nunca quebra por causa do aprendizado.
- `aprender_com_llm_em_segundo_plano(...) -> threading.Thread`
  Mesma função, numa thread daemon. Não trava a resposta ao usuário.
- `buscar_top3(pergunta) -> list[dict]` — top 3 por similaridade.
- `contexto_para_prompt(pergunta) -> str` — devolve `""` se não há
  nada relevante, senão:
  `Use estes conhecimentos aprendidos anteriormente se forem relevantes, respondendo de forma natural:` + os top 3.
- `processar_aprenda_manual("aprenda: pergunta => resposta")`
  Devolve `None` se não for comando, senão salva com dedup.
- `ciclo_evolucao_llm(tema) -> {"tema", "consenso", "aprendido", "motivo", "resposta_especialista", "resposta_revisor"}`
  Especialista (groq) + revisor (gemini), consenso extraído por LLM,
  salvo só se houver consenso técnico claro.

## 4. Persistência (compatível, sem apagar nada)

- Leitura: `zf_mem_ler()` (B2) se disponível, senão arquivo local
  `memoria/fatos.json`.
- Gravação: `zf_b2_put_v2("memoria/fatos.json", ...)` se disponível,
  senão arquivo local. Só acrescenta no final, máx. 500 fatos.
- Formato gravado: `{"p": pergunta_chave, "r": conhecimento, "ts": data, "topico": ..., "fonte_llm": ...}`
  — `p/r/ts` são os mesmos que o `zf_mem_contexto` já lê hoje;
  `topico`/`fonte_llm` são campos extras, ignorados pelo código antigo.
- Filtro de sensível: senha, chave/token, CPF, cartão — nunca vira fato.

## 5. Validação já feita (antes de pedir aprovação)

```bash
python3 -m py_compile auto_aprendizado.py   # OK
python3 -c "import ast; ast.parse(open('auto_aprendizado.py').read())"  # OK
python3 auto_aprendizado.py                 # todos os testes passaram
```

Resultado do teste unitário (`if __name__ == "__main__":`, simulado,
sem B2, sem LLM real, sem rede):
- (a) `aprender_com_llm` aprendeu com resposta simulada, item no
  formato JSON exigido — OK
- (b) 1 fato salvo no storage em arquivo, duplicado não regravado,
  extrator `null` não salvou lixo — OK
- (c) `buscar_top3` recuperou o conhecimento numa nova consulta e
  `contexto_para_prompt` injetou a frase de contexto — OK
- Manual `aprenda: ... => ...` funciona, pergunta normal não é
  confundida — OK
- `ciclo_evolucao_llm` extraiu consenso especialista+revisor — OK

## 6. Para aprovar (responda uma destas)

- **"Aprova, coloca na main"** — eu subo `auto_aprendizado.py` e
  aplico as +10 linhas no `app.py` numa branch, mostro o diff,
  faço o merge na `main` e o Streamlit atualiza sozinho.
- **"Aprova, mas só na branch de teste"** — mesmo processo, mas
  fica em `muse/auto-aprendizado` para você testar no Streamlit
  trocando a branch, sem tocar na `main`.
- **"Muda alguma coisa"** — diga o que mudar antes de eu tocar
  no `app.py`.

## 7. Como testar depois da integração (no Streamlit)

1. No chat: `zeus aprender` não é mais necessário — pergunte algo
   técnico, por exemplo sobre halving do Bitcoin, e espere a resposta.
2. Pergunte de novo, de outro jeito, sobre o mesmo tema: a resposta
   deve usar o conhecimento aprendido, de forma natural.
3. Comando manual: `aprenda: Qual é a capital do Brasil? => Brasília é a capital do Brasil.`
4. Modo estudo: `zeus estudar halving do Bitcoin`
5. Conferir no B2: `memoria/fatos.json` deve ter os novos fatos,
   sem duplicados.
