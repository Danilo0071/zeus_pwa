# -*- coding: utf-8 -*-
"""zeus_cerebro_catalogo -- catalogo vivo de ferramentas em B2.

Modulo puro (so stdlib, sem rede, sem importar app/bot/repo). Segue
o molde de ``zeus_fontes.py`` / ``zeus_licoes.py`` (base d6ee750):
injecao de ``b2_get`` / ``b2_put``, cache em processo com TTL.

O que ele faz (spec §4c; GAP-ANALYSIS §4c: MISSING na base)
------------------------------------------------------------
Indice limpo de ferramentas/APIs/sites/scripts que FUNCIONARAM, com
taxa de sucesso e ultimo uso. A consulta PRIORIZA as provadas antes
de tentar caminhos novos; cada execucao registra o desfecho
(sucesso/falha) e atualiza a taxa.

Persistencia (REGRA B2, §5.2 do GAP-ANALYSIS):
- Chave: ``memoria/cerebro_catalogo.json`` (a entrar no allowlist).
- Teto: 200 entradas, 256 KB. Entradas sem uso ha 90 dias vao para
  o lixo (poda, mesmo padrao do job ``zeus_b2_limpeza.py``).
- TTL de leitura 300 s (900 s degradado), cache em processo.
- Escritas so quando o conteudo mudou; PUT (Classe A). Sem fatia
  nova de orcamento: leituras dentro de bot 800 / app 300.

Integracao prevista (patch): ``executar_ferramenta``
(``agentes/zeus_ferramentas.py:717``) registra o desfecho de cada
chamada via ``registrar_resultado``; o dispatcher do cerebro
(``zeus_cerebro_skills.resolver_pedido``) consulta
``escolher_ferramenta`` antes de tentar um caminho novo.
"""

import json
import time

__all__ = [
    "CHAVE_CATALOGO",
    "MAX_ENTRADAS",
    "MAX_BYTES_CATALOGO",
    "TTL_CATALOGO_SEG",
    "RETENCAO_DIAS_SEM_USO",
    "normalizar",
    "carregar_catalogo",
    "salvar_catalogo",
    "escolher_ferramenta",
    "registrar_resultado",
    "podar_sem_uso",
    "Catalogo",
]

CHAVE_CATALOGO = "memoria/cerebro_catalogo.json"
MAX_ENTRADAS = 200
MAX_BYTES_CATALOGO = 256 * 1024
TTL_CATALOGO_SEG = 300
RETENCAO_DIAS_SEM_USO = 90


def normalizar(texto):
    """Minusculas, sem acento, espacos colapsados. Nunca levanta."""
    import re
    import unicodedata
    try:
        txt = str(texto or "")
    except Exception:
        return ""
    txt = unicodedata.normalize("NFD", txt)
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.lower()
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _agora_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S-03:00", time.localtime())


def _decodificar(raw):
    if raw is None:
        return {"versao": 1, "ferramentas": []}
    if isinstance(raw, dict):
        dados = raw
    else:
        try:
            if isinstance(raw, (bytes, bytearray)):
                raw = bytes(raw).decode("utf-8", "replace")
            dados = json.loads(raw)
        except Exception:
            return {"versao": 1, "ferramentas": []}
    if not isinstance(dados, dict) or not isinstance(dados.get("ferramentas"), list):
        return {"versao": 1, "ferramentas": []}
    return dados


def carregar_catalogo(b2_get, cache=None, ttl_seg=TTL_CATALOGO_SEG,
                      agora=None, forcar=False):
    """Carrega o catalogo (cache em processo com TTL). Falha -> vazio."""
    agora = agora if agora is not None else time.time()
    if cache is not None and not forcar:
        dados = cache.get("dados")
        ts = cache.get("ts", 0) or 0
        if dados is not None and (agora - ts) < ttl_seg:
            return dados
    dados = {"versao": 1, "ferramentas": []}
    if callable(b2_get):
        try:
            dados = _decodificar(b2_get(CHAVE_CATALOGO))
        except Exception:
            dados = {"versao": 1, "ferramentas": []}
    if cache is not None:
        cache["dados"] = dados
        cache["ts"] = agora
    return dados


def _taxa(entrada):
    usos = int(entrada.get("usos") or 0)
    if usos <= 0:
        return 0.0
    return float(entrada.get("acertos") or 0) / usos


def salvar_catalogo(b2_put, dados, cache=None, agora=None):
    """Persiste o catalogo (teto 200 entradas / 256 KB). (ok, erro)."""
    if not callable(b2_put):
        return False, "b2_put nao injetado"
    entradas = list(dados.get("ferramentas") or [])
    if len(entradas) > MAX_ENTRADAS:
        # Poda as mais frias (menor taxa, depois ultimo uso antigo).
        entradas.sort(key=lambda e: (_taxa(e), str(e.get("ultimo_uso") or "")))
        entradas = entradas[len(entradas) - MAX_ENTRADAS:]
        dados["ferramentas"] = entradas
    try:
        bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except Exception as exc:
        return False, "nao serializavel: %s" % exc
    if len(bruto) > MAX_BYTES_CATALOGO:
        return False, "catalogo acima de 256 KB (%d bytes)" % len(bruto)
    try:
        b2_put(CHAVE_CATALOGO, bruto)
    except Exception as exc:
        return False, "b2_put falhou: %s" % exc
    if cache is not None:
        cache["dados"] = dados
        cache["ts"] = agora if agora is not None else time.time()
    return True, ""


