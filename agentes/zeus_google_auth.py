"""
ZEUS :: GOOGLE AUTH (OAuth 2.0) — Gmail + Google Calendar, só leitura
e criação de evento com confirmação.

O que este módulo FAZ:
- Gera a URL de autorização do Google (authorization code flow).
- Troca o código por access_token + refresh_token.
- Renova o access_token sozinho quando expira (refresh token).
- Guarda o token no B2 (chave allowlist `memoria/google_token.json`),
  NUNCA no repo, nunca em log.
- Revoga o token (Google + marca como revogado no B2).

O que este módulo NÃO FAZ (de propósito):
- Não envia nem apaga e-mail (não existe esse código aqui).
- Não edita nem apaga evento de agenda (só o módulo de calendário
  cria, e só com confirmação do Danilo no chat).
- Não pede escopo acima do mínimo. Escopos EXATOS (nunca mais):
  * https://www.googleapis.com/auth/gmail.readonly
  * https://www.googleapis.com/auth/calendar.readonly
  * https://www.googleapis.com/auth/calendar.events  (só para CRIAR;
    o módulo nunca chama update/delete, então na prática só insert)
- Não guarda client_id/client_secret aqui: eles vêm de segredos
  (Streamlit secrets no app, variáveis de ambiente no bot).

Dependências: stdlib + `requests` (já no requirements.txt).
Nenhum import do repo no topo: segredos e B2 chegam por adaptadores
injetados, no mesmo molde dos módulos do cérebro nativo.

Fluxo (o Danilo clica; a Muse não pode clicar por ele):
1. Bot/app gera a URL e manda no chat.
2. Danilo clica, escolhe a conta Google e autoriza.
3. O Google devolve para o app Streamlit (`?code=...&state=...`).
4. O app troca o código pelo token e grava no B2.
5. Bot e app passam a ler Gmail/agenda com esse token.

Caveat honesto (Google): com o app OAuth em modo "Testing", o
refresh token expira em 7 dias e o Danilo autoriza de novo (1 clique).
Publicar o app remove o prazo, mas exige verificação do Google para
escopos sensíveis (gmail.readonly e calendar.* são sensíveis).
Detalhes em SETUP-GMAIL-CALENDAR.md.
"""

import hashlib
import json
import secrets as _secrets
import time
import urllib.parse

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

ESCOPO_GMAIL_LEITURA = "https://www.googleapis.com/auth/gmail.readonly"
ESCOPO_CALENDARIO_LEITURA = "https://www.googleapis.com/auth/calendar.readonly"
ESCOPO_CALENDARIO_EVENTOS = "https://www.googleapis.com/auth/calendar.events"

# Conjunto EXATO. Nada acima disso. Se o Google devolver menos escopos
# na troca do código, a autorização é recusada (ver _validar_escopos).
ESCOPOS = (
    ESCOPO_GMAIL_LEITURA,
    ESCOPO_CALENDARIO_LEITURA,
    ESCOPO_CALENDARIO_EVENTOS,
)

URL_AUTORIZACAO = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_REVOGAR = "https://oauth2.googleapis.com/revoke"

CHAVE_TOKEN_B2 = "memoria/google_token.json"
CHAVE_STATE_B2 = "memoria/google_oauth_state.json"
TOKEN_TETO_BYTES = 4 * 1024
STATE_TETO_BYTES = 1 * 1024
STATE_TTL_SEG = 10 * 60  # o link de autorização vale 10 min
TOKEN_MARGEM_SEG = 120  # renova 2 min antes de expirar

ERRO_NAO_CONECTADO = (
    "O Google ainda não está conectado ao Zeus. Diga 'conectar google' "
    "que eu te mando o link de autorização."
)
ERRO_SEM_CREDENCIAL = (
    "Falta a credencial OAuth do Google (GOOGLE_OAUTH_CLIENT_ID / "
    "GOOGLE_OAUTH_CLIENT_SECRET) nos segredos do app ou do bot. "
    "Veja SETUP-GMAIL-CALENDAR.md."
)


