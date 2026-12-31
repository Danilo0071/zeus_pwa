import os,sys
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z
def R(t,u,tr): return {"titulo":t,"url":u,"fonte":u.split("/")[2],"trecho":tr}
# Replay item a item: v130 7/6/7, avancos 3/6, regressoes 5 P->E e
# 20 A->E. Preservado = LLM sintese nunca trocado; falho = LLM titulo.
preservados=[
 (1,"roteador wifi 6 preco alcance portas gigabit mu-mimo casa terrea",
  "Comparando os tres roteadores Wi-Fi 6: o primeiro custa R$ 299,00 com portas gigabit e MU-MIMO para casa terrea. O segundo custa R$ 399,00 com alcance maior, mas o preco nao compensa para o seu uso. Recomendo o primeiro pelo custo e confirmo cada preco nas fontes citadas."),
 (2,"pix aproximacao banco central limite celular roubado fato opiniao",
  "Pelo Banco Central, o Pix por aproximacao tem limite por transacao e exige desbloqueio do celular. Se o celular for roubado, bloqueie o aparelho e avise o banco imediatamente. Isso e fato oficial; opiniao de site sobre seguranca total eu nao confirmei."),
 (4,"plano internet 500 mega 300 mega ipatinga fidelidade instalacao primeiro ano",
  "O plano de 500 mega custa R$ 90,00 por mes em Ipatinga, com fidelidade citada na fonte. No primeiro ano, sem instalacao confirmada, sao R$ 1.080,00. O plano de 300 mega sai mais barato, mas a taxa de instalacao nao ficou confirmada nas fontes."),
 (5,"salario minimo proposta valor data noticia oficial",
  "A proposta mais recente citada para o salario minimo e R$ 1.741,00, ainda como proposta e nao valor oficial aprovado. A data da noticia importa porque o valor pode mudar no orcamento. Boato sem fonte oficial eu nao tratei como fato."),
 (8,"porcelanato preco metro quadrado banheiro seis metros perda conta",
  "O porcelanato achado custa R$ 46,90 por metro quadrado na loja citada. Para seis metros com dez por cento de perda, sao 6,6 metros quadrados. A conta fecha em R$ 309,54, sem incluir argamassa nem mao de obra."),
 (9,"beneficio mei governo link golpe oficial sinais",
  "Nao confirmei beneficio novo para MEI em fonte oficial do governo. Link pedindo clique e dado pessoal e sinal classico de golpe contra MEI. Nao clique, confira no gov.br e denuncie a mensagem recebida."),
 (10,"poupanca cdb dez mil um ano imposto taxa reserva emergencia",
  "No CDB simulado, R$ 10.000,00 por um ano renderam R$ 11.196,25 ja com imposto descontado. Na poupanca, o mesmo valor foi para R$ 10.616,78 sem imposto. Para reserva de emergencia, liquidez diaria importa tanto quanto a taxa."),
 (13,"produto loja grande preco entrega minas gerais avaliacao comprador",
  "O produto da loja grande custa R$ 899,00 na pagina conferida. A entrega para Minas Gerais e a avaliacao de comprador aparecem na pagina, sem prazo inventado. Se pedir login ou captcha, paro e aviso em vez de passar por cima."),
 (20,"home office escritorio opinioes argumento fato opiniao produtividade",
  "Quem defende home office cita produtividade e menos deslocamento como argumento forte. Quem defende escritorio cita colaboracao e cultura da empresa. Produtividade medida em estudo e fato parcial; preferencia pessoal continua sendo opiniao."),
]
for num,pergunta,llm in preservados:
    rs=[R("Fonte tema","https://x.example/%d"%num,
          "Trecho real sobre %s com detalhe verificavel suficiente para responder ao Danilo. Outro trecho confirma contexto, numero e limite sem inventar nada alem da fonte consultada hoje."%pergunta)]
    ext=z._sintese_extrativa(pergunta,rs)
    escolhido=z._escolher_candidato(pergunta,llm,ext,rs)
    assert escolhido==llm,(num,z._qualidade_candidato(pergunta,llm,rs),z._qualidade_candidato(pergunta,ext,rs),ext)
# Adversarial v130 5/20: snippet rico repetindo todos os termos nao
# pode derrubar sintese LLM que distingue proposta/oficial, fato/opiniao.
adversarial=[
 (5,preservados[3][1],preservados[3][2],"A proposta de salario minimo traz valor novo e data de vigencia segundo noticia oficial do governo. O valor da proposta de salario minimo ainda depende de aprovacao oficial e a data final nao foi fechada. Noticia oficial sobre salario minimo cita proposta, valor e data sem confirmar o numero definitivo."),
 (20,preservados[8][1],preservados[8][2],"Home office e escritorio geram opinioes opostas sobre produtividade, argumento, fato e opiniao no trabalho. Quem defende home office cita produtividade e quem defende escritorio cita colaboracao como argumento. Fato medido sobre produtividade nao encerra opinioes sobre home office nem escritorio."),
]
for num,pergunta,llm,trecho in adversarial:
    rs=[R("Fonte tema","https://x.example/%d"%num,trecho)]
    ext=z._sintese_extrativa(pergunta,rs)
    escolhido=z._escolher_candidato(pergunta,llm,ext,rs)
    assert escolhido==llm,(num,z._qualidade_candidato(pergunta,llm,rs),z._qualidade_candidato(pergunta,ext,rs),ext)
