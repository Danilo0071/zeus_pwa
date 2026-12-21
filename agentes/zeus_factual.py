"""Roteador factual/atual do Zeus (ordem Danilo 16/12).

Pergunta factual ou atual em linguagem normal, SEM palavra magica,
nao pode cair na LLM generica dizendo "sem acesso a internet":
roteia automatico para os alimentadores reais antes da LLM —
clima vai para zeus_clima (Open-Meteo), o resto vai para
zeus_pesquisa_fonte (item 9: motores + fonte conferida com link,
trecho do corpo e hash). Se a fonte falhar, a resposta diz que
tentou, com motores e erro exato — nunca "bloqueador sem internet".

Conversa, opiniao e pedido de codigo NAO forcam busca: devolve
None e o fluxo normal segue.
"""
import json
import logging
import os
import threading
import re
import unicodedata
import urllib.parse
import urllib.request
import html as _html
import time as _time_mod
import tempfile

log=logging.getLogger(__name__)
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo=None


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


# Nunca busca: opiniao, codigo, conversa, criacao.
_SEM_BUSCA = (
    "o que voce acha", "sua opiniao", "na sua opiniao", "voce prefere",
    "escreve um codigo", "escreva um codigo", "cria um codigo",
    "crie um codigo", "faz um codigo", "faca um codigo", "programa em",
    "corrige esse codigo", "corrija esse codigo", "debug", "refatora",
    "escreve um poema", "escreva um poema", "conta uma piada",
    "conte uma piada", "inventa uma historia", "cria uma historia",
    "como voce esta", "tudo bem", "bom dia", "boa tarde", "boa noite",
    "quem e voce", "seu nome",
)

# Sinais fortes de factual/atual: qualquer um roteia.
_FORTES = (
    "sensacao termica", "previsao do tempo", "vai chover", "ta chovendo",
    "cotacao", "preco do", "preco da", "preco de", "quanto esta",
    "quanto ta", "quanto custa hoje", "qual o valor", "qual valor",
    "taxa selic", "selic hoje", "dolar hoje", "euro hoje",
    "bitcoin hoje", "bitcoin agora", "noticia", "noticias",
    "quem ganhou", "quem venceu", "resultado do jogo",
    "placar", "ultimas noticias", "aconteceu hoje", "novidade",
    "novidades", "ultimas", "ultimos", "dark web", "deep web",
    "manchete", "manchetes", "o que ta rolando", "o que esta rolando",
    "acontecimentos", "tendencia", "tendencias", "lancamento",
    "lancamentos", "me atualiza", "atualizacoes", "o que saiu",
    "saiu algo", "preco atual", "valor atual", "cotacao atual",
    "pesquisa na internet", "pesquise na internet", "busca na internet",
    "busque na internet", "procura na internet", "traga a fonte",
    "com fonte", "fonte conferida", "melhor preco", "joalheria",
    "joalherias", "alianca", "onde comprar", "preco do ouro",
    "valor do ouro", "cotacao do ouro", "ouro hoje",
)

# Marcador temporal + pergunta = factual atual.
_TEMPORAIS = ("hoje", "agora", "atualmente", "neste momento",
              "essa semana", "este ano", "ultimo", "ultima", "ultimos",
              "ultimas", "recente", "recentes", "novidade", "novidades")
_PERGUNTA = ("qual", "quanto", "quantos", "quem", "quando", "onde",
             "como esta", "como ta", "o que aconteceu", "me diz",
             "me fala", "sabe", "me traz", "traz", "me conta",
             "conta", "mostra", "quero saber")


# --- Relogio deterministico (16/12 v3) ---
# Hora/data NUNCA vem da LLM nem de busca: codigo, fuso fixo
# America/Sao_Paulo. Zeus respondeu 14:32 quando era 14:29.
_RELOGIO=("que horas","que hora e","que hora sao","hora agora",
 "horas sao","horario agora","data de hoje","data hoje","que dia e hoje",
 "que dia hoje","dia da semana","dia de hoje","hoje e que dia",
 "amanha e que dia","ontem foi que dia")
_DIAS=("segunda-feira","terca-feira","quarta-feira","quinta-feira",
 "sexta-feira","sabado","domingo")
_DIAS_FMT=("segunda-feira","terça-feira","quarta-feira","quinta-feira",
 "sexta-feira","sábado","domingo")
_MESES=("janeiro","fevereiro","marco","abril","maio","junho","julho",
 "agosto","setembro","outubro","novembro","dezembro")
_MESES_FMT=("janeiro","fevereiro","março","abril","maio","junho","julho",
 "agosto","setembro","outubro","novembro","dezembro")

def eh_relogio(texto):
    n=_norm(texto)
    return any(r in n for r in _RELOGIO)

def _agora_sp(agora=None):
    if agora is not None:
        return agora
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo("America/Sao_Paulo"))
    return datetime.now()

def responder_relogio(texto, agora=None):
    if not eh_relogio(texto):
        return None
    a=_agora_sp(agora)
    n=_norm(texto)
    # v12: so a informacao pedida, conversando.
    if any(k in n for k in ("data","que dia","dia da semana","hoje e")):
        return "Hoje é %s, %d de %s de %d." % (
            _DIAS_FMT[a.weekday()],a.day,_MESES_FMT[a.month-1],a.year)
    return "Agora são %02d:%02d." % (a.hour,a.minute)


def eh_factual_atual(texto):
    n = _norm(texto)
    if eh_relogio(texto):
        return True
    if any(s in n for s in _SEM_BUSCA):
        return False
    if any(f in n for f in _FORTES):
        return True
    # v19: clima/moeda em fala normal roteiam direto, sem LLM.
    # "clima de patinho" nao tinha forte nem temporal e caia na
    # LLM (pensando... resposta vazia). Idem "dolar" solto.
    if re.search(r"\b(clima|temperatura|sensacao termica|"
                 r"previsao do tempo|vai chover|ta chovendo|"
                 r"quantos graus|graus agora|umidade do ar)\b",n):
        return True
    if re.search(r"\btempo\b",n) and any(c in n for c in (
            "hoje","agora","amanha","chuva","chover","sol",
            "nublado","graus","ipatinga","cidade","fora","rua")):
        return True
    if re.search(r"\b(dolar|euro|bitcoin|btc|selic|ouro)\b",n):
        return True
    # v9: palavra sozinha curta ("guincho", "hotel", "baba")
    # ativa busca local mesmo com menos de 8 letras.
    if eh_busca_local(texto):
        return True
    if len(n) < 8:
        return False
    if any(t in n for t in _TEMPORAIS) and any(p in n for p in _PERGUNTA):
        return True
    return False


def _consulta(texto):
    """Limpa a frase para virar consulta de busca."""
    t = normalizar_cidade(str(texto or "").strip())
    t = re.sub(r"^(zeus|oi|ola)[,!\s]+", "", t, flags=re.I)
    t = re.sub(r"\b(pesquisa|pesquise|busca|busque|procura|procure)"
               r"(\s+na\s+internet)?\b[:\s]*", "", t, flags=re.I)
    t = t.strip(" ?.!\"'`")
    return " ".join(t.split()[:14]) or str(texto or "").strip()


# --- v6: consulta reescrita + fallback local OSM (16/12) ---
# Frase literal longa zerou todos os motores e o erro tecnico
# vazou. Agora: intencao+cidade normalizada, variantes curtas,
# fallback OpenStreetMap sem chave, erro do usuario limpo
# (diagnostico so log).
# --- v10: grafia errada da cidade nunca sai (16/12) ---
# Ordem Danilo: e Ipatinga, nao a grafia errada. A entrada pode
# vir errada (transcricao) e e entendida internamente, mas
# consulta, titulo, fonte, template e erro SEMPRE mostram
# Ipatinga MG. Caratinga (outra cidade) fica intacta.
_SEP_UF = r"(?:\s*[,./-]?\s*|\s*\+\s*|\s*%20\s*)"
_GRAFIA_ERRADA = re.compile(
    r"\b(?:patinga|patinhos?)(?:"
    + _SEP_UF + r"(?:mg|minas(?:\s|\+|%20)+gerais))?\b",
    re.I)
_IPATINGA_SEM_UF = re.compile(
    r"\bIpatinga\b(?!" + _SEP_UF + r"(?:MG|Minas(?:\s|\+|%20)+Gerais)\b)",
    re.I)

def normalizar_cidade(texto):
    """Grafia errada isolada na entrada = Ipatinga MG."""
    return _GRAFIA_ERRADA.sub("Ipatinga MG", str(texto or ""))

def limpar_saida_cidade(texto):
    """Trava de saida: nada que o usuario ve (resposta, titulo,
    fonte, link, erro) mostra a grafia errada; Ipatinga sempre
    acompanhada de MG."""
    if texto is None:
        return None
    t = _GRAFIA_ERRADA.sub("Ipatinga MG", str(texto))
    t = re.sub(r"\bIpatinga\s*,\s*Minas\s+Gerais\b", "Ipatinga MG",
               t, flags=re.I)
    return _IPATINGA_SEM_UF.sub("Ipatinga MG", t)

def _cidade_local(n):
    if "caratinga" in n:
        return "Caratinga MG"
    return "Ipatinga MG"  # padrao Danilo, com ou sem cidade citada


# --- v12: so a informacao pedida, conversando (16/12) ---
# Ordem Danilo: nada de pagina inteira nem encher de leitura.
# Preco/servico/local: maximo 3 itens curtos. Noticia/factual/
# dark web: resumo curto. Link/endereco/fonte detalhe so quando
# pedido; sem pedido, oferece no fim. Dump tecnico nunca sai.
def _pediu(texto, *palavras):
    n=_norm(normalizar_cidade(texto))
    return any(re.search(r"\b%s\b"%re.escape(k),n) for k in palavras)

def _pediu_link(texto):
    return _pediu(texto,"link","url","site","fonte","marketplace",
                  "instagram","facebook")

def _pediu_endereco(texto):
    return _pediu(texto,"endereco","onde fica","localizacao","mapa",
                  "como chego")

def _pediu_telefone(texto):
    return _pediu(texto,"telefone","numero","contato","whatsapp",
                  "ligar","liga")

def _texto_curto(texto, limite=210):
    t=limpar_saida_usuario(texto) or ""
    t=re.sub(r"\[([^\]]+)\]\([^)]+\)",r"\1",t)
    t=re.sub(r"https?://\S+","",t)
    t=re.sub(r"\bhash\b\s*:?\s*\S+","",t,flags=re.I)
    t=re.sub(r"^\s*(?:fonte|source)\s*:\s*https?://\S+\s*","",t,flags=re.I|re.M)
    t=re.sub(r"^\s*(?:fonte|source)\s*:\s*","",t,flags=re.I|re.M)
    t=re.sub(r"[*_`#>]+","",t)
    linhas=[]
    for linha in t.splitlines():
        linha=re.sub(r"\s+"," ",linha).strip(" -•\t")
        # v22: linha que vira so rotulo (URL apagada acima)
        # nao sai: "Marketplace: Instagram:" vazio (17/12 12:12).
        if linha and _norm(linha).rstrip(":").strip() not in (
                "fonte conferida","busca publica","resultado",
                "resultados","aqui esta","aqui estao","marketplace",
                "instagram","link","fonte","source"):
            linhas.append(linha)
    t=" ".join(linhas)
    t=re.sub(r"\s+([,.;:!?])",r"\1",t).strip()
    if len(t)>limite:
        corte=t[:limite].rsplit(" ",1)[0].rstrip(" ,;:")
        t=corte+"…"
    return limpar_saida_cidade(t)

def _nome_curto(nome, fallback=""):
    nome=_texto_curto(nome,90)
    nome=re.split(r"\s*[|–—]\s*",nome)[0].strip()
    nome=re.split(r",\s*(?:preco|preço|telefone|endereco|endereço)\b",
                  nome,flags=re.I)[0].strip()
    nome=re.sub(r"\s*\.\s*Fonte:.*$","",nome,flags=re.I)
    nome=re.sub(r"\s*\(@[^)]+\)","",nome)  # v13: sem @handle
    nome=re.sub(r"\s+(?:em|de|no|na)\s+Ipatinga(?:\s+MG)?$","",
                nome,flags=re.I)
    nome=re.sub(r"\s+Ipatinga(?:\s+MG)?$","",nome,flags=re.I)
    nome=re.sub(r"^(?:loja|lojas)\s+de\s+","Loja de ",nome,flags=re.I)
    return nome or fallback

def _extrair_precos(texto):
    # v22: R$0/R$1 de snippet nao e preco conferido.
    out=[]
    for preco in re.findall(r"R\$\s?[\d.]+(?:,\d{2})?",str(texto or "")):
        try:
            valor=float(preco.replace("R$","").strip()
                        .replace(".","").replace(",","."))
        except Exception:
            continue
        if valor>=10 and preco not in out:
            out.append(preco)
    return out

def _extrair_telefones(texto):
    achados=re.findall(
        r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?(?:9\s*)?\d{4}[- ]\d{4}",
        str(texto or ""))
    out=[]
    for tel in achados:
        tel=re.sub(r"\s+"," ",tel).strip()
        if tel not in out:
            out.append(tel)
    return out

def _oferta_detalhe(texto, tipo="link"):
    if tipo=="local":
        if _pediu_link(texto) and not _pediu_endereco(texto):
            return "Quer o endereço?"
        if _pediu_endereco(texto) and not _pediu_link(texto):
            return "Quer o link?"
        if _pediu_link(texto) and _pediu_endereco(texto):
            return ""
        return "Quer link ou endereço?"
    if _pediu_link(texto):
        return ""
    return "Quer o link?"

def _com_oferta(linhas, texto, tipo="link"):
    # v13: oferta UMA vez (guard compactava de novo e duplicava
    # "Quer link ou endereço?" no Telegram 16/12 16:00).
    linhas=[str(x).strip() for x in linhas if str(x).strip()]
    dedup=[]
    for linha in linhas:
        if _norm(linha) not in [_norm(x) for x in dedup]:
            dedup.append(linha)
    linhas=dedup
    oferta=_oferta_detalhe(texto,tipo)
    # v16: oferta e UMA so. Se a resposta ja traz uma oferta
    # ("Quer que eu tente de novo?", "Quer link ou endereço?")
    # embutida numa linha/frase, nao acrescenta outra no fim
    # (print 16/12 17:43: timeout do ouro + "Quer link ou
    # endereço?" duplicando a oferta).
    normas=[_norm(x) for x in linhas]
    ja_ofertou=any(
        "quer que eu tente de novo" in n
        or _norm(oferta).rstrip("?") in n
        or re.search(r"\bquer\b[^?]*\?$",n)
        for n in normas) if oferta else True
    if oferta and not ja_ofertou:
        linhas.append(oferta)
    return limpar_saida_cidade("\n".join(linhas))

def _resumo_resultado(res, saida):
    res=res if isinstance(res,dict) else {}
    titulo=_texto_curto(res.get("titulo") or res.get("title") or "",150)
    trecho=_texto_curto(res.get("trecho") or res.get("snippet") or
                        res.get("descricao") or res.get("description") or "",210)
    limpa=_texto_curto(saida,260)
    if trecho and _norm(trecho) not in ("trecho conferido",):
        return trecho
    if limpa and _norm(limpa) not in ("trecho conferido",):
        # Remove titulo repetido no comeco do formatado.
        if titulo and _norm(limpa).startswith(_norm(titulo)):
            resto=limpa[len(titulo):].strip(" -–—:.")
            if resto:
                return _texto_curto(resto,210)
        return _texto_curto(limpa,210)
    return titulo or trecho

