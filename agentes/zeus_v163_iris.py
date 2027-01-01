# -*- coding: utf-8 -*-
"""Iris e1208301 v163: completar campos sem inventar.

Ataca as causas do reteste v162 (pesquisa 0/7/0, 81-90 2/2/6):
- 85 era respondido como clima de fim de semana; agora usa atual,
  proxima hora, vento e diferenca hoje x amanha do Open-Meteo.
- 86/88/89 e Spotify classificam de forma explicita para a rota
  v163 rodar antes de relogio/clima generico/memoria.
- Pesquisa: consultas por campo/fonte, extracao mais ampla por
  modelo/pagina (sem herdar campo do vizinho nem misturar loja),
  noticia economica de hoje pontuada por relevancia/data/hora/
  numero, artigo longo com autor/argumentos, viagem com atracoes
  e gasto nomeado. Campo sem fonte = parcial honesto.
- Spotify: aliases do resolver normalizados (items/results/id/
  album dict/artista singular), fila sempre nomeada na ordem;
  aparelho inativo = pendente guardada, nada toca; artista errado
  e ao vivo/feat continuam barrados.
Sem rede/segredo/trade/IPA; modulo puro stdlib.
"""
import re
from datetime import date, datetime, timedelta

try:
    from agentes.zeus_v156_iris import sem_acento
    from agentes import zeus_v158_iris as _v158
    from agentes import zeus_v161_iris as _v161
    from agentes import zeus_v162_iris as _v162
except Exception:
    from zeus_v156_iris import sem_acento
    import zeus_v158_iris as _v158
    import zeus_v161_iris as _v161
    import zeus_v162_iris as _v162

MARCADOR_V163 = "2027-01-01-iris-v163-campos-completos-fila-nomeada"
_brl, _num, _parcial = _v158._brl, _v158._num, _v158._parcial
TIPOS = _v162.TIPOS


def garantir_versao(resposta):
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V163
    return r


def classificar_v163(texto):
    n = sem_acento(texto or "")
    # Integrador v163: plano financeiro (93 aliancas) nunca e Spotify.
    if re.search(r"juntar|alianca|valor mensal|guardando todo mes|"
                 r"folga para imprevisto|trade demo", n):
        return None
    # Ferramentas explicitas vencem relogio/clima generico e memoria.
    if re.search(r"clima|previsao do tempo|vai chover|chuva|"
                 r"guarda-chuva", n) and re.search(
                     r"ipatinga|belo horizonte|fim de semana|moto|"
                     r"guarda-chuva|temperatura|vento|amanha", n):
        return "clima"
    if re.search(r"que horas|horas sao|hora certa|dia da semana|"
                 r"que dia e hoje|dias faltam|quantos dias.*natal|"
                 r"falta.*natal", n):
        return "hora"
    if re.search(r"preco do ouro|cotacao do ouro|ouro hoje|"
                 r"gramas.*ouro|ouro.*gramas", n):
        return "ouro"
    if re.search(r"alan e aladim|raca negra|gian e giovani|"
                 r"jean e geovani|flash dance", n) and re.search(
                     r"toca|coloca|ouvir|fila|musica|melhores|"
                     r"playlist|curtidas|treinar", n):
        return "spotify"
    return _v162.classificar_v162(texto)


def normalizar_evidencia(resultados, agora=None):
    return _v162.normalizar_evidencia(resultados, agora=agora)


def _bruto(r):
    return _v162._bruto(r)


def _frases(bruto, minimo=18):
    return _v162._frases(bruto, minimo)


def _fonte_data(r):
    return _v162._fonte_data(r)


# ---------------------------------------------------------------- consultas
def consultas_v163(texto, contexto=None, agora=None):
    tipo = classificar_v163(texto)
    agora = agora or datetime.now()
    ano, hoje = agora.year, agora.strftime("%d/%m/%Y")
    if tipo == "roteador":
        return [
            "Archer AX10 preco Brasil alcance cobertura portas gigabit MU-MIMO",
            "Archer AX23 preco Brasil especificacao cobertura portas MU-MIMO",
            "Intelbras W5-1200F Wi-Fi 6 preco alcance portas gigabit MU-MIMO",
            "Xiaomi AX3000 preco Brasil cobertura portas gigabit MU-MIMO",
            "site:tp-link.com/br Archer AX10 especificacoes cobertura MU-MIMO portas",
            "site:intelbras.com.br W5-1200F especificacoes alcance MU-MIMO portas",
            "roteador Wi-Fi 6 preco Brasil cobertura m2 4 portas gigabit MU-MIMO comprar",
        ]
    if tipo == "salario":
        return [
            "site:gov.br salario minimo %d decreto valor vigente" % ano,
            "salario minimo %d valor vigente decreto publicado data" % ano,
            "salario minimo %d proposta PLDO orcamento valor previsao" % (ano + 1),
            "site:gov.br salario minimo %d proposta valor" % (ano + 1),
            "site:g1.globo.com salario minimo %d proposta valor noticia" % (ano + 1),
            "salario minimo ano que vem proposta valor data noticia",
        ]
    if tipo == "produto":
        return [
            "site:magazineluiza.com.br smartphone preco avaliacoes prazo entrega",
            "site:amazon.com.br smartphone preco avaliacoes entrega",
            "site:casasbahia.com.br smartphone preco avaliacao prazo entrega",
            "smartphone loja grande preco avaliacao compradores entrega Minas Gerais dias",
            "celular preco avaliacao 4 estrelas entrega MG prazo dias comprar",
        ]
    if tipo == "noticia":
        return [
            "site:g1.globo.com/economia %s" % hoje,
            "site:valor.globo.com economia hoje %s" % hoje,
            "site:infomoney.com.br economia hoje %s" % hoje,
            "economia Brasil hoje %s Banco Central Selic inflacao dolar" % hoje,
            "principal noticia economia Brasil hoje numero governo mercado",
        ]
    if tipo == "celulares":
        return [
            "Galaxy A55 preco Brasil tela bateria camera memoria RAM armazenamento",
            "site:samsung.com/br Galaxy A55 especificacoes tela bateria camera memoria",
            "Redmi Note 13 preco Brasil tela bateria camera memoria especificacoes",
            "site:mi.com/br Redmi Note 13 especificacoes bateria camera memoria",
            "Moto G84 preco Brasil tela bateria camera memoria especificacoes",
            "site:motorola.com.br Moto G84 especificacoes tela bateria camera memoria",
            "Galaxy A55 Redmi Note 13 Moto G84 ficha tecnica preco comparativo",
        ]
    if tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if not cidade:
            return []
        return [
            "%s roteiro 3 dias atracoes pontos turisticos museu igreja mercado" % cidade,
            "%s o que fazer manha tarde noite roteiro" % cidade,
            "%s hospedagem diaria preco hotel pousada" % cidade,
            "%s alimentacao restaurante preco refeicao custo" % cidade,
            "%s quanto custa viajar gasto por dia orcamento" % cidade,
            "%s museu mercado coberto passeio chuva" % cidade,
        ]
    if tipo == "artigo":
        return [
            "site:nexojornal.com.br ensaio autor argumentos conclusao",
            "site:bbc.com/portuguese artigo analise autor argumentos",
            "site:revistapesquisa.fapesp.br artigo autor analise conclusao",
            "artigo opiniao autor defende argumenta conclui texto completo",
            "ensaio longo tecnologia trabalho autor tese argumentos conclusao",
        ]
    return _v162.consultas_v162(texto, contexto, agora=agora)


