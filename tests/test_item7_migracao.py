"""Testes OFFLINE do protocolo de preparação item 7; nenhum teste usa rede."""

from agentes.zeus_item7_migracao import (
    BarrierProof,
    CASCondition,
    CASResult,
    ReadResult,
    reconcile_offline,
)


class MemoryStore:
    """Mock com versões monotônicas e CAS create-only/If-Match."""

    def __init__(self, initial=None):
        self.objects = dict(initial or {})  # key -> (bytes, version)
        self.revision = 0
        self.put_calls = []

    def get(self, key):
        if key not in self.objects:
            return ReadResult.absent()
        data, version = self.objects[key]
        return ReadResult.present(data, version)

    def put_cas(self, key, payload, condition):
        self.put_calls.append((key, payload, condition))
        assert isinstance(condition, CASCondition) and condition.valid()
        old = self.objects.get(key)
        if condition.mode == "must_be_absent":
            if old is not None:
                return CASResult.conflict("já existe")
        elif old is None or old[1] != condition.version_token:
            return CASResult.conflict("versão mudou")
        self.revision += 1
        version = "r2-v%d" % self.revision
        self.objects[key] = (bytes(payload), version)
        return CASResult.applied(version)


def barrier():
    return BarrierProof(
        barrier_id="offline-test-barrier",
        epoch="test-epoch-1",
        expected_writers=("writer-a", "writer-b"),
        stopped_writers=("writer-a", "writer-b"),
        inventory_complete=True,
        stable=True,
    )


def run(b2, r2, keys, **overrides):
    args = dict(
        keys=keys,
        b2_get_versioned=b2.get,
        r2_get_versioned=r2.get,
        verify_barrier=barrier,
        r2_put_cas=r2.put_cas,
    )
    args.update(overrides)
    return reconcile_offline(**args)


def test_copia_b2_para_r2_com_cas_create_only_sem_escrita_b2():
    b2 = MemoryStore({"memoria/licoes.json": (b"[1]", "b2-v7")})
    r2 = MemoryStore()

    report = run(b2, r2, ["memoria/licoes.json"])

    assert report.status == "offline_complete"
    assert report.writes_attempted == report.writes_confirmed == 1
    assert report.b2_writes == 0
    assert b2.objects["memoria/licoes.json"] == (b"[1]", "b2-v7")
    assert r2.objects["memoria/licoes.json"][0] == b"[1]"
    key, payload, condition = r2.put_calls[0]
    assert key == "memoria/licoes.json" and payload == b"[1]"
    assert condition == CASCondition.absent()


def test_conflito_diferente_preserva_os_dois_lados_sem_escolha_automatica():
    b2 = MemoryStore({"k": (b"payload-b2", "b2-1")})
    r2 = MemoryStore({"k": (b"payload-r2", "r2-1")})

    report = run(b2, r2, ["k"])

    assert report.status == "offline_complete_with_conflicts"
    assert report.entries[0].status == "conflict_preserved"
    assert b2.objects["k"][0] == b"payload-b2"
    assert r2.objects["k"][0] == b"payload-r2"
    assert r2.put_calls == []


def test_absencia_provada_e_erro_sao_estados_distintos_e_erro_aborta_todos_puts():
    b2 = MemoryStore({"a": (b"source", "b2-a")})
    r2 = MemoryStore()

    def read_error(key):
        return ReadResult.error("timeout")

    report = run(b2, r2, ["a"], r2_get_versioned=read_error)

    assert report.status == "blocked"
    assert report.entries[0].status == "read_error"
    assert report.writes_attempted == 0
    assert r2.put_calls == []
    assert ReadResult.absent().state != ReadResult.error("404/timeout").state


