# -*- coding: utf-8 -*-
"""ZEUS :: CONECTORES (item 31, fatia 1) — catálogo puro para a aba lateral.

Este módulo NÃO lê segredos, NÃO faz rede e NÃO importa o app/bot.
Ele só descreve os conectores conhecidos do repo e calcula o status
("conectado" ou "não conectado") a partir de um callable `tem_chave(nome)`
que devolve SÓ booleano. Nenhum valor de segredo entra, sai ou é logado:
apenas nomes de chaves e booleanos.

Regra da Muse (issue #157): plugin no CHAT nunca; no APP e no Telegram
sim. O app mostra a aba lateral de conectores, o status e a ação.

Fatia 2 (Telegram): funções puras para detectar o comando "plugin",
formatar a lista, interpretar a escolha (número ou nome) e montar o
passo de conexão. Nenhuma delas lê ambiente, faz rede ou vê segredo.
"""
import re
import unicodedata

# Chave do token OAuth do Google no cofre (mesma allowlist do
# zeus_google_auth.CHAVE_TOKEN_B2). Só o nome, nunca o conteúdo.
CHAVE_TOKEN_GOOGLE = "memoria/google_token.json"
CHAVE_TOKEN_SPOTIFY = "memoria/spotify_token.json"

CONECTORES = (
    {
        "id": "google",
        "nome": "Google (Gmail, Calendar, Chat)",
        "descricao": "Ler Gmail e agenda e criar eventos com confirmação.",
        "chaves": (
            ("GOOGLE_OAUTH_CLIENT_ID",),
            ("GOOGLE_OAUTH_CLIENT_SECRET",),
        ),
        "requer_token": True,
        "token_estrito": True,
        "chave_token": CHAVE_TOKEN_GOOGLE,
        "cartao_oauth": True,
        "link": "https://console.cloud.google.com/apis/credentials",
        "instrucao": (
            "Clique em Gerar link de autorização e abra o link para escolher "
            "sua conta Google e liberar o acesso. O link vale por 10 minutos."
        ),
        "detalhe_conectado": "Conta Google autorizada.",
    },
    {
        "id": "spotify",
        "nome": "Spotify",
        "descricao": "Tocar músicas e consultar playlists.",
        "chaves": (
            ("SPOTIFY_CLIENT_ID",),
            ("SPOTIFY_CLIENT_SECRET",),
        ),
        "opcionais": ("SPOTIFY_REDIRECT_URI",),
        "requer_token": True,
        "chave_token": CHAVE_TOKEN_SPOTIFY,
        "token_legado": "SPOTIFY_REFRESH_TOKEN",
        "token_estrito": True,
        "cartao_oauth": True,
        "link": "https://developer.spotify.com/dashboard",
        "instrucao": (
            "Clique em Conectar Spotify, autorize no login oficial e "
            "pronto: fica salvo no Zeus automaticamente."
        ),
        "detalhe_conectado": "Conta Spotify autorizada.",
    },
    {
        "id": "telegram",
        "nome": "Telegram",
        "descricao": "Bot do Zeus no Telegram.",
        "chaves": (
            ("TELEGRAM_BOT_TOKEN",),
            ("TELEGRAM_CHAT_ID",),
        ),
        "link": "https://t.me/BotFather",
        "instrucao": (
            "No BotFather crie ou abra o bot e copie o token. Depois envie "
            "uma mensagem para o bot e copie o seu chat_id."
        ),
    },
    {
        "id": "github",
        "nome": "GitHub",
        "descricao": "Ler repositórios, issues e pull requests.",
        "chaves": (
            ("GITHUB_TOKEN", "GITHUB_API_KEY"),
        ),
        "link": "https://github.com/settings/tokens",
        "instrucao": (
            "Crie um token de acesso no GitHub e salve como GITHUB_TOKEN "
            "(ou GITHUB_API_KEY) nos Secrets."
        ),
    },
    {
        "id": "tavily",
        "nome": "Tavily (busca na web)",
        "descricao": "Busca na web com a API da Tavily.",
        "chaves": (
            ("TAVILY_API_KEY",),
        ),
        "link": "https://app.tavily.com",
        "instrucao": (
            "Entre na Tavily, copie sua API Key e salve como TAVILY_API_KEY "
            "nos Secrets."
        ),
    },
    {
        "id": "clima",
        "nome": "Clima (Open-Meteo)",
        "descricao": "Previsão do tempo pública, sem chave.",
        "chaves": (),
        "link": "https://open-meteo.com",
        "instrucao": "",
        "detalhe_conectado": "Público: não precisa de chave.",
    },
    {
        "id": "memoria_b2",
        "nome": "Memória B2 (Backblaze)",
        "descricao": "Cofre de memória e arquivos no Backblaze B2.",
        "chaves": (
            ("B2_KEY_ID",),
            ("B2_APP_KEY", "B2_APPLICATION_KEY"),
            ("B2_BUCKET", "B2_BUCKET_NAME"),
        ),
        "link": "https://www.backblaze.com/cloud-storage",
        "instrucao": (
            "No Backblaze B2 crie uma Application Key e copie Key ID, "
            "Application Key e o nome do bucket."
        ),
    },
    {
        "id": "r2",
        "nome": "R2 (Cloudflare)",
        "descricao": "Espelho de arquivos no Cloudflare R2.",
        "chaves": (
            ("R2_ACCOUNT_ID",),
            ("R2_ACCESS_KEY_ID",),
            ("R2_SECRET_ACCESS_KEY",),
            ("R2_BUCKET",),
        ),
        "link": "https://dash.cloudflare.com",
        "instrucao": (
            "No painel Cloudflare R2 copie Account ID, Access Key ID, "
            "Secret Access Key e o nome do bucket."
        ),
    },
    {
        "id": "slack",
        "nome": "Slack (sala da equipe)",
        "descricao": "Sala da equipe, canal #zeus.",
        "chaves": (
            ("SLACK_BOT_TOKEN",),
            ("SLACK_CHANNEL_ID",),
        ),
        "opcionais": ("SLACK_APP_TOKEN",),
        "link": "https://api.slack.com/apps",
        "instrucao": (
            "No Slack, abra api.slack.com/apps, crie ou abra o app da equipe "
            "e copie o Bot Token. Copie tambem o ID do canal #zeus."
        ),
    },
    {
        "id": "tiktok",
        "nome": "TikTok",
        "descricao": "Videos curtos, perfil e quem voce segue.",
        "chaves": (
            ("TIKTOK_CLIENT_KEY",),
            ("TIKTOK_CLIENT_SECRET",),
        ),
        "opcionais": ("TIKTOK_REDIRECT_URI",),
        "link": "https://developers.tiktok.com",
        "instrucao": (
            "No TikTok for Developers crie um app e copie Client Key e "
            "Client Secret. A revisao do app pelo TikTok leva de dias a "
            "duas semanas."
        ),
    },
    {
        "id": "linkedin",
        "nome": "LinkedIn",
        "descricao": "Trabalho, contatos e vagas.",
        "chaves": (
            ("LINKEDIN_CLIENT_ID",),
            ("LINKEDIN_CLIENT_SECRET",),
        ),
        "opcionais": ("LINKEDIN_REDIRECT_URI",),
        "link": "https://developer.linkedin.com",
        "instrucao": (
            "No LinkedIn Developers crie um app e copie Client ID e "
            "Client Secret."
        ),
    },
    {
        "id": "ze_delivery",
        "nome": "Ze Delivery",
        "descricao": "Bebida gelada entregue em casa.",
        "chaves": (
            ("ZE_DELIVERY_TOKEN",),
        ),
        "link": "https://ze.delivery",
        "instrucao": (
            "Sem API publica confirmada: fica nao conectado ate haver "
            "credencial ou parceria. Depois salve o token como "
            "ZE_DELIVERY_TOKEN nos Secrets."
        ),
    },
)


