# Zeus — Resumo das mudanças (branch `muse/zeus-unico-memoria`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só trocar a branch de volta para `main`.

## O que foi entregue nesta branch

1. **`app.py` atualizado** — o mesmo `app.py` da `main`
   (SHA `290f559136efbde4be2245c5dee24c4a5a2690fd`, 10.312 linhas),
   com **só adições**: +151 linhas. Nenhuma linha original foi
   apagada ou reescrita, exceto 1 linha do `processar_prompt`
   que foi mantida dentro da nova versão da função.
2. **`zeus_memoria_treino.py` (novo, 686 linhas)** — módulo de
   aprendizado por memória, ao lado do `app.py`, para o `import`
   funcionar no Streamlit. Sem fine-tuning, sem modelo local,
   sem ler `secrets.toml`, sem chave nenhuma.
3. **`RESUMO_MUDANCAS.md`** — este arquivo.

## O que a integração faz (só no `app.py`)

- **Import opcional** logo após o bloco dos módulos locais:
  `import zeus_memoria_treino`. Se o arquivo não estiver ao lado
  do `app.py`, o Zeus continua funcionando normal, só sem o
  aprendizado novo (`ZEUS_MEMORIA_OK = False`).
- **Pontes `_zf_memoria_*`**: passam as funções do próprio app
  explicitamente para o módulo de memória
  (`get_llm_response`, `get_recent_context`, `zf_mem_ler`,
  `zf_mem_ensinar`, `zf_b2_put_v2`). Assim o módulo não precisa
  reimportar o `app` (o que executaria o app de novo no Streamlit).
- **Comandos no chat** (fala ou escreve no avatar):
  - `zeus aprender` — aprende com a conversa atual e grava só
    os fatos novos no B2 (`memoria/fatos.json`), filtrando
    senha/chave/dados sensíveis e duplicados.
  - `consolidar memoria` — junta duplicados, com backup
    versionado em `memoria/fatos_backup_<data>.json` antes de regravar.
  - `zeus rotina memoria` — aprendizado nas 5 sessões mais
    recentes + consolidação (a mesma rotina que o GitHub Actions
    pode chamar).
- **Aprendizado automático**: a cada 5 mensagens no chat, o app
  tenta aprender com a sessão, dentro de `try/except` — se falhar,
  o chat continua normal, sem erro para o usuário.
- **Botões na sidebar** (seção “🧠 Memória (aprendizado)”):
  “📚 Aprender desta conversa” e “🧹 Consolidar memória”.

## O que foi preservado — avatares

Nada de avatar foi alterado, removido ou renomeado. O bloco
`AVATAR CYBERPUNK (Esfera 3D / Olho / Robô) + VOZ` (`AVATAR_HTML`,
`render_avatar_voice`, `AVATAR_MAP`) e os avatares
`ZF_AVATAR_CLASSICO`, `ZF_AVATAR_ACAO`, `ZF_AVATAR_SUPREMO` e
`ZF_AVATARES` estão byte a byte iguais aos da `main` (verificado
por comparação de texto). Os arquivos `robo.jpg`, `olho.jpg` e
`esfera.jpg` não são referenciados por nome no código — o avatar
é desenhado em HTML/JS/SVG dentro do próprio `app.py` — e
também não foram tocados.

## O que NÃO foi feito / o que falta

- **“Marpa / mapa”**: foi erro de transcrição do Danilo, ele não
  sabe o que é. Ignorado completamente — **nada foi removido**
  por causa disso.
- **Módulos que não existem no repo** (e já não existiam antes):
  `zeus_agente.py`, `zeus_lab.py` e `cofre_b2.py`. Os imports
  deles no `app.py` original já eram `try/except` e continuam
  assim — nada foi inventado para substituí-los.
- **`zeus_roteador.py`** não foi embutido separadamente: as 366
  linhas dele já estão, idênticas, dentro de `zeus_acoes.py`.
- **Arquivo único (`zeus_unico.py`)**: não foi feito nesta
  entrega — o foco mudou para colocar o aprendizado direto no
  `app.py`, para testar no Streamlit. Se quiser depois, dá para
  gerar o arquivo único a partir desta branch.
- **Secrets**: nada mudou. Continua tudo em
  `.streamlit/secrets.toml` / Secrets do Streamlit Cloud.
  Nenhuma chave foi colocada no código.

## Ajuste no `zeus_memoria_treino.py` (além do original)

- `_carregar_funcoes_do_app()` agora olha primeiro para o
  `__main__` (que, no Streamlit, é o próprio `app.py`) antes de
  tentar `import app`. Isso evita reexecutar o app ao carregar
  as funções. Fora do Streamlit (dry-run), o comportamento
  antigo continua igual.

## Como testar no Streamlit a partir desta branch

### Opção 1 — Streamlit Cloud (recomendado)
1. No Streamlit Cloud, abra o app do Zeus → **Settings** →
   **General** → troque a branch de `main` para
   `muse/zeus-unico-memoria` → **Save** (ou crie um app novo
   apontando para essa branch, para não mexer no app atual).
2. Aguarde o deploy. Os Secrets continuam os mesmos.
3. No chat, diga: `zeus aprender`
   - Esperado: “✅ Aprendizado por memória: X mensagens
     analisadas, Y fato(s) novo(s) guardado(s) no B2...”
4. Na sidebar, seção “🧠 Memória (aprendizado)”, teste os dois
   botões: “📚 Aprender desta conversa” e
   “🧹 Consolidar memória”.
5. Confira no B2 (ou no painel “Ensinar Memoria” do app) se
   `memoria/fatos.json` ganhou os fatos novos.

### Opção 2 — local (só para conferir sintaxe, sem rodar o app)
```bash
git fetch && git checkout muse/zeus-unico-memoria
python3 -m py_compile app.py zeus_memoria_treino.py
python3 zeus_memoria_treino.py --consolidar   # dry-run: não grava no B2
```

### Voltar atrás
Troque a branch de volta para `main` no Streamlit Cloud (ou
`git checkout main` localmente). Nada na `main` foi alterado.
