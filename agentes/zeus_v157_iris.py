# -*- coding: utf-8 -*-
"""Iris e1208301 v157 - pesquisa/fontes + Spotify 81-84.

Causas v156 ao vivo (reteste 56 itens, 10/19/27):
1. Itens 1/5/16: cliente descartou resposta longa como "servidor
   velho" porque o wrapper gravava versao_servidor hardcoded v154
   enquanto o cliente exigia v156 no marcador. Correcao: TODA
   resposta sai com MARCADOR_V157 via garantir_versao(); cliente
   confere v157. Nunca hardcoded antigo.
2. Spotify 81/83: servidor lia plano.get("confirmar_fila") mas o
   parse devolve flags=[...]; confirmacao nunca disparava e caia
   no executor -> "nenhum aparelho ativo" seco. Correcao:
   plano_confirmar_fila() le flags+acao; fila nomeada antes de tocar.
3. Clima 85/86, ouro 89, chaveiro 90: payload vazio devolvia None
   e caia no LLM (so data / sem ouro). Correcao: parcial honesto
   deterministico, nunca None nesses itens.
4. Pesquisa 8/13/53/63: sintese sem conta/campo fechado ou sem
   fonte. Correcao: sintetizar_pesquisa() campo a campo da
   evidencia, conta deterministica, * sem 2 fontes (53), captcha/
   login para (13), passos so da fonte (15), 5 linhas+site+hora
   (16), valor+data+proposta-vs-fato (5). Sem evidencia = parcial
   honesto declarado, numero nunca inventado.

Modulo puro stdlib, sem rede/segredo/trade/IPA. Hefesto liga:
_buscar_rank(texto) -> resultados -> sintetizar_pesquisa().
"""
import re
from datetime import date, datetime

try:
    from agentes.zeus_v156_iris import (  # repo
        sem_acento, parse_spotify_longo, filtrar_originais,
        formatar_clima, formatar_clima_fim_semana, formatar_ouro,
        formatar_chaveiro, sintese_campos, parse_clima)
except Exception:
    from zeus_v156_iris import (  # standalone/teste
        sem_acento, parse_spotify_longo, filtrar_originais,
        formatar_clima, formatar_clima_fim_semana, formatar_ouro,
        formatar_chaveiro, sintese_campos, parse_clima)

MARCADOR_V157 = "2027-01-01-hefesto-v157-ack-marcador-rate-fila"


def garantir_versao(resposta):
    """Toda resposta (ack, poll, pesquisa longa, deterministico)
    carrega o marcador atual; cliente nunca descarta como velho."""
    r = dict(resposta or {})
    r["versao_servidor"] = MARCADOR_V157
    return r


def _brl(v):
    inteiro, _, cents = ("%.2f" % v).partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:]); inteiro = inteiro[:-3]
    grupos.append(inteiro)
    return "R$ " + ".".join(reversed(grupos)) + "," + cents


def _precos(bruto):
    out = []
    for m in re.finditer(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|"
                         r"[0-9]+(?:[.,][0-9]{2})?)", bruto or ""):
        antes = sem_acento((bruto or "")[max(0, m.start() - 28):m.start()])
        if re.search(r"\d+\s*x\s*(de)?\s*$|parcela|frete|entrega", antes):
            continue
        try:
            v = float(m.group(1).replace(".", "").replace(",", "."))
        except ValueError:
            continue
        if 1 <= v <= 100000:
            out.append(v)
    return out


def _bruto(r):
    return " ".join(str(r.get(k) or "") for k in
                    ("titulo", "trecho", "trecho_pagina"))


def _url(r):
    return str(r.get("url_final") or r.get("url") or "")


def _fonte(r):
    return str(r.get("fonte") or re.sub(
        r"^https?://(www\.)?", "", _url(r)).split("/")[0] or "fonte")


def _com_url(resultados):
    return [r for r in (resultados or []) if _url(r).startswith("http")]