def test_barreira_invalida_ou_exception_falha_fechado_sem_put():
    b2 = MemoryStore({"k": (b"source", "b2-1")})
    r2 = MemoryStore()
    invalid = BarrierProof("id", "epoch", ("a", "b"), ("a",), True, True)
    for verifier in (lambda: invalid, lambda: (_ for _ in ()).throw(RuntimeError("indisponível"))):
        report = run(b2, r2, ["k"], verify_barrier=verifier)
        assert report.status == "blocked"
        assert report.writes_attempted == 0
    assert r2.put_calls == []


def test_get_nao_e_snapshot_mudanca_de_versao_antes_put_e_recusada():
    b2 = MemoryStore({"k": (b"original", "b2-1")})
    r2 = MemoryStore()
    calls = {"n": 0}

    def changing_b2_get(key):
        calls["n"] += 1
        if calls["n"] == 1:
            return ReadResult.present(b"original", "b2-1")
        return ReadResult.present(b"newer", "b2-2")

    report = run(b2, r2, ["k"], b2_get_versioned=changing_b2_get)

    assert report.status == "offline_partial"
    assert report.entries[0].status == "stale_observation"
    assert report.writes_attempted == 0
    assert r2.put_calls == []


def test_barreira_tem_que_permanecer_identica_ate_antes_de_cada_put():
    b2 = MemoryStore({"k": (b"source", "b2-1")})
    r2 = MemoryStore()
    checks = {"n": 0}

    def moving_barrier():
        checks["n"] += 1
        if checks["n"] <= 2:
            return barrier()
        return BarrierProof("new-id", "new-epoch", ("writer-a",),
                            ("writer-a",), True, True)

    report = run(b2, r2, ["k"], verify_barrier=moving_barrier)

    assert report.status == "blocked"
    assert report.writes_attempted == 0
    assert report.entries[0].status == "barrier_lost"
    assert r2.put_calls == []


def test_cas_conflict_nao_e_tratado_como_copia_confirmada():
    b2 = MemoryStore({"k": (b"source", "b2-1")})
    r2 = MemoryStore()

    def racing_cas(key, payload, condition):
        # Outro escritor cria a chave após nossa releitura; o mock CAS recusa.
        r2.objects[key] = (b"racing-write", "r2-race")
        return CASResult.conflict("If-None-Match falhou")

    report = run(b2, r2, ["k"], r2_put_cas=racing_cas)

    assert report.status == "offline_partial"
    assert report.entries[0].status == "cas_conflict"
    assert report.writes_confirmed == 0
    assert r2.objects["k"][0] == b"racing-write"


def test_falha_depois_de_uma_copia_e_reportada_como_parcial():
    b2 = MemoryStore({
        "a": (b"A", "b2-a"),
        "b": (b"B", "b2-b"),
    })
    r2 = MemoryStore()
    original_put = r2.put_cas
    calls = {"n": 0}

    def fail_second(key, payload, condition):
        calls["n"] += 1
        if calls["n"] == 2:
            return CASResult.error("simulated timeout")
        return original_put(key, payload, condition)

    report = run(b2, r2, ["a", "b"], r2_put_cas=fail_second)

    assert report.status == "offline_partial"
    assert report.writes_attempted == 2
    assert report.writes_confirmed == 1
    assert report.b2_writes == 0
    assert {entry.status for entry in report.entries} == {"copied_verified", "write_error"}
    assert r2.objects["a"][0] == b"A"
    assert "b" not in r2.objects


def test_none_ou_outro_get_ambiguo_nao_vira_ausencia():
    b2 = MemoryStore({"k": (b"source", "b2-1")})
    r2 = MemoryStore()

    report = run(b2, r2, ["k"], r2_get_versioned=lambda key: None)

    assert report.status == "blocked"
    assert report.entries[0].status == "read_error"
    assert report.writes_attempted == 0
    assert r2.put_calls == []


def test_sem_chaves_devolve_relatorio_offline_sem_operacoes():
    b2, r2 = MemoryStore(), MemoryStore()

    report = run(b2, r2, [])

    assert report.status == "offline_complete"
    assert report.writes_attempted == report.writes_confirmed == 0
    assert report.as_dict()["activation_authorized"] is False
