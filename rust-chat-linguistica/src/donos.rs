// Donos determinísticos 31-44 NO PROCESSO RUST (ordem Danilo
// 02/01/2027 10:27-10:29: Rust de verdade desde o primeiro bloco;
// bloco validado no Rust => Python correspondente excluído).
// Offline (32,34,35,39,40,41,42,43,44 + conceituais): resposta
// completa calculada aqui, fonte=rust. Rede (31 anúncio,33 clima,
// 36 cotação,37 local,38 notícia): decisão do dono/tipo aqui,
// Python só IO fino (HTTPS/TLS não existe no std Rust sem crate);
// formatação dessas segue Python até entrar crate TLS auditada.
// None = não é dono 31-44; rota normal segue (sem capturar conversa).
use crate::json::J;
use crate::norm;

fn esc(s: &str) -> String { s.replace('\\', "\\\\").replace('"', "\\\"")
        .replace('\n', "\\n").replace('\r', "\\r").replace('\t', "\\t") }
fn tem(t: &str, pats: &[&str]) -> bool { pats.iter().any(|p| t.contains(p)) }
fn palavra(t: &str, p: &str) -> bool {
    t.split(|c: char| !c.is_alphanumeric()).any(|w| w == p)
}
fn alguma_palavra(t: &str, ps: &[&str]) -> bool { ps.iter().any(|p| palavra(t, p)) }

// número pt-BR: 1.290 / 4,09 / 185 / 1,99
fn parse_num(tok: &str) -> Option<f64> {
    let mut s = tok.trim().trim_start_matches("r$").trim().to_string();
    if s.contains(',') { s = s.replace('.', "").replace(',', "."); }
    else if s.matches('.').count() == 1 {
        let (a, b) = s.split_once('.')?;
        if b.len() == 3 && a.len() <= 3 { s = format!("{}{}", a, b); }
    }
    s.parse::<f64>().ok()
}
// todos os números com posição (byte) no texto normalizado
fn numeros(t: &str) -> Vec<(usize, f64)> {
    let b: Vec<char> = t.chars().collect();
    let mut out = Vec::new(); let mut i = 0;
    while i < b.len() {
        let ini_num = b[i].is_ascii_digit()
            || (b[i] == '-' && i + 1 < b.len() && b[i + 1].is_ascii_digit()
                && (i == 0 || !(b[i - 1].is_alphanumeric())));
        if ini_num {
            let ini = i; if b[i] == '-' { i += 1; }
            while i < b.len() && (b[i].is_ascii_digit() || b[i] == '.' || b[i] == ',') { i += 1; }
            let tok: String = b[ini..i].iter().collect();
            let tok = tok.trim_end_matches(['.', ',']);
            if let Some(v) = parse_num(tok) { out.push((ini, v)); }
        } else { i += 1; }
    }
    out
}
fn num_apos(t: &str, marca: &str) -> Option<f64> {
    let pos = t.find(marca)? + marca.len();
    numeros(&t[pos..]).first().map(|(_, v)| *v)
}
// _fmt42 Python: quantize half-up, trim zeros, vírgula
fn fmt(v: f64, casas: usize) -> String {
    let p = 10f64.powi(casas as i32);
    let q = (v * p).round() / p;
    let mut s = format!("{:.*}", casas, q);
    if s.contains('.') { while s.ends_with('0') { s.pop(); } if s.ends_with('.') { s.pop(); } }
    if s.is_empty() || s == "-" { s = "0".into(); }
    s.replace('.', ",")
}
fn fmt2(v: f64) -> String { fmt(v, 2) }

// datas civis (algoritmo days_from_civil, Howard Hinnant)
fn dias_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}
fn civil_dias(z: i64) -> (i64, i64, i64) {
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (if m <= 2 { y + 1 } else { y }, m, d)
}
fn bissexto(y: i64) -> bool { (y % 4 == 0 && y % 100 != 0) || y % 400 == 0 }
fn dias_mes(y: i64, m: i64) -> i64 {
    match m { 1|3|5|7|8|10|12 => 31, 4|6|9|11 => 30,
        2 => if bissexto(y) { 29 } else { 28 }, _ => 0 }
}
fn data_valida(y: i64, m: i64, d: i64) -> bool {
    (1..=12).contains(&m) && d >= 1 && d <= dias_mes(y, m)
}
const DIAS40: [&str; 7] = ["segunda-feira","terca-feira","quarta-feira",
    "quinta-feira","sexta-feira","sabado","domingo"];
fn weekday(y: i64, m: i64, d: i64) -> usize {
    // 1970-01-01 quinta; seg=0
    ((dias_civil(y, m, d) + 3).rem_euclid(7)) as usize
}
fn fmt_data(y: i64, m: i64, d: i64) -> String {
    format!("{}, {:02}/{:02}/{:04}", DIAS40[weekday(y, m, d)], d, m, y)
}
fn hoje_agora(pedido: &J) -> Option<(i64, i64, i64, String)> {
    // agora ISO America/Sao_Paulo passado pelo chamador fino:
    // "2027-01-02T10:28:00" (relógio é IO do host, conta é Rust)
    let s = pedido.get("agora").map(|v| v.texto()).unwrap_or_default();
    let (data, hora) = s.split_once('T')?;
    let p: Vec<&str> = data.split('-').collect();
    if p.len() != 3 { return None; }
    Some((p[0].parse().ok()?, p[1].parse().ok()?, p[2].parse().ok()?,
          hora.chars().take(5).collect()))
}

struct R { dono: &'static str, tipo: String, resposta: Option<String>,
           acao: String, fonte: &'static str, rede: bool }
fn resp(dono: &'static str, tipo: &str, resposta: String,
        acao: &str, fonte: &'static str) -> R {
    R { dono, tipo: tipo.into(), resposta: Some(resposta),
        acao: acao.into(), fonte, rede: false }
}
fn decisao(dono: &'static str, tipo: &str) -> R {
    R { dono, tipo: tipo.into(), resposta: None, acao: dono.into(),
        fonte: "rust_decisao_rede_python_io", rede: true }
}
fn saida(r: &R) -> String {
    format!("{{\"dono\":\"{}\",\"tipo\":\"{}\",\"fonte\":\"rust\",\"rede\":{},\"resposta\":{},\"acao\":\"{}\",\"fonte_resposta\":\"{}\"}}",
        r.dono, esc(&r.tipo), r.rede,
        r.resposta.as_ref().map(|s| format!("\"{}\"", esc(s)))
            .unwrap_or_else(|| "null".into()),
        esc(&r.acao), r.fonte)
}

// ---------- bloco32 continuação ----------
fn tipo_continuacao32(t: &str) -> &'static str {
    let n = t.trim().trim_end_matches(['?', '!', '.', ' ']);
    if alguma_palavra(n, &["spotify","musica","fila","lista","toca","tocando","curtidas"]) {
        return "";
    }
    if tem(n, &["nao entendi","nao ficou claro","como assim","explica melhor",
                "explica de novo","explica mais simples","fala mais simples",
                "me explica isso","explica isso"]) { return "explicar_simples"; }
    if tem(n, &["me fala de novo","fala de novo","diz de novo","me diz de novo",
                "repete isso","repete ai"]) || n == "repete" { return "repetir"; }
    if tem(n, &["releia","reler","le de novo","leia de novo",
                "o que voce falou","o que vc falou"]) { return "reler"; }
    if tem(n, &["resume isso","resumo disso","em resumo","resume ai"])
        || n == "resume" { return "resumir"; }
    if n.starts_with("me explica") {
        let resto = n.trim_start_matches("me explica").trim()
            .trim_start_matches("direito").trim();
        if resto.is_empty() || ["isso","ai","pra mim","para mim"].contains(&resto) {
            return "explicar_simples";
        }
        return "";
    }
    ""
}
fn simples32(anterior: &str) -> String {
    // teto duro bloco32: 3 frases, 14 palavras/frase, 40 total
    let mut txt = anterior.to_string();
    if let Some(p) = txt.find("\nFonte") { txt.truncate(p); }
    let trocas = [("horizonte de eventos","limite sem volta"),
        ("gravidade","forca que puxa"),("utilizar","usar"),
        ("aproximadamente","mais ou menos"),("entretanto","mas"),
        ("portanto","entao"),("supermassivo","muito pesado"),
        ("extremamente","muito")];
    let mut frases: Vec<String> = Vec::new();
    for parte in txt.split(['.', '!', '?', '\n']) {
        let mut f = parte.trim().trim_start_matches(['-', '*', '#', ' ']).to_string();
        for (a, b) in trocas { f = f.replace(a, b); }
        if f.split_whitespace().count() >= 3 { frases.push(f); }
    }
    let mut curtas: Vec<String> = Vec::new(); let mut total = 0;
    for f in frases {
        let mut palavras: Vec<&str> = f.split_whitespace().collect();
        if palavras.len() > 14 {
            if let Some(p) = f.find(',') {
                let cabeca = &f[..p];
                if cabeca.split_whitespace().count() >= 5 {
                    palavras = cabeca.split_whitespace().collect();
                }
            }
        }
        if palavras.len() > 14 { palavras.truncate(14); }
        while palavras.last().map(|w| ["de","do","da","e","ou","que","para","com","em","no","na","a","o"]
            .contains(&norm(w).trim_matches(|c: char| !c.is_alphanumeric())))
            .unwrap_or(false) { palavras.pop(); }
        if palavras.len() < 3 { continue; }
        if total + palavras.len() > 40 { break; }
        total += palavras.len();
        let mut frase = palavras.join(" ");
        frase = frase.trim_matches(|c| " ,;:.".contains(c)).to_string();
        let mut chars = frase.chars();
        let frase = match chars.next() {
            Some(c) => c.to_uppercase().collect::<String>() + chars.as_str(),
            None => continue,
        };
        curtas.push(frase + ".");
        if curtas.len() >= 3 { break; }
    }
    curtas.join(" ")
}
fn continuacao32(t: &str, anterior: &str) -> Option<R> {
    let tipo = tipo_continuacao32(t);
    if tipo.is_empty() { return None; }
    if anterior.trim().is_empty() {
        return Some(resp("continuacao32", tipo,
            "Danilo, nao tenho a resposta anterior aqui pra repetir. Me fala o assunto que eu respondo de novo, sem inventar.".into(),
            "continuacao_sem_anterior", "continuacao32"));
    }
    let r = match tipo {
        "repetir" | "reler" => anterior.trim().to_string(),
        "resumir" => {
            let s = simples32(anterior);
            let duas: Vec<&str> = s.split(". ").take(2).collect();
            format!("Resumindo, Danilo: {}", duas.join(". "))
        }
        _ => format!("Explicando mais simples, Danilo: {}", simples32(anterior)),
    };
    Some(resp("continuacao32", tipo, r,
              &format!("continuacao_{}", tipo), "continuacao32"))
}

