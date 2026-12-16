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
import re
import unicodedata
import urllib.parse
import urllib.request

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
    return ("⏰ Agora são %02d:%02d (horário de Brasília, "
            "America/Sao_Paulo), %s, %d de %s de %d."
            % (a.hour,a.minute,_DIAS_FMT[a.weekday()],a.day,
               _MESES_FMT[a.month-1],a.year))


def eh_factual_atual(texto):
    n = _norm(texto)
    if eh_relogio(texto):
        return True
    if len(n) < 8:
        return False
    if any(s in n for s in _SEM_BUSCA):
        return False
    if any(f in n for f in _FORTES):
        return True
    if any(t in n for t in _TEMPORAIS) and any(p in n for p in _PERGUNTA):
        return True
    return False


def _consulta(texto):
    """Limpa a frase para virar consulta de busca."""
    t = str(texto or "").strip()
    t = re.sub(r"^(zeus|oi|ola)[,!\s]+", "", t, flags=re.I)
    t = re.sub(r"\b(pesquisa|pesquise|busca|busque|procura|procure)"
               r"(\s+na\s+internet)?\b[:\s]*", "", t, flags=re.I)
    t = t.strip(" ?.!\"'`")
    return " ".join(t.split()[:14]) or str(texto or "").strip()


# --- v6: consulta reescrita + fallback local OSM (16/12) ---
# Frase literal longa ("Faco uma pra mim em Patinga qual o melhor
# preco...") zerou todos os motores e o erro tecnico vazou.
# Agora: intencao+cidade normalizada, variantes curtas, fallback
# OpenStreetMap sem chave, erro do usuario limpo (diagnostico so log).
def normalizar_cidade(texto):
    """Patinga isolado (transcricao) = Ipatinga/MG. Caratinga fica."""
    t=re.sub(r"\bpatinga\b","Ipatinga",str(texto or ""),flags=re.I)
    return t

def _cidade_local(n):
    if "caratinga" in n:
        return "Caratinga MG"
    return "Ipatinga MG"  # padrao Danilo; patinga/ipatinga/sem cidade

def variantes_consulta(texto):
    n=_norm(normalizar_cidade(texto))
    cidade=_cidade_local(n)
    if any(k in n for k in ("joalheria","alianca","ouro")):
        return ["joalherias %s aliança ouro preço"%cidade,
                "aliança ouro 18k %s"%cidade,
                "joalheria centro %s"%cidade]
    base=_consulta(normalizar_cidade(texto))
    out=[base]
    if "ipatinga" in n and "mg" not in n:
        out.append(base+" MG")
    return out

def _osm_get(url,params=None,data=None):
    if params:
        url=url+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,data=data,headers={
        "User-Agent":"ZeusBuscaLocal/1.0 (uso pessoal)"})
    with urllib.request.urlopen(req,timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))

def buscar_joalherias_osm(cidade="Ipatinga MG",get=None):
    """Nominatim (geocode) + Overpass shop=jewellery, sem chave.
    Devolve [{nome,endereco,fonte}] ou [] — nunca inventa."""
    get=get or _osm_get
    try:
        geo=get("https://nominatim.openstreetmap.org/search",
                {"q":cidade,"format":"json","limit":1})
        if not geo:
            return []
        lat,lon=float(geo[0]["lat"]),float(geo[0]["lon"])
        q=('[out:json][timeout:10];(node["shop"~"jewellery|gold"]'
           '(around:8000,%f,%f);way["shop"~"jewellery|gold"]'
           '(around:8000,%f,%f););out center tags 15;'
           %(lat,lon,lat,lon))
        dados=get("https://overpass-api.de/api/interpreter",
                  data=urllib.parse.urlencode({"data":q}).encode())
    except Exception as exc:
        log.warning("N::OSM=falhou erro=%r",exc)
        return []
    out=[]
    for el in (dados or {}).get("elements",[]):
        tags=el.get("tags") or {}
        nome=(tags.get("name") or "").strip()
        if not nome:
            continue
        partes=[tags.get("addr:street"),tags.get("addr:housenumber"),
                tags.get("addr:suburb"),tags.get("addr:city")]
        end=", ".join(str(x) for x in partes if x)
        item={"nome":nome,"endereco":end,
              "fonte":"https://www.openstreetmap.org/%s/%s"
                      %(el.get("type","node"),el.get("id",""))}
        if item not in out:
            out.append(item)
    return out[:10]

