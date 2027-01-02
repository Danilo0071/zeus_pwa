// Zeus chat — primeiro arquivo Rust (sombra, só leitura).
// Espelha a fatia determinística de agentes/zeus_linguistica.py:
// continuação, correção, sequência, restrição e intenção cotidiana.
// Não executa ferramenta, não toca trade, não grava nada.
use std::io::{self, BufRead};

mod contexto;
mod dono;
mod lista;
mod memoria;
mod rota;
mod json;


// Pragmática pt-BR embutida como constantes Rust compiladas (JSON só referência,
// nunca lido em runtime). Regras: intenção>literal; clarificar só ambíguo+destrutivo;
// registro informal sem exagerar gíria.
const ACK_SIM: &[&str] = &["beleza","fechou","fechado","pode crer","isso ai","manda ver","bora","combinado"];
const ACK_SEGURAR: &[&str] = &["nem tanto","deixa quieto","perai","pera ai","espera ai","segura a onda","nao e bem isso","calma ai"];
const TEMPO_URGENTE: &[&str] = &["pra ontem","para ontem","urgente"];
const TEMPO_SEM_PRESSA: &[&str] = &["quando der","sem pressa"];
const TEMPO_PASSADO: &[&str] = &["ja foi","ja era"];
const TEMPO_AGORA: &[&str] = &["ta rolando","esta rolando","acontecendo agora"];
const TEMPO_DEPOIS: &[&str] = &["mais tarde","depois eu vejo"];
const HUMOR_SOBRECARGA: &[&str] = &["cabeca cheia","buguei","ta osso","to cansado","estressado"];
const HUMOR_ALIVIO: &[&str] = &["salvou demais","salvou"];
const HUMOR_DESABAFO: &[&str] = &["so desabafo","so queria desabafar"];
const ANAFORA: &[&str] = &["aquilo la","aquilo","o negocio de ontem","esse esquema","o de sempre","volta um passo","isso ai de ontem","aquele negocio"];
const OPS_SUBIU: &[&str] = &["subiu no ar","subiu","publicou","foi pro ar"];
const OPS_CAIU: &[&str] = &["caiu sinal","caiu","sem sinal","offline"];
const OPS_ERRO: &[&str] = &["deu pau","deu ruim","quebrou","bugou"];
const OPS_OK: &[&str] = &["rodou liso","rodou bem","funcionou"];
const OPS_MUDANCA: &[&str] = &["virou chave","virada de chave"];
const IRONIA: &[&str] = &["parabens hein","tava demorando","so que nao","imagina","que beleza hein"];
const DESTRUTIVO: &[&str] = &["apaga","deleta","exclui","compra","paga","envia","publica","manda pra"];

pub(crate) fn norm(s: &str) -> String {
    s.to_lowercase()
        .chars()
        .map(|c| match c {
            'á'|'à'|'â'|'ã' => 'a', 'é'|'ê' => 'e', 'í' => 'i',
            'ó'|'ô'|'õ' => 'o', 'ú' => 'u', 'ç' => 'c', _ => c,
        })
        .collect()
}
fn has(t: &str, pats: &[&str]) -> bool { pats.iter().any(|p| t.contains(p)) }

