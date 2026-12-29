"""ZEUS :: VOZ AO VIVO (modo continuo, maos livres) — chat do app.

Modulo PURO (stdlib-only): nao importa nada do repo, nao le
segredos, nao toca em B2, trader, avatar ou persona. Toda
integracao com o app (transcrever, chat, TTS) chega por
adaptadores injetados — o modulo decide, os adaptadores executam.

O QUE JA EXISTIA (main 4930836, verificado no codigo):
- O avatar do app ja tem microfone com VAD (MediaRecorder +
  analyser), transcricao Groq Whisper e TTS Edge (Antonio), e o
  JS re-arma o microfone depois que o Zeus fala — MAS o estado
  "microfone ligado" (micOn) vive SO no iframe JS: o Python nao
  sabe se o modo esta ligado, nao consegue desligar por botao do
  Streamlit, e se o iframe recarregar o loop morre em silencio
  ate o usuario clicar no microfone de novo.
- Nao havia parada automatica por tempo/silencio em nivel de
  sessao nem disjuntor contra falhas repetidas de transcricao
  (com a Groq fora, o loop gravaria -> falharia -> gravaria
  para sempre, queimando chamadas).

O QUE ESTE MODULO ENTREGA:
- Estado do modo em session_state (Python e a fonte da verdade):
  ligar/desligar/alternar, fase do turno, contador de turnos,
  falhas seguidas, motivo da parada e nonce (para o JS reagir).
- Um turno completo: validar audio -> transcrever (Whisper) ->
  chat NORMAL (processar_prompt: memoria, skills, persona e
  cerebro valem) -> TTS do primeiro pedaco + pendentes.
- Guardas: modo desligado NUNCA transcreve; audio grande demais
  e recusado antes de chamar a Groq; falha de transcricao vira
  erro honesto (nunca inventa o que o usuario disse); 3 falhas
  seguidas de transcricao OU de resposta desligam o modo
  (disjuntor — o contador conta turnos falhados, qualquer que
  seja a etapa, e so zera quando um turno completa com sucesso);
  sessao para sozinha apos 30 min ou 5 min sem nenhum turno.
  Entre turnos a fase volta para "ouvindo": o steady state
  entre turnos e escuta, nao "transcrevendo"/"pensando".
- O audio gravado e DESCARTADO apos transcrever: so o texto
  fica no historico (via processar_prompt). Nada de audio vai
  para B2, disco ou memoria do Zeus.

LIMITES HONESTOS (Streamlit):
- O Streamlit nao faz push continuo: o loop mora no navegador
  e o Python so ve eventos discretos (um por rerun). A escuta
  continua depende do iframe do avatar ficar vivo; se ele
  remontar (mudanca no AVATAR_HTML), o JS re-le os args
  live_mode/live_nonce e re-arma o microfone sozinho.
- O primeiro acesso ao microfone exige gesto do usuario e
  permissao do navegador: o modo e ligado por um clique no
  botao do Streamlit (gesto valido) e, com a permissao ja dada,
  os re-armes seguintes nao precisam de novo clique. Se o
  navegador bloquear, o JS cai para MICROFONE BLOQUEADO e o
  Python mostra o erro — nunca finge que esta ouvindo.
- No Telegram nao ha voz ao vivo: a Bot API nao tem chamada
  de voz ao vivo com bot. La continua o que ja funciona
  (mensagem de voz -> transcricao -> resposta com voz).
"""

import base64
import time

MODELO_WHISPER = "whisper-large-v3-turbo"
IDIOMA_WHISPER = "pt"

# Teto do turno: 15 MB por turno, folga abaixo do limite do
# bot (20 MB). A duracao do audio nao e medida — o JS envia so
# base64 + mime, sem duracao — e o limite real de tempo e o
# timeout de 60 s da transcricao. Nao existe teto em segundos
# neste modulo (a antiga constante MAX_AUDIO_SEGUNDOS era morta
# e foi removida — ver N3).
MAX_AUDIO_BYTES = 15 * 1024 * 1024

# Disjuntor: turnos falhados seguidos (transcricao ou resposta)
# antes de desligar o modo.
MAX_FALHAS_SEGUIDAS = 3

