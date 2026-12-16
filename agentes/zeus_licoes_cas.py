# -*- coding: utf-8 -*-
"""CAS atômico das lições no R2 (item 7).

Autoridade única do arquivo memoria/licoes.json. Toda escrita passa por
PUT condicional (If-Match / If-None-Match: *) com ETag lido no mesmo
fluxo. Conflito (412) dispara rereitura e retry; erro ambíguo falha
fechado (sem merge não atômico). Sem R2 configurado não se finge CAS.

Apenas o R2 é autoridade. O B2 recebe cópia do snapshot confirmado.
"""

import json


CHAVE_LICOES = "memoria/licoes.json"
MAX_TENTATIVAS = 5


class CASConflito(RuntimeError):
    """Outra escrita concorrente venceu o PUT condicional."""


class CASErro(RuntimeError):
    """Erro de leitura, configuração ou transporte no CAS."""


def espelho_suporta_cas(espelho):
    if espelho is None:
        return False
    return (hasattr(espelho, "put_condicional")
            and hasattr(espelho, "get")
            and hasattr(espelho, "configurado"))


def importar_espelho():
    try:
        from agentes import zeus_r2_espelho as esp
        return esp
    except Exception:
        pass
    try:
        import zeus_r2_espelho as esp  # type: ignore
        return esp
    except Exception:
        return None


def _etag_valido(etag):
    return (isinstance(etag, str) and len(etag) >= 3
            and etag[0] == '"' and etag[-1] == '"' and not etag.startswith("W/"))


def _decodificar_estrito(bruto):
    if bruto is None:
        return []
    if isinstance(bruto, str):
        bruto = bruto.encode("utf-8")
    if not isinstance(bruto, (bytes, bytearray)):
        raise ValueError("corpo de licoes nao e bytes/texto")
    texto = bytes(bruto).decode("utf-8")
    if not texto.strip():
        raise ValueError("corpo de licoes vazio")
    obj = json.loads(texto)
    if not isinstance(obj, list):
        raise ValueError("licoes nao e lista")
    return obj


def _ler_versao(esp, chave, cfg):
    status, corpo, etag = esp.get(chave, cfg=cfg)
    if status == 404:
        return None, None
    if status != 200 or corpo is None:
        raise CASErro("leitura R2 falhou (status=%s)" % status)
    if not _etag_valido(etag):
        raise CASErro("R2 sem ETag valido para CAS")
    return (bytes(corpo) if isinstance(corpo, str) else bytes(corpo),
            str(etag))


def _gravar_versao(esp, chave, cfg, corpo, etag):
    status = esp.put_condicional(chave, corpo, etag_esperado=etag, cfg=cfg)
    if status == 412:
        raise CASConflito()
    if status not in (200, 201):
        raise CASErro("PUT condicional R2 falhou (status=%s)" % status)


def atualizar_lista(transformar, chave=CHAVE_LICOES, getenv=None,
                    log_fn=None, espelho=None, max_tentativas=MAX_TENTATIVAS):
    """Aplica ``transformar(lista_atual) -> nova_lista`` com CAS atômico.

    Devolve a nova lista confirmada no R2 (bytes payload em ``[1]``).
    Levanta CASErro/CASConflito em falha. Sem R2 configurado -> CASErro.
    """
    esp = espelho if espelho is not None else importar_espelho()
    if not espelho_suporta_cas(esp):
        raise CASErro("R2 sem suporte a CAS")
    if not callable(getattr(esp, "configurado", None)) or not esp.configurado(getenv=getenv):
        raise CASErro("R2 nao configurado")
    cfg = esp.config(getenv=getenv) if hasattr(esp, "config") else None
    if cfg is None:
        raise CASErro("R2 nao configurado")
    # teto de classe A
    try:
        resumo = esp.uso_resumo() if hasattr(esp, "uso_resumo") else None
        if isinstance(resumo, dict) and resumo.get("teto_atingido"):
            raise CASErro("teto de escrita R2 atingido")
    except CASErro:
        raise
    except Exception:
        try:
            esp._bloqueado_por_teto(log_fn)
        except Exception:
            pass
    for tentativa in range(1, max_tentativas + 1):
        corpo, etag = _ler_versao(esp, chave, cfg)
        try:
            atual = _decodificar_estrito(corpo)
        except Exception as exc:
            raise CASErro("licoes.json invalido no R2: %s" % exc)
        nova = transformar([dict(x) if isinstance(x, dict) else x
                            for x in (atual or [])])
        if not isinstance(nova, list):
            raise CASErro("transformar nao devolveu lista")
        payload = json.dumps(nova, ensure_ascii=False, indent=1).encode("utf-8")
        try:
            _gravar_versao(esp, chave, cfg, payload, etag)
            return nova, payload
        except CASConflito:
            if tentativa >= max_tentativas:
                raise
            continue
    raise CASErro("conflito CAS apos %d tentativas" % max_tentativas)

# alias legado
_importar_espelho = importar_espelho
