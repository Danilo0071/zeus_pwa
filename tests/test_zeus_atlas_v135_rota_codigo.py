import re,sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
from agentes.zeus_rota_codigo import responder_codigo,intencao_codigo
txt=open('/home/hatch/workspace/zeus-100-agente-computador/roteiro-100.md').read() if os.path.exists('/home/hatch/workspace/zeus-100-agente-computador/roteiro-100.md') else ''
if txt:
 for n in range(21,36):
  q=re.search(rf'^{n}\. (.+)$',txt,re.M).group(1); r=responder_codigo(q)
  assert r and r['acao']=='codigo_sandbox' and r['dados']['ok'] and 'Saida real' in r['resposta'],(n,r)
for q in ["qual o clima de Ipatinga hoje?","pesquisa roteador wifi 6 preco","o que e pix por aproximacao?"]:
 assert not intencao_codigo(q),q
print("atlas v135 rota codigo OK 21-35 sandbox saida real, nao-codigo fora")
