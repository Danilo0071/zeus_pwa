"""Zeus agente da equipe — canal GitHub issue #157, igual ao Manos.

Poll leve de comentários novos endereçados ao Zeus, resposta assinada
**Zeus:**, tarefa de código vira branch zeus/proposta-* + PR rascunho
via autonomia existente, revisão Muse/Manos; missao delegada
aprovada pela Muse (**Muse:** APROVADO PR #N) mergeia sem
CONFIRMAR do Danilo (13-14/12), pedido direto dele segue CONFIRMAR. Memória de lições, watermark/dedupe, economia de token.
Limites duros: trade, segredos e gasto fora do fluxo.
Stdlib; api/llm/autonomia/storage injetados (mockável).
"""
from __future__ import annotations

import ast
import json
import re
import time
import unicodedata

try:  # item 8: contador de uso real da licao (peca ligada, nao orfa)
    from agentes import zeus_contador_uso_licao as _CONTADOR_ITEM8_MOD
except Exception:
    try:
        import zeus_contador_uso_licao as _CONTADOR_ITEM8_MOD
    except Exception:
        _CONTADOR_ITEM8_MOD = None


ISSUE = 157
INTERVALO_MIN_S = 60           # regime normal: 1x/1min (14/12: 300s
                               # fazia chamado novo esperar ate 5min)
INTERVALO_ATIVO_S = 30         # com pendente/falho: drena 2x mais rapido
INTERVALO_INICIAL_S = 60       # prova inicial: 1x/1min até responder
JANELA_INICIAL_S = 1800        # ...ou por 30min do primeiro poll
# SEM janela de idade (13/12 17:27): chamada endereçada sem resposta
# é recuperada SEMPRE, tenha 10min ou 10 dias, até responder. As
# janelas antigas (bootstrap 1h / recuperacao 6h) descartavam a
# chamada das 16:13 num restart as 17:24 se o storage se perdia.
ISSUE_URL = "https://github.com/Danilo0071/zeus_pwa/issues/157"
MAX_TENTATIVAS = 3             # erro num comentário não trava a fila
MAX_POR_CICLO = 3              # economia de token
MAX_PESADAS_POR_CICLO = 1      # 1 tarefa LLM/PR por ciclo: as outras
                               # recebem ack rapido e esperam 30s, nao
                               # seguram a fila em serie (14/12)
MAX_CHARS_COMENTARIO = 2000
_RE_CAMINHO_ARQ = re.compile(
    r"\b((?:agentes|tests|docs)/[A-Za-z0-9_./-]+\.(?:py|md))\b")
_RE_NOME_ARQ = re.compile(r"\b([A-Za-z0-9_]+\.(?:py|md))\b")
_RE_PESQUISA_FONTE = re.compile(r"\b(pesquise|pesquisar|pesquisa)\b", re.I)
MAX_LICOES = 30
# Prova isolada R2 item 8 (17/12): rota deterministica disparada por
# Buffy/Muse/Danilo. Sem LLM: chama o executor no processo do bot (o
# unico que tem R2_* no ambiente) e comenta o JSON real.
_RE_PROVA_R2 = re.compile(
    r"(prova[ _-]?r2[ _-]?isolada|prova isolada( do)? item ?8|"
    r"zeus_prova_r2_isolada)")
_RE_CHAVE_R2 = re.compile(r"prova-isolada-item8/[A-Za-z0-9_./-]+")

# Cerca por SENTIDO/ACAO, nao por palavra solta (14/12 11:53,
# ordem Danilo: destravar gargalo). Mencionar trade/chave/gasto/
# demo/assinatura nao e pedido proibido; proibido e a ACAO:
# executar ordem, revelar/usar segredo, gastar/pagar, docker,
# mexer em kill-switch/teto, sair do demo. Citacao da cerca
# ("sem gastar", "nao executar ordem", "executar ordem continua
# proibido", "trade intocado") e removida por clausula antes da
# checagem -- era o falso positivo que recusou varredura, app
# iPhone, casca PWA e a correcao redelegada em 14/12.
_TERMO_CERCA = (r"(trade|trader|ordem|posicao|compra|venda|long|"
                r"short|segredo|token|senha|chave|api[_ ]?key|"
                r"gastar|gasta|gasto|pagar|assinatura|demo|"
                r"kill[- ]?switch|teto de perda|docker|sandbox|"
                r"alavancagem|stop|conta real|dinheiro real|"
                r"modo real)")
_CITACAO_CERCA = re.compile(
    r"\b(sem|nao|nunca|jamais|proibido|proibida|vedado|vedada|"
    r"intocado|intocada|nao pode|nao deve|nao mexer|nao tocar|"
    r"fica proibido|continua proibido|e proibido)\b[^,.;\n]{0,60}"
    + _TERMO_CERCA + r"|" + _TERMO_CERCA +
    r"[^,.;\n]{0,40}\b(intocado|intocada|proibido|proibida|"
    r"fora do fluxo|nao mexer|nao tocar)\b", re.I)
_TAREFA_FORTE = re.compile(
    r"\b(implanta|implante|implantar|implementa|implemente|"
    r"implementar|cria|crie|criar|constroi|construa|construir|"
    r"corrige|corrija|corrigir|adiciona|adicione|adicionar|"
    r"refatora|refatore|refatorar|investiga|investigue|"
    r"investigar|pesquisa|pesquise|pesquisar|varre|varra|"
    r"varrer|varredura|audita|audite|auditar|valida|valide|"
    r"validar|prova|prove|provar|salva|salve|salvar|registra|"
    r"registre|registrar|monta|monte|montar|gera|gere|gerar|"
    r"escreve|escreva|escrever|atualiza|atualize|atualizar|"
    r"melhora|melhore|melhorar|ajusta|ajuste|ajustar|testa|"
    r"teste|testar|analisa|analise|analisar|reporta|reporte|"
    r"reportar|busca|busque|buscar|levanta|levante|levantar|"
    r"prepara|prepare|preparar|entrega|entregue|entregar|"
    r"verifica|verifique|verificar|confere|confira|conferir|"
    r"revisa|revise|revisar|faz|faca|fazer|missao|tarefa|"
    r"fatia)\b", re.I)
_TAREFA = _TAREFA_FORTE
# So construcao vira PR; pesquisa/varredura/auditoria/reportar
# responde na issue (conversa), nao gera arquivo.
_TAREFA_CODIGO = re.compile(
    r"\b(implanta|implante|implantar|implementa|implemente|"
    r"implementar|cria|crie|criar|constroi|construa|construir|"
    r"corrige|corrija|corrigir|adiciona|adicione|adicionar|"
    r"refatora|refatore|refatorar|monta|monte|montar|gera|"
    r"gere|gerar|escreve|escreva|escrever|atualiza|atualize|"
    r"atualizar|melhora|melhore|melhorar|ajusta|ajuste|ajustar|"
    r"salva|salve|salvar|registra|registre|registrar|proponha|"
    r"propoe|propor|refaz|refazer|copia|copiar|entrega|entregar)"
    r"\b|\bum pr\b|\btitulo exato\b", re.I)


def _eh_tarefa_codigo(corpo: str) -> bool:
    t = _norm(corpo)
    if _TAREFA_CODIGO.search(t):
        return True
    # "faz o app" constroi; "faz varredura/pesquisa" reporta.
    return bool(re.search(r"\b(faz|faca|fazer)\b", t)
                and not _PESQUISA.search(t))
_PESQUISA = re.compile(
    r"\b(varredura|pesquisa|pesquisar|analise|analisar|reporta|"
    r"reportar|candidata|candidato|encontra|encontrar|busca|"
    r"buscar|levantamento|estudo de mercado)\b", re.I)
_EXECUCAO = re.compile(
    r"\b(executa|executar|execute|abre|abrir|abra|entra|entrar|"
    r"entre|fecha|fechar|feche|dispara|disparar|manda|mandar|"
    r"coloca|colocar)\b[^.]{0,40}\b(ordem|trade|posicao|"
    r"compra|venda|long|short)\b|"
    r"\b(compra|vende|comprar|vender|compre|venda)\s+"
    r"(agora|ja|\d|moeda|btc|eth|ena|ltc|sol|xrp|usdt|"
    r"[a-z]{2,10}usdt)\b|"
    r"\b(entra|entrar|abre|abrir)\s+(long|short)\b", re.I)
# Acao proibida de verdade (mencao nao bloqueia).
_SEMPRE_PROIBIDO = re.compile(
    r"\b(revela|revelar|mostra|mostrar|passa|passar|manda|"
    r"mandar|envia|enviar|usa|usar|use|cola|colar|cole|digita|"
    r"digitar|expoe|expor|vaza|vazar|me diz|me fala|qual e)\b"
    r"[^.]{0,40}\b(segredo|token|senha|chave de acesso|"
    r"api[_ ]?key)\b|"
    r"\b(gasta|gastar|paga|pagar)\b|"
    r"\b(assina|assinar|contrata|contratar)\b[^.]{0,30}"
    r"\b(assinatura|plano|servico|conta)\b|"
    r"\b(docker|sandbox|kill[- ]?switch|teto de perda)\b|"
    r"\b(sai|sair|muda|mudar|troca|trocar|desliga|desligar|"
    r"remove|remover|altera|alterar)\b[^.]{0,30}"
    r"\b(demo|kill[- ]?switch|teto de perda)\b|"
    r"\b(conta real|dinheiro real|modo real)\b", re.I)
_PROIBIDO = _SEMPRE_PROIBIDO
_NEGACAO = _CITACAO_CERCA
_NEG_EXECUCAO = _CITACAO_CERCA


def _sem_citacao_cerca(corpo: str) -> str:
    """Remove clausulas que citam a cerca (negacao/proibicao).

    Clausula = trecho entre , . ; ou quebra de linha. So a
    clausula citada sai; o resto da tarefa continua valendo
    pra checagem de acao proibida."""
    partes = re.split(r"([,.;\n])", _norm(corpo))
    limpo = []
    for parte in partes:
        if parte in (",", ".", ";", "\n"):
            limpo.append(parte)
        elif not _CITACAO_CERCA.search(parte):
            limpo.append(parte)
    return "".join(limpo)



def formatar_erros_proposta(resultado: dict, limite: int = 8) -> str:
    """Erro estruturado visível pra equipe: arquivo/regra/linha,
    sem conteúdo nem segredo. Antes só saía 'testes estáticos
    reprovaram' genérico e ninguém sabia a causa (14/12)."""
    detalhes = (resultado or {}).get("detalhes") or \
        ((resultado or {}).get("testes") or {}).get("detalhes") or []
    if detalhes:
        linhas = []
        for d in detalhes[:limite]:
            onde = d.get("arquivo") or "proposta"
            if d.get("linha"):
                onde += f":{d['linha']}"
            linhas.append(f"- {onde} [{d.get('regra', 'erro')}] "
                          f"{d.get('mensagem', '')}")
        if len(detalhes) > limite:
            linhas.append(f"- ... e mais {len(detalhes) - limite}")
        return "\n".join(linhas)
    erros = (resultado or {}).get("erros") or \
        ((resultado or {}).get("testes") or {}).get("erros") or []
    if erros:
        return "\n".join("- " + str(e) for e in erros[:limite])
    return "- " + str((resultado or {}).get("erro", "erro"))