def _resposta_local_osm(texto,buscar_local=None):
    cidade=_cidade_local(_norm(normalizar_cidade(texto)))
    lojas=(buscar_local or buscar_joalherias_osm)(cidade)
    if not lojas:
        return None
    linhas=["💍 Joalherias em %s (OpenStreetMap, sem chave):"%cidade]
    for loja in lojas:
        linha="• %s"%loja["nome"]
        if loja.get("endereco"):
            linha+=" — "+loja["endereco"]
        linha+="\n  Fonte: "+loja["fonte"]
        linhas.append(linha)
    linhas.append("Preço do ouro/aliança: sem preço conferido "
                  "agora — confirma na loja, não vou inventar número.")
    return "\n".join(linhas)


def responder(texto, pesquisar=None, formatar=None, agora=None, buscar_local=None):
    """None = conversa normal. Texto = resposta factual com fonte
    ou falha honesta com motores/erro (nunca 'sem internet')."""
    rel=responder_relogio(texto, agora)
    if rel is not None:
        return rel
    if not eh_factual_atual(texto):
        return None
    return _responder_base(texto, pesquisar, formatar, buscar_local)


def responder_forcado(texto, pesquisar=None, formatar=None, agora=None, buscar_local=None):
    rel=responder_relogio(texto, agora)
    if rel is not None:
        return rel
    return _responder_base(texto, pesquisar, formatar, buscar_local)


def _responder_base(texto, pesquisar=None, formatar=None, buscar_local=None):
    # Alimentador clima primeiro (numero direto, sem busca generica).
    try:
        from agentes import zeus_clima as _clima
        resp = _clima.responder(texto)
        if resp is not None:
            return resp
    except Exception:
        pass
    variantes=variantes_consulta(texto)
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
    for consulta in variantes:
        try:
            res = pesquisar(consulta)
        except Exception as exc:
            log.warning("N::PESQUISA=falhou consulta=%r erro=%r",
                        consulta,exc)
            continue
        if isinstance(res, dict) and res.get("ok"):
            saida = formatar(res)
            if _dark:
                saida = ("🕵️ Pesquisa de leitura/reportagem sobre dark "
                         "web (fontes públicas, sem entrar em marketplace "
                         "nem comprar nada):\n" + saida)
            return saida
        # Diagnostico completo so no log, nunca para o usuario.
        log.warning("N::PESQUISA=falhou consulta=%r erro=%r motores=%r",
                    consulta,(res or {}).get("erro"),
                    (res or {}).get("motores"))
    return _falha_limpa(variantes[0],texto,buscar_local)


def _falha_limpa(consulta,texto,buscar_local=None):
    """Erro do usuario: 2 linhas limpas. Comercio local ainda
    entrega joalherias OSM; preco so com fonte."""
    n=_norm(normalizar_cidade(texto))
    if any(k in n for k in ("joalheria","alianca","ouro")):
        local=_resposta_local_osm(texto,buscar_local)
        if local:
            return local
    return ("🔎 Busquei %r, mas nenhuma fonte conferiu agora.\n"
            "Não vou inventar número — tenta de novo em instantes."
            % consulta)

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

def aplicar_guard(pergunta, resposta, pesquisar=None, formatar=None, agora=None):
    """Devolve resposta intacta se ok; se bloqueador/preco sem
    fonte, substitui pela busca com fonte (ou falha honesta)."""
    if not resposta:
        return resposta
    if _hora_divergente(pergunta, resposta, agora):
        return responder_relogio(pergunta, agora)
    if not (eh_bloqueador(resposta)
            or _preco_sem_fonte(pergunta, resposta)):
        return resposta
    try:
        nova = responder_forcado(pergunta, pesquisar, formatar)
    except Exception:
        nova = None
    return nova if nova else resposta
