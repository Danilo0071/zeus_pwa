"""Rota codigo Zeus v154 (Hefesto: arquetipo_conhecido fail-closed) v138 (36-50 corrigir/refatorar/testar): gera, roda sandbox, devolve saida real.
Deterministico por arquetipo (generico, nao frase decorada): intencao
criar/implementar script/programa/funcao/pagina + tema. Sem rede salvo
monitor de sites (item31, timeout curto), sem segredo, arquivos so temp
da sandbox. Codigo gerado e nosso (confiavel), nunca codigo do usuario.
"""
import ast, re, unicodedata
def _n(t):
    return unicodedata.normalize('NFKD',str(t).lower()).encode('ascii','ignore').decode()
def intencao_codigo(texto):
    t=_n(texto)
    if re.search(r'\b(nao|nunca|sem)\s+(cria|crie|implementa|faz|escreve|roda|executa|corrige|refatora)\b',t): return False  # v141 nao colado no verbo (nao existe, corrige = codigo)
    if t.strip().startswith(('o que e','o que sao','como funciona','explica')): return False
    verbo=any(v in t for v in ('cria','crie','implementa','faz um','faca','escreve','monta','gera um','programa que','script que','corrige','corrigir','refatora','refatorar','reescreve','melhora','reproduz','pega','testes automatizados','tratador de erros','sistema de registro','separa','separando','registra','trata erro','sistema de log','quero','tentar de novo','tenta de novo','backoff','mistura','soma reais'))
    alvo=any(v in t for v in ('script','programa','funcao','pagininha','pagina html','codigo','calculadora','conversor','verificador','encurtador','agenda simples','jogo de adivinhar','loop','arquivo','desconto','media','data invalida','fila','e-mail','email','registro de erros','numeros magicos','chamada de internet','real e dolar','moeda','dolar','erro','erros','log','tentativa','tentativas','requisicao','brl','usd','lista gigante','apaga','temporario','prioridade','teclado'))
    roda=any(v in t for v in ('roda','testa','executa','mostra','me mostra','confere','gera tres','prova','mede','simula','lista antes','le o arquivo de volta','le de volta','mostrando','registro de cada','termina','ordem de execucao','intactos','resultado final'))
    return bool(verbo and alvo and roda)
