import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z

PIX = "Zeus, esse Pix encostando o celular pra pagar, qual o limite e se roubarem meu celular?"
FARM = "E farmacia aberta de madrugada em Ipatinga pra remedio, onde fica?"

assert z._pedido_pesquisa_longo(PIX), "pix parafrase deve ser pesquisa"
assert z._pedido_pesquisa_longo(FARM), "farmacia parafrase deve ser pesquisa"

# sequencia com clarificacao pendente no contexto: nao contamina
ctx = {"clarificacao": {"pergunta": "apagar ou pagar?", "opcoes": ["apagar", "pagar"], "original": PIX}}
z._buscar_rank = lambda t: [
    {"titulo": "Pix por aproximacao tem limite de R$ 500 por transacao",
     "trecho": "O Banco Central definiu limite de 500 reais por transacao no Pix por aproximacao com NFC.",
     "trecho_pagina": "O limite por transacao e de R$ 500. O usuario pode ajustar limites no aplicativo do banco. Em caso de roubo do celular, avise o banco imediatamente para bloquear o aparelho.",
     "url": "https://www.bcb.gov.br/pix", "fonte": "bcb.gov.br"},
    {"titulo": "Farmacia 24h Ipatinga endereco telefone",
     "trecho": "Farmacia de plantao em Ipatinga aberta 24 horas na avenida principal.",
     "trecho_pagina": "A farmacia fica aberta 24 horas em Ipatinga. O plantao de madrugada atende emergencias de remedio. O endereco fica na avenida principal do centro.",
     "url": "https://exemplo.com/farmacia", "fonte": "exemplo.com"},
]
z._enriquecer_resultados = lambda r: r
# LLM devolve so titulos parafraseados longos (falha viva v123)
z._llm_diag = lambda *a, **k: ("Pix por aproximacao limite transacao celular roubado banco central seguranca\n"
                               "Farmacia plantao madrugada Ipatinga endereco telefone horario funcionamento\n"
                               "Titulo longo parafraseado que passava no portao antigo de qualidade da sintese", None)

r1 = z.entender_e_executar(PIX, ctx)
assert "apagar" not in z._sem_acento(r1["resposta"]) or "500" in r1["resposta"], r1["resposta"]
assert "500" in r1["resposta"], r1["resposta"]
assert "bcb.gov.br" in r1["resposta"]
r2 = z.entender_e_executar(FARM, ctx)
assert "24 horas" in r2["resposta"] or "plantao" in z._sem_acento(r2["resposta"]), r2["resposta"]
assert "apagar ou pagar" not in z._sem_acento(r2["resposta"])
print("reteste11 prioridade OK")