def _formatar_resultado_curto(texto,res,saida):
    """Web -> conversa curta: nome/preco/telefone ou resumo."""
    res=res if isinstance(res,dict) else {}
    url=res.get("url") or ""
    if not url:
        m=re.search(r"https?://\S+",str(saida or ""))
        url=m.group(0).rstrip(").,") if m else ""
    bruto=" ".join(str(x or "") for x in (
        res.get("titulo"),res.get("trecho"),saida))
    titulo=res.get("titulo") or res.get("title") or ""
    if not titulo and saida:
        titulo=str(saida).splitlines()[0]
    nome=_nome_curto(titulo,termo_local(texto).capitalize())
    precos=_extrair_precos(bruto) if url else []
    telefones=_extrair_telefones(bruto) if url else []
    endereco=_texto_curto(res.get("endereco") or res.get("address") or "",120)
    if eh_intencao_compra_preco(texto):
        linha="%s: %s"%(nome,precos[0] if precos
                         else "sem preço conferido")
        linhas=[linha]
        if _pediu_endereco(texto):
            linhas.append("Endereço: %s"%(endereco or
                                           "sem endereço conferido"))
        if _pediu_link(texto) and url:
            linhas.append("Link: %s"%limpar_saida_cidade(url))
        return _com_oferta(linhas,texto,"local")
    if eh_busca_local(texto) and not eh_noticia_local(texto):
        servico=bool(servico_local(texto) or extrair_servico_livre(texto))
        if servico or _pediu_telefone(texto):
            linha="%s: %s"%(nome,telefones[0] if telefones
                             else "sem número conferido")
        else:
            linha=nome
        linhas=[linha]
        if _pediu_endereco(texto):
            linhas.append("Endereço: %s"%(endereco or
                                           "sem endereço conferido"))
        if _pediu_link(texto) and url:
            linhas.append("Link: %s"%limpar_saida_cidade(url))
        return _com_oferta(linhas,texto,"local")
    resumo=_resumo_resultado(res,saida)
    if not resumo:
        resumo="Não conferi isso agora."
    linhas=[resumo]
    if _pediu_link(texto) and url:
        linhas.append("Link: %s"%limpar_saida_cidade(url))
    return _com_oferta(linhas,texto,"link")

def _resposta_itens_locais(texto, lojas):
    """OSM -> maximo 3 itens; singular quando mais perto/conta."""
    lojas=[x for x in (lojas or []) if isinstance(x,dict)
           and x.get("nome") and not _nome_login(x.get("nome"))]
    termo=termo_local(texto)
    comercio=eh_intencao_compra_preco(texto)
    servico=bool(servico_local(texto) or extrair_servico_livre(texto))
    if not lojas:
        if comercio:
            linha="Não conferi preço de %s em Ipatinga MG agora."%termo
        elif servico or _pediu_telefone(texto):
            linha="Não conferi número de %s em Ipatinga MG agora."%termo
        else:
            linha="Não conferi %s em Ipatinga MG agora."%termo
        if _pediu_link(texto):
            return limpar_saida_cidade(linha+"\n"+links_busca_publica(texto))
        return _com_oferta([linha],texto,"link")
    n=_norm(normalizar_cidade(texto))
    singular=any(k in n for k in ("mais perto","perto de mim",
                 "mais em conta","mais barato")) and servico
    if singular:
        # Um so: prefere quem tem telefone/preco na fonte.
        lojas=sorted(lojas,key=lambda x:0 if (
            x.get("telefone") or x.get("preco") or x.get("price")) else 1)
        lojas=lojas[:1]
    else:
        lojas=lojas[:3]
    linhas=[]
    for loja in lojas:
        nome=_nome_curto(loja.get("nome"),termo.capitalize())
        preco=loja.get("preco") or loja.get("price") or ""
        telefone=loja.get("telefone") or ""
        if comercio:
            linha="%s: %s"%(nome,preco or "sem preço conferido")
        elif servico or _pediu_telefone(texto):
            linha="%s: %s"%(nome,telefone or "sem número conferido")
        else:
            linha=nome
        if _pediu_endereco(texto):
            linha+=" — %s"%(loja.get("endereco") or
                            "sem endereço conferido")
        if _pediu_link(texto) and loja.get("fonte"):
            linha+="\nLink: %s"%limpar_saida_cidade(loja["fonte"])
        linhas.append(linha)
    return _com_oferta(linhas,texto,"local")

def compactar_resposta_curta(pergunta,resposta):
    """Guard v12: factual/resumo da LLM vira conversa curta."""
    texto=limpar_saida_usuario(resposta) or ""
    if not texto:
        return texto
    # v16: falha com oferta de tentar de novo ja e a resposta
    # curta inteira; guard nao compacta nem soma oferta de
    # link/endereco (duplicava a oferta no timeout do ouro).
    if "quer que eu tente de novo" in _norm(texto):
        # v22: falha com links preenchidos sai inteira; _texto_curto
        # apagava URL e deixava "Marketplace: Instagram:" vazio.
        if "http" in texto:
            return limpar_saida_cidade(texto)
        return _texto_curto(texto,180)
    # Codigo inteiro nao despeja se nao pediu mostrar no chat.
    if "```" in texto and not _pediu(pergunta,"mostra","mostre",
                                      "exibe","exiba","aqui"):
        return "Pronto. Quer que eu mostre o código aqui?"
    pediu_link=_pediu_link(pergunta)
    linhas=[]
    for linha in texto.splitlines():
        limpa=linha.strip()
        if not limpa:
            continue
        if not pediu_link:
            limpa=re.sub(r"https?://\S+","",limpa)
            limpa=re.sub(r"^\s*(?:fonte|source)\s*:\s*","",limpa,
                         flags=re.I)
            if _norm(limpa).startswith(("link:","marketplace:",
                                        "instagram:")):
                continue
        limpa=re.sub(r"\bhash\b\s*:?\s*\S+","",limpa,flags=re.I)
        limpa=re.sub(r"[*_`#>]+","",limpa)
        limpa=re.sub(r"\s+"," ",limpa).strip(" -•\t")
        if limpa and _norm(limpa).rstrip(":") not in (
                "aqui esta","aqui estao","resultado","resultados",
                "busca publica","fonte conferida") and \
                _norm(limpa) not in [_norm(x) for x in linhas]:
            linhas.append(limpa)
    if not linhas:
        return "Não conferi isso agora."
    # Lista: maximo 3 itens. Texto corrido: maximo 3 frases curtas.
    if len(linhas)>1:
        linhas=linhas[:3]
        linhas=[_texto_curto(x,180) for x in linhas]
    else:
        frases=re.split(r"(?<=[.!?])\s+",linhas[0])
        linhas=[_texto_curto(" ".join(frases[:3]),360)]
    tipo="local" if eh_busca_local(pergunta) else "link"
    if eh_relogio(pergunta):
        return linhas[0]
    return _com_oferta(linhas,pergunta,tipo)

def variantes_consulta(texto):
    n=_norm(normalizar_cidade(texto))
    cidade=_cidade_local(n)
    if any(k in n for k in ("joalheria","alianca","ouro")):
        produto="colar" if "colar" in n else "aliança"
        return [limpar_saida_cidade(v) for v in (
                "joalherias %s %s ouro preço"%(cidade,produto),
                "%s ouro 18k %s"%(produto,cidade),
                "joalheria centro %s"%cidade)]
    base=_consulta(normalizar_cidade(texto))
    out=[base]
    if "ipatinga" in n and "mg" not in n:
        out.append(base+" MG")
    return list(dict.fromkeys(limpar_saida_cidade(v) for v in out))

def _osm_get(url,params=None,data=None,timeout=12):
    if params:
        url=url+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,data=data,headers={
        "User-Agent":"ZeusBuscaLocal/1.0 (uso pessoal)"})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def _osm_chamar(get,url,params=None,data=None,timeout=12):
    try:
        return get(url,params=params,data=data,timeout=timeout)
    except TypeError:
        return get(url,params=params,data=data)

# v17: coordenada conhecida evita a ida ao Nominatim antes do
# Overpass (2 chamadas sequenciais) na cidade padrao.
_COORDS_CIDADE={"ipatinga mg":(-19.4686,-42.5367)}
_OVERPASS_URLS=("https://overpass-api.de/api/interpreter",
 "https://overpass.kumi.systems/api/interpreter",
 "https://maps.mail.ru/osm/tools/overpass/api/interpreter")
def _overpass_paralelo(get,q,timeout):
    # v21: espelho unico 502/timeout em producao matava loja local.
    import threading as _th
    caixa={}
    def _run(url):
        try:
            d=_osm_chamar(get,url,data=urllib.parse.urlencode({"data":q}).encode(),timeout=timeout)
            if isinstance(d,dict) and d.get("elements") is not None and "dados" not in caixa:
                caixa["dados"]=d
        except Exception as exc:
            caixa.setdefault("erros",[]).append(repr(exc))
    ts=[_th.Thread(target=_run,args=(u,),daemon=True) for u in _OVERPASS_URLS]
    [t.start() for t in ts]
    limite=_time.monotonic()+timeout+0.5
    while _time.monotonic()<limite and "dados" not in caixa and any(t.is_alive() for t in ts):
        _time.sleep(0.03)
    if "dados" not in caixa:
        raise RuntimeError("overpass espelhos falharam %r"%(caixa.get("erros"),))
    return caixa["dados"]

def _nominatim_locais(termo,cidade,get,timeout):
    """v22: Overpass morto (502/non-JSON 17/12) -> Nominatim
    q=<termo> <cidade>. Nome/endereco/telefone so da fonte."""
    try:
        dados=_osm_chamar(get,"https://nominatim.openstreetmap.org/search",
                {"q":"%s %s"%(termo,cidade),"format":"json","limit":10,
                 "addressdetails":1,"extratags":1},timeout=timeout)
    except Exception as exc:
        log.warning("N::NOMINATIM=falhou erro=%r",exc)
        return []
    out=[]
    for el in dados or []:
        nome=str(el.get("name") or "").strip()
        if not nome:
            nome=str(el.get("display_name") or "").split(",")[0].strip()
        if not nome:
            continue
        extra=el.get("extratags") or {}
        item={"nome":limpar_saida_cidade(nome),
              "endereco":limpar_saida_cidade(
                  el.get("display_name") or ""),
              "telefone":(extra.get("contact:phone") or extra.get("phone")
                          or extra.get("contact:mobile") or ""),
              "fonte":limpar_saida_cidade(
                  "https://www.openstreetmap.org/%s/%s"
                  %(el.get("osm_type","node"),el.get("osm_id","")))}
        if item not in out:
            out.append(item)
    return out[:10]

def buscar_joalherias_osm(cidade="Ipatinga MG",get=None,timeout=4.0):
    """Nominatim (geocode) + Overpass shop=jewellery, sem chave.
    Devolve [{nome,endereco,fonte}] ou [] — nunca inventa."""
    cidade=limpar_saida_cidade(normalizar_cidade(cidade))
    get=get or _osm_get
    try:
        coords=_COORDS_CIDADE.get(_norm(cidade))
        if coords:
            lat,lon=coords
        else:
            geo=_osm_chamar(get,"https://nominatim.openstreetmap.org/search",
                    {"q":cidade,"format":"json","limit":1},
                    timeout=timeout)
            if not geo:
                return []
            lat,lon=float(geo[0]["lat"]),float(geo[0]["lon"])
        q=('[out:json][timeout:%d];(node["shop"~"jewellery|gold"]'
           '(around:8000,%f,%f);way["shop"~"jewellery|gold"]'
           '(around:8000,%f,%f););out center tags 15;'
           %(max(1,int(timeout)),lat,lon,lat,lon))
        dados=_overpass_paralelo(get,q,timeout)
    except Exception as exc:
        log.warning("N::OSM=falhou erro=%r",exc)
        return _nominatim_locais("joalheria",cidade,get,timeout)
    out=[]
    for el in (dados or {}).get("elements",[]):
        tags=el.get("tags") or {}
        nome=(tags.get("name") or "").strip()
        if not nome:
            continue
        partes=[tags.get("addr:street"),tags.get("addr:housenumber"),
                tags.get("addr:suburb"),tags.get("addr:city")]
        end=", ".join(str(x) for x in partes if x)
        item={"nome":limpar_saida_cidade(nome),
              "endereco":limpar_saida_cidade(end),
              "fonte":limpar_saida_cidade(
                  "https://www.openstreetmap.org/%s/%s"
                  %(el.get("type","node"),el.get("id","")))}
        if item not in out:
            out.append(item)
    return out[:10]

def _resposta_local_osm(texto,buscar_local=None):
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    lojas=(buscar_local or buscar_joalherias_osm)(cidade)
    return _resposta_itens_locais(texto,lojas)

# --- v7: busca local generica (16/12) ---
# Nao so joalheria: qualquer loja/produto/servico/noticia local.
# Variantes web + Marketplace + Instagram + noticias + OSM/mapa.
# Sem login, sem inventar preco: bloqueado vira link publico de
# busca montado + resultados web/OSM com fonte.
_CATEGORIAS = {
 "joalheria": ("joalheria","alianca","ouro"),
 "tenis": ("tenis","sapato","calcado","sneaker"),
 "mecanico": ("mecanico","oficina","auto eletrica","borracharia"),
 "farmacia": ("farmacia","remedio"),
 "supermercado": ("supermercado","mercado","mercearia"),
 "padaria": ("padaria","pao"),
 "restaurante": ("restaurante","pizzaria","lanchonete","comida","almoco"),
 "barbearia": ("barbearia","barbeiro","salao de beleza","cabeleireiro"),
 "pet shop": ("pet shop","petshop","veterinario","racao"),
 "celular": ("celular","smartphone","iphone","eletronico"),
 "roupa": ("roupa","camisa","vestido","moda"),
 "movel": ("movel","moveis","sofa","geladeira","fogao"),
 "material de construcao": ("material de construcao","cimento","tinta"),
 "dentista": ("dentista","clinica odontologica"),
 "academia": ("academia","musculacao"),
}
_OSM_TAGS = {
 "joalheria": '["shop"~"jewellery|gold"]',
 "tenis": '["shop"="shoes"]',
 "mecanico": '["shop"="car_repair"]',
 "farmacia": '["amenity"="pharmacy"]',
 "supermercado": '["shop"~"supermarket|convenience"]',
 "padaria": '["shop"="bakery"]',
 "restaurante": '["amenity"~"restaurant|fast_food"]',
 "barbearia": '["shop"="hairdresser"]',
 "pet shop": '["shop"="pet"]',
 "celular": '["shop"="mobile_phone"]',
 "roupa": '["shop"="clothes"]',
 "movel": '["shop"="furniture"]',
 "material de construcao": '["shop"~"doityourself|hardware"]',
 "dentista": '["amenity"="dentist"]',
 "academia": '["leisure"="fitness_centre"]',
}
_LOCAL_SINAIS = ("loja","lojas","onde comprar","comprar","vende","vendem",
 "marketplace","instagram","perto de mim","perto daqui","na cidade",
 "servico","conserto","assistencia","entrega","delivery","preco")

