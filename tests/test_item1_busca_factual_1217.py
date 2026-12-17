"""Item1 busca factual 17/12: Brave parser, merge motores,
guard links, Nominatim. Zero trader, sem rede (fixture)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes import zeus_factual as f

BRAVE = """
<div class="result-wrapper"><a href="/go/x"><cite>https://guincho.example.com</cite>
<div class="title search-snippet-title">Guincho Ipatinga 24h</div></a>
<div class="generic-snippet"><div class="content"><span>Atende Ipatinga
(31) 99191-6633 preço R$ 250,00</span></div></div></div>
<div class="result-wrapper"><cite>https://joia.example.com</cite>
<div class="title search-snippet-title">Joalheria Ipatinga</div>
<div class="snippet-content">Aliança ouro R$ 1.899,00</div></div>
"""

def test_parse_brave_markup_atual():
    r = f._parse_brave(BRAVE)
    assert len(r) == 2
    assert "(31) 99191-6633" in r[0]["trecho"]
    assert "R$ 1.899,00" in r[1]["trecho"]

def test_merge_motores_prioriza_telefone():
    def get(url, timeout=4.0):
        if "bing" in url:
            return ('<li class="b_algo"><h2><a href="https://a.example.com">'
                    'Guincho sem numero</a></h2><p>Ipatinga</p></li>')
        if "brave" in url:
            return BRAVE
        return ""
    r = f.buscar_web_rapida("guincho Ipatinga", timeout=2.0, get_texto=get)
    assert r and f._extrair_telefones(r[0]["trecho"])

def test_guard_preserva_links_preenchidos():
    falha = f._falha_prazo("Número de guincho em Ipatinga")
    assert "https://www.facebook.com/marketplace" in falha
    out = f.aplicar_guard("Número de guincho em Ipatinga", falha)
    assert "https://www.facebook.com/marketplace" in out
    assert "Marketplace: Instagram:" not in out
    out2 = f.compactar_resposta_curta("Número de guincho em Ipatinga", falha)
    assert "https://" in out2 and "Marketplace: Instagram:" not in out2

def test_texto_curto_sem_rotulo_vazio():
    assert "Marketplace:" not in f._texto_curto(
        "Não conferi.\nMarketplace: https://x.example.com\nInstagram: https://y.example.com", 180)

def test_nominatim_fallback():
    def get(url, params=None, data=None, timeout=4.0):
        if "nominatim" in url:
            return [{"name": "Guincho Teste", "display_name": "Guincho Teste, Ipatinga MG",
                     "osm_type": "node", "osm_id": 1,
                     "extratags": {"phone": "(31) 99999-0000"}}]
        raise RuntimeError("overpass 502")
    lojas = f.buscar_locais_osm("guincho", "Ipatinga MG", get=get, timeout=1.0)
    assert lojas and lojas[0]["telefone"] == "(31) 99999-0000"

def test_preco_invalido_fora():
    assert f._extrair_precos("R$0 R$ 1,00 R$ 250,00") == ["R$ 250,00"]

if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn(); print("PASS", nome)
