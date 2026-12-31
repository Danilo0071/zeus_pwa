import os,sys
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z

# 1/6: trecho real (Tavily/Bing) vira sintese com comparacao de precos
r=[{"titulo":"Roteador Wi-Fi 6 TP-Link","url":"https://loja.example/a","fonte":"loja.example",
    "trecho":"O roteador Wi-Fi 6 tem MU-MIMO, quatro portas gigabit e alcance para casa grande. Custa R$ 349,00 na loja."},
   {"titulo":"Roteador Mercusys Wi-Fi 6","url":"https://loja2.example/b","fonte":"loja2.example",
    "trecho":"O modelo Mercusys Wi-Fi 6 traz MU-MIMO e tres portas gigabit por R$ 279,00, com avaliacao boa dos compradores."}]
ext=z._sintese_extrativa("pesquisa roteadores wi-fi 6 preco portas mu-mimo compara",r)
assert "MU-MIMO" in ext and "Comparando os precos" in ext and "R$ 279,00" in ext,ext

# 2: fonte oficial BCB com trecho real; titulo disfarcado nao entra
r2=[{"titulo":"Pix por aproximacao limite Banco Central","url":"https://www.bcb.gov.br/pix","fonte":"bcb.gov.br",
     "trecho":"O Pix por aproximacao permite pagar encostando o celular na maquininha, com limite definido pelo usuario no aplicativo do banco. Em caso de roubo do celular, bloqueie o aparelho e avise o banco imediatamente."},
    {"titulo":"Fim do limite de R$ 500 no Pix por Aproximacao Finsiders","url":"https://news.google.com/x","fonte":"Finsiders",
     "trecho":"Fim do limite de R$ 500 no Pix por Aproximacao Finsiders Brasil"}]
ext2=z._sintese_extrativa("pix por aproximacao limite seguranca celular roubado banco central",r2)
assert "roubo do celular" in ext2 and "Finsiders Brasil" not in ext2,ext2

# 14: sem trecho real = vazia honesta, nunca titulo
r3=[{"titulo":"Plantao das farmacias de Mariana","url":"https://news.google.com/y","fonte":"Portal",
     "trecho":"Plantao das farmacias de Mariana Portal da Cidade"}]
assert z._sintese_extrativa("farmacia plantao madrugada ipatinga endereco telefone",r3)==""

# parafrases seguem rota pesquisa (sem apagar/pagar)
assert z._pedido_pesquisa_longo("como funciona pagar encostando o celular na maquininha no pix")
assert z._pedido_pesquisa_longo("preciso de remedio de madrugada qual farmacia aberta em ipatinga")
# prazo/tokens pesquisa ampliados
assert z._prazo_classe_s("pesquisa")>=30
print("reteste13 sintese OK")