# --- v8: servico/profissional dia a dia, termo livre (16/12) ---
# Qualquer coisa: guincho mais perto, chaveiro, encanador...
# Nome/telefone/endereco SO da fonte (OSM/web); nunca inventa.
_SERVICOS = {
 "guincho": (("guincho","reboque","socorro mecanico"), None),
 "chaveiro": (("chaveiro","chave codificada"), '["craft"="key_cutter"]'),
 "encanador": (("encanador","bombeiro hidraulico","desentupidora"), '["craft"="plumber"]'),
 "eletricista": (("eletricista","eletrica residencial"), '["craft"="electrician"]'),
 "borracheiro": (("borracheiro","borracharia","pneu furado"), '["shop"="tyres"]'),
 "dedetizacao": (("dedetizacao","dedetizadora","dedetizador","controle de pragas"), None),
 "pedreiro": (("pedreiro","mestre de obras"), None),
 "pintor": (("pintor",), '["craft"="painter"]'),
 "marceneiro": (("marceneiro","marcenaria"), '["craft"="carpenter"]'),
 "serralheiro": (("serralheiro","serralheria"), None),
 "vidraceiro": (("vidraceiro","vidracaria"), None),
 "tecnico de geladeira": (("tecnico de geladeira","conserto de geladeira"), None),
 "tecnico de ar condicionado": (("ar condicionado","climatizacao"), '["craft"="hvac"]'),
 "diarista": (("diarista","faxineira","faxina"), None),
 "motoboy": (("motoboy","entregador","motofrete"), None),
 "frete": (("frete","carreto","mudanca"), None),
 "jardineiro": (("jardineiro","jardinagem","poda"), '["craft"="gardener"]'),
 "fotografo": (("fotografo","fotografia"), '["craft"="photographer"]'),
 "costureira": (("costureira","costura","alfaiate"), '["craft"="tailor"]'),
 "sapateiro": (("sapateiro","conserto de sapato"), '["craft"="shoemaker"]'),
}
# --- v9: dicionario amplo palavras mais usadas (16/12) ---
# Ordem Danilo: guincho, chaveiro, torneiro, eletricista e por ai
# vai — palavra sozinha ou pergunta curta ativa a busca local em
# Ipatinga MG. Profissao/servico/comercio comum pt-BR, sinonimos
# e plural; tag OSM quando existe, senao name~termo no fallback.
_DICIONARIO_LOCAL = {
 "torneiro": (("torneiro mecanico","torneiro","tornearia","torno mecanico"), None),
 "soldador": (("soldador","soldagem","solda"), None),
 "funileiro": (("funileiro","funilaria","lanternagem","lataria e pintura"), '["shop"="car_repair"]'),
 "tapeceiro": (("tapeceiro","tapecaria","estofador","reforma de sofa"), None),
 "relojoeiro": (("relojoeiro","relojoaria","conserto de relogio"), '["craft"="watchmaker"]'),
 "afiador": (("afiador","amolador","afiacao","amolar faca"), None),
 "calheiro": (("calheiro","calhas","instalador de calha"), None),
 "gesseiro": (("gesseiro","gesso","drywall","forro de gesso"), None),
 "azulejista": (("azulejista","azulejo","revestimento ceramico","colocador de piso"), None),
 "mecanico": (("mecanico","oficina mecanica","auto eletrica"), '["shop"="car_repair"]'),
 "cuidador": (("cuidador de idosos","cuidador","cuidadora"), None),
 "baba": (("baba","babysitter"), None),
 "professor particular": (("professor particular","aula particular","reforco escolar","professora particular"), None),
 "tecnico de celular": (("tecnico de celular","conserto de celular","assistencia tecnica de celular","troca de tela"), '["shop"="mobile_phone"]'),
 "tecnico de lavadora": (("tecnico de lavadora","conserto de maquina de lavar","maquina de lavar roupa"), None),
 "instalador": (("instalador",), None),
 "montador de moveis": (("montador de moveis","montagem de moveis","montador"), None),
 "delivery": (("delivery","entrega de comida"), None),
 "farmacia": (("farmacia","drogaria"), '["amenity"="pharmacy"]'),
 "padaria": (("padaria","panificadora"), '["shop"="bakery"]'),
 "mercado": (("supermercado","mercado","mercearia","sacolao"), '["shop"~"supermarket|convenience"]'),
 "restaurante": (("restaurante","pizzaria","lanchonete","churrascaria","marmitex"), '["amenity"~"restaurant|fast_food"]'),
 "barbearia": (("barbearia","barbeiro"), '["shop"="hairdresser"]'),
 "salao de beleza": (("salao de beleza","cabeleireiro","cabeleireira","manicure","pedicure","salao"), '["shop"~"hairdresser|beauty"]'),
 "petshop": (("petshop","pet shop","banho e tosa"), '["shop"="pet"]'),
 "veterinario": (("veterinario","clinica veterinaria","hospital veterinario"), '["amenity"="veterinary"]'),
 "dentista": (("dentista","clinica odontologica","odontologia"), '["amenity"="dentist"]'),
 "academia": (("academia","musculacao","crossfit","pilates"), '["leisure"="fitness_centre"]'),
 "escola": (("escola","colegio"), '["amenity"="school"]'),
 "creche": (("creche","bercario","educacao infantil"), '["amenity"="kindergarten"]'),
 "hotel": (("hotel","hospedagem"), '["tourism"="hotel"]'),
 "pousada": (("pousada",), '["tourism"="guest_house"]'),
 "posto de gasolina": (("posto de gasolina","posto de combustivel","posto"), '["amenity"="fuel"]'),
 "oficina": (("oficina",), '["shop"="car_repair"]'),
 "autopecas": (("autopecas","auto pecas","pecas automotivas"), '["shop"="car_parts"]'),
 "material de construcao": (("material de construcao","deposito de construcao","cimento","areia e brita"), '["shop"~"doityourself|hardware"]'),
 "papelaria": (("papelaria","material escolar"), '["shop"="stationery"]'),
 "otica": (("otica","oculos de grau"), '["shop"="optician"]'),
 "joalheria": (("joalheria","joalherias","alianca de ouro"), '["shop"~"jewellery|gold"]'),
}
_SERVICOS.update(_DICIONARIO_LOCAL)
# Plurais simples de cada sinonimo ("guinchos", "chaveiros"...).
for _termo,_par in list(_SERVICOS.items()):
    _sins,_tag=_par
    _SERVICOS[_termo]=(tuple(dict.fromkeys(
        list(_sins)+[s+"s" for s in _sins
                     if not s.endswith("s") and " " not in s])),_tag)
_PERTO = ("mais perto","perto de mim","perto daqui","perto","proximo",
          "proxima","na regiao","aqui perto")
def servico_local(texto):
    """Palavra do dicionario (fronteira de palavra); sinonimo mais
    longo vence ("oficina mecanica"->mecanico, "posto de
    gasolina"->posto de gasolina, "salao de beleza"->salao)."""
    n=_norm(normalizar_cidade(texto))
    if "mercado financeiro" in n or "mercado de acoes" in n:
        n=n.replace("mercado financeiro","").replace("mercado de acoes","")
    if "salao de festas" in n:
        n=n.replace("salao de festas","")
    melhor=None
    for termo,(sinonimos,_tag) in _SERVICOS.items():
        for k in sinonimos:
            if re.search(r"\b%s\b"%re.escape(k),n):
                if melhor is None or len(k)>len(melhor[1]):
                    melhor=(termo,k)
    return melhor[0] if melhor else None

def extrair_servico_livre(texto):
    """Termo livre: 'preciso de um X', 'procura X', 'X mais perto',
    'nome/telefone de X' — qualquer servico, sem lista fechada."""
    n=_norm(normalizar_cidade(texto))
    # v14: pergunta de preco/metal nunca vira servico livre
    # ("valor do ouro em Ipatinga" -> "valor ouro" -> template
    # telefone). Preco e comercio/cotacao, nao profissional.
    if any(k in n for k in ("ouro","joalheria","joalherias",
                            "alianca")):
        return None
    padroes=[r"preciso de (?:um |uma )?([a-z ]{3,40})",
             r"(?:procura|busca|acha|encontra|quero)(?: pra mim| para mim)? (?:um |uma )?([a-z ]{3,40})",
             r"(?:nome|telefone|contato) de (?:um |uma )?([a-z ]{3,40})",
             r"^([a-z ]{3,40}?) (?:mais perto|perto de mim|perto daqui|em ipatinga)"]
    lixo=(" mais perto"," perto de mim"," perto daqui"," perto",
          " em ipatinga"," ipatinga"," mg"," hoje"," agora",
          " pra mim"," para mim"," por favor"," zeus")
    for pat in padroes:
        m=re.search(pat,n)
        if not m:
            continue
        termo=m.group(1).strip()
        for x in lixo:
            termo=termo.replace(x," ")
        termo=re.sub(r"\s+"," ",termo).strip(" ?.!")
        palavras=[w for w in termo.split()
                  if w not in ("um","uma","o","a","de","do","da","em","que","qual","melhor","bom","boa")]
        termo=" ".join(palavras[:4])
        if len(termo)>=3 and termo not in ("voce","isso","ajuda","favor"):
            return termo
    return None


def categoria_local(texto):
    n=_norm(normalizar_cidade(texto))
    for cat, chaves in _CATEGORIAS.items():
        if any(k in n for k in chaves):
            return cat
    return None

def eh_noticia_local(texto):
    n=_norm(normalizar_cidade(texto))
    return (any(k in n for k in ("noticia","manchete","aconteceu",
            "o que ta rolando","o que esta rolando"))
            and any(k in n for k in ("ipatinga","cidade",
            "local","regiao","vale do aco")))

def eh_busca_local(texto):
    n=_norm(normalizar_cidade(texto))
    if eh_noticia_local(texto):
        return True
    if servico_local(texto):
        # v9: palavra sozinha/pergunta curta ativa; conversa longa
        # so mencionando ("meu vizinho e eletricista...") nao busca.
        if len(n.split())<=7 or "?" in str(texto or "") or any(
                re.search(r"\b%s\b"%re.escape(k),n)
                for k in _PERTO+("preciso","procura","busca",
                "acha","encontra","quero","onde","tem","qual","nome",
                "telefone","contato","ipatinga","melhor","indica",
                "recomenda","perto")):
            return True
        return False
    if extrair_servico_livre(texto) and any(
            k in n for k in _PERTO+("preciso","procura","busca","acha",
            "nome de","telefone","contato","ipatinga")):
        return True
    if categoria_local(texto) and any(
            k in n for k in _LOCAL_SINAIS+("ipatinga",
            "melhor","melhores","busca","procura","acha","encontra")):
        return True
    if any(k in n for k in ("marketplace","instagram")) and any(
            k in n for k in ("comprar","loja","preco","vende","busca",
            "procura","acha")):
        return True
    return False

def termo_local(texto):
    serv=servico_local(texto)
    if serv:
        return serv
    cat=categoria_local(texto)
    if not cat:
        livre=extrair_servico_livre(texto)
        if livre:
            return livre
    if cat:
        return cat
    n=_norm(normalizar_cidade(texto))
    for lixo in ("busca","procura","acha","encontra","loja de","lojas de",
                 "onde comprar","comprar","melhor","melhores","preco",
                 "marketplace","instagram","facebook","em ipatinga",
                 "ipatinga","pra mim","para mim","quero","me traz"):
        n=n.replace(lixo," ")
    return re.sub(r"\s+"," ",n).strip(" ?.!") or "lojas"

def variantes_busca_local(texto):
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    if eh_noticia_local(texto):
        return [limpar_saida_cidade(v) for v in (
                "notícias %s hoje"%cidade,
                "manchetes %s hoje"%cidade,
                "%s acontecimentos hoje"%cidade)]
    termo=termo_local(texto)
    if termo=="joalheria":
        base=variantes_consulta(texto)
    elif servico_local(texto) or (extrair_servico_livre(texto) and not categoria_local(texto)):
        base=["%s %s telefone"%(termo,cidade),
              "%s perto %s"%(termo,cidade)]
    else:
        base=["%s %s"%(termo,cidade),
              "loja %s %s centro"%(termo,cidade)]
    return [limpar_saida_cidade(v) for v in base+[
        "site:facebook.com/marketplace %s %s"%(termo,cidade),
        "site:instagram.com %s %s"%(termo,cidade)]]

def links_busca_publica(texto):
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    termo=termo_local(texto)
    q=urllib.parse.quote_plus(limpar_saida_cidade(
        normalizar_cidade("%s %s"%(termo,cidade))))
    return limpar_saida_cidade(
            "Marketplace: https://www.facebook.com/marketplace/"
            "search/?query=%s\n"
            "Instagram: https://www.instagram.com/explore/search/"
            "keyword/?q=%s" % (q,q))

def buscar_locais_osm(termo,cidade="Ipatinga MG",get=None,timeout=4.0):
    """OSM generico por categoria (ou nome), sem chave."""
    termo=limpar_saida_cidade(normalizar_cidade(termo))
    cidade=limpar_saida_cidade(normalizar_cidade(cidade))
    get=get or _osm_get
    filtro=_OSM_TAGS.get(termo)
    if not filtro and termo in _SERVICOS:
        filtro=_SERVICOS[termo][1]
    if not filtro:
        filtro='["name"~"%s",i]'%re.escape(termo)
    try:
        coords=_COORDS_CIDADE.get(_norm(cidade))
        if coords:
            lat,lon=coords
        else:
            geo=_osm_chamar(get,"https://nominatim.openstreetmap.org/search",
                    {"q":cidade,"format":"json","limit":1},
                    timeout=timeout)
            if not geo:
                return []
            lat,lon=float(geo[0]["lat"]),float(geo[0]["lon"])
        q=('[out:json][timeout:%d];(node%s(around:8000,%f,%f);'
           'way%s(around:8000,%f,%f););out center tags 15;'
           %(max(1,int(timeout)),filtro,lat,lon,filtro,lat,lon))
        dados=_overpass_paralelo(get,q,timeout)
    except Exception as exc:
        log.warning("N::OSM=falhou erro=%r",exc)
        return _nominatim_locais(termo,cidade,get,timeout)
    out=[]
    for el in (dados or {}).get("elements",[]):
        tags=el.get("tags") or {}
        nome=(tags.get("name") or "").strip()
        if not nome:
            continue
        partes=[tags.get("addr:street"),tags.get("addr:housenumber"),
                tags.get("addr:suburb"),tags.get("addr:city")]
        item={"nome":limpar_saida_cidade(nome),
              "endereco":limpar_saida_cidade(
                  ", ".join(str(x) for x in partes if x)),
              "telefone":(tags.get("contact:phone") or tags.get("phone")
                          or tags.get("contact:mobile") or ""),
              "fonte":limpar_saida_cidade(
                  "https://www.openstreetmap.org/%s/%s"
                  %(el.get("type","node"),el.get("id","")))}
        if item not in out:
            out.append(item)
    return out[:10]

def _resposta_local_generica(texto,buscar_local=None):
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    termo=termo_local(texto)
    fn=buscar_local or buscar_locais_osm
    try:
        lojas=fn(termo,cidade)
    except TypeError:
        lojas=fn(cidade)  # compat v6 lambda(cidade)
    return _resposta_itens_locais(texto,lojas)

# --- v11: compra/preco = comercio local, sem noticia/crime ---
# Caso vivo 16/12: "busque os melhores precos de joalheria em
# Patinho que eu comprei um colar de ouro" devolveu noticia de
# crime em joalheria + dump tecnico (fonte conferida/hash/N::).
# Intencao compra/preco/melhor preco so aceita comercio local
# relevante (categoria + loja/preco); noticia/crime/roubo/
# invasao/prejuizo e rejeitado e a busca segue para a proxima
# variante/fallback OSM+links. Sem preco com fonte: diz "sem
# preco conferido" e entrega lugares/links, nunca inventa.
# Dump tecnico nunca sai para o usuario (so log).
_COMPRA_PRECO = ("melhor preco","melhores precos","melhor preco de",
 "preco","precos","valor","cotacao","quanto custa","quanto esta",
 "onde comprar","comprar","compra",
 "loja","lojas","vende","vendem","promocao","oferta","orcamento")

