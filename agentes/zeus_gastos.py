"""Gastos do usuario ("anota meus gastos") — anotar e consultar por voz/chat.

Modulo stdlib (sem dependencias do repo): o bot (bot_telegram_loop.py)
e o app (app.py) importam de forma tolerante e injetam o B2. Nada aqui
toca em rede, B2 ou LLM diretamente — o autoteste usa B2 em memoria.

Contrato B2 (b2_get / b2_existe / b2_put) — o mesmo de
``agentes/zeus_rotina_forte.py``::
  b2_get(chave) -> bytes|str|dict|None (None = ausente OU ilegivel)
  b2_existe(chave) -> bool (True = o arquivo existe no B2)
  b2_put(chave, dados_bytes) -> bool | (bool, msg)
    (o bot devolve bool — ``_assistente_b2_put``; o app devolve
    (bool, msg) — ``zf_b2_put_v2``. ``salvar_gastos`` aceita os dois.)

Chave: ``memoria/gastos.json`` (allowlist REGRA-B2, TTL de leitura 300 s).
Uma entrada (append-only, as 500 mais novas sao mantidas)::

    {"ts": "2026-12-09T10:15:00-03:00", "data": "2026-12-09",
     "valor": 45.0, "categoria": "mercado",
     "descricao": "anota R$ 45 no mercado", "origem": "telegram"}

Periodos (dias civis em America/Sao_Paulo, -03): hoje, ontem, essa
semana (segunda a domingo) e esse mes (mes civil). Sem periodo na
pergunta, vale hoje. Periodo nao suportado ("semana passada") nao e
adivinhado: a consulta responde pedindo um dos quatro periodos.

v1 NAO tem editar/apagar gasto — so anotar e consultar. B2 ilegivel
NUNCA vira "ausente": ``carregar_gastos`` distingue os dois casos com
``b2_existe`` e quem chama NAO sobrescreve nada quando a leitura falha.
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

GASTOS_CHAVE = "memoria/gastos.json"
GASTOS_MAX_ITENS = 500
GASTOS_MAX_BYTES = 256 * 1024
GASTOS_MAX_VALOR = 1000000.0

# Brasilia nao tem horario de verao desde 2019: UTC-3 fixo. O bot usa
# ZoneInfo("America/Sao_Paulo"); o resultado e o mesmo offset.
BRASILIA = timezone(timedelta(hours=-3))

__all__ = [
    "GASTOS_CHAVE", "GASTOS_MAX_ITENS", "GASTOS_MAX_BYTES",
    "carregar_gastos", "salvar_gastos", "anotar_gasto",
    "consultar_gastos", "parse_gasto", "totais_periodo",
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


def _normalizar_manter_virgula(texto):
    """Como _normalizar_txt, mas mantendo a virgula: "45,50" nao vira
    "45 50". Mesmo idioma de _normalizar_manter_virgula em
    agentes/zeus_intencoes.py (parser de valor dos alertas de preco)."""
    if texto is None:
        return ""
    texto = str(texto).lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = "".join(
        c if (c.isalnum() or c in "./:-_" or c == "," or c.isspace())
        else " "
        for c in texto
    )
    texto = re.sub(r"\s+", " ", texto).strip()
    texto = texto.strip("!?,;:()[]{}\"'")
    texto = texto.rstrip(".")
    return texto.strip()


def _fmt_brl(valor):
    """R$ em pt-BR, sempre com centavos: "R$ 45,00", "R$ 1.200,50".

    Agrupamento copiado de _fmt_usd (agentes/zeus_alertas_preco.py
    L89-112), com o prefixo trocado para "R$ " e os centavos sempre
    mostrados (a confirmacao de gasto sempre mostra "R$ 45,00", nunca
    "R$ 45").
    """
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return "R$ ?"
    txt = "%.2f" % v
    inteiro, dec = txt.split(".")
    dec = "," + dec
    neg = inteiro.startswith("-")
    if neg:
        inteiro = inteiro[1:]
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    return "R$ %s%s%s" % ("-" if neg else "", ".".join(grupos), dec)


# ---------------------------------------------------------------------------
# Numeros pt-BR (idioma de _numero_ptbr / _parse_valor_alerta, em
# agentes/zeus_intencoes.py — duplicado aqui para o modulo continuar
# autocontido, como _parse_numero_ptbr ja e duplicado em
# agentes/zeus_alertas_preco.py).
# ---------------------------------------------------------------------------

def _numero_ptbr(token):
    """Numero pt-BR: "100.000" -> 100000; "100,50" -> 100.5; "100.50" ->
    100.5 (ponto decimal quando o ultimo grupo tem 1-2 digitos).
    Devolve float ou None."""
    if not token or not re.fullmatch(r"[\d.,]+", token):
        return None
    if "," in token:
        inteiro, _, frac = token.rpartition(",")
        inteiro = inteiro.replace(".", "")
        try:
            return float("%s.%s" % (inteiro or "0", frac))
        except ValueError:
            return None
    if "." in token:
        partes = token.split(".")
        if len(partes) > 1 and len(partes[-1]) == 3:
            try:
                return float(token.replace(".", ""))
            except ValueError:
                return None
        try:
            return float(token)
        except ValueError:
            return None
    try:
        return float(token)
    except ValueError:
        return None


def _extrair_valor(segmento):
    """Valor no comeco do segmento: digitos ("100 mil", "1.200,50",
    "45,50") ou por extenso nao — so digitos (o extenso dos alertas
    nao se aplica a gasto). Devolve (valor, fim_consumido) ou
    (None, None). "100 mil" vale 100000; acima de R$ 1.000.000 e
    parse invalido (valor absurdo nao vira gasto)."""
    resto = (segmento or "").strip()
    m = re.match(r"(\d[\d.,]*)\s*(milhao|milhoes|bilhao|bilhoes|mil|k)?\b",
                 resto)
    if not m:
        return None, None
    valor = _numero_ptbr(m.group(1))
    if valor is None:
        return None, None
    mult = m.group(2)
    if mult in ("mil", "k"):
        valor *= 1000
    elif mult in ("milhao", "milhoes"):
        valor *= 1000000
    elif mult in ("bilhao", "bilhoes"):
        valor *= 1000000000
    fim = m.end()
    # "100 mil e 500": soma o resto depois do "e" (mesmo idioma do alerta).
    m2 = re.match(r"\s*e\s+(\d[\d.,]*)", resto[fim:])
    if m2:
        extra = _numero_ptbr(m2.group(1))
        if extra is not None:
            valor += extra
            fim += m2.end()
    if valor <= 0 or valor > GASTOS_MAX_VALOR:
        return None, None
    return valor, fim


# ---------------------------------------------------------------------------
# Parse do gasto ("anota R$ 45 no mercado", "gastei 120 de gasolina")
# ---------------------------------------------------------------------------

_VERBOS_GASTO = r"(?:anota|anotar|anote|gastei|gastar|gastou)"
_PREPOSICOES = ("no", "na", "nos", "nas", "do", "da", "dos", "das",
                "de", "em", "com", "para", "pra", "por")


def parse_gasto(texto, agora=None):
    """Extrai o gasto de uma frase. Devolve dict ou None (sem valor).

    {"valor": float, "categoria": str, "data": "YYYY-MM-DD",
     "ontem": bool, "preposicao": str}
    "preposicao" e so ajuda de exibicao ("no mercado" / "de gasolina")
    e NAO entra na entrada salva no B2. "ontem" no fim da frase joga
    o gasto para o dia anterior; sem ele, vale hoje. Sem categoria,
    vale "geral".
    """
    agora_dt = _para_dt(agora)
    nc = _normalizar_manter_virgula(texto)
    if not nc:
        return None
    m_verbo = re.search(r"\b" + _VERBOS_GASTO + r"\b", nc)
    if not m_verbo:
        return None
    resto_verbo = nc[m_verbo.end():]
    m_num = re.search(r"\d[\d.,]*", resto_verbo)
    if not m_num:
        return None
    # O valor tem que estar perto do verbo (ate 40 caracteres depois):
    # "anota ai que gastei 45" vale; "anota meu telefone 99999" tambem
    # casaria — limitacao conhecida da v1, ver RELATORIO.
    if m_num.start() > 40:
        return None
    segmento = resto_verbo[m_num.start():]
    valor, fim = _extrair_valor(segmento)
    if valor is None:
        return None
    resto = segmento[fim:].strip()
    ontem = False
    if re.search(r"\bontem\b", resto):
        ontem = True
        resto = re.sub(r"\bontem\b", " ", resto)
    resto = re.sub(r"\bhoje\b", " ", resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .!?,;:")
    # "30 reais de lanche": o "reais" nao e categoria.
    resto = re.sub(r"^(?:reais|real)\b\s*", "", resto)
    # Preposicao inicial ("no mercado", "de gasolina"): guarda para a
    # confirmacao ("Anotado: R$ 45,00 no mercado.") e tira da categoria.
    preposicao = ""
    palavras = resto.split(" ", 1)
    if palavras and palavras[0] in _PREPOSICOES:
        preposicao = palavras[0]
        resto = palavras[1] if len(palavras) > 1 else ""
        resto = resto.strip()
    categoria = (resto or "geral").strip().lower()
    categoria = re.sub(r"\s+", " ", categoria)[:60].strip() or "geral"
    data = (agora_dt.date() - timedelta(days=1)) if ontem else agora_dt.date()
    return {"valor": valor, "categoria": categoria,
            "data": data.isoformat(), "ontem": ontem,
            "preposicao": preposicao}


# ---------------------------------------------------------------------------
# Periodos (dias civis em America/Sao_Paulo)
# ---------------------------------------------------------------------------

_PERIODO_SEMANA = ("essa semana", "esta semana", "na semana", "semana")
_PERIODO_MES = ("esse mes", "este mes", "no mes", "mes")


def _periodo(texto, agora):
    """(rotulo, inicio_date, fim_date, categoria|None) ou None quando o
    periodo nao e um dos quatro suportados (ex.: "semana passada" —
    nao adivinhado: a consulta responde pedindo um periodo valido).

    Periodo detectado/removido por FRONTEIRA DE PALAVRA (\\b): match
    por substring corrompia a categoria ("mes" casava dentro de
    "mesmo" e virava filtro "mo"; "semana" casaria em "semanal").
    E "conta" NAO esta no esqueleto da pergunta: "conta de luz" e
    categoria, nao verbo — as frases "me conta" / "conta pra|para
    mim" sao removidas antes, como frases. "mesmo/mesma" tambem sai
    no esqueleto: e enchimento de pergunta ("quanto gastei mesmo?"),
    nunca categoria."""
    agora_dt = _para_dt(agora)
    n = _normalizar_txt(texto)
    hoje = agora_dt.date()
    if re.search(r"\b(passad[oa]s?|anterior|ultim[oa]s?|retrasad[oa]s?)\b", n):
        return None
    if re.search(r"\bontem\b", n):
        rotulo, inicio, fim = "ontem", hoje - timedelta(days=1), hoje - timedelta(days=1)
        resto = re.sub(r"\bontem\b", " ", n)
    elif any(re.search(r"\b" + re.escape(p) + r"\b", n)
             for p in _PERIODO_SEMANA):
        inicio = hoje - timedelta(days=hoje.weekday())  # segunda
        fim = inicio + timedelta(days=6)  # domingo
        rotulo = "essa semana"
        resto = n
        for p in _PERIODO_SEMANA:
            resto = re.sub(r"\b" + re.escape(p) + r"\b", " ", resto)
    elif any(re.search(r"\b" + re.escape(p) + r"\b", n)
             for p in _PERIODO_MES):
        inicio = hoje.replace(day=1)
        if hoje.month == 12:
            fim = hoje.replace(year=hoje.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            fim = hoje.replace(month=hoje.month + 1, day=1) - timedelta(days=1)
        rotulo = "esse mês"
        resto = n
        for p in _PERIODO_MES:
            resto = re.sub(r"\b" + re.escape(p) + r"\b", " ", resto)
    else:
        rotulo, inicio, fim = "hoje", hoje, hoje
        resto = re.sub(r"\bhoje\b", " ", n)
    # Categoria: tira as frases "me conta" / "conta pra|para mim"
    # ANTES do esqueleto — "conta" sozinho nao esta no esqueleto,
    # para "conta de luz" continuar sendo categoria.
    resto = re.sub(r"\bme conta\b", " ", resto)
    resto = re.sub(r"\bconta (pra|para) mim\b", " ", resto)
    resto = re.sub(r"\b(quanto|eu|gastei|gastou|gastos|gasto|total|soma|some|somar|me|diz|fala|mesmo|mesma|mesmos|mesmas)\b",
                   " ", resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .!?,;:")
    palavras = resto.split(" ", 1)
    if palavras and palavras[0] in _PREPOSICOES:
        resto = palavras[1] if len(palavras) > 1 else ""
        resto = (resto or "").strip()
    categoria = re.sub(r"\s+", " ", resto).strip() or None
    if categoria:
        categoria = categoria.lower()[:60].strip() or None
    return rotulo, inicio, fim, categoria


def totais_periodo(gastos, inicio, fim):
    """(total, {categoria: total}) das entradas com inicio <= data <= fim.
    inicio/fim sao date (ou "YYYY-MM-DD": ISO ordena lexicamente)."""
    if isinstance(inicio, str):
        inicio = inicio
    else:
        inicio = inicio.isoformat()
    if isinstance(fim, str):
        fim = fim
    else:
        fim = fim.isoformat()
    total = 0.0
    por_categoria = {}
    for g in (gastos or []):
        if not isinstance(g, dict):
            continue
        data = str(g.get("data") or "")
        if not (inicio <= data <= fim):
            continue
        try:
            valor = float(g.get("valor") or 0)
        except (TypeError, ValueError):
            continue
        total += valor
        cat = str(g.get("categoria") or "geral")
        por_categoria[cat] = por_categoria.get(cat, 0.0) + valor
    return total, por_categoria


# ---------------------------------------------------------------------------
# B2 — carregar / salvar (mesmo contrato de carregar_lembretes)
# ---------------------------------------------------------------------------

def _validar_entrada(g):
    """Entrada valida ou None (malformada e descartada na leitura)."""
    if not isinstance(g, dict):
        return None
    try:
        valor = float(g.get("valor"))
    except (TypeError, ValueError):
        return None
    if valor <= 0:
        return None
    data = str(g.get("data") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        return None
    categoria = str(g.get("categoria") or "geral").strip().lower() or "geral"
    return {"ts": str(g.get("ts") or ""),
            "data": data,
            "valor": valor,
            "categoria": categoria[:60],
            "descricao": str(g.get("descricao") or "")[:200],
            "origem": str(g.get("origem") or "")[:20]}


def carregar_gastos(b2_get, b2_existe):
    """(lista, erro). erro=True = B2 ilegivel (existe mas nao leu, ou
    JSON corrompido): quem chama NAO sobrescreve e tenta de novo
    depois. Lista vazia + erro=False = nunca houve gasto."""
    try:
        bruto = b2_get(GASTOS_CHAVE)
    except Exception:
        return [], True
    if bruto is None:
        try:
            existe = bool(b2_existe(GASTOS_CHAVE))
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
    if isinstance(dados, dict) and isinstance(dados.get("gastos"), list):
        lista = dados["gastos"]
    elif isinstance(dados, list):
        lista = dados
    else:
        return [], True
    validos = []
    for g in lista:
        v = _validar_entrada(g)
        if v is not None:
            validos.append(v)
    return validos, False


def salvar_gastos(b2_put, gastos):
    """True so quando o B2 confirmou a escrita. Mantem as 500 entradas
    mais novas e respeita o teto de 256 KB (corta as mais antigas ate
    caber). Aceita b2_put que devolve bool (bot) ou (bool, msg) (app)."""
    try:
        lista = [dict(g) for g in (list(gastos or [])[-GASTOS_MAX_ITENS:])]
        dados = json.dumps({"gastos": lista}, ensure_ascii=False).encode("utf-8")
        while len(dados) > GASTOS_MAX_BYTES and lista:
            lista.pop(0)
            dados = json.dumps({"gastos": lista},
                               ensure_ascii=False).encode("utf-8")
        if len(dados) > GASTOS_MAX_BYTES:
            return False
        resultado = b2_put(GASTOS_CHAVE, dados)
        if isinstance(resultado, tuple):
            resultado = resultado[0]
        return bool(resultado)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Anotar / consultar
# ---------------------------------------------------------------------------

def anotar_gasto(b2_get, b2_existe, b2_put, texto, agora=None,
                 origem="telegram"):
    """(ok, mensagem). Nunca promete sem escrita confirmada. A
    confirmacao traz o valor, a categoria e o total corrido do dia
    do gasto ("Hoje voce ja gastou R$ 78,50.")."""
    agora_dt = _para_dt(agora)
    parsed = parse_gasto(texto, agora_dt)
    if parsed is None:
        return (False, "Não entendi o valor do gasto. Ex.: "
                       "\"anota R$ 45 no mercado\" ou "
                       "\"gastei 120 de gasolina\".")
    gastos, erro = carregar_gastos(b2_get, b2_existe)
    if erro:
        return (False, "Não consegui ler seus gastos no B2 agora — "
                       "não anotei nada para não perder o que já existe. "
                       "Tenta de novo em um minuto.")
    novo = {"ts": agora_dt.isoformat(timespec="seconds"),
            "data": parsed["data"],
            "valor": parsed["valor"],
            "categoria": parsed["categoria"],
            "descricao": re.sub(r"\s+", " ", str(texto or "")).strip()[:200],
            "origem": origem}
    gastos.append(novo)
    if not salvar_gastos(b2_put, gastos):
        return (False, "Não consegui salvar o gasto no B2 agora. "
                       "Tenta de novo em um minuto.")
    total_dia = sum(float(g.get("valor") or 0) for g in gastos
                    if g.get("data") == parsed["data"])
    if parsed["data"] == agora_dt.date().isoformat():
        rotulo_dia = "Hoje"
    elif parsed["data"] == (agora_dt.date() - timedelta(days=1)).isoformat():
        rotulo_dia = "Ontem"
    else:
        rotulo_dia = "Em %s" % datetime.strptime(
            parsed["data"], "%Y-%m-%d").strftime("%d/%m")
    if parsed["categoria"] == "geral":
        primeira = "Anotado: %s." % _fmt_brl(parsed["valor"])
    else:
        prep = parsed.get("preposicao") or "de"
        primeira = "Anotado: %s %s %s." % (_fmt_brl(parsed["valor"]),
                                           prep, parsed["categoria"])
    msg = "%s %s você já gastou %s." % (primeira, rotulo_dia,
                                        _fmt_brl(total_dia))
    return (True, msg)


def consultar_gastos(b2_get, b2_existe, texto, agora=None):
    """(ok, mensagem). Total do periodo (+ quebra por categoria quando
    nao ha filtro); periodo vazio responde honestamente, sem inventar
    numero. ok=False so quando nao entendeu o periodo ou o B2 falhou.
    NOTA: a assinatura leva b2_existe (ao contrario do esboco inicial)
    porque carregar_gastos precisa dele para distinguir "nunca houve
    gasto" de "B2 ilegivel" — sem ele, erro viraria "voce nao gastou
    nada"."""
    agora_dt = _para_dt(agora)
    periodo = _periodo(texto, agora_dt)
    if periodo is None:
        return (False, "Não entendi o período. Pergunta por hoje, ontem, "
                       "essa semana ou esse mês — ex.: "
                       "\"quanto gastei essa semana?\".")
    rotulo, inicio, fim, categoria = periodo
    gastos, erro = carregar_gastos(b2_get, b2_existe)
    if erro:
        return (False, "Não consegui ler seus gastos no B2 agora. "
                       "Tenta de novo em um minuto.")
    if categoria:
        filtrados = [g for g in gastos
                     if _normalizar_txt(g.get("categoria"))
                     == _normalizar_txt(categoria)]
        total, _ = totais_periodo(filtrados, inicio, fim)
        n = len([g for g in filtrados
                 if inicio.isoformat() <= str(g.get("data") or "")
                 <= fim.isoformat()])
    else:
        total, por_categoria = totais_periodo(gastos, inicio, fim)
        n = len([g for g in gastos
                 if inicio.isoformat() <= str(g.get("data") or "")
                 <= fim.isoformat()])
    if total <= 0 or n == 0:
        if categoria:
            return (True, "Você não registrou gastos de %s %s."
                    % (categoria, rotulo))
        return (True, "Você não gastou nada %s." % rotulo)
    unidade = "gasto" if n == 1 else "gastos"
    if categoria:
        msg = ("Você gastou %s %s (%s) em %d %s."
               % (_fmt_brl(total), rotulo, categoria, n, unidade))
    else:
        msg = ("Você gastou %s %s em %d %s."
               % (_fmt_brl(total), rotulo, n, unidade))
        if len(por_categoria) > 1:
            linhas = sorted(por_categoria.items(),
                            key=lambda kv: kv[1], reverse=True)[:10]
            for cat, val in linhas:
                msg += "\n• %s: %s" % (cat, _fmt_brl(val))
    return (True, msg)


