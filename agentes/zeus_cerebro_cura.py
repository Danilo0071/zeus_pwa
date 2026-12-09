# -*- coding: utf-8 -*-
"""zeus_cerebro_cura -- auto-heal com rollback (nivel de deploy).

Modulo puro (so stdlib, sem rede, sem importar app/bot/repo).

O que existe na base d6ee750 (GAP-ANALYSIS §4a): rollback SO no
nivel da branch de evolucao (``orquestrador_evolucao._rollback``,
:1884) e registro de erro SO do monitor
(``memoria/monitor_erro.json``, ultimo erro apenas). Nada observa a
saude do deploy apos uma mudanca aprovada, nada registra "nova
versao falhou" num log dedicado, nada oferece rollback da versao em
producao para a ultima estavel conhecida.

O que este modulo faz
----------------------
1. LOG DE FALHAS (``memoria/cerebro_falhas.json``): anel dos ultimos
   50 erros pos-mudanca ``{ts, modulo, erro, versao}``.
2. VERSAO ESTAVEL (``memoria/cerebro_versoes.json``): ultima versao
   estavel conhecida por modulo ``{modulo, sha, ts}``.
3. HEALTH-CHECK (``verificar_saude``): ponto de entrada que o
   monitor/bot pode chamar com checagens injetadas; nunca levanta.
4. DECISAO DE ROLLBACK (``avaliar_rollback``): recomenda rollback
   quando ha falhas recentes demais (>= limiar na janela) E existe
   versao estavel conhecida.
5. RESTAURACAO LOCAL (``executar_restauracao_local``): reaplica o
   conteudo de backup via funcao injetada (o mesmo padrao do
   ``_rollback`` do orquestrador, sem git). O rollback via git /
   redeploy continua passando pelo GATE (proposta tipo
   "cerebro/rollback" + CONFIRMAR) -- ver ``plano_rollback`` e o
   patch de integracao. Este modulo NUNCA commita nem reinicia nada
   sozinho: ele registra, avalia e propoe; a execucao destrutiva
   passa pelo gate ou por backup local em processo.

Persistencia (REGRA B2, §5.2 do GAP-ANALYSIS):
- ``memoria/cerebro_falhas.json``: 256 KB, intervalo minimo 60 s
  entre escritas, ultimos 50 erros (anel, sobrescrito).
- ``memoria/cerebro_versoes.json``: 64 KB, so quando muda, so a
  ultima versao por modulo.
- TTL de leitura 300 s, cache em processo. Escritas PUT (Classe A),
  so quando o conteudo mudou. O intervalo de 60 s das falhas e
  aplicado pelo portao ``pode_gravar`` na integracao (aqui o
  ``b2_put`` injetado ja passa por ele); este modulo nao reinventa
  o portao.
"""

import json
import time
from datetime import datetime, timedelta

__all__ = [
    "CHAVE_FALHAS",
    "CHAVE_VERSOES",
    "MAX_FALHAS",
    "MAX_BYTES_FALHAS",
    "MAX_BYTES_VERSOES",
    "TTL_CURA_SEG",
    "INTERVALO_MIN_FALHAS_SEG",
    "registrar_falha",
    "listar_falhas",
    "registrar_versao_estavel",
    "versao_estavel",
    "listar_versoes",
    "verificar_saude",
    "avaliar_rollback",
    "plano_rollback",
    "executar_restauracao_local",
    "resumo_falhas",
]

CHAVE_FALHAS = "memoria/cerebro_falhas.json"
CHAVE_VERSOES = "memoria/cerebro_versoes.json"
MAX_FALHAS = 50
MAX_BYTES_FALHAS = 256 * 1024
MAX_BYTES_VERSOES = 64 * 1024
TTL_CURA_SEG = 300
INTERVALO_MIN_FALHAS_SEG = 60


def _agora_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S-03:00", time.localtime())


def _decodificar(raw, padrao):
    if raw is None:
        return json.loads(json.dumps(padrao))
    if isinstance(raw, dict):
        dados = raw
    else:
        try:
            if isinstance(raw, (bytes, bytearray)):
                raw = bytes(raw).decode("utf-8", "replace")
            dados = json.loads(raw)
        except Exception:
            return json.loads(json.dumps(padrao))
    return dados if isinstance(dados, dict) else json.loads(json.dumps(padrao))


def _carregar(b2_get, chave, padrao):
    if not callable(b2_get):
        return json.loads(json.dumps(padrao))
    try:
        return _decodificar(b2_get(chave), padrao)
    except Exception:
        return json.loads(json.dumps(padrao))


