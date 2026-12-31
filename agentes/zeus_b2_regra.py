# -*- coding: utf-8 -*-
"""
Zeus — REGRA B2 (portão de escrita e leitura).

Módulo puro (só stdlib, sem boto3, sem rede, sem importar app/bot).
É a implementação de referência da REGRA-B2.md: toda escrita no B2
passa por ``pode_gravar`` e todo DOWNLOAD passa por ``pode_baixar``
(a mesma allowlist — TTL não é allowlist). Quem não está na
allowlist NÃO é salvo nem baixado — a chave precisa de um leitor
nomeado.

Versão 1.4 — 2026-12-08 (correções da verificação independente v4,
base main ``4117c1c1``):
  * M2-novo (v4): a PR #97 mergeou (2026-12-08 22:02 -03); a base
    passa a ser a main ``4117c1c1`` — ``app.py`` 14.699 linhas (blob
    ``91fc7980…``); o bot está inalterado (blob ``2984acbae…``,
    11.790 linhas); toda citação de ``app.py`` ≥ L4181 soma +33.
  * M2-parcial (v4): as strings ``leitor`` abaixo foram re-ancoradas
    (os valores da base ``14a3cdca`` que a v1.3 não tocou, ex.:
    ``_regras_carregar`` L8180 → L8544, ``_tg_b2_propostas_saude``
    L5575 → L5939, ``buscar_estudos_trade_b2`` L712 → L713).

Versão 1.3 — 2026-12-08 (correções da verificação independente v3,
base main ``bf5edb4d``):
  * M1 (v3): regressão no harness §15 (invalidação de cache de
    E-10(e)/E-10b(e)); M2 (v3): re-ancoragem contra a main
    ``bf5edb4d`` (merge da PR #98); N4 (v3): fallbacks CSV
    L10479–10480.

Versão 1.2 — 2026-12-08 (correções da verificação independente v2,
base main ``14a3cdca``):
  * B1 (v2): o cliente B2 próprio de ``zeus_acoes.py`` (``b2_get``/
    ``b2_put``/``b2_delete``, usado pelo chat do app via roteador)
    passa pelo portão — ver EDIT-PLAN E-02 (g)/(h) e E-26 (f). Sem
    isso a afirmação "toda escrita passa pelo portão" era falsa.
  * B2 (v2): o funil ``zf_b2_get_v2`` (app L6338) passa pelo portão
    (EDIT-PLAN E-26 (g)) — antes o RELATORIO o listava como blindado
    sem nenhuma edição que o blindasse. Os 2 fallbacks do leitor de
    CSVs (``binance/<SIM>_<ITV>_ultimo.csv``,
    ``candles/<SIM>_<ITV>.csv``) entram na allowlist como padrões de
    leitura legada (nenhum escritor atual nesses prefixos).
  * M1 (v2): exemplo de verificação de E-26 corrigido (não usa mais
    ``estudo_trade/x.json`` como exemplo de recusa — D1: permitido).
  * M2 (v2): a verificação do E-20 contra a spec vira item
    OBRIGATÓRIO do checklist E-21 (a garantia de ficar abaixo do cap
    depende dele; os TTLs sozinhos deixam ~98% sem posição, ~144%
    com posição aberta 24 h).
  * N1–N6 (v2): contagem do harness corrigida; versão 1.2;
    E-27 menciona o probe da raiz; contagem de ``_regras_carregar``
    (6 call sites + def); ``zeus_acoes.PROTEGIDOS`` alinhado com as
    6 chaves; citações de E-11 na 1ª linha do bloco.
Versão 1.1 — 2026-12-08 (correções da verificação independente,
base main ``14a3cdca``):
  * B1: ``memoria/lembretes.json`` e ``memoria/regras_aprendidas.json``
    entram na allowlist (tinham leitor vivo e ficariam de fora).
  * B2: portão de leitura ``pode_baixar`` (a v1.0 só tinha o de
    escrita). Leituras de chave fora da allowlist são recusadas ANTES
    de qualquer chamada de rede.
  * M1: ``memoria/bloqueios_trades.json`` (snapshot write-only, com
    chamador vivo) e ``dados/bcb/sgs_{codigo}_ultimo.json`` decididos
    e incluídos; ``sgs_{codigo}_{ts}.json`` vai para a denylist.
  * M2: ``autonomo/diario.json`` SAI da allowlist (órfão: zero
    leitor/escritor em todo o código).
  * M4: ``ttl_leitura(chave, posicao_aberta=...)`` — 60 s só com
    posição aberta, 300 s sem.
  * M5: intervalo de escrita de ``posicoes_abertas.json`` = 0 — o
    throttle do monitor (``SAVE_VIVO_SEG=60`` + eventos) já é o
    enforcement; o portão não pode recusar a escrita por evento.
  * M6 (limite explícito): o portão é fail-open por desenho — se o
    módulo falhar ao importar, a escrita/download segue sem portão
    (comportamento antigo). Ver REGRA-B2.md §7.
  * Números corrigidos: antes ~15.400 Classe B/dia; depois
    ~2.440–2.540/dia (NO CAP ou acima) — os TTLs sozinhos NÃO
    garantem ficar abaixo do cap; a garantia é o orçamento
    (``deve_degradar``). Ver REGRA-B2.md §5.
  * Retenções unificadas com a auditoria: ``fatos_backup_*`` 2 mais
    novos (era 7); arquivo mensal 2 mais novos (era 12 meses).
  * D1 RESOLVIDO (decisão do Danilo, 2026-12-08 21:07 -03): MANTER
    ``estudo_trade/`` — as escritas futuras são PERMITIDAS, com
    retenção dos 30 mais novos (auditoria). A variante "negar tudo +
    reapontar" foi descartada. Follow-up separado (fora desta regra):
    ligar o aprendizado — fazer o analista/loop de aprendizado
    consumir ``acerto_/erro_`` e as lições dos estudos (hoje ninguém
    os lê; ver REGRA-B2.md §9).
  * Todas as linhas de leitores re-ancoradas na main ``14a3cdca``.

Uso (o portão real vive em ``agentes/zeus_b2_regra.py``; este arquivo
é a cópia de referência testada pelo harness)::

    from zeus_b2_regra import pode_gravar, pode_baixar, ttl_leitura

    ok, motivo = pode_gravar("memoria/estado_trade.json", tamanho_bytes=1234)
    if not ok:
        log("[B2-Regra] RECUSADO %s (%s)" % (chave, motivo))
        return False
    # ... escrita real no B2 ...

    ok, motivo = pode_baixar("memoria/estudos_mercado.json")
    if not ok:
        log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (chave, motivo))
        return None
    # ... download real no B2 ...

Regras resumidas (o detalhe vive em REGRA-B2.md):
  1. Allowlist primeiro: chave exata ou padrão permitido.
  2. Denylist depois: padrões proibidos (lixo gerado, duplicatas).
  3. Desconhecido = NEGADO ("sem leitor nomeado").
  4. Tamanho máximo por chave; intervalo mínimo entre escritas.
  5. Leitura repetida da mesma chave: cache com TTL mínimo.
  6. Download só de chave da allowlist (``pode_baixar``).
  7. Exclusão de chave protegida: proibida sem backup verificado.
"""

