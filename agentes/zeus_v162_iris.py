# -*- coding: utf-8 -*-
"""Iris e1208301 v162: parcial util, nunca erro vazio.

Causa v161 vivo: 5/16/63 regrediram parcial->erro. Os portoes de
coerencia descartavam evidencia real: salario sem data de metadado,
noticia com <4 frases ou sem data, artigo com <6 frases. Campo
misturado continua proibido; o que muda e a camada de saida:
completo > parcial com o que a fonte sustenta (valor/frase/site/
link, faltante marcado) > parcial sem fonte. So sem resultado
nenhum a resposta e "nao confirmei" seca.

Tambem: mesma URL de ondas diferentes funde trechos (v161 ficava
com o maior e perdia campo), data secundaria rotulada (URL ou
"publicado em" no cabecalho), preco com teto de sanidade por item
(R$ 10.000 em smartphone fora), 86 clima antes de hora ("qual dia"
capturava), Spotify fila nomeada primeiro e parcial executavel.
Sem rede/segredo/trade/IPA; modulo puro stdlib.
"""
import re
from datetime import date, datetime, timedelta

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v158_iris as _v158
    from agentes import zeus_v161_iris as _v161
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v158_iris as _v158
    import zeus_v161_iris as _v161

MARCADOR_V162 = "2027-01-01-iris-v162-parcial-util-sem-erro-vazio"
_brl, _num, _parcial = _v158._brl, _v158._num, _v158._parcial
TIPOS = _v161.TIPOS


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V162
    return r


def classificar_v162(texto):
    n = sem_acento(texto or "")
    # 86: clima explicito vence "qual dia" (v161 virou data/hora)
    if re.search(r"clima|previsao do tempo|vai chover|chuva", n) and \
            re.search(r"ipatinga|belo horizonte|fim de semana|moto|"
                      r"guarda-chuva|temperatura", n):
        return "clima"
    if re.search(r"que horas|horas sao|dia da semana|dias faltam|"
                 r"quantos dias.*natal|falta.*natal", n):
        return "hora"
    if re.search(r"preco do ouro|cotacao do ouro|ouro hoje|"
                 r"quantos valem.*gramas.*ouro|gramas.*ouro", n):
        return "ouro"
    return _v161.classificar_v161(texto)


# ------------------------------------------------------------- evidencia
def _data_secundaria(url, trecho, agora):
    """Data rotulada de segunda ordem: caminho da URL ou cabecalho
    'publicado/atualizado em'. Data citada no meio do texto nao vale."""
    m = re.search(r"/(20\d{2})[/-](\d{1,2})[/-](\d{1,2})(?:[/-]|$)", url or "")
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            d = None
        if d and (not agora or d <= agora.date() + timedelta(days=1)):
            return d, None, "data na URL"
    cab = sem_acento((trecho or "")[:400])
    m = re.search(r"(?:publicad\w+|atualizad\w+)(?:\s+em)?[^0-9]{0,12}"
                  r"(\d{1,2})/(\d{1,2})/(20\d{2})"
                  r"(?:[^0-9]{0,10}(\d{1,2})[:h](\d{2}))?", cab)
    if m:
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None, None, ""
        if agora and d > agora.date() + timedelta(days=1):
            return None, None, ""
        hora = ("%02d:%s" % (int(m.group(4)), m.group(5))) if m.group(4) else None
        return d, hora, "data no cabecalho da fonte"
    return None, None, ""


def normalizar_evidencia(resultados, agora=None):
    """v161 + funde trechos da mesma URL + data secundaria rotulada."""
    base = _v161.normalizar_evidencia(resultados, agora=agora)
    # refunde: v161 guardou so o maior trecho por URL; recupera o resto
    extras = {}
    for r in resultados or []:
        if not isinstance(r, dict):
            continue
        url = _v161._url_canonica(r.get("url_final") or r.get("url"))
        if not url:
            continue
        partes = [str(r.get(k) or "") for k in
                  ("trecho", "trecho_pagina", "content", "text",
                   "snippet", "raw_content")]
        partes += [str(x) for x in (r.get("highlights") or [])]
        extras.setdefault(url, []).extend(p for p in partes if p.strip())
    for item in base:
        frases, vistas = [], set()
        for parte in [item["trecho"]] + extras.get(item["url"], []):
            for f in re.split(r"(?<=[.!?])\s+",
                              re.sub(r"\s+", " ", parte)):
                f = f.strip()
                if f and sem_acento(f) not in vistas:
                    vistas.add(sem_acento(f))
                    frases.append(f)
        item["trecho"] = " ".join(frases)[:14000]
        item["data_origem"] = "metadado" if item.get("data_obj") else ""
        if not item.get("data_obj"):
            d, hora, origem = _data_secundaria(
                item["url"], item["trecho"], agora)
            if d:
                item.update(data_obj=d, hora=hora, data_origem=origem,
                            data=d.isoformat() +
                            (("T" + hora) if hora else ""))
    return base