def _flag(tem_chave, nome):
    """Chama tem_chave(nome) e devolve SÓ booleano. Nunca guarda valor."""
    try:
        return bool(tem_chave(nome))
    except Exception:
        return False


def _nomes_chaves(conector):
    """Lista achatada dos nomes de chaves (obrigatórias + opcionais)."""
    nomes = []
    for grupo in conector.get("chaves", ()):
        for nome in grupo:
            if nome not in nomes:
                nomes.append(nome)
    for nome in conector.get("opcionais", ()):
        if nome not in nomes:
            nomes.append(nome)
    return nomes


def conector_conectado(conector, tem_chave, tem_token=None):
    """True quando todas as chaves obrigatórias estão presentes.

    Para conector com `requer_token` (Google), também exige o token
    quando `tem_token` é informado. Sem `tem_token`, vale só a presença
    das chaves obrigatórias. Devolve sempre bool.
    """
    for grupo in conector.get("chaves", ()):
        if not any(_flag(tem_chave, nome) for nome in grupo):
            return False
    if conector.get("requer_token"):
        legado = conector.get("token_legado")
        if legado and _flag(tem_chave, legado):
            return True
        if not callable(tem_token):
            return not conector.get("token_estrito")
        if not _flag(tem_token,
                     conector.get("chave_token") or CHAVE_TOKEN_GOOGLE):
            return False
    return True


