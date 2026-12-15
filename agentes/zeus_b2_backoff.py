"""Backoff de leitura B2: cap 403 nao vira retry a cada mensagem."""
import time
_bloqueado_ate = 0.0
_ultimo_estado_r2 = ""
def registrar_estado_r2(estado):
    global _ultimo_estado_r2
    _ultimo_estado_r2 = str(estado or "")
    return _ultimo_estado_r2
def estado_r2():
    return _ultimo_estado_r2
def eh_cap_b2(erro):
    t = str(erro or "").lower()
    return "download_cap" in t or "cap_exceeded" in t or ("403" in t and "b2" in t) or "classe b" in t
def registrar_falha_b2(erro, agora=None, espera=900):
    global _bloqueado_ate
    if eh_cap_b2(erro):
        _bloqueado_ate = (agora if agora is not None else time.time()) + espera
    return _bloqueado_ate
def bloqueado(agora=None):
    return (agora if agora is not None else time.time()) < _bloqueado_ate
def limpar():
    global _bloqueado_ate, _ultimo_estado_r2
    _bloqueado_ate = 0.0; _ultimo_estado_r2 = ""
