"""ZEUS :: VOZ — FILTROS DE RUÍDO, VAD E QUALIDADE DE TRANSCRIÇÃO.

Modulo PURO (stdlib-only): nao importa nada do repo, nao le
segredos, nao toca em B2, trader, avatar ou persona. Toda
integracao com o app/bot (transcrever, chat, TTS) chega por
adaptadores injetados — o modulo decide, os adaptadores executam.

POR QUE ESTE MODULO EXISTE (pedido do Danilo, 2026-12-09 19:02 -03):
o modulo de interpretacao de voz "interpreta muito mal, demora a
entender, ele nunca sabe quando parou de escutar, e pega ruido
externo". Verificado no codigo (main 4930836):
- O JS do avatar JA tem VAD (Analyser RMS, app.py:5547 vadTick):
  calibra o limiar UMA VEZ (primeiras 8 amostras) e nunca mais
  re-adapta — se o ambiente fica mais barulhento, o limiar fica
  baixo e o ruido dispara "fala". Nao ha debounce (1 quadro acima
  do limiar ja marca fala).
- O audio vai inteiro para a Groq (webm/opus ou mp4/aac), com
  2 s de silencio no fim + silencio do inicio: o Whisper demora
  mais e ALUCINA em cima de ruido (o codigo atual so filtra
  "legendas pela comunidade" e texto < 2 chars).
- O Python nao sabe se o microfone parou: micBroken so aparece
  no texto do iframe; o estado "ouvindo" do modo ao vivo (fase)
  fica preso em "transcrevendo"/"falando" entre turnos (N4 da
  verificacao da voz ao vivo).

O QUE ESTE MODULO ENTREGA:
1. Filtro de ruido + VAD em Python (WAV/PCM): decodifica WAV
   (stdlib `wave`), calibra o piso de ruido (percentil 20),
   limiar adaptativo, debounce de fala, corte de silencio nas
   pontas com padding. Trecho que e so ruido NAO vai para a
   Groq — avisa "so ouvi ruido".
2. Transcricao com qualidade: 2a tentativa com prompt de
   contexto quando a confianca e baixa; usa verbose_json da
   Groq (no_speech_prob / avg_logprob) quando o adaptador
   devolve meta, e heuristicas de texto quando nao devolve.
   Baixa confianca final vira "nao entendi, pode repetir?" —
   NUNCA devolve lixo como se fosse o que o usuario disse.
3. Indicador de estado explicito: fase sempre definida
   (ouvindo / ouvindo_ruido / transcrevendo / pensando /
   falando / desligado) com texto + cor + motivo, para o app
   exibir e para o Telegram responder com honestidade. Quando
   o modo para, o usuario ve NA HORA que parou e por que.

LIMITE HONESTO CENTRAL (ler antes de integrar):
- Python stdlib NAO decodifica Opus/AAC: `wave` so le WAV e
  `audioop` foi removido no Python 3.13 (o bot roda 3.14).
  O filtro real (RMS/VAD/corte) SO funciona se o audio chegar
  como WAV. O patch de integracao (INTEGRACAO-PATCH.md, JS-2)
  troca a captura do navegador para WAV 16 kHz mono via
  AudioWorklet (com fallback para o MediaRecorder atual).
  Enquanto o audio chegar como webm/mp4/ogg, processar_audio
  devolve acao "passar" com filtrado=False e motivo honesto —
  nunca finge que filtrou.
- O filtro nao faz milagre com ruido MUITO alto: se o ruido
  for tao alto quanto a voz (SNR < ~6 dB), fala e ruido se
  confundem e o modulo pode rejeitar o turno; o
  noiseSuppression do navegador (ja ligado no getUserMedia) e
  o microfone perto da boca continuam sendo a primeira defesa.
- O Whisper continua com timeout de 60 s (app e bot).
"""

import io
import math
import re
import struct
import wave
from array import array
from collections import Counter

# ------------------------------------------------------------------
# Constantes
# ------------------------------------------------------------------

PROMPT_BASE = "Conversa em português do Brasil com o assistente Zeus."

# Mesmo teto do modo ao vivo (15 MB) + teto de duracao alinhado ao
# limite do bot (120 s): um blob longo demais falharia no timeout
# de 60 s da transcricao de qualquer jeito.
MAX_AUDIO_BYTES = 15 * 1024 * 1024
MAX_DURACAO_S = 120
TAXA_MINIMA_HZ = 8000