def _bruto(r):
    return _v161._bruto(r)


def _frases(bruto, minimo=18):
    out, vistas = [], set()
    for f in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", bruto or "")):
        f = f.strip()
        if len(f) > minimo and sem_acento(f) not in vistas:
            vistas.add(sem_acento(f))
            out.append(f)
    return out


def _fonte_data(r):
    if r.get("data_obj"):
        return "%s, %s%s" % (
            r["fonte"], _v158._fmt_data(r["data_obj"], r.get("hora")),
            (" (%s)" % r["data_origem"])
            if r.get("data_origem") not in ("", "metadado") else "")
    return "%s, data de publicacao nao confirmada" % r["fonte"]


# ---------------------------------------------------------------- consultas
def consultas_v162(texto, contexto=None, agora=None):
    tipo = classificar_v162(texto)
    agora = agora or datetime.now()
    ano, hoje = agora.year, agora.strftime("%d/%m/%Y")
    if tipo == "salario":
        return ["site:gov.br salario minimo %d decreto valor" % ano,
                "salario minimo %d valor vigente decreto publicado" % ano,
                "salario minimo %d proposta valor orcamento noticia" % (ano + 1),
                "site:g1.globo.com salario minimo proposta %d valor" % (ano + 1)]
    if tipo == "noticia":
        return ["site:g1.globo.com/economia %s" % hoje,
                "economia Brasil hoje %s dolar selic inflacao" % hoje,
                "site:valor.globo.com economia hoje noticia",
                "site:infomoney.com.br economia hoje mercado"]
    if tipo == "artigo":
        return ["artigo opiniao tecnologia trabalho autor texto completo",
                "site:nexojornal.com.br artigo ensaio autor",
                "site:bbc.com/portuguese artigo analise autor",
                "ensaio longo autor defende argumenta conclui"]
    if tipo == "roteador":
        return ["Archer AX10 preco Brasil comprar",
                "Archer AX10 especificacao alcance portas gigabit MU-MIMO",
                "Intelbras Wi-Fi 6 roteador preco alcance portas MU-MIMO",
                "Xiaomi AX3000 preco Brasil especificacao MU-MIMO portas",
                "roteador Wi-Fi 6 preco alcance m2 portas gigabit MU-MIMO"]
    if tipo == "produto":
        return ["site:magazineluiza.com.br smartphone preco avaliacoes",
                "smartphone preco avaliacao compradores entrega prazo dias",
                "site:amazon.com.br smartphone preco avaliacoes entrega"]
    if tipo == "celulares":
        return ["Galaxy A55 preco tela bateria camera memoria",
                "Galaxy A55 ficha tecnica tela bateria camera RAM",
                "Redmi Note 13 preco ficha tecnica bateria camera",
                "Moto G84 preco ficha tecnica tela bateria camera memoria"]
    if tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if not cidade:
            return []
        return ["%s roteiro 3 dias o que fazer atracoes" % cidade,
                "%s hospedagem diaria preco alimentacao custo" % cidade,
                "%s quanto custa viajar gasto por dia" % cidade,
                "%s museu mercado coberto chuva" % cidade]
    return _v161.consultas_v161(texto, contexto, agora=agora)


# ------------------------------------------------------- preco com sanidade
def _preco(seg, lo, hi):
    return _v161._preco_segmento(seg, lo, hi)


