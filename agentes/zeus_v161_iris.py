# -*- coding: utf-8 -*-
"""Iris e1208301 v161: campos completos, fonte coerente.

Pesquisa 1,5,13,16,53,59,63; Spotify 81-84; clima 86, hora 88,
ouro 89. Modulo puro stdlib, sem rede/segredo/trade/IPA.

Regra central v161: campo so entra com a fonte que o sustenta.
Data vem de metadado (nunca de data citada no texto), preco nao e
parcela/frete/preco antigo, modelo nao herda campo do vizinho,
produto/noticia/artigo saem de UMA pagina coerente, salario separa
vigente x proposta na mesma frase com ano, celular so perde o
asterisco com dois dominios concordando. Sem isso = parcial
explicito, nunca numero inventado nem mistura de fontes.
"""
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v158_iris as _v158
    from agentes import zeus_v159_iris as _v159
    from agentes import zeus_v160_iris as _v160
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v158_iris as _v158
    import zeus_v159_iris as _v159
    import zeus_v160_iris as _v160

MARCADOR_V161 = "2027-01-01-iris-v161-fonte-coerente-campos-completos"
_brl, _num, _parcial = _v158._brl, _v158._num, _v158._parcial
TIPOS = _v160.TIPOS_PESQUISA


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V161
    return r


def classificar_v161(texto):
    return _v160.classificar_v160(texto)


# ------------------------------------------------------------- evidencia
def _url_canonica(url):
    try:
        p = urlsplit(str(url or "").strip())
    except Exception:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    qs = [(k, v) for k, v in parse_qsl(p.query)
          if not k.lower().startswith(("utm_", "gclid", "fbclid"))]
    return urlunsplit((p.scheme, p.netloc.lower(),
                       p.path.rstrip("/") or "/", urlencode(qs), ""))


def _dominio(url):
    return urlsplit(url).netloc.lower().removeprefix("www.")


def _data_metadado(r, agora=None):
    """So metadado. Data citada no corpo NAO e data da fonte."""
    bruto = " ".join(str(r.get(k) or "") for k in
                     ("data", "publishedDate", "published_date",
                      "published_at", "date", "data_publicacao"))
    d, hora = _v159._data_de(bruto)
    if d and agora and d > agora.date() + timedelta(days=1):
        return None, None  # futuro impossivel = metadado quebrado
    return d, hora


def normalizar_evidencia(resultados, agora=None):
    por_url, ordem = {}, []
    for r in resultados or []:
        if not isinstance(r, dict):
            continue
        url = _url_canonica(r.get("url_final") or r.get("url"))
        if not url:
            continue
        titulo = re.sub(r"\s+", " ", str(
            r.get("titulo") or r.get("title") or "")).strip()
        partes = [str(r.get(k) or "") for k in
                  ("trecho", "trecho_pagina", "content", "text",
                   "snippet", "raw_content")]
        partes += [str(x) for x in (r.get("highlights") or [])]
        frases, vistas = [], set()
        for parte in partes:
            for f in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", parte)):
                f = f.strip()
                chave = sem_acento(f)
                if f and chave not in vistas:
                    vistas.add(chave)
                    frases.append(f)
        trecho = " ".join(frases)[:12000]
        d, hora = _data_metadado(r, agora)
        if url not in por_url:
            por_url[url] = {
                "titulo": titulo or _dominio(url), "url": url,
                "trecho": trecho, "fonte": _dominio(url),
                "data_obj": d, "hora": hora,
                "data": (d.isoformat() + (("T" + hora) if hora else ""))
                        if d else ""}
            ordem.append(url)
        else:
            item = por_url[url]
            if len(trecho) > len(item["trecho"]):
                item["trecho"] = trecho
            if titulo and len(titulo) > len(item["titulo"]):
                item["titulo"] = titulo
            if d and not item["data_obj"]:
                item["data_obj"], item["hora"] = d, hora
                item["data"] = d.isoformat() + (("T" + hora) if hora else "")
    return [por_url[u] for u in ordem]


def _bruto(r):
    return (str(r.get("titulo") or "") + ". " +
            str(r.get("trecho") or "")).strip()


def _fonte_data(r):
    return "%s, %s" % (r["fonte"],
                       _v158._fmt_data(r.get("data_obj"), r.get("hora")))


def _frases(bruto):
    out, vistas = [], set()
    for f in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", bruto or "")):
        f = f.strip()
        if len(f) > 25 and sem_acento(f) not in vistas:
            vistas.add(sem_acento(f))
            out.append(f)
    return out