// ---------- bloco34 funcionamento + relógio ----------
fn funcionamento34(t: &str) -> Option<R> {
    if !tem(t, &["que horas abre","que horas fecha","que horas comeca",
                 "que horas termina","horario de funcionamento",
                 "horario de atendimento","horario de abertura",
                 "horario de fechamento"]) { return None; }
    let farmacia = tem(t, &["farmacia", "drogaria"]);
    let r = if farmacia {
        "Isso e horario de funcionamento, Danilo, nao a hora de agora. Qual farmacia e em qual bairro ou cidade? Me fala o nome que eu confiro o horario na fonte, sem inventar."
    } else {
        "Isso e horario de funcionamento, Danilo, nao a hora de agora. Qual lugar e em qual bairro ou cidade? Me fala o nome que eu confiro o horario na fonte, sem inventar."
    };
    Some(resp("funcionamento34", "generico", r.into(),
              "funcionamento34", "funcionamento34"))
}
fn relogio34(t: &str, pedido: &J) -> Option<R> {
    if tem(t, &["hora extra","horario de funcionamento","que horas abre",
                "que horas fecha","data de vencimento","clima","chuva",
                "temperatura","prazo"]) { return None; }
    let quer_hora = tem(t, &["que horas","hora agora","horas agora",
                             "me fala a hora","qual a hora","qual e a hora","relogio"]);
    let quer_data = tem(t, &["que dia","qual a data","qual e a data",
                             "data de hoje","data de amanha","hoje e que dia",
                             "amanha e que dia","dia da semana"])
        || t.contains("daqui a ");
    if !quer_hora && !quer_data { return None; }
    let (y, m, d, hora) = hoje_agora(pedido)?;
    let mut off: i64 = if t.contains("depois de amanha") { 2 }
        else if palavra(t, "amanha") { 1 } else { 0 };
    if let Some(p) = t.find("daqui a ") {
        if let Some((_, v)) = numeros(&t[p + 8..]).first() { off = *v as i64; }
    }
    let (ay, am, ad) = civil_dias(dias_civil(y, m, d) + off);
    let data_txt = fmt_data(ay, am, ad);
    let rotulo = match off { 0 => "Hoje", 1 => "Amanha",
        2 => "Depois de amanha", _ => "" };
    let r = if quer_hora && off == 0 && !quer_data {
        format!("Agora sao {} de {}, Danilo (America/Sao_Paulo).", hora, data_txt)
    } else if quer_hora && off == 0 {
        format!("Agora sao {}; hoje e {}, Danilo (America/Sao_Paulo).", hora, data_txt)
    } else if off >= 3 {
        format!("Daqui a {} dias e {}, Danilo (America/Sao_Paulo).", off, data_txt)
    } else {
        format!("{} e {}, Danilo (America/Sao_Paulo).", rotulo, data_txt)
    };
    Some(resp("relogio34", "hora_data", r, "relogio34", "relogio34"))
}

// ---------- bloco44 combustível ----------
fn conceitual44(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","me explica","explica",
                            "como funciona","regra dos 70"]);
    let tema = tem(t, &["etanol","alcool","gasolina","combustivel","regra dos 70"]);
    if !(pergunta && tema) { return None; }
    if numeros(t).iter().any(|(_, v)| v.fract() != 0.0) { return None; }
    Some(resp("combustivel44", "conceitual_regra70",
        "Regra dos 70%, Danilo: divida o preco do litro do etanol pelo preco do litro da gasolina. Se der 0,70 ou menos, o etanol tende a compensar; acima de 0,70, a gasolina tende a sair mais barata por quilometro, porque o etanol rende menos por litro. Com o consumo real do seu carro a conta fica exata: custo por km e preco do litro dividido pelos km por litro de cada combustivel. Fonte: levantamento oficial da Semil-SP com precos da ANP.".into(),
        "conceitual_combustivel44", "semil_sp_anp_regra70"))
}
fn combustivel44(t: &str) -> Option<R> {
    if tem(t, &["fotossintese","chance de chuva","cotacao","dolar","ouro",
                "saldo","trade","posicao","feriado","noticia","clima",
                "financiar","parcela","desconto"]) { return None; }
    if !tem(t, &["etanol","alcool","gasolina","combustivel","abastecer",
                 "consumo do carro","km por litro","km/l"]) { return None; }
    let fonte = "Fonte: regra dos 70% do levantamento oficial da Semil-SP com precos da ANP; conta no processo Rust.";
    // preço: primeiro número depois de etanol/gasolina que NÃO é consumo
    let preco = |marca: &str| -> Option<f64> {
        let pos = t.find(marca)? + marca.len();
        for (p, v) in numeros(&t[pos..]) {
            let depois = &t[pos + p..];
            let trecho: String = depois.chars().take(24).collect();
            let apos_num: String = trecho.chars()
                .skip_while(|c| c.is_ascii_digit() || *c == '.' || *c == ',')
                .collect();
            if apos_num.trim_start().starts_with("km/l")
                || apos_num.trim_start().starts_with("km por litro") {
                continue; // número é consumo, não preço
            }
            return Some(v);
        }
        None
    };
    // consumo: número imediatamente antes de km/l (ou km por litro),
    // associado ao combustível citado depois dele na frase
    let consumo = |alvo: &str| -> Option<f64> {
        for marca in ["km/l", "km por litro"] {
            let mut busca = 0;
            while let Some(p) = t[busca..].find(marca) {
                let p = busca + p;
                let depois: String = t[p..].chars().take(30).collect();
                if depois.contains(alvo) {
                    let antes = &t[..p];
                    if let Some((_, v)) = numeros(antes).last() { return Some(*v); }
                }
                busca = p + marca.len();
            }
        }
        None
    };
    let pe = preco("etanol").or_else(|| preco("alcool"));
    let pg = preco("gasolina");
    if let (Some(pe), Some(pg)) = (pe, pg) {
        if pe <= 0.0 || pg <= 0.0 { return None; }
        let rel = pe / pg * 100.0;
        let ce = consumo("etanol").or_else(|| consumo("alcool"));
        let cg = consumo("gasolina");
        if let (Some(ke), Some(kg)) = (ce, cg) {
            if ke > 0.0 && kg > 0.0 {
                let c100e = pe / ke * 100.0; let c100g = pg / kg * 100.0;
                let vence = if c100e < c100g { "etanol" }
                    else if c100g < c100e { "gasolina" } else { "empate" };
                return Some(resp("combustivel44", "custo_km_consumo_real",
                    format!("Pelo consumo do seu carro, Danilo: etanol a R$ {} fazendo {} km/l custa R$ {} a cada 100 km; gasolina a R$ {} fazendo {} km/l custa R$ {} a cada 100 km. Compensa {} (etanol esta a {}% do preco da gasolina). {}",
                        fmt2(pe), fmt2(ke), fmt2(c100e), fmt2(pg), fmt2(kg),
                        fmt2(c100g), vence, fmt(rel, 1), fonte),
                    "combustivel44", "semil_sp_anp_regra70"));
            }
        }
        let vence = if rel <= 70.0 { "etanol" } else { "gasolina" };
        return Some(resp("combustivel44", "regra70_precos",
            format!("Etanol a R$ {} e gasolina a R$ {}, Danilo: o etanol esta a {}% do preco da gasolina ({} / {}). Pela regra dos 70%, compensa {}. Se me passar quantos km/l seu carro faz em cada um, eu faco a conta exata pelo custo por km. {}",
                fmt2(pe), fmt2(pg), fmt(rel, 1), fmt2(pe), fmt2(pg), vence, fonte),
            "combustivel44", "semil_sp_anp_regra70"));
    }
    // viagem: X km ... Y km/l ... litro Z
    if tem(t, &["viagem","gastar","custa","custo","litro"]) {
        let ns = numeros(t);
        if ns.len() >= 3 && t.contains("km/l") {
            let (dist, kml, preco) = (ns[0].1, ns[1].1, ns[2].1);
            if dist > 0.0 && kml > 0.0 && preco > 0.0 {
                let litros = dist / kml;
                return Some(resp("combustivel44", "custo_viagem",
                    format!("Viagem de {} km fazendo {} km/l, Danilo: gasta {} litros e, a R$ {} o litro, custa R$ {} de combustivel. {}",
                        fmt2(dist), fmt2(kml), fmt(litros, 1), fmt2(preco),
                        fmt2(litros * preco), fonte),
                    "combustivel44", "semil_sp_anp_regra70"));
            }
        }
    }
    None
}

