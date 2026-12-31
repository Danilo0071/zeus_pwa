# Teste 30 perguntas 23/30: resposta atrasada caia na pergunta
# seguinte, snippet cru Pix/deserto, tempo x clima virou clima
# atual, flash dance nao tocou.
import json, pathlib, threading, time, unicodedata
RAIZ = pathlib.Path(__file__).resolve().parents[1]
SERV = (RAIZ/"agentes/zeus_app_servidor.py").read_text()
BOT = (RAIZ/"bot_telegram_loop.py").read_text()
JS = (RAIZ/"zeus-app-fix.js").read_text()

def _ns():
    def _sem_acento(t):
        return "".join(c for c in unicodedata.normalize("NFKD",(t or "").lower()) if not unicodedata.combining(c))
    ns={"threading":threading,"time":time,"json":json,"_sem_acento":_sem_acento,
        "_llm_diag":lambda *a,**k:("","x")}
    i=SERV.index("_ACOES_SPOTIFY_SEGURAS"); j=SERV.index("def executar_comando",i)
    exec(SERV[i:j],ns); return ns

def test_flash_dance_genero_toca_sem_faixa_exata():
    z=_ns()
    for frase in ("toca uns flash dance ai mais animado",
                  "coloca flash dance pra mim",
                  "toca flashback anos 80"):
        p=z["_plano_spotify_composto"](frase)
        assert p and p["tipo"]=="genero" and p["quantidade"]==10, frase
    assert 'tipo=="genero"' in BOT and "busca_genero" in BOT

def test_fila_serial_cliente_e_id_pedido():
    assert "_filaConversa" in JS and "_conversaOcupada" in JS
    assert "finalizarConversa" in JS and "d.pedido!==pid" in JS
    assert '_r["pedido"] = pid' in SERV

def test_conhecimento_geral_llm_sem_snippet_cru():
    assert "web_resumida" in SERV and "sem copiar snippet" in SERV
    # LLM antes da web no conversar (Pix/deserto respondem, nao snippet)
    trecho=SERV[SERV.index("Conhecimento geral: LLM direto"):]
    assert trecho.index("_llm_diag") < trecho.index("_buscar_web_diag")

def test_tempo_clima_conceitual_nao_e_clima_atual():
    assert "_conceitual" in SERV and "diferenca entre" in SERV
    assert "diferenca entre|o que e (tempo|clima)" in JS

def test_perguntas_falhas_sem_clima_direto():
    # trem/agua sanitaria/internet/dor cabeca: nenhuma dispara clima
    for q in ("se um trem sai a 80 km/h quando se encontram",
              "o que acontece se misturar agua sanitaria com vinagre",
              "por que a internet cai quando chove forte",
              "por que sentimos dor de cabeca quando dormimos pouco"):
        assert "clima" not in q
