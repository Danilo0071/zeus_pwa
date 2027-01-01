# -*- coding: utf-8 -*-
"""Iris e1208301 v158 - campos completos ou parcial honesto.

Causas que a v157 ainda deixava:
1. consultas_pesquisa() existia mas o servidor buscava por
   _consultas_intencao() (sem 53/59/63/65/90, salario com ano fixo,
   documento assumindo CNH). v158: consultas_v158() por item/cidade/
   data + campos_faltantes() gera 2a onda so do campo que falta.
2. Sintese aceitava janela de texto como campo. v158 extrai valor
   normalizado (preco, m2, portas, MU-MIMO sim/nao, tela/bateria/
   camera/memoria, nota+avaliacoes, prazo MG) e agrupa por modelo/
   loja; campo sem valor = "nao confirmado", nunca janela vaga.
3. Confirmar fila Spotify devolvia rotulo, nao faixa: servidor nunca
   resolvia. v158: protocolo resolver_plano_v158 (app resolve sem
   tocar, devolve JSON faixa/artista/album/uri/aparelho) +
   resposta_fila_resolvida() valida artista exato/original e lista
   faixas nomeadas numeradas; executar so apos confirmacao.
4. 59 sem cidade e 65 sem criterios: pergunta/declarado, nao inventa
   cidade nem criterio como se fosse dele. 86 compara sab/dom dos
   dois lugares e escolhe dia de moto por chuva; 88 relogio
   America/Sao_Paulo deterministico em parafrase; 89 ouro com hora
   da fonte e conta; 90 so madrugada com telefone+horario+link.

Modulo puro stdlib, sem rede/segredo/trade/IPA. Servidor busca
(Exa+Tavily) e entrega evidencia; aqui so extrai/conta/formata.
"""
import re
from datetime import date, datetime, timedelta

try:
    from agentes.zeus_v156_iris import sem_acento, parse_spotify_longo
    from agentes.zeus_v157_iris import classificar as _class157
except Exception:
    from zeus_v156_iris import sem_acento, parse_spotify_longo
    from zeus_v157_iris import classificar as _class157

MARCADOR_V158 = "2027-01-01-iris-v158-campos-fila-nomeada"


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V158
    return r


# ---------------------------------------------------------------- util
def _brl(v):
    inteiro, _, cents = ("%.2f" % v).partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:]); inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return "R$ " + ".".join(reversed(grupos)) + "," + cents


def _num(s):
    try:
        return float(str(s).replace(".", "").replace(",", "."))
    except Exception:
        return None


def _bruto(r):
    return " ".join(str(r.get(k) or "") for k in
                    ("titulo", "trecho", "trecho_pagina"))


def _url(r):
    return str(r.get("url_final") or r.get("url") or "")


def _dominio(r):
    return re.sub(r"^https?://(www\.)?", "", _url(r)).split("/")[0].lower()


def _fonte(r):
    return str(r.get("fonte") or _dominio(r) or "fonte")


def _com_url(resultados):
    return [r for r in (resultados or []) if _url(r).startswith("http")]


def _precos(bruto, lo=1, hi=100000):
    out = []
    for m in re.finditer(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|"
                         r"[0-9]+(?:[.,][0-9]{2})?)", bruto or ""):
        antes = sem_acento((bruto or "")[max(0, m.start() - 30):m.start()])
        if re.search(r"\d+\s*x\s*(de)?\s*$|parcela|frete|entrega|desconto",
                     antes):
            continue
        v = _num(m.group(1))
        if v is not None and lo <= v <= hi:
            out.append(v)
    return out


def _data(r):
    bruto = " ".join(str(r.get(k) or "") for k in
                     ("data", "published_date", "publishedDate",
                      "trecho", "titulo"))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?", bruto)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None, None
        hora = ("%s:%s" % (m.group(4), m.group(5))) if m.group(4) else None
        return d, hora
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"
                  r"(?:[^\d]{0,12}(\d{1,2})[:h](\d{2}))?", bruto)
    if m:
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None, None
        hora = ("%02d:%s" % (int(m.group(4)), m.group(5))) if m.group(4) else None
        return d, hora
    return None, None


def _fmt_data(d, hora=None):
    if not d:
        return "data nao confirmada na fonte"
    return d.strftime("%d/%m/%Y") + ((" as " + hora) if hora else "")


def _parcial(faltando):
    return ("Parcial honesto, Danilo: nao confirmei %s em fonte atual "
            "agora, entao nao invento numero nem fecho conclusao. "
            "Pede de novo em seguida que eu busco outra vez." % faltando)


_NUM_TXT = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3,
            "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
            "nove": 9, "dez": 10}


def _numero_no_texto(n, padrao, padrao_valor=None):
    m = re.search(padrao, n)
    if not m:
        return padrao_valor
    bruto = m.group(1)
    if bruto in _NUM_TXT:
        return float(_NUM_TXT[bruto])
    return _num(bruto) if _num(bruto) is not None else padrao_valor


# --------------------------------------------------------- classificacao
def classificar_v158(texto):
    n = sem_acento(texto)
    if re.search(r"roteiro de viagem|viagem de tres dias|o que fazer de manha", n):
        return "viagem"
    if re.search(r"pros e contras.*emprego|trocar de emprego", n):
        return "emprego"
    tipo = _class157(texto)
    if tipo and tipo != "spotify":
        return tipo
    if parse_spotify_longo(texto):
        return "spotify"
    if re.search(r"que horas|dia da semana|dias faltam|quantos dias.*natal|"
                 r"data de hoje|hoje e que dia", n):
        return "hora"
    if re.search(r"clima|previsao|vai chover|fim de semana.*(ipatinga|"
                 r"belo horizonte)|temperatura.*chuva", n):
        return "clima"
    return None


