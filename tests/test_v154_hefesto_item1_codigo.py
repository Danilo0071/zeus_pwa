"""v154 Hefesto d80f4271 + Iris e1208301: itens 44/45/49 exatos,
item1 comparativo/portao, sanitizador rota direta, /prova hashes.
Sem rede, sem segredo, sem trade."""
import hashlib, pathlib
from agentes import zeus_app_servidor as srv
from agentes.zeus_rota_codigo import arquetipo_conhecido, intencao_codigo

I44 = ("Zeus, escreve um tratador de erros para chamada de internet que tenta de novo "
       "duas vezes com espera crescente e desiste avisando; simula falha nas duas "
       "primeiras e sucesso na terceira, e também falha total, me mostrando o "
       "registro de cada tentativa.")
I45 = ("Zeus, um código meu mistura real e dólar na mesma conta e o resultado sai "
       "absurdo; cria o exemplo, corrige separando moeda com conversão explícita, "
       "testa e me explica como evitar esse erro de novo.")
I49 = ("Zeus, cria um sistema de registro de erros em arquivo com data, hora e "
       "mensagem, sem gravar senha nem dado pessoal; gera três erros de exemplo, "
       "lê o arquivo de volta e me mostra que dá para entender o que aconteceu "
       "só pelo registro.")
I1 = ("Zeus, eu estou pensando em trocar o roteador daqui de casa porque o sinal "
      "no quarto cai toda noite, mas não quero gastar à toa nem comprar o mais "
      "caro só por propaganda; pesquisa na internet três roteadores Wi-Fi 6 "
      "vendidos no Brasil hoje, compara preço, alcance prometido, portas gigabit "
      "e se tem MU-MIMO, me diz qual vale mais para uma casa térrea e me mostra "
      "de onde você tirou cada preço, sem inventar número se não achar.")

def test_44_45_49_rota_direta_sandbox_exit0():
    for texto, titulo, marca in (
            (I44, "retry internet", "sucesso na tentativa 3"),
            (I45, "moeda separada", "R$550.00"),
            (I49, "registro erros", "senha=[oculto]")):
        assert arquetipo_conhecido(texto) == titulo
        r = srv._rota_direta_v154(texto)
        assert r["acao"] == "codigo_sandbox", r
        assert "Fiz e rodei na sandbox" in r["resposta"]
        assert "exit 0" in r["resposta"] and marca in r["resposta"]
        assert "ferramenta desconhecida" not in r["resposta"].lower()
        assert r["versao_servidor"].endswith("v154-deploy-conjunto-sanitizador-failclosed")
        assert r["rota"] == "direta-v154"

def test_failclosed_arquetipo_sem_intencao():
    # parafrase curta: intencao pode falhar, arquetipo forte forca sandbox
    r = srv._rota_direta_v154("retry com espera crescente na chamada de internet")
    assert r["acao"] == "codigo_sandbox" and "exit 0" in r["resposta"]
    assert arquetipo_conhecido("o que e retry") is None
    assert arquetipo_conhecido("nao cria log de erros") is None
    assert arquetipo_conhecido("qual a capital da Franca") is None

def test_sanitizador_rota_direta(monkeypatch):
    monkeypatch.setattr(srv, "_entender_proc_impl",
                        lambda *a, **k: {"resposta": "ferramenta desconhecida: computer",
                                         "acao": "conversa"})
    r = srv._rota_direta_v154("me conta uma novidade qualquer de hoje cedo")
    assert "computer" not in r["resposta"].lower()
    assert "ferramenta desconhecida" not in r["resposta"].lower()
    sujo = srv._sanitizar_saida_global(
        'veja https://x.codespace.github.dev/vnc e /tmp/abc {"tool":"computer","args":{}} oi')
    assert "codespace" not in sujo and "/tmp" not in sujo and "computer" not in sujo

def test_prova_v154_hashes_4_modulos():
    prova = srv.prova_servidor_v154()
    assert "v154" in prova["versao_servidor"]
    base = pathlib.Path(srv.__file__).resolve().parent
    for nome in ("zeus_app_servidor.py", "zeus_rota_codigo.py",
                 "zeus_rota_codigo_36_50.py", "sandbox_executor.py"):
        esperado = hashlib.sha256((base / nome).read_bytes()).hexdigest()[:16]
        assert prova["modulos_sha256_16"][nome] == esperado, nome

GENERICO = ("O Wi-Fi 6 é a nova geração de rede sem fio e promete mais "
            "velocidade e estabilidade para vários aparelhos conectados ao "
            "mesmo tempo em casa, com melhor desempenho em ambientes com "
            "muitos dispositivos e menor latência nos jogos e nas chamadas.")