# ---------------------------------------------------------------- consultas
def consultas_v161(texto, contexto=None, agora=None):
    tipo = classificar_v161(texto)
    agora = agora or datetime.now()
    ano = agora.year
    if tipo == "roteador":
        return ["roteador Wi-Fi 6 preco alcance m2 portas gigabit MU-MIMO especificacao",
                "site:tp-link.com Archer AX especificacao MU-MIMO portas gigabit cobertura",
                "site:intelbras.com.br roteador Wi-Fi 6 alcance portas gigabit MU-MIMO",
                "site:mi.com roteador Wi-Fi 6 AX especificacao MU-MIMO portas",
                "Archer AX10 AX12 preco Brasil alcance portas MU-MIMO",
                "Intelbras Wi-Fi 6 preco Brasil alcance portas MU-MIMO"]
    if tipo == "salario":
        return ["site:gov.br salario minimo %d decreto valor vigente" % ano,
                "salario minimo %d valor vigente decreto data publicacao" % ano,
                "salario minimo %d proposta previsao valor orcamento data" % (ano + 1),
                "salario minimo ano que vem proposta valor noticia data"]
    if tipo == "produto":
        return ["site:magazineluiza.com.br smartphone preco avaliacao entrega Minas Gerais",
                "site:amazon.com.br produto preco avaliacoes entrega Minas Gerais",
                "site:casasbahia.com.br celular preco avaliacao prazo entrega MG"]
    if tipo == "noticia":
        hoje = agora.strftime("%d/%m/%Y")
        return ["site:g1.globo.com/economia noticia hoje %s" % hoje,
                "site:valor.globo.com economia hoje %s" % hoje,
                "economia Brasil hoje %s materia Selic inflacao dolar numero hora" % hoje]
    if tipo == "celulares":
        return ["Galaxy A55 preco tela bateria camera memoria especificacao",
                "Redmi Note 13 preco tela bateria camera memoria especificacao",
                "Moto G84 preco tela bateria camera memoria especificacao",
                "celular preco Brasil tela bateria camera memoria ficha tecnica"]
    if tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if not cidade:
            return []
        return ["%s roteiro 3 dias atracoes museu mercado horario" % cidade,
                "%s hospedagem preco diaria alimentacao gasto por dia" % cidade,
                "%s o que fazer chuva museu mercado coberto" % cidade]
    if tipo == "artigo":
        return ["artigo longo autor ideia principal argumentos conclusao texto completo",
                "ensaio analise autor argumentos conclusao texto completo"]
    return _v160.consultas_v160(texto, contexto, agora=agora)


# ------------------------------------------------------- extracao por modelo
_PRECO_RE = re.compile(
    r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+(?:[.,][0-9]{2})?)")


def _preco_segmento(seg, lo, hi):
    """Preco rotulado; parcela/frete/antigo/desconto fora."""
    candidatos = []
    for m in _PRECO_RE.finditer(seg or ""):
        antes = sem_acento(seg[max(0, m.start() - 45):m.start()])
        antes_curto = re.split(r"r\$\s*[0-9.,]+", antes)[-1][-24:]
        depois = sem_acento(seg[m.end():m.end() + 25])
        if re.search(r"\d{1,2}\s*x\s*(de)?\s*$|parcela|frete|"
                     r"preco antigo|de:\s*$|desconto de\s*$|economize",
                     antes_curto):
            continue
        if re.search(r"^\s*(de desconto|de frete|/mes|por mes)", depois):
            continue
        valor = _num(m.group(1))
        if valor is None or not (lo <= valor <= hi):
            continue
        rotulado = bool(re.search(r"preco|por apenas|a vista|por:\s*$|"
                                  r"oferta|comprar", antes))
        candidatos.append((0 if rotulado else 1, m.start(), valor))
    return min(candidatos)[2] if candidatos else None


def _segmentos_modelo(res, padrao):
    """Segmento curto do modelo; campo do vizinho nao contamina."""
    for r in res:
        bruto = _bruto(r)
        achados = list(padrao.finditer(bruto))
        for i, m in enumerate(achados):
            fim = achados[i + 1].start() if i + 1 < len(achados) else len(bruto)
            nome = re.sub(r"\s+", " ", m.group(1)).strip()
            # normaliza marca duplicada: TP-Link Archer AX10 -> Archer AX10
            nome = re.sub(r"^TP-Link\s+", "", nome, flags=re.I)
            yield nome, bruto[m.start():min(fim, m.start() + 520)], r


def _grava(item, campo, valor, r):
    if valor in (None, ""):
        return
    item["valores"].setdefault(campo, {}).setdefault(
        str(valor), set()).add(r["fonte"])
    item["urls_campo"].setdefault(campo, [])
    if r["url"] not in item["urls_campo"][campo]:
        item["urls_campo"][campo].append(r["url"])


