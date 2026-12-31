import os,sys,time
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z
def R(t,u,tr): return {"titulo":t,"url":u,"fonte":u.split("/")[2],"trecho":tr}
# frases exatas itens 6,9,13,15,16: trecho real/longo vira sintese, nao titulo
casos=[
 ("pesquisa tres fone bluetooth treinar bateria suor avaliacao ate trezentos reais",
  [R("Fone X","https://loja.example/x","O fone bluetooth para treino tem bateria de 30 horas com o estojo e resistencia IPX5 contra suor. "*2+"Custa R$ 249,00 e compradores elogiam que nao cai da orelha durante a corrida."),
   R("Fone Y","https://loja2.example/y","Este fone bluetooth de academia entrega 24 horas de bateria total e protecao IPX4 contra respingos de suor. Sai por R$ 199,00, com avaliacao media alta de quem treina todo dia.")],"bateria"),
 ("beneficio novo mei governo link golpe fonte oficial",
  [R("MEI gov","https://www.gov.br/mei","O governo nao liberou beneficio novo para MEI por link de mensagem, segundo a pagina oficial do empreendedor. Pedido para clicar em link e informar dados e sinal classico de golpe contra o MEI.")],"golpe"),
 ("abre pagina produto loja grande preco entrega minas gerais avaliacao comprador",
  [R("Produto Loja","https://loja.example/p","O produto esta anunciado por R$ 899,00 na loja grande, com entrega estimada para Minas Gerais em ate cinco dias uteis. A avaliacao media dos compradores e 4,7 de 5, com muitos comentarios sobre a entrega.")],"R$ 899"),
 ("pagina oficial orgao governo documento renovar passo a passo documentos exigidos",
  [R("Renovar CNH","https://www.gov.br/cnh","Para renovar o documento, o passo a passo oficial pede documento de identidade com foto e comprovante de residencia atualizado. Depois o condutor faz o exame medico obrigatorio e aguarda a emissao do novo documento pelo orgao.")],"exame medico"),
 ("site noticias materia principal economia hoje resume numero importa",
  [R("Economia hoje","https://jornal.example/e","A materia principal de economia de hoje mostra a inflacao acumulada em 4,5% no ano, numero que importa para juros e precos. O governo anunciou a medida nesta manha e o mercado reagiu com o dolar em queda no fechamento do dia.")],"inflacao"),
]
for pergunta,rs,esperado in casos:
    ext=z._sintese_extrativa(pergunta,rs)
    assert esperado.lower() in ext.lower() and len(ext)>120,(pergunta,ext)
# item1: comparacao 3 precos completa
rs=[R("Roteador A Wi-Fi 6","https://a.example/1","Roteador Wi-Fi 6 com MU-MIMO e portas gigabit por R$ 349,00 para casa terrea grande."),
    R("Roteador B Wi-Fi 6","https://b.example/2","Roteador Wi-Fi 6 com MU-MIMO e portas gigabit por R$ 279,00, alcance bom no quarto."),
    R("Roteador C Wi-Fi 6","https://c.example/3","Roteador Wi-Fi 6 com MU-MIMO e portas gigabit por R$ 429,00, modelo mais caro da lista.")]
ext=z._sintese_extrativa("roteador wi-fi 6 preco mu-mimo portas gigabit compara casa terrea",rs)
assert all(x in ext for x in ("R$ 279,00","R$ 349,00","R$ 429,00")),ext
# item2 + parafrase Pix sem palavra pix: consulta oficial BCB e BCB sobe no rank
assert any("bcb.gov.br" in q for q in z._consultas_intencao("como funciona pagar encostando o celular na maquininha, e se roubarem meu celular"))
rank=z._rank_resultados("pagar encostando o celular na maquininha pix limite roubo",
 [R("Fim limite Pix","https://news.example/pix","Fim do limite pix por aproximacao roubo celular maquininha encostando"),
  R("Pix aproximacao","https://www.bcb.gov.br/pix","Pix por aproximacao limite seguranca; em roubo do celular bloqueie e avise o banco.")])
assert "bcb.gov.br" in rank[0]["url"],rank
# farmacia cidade errada fora; Ipatinga fica (exata + parafrase)
rank=z._rank_resultados("preciso remedio madrugada farmacia aberta ipatinga endereco telefone",
 [R("Plantao Mariana","https://portal.example/m","Farmacia de plantao em Mariana aberta de madrugada endereco telefone horario"),
  R("Farmacia Ipatinga 24h","https://farma.example/i","Farmacia 24 horas em Ipatinga aberta de madrugada, endereco e telefone no site oficial da rede.")])
assert len(rank)==1 and "Ipatinga" in rank[0]["titulo"],rank
# 7/18 timeout: extrativa boa dispensa LLM; busca paralela nao soma timeouts
orig_busca,orig_llm,orig_enr=z._buscar_rank,z._llm_diag,z._enriquecer_resultados
try:
    z._buscar_rank=lambda t: rs
    z._enriquecer_resultados=lambda r:r
    z._llm_diag=lambda *a,**k: (_ for _ in ()).throw(AssertionError("LLM nao devia ser chamado"))
    t0=time.time(); r=z._pesquisa_agente("Zeus, pesquisa tres roteadores Wi-Fi 6 vendidos no Brasil, compara preco, portas gigabit e MU-MIMO, com fonte de cada preco")
    assert time.time()-t0<5 and r["resposta"].count("https://")>=3,r
finally:
    z._buscar_rank,z._llm_diag,z._enriquecer_resultados=orig_busca,orig_llm,orig_enr
assert "127" in open(os.path.join(os.path.dirname(__file__),"..","zeus-v35.html")).read()
print("reteste14 sintese OK")
