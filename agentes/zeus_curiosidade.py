"""Zeus — curiosidade com autorização (candidatos a conhecimento).

Este módulo decide O QUE o Zeus quer aprender por conta própria e
guarda cada aprendizado como um CANDIDATO PENDENTE — nunca direto
na memória. O usuário autoriza cada um no Telegram tocando em
✅ Salvar (ou respondendo ``SALVAR <id>``) ou joga fora tocando em
❌ Descartar (ou respondendo ``DESCARTAR <id>``). Os botões são o
teclado inline de ``teclado_curiosidade``; os comandos digitados
continuam funcionando como fallback (o handler no bot vivo é outro
módulo; aqui só criamos e persistimos o pendente, e montamos o
teclado e o decodificador do ``callback_data``).

Fluxo:

1. ``escolher_temas`` olha primeiro os tópicos prioritários do
   usuário (Binance/trading de cripto, depois Python/análise/
   estudo — ver ``TOPICOS_PRIORITARIOS``), depois o perfil, as
   conversas recentes e os fatos que já existem, e devolve até 3
   temas por dia, com o motivo de cada um (``prioridade_trade`` |
   ``prioridade_estudo`` | ``perfil`` | ``conversa`` | ``lacuna`` |
   ``rotativo``). Temas que já viraram fatos ou que já estão
   pendentes (aguardando SALVAR/DESCARTAR) não são reestudados.
   Sem nenhum sinal, cai para o tema rotativo do dia da semana —
   a rotina nunca trava.
2. A rotina diária estuda cada tema com o ciclo existente
   (``ciclo_evolucao_llm`` — especialista + revisor) e, com o
   consenso pronto, chama ``novo_candidato`` + ``adicionar_pendente``
   e envia ``candidato_para_telegram`` no Telegram com os botões
   ✅ Salvar / ❌ Descartar (``teclado_curiosidade``). O resumo da
   manhã do bot lista os pendentes com um teclado por pendente
   (``teclado_pendentes_curiosidade``).
3. Quando o usuário toca em ✅ Salvar (ou responde ``SALVAR <id>``),
   o bot vivo chama ``resolver_pendente`` e depois ``registrar_fato``
   — só aí o conhecimento entra em ``memoria/fatos.json``. O toque
   no botão chega como ``callback_data`` ``salvar:<id>`` /
   ``descartar:<id>`` e é decodificado por
   ``interpretar_callback_curiosidade``.

Só stdlib. Nenhuma rede, nenhum arquivo local, nenhum segredo:
o acesso ao B2 chega por callables injetados — ``b2_get(chave)``
devolve bytes/str ou None, ``b2_put(chave, dados_bytes)`` grava
(mesmo contrato de ``zf_b2_get_v2`` / ``zf_b2_put_v2`` e de
``carregar_perfil`` em ``zeus_perfil.py``). O módulo nunca importa
``boto3`` nem toca em arquivo local.

Formato do candidato (pendente)::

    {
        "id": "AP-20261206-070012-AB12",
        "tema": "halving do Bitcoin",
        "pergunta_chave": "O que é o halving do Bitcoin?",
        "conhecimento": "O halving reduz pela metade ...",
        "fonte_llm": "especialista+revisor",
        "data": "2026-12-06",
        "motivo": "lacuna",
        "status": "pendente",
    }

Formato do fato (só depois do SALVAR — igual a
``_para_formato_b2`` de ``auto_aprendizado.py``)::

    {"p": ..., "r": ..., "ts": ..., "topico": ..., "fonte_llm": ...}

Filtro de dados sensíveis e dedup: os mesmos de
``auto_aprendizado.py`` (``PADROES_SENSIVEIS`` e similaridade
>= 0.65 ou igualdade exata em p/r). Nada aqui apaga fatos
antigos: ``registrar_fato`` só acrescenta no final.

Uso rápido (harness com mocks)::

    python agentes/zeus_curiosidade.py
"""

import json
import re
import secrets
import unicodedata
from datetime import date, datetime, timezone
from difflib import SequenceMatcher

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Prefixo dos IDs de candidato (AP = "aguardando permissão").
PREFIXO_ID = "AP-"

#: Chave dos candidatos pendentes no B2 (estado compartilhado entre
#: a rotina diária do GitHub Actions e o bot vivo — ao contrário do
#: ``propostas.json`` local, que morre com o runner efêmero).
CHAVE_PENDENTES = "memoria/pendentes.json"

#: Chave dos fatos salvos no B2 (só entra aqui depois do SALVAR).
CHAVE_FATOS = "memoria/fatos.json"

#: Máximo de candidatos criados por dia (o 4º tema do dia não gera
#: candidato — a rotina registra "limite_diario" e segue).
MAX_CANDIDATOS_DIA = 3

#: Máximo de fatos guardados (mesmo teto de ``auto_aprendizado.py``).
MAX_FATOS = 500

#: Limiar de duplicado (mesmo de ``auto_aprendizado.py``).
LIMIAR_DUPLICADO = 0.65

#: Tamanho máximo do ``callback_data`` de um botão inline no Telegram
#: (64 bytes). O ID do candidato tem 22 caracteres ("AP-AAAAMMDD-
#: HHMMSS-XXXX"), então "salvar:<id>" / "descartar:<id>" cabem
#: folgadamente; o limite é conferido mesmo assim em
#: ``_id_valido_para_botao`` — sem ele, o Telegram recusaria a
#: mensagem inteira.
CALLBACK_MAX_BYTES = 64

#: Máximo de pendentes com botões no teclado do resumo da manhã
#: (uma linha por pendente, 2 botões por linha). O dia só cria 3,
#: mas pendentes podem acumular; acima disso o resumo continua só
#: com o texto SALVAR <id> / DESCARTAR <id>.
MAX_PENDENTES_TECLADO = 10

#: Temas rotativos de fallback — os mesmos 7 de ``rotina_diaria.py``
#: (um por dia da semana, segunda = 0 ... domingo = 6). A rotina
#: pode passar os dela em ``temas_rotativos``; sem isso, estes valem.
TEMAS_ROTATIVOS = (
    "Respostas claras e diretas: como o Zeus pode responder de forma "
    "mais curta, clara e útil, sem enrolação",
    "Memória e aprendizado: como o Zeus pode lembrar melhor das "
    "preferências do usuário e aprender com as conversas",
    "Comandos no Telegram: como melhorar os comandos do Zeus no "
    "Telegram (ajuda, resumo, aprender, evoluir)",
    "Resumos e versões simples: como o Zeus pode resumir conversas e "
    "explicar as coisas de forma mais simples",
    "Busca na dark web e segurança: como melhorar a busca na dark web "
    "e proteger o usuário contra golpes e links perigosos",
    "Estabilidade e erros: como o Zeus pode falhar menos e explicar os "
    "erros de forma mais amigável quando algo dá errado",
    "Acessibilidade: como deixar as respostas do Zeus mais legíveis e "
    "fáceis de usar para todos",
)