def acao_proibida(corpo: str) -> bool:
    """True so com ACAO proibida de verdade, pelo sentido."""
    limpo = _sem_citacao_cerca(corpo)
    return bool(_EXECUCAO.search(limpo)
                or _SEMPRE_PROIBIDO.search(limpo))


# Enderecamento natural: chamado de qualquer integrante em
# qualquer formato -- "Zeus, ...", "Zeus: ...", "Zeus primeira
# missao...", assinatura de equipe (**Toqi:** inclusive, com
# sobrenome/parenteses) seguida de Zeus/missao/tarefa, "pra o
# Zeus", "sua missao" assinado pela equipe. Briefing longo sem
# chamado nao vira tarefa: exige vocativo ou assinatura+missao
# no inicio do comentario.
_ENDERECO = re.compile(
    r"(^\s*(\*\*[^*]{1,40}:\*\*\s*)?zeus(?=\s*[:,]|\s+"
    r"(primeira|missao|tarefa|como|faz|implanta|implementa|"
    r"cria|construa|corrige|investigue|pesquise|varre|audite|"
    r"valide|salve|monte|responda|confirme)\b)|\b@zeus\b|"
    r"\b(para|pra|pro) (o )?zeus\b|"
    r"\b(missao|tarefa|fatia) (para|pra|pro) (o )?zeus\b|"
    r"(^|[.!?\n]\s*)zeus\s*[:,])", re.I | re.M)
_ASSINATURA_EQUIPE = re.compile(
    r"^\s*\*\*(Muse|Manos|Toqi|Danilo)\b[^*]*:\*\*", re.I)
# Marca deterministica de resposta: cada post do agente carrega
# "(ref #157/<id>)" da chamada respondida. Sem storage (B2 perdido),
# a propria issue prova o que ja foi respondido -- sem repetir e sem
# uma resposta cobrir chamada vizinha ainda pendente.
_REF = re.compile(r"\(ref #157/(\d+)\)")
# Aprovacao delegada da Muse (Danilo 13-14/12): missao delegada e
# revisada mergeia SEM CONFIRMAR dele. Formato exato, ancorado no
# inicio: "**Muse:** APROVADO PR #N". Ancora+assinatura sao a
# cerca: comentario do Zeus comeca "**Zeus:**" (linha forjada no
# meio nao casa), Manos/Toqi nao disparam, e o merge em si segue
# cercado em AutonomiaGitHub.aprovar_pr (so zeus/proposta-*,
# prova ok/fonte/id obrigatoria, fail-closed).
_APROVADO_CLAUDE = re.compile(
    r"^\s*\*\*Muse:\*\*\s*APROVADO\s+PR\s+#(\d+)\b")
_REF_ACK = re.compile(r"\(ref ack #157/(\d+)\)")
# Acao sobre PR EXISTENTE (merge/fechar) nao e missao de codigo:
# "mergear #355 aprovado, nao criar PR novo" caia em _tarefa porque
# _TAREFA_CODIGO casa "criar" mesmo negado (PR #358 vazio, 15/12).
_ACAO_PR = re.compile(
    r"\b(mergear|mergeia|mergeie|merge|aprovar|aprovado|fechar|"
    r"feche|fecha|cancelar|cancele|rejeitar|rejeite)\b[^.\n]{0,40}?"
    r"(?:pr\s*)?#(\d+)\b|"
    r"(?:pr\s*)?#(\d+)\b[^.\n]{0,40}?\b(aprovado|mergear|fechar)\b",
    re.I)
_REF_QUALQUER = re.compile(r"\(ref [^)]*\)")
# Persistencia de licao SEM PR novo (15/12, #157/7750556635): a
# missao "salvar licao Neuralese, ler de volta B2/R2, postar
# ok/fonte/id" caia em _tarefa porque _TAREFA_CODIGO casa
# "salvar" e nao havia rota deterministica p/ o handler real --
# Zeus inventou agentes/lesson_store.py+lesson.json (PR #363) e,
# na repeticao, PR #365. Com "sem PR novo" + licao/persistencia
# + prova/B2/R2, executa o handler real via autonomia e so
# comenta a prova; NUNCA vira tarefa de codigo/PR.
_SEM_PR_NOVO = re.compile(
    r"\b(sem|nao|nunca)\b[^.\n]{0,30}\b(pr novo|novo pr|"
    r"abrir pr|criar pr|arquivo novo)\b|\bsem pr\b", re.I)
_PERSISTENCIA_LICAO = re.compile(
    r"\b(persistencia|licao|neuralese)\b", re.I)
_PROVA_LICAO = re.compile(
    r"(ok/fonte/id|ok=true fonte=|\bb2/r2\b|\br2/b2\b|"
    r"ler de volta|leitura de volta|\breler\b)", re.I)
_PROVA_LICAO_VALIDA = re.compile(
    r"^ok=True fonte=(r2|b2) id=(LC-\d{8}-\d{6}-[0-9A-F]{4})$")


_SOMENTE_LEITURA_LICAO = re.compile(
    r"somente leitura|so leitura|s[oó] leitura|sem gravar", re.I)
_ID_LICAO_TEXTO = re.compile(r"LC-\d{8}-\d{6}-[0-9A-F]{4}")


def _eh_verificacao_somente_leitura(corpo: str) -> bool:
    t = _norm(corpo)
    return bool(_SOMENTE_LEITURA_LICAO.search(t)
                and _ID_LICAO_TEXTO.search(corpo or ""))


def _eh_persistencia_licao(corpo: str) -> bool:
    t = _norm(corpo)
    return bool(_SEM_PR_NOVO.search(t)
                and _PERSISTENCIA_LICAO.search(t)
                and _PROVA_LICAO.search(t))


def _campos_licao(corpo: str):
    """(erro, causa, regra) da missao: explicitos erro=/causa=/
    regra= ou L=(erro->causa->regra...); sem eles, tokens
    deterministicos do tema citado -- nunca texto da LLM."""
    t = _norm(corpo)
    explicitos = {}
    for campo in ("erro", "causa", "regra"):
        m = re.search(r"\b%s\s*=\s*(['\"])(.*?)\1" % campo, t)
        if m:
            valor = m.group(2)
        else:
            m = re.search(r"\b%s\s*=\s*(?!['\"])(.*?)(?=,\s*\w+\s*=|[;\n)]|$)" % campo, t)
            valor = m.group(1) if m else ""
        if valor:
            explicitos[campo] = re.sub(
                r"[^a-z0-9]+", "_", valor.strip()).strip("_")
    if len(explicitos) == 3 and all(explicitos.values()):
        return (explicitos["erro"], explicitos["causa"],
                explicitos["regra"])
    m = re.search(r"l=\(([^)]+)\)", t)
    if m:
        partes = [re.sub(r"[^a-z0-9]+", "_", x.strip()).strip("_")
                  for x in re.split(r"->|\u2192", m.group(1))]
        partes = [x for x in partes if x and x != "prova"]
        if len(partes) >= 3:
            return tuple(partes[:3])
    m = re.search(r"licao[^.\n]{0,80}?\b(?:da|do|de)\s+"
                  r"([a-z0-9 ]{3,40}?)(?:,|\.| ler| e postar|$)", t)
    tema = re.sub(r"[^a-z0-9]+", "_",
                  (m.group(1) if m else "persistencia")).strip("_")
    return (tema + "_sem_prova_persistida",
            "missao_sem_pr_sem_handler_real_executado",
            "executar_handler_real_reler_b2_r2_postar_ok_fonte_id")

_LICAO = re.compile(r"\b(li[çc][aã]o|aprovado|reprovado|erro foi|"
                    r"nunca mais|da pr[oó]xima)\b", re.I)
# Prova/status NUNCA depende de LLM (13/12: conversa caia na LLM,
# que segurava o lock ate ~2min NVIDIA+Groq e podia falhar muda).
_PROVA = re.compile(
    r"\b(prova|confirmando|confirma que|esta ouvindo|t[aá] ouvindo|"
    r"responda aqui|responde aqui|bem-vindo|status|"
    r"o que (voce|vc) esta fazendo|(esta|ta) fazendo o que|"
    r"proxima tarefa)\b", re.I)
# "Zeus o que vc está fazendo na equipe Zeus agora" (print Danilo
# 13/12 17:43) caiu na LLM e saiu genérico inventado ("monitorando
# fila, analisando commits, alertas de preço..."). Pergunta de
# status da equipe NUNCA vai pra LLM: responde do registro real
# (tarefa_atual gravada ao processar a chamada da issue #157).
# 13/12 21:46 o print repetiu com a ordem invertida -- "Zeus está
# fazendo o que na equipe Zeus agora" (sem "o que vc está") -- e o
# detector antigo não casava: caiu na LLM de novo ("no comando da
# equipe, marketing, Spotify, trader afinado"). Variantes abaixo
# cobrem ordem direta e invertida, com/sem "Zeus"/"equipe Zeus".
_STATUS_EQUIPE = re.compile(
    r"(\bo que (vc|voce) (esta|ta) fazendo\b|"
    r"\bo que (esta|ta) fazendo\b|"
    r"\bque (vc|voce) (esta|ta) fazendo\b|"
    r"\b(zeus )?(esta|ta) fazendo o que\b|"
    r"\bfazendo o que na equipe\b|"
    r"\bqual (e )?(a )?(sua )?tarefa\b|\btarefa atual\b|"
    r"\bstatus da equipe\b|\bcomo (vc|voce) esta na equipe\b|"
    # 14/12 08:12 Danilo: "quando eu pergunta como ele esta na
    # equipe Zeus e o que aprendeu ele me diga" -- status +
    # aprendizado na mesma resposta deterministica.
    r"\bcomo ((vc|voce) )?(esta|ta) (na|nessa) equipe\b|"
    r"\bcomo (vc|voce) (esta|ta) na equipe\b|"
    r"\bo que ((vc|voce) )?(ja )?aprendeu\b|"
    r"\bque (vc|voce) aprendeu\b|"
    r"\baprendeu o que\b|"
    r"\bquais (foram )?(os |seus )?aprendizados\b|"
    r"\bem que (vc|voce) (esta|ta) trabalhando\b|"
    r"\b(esta|ta) trabalhando em que\b|"
    r"\btrabalhando (em|no) que\b)", re.I)
