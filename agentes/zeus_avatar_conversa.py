"""ZEUS :: AVATAR DE CONVERSA (bonequinho do modo voz ao vivo) — app.

Modulo PURO (stdlib-only): nao importa nada do repo, nao le
segredos, nao toca em B2, trader, avatar do Telegram ou persona.
Toda integracao com o app (estado da voz, sintese, chat) chega por
adaptadores/args — o modulo decide, o app executa.

O QUE O DANILO PEDIU (2026-12-09 19:03-19:04, refinado 19:07-19:08):
- Dois botoes no chat do app: "falar normal" (uma mensagem de voz
  avulsa, como ja existe) e "conversar" (modo voz ao vivo continuo).
  Apertou "conversar": o avatar troca AUTOMATICAMENTE para o
  bonequinho de conversa — o Zeus Muse SENTADO, escutando — sem
  outro clique.
- Estados do bonequinho, sincronizados com o estado REAL da voz
  (fases do modulo zeus_voz_ao_vivo: desligado/ouvindo/
  transcrevendo/pensando/falando):
  - OUVINDO (Danilo falando): QUIETO, so escutando.
  - FALANDO (Zeus respondendo): boca mexendo com o audio de
    verdade (analisador da reproducao) + braco gesticulando +
    abaixa o copo.
  - PARADO/ocioso (sem falar): tomando uma CERVEJA/chope
    (caneca com espuma, visual claro de cerveja, nunca cafe).
  - BRAVO (pergunta repetida, escalonamento da persona): solta
    raiozinhos, olho vermelho/escuro, se APROXIMA DA TELA (zoom)
    e fala GROSSO, com VOZ BRAVA (outra voz, grave, com zoeira
    de trovao) — nunca com o Antonio normal.
  - BRAVO TAMBEM por pergunta TRIVIAL (follow-up 19:17 -03):
    "quanto e um mais um" e aritmetica simples de cabeca irritam
    de primeira (nivel 2): a fala e "Voce esta gastando uma
    inteligencia artificial para uma pergunta burra dessa? Usa a
    calculadora do celular?" — sem resolver a conta.
  - ISENCAO DO CRIADOR (follow-up 19:18-19:19 -03): se o turno
    trouxer a frase EXPLICITA "sou seu criador" (com ou sem
    "Danilo"), o Zeus responde DE BOA, tranquilo, a resposta
    certa, com a voz normal — sem bravo. Sem a frase, trivial ou
    repeticao SEMPRE irritam. A isencao e a FRASE no turno, NAO
    o reconhecimento automatico de identidade (se fosse
    automatico, o bravo nunca dispararia para ele).
- O raio na mao continua como alternativa ao copo: na imagem do
  bonequinho sentado o raio ja esta na mao direita dele.

ACHADOS QUE MUDARAM O DESENHO (verificados na main 4930836):
- A boca do avatar atual NAO e movida pelo analisador de audio:
  em drawZeusMuse/drawZeusCyber o `openM` e um seno por
  temporizador (ensureSpeakingFor garante o movimento). O
  analisador que existe e o do MICROFONE (VAD), nao o da
  reproducao. A boca com audio de verdade e peca NOVA deste
  trabalho (analisador na reproducao, ver o componente JS).
- A voz brava nao pode ser um nome inventado: no catalogo
  conhecido do repo a unica voz pt-BR masculina e o Antonio
  (pt-BR-AntonioNeural). A escolha e por REGRA sobre o dicionario
  de vozes que o app ja monta (listar_todas_vozes_edge /
  FALLBACK_VOZES): outra voz pt-BR masculina, se existir no
  catalogo vivo; senao, o Antonio COM prosodia grave por
  parametros (pitch -20Hz, ritmo -15%, volume +10% no nivel 2).
  A prosodia e a parte garantida; a voz alternativa e oportunista.
- Trovao junto a fala: VIAVEL no app sem asset novo (sintese
  WebAudio no componente). NO BOT nao e viavel sem asset novo
  (o audio do Telegram e um unico MP3 do Edge; misturar trovao
  exigiria arquivo de trovao + ffmpeg no host) — fica como
  follow-up documentado; o bot recebe voz brava + prosodia.
- Ambiguidade da fala brava ditada pelo Danilo (voz): a
  transcricao trouxe "eu sou mortal", mas o sentido da frase e
  "eu NAO sou mortal" — usado "eu não sou mortal" em todo o
  patch e registado aqui e no RELATORIO.md.
- Ambiguidade da fala trivial ditada pelo Danilo (voz, 19:17):
  a transcricao trouxe "voce esta gastando uma empresa", mas o
  sentido e "uma inteligencia artificial" — usado "uma
  inteligência artificial" em todo o patch e registado aqui e
  no RELATORIO.md. E "responde DE BOA" (correcao 19:19): a
  palavra "boa" foi do relato, nao do Danilo — nunca usar
  "responde boa" no relatorio nem nas falas; isento = de boa,
  tranquilo, resposta certa, voz normal.

LIMITES HONESTOS:
- O bonequinho sentado e uma IMAGEM estatica (mesmo personagem,
  gerado a partir do avatar atual) + overlays desenhados em
  canvas (copo, antebraco, boca, olhos, raios). O braco que
  gesticula e um overlay desenhado, nao o braco da imagem.
- A troca automatica de avatar so vale no APP. O avatar do
  Telegram nao muda (fora do escopo).
"""