RES = [
 {"titulo": "Roteador A AX3000", "fonte": "loja-a.example",
  "url": "https://loja-a.example/a", "trecho": GENERICO,
  "trecho_pagina": "Roteador A AX3000 por R$ 349,00. Alcance prometido de até 180 m². "
                   "Quatro portas gigabit LAN. Tem MU-MIMO e OFDMA."},
 {"titulo": "Roteador B AX1800", "fonte": "loja-b.example",
  "url": "https://loja-b.example/b", "trecho": GENERICO,
  "trecho_pagina": "Roteador B AX1800 por R$ 279,90. Cobertura de até 120 m². "
                   "Portas gigabit: 3 LAN. MU-MIMO presente."},
 {"titulo": "Roteador C AX5400", "fonte": "loja-c.example",
  "url": "https://loja-c.example/c", "trecho": GENERICO,
  "trecho_pagina": "Roteador C AX5400 por R$ 599,00. Alcance até 250 m². "
                   "Cinco portas gigabit. MU-MIMO sim."},
]

def test_item1_comparativo_trecho_pagina_juntos():
    comp = srv._comparativo_roteador(RES)
    for esperado in ("R$ 349,00", "R$ 279,90", "180", "gigabit", "MU-MIMO",
                     "Recomendacao", "Roteador B", "https://loja-b.example/b"):
        assert esperado in comp, esperado
    assert not srv._falta_campo_item1(comp)
    # sintese evidencia nao esconde mais preco da pagina
    ev = srv._sintese_evidencia(I1, RES)
    assert "R$ 279,90" in ev or "R$ 349,00" in ev

def test_item1_portao_exige_4_campos_recomendacao():
    llm_parcial = "Recomendo o roteador A por R$ 349,00, vale mais para casa térrea."
    assert srv._falta_campo_item1(llm_parcial)
    saida = srv._escolher_candidato(I1, llm_parcial, "", RES)
    assert "MU-MIMO" in saida and "alcance" in saida.lower() and "R$ 279,90" in saida
    titulos = "- Melhores roteadores Wi-Fi 6 de 2026\n- Roteador bom e barato: guia"
    assert srv._escolher_candidato(I1, titulos, "", RES) == srv._comparativo_roteador(RES)
    completo = srv._comparativo_roteador(RES)
    assert srv._escolher_candidato(I1, completo, "", RES) == completo

def test_item1_parcial_honesto_sem_inventar():
    sem = [dict(r, trecho_pagina="Roteador sem preço no texto. Tem MU-MIMO.") for r in RES]
    comp = srv._comparativo_roteador(sem)
    assert "parcial honesto" in comp and "R$" not in comp
    resp, completo, faltando = srv._gate_item1_roteador(comp + "\nhttps://loja-a.example/a")
    assert completo is False and "preco confirmado" in faltando
    assert resp.count("parcial honesto") == 1  # nao duplica declaracao

def test_item1_enriquecer_por_campo_e_ranking_e_pacote():
    # trecho generico >=220 sem campo: alvo de enriquecimento
    alvo = [dict(RES[0], trecho_pagina="")]  # antes de enriquecer: so trecho generico
    assert len(alvo[0]["trecho"]) >= 220
    chamados = []
    orig = srv._texto_pagina
    srv._texto_pagina = lambda url: (chamados.append(url) or ("R$ 349,00 gigabit MU-MIMO alcance 180 m²", url))
    try:
        srv._enriquecer_resultados(alvo, I1)
    finally:
        srv._texto_pagina = orig
    assert chamados, "enriquecer por campo faltante nao abriu a pagina"
    # ranking: loja com campo vence blog generico
    blog = {"titulo": "Guia roteador wifi 6", "url": "https://blog.example/g",
            "trecho": GENERICO, "fonte": "blog.example"}
    loja = dict(RES[1])
    rank = srv._rank_resultados(I1, [blog, loja])
    assert rank and rank[0]["url"] == loja["url"]
    # pacote evidencia: frases de campo da pagina entram
    pacote = srv._pacote_evidencia(RES)
    assert "R$ 279,90" in pacote and "MU-MIMO" in pacote

def test_regressao_codigo_21_35_amostra():
    # amostra lote 21-35 continua sandbox (conversor nao vira moeda)
    r = srv._rota_direta_v154(
        "Zeus, cria um conversor de quilometros para milhas, kg para libras e "
        "celsius para fahrenheit, testa e me mostra o resultado")
    assert r["acao"] == "codigo_sandbox" and "km_milha" in r["resposta"]
