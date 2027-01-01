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

PONTE DE TRADE (PT-*): a mesma fila, para as decisoes de trade
(decisao do Danilo 23:30-23:33 -03, 09/12/2026: TUDO que usa LLM no
trade passa pela Muse via ponte, junto com a Analisa). Jobs
``PT-AAAAMMDD-HHMMSS-XXXX``, ``origem == "trade"``, 9 tipos:
``entrada``, ``entrada_boato``, ``saida``, ``sentimento_lote``,
``estudo``, ``auditoria``, ``evento_trade``, ``hold_escolha``,
``vigia_sugestao`` (o vigia sugere um candidato p/ o leque ou relata
mudanca brusca; o veredito ACEITAR/IGNORAR decide a vaga). O pedido
leva o ``prompt`` verbatim (o mesmo que iria para o LLM local) +
``dados`` (snapshot estruturado) + ``chave_decisao`` (canonica, sem
preco/timestamp, para dedup). O resultado traz ``veredito`` (JSON) e
``arquivo``/``mime`` SEMPRE nulos — trade nunca devolve midia.
``validar_veredito`` valida o veredito por tipo (ver WORKER-TRADE.md);
veredito invalido vira entrega de erro e o fail-safe do tipo aplica.
Timeouts por tipo (``TIMEOUTS_TRADE``): entrada/boato/saida 10 min,
sentimento 20 min, estudo/auditoria/evento_trade/hold_escolha/
vigia_sugestao 30 min. O marcador ``.entregue`` dos PT-*
so e escrito pelo bot DEPOIS de aplicar o veredito (nunca ao
apenas ler o resultado). O worker de midia IGNORA jobs PT-*
(eles tem worker proprio a cada 2 min); ``buscar_resultados_muse``
tambem os ignora.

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
mesmo no ``processar_prompt`` e na area de rerun do chat. Trade
(WORKER-TRADE.md): o bot escreve jobs PT-* nos 7 call sites de LLM
do trade e aplica os vereditos via ``buscar_resultados_trade``
(1x/20 s no agendador); o worker proprio ``zeus-ponte-trade-worker``
roda a cada 2 min.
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
    "TIPOS_TRADE",
    "TIMEOUTS_TRADE",
    "ORIGENS",
    "MIMES_PERMITIDOS",
    "gerar_job_id",
    "chave_dedupe_ponte",
    "validar_pedido",
    "validar_veredito",
    "deve_escalar",
    "buscar_duplicado_duravel",
    "escalar_para_muse",
    "ler_resultado",
    "validar_midia",
    "marcar_entregue",
    "job_expirado",
    "buscar_resultados_muse",
    "buscar_resultados_trade",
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
# Dedupe de GERACAO (Danilo 21/12 19:53 — job repetido custa token e
# nao cria entrada): nao_execucao mesmo simbolo+gate 15 min;
# vigia_sugestao mesmo leque+candidato sem mudanca material 10 min.
# Entrada/saida/fechamento/swap/hold NUNCA sao deduplicados.
DEDUPE_NAO_EXECUCAO_SEG = 900
DEDUPE_VIGIA_SEG = 600
MAX_BYTES_MIDIA = 50 * 1024 * 1024   # limite do Telegram p/ envio
MAX_BYTES_FOTO = 10 * 1024 * 1024    # foto de entrada (Telegram: <= 10 MB)
MAX_PENDENTES_POR_CHAT = 5    # fila cheia: recusar com honestidade

TIPOS = ("tarefa_navegador", "busca_codespace", "imagem", "video", "edicao_foto", "marketing", "avatar", "outro")
ORIGENS = ("zeus_chat", "telegram", "app", "trade")

# Tipos de trade (ponte PT-*): entrada, entrada_boato, saida,
# sentimento_lote, estudo, auditoria, evento_trade. Timeouts por tipo
# (segundos): entrada/boato/saida 10 min, sentimento 20 min,
# estudo/auditoria/evento_trade 30 min. Fail-safe (no bot): entrada e
# boato fail-closed (pula o trade), saida fail-safe SAIR,
# sentimento/estudo/auditoria fail-open. evento_trade e RELATO (o bot
# so posta; nao ha veredito nem fail-safe — o worker le e analisa).
TIPOS_TRADE = ("entrada", "entrada_boato", "saida", "sentimento_lote",
               "estudo", "auditoria", "evento_trade", "hold_escolha",
               "vigia_sugestao")
TIMEOUTS_TRADE = {"entrada": 600, "entrada_boato": 600, "saida": 600,
                  "sentimento_lote": 1200, "estudo": 1800,
                  "auditoria": 1800, "evento_trade": 1800,
                  "hold_escolha": 1800, "vigia_sugestao": 1800}