import re as _re
import unicodedata as _unicodedata

# ------------------------------------------------------------------
# Niveis de bravo (escalonamento de repeticao da persona, PR #110)
# ------------------------------------------------------------------
# n = quantas vezes a mesma pergunta normalizada chegou em 30 min
# (contado por _zeus_nota_repeticao no app e por
# _zeus_repeticao_registrar/_zeus_repeticao_nota no bot).
#   0: normal — sem repeticao.
#   1: impaciente (2a vez, ou 4a/6a...): olho escuro, zoom leve,
#      voz brava com prosodia leve, sem trovao.
#   2: bravo total (3a/5a...): olho vermelho, raiozinhos, zoom
#      grande, voz brava total + trovao no app.
BRAVO_NORMAL = 0
BRAVO_IMPACIENTE = 1
BRAVO_TOTAL = 2


def nivel_bravo(n):
    """Contagem de repeticao -> nivel de bravo (0/1/2). Puro.

    n <= 1: normal. n == 2 ou par >= 4: impaciente. Impar >= 3:
    bravo total. Entrada invalida vira 0 — nunca levanta.
    """
    try:
        n = int(n)
    except Exception:
        return BRAVO_NORMAL
    if n <= 1:
        return BRAVO_NORMAL
    if n % 2 == 1:
        return BRAVO_TOTAL
    return BRAVO_IMPACIENTE


# ------------------------------------------------------------------
# Falas bravas ditadas pelo Danilo (2026-12-09 19:07 -03)
# ------------------------------------------------------------------
# Texto EXATO que o patch de integracao coloca nas notas de
# repeticao do app (app.py::_zeus_nota_repeticao) e do bot
# (bot_telegram_loop.py::_zeus_repeticao_nota) e nas linhas-base
# REPETICAO dos system prompts. A persona atual (PR #110) e
# branda demais; estas falas a substituem.
FALA_BRAVA_CURTA = (
    "Já falei isso. Eu sou deus, o deus do trovão. "
    "Não precisa me perguntar duas vezes a mesma coisa. "
    "Eu não sou mortal."
)
FALA_BRAVA_LONGA = (
    "Já falei isso. Eu sou deus, o deus do trovão. "
    "Não precisa me perguntar duas vezes a mesma coisa. "
    "Eu não sou mortal. Faça a pergunta direito — "
    "você está diante do deus?"
)

NOTA_BRAVA_N2 = (
    "(O Danilo já fez essa mesma pergunta há pouco nesta conversa. "
    "Responda GROSSO, como Zeus bravo: '" + FALA_BRAVA_CURTA + "' "
    "Responda a pergunta de forma curta e direta, sem repetir "
    "a explicação inteira.)"
)
NOTA_BRAVA_N3_IMPAR = (
    "(O Danilo já fez essa mesma pergunta várias vezes nesta conversa. "
    "Responda GROSSO, como Zeus bravo: '" + FALA_BRAVA_LONGA + "' "
    "Responda a pergunta de forma curta e direta, sem repetir "
    "a explicação inteira. Pode soltar um palavrão leve, no tom do "
    "Olimpo — só desta vez, não em toda resposta.)"
)
# n >= 3 par: impaciencia + falas, sem xingo (igual a N2).
NOTA_BRAVA_N3_PAR = NOTA_BRAVA_N2