import re

# ---------------------------------------------------------------------------
# Orçamento diário de Classe B (2.500/dia no grátis, reset 00:00 GMT).
# Soma = 2.500. Cada processo conta as suas leituras e degrada (aumenta
# os TTLs / pula leituras não essenciais) quando bate o seu teto.
# ---------------------------------------------------------------------------

ORCAMENTO_CLASSE_B_DIA = {
    "monitor": 1200,
    "bot": 800,
    "app": 300,
    "rotina": 50,
    "reserva": 150,
}

CAP_CLASSE_B_DIA = 2500
CAP_DOWNLOAD_GB_DIA = 1.0
CAP_ARMAZENAMENTO_GB = 10.0

# ---------------------------------------------------------------------------
# Allowlist — chaves exatas.
#   proposito: para que serve (uma frase).
#   leitor:    código que lê de volta (o "leitor nomeado").
#   max_bytes: tamanho máximo do objeto (None = sem teto além do bom senso).
#   intervalo_min_seg: escrita no máximo 1x por esse intervalo (0 = livre,
#     mas só quando o conteúdo mudou de verdade).
#   retencao: quantos dias / quantas versões manter.
# Todas as linhas citadas foram conferidas na main 4117c1c1.
# ---------------------------------------------------------------------------

ALLOWLIST_EXATA = {
    # --- CHAT: o cofre e a memória do usuário ---
    "banco/zeus_chat.db": {
        "proposito": "Histórico do chat (SQLite). Sincronizado app <-> nuvem.",
        "leitor": "app.py: sincronizar_db_cofre (L2294) / _baixar_e_mesclar (L2226)",
        "max_bytes": 50 * 1024 * 1024,
        "intervalo_min_seg": 60,
        "retencao": "permanente; nunca apagar sem backup verificado",
    },
    "memoria/procedimentos_neuralese.json": {
        "proposito": "Fichas de procedimento aprendidas em Neuralese "
                     "(1 linha P=(...) por ficha, v144).",
        "leitor": "agentes/zeus_procedimentos.py: configurar_persistencia"
                  "/_persistir_b2_r2 (b2_salvar espelha R2, rele sha1)",
        "max_bytes": 2 * 1024 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 300 fichas",
    },
    "memoria/fatos.json": {
        "proposito": "Fatos duráveis aprendidos (resposta direta da memória).",
        "leitor": "app.py: zf_mem_ler (L6403) / zf_mem_contexto; bot: "
                  "_assistente_fatos_recentes (L9440) e "
                  "_assistente_resposta_direta_memoria (L9482); "
                  "auto_aprendizado.py: MEMORIA_KEY_B2",
        "max_bytes": 2 * 1024 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 500 fatos (MAX_FATOS)",
    },
    "memoria/pendentes.json": {
        "proposito": "Candidatos a conhecimento aguardando SALVAR/DESCARTAR.",
        "leitor": "agentes/zeus_curiosidade.py: carregar_pendentes; "
                  "bot: _tg_curiosidade_responder (L11388), lê via "
                  "_b2_baixar_detalhado (L545) e _assistente_b2_get (L9231)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "pendentes sem decisão há 30 dias vão para o lixo (job)",
    },
    "memoria/perfil.json": {
        "proposito": "Perfil do usuário (preferências, projetos, objetivos).",
        "leitor": "agentes/zeus_perfil.py: carregar_perfil (PERFIL_CHAVE_B2)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente",
    },
    "memoria/fontes.json": {
        "proposito": "Caminhos de fonte aprendidos (nunca o valor).",
        "leitor": "bot: _tg_fontes_b2_get (L664) — fail-closed",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente",
    },

    "memoria/cerebro_skills.json": {
        "proposito": "Registro de skills nativas do cerebro (regras, rotas e causalidade: contexto, decisao, resultado, licao). Nunca o valor, nunca segredo.",
        "leitor": "agentes/zeus_cerebro_skills.py: consultar_skill (cerebro)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 100 skills; cada skill <= 4 KB; poda por menor uso + ultimo_uso mais antigo",
    },
    "memoria/cerebro_catalogo.json": {
        "proposito": "Catalogo vivo de ferramentas/APIs/sites/scripts que funcionaram, com taxa de sucesso e ultimo uso.",
        "leitor": "agentes/zeus_cerebro_catalogo.py: escolher_ferramenta (cerebro)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 200 entradas; sem uso ha 90 dias vai para o lixo (job)",
    },
    "memoria/cerebro_falhas.json": {
        "proposito": "Log de falhas pos-mudanca para o auto-heal (anel dos ultimos 50).",
        "leitor": "humano (diagnostico) + watchdog do monitor (agentes/zeus_cerebro_cura.py)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 60,
        "retencao": "so os ultimos 50 erros (sobrescrito em anel)",
    },
    "memoria/cerebro_versoes.json": {
        "proposito": "Ultima versao estavel conhecida por modulo (para o rollback de deploy).",
        "leitor": "watchdog de auto-heal (agentes/zeus_cerebro_cura.py)",
        "max_bytes": 64 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "so a ultima versao por modulo",
    },
    "memoria/propostas.json": {
        "proposito": "Propostas de evolução aguardando CONFIRMAR/CANCELAR.",
        "leitor": "bot: _tg_b2_propostas_saude (L5939) e "
                  "_tg_agentes_confirmacao (L6025)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "propostas decididas há 30 dias vão para o lixo (job)",
    },
    "memoria/licoes.json": {
        "proposito": "Lições destiladas das evoluções do Zeus.",
        "leitor": "app.py: _zf_licoes_listar (L943, comando 'zeus licoes'); "
                  "agentes/zeus_licoes.py: CHAVE_LICOES (o bot NÃO lê — só o app)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 200 lições (MAX_LICOES)",
    },
    # B1 (correção da verificação): lembretes USAM o B2 — a v1.0 dizia
    # o contrário e deixaria a chave fora da allowlist, quebrando a
    # marcação de "disparado" (só o fallback local seguraria duplicatas
    # dentro da vida do processo).
    "memoria/lembretes.json": {
        "proposito": "Lembretes do usuário (criar/cancelar/disparar).",
        "leitor": "agentes/zeus_rotina_forte.py: carregar_lembretes (L211); "
                  "bot: _assistente_verificar_lembretes (L9815, 1x/min) e "
                  "handlers de criar/cancelar (L9589/L9608/L9628/L9795)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; lembretes disparados há 30 dias vão para o lixo (job)",
    },
    # Gastos do usuario ("anota meus gastos", 2026-12-09): mesmo molde
    # dos lembretes — 5 campos, teto 256 KB, sem intervalo minimo (cada
    # gasto e uma escrita do usuario, como cada lembrete).
    "memoria/gastos.json": {
        "proposito": "Gastos do usuário (anotar/consultar por voz ou chat).",
        "leitor": "agentes/zeus_gastos.py: carregar_gastos (L367); "
                  "bot: _assistente_gasto_anotar (L10197)/"
                  "_assistente_gasto_consultar (L10217); "
                  "app: _zf_gastos_anotar (L6871)/"
                  "_zf_gastos_consultar (L6885)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 500 entradas (GASTOS_MAX_ITENS)",
    },
    # Estoque de material do usuario ("usei 30 metros de cabo drop",
    # 2026-12-13): mesmo molde dos gastos — 5 campos, teto 256 KB,
    # sem intervalo minimo (cada movimento e uma escrita do usuario).
    "memoria/estoque.json": {
        "proposito": "Estoque de material (entrada/saida/consulta por voz ou chat).",
        "leitor": "agentes/zeus_estoque.py: carregar_estoque; "
                  "bot: _assistente_estoque_responder",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 500 movimentos (ESTOQUE_MAX_MOVIMENTOS)",
    },
    # Meta do dia / recuperacao real do trader ("meta de hoje 30",
    # 2026-12-13): mesmo molde dos gastos — registro pequeno do dia
    # (meta, alvo de recuperacao), gravado na virada/resumo horario
    # e por comando do Danilo; lido pelo painel da meta no app.
    "memoria/meta_dia.json": {
        "proposito": "Meta do dia e alvo de recuperacao do trader.",
        "leitor": "agentes/zeus_meta_dia.py: carregar_meta_dia; "
                  "bot: _meta_dia_garantir/_assistente_meta_dia_responder; "
                  "app: _zf_painel_meta_dia",
        "max_bytes": 16 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; 1 registro (o dia corrente)",
    },
    # Pensador (loop de autonomia, 2026-12-13): propostas que ele
    # gera sozinho quando ocioso e sem posicao aberta; teto 20
    # propostas/64 KB, ciclo no maximo 1x/6h (escrita rara).
    "memoria/pensador.json": {
        "proposito": "Propostas do Pensador (ideia/correcao/tarefa) e decisoes do Danilo.",
        "leitor": "agentes/zeus_pensador.py: carregar_pensador; "
                  "bot: _pensador_ciclo/_assistente_pensador_responder",
        "max_bytes": 64 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 20 propostas (MAX_PROPOSTAS)",
    },
    # Agente da equipe + autonomia total (13/12): watermark/dedupe/
    # licoes do poll da issue #157 e propostas GitHub do Zeus. Sem
    # allowlist o watermark se perdia a cada restart e ele reprocessava
    # comentario velho. Escrita rara (poll 1x/5min, so com novidade util
    # o ciclo grava; teto pequeno).
    "memoria/agente_equipe.json": {
        "proposito": "Watermark, dedupe, licoes e auditoria do Zeus agente da equipe (issue #157).",
        "leitor": "agentes/zeus_agente_equipe.py: AgenteEquipe; "
                  "bot: _agente_equipe_ciclo",
        "max_bytes": 64 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; licoes teto 30, processados teto 200",
    },
    "memoria/autonomia_total.json": {
        "proposito": "Propostas/implantacoes da autonomia GitHub do Zeus e jobs PM.",
        "leitor": "agentes/zeus_autonomia_total.py: AutonomiaTotal; "
                  "bot: _autonomia_total_responder/_agente_equipe_ciclo",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; propostas por id",
    },
    # Notas do usuario (captura autonoma, sem palavra magica,
    # 2026-12-11): mesmo molde dos gastos — 5 campos, teto 256 KB,
    # sem intervalo minimo (cada nota e uma escrita do usuario, como
    # cada gasto; a captura autonoma escreve no max 1x por turno).
    "memoria/notas.json": {
        "proposito": "Notas do usuário (captura autônoma + consulta por voz ou chat).",
        "leitor": "agentes/zeus_notas.py: carregar_notas; "
                  "bot: _assistente_nota_hoje/_assistente_nota_buscar/"
                  "_assistente_nota_auto_guardar",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; teto 500 entradas (NOTAS_MAX_ITENS)",
    },
    # Google (Gmail + Calendar, 2026-12-09): mesmo molde dos gastos.
    "memoria/google_token.json": {
        "proposito": "Token OAuth do Google (Gmail readonly + "
                     "Calendar readonly/events).",
        "leitor": "agentes/zeus_google_auth.py: CofreToken.carregar; "
                  "bot _assistente_google_responder; app _zf_google_*",
        "max_bytes": 4 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente até revogar; marcar_revogado grava "
                    "marcador inerte",
    },
    "memoria/google_oauth_state.json": {
        "proposito": "State anti-CSRF da autorização OAuth (vale 10 min).",
        "leitor": "agentes/zeus_google_auth.py: _ler_state_esperado",
        "max_bytes": 1 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "sobrescrito a cada autorização; sem acúmulo",
    },
    # B1 (correção da verificação): regras aprendidas de trade.
    "memoria/regras_aprendidas.json": {
        "proposito": "Regras de trade aprendidas (condições de entrada/saída).",
        "leitor": "bot: _regras_carregar (L8544), usado em 6 call sites "
                  "+ a definição (REGRAS_B2 em L257); escritor _regras_salvar (L8576)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; descartadas há 14 dias não ressuscitam",
    },
    # M1 (correção da verificação): snapshot write-only. O verificador
    # afirmou que _persistir_bloqueios_b2 não tinha chamador — FALSO:
    # é chamada por _persistir_contadores (bot L802), que roda a cada
    # ciclo do loop (~300 s), com gate próprio de 3600 s. O leitor é
    # humano (diagnóstico "por que não entrou"), mesmo precedente de
    # monitor_erro.json.
    "memoria/bloqueios_trades.json": {
        "proposito": "Snapshot 1x/hora dos bloqueios da última hora "
                     "(o 'por que não entrou' não some no restart).",
        "leitor": "humano (diagnóstico); escritor bot: "
                  "_persistir_bloqueios_b2 (L4053), chamado por "
                  "_persistir_contadores (L802)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 3600,
        "retencao": "só o snapshot vigente (sobrescrito 1x/hora)",
    },
    # --- TRADE: o estado que o grupo precisa para decidir ---
    "memoria/estado_trade.json": {
        "proposito": "Estado do trader (posição, contadores, cooldowns).",
        "leitor": "bot: carregar_estado (L744, 1x por processo); "
                  "monitor: tick Fase B (CHAVE_ESTADO)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "permanente; nunca apagar sem backup verificado",
    },
    "memoria/historico_trades.json": {
        "proposito": "Histórico dos trades fechados (últimos 200).",
        "leitor": "bot: _hist_carregar (L8001) + supervisor/auditor; "
                  "monitor: poll Fase A (CHAVE_HISTORICO)",
        "max_bytes": 2 * 1024 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "últimos 200 trades; nunca apagar sem backup verificado",
    },
    "memoria/licoes_trades.json": {
        "proposito": "Padrões positivos/negativos dos trades (últimos 25+25).",
        "leitor": "bot: carregar_licoes_trades (L811)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "últimos 25 padrões por lado",
    },
    "memoria/estudos_mercado.json": {
        "proposito": "Memória comum do grupo (decisões, cruzamentos, "
                     "limiares, notícias, boatos, leque, desempenho).",
        "leitor": "bot: _grupo_registrar_decisao, _sentimento_varrer, "
                  "_leque_pares_cache; monitor: carregar_estudos (Fase A)",
        "max_bytes": 10 * 1024 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "estudos 180 dias, snapshots 30 dias, agregados 365 dias "
                    "(compactar em zeus_monitor_ao_vivo.py)",
    },
    "memoria/lote_atual.json": {
        "proposito": "Lote de meta em andamento (espelho do arquivo local).",
        "leitor": "bot: _lote_carregar (L7818, só se o local sumir); "
                  "app: _lote_carregar (L13861)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "só o lote vigente; zera ao bater a meta",
    },
    "memoria/alertas.json": {
        "proposito": "Alertas de preço do usuário (ativo/disparado).",
        "leitor": "agentes/zeus_alertas_preco.py: carregar_alertas; "
                  "bot: _assistente_verificar_alertas_preco (L9863, 1x/min)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "alertas disparados há 30 dias vão para o lixo (job)",
    },
    "memoria/posicoes_abertas.json": {
        "proposito": "Posições acompanhadas pelo monitor (vivo, Fase B).",
        "leitor": "monitor: _salvar_vivo / Fase B; app (painel Fase C)",
        "max_bytes": 100 * 1024,
        # M5: intervalo 0 — o throttle do monitor (SAVE_VIVO_SEG=60 +
        # imediato em eventos) já é o enforcement. O portão recusar a
        # escrita por evento atrasaria o registro do fechamento.
        "intervalo_min_seg": 0,
        "retencao": "só a posição vigente; ring de 360 amostras",
    },
    "memoria/monitor_erro.json": {
        "proposito": "Último traceback do monitor (diagnóstico).",
        "leitor": "humano (investigação); monitor: registrar_erro_fatal",
        "max_bytes": 64 * 1024,
        "intervalo_min_seg": 60,
        "retencao": "só o último erro",
    },
}