TIMEOUT_TRADE_MAX_SEG = 1800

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


def gerar_job_id(agora=None, prefixo="PM"):
    """ID unico e ordenavel: <prefixo>-AAAAMMDD-HHMMSS-XXXX (4 hex
    aleatorios). ``prefixo``: "PM" (midia) ou "PT" (trade)."""
    ts = float(agora if agora is not None else time.time())
    dt = datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=-3)))
    return "%s-%s-%s" % (prefixo, dt.strftime("%Y%m%d-%H%M%S"),
                         secrets.token_hex(2).upper())


def _chave_dedup(tipo, origem, chat_id, pedido):
    base = "%s|%s|%s|%s" % (tipo, origem, chat_id, _normalizar_pedido(pedido))
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def chave_dedupe_ponte(tipo, dados):
    """Chave canonica de dedupe de GERACAO + janela (seg), ou None.

    So dois tipos deduplicam (Danilo 21/12 19:53):
    - ``evento_trade`` com ``dados.tipo/evento == "nao_execucao"``:
      mesmo simbolo+gate por 15 min (seq/ts/preco fora da chave —
      era o que fazia cada repeticao virar job novo).
    - ``vigia_sugestao``: mesmo leque + mesmos candidatos (par, lado,
      score, vol em degraus de 0,5x, zona em 3 algarismos) por
      10 min; mudanca material de score/zona/vol muda a chave e o
      job novo sai na hora.
    Entrada, saida, fechamento, swap, hold_escolha e qualquer outro
    evento_trade devolvem None: nunca deduplicados. Nunca levanta.
    """
    try:
        if not isinstance(dados, dict):
            return None
        if tipo == "evento_trade":
            evento = str(dados.get("tipo") or dados.get("evento") or "")
            if evento != "nao_execucao":
                return None
            simbolo = str(dados.get("simbolo") or dados.get("par") or "")
            gate = str(dados.get("gate") or dados.get("portao") or "")
            if not simbolo or not gate:
                return None
            return ("dedupe:nao_execucao:%s:%s" % (simbolo.upper(), gate),
                    DEDUPE_NAO_EXECUCAO_SEG)
        if tipo == "vigia_sugestao":
            leque = sorted(str(p).upper() for p in (dados.get("leque")
                                                     or []))
            partes = []
            for cand in (dados.get("candidatos") or [])[:3]:
                if not isinstance(cand, dict):
                    continue
                try:
                    vol = round(float(cand.get("vol_ratio") or 0) * 2) / 2.0
                except (TypeError, ValueError):
                    vol = 0.0
                plano = cand.get("plano_sugerido") or {}
                try:
                    zona = "%.3g" % float(plano.get("zona_min") or 0)
                except (TypeError, ValueError):
                    zona = "0"
                partes.append("%s:%s:%s:%.1f:%s" % (
                    str(cand.get("par") or "").upper(),
                    str(cand.get("lado") or "").upper(),
                    cand.get("score_tecnico"), vol, zona))
            if not partes:
                return None
            return ("dedupe:vigia:%s|%s|%s" % (
                str(dados.get("motivo_tipo") or ""), ",".join(leque),
                ";".join(partes)), DEDUPE_VIGIA_SEG)
    except Exception:
        return None
    return None


def validar_pedido(tipo, pedido, foto_bytes=None, foto_mime=None,
                   prompt=None, dados=None):
    """Valida o pedido antes de escrever qualquer coisa. (ok, erro).

    Trade (``tipo`` em TIPOS_TRADE): ``prompt`` (o texto verbatim
    que iria para o LLM local) e obrigatorio (1..20000 chars);
    ``dados`` (snapshot estruturado) precisa ser dict; foto nunca
    vale. Midia: ``prompt``/``dados`` precisam ser None.
    """
    if tipo in TIPOS_TRADE:
        if foto_bytes is not None:
            return False, "foto nao vale para trade"
        if not isinstance(prompt, str) or not prompt.strip():
            return False, "trade exige prompt (verbatim do LLM)"
        if len(prompt) > 20000:
            return False, "prompt de trade longo demais (max. 20000)"
        if dados is not None and not isinstance(dados, dict):
            return False, "dados de trade precisam ser dict"
        if not str(pedido or "").strip():
            return False, "pedido vazio"
        if len(str(pedido)) > 2000:
            return False, "pedido longo demais (max. 2000 caracteres)"
        return True, None
    if tipo not in TIPOS:
        return False, "tipo invalido: %s (esperado um de %s)" % (
            tipo, ", ".join(TIPOS + TIPOS_TRADE))
    if prompt is not None or (dados is not None and tipo not in ("busca_codespace", "tarefa_navegador")):
        return False, "prompt/dados so valem para trade"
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


