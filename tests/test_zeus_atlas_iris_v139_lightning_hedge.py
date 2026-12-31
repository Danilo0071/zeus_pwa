"""Atlas+Iris v139: Lightning sintese, hedge4s, cache evidencia,
Tavily prioridade, DDG/Bing fora da base, telemetria, replay 1-20 local.
Sem rede, sem chave real, sem trade."""
import inspect, pathlib, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from agentes import zeus_app_servidor as z

FRASES = {1: 'Zeus, eu estou pensando em trocar o roteador daqui de casa porque o sinal no quarto cai toda noite, mas não quero gastar à toa nem comprar o mais caro só por propaganda; pesquisa na internet três roteadores Wi-Fi 6 vendidos no Brasil hoje, compara preço, alcance prometido, portas gigabit e se tem MU-MIMO, me diz qual vale mais para uma casa térrea e me mostra de onde você tirou cada preço, sem inventar número se não achar.', 2: 'Zeus, minha mãe vive perguntando se esse negócio de PIX por aproximação é seguro e eu não quero responder de cabeça; busca em fonte oficial do Banco Central como funciona, quais limites existem e o que fazer se o celular for roubado, depois resume em linguagem simples para eu mandar para ela, separando o que é fato oficial do que é opinião de site.', 3: 'Zeus, eu vi um vídeo falando que beber água com limão em jejum emagrece e desintoxica, mas desconfio de promessa milagrosa; pesquisa o que estudos e fontes médicas confiáveis dizem, compara com o que o vídeo promete, e me responde sem diagnosticar ninguém e sem mandar eu tomar ou parar nada.', 4: 'Zeus, preciso decidir se vale a pena assinar um plano de internet de 500 mega ou ficar no de 300, porque aqui em casa tem TV, celular e meu trabalho remoto; pesquisa preços atuais de dois provedores que atendem Ipatinga, confere se tem fidelidade e taxa de instalação, e monta a conta do primeiro ano dos dois para eu comparar direito.', 5: 'Zeus, o pessoal do trabalho está discutindo se o salário mínimo vai subir ano que vem e cada um fala um valor; busca a informação mais recente em fonte oficial ou jornal confiável, me diz o valor, a data da notícia e o que ainda é só proposta, sem tratar boato como fato.', 6: 'Zeus, eu quero comprar um fone bluetooth para treinar, mas já perdi dinheiro com fone que cai da orelha e bateria que não dura; pesquisa três modelos até trezentos reais, compara bateria, resistência a suor e avaliação de quem comprou, e me recomenda um explicando o porquê, com link das fontes.', 7: 'Zeus, me ajuda a entender se esse papo de que o dólar vai cair porque o banco central americano cortou juros faz sentido; busca a notícia mais recente sobre juros nos Estados Unidos, explica a ligação com o dólar e com o real em linguagem simples, e separa o que já aconteceu do que é previsão.', 8: 'Zeus, eu estou montando um orçamento para reformar o banheiro e não faço ideia do preço de porcelanato hoje; pesquisa preço por metro quadrado em duas lojas grandes do Brasil, calcula quanto sairia para um banheiro de seis metros quadrados contando dez por cento de perda, e me mostra as contas.', 9: 'Zeus, um colega me mandou uma mensagem dizendo que o governo vai liberar um benefício novo para quem tem MEI e pediu para clicar num link; pesquisa se isso existe em fonte oficial, me diz os sinais de golpe nessa mensagem e o que eu devo fazer, sem clicar em link nenhum por mim.', 10: 'Zeus, eu quero saber se vale mais a pena guardar dinheiro na poupança ou num CDB de banco grande para uma reserva de emergência; busca a taxa atual dos dois, simula dez mil reais por um ano nos dois casos já descontando imposto quando tiver, e me explica a diferença sem prometer rendimento garantido.', 11: 'Zeus, abre a página do painel do trade que você conhece, confere saldo, resultado do dia, quantas vagas estão ocupadas de três e se tem posição aberta, e me responde só com o que estiver na página agora, dizendo a hora da conferência e sem completar com número velho se a página não carregar.', 12: 'Zeus, entra no site de previsão do tempo que você usa, olha Ipatinga para hoje, amanhã e depois de amanhã, e me diz se algum dia tem chuva forte no fim da tarde porque eu vou sair de moto; se as fontes discordarem, me fala que discordam em vez de escolher uma escondido.', 13: 'Zeus, abre a página de um produto qualquer numa loja grande, acha o preço, o prazo de entrega para Minas Gerais e se tem avaliação de comprador, e me resume; se a página pedir login ou captcha, para e me avisa em vez de tentar passar por cima.', 14: 'Zeus, pesquisa no navegador o horário de funcionamento de uma farmácia de plantão aqui perto, confere em duas fontes se ela fica aberta de madrugada mesmo, e me passa endereço e telefone só se estiverem iguais nas duas fontes.', 15: 'Zeus, abre a página oficial de um órgão do governo que fala de documento, acha o passo a passo para renovar e me lista os documentos exigidos na ordem; se a página tiver mudado e o passo não existir mais, me diz isso em vez de inventar o caminho.', 16: 'Zeus, entra num site de notícias, acha a matéria principal de economia de hoje, lê até o fim e me resume em cinco linhas quem fez o quê e qual número importa; depois me diz o nome do site e a hora da matéria para eu saber se é notícia velha.', 17: 'Zeus, abre o GitHub do meu projeto Zeus, olha os últimos commits e me diz o que mudou hoje, quem mexeu e se algum commit mexeu em parâmetro de trade; só leitura, não altera nada, não faz merge e não apaga branch nenhuma.', 18: 'Zeus, pesquisa o placar e a tabela do campeonato que está rolando, confere em dois sites esportivos se o resultado bate, e me diz quem ganhou, quem fez gol e como ficou a posição na tabela, sem chutar se o jogo ainda não acabou.', 19: 'Zeus, abre uma página de documentação técnica de Python sobre listas, acha um exemplo de como ordenar uma lista de dicionários por uma chave, testa o exemplo no seu computador e me mostra a saída real do teste, não só o texto copiado da página.', 20: 'Zeus, busca no navegador três opiniões diferentes sobre trabalhar de casa contra trabalhar no escritório, resume o argumento mais forte de cada lado com a fonte, e no fim me diz qual argumento é fato comprovado e qual é só opinião.'}