# ---------------------------------------------------------------------------
# Allowlist — padrões (um arquivo por padrão, com teto de versões).
# ---------------------------------------------------------------------------

ALLOWLIST_PADROES = [
    (re.compile(r"^memoria/fatos_backup_.+\.json$"), {
        "proposito": "Backup versionado de fatos.json antes de consolidar.",
        "leitor": "humano (restauração manual); zeus_memoria_treino.py: "
                  "consolidar_memoria (L466), backup_key (L513) — arquivo "
                  "na raiz, não em agentes/",
        "max_bytes": 2 * 1024 * 1024,
        "intervalo_min_seg": 3600,
        # D2 (unificado com a auditoria): 2 mais recentes (a v1.0 dizia 7).
        "retencao": "manter só os 2 mais recentes (job apaga o resto)",
    }),
    (re.compile(r"^memoria/estudos_mercado_arquivo_\d{4}-\d{2}\.json$"), {
        "proposito": "Arquivo mensal frio dos estudos com +180 dias.",
        "leitor": "humano (consulta histórica); escrito por compactar()",
        "max_bytes": 10 * 1024 * 1024,
        "intervalo_min_seg": 86400,
        # D2 (unificado com a auditoria): 2 mais novos (a v1.0 dizia 12 meses).
        "retencao": "manter só os 2 mais novos (job apaga o resto)",
    }),
    (re.compile(r"^dados/binance/[A-Z0-9]+_[0-9a-z]+_ultimo\.csv$"), {
        "proposito": "Último CSV de candles por símbolo/intervalo (rolante).",
        "leitor": "app.py: _zf_ler_historico_b2_trader (L9946, prefere "
                  "o _ultimo.csv)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 arquivo por símbolo/intervalo (sobrescrito)",
    }),
    # B2 (v1.2, correção da verificação v2): os 2 fallbacks de
    # zf_b2_ler_csv_candles (app.py L10512-10513: os 2 fallbacks;
    # o tuplo é L10511-10513). O leitor tenta, em
    # ordem, dados/binance/<SIM>_<ITV>_ultimo.csv, binance/<SIM>_<ITV>_
    # ultimo.csv e candles/<SIM>_<ITV>.csv — os dois últimos NÃO
    # estavam na allowlist, então blindar o funil zf_b2_get_v2 sem
    # eles quebraria o leitor. São fallback de LEITURA legado: nenhum
    # código atual ESCREVE nesses dois prefixos (o único escritor de
    # CSV é dados/binance/*_ultimo.csv, app L10317-10319) — a permissão
    # de escrita aqui é latente (nenhum caminho escreve lá) e só
    # existiria de fato se um PR futuro escrevesse nesses prefixos,
    # caso em que teria que justificar a escrita como qualquer chave
    # nova. O portão permite o download porque o leitor existe.
    (re.compile(r"^binance/[A-Z0-9]+_[0-9a-z]+_ultimo\.csv$"), {
        "proposito": "Fallback 2º do leitor de CSVs de candles "
                     "(legado, só leitura — nenhum escritor atual).",
        "leitor": "app.py: zf_b2_ler_csv_candles (L10505, 2º candidato)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 arquivo por símbolo/intervalo (sobrescrito)",
    }),
    (re.compile(r"^candles/[A-Z0-9]+_[0-9a-z]+\.csv$"), {
        "proposito": "Fallback 3º do leitor de CSVs de candles "
                     "(legado, só leitura — nenhum escritor atual).",
        "leitor": "app.py: zf_b2_ler_csv_candles (L10505, 3º candidato)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 arquivo por símbolo/intervalo (sobrescrito)",
    }),
    # D1 RESOLVIDO (decisão do Danilo, 2026-12-08 21:07 -03): MANTER
    # estudo_trade/ — as escritas futuras são permitidas. O único
    # leitor (buscar_estudos_trade_b2, bot L713) baixa só os 30 mais
    # novos; o job poda o resto. Follow-up separado: ligar o
    # aprendizado (fazer o analista consumir acerto_/erro_ e as lições
    # dos estudos — hoje ninguém os lê; ver REGRA-B2.md §9).
    (re.compile(r"^estudo_trade/.+\.json$"), {
        "proposito": "Estudos de trade por arquivo (guias de tema, "
                     "acerto/erro por fechamento, consulta de chat).",
        "leitor": "bot: buscar_estudos_trade_b2 (L713, lê só os 30 "
                  "mais novos); chamadores em L1408/L5156/L5159/L8459/L11294/L11593",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "manter só os 30 mais novos (job apaga o resto)",
    }),
    # M1 (correção da verificação): sgs_{codigo}_ultimo.json tem escrita
    # viva (app L10392-10393) e leitura explícita humana via comando
    # "ler ... do cofre" (zeus_acoes.py:420, exemplo cita sgs_432_ultimo).
    (re.compile(r"^dados/bcb/sgs_\d+_ultimo\.json$"), {
        "proposito": "Último valor da série BCB SGS (rolante, por código).",
        "leitor": "humano, via comando explícito 'ler ... do cofre' "
                  "(zeus_acoes.py:420)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 arquivo por código (sobrescrito)",
    }),
    (re.compile(r"^autonomia/trader/ultimo_[a-z0-9]+\.(json|csv)$"), {
        "proposito": "Última análise / último CSV por símbolo (rolante).",
        "leitor": "app.py: zf_modo_trader_b2 / zf_trader_rapido_b2 "
                  "(lê o último antes de analisar)",
        "max_bytes": 512 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 arquivo por símbolo (sobrescrito)",
    }),
    (re.compile(r"^cofre/.+$"), {
        "proposito": "Cofre de arquivos do usuário (comando b2_salvar:).",
        "leitor": "o próprio usuário, via app (comandos b2_listar/b2_apagar)",
        "max_bytes": 25 * 1024 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "o usuário decide; o job nunca apaga cofre/ sozinho",
    }),
    # Ledger append-only de trades (12/12, desenho do Manos issue #157,
    # Sim do Danilo): um objeto imutável por evento em
    # trades/<trade_id>/<event_id>.json. Leitor: humano/CEO (diagnóstico
    # job->ordem->fills->resultado; o bot só escreve, nunca lê de volta —
    # zero download no caminho do trade). PUT é Classe A; volume baixo
    # (poucos eventos por trade, JSON pequeno). Não colide com a denylist
    # trades/log_*.json (um nível só; aqui são dois níveis).
    (re.compile(r"^trades/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.json$"), {
        "proposito": "Ledger de trades: evento imutável por arquivo "
                     "(decisão, ACK, fills, parcial, saída, erro).",
        "leitor": "humano/CEO (diagnóstico e reconciliação); escritor "
                  "bot: _ledger_emitir via b2_salvar (best-effort)",
        "max_bytes": 256 * 1024,
        "intervalo_min_seg": 0,
        "retencao": "append-only; poda só com backup verificado (job)",
    }),
    (re.compile(r"^diagnostico/_ping\.txt$"), {
        "proposito": "Ping de diagnóstico (teste de escrita, 1 chave).",
        "leitor": "app.py: zf_diagnostico_rapido (só verifica se escreveu)",
        "max_bytes": 1024,
        "intervalo_min_seg": 0,
        "retencao": "1 chave, sobrescrita",
    }),
]