def _salvar(b2_put, chave, dados, teto):
    if not callable(b2_put):
        return False, "b2_put nao injetado"
    try:
        bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except Exception as exc:
        return False, "nao serializavel: %s" % exc
    if len(bruto) > teto:
        return False, "%s acima do teto (%d bytes)" % (chave, len(bruto))
    try:
        b2_put(chave, bruto)
    except Exception as exc:
        return False, "b2_put falhou: %s" % exc
    return True, ""


# ---------------------------------------------------------------------------
# 1. Log de falhas (anel, ultimos 50)
# ---------------------------------------------------------------------------

def registrar_falha(b2_get, b2_put, modulo, erro, versao=None, ts=None):
    """Registra uma falha pos-mudanca. Devolve (ok, erro).

    Mantem so os ultimos 50 (anel). O ``erro`` e cortado em 500
    chars. Nunca levanta.
    """
    dados = _carregar(b2_get, CHAVE_FALHAS, {"versao": 1, "falhas": []})
    falhas = list(dados.get("falhas") or [])
    falhas.append({
        "ts": ts or _agora_iso(),
        "modulo": str(modulo or "?"),
        "erro": str(erro or "")[:500],
        "versao": str(versao or "") or None,
    })
    dados["falhas"] = falhas[-MAX_FALHAS:]
    return _salvar(b2_put, CHAVE_FALHAS, dados, MAX_BYTES_FALHAS)


def listar_falhas(b2_get, modulo=None, limite=MAX_FALHAS):
    """Falhas registradas (mais recentes por ultimo). Nunca levanta."""
    dados = _carregar(b2_get, CHAVE_FALHAS, {"versao": 1, "falhas": []})
    falhas = list(dados.get("falhas") or [])
    if modulo:
        falhas = [f for f in falhas if f.get("modulo") == modulo]
    return falhas[-limite:]


# ---------------------------------------------------------------------------
# 2. Versao estavel por modulo
# ---------------------------------------------------------------------------

def registrar_versao_estavel(b2_get, b2_put, modulo, sha, ts=None):
    """Marca ``sha`` como a ultima versao estavel de ``modulo``.

    Chamar apos cada mudanca aplicada E validada (deploy saudavel).
    Devolve (ok, erro). Nunca levanta.
    """
    if not modulo or not sha:
        return False, "modulo/sha vazios"
    dados = _carregar(b2_get, CHAVE_VERSOES, {"versao": 1, "modulos": {}})
    modulos = dados.get("modulos") or {}
    modulos[str(modulo)] = {"sha": str(sha), "ts": ts or _agora_iso()}
    dados["modulos"] = modulos
    return _salvar(b2_put, CHAVE_VERSOES, dados, MAX_BYTES_VERSOES)


def versao_estavel(b2_get, modulo):
    """SHA da ultima versao estavel de ``modulo``, ou None."""
    dados = _carregar(b2_get, CHAVE_VERSOES, {"versao": 1, "modulos": {}})
    entrada = (dados.get("modulos") or {}).get(str(modulo))
    if isinstance(entrada, dict):
        return entrada.get("sha")
    return None


def listar_versoes(b2_get):
    """Dict {modulo: {sha, ts}} das versoes estaveis conhecidas."""
    dados = _carregar(b2_get, CHAVE_VERSOES, {"versao": 1, "modulos": {}})
    modulos = dados.get("modulos") or {}
    return {k: v for k, v in modulos.items() if isinstance(v, dict)}


# ---------------------------------------------------------------------------
# 3. Health-check (ponto de entrada do monitor/bot)
# ---------------------------------------------------------------------------

def verificar_saude(checagens):
    """Roda checagens de saude injetadas. Nunca levanta.

    ``checagens``: dict ``nome -> callable()``. Cada callable
    devolve True (ok), False (falha) ou (bool, detalhe). Devolve::

        {"ok": bool, "ts": iso,
         "modulos": {nome: {"ok": bool, "erro": str|None}}}
    """
    ts = _agora_iso()
    modulos = {}
    ok_geral = True
    for nome, fn in (checagens or {}).items():
        try:
            res = fn()
        except Exception as exc:
            res = (False, "excecao na checagem: %s" % str(exc)[:200])
        if isinstance(res, tuple):
            ok, detalhe = bool(res[0]), (res[1] if len(res) > 1 else None)
        else:
            ok, detalhe = bool(res), None
        modulos[str(nome)] = {"ok": ok,
                              "erro": (None if ok else str(detalhe or "falha"))}
        if not ok:
            ok_geral = False
    return {"ok": ok_geral, "ts": ts, "modulos": modulos}