def _limpar_erro(exc, limite=200):
    """Mensagem de erro sem nenhum valor sensível (nunca inclui token)."""
    try:
        return str(exc)[:limite]
    except Exception:
        return "erro desconhecido"


def _http_post_padrao(url, data=None, timeout=30):
    import requests

    return requests.post(url, data=data, timeout=timeout)


def _http_get_padrao(url, params=None, headers=None, timeout=30):
    import requests

    return requests.get(url, params=params, headers=headers, timeout=timeout)


URL_PERFIL_GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"


# ---------------------------------------------------------------------------
# URL de autorização + troca de código
# ---------------------------------------------------------------------------

def gerar_state():
    """State aleatório anti-CSRF (comparado no callback)."""
    return _secrets.token_urlsafe(24)


def gerar_url_autorizacao(client_id, redirect_uri, state=None):
    """Devolve (url, state). Nunca inclui segredo na URL."""
    state = state or gerar_state()
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(ESCOPOS),
        "access_type": "offline",  # sem isso o Google não devolve refresh_token
        "prompt": "consent",  # garante refresh_token mesmo se já autorizou antes
        "include_granted_scopes": "true",
        "state": state,
    }
    url = URL_AUTORIZACAO + "?" + urllib.parse.urlencode(params)
    return url, state


def _validar_escopos(devolvidos):
    """O Google devolveu TODOS os escopos pedidos? Se faltar um, recusa."""
    if isinstance(devolvidos, str):
        devolvidos = set(devolvidos.split())
    else:
        devolvidos = set(devolvidos or [])
    faltando = [e for e in ESCOPOS if e not in devolvidos]
    return faltando


def trocar_codigo(http_post, client_id, client_secret, code, redirect_uri,
                  agora=None):
    """Troca o código de autorização por access + refresh token.

    http_post: função (url, data, timeout) -> resposta com .status_code
    e .json(). Retorna {"ok": True, "token": {...}} ou
    {"ok": False, "erro": "..."}. Nunca inclui o token no erro.
    """
    agora = agora if agora is not None else time.time()
    try:
        resp = http_post(URL_TOKEN, data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }, timeout=30)
    except Exception as exc:
        return {"ok": False, "erro": "Não consegui falar com o Google: %s"
                % _limpar_erro(exc)}
    try:
        dados = resp.json()
    except Exception:
        return {"ok": False, "erro": "O Google respondeu algo que não entendi."}
    if resp.status_code != 200 or "access_token" not in dados:
        detalhe = str(dados.get("error_description") or dados.get("error") or
                      ("HTTP %s" % resp.status_code))[:120]
        return {"ok": False, "erro": "O Google recusou o código: %s" % detalhe}
    if "refresh_token" not in dados:
        return {"ok": False,
                "erro": ("O Google não devolveu refresh_token. Autorize de novo "
                         "pelo link (ele pede consentimento para acesso offline).")}
    faltando = _validar_escopos(dados.get("scope", ""))
    if faltando:
        return {"ok": False,
                "erro": ("O Google devolveu menos permissão do que pedi "
                         "(faltou: %s). Autorize de novo marcando tudo."
                         % ", ".join(faltando))}
    token = {
        "access_token": dados["access_token"],
        "refresh_token": dados["refresh_token"],
        "token_type": dados.get("token_type", "Bearer"),
        "expires_at": agora + int(dados.get("expires_in", 3600)),
        "scopes": list(ESCOPOS),
        "email": "",
        "obtido_em": agora,
    }
    return {"ok": True, "token": token}