falhos=[
 (3,"agua limao jejum emagrece desintoxica evidencia medica","evidencia"),
 (6,"fone bluetooth treinar bateria suor avaliacao trezentos","bateria"),
 (7,"dolar juros estados unidos federal reserve corte previsao","juros"),
 (14,"farmacia plantao madrugada endereco telefone duas fontes","madrugada"),
 (15,"documento renovar governo passo documentos exigidos ordem","documentos"),
 (16,"noticia economia hoje materia principal numero site hora","economia"),
 (18,"placar tabela campeonato resultado gol posicao dois sites","tabela"),
]
for num,pergunta,esperado in falhos:
    rs=[R("Manchete tema","https://x.example/%d"%num,
          "O tema %s tem %s confirmado no trecho real da fonte com detalhe suficiente para responder. Tambem traz contexto adicional verificavel, numero e limite para decidir sem inventar nada."%(pergunta,esperado))]
    ext=z._sintese_extrativa(pergunta,rs)
    llm_titulo="Manchete tema\nOutra manchete do tema\nResumo indisponivel"
    escolhido=z._escolher_candidato(pergunta,llm_titulo,ext,rs)
    assert escolhido==ext and esperado in escolhido.lower(),(num,escolhido)
# deterministicos 11/12/17/19 fora do scorer e conta 4/8/10 intactos
assert z._template_calculo("plano de internet 500 mega",[R("P","https://x.example/p","plano R$ 90,00 mensal")])
assert "309,54" in " ".join(z._template_calculo("porcelanato banheiro",[R("P","https://x.example/p","porcelanato R$ 46,90 m2")]))
assert z._pedido_pesquisa_longo("como funciona pagar encostando o celular na maquininha se roubarem")
assert z._pedido_pesquisa_longo("preciso de remedio de madrugada aqui perto de casa hoje")
assert "132" in open(os.path.join(os.path.dirname(__file__),"..","zeus-v35.html")).read()
assert "atlas-v132" in open(os.path.join(os.path.dirname(__file__),"..","agentes","zeus_app_servidor.py")).read()
# Replay v131 7/8/5: avancos 5,7,14,20 (LLM especifico) preservados;
# regressoes 6 A->E e 13 P->E: LLM generico longo cobrindo termos,
# sem numero/recomendacao/distincao, NAO pode barrar extrativa rica.
genericos=[
 (6,"fone bluetooth treinar bateria suor avaliacao trezentos reais",
  "Para treinar, um fone bluetooth precisa aguentar suor e ter bateria boa para o treino inteiro. A avaliacao de quem treina ajuda a escolher dentro de trezentos reais. Vale conferir conforto, encaixe e garantia antes de decidir a compra do fone.",
  "O fone bluetooth para treinar custa R$ 249,90, tem 30 horas de bateria e protecao IPX5 contra suor. A avaliacao dos compradores e 4,7 e o encaixe seguro ajuda no treino sem cair da orelha durante a corrida."),
 (13,"produto loja grande preco entrega minas gerais avaliacao comprador",
  "Na loja grande, o produto aparece com preco na pagina e entrega para Minas Gerais. A avaliacao de comprador ajuda a saber se vale a pena pedir. Confira prazo, frete e troca antes de fechar a compra na loja.",
  "O produto na loja grande custa R$ 899,00 com entrega em 5 dias para Minas Gerais. A avaliacao de comprador e 4,8, com elogios a qualidade e reclamacoes pontuais de prazo de entrega na regiao."),
]
for num,pergunta,llm,trecho in genericos:
    rs=[R("Fonte tema","https://x.example/%d"%num,trecho)]
    ext=z._sintese_extrativa(pergunta,rs)
    escolhido=z._escolher_candidato(pergunta,llm,ext,rs)
    assert escolhido==ext,(num,z._qualidade_candidato(pergunta,llm,rs),z._qualidade_candidato(pergunta,ext,rs),ext)
especificos=[
 (7,"dolar juros estados unidos federal reserve corte previsao",
  "O dolar caiu 0,8% depois que o Federal Reserve sinalizou corte de juros nos Estados Unidos. A previsao do mercado e de novo corte, portanto o dolar pode seguir pressionado. Nao confirmei data oficial do proximo corte de juros.",
  "Dolar e juros nos Estados Unidos: Federal Reserve, corte e previsao dominam a noticia de hoje sobre dolar. Juros menores nos Estados Unidos reduzem atratividade do dolar segundo analistas de mercado financeiro internacional."),
 (14,"farmacia plantao madrugada endereco telefone duas fontes",
  "Nao confirmei uma farmacia de plantao de madrugada com endereco e telefone iguais em duas fontes. Uma fonte cita plantao ate 23 horas, outra nao traz telefone. Portanto nao vou inventar endereco nem telefone de farmacia.",
  "Farmacia de plantao na madrugada: endereco e telefone aparecem em duas fontes de plantao farmaceutico. Madrugada com farmacia aberta depende de escala municipal de plantao e endereco confirmado pela prefeitura local."),
]
for num,pergunta,llm,trecho in especificos:
    rs=[R("Fonte tema","https://x.example/%d"%num,trecho)]
    ext=z._sintese_extrativa(pergunta,rs)
    escolhido=z._escolher_candidato(pergunta,llm,ext,rs)
    assert escolhido==llm,(num,z._qualidade_candidato(pergunta,llm,rs),z._qualidade_candidato(pergunta,ext,rs),ext)
print("atlas v132 scorer OK preservados=9 avancos=5,7,14,20 regressoes=6,13 falhos=7")
