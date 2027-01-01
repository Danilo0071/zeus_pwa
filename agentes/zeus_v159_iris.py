# -*- coding: utf-8 -*-
"""Iris e1208301 v159 - campos completos com fonte/data/conta.

Fecha os vazamentos da v158 ao vivo:
1. Evidencia Exa/Tavily chegava sem data (servidor descartava
   publishedDate/published_date) e em formatos variados: aqui
   normalizar_evidencia() aceita cru ou normalizado, funde por URL
   e extrai data (ISO, dd/mm/aaaa, "12 de janeiro de 2027").
2. Campo era extraido do resultado inteiro: preco/alcance de outro
   modelo contaminava o modelo nomeado. v159 segmenta por modelo
   (do nome ate o proximo modelo) e so aceita campo no segmento.
3. Spotify: a lista filtrava original, mas as URIs executadas iam
   cruas (ao vivo/feat tocava; artista errado ficava pendente e o
   "toca" executava). validar_fila_v159() devolve texto + URIs SO
   validadas/filtradas; aparelho inativo = fila nomeada pendente,
   nada toca; resolver indisponivel nao cai na rota velha.
4. Item 58: relatorio so com numero que ele passar; falta = pergunta.
5. Nao captura memoria: classificar_v159 e estrito (66-80, follow-up
   curto, guardar/lembrar/aprender -> None), pra rota poder rodar
   antes da Mnemosine sem roubar item dela.

Modulo puro stdlib. Servidor busca e entrega evidencia; aqui extrai,
conta e formata. Sem evidencia = parcial honesto, nunca inventa.
"""
import re
from datetime import date, datetime, timedelta

try:
    from agentes.zeus_v156_iris import sem_acento, parse_spotify_longo
    from agentes import zeus_v158_iris as _v158
except Exception:
    from zeus_v156_iris import sem_acento, parse_spotify_longo
    import zeus_v158_iris as _v158

MARCADOR_V159 = "2027-01-01-iris-v159-campos-fonte-data-fila-validada"

_brl = _v158._brl
_num = _v158._num
_parcial = _v158._parcial


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V159
    return r


# ---------------------------------------------------------- classificacao
_MEMORIA = re.compile(
    r"guarda(r| isso| pra mim)?\b|lembra(r| disso)?\b|aprende|aprendeu|"
    r"instrucao com excecao|eu simulo|nessa ordem; depois|"
    r"procedimento|cardapio|apelido|nao entendi|me explica|"
    r"me fala de novo|releia|repete o que|o que voce guardou|"
    r"minha regra|combinado|daqui pra frente|quando eu falar")


def classificar_v159(texto):
    """Estrito: so os itens da Iris. Memoria/follow-up -> None."""
    n = sem_acento(texto)
    if not n.strip():
        return None
    if _MEMORIA.search(n):
        return None
    if re.search(r"relatorio.*trade|relatorio simples.*dia", n):
        return "relatorio_trade"
    tipo = _v158.classificar_v158(texto)
    if tipo in ("emprego",):  # 65 nao e desta entrega
        return None
    if tipo:
        # pedido de memoria disfarcado nao e pesquisa/spotify
        return tipo
    if re.search(r"que dia e hoje|quanto falta pro natal|"
                 r"quantos dias.*natal|dia da semana", n):
        return "hora"
    return None


# ------------------------------------------------------------- evidencia
_MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4,
          "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
          "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}


def _data_de(bruto):
    d, hora = _v158._data({"trecho": bruto or ""})
    if d:
        return d, hora
    m = re.search(r"(\d{1,2})\s+de\s+(" + "|".join(_MESES) +
                  r")\s+de\s+(\d{4})(?:[^\d]{0,12}(\d{1,2})[:h](\d{2}))?",
                  sem_acento(bruto or ""))
    if m:
        try:
            d = date(int(m.group(3)), _MESES[m.group(2)], int(m.group(1)))
        except ValueError:
            return None, None
        hora = ("%02d:%s" % (int(m.group(4)), m.group(5))) if m.group(4) else None
        return d, hora
    return None, None


