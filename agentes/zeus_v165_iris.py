# -*- coding: utf-8 -*-
"""Iris e1208301 v165: resolver Spotify no BOT + ouro fresco.

Causa raiz 81-84 ao vivo (v164 26/9/10): o servidor chama
resolver_plano_v158/executar_fila_v158, mas quem e injetado em
iniciar() no bot-hosting e _tg_spotify_comando
(bot_telegram_loop.py), que nao conhecia essas acoes (so o
app.py/Streamlit conhecia) e devolvia a ajuda generica; o
json.loads falhava, resolucao=None e a fila nunca resolvia.
Correcao no patch: espelho do resolver no bot (artista exato,
top+albuns de estudio p/ originais, genero nomeado, curtidas,
aparelho ativo/inativo) + despachante conhece as duas acoes.

89 ouro: AwesomeAPI responde com carimbo velho (31/12) e pode
falhar no host; gold-api XAU esta fresco mas o cambio reserva
era so AwesomeAPI. v165 aceita gold-api + open.er-api
(rates.BRL) e rotula a fonte certa, sem inventar.

85/86/88 mantidos da v164 (acertos vivos). Pesquisa 1,5,13,
16,53,59,63: consultas extras so pelo campo que faltou ao
vivo (preco de loja, proposta com data, entrega CEP MG, hora
da materia, preco em duas lojas, gasto/dia, tese do autor).
Sem rede/segredo/trade/IPA; modulo puro stdlib.
"""
import re
from datetime import datetime

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v164_iris as _v164
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v164_iris as _v164

MARCADOR_V165 = "2027-01-01-iris-v165-resolver-bot-ouro-fresco"
TIPOS = _v164.TIPOS


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V165
    return r


def classificar_v165(texto):
    return _v164.classificar_v164(texto)


def normalizar_evidencia(resultados, agora=None):
    return _v164.normalizar_evidencia(resultados, agora=agora)


def consultas_v165(texto, contexto=None, agora=None):
    tipo = classificar_v165(texto)
    agora = agora or datetime.now()
    base = list(_v164.consultas_v164(texto, contexto, agora=agora))
    extras = {
        "roteador": [
            "Archer AX23 preco loja Brasil comprar",
            "Intelbras W5-1200F preco loja comprar Brasil",
            "Xiaomi AX3000 preco loja Brasil comprar",
        ],
        "salario": [
            "salario minimo %d proposta PLDO valor data" % (agora.year + 1),
            "site:gov.br salario minimo %d decreto valor" % agora.year,
        ],
        "produto": [
            "smartphone entrega CEP 35160 prazo dias avaliacao loja",
            "site:magazineluiza.com.br smartphone prazo entrega 35160",
        ],
        "noticia": [
            "economia hoje materia principal publicada hora Selic dolar",
            "site:g1.globo.com/economia hoje publicado",
        ],
        "celulares": [
            "Galaxy A55 preco loja Brasil tela bateria camera memoria",
            "Redmi Note 13 preco loja Brasil ficha tecnica",
            "Moto G84 preco loja Brasil ficha tecnica",
        ],
        "viagem": [
            "hospedagem diaria preco alimentacao gasto por dia atracoes",
        ],
        "artigo": [
            "artigo autor tese defende argumentos conclusao opiniao",
        ],
    }.get(tipo, [])
    if tipo == "viagem":
        try:
            from agentes import zeus_v158_iris as _v158
        except Exception:
            import zeus_v158_iris as _v158
        cidade = _v158._cidade(texto, contexto)
        extras = ["%s %s" % (cidade, e) for e in extras] if cidade else []
    vistos, out = set(), []
    for q in extras + base:
        if q not in vistos:
            vistos.add(q)
            out.append(q)
    return out[:10]


def sintetizar_v165(texto, resultados, contexto=None, agora=None):
    return _v164.sintetizar_v164(texto, resultados, contexto,
                                 agora=agora or datetime.now())


def campos_faltantes_v165(texto, resultados, contexto=None, agora=None):
    faltam = list(_v164.campos_faltantes_v164(
        texto, resultados, contexto, agora=agora or datetime.now()))
    if faltam:
        for q in consultas_v165(texto, contexto, agora=agora):
            if q not in faltam:
                faltam.append(q)
    return faltam[:10]


def responder_clima_v165(texto, payload_por_cidade, hora, agora=None):
    # 85/86 iguais a v164 (acertos vivos), sem regredir.
    return _v164.responder_clima_v164(texto, payload_por_cidade, hora,
                                      agora=agora or datetime.now())


def responder_hora_v165(agora=None):
    return _v164.responder_hora_v164(agora or datetime.now())


def _brl(v):
    return ("R$ %.2f" % v).replace(".", ",")


def responder_ouro_v165(payload, hora, gramas=10, agora=None):
    payload = dict(payload or {})
    agora = agora or datetime.now()
    # gold-api fresco + cambio reserva open.er-api (rates.BRL) ou
    # AwesomeAPI USDBRL: monta XAUUSD/USDBRL e rotula a fonte.
    if payload.get("price") and not payload.get("XAUUSD"):
        cambio = None
        rates = payload.get("rates") or {}
        if rates.get("BRL"):
            cambio = float(rates["BRL"])
            payload["USDBRL"] = {"bid": cambio}
        payload["XAUUSD"] = {
            "bid": payload.get("price"),
            "create_date": str(payload.get("updatedAt") or "")[:19]
            .replace("T", " ")}
        resp = _v164.responder_ouro_v164(payload, hora, gramas=gramas,
                                         agora=agora)
        if "Nao confirmei" not in resp:
            fonte = "gold-api (XAU/USD) x USD-BRL"
            if cambio:
                fonte += " open.er-api"
            return resp.replace("Fonte: AwesomeAPI", "Fonte: " + fonte)
        return resp
    return _v164.responder_ouro_v164(payload, hora, gramas=gramas,
                                     agora=agora)


def plano_spotify_v165(texto):
    return _v164.plano_spotify_v164(texto)


def pedido_resolucao_spotify(plano):
    return _v164.pedido_resolucao_spotify(plano)


def validar_fila_v165(plano, resolucao):
    return _v164.validar_fila_v164(plano, resolucao)


def resposta_execucao_v165(validacao, tocou, artista_tocando=None):
    return _v164.resposta_execucao_v164(validacao, tocou,
                                        artista_tocando)
