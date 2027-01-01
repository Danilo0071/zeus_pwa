"""Busca com localizacao no Zeus v35 (integracao v134, ordem Danilo 31/12).

Pedido local (chaveiro/guincho/joalheria-ouro/aluguel/casa/farmacia/
mecanica perto, menor preco local ou cidade citada, qualquer cidade):
- sem cidade e sem coordenadas: servidor devolve acao pedir_localizacao;
  cliente pede geolocation em tempo real (permissao do aparelho,
  maximumAge:0). Coordenadas so nesta requisicao, nunca salvam.
- negou/indisponivel: cliente pergunta a cidade digitada (fallback).
- resultado so com fonte+link conferiveis; distancia/preco so se
  conferidos na fonte. Sem fonte = honesto, nunca inventa.
- Facebook: so area publica ou login autorizado do Danilo, sem burlar.
"""
import math
import re
import unicodedata


def _norm(t):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


_CATEGORIAS = {
    "chaveiro": ("chaveiro", "chaveiros"),
    "guincho": ("guincho", "guinchos", "reboque"),
    "joalheria_ouro": ("joalheria", "joalherias", "olheira", "olheiras"),
    "aluguel": ("aluguel", "alugueis", "alugar", "aluga", "alugando"),
    "casa_venda": ("casa a venda", "casas a venda", "casa pra vender",
                   "comprar casa", "casa para comprar"),
    "farmacia": ("farmacia", "farmacias", "drogaria"),
    "mecanica": ("mecanica", "oficina mecanica"),
}
_PROXIMIDADE = ("proximo", "proximos", "perto", "perto de mim",
                "onde eu estiver", "onde eu estou", "onde eu to",
                "minha localizacao", "aqui perto", "na regiao",
                "mais perto", "de madrugada")
_MENOR_PRECO = ("menor preco", "melhor preco", "mais barato",
                "mais barata", "preco menor", "onde ta mais barato",
                "onde esta mais barato")
# Bairros que Danilo cita (Ipatinga): bairro nao e cidade.
_BAIRROS_IPATINGA = {"betania": "Betânia", "vagalume": "Vagalume",
                     "residencial betania": "Residencial Betânia",
                     "taubas": "Taúbas", "vila celeste": "Vila Celeste",
                     "itamaraty": "Itamaraty", "av gerasa": "Av. Gerasa",
                     "avenida gerasa": "Av. Gerasa"}
_VERBO_BUSCA = ("busca", "buscar", "procura", "procurar", "acha", "achar",
                "quero", "preciso", "me mostra", "me diz", "onde tem",
                "onde fica", "varre", "pesquisa", "pesquisar", "trancado",
                "quebrou", "plantao")
_CIDADES_CONHECIDAS = {
    "santana do paraiso": "Santana do Paraíso", "ipatinga": "Ipatinga",
    "timoteo": "Timóteo", "coronel fabriciano": "Coronel Fabriciano",
    "belo horizonte": "Belo Horizonte",
    "governador valadares": "Governador Valadares"}


def _cidade_citada(texto_original, t_norm):
    for c, nome in _CIDADES_CONHECIDAS.items():
        if c in t_norm:
            return nome
    # qualquer cidade: "em Timoteo", "no Rio de Janeiro", "na Serra"
    # (capitalizada no texto original, 1-4 palavras, sem verbo comum)
    m = re.search(
        r"\b(?:em|no|na)\s+([A-ZÀ-Ú][a-zà-ú]+"
        r"(?:\s+(?:de|do|da|dos|das)\s+[A-ZÀ-Ú][a-zà-ú]+"
        r"|\s+[A-ZÀ-Ú][a-zà-ú]+){0,3})",
        texto_original or "")
    if m:
        cand = m.group(1).strip()
        if _norm(cand) not in ("casa", "frente", "cima", "baixo", "geral"):
            return cand
    return None