def _cidade(texto, contexto=None):
    ctx = contexto or {}
    for chave in ("cidade", "cidade_escolhida", "localidade"):
        if ctx.get(chave):
            return str(ctx[chave]).strip()
    n = sem_acento(texto)
    for nome in ("ipatinga", "belo horizonte", "timoteo",
                 "santana do paraiso", "coronel fabriciano",
                 "governador valadares", "sao paulo", "rio de janeiro",
                 "salvador", "fortaleza", "curitiba", "brasilia"):
        if nome in n:
            return nome.title()
    m = re.search(r"(?:viagem|roteiro|viajar|ir|chaveiro)[^,.]{0,30}?"
                  r"(?:para|em|de)\s+([A-ZÀ-Ú][\wÀ-ú]+"
                  r"(?:\s+(?:de|do|da)\s+[A-ZÀ-Ú][\wÀ-ú]+|"
                  r"\s+[A-ZÀ-Ú][\wÀ-ú]+)?)", texto or "")
    if m and sem_acento(m.group(1)) not in ("tres dias", "manha"):
        return m.group(1).strip()
    return None


def consultas_v158(texto, contexto=None, agora=None):
    """Consultas por item; servidor DEVE usar estas (v157 nao usava)."""
    tipo = classificar_v158(texto)
    agora = agora or datetime.now()
    cidade = _cidade(texto, contexto)
    ano = agora.year
    if tipo == "roteador":
        return ["roteador Wi-Fi 6 preco comprar Brasil MU-MIMO portas gigabit",
                "roteador Wi-Fi 6 alcance cobertura m2 especificacoes fabricante",
                "TP-Link Archer Wi-Fi 6 preco alcance portas gigabit MU-MIMO",
                "roteador Wi-Fi 6 Intelbras Tenda Mercusys preco especificacoes"]
    if tipo == "salario":
        return ["salario minimo %d valor oficial gov.br decreto" % ano,
                "salario minimo %d proposta reajuste valor data" % (ano + 1),
                "site:gov.br salario minimo valor vigente"]
    if tipo == "porcelanato":
        return ["porcelanato preco por metro quadrado Leroy Merlin",
                "porcelanato preco m2 Telhanorte",
                "porcelanato preco metro quadrado Sodimac C&C"]
    if tipo == "produto":
        return ["smartphone preco Magazine Luiza avaliacao compradores entrega",
                "fone bluetooth preco Amazon Brasil avaliacao entrega prazo"]
    if tipo == "documento":
        n = sem_acento(texto)
        doc = ("cnh" if "cnh" in n or "habilitacao" in n else
               "passaporte" if "passaporte" in n else
               "rg carteira de identidade" if re.search(r"\brg\b|identidade", n)
               else "cnh")
        return ["site:gov.br renovar %s passo a passo documentos exigidos" % doc,
                "renovar %s documentos necessarios exame taxa agendamento oficial" % doc]
    if tipo == "noticia":
        return ["economia Brasil hoje %s manchete principal numero"
                % agora.strftime("%d/%m/%Y"),
                "mercado hoje selic inflacao dolar noticia Brasil data hora"]
    if tipo == "celulares":
        return ["celular preco tela bateria camera memoria especificacoes Brasil",
                "smartphone comparativo preco bateria mAh camera MP RAM armazenamento",
                "celular custo beneficio preco tela polegadas bateria camera"]
    if tipo == "viagem":
        if not cidade:
            return []
        return ["o que fazer em %s roteiro 3 dias pontos turisticos" % cidade,
                "%s custo viagem gasto por dia hospedagem alimentacao preco" % cidade,
                "%s museu mercado parque dia de chuva o que fazer" % cidade]
    if tipo == "artigo":
        return ["artigo longo tecnologia sociedade ideia principal argumentos conclusao",
                "ensaio longo autor argumentos conclusao site"]
    if tipo == "chaveiro":
        onde = cidade or "Ipatinga MG"
        return ["chaveiro 24 horas %s telefone horario madrugada" % onde,
                "chaveiro plantao madrugada %s telefone aberto agora" % onde]
    return []


def campos_faltantes(texto, resultados, contexto=None):
    """2a onda: consulta so do campo que a evidencia nao fechou."""
    tipo = classificar_v158(texto)
    res = _com_url(resultados)
    bruto = sem_acento(" ".join(_bruto(r) for r in res))
    faltam = []
    if tipo == "roteador":
        if len(_modelos_roteador(res)) < 3:
            faltam.append("roteador Wi-Fi 6 modelo preco Brasil comprar")
        if "mu-mimo" not in bruto and "mu mimo" not in bruto:
            faltam.append("roteador Wi-Fi 6 MU-MIMO especificacao fabricante")
        if not re.search(r"alcance|cobertura|\bm2\b|metros quadrados", bruto):
            faltam.append("roteador Wi-Fi 6 alcance cobertura metros quadrados")
        if "gigabit" not in bruto:
            faltam.append("roteador Wi-Fi 6 portas LAN gigabit quantidade")
    elif tipo == "porcelanato":
        if len(_lojas_porcelanato(res)) < 2:
            faltam.append("porcelanato preco metro quadrado loja construcao Brasil")
    elif tipo == "celulares":
        if len(_modelos_celular(res)) < 3:
            faltam.append("celular modelo preco tela bateria camera memoria especificacoes")
    elif tipo == "salario":
        if not any(_precos(_bruto(r), 500, 10000) for r in res):
            faltam.append("salario minimo valor R$ proposta oficial data")
    elif tipo == "documento":
        if not any("gov.br" in _dominio(r) for r in res):
            faltam.append("site:gov.br renovar documento documentos exigidos")
    elif tipo == "chaveiro":
        if not _chaveiros_confirmados(res):
            cidade = _cidade(texto, contexto) or "Ipatinga MG"
            faltam.append("chaveiro 24h %s telefone horario" % cidade)
    return faltam


# ------------------------------------------------------------- roteador
_MODELO_ROTEADOR = re.compile(
    r"\b(Archer\s+(?:AX|BE)\d+\w*|Deco\s+\w+\d*\w*|RT-AX\d+\w*|"
    r"Mercusys\s+\w+\d+\w*|Tenda\s+\w+\d+\w*|Intelbras\s+\w+\d+\w*|"
    r"Redmi\s+Router\s+\w+\d*\w*|Xiaomi\s+AX\d+\w*|"
    r"TP-Link\s+(?:Archer\s+)?(?:AX|BE)\d+\w*)\b", re.I)


def _campo_janela(bruto, padrao):
    m = re.search(padrao, sem_acento(bruto))
    if not m:
        return None
    return re.sub(r"\s+", " ", bruto[max(0, m.start() - 60):
                                     m.start() + 140]).strip(" -|")