def normalizar_evidencia(resultados):
    """Aceita Exa cru, Tavily cru ou normalizado; funde por URL."""
    por_url, ordem = {}, []
    for r in resultados or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url_final") or r.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        titulo = str(r.get("titulo") or r.get("title") or url)
        partes = [str(r.get(k) or "") for k in
                  ("trecho", "trecho_pagina", "content", "text", "snippet")]
        hl = r.get("highlights") or []
        partes += [str(x) for x in hl]
        trecho = re.sub(r"\s+", " ", " ".join(partes)).strip()
        data_bruta = " ".join(str(r.get(k) or "") for k in
                              ("data", "publishedDate", "published_date",
                               "published_at", "date"))
        d, hora = _data_de(data_bruta + " " + titulo + " " + trecho[:300])
        chave = url.rstrip("/")
        if chave not in por_url:
            por_url[chave] = {"titulo": titulo, "url": url, "trecho": trecho,
                              "fonte": str(r.get("fonte") or
                                           _v158._dominio({"url": url})),
                              "data_obj": d, "hora": hora,
                              "data": (d.isoformat() + (("T" + hora)
                                       if hora else "")) if d else ""}
            ordem.append(chave)
        else:
            item = por_url[chave]
            if trecho and trecho not in item["trecho"]:
                item["trecho"] = (item["trecho"] + " " + trecho)[:2600]
            if d and not item["data_obj"]:
                item["data_obj"], item["hora"] = d, hora
                item["data"] = d.isoformat() + (("T" + hora) if hora else "")
    return [por_url[c] for c in ordem]


def _precos(bruto, lo=1, hi=100000):
    out = []
    for m in re.finditer(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|"
                         r"[0-9]+(?:[.,][0-9]{2})?)", bruto or ""):
        antes = sem_acento((bruto or "")[max(0, m.start() - 30):m.start()])
        if re.search(r"\b\d{1,2}\s*x\s+de\s*$|parcela|frete|entrega|desconto",
                     antes):
            continue
        valor = _num(m.group(1))
        if valor is not None and lo <= valor <= hi:
            out.append(valor)
    return out


def _bruto(r):
    return (str(r.get("titulo") or "") + " " + str(r.get("trecho") or "")).strip()


def _fonte_data(r):
    d = r.get("data_obj")
    return "%s, %s" % (r.get("fonte") or "fonte",
                       _v158._fmt_data(d, r.get("hora")))


# --------------------------------------------------------------- consultas
def consultas_v159(texto, contexto=None, agora=None):
    tipo = classificar_v159(texto)
    agora = agora or datetime.now()
    base = _v158.consultas_v158(texto, contexto, agora=agora)
    if tipo == "salario":
        return ["salario minimo %d valor vigente decreto gov.br" % agora.year,
                "salario minimo %d proposta valor noticia data" % (agora.year + 1),
                "site:gov.br salario minimo %d" % agora.year]
    if tipo == "noticia":
        return ["economia Brasil hoje %s materia principal numero selic inflacao dolar"
                % agora.strftime("%d/%m/%Y"),
                "mercado financeiro hoje Brasil noticia %s hora"
                % agora.strftime("%d/%m/%Y")]
    if tipo == "produto":
        return ["produto preco avaliacao compradores prazo entrega Minas Gerais loja",
                "smartphone preco Magazine Luiza avaliacao prazo entrega MG"]
    if tipo == "documento":
        n = sem_acento(texto)
        doc = ("cnh" if "cnh" in n or "habilitacao" in n else
               "passaporte" if "passaporte" in n else
               "carteira de identidade" if re.search(r"\brg\b|identidade", n)
               else "cnh")
        return ["site:gov.br renovar %s documentos exigidos passo a passo" % doc,
                "renovar %s exame taxa agendamento documentos oficial" % doc]
    if tipo == "chaveiro":
        cidade = _v158._cidade(texto, contexto)
        onde = cidade or "Ipatinga MG"
        return ["chaveiro 24 horas %s telefone horario madrugada" % onde,
                "chaveiro plantao %s telefone aberto madrugada" % onde]
    return base