def _valor_acordado(item, campo):
    """(valor, n_dominios, conflito). Maioria de dominios vence."""
    valores = item["valores"].get(campo) or {}
    if not valores:
        return None, 0, False
    ordenado = sorted(valores.items(), key=lambda kv: -len(kv[1]))
    valor, dominios = ordenado[0]
    conflito = len(ordenado) > 1 and len(ordenado[1][1]) == len(dominios)
    return valor, len(dominios), conflito


def _modelos(res, padrao, tipo):
    modelos = {}
    for nome, seg, r in _segmentos_modelo(res, padrao):
        item = modelos.setdefault(sem_acento(nome), {
            "nome": nome, "valores": {}, "urls_campo": {}, "urls": [],
            "preco": None, "preco_fonte": None, "preco_url": None,
            "preco_data": None})
        if r["url"] not in item["urls"]:
            item["urls"].append(r["url"])
        n = sem_acento(seg)
        preco = _preco_segmento(seg, 80, 20000)
        if preco is not None:
            _grava(item, "preco", _brl(preco), r)
            if item["preco"] is None or preco < item["preco"]:
                item.update(preco=preco, preco_fonte=r["fonte"],
                            preco_url=r["url"],
                            preco_data=_v158._fmt_data(
                                r.get("data_obj"), r.get("hora")))
        if tipo == "roteador":
            ma = re.search(r"(?:alcance|cobertura)[^0-9]{0,30}"
                           r"(\d{2,4})\s*(?:m2|m²|metros quadrados)", n) or \
                re.search(r"(\d{2,4})\s*(?:m2|m²)[^a-z]{0,20}"
                          r"(?:alcance|cobertura)", n)
            _grava(item, "alcance",
                   ("%s m2" % ma.group(1)) if ma else None, r)
            mp = re.search(r"(\d)\s*(?:portas?|x)\s*(?:lan\s*)?gigabit", n) or \
                re.search(r"(\d)\s*portas?\s+(?:ethernet|lan)[^a-z]{0,20}gigabit", n)
            _grava(item, "portas",
                   ("%s portas gigabit" % mp.group(1)) if mp else None, r)
            if re.search(r"sem mu-?mimo|nao (?:tem|possui) mu-?mimo", n):
                _grava(item, "mu_mimo", "nao", r)
            elif re.search(r"mu-?mimo", n):
                _grava(item, "mu_mimo", "sim", r)
        else:
            mt = re.search(r"(\d[.,]\d+)\s*(?:polegadas|\"|pol\b)", n)
            _grava(item, "tela", ("%s polegadas" % mt.group(1)) if mt else None, r)
            mb = re.search(r"(\d{4,5})\s*mah", n)
            _grava(item, "bateria", ("%s mAh" % mb.group(1)) if mb else None, r)
            mc = re.search(r"(\d{2,3})\s*mp\b", n)
            _grava(item, "camera", ("%s MP" % mc.group(1)) if mc else None, r)
            mm = re.search(r"(\d{1,2})\s*gb\s*(?:de\s*)?(?:ram|memoria)", n)
            marm = re.search(r"(\d{2,4})\s*gb\s*(?:de\s*)?"
                             r"(?:armazenamento|interno)", n)
            partes = []
            if mm:
                partes.append("%s GB RAM" % mm.group(1))
            if marm:
                partes.append("%s GB armazenamento" % marm.group(1))
            _grava(item, "memoria", " + ".join(partes) or None, r)
    campos = (("preco", "alcance", "portas", "mu_mimo") if tipo == "roteador"
              else ("preco", "tela", "bateria", "camera", "memoria"))
    for item in modelos.values():
        item["completude"] = sum(
            1 for c in campos
            if _valor_acordado(item, c)[0] and not _valor_acordado(item, c)[2])
        item["acordados"] = sum(
            1 for c in campos if _valor_acordado(item, c)[1] >= 2)
    return sorted(modelos.values(),
                  key=lambda i: (-i["completude"], -i["acordados"],
                                 i["preco"] or 10 ** 9))


