"""Notas do usuario — captura autonoma, sem palavra magica.

O Zeus guarda sozinho o que vale guardar (ideia, tarefa, fato) no meio
da conversa normal, sem o Danilo precisar pedir "Zeus, guarda isso".
A consulta tambem e natural ("o que eu guardei hoje?", "o que eu
tinha anotado sobre X?") e passa pelo detector de intencao
(agentes/zeus_intencoes.py: notas_hoje / notas_buscar).

Modulo stdlib (sem dependencias do repo): o bot (bot_telegram_loop.py)
importa de forma tolerante e injeta o B2. Nada aqui toca em rede, B2
ou LLM diretamente — o autoteste usa B2 em memoria.

Contrato B2 (b2_get / b2_existe / b2_put) — o mesmo de
``agentes/zeus_gastos.py``::
  b2_get(chave) -> bytes|str|dict|None (None = ausente OU ilegivel)
  b2_existe(chave) -> bool (True = o arquivo existe no B2)
  b2_put(chave, dados_bytes) -> bool | (bool, msg)

Chave: ``memoria/notas.json`` (allowlist REGRA-B2, mesmo molde de
``memoria/gastos.json``). Uma entrada (append-only, as 500 mais novas
sao mantidas)::

    {"ts": "2026-12-11T10:15:00-03:00", "data": "2026-12-11",
     "texto": "testar o volume do Spotify no carro amanha",
     "origem": "telegram", "auto": true}

"auto" = True quando a nota foi guardada sozinha pelo detector
(sem pedido explicito); False quando o Danilo pediu ("anota ai",
"guarda isso"). A consulta nao distingue: tudo e nota dele.

Como o detector decide (regras, sem LLM — ver RELATORIO.md):
  GUARDA quando a frase e (nesta ordem):
    1. ideia — "ideia", "tive uma ideia", "pensei em", "que tal",
       "e se ...", "seria bom" (vale mesmo em forma de pergunta);
    2. pedido explicito de memoria — "lembra disso/que/de",
       "nao esquece", "anota ai/isso", "guarda isso/ai",
       "marca ai", "deixa anotado/guardado", "memoriza",
       "me lembra (de ...)";
    3. tarefa/compromisso — "preciso", "tenho que/de",
       "vou fazer/testar/comprar/ligar/ver/...", "pra fazer",
       "depois eu ...", "amanha (eu) vou ...";
    4. fato — "importante", "pra constar", "anota que".
  NAO GUARDA:
    - pergunta ("o que ...?", "qual ...?", termina com "?") — a
      consulta ("o que eu guardei hoje?") cai aqui, nao vira nota;
    - saudacao/papo furado ("oi", "bom dia", "valeu", "beleza");
    - comando (trader/Spotify/Google) no inicio da frase;
    - frase muito curta (< 15 caracteres) — "anota ai" sozinho nao
      tem o que guardar (o "ai" aponta para o turno anterior);
    - "faz isso" sozinho — ambiguo demais (o "isso" e a proposta do
      turno anterior; a LLM resolve no contexto, o modulo nao);
    - duplicata: o mesmo texto normalizado ja guardado hoje.
  O bot nao propoe nada aqui: so o que o DANILO disse vira nota.
  Proposta do proprio Zeus nao e guardada (fica no historico do chat).

v1 NAO tem editar/apagar nota — so guardar e consultar. B2 ilegivel
NUNCA vira "ausente": ``carregar_notas`` distingue os dois casos com
``b2_existe`` e quem chama NAO sobrescreve nada quando a leitura falha.
A captura e silenciosa (v1): nao manda mensagem de confirmacao para
nao poluir a conversa — o teste e perguntar "o que eu guardei hoje?".
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

NOTAS_CHAVE = "memoria/notas.json"
NOTAS_MAX_ITENS = 500
NOTAS_MAX_BYTES = 256 * 1024
NOTAS_MAX_TEXTO = 500

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo. O bot usa
# ZoneInfo("America/Sao_Paulo"); o resultado e o mesmo offset.
BRASILIA = timezone(timedelta(hours=-3))

__all__ = [
    "NOTAS_CHAVE", "NOTAS_MAX_ITENS", "NOTAS_MAX_BYTES",
    "carregar_notas", "salvar_notas", "vale_guardar",
    "extrair_nota", "guardar_nota", "guardar_nota_auto",
    "listar_notas_hoje", "buscar_notas",
]


# ---------------------------------------------------------------------------
# Utilidades de tempo / texto
# ---------------------------------------------------------------------------

def _para_dt(agora):
    """Aceita datetime, epoch ou None -> datetime ciente (Brasilia)."""
    if agora is None:
        return datetime.now(BRASILIA)
    if isinstance(agora, datetime):
        return agora if agora.tzinfo is not None else agora.replace(tzinfo=BRASILIA)
    if isinstance(agora, (int, float)):
        return datetime.fromtimestamp(agora, tz=BRASILIA)
    raise TypeError("agora deve ser datetime, epoch ou None")


def _normalizar_txt(texto):
    """Minusculas, sem acentos, espacos colapsados (so para comparacao)."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texto).strip()