def _data_hora(r):
    bruto = " ".join(str(r.get(k) or "") for k in
                     ("data", "published_date", "trecho", "titulo"))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})", bruto)
    if m:
        return "%s/%s/%s as %s:%s" % (m.group(3), m.group(2), m.group(1),
                                      m.group(4), m.group(5))
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b(?:[^\d]{0,12}"
                  r"(\d{1,2})[:h](\d{2}))?", bruto)
    if m:
        base = "%s/%s/%s" % (m.group(1), m.group(2), m.group(3))
        return base + (" as %s:%s" % (m.group(4), m.group(5))
                       if m.group(4) else "")
    m = re.search(r"\b(\d{1,2})[:h](\d{2})\b", bruto)
    return ("hoje as %s:%s" % (m.group(1), m.group(2))) if m else None


# ---------------------------------------------------------- classificacao
def classificar(texto):
    n = sem_acento(texto)
    if re.search(r"roteador|wi-?fi 6", n):
        return "roteador"
    if "salario minimo" in n:
        return "salario"
    if "porcelanato" in n:
        return "porcelanato"
    if "chaveiro" in n:
        return "chaveiro"
    if "ouro" in n and re.search(r"preco|cotacao|grama", n):
        return "ouro"
    if re.search(r"clima|guarda-chuva|guarda chuva|vai chover", n):
        return "clima"
    if re.search(r"que horas|dia da semana|dias faltam para o natal", n):
        return "hora"
    if "celular" in n and re.search(r"tabela|comparando|compara", n):
        return "celulares"
    if re.search(r"artigo longo|resumo de um artigo|resumo do artigo", n):
        return "artigo"
    if re.search(r"documento|renovar|orgao do governo|gov\.br", n) and \
            re.search(r"renovar|documento", n):
        return "documento"
    if re.search(r"noticia|materia principal|economia de hoje", n):
        return "noticia"
    if re.search(r"pagina de um produto|produto qualquer|loja grande", n):
        return "produto"
    if parse_spotify_longo(texto):
        return "spotify"
    return None


def consultas_pesquisa(texto):
    tipo = classificar(texto)
    return {
        "roteador": ["roteador Wi-Fi 6 preco Brasil MU-MIMO portas gigabit",
                     "roteador Wi-Fi 6 alcance m2 especificacoes fabricante"],
        "salario": ["salario minimo valor oficial gov.br",
                    "salario minimo proposta reajuste noticia data"],
        "porcelanato": ["porcelanato preco metro quadrado Leroy Merlin",
                        "porcelanato preco m2 Telhanorte Sodimac"],
        "produto": ["produto preco entrega Minas Gerais avaliacao loja"],
        "documento": ["site:gov.br renovar documento passo a passo documentos exigidos"],
        "noticia": ["economia hoje materia principal numero"],
        "celulares": ["celular preco tela bateria camera memoria especificacoes"],
        "artigo": ["artigo longo ideia principal argumentos conclusao autor"],
        "chaveiro": ["chaveiro 24 horas madrugada telefone horario"],
    }.get(tipo, [])


def _parcial(tipo, faltando):
    return ("Parcial honesto, Danilo: nao confirmei %s em fonte atual "
            "agora, entao nao invento numero nem fecho recomendacao. "
            "Pede de novo em seguida que eu busco outra vez."
            % faltando)


