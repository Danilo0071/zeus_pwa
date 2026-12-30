# -*- coding: utf-8 -*-
"""ZEUS :: CARTÃO DE AUTORIZAÇÃO OAUTH (Spotify) — um clique, token no cofre.

Fluxo igual ao cartão da Muse: Danilo clica "Conectar Spotify" no menu
(=), cai no login oficial do Spotify, autoriza, volta para o app
(?code=&state=spotify....) e o refresh_token fica salvo automaticamente
no cofre B2/R2 (memoria/spotify_token.json). Nenhuma chave manual, nenhum
token em chat/log/tela. State anti-CSRF guardado no cofre com validade
de 10 minutos e uso único.
"""
import base64
import json
import secrets as _secrets
import time
import urllib.parse

URL_AUTORIZAR = "https://accounts.spotify.com/authorize"
URL_TOKEN = "https://accounts.spotify.com/api/token"
URL_PROVA = "https://api.spotify.com/v1/me"
CHAVE_TOKEN_B2 = "memoria/spotify_token.json"
CHAVE_STATE_B2 = "memoria/spotify_oauth_state.json"
ESCOPOS = ("user-modify-playback-state user-read-playback-state "
           "playlist-read-private user-library-read "
           "playlist-read-collaborative")
PREFIXO_STATE = "spotify."
VALIDADE_STATE_S = 600


def _http_post_padrao(url, data=None, headers=None, timeout=30):
    import requests
    return requests.post(url, data=data, headers=headers, timeout=timeout)


def _http_get_padrao(url, headers=None, timeout=30):
    import requests
    return requests.get(url, headers=headers, timeout=timeout)


class ClienteSpotifyAuth:
    """secret_get(nome)->valor|None; b2_get(chave)->bytes|None;
    b2_put(chave, bytes)->bool; http_post injetável p/ teste."""

    def __init__(self, secret_get, b2_get, b2_put, http_post=None,
                 agora=None, http_get=None):
        self._secret = secret_get
        self._get = b2_get
        self._put = b2_put
        self._post = http_post or _http_post_padrao
        self._http_get = http_get or _http_get_padrao
        self._agora = agora or time.time

    def _credenciais(self):
        cid = self._secret("SPOTIFY_CLIENT_ID")
        csec = self._secret("SPOTIFY_CLIENT_SECRET")
        return (str(cid) if cid else ""), (str(csec) if csec else "")

    def tem_credenciais_app(self):
        cid, csec = self._credenciais()
        return bool(cid and csec)

    def url_autorizacao_guardando_state(self, redirect_uri):
        """(url, None) ou (None, erro). Grava o state no cofre."""
        cid, _ = self._credenciais()
        if not cid:
            return None, "Falta SPOTIFY_CLIENT_ID nos Secrets."
        state = PREFIXO_STATE + _secrets.token_urlsafe(24)
        corpo = json.dumps({"state": state, "criado_em": self._agora()},
                           ensure_ascii=False).encode("utf-8")
        try:
            if not self._put(CHAVE_STATE_B2, corpo):
                return None, "Não consegui guardar o pedido no cofre."
        except Exception:
            return None, "Não consegui guardar o pedido no cofre."
        params = {"client_id": cid, "response_type": "code",
                  "redirect_uri": redirect_uri, "scope": ESCOPOS,
                  "state": state, "show_dialog": "true"}
        return URL_AUTORIZAR + "?" + urllib.parse.urlencode(params), None

    def _state_valido_e_consumir(self, state):
        try:
            bruto = self._get(CHAVE_STATE_B2)
            dados = json.loads(bruto.decode("utf-8")) if bruto else {}
        except Exception:
            return False
        import hmac as _hmac
        ok = (bool(state) and _hmac.compare_digest(
                  str(dados.get("state") or ""), str(state)) and
              self._agora() - float(dados.get("criado_em") or 0)
              <= VALIDADE_STATE_S)
        if ok:  # uso único: apaga antes de trocar o código
            try:
                self._put(CHAVE_STATE_B2, b"{}")
            except Exception:
                pass
        return ok

    def concluir_autorizacao(self, code, state, redirect_uri):
        """Troca code por token e salva no cofre. Nunca devolve token."""
        if not code or not str(state or "").startswith(PREFIXO_STATE):
            return {"ok": False, "erro": "Pedido de autorização inválido."}
        if not self._state_valido_e_consumir(state):
            return {"ok": False,
                    "erro": "Pedido expirado. Clique em Conectar de novo."}
        cid, csec = self._credenciais()
        if not (cid and csec):
            return {"ok": False, "erro": "Faltam credenciais do app Spotify."}
        basic = base64.b64encode(
            ("%s:%s" % (cid, csec)).encode("utf-8")).decode("ascii")
        try:
            resp = self._post(
                URL_TOKEN,
                data={"grant_type": "authorization_code", "code": code,
                      "redirect_uri": redirect_uri},
                headers={"Authorization": "Basic " + basic,
                         "Content-Type":
                         "application/x-www-form-urlencoded"},
                timeout=30)
            dados = resp.json() if resp is not None else {}
        except Exception:
            return {"ok": False, "erro": "Spotify não respondeu agora."}
        if getattr(resp, "status_code", 0) != 200 or \
                not dados.get("refresh_token"):
            return {"ok": False,
                    "erro": "Spotify recusou a autorização. Tente de novo."}
        # Escopo devolvido menor que o pedido = nao marca conectado
        # (mesma regra do Google): sem playlist privada/curtidas o
        # Zeus prometeria funcao que o token nao tem.
        faltando = [e for e in ESCOPOS.split()
                    if e not in str(dados.get("scope") or "").split()]
        if faltando:
            return {"ok": False,
                    "erro": ("Spotify devolveu menos permissão do que "
                             "pedi (faltou: %s). Autorize de novo."
                             % ", ".join(faltando))}
        # Prova viva de identidade antes de salvar (padrao servidor):
        # token que nao responde /me nao vira "conectado".
        try:
            prova = self._http_get(
                URL_PROVA,
                headers={"Authorization":
                         "Bearer " + str(dados.get("access_token") or "")},
                timeout=15)
            perfil = prova.json() if prova is not None else {}
        except Exception:
            perfil = {}
            prova = None
        if getattr(prova, "status_code", 0) != 200 or \
                not (perfil or {}).get("id"):
            return {"ok": False,
                    "erro": ("Spotify autorizou, mas não consegui "
                             "confirmar sua conta. Tente de novo.")}
        identidade = str(perfil.get("id"))
        token = {"refresh_token": dados["refresh_token"],
                 "access_token": dados.get("access_token") or "",
                 "scope": dados.get("scope") or ESCOPOS,
                 "identidade": identidade, "provado": True,
                 "salvo_em": self._agora()}
        try:
            salvo = self._put(CHAVE_TOKEN_B2, json.dumps(
                token, ensure_ascii=False).encode("utf-8"))
        except Exception:
            salvo = False
        if not salvo:
            return {"ok": False,
                    "erro": "Autorizado, mas não consegui salvar no cofre."}
        return {"ok": True}

    def refresh_token_salvo(self):
        """Refresh token do cofre (uso interno; nunca exibir)."""
        try:
            bruto = self._get(CHAVE_TOKEN_B2)
            dados = json.loads(bruto.decode("utf-8")) if bruto else {}
            return str(dados.get("refresh_token") or "")
        except Exception:
            return ""
