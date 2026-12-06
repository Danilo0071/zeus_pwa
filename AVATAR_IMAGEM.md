# Avatar do Zeus: a imagem mitológica no topo (branch `muse/avatar-imagem-zeus`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## O que mudou

1. **A imagem que o Danilo mandou virou o avatar principal.**
   Zeus em quadrinhos (musculoso, barba branca, toga branca, cinto e
   braçadeiras douradas, segurando um raio, águia atrás, tempestade,
   templo grego, texto "ZEUS") agora aparece **no topo do app**,
   no componente principal de avatar, como opção padrão.
   Ela vai embutida no código em base64 (constante `ZF_ZEUS_IMG_B64`),
   então funciona no Streamlit Cloud sem depender de caminho de
   arquivo. O arquivo original também está no repo como
   `zeus_mitologico.jpg`, para uso futuro.

2. **Animação leve, sem travar.** A view nova (`zeus_img`) não usa
   Three.js: é só CSS + um pouco de JS —
   - tilt 3D no mouse (gira até ~8° quando você move o mouse);
   - flutuação vertical lenta;
   - flash de raio: um brilho branco-azulado que pisca a cada 2-4s;
   - brilho dourado pulsando ao redor da imagem;
   - zoom respirando bem leve (1.0 → 1.03).
   Tudo pausa quando a aba fica escondida. O loop do Three.js
   (`frame()`) pula completamente nessa view: sem `renderer.render`,
   sem `updateZeus`.

3. **Botõezinhos rápidos de troca de view, ao lado do seletor.**
   Logo abaixo do selectbox "🤖 Avatar do Zeus", na sidebar, tem
   5 botões: 🖼️ Imagem | Esfera | Olho | Robô | ⚡ Zeus 3D.
   Clicou, trocou na hora, sem abrir menu.

4. **O painel de baixo NÃO duplica mais o avatar.**
   O `zf_render_painel()` agora mostra só o nome do avatar atual
   em texto + a configuração de voz e música. Nada de segunda cópia
   animada, nada de preview de imagem, nada de 3D embaixo.
   Era uma segunda cópia animada que ajudava a travar o app.

## O que continua funcionando

- Esfera 3D, Olho Cibernético, Robô Digital e Zeus Mitológico 3D
  continuam nas opções, do mesmo jeito de antes.
- A correção anti-trava da branch anterior continua: 30fps, pausa
  com a aba escondida, dispose, e os dois 3D nunca rodam juntos.
- O aprendizado por memória e o auto-aprendizado não foram tocados.

## Como testar

1. **Sem Streamlit:** abrir `zeus_imagem_teste.html` (na pasta
   `~/workspace/zeus/`) no navegador — a imagem mexe (tilt com o
   mouse, flash do raio, flutuação) e pausa quando você troca de aba.
2. **No Streamlit (branch de teste):** Streamlit Cloud → Settings →
   branch `muse/avatar-imagem-zeus` (mesmos secrets). O app deve
   abrir direto com a imagem do Zeus no topo, animada, sem travar.
   Clique nos botõezinhos (Esfera, Olho, Robô, Zeus 3D, Imagem)
   para trocar a view na hora. Para voltar ao original, trocar a
   branch de volta para `main`.