# ---------------------------------------------------------------------------
# Detector autonomo — o que vale guardar (sem palavra magica)
# ---------------------------------------------------------------------------

# Ideia: vale mesmo em forma de pergunta ("e se a gente fizesse...?").
_IDEIA = (
    r"\bideia\b",
    r"\btive uma ideia\b",
    r"\bpensei em\b",
    r"\bque tal\b",
    r"\be se (a gente|eu)\b",
    r"\bseria bom\b",
)

# Pedido explicito de memoria (frase natural, nao palavra magica).
_MEMORIA_EXPLICITA = (
    r"\blembra (disso|disto|isso|isto)\b",
    r"\blembra que\b",
    r"\blembra de\b",
    r"\bnao (esquece|esquecer)\b",
    r"\bnao posso esquecer\b",
    r"\banota (ai|isso|aqui|pra mim|para mim)\b",
    r"\bguarda (isso|isto|ai|aqui)\b",
    r"\bmarca ai\b",
    r"\bdeixa (anotado|guardado|registrado)\b",
    r"\bmemoriza\b",
    r"\bme lembra\b",
)

# Tarefa / compromisso futuro.
_TAREFA = (
    r"\bpreciso\b",
    r"\btenho que\b",
    r"\btenho de\b",
    r"\bvou (fazer|testar|comprar|ligar|ver|tentar|olhar|conferir|"
    r"resolver|mandar|pedir|levar|buscar)\b",
    r"\b(pra|para) fazer\b",
    r"\bdepois eu (faco|vou|vejo)\b",
    r"\bamanha (eu )?vou\b",
)

# Fato que ele afirmou.
_FATO = (
    r"\bimportante\b",
    r"\b(pra|so pra) constar\b",
    r"\banota que\b",
)

# Pergunta: palavra de pergunta no inicio, ou "?" no fim.
_PERGUNTA_INICIO = (
    r"^(o que|qual|quais|quando|onde|como|por ?que|porque|quanto|"
    r"quantos|quem|de onde|pra que|para que)\b"
)

# Saudacao / papo furado (mensagem inteira).
_PAPO_FURADO = (
    r"^(oi|ola|bom dia|boa tarde|boa noite|tudo bem|tudo bom|beleza|"
    r"valeu|obrigado|obrigada|ok|blz|sim|nao|claro|pode ser|show|top"
    r"|entendi|certo|fechado)\b[.!?]*$"
)

# Comando no inicio (trader / Spotify / Google): o ramo do assistente
# nem ve a maioria (tratar_update casa antes), mas o detector nao
# guarda comando mesmo se chegar aqui.
_COMANDO_INICIO = (
    r"^(saldo|status trade|relatorio|pausar trade|retomar trade|"
    r"vetos|regras|licoes|trades|posicoes|toca|tocar|pausa|pausar|"
    r"volume|pula|pular|volta|voltar)\b"
)


def vale_guardar(texto):
    """(bool, motivo|None). Decide se a frase vale virar nota.

    Ordem: curto/comando/papo -> ideia (vale ate como pergunta) ->
    pergunta -> memoria explicita -> tarefa -> fato. Sem LLM.
    """
    n = _normalizar_txt(texto)
    if not n or len(n) < 15:
        return False, None
    if re.search(_COMANDO_INICIO, n):
        return False, None
    if re.fullmatch(_PAPO_FURADO, n):
        return False, None
    for padrao in _IDEIA:
        if re.search(padrao, n):
            return True, "ideia"
    if n.endswith("?") or re.search(_PERGUNTA_INICIO, n):
        return False, None
    for padrao in _MEMORIA_EXPLICITA:
        if re.search(padrao, n):
            return True, "lembrar"
    for padrao in _TAREFA:
        if re.search(padrao, n):
            return True, "tarefa"
    for padrao in _FATO:
        if re.search(padrao, n):
            return True, "fato"
    return False, None


