# -*- coding: utf-8 -*-
"""Iris e1208301 v160 - pesquisa completa ou parcial explicito.

Itens: 1,5,13,16,53,59,63; Spotify 81-84; clima 86, hora 88,
ouro 89. Modulo puro stdlib, sem rede/segredo/trade/IPA.

Diferenca v159: consultas dirigidas por item + campos_faltantes sem
teto de 3 (servidor roda ate 3 ondas), evidencia longa fundida por
URL, sintese propria com portao de completude (campo sem fonte =
"nao confirmado"/parcial, nunca numero inventado), fila Spotify
nomeada mesmo sem URI e com aparelho inativo (pendente, nada toca),
clima fim de semana sab/dom dos dois lugares, hora deterministica,
ouro com carimbo da fonte e conta de 10 g.
"""
import re
from datetime import date, datetime, timedelta

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v158_iris as _v158
    from agentes import zeus_v159_iris as _v159
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v158_iris as _v158
    import zeus_v159_iris as _v159

MARCADOR_V160 = "2027-01-01-iris-v160-pesquisa-completa-fila-nomeada"
_brl = _v158._brl
_num = _v158._num
_parcial = _v158._parcial

TIPOS_PESQUISA = ("roteador", "salario", "produto", "noticia",
                  "celulares", "viagem", "artigo")


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V160
    return r


def classificar_v160(texto):
    tipo = _v159.classificar_v159(texto)
    if tipo in TIPOS_PESQUISA + ("spotify", "clima", "hora", "ouro"):
        return tipo
    return None


# ------------------------------------------------------------- evidencia
def normalizar_evidencia(resultados):
    """Como v159, mas trecho longo (artigo 63/noticia 16) e sem
    descartar resultado sem data."""
    por_url, ordem = {}, []
    for r in resultados or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url_final") or r.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        titulo = str(r.get("titulo") or r.get("title") or url)
        partes = [str(r.get(k) or "") for k in
                  ("trecho", "trecho_pagina", "content", "text", "snippet",
                   "raw_content")]
        partes += [str(x) for x in (r.get("highlights") or [])]
        trecho = re.sub(r"\s+", " ", " ".join(partes)).strip()
        data_bruta = " ".join(str(r.get(k) or "") for k in
                              ("data", "publishedDate", "published_date",
                               "published_at", "date"))
        d, hora = _v159._data_de(data_bruta + " " + titulo + " " +
                                 trecho[:300])
        chave = url.rstrip("/")
        if chave not in por_url:
            por_url[chave] = {
                "titulo": titulo, "url": url, "trecho": trecho[:9000],
                "fonte": str(r.get("fonte") or _v158._dominio({"url": url})),
                "data_obj": d, "hora": hora,
                "data": (d.isoformat() + (("T" + hora) if hora else ""))
                        if d else ""}
            ordem.append(chave)
        else:
            item = por_url[chave]
            if trecho and trecho not in item["trecho"]:
                item["trecho"] = (item["trecho"] + " " + trecho)[:9000]
            if d and not item["data_obj"]:
                item["data_obj"], item["hora"] = d, hora
                item["data"] = d.isoformat() + (("T" + hora) if hora else "")
    return [por_url[c] for c in ordem]


def _bruto(r):
    return (str(r.get("titulo") or "") + " " +
            str(r.get("trecho") or "")).strip()


def _fonte_data(r):
    return "%s, %s" % (r.get("fonte") or "fonte",
                       _v158._fmt_data(r.get("data_obj"), r.get("hora")))


