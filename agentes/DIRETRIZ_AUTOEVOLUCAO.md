# Diretriz de autoevolução do Zeus

Política de evolução do Zeus, registrada em 2026-12-06 a pedido do Danilo.
Todo trabalho futuro de evolução segue esta diretriz. Ela não muda o
portão de aprovação: nada é aplicado sem `CONFIRMAR <id>` no Telegram.

## 1. Modularidade estrita

- Toda funcionalidade nova nasce como um **módulo Python isolado** em
  `agentes/` (ou na raiz, quando for o caso), com responsabilidade única,
  entrada/saída claras e só a biblioteca padrão quando possível.
- **Não dividir `app.py` nem `bot_telegram_loop.py` em módulos.**
  Os dois arquivos são grandes, mas a divisão é risco alto de regressão
  (a ordem de definição no `app.py` já quebrou comandos uma vez — PR #14)
  e está fora de escopo. Limite deliberado, não esquecimento.
- Novos módulos entram com **import tolerante + flag** (`ZEUS_*_OK`): se o
  módulo faltar, o resto funciona como antes.

## 2. Credenciais

- **Nunca** escrever chaves de API, tokens ou senhas no código-fonte.
- Ler exclusivamente via variáveis de ambiente ou `st.secrets`
  (`os.getenv` / `st.secrets`). Nenhum segredo em log, mensagem ou teste.
- Os scaffolds gerados pela Blueprint Factory seguem a mesma regra
  (`.env.example` só com nomes de variáveis vazios).

## 3. Núcleo imutável

- Nunca alterar arquivos críticos de produção diretamente: gerar um
  **patch isolado** (branch), validar sintaxe (`py_compile`/`ast.parse`)
  e testes, e obter **aprovação explícita do operador** antes de integrar
  (PR + merge na main + read-back byte-idêntico).

## 4. Ciclo de autoevolução (5 etapas)

Toda evolução segue estas etapas, nesta ordem:

1. **DIAGNÓSTICO** — causa raiz, impacto em latência/memória e
   dependências afetadas. O diagnóstico estruturado fica em
   `evidencias["diagnostico"]` da proposta.
2. **ARQUITETURA** — solução mínima viável em módulo isolado, com
   contrato de interface (inputs, outputs, exceções).
3. **SÍNTESE E TESTE** — código completo + script de verificação isolada
   (sintaxe, mock de APIs, teste de borda). Sem placeholders.
4. **DESTILAÇÃO DE APRENDIZADO** — resumo em JSON
   `{problema, causa_raiz, solucao_aplicada, regra_preventiva}` registrado
   como lição em `memoria/licoes.json` (`agentes/zeus_licoes.py`):
   resultado `"aplicada"` quando a mudança passa nos testes e é aplicada,
   `"revertida"` quando o teste pós-mudança falha e há rollback.
5. **PORTÃO DE APROVAÇÃO** — diff/módulo testado + impacto esperado,
   aguardando `CONFIRMAR <id>` no Telegram antes da integração.

### Lições

- Antes de propor, o orquestrador consulta as lições
  (`consultar_licoes(tema)`) e as inclui na proposta — para não repetir
  uma abordagem que já falhou.
- `zeus licoes` lista as lições recentes no app.
- Não confundir com `memoria/licoes_trades.json`: aquele é do trader
  (padrões de acerto/erro por trade), outro formato, outro módulo.

## 5. Blueprint Factory (autorreplicação)

- `agentes/zeus_blueprint.py` gera o scaffold completo de um novo agente
  especializado, com o **Motor** separado da **Configuração**:
  `engine/` (orquestrador, roteador de LLMs, memória, ferramentas),
  `config/` (`.env.example` + persona/objetivo), `requirements.txt`,
  `Dockerfile` leve, `bootstrap.py`, `README.md`.
- O código gerado é real e executável, sem placeholders.
- Gatilho: "cria um novo agente para X" / "replica o Zeus para X" gera o
  blueprint e o propõe pelo fluxo de evolução (arquivos novos em
  `blueprints/<nome>/`). O portão `CONFIRMAR` aplica; **nunca** criar
  repositório nem enviar nada sem aprovação.

## 6. O que NÃO muda

- Portão `CONFIRMAR`/`CANCELAR` do Telegram (só o chat autorizado).
- Rollback automático se o teste pós-mudança falhar.
- Trader (filtros, limites, risco), avatares, voz/TTS, dark web,
  curiosidade (`SALVAR`/`DESCARTAR`), rotina diária, memória direta,
  NVIDIA: fora desta diretriz, só mexer com pedido próprio.
