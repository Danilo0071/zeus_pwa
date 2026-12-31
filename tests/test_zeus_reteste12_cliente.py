import sys,os,pathlib
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agentes import zeus_app_servidor as z
js=pathlib.Path('zeus-app-fix.js').read_text()
assert 'v125: pergunta/pesquisa informativa nunca vira clarificacao' in js
assert 'assunto novo nao e resposta a clarificacao' in js
assert "VERSAO_FIX='125'" in pathlib.Path('zeus-v35.html').read_text()
PIX="Zeus, esse Pix encostando ele pra pagar, qual o limite e se roubarem meu celular?"
FARM="E farmacia aberta de madrugada em Ipatinga pra remedio, onde fica?"
ctx={"clarificacao":{"pergunta":"Entendi que e pra apagar/pagar","opcoes":["apagar","pagar"],"original":PIX}}
z._buscar_rank=lambda t:[
 {"titulo":"Pix aproximacao limite","trecho":"O Banco Central definiu limite de 500 reais por transacao no Pix por aproximacao.","trecho_pagina":"O limite por transacao e de R$ 500. Em caso de roubo do celular, avise o banco imediatamente para bloquear o aparelho.","url":"https://www.bcb.gov.br/pix","fonte":"bcb.gov.br"},
 {"titulo":"Farmacia plantao Ipatinga","trecho":"Farmacia aberta 24 horas em Ipatinga para remedio de madrugada.","trecho_pagina":"A farmacia fica aberta 24 horas em Ipatinga. O plantao de madrugada atende emergencias de remedio.","url":"https://exemplo.com/f","fonte":"exemplo.com"}]
z._enriquecer_resultados=lambda r:r
z._llm_diag=lambda *a,**k:("Pix aproximacao limite transacao celular roubado\nFarmacia plantao madrugada Ipatinga endereco",None)
for q in (PIX,FARM):
 r=z.entender_e_executar(q,ctx)
 assert 'apagar/pagar' not in z._sem_acento(r['resposta']),r['resposta']
 assert 'Fontes:' in r['resposta']
assert '500' in z.entender_e_executar(PIX,ctx)['resposta']
# extrativa so titulos nao vira sintese
assert z._sintese_extrativa(PIX,[{"titulo":"Pix limite celular roubado banco central","trecho":"","trecho_pagina":"","url":"https://x","fonte":"x"}])==''
print('reteste12 cliente OK')
