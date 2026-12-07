"""Zeus — 6º provedor LLM local (Ollama / llama.cpp compatível).

Módulo isolado e desacoplado: não importa nada de ``app.py`` nem de
``bot_telegram_loop.py`` e não depende de nenhum outro módulo ``agentes/``.

O que faz
--------
Fala com um servidor Ollama local por HTTP (``/api/chat``, com fallback
para ``/api/generate`` em servidores antigos) e devolve texto, ou ``None``
quando não há servidor local. O contrato de retorno do adaptador
``chamar_local`` é o MESMO das funções ``_call_*`` do ``app.py``:
``(codigo_http, texto)``, para poder entrar no dicionário ``CALLERS``.

Configuração — só por variável de ambiente, nunca há chave/token aqui
(Ollama local não usa chave; não há nenhum segredo neste módulo):

- ``OLLAMA_BASE_URL`` — base do servidor (padrão
  ``http://127.0.0.1:11434``). Pode apontar para outro host da rede local,
  mas nunca há credencial envolvida.
- ``OLLAMA_MODEL`` — modelo a usar (padrão ``llama3.1:8b``). É só o
  padrão quando ninguém passa ``modelo``: qualquer modelo instalado no
  Ollama pode ser passado por argumento.

Degradação elegante (o ponto central deste módulo)
--------------------------------------------------
- O Streamlit Cloud não tem Ollama nem permite instalar um; o
  ``bot-hosting.net`` tem 512 MB de RAM e não roda LLM local. Nesses
  hosts NÃO há servidor local — e está tudo bem: o probe
  ``ollama_disponivel`` falha em no máximo 3 s (timeout curto de
  conexão), o resultado fica em cache por 60 s, e ``chamar_local``
  devolve ``(404, "Ollama indisponível ...")`` SEM tentar rede nenhuma
  quando o cache diz que não há servidor. O ``_try_models`` do ``app.py``
  trata 404 sem retentativa e sem pausa, então o provedor local é
  pulado em silêncio e a cadeia segue para os provedores externos.
- ``chamar_local`` nunca levanta exceção por falha de rede: qualquer
  erro vira um código HTTP de erro na tupla de retorno.
- O módulo funciona sem o pacote ``requests`` (usa ``urllib`` da stdlib
  como fallback), então não cria dependência nova: ``requests`` já está
  em ``requirements.txt``, mas a ausência dele não quebra nada.

Modo privado (``privado=True``)
-------------------------------
``chamar_ollama(..., privado=True)`` só fala com o Ollama e nunca com
provedor externo — este módulo nem conhece os provedores externos.
Além disso, em modo privado o ``OLLAMA_BASE_URL`` PRECISA ser loopback
(``127.0.0.1``, ``::1`` ou ``localhost``): se apontar para um host
remoto, a chamada é recusada e devolve ``None``, para um pedido
"privado" nunca vazar para um servidor fora da máquina. O comando de
chat que ativa esse modo (por ex. ``zeus privado ...``) AINDA NÃO
EXISTE no ``app.py`` nem no bot — ver ``WIRING_A.md``; quando existir,
a cadeia dele deve ser só ``["local"]``, sem fallback externo.

Uso pelo integrador (ver ``WIRING_A.md`` para o código exato)::

    from llm_local_fallback import chamar_local, ollama_disponivel
    CALLERS["local"] = chamar_local          # (api_key, model, msgs, system)
    MODELS["local"] = [os.getenv("OLLAMA_MODEL", "llama3.1:8b")]  # 1 item só

Regra de ouro: ``MODELS["local"]`` tem EXATAMENTE UM modelo. Com um só
modelo, o ``_try_models`` desiste do provedor após a primeira falha sem
retentativa; com vários, ele tentaria cada modelo em sequência e o
custo do "pulo" multiplicaria.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

try:  # ``requests`` já está em requirements.txt; a falta dele não quebra nada.
    import requests as _requests
except Exception:  # pragma: no cover - ambiente sem requests
    _requests = None

__all__ = [
    "BASE_PADRAO",
    "MODELO_PADRAO",
    "SYS_PROMPT_LOCAL",
    "chamar_local",
    "chamar_ollama",
    "limpar_cache_disponibilidade",
    "ollama_disponivel",
]

BASE_PADRAO = "http://127.0.0.1:11434"
MODELO_PADRAO = "llama3.1:8b"

SYS_PROMPT_LOCAL = (
    "Você é o Zeus, uma inteligência artificial soberana criada por Danilo. "
    "Responda em português do Brasil, de forma clara e objetiva."
)

# Tempo de vida do cache de disponibilidade: sem Ollama instalado, cada
# mensagem do chat custaria um probe com timeout; com o cache, o custo é
# um probe de no máximo 3 s a cada 60 s — e zero rede enquanto durar.
_CACHE_DISPONIVEL_SEG = 60.0
_cache_disponivel = {"ts": 0.0, "valor": False}

_HOSTS_LOOPBACK = {"127.0.0.1", "::1", "localhost", "0.0.0.0"}


def _base_url():
    """Base do Ollama a partir do ambiente (sem barra final)."""
    return (os.getenv("OLLAMA_BASE_URL", BASE_PADRAO) or BASE_PADRAO).strip().rstrip("/")


def _modelo_padrao():
    """Modelo padrão a partir do ambiente."""
    return (os.getenv("OLLAMA_MODEL", MODELO_PADRAO) or MODELO_PADRAO).strip()


def _eh_loopback(base_url):
    """True se a base aponta para a própria máquina (modo privado exige)."""
    try:
        host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    except Exception:
        return False
    return host in _HOSTS_LOOPBACK


def limpar_cache_disponibilidade():
    """Invalida o cache de ``ollama_disponivel`` (útil em testes e após
    subir/desligar o Ollama sem reiniciar o processo)."""
    _cache_disponivel["ts"] = 0.0
    _cache_disponivel["valor"] = False


def _http_json(metodo, url, payload, timeout_conexao, timeout_leitura):
    """POST/GET JSON e devolve ``(status, corpo)``.

    ``corpo`` é o JSON decodificado (dict), ou a string bruta quando a
    resposta não é JSON, ou ``None`` quando não houve resposta (rede
    fora, timeout, conexão recusada). Nunca levanta exceção.

    Usa ``requests`` quando disponível (timeout separado de conexão e
    leitura) e ``urllib`` da stdlib como fallback (um só timeout).
    """
    dados = None
    if payload is not None:
        dados = json.dumps(payload).encode("utf-8")
    if _requests is not None:
        try:
            resp = _requests.request(
                metodo,
                url,
                data=dados,
                headers={"Content-Type": "application/json"},
                timeout=(timeout_conexao, timeout_leitura),
            )
            try:
                return resp.status_code, resp.json()
            except Exception:
                return resp.status_code, resp.text
        except Exception:
            return None, None
    # Fallback stdlib (sem requests instalado).
    req = urllib.request.Request(url, data=dados, method=metodo)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout_leitura) as resp:
            bruto = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(bruto)
            except Exception:
                return resp.status, bruto
    except urllib.error.HTTPError as exc:
        try:
            bruto = exc.read().decode("utf-8", "replace")
        except Exception:
            bruto = ""
        try:
            return exc.code, json.loads(bruto)
        except Exception:
            return exc.code, bruto
    except Exception:
        return None, None


def ollama_disponivel(timeout=3, usar_cache=True):
    """Probe rápido: True se há um Ollama respondendo em ``/api/tags``.

    ``timeout`` é o tempo máximo da tentativa (padrão 3 s — detecção de
    disponibilidade, nunca pode travar o chat). Com ``usar_cache=True``
    (padrão), um resultado negativo vale por 60 s: sem Ollama, o chat
    paga no máximo um probe curto por minuto, e não um por mensagem.
    """
    agora = time.time()
    if usar_cache and agora - _cache_disponivel["ts"] < _CACHE_DISPONIVEL_SEG:
        return _cache_disponivel["valor"]
    status, _corpo = _http_json(
        "GET", _base_url() + "/api/tags", None, timeout, timeout
    )
    valor = status == 200
    _cache_disponivel["ts"] = agora
    _cache_disponivel["valor"] = valor
    return valor


def _extrair_texto_chat(corpo):
    """Texto de uma resposta ``/api/chat`` (dict) ou None se vazia."""
    if not isinstance(corpo, dict):
        return None
    msg = corpo.get("message") or {}
    texto = (msg.get("content") or "").strip()
    return texto or None


def _extrair_texto_generate(corpo):
    """Texto de uma resposta ``/api/generate`` (dict) ou None se vazia."""
    if not isinstance(corpo, dict):
        return None
    texto = (corpo.get("response") or "").strip()
    return texto or None


def chamar_ollama(prompt, modelo=None, privado=False, timeout_conexao=3,
                  timeout_leitura=60, system=None):
    """Chama o Ollama local e devolve o texto, ou None se indisponível.

    - ``prompt``: texto do usuário (str).
    - ``modelo``: modelo Ollama; padrão ``OLLAMA_MODEL`` ou ``llama3.1:8b``.
    - ``privado``: quando True, a chamada só acontece se o
      ``OLLAMA_BASE_URL`` for loopback; se for um host remoto, devolve
      None sem tocar na rede (um pedido privado nunca vaza para fora da
      máquina). Este módulo nunca chama provedor externo, com ou sem
      ``privado`` — a ordem da cadeia (local primeiro / só local) é
      decisão do integrador; ver ``WIRING_A.md``.
    - ``timeout_conexao``: no máximo 3 s por padrão — se o Ollama não
      responder, devolve None RÁPIDO e nunca trava o chat.
    - ``timeout_leitura``: teto da geração (padrão 60 s, igual aos
      ``_call_*`` do ``app.py``).
    - ``system``: system prompt; padrão ``SYS_PROMPT_LOCAL``.
    """
    prompt = (prompt or "").strip()
    if not prompt:
        return None
    base = _base_url()
    if privado and not _eh_loopback(base):
        return None
    if not ollama_disponivel(timeout=timeout_conexao):
        return None
    modelo = (modelo or _modelo_padrao()).strip()
    mensagens = [{"role": "user", "content": prompt}]
    corpo_chat = {
        "model": modelo,
        "messages": [
            {"role": "system", "content": system or SYS_PROMPT_LOCAL}
        ] + mensagens,
        "stream": False,
        "options": {"temperature": 0.4},
    }
    status, corpo = _http_json(
        "POST", base + "/api/chat", corpo_chat, timeout_conexao, timeout_leitura
    )
    if status == 200:
        return _extrair_texto_chat(corpo)
    if status == 404:
        # Servidor antigo / llama.cpp-compatível sem /api/chat: tenta
        # /api/generate uma única vez, com o mesmo prompt.
        corpo_gen = {
            "model": modelo,
            "prompt": (system or SYS_PROMPT_LOCAL) + "\n\nUsuário: " + prompt,
            "stream": False,
            "options": {"temperature": 0.4},
        }
        status_gen, corpo2 = _http_json(
            "POST", base + "/api/generate", corpo_gen,
            timeout_conexao, timeout_leitura,
        )
        if status_gen == 200:
            return _extrair_texto_generate(corpo2)
        return None
    return None


def chamar_local(api_key=None, modelo=None, mensagens=None, system=None):
    """Adaptador local no formato das funções ``_call_*`` do ``app.py``.

    Assinatura canônica (a que o ``CALLERS`` do ``app.py`` usa)::

        chamar_local(api_key, modelo, mensagens, system=None)
            -> (codigo_http, texto)

    ``api_key`` é ignorado (Ollama local não usa chave) e existe só
    para a assinatura ser idêntica à de ``_call_nvidia`` /
    ``_call_groq``: ``CALLERS[prov](api_key, m, msgs, system)``.

    Aceita também a forma curta da especificação — ``chamar_local(
    mensagens, modelo=None)`` — ou por palavras-chave
    (``mensagens=[...]``, ``modelo="..."``): se o primeiro argumento
    posicional for uma lista, ele é tratado como ``mensagens``.

    Retorno (nunca levanta exceção por falha de rede):

    - ``(200, texto)`` — o Ollama respondeu.
    - ``(404, "Ollama indisponível ...")`` — sem servidor local (probe
      em cache ou conexão recusada). O código é 404 de propósito: no
      ``_try_models`` do ``app.py``, 404 NÃO entra em retentativa nem
      em pausa (ao contrário de 500/502/503/504, que dormem 1,5 s e
      tentam de novo) — o provedor é pulado em silêncio e rápido.
      Quando o cache diz que não há servidor, nem há tentativa de rede.
    - ``(status, texto)`` — o Ollama respondeu com erro HTTP: devolve
      o status real (ex. 500 de modelo ausente), para o ``_try_models``
      aplicar a mesma política dos outros provedores.
    """
    # Forma curta: chamar_local(mensagens, modelo=None).
    if isinstance(api_key, list):
        mensagens, modelo, api_key = api_key, modelo, None
    if isinstance(mensagens, str):
        mensagens = [{"role": "user", "content": mensagens}]
    mensagens = [m for m in (mensagens or [])
                 if isinstance(m, dict) and str(m.get("content") or "").strip()]
    if not mensagens:
        return 400, "mensagens vazias"
    modelo = (modelo or _modelo_padrao()).strip()
    base = _base_url()
    if not ollama_disponivel(timeout=3):
        return 404, (
            "Ollama indisponível (sem servidor local em %s; "
            "rode `ollama serve` numa máquina com Ollama instalado)" % base
        )
    corpo_chat = {
        "model": modelo,
        "messages": [
            {"role": "system", "content": system or SYS_PROMPT_LOCAL}
        ] + mensagens,
        "stream": False,
        "options": {"temperature": 0.4},
    }
    status, corpo = _http_json(
        "POST", base + "/api/chat", corpo_chat, 3, 60
    )
    if status is None:
        return 404, "Ollama indisponível (falha de conexão com %s)" % base
    if status == 200:
        texto = _extrair_texto_chat(corpo)
        if texto:
            return 200, texto
        return 502, "Ollama devolveu 200 sem conteúdo"
    if status == 404:
        corpo_gen = {
            "model": modelo,
            "prompt": "\n\n".join(
                "%s: %s" % (m.get("role", "user"), m.get("content", ""))
                for m in mensagens
            ),
            "stream": False,
            "options": {"temperature": 0.4},
        }
        status_gen, corpo2 = _http_json(
            "POST", base + "/api/generate", corpo_gen, 3, 60
        )
        if status_gen == 200:
            texto = _extrair_texto_generate(corpo2)
            if texto:
                return 200, texto
            return 502, "Ollama devolveu 200 sem conteúdo"
        return 404, "Ollama indisponível (endpoint /api/chat e /api/generate ausentes)"
    detalhe = ""
    if isinstance(corpo, dict):
        detalhe = str(corpo.get("error") or "")[:200]
    elif isinstance(corpo, str):
        detalhe = corpo[:200]
    return status, ("Ollama retornou HTTP %s%s"
                    % (status, (": " + detalhe) if detalhe else ""))


# ---------------------------------------------------------------------------
# Testes próprios (``python3 llm_local_fallback.py``). Sem rede real: o
# transporte HTTP é mockado trocando ``_http_json`` por fakes.
# ---------------------------------------------------------------------------

def _testes():
    """Devolve a lista de (nome, função) dos testes deste módulo."""
    orig_http = _http_json
    orig_environ = dict(os.environ)

    def restaurar():
        globals()["_http_json"] = orig_http
        os.environ.clear()
        os.environ.update(orig_environ)
        limpar_cache_disponibilidade()

    def fake_http(respostas):
        """Fake de _http_json: respostas é dict {(metodo, path): (status, corpo)}.

        Registra as chamadas em fake_http.chamadas.
        """
        chamadas = []

        def fake(metodo, url, payload, tc, tl):
            path = urllib.parse.urlparse(url).path
            chamadas.append((metodo, path, payload))
            if (metodo, path) in respostas:
                return respostas[(metodo, path)]
            return None, None

        fake.chamadas = chamadas
        return fake

    def t_disponivel_ok():
        restaurar()
        globals()["_http_json"] = fake_http(
            {("GET", "/api/tags"): (200, {"models": []})})
        assert ollama_disponivel(timeout=3, usar_cache=False) is True

    def t_disponivel_falha_sem_rede():
        restaurar()
        globals()["_http_json"] = fake_http({})
        assert ollama_disponivel(timeout=3, usar_cache=False) is False

    def t_disponivel_cache_economiza_probe():
        restaurar()
        fake = fake_http({("GET", "/api/tags"): (200, {"models": []})})
        globals()["_http_json"] = fake
        assert ollama_disponivel(timeout=3) is True
        assert ollama_disponivel(timeout=3) is True
        assert len(fake.chamadas) == 1, "2ª chamada deveria usar o cache"

    def t_chamar_ollama_chat_ok():
        restaurar()
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (200, {"message": {"content": " Olá, sou o Zeus. "}}),
        })
        texto = chamar_ollama("oi")
        assert texto == "Olá, sou o Zeus.", repr(texto)

    def t_chamar_ollama_sem_servidor_none_rapido():
        restaurar()
        fake = fake_http({})
        globals()["_http_json"] = fake
        assert chamar_ollama("oi") is None
        # Só o probe: nenhuma tentativa de /api/chat sem servidor.
        assert fake.chamadas == [("GET", "/api/tags", None)], fake.chamadas

    def t_chamar_ollama_generate_fallback_404():
        restaurar()
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (404, "not found"),
            ("POST", "/api/generate"): (200, {"response": "resposta antiga"}),
        })
        assert chamar_ollama("oi") == "resposta antiga"

    def t_chamar_ollama_erro_http_none():
        restaurar()
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (500, {"error": "boom"}),
        })
        assert chamar_ollama("oi") is None

    def t_chamar_ollama_privado_remoto_recusa():
        restaurar()
        os.environ["OLLAMA_BASE_URL"] = "http://192.168.1.50:11434"
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (200, {"message": {"content": "x"}}),
        })
        assert chamar_ollama("segredo", privado=True) is None
        # Modo não-privado na mesma base remota continua permitido.
        assert chamar_ollama("oi", privado=False) == "x"

    def t_chamar_ollama_env_modelo():
        restaurar()
        os.environ["OLLAMA_MODEL"] = "qwen2.5:7b"
        fake = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (200, {"message": {"content": "ok"}}),
        })
        globals()["_http_json"] = fake
        assert chamar_ollama("oi") == "ok"
        payload = fake.chamadas[1][2]
        assert payload["model"] == "qwen2.5:7b", payload

    def t_chamar_local_assinatura_callers():
        restaurar()
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (200, {"message": {"content": "resposta local"}}),
        })
        # Assinatura idêntica a _call_nvidia/_call_groq: (api_key, model, msgs, system).
        codigo, texto = chamar_local("chave-ignorada", "llama3.1:8b",
                                     [{"role": "user", "content": "oi"}])
        assert (codigo, texto) == (200, "resposta local"), (codigo, texto)

    def t_chamar_local_forma_curta():
        restaurar()
        globals()["_http_json"] = fake_http({
            ("GET", "/api/tags"): (200, {"models": []}),
            ("POST", "/api/chat"): (200, {"message": {"content": "curta"}}),
        })
        codigo, texto = chamar_local([{"role": "user", "content": "oi"}])
        assert (codigo, texto) == (200, "curta"), (codigo, texto)

    def t_chamar_local_sem_servidor_404():
        restaurar()
        fake = fake_http({})
        globals()["_http_json"] = fake
        codigo, texto = chamar_local(None, None, [{"role": "user", "content": "oi"}])
        assert codigo == 404, codigo
        assert "indisponível" in texto
        assert fake.chamadas == [("GET", "/api/tags", None)], fake.chamadas

    def t_chamar_local_mensagens_vazias_400():
        restaurar()
        codigo, _texto = chamar_local(None, None, [])
        assert codigo == 400, codigo

    def t_chamar_local_cache_evita_rede():
        restaurar()
        fake = fake_http({})
        globals()["_http_json"] = fake
        # 1º probe diz que não há servidor; 2ª chamada usa o cache.
        assert ollama_disponivel(timeout=3) is False
        codigo, _texto = chamar_local(None, None, [{"role": "user", "content": "oi"}])
        assert codigo == 404
        assert len(fake.chamadas) == 1, fake.chamadas

    return [
        ("disponivel_ok", t_disponivel_ok),
        ("disponivel_falha_sem_rede", t_disponivel_falha_sem_rede),
        ("disponivel_cache_economiza_probe", t_disponivel_cache_economiza_probe),
        ("chamar_ollama_chat_ok", t_chamar_ollama_chat_ok),
        ("chamar_ollama_sem_servidor_none_rapido", t_chamar_ollama_sem_servidor_none_rapido),
        ("chamar_ollama_generate_fallback_404", t_chamar_ollama_generate_fallback_404),
        ("chamar_ollama_erro_http_none", t_chamar_ollama_erro_http_none),
        ("chamar_ollama_privado_remoto_recusa", t_chamar_ollama_privado_remoto_recusa),
        ("chamar_ollama_env_modelo", t_chamar_ollama_env_modelo),
        ("chamar_local_assinatura_callers", t_chamar_local_assinatura_callers),
        ("chamar_local_forma_curta", t_chamar_local_forma_curta),
        ("chamar_local_sem_servidor_404", t_chamar_local_sem_servidor_404),
        ("chamar_local_mensagens_vazias_400", t_chamar_local_mensagens_vazias_400),
        ("chamar_local_cache_evita_rede", t_chamar_local_cache_evita_rede),
    ]


if __name__ == "__main__":
    _passes = 0
    _falhas = []
    for _nome, _fn in _testes():
        try:
            _fn()
            _passes += 1
            print("PASS %s" % _nome)
        except Exception as exc:  # noqa: BLE001 - teste relata e segue
            _falhas.append(_nome)
            print("FAIL %s: %s" % (_nome, exc))
    print("llm_local_fallback: %d/%d PASS%s"
          % (_passes, _passes + len(_falhas),
             ("; FALHAS: " + ", ".join(_falhas)) if _falhas else ""))
    raise SystemExit(1 if _falhas else 0)
