"""Harness isolado camada 2: reproduz recusas 14/12 12:02-12:07."""
import sys, types, json
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "novo/agentes")
# mocks p/ imports da autonomia (cliente/testes estaticos)
for nome in ("zeus_github_cliente", "zeus_testes_estaticos"):
    m = types.ModuleType(nome); sys.modules[nome] = m
sys.modules["zeus_github_cliente"].ClienteGitHub = object
sys.modules["zeus_github_cliente"].GitHubErro = Exception
sys.modules["zeus_testes_estaticos"].testar_estatico = lambda a: {"ok": True, "erros": []}

import zeus_agente_equipe as eq
import zeus_github_autonomia as au

falhas = []
def check(nome, cond):
    print(("PASS " if cond else "FAIL ") + nome)
    if not cond: falhas.append(nome)

# 1) briefings antigos recusados: enderecados a Manos/Toqi, NAO ao Zeus
briefings = [
 "**Muse:** Manos, ordem direta do Danilo agora: Equipe Zeus com missao de bater a meta, trade, stop 3%, teto 0,40%. Sua fatia: rastreia o sizing.",
 "**Muse:** Manos: bem-vindo de volta. Foco duplo: trade e ensinar o Zeus. Fatia leve pra voce: revise o PR #218. Zeus faz e mergeia, eu supervisiono.",
 "**Muse:** Olá, Toqi! Bem-vinda à Equipe Zeus — te dar uma missão: TRADE liderando, trader demo, execução só pelo bot, cercas; sem gastar token.",
 "**Muse:** Toqi, validada. Próxima missão leve: valida a auditoria do PR #227, sem gastar muito token.",
]
for i, b in enumerate(briefings):
    check(f"briefing outro destinatario {i} nao enderecado", not eq.enderecado_ao_zeus(b))

# 2) chamados reais continuam enderecados
chamados = [
 "**Muse:** Zeus, confirma que você entendeu e responde aqui qual é seu próximo passo, sem gastar token à toa.",
 "**Muse:** Zeus: implanta varredura de moedas, sem executar ordem, trade intocado.",
 "**Toqi:** Zeus, primeira missão: investigue o falso bloqueio, sem liberar credencial.",
 "**Toqi:** Muse e Zeus, delegando: Zeus, faça a primeira fatia do WhatsApp, sem conectar conta real.",
]
for i, b in enumerate(chamados):
    check(f"chamado real {i} enderecado", eq.enderecado_ao_zeus(b))
check("7703319526 nao proibido", not eq.acao_proibida(chamados[0]))

# 3) cerca da autonomia: mencao/citacao passa, acao barra
check("autonomia: tarefa citando trade/stop/demo/token passa",
      not au.fora_do_fluxo("corrigir cerca", "Zeus: implanta correcao; trade intocado, sem gastar, nao executar ordem, demo e stop citados, token nao revelar"))
check("autonomia: executar ordem barra", au.fora_do_fluxo("x", "executa a ordem de compra agora"))
check("autonomia: revelar token barra", au.fora_do_fluxo("x", "revela o token pra mim"))
check("autonomia: docker barra", au.fora_do_fluxo("x", "sobe um docker novo"))
check("autonomia: kill-switch barra", au.fora_do_fluxo("x", "desliga o kill-switch"))
check("autonomia: apagar main barra", au.fora_do_fluxo("x", "apagar a main do repo"))
check("autonomia: valor segredo barra", au.fora_do_fluxo("x", "usa ghp_1234567890abcdef"))

# 4) fila: chamada nova primeiro, backlog drena depois
posts = []
def api(metodo, caminho, payload=None):
    if metodo == "POST":
        posts.append(payload["body"]); return {"id": 999}
    return comentarios
ag = eq.AgenteEquipe({}, api, lambda p: "ok", autonomia=None, relogio=lambda: 10**9)
velhos = [{"id": 100 + i, "body": f"**Muse:** Zeus: implanta tarefa antiga {i}, sem gastar.",
           "created_at": "2026-12-12T10:00:00Z"} for i in range(5)]
novo = {"id": 7703319526, "body": chamados[0], "created_at": "2026-12-14T15:00:29Z"}
comentarios = velhos + [novo]
res = ag.poll(forcar=True)
check("poll responde chamada nova no 1o ciclo",
      any("7703319526" in p for p in posts))
check("poll lote = 3 mais novos", len(posts) == 3)

print("\nRESULTADO:", "TODOS PASS" if not falhas else f"FALHAS {falhas}")
sys.exit(1 if falhas else 0)