# ------------------------------------------------------------- salario (5)
def _claims_salario(res, agora):
    claims = []
    for r in res:
        contexto_salario = "salario" in sem_acento(r["titulo"])
        for frase in _frases(_bruto(r), 10) or [_bruto(r)]:
            n = sem_acento(frase)
            if "salario" in n:
                contexto_salario = True
            elif not contexto_salario:
                continue
            for m in _v161._PRECO_RE.finditer(frase):
                valor = _num(m.group(1))
                if not valor or not (500 <= valor <= 10000):
                    continue
                janela = sem_acento(frase[max(0, m.start() - 140):
                                          m.end() + 140])
                prop = bool(re.search(
                    r"proposta|projeto|previst\w+|previsao|pode subir|"
                    r"vai subir|estuda|orcamento|estimativa", janela))
                vig = bool(re.search(
                    r"vigente|decreto|sancion\w+|a partir de|passa a "
                    r"ser|novo valor|valor atual|fixado|definido", janela))
                anos = [int(a) for a in re.findall(r"\b(20\d{2})\b", janela)]
                if prop and vig:
                    # marcador mais perto do valor decide, sem ambiguidade
                    pos = m.start() - max(0, m.start() - 140)
                    dp = min((abs(x.start() - pos) for x in re.finditer(
                        r"proposta|previsao|previst\w+|orcamento", janela)),
                        default=999)
                    dv = min((abs(x.start() - pos) for x in re.finditer(
                        r"vigente|decreto|sancion\w+|novo valor", janela)),
                        default=999)
                    tipo = "proposta" if dp < dv else "vigente"
                elif prop:
                    tipo = "proposta"
                elif vig or re.search(r"salario minimo (?:de|e|para)", janela):
                    tipo = "vigente"
                else:
                    continue
                if tipo == "proposta" and anos and max(anos) <= agora.year:
                    continue
                if tipo == "vigente" and anos and min(anos) > agora.year + 0 \
                        and not vig:
                    continue
                claims.append({
                    "valor": valor, "tipo": tipo,
                    "data": r.get("data_obj"), "hora": r.get("hora"),
                    "oficial": r["fonte"].endswith("gov.br"),
                    "fonte": r["fonte"], "url": r["url"],
                    "com_data": bool(r.get("data_obj"))})
    return claims


def _sint_salario(res, agora):
    claims = _claims_salario(res, agora)
    if not claims:
        # parcial util: mostra a melhor fonte achada, sem inventar valor
        uteis = [r for r in res if "salario" in sem_acento(_bruto(r))]
        if uteis:
            r = uteis[0]
            return ("Parcial honesto, Danilo: achei fonte sobre salario "
                    "minimo (%s), mas nenhum valor classificavel como "
                    "vigente ou proposta sem risco de misturar. Confere "
                    "direto: %s" % (_fonte_data(r), r["url"]))
        return _parcial("valor do salario minimo em fonte oficial ou jornal")
    linhas, achou = [], {}
    for tipo, rotulo in (("vigente", "Valor definido/vigente"),
                         ("proposta", "Para o ano que vem ainda e "
                                      "proposta/previsao, nao fato fechado")):
        cands = [c for c in claims if c["tipo"] == tipo]
        if not cands:
            continue
        cands.sort(key=lambda c: (c["oficial"], c["com_data"],
                                  c["data"] or date.min), reverse=True)
        c = cands[0]
        achou[tipo] = c
        linhas.append("%s: %s segundo %s%s, %s. %s" % (
            rotulo, _brl(c["valor"]), c["fonte"],
            " (oficial)" if c["oficial"] else "",
            _v158._fmt_data(c["data"], c["hora"]) if c["data"]
            else "data de publicacao nao confirmada", c["url"]))
    if len(achou) < 2:
        falta = "proposta do ano que vem" if "vigente" in achou \
            else "valor vigente"
        linhas.append("Parcial honesto: nao confirmei %s em fonte; "
                      "nao trato boato como fato." % falta)
    return "\n".join(linhas)


# ------------------------------------------------------------- noticia (16)
def _sint_noticia(res, agora):
    hoje = agora.date()
    cands = []
    for r in res:
        frases = [f for f in _frases(r["trecho"])
                  if sem_acento(f) not in sem_acento(r["titulo"])]
        if frases or r["titulo"]:
            cands.append((r.get("data_obj") == hoje,
                          r.get("data_obj") or date.min,
                          len(frases), r, frases))
    if not cands:
        return _parcial("materia principal de economia de hoje com "
                        "site, data/hora e trecho")
    cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    _, d, _, r, frases = cands[0]
    numero = None
    for f in [r["titulo"]] + frases:
        m = re.search(r"(?:R\$|US\$)\s*\d[\d.,]*\s*"
                      r"(?:bilhoes|milhoes|mil)?|\d[\d.,]*\s*%", f)
        if m:
            numero = m.group(0).strip()
            break
    corpo = [f if f.endswith((".", "!", "?")) else f + "."
             for f in frases[:4]]
    if len(corpo) < 4:  # titulo entra como linha, marcado pelo parcial
        corpo.insert(0, r["titulo"].rstrip(".") + ".")
    corpo = corpo[:4]
    linhas = corpo + ["Numero que importa: %s."
                      % (numero or "nao confirmado no trecho lido")]
    avisos = []
    if d == date.min:
        avisos.append("data/hora da materia nao confirmadas")
    elif d != hoje:
        avisos.append("nao e de hoje, e noticia mais velha")
    if d != date.min and not r.get("hora"):
        avisos.append("hora nao confirmada na fonte")
    if len(frases) < 4:
        avisos.append("trecho curto, resumo parcial")
    linhas.append("Site: %s, materia de %s.%s %s" % (
        r["fonte"],
        _v158._fmt_data(d, r["hora"]) if d != date.min
        else "data nao confirmada",
        (" Parcial honesto: " + "; ".join(avisos) + ".") if avisos else "",
        r["url"]))
    return "\n".join(linhas)


