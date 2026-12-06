# Zeus Rosto Cyberpunk — o rosto que fala (branch `muse/zeus-rosto-falante`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## Por que não é um humano 3D realista completo

O Danilo rejeitou os Zeus 3D anteriores porque pareciam bonecos de
bloco, não humanos. Um humano 3D realista de verdade precisaria de
um arquivo de modelo 3D externo (um personagem modelado, com
texturas, pesando vários MB), que não temos — e que, carregado no
Streamlit Cloud, provavelmente travaria o app de novo, do mesmo
jeito que o 3D anterior travava.

A saída que o próprio Danilo sugeriu foi o rosto estilo emoji
cyberpunk que mexe a boca quando o Zeus responde. Foi isso que foi
feito: um rosto humano desenhado em Canvas 2D, close-up, leve, sem
Three.js, sem modelo externo — e que fala de verdade.

## O que mudou

1. **Nova view padrão: "Zeus Rosto Cyberpunk (fala)"** — abre direto
   com ela no topo. As outras views continuam: Zeus Animado,
   Zeus Imagem, Esfera 3D, Olho, Robô e Zeus 3D, com os botõezinhos
   de troca rápida ao lado do seletor (agora 7 botões).
2. **O rosto** (função nova `drawZeusFace`, em Canvas 2D):
   - Rosto humano de frente, close-up: pele com sombra e luz,
     orelhas, nariz, cabelo branco e coroa de louro dourada,
     pescoço e ombros com toga branca e cinto dourado embaixo.
   - **Barba branca LONGA**, até embaixo do quadro, em 7 mechas
     separadas que balançam devagar.
   - **Boca que FALA de verdade**: quando o Zeus está falando,
     a boca abre e fecha rápido, seguindo o ritmo da fala; ouvindo,
     fica entreaberta; pensando, fica fechada e os olhos vão para
     cima; parado, fica fechada com um leve sorriso. A mandíbula
     e a barba de baixo descem junto quando a boca abre.
   - **Olhos**: íris ciano brilhante, pupilas que seguem o mouse,
     piscam a cada 3–4 segundos, brilho maior pensando/falando.
   - **Fundo**: céu escuro de tempestade, nuvens escuras à deriva
     e **raios DESCENDO do topo**, que piscam e mudam de lugar
     a cada 2–4 segundos.
   - **Falcão/águia no ombro direito**: silhueta pequena, asas
     batendo devagar, cabeça virando de vez em quando.
   - Cores cyberpunk do resto do app: ciano `#00e5ff` e dourado
     `#ffd700` sobre azul escuro.
3. **Leve, sem travar**: sem Three.js nessa view, loop limitado a
   ~30fps, pausa quando a aba fica escondida. O painel de baixo
   continua sem duplicar o avatar (só mostra o nome e a voz).

## Como testar

1. **Sem Streamlit:** abrir `zeus_rosto_teste.html` no navegador —
   o rosto aparece sozinho. Mova o mouse: os olhos seguem.
   Botões Parado / Pensando / Falando / Ouvindo: a boca reage
   (no Falando ela abre e fecha rápido). Troque de aba e volte:
   pausa e retoma.
2. **No Streamlit (branch de teste):** Streamlit Cloud → Settings →
   branch `muse/zeus-rosto-falante` (mesmos secrets). O app abre
   direto com o rosto no topo. Faça uma pergunta e veja a boca
   mexer enquanto ele responde. Para voltar ao original, trocar
   a branch de volta para `main`.
