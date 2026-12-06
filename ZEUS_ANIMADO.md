# Zeus Animado — personagem 3D articulado no topo (branch `muse/zeus-animado`)

> Branch de teste. **Não mexe na `main`, não tem merge nem pull request.**
> Para voltar ao app original, é só não trocar a branch no Streamlit.

## O que mudou (correção de rumo)

O Danilo disse que **não** quer a imagem estática só mexendo para
frente e para trás. Ele quer **só o personagem, animado de verdade,
com movimento flexível**. A imagem enviada continua sendo só a
**referência visual** — o asset final é um personagem procedural
em Three.js, parecido com ela, sem nenhum JPG.

- Nova view padrão no topo: **"Zeus Animado (personagem 3D)"**
  (`zeus_animado`). A imagem estática continua como opção
  secundária ("Zeus Mitológico (imagem)"), mas **não** é mais o padrão.
- O personagem fica **só no topo**, com os botõezinhos de troca
  rápida. O painel de baixo **não** duplica o avatar (só texto +
  configuração de voz, como antes).

## O personagem (procedural, low-poly, parecido com a referência)

- **Corpo musculoso**, pele bronzeada; **toga branca** drapeada
  (cilindro branco); **cinto dourado** (toro); **braçadeiras e
  caneleiras douradas**; **barba e cabelo brancos**; **coroa de
  louro dourada**; **olhos ciano brilhantes** (com luz própria).
- **Braço direito levantado segurando um raio dourado** que pisca;
  braço esquerdo livre.
- **Águia atrás**, com corpo, cabeça, bico dourado e asas que
  batem devagar.
- **Base de rocha** + **templo grego simplificado** ao fundo
  (4 colunas + frontão) e **nuvens escuras** ao redor.
- Reaproveita o `zeusGroup` antigo — e corrige um bug dele:
  os olhos e a luz dos olhos eram `const` dentro do bloco
  `if (HAS3)` e o `updateZeus` fora do bloco quebrava com
  `ReferenceError` a cada frame. Agora são variáveis externas.

## Movimento articulado (cada parte tem pivô próprio)

| Parte | Movimento |
|---|---|
| Cabeça | Olha para o mouse (`look.x/y`), inclina ao ouvir, pisca (escala dos olhos segue `open`) |
| Torso | Respiração (escala/inclinação), balanço da toga junto |
| Ombro direito + cotovelo | Levanta e abaixa o raio, devagar; mais forte falando/pensando |
| Ombro esquerdo + cotovelo | Balança livre |
| Pernas | Passo leve / agachamento suave com a respiração |
| Raio | Pisca com intensidade variável; brilha mais forte pensando, mais ainda falando |
| Águia | Asas batem devagar (rotação em Z, pivô no corpo) |
| Nuvens | Derivam devagar para o lado |
| Corpo inteiro | Gira levemente com o mouse |

Reação a estado (usa a variável `state` do componente):
- **pensando**: raio brilha mais forte, olhos com emissive maior.
- **falando**: braço do raio se move mais, raio pulsa rápido.
- **ouvindo**: cabeça inclina para o lado.

Nada de imagem estática indo para frente e para trás: o movimento
vem das articulações do personagem.

## Performance (não trava — regras da correção anterior, mantidas)

- Um só renderer WebGL, loop a **~30fps** (1 frame a cada 33ms).
- Pausa com `document.hidden` e `IntersectionObserver`.
- `pixelRatio` máx. 1 (componente principal), `antialias: false`,
  `powerPreference: "low-power"`, geometrias low-poly
  (esferas 10–20 segmentos, cilindros 8–12).
- `dispose()` no `beforeunload`, guarda contra dupla inicialização.
- Quando a view não é `zeus_animado` / `zeus` / `sphere`, o
  Three.js **não** renderiza (`frame()` retorna cedo).

## Validação

```bash
python3 -m py_compile app_zeus_animado.py  # OK
node --check <script do componente>        # OK (só análise de sintaxe)
node --check <script da standalone>        # OK
```

`app.py`: 10.714 → 10.906 linhas (+192). Nada do repo foi
executado, importado ou rodado. Memória / auto-aprendizado e os
outros avatares (esfera, olho, robô, Zeus 3D antigo, imagem)
não foram tocados.

## Como testar

1. **Sem Streamlit:** abrir `zeus_animado_teste.html` no navegador
   — o personagem aparece sozinho, mexendo. Mova o mouse: a cabeça
   segue. Botões no topo: Parado / Pensando / Falando / Ouvindo —
   o raio e os braços reagem. Troque de aba e volte: pausa e retoma.
2. **No Streamlit (branch de teste):** Streamlit Cloud → Settings →
   branch `muse/zeus-animado` (mesmos secrets). O app deve abrir
   direto com o Zeus Animado no topo, sem travar. Os botõezinhos
   (Zeus Animado, Imagem, Esfera, Olho, Robô, Zeus 3D) trocam a
   view na hora. Para voltar ao original, trocar a branch de volta
   para `main`.
