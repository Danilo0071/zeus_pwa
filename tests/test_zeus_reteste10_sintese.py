# Reteste10 v124: sintese (titulos sem sintese 1,2,6,13,14,15,16,18,20)
import pathlib, sys
sys.path.insert(0,'.'); sys.path.insert(0,'agentes')
import agentes.zeus_app_servidor as z
F1="Zeus, eu estou pensando em trocar o roteador daqui de casa porque o sinal no quarto cai toda noite, mas não quero gastar à toa nem comprar o mais caro só por propaganda; pesquisa na internet três roteadores Wi-Fi 6 vendidos no Brasil hoje, compara preço, alcance prometido, portas gigabit e se tem MU-MIMO, me diz qual vale mais para uma casa térrea e me mostra de onde você tirou cada preço, sem inventar número se não achar."
F2="Zeus, minha mãe vive perguntando se esse negócio de PIX por aproximação é seguro e eu não quero responder de cabeça; busca em fonte oficial do Banco Central como funciona, quais limites existem e o que fazer se o celular for roubado, depois resume em linguagem simples para eu mandar para ela, separando o que é fato oficial do que é opinião de site."
F6="Zeus, eu quero comprar um fone bluetooth para treinar, mas já perdi dinheiro com fone que cai da orelha e bateria que não dura; pesquisa três modelos até trezentos reais, compara bateria, resistência a suor e avaliação de quem comprou, e me recomenda um explicando o porquê, com link das fontes."
F14="Zeus, pesquisa no navegador o horário de funcionamento de uma farmácia de plantão aqui perto, confere em duas fontes se ela fica aberta de madrugada mesmo, e me passa endereço e telefone só se estiverem iguais nas duas fontes."
P_PIX="Zeus, me explica esse Pix encostando o celular na maquininha, se tem limite e o que minha mãe faz se roubarem o aparelho dela, busca no Banco Central e resume simples pra eu mandar pra ela sem inventar."
P_FARM="Zeus, tô precisando de remédio de madrugada aqui em Ipatinga, acha uma farmácia aberta a noite toda perto de mim e confere endereço e telefone em dois lugares antes de me passar."
# consultas oficiais/locais tambem na parafrase
assert any("bcb.gov.br" in q for q in z._consultas_intencao(F2))
assert any("bcb.gov.br" in q for q in z._consultas_intencao(P_PIX)), z._consultas_intencao(P_PIX)
assert any("ipatinga" in q for q in z._consultas_intencao(P_FARM))
# ranking: BCB sobe no Pix; Ipatinga sobe na farmacia
r=z._rank_resultados(F2,[{"titulo":"Pix por aproximacao limite","url":"https://blog.exemplo/pix","trecho":"limite pix aproximacao"},
 {"titulo":"Pix por aproximacao","url":"https://www.bcb.gov.br/pix","trecho":"limite pix aproximacao seguranca"}])
assert "bcb.gov.br" in r[0]["url"], r
# extrativa: frases relevantes da pagina, nao so titulo; compara precos
res=[{"titulo":"Roteador Wi-Fi 6 TP-Link","url":"https://loja.exemplo/a","fonte":"Loja A",
      "trecho":"","trecho_pagina":"O roteador Wi-Fi 6 tem MU-MIMO e portas gigabit para casa terrea. Preco de R$ 349,90 na loja. Aceitar cookies para continuar navegando no site agora."},
     {"titulo":"Roteador Wi-Fi 6 Mercusys","url":"https://loja.exemplo/b","fonte":"Loja B",
      "trecho":"","trecho_pagina":"Este roteador Wi-Fi 6 promete alcance amplo e MU-MIMO. Sai por R$ 279,90 com portas gigabit."}]
s=z._sintese_extrativa(F1,res)
assert "MU-MIMO" in s and "Comparando os precos" in s and "279,90" in s, s
assert "cookies" not in s.lower(), s
# farmacia: telefone so com 2 fontes iguais
uma=[{"titulo":"Farmacia 24h Ipatinga","url":"https://a.exemplo","trecho":"telefone (31) 3822-0000 aberta madrugada","trecho_pagina":""}]
assert "nao ficaram iguais" in z._fato_local_farmacia(uma)[0]
duas=uma+[{"titulo":"Drogaria Ipatinga","url":"https://b.exemplo","trecho":"ligue 31 3822-0000 plantao","trecho_pagina":""}]
assert "3822-0000" in z._fato_local_farmacia(duas)[0]
# portao: LLM so titulos -> extrativa com sintese + Fontes URL
orig_busca,orig_enr,orig_llm=z._buscar_rank,z._enriquecer_resultados,z._llm_diag
z._buscar_rank=lambda t: [dict(x) for x in res]
z._enriquecer_resultados=lambda r: r
z._llm_diag=lambda *a,**k: ("Roteador Wi-Fi 6 TP-Link\nRoteador Wi-Fi 6 Mercusys","")
out=z._pesquisa_agente(F1)
assert "Pelo que as fontes trazem" in out["resposta"] and "https://loja.exemplo/a" in out["resposta"], out
z._buscar_rank,z._enriquecer_resultados,z._llm_diag=orig_busca,orig_enr,orig_llm
assert "VERSAO_FIX='124'" in pathlib.Path("zeus-v35.html").read_text()
assert "v=124&cb=" in pathlib.Path("app.py").read_text()
assert "reteste11-prioridade124" in pathlib.Path("agentes/zeus_app_servidor.py").read_text()
print("reteste10 sintese OK frases exatas + parafrases pix/farmacia")