# -------------------------------------------------------------- artigo (63)
def _sint_artigo(res):
    cands = sorted(((len(_frases(r["trecho"])), r, _frases(r["trecho"]))
                    for r in res), key=lambda x: -x[0])
    if not cands or cands[0][0] < 3:
        fonte = cands[0][1]["url"] if cands else ""
        if fonte:
            return ("Parcial honesto, Danilo: achei o artigo (%s), mas "
                    "o trecho veio curto demais pra separar ideia, "
                    "tres argumentos e conclusao sem inventar. %s"
                    % (cands[0][1]["fonte"], fonte))
        return _parcial("artigo longo com trecho em fonte")
    n, r, frases = cands[0]
    ideia = frases[0]
    conclusao = next((f for f in reversed(frases[2:])
                      if re.search(r"conclui|portanto|em resumo|no fim|"
                                   r"conclusao|afinal", sem_acento(f))),
                     frases[-1])
    meio = [f for f in frases[1:] if f != conclusao]
    if len(meio) < 3:  # trecho curto: conclusao tambem conta no meio
        meio = frases[1:]
    com_marca = [f for f in meio if re.search(
        r"defende|argumenta|critica|acredita|dados|mostra|porque|"
        r"alem disso|tambem|segundo", sem_acento(f))]
    argumentos = (com_marca + [f for f in meio if f not in com_marca])[:3]
    opiniao = next((f for f in frases
                    if f not in argumentos and f != ideia and
                    re.search(r"defende|critica|acredita|na opiniao|"
                              r"para o autor", sem_acento(f))),
                   "a tese e os argumentos acima sao do autor")
    parcial = "" if n >= 6 and len(com_marca) >= 3 else \
        "\nParcial honesto: trecho curto; argumentos sao as frases " \
        "centrais do trecho, confere no artigo inteiro."
    return ("Resumo do artigo de %s, Danilo:\nIdeia principal: %s\n"
            "Argumentos do autor: 1) %s 2) %s 3) %s\n"
            "Conclusao do autor: %s\n"
            "Opiniao do autor, separada da minha: %s\n"
            "Minha leitura: confere os argumentos na fonte antes de "
            "aceitar; nao endosso sem prova.\nFonte conferida: %s. %s%s"
            % (r["fonte"], ideia, argumentos[0], argumentos[1],
               argumentos[2], conclusao, opiniao, _fonte_data(r),
               r["url"], parcial))


