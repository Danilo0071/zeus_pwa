import pytest

# ---------------------------------------------------------------------------
# Mocks em memória que simulam o backend B2 (Backblaze) usado pelos
# métodos registrar_licao e consultar_licoes.
# ---------------------------------------------------------------------------

class InMemoryB2:
    def __init__(self):
        self.store = {}

    def b2_put(self, chave: str, dado: dict):
        """Simula a gravação no B2.

        Args:
            chave: identificador único da lição.
            dado: dicionário serializável contendo a lição.
        """
        self.store[chave] = dado

    def b2_get(self, chave: str):
        """Simula a leitura no B2.

        Retorna ``None`` quando a chave não existe, comportamento esperado
        pelos adaptadores reais.
        """
        return self.store.get(chave)

# ---------------------------------------------------------------------------
# Função auxiliar que demonstra o padrão de fallback entre R2 (primeira
# tentativa) e B2 (segundo recurso).  Não faz parte do código‑fonte da equipe,
# mas serve como prova de conceito para o requisito "leitura do app R2‑first
# com fallback B2".
# ---------------------------------------------------------------------------

def ler_com_fallback(chave: str, r2_get, b2_get):
    """Tenta ler de R2; se falhar (exceção ou ``None``) usa B2.

    Args:
        chave: identificador da lição.
        r2_get: callable que pode levantar exceção.
        b2_get: callable de fallback.
    """
    try:
        resultado = r2_get(chave)
        if resultado is not None:
            return resultado
    except Exception:
        pass
    return b2_get(chave)

# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------

def test_registrar_e_consultar_licoes_persistencia():
    from agentes.zeus_licoes import registrar_licao, consultar_licoes

    b2 = InMemoryB2()

    # Dados de exemplo – os campos obrigatórios são aqueles definidos na
    # assinatura real de ``registrar_licao``.
    problema = "Falha ao salvar arquivo temporário"
    causa_raiz = "Permissão insuficiente no diretório temporário"
    solucao_aplicada = "Criar diretório com permissões corretas antes da escrita"
    regra_preventiva = "Sempre garantir que o diretório de trabalho exista e tenha permissão 0o777"
    tema = "persistencia"

    # ``registrar_licao`` devolve o ID da lição gravada.  O backend B2 é
    # passado via funções de acesso.
    id_licao = registrar_licao(
        b2_get=b2.b2_get,
        b2_put=b2.b2_put,
        problema=problema,
        causa_raiz=causa_raiz,
        solucao_aplicada=solucao_aplicada,
        regra_preventiva=regra_preventiva,
        tema=tema,
    )

    assert isinstance(id_licao, str)
    assert id_licao in b2.store

    # Simula "restart" do backend – o dicionário continua em memória.
    # Agora consultamos a lição usando apenas o getter.
    licoes = consultar_licoes(
        tema=tema,
        b2_get=b2.b2_get,
        n=5,
    )

    # Deve retornar ao menos a lição que acabamos de registrar.
    assert any(l["id"] == id_licao for l in licoes)
    # Verifica que a regra preventiva foi preservada.
    lic = next(l for l in licoes if l["id"] == id_licao)
    assert lic["regra_preventiva"] == regra_preventiva


def test_fallback_r2_primeiro_para_b2():
    b2 = InMemoryB2()
    chave = "licao-001"
    dado = {"id": chave, "conteudo": "exemplo"}
    b2.b2_put(chave, dado)

    # Mock R2 que funciona corretamente.
    def r2_ok(chave):
        return {"id": chave, "conteudo": "r2-ok"}

    # Mock R2 que falha (levanta exceção).
    def r2_falha(chave):
        raise RuntimeError("R2 indisponível")

    # Caso 1 – R2 responde, o fallback não é usado.
    resultado_ok = ler_com_fallback(chave, r2_ok, b2.b2_get)
    assert resultado_ok["conteudo"] == "r2-ok"

    # Caso 2 – R2 falha, deve retornar o valor armazenado no B2.
    resultado_fallback = ler_com_fallback(chave, r2_falha, b2.b2_get)
    assert resultado_fallback == dado

    # Caso 3 – R2 retorna None (ex.: chave inexistente), fallback deve ser usado.
    def r2_none(chave):
        return None

    resultado_none = ler_com_fallback(chave, r2_none, b2.b2_get)
    assert resultado_none == dado
