import os,sys,time
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z
def R(t,u,tr,pag=""): return {"titulo":t,"url":u,"fonte":u.split("/")[2],"trecho":tr,"trecho_pagina":pag}
# TRAVA REGRESSAO v128: itens preservados 1,2,5,9,13,20 + conta 4,8,10 rota/consulta/extrativa
preservados=[
 ("roteador wifi 6 casa terrea preco alcance mu-mimo portas gigabit","MU-MIMO"),
 ("pix por aproximacao banco central limite celular roubado","limite"),
 ("salario minimo ano que vem proposta valor oficial","proposta"),
 ("beneficio mei governo link golpe oficial gov.br","golpe"),
 ("produto loja grande preco entrega minas gerais avaliacao compradores","R$ 899"),
 ("trabalhar de casa home office escritorio produtividade opiniao","produtividade")]
for pergunta,esperado in preservados:
 assert z._consultas_intencao(pergunta),pergunta
 rs=[R("Fonte tema","https://x.example/1",f"Resultado sobre {pergunta}: {esperado} aparece confirmado no trecho real da fonte. Tambem traz detalhe verificavel adicional para comparar sem inventar numero.")]
 ext=z._sintese_extrativa(pergunta,rs); assert esperado.lower() in ext.lower(),(pergunta,ext)
# conta preservada
assert any("1.080" in x for x in z._template_calculo("plano de internet 500 mega ipatinga",[R("Plano","https://x.example/p","Plano fibra R$ 90,00 por mes")]))
assert any("309,54" in x for x in z._template_calculo("porcelanato banheiro seis metros",[R("Loja","https://x.example/p","Porcelanato R$ 46,90 por metro quadrado")]))
assert any("11.196,25" in x for x in z._template_calculo("poupanca ou cdb reserva",[R("Banco","https://x.example/c","CDB rende 14,50% ao ano do CDI com imposto")]))
# AVANCO falhas 3,6,15,16,18: snippet bom + pagina boilerplate nao apaga sintese
falhas=[
 ("agua com limao em jejum emagrece desintoxica evidencia medica","nao ha evidencia"),
 ("fone bluetooth treinar bateria suor avaliacao ate trezentos reais","bateria de 30 horas"),
 ("documento renovar orgao governo passo a passo documentos exigidos cnh","exame medico"),
 ("noticia economia hoje materia principal numero importa selic inflacao","inflacao"),
 ("placar tabela campeonato brasileirao classificacao quem ganhou gol","classificacao")]
for pergunta,esperado in falhas:
 rs=[R("Fonte","https://x.example/1",f"Apuracao do tema: {esperado} consta no trecho real publicado pela fonte confiavel. O texto tambem explica o contexto completo para o Danilo decidir informado.",pag="Menu entrar assine newsletter cookie publicidade leia mais clique aqui todos os direitos reservados.")]
 ext=z._sintese_extrativa(pergunta,rs); assert esperado.lower() in ext.lower(),(pergunta,ext)
# 14 farmacia sem fonte nao zera; parafrase remedio madrugada rota+consulta
r=z._rank_resultados("farmacia plantao perto madrugada endereco telefone",[R("Farmacia plantao","https://f.example/1","Farmacia de plantao aberta madrugada endereco telefone horario")])
assert r,r
assert z._pedido_pesquisa_longo("preciso remedio madrugada farmacia aberta ipatinga")
assert any("ipatinga" in q for q in z._consultas_intencao("preciso remedio madrugada aqui perto"))
# parafrase pix curta rota pesquisa + BCB semeado
assert z._pedido_pesquisa_longo("pagar encostando celular maquininha roubaram")
orig=(z._tavily_resultados,z._bing_resultados,z._web_gratis_resultados)
try:
 z._tavily_resultados=lambda *a,**k:[]
 z._bing_resultados=lambda *a,**k:[R("Pix noticia","https://news.example/p","pix aproximacao limite roubo celular maquininha")]
 z._web_gratis_resultados=lambda *a,**k:[]
 r=z._buscar_rank("como funciona pagar encostando o celular na maquininha e se roubarem")
 assert any("bcb.gov.br" in x["url"] for x in r),r
 # 7 timeout: provedor lento nao segura >11s busca
 z._bing_resultados=lambda *a,**k:(time.sleep(20),[])[1]
 t0=time.time(); z._buscar_rank("dolar vai cair juros estados unidos federal reserve noticia")
 assert time.time()-t0<11.5,time.time()-t0
 # pesquisa tema falho extrativa dispensa LLM (timeout7/titulos)
 z._buscar_rank_orig=z._buscar_rank
 z._buscar_rank=lambda t:[R("Fed","https://x.example/fed","Federal Reserve manteve juros e o dolar reagiu no cambio frente ao real hoje. A decisao ja aconteceu e previsao de corte futuro segue incerta no mercado.")]
 z._enriquecer_resultados=lambda rs,t="":rs
 z._llm_diag=lambda *a,**k:(_ for _ in ()).throw(AssertionError("LLM nao devia chamar"))
 out=z._pesquisa_agente("Zeus busca noticia juros estados unidos dolar vai cair banco central americano corte explica ligacao real previsao")
 assert "Federal Reserve" in out["resposta"] and "https://x.example/fed" in out["resposta"],out
finally:
 z._tavily_resultados,z._bing_resultados,z._web_gratis_resultados=orig
 if hasattr(z,"_buscar_rank_orig"): z._buscar_rank=z._buscar_rank_orig
assert "129" in open(os.path.join(os.path.dirname(__file__),"..","zeus-v35.html")).read()
assert "v=129" in open(os.path.join(os.path.dirname(__file__),"..","app.py")).read()
print("reteste16 sintese129 trava-regressao OK")