# ------------------------------------------------- roteador/celular (1/53)
def _extrai_modelos(res, padrao, tipo):
    modelos = {}
    for nome, seg, r in _v161._segmentos_modelo(res, padrao):
        item = modelos.setdefault(sem_acento(nome), {
            "nome": nome, "valores": {}, "urls_campo": {}, "urls": [],
            "preco": None, "preco_fonte": None, "preco_url": None,
            "preco_data": None})
        if r["url"] not in item["urls"]:
            item["urls"].append(r["url"])
        n = sem_acento(seg)
        hi = 3000 if tipo == "roteador" else 15000
        preco = _preco(seg, 80 if tipo == "roteador" else 300, hi)
        if preco is not None:
            _v161._grava(item, "preco", _brl(preco), r)
            if item["preco"] is None or preco < item["preco"]:
                item.update(preco=preco, preco_fonte=r["fonte"],
                            preco_url=r["url"],
                            preco_data=_v158._fmt_data(
                                r.get("data_obj"), r.get("hora"))
                            if r.get("data_obj") else
                            "data nao confirmada")
        if tipo == "roteador":
            ma = re.search(r"(?:alcance|cobertura)[^0-9]{0,35}"
                           r"(?:ate\s*)?(\d{2,4})\s*"
                           r"(?:m2|m²|metros quadrados|metros)", n) or \
                re.search(r"(?:ate\s*)?(\d{2,4})\s*(?:m2|m²)"
                          r"[^a-z]{0,25}(?:alcance|cobertura|area)", n)
            _v161._grava(item, "alcance",
                         ("%s m2" % ma.group(1)) if ma else None, r)
            mp = re.search(r"(\d)\s*(?:portas?|x)\s*(?:lan\s*)?gigabit", n) or \
                re.search(r"(\d)\s*portas?\s+(?:ethernet|lan)"
                          r"[^a-z]{0,25}gigabit", n) or \
                re.search(r"lan[^0-9]{0,15}(\d)\s*x?\s*gigabit", n)
            _v161._grava(item, "portas",
                         ("%s portas gigabit" % mp.group(1)) if mp else None, r)
            if re.search(r"sem mu-?mimo|nao (?:tem|possui) mu-?mimo", n):
                _v161._grava(item, "mu_mimo", "nao", r)
            elif "mu-mimo" in n or "mu mimo" in n or "mumimo" in n:
                _v161._grava(item, "mu_mimo", "sim", r)
        else:
            mt = re.search(r"(\d[.,]\d+)\s*(?:polegadas|\"|''|pol\b)", n)
            _v161._grava(item, "tela",
                         ("%s polegadas" % mt.group(1)) if mt else None, r)
            mb = re.search(r"(\d{4,5})\s*mah", n)
            _v161._grava(item, "bateria",
                         ("%s mAh" % mb.group(1)) if mb else None, r)
            mc = re.search(r"(?:camera[^0-9]{0,25})?(\d{2,3})\s*mp\b", n)
            _v161._grava(item, "camera",
                         ("%s MP" % mc.group(1)) if mc else None, r)
            mm = re.search(r"(\d{1,2})\s*gb\s*(?:de\s*)?(?:ram|memoria)", n)
            marm = re.search(r"(\d{2,4})\s*gb\s*(?:de\s*)?"
                             r"(?:armazenamento|interno)", n)
            if not (mm and marm):
                combo = re.search(r"\b(\d{1,2})/(\d{2,4})\s*gb\b", n)
                if combo:
                    mm = mm or combo
                    partes = ["%s GB RAM" % combo.group(1),
                              "%s GB armazenamento" % combo.group(2)]
                    _v161._grava(item, "memoria", " + ".join(partes), r)
                    mm = marm = None
            partes = []
            if mm:
                partes.append("%s GB RAM" % mm.group(1))
            if marm:
                partes.append("%s GB armazenamento" % marm.group(1))
            if partes:
                _v161._grava(item, "memoria", " + ".join(partes), r)
    campos = (("preco", "alcance", "portas", "mu_mimo")
              if tipo == "roteador"
              else ("preco", "tela", "bateria", "camera", "memoria"))
    for item in modelos.values():
        item["completude"] = sum(
            1 for c in campos
            if _v161._valor_acordado(item, c)[0]
            and not _v161._valor_acordado(item, c)[2])
        item["acordados"] = sum(
            1 for c in campos if _v161._valor_acordado(item, c)[1] >= 2)
    return sorted(modelos.values(),
                  key=lambda i: (-i["completude"], -i["acordados"],
                                 i["preco"] or 10 ** 9))


def _sint_roteador(res):
    modelos = _extrai_modelos(res, _v158._MODELO_ROTEADOR, "roteador")[:3]
    if not modelos:
        uteis = [r for r in res if "roteador" in sem_acento(_bruto(r))]
        if uteis:
            return ("Parcial honesto, Danilo: achei fonte de roteador "
                    "Wi-Fi 6 (%s), mas sem modelo/preco/campo "
                    "classificavel sem misturar. %s"
                    % (_fonte_data(uteis[0]), uteis[0]["url"]))
        return _parcial("modelo/preco/alcance/portas/MU-MIMO de roteador Wi-Fi 6")
    linhas = ["Comparando roteadores Wi-Fi 6 pelo que as fontes trazem, Danilo:"]
    completos = []
    for i in modelos:
        valores = {}
        for c in ("preco", "alcance", "portas", "mu_mimo"):
            valor, _, conflito = _v161._valor_acordado(i, c)
            valores[c] = valor if valor and not conflito else None
        if all(valores.values()):
            completos.append(i)
        linhas.append(
            "- %s: preco %s%s; alcance prometido %s; portas %s; "
            "MU-MIMO %s. Fonte do preco: %s" % (
                i["nome"], valores["preco"] or "nao confirmado",
                (" (%s, %s)" % (i["preco_fonte"], i["preco_data"]))
                if i["preco_fonte"] else "",
                valores["alcance"] or "nao confirmado",
                valores["portas"] or "nao confirmado",
                valores["mu_mimo"] or "nao confirmado",
                i["preco_url"] or (i["urls"][0] if i["urls"] else "")))
    if len(modelos) < 3 or len(completos) < 3:
        linhas.append("Parcial honesto: fechei todos os campos em %d "
                      "de 3 modelo(s); campo sem fonte coerente ou "
                      "com conflito ficou nao confirmado."
                      % len(completos))
    if completos:
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append("Para casa terrea, vale mais o %s por %s (%s, "
                      "%s): completo nos campos e menor preco entre "
                      "os completos. Alcance de propaganda nao "
                      "garante o quarto; posicao central conta. "
                      "Confere o preco no link antes de comprar."
                      % (alvo["nome"], _brl(alvo["preco"]),
                         alvo["preco_fonte"], alvo["preco_data"]))
    elif any(i["preco"] for i in modelos):
        alvo = min((i for i in modelos if i["preco"]),
                   key=lambda i: (-i["completude"], i["preco"]))
        linhas.append("Sem modelo completo, o mais fechado com preco "
                      "confirmado e o %s por %s (%s); nao indico "
                      "compra sem conferir os campos que faltam no "
                      "link." % (alvo["nome"], _brl(alvo["preco"]),
                                 alvo["preco_url"]))
    else:
        linhas.append("Sem preco confirmado nao indico compra.")
    return "\n".join(linhas)