def intencao_busca_local(texto):
    """Dict categoria/precisa_localizacao/cidade/preco_max/menor_preco
    ou None. So pedido de busca local de verdade: conceitual
    ('o que e aluguel?') nao entra."""
    t = _norm(texto)
    categoria = None
    for nome, termos in _CATEGORIAS.items():
        if any(x in t for x in termos):
            categoria = nome
            break
    if categoria is None and "ouro" in t and any(
            p in t for p in _MENOR_PRECO + ("preco", "comprar", "vender")):
        categoria = "joalheria_ouro"
    if categoria is None and any(p in t for p in _MENOR_PRECO):
        # cotidiano: "melhor preco de TV/geladeira" e busca de preco,
        # nao calculo nem conversa; produto vai no texto enriquecido.
        categoria = "melhor_preco"
    if not categoria:
        return None
    bairros = [nome for chave, nome in _BAIRROS_IPATINGA.items()
               if chave in t]
    cidade = _cidade_citada(texto, t)
    if cidade in bairros:
        cidade = None  # "no Betania" e bairro, nao cidade
    if bairros and not cidade:
        cidade = "Ipatinga"  # bairros citados sao de Ipatinga (Danilo)
    proximidade = any(p in t for p in _PROXIMIDADE)
    menor = any(p in t for p in _MENOR_PRECO)
    verbo = any(v in t for v in _VERBO_BUSCA)
    preco_max = None
    m = re.search(r"ate\s+(?:r\$\s*)?(\d[\d.]*)\s*(mil)?", t)
    if m and categoria in ("casa_venda", "aluguel"):
        valor = int(m.group(1).replace(".", ""))
        # aluguel "ate 1500" e R$1.500 (antes virava 1,5 milhao);
        # so multiplica com "mil" explicito ou casa_venda "ate 180".
        preco_max = valor * 1000 if (m.group(2) or
                                     (categoria == "casa_venda"
                                      and valor < 10000)) else valor
    # pedido local de verdade, nao conceitual nem conversa solta
    if not (proximidade or menor or cidade or preco_max or verbo
            or categoria in ("chaveiro", "guincho")):
        return None
    if re.search(r"^(zeus,?\s*)?(o que e|o que significa|como funciona)\b", t):
        return None
    # Cotidiano2: melhor preco de produto (TV) e busca online,
    # nao pede GPS; localizacao so proximidade/servico local.
    precisa = (not cidade) and (proximidade
                                 or categoria in ("chaveiro", "guincho",
                                                  "farmacia"))
    return {"categoria": categoria, "precisa_localizacao": bool(precisa),
            "cidade": cidade, "bairros": bairros,
            "preco_max": preco_max, "menor_preco": menor}


def pedido_localizacao_cliente(intencao=None):
    """Contrato com o cliente v35: pedir geolocation com permissao."""
    return {"acao": "pedir_localizacao", "tempo_real": True,
            "categoria": (intencao or {}).get("categoria"),
            "motivo": "achar opcoes perto de onde voce esta agora",
            "uso": "coordenadas so para esta busca, nao salvam",
            "fallback": "se negar, pergunto a cidade e busco por ela"}


def montar_consultas(intencao, coords=None, cidade_digitada=None):
    """Consultas de varredura publica; Facebook so publico/autorizado."""
    cat = intencao["categoria"].replace("_", " ")
    onde = cidade_digitada or intencao.get("cidade")
    if coords and not onde:
        onde = "perto de %.5f,%.5f" % (coords[0], coords[1])
    bairros = intencao.get("bairros") or []
    base = ("%s %s %s" % (cat, " ".join(bairros), onde or "")).strip()
    consultas = [base]
    for bairro in bairros:
        consultas.append(("%s %s %s" % (cat, bairro, onde or "")).strip())
    if intencao["categoria"] in ("aluguel", "casa_venda"):
        teto = intencao.get("preco_max")
        consultas += ["%s facebook marketplace publico" % base,
                      ("%s imoveis %s" % (cat, ("ate %d" % teto) if teto else "")).strip()]
    if intencao.get("menor_preco"):
        consultas.append("%s menor preco" % base)
    return [c.strip() for c in consultas if c.strip()]


def distancia_km(a, b):
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return round(2 * r * math.asin(math.sqrt(h)), 1)


def formatar_resultados(resultados, coords=None):
    """So mostra distancia/preco/link se vierem conferidos da fonte."""
    linhas = []
    for r in resultados:
        if not r.get("fonte") or not r.get("link"):
            continue  # sem fonte/link verificavel nao entra
        linha = "- %s (%s) %s" % (r["nome"], r["fonte"], r["link"])
        if coords and r.get("coords"):
            linha += " | %.1f km" % distancia_km(coords, r["coords"])
        if r.get("preco_conferido"):
            linha += " | R$ %s (conferido na fonte)" % r["preco_conferido"]
        linhas.append(linha)
    if not linhas:
        return ("Busquei mas nao achei resultado com fonte e link "
                "conferiveis agora. Nao vou inventar nome, preco nem "
                "distancia.")
    return "\n".join(linhas)


