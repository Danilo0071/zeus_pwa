"""Pensador do Zeus: ciclo periodico leve que so PROPOE.

Peca que faltava no loop de autonomia: entre conversas, quando
ocioso e SEM posicao aberta no trade (trade tem prioridade
absoluta), o Pensador revisa o contexto seletivo recente
(fechamentos de trade — o que ganhou/perdeu —, licoes aprendidas e
propostas ja pendentes) e gera no maximo 1 proposta util por ciclo
(ideia, correcao ou tarefa), gravada em ``memoria/pensador.json``
(B2/R2, allowlist REGRA-B2, TTL 300 s) com estado
proposta -> aprovada/recusada/executada.

Freios (autonomia com freio, ordem do Danilo):
* NUNCA executa acao irreversivel, nunca mexe em codigo/trader/
  segredos, nunca gasta. Proposta aprovada continua dependendo do
  fluxo existente com CONFIRMAR/CANCELAR — o Pensador so registra
  a decisao do Danilo ("aprova a ideia 1" / "recusa a ideia 1").
* Com posicao aberta (ou posicao desconhecida) ele DORME: nem LLM,
  nem escrita. Quem chama injeta ``posicao_aberta`` (True/False/
  None); None = nao sei = dorme (fail-safe a favor do trade).
* Economia de token: hash do contexto; se nada mudou desde o
  ultimo ciclo, zero chamada LLM. No maximo 1 chamada curta por
  ciclo, e so se houver menos de MAX_PENDENTES propostas esperando
  decisao (nao empilha ideia em cima de ideia nao lida).
* B2 ilegivel nunca vira "ausente": nao sobrescreve o que nao leu
  (mesma regra de gastos/estoque/meta_dia).
* Desligar: env ZEUS_PENSADOR_ATIVO=0 no bot (quem chama checa);
  este modulo e stdlib puro, B2 e LLM injetados, nada de rede aqui.
"""

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

PENSADOR_CHAVE = "memoria/pensador.json"
PENSADOR_MAX_BYTES = 64 * 1024
MAX_PROPOSTAS = 20          # teto do arquivo (podam as decididas velhas)
MAX_PENDENTES = 5           # >= isso esperando decisao = nao pensa mais
INTERVALO_CICLO_SEG = 6 * 3600
BRASILIA = timezone(timedelta(hours=-3))
ESTADOS = ("proposta", "aprovada", "recusada", "executada")
TIPOS = ("ideia", "correcao", "tarefa")

__all__ = ["PENSADOR_CHAVE", "INTERVALO_CICLO_SEG", "MAX_PENDENTES",
           "montar_contexto", "hash_contexto", "prompt_pensador",
           "parsear_proposta_llm", "carregar_pensador",
           "salvar_pensador", "ciclo_pensador", "parse_comando_pensador",
           "responder_comando_pensador", "formatar_pendentes",
           "normalizar_pensador"]


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip(" .!?")


def _num(valor):
    try:
        if valor is None or isinstance(valor, bool):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _agora(agora):
    dt = agora if isinstance(agora, datetime) else datetime.now(BRASILIA)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BRASILIA)
    return dt.astimezone(BRASILIA)


# ---------------------------------------------------------------------------
# Contexto seletivo (puro): so o que pode gerar proposta util.
# ---------------------------------------------------------------------------

def montar_contexto(historico=None, licoes=None, pendentes=None,
                    meta_dia=None):
    """Dict compacto e deterministico do que o Pensador revisa.

    historico: lista de trades fechados (campo liquido/simbolo);
    licoes: {padroes_positivos, alertas_negativos, total_avaliados};
    pendentes: titulos das propostas ja esperando decisao;
    meta_dia: registro da meta (meta/recuperacao) ou None.
    Deterministico de proposito: mesmo estado -> mesmo hash ->
    zero LLM no ciclo seguinte."""
    trades = []
    if isinstance(historico, list):
        for t in historico[-30:]:
            if not isinstance(t, dict):
                continue
            liq = _num(t.get("liquido"))
            if liq is None:
                continue
            trades.append({
                "simbolo": str(t.get("simbolo") or t.get("par") or "")[:20],
                "liquido": round(liq, 2),
            })
    lic = {"padroes_positivos": [], "alertas_negativos": [],
           "total_avaliados": 0}
    if isinstance(licoes, dict):
        for chave in ("padroes_positivos", "alertas_negativos"):
            itens = licoes.get(chave)
            if isinstance(itens, list):
                lic[chave] = [str(i)[:160] for i in itens[-10:]]
        total = _num(licoes.get("total_avaliados"))
        lic["total_avaliados"] = int(total) if total else 0
    meta = None
    if isinstance(meta_dia, dict) and meta_dia.get("data"):
        meta = {"data": str(meta_dia.get("data"))[:10],
                "meta_dia": _num(meta_dia.get("meta_dia")),
                "recuperacao_alvo": _num(meta_dia.get("recuperacao_alvo"))}
    return {
        "trades_recentes": trades,
        "licoes": lic,
        "propostas_pendentes": [str(p)[:120] for p in (pendentes or [])][:10],
        "meta_dia": meta,
    }


