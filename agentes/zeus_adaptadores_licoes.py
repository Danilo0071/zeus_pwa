# -*- coding: utf-8 -*-
"""Adaptadores REAIS R2/B2 para a prova de persistência das lições.

Substitui os adaptadores dummy (NotImplementedError) do PR #239.
Nenhum segredo novo: o R2 usa agentes/zeus_r2_espelho.py (credenciais
já existentes no ambiente/secrets, lidas por ele) e o B2 usa as
funções já existentes do bot (b2_baixar/b2_salvar/b2_listar, injetadas
por quem chama — este módulo não importa o bot, sem ciclo).

Contratos (os de agentes/zeus_licoes.py):
  b2_get(chave) -> bytes | None (ausente PROVADO) | levanta
                   RuntimeError (falha real, fail-closed)
  b2_put(chave, dados_bytes) -> grava ou levanta RuntimeError
  r2_get(chave) -> bytes | None (ausente) | levanta RuntimeError
  r2_put(chave, dados_bytes) -> grava ou levanta RuntimeError

Fail-closed: ausência só é afirmada com evidência (mesma regra do
_tg_fontes_b2_get do bot); espelho R2 configurado que falha na
escrita levanta — registrar_licao_com_prova devolve ok=False, nunca
"aprendi" sem prova. R2 não configurado -> adaptadores r2 são None e
a prova é só B2 (fonte_releitura="b2"), sem fingir espelho.
"""

import json

try:
    from agentes import zeus_r2_espelho as _espelho_padrao
except Exception:  # execução direta dentro de agentes/
    import zeus_r2_espelho as _espelho_padrao  # type: ignore

try:
    from agentes.zeus_licoes import (registrar_licao_com_prova,
                                    buscar_licao_por_id, _CAMPOS_LICAO)
except Exception:
    from zeus_licoes import (registrar_licao_com_prova,
                            buscar_licao_por_id, _CAMPOS_LICAO)  # type: ignore

try:
    import zeus_licoes as _zl_mod
except Exception:  # pragma: no cover
    try:
        from agentes import zeus_licoes as _zl_mod
    except Exception:  # pragma: no cover
        _zl_mod = None


def criar_b2_get(b2_baixar, b2_listar=None):
    """b2_get estrito sobre b2_baixar/b2_listar existentes do bot."""
    def b2_get(chave):
        dados = b2_baixar(chave)
        if dados is not None:
            if isinstance(dados, (bytes, bytearray)):
                return bytes(dados)
            return json.dumps(dados, ensure_ascii=False).encode("utf-8")
        if b2_listar is None:
            raise RuntimeError("nao consegui verificar se %s existe" % chave)
        try:
            arquivos = b2_listar("memoria/")
        except Exception as exc:
            raise RuntimeError("nao consegui listar o cofre: %s" % exc)
        if any((a or {}).get("fileName") == chave for a in (arquivos or [])):
            raise RuntimeError("nao consegui baixar %s" % chave)
        if arquivos:
            return None  # ausente provado
        try:
            raiz = b2_listar("")
        except Exception as exc:
            raise RuntimeError("nao consegui listar o cofre: %s" % exc)
        if raiz:
            return None  # ausente provado
        raise RuntimeError("nao consegui verificar se %s existe" % chave)
    return b2_get


def criar_b2_put(b2_salvar):
    """b2_put sobre b2_salvar existente; False vira erro (fail-closed)."""
    def b2_put(chave, dados):
        try:
            obj = json.loads(bytes(dados).decode("utf-8"))
        except Exception as exc:
            raise RuntimeError("dado invalido para gravar: %s" % exc)
        if not b2_salvar(chave, obj):
            raise RuntimeError("nao consegui gravar %s no cofre" % chave)
    return b2_put


def criar_r2_get(espelho=None, getenv=None):
    esp = espelho or _espelho_padrao
    def r2_get(chave):
        estado, dados = esp.baixar(chave, getenv=getenv)
        if estado == "ok":
            return dados
        if estado == "ausente":
            return None
        raise RuntimeError("leitura R2 falhou (%s)" % estado)
    return r2_get


