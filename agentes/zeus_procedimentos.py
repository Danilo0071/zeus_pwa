"""Aprendizado de procedimento do Zeus.

Tarefa/conversa resolvida com prova vira ficha reutilizavel: intencao,
estrutura da resposta (causas, testes na ordem, conclusao), parametros
variaveis e criterio de sucesso. Pergunta parecida, com outras palavras,
reaproveita a ficha e responde adaptada em segundos, sem LLM. Sem
segredos, sem dado pessoal desnecessario, sem trade/acao sensivel.
"""
import json
import os
import re
import threading
import time
import unicodedata

_ARQ = os.getenv("ZEUS_PROCEDIMENTOS_ARQ") or os.path.join(
    os.path.dirname(__file__), "dados_procedimentos.json")
_FICHAS = []
_CARREGADO = False
_LOCK = threading.Lock()
_METRICAS = {
    "procedimento_cache": 0,
    "llm": 0,
    "tokens_economizados": 0,
    "tempo_procedimento_ms": 0,
    "tempo_procedimento_ultimo_ms": 0,
    "tempo_llm_ms": 0,
    "tempo_llm_ultimo_ms": 0,
}
_STOP = set(
    "qual quais quanto quantos quanta o a os as de da do das dos em no na "
    "nos nas e ou para pra por com sem que me diz fala ai zeus hoje agora "
    "tem ate meu minha meus minhas seu sua isso esse essa este esta pode "
    "ser sao esta estao ta to voce vc eu ele ela toda todo sempre quando "
    "como onde porque porq novo nova de novo sozinho sozinha".split())
_SIN = {
    "quilometros": "distancia", "quilometro": "distancia", "km": "distancia",
    "longe": "distancia", "distante": "distancia",
    "telefone": "numero", "contato": "numero", "celular": "numero",
    "preco": "cotacao", "valor": "cotacao",
    "clima": "tempo", "previsao": "tempo", "chuva": "tempo",
    "temperatura": "tempo",
    "reiniciando": "reinicia", "reiniciar": "reinicia",
    "reinicia": "reinicia", "reiniciou": "reinicia",
    "religando": "reinicia", "religa": "reinicia",
    "liga": "reinicia", "ligando": "reinicia",
    "desliga": "reinicia", "desligando": "reinicia",
    "cai": "cai", "caindo": "cai", "queda": "cai", "caiu": "cai",
    "madrugada": "noite", "confiro": "verificar",
    "conferir": "verificar", "confere": "verificar",
    "testo": "verificar", "testar": "verificar", "teste": "verificar",
    "verifico": "verificar", "verificar": "verificar",
    "primeiro": "verificar", "primeira": "verificar",
}
_BLOQUEIO = (
    "senha", "token", "chave de api", "api key", "cartao", "cpf",
    "codigo de pareamento", "long ", "short ", "alavancagem",
    "compra ", "comprar", "vende ", "vender", "apaga ", "apagar",
    "envia ", "enviar", "pix",
)
_ERRO = (
    "servidor nao respondeu", "demorei demais", "nao consegui",
    "tenta de novo", "pede de novo", "fontes nao responderam",
    "nao vou inventar",
)


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm(texto):
    return re.findall(r"[a-z0-9]+", _sem_acento(texto))


def conceitos(texto):
    return set(_SIN.get(p, p) for p in _norm(texto)
               if p not in _STOP and len(p) > 1)


def _sanitizar(texto):
    s = str(texto or "")
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", s)
    s = re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "[documento]", s)
    s = re.sub(r"\b(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?9?\d{4}[- ]\d{4}\b",
               "[telefone]", s)
    s = re.sub(r"\b(?:sk|ghp|gsk|xai)-[A-Za-z0-9_-]{8,}\b", "[segredo]", s)
    s = re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "[segredo]", s)
    return s.strip()


def _seguro(texto):
    n = _sem_acento(texto)
    return not any(b in n for b in _BLOQUEIO)


def _carregar():
    global _FICHAS, _CARREGADO
    if _CARREGADO:
        return
    try:
        with open(_ARQ, encoding="utf-8") as f:
            dados = json.load(f)
        _FICHAS = dados if isinstance(dados, list) else []
    except Exception:
        _FICHAS = []
    _CARREGADO = True


def _salvar():
    try:
        with open(_ARQ, "w", encoding="utf-8") as f:
            json.dump(_FICHAS[-200:], f, ensure_ascii=False)
    except Exception:
        pass


def _frases(resposta):
    bruto = re.split(r"\n+|(?<=[.!?])\s+", str(resposta or ""))
    out = []
    for parte in bruto:
        p = re.sub(r"^[-*•\d.)\s]+", "", parte).strip(" .")
        if len(p) >= 18:
            out.append(p)
    return out


