from .storage import salvar_licao, obter_licao

def registrar_licao_real(texto, fonte):
    """Persiste a lição e devolve um dicionário de resultado.

    Esta implementação substitui a versão anterior que apenas gerava um UUID
    e retornava ``ok=True`` sem gravar nada.
    """
    lid = salvar_licao(texto, fonte)
    return {"ok": True, "id": lid, "fonte": fonte}