fn esc(s: &str) -> String {
    s.replace('\\', "\\\\").replace('"', "\\\"")
}
fn lista_json(itens: &[String]) -> String {
    let v: Vec<String> = itens.iter().map(|i| format!("\"{}\"", esc(i))).collect();
    format!("[{}]", v.join(","))
}
// Segmentos da sequencia no texto original (paridade com o Python,
// que devolve a lista, nao so a contagem de "depois").
pub(crate) fn sequencia_segmentos(bruto: &str) -> Vec<String> {
    let n = norm(bruto);
    if !n.contains("depois") { return Vec::new(); }
    // corta no " depois " do texto normalizado; os indices batem
    // porque norm() troca 1 char por 1 char (sem remover acento).
    let orig: Vec<char> = bruto.chars().collect();
    let normc: Vec<char> = n.chars().collect();
    let alvo: Vec<char> = " depois ".chars().collect();
    let mut cortes = Vec::new();
    let mut i = 0;
    while i + alvo.len() <= normc.len() {
        if normc[i..i + alvo.len()] == alvo[..] {
            cortes.push((i, i + alvo.len()));
            i += alvo.len();
        } else { i += 1; }
    }
    if cortes.is_empty() { return Vec::new(); }
    let mut segs = Vec::new();
    let mut ini = 0;
    for (a, b) in &cortes {
        segs.push(orig[ini..*a].iter().collect::<String>());
        ini = *b;
    }
    segs.push(orig[ini..].iter().collect::<String>());
    // bloco7: prefixo de comando nao gruda no 1o segmento
    // ("toca fila X"/"coloca na fila X"/"toca pra mim X" -> "X");
    // "volta pras minhas curtidas" canoniza p/ "curtidas".
    let limpa = |s: &String| -> String {
        let mut t = s.trim_matches(|c| " ,.;".contains(c)).to_string();
        // bloco8: moldura de comando nao e item da fila:
        // "Zeus, monta fila assim: toca X" / "faz a fila desse
        // jeito: X" -> "X". So corta se ha "fila" na moldura.
        {
            let n = norm(&t);
            let moldura = n.starts_with("zeus") || n.starts_with("monta")
                || n.starts_with("faz ") || n.starts_with("cria")
                || n.starts_with("organiza");
            if moldura && n.contains("fila") {
                let mut corte = None;
                for marca in ["assim:", "assim ", "desse jeito:",
                              "desse jeito ", "desta forma:",
                              "desta forma ", ":"] {
                    if let Some(p) = n.find(marca) {
                        let fim = p + marca.chars().count();
                        if corte.map(|c| fim > c).unwrap_or(true) {
                            corte = Some(fim);
                        }
                        if marca != ":" { break; }
                    }
                }
                if corte.is_none() {
                    corte = n.find(" toca ").map(|p| p + 1);
                }
                if let Some(c) = corte {
                    t = t.chars().skip(c).collect::<String>()
                        .trim_start_matches(|c| " ,.:;".contains(c))
                        .to_string();
                }
            }
        }
        loop {
            let n = norm(&t);
            let mut cortou = false;
            for pre in ["toca pra mim ", "coloca na fila ", "poe na fila ",
                        "bota na fila ", "toca fila ", "coloca fila ",
                        "fila ", "toca ", "coloca ", "poe ", "bota ",
                        "solta ", "pra mim "] {
                if n.starts_with(pre) {
                    t = t.chars().skip(pre.chars().count()).collect::<String>()
                        .trim_start().to_string();
                    cortou = true; break;
                }
            }
            if !cortou { break; }
        }
        let n = norm(&t);
        if n.contains("curtidas") && n.split_whitespace().count() <= 5 {
            return "curtidas".to_string();
        }
        t
    };
    // bloco8 melhoria fila-conjunto: item repetido nao duplica
    // (curtidas/artista uma vez, ordem original preservada).
    let mut vistos: Vec<String> = Vec::new();
    segs.iter().map(limpa)
        .filter(|s| s.chars().count() > 3)
        .filter(|s| {
            let k = norm(s);
            if vistos.contains(&k) { false }
            else { vistos.push(k); true }
        })
        .take(6).collect()
}

