# -*- coding: utf-8 -*-
"""
Zeus — ESPELHO R2 (Cloudflare R2 como espelho do Backblaze B2).

Módulo puro (só stdlib: sem boto3, sem requests, sem importar app/bot).
É a camada do espelho decidida pelo Danilo em 2026-12-10 10:51
("implementa o R2 como espelho do B2"):

  * ESCRITA: toda escrita no B2 também escreve no R2 (best-effort).
    Uma falha no R2 NUNCA quebra o caminho do B2 nem a decisão do
    trade — o espelho só soma, nunca subtrai.
  * LEITURA: prefere o R2 (sem teto de download — é o que matou o B2
    em 2026-12-10, ``download_cap_exceeded``). Em qualquer erro do R2
    (ou chave ausente nele), cai para o B2 sem mudar o contrato.
  * SEM R2 CONFIGURADO: comporta-se EXATAMENTE como hoje (só B2),
    sem erro e sem mudança de comportamento. O R2 é opcional.

Credenciais por ambiente/segredos (nunca hardcodadas, nunca logadas,
nunca escritas em arquivo/relatório/log — só os NOMES das variáveis
aparecem aqui)::

    R2_ACCOUNT_ID         (id da conta Cloudflare)
    R2_ACCESS_KEY_ID      (access key do token R2)
    R2_SECRET_ACCESS_KEY  (secret key do token R2)
    R2_BUCKET             (nome do bucket R2)

Endpoint: ``https://<account-id>.r2.cloudflarestorage.com`` (API
compatível com S3, assinatura SigV4, região ``auto``).

Cliente S3 em stdlib (urllib + hmac + hashlib): o app já usa boto3
no caminho B2, mas o bot NÃO tem boto3 garantido no host — um único
cliente stdlib serve bot, app e monitor sem nenhuma dependência nova.

Uso (o chamador injeta o leitor de segredos quando não é env)::

    from zeus_r2_espelho import baixar, espelhar_put, configurado

    estado, dados = baixar("memoria/estado_trade.json", log_fn=log)
    if estado == "ok":
        ...  # veio do R2; NÃO registra orçamento B2
    else:
        ...  # cai para o B2 como antes

    espelhar_put(chave, corpo_bytes, "application/json", log_fn=log)
    # best-effort: True/False, nunca levanta.

Backfill (popular o R2 uma vez, após o reset do B2)::

    from zeus_r2_espelho import backfill
    resumo = backfill(b2_listar, b2_baixar, log_fn=log)
    # {"status": "ok"|"ja_feito"|"nao_configurado", "copiadas": n, ...}
    # Nunca levanta; guarda marcador local (".r2_backfill.json") e não
    # repete sem forcar=True. Se o B2 estiver ilegível, só loga e
    # continua só-B2. Status "vazio" = o B2 não tinha nenhuma chave
    # candidata (nada para copiar; o marcador NÃO é gravado — a
    # próxima execução tenta de novo). Status "teto" = o guarda do
    # free tier já estava atingido.

Guarda do free tier (regra do Danilo, 11:37): o R2 é grátis até
1M de operações Classe A e 10M de Classe B por mês; o painel da
Cloudflare só ALERTA, não bloqueia — então o teto vive AQUI.
Contador mensal persistido em disco (".r2_uso_mensal.json" ao lado
do módulo; mês UTC; zera no virar do mês): cada PUT/DELETE/LIST
conta 1 Classe A, cada GET/HEAD conta 1 Classe B. Limite seguro em
80% (800 mil A / 8M B). Ao atingir, TODAS as operações do R2 param
(leitura e escrita) e tudo segue só no B2, com log 1x/mês — o
guarda é fail-open para o B2 (nunca quebra o B2 nem uma decisão de
trade). O contador é por processo (bot, monitor e app rodam em
hosts diferentes e não partilham disco); cada um tem o seu teto de
80% — na prática o volume do espelho é de centenas de operações/
dia, ordens de grandeza abaixo do teto. Bytes armazenados: o
contador guarda o tamanho por chave (PUT registra, DELETE remove);
acima de 80% de 10 GB-month só LOGA (tripwire — o cofre tem ~50 MB;
armazenamento nunca é o gargalo). Estado novo "teto" em
``baixar``/``baixar_com_etag`` (o R2 está configurado, mas no teto):
os chamadores tratam como qualquer não-"ok" (caem para o B2).
``uso_resumo()`` devolve os contadores e o estado do teto (só
leitura, não conta operação).

Intercalamento B2 <-> R2 (regra do Danilo, 11:38): as LEITURAS
revezam a fonte — ``escolher_r2_primeiro(processo, getenv)``
decide por leitura. Base 95% R2 / 5% B2 (round-robin determinístico
de 20, sem aleatório — testável; Danilo 14/12: B2 queimando rápido), preferindo o R2 (egress grátis,
sem teto de download). O revezamento respeita OS DOIS guardas: o
contador diário persistido do B2 (P0 — fatias bot 800 / app 300 /
monitor 1200 Classe B por dia, reset 21:00) e o guarda mensal do R2
(80%). Se o R2 está no teto ou sem config, TODAS as leituras vão
para o B2; se o B2 está degradado (fatia estourada), TODAS vão para
o R2. Se o B2 está com pouco restante (<25%), o peso sobe para 100%
R2; se o R2 está com pouco restante (<25%), cai para 30% R2. As
ESCRITAS continuam espelhando nos dois quando saudáveis; se um lado
está no teto ou indisponível, escreve-se só no outro — e o lado
faltante é curado depois (ver "cura do B2" abaixo). O espelho NUNCA
reintroduz salvamento em massa: ele espelha só o que o bot/app já
decidiu salvar pela retenção seletiva do P0 (só lições enquanto
úteis, com poda); o gate por ETag continua.

Cura do B2 (falha de escrita no B2): quando o PUT no B2 falha
(rede/auth/5xx — NUNCA por recusa do portão, que é política e vale
nos dois lados), a escrita não se perde: vai só para o R2 e a chave
entra na fila ".r2_cura_b2.json" (``marcar_cura_b2``, máx. 200
chaves). ``curar_b2_pendente(escrever_b2, ...)`` baixa do R2 e
reescreve no B2 (com ``como_json=True`` o escritor recebe o objeto
parseado, ex. ``b2_salvar`` do bot; com False recebe os bytes crus,
ex. ``zf_b2_put_v2`` do app). Chave que o B2 não aceita (ex.: bytes
não-JSON com como_json=True) sai da fila com log — continua no R2,
legível pelo intercalamento. A cura é disparada após cada escrita
bem-sucedida no B2 e pela thread de manutenção do bot (1x/6h); tem
guarda anti-reentrância. O cofre (SQLite) não precisa da fila: o
sync do app retenta do banco local até conseguir.

O que o espelho cobre (propósito, Danilo 11:39): o cofre INTEIRO
("banco/zeus_chat.db" — todo o histórico do chat) e TODAS as chaves
de memória do chat ("memoria/fatos.json" — fatos aprendidos;
"memoria/pendentes.json" — candidatos a SALVAR; "memoria/perfil.
json"; "memoria/fontes.json"; "memoria/cerebro_skills.json" e
"cerebro_catalogo.json"), além das chaves de trade (estado,
histórico, lições, estudos). É isso que deixa o Zeus responder da
memória e chamar menos LLM. Cobertura = a allowlist da REGRA B2
(``zeus_b2_regra.ALLOWLIST_EXATA``): o portão recusa chave fora dela
nos DOIS lados, então tudo que o sistema salva está no espelho —
nenhuma classe de chave de memória fica fora (ver RELATORIO.md §8,
tabela de cobertura).

Fail-open por desenho (mesmo espírito da REGRA B2, M6): se este
módulo faltar ou falhar ao importar, os chamadores seguem o caminho
B2 antigo (o import é preguiçoso, dentro das funções, com try/except).
"""

import hashlib
import hmac
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as _ET