# ---------------------------------------------------------------------------
# Denylist — padrões proibidos (o motivo é a justificativa da exclusão).
# A checagem é: allowlist exata -> allowlist padrões -> denylist ->
# desconhecido (negado). A allowlist sempre vence a denylist.
# ---------------------------------------------------------------------------

DENYLIST_PADROES = [
    # A denylist NÃO inclui mais estudo_trade/ (decisão do Danilo,
    # 21:07 -03: MANTER, retenção 30 mais novos — ver allowlist acima).
    (re.compile(r"^memoria/[a-z0-9_]+_\d{10}\.json$"),
     "memoria/<slug>_<ts>.json: duplicata do estudo (mesmo conteúdo de "
     "estudo_trade/), sem leitor que nomeie a chave. Ressalva: o scan "
     "de gerar_resposta baixa os 5 mais novos de memoria/ como "
     "leitor de-facto — a E-13 troca o scan por chaves nomeadas, e só "
     "então a remoção é segura (atomicidade, ver REGRA-B2.md §6)"),
    (re.compile(r"^trades/log_\d+\.json$"),
     "trades/log_*.json: log por ação, NENHUM leitor no bot nem no app "
     "(verificado por grep na main 4117c1c1) — log vai para o log do processo"),
    (re.compile(r"^autonomia/trader/analise_[a-z0-9_]+_\d{8}(_\d{4,6})?\.md$"),
     "autonomia/trader/analise_*_<ts>.md: cópia do relatório que já foi "
     "entregue na resposta; sem leitor — manter só ultimo_<sim>.json"),
    (re.compile(r"^dados/binance/[A-Z0-9]+_[0-9a-z]+_\d{8}_\d{4}\.csv$"),
     "dados/binance/*_<ts>.csv: CSV com timestamp, duplicata do "
     "_ultimo.csv. CORREÇÃO (N2): a justificativa antiga estava errada "
     "— o {ts}.csv É baixado como 2º arquivo a cada chamada de "
     "_zf_ler_historico_b2_trader (os 2 mais novos, ordenados ao "
     "contrário); a decisão (denylist) continua correta porque o "
     "conteúdo é idêntico ao _ultimo da mesma análise"),
    (re.compile(r"^dados/graficos/.+\.svg$"),
     "dados/graficos/*.svg: gráfico regenerável a cada análise, ZERO "
     "leitores confirmados (verificação independente da regra e da "
     "auditoria: só a escrita em app.py L10354, nenhum get, nenhum "
     "embed na UI) — denylist definitiva"),
    # M1: sgs com timestamp não tem leitor (só escritas em app L10392);
    # só o _ultimo é lido (por pedido explícito).
    (re.compile(r"^dados/bcb/sgs_\d+_\d{8}_\d{4}\.json$"),
     "dados/bcb/sgs_{codigo}_{ts}.json: série com timestamp, sem leitor "
     "— manter só o _ultimo.json por código"),
    (re.compile(r"^diagnostico/.+$"),
     "diagnostico/: só _ping.txt é permitido (1 chave rolante)"),
]

