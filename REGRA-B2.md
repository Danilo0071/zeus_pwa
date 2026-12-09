# REGRA B2 — o que o Zeus pode guardar na nuvem

> **Versão 1.4 — 2026-12-08.** Base: main `4117c1c1`, bucket `zeus-cofre-danilo`.
> **Motivo:** em 2026-12-08 o B2 estourou o cap diário gratuito e o cofre do
> chat parou de funcionar (`AccessDenied: download bandwidth or transaction
> (Class B) cap exceeded`). A decisão do Danilo: em vez de pagar para
> aumentar o cap, guardar no B2 **só o que o Zeus realmente usa** — para o
> chat e para o trade — e parar de jogar memória inútil lá.
>
> **Correções da v1.2** (verificação independente v2 do desenho):
> B1 — o cliente B2 próprio de `zeus_acoes.py` (`b2_get`/`b2_put`/
> `b2_delete`, vivo no chat do app) entra no portão (EDIT-PLAN E-02
> (g)/(h), E-26 (f)); B2 — o funil `zf_b2_get_v2` (app L6371) entra no
> portão (E-26 (g)) e os 2 fallbacks do leitor de CSVs entram na
> allowlist; M1 — exemplo de E-26 corrigido; M2 — verificação do E-20
> vira item obrigatório do checklist; N1–N6 — contagem do harness,
> versão, E-27, contagem de `_regras_carregar`, `PROTEGIDOS` alinhado,
> citações de E-11.
> **Correções da v1.3** (verificação independente v3 do desenho):
> M1 — invalidação de cache de E-10(e)/E-10b(e) corrigida (era
> invertida: só invalidava na falha da gravação); M2 — re-ancoragem
> contra a main `4117c1c1` (merge da PR #97, 2026-12-08 22:02 -03;
> a v1.3 era base `bf5edb4d`, merge da PR #98);
> N4 — fallbacks CSV L10512–10513; E-20: a verificação da PR tem que
> re-rodar as duas simulações contra o head da PR (condição da v3).
> **Correções da v1.4** (verificação independente v4 do desenho):
> M2-novo — a PR #97 mergeou e a base passa a ser a main `4117c1c1`
> (`app.py` 14.699 linhas, blob `91fc7980…`; bot inalterado);
> M2-parcial — strings `"leitor"` do módulo, asserções do harness
> e citações de prosa re-ancoradas (ver RELATORIO, tabela v1.4).
> M1, E-20 e números não mudam.

>
> **Correções da v1.1** (verificação independente do desenho, base
> `14a3cdca`, + verificação da auditoria): B1 (lembretes e regras entram
> na allowlist), B2 (portão de leitura `pode_baixar`), B3 (todas as
> âncoras re-conferidas), B4 (os dois `put_object` diretos cobertos),
> M1–M6, números re-computados (antes ~15.400/dia; depois ~2.440–2.540/dia
> — **os TTLs sozinhos NÃO garantem ficar abaixo do cap**; a garantia é
> o orçamento da §5), retenções unificadas com a auditoria. **Este
> pacote precisa de NOVA verificação independente antes de ir ao Danilo.**
>
> **D1 RESOLVIDO (decisão do Danilo, 2026-12-08 21:07 -03): MANTER
> `estudo_trade/`** — as escritas futuras são PERMITIDAS, com retenção
> dos 30 mais novos (auditoria). A variante "negar tudo + reapontar"
> foi descartada. Follow-up separado (ver §9): ligar o aprendizado —
> fazer o analista/loop de aprendizado consumir `acerto_/erro_` e as
> lições dos estudos.

## A regra em uma frase

**Toda escrita no B2 precisa de um leitor nomeado, e todo download no B2
precisa de um leitor nomeado.** Se nenhum código lê aquela chave de volta,
ela não é salva nem baixada. Ponto.

## 1. Allowlist — o que PODE ser salvo (e baixado)

Só estas chaves. Qualquer outra escrita é recusada pelo portão
(`agentes/zeus_b2_regra.py`, função `pode_gravar`) e qualquer outro
download é recusado pelo portão de leitura (função `pode_baixar`, §4).

### Chat — o que o Zeus usa para conversar e lembrar

| Chave | Para quê | Quem lê de volta |
|---|---|---|
| `banco/zeus_chat.db` | Histórico do chat | `app.py: sincronizar_db_cofre` (L2294) |
| `memoria/fatos.json` | Fatos duráveis (resposta direta da memória) | `app.py: zf_mem_ler` (L6403); bot L9443/L9500 |
| `memoria/pendentes.json` | Candidatos aguardando SALVAR/DESCARTAR | `zeus_curiosidade.py`; bot `_tg_curiosidade_responder` (L11388) |
| `memoria/perfil.json` | Perfil do usuário | `zeus_perfil.py: carregar_perfil` |
| `memoria/fontes.json` | Caminhos de fonte aprendidos | bot `_tg_fontes_b2_get` (L664) |
| `memoria/propostas.json` | Propostas aguardando CONFIRMAR/CANCELAR | bot `_tg_b2_propostas_saude` (L5939) |
| `memoria/licoes.json` | Lições das evoluções do Zeus | app `_zf_licoes_listar` (L943) |
| `memoria/lembretes.json` | Lembretes do usuário | `zeus_rotina_forte.py: carregar_lembretes` (L211); bot L9815 |
| `memoria/gastos.json` | Gastos do usuário (anotar/consultar) | `zeus_gastos.py: carregar_gastos`; bot `_assistente_gasto_anotar`/`_assistente_gasto_consultar`; app `_zf_gastos_anotar`/`_zf_gastos_consultar` |
| `memoria/google_token.json` | Token OAuth Google (Gmail/Calendar) | `zeus_google_auth.py: CofreToken.carregar`; bot/app Google |
| `memoria/google_oauth_state.json` | State anti-CSRF da autorização (10 min) | `zeus_google_auth.py: _ler_state_esperado` |
| `memoria/regras_aprendidas.json` | Regras de trade aprendidas | bot `_regras_carregar` (L8544), 6 call sites + a definição |
| `memoria/bloqueios_trades.json` | Snapshot 1x/hora dos bloqueios ("por que não entrou") | humano (diagnóstico); escritor bot L4053, chamador L807 |
| `memoria/fatos_backup_*.json` | Backup de `fatos.json` antes de consolidar | humano (restauração) — **só os 2 mais recentes** |
| `cofre/*` | Arquivos do usuário (comando `b2_salvar:`) | o próprio usuário — **máx. 25 MB por arquivo; o job nunca apaga** |

### Trade — o que o grupo precisa para decidir

| Chave | Para quê | Quem lê de volta |
|---|---|---|
| `memoria/estado_trade.json` | Estado do trader (posição, contadores) | bot `carregar_estado` (L744); monitor Fase B |
| `memoria/historico_trades.json` | Últimos 200 trades fechados | bot `_hist_carregar` (L8001); monitor Fase A |
| `memoria/licoes_trades.json` | Padrões positivos/negativos (25+25) | bot `carregar_licoes_trades` (L811) |
| `estudo_trade/*.json` | Estudos de trade por arquivo (guias, acerto/erro, consulta) | bot `buscar_estudos_trade_b2` (L713, lê só os 30 mais novos) — **manter, retenção 30 (decisão do Danilo, 21:07 -03)** |
| `memoria/estudos_mercado.json` | Memória comum do grupo | bot (decisões, sentimento, leque, vigia_padroes); monitor Fase A |
| `memoria/estudos_mercado_arquivo_AAAA-MM.json` | Arquivo mensal frio (+180 dias) | humano — **só os 2 mais novos** |

**Campo novo (vigia, v1 — só documentação, sem mudança de regra):** `vigia_padroes`
dentro de `memoria/estudos_mercado.json` — lista, teto 50 registros, retenção ~30 d.
O vigia (TradingView numérico, `agentes/zeus_vigia.py`) NÃO roda por tempo:
sob demanda, antes de cada decisão de trade (decisão de Danilo, 13:14 -03,
09/12/2026), ele analisa o par/lado candidato com klines frescos e grava ali
1 registro por padrão novo (BTC âncora + 2ª vaga do grupo), com `padrao` do
catálogo do monitor, `vela`, `direcao`, `timeframes` 15m/1h/4h, `score_tecnico`,
suporte/resistência e contexto da EMA200; a escrita é do bot, via
`_grupo_anexar_lista_estudos("vigia_padroes", registro, 50)` (download fresco +
lock + teto), só quando o padrão é novo (dedup 6h) — score abaixo do limiar
fica em WAIT e nunca chama o vigia (sem LLM, sem escrita). A opinião do vigia
entra no prompt do analista como linha `📈 Vigia ...` (registro mais recente
por símbolo, até 6h, pelo cache compartilhado) e no registro da decisão do
grupo (`decisoes_grupo`, campo `vigia`). A chave já era allowlist; campo novo
dentro dela não precisa de entrada nova.
| `memoria/lote_atual.json` | Lote de meta em andamento | bot `_lote_carregar` (L7818); app (L13861) |
| `memoria/alertas.json` | Alertas de preço do usuário | `zeus_alertas_preco.py`; bot 1x/min (L9863) |
| `memoria/posicoes_abertas.json` | Posições acompanhadas (vivo) | monitor Fase B; painel Fase C |
| `memoria/monitor_erro.json` | Último erro do monitor | humano; `registrar_erro_fatal` |
| `dados/binance/<SIM>_<ITV>_ultimo.csv` | Último CSV de candles (rolante) | app `_zf_ler_historico_b2_trader` (L9946) |
| `binance/<SIM>_<ITV>_ultimo.csv` | Fallback 2º do leitor de CSVs (legado, só leitura — nenhum escritor atual) | app `zf_b2_ler_csv_candles` (L10505) |
| `candles/<SIM>_<ITV>.csv` | Fallback 3º do leitor de CSVs (legado, só leitura — nenhum escritor atual) | app `zf_b2_ler_csv_candles` (L10505) |
| `dados/bcb/sgs_<codigo>_ultimo.json` | Último valor da série BCB SGS (rolante) | humano, via comando explícito "ler … do cofre" |
| `autonomia/trader/ultimo_<sim>.json/.csv` | Última análise por símbolo (rolante) | app `zf_modo_trader_b2` |
| `diagnostico/_ping.txt` | Ping de teste de escrita (1 chave) | app `zf_diagnostico_rapido` |

**Fora da allowlist (órfão):** `autonomo/diario.json` — zero leitor e zero
escritor em todo o código (só aparece nas listas de protegidos). Saiu da
allowlist e de `PROTEGIDAS_SEM_BACKUP`. O job pode apagá-lo após baixar
por precaução.

## 2. Denylist — o que NUNCA vai para o B2

| Padrão | Por quê |
|---|---|
| `memoria/<slug>_<ts>.json` | Duplicata do estudo, sem leitor que nomeie a chave. Ressalva: o scan de `gerar_resposta` baixa os 5 mais novos de `memoria/` como leitor de-facto — a remoção só é segura junto com a E-13 (atomicidade, §6). |
| `trades/log_<ts>.json` | Log por ação. **Nenhum leitor** no bot nem no app (verificado na main `4117c1c1`). Log vai para o log do processo. |
| `autonomia/trader/analise_*_<ts>.md` | Cópia do relatório que já foi entregue na resposta. Sem leitor. |
| `dados/binance/*_<ts>.csv` | CSV com timestamp, duplicata do `_ultimo.csv`. O dado é re-buscável na Binance. Correção: o `{ts}.csv` **É** baixado como 2º arquivo a cada chamada do leitor (os 2 mais novos) — a decisão continua correta porque o conteúdo é idêntico ao `_ultimo` da mesma análise. |
| `dados/bcb/sgs_<codigo>_<ts>.json` | Série com timestamp, sem leitor. Manter só o `_ultimo.json` por código. |
| `dados/graficos/*.svg` | Gráfico regenerável a cada análise, **zero leitores confirmados** (verificação da regra + verificação da auditoria: só a escrita em `app.py` L10354, nenhum get, nenhum embed na UI). Denylist definitiva. |
| Qualquer chave fora da allowlist | Sem leitor nomeado = não salva nem baixa. |

### D1 — Divergência RESOLVIDA: `estudo_trade/` FICA (decisão do Danilo, 21:07 -03)

A regra (v1.0) negava toda escrita futura em `estudo_trade/` e
reapontava o leitor para os snapshots; a auditoria mantinha a escrita
e podava para os 30 mais novos. **Danilo decidiu MANTER**: os estudos
ficam, porque ele quer que o Zeus evolua e aprenda com eles sozinho;
apagar não faz sentido para ele. Portanto:

- `estudo_trade/*.json` é **allowlist** (guias de tema, `acerto_/erro_`
  por fechamento, `consulta_` de chat), com retenção dos **30 mais
  novos** — o único leitor (`buscar_estudos_trade_b2`, bot L713) baixa
  só os 30 mais novos; o job poda o resto (EDIT-PLAN E-18).
- As edições E-12 (remover `acerto_/erro_`) e E-16 (repointar o leitor)
  **caem do plano**; E-11 perde a parte do `estudo_trade/` (só remove
  a duplicata `memoria/<slug>_<ts>.json`); E-13 perde a remoção da
  escrita `consulta_` (só reaponta o scan de `memoria/`).
- O gap honesto fica registrado como **follow-up de design (§9)**,
  fora desta regra: hoje o consumo é raso e o aprendizado real não é
  lido por ninguém — ligar o aprendizado é outra PR, com aprovação
  dele.

## 3. Limites por chave

| Chave | Tamanho máx. | Escrita no máx. | Retenção |
|---|---|---|---|
| `banco/zeus_chat.db` | 50 MB | 1x / 60 s | permanente (nunca apagar sem backup) |
| `memoria/estudos_mercado.json` | 10 MB | quando muda | estudos 180 d, snapshots 30 d, agregados 365 d |
| `memoria/historico_trades.json` | 2 MB | por fechamento | últimos 200 trades |
| `memoria/fatos.json` | 2 MB | quando há fato novo | teto 500 fatos |
| `memoria/posicoes_abertas.json` | 100 KB | **sem intervalo no portão** — o throttle do monitor (60 s + eventos) já é o enforcement (M5) | só a posição vigente |
| `memoria/fatos_backup_*.json` | 2 MB | 1x / hora | só os 2 mais recentes |
| `memoria/estudos_mercado_arquivo_*.json` | 10 MB | 1x / dia | só os 2 mais novos |
| `memoria/bloqueios_trades.json` | 256 KB | 1x / hora | só o snapshot vigente |
| `memoria/gastos.json` | 256 KB | quando muda | teto 500 entradas |
| `estudo_trade/*.json` | 512 KB | quando muda | só os 30 mais novos (job poda o resto) |
| `cofre/*` | 25 MB por arquivo | livre | o usuário decide |
| demais chaves `memoria/*.json` | 256–512 KB | quando muda | ver tabela da §1 |

## 4. Leituras — nada de ler a mesma chave em loop, nada de baixar lixo

### 4.1 Portão de leitura — `pode_baixar` (refinamento do Danilo)

**Só as chaves da allowlist podem ser baixadas.** O portão de leitura
(`agentes/zeus_b2_regra.py`, função `pode_baixar`) usa a **mesma
allowlist** da escrita e é chamado no início de cada função de download,
**antes de qualquer chamada de rede**:

| Função de download | Onde fica o portão |
|---|---|
| `b2_baixar` (bot) | `bot_telegram_loop.py` L608 |
| `_b2_baixar_detalhado` (bot, funil de todos os downloads do bot) | `bot_telegram_loop.py` L545 |
| `_assistente_b2_get` (bot, adaptador injetado nos módulos de agentes) | `bot_telegram_loop.py` L9231 |
| `b2_baixar` (app) | `app.py` L11147 |
| `_zf_b2_get` (app, caminho S3 usado pelo leitor de CSVs) | `app.py` L9912 |
| `ClienteB2.get` (monitor) | `monitor_ao_vivo.py` L168 |
| `b2_get` (`zeus_acoes.py`, cliente B2 do chat do app) | `zeus_acoes.py` L175 |
| `zf_b2_get_v2` (app, funil zf — leque/painel da Fase C, CSVs, memória) | `app.py` L6371 |

Recusa = log `[B2-Regra] DOWNLOAD RECUSADO <chave> (<motivo>)` + `None`
(ou o erro de leitura do contrato do chamador), sem rede. **TTL não é
allowlist:** `ttl_leitura` limita a *frequência* de leitura de uma chave
permitida; uma chave fora da allowlist é recusada mesmo que o TTL
devolvesse 300 s para ela.

### 4.2 Caminhos de download por listagem (os 4 achados na verificação)

| Caminho | Decisão |
|---|---|
| `_tg_fontes_b2_get` (bot L664) | **Exceção documentada, sem mudança de código.** A listagem de `memoria/` ali é uma checagem fail-closed de existência (só roda quando o download direto de `fontes.json` falhou, para distinguir "ausente" de "ilegível"). Se `memoria/` vier vazia, a função sonda a raiz `""` (probe L695–699, descrito no docstring da função) — mesma checagem fail-closed, sem download. Os downloads passam por `b2_baixar` (com portão). 1 LIST por chamada, Classe C, só em falha. |
| `_tg_b2_propostas_saude` (bot L5939) | **Repoint (EDIT-PLAN E-25).** Trocar a listagem de `memoria/` por leitura direta de `memoria/propostas.json` via `_assistente_b2_get_estrito` (L9255): `FileNotFoundError` → `"sem_espelho"`; `_B2ErroLeitura` com `.estado == "sem_credenciais"` → `"sem_credenciais"`; outro erro → `"falha_leitura"`. A função devolve UMA string (não uma tupla). Mesmo comportamento, zero LIST. |
| `_tg_versao` (bot L11460) | **Exceção documentada, sem mudança de código.** A listagem de `memoria/` ali só conta arquivos para uma linha de diagnóstico ("zeus versão"), sob demanda do usuário. 1 LIST por comando, Classe C, nenhum download. |
| `_zf_ler_historico_b2_trader` (app L9946) | **Exceção parcial + portão (EDIT-PLAN E-24).** A LIST do prefixo `dados/binance/<SIM>_` fica (o leitor precisa descobrir os intervalos), mas os downloads passam por `zf_b2_get_v2` **com portão** — o `{ts}.csv` (denylist) é recusado e só o `_ultimo.csv` volta. Comportamento: 1 CSV por chamada em vez de 2 (conteúdo idêntico). |

### 4.3 TTLs de leitura

Toda leitura repetida da mesma chave respeita um **TTL mínimo de cache**
em memória, por processo. Valores mínimos (o código pode ser mais
conservador, nunca menos):

| Chave | TTL mínimo |
|---|---|
| `memoria/estado_trade.json` | 300 s sem posição aberta; **60 s com posição aberta** (`ttl_leitura(chave, posicao_aberta=True)`) |
| `memoria/historico_trades.json` | 900 s (só no fechamento, ou 1x / 15 min) |
| `memoria/estudos_mercado.json` | 300 s |
| `memoria/alertas.json` | 300 s |
| `memoria/lembretes.json` | 300 s |
| `memoria/gastos.json` | 300 s |
| `memoria/google_token.json` | 300 s |
| `memoria/fatos.json`, `perfil.json`, `licoes_trades.json`, `lote_atual.json` | 300 s |
| `memoria/posicoes_abertas.json` | 60 s |
| qualquer outra chave | 300 s |

Regras duras de leitura:

- **Nunca** baixar o `zeus_chat.db` inteiro mais de 1x / 60 s por sessão.
- **Nunca** listar um prefixo para "achar" um arquivo: ler a chave pelo
  nome exato. Listagem só no job de limpeza (1x / semana) e nas duas
  exceções documentadas da §4.2.
- O cache em memória **tem prazo** (TTL): cache sem expiração é proibido
  — dado mutável lido de cache eterno vira dado velho.
- Se o cap do dia estourou, o processo **não insiste**: leituras não
  essenciais são puladas até o reset das 21:00 (00:00 GMT).

## 5. Orçamento diário (o cap gratuito é 2.500 Classe B/dia)

Cada processo tem uma fatia. Quando bate a fatia, ele degrada (sobe os
TTLs e pula leituras não essenciais) em vez de queimar o cap dos outros:

| Processo | Fatia/dia |
|---|---|
| Monitor | 1.200 |
| Bot | 800 |
| App | 300 |
| Rotina diária | 50 |
| Reserva | 150 |
| **Total** | **2.500** |

### Os números corrigidos (honestos)

A v1.0 dizia: antes ~12.475/dia, depois ~1.960/dia (78% do cap, folga de
540). **Os dois números estavam errados** — a v1.0 não contava dois
queimadores (lembretes 1×/min e o varredor de cruzamentos 1×/min,
1.440 GETs/dia cada):

| Cenário | Classe B/dia | Do cap |
|---|---|---|
| **Hoje (antes)** | **~15.400** | ~6,2× |
| **Depois, desenho da regra (TTLs)** | **~2.440–2.540** | ~98–102% — **NO CAP ou ACIMA** |
| Depois, desenho da auditoria (§5, cenário otimista) | ~2.320 | ~93% |
| Depois, com posição aberta 24 h | ~3.590 | acima do cap |

**Conclusão que a v1.0 escondia: os TTLs sozinhos NÃO garantem ficar
abaixo do cap.** A folga de 22% não existia. O que garante ficar abaixo
do cap é o **orçamento por processo + degradação** (quando um processo
bate a fatia, ele sobe os TTLs para 900 s e pula leituras não
essenciais). A margem é fina por desenho — e a regra diz isso
abertamente, em vez de prometer 78%.

**Classe C (listagens) — correção da auditoria.** A auditoria afirmava
que cada PUT custava 1 Classe C (o `b2_get_upload_url` que antecede o
upload). **Errado: PUTs são Classe A** (a própria tabela da Backblaze
lista `b2_get_upload_url`, `PutObject` e `DeleteObject` como Classe A;
Classe C é só listagem/gestão). A Classe C real do Zeus é só listagens
+ authorize: **~350–670/dia, bem abaixo do cap de 2.500**. Este pacote
não repetia o erro (não atribuía PUTs à Classe C), mas registra a
correção aqui para não herdar o número errado da auditoria.

## 6. Exclusão — o que o job de limpeza pode e não pode apagar

**Nunca, em nenhuma hipótese, sem backup verificado antes:**

- `banco/zeus_chat.db` — apagar o DB da nuvem pode fazer o app
  sobrescrever o histórico com um banco local vazio. O sync do app é
  fail-closed: sem download + merge bem-sucedido, **nada** é enviado.
- `memoria/historico_trades.json`, `memoria/estado_trade.json`,
  `memoria/lote_atual.json`, `memoria/estudos_mercado.json`,
  `memoria/fatos.json`.

**O job nunca apaga `cofre/` sozinho** — arquivo do usuário só sai com
ordem dele (`b2_apagar:`).

**O job pode apagar:** tudo da denylist, backups de fatos além dos 2
mais recentes, arquivos mensais além dos 2 mais novos, pendentes e
propostas sem decisão há mais de 30 dias, alertas disparados há mais de
30 dias, `autonomo/diario.json` (órfão, após download por precaução).
Toda exclusão é registrada em log; a primeira execução é sempre em
dry-run.

**Atomicidade (M3).** `memoria/<slug>_<ts>.json` TEM um leitor de-facto
(`gerar_resposta` baixa os 5 mais novos de `memoria/`). A remoção da
duplicata só é segura junto com a repointagem do scan (E-13) — as duas
entram **na mesma PR, na ordem do EDIT-PLAN**. (`estudo_trade/` não
precisa de atomicidade: nada dele é removido — decisão do Danilo, §2.)

**Cópia adormecida do bot no `app.py` (achado da auditoria, confirmado).**
O `app.py` contém uma cópia completa e desatualizada do bot (linhas
~10850–14447), adormecida porque o token vem só de variável de ambiente.
**Atenção na main atual (PR #95, Fase C):** as funções B2 dessa cópia
(`b2_baixar`/`b2_salvar`/`b2_listar`, `app.py` L11147/L11171/L11102) são
a **única** definição dessas funções no app e a Fase C as usa (3
chamadas em `_grafico_leque_pares` e `_grafico_painel_linhas`). A seção
da Fase C está quebrada ao vivo no momento (NameError de
`WATCHLIST_SYMBOLS`) e o reparo está em desenho — as chamadas passam a
executar quando o reparo entrar, então a conclusão não muda: o cliente
B2 não pode ser removido.
**Este pacote NÃO remove a cópia nem o cliente B2 dela** — as edições
E-03/E-11/E-13 tocam funções da cópia, mas preservam o cliente
B2. Se um dia a cópia for removida (decisão do Danilo, não desta regra),
é obrigatório **preservar o cliente B2 ou reapontar a Fase C para
`zf_b2_get_v2` antes** — remover o bloco inteiro hoje quebraria o app
com `NameError`.

## 7. Como a regra é cumprida (enforcement)

1. **Portão único de escrita** (`agentes/zeus_b2_regra.py`): toda
   escrita passa por `pode_gravar`. Chave fora da allowlist, acima do
   teto de tamanho ou antes do intervalo mínimo é **recusada e
   registrada em log** — a escrita não acontece e o processo segue.
2. **Portão de leitura** (`pode_baixar`, §4.1): todo download passa pela
   mesma allowlist, antes de qualquer rede.
3. **Job de limpeza semanal** (`.github/workflows/zeus-b2-limpeza.yml`):
   apaga o que a denylist proíbe, com as proteções da §6.
4. **Mudança na regra**: para salvar uma chave nova, o PR que a cria
   tem que incluí-la na allowlist com propósito, leitor nomeado, teto
   de tamanho e retenção. Sem isso, o portão recusa.

**Limites explícitos do enforcement (M6 e outros):**

- **Fail-open por desenho.** Se o módulo `zeus_b2_regra` falhar ao
  importar (arquivo ausente, erro de sintaxe), o portão é ignorado e a
  escrita/download segue o comportamento antigo — o trade e o chat
  nunca podem parar por causa do portão. Isso é uma escolha
  deliberada, não um bug escondido: o preço é que um deploy sem o
  módulo volta a escrever lixo sem recusar nada. O harness e o
  checklist da PR verificam que o módulo existe e importa.
- **Dois `put_object` diretos não passam por `pode_gravar` e sim por
  portão próprio (B4):** o upload do chat DB (`_enviar_para_nuvem`,
  que chama `_enviar_corpo_s3`) e o upload de arquivo do usuário
  (`salvar_arquivo_cofre`) têm seu próprio enforcement (teto de 50 MB
  no DB, 25 MB no cofre, intervalo de 60 s) — ver EDIT-PLAN E-22/E-23.
  A afirmação antiga "toda escrita passa pelo portão" era falsa; a
  correta é: **toda escrita passa pelo portão ou por um portão próprio
  documentado, sem exceção sem nome**.
- **Cliente B2 de `zeus_acoes.py` (B1 v2).** O chat do app tem cliente
  B2 próprio (`b2_get`/`b2_put`/`b2_delete`, `zeus_acoes.py` L168–236),
  vivo via roteador (`app.py` L69–70). `b2_get` e `b2_put` passam pelo
  portão (EDIT-PLAN E-26 (f), E-02 (g)); `b2_delete` recusa as 6 chaves
  protegidas (E-02 (h)) — o `_cmd_cofre_apagar` recusava só 3, e o
  conjunto `PROTEGIDOS` foi alinhado com o do portão (E-19 (b)).
  Detalhe de implementação: a recusa no `b2_get` levanta
  `FileNotFoundError` de propósito — o `_cmd_cofre_ler` tenta os
  candidatos em ordem (`chave`, depois `cofre/chave`) e só continua
  para o próximo com essa exceção; a mensagem carrega o motivo real
  ("REGRA B2: download recusado...") e o log registra a recusa.
  `b2_list` (listagem iniciada pelo usuário, "lista arquivos do
  cofre") fica sem portão como exceção delimitada: no máx. 40 itens
  por chamada, só Classe C, nenhum download — listar não baixa nada.
- **O portão não impede leitura sem cache fora dos loops listados.**
  Leituras avulsas (comandos de chat, diagnósticos) continuam livres —
  o orçamento por processo é o teto que as contém.
- **Dois processos não enxergam o contador um do outro.** O orçamento
  é por processo (cada um conta as suas leituras). A soma das fatias é
  2.500, então mesmo que todos batam o teto ao mesmo tempo, o total
  não passa do cap — mas um processo não sabe se outro já estourou.
  Aceitável: o pior caso é degradação precoce, nunca 403.
- **Banda de download não é controlada pelo portão de escrita.**
  O controle de banda é o TTL do sync do cofre (1x/60 s) + a medição
  do job. Se o DB for muito grande (ex.: >20 MB), mesmo 1x/60 s pode
  pesar — o job vai dizer, e aí a conversa é outra (compactar o DB
  ou sincronizar por diff, fora deste desenho).

## 8. O que esta regra NÃO faz

- Não apaga nada sozinha: a limpeza é um job separado, aprovado pelo
  Danilo, com dry-run primeiro.
- Não muda decisão de trade, limiar, stop ou tamanho.
- Não toca no arquivo de segredos nem em credenciais.
- Não aumenta o cap do B2 nem autoriza pagamento.
- Não remove a cópia adormecida do bot no `app.py` (ver §6).

## 9. Follow-up de design (fora desta regra): ligar o aprendizado

**Status:** registrado para uma PR futura, com aprovação do Danilo.
**Não tentar resolver dentro da correção da regra.**

A investigação de uso (`~/workspace/zeus-b2-estudo-trade-uso/RELATORIO.md`,
base `14a3cdca`) mostrou o gap honesto — e foi por ele que a exclusão
de `estudo_trade/` chegou a ser recomendada (recomendação que o Danilo
rejeitou: ele quer que o Zeus evolua e aprenda com os estudos sozinho):

- O único conteúdo de `estudo_trade/` que chega a uma decisão de trade
  são **3 guias genéricos e estáticos** (sempre os mesmos 5 temas em
  ciclo, texto educacional — o LLM já sabe esse conteúdo), injetados
  no prompt de entrada por `analisar_e_operar` (bot L5156, limite 3,
  280 caracteres cada). O fallback de uma linha já existe no código
  (L5167).
- Os únicos arquivos com **aprendizado real de trades**
  (`acerto_{ts}.json` / `erro_{ts}.json`, 1 por trade fechado,
  escritos por `registrar_licao_trade`, bot L871) são **escritos e
  nunca lidos por ninguém**: o filtro de `buscar_estudos_trade_b2`
  (L727) exclui `acerto_*`/`erro_*` quando `incluir_licoes=False` — e
  **os 5 chamadores passam `incluir_licoes=False`**. O aprendizado
  real vive em `memoria/licoes_trades.json` (lido por
  `resumo_licoes_para_prompt`, L949).
- Ruído conhecido: os `consulta_{ts}.json` **não** são excluídos pelo
  filtro — uma resposta de chat sobre trade pode vazar para dentro do
  prompt de decisão de entrada.

**O follow-up:** fazer o analista / loop de aprendizado consumir de
verdade `acerto_/erro_` e as lições dos estudos — isto é, ligar o
mecanismo de "aprender com acertos e erros" que hoje está desligado na
prática. Escopo, desenho e aprovação ficam para a PR futura; esta
regra só garante que os arquivos continuem existindo (allowlist +
retenção 30) para que o aprendizado tenha o que consumir.