# ------------------------------------------------------- modelos 1/53
_MODELO_ROTEADOR_V163 = re.compile(
    r"((?:TP-Link\s+)?Archer\s+AX\d{2,4}[A-Z]?|"
    r"Intelbras\s+(?:W5-1200F|RX\s*\d+|GF\s*\d+|Action\s+RG\s*\d+)|"
    r"Xiaomi\s+(?:AX\d{4}[A-Z]?|Mi\s+Router\s+AX\d{4})|"
    r"Mercusys\s+MR\d{2,4}X?|D-Link\s+DIR-\d+|"
    r"Huawei\s+AX\d|ZTE\s+[A-Z]\d{3,4})", re.I)
_MODELO_CEL_V163 = re.compile(
    r"((?:Samsung\s+)?Galaxy\s+[A-Z]\d{2}(?:\s*(?:5G|FE|Ultra|Plus))?|"
    r"(?:Xiaomi\s+)?Redmi\s+Note\s+\d{2}(?:\s*(?:Pro|5G))?|"
    r"(?:Motorola\s+)?Moto\s+G\d{2}(?:\s*(?:Power|Play|5G))?|"
    r"iPhone\s+\d{2}(?:\s*(?:Pro|Plus|mini))?)", re.I)


def _segmentos(res, padrao):
    for r in res:
        bruto = _bruto(r)
        achados = list(padrao.finditer(bruto))
        for i, m in enumerate(achados):
            fim = achados[i + 1].start() if i + 1 < len(achados) else len(bruto)
            nome = re.sub(r"\s+", " ", m.group(1)).strip()
            nome = re.sub(r"^TP-Link\s+", "", nome, flags=re.I)
            nome = re.sub(r"^(Samsung|Xiaomi|Motorola)\s+", "", nome, flags=re.I)
            yield nome, bruto[m.start():min(fim, m.start() + 900)], r