R2_ENV_ACCOUNT = "R2_ACCOUNT_ID"
R2_ENV_ACCESS = "R2_ACCESS_KEY_ID"
R2_ENV_SECRET = "R2_SECRET_ACCESS_KEY"
R2_ENV_BUCKET = "R2_BUCKET"

_R2_REGIAO = "auto"
_R2_SERVICO = "s3"

# Timeouts em segundos (urllib: um único valor por operação).
_TEMPO_HEAD = 8
_TEMPO_GET = 10
# N1 (correção): o PUT padrão era 30 s e o relatório dizia 10 s.
# Um PUT síncrono de 30 s dentro de ``b2_salvar`` seguraria o ciclo
# do bot numa rede lenta; 10 s é o teto aceitável para os JSONs do
# trade (KBs). O cofre (até 50 MB) e o backfill passam timeout=30
# explicitamente; o GET do cofre continua 60 s (thread de fundo).
_TEMPO_PUT = 10
_TEMPO_PUT_COFRE = 30
_TEMPO_DELETE = 10
_TEMPO_LISTA = 15
_TEMPO_GET_COFRE = 60  # vault (até 50 MB), roda em thread de fundo

# ---------------------------------------------------------------------------
# Guarda do free tier do R2 (regra do Danilo, 11:37).
#
# Free tier mensal do R2: 1M de operações Classe A (PUT/POST/DELETE/
# LIST), 10M de Classe B (GET/HEAD), 10 GB-month de armazenamento,
# egress grátis. O teto seguro é 80% de cada cota — sobra 20% de
# margem para a corrida entre processos e para o atraso do contador
# em disco (flush 1x/60 s). Ao atingir, o R2 para por completo
# (leitura e escrita) e tudo segue só no B2.
# ---------------------------------------------------------------------------

_LIMITE_CLASSE_A_MES = 800000      # 80% de 1.000.000
_LIMITE_CLASSE_B_MES = 8000000     # 80% de 10.000.000
_LIMITE_BYTES_MES = 8000000000     # 80% de 10 GB-month (só tripwire/log)
_USO_ARQUIVO = ".r2_uso_mensal.json"
_USO_FLUSH_SEG = 60.0              # persiste o contador no máx. 1x/60 s
_USO_MEM = {"mes": None, "classe_a": 0, "classe_b": 0,
            "bytes_escritos": 0, "chaves": {}}
_USO_ULTIMO_DISCO = {"ts": 0.0}
_USO_LOCK = threading.RLock()  # RLock: _uso_registrar chama _uso_estado

# ---------------------------------------------------------------------------
# Intercalamento B2 <-> R2 (regra do Danilo, 11:38).
#
# Leituras revezam a fonte: base 95% R2 / 5% B2 (round-robin
# determinístico de 20 — sem aleatório, para o teste de distribuição
# ser exato; Danilo 14/12/2026 cortou o B2 de 30% para 5% até o
# consumo estabilizar). O peso se move para proteger o lado com pouco
# restante: B2 com <25% restante -> 100% R2; R2 com <25% restante
# -> 30% R2 (teto gratuito do R2 intacto).
# O teto do B2 é DIÁRIO (reset 21:00) e o do R2 é MENSAL — o
# revezamento usa a fração restante de cada um no seu próprio
# período, por isso os dois duram o dia/mês inteiro em vez de um
# queimar cedo.
# ---------------------------------------------------------------------------

_PESO_R2_BASE = 0.95
_PESO_R2_B2_BAIXO = 1.00
_PESO_R2_R2_BAIXO = 0.30
_LIMITE_RESTANTE_BAIXO = 0.25
_INTERCALAR_CONTADOR = {"n": 0}

# ---------------------------------------------------------------------------
# Fila de cura do B2 (escrita que foi só para o R2 porque o B2
# falhou). Arquivo ao lado do módulo; máx. 200 chaves (as mais
# recentes; as mais antigas caem — continuam no R2, legíveis).
# ---------------------------------------------------------------------------

_CURA_ARQUIVO = ".r2_cura_b2.json"
_CURA_MAX_CHAVES = 200
_CURA_EM_ANDAMENTO = {"ativo": False}

_CONFIG_CACHE = {"cfg": None, "lido": False}
_LOGADO = {"ativo": False, "falha_leitura": False, "falha_escrita": False}

# Item 7 (correção Toqi 16/12): memoria/licoes.json só grava pela
# união B2∪R2 + CAS condicional de registrar_licao_com_prova.
# PUT/DELETE cegos, backfill, reconciliação por frescor e cura do
# B2 nesta chave são escritores fora do CAS (apagariam registro
# só-B2/só-R2) e ficam BLOQUEADOS aqui, no choke point do espelho.
# put_condicional/espelhar_put_condicional seguem permitidos.
CHAVE_CAS_OBRIGATORIO = "memoria/licoes.json"


def _bloqueado_fora_do_cas(chave, log_fn=None):
    if str(chave or "") == CHAVE_CAS_OBRIGATORIO:
        _log_msg(log_fn, "[R2] escrita cega em %s bloqueada "
                 "(item 7: so uniao+CAS)" % CHAVE_CAS_OBRIGATORIO)
        return True
    return False


# Transporte injetável (só para testes): fn(method, url, headers,
# dados, timeout) -> (status:int, headers:dict, corpo:bytes).
_TRANSPORTE = None


def definir_transporte(fn):
    """Injeta o transporte HTTP (só para testes). None = urllib real."""
    global _TRANSPORTE
    _TRANSPORTE = fn


def resetar_config():
    """Limpa o cache de config e os logs 1x (só para testes). Também
    zera o contador de intercalamento e o contador mensal em memória
    (o arquivo em disco é apagado, para o teste começar do zero)."""
    _CONFIG_CACHE["cfg"] = None
    _CONFIG_CACHE["lido"] = False
    for k in _LOGADO:
        _LOGADO[k] = False
    _INTERCALAR_CONTADOR["n"] = 0
    try:
        with _USO_LOCK:
            _USO_MEM["mes"] = None
            _USO_MEM["classe_a"] = 0
            _USO_MEM["classe_b"] = 0
            _USO_MEM["bytes_escritos"] = 0
            _USO_MEM["chaves"] = {}
            _USO_ULTIMO_DISCO["ts"] = 0.0
        _caminho = _uso_caminho()
        if _caminho and os.path.exists(_caminho):
            os.remove(_caminho)
        _cura = _cura_caminho()
        if _cura and os.path.exists(_cura):
            os.remove(_cura)
    except Exception:
        pass


def _log_msg(log_fn, msg):
    if log_fn is None:
        return
    try:
        log_fn(msg)
    except Exception:
        pass


def _log_uma_vez(log_fn, chave, msg):
    if _LOGADO.get(chave):
        return
    _LOGADO[chave] = True
    _log_msg(log_fn, msg)


# ---------------------------------------------------------------------------
# Guarda do free tier do R2.
# ---------------------------------------------------------------------------

def _uso_mes_atual():
    """Mês UTC atual ("AAAA-MM") — o mês do R2 vira à 00:00 UTC."""
    return time.strftime("%Y-%m", time.gmtime())


def _uso_caminho():
    """Arquivo do contador mensal, ao lado deste módulo. None se não
    der para resolver (o guarda segue só em memória — nunca levanta)."""
    try:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            _USO_ARQUIVO)
    except Exception:
        return None


def _uso_carregar():
    """Carrega o contador do disco para a memória. Nunca levanta.

    As chaves armazenadas valem em qualquer mês (os objetos
    persistem); as operações só valem no mês do arquivo.
    """
    try:
        caminho = _uso_caminho()
        if not caminho or not os.path.exists(caminho):
            return
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if not isinstance(dados, dict):
            return
        chaves = dados.get("chaves")
        if isinstance(chaves, dict):
            _USO_MEM["chaves"] = {str(k): int(v or 0)
                                  for k, v in chaves.items()}
        if dados.get("mes") == _uso_mes_atual():
            _USO_MEM["mes"] = dados.get("mes")
            _USO_MEM["classe_a"] = int(dados.get("classe_a") or 0)
            _USO_MEM["classe_b"] = int(dados.get("classe_b") or 0)
            _USO_MEM["bytes_escritos"] = int(dados.get("bytes_escritos") or 0)
    except Exception:
        pass