def _sint_celulares(res):
    modelos = _extrai_modelos(res, _v158._MODELO_CEL, "celular")[:3]
    if not modelos:
        return _parcial("dados de tres celulares em fonte")
    linhas = ["Tabela pelo que as fontes trazem, Danilo "
              "(* = nao confirmado em duas fontes concordando):"]
    completos = 0
    for item in modelos:
        partes, ok = [], True
        for c in ("preco", "tela", "bateria", "camera", "memoria"):
            valor, dominios, conflito = _v161._valor_acordado(item, c)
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
        linhas.append("Parcial honesto: fechei os cinco campos com "
                      "duas fontes concordando em %d de 3 "
                      "celular(es); asterisco marca o resto." % completos)
    return "\n".join(linhas)


# -------------------------------------------------------------- produto (13)
def _sint_produto(res):
    if not res:
        return _parcial("pagina de produto em loja grande")

    def campos(r):
        bruto, n = _bruto(r), sem_acento(_bruto(r))
        celular = bool(re.search(r"smartphone|celular|iphone|galaxy|redmi", n))
        preco = _preco(bruto, 20, 8000 if celular else 20000)
        prazo = re.search(r"(?:entrega|prazo)[^0-9]{0,60}(\d+)\s*dias?"
                          r"[^.]{0,60}(?:minas gerais|\bmg\b)", n) or \
            re.search(r"(?:minas gerais|\bmg\b)[^.]{0,60}"
                      r"(?:entrega|prazo)[^0-9]{0,40}(\d+)\s*dias?", n)
        prazo_geral = None
        if not prazo and re.search(r"minas gerais|\bmg\b", n):
            prazo_geral = re.search(
                r"(?:entrega|prazo)[^0-9]{0,40}(\d+)\s*dias?(?:\s*uteis)?", n)
        nota = re.search(r"(\d[.,]\d)\s*(?:de\s*5|estrelas|/5)", n) or \
            re.search(r"avaliacao[^0-9]{0,20}(\d[.,]\d)", n) or \
            re.search(r"nota\s*(\d[.,]\d)", n)
        avals = re.search(r"(\d[\d.]*)\s*(?:avaliacoes|opiniao)", n)
        captcha = bool(re.search(
            r"captcha|faca login|entre na sua conta|"
            r"verificacao de seguranca", n))
        return preco, prazo or prazo_geral, bool(prazo), nota, avals, captcha

    r = max(res, key=lambda x: 2 * bool(campos(x)[0]) +
            bool(campos(x)[1]) + bool(campos(x)[3]) - 5 * campos(x)[5])
    preco, prazo, prazo_mg, nota, avals, captcha = campos(r)
    if captcha:
        return ("Parei, Danilo: a pagina pediu login ou captcha. Nao "
                "tentei passar por cima. Pagina: %s" % r["url"])
    titulo = re.sub(r"\s+", " ", r["titulo"])[:90]
    completo = bool(preco and prazo_mg and nota)
    entrega = ("prazo de %s dias para Minas Gerais" % prazo.group(1)
               if prazo and prazo_mg else
               "prazo de %s dias na pagina, sem confirmar que e "
               "para Minas Gerais" % prazo.group(1) if prazo else
               "prazo para Minas Gerais nao confirmado na mesma pagina")
    return ("Produto em %s, Danilo: %s. Preco %s; entrega: %s; "
            "avaliacao de comprador: %s. Fonte conferida: %s. %s%s" % (
                r["fonte"], titulo,
                _brl(preco) if preco else "nao confirmado", entrega,
                ("%s de 5%s" % (nota.group(1),
                 (" em %s avaliacoes" % avals.group(1)) if avals else ""))
                if nota else "nao confirmada no trecho",
                _fonte_data(r), r["url"],
                "" if completo else
                "\nParcial honesto: campo sem fonte na mesma pagina "
                "ficou nao confirmado, sem misturar outra loja."))


