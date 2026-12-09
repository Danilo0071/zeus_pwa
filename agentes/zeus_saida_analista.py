"""zeus_saida_analista — saídas analisadas pelo analista (grupo decide, 2ª parte).

A escada e os stops FICAM COMO ESTRUTURA, mas a saída deixa de ser automática
e passa a ser uma DECISÃO ANALISADA do grupo, com o analista como responsável
(``agentes/GRUPO_DECIDE.md`` §7.1):

1. O GATILHO continua existindo — degrau da escada (BE/step), stop, timeout
   (240 min sem degrau), QUICK_TP, STOP_LOSS — tudo em ``vigiar_posicao_rapida``
   (tick de 3 s). O gatilho NÃO executa a saída direto: ele CONVOCA o analista.
2. O analista é consultado com o contexto atual — gráfico, sentimento/boatos,
   observador (o que o monitor ao vivo está vendo) — e decide: SAIR COMO
   PLANEJADO ou SEGURAR (com novo alvo/stop decidido pelo grupo e registrado).
3. Decisão e motivo ficam REGISTRADOS na memória comum (``decisoes_grupo``,
   ``tipo: "saida"``, com as contribuições por agente).
4. LIMITES DUROS continuam: teto de perda por trade (3,747 USDT) e kill-switch
   (−2%) NUNCA são ultrapassados — segurar nunca além do teto de perda.
5. FAIL-SAFE: se a análise falhar (LLM indisponível, erro, sem resposta no
   tempo), A SAÍDA EXECUTA COMO PLANEJADO — sai, não segura. (Na entrada o
   fail-safe é o inverso: sem grupo, sem entrada.)

Este módulo é PURO e testável sozinho: só usa a biblioteca padrão, não importa
nada do bot, não lê B2 nem rede. Tudo o que vem de fora entra por parâmetro
(``fn_llm``, ``linha_sentimento``, ``linha_observador``, ``estado_sim``).
O bot só faz o gancho fino (ver ``EDIT-PLAN.md``): importa o módulo, monta o
contexto a partir de ``_info_vigia``/estado e chama estas funções.

CADÊNCIA (obrigatório — o tick é de 3 s e o LLM gratuito não aguenta uma
chamada por tick):

* no máximo 1 consulta por gatilho/evento (mesmo ``codigo`` + mesmo degrau);
* SEGURAR vale por ``SAIDA_SEGURAR_VALIDADE_SEG`` (900 s) e expira antes se
  o degrau mudar, o pnl bater no novo stop ou no novo alvo;
* mínimo de ``SAIDA_CONSULTA_MIN_INTERVALO_SEG`` (60 s) entre duas consultas
  ao LLM para o mesmo símbolo;
* STOP_LOSS e o teto duro de perda NUNCA consultam: saem na hora.

O estado da decisão de SEGURAR vive no estado do bot (``memoria/estado_trade.json``,
via ``_salvar_pos`` — sobrevive a restart) com as chaves ``saida_*`` abaixo,
sempre no recorte de UM símbolo (o bot resolve o sufixo ``@SIMBOLO`` com
``_k`` antes de passar o dicionário para cá: as funções recebem ``estado_sim``,
um dict já com as chaves base, sem sufixo).
"""

import json
import time
from datetime import datetime, timedelta, timezone

VERSAO = "1.1.0"

# Chave do arquivo vivo do monitor ao vivo (Fase B) no B2.
GRUPO_SAIDA_VIVO_B2 = "memoria/posicoes_abertas.json"

# Gatilhos que CONVOCAM o analista. STOP_LOSS não está aqui de propósito:
# stop tocado (ou teto duro atingido) sai na hora, sem consulta (§7.1 item 4).
CODIGOS_CONSULTAVEIS = ("STEP_TRAILING_TP", "BREAKEVEN_STOP", "TIMEOUT", "QUICK_TP")
CODIGO_STOP_DURO = "STOP_LOSS"