# ---------------------------------------------------------------- sinteses
def _sint_roteador(res):
    modelos = _modelos(res, _v158._MODELO_ROTEADOR, "roteador")[:3]
    if not modelos:
        return _parcial("modelo/preco/alcance/portas/MU-MIMO de roteador Wi-Fi 6")
    linhas = ["Comparando roteadores Wi-Fi 6 pelo que as fontes trazem, Danilo:"]
    completos = []
    for i in modelos:
        valores, falta = {}, []
        for c in ("preco", "alcance", "portas", "mu_mimo"):
            valor, _, conflito = _valor_acordado(i, c)
            valores[c] = valor if valor and not conflito else None
            if not valores[c]:
                falta.append(c)
        if not falta:
            completos.append(i)
        linhas.append(
            "- %s: preco %s%s; alcance prometido %s; portas %s; "
            "MU-MIMO %s. Fonte do preco: %s"
            % (i["nome"], valores["preco"] or "nao confirmado",
               (" (%s, %s)" % (i["preco_fonte"], i["preco_data"]))
               if i["preco_fonte"] else "",
               valores["alcance"] or "nao confirmado",
               valores["portas"] or "nao confirmado",
               valores["mu_mimo"] or "nao confirmado",
               i["preco_url"] or (i["urls"][0] if i["urls"] else "")))
    if len(modelos) < 3 or len(completos) < 3:
        linhas.append("Parcial honesto: fechei todos os campos em %d de 3 "
                      "modelo(s); campo sem fonte coerente ou com "
                      "conflito ficou nao confirmado." % len(completos))
    if completos:
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append("Para casa terrea, vale mais o %s por %s (%s, %s): "
                      "completo nos campos e menor preco entre os "
                      "completos. Alcance de propaganda nao garante o "
                      "quarto; posicao central conta. Confere o preco "
                      "no link antes de comprar."
                      % (alvo["nome"], _brl(alvo["preco"]),
                         alvo["preco_fonte"], alvo["preco_data"]))
    else:
        linhas.append("Sem modelo completo com preco confirmado nao indico compra.")
    return "\n".join(linhas)


def _sint_celulares(res):
    modelos = _modelos(res, _v158._MODELO_CEL, "celular")[:3]
    if not modelos:
        return _parcial("dados de tres celulares em fonte")
    linhas = ["Tabela pelo que as fontes trazem, Danilo "
              "(* = nao confirmado em duas fontes concordando):"]
    completos = 0
    for item in modelos:
        partes, ok = [], True
        for c in ("preco", "tela", "bateria", "camera", "memoria"):
            valor, dominios, conflito = _valor_acordado(item, c)
            if not valor or conflito:
                ok = False
                partes.append("%s: nao confirmado*" % c)
            else:
                partes.append("%s: %s%s" % (c, valor,
                                            "*" if dominios < 2 else ""))
                if dominios < 2:
                    ok = False
        completos += bool(ok)
        linhas.append("- %s: %s. Fontes: %s"
                      % (item["nome"], "; ".join(partes),
                         " ".join(item["urls"][:2])))
    if len(modelos) < 3 or completos < 3:
        linhas.append("Parcial honesto: fechei os cinco campos com duas "
                      "fontes concordando em %d de 3 celular(es); "
                      "asterisco marca o resto." % completos)
    return "\n".join(linhas)


def _claims_salario(res, agora):
    claims = []
    for r in res:
        if not r.get("data_obj"):
            continue  # sem data de metadado nao vira fato datado
        for frase in _frases(_bruto(r)) or [_bruto(r)]:
            n = sem_acento(frase)
            if "salario" not in n and "minimo" not in n:
                continue
            for m in _PRECO_RE.finditer(frase):
                valor = _num(m.group(1))
                if not valor or not (500 <= valor <= 10000):
                    continue
                janela = sem_acento(frase[max(0, m.start() - 120):
                                          m.end() + 120])
                proposta = bool(re.search(
                    r"proposta|projeto|previsto|previsao|pode subir|"
                    r"estuda|orcamento|estimativa", janela))
                vigente = bool(re.search(
                    r"vigente|decreto|lei sancionada|a partir de|"
                    r"passa a ser|novo valor|valor atual", janela))
                anos = [int(a) for a in re.findall(r"\b(20\d{2})\b", janela)]
                if proposta and not vigente:
                    tipo = "proposta"
                    if anos and max(anos) <= agora.year:
                        continue  # proposta velha nao e ano que vem
                elif vigente and not proposta:
                    tipo = "vigente"
                    if anos and min(anos) > agora.year:
                        continue  # decreto futuro nao e vigente
                else:
                    continue  # ambiguo na mesma frase: nao classifica
                claims.append({"valor": valor, "tipo": tipo,
                               "data": r["data_obj"], "hora": r["hora"],
                               "oficial": r["fonte"].endswith("gov.br"),
                               "fonte": r["fonte"], "url": r["url"]})
    return claims