# --------------------------------------------------------------- consultas
def consultas_v160(texto, contexto=None, agora=None):
    tipo = classificar_v160(texto)
    agora = agora or datetime.now()
    ano = agora.year
    if tipo == "roteador":
        return ["roteador Wi-Fi 6 preco Brasil comprar alcance m2 portas gigabit MU-MIMO",
                "TP-Link Archer AX Wi-Fi 6 preco especificacao alcance portas MU-MIMO",
                "Intelbras Wi-Fi 6 roteador preco alcance cobertura portas gigabit",
                "Xiaomi roteador Wi-Fi 6 preco Brasil especificacao MU-MIMO portas"]
    if tipo == "salario":
        return ["site:gov.br salario minimo %d valor vigente decreto" % ano,
                "salario minimo %d valor oficial decreto data" % ano,
                "salario minimo %d proposta valor noticia data" % (ano + 1),
                "salario minimo %d previsao proposta orcamento valor" % (ano + 1)]
    if tipo == "produto":
        return ["smartphone preco Magazine Luiza avaliacao compradores prazo entrega Minas Gerais",
                "produto Amazon Brasil preco avaliacao prazo entrega MG",
                "celular preco Casas Bahia avaliacao compradores entrega Minas Gerais"]
    if tipo == "noticia":
        hoje = agora.strftime("%d/%m/%Y")
        return ["economia Brasil hoje %s materia principal selic inflacao dolar numero" % hoje,
                "mercado financeiro hoje %s noticia economia hora" % hoje,
                "site:g1.globo.com economia hoje %s" % hoje,
                "site:valor.globo.com economia hoje %s" % hoje]
    if tipo == "celulares":
        return ["celular preco Brasil tela bateria camera memoria especificacao Galaxy Redmi Moto",
                "Galaxy A preco tela bateria camera memoria especificacao",
                "Redmi Note preco tela bateria camera memoria especificacao",
                "Moto G preco tela bateria camera memoria especificacao"]
    if tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if not cidade:
            return []
        return ["%s o que fazer 3 dias roteiro atracoes manha tarde noite" % cidade,
                "%s preco hospedagem alimentacao gasto por dia viagem" % cidade,
                "%s museu mercado coberto dia de chuva horario" % cidade,
                "%s atracoes turisticas preco ingresso" % cidade]
    if tipo == "artigo":
        return ["artigo longo analise argumento conclusao autor texto completo",
                "ensaio longo ideia principal argumentos conclusao autor"]
    return _v159.consultas_v159(texto, contexto, agora=agora)


def campos_faltantes_v160(texto, resultados, contexto=None):
    """Sem teto de 3: servidor roda ondas ate fechar ou acabar."""
    tipo = classificar_v160(texto)
    res = normalizar_evidencia(resultados)
    faltam = []
    if tipo == "roteador":
        modelos = _v159._modelos_segmentados(res, _v158._MODELO_ROTEADOR)
        if len(modelos) < 3:
            faltam.append("roteador Wi-Fi 6 modelo preco Brasil Archer Intelbras Xiaomi")
        for m in modelos[:3]:
            for campo, termo in (("preco", "preco comprar Brasil"),
                                 ("alcance", "alcance cobertura m2"),
                                 ("portas", "portas gigabit quantidade"),
                                 ("mu_mimo", "MU-MIMO especificacao")):
                if not m.get(campo):
                    faltam.append("%s %s" % (m["nome"], termo))
    elif tipo == "celulares":
        modelos = _v159._modelos_segmentados(res, _v158._MODELO_CEL)
        if len(modelos) < 3:
            faltam.append("celular modelo preco tela bateria camera memoria Brasil")
        for m in modelos[:3]:
            for campo in ("preco", "tela", "bateria", "camera", "memoria"):
                if len(m["fontes_campo"].get(campo) or set()) < 2:
                    faltam.append("%s %s especificacao preco" %
                                  (m["nome"], campo))
    elif tipo == "salario":
        bruto = sem_acento(" ".join(_bruto(r) for r in res))
        if not re.search(r"vigente|decreto|passa a ser|novo valor", bruto):
            faltam.append("site:gov.br salario minimo vigente decreto valor data")
        if not re.search(r"proposta|previsao|previsto|orcamento", bruto):
            faltam.append("salario minimo ano que vem proposta previsao valor noticia")
        if res and not any(r["data_obj"] for r in res):
            faltam.append("salario minimo noticia data publicacao valor")
    elif tipo == "produto":
        bruto = sem_acento(" ".join(_bruto(r) for r in res))
        if not _v159._precos(" ".join(_bruto(r) for r in res)):
            faltam.append("produto loja preco avaliacao entrega Minas Gerais")
        if not re.search(r"prazo|entrega[^0-9]{0,40}\d+\s*dias", bruto):
            faltam.append("prazo entrega Minas Gerais dias loja produto")
        if not re.search(r"avaliacao|estrelas|nota \d", bruto):
            faltam.append("produto avaliacao compradores nota estrelas loja")
    elif tipo == "noticia":
        if not any(r["data_obj"] for r in res):
            faltam.append("economia hoje materia principal data hora site noticia")
        if res and max(len(_bruto(r)) for r in res) < 500:
            faltam.append("economia Brasil hoje materia completa numero selic inflacao")
    elif tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if cidade:
            bruto = sem_acento(" ".join(_bruto(r) for r in res))
            if not _v159._precos(" ".join(_bruto(r) for r in res), 20, 5000):
                faltam.append("%s preco hospedagem gasto dia viagem" % cidade)
            if not re.search(r"museu|mercado|shopping|aquario|teatro", bruto):
                faltam.append("%s museu mercado coberto chuva" % cidade)
    elif tipo == "artigo":
        if not res or max(len(_frases(_bruto(r))) for r in res) < 8:
            faltam.append("artigo longo texto completo argumentos conclusao autor")
    vistos, out = set(), []
    for f in faltam:
        if f not in vistos:
            vistos.add(f)
            out.append(f)
    return out[:8]


