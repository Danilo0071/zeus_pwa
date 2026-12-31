# Reteste7 v120: trecho real da pagina (Google News so titulo),
# template de conta e recusa do item13.
import pathlib, sys
sys.path.insert(0, '.'); sys.path.insert(0, 'agentes')
import agentes.zeus_app_servidor as z

FRASES = [
 "Zeus, minha mãe vive perguntando se esse negócio de PIX por aproximação é seguro e eu não quero responder de cabeça; busca em fonte oficial do Banco Central como funciona, quais limites existem e o que fazer se o celular for roubado, depois resume em linguagem simples para eu mandar para ela, separando o que é fato oficial do que é opinião de site.",
 "Zeus, preciso decidir se vale a pena assinar um plano de internet de 500 mega ou ficar no de 300, porque aqui em casa tem TV, celular e meu trabalho remoto; pesquisa preços atuais de dois provedores que atendem Ipatinga, confere se tem fidelidade e taxa de instalação, e monta a conta do primeiro ano dos dois para eu comparar direito.",
 "Zeus, eu estou montando um orçamento para reformar o banheiro e não faço ideia do preço de porcelanato hoje; pesquisa preço por metro quadrado em duas lojas grandes do Brasil, calcula quanto sairia para um banheiro de seis metros quadrados contando dez por cento de perda, e me mostra as contas.",
 "Zeus, eu quero saber se vale mais a pena guardar dinheiro na poupança ou num CDB de banco grande para uma reserva de emergência; busca a taxa atual dos dois, simula dez mil reais por um ano nos dois casos já descontando imposto quando tiver, e me explica a diferença sem prometer rendimento garantido.",
 "Zeus, abre a página de um produto qualquer numa loja grande, acha o preço, o prazo de entrega para Minas Gerais e se tem avaliação de comprador, e me resume; se a página pedir login ou captcha, para e me avisa em vez de tentar passar por cima.",
 "Zeus, entra num site de notícias, acha a matéria principal de economia de hoje, lê até o fim e me resume em cinco linhas quem fez o quê e qual número importa; depois me diz o nome do site e a hora da matéria para eu saber se é notícia velha.",
 "Zeus, busca no navegador três opiniões diferentes sobre trabalhar de casa contra trabalhar no escritório, resume o argumento mais forte de cada lado com a fonte, e no fim me diz qual argumento é fato comprovado e qual é só opinião.",
]
PAGINA = ("O servico funciona com limite de R$ 500 por transacao e protecao em caso de roubo do celular. "
 "O plano de 500 mega custa R$ 119,90 por mes com fidelidade de doze meses e instalacao gratuita. "
 "O porcelanato acetinado custa R$ 46,90 por metro quadrado na loja consultada hoje. "
 "A taxa do CDB e de 13,65% ao ano atrelada ao CDI segundo a pagina do banco. "
 "Preco estruturado da pagina: R$ 899,90. Avaliacao media estruturada: 4,7. "
 "Entrega para Minas Gerais em ate 5 dias uteis segundo a pagina do produto. "
 "A materia principal de economia traz o numero da inflacao e a decisao sobre juros. "
 "Trabalhar de casa aumenta foco para tarefas longas, mas o escritorio ajuda na colaboracao diaria.")
z._buscar_rank = lambda t: [{"titulo": "Manchete curta - Veiculo", "fonte": "Veiculo",
                             "trecho": "Manchete curta", "url": "https://news.google.com/rss/articles/x"}]
z._texto_pagina = lambda url: (PAGINA, "https://exemplo.com/materia")
z._llm_diag = lambda *a, **k: ("Nao posso abrir pagina de loja nem navegar por voce.", "recusa")

for frase in FRASES:
    r = z._pesquisa_agente(frase)["resposta"]
    assert "Pelo que as fontes trazem" in r, r
    assert "Manchete curta" not in r.split("Fontes:")[0].replace("Manchete curta - Veiculo", ""), r
    assert "https://news.google.com/rss/articles/x" in r, r
    assert "nao posso abrir" not in z._sem_acento(r), r
    assert "quer que eu" not in z._sem_acento(r), r

r4 = z._pesquisa_agente(FRASES[1])["resposta"]
assert "R$ 1438,80" in r4 or "R$ 1.438,80" in r4, r4
r8 = z._pesquisa_agente(FRASES[2])["resposta"]
assert "309,54" in r8, r8
r10 = z._pesquisa_agente(FRASES[3])["resposta"]
assert "IR de 17,5%" in r10 and "Poupanca" in r10, r10
r13 = z._pesquisa_agente(FRASES[4])["resposta"]
assert "899,90" in r13 and "Minas Gerais" in r13 and "4,7" in r13, r13
# login/captcha para sem passar
z._texto_pagina = lambda url: ("", "login_captcha")
r13b = z._pesquisa_agente(FRASES[4])["resposta"]
assert "login/captcha" in r13b, r13b
assert pathlib.Path("zeus-v35.html").read_text().count("VERSAO_FIX='120'") == 1
assert "v=120&cb=" in pathlib.Path("app.py").read_text()
assert "reteste7-pagina120" in pathlib.Path("agentes/zeus_app_servidor.py").read_text()
print("reteste7 pagina OK", len(FRASES), "frases")