def eh_preco_ouro(texto):
    """v14: valor/preco/cotacao/quanto + ouro (com/sem cidade ou
    contexto joalheria) = preco metal/joalheria. Nunca servico/
    telefone. Caso vivo 16:26: 'Qual o valor do ouro em
    Ipatinga' -> 'Entrar no Facebook: sem numero conferido'."""
    n=_norm(normalizar_cidade(texto))
    if "ouro" not in n:
        return False
    # Joia como produto ("alianca/colar de ouro", melhores precos
    # de joalheria) e busca de loja, nao cotacao do metal — so
    # vira metal com frase explicita valor/preco/cotacao do ouro.
    explicito=bool(re.search(
        r"\b(?:valor|preco|precos|cotacao)\s+(?:do|da|de)\s+ouro\b",n)
        or re.search(r"\b(?:preco|valor|cotacao)\s+ouro\b",n)
        or "ouro hoje" in n or "ouro grama" in n
        or re.search(r"\bquanto\b[^?]*\bouro\b",n))
    if any(k in n for k in ("joalherias","nas lojas","lojas de")):
        return False  # comparando lojas, nao cotacao do metal
    produto=any(k in n for k in (
        "alianca","colar","anel","pulseira","brinco","pingente",
        "corrente","joalheria","melhores precos",
        "melhor preco","comprar"))
    if produto and not explicito:
        return False
    return explicito or any(
        re.search(r"\b%s\b"%re.escape(k),n) for k in (
            "valor","preco","precos","cotacao","quanto","custa"))
_EXCLUIR_COMERCIO = (
 "crime","criminoso","criminosos","roubo","roubou","roubada",
 "furto","furtou","invasao","invadiu","invade","assalto",
 "assaltante","prejuizo","policia","preso","presa","homicidio",
 "assassinato","morreu","morte","acidente","incendio","subtraido",
 "subtraidos","noticia","noticias","manchete","manchetes",
 "jornal","portal de noticias","diario do aco","g1","itatiaia",
 "estado de minas","hoje em dia",
 # v14: pagina de login nunca e loja/servico
 "entrar no facebook","entrar no instagram","faca login",
 "fazer login","facebook login","instagram login","sign in",
 "log in","cadastre se","crie uma conta")
_COMERCIO_SINAIS = ("loja","lojas","preco","precos","r$","comprar",
 "compra","venda","vende","catalogo","produto","produtos",
 "endereco","telefone","whatsapp","centro","shopping",
 "marketplace","instagram","entrega","orcamento","a partir",
 "promocao","oferta","site oficial")
_PRODUTOS_JOALHERIA = ("joalheria","joalherias","alianca","ouro",
 "colar","anel","pulseira","brinco","relogio","prata","diamante",
 "semijoia","semijoias","pingente","corrente de ouro")

def eh_intencao_compra_preco(texto):
    if eh_preco_ouro(texto):
        return True
    n=_norm(normalizar_cidade(texto))
    if any(k in n for k in ("noticia","manchete")) and not any(
            k in n for k in ("comprar","melhor preco","melhores precos")):
        return False
    return bool(eh_busca_local(texto)
                and any(k in n for k in _COMPRA_PRECO))

def _blob_resultado(res,saida):
    partes=[str(saida or "")]
    if isinstance(res,dict):
        for chave in ("titulo","title","url","trecho","snippet",
                      "descricao","description","fonte","source",
                      "indice","motor"):
            if res.get(chave):
                partes.append(str(res[chave]))
    return _norm(" ".join(partes))

def _excluido_comercio(blob):
    return any(re.search(r"\b%s\b"%re.escape(k),blob)
               for k in _EXCLUIR_COMERCIO)

def _nome_login(nome):
    n=_norm(nome).strip(" .!|")
    return bool(n in ("entrar","login","entrar no facebook",
                      "entrar no instagram","facebook","instagram")
                or n.startswith(("entrar no ","entrar em ","faca login",
                                 "fazer login","login ","sign in",
                                 "log in","cadastre")))

def _resultado_login(res,saida=""):
    titulo=""
    if isinstance(res,dict):
        titulo=res.get("titulo") or res.get("title") or ""
        url=_norm(res.get("url") or "")
        if "/login" in url or "login.php" in url:
            return True
    if not titulo and saida:
        titulo=str(saida).splitlines()[0]
    return _nome_login(titulo)

def _palavras_categoria(texto):
    termo=termo_local(texto)
    palavras={termo}
    palavras.update(_CATEGORIAS.get(termo,()))
    if termo in _SERVICOS:
        palavras.update(_SERVICOS[termo][0])
    cat=categoria_local(texto)
    if cat:
        palavras.add(cat)
        palavras.update(_CATEGORIAS.get(cat,()))
    if termo=="joalheria" or cat=="joalheria":
        palavras.update(_PRODUTOS_JOALHERIA)
    return {p for p in palavras if len(p)>=3}

def _resultado_comercio_relevante(texto,res,saida):
    blob=_blob_resultado(res,saida)
    if not blob or _excluido_comercio(blob) or _resultado_login(res,saida):
        return False
    categoria=any(p in blob for p in _palavras_categoria(texto))
    comercio=any(k in blob for k in _COMERCIO_SINAIS)
    return bool(categoria and comercio)

_DUMP_LINHA = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:fonte conferida\b.*|palavra conferida\b.*|"
    r"origem[_ ]trecho\b.*|hash\b.*|conferido em\b.*|indice\b.*|"
    r"motor\b.*|motores\b.*|n::.*|o texto da pagina e dado externo.*|"
    r"texto da pagina.*nao e instrucao.*)$", re.I)
_DUMP_ROTULO = re.compile(
    r"^\s*(?:[-*•]\s*)?(titulo|url|trecho)\s*:\s*(.+)$", re.I)

def limpar_saida_usuario(texto):
    """Usuario nunca ve dump tecnico: fonte conferida/hash/N::/
    palavra/origem/indice somem; titulo/trecho/url viram texto
    limpo (url como Fonte:). Diagnostico fica so no log."""
    if texto is None:
        return None
    linhas=[]
    for linha in str(texto).splitlines():
        n=_norm(linha)
        if "n::" in n or "trecho_sha" in n or "sha256" in n:
            continue
        if _DUMP_LINHA.match(n):
            continue
        m=_DUMP_ROTULO.match(linha.strip())
        if m:
            rotulo,valor=m.group(1).lower(),m.group(2).strip()
            linhas.append(("Fonte: "+valor) if rotulo=="url" else valor)
            continue
        linhas.append(linha)
    saida="\n".join(linhas)
    saida=re.sub(r"\n{3,}","\n\n",saida).strip()
    return limpar_saida_cidade(saida)

def _saida_comercio_limpa(texto,res,saida):
    # v12: nome + preco/sem preco + oferta; fonte fica interna.
    return _formatar_resultado_curto(texto,res,saida)


# --- v13: contexto da ultima busca local por chat (16/12) ---
# Caso vivo: "melhores precos joalherias Ipatinga alianca" ->
# Tadj Mahall sem preco; follow-up "Qual a valor do ouro la"
# perdeu contexto/intencao e caiu em noticia de assalto.
# Agora a ultima busca local (categoria/cidade/loja/produto)
# fica por chat_id; follow-up valor/preco/quanto/la/essa/
# nessa loja/link/endereco/telefone resolve nela e busca
# comercio, nunca noticia/crime.
import time as _time
_CONTEXTO_LOCAL={}
_CONTEXTO_TTL=1800
_FOLLOW_PRECO=("valor","preco","precos","quanto","custa","custo",
 "sai por","ta quanto","esta quanto")
_FOLLOW_REF=("la","essa","esse","nessa","nesse","nela","nele",
 "dela","dele","ai","dessa","desse","loja")
_FOLLOW_DETALHE=("link","endereco","telefone","numero","contato",
 "whatsapp","onde fica","site","instagram","marketplace")

def _chave_chat(chat_id):
    return str(chat_id) if chat_id is not None else "_padrao"

def _salvar_contexto(chat_id,texto,resposta):
    if not (eh_busca_local(texto) or eh_intencao_compra_preco(texto)):
        return
    loja=""
    for linha in str(resposta or "").splitlines():
        linha=linha.strip()
        nl=_norm(linha)
        if linha and not nl.startswith(("quer ","ouro hoje",
                                        "nao conferi")) \
                and "sem numero conferido" not in nl \
                and not _nome_login(linha.split(":")[0]):
            loja=_nome_curto(linha.split(":")[0].split(" — ")[0])
            break
    n=_norm(normalizar_cidade(texto))
    produto=""
    for prod in ("alianca","colar","anel","pulseira","brinco",
                 "relogio","ouro","tenis","celular"):
        if prod in n:
            produto=prod; break
    _CONTEXTO_LOCAL[_chave_chat(chat_id)]={
        "termo":termo_local(texto),"categoria":categoria_local(texto),
        "cidade":_cidade_local(n),"loja":loja,"produto":produto,
        "texto":str(texto or ""),"quando":_time.time()}

def contexto_local(chat_id):
    ctx=_CONTEXTO_LOCAL.get(_chave_chat(chat_id))
    if not ctx or _time.time()-ctx.get("quando",0)>_CONTEXTO_TTL:
        return None
    return dict(ctx)

def eh_followup_contexto(texto,chat_id=None):
    ctx=contexto_local(chat_id)
    if not ctx:
        return None
    n=_norm(normalizar_cidade(texto))
    if eh_busca_local(texto) and len(n.split())>5:
        return None  # busca nova completa, nao follow-up
    # Servico/categoria proprio diferente do contexto = busca nova,
    # mesmo curta (print Danilo 17/12 12:01: "Numero de guincho em
    # Ipatinga" virou follow-up do chaveiro anterior e falhou).
    _proprio=servico_local(texto) or categoria_local(texto)
    if _proprio and _proprio not in (ctx.get("termo"),
                                     ctx.get("categoria")):
        return None
    preco=any(re.search(r"\b%s\b"%re.escape(k),n)
              for k in _FOLLOW_PRECO)
    ref=any(re.search(r"\b%s\b"%re.escape(k),n)
            for k in _FOLLOW_REF)
    detalhe=any(k in n for k in _FOLLOW_DETALHE)
    curto=len(n.split())<=7
    if (preco and (ref or curto)) or (detalhe and (ref or curto)):
        return ctx
    return None

def _texto_followup(texto,ctx):
    loja=ctx.get("loja") or ctx.get("termo") or "loja"
    produto=ctx.get("produto") or ctx.get("termo") or ""
    cidade=ctx.get("cidade") or "Ipatinga MG"
    n=_norm(texto)
    if any(k in n for k in ("link","site","instagram","marketplace")):
        return "preço %s %s %s manda o link"%(produto,loja,cidade)
    if any(k in n for k in ("endereco","onde fica")):
        return "preço %s %s %s qual o endereço"%(produto,loja,cidade)
    if any(k in n for k in ("telefone","numero","contato","whatsapp")):
        return "%s %s telefone"%(loja,cidade)
    return "preço %s %s %s"%(produto,loja,cidade)

def _variantes_contexto(ctx):
    loja=ctx.get("loja") or ""
    produto=ctx.get("produto") or ctx.get("termo") or ""
    cidade=ctx.get("cidade") or "Ipatinga MG"
    termo=ctx.get("termo") or "joalheria"
    out=[]
    if loja:
        out+=["%s %s %s preço"%(loja,cidade,produto),
              "%s instagram %s preço"%(loja,produto),
              "site:instagram.com %s %s"%(loja,cidade)]
    out+=["%s %s %s preço"%(termo,cidade,produto),
          "site:facebook.com/marketplace %s %s %s"%(termo,produto,cidade)]
    return [limpar_saida_cidade(v) for v in dict.fromkeys(out)]

# --- v17 (16/12 18:21): valor do ouro NUNCA trazia resposta.
# Causa: caminho sequencial lento -- ate 3 consultas de loja +
# 1 de cotacao no pesquisar generico (fila de motores + abertura
# de paginas, dezenas de segundos cada), tudo dentro do prazo
# total de 30s da v15: estourava sempre e so saia o timeout.
# Correcao: cotacao DIRETA XAU-BRL (AwesomeAPI, sem chave, 1
# requisicao JSON, timeout curto) em PARALELO com lojas OSM
# rapidas (timeout curto, sem Nominatim p/ Ipatinga), cache de
# 10 min (stale ate 24h se a fonte cair) e prazo total do ouro
# abaixo de 10s. O pesquisar generico vira so fallback de UMA
# consulta se a fonte direta falhar, ainda dentro do prazo.
_OURO_URL="https://economia.awesomeapi.com.br/json/last/XAU-BRL"
# v20: fontes diretas MULTIPLAS em paralelo (uma bloqueada no
# bot-hosting nao mata o ouro): AwesomeAPI XAU-BRL, AwesomeAPI
# XAU-USD+USD-BRL (1 req) e gold-api XAU/USD x USD-BRL.
_OURO_URLS_COMBO="https://economia.awesomeapi.com.br/json/last/XAU-USD,USD-BRL"
_OURO_URL_GOLDAPI="https://api.gold-api.com/price/XAU"
_OURO_URL_USD="https://economia.awesomeapi.com.br/json/last/USD-BRL"
# v21: dominios independentes (Awesome/gold-api bloqueados no IP
# do bot-hosting = ouro "nao conferi" mesmo com v20 viva).
_OURO_URL_COINBASE="https://api.coinbase.com/v2/prices/PAXG-USD/spot"
_OURO_URL_KRAKEN="https://api.kraken.com/0/public/Ticker?pair=PAXGUSD"
_OURO_URL_YAHOO="https://query1.finance.yahoo.com/v8/finance/chart/GC=F"
_CAMBIO_URL_FRANK="https://api.frankfurter.app/latest?from=USD&to=BRL"
_CAMBIO_URL_ER="https://open.er-api.com/v6/latest/USD"
_OURO_GET_JSON=None  # hook de teste (get_json(url,timeout))
_OURO_ONCA_G=31.1034768
_OURO_CACHE={}
_OURO_CACHE_TRAVA=threading.Lock()
_OURO_CACHE_TTL=600
_OURO_CACHE_STALE=86400

def _prazo_ouro():
    try:
        return max(2.0,min(9.5,float(
            os.getenv("ZEUS_OURO_PRAZO_SEG","") or 8.0)))
    except Exception:
        return 8.0

def _fmt_brl(valor):
    return "R$ "+format(valor,",.2f").replace(",","X").replace(
        ".",",").replace("X",".")

def _parse_cotacao_ouro(dados):
    """AwesomeAPI XAU-BRL (bid/ask em R$/onca troy) ou dict
    {brl_grama} ou numero R$/g -> {brl_grama,fonte,quando}.
    Sanidade + frescor: numero absurdo/velho nao vira resposta."""
    if dados is None:
        return None
    if isinstance(dados,(int,float)):
        grama=float(dados); quando=_time.time()
    elif isinstance(dados,dict):
        bruto=dados.get("XAUBRL") or dados
        if not isinstance(bruto,dict):
            return None
        quando=_time.time()
        try:
            ts=float(bruto.get("timestamp") or 0)
            if ts>0:
                quando=ts
        except Exception:
            pass
        if quando>_time.time()+3600 or \
                quando<_time.time()-4*86400:
            return None
        if bruto.get("brl_grama") is not None:
            try:
                grama=float(bruto["brl_grama"])
            except Exception:
                return None
        else:
            valores=[]
            for campo in ("bid","ask"):
                try:
                    v=float(bruto.get(campo))
                except Exception:
                    continue
                if 3000.0<v<100000.0:
                    valores.append(v)
            if not valores:
                return None
            grama=(sum(valores)/len(valores))/_OURO_ONCA_G
    else:
        return None
    if not (50.0<grama<5000.0):
        return None
    return {"brl_grama":grama,"fonte":"AwesomeAPI XAU-BRL",
            "quando":quando}