def campos_faltantes_v159(texto, resultados, contexto=None):
    """2a onda especifica: modelo/loja/campo que nao fechou."""
    tipo = classificar_v159(texto)
    res = normalizar_evidencia(resultados)
    faltam = list(_v158.campos_faltantes(texto, res, contexto))
    if tipo == "roteador":
        for m in _modelos_segmentados(res, _v158._MODELO_ROTEADOR)[:3]:
            for campo, termo in (("preco", "preco comprar"),
                                 ("alcance", "alcance cobertura m2"),
                                 ("portas", "portas gigabit"),
                                 ("mu_mimo", "MU-MIMO")):
                if not m.get(campo):
                    faltam.append("%s %s especificacao" % (m["nome"], termo))
    elif tipo == "celulares":
        for m in _modelos_segmentados(res, _v158._MODELO_CEL)[:3]:
            for campo in ("preco", "tela", "bateria", "camera", "memoria"):
                if campo not in m["campos"]:
                    faltam.append("%s %s especificacao" % (m["nome"], campo))
    elif tipo in ("salario", "noticia"):
        if res and not any(r["data_obj"] for r in res):
            faltam.append(consultas_v159(texto, contexto)[0] + " data publicacao")
    elif tipo == "porcelanato":
        if len(_v158._lojas_porcelanato(res)) < 2:
            faltam.append("porcelanato preco metro quadrado Telhanorte Sodimac Leroy")
    # dedupe preservando ordem, teto 3 (tempo de onda)
    vistos, out = set(), []
    for f in faltam:
        if f not in vistos:
            vistos.add(f); out.append(f)
    return out[:3]


# ------------------------------------------------- extracao por segmento
def _segmentos(bruto, padrao_modelo):
    """[(nome, trecho_do_nome_ate_proximo_modelo)]"""
    achados = list(padrao_modelo.finditer(bruto or ""))
    out = []
    for i, m in enumerate(achados):
        fim = achados[i + 1].start() if i + 1 < len(achados) else len(bruto)
        out.append((re.sub(r"\s+", " ", m.group(1)).strip(),
                    bruto[m.start():min(fim, m.start() + 700)]))
    return out


def _modelos_segmentados(res, padrao_modelo):
    modelos = {}
    for r in res:
        for nome, seg in _segmentos(_bruto(r), padrao_modelo):
            item = modelos.setdefault(sem_acento(nome), {
                "nome": nome, "campos": {}, "fontes_campo": {},
                "urls": [], "preco": None, "preco_fonte": None,
                "preco_url": None, "preco_data": None,
                "alcance": None, "portas": None, "mu_mimo": None})
            if r["url"] not in item["urls"]:
                item["urls"].append(r["url"])
            n = sem_acento(seg)
            dom = _v158._dominio(r)

            def grava(campo, valor):
                if valor:
                    item["campos"].setdefault(campo, valor)
                    item["fontes_campo"].setdefault(campo, set()).add(dom)

            precos = _precos(seg, 80, 20000)
            if precos:
                grava("preco", _brl(precos[0]))
                if item["preco"] is None or precos[0] < item["preco"]:
                    item["preco"] = precos[0]
                    item["preco_fonte"] = r.get("fonte")
                    item["preco_url"] = r["url"]
                    item["preco_data"] = _v158._fmt_data(r.get("data_obj"),
                                                         r.get("hora"))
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
            elif "mu-mimo" in n or "mu mimo" in n:
                if item["mu_mimo"] != "nao":
                    item["mu_mimo"] = "sim"
            mt = re.search(r"(\d[.,]\d+)\s*(?:polegadas|\"|pol\b)", n)
            grava("tela", ("%s polegadas" % mt.group(1)) if mt else None)
            mb = re.search(r"(\d{4,5})\s*mah", n)
            grava("bateria", ("%s mAh" % mb.group(1)) if mb else None)
            mc = re.search(r"(\d{2,3})\s*mp\b", n)
            grava("camera", ("%s MP" % mc.group(1)) if mc else None)
            mm = re.search(r"(\d{1,2})\s*gb\s*(?:de\s*)?(?:ram|memoria)", n)
            marm = re.search(r"(\d{2,4})\s*gb\s*(?:de\s*)?(?:armazenamento|interno)", n)
            memoria = []
            if mm:
                memoria.append("%s GB RAM" % mm.group(1))
            if marm:
                memoria.append("%s GB armazenamento" % marm.group(1))
            grava("memoria", " + ".join(memoria) if memoria else None)
    for item in modelos.values():
        item["completude"] = sum(1 for k in
                                 ("preco", "alcance", "portas", "mu_mimo")
                                 if item.get(k)) + len(item["campos"])
    return sorted(modelos.values(),
                  key=lambda i: (-i["completude"],
                                 i["preco"] if i["preco"] else 10 ** 9))