def _uso_salvar():
    """Persiste o contador em disco (atômico tmp+replace). Nunca
    levanta. Chamado com o lock segurado."""
    try:
        caminho = _uso_caminho()
        if not caminho:
            return
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"mes": _USO_MEM.get("mes"),
                       "classe_a": int(_USO_MEM.get("classe_a") or 0),
                       "classe_b": int(_USO_MEM.get("classe_b") or 0),
                       "bytes_escritos": int(_USO_MEM.get("bytes_escritos") or 0),
                       "chaves": dict(_USO_MEM.get("chaves") or {})}, f)
        os.replace(tmp, caminho)
        _USO_ULTIMO_DISCO["ts"] = time.time()
    except Exception:
        pass


def _uso_estado():
    """Estado do contador do mês atual (dict; nunca levanta).

    Carrega do disco na primeira chamada do mês; no virar do mês,
    zera as operações (as chaves armazenadas são mantidas — os
    objetos persistem entre meses — e o tripwire de bytes continua
    valendo).
    """
    try:
        with _USO_LOCK:
            mes = _uso_mes_atual()
            if _USO_MEM.get("mes") != mes:
                _uso_carregar()
                if _USO_MEM.get("mes") != mes:
                    _USO_MEM["mes"] = mes
                    _USO_MEM["classe_a"] = 0
                    _USO_MEM["classe_b"] = 0
                    _USO_MEM["bytes_escritos"] = 0
                    if not isinstance(_USO_MEM.get("chaves"), dict):
                        _USO_MEM["chaves"] = {}
                    _uso_salvar()
            return _USO_MEM
    except Exception:
        return _USO_MEM


def _teto_atingido():
    """True quando o R2 já bateu o teto seguro do mês (80%). Nunca
    levanta (em dúvida, deixa passar — fail-open)."""
    try:
        est = _uso_estado()
        return (int(est.get("classe_a") or 0) >= _LIMITE_CLASSE_A_MES
                or int(est.get("classe_b") or 0) >= _LIMITE_CLASSE_B_MES)
    except Exception:
        return False


def _uso_registrar(classe, chave=None, tamanho="manter"):
    """Registra 1 operação no contador mensal. Nunca levanta.

    ``classe``: "a" (PUT/DELETE/LIST) ou "b" (GET/HEAD). ``tamanho``:
    bytes do PUT com sucesso (registra a chave no mapa de
    armazenados), None (DELETE com sucesso — remove a chave do mapa)
    ou "manter" (só conta a operação; falha ou leitura — o mapa não
    muda). Persiste no máx. 1x/60 s, ou na hora quando o teto é
    atingido (para o estado "no teto" sobreviver a um restart).
    """
    try:
        with _USO_LOCK:
            est = _uso_estado()
            if classe == "a":
                est["classe_a"] = int(est.get("classe_a") or 0) + 1
                if chave is not None and tamanho != "manter":
                    chaves = est.setdefault("chaves", {})
                    if tamanho is None:
                        chaves.pop(str(chave), None)
                    else:
                        chaves[str(chave)] = int(tamanho)
                        est["bytes_escritos"] = (int(est.get("bytes_escritos") or 0)
                                                 + int(tamanho))
            elif classe == "b":
                est["classe_b"] = int(est.get("classe_b") or 0) + 1
            atingiu = (int(est.get("classe_a") or 0) >= _LIMITE_CLASSE_A_MES
                       or int(est.get("classe_b") or 0) >= _LIMITE_CLASSE_B_MES)
            agora = time.time()
            if (atingiu
                    or agora - float(_USO_ULTIMO_DISCO.get("ts") or 0) >= _USO_FLUSH_SEG):
                _uso_salvar()
    except Exception:
        pass


def _bloqueado_por_teto(log_fn=None):
    """True se o R2 está no teto do free tier (log 1x). Nunca levanta.

    Usado no topo de baixar/baixar_com_etag/espelhar_put/
    espelhar_delete/listar/backfill: quando True, o chamador segue
    só no B2. Também emite o tripwire de bytes armazenados (1x).
    """
    try:
        if _teto_atingido():
            _log_uma_vez(log_fn, "teto_r2",
                         "[R2] teto do free tier atingido (80%%: %d A / %d B); "
                         "segue só B2 até o virar do mês."
                         % (_LIMITE_CLASSE_A_MES, _LIMITE_CLASSE_B_MES))
            return True
        est = _uso_estado()
        armazenados = sum(int(v or 0)
                          for v in (est.get("chaves") or {}).values())
        if armazenados >= _LIMITE_BYTES_MES:
            _log_uma_vez(log_fn, "bytes_r2",
                         "[R2] armazenamento estimado %d bytes (>= 80%% de "
                         "10 GB); o teto de ops continua valendo." % armazenados)
    except Exception:
        pass
    return False


def uso_resumo():
    """Contadores do mês e estado do teto (só leitura; não conta
    operação). Devolve dict com mes/classe_a/classe_b/limite_a/
    limite_b/bytes_armazenados/limite_bytes/teto_atingido. Nunca
    levanta."""
    try:
        est = _uso_estado()
        chaves = est.get("chaves") or {}
        return {"mes": est.get("mes"),
                "classe_a": int(est.get("classe_a") or 0),
                "classe_b": int(est.get("classe_b") or 0),
                "limite_a": _LIMITE_CLASSE_A_MES,
                "limite_b": _LIMITE_CLASSE_B_MES,
                "bytes_armazenados": sum(int(v or 0) for v in chaves.values()),
                "limite_bytes": _LIMITE_BYTES_MES,
                "teto_atingido": _teto_atingido()}
    except Exception:
        return {"mes": None, "classe_a": 0, "classe_b": 0,
                "limite_a": _LIMITE_CLASSE_A_MES,
                "limite_b": _LIMITE_CLASSE_B_MES,
                "bytes_armazenados": 0, "limite_bytes": _LIMITE_BYTES_MES,
                "teto_atingido": False}


# ---------------------------------------------------------------------------
# Intercalamento B2 <-> R2.
# ---------------------------------------------------------------------------

def _b2_restante(processo):
    """Fração restante (0..1) da fatia diária de Classe B do processo,
    ou None quando não dá para saber (módulo ausente, processo sem
    fatia). Nunca levanta."""
    try:
        from zeus_b2_regra import ORCAMENTO_CLASSE_B_DIA as _FATIAS
        from zeus_b2_regra import orcamento_contagem as _contagem
        fatia = _FATIAS.get(processo)
        if not fatia:
            return None
        usados = _contagem(processo)
        return max(0.0, min(1.0, (fatia - usados) / float(fatia)))
    except Exception:
        return None


def _r2_restante():
    """Fração restante (0..1) da Classe B mensal do R2 (a classe das
    leituras). Nunca levanta."""
    try:
        est = _uso_estado()
        return max(0.0, min(1.0, (_LIMITE_CLASSE_B_MES
                                  - int(est.get("classe_b") or 0))
                             / float(_LIMITE_CLASSE_B_MES)))
    except Exception:
        return None