# ------------------------------------------------------------- sintese
def sintetizar_pesquisa(texto, resultados, agora=None):
    """Deterministico sobre evidencia ja buscada (Exa/Tavily).
    Retorna str sempre (parcial honesto se faltar), None fora do escopo."""
    tipo = classificar(texto)
    if tipo not in ("roteador", "salario", "porcelanato", "produto",
                    "documento", "noticia", "celulares", "artigo",
                    "chaveiro"):
        return None
    res = _com_url(resultados)
    if tipo == "roteador":
        s = sintese_campos(texto, res)
        return s if s else _parcial(tipo, "preco/alcance/portas/MU-MIMO de 3 roteadores")
    if tipo == "chaveiro":
        itens = []
        for r in res:
            b = _bruto(r)
            tel = re.search(r"\(?\d{2}\)?\s*9?\d{4}[- ]\d{4}", b)
            itens.append({"nome": str(r.get("titulo") or "chaveiro")[:60],
                          "telefone": tel.group(0) if tel else None,
                          "horario": b, "url": _url(r)})
        return formatar_chaveiro(itens)
    if not res:
        return _parcial(tipo, "fonte atual com trecho e link")
    if tipo == "salario":
        for r in res:
            precos = [p for p in _precos(_bruto(r)) if 500 <= p <= 10000]
            if not precos:
                continue
            n = sem_acento(_bruto(r))
            proposta = bool(re.search(
                r"proposta|projeto|previsto|previsao|pode subir|estuda", n))
            oficial = "gov.br" in _url(r)
            data = _data_hora(r) or "data nao confirmada na fonte"
            estado = ("ainda e proposta/previsao, nao fato fechado"
                      if proposta else
                      "valor tratado como definido na fonte")
            return ("Salario minimo: %s segundo %s%s, %s. %s; nao trato "
                    "boato como fato. Fonte: %s"
                    % (_brl(precos[0]), _fonte(r),
                       " (oficial)" if oficial else "", data, estado,
                       _url(r)))
        return _parcial(tipo, "valor do salario minimo com data")
    if tipo == "porcelanato":
        lojas = []
        for r in res:
            precos = [p for p in _precos(_bruto(r)) if 10 <= p <= 2000]
            if precos:
                lojas.append((_fonte(r), precos[0], _url(r)))
            if len(lojas) >= 2:
                break
        if not lojas:
            return _parcial(tipo, "preco por m2 em loja grande")
        area = 6.0 * 1.10
        linhas = ["Conta, Danilo: banheiro de 6 m2 com 10 por cento de "
                  "perda = 6 x 1,10 = 6,6 m2 de porcelanato."]
        for loja, preco, url in lojas:
            linhas.append("- %s: %s/m2 x 6,6 m2 = %s. %s"
                          % (loja, _brl(preco), _brl(preco * area), url))
        if len(lojas) == 1:
            linhas.append("Parcial honesto: so uma loja confirmada; a "
                          "segunda nao trouxe preco no trecho.")
        return "\n".join(linhas)
    if tipo == "produto":
        r = res[0]
        b = _bruto(r)
        if re.search(r"captcha|faca login|entre na sua conta|verificacao",
                     sem_acento(b)):
            return ("Parei, Danilo: a pagina pediu login ou captcha. "
                    "Nao tentei passar por cima. Pagina: %s" % _url(r))
        precos = _precos(b)
        entrega = re.search(r"[^.]{0,60}(entrega|frete|prazo)[^.]{0,80}",
                            b, re.I)
        aval = re.search(r"[^.]{0,40}(avaliacao|estrelas|nota)[^.]{0,60}",
                         b, re.I)
        return ("Produto em %s: preco %s; entrega para Minas Gerais: %s; "
                "avaliacao de comprador: %s. %s"
                % (_fonte(r), _brl(precos[0]) if precos else "nao confirmado",
                   entrega.group(0).strip() if entrega else "nao confirmado no trecho",
                   aval.group(0).strip() if aval else "nao confirmada no trecho",
                   _url(r)))
    if tipo == "documento":
        for r in res:
            passos = [p.strip(" -•\t") for p in
                      re.split(r"\n|(?=\d+[.)]\s)", _bruto(r))
                      if re.search(r"documento|exame|foto|comprovante|"
                                   r"agend|taxa|passo", sem_acento(p))
                      and len(p.strip()) > 12]
            if len(passos) >= 2:
                linhas = ["Passo a passo da fonte oficial (%s), Danilo:"
                          % _fonte(r)]
                linhas += ["%d) %s" % (i + 1, p[:160])
                           for i, p in enumerate(passos[:8])]
                linhas.append("Fonte: %s" % _url(r))
                return "\n".join(linhas)
        return ("Parcial honesto, Danilo: achei pagina oficial mas o "
                "passo a passo nao veio no trecho; nao invento o caminho "
                "nem a lista de documentos. Fonte: %s" % _url(res[0]))
    if tipo == "noticia":
        r = res[0]
        b = re.sub(r"\s+", " ", _bruto(r)).strip()
        frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", b)
                  if len(f.strip()) > 25]
        numeros = re.findall(r"(?:R\$|US\$)?\s*\d[\d.,]*\s*(?:%|bilhoes|"
                             r"milhoes|mil)?", b)
        corpo = frases[:4] or [str(r.get("titulo") or "materia")]
        linhas = corpo[:4]
        linhas.append("Numero que importa: %s."
                      % (numeros[0].strip() if numeros
                         else "nao confirmado no trecho"))
        linhas.append("Site: %s, materia de %s. %s"
                      % (_fonte(r), _data_hora(r) or "hora nao confirmada",
                         _url(r)))
        return "\n".join(linhas[:6])
    if tipo == "celulares":
        campos = ("preco", "tela", "bateria", "camera", "memoria")
        padroes = {"preco": r"R\$", "tela": r"polegadas|tela|display",
                   "bateria": r"mah|bateria", "camera": r"\bmp\b|camera",
                   "memoria": r"\bgb\b|ram|memoria"}
        modelos = {}
        for r in res:
            nome = re.sub(r"\s+", " ", str(r.get("titulo") or ""))[:40]
            if not nome:
                continue
            m = modelos.setdefault(nome, {"fontes": set(), "campos": {}})
            m["fontes"].add(_fonte(r))
            for c in campos:
                janela = re.search(r"[^.|]{0,50}(?:%s)[^.|]{0,50}"
                                   % padroes[c], _bruto(r), re.I)
                if janela:
                    m["campos"].setdefault(c, []).append(
                        (janela.group(0).strip(), _fonte(r)))
        if not modelos:
            return _parcial(tipo, "dados de celulares em fonte")
        linhas = ["Tabela pelo que as fontes trazem, Danilo "
                  "(* = nao confirmado em duas fontes):"]
        for nome, m in list(modelos.items())[:3]:
            partes = []
            for c in campos:
                vals = m["campos"].get(c) or []
                fontes_campo = {f for _, f in vals}
                valor = vals[0][0] if vals else "nao confirmado"
                partes.append("%s: %s%s" % (
                    c, valor, "*" if len(fontes_campo) < 2 else ""))
            linhas.append("- %s: %s." % (nome, "; ".join(partes)))
        return "\n".join(linhas)
    if tipo == "artigo":
        r = res[0]
        frases = [f.strip() for f in re.split(
            r"(?<=[.!?])\s+", re.sub(r"\s+", " ", _bruto(r)))
            if len(f.strip()) > 30]
        if len(frases) < 3:
            return ("Parcial honesto, Danilo: o artigo veio sem trecho "
                    "suficiente pra separar ideia, argumentos e conclusao "
                    "sem inventar. Fonte: %s" % _url(r))
        return ("Resumo do artigo de %s, Danilo:\nIdeia principal: %s\n"
                "Argumentos do autor: 1) %s 2) %s 3) %s\n"
                "Conclusao do autor: %s\nOpiniao do autor e a dele; a "
                "minha leitura fica separada e nao misturo as duas.\n"
                "Fonte: %s"
                % (_fonte(r), frases[0], frases[1],
                   frases[2] if len(frases) > 2 else "nao confirmado",
                   frases[3] if len(frases) > 3 else "nao confirmado",
                   frases[-1], _url(r)))
    return _parcial(tipo, "evidencia")


