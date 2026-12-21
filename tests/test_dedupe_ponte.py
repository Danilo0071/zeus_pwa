# -*- coding: utf-8 -*-
"""Dedupe de geracao da ponte (Danilo 21/12 19:53). Isolado, sem rede."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
import zeus_ponte_muse as ponte  # noqa: E402


class GHFake:
    def __init__(self):
        self.escritos = []

    def enviar_texto(self, path, conteudo, mensagem):
        self.escritos.append(path)
        return {"ok": True, "erro": None}


def _nao_exec(seq, ts, simbolo="ICNTUSDT", gate="plano_fora_zona_replanejar"):
    return {"simbolo": simbolo, "lado": "BUY", "gate": gate,
            "tipo": "nao_execucao", "evento": "nao_execucao",
            "seq": seq, "ts": ts, "preco": None}


def _vigia(score=-4, vol=1.12, zona=29.10168, leque=("ICNTUSDT", "TAUSDT")):
    return {"motivo_tipo": "candidato_forte", "leque": list(leque),
            "candidatos": [{"par": "VVVUSDT", "lado": "SELL",
                            "score_tecnico": score, "vol_ratio": vol,
                            "plano_sugerido": {"zona_min": zona}}]}


def test_chave_nao_execucao_ignora_seq_ts():
    a = ponte.chave_dedupe_ponte("evento_trade", _nao_exec(52, 1000))
    b = ponte.chave_dedupe_ponte("evento_trade", _nao_exec(53, 1120))
    assert a == b and a[1] == 900
    c = ponte.chave_dedupe_ponte(
        "evento_trade", _nao_exec(54, 1240, gate="spread"))
    assert c[0] != a[0]


def test_nunca_deduplica_entrada_saida_hold_fechamento():
    for tipo in ("entrada", "entrada_boato", "saida", "hold_escolha"):
        assert ponte.chave_dedupe_ponte(tipo, _nao_exec(1, 1)) is None
    fech = dict(_nao_exec(1, 1), tipo="fechamento", evento="fechamento")
    assert ponte.chave_dedupe_ponte("evento_trade", fech) is None


def test_vigia_mesmo_material_mesma_chave_mudanca_muda():
    a = ponte.chave_dedupe_ponte("vigia_sugestao", _vigia())
    assert a[1] == 600
    # vol 1,12 -> 1,24 e zona mexendo <0,1%: sem mudanca material
    assert ponte.chave_dedupe_ponte(
        "vigia_sugestao", _vigia(vol=1.24, zona=29.12))[0] == a[0]
    # score, vol de verdade, zona de verdade, leque: chave nova
    assert ponte.chave_dedupe_ponte(
        "vigia_sugestao", _vigia(score=-2))[0] != a[0]
    assert ponte.chave_dedupe_ponte(
        "vigia_sugestao", _vigia(vol=2.6))[0] != a[0]
    assert ponte.chave_dedupe_ponte(
        "vigia_sugestao", _vigia(zona=27.5))[0] != a[0]
    assert ponte.chave_dedupe_ponte(
        "vigia_sugestao", _vigia(leque=("TAUSDT",)))[0] != a[0]


def test_escalar_nao_execucao_repetida_um_job_so():
    ponte._REGISTRO_ENVIADOS.clear()
    gh = GHFake()
    kw = dict(tipo="evento_trade", origem="trade", chat_id="trade",
              prompt="p")
    r1 = ponte.escalar_para_muse(
        gh, "evento_trade nao_execucao ICNTUSDT #52 1000",
        dados=_nao_exec(52, 1000), agora=1000.0, **kw)
    r2 = ponte.escalar_para_muse(
        gh, "evento_trade nao_execucao ICNTUSDT #53 1120",
        dados=_nao_exec(53, 1120), agora=1120.0, **kw)
    assert r1["ok"] and not r1["duplicado"]
    assert r2["ok"] and r2["duplicado"] and r2["job_id"] == r1["job_id"]
    assert len(gh.escritos) == 1
    # depois de 15 min, job novo sai
    r3 = ponte.escalar_para_muse(
        gh, "evento_trade nao_execucao ICNTUSDT #60 2000",
        dados=_nao_exec(60, 2000), agora=2000.0, **kw)
    assert r3["ok"] and not r3["duplicado"] and len(gh.escritos) == 2


def test_escalar_vigia_repetida_um_job_so_e_entrada_nunca():
    ponte._REGISTRO_ENVIADOS.clear()
    gh = GHFake()
    kw = dict(origem="trade", chat_id="trade", prompt="p")
    r1 = ponte.escalar_para_muse(gh, "vigia sugere VVVUSDT SELL",
                                 tipo="vigia_sugestao", dados=_vigia(),
                                 chave_decisao="vigia_sugestao:VVV:SELL:111",
                                 agora=1000.0, **kw)
    r2 = ponte.escalar_para_muse(gh, "vigia sugere VVVUSDT SELL",
                                 tipo="vigia_sugestao", dados=_vigia(vol=1.2),
                                 chave_decisao="vigia_sugestao:VVV:SELL:222",
                                 agora=1120.0, **kw)
    assert r1["ok"] and r2["duplicado"] and len(gh.escritos) == 1
    # entrada repetida com dados diferentes nunca e segurada pelo dedupe
    e1 = ponte.escalar_para_muse(gh, "entrada VVVUSDT", tipo="entrada",
                                 dados={"par": "VVVUSDT"}, agora=1200.0, **kw)
    e2 = ponte.escalar_para_muse(gh, "entrada ICNTUSDT", tipo="entrada",
                                 dados={"par": "ICNTUSDT"}, agora=1260.0, **kw)
    assert e1["ok"] and e2["ok"] and not e2["duplicado"]


if __name__ == "__main__":
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_"):
            fn()
            print("ok", nome)
    print("5/5")
