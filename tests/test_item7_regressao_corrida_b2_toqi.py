"""Regressão offline: não tratar releitura + PUT como CAS atômico."""
import json
import threading

from agentes.zeus_memoria_cas import gravar_cas


def test_duas_gravacoes_b2_nao_podem_retornar_ok_com_perda():
    estado = {"raw": None}
    bloqueio = threading.Lock()
    duas_bases_lidas = threading.Barrier(2)
    primeiro_concluiu = threading.Event()
    contagens = threading.local()
    resultados = {}

    def get(chave):
        with bloqueio:
            atual = estado["raw"]
        contagens.leituras = getattr(contagens, "leituras", 0) + 1
        if contagens.leituras == 2:
            duas_bases_lidas.wait(timeout=5)
        return atual

    def put(chave, dados):
        if threading.current_thread().name == "B":
            assert primeiro_concluiu.wait(timeout=5)
        with bloqueio:
            estado["raw"] = bytes(dados)

    def gravar(nome):
        try:
            resultados[nome] = gravar_cas(get, put, "memoria/licoes.json", [{"id": nome}])
        finally:
            if nome == "A":
                primeiro_concluiu.set()

    tarefas = [threading.Thread(target=gravar, args=(nome,), name=nome) for nome in ("A", "B")]
    for tarefa in tarefas:
        tarefa.start()
    for tarefa in tarefas:
        tarefa.join(timeout=10)
        assert not tarefa.is_alive()
    assert resultados["A"]["ok"] and resultados["B"]["ok"]
    assert {item["id"] for item in json.loads(estado["raw"])} == {"A", "B"}
