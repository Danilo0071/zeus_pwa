# -*- coding: utf-8 -*-
"""Contador minimo do item 8 (Zeus95): prova de uso real da peca de licao.

Criterio (definicao da Toqi): registrar_ok >= 1 E
licao_consumida_no_retry >= 1, com procedencia (fonte + id).

Sem I/O, sem segredo, sem cofre novo: o estado e um dict serializavel
para guardar no storage que ja existe (memoria/agente_equipe.json,
persistido pelo bot apos cada poll do agente da equipe).
So conta com procedencia: ok sem fonte valida/id nao vira registrar_ok,
e consumo no retry so conta se o id for o mesmo do ultimo registro ok
(correlacao gravacao -> retry, nao dois eventos soltos).
"""

CHAVE_STORAGE = "contador_item8"
FONTES_VALIDAS = ("r2", "b2")


class ContadorUsoLicao:
    def __init__(self, estado=None):
        e = dict(estado or {}) if isinstance(estado, dict) else {}
        self.registrar_ok = int(e.get("registrar_ok") or 0)
        self.registrar_falha = int(e.get("registrar_falha") or 0)
        self.registrar_sem_procedencia = int(
            e.get("registrar_sem_procedencia") or 0)
        self.licao_consumida_no_retry = int(
            e.get("licao_consumida_no_retry") or 0)
        self.consumida_sem_correlacao = int(
            e.get("consumida_sem_correlacao") or 0)
        self.ultimo_registrar = e.get("ultimo_registrar") or None
        self.ultima_consumida = e.get("ultima_consumida") or None

    def registrar_resultado(self, ok, fonte=None, licao_id=None, ts=None):
        """Chamar no retorno real do registrar_licao (bot _reg_licao)."""
        if not ok:
            self.registrar_falha += 1
            return False
        if fonte not in FONTES_VALIDAS or not licao_id:
            self.registrar_sem_procedencia += 1
            return False
        self.registrar_ok += 1
        self.ultimo_registrar = {
            "fonte": str(fonte), "id": str(licao_id), "ts": ts}
        return True

    def consumir_no_retry(self, fonte=None, licao_id=None, ts=None):
        """Chamar quando a licao entra no prompt da 2a tentativa."""
        ult = self.ultimo_registrar or {}
        if (fonte not in FONTES_VALIDAS or not licao_id
                or str(licao_id) != ult.get("id")):
            self.consumida_sem_correlacao += 1
            return False
        self.licao_consumida_no_retry += 1
        self.ultima_consumida = {
            "fonte": str(fonte), "id": str(licao_id), "ts": ts}
        return True

    def criterio_atingido(self):
        return (self.registrar_ok >= 1
                and self.licao_consumida_no_retry >= 1)

    def to_dict(self):
        return {
            "registrar_ok": self.registrar_ok,
            "registrar_falha": self.registrar_falha,
            "registrar_sem_procedencia": self.registrar_sem_procedencia,
            "licao_consumida_no_retry": self.licao_consumida_no_retry,
            "consumida_sem_correlacao": self.consumida_sem_correlacao,
            "ultimo_registrar": self.ultimo_registrar,
            "ultima_consumida": self.ultima_consumida,
            "criterio_atingido": self.criterio_atingido(),
        }

    @classmethod
    def do_storage(cls, storage):
        return cls((storage or {}).get(CHAVE_STORAGE))

    def gravar_no_storage(self, storage):
        storage[CHAVE_STORAGE] = self.to_dict()
        return storage[CHAVE_STORAGE]