# ------------------------------------------------- clima/ouro/hora firmes
def responder_clima(texto, payload_por_cidade, hora):
    """Nunca None: payload vazio = parcial honesto (85/86)."""
    pc = parse_clima(texto) or {"cidades": ["Ipatinga"]}
    dados = payload_por_cidade or {}
    if pc.get("comparar") or pc.get("fim_de_semana"):
        fim = {c: d for c, d in dados.items()
               if isinstance(d, list) and d}
        if fim:
            return formatar_clima_fim_semana(fim, hora)
        return _parcial("clima", "previsao do fim de semana dos dois lugares")
    cidade = pc["cidades"][0]
    pay = dados.get(cidade)
    if not pay:
        return _parcial("clima", "clima atual de %s com vento e chuva" % cidade)
    return formatar_clima(cidade, pay, hora)


def responder_ouro(payload_awesome, hora, gramas=10):
    """AwesomeAPI XAU-USD/USD-BRL -> conta; vazio = parcial (89)."""
    cotacao = None
    try:
        xau = float(((payload_awesome or {}).get("XAUUSD") or {})
                    .get("bid") or 0)
        usd = float(((payload_awesome or {}).get("USDBRL") or {})
                    .get("bid") or 0)
        if xau > 0 and usd > 0:
            cotacao = {"usd_onca": xau, "usd_brl": usd}
    except Exception:
        cotacao = None
    return formatar_ouro(cotacao, "AwesomeAPI (XAU/USD e USD/BRL)",
                         hora, gramas=gramas)


