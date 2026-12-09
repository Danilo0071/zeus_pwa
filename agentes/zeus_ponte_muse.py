# -*- coding: utf-8 -*-
"""zeus_ponte_muse -- ponte ASSINCRONA Muse -> Zeus via fila no GitHub.

Quando o Zeus NAO consegue construir algo (imagem, video, avatar,
edicao de foto, marketing), ele escala o pedido para a Muse e a Muse
devolve o arquivo pronto. A entrega volta pelo Zeus, no chat de onde
o pedido veio (Telegram ou chat do app), como se fosse ele.

NAO existe API da Muse: a ponte NAO e um provedor ao vivo na cadeia
de LLMs (NVIDIA/Groq/Gemini). E uma fila: o Zeus escreve o pedido no
repo, a Muse le a fila a cada poucos minutos, constroi e devolve o
arquivo no repo, o Zeus busca o resultado e entrega. Latencia
esperada: minutos, nunca instantaneo.

PROTOCOLO (arquivos no repo, branch main, diretorio ``ponte_muse/``):

- Pedido: ``ponte_muse/pedidos/<job_id>.json``::

      {"job_id": "PM-20261209-184531-A1B2",
       "criado_em": "2026-12-09T18:45:31-03:00",
       "origem": "telegram",            # "telegram" | "app"
       "chat_id": "123456789",          # chat do Telegram ou sessao do app
       "tipo": "imagem",                # imagem|video|edicao_foto|marketing|avatar|outro
       "pedido": "um dragao de cristal sobre uma cidade futurista",
       "foto": "PM-....foto.b64",       # so em edicao_foto; null sem foto
       "foto_mime": "image/jpeg",       # so com foto
       "status": "pendente",
       "versao_protocolo": 1}

  A foto vai SEPARADA, em ``ponte_muse/pedidos/<job_id>.foto.b64``
  (base64 puro, sem JSON em volta), para o JSON do pedido continuar
  pequeno e legivel. O worker ignora ``.foto.b64`` sem pedido.

- Resultado: ``ponte_muse/resultados/<job_id>.json``::

      {"job_id": "...", "status": "pronto",       # "pronto" | "erro"
       "arquivo": "ponte_muse/resultados/<job_id>.png",
       "mime": "image/png",
       "texto": "Aqui esta o dragao que voce pediu.",
       "erro": null,
       "versao_protocolo": 1,
       "concluido_em": "2026-12-09T18:52:10-03:00"}

  Com ``status == "erro"``: ``arquivo`` e ``mime`` sao null e ``erro``
  traz o motivo legivel. A midia fica em
  ``ponte_muse/resultados/<job_id>.<ext>`` (``.png`` | ``.jpg`` |
  ``.mp4``), sempre com a extensao casando com o ``mime``.

- Entregue: ``ponte_muse/resultados/<job_id>.entregue`` (JSON com
  ``job_id`` e ``entregue_em``). O Zeus escreve o marcador DEPOIS de
  entregar; sem ele, o job seria entregue duas vezes.

REGRAS DURAS (nunca relaxar):

1. A ponte so e chamada quando os provedores do Zeus falharam (fim
   da cascata de imagem/video/edicao). Nunca como primeira tentativa.
2. Timeout: job sem resultado em 30 min (``TIMEOUT_SEG``) expira e o
   usuario recebe uma mensagem honesta. Resultado que chega depois
   do timeout NAO e entregue.
3. Validacao OBRIGATORIA antes de entregar: so ``image/png``,
   ``image/jpeg`` e ``video/mp4``; tamanho <= 50 MB (limite do
   Telegram); bytes conferem com o mime (magic bytes). Qualquer outra
   coisa (codigo, zip, texto, mime errado, extensao errada) e
   RECUSADA e vira entrega de erro, nunca midia.
4. NUNCA executar codigo vindo da fila, nunca rodar comando, nunca
   importar nada do resultado. O resultado e so bytes + texto.
5. A ponte NAO aprova codigo e NAO toca no portao CONFIRMAR/CANCELAR:
   ela so transporta pedidos e midia, nunca arquivos ``.py`` nem
   nada fora de ``ponte_muse/``.
6. Sem segredos no codigo: token do GitHub so via env
   (``GITHUB_API_KEY`` ou ``GITHUB_TOKEN``); o token nunca aparece em
   log, mensagem de erro ou arquivo da fila.
7. A ponte NAO usa B2 (nada de transacao Classe B): so GitHub.

ACESSO AO GITHUB: o modulo e stdlib-only e NAO importa nada do repo
no topo. O acesso passa por um adaptador injetado com tres metodos::

    gh.ler_texto(path)   -> {"ok": bool, "conteudo": str, "erro": str|None}
    gh.ler_bytes(path)   -> {"ok": bool, "bytes": bytes, "erro": str|None}
    gh.enviar_texto(path, conteudo, mensagem) -> {"ok": bool, "erro": str|None}

``adaptador_github()`` devolve um adaptador pronto que fala com a
API de conteudo do GitHub (GET sha + PUT base64, retry 1x em
409/422), no MESMO padrao de ``agentes/agente_github.py``
(``GitHubClient.enviar_arquivo``) e ``github_manager.py``
(``salvar_no_github``), com as mesmas variaveis de ambiente. Sem
token, a escrita falha com honestidade ANTES de qualquer rede; a
leitura de repo publico funciona sem token.

INTEGRACAO (descrita em RELATORIO.md, NAO aplicada aqui): o bot
chama ``escalar_para_muse`` no fim da cascata de midia e
``buscar_resultados_muse`` no agendador (1x/2 min); o app faz o
mesmo no ``processar_prompt`` e na area de rerun do chat.
"""