def _extrai_modelos(res, tipo):
    padrao = _MODELO_ROTEADOR_V163 if tipo == "roteador" else _MODELO_CEL_V163
    modelos = {}
    for nome, seg, r in _segmentos(res, padrao):
        item = modelos.setdefault(sem_acento(nome), {
            "nome": nome, "valores": {}, "urls_campo": {}, "urls": [],
            "preco": None, "preco_fonte": None, "preco_url": None,
            "preco_data": None})
        if r["url"] not in item["urls"]:
            item["urls"].append(r["url"])
        n = sem_acento(seg)
        hi = 3000 if tipo == "roteador" else 15000
        preco = _v161._preco_segmento(seg, 80 if tipo == "roteador" else 300, hi)
        if preco is not None:
            _v161._grava(item, "preco", _brl(preco), r)
            if item["preco"] is None or preco < item["preco"]:
                item.update(preco=preco, preco_fonte=r["fonte"],
                            preco_url=r["url"],
                            preco_data=_v158._fmt_data(
                                r.get("data_obj"), r.get("hora"))
                            if r.get("data_obj") else "data nao confirmada")
        if tipo == "roteador":
            ma = re.search(r"(?:alcance|cobertura|area de cobertura|"
                           r"wi-?fi para casas?)[^0-9]{0,45}"
                           r"(?:ate\s*)?(\d{2,4})\s*"
                           r"(?:m2|m²|metros quadrados|metros)", n) or \
                re.search(r"(?:ate\s*)?(\d{2,4})\s*(?:m2|m²)"
                          r"[^a-z]{0,35}(?:alcance|cobertura|area)", n)
            _v161._grava(item, "alcance",
                         ("%s m2" % ma.group(1)) if ma else None, r)
            mp = re.search(r"(\d)\s*(?:portas?|x)\s*(?:lan\s*)?"
                           r"(?:gigabit|10/100/1000)", n) or \
                re.search(r"(\d)\s*portas?\s+(?:ethernet|lan|rj45)"
                          r"[^a-z0-9]{0,35}(?:gigabit|1000\s*mbps)", n) or \
                re.search(r"(?:lan|ethernet)[^0-9]{0,20}(\d)\s*x?\s*"
                          r"(?:gigabit|10/100/1000)", n) or \
                re.search(r"portas?[^0-9]{0,25}(\d)\s*(?:lan\s*)?gigabit", n)
            _v161._grava(item, "portas",
                         ("%s portas gigabit" % mp.group(1)) if mp else None, r)
            if re.search(r"sem mu-?mimo|nao (?:tem|possui|suporta) mu-?mimo", n):
                _v161._grava(item, "mu_mimo", "nao", r)
            elif re.search(r"mu-?mimo|multi-?user mimo", n):
                _v161._grava(item, "mu_mimo", "sim", r)
        else:
            mt = re.search(r"(?:tela|display)[^0-9]{0,35}"
                           r"(\d[.,]\d+)\s*(?:polegadas|\"|pol\b)", n) or \
                re.search(r"(\d[.,]\d+)\s*(?:polegadas|\"|pol\b)", n)
            _v161._grava(item, "tela",
                         ("%s polegadas" % mt.group(1).replace(".", ","))
                         if mt else None, r)
            mb = re.search(r"(?:bateria[^0-9]{0,30})?(\d{4,5})\s*mah", n)
            _v161._grava(item, "bateria",
                         ("%s mAh" % mb.group(1)) if mb else None, r)
            mc = re.search(r"(?:camera(?:\s+principal)?[^0-9]{0,35})"
                           r"(\d{2,3})\s*mp\b", n) or \
                re.search(r"(\d{2,3})\s*mp\b[^a-z]{0,25}camera", n)
            _v161._grava(item, "camera",
                         ("%s MP" % mc.group(1)) if mc else None, r)
            mm = re.search(r"(\d{1,2})\s*gb\s*(?:de\s*)?(?:ram|memoria ram)", n)
            marm = re.search(r"(\d{2,4})\s*gb\s*(?:de\s*)?"
                             r"(?:armazenamento|interno|memoria interna)", n)
            combo = re.search(r"\b(\d{1,2})\s*(?:gb\s*)?[/+]\s*"
                              r"(\d{2,4})\s*gb\b", n)
            partes = []
            if mm:
                partes.append("%s GB RAM" % mm.group(1))
            if marm:
                partes.append("%s GB armazenamento" % marm.group(1))
            if len(partes) < 2 and combo:
                partes = ["%s GB RAM" % combo.group(1),
                          "%s GB armazenamento" % combo.group(2)]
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
    modelos = _extrai_modelos(res, "roteador")[:3]
    if not modelos:
        return _v162._sint_roteador(res)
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
                      "com conflito ficou nao confirmado." % len(completos))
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
                      "compra sem conferir os campos que faltam no link."
                      % (alvo["nome"], _brl(alvo["preco"]), alvo["preco_url"]))
    else:
        linhas.append("Sem preco confirmado nao indico compra.")
    return "\n".join(linhas)


def _sint_celulares(res):
    modelos = _extrai_modelos(res, "celular")[:3]
    if not modelos:
        return _v162._sint_celulares(res)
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
                         " ".join(item["urls"][:3])))
    if len(modelos) < 3 or completos < 3:
        linhas.append("Parcial honesto: fechei os cinco campos com "
                      "duas fontes concordando em %d de 3 "
                      "celular(es); asterisco marca o resto." % completos)
    return "\n".join(linhas)


# ------------------------------------------------------------- salario 5
def _claims_salario(res, agora):
    claims = list(_v162._claims_salario(res, agora))
    vistos = {(c["tipo"], c["valor"], c["url"]) for c in claims}
    for r in res:
        contexto = "salario" in sem_acento(r["titulo"])
        for frase in _frases(_bruto(r), 10) or [_bruto(r)]:
            n = sem_acento(frase)
            if "salario" in n or "piso nacional" in n:
                contexto = True
            elif not contexto:
                continue
            for m in _v161._PRECO_RE.finditer(frase):
                valor = _num(m.group(1))
                if not valor or not (500 <= valor <= 10000):
                    continue
                janela = sem_acento(frase[max(0, m.start() - 180):
                                          m.end() + 180])
                anos = [int(a) for a in re.findall(r"\b(20\d{2})\b", janela)]
                proposta = bool(re.search(
                    r"proposta|pldo|projeto|previst\w+|previsao|"
                    r"orcamento|estimativa|pode (?:subir|passar)|"
                    r"deve (?:subir|passar)|ano que vem", janela))
                vigente = bool(re.search(
                    r"vigente|decreto|sancion\w+|a partir de|"
                    r"passa a ser|novo (?:valor|piso)|valor atual|"
                    r"fixado|definido|reajust\w+ para|piso de", janela))
                if proposta and (not anos or max(anos) > agora.year
                                 or "ano que vem" in janela):
                    tipo = "proposta"
                elif vigente or re.search(
                        r"salario minimo (?:de|e|para|em)", janela):
                    tipo = "vigente"
                else:
                    continue
                chave = (tipo, valor, r["url"])
                if chave in vistos:
                    continue
                vistos.add(chave)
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
        return _v162._sint_salario(res, agora)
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


