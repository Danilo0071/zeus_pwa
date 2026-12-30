"""Ferramentas internas sem LLM: relogio, calculadora, clima, ouro, chaveiro, contato."""
import ast, json, re, time, unicodedata, urllib.request
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("America/Sao_Paulo")
except Exception:
    _TZ = None
def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))
def _resp(resposta, fonte, inicio):
    return {"resposta": resposta, "acao": "ferramenta_interna", "fonte": fonte, "llm": False, "tempo_ms": int((time.monotonic() - inicio) * 1000)}
def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Zeus/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))
def _calc(expr):
    expr = expr.replace(",", ".").replace("x", "*")
    arvore = ast.parse(expr, mode="eval")
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub): return -ev(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add): return a + b
            if isinstance(n.op, ast.Sub): return a - b
            if isinstance(n.op, ast.Mult): return a * b
            if isinstance(n.op, ast.Div): return a / b
            if isinstance(n.op, ast.Pow): return a ** b
            if isinstance(n.op, ast.Mod): return a % b
        raise ValueError("expressao nao permitida")
    return ev(arvore)
def _clima(texto_norm, inicio):
    pass
def _clima_real(texto_norm, inicio):
    url = "https://api.open-meteo.com/v1/forecast?latitude=-19.4682&longitude=-42.5367&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code&timezone=America%2FSao_Paulo&forecast_days=3"
    d = _get_json(url)
    cur, daily = d.get("current") or {}, d.get("daily") or {}
    if "depois de amanha" in texto_norm:
        i, rotulo = 2, "Depois de amanha"
    elif "amanha" in texto_norm:
        i, rotulo = 1, "Amanha"
    else:
        i, rotulo = 0, "Hoje"
    if rotulo == "Hoje" and "agora" in texto_norm:
        return _resp("Em Ipatinga agora faz %s graus, umidade de %s%% e vento de %s km/h. Fonte: Open-Meteo." % (cur.get("temperature_2m"), cur.get("relative_humidity_2m"), cur.get("wind_speed_10m")), "Open-Meteo", inicio)
    return _resp("%s em Ipatinga: minima de %s graus, maxima de %s graus e chance de chuva de %s%%. Fonte: Open-Meteo." % (rotulo, daily["temperature_2m_min"][i], daily["temperature_2m_max"][i], daily["precipitation_probability_max"][i]), "Open-Meteo", inicio)
def _ouro(inicio):
    try:
        d = _get_json("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=1d&interval=1d")
        v = d["chart"]["result"][0]["meta"]["regularMarketPrice"]
        if v:
            return _resp("O ouro esta cotado a US$ %s por onca troy agora. Fonte: Yahoo Finance (GC=F)." % v, "Yahoo Finance", inicio)
    except Exception:
        pass
    return _resp("Nao consegui confirmar a cotacao do ouro agora nas fontes publicas, Danilo. Nao vou inventar valor; tenta de novo em um minuto.", "cotacao_indisponivel", inicio)
def ferramenta_interna(texto, namespace=None, contexto=None):
    inicio = time.monotonic()
    t = _norm(texto)
    ns = namespace or {}
    if re.search(r"\b(que horas|horas sao|hora certa|data de hoje|que dia e hoje|dia da semana)\b", t):
        agora = datetime.now(_TZ) if _TZ else datetime.now()
        dias = ["segunda-feira", "terca-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sabado", "domingo"]
        return _resp("Agora são %s de %s, %s, no horário de Brasília." % (agora.strftime("%H:%M"), agora.strftime("%d/%m/%Y"), dias[agora.weekday()]), "relogio_interno", inicio)
    mp = re.search(r"quanto e\s+([0-9]+(?:[.,][0-9]+)?)\s*%\s*de\s+([0-9]+(?:[.,][0-9]+)?)", t)
    if mp:
        valor = float(mp.group(1).replace(",", ".")) * float(mp.group(2).replace(",", ".")) / 100
        valor = int(valor) if float(valor).is_integer() else round(valor, 4)
        r = _resp("%s%% de %s = %s." % (mp.group(1), mp.group(2), valor), "calculadora_interna", inicio); r["acao"] = "calculadora"; return r
    m = re.search(r"(?:quanto e|calcula|calcule|resultado de)\s+([0-9][0-9\s\+\-\*/x\(\),\.]*[0-9\)])", t)
    if m:
        try:
            valor = _calc(m.group(1).strip())
            valor = int(valor) if float(valor).is_integer() else round(float(valor), 4)
            r = _resp("%s = %s." % (m.group(1).strip(), valor), "calculadora_interna", inicio); r["acao"] = "calculadora"; return r
        except Exception:
            return _resp("Nao consegui calcular essa expressao com seguranca, Danilo. Manda so os numeros e a operacao.", "calculadora_interna", inicio)
    if "chaveiro" in t:
        buscar = ns.get("_buscar_web")
        if callable(buscar):
            try:
                r = buscar({"consulta": "chaveiro Ipatinga telefone", "max_results": 5})
                txt = str(r.get("resposta") if isinstance(r, dict) else r)
                tel = re.search(r"\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}", txt)
                if tel:
                    return _resp("Achei um chaveiro em Ipatinga com numero publico: %s. Fonte: busca web publica. Confirma se atende sua regiao antes de chamar." % tel.group(0), "busca_web_publica", inicio)
            except Exception:
                pass
        return _resp("Nao encontrei numero publico confirmado de chaveiro proximo agora, Danilo. Nao vou inventar telefone.", "busca_web_publica", inicio)
    if re.search(r"\b(numero|telefone|contato)\b.*\b(pessoa|contato|proximo|perto)\b", t) or "contato proximo" in t:
        ctx = contexto if isinstance(contexto, dict) else {}
        contatos = ctx.get("contatos") or []
        if contatos:
            c = contatos[0]
            return _resp("Contato autorizado mais proximo: %s, %s." % (c.get("nome", "sem nome"), c.get("numero", "sem numero")), "contatos_autorizados", inicio)
        return _resp("Bloqueio exato: nao tenho acesso autorizado aos seus contatos nem a sua localizacao em tempo real, entao nao consigo dizer numero de pessoa proxima sem inventar. Se voce autorizar contatos/localizacao no app, eu consulto na hora.", "sem_fonte_autorizada", inicio)
    if "ouro" in t and any(p in t for p in ("cotacao", "preco", "valor", "quanto")):
        return _ouro(inicio)
    if any(p in t for p in ("clima", "tempo", "chuva", "temperatura", "previsao")) and "ipatinga" in t:
        try:
            r = _clima_real(t, inicio); r["acao"] = "clima"; return r
        except Exception:
            return _resp("Nao consegui confirmar o clima de Ipatinga agora na fonte publica, Danilo. Tenta de novo em um minuto.", "Open-Meteo", inicio)
    return None