# Cadência do LLM (ver docstring do módulo).
SAIDA_CONSULTA_MIN_INTERVALO_SEG = 60    # mínimo entre 2 consultas p/ o mesmo símbolo
SAIDA_SEGURAR_VALIDADE_SEG = 900         # SEGURAR vale 15 min (ou até mudar a condição)
SAIDA_CONSULTA_STALE_SEG = 120           # consulta "em andamento" mais velha que isso é órfã
SAIDA_SEGURAR_MARGEM_USDT = 0.05         # novo stop/alvo precisa distar ao menos isso do pnl atual
MONITOR_VIVO_FRESCO_SEG = 300            # amostra do monitor vale se chegou há < 5 min

# Chaves de estado (base, sem sufixo @SIMBOLO — o bot resolve com _k).
CHAVE_CONSULTA_TS = "saida_ultima_consulta_ts"
CHAVE_CONSULTA_EM_ANDAMENTO_TS = "saida_consulta_ts"
CHAVE_SEGURAR_ATE = "saida_segurar_ate"
CHAVE_SEGURAR_CODIGO = "saida_segurar_codigo"
CHAVE_SEGURAR_DEGRAU = "saida_segurar_degrau"
CHAVE_SEGURAR_ALVO = "saida_segurar_alvo_usdt"
CHAVE_SEGURAR_STOP = "saida_segurar_stop_usdt"
CHAVE_SEGURAR_MOTIVO = "saida_segurar_motivo"
CHAVE_SEGURAR_TS = "saida_segurar_ts"

CHAVES_SAIDA_ESTADO = (
    CHAVE_CONSULTA_TS, CHAVE_CONSULTA_EM_ANDAMENTO_TS, CHAVE_SEGURAR_ATE,
    CHAVE_SEGURAR_CODIGO, CHAVE_SEGURAR_DEGRAU, CHAVE_SEGURAR_ALVO,
    CHAVE_SEGURAR_STOP, CHAVE_SEGURAR_MOTIVO, CHAVE_SEGURAR_TS,
)


def _agora_ts(agora=None):
    return float(agora) if agora is not None else time.time()


def _ts_brasilia(agora=None):
    return datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M:%S-03:00")


def _num(valor, padrao=None):
    try:
        if valor is None:
            return padrao
        return float(valor)
    except (TypeError, ValueError):
        return padrao


def _extrair_json(texto):
    """Extrai um objeto JSON mesmo com ```json ... ``` ou texto em volta.

    Espelho de ``extrair_json`` do bot (mesma lógica), para o módulo não
    depender do bot.
    """
    if not texto or not isinstance(texto, str):
        return None
    try:
        obj = json.loads(texto)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    try:
        ini, fim = texto.find("{"), texto.rfind("}")
        if ini != -1 and fim > ini:
            obj = json.loads(texto[ini:fim + 1])
            return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Teto duro e validação de SEGURAR
# ---------------------------------------------------------------------------

def teto_perda_usdt(qtd, entrada, max_perda_notional_pct):
    """Teto de perda por trade em USDT: 0,80% do notional (3,747 USDT).

    ``max_perda_notional_pct`` é o ``MAX_PERDA_NOTIONAL_PCT`` do bot (0 desliga
    o teto — neste caso devolve infinito e nada limita por aqui, como no bot).
    """
    try:
        qtd, entrada = abs(float(qtd)), float(entrada)
        pct = float(max_perda_notional_pct)
    except (TypeError, ValueError):
        return float("inf")
    if not pct:
        return float("inf")
    return qtd * entrada * pct / 100.0