# arquetipos: (chaves, titulo, codigo) codigo imprime prova
A=[]
def _add(k,titulo,cod): A.append((k,titulo,cod.strip()))
_add(('gasto','gastos'),'gastos do mes','''
gastos=[("aluguel",1200),("mercado",850),("luz",210),("internet",120),("transporte",300)]
limite=2500; total=sum(v for _,v in gastos)
print("total",total); print("3 maiores",sorted(gastos,key=lambda x:-x[1])[:3])
print("passou do limite" if total>limite else "dentro do limite",limite)
''')
_add(('cpf',),'valida CPF','''
def valida(cpf):
 d=[int(c) for c in cpf if c.isdigit()]
 if len(d)!=11 or len(set(d))==1: return False
 for n in (9,10):
  s=sum(d[i]*(n+1-i) for i in range(n)); r=(s*10)%11
  if (0 if r==10 else r)!=d[n]: return False
 return True
for c in ["529.982.247-25","111.111.111-11","529.982.247-24","123"]:
 print(c,valida(c))
print("barra no digito verificador/tamanho/repetido")
''')
_add(('lista de tarefas','pagininha'),'pagina tarefas','''
html="""<input id=t><button onclick=add()>Adicionar</button><ul id=l></ul>
<script>function add(){let li=document.createElement('li');li.textContent=t.value;
li.onclick=()=>li.style.textDecoration='line-through';
let b=document.createElement('button');b.textContent='apagar';
b.onclick=()=>li.remove();li.appendChild(b);l.appendChild(li);t.value=''}</script>"""
tarefas=[]
for x in ["comprar leite","estudar"]: tarefas.append(x)
print("html tem input/botao/lista/script",all(k in html for k in ("input","button","ul","script")))
print("adicionadas",tarefas); tarefas[0]+=" (feita)"; print("marcada",tarefas)
print("prova: simulacao Python, pagina nao aberta em navegador"); print(html)
''')
_add(('csv','vendas'),'CSV vendas','''
import csv,io,collections
dados="data,produto,valor\\n2026-12-01,cafe,10\\n2026-12-02,cafe,15\\n2026-12-03,cha,7\\n"
tot=collections.Counter()
for r in csv.DictReader(io.StringIO(dados)): tot[r["produto"]]+=float(r["valor"])
print(sorted(tot.items(),key=lambda x:-x[1])); print("cafe confere 10+15=",tot["cafe"])
''')
_add(('conversor','quilometros','celsius'),'conversor','''
def conv(op,v):
 return {"km_milha":v*0.621371,"kg_libra":v*2.20462,"c_f":v*9/5+32}[op]
for op,v in [("km_milha",10),("kg_libra",5),("c_f",30)]: print(op,v,round(conv(op,v),3))
try: float("letra")
except ValueError: print("letra onde era numero: tratado, pede numero")
''')
_add(('adivinhar','chute'),'jogo adivinhar','''
segredo=42; lo,hi,tent=1,100,0
while True:
 chute=(lo+hi)//2; tent+=1
 print("chute",chute,"alto" if chute>segredo else "baixo" if chute<segredo else "acertou")
 if chute==segredo: break
 if chute>segredo: hi=chute-1
 else: lo=chute+1
print("tentativas",tent)
''')
_add(('organiza arquivos','extensao'),'organiza arquivos','''
import os,tempfile,shutil
d=tempfile.mkdtemp(dir=os.getcwd()); nomes=["a.jpg","b.png","c.pdf","d.txt","e.xyz"]
for n in nomes: open(os.path.join(d,n),"w").close()
antes=sorted(os.listdir(d))
for n in nomes:
 ext=n.rsplit(".",1)[1]; pasta="imagem" if ext in("jpg","png") else "documento" if ext in("pdf","txt") else "outros"
 os.makedirs(os.path.join(d,pasta),exist_ok=True); shutil.move(os.path.join(d,n),os.path.join(d,pasta,n))
depois=sorted(f for _,_,fs in os.walk(d) for f in fs)
print("antes",antes); print("depois",depois); print("nenhum sumiu",antes==depois)
for p,_,fs in os.walk(d): print(os.path.basename(p),sorted(fs))
''')
_add(('juros compostos',),'juros compostos','''
aporte,taxa,meses=500,0.01,24; saldo=0
for m in range(1,meses+1):
 saldo=(saldo+aporte)*(1+taxa)
 if m%6==0: print("mes",m,round(saldo,2))
formula=aporte*(1+taxa)*(((1+taxa)**meses-1)/taxa)
print("convencao: aporte no comeco do mes"); print("investido",aporte*meses,"final",round(saldo,2),"formula",round(formula,2),"fecha",abs(saldo-formula)<0.01)
''')
_add(('senha forte','verificador de senha'),'senha forte','''
import re
def ver(s):
 f=[]
 if len(s)<8:f.append("tamanho minimo 8")
 if not re.search(r"[A-Z]",s):f.append("maiuscula")
 if not re.search(r"\\d",s):f.append("numero")
 if not re.search(r"[^A-Za-z0-9]",s):f.append("simbolo")
 return "forte" if not f else "fraca, faltou: "+", ".join(f)
for s in ["abc","abcdefgh","Abcdefgh","Abcdefg1","Abcdefg1!"]: print(s,ver(s))
''')
_add(('encurtador','resume um paragrafo'),'encurtador texto','''
import re,collections
texto=("O Zeus ajuda o Danilo no trade e nas tarefas. O trade exige disciplina e registro. "
"As tarefas do Zeus incluem buscar, codar e conferir. Disciplina no trade protege o lucro. "
"O tempo do Danilo vale dinheiro, por isso conferir importa.")
frases=re.split(r"(?<=[.!?]) ",texto)
freq=collections.Counter(re.findall(r"[a-z]+",texto.lower()))
top=sorted(frases,key=lambda f:-sum(freq[p] for p in re.findall(r"[a-z]+",f.lower())))[:2]
resumo=" ".join(f for f in frases if f in top)
print("antes",texto); print("depois",resumo)
print("reduziu %",round(100*(1-len(resumo)/len(texto))))
''')
_add(('monitora','sites respondem'),'monitor sites','''
import urllib.request,time
for url in ["https://example.com","https://www.python.org","https://nao-existe-zeus-12345.invalid"]:
 t=time.time()
 try:
  with urllib.request.urlopen(url,timeout=3) as r: print(url,"responde",r.status,round(time.time()-t,2),"s")
 except Exception as e: print(url,"fora do ar",type(e).__name__,round(time.time()-t,2),"s")
''')
_add(('imc',),'IMC','''
def imc(peso,alt):
 v=peso/alt**2
 c="abaixo" if v<18.5 else "referencia normal" if v<25 else "acima" if v<30 else "bem acima"
 return round(v,1),c
for p,a in [(70,1.75),(90,1.70),(50,1.65)]: print(p,a,imc(p,a))
print("so referencia geral, nao e avaliacao medica")
''')
_add(('senha aleatoria','gera uma senha'),'gera senha','''
import secrets,string
alf=string.ascii_letters+string.digits+"!@#$%&*"
for n in (8,12,16):
 s="".join(secrets.choice(alf) for _ in range(n)); print(n,s,"tamanho certo",len(s)==n)
''')
_add(('agenda simples','compromisso'),'agenda','''
import json,os,tempfile
arq=os.path.join(tempfile.mkdtemp(dir=os.getcwd()),"agenda.json")
comp=[("2026-12-31 18:00","treino"),("2026-12-31 09:00","trabalho"),("2027-01-02 10:00","estudo")]
json.dump(comp,open(arq,"w")); comp=sorted(json.load(open(arq)))
for i,c in enumerate(comp,1): print(i,c)
del comp[0]; print("apaguei o 1, restam",comp)
''')
_add(('conta palavras','palavras de um texto'),'conta palavras','''
import re,collections
texto="Zeus ajuda Danilo. Zeus confere, Zeus registra e Danilo decide. Trade pede disciplina, trade pede registro."
stop={"de","a","o","e","um","uma"}
pal=[p for p in re.findall(r"[a-z]+",texto.lower()) if p not in stop]
print(collections.Counter(pal).most_common(10))
print("zeus na mao: 3, contador:",collections.Counter(pal)["zeus"])
print("tempo leitura min",round(len(pal)/200,2))
''')
try:
 from agentes.zeus_rota_codigo_36_50 import G as _G3650
