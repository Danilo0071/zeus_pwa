# Voz rapida: resposta curta, local sem LLM, latencia. Puro.
import re,time,unicodedata
MAX_PALAVRAS=35
def _n(s): return unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower()
def local(texto):
 t=_n(texto).strip(' ?!.')
 mapa={'oi':'Oi, Danilo!','ola':'Olá, Danilo!','beleza':'Beleza! E você?','tudo bem':'Tudo bem! E você?','obrigado':'De nada!','valeu':'Tamo junto!','que horas sao':None}
 if any(k in t for k in ('quem e voce','quem e vc','seu nome','como voce se chama')): return 'Sou o Zeus, seu agente, Danilo. Estou te ouvindo.'
 if t in ('oi quem e voce','ola quem e voce'): return 'Oi, Danilo! Sou o Zeus, seu agente.'
 if t in mapa and mapa[t]: return mapa[t]
 if 'que horas' in t or t=='horas':
  from datetime import datetime,timezone,timedelta
  return 'Agora são '+datetime.now(timezone(timedelta(hours=-3))).strftime('%H:%M')+'.'
 return None
def encurtar(texto,max_palavras=MAX_PALAVRAS):
 t=re.sub(r'[*#`>]','',texto or '').strip()
 frases=re.split(r'(?<=[.!?])\s+',t)
 out=[]
 for f in frases:
  if len(' '.join(out+[f]).split())<=max_palavras: out.append(f)
  else: break
 r=' '.join(out) or ' '.join(t.split()[:max_palavras])
 return r.strip()
def processar_rapido(texto,processar):
 ini=time.monotonic(); r=local(texto)
 fonte='local'
 if r is None: r=encurtar(str(processar(texto))); fonte='llm-curto'
 return r,{'fonte':fonte,'latencia_ms':round((time.monotonic()-ini)*1000),'palavras':len(r.split())}
