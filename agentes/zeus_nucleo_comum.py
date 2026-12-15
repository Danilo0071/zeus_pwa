# zeus_nucleo_comum.py — nucleo comum bot/app (Buffy 15/12).
# Funcoes identicas em bot_telegram_loop.py e app.py, agora num modulo so.
# So entra aqui funcao autocontida (builtins + json/re/time): o fechamento de
# dependencias foi provado por AST. Corpo igual ao original; equivalencia presa
# por hash em tests/test_nucleo_comum.py.
import json
import re
import time

def _atr_pct(candles, n=14):
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i][1], candles[i][2], candles[i - 1][3]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n or candles[-1][3] <= 0:
        return None
    return (sum(trs[-n:]) / n) / candles[-1][3] * 100.0

def _decimais_de_passo(x):
    s = f"{float(x):.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0

def _ema(valores, n):
    k = 2.0 / (n + 1.0)
    e = valores[0]
    for v in valores[1:]:
        e = v * k + e * (1.0 - k)
    return e

def _ema200_e_cruzamentos(c1h, janela=24):
    """(EMA200 de 1h, nº de vezes que o preço cruzou a EMA200 nas últimas `janela` horas). (None, 0) sem histórico."""
    if len(c1h) < 200 + janela:
        return None, 0
    k = 2.0 / 201.0
    e = sum(c1h[:200]) / 200.0
    serie = []
    for v in c1h[200:]:
        e = v * k + e * (1.0 - k)
        serie.append(e)
    ult = c1h[-janela:]
    lado_prev, cruz = None, 0
    for v, em in zip(ult, serie[-janela:]):
        lado_atual = 1 if v > em else -1
        if lado_prev is not None and lado_atual != lado_prev:
            cruz += 1
        lado_prev = lado_atual
    return serie[-1], cruz

def _feat_buckets(score, vol, atr, rsi, hora, simbolo, lado):
    """Regime do trade em cada dimensão: {dimensão: nome}. Dimensões sem dado ficam de fora."""
    d = {}
    if score is not None:
        d["score"] = "score 2" if abs(int(score)) <= 2 else "score 3+"
    if vol is not None:
        d["volume"] = "volume baixo (<1.0)" if float(vol) < 1.0 else "volume alto (>=1.0)"
    if atr is not None:
        d["atr"] = "ATR baixo (<0.35%)" if float(atr) < 0.35 else "ATR alto (>=0.35%)"
    if rsi is not None:
        r = float(rsi) if lado == "LONG" else 100.0 - float(rsi)  # espelhado para SHORT
        d["rsi"] = "RSI frio (<55)" if r < 55 else ("RSI médio (55-65)" if r < 65 else "RSI quente (>=65)")
    if hora is not None:
        h0 = int(hora) // 6 * 6
        d["hora"] = f"UTC {h0:02d}-{h0 + 6:02d}h"
    if simbolo:
        d["par"] = str(simbolo)
    if lado:
        d["lado"] = lado
    return d

def _liq(t):
    return float(t.get("liquido") or 0.0)

def _lote_padrao(numero=1):
    return {"lote_numero": numero, "lucro_liquido_lote_atual": 0.0, "trades": [], "iniciado_em": int(time.time())}

def _modelo_gemini_valido_para_texto(nome):
    n = nome.lower()
    bloqueados = ("tts", "image", "audio", "realtime", "live", "embedding", "veo", "imagen")
    if any(b in n for b in bloqueados):
        return False
    return any(tag in n for tag in ("flash", "pro", "neon", "hydrogen", "carbon", "argon"))

def _nome_direcao(lado):
    """BUY -> LONG, SELL -> SHORT (a ordem enviada à Binance continua BUY/SELL)."""
    return {"BUY": "LONG", "SELL": "SHORT"}.get(lado, "WAIT")

def _num(v, casas=2):
    try:
        return f"{float(v):,.{casas}f}"
    except (TypeError, ValueError):
        return "-"

def _pct_stop_liquido(pos, stop_liq, comp):
    """Converte o stop líquido (USDT) em % sobre a preço de entrada, para espelhar o stop na Binance."""
    bruto_no_stop = stop_liq + comp["taxa_entrada"] + comp["taxa_saida_est"] + comp["funding"]
    base = abs(pos["qtd"]) * pos["entrada"]
    return bruto_no_stop / base * 100.0 if base > 0 else None

def _preco_nivel(entrada, direcao, nivel_pct):
    """Preço correspondente a um nível de resultado em % (positivo = lucro, negativo = prejuízo) para a direção."""
    return entrada * (1.0 + direcao * nivel_pct / 100.0)