# Chaves cuja exclusão é proibida sem backup verificado (o job de limpeza
# recusa apagar e o zf_b2_delete_v2 já recusa as 3 primeiras).
# M2: autonomo/diario.json SAIU (órfão — sem leitor nem escritor).
PROTEGIDAS_SEM_BACKUP = {
    "banco/zeus_chat.db",
    "memoria/historico_trades.json",
    "memoria/estado_trade.json",
    "memoria/lote_atual.json",
    "memoria/estudos_mercado.json",
    "memoria/fatos.json",
}

# TTL mínimo de leitura repetida da mesma chave, por chave (segundos).
# Nenhum processo pode ler a mesma chave mais rápido que isso — é o que
# tira o uso diário de Classe B de ~15,4 mil para ~2,4 mil. ATENÇÃO: os
# TTLs sozinhos NÃO garantem ficar abaixo do cap (o total pós-regra
# fica NO CAP ou acima) — a garantia é o orçamento (deve_degradar).
# Ver REGRA-B2.md §5.
TTL_LEITURA_SEG = {
    "memoria/estado_trade.json": 300,      # 60 s só com posição aberta
    "memoria/historico_trades.json": 900,  # só no fechamento / 1x por 15 min
    "memoria/estudos_mercado.json": 300,
    "memoria/alertas.json": 300,
    "memoria/lembretes.json": 300,
    "memoria/gastos.json": 300,
    "memoria/estoque.json": 300,
    "memoria/meta_dia.json": 300,
    "memoria/pensador.json": 300,
    "memoria/agente_equipe.json": 300,
    "memoria/autonomia_total.json": 300,
    "memoria/google_token.json": 300,
    "memoria/fatos.json": 300,
    "memoria/perfil.json": 300,
    "memoria/licoes_trades.json": 300,
    "memoria/lote_atual.json": 300,
    "memoria/posicoes_abertas.json": 60,
}
TTL_LEITURA_PADRAO_SEG = 300
TTL_LEITURA_POSICAO_ABERTA_SEG = 60

