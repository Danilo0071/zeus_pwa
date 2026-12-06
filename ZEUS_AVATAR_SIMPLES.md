# Zeus — seletor de avatar simples (branch `muse/zeus-avatar-simples`)

> Branch de teste. **Não mexe na `main` até o merge.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## O erro que o Danilo fotografou

`streamlit.errors.StreamlitWidgetAlreadyInstantiatedError` em
`app.py`, na linha `st.session_state["avatar_sel"] = ...`.

**Causa:** o selectbox "Avatar do Zeus" é criado com
`key="avatar_sel"` e, DEPOIS, no mesmo run, os botõezinhos rápidos
faziam `st.session_state["avatar_sel"] = _nome_view`. O Streamlit
proíbe atribuir a session_state de um widget DEPOIS que o widget
já foi instanciado naquele run — o app quebrava inteiro e o Zeus
não aplicava.

## O que mudou

1. **Botõezinhos rápidos removidos por completo.** Fica SÓ o
   selectbox "🤖 Avatar do Zeus" no topo/sidebar. Nenhuma
   atribuição a `avatar_sel` depois da criação do widget.
2. **Só 4 opções no selectbox**, como era antigamente, com o
   rosto primeiro (padrão):
   - Zeus Rosto Cyberpunk (fala) — o rosto que fala, com boca,
     barba longa, raios caindo e falcão no ombro
   - Esfera 3D (Cyberpunk)
   - Olho Cibernético
   - Robô Digital
3. **Opção antiga salva é resetada antes do selectbox:** se a
   sessão guardou uma view que não existe mais (ex.: "Zeus
   Mitológico 3D (com raios)", que era a seleção do Danilo na
   foto), o app reseta para o rosto ANTES de criar o widget.
   Atribuir antes da criação é permitido; depois, não.
4. **O Zeus aplica como padrão:** JS continua com avatar inicial
   `"zeus_face"`, handler aplica `a.avatar` sempre, e qualquer
   avatar desconhecido cai para `drawZeusFace` (robô só quando
   escolhido explicitamente).

Nada muda na boca garantida ao falar, nos raios caindo, na barba,
no falcão, nem na memória/auto-aprendizado. Nenhum outro botão
foi tocado (memória, voz, Testar voz, Limpar conversa, etc.).

## Como testar no Streamlit

Esperar o redeploy automático da main, abrir o Zeus: o rosto
aparece no topo como padrão. Na sidebar, só o selectbox "Avatar
do Zeus", com 4 opções. Troque para Esfera, Olho ou Robô e volte
para o Rosto — sem erro vermelho.