def _frases(bruto):
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+",
                                        re.sub(r"\s+", " ", bruto or ""))
            if len(f.strip()) > 35]


# ---------------------------------------------------------------- sintese
def _sint_roteador(res):
    modelos = _v159._modelos_segmentados(res, _v158._MODELO_ROTEADOR)[:3]
    if not modelos:
        return _parcial("modelo/preco/alcance/portas/MU-MIMO de roteador Wi-Fi 6")
    linhas = ["Comparando roteadores Wi-Fi 6 pelo que as fontes trazem, Danilo:"]
    completos = []
    for i in modelos:
        falta = [c for c in ("preco", "alcance", "portas", "mu_mimo")
                 if not i.get(c)]
        if not falta:
            completos.append(i)
        linhas.append(
            "- %s: preco %s%s; alcance prometido %s; portas %s; MU-MIMO %s. %s"
            % (i["nome"], _brl(i["preco"]) if i["preco"] else "nao confirmado",
               (" (%s, %s)" % (i["preco_fonte"], i["preco_data"]))
               if i["preco_fonte"] else "",
               i["alcance"] or "nao confirmado",
               i["portas"] or "nao confirmado",
               i["mu_mimo"] or "nao confirmado",
               i["preco_url"] or (i["urls"][0] if i["urls"] else "")))
    if len(modelos) < 3 or len(completos) < 3:
        linhas.append("Parcial honesto: fechei todos os campos em %d de 3 "
                      "modelo(s); campo sem fonte ficou nao confirmado, "
                      "sem inventar numero." % len(completos))
    if completos:
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append("Para casa terrea, vale mais o %s por %s (%s, %s): "
                      "completo nos campos e menor preco entre os completos. "
                      "Alcance de propaganda nao garante o quarto; posicao "
                      "central conta. Confere o preco no link antes de comprar."
                      % (alvo["nome"], _brl(alvo["preco"]),
                         alvo["preco_fonte"], alvo["preco_data"]))
    else:
        linhas.append("Sem modelo completo com preco confirmado nao indico compra.")
    return "\n".join(linhas)