# VAD: quadros de 30 ms; fala exige 4 quadros seguidos acima do
# limiar (120 ms — debounce contra pico de ruido); hangover de 6
# quadros (180 ms) segura a fala em pausas curtas; segmentos com
# menos de 300 ms sao descartados (o JS ja descarta < 350 ms).
QUADRO_MS = 30
MIN_QUADROS_FALA = 4
HANGOVER_QUADROS = 6
MIN_FALA_MS = 300
PADDING_MS = 200

# Limiar adaptativo: piso = percentil 20 do RMS; limiar =
# piso * 3, travado entre 0.012 e 0.08 (escala -1..1).
PISO_PERCENTIL = 20
FATOR_LIMIAR = 3.0
LIMIAR_MIN = 0.012
LIMIAR_MAX = 0.08

# Confianca (verbose_json da Groq; ver Groq docs: response_format
# verbose_json devolve segmentos com avg_logprob e no_speech_prob).
LIMIAR_NO_SPEECH = 0.6
LIMIAR_LOGPROB_BAIXA = -1.0
LIMIAR_LOGPROB_ALTA = -0.4

MARCADORES_ALUCINACAO = (
    "legendas pela comunidade",
    "legenda criada pela comunidade",
    "obrigado por assistir",
    "inscreva-se no canal",
    "deixe seu like",
    "se inscreva no canal",
)

MSG_SO_RUIDO = "🔇 Só ouvi ruído — não enviei nada para transcrever. Pode falar de novo?"
MSG_NAO_ENTENDI = "⚠️ Não consegui entender. Pode repetir?"

FASES = ("desligado", "ouvindo", "ouvindo_ruido", "transcrevendo",
         "pensando", "falando")

INDICADOR = {
    "desligado": {"icone": "⏸️", "texto": "Parado", "cor": "#6b7280"},
    "ouvindo": {"icone": "🎙️", "texto": "Ouvindo...", "cor": "#22c55e"},
    "ouvindo_ruido": {"icone": "🔇", "texto": "Só ruído — aguardando sua voz...",
                      "cor": "#f59e0b"},
    "transcrevendo": {"icone": "✍️", "texto": "Transcrevendo...",
                      "cor": "#3b82f6"},
    "pensando": {"icone": "💭", "texto": "Pensando...", "cor": "#3b82f6"},
    "falando": {"icone": "🗣️", "texto": "Zeus falando...", "cor": "#a855f7"},
}


# ------------------------------------------------------------------
# 1. WAV: decodificar / codificar (stdlib `wave` + `array`)
# ------------------------------------------------------------------

def _pcm_para_float(raw, largura, canais):
    """Bytes PCM -> array('f') mono em -1..1. None se largura invalida."""
    if largura == 2:
        a = array("h")
        a.frombytes(raw)
        if a.itemsize != 2:
            return None
        import sys
        if sys.byteorder == "big":
            a.byteswap()
        vals = array("f", (v / 32768.0 for v in a))
    elif largura == 1:
        a = array("B")
        a.frombytes(raw)
        vals = array("f", ((v - 128) / 128.0 for v in a))
    elif largura == 3:
        vals = array("f")
        for i in range(0, len(raw) - 2, 3):
            v = int.from_bytes(raw[i:i + 3], "little", signed=True)
            vals.append(v / 8388608.0)
    elif largura == 4:
        a = array("i")
        a.frombytes(raw)
        import sys
        if sys.byteorder == "big":
            a.byteswap()
        vals = array("f", (v / 2147483648.0 for v in a))
    else:
        return None
    if canais and canais > 1:
        passo = canais
        vals = array("f", (
            sum(vals[i + c] for c in range(passo)) / passo
            for i in range(0, len(vals) - passo + 1, passo)
        ))
    return vals


