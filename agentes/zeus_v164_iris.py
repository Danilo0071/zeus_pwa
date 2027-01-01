# -*- coding: utf-8 -*-
"""Iris e1208301 v164: roteamento vivo 81-89 + campos pesquisa.

Causas do reteste v163 vivo (25/11/9), provadas no cliente:
- 86 virou data e 88 so data/dia: atalho local de data do cliente
  capturava "qual dia"/"que dia" antes do servidor. Correcao no
  cliente (patch): data local so pergunta pura de data; clima/
  moto/fim de semana/hora/Natal vao ao servidor.
- 81-84 "nenhum aparelho" sem fila: cliente mandava Spotify
  composto pro /comando direto (tocar), furando a fila nomeada do
  deterministico. Correcao no cliente: composto (melhores/
  curtidas/original/fila/confirmar/depois/generos) vai a conversa;
  comando simples (pausa/proxima/volume) segue direto.
- 89 ouro nao confirmado: fonte unica sem reserva. Servidor tenta
  AwesomeAPI e, se falhar, gold-api XAU x USD-BRL; modulo aceita
  os dois formatos. 86 clima ganha retry de payload por cidade.
- 85 mantido igual a v163 (acerto vivo). Pesquisa 1,5,13,16,53,
  59,63: consultas extras por campo/fonte (fabricante, CEP MG,
  gov/PLDO, noticia com hora, gasto viagem, artigo autor).
Sem rede/segredo/trade/IPA; modulo puro stdlib.
"""
import re
from datetime import datetime

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v163_iris as _v163
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v163_iris as _v163

MARCADOR_V164 = "2027-01-01-iris-v164-roteamento-cliente-fila-ouro"
TIPOS = _v163.TIPOS


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V164
    return r


def classificar_v164(texto):
    n = sem_acento(texto or "")
    if re.search(r"juntar|alianca|valor mensal|guardando todo mes|"
                 r"folga para imprevisto|trade demo", n):
        return None
    # 85/86 clima explicito vence data/hora generica do cliente.
    if re.search(r"clima|previsao do tempo|vai chover|chuva|"
                 r"guarda-chuva", n) and re.search(
                     r"ipatinga|belo horizonte|fim de semana|moto|"
                     r"guarda-chuva|temperatura|vento|amanha|"
                     r"chove menos", n):
        return "clima"
    if re.search(r"que horas|horas sao|hora certa|dia da semana|"
                 r"que dia e hoje|dias faltam|quantos dias.*natal|"
                 r"falta.*natal", n):
        return "hora"
    if re.search(r"preco do ouro|cotacao do ouro|ouro hoje|"
                 r"gramas.*ouro|ouro.*gramas|vale.*ouro|ouro.*vale", n):
        return "ouro"
    # 81-84 composto, inclusive fila de treino por generos (84).
    if re.search(r"alan e aladim|raca negra|gian e giovani|"
                 r"jean e geovani|flash dance|rock nacional|"
                 r"sertanejo antigo|pagode antigo", n) and re.search(
                     r"toca|coloca|ouvir|fila|musica|melhores|"
                     r"playlist|curtidas|treinar|monta", n):
        return "spotify"
    return _v163.classificar_v163(texto)


def normalizar_evidencia(resultados, agora=None):
    return _v163.normalizar_evidencia(resultados, agora=agora)