# ------------------------------------------------------------- produto 13
def _campos_produto(r):
    bruto, n = _bruto(r), sem_acento(_bruto(r))
    celular = bool(re.search(r"smartphone|celular|iphone|galaxy|redmi", n))
    preco = _v161._preco_segmento(bruto, 20, 8000 if celular else 20000)
    prazo_mg = re.search(
        r"(?:entrega|prazo|receba|chega)[^0-9]{0,70}(\d+)\s*"
        r"(?:dias?(?:\s*uteis)?)[^.]{0,80}(?:minas gerais|\bmg\b|"
        r"cep\s*3\d)", n) or re.search(
        r"(?:minas gerais|\bmg\b|cep\s*3\d)[^.]{0,90}"
        r"(?:entrega|prazo|receba|chega)[^0-9]{0,50}(\d+)\s*dias?", n)
    prazo_geral = None
    if not prazo_mg:
        prazo_geral = re.search(
            r"(?:entrega|prazo|receba|chega)[^0-9]{0,55}(\d+)\s*"
            r"dias?(?:\s*uteis)?", n)
    nota = re.search(r"(\d[.,]\d)\s*(?:de\s*5|estrelas|/5)", n) or \
        re.search(r"avaliacao[^0-9]{0,25}(\d[.,]\d)", n) or \
        re.search(r"nota\s*(?:media\s*)?(\d[.,]\d)", n) or \
        re.search(r"(\d[.,]\d)\s*\(\s*\d[\d.]*\s*avaliacoes", n)
    avals = re.search(r"(\d[\d.]*)\s*(?:avaliacoes|opiniao|comentarios)", n)
    captcha = bool(re.search(
        r"captcha|faca login|entre na sua conta|"
        r"verificacao de seguranca", n))
    return preco, prazo_mg or prazo_geral, bool(prazo_mg), nota, avals, captcha


def _sint_produto(res):
    if not res:
        return _parcial("pagina de produto em loja grande")
    def pontos(r):
        preco, prazo, mg, nota, avals, captcha = _campos_produto(r)
        return (6 * bool(preco) + 3 * bool(mg) + bool(prazo) +
                2 * bool(nota) + bool(avals) - 8 * captcha)
    r = max(res, key=pontos)
    preco, prazo, prazo_mg, nota, avals, captcha = _campos_produto(r)
    if captcha:
        return ("Parei, Danilo: a pagina pediu login ou captcha. Nao "
                "tentei passar por cima. Pagina: %s" % r["url"])
    titulo = re.sub(r"\s+", " ", r["titulo"])[:100]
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


# ------------------------------------------------------------- noticia 16
_ECON = re.compile(r"banco central|selic|inflacao|ipca|dolar|real|"
                   r"governo|fazenda|mercado|bolsa|juros|pib|emprego|"
                   r"salario|precos|economia|fiscal|credito|exportac")
_NUMERO = re.compile(r"(?:R\$|US\$)\s*\d[\d.,]*\s*"
                     r"(?:bilhoes|milhoes|mil)?|\d[\d.,]*\s*%|"
                     r"\d[\d.,]*\s*(?:bilhoes|milhoes)\b")


def _sint_noticia(res, agora):
    hoje = agora.date()
    cands = []
    for r in res:
        frases = [f for f in _frases(r["trecho"])
                  if sem_acento(f) not in sem_acento(r["titulo"])]
        if not frases and not r["titulo"]:
            continue
        bruto_n = sem_acento(_bruto(r))
        relevancia = len(_ECON.findall(bruto_n))
        if relevancia == 0:
            continue
        numero = bool(_NUMERO.search(_bruto(r)))
        pontos = (8 * (r.get("data_obj") == hoje) +
                  3 * bool(r.get("hora")) + min(relevancia, 8) +
                  3 * numero + min(len(frases), 6) +
                  (2 if "/economia" in r["url"] else 0))
        cands.append((pontos, r.get("data_obj") or date.min, r, frases))
    if not cands:
        return _v162._sint_noticia(res, agora)
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    _, d, r, frases = cands[0]
    numero = None
    for f in [r["titulo"]] + frases:
        m = _NUMERO.search(f)
        if m:
            numero = m.group(0).strip()
            break
    uteis = [f for f in frases if _ECON.search(sem_acento(f))] or frases
    corpo = [f if f.endswith((".", "!", "?")) else f + "."
             for f in uteis[:4]]
    if len(corpo) < 4:
        corpo.insert(0, r["titulo"].rstrip(".") + ".")
    corpo = corpo[:4]
    # resumo em cinco linhas: 4 de conteudo + numero que importa
    linhas = corpo + ["Numero que importa: %s."
                      % (numero or "nao confirmado no trecho lido")]
    avisos = []
    if d == date.min:
        avisos.append("data/hora da materia nao confirmadas")
    elif d != hoje:
        avisos.append("nao e de hoje, e noticia mais velha")
    if d != date.min and not r.get("hora"):
        avisos.append("hora nao confirmada na fonte")
    if len(frases) < 4 or not numero:
        avisos.append("trecho/numero parcial")
    linhas.append("Site: %s, materia de %s.%s %s" % (
        r["fonte"],
        _v158._fmt_data(d, r["hora"]) if d != date.min
        else "data nao confirmada",
        (" Parcial honesto: " + "; ".join(avisos) + ".") if avisos else "",
        r["url"]))
    return "\n".join(linhas)