# ---------------------------------------------------------------------------
# Estado do portão (última escrita por chave, para o intervalo mínimo).
# O processo real mantém isto em memória; o teste usa resetar_estado().
# ---------------------------------------------------------------------------

_ULTIMA_ESCRITA = {}

# Item 7: memoria/licoes.json so grava pelo escritor canonico
# (uniao B2+R2 + CAS). Funis genericos sao recusados mesmo com a
# chave na allowlist de leitura; a primitiva canonica marca o
# contexto abaixo ao chamar o funil injetado.
import contextvars as _contextvars
from contextlib import contextmanager as _contextmanager

CHAVE_LICOES_CAS = "memoria/licoes.json"
_ESCRITA_CANONICA_LICOES = _contextvars.ContextVar(
    "zeus_escrita_canonica_licoes", default=False)


@_contextmanager
def escrita_canonica_licoes():
    token = _ESCRITA_CANONICA_LICOES.set(True)
    try:
        yield
    finally:
        _ESCRITA_CANONICA_LICOES.reset(token)


def escrita_canonica_licoes_ativa():
    return bool(_ESCRITA_CANONICA_LICOES.get())


def resetar_estado():
    """Limpa o estado do portão (só para testes)."""
    _ULTIMA_ESCRITA.clear()


def classificar(chave):
    """(decisão, motivo, entrada).

    decisão: "permitido" | "negado".
    entrada: o item da allowlist que permitiu (ou None).
    """
    chave = str(chave or "")
    if chave in ALLOWLIST_EXATA:
        return "permitido", "chave exata na allowlist", ALLOWLIST_EXATA[chave]
    for padrao, entrada in ALLOWLIST_PADROES:
        if padrao.match(chave):
            return "permitido", "padrão permitido: %s" % padrao.pattern, entrada
    for padrao, motivo in DENYLIST_PADROES:
        if padrao.match(chave):
            return "negado", motivo, None
    return "negado", "sem leitor nomeado (chave desconhecida na regra)", None


