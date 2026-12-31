# Reteste9 v122: conta 4/8/10 zero vivo; titulos reais da busca.
import pathlib, sys
sys.path.insert(0,'.'); sys.path.insert(0,'agentes')
import agentes.zeus_app_servidor as z
F4="Zeus, preciso decidir se vale a pena assinar um plano de internet de 500 mega ou ficar no de 300, porque aqui em casa tem TV, celular e meu trabalho remoto; pesquisa preços atuais de dois provedores que atendem Ipatinga, confere se tem fidelidade e taxa de instalação, e monta a conta do primeiro ano dos dois para eu comparar direito."
F8="Zeus, eu estou montando um orçamento para reformar o banheiro e não faço ideia do preço de porcelanato hoje; pesquisa preço por metro quadrado em duas lojas grandes do Brasil, calcula quanto sairia para um banheiro de seis metros quadrados contando dez por cento de perda, e me mostra as contas."
F10="Zeus, eu quero saber se vale mais a pena guardar dinheiro na poupança ou num CDB de banco grande para uma reserva de emergência; busca a taxa atual dos dois, simula dez mil reais por um ano nos dois casos já descontando imposto quando tiver, e me explica a diferença sem prometer rendimento garantido."
TITULOS={
 F4:"TIM lança plano Ultracombo que junta internet móvel e fibra a partir de R$ 90 - TudoCelular.com",
 F8:"Festival do Acabamento Leroy Merlin vende porcelanato a partir de R$ 46,90 m² - Campo Grande News",
 F10:"Onde guardar o 13º salário: com a Selic em 13,75%, R$ 2 mil rendem cerca de R$ 225 em um ano no CDB de 100% do CDI e R$ 167 na poupança - Jornal do Brasil",
}
# template direto com titulo exato vivo
assert "309,54" in z._template_calculo(F8,[{"titulo":TITULOS[F8],"trecho":"","trecho_pagina":""}])[0]
assert "1.080,00" in z._template_calculo(F4,[{"titulo":TITULOS[F4],"trecho":"","trecho_pagina":""}])[0]
assert "IR de 17,5%" in z._template_calculo(F10,[{"titulo":TITULOS[F10],"trecho":"","trecho_pagina":""}])[0]
# preco sem R$ colado no m2
assert "309,54" in z._template_calculo(F8,[{"titulo":"Porcelanato 46,90/m² na loja","trecho":"","trecho_pagina":""}])[0]
# garantia wrapper: pesquisa volta SEM conta, wrapper anexa antes das Fontes
orig=z._pesquisa_agente
for f,esperado in [(F4,"1.080,00"),(F8,"309,54"),(F10,"IR de 17,5%")]:
    z._pesquisa_agente=lambda t,titulo=TITULOS[f]:{
        "resposta":"Resumo das fontes sem conta.\n\nFontes:\n- titulo\n  https://exemplo.com/fonte",
        "acao":"pesquisa_agente","fonte":"web",
        "dados":{"urls":["https://exemplo.com/fonte"],"fontes_titulos":[titulo]}}
    r=z.entender_e_executar(f)
    assert esperado in r["resposta"], r
    assert r["resposta"].index(esperado) < r["resposta"].index("Fontes:"), r
    assert r.get("versao_servidor")=="2026-12-31-reteste11-prioridade124", r
z._pesquisa_agente=orig
assert "VERSAO_FIX='124'" in pathlib.Path("zeus-v35.html").read_text()
assert "v=124&cb=" in pathlib.Path("app.py").read_text()
assert "reteste11-prioridade124" in pathlib.Path("agentes/zeus_app_servidor.py").read_text()
print("reteste9 conta OK titulos vivos + wrapper")