// ---------- bloco43 financiamento ----------
fn conceitual43(t: &str) -> Option<R> {
    let tema = tem(t, &["tabela price","price","sac",
                        "sistema de amortizacao constante","prestacao fixa"]);
    let pergunta = tem(t, &["o que e","o que significa","significado de",
                            "diferenca entre","qual a diferenca","me explica",
                            "explica","como funciona","compara",
                            "price e sac","price x sac","price ou sac",
                            "sac e price","sac x price","sac ou price"]);
    if !(tema && pergunta) { return None; }
    Some(resp("financiamento43", "conceitual_price_sac",
        "Price, Danilo: a prestacao e fixa todo mes; no comeco a maior parte e juros e pouca amortizacao, e com o tempo os juros caem e a amortizacao cresce, sem mudar o valor da prestacao. SAC e o Sistema de Amortizacao Constante: a amortizacao e fixa todo mes, os juros caem com o saldo devedor e a prestacao comeca maior e diminui mes a mes. Resumindo: Price fixa a prestacao; SAC fixa a amortizacao. Seguro, tarifas, impostos e correcao do contrato podem mexer no valor final e entram no CET. Fontes: CAIXA e Banco Central.".into(),
        "conceitual_financiamento43", "caixa_bcb_price_sac"))
}
fn financiamento43(t: &str) -> Option<R> {
    if tem(t, &["fotossintese","chance de chuva","cotacao","dolar","ouro",
                "saldo","trade","posicao","feriado","noticia","clima","desconto"]) {
        return None;
    }
    if !tem(t, &["financiar","financiamento","parcela","prestacao",
                 "parcelado","emprestimo"]) { return None; }
    // valor: número após financiar/de/custa ou primeiro número grande
    let mut valor = None;
    for marca in ["financiar ","financiamento de ","emprestimo de ",
                  "valor de ","bem de ","custa ","preco de "] {
        if let Some(v) = num_apos(t, marca) { valor = Some(v); break; }
    }
    let ns = numeros(t);
    if valor.is_none() { valor = ns.first().map(|(_, v)| *v); }
    let mut valor = valor?;
    // "185 mil" / "37 mil": mil logo depois do número do valor
    let mil_apos = |alvo: f64| -> bool {
        for (p, v) in numeros(t) {
            if (v - alvo).abs() < 0.001 {
                let depois: String = t[p..].chars().take(16).collect();
                if depois.contains(" mil") { return true; }
            }
        }
        false
    };
    if mil_apos(valor) { valor *= 1000.0; }
    // parcelas/meses/anos: número antes da palavra
    let mut nper: Option<i64> = None;
    for (palavra_p, mult) in [("parcelas",1),("prestacoes",1),("meses",1),
                              ("mes",1),("anos",12),("ano",12)] {
        if let Some(p) = t.find(palavra_p) {
            if let Some((_, v)) = numeros(&t[..p]).last() {
                // evita pegar taxa (número colado em %) como prazo
                nper = Some((*v as i64) * mult); break;
            }
        }
    }
    let nper = nper?;
    if valor <= 0.0 || nper <= 0 { return None; }
    let mut entrada = 0.0;
    if let Some(v) = num_apos(t, "entrada de ").or_else(|| num_apos(t, "entrada ")) {
        entrada = if mil_apos(v) { v * 1000.0 } else { v };
    }
    let financiado = valor - entrada;
    if financiado <= 0.0 {
        return Some(resp("financiamento43", "entrada_cobre",
            "A entrada cobre o valor todo, Danilo: nao sobra nada pra financiar.".into(),
            "financiamento43", "bcb_calculadora_cidadao"));
    }
    // taxa: número antes de % / por cento
    let mut taxa: Option<f64> = None; let mut taxa_ano = false;
    if let Some(p) = t.find('%') {
        if let Some((_, v)) = numeros(&t[..p]).last() {
            taxa = Some(v / 100.0);
            taxa_ano = t[p..].chars().take(14).collect::<String>().contains("ano");
        }
    }
    if taxa.is_none() && t.contains("sem juros") { taxa = Some(0.0); }
    let mut taxa = taxa?;
    if taxa_ano { taxa = (1.0 + taxa).powf(1.0 / 12.0) - 1.0; }
    let prest = if taxa == 0.0 { financiado / nper as f64 }
        else { financiado * taxa / (1.0 - (1.0 + taxa).powi(-(nper as i32))) };
    let total = prest * nper as f64; let juros = total - financiado;
    let entrada_txt = if entrada > 0.0 {
        format!(", entrada de R$ {} fora do financiado", fmt2(entrada))
    } else { String::new() };
    Some(resp("financiamento43", "prestacao_fixa",
        format!("Financiando R$ {} em {} prestacoes fixas a {}% ao mes, a prestacao fica R$ {}, Danilo (total pago R$ {}, juros de R$ {}{}). Fonte: financiamento com prestacoes fixas da Calculadora do Cidadao do Banco Central (juros compostos, capitalizacao mensal, 1a prestacao nao no ato); seguro, tarifas e impostos do contrato entram a parte no CET.",
            fmt2(financiado), nper, fmt(taxa * 100.0, 4), fmt2(prest),
            fmt2(total), fmt2(juros), entrada_txt),
        "financiamento43", "bcb_calculadora_cidadao"))
}

// ---------- bloco42 porcentagem/juros ----------
fn conceitual42(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","significado de",
                            "diferenca entre","qual a diferenca"]);
    let tema = tem(t, &["juros compostos","juros simples","porcentagem","desconto"]);
    if !(pergunta && tema) { return None; }
    Some(resp("porcentagem42", "conceitual",
        "Juros compostos sao juros sobre juros, Danilo: a cada periodo os juros entram no saldo e rendem tambem, pela formula valor final = capital x (1 + taxa) elevado ao numero de periodos (metodologia da Calculadora do Cidadao do Banco Central). Juros simples rendem so sobre o capital inicial, sempre o mesmo valor por periodo. Porcentagem e parte de cem: 15% de desconto em R$ 200 tira R$ 30 e o preco fica R$ 170.".into(),
        "conceitual_porcentagem42", "bcb_calculadora_cidadao"))
}
fn porcentagem42(t: &str) -> Option<R> {
    if tem(t, &["fotossintese","chance de chuva","vai chover","cotacao",
                "dolar","ouro","saldo","trade","posicao","feriado",
                "noticia","clima"]) { return None; }
    if !t.contains('%') && !tem(t, &["por cento","desconto","aumento","juros"]) {
        return None;
    }
    let fonte = "Fonte: formula da Calculadora do Cidadao do Banco Central (valor final = capital x (1 + taxa)^periodos), conta no processo Rust.";
    let ns = numeros(t);
    // juros: capital ... X% ao mes/ano ... por N meses/anos
    if tem(t, &["juros","rende","render","vira","invest","aplica","emprest",
                "deve","divida","quanto"]) && ns.len() >= 3 {
        if let Some(p) = t.find('%') {
            let taxa_v = numeros(&t[..p]).last().map(|(_, v)| *v);
            let cap = ns.first().map(|(_, v)| *v);
            let prazo = ns.last().map(|(_, v)| *v);
            let per_taxa = if t[p..].chars().take(12).collect::<String>().contains("ano")
                { "ano" } else { "mes" };
            let per_prazo = if t.contains("anos") || t.ends_with("ano") { "anos" } else { "meses" };
            if let (Some(cap), Some(tv), Some(prazo)) = (cap, taxa_v, prazo) {
                if (cap - tv).abs() > 0.001 && prazo != tv {
                    let taxa = tv / 100.0;
                    let mut periodos = prazo;
                    if per_taxa == "mes" && per_prazo == "anos" { periodos = prazo * 12.0; }
                    if per_taxa == "ano" && per_prazo == "meses" { periodos = prazo / 12.0; }
                    let simples = t.contains("simples");
                    let fin = if simples { cap * (1.0 + taxa * periodos) }
                        else { cap * (1.0 + taxa).powf(periodos) };
                    return Some(resp("porcentagem42",
                        if simples { "juros_simples" } else { "juros_compostos" },
                        format!("R$ {} a {}% ao {} por {} {} vira R$ {}, Danilo (juros de R$ {}, {}). {}",
                            fmt2(cap), fmt2(tv), per_taxa, fmt2(prazo), per_prazo,
                            fmt2(fin), fmt2(fin - cap),
                            if simples { "juros simples, so sobre o capital" }
                            else { "juros compostos, juros sobre juros" }, fonte),
                        "porcentagem42", "bcb_calculadora_cidadao"));
                }
            }
        }
    }
    // parte: X e quantos % de Y
    if t.contains("quantos % de") || t.contains("quantos por cento de")
        || t.contains("quanto % de") {
        if ns.len() >= 2 {
            let (parte, todo) = (ns[0].1, ns[ns.len() - 1].1);
            if todo == 0.0 {
                return Some(resp("porcentagem42", "parte_zero",
                    "Nao da pra tirar porcentagem de zero, Danilo: o todo nao pode ser 0.".into(),
                    "porcentagem42", "bcb_calculadora_cidadao"));
            }
            return Some(resp("porcentagem42", "parte",
                format!("{} e {}% de {}, Danilo ({} / {} x 100).",
                    fmt2(parte), fmt(parte / todo * 100.0, 4), fmt2(todo),
                    fmt2(parte), fmt2(todo)),
                "porcentagem42", "bcb_calculadora_cidadao"));
        }
    }
    // desconto/aumento
    let tipo = if t.contains("desconto") { "desconto" }
        else if t.contains("aumento") { "aumento" } else { return None };
    if ns.len() < 2 { return None; }
    // pct = número colado no %
    let pct = t.find('%').and_then(|p| numeros(&t[..p]).last().map(|(_, v)| *v))?;
    let valor = ns.iter().map(|(_, v)| *v)
        .find(|v| (*v - pct).abs() > 0.001)?;
    let delta = valor * pct / 100.0;
    let fin = if tipo == "desconto" { valor - delta } else { valor + delta };
    Some(resp("porcentagem42", tipo,
        format!("R$ {} com {}% de {} fica R$ {}, Danilo ({} de R$ {}).",
            fmt2(valor), fmt2(pct), tipo, fmt2(fin),
            if tipo == "desconto" { "tira" } else { "soma" }, fmt2(delta)),
        "porcentagem42", "bcb_calculadora_cidadao"))
}