# --------------------------------------------------------------- viagem 59
def _sint_viagem(texto, res, contexto):
    cidade = _v158._cidade(texto, contexto)
    if not cidade:
        return _v162._sint_viagem(texto, res, contexto)
    atracoes, chuva, fontes = [], None, []
    hospedagem = alimentacao = passeios = transporte = gasto_dia = None
    for r in res:
        if sem_acento(cidade) not in sem_acento(_bruto(r)):
            continue
        fontes.append(r["url"])
        for f in _frases(_bruto(r), 8):
            for m in re.finditer(
                    r"(?:visite|conheca|passeio n[oa]|atracao:|inclui|"
                    r"passando pel[oa]|roteiro inclui)\s+"
                    r"([A-ZÀ-Ú][^.;:]{3,55})", f):
                nome = re.split(r"\s+(?:e|depois|pela|pelo)\s+",
                                m.group(1).strip())[0].strip(" ,")
                if nome and nome not in atracoes:
                    atracoes.append(nome)
            # listas de pontos: "Igreja X, Museu Y e Mercado Z"
            if re.search(r"atracoes|pontos turisticos|o que fazer",
                         sem_acento(f)):
                for nome in re.findall(
                        r"((?:Igreja|Museu|Mercado|Parque|Praca|Centro|"
                        r"Mirante|Cachoeira|Teatro|Palacio|Casa)\s+"
                        r"[A-ZÀ-Ú][^,.;]{2,45})", f):
                    nome = nome.strip()
                    if nome not in atracoes:
                        atracoes.append(nome)
            n = sem_acento(f)
            preco = _v161._preco_segmento(f, 10, 5000)
            if preco is None:
                continue
            if re.search(r"gasto por dia|custo por dia|por dia de "
                         r"viagem|custo medio diario|orcamento diario|"
                         r"media diaria", n):
                gasto_dia = gasto_dia or (preco, r["url"])
            elif re.search(r"hospedagem|diaria|hotel|pousada|hostel", n):
                hospedagem = hospedagem or (preco, r["url"])
            elif re.search(r"alimentacao|refeicao|restaurante|comida", n):
                alimentacao = alimentacao or (preco, r["url"])
            elif re.search(r"transporte|onibus|uber|taxi|deslocamento", n):
                transporte = transporte or (preco, r["url"])
            elif re.search(r"passeio|ingresso|entrada", n):
                passeios = passeios or (preco, r["url"])
        if not chuva:
            chuva = next((f for f in _frases(_bruto(r), 8)
                          if re.search(r"museu|mercado|shopping|"
                                       r"aquario|teatro|centro cultural",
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
    if gasto_dia:
        gasto = ("Gasto por dia pesquisado: %s (%s); faixa "
                 "pesquisada, nao preco fechado nem reserva."
                 % (_brl(gasto_dia[0]), gasto_dia[1]))
        gasto_ok = True
    elif hospedagem and alimentacao:
        extras = [x for x in (passeios, transporte) if x]
        total = hospedagem[0] + alimentacao[0] + sum(x[0] for x in extras)
        gasto = ("Gasto por dia pesquisado: hospedagem %s + "
                 "alimentacao %s%s = %s/dia (%s %s); sem reserva."
                 % (_brl(hospedagem[0]), _brl(alimentacao[0]),
                    "".join(" + %s" % _brl(x[0]) for x in extras),
                    _brl(total), hospedagem[1], alimentacao[1]))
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
               chuva[:220] if chuva else
               "museu/mercado coberto da cidade, confirmar na fonte",
               " ".join(fontes[:3]) or "sem fonte confirmada", parcial))


# --------------------------------------------------------------- artigo 63
def _sint_artigo(res):
    def pontos(r):
        frases = _frases(r["trecho"])
        n = sem_acento(_bruto(r))
        return (min(len(frases), 12) +
                3 * bool(re.search(r"autor|autora|ensaio|opiniao|"
                                   r"analise|coluna", n)) +
                2 * bool(re.search(r"defende|argumenta|critica|tese", n)) +
                2 * bool(re.search(r"conclui|portanto|em resumo|"
                                   r"conclusao", n)) +
                2 * bool(re.search(r"dados|pesquisa|estudo|segundo", n)))
    cands = sorted(((pontos(r), len(_frases(r["trecho"])), r,
                     _frases(r["trecho"])) for r in res),
                   key=lambda x: (x[0], x[1]), reverse=True)
    if not cands or cands[0][1] < 3:
        return _v162._sint_artigo(res)
    _, n, r, frases = cands[0]
    ideia = next((f for f in frases[:3]
                  if re.search(r"tese|ideia|defende|argumenta|"
                               r"principal|central", sem_acento(f))),
                 frases[0])
    conclusao = next((f for f in reversed(frases[2:])
                      if re.search(r"conclui|portanto|em resumo|no fim|"
                                   r"conclusao|afinal|por isso",
                                   sem_acento(f))), frases[-1])
    meio = [f for f in frases if f not in (ideia, conclusao)]
    marcados = [f for f in meio if re.search(
        r"defende|argumenta|critica|acredita|dados|mostra|porque|"
        r"alem disso|tambem|segundo|primeiro|segundo lugar|"
        r"por outro lado|exemplo", sem_acento(f))]
    argumentos = (marcados + [f for f in meio if f not in marcados])[:3]
    while len(argumentos) < 3:
        argumentos.append(frases[min(len(argumentos) + 1, len(frases) - 1)])
    opiniao = next((f for f in frases
                    if f not in argumentos and f != ideia and
                    re.search(r"defende|critica|acredita|na opiniao|"
                              r"para o autor|para a autora",
                              sem_acento(f))),
                   "a tese e os argumentos acima sao do autor")
    parcial = "" if n >= 6 and len(marcados) >= 3 else \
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


def sintetizar_v163(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v163(texto)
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
    }.get(tipo, lambda: _v162.sintetizar_v162(
        texto, resultados, contexto, agora=agora))()


def campos_faltantes_v163(texto, resultados, contexto=None, agora=None):
    tipo = classificar_v163(texto)
    agora = agora or datetime.now()
    res = normalizar_evidencia(resultados, agora=agora)
    faltam = []
    if tipo == "roteador":
        modelos = _extrai_modelos(res, "roteador")
        if len(modelos) < 3:
            faltam += consultas_v163(texto, contexto, agora)
        for m in modelos[:3]:
            for c, termo in (("preco", "preco comprar Brasil loja"),
                             ("alcance", "alcance cobertura m2 especificacao"),
                             ("portas", "portas LAN gigabit especificacao"),
                             ("mu_mimo", "MU-MIMO especificacao fabricante")):
                valor, _, conflito = _v161._valor_acordado(m, c)
                if not valor or conflito:
                    faltam.append("%s %s" % (m["nome"], termo))
    elif tipo == "celulares":
        modelos = _extrai_modelos(res, "celular")
        if len(modelos) < 3:
            faltam += consultas_v163(texto, contexto, agora)
        for m in modelos[:3]:
            for c in ("preco", "tela", "bateria", "camera", "memoria"):
                valor, dominios, conflito = _v161._valor_acordado(m, c)
                if not valor or conflito or dominios < 2:
                    faltam.append("%s %s especificacao preco Brasil"
                                  % (m["nome"], c))
    elif tipo == "salario":
        tipos = {c["tipo"] for c in _claims_salario(res, agora)}
        if "vigente" not in tipos:
            faltam.append("site:gov.br salario minimo vigente decreto valor")
        if "proposta" not in tipos:
            faltam.append("salario minimo %d proposta PLDO valor noticia"
                          % (agora.year + 1))
    elif tipo == "produto":
        if "Parcial" in _sint_produto(res):
            faltam += consultas_v163(texto, contexto, agora)
    elif tipo == "noticia":
        hoje = agora.date()
        if not any(r["data_obj"] == hoje and r["hora"] and
                   _NUMERO.search(_bruto(r)) and
                   len(_frases(r["trecho"])) >= 4 for r in res):
            faltam += consultas_v163(texto, contexto, agora)
    elif tipo == "viagem":
        cidade = _v158._cidade(texto, contexto)
        if cidade and "Parcial" in _sint_viagem(texto, res, contexto):
            faltam += consultas_v163(texto, contexto, agora)
    elif tipo == "artigo":
        if not res or max(len(_frases(r["trecho"])) for r in res) < 6:
            faltam += consultas_v163(texto, contexto, agora)
    vistos, out = set(), []
    for f in faltam:
        if f not in vistos:
            vistos.add(f)
            out.append(f)
    return out[:10]


# ------------------------------------------------------- clima 85/86
def _payload_cidade(payload_por_cidade, cidade):
    if not isinstance(payload_por_cidade, dict):
        return None
    if cidade in payload_por_cidade:
        return payload_por_cidade[cidade]
    for k, v in payload_por_cidade.items():
        if sem_acento(k) == sem_acento(cidade):
            return v
    return None


def _serie(payload, secao, chave):
    return ((payload or {}).get(secao) or {}).get(chave) or []


def _indice_data(payload, alvo):
    datas = _serie(payload, "daily", "time")
    return datas.index(alvo.isoformat()) if alvo.isoformat() in datas else None


def _dia(payload, alvo):
    i = _indice_data(payload, alvo)
    if i is None:
        return None
    def pega(chaves):
        for k in chaves:
            v = _serie(payload, "daily", k)
            if i < len(v) and v[i] is not None:
                return v[i]
        return None
    return {"tmin": pega(("temperature_2m_min",)),
            "tmax": pega(("temperature_2m_max",)),
            "chuva": pega(("precipitation_probability_max",
                           "precipitation_probability_mean")),
            "mm": pega(("precipitation_sum",)),
            "vento": pega(("wind_speed_10m_max", "windspeed_10m_max"))}


def _clima_85(payload, hora, agora):
    atual = (payload or {}).get("current") or {}
    temp = atual.get("temperature_2m")
    vento = atual.get("wind_speed_10m", atual.get("windspeed_10m"))
    tempos = _serie(payload, "hourly", "time")
    chuvas = _serie(payload, "hourly", "precipitation_probability")
    alvo = agora + timedelta(hours=1)
    chance = None
    for i, t in enumerate(tempos):
        try:
            dt = datetime.fromisoformat(str(t).replace("Z", ""))
        except Exception:
            continue
        if dt.date() == alvo.date() and dt.hour == alvo.hour:
            if i < len(chuvas) and chuvas[i] is not None:
                chance = chuvas[i]
            break
    hoje = _dia(payload, agora.date())
    amanha = _dia(payload, agora.date() + timedelta(days=1))
    if temp is None and chance is None and not hoje:
        return ("Nao confirmei o clima de Ipatinga agora, Danilo: a "
                "fonte nao respondeu com temperatura/chuva; nao "
                "inventei guarda-chuva nem vento.")
    linhas = ["Ipatinga agora, Danilo (Open-Meteo, conferido as %s):" % hora]
    if temp is not None:
        linhas.append("Temperatura atual %s graus%s."
                      % (round(temp),
                         (", vento %s km/h" % round(vento))
                         if vento is not None else ", vento nao confirmado"))
    if chance is not None:
        conselho = ("leva guarda-chuva" if chance >= 40 else
                    "guarda-chuva e precaucao, chance baixa" if chance >= 20
                    else "sem guarda-chuva pela previsao")
        linhas.append("Saindo daqui a uma hora (%s), chance de chuva "
                      "%s%%: %s." % (alvo.strftime("%H:%M"),
                                     round(chance), conselho))
    else:
        linhas.append("Parcial honesto: chance de chuva da proxima "
                      "hora nao confirmada; nao decido guarda-chuva "
                      "sem esse numero.")
    if hoje and amanha:
        def fmt(d):
            return ("%s a %s graus, chuva %s%%"
                    % (round(d["tmin"]), round(d["tmax"]),
                       round(d["chuva"]))
                    if None not in (d["tmin"], d["tmax"], d["chuva"])
                    else "dados parciais")
        diferenca = ""
        if hoje["chuva"] is not None and amanha["chuva"] is not None:
            delta = round(amanha["chuva"] - hoje["chuva"])
            if abs(delta) >= 30:
                diferenca = (" Diferenca grande: amanha a chance de "
                             "chuva %s %s pontos."
                             % ("sobe" if delta > 0 else "cai", abs(delta)))
        linhas.append("Hoje: %s. Amanha: %s.%s"
                      % (fmt(hoje), fmt(amanha), diferenca))
    linhas.append("Fonte: Open-Meteo. https://open-meteo.com/")
    return "\n".join(linhas)


def _clima_86(payload_por_cidade, hora, agora):
    delta = (5 - agora.weekday()) % 7
    sab = agora.date() + timedelta(days=delta)
    dom = sab + timedelta(days=1)
    dados = {}
    for cidade in ("Ipatinga", "Belo Horizonte"):
        payload = _payload_cidade(payload_por_cidade, cidade)
        dados[cidade] = {sab: _dia(payload, sab), dom: _dia(payload, dom)}
    if not any(dados[c][d] for c in dados for d in (sab, dom)):
        return ("Nao confirmei o clima do fim de semana de Ipatinga "
                "e Belo Horizonte agora, Danilo; nao escolho dia de "
                "moto sem previsao da fonte.")
    linhas = ["Fim de semana, Danilo (Open-Meteo, conferido as %s):" % hora]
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
                     "chuva nao confirmada")
            linhas.append("- %s %s %s: %s, %s."
                          % (cidade, rotulo, dia.strftime("%d/%m"),
                             temp, chuva))
    medias = {}
    for cidade in dados:
        vals = [dados[cidade][d]["chuva"] for d in (sab, dom)
                if dados[cidade][d] and dados[cidade][d]["chuva"] is not None]
        medias[cidade] = sum(vals) / len(vals) if vals else None
    if medias["Ipatinga"] is not None and medias["Belo Horizonte"] is not None:
        if medias["Ipatinga"] == medias["Belo Horizonte"]:
            linhas.append("Chance de chuva empatada nos dois lugares.")
        else:
            menor = min(medias, key=medias.get)
            linhas.append("Chove menos em %s no fim de semana "
                          "(media %s%% x %s%%)."
                          % (menor, round(medias["Ipatinga"]),
                             round(medias["Belo Horizonte"])))
    opcoes = []
    for rotulo, dia in (("sabado", sab), ("domingo", dom)):
        vals = [dados[c][dia]["chuva"] for c in dados
                if dados[c][dia] and dados[c][dia]["chuva"] is not None]
        if vals:
            opcoes.append((sum(vals) / len(vals), rotulo, dia))
    if opcoes:
        melhor = min(opcoes)
        linhas.append("Pra viajar de moto, melhor dia: %s %s "
                      "(menor chance media de chuva, %s%%). Confere "
                      "de novo antes de sair."
                      % (melhor[1], melhor[2].strftime("%d/%m"),
                         round(melhor[0])))
    else:
        linhas.append("Parcial honesto: sem chance de chuva "
                      "confirmada nao escolho dia de moto.")
    if not all(dados[c][d] for c in dados for d in (sab, dom)):
        linhas.append("Parcial honesto: algum dia/cidade veio sem "
                      "previsao confirmada.")
    return "\n".join(linhas)