import base64
import hashlib
import json
import os
import posixpath
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

__all__ = [
    "REPO_PADRAO",
    "BRANCH_PADRAO",
    "PASTA_PEDIDOS",
    "PASTA_RESULTADOS",
    "TIMEOUT_SEG",
    "INTERVALO_CHECAGEM_SEG",
    "MAX_BYTES_MIDIA",
    "MAX_BYTES_FOTO",
    "MAX_PENDENTES_POR_CHAT",
    "TIPOS",
    "ORIGENS",
    "MIMES_PERMITIDOS",
    "gerar_job_id",
    "validar_pedido",
    "deve_escalar",
    "buscar_duplicado_duravel",
    "escalar_para_muse",
    "ler_resultado",
    "validar_midia",
    "marcar_entregue",
    "job_expirado",
    "buscar_resultados_muse",
    "mensagem_entrega",
    "adaptador_github",
]

# ---------------------------------------------------------------------------
# Constantes do protocolo
# ---------------------------------------------------------------------------

REPO_PADRAO = "Danilo0071/zeus_pwa"
BRANCH_PADRAO = "main"
PASTA_PEDIDOS = "ponte_muse/pedidos"
PASTA_RESULTADOS = "ponte_muse/resultados"
VERSAO_PROTOCOLO = 1

TIMEOUT_SEG = 1800            # 30 min: job sem resultado expira
INTERVALO_CHECAGEM_SEG = 120  # bot: verificar resultados 1x/2 min
MAX_BYTES_MIDIA = 50 * 1024 * 1024   # limite do Telegram p/ envio
MAX_BYTES_FOTO = 10 * 1024 * 1024    # foto de entrada (Telegram: <= 10 MB)
MAX_PENDENTES_POR_CHAT = 5    # fila cheia: recusar com honestidade

TIPOS = ("imagem", "video", "edicao_foto", "marketing", "avatar", "outro")
ORIGENS = ("telegram", "app")

# mime -> extensao (a extensao do arquivo TEM que casar com o mime).
MIMES_PERMITIDOS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "video/mp4": ".mp4",
}
MIME_POR_EXT = {".png": "image/png", ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg", ".mp4": "video/mp4"}

# Magic bytes por mime (o que a validacao confere no inicio do arquivo).
_MAGIC = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "video/mp4": (b"ftyp",),  # MP4: "ftyp" no offset 4, nao no 0
}

_API = "https://api.github.com"
_TIMEOUT_REDE = (5, 30)

# Deduplicacao em processo: chave -> (job_id, ts). Um pedido = um job;
# repetir o mesmo pedido dentro da janela devolve o job existente em
# vez de escrever outro. A deduplicacao duravel e o marcador
# ``.entregue`` + a lista de pendentes do agendador.
_REGISTRO_ENVIADOS = {}


# ---------------------------------------------------------------------------
# Utilidades puras
# ---------------------------------------------------------------------------

def _agora_iso(agora=None):
    """ISO-8601 em -03:00 (horario de Brasilia)."""
    ts = float(agora if agora is not None else time.time())
    dt = datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=-3)))
    return dt.strftime("%Y-%m-%dT%H:%M:%S-03:00")


def _normalizar_pedido(pedido):
    return re.sub(r"\s+", " ", str(pedido or "").strip().lower())


def gerar_job_id(agora=None):
    """ID unico e ordenavel: PM-AAAAMMDD-HHMMSS-XXXX (4 hex aleatorios)."""
    ts = float(agora if agora is not None else time.time())
    dt = datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=-3)))
    return "PM-%s-%s" % (dt.strftime("%Y%m%d-%H%M%S"),
                         secrets.token_hex(2).upper())