// ---------- bloco41 feriados ----------
fn pascoa(ano: i64) -> (i64, i64, i64) {
    let a = ano % 19; let (b, c) = (ano / 100, ano % 100);
    let (d, e) = (b / 4, b % 4);
    let f = (b + 8) / 25; let g = (b - f + 1) / 3;
    let h = (19 * a + b - d - g + 15) % 30;
    let (i, k) = (c / 4, c % 4);
    let l = (32 + 2 * e + 2 * i - h - k) % 7;
    let m = (a + 11 * h + 22 * l) / 451;
    let mes = (h + l - 7 * m + 114) / 31;
    let dia = ((h + l - 7 * m + 114) % 31) + 1;
    (ano, mes, dia)
}
const FIXOS41: [(i64, i64, &str); 9] = [
    (1,1,"Confraternizacao Universal"),(4,21,"Tiradentes"),
    (5,1,"Dia Mundial do Trabalho"),(9,7,"Independencia do Brasil"),
    (10,12,"Nossa Senhora Aparecida"),(11,2,"Finados"),
    (11,15,"Proclamacao da Republica"),
    (11,20,"Dia Nacional de Zumbi e da Consciencia Negra"),(12,25,"Natal")];
fn feriados_ano(ano: i64) -> (Vec<(i64,String)>, Vec<(i64,String)>) {
    let (py, pm, pd) = pascoa(ano);
    let pas = dias_civil(py, pm, pd);
    let mut nac: Vec<(i64,String)> = FIXOS41.iter()
        .map(|(m, d, n)| (dias_civil(ano, *m, *d), n.to_string())).collect();
    nac.push((pas - 2, "Paixao de Cristo (Sexta-feira Santa)".into()));
    nac.sort();
    let mut fac = vec![
        (pas - 48, "Carnaval (segunda-feira)".to_string()),
        (pas - 47, "Carnaval (terca-feira)".to_string()),
        (pas - 46, "Quarta-feira de Cinzas (ate as 14h)".to_string()),
        (pas + 60, "Corpus Christi".to_string()),
        (dias_civil(ano,12,24), "Vespera de Natal (apos as 13h)".to_string()),
        (dias_civil(ano,12,31), "Vespera de Ano Novo (apos as 13h)".to_string())];
    fac.sort();
    (nac, fac)
}
fn conceitual41(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","significado de",
                            "diferenca entre","qual a diferenca"]);
    if !(pergunta && tem(t, &["ponto facultativo","feriado"])) { return None; }
    Some(resp("feriados41", "conceitual",
        "Feriado nacional e criado por lei federal e vale no Brasil inteiro, Danilo: em regra nao se trabalha, salvo servico essencial. Ponto facultativo e ato do governo para os orgaos dele: Carnaval e Corpus Christi, por exemplo, sao ponto facultativo federal, nao feriado nacional, e empresa privada nao e obrigada a dar folga so por isso (pode haver feriado estadual ou municipal na cidade).".into(),
        "conceitual_feriados41", "interna"))
}
fn feriados41(t: &str, pedido: &J) -> Option<R> {
    if tem(t, &["fotossintese","cotacao","dolar","ouro","saldo","trade",
                "preco","comprar","aluguel","noticia","clima","vai chover",
                "chance de chuva","vencimento","boleto","fatura","aniversario"]) {
        return None;
    }
    if !tem(t, &["feriado","ponto facultativo","carnaval","corpus christi",
                 "sexta-feira santa","sexta feira santa","paixao de cristo",
                 "tiradentes","finados","consciencia negra","natal",
                 "independencia do brasil","proclamacao da republica",
                 "confraternizacao universal","nossa senhora aparecida",
                 "dia do trabalho"]) { return None; }
    let (hy, hm, hd, _) = hoje_agora(pedido)?;
    let hoje = dias_civil(hy, hm, hd);
    let ano = numeros(t).iter().map(|(_, v)| *v as i64)
        .find(|v| (2000..=2099).contains(v)).unwrap_or(hy);
    let fonte = "Fonte: calendario oficial federal (Portaria MGI 10.334/2026 para 2027; leis 662/1949, 6.802/1980 e 14.759/2023). Feriado estadual/municipal pode somar na cidade.";
    if ano < 2024 {
        return Some(resp("feriados41", "ano_fora",
            "Minha lista nacional conferida vale de 2024 em diante, Danilo (o 20 de novembro virou feriado nacional pela Lei 14.759/2023). Me pede um ano de 2024 pra frente que eu listo sem inventar.".into(),
            "feriados41", "portaria_mgi_10334_2026"));
    }
    let (nac, fac) = feriados_ano(ano);
    // quando cai X
    let apelidos: [(&str, &str); 12] = [
        ("carnaval","Carnaval (terca-feira)"),
        ("corpus christi","Corpus Christi"),
        ("paixao de cristo","Paixao de Cristo (Sexta-feira Santa)"),
        ("sexta-feira santa","Paixao de Cristo (Sexta-feira Santa)"),
        ("sexta feira santa","Paixao de Cristo (Sexta-feira Santa)"),
        ("tiradentes","Tiradentes"),("finados","Finados"),
        ("consciencia negra","Dia Nacional de Zumbi e da Consciencia Negra"),
        ("natal","Natal"),("independencia","Independencia do Brasil"),
        ("proclamacao da republica","Proclamacao da Republica"),
        ("aparecida","Nossa Senhora Aparecida")];
    if tem(t, &["quando","que dia","cai","data","e feriado","feriado"])
        && !tem(t, &["quais","lista","todos","proximo","proxima"]) {
        for (apelido, nome) in apelidos {
            if t.contains(apelido) {
                let achado = nac.iter().find(|(_, n)| n == nome)
                    .map(|(d, n)| (*d, n.clone(), true))
                    .or_else(|| fac.iter().find(|(_, n)| n == nome)
                        .map(|(d, n)| (*d, n.clone(), false)));
                if let Some((d, nome, nacional)) = achado {
                    let (y, m, dd) = civil_dias(d);
                    let dif = d - hoje;
                    let extra = if dif > 0 {
                        format!(" Faltam {} dias (hoje e {}).", dif, fmt_data(hy, hm, hd))
                    } else if dif == 0 { " E hoje.".into() } else { String::new() };
                    let rot = if nacional { "feriado nacional" }
                        else { "ponto facultativo federal, nao feriado nacional" };
                    return Some(resp("feriados41", "quando",
                        format!("{} em {} cai {}, Danilo: e {}.{} {}",
                            nome, ano, fmt_data(y, m, dd), rot, extra, fonte),
                        "feriados41", "portaria_mgi_10334_2026"));
                }
            }
        }
    }
    if tem(t, &["proximo","proxima"]) && t.contains("feriado") {
        let mut futuros: Vec<(i64,String)> = nac.iter().cloned()
            .filter(|(d, _)| *d >= hoje).collect();
        if futuros.is_empty() {
            futuros = feriados_ano(hy + 1).0.into_iter()
                .filter(|(d, _)| *d >= hoje).collect();
        }
        if let Some((d, nome)) = futuros.first() {
            let (y, m, dd) = civil_dias(*d);
            return Some(resp("feriados41", "proximo",
                format!("O proximo feriado nacional e {}, Danilo: {} (faltam {} dias; hoje e {}). {}",
                    nome, fmt_data(y, m, dd), d - hoje, fmt_data(hy, hm, hd), fonte),
                "feriados41", "portaria_mgi_10334_2026"));
        }
    }
    if tem(t, &["quais","lista","todos","calendario"]) || t.contains("feriados de")
        || t.contains("feriado em") || t.trim_matches([' ', '?', '.', '!']) == "feriados" {
        let mut linhas = vec![format!("Feriados nacionais de {}, Danilo (10):", ano)];
        for (d, nome) in &nac {
            let (y, m, dd) = civil_dias(*d);
            linhas.push(format!("- {}: {}", fmt_data(y, m, dd), nome));
        }
        let fac_txt: Vec<String> = fac.iter().map(|(d, nome)| {
            let (y, m, dd) = civil_dias(*d);
            format!("{} {}", fmt_data(y, m, dd), nome)
        }).collect();
        linhas.push(format!("Ponto facultativo federal (nao e feriado nacional): {}.",
            fac_txt.join("; ")));
        linhas.push(fonte.into());
        return Some(resp("feriados41", "lista", linhas.join("\n"),
                         "feriados41", "portaria_mgi_10334_2026"));
    }
    None
}

