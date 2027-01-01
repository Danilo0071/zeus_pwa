# -*- coding: utf-8 -*-
"""Iris e1208301 v167 SO pesquisa (1,5,13,16,53,59,63).

Causa v166 vivo: pesquisa zerou 0/0/7 com "Parcial honesto: nao
confirmei fonte atual" em todos. A cadeia era a v162, mas
_buscar_v162 so usa Exa+Tavily: provedores vazios (cota/onda apos
dezenas de retestes com 3-4 ondas x 12 chamadas/item) = evidencia
[] = sintetizar_v162 devolve parcial seco e a cadeia `or` nunca
chega nas reservas gratuitas que ja existem no servidor
(Bing/DDG/Google News/Jina). Nao e sintese: e fonte.

Correcao, so pesquisa, sem tocar memoria/Spotify/clima/hora/ouro:
- classificar/consultas/sintese = cadeia v162 (melhor vivo) +
  consultas do item 5 da v165 (PLDO/gov, acerto vivo v165).
- servidor busca em 2 ondas no maximo: paga (Exa+Tavily, teto de
  consultas) e, se evidencia < 3, gratuita (Bing+DDG+Google News)
  + Jina nas paginas curtas. Cache de evidencia 10 min por
  consultas: reteste nao queima cota de novo.
- sem evidencia nenhuma mesmo na reserva: parcial honesto diz
  que os provedores nao responderam (nunca inventa numero).
Modulo puro stdlib, sem rede/segredo/trade/IPA.
"""
from datetime import datetime

try:
    from agentes import zeus_v162_iris as _v162
    from agentes import zeus_v165_iris as _v165
except Exception:
    import zeus_v162_iris as _v162
    import zeus_v165_iris as _v165

MARCADOR_V167 = "2027-01-01-iris-v167-pesquisa-reserva-gratis"
TIPOS_PESQUISA = ("roteador", "salario", "produto", "noticia",
                  "celulares", "viagem", "artigo")


def classificar_v167(texto):
    tipo = _v162.classificar_v162(texto)
    return tipo if tipo in TIPOS_PESQUISA else None


def consultas_v167(texto, contexto=None, agora=None):
    """v162 primeiro; item 5 ganha as consultas PLDO/gov da v165
    (acerto vivo). Teto 5: onda paga nao queima cota a toa."""
    agora = agora or datetime.now()
    base = list(_v162.consultas_v162(texto, contexto, agora=agora))
    if classificar_v167(texto) == "salario":
        extras = [q for q in _v165.consultas_v165(
            texto, contexto, agora=agora) if q not in base]
        base = extras[:2] + base
    vistos, out = set(), []
    for q in base:
        if q and q not in vistos:
            vistos.add(q)
            out.append(q)
    return out[:5]


def normalizar_evidencia(resultados, agora=None):
    return _v162.normalizar_evidencia(resultados, agora=agora)


def campos_faltantes_v167(texto, resultados, contexto=None, agora=None):
    return _v162.campos_faltantes_v162(
        texto, resultados, contexto, agora=agora or datetime.now())[:4]


def sintetizar_v167(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v167(texto)
    if tipo is None:
        return None
    agora = agora or datetime.now()
    res = normalizar_evidencia(resultados, agora=agora)
    if tipo == "viagem" and not res:
        # sem cidade a v162 pergunta; com cidade e sem fonte, parcial
        resp = _v162.sintetizar_v162(texto, resultados, contexto,
                                     agora=agora)
        if resp and "qual cidade" in resp.lower():
            return resp
    if not res:
        return ("Parcial honesto, Danilo: busquei agora e nenhum "
                "provedor de pesquisa respondeu com fonte (nem os "
                "pagos, nem a reserva gratuita), entao nao vou "
                "inventar numero, preco nem noticia. Me pede de "
                "novo daqui a pouco que eu tento outra vez.")
    if tipo == "salario":
        resp = _v165.sintetizar_v165(texto, resultados, contexto,
                                     agora=agora)
        if resp and "nao confirmei fonte" not in resp:
            return resp
    return _v162.sintetizar_v162(texto, resultados, contexto,
                                 agora=agora)