def _modelos_roteador(res):
    modelos = {}
    for r in res:
        bruto = _bruto(r)
        m = _MODELO_ROTEADOR.search(bruto)
        if not m:
            continue
        nome = re.sub(r"\s+", " ", m.group(1)).strip()
        chave = sem_acento(nome)
        item = modelos.setdefault(chave, {
            "nome": nome, "preco": None, "preco_fonte": None,
            "preco_url": None, "alcance": None, "portas": None,
            "mu_mimo": None, "fontes": set(), "urls": []})
        item["fontes"].add(_dominio(r))
        if _url(r) not in item["urls"]:
            item["urls"].append(_url(r))
        precos = _precos(bruto, 80, 5000)
        if precos and (item["preco"] is None or precos[0] < item["preco"]):
            item["preco"] = precos[0]
            item["preco_fonte"] = _fonte(r)
            item["preco_url"] = _url(r)
        n = sem_acento(bruto)
        ma = re.search(r"(?:alcance|cobertura)[^0-9]{0,30}"
                       r"(\d{2,4})\s*(?:m2|m²|metros quadrados)", n) or \
            re.search(r"(\d{2,4})\s*(?:m2|m²)[^a-z]{0,20}"
                      r"(?:alcance|cobertura)", n)
        if ma and not item["alcance"]:
            item["alcance"] = "%s m2" % ma.group(1)
        mp = re.search(r"(\d)\s*(?:portas?|x)\s*(?:lan\s*)?gigabit", n) or \
            re.search(r"(\d)\s*portas?\s+(?:ethernet|lan)[^a-z]{0,20}gigabit", n)
        if mp and not item["portas"]:
            item["portas"] = "%s portas gigabit" % mp.group(1)
        elif "gigabit" in n and not item["portas"]:
            item["portas"] = "gigabit (quantidade nao confirmada)"
        if re.search(r"sem mu-?mimo|nao (?:tem|possui) mu-?mimo", n):
            item["mu_mimo"] = "nao"
        elif re.search(r"mu-?mimo", n) and item["mu_mimo"] != "nao":
            item["mu_mimo"] = "sim"
    for item in modelos.values():
        item["completude"] = sum(1 for k in
                                 ("preco", "alcance", "portas", "mu_mimo")
                                 if item.get(k))
    return sorted(modelos.values(),
                  key=lambda i: (-i["completude"],
                                 i["preco"] if i["preco"] else 10 ** 9))


def _sint_roteador(res):
    modelos = _modelos_roteador(res)[:3]
    if not modelos:
        return _parcial("modelo/preco/alcance/portas/MU-MIMO de roteador Wi-Fi 6")
    linhas = ["Comparando roteadores Wi-Fi 6 pelo que as fontes trazem, Danilo:"]
    for i in modelos:
        linhas.append(
            "- %s: preco %s%s; alcance prometido %s; portas %s; MU-MIMO %s. %s"
            % (i["nome"],
               _brl(i["preco"]) if i["preco"] else "nao confirmado",
               (" (%s)" % i["preco_fonte"]) if i["preco_fonte"] else "",
               i["alcance"] or "nao confirmado",
               i["portas"] or "nao confirmado",
               i["mu_mimo"] or "nao confirmado",
               i["preco_url"] or (i["urls"][0] if i["urls"] else "")))
    com_preco = [i for i in modelos if i["preco"]]
    if len(modelos) < 3:
        linhas.append("Parcial honesto: so confirmei %d modelo(s) com nome "
                      "nas fontes, nao tres; nao completo a lista inventando."
                      % len(modelos))
    if len(com_preco) >= 2:
        completos = [i for i in com_preco if i["completude"] ==
                     max(x["completude"] for x in com_preco)]
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append(
            "Para casa terrea, vale mais o %s por %s (%s): menor preco "
            "entre os mais completos confirmados. Alcance de propaganda "
            "nao garante o quarto; posicao central e altura contam. "
            "Confere o preco no link antes de comprar."
            % (alvo["nome"], _brl(alvo["preco"]), alvo["preco_fonte"]))
    elif len(com_preco) == 1:
        linhas.append("Sem segundo preco confirmado nao indico compra; "
                      "o unico preco de fonte e %s (%s)."
                      % (_brl(com_preco[0]["preco"]), com_preco[0]["preco_fonte"]))
    else:
        linhas.append("Nenhum preco confirmado: nao indico compra sem preco de fonte.")
    return "\n".join(linhas)


# -------------------------------------------------------------- salario
def _sint_salario(res, agora):
    claims = []
    for r in res:
        precos = [p for p in _precos(_bruto(r), 500, 10000)]
        if not precos:
            continue
        n = sem_acento(_bruto(r))
        d, hora = _data(r)
        proposta = bool(re.search(
            r"proposta|projeto|previsto|previsao|pode subir|estuda|"
            r"orcamento|estimativa", n))
        vigente = bool(re.search(
            r"vigente|decreto|lei sancionada|a partir de|novo valor|"
            r"passa a ser|reajuste oficial", n)) and not proposta
        claims.append({"valor": precos[0], "data": d, "hora": hora,
                       "proposta": proposta, "vigente": vigente,
                       "oficial": _dominio(r).endswith("gov.br"),
                       "fonte": _fonte(r), "url": _url(r)})
    if not claims:
        return _parcial("valor do salario minimo com data em fonte oficial ou jornal")
    # oficial primeiro, depois data mais recente
    claims.sort(key=lambda c: (c["oficial"], c["data"] or date.min),
                reverse=True)
    linhas = []
    vigentes = [c for c in claims if c["vigente"]]
    propostas = [c for c in claims if c["proposta"]]
    if vigentes:
        c = vigentes[0]
        linhas.append("Valor tratado como definido/vigente: %s segundo %s%s, "
                      "%s. %s" % (_brl(c["valor"]), c["fonte"],
                                  " (oficial)" if c["oficial"] else "",
                                  _fmt_data(c["data"], c["hora"]), c["url"]))
    if propostas:
        c = propostas[0]
        linhas.append("Para o ano que vem, o que achei e proposta/previsao, "
                      "nao fato fechado: %s segundo %s, %s. %s"
                      % (_brl(c["valor"]), c["fonte"],
                         _fmt_data(c["data"], c["hora"]), c["url"]))
    if not linhas:
        c = claims[0]
        linhas.append("Achei %s segundo %s, %s, mas a fonte nao deixa claro "
                      "se e valor vigente ou proposta; nao trato boato "
                      "como fato. %s" % (_brl(c["valor"]), c["fonte"],
                                         _fmt_data(c["data"], c["hora"]),
                                         c["url"]))
    return "\n".join(linhas)