#: Tópicos prioritários de aprendizado autônomo, na ordem pedida
#: pelo usuário (2026-12-07): primeiro Binance e trading de
#: cripto, depois Python, análise e estudo. "Binance" é o termo
#: principal — o usuário esclareceu que o "Meriva Trade" que ele
#: citou antes era a Binance, corretora/exchange de criptomoedas
#: (futuros, alavancagem etc.). Nada aqui é uma definição
#: inventada: são os termos literais que ele pediu para priorizar.
#: O 1º item da lista de trade é a âncora (Binance): quando
#: disponível, ele tenta a 1ª vaga de trade do dia; depois de
#: salvo (virar fato), não volta — a rotação assume.
#: ``escolher_temas`` estuda estes temas antes de perfil, lacunas
#: e conversas, mas nunca salva nada sozinho: cada tema estudado
#: vira um candidato pendente que só entra na memória com SALVAR
#: no Telegram (o gate SALVAR/DESCARTAR corrige o rumo se um tema
#: for estudado na direção errada).
TOPICOS_PRIORITARIOS_TRADE = (
    "Binance: como funciona a corretora/exchange de criptomoedas — "
    "conta, depósitos, saques, taxas e segurança",
    "Trading de criptomoedas na Binance: futuros, alavancagem, "
    "margem e gestão de risco",
    "Análise técnica para trading de cripto: suportes, "
    "resistências, tendências e indicadores",
    "Estratégias de trade de criptomoedas: scalping, day trade, "
    "swing trade e quando entrar ou sair",
    "Corretoras e exchanges de criptomoedas: como comparar e "
    "escolher (taxas, liquidez, segurança)",
    "Futuros de Bitcoin e altcoins: como funcionam os contratos, "
    "funding e liquidação",
    "Ordens no trading de cripto: mercado, limite, stop loss, take "
    "profit e OCO",
    "Alavancagem no trading de cripto: como funciona, riscos e como "
    "evitar a liquidação",
)

TOPICOS_PRIORITARIOS_ESTUDO = (
    "Escrever em Python: boas práticas, organização de código e "
    "automação de tarefas",
    "Análise de dados em Python: pandas, gráficos e como tirar "
    "conclusões dos dados",
    "Métodos de estudo: como aprender melhor e reter o que se estuda",
    "Python para trading: como ler dados de mercado e calcular "
    "indicadores com Python",
)

#: Todos os tópicos prioritários, trade primeiro.
TOPICOS_PRIORITARIOS = TOPICOS_PRIORITARIOS_TRADE + TOPICOS_PRIORITARIOS_ESTUDO

#: Máximo de vagas do dia ocupadas por tópicos prioritários de
#: trade: com 3 candidatos/dia, no máximo 2 são de trade — a vaga
#: restante fica para Python/análise/estudo quando houver tema
#: disponível, para o estudo não virar só trade. Sem tema de estudo
#: disponível, trade ocupa as vagas restantes.
MAX_PRIORITARIOS_TRADE_POR_DIA = 2

#: Padrões de dado sensível — cópia exata de ``PADROES_SENSIVEIS``
#: de ``auto_aprendizado.py`` (manter os dois iguais).
PADROES_SENSIVEIS = [
    r"senha",
    r"password",
    r"api[_-]?key",
    r"api[_-]?token",
    r"secret",
    r"token\s*[:=]",
    r"chave\s+(secreta|privada|api)",
    r"\bcpf\b",
    r"\brg\b\s*\d",
    r"cart[aã]o\s+de\s+cr[eé]dito",
    r"\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}",
]

#: Frases de "não sei" do assistente — sinal de lacuna: o usuário
#: perguntou algo e o Zeus respondeu que não sabia.
_FRASES_NAO_SEI = (
    "não sei",
    "nao sei",
    "não tenho essa informação",
    "nao tenho essa informacao",
    "não tenho informação",
    "não sei dizer",
    "não sei te dizer",
    "não consigo responder",
    "não tenho dados sobre",
    "não encontrei informação",
)

#: Saudações e mensagens curtas demais para virar tema de estudo.
_SAUDACOES = (
    "oi", "olá", "ola", "bom dia", "boa tarde", "boa noite",
    "tudo bem", "tudo bom", "obrigado", "obrigada", "valeu",
    "tchau", "até mais", "ate mais",
)

#: Tamanho mínimo (em caracteres) de uma mensagem de usuário para
#: virar tema de estudo.
_MIN_TAMANHO_TEMA = 20

#: Palavras ignoradas na comparação de cobertura (mesmo conjunto de
#: ``_similaridade`` em ``auto_aprendizado.py``).
_STOPWORDS = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos",
    "e", "em", "um", "uma", "que", "me", "se", "no", "na",
}


# ---------------------------------------------------------------------------
# Utilidades (mesma lógica de auto_aprendizado.py, sem importar o app)
# ---------------------------------------------------------------------------