LINHA_BASE_REPETICAO = (
    "REPETIÇÃO: se o Danilo repetir a mesma pergunta que já fez "
    "nesta conversa, responda GROSSO, como Zeus bravo: '"
    + FALA_BRAVA_LONGA + "' Responda curto e direto, sem repetir "
    "a explicação inteira. "
)


def nota_brava(n):
    """Nota de repeticao NOVA para o system prompt (ou "").

    Devolve a nota exata que o patch coloca no lugar das notas
    brandas atuais. n <= 1: sem nota (primeira vez).
    """
    nivel = nivel_bravo(n)
    if nivel == BRAVO_NORMAL:
        return ""
    if nivel == BRAVO_TOTAL:
        return NOTA_BRAVA_N3_IMPAR
    return NOTA_BRAVA_N2


# ------------------------------------------------------------------
# Pergunta trivial -> bravo (follow-up do Danilo, 19:17 -03)
# ------------------------------------------------------------------
# Gatilho CONSERVADOR e estreito: aritmetica simples de cabeca.
# So dispara quando o texto INTEIRO e uma conta de 2 operandos
# pequenos (0..10), em digitos ou por extenso, com operador
# mais/menos/vezes/dividido. NUNCA e heuristica ampla de
# "pergunta facil" — perguntas legitimas nao disparam (ver
# RELATORIO.md §13: "quanto e o dolar?", "quanto gastei hoje?",
# "quanto e 15% de 1200?" etc.).
#
# Ambiguidade da transcricao (voz do Danilo, 19:17): trouxe
# "voce esta gastando uma empresa"; o sentido e "uma
# inteligencia artificial" — usado "uma inteligência artificial"
# em todo o patch.
FALA_TRIVIAL = (
    "Você está gastando uma inteligência artificial para uma "
    "pergunta burra dessa? Usa a calculadora do celular?"
)

NOTA_TRIVIAL = (
    "(O Danilo fez uma pergunta trivial de aritmética de cabeça. "
    "Responda BRAVO, como Zeus bravo: '" + FALA_TRIVIAL + "' "
    "Não resolva a conta — a bronca é a resposta. Curto e direto.)"
)

_NUM_EXTENSO = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3,
    "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
    "nove": 9, "dez": 10,
}
_NUM = (
    r"(?:\d+|zero|um|uma|dois|duas|tres|quatro|cinco|seis|sete|"
    r"oito|nove|dez)"
)
_OP = r"(?:mais|menos|vezes|dividido por|\+|-|\*|x|/|÷)"
_PREFIXO_TRIVIAL = (
    r"(?:quanto (?:que )?e|qual e|quantos sao|"
    r"me diz quanto (?:que )?e)?"
)
_RE_TRIVIAL = _re.compile(
    r"^\s*" + _PREFIXO_TRIVIAL + r"\s*(" + _NUM + r")\s*"
    + _OP + r"\s*(" + _NUM + r")(?:\s+e quanto)?\s*$"
)


def _normalizar(texto):
    """Minusculas, sem acento, espacos colapsados. Pura."""
    try:
        t = str(texto or "")
    except Exception:
        return ""
    t = "".join(
        c for c in _unicodedata.normalize("NFKD", t)
        if not _unicodedata.combining(c)
    )
    t = t.lower().replace("÷", "/")
    t = _re.sub(r"[?.!,;:]+$", "", t.strip())
    return _re.sub(r"\s+", " ", t).strip()


def _operando_para_int(tok):
    """Token (digito ou extenso) -> int ou None. Puro."""
    try:
        tok = str(tok or "").strip().lower()
    except Exception:
        return None
    if tok in _NUM_EXTENSO:
        return _NUM_EXTENSO[tok]
    try:
        return int(tok)
    except Exception:
        return None


def e_pergunta_trivial(texto):
    """O texto INTEIRO e uma conta simples de cabeca? Puro.

    2 operandos inteiros de 0..10, digitos ou por extenso.
    Qualquer outra coisa (texto a mais, 3 operandos, operandos
    > 10, %, decimal, raiz) NAO dispara. Nunca levanta.
    """
    try:
        t = _normalizar(texto)
        if not t:
            return False
        m = _RE_TRIVIAL.match(t)
        if not m:
            return False
        a = _operando_para_int(m.group(1))
        b = _operando_para_int(m.group(2))
        if a is None or b is None:
            return False
        return 0 <= a <= 10 and 0 <= b <= 10
    except Exception:
        return False