def criar_r2_put(espelho=None, getenv=None):
    esp = espelho or _espelho_padrao
    def r2_put(chave, dados):
        if not esp.espelhar_put(chave, bytes(dados),
                                ctype="application/json", getenv=getenv):
            raise RuntimeError("espelho R2 nao gravou %s" % chave)
    return r2_put


def criar_adaptadores(b2_baixar, b2_salvar, b2_listar=None,
                      espelho=None, getenv=None):
    """Dict pronto p/ registrar_licao_com_prova(**adaptadores, ...).

    R2 só entra se já configurado no ambiente (sem segredo novo);
    não configurado -> r2_get/r2_put None (prova só B2, honesta).
    """
    esp = espelho or _espelho_padrao
    adaptadores = {
        "b2_get": criar_b2_get(b2_baixar, b2_listar),
        "b2_put": criar_b2_put(b2_salvar),
        "r2_get": None,
        "r2_put": None,
    }
    try:
        r2_ok = bool(esp.configurado(getenv=getenv))
    except Exception:
        r2_ok = False
    if r2_ok:
        adaptadores["r2_get"] = criar_r2_get(esp, getenv=getenv)
        adaptadores["r2_put"] = criar_r2_put(esp, getenv=getenv)
    return adaptadores


def registrar_licao_real(b2_baixar, b2_salvar, problema, causa_raiz,
                         solucao_aplicada, regra_preventiva,
                         b2_listar=None, espelho=None, getenv=None,
                         origem="", resultado="aplicada"):
    """Registra com prova usando adaptadores reais. Devolve a prova."""
    adaptadores = criar_adaptadores(b2_baixar, b2_salvar, b2_listar,
                                    espelho=espelho, getenv=getenv)
    esp = espelho or _espelho_padrao
    # Item 7: quando o R2 está configurado e suporta CAS, usa o
    # caminho atômico (R2 autoridade única). Caso contrário, mantém
    # o caminho legado (B2 + espelho incondicional).
    _cas = None
    try:
        try:
            from agentes import zeus_licoes_cas as _cas
        except Exception:
            import zeus_licoes_cas as _cas  # type: ignore
    except Exception:
        _cas = None
    if (adaptadores["r2_get"] is not None and _cas is not None
            and _cas.espelho_suporta_cas(esp)):
        _cas_fn = getattr(_zl_mod, "registrar_licao_cas", None) if _zl_mod else None
        if _cas_fn is None:
            _cas_fn = None
        if _cas_fn is None:
            try:
                from agentes.zeus_licoes import registrar_licao_cas as _cas_fn
            except Exception:
                try:
                    from zeus_licoes import registrar_licao_cas as _cas_fn  # type: ignore
                except Exception:
                    _cas_fn = None
        licao = None
        if _cas_fn is not None:
            licao = _cas_fn(
                problema, causa_raiz, solucao_aplicada, regra_preventiva,
                origem=origem, resultado=resultado, getenv=getenv,
                espelho=esp, b2_salvar=b2_salvar)
        if not isinstance(licao, dict):
            return {"ok": False, "licao": None,
                    "fonte_releitura": None,
                    "erro": "CAS R2 recusou ou falhou"}
        relida, fonte = buscar_licao_por_id(
            licao["id"], r2_get=adaptadores["r2_get"],
            b2_get=adaptadores["b2_get"])
        if relida is None:
            return {"ok": False, "licao": licao,
                    "fonte_releitura": None,
                    "erro": "releitura nao achou o id %s" % licao["id"]}
        divergentes = [c for c in _CAMPOS_LICAO
                       if relida.get(c) != licao.get(c)]
        if divergentes:
            return {"ok": False, "licao": licao,
                    "fonte_releitura": None,
                    "erro": "releitura divergiu nos campos: %s"
                            % ", ".join(divergentes)}
        return {"ok": True, "licao": licao,
                "fonte_releitura": fonte, "erro": None}
    return registrar_licao_com_prova(
        adaptadores["b2_get"], adaptadores["b2_put"],
        problema, causa_raiz, solucao_aplicada, regra_preventiva,
        origem=origem, resultado=resultado,
        r2_get=adaptadores["r2_get"], r2_put=adaptadores["r2_put"])