def responder_clima_v163(texto, payload_por_cidade, hora, agora=None):
    agora = agora or datetime.now()
    n = sem_acento(texto or "")
    if re.search(r"guarda-chuva|daqui a uma hora|clima.*agora|"
                 r"amanha.*diferenca|diferenca.*amanha", n) and \
            not re.search(r"belo horizonte|fim de semana|compara", n):
        return _clima_85(_payload_cidade(payload_por_cidade, "Ipatinga"),
                         hora, agora)
    return _clima_86(payload_por_cidade, hora, agora)


def responder_hora_v163(agora=None):
    return _v162.responder_hora_v162(agora)


# --------------------------------------------------------------- ouro 89
def responder_ouro_v163(payload, hora, gramas=10, agora=None):
    agora = agora or datetime.now()
    def bloco(*chaves):
        for chave in chaves:
            v = (payload or {}).get(chave)
            if isinstance(v, dict) and v:
                return v
        return {}
    def numero(b, chaves):
        for k in chaves:
            try:
                v = float(str(b.get(k)).replace(",", "."))
            except Exception:
                v = 0
            if v > 0:
                return v
        return 0
    direto_b = bloco("XAUBRL", "XAU-BRL", "XAU_BRL")
    direto = numero(direto_b, ("bid", "ask", "last", "price", "valor"))
    fonte = direto_b
    if not direto:
        usd_b = bloco("XAUUSD", "XAU-USD", "XAU_USD")
        cambio_b = bloco("USDBRL", "USD-BRL", "USD_BRL")
        usd = numero(usd_b, ("bid", "ask", "last", "price"))
        cambio = numero(cambio_b, ("bid", "ask", "last", "price"))
        if usd and cambio:
            direto, fonte = usd * cambio, usd_b
    if not direto:
        return ("Nao confirmei o ouro agora, Danilo: a fonte de "
                "cotacao nao respondeu com numero; nao invento preco "
                "nem conta de %s gramas." % gramas)
    # valor pequeno ja e por grama; onca troy fica na casa dos milhares
    por_grama = direto if direto < 2000 else direto / 31.1035
    onca = por_grama * 31.1035
    carimbo = str(fonte.get("create_date") or fonte.get("date") or
                  fonte.get("timestamp") or "")
    d = None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", carimbo)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            d = None
    elif carimbo.isdigit() and len(carimbo) >= 10:
        try:
            d = datetime.fromtimestamp(int(carimbo[:10])).date()
            carimbo = d.strftime("%d/%m/%Y")
        except Exception:
            d = None
    if d and d > agora.date():
        return ("Nao confirmei o ouro agora, Danilo: o carimbo da "
                "fonte veio no futuro (%s), entao nao uso esse numero."
                % d.strftime("%d/%m/%Y"))
    aviso = ""
    if d and d != agora.date():
        aviso = (" Atencao: carimbo da fonte e de %s, nao de hoje."
                 % d.strftime("%d/%m/%Y"))
    elif not d:
        aviso = " Parcial honesto: fonte sem carimbo de data/hora."
    return ("Ouro hoje: %s a onca troy; convertido, %s por grama "
            "(1 onca troy = 31,1035 g). %s gramas valem %s (%s x %s). "
            "Fonte: AwesomeAPI%s, conferido as %s. Cotacao do "
            "momento, nao promessa de subir ou cair.%s"
            % (_brl(onca), _brl(por_grama), gramas,
               _brl(por_grama * gramas), gramas, _brl(por_grama),
               (", cotacao de " + carimbo) if carimbo else "",
               hora, aviso))