# ------------------------------------------------------------------
# Isencao do Criador (follow-up do Danilo, 19:18-19:19 -03)
# ------------------------------------------------------------------
# Se o turno trouxer a frase EXPLICITA "sou seu criador" (com ou
# sem "o", com ou sem o nome Danilo, com ou sem "eu" antes), o
# Zeus responde DE BOA: tranquilo, a resposta certa, voz normal
# — sem nenhum traco do bravo. A frase pode vir junto com a
# pergunta ("sou seu criador Danilo, quanto e um mais um") ou
# sozinha antes dela NO MESMO TURNO ("sou seu criador. quanto
# e 2+2") — os dois casos sao o mesmo texto do turno, cobertos
# pela mesma busca.
#
# A isencao e a FRASE no turno, NAO o reconhecimento automatico
# de identidade. Se fosse automatico (o Zeus ja sabe que e o
# Danilo no Telegram/app), o bravo nunca dispararia para ele e
# a funcao que ele pediu morreria. Por isso a checagem e sobre
# o texto do turno, nunca sobre quem o sistema acha que esta
# falando. A isencao vale SO para o bravo (trivial/repeticao);
# nao muda nada do resto da persona nem do portao.
#
# "Responde DE BOA" (correcao 19:19): a palavra "boa" foi do
# relato, nao do Danilo — nunca usar "responde boa" no relatorio
# nem nas falas. Isento = de boa, tranquilo, resposta certa,
# voz normal. A resposta isenta nao precisa de nota propria:
# sem a nota brava, o caminho normal ja responde de boa ("2").
def tem_isencao_criador(texto_turno):
    """O turno traz a identificacao EXPLICITA do Criador? Puro."""
    try:
        t = _normalizar(texto_turno)
        if not t:
            return False
        return "sou seu criador" in t or "sou o seu criador" in t
    except Exception:
        return False


def nivel_bravo_efetivo(n_repeticao, texto_turno):
    """Nivel de bravo EFETIVO do turno (0/1/2). Puro.

    - Com a frase explicita do Criador no turno: 0 (isento).
    - Pergunta trivial: 2 (bravo total, de primeira — a bronca
      e o show inteiro: zoom, olho vermelho, raios, trovao).
    - Senao: o nivel da repeticao (nivel_bravo).
    - Trivial repetida: max dos dois (continua 2, sem duplicar).
    Nunca levanta.
    """
    try:
        if tem_isencao_criador(texto_turno):
            return BRAVO_NORMAL
        nivel = nivel_bravo(n_repeticao)
        if e_pergunta_trivial(texto_turno):
            return max(nivel, BRAVO_TOTAL)
        return nivel
    except Exception:
        return BRAVO_NORMAL


def nota_para_turno(n_repeticao, texto_turno):
    """Nota a injetar no system prompt do turno (ou ""). Pura.

    Precedencia: isencao do Criador (nada) > trivial > repeticao.
    A nota trivial vence a de repeticao quando as duas valem.
    """
    try:
        if tem_isencao_criador(texto_turno):
            return ""
        if e_pergunta_trivial(texto_turno):
            return NOTA_TRIVIAL
        return nota_brava(n_repeticao)
    except Exception:
        return ""


# ------------------------------------------------------------------
# Cenas do bonequinho
# ------------------------------------------------------------------
# Fases vindas do modulo zeus_voz_ao_vivo (session_state):
# desligado/ouvindo/transcrevendo/pensando/falando.
# A cena "parado" e o modo conversa ligado sem fase ativa
# (ocioso); "normal" e o modo conversa desligado (avatar padrao).
CENAS = ("normal", "ouvindo", "pensando", "falando", "parado", "bravo")