def _sint_salario(res, agora):
    claims = _claims_salario(res, agora)
    if not claims:
        return _parcial("valor do salario minimo vigente/proposta com "
                        "data de publicacao em fonte oficial ou jornal")
    linhas, achou = [], {}
    for tipo, rotulo in (("vigente", "Valor definido/vigente"),
                         ("proposta", "Para o ano que vem ainda e "
                                      "proposta/previsao, nao fato fechado")):
        cands = [c for c in claims if c["tipo"] == tipo]
        if not cands:
            continue
        # oficial primeiro; depois mais recente; valor repetido reforca
        cands.sort(key=lambda c: (c["oficial"], c["data"]), reverse=True)
        c = cands[0]
        achou[tipo] = c
        linhas.append("%s: %s segundo %s%s, %s. %s"
                      % (rotulo, _brl(c["valor"]), c["fonte"],
                         " (oficial)" if c["oficial"] else "",
                         _v158._fmt_data(c["data"], c["hora"]), c["url"]))
    if len(achou) < 2:
        falta = "proposta do ano que vem" if "vigente" in achou \
            else "valor vigente"
        linhas.append("Parcial honesto: nao confirmei %s em fonte com "
                      "data; nao trato boato como fato." % falta)
    return "\n".join(linhas)


def _sint_produto(res):
    if not res:
        return _parcial("pagina de produto em loja grande")
    def campos(r):
        bruto, n = _bruto(r), sem_acento(_bruto(r))
        preco = _preco_segmento(bruto, 20, 50000)
        prazo = re.search(r"(?:entrega|prazo)[^0-9]{0,60}(\d+)\s*dias?"
                          r"[^.]{0,60}(?:minas gerais|\bmg\b)", n) or \
            re.search(r"(?:minas gerais|\bmg\b)[^.]{0,60}"
                      r"(?:entrega|prazo)[^0-9]{0,40}(\d+)\s*dias?", n)
        nota = re.search(r"(\d[.,]\d)\s*(?:de\s*5|estrelas|/5)", n)
        avals = re.search(r"(\d[\d.]*)\s*(?:avaliacoes|opiniao)", n)
        captcha = bool(re.search(r"captcha|faca login|entre na sua conta|"
                                 r"verificacao de seguranca", n))
        return preco, prazo, nota, avals, captcha
    # UMA pagina coerente: maior completude na mesma fonte
    r = max(res, key=lambda x: sum(bool(v) for v in campos(x)[:4])
            - 5 * campos(x)[4])
    preco, prazo, nota, avals, captcha = campos(r)
    if captcha:
        return ("Parei, Danilo: a pagina pediu login ou captcha. Nao "
                "tentei passar por cima. Pagina: %s" % r["url"])
    titulo = re.sub(r"\s+", " ", r["titulo"])[:90]
    completo = bool(preco and prazo and nota)
    return ("Produto em %s, Danilo: %s. Preco %s; entrega: %s; "
            "avaliacao de comprador: %s. Fonte conferida: %s. %s%s"
            % (r["fonte"], titulo,
               _brl(preco) if preco else "nao confirmado",
               ("prazo de %s dias para Minas Gerais" % prazo.group(1))
               if prazo else "prazo para Minas Gerais nao confirmado "
                             "na mesma pagina",
               ("%s de 5%s" % (nota.group(1),
                (" em %s avaliacoes" % avals.group(1)) if avals else ""))
               if nota else "nao confirmada no trecho",
               _fonte_data(r), r["url"],
               "" if completo else
               "\nParcial honesto: campo sem fonte na mesma pagina "
               "ficou nao confirmado, sem misturar outra loja."))


def _sint_noticia(res, agora):
    hoje = agora.date()
    cands = []
    for r in res:
        frases = [f for f in _frases(r["trecho"])
                  if sem_acento(f) not in sem_acento(r["titulo"])]
        if len(frases) >= 4 and r.get("data_obj"):
            cands.append((r["data_obj"] == hoje, r["data_obj"],
                          len(frases), r, frases))
    if not cands:
        return _parcial("materia principal de economia de hoje com "
                        "data/hora de publicacao e trecho")
    cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    _, d, _, r, frases = cands[0]
    numero = None
    for f in frases:
        m = re.search(r"(?:R\$|US\$)\s*\d[\d.,]*\s*"
                      r"(?:bilhoes|milhoes|mil)?|\d[\d.,]*\s*%", f)
        if m:
            numero = m.group(0).strip()
            break
    corpo = [f if f.endswith((".", "!", "?")) else f + "."
             for f in frases[:4]]
    linhas = corpo + ["Numero que importa: %s."
                      % (numero or "nao confirmado no trecho lido")]
    velha = "" if d == hoje else \
        " Atencao: nao e de hoje, e noticia mais velha."
    if not r.get("hora"):
        velha += " Hora nao confirmada na fonte."
    linhas.append("Site: %s, materia de %s.%s %s"
                  % (r["fonte"], _v158._fmt_data(d, r["hora"]),
                     velha, r["url"]))
    return "\n".join(linhas)