def texto_busca_local(texto, intencao, coords=None, cidade_digitada=None):
    """Pedido enriquecido p/ a pesquisa agente: cidade/coords entram,
    com trava de fonte/link e sem inventar distancia/preco."""
    onde = cidade_digitada or intencao.get("cidade")
    partes = [texto.strip()]
    if onde and _norm(onde) not in _norm(texto):
        partes.append("em %s" % onde)
    if coords and not onde:
        partes.append("perto das coordenadas %.5f,%.5f" % (coords[0], coords[1]))
    if intencao.get("bairros"):
        partes.append("nos bairros %s" % " e ".join(intencao["bairros"]))
    if intencao.get("preco_max"):
        partes.append("ate R$ %d" % intencao["preco_max"])
    if intencao["categoria"] == "melhor_preco":
        partes.append("Compara o mesmo produto em lojas diferentes, "
                      "mostra o menor preco conferido com link da "
                      "pagina do produto e diz onde e mais barato; "
                      "preco so se conferido na fonte.")
    partes.append(
        "Mostra so resultado com fonte e link clicavel da pagina certa; "
        "preco, endereco, telefone e distancia so se conferidos na fonte "
        "(endereco/telefone so se duas fontes concordarem); sem fonte "
        "conferivel, diz que nao confirmou em vez de inventar.")
    if intencao["categoria"] in ("aluguel", "casa_venda"):
        partes.append("Varre Facebook publico e sites de imoveis.")
    return " ".join(partes)


# --- v180 (Hefesto d80f4271): busca real com reserva -----------------
# Vivo v179: musica 2/4, TV/aluguel sem fonte/link. Causas: consulta
# longa na reserva (Bing/DDG voltam vazios), sequencial lento, ranking
# generico zerava aluguel ("Bethania" do portal != "Betania" falado,
# "alugueis" != "aluguel") e nenhum portal direto de reserva.
# Correcao pura/testavel aqui; rede fica no servidor.

import urllib.parse as _urlparse

# Portal escreve Bethania com h; Danilo fala Betania.
_VARIANTES_BAIRRO = {"betania": ("betania", "bethania"),
                     "residencial betania": ("residencial betania",
                                             "residencial bethania")}
_LOJAS_PRECO = ("mercadolivre", "amazon.com.br", "magazineluiza",
                "casasbahia", "fastshop", "kabum", "zoom.com.br",
                "buscape", "americanas", "shoptime", "ponto", "extra.com.br")
_PORTAIS_IMOVEL = ("chavesnamao", "olx.com.br", "vivareal", "zapimoveis",
                   "quintoandar", "imovelweb", "rentberry", "netimoveis")
_INSTRUCAO = set(
    "zeus pesquisa pesquisar busca buscar procura procurar acha achar "
    "melhor menor preco precos hoje agora mostra mostrar opcoes opcao "
    "link links fonte fontes onde tirou sem inventar inventa me pra "
    "para mim quero queria preciso pode ajuda diz fala traz traga "
    "compara comparar comprar compra loja lojas brasil reais real "
    "cada um uma uns umas o a os as de do da dos das em no na nos nas por pelo pela "
    "com que se ao aos e ou ta esta onde tem".split())


def _norm_bairro(t):
    return _norm(t).replace("bethania", "betania")


def produto_extraido(texto):
    """Produto da frase falada, sem a instrucao: 'melhor preco de TV
    50 polegadas, sem inventar, traz link' -> 'tv 50 polegadas'."""
    termos = []
    for w in re.findall(r"[a-z0-9][a-z0-9\-]{0,}", _norm(texto)):
        if w in _INSTRUCAO or w in termos:
            continue
        termos.append(w)
        if len(termos) >= 6:
            break
    produto = " ".join(termos).strip()
    if re.search(r"\btv\b|televisor|televisao", produto) \
            and "smart" not in produto:
        produto = ("smart " + produto).strip()
    return produto or "produto"


