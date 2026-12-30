import pathlib, sys
ROOT=pathlib.Path(__file__).parents[1]
JS=(ROOT/'zeus-app-fix.js').read_text()
PY_=(ROOT/'agentes/zeus_app_servidor.py').read_text()
def test_primeiro_pedaco_curto():
    assert 'pedacos.length===0?16:' in JS
def test_retry_prioritario_rapido_e_aquecimento():
    assert 'prioridade?150:800' in JS
    # v107: aquecimento com o texto EXATO do ACK do servidor
    assert "FRASE_ACK_VOZ='Ja te respondo.'" in JS
    assert "baixarTtsGlobal(FRASE_ACK_VOZ,false,true)" in JS
    assert "baixarTtsGlobal('Já te respondo.'" not in JS
def test_timeout_prioritario_servidor():
    # v107 medido: MP3 curto inteiro 0,85-1,05s; timeout 2,5s + prazo 6s
    assert '(2.5 if prioridade else 6.0)' in PY_
    assert '6.0 if prioridade else' in PY_
def test_ack_cliente_do_cache_aos_800ms():
    assert 'ackTimerV107' in JS
    assert "cacheTts['N:'+FRASE_ACK_VOZ]" in JS
    assert 'voz_ack_cliente_cache' in JS
def test_cauda_retry_primeiro_pedaco_limitada():
    assert 'atual.__primeiro?2:8' in JS
    assert 'prioridade?9000:30000' in JS
def test_faixa_prioritaria_servidor():
    assert '_TTS_SEMAFORO_PRIORIDADE = threading.Semaphore(1)' in PY_
    assert '_TTS_SEMAFORO = threading.Semaphore(1)' in PY_
def test_cache_tts_normaliza_acento():
    sys.path.insert(0, str(ROOT/'agentes'))
    import zeus_app_servidor as srv
    srv._TTS_CACHE.clear()
    chamadas=[]
    orig=srv._sintetizar_jarvis_sem_cache
    srv._sintetizar_jarvis_sem_cache=lambda t,b=False,p=False,interaction_id=None: chamadas.append(t) or b'MP3FAKE'
    try:
        a=srv.sintetizar_jarvis('Já te respondo.', prioridade=True)
        b=srv.sintetizar_jarvis('Ja te respondo.', prioridade=True)
    finally:
        srv._sintetizar_jarvis_sem_cache=orig
        srv._TTS_CACHE.clear()
    assert a==b==b'MP3FAKE'
    assert len(chamadas)==1, chamadas  # 2a veio do cache, sem sintetizar
