import pathlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).parents[1]))
from agentes.zeus_voz_rapida import local,processar_rapido
def test_frases():
 assert 'Zeus' in local('Oi quem é você')
 assert 'Zeus' in local('qual seu nome')
 assert local('oi')
 assert local('que horas são')
 r,m=processar_rapido('Oi quem é você',lambda x:'LLM')
 assert m['fonte']=='local' and 'Zeus' in r
 js=(pathlib.Path(__file__).parents[1]/'zeus-voz-background.js').read_text()
 sw=(pathlib.Path(__file__).parents[1]/'zeus-sw.js').read_text()
 assert 'mostrarNoChat(text, resposta)' in js and 'speak(resposta)' in js
 assert 'showNotification' not in sw and 'Notification.requestPermission' not in js
if __name__=='__main__': test_frases(); print('PASS')
