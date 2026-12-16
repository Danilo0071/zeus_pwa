"""Entry point do Monitor Ao Vivo (P7) — FASES A + B.

Processo SEPARADO do trader (deployment proprio no bot-hosting.net;
um deployment = um programa — ver o cabecalho de
``agentes/zeus_monitor_ao_vivo.py``). Comunicacao com o trader SO via
B2: le ``memoria/historico_trades.json`` (poll de 5 min) e
``memoria/estado_trade.json`` (tick de 20 s, Fase B) e escreve
``memoria/estudos_mercado.json`` e ``memoria/posicoes_abertas.json``.
Nao importa o bot nem o app, nao usa a chave da Binance (so a API
publica), nao toca em Telegram nem em ordens — nao tem como vetar ou
mudar nenhum trade. A Fase B roda no MESMO processo da Fase A (o tick
de 20 s vive dentro de ``MonitorAoVivo.rodar()``); quando a segunda
implantacao for criada, ela roda A+B juntas.

Uso no host (segunda implantacao)::

    python monitor_ao_vivo.py

Variaveis de ambiente (os MESMOS nomes do bot; nada de novo):
``B2_KEY_ID``, ``B2_APPLICATION_KEY`` (ou ``B2_APP_KEY``),
``B2_BUCKET`` (nome ou id). Opcionais: ``MONITOR_POLL_SEG`` (padrao
300), ``MONITOR_SOMENTE_REST=1`` (desliga o WebSocket e roda so com
REST — a Fase A continua completa), ``MONITOR_LOG=1`` (log por ciclo),
``MONITOR_FASE_B`` (padrao "1"; "0" desliga o tick da Fase B e o
monitor volta a ser so a Fase A), ``MONITOR_TICK_SEG`` (padrao 20,
min. 10 — o tick rapido da Fase B).

Sem ``websocket-client`` instalado, o monitor roda em modo REST e
avisa no log (a Fase A nao depende do WS; a Fase B usa REST para o
preco quando o WS nao esta disponivel).

Robustez contra quedas (correcao pos-#89): excecao dentro de um
tick/ciclo e logada com traceback e o loop continua; se ``rodar()``
morrer mesmo assim, o ``main()`` reinicia o loop com backoff
(5 s, 10 s, 20 s, 40 s, teto 60 s) e grava o traceback em
``memoria/monitor_erro.json`` no B2 (chave so de diagnostico — nunca
sobrescreve estudos nem o vivo). So KeyboardInterrupt/parada
explicita encerram o processo.
"""

import base64
import hashlib
import json
import os
import sys
import time
import traceback
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes"))

try:
    import requests
except Exception:  # pragma: no cover
    requests = None

import zeus_monitor_ao_vivo as monitor  # noqa: E402