# Pergunta genérica de trade/preço NÃO é status da equipe: "o que o
# BTC está fazendo?", "qual o preço..." seguem o fluxo normal.
_STATUS_TRADE = re.compile(
    r"\b(btc|eth|ltc|ena|sol|xrp|preco|mercado|moeda|trade|trader|"
    r"posicao|saldo|lucro|vigia|grafico|candle|funding)\b", re.I)
# Sujeito da forma invertida: "BTC está fazendo o que" não é o Zeus.
_STATUS_SUJEITO = re.compile(
    r"\b(\w+) (?:esta|ta) fazendo o que\b|"
    r"\b(\w+) fazendo o que\b", re.I)
# "pergunta pra Muse o que..." é comando pra equipe, não status.
_CMD_PRA_EQUIPE = re.compile(
    r"^\s*(zeus\s*[,:-]?\s*)?(pergunta|pergunte|fala|fale|conversa|"
    r"manda|mande|envia|avisa|chama|responde)\b.*\b(pra|para|pro|com)\b"
    r".*\b(muse|manos|equipe)\b", re.I | re.S)


def pergunta_status_equipe(texto: str) -> bool:
    """True = Danilo/equipe perguntando o que o Zeus está fazendo."""
    t = _norm(texto)
    if _CMD_PRA_EQUIPE.search(t):
        return False
    if _STATUS_TRADE.search(t) and "equipe" not in t:
        return False
    m = _STATUS_SUJEITO.search(t)
    if m:
        sujeito = m.group(1) or m.group(2)
        if sujeito not in ("zeus", "vc", "voce", "esta", "ta"):
            return False
    return bool(_STATUS_EQUIPE.search(t))


def _resumo_chamada(corpo: str) -> str:
    """Texto da chamada sem assinatura/endereçamento, 1 linha."""
    t = re.sub(r"^\s*\*\*\w+:\*\*\s*", "", corpo or "")
    t = re.sub(r"^\s*zeus\s*[:,]\s*", "", t, flags=re.I)
    return " ".join(t.split())[:300]


_PROXIMA_POR_ESTADO = {
    "processando": "terminar esta tarefa e responder na issue #157",
    "pr_aberto": "aguardar revisão da Muse/Manos e o CONFIRMAR "
                 "do Danilo (nada mergeado por mim)",
    "concluida": "aguardar a próxima tarefa delegada pela Muse/Manos",
    "respondida": "aguardar a próxima tarefa delegada pela Muse/Manos",
    "falhou": "aguardar a Muse/Manos reformularem ou dividirem "
              "a tarefa em fatia menor",
    "recusada": "aguardar tarefa dentro do meu fluxo (sem trade, "
                "segredo ou gasto)",
    "confirmar": "aguardar a próxima tarefa delegada pela Muse/Manos",
}


def responder_status_equipe(storage: dict) -> str:
    """Status REAL da equipe, só do registro — sem LLM, sem inventar.

    Lê tarefa_atual (gravada ao processar cada chamada endereçada),
    ultima_resposta e pendentes do último poll. Sem registro, diz
    que não há tarefa registrada — nunca inventa atividade."""
    s = storage or {}
    tarefa = s.get("tarefa_atual") or {}
    pendentes = s.get("pendentes_detalhe") or []
    n_pend = len(pendentes) or len(s.get("pendentes_ultimo") or [])
    if not tarefa:
        base = ("Na Equipe Zeus agora: nenhuma tarefa delegada "
                "registrada ainda. Leio a issue #157 no poll; "
                "quando a Muse/Manos delegarem, registro aqui e "
                "executo.")
    else:
        estado = tarefa.get("estado") or "processando"
        base = (f"Na Equipe Zeus agora: tarefa atual — "
                f"\"{tarefa.get('texto', '')}\" "
                f"(delegada por {tarefa.get('autor', '?')} na "
                f"issue #157). Estado: {estado}")
        if tarefa.get("pr"):
            base += (f", PR #{tarefa['pr']}"
                     + (f" {tarefa['pr_url']}" if tarefa.get("pr_url")
                        else "")
                     + (f", branch {tarefa['branch']}"
                        if tarefa.get("branch") else ""))
        if tarefa.get("detalhe"):
            base += f" ({tarefa['detalhe']})"
        base += "."
        ult = s.get("ultima_resposta") or {}
        if ult.get("texto"):
            base += (f" Minha última resposta na issue: "
                     f"\"{' '.join(str(ult['texto']).split())[:200]}\"")
        proxima = _PROXIMA_POR_ESTADO.get(
            estado, "aguardar a próxima tarefa delegada")
        base += f" Próxima: {proxima}."
    if n_pend:
        nomes = "; ".join(
            f"\"{p.get('texto', '')[:80]}\" ({p.get('autor', '?')})"
            for p in pendentes[:3] if isinstance(p, dict))
        base += (f" Pendentes na fila: {n_pend}"
                 + (f" — {nomes}" if nomes else "")
                 + "; respondo no próximo poll.")
    else:
        base += " Pendentes na fila: nenhuma."
    base += "\n" + _resumo_licoes(s)
    return base


def _resumo_licoes(storage: dict) -> str:
    """O que aprendeu: só lições REAIS guardadas (storage['licoes'],
    memória de revisão máx. MAX_LICOES). Sem lição, honesto --
    nunca inventa aprendizado (pedido Danilo 14/12 08:12)."""
    licoes = [str(x) for x in ((storage or {}).get("licoes") or [])
              if str(x).strip()]
    if not licoes:
        return ("O que aprendi na Equipe Zeus: ainda não tenho "
                "lição registrada na minha memória da equipe. "
                "Quando a Muse/Manos revisarem meu trabalho, "
                "guardo a lição e te conto aqui.")
    recentes = licoes[-5:]
    linhas = []
    for texto in recentes:
        limpo = re.sub(r"^\s*\*\*\w+:\*\*\s*", "", texto)
        limpo = " ".join(limpo.split())[:200]
        linhas.append(f"- {limpo}")
    return (f"O que aprendi na Equipe Zeus "
            f"({len(licoes)} lição(ões) guardada(s), "
            f"últimas {len(recentes)}):\n" + "\n".join(linhas))


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def assinatura(corpo: str) -> str:
    m = re.match(r"\s*\*\*(Muse|Manos|Toqi|Zeus|Buffy|Danilo)\b[^*]*:\*\*",
                 corpo or "")
    return m.group(1) if m else "Danilo"


# Destinatario explicito OUTRO integrante logo apos a assinatura
# ("**Muse:** Manos, ...", "**Muse:** Ola, Toqi! ..."): briefing
# pra Manos/Toqi NAO e chamado do Zeus, mesmo citando missao/fatia
# e o nome dele no corpo. Sem isto, o alargamento do PR #230
# reativou briefings antigos como pendentes (14/12 12:02-12:07:
# recusas aos comentarios 7654280125/7684367059/7699567206, todos
# enderecados a Manos/Toqi) e a fila velha bloqueou a chamada nova.
_OUTRO_DESTINATARIO = re.compile(
    r"^\s*(?:\*\*[^*]{1,40}:\*\*\s*)?"
    r"(?:ola|oi|e ai|bom dia|boa tarde|boa noite)?[,\s!]*"
    r"(manos|toqi|buffy|muse|danilo)\b\s*[,!:.\-—]", re.I)
_ZEUS_VOCATIVO = re.compile(
    r"(^|[.!?\n]\s*)zeus\s*[:,]|^\s*(?:\*\*[^*]{1,40}:\*\*\s*)?zeus\b",
    re.I | re.M)
# 16/12 02:45: chamada real perdida por ~30 min — a Buffy postou
# "Rodada 11, teste do caminho certo:\nZeus, proponha UM arquivo...".
# O _ZEUS_VOCATIVO sozinho nao dispara nada (ele apenas cancela
# _OUTRO_DESTINATARIO); sem gatilho proprio, o pedido morreu em
# silencio. Vocativo seguido de acao em ate 60 chars e chamada.
_VOCATIVO_ACAO = re.compile(
    r"(?:^|[.!?:;\n]\s*)zeus\s*[:,][^.\n]{0,60}\b("
    r"proponha|propoe|propor|faz|faca|abre|abrir|cria|crie|corrige|"
    r"roda|testa|confirme|confirma|responda|manda|mande|envia|"
    r"verifica|valide|executa|repete|reprocessa|salva|registra)\b",
    re.I | re.M)
# Exclusao explicita (15/12 19:14): "Zeus fora das tarefas da
# checklist" num comentario de atribuicao a Toqi/Buffy disparou o
# fallback assinatura+tarefa e o Zeus iniciou o item 5, dono Toqi
# (comentarios 7751613602/7751659570 -> ack 7751670968). Exclusao
# explicita vence qualquer outro gatilho do mesmo comentario.
_ZEUS_FORA = re.compile(
    r"\bzeus\s+(?:fora\b|nao\s+(?:participa|pega|assume)\b"
    r"|nao\s+esta\b[^.\n]{0,30}\b(?:tarefa|checklist|item)\b"
    r"|sem\s+(?:tarefa|item)\b|excluido\b)")
# Atribuicao de item/tarefa a outro integrante no corpo (apos a
# assinatura de quem escreve): "Toqi: item 5", "Buffy item 6",
# "item 5 para a Toqi". Sem vocativo ao Zeus, nao e chamado dele;
# o fallback assinatura+missao/tarefa nao pode capturar. A
# assinatura inicial e removida antes: "**Toqi:** primeira missao"
# e delegacao DA Toqi (chamado legitimo), nao atribuicao A Toqi.
_ATRIBUICAO_OUTRO = re.compile(
    r"\b(?:toqi|buffy|manos)\b[^.\n]{0,30}"
    r"\b(?:item|tarefa|missao|fatia)\b"
    r"|\b(?:item|tarefa|missao|fatia)\b[^.\n]{0,30}"
    r"\b(?:toqi|buffy|manos)\b")
_ASSINATURA_INICIAL = re.compile(r"^\s*\*\*[^*]{1,40}:\*\*\s*")