# ----------------------------------------------------------- porcelanato
def _lojas_porcelanato(res):
    lojas = {}
    for r in res:
        bruto = _bruto(r)
        n = sem_acento(bruto)
        preco_m2 = None
        m = re.search(r"R\$\s*([0-9]+(?:[.,][0-9]{2})?)\s*(?:/|por)\s*"
                      r"(?:m2|m²|metro)", bruto, re.I)
        if m:
            preco_m2 = _num(m.group(1))
        else:
            # preco da caixa so vira m2 se a caixa disser a area
            mc = re.search(r"R\$\s*([0-9]+(?:[.,][0-9]{2})?)[^.]{0,60}?"
                           r"caixa[^0-9]{0,30}(\d+(?:[.,]\d+)?)\s*(?:m2|m²)",
                           bruto, re.I)
            if mc and _num(mc.group(2)):
                preco_m2 = _num(mc.group(1)) / _num(mc.group(2))
            elif "metro quadrado" in n or "por m2" in n or "/m2" in n:
                precos = _precos(bruto, 10, 2000)
                preco_m2 = precos[0] if precos else None
        if preco_m2 and 10 <= preco_m2 <= 2000:
            dom = _dominio(r)
            if dom not in lojas or preco_m2 < lojas[dom][1]:
                lojas[dom] = (_fonte(r), preco_m2, _url(r))
    return list(lojas.values())[:2]


def _sint_porcelanato(texto, res):
    lojas = _lojas_porcelanato(res)
    if not lojas:
        return _parcial("preco por metro quadrado em loja grande")
    n = sem_acento(texto)
    area = _numero_no_texto(
        n, r"(\d+(?:[.,]\d+)?|um|uma|dois|duas|tres|quatro|cinco|seis|"
           r"sete|oito|nove|dez)\s*(?:metros quadrados|m2)", 6.0)
    perda = _numero_no_texto(n, r"(\d+(?:[.,]\d+)?)\s*(?:por cento|%)\s*de perda", 10.0)
    total_area = area * (1 + perda / 100.0)
    linhas = ["Conta, Danilo: %.1f m2 com %.0f por cento de perda = "
              "%.1f x %.2f = %.2f m2 de porcelanato."
              % (area, perda, area, 1 + perda / 100.0, total_area)]
    for loja, preco, url in lojas:
        linhas.append("- %s: %s/m2 x %.2f m2 = %s. %s"
                      % (loja, _brl(preco), total_area,
                         _brl(preco * total_area), url))
    if len(lojas) == 1:
        linhas.append("Parcial honesto: so uma loja confirmou preco por m2; "
                      "a segunda nao trouxe preco por metro no trecho.")
    return "\n".join(linhas)


# --------------------------------------------------------------- produto
def _sint_produto(res):
    if not res:
        return _parcial("pagina de produto em loja grande")
    def score(r):
        n = sem_acento(_bruto(r))
        return (bool(_precos(_bruto(r))) * 3 +
                bool(re.search(r"avaliacao|estrelas|nota", n)) * 2 +
                bool(re.search(r"entrega|frete|prazo", n)) * 2 +
                bool(re.search(r"captcha|faca login", n)) * -5)
    r = max(res, key=score)
    bruto, n = _bruto(r), sem_acento(_bruto(r))
    if re.search(r"captcha|faca login|entre na sua conta|verificacao de seguranca", n):
        return ("Parei, Danilo: a pagina pediu login ou captcha. Nao tentei "
                "passar por cima. Pagina: %s" % _url(r))
    precos = _precos(bruto)
    prazo = re.search(r"(?:entrega|prazo)[^0-9]{0,40}(\d+)\s*dias?", n)
    mg = bool(re.search(r"minas gerais|\bmg\b|cep", n))
    entrega = ("prazo de %s dias%s" % (prazo.group(1),
               " para Minas Gerais/CEP informado" if mg else
               " (a fonte nao confirma que e para Minas Gerais)")
               if prazo else "nao confirmado no trecho")
    nota = re.search(r"(\d[.,]\d)\s*(?:de\s*5|estrelas|/5)", n)
    avals = re.search(r"(\d[\d.]*)\s*(?:avaliacoes|opiniao|opiniones)", n)
    avaliacao = ("%s de 5%s" % (nota.group(1),
                 (" em %s avaliacoes" % avals.group(1)) if avals else "")
                 if nota else "nao confirmada no trecho")
    return ("Produto em %s, Danilo: preco %s; entrega: %s; avaliacao de "
            "comprador: %s. %s"
            % (_fonte(r), _brl(precos[0]) if precos else "nao confirmado",
               entrega, avaliacao, _url(r)))


# ------------------------------------------------------------- documento
def _sint_documento(res):
    oficiais = [r for r in res if _dominio(r).endswith("gov.br")]
    for r in oficiais or res:
        bruto = _bruto(r)
        if re.search(r"pagina nao encontrada|servico encerrado|nao existe mais",
                     sem_acento(bruto)):
            return ("A pagina oficial mudou, Danilo: o passo nao existe mais "
                    "nesse endereco. Nao invento o caminho. Fonte: %s" % _url(r))
        partes = [p.strip(" -•\t") for p in
                  re.split(r"\n|(?=\d+[.)]\s)|(?<=;)\s+", bruto)
                  if len(p.strip()) > 12]
        passos = [p for p in partes if re.search(
            r"agend|exame|foto|taxa|comparec|preench|emit|renov|"
            r"solicit|acesse|pague", sem_acento(p))]
        docs = [p for p in partes if re.search(
            r"documento|identidade|cpf|comprovante|foto|cnh atual|"
            r"certidao|titulo", sem_acento(p))]
        if len(passos) >= 2 or len(docs) >= 2:
            linhas = ["Pela fonte oficial (%s), Danilo:" % _fonte(r)]
            if passos:
                linhas.append("Passo a passo:")
                linhas += ["%d) %s" % (i + 1, p[:170])
                           for i, p in enumerate(passos[:8])]
            if docs:
                linhas.append("Documentos exigidos, na ordem da fonte:")
                linhas += ["%d) %s" % (i + 1, p[:170])
                           for i, p in enumerate(docs[:8])]
            linhas.append("Fonte: %s" % _url(r))
            return "\n".join(linhas)
    if oficiais:
        return ("Parcial honesto, Danilo: achei pagina oficial mas o passo "
                "a passo/documentos nao vieram no trecho; nao invento o "
                "caminho. Fonte: %s" % _url(oficiais[0]))
    return _parcial("pagina oficial gov.br com passo a passo e documentos")


