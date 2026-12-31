"""v142: 38,39,44,45 moeda,49 sem fonte interna, item1 preco+recomendacao."""
import os,sys
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from agentes.zeus_rota_codigo import responder_codigo,_sem_fonte_interna
ITENS={
38:"Zeus, refatora uma função bagunçada que mistura cálculo, impressão e leitura de teclado, separando em funções pequenas com nome claro; roda os mesmos testes antes e depois para provar que o resultado não mudou, e me mostra o que foi separado.",
39:"Zeus, um script meu lê arquivo e falha quando o arquivo não existe, mostrando um erro feio para o usuário; corrige para avisar em português simples e oferecer criar o arquivo vazio, testa os dois caminhos e me mostra as mensagens.",
44:"Zeus, escreve um tratador de erros para chamada de internet que tenta de novo duas vezes com espera crescente e desiste avisando; simula falha nas duas primeiras e sucesso na terceira, e também falha total, me mostrando o registro de cada tentativa.",
45:"Zeus, um código meu mistura real e dólar na mesma conta e o resultado sai absurdo; cria o exemplo, corrige separando moeda com conversão explícita, testa e me explica como evitar esse erro de novo.",
49:"Zeus, cria um sistema de registro de erros em arquivo com data, hora e mensagem, sem gravar senha nem dado pessoal; gera três erros de exemplo, lê o arquivo de volta e me mostra que dá para entender o que aconteceu só pelo registro."}
for n,frase in ITENS.items():
    r=responder_codigo(frase); assert r and r["dados"]["exit_code"]==0,(n,r)
    assert "Aprendi:" not in r["resposta"] and "Saida real" in r["resposta"],n
    assert not any(x in r["resposta"].lower() for x in ("codespace","bot-hosting","novnc","/tmp/")),n
    print(n,r["dados"]["titulo"],"exit0")
assert "moeda" in responder_codigo(ITENS[45])["dados"]["titulo"]
assert "[oculto]" in responder_codigo(ITENS[49])["resposta"]
assert "codespace" not in _sem_fonte_interna("veja https://x.codespaces.github.dev/abc fim")
# item1 sintese evidencia preco+recomendacao
import agentes.zeus_app_servidor as srv
res=[{"titulo":"Roteador A","fonte":"loja-a","trecho":"Roteador Wi-Fi 6 com MU-MIMO e portas gigabit por R$ 349,00 para casa terrea com bom alcance."},
     {"titulo":"Roteador B","fonte":"loja-b","trecho":"Roteador Wi-Fi 6 com MU-MIMO e portas gigabit por R$ 499,00 com alcance maior prometido."}]
ev=srv._sintese_evidencia("compara roteadores wifi 6 preco",res)
assert "R$ 349,00" in ev and "Recomendacao" in ev,ev
print("item1 preco+recomendacao OK")
print("v142 OK")
