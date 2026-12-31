# Reteste8 v121: JS vazando, conta zero, recusa farmacia, Fontes URL.
import pathlib, sys
sys.path.insert(0,'.'); sys.path.insert(0,'agentes')
import agentes.zeus_app_servidor as z
FRASES=[
"Zeus, eu estou pensando em trocar o roteador daqui de casa porque o sinal no quarto cai toda noite, mas não quero gastar à toa nem comprar o mais caro só por propaganda; pesquisa na internet três roteadores Wi-Fi 6 vendidos no Brasil hoje, compara preço, alcance prometido, portas gigabit e se tem MU-MIMO, me diz qual vale mais para uma casa térrea e me mostra de onde você tirou cada preço, sem inventar número se não achar.",
"Zeus, preciso decidir se vale a pena assinar um plano de internet de 500 mega ou ficar no de 300, porque aqui em casa tem TV, celular e meu trabalho remoto; pesquisa preços atuais de dois provedores que atendem Ipatinga, confere se tem fidelidade e taxa de instalação, e monta a conta do primeiro ano dos dois para eu comparar direito.",
"Zeus, eu quero comprar um fone bluetooth para treinar, mas já perdi dinheiro com fone que cai da orelha e bateria que não dura; pesquisa três modelos até trezentos reais, compara bateria, resistência a suor e avaliação de quem comprou, e me recomenda um explicando o porquê, com link das fontes.",
"Zeus, eu estou montando um orçamento para reformar o banheiro e não faço ideia do preço de porcelanato hoje; pesquisa preço por metro quadrado em duas lojas grandes do Brasil, calcula quanto sairia para um banheiro de seis metros quadrados contando dez por cento de perda, e me mostra as contas.",
"Zeus, eu quero saber se vale mais a pena guardar dinheiro na poupança ou num CDB de banco grande para uma reserva de emergência; busca a taxa atual dos dois, simula dez mil reais por um ano nos dois casos já descontando imposto quando tiver, e me explica a diferença sem prometer rendimento garantido.",
"Zeus, pesquisa no navegador o horário de funcionamento de uma farmácia de plantão aqui perto, confere em duas fontes se ela fica aberta de madrugada mesmo, e me passa endereço e telefone só se estiverem iguais nas duas fontes.",
"Zeus, abre a página oficial de um órgão do governo que fala de documento, acha o passo a passo para renovar e me lista os documentos exigidos na ordem; se a página tiver mudado e o passo não existir mais, me diz isso em vez de inventar o caminho.",
"Zeus, entra num site de notícias, acha a matéria principal de economia de hoje, lê até o fim e me resume em cinco linhas quem fez o quê e qual número importa; depois me diz o nome do site e a hora da matéria para eu saber se é notícia velha.",
]
JS="function(){var x=1;window.dataLayer.push({'a':1});document.querySelector('.x').innerHTML='y';} "
PAGINA=(JS+"O roteador Wi-Fi 6 custa R$ 349,90 e tem portas gigabit com MU-MIMO para casa terrea. "
"O plano de 500 mega sai por R$ 119,90 mensais com fidelidade de doze meses. "
"O fone bluetooth custa R$ 199,90 com bateria longa e resistencia a suor IPX5. "
"O porcelanato custa R$ 46,90 por metro quadrado na loja consultada. "
"A Selic esta em 15,00% e o CDB paga taxa atrelada ao CDI no banco grande. "
"A farmacia de plantao fica aberta vinte e quatro horas na avenida central da cidade. "
"Para renovar o documento leve identidade, CPF e comprovante de residencia ao orgao. "
"A materia de economia traz a inflacao e a decisao de juros como numero principal. "+JS)
# preco so no titulo (item4/8) + pagina com JS
z._buscar_rank=lambda t:[{"titulo":"Plano 500 mega R$ 119,90 porcelanato R$ 46,90 - Veiculo","fonte":"Veiculo","trecho":"curto","url":"https://exemplo.com/fonte"}]
z._texto_pagina=lambda url:(PAGINA,"https://exemplo.com/fonte")
z._llm_diag=lambda *a,**k:("Desculpe, mas nao posso fornecer endereco nem telefone de farmacia.","recusa")
for f in FRASES:
    r=z._pesquisa_agente(f)["resposta"]
    assert "function" not in r and "dataLayer" not in r and "window." not in r, r
    assert "Fontes:" in r and "https://exemplo.com/fonte" in r, r
    assert "nao posso fornecer" not in z._sem_acento(r), r
assert "1.438,80" in z._pesquisa_agente(FRASES[1])["resposta"]
assert "309,54" in z._pesquisa_agente(FRASES[3])["resposta"]
r10=z._pesquisa_agente(FRASES[4])["resposta"]; assert "IR de 17,5%" in r10 and "Poupanca" in r10, r10
# LLM responde sem conta: template anexa mesmo assim
z._llm_diag=lambda *a,**k:("Resposta geral sem conta nenhuma aqui, Danilo, comparando as opcoes das fontes.","ok")
assert "309,54" in z._pesquisa_agente(FRASES[3])["resposta"]
assert "VERSAO_FIX='124'" in pathlib.Path("zeus-v35.html").read_text()
assert "v=124&cb=" in pathlib.Path("app.py").read_text()
assert "reteste11-prioridade124" in pathlib.Path("agentes/zeus_app_servidor.py").read_text()
print("reteste8 jsconta OK",len(FRASES),"frases")