# Parada automatica em nivel de sessao.
SESSAO_MAX_MINUTOS = 30
SEM_TURNO_MAX_SEGUNDOS = 300  # 5 min ligado sem nenhum turno

FASES = ("desligado", "ouvindo", "transcrevendo", "pensando", "falando")

MSG_NAO_ENTENDI = "⚠️ Não consegui entender. Pode repetir?"
MSG_DESLIGADO_FALHAS = (
    "⚠️ Desliguei a voz ao vivo após %d falhas seguidas de transcrição "
    "(última: %s). Toque em 🎙️ Voz ao vivo para ligar de novo."
)
MSG_DESLIGADO_CHAT = (
    "⚠️ Desliguei a voz ao vivo após %d falhas seguidas ao responder "
    "(última: %s). Toque em 🎙️ Voz ao vivo para ligar de novo."
)


def novo_estado():
    """Estado inicial do modo (guardar em st.session_state)."""
    return {
        "ativo": False,
        "fase": "desligado",
        "turno": 0,
        "falhas_seguidas": 0,
        "ultimo_erro": None,
        "iniciado_em": None,
        "ultimo_turno_em": None,
        "parado_motivo": None,
        "nonce": 0,
    }


def _agora(agora):
    return time.time() if agora is None else agora


def ligar(estado, agora=None):
    """Liga o modo: volta a ouvir do zero (falhas zeradas)."""
    agora = _agora(agora)
    estado["ativo"] = True
    estado["fase"] = "ouvindo"
    estado["falhas_seguidas"] = 0
    estado["ultimo_erro"] = None
    estado["iniciado_em"] = agora
    estado["ultimo_turno_em"] = agora
    estado["parado_motivo"] = None
    estado["nonce"] = estado.get("nonce", 0) + 1
    return estado


def desligar(estado, motivo="", agora=None):
    """Desliga o modo. Desligar sempre vence: idempotente."""
    estado["ativo"] = False
    estado["fase"] = "desligado"
    estado["parado_motivo"] = motivo or None
    estado["nonce"] = estado.get("nonce", 0) + 1
    return estado


def alternar(estado, agora=None):
    """Liga se desligado, desliga se ligado. Retorna o estado."""
    if estado.get("ativo"):
        return desligar(estado, motivo="desligado pelo usuário", agora=agora)
    return ligar(estado, agora=agora)


def validar_audio(estado, audio_bytes, mime=""):
    """Valida um audio recebido ANTES de qualquer transcricao.

    Devolve (ok, motivo). Modo desligado, audio vazio e audio
    grande demais sao recusados aqui — a Groq nunca e chamada.
    """
    if not estado.get("ativo"):
        return False, "modo desligado"
    if not audio_bytes:
        return False, "áudio vazio"
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        return False, "áudio grande demais (máx. 15 MB por turno)"
    return True, ""


def apos_transcricao(estado, texto, erro, agora=None):
    """Consome o resultado da transcricao e atualiza o estado.

    Devolve {"texto", "mensagem", "desligou"}:
    - sucesso: texto limpo, mensagem None, turno contado. O
      zeramento das falhas NAO acontece aqui: ele acontece no
      fim do turno completo, em executar_turno, apos o chat
      responder — para que falhas do chat tambem contem para o
      disjuntor (N2). Uma transcricao OK seguida de chat OK
      continua zerando; N falhas seguidas do chat desligam.
    - falha/vazio: mensagem honesta (nunca inventa fala), falhas +1;
      na 3a seguida, desliga o modo (disjuntor) e avisa.
    """
    agora = _agora(agora)
    texto = (texto or "").strip()
    if erro or not texto:
        estado["falhas_seguidas"] = estado.get("falhas_seguidas", 0) + 1
        estado["ultimo_erro"] = (erro or "sem fala aproveitável")[:200]
        if estado["falhas_seguidas"] >= MAX_FALHAS_SEGUIDAS:
            motivo = "falhas seguidas de transcrição"
            desligar(estado, motivo=motivo, agora=agora)
            return {
                "texto": None,
                "mensagem": MSG_DESLIGADO_FALHAS
                % (MAX_FALHAS_SEGUIDAS, estado["ultimo_erro"]),
                "desligou": True,
            }
        return {
            "texto": None,
            "mensagem": ("⚠️ " + erro) if erro else MSG_NAO_ENTENDI,
            "desligou": False,
        }
    estado["ultimo_erro"] = None
    estado["turno"] = estado.get("turno", 0) + 1
    estado["ultimo_turno_em"] = agora
    estado["fase"] = "pensando"
    return {"texto": texto, "mensagem": None, "desligou": False}


