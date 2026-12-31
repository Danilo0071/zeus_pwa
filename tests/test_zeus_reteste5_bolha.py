import pathlib,sys
sys.path.insert(0,'.')
from agentes import zeus_app_servidor as z
js=pathlib.Path('zeus-app-fix.js').read_text()
assert "bolha('zeus',respBolha)" in js and "humanizarFala(r.resposta)" in js
# causa provada: humanizarFala apaga URL (regex no cliente)
assert r".replace(/https?:\/\/\S+/g,'')" in js
# servidor preserva fontes e remove oferta ampla
r=z._sem_oferta_conceitual("Resposta certa. Quer que eu acompanhe o mercado pra voce?\n\nFontes:\n- https://exemplo.com/a","pesquisa compara preco fonte link melhor roteador wifi 6 casa grande sem inventar preco")
assert "https://exemplo.com/a" in r and "mercado" not in r, r
# sintese falhando: fallback deterministico com fontes, sem 'nao consegui montar'
orig_busca,orig_llm=z._buscar_rank,z._llm_diag
z._buscar_rank=lambda t:[{"titulo":"Roteador X","trecho":"Wi-Fi 6 dual band.","url":"https://exemplo.com/x"}]
z._llm_diag=lambda *a,**k: ("",{})
try:
    out=z._pesquisa_agente("pesquisa compara roteadores wifi 6 pra casa grande com fonte e link sem inventar preco nem avaliacao")
finally:
    z._buscar_rank,z._llm_diag=orig_busca,orig_llm
assert "Roteador X" in out["resposta"] and "https://exemplo.com/x" in out["resposta"]
assert "Nao consegui montar" not in out["resposta"]
assert pathlib.Path('zeus-v35.html').read_text().count("VERSAO_FIX='120'")==1
print("ok 5/5")
