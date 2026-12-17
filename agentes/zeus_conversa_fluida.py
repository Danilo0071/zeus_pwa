"""Conversa fluida Danilo: memoria em camadas, retrieval seletivo, correcao
sobrescreve, governanca curta. Deterministico, sem LLM/segredo/trader.
Uso: estado=EstadoConversa(); responder_local(estado,msg) -> str|None
(None = segue fluxo normal com montar_prompt(estado,msg))."""
import re, unicodedata
SYSTEM=("Fale natural, direto e curto, como parceiro que ja acompanha o contexto. "
"Sem aberturas mecanicas, sem 'segundo minha memoria', sem palavra magica. "
"Resolva referencias pelo contexto; correcao nova e a verdade atual. "
"Nunca invente fato/numero/status. Faltou dado critico: pergunta curta. "
"Grafia aproximada vale (patinga/patinho=Ipatinga); saida sempre Ipatinga MG. "
"So a informacao pedida; link/endereco so se pedir ou oferecer uma vez.")
LONG={"usuario":"Danilo","papel":"validador final",
 "zeus":"aplicacao Python propria, memoria R2+B2, Telegram texto/audio, avatares",
 "escopo_fora":["Instagram","e-mail"],
 "canais":["Telegram"],
 "robo_trade":"codigo separado do chat Zeus; compartilham armazenamento B2",
 "governanca":"patch critico/trader so com validacao explicita de Danilo"}
def _n(s):
 s=unicodedata.normalize("NFKD",s.lower());return "".join(c for c in s if not unicodedata.combining(c))
class EstadoConversa:
 def __init__(self,pendencias=None):
  self.curto=[];self.trabalho={"topico":"","pendencias":list(pendencias or []),
   "decisoes":[]};self.longo=dict(LONG);self.agentes_validados=[];self.foco=None
 def registrar(self,role,txt):
  self.curto=(self.curto+[{"role":role,"content":txt}])[-12:]
def normalizar_cidade(t):
 return re.sub(r"\b(patinga|patinho|ipatinga)\b","Ipatinga MG",t,flags=re.I)
def contexto_relevante(estado,msg):
 m=_n(msg);out={}
 if any(k in m for k in("zeus","agente","patch","codigo","canal","telegram")):out["zeus"]=estado.longo["zeus"]
 if "b2" in m or "trade" in m:out["robo_trade"]=estado.longo["robo_trade"]
 if any(k in m for k in("patch","aplicar","valid")):out["governanca"]=estado.longo["governanca"]
 return out
def montar_prompt(estado,msg):
 return {"system":SYSTEM,"contexto":contexto_relevante(estado,msg),
  "trabalho":estado.trabalho,"historico":estado.curto[-12:],"mensagem":msg}
def responder_local(estado,msg):
 m=_n(msg);estado.registrar("user",msg);r=None
 ag=re.search(r"agentes?\s*#?(\d+)\s*(?:ate|a|-)\s*#?(\d+).*valida",m)
 foco=re.search(r"foco.*#(\d+)",m)
 if ag:
  estado.agentes_validados=list(range(int(ag.group(1)),int(ag.group(2))+1))
  if foco:estado.foco=int(foco.group(1))
  r=f"Anotado: #{estado.agentes_validados[0]}-#{estado.agentes_validados[-1]} validados"+(f", foco so no #{estado.foco}." if estado.foco else ".")
 elif "qual agente" in m and "validacao" in m and estado.foco:
  r=f"So o #{estado.foco}."
 elif "patch" in m and ("direto" in m or "aplicar" in m or "aplica" in m):
  r="Preparo o patch e te mostro; aplico no principal so com teu ok. Pode mandar?"
 elif "b2" in m and "trade" in m:
  r="Afeta sim no armazenamento: o robo de trade e codigo separado do chat, mas os dois usam a B2. Mudanca de formato la pede conferir os dois lados."
 elif "canais" in m and "telegram" in m:
  estado.longo["canais"]=["Telegram"];r="Fechado: so Telegram por enquanto. Instagram e e-mail seguem fora."
 elif "aquela outra coisa" in m or "outra coisa que" in m:
  r="Tiro tambem: fica so o Telegram, sem Instagram e sem e-mail."
 elif "pendente" in m or "deixou pendente" in m:
  p=estado.trabalho["pendencias"]
  r=("Pendente: "+"; ".join(p[:3])+".") if p else "Nada pendente registrado aqui. Me diz o que ficou e eu sigo daí."
 elif "zeus" in m and ("rapido" in m or "pesando" in m or "lento" in m):
  r="O que pesa e contexto grande e busca repetida. Caminho: memoria em camadas, so o trecho relevante e caminho aprendido salvo pra nao repetir decisao."
 if r:estado.registrar("assistant",r)
 return r