# Prefixos que a extracao tira (a nota fica so com o conteudo). Tarefa
# ("preciso ...", "vou ...") NAO e tirada: a frase inteira e a nota.
# Uma so string (concatenacao implicita): o padrao casa no texto
# NORMALIZADO (sem acento) e a extracao corta o mesmo numero de
# palavras no texto original.
_PREFIXOS_EXTRAIR = (
    r"^(?:zeus\s*[:,]?\s*)?"
    r"(?:anota (?:ai|isso|aqui|pra mim|para mim)|guarda (?:isso|isto|ai|aqui)"
    r"|lembra (?:disso|disto|isso|isto|de|que)|me lembra (?:de )?"
    r"|marca ai|deixa (?:anotado|guardado|registrado)|memoriza"
    r"|registra (?:isso|ai|aqui)?|ideia|tive uma ideia|pensei em"
    r"|que tal|e se (?:a gente|eu)|seria bom|importante"
    r"|(?:so )?pra constar|anota que|nao (?:esquece|esquecer)"
    r"|nao posso esquecer)\s*[:\-–]?\s*"
)


def extrair_nota(texto):
    """O conteudo da nota (sem o prefixo de memoria/ideia/fato), ou
    None quando nao sobra nada ("anota ai" sozinho nao tem o que
    guardar — o "ai" aponta para o turno anterior)."""
    if texto is None:
        return None
    resto = re.sub(r"\s+", " ", str(texto)).strip()
    if not resto:
        return None
    # Casa o prefixo no texto normalizado (sem acento) e corta o mesmo
    # numero de palavras no texto original (a normalizacao preserva
    # as palavras, so tira acento/maiuscula).
    resto_norm = _normalizar_txt(resto)
    m_norm = re.match(_PREFIXOS_EXTRAIR, resto_norm)
    if m_norm:
        n_palavras = len(m_norm.group(0).split())
        partes = resto.split(" ")
        resto = " ".join(partes[n_palavras:])
    resto = resto.strip(" :-\u2013")
    resto = re.sub(r"\s+", " ", resto).strip()
    if not resto or len(resto) < 3:
        return None
    return resto[:NOTAS_MAX_TEXTO].strip()


# ---------------------------------------------------------------------------
# B2 — carregar / salvar (mesmo contrato de carregar_gastos)
# ---------------------------------------------------------------------------