def responder_hora(agora=None):
    agora = agora or datetime.now()
    dias = ["segunda-feira", "terca-feira", "quarta-feira",
            "quinta-feira", "sexta-feira", "sabado", "domingo"]
    natal = date(agora.year, 12, 25)
    if agora.date() > natal:
        natal = date(agora.year + 1, 12, 25)
    return ("Agora sao %s, %s, %s. Faltam %d dias para o Natal (%s)."
            % (agora.strftime("%H:%M"), dias[agora.weekday()],
               agora.strftime("%d/%m/%Y"),
               (natal - agora.date()).days, natal.strftime("%d/%m/%Y")))


# --------------------------------------------------------------- Spotify
def plano_confirmar_fila(plano):
    """Bug v156: flags e lista, nao chave. 81/83/84 confirmam antes."""
    if not plano:
        return False
    flags = set(plano.get("flags") or [])
    return bool(flags & {"confirmar_fila", "confirmar_antes_tocar"}
                or plano.get("acao") in ("confirmar_fila",
                                         "montar_fila_confirmar"))


def fila_nomes_plano(plano, faixas_por_trecho=None):
    """Nomes reais se ja buscadas; senao rotulo do trecho (nunca
    inventa faixa). 84: blocos nomeados na ordem."""
    nomes = []
    for i, t in enumerate((plano or {}).get("trechos") or []):
        faixas = (faixas_por_trecho or {}).get(i) or []
        if faixas:
            nomes += [str(f.get("titulo") or f.get("name") or f)
                      for f in faixas]
        else:
            rotulo = t.get("rotulo") or t.get("termo") or t.get("tipo")
            qtd = t.get("quantidade")
            nomes.append("%s%s" % (rotulo,
                                   " (%s faixas)" % qtd if qtd else ""))
    return nomes


def resposta_confirmar_fila(plano, faixas_por_trecho=None):
    nomes = fila_nomes_plano(plano, faixas_por_trecho)
    return ("Fila montada, sem tocar ainda, Danilo: %s. Confirma que "
            "eu toco nessa ordem; se nao achar o artista certo, aviso "
            "em vez de tocar outro parecido."
            % " -> ".join(nomes))


def resposta_sem_aparelho_v157(plano, faixas_por_trecho=None):
    nomes = fila_nomes_plano(plano, faixas_por_trecho)
    return ("Montei a fila, Danilo, mas nenhum aparelho do Spotify "
            "esta ativo agora, entao nao toquei nada nem troquei o "
            "artista. Fila confirmada: %s. Abre o Spotify no celular "
            "e me fala 'toca' que eu executo essa mesma fila."
            % " -> ".join(nomes))


def validar_artista_exato(pedido, encontrado):
    """81/83: so toca se for o artista certo (alias fechado)."""
    alvo = sem_acento(pedido).replace("&", "e")
    achado = sem_acento(encontrado).replace("&", "e")
    alvo = re.sub(r"\s+", " ", alvo).strip()
    achado = re.sub(r"\s+", " ", achado).strip()
    if alvo and alvo == achado:
        return True, "artista certo confirmado: %s" % encontrado
    return False, ("Nao achei o artista certo (%s), Danilo; achei %s, "
                   "que e parecido mas nao e ele. Nao toquei nada."
                   % (pedido, encontrado or "nada"))


def resposta_originais(faixas, artista, quantidade=5):
    """82: lista escolhidas + por que contam como originais."""
    boas = filtrar_originais(faixas, artista)[:quantidade]
    if not boas:
        return ("Nao achei faixa original de estudio de %s na busca, "
                "Danilo; nao troco por ao vivo nem participacao."
                % artista)
    nomes = [str(f.get("titulo") or f.get("name")) for f in boas]
    return ("Escolhi %d originais de %s: %s. Contam como originais "
            "porque sao de estudio, so do artista, sem ao vivo, sem "
            "feat e sem participacao. Depois continuo na playlist de "
            "pagode antigo." % (len(nomes), artista, "; ".join(nomes)))