def _sint_viagem(texto, res, contexto):
    cidade = _v158._cidade(texto, contexto)
    if not cidade:
        return ("Qual cidade voce escolhe, Danilo? Com a cidade eu "
                "monto os tres dias (manha, tarde e noite), pesquiso "
                "gasto por dia e alternativa pra chuva, sem reservar "
                "nada.")
    atracoes, chuva, fontes = [], None, []
    hospedagem = alimentacao = gasto_dia = None
    for r in res:
        if sem_acento(cidade) not in sem_acento(_bruto(r)):
            continue  # fonte de outra cidade nao entra
        fontes.append(r["url"])
        for f in _frases(_bruto(r)):
            m = re.search(r"(?:visite|conheca|passeio n[oa]|atracao:)\s+"
                          r"([A-ZÀ-Ú][^.;,]{3,55})", f)
            if m:
                nome = m.group(1).strip()
                if nome not in atracoes:
                    atracoes.append(nome)
            n = sem_acento(f)
            preco = _preco_segmento(f, 10, 5000)
            if preco is None:
                continue
            if re.search(r"gasto por dia|custo por dia|por dia de viagem", n):
                gasto_dia = gasto_dia or (preco, r["url"])
            elif re.search(r"hospedagem|diaria|hotel|pousada", n):
                hospedagem = hospedagem or (preco, r["url"])
            elif re.search(r"alimentacao|refeicao|restaurante", n):
                alimentacao = alimentacao or (preco, r["url"])
        if not chuva:
            chuva = next((f for f in _frases(_bruto(r))
                          if re.search(r"museu|mercado|shopping|aquario|"
                                       r"teatro", sem_acento(f))), None)
    dias = []
    for i in range(3):
        slots = []
        for j, rotulo in enumerate(("manha", "tarde", "noite")):
            idx = i * 3 + j
            slots.append("%s %s" % (rotulo,
                         atracoes[idx] if idx < len(atracoes) else
                         "ponto da cidade a confirmar na fonte"))
        dias.append("Dia %d: %s." % (i + 1, "; ".join(slots)))
    if gasto_dia:
        gasto = ("Gasto por dia pesquisado: %s (%s); faixa pesquisada, "
                 "nao preco fechado nem reserva."
                 % (_brl(gasto_dia[0]), gasto_dia[1]))
        gasto_ok = True
    elif hospedagem and alimentacao:
        total = hospedagem[0] + alimentacao[0]
        gasto = ("Gasto por dia pesquisado: hospedagem %s + "
                 "alimentacao %s = %s/dia (%s %s); sem reserva."
                 % (_brl(hospedagem[0]), _brl(alimentacao[0]),
                    _brl(total), hospedagem[1], alimentacao[1]))
        gasto_ok = True
    else:
        gasto = ("Gasto por dia: nao confirmado em fonte agora; nao "
                 "invento estimativa com preco solto.")
        gasto_ok = False
    parcial = "" if len(atracoes) >= 9 and gasto_ok and chuva else \
        "\nParcial honesto: atracao/gasto/chuva sem fonte ficou marcado."
    return ("Roteiro de 3 dias em %s, sem reservar nada, Danilo:\n%s\n"
            "%s\nAlternativa pra chuva: %s\nFontes: %s%s"
            % (cidade, "\n".join(dias), gasto,
               chuva[:200] if chuva else
               "museu/mercado coberto da cidade, confirmar na fonte",
               " ".join(fontes[:3]) or "sem fonte confirmada", parcial))


def _sint_artigo(res):
    cands = sorted(((len(_frases(r["trecho"])), r, _frases(r["trecho"]))
                    for r in res), key=lambda x: -x[0])
    if not cands or cands[0][0] < 6:
        fonte = cands[0][1]["url"] if cands else ""
        return ("Parcial honesto, Danilo: o artigo veio sem trecho "
                "suficiente pra separar ideia, tres argumentos e "
                "conclusao sem inventar. %s" % fonte)
    _, r, frases = cands[0]
    ideia = frases[0]
    conclusao = next((f for f in reversed(frases[3:])
                      if re.search(r"conclui|portanto|em resumo|no fim|"
                                   r"conclusao", sem_acento(f))), frases[-1])
    argumentos = []
    for f in frases[1:]:
        if f in (ideia, conclusao) or f in argumentos:
            continue
        if re.search(r"defende|argumenta|critica|acredita|dados|"
                     r"mostra|porque|alem disso|tambem", sem_acento(f)):
            argumentos.append(f)
        if len(argumentos) == 3:
            break
    if len(argumentos) < 3:
        return ("Parcial honesto, Danilo: nao separei tres argumentos "
                "distintos no trecho sem inventar. Fonte: %s" % r["url"])
    opiniao = next((f for f in frases
                    if f not in argumentos and f != ideia and
                    re.search(r"defende|critica|acredita|na opiniao|"
                              r"para o autor", sem_acento(f))),
                   "a tese e os argumentos acima sao do autor")
    return ("Resumo do artigo de %s, Danilo:\nIdeia principal: %s\n"
            "Argumentos do autor: 1) %s 2) %s 3) %s\n"
            "Conclusao do autor: %s\n"
            "Opiniao do autor, separada da minha: %s\n"
            "Minha leitura: confere os argumentos na fonte antes de "
            "aceitar; nao endosso sem prova.\nFonte conferida: %s. %s"
            % (r["fonte"], ideia, argumentos[0], argumentos[1],
               argumentos[2], conclusao, opiniao, _fonte_data(r),
               r["url"]))


