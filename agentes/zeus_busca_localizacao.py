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
    "cada um uma uns umas o a os as de do da dos das em no na nos nas por pelo pela ate maximo abaixo "
    "com que se ao aos e ou ta esta onde tem voce eu ele ela tirou pegou "
    "anuncio anuncios oferta ofertas promocao promocoes".split())


def _norm_bairro(t):
    return _norm(t).replace("bethania", "betania")


def produto_extraido(texto):
    """Produto da frase falada, sem a instrucao: 'melhor preco de TV
    50 polegadas, sem inventar, traz link' -> 'tv 50 polegadas'."""
    termos = []
    for w in re.findall(r"[a-z0-9][a-z0-9\-]{0,}", _norm(texto)):
        if w in _INSTRUCAO or w in termos:
            continue
        if w.isdigit() and int(w) >= 1000:
            continue  # teto falado ("ate 2000") nao e produto
        termos.append(w)
        if len(termos) >= 6:
            break
    produto = " ".join(termos).strip()
    if re.search(r"\btv\b|televisor|televisao", produto) \
            and "smart" not in produto:
        produto = ("smart " + produto).strip()
    return produto or "produto"


def consultas_reserva(texto, intencao, cidade_digitada=None):
    """Consultas CURTAS e LIMPAS p/ reserva (v181): sem acento, sem
    instrucao falada ("sem inventar link"), sem eco do teto
    ("ate 1500" traz pagina que repete o teto, nao anuncio), com
    termo de anuncio/loja. site: so em parte (lite/mojeek nao
    entendem o operador); variante limpa com nome da loja/portal
    vai junto. Bairros intercalados: 1a onda ja cobre os dois."""
    cat = intencao.get("categoria")
    cidade = _norm(cidade_digitada or intencao.get("cidade") or "")
    bairros = intencao.get("bairros") or []
    consultas = []
    if cat == "melhor_preco":
        produto = produto_extraido(texto)
        consultas = [
            "%s preco comprar" % produto,
            "site:mercadolivre.com.br %s" % produto,
            "%s oferta mercadolivre" % produto,
            "%s preco zoom" % produto,
            "site:amazon.com.br %s" % produto,
            "%s preco magazineluiza" % produto,
        ]
    elif cat in ("aluguel", "casa_venda"):
        verbo = "aluguel" if cat == "aluguel" else "casa a venda"
        por_bairro = []
        for bairro in bairros:
            variantes = _VARIANTES_BAIRRO.get(_norm(bairro), (_norm(bairro),))
            lista = ["%s apartamento casa %s %s" % (verbo, variantes[0], cidade)]
            if len(variantes) > 1:
                lista.append("%s imovel %s %s preco"
                             % (verbo, variantes[-1], cidade))
            lista.append("site:chavesnamao.com.br %s %s %s"
                         % (verbo, variantes[-1], cidade))
            lista.append("%s %s %s olx" % (verbo, variantes[0], cidade))
            por_bairro.append(lista)
        for i in range(max((len(x) for x in por_bairro), default=0)):
            for lista in por_bairro:
                if i < len(lista):
                    consultas.append(lista[i])
        consultas += [
            "%s apartamento %s vivareal" % (verbo, cidade),
            "site:olx.com.br %s %s %s" % (verbo, cidade,
                                           " ".join(_norm(b) for b in bairros)),
            "%s imovel %s %s" % (verbo, cidade,
                                  " ".join(_norm(b) for b in bairros)),
        ]
    else:
        consultas = [_norm(c) for c in
                     montar_consultas(intencao, cidade_digitada=cidade_digitada)]
    saida = []
    for c in consultas:
        c = re.sub(r"\s+", " ", _norm(c)).strip()
        if c and c not in saida:
            saida.append(c)
    return saida

