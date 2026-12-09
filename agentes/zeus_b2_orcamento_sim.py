#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simulações E-20 — orçamento/degradação (REGRA B2).

Prova, contra o código real da PR (não contra mocks do portão):
  Sim 1 (monitor): com o contador em 1200 (fatia do monitor), o tick
    lê estado_trade.json no máx. 1x/900 s mesmo com posição aberta,
    e o log traz "Orçamento diário atingido (monitor)". Controle sem
    degradação: com posição aberta o TTL é 60 s (várias leituras).
  Sim 2 (bot): com o contador em 800 (fatia do bot) e nenhum alerta
    ativo em cache, _assistente_verificar_alertas_preco pula a
    leitura de alertas.json, loga a degradação do bot e o analista
    ainda roda (tick_cruzamentos chamado). Controle sem degradação:
    a leitura acontece normalmente.

Só stdlib + os módulos do repo (zeus_b2_regra, zeus_monitor_ao_vivo,
bot_telegram_loop, requests — já dependência do repo). Sem rede, sem
B2: B2 e Binance são fakes injetados. Uso:

    python3 agentes/zeus_b2_orcamento_sim.py

Exit 0 só com as duas simulações passando. A verificação
independente da PR TEM que re-rodar este arquivo contra o head da PR.
"""
import os
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTES = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AGENTES)
sys.path.insert(0, RAIZ)

import zeus_b2_regra as regra

FALHAS = []


def check(condicao, nome):
    print("  %s %s" % ("OK  " if condicao else "FAIL", nome))
    if not condicao:
        FALHAS.append(nome)


# ---------------------------------------------------------------------------
# Sim 1 — monitor degradado: estado_trade.json no máx. 1x/900 s
# ---------------------------------------------------------------------------
def sim_monitor():
    print("Sim 1 — monitor degradado (fatia 1200/dia, posição aberta):")
    import zeus_monitor_ao_vivo as mon

    t0 = 1765230000.0
    # Estado do trader: BTCUSDT SHORT aberto desde t0 - 3600.
    estado = {
        "entrada_ts": t0 - 3600,
        "entrada_lado": "SELL",
        "entrada_preco": 47000.0,
        "ultimo_degrau_armado": 0,
    }
    reg = mon.ler_posicao_estado(estado, "BTCUSDT")
    assert reg is not None and mon.posicao_aberta(reg), "posição de teste inválida"
    vivo = {"posicoes": [mon.nova_posicao_acompanhada(reg, t0)],
            "versao": mon.VERSAO_ESQUEMA, "estado_b2_ok": True}

    chamadas = {"estado": 0, "historico": 0, "vivo": 0, "put": 0}

    def b2_get(chave):
        if chave == mon.CHAVE_ESTADO:
            chamadas["estado"] += 1
            return dict(estado)
        if chave == mon.CHAVE_HISTORICO:
            chamadas["historico"] += 1
            return {"trades": []}
        if chave == mon.CHAVE_VIVO:
            chamadas["vivo"] += 1
            return {"posicoes": [dict(p) for p in vivo["posicoes"]],
                    "versao": vivo["versao"], "estado_b2_ok": True}
        return None

    def b2_existe(chave):
        return True

    def b2_put(chave, dados):
        chamadas["put"] += 1
        return True

    def http_get(url, params=None, timeout=(4, 7)):
        if "klines" in url:
            return [[int(t0 * 1000) - 60000 * i, "47000", "47100", "46900",
                     "47050", "10"] for i in range(3, 0, -1)]
        if "premiumIndex" in url:
            return {"markPrice": "47050", "lastFundingRate": "0.0001",
                    "nextFundingTime": int((t0 + 3600) * 1000)}
        if "bookTicker" in url:
            return {"bidPrice": "47049", "askPrice": "47051"}
        if "depth" in url:
            return {"bids": [["47049", "1"]], "asks": [["47051", "1"]]}
        if "openInterest" in url:
            return {"openInterest": "1000"}
        return None

    def rodar_ticks(degradado, n_ticks=11, passo=60):
        logs = []
        monitor = mon.MonitorAoVivo(
            b2_get, b2_existe, b2_put, http_get=http_get,
            usar_ws=False, pares=("BTCUSDT",), log=logs.append,
            agora_fn=lambda: t0)
        chamadas["estado"] = 0
        chamadas["historico"] = 0
        for i in range(n_ticks):
            monitor.tick_fase_b(agora=t0 + i * passo)
        return chamadas["estado"], chamadas["historico"], logs

    # Controle: sem degradação, posição aberta -> TTL 60 s.
    regra.orcamento_resetar()
    leituras_controle, _, _ = rodar_ticks(False)
    check(leituras_controle >= 6,
          "controle: estado lido %d x em 11 ticks de 60 s (TTL 60 s)"
          % leituras_controle)

    # Degradado: contador em 1200 -> TTL 900 s mesmo com posição aberta.
    regra.orcamento_resetar()
    logs_deg = []
    for _ in range(1200):
        regra.orcamento_registrar_leitura("monitor", log_fn=logs_deg.append)
    check(regra.orcamento_degradado("monitor"),
          "contador do monitor em 1200 degrada")
    check(any("Orçamento diário atingido (monitor)" in l for l in logs_deg),
          "log traz 'Orçamento diário atingido (monitor)'")
    leituras_deg, hist_deg, _ = rodar_ticks(True)
    check(leituras_deg == 1,
          "degradado: estado lido %d x em 11 ticks de 60 s (esperado 1, TTL 900 s)"
          % leituras_deg)
    check(hist_deg <= 2,
          "degradado: histórico lido %d x (esperado <= 2, TTL 900 s)" % hist_deg)
    regra.orcamento_resetar()


# ---------------------------------------------------------------------------
# Sim 2 — bot degradado: pula alertas.json, analista ainda roda
# ---------------------------------------------------------------------------
def sim_bot():
    print("Sim 2 — bot degradado (fatia 800/dia, nenhum alerta ativo):")
    import bot_telegram_loop as bot

    logs = []
    bot.log = lambda msg, *a: logs.append(str(msg))
    estado = {}

    class ModAlertasFake:
        def __init__(self):
            self.carregar_alertas_chamadas = 0
            self.tick_cruzamentos_chamadas = 0

        def carregar_alertas(self, b2_get=None, b2_existe=None):
            self.carregar_alertas_chamadas += 1
            return [], False

        def tick_cruzamentos(self, estado_crz, precos_atuais, **kw):
            self.tick_cruzamentos_chamadas += 1
            return [], [], {}

    fake = ModAlertasFake()
    bot._ALERTAS_PRECO_MOD = fake
    bot._leque_pares_cache = lambda: ["BTCUSDT"]
    bot._preco_atual = lambda par: 47000.0
    bot._assistente_estado_carregar = lambda: {}
    bot._assistente_estado_salvar = lambda e: True

    # Cache com lista vazia (já carregada, nenhum alerta ativo).
    bot._alertas_cache = {"ts": 0.0, "lista": []}

    # Controle: sem degradação, a leitura acontece.
    regra.orcamento_resetar()
    bot._assistente_verificar_alertas_preco(estado)
    check(fake.carregar_alertas_chamadas == 1,
          "controle: alertas.json lido 1 x sem degradação")
    check(fake.tick_cruzamentos_chamadas == 1,
          "controle: analista rodou 1 x")
    check(not any("Orçamento diário atingido (bot)" in l for l in logs),
          "controle: sem linha de degradação")

    # Degradado: contador em 800 -> pula a leitura, analista ainda roda.
    regra.orcamento_resetar()
    fake.carregar_alertas_chamadas = 0
    fake.tick_cruzamentos_chamadas = 0
    logs.clear()
    for _ in range(800):
        regra.orcamento_registrar_leitura("bot", log_fn=logs.append)
    check(regra.orcamento_degradado("bot"),
          "contador do bot em 800 degrada")
    bot._alertas_cache = {"ts": 0.0, "lista": []}
    bot._assistente_verificar_alertas_preco(estado)
    check(fake.carregar_alertas_chamadas == 0,
          "degradado: alertas.json NÃO lido (pulo da leitura)")
    check(fake.tick_cruzamentos_chamadas == 1,
          "degradado: analista ainda rodou 1 x")
    check(any("Orçamento diário atingido (bot)" in l for l in logs),
          "degradado: log traz 'Orçamento diário atingido (bot)'")
    regra.orcamento_resetar()


def main():
    sim_monitor()
    sim_bot()
    print()
    if FALHAS:
        print("SIMULAÇÕES E-20 FALHARAM (%d):" % len(FALHAS))
        for nome in FALHAS:
            print("  - %s" % nome)
        return 1
    print("SIMULAÇÕES E-20 OK — degradação funciona nos dois processos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