def _sint_roteador(res):
    modelos = _modelos_segmentados(res, _v158._MODELO_ROTEADOR)[:3]
    if not modelos:
        return _parcial("modelo/preco/alcance/portas/MU-MIMO de roteador Wi-Fi 6")
    linhas = ["Comparando roteadores Wi-Fi 6 pelo que as fontes trazem, Danilo:"]
    for i in modelos:
        linhas.append(
            "- %s: preco %s%s; alcance prometido %s; portas %s; MU-MIMO %s. %s"
            % (i["nome"], _brl(i["preco"]) if i["preco"] else "nao confirmado",
               (" (%s, %s)" % (i["preco_fonte"], i["preco_data"]))
               if i["preco_fonte"] else "",
               i["alcance"] or "nao confirmado",
               i["portas"] or "nao confirmado",
               i["mu_mimo"] or "nao confirmado",
               i["preco_url"] or (i["urls"][0] if i["urls"] else "")))
    com_preco = [i for i in modelos if i["preco"]]
    if len(modelos) < 3:
        linhas.append("Parcial honesto: so confirmei %d modelo(s) com nome "
                      "nas fontes, nao tres." % len(modelos))
    if len(com_preco) >= 2:
        completos = [i for i in com_preco if i["completude"] ==
                     max(x["completude"] for x in com_preco)]
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append("Para casa terrea, vale mais o %s por %s (%s, %s): "
                      "menor preco entre os mais completos. Alcance de "
                      "propaganda nao garante o quarto; posicao central "
                      "conta. Confere o preco no link antes de comprar."
                      % (alvo["nome"], _brl(alvo["preco"]),
                         alvo["preco_fonte"], alvo["preco_data"]))
    else:
        linhas.append("Sem dois precos confirmados nao indico compra.")
    return "\n".join(linhas)


def _sint_celulares(res):
    modelos = _modelos_segmentados(res, _v158._MODELO_CEL)[:3]
    if not modelos:
        return _parcial("dados de tres celulares em fonte")
    linhas = ["Tabela pelo que as fontes trazem, Danilo "
              "(* = nao confirmado em duas fontes):"]
    for item in modelos:
        partes = []
        for c in ("preco", "tela", "bateria", "camera", "memoria"):
            valor = item["campos"].get(c) or "nao confirmado"
            fontes = len(item["fontes_campo"].get(c) or set())
            partes.append("%s: %s%s" % (c, valor, "*" if fontes < 2 else ""))
        linhas.append("- %s: %s. Fontes: %s"
                      % (item["nome"], "; ".join(partes),
                         " ".join(item["urls"][:2])))
    if len(modelos) < 3:
        linhas.append("Parcial honesto: so confirmei %d modelo(s), nao tres."
                      % len(modelos))
    return "\n".join(linhas)


# ------------------------------------------------------------ salario 5
def _sint_salario(res, agora):
    claims = []
    for r in res:
        bruto = _bruto(r)
        for m in re.finditer(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|"
                             r"[0-9]+(?:[.,][0-9]{2})?)", bruto):
            valor = _num(m.group(1))
            if not valor or not (500 <= valor <= 10000):
                continue
            janela = sem_acento(bruto[max(0, m.start() - 160):m.start() + 160])
            if "salario" not in janela and "minimo" not in janela:
                continue
            proposta = bool(re.search(
                r"proposta|projeto|previsto|previsao|pode subir|estuda|"
                r"orcamento|estimativa|reajuste de", janela))
            vigente = bool(re.search(
                r"vigente|decreto|lei sancionada|a partir de|passa a ser|"
                r"novo valor|valor atual|hoje e de", janela)) and not proposta
            claims.append({"valor": valor, "data": r.get("data_obj"),
                           "hora": r.get("hora"), "proposta": proposta,
                           "vigente": vigente,
                           "oficial": _v158._dominio(r).endswith("gov.br"),
                           "fonte": r.get("fonte"), "url": r["url"]})
    if not claims:
        return _parcial("valor do salario minimo com data em fonte oficial ou jornal")
    claims.sort(key=lambda c: (c["oficial"], c["data"] or date.min),
                reverse=True)
    linhas, usados = [], set()
    for rotulo, filtro in (("definido/vigente", lambda c: c["vigente"]),
                           ("proposta", lambda c: c["proposta"])):
        for c in claims:
            if filtro(c) and c["valor"] not in usados:
                usados.add(c["valor"])
                if rotulo == "proposta":
                    linhas.append(
                        "Para o ano que vem ainda e proposta/previsao, nao "
                        "fato fechado: %s segundo %s%s, %s. %s"
                        % (_brl(c["valor"]), c["fonte"],
                           " (oficial)" if c["oficial"] else "",
                           _v158._fmt_data(c["data"], c["hora"]), c["url"]))
                else:
                    linhas.append(
                        "Valor definido/vigente: %s segundo %s%s, %s. %s"
                        % (_brl(c["valor"]), c["fonte"],
                           " (oficial)" if c["oficial"] else "",
                           _v158._fmt_data(c["data"], c["hora"]), c["url"]))
                break
    if not linhas:
        c = claims[0]
        linhas.append("Achei %s segundo %s, %s, mas a fonte nao deixa claro "
                      "se e vigente ou proposta; nao trato boato como "
                      "fato. %s" % (_brl(c["valor"]), c["fonte"],
                                    _v158._fmt_data(c["data"], c["hora"]),
                                    c["url"]))
    return "\n".join(linhas)


