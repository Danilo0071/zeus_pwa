import pathlib
import sys; sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
root=pathlib.Path(__file__).resolve().parents[1]
app=(root/'app.py').read_text(); srv=(root/'agentes/zeus_app_servidor.py').read_text(); html=(root/'zeus-v35.html').read_text()
assert 'v=117&cb=' in app and 'v=115#t=' not in app
assert "VERSAO_FIX='117'" in html
assert '2026-12-31-reteste4-url117' in srv
from agentes.zeus_app_servidor import _sem_oferta_conceitual
out=_sem_oferta_conceitual('Resposta com fonte.\nFontes:\n- https://exemplo.com/a\nQuer que eu fique de olho no mercado pra voce?', 'pesquisa noticia compara preco com fonte e link por favor, quero detalhes completos')
assert 'https://exemplo.com/a' in out and 'fique de olho' not in out, out
print('reteste4 pickup ok', out)