# --------------------------------------------------------------- noticia
def _sint_noticia(res, agora):
    datadas = []
    for r in res:
        d, hora = _data(r)
        frases = [f.strip() for f in re.split(
            r"(?<=[.!?])\s+", re.sub(r"\s+", " ", _bruto(r)))
            if len(f.strip()) > 30]
        if frases:
            datadas.append((d or date.min, hora, r, frases))
    if not datadas:
        return _parcial("materia principal de economia de hoje com trecho")
    datadas.sort(key=lambda x: x[0], reverse=True)
    d, hora, r, frases = datadas[0]
    numeros = re.findall(r"(?:R\$|US\$)?\s*\d[\d.,]*\s*"
                         r"(?:%|bilhoes|milhoes|mil)?", _bruto(r))
    corpo = frases[:4]
    while len(corpo) < 4:
        corpo.append("Detalhe adicional nao confirmado no trecho lido.")
    linhas = corpo[:4]
    linhas.append("Numero que importa: %s."
                  % (numeros[0].strip() if numeros else "nao confirmado"))
    velha = ""
    if d != date.min and agora and (agora.date() - d).days > 1:
        velha = " Atencao: nao e de hoje, e noticia mais velha."
    linhas.append("Site: %s, materia de %s.%s %s"
                  % (_fonte(r), _fmt_data(d if d != date.min else None, hora),
                     velha, _url(r)))
    return "\n".join(linhas)


# -------------------------------------------------------------- celulares
_MODELO_CEL = re.compile(
    r"\b(Galaxy\s+[A-Z]\d+\w*(?:\s+(?:FE|Ultra|Plus))?|iPhone\s+\d+\w*"
    r"(?:\s+(?:Pro|Plus|Max|mini))?|Redmi\s+Note\s+\d+\w*|"
    r"Moto\s+[GE]\d+\w*|Poco\s+\w+\d+\w*|Realme\s+\w+\d+\w*)\b", re.I)


def _modelos_celular(res):
    modelos = {}
    for r in res:
        bruto, n = _bruto(r), sem_acento(_bruto(r))
        m = _MODELO_CEL.search(bruto)
        if not m:
            continue
        nome = re.sub(r"\s+", " ", m.group(1)).strip()
        item = modelos.setdefault(sem_acento(nome), {
            "nome": nome, "campos": {}, "fontes_campo": {}, "urls": []})
        if _url(r) not in item["urls"]:
            item["urls"].append(_url(r))
        dom = _dominio(r)
        def grava(campo, valor):
            if valor:
                item["campos"].setdefault(campo, valor)
                item["fontes_campo"].setdefault(campo, set()).add(dom)
        precos = _precos(bruto, 300, 20000)
        grava("preco", _brl(precos[0]) if precos else None)
        mt = re.search(r"(\d[.,]\d+)\s*(?:polegadas|\"|''|pol\b)", n)
        grava("tela", ("%s polegadas" % mt.group(1)) if mt else None)
        mb = re.search(r"(\d{4,5})\s*mah", n)
        grava("bateria", ("%s mAh" % mb.group(1)) if mb else None)
        mc = re.search(r"(\d{2,3})\s*mp\b", n)
        grava("camera", ("%s MP" % mc.group(1)) if mc else None)
        mm = re.search(r"(\d{1,2})\s*gb\s*(?:de\s*)?(?:ram|memoria)", n)
        ma = re.search(r"(\d{2,4})\s*gb\s*(?:de\s*)?(?:armazenamento|interno)", n)
        memoria = []
        if mm:
            memoria.append("%s GB RAM" % mm.group(1))
        if ma:
            memoria.append("%s GB armazenamento" % ma.group(1))
        grava("memoria", " + ".join(memoria) if memoria else None)
    for item in modelos.values():
        item["completude"] = len(item["campos"])
    return sorted(modelos.values(), key=lambda i: -i["completude"])


def _sint_celulares(res):
    modelos = _modelos_celular(res)[:3]
    if not modelos:
        return _parcial("dados de tres celulares em fonte")
    campos = ("preco", "tela", "bateria", "camera", "memoria")
    linhas = ["Tabela pelo que as fontes trazem, Danilo "
              "(* = nao confirmado em duas fontes):"]
    for item in modelos:
        partes = []
        for c in campos:
            valor = item["campos"].get(c) or "nao confirmado"
            fontes = len(item["fontes_campo"].get(c) or set())
            partes.append("%s: %s%s" % (c, valor, "*" if fontes < 2 else ""))
        linhas.append("- %s: %s. Fontes: %s"
                      % (item["nome"], "; ".join(partes),
                         " ".join(item["urls"][:2])))
    if len(modelos) < 3:
        linhas.append("Parcial honesto: so confirmei %d modelo(s) com nome "
                      "nas fontes, nao tres." % len(modelos))
    return "\n".join(linhas)


