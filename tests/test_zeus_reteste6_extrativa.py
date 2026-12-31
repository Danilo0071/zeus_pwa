# Reteste6 v119: sintese extrativa quando LLM falha/demora.
import pathlib, sys
sys.path.insert(0, '.')
sys.path.insert(0, 'agentes')
import agentes.zeus_app_servidor as z

FRASES = [
 "Zeus, minha mãe vive perguntando se esse negócio de PIX por aproximação é seguro e eu não quero responder de cabeça; busca em fonte oficial do Banco Central como funciona, quais limites existem e o que fazer se o celular for roubado, depois resume em linguagem simples para eu mandar para ela, separando o que é fato oficial do que é opinião de site.",
 "Zeus, preciso decidir se vale a pena assinar um plano de internet de 500 mega ou ficar no de 300, porque aqui em casa tem TV, celular e meu trabalho remoto; pesquisa preços atuais de dois provedores que atendem Ipatinga, confere se tem fidelidade e taxa de instalação, e monta a conta do primeiro ano dos dois para eu comparar direito.",
 "Zeus, eu quero comprar um fone bluetooth para treinar, mas já perdi dinheiro com fone que cai da orelha e bateria que não dura; pesquisa três modelos até trezentos reais, compara bateria, resistência a suor e avaliação de quem comprou, e me recomenda um explicando o porquê, com link das fontes.",
 "Zeus, eu quero saber se vale mais a pena guardar dinheiro na poupança ou num CDB de banco grande para uma reserva de emergência; busca a taxa atual dos dois, simula dez mil reais por um ano nos dois casos já descontando imposto quando tiver, e me explica a diferença sem prometer rendimento garantido.",
 "Zeus, abre a página oficial de um órgão do governo que fala de documento, acha o passo a passo para renovar e me lista os documentos exigidos na ordem; se a página tiver mudado e o passo não existir mais, me diz isso em vez de inventar o caminho.",
 "Zeus, entra num site de notícias, acha a matéria principal de economia de hoje, lê até o fim e me resume em cinco linhas quem fez o quê e qual número importa; depois me diz o nome do site e a hora da matéria para eu saber se é notícia velha.",
 "Zeus, busca no navegador três opiniões diferentes sobre trabalhar de casa contra trabalhar no escritório, resume o argumento mais forte de cada lado com a fonte, e no fim me diz qual argumento é fato comprovado e qual é só opinião.",
 "Zeus, me ajuda a entender se esse papo de que o dólar vai cair porque o banco central americano cortou juros faz sentido; busca a notícia mais recente sobre juros nos Estados Unidos, explica a ligação com o dólar e com o real em linguagem simples, e separa o que já aconteceu do que é previsão.",
 "Zeus, pesquisa o placar e a tabela do campeonato que está rolando, confere em dois sites esportivos se o resultado bate, e me diz quem ganhou, quem fez gol e como ficou a posição na tabela, sem chutar se o jogo ainda não acabou.",
]
FONTES = [
 {"titulo": "Fonte oficial do assunto", "fonte": "Veiculo A",
  "trecho": "O servico funciona com limite definido pela instituicao e protecao em caso de roubo do celular. O usuario deve bloquear o aparelho e avisar o banco imediatamente.",
  "url": "https://exemplo.com/fonte-a"},
 {"titulo": "Comparativo de opcoes", "fonte": "Veiculo B",
  "trecho": "A opcao mais completa custa R$ 99,90 por mes com fidelidade de doze meses. A alternativa simples nao cobra taxa de instalacao segundo a pagina consultada.",
  "url": "https://exemplo.com/fonte-b"},
]
chamadas = []
z._buscar_rank = lambda t: [dict(f) for f in FONTES]
def llm_falha(prompt, tokens=120, classe=None, meta=None):
    chamadas.append((tokens, classe))
    return "", "timeout"
z._llm_diag = llm_falha
z._texto_pagina = lambda url: ("", "")  # v120: sem rede no teste

for frase in FRASES:
    chamadas.clear()
    r = z._pesquisa_agente(frase)["resposta"]
    assert chamadas == [(450, "pesquisa")], (frase[:40], chamadas)
    assert "Pelo que as fontes trazem" in r, r
    assert "limite definido" in r or "R$ 99,90" in r, r
    assert "https://exemplo.com/fonte-a" in r, r
    assert "nao confirmei" in z._sem_acento(r), r
    assert "quer que eu" not in z._sem_acento(r), r
    assert "nao consegui montar" not in z._sem_acento(r), r

assert z._prazo_classe_s("pesquisa") == 12.0
assert z._classe_llm("x", "pesquisa") == "pesquisa"
assert pathlib.Path("zeus-v35.html").read_text().count("VERSAO_FIX='124'") == 1
assert "v=124&cb=" in pathlib.Path("app.py").read_text()
assert "reteste11-prioridade124" in pathlib.Path("agentes/zeus_app_servidor.py").read_text()
print("reteste6 extrativa OK", len(FRASES), "frases")