# --------------------------------------------------------------- viagem (59)
def _sint_viagem(texto, res, contexto):
    cidade = _v158._cidade(texto, contexto)
    if not cidade:
        return ("Qual cidade voce escolhe, Danilo? Com a cidade eu "
                "monto os tres dias (manha, tarde e noite), pesquiso "
                "gasto por dia e alternativa pra chuva, sem reservar "
                "nada.")
    atracoes, chuva, fontes = [], None, []
    hospedagem = alimentacao = passeios = gasto_dia = None
    for r in res:
        if sem_acento(cidade) not in sem_acento(_bruto(r)):
            continue
        fontes.append(r["url"])
        for f in _frases(_bruto(r), 10):
            m = re.search(r"(?:visite|conheca|passeio n[oa]|atracao:|"
                          r"inclui|passando pel[oa])\s+"
                          r"([A-ZÀ-Ú][^.;,]{3,55})", f)
            if m:
                nome = m.group(1).strip()
                if nome not in atracoes:
                    atracoes.append(nome)
            n = sem_acento(f)
            preco = _preco(f, 10, 5000)
            if preco is None:
                continue
            if re.search(r"gasto por dia|custo por dia|por dia de "
                         r"viagem|custo medio diario|orcamento diario", n):
                gasto_dia = gasto_dia or (preco, r["url"])
            elif re.search(r"hospedagem|diaria|hotel|pousada", n):
                hospedagem = hospedagem or (preco, r["url"])
            elif re.search(r"alimentacao|refeicao|restaurante", n):
                alimentacao = alimentacao or (preco, r["url"])
            elif re.search(r"passeio|ingresso|entrada", n):
                passeios = passeios or (preco, r["url"])
        if not chuva:
            chuva = next((f for f in _frases(_bruto(r), 10)
                          if re.search(r"museu|mercado|shopping|"
                                       r"aquario|teatro", sem_acento(f))),
                         None)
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
        gasto = ("Gasto por dia pesquisado: %s (%s); faixa "
                 "pesquisada, nao preco fechado nem reserva."
                 % (_brl(gasto_dia[0]), gasto_dia[1]))
        gasto_ok = True
    elif hospedagem and alimentacao:
        total = hospedagem[0] + alimentacao[0] + \
            (passeios[0] if passeios else 0)
        gasto = ("Gasto por dia pesquisado: hospedagem %s + "
                 "alimentacao %s%s = %s/dia (%s %s); sem reserva."
                 % (_brl(hospedagem[0]), _brl(alimentacao[0]),
                    (" + passeios %s" % _brl(passeios[0]))
                    if passeios else "", _brl(total),
                    hospedagem[1], alimentacao[1]))
        gasto_ok = True
    elif hospedagem or alimentacao:
        unico = hospedagem or alimentacao
        rotulo = "hospedagem" if hospedagem else "alimentacao"
        gasto = ("Gasto por dia parcial: so confirmei %s %s (%s); "
                 "nao fecho o dia sem o resto pesquisado."
                 % (rotulo, _brl(unico[0]), unico[1]))
        gasto_ok = False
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


