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
registrar_licao_com_prova é fail-closed (ok=False, nada gravado,
nem no B2 — item 7); não existe mais prova só-B2.

Escritor fora do CAS bloqueado (correção Toqi 16/12): os puts
cegos públicos (criar_b2_put/criar_r2_put) RECUSAM
memoria/licoes.json — essa chave só grava pela união B2∪R2 +
CAS de registrar_licao_com_prova. criar_adaptadores não expõe
mais r2_put cego (None; o caminho é o par condicional) e o
b2_put do dict é a primitiva interna que o gravar_cas usa
(relê+rejunta+confere), não um escritor para chamar direto.
"""

import json

try:
    from agentes import zeus_r2_espelho as _espelho_padrao
except Exception:  # execução direta dentro de agentes/
    import zeus_r2_espelho as _espelho_padrao  # type: ignore

try:
    from agentes.zeus_licoes import registrar_licao_com_prova
except Exception:
    from zeus_licoes import registrar_licao_com_prova  # type: ignore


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


CHAVE_LICOES = "memoria/licoes.json"


def _recusar_licoes_fora_do_cas(chave):
    if str(chave) == CHAVE_LICOES:
        raise RuntimeError(
            "escrita cega em %s bloqueada (item 7): use "
            "registrar_licao_com_prova/registrar_licao_real "
            "(uniao B2+R2 + CAS)" % CHAVE_LICOES)


def _criar_b2_put_cas(b2_salvar):
    """Primitiva b2_put do gravar_cas (interna; não chamar direto).

    Só registrar_licao_com_prova a usa, dentro do CAS que relê,
    rejunta a união e confere. False vira erro (fail-closed)."""
    def b2_put(chave, dados):
        try:
            obj = json.loads(bytes(dados).decode("utf-8"))
        except Exception as exc:
            raise RuntimeError("dado invalido para gravar: %s" % exc)
        # Marca a escrita canonica p/ o funil generico (bot) nao
        # recusar memoria/licoes.json; sem o modulo da regra, o
        # funil falha fechado nessa chave (item 7).
        _ctx = None
        try:
            try:
                from agentes.zeus_b2_regra import escrita_canonica_licoes
            except Exception:
                from zeus_b2_regra import escrita_canonica_licoes
            _ctx = escrita_canonica_licoes()
            _ctx.__enter__()
        except Exception:
            _ctx = None
        try:
            ok = b2_salvar(chave, obj)
        finally:
            if _ctx is not None:
                _ctx.__exit__(None, None, None)
        if not ok:
            raise RuntimeError("nao consegui gravar %s no cofre" % chave)
    return b2_put


def criar_b2_put(b2_salvar):
    """b2_put público guardado: recusa memoria/licoes.json.

    Outras chaves: mesmo comportamento de antes. Lições só pela
    união+CAS (item 7) — put cego criaria registro só-B2."""
    primitiva = _criar_b2_put_cas(b2_salvar)

    def b2_put(chave, dados):
        _recusar_licoes_fora_do_cas(chave)
        return primitiva(chave, dados)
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
    """r2_put cego guardado: recusa memoria/licoes.json (item 7).

    Lições no R2 só por put condicional If-Match dentro da
    união+CAS; put cego apagaria registro só-R2/só-B2."""
    esp = espelho or _espelho_padrao
    def r2_put(chave, dados):
        _recusar_licoes_fora_do_cas(chave)
        if not esp.espelhar_put(chave, bytes(dados),
                                ctype="application/json", getenv=getenv):
            raise RuntimeError("espelho R2 nao gravou %s" % chave)
    return r2_put


def criar_r2_get_etag(espelho=None, getenv=None):
    """(bruto|None, etag|None); ausente provado = (None, None).

    Qualquer outro estado (erro/teto/nao_configurado) levanta:
    sem leitura provada não há CAS — fail-closed (item 7)."""
    esp = espelho or _espelho_padrao
    def r2_get_etag(chave):
        estado, dados, etag = esp.baixar_com_etag(chave, getenv=getenv)
        if estado == "ok":
            return dados, etag
        if estado == "ausente":
            return None, None
        raise RuntimeError("leitura R2 CAS falhou (%s)" % estado)
    return r2_get_etag


def criar_r2_put_condicional(espelho=None, getenv=None):
    """If-Match/If-None-Match real via zeus_r2_espelho (item 7)."""
    esp = espelho or _espelho_padrao
    def r2_put_condicional(chave, dados, etag_esperado):
        return esp.espelhar_put_condicional(
            chave, bytes(dados), etag_esperado,
            ctype="application/json", getenv=getenv)
    return r2_put_condicional


def criar_b2_cas(b2_baixar_etag, b2_salvar_condicional):
    """Par CAS do B2 quando o backend do bot expuser ETag+If-Match.

    Hoje b2_salvar injetado é PUT cego sem ETag (bot_telegram.py):
    sem os dois callables devolve (None, None) e o caminho B2
    segue no CAS leve rele+mescla do PR #424 — nunca finge CAS
    atômico no B2. Contrato igual ao do R2 acima."""
    if not callable(b2_baixar_etag) or not callable(b2_salvar_condicional):
        return None, None
    return b2_baixar_etag, b2_salvar_condicional


def criar_adaptadores(b2_baixar, b2_salvar, b2_listar=None,
                      espelho=None, getenv=None):
    """Dict pronto p/ registrar_licao_com_prova(**adaptadores, ...).

    R2 só entra se já configurado no ambiente (sem segredo novo);
    não configurado -> r2_* None e a prova é fail-closed
    (ok=False, zero gravação — item 7, sem prova só-B2).
    """
    esp = espelho or _espelho_padrao
    adaptadores = {
        "b2_get": criar_b2_get(b2_baixar, b2_listar),
        # Primitiva interna do gravar_cas (ver docstring do modulo).
        "b2_put": _criar_b2_put_cas(b2_salvar),
        "r2_get": None,
        "r2_put": None,
        "r2_get_etag": None,
        "r2_put_condicional": None,
    }
    try:
        r2_ok = bool(esp.configurado(getenv=getenv))
    except Exception:
        r2_ok = False
    if r2_ok:
        adaptadores["r2_get"] = criar_r2_get(esp, getenv=getenv)
        # r2_put cego NAO e exposto: caminho e o par condicional.
        adaptadores["r2_put"] = None
        adaptadores["r2_get_etag"] = criar_r2_get_etag(esp, getenv=getenv)
        adaptadores["r2_put_condicional"] = criar_r2_put_condicional(
            esp, getenv=getenv)
    return adaptadores


def registrar_licao_real(b2_baixar, b2_salvar, problema, causa_raiz,
                         solucao_aplicada, regra_preventiva,
                         b2_listar=None, espelho=None, getenv=None,
                         origem="", resultado="aplicada"):
    """Registra com prova usando adaptadores reais. Devolve a prova."""
    adaptadores = criar_adaptadores(b2_baixar, b2_salvar, b2_listar,
                                    espelho=espelho, getenv=getenv)
    return registrar_licao_com_prova(
        adaptadores["b2_get"], adaptadores["b2_put"],
        problema, causa_raiz, solucao_aplicada, regra_preventiva,
        origem=origem, resultado=resultado,
        r2_get=adaptadores["r2_get"], r2_put=adaptadores["r2_put"],
        r2_get_etag=adaptadores["r2_get_etag"],
        r2_put_condicional=adaptadores["r2_put_condicional"])
