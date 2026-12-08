# Agente Sentimento / Notícias + Boatos — desenho (base main d278115)

Módulo: `agentes/zeus_sentimento.py` (puro: stdlib + `requests`, que já
existe no projeto). O bot importa de forma tolerante e injeta HTTP / LLM /
B2 — o mesmo contrato da #83 (`b2_get` / `b2_existe` / `b2_put`, B2
ilegível nunca vira "ausente"). Nada aqui toca em rede ou B2 diretamente
quando os adaptadores são injetados. Autoteste mockado:
`python3 agentes/zeus_sentimento.py` (29 testes).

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
`calibracao_boatos`. As chaves existentes (`cruzamentos`, limiar, P7)
são preservadas na escrita (o módulo lê o dict inteiro e reescreve).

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

## 3. Classificação e a probabilidade do boato

**Notícia:** sentimento positivo/negativo/neutro por moeda afetada
(BTC/ETH/SOL/BNB — os pares do trader). Classificação em duas camadas:
regras simples e explicáveis (palavras-chave pt/en) + refinamento pelo
LLM em lote (§5). Sem LLM, as regras decidem (fail-open).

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

> Se a probabilidade estimada for **maior que 60% de se tornar fato, o
> boato arrisca como fato** — pesa no analista com o MESMO peso de uma
> notícia confirmada. Abaixo disso, peso reduzido proporcional à
> probabilidade (fator = p/100).

Função `fator_peso(prob, eh_boato)`: notícia confirmada → 1,0; boato
com p > 60 → 1,0; boato com p ≤ 60 → p/100 (ex.: p=30 → 0,30; p=60 →
0,60). O salto de 0,60 para 1,00 entre p=60 e p=61 é deliberado — é a
regra do Danilo: quem compra no boato ganha no fato; quem espera o
fato já perdeu a onda. A probabilidade e o motivo (quais evidências
pesaram) ficam registrados em cada boato.

### Quando o boato se confirma ou se desmente

`registrar_resultado_boato(id, "confirmado"|"desmentido"|"expirado")`
fecha o boato e atualiza `calibracao_boatos`: `{n, acertos, por_faixa:
{ate60: {n, acertos}, acima60: {n, acertos}}}`. Acerto = previu fato
(p>60) e confirmou, ou previu não-fato (p≤60) e desmentiu/expirou.
Com n ≥ 10 numa faixa, o histórico ajusta a base da próxima estimativa
em até ±10 (`_ajuste_calibracao`) — o agente aprende a calibrar. Sem
amostra mínima, ajuste zero: nunca inventa confiança.

## 4. Como pesa no analista