def escolher_r2_primeiro(processo="bot", getenv=None):
    """True = tentar o R2 primeiro nesta leitura; False = o B2.

    Ordem de decisão (fail-open, nunca levanta):
    1. R2 sem config ou no teto do free tier -> sempre B2.
    2. B2 degradado (fatia diária estourada) -> sempre R2.
    3. Peso: base 95% R2 / 5% B2; B2 com <25% restante -> 100% R2;
       R2 com <25% restante -> 30% R2. Round-robin determinístico de 20.
    ``processo``: "bot" | "app" | "monitor" (a fatia diária do B2).
    """
    try:
        if config(getenv=getenv) is None or _teto_atingido():
            return False
        b2_restante = _b2_restante(processo)
        if b2_restante is not None and b2_restante <= 0:
            return True
        peso = _PESO_R2_BASE
        if b2_restante is not None and b2_restante < _LIMITE_RESTANTE_BAIXO:
            peso = _PESO_R2_B2_BAIXO
        r2_restante = _r2_restante()
        if r2_restante is not None and r2_restante < _LIMITE_RESTANTE_BAIXO:
            peso = _PESO_R2_R2_BAIXO
        _INTERCALAR_CONTADOR["n"] += 1
        n = _INTERCALAR_CONTADOR["n"]
        return (n - 1) % 20 < int(round(peso * 20))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Fila de cura do B2 (escrita que foi só para o R2).
# ---------------------------------------------------------------------------

def _cura_caminho():
    """Arquivo da fila de cura, ao lado deste módulo. None se não der
    para resolver (a fila segue só em memória — nunca levanta)."""
    try:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            _CURA_ARQUIVO)
    except Exception:
        return None


def _cura_ler():
    """Lista de chaves pendentes de cura do B2 (nunca levanta)."""
    try:
        caminho = _cura_caminho()
        if not caminho or not os.path.exists(caminho):
            return []
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        chaves = dados.get("chaves") if isinstance(dados, dict) else None
        if not isinstance(chaves, list):
            return []
        return [str(c) for c in chaves if c]
    except Exception:
        return []


def _cura_salvar(chaves):
    """Persiste a fila (atômico tmp+replace). Nunca levanta."""
    try:
        caminho = _cura_caminho()
        if not caminho:
            return
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"chaves": list(chaves)}, f)
        os.replace(tmp, caminho)
    except Exception:
        pass


def marcar_cura_b2(chave):
    """Marca a chave para cura do B2 (escrita que foi só para o R2).
    Nunca levanta. Devolve True quando a chave entrou na fila."""
    try:
        chave = str(chave or "")
        if not chave or _bloqueado_fora_do_cas(chave):
            # Licoes nao curam por copia cega: a uniao+CAS do
            # proximo registro reconcilia os dois lados.
            return False
        chaves = _cura_ler()
        if chave in chaves:
            return True
        chaves.append(chave)
        if len(chaves) > _CURA_MAX_CHAVES:
            chaves = chaves[-_CURA_MAX_CHAVES:]
        _cura_salvar(chaves)
        return True
    except Exception:
        return False


def _max_ts(valor, _prof=0):
    """Maior timestamp dentro de `valor` (dict/list/escalar): varre
    campos *_ts / ts (numeros). Devolve 0 quando nao ha nenhum."""
    if _prof > 6:
        return 0
    melhor = 0
    if isinstance(valor, dict):
        for chave, sub in valor.items():
            if isinstance(sub, (int, float)) and not isinstance(sub, bool):
                if chave == "ts" or chave.endswith("_ts"):
                    melhor = max(melhor, sub)
            melhor = max(melhor, _max_ts(sub, _prof + 1))
    elif isinstance(valor, list):
        for sub in valor:
            melhor = max(melhor, _max_ts(sub, _prof + 1))
    return melhor


def comparar_frescor(a, b):
    """Qual copia e mais fresca: "a" | "b" | "empate" (regra max-ts:
    o maior timestamp *_ts/ts dentro do objeto vence; sem timestamp
    dos dois lados, empate). Puro, sem rede."""
    ta = _max_ts(a)
    tb = _max_ts(b)
    if ta > tb:
        return "a"
    if tb > ta:
        return "b"
    return "empate"