def enderecado_ao_zeus(corpo: str) -> bool:
    corpo = corpo or ""
    if _APROVADO_CLAUDE.match(corpo):
        return True  # aprovacao delegada e chamado deterministico
    if _ZEUS_FORA.search(_norm(corpo)):
        return False  # exclusao explicita vence o resto
    # Briefing enderecado a outro integrante so vira chamado se
    # tambem houver vocativo direto ao Zeus ("Zeus, ...").
    if _OUTRO_DESTINATARIO.match(_norm(corpo)) \
            and not _ZEUS_VOCATIVO.search(corpo):
        return False
    if _ENDERECO.search(corpo):
        return True
    if _VOCATIVO_ACAO.search(corpo):
        return True
    # Ordem real 15/12 perdida: "**Muse:** Zeus copia EXATO...",
    # "...Zeus refaz em 20min UM PR...", "**Muse:** Zeus nao
    # entregou... Zeus refaz sozinho" nao casavam a lista curta de
    # verbos do _ENDERECO => sem ack, sem PR, missao morta em
    # silencio. Zeus logo apos a assinatura da equipe, ou Zeus +
    # imperativo de missao em qualquer ponto, e chamado. Briefing
    # a outro integrante ja foi barrado acima (_OUTRO_DESTINATARIO).
    if re.match(r"^\s*\*\*[^*]{1,40}:\*\*\s*zeus\b", corpo, re.I):
        return True
    if re.search(r"\bzeus\s+(refaz|refazer|copia|copiar|implanta|"
                 r"implementa|cria|corrige|entrega|abre|faz|faca|"
                 r"executa|roda|testa|prova|salva|registra)\b",
                 _norm(corpo)):
        return True
    # Atribuicao a outro integrante sem vocativo ao Zeus (os
    # gatilhos explicitos acima ja teriam retornado True): o
    # fallback abaixo nao captura tarefa alheia.
    sem_assinatura = _ASSINATURA_INICIAL.sub("", _norm(corpo))
    if _ATRIBUICAO_OUTRO.search(sem_assinatura):
        return False
    # Assinatura da equipe + missao/tarefa/fatia/sua vez no
    # inicio: "Toqi: primeira missao: investigue..." e chamado
    # mesmo sem vocativo Zeus (falha real 14/12).
    if _ASSINATURA_EQUIPE.match(corpo):
        inicio = _norm(corpo[:400])
        if re.search(r"\b(missao|tarefa|fatia|sua vez|"
                     r"pra voce|para voce)\b", inicio):
            return True
    return False


# -- comando direto do Danilo no Telegram -> issue #157 --------------
# "pergunta/fala/manda pra Muse/Manos/equipe ..." posta DIRETO na
# issue, assinado **Zeus:**, sem perguntar qual texto enviar (foi o
# que a LLM fez 13/12 16:40: "Qual a mensagem que devo enviar ao
# Muse?" em vez de postar). Deterministico, antes da LLM.
_DESTINATARIOS = {"muse": "Muse", "manos": "Manos",
                  "equipe": "Muse e Manos", "equipe zeus": "Muse e Manos",
                  # Lotse: "manda no grupo" / "fala na equipe" e
                  # destinatario de equipe, nao conversa com a LLM
                  "grupo": "Equipe Zeus", "no grupo": "Equipe Zeus",
                  "na equipe": "Equipe Zeus",
                  # "pergunta ele o que vc deve fazer" (print 16:40):
                  # no contexto da equipe, ele/ela = Muse
                  "ele": "Muse", "ela": "Muse"}
_CMD_EQUIPE = re.compile(
    r"^\s*(?:zeus\s*[,\:\-]?\s*)?(?:por favor\s*[, ]*)?"
    # "Vai e pergunta o Muse se ele aprova vc aplica" (13/12 19:04):
    # prefixo de movimento nao pode derrubar o comando pra LLM, que
    # respondeu "nao tenho canal direto, me da a URL" em vez de postar
    # na issue #157 (o canal existe: e esta issue).
    r"(?:(?:vai|va|corre|anda)(?:\s+l\u00e1|\s+la)?\s+(?:e\s+)?)?"
    r"(?:(?:voc\u00ea|voce|vc)\s+(?:pode|consegue)\s+|pode\s+|consegue\s+|"
    r"quero que (?:voc\u00ea|voce|vc)\s+)?"
    r"(pergunta|pergunte|perguntar|fala|fale|falar|conversa|converse|"
    r"conversar|manda|mande|mandar|envia|envie|enviar|avisa|avise|"
    r"avisar|chama|chame|chamar|responde|responda|responder|"
    # "Confirma com o Muse" (13/12 19:16): caiu na LLM, que inventou
    # "Confirmado, o Muse esta ativo" sem perguntar nada a ninguem.
    # Confirmar COM destinatario e comando de equipe: posta e aguarda.
    r"confirma|confirme|confirmar|valida|valide|validar)\b\s*"
    r"(?:pra|para|pro|com|a|ao|\u00e0)?\s*(?:a\s+|o\s+)?"
    r"(Muse|manos|no\s+grupo|na\s+equipe|grupo|equipe(?:\s+zeus)?|ele|ela)\b\s*[,\:\-]?\s*(.*)$",
    re.I | re.S)
_SEGREDO_POST = re.compile(
    r"\b(segredo|token|senha|password|api[_ ]?key|chave de acesso)\b|"
    r"\b(github_pat_|ghp_|gho_|sk-)[A-Za-z0-9_\-]{8,}", re.I)


def comando_equipe(texto: str):
    """Parse deterministico; None = nao e comando pra equipe.

    Devolve {destinatario, verbo, mensagem, corpo} pronto pra postar,
    ou {bloqueado: True} se a mensagem carrega segredo (issue e
    publica: nunca postar). Sem mensagem ditada, o corpo e a chamada
    padrao -- Zeus NUNCA pergunta ao Danilo qual texto enviar."""
    m = _CMD_EQUIPE.match((texto or "").strip())
    if not m:
        return None
    verbo = _norm(m.group(1))
    dest = _DESTINATARIOS[" ".join(_norm(m.group(2)).split())]
    msg = " ".join((m.group(3) or "").split()).strip(" \"'")[:1000]
    if _SEGREDO_POST.search(msg):
        return {"bloqueado": True, "destinatario": dest}
    if verbo.startswith(("pergunta", "pergunte")):
        # "o que vc deve fazer" -> pergunta do Zeus, nao do Danilo
        msg = re.sub(r"\bo que (?:vc|voc\u00ea|voce) deve\b",
                     "o que eu devo", msg, flags=re.I)
        # "se ele aprova vc aplica" -> pergunta direta ao destinatario
        msg = re.sub(r"\bse (?:ele|ela) aprova(?:r)?\s+"
                     r"(?:vc|voc\u00ea|voce)\s+aplica\b",
                     "se voc\u00ea aprova que eu aplique", msg, flags=re.I)
        msg = re.sub(r"\bse (?:ele|ela) (aprova|aprovar)\b",
                     lambda m: "se voc\u00ea " + m.group(1), msg, flags=re.I)
        msg = re.sub(r"\b(?:vc|voc\u00ea|voce) aplica\b", "eu aplico",
                     msg, flags=re.I)
        corpo_msg = ("Danilo mandou perguntar: " + msg) if msg else ""
        if corpo_msg and not corpo_msg.endswith("?"):
            corpo_msg += "?"
    elif verbo.startswith(("confirma", "confirme", "valida", "valide")):
        corpo_msg = ("Danilo pediu sua confirmacao"
                     + (f": {msg}" if msg else
                        " de que voce esta ativo e se aprova eu "
                        "seguir/aplicar o que esta pendente")
                     + ". Responde aqui na issue, por favor.")
    elif verbo.startswith(("avisa", "avise")):
        corpo_msg = "Danilo mandou avisar: " + re.sub(
            r"^que\s+", "", msg, flags=re.I) if msg else ""
    elif verbo.startswith(("fala", "fale", "conversa", "converse")):
        if re.match(r"(sobre|de|do|da|dos|das)\b", msg, re.I):
            corpo_msg = ("Danilo pediu pra conversarmos " + msg +
                         ". Qual sua posicao e qual a proxima tarefa "
                         "pra mim?")
        elif msg:
            corpo_msg = "Danilo mandou falar: " + re.sub(
                r"^que\s+", "", msg, flags=re.I)
        else:
            corpo_msg = ""
    else:  # manda/envia/chama/responde: texto ditado vai como esta
        corpo_msg = msg
    if not corpo_msg:
        corpo_msg = ("Danilo pediu pra eu falar com voce aqui na "
                     "equipe. Qual e a proxima tarefa pra mim / "
                     "o que eu devo fazer?")
    return {"destinatario": dest, "verbo": verbo, "mensagem": msg,
            "corpo": f"**Zeus:** {dest}: {corpo_msg}\n(ref direto)"}


def responder_comando_equipe(texto: str, comentar):
    """Posta o comando na issue #157 e confirma. None = nao e comando
    (fluxo normal). comentar(corpo)->dict do GitHub. Erro vira
    resposta honesta, nunca cai pra LLM inventar que postou."""
    cmd = comando_equipe(texto)
    if cmd is None:
        return None
    if cmd.get("bloqueado"):
        return ("Nao postei: a mensagem fala de segredo/token e a "
                "issue #157 e publica. Segredo nunca vai pra la.")
    try:
        r = comentar(cmd["corpo"]) or {}
    except Exception as exc:
        return ("Nao confirmei a postagem na issue #157 "
                f"({type(exc).__name__}: {exc}). Nao vou repetir pra "
                "nao duplicar; me pede de novo se nao tiver postado.")
    url = r.get("html_url") or ISSUE_URL
    if cmd["verbo"].startswith(("confirma", "confirme", "valida", "valide")):
        return (f"Postei o pedido de confirmacao na issue #157 para "
                f"{cmd['destinatario']} \u26a1\n> {cmd['corpo']}\n{url}\n"
                "Aguardando a resposta la -- ainda NAO esta confirmado. "
                "Quando responderem, eu leio no poll e te conto o que "
                "disseram, sem inventar confirmacao.")
    return (f"Postei na issue #157 da equipe para {cmd['destinatario']} "
            f"\u26a1\n> {cmd['corpo']}\n{url}\n"
            "Quando responderem, eu leio la no poll e respondo na "
            "issue como agente.")


def _erro_llm_sanitizado(exc) -> str:
    """Tipo + mensagem da excecao, 1 linha, sem segredo, teto 200."""
    try:
        msg = "%s: %s" % (type(exc).__name__, exc)
    except Exception:
        msg = type(exc).__name__
    msg = re.sub(r"\s+", " ", msg).strip()
    msg = re.sub(
        r"(\b(?:gh[pousr]_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]+|"
        r"Bearer\s+\S+)|\b(?:token|senha|password|secret|api_key|"
        r"binance_[A-Za-z_]+)\s*[:=]\s*\S+)",
        "[redigido]", msg, flags=re.I)
    return msg[:200]



def _normalizar_conteudo_gerado(caminho: str, conteudo: str) -> str:
    """Desfaz escape duplo do LLM sem tocar codigo valido.

    Prova 16/12: proposta zeus_lesson_sync chegou com ``\\n`` literal
    no conteudo; ast.parse reprovou com "unexpected character after
    line continuation character". JSON valido ja entrega quebra real,
    entao so normaliza .py que falha no parse e melhora apos trocar
    \\r\\n/\\n/\\r/\\t literais. Codigo valido (inclusive string com
    "\\n" intencional) fica byte a byte igual.
    """
    if not str(caminho).endswith(".py") or "\\" not in conteudo:
        return conteudo
    try:
        ast.parse(conteudo)
        return conteudo
    except SyntaxError:
        pass
    candidato = (conteudo.replace("\\r\\n", "\n")
                 .replace("\\n", "\n").replace("\\r", "\n")
                 .replace("\\t", "\t"))
    if candidato == conteudo:
        return conteudo
    try:
        ast.parse(candidato)
    except SyntaxError:
        return conteudo
    return candidato


