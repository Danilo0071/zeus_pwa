# -*- coding: utf-8 -*-
"""Avaliação Neuralese DENTRO do código (ordem Danilo 18:39).

Não adianta ensinar por fora se a avaliação não mora no código:
o Zeus repetiu persistência local falsa (#225/#241/#242/#251/#253)
porque nada no runtime o obrigava a executar o caminho real nem
rejeitava a simulação. Este módulo força as duas coisas:

1. AVALIAÇÃO EXECUTÁVEL (tick do loop do bot, 1x por processo):
   buscar a lição LC-20261214-195050-F226 por ID na memória
   B2/R2 -> registrar lição NOVA em Neuralese pelo handler REAL
   (zeus_neuralese.registrar_licao_neuralese, PR #252) -> reler a
   nova por ID -> conferir a MESMA linha L. Só ok=True com as
   três provas conferindo; qualquer falha é ok=False com o passo
   exato, reportada — nunca id/ok inventado, nunca arquivo local.
   Arma por ambiente ZEUS_NEURALESE_FORCAR=1 ou comando exato da
   equipe "avaliar neuralese agora". Sem arma, tick devolve None
   e não toca no cofre.

2. GUARDA DE PROPOSTA (determinística, AST): rejeita proposta que
   (a) persiste lição em arquivo local (licoes.json/_licoes.json/
   storage local), (b) devolve ok=True com uuid inventado,
   (c) esvazia/troca a assinatura real do handler
   handler_registrar_licao(b2_baixar, b2_salvar, b2_listar).
   Menção em comentário/docstring NÃO reprova (AST, não texto cru).

Ligação no loop (diff mínimo, ao lado do tick_licao do PR #247):
    from zeus_neuralese_forcar import instalar_tick_neuralese
    tick_neuralese = instalar_tick_neuralese(
        b2_baixar, b2_salvar, b2_listar,
        reportar=lambda txt: ClienteGitHub().comentar_equipe(txt))
    # no loop: tick_neuralese()

Trade intocado, nenhum segredo novo: só funções do bot injetadas.
"""
import ast
import os
import re

try:
    from agentes.zeus_neuralese import (
        buscar_licao_neuralese, decodificar, registrar_licao_neuralese)
except Exception:  # execução direta dentro de agentes/
    from zeus_neuralese import (  # type: ignore
        buscar_licao_neuralese, decodificar, registrar_licao_neuralese)

VAR_AMBIENTE = "ZEUS_NEURALESE_FORCAR"
COMANDO = "avaliar neuralese agora"
ID_ORIGEM = "LC-20261214-195050-F226"
# A lição que a avaliação registra: o erro repetido vira regra.
LICAO_AVALIACAO = {
    "erro": "persistencia_local_repetida",
    "causa": "simular_ok_sem_memoria_real",
    "regra": "so_aprendido_buscar_registrar_reler_b2_r2",
}


def _armado(getenv, texto):
    try:
        if str(getenv(VAR_AMBIENTE) or "").strip() == "1":
            return True
    except Exception:
        pass
    return isinstance(texto, str) and texto.strip().lower() == COMANDO


def executar_avaliacao(b2_baixar, b2_salvar, b2_listar=None,
                       id_origem=ID_ORIGEM, espelho=None,
                       getenv=None, reportar=None):
    """Buscar origem -> registrar nova -> reler nova. Fail-closed.

    Devolve {"ok", "passo", "origem", "nova", "relida", "erro"}.
    ok=True só com as 3 linhas L conferindo (decodificar valida
    prova real). Reporta as linhas (ou a falha exata) se houver
    callback — a prova mora na issue, não na palavra do Zeus.
    """
    getenv = getenv or os.getenv
    r = {"ok": False, "passo": "buscar_origem", "origem": None,
         "nova": None, "relida": None, "erro": None}

    def _reportar(texto):
        if callable(reportar):
            try:
                reportar(texto)
            except Exception:
                pass  # reportar falhar não apaga a prova

    def _falhar(passo, erro):
        r["passo"], r["erro"] = passo, str(erro)
        _reportar("**Zeus:** avaliacao_neuralese ok=False passo=%s "
                  "erro=%s" % (passo, r["erro"]))
        return r

    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falhar("buscar_origem",
                       "b2_baixar/b2_salvar do bot nao injetados")

    origem = buscar_licao_neuralese(
        b2_baixar, b2_salvar, id_origem, b2_listar=b2_listar,
        espelho=espelho, getenv=getenv)
    if not origem.get("ok"):
        return _falhar("buscar_origem",
                       origem.get("erro") or "origem nao relida")
    r["origem"] = origem["neuralese"]

    r["passo"] = "registrar_nova"
    nova = registrar_licao_neuralese(
        b2_baixar, b2_salvar, LICAO_AVALIACAO["erro"],
        LICAO_AVALIACAO["causa"], LICAO_AVALIACAO["regra"],
        b2_listar=b2_listar, espelho=espelho, getenv=getenv)
    if not nova.get("ok"):
        return _falhar("registrar_nova",
                       nova.get("erro") or "handler nao confirmou")
    r["nova"] = nova["neuralese"]

    r["passo"] = "reler_nova"
    relida = buscar_licao_neuralese(
        b2_baixar, b2_salvar, nova["id"], b2_listar=b2_listar,
        espelho=espelho, getenv=getenv)
    if not relida.get("ok"):
        return _falhar("reler_nova",
                       relida.get("erro") or "nova nao relida")
    r["relida"] = relida["neuralese"]
    if relida["neuralese"] != nova["neuralese"]:
        return _falhar("reler_nova",
                       "linha relida difere da registrada")
    try:
        for linha in (r["origem"], r["nova"], r["relida"]):
            decodificar(linha)  # prova real ou ValueError
    except ValueError as exc:
        return _falhar("conferir", exc)

    r["ok"], r["passo"], r["erro"] = True, "conferir", None
    _reportar("**Zeus:** avaliacao_neuralese ok=True\n"
              "origem %s\nnova %s\nrelida %s"
              % (r["origem"], r["nova"], r["relida"]))
    return r