def _normalizar(txt):
    """Minúsculas, sem acento, só letras/números/espaços."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _palavras(txt):
    """Palavras de conteúdo (sem stopwords) de um texto."""
    return [w for w in _normalizar(txt).split() if w not in _STOPWORDS]


def _similaridade(a, b):
    """Similaridade 0..1 (mesma fórmula de ``auto_aprendizado.py``)."""
    wa = " ".join(_palavras(a))
    wb = " ".join(_palavras(b))
    ta, tb = set(wa.split()), set(wb.split())
    if not ta or not tb:
        return 0.0
    jaccard = len(ta & tb) / len(ta | tb)
    return 0.5 * jaccard + 0.5 * SequenceMatcher(None, wa, wb).ratio()


def _texto_do_conhecimento(item):
    """Texto único de um fato, aceitando os dois formatos.

    Formato novo: {"pergunta_chave", "conhecimento"}.
    Formato antigo do B2: {"p", "r"}.
    """
    item = item or {}
    p = item.get("pergunta_chave") or item.get("p") or item.get("pergunta") or ""
    r = item.get("conhecimento") or item.get("r") or item.get("resposta") or ""
    if r and r != p:
        return "%s => %s" % (p, r)
    return str(p)


def _coberto(texto, fatos):
    """True se algum fato já cobre o texto (similaridade >= 0.65 ou
    um contém o outro, sem acento/maiúscula)."""
    palavras = set(_palavras(texto))
    if not palavras:
        return False
    normalizado = " ".join(_normalizar(texto).split())
    for fato in fatos or []:
        texto_fato = _texto_do_conhecimento(fato)
        if _similaridade(texto, texto_fato) >= LIMIAR_DUPLICADO:
            return True
        normalizado_fato = " ".join(_normalizar(texto_fato).split())
        if normalizado and normalizado_fato and (
            normalizado in normalizado_fato or normalizado_fato in normalizado
        ):
            return True
    return False


def _hoje_iso():
    return date.today().isoformat()


def _agora_utc():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Escolha de temas (determinística, sem rede)
# ---------------------------------------------------------------------------

def _itens_perfil(perfil):
    """Itens de texto do perfil, na ordem das seções.

    Ordem: projetos, objetivos, preferencias, notas — o que o
    usuário faz/quer fazer primeiro, depois o que ele prefere.
    """
    perfil = perfil or {}
    itens = []
    for secao in ("projetos", "objetivos", "preferencias", "notas"):
        for item in perfil.get(secao) or []:
            texto = str(item or "").strip()
            if texto:
                itens.append(texto)
    return itens


def _mensagens_usuario(conversas):
    """Mensagens do usuário, em ordem cronológica.

    Aceita dicts {"role", "content"} (formato de ``_historico_local``
    da rotina) ou strings soltas (tratadas como mensagem do usuário).
    """
    mensagens = []
    for msg in conversas or []:
        if isinstance(msg, str):
            if msg.strip():
                mensagens.append(msg.strip())
        elif isinstance(msg, dict):
            if str(msg.get("role") or "").lower() == "user":
                conteudo = str(msg.get("content") or "").strip()
                if conteudo:
                    mensagens.append(conteudo)
    return mensagens


def _eh_saudacao_ou_comando(texto):
    """True para saudação, comando do Zeus ou mensagem curta demais."""
    limpo = str(texto or "").strip()
    if len(limpo) < _MIN_TAMANHO_TEMA:
        return True
    normalizado = " ".join(_normalizar(limpo).split())
    for saudacao in _SAUDACOES:
        if normalizado == saudacao or normalizado.startswith(saudacao + " "):
            return True
    minusculo = limpo.lower()
    if minusculo.startswith("zeus ") or minusculo.startswith("zeus,"):
        return True
    if minusculo.startswith("aprenda:"):
        return True
    return False


def _lacunas(conversas):
    """Temas que o Zeus admitiu não saber.

    Para cada resposta do assistente com frase de "não sei", pega
    a pergunta do usuário imediatamente anterior. Devolve a lista
    de perguntas, em ordem cronológica, sem repetir.
    """
    lacunas = []
    vistos = set()
    anterior_usuario = ""
    for msg in conversas or []:
        if isinstance(msg, str):
            continue
        if not isinstance(msg, dict):
            continue
        papel = str(msg.get("role") or "").lower()
        conteudo = str(msg.get("content") or "").strip()
        if papel == "user":
            anterior_usuario = conteudo
        elif papel == "assistant" and conteudo and anterior_usuario:
            normalizado = _normalizar(conteudo)
            if any(frase in normalizado for frase in _FRASES_NAO_SEI):
                chave = " ".join(_normalizar(anterior_usuario).split())
                if chave and chave not in vistos and not _eh_saudacao_ou_comando(anterior_usuario):
                    vistos.add(chave)
                    lacunas.append(anterior_usuario)
    return lacunas


def _ordem_rotativa(lista, data):
    """Itens da lista em ordem rotativa a partir da data.

    O ponto de partida gira um passo por dia (ordinal da data),
    para um tema descartado (DESCARTAR) não ser reestudado no dia
    seguinte e o estudo variar ao longo da semana. Determinístico
    por data: mesma data, mesma ordem.
    """
    lista = list(lista or [])
    if not lista:
        return []
    try:
        ordinal = data.toordinal()
    except Exception:
        ordinal = 0
    inicio = ordinal % len(lista)
    return lista[inicio:] + lista[:inicio]


def escolher_temas(perfil, conversas_recentes, fatos, criados_hoje=0,
                   max_n=3, temas_rotativos=None, dia_semana=None,
                   temas_ja_pendentes=None, data=None):
    """Escolhe os temas de estudo do dia, com o motivo de cada um.

    Prioridade: (0) tópicos prioritários do usuário — Binance/
    trading de cripto primeiro (a âncora Binance tenta a 1ª vaga
    de trade do dia; no máximo 2 de trade por dia), depois
    Python/análise/estudo — que ainda não viraram fatos nem já
    estão pendentes; (a) interesses/projetos explícitos do perfil
    que ainda não viraram fatos; (b) lacunas — perguntas recentes
    que o Zeus respondeu que não sabia; (c) temas que apareceram
    nas conversas recentes e não viraram conhecimento. Sem nenhum
    sinal, cai para o tema rotativo do dia da semana.

    ``criados_hoje`` é quantos candidatos já foram criados hoje:
    se já chegou a ``MAX_CANDIDATOS_DIA``, devolve lista vazia.
    ``dia_semana`` (0 = segunda ... 6 = domingo) só serve ao
    fallback rotativo; sem ele, usa o dia atual (UTC).
    ``temas_ja_pendentes`` é a lista de temas dos candidatos que
    já aguardam SALVAR/DESCARTAR (a rotina passa os temas de
    ``memoria/pendentes.json``): um tema pendente nunca é
    reestudado. ``data`` é a data da rotação dos tópicos
    prioritários; sem ela, usa o dia atual.

    Devolve lista de dicts ``{"tema": str, "motivo": str}`` com
    motivo em "prioridade_trade" | "prioridade_estudo" | "perfil" |
    "conversa" | "lacuna" | "rotativo".
    Determinística: mesma entrada, mesma saída, sem rede.
    """
    try:
        criados = int(criados_hoje or 0)
    except (TypeError, ValueError):
        criados = 0
    vagas = MAX_CANDIDATOS_DIA - criados
    if vagas <= 0:
        return []
    try:
        limite = int(max_n or 0)
    except (TypeError, ValueError):
        limite = 0
    limite = max(0, min(limite, vagas))

    fatos = list(fatos or [])
    escolhidos = []
    vistos = set()

    def _adicionar(tema, motivo):
        if len(escolhidos) >= limite:
            return
        tema = str(tema or "").strip()
        if not tema:
            return
        chave = " ".join(_normalizar(tema).split())
        if not chave or chave in vistos:
            return
        vistos.add(chave)
        escolhidos.append({"tema": tema, "motivo": motivo})

    # (0) Prioridade do usuário: Binance/trading de cripto
    # primeiro, Python/análise/estudo depois. Só entram temas que
    # ainda não viraram fatos nem já estão pendentes (aguardando
    # SALVAR/DESCARTAR) — um tema descartado só volta quando a
    # rotação chegar nele de novo, e um tema pendente nunca é
    # reestudado. No máximo 2 vagas de trade por dia: a vaga
    # restante fica para estudo quando houver tema disponível.
    pendentes = set()
    for tema_pendente in temas_ja_pendentes or []:
        chave_p = " ".join(_normalizar(tema_pendente).split())
        if chave_p:
            pendentes.add(chave_p)
    if data is None:
        data = date.today()

    def _disponivel_prioritario(tema):
        chave = " ".join(_normalizar(tema).split())
        if not chave or chave in pendentes:
            return False
        return not _coberto(tema, fatos)

    vagas_trade = min(MAX_PRIORITARIOS_TRADE_POR_DIA, limite)
    n_trade = 0
    # Âncora: o tema principal (Binance, 1º da lista) tenta a 1ª
    # vaga de trade do dia quando disponível. Depois de salvo
    # (fato), não volta — a rotação assume.
    if vagas_trade > 0 and _disponivel_prioritario(TOPICOS_PRIORITARIOS_TRADE[0]):
        antes = len(escolhidos)
        _adicionar(TOPICOS_PRIORITARIOS_TRADE[0], "prioridade_trade")
        if len(escolhidos) > antes:
            n_trade += 1
    for tema in _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, data):
        if n_trade >= vagas_trade or len(escolhidos) >= limite:
            break
        if _disponivel_prioritario(tema):
            antes = len(escolhidos)
            _adicionar(tema, "prioridade_trade")
            if len(escolhidos) > antes:
                n_trade += 1
    for tema in _ordem_rotativa(TOPICOS_PRIORITARIOS_ESTUDO, data):
        if len(escolhidos) >= limite:
            break
        if _disponivel_prioritario(tema):
            _adicionar(tema, "prioridade_estudo")
    # Sem tema de estudo disponível, trade ocupa as vagas restantes.
    for tema in _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, data):
        if len(escolhidos) >= limite:
            break
        if _disponivel_prioritario(tema):
            _adicionar(tema, "prioridade_trade")

    # (a) Perfil: interesses/projetos que ainda não viraram fatos.
    for item in _itens_perfil(perfil):
        if len(escolhidos) >= limite:
            break
        if not _coberto(item, fatos):
            _adicionar(item, "perfil")

    # (b) Lacunas: o Zeus disse que não sabia — aprender é prioridade.
    for pergunta in _lacunas(conversas_recentes):
        if len(escolhidos) >= limite:
            break
        if not _coberto(pergunta, fatos):
            _adicionar(pergunta, "lacuna")

    # (c) Conversas: temas perguntados que não viraram conhecimento.
    for mensagem in _mensagens_usuario(conversas_recentes):
        if len(escolhidos) >= limite:
            break
        if _eh_saudacao_ou_comando(mensagem):
            continue
        if not _coberto(mensagem, fatos):
            _adicionar(mensagem, "conversa")

    # Fallback rotativo: sem nenhum sinal, o tema do dia da semana.
    if not escolhidos:
        rotativos = list(temas_rotativos or TEMAS_ROTATIVOS)
        if rotativos:
            if dia_semana is None:
                dia_semana = date.today().weekday()
            try:
                indice = int(dia_semana) % len(rotativos)
            except (TypeError, ValueError):
                indice = 0
            _adicionar(rotativos[indice], "rotativo")

    return escolhidos


# ---------------------------------------------------------------------------
# Candidatos
# ---------------------------------------------------------------------------

def novo_candidato(tema, pergunta_chave, conhecimento, fonte_llm, motivo=""):
    """Cria um candidato pendente (ainda NÃO está na memória).

    ID no formato ``AP-AAAAMMDD-HHMMSS-XXXX`` (XXXX = 4 hex
    aleatórios, UTC).
    """
    agora = _agora_utc()
    sufixo = secrets.token_hex(2).upper()
    return {
        "id": "%s%s-%s-%s" % (
            PREFIXO_ID,
            agora.strftime("%Y%m%d"),
            agora.strftime("%H%M%S"),
            sufixo,
        ),
        "tema": str(tema or "").strip(),
        "pergunta_chave": str(pergunta_chave or "").strip(),
        "conhecimento": str(conhecimento or "").strip(),
        "fonte_llm": str(fonte_llm or "").strip(),
        "data": _hoje_iso(),
        "motivo": str(motivo or "").strip(),
        "status": "pendente",
    }


def contem_sensivel(texto):
    """True se o texto tem dado sensível (mesmos termos de
    ``auto_aprendizado.py``: senha, chave/token, CPF, cartão...)."""
    return any(re.search(p, str(texto or "").lower()) for p in PADROES_SENSIVEIS)


def candidato_para_telegram(c):
    """Mensagem pt-BR do candidato para o Telegram.

    Título, tema, o conhecimento (resumido se muito longo), o ID
    em destaque e a instrução exata para guardar ou descartar: os
    botões ✅ Salvar / ❌ Descartar (``teclado_curiosidade``) e, como
    fallback, os comandos digitados SALVAR <id> / DESCARTAR <id>.
    """
    c = c or {}
    conhecimento = str(c.get("conhecimento") or "").strip()
    if len(conhecimento) > 1200:
        conhecimento = conhecimento[:1200].rstrip() + " …"
    linhas = [
        "🧠 Zeus aprendeu algo novo — aguardando sua autorização",
        "",
        "Tema: %s" % (str(c.get("tema") or "").strip() or "(sem tema)"),
        "",
        conhecimento or "(sem conteúdo)",
        "",
        "ID: %s" % str(c.get("id") or ""),
        "",
        "Para guardar na memória, toque em ✅ Salvar abaixo — ou responda:",
        "SALVAR %s" % str(c.get("id") or ""),
        "",
        "Para jogar fora, toque em ❌ Descartar abaixo — ou responda:",
        "DESCARTAR %s" % str(c.get("id") or ""),
    ]
    return "\n".join(linhas)[:3800]


#: Formato dos IDs de candidato aceitos nos botões (o mesmo de
#: ``novo_candidato``: "AP-AAAAMMDD-HHMMSS-XXXX").
_ID_CANDIDATO_RE = re.compile(r"^AP-[A-Za-z0-9-]+$")


def _id_valido_para_botao(candidato_id):
    """ID usável num ``callback_data``: formato AP-... e cabe em 64
    bytes com o prefixo "salvar:" / "descartar:" (o mais longo é
    "descartar:", conferido aqui)."""
    cid = str(candidato_id or "").strip()
    if not cid or _ID_CANDIDATO_RE.match(cid) is None:
        return False
    return len(("descartar:%s" % cid).encode("utf-8")) <= CALLBACK_MAX_BYTES


def teclado_curiosidade(candidato_id):
    """Teclado inline [✅ Salvar] [❌ Descartar] de UM candidato.

    Mesmo formato de ``montar_teclado_confirmacao`` do orquestrador
    (``confirmar:<id>`` / ``cancelar:<id>``): ``callback_data`` é
    ``salvar:<id>`` / ``descartar:<id>``, lido de volta por
    ``interpretar_callback_curiosidade`` no bot vivo, que reutiliza a
    mesma lógica de SALVAR/DESCARTAR — nada muda no portão.

    Devolve None quando o ID é inválido ou não cabe em 64 bytes: sem
    teclado, a mensagem sai só com o texto SALVAR/DESCARTAR.
    """
    cid = str(candidato_id or "").strip()
    if not _id_valido_para_botao(cid):
        return None
    return {
        "inline_keyboard": [[
            {"text": "✅ Salvar", "callback_data": "salvar:%s" % cid},
            {"text": "❌ Descartar", "callback_data": "descartar:%s" % cid},
        ]]
    }


def teclado_pendentes_curiosidade(pendentes, max_pendentes=MAX_PENDENTES_TECLADO):
    """Teclado inline dos pendentes (resumo da manhã): uma linha por
    pendente, [✅ Salvar <id>] [❌ Descartar <id>].

    Pendentes sem ID válido são pulados; None quando não sobra nenhum
    (o resumo sai só com o texto). Limitado a ``max_pendentes`` linhas.
    """
    linhas = []
    for p in (pendentes or []):
        if len(linhas) >= max(1, int(max_pendentes or 0)):
            break
        if not isinstance(p, dict):
            continue
        cid = str(p.get("id") or "").strip()
        if not _id_valido_para_botao(cid):
            continue
        linhas.append([
            {"text": "✅ Salvar %s" % cid, "callback_data": "salvar:%s" % cid},
            {"text": "❌ Descartar %s" % cid, "callback_data": "descartar:%s" % cid},
        ])
    if not linhas:
        return None
    return {"inline_keyboard": linhas}


def interpretar_callback_curiosidade(data):
    """Decodifica o ``callback_data`` de um botão Salvar/Descartar.

    Devolve ``("SALVAR", id)`` / ``("DESCARTAR", id)`` ou
    ``(None, None)`` quando o dado não é um botão de curiosidade.
    """
    if not isinstance(data, str):
        return (None, None)
    partes = data.strip().split(":", 1)
    if len(partes) != 2:
        return (None, None)
    acao, cid = partes[0].strip().lower(), partes[1].strip()
    if acao == "salvar" and _id_valido_para_botao(cid):
        return ("SALVAR", cid)
    if acao == "descartar" and _id_valido_para_botao(cid):
        return ("DESCARTAR", cid)
    return (None, None)


def pendentes_para_resumo(pendentes):
    """Linhas dos pendentes para o resumo da manhã (07:30).

    Ex.: "🧠 Aguardando sua autorização (2): <tema> — SALVAR AP-...".
    String vazia se não houver pendentes.
    """
    pendentes = [p for p in (pendentes or []) if isinstance(p, dict)]
    if not pendentes:
        return ""
    linhas = ["🧠 Aguardando sua autorização (%d):" % len(pendentes)]
    for p in pendentes:
        linhas.append("- %s — SALVAR %s" % (
            str(p.get("tema") or "").strip() or "(sem tema)",
            str(p.get("id") or ""),
        ))
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Persistência dos pendentes (via B2 injetado)
# ---------------------------------------------------------------------------

class ErroLeituraB2(Exception):
    """A leitura do B2 falhou e não se sabe o que há na chave.

    É o "não sei" — diferente de "não existe". Quem resolve um
    pendente (SALVAR/DESCARTAR) deve tratar isto como erro honesto
    (avisar o cofre), nunca como "ID desconhecido".
    """


class _ErroLeituraSentinela:
    """Sentinela devolvida por ``_ler_json_b2`` quando a leitura falhou."""

    def __repr__(self):
        return "<erro-leitura-b2>"


_ERRO_LEITURA = _ErroLeituraSentinela()


def _ler_json_b2(b2_get, chave):
    """Lê uma lista JSON do B2. Devolve a lista, [] ou _ERRO_LEITURA.

    [] só quando a chave comprovadamente não existe
    (``FileNotFoundError`` do adaptador) ou a lista é vazia de
    verdade. _ERRO_LEITURA quando a leitura falhou (exceção do
    adaptador, JSON corrompido, formato inesperado): "não sei",
    nunca "não há". ``None`` do adaptador continua valendo [] — o
    adaptador da rotina (boto3) devolve None tanto para ausente
    quanto para erro, e a rotina não distingue; quem precisa
    distinguir (o bot) usa um adaptador que levanta exceção em vez
    de devolver None (ver ``_assistente_b2_get_estrito`` no bot).
    """
    try:
        bruto = b2_get(chave)
    except FileNotFoundError:
        return []
    except Exception:
        return _ERRO_LEITURA
    if bruto is None:
        return []
    try:
        if isinstance(bruto, bytes):
            bruto = bruto.decode("utf-8")
        dados = json.loads(bruto)
    except Exception:
        return _ERRO_LEITURA
    if isinstance(dados, list):
        return [d for d in dados if isinstance(d, dict)]
    if isinstance(dados, dict) and isinstance(dados.get("pendentes"), list):
        return [d for d in dados["pendentes"] if isinstance(d, dict)]
    return _ERRO_LEITURA


def _sem_surrogados_soltos(obj):
    """Devolve uma cópia de ``obj`` sem surrogates solitários.

    Um surrogate solitário (U+D800–U+DFFF) pode chegar num texto gerado
    por LLM: o ``json.loads`` do Python aceita o escape ``"\\ud83d"`` e
    devolve um ``str`` com o surrogate. Ele serializa bem com
    ``ensure_ascii=False``, mas o ``.encode("utf-8")`` levanta
    ``UnicodeEncodeError`` — e a escrita inteira da lista falha (foi o
    que matou os 3 candidatos do run #6 do workflow, 21:30–21:35). Trocar
    por U+FFFD mantém o texto legível e o arquivo JSON válido.
    """
    if isinstance(obj, str):
        return "".join(
            ch if not 0xD800 <= ord(ch) <= 0xDFFF else "\ufffd"
            for ch in obj
        )
    if isinstance(obj, list):
        return [_sem_surrogados_soltos(item) for item in obj]
    if isinstance(obj, dict):
        return {
            _sem_surrogados_soltos(chave): _sem_surrogados_soltos(valor)
            for chave, valor in obj.items()
        }
    return obj


def _gravar_json_b2(b2_put, chave, lista):
    """Grava uma lista JSON no B2. Devolve True se o B2 confirmou.

    Levanta exceção se ``b2_put`` levantar (adaptador da rotina);
    devolve False se ``b2_put`` devolver False (adaptador do bot).
    Quem chama DEVE verificar o retorno: ignorá-lo resolve um
    pendente que continua no B2 (fantasma).

    A lista é sanitizada antes de serializar (``_sem_surrogados_soltos``):
    texto de LLM pode trazer surrogate solitário, que quebra o
    ``.encode("utf-8")`` e derrubaria a escrita inteira.
    """
    try:
        dados = json.dumps(_sem_surrogados_soltos(list(lista or [])),
                           ensure_ascii=False, indent=1)
        if isinstance(dados, str):
            dados = dados.encode("utf-8")
    except Exception as exc:
        raise ValueError("serialização JSON falhou: %s" % str(exc)[:200])
    return bool(b2_put(chave, dados))


def carregar_pendentes(b2_get):
    """Lista de candidatos pendentes.

    Tolerante por desenho (resumo da manhã): B2 ausente,
    corrompido ou fora -> []. [] aqui significa "não sei", não
    "não há" — quem precisa distinguir (SALVAR/DESCARTAR, "o que
    ficou pendente?") usa ``resolver_pendente`` (que levanta
    ``ErroLeituraB2``) ou a saúde do B2 no bot.
    """
    dados = _ler_json_b2(b2_get, CHAVE_PENDENTES)
    if dados is _ERRO_LEITURA:
        return []
    return dados


def adicionar_pendente_detalhado(b2_get, b2_put, candidato):
    """Acrescenta um candidato aos pendentes, com o motivo distinguido.

    Devolve ``(ok, motivo)``. ``motivo`` é "ok" | "já existe" |
    "candidato inválido (sem id)" | "leitura falhou ..." |
    "serialização falhou: ..." | "gravação falhou: ..." |
    "gravação não confirmada pelo B2". A exceção real vai truncada no
    motivo (sem segredos): é o que faltou no run #6, cujo resumo só
    dizia "não consegui gravar" sem dizer por quê. Idempotente pelo ID.
    """
    if not isinstance(candidato, dict) or not str(candidato.get("id") or ""):
        return False, "candidato inválido (sem id)"
    try:
        pendentes = _ler_json_b2(b2_get, CHAVE_PENDENTES)
    except Exception as exc:
        return False, "leitura falhou: %s" % str(exc)[:200]
    if pendentes is _ERRO_LEITURA:
        return False, ("leitura falhou (não sei o que há em %s)"
                       % CHAVE_PENDENTES)
    if any(str(p.get("id") or "") == str(candidato.get("id")) for p in pendentes):
        return True, "já existe"
    pendentes.append(dict(candidato))
    try:
        ok = _gravar_json_b2(b2_put, CHAVE_PENDENTES, pendentes)
    except Exception as exc:
        # A serialização levanta ValueError com o prefixo
        # "serialização JSON falhou:"; qualquer outra exceção é do put.
        if isinstance(exc, ValueError) and str(exc).startswith(
                "serialização JSON falhou:"):
            return False, "serialização falhou: %s" % str(exc)[:200]
        return False, "gravação falhou: %s" % str(exc)[:200]
    if not ok:
        return False, "gravação não confirmada pelo B2"
    return True, "ok"


def adicionar_pendente(b2_get, b2_put, candidato):
    """Acrescenta um candidato aos pendentes. Devolve True/False.

    Idempotente pelo ID: se o ID já existe, não duplica e devolve
    True. False só quando não conseguiu gravar no B2. O motivo
    distinguido está em ``adicionar_pendente_detalhado``.
    """
    ok, _motivo = adicionar_pendente_detalhado(b2_get, b2_put, candidato)
    return ok


def resolver_pendente(b2_get, b2_put, candidato_id):
    """Remove um pendente e o devolve (None se não existir).

    É o passo do ``SALVAR``/``DESCARTAR``: o bot vivo resolve o
    pendente e, no caso do SALVAR, grava o fato com
    ``registrar_fato``. Se a gravação falhar, devolve None e o
    pendente continua lá. Se a LEITURA falhar, levanta
    ``ErroLeituraB2`` — "não sei" não é "não existe" e o bot
    precisa avisar o cofre em vez de dizer "não encontrei".
    """
    candidato_id = str(candidato_id or "").strip()
    if not candidato_id:
        return None
    pendentes = _ler_json_b2(b2_get, CHAVE_PENDENTES)
    if pendentes is _ERRO_LEITURA:
        raise ErroLeituraB2(
            "não consegui ler %s no B2" % CHAVE_PENDENTES)
    for i, p in enumerate(pendentes):
        if str(p.get("id") or "") == candidato_id:
            candidato = pendentes.pop(i)
            try:
                ok = _gravar_json_b2(b2_put, CHAVE_PENDENTES, pendentes)
            except Exception:
                return None
            if not ok:
                return None  # gravação não confirmada: pendente mantido
            return candidato
    return None


# ---------------------------------------------------------------------------
# Fatos (só depois do SALVAR)
# ---------------------------------------------------------------------------

def fato_de_candidato(c):
    """Converte o candidato para o formato de ``memoria/fatos.json``.

    Mesmo formato de ``_para_formato_b2`` em ``auto_aprendizado.py``:
    ``{"p", "r", "ts", "topico", "fonte_llm"}``.
    """
    c = c or {}
    return {
        "p": str(c.get("pergunta_chave") or "").strip(),
        "r": str(c.get("conhecimento") or "").strip(),
        "ts": str(c.get("data") or _hoje_iso()),
        "topico": str(c.get("tema") or "").strip(),
        "fonte_llm": str(c.get("fonte_llm") or "").strip(),
    }


def _eh_duplicado_fato(novo, fatos_existentes):
    """True se o fato já existe: igualdade exata em p/r ou
    similaridade >= 0.65 com algum fato existente."""
    texto_novo = _texto_do_conhecimento(novo)
    p_novo = str(novo.get("p") or "").strip()
    r_novo = str(novo.get("r") or "").strip()
    for fato in fatos_existentes or []:
        if not isinstance(fato, dict):
            continue
        if (str(fato.get("p") or "").strip() == p_novo and p_novo
                and str(fato.get("r") or "").strip() == r_novo and r_novo):
            return True
        if _similaridade(texto_novo, _texto_do_conhecimento(fato)) >= LIMIAR_DUPLICADO:
            return True
    return False


def registrar_fato(b2_get, b2_put, fato):
    """Grava um fato em ``memoria/fatos.json`` no B2.

    Devolve "salvo" | "duplicado" | "erro". Nunca apaga fatos
    antigos: só acrescenta no final (máx. 500, os mais recentes
    ficam).

    "erro" quando a memória atual não pôde ser lida (B2 fora ou
    JSON corrompido), quando a gravação falhou ou quando o fato é
    inválido: gravar por cima sem saber o que já existe poderia
    apagar a memória inteira. O bot vivo NÃO pode tratar "erro"
    como "já existe" — é "não consegui acessar a memória agora,
    tente de novo". "duplicado" é só quando o fato já está lá.
    """
    if not isinstance(fato, dict):
        return "erro"
    if not str(fato.get("p") or "").strip() or not str(fato.get("r") or "").strip():
        return "erro"
    try:
        bruto = b2_get(CHAVE_FATOS)
    except FileNotFoundError:
        fatos = []  # memória nunca escrita: primeiro fato
    except Exception:
        return "erro"
    else:
        if bruto is None:
            # "Não sei" não é "vazio": gravar por cima sem saber o
            # que já existe apagaria a memória inteira (o bug
            # fail-open do SALVAR). O adaptador do bot levanta
            # exceção em erro e FileNotFoundError quando ausente;
            # None aqui é leitura sem resposta — fail-closed.
            return "erro"
        try:
            if isinstance(bruto, bytes):
                bruto = bruto.decode("utf-8")
            dados = json.loads(bruto)
            fatos = list(dados or []) if isinstance(dados, list) else []
        except Exception:
            return "erro"
    if _eh_duplicado_fato(fato, fatos):
        return "duplicado"
    try:
        if not _gravar_json_b2(b2_put, CHAVE_FATOS,
                               (fatos + [dict(fato)])[-MAX_FATOS:]):
            return "erro"  # gravação não confirmada: nada salvo
        return "salvo"
    except Exception:
        return "erro"


# ---------------------------------------------------------------------------
# Autoteste (python agentes/zeus_curiosidade.py — sem rede, sem B2 real)
# ---------------------------------------------------------------------------

def _autoteste():
    """Autoteste offline com mocks. Devolve 0 (ok) ou 1 (falha)."""
    falhas = []

    def _check(nome, condicao, detalhe=""):
        print("[%s] %s%s" % ("OK  " if condicao else "FALHOU", nome,
                             (" — " + detalhe) if detalhe else ""))
        if not condicao:
            falhas.append(nome)

    perfil = {"nome": "Danilo", "projetos": ["bot de trading de Bitcoin"],
              "preferencias": ["respostas curtas"], "objetivos": [], "notas": []}
    conversas = [
        {"role": "user", "content": "O que é o halving do Bitcoin?"},
        {"role": "assistant", "content": "Não sei te dizer com certeza."},
        {"role": "user", "content": "Me explica como funciona o stop loss no trading?"},
    ]
    fatos = [{"p": "o usuário prefere respostas curtas",
              "r": "responder de forma curta e direta", "ts": "2026-12-01"}]

    temas = escolher_temas(perfil, conversas, fatos)
    _check("escolher_temas devolve até 3 temas", 0 < len(temas) <= 3, str(temas))
    motivos = [t["motivo"] for t in temas]
    _check("prioridade primeiro: 2 trade + 1 estudo",
           motivos == ["prioridade_trade", "prioridade_trade",
                       "prioridade_estudo"], str(motivos))
    _check("tema principal é Binance (âncora, 1º tema do dia)",
           temas[0]["tema"] == TOPICOS_PRIORITARIOS_TRADE[0], str(temas))

    _check("limite diário: 3 já criados -> sem temas",
           escolher_temas(perfil, conversas, fatos, criados_hoje=3) == [])
    _check("limite diário: 2 já criados -> só 1 tema (trade)",
           [t["motivo"] for t in escolher_temas(
               perfil, conversas, fatos, criados_hoje=2)]
           == ["prioridade_trade"])

    # Sem tópicos prioritários disponíveis, volta a ordem antiga:
    # perfil, lacuna, conversa, rotativo.
    sem_prioridade = escolher_temas(perfil, conversas, fatos,
                                    temas_ja_pendentes=list(TOPICOS_PRIORITARIOS))
    motivos_sp = [t["motivo"] for t in sem_prioridade]
    _check("sem prioridade: perfil vem antes da lacuna",
           motivos_sp[0] == "perfil", str(motivos_sp))
    _check("sem prioridade: lacuna detectada",
           "lacuna" in motivos_sp, str(motivos_sp))
    _check("preferência já virada em fato não vira tema",
           all("respostas curtas" not in t["tema"] for t in sem_prioridade))

    _check("fallback rotativo sem sinal",
           escolher_temas({}, [], [], dia_semana=0,
                          temas_ja_pendentes=list(TOPICOS_PRIORITARIOS)
                          )[0]["motivo"] == "rotativo")

    # Tema prioritário pendente não é reestudado; o próximo da
    # rotação ocupa a vaga (ainda 3 temas, sem repetir o pendente).
    primeiro_trade = _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE,
                                     date.today())[0]
    temas_sem_pendente = escolher_temas(
        perfil, conversas, fatos, temas_ja_pendentes=[primeiro_trade])
    _check("tema prioritário pendente não é reestudado",
           all(t["tema"] != primeiro_trade for t in temas_sem_pendente)
           and len(temas_sem_pendente) == 3,
           str(temas_sem_pendente))

    # Tema prioritário já virado em fato não volta.
    fatos_com_trade = list(fatos) + [{
        "p": primeiro_trade,
        "r": "conteúdo já aprendido sobre o tema",
        "ts": "2026-12-06",
    }]
    _check("tema prioritário já virado em fato não volta",
           all(t["tema"] != primeiro_trade
               for t in escolher_temas(perfil, conversas, fatos_com_trade)),
           primeiro_trade)

    # Rotação: mesma data, mesma ordem; outro dia, outro começo.
    _check("rotação determinística por data",
           _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, date(2026, 12, 7))
           == _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, date(2026, 12, 7)))
    _check("rotação muda o ponto de partida no dia seguinte",
           _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, date(2026, 12, 7))[0]
           != _ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE, date(2026, 12, 8))[0])
    _check("rotação é permutação (não perde nem duplica temas)",
           sorted(_ordem_rotativa(TOPICOS_PRIORITARIOS_TRADE,
                                  date(2026, 12, 7)))
           == sorted(TOPICOS_PRIORITARIOS_TRADE))

    cand = novo_candidato("halving do Bitcoin", "O que é o halving?",
                          "O halving reduz a recompensa pela metade.",
                          "especialista+revisor", motivo="lacuna")
    _check("ID no formato AP-AAAAMMDD-HHMMSS-XXXX",
           re.fullmatch(r"AP-\d{8}-\d{6}-[0-9A-F]{4}", cand["id"]) is not None,
           cand["id"])
    _check("candidato nasce pendente", cand["status"] == "pendente")

    _check("sensível: senha bloqueada", contem_sensivel("minha senha é 1234"))
    _check("sensível: CPF bloqueado", contem_sensivel("meu CPF é 123.456.789-00"))
    _check("sensível: cartão bloqueado",
           contem_sensivel("cartão de crédito 4111 1111 1111 1111"))
    _check("sensível: texto normal passa",
           not contem_sensivel("O halving reduz a recompensa pela metade."))

    msg = candidato_para_telegram(cand)
    _check("telegram traz SALVAR <id>",
           ("SALVAR %s" % cand["id"]) in msg)
    _check("telegram traz DESCARTAR <id>",
           ("DESCARTAR %s" % cand["id"]) in msg)
    _check("telegram menciona os botoes",
           "✅ Salvar" in msg and "❌ Descartar" in msg)

    # Botões inline Salvar/Descartar (mesmo padrão do Sim/Não da proposta).
    teclado = teclado_curiosidade(cand["id"])
    _check("teclado tem Salvar e Descartar",
           isinstance(teclado, dict)
           and [b["callback_data"] for b in teclado["inline_keyboard"][0]]
           == ["salvar:%s" % cand["id"], "descartar:%s" % cand["id"]])
    _check("callback_data cabe em 64 bytes",
           all(len(b["callback_data"].encode("utf-8")) <= CALLBACK_MAX_BYTES
               for linha in teclado["inline_keyboard"] for b in linha))
    _check("callback salvar decodifica",
           interpretar_callback_curiosidade("salvar:%s" % cand["id"])
           == ("SALVAR", cand["id"]))
    _check("callback descartar decodifica",
           interpretar_callback_curiosidade("descartar:%s" % cand["id"])
           == ("DESCARTAR", cand["id"]))
    _check("callback estranho -> (None, None)",
           interpretar_callback_curiosidade("confirmar:%s" % cand["id"])
           == (None, None)
           and interpretar_callback_curiosidade("salvar:") == (None, None)
           and interpretar_callback_curiosidade("salvar:ID-INVALIDO") == (None, None)
           and interpretar_callback_curiosidade(None) == (None, None))
    _check("teclado com id invalido -> None",
           teclado_curiosidade("") is None
           and teclado_curiosidade("AP-" + "X" * 60) is None)
    _teclado_varios = teclado_pendentes_curiosidade(
        [cand, {"id": "AP-20261206-070013-CD34"}])
    _check("teclado de varios pendentes tem uma linha por id",
           isinstance(_teclado_varios, dict)
           and len(_teclado_varios["inline_keyboard"]) == 2
           and _teclado_varios["inline_keyboard"][1][0]["callback_data"]
           == "salvar:AP-20261206-070013-CD34")
    _check("teclado vazio -> None",
           teclado_pendentes_curiosidade([]) is None
           and teclado_pendentes_curiosidade([{"id": ""}]) is None)
    _check("teclado de varios respeita o limite de linhas",
           len(teclado_pendentes_curiosidade(
               [{"id": "AP-20261206-0700%02d-AB12" % i} for i in range(15)],
               max_pendentes=3)["inline_keyboard"]) == 3)

    _check("resumo vazio sem pendentes", pendentes_para_resumo([]) == "")
    resumo = pendentes_para_resumo([cand])
    _check("resumo lista o pendente",
           "SALVAR %s" % cand["id"] in resumo, resumo)

    # B2 falso (em memória). Segue o contrato estrito do adaptador
    # do bot (_assistente_b2_get_estrito): ausente levanta
    # FileNotFoundError, erro levanta, ok devolve bytes.
    b2 = {}

    def b2_get(chave):
        if chave not in b2:
            raise FileNotFoundError(chave)
        return b2.get(chave)

    def b2_put(chave, dados):
        b2[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")
        return True

    _check("carregar_pendentes sem B2 -> []", carregar_pendentes(b2_get) == [])
    _check("adicionar_pendente salva", adicionar_pendente(b2_get, b2_put, cand))
    _check("pendente carregado de volta",
           len(carregar_pendentes(b2_get)) == 1)
    _check("candidato NÃO está em fatos.json sem autorização",
           CHAVE_FATOS not in b2)

    fato = fato_de_candidato(cand)
    _check("fato tem formato p/r/ts/topico/fonte_llm",
           set(fato) == {"p", "r", "ts", "topico", "fonte_llm"} and fato["p"]
           and fato["r"], str(fato))
    _check("registrar_fato salva", registrar_fato(b2_get, b2_put, fato) == "salvo")
    _check("registrar_fato duplicado recusa",
           registrar_fato(b2_get, b2_put, fato) == "duplicado")
    _check("fato salvo sem apagar o anterior",
           len(json.loads(b2[CHAVE_FATOS])) == 1)
    resolvido = resolver_pendente(b2_get, b2_put, cand["id"])
    _check("resolver_pendente devolve o candidato",
           resolvido is not None and resolvido["id"] == cand["id"])
    _check("resolver_pendente remove da lista",
           carregar_pendentes(b2_get) == [])
    _check("resolver_pendente inexistente -> None",
           resolver_pendente(b2_get, b2_put, "AP-00000000-000000-FFFF") is None)

    # B2 corrompido não quebra nada.
    def b2_get_ruim(chave):
        return b"{isto nao e json"

    def b2_get_quebrado(chave):
        raise RuntimeError("B2 fora do ar")

    _check("B2 corrompido -> []", carregar_pendentes(b2_get_ruim) == [])
    _check("registrar_fato com B2 fora -> erro",
           registrar_fato(b2_get_quebrado, b2_put, fato) == "erro")
    _check("registrar_fato com B2 fora nao apaga a memoria",
           len(json.loads(b2[CHAVE_FATOS])) == 1)
    _check("registrar_fato com JSON corrompido -> erro",
           registrar_fato(b2_get_ruim, b2_put, fato) == "erro")

    # Fix SALVAR (§8): erro distinguido de ausente; put verificado.
    def b2_get_fnf(chave):
        raise FileNotFoundError(chave)

    def b2_get_none(chave):
        return None  # adaptador que não distingue: "não sei" vira None

    def b2_put_falso(chave, dados):
        return False  # adaptador do bot: falha sem levantar

    def _put_levanta(chave, dados):
        raise ConnectionError("put falhou")

    _fatos3 = [{"p": "p1", "r": "r1"}, {"p": "p2", "r": "r2"},
               {"p": "p3", "r": "r3"}]
    b2_fatos = {CHAVE_FATOS: json.dumps(_fatos3).encode("utf-8")}

    def b2_get_3fatos(chave):
        return b2_fatos.get(chave)

    _check("registrar_fato com leitura None -> 'erro' (fail-closed, C1)",
           registrar_fato(b2_get_none, b2_put, fato) == "erro")
    _check("registrar_fato com leitura None nao apaga os 3 fatos",
           json.loads(b2_fatos[CHAVE_FATOS]) == _fatos3)
    _check("registrar_fato com fatos ausentes (FileNotFoundError) salva o 1o",
           registrar_fato(b2_get_fnf, b2_put, fato) == "salvo")
    _check("registrar_fato com put False -> 'erro' (nada salvo)",
           registrar_fato(b2_get_3fatos, b2_put_falso, fato) == "erro")
    _check("registrar_fato com put False nao apaga os 3 fatos",
           json.loads(b2_fatos[CHAVE_FATOS]) == _fatos3)

    b2_pend = {CHAVE_PENDENTES: json.dumps([dict(cand)]).encode("utf-8")}

    def b2_get_pend(chave):
        return b2_pend.get(chave)

    def b2_put_pend(chave, dados):
        b2_pend[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")
        return True

    _check("resolver_pendente com put False -> None e pendente mantido",
           resolver_pendente(b2_get_pend, b2_put_falso, cand["id"]) is None
           and len(carregar_pendentes(b2_get_pend)) == 1)
    _check("resolver_pendente com put que levanta -> None e pendente mantido",
           resolver_pendente(b2_get_pend, _put_levanta, cand["id"]) is None
           and len(carregar_pendentes(b2_get_pend)) == 1)
    try:
        resolver_pendente(b2_get_quebrado, b2_put_pend, cand["id"])
        _levantou_erro_leitura = False
    except ErroLeituraB2:
        _levantou_erro_leitura = True
    _check("resolver_pendente com B2 fora -> levanta ErroLeituraB2",
           _levantou_erro_leitura)
    try:
        resolver_pendente(b2_get_ruim, b2_put_pend, cand["id"])
        _levantou_corrompido = False
    except ErroLeituraB2:
        _levantou_corrompido = True
    _check("resolver_pendente com JSON corrompido -> levanta ErroLeituraB2",
           _levantou_corrompido)
    _check("carregar_pendentes com B2 fora -> [] (tolerante, resumo)",
           carregar_pendentes(b2_get_quebrado) == [])
    _check("adicionar_pendente com B2 fora -> False (nao sobrescreve)",
           not adicionar_pendente(b2_get_quebrado, b2_put_pend, cand))
    _check("adicionar_pendente com B2 ausente (None, rotina) salva o 1o",
           adicionar_pendente(b2_get_none, b2_put_pend, cand))

    # Fix escrita pendentes (run #6): surrogate solitário de LLM não
    # pode mais derrubar a escrita; o motivo da falha é distinguido.
    cand_surr = novo_candidato(
        "Ordens no trading de cripto", "O que é uma ordem limite?",
        "Uma ordem limite só executa no preço definido \ud83d.",
        "especialista+revisor", motivo="prioridade_trade")
    b2_surr = {}

    def b2_get_surr(chave):
        if chave not in b2_surr:
            raise FileNotFoundError(chave)
        return b2_surr.get(chave)

    def b2_put_surr(chave, dados):
        b2_surr[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")
        return True

    _check("candidato com surrogate solitário salva (não derruba a escrita)",
           adicionar_pendente(b2_get_surr, b2_put_surr, cand_surr))
    _gravado_surr = json.loads(b2_surr[CHAVE_PENDENTES].decode("utf-8"))
    _check("bytes gravados são UTF-8 válido e o surrogate virou U+FFFD",
           len(_gravado_surr) == 1
           and "\ufffd" in _gravado_surr[0]["conhecimento"]
           and "\ud83d" not in _gravado_surr[0]["conhecimento"])
    _check("detalhado: duplicado devolve (True, 'já existe')",
           adicionar_pendente_detalhado(b2_get_surr, b2_put_surr, cand_surr)
           == (True, "já existe"))
    _check("detalhado: candidato sem id devolve motivo distinguido",
           adicionar_pendente_detalhado(b2_get_surr, b2_put_surr, {"tema": "x"})
           == (False, "candidato inválido (sem id)"))
    _check("detalhado: B2 fora devolve 'leitura falhou' (não sobrescreve)",
           adicionar_pendente_detalhado(
               b2_get_quebrado, b2_put_surr, cand_surr)[0] is False
           and adicionar_pendente_detalhado(
               b2_get_quebrado, b2_put_surr, cand_surr)[1].startswith(
                   "leitura falhou"))
    _ok_403, _mot_403 = adicionar_pendente_detalhado(
        b2_get_surr, _put_levanta, novo_candidato(
            "Alavancagem no trading de cripto", "O que é alavancagem?",
            "Multiplica exposição e risco.", "especialista+revisor"))
    _check("detalhado: put que levanta devolve 'gravação falhou: ...'",
           _ok_403 is False and _mot_403.startswith("gravação falhou: ")
           and "put falhou" in _mot_403)
    _ok_falso, _mot_falso = adicionar_pendente_detalhado(
        b2_get_surr, b2_put_falso, novo_candidato(
            "Métodos de estudo", "Como revisar?", "Revisão espaçada.",
            "especialista+revisor"))
    _check("detalhado: put False devolve 'gravação não confirmada'",
           _ok_falso is False
           and _mot_falso == "gravação não confirmada pelo B2")
    # Lista existente já envenenada (surrogate num item antigo): a
    # escrita reserializa a lista inteira e também não pode falhar.
    b2_velho = {CHAVE_PENDENTES: json.dumps(
        [{"id": "AP-20261207-000000-AAAA", "tema": "antigo",
          "conhecimento": "texto com surrogate \ud83d no meio."}],
        ensure_ascii=True).encode("utf-8")}

    def b2_get_velho(chave):
        return b2_velho.get(chave)

    def b2_put_velho(chave, dados):
        b2_velho[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")
        return True

    _check("lista existente com surrogate salva o novo candidato",
           adicionar_pendente(b2_get_velho, b2_put_velho, cand_surr)
           and len(carregar_pendentes(b2_get_velho)) == 2)
    # registrar_fato compartilha _gravar_json_b2: fato com surrogate
    # também não pode derrubar a escrita de fatos.json.
    _check("registrar_fato com surrogate salva",
           registrar_fato(b2_get, b2_put, {
               "p": "o que é stop?", "r": "ordem \ud83d de saída."})
           == "salvo")

    print()
    if falhas:
        print("RESULTADO: %d teste(s) falharam: %s" % (len(falhas), ", ".join(falhas)))
        return 1
    print("RESULTADO: todos os testes passaram.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_autoteste())
