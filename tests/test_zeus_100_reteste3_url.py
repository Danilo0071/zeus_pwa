# Reteste3 (31/12): URL clicavel sumia (FONTE:/URL: vazios, so nome).
# Causas: _humanizar/_estilo apagavam https://, _sanitizar achatava
# quebras, _limpar_fonte_vazia nao tratava URL: vazio, bolha
# textContent sem linkificar. Sem rede: busca/LLM simulados.
import agentes.zeus_app_servidor as z

RES = [
    {"titulo": "Roteador X TechTudo", "url": "https://www.techtudo.com.br/roteador-x",
     "trecho": "preco 299"},
    {"titulo": "Roteador Y Oficina", "url": "https://www.oficinadanet.com.br/roteador-y",
     "trecho": "preco 349"},
]
PEDIDO = ("Zeus pesquisa pra mim roteadores wifi 6 bons e baratos compara "
          "preco e me traz fonte com link sem inventar nada por favor")


def _pesquisa(resp_llm):
    z._buscar_rank = lambda t: RES
    z._llm_diag = lambda msgs, tokens=0, classe="": (resp_llm, "")
    return z._pesquisa_agente(PEDIDO)["resposta"]


def test_fonte_url_vazios_do_llm_saem_e_bloco_fontes_entra():
    r = _pesquisa("Achei dois modelos, o X custa 299 reais.\nFONTE:\nURL:\n"
                  "Quer que eu fique de olho no mercado e no trade pra voce?")
    assert "FONTE:" not in r and "URL:" not in r
    assert "fique de olho" not in r
    assert "Fontes:\n- Roteador X TechTudo\n  https://www.techtudo.com.br/roteador-x" in r
    assert "https://www.oficinadanet.com.br/roteador-y" in r


def test_fonte_so_nome_veiculo_sai_url_completa_fica():
    r = _pesquisa("O X custa 299 reais segundo a TechTudo.\nFONTE: TechTudo")
    assert "FONTE: TechTudo" not in r
    assert "https://www.techtudo.com.br/roteador-x" in r


def test_humanizar_e_sem_oferta_preservam_url():
    txt = "Resposta qualquer aqui.\n\nFontes:\n- Titulo\n  https://exemplo.com/pagina"
    assert "https://exemplo.com/pagina" in z._humanizar_texto(txt)
    assert "https://exemplo.com/pagina" in z._sem_oferta_conceitual(txt, "roteador")
    assert "https://exemplo.com/pagina" in z._estilo_zeus(txt, "roteador wifi")


def test_sanitizar_preserva_quebras_e_url():
    r = z._sanitizar_resposta_final("linha um\nFontes:\n- https://exemplo.com/a")
    assert "\nFontes:\n- https://exemplo.com/a" in r


def test_cliente_linkifica_bolha():
    js = open("zeus-app-fix.js", encoding="utf-8").read()
    assert "createElement('a')" in js and "pre-wrap" in js
    assert "d.textContent=texto" not in js


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn(); print("ok", nome)
