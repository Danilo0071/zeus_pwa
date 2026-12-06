# Zeus — rosto como padrão + seletor de avatar de volta (branch `muse/zeus-rosto-com-escolha`)

> Branch de teste que virou correção na `main` (PR #4). Para voltar ao app original, é só não trocar a branch no Streamlit.

## O que o Danilo encontrou

Depois da PR #3, no Streamlit só ficou o robô. O botão de escolher o avatar tinha sumido, e a esfera, o olho e os Zeus não estavam mais lá.

## Causa raiz

No JavaScript do componente, o avatar inicial era `"sphere"`, e o handler de `streamlit:render` só chamava `applyAvatar()` quando `a.avatar !== avatar`. No primeiro render, quando o Python já mandava `"zeus_face"`, o avatar era atualizado sem aplicar — e, se a mensagem chegasse fora de ordem, o `frame()` caía no `else drawRobot(t)` para qualquer avatar que não fosse olho nem rosto. Sem o seletor, não tinha como trocar.

## O que foi corrigido

1. **Avatar inicial do JS agora é `"zeus_face"`** (não mais `"sphere"`).
2. **O handler aplica `a.avatar` sempre que ele vier**, mesmo que seja igual ao atual; no primeiro render sem avatar, força `"zeus_face"`.
3. **O robô só aparece quando o avatar é `"robot"` explicitamente.** Qualquer avatar desconhecido/nulo cai para `drawZeusFace` — nunca mais robô por engano. O título também tem fallback para o rosto.
4. **Selectbox "🤖 Avatar do Zeus" de volta na sidebar**, com o rosto como padrão (index 0), guardado em `session_state` para a escolha persistir entre reruns.
5. **Botõezinhos rápidos de volta**: Rosto, Zeus Animado, Imagem, Esfera, Olho, Robô, Zeus 3D — clicar muda o selectbox e dá rerun.
6. **O rosto continua sendo o padrão ao abrir.** `ZEUS_AVATAR_FIXO` agora é documentado como padrão, não como fixo.
7. O painel de baixo continua sem duplicar o avatar (só mostra o nome do avatar escolhido).

## O que não mudou

Boca garantida ao falar (4–30s após cada resposta), raios caindo, barba longa, falcão no ombro, memória e auto-aprendizado intactos.

## Como testar

- **Standalone:** abrir `zeus_rosto_teste.html` — abre no rosto. Clique em Olho, Robô e "Avatar desconhecido" (deve cair no rosto, nunca no robô).
- **Streamlit:** esperar o redeploy da main, abrir o Zeus — o rosto aparece no topo como padrão. Troque pelo selectbox ou pelos botõezinhos na sidebar e veja a esfera, o olho, o robô e os Zeus voltarem.