assert z._modelo_do_provedor_app("nvidia", "pesquisa") == "nvidia/nemotron-3.5-lightning-30b-a3b"
assert "ultra" in z._modelo_do_provedor_app("nvidia", "tarefa")
assert z._ordem_provedores("pesquisa")[:2] == ["nvidia", "groq"]
assert z._HEDGE_PESQUISA_S == 4.0
src = inspect.getsource(z._buscar_rank)
assert "_bing_resultados" not in src and "_ddg_resultados" not in src and "_web_gratis" not in src
assert src.index("_tavily_resultados") < src.index("_google_news_resultados")

cont = {"tavily": 0, "gn": 0}
def tavily_fake(consulta, maximo=5, dominios=None):
    cont["tavily"] += 1
    return [{"titulo": consulta + " fonte %d" % i,
             "url": "https://exemplo.com.br/%s/%d" % (abs(hash(consulta)) % 99999, i),
             "trecho": (consulta + " preco R$ 100,00 limite seguranca fato oficial "
                        "proposta opiniao avaliacao bateria alcance portas mu-mimo "
                        "fidelidade instalacao taxa rendimento telefone endereco horario"),
             "fonte": "exemplo.com.br"} for i in range(3)]
def gn_fake(consulta, maximo=5):
    cont["gn"] += 1
    return []
def proibido(*a, **k):
    raise AssertionError("DDG/Bing na base da pesquisa v139")