def _validar_entrada(nota):
    """Entrada valida ou None (malformada e descartada na leitura)."""
    if not isinstance(nota, dict):
        return None
    texto = str(nota.get("texto") or "").strip()
    if not texto:
        return None
    data = str(nota.get("data") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        return None
    return {"ts": str(nota.get("ts") or ""),
            "data": data,
            "texto": texto[:NOTAS_MAX_TEXTO],
            "origem": str(nota.get("origem") or "")[:20],
            "auto": bool(nota.get("auto", True))}


def carregar_notas(b2_get, b2_existe):
    """(lista, erro). erro=True = B2 ilegivel (existe mas nao leu, ou
    JSON corrompido): quem chama NAO sobrescreve e tenta de novo
    depois. Lista vazia + erro=False = nunca houve nota."""
    try:
        bruto = b2_get(NOTAS_CHAVE)
    except Exception:
        return [], True
    if bruto is None:
        try:
            existe = bool(b2_existe(NOTAS_CHAVE))
        except Exception:
            return [], True  # nem listar conseguiu: trata como erro
        if existe:
            return [], True
        return [], False
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return [], True
    if isinstance(dados, dict) and isinstance(dados.get("notas"), list):
        lista = dados["notas"]
    elif isinstance(dados, list):
        lista = dados
    else:
        return [], True
    validos = []
    for nota in lista:
        v = _validar_entrada(nota)
        if v is not None:
            validos.append(v)
    return validos, False


def salvar_notas(b2_put, notas):
    """True so quando o B2 confirmou a escrita. Mantem as 500 entradas
    mais novas e respeita o teto de 256 KB (corta as mais antigas ate
    caber). Aceita b2_put que devolve bool (bot) ou (bool, msg) (app)."""
    try:
        lista = [dict(n) for n in (list(notas or [])[-NOTAS_MAX_ITENS:])]
        dados = json.dumps({"notas": lista}, ensure_ascii=False).encode("utf-8")
        while len(dados) > NOTAS_MAX_BYTES and lista:
            lista.pop(0)
            dados = json.dumps({"notas": lista},
                               ensure_ascii=False).encode("utf-8")
        if len(dados) > NOTAS_MAX_BYTES:
            return False
        resultado = b2_put(NOTAS_CHAVE, dados)
        if isinstance(resultado, tuple):
            resultado = resultado[0]
        return bool(resultado)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Guardar / consultar
# ---------------------------------------------------------------------------

def guardar_nota(b2_get, b2_existe, b2_put, texto, agora=None,
                 origem="telegram", auto=True):
    """(ok, mensagem). Guarda a nota (conteudo extraido). Duplicata
    do mesmo texto normalizado no mesmo dia nao salva de novo.
    Nunca promete sem escrita confirmada."""
    agora_dt = _para_dt(agora)
    conteudo = extrair_nota(texto)
    if conteudo is None:
        return (False, "Não consegui extrair o que guardar da sua "
                       "mensagem. Fala a nota de novo, por favor.")
    notas, erro = carregar_notas(b2_get, b2_existe)
    if erro:
        return (False, "Não consegui ler suas notas no B2 agora — "
                       "não guardei nada para não perder o que já existe. "
                       "Tenta de novo em um minuto.")
    hoje = agora_dt.date().isoformat()
    norm_novo = _normalizar_txt(conteudo)
    for n in notas:
        if (n.get("data") == hoje
                and _normalizar_txt(n.get("texto")) == norm_novo):
            return (False, "Isso já está guardado hoje.")
    novo = {"ts": agora_dt.isoformat(timespec="seconds"),
            "data": hoje,
            "texto": conteudo,
            "origem": origem,
            "auto": bool(auto)}
    notas.append(novo)
    if not salvar_notas(b2_put, notas):
        return (False, "Não consegui salvar a nota no B2 agora. "
                       "Tenta de novo em um minuto.")
    return (True, "Guardei: %s" % conteudo)


def guardar_nota_auto(b2_get, b2_existe, b2_put, texto, agora=None,
                      origem="telegram"):
    """Captura autonoma: (salvou, motivo|None). So salva quando
    ``vale_guardar`` diz que vale; fora isso, silencio — (False, None)
    sem tocar no B2. Nunca levanta."""
    try:
        vale, motivo = vale_guardar(texto)
    except Exception:
        return False, None
    if not vale:
        return False, None
    try:
        ok, _msg = guardar_nota(b2_get, b2_existe, b2_put, texto,
                                agora=agora, origem=origem, auto=True)
    except Exception:
        return False, None
    if not ok:
        return False, None
    return True, motivo


def listar_notas_hoje(b2_get, b2_existe, agora=None):
    """(ok, mensagem). Notas de hoje, da mais nova para a mais antiga
    (max 10 na tela). Dia vazio responde honesto, sem inventar."""
    agora_dt = _para_dt(agora)
    notas, erro = carregar_notas(b2_get, b2_existe)
    if erro:
        return (False, "Não consegui ler suas notas no B2 agora. "
                       "Tenta de novo em um minuto.")
    hoje = agora_dt.date().isoformat()
    do_dia = [n for n in notas if n.get("data") == hoje]
    if not do_dia:
        return (True, "Você não guardou nada hoje.")
    do_dia = sorted(do_dia, key=lambda n: n.get("ts") or "", reverse=True)
    linhas = ["O que você guardou hoje:"]
    for n in do_dia[:10]:
        try:
            hora = (n.get("ts") or "")[11:16]
        except Exception:
            hora = ""
        linhas.append("• %s — %s" % (hora or "??:??", n.get("texto")))
    if len(do_dia) > 10:
        linhas.append("... e mais %d nota(s) de hoje." % (len(do_dia) - 10))
    return (True, "\n".join(linhas))


def buscar_notas(b2_get, b2_existe, termo, agora=None):
    """(ok, mensagem). Busca por palavra (sem acento, substring) em
    todas as notas, da mais nova para a mais antiga (max 10 na tela).
    Sem termo, pede o termo. Sem achado, responde honesto."""
    _agora_dt = _para_dt(agora)
    termo_norm = _normalizar_txt(termo).strip(" .!?,;:")
    if not termo_norm or len(termo_norm) < 2:
        return (False, "Buscar o quê nas suas notas? Ex.: "
                       "\"o que eu tinha anotado sobre spotify?\"")
    notas, erro = carregar_notas(b2_get, b2_existe)
    if erro:
        return (False, "Não consegui ler suas notas no B2 agora. "
                       "Tenta de novo em um minuto.")
    achados = [n for n in notas
               if termo_norm in _normalizar_txt(n.get("texto"))]
    if not achados:
        return (True, "Não achei nada nas suas notas sobre '%s'."
                % (str(termo or "").strip()[:60]))
    achados = sorted(achados, key=lambda n: n.get("ts") or "", reverse=True)
    n_total = len(achados)
    linhas = ["Achei %d nota(s) sobre '%s':"
              % (n_total, str(termo or "").strip()[:60])]
    for n in achados[:10]:
        try:
            data = (n.get("data") or "")[5:]
            data = "%s/%s" % (data[3:5], data[:2]) if len(data) == 5 else data
        except Exception:
            data = ""
        linhas.append("• %s — %s" % (data or "??:??", n.get("texto")))
    if n_total > 10:
        linhas.append("... e mais %d nota(s)." % (n_total - 10))
    return (True, "\n".join(linhas))


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_notas.py) — B2 em memoria, sem rede.
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda o autoteste interno e devolve 0 se tudo passar."""
    ok = True

    def _check(nome, cond):
        nonlocal ok
        print("[%s] %s" % ("PASS" if cond else "FAIL", nome))
        if not cond:
            ok = False

    agora = datetime(2026, 12, 11, 10, 15, tzinfo=BRASILIA)  # sexta

    # -- Detector: guarda --
    _check("ideia guarda",
           vale_guardar("tive uma ideia: um bot que guarda notas sozinho")[0])
    _check("ideia em forma de pergunta guarda",
           vale_guardar("e se a gente fizesse um bot que guarda notas?")[0])
    _check("'seria bom' guarda",
           vale_guardar("seria bom ter um botao de notas no app")[0])
    _check("'anota ai' guarda",
           vale_guardar("anota ai: testar o volume do spotify no carro")[0])
    _check("'lembra disso' guarda",
           vale_guardar("lembra disso, o pons rompeu 0,1043")[0])
    _check("'nao esquece' guarda",
           vale_guardar("nao esquece de testar o volume amanha")[0])
    _check("'preciso' guarda",
           vale_guardar("preciso testar o volume do spotify no carro")[0])
    _check("'vou testar' guarda",
           vale_guardar("vou testar o volume do spotify amanha")[0])
    _check("'importante' guarda",
           vale_guardar("importante: o pons rompeu o suporte 0,1043")[0])
    _check("'me lembra' guarda (vira nota + lembrete)",
           vale_guardar("me lembra de ligar pro joao amanha as 9h")[0])
    # -- Detector: NAO guarda --
    _check("pergunta nao guarda",
           not vale_guardar("o que eu guardei hoje?")[0])
    _check("pergunta sobre tema nao guarda",
           not vale_guardar("o que e uma nota?")[0])
    _check("saudacao nao guarda",
           not vale_guardar("bom dia, tudo bem?")[0])
    _check("'faz isso' sozinho nao guarda",
           not vale_guardar("faz isso")[0])
    _check("frase curta nao guarda",
           not vale_guardar("anota ai")[0])
    _check("comando trader nao guarda",
           not vale_guardar("saldo")[0])
    _check("comando spotify nao guarda",
           not vale_guardar("toca um quilo")[0])
    _check("conversa normal nao guarda",
           not vale_guardar("o bitcoin subiu bastante hoje")[0])
    _check("'voce lembra que X?' nao guarda (pergunta)",
           not vale_guardar("voce lembra que o pons rompeu?")[0])

    # -- Extracao --
    _check("extrai sem prefixo",
           extrair_nota("anota ai: testar o volume do spotify no carro")
           == "testar o volume do spotify no carro")
    _check("extrai ideia",
           extrair_nota("tive uma ideia: um bot que guarda notas sozinho")
           == "um bot que guarda notas sozinho")
    _check("tarefa fica inteira",
           extrair_nota("preciso testar o volume do spotify no carro")
           == "preciso testar o volume do spotify no carro")
    _check("'anota ai' sozinho -> None",
           extrair_nota("anota ai") is None)

    b2 = {}

    def _get(chave):
        return b2.get(chave)

    def _existe(chave):
        return chave in b2

    def _put(chave, dados):
        b2[chave] = dados
        return True

    # -- Captura autonoma --
    _salvou, _mot = guardar_nota_auto(
        _get, _existe, _put,
        "tive uma ideia: um bot que guarda notas sozinho", agora)
    _check("auto-captura salva ideia", _salvou and _mot == "ideia")
    _salvou, _mot = guardar_nota_auto(
        _get, _existe, _put, "o que eu guardei hoje?", agora)
    _check("auto-captura ignora pergunta", not _salvou)
    _salvou, _mot = guardar_nota_auto(
        _get, _existe, _put, "bom dia, tudo bem?", agora)
    _check("auto-captura ignora saudacao", not _salvou)
    _ok, msg = guardar_nota(
        _get, _existe, _put,
        "anota ai: testar o volume do spotify no carro", agora,
        auto=False)
    _check("guardar explicito salva", _ok and "Guardei" in msg
           and "testar o volume" in msg)
    _ok, msg = guardar_nota(
        _get, _existe, _put,
        "anota ai: testar o volume do spotify no carro", agora,
        auto=False)
    _check("duplicata no mesmo dia nao salva de novo", not _ok)
    _salvou, _mot = guardar_nota_auto(
        _get, _existe, _put, "preciso comprar pao amanha", agora)
    _check("auto-captura salva tarefa", _salvou and _mot == "tarefa")

    # -- Consulta --
    _ok, msg = listar_notas_hoje(_get, _existe, agora)
    _check("listar hoje traz 3 notas",
           _ok and msg.count("•") == 3 and "testar o volume" in msg
           and "bot que guarda notas" in msg and "comprar pao" in msg)
    _ok, msg = buscar_notas(_get, _existe, "spotify", agora)
    _check("buscar 'spotify' acha 1",
           _ok and "1 nota" in msg and "testar o volume" in msg)
    _ok, msg = buscar_notas(_get, _existe, "volume", agora)
    _check("buscar 'volume' acha 1 (substring, sem acento)",
           _ok and "1 nota" in msg)
    _ok, msg = buscar_notas(_get, _existe, "bitcoin", agora)
    _check("buscar sem achado responde honesto",
           _ok and "Não achei nada" in msg and "R$" not in msg)
    _ok, msg = buscar_notas(_get, _existe, "", agora)
    _check("buscar sem termo pede o termo", not _ok and "Buscar o quê" in msg)

    # B2 ilegivel nunca vira "ausente" nem apaga nada.
    def _get_erro(chave):
        raise RuntimeError("b2 fora")

    _ok, msg = listar_notas_hoje(_get_erro, _existe, agora)
    _check("B2 ilegivel na consulta -> erro honesto",
           not _ok and "Não consegui ler" in msg)
    _salvou, _mot = guardar_nota_auto(
        _get_erro, _existe, _put, "tive uma ideia: teste", agora)
    _check("B2 ilegivel na captura -> nao salva, nao levanta",
           not _salvou)

    # Retencao: 501 entradas, a mais antiga cai.
    b2.clear()
    for i in range(501):
        guardar_nota(_get, _existe, _put,
                     "preciso fazer teste%d" % i, agora)
    lista, erro = carregar_notas(_get, _existe)
    _check("retencao 500 (501a nota derruba a mais antiga)",
           (not erro) and len(lista) == 500
           and lista[0]["texto"].endswith("teste1")
           and lista[-1]["texto"].endswith("teste500"))
    print("-" * 70)
    print("autoteste zeus_notas: %s" % ("OK" if ok else "FALHOU"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
