# -*- coding: utf-8 -*-
"""ZEUS :: CONECTORES (item 31, fatia 1) — catálogo puro para a aba lateral.

Este módulo NÃO lê segredos, NÃO faz rede e NÃO importa o app/bot.
Ele só descreve os conectores conhecidos do repo e calcula o status
("conectado" ou "não conectado") a partir de um callable `tem_chave(nome)`
que devolve SÓ booleano. Nenhum valor de segredo entra, sai ou é logado:
apenas nomes de chaves e booleanos.

Regra da Muse (issue #157): plugin no CHAT nunca; no APP e no Telegram
sim. O app mostra a aba lateral de conectores, o status e a ação.
"""

# Chave do token OAuth do Google no cofre (mesma allowlist do
# zeus_google_auth.CHAVE_TOKEN_B2). Só o nome, nunca o conteúdo.
CHAVE_TOKEN_GOOGLE = "memoria/google_token.json"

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
            ("SPOTIFY_REFRESH_TOKEN",),
        ),
        "opcionais": ("SPOTIFY_REDIRECT_URI",),
        "link": "https://developer.spotify.com/dashboard",
        "instrucao": (
            "No Spotify Developer Dashboard crie um app, copie Client ID e "
            "Client Secret e gere um Refresh Token com o login da sua conta."
        ),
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
        if callable(tem_token) and not _flag(tem_token, CHAVE_TOKEN_GOOGLE):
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
            except Exception:
                continue
            if nome == chave:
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
        })
    return itens