def precos_rs(texto):
    """Precos R$ do texto, sem parcela ('12x R$ 161') nem condominio."""
    vals = []
    for m in re.finditer(
            r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?|[0-9]+(?:,[0-9]{2})?)",
            texto or ""):
        antes = (texto or "")[max(0, m.start() - 18):m.start()].lower()
        if re.search(r"\d+\s*x\s*(de\s*)?$", antes):
            continue  # parcela, nao preco cheio
        if "condominio" in _norm(antes) or "iptu" in _norm(antes):
            continue
        if re.search(r"\bate\s*$", _norm(antes)):
            continue  # eco do teto pedido, nao preco do anuncio
        depois = _norm((texto or "")[m.end():m.end() + 14])
        if re.match(r"\s*(off|de desconto|desconto|cashback)", depois):
            continue  # valor do desconto, nao preco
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


# --- v181 (Hefesto d80f4271): link limpo, anuncio de verdade, preco
# conferido. Vivo v180: link sujo (busca/categoria/rastreio) sem
# preco de anuncio apresentado como resultado. Agora pagina de
# busca/categoria nao e anuncio, rastreio sai da URL e preco so
# conta conferido (faixa plausivel da categoria, sem parcela/
# condominio/desconto/eco de teto); sem preco conferido o servidor
# rotula, nunca apresenta como confirmado.
import html as _html

_RASTREIO = ("utm_", "gclid", "fbclid", "msclkid", "yclid", "mc_cid",
             "mc_eid", "_ga", "ref", "ref_", "tag", "linkCode", "campid",
             "toolid", "customid", "matt_tool", "matt_word", "tracking_id",
             "position", "type", "layout", "wid", "sid", "searchVariation")
_BUSCA_CAT = re.compile(
    r"/(busca|search|pesquisa|categoria|categorias|departamento|"
    r"departamentos|lista|listagem|resultados?|s)(/|$|\?)|"
    r"[?&](q|k|query|search|termo|palavra-chave)=")
_HOME = re.compile(r"^https?://[^/]+/?$")


def limpar_url(url):
    """URL do anuncio sem sujeira: desembrulha redirect de buscador
    (uddg, bing ck/a u=a1, google /url?q=), tira rastreio/fragmento/
    pontuacao final. Parametro que identifica o anuncio fica."""
    import base64 as _b64
    u = _html.unescape(str(url or "")).strip().strip("<>\"'()[]")
    u = u.rstrip(".,;")
    for _ in range(3):
        m = re.search(r"[?&](?:uddg|u|q|url|dest|redirect)=([^&]+)", u)
        host = _urlparse.urlparse(u).netloc
        if not m or not any(x in host for x in
                            ("duckduckgo", "bing.com", "google.",
                             "mojeek", "r.jina.ai")):
            break
        alvo = _urlparse.unquote(m.group(1))
        if alvo.startswith("a1"):
            try:
                b = alvo[2:]
                alvo = _b64.urlsafe_b64decode(
                    b + "=" * (-len(b) % 4)).decode("utf-8", "replace")
            except Exception:
                break
        if not alvo.startswith("http"):
            break
        u = alvo
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        return u
    partes = _urlparse.urlparse(u)
    query = [(k, v) for k, v in _urlparse.parse_qsl(partes.query)
             if not any(k.lower().startswith(r.lower()) for r in _RASTREIO)]
    limpa = _urlparse.urlunparse((
        partes.scheme, partes.netloc.lower(), partes.path.rstrip("/") or "/",
        "", _urlparse.urlencode(query), ""))
    return limpa