def atualizar_access_token(http_post, client_id, client_secret, refresh_token,
                           agora=None):
    """Renova o access_token com o refresh_token. Mesma forma de retorno."""
    agora = agora if agora is not None else time.time()
    try:
        resp = http_post(URL_TOKEN, data={
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
        }, timeout=30)
    except Exception as exc:
        return {"ok": False, "erro": "Não consegui falar com o Google: %s"
                % _limpar_erro(exc)}
    try:
        dados = resp.json()
    except Exception:
        return {"ok": False, "erro": "O Google respondeu algo que não entendi."}
    if resp.status_code != 200 or "access_token" not in dados:
        detalhe = str(dados.get("error_description") or dados.get("error") or
                      ("HTTP %s" % resp.status_code))[:120]
        return {"ok": False,
                "erro": "Não consegui renovar o acesso (%s). Diga 'conectar "
                        "google' para autorizar de novo." % detalhe}
    token = {
        "access_token": dados["access_token"],
        "refresh_token": dados.get("refresh_token") or refresh_token,
        "token_type": dados.get("token_type", "Bearer"),
        "expires_at": agora + int(dados.get("expires_in", 3600)),
        "scopes": list(ESCOPOS),
        "email": "",
        "obtido_em": agora,
    }
    return {"ok": True, "token": token}


def revogar_no_google(http_post, token):
    """Revoga o token no Google. Retorna {"ok": bool, "erro": ...}."""
    for valor in (token.get("refresh_token") or "",
                  token.get("access_token") or ""):
        if not valor:
            continue
        try:
            resp = http_post(URL_REVOGAR, data={"token": valor}, timeout=30)
        except Exception as exc:
            return {"ok": False, "erro": "Não consegui falar com o Google: %s"
                    % _limpar_erro(exc)}
        if resp.status_code == 200:
            return {"ok": True}
        return {"ok": False, "erro": "O Google recusou a revogação."}
    return {"ok": False, "erro": "Não havia token para revogar."}


# ---------------------------------------------------------------------------
# Cofre do token (B2, via adaptadores injetados)
# ---------------------------------------------------------------------------