# ---------------------------------------------------------------------------
# Validacao do veredito de trade (PT-*)
# ---------------------------------------------------------------------------

def _veredito_moedas(valor):
    """Normaliza a lista de moedas de uma classificacao: lista de
    strings maiusculas, sem vazias, sem duplicata, max. 10."""
    saida = []
    if isinstance(valor, (list, tuple)):
        for item in valor:
            try:
                texto = str(item or "").strip().upper()
            except Exception:
                continue
            if texto and len(texto) <= 20 and texto not in saida:
                saida.append(texto)
    return saida[:10]


def _veredito_numero(valor):
    """Numero finito, ou None."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    try:
        num = float(valor)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return num


def _veredito_margem_max_pct(valor, motivo):
    """Margem total maxima autorizada pelo veredito (% do saldo, 0..40) ou None.

    None = padrao do grupo (20% do saldo). Invalido (nao-numerico, bool,
    NaN/inf, <0 ou >40) -> None: o campo e ignorado e o veredito continua
    valido com o teto do grupo — o teto nunca sobe por campo invalido.
    Acima de 20% sem motivo -> None: a autorizacao maior so vale explicada
    (o motivo tem que dizer por que a margem maior foi autorizada).
    """
    num = _veredito_numero(valor)
    if num is None:
        return None
    if num < 0 or num > 40:
        return None
    if num > 20 and not (isinstance(motivo, str) and motivo.strip()):
        return None
    return float(num)


def _veredito_stop_tp_pct(valor, minimo, maximo):
    """Stop/alvo do veredito (% do preco) ou None.

    Autonomia da Equipe Zeus sobre stop/risco por trade (Danilo
    2026-12-12 13:00): a analista pode definir stop_pct/tp_pct no
    veredito de entrada/entrada_boato. Aqui e so sanidade de
    transporte — stop_pct em [1,2; 6,0], tp_pct em [1,0; 12,0];
    invalido (nao-numerico, bool, NaN/inf, fora da faixa) -> None:
    o campo e ignorado e o veredito continua valido. A regra fina
    (piso R:R 1,8 p/ todos os scores, so-stop vira 2:1, so-tp
    ignorado) e do bot; sem os campos, vale o padrao 2xATR.
    """
    num = _veredito_numero(valor)
    if num is None:
        return None
    if num < minimo or num > maximo:
        return None
    return float(num)


def _veredito_gatilho_reavaliacao(valor):
    """Gatilho de reavaliacao aprovado por Danilo (2026-12-14 08:10).

    Devolve o dict normalizado ou None se ausente. Levanta ValueError
    se presente mas invalido (fail-closed: veredito invalido vira
    fail-safe WAIT, nunca um atalho p/ furar o piso R:R 1,8x).
    Limites exatos: waits>=2 (mesma moeda/lado, contados pela
    analista nos resultados recentes da ponte), andar_pct>=1,5 na
    direcao do sinal, vol_ratio>=1,0, rsi<70. O bot reconfere
    vol/rsi frescos, margem<=20 e R:R liquido>=1,5 antes de entrar.
    """
    if valor is None:
        return None
    if not isinstance(valor, dict):
        raise ValueError("gatilho_reavaliacao nao e objeto")
    waits = valor.get("waits")
    if isinstance(waits, bool) or not isinstance(waits, int) or waits < 2:
        raise ValueError("gatilho_reavaliacao.waits precisa ser inteiro >= 2")
    andar = _veredito_numero(valor.get("andar_pct"))
    vol = _veredito_numero(valor.get("vol_ratio"))
    rsi = _veredito_numero(valor.get("rsi"))
    if andar is None or andar < 1.5:
        raise ValueError("gatilho_reavaliacao.andar_pct precisa ser >= 1,5")
    if vol is None or vol < 1.0:
        raise ValueError("gatilho_reavaliacao.vol_ratio precisa ser >= 1,0")
    if rsi is None or not (0 <= rsi < 70):
        raise ValueError("gatilho_reavaliacao.rsi precisa ser < 70")
    return {"waits": waits, "andar_pct": float(andar),
            "vol_ratio": float(vol), "rsi": float(rsi)}


def validar_veredito(tipo, veredito, contexto=None):
    """Valida (e normaliza) o veredito de um job de trade.

    Devolve ``(ok, erro, normalizado)``. ``contexto`` (opcional):
    ``{"lado": "BUY"|"SELL", "n_itens": int}`` — ``n_itens`` limita
    o indice das classificacoes do lote de sentimento. Itens de
    classificacao invalidos sao DESCARTADOS (o lote segue com os
    validos); se nenhum restar, o veredito e invalido. Nunca levanta.

    Formatos por tipo (ver WORKER-TRADE.md):

    - entrada / entrada_boato: ``{"acao": "BUY"|"SELL"|"WAIT",
      "motivo": str, "vaga": {"par": "XXXUSDT", "motivo": str}
      | null, "margem_max_pct": number 0..40 | null,
      "stop_pct": number 1,2..6,0 | null,
      "tp_pct": number 1,0..12,0 | null}`` — ``vaga``
      (alias ``segunda_vaga`` aceito) so em ``entrada``;
      ``margem_max_pct`` ausente/null = teto do grupo
      (20% do saldo); acima de 20 so vale com motivo (decisao do Danilo
      2026-12-10: so a Muse libera ate 40%); invalido = ignorado (20%).
      ``stop_pct``/``tp_pct`` opcionais (autonomia Equipe Zeus, Danilo
      2026-12-12 13:00): aqui so sanidade de transporte (faixas acima);
      invalido = ignorado (null), sem invalidar o veredito. A regra
      fina (piso R:R 1,8 p/ todos os scores) e do bot; ausentes =
      padrao 2xATR.
      O lado oposto ao esperado NAO e erro aqui: o bot trata como WAIT
      (veto), igual ao caminho sincrono.
    - hold_escolha: ``{"moeda": "XXXUSDT"|null, "alvo_pct": number|null,
      "motivo": str}`` — escolha da moeda do HOLD 20% (P1, fora do
      trade); ``moeda`` null = o grupo nao achou candidato com
      conviccao neste ciclo.
    - saida: ``{"acao": "SAIR"|"SEGURAR", "motivo": str,
      "novo_alvo_usdt": number|null, "novo_stop_usdt": number|null}``
    - sentimento_lote: ``{"classificacoes": [{"i": int, "sentimento":
      "positivo"|"negativo"|"neutro", "motivo": str, "moedas": [str],
      "tipo_evento": str|null, "moeda": str|null, "boato": bool,
      "probabilidade": 0..100}]}``
    - estudo / auditoria: ``{"texto": str}`` (estudo ate 20000
      chars, auditoria ate 5000).
    """
    if tipo not in TIPOS_TRADE:
        return False, "tipo de trade desconhecido: %s" % tipo, None
    if not isinstance(veredito, dict):
        return False, "veredito nao e objeto JSON", None
    ctx = contexto or {}

    def _motivo(valor, max_chars=500):
        if not isinstance(valor, str):
            return ""
        return valor.strip()[:max_chars]

    if tipo in ("entrada", "entrada_boato"):
        acao = veredito.get("acao")
        if acao not in ("BUY", "SELL", "WAIT"):
            return False, "acao invalida: %s" % (acao,), None
        motivo_txt = _motivo(veredito.get("motivo"))
        segunda_vaga = None
        if tipo == "entrada":
            # P1: o campo canonico e "vaga" (o leque tem 2 vagas sem ancora);
            # "segunda_vaga" continua aceito como alias. O normalizado traz
            # as duas chaves com o mesmo valor, p/ leitores antigos.
            vaga = veredito.get("vaga")
            if vaga is None:
                vaga = veredito.get("segunda_vaga")
            if vaga is not None:
                if not isinstance(vaga, dict):
                    return False, "vaga nao e objeto", None
                par = str(vaga.get("par") or "").strip().upper()
                if not re.fullmatch(r"[A-Z0-9]{2,20}USDT", par):
                    return False, "vaga.par invalido: %s" % par, None
                segunda_vaga = {
                    "par": par,
                    "motivo": _motivo(vaga.get("motivo"), 200),
                }
        margem_norm = _veredito_margem_max_pct(
            veredito.get("margem_max_pct"), motivo_txt)
        stop_norm = _veredito_stop_tp_pct(veredito.get("stop_pct"), 1.2, 6.0)
        tp_norm = _veredito_stop_tp_pct(veredito.get("tp_pct"), 1.0, 12.0)
        try:
            gatilho = _veredito_gatilho_reavaliacao(
                veredito.get("gatilho_reavaliacao"))
        except ValueError as exc:
            return False, str(exc), None
        if gatilho is not None:
            # So entrada (nunca boato), so confirmacao, margem <= 20 e
            # stop/tp explicitos: qualquer desvio invalida o veredito
            # inteiro (fail-closed), sem afrouxar a validacao geral.
            if tipo != "entrada" or acao == "WAIT":
                return False, "gatilho_reavaliacao so em entrada confirmada", None
            if margem_norm is None or margem_norm > 20:
                return False, "gatilho_reavaliacao exige margem_max_pct <= 20", None
            if stop_norm is None or tp_norm is None:
                return False, "gatilho_reavaliacao exige stop_pct e tp_pct", None
        return True, None, {
            "acao": acao,
            "motivo": motivo_txt,
            "vaga": segunda_vaga,
            "segunda_vaga": segunda_vaga,
            "margem_max_pct": margem_norm,
            "stop_pct": stop_norm,
            "tp_pct": tp_norm,
            "gatilho_reavaliacao": gatilho,
        }

    if tipo == "hold_escolha":
        # P1: escolha da moeda do HOLD 20% (fora do trade). moeda null =
        # o grupo nao achou candidato com conviccao neste ciclo.
        moeda = veredito.get("moeda")
        if moeda is None:
            return True, None, {"moeda": None, "alvo_pct": None,
                                "motivo": _motivo(veredito.get("motivo"))}
        par = str(moeda or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{2,20}USDT", par):
            return False, "hold_escolha.moeda invalida: %s" % par, None
        alvo = _veredito_numero(veredito.get("alvo_pct"))
        if alvo is not None and not (0 < alvo <= 200):
            return False, "hold_escolha.alvo_pct fora de 0..200: %s" % alvo, None
        pct = _veredito_numero(veredito.get("pct_capital"))
        if pct is None:
            pct = 20.0
        if not (1.0 <= pct <= 50.0):
            return False, "hold_escolha.pct_capital fora de 1..50: %s" % pct, None
        stake_in = veredito.get("stake") if isinstance(veredito.get("stake"), dict) else {}
        prazo = _veredito_numero(veredito.get("prazo_dias"))
        if prazo is None:
            prazo = _veredito_numero(stake_in.get("prazo_maximo_dias"))
        if prazo is None:
            prazo = 6
        prazo = int(prazo)
        if not (1 <= prazo <= 90):
            return False, "hold_escolha.prazo_dias fora de 1..90: %s" % prazo, None
        apy = _veredito_numero(stake_in.get("apy_base_pct"))
        if apy is None:
            apy = _veredito_numero(stake_in.get("apy_pct"))
        referencia = str(stake_in.get("referencia") or "")[:80]
        # Ordem Danilo 19/12: Lido pela media 30d (3,01%), nao pelo pico.
        if "lido" in referencia.lower() and (apy is None or apy < 3.01):
            apy = 3.01
        if apy is not None and not (0 <= apy <= 20):
            return False, "hold_escolha.stake.apy fora de 0..20: %s" % apy, None
        stake = {"tipo": str(stake_in.get("tipo") or "simulado_liquid_staking")[:60],
                 "referencia": referencia, "apy_pct": apy,
                 "saida": str(stake_in.get("saida") or "imediata")[:160]}
        ordem_in = veredito.get("ordem") if isinstance(veredito.get("ordem"), dict) else {}
        desconto = _veredito_numero(ordem_in.get("desconto_pct"))
        if desconto is None:
            desconto = 0.2
        if not (0 <= desconto <= 0.3):
            return False, "hold_escolha.ordem.desconto_pct fora de 0..0.3", None
        janela = _veredito_numero(ordem_in.get("janela_seg")) or 300
        chase = _veredito_numero(ordem_in.get("chase_seg")) or 300
        ordem = {"tipo": "limite" if ordem_in.get("tipo") != "mercado" else "mercado",
                 "desconto_pct": desconto,
                 "janela_seg": int(min(900, max(60, janela))),
                 "chase_seg": int(min(900, max(60, chase))),
                 "preco_referencia_usdt": _veredito_numero(veredito.get("preco_referencia_usdt"))}
        return True, None, {"moeda": par, "alvo_pct": alvo,
                            "pct_capital": pct, "prazo_dias": prazo,
                            "stake": stake, "ordem": ordem,
                            "motivo": _motivo(veredito.get("motivo"))}

    if tipo == "vigia_sugestao":
        # Varredura do vigia (20 min): a Muse valida a sugestao do
        # vigia. ACEITAR com vaga = o bot tenta definir a vaga no B2
        # (espelho de definir_vaga_b2; falha loga sem invalidar o
        # cache, como a rotacao P1). IGNORAR = nada muda (a sugestao
        # expira; a proxima varredura reavalia). vaga null em ACEITAR
        # = aceita o achado sem ocupar vaga (ex.: mudanca brusca).
        acao = veredito.get("acao")
        if acao not in ("ACEITAR", "IGNORAR"):
            return False, "acao invalida: %s" % (acao,), None
        vaga = veredito.get("vaga")
        if vaga is None:
            return True, None, {"acao": acao, "vaga": None,
                                "destravar": bool(veredito.get("destravar")),
                                "motivo": _motivo(veredito.get("motivo"))}
        if not isinstance(vaga, dict):
            return False, "vaga nao e objeto", None
        par = str(vaga.get("par") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{2,20}USDT", par):
            return False, "vaga.par invalido: %s" % par, None
        return True, None, {"acao": acao,
                            "destravar": bool(veredito.get("destravar")),
                            "vaga": {"par": par,
                                     "motivo": _motivo(vaga.get("motivo"), 200)},
                            "motivo": _motivo(veredito.get("motivo"))}

    if tipo == "saida":
        acao = veredito.get("acao")
        if acao not in ("SAIR", "SEGURAR"):
            return False, "acao invalida: %s" % (acao,), None
        alvo = _veredito_numero(veredito.get("novo_alvo_usdt"))
        stop = _veredito_numero(veredito.get("novo_stop_usdt"))
        if alvo is not None and alvo <= 0:
            return False, "novo_alvo_usdt precisa ser > 0", None
        if stop is not None and stop <= 0:
            return False, "novo_stop_usdt precisa ser > 0", None
        return True, None, {
            "acao": acao,
            "motivo": _motivo(veredito.get("motivo")),
            "novo_alvo_usdt": alvo,
            "novo_stop_usdt": stop,
        }

    if tipo == "sentimento_lote":
        n_itens = ctx.get("n_itens")
        try:
            n_itens = int(n_itens) if n_itens is not None else None
        except (TypeError, ValueError):
            n_itens = None
        classificacoes = veredito.get("classificacoes")
        if not isinstance(classificacoes, list):
            return False, "classificacoes nao e lista", None
        itens = []
        vistos = set()
        for item in classificacoes:
            try:
                if not isinstance(item, dict):
                    continue
                idx = item.get("i")
                if isinstance(idx, bool) or not isinstance(idx, int):
                    continue
                if idx < 0 or (n_itens is not None and idx >= n_itens):
                    continue
                if idx in vistos:
                    continue
                sentimento = item.get("sentimento")
                if sentimento not in ("positivo", "negativo", "neutro"):
                    continue
                prob = item.get("probabilidade")
                if prob is not None:
                    if isinstance(prob, bool) or not isinstance(
                            prob, (int, float)):
                        prob = None
                    else:
                        prob = max(0, min(100, int(prob)))
                vistos.add(idx)
                itens.append({
                    "i": idx,
                    "sentimento": sentimento,
                    "motivo": _motivo(item.get("motivo"), 300),
                    "moedas": _veredito_moedas(item.get("moedas")),
                    "tipo_evento": (str(item.get("tipo_evento")).strip()
                                    if item.get("tipo_evento") else None),
                    "moeda": (str(item.get("moeda")).strip().upper()
                              if item.get("moeda") else None),
                    "boato": bool(item.get("boato")),
                    "probabilidade": prob,
                })
            except Exception:
                continue
        if not itens:
            return False, "classificacoes vazias/invalidas", None
        return True, None, {"classificacoes": itens}

    # estudo / auditoria
    limite = 20000 if tipo == "estudo" else 5000
    texto = veredito.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return False, "texto vazio", None
    return True, None, {"texto": texto.strip()[:limite]}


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


def job_expirado(job, agora=None, timeout=None):
    """True quando o job passou de ``timeout`` sem resultado.

    ``timeout`` (opcional, em segundos; padrao TIMEOUT_SEG): os
    jobs de trade usam TIMEOUTS_TRADE por tipo.

    Um ``criado_ts`` malformado (nao-numerico) e tratado como
    expirado (N4): o job e podado com honestidade em vez de levantar
    ValueError e travar a fila. ``criado_ts`` ausente (None/0)
    continua significando "nao expirado", como antes — os patches
    sempre escrevem ``time.time()``.
    """
    ts = float(agora if agora is not None else time.time())
    try:
        limite = float(timeout) if timeout is not None else TIMEOUT_SEG
    except (TypeError, ValueError):
        limite = TIMEOUT_SEG
    try:
        criado = float((job or {}).get("criado_ts") or 0)
    except (TypeError, ValueError):
        return True
    return criado > 0 and (ts - criado) > limite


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
                             agora=None, chave_decisao=None, janela=None):
    """Job pendente DURAVEL com mesmo (tipo, origem, chat_id, pedido)
    dentro de 30 min, ou None.

    Com ``chave_decisao`` (jobs de trade): a duplicata e o job com a
    MESMA chave canonica (sem preco/timestamp) — o pedido textual
    pode diferir em detalhe, a chave e o que define a decisao.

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
            if chave_decisao is not None:
                if str(job.get("chave_decisao") or "") != str(
                        chave_decisao):
                    continue
            elif _normalizar_pedido(job.get("pedido")) != alvo:
                continue
            criado = job.get("criado_ts")
            if criado is None:
                continue
            criado_f = float(criado)
            limite = float(janela) if janela else TIMEOUT_SEG
            if criado_f > 0 and (ts - criado_f) <= limite:
                return job
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Escrita do pedido na fila
# ---------------------------------------------------------------------------