def sintetizar_v161(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v161(texto)
    agora = agora or datetime.now()
    if tipo is None or tipo in ("spotify", "clima", "hora", "ouro"):
        return None
    res = normalizar_evidencia(resultados, agora=agora)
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


def campos_faltantes_v161(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v161(texto)
    agora = agora or datetime.now()
    res = normalizar_evidencia(resultados, agora=agora)
    faltam = []
    if tipo == "roteador":
        modelos = _modelos(res, _v158._MODELO_ROTEADOR, "roteador")
        if len(modelos) < 3:
            faltam += consultas_v161(texto, contexto, agora)[:3]
        for m in modelos[:3]:
            for c, termo in (("preco", "preco comprar Brasil"),
                             ("alcance", "alcance cobertura m2"),
                             ("portas", "portas gigabit quantidade"),
                             ("mu_mimo", "MU-MIMO especificacao")):
                valor, _, conflito = _valor_acordado(m, c)
                if not valor or conflito:
                    faltam.append("%s %s" % (m["nome"], termo))
    elif tipo == "celulares":
        modelos = _modelos(res, _v158._MODELO_CEL, "celular")
        if len(modelos) < 3:
            faltam += consultas_v161(texto, contexto, agora)[:3]
        for m in modelos[:3]:
            for c in ("preco", "tela", "bateria", "camera", "memoria"):
                valor, dominios, conflito = _valor_acordado(m, c)
                if not valor or conflito or dominios < 2:
                    faltam.append("%s %s especificacao preco" % (m["nome"], c))
    elif tipo == "salario":
        tipos = {c["tipo"] for c in _claims_salario(res, agora)}
        if "vigente" not in tipos:
            faltam.append("site:gov.br salario minimo vigente decreto valor data")
        if "proposta" not in tipos:
            faltam.append("salario minimo ano que vem proposta valor noticia data")
    elif tipo == "produto":
        resp = _sint_produto(res)
        if "Parcial" in resp and "Parei" not in resp:
            faltam += consultas_v161(texto, contexto, agora)
    elif tipo == "noticia":
        hoje = agora.date()
        if not any(r["data_obj"] == hoje and r["hora"] and
                   len(_frases(r["trecho"])) >= 4 for r in res):
            faltam += consultas_v161(texto, contexto, agora)
    elif tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if cidade and "Parcial" in _sint_viagem(texto, res, contexto):
            faltam += consultas_v161(texto, contexto, agora)
    elif tipo == "artigo":
        if not res or max(len(_frases(r["trecho"])) for r in res) < 6:
            faltam += consultas_v161(texto, contexto, agora)
    vistos, out = set(), []
    for f in faltam:
        if f not in vistos:
            vistos.add(f)
            out.append(f)
    return out[:8]


# ------------------------------------------------------- clima/hora/ouro
def responder_clima_v161(texto, payload_por_cidade, hora, agora=None):
    agora = agora or datetime.now()
    delta = (5 - agora.weekday()) % 7
    sab = agora.date() + timedelta(days=delta)
    dom = sab + timedelta(days=1)
    dados = {}
    for cidade in ("Ipatinga", "Belo Horizonte"):
        payload = (payload_por_cidade or {}).get(cidade)
        dados[cidade] = {d: _v160._dia_payload(payload, d)
                         for d in (sab, dom)}
    if not all(dados[c][d] for c in dados for d in (sab, dom)):
        faltam = ["%s %s" % (c, d.strftime("%d/%m"))
                  for c in dados for d in (sab, dom) if not dados[c][d]]
        base = _v160.responder_clima_v160(
            texto, payload_por_cidade, hora, agora=agora)
        return base + ("\nParcial honesto: sem previsao confirmada de "
                       + ", ".join(faltam) + ".")
    return _v160.responder_clima_v160(
        texto, payload_por_cidade, hora, agora=agora)


def responder_hora_v161(agora=None):
    return _v160.responder_hora_v160(agora)


def responder_ouro_v161(payload, hora, gramas=10, agora=None):
    agora = agora or datetime.now()
    resp = _v160.responder_ouro_v160(payload, hora, gramas=gramas,
                                     agora=agora)
    if "Nao confirmei" in resp:
        return resp
    carimbo = ""
    for chave in ("XAUBRL", "XAU-BRL", "XAUUSD", "XAU-USD"):
        carimbo = str(((payload or {}).get(chave) or {}).get(
            "create_date") or carimbo)
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", carimbo)
    if not m:
        return resp + " Parcial honesto: fonte sem carimbo de data/hora."
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return resp + " Parcial honesto: carimbo da fonte invalido."
    if d > agora.date():
        return ("Nao confirmei o ouro agora, Danilo: o carimbo da "
                "fonte veio no futuro (%s), entao nao uso esse numero."
                % d.strftime("%d/%m/%Y"))
    return resp


# --------------------------------------------------------------- Spotify
def plano_spotify_v161(texto):
    return _v160.plano_spotify_v160(texto)


def pedido_resolucao_spotify(plano):
    return _v160.pedido_resolucao_spotify(plano)


def _normaliza_faixas(resolucao):
    trechos = []
    for trecho in (resolucao or {}).get("trechos") or []:
        trecho = dict(trecho or {})
        faixas, vistas = [], set()
        for f in trecho.get("faixas") or []:
            f = dict(f or {})
            f.setdefault("titulo", f.get("nome") or f.get("name") or
                         f.get("title"))
            if not f.get("artistas") and not f.get("artists"):
                artista = f.get("artista") or f.get("artist")
                if artista:
                    f["artistas"] = [artista]
            f.setdefault("album", f.get("album_nome") or
                         f.get("album_name"))
            chave = f.get("uri") or sem_acento(
                "%s|%s" % (f.get("titulo"),
                           (f.get("artistas") or [""])[0]
                           if not isinstance((f.get("artistas") or [""])[0],
                                             dict) else ""))
            if chave in vistas or not f.get("titulo"):
                continue  # sem nome ou repetida nao entra na fila
            vistas.add(chave)
            faixas.append(f)
        trecho["faixas"] = faixas
        trechos.append(trecho)
    return dict(resolucao or {}, trechos=trechos)


def validar_fila_v161(plano, resolucao):
    """Fila nomeada sempre; executavel so com URI de todas as faixas
    nomeadas. Aparelho inativo/confirmacao = pendente, nada toca."""
    if not resolucao or resolucao.get("erro") or \
            resolucao.get("trechos") is None:
        return {"resposta": ("Nao consegui resolver a fila no Spotify "
                             "agora, Danilo; nao toquei nada nem troquei "
                             "por parecido. Abre o Spotify e pede de novo."),
                "uris": [], "pendente": False, "erro": "resolver",
                "executavel": False}
    resolucao = _normaliza_faixas(resolucao)
    validacao = dict(_v160.validar_fila_v160(plano, resolucao))
    nomeadas = len(re.findall(r"^\d+\) ", validacao["resposta"], re.M))
    # curtidas sem faixa nomeada nao conta como fila completa
    if "tuas musicas curtidas (ordem do Spotify)" in validacao["resposta"]:
        validacao["resposta"] += (
            "\nParcial honesto: as curtidas vieram sem nome de faixa; "
            "nao confirmo essa parte da fila.")
        nomeadas -= 1
    executavel = bool(not validacao["erro"] and validacao["uris"] and
                      len(validacao["uris"]) >= nomeadas and nomeadas)
    if not validacao["erro"] and nomeadas and not executavel:
        validacao["pendente"] = True
        validacao["resposta"] += (
            "\nFila nomeada guardada, mas nem toda faixa veio com "
            "identificador executavel; nao toco fila parcial.")
    if resolucao.get("aparelho_ativo") is False and not validacao["erro"]:
        validacao["pendente"] = True
        if "Nenhum aparelho" not in validacao["resposta"]:
            validacao["resposta"] += (
                "\nNenhum aparelho do Spotify esta ativo agora, entao "
                "nao toquei nada. Essa fila fica guardada: abre o "
                "Spotify no celular e me fala 'toca' que executo essa "
                "mesma ordem.")
    validacao["executavel"] = executavel
    validacao["nomeadas"] = nomeadas
    return validacao


def resposta_execucao_v161(validacao, tocou, artista_tocando=None):
    return _v160.resposta_execucao_v160(validacao, tocou, artista_tocando)