// ---------- bloco40 datas ----------
fn conceitual40(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","significado de","por que"]);
    if !(pergunta && t.contains("bissexto")) { return None; }
    Some(resp("datas40", "conceitual",
        "Ano bissexto e o ano com 366 dias, Danilo: fevereiro ganha o dia 29. A regra gregoriana: ano divisivel por 4 e bissexto, exceto se divisivel por 100 sem ser por 400. Por isso 2028 e bissexto e 2100 nao e.".into(),
        "conceitual_datas40", "interna"))
}
fn extrair_datas(t: &str, ano_padrao: i64) -> Vec<Option<(i64,i64,i64)>> {
    let mut ach: Vec<(usize, Option<(i64,i64,i64)>)> = Vec::new();
    let chars: Vec<char> = t.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        if chars[i].is_ascii_digit() {
            let ini = i;
            while i < chars.len() && (chars[i].is_ascii_digit() || chars[i] == '/') { i += 1; }
            let tok: String = chars[ini..i].iter().collect();
            let partes: Vec<&str> = tok.split('/').collect();
            if partes.len() == 2 || partes.len() == 3 {
                if let (Ok(d), Ok(m)) = (partes[0].parse::<i64>(), partes[1].parse::<i64>()) {
                    let mut ano = if partes.len() == 3 {
                        partes[2].parse::<i64>().unwrap_or(ano_padrao)
                    } else { ano_padrao };
                    if ano < 100 { ano += 2000; }
                    ach.push((ini, if data_valida(ano, m, d) {
                        Some((ano, m, d)) } else { None }));
                }
            }
        } else { i += 1; }
    }
    let meses = [("janeiro",1),("fevereiro",2),("marco",3),("abril",4),
        ("maio",5),("junho",6),("julho",7),("agosto",8),("setembro",9),
        ("outubro",10),("novembro",11),("dezembro",12)];
    for (nome, mes) in meses {
        let marca = format!(" de {}", nome);
        let mut busca = 0;
        while let Some(p) = t[busca..].find(&marca) {
            let p = busca + p;
            if let Some((_, d)) = numeros(&t[..p]).last() {
                let d = *d as i64;
                let depois = &t[p + marca.len()..];
                let ano = if depois.starts_with(" de ") {
                    numeros(&depois[4..]).first().map(|(_, v)| *v as i64)
                        .filter(|v| *v > 999).unwrap_or(ano_padrao)
                } else { ano_padrao };
                ach.push((p, if data_valida(ano, mes, d) {
                    Some((ano, mes, d)) } else { None }));
            }
            busca = p + marca.len();
        }
    }
    ach.sort_by_key(|(p, _)| *p);
    ach.into_iter().map(|(_, d)| d).collect()
}
fn datas40(t: &str, pedido: &J) -> Option<R> {
    if tem(t, &["fotossintese","cotacao","dolar","ouro","saldo","trade",
                "preco","comprar","aluguel","noticia","clima","vai chover",
                "chance de chuva","vencimento","validade","boleto","fatura"]) {
        return None;
    }
    let (hy, hm, hd, _) = hoje_agora(pedido)?;
    let hoje = dias_civil(hy, hm, hd);
    let datas = extrair_datas(t, hy);
    if datas.is_empty() { return None; }
    if datas.iter().any(|d| d.is_none()) {
        return Some(resp("datas40", "data_invalida",
            "Essa data nao existe no calendario, Danilo (confere dia e mes: fevereiro so tem 29 em ano bissexto). Me passa a data certa que eu calculo na hora.".into(),
            "datas40", "datetime_stdlib"));
    }
    let ds: Vec<(i64,i64,i64)> = datas.into_iter().flatten().collect();
    if tem(t, &["idade","quantos anos","nasceu","nascimento"]) {
        let (y, m, d) = ds[0];
        if dias_civil(y, m, d) > hoje {
            return Some(resp("datas40", "idade_futura",
                format!("Essa data de nascimento esta no futuro, Danilo ({}); confere o ano que eu calculo a idade.",
                    fmt_data(y, m, d)), "datas40", "datetime_stdlib"));
        }
        let mut anos = hy - y;
        if (hm, hd) < (m, d) { anos -= 1; }
        return Some(resp("datas40", "idade",
            format!("Quem nasceu em {} tem {} anos hoje, Danilo ({}, America/Sao_Paulo).",
                fmt_data(y, m, d), anos, fmt_data(hy, hm, hd)),
            "datas40", "datetime_stdlib"));
    }
    if ds.len() >= 2 && tem(t, &["quantos dias","diferenca","entre","faltam","falta"]) {
        let dif = dias_civil(ds[1].0, ds[1].1, ds[1].2)
            - dias_civil(ds[0].0, ds[0].1, ds[0].2);
        return Some(resp("datas40", "diferenca",
            format!("De {} ate {} sao {} dias, Danilo.",
                fmt_data(ds[0].0, ds[0].1, ds[0].2),
                fmt_data(ds[1].0, ds[1].1, ds[1].2), dif),
            "datas40", "datetime_stdlib"));
    }
    if tem(t, &["quantos dias faltam","quantos dias falta","falta quanto",
                "em quantos dias"]) {
        let (y, m, d) = ds[0];
        let dif = dias_civil(y, m, d) - hoje;
        let r = if dif > 0 {
            format!("Faltam {} dias para {}, Danilo (hoje e {}, America/Sao_Paulo).",
                dif, fmt_data(y, m, d), fmt_data(hy, hm, hd))
        } else if dif == 0 {
            format!("E hoje, Danilo: {} (America/Sao_Paulo).", fmt_data(y, m, d))
        } else {
            format!("{} ja passou ha {} dias, Danilo (hoje e {}).",
                fmt_data(y, m, d), -dif, fmt_data(hy, hm, hd))
        };
        return Some(resp("datas40", "faltam", r, "datas40", "datetime_stdlib"));
    }
    // N dias depois/antes, mais/menos N dias
    let ns = numeros(t);
    let mut soma: Option<(i64, i64)> = None;
    for marca in [" dias depois", " dias antes", " dia depois", " dia antes"] {
        if let Some(p) = t.find(marca) {
            if let Some((_, v)) = numeros(&t[..p]).last() {
                soma = Some((*v as i64, if marca.contains("antes") { -1 } else { 1 }));
            }
        }
    }
    if soma.is_none() {
        for (marca, sinal) in [("mais ", 1i64), ("menos ", -1i64)] {
            if let Some(v) = num_apos(t, marca) {
                if t.contains("dias") { soma = Some((v as i64, sinal)); }
            }
        }
    }
    if let Some((qtd, sinal)) = soma {
        let _ = ns;
        let alvo = dias_civil(ds[0].0, ds[0].1, ds[0].2) + sinal * qtd;
        let (y, m, d) = civil_dias(alvo);
        return Some(resp("datas40", "somar_dias",
            format!("{} {} {} dias e {}, Danilo.",
                fmt_data(ds[0].0, ds[0].1, ds[0].2),
                if sinal > 0 { "mais" } else { "menos" }, qtd,
                fmt_data(y, m, d)), "datas40", "datetime_stdlib"));
    }
    if tem(t, &["que dia cai","que dia e","cai que dia","dia da semana",
                "que dia da semana"]) {
        let (y, m, d) = ds[0];
        return Some(resp("datas40", "dia_semana",
            format!("{:02}/{:02}/{:04} cai numa {}, Danilo.", d, m, y,
                DIAS40[weekday(y, m, d)]), "datas40", "datetime_stdlib"));
    }
    None
}