def mesclar_dicts(a, b):
    """Funde dois dicts por frescor, chave a chave (nunca perde uma
    chave presente so de um lado). Para cada chave: se os dois lados
    tem dicts, compara o frescor das SUBARVORES (max-ts): a mais
    fresca vence INTEIRA (as folhas de um dict sao correlatas —
    ex.: ts + valor — e fundir folha a folha faria um Frankenstein
    com o ts de um lado e o valor do outro); em empate, funde
    recursivamente. Listas e folhas: vence o lado com o maior
    max-ts; em empate vence `a` (o chamador passa o R2 primeiro).
    Devolve (fundido, info) com info = {"a": n, "b": n,
    "empate": n} (quantas chaves vieram de cada lado). Puro."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        if comparar_frescor(a, b) == "b":
            return b, {"a": 0, "b": 1, "empate": 0}
        return a, {"a": 1, "b": 0, "empate": 0}
    fundido = {}
    info = {"a": 0, "b": 0, "empate": 0}
    for chave in sorted(set(a) | set(b)):
        if chave in a and chave not in b:
            fundido[chave] = a[chave]
            info["a"] += 1
        elif chave in b and chave not in a:
            fundido[chave] = b[chave]
            info["b"] += 1
        else:
            va, vb = a[chave], b[chave]
            if isinstance(va, dict) and isinstance(vb, dict):
                _lado = comparar_frescor(va, vb)
                if _lado == "a":
                    fundido[chave] = va
                    info["a"] += 1
                elif _lado == "b":
                    fundido[chave] = vb
                    info["b"] += 1
                else:
                    sub, subinfo = mesclar_dicts(va, vb)
                    fundido[chave] = sub
                    for k in info:
                        info[k] += subinfo[k]
            else:
                lado = comparar_frescor(va, vb)
                if lado == "b":
                    fundido[chave] = vb
                    info["b"] += 1
                elif lado == "a":
                    fundido[chave] = va
                    info["a"] += 1
                else:
                    fundido[chave] = va
                    info["empate"] += 1
    return fundido, info


def curar_b2_pendente(escrever_b2, getenv=None, log_fn=None, como_json=True,
                      limite=20, ler_b2=None):
    """Copia do R2 de volta para o B2 as chaves da fila de cura.

    ``escrever_b2(chave, dados)`` -> bool: o escritor do chamador
    (bot: ``b2_salvar``; app: wrapper de ``zf_b2_put_v2``). Com
    ``como_json=True`` os dados são o objeto parseado; com False, os
    bytes crus. ``limite``: no máx. quantas chaves por chamada
    (None = todas; o resto fica na fila para a próxima chamada).
    ``ler_b2(chave)`` -> (estado, dados) com estado "ok"|"ausente"|
    "erro" (LEQUE-R2, opcional): quando dado, a cura NAO copia o R2
    por cima cegamente — funde por frescor com o B2 (o B2 pode ter
    ficado mais novo enquanto estava fora); se o B2 ja esta igual
    ou mais novo, a chave e dispensada da fila sem escrever; se o
    B2 esta ilegivel, a chave fica na fila p/ a proxima volta.
    Devolve {"curadas": n, "falhas": n, "descartadas": n,
    "dispensadas": n, "restantes": n}. Nunca levanta. Guarda
    anti-reentrância: se já estiver rodando neste processo,
    devolve zeros.
    """
    resultado = {"curadas": 0, "falhas": 0, "descartadas": 0,
                 "dispensadas": 0, "restantes": 0,
                 "bloqueadas_cas": 0}
    try:
        if _CURA_EM_ANDAMENTO.get("ativo"):
            return resultado
        _CURA_EM_ANDAMENTO["ativo"] = True
        try:
            chaves = _cura_ler()
            if not chaves:
                return resultado
            restantes = []
            for chave in chaves:
                if _bloqueado_fora_do_cas(chave, log_fn):
                    # Copia cega R2->B2 apagaria registro so-B2.
                    # Sai da fila: uniao+CAS reconcilia (item 7).
                    resultado["bloqueadas_cas"] += 1
                    continue
                if limite is not None and (resultado["curadas"]
                                           + resultado["falhas"]
                                           + resultado["descartadas"]) >= limite:
                    restantes.append(chave)
                    continue
                try:
                    estado, dados = baixar(chave, getenv=getenv, log_fn=log_fn)
                except Exception:
                    estado, dados = "erro", None
                if estado != "ok" or not dados:
                    # R2 sem a chave (ou no teto): tenta na próxima.
                    restantes.append(chave)
                    resultado["falhas"] += 1
                    continue
                try:
                    obj = (json.loads(dados.decode("utf-8"))
                           if como_json else dados)
                except Exception:
                    # Bytes que o escritor não aceita: descarta da fila
                    # (continua no R2, legível pelo intercalamento).
                    resultado["descartadas"] += 1
                    _log_msg(log_fn, "[R2] cura do B2: chave descartada "
                             "(não-JSON): %s" % chave)
                    continue
                if como_json and ler_b2 is not None and isinstance(obj, dict):
                    # LEQUE-R2 (reconciliacao): o B2 pode ter ficado
                    # MAIS NOVO que o R2 enquanto estava fora (escrita
                    # direta no B2). Nunca copiar o R2 por cima
                    # cegamente: funde por frescor; se o B2 ja esta
                    # igual ou mais novo, dispensa a chave da fila
                    # sem escrever.
                    try:
                        _est_b2, _dados_b2 = ler_b2(chave)
                    except Exception:
                        _est_b2, _dados_b2 = "erro", None
                    if _est_b2 == "ok" and isinstance(_dados_b2, dict):
                        _fundido, _info = mesclar_dicts(obj, _dados_b2)
                        if _fundido == _dados_b2:
                            resultado["dispensadas"] += 1
                            _log_msg(log_fn, "[R2] cura do B2: %s ja igual "
                                     "ou mais novo no B2; dispensada." % chave)
                            continue
                        obj = _fundido
                    elif _est_b2 == "erro":
                        # B2 ilegivel: nao da p/ saber se esta mais
                        # novo — deixa na fila p/ a proxima volta.
                        restantes.append(chave)
                        resultado["falhas"] += 1
                        continue
                    # "ausente": B2 sem a chave — segue o caminho normal.
                try:
                    ok = escrever_b2(chave, obj)
                except Exception:
                    ok = False
                if ok:
                    resultado["curadas"] += 1
                else:
                    restantes.append(chave)
                    resultado["falhas"] += 1
            _cura_salvar(restantes)
            resultado["restantes"] = len(restantes)
            if resultado["curadas"] or resultado["dispensadas"]:
                _log_msg(log_fn, "[R2] cura do B2: %d curada(s), %d falha(s), "
                         "%d descartada(s), %d dispensada(s), %d restante(s)."
                         % (resultado["curadas"], resultado["falhas"],
                            resultado["descartadas"], resultado["dispensadas"],
                            resultado["restantes"]))
            return resultado
        finally:
            _CURA_EM_ANDAMENTO["ativo"] = False
    except Exception:
        return resultado


def config(getenv=None, forcar_reler=False):
    """Dict com as credenciais R2, ou None quando incompleto.

    ``getenv``: callable(nome) -> valor (padrão: os.getenv). O app
    passa um leitor de st.secrets; bot/monitor usam o padrão. O
    resultado é cacheado por processo (a ativação exige restart do
    processo de qualquer forma, como qualquer segredo novo).
    Nunca devolve — nem loga — valores: só None ou o dict interno.
    """
    if _CONFIG_CACHE["lido"] and not forcar_reler:
        return _CONFIG_CACHE["cfg"]
    ler = getenv if getenv is not None else os.getenv

    def _limpo(nome):
        try:
            v = ler(nome)
        except Exception:
            return ""
        return str(v or "").strip().strip("\"'")

    cfg = {
        "account_id": _limpo(R2_ENV_ACCOUNT),
        "access_key": _limpo(R2_ENV_ACCESS),
        "secret_key": _limpo(R2_ENV_SECRET),
        "bucket": _limpo(R2_ENV_BUCKET),
    }
    _CONFIG_CACHE["cfg"] = cfg if all(cfg.values()) else None
    _CONFIG_CACHE["lido"] = True
    return _CONFIG_CACHE["cfg"]


def configurado(getenv=None):
    """True quando as 4 credenciais R2 estão presentes."""
    return config(getenv=getenv) is not None


def _endpoint(cfg):
    return "https://%s.r2.cloudflarestorage.com" % cfg["account_id"]


def _url_objeto(cfg, chave):
    partes = [urllib.parse.quote(p, safe="-_.~")
              for p in str(chave).split("/")]
    return "%s/%s/%s" % (_endpoint(cfg),
                         urllib.parse.quote(cfg["bucket"], safe="-_.~"),
                         "/".join(partes))


# ---------------------------------------------------------------------------
# Assinatura SigV4 (AWS Signature Version 4, região "auto" do R2).
# ---------------------------------------------------------------------------

def _sha256_hex(dados):
    return hashlib.sha256(dados or b"").hexdigest()


def _hmac_sha256(chave, msg):
    return hmac.new(chave, msg.encode("utf-8"), hashlib.sha256).digest()


def _chave_assinatura(secret_key, data_stamp):
    k_data = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), data_stamp)
    k_regiao = _hmac_sha256(k_data, _R2_REGIAO)
    k_servico = _hmac_sha256(k_regiao, _R2_SERVICO)
    return _hmac_sha256(k_servico, "aws4_request")


def _assinar(method, url, cfg, corpo=b"", ctype=None, params=None, agora=None,
             headers_extra=None):
    """Devolve os headers da requisição assinada (sem enviar nada).

    ``agora``: struct_time UTC (só para testes — sem ele, usa o relógio).
    """
    agora = agora if agora is not None else time.gmtime()
    amz_data = time.strftime("%Y%m%dT%H%M%SZ", agora)
    data_stamp = time.strftime("%Y%m%d", agora)
    partes = urllib.parse.urlsplit(url)
    # O caminho já vem percent-encoded por _url_objeto (ou é o
    # "/<bucket>" seguro da listagem): usar como está, sem recodificar
    # (recodificar "%20" viraria "%2520" e quebraria a assinatura).
    uri_canonico = partes.path or "/"
    if not uri_canonico.startswith("/"):
        uri_canonico = "/" + uri_canonico
    consulta = dict(urllib.parse.parse_qsl(partes.query, keep_blank_values=True))
    if params:
        consulta.update(params)
    query_canonica = "&".join(
        "%s=%s" % (urllib.parse.quote(k, safe="-_.~"),
                   urllib.parse.quote(str(v), safe="-_.~"))
        for k, v in sorted(consulta.items()))
    hash_payload = _sha256_hex(corpo or b"")
    # Item 7 CAS: headers condicionais (If-Match/If-None-Match)
    # entram ASSINADOS na requisição — sem assinar, o R2 pode
    # ignorar/rejeitar e o CAS viraria PUT cego disfarçado.
    extras = {str(k).lower(): str(v).strip()
              for k, v in (headers_extra or {}).items() if str(v).strip()}
    canon = {"host": partes.netloc,
             "x-amz-content-sha256": hash_payload,
             "x-amz-date": amz_data}
    canon.update(extras)
    headers_canonicos = "".join(
        "%s:%s\n" % (k, canon[k]) for k in sorted(canon))
    headers_assinados = ";".join(sorted(canon))
    req_canonica = "\n".join([
        method, uri_canonico, query_canonica, headers_canonicos,
        headers_assinados, hash_payload])
    escopo = "%s/%s/%s/aws4_request" % (data_stamp, _R2_REGIAO, _R2_SERVICO)
    texto_assinar = "\n".join([
        "AWS4-HMAC-SHA256", amz_data, escopo,
        _sha256_hex(req_canonica.encode("utf-8"))])
    assinatura = hmac.new(
        _chave_assinatura(cfg["secret_key"], data_stamp),
        texto_assinar.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "Authorization": (
            "AWS4-HMAC-SHA256 Credential=%s/%s, "
            "SignedHeaders=%s, Signature=%s"
            % (cfg["access_key"], escopo, headers_assinados, assinatura)),
        "x-amz-date": amz_data,
        "x-amz-content-sha256": hash_payload,
    }
    if ctype:
        headers["Content-Type"] = ctype
    for k, v in extras.items():
        headers[k] = v
    if query_canonica:
        url = "%s://%s%s?%s" % (partes.scheme, partes.netloc,
                                partes.path, query_canonica)
    return headers, url


def _http(method, url, headers, dados=None, timeout=10):
    """(status:int|None, headers:dict, corpo:bytes).

    status None = falha de transporte (rede/timeout) — nunca levanta.
    Erro HTTP devolve o status real (404, 403, 500...).
    """
    if _TRANSPORTE is not None:
        try:
            return _TRANSPORTE(method, url, headers, dados, timeout)
        except Exception:
            return None, {}, b""
    req = urllib.request.Request(url, data=dados, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, dict(e.headers or {}), e.read()
        except Exception:
            return e.code, {}, b""
    except Exception:
        return None, {}, b""


def _req(method, chave_ou_url, cfg, corpo=b"", ctype=None, params=None,
         timeout=10, url_direta=False, headers_extra=None):
    """Requisição assinada. Devolve (status, headers, corpo)."""
    url = chave_ou_url if url_direta else _url_objeto(cfg, chave_ou_url)
    headers, url_final = _assinar(method, url, cfg, corpo=corpo,
                                  ctype=ctype, params=params,
                                  headers_extra=headers_extra)
    return _http(method, url_final, headers, dados=corpo or None, timeout=timeout)


def _etag_de(headers):
    for k, v in (headers or {}).items():
        if str(k).lower() == "etag":
            return str(v or "")
    return None


# ---------------------------------------------------------------------------
# Operações cruas (nunca levantam; status None = transporte falhou).
# ---------------------------------------------------------------------------

def head(chave, cfg=None, getenv=None, timeout=_TEMPO_HEAD):
    """(status:int|None, etag:str|None)."""
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return None, None
    status, headers, _corpo = _req("HEAD", chave, cfg, timeout=timeout)
    _uso_registrar("b")  # HEAD é Classe B
    return status, _etag_de(headers)


def get(chave, cfg=None, getenv=None, timeout=_TEMPO_GET):
    """(status:int|None, corpo:bytes|None, etag:str|None)."""
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return None, None, None
    status, headers, corpo = _req("GET", chave, cfg, timeout=timeout)
    _uso_registrar("b")  # GET é Classe B
    if status == 200:
        return status, corpo, _etag_de(headers)
    return status, None, _etag_de(headers)


def put(chave, dados, ctype="application/octet-stream", cfg=None,
        getenv=None, timeout=_TEMPO_PUT):
    """True quando o objeto foi gravado (200/201). Nunca levanta.

    memoria/licoes.json: False sem PUT (item 7, só condicional)."""
    if _bloqueado_fora_do_cas(chave):
        return False
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return False
    status, _h, _c = _req("PUT", chave, cfg, corpo=bytes(dados or b""),
                         ctype=ctype, timeout=timeout)
    # PUT é Classe A; o mapa de armazenados só muda no sucesso.
    _uso_registrar("a", chave,
                   len(dados or b"") if status in (200, 201) else "manter")
    return status in (200, 201)


def put_condicional(chave, dados, etag_esperado,
                    ctype="application/octet-stream", cfg=None,
                    getenv=None, timeout=_TEMPO_PUT):
    """PUT condicional CAS (item 7). Devolve (estado, etag_novo).

    etag_esperado: ETag cru da leitura -> If-Match (só grava se
    ninguém mexeu desde a leitura); None -> If-None-Match: *
    (só cria se a chave ainda não existe). estado: "ok" (200/201),
    "conflito" (SÓ 412: pré-condição falhou, base mudou — reler,
    rejuntar e tentar de novo), "falha_409" (409: conflito de
    estado do objeto — fail-closed, ZERO retry; quem chama NÃO
    relê nem repete, só 412 tem retry) ou "falha"
    (transporte/HTTP/sem config).
    Nunca levanta; sem config é "falha" (fail-closed, sem PUT)."""
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return "falha", None
    if etag_esperado:
        extra = {"If-Match": str(etag_esperado)}
    else:
        extra = {"If-None-Match": "*"}
    status, headers, _c = _req("PUT", chave, cfg,
                               corpo=bytes(dados or b""),
                               ctype=ctype, timeout=timeout,
                               headers_extra=extra)
    _uso_registrar("a", chave,
                   len(dados or b"") if status in (200, 201)
                   else "manter")
    if status in (200, 201):
        return "ok", _etag_de(headers)
    if status == 412:
        # Só 412 (If-Match/If-None-Match) é retryável: reler+rejuntar.
        return "conflito", None
    if status == 409:
        # 409 NÃO é pré-condição: fail-closed, zero retry (item 7,
        # SEM AVAL 16/12). Antes caía em "conflito" e o
        # gravar_cas_etag repetia o PUT em loop de tentativas.
        return "falha_409", None
    return "falha", None


def delete(chave, cfg=None, getenv=None, timeout=_TEMPO_DELETE):
    """True quando o objeto foi apagado (200/201/204) ou já não existia
    (404 — o espelho já está como deveria). Nunca levanta.
    memoria/licoes.json: False sem DELETE (item 7)."""
    if _bloqueado_fora_do_cas(chave):
        return False
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return False
    status, _h, _c = _req("DELETE", chave, cfg, timeout=timeout)
    # DELETE é Classe A; no sucesso (ou 404) a chave sai do mapa.
    _uso_registrar("a", chave,
                   None if status in (200, 201, 204, 404) else "manter")
    return status in (200, 201, 204, 404)


def listar(prefixo="", cfg=None, getenv=None, timeout=_TEMPO_LISTA):
    """([chaves], ok:bool). Lista paginada (ListObjectsV2, 1000/pág.,
    até 10 págs.). Falha de transporte ou HTTP != 200 -> ([], False)."""
    cfg = cfg if cfg is not None else config(getenv=getenv)
    if cfg is None:
        return [], False
    chaves = []
    token = None
    for _pagina in range(10):
        params = {"list-type": "2", "prefix": prefixo, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        url_base = "%s/%s" % (_endpoint(cfg),
                              urllib.parse.quote(cfg["bucket"], safe="-_.~"))
        status, _h, corpo = _req("GET", url_base, cfg, params=params,
                                 timeout=timeout, url_direta=True)
        _uso_registrar("a")  # cada página ListObjectsV2 é 1 op Classe A
        if status != 200 or not corpo:
            return [], False
        try:
            raiz = _ET.fromstring(corpo)
        except Exception:
            return [], False
        ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
        for el in raiz.findall(".//s:Contents/s:Key", ns) or raiz.findall(".//Key"):
            if el.text:
                chaves.append(el.text)
        truncado = (raiz.findtext(".//s:IsTruncated", namespaces=ns)
                    or raiz.findtext(".//IsTruncated"))
        if str(truncado or "").strip().lower() != "true":
            break
        token = (raiz.findtext(".//s:NextContinuationToken", namespaces=ns)
                 or raiz.findtext(".//NextContinuationToken"))
        if not token:
            break
    return chaves, True

# ---------------------------------------------------------------------------
# Alto nível (o que bot/app/monitor chamam). Nunca levantam.
# ---------------------------------------------------------------------------

def baixar(chave, getenv=None, log_fn=None, timeout=_TEMPO_GET):
    """Lê do R2. Devolve (estado, dados).

    estado: "ok" | "ausente" (404) | "erro" | "nao_configurado" |
    "teto" (guarda do free tier atingido — o R2 está configurado,
    mas parado até o virar do mês). "ok" -> dados são bytes.
    Qualquer outra coisa -> None. O chamador cai para o B2 em tudo
    que não for "ok" (inclusive "ausente": o R2 pode ainda não ter a
    chave e o B2 ter — o backfill/cura cobre).
    """
    if _bloqueado_por_teto(log_fn):
        return "teto", None
    cfg = config(getenv=getenv)
    if cfg is None:
        return "nao_configurado", None
    status, corpo, _etag = get(chave, cfg=cfg, timeout=timeout)
    if status == 200 and corpo is not None:
        _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
        return "ok", corpo
    if status == 404:
        return "ausente", None
    _log_uma_vez(log_fn, "falha_leitura",
                 "[R2] leitura falhou; usando B2")
    return "erro", None


def baixar_com_etag(chave, etag_conhecido=None, getenv=None, log_fn=None,
                    timeout=_TEMPO_GET, timeout_cofre=_TEMPO_GET_COFRE):
    """GET com gate de ETag (para o cofre). Devolve (estado, dados, etag).

    estado: "sem_mudanca" (HEAD bateu o ETag conhecido — nada a
    baixar) | "ok" | "ausente" | "erro" | "nao_configurado" | "teto"
    (guarda do free tier atingido). O ETag é comparado sem as aspas
    (B2 e R2 podem citar diferente); o ETag devolvido é o cru do
    header (o chamador guarda como antes).
    """
    if _bloqueado_por_teto(log_fn):
        return "teto", None, None
    cfg = config(getenv=getenv)
    if cfg is None:
        return "nao_configurado", None, None
    conhecido = (str(etag_conhecido or "").strip().strip('"') or None)
    status_head, etag_head = head(chave, cfg=cfg)
    if status_head == 404:
        return "ausente", None, None
    if status_head == 200 and conhecido and etag_head:
        if str(etag_head).strip().strip('"') == conhecido:
            _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
            return "sem_mudanca", None, etag_head
    if status_head != 200:
        # HEAD falhou (transporte ou 403/5xx): não tenta o GET — o
        # chamador cai para o B2, que decide sozinho.
        _log_uma_vez(log_fn, "falha_leitura",
                     "[R2] leitura falhou; usando B2")
        return "erro", None, None
    status, corpo, etag_get = get(chave, cfg=cfg, timeout=timeout_cofre)
    if status == 200 and corpo is not None:
        _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
        return "ok", corpo, etag_get or etag_head
    if status == 404:
        return "ausente", None, None
    _log_uma_vez(log_fn, "falha_leitura",
                 "[R2] leitura falhou; usando B2")
    return "erro", None, None


def espelhar_put(chave, dados, ctype="application/octet-stream", getenv=None,
                 log_fn=None, timeout=_TEMPO_PUT):
    """Espelha uma escrita no R2. True = gravado. Nunca levanta.

    Sem R2 configurado devolve False em silêncio (o B2 já recebeu a
    escrita — o espelho é opcional). Falha de rede/HTTP devolve False
    e loga 1x por processo (o B2 continua sendo a fonte da verdade).
    No teto do free tier devolve False (o R2 está parado).
    memoria/licoes.json: False sem PUT (item 7, só união+CAS).
    """
    if _bloqueado_fora_do_cas(chave, log_fn):
        return False
    if _bloqueado_por_teto(log_fn):
        return False
    cfg = config(getenv=getenv)
    if cfg is None:
        return False
    ok = put(chave, dados, ctype=ctype, cfg=cfg, timeout=timeout)
    if ok:
        _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
        return True
    _log_uma_vez(log_fn, "falha_escrita",
                 "[R2] espelho de escrita falhou; segue só B2")
    return False


def espelhar_put_condicional(chave, dados, etag_esperado,
                             ctype="application/octet-stream",
                             getenv=None, log_fn=None,
                             timeout=_TEMPO_PUT):
    """put_condicional com teto/config. (estado, etag_novo).

    Sem R2 configurado ou no teto: ("falha", None) — fail-closed
    (item 7: sem R2 NÃO grava cego nem finge espelho)."""
    if _bloqueado_por_teto(log_fn):
        return "falha", None
    cfg = config(getenv=getenv)
    if cfg is None:
        return "falha", None
    estado, etag = put_condicional(chave, dados, etag_esperado,
                                   ctype=ctype, cfg=cfg,
                                   timeout=timeout)
    if estado == "ok":
        _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
    elif estado in ("falha", "falha_409"):
        _log_uma_vez(log_fn, "falha_escrita",
                     "[R2] espelho condicional falhou (%s); "
                     "fail-closed, sem retry" % estado)
    return estado, etag


def espelhar_delete(chave, getenv=None, log_fn=None, timeout=_TEMPO_DELETE):
    """Espelha uma exclusão no R2. True = apagado (ou já ausente).
    Nunca levanta. Sem R2 configurado devolve False em silêncio. No
    teto do free tier devolve False. memoria/licoes.json: False
    sem DELETE (item 7)."""
    if _bloqueado_fora_do_cas(chave, log_fn):
        return False
    if _bloqueado_por_teto(log_fn):
        return False
    cfg = config(getenv=getenv)
    if cfg is None:
        return False
    ok = delete(chave, cfg=cfg, timeout=timeout)
    if ok:
        _log_uma_vez(log_fn, "ativo", "[R2] espelho ativo")
        return True
    _log_uma_vez(log_fn, "falha_escrita",
                 "[R2] espelho de escrita falhou; segue só B2")
    return False


# ---------------------------------------------------------------------------
# Backfill B2 -> R2 (popular o R2 uma vez).
# ---------------------------------------------------------------------------

_CHAVES_CRITICAS_FALLBACK = [
    "banco/zeus_chat.db",
    "memoria/estado_trade.json",
    "memoria/historico_trades.json",
    "memoria/estudos_mercado.json",
    "memoria/fatos.json",
    "memoria/perfil.json",
    "memoria/pendentes.json",
    "memoria/licoes_trades.json",
    "memoria/regras_aprendidas.json",
    "memoria/posicoes_abertas.json",
    "memoria/lote_atual.json",
    "memoria/alertas.json",
    "memoria/lembretes.json",
    "memoria/gastos.json",
    "memoria/google_token.json",
]

_PREFIXOS_BACKFILL = [
    "estudo_trade/",
    "cofre/",
    "dados/binance/",
    "binance/",
    "candles/",
    "dados/bcb/",
    "autonomia/trader/",
    "memoria/",
]


def _backfill_marcador_caminho():
    try:
        base = os.path.dirname(os.path.abspath(__file__))
        caminho = os.path.join(base, ".r2_backfill.json")
        return caminho
    except Exception:
        pass
    try:
        import tempfile as _tf
        return os.path.join(_tf.gettempdir(), "zeus_r2_backfill.json")
    except Exception:
        return None


def _backfill_marcador_ler():
    try:
        caminho = _backfill_marcador_caminho()
        if not caminho or not os.path.exists(caminho):
            return None
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) and dados.get("ts") else None
    except Exception:
        return None


def _backfill_marcador_salvar(resumo):
    try:
        caminho = _backfill_marcador_caminho()
        if not caminho:
            return
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(resumo, f)
        os.replace(tmp, caminho)
    except Exception:
        pass


def _nome_arquivo_listado(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for k in ("fileName", "Key", "key", "nome"):
            if item.get(k):
                return str(item[k])
    return ""


def backfill(listar_b2, baixar_b2, chaves=None, prefixos=None, getenv=None,
             log_fn=None, forcar=False):
    """Copia B2 -> R2 as chaves que o R2 ainda não tem. Nunca levanta.

    ``listar_b2(prefixo)`` -> lista de nomes (str ou dict com fileName/
    Key); ``baixar_b2(chave)`` -> bytes|dict|None (None = ausente/erro
    no B2 — pula sem falhar). ``chaves``: lista explícita (padrão: as
    chaves exatas da allowlist de ``zeus_b2_regra``; sem o módulo, a
    lista crítica embutida). ``prefixos``: prefixos a enumerar no B2
    (padrão: estudo_trade/, cofre/, dados/binance/, ...).

    Devolve {"status", "copiadas", "ja_existiam", "falhas", "puladas",
    "total"}. status: "ok" | "ja_feito" (marcador existe e forcar=False)
    | "nao_configurado" | "vazio" (o B2 não tinha nenhuma chave
    candidata — NADA é marcado como feito) | "teto" (guarda do free
    tier atingido — nada é copiado). Guarda o marcador local ao fim
    de um "ok". Se o B2 estiver ilegível (ex.: 403
    download_cap_exceeded), as chaves caem em "puladas" e o backfill
    NÃO marca como feito — a próxima chamada tenta de novo. Se o
    teto for atingido no meio da cópia, o resto cai em "puladas" e
    também não marca. O PUT do backfill usa timeout de 30 s (pode
    copiar o cofre de até 50 MB).
    """
    resumo = {"status": "ok", "copiadas": 0, "ja_existiam": 0,
              "falhas": 0, "puladas": 0, "total": 0}
    cfg = config(getenv=getenv)
    if cfg is None:
        resumo["status"] = "nao_configurado"
        return resumo
    if _bloqueado_por_teto(log_fn):
        resumo["status"] = "teto"
        return resumo
    if not forcar:
        marcador = _backfill_marcador_ler()
        if marcador:
            resumo.update({k: marcador.get(k, resumo[k])
                           for k in ("copiadas", "ja_existiam", "falhas", "puladas", "total")})
            resumo["status"] = "ja_feito"
            return resumo
    candidatas = set()
    if chaves is None:
        try:
            from zeus_b2_regra import ALLOWLIST_EXATA as _ALLOW
            chaves = list(_ALLOW.keys())
        except Exception:
            chaves = list(_CHAVES_CRITICAS_FALLBACK)
    for c in (chaves or []):
        if c:
            candidatas.add(str(c))
    for prefixo in (prefixos if prefixos is not None else _PREFIXOS_BACKFILL):
        try:
            itens = listar_b2(prefixo) or []
        except Exception:
            continue
        for item in itens:
            nome = _nome_arquivo_listado(item)
            if nome:
                candidatas.add(nome)
    if CHAVE_CAS_OBRIGATORIO in candidatas:
        # Backfill e copia cega B2->R2: licoes reconciliam pela
        # uniao+CAS, nunca por aqui (item 7).
        candidatas.discard(CHAVE_CAS_OBRIGATORIO)
        _log_msg(log_fn, "[R2] backfill: %s fora (item 7: so "
                 "uniao+CAS)" % CHAVE_CAS_OBRIGATORIO)
    resumo["total"] = len(candidatas)
    if resumo["total"] == 0:
        # N3 (correção): total 0 NÃO é "ok" — o B2 não tinha nada para
        # copiar (provavelmente ilegível na hora). Não marca como
        # feito; a próxima execução tenta de novo.
        resumo["status"] = "vazio"
        _log_msg(log_fn, "[R2] backfill: vazio (nenhuma chave candidata)")
        return resumo
    candidatas_ordenadas = sorted(candidatas)
    _teto_no_meio = False
    for _i, chave in enumerate(candidatas_ordenadas):
        if _bloqueado_por_teto(log_fn):
            # Teto batido no meio da cópia: o resto fica para a
            # próxima execução (puladas; o marcador NÃO é gravado).
            resumo["puladas"] += len(candidatas_ordenadas) - _i
            _teto_no_meio = True
            break
        try:
            status_head, _etag = head(chave, cfg=cfg)
        except Exception:
            status_head = None
        if status_head == 200:
            resumo["ja_existiam"] += 1
            continue
        try:
            dados = baixar_b2(chave)
        except Exception:
            dados = None
        if dados is None:
            resumo["puladas"] += 1
            continue
        if isinstance(dados, (dict, list)):
            try:
                dados = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            except Exception:
                resumo["puladas"] += 1
                continue
        ctype = ("application/json" if str(chave).endswith(".json")
                 else "application/octet-stream")
        if espelhar_put(chave, dados, ctype=ctype, getenv=getenv,
                        log_fn=log_fn, timeout=_TEMPO_PUT_COFRE):
            resumo["copiadas"] += 1
        else:
            resumo["falhas"] += 1
    if _teto_no_meio:
        resumo["status"] = "teto"
    if resumo["falhas"] == 0 and resumo["puladas"] == 0:
        marcador = dict(resumo)
        marcador["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _backfill_marcador_salvar(marcador)
    _log_msg(log_fn, "[R2] backfill: %(copiadas)d copiadas, "
             "%(ja_existiam)d já existiam, %(falhas)d falhas, "
             "%(puladas)d puladas (total %(total)d)" % resumo)
    return resumo


def reconciliar_chave(chave, ler_b2, escrever_b2, getenv=None, log_fn=None):
    """Reconcilia UMA chave entre R2 e B2 por frescor (manutencao).

    ``ler_b2(chave)`` -> (estado, dados) com estado "ok"|"ausente"|
    "erro" (bot: ``_b2_ler_somente``); ``escrever_b2(chave, dados)``
    -> bool. Devolve {"acao": ..., "chave": chave} com acao:
    "iguais" | "mesclado" | "r2_para_b2" | "b2_para_r2" |
    "sem_dados" | "falha". Nunca levanta. O lado defasado e curado
    (escrito) com a copia fundida; quando so um lado tem a chave, o
    outro recebe a copia. Nunca apaga: sem os dois lados, nada muda.
    A escrita no B2 (bot: b2_salvar) espelha p/ o R2, entao o
    "mesclado" sincroniza os dois lados numa so chamada.
    memoria/licoes.json: {"acao": "bloqueado_cas"} sem ler nem
    escrever — frescor escolheria uma lista inteira e apagaria
    o registro do outro lado; licoes so pela uniao+CAS (item 7)."""
    if _bloqueado_fora_do_cas(chave, log_fn):
        return {"acao": "bloqueado_cas", "chave": chave}
    try:
        try:
            estado_r2, bruto_r2 = baixar(chave, getenv=getenv, log_fn=log_fn)
        except Exception:
            estado_r2, bruto_r2 = "erro", None
        obj_r2 = None
        if estado_r2 == "ok" and bruto_r2:
            try:
                obj_r2 = json.loads(bruto_r2.decode("utf-8"))
            except Exception:
                estado_r2, obj_r2 = "erro", None
        try:
            estado_b2, obj_b2 = ler_b2(chave)
        except Exception:
            estado_b2, obj_b2 = "erro", None
        if estado_r2 == "ok" and estado_b2 == "ok":
            if obj_r2 == obj_b2:
                return {"acao": "iguais", "chave": chave}
            fundido, _info = mesclar_dicts(obj_r2, obj_b2)
            ok_b2 = True
            if fundido != obj_b2:
                try:
                    ok_b2 = bool(escrever_b2(chave, fundido))
                except Exception:
                    ok_b2 = False
            ok_r2 = True
            if fundido != obj_r2:
                try:
                    ok_r2 = bool(espelhar_put(
                        chave,
                        json.dumps(fundido, ensure_ascii=False).encode("utf-8"),
                        "application/json", getenv=getenv, log_fn=log_fn))
                except Exception:
                    ok_r2 = False
            if ok_b2 and ok_r2:
                return {"acao": "mesclado", "chave": chave}
            return {"acao": "falha", "chave": chave}
        if estado_r2 == "ok":
            if estado_b2 == "ausente":
                try:
                    ok = bool(escrever_b2(chave, obj_r2))
                except Exception:
                    ok = False
                return {"acao": "r2_para_b2" if ok else "falha", "chave": chave}
            return {"acao": "falha", "chave": chave}
        if estado_b2 == "ok":
            if estado_r2 == "ausente":
                try:
                    ok = bool(espelhar_put(
                        chave,
                        json.dumps(obj_b2, ensure_ascii=False).encode("utf-8"),
                        "application/json", getenv=getenv, log_fn=log_fn))
                except Exception:
                    ok = False
                return {"acao": "b2_para_r2" if ok else "falha", "chave": chave}
            return {"acao": "falha", "chave": chave}
        return {"acao": "sem_dados", "chave": chave}
    except Exception:
        return {"acao": "falha", "chave": chave}
