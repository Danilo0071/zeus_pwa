# -*- coding: utf-8 -*-
"""Zeus — memória em camadas (item 3 do mapa de evolução).

Separa a memória do Zeus em 3 camadas, com APIs claras::

    (a) SESSÃO — efêmera, só a conversa atual. Vive em memória
        (``SessaoMemoria``) ou é derivada de ``st.session_state``
        (``resumo_sessao``). Nunca é gravada no B2 nem no disco.
    (b) FATOS COM FRESCOR — os fatos de ``memoria/fatos.json``
        (mesmo arquivo, mesmo formato ``{p, r, ts}``, mesmos
        escritores de sempre). A novidade é só na LEITURA: cada
        fato ganha ``estado`` (atual / defasado / expirado /
        sem_data), ``confianca`` (decaimento linear com a idade)
        e ``ttl_dias``. Fato expirado nunca responde direto nem
        entra no contexto da LLM; fato defasado entra marcado.
    (c) LIÇÕES VALIDADAS — as lições de ``memoria/licoes.json``
        (mesmo arquivo e formato de ``agentes/zeus_licoes.py``).
        A ÚNICA escrita deste módulo é
        ``registrar_licao_validada``, que exige ``validacao``
        (``origem`` + ``resultado`` válido). NÃO existe função de
        escrita direta de lição neste módulo.

Padrão adaptado (não importado) do Hermes Agent (ver
``research_notes/loop-autonomia-assistentes-20261210-2232/``,
§2): arquivos de memória + revisão/curadoria com TTL — aqui
sem SQLite/FTS5 e sem serviço novo: o frescor é calculado em
código, sobre os JSONs que já existem no B2/R2.

Regras que este módulo NÃO muda (ficam onde já estavam):
- resposta direta da memória: similaridade >= LIMIAR_DIRETA
  (0.88) responde sem LLM — mesma fórmula de
  ``zeus_acoes._sim`` (0,5 Jaccard + 0,5 SequenceMatcher);
- informação fresca (preço, notícia, clima...) sempre usa
  LLM/busca — nunca responde direto da memória;
- nenhum serviço pago novo; B2/R2 como estão (nenhuma chave
  nova, nenhuma mudança de configuração de storage);
- nada de trade: este módulo não importa nem toca nenhum
  módulo, arquivo ou chave do trader (outro arquivo de
  lições, outro formato — intocado por aqui).

Só stdlib. Nenhuma rede, nenhum segredo: o acesso ao B2 chega
por callables injetados (``b2_get`` / ``b2_put``), no mesmo
contrato de ``zeus_licoes.py``. O módulo nunca importa
``app.py`` nem Streamlit.

Uso rápido (harness com mocks)::

    python agentes/zeus_memoria_camadas.py
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Limiar da resposta direta — o MESMO de ``zeus_acoes.LIMIAR_DIRETA``.
#: Só pergunta quase idêntica à guardada dispensa a LLM.
LIMIAR_DIRETA = 0.88

#: Limiar de relevância para o contexto da LLM (mesmo de zeus_acoes).
LIMIAR_CONTEXTO = 0.20

#: Limiar de dedup (mesmo de auto_aprendizado.py / zeus_licoes.py).
LIMIAR_DEDUP = 0.65

#: Teto de fatos (mesmo de zeus_memoria_treino.py / mem_ensinar).
MAX_FATOS = 500

#: TTL de um fato comum, em dias. Passou disso, o fato expira:
#: não responde direto nem entra no contexto da LLM.
TTL_DIAS_PADRAO = 180

#: TTL de um fato volátil (preço, cotação, notícia, clima...),
#: em dias. Conteúdo que muda rápido expira rápido.
TTL_DIAS_VOLATIL = 7

#: Fração do TTL a partir da qual o fato vira "defasado"
#: (ainda usável, mas marcado para a LLM confirmar).
FRACAO_DEFASADO = 0.5

#: Turnos guardados na camada de sessão (em memória).
MAX_TURNOS_SESSAO = 12

#: Turnos resumidos para o contexto da LLM.
TURNOS_RESUMO_SESSAO = 6

#: Chaves no B2 (as mesmas que já existem — nenhuma chave nova).
CHAVE_FATOS = "memoria/fatos.json"
CHAVE_LICOES = "memoria/licoes.json"

#: Resultados válidos de validação (os mesmos de zeus_licoes.py).
RESULTADOS_VALIDOS = ("aplicada", "revertida", "cancelada")

# Palavras que indicam dado volátil — a MESMA lista de
# ``zeus_acoes.PALAVRAS_INFO_FRESCA`` (manter as duas iguais).
# Um fato cujo texto contenha uma delas ganha o TTL curto.
PALAVRAS_VOLATEIS = {
    "preco", "cotacao", "dolar", "hoje", "agora", "atual", "atualizado",
    "atualizada", "noticia", "noticias", "ultimo", "ultima", "recente",
    "recentes", "clima", "previsao", "resultado", "placar", "ao vivo",
    "nesse momento", "neste momento", "quanto custa", "quanto esta",
    "quanto ta", "selic", "ipca",
}

# Padrões de dado sensível — cópia de zeus_licoes.py (só vale no
# fallback local, quando o import de zeus_licoes falha).
_PADROES_SENSIVEIS_LOCAL = [
    r"senha", r"password", r"api[_-]?key", r"api[_-]?token",
    r"secret", r"token\s*[:=]", r"chave\s+(secreta|privada|api)",
    r"\bcpf\b", r"\brg\b\s*\d", r"cart[aã]o\s+de\s+cr[eé]dito",
    r"\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}",
]

_STOP = {"a", "o", "as", "os", "de", "da", "do", "das", "dos",
         "e", "em", "um", "uma", "que", "eh", "me", "se", "no", "na"}


# ---------------------------------------------------------------------------
# Utilidades (mesma lógica de zeus_acoes.py, sem importar o app)
# ---------------------------------------------------------------------------

def _normalizar(txt):
    """Minúsculas, sem acento, só letras/números/espaços."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _sim(a, b):
    """Similaridade 0..1 — a MESMA fórmula de ``zeus_acoes._sim``.

    0,5 x Jaccard de palavras + 0,5 x SequenceMatcher. Manter
    idêntica: o limiar 0,88 só vale com esta fórmula.
    """
    a = " ".join(w for w in _normalizar(a).split() if w not in _STOP)
    b = " ".join(w for w in _normalizar(b).split() if w not in _STOP)
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    return 0.5 * len(ta & tb) / len(ta | tb) + 0.5 * SequenceMatcher(None, a, b).ratio()


