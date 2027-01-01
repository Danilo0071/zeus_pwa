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