def _chave_dedup(tipo, origem, chat_id, pedido):
    base = "%s|%s|%s|%s" % (tipo, origem, chat_id, _normalizar_pedido(pedido))
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def validar_pedido(tipo, pedido, foto_bytes=None, foto_mime=None):
    """Valida o pedido antes de escrever qualquer coisa. (ok, erro)."""
    if tipo not in TIPOS:
        return False, "tipo invalido: %s (esperado um de %s)" % (
            tipo, ", ".join(TIPOS))
    if not str(pedido or "").strip():
        return False, "pedido vazio"
    if len(str(pedido)) > 2000:
        return False, "pedido longo demais (max. 2000 caracteres)"
    if foto_bytes is not None:
        if tipo != "edicao_foto":
            return False, "foto so vale para edicao_foto"
        if (foto_mime or "").lower() not in ("image/png", "image/jpeg"):
            return False, "foto precisa ser PNG ou JPEG"
        if len(foto_bytes) > MAX_BYTES_FOTO:
            return False, "foto grande demais (max. 10 MB)"
        if len(foto_bytes) == 0:
            return False, "foto vazia"
    return True, None


def _normalizar_caminho(path):
    """normpath POSIX do caminho, ou None quando nao e string valida."""
    if not isinstance(path, str) or not path:
        return None
    return posixpath.normpath(path)


def _caminho_permitido(path):
    """A ponte so escreve/le sob ponte_muse/pedidos/ e resultados/.

    Normaliza o caminho (posixpath.normpath) e re-checa o prefixo,
    para que ".." nao escape do diretorio (N1): por exemplo,
    "ponte_muse/resultados/../../esfera.jpg" normaliza para
    "esfera.jpg" e e recusado. Um ".." que fica DENTRO da arvore
    (ex.: "ponte_muse/resultados/../resultados/x.png") continua
    permitido, ja normalizado.
    """
    normal = _normalizar_caminho(path)
    if normal is None:
        return False
    return (normal == PASTA_PEDIDOS or normal == PASTA_RESULTADOS
            or normal.startswith(PASTA_PEDIDOS + "/")
            or normal.startswith(PASTA_RESULTADOS + "/"))


def job_expirado(job, agora=None):
    """True quando o job passou de TIMEOUT_SEG sem resultado.

    Um ``criado_ts`` malformado (nao-numerico) e tratado como
    expirado (N4): o job e podado com honestidade em vez de levantar
    ValueError e travar a fila. ``criado_ts`` ausente (None/0)
    continua significando "nao expirado", como antes — os patches
    sempre escrevem ``time.time()``.
    """
    ts = float(agora if agora is not None else time.time())
    try:
        criado = float((job or {}).get("criado_ts") or 0)
    except (TypeError, ValueError):
        return True
    return criado > 0 and (ts - criado) > TIMEOUT_SEG


# ---------------------------------------------------------------------------
# Validacao de midia (a barreira antes de entregar qualquer coisa)
# ---------------------------------------------------------------------------

def validar_midia(midia_bytes, mime):
    """(ok, erro). So PNG/JPEG/MP4, <= 50 MB, magic bytes conferindo.

    Qualquer outra coisa e recusada: codigo, zip, texto, mime
    desconhecido, extensao errada, arquivo vazio ou truncado. Nunca
    levanta.
    """
    mime = (mime or "").lower().strip()
    if mime not in MIMES_PERMITIDOS:
        return False, "mime nao permitido: %s" % (mime or "(vazio)")
    if not midia_bytes:
        return False, "arquivo vazio"
    if len(midia_bytes) > MAX_BYTES_MIDIA:
        return False, "arquivo grande demais (%.1f MB > 50 MB)" % (
            len(midia_bytes) / 1024.0 / 1024.0)
    if mime == "video/mp4":
        # MP4: "ftyp" no offset 4.
        if len(midia_bytes) < 12 or midia_bytes[4:8] != b"ftyp":
            return False, "bytes nao conferem com video/mp4"
        return True, None
    magias = _MAGIC.get(mime) or ()
    for magia in magias:
        if midia_bytes[:len(magia)] == magia:
            return True, None
    return False, "bytes nao conferem com %s" % mime


# ---------------------------------------------------------------------------
# Decisao de escalada (B1) e dedup duravel (N2)
# ---------------------------------------------------------------------------