def instalar_tick_neuralese(b2_baixar, b2_salvar, b2_listar=None,
                            getenv=None, espelho=None,
                            reportar=None, id_origem=ID_ORIGEM):
    """tick(texto=None) pro loop: 1 avaliação por processo.

    Sem arma (ambiente/comando) devolve None sem tocar no cofre.
    """
    getenv = getenv or os.getenv
    estado = {"executado": False}

    def tick(texto=None):
        if estado["executado"] or not _armado(getenv, texto):
            return None
        estado["executado"] = True
        return executar_avaliacao(
            b2_baixar, b2_salvar, b2_listar, id_origem=id_origem,
            espelho=espelho, getenv=getenv, reportar=reportar)

    return tick


# ------------------------------------------------------- guarda AST
_ARQUIVOS_LOCAIS = ("licoes.json", "_licoes.json", "lesson.json",
                    "lessons.json", "licao.json", "licoes_local.json")
# Store paralelo de licao (PR #363: agentes/lesson_store.py):
# modulo novo *lesson*store*/*licao*store* e proibido -- o
# handler real e zeus_neuralese/handler_registrar_licao.
_RE_STORE_LOCAL = re.compile(
    r"(lesson|licao|licoes)[_-]?store|store[_-]?(lesson|licao)",
    re.I)
_ASSINATURA_HANDLER = ["b2_baixar", "b2_salvar", "b2_listar"]


def _strings_do_codigo(arvore):
    """Constantes string fora de docstring (menção não reprova)."""
    docstrings = set()
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Module, ast.FunctionDef,
                           ast.AsyncFunctionDef, ast.ClassDef)):
            if (no.body and isinstance(no.body[0], ast.Expr)
                    and isinstance(no.body[0].value, ast.Constant)
                    and isinstance(no.body[0].value.value, str)):
                docstrings.add(id(no.body[0].value))
    return [no.value for no in ast.walk(arvore)
            if isinstance(no, ast.Constant)
            and isinstance(no.value, str)
            and id(no) not in docstrings]


def avaliar_proposta(arquivos):
    """Guarda determinística: {caminho: conteudo} -> {ok, erros}.

    Rejeita persistência local de lição, ok=True com uuid
    inventado e handler real esvaziado/assinatura trocada.
    """
    erros = []
    for caminho, conteudo in (arquivos or {}).items():
        nome = str(caminho).replace("\\", "/")
        if not nome.endswith(".py"):
            continue
        try:
            arvore = ast.parse(conteudo or "")
        except SyntaxError as exc:
            erros.append("%s: sintaxe invalida (%s)" % (nome, exc))
            continue
        if _RE_STORE_LOCAL.search(nome.rsplit("/", 1)[-1]):
            erros.append(
                "%s: store local paralelo de licao proibido; "
                "use agentes/zeus_neuralese.py "
                "registrar_licao_neuralese (B2/R2, ok/fonte/id)"
                % nome)
        strings = _strings_do_codigo(arvore)
        for s in strings:
            base = s.replace("\\", "/").rsplit("/", 1)[-1]
            if base in _ARQUIVOS_LOCAIS and not s.startswith("memoria/"):
                erros.append(
                    "%s: persistencia local de licao (%r) nao e "
                    "B2/R2" % (nome, s))
        usa_uuid = any(
            isinstance(no, ast.Attribute) and no.attr in (
                "uuid4", "uuid1")
            for no in ast.walk(arvore))
        ok_true = any(
            isinstance(no, ast.Constant) and no.value is True
            for no in ast.walk(arvore))
        if usa_uuid and ok_true:
            erros.append(
                "%s: ok=True com uuid inventado = prova falsa"
                % nome)
        if nome.endswith("zeus_handler_persistencia.py"):
            fn = next((no for no in ast.walk(arvore)
                       if isinstance(no, ast.FunctionDef)
                       and no.name == "handler_registrar_licao"),
                      None)
            if fn is None:
                erros.append("%s: handler real apagado" % nome)
            else:
                params = [a.arg for a in fn.args.args][:3]
                if params != _ASSINATURA_HANDLER:
                    erros.append(
                        "%s: assinatura do handler trocada %s "
                        "(real: %s)" % (nome, params,
                                        _ASSINATURA_HANDLER))
                if len((conteudo or "").splitlines()) < 100:
                    erros.append(
                        "%s: handler esvaziado (%d linhas, real "
                        "149)" % (nome,
                                  len((conteudo or "").splitlines())))
    return {"ok": not erros, "erros": erros}
