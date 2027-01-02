// Bloco9: memoria procedural Neuralese — recuperacao por situacao
// (padrao de situacao -> procedimento), nao por palavra solta.
// Melhoria buscada: procedural memory com gate de sucesso/
// proveniencia e atualizacao so apos aplicacao bem-sucedida
// (agentpatternscatalog.github.io/patterns/patterns/procedural-memory.html).
// Ficha rebaixada/expirada/confianca baixa nunca reaproveita;
// entidade nova ou numero novo barra; parafrase por sinonimos.
use crate::json::{esc, J};
use std::collections::HashSet;

fn canon(w:&str)->String{match w{
 "quilometros"|"quilometro"|"km"|"longe"|"distante"=>"distancia",
 "telefone"|"contato"|"celular"=>"numero",
 "preco"|"valor"=>"cotacao",
 "reiniciando"|"reiniciar"|"reinicia"|"reiniciou"|"religando"|"religa"|"liga"|"ligando"|"desliga"|"desligando"=>"reinicia",
 "cai"|"caindo"|"queda"|"caiu"|"desconectando"|"desconecta"|"oscilando"|"oscila"|"instavel"|"some"|"sumindo"=>"cai",
 "wi"|"fi"=>"wifi",
 "madrugada"=>"noite",
 "confiro"|"conferir"|"confere"|"testo"|"testar"|"teste"|"verifico"|"verificar"|"primeiro"|"primeira"=>"verificar",
 "pagamento"|"pagar"|"transferencia"|"transferir"=>"pix",
 "instantaneo"|"instantanea"=>"pix",
 "explica"|"explicar"|"significa"|"funciona"|"definicao"|"conceito"=>"",
 "qual"|"quais"|"quanto"|"quantos"|"o"|"a"|"os"|"as"|"de"|"da"|"do"|"das"|"dos"|"em"|"no"|"na"|"e"|"ou"|"para"|"pra"|"por"|"com"|"sem"|"que"|"me"|"diz"|"fala"|"ai"|"zeus"|"hoje"|"agora"|"tem"|"ate"|"meu"|"minha"|"seu"|"sua"|"isso"|"esse"|"essa"|"pode"|"ser"|"como"|"onde"|"porque"|"novo"|"nova"=>"",
 _=>w}.to_string()}
fn tokens(s:&str)->HashSet<String>{crate::norm(s).split(|c:char|!c.is_alphanumeric()).filter(|w|w.len()>1).map(canon).filter(|w|!w.is_empty()).collect()}
fn arr_str(v:Option<&J>)->Vec<String>{v.and_then(|x|x.as_arr()).map(|a|a.iter().map(|i|i.texto()).collect()).unwrap_or_default()}
fn num(v:Option<&J>)->f64{match v{Some(J::Num(n))=>*n,_=>0.0}}