def deve_escalar(res_skill):
    """True quando a cascata de midia falhou e a ponte deve ser chamada.

    Dispara em dois casos (verificado na main 4930836):

    - ``origem == "falha"``: MISS do resolver — nenhuma skill cobre o
      pedido e nenhum executor local conseguiu (ex.: video, que nunca
      tem sucesso local).
    - ``origem == "skill"`` com ``resultado {"ok": False}``: HIT de
      uma skill APRENDIDA que falhou (``zeus_cerebro_skills.py``,
      linhas ~456-474: executor falha -> ``registrar_uso(..., False)``
      e volta ``origem "skill"`` com o resultado da falha). Depois da
      primeira imagem com sucesso, a skill e aprendida e TODA falha
      seguinte de imagem passa por este HIT — sem este segundo caso a
      ponte nunca dispararia para imagem em regime (B1).

    ``origem == "aprendido"`` so ocorre com ``ok == True`` e
    ``origem == "skill"`` com ``ok == True`` ja devolveu midia/texto
    no bloco skill-first, entao nenhum dos dois escala. Qualquer outro
    formato (None, nao-dict, sem "origem") nao escala. Nunca levanta.
    """
    if not isinstance(res_skill, dict):
        return False
    if res_skill.get("origem") == "falha":
        return True
    if res_skill.get("origem") == "skill":
        resultado = res_skill.get("resultado")
        return isinstance(resultado, dict) and resultado.get("ok") is False
    return False


def buscar_duplicado_duravel(pendentes, tipo, origem, chat_id, pedido,
                             agora=None):
    """Job pendente DURAVEL com mesmo (tipo, origem, chat_id, pedido)
    dentro de 30 min, ou None.

    A lista de pendentes vive no ``assistente_estado.json`` (bot) /
    ``session_state`` (app) e SOBREVIVE ao restart — ao contrario do
    registro em processo (``_REGISTRO_ENVIADOS``), que se perde. Sem
    esta consulta, o mesmo pedido criava um segundo job depois de um
    restart (N2). Jobs expirados (> 30 min) ou com ``criado_ts``
    malformado/ausente nao contam como duplicata. Nunca levanta.
    """
    ts = float(agora if agora is not None else time.time())
    alvo = _normalizar_pedido(pedido)
    for job in (pendentes or []):
        try:
            if not isinstance(job, dict):
                continue
            if job.get("tipo") != tipo or job.get("origem") != origem:
                continue
            if str(job.get("chat_id") or "") != str(chat_id or ""):
                continue
            if _normalizar_pedido(job.get("pedido")) != alvo:
                continue
            criado = job.get("criado_ts")
            if criado is None:
                continue
            criado_f = float(criado)
            if criado_f > 0 and (ts - criado_f) <= TIMEOUT_SEG:
                return job
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Escrita do pedido na fila
# ---------------------------------------------------------------------------