def _sint_salario(res, agora):
    resp = _v159._sint_salario(res, agora)
    tem_vigente = "definido/vigente" in resp
    tem_proposta = "proposta/previsao" in resp
    if tem_vigente and tem_proposta:
        return resp
    if resp.startswith("Parcial") or "nao deixa claro" in resp:
        return resp
    falta = "proposta do ano que vem" if tem_vigente else "valor vigente"
    return resp + ("\nParcial honesto: nao confirmei %s em fonte com data; "
                   "nao trato boato como fato." % falta)


def _sint_produto(res):
    if not res:
        return _parcial("pagina de produto em loja grande")
    def score(r):
        n = sem_acento(_bruto(r))
        return (bool(_v159._precos(_bruto(r))) * 3 +
                bool(re.search(r"avaliacao|estrelas|nota", n)) * 2 +
                bool(re.search(r"entrega|frete|prazo", n)) * 2 -
                bool(re.search(r"captcha|faca login", n)) * 5)
    r = max(res, key=score)
    bruto, n = _bruto(r), sem_acento(_bruto(r))
    if re.search(r"captcha|faca login|entre na sua conta|"
                 r"verificacao de seguranca", n):
        return ("Parei, Danilo: a pagina pediu login ou captcha. Nao tentei "
                "passar por cima. Pagina: %s" % r["url"])
    precos = _v159._precos(bruto)
    prazo = re.search(r"(?:entrega|prazo)[^0-9]{0,50}(\d+)\s*dias?", n)
    mg = bool(re.search(r"minas gerais|\bmg\b|cep", n))
    entrega = ("prazo de %s dias%s" % (prazo.group(1),
               " para Minas Gerais/CEP informado" if mg else
               " (fonte nao confirma que e para Minas Gerais)")
               if prazo else "nao confirmado no trecho")
    nota = re.search(r"(\d[.,]\d)\s*(?:de\s*5|estrelas|/5)", n)
    avals = re.search(r"(\d[\d.]*)\s*(?:avaliacoes|opiniao)", n)
    avaliacao = ("%s de 5%s" % (nota.group(1),
                 (" em %s avaliacoes" % avals.group(1)) if avals else "")
                 if nota else "nao confirmada no trecho")
    titulo = re.sub(r"\s+", " ", r["titulo"])[:90]
    completo = bool(precos and prazo and mg and nota)
    return ("Produto em %s, Danilo: %s. Preco %s; entrega: %s; avaliacao "
            "de comprador: %s. Fonte conferida: %s. %s%s"
            % (r["fonte"], titulo,
               _brl(precos[0]) if precos else "nao confirmado",
               entrega, avaliacao, _fonte_data(r), r["url"],
               "" if completo else
               "\nParcial honesto: campo sem fonte ficou nao confirmado."))


def _sint_noticia(res, agora):
    cands = []
    for r in res:
        frases = _frases(_bruto(r))
        if len(frases) >= 3:
            cands.append((r["data_obj"] or date.min, len(frases), r, frases))
    if not cands:
        return _parcial("materia principal de economia de hoje com trecho")
    hoje = (agora or datetime.now()).date()
    cands.sort(key=lambda x: (x[0] == hoje, x[0], x[1]), reverse=True)
    d, _, r, frases = cands[0]
    numeros = re.findall(r"(?:R\$|US\$)?\s*\d[\d.,]*\s*"
                         r"(?:%|bilhoes|milhoes|mil|pontos)?", _bruto(r))
    numero = next((x.strip() for x in numeros if re.search(r"\d", x)),
                  "nao confirmado")
    corpo = []
    for f in frases:
        if f not in corpo and len(f) <= 320:
            corpo.append(f if f.endswith((".", "!", "?")) else f + ".")
        if len(corpo) == 4:
            break
    while len(corpo) < 4:
        corpo.append("Detalhe adicional nao confirmado no trecho lido.")
    linhas = corpo[:4]
    linhas.append("Numero que importa: %s." % numero)
    velha = ""
    if d == date.min:
        velha = " Data/hora nao confirmadas na fonte."
    elif d != hoje:
        velha = " Atencao: nao e de hoje, e noticia mais velha."
    linhas.append("Site: %s, materia de %s.%s %s"
                  % (r["fonte"],
                     _v158._fmt_data(d if d != date.min else None, r["hora"]),
                     velha, r["url"]))
    return "\n".join(linhas)


