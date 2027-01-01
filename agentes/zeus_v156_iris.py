# -*- coding: utf-8 -*-
"""Iris e1208301 v156 — correcao isolada pos-maratona v155.

Causas atacadas (diagnostico no README):
1. Frase longa com condicao ("mas se nao achar...", "me confirma...")
   contaminava o parse Spotify/clima/ouro/chaveiro: o parser antigo
   exigia verbo no inicio e cauda limpa. Aqui a condicao vira FLAG
   (confirmar_fila, avisar_se_nao_achar, so_original), nao lixo no termo.
2. Sintese de pesquisa devolvia titulos sem fechar campos/conta:
   extracao campo a campo da evidencia + conta deterministica +
   recomendacao so com >=2 precos; campo ausente = "nao confirmado".
3. Clima daily sem hora/fonte/vento/guarda-chuva e sem comparacao
   duas cidades: formatador hourly+daily Open-Meteo com fonte+hora.
4. Ouro sem unidade/conta e chaveiro fechado como aberto: portao
   explicito, nunca inventa cotacao/telefone/horario.

Modulo puro (sem rede, sem segredo): Hefesto liga nas rotas.
"""
import re
import unicodedata


def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t or "")
                   if not unicodedata.combining(c)).lower()


_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
        "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10}

# ---------------------------------------------------------------- Spotify
_ALIASES = [
    (r"\bgustavo\s+lima\b", "gusttavo lima"),
    (r"\balan\s+geladinho\b", "alan e aladim"),
    (r"\b(?:jean|gian)\s+(?:e\s+)?(?:geovani|giovani|giovanna)\b", "gian & giovani"),
    (r"\bgian\b(?=\s+antig)", "gian & giovani"),
]
# Clausulas de condicao/confirmacao: viram flag e SAEM do termo.
_CONDICOES = [
    (r",?\s*mas se nao achar[^,.]*", "avisar_se_nao_achar"),
    (r",?\s*se nao achar[^,.]*", "avisar_se_nao_achar"),
    (r",?\s*(?:e\s+)?me confirma[^,.]*", "confirmar_fila"),
    (r",?\s*(?:e\s+)?confirma (?:o que|a fila|antes)[^,.]*", "confirmar_fila"),
    (r",?\s*so toca depois que eu confirmar[^,.]*", "confirmar_antes_tocar"),
    (r",?\s*me diz quais[^,.]*", "listar_faixas"),
    (r",?\s*me mostra a ordem[^,.]*", "listar_faixas"),
    # conversa Danilo: "nao toca nada, so confirma a ordem X depois Y"
    # nao tocava nem confirmava: vira confirmar antes, sai do termo.
    (r"^\s*(?:nao toca nada|sem tocar(?: nada)?|nao toca ainda)"
     r"[, ]*(?:so )?(?:me )?confirma (?:a )?(?:ordem\s*)?(?:de|:)?\s*",
     "confirmar_antes_tocar"),
    (r",?\s*(?:so )?confirma (?:a )?ordem[^,.]*", "confirmar_fila"),
]


def _limpar_condicoes(n):
    flags = set()
    for padrao, flag in _CONDICOES:
        if re.search(padrao, n):
            flags.add(flag)
            n = re.sub(padrao, " ", n)
    return re.sub(r"\s+", " ", n).strip(" .,!?"), flags