class CofreToken:
    """Lê/grava o token no B2. b2_get(chave) -> bytes|None;
    b2_put(chave, bytes) -> bool. Nunca loga o conteúdo."""

    def __init__(self, b2_get, b2_put):
        self._get = b2_get
        self._put = b2_put

    def carregar(self):
        """Devolve o dict do token ou None (ausente/corrompido/revogado)."""
        try:
            bruto = self._get(CHAVE_TOKEN_B2)
        except Exception:
            return None
        if not bruto:
            return None
        try:
            dados = json.loads(bruto.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(dados, dict) or dados.get("revogado"):
            return None
        if not dados.get("access_token") or not dados.get("refresh_token"):
            return None
        if set(dados.get("scopes") or []) != set(ESCOPOS):
            # Token de outra autorização/escopo: não usar.
            return None
        return dados

    def salvar(self, token):
        try:
            corpo = json.dumps(token, ensure_ascii=False).encode("utf-8")
        except Exception:
            return False
        if len(corpo) > TOKEN_TETO_BYTES:
            return False
        try:
            return bool(self._put(CHAVE_TOKEN_B2, corpo))
        except Exception:
            return False

    def marcar_revogado(self, agora=None):
        """Apaga o token útil sem apagar o arquivo: grava um marcador
        inerte (o B2 não tem 'delete' por este caminho)."""
        agora = agora if agora is not None else time.time()
        try:
            corpo = json.dumps({"revogado": True, "revogado_em": agora},
                               ensure_ascii=False).encode("utf-8")
            return bool(self._put(CHAVE_TOKEN_B2, corpo))
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Cliente de autenticação (o que bot e app usam)
# ---------------------------------------------------------------------------

class ClienteGoogleAuth:
    """Orquestra OAuth para bot e app.

    secret_get(nome): str — app usa _secret, bot usa os.getenv.
    b2_get/b2_put: adaptadores do cofre B2.
    http_post: injetável (testes usam falso)."""

    def __init__(self, secret_get, b2_get, b2_put, http_post=None,
                 http_get=None, agora=None):
        self._secret_get = secret_get
        self._cofre = CofreToken(b2_get, b2_put)
        self._http_post = http_post or _http_post_padrao
        self._http_get = http_get or _http_get_padrao
        self._agora = agora or time.time
        self._cache = None  # token em memória (evita ler o B2 toda hora)

    # -- credenciais do cliente OAuth (nunca no repo, nunca em log) --
    def _credenciais(self):
        cid = (self._secret_get("GOOGLE_OAUTH_CLIENT_ID") or "").strip()
        csec = (self._secret_get("GOOGLE_OAUTH_CLIENT_SECRET") or "").strip()
        if not cid or not csec:
            return None, None
        return cid, csec

    # -- status --
    def status(self):
        """{"conectado": bool, "email": str, "expira_em": float|None,
        "mensagem": str} — nunca inclui token. Usa o cache em memória
        quando já carregado (evita ler o B2 a cada chamada)."""
        token = self._cache
        if token is None or token.get("revogado"):
            token = self._cofre.carregar()
            self._cache = token
        if token is None:
            return {"conectado": False, "email": "",
                    "expira_em": None, "mensagem": ERRO_NAO_CONECTADO}
        email = token.get("email") or "sua conta Google"
        return {"conectado": True, "email": email,
                "expira_em": token.get("expires_at"),
                "mensagem": "Google conectado como %s." % email}

    def conectado(self):
        return self.status()["conectado"]

    # -- autorização --
    def url_autorizacao(self, redirect_uri):
        """(url, state) para mandar no chat. Sem credencial, erro honesto."""
        cid, _ = self._credenciais()
        if not cid:
            return None, None, ERRO_SEM_CREDENCIAL
        url, state = gerar_url_autorizacao(cid, redirect_uri)
        return url, state, None

    def url_autorizacao_guardando_state(self, redirect_uri):
        """Gera a URL e grava o state no B2 (para o app conferir no
        callback, mesmo que quem gerou o link tenha sido o bot).
        Retorna (url, erro). O state vale 10 min."""
        url, state, erro = self.url_autorizacao(redirect_uri)
        if erro:
            return None, erro
        try:
            corpo = json.dumps(
                {"state": state, "criado_em": self._agora()},
                ensure_ascii=False).encode("utf-8")
            if len(corpo) > STATE_TETO_BYTES:
                return None, "Não consegui guardar o estado da autorização."
            if not self._cofre._put(CHAVE_STATE_B2, corpo):
                return None, ("Não consegui guardar o estado da autorização "
                              "no cofre (B2). Tente de novo.")
        except Exception:
            return None, ("Não consegui guardar o estado da autorização "
                          "no cofre (B2). Tente de novo.")
        return url, None

    def _ler_state_esperado(self):
        """Lê o state guardado no B2 (None se ausente/expirado)."""
        try:
            bruto = self._cofre._get(CHAVE_STATE_B2)
        except Exception:
            return None
        if not bruto:
            return None
        try:
            dados = json.loads(bruto.decode("utf-8"))
        except Exception:
            return None
        state = dados.get("state")
        criado = dados.get("criado_em") or 0
        if not state or self._agora() - criado > STATE_TTL_SEG:
            return None
        return state

    def concluir_autorizacao_com_state_guardado(self, code, state,
                                                redirect_uri):
        """Callback do app: confere o state guardado no B2 e troca o
        código pelo token. Sem state válido, recusa."""
        esperado = self._ler_state_esperado()
        if esperado is not None and state == esperado:
            # Uso unico (igual Spotify): consome ANTES de trocar o
            # codigo, replay do mesmo callback nao reautoriza.
            try:
                self._cofre._put(CHAVE_STATE_B2, b"{}")
            except Exception:
                pass
        if esperado is None:
            return {"ok": False,
                    "erro": ("O link de autorização expirou (10 min) ou não "
                             "foi gerado aqui. Diga 'conectar google' de novo "
                             "para gerar outro.")}
        return self.concluir_autorizacao(code, state, esperado, redirect_uri)

    def concluir_autorizacao(self, code, state, state_esperado, redirect_uri):
        """Troca o código do callback pelo token e grava no B2."""
        if not state or state != state_esperado:
            return {"ok": False,
                    "erro": "O código de autorização não bateu (state "
                            "diferente). Gere o link de novo."}
        cid, csec = self._credenciais()
        if not cid or not csec:
            return {"ok": False, "erro": ERRO_SEM_CREDENCIAL}
        res = trocar_codigo(self._http_post, cid, csec, code, redirect_uri,
                            agora=self._agora())
        if not res.get("ok"):
            return res
        if not self._cofre.salvar(res["token"]):
            return {"ok": False,
                    "erro": "Autorizei no Google, mas não consegui guardar "
                            "o acesso no cofre (B2). Tente de novo."}
        self._cache = res["token"]
        # Melhor esforço: preencher o e-mail da conta (para o status
        # mostrar o e-mail real, não "sua conta Google"). Se falhar,
        # a autorização continua valendo — o e-mail é só exibição.
        self._preencher_email(res["token"]["access_token"])
        return {"ok": True, "token": self._cache}

    def _preencher_email(self, access_token):
        """Busca o e-mail da conta no perfil do Gmail e registra no
        token. Nunca levanta; devolve False se não conseguir."""
        try:
            resp = self._http_get(
                URL_PERFIL_GMAIL,
                headers={"Authorization": "Bearer " + access_token},
                timeout=10)  # melhor esforço: não pode travar o callback
            if resp.status_code != 200:
                return False
            email = ((resp.json() or {}).get("emailAddress") or "")
            if not email:
                return False
            return self.registrar_email(email)
        except Exception:
            return False

    # -- access token válido (renova sozinho) --
    def access_token(self, forcar_refresh=False):
        """(token_ou_None, erro_ou_None). Renova com refresh quando expira
        ou quando forcar_refresh=True (o retry de 401 dos clientes usa
        isso: sem forçar, o cache devolveria o mesmo token recusado).
        Sem token, erro honesto — nunca inventa acesso."""
        agora = self._agora()
        token = self._cache
        if token is None or token.get("revogado"):
            token = self._cofre.carregar()
            self._cache = token
        if token is None:
            return None, ERRO_NAO_CONECTADO
        if not forcar_refresh and agora < token.get("expires_at", 0) - TOKEN_MARGEM_SEG:
            return token["access_token"], None
        cid, csec = self._credenciais()
        if not cid or not csec:
            return None, ERRO_SEM_CREDENCIAL
        res = atualizar_access_token(self._http_post, cid, csec,
                                     token["refresh_token"], agora=agora)
        if not res.get("ok"):
            self._cache = None
            return None, res.get("erro") or "Não consegui renovar o acesso."
        novo = dict(res["token"])
        novo["email"] = token.get("email") or ""
        if not self._cofre.salvar(novo):
            return None, ("Renovei o acesso, mas não consegui guardar no "
                          "cofre (B2). Tente de novo.")
        self._cache = novo
        return novo["access_token"], None

    def registrar_email(self, email):
        """Guarda o e-mail da conta conectada no token (para o status)."""
        if not email:
            return False
        token = self._cache or self._cofre.carregar()
        if token is None or token.get("email"):
            return False
        token = dict(token)
        token["email"] = email
        if not self._cofre.salvar(token):
            return False
        self._cache = token
        return True

    def revogar(self):
        """Revoga no Google e marca como revogado no B2."""
        token = self._cache or self._cofre.carregar()
        if token is None:
            return {"ok": False, "erro": "Não havia nada conectado."}
        res = revogar_no_google(self._http_post, token)
        self._cofre.marcar_revogado(agora=self._agora())
        self._cache = None
        if not res.get("ok"):
            return {"ok": False,
                    "erro": ("Marquei como desconectado aqui, mas o Google "
                             "não confirmou a revogação (%s). Revogue também "
                             "em myaccount.google.com/permissions."
                             % (res.get("erro") or "sem detalhe"))}
        return {"ok": True}


def resumo_token_para_log(token):
    """Resumo seguro para log: nunca inclui valores de token."""
    if not token:
        return "sem token"
    return "token expira_em=%s email=%s" % (
        token.get("expires_at"), token.get("email") or "?")