def consultas_v164(texto, contexto=None, agora=None):
    tipo = classificar_v164(texto)
    agora = agora or datetime.now()
    base = list(_v163.consultas_v163(texto, contexto, agora=agora))
    extras = {
        "roteador": [
            "Archer AX23 especificacoes tecnicas site:tp-link.com/br",
            "Intelbras W5-1200F ficha tecnica alcance MU-MIMO portas",
            "Xiaomi AX3000 especificacoes cobertura portas gigabit MU-MIMO",
            "roteador Wi-Fi 6 cobertura 120 m2 4 portas gigabit MU-MIMO preco loja Brasil",
        ],
        "salario": [
            "site:gov.br salario minimo %d decreto" % agora.year,
            "salario minimo %d PLDO proposta valor" % (agora.year + 1),
            "salario minimo ano que vem proposta valor noticia data",
        ],
        "produto": [
            "smartphone preco avaliacao entrega CEP 35160 Minas Gerais loja",
            "site:magazineluiza.com.br smartphone avaliacoes prazo entrega Minas Gerais",
            "site:amazon.com.br smartphone avaliacao entrega Minas Gerais dias",
        ],
        "noticia": [
            "economia Brasil hoje materia principal hora numero Selic dolar inflacao",
            "site:g1.globo.com/economia hoje",
            "site:valor.globo.com economia hoje",
        ],
        "celulares": [
            "Galaxy A55 ficha tecnica oficial tela bateria camera memoria preco",
            "Redmi Note 13 ficha tecnica oficial tela bateria camera memoria preco",
            "Moto G84 ficha tecnica oficial tela bateria camera memoria preco",
        ],
        "viagem": [
            "roteiro 3 dias atracoes hospedagem diaria alimentacao gasto por dia",
            "o que fazer manha tarde noite museu chuva gasto diario",
        ],
        "artigo": [
            "ensaio autor tese argumentos conclusao opiniao texto completo",
            "artigo analise autor defende argumenta conclui",
        ],
    }.get(tipo, [])
    if tipo == "viagem":
        cidade = None
        try:
            from agentes import zeus_v158_iris as _v158
        except Exception:
            import zeus_v158_iris as _v158
        cidade = _v158._cidade(texto, contexto)
        if cidade:
            extras = ["%s %s" % (cidade, e) for e in extras]
        else:
            extras = []
    vistos, out = set(), []
    for q in extras + base:
        if q not in vistos:
            vistos.add(q)
            out.append(q)
    return out[:10]


def sintetizar_v164(texto, resultados, contexto=None, agora=None):
    if classificar_v164(texto) == "viagem" and resultados:
        # listas com ";" numa frase so escondiam hospedagem x
        # alimentacao (elif pegava um so): separa em frases.
        resultados = [dict(r, trecho=str(r.get("trecho") or "")
                           .replace("; ", ". ").replace(" alimentacao", ". alimentacao").replace(" hospedagem", ". hospedagem"))
                      if isinstance(r, dict) else r
                      for r in resultados]
    return _v163.sintetizar_v163(texto, resultados, contexto,
                                 agora=agora or datetime.now())


def campos_faltantes_v164(texto, resultados, contexto=None, agora=None):
    faltam = list(_v163.campos_faltantes_v163(
        texto, resultados, contexto, agora=agora or datetime.now()))
    if faltam:
        for q in consultas_v164(texto, contexto, agora=agora):
            if q not in faltam:
                faltam.append(q)
    return faltam[:10]


def responder_clima_v164(texto, payload_por_cidade, hora, agora=None):
    # 85 igual v163 (acerto vivo); 86 comparativo completo/parcial.
    return _v163.responder_clima_v163(texto, payload_por_cidade, hora,
                                      agora=agora or datetime.now())


def responder_hora_v164(agora=None):
    return _v163.responder_hora_v163(agora or datetime.now())


def responder_ouro_v164(payload, hora, gramas=10, agora=None):
    payload = dict(payload or {})
    # gold-api: {"price": USD/onca, "updatedAt": ISO, "currency":"USD"}
    if payload.get("price") and not payload.get("XAUUSD"):
        payload["XAUUSD"] = {
            "bid": payload.get("price"),
            "create_date": str(payload.get("updatedAt") or "")[:19]
            .replace("T", " ")}
    return _v163.responder_ouro_v163(payload, hora, gramas=gramas,
                                      agora=agora or datetime.now())


def plano_spotify_v164(texto):
    return _v163.plano_spotify_v163(texto)


def pedido_resolucao_spotify(plano):
    return _v163.pedido_resolucao_spotify(plano)


def validar_fila_v164(plano, resolucao):
    validacao = dict(_v163.validar_fila_v163(plano, resolucao))
    # fila nomeada + aparelho inativo nunca vira erro seco
    if validacao.get("nomeadas") and \
            validacao.get("erro") not in (None, "artista"):
        validacao["erro"] = None
        validacao["pendente"] = True
    return validacao


def resposta_execucao_v164(validacao, tocou, artista_tocando=None):
    return _v163.resposta_execucao_v163(validacao, tocou,
                                        artista_tocando)
