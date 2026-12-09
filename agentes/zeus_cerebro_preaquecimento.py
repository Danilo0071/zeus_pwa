# -*- coding: utf-8 -*-
"""zeus_cerebro_preaquecimento -- preparar a solucao pronta de primeira.

Modulo puro (so stdlib -- ``concurrent.futures`` --, sem rede, sem
importar app/bot/repo). Fecha o gap do GAP-ANALYSIS §4b (MISSING na
base d6ee750: zero ocorrencias de ThreadPool/concurrent/paralel em
app.py, bot_telegram_loop.py, orquestrador, ferramentas, roteador e
mission_orchestrator; a preparacao de proposta e sequencial e o app
avisa que "pode demorar de 10 a 60 segundos").

Ideia: para um pedido complexo do Criador, preparar fontes, exemplos
de codigo e testes EM PARALELO (threads da stdlib) e entregar um
pacote pronto no primeiro turno -- nao so teoria.

O modulo NAO busca nada sozinho: quem integra injeta as tarefas
(``callable(pedido)``) -- busca de fontes, leitura de arquivos,
montagem de exemplos/testes. Cada tarefa roda com timeout proprio;
uma tarefa que falha ou estoura o tempo nao derruba as outras nem o
chamador (``preaquecer`` nunca levanta).
"""

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as _Timeout

__all__ = [
    "preaquecer",
    "montar_pacote",
    "preaquecer_para_proposta",
]

# Nomes convencionais de tarefas -> chaves do pacote.
_MAPA_PACOTE = {
    "fontes": "fontes",
    "exemplos": "exemplos_codigo",
    "exemplos_codigo": "exemplos_codigo",
    "testes": "testes",
}


def preaquecer(pedido, tarefas, timeout_por_tarefa=20.0,
               max_trabalhadores=4):
    """Roda as tarefas em paralelo. Devolve::

        {"pedido": str, "ok": bool, "duracao_total_seg": float,
         "resultados": {nome: {"ok": bool, "resultado": any,
                               "erro": str|None, "duracao_seg": float}}}

    ``tarefas``: dict ``nome -> callable(pedido)``. ``ok`` geral e
    True quando TODAS as tarefas tiveram ok; com alguma falha, ok e
    False mas as demais entregam seus resultados (pacote parcial,
    com ``faltando`` em ``montar_pacote``). Nunca levanta.
    """
    pedido = str(pedido or "")
    tarefas = dict(tarefas or {})
    inicio = time.time()
    resultados = {}
    if not tarefas:
        return {"pedido": pedido, "ok": False, "duracao_total_seg": 0.0,
                "resultados": {}}
    trabalhadores = max(1, min(int(max_trabalhadores or 4), len(tarefas)))
    with ThreadPoolExecutor(max_workers=trabalhadores) as pool:
        futuros = {}
        for nome, fn in tarefas.items():
            if not callable(fn):
                resultados[str(nome)] = {
                    "ok": False, "resultado": None,
                    "erro": "tarefa nao e callable", "duracao_seg": 0.0}
                continue
            futuros[pool.submit(_rodar, fn, pedido)] = str(nome)
        for futuro, nome in futuros.items():
            t0 = time.time()
            try:
                ok, valor, erro = futuro.result(timeout=timeout_por_tarefa)
            except _Timeout:
                ok, valor, erro = False, None, (
                    "tempo esgotado (%s s)" % timeout_por_tarefa)
            except Exception as exc:  # pragma: no cover - defesa
                ok, valor, erro = False, None, str(exc)[:200]
            resultados[nome] = {
                "ok": bool(ok), "resultado": valor, "erro": erro,
                "duracao_seg": round(time.time() - t0, 3)}
    total = round(time.time() - inicio, 3)
    ok_geral = bool(resultados) and all(
        r.get("ok") for r in resultados.values())
    return {"pedido": pedido, "ok": ok_geral,
            "duracao_total_seg": total, "resultados": resultados}


def _rodar(fn, pedido):
    """Executa uma tarefa isolando excecao. (ok, valor, erro)."""
    try:
        return True, fn(pedido), None
    except Exception as exc:
        return False, None, str(exc)[:200]


def montar_pacote(pedido, resultado_preaquecimento):
    """Monta o pacote pronto a partir do resultado de ``preaquecer``.

    Devolve ``{"pedido", "fontes", "exemplos_codigo", "testes",
    "extras", "pronto", "faltando", "duracao_total_seg"}``. ``pronto``
    e True quando fontes+exemplos+testes estao presentes; ``faltando``
    lista as pecas que falharam (o chamador decide: entregar parcial
    com aviso honesto, ou completar o que falta).
    """
    res = resultado_preaquecimento or {}
    resultados = res.get("resultados") or {}
    pacote = {
        "pedido": str(pedido or ""),
        "fontes": None,
        "exemplos_codigo": None,
        "testes": None,
        "extras": {},
        "pronto": False,
        "faltando": [],
        "duracao_total_seg": res.get("duracao_total_seg"),
    }
    for nome, r in resultados.items():
        chave = _MAPA_PACOTE.get(str(nome))
        if not r.get("ok"):
            pacote["faltando"].append(str(nome))
            continue
        if chave:
            pacote[chave] = r.get("resultado")
        else:
            pacote["extras"][str(nome)] = r.get("resultado")
    for obrigatoria in ("fontes", "exemplos_codigo", "testes"):
        if pacote.get(obrigatoria) is None and obrigatoria not in pacote["faltando"]:
            pacote["faltando"].append(obrigatoria)
    pacote["pronto"] = not pacote["faltando"]
    return pacote


def preaquecer_para_proposta(pedido, buscar_fontes_fn=None,
                             ler_arquivos_fn=None,
                             montar_exemplos_fn=None,
                             montar_testes_fn=None,
                             timeout_por_tarefa=20.0):
    """Atalho: pre-aquece as 4 pecas convencionais e monta o pacote.

    Cada ``*_fn`` e ``callable(pedido)`` ou None (peca ausente vira
    "faltando" no pacote). Devolve o pacote de ``montar_pacote``.
    """
    tarefas = {}
    if callable(buscar_fontes_fn):
        tarefas["fontes"] = buscar_fontes_fn
    if callable(ler_arquivos_fn):
        tarefas["arquivos"] = ler_arquivos_fn
    if callable(montar_exemplos_fn):
        tarefas["exemplos"] = montar_exemplos_fn
    if callable(montar_testes_fn):
        tarefas["testes"] = montar_testes_fn
    res = preaquecer(pedido, tarefas, timeout_por_tarefa=timeout_por_tarefa)
    return montar_pacote(pedido, res)