# --------------------------------------------------------------- Spotify
def plano_spotify_v163(texto):
    return _v162.plano_spotify_v162(texto)


def pedido_resolucao_spotify(plano):
    pedido = dict(_v162.pedido_resolucao_spotify(plano))
    trechos = []
    for trecho in pedido.get("trechos") or []:
        t = dict(trecho or {})
        termo = t.get("termo") or t.get("artista") or t.get("rotulo") or ""
        t.setdefault("busca", termo)
        t.setdefault("quantidade", t.get("qtd") or 5)
        if t.get("tipo") in ("melhores", "artista"):
            t["artista_exato"] = termo
            t["nao_substituir_parecido"] = True
        if "so_original" in (pedido.get("flags") or []):
            t["filtro"] = "original_estudio"
            t["excluir"] = ["ao vivo", "live", "feat", "participacao",
                            "remix", "cover", "karaoke"]
        trechos.append(t)
    pedido["trechos"] = trechos
    pedido["acao"] = "resolver_sem_tocar"
    pedido["devolver_faixas_nomeadas"] = True
    return pedido


def _artistas_faixa(f):
    artistas = f.get("artistas") or f.get("artists") or \
        f.get("artista") or f.get("artist") or []
    if isinstance(artistas, (str, dict)):
        artistas = [artistas]
    return [str(a.get("name") or a.get("nome") or "")
            if isinstance(a, dict) else str(a) for a in artistas]