// ---------- bloco39 conversão ----------
fn conceitual39(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","significado de",
                            "para que serve"]);
    if !pergunta { return None; }
    let expl = if palavra(t, "milha") {
        "Milha e unidade de distancia: 1 milha = 1,609344 km exato (NIST SP 811). Nao e milha aerea nem maritima."
    } else if palavra(t, "polegada") {
        "Polegada e unidade de comprimento: 1 polegada = 2,54 cm exato (NIST SP 811), muito usada em tela e rosca."
    } else if palavra(t, "libra") {
        "Libra tem dois sentidos, Danilo: unidade de massa (1 libra = 0,45359237 kg exato, NIST SP 811) e moeda do Reino Unido. Sem contexto eu nao chuto qual voce quer."
    } else if palavra(t, "galao") {
        "Galao americano e unidade de volume: 1 galao = 3,785411784 litros exato (NIST SP 811)."
    } else if palavra(t, "fahrenheit") {
        "Fahrenheit e escala de temperatura: para Celsius, (F - 32) x 5/9. Agua congela a 32 F e ferve a 212 F."
    } else { return None };
    Some(resp("conversao39", "conceitual", expl.into(),
              "conceitual_conversao39", "interna"))
}
fn unidade39(tok: &str) -> Option<(&'static str, f64, &'static str)> {
    Some(match tok {
        "mm"|"milimetro"|"milimetros" => ("comprimento",0.001,"mm"),
        "cm"|"centimetro"|"centimetros" => ("comprimento",0.01,"cm"),
        "m"|"metro"|"metros" => ("comprimento",1.0,"m"),
        "km"|"quilometro"|"quilometros" => ("comprimento",1000.0,"km"),
        "polegada"|"polegadas" => ("comprimento",0.0254,"polegadas"),
        "pe"|"pes" => ("comprimento",0.3048,"pes"),
        "jarda"|"jardas" => ("comprimento",0.9144,"jardas"),
        "milha"|"milhas" => ("comprimento",1609.344,"milhas"),
        "g"|"grama"|"gramas" => ("massa",0.001,"g"),
        "kg"|"quilo"|"quilos"|"quilograma"|"quilogramas" => ("massa",1.0,"kg"),
        "libra"|"libras"|"lb" => ("massa",0.45359237,"libras"),
        "onca"|"oncas"|"oz" => ("massa",0.028349523125,"oncas"),
        "ml"|"mililitro"|"mililitros" => ("volume",0.001,"ml"),
        "l"|"litro"|"litros" => ("volume",1.0,"litros"),
        "galao"|"galoes" => ("volume",3.785411784,"galoes"),
        "celsius" => ("temperatura",0.0,"graus Celsius"),
        "fahrenheit" => ("temperatura",0.0,"graus Fahrenheit"),
        "kelvin" => ("temperatura",0.0,"kelvin"),
        "kmh" => ("velocidade",1.0,"km/h"),
        "mph" => ("velocidade",1.609344,"mph"),
        _ => return None,
    })
}
fn fmt39(v: f64) -> String {
    let casas = if v.abs() < 100000.0 { 6 } else { 2 };
    fmt(v, casas)
}
fn conversao39(t: &str) -> Option<R> {
    if tem(t, &["fotossintese","cotacao","dolar","ouro","saldo","trade",
                "preco","comprar","aluguel","noticia","clima","vai chover",
                "chance de chuva"]) { return None; }
    let pista = tem(t, &["converte","converter","conversao","quantos",
                         "quantas","quanto","equivale","equivalem"]);
    if !pista && tem(t, &["hoje","amanha","ontem","tempo","previsao",
                          "chuva","faz","fazer"]) { return None; }
    let t2 = t.replace("km/h", "kmh").replace("km por hora", "kmh")
        .replace("milhas por hora", "mph");
    let toks: Vec<String> = t2.split(|c: char| !(c.is_alphanumeric()
        || c == '.' || c == ',' || c == '-'))
        .filter(|s| !s.is_empty() && *s != "grau" && *s != "graus")
        .map(|s| s.to_string()).collect();
    // origem = número seguido de unidade
    let mut origem: Option<(usize, f64, &'static str, f64, &'static str)> = None;
    for i in 0..toks.len().saturating_sub(1) {
        if let Some(v) = parse_num(&toks[i]) {
            if toks[i].chars().next().map(|c| c.is_ascii_digit() || c == '-')
                .unwrap_or(false) {
                if let Some((g, f, r)) = unidade39(&toks[i + 1]) {
                    origem = Some((i + 1, v, g, f, r)); break;
                }
            }
        }
        if (toks[i] == "um" || toks[i] == "uma") {
            if let Some((g, f, r)) = unidade39(&toks[i + 1]) {
                origem = Some((i + 1, 1.0, g, f, r)); break;
            }
        }
    }
    let (oi, valor, go, fo, ro) = origem?;
    let mut destino = None;
    for (i, tok) in toks.iter().enumerate() {
        if i != oi {
            if let Some(u) = unidade39(tok) { destino = Some(u); break; }
        }
    }
    let (gd, fd, rd) = destino?;
    if go != gd {
        return Some(resp("conversao39", "incompativel",
            format!("Nao da pra converter {} para {}, Danilo: sao grandezas diferentes ({} contra {}). Me diz a unidade certa que eu converto na hora.",
                ro, rd, go, gd), "conversao39_incompativel", "nist_sp811"));
    }
    let (res, formula) = if go == "temperatura" {
        let c = if ro.ends_with("Celsius") { valor }
            else if ro.ends_with("Fahrenheit") { (valor - 32.0) * 5.0 / 9.0 }
            else { valor - 273.15 };
        let r = if rd.ends_with("Celsius") { c }
            else if rd.ends_with("Fahrenheit") { c * 9.0 / 5.0 + 32.0 }
            else { c + 273.15 };
        (r, if ro.ends_with("Fahrenheit") { "(F - 32) x 5/9" }
            else { "formula exata da escala" })
    } else {
        (valor * fo / fd, "fator exato NIST SP 811")
    };
    Some(resp("conversao39", "conversao",
        format!("{} {} = {} {}, Danilo ({}; fonte NIST SP 811, Appendix B).",
            fmt39(valor), ro, fmt39(res), rd, formula),
        "conversao39", "nist_sp811"))
}