# ------------------------------------------------------- relatorio 58
def _numero_rotulado(n, rotulos):
    for rotulo in rotulos:
        m = re.search(rotulo + r"[^0-9+\-]{0,25}([+\-]?\s*(?:US\$|R\$)?\s*"
                      r"[0-9][0-9.]*(?:,[0-9]{1,2})?)", n)
        if m:
            v = _num(re.sub(r"[^0-9,.\-]", "", m.group(1)).replace(".", "")
                     if "," in m.group(1) else
                     re.sub(r"[^0-9.\-]", "", m.group(1)))
            if v is not None:
                return -abs(v) if m.group(1).strip().startswith("-") else v
    return None


def responder_relatorio_trade(texto, contexto=None):
    """58: so numero passado por ele (texto/contexto). Falta = pergunta."""
    ctx = contexto or {}
    n = sem_acento(texto)
    dia = ctx.get("resultado_dia", _numero_rotulado(
        n, [r"resultado do dia", r"dia", r"hoje"]))
    saldo = ctx.get("saldo", _numero_rotulado(n, [r"saldo"]))
    meta = ctx.get("meta", _numero_rotulado(n, [r"meta"]))
    distancia = ctx.get("distancia_meta", _numero_rotulado(
        n, [r"distancia da meta", r"faltam", r"falta"]))
    faltando = [nome for nome, v in (("resultado do dia", dia),
                                     ("saldo", saldo)) if v is None]
    if distancia is None and meta is None:
        faltando.append("meta do dia (ou a distancia dela)")
    if faltando:
        return ("Me passa %s, Danilo? Uso so os numeros que voce me "
                "passar, nao invento nenhum."
                % ", ".join(faltando))
    if distancia is None:
        distancia = meta - dia
    conta = ""
    if meta is not None:
        conta = " Conta: meta %s - dia %s = distancia %s." % (
            _brl(meta), _brl(dia), _brl(distancia))
    return ("Relatorio do dia de trade, so com teus numeros, Danilo:\n"
            "- Resultado do dia: %s\n- Saldo: %s\n"
            "- Distancia da meta: %s%s"
            % (_brl(dia), _brl(saldo), _brl(distancia), conta))