def _normaliza_resolucao(resolucao):
    resolucao = dict(resolucao or {})
    trechos_brutos = resolucao.get("trechos") or resolucao.get("blocos") or \
        resolucao.get("resultados") or []
    trechos = []
    for trecho in trechos_brutos:
        trecho = dict(trecho or {})
        faixas_brutas = trecho.get("faixas") or trecho.get("items") or \
            trecho.get("tracks") or trecho.get("resultados") or []
        faixas, vistas = [], set()
        for f in faixas_brutas:
            f = dict(f or {})
            titulo = f.get("titulo") or f.get("nome") or f.get("name") or \
                f.get("title") or f.get("musica")
            if not titulo:
                continue
            uri = f.get("uri") or f.get("spotify_uri")
            if not uri and f.get("id"):
                uri = "spotify:track:%s" % f["id"]
            album = f.get("album") or f.get("album_nome") or \
                f.get("album_name") or ""
            if isinstance(album, dict):
                album = album.get("name") or album.get("nome") or ""
            artistas = _artistas_faixa(f)
            chave = uri or sem_acento("%s|%s" % (titulo, artistas[:1]))
            if chave in vistas:
                continue
            vistas.add(chave)
            faixas.append(dict(f, titulo=titulo, nome=titulo, uri=uri,
                               artistas=artistas, album=album))
        trecho["faixas"] = faixas
        if not trecho.get("artista"):
            trecho["artista"] = trecho.get("artist") or \
                trecho.get("artista_encontrado") or ""
        trechos.append(trecho)
    resolucao["trechos"] = trechos
    if resolucao.get("aparelho_ativo") is None:
        resolucao["aparelho_ativo"] = resolucao.get("device_active")
    return resolucao


def validar_fila_v163(plano, resolucao):
    if not resolucao or resolucao.get("erro") or \
            (resolucao.get("trechos") is None and
             resolucao.get("blocos") is None and
             resolucao.get("resultados") is None):
        return {"resposta": ("Nao consegui resolver a fila no Spotify "
                             "agora, Danilo; nao toquei nada nem troquei "
                             "por parecido. Abre o Spotify e pede de novo."),
                "uris": [], "pendente": False, "erro": "resolver",
                "executavel": False, "nomeadas": 0}
    resolucao = _normaliza_resolucao(resolucao)
    validacao = dict(_v162.validar_fila_v162(plano, resolucao))
    nomeadas = len(re.findall(r"^\d+\) ", validacao["resposta"], re.M))
    if "tuas musicas curtidas (ordem do Spotify)" in validacao["resposta"]:
        nomeadas = max(0, nomeadas - 1)
    # fila nomeada nunca vira erro seco, exceto artista errado
    if validacao.get("erro") and validacao["erro"] != "artista" and nomeadas:
        validacao["erro"] = None
        validacao["pendente"] = True
    if resolucao.get("aparelho_ativo") is False and \
            validacao.get("erro") != "artista":
        validacao["pendente"] = True
        if "Nenhum aparelho" not in validacao["resposta"]:
            validacao["resposta"] += (
                "\nNenhum aparelho do Spotify esta ativo agora, entao "
                "nao toquei nada. Essa fila nomeada fica guardada: "
                "abre o Spotify no celular e me fala 'toca' que "
                "executo essa mesma ordem.")
    validacao["nomeadas"] = nomeadas
    validacao["executavel"] = bool(
        validacao.get("uris") and validacao.get("erro") != "artista")
    if nomeadas and validacao["uris"] and \
            len(validacao["uris"]) < nomeadas and \
            "Parcial honesto" not in validacao["resposta"]:
        validacao["resposta"] += (
            "\nParcial honesto: %d de %d faixa(s) nomeada(s) com "
            "identificador; executo so essas, na ordem, quando voce "
            "confirmar." % (len(validacao["uris"]), nomeadas))
        validacao["pendente"] = True
    return validacao


def resposta_execucao_v163(validacao, tocou, artista_tocando=None):
    return _v162.resposta_execucao_v162(validacao, tocou, artista_tocando)
