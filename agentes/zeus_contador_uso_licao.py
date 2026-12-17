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

import hashlib
import re

CHAVE_STORAGE = "contador_item8"
FONTES_VALIDAS = ("r2", "b2")
VERSAO_PROVA = 2
_ID_LICAO = re.compile(r"LC-\d{8}-\d{6}-[0-9A-F]{4}\Z")


def _texto_prova(texto):
    if not isinstance(texto, str):
        return ""
    return texto.strip()[:400]


def _hash_texto(texto):
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


class ContadorUsoLicao:
    def __init__(self, estado=None):
        bruto = dict(estado or {}) if isinstance(estado, dict) else {}
        # Counters antigos contavam sucesso/ID sem provar texto nem par
        # exato gravacao->consumo. Nunca os eleva a evidencia valida.
        e = bruto if bruto.get("versao_prova") == VERSAO_PROVA else {}
        self.registrar_ok = max(0, int(e.get("registrar_ok") or 0))
        self.registrar_falha = max(0, int(e.get("registrar_falha") or 0))
        self.registrar_sem_procedencia = max(
            0, int(e.get("registrar_sem_procedencia") or 0))
        self.licao_consumida_no_retry = max(
            0, int(e.get("licao_consumida_no_retry") or 0))
        self.consumida_sem_correlacao = max(
            0, int(e.get("consumida_sem_correlacao") or 0))
        self.ultimo_registrar = e.get("ultimo_registrar") or None
        self.ultima_consumida = e.get("ultima_consumida") or None
        self.registro_pendente = e.get("registro_pendente") is True

    def registrar_resultado(self, ok, fonte=None, licao_id=None,
                            texto_licao=None, ts=None):
        """Aceita resultado com fonte, ID e texto retornados juntos."""
        self.registro_pendente = False
        if ok is not True:
            self.registrar_falha += 1
            return False
        texto = _texto_prova(texto_licao)
        if (fonte not in FONTES_VALIDAS or not isinstance(licao_id, str)
                or not _ID_LICAO.fullmatch(licao_id) or not texto):
            self.registrar_sem_procedencia += 1
            return False
        self.registrar_ok += 1
        self.ultimo_registrar = {
            "fonte": fonte, "id": licao_id,
            "texto_sha256": _hash_texto(texto), "ts": ts}
        self.registro_pendente = True
        return True

    def consumir_no_retry(self, fonte=None, licao_id=None,
                          texto_licao=None, ts=None):
        """Exige fonte, ID e texto idênticos ao retorno recém-gravado."""
        ult = self.ultimo_registrar or {}
        texto = _texto_prova(texto_licao)
        if (not self.registro_pendente or fonte not in FONTES_VALIDAS
                or not isinstance(licao_id, str)
                or not _ID_LICAO.fullmatch(licao_id) or not texto
                or fonte != ult.get("fonte")
                or licao_id != ult.get("id")
                or _hash_texto(texto) != ult.get("texto_sha256")):
            self.consumida_sem_correlacao += 1
            return False
        self.licao_consumida_no_retry += 1
        self.ultima_consumida = {
            "fonte": fonte, "id": licao_id,
            "texto_sha256": _hash_texto(texto), "ts": ts}
        self.registro_pendente = False
        return True

    def criterio_atingido(self):
        gravado = self.ultimo_registrar or {}
        consumido = self.ultima_consumida or {}
        return (self.registrar_ok >= 1
                and self.licao_consumida_no_retry >= 1
                and bool(gravado.get("texto_sha256"))
                and gravado.get("fonte") == consumido.get("fonte")
                and gravado.get("id") == consumido.get("id")
                and gravado.get("texto_sha256")
                    == consumido.get("texto_sha256"))

    def to_dict(self):
        return {
            "versao_prova": VERSAO_PROVA,
            "registrar_ok": self.registrar_ok,
            "registrar_falha": self.registrar_falha,
            "registrar_sem_procedencia": self.registrar_sem_procedencia,
            "licao_consumida_no_retry": self.licao_consumida_no_retry,
            "consumida_sem_correlacao": self.consumida_sem_correlacao,
            "ultimo_registrar": self.ultimo_registrar,
            "ultima_consumida": self.ultima_consumida,
            "registro_pendente": self.registro_pendente,
            "criterio_atingido": self.criterio_atingido(),
        }

    @classmethod
    def do_storage(cls, storage):
        return cls((storage or {}).get(CHAVE_STORAGE))

    def gravar_no_storage(self, storage):
        storage[CHAVE_STORAGE] = self.to_dict()
        return storage[CHAVE_STORAGE]
