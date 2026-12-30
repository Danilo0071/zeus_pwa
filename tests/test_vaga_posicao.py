import importlib.util, pathlib, json
R=pathlib.Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location("zs", R/"agentes/zeus_sentimento.py")
zs=importlib.util.module_from_spec(spec); spec.loader.exec_module(zs)
def dados():
    # LEQUE_MAX_MOEDAS=3 (Danilo 21/12: 2 pinga + 1 grande exclusiva).
    return {"leque":{"vagas":[{"par":"LTCUSDT","motivo":"posicao","decidido_ts":100},
                              {"par":"INJUSDT","motivo":"livre","decidido_ts":200},
                              {"par":"ETHUSDT","motivo":"livre","decidido_ts":300}],"historico":[]}}


def test_vaga_posicao_protege_posicao_e_repassa_protegidos():
    # 1 LTC mais antiga mas em posicao: troca INJ, nunca LTC
    d=dados(); ok,msg=zs.definir_vaga(d,"FILUSDT","setup",agora=300,protegidos={"LTCUSDT"})
    assert ok and [v["par"] for v in d["leque"]["vagas"]]==["LTCUSDT","FILUSDT","ETHUSDT"], (ok,msg,d)
    # 2 todas protegidas: recusa, nada muda (destravar nao suspende)
    d=dados(); ok,msg=zs.definir_vaga(d,"FILUSDT","setup",agora=300,protegidos={"LTCUSDT","INJUSDT","ETHUSDT"},destravar=True)
    assert not ok and [v["par"] for v in d["leque"]["vagas"]]==["LTCUSDT","INJUSDT","ETHUSDT"]
    # 3 vaga explicita protegida recusa
    d=dados(); ok,msg=zs.definir_vaga(d,"FILUSDT","setup",agora=300,vaga=0,protegidos={"LTCUSDT"})
    assert not ok and d["leque"]["vagas"][0]["par"]=="LTCUSDT"
    # 4 definir_vaga_b2 repassa protegidos (fake B2)
    store={"estudos": json.dumps(dados()).encode()}
    # carregar_estudos usa b2_get/b2_existe: adapta chaves reais via monkeypatch
    orig_carregar, orig_salvar = zs.carregar_estudos, zs._salvar_estudos
    zs.carregar_estudos=lambda g,e: (dados(), None)
    salvo={}
    zs._salvar_estudos=lambda put,d: salvo.update(d) or True
    try:
        assert zs.definir_vaga_b2(None,None,None,"FILUSDT","setup",agora=300,protegidos={"LTCUSDT"})
        assert [v["par"] for v in salvo["leque"]["vagas"]]==["LTCUSDT","FILUSDT","ETHUSDT"]
    finally:
        zs.carregar_estudos, zs._salvar_estudos = orig_carregar, orig_salvar
    # 5 bot passa protegidos em todos chamadores definir_vaga_b2/definir_vaga
    bot=(R/"bot_telegram_loop.py").read_text()
    assert bot.count("protegidos=_pares_protegidos_vaga")>=5, bot.count("protegidos=_pares_protegidos_vaga")
    assert "def _pares_protegidos_vaga" in bot