def escalar_para_muse(gh, pedido, tipo, origem, chat_id, foto_bytes=None,
                      foto_mime=None, pendentes_atuais=0, chave=None,
                      agora=None, pendentes=None):
    """Escreve o pedido na fila do GitHub. Devolve::

        {"ok": bool, "job_id": str|None, "duplicado": bool,
         "erro": str|None}

    ``pendentes_atuais``: quantos jobs ja estao pendentes para este
    chat — com 5 ou mais, recusa com honestidade em vez de enfileirar
    sem fim. ``chave``: idempotencia — repetir o mesmo pedido dentro
    de 30 min devolve o job existente (``duplicado: True``) sem
    escrever outro arquivo. ``pendentes``: lista DURAVEL de jobs
    pendentes (a do agendador, que sobrevive ao restart) — quando
    passada, e consultada antes de escalar, para o mesmo pedido nao
    criar um segundo job depois de um restart (N2). Nunca levanta.
    """
    ts = float(agora if agora is not None else time.time())
    ok, erro = validar_pedido(tipo, pedido, foto_bytes, foto_mime)
    if not ok:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": erro}
    if origem not in ORIGENS:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "origem invalida: %s" % origem}
    if not str(chat_id or "").strip():
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "chat_id vazio"}
    try:
        _n_pendentes = int(pendentes_atuais or 0)
    except (TypeError, ValueError):
        _n_pendentes = 0  # N3: entrada nao-numerica nao levanta
    if _n_pendentes >= MAX_PENDENTES_POR_CHAT:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "fila cheia: ja ha %d pedidos seus aguardando "
                        "a Muse" % MAX_PENDENTES_POR_CHAT}
    if gh is None:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "sem acesso ao GitHub neste host"}

    chave = chave or _chave_dedup(tipo, origem, chat_id, pedido)
    anterior = _REGISTRO_ENVIADOS.get(chave)
    if anterior and (ts - anterior[1]) <= TIMEOUT_SEG:
        return {"ok": True, "job_id": anterior[0], "duplicado": True,
                "erro": None}
    # N2: dedup duravel — a lista de pendentes sobrevive ao restart,
    # o registro em processo nao. Um job duravel igual (mesmo tipo /
    # origem / chat / pedido, dentro de 30 min) e reutilizado em vez
    # de escrever um segundo arquivo. A janela fica ancorada no
    # criado_ts ORIGINAL do job, para nao estender o dedup alem dos
    # 30 min do protocolo.
    if pendentes is not None:
        _dup = buscar_duplicado_duravel(pendentes, tipo, origem, chat_id,
                                        pedido, ts)
        if _dup is not None:
            try:
                _dup_ts = float(_dup.get("criado_ts") or 0)
            except (TypeError, ValueError):
                _dup_ts = ts
            _REGISTRO_ENVIADOS[chave] = (_dup["job_id"],
                                         _dup_ts if _dup_ts > 0 else ts)
            return {"ok": True, "job_id": _dup["job_id"],
                    "duplicado": True, "erro": None}

    job_id = gerar_job_id(ts)
    foto_nome = None
    if foto_bytes is not None:
        foto_nome = "%s.foto.b64" % job_id
        caminho_foto = "%s/%s" % (PASTA_PEDIDOS, foto_nome)
        try:
            res = gh.enviar_texto(
                caminho_foto,
                base64.b64encode(foto_bytes).decode("ascii"),
                "Ponte Muse: foto do job %s" % job_id)
        except Exception as exc:
            return {"ok": False, "job_id": None, "duplicado": False,
                    "erro": "falha ao enviar a foto: %s" % str(exc)[:120]}
        if not (isinstance(res, dict) and res.get("ok")):
            return {"ok": False, "job_id": None, "duplicado": False,
                    "erro": "falha ao enviar a foto: %s" % (
                        (res or {}).get("erro") or "sem detalhe")[:120]}

    job = {
        "job_id": job_id,
        "criado_em": _agora_iso(ts),
        "criado_ts": ts,
        "origem": origem,
        "chat_id": str(chat_id),
        "tipo": tipo,
        "pedido": str(pedido).strip(),
        "foto": foto_nome,
        "foto_mime": (foto_mime or "").lower() if foto_bytes is not None else None,
        "status": "pendente",
        "versao_protocolo": VERSAO_PROTOCOLO,
    }
    try:
        res = gh.enviar_texto(
            "%s/%s.json" % (PASTA_PEDIDOS, job_id),
            json.dumps(job, ensure_ascii=False, indent=2),
            "Ponte Muse: pedido %s (%s)" % (job_id, tipo))
    except Exception as exc:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "falha ao escrever o pedido: %s" % str(exc)[:120]}
    if not (isinstance(res, dict) and res.get("ok")):
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "falha ao escrever o pedido: %s" % (
                    (res or {}).get("erro") or "sem detalhe")[:120]}
    _REGISTRO_ENVIADOS[chave] = (job_id, ts)
    return {"ok": True, "job_id": job_id, "duplicado": False, "erro": None}


# ---------------------------------------------------------------------------
# Leitura do resultado
# ---------------------------------------------------------------------------

def ler_resultado(gh, job_id):
    """Le ``ponte_muse/resultados/<job_id>.json``.

    Devolve o dict do resultado, ou None quando ainda nao ha resultado
    (404). Resultado com JSON invalido ou fora do esquema devolve
    ``{"status": "erro", "erro": ...}`` para nao travar a fila. Nunca
    levanta.
    """
    if not job_id or not re.fullmatch(r"PM-[0-9]{8}-[0-9]{6}-[0-9A-F]{4}",
                                      str(job_id)):
        return {"status": "erro", "job_id": job_id,
                "erro": "job_id invalido"}
    if gh is None:
        return None
    try:
        res = gh.ler_texto("%s/%s.json" % (PASTA_RESULTADOS, job_id))
    except Exception:
        return None
    if not (isinstance(res, dict) and res.get("ok")):
        return None  # sem resultado ainda (404) ou leitura falhou: adia
    try:
        dados = json.loads(res.get("conteudo") or "")
    except Exception:
        return {"status": "erro", "job_id": job_id,
                "erro": "resultado com JSON invalido"}
    if not isinstance(dados, dict) or dados.get("job_id") != job_id:
        return {"status": "erro", "job_id": job_id,
                "erro": "resultado fora do esquema"}
    if dados.get("status") not in ("pronto", "erro"):
        return {"status": "erro", "job_id": job_id,
                "erro": "resultado com status desconhecido"}
    return dados