def decodificar_wav(audio_bytes):
    """Decodifica WAV PCM -> (dados, erro).

    dados = {"amostras": array('f') mono -1..1, "taxa": int,
             "duracao_s": float}. Erro "" em sucesso. Nunca levanta.
    A duracao e checada no cabecalho ANTES de decodificar as
    amostras (um WAV de 120 s tem milhoes de amostras).
    """
    try:
        if not audio_bytes or len(audio_bytes) < 44:
            return None, "áudio vazio ou curto demais para WAV"
        bio = io.BytesIO(audio_bytes)
        with wave.open(bio, "rb") as w:
            canais = w.getnchannels()
            largura = w.getsampwidth()
            taxa = w.getframerate()
            n = w.getnframes()
            if not taxa or taxa < TAXA_MINIMA_HZ:
                return None, "taxa de amostragem inválida (%s Hz)" % taxa
            duracao = n / float(taxa)
            if duracao > MAX_DURACAO_S:
                return None, ("áudio longo demais (%.0f s; máx. %d s por turno)"
                              % (duracao, MAX_DURACAO_S))
            if n == 0:
                return None, "WAV sem amostras"
            raw = w.readframes(n)
        amostras = _pcm_para_float(raw, largura, canais)
        if amostras is None:
            return None, "formato WAV não suportado (largura %d bytes)" % largura
        # N6: duracao_s vem das AMOSTRAS decodificadas, nao do
        # cabecalho (um cabecalho mentiroso distorcia o campo). O
        # cheque de > 120 s continua sendo o do cabecalho, ANTES
        # de decodificar (fail-closed); o valor reportado e o real.
        duracao = len(amostras) / float(taxa) if taxa else 0.0
        return {"amostras": amostras, "taxa": taxa,
                "duracao_s": duracao}, ""
    except Exception as exc:
        return None, "WAV inválido: %s" % exc


def codificar_wav(amostras, taxa):
    """array('f') mono -1..1 -> bytes WAV 16-bit mono. Nunca levanta
    para entrada valida (amostras vazias devolvem WAV vazio)."""
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(taxa))
        ints = array("h", (
            max(-32768, min(32767, int(round(v * 32767))))
            for v in amostras
        ))
        w.writeframes(ints.tobytes())
    return bio.getvalue()


# ------------------------------------------------------------------
# 2. RMS / VAD
# ------------------------------------------------------------------

