# Zeus Rosto — sem botões de avatar, boca garantida e raios caindo (branch `muse/zeus-rosto-sem-botoes`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## O que o Danilo pediu (e gostou)

Ele gostou do Zeus Rosto Cyberpunk (fala), mas pediu: sem os
botõezinhos em cima. Só deixar o rosto, e quando ele interagir e o
Zeus for falar, a boca mexe falando, com uns raiozinhos caindo.

## O que foi tirado

- Os **7 botõezinhos rápidos** de troca de view na sidebar
  (🗣️ Rosto, ⚡ Zeus Animado, 🖼️ Imagem, Esfera, Olho, Robô,
  ⚡ Zeus 3D) — removidos.
- O **selectbox "🤖 Avatar do Zeus"** no topo/sidebar — removido.
- O **rosto não muda**: ele continua sendo o avatar do topo, agora
  **fixo**. Para trocar a view um dia, basta mudar uma única
  constante no código: `ZEUS_AVATAR_FIXO`, logo após o `AVATAR_MAP`
  (ex.: `"Zeus Animado (personagem 3D)"`). As outras views
  continuam no código, só não aparecem mais como botão/select.
- **Nenhum outro botão foi tocado**: chat, memória, voz, Spotify,
  "Testar voz", "Limpar conversa" etc. continuam iguais.
- O painel de baixo continua sem duplicar o avatar (só o nome dele
  em texto + configuração de voz).

## O que ficou garantido: a boca fala sempre

Antes, a boca só mexia enquanto o áudio de voz tocava: o estado
"speaking" só era ligado dentro do componente quando o áudio
começava. Se o áudio falhasse ou não existisse, a boca quase não
se mexia — mesmo o Zeus tendo respondido.

Agora, quando uma **resposta nova chega** (o `reply_id` muda), a
boca fica falando por um tempo proporcional ao tamanho da resposta
(**4 a 30 segundos**), **mesmo sem voz**: a função nova
`ensureSpeakingFor()` abre uma janela (`speakUntil`) e o
`afterSpeak()` só deixa voltar para "parado" quando ela acaba.
Testado em simulação: áudio terminando aos 0,3s, a boca continuou
mexendo até o fim da janela de 2s e só depois parou.

Quando parado, a boca fica fechada, com leve sorriso. Quando
ouvindo, entreaberta. Quando pensando, fechada, olhos para cima.

## O que ficou garantido: os raios caem de verdade

Antes, o raio aparecia inteiro no céu e só piscava parado. Agora
ele **nasce no topo e DESCE em ~0,5–0,75 segundo**, com a ponta
brilhante liderando a queda, some embaixo e só volta a cada
2–4 segundos. São dois raios caindo em momentos diferentes.

## Validação

- `python3 -m py_compile` OK, `ast.parse` OK.
- `node --check` OK no JavaScript do componente e da standalone.
- Simulação da janela de fala em Node: boca segura até o fim da
  janela e para depois — OK.
- O rosto, a barba longa, a águia no ombro e os outros avatares
  não foram alterados. Memória/auto-aprendizado intactos.

## Como testar

1. **Sem Streamlit:** abrir `zeus_rosto_teste.html` no navegador —
   só o rosto, sem botões de avatar. Botões de teste: **Parado**,
   **Falando** e **Simular resposta nova (boca fala 6s)**. Nesse
   último, o estado volta para parado em 1s, mas a boca continua
   mexendo até 6s — é a janela garantida funcionando. Os raios
   caem do topo o tempo todo.
2. **No Streamlit (branch de teste):** Streamlit Cloud → Settings →
   branch `muse/zeus-rosto-sem-botoes` (mesmos secrets). O app abre
   direto com o rosto no topo, sem nenhum botão de avatar. Faça uma
   pergunta e veja a boca mexer enquanto ele responde, com os raios
   caindo atrás. Para voltar ao original, trocar a branch de volta
   para `main`.