def marcar_entregue(gh, job_id, agora=None):
    """Escreve o marcador ``<job_id>.entregue``. Devolve True/False.

    Sem marcador, o mesmo resultado seria entregue de novo no proximo
    tick. A entrega so e considerada feita depois que o marcador
    existe; se a escrita falhar, o chamador deve tentar de novo (e
    aceitar o risco de duplicar uma vez, nunca de perder a entrega).
    """
    if gh is None or not job_id:
        return False
    ts = float(agora if agora is not None else time.time())
    marcador = {"job_id": job_id, "entregue_em": _agora_iso(ts),
                "entregue_ts": ts}
    try:
        res = gh.enviar_texto(
            "%s/%s.entregue" % (PASTA_RESULTADOS, job_id),
            json.dumps(marcador, ensure_ascii=False, indent=2),
            "Ponte Muse: job %s entregue" % job_id)
    except Exception:
        return False
    return bool(isinstance(res, dict) and res.get("ok"))


def _ja_entregue(gh, job_id):
    """True quando o marcador ``.entregue`` existe."""
    if gh is None:
        return False
    try:
        res = gh.ler_texto("%s/%s.entregue" % (PASTA_RESULTADOS, job_id))
    except Exception:
        return False
    return bool(isinstance(res, dict) and res.get("ok"))


# ---------------------------------------------------------------------------
# Verificacao dos pendentes (o que o agendador do bot chama 1x/2 min)
# ---------------------------------------------------------------------------

def _verificar_job(gh, job, ts):
    """Verifica UM job pendente.

    Devolve ``(kind, payload)``: ``("entrega", entrega)`` |
    ``("pendente", job)`` | ``("expirado", job)`` |
    ``("descartado", None)`` — descartado = ja entregue numa passada
    anterior (o marcador ``.entregue`` existe), entao o job sai da
    lista em silencio. Nunca levanta: um job ruim volta como pendente
    e nunca trava a fila dos demais (N4). Na passada seguinte, o
    ``job_expirado`` (que trata ``criado_ts`` malformado como
    expirado) poda o job com honestidade.
    """
    try:
        job_id = job["job_id"]
        if job_expirado(job, ts):
            return ("expirado", job)
        if _ja_entregue(gh, job_id):
            return ("descartado", None)  # ja entregue numa passada anterior
        resultado = ler_resultado(gh, job_id)
        if resultado is None:
            return ("pendente", job)
        if resultado.get("status") == "erro":
            marcar_entregue(gh, job_id, ts)
            return ("entrega", {
                "job_id": job_id, "chat_id": job.get("chat_id"),
                "origem": job.get("origem"), "tipo": job.get("tipo"),
                "pedido": job.get("pedido"), "status": "erro",
                "midia": None, "mime": None,
                "texto": "",
                "erro": resultado.get("erro") or "a Muse nao conseguiu "
                        "construir este pedido",
            })
        # status == "pronto": validar o arquivo antes de qualquer coisa.
        arquivo = resultado.get("arquivo") or ""
        mime = str(resultado.get("mime") or "").lower().strip()
        erro = None
        midia = None
        arquivo_norm = _normalizar_caminho(arquivo)
        if arquivo_norm is None or not _caminho_permitido(arquivo_norm):
            erro = "resultado aponta para fora de ponte_muse/"
        elif mime not in MIMES_PERMITIDOS:
            erro = "mime nao permitido: %s" % (mime or "(vazio)")
        elif not arquivo_norm.endswith(MIMES_PERMITIDOS.get(mime, "\x00")):
            erro = "extensao do arquivo nao casa com o mime"
        else:
            try:
                res = gh.ler_bytes(arquivo_norm)
            except Exception as exc:
                res = {"ok": False, "bytes": b"", "erro": str(exc)[:120]}
            if not (isinstance(res, dict) and res.get("ok")):
                erro = "nao consegui baixar o arquivo: %s" % (
                    (res or {}).get("erro") or "sem detalhe")[:120]
            else:
                midia = res.get("bytes") or b""
                ok, erro_v = validar_midia(midia, mime)
                if not ok:
                    erro = erro_v
                    midia = None
        if erro:
            marcar_entregue(gh, job_id, ts)
            return ("entrega", {
                "job_id": job_id, "chat_id": job.get("chat_id"),
                "origem": job.get("origem"), "tipo": job.get("tipo"),
                "pedido": job.get("pedido"), "status": "erro",
                "midia": None, "mime": None, "texto": "",
                "erro": "o arquivo devolvido nao passou na validacao "
                        "(%s); nao entreguei nada" % erro,
            })
        marcar_entregue(gh, job_id, ts)
        return ("entrega", {
            "job_id": job_id, "chat_id": job.get("chat_id"),
            "origem": job.get("origem"), "tipo": job.get("tipo"),
            "pedido": job.get("pedido"), "status": "pronto",
            "midia": midia, "mime": mime,
            "texto": resultado.get("texto") or "",
            "erro": None,
        })
    except Exception:
        # Um job ruim nunca trava a fila: fica pendente e os demais
        # seguem. (N4)
        return ("pendente", job)