def _casa(pedido_norm, entrada):
    """True se o pedido casa com nome/descricao/tags/url da entrada."""
    texto = " ".join([
        str(entrada.get("ferramenta") or ""),
        str(entrada.get("descricao") or ""),
        " ".join(str(t) for t in (entrada.get("tags") or [])),
        str(entrada.get("url") or ""),
    ])
    texto_norm = normalizar(texto)
    if not pedido_norm or not texto_norm:
        return False
    palavras = [p for p in pedido_norm.split(" ") if len(p) >= 4]
    return any(p in texto_norm for p in palavras)


def escolher_ferramenta(pedido, b2_get, cache=None, limite=5, agora=None):
    """Ferramentas provadas primeiro, para este pedido.

    Devolve a lista ordenada por (taxa de sucesso desc, usos desc,
    ultimo uso desc), filtrada por casamento de palavras com o
    pedido. Sem casamento, devolve as mais provadas em geral (o
    chamador tenta a primeira e so entao busca caminho novo).
    Lista vazia = catalogo vazio (nada provado ainda).
    """
    dados = carregar_catalogo(b2_get, cache=cache, agora=agora)
    entradas = [e for e in (dados.get("ferramentas") or [])
                if isinstance(e, dict)]
    entradas.sort(key=lambda e: (_taxa(e), int(e.get("usos") or 0),
                                 str(e.get("ultimo_uso") or "")),
                  reverse=True)
    norm = normalizar(pedido)
    casadas = [e for e in entradas if _casa(norm, e)]
    return (casadas or entradas)[:limite]


def registrar_resultado(b2_get, b2_put, ferramenta, ok, url=None,
                        descricao=None, tags=None, cache=None, agora=None):
    """Registra o desfecho de uma execucao (cria a entrada se nova).

    Atualiza ``usos``, ``acertos``, ``taxa_sucesso`` e ``ultimo_uso``.
    Devolve (True, entrada) ou (False, erro). Nunca levanta.
    """
    if not ferramenta or not str(ferramenta).strip():
        return False, "ferramenta vazia"
    dados = carregar_catalogo(b2_get, cache=cache, forcar=True)
    nome_norm = normalizar(ferramenta)
    entrada = None
    for e in dados.get("ferramentas") or []:
        if normalizar(e.get("ferramenta")) == nome_norm:
            entrada = e
            break
    if entrada is None:
        entrada = {
            "ferramenta": str(ferramenta),
            "url": str(url or ""),
            "descricao": str(descricao or ""),
            "tags": list(tags or []),
            "usos": 0,
            "acertos": 0,
            "taxa_sucesso": 0.0,
            "ultimo_uso": None,
            "criado_em": _agora_iso(),
        }
        dados.setdefault("ferramentas", []).append(entrada)
    else:
        if url:
            entrada["url"] = str(url)
        if descricao:
            entrada["descricao"] = str(descricao)
        if tags:
            atuais = list(entrada.get("tags") or [])
            for t in tags:
                if t not in atuais:
                    atuais.append(t)
            entrada["tags"] = atuais
    entrada["usos"] = int(entrada.get("usos") or 0) + 1
    if ok:
        entrada["acertos"] = int(entrada.get("acertos") or 0) + 1
    entrada["taxa_sucesso"] = _taxa(entrada)
    entrada["ultimo_uso"] = _agora_iso()
    ok_salvo, erro = salvar_catalogo(b2_put, dados, cache=cache, agora=agora)
    if not ok_salvo:
        return False, erro
    return True, entrada


def podar_sem_uso(b2_get, b2_put, dias=RETENCAO_DIAS_SEM_USO, agora=None,
                  cache=None):
    """Remove entradas sem uso ha ``dias``. Devolve (removidas, erro).

    Entradas sem ``ultimo_uso`` (nunca usadas) so sao podadas se
    tambem nunca tiveram uso registrado e o catalogo estiver cheio
    -- na pratica, a poda olha ``ultimo_uso``; sem ele, usa
    ``criado_em``.
    """
    from datetime import datetime, timedelta
    agora_dt = datetime.now()
    limite = agora_dt - timedelta(days=dias)
    dados = carregar_catalogo(b2_get, cache=cache, forcar=True)
    mantidas = []
    removidas = 0
    for e in dados.get("ferramentas") or []:
        ref = str(e.get("ultimo_uso") or e.get("criado_em") or "")
        try:
            dt = datetime.strptime(ref[:19], "%Y-%m-%dT%H:%M:%S")
        except Exception:
            mantidas.append(e)
            continue
        if dt < limite:
            removidas += 1
        else:
            mantidas.append(e)
    if removidas:
        dados["ferramentas"] = mantidas
        ok, erro = salvar_catalogo(b2_put, dados, cache=cache, agora=agora)
        if not ok:
            return 0, erro
    return removidas, ""


class Catalogo:
    """Catalogo com b2_get/b2_put e cache embutidos."""

    def __init__(self, b2_get, b2_put, ttl_seg=TTL_CATALOGO_SEG):
        self.b2_get = b2_get
        self.b2_put = b2_put
        self.ttl_seg = ttl_seg
        self.cache = {"dados": None, "ts": 0}

    def carregar(self, forcar=False):
        return carregar_catalogo(self.b2_get, cache=self.cache,
                                 ttl_seg=self.ttl_seg, forcar=forcar)

    def escolher(self, pedido, limite=5):
        return escolher_ferramenta(pedido, self.b2_get, cache=self.cache,
                                   limite=limite)

    def registrar(self, ferramenta, ok, **kw):
        return registrar_resultado(self.b2_get, self.b2_put, ferramenta,
                                   ok, cache=self.cache, **kw)

    def podar(self, dias=RETENCAO_DIAS_SEM_USO):
        return podar_sem_uso(self.b2_get, self.b2_put, dias=dias,
                             cache=self.cache)