def cena_para_fase(fase_voz, bravo=0, conversa_ativo=False):
    """Fase da voz + bravo + modo -> cena do bonequinho. Pura.

    Bravo sempre vence (qualquer fase vira "bravo"). Sem o modo
    conversa, a cena e sempre "normal" — o bonequinho sentado
    NUNCA aparece fora do modo conversa.
    """
    if not conversa_ativo:
        return "normal"
    try:
        bravo = int(bravo)
    except Exception:
        bravo = 0
    if bravo > 0:
        return "bravo"
    fase = (fase_voz or "").strip().lower()
    if fase == "ouvindo":
        return "ouvindo"
    if fase in ("transcrevendo", "pensando"):
        return "pensando"
    if fase == "falando":
        return "falando"
    return "parado"


def avatar_para_modo(conversa_ativo, avatar_usuario):
    """Avatar que o componente deve mostrar. Puro.

    Modo conversa ligado: SEMPRE o Zeus Muse (o bonequinho
    sentado e a cena de conversa dele). Desligado: o avatar que
    o Danilo escolheu na sidebar. "Falar normal" nao passa por
    aqui — nao troca nada.
    """
    if conversa_ativo:
        return "zeus_muse"
    return avatar_usuario


def modo_conversa_ativo(estado_voz):
    """O modo conversa esta ligado? Le o estado do modulo de voz.

    estado_voz e o dict de zeus_voz_ao_vivo.novo_estado() guardado
    em session_state. Sem estado, desligado.
    """
    try:
        return bool((estado_voz or {}).get("ativo"))
    except Exception:
        return False


# ------------------------------------------------------------------
# Boca e gesto a partir do nivel REAL do audio (analisador)
# ------------------------------------------------------------------
# nivel: RMS 0..1 do analisador da reproducao (JS). A boca e o
# gesto SAO o audio — nunca um temporizador. Nivel 0 = silencio.
def boca_para_nivel(nivel):
    """RMS do audio (0..1) -> abertura da boca (0..1). Pura."""
    try:
        n = float(nivel)
    except Exception:
        return 0.0
    if n <= 0:
        return 0.0
    if n >= 1:
        return 1.0
    return 0.10 + 0.90 * n


def gesto_para_nivel(nivel):
    """RMS do audio (0..1) -> amplitude do gesto do braco (0..1)."""
    try:
        n = float(nivel)
    except Exception:
        return 0.0
    if n <= 0:
        return 0.0
    if n >= 1:
        return 1.0
    return 0.15 + 0.85 * n


# ------------------------------------------------------------------
# Zoom do bravo (aproximacao da tela)
# ------------------------------------------------------------------
def zoom_bravo(bravo):
    """Nivel de bravo -> fator de zoom da imagem. Puro.

    0: sem zoom. 1: leve (1.08). 2: encara a tela (1.18).
    """
    try:
        bravo = int(bravo)
    except Exception:
        return 1.0
    if bravo >= 2:
        return 1.18
    if bravo == 1:
        return 1.08
    return 1.0


# ------------------------------------------------------------------
# Copo de CERVEJA/chope (nunca cafe)
# ------------------------------------------------------------------
# Especificacao do overlay desenhado no canvas (ver o componente
# JS): caneca de chope com espuma — liquido ambar, espuma branca,
# asa. NADA de cafe: sem marrom de cafe, sem xicara, sem fumaca.
COPO_CERVEJA = {
    "tipo": "chope",
    "bebida": "cerveja",
    "liquido": "#E8A020",   # ambar de cerveja
    "espuma": "#FFF6DC",    # espuma branca/amarelada
    "vidro": "#F5D67A",
    "asa": True,
    "cafe": False,          # nunca cafe
}
# Copo na mao esquerda dele (fracoes da imagem sentada, medidas
# na imagem gerada e conferidas com marcadores — ver RELATORIO):
# mao aberta em (0.600, 0.560); repouso do copo logo abaixo da
# palma (0.598, 0.588); gole junto a boca (0.520, 0.270) — o gole
# fica ~0.046 abaixo da boca (BOCA y=0.225), como antes da
# correcao da geometria (boca 0.209 -> gole 0.255).
COPO_REPOUSO = (0.598, 0.588)
COPO_GOLE = (0.520, 0.270)
COTOVELO_ESQ = (0.665, 0.465)
MAO_CERVEJA = (0.600, 0.560)
# Geometria do rosto (fracoes, medidas no asset 1024x1024 com o
# pixel mais escuro de cada regiao — ver RELATORIO §3 e FIXES-B1-B3):
# pupilas (480,162)/(549,163); centro da linha da boca (511,230).
OLHO_E = (0.469, 0.158)
OLHO_D = (0.536, 0.159)
BOCA = (0.500, 0.225)
# Gole: a cada ~7 s parado, o copo sobe por ~1,2 s.
GOLE_INTERVALO_SEG = 7.0
GOLE_DURACAO_SEG = 1.2


