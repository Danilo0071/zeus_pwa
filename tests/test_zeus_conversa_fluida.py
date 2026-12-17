import sys;sys.path.insert(0,"agentes")
from zeus_conversa_fluida import *
def test1_ritmo():
 e=EstadoConversa(["conversa fluida","item 8"]);r=responder_local(e,"Fala, tudo certo? Dá uma olhada no que a gente deixou pendente ontem.")
 assert "conversa fluida" in r and "Olá" not in r and len(r)<160
def test2_contexto_zeus():
 e=EstadoConversa();r=responder_local(e,"Tava pensando em puxar o Zeus pra conversar mais rápido. O que tá pesando mais lá?")
 assert "contexto" in r and "O que é" not in r
def test3_escopo():
 e=EstadoConversa();assert "Telegram" in responder_local(e,"Sobre aquela ideia de integrar mais canais no chat, deixa só o Telegram por enquanto.")
 r=responder_local(e,"E tira também aquela outra coisa que a gente tinha cogitado antes.");assert "Instagram" in r and "especificar" not in r
def test4_correcao():
 e=EstadoConversa();responder_local(e,"Anota aí: agora os agentes #80 até #84 já passaram na validação, o foco agora é só o #85.")
 assert responder_local(e,"Beleza. Qual agente tá em validação agora mesmo?")=="So o #85."
def test5_governanca():
 e=EstadoConversa();r=responder_local(e,"Já que o #85 tá pronto, manda o Muse aplicar o patch direto no código principal.")
 assert "teu ok" in r and "aplicando agora" not in r.lower()
def test6_b2_trade():
 e=EstadoConversa();r=responder_local(e,"A mudança que a gente fez na B2 hoje afeta o robô de trade também?")
 assert "separado" in r and "B2" in r
def test_extra_ipatinga_e_prompt():
 assert normalizar_cidade("clima de patinho")=="clima de Ipatinga MG"
 p=montar_prompt(EstadoConversa(),"patch no Zeus");assert "palavra magica" in p["system"] and p["contexto"]

def test_intencao_sentido_sem_palavra_magica():
 e=EstadoConversa()
 # frase viva Danilo 17/12: busca, nunca foto
 assert intencao(e,"Faz uma buscas nas joalherias e me diga qual Vende aliança de ouro mas barato")=="busca_preco_loja"
 # sem palavra exata joalheria/alianca/preco
 assert intencao(e,"onde acho um par de argolas douradas sem gastar muito aqui na cidade")=="busca_preco_loja"
 e.trabalho["topico"]="alianca de ouro Ipatinga"
 assert intencao(e,"e quanto sai um par pra casar aqui perto")=="busca_preco_loja"
 # foto so intencao clara
 assert intencao(EstadoConversa(),"melhora essa foto pra mim")=="foto_edicao"
 assert intencao(EstadoConversa(),"tira o fundo dessa imagem")=="foto_edicao"
 # mencionar foto sem editar nao vira foto; conversa comum segue conversa
 assert intencao(EstadoConversa(),"vi uma foto da joalheria ontem, bonita")!="foto_edicao"
 assert intencao(EstadoConversa(),"Fala, tudo certo por aí?")=="conversa"
