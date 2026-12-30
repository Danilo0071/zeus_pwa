"""Aprendizado de procedimento: tarefa resolvida com prova vira ficha reutilizavel.
Proxima vez parecida responde por cache/script sem LLM. Sem segredos."""
import json, os, re, time, unicodedata
_ARQ = os.path.join(os.path.dirname(__file__), "dados_procedimentos.json")
_FICHAS = []
_METRICAS = {"procedimento_cache": 0, "llm": 0, "tokens_economizados": 0}
_STOP = set("qual quais quanto quantos quanta o a os as de da do das dos em no na nos nas e ou para pra por com sem que me diz fala ai zeus hoje agora tem ate".split())
_SIN = {"quilometros": "distancia", "quilometro": "distancia", "km": "distancia", "longe": "distancia", "distante": "distancia", "telefone": "numero", "contato": "numero", "celular": "numero", "preco": "cotacao", "valor": "cotacao", "clima": "tempo", "previsao": "tempo", "chuva": "tempo", "temperatura": "tempo"}
def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", t)
def conceitos(texto):
    return set(_SIN.get(p, p) for p in _norm(texto) if p not in _STOP and len(p) > 1)
def _carregar():
    global _FICHAS
    if _FICHAS:
        return
    try:
        with open(_ARQ, encoding="utf-8") as f:
            _FICHAS = json.load(f)
    except Exception:
        _FICHAS = []
def _salvar():
    try:
        with open(_ARQ, "w", encoding="utf-8") as f:
            json.dump(_FICHAS[-200:], f, ensure_ascii=False)
    except Exception:
        pass
def registrar(intencao, resposta, ferramenta="conversa", passos=None, parametros=None, criterio="resposta natural sem JSON", erros=None):
    _carregar()
    resp = str(resposta or "").strip()
    if not resp or resp.startswith('{') or '"intencao"' in resp or '"tool"' in resp or '"args"' in resp or len(resp) < 3:
        return None
    ficha = {"intencao": str(intencao)[:300], "conceitos": sorted(conceitos(intencao)), "passos": passos or [ferramenta], "parametros": parametros or {}, "criterio_sucesso": criterio, "erros_conhecidos": erros or [], "resposta": resp[:3000], "ferramenta": ferramenta, "criado_em": int(time.time()), "usos": 0}
    _FICHAS[:] = [f for f in _FICHAS if f.get("conceitos") != ficha["conceitos"]]
    _FICHAS.append(ficha); _salvar()
    print("procedimento registrado: intencao=%s ferramenta=%s" % (ficha["intencao"][:80], ferramenta), flush=True)
    return ficha
def buscar(texto, limiar=0.75):
    _carregar()
    alvo = conceitos(texto)
    if len(alvo) < 2:
        return None
    melhor, nota = None, 0.0
    for f in _FICHAS:
        c = set(f.get("conceitos") or [])
        if not c:
            continue
        n = len(alvo & c) / max(len(alvo | c), 1)
        if n > nota:
            melhor, nota = f, n
    if melhor and nota >= limiar:
        melhor["usos"] = int(melhor.get("usos") or 0) + 1
        _METRICAS["procedimento_cache"] += 1
        _METRICAS["tokens_economizados"] += max(len(str(melhor.get("resposta") or "")) // 4, 1)
        _salvar()
        print("procedimento reaproveitado: similaridade=%.2f metricas=%s" % (nota, _METRICAS), flush=True)
        return {"resposta": melhor["resposta"], "acao": "procedimento_cache", "fonte": "procedimento_cache", "llm": False, "similaridade": round(nota, 2), "metricas": dict(_METRICAS)}
    return None
def registrar_llm():
    _METRICAS["llm"] += 1
    return dict(_METRICAS)
def metricas():
    return dict(_METRICAS)