def extrair_estrutura(resposta):
    """Causas provaveis, testes na ordem e conclusao da resposta provada."""
    frases = _frases(resposta)
    causas, testes, conclusao = [], [], ""
    for frase in frases:
        n = _sem_acento(frase)
        if any(k in n for k in ("teste", "medir", "meca", "emprestad",
                                "ventilador", "nobreak", "log ",
                                "desligar", "desligue", "conferir",
                                "verificar", "trocar a fonte")):
            if frase not in testes:
                testes.append(frase)
        elif any(k in n for k in ("costuma ser", "culpad", "ordem pratica",
                                  "um por noite", "achou a causa")):
            conclusao = frase
        elif any(k in n for k in ("fonte", "superaquecimento", "firmware",
                                  "rede eletrica", "microcorte", "pico",
                                  "causa", "problema")):
            if frase not in causas:
                causas.append(frase)
    if not causas and frases:
        causas = frases[:2]
    if not testes and len(frases) > 2:
        testes = frases[2:5]
    if not conclusao and frases:
        conclusao = frases[-1]
    return {"causas": causas[:5], "testes": testes[:6],
            "conclusao": conclusao}


def _parametros(texto):
    n = _sem_acento(texto)
    assunto = ""
    for nome in ("roteador", "internet", "computador", "celular",
                 "notebook", "impressora", "televisao", "ar condicionado"):
        if nome in n:
            assunto = nome
            break
    periodo = "noite" if ("noite" in n or "madrugada" in n) else ""
    foco = ("verificar" if any(k in n for k in
            ("confiro", "conferir", "testo", "testar", "primeiro"))
            else "causas")
    return {"assunto": assunto, "periodo": periodo, "foco": foco,
            "sintomas": sorted(conceitos(texto))}


def registrar(intencao, resposta, ferramenta="conversa", passos=None,
              parametros=None, criterio="resposta natural sem JSON",
              erros=None):
    resp = _sanitizar(resposta)
    if (not resp or resp.startswith("{") or '"intencao"' in resp
            or '"tool"' in resp or '"args"' in resp or len(resp) < 3
            or not _seguro(intencao) or not _seguro(resp)):
        return None
    with _LOCK:
        _carregar()
        ficha = {
            "intencao": _sanitizar(intencao)[:300],
            "conceitos": sorted(conceitos(intencao)),
            "passos": passos or [ferramenta],
            "parametros": parametros or {},
            "criterio_sucesso": criterio,
            "erros_conhecidos": erros or [],
            "resposta": resp[:3000],
            "ferramenta": ferramenta,
            "criado_em": int(time.time()),
            "usos": 0,
        }
        _FICHAS[:] = [f for f in _FICHAS
                      if f.get("conceitos") != ficha["conceitos"]]
        _FICHAS.append(ficha)
        _salvar()
    print("procedimento registrado: intencao=%s ferramenta=%s"
          % (ficha["intencao"][:80], ferramenta), flush=True)
    return ficha


def registrar_conversa(texto, resposta, fonte="conversa", tempo_ms=None):
    """Conversa longa entregue vira ficha estruturada reutilizavel."""
    resp = _sanitizar(resposta)
    n = _sem_acento(resp)
    if (len(resp) < 280 or len(_frases(resp)) < 3
            or resp.startswith("{") or '"tool"' in resp
            or '"args"' in resp or any(e in n for e in _ERRO)
            or not _seguro(texto) or not _seguro(resp)):
        return None
    estrutura = extrair_estrutura(resp)
    if not estrutura["causas"] and not estrutura["testes"]:
        return None
    with _LOCK:
        _carregar()
        ficha = {
            "tipo": "conversa_longa",
            "intencao": _sanitizar(texto)[:300],
            "assunto": _parametros(texto)["assunto"],
            "conceitos": sorted(conceitos(texto) - {"verificar"}),
            "estrutura": estrutura,
            "parametros_variaveis": _parametros(texto),
            "passos": ["causas provaveis", "testes na ordem", "conclusao"],
            "criterio_sucesso": "resposta adaptada ao caso, sem JSON",
            "erros_conhecidos": [],
            "resposta_base": resp[:3000],
            "ferramenta": str(fonte or "conversa"),
            "tempo_llm_ms": int(tempo_ms or 0),
            "criado_em": int(time.time()),
            "usos": 0,
        }
        _FICHAS[:] = [f for f in _FICHAS
                      if f.get("conceitos") != ficha["conceitos"]]
        _FICHAS.append(ficha)
        _salvar()
    print("procedimento conversa registrado: assunto=%s conceitos=%s "
          "tempo_llm_ms=%s" % (ficha["assunto"], ficha["conceitos"],
                               ficha["tempo_llm_ms"]), flush=True)
    return ficha