def consultas_reserva(texto, intencao, cidade_digitada=None):
    """Consultas CURTAS e direcionadas p/ reserva sem chave.
    Frase longa inteira volta vazia no Bing/DDG (provado 31/12)."""
    cat = intencao.get("categoria")
    cidade = cidade_digitada or intencao.get("cidade") or ""
    bairros = intencao.get("bairros") or []
    teto = intencao.get("preco_max")
    consultas = []
    if cat == "melhor_preco":
        produto = produto_extraido(texto)
        consultas = [
            "%s preco comprar brasil" % produto,
            "site:mercadolivre.com.br %s" % produto,
            "site:zoom.com.br %s preco" % produto,
            "site:amazon.com.br %s" % produto,
            "site:magazineluiza.com.br %s" % produto,
            "%s menor preco loja" % produto,
        ]
    elif cat in ("aluguel", "casa_venda"):
        verbo = "aluguel" if cat == "aluguel" else "casa a venda"
        for bairro in bairros:
            variantes = _VARIANTES_BAIRRO.get(_norm(bairro), (_norm(bairro),))
            for variante in variantes:
                consultas.append("%s %s %s" % (verbo, variante, cidade))
            consultas.append("site:chavesnamao.com.br %s %s %s"
                             % (verbo, variantes[-1], cidade))
        consultas += [
            "%s %s %s" % (verbo, " ".join(bairros), cidade),
            "site:olx.com.br %s %s %s" % (verbo, cidade,
                                           " ".join(bairros)),
            "site:vivareal.com.br %s %s" % (verbo, cidade),
            "%s %s %s" % (verbo, cidade,
                          ("ate %d" % teto) if teto else ""),
        ]
    else:
        consultas = montar_consultas(intencao, cidade_digitada=cidade_digitada)
    saida = []
    for c in consultas:
        c = re.sub(r"\s+", " ", c).strip()
        if c and c not in saida:
            saida.append(c)
    return saida


def precos_rs(texto):
    """Precos R$ do texto, sem parcela ('12x R$ 161') nem condominio."""
    vals = []
    for m in re.finditer(
            r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{2})?|[0-9]+(?:,[0-9]{2})?)",
            texto or ""):
        antes = (texto or "")[max(0, m.start() - 18):m.start()].lower()
        if re.search(r"\d+\s*x\s*(de\s*)?$", antes):
            continue  # parcela, nao preco cheio
        if "condominio" in _norm(antes) or "iptu" in _norm(antes):
            continue
        try:
            v = float(m.group(1).replace(".", "").replace(",", "."))
        except Exception:
            continue
        if 1 <= v <= 1000000 and v not in vals:
            vals.append(v)
    return vals


def preco_principal(texto):
    """Preco cheio mais provavel: primeiro sem parcela; 'de R$ X por
    R$ Y' fica Y (o menor dos dois quando so ha o par de/por)."""
    vals = precos_rs(texto)
    if not vals:
        return None
    if len(vals) >= 2 and re.search(r"\bde\s*R\$", texto or ""):
        return min(vals[:2])
    return vals[0]