def _recortar_em_frases(texto, limite=300):
    """Resume em frases COMPLETAS e úteis (nunca corta no meio): tira markdown, títulos, numeração, 'persona',
    frases de enrolação ('guia', 'siga este...') e frases-título com vários ':'. Sem frase boa devolve ''."""
    t = re.sub(r"-{2,}|={2,}", " ", str(texto or ""))
    t = re.sub(r"\s+", " ", re.sub(r"[#*`>_]+", " ", t)).strip()
    t = re.sub(r"\s+\d+\.?$", "", t).strip()                                   # numeração solta no fim
    t = re.sub(r"^(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{2,}[\s,/()\-–]*)+:\s*", "", t)              # título em caixa alta: "GUIA X:"
    t = re.sub(r"(?:\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-ZÁÉÍÓÚÂÊÔÃÕÇ\-]*\b[\s,:/()\-–]*){3,}", " ", t)  # trecho de título em CAIXA ALTA
    t = re.sub(r"\b\d+\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])", "", t)                        # "1. Título"
    t = re.sub(r"\b(vs|ex|etc|aprox|obs|máx|mín|ref|fig|cap)\.", lambda m: m.group(1) + "\x00", t, flags=re.I)
    if not t:
        return ""
    frases = [f for f in re.split(r"(?<=[.!?])\s+", t) if f]

    def _lixo(fr):
        letras = [c for c in fr if c.isalpha()]
        caixa_alta = len(letras) > 12 and sum(c.isupper() for c in letras) / len(letras) > 0.6
        enrolacao = re.search(r"\b(guia|siga este|aqui est[aá]|a seguir|neste guia|ou[cç]a)\b|^eu sou", fr, re.I)
        return bool(caixa_alta or enrolacao or fr.count(":") >= 2)

    def _sem_rotulo(fr):  # "Alavancagem Segura e Margem: Texto..." -> "Texto..."
        m = re.match(r"^([^.:]{3,80}):\s+(?=\S)", fr)
        if m:
            palavras = [w for w in m.group(1).split() if len(w) > 3]
            if palavras and sum(w[0].isupper() for w in palavras) / len(palavras) >= 0.6:
                return fr[m.end():]
        return fr

    boas = [_sem_rotulo(f) for f in frases if not _lixo(f)]
    boas = [f for f in boas if f]
    if len(frases) == 1 and len(boas) == 1 and len(boas[0]) <= limite:  # nota curta e completa
        return boas[0].replace("\x00", ".").rstrip()
    saida = ""
    for fr in boas:
        if fr[-1] not in ".!?":  # inclui abreviação no fim ("vs.") ou texto truncado: descarta
            break
        cand = (saida + " " + fr).strip()
        if len(cand) > limite and saida:
            break
        saida = cand
        if len(saida) >= limite:
            break
    return saida.replace("\x00", ".")

def _registrar_wait(log_acao, motivo, preco):
    """Log de WAIT local (o log por arquivo no B2 foi removido pela REGRA B2)."""
    log(f"[Trade] Aguardando (WAIT) em {preco}: {motivo}")

def _rsi(fechamentos, n=14):
    if len(fechamentos) < n + 1:
        return None
    ganhos = perdas = 0.0
    for i in range(1, n + 1):
        d = fechamentos[i] - fechamentos[i - 1]
        ganhos += max(d, 0.0)
        perdas += max(-d, 0.0)
    mg, mp = ganhos / n, perdas / n
    for i in range(n + 1, len(fechamentos)):
        d = fechamentos[i] - fechamentos[i - 1]
        mg = (mg * (n - 1) + max(d, 0.0)) / n
        mp = (mp * (n - 1) + max(-d, 0.0)) / n
    if mp == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + mg / mp)

def _seguro(fn, *args, **kwargs):
    """Executa uma rotina auxiliar sem nunca derrubar o ciclo de trade."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        log(f"[Proteção] Erro em {getattr(fn, '__name__', 'rotina')}: {e}")
        return None

def extrair_json(texto):
    """Extrai um objeto JSON mesmo que a IA devolva ```json ... ``` ou texto em volta."""
    if not texto:
        return None
    try:
        return json.loads(texto)
    except Exception:
        pass
    try:
        ini, fim = texto.find("{"), texto.rfind("}")
        if ini != -1 and fim > ini:
            return json.loads(texto[ini:fim + 1])
    except Exception:
        pass
    return None

def log(msg):
    print(msg, flush=True)