fn analisar(bruto: &str) -> String {
    let t = norm(bruto);
    // Nome igual ao Python (explicar_simples): o servidor compara
    // a string exata em resposta_continuacao/decompor.
    let continuacao = if has(&t, &["nao entendi", "explica de novo", "me explica", "explica melhor", "nao ficou claro", "como assim"]) { "explicar_simples" }
        else if has(&t, &["me fala de novo", "fala de novo", "repete", "diz de novo"]) { "repetir" }
        else if has(&t, &["releia", "reler", "leia de novo", "o que voce falou"]) { "reler" }
        else if has(&t, &["resume", "em resumo"]) { "resumir" }
        else { "" };
    // Correcao/pausa como no Python: perai/espera/mudei de ideia
    // tambem sao correcao (o servidor usa isso p/ nao capturar a
    // frase numa rota deterministica), nao so troca de dia.
    let correcao = has(&t, &["nao e ", "na verdade", "corrige", "correcao",
        "troca para", "troca a ", "troca o ", "muda para", "mudei de ideia",
        "em vez de", "perai", "pera ai", "espera,"])
        || (has(&t, &["segunda","terca","quarta","quinta","sexta","sabado","domingo"])
            && t.contains(" nao "));
    let sequencia = t.matches("depois").count();
    // Restricao de verdade: sem/nao + limite, teto "ate <numero>".
    // "so desabafo" nao e restricao (o "so " solto marcava falso).
    let teto = t.split("ate ").nth(1)
        .map(|r| r.chars().next().map(|c| c.is_ascii_digit()).unwrap_or(false))
        .unwrap_or(false);
    let restricao = teto || has(&t, &["sem inventar", "nao toca", "sem gastar",
        "sem luzinha", "sem escada", "nao liga sem", "nao e terca", "nao e "])
        || t.contains(" sem ");
    let intencao = if has(&t, &["toca ", "musica", "spotify", "curtidas", "resenha"]) { "musica" }
        else if has(&t, &["aluguel", "alugueis", "casa", "apartamento"]) { "moradia" }
        else if has(&t, &["preco", "mais barato", "melhor preco"]) { "preco" }
        else if has(&t, &["clima", "chuva", "guarda-chuva", "temperatura"]) { "clima" }
        else if has(&t, &["ouro"]) { "ouro" }
        else if has(&t, &["chaveiro"]) { "chaveiro" }
        else if has(&t, &["foto", "anexei", "imagem"]) { "foto" }
        else if has(&t, &["lista", "tarefas", "o que falta", "projeto"]) { "lista" }
        else if has(&t, &["tv", "televisao"]) && has(&t, &["nao liga", "desligada", "nao acende"]) { "tv_desligada" }
        else if has(&t, &["codigo", "funcao", "script"]) { "codigo" }
        else { "conversa" };
    // Pragmática pt-BR (Danilo 2027-01-01): referência compacta no roteador,
    // sem lista gigante em system prompt. Intenção > literal.
    let ack = if has(&t,ACK_SIM) {"sim"}
        else if has(&t,ACK_SEGURAR) {"segurar"} else {""};
    let tempo = if has(&t,TEMPO_URGENTE) {"urgente"}
        else if has(&t,TEMPO_SEM_PRESSA) {"sem_pressa"}
        else if has(&t,TEMPO_PASSADO) {"passado"}
        else if has(&t,TEMPO_AGORA) {"agora"}
        else if has(&t,TEMPO_DEPOIS) {"depois"} else {""};
    let humor = if has(&t,HUMOR_DESABAFO) {"desabafo"}
        else if has(&t,HUMOR_SOBRECARGA) {"sobrecarga"}
        else if has(&t,HUMOR_ALIVIO) {"alivio"} else {""};
    let anafora = has(&t,ANAFORA);
    let ops = if has(&t,OPS_SUBIU) {"subiu"}
        else if has(&t,OPS_CAIU) {"caiu"}
        else if has(&t,OPS_ERRO) {"erro"}
        else if has(&t,OPS_OK) {"ok"}
        else if has(&t,OPS_MUDANCA) {"mudanca"} else {""};
    let ironia = has(&t,IRONIA);
    let destrutivo = has(&t,DESTRUTIVO);
    let ambiguo = anafora || has(&t,&["isso","esse","aquele"]);
    // Clarificar só quando ambíguo E destrutivo; senão agir pela intenção.
    let clarificar = ambiguo && destrutivo;
    let precisa_contexto = anafora || !ops.is_empty();
    let intencao = if ack=="sim" && intencao=="conversa" {"confirmacao"}
        else if ack=="segurar" && intencao=="conversa" {"segurar"}
        else if humor=="desabafo" {"desabafo"}
        else if anafora && intencao=="conversa" {"contexto"}
        else if !ops.is_empty() && intencao=="conversa" {"operacao"}
        else {intencao};
    // Campos com nome do Python p/ troca um-por-vez sem traduzir
    // no servidor: intencoes[], sequencia[], referencias[],
    // pagar_apagar, recuperar. Pragmatica segue como extra Rust.
    let intencoes_py: Vec<String> = match intencao {
        "musica" => vec!["spotify".into()],
        "moradia" => vec!["aluguel_local".into()],
        "preco" => vec!["melhor_preco".into()],
        "clima" => vec!["clima".into()],
        "foto" => vec!["foto".into()],
        "codigo" => vec!["codigo_criar".into()],
        "conversa" if continuacao == "explicar_simples" => vec!["conversa".into()],
        _ => Vec::new(),
    };
    let referencias: Vec<String> = ["isso","aquilo","disso","daquilo","ele","ela",
        "esse","essa","esses","essas","depois","antes"].iter()
        .filter(|r| t.split(|c: char| !c.is_alphanumeric()).any(|w| w == **r))
        .map(|r| r.to_string()).collect();
    let pagar_apagar = if has(&t, &["apaga", "apagar", "deleta", "exclui"]) {
        "apagar_confirmar"
    } else if has(&t, &["paga ", "pagar", "pagando"])
        && has(&t, &["conta","boleto","pix","alianca","cartao","fatura",
                     "aluguel","parcela","divida","valor","reais"]) {
        "pagar"
    } else { "" };
    let recuperar = has(&t, &["releia o que", "o que eu te falei",
        "o que eu falei", "o que eu pedi", "qual era", "qual foi",
        "sem eu repetir", "le de volta"]);
    format!("{{\"intencao\":\"{}\",\"intencoes\":{},\"continuacao\":\"{}\",\"correcao\":{},\"sequencia_depois\":{},\"sequencia\":{},\"restricao\":{},\"referencias\":{},\"pagar_apagar\":\"{}\",\"recuperar\":{},\"pragmatica\":{{\"ack\":\"{}\",\"tempo\":\"{}\",\"humor\":\"{}\",\"anafora\":{},\"ops\":\"{}\",\"ironia\":{},\"precisa_contexto_recente\":{},\"clarificar\":{},\"registro\":\"informal_sem_exagerar\"}}}}",
        intencao, lista_json(&intencoes_py), continuacao, correcao, sequencia,
        lista_json(&sequencia_segmentos(bruto)), restricao,
        lista_json(&referencias), pagar_apagar, recuperar,
        ack, tempo, humor, anafora, ops, ironia, precisa_contexto, clarificar)
}

