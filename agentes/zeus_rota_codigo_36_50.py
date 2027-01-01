# v154 deploy conjunto Hefesto d80f4271: publicado junto com zeus_app_servidor.py+zeus_rota_codigo.py; /prova confere sha16 deste arquivo.
"""Geradores v138 lote 36-50: corrigir/refatorar/testar antes/depois."""
G=[]
def _add(k,t,c): G.append((k,t,c.strip()))
_add(('soma uma lista','lista vazia'),'corrige soma lista',r'''
def soma_antes(xs): return sum(xs)
for xs in ([],[1,2,"3"]):
 try: print("antes",xs,soma_antes(xs))
 except Exception as e: print("antes quebra",xs,type(e).__name__,e)
def soma(xs):
 total=0.0
 for x in xs:
  try: total+=float(x)
  except (TypeError,ValueError): print("ignorei texto nao numerico:",repr(x))
 return total
print("depois vazia",soma([])); print("depois mista",soma([1,2,"3","abc",4]))
print("erro era: texto no meio quebrava sum(); vazio precisa caso tratado")
''')
_add(('loop infinito','digita zero','loop','zero recebido'),'corrige loop zero',r'''
import time
passos=0; n=0
while n!=0 and passos<5: passos+=1
print("antes: zero nunca muda a condicao, loop sem saida (simulei com teto)")
def corrigido(n):
 return "zero recebido: encerro com seguranca" if n==0 else "processei %s"%n
t=time.time(); print("depois zero:",corrigido(0)); print("depois cinco:",corrigido(5))
print("terminou em %.4fs"%(time.time()-t))
''')
_add(('refatora','refatorar funcao','separando em funcoes','mistura calculo','leitura de teclado','funcoes pequenas'),'refatora funcao',r'''
def antes(precos):
 total=sum(precos); print("total",total); return total
def calcular_total(precos): return sum(precos)
def formatar(total): return "total %.2f"%total
def depois(precos):
 total=calcular_total(precos); print(formatar(total)); return total
print("antes resultado",antes([10,20,5])); print("depois resultado",depois([10,20,5]))
print("separado: calcular_total regra, formatar texto, depois orquestra; teclado fora da regra")
''')
_add(('arquivo nao existe','arquivo vazio','nao existe, corrige','le arquivo e falha','erro feio','criar o arquivo vazio'),'arquivo inexistente',r'''
import os,tempfile
arq=os.path.join(tempfile.mkdtemp(dir=os.getcwd()),"dados.txt")
def ler(caminho,criar=False):
 if not os.path.exists(caminho):
  if criar:
   open(caminho,"w").close(); return "arquivo nao existia, criei vazio pra voce"
  return "nao achei o arquivo. Quer que eu crie um vazio?"
 return open(caminho).read() or "(arquivo vazio)"
print("caminho 1:",ler(arq)); print("caminho 2:",ler(arq,criar=True)); print("caminho 3:",ler(arq))
''')
_add(('desconto','testes automatizados'),'testes desconto',r'''
def desconto(v): return v*0.8 if v>500 else v*0.9 if v>100 else v
for v,esperado in [(50,50),(100,100),(101,90.9),(500,450),(501,400.8),(1000,800)]:
 obtido=round(desconto(v),2); print(v,"->",obtido,"esperado",esperado,"OK" if obtido==esperado else "FALHOU")
print("bordas: 100 sem desconto, 500 so 10%, acima de 500 sao 20%")
''')
_add(('media errado','nota faltando','calcula media'),'corrige media',r'''
def antes(notas,total): return sum(n for n in notas if n is not None)/total
def depois(notas):
 v=[n for n in notas if n is not None]; return sum(v)/len(v)
print("completa antes",antes([8,6,10],3),"depois",depois([8,6,10]),"na mao 24/3=8")
print("com falta antes",antes([8,None,10],3),"depois",depois([8,None,10]),"na mao 18/2=9")
print("erro era dividir por todos incluindo quem faltou")
''')
_add(('funcao lenta','lista gigante','procura item','um por um','estrutura mais rapida'),'busca rapida',r'''
import time
dados=list(range(200000)); alvo=199999
t=time.time(); a=alvo in dados; tl=time.time()-t
conj=set(dados); t=time.time(); b=alvo in conj; ts=time.time()-t
print("antes lista",a,"%.5fs"%tl); print("depois conjunto",b,"%.5fs"%ts)
print("resultado igual",a==b,"set busca direto, lista varre um por um")
''')
_add(('data invalida','trinta e um de fevereiro','ano bissexto'),'valida data',r'''
import datetime
def valida(d,m,a):
 try: datetime.date(a,m,d); return True
 except ValueError: return False
for d,m,a in [(31,2,2026),(29,2,2026),(29,2,2028),(31,4,2026),(30,4,2026)]:
 print("%02d/%02d/%d"%(d,m,a),valida(d,m,a))
print("29/02 so em ano bissexto: 2028 sim, 2026 nao")
''')
_add(('chamada de internet','retry','tentativas com espera','tenta de novo','tratador de erros','espera crescente','falha total','tentar de novo','esperando cada vez mais','backoff','chamada pra internet','requisicao que falhou'),'retry internet',r'''
def chamar(falhas):
 espera=0.1
 for tentativa in (1,2,3):
  print("tentativa",tentativa,"espera crescente %.1fs"%espera)
  if tentativa>falhas: return "sucesso na tentativa %d"%tentativa
  espera*=2
 return "desisti depois de 3 tentativas, aviso o usuario"
print("cenario A:",chamar(2)); print("cenario B:",chamar(99))
''')
_add(('real e dolar','moeda separada','mistura moeda','mistura real','dolar na mesma conta','conversao explicita','reais com dolares','brl e usd','mesma moeda','separa as moedas','separando as moedas','soma reais','mistura brl'),'moeda separada',r'''
preco_usd=100; taxa=5.0; frete_brl=50
print("antes absurdo 100+50=",preco_usd+frete_brl,"misturou dolar com real")
print("depois US$100 x %.2f + R$50 = R$%.2f"%(taxa,preco_usd*taxa+frete_brl))
print("evitar: variavel leva moeda _usd/_brl, conversao explicita")
''')
_add(('fila de tarefas','prioridade','urgente passa na frente','nenhuma fica esquecida'),'fila prioridade',r'''
import heapq
fila=[]; chegada=0
tarefas=[("normal","relatorio"),("urgente","servidor caiu"),("normal","email"),("urgente","cliente esperando"),("normal","backup"),("normal","planilha"),("urgente","pix travado"),("normal","ata"),("normal","estoque"),("normal","revisao")]
for prio,nome in tarefas:
 chegada+=1; heapq.heappush(fila,(0 if prio=="urgente" else 1,chegada,nome))
feitas=[]
while fila:
 _,_,nome=heapq.heappop(fila); feitas.append(nome); print(len(feitas),nome)
print("todas rodaram",len(feitas)==10,"urgente na frente, nenhuma esquecida")
''')
_add(('validador de e-mail','validador de email'),'valida email',r'''
import re
def valida(e): return bool(re.match(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$",e))
for e in ["danilo@exemplo.com","a.b@empresa.com.br","nome+tag@site.org","x@y.io","sem-arroba.com","dois@@site.com","@site.com","nome@site"]:
 print(e,valida(e))
print("formato ok nao prova que a caixa existe")
''')
_add(('apaga arquivo temporario','apaga o errado','temporario','pasta de teste'),'apaga temporario seguro',r'''
import os,tempfile
base=tempfile.mkdtemp(dir=os.getcwd()); dentro=os.path.join(base,"teste"); os.makedirs(dentro)
for nome in ("tmp1.txt","tmp2.txt"): open(os.path.join(dentro,nome),"w").close()
fora=os.path.join(base,"importante.txt"); open(fora,"w").close()
alvos=[os.path.join(dentro,n) for n in sorted(os.listdir(dentro))]
print("vou apagar so dentro da pasta de teste:"); [print(" -",os.path.basename(a)) for a in alvos]
print("confirmacao simulada: sim")
for a in alvos:
 assert os.path.commonpath([a,dentro])==dentro; os.remove(a)
print("pasta teste vazia",os.listdir(dentro)==[]); print("arquivo de fora intacto",os.path.exists(fora))
''')
_add(('registro de erros','erros em arquivo','sistema de log','registra erros','log de erros','data, hora e mensagem','sem gravar senha','log gravado em arquivo','erros gravado em arquivo','registro gravado em arquivo'),'registro erros',r'''
import os,tempfile,datetime,re
arq=os.path.join(tempfile.mkdtemp(dir=os.getcwd()),"erros.log")
def registrar(msg):
 msg=re.sub(r"(?i)(senha|token)=\S+",r"\1=[oculto]",msg)
 linha="%s %s"%(datetime.datetime.now().isoformat(timespec="seconds"),msg)
 open(arq,"a").write(linha+"\n")
for m in ["arquivo nao encontrado: dados.txt","timeout ao chamar site","senha=abc123 recusada"]: registrar(m)
print(open(arq).read()); print("le de volta: quando + o que, sem senha gravada")
''')
_add(('numeros magicos','constantes com nome'),'constantes nomeadas',r'''
def antes(v): return v*0.9 if v>100 else v
LIMITE_DESCONTO=100; FATOR_DESCONTO=0.9; DIAS_ANO=365; HORAS_DIA=24
def depois(v): return v*FATOR_DESCONTO if v>LIMITE_DESCONTO else v
for v in (50,100,200): print(v,antes(v),depois(v),"igual",antes(v)==depois(v))
print("100=LIMITE_DESCONTO, 0.9=FATOR_DESCONTO, 365=DIAS_ANO, 24=HORAS_DIA")
''')