def _sint_celulares(res):
    modelos = _v159._modelos_segmentados(res, _v158._MODELO_CEL)[:3]
    if not modelos:
        return _parcial("dados de tres celulares em fonte")
    linhas = ["Tabela pelo que as fontes trazem, Danilo "
              "(* = nao confirmado em duas fontes):"]
    completos = 0
    for item in modelos:
        partes, ok = [], True
        for c in ("preco", "tela", "bateria", "camera", "memoria"):
            valor = item["campos"].get(c) or "nao confirmado"
            fontes = len(item["fontes_campo"].get(c) or set())
            if valor == "nao confirmado":
                ok = False
            partes.append("%s: %s%s" % (c, valor, "*" if fontes < 2 else ""))
        completos += bool(ok)
        linhas.append("- %s: %s. Fontes: %s"
                      % (item["nome"], "; ".join(partes),
                         " ".join(item["urls"][:2])))
    if len(modelos) < 3 or completos < 3:
        linhas.append("Parcial honesto: fechei os cinco campos em %d de 3 "
                      "celular(es); asterisco marca o que nao confirmei "
                      "em duas fontes." % completos)
    return "\n".join(linhas)


def _sint_viagem(texto, res, contexto):
    cidade = _v158._cidade(texto, contexto)
    if not cidade:
        return ("Qual cidade voce escolhe, Danilo? Com a cidade eu monto "
                "os tres dias (manha, tarde e noite), pesquiso gasto por "
                "dia e alternativa pra chuva, sem reservar nada.")
    atracoes, gastos, chuva, fontes_gasto = [], [], None, []
    for r in res:
        bruto = _bruto(r)
        for f in _frases(bruto):
            m = re.search(r"(?:visite|conheca|passeio|atracao)[:\s]+"
                          r"([A-Z][^.;]{3,60})", f)
            nome = (m.group(1).strip() if m else None)
            if nome and nome not in atracoes:
                atracoes.append(nome)
        titulo = re.sub(r"\s+", " ", r["titulo"]).strip()
        if 8 < len(titulo) <= 70 and titulo not in atracoes and \
                sem_acento(cidade) in sem_acento(titulo + " " + bruto[:200]):
            atracoes.append(titulo)
        precos = _v159._precos(bruto, 20, 5000)
        if precos:
            gastos += precos
            fontes_gasto.append(r["url"])
        if not chuva and re.search(r"museu|mercado|shopping|aquario|teatro",
                                   sem_acento(bruto)):
            chuva = next((f for f in _frases(bruto)
                          if re.search(r"museu|mercado|shopping|aquario|teatro",
                                       sem_acento(f))), None)
    dias = []
    for i in range(3):
        slots = []
        for j, rotulo in enumerate(("manha", "tarde", "noite")):
            idx = i * 3 + j
            slots.append("%s %s" % (rotulo,
                         atracoes[idx] if idx < len(atracoes) else
                         "ponto da cidade a confirmar na fonte"))
        dias.append("Dia %d: %s." % (i + 1, "; ".join(slots)))
    if gastos:
        gasto = ("Gasto pesquisado: referencias de %s a %s nas fontes "
                 "(%s); faixa pesquisada, nao preco fechado nem reserva."
                 % (_brl(min(gastos)), _brl(max(gastos)),
                    " ".join(fontes_gasto[:2])))
    else:
        gasto = ("Gasto por dia: nao confirmado em fonte agora; nao "
                 "invento estimativa.")
    fontes = " ".join(r["url"] for r in res[:3])
    parcial = "" if len(atracoes) >= 9 and gastos and chuva else \
        "\nParcial honesto: atracao/gasto/chuva sem fonte ficou marcado, sem inventar."
    return ("Roteiro de 3 dias em %s, sem reservar nada, Danilo:\n%s\n%s\n"
            "Alternativa pra chuva: %s\nFontes: %s%s"
            % (cidade, "\n".join(dias), gasto,
               (chuva[:200] if chuva else
                "museu/mercado coberto da cidade, confirmar horario na fonte"),
               fontes or "sem fonte confirmada", parcial))