def _eh_info_fresca(pergunta):
    """True se a pergunta pede dado atual — a MESMA regra de
    ``zeus_acoes._eh_info_fresca`` (mesma lista de palavras)."""
    t = " " + _normalizar(pergunta or "") + " "
    return any((" " + g + " ") in t or t.startswith(g + " ")
               or t.endswith(" " + g) for g in PALAVRAS_VOLATEIS)


def _texto_do_fato(fato):
    """Texto único de um fato (mesmo formato de zeus_memoria_treino)."""
    fato = fato or {}
    p = fato.get("p") or fato.get("pergunta") or fato.get("fato") or ""
    r = fato.get("r") or fato.get("resposta") or fato.get("regra") or ""
    if r and r != p:
        return "%s => %s" % (p, r)
    return str(p)


def _parse_ts(ts):
    """ISO-8601 -> datetime com tz (assume UTC se não tiver).

    Devolve None quando não há data ou ela não é parseável.
    Fatos antigos sem ``ts`` não são punidos por isso (ver
    ``avaliar_fato``): sem data, não há como medir idade.
    """
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _eh_volatil(fato):
    """True se o fato fala de dado que muda rápido (preço, notícia...)."""
    t = " " + _normalizar(_texto_do_fato(fato)) + " "
    return any((" " + g + " ") in t or t.startswith(g + " ")
               or t.endswith(" " + g) for g in PALAVRAS_VOLATEIS)


# ---------------------------------------------------------------------------
# (b) FATOS COM FRESCOR
# ---------------------------------------------------------------------------