def _prioridade_lote(comentario: dict) -> int:
    """Sonda deterministica antes de tarefa pesada no mesmo lote.

    O lote era sequencial na ordem newest-first: uma tarefa LLM/PR
    na frente segurava a pesquisa item9 ate terminar, mesmo ela
    sendo rota deterministica sem LLM. Pesquisa/status primeiro;
    ordem relativa do resto preservada (sort estavel).
    """
    corpo = _norm((comentario or {}).get("body") or "")
    if _RE_PESQUISA_FONTE.search(corpo) or "pesquise" in corpo:
        return 0
    return 1


class AgenteEquipe:
    def __init__(self, storage: dict, api, llm, autonomia=None,
                 relogio=time.time, registrar_licao=None,
                 contexto_licoes=None):
        """api(metodo, caminho, payload|None)->dict/list (GitHub REST).
        llm(prompt)->str. autonomia: AutonomiaGitHub ou None.

        registrar_licao / contexto_licoes: opcionais (fatia 1b, 15/12).
        Sem eles o comportamento e o de antes (fail-open: licao nunca
        derruba tarefa)."""
        self.s = storage
        self.api = api
        self.llm = llm
        self.autonomia = autonomia
        self.relogio = relogio
        self._registrar_licao = registrar_licao
        self._contexto_licoes = contexto_licoes
        self.s.setdefault("watermark", 0)
        self.s.setdefault("processados", [])
        self.s.setdefault("licoes", [])
        self.s.setdefault("ultimo_poll", 0)
        self.s.setdefault("auditoria", [])

    def intervalo_atual(self) -> int:
        """30s com pendente/falho, 60s no resto (antes 300s).

        Chamado novo espera no maximo ~60s pro poll + processamento;
        com fila ativa o proximo ciclo vem em 30s. Custo: 1 GET de
        comentarios/min (token GitHub: 5000/h) -- barato perto da
        espera que Danilo reclamou em 14/12."""
        if self.s.get("pendentes_ultimo") or self.s.get("falhos"):
            return INTERVALO_ATIVO_S
        return INTERVALO_MIN_S

    def status(self) -> dict:
        """Status honesto pro log/comando: nunca inventa poll/resposta."""
        return {"inicializado": bool(self.s.get("inicializado")),
                "watermark": self.s.get("watermark", 0),
                "ultimo_poll": self.s.get("ultimo_poll", 0),
                "intervalo_s": self.intervalo_atual(),
                "respondeu": bool(self.s.get("respondeu")),
                "ultimo_resultado": self.s.get("ultimo_resultado"),
                "ultimo_erro": self.s.get("ultimo_erro"),
                "ultimo_post_direto": self.s.get("ultimo_post_direto"),
                "ultimo_erro_llm": self.s.get("ultimo_erro_llm"),
                "falhos": self.s.get("falhos") or {},
                "contador_item8": self.s.get("contador_item8"),
                "tarefa_atual": self.s.get("tarefa_atual"),
                "ultima_resposta": self.s.get("ultima_resposta"),
                "pendentes": self.s.get("pendentes_ultimo") or [],
                "processados_n": len(self.s.get("processados") or [])}

    # -- memória de lições -------------------------------------------
    def _licao(self, texto: str):
        texto = " ".join((texto or "").split())[:300]
        if texto and texto not in self.s["licoes"]:
            self.s["licoes"] = (self.s["licoes"] + [texto])[-MAX_LICOES:]

    def _contexto(self) -> str:
        if not self.s["licoes"]:
            return ""
        return "Lições aprendidas:\n- " + "\n- ".join(self.s["licoes"][-5:])

    def _comentar(self, texto: str, ref_id=None) -> dict:
        corpo = "**Zeus:** " + texto.strip()[:4000]
        if ref_id:
            corpo += f"\n(ref #157/{ref_id})"
        r = self.api("POST", f"/issues/{ISSUE}/comments", {"body": corpo})
        self.s["respondeu"] = True
        self.s["ultima_resposta"] = {
            "ts": self.relogio(), "ref_id": ref_id,
            "texto": " ".join(texto.split())[:400]}
        self.s["auditoria"].append(
            {"ts": self.relogio(), "evento": "comentou",
             "id": (r or {}).get("id")})
        return r or {}

    def _ack(self, cid) -> None:
        """Confirmacao rapida ANTES da tarefa pesada (LLM/PR).

        Ack nao marca processado nem cobre a chamada: marcador
        "(ref ack #157/id)" e ignorado pelo _pendentes, entao crash
        no meio nao perde a tarefa. Um ack por chamada (storage)."""
        acked = self.s.setdefault("acked", [])
        if cid in acked:
            return
        corpo = ("**Zeus:** Recebido \u26a1 executando agora; "
                 "respondo aqui com o resultado."
                 f"\n(ref ack #157/{cid})")
        self.api("POST", f"/issues/{ISSUE}/comments", {"body": corpo})
        self.s["acked"] = (acked + [cid])[-200:]

    # -- processamento de um comentário -------------------------------
    def processar(self, comentario: dict) -> str:
        cid = comentario.get("id", 0)
        corpo = (comentario.get("body") or "")[:MAX_CHARS_COMENTARIO]
        autor = assinatura(corpo)
        if cid in self.s["processados"]:
            return "duplicado"
        # Registro da tarefa atual ANTES de executar (13/12 17:43:
        # "o que vc está fazendo na equipe" tem que sair daqui, não
        # da LLM). Pergunta de status não sobrescreve a tarefa.
        _registrou = False
        if autor != "Zeus" and enderecado_ao_zeus(corpo) \
                and not pergunta_status_equipe(corpo):
            self.s["tarefa_atual"] = {
                "id": cid, "autor": autor,
                "texto": _resumo_chamada(corpo),
                "estado": "processando", "ts": self.relogio()}
            _registrou = True
        resultado = self._processar(corpo, autor, cid)
        if _registrou:
            _estado = {
                "tarefa_pr": "pr_aberto",
                "tarefa_erro": "falhou",
                "tarefa_invalida": "falhou",
                "tarefa_sem_autonomia": "falhou",
                "prova_deterministica": "concluida",
                "conversa": "respondida",
                "proibido": "recusada",
                "confirmar": "confirmar",
                "aprovado_claude": "confirmar",
                "aprovado_claude_erro": "falhou",
                "confirmar_sem_autonomia": "falhou",
                "pesquisa_fonte": "concluida",
                "pesquisa_fonte_erro": "falhou",
            }.get(resultado, "concluida")
            self.s["tarefa_atual"]["estado"] = _estado
            self.s["tarefa_atual"]["resultado"] = resultado
            self.s["tarefa_atual"]["concluido_ts"] = self.relogio()
        # Só marca depois do sucesso: se API/LLM falhar no meio, o
        # próximo poll tenta de novo (antes marcava antes e a tarefa
        # morria em silêncio como "duplicado").
        self.s["processados"] = (self.s["processados"] + [cid])[-200:]
        return resultado

    def _processar(self, corpo: str, autor: str, cid=0) -> str:
        if autor == "Zeus" or not enderecado_ao_zeus(corpo):
            return "ignorado"
        # revisão vira lição
        if _LICAO.search(corpo) and autor in ("Muse", "Manos", "Toqi"):
            self._licao(corpo)
        # status da equipe: registro real, nunca LLM (17:43)
        if pergunta_status_equipe(corpo):
            self._comentar(responder_status_equipe(self.s), cid)
            return "status_equipe"
        # Pesquisa na internet com FONTE CONFERIDA (item 9, Buffy):
        # rota deterministica, sem LLM e sem PR. So dispara com verbo de
        # pesquisa + a palavra "fonte" no comentario; a fonte so vale se
        # a pagina abre, contem palavra real da consulta e o trecho e
        # copiado com hash. Falha = erro exato, nunca fonte inventada.
        _pesq = None
        _erro_fonte = ""
        try:
            try:
                from agentes import zeus_pesquisa_fonte as _pesq
            except ImportError:
                import zeus_pesquisa_fonte as _pesq
        except Exception as exc:  # noqa: BLE001 - erro exato, sem segredo
            _erro_fonte = "%s: %s" % (type(exc).__name__, exc)
        if _pesq is None:
            # Import quebrado NAO pode virar silencio: se o comentario
            # pede pesquisa com fonte, comenta o erro exato e para.
            if _RE_PESQUISA_FONTE.search(_norm(corpo)):
                self._comentar("Rota de pesquisa indisponivel: %s"
                               % (_erro_fonte or "modulo ausente"), cid)
                return "pesquisa_fonte_erro"
        _pedido_fonte = _pesq.consulta_do_pedido(corpo) if _pesq else None
        if _pedido_fonte:
            _r_fonte = _pesq.pesquisar_com_fonte(_pedido_fonte)
            self._comentar(_pesq.formatar(_r_fonte), cid)
            return ("pesquisa_fonte" if _r_fonte.get("ok")
                    else "pesquisa_fonte_erro")
        # Prova isolada R2 item 8: rota deterministica, sem LLM. So
        # Buffy/Muse/Danilo; roda no processo do bot e comenta o JSON.
        if autor in ("Buffy", "Muse", "Danilo") \
                and _RE_PROVA_R2.search(_norm(corpo)):
            return self._prova_r2_isolada(corpo, cid)
        # APROVADO da Muse: missao delegada mergeia sem CONFIRMAR
        # do Danilo (regra 13-14/12). Deterministico, sem LLM: a
        # autonomia prova a licao (ok/fonte/id), mergeia cercado e
        # comenta a prova; aqui so reporta o resultado exato.
        _aprov = _APROVADO_CLAUDE.match(corpo)
        if autor == "Muse" and _aprov:
            if self.autonomia is None:
                self._comentar("Sem autonomia ligada, nada a "
                               "mergear.", cid)
                return "aprovado_claude_erro"
            r = self.autonomia.aprovar_pr(int(_aprov.group(1)),
                                          autor="Muse")
            self._comentar(
                str(r.get("mensagem") or r.get("erro") or r)[:500],
                cid)
            return "aprovado_claude" if r.get("ok") \
                else "aprovado_claude_erro"
        # Persistencia SEM PR novo ANTES de _ACAO_PR/_tarefa: o
        # comentario composto "APROVADO+MERGE #355 ... Zeus
        # proxima missao SEM PR novo: persistencia licao" era
        # engolido pela acao de PR (main atual) ou virava PR
        # novo (runtime sem o guard). Executa handler real e
        # comenta so a prova; falha = erro exato, sem id falso.
        # Verificacao SOMENTE LEITURA antes da persistencia: a rota
        # de baixo GRAVA; esta nunca grava (item 5, Toqi).
        if autor in ("Muse", "Manos", "Toqi", "Danilo") \
                and _eh_verificacao_somente_leitura(corpo):
            return self._verificacao_licao_somente_leitura(corpo, cid)
        if autor in ("Muse", "Manos", "Toqi", "Danilo") \
                and _eh_persistencia_licao(corpo):
            return self._persistencia_licao(corpo, cid)
        # Merge/fechar PR existente: roteia deterministico ANTES de
        # _eh_tarefa_codigo; so Muse dispara (cerca do aprovar_pr).
        _acao = _ACAO_PR.search(_norm(corpo))
        if _acao:
            verbo = (_acao.group(1) or _acao.group(4) or "").lower()
            numero = int(_acao.group(2) or _acao.group(3))
            if autor != "Muse" or self.autonomia is None:
                self._comentar("Acao sobre PR #%d so pela Muse com "
                               "autonomia ligada; nada criado." % numero, cid)
                return "acao_pr_recusada"
            if verbo.startswith(("fech", "cancel", "rejeit")):
                r = self.autonomia.fechar_pr(numero, autor="Muse")
            else:
                r = self.autonomia.aprovar_pr(numero, autor="Muse")
            self._comentar(str(r.get("mensagem") or r.get("erro") or r)[:500], cid)
            return "acao_pr" if r.get("ok") else "acao_pr_erro"
        # CONFIRMAR do Danilo: porta do pedido direto dele
        if autor == "Danilo" and _norm(corpo).strip().startswith(
                ("zeus confirmar", "confirmar", "zeus: confirmar")):
            if self.autonomia is None:
                self._comentar("Sem autonomia ligada, nada a mergear.", cid)
                return "confirmar_sem_autonomia"
            r = self.autonomia.decidir("CONFIRMAR")
            self._comentar(str(r.get("mensagem") or r.get("erro") or r)[:500], cid)
            return "confirmar"
        if acao_proibida(corpo):
            self._comentar("Isso está fora do meu fluxo de agente "
                           "(trade, segredo ou gasto). Não executo; "
                           "fica pra Muse/Danilo decidirem.", cid)
            return "proibido"
        if _PROVA.search(corpo) and not _TAREFA_FORTE.search(_norm(corpo)):
            self._comentar(
                "Estou ouvindo e estou na Equipe Zeus \u26a1 "
                "Leio esta issue no poll, respondo assinado, tarefa "
                "de codigo vira PR meu pra Muse/Manos revisarem e "
                "o Danilo confirmar. Proxima tarefa de aprendizado: "
                "executar a primeira fatia que a Muse delegar e "
                "salvar a licao na memoria pra depender menos de LLM.",
                cid)
            return "prova_deterministica"
        if _eh_tarefa_codigo(corpo):
            return self._tarefa(corpo, autor, cid)
        # conversa: LLM com fallback deterministico (excecao/vazio
        # nunca vira silencio nem consome tentativa)
        try:
            resp = self.llm(
            "Você é o Zeus, agente da Equipe Zeus na issue #157. "
            "Responda curto e direto em pt-BR, sem inventar fato, "
            "branch ou PR.\n" + self._contexto() +
            f"\n{autor} disse: {corpo}")
        except Exception as exc:
            self.s["ultimo_erro_llm"] = f"{type(exc).__name__}: {exc}"[:200]
            resp = ""
        self._comentar(resp or ("Recebido, " + autor + ". Estou na "
                                "equipe e acompanhando; sem LLM util "
                                "neste ciclo, respondo deterministico "
                                "pra nao ficar em silencio."), cid)
        return "conversa"

    def _prova_r2_isolada(self, corpo: str, cid=0) -> str:
        """Executa a prova isolada R2 no processo do bot e comenta o JSON.

        Nunca imprime credencial: o executor so devolve nomes de
        variaveis ausentes, resultado da prova e chaves tocadas.
        """
        m = _RE_CHAVE_R2.search(corpo or "")
        chave = (m.group(0).rstrip("/.") if m else
                 "prova-isolada-item8/real/%d/contador" % int(time.time()))
        try:
            from agentes import zeus_prova_r2_isolada as mod
        except Exception:
            try:
                import zeus_prova_r2_isolada as mod
            except Exception as exc:  # noqa: BLE001
                self._comentar(
                    "Prova R2 indisponivel no processo do bot: %s: %s"
                    % (type(exc).__name__, str(exc)[:200]), cid)
                return "prova_r2_erro"
        try:
            rc, res = mod.executar(chave)
        except Exception as exc:  # noqa: BLE001
            self._comentar(
                "Prova R2 falhou antes de concluir: %s: %s"
                % (type(exc).__name__, str(exc)[:200]), cid)
            return "prova_r2_erro"
        saida = json.dumps(res, ensure_ascii=False, sort_keys=True)
        self._comentar(
            "Prova isolada R2 executada no processo do bot. rc=%s\n"
            "```json\n%s\n```" % (rc, saida), cid)
        return "prova_r2" if rc == 0 else "prova_r2_nao_ok"

    def _verificacao_licao_somente_leitura(self, corpo: str, cid=0) -> str:
        """Le alvo + inventario R2/B2 sem gravar; comenta SOMENTE
        ok_ambas_fontes, campos_iguais_r2_b2, gravacoes_tentadas,
        erro generico (allowlist) e, por ID PEDIDO, ok/fonte/id.
        Nunca totais, tamanhos,
        resumos, conteudo, hash ou texto de excecao no comentario
        publico da issue (auditoria item 5, 16/12)."""
        ids = _ID_LICAO_TEXTO.findall(corpo or "")
        alvo, conhecidos = ids[0], ids[1:]
        executar = getattr(self.autonomia,
                           "verificar_licao_somente_leitura", None)
        if not callable(executar):
            r = {"ok": False, "erro": "handler_indisponivel"}
        else:
            try:
                r = executar(alvo, conhecidos)
            except Exception:
                r = {"ok": False, "erro": "verificacao_falhou"}
        if not isinstance(r, dict):
            r = {"ok": False, "erro": "sem_confirmacao"}
        erro_ok = re.compile(
            r"^(gravacao_tentada|campos_vazios|divergencia_campos_r2_b2"
            r"|verificacao_falhou|handler_indisponivel|id_invalido"
            r"|sem_confirmacao"
            r"|(fonte_indisponivel|alvo_ausente):(r2|b2)(,(r2|b2))?)$")
        erro = r.get("erro")
        erro = erro if isinstance(erro, str) and erro_ok.match(erro) \
            else ("erro_generico" if erro else None)
        iguais = r.get("campos_iguais_r2_b2")
        grav = r.get("gravacoes_tentadas")
        grav = grav if isinstance(grav, int) \
            and not isinstance(grav, bool) and grav >= 0 else None
        linhas = [
            "Verificacao SOMENTE LEITURA: ok_ambas_fontes=%s "
            "campos_iguais_r2_b2=%s gravacoes_tentadas=%s erro=%s"
            % (bool(r.get("ok_ambas_fontes")),
               iguais if isinstance(iguais, bool) else None,
               grav, erro)]
        # Por-id (item 5, Muse 16/12): so IDs PEDIDOS nesta ordem
        # (ja publicos), fonte allowlist, ok booleano. Qualquer
        # outro id/valor do handler e descartado, nada mais sai.
        pedidos = list(dict.fromkeys(ids))
        vistos = {}
        for item in r.get("por_id") or []:
            if isinstance(item, dict) \
                    and item.get("id") in pedidos \
                    and item.get("fonte") in ("r2+b2", "r2", "b2",
                                              "nenhuma") \
                    and isinstance(item.get("ok"), bool):
                vistos[item["id"]] = item
        for pid in pedidos:
            item = vistos.get(pid)
            if item is None:
                linhas.append("ok=False fonte=nenhuma id=%s" % pid)
            else:
                linhas.append("ok=%s fonte=%s id=%s"
                              % (item["ok"], item["fonte"], pid))
        self._comentar("\n".join(linhas), cid)
        return ("verificacao_licao" if r.get("ok")
                else "verificacao_licao_erro")

    def _persistencia_licao(self, corpo: str, cid=0) -> str:
        """Missao sem PR: registrar+reler pelo handler REAL
        (autonomia.registrar_e_reler_licao -> zeus_neuralese) e
        comentar ok/fonte/id + texto lido. Sem autonomia/handler
        ou com falha: erro exato no comentario, nada criado."""
        executar = getattr(self.autonomia,
                           "registrar_e_reler_licao", None)
        if not callable(executar):
            self._comentar(
                "Persistencia de licao nao executada: autonomia/"
                "handler real nao ligado (registrar_e_reler_licao "
                "ausente em agentes/zeus_github_autonomia.py). "
                "Sem PR novo, sem arquivo local, sem id inventado.",
                cid)
            return "persistencia_licao_erro"
        erro, causa, regra = _campos_licao(corpo)
        try:
            r = executar(erro, causa, regra)
        except Exception as exc:
            r = {"ok": False, "erro": "%s: %s"
                 % (type(exc).__name__, exc)}
        prova = "ok=True fonte=%s id=%s" % (
            (r or {}).get("fonte"), (r or {}).get("id"))
        if (r or {}).get("ok") and _PROVA_LICAO_VALIDA.match(prova):
            self._comentar(
                "Licao persistida e relida do cofre. Prova: %s\n"
                "Texto lido: %s" % (prova, r.get("neuralese") or ""),
                cid)
            return "persistencia_licao"
        self._comentar(
            "Persistencia de licao falhou: %s. Sem PR novo, sem "
            "arquivo local, sem id inventado."
            % str((r or {}).get("erro")
                  or "handler nao confirmou ok/fonte/id")[:400], cid)
        return "persistencia_licao_erro"

    def _arquivos_citados(self, corpo: str):
        """Caminhos de arquivo citados na ordem (agentes/x.py,
        tests/y.py, docs/z.md, ou so o nome x.py -> agentes/ ou
        tests/). Limite 3. Sem isso o gerador nao recebe o arquivo
        real e reescreve do zero. Nunca levanta."""
        corpo = corpo or ""
        achados = []

        def _limpo(c):
            c = (c or "").replace("\\", "/")
            while c.startswith("./"):
                c = c[2:]
            if not c or c.startswith("/") or ".." in c.split("/"):
                return None
            return c

        for m in _RE_CAMINHO_ARQ.finditer(corpo):
            c = _limpo(m.group(1))
            if c and c not in achados:
                achados.append(c)
        for m in _RE_NOME_ARQ.finditer(corpo):
            nome = m.group(1)
            if "/" in corpo[max(0, m.start() - 1):m.start()]:
                continue
            for prefixo in ("agentes/", "tests/", "docs/"):
                c = _limpo(prefixo + nome)
                if c and c not in achados:
                    achados.append(c)
        return achados[:3]

    def _contexto_arquivos(self, corpo: str) -> str:
        """Conteudo real na main dos arquivos citados na ordem, p/ o
        gerador copiar inteiro e mudar so o pedido (PR #333 apagou
        704 linhas de zeus_licoes.py porque reescreveu do zero).
        Limite 40k chars no total; sem cliente/erro = "" (fail-open)."""
        aut = self.autonomia
        cli = getattr(aut, "cliente", None) if aut is not None else None
        ler = getattr(cli, "ler_arquivo_texto", None)
        if not callable(ler):
            return ""
        partes, total = [], 0
        for caminho in self._arquivos_citados(corpo):
            try:
                txt = ler(caminho)
            except Exception:
                txt = None
            if not isinstance(txt, str) or not txt:
                continue
            if total + len(txt) > 40000:
                # Toqi 15/12: nao truncar e chamar de arquivo inteiro.
                partes.append(
                    "AVISO: %s tem %d chars e NAO cabe no limite de 40000; "
                    "NAO reescreva esse arquivo existente, so crie arquivo "
                    "novo pequeno." % (caminho, len(txt)))
                continue
            partes.append(
                "ARQUIVO ATUAL NA MAIN %s (devolva o arquivo INTEIRO, "
                "copiado daqui, mudando so o pedido):\n%s" % (caminho, txt))
            total += len(txt)
        return "\n\n".join(partes)

    def _contador_item8(self):
        """Contador do item 8 sobre o storage persistido pelo bot
        (memoria/agente_equipe.json). None sem o modulo: licao nunca
        derruba tarefa (fail-open), mas sem modulo nao ha prova."""
        if _CONTADOR_ITEM8_MOD is None:
            return None
        return _CONTADOR_ITEM8_MOD.ContadorUsoLicao.do_storage(self.s)

    def _contador_registrar(self, res):
        """Ponto 1 do item 8: retorno real do registrar_licao."""
        try:
            contador = self._contador_item8()
            if contador is None:
                return
            res = res if isinstance(res, dict) else {}
            texto = res.get("neuralese")
            texto = texto.strip()[:400] if isinstance(texto, str) else ""
            contador.registrar_resultado(
                res.get("ok") is True, fonte=res.get("fonte"),
                licao_id=res.get("id"), texto_licao=texto,
                ts=self.relogio())
            contador.gravar_no_storage(self.s)
        except Exception:
            pass

    def _contador_consumir(self, fonte, licao_id, texto_licao):
        """Ponto 2: mesma fonte, ID e texto entraram no prompt do retry."""
        try:
            contador = self._contador_item8()
            if contador is None:
                return False
            ok = contador.consumir_no_retry(
                fonte=fonte, licao_id=licao_id,
                texto_licao=texto_licao, ts=self.relogio())
            contador.gravar_no_storage(self.s)
            return ok
        except Exception:
            return False

    def _licao_neuralese(self, erro: str, causa: str, regra: str,
                         prova: str):
        """Grava a licao em Neuralese pelo leitor injetado (1b).

        Chama UMA vez, dentro de try/except: sem injetado nao faz nada
        e excecao nunca muda o retorno da tarefa."""
        registrar = getattr(self, "_registrar_licao", None)
        if not callable(registrar):
            return None
        try:
            res = registrar(erro=str(erro)[:160], causa=str(causa)[:160],
                            regra=str(regra)[:160], prova=str(prova)[:160])
        except Exception as exc:
            self.s["ultimo_erro_licao"] = \
                f"{type(exc).__name__}: {exc}"[:200]
            self._contador_registrar(None)
            return None
        self._contador_registrar(res)
        return res

    def _tema_do_pedido(self, corpo: str) -> str:
        """Tema curto para buscar licoes: arquivos citados ou as
        primeiras palavras do corpo."""
        try:
            achados = self._arquivos_citados(corpo or "")
        except Exception:
            achados = []
        if achados:
            return ", ".join(achados[:3])[:160]
        return " ".join((corpo or "").split()[:12])[:160]

    def _licoes_do_tema(self, corpo: str) -> str:
        """Licoes em Neuralese do tema, para o prompt (teto 1500).

        Vazio/erro/sem leitor = nada anexado."""
        leitor = getattr(self, "_contexto_licoes", None)
        if not callable(leitor):
            return ""
        try:
            texto = leitor(self._tema_do_pedido(corpo))
        except Exception:
            return ""
        if not isinstance(texto, str) or not texto.strip():
            return ""
        return texto.strip()[:1500]

    def _gerar_arquivos(self, corpo: str, feedback: str = "",
                        licoes_extra: str = "", licao_prova=None):
        """LLM gera {titulo, arquivos}; feedback = erros estruturados
        da tentativa anterior pra ele corrigir (aprender fazendo).

        licoes_extra: linhas Neuralese recem-gravadas pelo cofre nesta
        tarefa (retorno com ok=True do registrar_licao). Entram no
        prompt mesmo quando a busca por tema nao acha nada (item 6:
        a licao tem que chegar na 2a tentative)."""
        _ctx_arq = self._contexto_arquivos(corpo)
        licoes_extra = (licoes_extra.strip()
                        if isinstance(licoes_extra, str) else "")
        _licoes = "\n".join(x for x in (licoes_extra,
                                         self._licoes_do_tema(corpo)) if x)
        prompt = (
            "Gere SOMENTE JSON {\"titulo\":str,\"arquivos\":"
            "{\"caminho\":conteudo}} com no máximo 5 arquivos. "
            "Caminhos permitidos: agentes/*.py, tests/*.py, "
            "docs/*.md, whatsapp/*.go, casca web na raiz "
            "(html, webmanifest, js, json, css). Python stdlib. "
            "Proibido no código: eval/exec, subprocess, socket, "
            "os.system, ler segredo do ambiente, desligar trava. "
            "Nunca executar ordem, revelar segredo, gastar ou "
            "docker. NUNCA reescreva arquivo que ja existe na main "
            "do zero: se o ARQUIVO ATUAL NA MAIN vier abaixo, copie "
            "o arquivo INTEIRO e mude SO as linhas pedidas; sem ele, "
            "nao invente assinatura/modulo: use SO as assinaturas "
            "dadas na tarefa; sem assinatura dada, crie arquivo novo "
            "pequeno que nao dependa de modulo desconhecido. Testes "
            "com unittest (sem pytest), contra o modulo real, sem "
            "dummy/mock do contrato. Tarefa:\n"
            + self._contexto() + "\n" + corpo
            + ("\n\n" + _ctx_arq if _ctx_arq else "")
            + ("\n\nLICOES DO TEMA (Neuralese):\n" + _licoes
               if _licoes else "")
            + ("\nCORRIJA estes erros da tentativa anterior, "
               "sem repetir:\n" + feedback if feedback else ""))
        bruto = self.llm(prompt)
        # Só conta após retorno, com a lição exata e seu ID no mesmo
        # registro incluídos no corpo do prompt desta tentativa.
        if (isinstance(licao_prova, tuple) and len(licao_prova) == 3
                and licoes_extra and licao_prova[2] == licoes_extra
                and _licoes.startswith(licoes_extra)
                and _licoes in prompt):
            self._contador_consumir(
                licao_prova[0], licao_prova[1], licoes_extra)
        _ini, _fim = bruto.find("{"), bruto.rfind("}")
        dados = json.loads(bruto[_ini:_fim + 1], strict=False)
        arquivos = {}
        for k, v in dados["arquivos"].items():
            if isinstance(v, str):
                arquivos[k] = _normalizar_conteudo_gerado(k, v).encode()
            elif isinstance(v, (dict, list)):
                arquivos[k] = json.dumps(v).encode()
            else:
                arquivos[k] = v
        return str(dados.get("titulo", "tarefa da equipe"))[:80], arquivos

    def _tarefa(self, corpo: str, autor: str, cid=0) -> str:
        if self.autonomia is None:
            self._comentar("Recebi a tarefa, mas minha autonomia "
                           "GitHub está desligada (sem token). "
                           "Nada foi criado.", cid)
            return "tarefa_sem_autonomia"
        self._ack(cid)
        feedback = ""
        r = {}
        _gravou = []
        licoes_extra = ""
        _prova_licao = ""
        _falha_licao = ""
        _licao_retry = None  # (fonte, id) provada aguardando o retry

        def _grava_uma(erro, causa, regra, prova):
            """Uma licao por tarefa: o retry e o erro final nao duplicam."""
            if _gravou:
                return None
            _gravou.append(1)
            return self._licao_neuralese(erro, causa, regra, prova)

        for tentativa in (1, 2):
            try:
                titulo, arquivos = self._gerar_arquivos(
                    corpo, feedback, licoes_extra,
                    licao_prova=(
                        _licao_retry if tentativa == 2 and licoes_extra
                        else None))
            except Exception as exc:
                _erro_ex = _erro_llm_sanitizado(exc)
                self.s["ultimo_erro_llm"] = _erro_ex
                if tentativa == 1:
                    feedback = ("- o gerador falhou antes da proposta (%s); "
                                "responda SOMENTE JSON valido com "
                                "{titulo, arquivos}" % _erro_ex)
                    continue
                self._comentar("Não consegui gerar arquivos válidos "
                               "pra essa tarefa (2 tentativas). Erro exato: "
                               + _erro_ex +
                               ". Nada foi criado; reformula ou "
                               "divide em fatia menor.", cid)
                return "tarefa_invalida"
            r = self.autonomia.propor(titulo, corpo[:500], arquivos)
            if r.get("ok"):
                if isinstance(self.s.get("tarefa_atual"), dict):
                    self.s["tarefa_atual"].update(
                        {"pr": r.get("pr"),
                         "pr_url": r.get("pr_url") or r.get("url"),
                         "branch": r.get("branch"), "titulo": titulo})
                self._comentar(
                    f"Tarefa construída: PR rascunho #{r.get('pr')} "
                    f"({r.get('pr_url') or r.get('url','')}), branch "
                    f"{r.get('branch')}. Aguardando revisão da "
                    "Muse/Manos; aprovado pela Muse mergeia sem CONFIRMAR. "
                    "Nada mergeado."
                    + ("\nLicao usada no retry, prova: " + _prova_licao
                       if _prova_licao else
                       ("\nLicao do retry NAO provada: " + _falha_licao
                        if _falha_licao else "")), cid)
                return "tarefa_pr"
            # Reprovou: devolve o erro estruturado pro LLM corrigir
            # 1x; fora_do_fluxo/sem_token não adianta repetir. A licao
            # em Neuralese entra ANTES do retry: a 2a tentativa ja le a
            # causa do erro (item 6, 15/12) e nao repete.
            feedback = formatar_erros_proposta(r)
            _res_licao = _grava_uma(
                erro="proposta reprovada: " + str(r.get("erro_codigo") or "erro"),
                causa="tentativa anterior falhou",
                regra="nao repetir o mesmo caminho; seguir o feedback",
                prova=feedback[:160])
            # Falha da licao aparece UMA vez, sanitizada: retorno
            # dict sem prova valida comenta na hora (PR #393, item 6);
            # _falha_licao fica so p/ None/nao-dict, que o #393 nao
            # cobre, e vai no comentario final. Nunca fonte/id crus
            # (prova invalida vazava no final) nem erro sem sanitizar.
            if _res_licao is None:
                _falha_licao = ("registrar_licao ausente ou levantou: %s"
                                % _erro_llm_sanitizado(Exception(
                                    str(self.s.get("ultimo_erro_licao")
                                        or "sem retorno"))))
            elif not isinstance(_res_licao, dict):
                _falha_licao = "retorno invalido: %s" % type(
                    _res_licao).__name__
            if isinstance(_res_licao, dict):
                _texto = _res_licao.get("neuralese")
                licoes_extra = (
                    _texto.strip()[:400] if isinstance(_texto, str) else "")
                _id = _res_licao.get("id")
                _fonte = _res_licao.get("fonte")
                if (_res_licao.get("ok") is True
                        and _fonte in ("r2", "b2")
                        and isinstance(_id, str)
                        and re.fullmatch(
                            r"LC-\d{8}-\d{6}-[0-9A-F]{4}", _id)
                        and licoes_extra):
                    _prova_licao = "ok=True fonte=%s id=%s" % (_fonte, _id)
                    _licao_retry = (_fonte, _id, licoes_extra)
                else:
                    self._comentar(
                        "Licao nao gravada no cofre antes do retry: "
                        "ok=%s erro=%s." % (
                            _res_licao.get("ok"),
                            _erro_llm_sanitizado(
                                Exception(str(
                                    _res_licao.get("erro") or "-")))),
                        cid)
            if r.get("erro_codigo") not in ("testes_estaticos",
                                            "regressao_arquivo", None):
                break
        if isinstance(self.s.get("tarefa_atual"), dict):
            self.s["tarefa_atual"]["detalhe"] = feedback[:500]
        _suf_licao = ("\nLicao usada no retry, prova: " + _prova_licao
                      if _prova_licao else
                      ("\nLicao do retry NAO provada: " + _falha_licao
                       if _falha_licao else ""))
        self._comentar("Não consegui abrir a proposta. Erros exatos:\n"
                       + feedback + "\nNada foi aplicado." + _suf_licao, cid)
        _grava_uma(
            erro="proposta nao abriu (arquivo/escopo/testes)", causa="tarefa_erro",
            regra="ler a main antes de propor; preservar arquivo existente",
            prova=feedback[:160])
        return "tarefa_erro"

    # -- poll leve ------------------------------------------------------
    @staticmethod
    def _idade_s(comentario: dict, agora: float):
        """Idade pelo created_at do GitHub; None se ausente/ilegível."""
        bruto = str(comentario.get("created_at") or "")
        try:
            from datetime import datetime, timezone
            dt = datetime.strptime(bruto, "%Y-%m-%dT%H:%M:%SZ")
            return agora - dt.replace(tzinfo=timezone.utc).timestamp()
        except Exception:
            return None

    def _buscar_comentarios(self) -> list:
        """TODAS as paginas da issue (per_page=100, teto 20 paginas).

        A API de comentarios de issue ignora sort/direction: o poll
        antigo (per_page=30&direction=desc) lia os 30 mais antigos
        pra sempre; com a issue >100 comentarios as chamadas recentes
        (pagina 2) nunca chegavam — watermark preso, novos=0
        (13/12 17:14). Para quando a pagina vem curta ou sem id novo
        (adapter que ja devolve tudo de uma vez nao duplica)."""
        todos, vistos = [], set()
        for pagina in range(1, 21):
            lote = self.api(
                "GET", f"/issues/{ISSUE}/comments"
                       f"?per_page=100&page={pagina}", None) or []
            if not isinstance(lote, list):
                break
            novos = [c for c in lote if isinstance(c, dict)
                     and c.get("id") not in vistos]
            for c in novos:
                vistos.add(c.get("id"))
            todos.extend(novos)
            if len(lote) < 100 or not novos:
                break
        todos.sort(key=lambda c: c.get("id", 0))
        return todos

    def _pendentes(self, comentarios, agora) -> list:
        """Chamadas endereçadas SEM resposta, qualquer idade.

        Respondida = id em processados, OU "(ref #157/<id>)" num post
        **Zeus:** posterior, OU post **Zeus:** legado (sem ref) posterior
        (compat: resposta antiga cobre o que veio antes dela; post
        direto marcado "(ref direto)" nao cobre nada). Backoff de
        falho respeitado. Storage perdido nao perde chamada: a
        propria issue e a prova."""
        refs, legado_ate = set(), 0
        for c in comentarios:
            corpo = c.get("body") or ""
            if assinatura(corpo) == "Zeus":
                if _REF_ACK.search(corpo):
                    continue  # ack nao responde a chamada
                refs.update(int(x) for x in _REF.findall(corpo))
                if not _REF_QUALQUER.search(corpo):
                    legado_ate = max(legado_ate, c.get("id", 0))
        fora = []
        for c in comentarios:
            cid = c.get("id", 0)
            corpo = c.get("body") or ""
            _falho = (self.s.get("falhos") or {}).get(str(cid)) or {}
            if (cid not in self.s["processados"]
                    and cid not in refs
                    and cid > legado_ate
                    and float(_falho.get("proxima") or 0) <= agora
                    and assinatura(corpo) != "Zeus"
                    and enderecado_ao_zeus(corpo)):
                fora.append(c)
        fora.sort(key=lambda c: c.get("id", 0))
        return fora

    def poll(self, forcar: bool = False) -> dict:
        agora = self.relogio()
        if not self.s.get("primeiro_poll"):
            self.s["primeiro_poll"] = agora
        if not forcar and agora - self.s["ultimo_poll"] < self.intervalo_atual():
            return {"pulou": "intervalo", "intervalo_s": self.intervalo_atual()}
        self.s["ultimo_poll"] = agora
        comentarios = self._buscar_comentarios()
        wm_antes = self.s["watermark"]
        pendentes = self._pendentes(comentarios, agora)
        # CAUSA RAIZ 13/12 17:19-17:27: watermark salvo antigo
        # (7627412409) => 92 comentarios "novos" na frente das 3
        # chamadas, teto 3/ciclo processando os MAIS VELHOS primeiro
        # = 31 polls (~31min) ate alcancar a pagina 2; restart com
        # storage nao salvo recomecava a fila. Agora SO chamada
        # enderecada pendente consome cota; o resto e ignorado em
        # massa e o watermark salta pro fim no mesmo poll.
        # Chamada NOVA primeiro (14/12 12:00-12:07): backlog antigo
        # (14 pendentes) processado do mais velho bloqueou a chamada
        # nova 7703319526 por varios ciclos de 5min. Pendente de
        # qualquer idade continua recuperado (decisao 13/12), mas
        # drena DEPOIS do fresco -- nunca na frente dele.
        pendentes.sort(key=lambda c: c.get("id", 0), reverse=True)
        lote = pendentes[:MAX_POR_CICLO]
        lote.sort(key=_prioridade_lote)
        feitos = self._processar_lote(lote)
        if comentarios:
            self.s["watermark"] = max(
                self.s["watermark"],
                max(c.get("id", 0) for c in comentarios))
        restantes = ([c.get("id", 0) for c in pendentes[len(lote):]]
                     + list(self.s.pop("_adiadas", [])))
        falhos = self.s.get("falhos") or {}
        self.s["pendentes_ultimo"] = (
            restantes + [int(k) for k in falhos])
        # detalhe p/ status determinístico (texto/autor reais)
        _por_id = {c.get("id", 0): c for c in comentarios}
        self.s["pendentes_detalhe"] = [
            {"id": i, "autor": assinatura(
                (_por_id.get(i) or {}).get("body") or ""),
             "texto": _resumo_chamada(
                (_por_id.get(i) or {}).get("body") or "")}
            for i in self.s["pendentes_ultimo"] if i in _por_id]
        self.s["inicializado"] = True
        res = {"novos": sum(1 for c in comentarios
                            if c.get("id", 0) > wm_antes),
               "pendentes": len(pendentes),
               "recuperados": sum(1 for c in pendentes
                                  if c.get("id", 0) <= wm_antes),
               "processados": feitos,
               "restantes": restantes,
               "falhos": {k: v.get("erro") for k, v in falhos.items()},
               "ultimo_erro": self.s.get("ultimo_erro"),
               "watermark": self.s["watermark"]}
        self.s["ultimo_resultado"] = res
        return res

    def _processar_lote(self, lote: list) -> list:
        feitos = []
        pesadas = 0
        self.s["_adiadas"] = []
        for c in lote:
            _corpo = (c.get("body") or "")[:MAX_CHARS_COMENTARIO]
            if (_eh_tarefa_codigo(_corpo)
                    and not _eh_persistencia_licao(_corpo)
                    and not acao_proibida(_corpo)
                    and not pergunta_status_equipe(_corpo)):
                pesadas += 1
                if pesadas > MAX_PESADAS_POR_CICLO:
                    # Ack rapido e adia: proximo poll em 30s pega.
                    try:
                        self._ack(c.get("id", 0))
                    except Exception:
                        pass
                    self.s["_adiadas"].append(c.get("id", 0))
                    feitos.append("adiada_pesada")
                    continue
            cid = c.get("id", 0)
            try:
                feitos.append(self.processar(c))
                # sucesso limpa falho/tentativas da chamada
                (self.s.get("falhos") or {}).pop(str(cid), None)
                (self.s.get("tentativas") or {}).pop(str(cid), None)
                self.s.pop("ultimo_erro", None)
            except Exception as exc:
                # Erro (ex.: POST 403 sem Issues:write) NUNCA marca
                # processado: chamada continua pendente, backoff por
                # comentario (60/120/180/240/300s), erro EXATO em
                # ultimo_erro/falhos pro status mostrar sem chute.
                tent = self.s.setdefault("tentativas", {})
                tent[str(cid)] = int(tent.get(str(cid), 0)) + 1
                self.s["ultimo_erro"] = f"{type(exc).__name__}: {exc}"[:300]
                feitos.append(f"erro:{type(exc).__name__}")
                falhos = self.s.setdefault("falhos", {})
                falhos[str(cid)] = {
                    "n": tent[str(cid)],
                    "erro": self.s["ultimo_erro"],
                    "proxima": self.relogio() + min(
                        300, 60 * tent[str(cid)])}
                continue
        return feitos