# ---------------------------------------------------------------------------
# 4/5. Decisao e plano de rollback
# ---------------------------------------------------------------------------

def _parse_ts(ts):
    try:
        return datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S")
    except Exception:
        return None


def avaliar_rollback(b2_get, modulo, janela_seg=3600, limiar=3, agora=None):
    """Recomenda rollback? Devolve dict com a decisao e o motivo.

    Recomenda quando: falhas do modulo na janela >= limiar E existe
    versao estavel conhecida. Sem versao estavel, nao ha para onde
    voltar: recomenda False com motivo explicito (nunca rollback
    para o vazio).
    """
    agora_dt = agora or datetime.now()
    falhas = listar_falhas(b2_get, modulo=modulo)
    recentes = []
    for f in falhas:
        dt = _parse_ts(f.get("ts"))
        if dt is not None and (agora_dt - dt) <= timedelta(seconds=janela_seg):
            recentes.append(f)
    estavel = versao_estavel(b2_get, modulo)
    if len(recentes) >= limiar and estavel:
        return {"recomendar": True,
                "falhas_recentes": len(recentes),
                "versao_estavel": estavel,
                "motivo": ("%d falhas de %s nos ultimos %d s; versao "
                           "estavel conhecida: %s"
                           % (len(recentes), modulo, janela_seg, estavel))}
    if len(recentes) >= limiar and not estavel:
        return {"recomendar": False,
                "falhas_recentes": len(recentes),
                "versao_estavel": None,
                "motivo": ("%d falhas recentes, mas sem versao estavel "
                           "conhecida para %s -- nada a restaurar"
                           % (len(recentes), modulo))}
    return {"recomendar": False,
            "falhas_recentes": len(recentes),
            "versao_estavel": estavel,
            "motivo": ("%d falhas recentes (limiar %d); sem rollback"
                       % (len(recentes), limiar))}


def plano_rollback(modulo, sha_estavel, motivo="", arquivos=None):
    """Plano de rollback pronto para o gate (tipo cerebro/rollback).

    O plano NAO executa nada: ele e a proposta que o patch de
    integracao envia ao Telegram (CONFIRMAR/CANCELAR). ``arquivos``
    e a lista ``[{"path", "conteudo"}]`` do conteudo estavel, quando
    disponivel (restauracao local); sem ela, o rollback e via git
    (redeploy do sha estavel).
    """
    return {
        "tipo": "cerebro/rollback",
        "modulo": str(modulo),
        "sha_alvo": str(sha_estavel or ""),
        "motivo": str(motivo or ""),
        "arquivos": list(arquivos or []),
        "criado_em": _agora_iso(),
    }


def executar_restauracao_local(arquivos_backup, aplicar_fn):
    """Reaplica conteudo de backup via funcao injetada.

    ``arquivos_backup``: lista de ``{"path", "conteudo"}``.
    ``aplicar_fn(path, conteudo)``: devolve True ou levanta.
    Devolve ``{"ok", "restaurados": [paths], "falhas": {path: erro}}``.
    Nunca levanta. E a restauracao em processo (mesmo padrao do
    ``_rollback`` do orquestrador, sem git): o chamador decide
    quando usa-la (ex.: apos CONFIRMAR do plano de rollback).
    """
    restaurados = []
    falhas = {}
    for arq in arquivos_backup or []:
        if not isinstance(arq, dict) or not arq.get("path"):
            continue
        try:
            aplicar_fn(str(arq["path"]), arq.get("conteudo") or "")
            restaurados.append(str(arq["path"]))
        except Exception as exc:
            falhas[str(arq["path"])] = str(exc)[:200]
    return {"ok": not falhas, "restaurados": restaurados, "falhas": falhas}


def resumo_falhas(b2_get, limite=5):
    """Texto curto das falhas mais recentes (para o monitor)."""
    falhas = listar_falhas(b2_get, limite=limite)
    if not falhas:
        return "Sem falhas registradas no cerebro."
    linhas = ["⚠️ Falhas recentes do cerebro (%d):" % len(falhas)]
    for f in falhas:
        linhas.append("• [%s] %s: %s" % (
            f.get("ts") or "?", f.get("modulo") or "?",
            (f.get("erro") or "")[:160]))
    return "\n".join(linhas)