def avaliar_fato(fato, agora=None):
    """Avalia UM fato e devolve uma CÓPIA enriquecida (não muta).

    Campos novos: ``camada`` ("fato"), ``estado`` ("atual" |
    "defasado" | "expirado" | "sem_data"), ``confianca`` (0..1
    ou None), ``idade_dias`` (float ou None), ``ttl_dias`` (int),
    ``volatil`` (bool).

    Decaimento linear: confianca = max(0, 1 - idade/ttl).
    Estado: idade <= 50% do TTL -> "atual"; <= TTL -> "defasado";
    > TTL -> "expirado". Sem ``ts`` parseável -> "sem_data",
    confianca None, e o fato NÃO expira (fail-open: fatos
    legados sem data continuam valendo como antes).
    """
    agora = agora or datetime.now(timezone.utc)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=timezone.utc)
    copia = dict(fato or {})
    copia["camada"] = "fato"
    volatil = _eh_volatil(fato)
    ttl = TTL_DIAS_VOLATIL if volatil else TTL_DIAS_PADRAO
    copia["volatil"] = volatil
    copia["ttl_dias"] = ttl
    dt = _parse_ts((fato or {}).get("ts"))
    if dt is None:
        copia["estado"] = "sem_data"
        copia["confianca"] = None
        copia["idade_dias"] = None
        return copia
    idade = (agora - dt).total_seconds() / 86400.0
    idade = max(0.0, idade)
    copia["idade_dias"] = round(idade, 2)
    confianca = max(0.0, 1.0 - idade / ttl)
    copia["confianca"] = round(confianca, 4)
    if idade > ttl:
        copia["estado"] = "expirado"
    elif idade > FRACAO_DEFASADO * ttl:
        copia["estado"] = "defasado"
    else:
        copia["estado"] = "atual"
    return copia


def classificar_fatos(fatos, agora=None):
    """Separa os fatos por estado. Devolve dict com 4 listas
    (``atuais``, ``defasados``, ``expirados``, ``sem_data``),
    cada item enriquecido por ``avaliar_fato``."""
    saida = {"atuais": [], "defasados": [], "expirados": [], "sem_data": []}
    for fato in fatos or []:
        av = avaliar_fato(fato, agora=agora)
        saida[{"atual": "atuais", "defasado": "defasados",
               "expirado": "expirados",
               "sem_data": "sem_data"}[av["estado"]]].append(av)
    return saida


def fatos_vivos(fatos, agora=None):
    """Fatos que ainda podem responder/entrar no contexto:
    atuais + defasados + sem_data. Expirados ficam de fora."""
    classes = classificar_fatos(fatos, agora=agora)
    return classes["atuais"] + classes["defasados"] + classes["sem_data"]


def resposta_direta_camadas(pergunta, fatos, agora=None):
    """Resposta direta da memória, com frescor — pura (sem I/O).

    Réplica exata da regra de ``zeus_acoes.mem_resposta_direta``
    (mesma fórmula, mesmo limiar 0,88, mesmo veto a informação
    fresca e a fatos p == r), com UMA diferença: fatos expirados
    não participam. Devolve (texto, fato_enriquecido, score) ou
    (None, None, 0.0).
    """
    if _eh_info_fresca(pergunta):
        return None, None, 0.0
    melhor, s_melhor = None, 0.0
    for f in fatos_vivos(fatos, agora=agora):
        if f.get("p") == f.get("r"):
            continue
        s = _sim(pergunta, f.get("p", ""))
        if s > s_melhor:
            melhor, s_melhor = f, s
    if melhor is not None and s_melhor >= LIMIAR_DIRETA:
        return melhor["r"], melhor, s_melhor
    return None, None, 0.0


def contexto_fatos(pergunta, fatos, n=3, agora=None):
    """Bloco de contexto dos fatos para a LLM (só fatos vivos).

    Fatos defasados entram marcados com a data e a confiança,
    para a LLM confirmar antes de usar. Expirados não entram.
    Devolve "" quando não há fato útil (score >= LIMIAR_CONTEXTO).
    """
    vivos = fatos_vivos(fatos, agora=agora)
    if not vivos:
        return ""
    pontuados = sorted(((_sim(pergunta, f.get("p", "")), f) for f in vivos),
                       key=lambda x: x[0], reverse=True)
    uteis = [f for s, f in pontuados[:n] if s >= LIMIAR_CONTEXTO]
    uteis += [f for f in vivos[-2:] if f not in uteis]
    if not uteis:
        return ""
    linhas = ["[MEMÓRIA ENSINADA PELO CRIADOR — priorize isto sobre "
              "conhecimento genérico]"]
    for f in uteis[:n + 2]:
        linha = "- %s" % _texto_do_fato(f)
        if f.get("estado") == "defasado":
            linha += (" — ⚠️ fato de %s, pode estar defasado "
                      "(confiança %.2f); confirme antes de usar."
                      % (str(f.get("ts") or "?")[:10],
                         f.get("confianca") or 0.0))
        linhas.append(linha)
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# (a) SESSÃO (efêmera, por conversa)
# ---------------------------------------------------------------------------