def copo_para_estado(cena, t_seg, nivel_audio=0.0):
    """Posicao do copo (fx, fy, inclinacao_graus) para a cena.

    - parado: repouso; dentro da janela do gole, sobe ate a boca.
    - falando: abaixado (repouso) + balanco pelo audio (gesto).
    - ouvindo: repouso, parado.
    - bravo: repouso — o copo fica largado, sem gole.
    - normal: sem copo (None).
    Pura e deterministica (o JS passa t em segundos).
    """
    if cena == "normal":
        return None
    if cena == "bravo":
        return (COPO_REPOUSO[0], COPO_REPOUSO[1], 0.0)
    if cena == "parado":
        try:
            t = float(t_seg) % GOLE_INTERVALO_SEG
        except Exception:
            t = 0.0
        if t < GOLE_DURACAO_SEG:
            k = t / GOLE_DURACAO_SEG
            # sobe e inclina (gole), depois volta: seno de meio ciclo
            import math as _math
            s = _math.sin(k * _math.pi)
            fx = COPO_REPOUSO[0] + (COPO_GOLE[0] - COPO_REPOUSO[0]) * s
            fy = COPO_REPOUSO[1] + (COPO_GOLE[1] - COPO_REPOUSO[1]) * s
            return (fx, fy, 25.0 * s)
        return (COPO_REPOUSO[0], COPO_REPOUSO[1], 0.0)
    if cena == "falando":
        try:
            n = gesto_para_nivel(nivel_audio)
        except Exception:
            n = 0.0
        # abaixado + balanco lateral com o audio (gesto, nao gole)
        return (COPO_REPOUSO[0] + 0.02 * n, COPO_REPOUSO[1], 8.0 * n)
    return (COPO_REPOUSO[0], COPO_REPOUSO[1], 0.0)


# ------------------------------------------------------------------
# Voz brava (outra voz, grossa, com zoeira de trovao)
# ------------------------------------------------------------------
VOZ_NORMAL_PADRAO = "pt-BR-AntonioNeural"
# Voz PRINCIPAL do Zeus (pedido Danilo 2026-12-17): equivalente
# pt-BR mais proximo de uma voz masculina grave e relaxada —
# Antonio neural com pitch -16Hz e ritmo -6%. Nao copia voz
# proprietaria de outro assistente; e prosodia Edge propria.
PROSODIA_PRINCIPAL = {"pitch": "-16Hz", "rate": "-6%", "volume": "+0%"}


def prosodia_principal():
    """Prosodia da voz principal (copia; unidades edge-tts)."""
    return dict(PROSODIA_PRINCIPAL)
# Prosodia por PARAMETROS do edge-tts (rate/volume/pitch do
# Communicate) — NUNCA como texto SSML. Verificado no edge-tts
# 7.4.2 (fonte): Communicate.__init__ faz
# escape(remove_incompatible_characters(texto)) e o mkssml
# envolve o texto escapado em OUTRO <prosody> — um SSML passado
# como texto vira "&lt;speak&gt;..." e seria FALADO EM VOZ ALTA.
# Nao existe passthrough de SSML nesta versao. A prosodia vai
# nos parametros, que o mkssml coloca no <prosody> certo.
# Unidades validadas pelo TTSConfig: rate e volume em %
# (^[+-]\d+%$), pitch em Hz (^[+-]\d+Hz$ — "%" em pitch LEVANTA
# ValueError). Nivel 1 = mais grave e mais lento; nivel 2 =
# grave, lento e mais alto. A prosodia e a parte garantida — a
# voz alternativa (outro locutor) e oportunista (ver
# escolher_voz_brava).
PROSODIA_BRAVA = {
    BRAVO_IMPACIENTE: {"pitch": "-24Hz", "rate": "-12%", "volume": "+0%"},
    BRAVO_TOTAL: {"pitch": "-32Hz", "rate": "-18%", "volume": "+10%"},
}


