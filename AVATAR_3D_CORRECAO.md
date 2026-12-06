# Avatar 3D do Zeus — correção do travamento (branch `muse/avatar-3d-funcional`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## O que travava (causas, com o trecho de cada uma)

1. **Dois avatares 3D rodando ao mesmo tempo.** O componente principal
   (`AVATAR_HTML`, linha ~2998) cria um `WebGLRenderer` Three.js com
   esfera 64x64, `MeshPhysicalMaterial` com clearcoat, 500 partículas
   e um loop `requestAnimationFrame(frame)` para sempre. E o painel
   (`zf_render_painel()`, linha ~4421) chamava
   `components.html(zf_html_zeus_3d(), height=280)` com OUTRO
   renderer e OUTRO loop `animate()`. Dois WebGL ao mesmo tempo.
2. **O 3D ligava sozinho em toda abertura.** `zf_render_painel()`
   usava `list(ZF_AVATARES.keys())[-1]` como padrão — e o último
   item é justamente o "Zeus Mitológico 3D". Ninguém precisava
   escolher: ele já nascia ligado.
3. **Nenhum loop tinha pausa, limite de FPS ou dispose.** Cada rerun
   do Streamlit recriava o componente, recarregava o three.js r128
   do CDN e criava um novo contexto WebGL sem descartar o anterior.
   O navegador / Streamlit Cloud esgotava os contextos e travava
   o app todo.
4. **O mesmo defeito existia no `zeus_olimpico.py`** (não importado
   pelo `app.py`): `renderer.setSize()` dentro do `animate()`, ou
   seja, a cada frame. Esse arquivo NÃO foi usado nem alterado —
   fica só o registro aqui.

## O que mudou (mínimo para resolver, visual mantido)

O visual continua o mesmo: túnica dourada, barba branca, olhos
ciano, raios dourados nas mãos, anel de energia. Nada de cor,
posição ou geometria principal mudou — só o peso e o controle
do loop.

**Em `zf_html_zeus_3d()` (o Zeus 3D do painel):**
- `pixelRatio` máx. 1.25 (era 2), `antialias: false`,
  `powerPreference: "low-power"`.
- Anel de energia: toro 64 → 32 segmentos. Cabeça 24 e torso 16
  já estavam nesses valores e foram mantidos.
- Loop limitado a ~30fps (só renderiza se passaram 33ms).
- Pausa quando a aba está escondida (`document.hidden`) ou o
  iframe está fora da tela (`IntersectionObserver`).
- Guarda `window.__zeus3d_started` contra dupla inicialização
  no mesmo documento.
- `dispose()` no `beforeunload`: cancela o `requestAnimationFrame`
  e libera o contexto WebGL (`renderer.dispose()`).
- Resize com `ResizeObserver` debounced em 200ms — nunca a
  cada frame.

**Em `zf_render_painel()` (o painel):**
- O padrão deixou de ser o 3D: agora abre no **Zeus Supremo**
  (SVG leve).
- O 3D só renderiza quando o usuário escolher "Zeus Mitológico 3D"
  **E** ligar o checkbox novo **"Ativar avatar 3D (pode pesar no
  celular)"** (padrão desligado). Desligado, mostra o Zeus Supremo.
- `components.html(..., scrolling=False)`.

**No componente principal (`AVATAR_HTML`):**
- `pixelRatio` máx. 1, `antialias: false`, `powerPreference: "low-power"`.
- Partículas 500 → 200, esfera 64 → 32 segmentos.
- Loop limitado a ~30fps, pausa com `document.hidden` / fora da
  tela e `dispose()` no `beforeunload`.
- Cores, raios, olhos, esfera, olho e robô: **não mudaram**.

**Regra anti-trava (documentada no código): os dois avatares 3D
NUNCA rodam juntos.** Quando o painel 3D está ativo, o componente
principal é forçado para o modo esfera leve (ver a chamada de
`render_avatar_voice` e o comentário `REGRA ANTI-TRAVA` no código).

## Resumo da alteração

- `app.py`: 10.572 → 10.652 linhas (+80, só nas áreas do avatar).
- `py_compile` e `ast.parse`: OK.
- Outros avatares (esfera, olho, robô, Clássico, Ação, Supremo)
  e o aprendizado por memória (`zeus_memoria_treino.py`,
  `auto_aprendizado.py`): **não foram tocados**.
- Arquivo novo nesta branch: `AVATAR_3D_CORRECAO.md` (este arquivo).

## Como testar

### 1. Sem Streamlit (só o 3D, no navegador)
Abra o arquivo `zeus_avatar_3d_teste.html` (na pasta `~/workspace/zeus/`
do trabalho) no navegador. O Zeus 3D deve girar, com os raios
piscando, sem travar a aba. Troque de aba e volte: ele pausa e
retoma sozinho.

### 2. No Streamlit (branch de teste)
1. Streamlit Cloud → Settings do app → trocar a branch de `main`
   para `muse/avatar-3d-funcional` (ou criar um app novo apontando
   para essa branch). Secrets continuam os mesmos.
2. Abra o app: ele deve abrir normal, no Zeus Supremo (leve),
   sem travar — o 3D NÃO liga sozinho.
3. No painel, escolha "Zeus Mitológico 3D" e ligue o checkbox
   "Ativar avatar 3D (pode pesar no celular)": o Zeus 3D aparece
   no painel e o avatar principal fica na esfera leve.
4. Desligue o checkbox: volta o Zeus Supremo, sem travar.
5. Na sidebar, escolha "Zeus Mitológico 3D (com raios)": o
   componente principal mostra o Zeus 3D (o do AVATAR_HTML),
   com o loop limitado — o app não deve travar.
6. Para voltar ao app original: trocar a branch de volta para `main`.