def escalar_para_muse(gh, pedido, tipo, origem, chat_id, foto_bytes=None,
                      foto_mime=None, pendentes_atuais=0, chave=None,
                      agora=None, pendentes=None, prompt=None, dados=None,
                      chave_decisao=None, prefixo=None):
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
    criar um segundo job depois de um restart (N2). Trade: ``tipo``
    em TIPOS_TRADE exige ``origem == "trade"`` e ``prompt`` (verbatim
    do LLM) + ``dados`` (snapshot); ``chave_decisao`` e a chave
    canonica de dedup (sem preco/timestamp); ``prefixo`` padrao
    "PT" para trade e "PM" para midia. Nunca levanta.
    """
    ts = float(agora if agora is not None else time.time())
    ok, erro = validar_pedido(tipo, pedido, foto_bytes, foto_mime,
                              prompt=prompt, dados=dados)
    if not ok:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": erro}
    if origem not in ORIGENS:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "origem invalida: %s" % origem}
    eh_trade = tipo in TIPOS_TRADE
    if eh_trade and origem != "trade":
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "job de trade exige origem 'trade'"}
    if not eh_trade and origem == "trade":
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "origem 'trade' so vale para job de trade"}
    if not str(chat_id or "").strip():
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "chat_id vazio"}
    try:
        _n_pendentes = int(pendentes_atuais or 0)
    except (TypeError, ValueError):
        # R57: contagem desconhecida nao vira zero (nao contorna o limite)
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "pendentes_atuais invalido: %r" % (pendentes_atuais,)}
    if gh is None:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "sem acesso ao GitHub neste host"}

    # Dedupe de geracao (21/12 19:53): chave canonica derivada dos
    # dados vence a do chamador (que trazia seq/ts/bucket de tempo e
    # nunca repetia). So nao_execucao e vigia_sugestao; o resto do
    # trade segue exatamente como antes.
    _dedupe = chave_dedupe_ponte(tipo, dados) if eh_trade else None
    janela_dedupe = TIMEOUT_SEG
    if _dedupe is not None:
        chave_decisao, janela_dedupe = _dedupe
        chave = "trade:%s" % chave_decisao
    elif chave_decisao is not None:
        chave = chave or "trade:%s" % str(chave_decisao)
    else:
        chave = chave or _chave_dedup(tipo, origem, chat_id, pedido)
    anterior = _REGISTRO_ENVIADOS.get(chave)
    if anterior and (ts - anterior[1]) <= janela_dedupe:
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
                                        pedido, ts,
                                        chave_decisao=chave_decisao,
                                        janela=janela_dedupe)
        if _dup is not None:
            try:
                _dup_ts = float(_dup.get("criado_ts") or 0)
            except (TypeError, ValueError):
                _dup_ts = ts
            _REGISTRO_ENVIADOS[chave] = (_dup["job_id"],
                                         _dup_ts if _dup_ts > 0 else ts)
            return {"ok": True, "job_id": _dup["job_id"],
                    "duplicado": True, "erro": None}

    # R57: o limite so vale quando vai CRIAR job novo; retry identico de
    # job ainda pendente devolve o job existente mesmo com a fila cheia.
    if _n_pendentes >= MAX_PENDENTES_POR_CHAT:
        return {"ok": False, "job_id": None, "duplicado": False,
                "erro": "fila cheia: ja ha %d pedidos seus aguardando "
                        "a Muse" % MAX_PENDENTES_POR_CHAT}

    job_id = gerar_job_id(ts, prefixo or ("PT" if eh_trade else "PM"))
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
        "prompt": prompt if eh_trade else None,
        "dados": dados if (eh_trade or tipo in ("busca_codespace", "tarefa_navegador")) else None,
        "chave_decisao": (str(chave_decisao) if chave_decisao is not None
                          else None),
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
    if not job_id or not re.fullmatch(
            r"(?:PM|PT)-[0-9]{8}-[0-9]{6}-[0-9A-F]{4}", str(job_id)):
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
        if not str(job_id).startswith("PM-"):
            # Ponte de trade: job PT-* nao pertence a fila de midia —
            # sai da lista em silencio; o worker de trade e o dono.
            return ("descartado", None)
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
# Verificacao dos pendentes de TRADE (o que o agendador do bot chama
# 1x/20 s; worker proprio a cada 2 min). Diferencas para a midia:
# - timeout por tipo (TIMEOUTS_TRADE), nao 30 min fixos;
# - resultado "pronto" traz ``veredito`` (JSON) e ``arquivo``/``mime``
#   SEMPRE nulos — trade nunca devolve midia;
# - o marcador ``.entregue`` NAO e escrito aqui: o bot so o escreve
#   DEPOIS de aplicar o veredito (ESPEC §5.2). Se o bot cair entre
#   ler e aplicar, o job volta como "descartado" na proxima passada
#   (o marcador ja existe) e o fail-safe do tipo ja cuidou do trade.
# ---------------------------------------------------------------------------

def _entrega_trade(job, status, veredito, erro, ts, texto=""):
    """Entrega de trade (sem midia). ``latencia_seg``: tempo entre a
    criacao do job e a leitura do resultado."""
    try:
        criado = float(job.get("criado_ts") or 0)
        latencia = (ts - criado) if criado > 0 else None
    except (TypeError, ValueError):
        latencia = None
    return {
        "job_id": job.get("job_id"), "chat_id": job.get("chat_id"),
        "origem": job.get("origem"), "tipo": job.get("tipo"),
        "pedido": job.get("pedido"),
        "chave_decisao": job.get("chave_decisao"),
        "dados": job.get("dados") or {},
        "criado_ts": job.get("criado_ts"),
        "latencia_seg": latencia,
        "status": status,
        "veredito": veredito,
        "arquivo": None, "mime": None,
        "texto": texto or "",
        "erro": erro,
    }


def _verificar_job_trade(gh, job, ts):
    """Verifica UM job PT-* pendente. Mesmos kinds de ``_verificar_job``:
    ("entrega", entrega) | ("pendente", job) | ("expirado", job) |
    ("descartado", None). Nunca levanta: um job ruim volta como
    pendente e nunca trava a fila dos demais; ``job_expirado`` (com
    o timeout do tipo) poda o job com honestidade na passada
    seguinte. Veredito invalido ou resultado com arquivo/mime vira
    entrega de erro — o fail-safe do tipo aplica no bot."""
    try:
        job_id = job["job_id"]
        if not str(job_id).startswith("PT-"):
            # Job de midia (PM-*) nao pertence a fila de trade.
            return ("descartado", None)
        tipo = job.get("tipo")
        timeout = TIMEOUTS_TRADE.get(tipo, TIMEOUT_TRADE_MAX_SEG)
        if job_expirado(job, ts, timeout=timeout):
            return ("expirado", job)
        if _ja_entregue(gh, job_id):
            return ("descartado", None)  # ja aplicado numa passada anterior
        resultado = ler_resultado(gh, job_id)
        if resultado is None:
            return ("pendente", job)
        if resultado.get("status") == "erro":
            return ("entrega", _entrega_trade(
                job, "erro", None,
                resultado.get("erro") or "a Muse nao conseguiu analisar",
                ts))
        # status == "pronto": trade nunca traz arquivo/mime.
        if resultado.get("arquivo") is not None or \
                resultado.get("mime") is not None:
            return ("entrega", _entrega_trade(
                job, "erro", None,
                "resultado de trade nao pode trazer arquivo/mime", ts))
        dados_job = job.get("dados") or {}
        ok, erro_v, normalizado = validar_veredito(
            tipo, resultado.get("veredito"),
            contexto={"lado": dados_job.get("lado"),
                      "n_itens": dados_job.get("n_itens")})
        if not ok:
            return ("entrega", _entrega_trade(
                job, "erro", None,
                "veredito invalido: %s" % erro_v, ts))
        return ("entrega", _entrega_trade(
            job, "pronto", normalizado, None, ts,
            texto=resultado.get("texto") or ""))
    except Exception:
        return ("pendente", job)


def buscar_resultados_trade(gh, pendentes, agora=None):
    """Verifica os jobs PT-* pendentes e devolve::

        {"entregas": [...], "pendentes": [...], "expirados": [...]}

    Cada entrega::

        {"job_id", "chat_id", "origem", "tipo", "pedido",
         "chave_decisao", "dados", "criado_ts", "latencia_seg",
         "status": "pronto" | "erro", "veredito": dict|None,
         "arquivo": None, "mime": None, "texto": str, "erro": str|None}

    Regras: timeout por tipo (TIMEOUTS_TRADE); job expirado vai
    para ``expirados``; resultado "erro" ou veredito invalido vira
    entrega de erro; o marcador ``.entregue`` NAO e escrito aqui —
    o bot o escreve depois de aplicar o veredito. Sem resultado
    ainda, o job continua pendente. Nunca levanta.
    """
    ts = float(agora if agora is not None else time.time())
    entregas, restantes, expirados = [], [], []
    for job in (pendentes or []):
        if not isinstance(job, dict) or not job.get("job_id"):
            continue
        kind, payload = _verificar_job_trade(gh, job, ts)
        if kind == "entrega":
            entregas.append(payload)
        elif kind == "expirado":
            expirados.append(payload)
        elif kind == "pendente":
            restantes.append(payload)
        # "descartado": ja aplicado antes; sai da lista em silencio.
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