def verificar_limites(estado, agora=None):
    """Parada automatica em nivel de sessao.

    Devolve (deve_parar, motivo): True apos 30 min ligado ou
    5 min sem nenhum turno completo. Quem chama desliga com o
    motivo. Com o modo desligado, nunca para (False, "").
    """
    if not estado.get("ativo"):
        return False, ""
    agora = _agora(agora)
    inicio = estado.get("iniciado_em")
    if inicio is not None and (agora - inicio) > SESSAO_MAX_MINUTOS * 60:
        return True, "tempo máximo de %d minutos de voz ao vivo" % SESSAO_MAX_MINUTOS
    ultimo = estado.get("ultimo_turno_em")
    if ultimo is not None and (agora - ultimo) > SEM_TURNO_MAX_SEGUNDOS:
        return True, "sem conversa há %d minutos" % (SEM_TURNO_MAX_SEGUNDOS // 60)
    return False, ""


def resumo_estado(estado, agora=None):
    """Uma linha de status para mostrar no app.

    A fase mostrada e o steady state entre turnos: com o modo
    ligado e nenhum turno em andamento, o sistema esta ouvindo.
    As fases "transcrevendo"/"pensando" sao transientes
    dentro de um turno (executar_turno as usa durante a chamada
    e volta a fase para "ouvindo" ao fim de cada turno em que o
    modo continua ligado — N4).
    """
    if not estado.get("ativo"):
        motivo = estado.get("parado_motivo")
        base = "⏸️ Voz ao vivo desligada"
        return base + (" (%s)" % motivo if motivo else "")
    fase = estado.get("fase", "ouvindo")
    return "🎙️ Voz ao vivo: %s · turno %d" % (fase, estado.get("turno", 0))


def args_componente(estado):
    """Args que o app passa ao componente do avatar.

    live_mode: o Python e a fonte da verdade; o JS liga/desliga
    o microfone por ele (e re-arma sozinho apos remontar).
    live_nonce: sobe a cada ligar/desligar para o JS reagir
    mesmo que live_mode nao tenha mudado de valor.
    """
    return {
        "live_mode": bool(estado.get("ativo")),
        "live_nonce": int(estado.get("nonce", 0)),
    }


def adaptador_tts(sintetizar_pedaco, usar_edge):
    """Devolve o adaptador de TTS conforme o motor escolhido (N1).

    O app so sintetiza Edge quando tts_engine == "edge"
    (app.py:6653); com TTS do navegador, o JS ignora audio_list
    e fala pela voz do navegador. Sem este guarda, o modo ao
    vivo sintetizaria Edge a toa (e o dreno, os pendentes).
    Com usar_edge False, devolve um adaptador que retorna None
    — nenhuma chamada Edge acontece e a resposta em texto segue.
    """
    if usar_edge:
        return sintetizar_pedaco

    def _sem_sintese(texto, voz, rate=1.0):
        return None

    return _sem_sintese


def executar_turno(estado, audio_bytes, mime, *, transcrever, processar,
                   sintetizar_pedaco, dividir_em_frases, limpar_para_fala,
                   voz, rate=1.0, agora=None):
    """Executa UM turno de voz ao vivo com adaptadores injetados.

    transcrever(audio_bytes, mime) -> (texto, erro): mesma
        assinatura de transcrever_audio do app / _tg_transcrever_audio
        do bot; nunca levanta (devolve ("", erro)).
    processar(texto) -> resposta: o caminho NORMAL do chat
        (processar_prompt): memoria direta, skills, persona e
        cerebro valem; a resposta falada e a mesma que aparece
        escrita.
    sintetizar_pedaco(texto, voz, rate) -> bytes|None: mesma
        assinatura de _edge_sintetizar_pedaco (None se falhar).
    dividir_em_frases(texto) -> list; limpar_para_fala(texto) -> str.

    Devolve {"ok", "ignorado", "texto", "resposta", "audio",
    "pendentes", "erro", "desligou"}:
    - ok True: turno completo; "audio" e a lista com o primeiro
      pedaco de MP3 em base64 (ou None se a sintese falhou — o
      JS cai para a voz do navegador); "pendentes" sao os demais
      pedacos de texto para o dreno do app.
    - ok False + ignorado True: modo desligado — o chamador nao
      faz NADA (nem resposta, nem rerun de voz).
    - ok False + resposta: erro honesto para mostrar/falar.
    O audio de entrada NUNCA volta no resultado: descartado
    apos transcrever; so o texto fica no historico.
    O disjuntor conta turnos falhados (N2): 3 falhas seguidas
    de transcricao OU de resposta desligam o modo; o contador
    so zera quando um turno completa com sucesso (transcricao
    OK + chat OK). Ao fim de cada turno em que o modo continua
    ligado, a fase volta para "ouvindo" (N4): entre turnos o
    sistema esta ouvindo, nao falando nem transcrevendo.
    """
    agora = _agora(agora)
    ok, motivo = validar_audio(estado, audio_bytes, mime)
    if not ok:
        return {
            "ok": False,
            "ignorado": motivo == "modo desligado",
            "texto": None,
            "resposta": None,
            "audio": None,
            "pendentes": [],
            "erro": motivo,
            "desligou": False,
        }
    estado["fase"] = "transcrevendo"
    try:
        texto, erro = transcrever(audio_bytes, mime)
    except Exception as exc:  # adaptador quebrou o contrato: erro honesto
        texto, erro = "", "Erro na transcrição: %s" % exc
    res = apos_transcricao(estado, texto, erro, agora=agora)
    if res["mensagem"] is not None:
        if not res["desligou"]:
            estado["fase"] = "ouvindo"  # N4: modo ligado, de volta a escuta
        return {
            "ok": False,
            "ignorado": False,
            "texto": None,
            "resposta": res["mensagem"],
            "audio": None,
            "pendentes": [],
            "erro": res["mensagem"],
            "desligou": res["desligou"],
        }
    texto = res["texto"]
    try:
        resposta = processar(texto)
    except Exception as exc:
        estado["falhas_seguidas"] = estado.get("falhas_seguidas", 0) + 1
        estado["ultimo_erro"] = ("Erro no chat: %s" % exc)[:200]
        if estado["falhas_seguidas"] >= MAX_FALHAS_SEGUIDAS:
            desligar(estado, motivo="falhas seguidas ao responder",
                     agora=agora)
            return {
                "ok": False,
                "ignorado": False,
                "texto": texto,
                "resposta": MSG_DESLIGADO_CHAT
                % (MAX_FALHAS_SEGUIDAS, estado["ultimo_erro"]),
                "audio": None,
                "pendentes": [],
                "erro": "Erro no chat: %s" % exc,
                "desligou": True,
            }
        estado["fase"] = "ouvindo"  # N4: modo ligado, de volta a escuta
        return {
            "ok": False,
            "ignorado": False,
            "texto": texto,
            "resposta": "⚠️ Não consegui responder agora. Pode repetir?",
            "audio": None,
            "pendentes": [],
            "erro": "Erro no chat: %s" % exc,
            "desligou": False,
        }
    # Turno completo: transcricao OK + chat OK — zera o contador (N2).
    estado["falhas_seguidas"] = 0
    estado["ultimo_erro"] = None
    audio = None
    pendentes = []
    if resposta and "busca_codespace" not in resposta and not resposta.startswith(("❌", "⚠️")):
        try:
            pedacos = dividir_em_frases(limpar_para_fala(resposta))
        except Exception:
            pedacos = []
        if pedacos:
            try:
                mp3 = sintetizar_pedaco(pedacos[0], voz, rate)
            except Exception:
                mp3 = None
            if mp3:
                audio = [base64.b64encode(mp3).decode()]
                pendentes = pedacos[1:]
    estado["fase"] = "ouvindo"  # N4: turno encerrado, de volta a escuta
    return {
        "ok": True,
        "ignorado": False,
        "texto": texto,
        "resposta": resposta,
        "audio": audio,
        "pendentes": pendentes,
        "erro": None,
        "desligou": False,
    }
