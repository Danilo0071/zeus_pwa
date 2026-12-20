# Pensador de Mercado — diagnóstico e antecipação (19/12/2026)

## O que existe hoje (provado no repo Danilo0071/zeus_pwa)

1. `agentes/zeus_pensador.py` (415 linhas, PR #183, 13/12): Pensador de
   **ideias**, não de mercado. Ciclo 1x/6h, dorme com posição aberta ou
   desconhecida, contexto = trades fechados + lições + pendentes +
   meta do dia, prompt curto, no máximo 1 proposta ideia/correção/
   tarefa em `memoria/pensador.json`. Zero fonte de mercado, zero
   baleia/stablecoin/ETF/macro, zero tese de trade.
2. `agentes/zeus_vigia.py` (~1.963 linhas): preço/indicador do leque e
   varredura de candidatos (score, volume, RR, funding). Sem notícia,
   fluxo, lei, guerra ou calendário.
3. `agentes/zeus_sentimento.py` (~3.166 linhas): RSS CoinTelegraph/
   Binance/Google News + Tavily 2 consultas genéricas
   ("Bitcoin cryptocurrency news rumor", hack/breach) no máximo
   1 rodada/90 min. Boato ≥60% pesa ±1 no score. Sem supply/peg de
   stablecoin, ETF flow, DXY/juros/ouro/petróleo, sessões, unlock
   datado nem síntese única com gatilho/invalidação.

## Por que saiu relatório macro genérico/defasado em 11/12

Naquela data nem existia módulo "pensador" (criado só em 13/12, e
para ideias). O relatório colado (Shanghai abr/2023, EIP-4844
set/2024, SEC "maio/junho") tem assinatura de LLM de chat sem busca
fresca: vigia não escreve notícia e sentimento só tinha feed
generalista de majors. Causa raiz: **ninguém tinha a missão de cruzar
fluxo + macro + calendário e sair com tese datada**. Cada peça via um
pedaço; a síntese ficava para o LLM improvisar — e LLM sem fonte
fresca preenche com memória velha.

## O que foi construído agora

`agentes/zeus_pensador_mercado.py` — módulo novo, isolado, stdlib
puro, sem rede/B2/ordem, **não ligado ao bot** (freeze do trader até
20/12 intacto; nenhum parâmetro/risco/sizing/stop tocado).

Entrada: snapshot injetado por quem chama (vigia + sentimento +
coletores futuros). Saída: **uma tese ou WAIT**, com probabilidade
(teto 78%), gatilho numérico, invalidação, moeda/direção/zona e
tamanho apenas **sugerido** (trader continua dono do sizing).

Cruza, com peso limitado por termo (nenhum indicador manda sozinho):
supply/peg USDT, ETF BTC+ETH 3d, DXY, juro 10a, ouro, petróleo
(choque/Hormuz), % de liquidação short (squeeze gasto × vivo),
funding BTC, sinais por moeda com fonte/hora/frescor (velho >24h =
zero; sem fonte = confiança cortada), eventos datados (unlock, lei,
upgrade) com fase boato (14–2 dias antes) × fato (≤1 dia: realizar,
não perseguir), calendário fixo MiCA 08/01/2027 e GENIUS
18/01/2027, sessões Japão/Rússia/Europa/EUA em Brasília e fim de
semana sem ETF.

Gates duros reaproveitados, sem exceção nova: zona (não perseguir),
RR líquido ≥1,8, spread demo ≤0,150%, funding ausente = fail-closed,
funding extremo contra veta, volume <0,85 só com catalisador e
tamanho sugerido pela metade (lane aprovada 18/12).

Cadência: 20 min com vaga/posição/evento em 24h; 5 min em anomalia
(peg <0,995 ou >1,002, volume 5m ≥5x); 60 min calmo. Thread própria,
nunca trava ponte/trader.

Calibração: `placar_brier` para registrar tese × resultado/fantasma
e corrigir probabilidade com número, não opinião.

## Exemplo com os números de hoje (19/12 11:18 BRT)

Snapshot: supply USDT 7d −0,8%, peg 0,9994, ETF 3d +US$ 92 mi,
DXY +0,2%, liquidações 85% short, LDO na zona 0,218–0,221 com
catalisador ETH. Resultado do módulo: **macro −0,257, convicção
LDO +0,081, ação WAIT** — drenagem de stablecoin + squeeze gasto
pesam mais que o ETF positivo. É o comportamento certo: antecipação
não é forçar long porque a zona chegou; é dizer o que falta
(emissão nova, ETF maior, DXY virando) e o gatilho exato.

## Ligação no bot (depois do freeze, PR separado)

1. Coletores read-only no ciclo de 20 min: DefiLlama stablecoins
   (supply/peg), fluxo ETF (fonte pública já usada nas pesquisas),
   DXY/ouro/petróleo/juro (fonte pública), funding/OI/liquidações
   (Binance público, já no vigia), unlocks (calendário público),
   sinais do sentimento vivo com fonte/hora.
2. Chamar `avaliar_antecipacao` em thread própria; publicar tese no
   job `vigia_sugestao` da ponte como campo `pensador_mercado`
   (Muse valida; nada executa sozinho).
3. Registrar tese + resultado no arquivo de fantasmas; Brier semanal;
   peso de termo só muda com placar e Sim do Danilo.
4. LLM só explica a avaliação determinística (`prompt_sintese`
   proíbe inventar fonte/insider/dark web); número vem do código.

## Testes

`tests/test_pensador_mercado.py`: 18 testes, todos passando
(macro, peg/anomalia, cadências, sessão sábado, tese long, fora da
zona, RR, spread, funding fail-closed, sinal velho, sem fonte,
boato×fato, calendário de leis, short, prompt, Brier, lixo).