// ---------- bloco35 calculadora + conceitual chuva ----------
fn conceitual35(t: &str) -> Option<R> {
    if !t.contains('%') || !tem(t, &["chance de chuva","probabilidade de chuva",
                                     "chance","chuva"]) { return None; }
    if !tem(t, &["significa","quer dizer","o que e","como funciona",
                 "do dia","dia todo","duracao","tempo todo"]) { return None; }
    let pct = numeros(t).first().map(|(_, v)| fmt2(*v))?;
    if !tem(t, &["chance de chuva","probabilidade de chuva"]) { return None; }
    Some(resp("calculadora35", "conceitual_chuva",
        format!("{}% de chance de chuva, Danilo, e a probabilidade de chover de forma mensuravel num ponto da area, dentro do periodo da previsao. Nao significa chover {}% do dia, nem diz a forca da chuva: pode ser uma pancada curta, chover perto e nao em voce, ou nem chover. Fonte: National Weather Service.",
            pct, pct), "conceitual_chuva35", "conceitual_chuva35"))
}
fn extenso35(t: &str) -> String {
    let mapa = [("zero",0),("um",1),("uma",1),("dois",2),("duas",2),
        ("tres",3),("quatro",4),("cinco",5),("seis",6),("sete",7),
        ("oito",8),("nove",9),("dez",10),("onze",11),("doze",12),
        ("treze",13),("catorze",14),("quatorze",14),("quinze",15),
        ("dezesseis",16),("dezessete",17),("dezoito",18),("dezenove",19),
        ("vinte",20),("trinta",30),("quarenta",40),("cinquenta",50),
        ("sessenta",60),("setenta",70),("oitenta",80),("noventa",90),
        ("cem",100),("cento",100),("duzentos",200),("duzentas",200),
        ("trezentos",300),("trezentas",300),("quatrocentos",400),
        ("quatrocentas",400),("quinhentos",500),("quinhentas",500),
        ("seiscentos",600),("seiscentas",600),("setecentos",700),
        ("setecentas",700),("oitocentos",800),("oitocentas",800),
        ("novecentos",900),("novecentas",900)];
    let palavras: Vec<&str> = t.split_whitespace().collect();
    let mut out: Vec<String> = Vec::new(); let mut i = 0;
    while i < palavras.len() {
        let w = palavras[i];
        let eh_num = mapa.iter().any(|(n, _)| *n == w) || w == "mil";
        if !eh_num { out.push(w.into()); i += 1; continue; }
        let (mut total, mut atual) = (0i64, 0i64);
        while i < palavras.len() {
            let q = palavras[i];
            if q == "e" && i + 1 < palavras.len()
                && (mapa.iter().any(|(n, _)| *n == palavras[i + 1])
                    || palavras[i + 1] == "mil") { i += 1; continue; }
            if q == "mil" { atual = if atual == 0 { 1 } else { atual } * 1000;
                total += atual; atual = 0; i += 1; continue; }
            if let Some((_, v)) = mapa.iter().find(|(n, _)| *n == q) {
                atual += v; i += 1; continue;
            }
            break;
        }
        out.push((total + atual).to_string());
    }
    out.join(" ")
}
// parser de expressão seguro: número + - * / ** ( ) sqrt, sem eval
struct Expr { chars: Vec<char>, i: usize }
impl Expr {
    fn espacos(&mut self) { while self.i < self.chars.len()
        && self.chars[self.i] == ' ' { self.i += 1; } }
    fn expr(&mut self) -> Option<f64> {
        let mut v = self.termo()?;
        loop { self.espacos();
            match self.chars.get(self.i) {
                Some('+') => { self.i += 1; v += self.termo()?; }
                Some('-') => { self.i += 1; v -= self.termo()?; }
                _ => return Some(v),
            } }
    }
    fn termo(&mut self) -> Option<f64> {
        let mut v = self.potencia()?;
        loop { self.espacos();
            match self.chars.get(self.i) {
                Some('*') if self.chars.get(self.i + 1) != Some(&'*') => {
                    self.i += 1; v *= self.potencia()?; }
                Some('/') => { self.i += 1; let d = self.potencia()?;
                    if d == 0.0 { return Some(f64::NAN); } v /= d; }
                _ => return Some(v),
            } }
    }
    fn potencia(&mut self) -> Option<f64> {
        let base = self.atomo()?;
        self.espacos();
        if self.chars.get(self.i) == Some(&'*')
            && self.chars.get(self.i + 1) == Some(&'*') {
            self.i += 2; let e = self.potencia()?;
            if e.fract() != 0.0 || e.abs() > 12.0 || base.abs() > 1e6 {
                return None;
            }
            return Some(base.powi(e as i32));
        }
        Some(base)
    }
    fn atomo(&mut self) -> Option<f64> {
        self.espacos();
        match self.chars.get(self.i)? {
            '(' => { self.i += 1; let v = self.expr()?;
                self.espacos();
                if self.chars.get(self.i) == Some(&')') { self.i += 1; }
                Some(v) }
            '-' => { self.i += 1; Some(-self.atomo()?) }
            '+' => { self.i += 1; self.atomo() }
            's' => { // sqrt(...)
                let resto: String = self.chars[self.i..].iter().collect();
                if !resto.starts_with("sqrt") { return None; }
                self.i += 4; let v = self.atomo()?;
                if v < 0.0 { return None; } Some(v.sqrt()) }
            c if c.is_ascii_digit() || *c == '.' => {
                let ini = self.i;
                while self.i < self.chars.len()
                    && (self.chars[self.i].is_ascii_digit()
                        || self.chars[self.i] == '.') { self.i += 1; }
                self.chars[ini..self.i].iter().collect::<String>()
                    .parse::<f64>().ok() }
            _ => None,
        }
    }
}
fn fmt35(v: f64) -> String {
    if v.fract() == 0.0 && v.abs() < 1e15 {
        let n = v as i64; let s = n.abs().to_string();
        let mut grupos = Vec::new(); let mut resto = s.as_str();
        while resto.len() > 3 {
            grupos.insert(0, &resto[resto.len() - 3..]);
            resto = &resto[..resto.len() - 3];
        }
        grupos.insert(0, resto);
        return format!("{}{}", if n < 0 { "-" } else { "" }, grupos.join("."));
    }
    fmt(v, 10)
}
fn calculadora35(t: &str) -> Option<R> {
    if tem(t, &["significa","quer dizer","o que e","o que sao","por que",
                "porque","como funciona","pra que serve","para que serve",
                "diferenca entre","chance","probabilidade","chuva","chover",
                "backup","previsao","clima","temperatura","que horas",
                "que dia","farmacia","fotossintese","spotify","musica",
                "lista","aluguel","roteador"]) { return None; }
    let mut n = t.trim().trim_end_matches(['?', '!', '.', ' ']).to_string();
    for pre in ["zeus, ","zeus ","pra mim, ","me diz ","me diga ","me fala ","me fale "] {
        if n.starts_with(pre) { n = n[pre.len()..].to_string(); }
    }
    let verbo = tem(&n, &["calcula","calcule","calcular","faz a conta",
                          "faca a conta","resolve","resolva","resultado de",
                          "quanto e","quanto da","quanto fica","quanto seria"])
        && (n.starts_with("calcula") || n.starts_with("calcule")
            || n.starts_with("conta") || n.starts_with("faz")
            || n.starts_with("resolve") || n.starts_with("resolva")
            || n.starts_with("resultado") || n.starts_with("quanto"));
    let mut expr = n.clone();
    for pre in ["calcula ","calcule ","calcular ","conta ","faz a conta ",
                "faca a conta ","resolve ","resolva ","resultado de ",
                "quanto e ","quanto da ","quanto fica ","quanto seria "] {
        if expr.starts_with(pre) { expr = expr[pre.len()..].to_string(); break; }
    }
    expr = expr.replace("por cento de", "/100*").replace("% de", "/100*");
    expr = extenso35(&expr);
    if let Some(p) = expr.find("raiz") {
        let resto = expr[p..].replace("raiz quadrada de", "sqrt")
            .replace("raiz de", "sqrt");
        expr = format!("{}{}", &expr[..p], resto);
        // sqrt sem parênteses: envolve o número seguinte
        if let Some(sp) = expr.find("sqrt") {
            let depois = &expr[sp + 4..];
            let depois = depois.trim_start();
            if !depois.starts_with('(') {
                if let Some((_, _)) = numeros(depois).first() {
                    let num_txt: String = depois.chars()
                        .take_while(|c| c.is_ascii_digit() || *c == '.' || *c == ',')
                        .collect();
                    expr = format!("{}sqrt({}){}", &expr[..sp], num_txt,
                                   &depois[num_txt.len()..]);
                }
            }
        }
    }
    expr = expr.replace('%', "/100").replace("dividido por", "/")
        .replace("vezes", "*").replace(" mais ", "+").replace(" menos ", "-")
        .replace("elevado a", "**").replace("a potencia de", "**")
        .replace('^', "**").replace('÷', "/").replace('×', "*");
    // x como multiplicação entre números/espaços
    expr = expr.split_whitespace().map(|w| if w == "x" { "*" } else { w })
        .collect::<Vec<_>>().join(" ");
    // milhar pt-BR e decimal vírgula
    let mut limpa = String::new();
    let chars: Vec<char> = expr.chars().collect();
    for i in 0..chars.len() {
        let c = chars[i];
        if c == '.' && i > 0 && chars[i - 1].is_ascii_digit()
            && i + 3 < chars.len() && chars[i + 1..i + 4].iter().all(|x| x.is_ascii_digit())
            && (i + 4 >= chars.len() || !chars[i + 4].is_ascii_digit()) {
            continue; // separador de milhar
        }
        if c == ',' && i > 0 && chars[i - 1].is_ascii_digit()
            && i + 1 < chars.len() && chars[i + 1].is_ascii_digit() {
            limpa.push('.'); continue;
        }
        limpa.push(c);
    }
    let expr = limpa.trim().to_string();
    if expr.is_empty() || !expr.chars().any(|c| c.is_ascii_digit()) { return None; }
    if !verbo && !tem(&expr, &["sqrt","+","-","*","/"]) { return None; }
    if expr.replace("sqrt", "").chars()
        .any(|c| !(c.is_ascii_digit() || ".+-*/() ".contains(c))) { return None; }
    if expr.len() > 120 { return None; }
    let mut parser = Expr { chars: expr.chars().collect(), i: 0 };
    let valor = parser.expr()?;
    parser.espacos();
    if parser.i != parser.chars.len() { return None; }
    if valor.is_nan() {
        return Some(resp("calculadora35", "divisao_por_zero",
            "Divisao por zero nao tem resultado, Danilo. Nao vou inventar numero.".into(),
            "calculadora35", "calculadora35"));
    }
    if !valor.is_finite() || valor.abs() > 1e15 { return None; }
    Some(resp("calculadora35", "conta",
        format!("Da {}, Danilo. Conta fechada.", fmt35(valor)),
        "calculadora35", "calculadora35"))
}