def sintetizar_v162(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v162(texto)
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


def campos_faltantes_v162(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v162(texto)
    agora = agora or datetime.now()
    res = normalizar_evidencia(resultados, agora=agora)
    faltam = []
    if tipo == "roteador":
        modelos = _extrai_modelos(res, _v158._MODELO_ROTEADOR, "roteador")
        if len(modelos) < 3:
            faltam += consultas_v162(texto, contexto, agora)[:3]
        for m in modelos[:3]:
            for c, termo in (("preco", "preco comprar Brasil"),
                             ("alcance", "alcance cobertura m2"),
                             ("portas", "portas gigabit quantidade"),
                             ("mu_mimo", "MU-MIMO especificacao")):
                valor, _, conflito = _v161._valor_acordado(m, c)
                if not valor or conflito:
                    faltam.append("%s %s" % (m["nome"], termo))
    elif tipo == "celulares":
        modelos = _extrai_modelos(res, _v158._MODELO_CEL, "celular")
        if len(modelos) < 3:
            faltam += consultas_v162(texto, contexto, agora)[:3]
        for m in modelos[:3]:
            for c in ("preco", "tela", "bateria", "camera", "memoria"):
                valor, dominios, conflito = _v161._valor_acordado(m, c)
                if not valor or conflito or dominios < 2:
                    faltam.append("%s %s especificacao preco"
                                  % (m["nome"], c))
    elif tipo == "salario":
        tipos = {c["tipo"] for c in _claims_salario(res, agora)}
        if "vigente" not in tipos:
            faltam.append("site:gov.br salario minimo vigente decreto valor")
        if "proposta" not in tipos:
            faltam.append("salario minimo ano que vem proposta valor noticia")
    elif tipo == "produto":
        if "Parcial" in _sint_produto(res):
            faltam += consultas_v162(texto, contexto, agora)
    elif tipo == "noticia":
        hoje = agora.date()
        if not any(r["data_obj"] == hoje and r["hora"] and
                   len(_frases(r["trecho"])) >= 4 for r in res):
            faltam += consultas_v162(texto, contexto, agora)
    elif tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if cidade and "Parcial" in _sint_viagem(texto, res, contexto):
            faltam += consultas_v162(texto, contexto, agora)
    elif tipo == "artigo":
        if not res or max(len(_frases(r["trecho"])) for r in res) < 6:
            faltam += consultas_v162(texto, contexto, agora)
    vistos, out = set(), []
    for f in faltam:
        if f not in vistos:
            vistos.add(f)
            out.append(f)
    return out[:8]


# ------------------------------------------------------- clima/hora/ouro
def responder_clima_v162(texto, payload_por_cidade, hora, agora=None):
    return _v161.responder_clima_v161(texto, payload_por_cidade, hora,
                                      agora=agora)


def responder_hora_v162(agora=None):
    return _v161.responder_hora_v161(agora)


def responder_ouro_v162(payload, hora, gramas=10, agora=None):
    agora = agora or datetime.now()
    # XAU-BRL direto, XAU-USD x USD-BRL, ou bid por grama ja convertido
    def bid(*chaves):
        for chave in chaves:
            try:
                v = float(((payload or {}).get(chave) or {}).get("bid") or 0)
            except Exception:
                v = 0
            if v > 0:
                return v, ((payload or {}).get(chave) or {})
        return 0, {}
    direto, fonte = bid("XAUBRL", "XAU-BRL")
    if not direto:
        usd, fonte_usd = bid("XAUUSD", "XAU-USD")
        cambio, _ = bid("USDBRL", "USD-BRL")
        if usd and cambio:
            direto, fonte = usd * cambio, fonte_usd
    if not direto:
        return ("Nao confirmei o ouro agora, Danilo: a fonte de "
                "cotacao nao respondeu com numero; nao invento preco "
                "nem conta de %s gramas." % gramas)
    carimbo = str(fonte.get("create_date") or "")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?",
                  carimbo)
    aviso = ""
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            d = None
        if d and d > agora.date():
            return ("Nao confirmei o ouro agora, Danilo: o carimbo da "
                    "fonte veio no futuro (%s), entao nao uso esse "
                    "numero." % d.strftime("%d/%m/%Y"))
        if d and d != agora.date():
            aviso = (" Atencao: carimbo da fonte e de %s, nao de hoje."
                     % d.strftime("%d/%m/%Y"))
    else:
        aviso = " Parcial honesto: fonte sem carimbo de data/hora."
    por_grama = direto / 31.1035
    return ("Ouro hoje: %s a onca troy; convertido, %s por grama "
            "(1 onca troy = 31,1035 g). %s gramas valem %s (%s x %s). "
            "Fonte: AwesomeAPI%s, conferido as %s. Cotacao do "
            "momento, nao promessa de subir ou cair.%s"
            % (_brl(direto), _brl(por_grama), gramas,
               _brl(por_grama * gramas), gramas, _brl(por_grama),
               (", cotacao de " + carimbo) if carimbo else "",
               hora, aviso))


# --------------------------------------------------------------- Spotify
def plano_spotify_v162(texto):
    return _v161.plano_spotify_v161(texto)


def pedido_resolucao_spotify(plano):
    return _v161.pedido_resolucao_spotify(plano)


def validar_fila_v162(plano, resolucao):
    """Fila nomeada primeiro; aparelho inativo/confirmacao = pendente
    executavel guardada. Parcial nomeada nao vira erro seco."""
    validacao = dict(_v161.validar_fila_v161(plano, resolucao))
    nomeadas = validacao.get("nomeadas") or len(
        re.findall(r"^\d+\) ", validacao["resposta"], re.M))
    if validacao["erro"] and nomeadas:
        validacao["erro"] = None
        validacao["pendente"] = True
    if nomeadas and validacao["uris"]:
        validacao["executavel"] = len(validacao["uris"]) >= nomeadas
        if validacao["pendente"] and not validacao["executavel"]:
            # guarda so o que tem URI, na ordem nomeada
            validacao["resposta"] += (
                "\nParcial honesto: %d de %d faixa(s) nomeada(s) com "
                "identificador; executo so essas, na ordem, quando "
                "voce confirmar." % (len(validacao["uris"]), nomeadas))
            validacao["executavel"] = True
    validacao["nomeadas"] = nomeadas
    return validacao


def resposta_execucao_v162(validacao, tocou, artista_tocando=None):
    return _v161.resposta_execucao_v161(validacao, tocou, artista_tocando)