def eh_pagina_anuncio(url, categoria=None):
    """Anuncio/produto de verdade, nao busca/categoria/home/login.
    Caminho profundo generico (/tv-tcl) conta; padrao conhecido de
    listagem (lista.mercadolivre, /busca/, ?q=, /imoveis/aluguel
    sem id) nao."""
    u = limpar_url(url)
    if not u.startswith("http") or _HOME.match(u):
        return False
    host = _urlparse.urlparse(u).netloc
    if any(x in host for x in ("bing.com", "duckduckgo.com", "mojeek.com",
                               "google.", "facebook.com")):
        return False
    if u.startswith("https://lista.mercadolivre"):
        return False
    caminho = _urlparse.urlparse(u).path
    if re.search(r"/(login|entrar|cadastro|conta)(/|$)", caminho):
        return False
    # anuncio com id no caminho vence padrao de listagem
    if re.search(r"(MLB-?\d{6,}|/dp/[A-Z0-9]{10}|/p/[^/]+|/imovel/|"
                 r"/imoveis/[^/]+-\d|id-\d+|/rooms/\d+|_\d{5,})", u):
        return True
    if _BUSCA_CAT.search(u):
        return False
    if re.search(r"/(imoveis|aluguel|comprar|venda|tv|televisores|"
                 r"eletrodomesticos)/?$", caminho):
        return False  # vitrine da categoria, sem anuncio
    return len([x for x in caminho.split("/") if x]) >= 1


def titulo_limpo(titulo, url=""):
    t = re.sub(r"\s+", " ", _html.unescape(
        re.sub(r"<[^>]+>|\*\*|__", " ", str(titulo or "")))).strip()
    t = re.sub(r"\s*[|\-]\s*(zoom|mercado livre|amazon(\.com\.br)?|"
               r"magazine luiza|magalu|chaves na mao|olx|vivareal|"
               r"casas bahia|kabum|buscape)\s*$", "", t, flags=re.I)
    if not t or t.startswith("http"):
        t = _urlparse.urlparse(limpar_url(url)).netloc
    return t[:110]