// ---------- conceituais 37/38 + decisões de rede 31/33/36/37/38 ----------
fn conceitual37(t: &str) -> Option<R> {
    if !tem(t, &["o que e","o que significa","significado de","para que serve"]) {
        return None;
    }
    if palavra(t, "chaveiro") {
        return Some(resp("local37", "conceitual",
            "Chaveiro, Danilo, e o profissional que faz copia de chave, abre porta e carro trancado, troca segredo e conserta fechadura. Tambem chamam de chaveiro o objeto de argola onde voce pendura as chaves.".into(),
            "conceitual_local37", "conceitual_local37"));
    }
    if tem(t, &["guincho", "reboque"]) {
        return Some(resp("local37", "conceitual",
            "Guincho, Danilo, e o veiculo/servico que reboca carro quebrado ou acidentado ate a oficina ou outro lugar seguro.".into(),
            "conceitual_local37", "conceitual_local37"));
    }
    None
}
fn conceitual38(t: &str) -> Option<R> {
    let pergunta = tem(t, &["o que e","o que significa","significado de",
                            "para que serve"]);
    if !(pergunta && tem(t, &["noticia", "manchete"])) { return None; }
    Some(resp("noticia38", "conceitual",
        "Noticia, Danilo, e o relato de um fato recente publicado por um veiculo, com data e fonte. Manchete e o titulo curto que resume esse fato; ela nao substitui a materia nem prova sozinha que o fato esta confirmado.".into(),
        "conceitual_noticia38", "interna"))
}
fn decisao_cotacao36(t: &str) -> Option<R> {
    if tem(t, &["significa","conceito","historia","ouro preto","joalheria",
                "alianca","comprar","loja","saldo","trade","posicao","leque"]) {
        return None;
    }
    let dolar = tem(t, &["dolar", "usd"])
        && tem(t, &["cotacao","preco","quanto","vale","ta","esta","hoje","agora"]);
    let ouro = palavra(t, "ouro")
        && tem(t, &["cotacao","preco","quanto","vale","grama","gramas","hoje","agora"]);
    if dolar && ouro { Some(decisao("cotacao36", "dolar_ouro")) }
    else if dolar { Some(decisao("cotacao36", "dolar")) }
    else if ouro { Some(decisao("cotacao36", "ouro")) }
    else { None }
}
fn decisao_local37(t: &str) -> Option<R> {
    if tem(t, &["significa","historia","como fazer","como copiar",
                "como trocar","curso","vaga de emprego","fotossintese"]) {
        return None;
    }
    let cat = if tem(t, &["chaveiro", "chaveiros"]) { "chaveiro" }
        else if tem(t, &["guincho", "guinchos", "reboque"]) { "guincho" }
        else { return None };
    if !tem(t, &["perto","proximo","proxima","perto de mim"," em "," no ",
                 " na ","onde","achar","acha","encontrar","numero",
                 "telefone","24 horas","24h","aberto","agora","urgente",
                 "socorro"]) { return None; }
    Some(decisao("local37", cat))
}
fn decisao_noticia38(t: &str) -> Option<R> {
    if tem(t, &["significa","historia","como fazer","curso","fotossintese",
                "saldo","posicao","trade","clima","vai chover",
                "cotacao do dolar","grama do ouro"]) { return None; }
    if tem(t, &["noticia","noticias","manchete","manchetes","novidade",
                "novidades","o que ta pegando","o que esta pegando",
                "o que ta rolando","o que rolou","o que aconteceu",
                "me atualiza","alguma novidade"]) {
        let tema = ["bitcoin","cripto","economia","futebol","ipatinga",
                    "minas gerais","brasil","mundo","tecnologia","politica",
                    "dolar"].iter().find(|tema| palavra(t, tema))
            .unwrap_or(&"brasil");
        return Some(decisao("noticia38", tema));
    }
    None
}
fn decisao_clima33(t: &str) -> Option<R> {
    if tem(t, &["tempo de resposta","tempo de carregamento","tempo de espera",
                "clima organizacional","clima de tensao","clima de medo"]) {
        return None;
    }
    let quer = tem(t, &["clima","previsao do tempo","previsao","tempo hoje",
                        "tempo amanha","tempo agora","tempo depois","tempo em",
                        "como ta o tempo","como esta o tempo","como fica o tempo",
                        "como vai estar o tempo","vai chover","chance de chuva",
                        "temperatura","quantos graus","fazer sol","guarda-chuva",
                        "guarda chuva"]);
    if !quer { return None; }
    let off = if t.contains("depois de amanha") { "depois_de_amanha" }
        else if palavra(t, "amanha") { "amanha" } else { "hoje" };
    Some(decisao("clima33", off))
}
pub fn anuncio31_tipo(t: &str) -> Option<&'static str> {
    let n = norm(t);
    if tem(&n, &["aluguel","alugar","imovel","betania","bethania","vagalume"])
        || (n.contains("casa") && n.contains("venda")) {
        return Some("aluguel");
    }
    if tem(&n, &["preco","comprar","produto","roteador","fone","loja",
                 "oferta","quanto custa"]) {
        return Some("loja");
    }
    None
}

// ---------- entrada única: ordem da rota viva determinística ----------
pub fn atender_donos(pedido: &J) -> String {
    let texto = pedido.get("texto").map(|v| v.texto()).unwrap_or_default();
    let anterior = pedido.get("anterior").map(|v| v.texto()).unwrap_or_default();
    let t = norm(&texto);
    let t = t.trim();
    // guardas: lista/fila/memória/correção têm dono próprio (blocos 2-4,9)
    let guardado = alguma_palavra(t, &["lista","tarefas","spotify","fila",
                                       "curtidas","lembra","lembrar"])
        && tipo_continuacao32(t).is_empty();
    let r: Option<R> = if guardado { None } else {
        continuacao32(t, &anterior)
            .or_else(|| funcionamento34(t))
            .or_else(|| conceitual44(t))
            .or_else(|| combustivel44(t))
            .or_else(|| conceitual43(t))
            .or_else(|| financiamento43(t))
            .or_else(|| conceitual42(t))
            .or_else(|| porcentagem42(t))
            .or_else(|| conceitual41(t))
            .or_else(|| feriados41(t, pedido))
            .or_else(|| conceitual40(t))
            .or_else(|| datas40(t, pedido))
            .or_else(|| relogio34(t, pedido))
            .or_else(|| conceitual35(t))
            .or_else(|| calculadora35(t))
            .or_else(|| decisao_cotacao36(t))
            .or_else(|| conceitual37(t))
            .or_else(|| decisao_local37(t))
            .or_else(|| conceitual38(t))
            .or_else(|| decisao_noticia38(t))
            .or_else(|| conceitual39(t))
            .or_else(|| conversao39(t))
            .or_else(|| decisao_clima33(t))
    };
    match r {
        Some(r) => format!("{{\"resultado\":{},\"fonte_contexto\":\"rust\"}}", saida(&r)),
        None => "{\"resultado\":null,\"fonte_contexto\":\"rust\"}".into(),
    }
}
pub fn atender_anuncio31(pedido: &J) -> String {
    let texto = pedido.get("texto").map(|v| v.texto()).unwrap_or_default();
    match anuncio31_tipo(&texto) {
        Some(tipo) => format!(
            "{{\"resultado\":{},\"fonte_contexto\":\"rust\"}}",
            saida(&decisao("anuncio31", tipo))),
        None => "{\"resultado\":null,\"fonte_contexto\":\"rust\"}".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::parse;
    fn dono(texto: &str) -> String {
        let p = parse(&format!(
            "{{\"op\":\"dono3144\",\"texto\":\"{}\",\"agora\":\"2027-01-02T10:28:00\",\"anterior\":\"Buraco negro e uma regiao do espaco. Nada escapa dela, nem a luz.\"}}",
            texto.replace('"', "'"))).unwrap();
        atender_donos(&p)
    }
    #[test] fn combustivel_regra70_e_consumo() {
        assert!(dono("etanol a 4,09 e gasolina a 6,41 qual compensa?")
            .contains("63,8%"));
        let r = dono("Meu carro faz 8,5 km/l no etanol a 4,09 e 12 km/l na gasolina a 6,41. Quanto custa rodar 100 km em cada um e qual compensa?");
        assert!(r.contains("48,12") && r.contains("53,42"), "{}", r);
        assert!(dono("me explica a regra dos 70 do etanol e gasolina")
            .contains("conceitual_regra70"));
    }
    #[test] fn financiamento_price_sac() {
        assert!(dono("financiar 1290 reais em 4 parcelas a 1,99% ao mes quanto fica a prestacao?")
            .contains("338,7"));
        assert!(dono("o que significa price e sac?").contains("SAC e o Sistema"));
        let r = dono("imovel de 185 mil com entrada de 37 mil em 420 meses a 1% ao mes, quanto fica a prestacao do financiamento?");
        assert!(r.contains("148000") && r.contains("1503,01"), "{}", r);
    }
    #[test] fn porcentagem_juros() {
        assert!(dono("produto de 200 reais com 15% de desconto quanto fica?")
            .contains("170"));
        assert!(dono("1000 reais a 2% ao mes por 12 meses quanto vira com juros?")
            .contains("1268,24"));
        assert!(dono("50 e quantos % de 200?").contains("25%"));
    }
    #[test] fn feriados_datas() {
        assert!(dono("quais sao os feriados de 2027?").contains("Paixao de Cristo"));
        assert!(dono("qual o proximo feriado?").contains("Paixao de Cristo"));
        assert!(dono("quando cai o carnaval em 2027?").contains("ponto facultativo"));
        assert!(dono("quantos dias faltam para 12/06/2027?").contains("161 dias"));
        assert!(dono("que dia cai 25/12/2027?").contains("sabado"));
        assert!(dono("quantos anos tem quem nasceu em 10/05/1990?").contains("36 anos"));
    }
    #[test] fn conversao_calculadora_relogio() {
        assert!(dono("quantos km sao 10 milhas?").contains("16,09344"));
        assert!(dono("100 graus fahrenheit sao quantos graus celsius?")
            .contains("37,777778"));
        assert!(dono("quanto e 15 por cento de 200?").contains("Da 30"));
        assert!(dono("(2+3)*4").contains("Da 20"));
        assert!(dono("vinte mais quinze").contains("Da 35"));
        assert!(dono("que horas sao agora?").contains("10:28"));
        assert!(dono("amanha e que dia?").contains("domingo, 03/01/2027"));
        assert!(dono("o que significa 70% de chance de chuva?")
            .contains("probabilidade"));
    }
    #[test] fn continuacao_e_fora() {
        assert!(dono("me fala de novo").contains("Buraco negro"));
        assert!(dono("me explica fotossintese").contains("null"));
        assert!(dono("qual a cotacao do dolar hoje?").contains("cotacao36"));
        assert!(dono("chaveiro 24 horas perto de mim").contains("local37"));
        assert!(dono("quais as noticias do bitcoin hoje?").contains("noticia38"));
        assert!(dono("vai chover amanha em Ipatinga?").contains("clima33"));
    }
}