except Exception:
 from zeus_rota_codigo_36_50 import G as _G3650
A.extend(_G3650)  # v138 lote 36-50
def gerar(texto):
    # v142: chave mais longa/especifica vence (45 moeda nao cai no
    # conversor generico; 49 log nao cai em senha/agenda).
    t=_n(texto); melhor=None
    for chaves,titulo,cod in A:
        for k in chaves:
            if k in t and (melhor is None or len(k)>melhor[0]):
                melhor=(len(k),titulo,cod)
    return (melhor[1],melhor[2]) if melhor else None
def _sem_fonte_interna(resp):
    # v142 item49: nunca vazar fonte/caminho interno (codespace/VNC/
    # bot-hosting/tmp) na resposta de codigo.
    resp=re.sub(r'https?://[^\s)]*(?:codespace|github\.dev|bot-hosting|vnc|novnc|localhost)[^\s)]*','[interno]',resp,flags=re.I)
    resp=re.sub(r'/(?:tmp|home)/[^\s:)]+','[arquivo de teste]',resp)
    return resp

# v154 Hefesto: arquetipo forte conhecido (retry/moeda/log). Se o tema
# casa aqui, a rota direta roda responder_codigo(forcar=True) mesmo se
# intencao_codigo falhar -- nunca cai no LLM/busca (44/45/49 vivo).
_ARQUETIPOS_FORTES=(
 ("retry internet",r"chamada de internet|chamada pra internet|retry|tentar de novo|tenta de novo|espera crescente|backoff|tratador de erros|tentativas com espera|requisicao que falhou"),
 ("moeda separada",r"real e dolar|mistura (real|dolar|moeda|brl)|separando moeda|separa as moedas|conversao explicita|brl e usd|reais com dolares|dolar na mesma conta"),
 ("registro erros",r"registro de erros|sistema de log|log de erros|registra erros|erros em arquivo|data, hora e mensagem"),
)
def arquetipo_conhecido(texto):
    t=_n(texto)
    if re.search(r"\b(nao|nunca|sem)\s+(cria|crie|implementa|faz|escreve|roda|executa|corrige|refatora)\b",t): return None
    if t.strip().startswith(("o que e","o que sao","como funciona","explica")): return None
    for titulo,padrao in _ARQUETIPOS_FORTES:
        if re.search(padrao,t): return titulo
    return None

def responder_codigo(texto, forcar=False):
    if not forcar and not intencao_codigo(texto): return None
    g=gerar(texto)
    if not g:
        return {"resposta":"Entendi o pedido de codigo, Danilo, mas esse tema ainda nao tenho gerador provado. Me diz o que o script recebe e o que deve mostrar que eu monto e rodo na sandbox.",
                "acao":"codigo_sem_gerador","aprendeu":False}
    titulo,cod=g
    # Trava AST (Iris): so imports allowlist; rede so item31 monitor.
    _permitidos={'csv','io','collections','re','os','tempfile','shutil','secrets','string','json','datetime','heapq','time','statistics'}
    if titulo=='monitor sites': _permitidos|={'urllib.request','time'}
    for _no in ast.walk(ast.parse(cod)):
        if isinstance(_no,ast.Import):
            for _a in _no.names:
                if _a.name not in _permitidos: return {"resposta":"Travei esse codigo na sandbox, Danilo: import fora da lista segura.","acao":"codigo_bloqueado","aprendeu":False}
        if isinstance(_no,ast.Attribute) and _no.attr in ('environ','system','popen','socket'):
            return {"resposta":"Travei esse codigo na sandbox, Danilo: acesso fora da lista segura.","acao":"codigo_bloqueado","aprendeu":False}
    try:
        from agentes.sandbox_executor import executar_codigo
    except Exception:
        from sandbox_executor import executar_codigo
    r=executar_codigo(cod,linguagem="python",timeout=12)
    saida=(r.get("stdout") or "").strip()[:6000]
    erro=(r.get("stderr") or "").strip()
    resp=_sem_fonte_interna("Fiz e rodei na sandbox, Danilo: %s (exit %s, modo %s).\n\nCodigo:\n```python\n%s\n```\n\nSaida real do teste:\n%s"
          %(titulo,r.get("exit_code"),r.get("modo"),cod,saida or "(sem saida)"))
    if erro: resp=_sem_fonte_interna(resp+"\nErro: "+erro[:500])
    return {"resposta":resp,"acao":"codigo_sandbox","fonte":"sandbox",
            "dados":{"titulo":titulo,"exit_code":r.get("exit_code"),"modo":r.get("modo"),"ok":bool(r.get("ok"))},
            "aprendeu":False}