def _sint_artigo(res):
    cands = sorted(((len(_frases(_bruto(r))), r, _frases(_bruto(r)))
                    for r in res), key=lambda x: -x[0])
    if not cands or cands[0][0] < 6:
        fonte = cands[0][1]["url"] if cands else ""
        return ("Parcial honesto, Danilo: o artigo veio sem trecho "
                "suficiente pra separar ideia, tres argumentos e conclusao "
                "sem inventar. %s" % fonte)
    _, r, frases = cands[0]
    ideia = frases[0]
    conclusao = next((f for f in reversed(frases)
                      if re.search(r"conclui|portanto|em resumo|no fim|"
                                   r"conclusao", sem_acento(f))), frases[-1])
    argumentos = []
    for f in frases[1:]:
        if f not in (ideia, conclusao) and f not in argumentos:
            argumentos.append(f)
        if len(argumentos) == 3:
            break
    if len(argumentos) < 3:
        return ("Parcial honesto, Danilo: nao separei tres argumentos "
                "distintos no trecho sem inventar. Fonte: %s" % r["url"])
    opiniao = next((f for f in frases
                    if re.search(r"defende|argumenta|critica|acredita|"
                                 r"na opiniao|para o autor", sem_acento(f))),
                   "a tese e os argumentos acima sao do autor")
    return ("Resumo do artigo de %s, Danilo:\nIdeia principal: %s\n"
            "Argumentos do autor: 1) %s 2) %s 3) %s\n"
            "Conclusao do autor: %s\n"
            "Opiniao do autor, separada da minha: %s\n"
            "Minha leitura: confere os argumentos na fonte antes de "
            "aceitar; nao endosso sem prova.\nFonte conferida: %s. %s"
            % (r["fonte"], ideia, argumentos[0], argumentos[1],
               argumentos[2], conclusao, opiniao, _fonte_data(r), r["url"]))