fn main() {
    // Linha de texto puro = troca 1 (analisar, sem contexto).
    // Linha JSON {"op":...} = bloco 2 (contexto/historico/lista/
    // memoria/correcao + estado tipado). Mesmo binario, um bloco
    // por vez sem trocar o caminho de publicacao.
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        let l = line.unwrap_or_default();
        let t = l.trim();
        if t.is_empty() { continue; }
        if t.starts_with('{') {
            match json::parse(t) {
                Some(pedido) => println!("{}", contexto::atender(&pedido)),
                None => println!("{{\"resultado\":null,\"estado\":null,\"fonte_contexto\":\"rust\"}}"),
            }
        } else {
            println!("{}", analisar(&l));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn fila_musica() {
        let r = analisar("toca Raça Negra antiga, depois Gian e Giovani antiga, depois volta pras curtidas");
        assert!(r.contains("\"intencao\":\"musica\"") && r.contains("\"sequencia_depois\":2"));
    }
    #[test] fn continuacoes() {
        assert!(analisar("não entendi direito, me explica").contains("explicar"));
        assert!(analisar("me fala de novo").contains("repetir"));
        assert!(analisar("releia o que você falou").contains("reler"));
    }
    #[test] fn correcao_dia() {
        assert!(analisar("a reunião não é terça, é quinta").contains("\"correcao\":true"));
    }
    #[test] fn restricao_preco() {
        let r = analisar("melhor preço de TV, sem inventar, traz link");
        assert!(r.contains("\"intencao\":\"preco\"") && r.contains("\"restricao\":true"));
    }
    #[test] fn pragmatica_ack_tempo_humor() {
        assert!(analisar("beleza, fechou, manda ver").contains("\"ack\":\"sim\""));
        assert!(analisar("peraí, não é bem isso").contains("\"ack\":\"segurar\""));
        assert!(analisar("isso é pra ontem").contains("\"tempo\":\"urgente\""));
        assert!(analisar("quando der você vê").contains("\"tempo\":\"sem_pressa\""));
        assert!(analisar("tô de cabeça cheia, só desabafo").contains("\"intencao\":\"desabafo\""));
    }
    #[test] fn pragmatica_anafora_ops_ironia() {
        let r=analisar("e aquilo lá, o negócio de ontem?");
        assert!(r.contains("\"anafora\":true") && r.contains("\"precisa_contexto_recente\":true"));
        assert!(analisar("deu pau aqui, caiu o sinal").contains("\"ops\":\"caiu\"") || analisar("deu pau aqui").contains("\"ops\":\"erro\""));
        assert!(analisar("subiu no ar e rodou liso").contains("precisa_contexto_recente"));
        assert!(analisar("parabéns hein, tava demorando").contains("\"ironia\":true"));
    }
    #[test] fn clarificar_so_ambiguo_destrutivo() {
        assert!(analisar("apaga aquilo lá").contains("\"clarificar\":true"));
        assert!(analisar("me mostra aquilo lá").contains("\"clarificar\":false"));
        assert!(analisar("apaga a foto do produto").contains("\"clarificar\":false"));
    }
    #[test] fn paridade_python_troca1() {
        // nomes/campos iguais ao zeus_linguistica.py (troca 1)
        let r = analisar("fila Raça Negra antiga depois Gian e Giovani antiga depois curtidas");
        assert!(r.contains("\"intencoes\":[\"spotify\"]"));
        assert!(r.contains("\"sequencia\":[\"Raça Negra antiga\",\"Gian e Giovani antiga\",\"curtidas\"]"));
        assert!(analisar("não entendi direito me explica").contains("\"continuacao\":\"explicar_simples\""));
        assert!(analisar("releia o que você falou").contains("\"recuperar\":true"));
        assert!(analisar("peraí segura a onda").contains("\"correcao\":true"));
        assert!(analisar("apaga aquilo lá").contains("\"pagar_apagar\":\"apagar_confirmar\""));
        assert!(analisar("aluguéis perto Betânia Vagalume até 1500").contains("\"intencoes\":[\"aluguel_local\"]"));
        assert!(analisar("aluguéis perto Betânia Vagalume até 1500").contains("\"restricao\":true"));
        assert!(analisar("TV não liga sem luzinha").contains("\"restricao\":true"));
        assert!(analisar("só desabafo").contains("\"restricao\":false"));
        assert!(analisar("beleza bora").contains("\"ack\":\"sim\""));
        assert!(analisar("deu pau no sinal").contains("\"ops\":\"erro\""));
    }
    #[test] fn fila_moldura_zeus_monta_assim() {
        for f in ["Zeus, monta fila assim: toca Raça Negra antiga, depois Gian e Giovani antiga, depois volta pras minhas curtidas",
                  "Zeus monta a fila assim toca Raça Negra antiga depois Gian e Giovani antiga depois curtidas",
                  "Zeus, monta uma fila pra mim assim: Raça Negra antiga depois Gian e Giovani antiga depois minhas curtidas",
                  "Zeus, faz a fila desse jeito: toca Raça Negra antiga depois Gian e Giovani antiga depois volta para as curtidas"] {
            assert_eq!(sequencia_segmentos(f),
                vec!["Raça Negra antiga", "Gian e Giovani antiga", "curtidas"], "{}", f);
        }
        // dedupe: curtidas repetida uma vez so
        assert_eq!(sequencia_segmentos("toca curtidas depois curtidas depois Raça Negra antiga").len(), 2);
    }
    #[test] fn tv_e_lista() {
        assert!(analisar("minha TV não liga, o que faço?").contains("tv_desligada"));
        assert!(analisar("na lista do projeto, o que falta?").contains("\"intencao\":\"lista\""));
    }
}