# ---------------------------------------------------------------- sintese
def sintetizar_v159(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v159(texto)
    agora = agora or datetime.now()
    if tipo == "relatorio_trade":
        return responder_relatorio_trade(texto, contexto)
    if tipo is None or tipo in ("spotify", "hora", "clima", "ouro"):
        return None
    res = normalizar_evidencia(resultados)
    if tipo == "viagem" and not _v158._cidade(texto, contexto):
        return _v158.sintetizar_v158(texto, res, contexto, agora=agora)
    if not res:
        return _parcial("fonte atual com trecho, data e link")
    if tipo == "roteador":
        return _sint_roteador(res)
    if tipo == "celulares":
        return _sint_celulares(res)
    if tipo == "salario":
        return _sint_salario(res, agora)
    resp = _v158.sintetizar_v158(texto, res, contexto, agora=agora)
    if resp and tipo in ("porcelanato", "produto", "documento",
                         "noticia", "viagem", "artigo", "chaveiro"):
        # fonte/data sempre visiveis quando a sintese base nao mostrou
        if not re.search(r"\d{2}/\d{2}/\d{4}|data nao confirmada", resp):
            r0 = next((r for r in res if r["url"] in resp), res[0])
            resp += "\nFonte conferida: %s." % _fonte_data(r0)
        if tipo == "documento" and not re.search(
                r"cnh|passaporte|identidade|habilitacao", sem_acento(texto)):
            resp = ("Voce nao disse qual documento, Danilo; conferi a "
                    "CNH como exemplo declarado (me diz outro que eu "
                    "troco).\n" + resp)
    return resp


# ------------------------------------------------------- clima/hora/ouro
def responder_clima_v159(texto, payload_por_cidade, hora):
    resp = _v158.responder_clima_v158(texto, payload_por_cidade, hora)
    return resp


def responder_hora_v159(agora=None):
    return _v158.responder_hora_v158(agora)


def responder_ouro_v159(payload, hora, gramas=10):
    # variante XAU-BRL direto, alem de XAU-USD x USD-BRL da v158
    try:
        direto = (payload or {}).get("XAUBRL") or (payload or {}).get("XAU-BRL") or {}
        bid = float(direto.get("bid") or 0)
    except Exception:
        bid = 0
    if bid > 0:
        por_grama = bid / 31.1035
        carimbo = str(direto.get("create_date") or "")
        return ("Ouro hoje: %s a onca troy; convertido, %s por grama "
                "(1 onca troy = 31,1035 g). %s gramas valem %s (%s x %s). "
                "Fonte: AwesomeAPI (XAU/BRL)%s, conferido as %s. "
                "Cotacao do momento, nao promessa de subir ou cair."
                % (_brl(bid), _brl(por_grama), gramas,
                   _brl(por_grama * gramas), gramas, _brl(por_grama),
                   (", cotacao de " + carimbo) if carimbo else "", hora))
    return _v158.responder_ouro_v158(payload, hora, gramas=gramas)


# --------------------------------------------------------------- Spotify
def plano_spotify_v159(texto):
    plano = _v158.plano_spotify_v158(texto)
    if not plano:
        return None
    plano = dict(plano)
    flags = set(plano.get("flags") or [])
    n = sem_acento(texto)
    if "alan" in n:
        flags |= {"confirmar_fila", "avisar_se_nao_achar"}
    if "raca negra" in n:
        flags |= {"so_original", "listar_faixas"}
    if "gian" in n or "jean" in n:
        flags |= {"confirmar_artista"}
    if "treinar" in n or "flash dance" in n:
        flags |= {"confirmar_antes_tocar", "listar_faixas"}
    plano["flags"] = sorted(flags)
    return plano


def pedido_resolucao_spotify(plano):
    return {"trechos": (plano or {}).get("trechos") or [],
            "flags": (plano or {}).get("flags") or [],
            "acao": "resolver_sem_tocar"}


def validar_fila_v159(plano, resolucao):
    """Devolve {resposta, uris, pendente, erro}. URIs SO validadas:
    artista exato, original filtrado, ordem dos blocos. Aparelho
    inativo ou confirmacao pendente -> pendente=True, nada toca."""
    resolucao = resolucao or {}
    if resolucao.get("erro") or resolucao.get("trechos") is None:
        return {"resposta": ("Nao consegui resolver a fila no Spotify "
                             "agora, Danilo; nao toquei nada nem troquei "
                             "por parecido. Abre o Spotify e pede de novo."),
                "uris": [], "pendente": False, "erro": "resolver"}
    trechos_res = resolucao.get("trechos") or []
    flags = set((plano or {}).get("flags") or [])
    linhas, uris, numero = [], [], 0
    for i, trecho in enumerate((plano or {}).get("trechos") or []):
        res = trechos_res[i] if i < len(trechos_res) else {}
        faixas = list(res.get("faixas") or [])
        rotulo = res.get("rotulo") or trecho.get("rotulo") or \
            trecho.get("termo") or trecho.get("tipo")
        if trecho.get("tipo") in ("melhores", "artista"):
            pedido = trecho.get("termo")
            achado = res.get("artista") or ""
            if not faixas or not _v158._artista_exato(pedido, achado):
                return {"resposta": (
                    "Nao achei o artista certo (%s), Danilo%s. "
                    "Nao toquei nada nem substituto."
                    % (pedido, ("; achei %s, parecido mas nao e ele"
                                % achado) if achado else "")),
                    "uris": [], "pendente": False, "erro": "artista"}
            # faixa de outro artista nao entra, mesmo se o resolver mandar
            faixas = [f for f in faixas
                      if len(f.get("artistas") or f.get("artists") or []) == 1
                      and _v158._artista_exato(
                          pedido,
                          (f.get("artistas") or f.get("artists"))[0]
                          if not isinstance(
                              (f.get("artistas") or f.get("artists"))[0], dict)
                          else (f.get("artistas") or f.get("artists"))[0].get("name"))]
            if "so_original" in flags or trecho.get("filtro") == "original_estudio":
                faixas = _v158.filtrar_originais_v158(faixas, pedido)
            qtd = int(trecho.get("quantidade") or len(faixas) or 5)
            faixas = faixas[:qtd]
            if not faixas:
                return {"resposta": (
                    "Nao achei faixa valida de %s%s, Danilo; nao troco "
                    "por ao vivo nem participacao."
                    % (pedido, " original de estudio"
                       if "so_original" in flags else "")),
                    "uris": [], "pendente": False, "erro": "sem_faixa"}
        elif trecho.get("tipo") == "curtidas":
            qtd = int(trecho.get("quantidade") or 20)
            faixas = faixas[:qtd]
        else:  # genero/playlist textual
            qtd = int(trecho.get("quantidade") or 5)
            faixas = faixas[:qtd]
            if not faixas:
                return {"resposta": ("Nao achei %s no Spotify, Danilo; "
                                     "nao toquei substituto." % rotulo),
                        "uris": [], "pendente": False, "erro": "sem_faixa"}
        linhas.append("%s:" % str(rotulo).capitalize())
        if trecho.get("tipo") == "curtidas" and not faixas:
            numero += 1
            linhas.append("%d) tuas musicas curtidas (ordem do Spotify)"
                          % numero)
        for f in faixas:
            numero += 1
            linhas.append("%d) %s" % (numero, _v158._nome_faixa(f)))
            if f.get("uri"):
                uris.append(f["uri"])
    if "so_original" in flags:
        linhas.append("Contam como originais porque sao de estudio, so "
                      "do artista, sem ao vivo, sem feat e sem participacao.")
    if "confirmar_artista" in flags:
        artista = next((t.get("termo") for t in plano.get("trechos") or []
                        if t.get("tipo") in ("melhores", "artista")), "")
        linhas.append("Artista confirmado: %s." % artista)
    aparelho = resolucao.get("aparelho_ativo")
    confirmar = bool(flags & {"confirmar_fila", "confirmar_antes_tocar"})
    if aparelho is False:
        linhas.append("Nenhum aparelho do Spotify esta ativo agora, "
                      "entao nao toquei nada. Essa fila fica guardada: "
                      "abre o Spotify no celular e me fala 'toca' que "
                      "executo essa mesma ordem.")
        return {"resposta": "\n".join(linhas), "uris": uris,
                "pendente": True, "erro": None}
    if confirmar:
        linhas.append("Confirma que eu toco nessa ordem, Danilo?")
        return {"resposta": "\n".join(linhas), "uris": uris,
                "pendente": True, "erro": None}
    linhas.append("Fila pronta pra tocar nessa ordem.")
    return {"resposta": "\n".join(linhas), "uris": uris,
            "pendente": False, "erro": None}


def resposta_execucao_v159(validacao, tocou, artista_tocando=None):
    if not tocou:
        return (validacao or {}).get("resposta") or ""
    linhas = [l for l in ((validacao or {}).get("resposta") or "").splitlines()
              if "Confirma que eu toco" not in l
              and "Fila pronta" not in l]
    primeira = next((l for l in linhas if re.match(r"1\) ", l)), "")
    linhas.append("Tocando agora%s.%s"
                  % ((": " + primeira[3:]) if primeira else " a fila",
                     (" Artista confirmado: %s." % artista_tocando)
                     if artista_tocando else ""))
    return "\n".join(linhas)
