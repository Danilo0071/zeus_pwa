"""
ZEUS :: GMAIL (só leitura) — buscar, ler e resumir e-mails do Danilo.

Somente LEITURA. Não existe aqui nenhuma chamada de envio, exclusão,
rótulo ou modificação: o módulo só usa messages.list e messages.get.
Escopo usado: https://www.googleapis.com/auth/gmail.readonly.

Dependências: stdlib + `requests` (já no requirements.txt).
Nenhum import do repo no topo. O access token chega por um provedor
injetado: obter_token(forcar_refresh=False) -> (token_ou_None, erro).
Sem token, erro honesto — nunca inventa e-mail.
"""

import base64
import re
from email.utils import parsedate_to_datetime

BASE = "https://gmail.googleapis.com/gmail/v1"

ERRO_NAO_CONECTADO = (
    "O Gmail ainda não está conectado ao Zeus. Diga 'conectar google' "
    "que eu te mando o link de autorização."
)

CORPO_MAX_CHARS = 3000


def _http_get_padrao(url, params=None, headers=None, timeout=30):
    import requests

    return requests.get(url, params=params, headers=headers, timeout=timeout)


def _decodificar_base64url(dados):
    """Decodifica base64url do Gmail (sem padding)."""
    if not dados:
        return ""
    dados = dados.strip()
    faltando = (-len(dados)) % 4
    if faltando:
        dados += "=" * faltando
    try:
        return base64.urlsafe_b64decode(dados).decode("utf-8", "ignore")
    except Exception:
        return ""


def _texto_do_payload(payload):
    """Extrai o melhor texto do payload: prefere text/plain, cai para
    text/html sem as tags. Retorna "" se não houver corpo."""
    if not isinstance(payload, dict):
        return ""
    corpo = payload.get("body") or {}
    if corpo.get("data"):
        texto = _decodificar_base64url(corpo["data"])
        if texto:
            return texto
    for parte in payload.get("parts") or []:
        mime = (parte.get("mimeType") or "").lower()
        if mime == "text/plain":
            texto = _texto_do_payload(parte)
            if texto:
                return texto
    for parte in payload.get("parts") or []:
        mime = (parte.get("mimeType") or "").lower()
        if mime == "text/html":
            texto = _texto_do_payload(parte)
            if texto:
                return re.sub(r"<[^>]+>", " ", texto)
    for parte in payload.get("parts") or []:
        texto = _texto_do_payload(parte)
        if texto:
            return texto
    return ""


def _cabecalho(payload, nome):
    for item in (payload or {}).get("headers") or []:
        if (item.get("name") or "").lower() == nome.lower():
            return item.get("value") or ""
    return ""


def _normalizar_data(valor):
    """'Mon, 8 Dec 2026 10:00:00 -0300' -> '08/12/2026 10:00'.
    Se não der para parsear, devolve o valor original."""
    if not valor:
        return ""
    try:
        dt = parsedate_to_datetime(valor)
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return valor


