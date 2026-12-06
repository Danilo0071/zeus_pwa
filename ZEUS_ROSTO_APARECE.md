# Zeus: o rosto aparece ao trocar + raios sempre visíveis (branch `muse/zeus-rosto-aparece`)

> Branch de teste que virou main (PR #6). **Não mexe em secrets.**

## O problema (Danilo, foto 14:55, depois da PR #5)

Os outros avatares estavam certos e o botão estava bom, mas quando
ele mudava o selectbox para "Zeus Rosto Cyberpunk" o Zeus não
aparecia — continuava o robô na tela. E os raios não apareciam.

## Causa raiz (reproduzida em Node, não chutada)

1. **O rosto em si não tem erro.** No teste em Node, robô → rosto
   funciona: o título vira "[ ZEUS — ROSTO CYBERPUNK ]", o rosto
   desenha, a boca fala (BOCA 84%), zero exceções.
2. **O iframe do celular estava rodando um JS antigo, sem o rosto.**
   No JS original (antes do rosto) o frame é
   `if (avatar === "eye") drawEye(t); else drawRobot(t);` — qualquer
   avatar diferente de olho vira robô. E a PR #5 **não mudou o
   AVATAR_HTML** (md5 `356b04a2fe`, idêntico ao da PR #4): o nome do
   componente `zeus_avatar_356b04a2fe` não mudou, então nada forçou
   o Streamlit/navegador a montar um iframe novo com o JS novo.
3. **Os raios quase não apareciam mesmo.** Medido: o raio só estava
   visível em ~33-39% dos frames — durava 0,5-0,75s e só renascia
   2,2-4,6s depois, e ainda piscava. No celular, quase não dava
   para ver.

## Correção (só dentro do AVATAR_HTML — o Python não mudou)

- **AVATAR_HTML v6**: comentário de versão no topo do HTML. O hash
  do componente muda (`356b04a2fe` → `e23131f199`), o nome vira
  `zeus_avatar_e23131f199` e o Streamlit monta um iframe novo
  garantido, com o JS novo.
- **Raios sempre visíveis**: cada raio renasce 300ms depois de
  terminar (antes: 2,2-4,6s), duração 0,8-1,2s (antes: 0,5-0,75s),
  2 raios com ciclos desencontrados, sem piscar, mais grossos e
  com mais brilho. Medido no teste: raio visível em 91,7% dos
  frames em 10s (antes: ~33-39%).
- **frame() com try/catch**: se o desenho falhar, o título mostra
  "[ ZEUS — ERRO ] ..." e tenta de novo no próximo frame — nunca
  trava no robô antigo.
- **Troca robô → rosto**: o handler força `onResize()` e zera o
  throttle de 33ms, para o rosto desenhar na hora.
- **Canvas sem tamanho**: `drawZeusFace` mede de novo e pula o
  frame se W/H < 10, em vez de desenhar em 0x0.

## O que NÃO mudou

Só 4 opções no selectbox (Zeus Rosto, Esfera, Olho, Robô), só o
selectbox (sem botõezinhos), rosto como padrão, boca garantida ao
falar, barba longa, falcão no ombro, memória/auto-aprendizado.

## Como testar

1. **Sem Streamlit:** abrir `zeus_rosto_teste.html` — botão
   "Simular troca Robô -> Zeus" vai para o robô e volta para o
   rosto sozinho; os raios caem o tempo todo.
2. **No Streamlit (main):** esperar o redeploy, abrir o Zeus,
   trocar o selectbox para "Zeus Rosto Cyberpunk" e ver o rosto
   com os raios caindo. Se aparecer "[ ZEUS — ERRO ] ..." no
   título, me avise com o texto do erro.