def validar_segurar(novo_alvo_usdt, novo_stop_usdt, pnl_liquido, teto_perda):
    """SEGURAR só vale com novo alvo/stop registrado E dentro do teto duro.

    Regras (qualquer violação → SEGURAR inválido → SAIR como planejado):

    * ao menos um dos dois (alvo ou stop) precisa existir;
    * novo stop: ``-teto <= stop <= pnl - 0,05`` (nunca abaixo do teto de
      perda; precisa estar abaixo do pnl atual, senão dispara no ato);
    * novo alvo: ``alvo > pnl + 0,05`` (acima do pnl atual) e, se há stop,
      ``alvo > stop``.
    """
    alvo = _num(novo_alvo_usdt)
    stop = _num(novo_stop_usdt)
    pnl = _num(pnl_liquido, 0.0)
    teto = _num(teto_perda, float("inf"))
    if alvo is None and stop is None:
        return False, "SEGURAR sem novo alvo nem novo stop: nada registrado, sai como planejado."
    if stop is not None:
        if stop < -teto:
            return False, "novo stop %.2f USDT abaixo do teto duro de perda (-%.2f USDT)." % (stop, teto)
        if stop > pnl - SAIDA_SEGURAR_MARGEM_USDT:
            return False, "novo stop %.2f USDT acima do pnl atual (%.2f USDT): dispararia no ato." % (stop, pnl)
    if alvo is not None:
        if alvo <= pnl + SAIDA_SEGURAR_MARGEM_USDT:
            return False, "novo alvo %.2f USDT abaixo do pnl atual (%.2f USDT): já atingido." % (alvo, pnl)
        if stop is not None and alvo <= stop:
            return False, "novo alvo %.2f USDT abaixo do novo stop %.2f USDT." % (alvo, stop)
    return True, "SEGURAR válido."


def decidir_mover_stop_segurar(pct_atual, pct_novo, passo_min_pct=0.01):
    """(acao, motivo). Para que lado o stop da exchange anda no SEGURAR.

    Pura (sem B2/rede): ``pct`` é o nível do stop em % sobre a entrada
    (ver ``_pct_stop_liquido`` do bot). Pct maior = stop mais perto do
    mark — mais apertado — para LONG e SHORT; pct menor = mais folga.
    QUEM decide o que é melhor é o grupo (analista + veto do risco);
    aqui só há geometria, com histerese de um passo mínimo (o
    ``STOP_MOVE_STEP_PCT`` do bot) para não reemitir ordem a cada tick.
    """
    try:
        atual = float(pct_atual)
        novo = float(pct_novo)
        passo = float(passo_min_pct)
    except (TypeError, ValueError):
        return "manter", "stop atual ou novo inválido; stop antigo mantido."
    if novo >= atual + passo:
        return "subir", "novo stop %+.4f%% acima do atual (%+.4f%%): aperta a proteção." % (novo, atual)
    if novo <= atual - passo:
        return "descer", "novo stop %+.4f%% abaixo do atual (%+.4f%%): dá mais folga ao trade." % (novo, atual)
    return "manter", "diferença menor que o passo mínimo (%.4f%%); stop antigo mantido." % passo


# ---------------------------------------------------------------------------
# Cache da decisão de SEGURAR (no estado do bot, por símbolo)
# ---------------------------------------------------------------------------

def segurar_ativo(estado_sim, codigo, degrau, pnl_liquido, agora=None):
    """(ativo, info). SEGURAR vale enquanto não expirar nem mudar a condição.

    Expira antes do prazo se: o degrau mudou, o pnl bateu no novo stop
    (sai — o stop de SEGURAR foi atingido) ou no novo alvo (re-consulta:
    o alvo do analista foi atingido e a escada provavelmente armou outro
    degrau). ``info`` traz o motivo da expiração (ou None se ativo).
    """
    agora = _agora_ts(agora)
    ate = _num((estado_sim or {}).get(CHAVE_SEGURAR_ATE))
    if ate is None or agora >= ate:
        return False, {"motivo": "sem SEGURAR ativo (ou prazo vencido)."}
    if (estado_sim or {}).get(CHAVE_SEGURAR_CODIGO) != codigo:
        return False, {"motivo": "código do gatilho mudou desde o SEGURAR."}
    try:
        degrau_cache = int((estado_sim or {}).get(CHAVE_SEGURAR_DEGRAU))
    except (TypeError, ValueError):
        degrau_cache = None
    if degrau_cache is not None and degrau_cache != int(degrau or 0):
        return False, {"motivo": "degrau mudou desde o SEGURAR."}
    pnl = _num(pnl_liquido, 0.0)
    stop = _num((estado_sim or {}).get(CHAVE_SEGURAR_STOP))
    if stop is not None and pnl <= stop:
        return False, {"motivo": "pnl atingiu o novo stop do SEGURAR (%.2f USDT)." % stop}
    alvo = _num((estado_sim or {}).get(CHAVE_SEGURAR_ALVO))
    if alvo is not None and pnl >= alvo:
        return False, {"motivo": "pnl atingiu o novo alvo do SEGURAR (%.2f USDT)." % alvo}
    return True, {
        "motivo": (estado_sim or {}).get(CHAVE_SEGURAR_MOTIVO) or "",
        "valido_ate_epoch": int(ate),
        "novo_alvo_usdt": alvo,
        "novo_stop_usdt": stop,
    }


