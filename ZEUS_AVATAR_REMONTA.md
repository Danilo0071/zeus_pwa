# Zeus — remontagem do componente do avatar (branch `muse/zeus-avatar-remonta`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request
> mergeado.** A PR fica aberta para conferência no app ao vivo antes
> de qualquer merge.

## Problema

Depois da PR #6 o Danilo atualizou a página e o Zeus continuou sem
aparecer: o selectbox já mostra "Zeus Rosto Cyberpunk" (o Python novo
chegou), mas o quadro do avatar continua mostrando o avatar antigo
(olho/robô) com o título terminando em "v3.0". O desenho do rosto
em si não tem exceção (reproduzido em Node na PR #6).

Suspeita: o iframe do componente preso na versão antiga.

## Causa provável

1. `_avatar_component` tinha `@st.cache_resource`: um componente
   declarado em cache devolve o objeto declarado antigo mesmo
   quando o `AVATAR_HTML` muda.
2. O componente era instanciado sempre com `key="zeus_avatar"`:
   quando o HTML mudava, o Streamlit reutilizava a mesma instância
   (o mesmo iframe, com o JS antigo) e só mandava novos args para
   ele — e o JS antigo não conhece `zeus_face`, então caía no robô.

## Correção (só na montagem do componente, o avatar não mudou)

- Removido o `@st.cache_resource` de `_avatar_component`: a função
  agora declara o componente toda vez que é chamada, escrevendo o
  HTML atual no disco e declarando o componente com o hash atual.
- A key do componente agora inclui o hash do `AVATAR_HTML`:
  `key=f"zeus_avatar_{_html_hash}"` (o mesmo hash usado no nome do
  componente, `zeus_avatar_<hash>`). Quando o HTML mudar, o
  Streamlit cria uma **instância nova** do componente (iframe
  novo), em vez de reutilizar o iframe antigo.
- Nada mais mudou: só 4 opções no selectbox (Zeus Rosto, Esfera,
  Olho, Robô), só o selectbox (sem botõezinhos), rosto como padrão,
  AVATAR_HTML v6 com raios sempre visíveis, try/catch no `frame()`
  com "[ ZEUS — ERRO ]", boca garantida ao falar, memória e
  auto-aprendizado intactos.

## Validação

- `python3 -m py_compile` OK, `ast.parse` OK
- `node --check` OK no JavaScript do componente
- `grep`: nenhum `@st.cache_resource` em `_avatar_component`
  (os outros 3 `@st.cache_resource` do arquivo, de outras funções,
  não foram tocados); nenhuma ocorrência da key antiga
  `key="zeus_avatar"`; `view_rapida_` ausente.

## Como conferir no app ao vivo (antes do merge)

Depois do merge desta PR, esperar o redeploy da main e recarregar
a página do Streamlit. Conferir:

1. O título do avatar no topo: tem que ser
   "[ ZEUS — ROSTO CYBERPUNK ]", não um título terminado em "v3.0".
2. Trocar o selectbox para Esfera / Olho / Robô e voltar para
   "Zeus Rosto Cyberpunk": o rosto aparece, com os raios caindo.
3. Se aparecer "[ ZEUS — ERRO ] ...", o texto do erro diz a causa.
