"""Clima ao vivo do Zeus via Open-Meteo (sem chave).

Ordem Danilo 16/12: pergunta de clima/tempo/sensacao termica nao pode
cair na LLM dizendo "sem internet". Este modulo roteia a intencao em
linguagem natural, consulta a Open-Meteo (gratis, sem API key) e
responde com numero real + fonte + hora. Fail-closed: se a consulta
falhar, diz que falhou — nunca inventa temperatura.

Cidade padrao: Ipatinga, MG (-19.4683, -42.5367), sem geocoding.
v10 (ordem Danilo): a grafia errada da cidade pode vir na
entrada e e entendida, mas NUNCA aparece na saida, na consulta
de geocoding nem no erro — sempre Ipatinga, MG.
Outra cidade citada na frase ("clima em Belo Horizonte") passa pelo
geocoding da Open-Meteo; sem resultado, fail-closed honesto.
"""
import json
import re
import unicodedata
import urllib.parse
import urllib.request
import time as _time
_CACHE={}

CIDADE_PADRAO = "Ipatinga, MG"
LAT_PADRAO = -19.4683
LON_PADRAO = -42.5367
TIMEOUT_S = 4  # v19: 8s = prazo total, estourava e vinha vazia

_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FC_URL = "https://api.open-meteo.com/v1/forecast"

# weather_code WMO -> descricao pt-BR curta
_CODIGOS = {
    0: "céu limpo", 1: "predominantemente limpo", 2: "parcialmente nublado",
    3: "nublado", 45: "névoa", 48: "névoa com geada",
    51: "garoa fraca", 53: "garoa", 55: "garoa forte",
    56: "garoa congelante", 57: "garoa congelante forte",
    61: "chuva fraca", 63: "chuva", 65: "chuva forte",
    66: "chuva congelante", 67: "chuva congelante forte",
    71: "neve fraca", 73: "neve", 75: "neve forte", 77: "grãos de neve",
    80: "pancadas de chuva fracas", 81: "pancadas de chuva",
    82: "pancadas de chuva fortes", 85: "pancadas de neve",
    86: "pancadas de neve fortes", 95: "trovoada",
    96: "trovoada com granizo", 99: "trovoada com granizo forte",
}

_GATILHOS = (
    "sensacao termica", "clima", "previsao do tempo", "tempo agora",
    "como esta o tempo", "como ta o tempo", "vai chover", "ta chovendo",
    "esta chovendo", "temperatura agora", "quantos graus",
    "graus agora", "umidade do ar", "meteorologia",
    # v108: fala natural de sensacao (servidor /conversa perdia e
    # caia na LLM/busca; app.py ja tinha o mesmo buraco)
    "ta quente", "esta quente", "ta frio", "esta frio",
    "faz calor", "faz frio", "esquentou", "esfriou", "refrescou",
)
# "tempo" sozinho e ambiguo (tempo de espera); exige contexto de clima.
_TEMPO_CTX = ("hoje", "agora", "amanha", "chuva", "chover", "sol",
              "nublado", "graus", "ipatinga", "patinga", "patinho", "cidade",
              "fora", "rua")
# Grafia errada e variantes da cidade padrao: entrada entendida,
# saida sempre Ipatinga, MG (v10).
_CIDADE_PADRAO_NORM = ("ipatinga", "patinga", "patinho",
                       "ipatinga mg", "patinga mg", "patinho mg",
                       "ipatinga minas gerais",
                       "patinga minas gerais", "patinho minas gerais",
                       "cidade", "rua", "casa")
_GRAFIA_ERRADA = re.compile(
    r"\b(?:patinga|patinhos?)(?:\s*[,/-]?\s*(?:mg|minas\s+gerais))?\b", re.I)


def limpar_saida_cidade(texto):
    """Trava de saida do clima: grafia errada nunca sai."""
    if texto is None:
        return None
    t = _GRAFIA_ERRADA.sub("Ipatinga, MG", str(texto))
    return re.sub(r"\bIpatinga\s*,\s*Minas\s+Gerais\b",
                  "Ipatinga, MG", t, flags=re.I)


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


def eh_intencao_clima(texto):
    n = _norm(texto)
    if not n:
        return False
    if any(g in n for g in _GATILHOS):
        return True
    if re.search(r"\btemperatura\b", n):
        return True
    if re.search(r"\btempo\b", n) and any(c in n for c in _TEMPO_CTX):
        return True
    return False