def limpar_termo_spotify(termo):
    """Tira a moldura falada da cabeca/cauda, nunca o artista.

    Caso vivo 01/01 11:36: "Toca pra mim no Spotify vai tocar
    Gusttavo Lima depois que volta pra musica curtidas" gerava
    termo "no spotify vai tocar gusttavo lima" e o resolver
    recusava o artista exato. Moldura repetida ("pra mim",
    "no spotify", "vai tocar") sai em loop; nome fica intacto.
    """
    t = re.sub(r"\s+", " ", sem_acento(termo)).strip(" .,!?")
    for padrao, troca in _ALIASES:
        t = re.sub(padrao, troca, t)
    moldura = (r"^(?:pra mim|para mim|por favor|ai|agora|entao|"
               r"(?:no|do|pelo|na)\s+spotify|spotify|"
               r"(?:vai|quero|pode|queria)\s+(?:tocar|colocar|ouvir|escutar)|"
               r"toca|coloca|poe|bota|solta|ouvir|escutar)\s+")
    while True:
        novo = re.sub(moldura, "", t).strip(" .,!?")
        if novo == t:
            break
        t = novo
    t = re.sub(r"\s+(?:no|do|pelo)\s+spotify\s*$", "", t).strip()
    t = re.sub(r"\s+(?:pra mim|para mim|por favor)\s*$", "", t).strip()
    return t


def _limpar_antiga(t):
    """'raca negra das antigas'/'as antigas do raca negra'/'so musica
    antiga de sertanejo': antiga e filtro, nunca parte do termo."""
    t = re.sub(r"^(?:as|os)\s+antig[ao]s?\s+(?:de|do|da|dos|das)\s+", "", t)
    t = re.sub(r"\s+(?:das|dos|de)\s+antig[ao]s?$", "", t)
    t = re.sub(r"\s*\bantigas?\b|\s*\bantigos\b", "", t)
    return re.sub(r"\s+", " ", t).strip(" .,!?")