def token_existe_cached(cache, chave, listar_fn, agora, ttl=300.0):
    """True se a chave existe no cofre, com cache de sessão.

    Usa só NOMES: `listar_fn(chave)` devolve uma lista de tuplas
    `(nome, tamanho)` (como `zf_b2_list_v2`). Nunca baixa conteúdo.
    `cache[chave]` guarda `[agora, existe]`. Devolve sempre bool.
    """
    try:
        if chave in cache:
            ts, existe = cache[chave][0], bool(cache[chave][1])
            if agora - ts < ttl:
                return existe
        itens = listar_fn(chave) or []
        existe = False
        for item in itens:
            try:
                nome = item[0]
                tamanho = item[1] if len(item) > 1 else 0
            except Exception:
                continue
            # {} (state consumido/marcador vazio, 2 bytes) nao e token:
            # existencia sem conteudo nao pode virar "conectado".
            if nome == chave and int(tamanho or 0) > 2:
                existe = True
                break
        cache[chave] = [agora, bool(existe)]
        return bool(existe)
    except Exception:
        return False


def listar_conectores(tem_chave, tem_token=None):
    """Devolve a lista de conectores com status e ação.

    Entrada: `tem_chave(nome) -> bool` e, opcionalmente,
    `tem_token(nome_chave) -> bool`. Saída: só nomes, textos fixos e
    booleanos — nunca valor de segredo.
    """
    itens = []
    for conector in CONECTORES:
        conectado = conector_conectado(conector, tem_chave, tem_token=tem_token)
        itens.append({
            "id": conector["id"],
            "nome": conector["nome"],
            "descricao": conector["descricao"],
            "conectado": bool(conectado),
            "acao": "conectado" if conectado else "Conectar",
            "chaves_nomes": _nomes_chaves(conector),
            "instrucao": conector.get("instrucao", ""),
            "link": conector.get("link", ""),
            "detalhe_conectado": conector.get("detalhe_conectado", ""),
            "cartao_oauth": bool(conector.get("cartao_oauth")),
        })
    return itens


def _normalizar(texto):
    """Minúsculas, sem acento, espaços únicos, sem pontuação nas pontas."""
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = " ".join(t.split())
    return t.strip(" .!?:;,")


def detectar_pedido_plugin(texto):
    """True só para o comando exato: plugin/plugins/conector/conectores,
    opcionalmente com prefixo "zeus ". Frase comum devolve False."""
    n = _normalizar(texto)
    if not n:
        return False
    n = re.sub(r"^zeus[,:]?\s+", "", n)
    return n in ("plugin", "plugins", "conector", "conectores")