def pode_gravar(chave, tamanho_bytes=0, agora=None):
    """(ok, motivo). False = o portão RECUSA a escrita (logar e seguir).

    Checa, nesta ordem: allowlist, tamanho máximo, intervalo mínimo
    entre escritas da mesma chave.
    """
    import time as _time

    agora = agora if agora is not None else _time.time()
    if str(chave or "") == CHAVE_LICOES_CAS \
            and not escrita_canonica_licoes_ativa():
        return False, ("escrita generica em memoria/licoes.json "
                       "bloqueada (item 7): use o escritor canonico "
                       "uniao B2+R2 + CAS")
    decisao, motivo, entrada = classificar(chave)
    if decisao != "permitido":
        return False, motivo
    teto = entrada.get("max_bytes")
    if teto is not None and tamanho_bytes and tamanho_bytes > teto:
        return False, ("tamanho %d bytes acima do teto de %d bytes para %s"
                       % (tamanho_bytes, teto, chave))
    intervalo = entrada.get("intervalo_min_seg") or 0
    if intervalo > 0:
        ultima = _ULTIMA_ESCRITA.get(chave)
        if ultima is not None and agora - ultima < intervalo:
            return False, ("escrita há %.0f s; intervalo mínimo é %d s para %s"
                           % (agora - ultima, intervalo, chave))
    _ULTIMA_ESCRITA[chave] = agora
    return True, "permitido (%s)" % motivo


def pode_baixar(chave):
    """(ok, motivo). Portão de LEITURA (B2, refinamento do Danilo).

    True só se a chave está na allowlist — a MESMA allowlist da
    escrita. TTL NÃO é allowlist: ``ttl_leitura`` limita a frequência,
    nunca autoriza baixar lixo. False = o download é recusado ANTES
    de qualquer chamada de rede (logar e devolver None / erro de
    leitura, conforme o contrato do chamador).

    Não registra estado nem consulta TTL: a decisão é só "a chave tem
    leitor nomeado?". O cache com TTL é responsabilidade do chamador
    (E-08/E-09/E-10/E-10b/E-10c).
    """
    decisao, motivo, _entrada = classificar(chave)
    if decisao != "permitido":
        return False, ("download recusado: %s" % motivo)
    return True, "download permitido (%s)" % motivo


def ttl_leitura(chave, posicao_aberta=False):
    """TTL mínimo (segundos) entre duas leituras da mesma chave.

    M4: a exceção de 60 s com posição aberta agora é um parâmetro
    explícito — ``ttl_leitura("memoria/estado_trade.json")`` (sem
    posição) devolve 300; com ``posicao_aberta=True`` devolve 60.
    """
    chave = str(chave or "")
    if chave == "memoria/estado_trade.json" and posicao_aberta:
        return TTL_LEITURA_POSICAO_ABERTA_SEG
    return TTL_LEITURA_SEG.get(chave, TTL_LEITURA_PADRAO_SEG)


def pode_apagar(chave, backup_verificado=False):
    """(ok, motivo). Exclusão de chave protegida exige backup verificado."""
    chave = str(chave or "")
    if chave in PROTEGIDAS_SEM_BACKUP and not backup_verificado:
        return False, ("chave protegida %s: exclusão só com backup verificado"
                       % chave)
    decisao, motivo, _ = classificar(chave)
    if decisao == "permitido" and chave.startswith("cofre/"):
        return False, "cofre/: o job nunca apaga arquivo do usuário sozinho"
    return True, "exclusão permitida pela regra (%s)" % motivo


def deve_degradar(processo, usados_hoje):
    """True quando o processo estourou sua fatia do orçamento diário.

    Degradar = subir os TTLs para o máximo e pular leituras não
    essenciais até o reset das 21:00 (00:00 GMT).
    """
    teto = ORCAMENTO_CLASSE_B_DIA.get(processo)
    if teto is None:
        return True
    return usados_hoje >= teto


def orcamento_total():
    """Soma das fatias — tem que ser <= CAP_CLASSE_B_DIA (2.500)."""
    return sum(ORCAMENTO_CLASSE_B_DIA.values())


# ---------------------------------------------------------------------------
# Orçamento diário — contador em memória por processo (E-20).
#
# Cada processo carrega a sua própria cópia deste módulo (um
# interpretador por processo), por isso o estado em memória É por
# processo: bot, app, monitor e rotina têm contadores independentes,
# e os módulos do mesmo processo (ex.: bot + zeus_alertas_preco)
# partilham o mesmo contador, porque partilham o mesmo módulo.
#
# O dia do orçamento é a data UTC: vira às 00:00 GMT = 21:00 Brasília.
# Quando a data muda, o contador recomeça do zero. PUT é Classe A
# (grátis) e não conta; cada GET/HEAD real conta 1.
# ---------------------------------------------------------------------------

_ORCAMENTO_ESTADO = {}