def campos_segurar(decisao, codigo, degrau, agora=None):
    """Campos de estado a persistir quando o analista decide SEGURAR."""
    agora = _agora_ts(agora)
    return {
        CHAVE_SEGURAR_ATE: agora + SAIDA_SEGURAR_VALIDADE_SEG,
        CHAVE_SEGURAR_CODIGO: codigo,
        CHAVE_SEGURAR_DEGRAU: int(degrau or 0),
        CHAVE_SEGURAR_ALVO: decisao.get("novo_alvo_usdt"),
        CHAVE_SEGURAR_STOP: decisao.get("novo_stop_usdt"),
        CHAVE_SEGURAR_MOTIVO: str(decisao.get("motivo") or "")[:200],
        CHAVE_SEGURAR_TS: int(agora),
        CHAVE_CONSULTA_TS: int(agora),
    }


def campos_limpar_segurar():
    """Campos de estado a zerar quando a posição fecha (qualquer via)."""
    return {chave: None for chave in CHAVES_SAIDA_ESTADO}


def deve_consultar(codigo, pnl_liquido, stop_liquido, teto_perda, estado_sim,
                   degrau=0, agora=None):
    """Portão central: (consultar?, motivo). Nunca levanta.

    Não consulta quando: sem gatilho; STOP_LOSS ou teto duro (sai na hora);
    SEGURAR ativo cobrindo este evento; consulta em andamento (órfã após
    ``SAIDA_CONSULTA_STALE_SEG``); última consulta há menos de 60 s.
    """
    agora = _agora_ts(agora)
    if not codigo:
        return False, "sem gatilho de saída."
    if codigo == CODIGO_STOP_DURO:
        return False, "STOP_LOSS: stop tocado, sai na hora sem consulta."
    pnl = _num(pnl_liquido, 0.0)
    teto = _num(teto_perda, float("inf"))
    if pnl <= -teto:
        return False, "teto duro de perda atingido (%.2f USDT), sai na hora sem consulta." % (-teto)
    if codigo not in CODIGOS_CONSULTAVEIS:
        return False, "gatilho %s não convoca o analista." % codigo
    em_andamento = _num((estado_sim or {}).get(CHAVE_CONSULTA_EM_ANDAMENTO_TS))
    if em_andamento is not None and agora - em_andamento < SAIDA_CONSULTA_STALE_SEG:
        return False, "consulta ao analista já em andamento."
    ativo, _info = segurar_ativo(estado_sim, codigo, degrau, pnl, agora)
    if ativo:
        return False, "SEGURAR ativo para este gatilho (válido até %s)." % _info.get("valido_ate_epoch")
    ultima = _num((estado_sim or {}).get(CHAVE_CONSULTA_TS))
    if ultima is not None and agora - ultima < SAIDA_CONSULTA_MIN_INTERVALO_SEG:
        return False, "última consulta há %.0f s; mínimo de %d s entre consultas." % (
            agora - ultima, SAIDA_CONSULTA_MIN_INTERVALO_SEG)
    return True, "consultar o analista."


# ---------------------------------------------------------------------------
# Observador: o que o monitor ao vivo está vendo (posicoes_abertas.json)
# ---------------------------------------------------------------------------