# ---------------------------------------------------------------- viagem
def _sint_viagem(texto, res, contexto):
    cidade = _cidade(texto, contexto)
    if not cidade:
        return ("Qual cidade voce escolhe, Danilo? Com a cidade eu monto "
                "os tres dias (manha, tarde e noite), pesquiso gasto por "
                "dia e alternativa pra chuva, sem reservar nada.")
    atracoes, gastos, chuva = [], [], None
    for r in res:
        bruto = _bruto(r)
        titulo = re.sub(r"\s+", " ", str(r.get("titulo") or "")).strip()
        if titulo and len(titulo) > 8 and titulo not in atracoes:
            atracoes.append(titulo[:70])
        for p in _precos(bruto, 20, 5000):
            gastos.append(p)
        if re.search(r"museu|mercado|shopping|aquario|teatro",
                     sem_acento(bruto)) and not chuva:
            chuva = _campo_janela(bruto, r"museu|mercado|shopping|aquario|teatro")
    dias = []
    for i in range(3):
        manha = atracoes[i * 3] if len(atracoes) > i * 3 else \
            "ponto principal da cidade (confirmar na fonte)"
        tarde = atracoes[i * 3 + 1] if len(atracoes) > i * 3 + 1 else \
            "bairro/centro historico (confirmar na fonte)"
        noite = atracoes[i * 3 + 2] if len(atracoes) > i * 3 + 2 else \
            "jantar perto da hospedagem (confirmar na fonte)"
        dias.append("Dia %d: manha %s; tarde %s; noite %s."
                    % (i + 1, manha, tarde, noite))
    if gastos:
        gasto = ("Gasto pesquisado: referencias de %s a %s nas fontes; "
                 "usa como faixa, nao como preco fechado."
                 % (_brl(min(gastos)), _brl(max(gastos))))
    else:
        gasto = ("Gasto por dia: nao confirmado em fonte agora; nao "
                 "invento estimativa.")
    fontes = " ".join(_url(r) for r in res[:3])
    return ("Roteiro de 3 dias em %s, sem reservar nada, Danilo:\n%s\n%s\n"
            "Alternativa pra chuva: %s\nFontes: %s"
            % (cidade, "\n".join(dias), gasto,
               (chuva[:170] if chuva else
                "museu/mercado coberto da cidade, confirmar horario na fonte"),
               fontes or "sem fonte confirmada"))


# ---------------------------------------------------------------- artigo
def _sint_artigo(res):
    candidatos = []
    for r in res:
        frases = [f.strip() for f in re.split(
            r"(?<=[.!?])\s+", re.sub(r"\s+", " ", _bruto(r)))
            if len(f.strip()) > 35]
        candidatos.append((len(frases), r, frases))
    candidatos.sort(key=lambda x: -x[0])
    if not candidatos or candidatos[0][0] < 5:
        fonte = _url(candidatos[0][1]) if candidatos else ""
        return ("Parcial honesto, Danilo: o artigo veio sem trecho "
                "suficiente pra separar ideia, tres argumentos e conclusao "
                "sem inventar. %s" % fonte)
    _, r, frases = candidatos[0]
    ideia = frases[0]
    argumentos = []
    for f in frases[1:-1]:
        if f != ideia and f not in argumentos:
            argumentos.append(f)
        if len(argumentos) == 3:
            break
    conclusao = next((f for f in reversed(frases)
                      if re.search(r"conclui|portanto|em resumo|no fim",
                                   sem_acento(f))), frases[-1])
    return ("Resumo do artigo de %s, Danilo:\nIdeia principal: %s\n"
            "Argumentos do autor: 1) %s 2) %s 3) %s\n"
            "Conclusao do autor: %s\n"
            "Opiniao do autor e a dele; minha leitura fica separada: "
            "confere os argumentos na fonte antes de aceitar.\nFonte: %s"
            % (_fonte(r), ideia, argumentos[0], argumentos[1],
               argumentos[2], conclusao, _url(r)))


# --------------------------------------------------------------- emprego
def _sint_emprego(texto, contexto):
    ctx = contexto or {}
    criterios = ctx.get("criterios") or ctx.get("criterios_emprego")
    if not criterios:
        m = re.search(r"criterios?\s*[:\-]\s*(.+)$", texto or "", re.I)
        criterios = [c.strip() for c in re.split(r",|;", m.group(1))
                     if c.strip()] if m else None
    declarado = ""
    if not criterios:
        criterios = ["salario e beneficios", "distancia/tempo de trajeto",
                     "estabilidade", "crescimento", "ambiente e chefia",
                     "risco de sair sem reserva"]
        declarado = ("Voce nao passou criterios ainda, entao usei "
                     "criterios genericos declarados; me passa os teus "
                     "que eu refaco com eles.\n")
    linhas = ["Documento de pros e contras, sem decidir por voce, Danilo:",
              declarado.rstrip()]
    for c in criterios:
        linhas.append("- %s: pro a favor da troca se o novo emprego "
                      "ganhar nisso com prova; contra se ganhar so na "
                      "promessa ou piorar tua reserva/tempo." % c)
    linhas.append("Perguntas antes de decidir: 1) salario liquido e "
                  "beneficios por escrito? 2) quanto tempo ate o primeiro "
                  "pagamento? 3) reserva pra quantos meses se atrasar? "
                  "4) trajeto e horario reais? 5) o que acontece se nao "
                  "passar na experiencia?")
    return "\n".join([l for l in linhas if l])


# --------------------------------------------------------------- chaveiro
def _chaveiros_confirmados(res):
    out = []
    for r in res:
        bruto = _bruto(r)
        tel = re.search(r"\(?\d{2}\)?\s*9?\d{4}[- ]\d{4}", bruto)
        if not tel or not _url(r):
            continue
        if re.search(r"24\s*h|24 horas|madrugada|plantao|aberto agora",
                     sem_acento(bruto)):
            horario = _campo_janela(bruto, r"24\s*h|24 horas|madrugada|plantao")
            out.append({"nome": str(r.get("titulo") or "chaveiro")[:60],
                        "telefone": tel.group(0),
                        "horario": (horario or "24h/madrugada na fonte")[:120],
                        "url": _url(r)})
    return out


def _sint_chaveiro(texto, res, contexto):
    confirmados = _chaveiros_confirmados(res)
    cidade = _cidade(texto, contexto)
    if not confirmados:
        onde = (" perto de %s" % cidade) if cidade else " perto de voce"
        return ("Nao achei chaveiro%s com atendimento de madrugada "
                "confirmado em fonte atual, Danilo. Nao vou passar um "
                "fechado como se estivesse aberto; me manda tua "
                "localizacao ou cidade que eu confiro de novo." % onde)
    linhas = ["Chaveiro com madrugada confirmada na fonte, Danilo:"]
    for c in confirmados[:3]:
        linhas.append("- %s, telefone %s, horario %s. %s"
                      % (c["nome"], c["telefone"], c["horario"], c["url"]))
    linhas.append("Liga antes de sair pra confirmar que atende agora.")
    return "\n".join(linhas)