def filtrar_e_ordenar(resultados, intencao, texto=""):
    """Relevancia da categoria, nao ranking generico: aluguel exige
    imovel+cidade/bairro (Bethania=Betania), teto respeitado quando
    o preco aparece, temporada/Airbnb fora; preco exige produto no
    titulo/trecho, loja sobe, menor preco primeiro."""
    cat = intencao.get("categoria")
    cidade = _norm(intencao.get("cidade") or "")
    bairros = [_norm(b) for b in (intencao.get("bairros") or [])]
    teto = intencao.get("preco_max")
    produto = produto_extraido(texto) if cat == "melhor_preco" else ""
    nucleo = [w for w in produto.split() if len(w) >= 2 and w != "smart"]
    vistos, out = set(), []
    for r in resultados or []:
        url = str(r.get("url_final") or r.get("url") or "").strip()
        if not url.startswith("http") or url in vistos:
            continue
        if any(x in url for x in ("bing.com", "duckduckgo.com",
                                  "google.com/search", "facebook.com/login")):
            continue
        vistos.add(url)
        alvo = _norm_bairro("%s %s %s %s" % (
            r.get("titulo") or "", r.get("trecho") or "",
            str(r.get("trecho_pagina") or "")[:900], url))
        preco = preco_principal("%s %s %s" % (
            r.get("titulo") or "", r.get("trecho") or "",
            str(r.get("trecho_pagina") or "")[:900]))
        score = 0
        if cat in ("aluguel", "casa_venda"):
            if any(x in alvo for x in ("airbnb", "temporada", "diaria",
                                       "hotel", "pousada", "booking.com")):
                continue
            imovel = bool(re.search(
                r"alug|locacao|kitnet|quitinete|apartamento|casa|imovel",
                alvo))
            bairro_ok = any(b in alvo for b in bairros)
            cidade_ok = bool(cidade and cidade in alvo)
            if not imovel or not (bairro_ok or cidade_ok):
                continue
            if teto and preco and preco > teto:
                continue  # acima do teto pedido nao entra
            score += 6 if bairro_ok else 0
            score += 3 if cidade_ok else 0
            score += 2 if any(p in url for p in _PORTAIS_IMOVEL) else 0
            score += 2 if preco else 0
            if "terreo" in _norm(texto) and "terreo" in alvo:
                score += 2
        elif cat == "melhor_preco":
            if nucleo and not any(w in alvo for w in nucleo):
                continue
            if re.search(r"cripto|bitcoin|binance", alvo):
                continue
            score += sum(2 for w in nucleo if w in alvo)
            score += 4 if any(p in url for p in _LOJAS_PRECO) else 0
            score += 3 if preco else 0
        else:
            score = 1
        item = dict(r)
        item["_preco"] = preco
        item["_score_reserva"] = score
        out.append(item)
    if cat == "melhor_preco":
        out.sort(key=lambda x: (0 if x["_preco"] else 1,
                                x["_preco"] or 10 ** 9,
                                -x["_score_reserva"]))
    elif cat in ("aluguel", "casa_venda"):
        out.sort(key=lambda x: (-x["_score_reserva"],
                                x["_preco"] or 10 ** 9))
    else:
        out.sort(key=lambda x: -x["_score_reserva"])
    return out[:6]


def links_diretos_reserva(texto, intencao, cidade_digitada=None):
    """Ultima reserva honesta: busca ja filtrada no portal/loja.
    Nao e anuncio nem preco confirmado; quem chama rotula assim.
    Padroes de busca publicos dos portais (Zoom /busca/, Amazon ?k=,
    Mercado Livre lista, Magalu /busca/)."""
    cat = intencao.get("categoria")
    cidade = cidade_digitada or intencao.get("cidade") or ""
    bairros = intencao.get("bairros") or []
    if cat == "melhor_preco":
        produto = produto_extraido(texto)
        q = _urlparse.quote_plus(produto)
        slug = _urlparse.quote(produto.replace(" ", "-"))
        return [
            {"titulo": "Zoom: busca de %s" % produto,
             "url": "https://www.zoom.com.br/busca/%s" % q,
             "fonte": "zoom.com.br"},
            {"titulo": "Mercado Livre: busca de %s" % produto,
             "url": "https://lista.mercadolivre.com.br/%s" % slug,
             "fonte": "mercadolivre.com.br"},
            {"titulo": "Amazon: busca de %s" % produto,
             "url": "https://www.amazon.com.br/s?k=%s" % q,
             "fonte": "amazon.com.br"},
            {"titulo": "Magazine Luiza: busca de %s" % produto,
             "url": "https://www.magazineluiza.com.br/busca/%s/" % slug,
             "fonte": "magazineluiza.com.br"},
        ]
    if cat in ("aluguel", "casa_venda"):
        verbo = "aluguel" if cat == "aluguel" else "casa a venda"
        termo = " ".join(x for x in [verbo, " ".join(bairros), cidade] if x)
        q = _urlparse.quote_plus(termo)
        return [
            {"titulo": "Chaves na Mao: busca de %s" % termo,
             "url": "https://www.chavesnamao.com.br/busca/?q=%s" % q,
             "fonte": "chavesnamao.com.br"},
            {"titulo": "OLX: busca de %s" % termo,
             "url": "https://www.olx.com.br/imoveis/aluguel?q=%s" % q,
             "fonte": "olx.com.br"},
            {"titulo": "VivaReal: busca de %s" % termo,
             "url": "https://www.vivareal.com.br/aluguel/?q=%s" % q,
             "fonte": "vivareal.com.br"},
        ]
    return []
