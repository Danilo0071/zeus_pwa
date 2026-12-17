import sys; sys.path.insert(0,'.')
from agentes.zeus_voz_rapida import *
def test_local_sem_llm():
 r,m=processar_rapido('beleza?',lambda x:1/0); assert m['fonte']=='local' and 'Beleza' in r
def test_teto():
 r,m=processar_rapido('explica',lambda x:' '.join(['palavra']*100)+'.'); assert m['palavras']<=35
def test_curta_primeiro():
 assert encurtar('Resposta curta. '+'detalhe '*50).startswith('Resposta curta.')
