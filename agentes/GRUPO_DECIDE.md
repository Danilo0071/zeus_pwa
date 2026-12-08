# GRUPO DECIDE — fim das regras fixas de trade

> PR #86 (1ª de 2) — base `23cc4a6b` (merge da #85). Não mergeada, bot não reiniciado.
> A 2ª PR (saídas, stops, escadas, tamanho) está desenhada no §7 — ainda não implementada.

## 1. Por quê

Em 08/12 o relatório do trader mostrou **"Zeus sem entradas há 272 min"** e
**"Por que não entrou (última hora): limite de trades (hora/dia) 100%"** — o BTC
estava com score **+4** e não entrou porque o contador estava no teto
(máx. 8 trades/dia e 2/hora). Um contador decidia mais que o analista.

O Danilo ampliou o escopo (13:24 -03): **"Não, tudo passa a mão agora pro
grupo. Não existe regra fixa mais não. Tudo é o grupo que vai decidir, os
agentes, em conjunto."** Não há mais regras fixas de trade: entradas, saídas,
limiares, stops, escadas, tamanho de posição e contagem passam a ser decididos
EM CONJUNTO pelos agentes, com o LLM arbitrando em conjunto.

## 2. O grupo — quem é quem

| Agente | Papel na decisão | Voto |
|---|---|---|
| **Observador** (monitor ao vivo, cruzamentos #83, watchlist) | Traz os fatos do ciclo: cruzamento confirmado, regime 1h, score | `informa` — não vota sozinho |
| **Analista** (gráfico + limiar dinâmico #81 + LLM) | Arbitra o grupo: score vs limiar, pesa sentimento e observador | `a favor` — é ele quem aprova |
| **Sentimento/boatos** (#85) | Notícias e boatos (regra dos 60%) como delta −1/0/+1 | consultivo (`a favor`/`contra`/`neutro`/`abstencao`) — sem veto |
| **Gerente de risco** | Envelope de segurança, dimensionamento, margem total | **VETO** — o único que veta |
| **Executor** | Spread, alavancagem, filtros — as travas dele já rodaram no ciclo | `a favor` (apto) |

**Nenhum agente trabalha sozinho.** Se um agente cai (módulo ausente, B2
ilegível, LLM fora), ele registra **abstenção com o motivo** — nunca inventa
sinal e nunca some calado. A informação não pode morrer num agente só: cada
decisão registra **quem contribuiu com o quê** (§5).

## 3. Fluxo de informação entre os agentes

```
observador  ──► analista          (cruzamento, regime, score do ciclo)
sentimento  ──► analista          (linha 📰 no prompt do LLM + delta no registro)
analista    ◄──► gerente de risco (analista propõe; gerente veta ou aprova)
analista    ──► executor          (só executa o que o grupo aprovou)
     │                 │
     └────► memória comum ◄────┘
         estudos_mercado.json (B2)
```

- **Observador → analista**: o cruzamento confirmado já chegava ao LLM pela
  linha do #83 (`linha_cruzamento`); o registro do grupo guarda o evento
  (`id`, `origem`) como contribuição do observador.
- **Sentimento → analista**: esta PR liga o sentimento ao prompt do LLM
  (`linha_sentimento`, 1 leitura do B2 por ciclo) e ao registro do grupo
  (delta, motivo, até 3 sinais recentes com fonte e probabilidade do boato).
- **Analista ↔ gerente de risco**: o analista propõe a entrada (score vs
  limiar dinâmico + confirmação do LLM ou sinal local forte); o gerente de
  risco checa o envelope (kill-switch, dimensionamento, margem, teto de perda)
  e **veta** com o motivo — ou aprova registrando os limites que valem.
- **Analista → executor**: a ordem só é enviada depois do consenso do grupo
  (`_decisao_conjunta_entrada`, imediatamente antes de `enviar_ordem`). As
  travas do executor (spread, alavancagem, filtros) continuam antes, no mesmo
  ciclo; se alguma trava, o grupo nem se reúne (a decisão já é WAIT).

## 4. Memória comum — `memoria/estudos_mercado.json` (B2)

O mesmo arquivo que já era compartilhado vira a **memória comum do grupo**:

| Chave | Quem escreve | Conteúdo |
|---|---|---|
| `cruzamentos` | #83 (alertas→analista) | cruzamentos de preço confirmados |
| `limiares`, `limiar_config` | #81 (LD4) | limiar dinâmico por símbolo/direção |
| `noticias`, `boatos` | #85 (sentimento) | notícias e boatos com probabilidade |
| `decisoes_grupo` | **esta PR** | decisões do grupo com motivo (§5) |

Regras de escrita (mesmo padrão da #81): leitura falhada **nunca** sobrescreve
o arquivo (as chaves dos outros agentes não podem sumir por uma leitura
falhada); retenção de 180 dias; teto de 200 decisões. Falha de escrita vira
log e o ciclo segue — o registro também vai para `trades/log_*.json` via
`log_acao["decisao_grupo"]`.

## 5. A decisão — regra de consenso e registro (entrada, PR #86)

**Regra de consenso (entrada):** entra se **analista a favor** E **gerente de
risco não veta** E **executor apto**. Sentimento e observador são consultivos:
pesam na arbitragem do analista e ficam registrados, sem veto próprio.

**Fail-safe:** em falha interna da decisão conjunta, a entrada **não** é
aprovada (sem grupo, sem entrada). O veto do gerente de risco é explícito e
registrado com o motivo.

**Registro** (um item de `decisoes_grupo`):

```json
{
  "tipo": "entrada",
  "ts": "2026-12-08T13:40:00-03:00", "ts_epoch": 1765291200,
  "simbolo": "BTCUSDT", "lado": "BUY",
  "score": 4, "limiar": 2,
  "entradas_24h": 9, "entradas_1h": 3,
  "contribuicoes": {
    "analista":      {"agente": "analista", "voto": "a favor",
                      "motivo": "score +4 vs limiar dinâmico 2 (...); LLM confirmou",
                      "score": 4, "limiar": 2, "limiar_motivo": "..."},
    "sentimento":    {"agente": "sentimento", "voto": "a favor", "delta": 1,
                      "motivo": "sentimento +1 (soma ponderada +1.40, 2 sinal(is) recente(s))",
                      "detalhes": ["BOATO 72% positivo (fonte, título)", "..."],
                      "fonte": "estudos_mercado.json (noticias/boatos)"},
    "observador":    {"agente": "observador", "voto": "informa",
                      "motivo": "cruzamento confirmado <id> neste ciclo; regime 1h alta",
                      "cruzamento": {"id": "...", "origem": "..."},
                      "regime_1h": "alta", "score": 4},
    "gerente_risco": {"agente": "gerente_risco", "voto": "a favor",
                      "motivo": "aprovado: teto de perda por trade 3.747 USDT; kill-switch -2% armado; margem ok",
                      "teto_perda_usdt": 3.747, "kill_switch_pct": 2.0},
    "executor":      {"agente": "executor", "voto": "a favor",
                      "motivo": "apto: spread 0.012% (teto 0.030%), alavancagem 2x, filtros ok",
                      "spread_pct": 0.012}
  },
  "consenso": "aprovado",
  "motivo": "Grupo aprovou BUY BTCUSDT: analista (score vs limiar) + gerente de risco sem veto + executor apto. Sentimento: a favor (...)."
}
```

## 6. Envelope de segurança — o que NÃO vai para decisão do grupo (fixo)

| # | Freio | Valor | Por quê fica fixo |
|---|---|---|---|
| 1 | Modo demo | `BINANCE_USE_DEMO=true` (`demo-fapi.binance.com`) | Nunca opera com dinheiro real |
| 2 | Kill-switch diário | `LIMITE_PERDA_DIA_PCT = 2.0` (−2% em 24h) | Para o trader se algo der muito errado |
| 3 | Teto de perda por trade | `MAX_PERDA_NOTIONAL_PCT = 0.80` (= 3,747 USDT) | Limite duro do gerente de risco |

Sem eles, um erro em cadeia dos agentes poderia zerar a conta em minutos sem
ninguém para parar. O teto de perda por trade continua existindo como limite
duro do gerente de risco, salvo se o Danilo disser o contrário depois. O resto
do envelope que já existia continua valendo e **não muda nesta PR**: máx. 2
posições simultâneas, margem total ≤ 20%, alavancagem 2x, veto EMA200, limiar
dinâmico (#81), calibragem C-B (#84), L1/L2 (#82), alertas→analista (#83),
sentimento/boatos (#85).

## 7. PR #86 (esta) vs PR #87 (próxima)

**PR #86 — feita aqui:**
- Fim dos tetos de contagem (8/dia, 2/hora): deixam de bloquear; a contagem
  continua para o monitor/relatórios e as constantes ficam como referência de
  reversão. O relatório "por que não entrou" e o monitor horário passam a
  mostrar a contagem sem "/8" nem "/2".
- Decisão conjunta de **entrada** (§5) + sentimento ligado ao prompt do LLM.
- Memória comum passa a guardar `decisoes_grupo`.

**PR #87 — desenhada, a implementar depois desta (não enfiar tudo numa PR só):**
saídas, stops, escadas e tamanho decididos pelo grupo.

### 7.1 Saídas — o analista é consultado no gatilho (refinamento do Danilo, 13:25 -03)

A escada e os stop limits **ficam como estrutura**, mas a saída deixa de ser
automática e passa a ser uma **decisão analisada do grupo, com o analista como
responsável por ela**:

1. **Gatilho continua existindo** — degrau da escada (BE/step), stop,
   timeout (240 min sem degrau), `QUICK_TP`, `STOP_LOSS` — tudo em
   `vigiar_posicao_rapida` (tick de 3 s). O gatilho **não** executa a saída
   direto: ele **convoca o analista**.
2. **O analista é consultado** com o contexto atual — gráfico, sentimento/
   boatos, observador (o que o monitor ao vivo está vendo) — e decide:
   **sair como planejado** OU **segurar** (com novo alvo/stop decidido pelo
   grupo e registrado). Ele analisa o risco da saída: talvez ele saia muito
   cedo e perca — então ele precisa ter essa análise de saída. Ele tem que
   fazer a análise: compensa segurar mais ou manter a saída como está?
3. **Decisão e motivo ficam registrados** na memória comum (`decisoes_grupo`,
   `tipo: "saida"`, com as contribuições por agente), como as demais decisões
   do grupo — para auditoria e aprendizado.
4. **Limites duros continuam**: o teto de perda por trade (3,747 USDT) e o
   kill-switch (−2%) **nunca** são ultrapassados — o analista pode segurar,
   mas nunca além do teto de perda. Segurar não pode transformar uma perda
   limitada numa perda maior que o teto.
5. **Fail-safe**: se a análise do analista falhar (LLM indisponível, erro, sem
   resposta no tempo), **a saída executa como planejado** — sai, não segura.
   (Na entrada o fail-safe é o inverso: sem grupo, sem entrada. Na saída é o
   inverso porque a posição já está aberta e o risco é ficar nela sem ninguém
   olhando.)

### 7.2 Stops, escadas e tamanho (PR #87)

- **Stops**: o stop inicial/limite continua sendo calculado pelo gerente de
  risco dentro do teto de perda; o analista pode propor ajuste (registrado),
  nunca acima do teto.
- **Escadas**: os degraus (2,00/0,20, BE 1,20/+0,60) continuam como estrutura;
  o analista decide no gatilho se o degrau realiza, segura ou ajusta (§7.1).
- **Tamanho**: margem por trade e alavancagem passam a ser propostos pelo
  analista e validados pelo gerente de risco (dentro de margem total ≤ 20% e
  máx. 2 posições) — sem mudar os limites do envelope.

## 8. Risco honesto

Sem teto de contagem, se o analista errar repetidamente o trader pode operar
muitas vezes no dia — cada erro custa no máximo o teto de perda por trade
(3,747 USDT), mas erros em sequência somam. Os freios que restam: limiar
dinâmico (#81), veto do LLM/gerente de risco (P4), teto de perda por trade,
máx. 2 posições simultâneas, margem total ≤ 20% e o kill-switch diário de −2%.
O grupo decide em conjunto justamente para o erro de um agente só não virar
ordem — mas o grupo pode errar junto, e o relatório horário/diário é o lugar
onde isso aparece primeiro.

## 9. Como monitorar

- **Trades/dia e trades/hora** no relatório do monitor horário/diário (a
  contagem continua; só o bloqueio acabou). Se o número de trades/dia subir
  muito sem o lucro acompanhar, é o sinal de que o grupo está entrando demais.
- **Decisões do grupo** na memória comum (`decisoes_grupo` em
  `estudos_mercado.json`): quem propôs, quem vetou, como se chegou ao consenso.
- **"Por que não entrou"** continua no relatório horário — a categoria
  "limite de trades (hora/dia)" simplesmente deixa de aparecer.

## 10. Reversão

- **Recolocar o teto**: reativar as duas condições em `_bloqueio_entrada`
  com os valores antigos (8/dia, 2/hora) — as constantes continuam no código
  como referência. Uma PR de 4 linhas.
- **Desligar a decisão conjunta**: remover a chamada a
  `_decisao_conjunta_entrada` em `analisar_e_operar` (a entrada volta a ser
  como era: LLM/sinal local + travas). O registro em `decisoes_grupo` pode
  continuar (só registro, zero efeito) ou ser desligado junto.
- **Reversão total**: reverter esta PR (3 arquivos, só ela).