def formatar_lista_conectores(itens):
    """Mensagem curta em pt-BR com todos os conectores numerados.

    Conectado aparece como "conectada"; não conectado como "não
    conectado". Usa só id/nome/conectado — nunca valor de segredo."""
    linhas = ["🔌 Conectores disponíveis:"]
    for i, item in enumerate(itens or [], 1):
        nome = str(item.get("nome") or item.get("id") or "?")
        estado = "conectada" if item.get("conectado") else "não conectado"
        linhas.append("%d. %s — %s" % (i, nome, estado))
    if not (itens or []):
        linhas.append("Nenhum conector disponível agora.")
    linhas.append("")
    linhas.append("Responda com o nome ou o número para conectar.")
    return "\n".join(linhas)


def _resultado_escolha(item):
    return {
        "id": item.get("id"),
        "nome": item.get("nome"),
        "conectado": bool(item.get("conectado")),
    }


def interpretar_escolha(texto, itens):
    """Interpreta a resposta do dono: número (1..N) ou nome do conector.

    Devolve {"id", "nome", "conectado"} ou None. Não abre passo de
    reconexão de conectado — só informa que já está conectada."""
    n = _normalizar(texto)
    itens = list(itens or [])
    if not n or not itens:
        return None
    if re.fullmatch(r"\d{1,2}", n):
        idx = int(n)
        if 1 <= idx <= len(itens):
            return _resultado_escolha(itens[idx - 1])
        return None
    for item in itens:
        nome = str(item.get("nome") or "")
        cid = str(item.get("id") or "")
        candidatos = {
            _normalizar(cid),
            _normalizar(cid.replace("_", " ")),
            _normalizar(nome),
            _normalizar(nome.split("(")[0]),
        }
        candidatos.discard("")
        if n in candidatos:
            return _resultado_escolha(item)
    return None


def montar_passo_conector(item, tem_chave, url_google=None, erro_google=None):
    """Texto do passo de conexão de UM conector, sem segredo.

    Conectado -> avisa que já está conectada e não oferece reconectar.
    Google -> link OAuth (10 min) ou aviso de chaves faltando.
    Outros -> instrução, nomes das chaves e link do provedor.
    """
    item = item or {}
    nome = str(item.get("nome") or item.get("id") or "Conector")
    if item.get("conectado"):
        return ("O conector %s já está conectada. "
                "Não precisa reconectar." % nome)
    cid = item.get("id")
    if cid == "google":
        link = str(item.get("link") or
                   "https://console.cloud.google.com/apis/credentials")
        tem_id = _flag(tem_chave, "GOOGLE_OAUTH_CLIENT_ID")
        tem_secret = _flag(tem_chave, "GOOGLE_OAUTH_CLIENT_SECRET")
        if not (tem_id and tem_secret):
            return ("Para conectar o Google, falta configurar nos Secrets: "
                    "GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET.\n"
                    "Página do provedor: %s" % link)
        if url_google:
            return ("Para conectar o Google, abra o link de autorização:\n"
                    "%s\n"
                    "O link vale por 10 minutos. Depois de autorizar, a conta "
                    "fica marcada como conectada." % url_google)
        if erro_google:
            return ("Não consegui gerar o link de autorização do Google "
                    "agora: %s" % erro_google)
        return "Não consegui gerar o link de autorização do Google agora."
    if cid == "spotify":
        return ("Para conectar o Spotify, abra o app do Zeus, menu (=), "
                "Conectores, e clique em Conectar Spotify: login oficial, "
                "autoriza e volta conectado, salvo automaticamente. "
                "não envie senha nem token aqui.\n"
                "Página do provedor: https://developer.spotify.com/dashboard")
    linhas = []
    instrucao = str(item.get("instrucao") or "").strip()
    if instrucao:
        linhas.append(instrucao)
    chaves = list(item.get("chaves_nomes") or [])
    if chaves:
        linhas.append("Chaves necessárias (só nomes): " + ", ".join(chaves))
    linhas.append("Configure as chaves nos Secrets do app; "
                  "não envie senha nem token aqui.")
    link = str(item.get("link") or "").strip()
    if link:
        linhas.append("Página do provedor: " + link)
    return "\n".join(linhas)