class SessaoMemoria:
    """Memória de UMA conversa: só vive em memória RAM.

    Nunca grava no B2, nunca grava em disco. Quando a conversa
    (ou o processo) acaba, some. Guarda no máximo
    ``MAX_TURNOS_SESSAO`` turnos (os mais recentes ficam).
    """

    def __init__(self, max_turnos=MAX_TURNOS_SESSAO):
        self.max_turnos = int(max_turnos or MAX_TURNOS_SESSAO)
        self._turnos = []

    def registrar(self, pergunta, resposta):
        """Guarda um turno. Devolve o nº de turnos guardados."""
        self._turnos.append({
            "pergunta": str(pergunta or ""),
            "resposta": str(resposta or ""),
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        self._turnos = self._turnos[-self.max_turnos:]
        return len(self._turnos)

    def turnos(self):
        """Cópia da lista de turnos (mais antigo primeiro)."""
        return [dict(t) for t in self._turnos]

    def resumo(self, n=TURNOS_RESUMO_SESSAO):
        """Resumo compacto dos últimos n turnos, para a LLM."""
        return _resumo_de_turnos(self._turnos, n=n)

    def limpar(self):
        """Apaga a sessão inteira (fim de conversa)."""
        self._turnos = []

    def __len__(self):
        return len(self._turnos)


def _resumo_de_turnos(turnos, n=TURNOS_RESUMO_SESSAO):
    """Formata turnos (``{"pergunta","resposta"}`` ou
    ``{"role","content"}``) num bloco compacto. "" se vazio."""
    if not turnos:
        return ""
    pares = []
    for t in turnos or []:
        if not isinstance(t, dict):
            continue
        if "pergunta" in t or "resposta" in t:
            pares.append((str(t.get("pergunta") or ""),
                          str(t.get("resposta") or "")))
        elif t.get("role") in ("user", "assistant"):
            if pares and t["role"] == "assistant" and pares[-1][1] == "":
                pares[-1] = (pares[-1][0], str(t.get("content") or ""))
            elif t["role"] == "user":
                pares.append((str(t.get("content") or ""), ""))
            else:
                pares.append(("", str(t.get("content") or "")))
    pares = [(p, r) for p, r in pares if p or r][-int(n or 0):] if n else []
    if not pares:
        return ""
    linhas = ["[SESSÃO — só esta conversa, não é fato guardado]"]
    for p, r in pares:
        if p:
            linhas.append("Você: %s" % p[:200])
        if r:
            linhas.append("Zeus: %s" % r[:200])
    return "\n".join(linhas)


def resumo_sessao(mensagens, n=TURNOS_RESUMO_SESSAO):
    """Resumo da sessão a partir de ``st.session_state.messages``
    (lista ``{"role","content"}``) — sem guardar estado novo.

    É o que o gancho no chat usa: a sessão já existe nas
    mensagens do Streamlit; aqui ela só vira um bloco compacto
    para a LLM. Nada é persistido.
    """
    return _resumo_de_turnos(mensagens or [], n=n)


# ---------------------------------------------------------------------------
# (c) LIÇÕES VALIDADAS — a única escrita passa pela validação
# ---------------------------------------------------------------------------

def _carregar_zeus_licoes():
    """Import tolerante de agentes/zeus_licoes.py (ou zeus_licoes
    no topo, como app.py:1016 faz). Devolve o módulo ou None."""
    try:
        from agentes import zeus_licoes as mod
        return mod
    except Exception:
        pass
    try:
        import zeus_licoes as mod
        return mod
    except Exception:
        return None


def _contem_sensivel(texto):
    """True se o texto parece ter dado sensível (fallback local)."""
    baixo = str(texto or "").lower()
    return any(re.search(p, baixo) for p in _PADROES_SENSIVEIS_LOCAL)


def _ler_json_b2(b2_get, chave):
    """Lê uma lista JSON do B2. Ausente -> []. Erro real -> raise."""
    if b2_get is None:
        return []
    try:
        bruto = b2_get(chave)
    except FileNotFoundError:
        return []
    if bruto is None:
        return []
    if isinstance(bruto, bytes):
        bruto = bruto.decode("utf-8")
    dados = json.loads(bruto)
    return list(dados or [])


def _gravar_json_b2(b2_put, chave, lista):
    b2_put(chave, json.dumps(lista, ensure_ascii=False, indent=1).encode("utf-8"))


def _aplicar_licao_fallback(licoes, nova):
    """Dedup (>= 0.65) + teto 200 — mesmo comportamento de
    ``zeus_licoes._aplicar_registro`` (fallback local)."""
    texto_novo = "%s %s" % (nova.get("problema", ""), nova.get("causa_raiz", ""))
    for i, existente in enumerate(licoes):
        if not isinstance(existente, dict):
            continue
        texto_velho = "%s %s" % (existente.get("problema", ""),
                                 existente.get("causa_raiz", ""))
        if _sim(texto_novo, texto_velho) >= LIMIAR_DEDUP:
            atualizada = dict(existente)
            atualizada["resultado"] = nova["resultado"]
            atualizada["data"] = nova["data"]
            atualizada["origem"] = nova["origem"]
            if nova.get("solucao_aplicada"):
                atualizada["solucao_aplicada"] = nova["solucao_aplicada"]
            if nova.get("regra_preventiva"):
                atualizada["regra_preventiva"] = nova["regra_preventiva"]
            licoes[i] = atualizada
            return licoes, atualizada
    licoes = list(licoes or []) + [dict(nova)]
    return licoes[-200:], dict(nova)


def registrar_licao_validada(b2_get, b2_put, problema, causa_raiz,
                             solucao_aplicada, regra_preventiva,
                             validacao, caminho_local=None):
    """ÚNICO caminho de escrita de lição deste módulo.

    ``validacao`` é obrigatório e tem que ser um dict com:
    - ``origem``: quem validou (ex.: ``"orquestrador:EV-..."`` ou
      ``"Danilo:SIM"``) — string não vazia;
    - ``resultado``: "aplicada" | "revertida" | "cancelada".

    Sem validação (ou com validação inválida), devolve None e
    NÃO grava nada — nem no B2, nem local. Com validação,
    delega para ``zeus_licoes.registrar_licao`` (mesmo arquivo,
    mesmo formato); se esse módulo não importar, grava no
    mesmo formato pelo fallback local. Exceção documentada:
    ``zeus_licoes`` trata a chave AUSENTE como erro de leitura
    (não grava a primeira lição num B2 vazio, por desenho —
    para não sobrescrever sem saber o que existe); nesse caso
    a escrita vai pelo fallback (mesmo formato, mesmo dedup),
    que trata "ausente" como lista vazia. Devolve o dict da
    lição ou None (campo vazio/sensível, resultado inválido ou
    falha de gravação).
    """
    validacao = validacao or {}
    origem = str(validacao.get("origem") or "").strip()
    resultado = str(validacao.get("resultado") or "").strip()
    if not origem or resultado not in RESULTADOS_VALIDOS:
        return None
    problema = str(problema or "").strip()
    causa_raiz = str(causa_raiz or "").strip()
    solucao_aplicada = str(solucao_aplicada or "").strip()
    regra_preventiva = str(regra_preventiva or "").strip()
    if not problema or not causa_raiz or not solucao_aplicada \
            or not regra_preventiva:
        return None
    for campo in (problema, causa_raiz, solucao_aplicada,
                  regra_preventiva, origem):
        if _contem_sensivel(campo):
            return None

    mod = _carregar_zeus_licoes()
    # Item 7: quando o R2 esta configurado, registra via CAS (R2 autoridade
    # unica). Sem R2, mantem o caminho legado (B2-only/fallback).
    if mod is not None and hasattr(mod, "registrar_licao_cas"):
        _esp = None
        try:
            from agentes import zeus_r2_espelho as _esp
        except Exception:
            try:
                import zeus_r2_espelho as _esp  # type: ignore
            except Exception:
                _esp = None
        _r2_ok = False
        if _esp is not None:
            try:
                _r2_ok = bool(_esp.configurado(getenv=None))
            except Exception:
                _r2_ok = False
        if _r2_ok:
            try:
                licao = mod.registrar_licao_cas(
                    problema, causa_raiz, solucao_aplicada, regra_preventiva,
                    origem=origem, resultado=resultado,
                    b2_put_bytes=b2_put, espelho=_esp)
                if isinstance(licao, dict):
                    return licao
            except Exception:
                return None
            return None
    if mod is not None and hasattr(mod, "registrar_licao"):
        # zeus_licoes._ler_json_b2_estrito levanta quando a chave
        # ainda não existe: a primeira lição num B2 vazio não
        # seria gravada por ele. Nesse caso, cai para o fallback
        # (mesmo formato), que trata "ausente" como lista vazia.
        chave_ausente = False
        if b2_get is not None:
            try:
                b2_get(CHAVE_LICOES)
            except FileNotFoundError:
                chave_ausente = True
            except Exception:
                pass
        if not chave_ausente:
            try:
                return mod.registrar_licao(
                    b2_get, b2_put, problema, causa_raiz, solucao_aplicada,
                    regra_preventiva, origem=origem, resultado=resultado,
                    caminho_local=caminho_local)
            except Exception:
                return None

    # Fallback: mesmo formato de zeus_licoes.py, sem importar nada.
    import secrets as _secrets
    nova = {
        "id": "LC-%s-%s" % (
            datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
            _secrets.token_hex(2).upper()),
        "problema": problema, "causa_raiz": causa_raiz,
        "solucao_aplicada": solucao_aplicada,
        "regra_preventiva": regra_preventiva,
        "data": datetime.now(timezone.utc).date().isoformat(),
        "origem": origem, "resultado": resultado,
    }
    if b2_get is None and b2_put is None and caminho_local:
        try:
            with open(caminho_local, "r", encoding="utf-8") as fh:
                atuais = json.load(fh)
            if not isinstance(atuais, list):
                atuais = []
        except (FileNotFoundError, ValueError):
            atuais = []
        except Exception:
            return None
        try:
            atualizadas, licao = _aplicar_licao_fallback(atuais, nova)
            with open(caminho_local, "w", encoding="utf-8") as fh:
                json.dump(atualizadas, fh, ensure_ascii=False, indent=1)
            return licao
        except Exception:
            return None
    if b2_get is None or b2_put is None:
        return None
    try:
        atualizadas, licao = _aplicar_licao_fallback(
            _ler_json_b2(b2_get, CHAVE_LICOES), nova)
        _gravar_json_b2(b2_put, CHAVE_LICOES, atualizadas)
        return licao
    except Exception:
        return None


def consultar_licoes_validadas(tema, b2_get=None, caminho_local=None, n=3):
    """Top n lições mais relevantes para o tema (só leitura).

    Delega para ``zeus_licoes.consultar_licoes`` quando possível;
    senão ranqueia por similaridade no mesmo formato. [] em
    qualquer falha. NÃO consulta o arquivo de lições do trader
    (outro arquivo, outro formato).
    """
    if not str(tema or "").strip():
        return []
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    mod = _carregar_zeus_licoes()
    _esp = None
    try:
        from agentes import zeus_r2_espelho as _esp
    except Exception:
        try:
            import zeus_r2_espelho as _esp  # type: ignore
        except Exception:
            _esp = None
    _r2_get = None
    if _esp is not None:
        try:
            if _esp.configurado(getenv=None):
                def _r2_get(chave):
                    status, dados = _esp.baixar(chave, getenv=None)
                    if status == "ok":
                        return dados
                    if status == "ausente":
                        return None
                    raise RuntimeError("leitura R2 falhou (%s)" % status)
        except Exception:
            _r2_get = None
    if mod is not None and hasattr(mod, "consultar_licoes_r2_primeiro") and _r2_get is not None:
        try:
            return list(mod.consultar_licoes_r2_primeiro(
                tema, r2_get=_r2_get, b2_get=b2_get, n=limite))
        except Exception:
            pass
    if mod is not None and hasattr(mod, "consultar_licoes"):
        try:
            return list(mod.consultar_licoes(
                tema, b2_get=b2_get, caminho_local=caminho_local, n=limite))
        except Exception:
            return []
    try:
        if b2_get is not None:
            licoes = _ler_json_b2(b2_get, CHAVE_LICOES)
        elif caminho_local:
            with open(caminho_local, "r", encoding="utf-8") as fh:
                licoes = json.load(fh)
            if not isinstance(licoes, list):
                licoes = []
        else:
            return []
    except Exception:
        return []
    pontuadas = sorted(
        ((_sim(tema, "%s %s" % (l.get("problema", ""),
                                l.get("causa_raiz", ""))), l)
         for l in licoes if isinstance(l, dict)),
        key=lambda x: x[0], reverse=True)
    return [l for s, l in pontuadas[:limite] if s >= LIMIAR_CONTEXTO]


def listar_licoes_validadas(b2_get=None, caminho_local=None, n=10):
    """Lições mais recentes primeiro (só leitura)."""
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    mod = _carregar_zeus_licoes()
    _esp = None
    try:
        from agentes import zeus_r2_espelho as _esp
    except Exception:
        try:
            import zeus_r2_espelho as _esp  # type: ignore
        except Exception:
            _esp = None
    _r2_get = None
    if _esp is not None:
        try:
            if _esp.configurado(getenv=None):
                def _r2_get(chave):
                    status, dados = _esp.baixar(chave, getenv=None)
                    if status == "ok":
                        return dados
                    if status == "ausente":
                        return None
                    raise RuntimeError("leitura R2 falhou (%s)" % status)
        except Exception:
            _r2_get = None
    if mod is not None and hasattr(mod, "listar_licoes_r2_primeiro") and _r2_get is not None:
        try:
            return list(mod.listar_licoes_r2_primeiro(
                r2_get=_r2_get, b2_get=b2_get, n=limite))
        except Exception:
            pass
    if mod is not None and hasattr(mod, "listar_licoes"):
        try:
            return list(mod.listar_licoes(
                b2_get=b2_get, caminho_local=caminho_local, n=limite))
        except Exception:
            return []
    try:
        if b2_get is not None:
            licoes = _ler_json_b2(b2_get, CHAVE_LICOES)
        elif caminho_local:
            with open(caminho_local, "r", encoding="utf-8") as fh:
                licoes = json.load(fh)
            if not isinstance(licoes, list):
                licoes = []
        else:
            return []
    except Exception:
        return []
    ordenadas = sorted(
        reversed([l for l in licoes if isinstance(l, dict)]),
        key=lambda l: str(l.get("data") or ""), reverse=True)
    return ordenadas[:limite]


# ---------------------------------------------------------------------------
# Visão conjunta das 3 camadas (para o contexto da LLM)
# ---------------------------------------------------------------------------

def contexto_camadas(pergunta, fatos, licoes=None, sessao=None,
                     n=3, agora=None):
    """Um bloco só com as 3 camadas, para injetar no prompt.

    - sessão: resumo compacto (``SessaoMemoria`` ou lista de
      mensagens ``{"role","content"}``);
    - fatos: ``contexto_fatos`` (vivos; defasados marcados);
    - lições: até 3 lições validadas mais relevantes (só entram
      as que já vieram carregadas — este módulo NÃO baixa
      ``memoria/licoes.json`` sozinho a cada turno, para não
      gastar download do B2 no caminho quente do chat; quem
      chama carrega as lições quando precisa, ex.: o
      orquestrador antes de evoluir).
    Devolve "" quando as 3 camadas estão vazias.
    """
    partes = []
    if sessao is not None:
        if isinstance(sessao, SessaoMemoria):
            bloco_sessao = sessao.resumo()
        else:
            bloco_sessao = resumo_sessao(sessao)
        if bloco_sessao:
            partes.append(bloco_sessao)
    bloco_fatos = contexto_fatos(pergunta, fatos, n=n, agora=agora)
    if bloco_fatos:
        partes.append(bloco_fatos)
    if licoes:
        pontuadas = sorted(
            ((_sim(pergunta, "%s %s" % (l.get("problema", ""),
                                       l.get("causa_raiz", ""))), l)
             for l in licoes if isinstance(l, dict)),
            key=lambda x: x[0], reverse=True)
        relevantes = [l for s, l in pontuadas[:3] if s >= LIMIAR_CONTEXTO]
        if relevantes:
            linhas = ["[LIÇÕES VALIDADAS — o que o Zeus já aprendeu "
                      "com os próprios erros]"]
            for l in relevantes:
                linhas.append("- %s — %s [%s]"
                               % (str(l.get("id") or "(sem id)"),
                                  str(l.get("problema") or "")[:80],
                                  str(l.get("resultado") or "?")))
            partes.append("\n".join(linhas))
    return "\n\n".join(partes)


# ---------------------------------------------------------------------------
# Autoteste (python agentes/zeus_memoria_camadas.py — sem rede, sem B2)
# ---------------------------------------------------------------------------

def _autoteste():
    """Autoteste offline com mocks. Devolve 0 (ok) ou 1 (falha)."""
    import tempfile

    falhas = []

    def check(nome, cond):
        print(("  ok  " if cond else " FALHA ") + nome)
        if not cond:
            falhas.append(nome)

    print("== zeus_memoria_camadas — autoteste ==")
    agora = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
    novo = {"p": "qual meu time", "r": "Palmeiras",
            "ts": "2026-12-09T10:00:00"}
    velho = {"p": "qual meu time", "r": "Palmeiras",
             "ts": "2026-05-01T10:00:00"}
    volatil = {"p": "preco do bitcoin hoje", "r": "100000",
               "ts": "2026-12-01T10:00:00"}

    check("fato novo e atual, confianca alta",
          avaliar_fato(novo, agora)["estado"] == "atual"
          and avaliar_fato(novo, agora)["confianca"] > 0.9)
    check("fato de 223 dias expira (TTL 180)",
          avaliar_fato(velho, agora)["estado"] == "expirado")
    check("fato volatil de 9 dias expira (TTL 7)",
          avaliar_fato(volatil, agora)["estado"] == "expirado")
    check("avaliar nao muta o fato original",
          "estado" not in novo and "estado" not in velho)
    check("resposta direta >= 0.88 com fato vivo",
          resposta_direta_camadas("qual meu time", [novo], agora)[0]
          == "Palmeiras")
    check("resposta direta recusa fato expirado identico",
          resposta_direta_camadas("qual meu time", [velho], agora)[0] is None)
    check("resposta direta recusa info fresca",
          resposta_direta_camadas("qual o preco do bitcoin hoje?",
                                  [novo], agora)[0] is None)
    check("contexto exclui expirado e marca defasado",
          "Palmeiras" not in contexto_fatos("qual meu time", [velho], agora=agora)
          and "defasado" in contexto_fatos(
              "qual meu time",
              [{"p": "qual meu time", "r": "Palmeiras",
                "ts": "2026-08-01T10:00:00"}], agora=agora))

    sessao = SessaoMemoria()
    sessao.registrar("oi", "olá, Danilo")
    check("sessao guarda turno e resume",
          len(sessao) == 1 and "olá, Danilo" in sessao.resumo())
    sessao.limpar()
    check("sessao some com limpar()", len(sessao) == 0)
    check("resumo_sessao deriva de messages sem guardar nada",
          "olá" in resumo_sessao([{"role": "user", "content": "oi"},
                                   {"role": "assistant", "content": "olá"}]))

    b2 = {}

    def b2_get(chave):
        if chave not in b2:
            raise FileNotFoundError(chave)
        return b2[chave]

    def b2_put(chave, dados):
        b2[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")

    check("licao sem validacao NAO grava",
          registrar_licao_validada(
              b2_get, b2_put, "p", "c", "s", "r", None) is None
          and CHAVE_LICOES not in b2)
    check("licao com validacao vazia NAO grava",
          registrar_licao_validada(
              b2_get, b2_put, "p", "c", "s", "r",
              {"origem": "", "resultado": "aplicada"}) is None
          and CHAVE_LICOES not in b2)
    check("licao com resultado invalido NAO grava",
          registrar_licao_validada(
              b2_get, b2_put, "p", "c", "s", "r",
              {"origem": "Danilo:SIM", "resultado": "talvez"}) is None
          and CHAVE_LICOES not in b2)
    licao = registrar_licao_validada(
        b2_get, b2_put, "avatar ficava preto", "resize zerava W/H",
        "nunca aplicar tamanho invalido",
        "nunca aplicar tamanho 0 num canvas",
        {"origem": "orquestrador:EV-20261210-120000-AB12",
         "resultado": "aplicada"})
    check("licao validada grava e volta com id",
          licao is not None and str(licao.get("id", "")).startswith("LC-")
          and CHAVE_LICOES in b2)
    check("licao validada e consultavel",
          len(consultar_licoes_validadas("avatar preto", b2_get=b2_get)) == 1)

    with tempfile.TemporaryDirectory() as td:
        import os
        caminho = os.path.join(td, "licoes.json")
        check("fallback local sem validacao NAO grava",
              registrar_licao_validada(
                  None, None, "p", "c", "s", "r", None,
                  caminho_local=caminho) is None
              and not os.path.exists(caminho))

    print("== %d falha(s) ==" % len(falhas))
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(_autoteste())