def _percentil(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def rms_por_quadro(amostras, taxa, quadro_ms=QUADRO_MS):
    """RMS por quadro de `quadro_ms` milissegundos."""
    por_quadro = max(1, int(taxa * quadro_ms / 1000.0))
    out = []
    for i in range(0, len(amostras), por_quadro):
        bloco = amostras[i:i + por_quadro]
        if not bloco:
            break
        s = 0.0
        for v in bloco:
            s += v * v
        out.append(math.sqrt(s / len(bloco)))
    return out


def calibrar_ruido(rms):
    """Piso de ruido (percentil 20 do RMS) e limiar adaptativo.

    Devolve (piso, limiar): limiar = piso * 3, travado entre
    LIMIAR_MIN e LIMIAR_MAX. O percentil 20 e robusto porque o
    trecho tem silencio + fala: o piso vem das partes quietas.
    """
    if not rms:
        return 0.0, LIMIAR_MIN
    piso = _percentil(rms, PISO_PERCENTIL)
    limiar = max(LIMIAR_MIN, min(LIMIAR_MAX, piso * FATOR_LIMIAR))
    return piso, limiar


def detectar_fala(rms, limiar, quadro_ms=QUADRO_MS,
                  min_quadros=MIN_QUADROS_FALA,
                  hangover=HANGOVER_QUADROS):
    """Segmentos de fala em indices de quadro (inicio, fim).

    Debounce: a fala so comeca apos `min_quadros` seguidos acima
    do limiar (um pico isolado de ruido nao dispara); hangover
    segura `hangover` quadros apos a ultima voz (pausa curta nao
    corta a frase). Segmentos < MIN_FALA_MS sao descartados.
    Devolve {"tem_fala", "segmentos", "fracao_fala", "max_rms",
             "quadros_fala"}.
    """
    segmentos = []
    inicio = None
    acima = 0
    abaixo = 0
    for i, v in enumerate(rms):
        if v > limiar:
            acima += 1
            abaixo = 0
            if inicio is None and acima >= min_quadros:
                inicio = i - min_quadros + 1
        else:
            if inicio is not None:
                abaixo += 1
                if abaixo > hangover:
                    segmentos.append((inicio, i - abaixo))
                    inicio = None
                    acima = 0
                    abaixo = 0
            else:
                acima = 0
    if inicio is not None:
        segmentos.append((inicio, len(rms) - 1))
    min_len = max(1, int(math.ceil(MIN_FALA_MS / float(quadro_ms))))
    segmentos = [(a, b) for (a, b) in segmentos
                 if (b - a + 1) >= min_len]
    quadros_fala = sum(b - a + 1 for a, b in segmentos)
    return {
        "tem_fala": bool(segmentos),
        "segmentos": segmentos,
        "fracao_fala": (quadros_fala / len(rms)) if rms else 0.0,
        "max_rms": max(rms) if rms else 0.0,
        "quadros_fala": quadros_fala,
    }


def cortar_silencio(amostras, taxa, quadro_ms=QUADRO_MS,
                    padding_ms=PADDING_MS):
    """Corta silencio/ruido das pontas, mantendo padding.

    Devolve (cortadas, meta) — cortadas e None quando nao ha fala
    (meta traz motivo "só ruído"). meta: tem_fala, piso, limiar,
    snr_db, duracao_original_s, duracao_cortada_s, fracao_fala.
    """
    rms = rms_por_quadro(amostras, taxa, quadro_ms)
    piso, limiar = calibrar_ruido(rms)
    det = detectar_fala(rms, limiar, quadro_ms)
    duracao = len(amostras) / float(taxa) if taxa else 0.0
    snr = None
    if piso > 0 and det["max_rms"] > 0:
        snr = 20.0 * math.log10(det["max_rms"] / piso)
    meta = {
        "tem_fala": det["tem_fala"],
        "piso": piso,
        "limiar": limiar,
        "snr_db": snr,
        "fracao_fala": det["fracao_fala"],
        "duracao_original_s": duracao,
        "duracao_cortada_s": 0.0,
    }
    if not det["tem_fala"]:
        meta["motivo"] = "só ruído"
        return None, meta
    por_quadro = max(1, int(taxa * quadro_ms / 1000.0))
    pad = int(taxa * padding_ms / 1000.0)
    a = max(0, det["segmentos"][0][0] * por_quadro - pad)
    b = min(len(amostras),
            (det["segmentos"][-1][1] + 1) * por_quadro + pad)
    meta["duracao_cortada_s"] = (b - a) / float(taxa) if taxa else 0.0
    return amostras[a:b], meta


# ------------------------------------------------------------------
# 3. Filtro orquestrador: processar_audio
# ------------------------------------------------------------------

def processar_audio(audio_bytes, mime=""):
    """Filtro de ruido + corte de silencio ANTES da transcricao.

    Devolve {"ok", "acao", "audio", "mime", "mensagem", "meta"}:
    - acao "transcrever": audio (WAV cortado, 16-bit mono) pronto
      para o Whisper; meta traz duracoes, snr_db, filtrado=True.
    - acao "so_ruido": nao enviar nada a Groq; mostrar mensagem.
    - acao "passar": formato comprimido (webm/mp4/ogg) — o filtro
      stdlib nao decodifica Opus/AAC; segue o audio original com
      meta filtrado=False e motivo honesto. Nunca finge filtrar.
    - ok False: erro honesto (vazio, grande, longo, WAV invalido).
    Nunca levanta.
    """
    if not audio_bytes:
        return {"ok": False, "acao": "erro", "audio": None, "mime": mime,
                "mensagem": "⚠️ Áudio vazio.", "meta": {}}
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        return {"ok": False, "acao": "erro", "audio": None, "mime": mime,
                "mensagem": "⚠️ Áudio grande demais (máx. 15 MB por turno).",
                "meta": {}}
    base = (mime or "").split(";")[0].strip().lower()
    # N3: mime vazio/ausente nao significa "nao e WAV" — farejar
    # os bytes magicos RIFF/WAVE antes de desistir de filtrar.
    if not base and len(audio_bytes) >= 12 \
            and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        base = "audio/wav"
        mime = "audio/wav"
    if "wav" not in base:
        return {"ok": True, "acao": "passar", "audio": audio_bytes,
                "mime": mime, "mensagem": None,
                "meta": {"filtrado": False,
                         "motivo": ("formato comprimido (%s) — o filtro de "
                                    "ruído exige WAV (ver patch JS-2)"
                                    % (base or "mime ausente"))}}
    dados, erro = decodificar_wav(audio_bytes)
    if erro:
        return {"ok": False, "acao": "erro", "audio": None, "mime": mime,
                "mensagem": "⚠️ " + erro, "meta": {}}
    cortadas, meta = cortar_silencio(dados["amostras"], dados["taxa"])
    meta["filtrado"] = True
    if cortadas is None:
        return {"ok": True, "acao": "so_ruido", "audio": None,
                "mime": mime, "mensagem": MSG_SO_RUIDO, "meta": meta}
    return {"ok": True, "acao": "transcrever",
            "audio": codificar_wav(cortadas, dados["taxa"]),
            "mime": "audio/wav", "mensagem": None, "meta": meta}


def deve_processar(estado):
    """True so com o modo ao vivo ligado. A integracao checa antes
    do filtro: modo desligado nunca transcreve (nem filtra)."""
    return bool((estado or {}).get("ativo"))


def preparar_turno(estado, audio_bytes, mime=""):
    """Porta de entrada do turno filtrado.

    Devolve {"acao", "audio", "mime", "mensagem", "meta"}:
    - "ignorar": modo desligado — o chamador nao faz NADA.
    - "so_ruido": mostrar a mensagem e continuar ouvindo, sem
      chamar a Groq e sem contar no disjuntor (nao foi falha).
    - "transcrever"/"passar": seguir para executar_turno com o
      audio devolvido (cortado, ou o original no "passar").
    - "erro": mostrar a mensagem honesta.
    Nunca levanta.
    """
    if not deve_processar(estado):
        return {"acao": "ignorar", "audio": None, "mime": mime,
                "mensagem": None, "meta": {}}
    res = processar_audio(audio_bytes, mime)
    if not res["ok"]:
        return {"acao": "erro", "audio": None, "mime": mime,
                "mensagem": res["mensagem"], "meta": res.get("meta", {})}
    return {"acao": res["acao"], "audio": res["audio"],
            "mime": res["mime"], "mensagem": res["mensagem"],
            "meta": res.get("meta", {})}


# ------------------------------------------------------------------
# 4. Qualidade da transcricao: avaliar + 2a tentativa com contexto
# ------------------------------------------------------------------

def avaliar_texto(texto, meta=None):
    """Confianca da transcricao: ("alta"|"media"|"baixa", motivo).

    Usa meta verbose_json quando houver (no_speech_prob,
    avg_logprob — campos OpenAI-compativeis; se a Groq nao os
    devolver, o .get() vira None e as heuristicas assumem) e
    heuristicas de texto (repeticao, marcadores de alucinacao).
    Sem meta, texto plausivel = "media" (nunca se condena um
    texto legivel por falta de metadado).
    """
    meta = meta or {}
    t = (texto or "").strip()
    # no_speech_prob primeiro: se a API diz que nao ha fala, e
    # "so ruido" mesmo com texto vazio (o caso mais comum).
    nsp = meta.get("no_speech_prob")
    if nsp is not None:
        try:
            nsp = float(nsp)
            if nsp >= LIMIAR_NO_SPEECH:
                return "baixa", "só ruído (no_speech_prob %.2f)" % nsp
        except (TypeError, ValueError):
            pass
    if not t:
        return "baixa", "texto vazio"
    baixo = t.lower()
    for m in MARCADORES_ALUCINACAO:
        if m in baixo:
            return "baixa", "marcador de alucinação (%s)" % m
    # Meta (avg_logprob) ANTES das heuristicas de texto: quando a
    # Groq devolve confianca, ela manda — as heuristicas sao
    # fallback para quando nao ha meta (ex.: transcritor antigo).
    lp = meta.get("avg_logprob")
    if lp is not None:
        try:
            lp = float(lp)
            if lp <= LIMIAR_LOGPROB_BAIXA:
                return "baixa", "confiança baixa (avg_logprob %.2f)" % lp
            if lp >= LIMIAR_LOGPROB_ALTA:
                return "alta", ""
            return "media", ""
        except (TypeError, ValueError):
            pass
    palavras = re.findall(r"[A-Za-zÀ-ÿ0-9']+", baixo)
    if palavras:
        rep = 1
        pior = 1
        for i in range(1, len(palavras)):
            rep = rep + 1 if palavras[i] == palavras[i - 1] else 1
            pior = max(pior, rep)
        if pior >= 4:
            return "baixa", "repetição (%s x%d)" % (palavras[0], pior)
        # N4: uma UNICA palavra repetida 3+ vezes ("bla bla bla",
        # "sim sim sim") e alucinacao tipica do Whisper em cima de
        # ruido — sem meta, nao passa como "media". Com meta de
        # confianca alta o bloco acima ja devolveu "alta" antes.
        if len(palavras) >= 3 and len(set(palavras)) == 1:
            return "baixa", "repetição (%s x%d)" % (palavras[0],
                                                    len(palavras))
        mais, cont = Counter(palavras).most_common(1)[0]
        if len(palavras) >= 4 and cont / float(len(palavras)) > 0.6:
            return "baixa", "texto repetitivo"
    if len(palavras) >= 2:
        return "media", ""
    if len(palavras) == 1 and len(palavras[0]) >= 2:
        return "media", ""
    return "baixa", "texto curto demais"


def montar_prompt_contexto(prompt_base, contexto):
    """Prompt da 2a tentativa: base + ultimas falas da conversa.

    A Groq limita o prompt a 224 tokens: o total e cortado em
    ~700 caracteres (margem segura). Sem contexto, volta a base.
    """
    base = (prompt_base or PROMPT_BASE).strip()
    falas = [str(f).strip() for f in (contexto or []) if str(f).strip()]
    if not falas:
        return base
    ctx = " ".join(falas[-3:])
    prompt = base + " Contexto da conversa: " + ctx
    if len(prompt) > 700:
        prompt = prompt[:700]
    return prompt


def _chamar_transcrever(transcrever, audio_bytes, mime, prompt):
    """Chama o adaptador aceitando 2 ou 3 argumentos e 2 ou 3
    retornos. Sempre devolve (texto, erro, meta). Nunca levanta.

    - 2 args (transcrever_audio atual): (texto, erro), meta = {}.
    - 3 args (transcrever_audio_meta do patch): (texto, erro, meta)
      com no_speech_prob / avg_logprob quando a Groq devolver.
    """
    try:
        try:
            res = transcrever(audio_bytes, mime, prompt)
        except TypeError:
            res = transcrever(audio_bytes, mime)
    except Exception as exc:
        return "", "Erro na transcrição: %s" % exc, {}
    try:
        if isinstance(res, tuple) and len(res) == 3:
            texto, erro, meta = res
            return (texto or "").strip(), (erro or ""), (meta or {})
        if isinstance(res, tuple) and len(res) == 2:
            texto, erro = res
            return (texto or "").strip(), (erro or ""), {}
    except Exception:
        pass
    return "", "Transcrição devolveu formato inesperado", {}


def transcrever_com_qualidade(audio_bytes, mime, *, transcrever,
                              contexto=None, prompt_base=None):
    """Transcreve com 2a tentativa quando a confianca e baixa.

    Devolve {"ok", "texto", "tentativas", "confianca", "motivo",
    "mensagem"}:
    - ok True: texto confiavel (1a ou 2a tentativa).
    - ok False + mensagem MSG_SO_RUIDO: o audio era so ruido
      (no_speech_prob alto) — SEM 2a tentativa (repetir ruido
      so queimaria uma chamada).
    - ok False + mensagem MSG_NAO_ENTENDI: 2 tentativas ruins —
      nunca devolve o lixo como texto (texto e None).
    - ok False + mensagem "⚠️ ...": erro do adaptador.
    Nunca levanta.
    """
    base = (prompt_base or PROMPT_BASE).strip()
    texto, erro, meta = _chamar_transcrever(transcrever, audio_bytes,
                                            mime, base)
    if erro:
        return {"ok": False, "texto": None, "tentativas": 1,
                "confianca": "baixa", "motivo": erro,
                "mensagem": "⚠️ " + erro}
    conf, motivo = avaliar_texto(texto, meta)
    if conf in ("alta", "media"):
        return {"ok": True, "texto": texto, "tentativas": 1,
                "confianca": conf, "motivo": "", "mensagem": None}
    if motivo.startswith("só ruído"):
        return {"ok": False, "texto": None, "tentativas": 1,
                "confianca": "baixa", "motivo": motivo,
                "mensagem": MSG_SO_RUIDO}
    prompt2 = montar_prompt_contexto(base, contexto)
    texto2, erro2, meta2 = _chamar_transcrever(transcrever, audio_bytes,
                                               mime, prompt2)
    if erro2:
        return {"ok": False, "texto": None, "tentativas": 2,
                "confianca": "baixa", "motivo": erro2,
                "mensagem": "⚠️ " + erro2}
    conf2, motivo2 = avaliar_texto(texto2, meta2)
    if conf2 in ("alta", "media"):
        return {"ok": True, "texto": texto2, "tentativas": 2,
                "confianca": conf2, "motivo": "", "mensagem": None}
    if motivo2.startswith("só ruído"):
        return {"ok": False, "texto": None, "tentativas": 2,
                "confianca": "baixa", "motivo": motivo2,
                "mensagem": MSG_SO_RUIDO}
    return {"ok": False, "texto": None, "tentativas": 2,
            "confianca": "baixa", "motivo": motivo2,
            "mensagem": MSG_NAO_ENTENDI}


def adaptador_transcrever(transcrever, contexto=None, prompt_base=None):
    """Envolve um transcritor no contrato que executar_turno do
    modo ao vivo espera: (audio_bytes, mime) -> (texto, erro).

    - ok: (texto, "").
    - "só ruído": ("", "só ruído") — a integracao trata ANTES via
      preparar_turno para nao contar no disjuntor; aqui e so a
      ultima linha de defesa.
    - baixa confianca final: ("", "não entendi...") — conta no
      disjuntor (3x seguidas = algo errado no mic/ambiente).
    Nunca levanta.
    """
    def _adaptado(audio_bytes, mime):
        res = transcrever_com_qualidade(audio_bytes, mime,
                                        transcrever=transcrever,
                                        contexto=contexto,
                                        prompt_base=prompt_base)
        if res["ok"]:
            return res["texto"], ""
        return "", res["mensagem"] or res["motivo"] or "não entendi"
    return _adaptado


# ------------------------------------------------------------------
# 5. Indicador de estado explicito
# ------------------------------------------------------------------

def definir_fase(estado, fase, motivo=None):
    """Define a fase explicitamente (corrige N4 do modo ao vivo:
    a fase sempre reflete o momento atual, nunca fica presa em
    "transcrevendo"/"falando" entre turnos). A integracao chama
    em cada transicao: audio -> transcrevendo, chat -> pensando,
    TTS -> falando, afterSpeak -> ouvindo, parada -> desligado.
    Fase fora da lista vira "ouvindo" (ativo) ou "desligado"."""
    if fase not in FASES:
        fase = "ouvindo" if estado.get("ativo") else "desligado"
    estado["fase"] = fase
    estado["fase_motivo"] = motivo or None
    return estado


def indicador(estado):
    """{fase, icone, texto, cor, motivo, texto_completo} para o app
    exibir (texto + cor). Parado sempre traz o motivo."""
    fase = estado.get("fase") or ("ouvindo" if estado.get("ativo")
                                  else "desligado")
    if fase not in INDICADOR:
        fase = "ouvindo" if estado.get("ativo") else "desligado"
    d = INDICADOR[fase]
    motivo = estado.get("fase_motivo") or estado.get("parado_motivo")
    texto = d["texto"]
    if fase == "desligado" and motivo:
        texto = "Parado — %s" % motivo
    return {"fase": fase, "icone": d["icone"], "texto": texto,
            "cor": d["cor"], "motivo": motivo,
            "texto_completo": "%s %s" % (d["icone"], texto)}


def resumo_estado_melhorado(estado):
    """Uma linha de status (substitui resumo_estado do modo ao
    vivo no patch). Ex.: "🎙️ Ouvindo... · turno 3"."""
    ind = indicador(estado)
    extra = ""
    if estado.get("ativo"):
        extra = " · turno %d" % estado.get("turno", 0)
    return "%s%s" % (ind["texto_completo"], extra)


def mensagem_parada(estado):
    """Mensagem honesta quando o modo para: o usuario ve NA HORA
    que parou de escutar e por que."""
    motivo = estado.get("parado_motivo") or estado.get("fase_motivo") or ""
    base = "⏸️ Parei de escutar"
    if motivo:
        base += " (%s)" % motivo
    return base + ". Toque em 🎙️ Voz ao vivo para ligar de novo."