def prosodia_brava(bravo):
    """Nivel bravo -> parametros de prosodia do Edge (ou {}).

    Devolve {"rate": "-10%"/"-15%", "volume": "+0%"/"+10%",
    "pitch": "-12Hz"/"-20Hz"} — unidades do edge-tts, prontas
    para os parametros do Communicate. Sem bravo, {}. Pura.
    """
    try:
        bravo = int(bravo)
    except Exception:
        return {}
    if bravo <= 0:
        return {}
    return dict(PROSODIA_BRAVA.get(
        bravo if bravo in PROSODIA_BRAVA else BRAVO_TOTAL,
        PROSODIA_BRAVA[BRAVO_TOTAL],
    ))


def taxa_efetiva(rate_usuario, prosodia):
    """Taxa final (multiplicador) = taxa do usuario x prosodia.

    O app passa a taxa como multiplicador (1.0 = normal) e o
    _edge_sintetizar_pedaco converte para "%"; a prosodia traz
    rate em "%" ("-15%"). Ex.: 1.0 + "-15%" -> 0.85. Sem
    prosodia, devolve a taxa do usuario. Pura, nunca levanta.
    """
    try:
        rate = float(rate_usuario)
    except Exception:
        rate = 1.0
    try:
        pct = str((prosodia or {}).get("rate", "+0%")).strip().rstrip("%")
        return rate * (1.0 + float(pct) / 100.0)
    except Exception:
        return rate



def escolher_voz_brava(vozes, voz_normal=VOZ_NORMAL_PADRAO):
    """Escolhe a voz brava no dicionario de vozes do app. Pura.

    vozes: {rotulo: shortname} como montado por
    listar_todas_vozes_edge()/FALLBACK_VOZES — o rotulo carrega
    "pt-BR" e "♂"/"♀". Regra: outra voz pt-BR MASCULINA, se
    existir no catalogo vivo; senao, a voz normal (a prosodia
    por parametros faz o grave). Devolve (voz, usou_alternativa).
    Nunca levanta; sem vozes, devolve a normal.
    """
    try:
        normal = voz_normal or VOZ_NORMAL_PADRAO
        for rotulo, short in (vozes or {}).items():
            try:
                rot = str(rotulo or "")
                nome = str(short or "")
            except Exception:
                continue
            if not nome or nome == normal:
                continue
            if "pt-BR" in rot and "♂" in rot and nome.startswith("pt-BR-"):
                return nome, True
        return normal, False
    except Exception:
        return voz_normal or VOZ_NORMAL_PADRAO, False


def voz_brava_para_turno(n_repeticao, texto_turno, vozes,
                       voz_normal=VOZ_NORMAL_PADRAO):
    """Voz + nivel bravo EFETIVO do turno (ou (voz_normal, 0)).

    UNICA fonte de verdade da voz brava: usa nivel_bravo_efetivo
    (precedencia isencao > trivial > repeticao) — NUNCA o nivel
    de repeticao sozinho. Uma pergunta trivial ganha a voz brava
    de primeira; isenta, a voz normal. O patch (C8a/C8b) chama
    ESTA funcao — nao nivel_bravo + escolher_voz_brava separados
    (o erro do N1 do delta: trivial com texto bravo e VOZ NORMAL).
    Devolve (voz, bravo). Pura, nunca levanta.
    """
    try:
        bravo = nivel_bravo_efetivo(n_repeticao, texto_turno)
    except Exception:
        bravo = BRAVO_NORMAL
    if bravo <= 0:
        return voz_normal or VOZ_NORMAL_PADRAO, BRAVO_NORMAL
    voz, _alt = escolher_voz_brava(vozes, voz_normal)
    return voz, bravo


# ssml_bravo() FOI REMOVIDO (correcao B3, 2026-12-09): montar SSML
# como texto e passar ao edge-tts 7.4.2 NAO funciona — a lib
# escapa o texto e o envolveria em outra <prosody>; as tags
# seriam faladas em voz alta. A prosodia vai por parametros
# (prosodia_brava), nunca como texto. Nenhum outro codigo deve
# construir SSML para o Edge.


def deve_tocar_trovao(bravo):
    """Trovao junto a fala? So no bravo TOTAL (nivel 2).

    Nivel 1 (impaciente) fica so com voz brava + zoom + olho
    escuro. Trovao e o topo do escalonamento. Nunca em resposta
    normal. Puro.
    """
    try:
        return int(bravo) >= 2
    except Exception:
        return False