def linha_observador_vivo(vivo, simbolo, agora=None):
    """Uma linha p/ o prompt com o que o monitor ao vivo viu (ou a ausência).

    ``vivo`` é o conteúdo de ``memoria/posicoes_abertas.json`` (ou None quando
    o B2 falhou / o monitor está parado). A consulta NUNCA depende dele:
    sem vivo, a linha diz isso e o analista decide só com os dados do bot.
    """
    agora = _agora_ts(agora)
    prefixo = "Observador (monitor ao vivo): "
    if not isinstance(vivo, dict):
        return prefixo + "sem leitura de posicoes_abertas.json neste ciclo — decidir só com os dados do bot."
    posicoes = vivo.get("posicoes") or []
    reg = None
    for p in posicoes:
        if isinstance(p, dict) and str(p.get("simbolo") or "").upper() == str(simbolo).upper():
            reg = p
            break
    if reg is None:
        return prefixo + "sem posição %s no arquivo vivo — decidir só com os dados do bot." % simbolo
    amostras = reg.get("amostras") or []
    ultima_ts = None
    for campo in ("ultima_amostra_com_preco_ts", "ultima_amostra_ts"):
        try:
            ultima_ts = datetime.fromisoformat(str(reg.get(campo)).replace("Z", "+00:00")).timestamp()
            break
        except Exception:
            continue
    if ultima_ts is None and amostras:
        try:
            ultima_ts = datetime.fromisoformat(str(amostras[-1].get("ts")).replace("Z", "+00:00")).timestamp()
        except Exception:
            ultima_ts = None
    if ultima_ts is not None and agora - ultima_ts > MONITOR_VIVO_FRESCO_SEG:
        return prefixo + "amostra de %s desatualizada (última há %d min) — decidir só com os dados do bot." % (
            simbolo, int((agora - ultima_ts) // 60))
    pnl_pct = reg.get("pnl_pct")
    eventos = [e for e in (reg.get("eventos") or []) if isinstance(e, dict)][-2:]
    ev_txt = ", ".join("%s: %s" % (e.get("tipo"), str(e.get("detalhe") or "")[:60]) for e in eventos)
    return prefixo + "%s %s: pnl %s%% ao vivo, degrau %s, BE %s, %d amostra(s)%s." % (
        simbolo, reg.get("lado") or "?",
        ("%.2f" % float(pnl_pct)) if _num(pnl_pct) is not None else "n/d",
        reg.get("degrau", 0),
        "armado" if reg.get("be_armado") else "não armado",
        len(amostras),
        ("; eventos: " + ev_txt) if ev_txt else "")


# ---------------------------------------------------------------------------
# Prompt e consulta ao analista
# ---------------------------------------------------------------------------

def montar_prompt_saida(ctx, linha_sentimento="", linha_observador=""):
    """Prompt JSON da consulta de saída (mesmo padrão do prompt de entrada)."""
    ctx = ctx or {}
    be_txt = "armada" if ctx.get("be_armado") else "não armada"
    parcial_txt = "sim (50% já realizados no degrau 1)" if ctx.get("parcial_50_feita") else "não"
    return (
        "Você é o Zeus Trader (analista do grupo) operando na Binance Futures Demo. "
        "Uma posição aberta atingiu um gatilho de saída da escada. Decida com o grupo: "
        "SAIR COMO PLANEJADO ou SEGURAR.\n"
        "Gatilho: %(codigo)s — %(motivo_planejado)s\n"
        "Posição: %(lado)s %(simbolo)s | entrada %(entrada).4f | mark %(mark).4f | "
        "tempo em posição %(tempo_min).0f min | pico de pnl líquido %(pico_pnl)+.2f USDT\n"
        "Agora: pnl líquido %(pnl_liquido)+.2f USDT (não realizado %(pnl_nr)+.2f; "
        "taxa entrada %(taxa_entrada).4f; taxa saída est. %(taxa_saida_est).4f; funding %(funding)+.4f) | "
        "degrau %(degrau)d | stop líquido %(stop_liquido)+.2f USDT | trava de empate %(be)s | parcial 50%% %(parcial)s\n"
        "Limite duro: teto de perda por trade %(teto_perda).2f USDT — SEGURAR nunca pode propor "
        "stop abaixo de -%(teto_perda).2f USDT. O stop duro nunca é adiado.\n"
        "%(linha_sentimento)s"
        "%(linha_observador)s"
        "Analise o risco da saída: talvez sair agora seja cedo demais e perca lucro — "
        "compensa segurar mais ou manter a saída como está? Se SEGURAR, proponha NOVO ALVO "
        "e/ou NOVO STOP em USDT líquidos (o stop precisa ficar abaixo do pnl atual e nunca "
        "abaixo do teto de perda; o alvo precisa ficar acima do pnl atual).\n"
        "Responda APENAS um JSON válido com: "
        "{\"acao\": \"SAIR\"|\"SEGURAR\", \"motivo\": \"texto curto em português\", "
        "\"novo_alvo_usdt\": número ou null, \"novo_stop_usdt\": número ou null}"
        % {
            "codigo": ctx.get("codigo") or "?",
            "motivo_planejado": str(ctx.get("motivo_planejado") or "")[:200],
            "lado": ctx.get("lado") or "?",
            "simbolo": ctx.get("simbolo") or "?",
            "entrada": _num(ctx.get("entrada"), 0.0),
            "mark": _num(ctx.get("mark"), 0.0),
            "tempo_min": _num(ctx.get("tempo_min"), 0.0),
            "pico_pnl": _num(ctx.get("pico_pnl"), 0.0),
            "pnl_liquido": _num(ctx.get("pnl_liquido"), 0.0),
            "pnl_nr": _num(ctx.get("pnl_nr"), 0.0),
            "taxa_entrada": _num(ctx.get("taxa_entrada"), 0.0),
            "taxa_saida_est": _num(ctx.get("taxa_saida_est"), 0.0),
            "funding": _num(ctx.get("funding"), 0.0),
            "degrau": int(ctx.get("degrau") or 0),
            "stop_liquido": _num(ctx.get("stop_liquido"), 0.0),
            "be": be_txt,
            "parcial": parcial_txt,
            "teto_perda": _num(ctx.get("teto_perda_usdt"), 0.0),
            "linha_sentimento": (str(linha_sentimento) + "\n") if linha_sentimento else "",
            "linha_observador": (str(linha_observador) + "\n") if linha_observador else "",
        }
    )


def extrair_decisao_saida(texto):
    """Normaliza a resposta do LLM p/ a decisão de saída (ou None se inválida).

    Aceita só ``acao`` SAIR ou SEGURAR. O fallback de ``chamar_ia`` em
    json_mode devolve ``{"acao": "WAIT", ...}`` quando nenhum LLM responde —
    WAIT NÃO é uma decisão de saída: cai em None e o fail-safe sai.
    """
    obj = _extrair_json(texto)
    if not isinstance(obj, dict):
        return None
    acao = str(obj.get("acao") or "").upper().strip()
    if acao not in ("SAIR", "SEGURAR"):
        return None
    return {
        "acao": acao,
        "motivo": str(obj.get("motivo") or "")[:200],
        "novo_alvo_usdt": _num(obj.get("novo_alvo_usdt")),
        "novo_stop_usdt": _num(obj.get("novo_stop_usdt")),
    }


def consultar_saida_analista(ctx, fn_llm, linha_sentimento="", linha_observador="",
                             agora=None):
    """Consulta o analista e devolve a decisão. NUNCA levanta.

    Fail-safe (§7.1 item 5): LLM indisponível, erro, timeout, JSON inválido,
    ação inválida ou SEGURAR inválido → ``{"acao": "SAIR", "fail_safe": True}``
    — a saída executa como planejado, nunca segura sem análise válida.
    """
    agora = _agora_ts(agora)
    ctx = ctx or {}
    base = {"codigo": ctx.get("codigo"), "simbolo": ctx.get("simbolo"),
            "lado": ctx.get("lado"), "ts_epoch": int(agora),
            "motivo_planejado": ctx.get("motivo_planejado")}
    try:
        prompt = montar_prompt_saida(ctx, linha_sentimento, linha_observador)
        resposta = fn_llm(prompt) if callable(fn_llm) else None
        dec = extrair_decisao_saida(resposta)
        if dec is None:
            base.update({"acao": "SAIR", "motivo": "fail-safe: analista sem resposta válida; sai como planejado.",
                         "novo_alvo_usdt": None, "novo_stop_usdt": None,
                         "fail_safe": True, "fonte": "fail-safe"})
            return base
        if dec["acao"] == "SEGURAR":
            ok, motivo_val = validar_segurar(
                dec.get("novo_alvo_usdt"), dec.get("novo_stop_usdt"),
                ctx.get("pnl_liquido"), ctx.get("teto_perda_usdt"))
            if not ok:
                base.update({"acao": "SAIR",
                             "motivo": "fail-safe: SEGURAR inválido (%s) sai como planejado." % motivo_val,
                             "novo_alvo_usdt": None, "novo_stop_usdt": None,
                             "fail_safe": True, "fonte": "fail-safe"})
                return base
        base.update({"acao": dec["acao"],
                     "motivo": dec.get("motivo") or ("sair como planejado." if dec["acao"] == "SAIR" else "segurar."),
                     "novo_alvo_usdt": dec.get("novo_alvo_usdt"),
                     "novo_stop_usdt": dec.get("novo_stop_usdt"),
                     "fail_safe": False, "fonte": "llm"})
        return base
    except Exception as e:
        base.update({"acao": "SAIR",
                     "motivo": "fail-safe: falha na consulta ao analista (%s); sai como planejado." % e,
                     "novo_alvo_usdt": None, "novo_stop_usdt": None,
                     "fail_safe": True, "fonte": "fail-safe"})
        return base


def saida_por_pnl_valida(pnl_liquido, stop_liquido, teto_perda):
    """Re-checagem após a consulta: a saída por pnl/stop ainda vale?

    O preço pode ter se recuperado durante a consulta ao LLM — neste caso
    NÃO se executa a saída: o próximo tick reavalia. Vale se o pnl voltou
    a ficar abaixo do stop (qualquer stop) ou do teto duro. TIMEOUT não
    passa por aqui (o bot re-checa degrau 0 + tempo decorrido).
    """
    pnl = _num(pnl_liquido, 0.0)
    stop = _num(stop_liquido, 0.0)
    teto = _num(teto_perda, float("inf"))
    return pnl <= stop or pnl <= -teto


# ---------------------------------------------------------------------------
# Contribuições por agente e registro na memória comum
# ---------------------------------------------------------------------------

def traduzir_voto_sentimento_saida(voto_entrada):
    """Sentimento na saída: 'a favor' da posição = segurar; 'contra' = sair.

    Reaproveita ``_grupo_sentimento_contribuicao`` do bot (que já mapeia o
    delta contra o lado da posição) e traduz o voto p/ o vocabulário de saída.
    """
    return {"a favor": "segurar", "contra": "sair", "neutro": "neutro",
            "abstencao": "abstencao"}.get(voto_entrada, "abstencao")


def contribuicao_analista_saida(ctx, decisao):
    """Contribuição do analista: a decisão dele (SAIR ou SEGURAR) + motivo."""
    dec = decisao or {}
    acao = str(dec.get("acao") or "SAIR").upper()
    voto = "segurar" if acao == "SEGURAR" else "sair"
    motivo = str(dec.get("motivo") or "")[:200]
    if dec.get("fail_safe"):
        motivo = "fail-safe: %s" % motivo
    return {"agente": "analista", "voto": voto, "motivo": motivo,
            "codigo": (ctx or {}).get("codigo"),
            "pnl_liquido": _num((ctx or {}).get("pnl_liquido")),
            "degrau": int((ctx or {}).get("degrau") or 0),
            "novo_alvo_usdt": dec.get("novo_alvo_usdt"),
            "novo_stop_usdt": dec.get("novo_stop_usdt")}


def contribuicao_risco_saida(teto_perda_usdt, novo_stop_usdt, kill_switch_pct=2.0):
    """Contribuição do gerente de risco — o ÚNICO com veto no grupo.

    Na saída ele veta SÓ a proposta que viola o teto duro (novo stop abaixo
    de ``-teto``). Sem violação, registra os limites que continuam valendo.
    O kill-switch diário é verificado no ciclo de entrada/varredura (o
    gerente não tem o resultado 24h dentro da vigília de 3 s); o teto por
    trade e o stop na exchange são os freios desta decisão.
    """
    teto = _num(teto_perda_usdt, 0.0)
    stop = _num(novo_stop_usdt)
    if stop is not None and stop < -teto:
        return {"agente": "gerente_risco", "voto": "veto",
                "motivo": "novo stop %.2f USDT abaixo do teto de perda por trade (-%.2f USDT)." % (stop, teto),
                "teto_perda_usdt": teto, "kill_switch_pct": kill_switch_pct}
    return {"agente": "gerente_risco", "voto": "a favor",
            "motivo": "teto de perda por trade %.2f USDT respeitado; kill-switch -%.0f%% armado." % (teto, kill_switch_pct),
            "teto_perda_usdt": teto, "kill_switch_pct": kill_switch_pct}


def contribuicao_observador_saida(simbolo, linha_vivo):
    """Contribuição do observador: o que o monitor ao vivo viu (ou não viu)."""
    return {"agente": "observador", "voto": "informa",
            "motivo": str(linha_vivo or "")[:300],
            "fonte": "memoria/posicoes_abertas.json (Fase B)"}


def montar_registro_saida(ctx, decisao, contribuicoes, consenso, motivo, stop_exchange=None):
    """Um item de ``decisoes_grupo`` (``tipo: "saida"``) — mesmo formato da entrada.

    ``stop_exchange`` (opcional): dict com o resultado do movimento do stop
    na Binance após um SEGURAR (movido, motivo, pct atual/novo, preço novo,
    direção). Quando ausente, o registro é byte a byte igual ao de antes.
    """
    ctx = ctx or {}
    dec = decisao or {}
    agora = time.time()
    registro = {
        "tipo": "saida",
        "ts": _ts_brasilia(agora),
        "ts_epoch": int(agora),
        "simbolo": ctx.get("simbolo"),
        "lado": ctx.get("lado"),
        "codigo": ctx.get("codigo"),
        "motivo_planejado": str(ctx.get("motivo_planejado") or "")[:200],
        "pnl_liquido": _num(ctx.get("pnl_liquido")),
        "stop_liquido": _num(ctx.get("stop_liquido")),
        "degrau": int(ctx.get("degrau") or 0),
        "tempo_min": _num(ctx.get("tempo_min")),
        "novo_alvo_usdt": dec.get("novo_alvo_usdt"),
        "novo_stop_usdt": dec.get("novo_stop_usdt"),
        "valido_ate_epoch": (
            int(agora + SAIDA_SEGURAR_VALIDADE_SEG)
            if str(dec.get("acao") or "").upper() == "SEGURAR" else None),
        "fail_safe": bool(dec.get("fail_safe")),
        "contribuicoes": contribuicoes or {},
        "agentes": {(_n): ((_c or {}).get("voto") if isinstance(_c, dict) else None)
                    for _n, _c in (contribuicoes or {}).items()},
        "veto": next((_n for _n, _c in (contribuicoes or {}).items()
                      if isinstance(_c, dict) and _c.get("voto") == "veto"), None),
        "consenso": consenso,
        "motivo": motivo,
    }
    if stop_exchange is not None:
        registro["stop_exchange"] = dict(stop_exchange)
    return registro


def resumo_decisao_para_telegram(decisao, ctx):
    """Linha curta p/ o Telegram quando o analista decide SEGURAR."""
    dec = decisao or {}
    ctx = ctx or {}
    if str(dec.get("acao") or "").upper() != "SEGURAR":
        return ""
    partes = []
    if dec.get("novo_alvo_usdt") is not None:
        partes.append("novo alvo %+.2f USDT" % float(dec["novo_alvo_usdt"]))
    if dec.get("novo_stop_usdt") is not None:
        partes.append("novo stop %+.2f USDT" % float(dec["novo_stop_usdt"]))
    return ("⏳ Zeus segura %s %s (%s): %s (%s)."
            % (ctx.get("lado") or "?", ctx.get("simbolo") or "?",
               ctx.get("codigo") or "?", str(dec.get("motivo") or "")[:120],
               "; ".join(partes) if partes else "sem novo alvo/stop"))