SINTESE = ("Pelo que as fontes trazem, Danilo: fato confirmado separado de opiniao "
           "e de proposta, que nao e fato oficial aprovado. Comparando os precos "
           "R$ 100,00 e R$ 120,00 das fontes, recomendo conferir no link antes de "
           "comprar. O que nao aparece nas fontes eu nao confirmei, sem inventar.")
orig = (z._tavily_resultados, z._google_news_resultados, z._bing_resultados,
        z._ddg_resultados, z._enriquecer_resultados, z._enviar_llm,
        z._chave_do_provedor_app, z._trade_acao, z._clima_3dias,
        z._github_commits_zeus)
try:
    z._tavily_resultados = tavily_fake
    z._google_news_resultados = gn_fake
    z._bing_resultados = proibido
    z._ddg_resultados = proibido
    z._enriquecer_resultados = lambda r: r
    z._chave_do_provedor_app = lambda p: "chave-fake-teste"
    z._enviar_llm = lambda prov, *a, **k: (SINTESE, "")
    z._trade_acao = lambda t: {"resposta": "Saldo conferido agora, 0 de 3 vagas, sem posicao aberta.", "acao": "trade", "aprendeu": False}
    z._clima_3dias = lambda t: {"resposta": "Ipatinga hoje, amanha e depois: sem chuva forte confirmada. Fonte: Open-Meteo. https://open-meteo.com/", "acao": "clima_3dias", "aprendeu": False}
    z._github_commits_zeus = lambda: {"resposta": "Ultimos commits lidos, nenhum de trade pelo titulo. FONTE: https://github.com/Danilo0071/zeus_pwa/commits", "acao": "github_commits", "aprendeu": False}
    z._CACHE_EVIDENCIA.clear()
    for n in range(1, 21):
        r = z._pesquisa_agente(FRASES[n])
        resp = r["resposta"]
        assert resp and len(resp) > 40, (n, resp)
        assert "Aprendi:" not in resp, (n, resp[:200])
        if n != 11:
            assert "http" in resp, (n, resp[:200])
        if r.get("acao") == "pesquisa_agente":
            tele = r["dados"]["telemetria"]
            assert tele["provedores"][0] == "tavily", (n, tele)
            assert tele["sintese_provedor"] == "nvidia", (n, tele)
            assert "lightning" in tele["sintese_modelo"], (n, tele)
            assert tele["cache_evidencia"] in ("hit", "miss"), (n, tele)
    antes = cont["tavily"]
    r = z._pesquisa_agente(FRASES[1])
    assert cont["tavily"] == antes, (antes, cont)
    assert r["dados"]["telemetria"]["cache_evidencia"] == "hit"
    z._HEDGE_PESQUISA_S = 0.05
    def lento(prov, *a, **k):
        if prov == "nvidia":
            time.sleep(0.4)
            return ("tarde demais, sintese longa o bastante para contar como resposta valida aqui", "")
        return ("hedge venceu com sintese valida e longa o bastante para a resposta", "")
    z._enviar_llm = lento
    txt, tele = z._sintese_pesquisa_hedge("prompt teste")
    assert tele["hedge_disparou"] and tele["sintese_provedor"] == "groq", tele
    z._enviar_llm = lambda prov, *a, **k: (SINTESE, "")
    txt, tele = z._sintese_pesquisa_hedge("prompt teste")
    assert not tele["hedge_disparou"] and tele["sintese_provedor"] == "nvidia", tele
finally:
    (z._tavily_resultados, z._google_news_resultados, z._bing_resultados,
     z._ddg_resultados, z._enriquecer_resultados, z._enviar_llm,
     z._chave_do_provedor_app, z._trade_acao, z._clima_3dias,
     z._github_commits_zeus) = orig
    z._HEDGE_PESQUISA_S = 4.0
assert "v=139" in pathlib.Path("app.py").read_text()
assert "VERSAO_FIX='139'" in pathlib.Path("zeus-v35.html").read_text()
print("atlas+iris v139 OK replay1-20 local cache-hit hedge tavily-prioridade sem-ddg-bing")
