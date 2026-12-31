"""v141 replay: carregando imediato, geradores 37-49, item1 sem titulos."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agentes.zeus_rota_codigo import responder_codigo, intencao_codigo
from agentes import zeus_app_servidor as srv

ROTEIRO = "/home/hatch/workspace/zeus-100-agente-computador/roteiro-100.md"
txt = open(ROTEIRO).read()
ITENS = {int(m.group(1)): m.group(2) for m in re.finditer(r"^(\d+)\. (Zeus,.*)$", txt, re.M)}

def test_carregando_imediato_sem_preto():
    html = open(os.path.join(os.path.dirname(__file__), "..", "zeus-v35.html")).read()
    assert "Carregando o Zeus" in html and 'class="barra"' in html
    assert "background:#000" not in html and "#0b1e3a" in html
    assert "VERSAO_FIX='141'" in html
    assert html.index("Carregando o Zeus") < html.index("fetch(")

def test_geradores_37_49_saida_real():
    for i in (37, 38, 39, 42, 44, 45, 46, 48, 49):
        assert intencao_codigo(ITENS[i]), i
        r = responder_codigo(ITENS[i])
        assert r and r["acao"] == "codigo_sandbox", (i, r)
        assert r["dados"]["exit_code"] == 0 and r["dados"]["ok"], (i, r["dados"])
        assert "Saida real do teste:" in r["resposta"] and "Aprendi:" not in r["resposta"], i

def test_parafrases_37_49():
    casos = {
        "meu programa trava num loop quando digito zero, corrige e prova que termina": "corrige loop zero",
        "refatora essa funcao que mistura calculo e leitura de teclado e roda os testes": "refatora funcao",
        "script le arquivo e mostra erro feio se nao existe, corrige e testa os dois caminhos": "arquivo inexistente",
        "funcao lenta procura um por um na lista gigante, melhora e mede antes e depois": "busca rapida",
        "tratador de erros pra chamada de internet com espera crescente, simula falha total": "retry internet",
        "codigo mistura dolar na mesma conta com real, corrige com conversao explicita e testa": "moeda separada",
        "implementa fila onde urgente passa na frente, mostra a ordem de execucao": "fila prioridade",
        "script apaga temporario e as vezes apaga o errado, reescreve e prova intactos": "apaga temporario seguro",
        "cria registro de erros com data, hora e mensagem sem gravar senha, gera e le de volta": "registro erros",
    }
    for frase, titulo in casos.items():
        r = responder_codigo(frase)
        assert r and r["dados"]["titulo"] == titulo and r["dados"]["exit_code"] == 0, (frase, r)

def test_item1_sintese_nao_titulos():
    resultados = [
        {"titulo": "Roteador Wi-Fi 6 AX1800 preco Brasil", "url": "https://loja.exemplo/ax1800",
         "fonte": "loja.exemplo",
         "trecho": "O AX1800 custa R$ 349,00, tem Wi-Fi 6, quatro portas gigabit e MU-MIMO para varios aparelhos ao mesmo tempo."},
        {"titulo": "Roteador Wi-Fi 6 AX3000 oferta", "url": "https://loja2.exemplo/ax3000",
         "fonte": "loja2.exemplo",
         "trecho": "O AX3000 sai por R$ 529,00 com Wi-Fi 6, portas gigabit e alcance prometido de ate 200 metros quadrados."},
        {"titulo": "Mesh Wi-Fi 6 dois nos", "url": "https://loja3.exemplo/mesh",
         "fonte": "loja3.exemplo",
         "trecho": "O kit mesh de dois nos custa R$ 899,00, cobre casa terrea grande e mantem o sinal no quarto sem cair."},
    ]
    so_titulos = "\n".join("- " + r["titulo"] for r in resultados)
    assert srv._so_titulos(so_titulos, resultados)
    escolhido = srv._escolher_candidato(ITENS[1], so_titulos, "", resultados)
    assert escolhido and not srv._so_titulos(escolhido, resultados)
    assert "R$ 349,00" in escolhido and "MU-MIMO" in escolhido
    assert "nao confirmei" in srv._sem_acento(escolhido)

if __name__ == "__main__":
    test_carregando_imediato_sem_preto()
    test_geradores_37_49_saida_real()
    test_parafrases_37_49()
    test_item1_sintese_nao_titulos()
    print("v141 OK carregando + 37/38/39/42/44/45/46/48/49 sandbox exit0 + item1 sintese evidencia")