# ---------------------------------------------------------------------------
# Autoteste (python3 zeus_gastos.py) — B2 em memoria, sem rede.
# ---------------------------------------------------------------------------

def _autoteste():
    """Roda o autoteste interno e devolve 0 se tudo passar."""
    ok = True

    def _check(nome, cond):
        nonlocal ok
        print("[%s] %s" % ("PASS" if cond else "FAIL", nome))
        if not cond:
            ok = False

    agora = datetime(2026, 12, 9, 10, 15, tzinfo=BRASILIA)  # quarta
    _check("parse 'anota R$ 45 no mercado'",
           parse_gasto("anota R$ 45 no mercado", agora) == {
               "valor": 45.0, "categoria": "mercado",
               "data": "2026-12-09", "ontem": False, "preposicao": "no"})
    _check("parse 'gastei 120 de gasolina'",
           parse_gasto("gastei 120 de gasolina", agora)["categoria"] == "gasolina")
    _check("parse 'anota 30 reais de lanche'",
           parse_gasto("anota 30 reais de lanche", agora)["valor"] == 30.0)
    p = parse_gasto("anota 45,50 no mercado ontem", agora)
    _check("parse 'anota 45,50 no mercado ontem'",
           p["valor"] == 45.5 and p["data"] == "2026-12-08" and p["ontem"])
    _check("parse 'gastei 1.200,50 de conta de luz'",
           parse_gasto("gastei 1.200,50 de conta de luz", agora)["valor"] == 1200.5)
    _check("parse sem valor -> None",
           parse_gasto("anota ai meu gasto", agora) is None)
    _check("parse absurdo > 1M -> None",
           parse_gasto("gastei 2 milhoes de carro", agora) is None)
    _check("fmt R$ 1.200,50", _fmt_brl(1200.5) == "R$ 1.200,50")
    _check("fmt R$ 45,00", _fmt_brl(45) == "R$ 45,00")

    b2 = {}

    def _get(chave):
        return b2.get(chave)

    def _existe(chave):
        return chave in b2

    def _put(chave, dados):
        b2[chave] = dados
        return True

    _ok, msg = anotar_gasto(_get, _existe, _put, "anota R$ 45 no mercado", agora)
    _check("anotar confirma valor+categoria+total do dia",
           _ok and "R$ 45,00" in msg and "mercado" in msg
           and "R$ 45,00" in msg.split("já gastou")[-1])
    _ok, msg = anotar_gasto(_get, _existe, _put, "gastei 33,50 de lanche", agora)
    _check("segundo gasto soma o total do dia (R$ 78,50)",
           _ok and "R$ 78,50" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei hoje?", agora)
    _check("consulta hoje = R$ 78,50", _ok and "R$ 78,50" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei no mercado hoje?", agora)
    _check("consulta por categoria (mercado) = R$ 45,00",
           _ok and "R$ 45,00" in msg and "mercado" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei ontem?", agora)
    _check("periodo vazio responde honesto, sem numero",
           _ok and "não gastou nada" in msg and "R$" not in msg)
    _ok, msg = anotar_gasto(_get, _existe, _put,
                            "anota 10 no mercado ontem", agora)
    _check("gasto de ontem entra no ontem",
           _ok and "Ontem" in msg and "R$ 10,00" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei ontem?", agora)
    _check("consulta ontem = R$ 10,00", _ok and "R$ 10,00" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei essa semana?", agora)
    _check("consulta semana soma hoje+ontem = R$ 88,50",
           _ok and "R$ 88,50" in msg)
    _ok, msg = consultar_gastos(_get, _existe, "quanto gastei esse mês?", agora)
    _check("consulta mes = R$ 88,50", _ok and "R$ 88,50" in msg)

    # Retencao: 501 entradas, a mais antiga cai.
    b2.clear()
    for i in range(501):
        anotar_gasto(_get, _existe, _put, "gastei 1 de teste%d" % i, agora)
    lista, erro = carregar_gastos(_get, _existe)
    _check("retencao 500 (501o gasto derruba o mais antigo)",
           (not erro) and len(lista) == 500
           and lista[0]["descricao"].endswith("teste1")
           and lista[-1]["descricao"].endswith("teste500"))
    print("-" * 70)
    print("autoteste zeus_gastos: %s" % ("OK" if ok else "FALHOU"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_autoteste())
