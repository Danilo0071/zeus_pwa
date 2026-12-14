"""Testes resposta rapida (14/12): poll 60/30s, ack, 1 pesada/ciclo."""
import importlib.util, pathlib, sys
_spec = importlib.util.spec_from_file_location(
    "zeus_agente_equipe",
    pathlib.Path(__file__).with_name("zeus_agente_equipe.py"))
m = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(m)

def agente(posts, llm=lambda p: '{"titulo":"t","arquivos":{"agentes/x.py":"# x"}}'):
    def api(metodo, caminho, payload):
        if metodo == "POST":
            posts.append(payload["body"]); return {"id": 9000 + len(posts)}
        return []
    class Aut:
        def propor(self, *a): return {"ok": True, "pr": 1, "pr_url": "u", "branch": "b"}
    return m.AgenteEquipe({}, api, llm, Aut(), relogio=lambda: 1000.0)

# intervalo: 60 normal, 30 com pendente
a = agente([]); assert a.intervalo_atual() == 60, a.intervalo_atual()
a.s["pendentes_ultimo"] = [1]; assert a.intervalo_atual() == 30
a.s["pendentes_ultimo"] = []; a.s["falhos"] = {"1": {}}; assert a.intervalo_atual() == 30

# ack antes do PR, 1x so, e nao cobre a chamada
posts = []; a = agente(posts)
r = a.processar({"id": 10, "body": "**Muse:** Zeus, implanta a correcao X com testes."})
assert r == "tarefa_pr", r
assert "ref ack #157/10" in posts[0] and "Recebido" in posts[0], posts
assert any("ref #157/10" in p and "ack" not in p for p in posts), posts
pend = agente([])._pendentes([
    {"id": 10, "body": "**Muse:** Zeus, implanta X."},
    {"id": 11, "body": "**Zeus:** Recebido\n(ref ack #157/10)"}], 1000.0)
assert [c["id"] for c in pend] == [10], pend  # ack nao responde

# 1 pesada por ciclo: 2a recebe ack e adia, nao chama LLM
posts = []; chamadas = []
a = agente(posts, llm=lambda p: chamadas.append(1) or '{"titulo":"t","arquivos":{"agentes/x.py":"# x"}}')
lote = [{"id": 20, "body": "**Muse:** Zeus, implanta A."},
        {"id": 21, "body": "**Toqi:** Zeus, implanta B."}]
feitos = a._processar_lote(lote)
assert feitos[1] == "adiada_pesada", feitos
assert len(chamadas) == 1, chamadas
assert any("ref ack #157/21" in p for p in posts), posts
assert a.s["_adiadas"] == [21]

# cerca intacta: proibido nao vira pesada nem ack
posts = []; a = agente(posts)
r = a.processar({"id": 30, "body": "**Muse:** Zeus, executa ordem de compra agora."})
assert r == "proibido" and not any("ack" in p for p in posts), (r, posts)
print("TODOS PASS")