def hash_contexto(contexto):
    bruto = json.dumps(contexto, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(bruto).hexdigest()


def prompt_pensador(contexto):
    """Prompt curto: 1 proposta ou nenhuma, JSON estrito."""
    return (
        "Voce e o Pensador do Zeus, assistente do Danilo. Revise o "
        "contexto abaixo (trades recentes com liquido, licoes "
        "aprendidas, propostas ja pendentes, meta do dia) e gere NO "
        "MAXIMO 1 proposta util e concreta (ideia, correcao ou "
        "tarefa) que o Danilo possa aprovar ou recusar. Nao repita "
        "proposta pendente. Nunca proponha mexer em risco do trade, "
        "segredos ou gastar dinheiro. Se nada valer a pena, responda "
        "sem proposta.\n"
        "Responda SOMENTE JSON, um destes formatos:\n"
        '{"sem_proposta": true}\n'
        '{"tipo": "ideia|correcao|tarefa", "titulo": "curto", '
        '"texto": "o que fazer, concreto, ate 300 chars", '
        '"motivo": "por que, baseado no contexto, ate 200 chars"}\n'
        "Contexto: " + json.dumps(contexto, ensure_ascii=False)[:4000]
    )


def parsear_proposta_llm(texto):
    """Dict {tipo,titulo,texto,motivo} | {"sem_proposta": True} | None."""
    if not texto:
        return None
    bruto = str(texto)
    ini, fim = bruto.find("{"), bruto.rfind("}")
    if ini < 0 or fim <= ini:
        return None
    try:
        dados = json.loads(bruto[ini:fim + 1])
    except Exception:
        return None
    if not isinstance(dados, dict):
        return None
    if dados.get("sem_proposta"):
        return {"sem_proposta": True}
    titulo = str(dados.get("titulo") or "").strip()[:120]
    corpo = str(dados.get("texto") or "").strip()[:400]
    if not titulo or not corpo:
        return None
    tipo = str(dados.get("tipo") or "ideia").strip().lower()
    if tipo not in TIPOS:
        tipo = "ideia"
    return {"tipo": tipo, "titulo": titulo, "texto": corpo,
            "motivo": str(dados.get("motivo") or "").strip()[:240]}


# ---------------------------------------------------------------------------
# Persistencia (molde gastos/estoque/meta_dia)
# ---------------------------------------------------------------------------

def normalizar_pensador(dados):
    if not isinstance(dados, dict):
        return None
    propostas = []
    for p in dados.get("propostas") or []:
        if not isinstance(p, dict):
            continue
        pid = _num(p.get("id"))
        estado = str(p.get("estado") or "proposta")
        if pid is None or estado not in ESTADOS:
            continue
        propostas.append({
            "id": int(pid),
            "tipo": str(p.get("tipo") or "ideia")[:20],
            "titulo": str(p.get("titulo") or "")[:120],
            "texto": str(p.get("texto") or "")[:400],
            "motivo": str(p.get("motivo") or "")[:240],
            "estado": estado,
            "criada_em": str(p.get("criada_em") or "")[:40],
            "decidida_em": str(p.get("decidida_em") or "")[:40],
        })
    propostas = propostas[-MAX_PROPOSTAS:]
    proximo = _num(dados.get("proximo_id"))
    maior = max([p["id"] for p in propostas], default=0)
    return {
        "versao": 1,
        "ultimo_hash": str(dados.get("ultimo_hash") or "")[:64],
        "ultimo_ciclo_em": str(dados.get("ultimo_ciclo_em") or "")[:40],
        "proximo_id": int(proximo) if proximo and proximo > maior else maior + 1,
        "propostas": propostas,
    }


def _vazio():
    return {"versao": 1, "ultimo_hash": "", "ultimo_ciclo_em": "",
            "proximo_id": 1, "propostas": []}


def carregar_pensador(b2_get, b2_existe):
    """(dados|None, erro, existe): ausente=(None,False,False);
    ilegivel=(None,True,True) — nunca sobrescrever ilegivel."""
    try:
        bruto = b2_get(PENSADOR_CHAVE)
    except Exception:
        return None, True, True
    if bruto is None:
        try:
            existe = bool(b2_existe(PENSADOR_CHAVE))
        except Exception:
            return None, True, True
        return None, existe, existe
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return None, True, True
    limpo = normalizar_pensador(dados)
    if limpo is None:
        return None, True, True
    return limpo, False, True


def salvar_pensador(b2_put, dados):
    limpo = normalizar_pensador(dados)
    if limpo is None:
        return False
    try:
        bruto = json.dumps(limpo, ensure_ascii=False).encode("utf-8")
        if len(bruto) > PENSADOR_MAX_BYTES:
            return False
        r = b2_put(PENSADOR_CHAVE, bruto)
        return bool(r[0] if isinstance(r, tuple) else r)
    except Exception:
        return False


def _podar(dados):
    """Teto MAX_PROPOSTAS: fora as decididas mais velhas primeiro;
    pendente nunca e podada por teto."""
    props = dados["propostas"]
    while len(props) > MAX_PROPOSTAS:
        idx = next((i for i, p in enumerate(props)
                    if p["estado"] != "proposta"), None)
        if idx is None:
            break
        props.pop(idx)
    return dados


# ---------------------------------------------------------------------------
# Ciclo
# ---------------------------------------------------------------------------

def ciclo_pensador(b2_get, b2_existe, b2_put, llm_fn, contexto,
                   posicao_aberta, agora=None):
    """Um ciclo. Devolve (acao, detalhe) sem nunca levantar:

    ("dormiu", motivo)      posicao aberta/desconhecida: zero LLM/escrita
    ("sem_mudanca", hash)   contexto igual ao ultimo ciclo: zero LLM
    ("cheio", n)            pendentes demais esperando o Danilo
    ("sem_proposta", "")    LLM revisou e nao achou nada util
    ("proposta", proposta)  proposta nova gravada (estado proposta)
    ("erro", motivo)        B2 ilegivel/LLM falhou: nada gravado
    """
    try:
        if posicao_aberta is not False:
            return "dormiu", ("posicao aberta" if posicao_aberta
                              else "posicao desconhecida")
        dados, erro, _existe = carregar_pensador(b2_get, b2_existe)
        if erro:
            return "erro", "pensador.json ilegivel; nao sobrescrevi"
        dados = dados or _vazio()
        pendentes = [p for p in dados["propostas"]
                     if p["estado"] == "proposta"]
        if len(pendentes) >= MAX_PENDENTES:
            return "cheio", len(pendentes)
        h = hash_contexto(contexto)
        if h and h == dados["ultimo_hash"]:
            return "sem_mudanca", h
        try:
            resposta = llm_fn(prompt_pensador(contexto))
        except Exception:
            return "erro", "LLM falhou no ciclo"
        proposta = parsear_proposta_llm(resposta)
        if proposta is None:
            return "erro", "resposta do LLM ilegivel"
        agora_dt = _agora(agora)
        dados["ultimo_hash"] = h
        dados["ultimo_ciclo_em"] = agora_dt.isoformat(timespec="seconds")
        if proposta.get("sem_proposta"):
            salvar_pensador(b2_put, dados)
            return "sem_proposta", ""
        # Nao duplica titulo ja pendente.
        titulo_n = _norm(proposta["titulo"])
        if any(_norm(p["titulo"]) == titulo_n for p in pendentes):
            salvar_pensador(b2_put, dados)
            return "sem_proposta", "duplicada"
        nova = dict(proposta, id=dados["proximo_id"], estado="proposta",
                    criada_em=agora_dt.isoformat(timespec="seconds"),
                    decidida_em="")
        dados["proximo_id"] += 1
        dados["propostas"].append(nova)
        _podar(dados)
        if not salvar_pensador(b2_put, dados):
            return "erro", "escrita do pensador falhou"
        return "proposta", nova
    except Exception as exc:  # ciclo nunca derruba o bot
        return "erro", str(exc)[:160]


# ---------------------------------------------------------------------------
# Comando natural do Danilo
# ---------------------------------------------------------------------------

def parse_comando_pensador(texto):
    """{"acao": "listar"} | {"acao": "aprovar"|"recusar"|"executada",
    "id": int} | None. Frase inteira, sem interceptar conversa."""
    n = _norm(texto)
    if not n:
        return None
    if re.fullmatch(r"(?:zeus[ ,]+)?(?:o que (?:voce|vc) pensou|"
                    r"suas ideias|ideias do pensador|"
                    r"propostas do pensador|o que o pensador pensou)", n):
        return {"acao": "listar"}
    m = re.fullmatch(r"(?:zeus[ ,]+)?(aprova|aprove|recusa|recuse|"
                     r"marca|marque)\s+(?:a\s+)?ideia\s+(\d{1,4})"
                     r"(?:\s+como\s+executada)?", n)
    if m:
        verbo = m.group(1)
        acao = ("aprovar" if verbo.startswith("aprov")
                else "recusar" if verbo.startswith("recus")
                else "executada")
        return {"acao": acao, "id": int(m.group(2))}
    return None


def formatar_pendentes(dados):
    pendentes = [p for p in (dados or {}).get("propostas", [])
                 if p["estado"] == "proposta"]
    if not pendentes:
        return ("O Pensador não tem nenhuma proposta esperando você. "
                "Ele revisa o contexto quando o trade está sem posição "
                "e só propõe — quem decide é você.")
    linhas = ["🧠 Propostas do Pensador esperando sua decisão:"]
    for p in pendentes:
        linhas.append("\n%d. [%s] %s\n%s" % (p["id"], p["tipo"],
                                              p["titulo"], p["texto"]))
        if p.get("motivo"):
            linhas.append("Motivo: %s" % p["motivo"])
    linhas.append("\nResponda \"aprova a ideia N\" ou \"recusa a ideia N\". "
                  "Aprovar só registra a decisão — a execução segue pelo "
                  "fluxo normal, com sua confirmação.")
    return "\n".join(linhas)


def responder_comando_pensador(b2_get, b2_existe, b2_put, texto,
                               agora=None):
    """(ok, mensagem) | (False, None) se nao e comando do Pensador."""
    cmd = parse_comando_pensador(texto)
    if cmd is None:
        return False, None
    dados, erro, _existe = carregar_pensador(b2_get, b2_existe)
    if erro:
        return False, ("Não consegui ler as propostas do Pensador "
                       "agora — não mudei nada. Tenta de novo em um minuto.")
    dados = dados or _vazio()
    if cmd["acao"] == "listar":
        return True, formatar_pendentes(dados)
    alvo = next((p for p in dados["propostas"] if p["id"] == cmd["id"]),
                None)
    if alvo is None:
        return True, "Não achei a ideia %d no Pensador." % cmd["id"]
    novo_estado = {"aprovar": "aprovada", "recusar": "recusada",
                   "executada": "executada"}[cmd["acao"]]
    if alvo["estado"] == novo_estado:
        return True, ("A ideia %d já estava %s: %s"
                      % (alvo["id"], novo_estado, alvo["titulo"]))
    if cmd["acao"] in ("aprovar", "recusar") and alvo["estado"] != "proposta":
        return True, ("A ideia %d já foi decidida (%s): %s"
                      % (alvo["id"], alvo["estado"], alvo["titulo"]))
    alvo["estado"] = novo_estado
    alvo["decidida_em"] = _agora(agora).isoformat(timespec="seconds")
    _podar(dados)
    if not salvar_pensador(b2_put, dados):
        return False, ("Não consegui salvar a decisão agora. "
                       "Tenta de novo em um minuto.")
    if novo_estado == "aprovada":
        return True, ("Ideia %d aprovada: %s\nEla entra no fluxo normal "
                      "de execução com sua confirmação — o Pensador "
                      "não executa nada sozinho."
                      % (alvo["id"], alvo["titulo"]))
    if novo_estado == "recusada":
        return True, "Ideia %d recusada: %s" % (alvo["id"], alvo["titulo"])
    return True, "Ideia %d marcada como executada: %s" % (
        alvo["id"], alvo["titulo"])