def buscar_resultados_muse(gh, pendentes, agora=None):
    """Verifica os jobs pendentes e devolve::

        {"entregas": [...], "pendentes": [...], "expirados": [...]}

    Cada entrega::

        {"job_id", "chat_id", "origem", "tipo", "pedido",
         "status": "pronto" | "erro", "midia": bytes|None,
         "mime": str|None, "texto": str, "erro": str|None}

    Regras: job expirado (> 30 min) vai para ``expirados`` e NAO e
    mais verificado; resultado "erro" vira entrega de erro com o
    motivo; resultado "pronto" com midia invalida vira entrega de
    erro (nunca midia duvidosa); entrega so sai da lista de
    pendentes depois que o marcador ``.entregue`` foi escrito. Sem
    resultado ainda, o job continua pendente. Nunca levanta.
    """
    ts = float(agora if agora is not None else time.time())
    entregas, restantes, expirados = [], [], []
    for job in (pendentes or []):
        if not isinstance(job, dict) or not job.get("job_id"):
            continue
        kind, payload = _verificar_job(gh, job, ts)
        if kind == "entrega":
            entregas.append(payload)
        elif kind == "expirado":
            expirados.append(payload)
        elif kind == "pendente":
            restantes.append(payload)
        # "descartado": ja entregue antes; sai da lista em silencio.
    return {"entregas": entregas, "pendentes": restantes,
            "expirados": expirados}


# ---------------------------------------------------------------------------
# Texto para o usuario (voz do Zeus, 1a pessoa, honesto)
# ---------------------------------------------------------------------------

def mensagem_entrega(entrega, tipo_msg="pronto"):
    """Texto que acompanha a entrega no chat (Telegram/app).

    ``tipo_msg``: "pronto" | "erro" | "expirado" | "escalado".
    Curto, em 1a pessoa, sem prometer o que nao foi feito.
    """
    pedido = str((entrega or {}).get("pedido") or "").strip()
    curto = (pedido[:80] + "…") if len(pedido) > 80 else pedido
    if tipo_msg == "pronto":
        base = "✅ Pronto — a Muse construiu e eu trouxe pra você."
        return ("%s %s" % (base, (entrega or {}).get("texto") or "")
                ).strip() if (entrega or {}).get("texto") else base
    if tipo_msg == "erro":
        motivo = (entrega or {}).get("erro") or "sem motivo informado"
        return ("⚠️ Pedi pra Muse construir %s, mas não deu: %s. "
                "Se quiser, pede de novo com outros detalhes."
                % ("“%s”" % curto if curto else "isso", motivo))
    if tipo_msg == "expirado":
        return ("⏳ Pedi pra Muse construir %s, mas ela ainda não "
                "devolveu em 30 minutos. Não vou ficar esperando — se "
                "quiser, pede de novo."
                % ("“%s”" % curto if curto else "isso"))
    # escalado: logo depois de escrever o pedido na fila.
    return ("🔨 Não consegui construir %s sozinho, então pedi pra "
            "Muse fazer. Te aviso aqui quando estiver pronto."
            % ("“%s”" % curto if curto else "isso"))


# ---------------------------------------------------------------------------
# Adaptador GitHub (stdlib-only; mesmo padrao de agente_github.py e
# github_manager.py: Contents API, GET sha + PUT base64, retry 1x em
# 409/422; token so via env; nunca aparece em erro ou log).
# ---------------------------------------------------------------------------

