# -*- coding: utf-8 -*-
"""Gatilho de runtime: liga o handler de persistência (PR #243)
às funções reais do bot. Era o elo que faltava — o handler existia
sem nenhum chamador, então a prova ao vivo nunca rodava.

Contrato real do bot (bot_telegram_loop.py), injetado por quem
chama — este módulo não importa o bot (sem ciclo), nenhum segredo:
  b2_baixar(chave) -> objeto | None (ausente)
  b2_salvar(chave, obj) -> True | False
  b2_listar(prefixo) -> [{"fileName": ...}, ...]

Como o bot liga (2 linhas no loop principal, uma vez no boot):

    from agentes.zeus_gatilho_runtime import instalar_gatilho
    tick_licao = instalar_gatilho(b2_baixar, b2_salvar, b2_listar,
                                  reportar=postar_na_issue_157)
    # dentro do loop, a cada ciclo:
    tick_licao()

Sem gatilho armado, tick devolve None e não toca em nada. Gatilho
arma de dois jeitos, qualquer um:
  1. ambiente ZEUS_REGISTRAR_LICAO=1 (Danilo/equipe liga no
     Ambiente do bot e reinicia; roda 1x por processo);
  2. texto de comando exato "registrar licao persistencia"
     (ex.: comentário da equipe na issue #157 lido pelo agente).

Executou (ok ou falha), não repete no mesmo processo: prova é
uma, reportada via reportar(formatar_prova(r)) se houver callback.
Falha = ok=False com erro exato, nunca id inventado, nunca levanta.
Trade intocado.
"""
import os

try:
    from agentes.zeus_handler_persistencia import (
        formatar_prova, handler_registrar_licao)
except Exception:  # execução direta dentro de agentes/
    from zeus_handler_persistencia import (  # type: ignore
        formatar_prova, handler_registrar_licao)

VAR_AMBIENTE = "ZEUS_REGISTRAR_LICAO"
COMANDO = "registrar licao persistencia"


def _armado_por_ambiente(getenv):
    try:
        return str(getenv(VAR_AMBIENTE) or "").strip() == "1"
    except Exception:
        return False


def _armado_por_texto(texto):
    return isinstance(texto, str) and texto.strip().lower() == COMANDO


def executar_gatilho(b2_baixar, b2_salvar, b2_listar=None,
                     texto=None, getenv=None, espelho=None,
                     reportar=None, **campos):
    """Uma execução avulsa. Sem gatilho armado devolve None.

    Armado, chama o handler real (PR #243) com as funções do bot
    e devolve o resultado dele: ok=True só com gravação + releitura
    por ID conferindo; falha ok=False. Reporta a prova se pedido.
    """
    getenv = getenv or os.getenv
    if not (_armado_por_ambiente(getenv) or _armado_por_texto(texto)):
        return None
    if not callable(b2_baixar) or not callable(b2_salvar):
        r = {"ok": False, "id": None, "fonte": None,
             "erro": "b2_baixar/b2_salvar do bot nao injetados",
             "licao": None}
    else:
        r = handler_registrar_licao(
            b2_baixar, b2_salvar, b2_listar,
            espelho=espelho, getenv=getenv, **campos)
    if callable(reportar):
        try:
            reportar(formatar_prova(r))
        except Exception:
            pass  # reportar falhar não apaga a prova
    return r


def instalar_gatilho(b2_baixar, b2_salvar, b2_listar=None,
                     getenv=None, espelho=None, reportar=None,
                     **campos):
    """Devolve tick() pro loop do bot: 1 execução por processo.

    tick(texto=None): sem gatilho ou já executado -> None, sem
    tocar no cofre. Armado -> resultado do handler, uma vez só.
    """
    estado = {"executado": False}

    def tick(texto=None):
        if estado["executado"]:
            return None
        r = executar_gatilho(
            b2_baixar, b2_salvar, b2_listar, texto=texto,
            getenv=getenv, espelho=espelho, reportar=reportar,
            **campos)
        if r is not None:
            estado["executado"] = True
        return r

    return tick