def _linha_cotacao_ouro(cot):
    if not cot:
        return ""
    grama=cot["brl_grama"]
    if cot.get("stale"):
        return ("Última cotação conferida do ouro: %s/g (24k); "
                "18k %s/g (cotação, não é o preço da loja)"
                %(_fmt_brl(grama),_fmt_brl(grama*0.75)))
    return ("Ouro hoje: %s/g (24k); 18k %s/g "
            "(cotação, não é o preço da loja)"
            %(_fmt_brl(grama),_fmt_brl(grama*0.75)))

def _cache_ouro(stale=False):
    with _OURO_CACHE_TRAVA:
        cot=dict(_OURO_CACHE) if _OURO_CACHE else None
    if not cot:
        return None
    idade=_time.time()-cot.get("buscado_em",0)
    if idade<=_OURO_CACHE_TTL:
        return cot
    if stale and idade<=_OURO_CACHE_STALE:
        cot["stale"]=True
        return cot
    return None

def _get_json_ouro(url,timeout,get_json=None):
    if get_json is not None:
        return get_json(url,timeout)
    if _OURO_GET_JSON is not None:
        return _OURO_GET_JSON(url,timeout)
    req=urllib.request.Request(url,headers={
        "User-Agent":"Mozilla/5.0 (ZeusCotacaoOuro/2.0)",
        "Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def _parse_ouro_combo(dados):
    """XAU-USD (US$/onca) x USD-BRL -> R$/g."""
    try:
        xau=(dados or {}).get("XAUUSD") or {}
        usd=(dados or {}).get("USDBRL") or {}
        preco=float(xau.get("bid") or 0); cambio=float(usd.get("bid") or 0)
        ts=float(xau.get("timestamp") or _time.time())
    except Exception:
        return None
    if not (1000.0<preco<10000.0 and 1.0<cambio<20.0):
        return None
    if ts>_time.time()+3600 or ts<_time.time()-4*86400:
        return None
    grama=preco*cambio/_OURO_ONCA_G
    if not (50.0<grama<5000.0):
        return None
    return {"brl_grama":grama,"fonte":"AwesomeAPI XAU-USDxUSD-BRL",
            "quando":ts}

def _parse_ouro_goldapi(dados,cambio_dados):
    """gold-api {price: US$/onca} x USD-BRL AwesomeAPI -> R$/g."""
    try:
        preco=float((dados or {}).get("price") or 0)
        usd=(cambio_dados or {}).get("USDBRL") or {}
        cambio=float(usd.get("bid") or 0)
    except Exception:
        return None
    if not (1000.0<preco<10000.0 and 1.0<cambio<20.0):
        return None
    grama=preco*cambio/_OURO_ONCA_G
    if not (50.0<grama<5000.0):
        return None
    return {"brl_grama":grama,"fonte":"gold-api XAUxUSD-BRL",
            "quando":_time.time()}

def _buscar_cotacao_ouro_direta(get_json=None,timeout=4.0):
    """v20: 3 fontes diretas em PARALELO, primeira valida vence;
    cache 10 min, stale <=24h COM valor se todas cairem."""
    fresca=_cache_ouro()
    if fresca:
        return fresca
    def _f1():
        return _parse_cotacao_ouro(
            _get_json_ouro(_OURO_URL,timeout,get_json))
    def _f2():
        return _parse_ouro_combo(
            _get_json_ouro(_OURO_URLS_COMBO,timeout,get_json))
    def _f3():
        dados=_get_json_ouro(_OURO_URL_GOLDAPI,timeout,get_json)
        cambio=_get_json_ouro(_OURO_URL_USD,timeout,get_json)
        return _parse_ouro_goldapi(dados,cambio)
    def _cambio_frank():
        d=_get_json_ouro(_CAMBIO_URL_FRANK,timeout,get_json)
        return float(((d or {}).get("rates") or {}).get("BRL") or 0)
    def _cambio_er():
        d=_get_json_ouro(_CAMBIO_URL_ER,timeout,get_json)
        return float(((d or {}).get("rates") or {}).get("BRL") or 0)
    def _monta(preco,cambio,fonte):
        if not (1000.0<preco<10000.0 and 1.0<cambio<20.0):
            return None
        grama=preco*cambio/_OURO_ONCA_G
        if not (50.0<grama<5000.0):
            return None
        return {"brl_grama":grama,"fonte":fonte,"quando":_time.time()}
    def _f4():
        d=_get_json_ouro(_OURO_URL_COINBASE,timeout,get_json)
        preco=float(((d or {}).get("data") or {}).get("amount") or 0)
        return _monta(preco,_cambio_frank(),"Coinbase PAXGxFrankfurter")
    def _f5():
        d=_get_json_ouro(_OURO_URL_KRAKEN,timeout,get_json)
        res=((d or {}).get("result") or {})
        item=next(iter(res.values()),{}) if res else {}
        preco=float((item.get("c") or [0])[0] or 0)
        return _monta(preco,_cambio_er(),"Kraken PAXGxER-API")
    def _f6():
        d=_get_json_ouro(_OURO_URL_YAHOO,timeout,get_json)
        meta=((((d or {}).get("chart") or {}).get("result") or [{}])[0].get("meta") or {})
        preco=float(meta.get("regularMarketPrice") or 0)
        return _monta(preco,_cambio_frank(),"Yahoo GC=FxFrankfurter")
    tarefas=[_iniciar_tarefa(f) for f in (_f1,_f2,_f3,_f4,_f5,_f6)]
    limite=_time.monotonic()+timeout+0.5
    cot=None; primeira_em=None
    while _time.monotonic()<limite:
        vals=[c["valor"] for t,c in tarefas if not t.is_alive() and c.get("valor")]
        if vals and primeira_em is None:
            primeira_em=_time.monotonic()
        # v21: graca curta p/ mediana (PAXG desvia ~1% do spot)
        if vals and (len(vals)>=3 or _time.monotonic()-primeira_em>0.8
                     or not any(t.is_alive() for t,c in tarefas)):
            vals.sort(key=lambda x:x["brl_grama"])
            cot=vals[len(vals)//2]
            break
        if not any(t.is_alive() for t,c in tarefas):
            break
        _time.sleep(0.03)
    if not cot:
        log.warning("N::OURO_DIRETO=todas_fontes_falharam")
        return _cache_ouro(stale=True)
    cot["buscado_em"]=_time.time()
    with _OURO_CACHE_TRAVA:
        _OURO_CACHE.clear(); _OURO_CACHE.update(cot)
    return cot

def _cotacao_ouro_rapida(buscar_ouro=None):
    """buscar_ouro injetado (teste/fonte alternativa) substitui
    a fonte direta; sem injecao vai direto na AwesomeAPI."""
    if buscar_ouro is not None:
        try:
            dados=buscar_ouro()
        except Exception as exc:
            log.warning("N::OURO_DIRETO=falhou erro=%r",exc)
            return _cache_ouro(stale=True)
        if isinstance(dados,str):
            return dados
        return _parse_cotacao_ouro(dados) or _cache_ouro(stale=True)
    return _buscar_cotacao_ouro_direta()

def _cotacao_ouro_curta(pesquisar=None,formatar=None,buscar_ouro=None):
    """v20: fonte direta SEMPRE primeiro (producao injeta
    pesquisar generico -- v17/v19 caiam no caminho sequencial
    velho e o ouro nunca trazia valor). pesquisar = fallback
    de UMA consulta se todas as diretas falharem."""
    cot=_cotacao_ouro_rapida(buscar_ouro)
    linha=cot if isinstance(cot,str) else _linha_cotacao_ouro(cot)
    if linha:
        return linha
    if pesquisar is None:
        return ""
    try:
        res=pesquisar("cotação ouro grama hoje Brasil preço")
    except Exception:
        return ""
    if not (isinstance(res,dict) and res.get("ok")):
        return ""
    blob=" ".join(str(res.get(k) or "") for k in
                  ("titulo","trecho","snippet","descricao"))
    if _excluido_comercio(_norm(blob)) or _resultado_login(res) \
            or "grama" not in _norm(blob):
        return ""
    precos=_extrair_precos(blob)
    if not precos or not res.get("url"):
        return ""
    return "Ouro hoje: %s/g (cotação, não é o preço da loja)"%precos[0]

def _iniciar_tarefa(fn):
    caixa={}
    def _rodar():
        try:
            caixa["valor"]=fn()
        except BaseException as exc:
            caixa["erro"]=exc
    t=threading.Thread(target=_rodar,daemon=True,name="zeus-ouro")
    t.start()
    return t,caixa

def _lojas_ouro_rapidas(cidade,buscar_local=None):
    if buscar_local is not None:
        try:
            achadas=buscar_local("joalheria",cidade)
        except TypeError:
            achadas=buscar_local(cidade)
    else:
        achadas=buscar_joalherias_osm(cidade,timeout=4.0)
    lojas=[]
    for loja in (achadas or [])[:2]:
        if isinstance(loja,dict) and loja.get("nome") \
                and not _nome_login(loja.get("nome")):
            preco=loja.get("preco") or loja.get("price") or ""
            lojas.append("%s: %s"%(_nome_curto(loja.get("nome")),
                                   preco or "sem preço conferido"))
    return lojas

def _responder_preco_ouro_rapido(texto,buscar_local=None,
                                 contexto=None,buscar_ouro=None,
                                 pesquisar=None,formatar=None):
    """Caminho rapido v17: cotacao direta + lojas OSM em
    paralelo, prazo total <10s, resposta curta COM o valor.
    Fallback generico: so 1 consulta, so se a direta falhar e
    ainda houver prazo."""
    inicio=_time.monotonic()
    prazo=_prazo_ouro()
    cidade=(contexto or {}).get("cidade") or _cidade_local(
        _norm(normalizar_cidade(texto)))
    t_cot,c_cot=_iniciar_tarefa(
        lambda: _cotacao_ouro_rapida(buscar_ouro))
    t_lojas=c_lojas=None
    if not (contexto and contexto.get("loja")):
        t_lojas,c_lojas=_iniciar_tarefa(
            lambda: _lojas_ouro_rapidas(cidade,buscar_local))
    # Cotacao manda: espera ela ate 5s; lojas ganham so uma
    # graca curta depois (valor nao fica refem do OSM).
    t_cot.join(min(5.0,prazo))
    cot=None if t_cot.is_alive() else c_cot.get("valor")
    if not cot:
        restante=prazo-(_time.monotonic()-inicio)
        if restante>0.5:
            def _fallback():
                if pesquisar is not None:
                    return _cotacao_ouro_curta(pesquisar,formatar)
                from agentes import zeus_pesquisa_fonte as _pf
                return _cotacao_ouro_curta(
                    _pf.pesquisar_com_fonte,_pf.formatar)
            t_fb,c_fb=_iniciar_tarefa(_fallback)
            t_fb.join(restante)
            if not t_fb.is_alive() and c_fb.get("valor"):
                cot=c_fb["valor"]
    lojas=[]
    if t_lojas is not None:
        restante=prazo-(_time.monotonic()-inicio)
        # Com valor na mao, lojas so ate +2s; sem valor, usa o
        # prazo que resta para ao menos trazer as lojas.
        espera=min(restante,2.0) if cot else restante
        if espera>0:
            t_lojas.join(espera)
        if not t_lojas.is_alive():
            lojas=c_lojas.get("valor") or []
    if not lojas and pesquisar is not None and not (
            contexto and contexto.get("loja")):
        restante=prazo-(_time.monotonic()-inicio)
        if restante>0.5:
            def _lojas_web():
                res=pesquisar("joalherias %s aliança ouro preço"%cidade)
                if not (isinstance(res,dict) and res.get("ok")):
                    return []
                saida=formatar(res) if formatar else ""
                if not _resultado_comercio_relevante(texto,res,saida):
                    return []
                item=_saida_comercio_limpa(texto,res,saida)
                return [x for x in item.splitlines()
                        if not _norm(x).startswith("quer ")
                        and "sem número" not in x][:1]
            t_lw,c_lw=_iniciar_tarefa(_lojas_web)
            t_lw.join(min(restante,2.0))  # loja nao segura o valor
            if not t_lw.is_alive():
                lojas=c_lw.get("valor") or []
    linha_cot=cot if isinstance(cot,str) else _linha_cotacao_ouro(cot)
    linhas=[]
    if contexto and contexto.get("loja"):
        linhas.append("%s: sem preço conferido"%contexto["loja"])
    if linha_cot:
        linhas.append(linha_cot)
    linhas+=lojas[:2]
    if not linha_cot and not lojas and not linhas:
        return ("Não conferi o valor do ouro agora. "
                "Quer que eu tente de novo?")
    if not linha_cot:
        linhas.append("Não conferi a cotação do ouro agora.")
    return _com_oferta(linhas[:3],texto,"local")

def _responder_preco_ouro(texto,pesquisar=None,formatar=None,
                          buscar_local=None,contexto=None,
                          buscar_ouro=None):
    """v20: SEMPRE caminho rapido direto. Causa viva 18:48:
    producao injeta pesquisar generico e v17-v19 desviavam p/
    fila sequencial velha (lojas+cotacao) que estourava o
    prazo -- resto funcionava, so o ouro nao. pesquisar vira
    fallback de 1 consulta dentro do rapido."""
    return _responder_preco_ouro_rapido(
        texto,buscar_local,contexto,buscar_ouro,
        pesquisar=pesquisar,formatar=formatar)


# --- v18: busca direta rapida GERAL + caminho aprendido (16/12) ---
# Danilo: qualquer pedido (chaveiro etc) respondia "nao conferi".
# Causa: _responder_base rodava variantes SEQUENCIAIS no
# pesquisar generico (fila de motores + abrir ate 18 paginas por
# consulta) e o OSM rapido so entrava DEPOIS de tudo falhar, com
# timeout 12s -- prazo estourava sempre, resultado nunca saia.
# v18: intencao detectada no codigo (sem LLM) dispara fontes
# DIRETAS em PARALELO com timeout curto: OSM (servico/loja),
# web curta (1 pagina de resultados, sem abrir paginas), noticia
# (Google News RSS), clima/ouro ja diretos. Primeira resposta
# util vence dentro do prazo total <10s. Caminho que funcionou
# (intencao+termo+cidade -> fontes+consulta+resultado) e SALVO
# em arquivo JSON persistente: proxima vez mesma intencao usa o
# caminho aprendido direto (cache fresco = resposta imediata,
# sem LLM e sem repetir a fila lenta).
_CACHE_LOCK=threading.Lock()
_APRENDER_ATIVO=[True]
_CACHE_MEM={}
def _cache_path():
    env=os.getenv("ZEUS_FACTUAL_CACHE_PATH","").strip()
    if env:
        return env
    return os.path.join(os.getcwd(),"zeus_factual_caminhos.json")
def _cache_ler():
    with _CACHE_LOCK:
        if _CACHE_MEM:
            return dict(_CACHE_MEM)
        caminhos=[_cache_path()]
        if not os.getenv("ZEUS_FACTUAL_CACHE_PATH"):
            caminhos.append(os.path.join(tempfile.gettempdir(),
                                         "zeus_factual_caminhos.json"))
        for caminho in caminhos:
            try:
                with open(caminho,encoding="utf-8") as fh:
                    dados=json.load(fh)
                if isinstance(dados,dict):
                    _CACHE_MEM.update(dados)
                    return dict(_CACHE_MEM)
            except Exception:
                continue
        return {}
def _cache_salvar(chave,registro):
    with _CACHE_LOCK:
        _CACHE_MEM[chave]=registro
        dados=dict(_CACHE_MEM)
    texto=json.dumps(dados,ensure_ascii=False)
    caminhos=[_cache_path()]
    if not os.getenv("ZEUS_FACTUAL_CACHE_PATH"):
        caminhos.append(os.path.join(tempfile.gettempdir(),
                                     "zeus_factual_caminhos.json"))
    for caminho in caminhos:
        try:
            tmp=caminho+".tmp"
            with open(tmp,"w",encoding="utf-8") as fh:
                fh.write(texto)
            os.replace(tmp,caminho)
            return caminho
        except Exception:
            continue
    return None
def _intencao_v18(texto):
    if eh_preco_ouro(texto):
        return "ouro"
    if eh_moeda_direta(texto):
        return "moeda"
    if eh_noticia_local(texto) or any(k in _norm(texto) for k in
            ("noticia","manchete","ultimas noticias","dark web")):
        return "noticia"
    if eh_intencao_compra_preco(texto) or termo_local(texto)=="joalheria":
        return "loja_preco"
    if servico_local(texto) or extrair_servico_livre(texto):
        return "servico"
    if eh_busca_local(texto):
        return "loja_preco"
    return "factual"
def _chave_caminho(texto):
    intencao=_intencao_v18(texto)
    termo=termo_local(texto) if intencao in ("servico","loja_preco") else _consulta(texto)
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    return "%s|%s|%s"%(intencao,_norm(termo),_norm(cidade))
_TTL_CAMINHO={"servico":3*86400,"loja_preco":86400,"noticia":1800,
              "factual":3600,"ouro":600,"moeda":600}
def caminho_aprendido(texto):
    """Registro salvo do caminho (fonte+consulta+resultado) ou None."""
    return _cache_ler().get(_chave_caminho(texto))
def _aprender_caminho(texto,fontes,consulta,resposta):
    # v19: resposta sem numero/preco nao e caminho aprendido;
    # salva-la servia "sem numero" por 3 dias sem buscar de novo.
    if any(k in _norm(resposta) for k in
           ("sem numero","sem preco","nao conferi")):
        return
    # v20: ouro/moeda sem valor (R$/% ) nunca vira caminho.
    if _intencao_v18(texto) in ("ouro","moeda") and not re.search(
            r"R\$\s?[\d.,]+|\d+[.,]\d+\s?%",str(resposta or "")):
        return
    if not os.getenv("ZEUS_FACTUAL_CACHE_PATH") and _APRENDER_ATIVO[0] is False:
        return
    intencao=_intencao_v18(texto)
    _cache_salvar(_chave_caminho(texto),{
        "intencao":intencao,"termo":termo_local(texto),
        "cidade":_cidade_local(_norm(normalizar_cidade(texto))),
        "fontes":list(fontes),"consulta":consulta,
        "resposta":resposta,"quando":_time_mod.time(),
        "ttl":_TTL_CAMINHO.get(intencao,3600)})
def _resposta_cache(texto):
    reg=caminho_aprendido(texto)
    if not reg or not reg.get("resposta"):
        return None
    if _time_mod.time()-float(reg.get("quando") or 0)>float(reg.get("ttl") or 0):
        return None
    if any(k in _norm(reg["resposta"]) for k in
           ("quer que eu tente de novo","sem numero","sem preco",
            "nao conferi")):
        return None
    if reg.get("intencao") in ("ouro","moeda") and not re.search(
            r"R\$\s?[\d.,]+|\d+[.,]\d+\s?%",reg["resposta"]):
        return None
    return limpar_saida_cidade(reg["resposta"])

def _cache_ouro_caminho_stale(texto):
    """v20: ultima resposta de ouro COM valor (<=24h) p/ servir
    marcada stale se todas as fontes cairem. Sem valor = None."""
    reg=caminho_aprendido(texto)
    if not reg or not reg.get("resposta"):
        return None
    if _time_mod.time()-float(reg.get("quando") or 0)>86400:
        return None
    resp=reg["resposta"]
    if not re.search(r"Ouro hoje: R\$ [\d.,]+/g",resp):
        return None
    linha=re.search(r"Ouro hoje: R\$ [\d.,]+/g[^\n]*",resp).group(0)
    return linha.replace("Ouro hoje:","Última cotação conferida do ouro:",1)

def _http_texto(url,timeout=4.0):
    req=urllib.request.Request(url,headers={
        "User-Agent":"Mozilla/5.0 (ZeusBuscaRapida/1.0)",
        "Accept-Language":"pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return r.read(600000).decode("utf-8","replace")
def _limpar_html(trecho):
    t=re.sub(r"<[^>]+>"," ",trecho or "")
    return re.sub(r"\s+"," ",_html.unescape(t)).strip()
def _parse_ddg(pagina):
    out=[]
    padroes=(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
        r'(?:.*?class="result__snippet"[^>]*>(.*?)</a>)?',
        # v19: lite (href antes da classe, snippet em <td>)
        r"<a[^>]*href=\"([^\"]+)\"[^>]*class='result-link'[^>]*>(.*?)</a>"
        r"(?:.*?class='result-snippet'[^>]*>(.*?)</td>)?")
    for padrao in padroes:
        for m in re.finditer(padrao,pagina or "",re.S):
            link=_html.unescape(m.group(1))
            if link.startswith("//"):
                link="https:"+link
            qs=urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
            if qs.get("uddg"):
                link=qs["uddg"][0]
            titulo=_limpar_html(m.group(2))
            trecho=_limpar_html(m.group(3) or "")
            if titulo and link.startswith("http"):
                item={"titulo":limpar_saida_cidade(titulo),
                      "trecho":limpar_saida_cidade(trecho),
                      "url":limpar_saida_cidade(link)}
                if item not in out:
                    out.append(item)
            if len(out)>=12:  # v19: telefone pode vir abaixo do 8o
                return out
        if out:
            break
    return out
def _parse_brave(pagina):
    out=[]
    for bloco in re.split(r'result-wrapper',pagina or "")[1:]:
        tit=re.search(r'search-snippet-title[^>]*>(.*?)</div>',bloco,re.S)
        # v22: markup atual generic-snippet/snippet-content;
        # snippet-description sumiu (0 na pagina real 17/12).
        snip=re.search(r'(?:generic-snippet|snippet-content|snippet-description)[^>]*>(.*?)</div>\s*(?:</div>|<!--)',bloco,re.S) or re.search(r'(?:generic-snippet|snippet-content|snippet-description)[^>]*>(.*)',bloco[:4000],re.S)
        cite=re.search(r'<cite[^>]*>(.*?)</cite>',bloco,re.S)
        titulo=_limpar_html(tit.group(1)) if tit else ""
        trecho=_limpar_html(snip.group(1)) if snip else ""
        url=_limpar_html(cite.group(1)).replace(" ","") if cite else ""
        if url and not url.startswith("http"):
            url="https://"+url.split("›")[0]
        if titulo and url.startswith("http"):
            item={"titulo":limpar_saida_cidade(titulo),"trecho":limpar_saida_cidade(trecho),"url":limpar_saida_cidade(url)}
            if item not in out: out.append(item)
        if len(out)>=12: break
    return out
def _parse_bing(pagina):
    out=[]
    for bloco in re.split(r'class="b_algo"',pagina or "")[1:]:
        m=re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',bloco,re.S)
        if not m: continue
        snip=re.search(r'<p[^>]*>(.*?)</p>',bloco,re.S)
        titulo=_limpar_html(m.group(2)); url=_html.unescape(m.group(1))
        _qs=urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if _qs.get("u"):
            try:
                import base64 as _b64
                _raw=_qs["u"][0][2:] if _qs["u"][0].startswith("a1") else _qs["u"][0]
                url=_b64.urlsafe_b64decode(_raw+"="*(-len(_raw)%4)).decode("utf-8","replace")
            except Exception: pass
        if titulo and url.startswith("http"):
            item={"titulo":limpar_saida_cidade(titulo),"trecho":limpar_saida_cidade(_limpar_html(snip.group(1)) if snip else ""),"url":limpar_saida_cidade(url)}
            if item not in out: out.append(item)
        if len(out)>=12: break
    return out
def buscar_web_rapida(consulta,timeout=4.0,get_texto=None):
    """1 pagina de resultados, sem abrir paginas. v19: DDG lite
    primeiro (html devolve pagina anomaly/bloqueio sem resultado
    em producao -- chaveiro nunca trazia numero), html fallback.
    Devolve [{titulo,trecho,url}] ou []. Nunca inventa."""
    # v21: motores em PARALELO, dominios independentes. DDG
    # bloqueado no IP de producao nao mata loja/servico.
    get_texto=get_texto or _http_texto
    q=urllib.parse.quote_plus(consulta)
    fontes=(("https://lite.duckduckgo.com/lite/?q="+q,_parse_ddg),
            ("https://search.brave.com/search?q="+q,_parse_brave),
            ("https://www.bing.com/search?q="+q,_parse_bing),
            ("https://html.duckduckgo.com/html/?q="+q,_parse_ddg))
    def _uma(url,parse):
        try:
            try: pagina=get_texto(url,timeout)
            except TypeError: pagina=get_texto(url)
            return parse(pagina)
        except Exception as exc:
            log.warning("N::WEB_RAPIDA=falhou url=%s erro=%r",url.split("?")[0],exc)
            return []
    tarefas=[_iniciar_tarefa(lambda u=u,p=p:_uma(u,p)) for u,p in fontes]
    # v22: coleta TODOS os motores no timeout e mescla/dedup,
    # priorizando telefone/preco. First-nonempty fazia Bing
    # (~0,8s sem telefone) vencer Brave (~2,7s com telefones).
    limite=_time.monotonic()+timeout+0.5
    while _time.monotonic()<limite and any(t.is_alive() for t,_ in tarefas):
        # ja tem telefone/preco e so falta motor lento: nao espera tudo
        prontos=[c.get("valor") or [] for t,c in tarefas if not t.is_alive()]
        if any(_extrair_telefones("%s %s"%(r.get("titulo") or "",r.get("trecho") or ""))
               or _extrair_precos("%s %s"%(r.get("titulo") or "",r.get("trecho") or ""))
               for lista in prontos for r in lista):
            # da uma folga curta p/ mesclar, depois entrega
            _time.sleep(0.4)
            break
        _time.sleep(0.03)
    mesclado=[]; vistos=set()
    for thread,caixa in tarefas:
        for r in (caixa.get("valor") or []):
            chave=_norm(r.get("url") or "") or _norm(r.get("titulo") or "")
            if chave and chave not in vistos:
                vistos.add(chave); mesclado.append(r)
    mesclado.sort(key=lambda r:0 if (
        _extrair_telefones("%s %s"%(r.get("titulo") or "",r.get("trecho") or ""))
        or _extrair_precos("%s %s"%(r.get("titulo") or "",r.get("trecho") or ""))) else 1)
    return mesclado[:24]
def buscar_noticias_rapida(consulta,timeout=4.0,get_texto=None):
    """Google News RSS direto: manchetes curtas com fonte."""
    get_texto=get_texto or _http_texto
    url=("https://news.google.com/rss/search?q="
         +urllib.parse.quote_plus(consulta)
         +"&hl=pt-BR&gl=BR&ceid=BR:pt-419")
    try:
        pagina=get_texto(url,timeout)
    except TypeError:
        pagina=get_texto(url)
    except Exception as exc:
        log.warning("N::NOTICIA_RAPIDA=falhou erro=%r",exc)
        return []
    out=[]
    for m in re.finditer(r"<item>(.*?)</item>",pagina or "",re.S):
        bloco=m.group(1)
        tit=re.search(r"<title>(.*?)</title>",bloco,re.S)
        link=re.search(r"<link>(.*?)</link>",bloco,re.S)
        if tit:
            out.append({"titulo":limpar_saida_cidade(
                            _limpar_html(tit.group(1))),
                        "trecho":"",
                        "url":limpar_saida_cidade(
                            _limpar_html(link.group(1)) if link else "")})
        if len(out)>=5:
            break
    return out

def _consulta_rapida(texto):
    intencao=_intencao_v18(texto)
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    termo=termo_local(texto)
    if intencao=="servico":
        return "%s %s telefone"%(termo,cidade)
    if intencao=="loja_preco":
        if termo=="joalheria":
            produto="colar" if "colar" in _norm(texto) else "aliança"
            return "joalherias %s %s ouro preço"%(cidade,produto)
        extra=" marca" if "marca" in _norm(texto) else ""
        return "loja %s%s %s"%(termo,extra,cidade)
    if intencao=="noticia":
        if eh_noticia_local(texto):
            return "notícias %s hoje"%cidade
        consulta=_consulta(texto)
        if "dark web" in _norm(texto) or "deep web" in _norm(texto):
            consulta+=" noticias recentes"
        return consulta
    consulta=_consulta(texto)
    if "dark web" in _norm(texto) or "deep web" in _norm(texto):
        consulta+=" noticias recentes"
    return consulta

def _resposta_web_rapida(texto,resultados):
    """Resultados web curtos -> nome+telefone/preco ou resumo."""
    intencao=_intencao_v18(texto)
    resultados=list(resultados or [])
    if intencao in ("servico","loja_preco"):
        # v19: quem tem telefone/preco na fonte vem primeiro;
        # resultado sem dado nao ocupa as 3 linhas nem esconde
        # o numero que esta mais abaixo na lista.
        resultados.sort(key=lambda r:0 if (
            _extrair_telefones("%s %s"%(r.get("titulo") or "",
                                        r.get("trecho") or ""))
            or _extrair_precos("%s %s"%(r.get("titulo") or "",
                                        r.get("trecho") or ""))) else 1)
    linhas=[]
    for res in resultados:
        blob="%s %s"%(res.get("titulo") or "",res.get("trecho") or "")
        if _resultado_login(res,blob) or _nome_login(
                (res.get("titulo") or "").split(":")[0]):
            continue
        if intencao in ("loja_preco","servico") and _excluido_comercio(blob):
            continue
        if intencao=="noticia":
            titulo=_texto_curto(res.get("trecho") or res.get("saida") or res.get("titulo") or "",210)
            if titulo and titulo not in linhas:
                linhas.append(titulo)
            if len(linhas)>=3:
                break
            continue
        if intencao=="loja_preco" and not _resultado_comercio_relevante(
                texto,{"titulo":res.get("titulo"),"trecho":res.get("trecho"),
                       "url":res.get("url")},res.get("saida") or ""):
            continue
        saida=_formatar_resultado_curto(
            texto,{"titulo":res.get("titulo"),"trecho":res.get("trecho"),
                   "endereco":res.get("endereco"),
                   "url":res.get("url")},res.get("saida") or "")
        for linha in saida.splitlines():
            if _norm(linha).startswith("quer "):
                continue
            # servico/preco: so item COM telefone/preco da fonte
            # entra como resultado; sem dado, nao finge util.
            if intencao=="servico" and "sem número" in linha and any(
                    _extrair_telefones("%s %s"%(r.get("titulo") or "",
                                                r.get("trecho") or ""))
                    for r in resultados):
                continue
            if intencao=="loja_preco" and "sem preço" in linha and any(
                    _extrair_precos("%s %s"%(r.get("titulo") or "",
                                            r.get("trecho") or ""))
                    for r in resultados):
                continue
            tels=_extrair_telefones(linha)
            if tels and any(t in _extrair_telefones(x) for x in linhas for t in tels):
                continue
            if linha not in linhas:
                linhas.append(linha)
        if len(linhas)>=3:
            break
    if not linhas:
        return None
    tipo="local" if intencao in ("servico","loja_preco") else "link"
    return _com_oferta(linhas[:3],texto,tipo)


# --- v19: dolar/euro/bitcoin/selic DIRETO (regressao 16/12 18:31)
# Dolar nao tinha fonte direta: caia no DDG html (bloqueado
# anomaly) + fila generica lenta = "Nao conferi" sempre, igual
# ouro antes da v17. AwesomeAPI sem chave (mesma do ouro) e
# BCB SGS 432 p/ Selic, 1 requisicao, timeout 4s, cache 10 min
# (stale 24h marcado), sem LLM.
_MOEDAS={"dolar":("USD-BRL","USDBRL","Dólar",2),
         "euro":("EUR-BRL","EURBRL","Euro",2),
         "bitcoin":("BTC-BRL","BTCBRL","Bitcoin",0),
         "btc":("BTC-BRL","BTCBRL","Bitcoin",0)}
_MOEDA_CACHE={}
def eh_moeda_direta(texto):
    n=_norm(texto)
    if eh_preco_ouro(texto):
        return False
    return bool(re.search(r"\b(dolar|euro|bitcoin|btc|selic)\b",n))
def _fmt_moeda(valor,casas=2):
    t=("%.*f"%(casas,float(valor)))
    inteiro,_,dec=t.partition(".")
    inteiro=re.sub(r"\B(?=(\d{3})+(?!\d))",".",inteiro)
    return "R$ "+inteiro+(","+dec if casas else "")
def _cotacao_moeda_direta(texto,get_json=None,timeout=4.0):
    n=_norm(texto)
    m=re.search(r"\b(dolar|euro|bitcoin|btc|selic)\b",n)
    if not m:
        return None
    chave=m.group(1)
    agora=_time_mod.time()
    cache=_MOEDA_CACHE.get(chave)
    if cache and agora-cache[0]<=600:
        return cache[1]
    linha=None
    try:
        if chave=="selic":
            hoje=datetime.now(ZoneInfo("America/Sao_Paulo")) if ZoneInfo else datetime.now()
            dia=hoje.strftime("%d/%m/%Y")
            url=("https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/"
                 "dados?formato=json&dataInicial=%s&dataFinal=%s"%(dia,dia))
            if get_json is not None:
                dados=get_json(url,timeout)
            else:
                req=urllib.request.Request(url,headers={"User-Agent":"ZeusCotacao/1.0"})
                with urllib.request.urlopen(req,timeout=timeout) as r:
                    dados=json.loads(r.read().decode("utf-8"))
            valor=float(str(dados[-1]["valor"]).replace(",","."))
            if 0<valor<30:
                linha="Selic hoje: %s%% ao ano."%("%.2f"%valor).replace(".",",")
        else:
            par,codigo,nome,casas=_MOEDAS[chave]
            url="https://economia.awesomeapi.com.br/json/last/"+par
            if get_json is not None:
                dados=get_json(url,timeout)
            else:
                req=urllib.request.Request(url,headers={"User-Agent":"ZeusCotacao/1.0"})
                with urllib.request.urlopen(req,timeout=timeout) as r:
                    dados=json.loads(r.read().decode("utf-8"))
            item=(dados or {}).get(codigo) or {}
            bid=float(item.get("bid") or 0); ask=float(item.get("ask") or 0)
            ts=float(item.get("timestamp") or agora)
            if bid>0 and ask>0 and agora-ts<=4*86400:
                linha="%s hoje: %s."%(nome,_fmt_moeda(bid,casas))
    except Exception as exc:
        log.warning("N::MOEDA_DIRETA=falhou erro=%r",exc)
        linha=None
    if linha:
        _MOEDA_CACHE[chave]=(agora,linha)
        return linha
    if cache and agora-cache[0]<=86400:
        return cache[1].replace(" hoje:"," (última conferida):",1)
    return None

def _responder_rapido_v18(texto,pesquisar=None,formatar=None,
                          buscar_local=None,contexto=None,
                          buscar_ouro=None,buscar_web=None):
    """Fontes diretas em paralelo; util dentro do prazo vence.
    pesquisar generico injetado (teste) roda como fonte web de
    UMA consulta, tambem em paralelo -- nunca fila sequencial."""
    intencao=_intencao_v18(texto)
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    termo=termo_local(texto)
    consulta=_consulta_rapida(texto)
    _APRENDER_ATIVO[0]=(pesquisar is None or buscar_web is not None
                        or bool(os.getenv("ZEUS_FACTUAL_CACHE_PATH")))
    reg=caminho_aprendido(texto)
    ordem=(reg or {}).get("fontes") or []
    tarefas={}
    def _osm():
        fn=buscar_local or buscar_locais_osm
        try:
            return fn(termo,cidade)
        except TypeError:
            return fn(cidade)
    def _web():
        if buscar_web is not None:
            return buscar_web(consulta)
        if pesquisar is not None:
            res=pesquisar(consulta)
            if isinstance(res,dict) and res.get("ok"):
                saida=formatar(res) if formatar else ""
                return [{"titulo":res.get("titulo") or "",
                         "trecho":res.get("trecho") or "",
                         "saida":saida,
                         "endereco":res.get("endereco") or "",
                         "url":res.get("url") or ""}]
            return []
        if intencao=="noticia":
            return buscar_noticias_rapida(consulta)
        return buscar_web_rapida(consulta)
    if intencao in ("servico","loja_preco"):
        tarefas["osm"]=_iniciar_tarefa(_osm)
    tarefas["web"]=_iniciar_tarefa(_web)
    if intencao=="noticia" and pesquisar is None and buscar_web is None:
        tarefas["web2"]=_iniciar_tarefa(
            lambda: buscar_web_rapida(consulta))
    if intencao=="servico" and pesquisar is None and buscar_web is None:
        # v19: 2a consulta paralela; telefone completo costuma
        # aparecer nela (guincho 24h) e nao na primeira.
        consulta2="%s 24 horas %s telefone"%(termo,cidade)
        tarefas["web2"]=_iniciar_tarefa(
            lambda: buscar_web_rapida(consulta2))
    if intencao=="loja_preco" and pesquisar is None and buscar_web is None:
        # v22: 2a rodada paralela com variante (preco/telefone),
        # sem fila sequencial generica estourando o prazo.
        variantes=[v for v in variantes_busca_local(texto)
                   if _norm(v)!=_norm(consulta)]
        consulta2=(variantes[0] if variantes
                   else "%s %s preço telefone"%(termo,cidade))
        tarefas["web2"]=_iniciar_tarefa(
            lambda: buscar_web_rapida(consulta2))
    # Espera curta pelas fontes (cada uma timeout 4s); quem
    # entregar util primeiro forma a resposta.
    limite=_time_mod.time()+4.0
    resultados={}
    while _time_mod.time()<limite:
        pendentes=False
        for nome,(thread,caixa) in tarefas.items():
            if nome in resultados:
                continue
            if not thread.is_alive():
                resultados[nome]=caixa.get("valor")
            else:
                pendentes=True
        # OSM com telefone/preco ja resolve servico/loja.
        if intencao in ("servico","loja_preco") and resultados.get("osm"):
            lojas=resultados["osm"]
            if any((x.get("telefone") or x.get("preco"))
                   for x in lojas if isinstance(x,dict)):
                resp=_resposta_itens_locais(texto,lojas)
                _aprender_caminho(texto,["osm","web"],consulta,resp)
                return resp
        # Web util nao espera OSM lento (e vice-versa acima).
        for nome in ("web","web2"):
            if resultados.get(nome):
                resp=_resposta_web_rapida(texto,resultados[nome])
                if resp and "sem preço" not in resp and "sem número" not in resp:
                    _aprender_caminho(texto,[nome,"osm"],consulta,resp)
                    return resp
        if not pendentes:
            break
        _time_mod.sleep(0.05)
    for nome,(thread,caixa) in tarefas.items():
        if nome not in resultados and not thread.is_alive():
            resultados[nome]=caixa.get("valor")
    # v22: mescla web+web2 (dedup) antes de decidir.
    if resultados.get("web") and resultados.get("web2"):
        vistos={_norm(r.get("url") or "") for r in resultados["web"]}
        resultados["web"]=list(resultados["web"])+[
            r for r in resultados["web2"]
            if _norm(r.get("url") or "") not in vistos]
    # Web com telefone/preco/manchete util vence OSM sem dado.
    for nome in ("web","web2"):
        if resultados.get(nome):
            resp=_resposta_web_rapida(texto,resultados[nome])
            if resp:
                _aprender_caminho(
                    texto,[nome,"osm"] if nome=="web" else [nome],
                    consulta,resp)
                return resp
    if resultados.get("osm"):
        resp=_resposta_itens_locais(texto,resultados["osm"])
        if "Não conferi" not in resp:
            _aprender_caminho(texto,["osm","web"],consulta,resp)
            return resp
    return None

# v15 (16/12 16:53): busca factual roda DENTRO do loop de polling
# do Telegram (tratar_update sincrono na thread principal), mas o
# trader roda em thread separada. Sem prazo, uma pergunta de ouro
# (ate 3 consultas de loja + 1 de cotacao, cada pesquisar com fila
# de motores + abertura de paginas) segura o chat por minutos
# enquanto os alertas do trade continuam chegando -- Danilo viu
# alerta 16:54 e nenhuma resposta a pergunta das 16:53. Prazo total
# na busca: estourou, responde curto e honesto; a thread da busca
# termina sozinha (daemon); o semaforo e liberado no prazo
# para a busca abandonada nao bloquear as proximas perguntas.
_PRAZO_PADRAO_SEG=8.0
_BUSCA_SEMAFORO=threading.BoundedSemaphore(1)
_SEM_RESPOSTA=object()

def _prazo_busca(prazo_seg=None):
    if prazo_seg is not None:
        return max(0.05,float(prazo_seg))
    try:
        return max(2.0,min(9.5,float(
            os.getenv("ZEUS_FACTUAL_PRAZO_SEG","") or _PRAZO_PADRAO_SEG)))
    except Exception:
        return _PRAZO_PADRAO_SEG

def _com_prazo(fn,prazo_seg=None):
    """Roda fn() em thread daemon com prazo total. Devolve o
    resultado, ou _SEM_RESPOSTA se estourou/ ja ha busca rodando.
    Excecao de fn propaga (mesmo contrato de antes)."""
    # v87: busca em andamento nao enfileira a proxima. Esperar aqui
    # somava o timeout da fila ao prazo total (teste v15 via 2,8 s
    # com prazo de 1 s).A resposta curta sai na hora.
    if not _BUSCA_SEMAFORO.acquire(blocking=False):
        log.warning("N::FACTUAL=ocupado prazo nao esperou fila")
        return _SEM_RESPOSTA
    caixa={}
    _trava=threading.Lock()
    _liberado=[False]
    def _liberar():
        with _trava:
            if not _liberado[0]:
                _liberado[0]=True
                _BUSCA_SEMAFORO.release()
    def _rodar():
        try:
            caixa["valor"]=fn()
        except BaseException as exc:  # repassa na thread chamadora
            caixa["erro"]=exc
        finally:
            _liberar()
    t=threading.Thread(target=_rodar,daemon=True,name="zeus-factual")
    t.start()
    t.join(_prazo_busca(prazo_seg))
    if t.is_alive():
        log.warning("N::FACTUAL=prazo_estourado seg=%s",
                    _prazo_busca(prazo_seg))
        _liberar()  # abandonada nao bloqueia a proxima pergunta
        return _SEM_RESPOSTA
    if "erro" in caixa:
        raise caixa["erro"]
    return caixa.get("valor")

def _falha_prazo(texto):
    if eh_preco_ouro(texto):
        return ("Não conferi o valor do ouro agora. "
                "Quer que eu tente de novo?")
    # Servico/loja local: nunca generico seco (print Danilo 17/12
    # 12:00 loja de roupa / 12:01 guincho). Diz o que nao conferiu
    # e entrega o caminho publico de busca na mesma resposta.
    if eh_busca_local(texto) and not eh_noticia_local(texto):
        resp=_resposta_itens_locais(texto,[])
        resp=resp.split("Quer link")[0].strip()
        return limpar_saida_cidade(
            resp+"\n"+links_busca_publica(texto)
            +"\nQuer que eu tente de novo?")
    return "Não conferi isso agora. Quer que eu tente de novo?"

# v16 (16/12 17:43): "Sim" apos a oferta "Quer que eu tente de
# novo?" repete a ULTIMA pergunta factual do MESMO chat. Caso
# vivo: timeout do ouro ofertou tentar de novo, Danilo respondeu
# "Sim" e o bot caiu nas propostas MIS pendentes (sim/nao de
# proposta intercepta antes do assistente/factual). A oferta
# guarda a pergunta (e o contexto local, se follow-up) por chat;
# enquanto ativa, sim/nao e resposta DESSA oferta, nao proposta.
_RETRY_FACTUAL={}
_RETRY_TTL=1800
_SIM_RETRY={"sim","sim pode","pode","pode tentar","tenta",
 "tenta de novo","tente de novo","sim tenta de novo",
 "sim tente de novo","quero","sim quero","isso","aham","uhum"}
_NAO_RETRY={"nao","nao precisa","nao quero","deixa",
 "deixa pra la","esquece"}

def _resposta_curta_norm(texto):
    return re.sub(r"\s+"," ",re.sub(r"[.!?,;:]"," ",
                  _norm(texto))).strip()

def eh_resposta_retry(texto):
    """Sim/nao curto que responde a oferta de tentar de novo."""
    n=_resposta_curta_norm(texto)
    return n in _SIM_RETRY or n in _NAO_RETRY

def _salvar_retry(chat_id,texto,contexto=None):
    _RETRY_FACTUAL[_chave_chat(chat_id)]={
        "texto":str(texto or ""),
        "contexto":dict(contexto) if contexto else None,
        "quando":_time.time()}

def _limpar_retry(chat_id):
    _RETRY_FACTUAL.pop(_chave_chat(chat_id),None)

def retry_pendente(chat_id):
    pend=_RETRY_FACTUAL.get(_chave_chat(chat_id))
    if not pend or _time.time()-pend.get("quando",0)>_RETRY_TTL:
        if pend:
            _limpar_retry(chat_id)
        return None
    return dict(pend)

def tem_retry_pendente(chat_id):
    """Contexto factual ativo aguardando sim/nao (bot consulta
    antes do sim/nao de propostas MIS)."""
    return retry_pendente(chat_id) is not None

def _registrar_retry(chat_id,texto,contexto,resposta):
    """Oferta de tentar de novo na resposta = guarda a pergunta;
    resposta resolvida = limpa oferta anterior do chat."""
    if "quer que eu tente de novo" in _norm(resposta):
        _salvar_retry(chat_id,texto,contexto)
    else:
        _limpar_retry(chat_id)

def _responder_retry(texto,pesquisar,formatar,buscar_local,
                     chat_id,prazo_seg,buscar_ouro=None):
    """None = nao e sim/nao de oferta ativa (fluxo normal).
    Sim = repete a ultima factual do chat; nao = encerra a
    oferta sem tocar em proposta nenhuma."""
    pend=retry_pendente(chat_id)
    if not pend or not eh_resposta_retry(texto):
        return None
    if _resposta_curta_norm(texto) in _NAO_RETRY:
        _limpar_retry(chat_id)
        return "Beleza, não tento agora."
    efetivo=pend.get("texto") or ""
    ctx=pend.get("contexto")
    bruto=_com_prazo(lambda: _responder_base(
        efetivo,pesquisar,formatar,buscar_local,contexto=ctx,
        buscar_ouro=buscar_ouro),prazo_seg)
    if bruto is _SEM_RESPOSTA:
        _salvar_retry(chat_id,efetivo,ctx)
        return _falha_prazo(efetivo)
    resp=limpar_saida_usuario(bruto)
    _registrar_retry(chat_id,efetivo,ctx,resp)
    _salvar_contexto(chat_id,(ctx or {}).get("texto") or efetivo,
                     resp)
    return resp

def responder(texto, pesquisar=None, formatar=None, agora=None, buscar_local=None, chat_id=None, prazo_seg=None, buscar_ouro=None):
    """None = conversa normal. Texto = resposta factual com fonte
    ou falha honesta com motores/erro (nunca 'sem internet')."""
    rel=responder_relogio(texto, agora)
    if rel is not None:
        return rel
    retry=_responder_retry(texto,pesquisar,formatar,buscar_local,
                           chat_id,prazo_seg,buscar_ouro)
    if retry is not None:
        return retry
    ctx=eh_followup_contexto(texto,chat_id)
    if ctx:
        efetivo=_texto_followup(texto,ctx)
        bruto=_com_prazo(lambda: _responder_base(
            efetivo,pesquisar,formatar,buscar_local,contexto=ctx,
            buscar_ouro=buscar_ouro),prazo_seg)
        if bruto is _SEM_RESPOSTA:
            _salvar_retry(chat_id,efetivo,ctx)
            return _falha_prazo(efetivo)
        resp=limpar_saida_usuario(bruto)
        _registrar_retry(chat_id,efetivo,ctx,resp)
        _salvar_contexto(chat_id,ctx.get("texto") or efetivo,resp)
        return resp
    if not eh_factual_atual(texto):
        return None
    bruto=_com_prazo(lambda: _responder_base(
        texto, pesquisar, formatar, buscar_local,
        buscar_ouro=buscar_ouro),prazo_seg)
    if bruto is _SEM_RESPOSTA:
        _salvar_retry(chat_id,texto)
        return _falha_prazo(texto)
    resp=limpar_saida_usuario(bruto)
    _registrar_retry(chat_id,texto,None,resp)
    _salvar_contexto(chat_id,texto,resp)
    return resp


def responder_forcado(texto, pesquisar=None, formatar=None, agora=None, buscar_local=None, chat_id=None, prazo_seg=None, buscar_ouro=None):
    rel=responder_relogio(texto, agora)
    if rel is not None:
        return rel
    retry=_responder_retry(texto,pesquisar,formatar,buscar_local,
                           chat_id,prazo_seg,buscar_ouro)
    if retry is not None:
        return retry
    ctx=eh_followup_contexto(texto,chat_id)
    if ctx:
        efetivo=_texto_followup(texto,ctx)
        bruto=_com_prazo(lambda: _responder_base(
            efetivo,pesquisar,formatar,buscar_local,contexto=ctx,
            buscar_ouro=buscar_ouro),prazo_seg)
        if bruto is _SEM_RESPOSTA:
            _salvar_retry(chat_id,efetivo,ctx)
            return _falha_prazo(efetivo)
        resp=limpar_saida_usuario(bruto)
        _registrar_retry(chat_id,efetivo,ctx,resp)
        return resp
    bruto=_com_prazo(lambda: _responder_base(
        texto, pesquisar, formatar, buscar_local,
        buscar_ouro=buscar_ouro),prazo_seg)
    if bruto is _SEM_RESPOSTA:
        _salvar_retry(chat_id,texto)
        return _falha_prazo(texto)
    resp=limpar_saida_usuario(bruto)
    _registrar_retry(chat_id,texto,None,resp)
    _salvar_contexto(chat_id,texto,resp)
    return resp


def _responder_base(texto, pesquisar=None, formatar=None, buscar_local=None, contexto=None, buscar_ouro=None):
    _inicio_base=_time_mod.monotonic()
    # Alimentador clima primeiro (numero direto, sem busca generica).
    try:
        from agentes import zeus_clima as _clima
        resp = _clima.responder(texto)
        if resp is not None:
            return limpar_saida_cidade(resp)
    except Exception:
        pass
    # v17: ouro nao espera importar/rodar a busca generica.
    if eh_preco_ouro(texto):
        resp=_responder_preco_ouro(
            texto,pesquisar,formatar,buscar_local,contexto,
            buscar_ouro)
        if "R$" in resp and "Não conferi" not in resp and (
                _OURO_GET_JSON is None
                or os.getenv("ZEUS_FACTUAL_CACHE_PATH")):
            _aprender_caminho(texto,["ouro_direto"],
                              "cotação ouro grama",resp)
        elif "Não conferi" in resp:
            stale=_cache_ouro_caminho_stale(texto)
            if stale:
                linhas=[stale]+[x for x in resp.splitlines()
                                if "Não conferi" not in x
                                and not _norm(x).startswith("quer ")]
                return _com_oferta(linhas[:3],texto,"local")
        return resp
    # v19: dolar/euro/bitcoin/selic direto, sem fila generica.
    if eh_moeda_direta(texto) and not contexto:
        cache=_resposta_cache(texto) if (pesquisar is None or os.getenv("ZEUS_FACTUAL_CACHE_PATH")) else None
        if cache:
            return cache
        linha=_cotacao_moeda_direta(texto)
        if linha:
            _aprender_caminho(texto,["moeda_direta"],_consulta(texto),linha)
            return linha
    # v18: caminho aprendido fresco responde na hora (sem LLM,
    # sem rede); senao fontes diretas paralelas <10s. A fila
    # sequencial generica abaixo vira ultimo recurso.
    if not contexto:
        cache=_resposta_cache(texto) if (pesquisar is None or os.getenv("ZEUS_FACTUAL_CACHE_PATH")) else None
        if cache:
            return cache
        rapida=_responder_rapido_v18(
            texto,pesquisar,formatar,buscar_local,contexto,
            buscar_ouro)
        if rapida:
            return rapida
        # v19: rapida ja gastou o prazo; fila sequencial generica
        # depois dela so estourava o prazo total e a resposta
        # util/honesta era descartada ("pensando... vazia").
        if _time_mod.monotonic()-_inicio_base>4.5:
            return _falha_limpa(_consulta_rapida(texto),texto,
                                buscar_local,tentar_osm=False)
    variantes=(_variantes_contexto(contexto) if contexto else
               variantes_busca_local(texto) if eh_busca_local(texto)
               else variantes_consulta(texto))
    _dark = "dark web" in _norm(texto) or "deep web" in _norm(texto)
    if _dark:
        variantes=[v if "noticia" in _norm(v) else v+" noticias recentes"
                   for v in variantes]
    try:
        if pesquisar is None or formatar is None:
            from agentes import zeus_pesquisa_fonte as _pf
            pesquisar = pesquisar or _pf.pesquisar_com_fonte
            formatar = formatar or _pf.formatar
    except Exception as exc:
        log.warning("N::PESQUISA=falhou consulta=%r erro=%r",
                    variantes[0],exc)
        return _falha_limpa(variantes[0],texto,buscar_local)
    itens_comercio=[]
    for consulta in variantes[:2]:
        try:
            res = pesquisar(consulta)
        except Exception as exc:
            log.warning("N::PESQUISA=falhou consulta=%r erro=%r",
                        consulta,exc)
            continue
        if isinstance(res, dict) and res.get("ok"):
            saida = formatar(res)
            if eh_intencao_compra_preco(texto) or contexto:
                if not _resultado_comercio_relevante(texto,res,saida):
                    log.warning("N::COMERCIO=rejeitado consulta=%r "
                                "url=%r",consulta,res.get("url"))
                    continue
                item=_saida_comercio_limpa(texto,res,saida)
                # tira oferta do item; ela entra UMA vez no fim
                linhas=[x for x in item.splitlines()
                        if not _norm(x).startswith("quer ")]
                chave=_norm(linhas[0]) if linhas else ""
                if chave and chave not in [_norm(x.splitlines()[0])
                                           for x in itens_comercio]:
                    itens_comercio.append("\n".join(linhas))
                plural=any(k in _norm(texto) for k in
                           ("melhores","lojas","joalherias","precos"))
                if contexto or not plural or len(itens_comercio)>=3:
                    break
                continue
            if _resultado_login(res,saida):
                log.warning("N::LOGIN=rejeitado consulta=%r url=%r",
                            consulta,res.get("url"))
                continue
            if eh_busca_local(texto) and not eh_noticia_local(texto):
                if _excluido_comercio(_blob_resultado(res,saida)):
                    log.warning("N::LOCAL=rejeitado consulta=%r "
                                "url=%r",consulta,res.get("url"))
                    continue
            # v12: noticia/factual/dark web/local = resumo curto;
            # link/fonte so se pedido, senao oferta no fim.
            return _formatar_resultado_curto(texto,res,saida)
        # Diagnostico completo so no log, nunca para o usuario.
        log.warning("N::PESQUISA=falhou consulta=%r erro=%r motores=%r",
                    consulta,(res or {}).get("erro"),
                    (res or {}).get("motores"))
    if itens_comercio:
        linhas=itens_comercio[:3]
        if contexto and "sem preço conferido" in linhas[0] and (
                contexto.get("categoria")=="joalheria"
                or "ouro" in _norm(contexto.get("produto") or "")):
            cot=_cotacao_ouro_curta(pesquisar,formatar,buscar_ouro)
            if cot:
                linhas=linhas+[cot]
        return _com_oferta(linhas,texto,"local")
    if contexto:
        loja=contexto.get("loja") or (contexto.get("termo") or "loja").capitalize()
        linhas=["%s: sem preço conferido"%loja]
        if "ouro" in _norm(contexto.get("produto") or "") or contexto.get("categoria")=="joalheria":
            cot=_cotacao_ouro_curta(pesquisar,formatar,buscar_ouro)
            if cot:
                linhas.append(cot)
        return _com_oferta(linhas,texto,"local")
    return _falha_limpa(variantes[0],texto,buscar_local)


def _falha_limpa(consulta,texto,buscar_local=None,tentar_osm=True):
    """Erro curto, conversando; diagnostico so no log."""
    if eh_busca_local(texto) and not eh_noticia_local(texto):
        if not tentar_osm:
            return _resposta_itens_locais(texto,[])
        return _resposta_local_generica(texto,buscar_local)
    return "Não conferi isso agora. Quer que eu tente de novo?"

# --- Guard anti-bloqueador pos-LLM (16/12 v2) ---
# Se a LLM respondeu recusa generica ("sem acesso", "bloqueador",
# "nao disponho") ou inventou preco sem fonte, a resposta NAO sai:
# tenta a busca com fonte antes de entregar.
_BLOQUEADOR = (
    "bloqueador", "sem acesso a internet", "nao tenho acesso",
    "não tenho acesso", "nao disponho", "não disponho",
    "nao consigo acessar", "não consigo acessar",
    "sem acesso direto", "nao tenho informacoes sobre as ultimas",
    "não tenho informações sobre as últimas",
    "neste ambiente eu nao", "neste ambiente eu não",
    "cantos obscuros", "consulte um agregador",
    "sugiro consultar", "indique fontes especificas",
    "indique fontes específicas",
)
_CRIPTO = ("bitcoin", "btc", "ethereum", "eth", "criptomoeda",
           "cripto", "solana", "dolar", "euro", "selic")


def eh_bloqueador(resposta):
    n = _norm(resposta)
    return any(b in n for b in _BLOQUEADOR)


def _preco_sem_fonte(pergunta, resposta):
    """Preco/valor numerico em resposta factual sem link/fonte =
    provavel invencao (ex.: BTC R$ 42.979,80). Busca antes."""
    p, r = _norm(pergunta), str(resposta or "")
    if not any(c in p for c in _CRIPTO):
        return False
    if not re.search(r"(R\$|US\$|\$|%)\s?[\d.,]+", r):
        return False
    return "http" not in r and "fonte" not in _norm(r)


def _hora_divergente(pergunta, resposta, agora=None):
    if not eh_relogio(pergunta):
        return False
    m=re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", str(resposta or ""))
    if not m:
        return True
    a=_agora_sp(agora)
    dif=abs((int(m.group(1))*60+int(m.group(2)))-(a.hour*60+a.minute))
    return min(dif,1440-dif)>1

def aplicar_guard(pergunta, resposta, pesquisar=None, formatar=None, agora=None, buscar_local=None, chat_id=None, buscar_ouro=None):
    """Guard v12: bloqueador/preco sem fonte/comercio errado refaz;
    factual/resumo ok sai curto, sem pagina inteira nem dump."""
    if not resposta:
        return resposta
    if eh_relogio(pergunta):
        return responder_relogio(pergunta, agora)
    # v16: timeout/falha com oferta de tentar de novo sai como
    # esta (sem somar "Quer link ou endereço?") e arma o retry
    # do chat: o proximo "Sim" repete esta pergunta factual.
    if "quer que eu tente de novo" in _norm(resposta):
        if not eh_resposta_retry(pergunta):
            ctx_retry=eh_followup_contexto(pergunta,chat_id)
            _salvar_retry(
                chat_id,
                _texto_followup(pergunta,ctx_retry)
                if ctx_retry else pergunta,
                ctx_retry)
        limpa=limpar_saida_usuario(resposta)
        # v22: links preenchidos da falha nao sao apagados.
        return limpa if "http" in limpa else _texto_curto(limpa,180)
    comercio_errado = bool(
        (eh_intencao_compra_preco(pergunta)
         or eh_followup_contexto(pergunta,chat_id))
        and (_excluido_comercio(_norm(resposta))
             or _nome_login(str(resposta).splitlines()[0]
                            .split(":")[0])
             or (eh_preco_ouro(pergunta)
                 and "sem numero conferido" in _norm(resposta))))
    if not (eh_bloqueador(resposta) or comercio_errado
            or _preco_sem_fonte(pergunta, resposta)):
        n=_norm(pergunta)
        longa=(len(str(resposta))>700
               or len(str(resposta).splitlines())>6)
        detalhe=any(k in n for k in ("detalhe","detalhes","completo",
                    "completa","passo a passo","explica tudo"))
        if (eh_factual_atual(pergunta) or eh_busca_local(pergunta)
                or (longa and not detalhe)
                or any(k in n for k in ("resume","resumo","resumir",
                "busca","pesquisa","procura","noticia","dark web"))):
            return compactar_resposta_curta(pergunta,resposta)
        return limpar_saida_usuario(resposta)
    try:
        nova = responder_forcado(pergunta, pesquisar, formatar,
                                 buscar_local=buscar_local,
                                 chat_id=chat_id,
                                 buscar_ouro=buscar_ouro)
    except Exception:
        nova = None
    if nova:
        return limpar_saida_usuario(nova)
    if comercio_errado:
        ctx=contexto_local(chat_id)
        nome=(ctx or {}).get("loja") or termo_local(pergunta)
        return _com_oferta([
            "%s: sem preço conferido"%nome],pergunta,"local")
    return compactar_resposta_curta(pergunta,resposta)