def _log(msg):
    # Fail-open de proposito: se a saida do console quebrar (pipe
    # fechado pelo host), o log nao pode ser o que derruba o monitor.
    try:
        print("[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)
    except Exception:
        pass


CHAVE_ERRO = "memoria/monitor_erro.json"


def registrar_erro_fatal(b2, contexto, erro_txt):
    """Grava o ultimo traceback em memoria/monitor_erro.json (B2)
    para a proxima investigacao nao depender do console do painel.
    Fail-open: nunca levanta e nunca toca em estudos nem no vivo."""
    if b2 is None:
        return False
    registro = {
        "versao": 1,
        "atualizado_ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "contexto": contexto,
        "erro": (erro_txt or "")[-4000:],
    }
    try:
        return bool(b2.put(CHAVE_ERRO, registro))
    except Exception as e:
        _log("Nao consegui gravar o erro no B2: %s" % e)
        return False


def _callback_erro(b2, intervalo_min_seg=60):
    """Devolve ao_erro(contexto, tb) com throttle: no max. 1 escrita
    no B2 a cada intervalo_min_seg — o loop nao pode encher o B2 de
    erros repetidos a cada tick (20 s)."""
    ultimo = [0.0]

    def ao_erro(contexto, tb):
        agora = time.time()
        if agora - ultimo[0] < intervalo_min_seg:
            return
        ultimo[0] = agora
        registrar_erro_fatal(b2, contexto, tb)

    return ao_erro


class ClienteB2:
    """Cliente B2 minimo (requests), espelho do padrao do bot
    (b2_authorize / b2_baixar / b2_salvar em bot_telegram_loop.py):
    authorize -> upload URL -> upload com SHA1; download com
    distincao 404 (ausente) / transitório (retry com backoff).
    Sem credenciais, tudo falha fechado (nada e sobrescrito)."""

    def __init__(self):
        self.key_id = os.getenv("B2_KEY_ID", "").strip().strip('"')
        self.app_key = os.getenv("B2_APPLICATION_KEY",
                                 os.getenv("B2_APP_KEY", "")).strip().strip('"')
        self.bucket = os.getenv("B2_BUCKET",
                                os.getenv("B2_BUCKET_NAME", "")).strip().strip('"')
        self._auth = {}
        self._bucket_id = None

    def _authorize(self):
        if self._auth.get("token") and self._auth.get("expires", 0) > time.time():
            return self._auth
        if not self.key_id or not self.app_key or requests is None:
            return None
        try:
            b64 = base64.b64encode(
                ("%s:%s" % (self.key_id, self.app_key)).encode()).decode()
            r = requests.get(
                "https://api.backblazeb2.com/b2api/v2/b2_authorize_account",
                headers={"Authorization": "Basic %s" % b64}, timeout=(4, 8))
            if r.status_code == 200:
                d = r.json()
                self._auth = {"token": d["authorizationToken"],
                              "api_url": d["apiUrl"],
                              "download_url": d["downloadUrl"],
                              "account_id": d.get("accountId", ""),
                              "expires": time.time() + 3600}
                return self._auth
        except Exception as e:
            _log("B2 auth erro: %s" % e)
        return None

    def _bucket_id_alvo(self, auth):
        if self._bucket_id:
            return self._bucket_id
        if not self.bucket:
            return None
        try:
            r = requests.post(
                "%s/b2api/v2/b2_list_buckets" % auth["api_url"],
                headers={"Authorization": auth["token"]},
                json={"accountId": auth.get("account_id", ""),
                      "bucketName": self.bucket}, timeout=(4, 8))
            if r.status_code == 200:
                for b in r.json().get("buckets", []):
                    if b.get("bucketName") == self.bucket:
                        self._bucket_id = b.get("bucketId")
                        return self._bucket_id
        except Exception:
            pass
        self._bucket_id = self.bucket
        return self._bucket_id

    def _get_r2(self, chave):
        """Tentativa de leitura no R2. Devolve ("ok", obj) | ("ausente",
        None) | ("erro", None). Nunca levanta."""
        try:
            from zeus_r2_espelho import baixar as _r2_baixar
            _r2_estado, _r2_dados = _r2_baixar(chave, log_fn=_log)
            if _r2_estado == "ok":
                return "ok", json.loads(_r2_dados.decode("utf-8"))
            if _r2_estado == "ausente":
                return "ausente", None
            return "erro", None
        except Exception:
            return "erro", None

    def _get_b2(self, chave, r2_ausente=False):
        """Tentativa de leitura no B2 (com retries). Devolve o objeto
        JSON. Levanta FileNotFoundError (404) ou RuntimeError. Se
        ``r2_ausente`` e o B2 tem a chave, copia os bytes para o R2
        (cura preguiçosa, best-effort)."""
        auth = self._authorize()
        if not auth or not self.bucket:
            raise RuntimeError("B2 sem credenciais")
        for tentativa in range(3):
            try:
                url = "%s/file/%s/%s" % (
                    auth["download_url"], self.bucket,
                    urllib.parse.quote(chave))
                # REGRA B2 (E-20): orçamento — cada GET conta; ao bater a
                # fatia do monitor (1200/dia), degrada até as 21:00.
                try:
                    from zeus_b2_regra import orcamento_registrar_leitura as _orc_reg
                    _orc_reg("monitor", log_fn=_log)
                except Exception:
                    pass
                r = requests.get(url, headers={"Authorization": auth["token"]},
                                 timeout=(4, 8))
            except Exception:
                if tentativa < 2:
                    time.sleep(1.0 if tentativa == 0 else 2.0)
                    continue
                raise
            if r.status_code == 200:
                if r2_ausente:
                    # R2-ESPELHO (cura preguiçosa): o R2 não tinha a
                    # chave e o B2 tem — copia para o R2 (best-effort).
                    try:
                        from zeus_r2_espelho import espelhar_put as _r2_espelhar
                        _r2_espelhar(chave, r.content,
                                     "application/json", log_fn=_log)
                    except Exception:
                        pass
                return r.json()
            if r.status_code == 404:
                raise FileNotFoundError(chave)
            if r.status_code == 401:
                self._auth.clear()
                auth = self._authorize()
                if not auth:
                    raise RuntimeError("B2 sem credenciais")
                continue
            if r.status_code in (429, 500, 502, 503, 504) and tentativa < 2:
                time.sleep(1.0 if tentativa == 0 else 2.0)
                continue
            raise RuntimeError("B2 download HTTP %s" % r.status_code)
        raise RuntimeError("B2 download falhou")

    def get(self, chave):
        """Devolve o objeto JSON, ou None. Levanta FileNotFoundError
        quando a chave comprovadamente NAO existe (404)."""
        # REGRA B2 (B2): portão de leitura — antes de qualquer rede.
        try:
            from zeus_b2_regra import pode_baixar as _pode_baixar
            _ok, _motivo = _pode_baixar(chave)
            if not _ok:
                _log("[B2-Regra] DOWNLOAD RECUSADO %s (%s)" % (chave, _motivo))
                raise RuntimeError("REGRA B2: download recusado: %s (%s)"
                                   % (chave, _motivo))
        except RuntimeError:
            raise
        except Exception:
            pass
        # R2-ESPELHO (intercalamento, regra 11:38): as leituras revezam
        # entre R2 e B2 (base 70% R2). A segunda fonte é sempre tentada
        # quando a primeira falha ou não tem a chave — o R2 pode ter o
        # que o B2 não tem (escrita só-R2 durante pane do B2) e
        # vice-versa. No acerto do R2 NÃO registra orçamento B2 (o R2
        # não consome Classe B). Sem a decisão, R2 primeiro.
        _r2_primeiro = True
        try:
            from zeus_r2_espelho import escolher_r2_primeiro as _r2_escolher
            _r2_primeiro = bool(_r2_escolher("monitor"))
        except Exception:
            _r2_primeiro = True
        if _r2_primeiro:
            _est, _obj = self._get_r2(chave)
            if _est == "ok":
                return _obj
            return self._get_b2(chave, r2_ausente=(_est == "ausente"))
        try:
            return self._get_b2(chave, r2_ausente=False)
        except Exception:
            _est, _obj = self._get_r2(chave)
            if _est == "ok":
                return _obj
            raise

    def existe(self, chave):
        try:
            self.get(chave)
            return True
        except FileNotFoundError:
            return False
        except Exception:
            raise

    def _put_b2(self, chave, dados):
        """PUT no B2 (só B2, sem espelho). Devolve (True, corpo) ou
        (False, corpo_ou_None). Nunca levanta."""
        auth = self._authorize()
        if not auth:
            return False, None
        bucket_id = self._bucket_id_alvo(auth)
        if not bucket_id:
            return False, None
        try:
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        except Exception as e:
            _log("B2 salvar erro: %s" % e)
            return False, None
        try:
            r = requests.post(
                "%s/b2api/v2/b2_get_upload_url" % auth["api_url"],
                headers={"Authorization": auth["token"]},
                json={"bucketId": bucket_id}, timeout=(4, 8))
            if r.status_code == 401:
                self._auth.clear()
                return False, corpo
            if r.status_code != 200:
                return False, corpo
            up = r.json()
            headers = {"Authorization": up["authorizationToken"],
                       "X-Bz-File-Name": urllib.parse.quote(chave),
                       "Content-Type": "application/json",
                       "X-Bz-Content-Sha1": hashlib.sha1(corpo).hexdigest()}
            r2 = requests.post(up["uploadUrl"], headers=headers, data=corpo,
                               timeout=(4, 10))
            if r2.status_code == 200:
                return True, corpo
            return False, corpo
        except Exception as e:
            _log("B2 salvar erro: %s" % e)
            return False, corpo

    def put(self, chave, dados):
        # Item 7: monitor nao grava licoes; recusa dura mesmo se
        # a regra B2 falhar ao importar.
        if str(chave) == "memoria/licoes.json":
            _log("[Item7] RECUSADO memoria/licoes.json fora do CAS")
            return False
        # REGRA B2 (§7.1): portão antes de qualquer put. A recusa é
        # POLÍTICA: não cai para o R2 — a allowlist vale nos dois lados.
        try:
            from zeus_b2_regra import pode_gravar as _regrar
            _ok, _motivo = _regrar(
                chave,
                tamanho_bytes=len(__import__("json").dumps(
                    dados, ensure_ascii=False).encode("utf-8")))
            if not _ok:
                _log("[B2-Regra] RECUSADO %s (%s)" % (chave, _motivo))
                return False
        except Exception:
            pass
        _ok_b2, _corpo = self._put_b2(chave, dados)
        if _ok_b2:
            _log("Salvo no B2: %s (%d bytes)" % (chave, len(_corpo)))
            # R2-ESPELHO: espelha a escrita (best-effort).
            try:
                from zeus_r2_espelho import espelhar_put as _r2_espelhar
                _r2_espelhar(chave, _corpo, "application/json", log_fn=_log)
            except Exception:
                pass
            # R2-ESPELHO (cura do B2): o B2 voltou — tenta copiar de
            # volta as chaves escritas só no R2 (best-effort; a cura
            # tem guarda anti-reentrância).
            try:
                from zeus_r2_espelho import curar_b2_pendente as _r2_curar
                _r2_curar(self.put, log_fn=_log)
            except Exception:
                pass
            return True
        # R2-ESPELHO (fallback de escrita, regra 11:38): o PUT no B2
        # falhou — a escrita NÃO se perde: vai só para o R2 e a chave
        # entra na fila de cura do B2 (copiada de volta quando o B2
        # voltar).
        if _corpo is not None:
            try:
                from zeus_r2_espelho import espelhar_put as _r2_espelhar
                from zeus_r2_espelho import marcar_cura_b2 as _r2_marcar
                if _r2_espelhar(chave, _corpo, "application/json", log_fn=_log):
                    _r2_marcar(chave)
                    _log("[R2] escrita só-R2 (B2 falhou): %s — cura do B2 pendente"
                         % chave)
                    return True
            except Exception:
                pass
        return False


def main():
    if requests is None:
        _log("ERRO: 'requests' nao instalado — o monitor nao pode rodar.")
        return 2
    b2 = ClienteB2()
    if not b2.key_id or not b2.app_key or not b2.bucket:
        _log("ERRO: B2 sem credenciais (B2_KEY_ID / B2_APPLICATION_KEY / "
             "B2_BUCKET). Nada sera escrito.")
        return 2
    try:
        monitor.POLL_SEG = max(60, int(os.getenv("MONITOR_POLL_SEG", "300")))
    except Exception:
        pass
    try:
        tick_seg = max(10, int(os.getenv("MONITOR_TICK_SEG", "20")))
    except Exception:
        tick_seg = 20
    fase_b = os.getenv("MONITOR_FASE_B", "1") != "0"
    usar_ws = os.getenv("MONITOR_SOMENTE_REST", "0") != "1"
    log_fn = _log if os.getenv("MONITOR_LOG", "1") == "1" else (lambda *a: None)
    _log("Monitor Ao Vivo (P7) — FASE A + FASE B iniciando. Poll %ds, "
         "tick Fase B %ds, WS %s." % (
             monitor.POLL_SEG, tick_seg if fase_b else 0,
             "ligado" if usar_ws else "desligado (REST)"))
    _log("B2: chaves %s + %s (tetos 10 MB + 100 KB). Sem veto, sem ordens."
         % (monitor.CHAVE_ESTUDOS, monitor.CHAVE_VIVO))
    ao_erro = _callback_erro(b2)
    tentativas = 0
    while True:
        m = None
        try:
            m = monitor.MonitorAoVivo(b2.get, b2.existe, b2.put,
                                      usar_ws=usar_ws, log=log_fn,
                                      fase_b=fase_b, tick_seg=tick_seg,
                                      ao_erro=ao_erro)
            m.rodar()
        except KeyboardInterrupt:
            _log("Monitor parado (teclado).")
            if m is not None:
                try:
                    m.parar()
                except Exception:
                    pass
            return 0
        except Exception:
            try:
                tb = traceback.format_exc()
            except Exception:
                tb = "<traceback indisponivel>"
            espera = min(60, 5 * (2 ** tentativas))
            tentativas += 1
            _log("ERRO FATAL no loop do monitor — reiniciando em %ds "
                 "(tentativa %d):\n%s" % (espera, tentativas, tb))
            registrar_erro_fatal(b2, "main", tb)
            if m is not None:
                try:
                    m.parar()
                except Exception:
                    pass
            try:
                time.sleep(espera)
            except KeyboardInterrupt:
                _log("Monitor parado (teclado).")
                return 0


if __name__ == "__main__":
    raise SystemExit(main())
