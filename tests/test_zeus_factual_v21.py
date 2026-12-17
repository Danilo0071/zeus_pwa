import sys,unittest
sys.path.insert(0,'.')
from agentes import zeus_factual as z
class V21(unittest.TestCase):
 def test_ouro_sem_awesome(self):
  z._OURO_CACHE.clear()
  def fake(url,timeout):
   if 'awesomeapi' in url or 'gold-api' in url: raise OSError('blocked')
   if 'coinbase' in url: return {'data':{'amount':'3650'}}
   if 'frankfurter' in url: return {'rates':{'BRL':5.76}}
   if 'kraken' in url: return {'result':{'PAXGUSD':{'c':['3652']}}}
   if 'er-api' in url: return {'rates':{'BRL':5.76}}
   if 'yahoo' in url: return {'chart':{'result':[{'meta':{'regularMarketPrice':3655}}]}}
   raise AssertionError(url)
  cot=z._buscar_cotacao_ouro_direta(get_json=fake,timeout=2)
  self.assertTrue(cot and 650<cot['brl_grama']<700,cot)
 def test_web_sem_ddg_bing(self):
  pagina='<li class="b_algo"><h2><a href="https://loja.example">Loja Roupa Marca Ipatinga</a></h2><p>Roupas de marca no centro de Ipatinga MG</p></li>'
  def fake(url,timeout=4.0):
   if 'duckduckgo' in url or 'brave' in url: raise OSError('blocked')
   return pagina
  out=z.buscar_web_rapida('loja roupa marca Ipatinga MG',timeout=2,get_texto=fake)
  self.assertTrue(out and 'Loja Roupa' in out[0]['titulo'],out)
 def test_brave_parse(self):
  pagina='result-wrapper"><div class="title search-snippet-title">Loja X Ipatinga</div><div class="snippet-description">Roupa marca Ipatinga MG</div><cite>lojax.example</cite>'
  out=z._parse_brave(pagina); self.assertTrue(out and out[0]['url'].startswith('https://lojax'),out)
 def test_consulta_marca(self):
  self.assertIn('marca',z._consulta_rapida('Qual a melhor loja para comprar roupa de marca em Ipatinga'))
if __name__=='__main__': unittest.main()