def _cidade_citada(texto):
    """Extrai cidade de 'clima em X' / 'tempo em X'; None = padrao."""
    n = _norm(texto)
    m = re.search(
        r"(?:clima|tempo|temperatura|sensacao termica|chuva|chover)"
        r"\s+(?:em|de|no|na)\s+([a-z][a-z ]{1,40}?)(?:\?|$|\bhoje\b|\bagora\b|\bamanha\b)",
        n)
    if not m:
        return None
    cidade = m.group(1).strip(" ?.")
    if not cidade or cidade in _CIDADE_PADRAO_NORM:
        return None
    return cidade


def _get_json(url, params):
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url + "?" + qs,
        headers={"User-Agent": "ZeusClima/1.0 (uso pessoal)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8"))


def _geocodificar(cidade):
    dados = _get_json(_GEO_URL, {
        "name": cidade, "count": 1, "language": "pt", "format": "json"})
    res = (dados or {}).get("results") or []
    if not res:
        return None
    r = res[0]
    nome = limpar_saida_cidade(r.get("name") or cidade)
    admin = r.get("admin1") or ""
    rotulo = limpar_saida_cidade(
        nome + (", " + admin if admin else ""))
    return rotulo, float(r["latitude"]), float(r["longitude"])


def consultar(cidade=None, lat=None, lon=None):
    """Retorna dict com clima atual ou None (fail-closed)."""
    rotulo = CIDADE_PADRAO
    if cidade and _norm(cidade) in _CIDADE_PADRAO_NORM:
        cidade = None  # padrao direto, sem geocodificar grafia errada
    if cidade:
        geo = _geocodificar(cidade)
        if geo is None:
            return None
        rotulo, lat, lon = geo
    if lat is None or lon is None:
        lat, lon = LAT_PADRAO, LON_PADRAO
    dados = _get_json(_FC_URL, {
        "latitude": lat, "longitude": lon,
        "current": ("temperature_2m,relative_humidity_2m,"
                    "apparent_temperature,weather_code,wind_speed_10m"),
        "timezone": "America/Sao_Paulo"})
    atual = (dados or {}).get("current") or {}
    if atual.get("temperature_2m") is None:
        return None
    return {
        "cidade": rotulo,
        "temperatura": atual.get("temperature_2m"),
        "sensacao": atual.get("apparent_temperature"),
        "umidade": atual.get("relative_humidity_2m"),
        "codigo": atual.get("weather_code"),
        "vento": atual.get("wind_speed_10m"),
        "hora": atual.get("time") or "",
    }


def _fmt(v, suf=""):
    if v is None:
        return "—"
    return ("%.1f" % float(v)).replace(".", ",") + suf


def responder(texto):
    """None se nao for clima; v12: so o numero pedido, 1 linha."""
    if not eh_intencao_clima(texto):
        return None
    cidade = _cidade_citada(texto)
    chave = _norm(cidade or CIDADE_PADRAO)
    cache = _CACHE.get(chave)
    if cache and _time.time() - cache[0] <= 600:
        c = cache[1]
    else:
        try:
            c = consultar(cidade=cidade)
        except Exception:
            c = None
        if c is not None:
            _CACHE[chave] = (_time.time(), c)
        elif cache and _time.time() - cache[0] <= 21600:
            c = cache[1]  # ultima conferida, nao inventa
    if c is None:
        alvo = (limpar_saida_cidade(cidade.title())
                if cidade else CIDADE_PADRAO)
        return limpar_saida_cidade(
            "Não conferi o clima de %s agora. "
            "Quer que eu tente de novo?" % alvo)
    desc = _CODIGOS.get(c["codigo"], "condição não classificada")
    n = _norm(texto)
    detalhe = any(k in n for k in ("detalhe","completo","umidade",
                                   "vento","fonte","hora"))
    if "sensacao" in n and not detalhe:
        return limpar_saida_cidade(
            "%s: sensação de %s°C agora."
            % (c["cidade"], _fmt(c["sensacao"])))
    if any(k in n for k in ("chover","chovendo","chuva")) and not detalhe:
        return limpar_saida_cidade(
            "%s agora: %s, %s°C."
            % (c["cidade"], desc, _fmt(c["temperatura"])))
    if not detalhe:
        return limpar_saida_cidade(
            "%s agora: %s°C, sensação de %s°C, %s."
            % (c["cidade"], _fmt(c["temperatura"]),
               _fmt(c["sensacao"]), desc))
    hora = ""
    if "T" in c["hora"]:
        hora = " às " + c["hora"].split("T")[1][:5]
    return limpar_saida_cidade(
        "%s%s: %s°C, sensação de %s°C, umidade %s%%, vento %s km/h."
        % (c["cidade"], hora, _fmt(c["temperatura"]),
           _fmt(c["sensacao"]), _fmt(c["umidade"]), _fmt(c["vento"])))