def _orcamento_arquivo(processo):
    """Arquivo do contador persistido do processo (1 JSON por processo). Diretorio via env
    B2_ORCAMENTO_DIR; padrao <repo>/orcamento_b2 (irmao de agentes/); fallback /tmp.
    Nunca levanta; devolve None se nao der para resolver."""
    try:
        import os as _os
        import re as _re
        import tempfile as _tf
        base = _os.environ.get("B2_ORCAMENTO_DIR")
        if not base:
            try:
                base = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                     "orcamento_b2")
            except Exception:
                base = _os.path.join(_tf.gettempdir(), "zeus_orcamento_b2")
        try:
            _os.makedirs(base, exist_ok=True)
        except Exception:
            base = _os.path.join(_tf.gettempdir(), "zeus_orcamento_b2")
            _os.makedirs(base, exist_ok=True)
        seguro = _re.sub(r"[^A-Za-z0-9_.-]+", "_", str(processo))
        return _os.path.join(base, "orcamento_b2_%s.json" % seguro)
    except Exception:
        return None


def _orcamento_carregar(processo):
    """Carrega o contador do disco (sobrevive ao restart) para a memoria, se o dia for o mesmo.
    Chamado com preguica: so quando a memoria nao tem o dia atual. Nunca levanta."""
    try:
        import json as _json
        import os as _os
        hoje = _orcamento_hoje_utc()
        est = _ORCAMENTO_ESTADO.get(processo)
        if est is not None and est.get("data") == hoje:
            return
        caminho = _orcamento_arquivo(processo)
        if not caminho or not _os.path.exists(caminho):
            return
        with open(caminho, "r", encoding="utf-8") as f:
            dados = _json.load(f)
        if isinstance(dados, dict) and dados.get("data") == hoje:
            _ORCAMENTO_ESTADO[processo] = {
                "data": hoje,
                "leituras": int(dados.get("leituras") or 0),
                "aviso": bool(dados.get("aviso")),
            }
    except Exception:
        pass


def _orcamento_salvar(processo):
    """Persiste o contador do dia em disco (atomico tmp+replace). Nunca levanta."""
    try:
        import json as _json
        import os as _os
        est = _ORCAMENTO_ESTADO.get(processo)
        if not est:
            return
        caminho = _orcamento_arquivo(processo)
        if not caminho:
            return
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            _json.dump({"data": est.get("data"), "leituras": int(est.get("leituras") or 0),
                        "aviso": bool(est.get("aviso"))}, f)
        _os.replace(tmp, caminho)
    except Exception:
        pass


def _orcamento_hoje_utc():
    """Data UTC atual (AAAA-MM-DD) — o dia vira às 21:00 -03."""
    import time as _time
    return _time.strftime("%Y-%m-%d", _time.gmtime())


def orcamento_registrar_leitura(processo, log_fn=None):
    """Regista 1 leitura (GET/HEAD) do processo. Devolve True quando o
    processo já estourou a fatia (degradado).

    Quando a degradação começa (o contador bate a fatia), loga 1x a
    linha exata "[B2-Regra] Orçamento diário atingido (<processo>);
    degradando leituras até 21:00." via log_fn, se fornecida. As
    chamadas seguintes não repetem o log (1x/dia por processo).
    """
    hoje = _orcamento_hoje_utc()
    _orcamento_carregar(processo)  # P0.3: o contador sobrevive ao restart (disco)
    est = _ORCAMENTO_ESTADO.get(processo)
    if est is None or est.get("data") != hoje:
        est = {"data": hoje, "leituras": 0, "aviso": False}
        _ORCAMENTO_ESTADO[processo] = est
    est["leituras"] += 1
    _orcamento_salvar(processo)  # P0.3: persiste a cada leitura
    degradado = deve_degradar(processo, est["leituras"])
    if degradado and not est["aviso"]:
        est["aviso"] = True
        if log_fn is not None:
            try:
                log_fn("[B2-Regra] Orçamento diário atingido (%s); "
                       "degradando leituras até 21:00." % processo)
            except Exception:
                pass
    return degradado


def orcamento_degradado(processo):
    """True se o processo já estourou a fatia hoje (o dia vira às 21:00 -03)."""
    _orcamento_carregar(processo)  # P0.3: o contador sobrevive ao restart (disco)
    est = _ORCAMENTO_ESTADO.get(processo)
    if est is None or est.get("data") != _orcamento_hoje_utc():
        return False
    return deve_degradar(processo, est["leituras"])


def orcamento_log_degradacao(processo, log_fn):
    """Garante a linha de degradação 1x/dia quando já degradado.

    Usada pelos caminhos que não passam pelo registrador (o pulo de
    leitura do bot, os TTLs): se o contador já está na fatia mas a
    linha ainda não foi emitida hoje (ex.: o contador foi atingido
    antes de um restart), emite agora. Devolve True se logou.
    """
    if log_fn is None:
        return False
    _orcamento_carregar(processo)  # P0.3: o contador sobrevive ao restart (disco)
    est = _ORCAMENTO_ESTADO.get(processo)
    if est is None or est.get("data") != _orcamento_hoje_utc():
        return False
    if not deve_degradar(processo, est["leituras"]) or est.get("aviso"):
        return False
    est["aviso"] = True
    try:
        log_fn("[B2-Regra] Orçamento diário atingido (%s); "
               "degradando leituras até 21:00." % processo)
    except Exception:
        return False
    return True


def orcamento_ttl(processo, chave, posicao_aberta=False):
    """TTL de leitura com degradação (E-20): 900 s quando degradado,
    senão o ttl_leitura normal da chave."""
    if orcamento_degradado(processo):
        return 900
    return ttl_leitura(chave, posicao_aberta=posicao_aberta)


def orcamento_contagem(processo):
    """Quantas leituras o processo já registou hoje (0 se nenhuma)."""
    _orcamento_carregar(processo)  # P0.3: o contador sobrevive ao restart (disco)
    est = _ORCAMENTO_ESTADO.get(processo)
    if est is None or est.get("data") != _orcamento_hoje_utc():
        return 0
    return int(est.get("leituras") or 0)


def orcamento_resetar():
    """Limpa o estado do orçamento (só para testes) — memoria e disco."""
    _ORCAMENTO_ESTADO.clear()
    try:
        import glob as _glob
        import os as _os
        caminho = _orcamento_arquivo("x")
        if caminho:
            for arq in _glob.glob(_os.path.join(_os.path.dirname(caminho), "orcamento_b2_*.json")):
                try:
                    _os.remove(arq)
                except Exception:
                    pass
    except Exception:
        pass
