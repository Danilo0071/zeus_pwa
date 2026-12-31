"""Ficha v2 (Danilo 30/12 22:42): curto/conceitual aprende, volatil nao,
entidade diferente nao reaproveita, erro rebaixa, telemetria mede."""
import pathlib
import time

from agentes import zeus_procedimentos as proc

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PIX = ("O Pix e o sistema de pagamento instantaneo do Banco Central. "
       "Funciona 24 horas, todos os dias, e o dinheiro cai na hora. "
       "A chave pode ser CPF, e-mail, telefone ou uma chave aleatoria.")


def _isolar(tmp_path):
    proc._ARQ = str(tmp_path / "procedimentos.json")
    proc._FICHAS = []
    proc._TELEMETRIA = []
    proc._CARREGADO = True
    for chave in proc._METRICAS:
        proc._METRICAS[chave] = 0


def test_resposta_curta_validada_vira_ficha_e_reaproveita(tmp_path):
    _isolar(tmp_path)
    ficha = proc.registrar_conversa(
        "qual a distancia da Terra a Lua",
        "A distancia media da Terra a Lua e cerca de 384.400 km.",
        fonte="llm", tempo_ms=42000)
    assert ficha and ficha["tipo"] == "conhecimento_curto"
    assert ficha["entidades_obrigatorias"] == ["lua", "terra"]
    assert ficha["estrutura"]["fatos_chave"]
    assert ficha["volatilidade"]["validade_dias"] == 365
    assert ficha["volatilidade"]["expira_em"] > int(time.time())
    assert ficha["seguranca"]["contem_segredo"] is False
    assert ficha["metricas"]["tempo_primeira_resposta_ms"] == 42000
    inicio = time.monotonic()
    r = proc.buscar("quantos km da terra ate a lua?")
    assert r and r["llm"] is False and r["rota"] == "cache"
    assert "384.400" in r["resposta"]
    assert time.monotonic() - inicio < 1
    assert r["tempo_ms"] < 1000
    guardada = proc._FICHAS[0]
    assert guardada["metricas"]["usos"] == 1
    assert guardada["metricas"]["tempos_reutilizacao_ms"]
    assert guardada["metricas"]["tokens_evitados"] > 0
    assert guardada["parafrases"]


def test_pix_conceitual_salva_sem_chave_e_chave_nunca_salva(tmp_path):
    _isolar(tmp_path)
    ficha = proc.registrar_conversa("o que e o Pix", PIX, fonte="llm",
                                    tempo_ms=30000)
    assert ficha and ficha["tipo"] == "procedimento_conceitual"
    assert ficha["seguranca"]["nivel"] == "conceitual_sem_dado"
    r = proc.buscar("como funciona o pix?")
    assert r and "Banco Central" in r["resposta"]
    # Chave/dado bancario nunca vira ficha, mesmo com a palavra Pix.
    assert proc.registrar_conversa(
        "qual e minha chave pix",
        "Sua chave pix e danilo@exemplo.com, pode usar.") is None
    assert proc.registrar_conversa(
        "o que e o Pix",
        "O Pix usa a agencia 1234 e a conta 56789 do banco.") is None
    assert len(proc._FICHAS) == 1


def test_dado_volatil_nao_cacheia_mas_conceito_sim(tmp_path):
    _isolar(tmp_path)
    assert proc.registrar_conversa(
        "como esta o clima hoje em Ipatinga",
        "Hoje esta 31 graus e sem chuva em Ipatinga agora.") is None
    assert proc.registrar_conversa(
        "qual a cotacao do dolar hoje",
        "O dolar hoje esta cotado a 5,40 reais neste momento.") is None
    assert proc.registrar_conversa(
        "qual meu saldo e minha posicao aberta",
        "Seu saldo e de 100 dolares com posicao aberta.") is None
    ficha = proc.registrar_conversa(
        "qual a diferenca entre tempo e clima",
        "Tempo e o estado da atmosfera num momento curto. "
        "Clima e o padrao do tempo ao longo de muitos anos.",
        fonte="llm", tempo_ms=20000)
    assert ficha and ficha["tipo"] == "procedimento_conceitual"
    assert proc.buscar("como esta o clima hoje?") is None
    assert proc.buscar("diferenca entre clima e tempo") is not None


def test_entidade_diferente_nao_reaproveita(tmp_path):
    _isolar(tmp_path)
    proc.registrar_conversa(
        "qual a distancia da Terra a Lua",
        "A distancia media da Terra a Lua e cerca de 384.400 km.",
        fonte="llm")
    assert proc.buscar("qual a distancia da Terra a Marte?") is None
    assert proc.buscar("quantos km da terra ate marte?") is None
    assert proc.buscar("qual a distancia da Lua a Terra?") is not None


def test_erro_rebaixa_ate_reteste_e_telemetria_mede(tmp_path):
    _isolar(tmp_path)
    ficha = proc.registrar_conversa("o que e o Pix", PIX, fonte="llm",
                                    tempo_ms=30000)
    pedido = proc.iniciar_pedido("como funciona o pix?",
                                 interaction_id="teste-1")
    r = proc.buscar("como funciona o pix?")
    telemetria = proc.finalizar_pedido(
        pedido, rota=r["rota"], ficha_id=r["ficha_id"])
    assert telemetria["ack_ms"] >= 0
    assert telemetria["primeira_resposta_util_ms"] is not None
    assert telemetria["duracao_ms"] >= telemetria["ack_ms"]
    assert telemetria["correta"] is None
    # Teste informa errada: ficha rebaixa e para de reaproveitar.
    resultado = proc.registrar_resultado_teste("teste-1", correta=False)
    assert resultado["correta"] is False
    assert proc._FICHAS[0]["status"] == "rebaixada"
    assert proc._FICHAS[0]["metricas"]["erros"] == 1
    assert proc.buscar("como funciona o pix?") is None
    # Reteste com resposta nova validada registra e reativa.
    nova = proc.registrar_conversa("o que e o Pix", PIX, fonte="llm",
                                   tempo_ms=25000)
    assert nova["status"] == "ativa"
    assert proc.buscar("o que e o pix?") is not None
    assert ficha["id"] == nova["id"]


def test_ficha_expirada_nao_reaproveita(tmp_path):
    _isolar(tmp_path)
    proc.registrar_conversa("o que e o Pix", PIX, fonte="llm")
    proc._FICHAS[0]["volatilidade"]["expira_em"] = int(time.time()) - 1
    assert proc.buscar("o que e o pix?") is None


def test_servidor_aprende_curto_e_telemetria_sem_snippet():
    servidor = (RAIZ / "agentes" / "zeus_app_servidor.py").read_text(
        encoding="utf-8")
    assert "iniciar_pedido" in servidor
    assert "finalizar_pedido" in servidor
    assert "telemetria" in servidor
    assert "registrar_conversa" in servidor
    # Snippet cru de busca nao vira ficha; web resumida pelo LLM, sim.
    assert '"busca_web", "web"' in servidor