def parse_spotify_longo(texto):
    """Frase longa/condicional -> plano Spotify ou None.

    Cobre itens 81-84 exatos + parafrases. Retorna dict com trechos[]
    (tipo/termo/quantidade/filtros) e flags. Nunca artista parecido:
    alias fechado Alan e Aladim / Gian & Giovani.
    """
    n = sem_acento(texto)
    n = re.sub(r"^zeus[, ]*", "", n).strip()
    for padrao, troca in _ALIASES:
        n = re.sub(padrao, troca, n)
    n, flags = _limpar_condicoes(n)
    if not n:
        return None
    # "antiga" do Danilo = original de estudio da epoca (Raca Negra so
    # originais, Gian & Giovani antiga), nao termo de busca nem ao vivo.
    so_original = bool(re.search(
        r"so (?:musica )?original|versao original|nada de (?:versao )?ao vivo|"
        r"sem (?:ao vivo|participacao|feat)|\bantigas?\b|\bantigos\b", n))
    if so_original:
        flags.add("so_original")

    # 84: fila treino em blocos ordenados, confirmar antes de tocar.
    if re.search(r"fila (?:para|pra) treinar|monta uma fila|fila de treino", n):
        blocos = []
        for rotulo, busca in (("flash dance", "flash dance anos 80"),
                              ("rock nacional", "rock nacional"),
                              ("sertanejo antigo", "sertanejo antigo")):
            if rotulo in n:
                blocos.append({"tipo": "genero", "termo": busca,
                               "rotulo": rotulo, "quantidade": 5})
        if len(blocos) >= 2:
            flags.add("confirmar_antes_tocar")
            return {"trechos": blocos, "flags": sorted(flags),
                    "acao": "montar_fila_confirmar"}
        return None

    # Separa TODAS as caudas "depois ..." na ordem (cotidiano Danilo
    # 01/01: "toca X, depois Y, depois volta pras curtidas" perdia o
    # meio porque a cauda gulosa ia ate o fim e so via curtidas).
    depois_lista = []
    partes = re.split(r"\b(?:e\s+depois|depois|e\s+em\s+seguida|"
                      r"em\s+seguida|quando acabar|ao terminar)\b", n)
    cabeca = partes[0].strip(" .,!?")
    for cauda_bruta in partes[1:]:
        cauda = cauda_bruta.strip(" .,!?")
        cauda = re.sub(r"^(?:que\s+)?(?:voce\s+)?(?:volta|voltar|retorna|"
                       r"continua|coloca|poe|toca|bota|solta)\s+"
                       r"(?:pras?|para as|nas|numa|em)?\s*", "", cauda)
        cauda = re.sub(r"\s+(?:no|do|pelo)\s+spotify\s*$", "", cauda)
        cauda = re.sub(r"\s+(?:pra mim|para mim|por favor|ai)\s*$", "", cauda).strip()
        if not cauda:
            continue
        if "curtid" in cauda:
            depois_lista.append({"tipo": "curtidas", "termo": "curtidas",
                                 "quantidade": 20})
        elif "pagode antigo" in cauda:
            depois_lista.append({"tipo": "genero", "termo": "pagode antigo",
                                 "rotulo": "pagode antigo", "quantidade": 10})
        else:
            antiga_c = bool(re.search(r"\bantigas?\b|\bantigos\b", cauda))
            cauda = _limpar_antiga(cauda)
            qtd_c, termo_c = 5, limpar_termo_spotify(cauda)
            mu = re.match(r"^(?:uma?|1)\s+(?:musica\s+)?(?:do|da|de)\s+(.+)$", termo_c)
            if mu:
                qtd_c, termo_c = 1, mu.group(1).strip()
            if termo_c:
                trecho_c = {"tipo": "artista", "termo": termo_c,
                            "quantidade": qtd_c}
                if antiga_c:
                    trecho_c["filtro"] = "original_estudio"
                depois_lista.append(trecho_c)
    depois = depois_lista[0] if depois_lista else None

    # Cabeca: verbo em qualquer posicao inicial comum + resto.
    mv = re.match(r"^(?:eu\s+)?(?:quero\s+(?:ouvir|escutar)|coloca|toca|poe|"
                  r"bota|solta|monta)\s+(?:pra mim\s+|para mim\s+)?(.+)$", cabeca)
    if not mv:
        # "nao toca nada, so confirma a ordem X depois Y": a condicao
        # tirou o verbo; cabeca e o primeiro artista da ordem.
        if flags & {"confirmar_antes_tocar", "confirmar_fila"} and cabeca:
            resto = cabeca
        else:
            return None
    else:
        resto = mv.group(1).strip(" .,!?")
    # Remove qualificadores que nao sao termo de busca.
    resto = re.sub(r",?\s*(?:aquela dupla sertaneja|dupla sertaneja|"
                   r"nao confunde com[^,]*|so musica original|"
                   r"nada de versao ao vivo com participacao|"
                   r"umas? \w+ faixas?)", " ", resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .,!?")
    resto = _limpar_antiga(resto)
    resto = re.sub(r"\s+", " ", resto).strip(" .,!?")
    resto = limpar_termo_spotify(resto)

    resto = re.sub(r"\s+ai$", "", resto).strip()
    mu = re.match(r"^(?:uma?|1)\s+(?:musica\s+)?(?:do|da|de)\s+(.+)$", resto)
    if mu and not re.search(r"\bmelhor(?:es)?\b", resto):
        trecho = {"tipo": "artista", "termo": mu.group(1).strip(),
                  "quantidade": 1}
        if so_original:
            trecho["filtro"] = "original_estudio"
        return {"trechos": [trecho] + depois_lista,
                "flags": sorted(flags),
                "acao": "confirmar_fila" if "confirmar_fila" in flags else "tocar"}
    mm = re.match(r"^(?:as\s+|os\s+)?(\d{1,2}|um|uma|dois|duas|tres|quatro|"
                  r"cinco|seis|sete|oito|nove|dez)\s+melhores\s+"
                  r"(?:de|do|da|dos|das)?\s*(.+)$", resto)
    if mm:
        qtd = _NUM.get(mm.group(1)) or int(mm.group(1))
        trecho = {"tipo": "melhores", "termo": mm.group(2).strip(),
                  "quantidade": max(1, min(20, qtd))}
    elif re.match(r"^(?:as\s+|os\s+)?melhor(?:es)?\s+", resto):
        trecho = {"tipo": "melhores",
                  "termo": re.sub(r"^(?:as\s+|os\s+)?melhor(?:es)?\s+(?:de|do|da|dos|das)?\s*", "", resto),
                  "quantidade": 5}
    elif resto in ("gian & giovani", "alan e aladim"):
        # 83 sem quantidade explicita na cabeca: cinco melhores antigas.
        trecho = {"tipo": "melhores", "termo": resto, "quantidade": 5}
    elif re.match(r"^(?:so\s+)?musicas?\s+(?:de\s+)?(.+)$", resto) and so_original:
        _g = re.match(r"^(?:so\s+)?musicas?\s+(?:de\s+)?(.+)$", resto).group(1).strip()
        _g = re.sub(r"^(?:do|da|dos|das|de)\s+", "", _g).strip()
        # "so musica antiga do raca negra" e artista, nao genero
        # "do raca negra antigo" (v188); genero so palavra de genero.
        if re.search(r"\b(sertanejo|pagode|rock|forro|mpb|pop|funk|"
                     r"samba|axe|gospel|flash|anos 80|modao|brega)\b", _g):
            trecho = {"tipo": "genero", "termo": _g + " antigo",
                      "rotulo": _g + " antigo", "quantidade": 10}
        else:
            trecho = {"tipo": "artista", "termo": _g, "quantidade": 5}
    elif resto:
        trecho = {"tipo": "artista", "termo": resto,
                  "quantidade": 5 if so_original else 5}
    else:
        return None
    # Cotidiano2: "melhores resenha dos amigos" e serie/playlist de
    # varios artistas, nao artista exato; validacao de melhores
    # filtrava tudo (artista unico) e fila morria 0 vivo.
    if trecho.get("tipo") == "melhores" and re.search(
            r"\bresenha\b", trecho.get("termo") or ""):
        trecho = dict(trecho, tipo="playlist",
                      rotulo=trecho.get("termo"))
    if so_original:
        trecho["filtro"] = "original_estudio"
    trechos = [trecho] + depois_lista
    return {"trechos": trechos, "flags": sorted(flags),
            "acao": "confirmar_fila" if "confirmar_fila" in flags else "tocar"}


def filtrar_originais(faixas, artista):
    """So original de estudio do artista exato: fora ao vivo/live/
    feat/participacao e artista diferente (item 82)."""
    alvo = sem_acento(artista)
    boas = []
    for f in faixas or []:
        titulo = sem_acento(f.get("titulo") or f.get("name") or "")
        album = f.get("album") or ""
        album = sem_acento(album.get("name") if isinstance(album, dict) else album)
        artistas = [sem_acento(a.get("name") if isinstance(a, dict) else a)
                    for a in (f.get("artistas") or f.get("artists") or [])]
        if artistas and alvo not in artistas:
            continue
        if len(artistas) > 1:
            continue  # participacao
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


def resposta_sem_aparelho(plano, fila_nomes=None):
    """Sem aparelho ativo nao e erro morto: confirma a fila montada e
    pede abrir o Spotify; nao toca substituto (itens 81/83)."""
    nomes = fila_nomes or []
    linhas = ["Montei a fila, Danilo, mas nenhum aparelho do Spotify "
              "esta ativo agora, entao nao toquei nada nem troquei o artista."]
    if nomes:
        linhas.append("Fila confirmada: " + "; ".join(nomes) + ".")
    else:
        trechos = ", ".join("%s (%s)" % (t["termo"], t["tipo"])
                             for t in (plano or {}).get("trechos", []))
        if trechos:
            linhas.append("Plano: " + trechos + ".")
    linhas.append("Abre o Spotify no celular e me fala 'toca' que eu "
                  "executo essa mesma fila.")
    return "\n".join(linhas)


# ------------------------------------------------------------------ Clima
def parse_clima(texto):
    n = sem_acento(texto)
    if not re.search(r"clima|chuva|guarda-chuva|temperatura|previsao|vento", n):
        return None
    cidades = []
    for nome in ("ipatinga", "belo horizonte"):
        if nome in n:
            cidades.append(nome.title())
    if not cidades:
        cidades = ["Ipatinga"]
    return {"cidades": cidades,
            "guarda_chuva": "guarda-chuva" in n or "guarda chuva" in n,
            "fim_de_semana": "fim de semana" in n,
            "comparar": len(cidades) >= 2,
            "moto": "moto" in n}


def formatar_clima(cidade, payload, hora_conferencia):
    """Payload Open-Meteo current+hourly+daily -> resposta com fonte,
    hora, vento e decisao guarda-chuva na proxima hora (item 85)."""
    cur = (payload or {}).get("current") or {}
    hourly = (payload or {}).get("hourly") or {}
    daily = (payload or {}).get("daily") or {}
    temp = cur.get("temperature_2m")
    vento = cur.get("wind_speed_10m")
    probs = hourly.get("precipitation_probability") or []
    # proxima hora = segundo ponto horario a partir de agora
    prob_1h = probs[1] if len(probs) > 1 else (probs[0] if probs else None)
    tmax = (daily.get("temperature_2m_max") or [None])[0]
    tmin = (daily.get("temperature_2m_min") or [None])[0]
    tmax_amanha = (daily.get("temperature_2m_max") or [None, None])[1] \
        if len(daily.get("temperature_2m_max") or []) > 1 else None
    chuva_amanha = (daily.get("precipitation_probability_max") or [None, None])[1] \
        if len(daily.get("precipitation_probability_max") or []) > 1 else None
    if temp is None and tmax is None:
        return ("Nao consegui confirmar o clima de %s agora, Danilo; "
                "nao vou inventar numero." % cidade)
    partes = ["Agora em %s: %s graus" % (cidade, round(temp)) if temp is not None
              else "Hoje em %s" % cidade]
    if tmax is not None and tmin is not None:
        partes.append("maxima de %s e minima de %s hoje" % (round(tmax), round(tmin)))
    if prob_1h is not None:
        partes.append("chance de chuva na proxima hora de %s por cento"
                      % round(prob_1h))
    if vento is not None:
        partes.append("vento de %s km/h" % round(vento))
    resp = ", ".join(partes) + "."
    if prob_1h is not None:
        resp += (" Leva o guarda-chuva, Danilo." if prob_1h >= 40 else
                 " Guarda-chuva e opcional saindo daqui a uma hora, Danilo."
                 if prob_1h >= 20 else
                 " Pode sair sem guarda-chuva daqui a uma hora, Danilo.")
    if tmax_amanha is not None:
        resp += (" Amanha maxima de %s graus" % round(tmax_amanha)
                 + (", chuva %s por cento." % round(chuva_amanha)
                    if chuva_amanha is not None else "."))
    resp += (" Fonte: Open-Meteo, conferido as %s. "
             "https://open-meteo.com/" % hora_conferencia)
    return resp


def formatar_clima_fim_semana(dados_por_cidade, hora_conferencia):
    """dados: {cidade: [(dia, tmin, tmax, chuva_pct), ...]} sab/dom.
    Conclusao onde chove menos + melhor dia moto (item 86)."""
    linhas = []
    totais = {}
    for cidade, dias in dados_por_cidade.items():
        totais[cidade] = sum(d[3] or 0 for d in dias)
        for dia, tmin, tmax, chuva in dias:
            linhas.append("%s %s: minima %s, maxima %s, chuva %s por cento."
                          % (cidade, dia, round(tmin), round(tmax), round(chuva)))
    if len(totais) >= 2:
        melhor = min(totais, key=totais.get)
        linhas.append("Chove menos em %s no fim de semana; pra moto, "
                      "prefere o dia de menor chance de chuva la." % melhor)
    linhas.append("Fonte: Open-Meteo, conferido as %s. https://open-meteo.com/"
                  % hora_conferencia)
    return "\n".join(linhas)


# ------------------------------------------------------------------- Ouro
def formatar_ouro(cotacao, fonte, hora, gramas=10):
    """cotacao: {'brl_grama': x} ou {'usd_onca': x, 'usd_brl': y}.
    Sem cotacao confirmada = diz que nao confirmou (item 89)."""
    if not cotacao:
        return ("Nao confirmei a cotacao do ouro numa fonte atual agora, "
                "Danilo; nao vou inventar preco nem prometer alta ou queda.")
    if cotacao.get("brl_grama"):
        por_grama = float(cotacao["brl_grama"])
        base = "R$ %.2f por grama" % por_grama
    elif cotacao.get("usd_onca") and cotacao.get("usd_brl"):
        por_grama = float(cotacao["usd_onca"]) * float(cotacao["usd_brl"]) / 31.1035
        base = ("US$ %.2f a onca troy, dolar a R$ %.2f; convertido, "
                "R$ %.2f por grama (1 onca troy = 31,1035 g)"
                % (cotacao["usd_onca"], cotacao["usd_brl"], por_grama))
    else:
        return ("Achei referencia de ouro sem unidade clara, Danilo; "
                "nao fecho conta sem confirmar se e grama ou onca.")
    total = por_grama * gramas
    return ("Ouro hoje: %s. %s gramas valem R$ %.2f "
            "(%s x R$ %.2f). Fonte: %s, conferido as %s. "
            "Isso e cotacao do momento, nao promessa de subir ou cair."
            % (base, gramas, total, gramas, por_grama, fonte, hora))


# --------------------------------------------------------------- Chaveiro
def formatar_chaveiro(resultados, cidade=None):
    """So afirma aberto de madrugada se a fonte disser 24h/madrugada;
    telefone/horario/link obrigatorios (item 90)."""
    confirmados = []
    for r in resultados or []:
        horario = sem_acento(r.get("horario") or "")
        if not (r.get("telefone") and r.get("url")):
            continue
        if re.search(r"24\s*h|24 horas|madrugada|aberto agora", horario):
            confirmados.append(r)
    if not confirmados:
        onde = (" perto de %s" % cidade) if cidade else " perto de voce"
        return ("Nao achei chaveiro%s com atendimento de madrugada "
                "confirmado em fonte atual, Danilo. Nao vou passar um "
                "fechado como se estivesse aberto; me manda tua "
                "localizacao ou cidade que eu confiro de novo." % onde)
    linhas = ["Chaveiro com madrugada confirmada na fonte, Danilo:"]
    for r in confirmados[:3]:
        linhas.append("- %s, telefone %s, horario %s. %s"
                      % (r.get("nome"), r.get("telefone"),
                         r.get("horario"), r.get("url")))
    return "\n".join(linhas)


# ------------------------------------------------- Sintese campos + conta
_CAMPOS = {
    "preco": r"preco|quanto custa|valor",
    "alcance": r"alcance|cobertura|metros quadrados|m2\b",
    "portas_gigabit": r"portas|gigabit|ethernet",
    "mu_mimo": r"mu-?mimo",
    "tela": r"tela|polegadas|display",
    "bateria": r"bateria|mah",
    "camera": r"camera|megapixels|\bmp\b",
    "memoria": r"memoria|ram|armazenamento|\bgb\b",
    "entrega": r"entrega|frete|prazo",
    "avaliacao": r"avaliacao|nota|estrelas",
    "horario": r"horario|abre|fecha|funcionamento",
}


def campos_pedidos(texto):
    n = sem_acento(texto)
    pedidos = [c for c, padrao in _CAMPOS.items() if re.search(padrao, n)]
    if re.search(r"roteador|wi-?fi 6", n):
        for c in ("preco", "alcance", "portas_gigabit", "mu_mimo"):
            if c not in pedidos:
                pedidos.append(c)
    return pedidos


def _preco_brl(bruto):
    for m in re.finditer(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|"
                         r"[0-9]+(?:[.,][0-9]{2})?)", bruto or ""):
        antes = sem_acento((bruto or "")[max(0, m.start() - 28):m.start()])
        if re.search(r"\d+\s*x\s*(de)?\s*$|parcela|frete|entrega", antes):
            continue
        try:
            v = float(m.group(1).replace(".", "").replace(",", "."))
        except ValueError:
            continue
        if 10 <= v <= 100000:
            return v, "R$ " + m.group(1)
    return None, None


def _janela(bruto, padrao):
    m = re.search(padrao, sem_acento(bruto or ""))
    if not m:
        return None
    return re.sub(r"\s+", " ", bruto[max(0, m.start() - 70):
                                     m.start() + 150]).strip(" -|") or None


def sintese_campos(texto, resultados):
    """Comparativo campo a campo da evidencia + conta deterministica.
    Recomendacao so com >=2 precos; campo ausente explicito."""
    campos = campos_pedidos(texto) or ["preco"]
    itens = []
    for r in (resultados or [])[:6]:
        bruto = " ".join(str(r.get(k) or "") for k in
                         ("titulo", "trecho", "trecho_pagina"))
        preco, preco_txt = _preco_brl(bruto)
        item = {"titulo": re.sub(r"\s+", " ", str(r.get("titulo") or "fonte"))[:80],
                "fonte": str(r.get("fonte") or "fonte"),
                "url": str(r.get("url_final") or r.get("url") or ""),
                "preco": preco, "preco_txt": preco_txt, "campos": {}}
        for c in campos:
            if c == "preco":
                item["campos"][c] = preco_txt
            else:
                item["campos"][c] = _janela(bruto, _CAMPOS[c])
        item["completude"] = sum(1 for v in item["campos"].values() if v)
        itens.append(item)
    itens = [i for i in itens if i["url"].startswith("http")] or itens
    itens.sort(key=lambda i: -i["completude"])
    itens = itens[:3]
    if not itens:
        return ""
    linhas = ["Comparando campo a campo pelo que as fontes trazem, Danilo:"]
    for i in itens:
        partes = ["%s: %s" % (c.replace("_", " "),
                              i["campos"].get(c) or "nao confirmado")
                  for c in campos]
        linhas.append("- %s (%s): %s. %s" % (i["titulo"], i["fonte"],
                                             "; ".join(partes), i["url"]))
    com_preco = [i for i in itens if i["preco"]]
    if len(com_preco) >= 2:
        com_preco.sort(key=lambda i: i["preco"])
        barato, caro = com_preco[0], com_preco[-1]
        dif = caro["preco"] - barato["preco"]
        pct = (dif / caro["preco"] * 100) if caro["preco"] else 0
        linhas.append("Conta: diferenca entre o mais barato e o mais caro "
                      "confirmados e R$ %.2f (%.1f por cento a menos no "
                      "mais barato)." % (dif, pct))
        completos = [i for i in com_preco
                     if i["completude"] == max(x["completude"] for x in com_preco)]
        alvo = min(completos, key=lambda i: i["preco"])
        linhas.append("Recomendacao: vale mais o %s, por %s (%s), pelo "
                      "menor preco entre os mais completos nas fontes. "
                      "Preco muda; confere no link antes de comprar."
                      % (alvo["titulo"], alvo["preco_txt"], alvo["fonte"]))
    elif len(com_preco) == 1:
        linhas.append("Recomendacao: parcial honesto, so um preco "
                      "confirmado (%s, %s); sem um segundo preco nao "
                      "indico compra nem invento numero."
                      % (com_preco[0]["preco_txt"], com_preco[0]["fonte"]))
    else:
        linhas.append("Recomendacao: nenhum preco confirmado nos trechos; "
                      "nao indico compra sem preco de fonte.")
    return "\n".join(linhas)