class AdaptadorGitHub(object):
    """Adaptador minimo para a ponte: ler_texto / ler_bytes /
    enviar_texto sobre a API de conteudo do GitHub.

    Leitura de repo publico funciona sem token; escrita exige
    ``GITHUB_API_KEY`` ou ``GITHUB_TOKEN`` com Contents: Read and
    write no repo. Sem token, a escrita falha ANTES de qualquer rede.
    """

    def __init__(self, repo=REPO_PADRAO, branch=BRANCH_PADRAO,
                 token=None):
        self.repo = repo or REPO_PADRAO
        self.branch = branch or BRANCH_PADRAO
        self.token = ((token or os.environ.get("GITHUB_API_KEY", "")
                       or os.environ.get("GITHUB_TOKEN", "")).strip()
                      or None)

    # -- infra ----------------------------------------------------------
    def _headers(self, aceitar=None):
        h = {"Accept": aceitar or "application/vnd.github+json",
             "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        return h

    def _req(self, method, url, corpo=None, aceitar=None):
        req = urllib.request.Request(url, method=method,
                                     headers=self._headers(aceitar))
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode("utf-8")
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, data=dados,
                                        timeout=_TIMEOUT_REDE[1]) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            try:
                corpo_erro = exc.read().decode("utf-8", "replace")
            except Exception:
                corpo_erro = ""
            return exc.code, corpo_erro.encode("utf-8", "replace")
        except Exception as exc:
            return 0, ("erro de rede: %s: %s"
                       % (exc.__class__.__name__, exc))[:200].encode(
                           "utf-8", "replace")

    def _url_conteudo(self, path):
        return "%s/repos/%s/contents/%s" % (_API, self.repo, path)

    def _erro_http(self, status, corpo_bytes):
        if status == 0:
            try:
                return corpo_bytes.decode("utf-8", "replace")[:200]
            except Exception:
                return "erro de rede"
        try:
            dados = json.loads(corpo_bytes.decode("utf-8", "replace"))
            if isinstance(dados, dict) and dados.get("message"):
                return str(dados["message"])[:200]
        except Exception:
            pass
        return "GitHub respondeu HTTP %s" % status

    # -- protocolo ------------------------------------------------------
    def ler_texto(self, path):
        """GET contents -> {"ok", "conteudo", "erro"} (404 = ok False)."""
        normal = _normalizar_caminho(path)
        if normal is None or not _caminho_permitido(normal):
            return {"ok": False, "conteudo": "",
                    "erro": "caminho fora de ponte_muse/"}
        status, corpo = self._req(
            "GET", self._url_conteudo(normal) + "?ref=" + self.branch)
        if status != 200:
            return {"ok": False, "conteudo": "",
                    "erro": self._erro_http(status, corpo)}
        try:
            dados = json.loads(corpo.decode("utf-8", "replace"))
            texto = base64.b64decode(dados.get("content", "")).decode(
                "utf-8")
        except Exception:
            return {"ok": False, "conteudo": "",
                    "erro": "conteudo nao decodificavel (base64/utf-8)"}
        return {"ok": True, "conteudo": texto, "erro": None}

    def ler_bytes(self, path):
        """GET contents com Accept raw -> {"ok", "bytes", "erro"}.

        (``agente_github.GitHubClient.ler_arquivo`` decodifica como
        UTF-8 e NAO serve para midia binaria; por isso a leitura crua
        vive aqui.)
        """
        normal = _normalizar_caminho(path)
        if normal is None or not _caminho_permitido(normal):
            return {"ok": False, "bytes": b"",
                    "erro": "caminho fora de ponte_muse/"}
        status, corpo = self._req(
            "GET", self._url_conteudo(normal) + "?ref=" + self.branch,
            aceitar="application/vnd.github.raw")
        if status != 200:
            return {"ok": False, "bytes": b"",
                    "erro": self._erro_http(status, corpo)}
        return {"ok": True, "bytes": corpo, "erro": None}

    def enviar_texto(self, path, conteudo, mensagem):
        """PUT contents (GET sha antes; retry 1x em 409/422)."""
        normal = _normalizar_caminho(path)
        if normal is None or not _caminho_permitido(normal):
            return {"ok": False, "erro": "caminho fora de ponte_muse/"}
        if not self.token:
            return {"ok": False,
                    "erro": "sem chave do GitHub (GITHUB_API_KEY ou "
                            "GITHUB_TOKEN ausente neste host)"}
        for tentativa in range(2):
            sha = None
            status, corpo = self._req(
                "GET", self._url_conteudo(normal) + "?ref=" + self.branch)
            if status == 200:
                try:
                    sha = json.loads(
                        corpo.decode("utf-8", "replace")).get("sha")
                except Exception:
                    sha = None
            elif status not in (404,):
                return {"ok": False,
                        "erro": self._erro_http(status, corpo)}
            payload = {
                "message": str(mensagem or "Ponte Muse")[:200],
                "content": base64.b64encode(
                    str(conteudo).encode("utf-8")).decode("ascii"),
                "branch": self.branch,
            }
            if sha:
                payload["sha"] = sha
            status, corpo = self._req("PUT", self._url_conteudo(normal),
                                      corpo=payload)
            if status in (200, 201):
                return {"ok": True, "erro": None}
            if status in (409, 422) and tentativa == 0:
                continue
            dica = (" (o token precisa de Contents: Read and write)"
                    if status in (401, 403, 404) else "")
            return {"ok": False,
                    "erro": self._erro_http(status, corpo) + dica}
        return {"ok": False, "erro": "conflito ao salvar no GitHub"}


def adaptador_github(repo=REPO_PADRAO, branch=BRANCH_PADRAO, token=None):
    """Fabrica o adaptador padrao (mesmo padrao de escrita GitHub do
    Zeus; sem token, so leitura publica funciona)."""
    return AdaptadorGitHub(repo=repo, branch=branch, token=token)