class ClienteGmail:
    """Cliente Gmail só-leitura. http_get injetável (testes usam falso)."""

    def __init__(self, obter_token, http_get=None):
        self._obter_token = obter_token
        self._http_get = http_get or _http_get_padrao

    def _chamar(self, caminho, params=None, _tentou_refresh=False):
        """GET autenticado. Em 401, renova o token uma vez e tenta de novo.
        Retorna (status, json_ou_None, erro_ou_None)."""
        token, erro = self._obter_token(_tentou_refresh)
        if token is None:
            return None, None, erro or ERRO_NAO_CONECTADO
        try:
            resp = self._http_get(
                BASE + caminho, params=params or {},
                headers={"Authorization": "Bearer " + token}, timeout=30)
        except Exception as exc:
            return None, None, ("Não consegui falar com o Gmail: %s"
                                % str(exc)[:200])
        if resp.status_code == 401 and not _tentou_refresh:
            return self._chamar(caminho, params=params, _tentou_refresh=True)
        if resp.status_code != 200:
            try:
                detalhe = resp.json().get("error", {}).get("message", "")
            except Exception:
                detalhe = ""
            return resp.status_code, None, (
                "O Gmail recusou (HTTP %s)%s."
                % (resp.status_code,
                   (": " + str(detalhe)[:120]) if detalhe else ""))
        try:
            return resp.status_code, resp.json(), None
        except Exception:
            return resp.status_code, None, "O Gmail respondeu algo estranho."

    def perfil(self):
        """E-mail da conta conectada (para o status)."""
        _, dados, erro = self._chamar("/users/me/profile")
        if erro:
            return {"ok": False, "email": "", "erro": erro}
        return {"ok": True, "email": dados.get("emailAddress", ""), "erro": None}

    def buscar(self, consulta="", max_resultados=5):
        """Lista e-mails. consulta é o `q` do Gmail (ex.: 'Ulife',
        'from:banco', 'assunto:boleto'). Sem consulta: os mais recentes.
        Retorna {"ok", "emails": [{id, remetente, assunto, data, trecho}],
        "erro"}. Nunca inventa: sem token ou sem e-mail, lista vazia."""
        try:
            max_resultados = max(1, min(10, int(max_resultados)))
        except Exception:
            max_resultados = 5
        params = {"maxResults": max_resultados}
        if (consulta or "").strip():
            params["q"] = consulta.strip()
        _, dados, erro = self._chamar("/users/me/messages", params=params)
        if erro:
            return {"ok": False, "emails": [], "erro": erro}
        mensagens = (dados or {}).get("messages") or []
        if not mensagens:
            return {"ok": True, "emails": [], "erro": None}
        emails = []
        for item in mensagens[:max_resultados]:
            mid = item.get("id")
            if not mid:
                continue
            _, det, erro_det = self._chamar(
                "/users/me/messages/%s" % mid,
                params={"format": "metadata",
                        "metadataHeaders": ["From", "Subject", "Date"]})
            if erro_det or not det:
                continue
            payload = det.get("payload") or {}
            emails.append({
                "id": mid,
                "remetente": _cabecalho(payload, "From"),
                "assunto": _cabecalho(payload, "Subject") or "(sem assunto)",
                "data": _normalizar_data(_cabecalho(payload, "Date")),
                "trecho": (det.get("snippet") or "")[:200],
            })
        return {"ok": True, "emails": emails, "erro": None}

    def ler(self, mensagem_id):
        """Lê um e-mail inteiro (corpo em texto, até 3000 caracteres)."""
        if not (mensagem_id or "").strip():
            return {"ok": False, "erro": "Faltou o e-mail para ler."}
        _, dados, erro = self._chamar(
            "/users/me/messages/%s" % mensagem_id.strip(),
            params={"format": "full"})
        if erro:
            return {"ok": False, "erro": erro}
        payload = (dados or {}).get("payload") or {}
        corpo = _texto_do_payload(payload)
        corpo = re.sub(r"[ \t]+", " ", corpo or "").strip()
        if len(corpo) > CORPO_MAX_CHARS:
            corpo = corpo[:CORPO_MAX_CHARS] + "…"
        return {
            "ok": True,
            "id": mensagem_id,
            "remetente": _cabecalho(payload, "From"),
            "assunto": _cabecalho(payload, "Subject") or "(sem assunto)",
            "data": _normalizar_data(_cabecalho(payload, "Date")),
            "corpo": corpo or (dados.get("snippet") or ""),
            "erro": None,
        }


def formatar_lista_para_chat(emails):
    """Uma linha por e-mail, com fonte (remetente/assunto/data)."""
    if not emails:
        return "Não achei nenhum e-mail com isso."
    linhas = []
    for i, e in enumerate(emails, 1):
        linhas.append("%d. %s — %s (%s)" % (
            i, e.get("assunto") or "(sem assunto)",
            e.get("remetente") or "?", e.get("data") or "?"))
    return "\n".join(linhas)
