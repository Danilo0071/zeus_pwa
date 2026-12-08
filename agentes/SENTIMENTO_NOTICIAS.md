# Agente Sentimento / Notícias + Boatos — desenho (base main 731fd124, PR #86)

Módulo: `agentes/zeus_sentimento.py` (puro: stdlib + `requests`, que já
existe no projeto). O bot importa de forma tolerante e injeta HTTP / LLM /
B2 — o mesmo contrato da #83 (`b2_get` / `b2_existe` / `b2_put`, B2
ilegível nunca vira "ausente"). Nada aqui toca em rede ou B2 diretamente
quando os adaptadores são injetados. Autoteste mockado:
`python3 agentes/zeus_sentimento.py` (42 testes) + harness independente
`harness_mock.py` (31 checks, só no workspace — não vai para o repo).

## 1. Objetivo — duas pernas, um arquivo

O observador (#80) só lê números da Binance. Este agente lê o que os
números não dizem — e alimenta o analista com isso, no mesmo padrão da
#83 (re-scoring/limiar, sem veto sozinho):

- **(a) Notícias confirmadas** de fontes públicas confiáveis, só leitura,
  sem login, sem pagar. Cada item guarda fonte + URL + horário. Nada de
  notícia ou sentimento sem fonte.
- **(b) Boatos com antecipação.** O agente capta o boato, marca SEMPRE
  como `BOATO` (nunca como fato), averigua sozinho a probabilidade de
  virar fato e antecipa o passo: se confirmar, qual moeda sobe e quanto
  o sinal pesa. O caso que motivou: comprar no boato (ex.: Messi num
  time com fan token) e ganhar no fato.

Os dois vivem em `memoria/estudos_mercado.json` no B2 — o mesmo arquivo
do monitor/limiar/alertas. Novas chaves: `noticias[]`, `boatos[]`,
`calibracao_boatos`, `leque`, `desempenho_moedas`, `alertas_enviados`.
As chaves existentes (`cruzamentos`, limiar, `decisoes_grupo`) são
preservadas na escrita (o módulo lê o dict inteiro e reescreve).

## 2. Fontes — o que foi confirmado na prática (08/12/2026)

| Fonte | URL | Status verificado | Uso |
|---|---|---|---|
| CoinTelegraph | `https://cointelegraph.com/rss` | ✅ OK — feed ao vivo lido em 08/12 16:02 UTC | notícias + boatos |
| Binance Blog | `https://www.binance.com/en/blog/rss` | ✅ OK — feed ao vivo lido em 08/12 16:02 UTC | notícias + boatos |
| CoinDesk | `https://www.coindesk.com/arc/outboundfeeds/rss/` | ❌ 403 no teste — **não confirmado** | opcional, fail-open: tenta, registra a falha, segue sem ela |
| Reddit r/CryptoCurrency, r/Bitcoin | `https://www.reddit.com/r/<sub>/.rss` | ❌ não verificável neste ambiente (domínio bloqueado no teste) | opcional, fail-open, só para boatos/comunidade |

Se uma fonte falhar, a falha é registrada em `resumo["falhas"]` e a
varredura segue — fail-open, nunca trava o trader. Nenhuma fonte
inventada: só entram no código as URLs acima; fonte nova entra por
mudança de código com verificação, nunca por "achismo".

## 3. Classificação, tipo de evento e a probabilidade do boato

**Notícia:** sentimento positivo/negativo/neutro por moeda afetada.
Classificação em duas camadas: regras simples e explicáveis
(palavras-chave pt/en) + refinamento pelo LLM em lote (§5). Sem LLM,
as regras decidem (fail-open).

**Moeda afetada — detecção genérica.** `moedas_no_texto` detecta
QUALQUER moeda citada, não só as do leque: mapa dos majors
(BTC/ETH/SOL/BNB) + nomes de projeto conhecidos (`fetch.ai`→FET,
`chainlink`→LINK, `bittensor`→TAO…) + `$TICKER` + `XXXUSDT` + ticker
em CAIXA ALTA no texto original (com stoplist de siglas comuns:
FED, ETF, USA, IA… — "FED anuncia juros" não marca FEDUSDT). Nomes
ambíguos com palavra comum (`optimism`, `ripple`) estão FORA do mapa
de propósito. O LLM pode corrigir a moeda (`moeda` no JSON do lote).
Quem decide o PESO é o leque (§4), não a detecção.

### Taxonomia de eventos (esta PR)

Cada notícia/boato ganha `tipo_evento` + `moeda` + motivo.
`classificar_evento` (regras; o LLM refina) com prioridade:
queima → lançamento de IA → listagem → parceria → upgrade →
fan token → outro. Tipo é ortogonal à direção: "upgrade adiado" é
tipo `upgrade` com sentimento negativo.

| Tipo | Lógica de impacto documentada (`TIPOS_EVENTO`) |
|---|---|
| `queima_token` | Queima reduz a oferta circulante: com a demanda mantida, a pressão é de alta. Efeito maior quando a queima é grande frente à oferta e confirmada (anúncio oficial/on-chain). No boato o token está barato; na confirmação, o mercado precifica. |
| `lancamento_ia` | Lançamento de IA/produto ligado ao projeto traz atenção e demanda para o token (ex.: cripto ligada à IA da Meta ou a um lançamento de IA). Vale o padrão boato → fato: no boato o token está barato, no anúncio ele sobe; após o anúncio, o efeito esvazia. |
| `parceria` | Parceria amplia uso/distribuição do projeto e a base de demanda do token. Parceria com nome grande pesa mais; parceria vaga ou sem detalhe pesa menos. |
| `listagem` | Listagem (sobretudo em corretora grande) abre acesso e liquidez: mais gente pode comprar, pressão de alta no curto prazo. Boato de listagem é o clássico comprar-o-boato: o anúncio costuma ser o topo local. |
| `upgrade` | Upgrade/hard fork melhora técnica, escala ou segurança e atrai atenção; o efeito é de alta quando destrava uso. Risco: bug no fork ou adiamento vira o sinal (mesmo tipo, sentimento negativo). |
| `fan_token` | Evento de fan token (contratação/transferência, jogo decisivo, anúncio do clube): o token reage ao fato esportivo, não ao fundamento da rede. Um em um milhão vira o caso Messi — por isso o agente registra e avisa, mas o trader só opera se a moeda estiver no leque. |
| `outro` | Sem tipo específico na taxonomia. |

**Boato — como o agente averigua sozinho** (função
`estimar_probabilidade_boato`, base 30, resultado travado em 5–95,
nunca 0 nem 100; cada evidência fica registrada no `motivo`):

| Evidência | Efeito |
|---|---|
| Corroborado em 2+ fontes independentes (mesma chave de boato) | +20 |
| Fonte confiável (CoinTelegraph/Binance Blog) | +15 |
| Fonte não confiável / comunidade | −15 |
| Cita fonte primária, documento ou insider | +10 |
| Alegação plausível (transferência, parceria, listagem, anúncio) | +10 |
| Alegação implausível / promessa de ganho certo ("100x garantido") | −20 |
| Linguagem muito vaga com fonte única | −10 |
| Calibração histórica (só com n ≥ 10 na faixa) | ±10 no máx. |

### Regra dos 60% (Danilo, 08/12)

> Se a probabilidade estimada for **60% ou mais de se tornar fato, o
> boato arrisca como fato** — pesa no analista com o MESMO peso de uma
> notícia confirmada. Abaixo disso, peso reduzido proporcional à
> probabilidade (fator = p/100).

Função `fator_peso(prob, eh_boato)`: notícia confirmada → 1,0; boato
com p ≥ 60 → 1,0; boato com p < 60 → p/100 (ex.: p=30 → 0,30; p=59 →
0,59). O salto de 0,59 para 1,00 entre p=59 e p=60 é deliberado — é a
regra do Danilo: quem compra no boato ganha no fato; quem espera o
fato já perdeu a onda. A probabilidade e o motivo (quais evidências
pesaram) ficam registrados em cada boato.

### Quando o boato se confirma ou se desmente

`registrar_resultado_boato(id, "confirmado"|"desmentido"|"expirado")`
fecha o boato e atualiza `calibracao_boatos`: `{n, acertos, por_faixa:
{ate60: {n, acertos}, acima60: {n, acertos}}}`. Acerto = previu fato
(p≥60) e confirmou, ou previu não-fato (p<60) e desmentiu/expirou.
Com n ≥ 10 numa faixa, o histórico ajusta a base da próxima estimativa
em até ±10 (`_ajuste_calibracao`) — o agente aprende a calibrar. Sem
amostra mínima, ajuste zero: nunca inventa confiança.

## 4. Leque — BTC âncora + 1 vaga rotativa (esta PR)

O universo fixo BTC/ETH/SOL/BNB **caiu** (decisão do Danilo, 08/12).
O grupo escolhe as moedas entre as listadas na Binance (futures, onde
o trader opera). Regras do leque, em `estudos_mercado.json` (`leque`):

- **BTC é a âncora fixa** — sempre no leque, sempre elegível, nunca
  sai por decisão do grupo (`ANCORA_LEQUE = "BTCUSDT"`).
- **A segunda vaga é do grupo** — ele escolhe entre as moedas da
  Binance (fan token, IA, queima, etc.) qual ocupa a segunda vaga e
  pode trocar quando a análise mudar. Cada escolha/troca registra
  `par`, `motivo`, `decidido_ts`, `decidido_por: "grupo"`; a troca
  anterior vai para `historico` (teto 50).
- **Máximo 2 moedas por vez em trade** — uma delas sempre o BTC.
  Operar só o BTC por um tempo vale; nunca 3 moedas ao mesmo tempo.
  (Máx. 2 posições simultâneas já era o envelope; a regra nova é
  no máximo 2 moedas DIFERENTES, com o BTC fixo.)

Funções: `leque_pares(dados)`, `leque_contem(par, dados)`,
`leque_resumo(dados)`, `definir_segunda_vaga(dados, par, motivo)` /
`definir_segunda_vaga_b2(...)` (rejeita BTC na segunda vaga, par
inválido e motivo vazio).

**Compatibilidade:** sem chave `leque` válida no B2, o módulo mantém
o leque legado (BTC/ETH/SOL/BNB) — nada muda ao vivo antes da
ligação no loop (PR 2).

### Como pesa no analista

`efeito_sentimento(par, dados)` soma, por par, os sinais recentes —
**notícias dos últimos 6h, boatos das últimas 24h** (boato leva tempo
para confirmar) — direção (+1/−1) × fator × multiplicador de
aprendizado (§9), e devolve um delta inteiro de **no máximo ±1 no
score** do analista, mais a linha `linha_sentimento_prompt(par,
dados)` que entra no prompt do LLM do analista (espelho de
`linha_cruzamento_prompt` da #83), com fonte, tipo de evento e,
para boato, a probabilidade — nunca apresentado como fato.

| Sinal | Peso no analista |
|---|---|
| Notícia confirmada positiva/negativa (moeda NO leque) | ±1,0 (fator cheio) |
| Boato p ≥ 60% (moeda NO leque) | ±1,0 (como fato — regra dos 60%) |
| Boato p < 60% (moeda NO leque) | ±p/100 (ex.: p=45 → ±0,45) |
| Qualquer sinal de moeda FORA do leque | **0 + alerta ao Danilo (§8)** |
| Soma por par (travada em ±2) | delta +1 se soma ≥ +1; −1 se soma ≤ −1; senão 0 |

Exemplo (Messi): boato "Messi pode ir para o time X" com p=75%,
positivo para o fan token do time — se o fan token NÃO está no
leque, o boato é registrado (aprendizado + relatório), com peso
zero no analista, e o Danilo recebe o alerta (§8). Se o grupo
tiver colocado o fan token na segunda vaga, o mesmo boato pesa
como fato no analista. Um boato p=75% sobre BTC positivo dá delta
+1 no score do BTC naquele ciclo — e a entrada continua exigindo
score ≥ limiar + cadeia completa + veto do gerente de risco.

## 5. Varredura 24h com os LLMs do Zeus (em lotes)

O bot já roda 24h no bot-hosting: `varredura_sentimento(...)` roda a
cada **20 min** (coleta periódica) e a análise usa a **cadeia de LLMs
que o Zeus já tem — NVIDIA primeiro, depois groq/gemini/github/
cloudflare, a mesma ordem do app. Nenhum LLM novo pago.**

- Só itens **novos e relevantes** vão para o LLM (tem moeda citada —
  qualquer uma, não só do leque — ou é candidato a boato); o resto
  classifica por regras sem gastar chamada. Dedup por URL/título
  antes de tudo.
- **No máximo 10 itens por lote e 1 chamada LLM por varredura.**
  `montar_prompt_lote` pede JSON por item (sentimento, moedas,
  tipo_evento, moeda, boato?, probabilidade, motivo). JSON inválido,
  erro ou 429 → falha registrada e fallback para as regras (fail-open).
- Se o LLM estimar probabilidade de boato, faz-se a média simples com
  a estimativa por regras, registrada no motivo. Tipo de evento
  inválido do LLM → as regras decidem.
- A varredura devolve em `resumo["alertas_fora_do_leque"]` os alertas
  gerados (§8) e em `resumo["leque"]` o leque atual.

### Consumo estimado de chamadas LLM por dia

| Cenário | Chamadas/dia |
|---|---|
| Típico (CoinTelegraph ~30 + Binance Blog ~5 itens/dia; filtrados, ~10–15 relevantes → 2–4 lotes) | **2–4** |
| Teto (1 chamada por varredura de 20 min, sempre com item novo) | **72** |

NVIDIA gratuita: ~40 req/min, 10.000 req/dia. O típico usa 0,04% da
cota diária; o teto, 0,72%. O trader e o app continuam com folga total.
Sem itens novos, a varredura faz **zero** chamadas (dedup + cache).

## 6. Guardrails — o que este agente NÃO faz

- Sem veto absoluto do sentimento; sem chamadas de ordem; nunca cria
  entrada sozinho.
- Sem mudança de margem, alavancagem, tamanho, stop, loss cap ou
  qualquer limite de risco. Limiar e contagem são decisões do grupo
  desde a #86 (os tetos fixos de trades/dia caíram em 08/12). O
  gerente de risco continua com veto. **O que muda é só o peso do
  sinal, nunca o tamanho da aposta.**
- Envelope fixo que o grupo NÃO pode furar: demo, kill-switch,
  teto de perda por trade (3,747 USDT), margem ≤ 20%, máx. 2
  posições, 2x. Dentro dele, o grupo decide moedas e entradas.
- Sem segredo novo; sem dependência pesada (só stdlib + `requests`).
- Rate limit das fontes: 1 fetch por fonte a cada 20 min, timeout
  10 s, User-Agent identificado, sem retry em rajada (a próxima
  varredura tenta de novo).
- Dedup por URL/título; retenção ~30 dias; teto de 200 notícias +
  200 boatos + 200 ids de alertas enviados + 50 trocas no histórico
  do leque no B2.
- Boato sem fonte não existe: todo registro guarda fonte + URL +
  horário; boato sem corroboração nunca passa de p baixo sozinho.

## 7. Esquema em `estudos_mercado.json` (novas chaves)

```json
{
  "cruzamentos": ["... preservado, #83 ..."],
  "decisoes_grupo": ["... preservado, #86 ..."],
  "leque": {"ancora": "BTCUSDT",
            "segunda_vaga": {"par": "FETUSDT", "motivo": "lancamento de IA",
                             "decidido_ts": 0, "decidido_por": "grupo"},
            "historico": [{"par": "SOLUSDT", "motivo": "...",
                           "decidido_ts": 0, "saiu_ts": 0,
                           "motivo_saida": "trocada por FETUSDT: ..."}]},
  "desempenho_moedas": {"SOLUSDT": {"n": 8, "vitorias": 7, "derrotas": 1,
                                    "pnl_total": 12.5, "ultimo_resultado": "perda",
                                    "ultimo_pnl": -1.5, "atualizado_ts": 0}},
  "alertas_enviados": ["NOT-<ts>-<n>", "BOATO-<ts>-<n>"],
  "noticias": [{"id": "NOT-<ts>-<n>", "tipo": "noticia",
    "par": "FETUSDT", "moeda": "FET", "tipo_evento": "queima_token",
    "sentimento": "positivo",
    "titulo": "...", "url": "https://...", "fonte": "CoinTelegraph",
    "publicado_ts": 0, "registrado_ts": 0, "motivo": "...",
    "probabilidade": 0, "fator_peso": 1.0}],
  "boatos": [{"id": "BOATO-<ts>-<n>", "tipo": "boato",
    "par": "ARGUSDT", "moeda": "ARG", "tipo_evento": "fan_token",
    "sentimento": "positivo",
    "titulo": "...", "url": "https://...", "fonte": "CoinTelegraph",
    "publicado_ts": 0, "registrado_ts": 0,
    "motivo": "llm: ...; corroborado em 2 fontes (+20); ...",
    "probabilidade": 75, "fator_peso": 1.0, "fontes_n": 2,
    "resultado": "confirmado|desmentido|expirado|null",
    "resultado_ts": 0}],
  "calibracao_boatos": {"n": 0, "acertos": 0,
    "por_faixa": {"ate60": {"n": 0, "acertos": 0},
                  "acima60": {"n": 0, "acertos": 0}}}
}
```

Sem chave `leque`, o módulo usa o leque legado (BTC/ETH/SOL/BNB).

## 8. Alerta fora do leque — o Danilo decide (esta PR gera, PR 2 envia)

Evento forte **fora do leque** = boato com p ≥ 60% OU notícia
confirmada de alto impacto (tipo da taxonomia, sem ser `outro`), com
sentimento positivo ou negativo (neutro nunca alerta) e moeda
identificada. `alertas_fora_do_leque(itens, dados)` devolve, por
alerta, `item_id`, `texto` pronto para Telegram, `moeda`, `par`,
`tipo_evento`, `probabilidade`, `fonte`, `url`, `titulo`.

O texto deixa claro que o trader NÃO opera a moeda e cabe ao Danilo
decidir se quer agir — o bot nunca compra a moeda alertada sozinho.
Exemplo:

> 🚨 Sentimento fora do leque: Fan token — ARG: Messi pode ir para o
> clube (boato com p=75% (≥60%: tratado como fato), CoinTelegraph,
> 2026-12-08T…). O trader nao opera esta moeda (leque: BTC + 1 vaga);
> voce decide se quer agir. https://…

Dedup em duas camadas: por id em `alertas_enviados` (teto 200) e por
conteúdo (moeda + tipo + título) — o mesmo boato em 2 fontes gera 2
registros (comportamento da #85), mas UM alerta. Os ids entram no B2
junto com a varredura; se o envio no Telegram falhar, o evento segue
registrado em `estudos_mercado.json` e aparece no resumo 24h — nada
se perde, só o push pode falhar uma vez.

**Envio (gancho do bot, PR 2):** em `_sentimento_varrer()`, depois
do log da varredura:

```python
for alerta in (resumo.get("alertas_fora_do_leque") or []):
    _seguro(_tg_enviar_com_voz, alerta.get("texto") or "")
```

`_tg_enviar_com_voz` é o caminho único de envio (texto + voz, como
os outros avisos do bot). O envio ficou para a PR 2 porque o arquivo
do bot (`bot_telegram_loop.py`, ~530 KB / 11 mil linhas) não cabe num
push seguro via conector — a PR 2 aplica o gancho por checkout.

## 9. Aprendizado por moeda — erros e acertos calibram o peso

Cada trade fechado é registrado em `desempenho_moedas[par]` —
`{n, vitorias, derrotas, pnl_total, ultimo_resultado, ultimo_pnl,
atualizado_ts}` — junto com `decisoes_grupo` no mesmo
`estudos_mercado.json`. Funções: `registrar_resultado_moeda(dados,
par, pnl, resultado)` / `registrar_resultado_moeda_b2(...)`, com
resultado `ganho` | `perda` | `zero` e pnl em USDT.

`peso_aprendizado_moeda(par, dados)` devolve um multiplicador
**0,5–1,5** a partir da taxa de acerto: `0,5 + taxa` (50% → 1,0;
100% → 1,5; 0% → 0,5), aplicado ao fator do sentimento em
`efeito_sentimento` (e registrado no motivo). Com menos de 5 trades
fechados, o multiplicador é 1,0 — sem amostra, sem confiança
inventada. Moedas que dão certo ganham mais peso; as que dão errado
perdem. A ligação no fechamento do trade fica para a PR 2 (o módulo
já expõe a API testada).

## 10. Ligação no bot (PR 2 — fora desta PR)

1. **Gancho do alerta** em `_sentimento_varrer()` (§8, ~3 linhas).
2. **Símbolos operáveis a partir do leque:** `_simbolos_operaveis()`
   passa a devolver `[BTCUSDT, segunda_vaga]` (lido de
   `estudos_mercado.json`), em vez da watchlist fixa de 4 moedas —
   sem mudar o envelope (máx. 2 posições, margem ≤ 20%, 2x).
3. **Rotação da segunda vaga pelo grupo:** o analista (LLM) propõe
   a troca com motivo; o bot grava com `definir_segunda_vaga_b2`.
4. **Fechamento de trade → aprendizado:** no fechamento de cada
   posição, `registrar_resultado_moeda_b2(par, pnl, ganho|perda|zero)`.

Nada disso muda nesta PR: o bot ao vivo continua operando o leque
legado até a PR 2, com merge e restart aprovados separadamente.

## 11. Testes

`python3 agentes/zeus_sentimento.py` — 42 testes mockados, todos PASS
(B2 em memória, HTTP falso, LLM falso): tudo da #85 (parse RSS,
regras, probabilidade, regra 59→60, efeito, B2, LLM em lote,
varredura, dedup, retenção, calibração, resumo 24h) + os novos:
taxonomia (1 teste por tipo + `outro`), detecção genérica de moedas
(`$FET`, `RENDERUSDT`, `$ARG`, nome de projeto, stoplist FED/ETF/IA),
leque (padrão legado, âncora, segunda vaga, rejeições, histórico),
efeito zero fora do leque, aprendizado (peso 1,0 sem amostra, 1,375
com 7/8 vitórias, 0,625 com 1/8; registro ganho/perda no B2),
alertas (boato ≥60 + notícia de queima fora do leque, nada dentro do
leque, dedup por id e por conteúdo, regras de evento forte), LLM com
`tipo_evento`/`moeda` (válido aplica, inválido cai nas regras),
resumo 24h com leque + tipos, varredura fim a fim com 3 eventos
(queima FET, fan token ARG p<60 sem alerta, upgrade BTC sem alerta).

Harness independente (`harness_mock.py`, 31 checks, só no workspace):
varredura com os 6 tipos de evento + boato ARG corroborado em 2
fontes (p=80, fator 1,0), alertas ARG/LINK/ARB/TAO e nenhum para
FET/BTC no leque, rotação FET→SOL com histórico, aprendizado SOL
7/8 vitórias → x1,38 e pnl +12,5 USDT, fail-open com fontes+LLM fora.