def sintetizar_v160(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v160(texto)
    agora = agora or datetime.now()
    if tipo is None or tipo in ("spotify", "clima", "hora", "ouro"):
        return None
    res = normalizar_evidencia(resultados)
    if tipo == "viagem" and not _v158._cidade(texto, contexto):
        return _sint_viagem(texto, res, contexto)
    if not res:
        return _parcial("fonte atual com trecho, data e link")
    return {
        "roteador": lambda: _sint_roteador(res),
        "salario": lambda: _sint_salario(res, agora),
        "produto": lambda: _sint_produto(res),
        "noticia": lambda: _sint_noticia(res, agora),
        "celulares": lambda: _sint_celulares(res),
        "viagem": lambda: _sint_viagem(texto, res, contexto),
        "artigo": lambda: _sint_artigo(res),
    }[tipo]()


# ------------------------------------------------------- clima/hora/ouro
def _dia_payload(payload, alvo):
    daily = (payload or {}).get("daily") or {}
    datas = daily.get("time") or []
    if alvo.isoformat() not in datas:
        return None
    i = datas.index(alvo.isoformat())
    def pega(chaves):
        for k in chaves:
            v = daily.get(k) or []
            if i < len(v) and v[i] is not None:
                return v[i]
        return None
    return {"tmax": pega(("temperature_2m_max",)),
            "tmin": pega(("temperature_2m_min",)),
            "chuva": pega(("precipitation_probability_max",
                           "precipitation_probability_mean")),
            "mm": pega(("precipitation_sum",))}


def responder_clima_v160(texto, payload_por_cidade, hora, agora=None):
    agora = agora or datetime.now()
    # proximo sabado/domingo (se hoje e sabado, hoje+amanha)
    delta = (5 - agora.weekday()) % 7
    sab = agora.date() + timedelta(days=delta)
    dom = sab + timedelta(days=1)
    dados = {}
    for cidade in ("Ipatinga", "Belo Horizonte"):
        payload = (payload_por_cidade or {}).get(cidade)
        dados[cidade] = {sab: _dia_payload(payload, sab),
                         dom: _dia_payload(payload, dom)}
    if not any(dados[c][d] for c in dados for d in (sab, dom)):
        return _v158.responder_clima_v158(texto, payload_por_cidade, hora)
    linhas = ["Fim de semana, Danilo (fonte Open-Meteo, conferido as %s):" % hora]
    for cidade in ("Ipatinga", "Belo Horizonte"):
        for rotulo, dia in (("sabado", sab), ("domingo", dom)):
            d = dados[cidade][dia]
            if not d:
                linhas.append("- %s %s %s: nao confirmado na fonte."
                              % (cidade, rotulo, dia.strftime("%d/%m")))
                continue
            temp = ("%s a %s graus" % (round(d["tmin"]), round(d["tmax"]))
                    if d["tmin"] is not None and d["tmax"] is not None
                    else "temperatura nao confirmada")
            chuva = ("chance de chuva %s%%" % round(d["chuva"])
                     if d["chuva"] is not None else
                     ("chuva prevista %s mm" % d["mm"]
                      if d["mm"] is not None else "chuva nao confirmada"))
            linhas.append("- %s %s %s: %s, %s."
                          % (cidade, rotulo, dia.strftime("%d/%m"),
                             temp, chuva))
    def chuva_cidade(cidade):
        vals = [dados[cidade][d]["chuva"] for d in (sab, dom)
                if dados[cidade][d] and dados[cidade][d]["chuva"] is not None]
        return sum(vals) / len(vals) if vals else None
    ci, cb = chuva_cidade("Ipatinga"), chuva_cidade("Belo Horizonte")
    if ci is not None and cb is not None:
        menor = "Ipatinga" if ci < cb else "Belo Horizonte" if cb < ci else None
        linhas.append("Chove menos em %s no fim de semana (media %s%% x %s%%)."
                      % (menor or "nenhum dos dois, empate", round(min(ci, cb)),
                         round(max(ci, cb))) if menor else
                      "Chance de chuva empatada nos dois lugares.")
    # melhor dia de moto: menor chuva somando os dois lugares
    opcoes = []
    for rotulo, dia in (("sabado", sab), ("domingo", dom)):
        vals = [dados[c][dia]["chuva"] for c in dados
                if dados[c][dia] and dados[c][dia]["chuva"] is not None]
        if vals:
            opcoes.append((sum(vals) / len(vals), rotulo, dia))
    if opcoes:
        melhor = min(opcoes)
        linhas.append("Pra viajar de moto, melhor dia: %s %s "
                      "(menor chance media de chuva, %s%%). Confere de "
                      "novo antes de sair." % (melhor[1],
                      melhor[2].strftime("%d/%m"), round(melhor[0])))
    else:
        linhas.append("Sem chance de chuva confirmada nao escolho dia de moto.")
    return "\n".join(linhas)


def responder_hora_v160(agora=None):
    agora = agora or datetime.now()
    dias_semana = ("segunda-feira", "terca-feira", "quarta-feira",
                   "quinta-feira", "sexta-feira", "sabado", "domingo")
    natal = date(agora.year, 12, 25)
    if agora.date() > natal:
        natal = date(agora.year + 1, 12, 25)
    faltam = (natal - agora.date()).days
    return ("Agora sao %s de %s, %s. Faltam %d dias para o Natal "
            "(%s)." % (agora.strftime("%H:%M"),
                       dias_semana[agora.weekday()],
                       agora.strftime("%d/%m/%Y"), faltam,
                       natal.strftime("%d/%m/%Y")))


def responder_ouro_v160(payload, hora, gramas=10, agora=None):
    resp = _v159.responder_ouro_v159(payload, hora, gramas=gramas)
    if "Nao confirmei" in resp:
        return resp
    # carimbo velho nao passa como hoje
    carimbo = ""
    for chave in ("XAUBRL", "XAU-BRL", "XAUUSD", "USDBRL"):
        carimbo = str(((payload or {}).get(chave) or {}).get("create_date")
                      or carimbo)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", carimbo)
    if m and agora is not None:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            d = None
        if d and d != agora.date():
            resp += (" Atencao: o carimbo da fonte e de %s, nao de hoje."
                     % d.strftime("%d/%m/%Y"))
    return resp


# --------------------------------------------------------------- Spotify
def plano_spotify_v160(texto):
    return _v159.plano_spotify_v159(texto)


def pedido_resolucao_spotify(plano):
    return _v159.pedido_resolucao_spotify(plano)


def validar_fila_v160(plano, resolucao):
    """Fila nomeada sempre que resolver nomear faixas, mesmo sem URI
    ou sem aparelho: pendente=True e nada toca. Sem nome = honesto."""
    resolucao = resolucao or {}
    if resolucao.get("erro") or resolucao.get("trechos") is None:
        return {"resposta": ("Nao consegui resolver a fila no Spotify "
                             "agora, Danilo; nao toquei nada nem troquei "
                             "por parecido. Abre o Spotify e pede de novo."),
                "uris": [], "pendente": False, "erro": "resolver"}
    # normaliza aliases do resolver (nome/artista/album_nome)
    trechos_norm = []
    for trecho in resolucao.get("trechos") or []:
        trecho = dict(trecho or {})
        faixas = []
        for f in trecho.get("faixas") or []:
            f = dict(f or {})
            f.setdefault("titulo", f.get("nome") or f.get("name") or
                         f.get("title"))
            if not f.get("artistas") and not f.get("artists"):
                artista = f.get("artista") or f.get("artist")
                if artista:
                    f["artistas"] = [artista]
            f.setdefault("album", f.get("album_nome") or f.get("album_name"))
            faixas.append(f)
        trecho["faixas"] = faixas
        trechos_norm.append(trecho)
    resolucao = dict(resolucao, trechos=trechos_norm)
    validacao = _v159.validar_fila_v159(plano, resolucao)
    # aparelho inativo: garantir pendente + fila nomeada visivel
    if resolucao.get("aparelho_ativo") is False and not validacao["erro"]:
        validacao = dict(validacao)
        validacao["pendente"] = True
        if "Nenhum aparelho" not in validacao["resposta"]:
            validacao["resposta"] += (
                "\nNenhum aparelho do Spotify esta ativo agora, entao nao "
                "toquei nada. Essa fila fica guardada: abre o Spotify no "
                "celular e me fala 'toca' que executo essa mesma ordem.")
    # 82: cinco originais ou parcial explicito com a contagem
    flags = set((plano or {}).get("flags") or [])
    if "so_original" in flags and not validacao["erro"]:
        nomeadas = len(re.findall(r"^\d+\) ", validacao["resposta"], re.M))
        # desconta bloco playlist pagode (segundo rotulo) se houver
        if nomeadas < 5:
            validacao = dict(validacao)
            validacao["resposta"] += (
                "\nParcial honesto: confirmei %d faixa(s) original(is) "
                "nomeada(s); nao completo com ao vivo nem participacao."
                % nomeadas)
    return validacao


def resposta_execucao_v160(validacao, tocou, artista_tocando=None):
    return _v159.resposta_execucao_v159(validacao, tocou, artista_tocando)
