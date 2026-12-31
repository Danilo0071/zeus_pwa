import re,sys,os
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
from agentes.zeus_rota_codigo import responder_codigo
txt=open('/home/hatch/workspace/zeus-100-agente-computador/roteiro-100.md').read()
for n in range(21,36):
 q=re.search(rf'^{n}. (.+)$',txt,re.M).group(1); r=responder_codigo(q)
 assert r and r['acao']=='codigo_sandbox' and r['dados']['ok'] and 'Saida real' in r['resposta'],(n,r)
js=open(os.path.join(os.path.dirname(__file__),'..','zeus-app-fix.js')).read()
assert "ehCodigo(texto)?null:aprenderCorrecao(texto)" in js
assert "if(typeof ehCodigo==='function'&&ehCodigo(texto))return null" in js
srv=open(os.path.join(os.path.dirname(__file__),'..','agentes/zeus_app_servidor.py')).read()
assert "cache = None if _ic136(texto) else _proc_buscar(texto)" in srv
assert srv.index("responder_codigo as _rc") < srv.index("cache = None if _ic136")
print("atlas v136 OK replay21-35 15/15 sandbox, aprendizado nunca antes codigo cliente+servidor")