def _adaptar(ficha, texto):
    estrutura = ficha.get("estrutura") or {}
    causas = [str(c).strip(" .") for c in estrutura.get("causas") or []]
    testes = [str(t).strip(" .") for t in estrutura.get("testes") or []]
    conclusao = str(estrutura.get("conclusao") or "").strip(" .")
    n = _sem_acento(texto)
    periodo = "de madrugada" if "madrugada" in n else (
        "toda noite" if "noite" in n else "")
    assunto = (ficha.get("assunto") or
               (ficha.get("parametros_variaveis") or {}).get("assunto")
               or "isso")
    quer_teste = any(k in n for k in ("confiro", "conferir", "testo",
                                      "testar", "primeiro", "sem trocar"))
    partes = []
    if quer_teste and testes:
        primeiro = testes[0]
        primeiro = primeiro[0].lower() + primeiro[1:]
        partes.append("Confira primeiro isto, Danilo: %s." % primeiro)
        resto = testes[1:]
        if resto:
            partes.append("Se nao resolver, siga nesta ordem: "
                          + "; ".join(resto) + ".")
        if causas:
            partes.append("As causas mais provaveis %s sao: %s."
                          % (periodo or "nesse caso", "; ".join(causas)))
    else:
        abertura = "Danilo, %s %s costuma apontar para isto" % (
            assunto, periodo)
        partes.append(abertura.strip() + ": "
                      + ("; ".join(causas) if causas else "causa a conferir")
                      + ".")
        if testes:
            partes.append("Testes na ordem, um de cada vez: "
                          + "; ".join(testes) + ".")
    if "sem trocar" in n:
        partes.append("Tudo isso da pra conferir sem trocar o aparelho.")
    if conclusao:
        partes.append(conclusao[0].upper() + conclusao[1:] + ".")
    return " ".join(partes)


def buscar(texto, limiar=0.75):
    inicio = time.monotonic()
    alvo = conceitos(texto)
    if len(alvo) < 2 or not _seguro(texto):
        return None
    with _LOCK:
        _carregar()
        melhor, nota = None, 0.0
        for ficha in _FICHAS:
            core = set(ficha.get("conceitos") or [])
            if not core:
                continue
            inter = len(alvo & core)
            if not inter:
                continue
            if ficha.get("tipo") == "conversa_longa":
                # A ficha inteira precisa estar no pedido novo: assunto e
                # sintomas, nao uma palavra solta. "Verificar/primeiro" e
                # foco da pergunta, nao sintoma.
                cobertura = inter / max(len(core), 1)
                assunto = ficha.get("assunto") or ""
                if assunto and assunto not in alvo:
                    continue
                if inter < 3 or cobertura < 0.62:
                    continue
                nota_ficha = cobertura
            else:
                nota_ficha = inter / max(len(alvo | core), 1)
                if nota_ficha < limiar:
                    continue
            if nota_ficha > nota:
                melhor, nota = ficha, nota_ficha
        if not melhor:
            return None
        melhor["usos"] = int(melhor.get("usos") or 0) + 1
        if melhor.get("tipo") == "conversa_longa":
            resposta = _adaptar(melhor, texto)
        else:
            resposta = str(melhor.get("resposta") or "")
        if not resposta:
            return None
        tempo_ms = max(1, int((time.monotonic() - inicio) * 1000))
        _METRICAS["procedimento_cache"] += 1
        _METRICAS["tokens_economizados"] += max(len(resposta) // 4, 1)
        _METRICAS["tempo_procedimento_ms"] += tempo_ms
        _METRICAS["tempo_procedimento_ultimo_ms"] = tempo_ms
        _salvar()
        metricas = dict(_METRICAS)
    print("procedimento reaproveitado: similaridade=%.2f tempo_ms=%s "
          "metricas=%s" % (nota, tempo_ms, metricas), flush=True)
    return {"resposta": resposta, "acao": "procedimento_cache",
            "fonte": "procedimento_cache", "llm": False,
            "similaridade": round(nota, 2), "tempo_ms": tempo_ms,
            "metricas": metricas, "aprendeu": False}


def registrar_llm(tempo_ms=None):
    _METRICAS["llm"] += 1
    if tempo_ms:
        _METRICAS["tempo_llm_ms"] += int(tempo_ms)
        _METRICAS["tempo_llm_ultimo_ms"] = int(tempo_ms)
    return dict(_METRICAS)


def metricas():
    return dict(_METRICAS)