`efeito_sentimento(par, dados)` soma, por par, os sinais recentes —
**notícias dos últimos 6h, boatos das últimas 24h** (boato leva tempo
para confirmar) — direção (+1/−1) × fator, e devolve um delta inteiro
de **no máximo ±1 no score** do analista, mais a linha
`linha_sentimento_prompt(par, dados)` que entra no prompt do LLM do
analista (espelho de `linha_cruzamento_prompt` da #83), com fonte e,
para boato, a probabilidade — nunca apresentado como fato.

| Sinal | Peso no analista |
|---|---|
| Notícia confirmada positiva/negativa | ±1,0 (fator cheio) |
| Boato p > 60% | ±1,0 (como fato — regra dos 60%) |
| Boato p ≤ 60% | ±p/100 (ex.: p=45 → ±0,45) |
| Soma por par (travada em ±2) | delta +1 se soma ≥ +1; −1 se soma ≤ −1; senão 0 |

Exemplo (Messi): boato "Messi pode ir para o time X" com p=75%,
positivo para o fan token do time — mas fan token NÃO é par do trader:
o boato é registrado (aprendizado + relatório), com `par=None` e peso
zero no analista. **O universo do trader continua sendo BTC/ETH/SOL/
BNB**; boatos de outros ativos não entram no analista. Expandir o
universo é decisão separada do Danilo, não desta PR. Um boato p=75%
sobre BTC positivo dá delta +1 no score do BTC naquele ciclo — e a
entrada continua exigindo score ≥ limiar + cadeia completa + veto do
gerente de risco.

## 5. Varredura 24h com os LLMs do Zeus (em lotes)

O bot já roda 24h no bot-hosting: `varredura_sentimento(...)` roda a
cada **20 min** (coleta periódica) e a análise usa a **cadeia de LLMs
que o Zeus já tem — NVIDIA primeiro, depois groq/gemini/github/
cloudflare, a mesma ordem do app. Nenhum LLM novo pago.**

- Só itens **novos e relevantes** vão para o LLM (tem moeda do trader
  ou é candidato a boato); o resto classifica por regras sem gastar
  chamada. Dedup por URL/título antes de tudo.
- **No máximo 10 itens por lote e 1 chamada LLM por varredura.**
  `montar_prompt_lote` pede JSON por item (sentimento, moedas, boato?,
  probabilidade, motivo). JSON inválido, erro ou 429 → falha registrada
  e fallback para as regras (fail-open).
- Se o LLM estimar probabilidade de boato, faz-se a média simples com
  a estimativa por regras, registrada no motivo.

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
- Sem mudança de margem, alavancagem, tamanho, stop, loss cap,
  trades/dia (8) ou qualquer limite de risco. O gerente de risco
  continua com veto. **O que muda é só o peso do sinal, nunca o
  tamanho da aposta.**
- Sem segredo novo; sem dependência pesada (só stdlib + `requests`).
- Rate limit das fontes: 1 fetch por fonte a cada 20 min, timeout
  10 s, User-Agent identificado, sem retry em rajada (a próxima
  varredura tenta de novo).
- Dedup por URL/título; retenção ~30 dias; teto de 200 notícias +
  200 boatos no B2.
- Boato sem fonte não existe: todo registro guarda fonte + URL +
  horário; boato sem corroboração nunca passa de p baixo sozinho.

## 7. Esquema em `estudos_mercado.json` (novas chaves)

```json
{
  "cruzamentos": ["... preservado, #83 ..."],
  "noticias": [{"id": "NOT-<ts>-<n>", "tipo": "noticia",
    "par": "BTCUSDT", "sentimento": "positivo",
    "titulo": "...", "url": "https://...", "fonte": "CoinTelegraph",
    "publicado_ts": 0, "registrado_ts": 0, "motivo": "...",
    "probabilidade": 0, "fator_peso": 1.0}],
  "boatos": [{"id": "BOATO-<ts>-<n>", "tipo": "boato",
    "par": "BTCUSDT", "sentimento": "positivo",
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

## 8. Ligação no bot (fora desta PR, decisão de restart separada)

```python
# bot_telegram_loop.py — importar de forma tolerante, como a #83:
try:
    from agentes.zeus_sentimento import (
        varredura_sentimento, efeito_sentimento,
        linha_sentimento_prompt, resumo_sentimento_24h)
    SENTIMENTO_OK = True
except Exception:
    SENTIMENTO_OK = False  # sem sentimento: o trader segue igual

# a cada 20 min (loop 24h), com os adaptadores que o bot ja tem:
resumo, erro = varredura_sentimento(
    http_get=None,                 # padrao: requests (este modulo)
    fn_llm=chamar_llm_zeus,       # cadeia existente NVIDIA->...->cloudflare
    b2_get=b2_get, b2_existe=b2_existe, b2_put=b2_put)

# no ciclo do analista, por par (antes do LLM decidir):
delta, motivo, _det = efeito_sentimento(par, estudos)
score_ajustado = score + delta    # delta em -1/0/+1; limiar [1,4] intacto
prompt += linha_sentimento_prompt(par, estudos)
# no relatorio 08:18: resumo_sentimento_24h(estudos)
```

## 9. Testes

`python3 agentes/zeus_sentimento.py` — 29 testes mockados, todos PASS
(B2 em memória, HTTP falso, LLM falso): parse RSS válido/quebrado/vazio;
regras positiva/negativa/neutra; moedas; detecção de boato; probabilidade
(corroborado >60, fonte única fraca ≤60, limites 5–95, regra 60→61);
efeito no analista (notícia ±1, boato >60 como fato, boato fraco não
decide sozinho, trava em ±1, janela expirada); B2 (preserva `cruzamentos`,
ilegível não vira ausente); LLM (lote 1 chamada, falha → regras, lote
vazio → 0 chamadas, teto de 10); varredura completa (dedup, 2ª varredura
sem nada novo); fonte fora do ar (fail-open); retenção 30d e teto 200;
calibração (fecha boato, acerto por faixa, ajuste só com n≥10); resumo 24h.