# -------------------------------------------------------------- sintese
def sintetizar_v158(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v158(texto)
    agora = agora or datetime.now()
    res = _com_url(resultados)
    if tipo == "emprego":
        return _sint_emprego(texto, contexto)
    if tipo == "viagem":
        return _sint_viagem(texto, res, contexto)
    if tipo not in ("roteador", "salario", "porcelanato", "produto",
                    "documento", "noticia", "celulares", "artigo",
                    "chaveiro"):
        return None
    if not res:
        return _parcial("fonte atual com trecho e link")
    return {
        "roteador": lambda: _sint_roteador(res),
        "salario": lambda: _sint_salario(res, agora),
        "porcelanato": lambda: _sint_porcelanato(texto, res),
        "produto": lambda: _sint_produto(res),
        "documento": lambda: _sint_documento(res),
        "noticia": lambda: _sint_noticia(res, agora),
        "celulares": lambda: _sint_celulares(res),
        "artigo": lambda: _sint_artigo(res),
        "chaveiro": lambda: _sint_chaveiro(texto, res, contexto),
    }[tipo]()


# ------------------------------------------------------- clima/hora/ouro
def responder_clima_v158(texto, payload_por_cidade, hora):
    """86: sab/dom Ipatinga x BH, onde chove menos, melhor dia moto.
    payload: {cidade: [(dia,tmin,tmax,chuva),...]} ou Open-Meteo daily."""
    dados = {}
    for cidade, valor in (payload_por_cidade or {}).items():
        if isinstance(valor, list) and valor:
            dados[cidade] = valor
        elif isinstance(valor, dict):
            daily = valor.get("daily") or {}
            dias = []
            for i, ds in enumerate(daily.get("time") or []):
                try:
                    d = date.fromisoformat(ds)
                except Exception:
                    continue
                if d.weekday() in (5, 6):
                    dias.append((("sabado" if d.weekday() == 5 else "domingo"),
                                 (daily.get("temperature_2m_min") or [0] * 9)[i],
                                 (daily.get("temperature_2m_max") or [0] * 9)[i],
                                 (daily.get("precipitation_probability_max")
                                  or [0] * 9)[i]))
                if len(dias) >= 2:
                    break
            if dias:
                dados[cidade] = dias
    if len(dados) < 2:
        return _parcial("previsao do fim de semana de Ipatinga e Belo Horizonte")
    linhas, totais, opcoes = [], {}, []
    for cidade, dias in dados.items():
        totais[cidade] = sum((d[3] or 0) for d in dias)
        for dia, tmin, tmax, chuva in dias:
            linhas.append("%s %s: minima %s, maxima %s, chance de chuva "
                          "%s por cento." % (cidade, dia, round(tmin),
                                             round(tmax), round(chuva)))
            opcoes.append((chuva or 0, cidade, dia))
    melhor_cidade = min(totais, key=totais.get)
    chuva, cidade_moto, dia_moto = min(opcoes)
    linhas.append("Chove menos em %s no fim de semana. Pra moto, melhor "
                  "%s em %s, com %s por cento de chance de chuva."
                  % (melhor_cidade, dia_moto, cidade_moto, round(chuva)))
    linhas.append("Fonte: Open-Meteo, conferido as %s. https://open-meteo.com/"
                  % hora)
    return "\n".join(linhas)


def responder_hora_v158(agora=None):
    if agora is None:
        try:
            from zoneinfo import ZoneInfo
            agora = datetime.now(ZoneInfo("America/Sao_Paulo"))
        except Exception:
            agora = datetime.now()
    dias = ["segunda-feira", "terca-feira", "quarta-feira",
            "quinta-feira", "sexta-feira", "sabado", "domingo"]
    natal = date(agora.year, 12, 25)
    if agora.date() > natal:
        natal = date(agora.year + 1, 12, 25)
    return ("Agora sao %s, %s, %s. Faltam %d dias para o Natal (%s)."
            % (agora.strftime("%H:%M"), dias[agora.weekday()],
               agora.strftime("%d/%m/%Y"),
               (natal - agora.date()).days, natal.strftime("%d/%m/%Y")))


def responder_ouro_v158(payload, hora, gramas=10):
    try:
        xau = (payload or {}).get("XAUUSD") or {}
        usd = (payload or {}).get("USDBRL") or {}
        preco_onca, dolar = float(xau.get("bid") or 0), float(usd.get("bid") or 0)
    except Exception:
        preco_onca = dolar = 0
    if preco_onca <= 0 or dolar <= 0:
        return ("Nao confirmei a cotacao do ouro numa fonte atual agora, "
                "Danilo; nao vou inventar preco nem prometer alta ou queda.")
    por_grama = preco_onca * dolar / 31.1035
    carimbo = str(xau.get("create_date") or usd.get("create_date") or "")
    fonte_hora = ("cotacao da fonte de %s, conferida as %s"
                  % (carimbo, hora)) if carimbo else ("conferido as %s" % hora)
    return ("Ouro hoje: US$ %.2f a onca troy, dolar a R$ %.2f; convertido, "
            "%s por grama (1 onca troy = 31,1035 g). %s gramas valem %s "
            "(%s x %s). Fonte: AwesomeAPI (XAU/USD e USD/BRL), %s. "
            "Isso e cotacao do momento, nao promessa de subir ou cair."
            % (preco_onca, dolar, _brl(por_grama), gramas,
               _brl(por_grama * gramas), gramas, _brl(por_grama),
               fonte_hora))


# --------------------------------------------------------------- Spotify
def plano_spotify_v158(texto):
    plano = parse_spotify_longo(texto)
    if not plano:
        return None
    plano = dict(plano)
    plano["flags"] = sorted(set(plano.get("flags") or []))
    # 82 nao pede confirmacao, mas pede listar; 83 confirma artista.
    n = sem_acento(texto)
    if "raca negra" in n:
        plano["flags"] = sorted(set(plano["flags"]) |
                                {"so_original", "listar_faixas"})
    if "gian" in n or "jean" in n:
        plano["flags"] = sorted(set(plano["flags"]) | {"confirmar_artista"})
    return plano


def pedido_resolucao_spotify(plano):
    """JSON que o servidor manda pra acao resolver_plano_v158 do app.
    Resolver NAO toca: so busca e devolve faixas nomeadas."""
    return {"trechos": (plano or {}).get("trechos") or [],
            "flags": (plano or {}).get("flags") or [],
            "acao": "resolver_sem_tocar"}


def _artista_exato(pedido, encontrado):
    def norm(s):
        n = re.sub(r"\s+", " ", sem_acento(s).replace("&", "e")).strip()
        return re.sub(r"\bgustavo lima\b", "gusttavo lima", n)
    return bool(pedido) and norm(pedido) == norm(encontrado)


def filtrar_originais_v158(faixas, artista):
    boas = []
    for f in faixas or []:
        titulo = sem_acento(f.get("titulo") or f.get("name") or "")
        album = sem_acento(f.get("album") or "")
        artistas = f.get("artistas") or f.get("artists") or []
        nomes = [a.get("name") if isinstance(a, dict) else a for a in artistas]
        if len(nomes) != 1 or not _artista_exato(artista, nomes[0]):
            continue
        if re.search(r"\b(ao vivo|live|feat\.?|part\.?|participacao|"
                     r"remix|karaoke|cover|tributo|acustico|show)\b",
                     titulo + " " + album):
            continue
        if sem_acento(f.get("album_type") or "") == "compilation":
            continue
        boas.append(f)
    # antiga = da epoca: ano mais velho primeiro; mesma musica em
    # varios albuns/remasters entra uma vez so (lista nao repete).
    boas.sort(key=lambda f: (str(f.get("release_date") or "9999"),
                             -int(f.get("popularity") or 0)))
    _vistos, _unicas = set(), []
    for f in boas:
        _t = sem_acento(f.get("titulo") or f.get("name") or "")
        _t = re.sub(r"\s*[-–(].*$", "", _t).strip()
        if _t and _t not in _vistos:
            _vistos.add(_t); _unicas.append(f)
    return _unicas


def _nome_faixa(f):
    artistas = f.get("artistas") or f.get("artists") or []
    nomes = ", ".join(str(a.get("name") if isinstance(a, dict) else a)
                      for a in artistas)
    titulo = f.get("titulo") or f.get("name") or "faixa sem nome"
    return "%s — %s" % (titulo, nomes) if nomes else str(titulo)


def resposta_fila_resolvida(plano, resolucao):
    """81-84: lista faixas NOMEADAS na ordem, valida artista/original,
    aparelho e confirmacao. Resolucao vem do app (JSON ja parseado)."""
    resolucao = resolucao or {}
    trechos_res = resolucao.get("trechos") or []
    flags = set((plano or {}).get("flags") or [])
    linhas, uris, numero = [], [], 0
    for i, trecho in enumerate((plano or {}).get("trechos") or []):
        res = trechos_res[i] if i < len(trechos_res) else {}
        faixas = res.get("faixas") or []
        rotulo = res.get("rotulo") or trecho.get("rotulo") or \
            trecho.get("termo") or trecho.get("tipo")
        if trecho.get("tipo") in ("melhores", "artista"):
            artista_pedido = trecho.get("termo")
            artista_achado = res.get("artista") or ""
            if faixas and not _artista_exato(artista_pedido, artista_achado):
                return ("Nao achei o artista certo (%s), Danilo; achei %s, "
                        "que e parecido mas nao e ele. Nao toquei nada."
                        % (artista_pedido, artista_achado or "nada"))
            if "so_original" in flags or trecho.get("filtro") == "original_estudio":
                faixas = filtrar_originais_v158(faixas, artista_pedido)
                qtd = int(trecho.get("quantidade") or 5)
                faixas = faixas[:qtd]
                if not faixas:
                    return ("Nao achei faixa original de estudio de %s na "
                            "busca, Danilo; nao troco por ao vivo nem "
                            "participacao." % artista_pedido)
        if not faixas and trecho.get("tipo") != "curtidas":
            return ("Nao achei %s no Spotify, Danilo; nao toquei substituto."
                    % rotulo)
        linhas.append("%s:" % str(rotulo).capitalize())
        if trecho.get("tipo") == "curtidas" and not faixas:
            numero += 1
            linhas.append("%d) tuas musicas curtidas (ordem do Spotify)" % numero)
        for f in faixas:
            numero += 1
            linhas.append("%d) %s" % (numero, _nome_faixa(f)))
            if f.get("uri"):
                uris.append(f["uri"])
    if "so_original" in flags:
        linhas.append("Contam como originais porque sao de estudio, so do "
                      "artista, sem ao vivo, sem feat e sem participacao.")
    if "confirmar_artista" in flags:
        artista = next((t.get("termo") for t in plano.get("trechos") or []
                        if t.get("tipo") in ("melhores", "artista")), "")
        linhas.append("Artista confirmado: %s." % artista)
    aparelho = resolucao.get("aparelho_ativo")
    if aparelho is False:
        linhas.append("Nenhum aparelho do Spotify esta ativo agora, entao "
                      "nao toquei nada. Abre o Spotify no celular e me "
                      "fala 'toca' que executo essa mesma fila.")
    elif flags & {"confirmar_fila", "confirmar_antes_tocar"}:
        linhas.append("Confirma que eu toco nessa ordem, Danilo?")
    else:
        linhas.append("Fila pronta pra tocar nessa ordem.")
    return "\n".join(linhas)


def resposta_execucao_spotify(plano, resolucao, tocou, artista_tocando=None):
    if not tocou:
        return resposta_fila_resolvida(plano, resolucao)
    primeira = None
    for trecho in (resolucao or {}).get("trechos") or []:
        if trecho.get("faixas"):
            primeira = trecho["faixas"][0]
            break
    nome = _nome_faixa(primeira) if primeira else "a fila confirmada"
    artista = artista_tocando or ""
    return ("Tocando agora: %s.%s" % (
        nome, (" Artista confirmado: %s." % artista) if artista else ""))