def preco_conferido(resultado, intencao, texto=""):
    """(preco, origem) so se plausivel p/ categoria e vindo do
    anuncio (snippet ou pagina aberta). Fora da faixa = nao
    conferido, nunca chuta."""
    cat = intencao.get("categoria")
    teto = intencao.get("preco_max")
    for origem, campo in (("pagina", "trecho_pagina"), ("fonte", "trecho"),
                          ("fonte", "titulo")):
        preco = preco_principal(str(resultado.get(campo) or "")[:1500])
        if not preco:
            continue
        if cat == "aluguel" and not (150 <= preco <= (teto or 30000)):
            continue
        if cat == "casa_venda" and not (20000 <= preco <= 5000000):
            continue
        if cat == "melhor_preco":
            produto = produto_extraido(texto)
            minimo = 400 if re.search(r"\btv\b|televisor", produto) else 5
            if not (minimo <= preco <= 200000):
                continue
        return preco, origem
    return None, None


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
        url = limpar_url(r.get("url_final") or r.get("url") or "")
        if not url.startswith("http") or url in vistos:
            continue
        if cat in ("aluguel", "casa_venda", "melhor_preco") \
                and not eh_pagina_anuncio(url, cat):
            continue  # busca/categoria nao e anuncio (v181)
        vistos.add(url)
        alvo = _norm_bairro("%s %s %s %s" % (
            r.get("titulo") or "", r.get("trecho") or "",
            str(r.get("trecho_pagina") or "")[:900], url))
        preco, origem_preco = preco_conferido(r, intencao, texto)
        # preco bruto so p/ excluir: acima do teto nao entra nem
        # como "sem preco" (v181, regressao do teste v180)
        preco_bruto = preco_principal("%s %s %s" % (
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
            if teto and preco_bruto and preco_bruto > teto:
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
        item["url"] = url
        item.pop("url_final", None)
        item["titulo"] = titulo_limpo(r.get("titulo"), url)
        item["fonte"] = _urlparse.urlparse(url).netloc.replace("www.", "")
        item["_preco"] = preco
        item["_preco_conferido"] = bool(preco)
        item["_origem_preco"] = origem_preco
        item["_anuncio"] = eh_pagina_anuncio(url, cat)
        item["_score_reserva"] = score
        out.append(item)
    if cat == "melhor_preco":
        out.sort(key=lambda x: (0 if x["_preco"] else 1,
                                x["_preco"] or 10 ** 9,
                                -x["_score_reserva"]))
    elif cat in ("aluguel", "casa_venda"):
        out.sort(key=lambda x: (0 if x["_preco"] else 1,
                                -x["_score_reserva"],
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
        # v182: bairro por bairro. Juntos ("Betania Vagalume") o
        # portal devolve 0 anuncios (provado vivo OLX/VivaReal).
        verbo = "aluguel" if cat == "aluguel" else "casa a venda"
        saida = []
        for bairro in (bairros or [""]):
            termo = " ".join(x for x in [verbo, bairro, cidade] if x)
            q = _urlparse.quote_plus(termo)
            saida += [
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
        return saida
    return []


# --- v182 (Hefesto d80f4271): fonte direta loja/portal --------------
# Vivo v181/v182: provedor generico (Exa/Tavily vazios, Bing/DDG/
# Mojeek bloqueados no IP do host) nao entregou anuncio nem preco;
# so link de busca. Correcao: ler a pagina de busca da propria
# loja/portal (Zoom/Buscape embutem JSON-LD ItemList com preco;
# Chaves na Mao/OLX/VivaReal trazem card com link do anuncio e
# preco, Chaves ate no slug -RS800) e extrair anuncio+preco de la.
# Bairro por bairro: combinado volta 0 (provado vivo 01/01).

def paginas_diretas(texto, intencao, cidade_digitada=None):
    """Paginas de busca da fonte direta p/ ler e extrair anuncio."""
    cat = intencao.get("categoria")
    cidade = cidade_digitada or intencao.get("cidade") or ""
    bairros = intencao.get("bairros") or []
    if cat == "melhor_preco":
        produto = produto_extraido(texto)
        q = _urlparse.quote_plus(produto)
        slug = _urlparse.quote(produto.replace(" ", "-"))
        return [
            {"fonte": "zoom.com.br",
             "url": "https://www.zoom.com.br/search?q=%s" % q},
            {"fonte": "buscape.com.br",
             "url": "https://www.buscape.com.br/search?q=%s" % q},
            {"fonte": "mercadolivre.com.br",
             "url": "https://lista.mercadolivre.com.br/%s" % slug},
            {"fonte": "magazineluiza.com.br",
             "url": "https://www.magazineluiza.com.br/busca/%s/" % slug},
        ]
    if cat in ("aluguel", "casa_venda"):
        verbo = "aluguel" if cat == "aluguel" else "casa a venda"
        saida = []
        for bairro in (bairros or [""]):
            variantes = _VARIANTES_BAIRRO.get(_norm(bairro), (bairro,))
            nome = variantes[-1].title() if bairro else ""
            termo = " ".join(x for x in [verbo, nome, cidade] if x)
            q = _urlparse.quote_plus(termo)
            saida += [
                {"fonte": "chavesnamao.com.br",
                 "url": "https://www.chavesnamao.com.br/busca/?q=%s" % q},
                {"fonte": "olx.com.br",
                 "url": "https://www.olx.com.br/imoveis/aluguel?q=%s" % q},
                {"fonte": "vivareal.com.br",
                 "url": "https://www.vivareal.com.br/aluguel/?q=%s" % q},
            ]
        return saida
    return []


def _preco_do_slug(url):
    """Chaves na Mao poe o preco no slug do anuncio: -RS800/id-123.
    E preco da fonte, nao chute."""
    m = re.search(r"-RS(\d{3,7})(?:/|$)", url or "")
    return float(m.group(1)) if m else None


def _itens_json_ld(pagina):
    """ItemList/Product JSON-LD (Zoom/Buscape): nome, url, preco."""
    import json as _json
    itens = []

    def visita(no):
        if isinstance(no, dict):
            tipo = str(no.get("@type") or "")
            if tipo in ("Product", "ListItem") or "offers" in no:
                nome = no.get("name") or ""
                url = no.get("url") or ""
                item = no.get("item") if isinstance(no.get("item"), dict) else {}
                nome = nome or item.get("name") or ""
                url = url or item.get("url") or ""
                ofertas = no.get("offers") or item.get("offers") or {}
                if isinstance(ofertas, list):
                    ofertas = ofertas[0] if ofertas else {}
                preco = None
                if isinstance(ofertas, dict):
                    bruto = ofertas.get("lowPrice") or ofertas.get("price")
                    try:
                        preco = float(str(bruto).replace(",", "."))
                    except Exception:
                        preco = None
                if nome and str(url).startswith("http"):
                    itens.append((str(nome), str(url), preco))
            for v in no.values():
                visita(v)
        elif isinstance(no, list):
            for v in no:
                visita(v)

    for m in re.finditer(
            r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>',
            pagina or "", re.S | re.I):
        try:
            visita(_json.loads(m.group(1).strip()))
        except Exception:
            continue
    return itens


def extrair_anuncios_pagina(pagina, url_pagina, categoria=None,
                            maximo=8):
    """Anuncios de uma pagina de busca da loja/portal: JSON-LD
    primeiro, depois card <a> de anuncio com preco perto, e
    markdown do leitor (Jina) [titulo](url). So link de anuncio
    de verdade; preco so o que esta na pagina/slug."""
    pagina = pagina or ""
    if re.search(r"captcha|nao sou um robo|anomaly",
                 _norm(pagina[:3000])):
        return []
    host = _urlparse.urlparse(url_pagina or "").netloc.replace("www.", "")
    out, vistos = [], set()

    def adiciona(titulo, url, trecho=""):
        url = limpar_url(_urlparse.urljoin(url_pagina or "", url or ""))
        if not url.startswith("http") or url in vistos:
            return
        if not eh_pagina_anuncio(url, categoria):
            return
        vistos.add(url)
        slug_preco = _preco_do_slug(url)
        if slug_preco and not precos_rs(trecho):
            trecho = ("%s R$ %s" % (trecho, int(slug_preco))).strip()
        # slug do Chaves traz tipo/bairro/cidade: vira trecho
        caminho = _urlparse.urlparse(url).path.replace("-", " ")
        trecho = ("%s %s" % (trecho, caminho)).strip()[:700]
        out.append({"titulo": titulo_limpo(titulo, url), "url": url,
                    "trecho": trecho, "fonte": host})

    for nome, url, preco in _itens_json_ld(pagina):
        adiciona(nome, url,
                 "R$ %s" % ("%.2f" % preco).replace(".", ",")
                 if preco else "")
        if len(out) >= maximo:
            return out
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                         pagina, re.S | re.I):
        titulo = re.sub(r"\s+", " ", _html.unescape(
            re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
        bloco = pagina[m.end():m.end() + 700]
        corte = re.search(r'<a[^>]+href=', bloco)
        if corte:
            bloco = bloco[:corte.start()]
        trecho = re.sub(r"\s+", " ", _html.unescape(
            re.sub(r"<[^>]+>", " ", bloco))).strip()
        if len(titulo) >= 8 or _preco_do_slug(m.group(1)):
            adiciona(titulo, m.group(1), trecho[:400])
        if len(out) >= maximo:
            return out
    for m in re.finditer(r"\[([^\]]{8,140})\]\((https?://[^)\s]+)\)",
                         pagina):
        bloco = pagina[m.end():m.end() + 500]
        corte = re.search(r"\[[^\]]{8,140}\]\(https?://", bloco)
        if corte:
            bloco = bloco[:corte.start()]
        adiciona(m.group(1), m.group(2),
                 re.sub(r"\s+", " ", bloco).strip()[:400])
        if len(out) >= maximo:
            break
    return out