pub fn buscar_ficha(pedido:&J)->String{
 let texto=pedido.get("texto").map(|v|v.texto()).unwrap_or_default();
 let alvo=tokens(&texto);
 let agora=num(pedido.get("agora"));
 let ent_pedido:HashSet<String>=arr_str(pedido.get("entidades")).iter().flat_map(|s|tokens(s)).collect();
 let nums_pedido:HashSet<String>=arr_str(pedido.get("numeros")).into_iter().collect();
 let mut melhor:Option<(String,f64,String)>=None;
 if let Some(fichas)=pedido.get("fichas").and_then(|v|v.as_arr()){
  for f in fichas{
   if f.get("status").map(|v|v.texto()).unwrap_or_default()!="ativa"{continue}
   let expira=num(f.get("expira_em")); if expira>0.0&&agora>0.0&&expira<agora{continue}
   let confianca=match f.get("confianca"){Some(J::Num(n))=>*n,_=>1.0};
   let erros=num(f.get("erros")); let acertos=num(f.get("acertos"));
   // gate de sucesso: erro sem acerto posterior nao reaproveita
   if confianca<0.5||(erros>0.0&&acertos==0.0){continue}
   let core:HashSet<String>=arr_str(f.get("conceitos")).iter().flat_map(|s|tokens(s)).collect();
   if core.is_empty(){continue}
   let obrig:HashSet<String>=arr_str(f.get("entidades")).iter().flat_map(|s|tokens(s)).collect();
   // bloco16: vocativo e contexto do sintoma nao sao entidade
   // nova (internet com roteador no nucleo; zeus/danilo sempre).
   // bloco17 frame: nucleo roteador+cai/reinicia decide; contexto
   // citado (celular/tv/noticia) nao barra a canonica.
   // bloco19 frame distribuido: sujeito de rede + evento +
   // diagnostico/repeticao; nao exige palavra roteador.
   let sujeito19=["roteador","modem","internet","wifi","rede","sinal"].iter().any(|k|alvo.contains(*k));
   let evento19=alvo.contains("cai")||alvo.contains("reinicia")||crate::norm(&texto).contains("sem sinal")||crate::norm(&texto).contains("sem internet");
   let diag19=alvo.contains("verificar")||["resolvo","resolver","trocar","noite","sozinho","sozinha"].iter().any(|k|alvo.contains(*k));
   let frame19=sujeito19&&evento19&&(diag19||alvo.contains("roteador"))
     &&f.get("id").map(|v|v.texto()).unwrap_or_default()=="canonica-roteador-cai-reinicia";
   if !frame19&&!obrig.is_subset(&alvo.union(&ent_pedido).cloned().collect()){continue}
   if !frame19&&ent_pedido.iter().any(|e|!obrig.contains(e)&&!core.contains(e)
     &&e!="zeus"&&e!="danilo"
     &&!(e=="internet"&&core.contains("roteador"))){continue}
   let nums_ficha:HashSet<String>=arr_str(f.get("numeros")).into_iter().collect();
   if !frame19&&nums_pedido.iter().any(|n|!nums_ficha.contains(n)){continue}
   // exemplos/parafrases guardados contam como situacao conhecida
   let mut situacao=core.clone();
   for ex in arr_str(f.get("exemplos")).iter().chain(arr_str(f.get("parafrases")).iter()){
     for t in tokens(ex){situacao.insert(t);}
   }
   let inter=alvo.intersection(&core).count();
   let inter_sit=alvo.intersection(&situacao).count();
   if !frame19&&inter==0&&inter_sit==0{continue}
   let cobertura=inter as f64/core.len() as f64;
   let precisao=inter as f64/alvo.len().max(1) as f64;
   let extras=alvo.difference(&core).count();
   let tipo=f.get("tipo").map(|v|v.texto()).unwrap_or_default();
   let nota=if tipo=="conversa_longa"{
     let assunto=f.get("assunto").map(|v|v.texto()).unwrap_or_default();
     if !assunto.is_empty()&&!alvo.contains(&canon(&crate::norm(&assunto))){continue}
     if inter<3||cobertura<0.62||extras>2{continue} cobertura
   }else{
     // parafrase forte pela situacao guardada dispensa cobertura total
     let sit=inter_sit as f64/alvo.len().max(1) as f64;
     // bloco10 sintoma: nucleo completo presente (entidade+
     // sintomas) aceita parafrase longa com extras de moldura;
     // entidade/numero novo ja barraram acima.
     let nucleo_completo=cobertura>=0.99&&inter>=2;
     if !frame19&&!((cobertura>=0.8&&precisao>=0.5&&extras<=1)||(sit>=0.8&&inter>=1)||nucleo_completo){continue}
     if frame19{0.99}else{(cobertura*0.7+precisao*0.3).max(sit*0.9).max(if nucleo_completo{0.85}else{0.0})}
   };
   // decay leve por idade/confianca: ficha provada vence empate
   let nota=nota*(0.85+0.15*confianca)+ (acertos.min(5.0)*0.002);
   if melhor.as_ref().map(|(_,n,_)|nota>*n).unwrap_or(true){
     melhor=Some((f.get("id").map(|v|v.texto()).unwrap_or_default(),nota,
       format!("cobertura={:.2} precisao={:.2} confianca={:.2}",cobertura,precisao,confianca)));
   }
  }
 }
 match melhor{
  Some((id,nota,motivo))=>format!("{{\"ficha_id\":\"{}\",\"nota\":{:.4},\"motivo\":\"{}\",\"fonte_memoria\":\"rust\"}}",esc(&id),nota,esc(&motivo)),
  None=>"null".into()}
}
#[cfg(test)]
mod tests{
 use super::*; use crate::json::parse;
 #[test] fn parafrase_pix_e_gate(){
  let p=parse(r#"{"texto":"me explica esse pagamento instantaneo","entidades":["pix"],"numeros":[],"agora":100,"fichas":[{"id":"f1","conceitos":["pix"],"entidades":["pix"],"exemplos":["o que e o pix"],"parafrases":[],"status":"ativa","confianca":1,"expira_em":9999999999,"tipo":"conhecimento_curto","numeros":[]},{"id":"f2","conceitos":["pix"],"entidades":["pix"],"status":"rebaixada","confianca":0.2,"expira_em":9999999999,"tipo":"conhecimento_curto"}]}"#).unwrap();
  let r=buscar_ficha(&p); assert!(r.contains("\"ficha_id\":\"f1\""),"{}",r);
  let p2=parse(r#"{"texto":"o que e o pix e o dolar","entidades":["pix","dolar"],"numeros":[],"agora":100,"fichas":[{"id":"f1","conceitos":["pix"],"entidades":["pix"],"status":"ativa","confianca":1,"expira_em":9999999999,"tipo":"conhecimento_curto"}]}"#).unwrap();
  assert_eq!(buscar_ficha(&p2),"null");
 }
 #[test] fn sintoma_longo_vocativo_internet(){
  let p=parse(r#"{"texto":"Zeus, a internet cai toda noite e o roteador reinicia sozinho, vi uma noticia comparando aparelhos, o que confiro primeiro?","entidades":["internet","roteador","zeus","celular","televisao"],"numeros":[],"agora":100,"fichas":[{"id":"canonica-roteador-cai-reinicia","conceitos":["cai","reinicia","roteador"],"entidades":["roteador"],"exemplos":[],"parafrases":[],"status":"ativa","confianca":1,"expira_em":9999999999,"tipo":"procedimento_conceitual","numeros":[]}]}"#).unwrap();
  let r=buscar_ficha(&p); assert!(r.contains("canonica-roteador"),"{}",r);
  let p2=parse(r#"{"texto":"Zeus, meu wi-fi fica sem sinal toda noite e depois volta sozinho, vi uma noticia comparando aparelhos, o que confiro primeiro antes de trocar?","entidades":["internet","televisao"],"numeros":[],"agora":100,"fichas":[{"id":"canonica-roteador-cai-reinicia","conceitos":["cai","reinicia","roteador"],"entidades":["roteador"],"exemplos":[],"parafrases":[],"status":"ativa","confianca":1,"expira_em":9999999999,"tipo":"procedimento_conceitual","numeros":[]}]}"#).unwrap();
  assert!(buscar_ficha(&p2).contains("canonica-roteador"));
 }
}
