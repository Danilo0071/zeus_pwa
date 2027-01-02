// Formatação de rede 31/33/36/37/38 NO PROCESSO RUST (restos
// 0-44, ordem Danilo 02/01/2027: Rust de verdade; bloco validado
// => Python correspondente excluído). Python só IO HTTPS cru:
// pede a preparação aqui (pedidos = URLs/método/corpo), busca o
// texto bruto sem interpretar e entrega o payload; a resposta,
// a seleção, a conta e o rótulo de fonte/cache são daqui,
// fonte=rust. Ressalva TLS: std Rust não tem TLS nem crate neste
// binário (Cargo sem dependências); HTTPS continua no Python
// (urllib) até entrar crate TLS auditada — nomeado, não maquiado.
use crate::donos::{civil_dias, dias_civil, weekday};
use crate::json::{esc, parse, serializar, J};
use crate::norm;

fn txt(v: Option<&J>) -> String { v.map(|x| x.texto()).unwrap_or_default() }
fn tem(t: &str, pats: &[&str]) -> bool { pats.iter().any(|p| t.contains(p)) }
// correcao3: minusculas so ASCII preservam bytes/indices UTF-8;
// to_lowercase Unicode mudava comprimento e o fatiamento da
// pagina do host podia cair fora de fronteira (panic=sem anuncio).
fn ascii_baixo(t: &str) -> String {
    t.bytes().map(|b| b.to_ascii_lowercase() as char).collect()
}
// correcao3: preco numerico em JSON embutido (__NEXT_DATA__/estado
// da loja no host, sem JSON-LD nem "R$"): "price":299.9 perto do link.
fn preco_json31(janela: &str) -> Option<(f64, String)> {
    let baixo = ascii_baixo(janela);
    for chave in ["\"price\"", "\"preco\"", "\"valor\"",
                  "\\\"price\\\"", "\"saleprice\"",
                  "\"price_pix\"", "\"preco_pix\""] {
        let mut desde = 0;
        while let Some(rel) = baixo[desde..].find(chave) {
            let ini = desde + rel + chave.len();
            let resto = &janela[ini.min(janela.len())..];
            let resto = resto.trim_start_matches(
                [' ', ':', '\\', '"', '\'']);
            let num: String = resto.chars()
                .take_while(|c| c.is_ascii_digit() || *c == '.'
                    || *c == ',').collect();
            if let Ok(v) = num.replace(',', ".").parse::<f64>() {
                if (10.0..=100000.0).contains(&v) {
                    return Some((v, format!("R$ {}", fmt_moeda(v, 2))));
                }
            }
            desde = ini;
        }
    }
    None
}
fn palavra(t: &str, p: &str) -> bool {
    t.split(|c: char| !c.is_alphanumeric()).any(|w| w == p)
}
fn alguma_palavra(t: &str, ps: &[&str]) -> bool { ps.iter().any(|p| palavra(t, p)) }
fn colapsa(s: &str) -> String { s.split_whitespace().collect::<Vec<_>>().join(" ") }
// payload cru (texto HTTPS) ou já parseado (fixture): Rust parseia
fn payload_json(v: Option<&J>) -> J {
    match v {
        Some(J::Str(s)) => parse(s).unwrap_or(J::Null),
        Some(x) => x.clone(),
        None => J::Null,
    }
}
fn dec(v: Option<&J>) -> Option<f64> {
    v.and_then(|x| x.num()).filter(|n| *n > 0.0)
}
// Decimal pt-BR com milhar: 5.000,00 / 5,1000 (half-even, como o
// quantize padrão do Python que isto substitui)
fn fmt_moeda(v: f64, casas: usize) -> String {
    let p = 10f64.powi(casas as i32);
    let escalado = v * p;
    let piso = escalado.floor();
    let frac = escalado - piso;
    let q = if frac > 0.5 || (frac == 0.5 && (piso as i64) % 2 != 0) {
        piso + 1.0
    } else { piso } / p;
    let s = format!("{:.*}", casas, q);
    let (inteiro, resto) = s.split_once('.').unwrap_or((&s, ""));
    let sinal = if inteiro.starts_with('-') { "-" } else { "" };
    let digitos = inteiro.trim_start_matches('-');
    let mut grupos: Vec<String> = Vec::new();
    let mut resto_dig = digitos;
    while resto_dig.len() > 3 {
        grupos.insert(0, resto_dig[resto_dig.len() - 3..].to_string());
        resto_dig = &resto_dig[..resto_dig.len() - 3];
    }
    grupos.insert(0, resto_dig.to_string());
    let mut out = format!("{}{}", sinal, grupos.join("."));
    if casas > 0 { out.push(','); out.push_str(resto); }
    out
}
fn titulo_cidade(cidade: &str) -> String {
    let t: Vec<String> = cidade.split_whitespace().map(|w| {
        let mut c = w.chars();
        match c.next() {
            Some(p) => p.to_uppercase().collect::<String>() + c.as_str(),
            None => String::new(),
        }
    }).collect();
    t.join(" ").replace("Timoteo", "Timóteo")
        .replace("Sao Paulo", "São Paulo").replace("Paraiso", "Paraíso")
}
fn agora_partes(pedido: &J) -> Option<(i64, i64, i64)> {
    let s = txt(pedido.get("agora"));
    let data = s.split('T').next()?;
    let p: Vec<&str> = data.split('-').collect();
    if p.len() != 3 { return None; }
    Some((p[0].parse().ok()?, p[1].parse().ok()?, p[2].parse().ok()?))
}
fn url_encode(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' =>
                out.push(b as char),
            _ => out.push_str(&format!("%{:02X}", b)),
        }
    }
    out
}
struct Saida {
    dono: &'static str, tipo: String, resposta: Option<String>,
    acao: String, fonte_resposta: String, dados: J, diag: J,
    cache_novo: J, precisa: Vec<J>, preparacao: J, extra: Vec<(String, J)>,
}
impl Saida {
    fn nova(dono: &'static str, tipo: &str) -> Saida {
        Saida { dono, tipo: tipo.into(), resposta: None,
            acao: dono.into(), fonte_resposta: dono.into(),
            dados: J::obj_vazio(), diag: J::obj_vazio(),
            cache_novo: J::Null, precisa: Vec::new(),
            preparacao: J::obj_vazio(), extra: Vec::new() }
    }
    fn json(&self) -> String {
        let mut r = J::obj_vazio();
        r.set("dono", J::Str(self.dono.into()));
        r.set("tipo", J::Str(self.tipo.clone()));
        r.set("fonte", J::Str("rust".into()));
        r.set("rede", J::Bool(true));
        r.set("resposta", self.resposta.clone().map(J::Str).unwrap_or(J::Null));
        r.set("acao", J::Str(self.acao.clone()));
        r.set("fonte_resposta", J::Str(self.fonte_resposta.clone()));
        r.set("dados", self.dados.clone());
        r.set("diag", self.diag.clone());
        r.set("cache_novo", self.cache_novo.clone());
        r.set("precisa", J::Arr(self.precisa.clone()));
        r.set("preparacao", self.preparacao.clone());
        for (k, v) in &self.extra { r.set(k, v.clone()); }
        format!("{{\"resultado\":{},\"fonte_contexto\":\"rust\"}}", serializar(&r))
    }
}
fn pedido_io(chave: &str, url: String, metodo: &str, corpo: &str) -> J {
    let mut p = J::obj_vazio();
    p.set("chave", J::Str(chave.into()));
    p.set("url", J::Str(url));
    p.set("metodo", J::Str(metodo.into()));
    p.set("corpo", J::Str(corpo.into()));
    p
}
fn cache_util(pedido: &J) -> Option<(i64, String, J)> {
    let c = pedido.get("cache")?;
    let idade = c.get("idade_s").and_then(|v| v.num())? as i64;
    let resp = txt(c.get("resposta"));
    if resp.is_empty() || idade > 1800 { return None; }
    Some((idade, resp, c.get("info").cloned().unwrap_or(J::obj_vazio())))
}

// ---------- bloco31 anúncio: nome/preço/link/itens/linhas/resposta ----------
const DOM_NOTICIA31: &[&str] = &["news.google.com", "google.com",
    "g1.globo.com", "uol.com.br", "terra.com.br", "r7.com",
    "cnnbrasil.com.br"];
const DOM_ALUGUEL31: &[&str] = &["chavesnamao.com.br", "vivareal.com.br",
    "zapimoveis.com.br", "olx.com.br", "imovelweb.com.br",
    "quintoandar.com.br", "rentberry.com"];

pub fn link_direto31(url: &str) -> bool {
    let u = url.trim();
    if !u.starts_with("http") { return false; }
    let resto = u.split("://").nth(1).unwrap_or("");
    let host = resto.split('/').next().unwrap_or("")
        .trim_start_matches("www.").to_lowercase();
    let caminho = match resto.find('/') {
        Some(i) => resto[i..].to_string(), None => "/".into(),
    };
    if DOM_NOTICIA31.iter().any(|d| host == *d || host.ends_with(&format!(".{}", d))) {
        return false;
    }
    let cam = caminho.to_lowercase();
    for seg in ["/search", "/busca", "/noticia", "/noticias", "/news"] {
        if cam.starts_with(&format!("{}/", seg)) || cam == seg
            || cam.contains(&format!("{}?", seg)) { return false; }
    }
    if cam.contains("?q=") || cam.contains("&q=") { return false; }
    if DOM_ALUGUEL31.iter().any(|d| host.ends_with(d)) {
        return tem(&cam, &["/imovel/", "/anuncio", "/propriedades/", "/imovel-"]);
    }
    let segmentos: Vec<&str> = cam.split('?').next().unwrap_or("")
        .split('/').filter(|s| !s.is_empty()).collect();
    !segmentos.is_empty() && (segmentos.iter().any(|s| s.len() >= 8)
        || tem(&cam, &["/imovel/", "/produto/", "/anuncio/"]))
}
pub fn preco_url31(url: &str) -> Option<f64> {
    let u = url.to_lowercase();
    let b: Vec<char> = u.chars().collect();
    let mut i = 0;
    while i + 2 < b.len() {
        if (b[i] == '-' || b[i] == '_' || b[i] == '/')
            && b[i + 1] == 'r' && b[i + 2] == 's' {
            let mut j = i + 3;
            let ini = j;
            while j < b.len() && b[j].is_ascii_digit() { j += 1; }
            let n = j - ini;
            if (2..=7).contains(&n)
                && (j >= b.len() || matches!(b[j], '-' | '_' | '/')) {
                let v: f64 = b[ini..j].iter().collect::<String>().parse().ok()?;
                if (50.0..=100000.0).contains(&v) { return Some(v); }
            }
        }
        i += 1;
    }
    None
}
// "R$ 207 , 99" (spans de reais/centavos) vira "R$ 207,99"
fn junta_centavos(bruto: &str) -> String {
    let b: Vec<char> = bruto.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < b.len() {
        if b[i] == ' ' && i > 0 && b[i - 1].is_ascii_digit() {
            let mut j = i;
            while j < b.len() && b[j] == ' ' { j += 1; }
            if j < b.len() && b[j] == ',' {
                let mut k = j + 1;
                while k < b.len() && b[k] == ' ' { k += 1; }
                if k + 1 < b.len() && b[k].is_ascii_digit()
                    && b[k + 1].is_ascii_digit()
                    && (k + 2 >= b.len() || !b[k + 2].is_ascii_digit()) {
                    out.push(',');
                    i = k;
                    continue;
                }
            }
        }
        out.push(b[i]);
        i += 1;
    }
    out
}
pub fn preco_completo31(bruto: &str) -> Option<(f64, String)> {
    let limpo = junta_centavos(bruto);
    let b: Vec<char> = limpo.chars().collect();
    let mut i = 0;
    while i + 1 < b.len() {
        if b[i] == 'R' && b[i + 1] == '$' {
            let mut j = i + 2;
            while j < b.len() && b[j] == ' ' { j += 1; }
            let ini = j;
            while j < b.len() && (b[j].is_ascii_digit() || b[j] == '.' || b[j] == ',') {
                j += 1;
            }
            let tok: String = b[ini..j].iter().collect();
            let tok = tok.trim_end_matches(['.', ',']);
            // padrão: 1.234,56 / 1.234 / 1234,56 / 1234 (mín. 2 dígitos)
            let valido = {
                let (int, frac) = match tok.split_once(',') {
                    Some((a, f)) => (a, Some(f)), None => (tok, None),
                };
                let int_ok = if int.contains('.') {
                    let partes: Vec<&str> = int.split('.').collect();
                    partes[0].len() >= 1 && partes[0].len() <= 3
                        && partes[1..].iter().all(|p| p.len() == 3)
                } else { int.len() >= 2 && int.chars().all(|c| c.is_ascii_digit()) };
                int_ok && frac.map(|f| f.len() == 2
                    && f.chars().all(|c| c.is_ascii_digit())).unwrap_or(true)
            };
            if valido {
                let depois: String = b[j..(j + 4).min(b.len())].iter().collect();
                if depois.starts_with("...") || depois.starts_with('…') {
                    i = j; continue;
                }
                let ini_antes = i.saturating_sub(28);
                let antes = norm(&b[ini_antes..i].iter().collect::<String>());
                let parcela = {
                    // so "10x"/"10x de" e parcela; modelo MR70X/
                    // AX3000 terminando em X NAO e (bug vivo:
                    // preco no titulo do MR70X era descartado)
                    let a = antes.trim_end();
                    let ultimo = a.rsplit(' ').next().unwrap_or("");
                    let penultimo = a.rsplit(' ').nth(1).unwrap_or("");
                    let eh_nx = |t: &str| t.len() >= 2
                        && t.ends_with('x')
                        && t[..t.len() - 1].chars()
                            .all(|c| c.is_ascii_digit());
                    eh_nx(ultimo)
                        || (ultimo == "de" && eh_nx(penultimo))
                        || tem(&antes, &["parcela", "frete", "entrega",
                                         "condominio", "iptu"])
                };
                if parcela { i = j; continue; }
                if let Ok(v) = tok.replace('.', "").replace(',', ".").parse::<f64>() {
                    if (10.0..=100000.0).contains(&v) {
                        return Some((v, format!("R$ {}", tok)));
                    }
                }
            }
            i = j.max(i + 2);
        } else { i += 1; }
    }
    None
}
fn sem_precos_nome(nome: &str) -> String {
    // tira "R$ 1.234,56", "R$ 1234" e "1.234,56" solto do título
    let mut s = junta_centavos(nome);
    loop {
        let b: Vec<char> = s.chars().collect();
        let mut corte: Option<(usize, usize)> = None;
        let mut i = 0;
        while i < b.len() {
            if i + 1 < b.len() && b[i] == 'R' && b[i + 1] == '$' {
                let mut j = i + 2;
                while j < b.len() && b[j] == ' ' { j += 1; }
                let ini_num = j;
                while j < b.len() && (b[j].is_ascii_digit() || b[j] == '.' || b[j] == ',') { j += 1; }
                if j > ini_num { corte = Some((i, j)); break; }
            }
            if b[i].is_ascii_digit() {
                let ini = i;
                let mut j = i;
                while j < b.len() && (b[j].is_ascii_digit() || b[j] == '.' || b[j] == ',') { j += 1; }
                let tok: String = b[ini..j].iter().collect();
                if tok.contains(',') && tok.rsplit(',').next()
                    .map(|f| f.len() == 2).unwrap_or(false) {
                    corte = Some((ini, j)); break;
                }
                i = j;
            } else { i += 1; }
        }
        match corte {
            Some((a, z)) => {
                s = format!("{} {}", &s[..s.char_indices().nth(a)
                        .map(|(p, _)| p).unwrap_or(s.len())],
                    &s[s.char_indices().nth(z).map(|(p, _)| p)
                        .unwrap_or(s.len())..]);
            }
            None => break,
        }
    }
    colapsa(&s).trim_matches(|c| matches!(c, ' ' | '-' | '|' | '·' | ','))
        .to_string()
}
pub fn nome_anuncio31(titulo: &str, url: &str) -> String {
    let mut nome = sem_precos_nome(&colapsa(titulo));
    let letras = nome.chars().filter(|c| c.is_alphabetic()).count();
    let sujo = letras < 8 || nome.contains("R$")
        || nome.chars().zip(nome.chars().skip(1))
            .any(|(a, b)| a.is_ascii_digit() && b == ',');
    if sujo {
        let slug = slug_anuncio(url);
        if let Some(slug) = slug {
            if slug.len() >= 8 { nome = slug; }
        }
    }
    let nome = if nome.is_empty() { "anuncio".to_string() } else { nome };
    nome.chars().take(90).collect()
}
fn slug_anuncio(url: &str) -> Option<String> {
    let u = url;
    let bruto = if let Some(pos) = u.find("amazon.com.br/") {
        let resto = &u[pos + "amazon.com.br/".len()..];
        resto.split("/dp/").next().filter(|_| resto.contains("/dp/"))
            .map(|s| s.to_string())
    } else if let Some(pos) = u.find("/imovel/") {
        let resto = &u[pos + "/imovel/".len()..];
        resto.split("/id-").next().filter(|_| resto.contains("/id-"))
            .map(|s| {
                let s = s.to_string();
                // tira sufixo -RS123456 do slug
                match s.rfind("-RS") {
                    Some(p) if s[p + 3..].chars().all(|c| c.is_ascii_digit())
                        && !s[p + 3..].is_empty() => s[..p].to_string(),
                    _ => s,
                }
            })
    } else { None }?;
    let slug = colapsa(&bruto.replace(['-', '_'], " "))
        .replace("Wi Fi", "Wi-Fi");
    let mut c = slug.chars();
    Some(match c.next() {
        Some(p) => p.to_uppercase().collect::<String>() + c.as_str(),
        None => slug,
    })
}
fn itens_anuncio31(resultados: &[J], teto: Option<f64>) -> Vec<J> {
    let mut itens: Vec<J> = Vec::new();
    let mut vistos: Vec<String> = Vec::new();
    for r in resultados {
        let url = {
            let u = txt(r.get("url_final"));
            if u.is_empty() { txt(r.get("url")) } else { u }
        };
        if vistos.contains(&url) || !link_direto31(&url) { continue; }
        let bruto = format!("{} {} {}", txt(r.get("titulo")),
                            txt(r.get("trecho")),
                            txt(r.get("trecho_pagina")));
        let (preco, preco_txt) = match preco_completo31(&bruto) {
            Some((v, t)) => (Some(v), t),
            None => match dec(r.get("_preco")).or_else(||
                preco_completo31(&txt(r.get("_preco"))).map(|(v, _)| v))
                .or_else(|| txt(r.get("_preco")).replace('.', "")
                    .replace(',', ".").parse::<f64>().ok()
                    .filter(|v| (10.0..=100000.0).contains(v))) {
                Some(v) => (Some(v), format!("R$ {}", fmt_moeda(v, 2))),
                None => match preco_url31(&url) {
                    Some(v) => (Some(v), format!("R$ {}", fmt_moeda(v, 0))),
                    None => (None, String::new()),
                },
            },
        };
        let preco = match preco {
            Some(v) if teto.map(|t| v <= t).unwrap_or(true) => v,
            _ => continue,
        };
        vistos.push(url.clone());
        let loja = {
            let f = txt(r.get("fonte"));
            if !f.is_empty() { f } else {
                url.split("://").nth(1).unwrap_or("")
                    .trim_start_matches("www.").split('/').next()
                    .unwrap_or("").to_string()
            }
        };
        let mut item = J::obj_vazio();
        item.set("nome", J::Str(nome_anuncio31(&txt(r.get("titulo")), &url)));
        item.set("preco", J::Num(preco));
        item.set("preco_txt", J::Str(preco_txt));
        item.set("loja", J::Str(loja));
        item.set("url", J::Str(url));
        item.set("_cache_idade_s",
            r.get("_cache_idade_s").cloned().unwrap_or(J::Null));
        item.set("_cache_validade_s",
            r.get("_cache_validade_s").cloned().unwrap_or(J::Null));
        itens.push(item);
    }
    itens.sort_by(|a, b| {
        let pa = a.get("preco").and_then(|v| v.num()).unwrap_or(9e9);
        let pb = b.get("preco").and_then(|v| v.num()).unwrap_or(9e9);
        pa.partial_cmp(&pb).unwrap_or(std::cmp::Ordering::Equal)
    });
    itens.truncate(3);
    itens
}

// correcao2: extracao de pagina de loja/portal NO RUST (era
// Python _jsonld/_meta/_extrair/_candidatos/_relevante, excluido).
// Python so busca a pagina crua HTTPS e entrega o texto.
fn host_de(url: &str) -> String {
    url.split("://").nth(1).unwrap_or("")
        .trim_start_matches("www.").split('/').next()
        .unwrap_or("").to_string()
}
pub fn relevante31(titulo: &str, url: &str, texto: &str,
                   categoria: &str) -> bool {
    let n = norm(texto);
    let alvo = norm(&format!("{} {}", titulo, url));
    if n.contains("roteador")
        || (categoria == "melhor_preco" && alvo.contains("roteador")) {
        if !alvo.contains("roteador") { return false; }
        if tem(&alvo, &["adaptador", "cabo", "antena", "access point",
                        "injetor", "fonte poe", "suporte", "case",
                        "bolsa"]) { return false; }
        // kit com 2+ unidades / 2 pack nao e roteador unico
        for marca in ["kit com ", "2 pack", "3 pack", "2-pack",
                      "3-pack", "2 roteadores", "3 roteadores"] {
            if alvo.contains(marca) { return false; }
        }
        return tem(&alvo, &["wi-fi 6", "wifi 6", "wifi6", "802.11ax",
                            "ax1500", "ax1800", "ax3000", "ax5400",
                            "ax6000"]);
    }
    true
}
fn desescapa(s: &str) -> String {
    s.replace("&amp;", "&").replace("&quot;", "\"")
        .replace("&#39;", "'").replace("&apos;", "'")
        .replace("&lt;", "<").replace("&gt;", ">")
        .replace("&nbsp;", " ").replace("\\/", "/")
}
fn limpa_tags(s: &str) -> String {
    let mut out = String::new();
    let mut dentro = false;
    for c in s.chars() {
        match c {
            '<' => dentro = true,
            '>' => { dentro = false; out.push(' '); }
            _ if !dentro => out.push(c),
            _ => {}
        }
    }
    colapsa(&desescapa(&out))
}
fn anuncio_item(titulo: &str, url: &str, preco: f64,
                preco_txt: &str, fonte_preco: &str) -> J {
    let mut i = J::obj_vazio();
    i.set("titulo", J::Str(titulo.chars().take(110).collect()));
    i.set("url", J::Str(url.into()));
    i.set("trecho", J::Str(format!("Preco {}. {}",
        preco_txt, titulo.chars().take(200).collect::<String>())));
    i.set("fonte", J::Str(host_de(url)));
    i.set("_preco", J::Num(preco));
    i.set("_preco_conferido", J::Bool(true));
    i.set("_preco_fonte31", J::Str(fonte_preco.into()));
    i
}
fn anda_jsonld(no: &J, url_base: &str, out: &mut Vec<J>,
               vistos: &mut Vec<String>) {
    match no {
        J::Obj(_) => {
            let tipo = txt(no.get("@type"));
            if let Some(ofertas) = no.get("offers") {
                let nome = txt(no.get("name"));
                if !nome.is_empty() || tipo == "Product"
                    || tipo == "Offer" {
                    let lista: Vec<J> = match ofertas {
                        J::Arr(a) => a.clone(),
                        x => vec![x.clone()],
                    };
                    for of in &lista {
                        if txt(of.get("@type")) == "AggregateOffer" {
                            continue;
                        }
                        let disp = txt(of.get("availability"));
                        if tem(&disp, &["OutOfStock", "SoldOut",
                                        "Discontinued"]) { continue; }
                        let preco = dec(of.get("price"))
                            .or_else(|| dec(of.get("lowPrice")))
                            .or_else(|| txt(of.get("price"))
                                .replace(',', ".").parse::<f64>().ok()
                                .filter(|v| (10.0..=100000.0).contains(v)));
                        let mut url = txt(of.get("url"));
                        if url.is_empty() { url = txt(no.get("url")); }
                        if url.starts_with('/') {
                            let base = url_base.split("://").nth(1)
                                .unwrap_or("");
                            let host = base.split('/').next()
                                .unwrap_or("");
                            let esquema = url_base.split("://").next()
                                .unwrap_or("https");
                            url = format!("{}://{}{}", esquema, host, url);
                        }
                        if let Some(v) = preco {
                            if link_direto31(&url)
                                && !vistos.contains(&url) {
                                vistos.push(url.clone());
                                let nome = colapsa(&desescapa(
                                    if nome.is_empty() {
                                        "anuncio"
                                    } else { &nome }));
                                out.push(anuncio_item(&nome, &url, v,
                                    &format!("R$ {}", fmt_moeda(v, 2)),
                                    "jsonld_oferta"));
                            }
                        }
                    }
                }
            }
            if let J::Obj(m) = no {
                for (_, v) in m { anda_jsonld(v, url_base, out, vistos); }
            }
        }
        J::Arr(a) => for v in a { anda_jsonld(v, url_base, out, vistos); },
        _ => {}
    }
}
fn links_pagina(pagina: &str, url_base: &str)
    -> Vec<(usize, usize, String, String)> {
    // (ini,fim,link,titulo) href/markdown/json/relativo, em chars
    let chars: Vec<char> = pagina.chars().collect();
    let baixo: String = pagina.to_lowercase();
    let bchars: Vec<char> = baixo.chars().collect();
    let mut out: Vec<(usize, usize, String, String)> = Vec::new();
    let fatia = |a: usize, z: usize, cs: &[char]| -> String {
        cs[a.min(cs.len())..z.min(cs.len())].iter().collect()
    };
    let busca = |padrao: &str, desde: usize| -> Option<usize> {
        let pc: Vec<char> = padrao.chars().collect();
        if pc.is_empty() || desde >= bchars.len() { return None; }
        (desde..=bchars.len().saturating_sub(pc.len()))
            .find(|&i| bchars[i..i + pc.len()] == pc[..])
    };
    let mut i = 0;
    while let Some(pos) = busca("href=", i) {
        let mut j = pos + 5;
        let aspas = if j < chars.len()
            && (chars[j] == '"' || chars[j] == '\'') {
            let a = chars[j]; j += 1; Some(a)
        } else { None };
        let ini = j;
        while j < chars.len() {
            match aspas {
                Some(a) if chars[j] == a => break,
                None if chars[j].is_whitespace() || chars[j] == '>' => break,
                _ => j += 1,
            }
        }
        let link = desescapa(&fatia(ini, j, &chars));
        let mut titulo = String::new();
        if let Some(gt) = busca(">", j) {
            if let Some(fim_a) = busca("</a>", gt) {
                if fim_a - gt < 600 {
                    titulo = limpa_tags(&fatia(gt + 1, fim_a, &chars));
                }
            }
        }
        out.push((pos, j, link, titulo));
        i = j.max(pos + 5);
    }
    // markdown [titulo](url)
    i = 0;
    while let Some(pos) = busca("](", i) {
        let ini = pos + 2;
        let mut j = ini;
        while j < chars.len() && chars[j] != ')' && !chars[j].is_whitespace() {
            j += 1;
        }
        let link = fatia(ini, j, &chars);
        if link.starts_with("http") {
            let abre = (0..pos).rev().find(|&k| chars[k] == '[')
                .unwrap_or(pos);
            let titulo = limpa_tags(&fatia(abre + 1, pos, &chars));
            out.push((abre, j, desescapa(&link), titulo));
        }
        i = j.max(pos + 2);
    }
    // JSON/relativo "/produto/..." "/imovel/..." e urls http soltas
    for padrao in ["\"/produto/", "\"/imovel/", "\"/anuncio/",
                   "\"https://", "\"http://", "\"https:\\/\\/",
                   "\"http:\\/\\/"] {
        i = 0;
        while let Some(pos) = busca(padrao, i) {
            let ini = pos + 1;
            let mut j = ini;
            while j < chars.len() && chars[j] != '"'
                && !chars[j].is_whitespace() { j += 1; }
            let link = desescapa(&fatia(ini, j, &chars));
            out.push((pos, j, link, String::new()));
            i = j.max(pos + padrao.len());
            if out.len() > 4000 { break; }
        }
    }
    let _ = url_base;
    out.sort_by_key(|x| x.0);
    out
}
fn url_absoluta(link: &str, url_base: &str) -> String {
    let l = link.trim().split('#').next().unwrap_or("").to_string();
    if l.starts_with('/') {
        let esquema = url_base.split("://").next().unwrap_or("https");
        let host = url_base.split("://").nth(1).unwrap_or("")
            .split('/').next().unwrap_or("");
        format!("{}://{}{}", esquema, host, l)
    } else { l }
}
pub fn extrair_pagina31(pagina: &str, url_base: &str,
                        categoria: &str, texto: &str) -> Vec<J> {
    let mut out: Vec<J> = Vec::new();
    let mut vistos: Vec<String> = Vec::new();
    // JSON-LD Product/Offer
    let baixo = ascii_baixo(pagina);
    let mut desde = 0;
    while let Some(rel) = baixo[desde..].find("application/ld+json") {
        let pos = desde + rel;
        let Some(gt_rel) = pagina[pos..].find('>') else { break };
        let ini = pos + gt_rel + 1;
        let Some(fim_rel) = baixo[ini..].find("</script>") else { break };
        let bruto = desescapa(pagina[ini..ini + fim_rel].trim());
        if let Some(d) = parse(&bruto) {
            anda_jsonld(&d, url_base, &mut out, &mut vistos);
        }
        desde = ini + fim_rel;
        if out.len() >= 6 { break; }
    }
    out.retain(|x| relevante31(&txt(x.get("titulo")),
        &txt(x.get("url")), texto, categoria));
    vistos = out.iter().map(|x| txt(x.get("url"))).collect();
    if out.is_empty() {
        // meta product:price:amount + og:url/titulo
        let mut preco: Option<f64> = None;
        let mut canon = String::new();
        let mut titulo = String::new();
        for trecho in pagina.split("<meta").skip(1) {
            let tag = trecho.split('>').next().unwrap_or("");
            let tag_b = tag.to_lowercase();
            let conteudo = tag.split("content=\"").nth(1)
                .or_else(|| tag.split("content='").nth(1))
                .map(|r| r.split(['"', '\'']).next().unwrap_or(""))
                .unwrap_or("");
            if tag_b.contains("product:price:amount")
                || tag_b.contains("og:price:amount") {
                preco = conteudo.replace(',', ".").parse::<f64>().ok()
                    .filter(|v| (10.0..=100000.0).contains(v));
            } else if tag_b.contains("og:url") {
                canon = desescapa(conteudo);
            } else if tag_b.contains("og:title") {
                titulo = desescapa(conteudo);
            }
        }
        let url = if link_direto31(&canon) { canon }
            else { url_base.to_string() };
        if let Some(v) = preco {
            if link_direto31(&url)
                && relevante31(&titulo, &url, texto, categoria) {
                vistos.push(url.clone());
                out.push(anuncio_item(
                    if titulo.is_empty() { "anuncio" } else { &titulo },
                    &url, v, &format!("R$ {}", fmt_moeda(v, 2)),
                    "meta_preco"));
            }
        }
    }
    if link_direto31(url_base) {
        let cabeca: String = limpa_tags(
            &pagina.chars().take(12000).collect::<String>());
        if tem(&norm(&cabeca), &["produto indisponivel",
                "ops! ja que esgotou", "todos vendidos",
                "avise-me quando chegar"]) {
            return Vec::new();
        }
    }
    let chars: Vec<char> = pagina.chars().collect();
    for (ini, fim, link_bruto, titulo) in links_pagina(pagina, url_base) {
        let link = url_absoluta(&link_bruto, url_base);
        if !link.starts_with("http") || vistos.contains(&link)
            || !link_direto31(&link)
            || !relevante31(&titulo, &link, texto, categoria) {
            continue;
        }
        let a = ini.saturating_sub(700);
        let z = (fim + 700).min(chars.len());
        let janela = limpa_tags(
            &chars[a..z].iter().collect::<String>());
        let bruto_janela: String =
            chars[a..z].iter().collect();
        let achado = preco_completo31(&janela)
            .or_else(|| preco_json31(&bruto_janela))
            .or_else(|| preco_url31(&link).map(|v| (v,
                format!("R$ {}", fmt_moeda(v, 0)))));
        let Some((preco, preco_txt)) = achado else { continue };
        vistos.push(link.clone());
        out.push(anuncio_item(
            if titulo.is_empty() { "anuncio" } else { &titulo },
            &link, preco, &preco_txt, "fonte_direta"));
        if out.len() >= 6 { break; }
    }
    out
}
pub fn candidatos31(pagina: &str, url_base: &str, texto: &str,
                    categoria: &str) -> Vec<J> {
    let mut out: Vec<J> = Vec::new();
    let mut vistos: Vec<String> = Vec::new();
    for (_, _, link_bruto, titulo) in links_pagina(pagina, url_base) {
        let link = url_absoluta(&link_bruto, url_base);
        if vistos.contains(&link) || !link_direto31(&link)
            || !relevante31(&titulo, &link, texto, categoria) {
            continue;
        }
        vistos.push(link.clone());
        let mut i = J::obj_vazio();
        i.set("titulo", J::Str(titulo.chars().take(140).collect()));
        i.set("url", J::Str(link.clone()));
        i.set("fonte", J::Str(host_de(&link)));
        out.push(i);
        if out.len() >= 12 { break; }
    }
    out
}

fn formatar_anuncio31(pedido: &J) -> Saida {
    let payload = pedido.get("payload").cloned().unwrap_or(J::Null);
    let modo = txt(payload.get("modo"));
    let mut s = Saida::nova("anuncio31", &txt(pedido.get("tipo")));
    if modo == "extrair_pagina" || modo == "candidatos"
        || modo == "relevante" {
        let texto_p = txt(pedido.get("texto"));
        let cat = txt(payload.get("categoria"));
        if modo == "relevante" {
            s.extra.push(("relevante".into(), J::Bool(relevante31(
                &txt(payload.get("titulo")), &txt(payload.get("url")),
                &texto_p, &cat))));
            return s;
        }
        let pagina = txt(payload.get("pagina"));
        let url_base = txt(payload.get("url_base"));
        let itens = if modo == "extrair_pagina" {
            extrair_pagina31(&pagina, &url_base, &cat, &texto_p)
        } else {
            candidatos31(&pagina, &url_base, &texto_p, &cat)
        };
        s.extra.push(("anuncios".into(), J::Arr(itens)));
        return s;
    }
    if modo == "nome" {
        s.extra.push(("nome".into(), J::Str(nome_anuncio31(
            &txt(payload.get("titulo")), &txt(payload.get("url"))))));
        return s;
    }
    if modo == "preco" {
        match preco_completo31(&txt(payload.get("bruto"))) {
            Some((v, t)) => {
                s.extra.push(("preco".into(), J::Num(v)));
                s.extra.push(("preco_txt".into(), J::Str(t)));
            }
            None => s.extra.push(("preco".into(), J::Null)),
        }
        return s;
    }
    if modo == "preco_url" {
        s.extra.push(("preco".into(),
            preco_url31(&txt(payload.get("url"))).map(J::Num).unwrap_or(J::Null)));
        return s;
    }
    if modo == "link_direto" {
        s.extra.push(("direto".into(),
            J::Bool(link_direto31(&txt(payload.get("url"))))));
        return s;
    }
    if modo == "confirmar" {
        // seleção: link direto, cidade pedida, preço conferido,
        // teto, bairro pedido primeiro (era _confirmar_anuncios31)
        let texto = norm(&txt(pedido.get("texto")));
        let loc = payload.get("loc").cloned().unwrap_or(J::Null);
        let mut teto = dec(loc.get("preco_max"));
        if teto.is_none() {
            for marca in ["ate ", "maximo ", "teto "] {
                if let Some(pos) = texto.find(marca) {
                    let resto = &texto[pos + marca.len()..];
                    let num: String = resto.chars()
                        .take_while(|c| c.is_ascii_digit()).collect();
                    if (3..=5).contains(&num.len()) {
                        teto = num.parse().ok();
                        break;
                    }
                }
            }
        }
        let bairros: Vec<&str> = ["bethania", "betania", "vagalume"]
            .iter().cloned().filter(|b| texto.contains(b)).collect();
        let resultados = payload.get("resultados")
            .and_then(|v| v.as_arr()).cloned().unwrap_or_default();
        let mut out: Vec<J> = Vec::new();
        for r in &resultados {
            let url = {
                let u = txt(r.get("url_final"));
                if u.is_empty() { txt(r.get("url")) } else { u }
            };
            if !link_direto31(&url) { continue; }
            let alvo = norm(&format!("{} {} {}", txt(r.get("titulo")),
                                     txt(r.get("trecho")), url));
            if texto.contains("ipatinga") && alvo.contains("belo-horizonte") {
                continue;
            }
            if texto.contains("ipatinga") && !alvo.contains("ipatinga") {
                continue;
            }
            let bruto = format!("{} {} {}", txt(r.get("titulo")),
                                txt(r.get("trecho")),
                                txt(r.get("trecho_pagina")));
            let (preco, fonte_preco) = match preco_completo31(&bruto) {
                Some((v, _)) => (Some(v), "trecho"),
                None => (preco_url31(&url), "slug_anuncio"),
            };
            if let (Some(v), Some(t)) = (preco, teto) {
                if v > t { continue; }
            }
            let mut item = r.clone();
            if let Some(v) = preco {
                item.set("_preco", J::Num(v));
                item.set("_preco_conferido", J::Bool(true));
                item.set("_preco_fonte31", J::Str(fonte_preco.into()));
            }
            item.set("_bairro31", J::Num(
                if bairros.iter().any(|b| alvo.contains(b)) { 0.0 } else { 1.0 }));
            out.push(item);
        }
        out.sort_by(|a, b| {
            let chave = |x: &J| (
                if x.get("_preco_conferido").map(|v| v.verdade())
                    .unwrap_or(false) { 0 } else { 1 },
                x.get("_bairro31").and_then(|v| v.num()).unwrap_or(1.0) as i64,
                x.get("_preco").and_then(|v| v.num()).unwrap_or(9e9));
            let (a1, a2, a3) = chave(a);
            let (b1, b2, b3) = chave(b);
            (a1, a2).cmp(&(b1, b2))
                .then(a3.partial_cmp(&b3).unwrap_or(std::cmp::Ordering::Equal))
        });
        out.truncate(6);
        s.extra.push(("resultados".into(), J::Arr(out)));
        return s;
    }
    let resultados = payload.get("resultados")
        .and_then(|v| v.as_arr()).cloned()
        .unwrap_or_else(|| payload.as_arr().cloned().unwrap_or_default());
    let teto = payload.get("teto").and_then(|v| v.num());
    let itens = itens_anuncio31(&resultados, teto);
    // linhas (gate/pesquisa): só anúncio direto com preço completo
    let mut linhas: Vec<String> = Vec::new();
    {
        let mut vistos: Vec<String> = Vec::new();
        for r in &resultados {
            let url = {
                let u = txt(r.get("url_final"));
                if u.is_empty() { txt(r.get("url")) } else { u }
            };
            if vistos.contains(&url) || !link_direto31(&url) { continue; }
            let bruto = format!("{} {} {}", txt(r.get("titulo")),
                                txt(r.get("trecho")),
                                txt(r.get("trecho_pagina")));
            let achado = preco_completo31(&bruto).or_else(||
                preco_url31(&url).map(|v| (v, format!("R$ {}", fmt_moeda(v, 0)))));
            let (preco, preco_txt) = match achado {
                Some(x) => x, None => continue,
            };
            if teto.map(|t| preco > t).unwrap_or(false) { continue; }
            vistos.push(url.clone());
            let fonte = {
                let f = txt(r.get("fonte"));
                if !f.is_empty() { f } else {
                    url.split("://").nth(1).unwrap_or("")
                        .trim_start_matches("www.").split('/').next()
                        .unwrap_or("").to_string()
                }
            };
            linhas.push(format!("- {} | {} (conferido em {})\n  {}",
                nome_anuncio31(&txt(r.get("titulo")), &url),
                preco_txt, fonte, url));
            if linhas.len() >= 3 { break; }
        }
    }
    s.extra.push(("itens".into(), J::Arr(itens.clone())));
    s.extra.push(("linhas".into(), J::Str(linhas.join("\n"))));
    if itens.is_empty() { return s; }
    let cache = itens.iter().any(|x|
        !matches!(x.get("_cache_idade_s"), None | Some(J::Null)));
    let mut resp_linhas: Vec<String> = Vec::new();
    for (i, x) in itens.iter().enumerate() {
        resp_linhas.push(format!("{}. {} | {} | {}\n   {}", i + 1,
            txt(x.get("nome")), txt(x.get("preco_txt")),
            txt(x.get("loja")), txt(x.get("url"))));
    }
    let cab = if cache {
        let idade = itens[0].get("_cache_idade_s")
            .and_then(|v| v.num()).unwrap_or(0.0) as i64;
        let val = itens[0].get("_cache_validade_s")
            .and_then(|v| v.num()).unwrap_or(0.0) as i64;
        format!("Mesmo anuncio conferido de novo, Danilo (cache de {}s, \
                 validade {}h; preco pode mudar, confere no link):",
                idade, (val / 3600).max(1))
    } else {
        "Achei anuncio com preco conferido, Danilo:".to_string()
    };
    let mut resp = format!("{}\n{}", cab, resp_linhas.join("\n"));
    if itens.len() >= 2 {
        resp.push_str(&format!("\nMais barato conferido: {} por {} ({}).",
            txt(itens[0].get("nome")), txt(itens[0].get("preco_txt")),
            txt(itens[0].get("loja"))));
    }
    s.resposta = Some(resp);
    s.acao = "pesquisa_agente".into();
    s.fonte_resposta = "web".into();
    let mut dados = J::obj_vazio();
    dados.set("urls", J::de_textos(&itens.iter()
        .map(|x| txt(x.get("url"))).collect::<Vec<_>>()));
    dados.set("busca_fraca", J::Bool(false));
    dados.set("cache_anuncio31", J::Bool(cache));
    dados.set("anuncios", J::Arr(itens.iter().map(|x| {
        let mut a = J::obj_vazio();
        a.set("nome", x.get("nome").cloned().unwrap_or(J::Null));
        a.set("preco", x.get("preco").cloned().unwrap_or(J::Null));
        a.set("loja", x.get("loja").cloned().unwrap_or(J::Null));
        a.set("url", x.get("url").cloned().unwrap_or(J::Null));
        a
    }).collect()));
    s.dados = dados;
    s.extra.push(("completo".into(), J::Bool(true)));
    s
}

// ---------- bloco33 clima: preparação (cidade/offset) + formatação ----------
const CIDADES33: &[&str] = &["ipatinga", "timoteo", "coronel fabriciano",
    "santana do paraiso", "belo horizonte", "sao paulo", "rio de janeiro",
    "ouro preto", "governador valadares"];

fn clima_preparacao(pedido: &J) -> Option<J> {
    let texto = txt(pedido.get("texto"));
    let mut n = norm(&texto).trim().to_string();
    for prefixo in ["zeus, ", "zeus ", "senhor do olimpio, ",
                    "senhor do olimpio "] {
        if let Some(resto) = n.strip_prefix(prefixo) {
            n = resto.to_string();
            break;
        }
    }
    let ctx = pedido.get("contexto").cloned().unwrap_or(J::Null);
    let mut hist = String::new();
    for chave in ["ultimas", "historico", "mensagens", "conversa"] {
        if let Some(arr) = ctx.get(chave).and_then(|v| v.as_arr()) {
            for item in arr {
                hist.push_str(&txt(item.get("texto")));
                hist.push(' ');
                hist.push_str(&txt(item.get("resposta")));
                hist.push(' ');
                hist.push_str(&txt(item.get("content")));
                hist.push(' ');
            }
            break;
        }
    }
    hist.push_str(&txt(pedido.get("anterior")));
    let hn = norm(&hist);
    let ctx_clima = tem(&hn, &["clima", "tempo", "chuva", "chover",
        "temperatura", "previsao", "open-meteo", "minima", "maxima",
        "graus"]);
    // follow-up curto: "e amanha?" / "depois de amanha, como fica?"
    let curto_base = n.trim().trim_end_matches('?').trim();
    let curto_limpo = curto_base.strip_prefix("e ").unwrap_or(curto_base);
    let (segue, curto_dia) = {
        let mut dia: Option<&str> = None;
        for d in ["depois de amanha", "no dia seguinte", "amanha",
                  "hoje", "depois"] {
            if curto_limpo == d
                || curto_limpo.starts_with(&format!("{},", d))
                || curto_limpo.starts_with(&format!("{} ", d)) {
                let resto = curto_limpo[d.len()..].trim()
                    .trim_start_matches(',').trim();
                if resto.is_empty() || tem(resto, &["como fica",
                    "como vai estar", "como ta", "como esta",
                    "quantos graus", "vai chover", "chove", "faz sol",
                    "e ai"]) {
                    dia = Some(d);
                }
                break;
            }
        }
        (dia.is_some() && ctx_clima, dia.unwrap_or(""))
    };
    let quer = segue || tem(&n, &["clima", "previsao do tempo", "previsao",
        "tempo hoje", "tempo amanha", "tempo agora", "tempo depois",
        "tempo em", "como ta o tempo", "como esta o tempo",
        "como fica o tempo", "como vai estar o tempo", "vai chover",
        "chance de chuva", "temperatura", "quantos graus",
        "fazer sol", "guarda-chuva", "guarda chuva"]);
    if !quer { return None; }
    if tem(&n, &["tempo de resposta", "tempo de carregamento",
                 "tempo de espera", "clima organizacional",
                 "clima de tensao", "clima de medo"]) {
        return None;
    }
    let off: i64 = if n.contains("depois de amanha") { 2 }
        else if segue && (curto_dia == "depois"
                          || curto_dia == "no dia seguinte") {
            if hn.contains("amanha") { 2 } else { 1 }
        } else if palavra(&n, "amanha") { 1 } else { 0 };
    let mut cidade: Option<String> = None;
    for c in CIDADES33 {
        if n.contains(c) || (segue && hn.contains(c)) {
            cidade = Some(c.to_string());
            break;
        }
    }
    if cidade.is_none() {
        if let Some(pos) = n.find(" em ") {
            let resto = &n[pos + 4..];
            let mut cand = resto.trim_end_matches('?').trim().to_string();
            for corte in [" hoje", " amanha", " depois"] {
                if let Some(p) = cand.find(corte) { cand.truncate(p); }
            }
            let cand = cand.trim().to_string();
            if cand.len() >= 3 && cand.len() <= 30
                && !["casa", "geral", "media"].contains(&cand.as_str())
                && cand.chars().all(|c| c.is_alphabetic() || c == ' ') {
                cidade = Some(cand);
            }
        }
    }
    let cidade = cidade.unwrap_or_else(|| {
        let c = txt(ctx.get("cidade_local"));
        let c = if c.is_empty() { txt(ctx.get("cidade")) } else { c };
        if c.trim().is_empty() { "ipatinga".into() }
        else { norm(c.trim()) }
    });
    let (y, m, d) = agora_partes(pedido)?;
    let (ay, am, ad) = civil_dias(dias_civil(y, m, d) + off);
    let mut prep = J::obj_vazio();
    prep.set("cidade", J::Str(cidade.clone()));
    prep.set("cidade_nome", J::Str(titulo_cidade(&cidade)));
    prep.set("offset", J::Num(off as f64));
    prep.set("rotulo", J::Str(
        ["hoje", "amanha", "depois de amanha"][off as usize].into()));
    prep.set("alvo", J::Str(format!("{:04}-{:02}-{:02}", ay, am, ad)));
    Some(prep)
}
fn formatar_clima33(pedido: &J) -> Saida {
    let prep = clima_preparacao(pedido).unwrap_or(J::obj_vazio());
    let rotulo = txt(prep.get("rotulo"));
    let cidade_nome = txt(prep.get("cidade_nome"));
    let alvo = txt(prep.get("alvo"));
    let off = prep.get("offset").and_then(|v| v.num()).unwrap_or(0.0) as i64;
    let mut s = Saida::nova("clima33", &rotulo);
    s.preparacao = prep;
    let payload_bruto = payload_json(pedido.get("payload"));
    let payload = match payload_bruto.get("forecast") {
        Some(f) => payload_json(Some(f)),
        None => payload_bruto.clone(),
    };
    // rodada 1: só geocode cru -> Rust monta o pedido do forecast
    if payload.get("daily").is_none() {
        let payload = &payload_bruto;
        if let Some(geo) = payload.get("geo") {
            let geo = payload_json(Some(geo));
            let res = geo.get("results").and_then(|v| v.as_arr())
                .and_then(|a| a.first()).cloned();
            if let Some(res) = res {
                let lat = res.get("latitude").and_then(|v| v.num());
                let lon = res.get("longitude").and_then(|v| v.num());
                if let (Some(lat), Some(lon)) = (lat, lon) {
                    s.precisa.push(pedido_io("forecast", format!(
                        "https://api.open-meteo.com/v1/forecast?latitude={}\
                         &longitude={}&current=temperature_2m,wind_speed_10m\
                         &hourly=precipitation_probability\
                         &daily=temperature_2m_max,temperature_2m_min,\
                         precipitation_probability_max\
                         &timezone=America%2FSao_Paulo&forecast_days=7",
                        lat, lon), "GET", ""));
                    return s;
                }
            }
        }
    }
    let daily = payload.get("daily").cloned().unwrap_or(J::Null);
    let tempos: Vec<String> = daily.get("time").and_then(|v| v.as_arr())
        .map(|a| a.iter().map(|x| x.texto()).collect())
        .unwrap_or_default();
    let idx = tempos.iter().position(|t| t == &alvo);
    let sem_fonte = |s: &mut Saida, detalhe: bool| {
        s.resposta = Some(format!(
            "Nao confirmei a previsao de {} em {} agora, Danilo; \
             nao vou inventar temperatura nem chuva.{}",
            rotulo, cidade_nome,
            if detalhe { " Tenta de novo em um minuto." } else { "" }));
        s.acao = "clima33_sem_fonte".into();
    };
    let i = match idx {
        Some(i) => i,
        None => { sem_fonte(&mut s, true); return s; }
    };
    let valor = |k: &str| daily.get(k).and_then(|v| v.as_arr())
        .and_then(|a| a.get(i)).and_then(|v| v.num());
    let (tmin, tmax, chuva) = (valor("temperature_2m_min"),
        valor("temperature_2m_max"), valor("precipitation_probability_max"));
    let (tmin, tmax) = match (tmin, tmax) {
        (Some(a), Some(b)) => (a, b),
        _ => { sem_fonte(&mut s, false); return s; }
    };
    let dias = ["segunda", "terca", "quarta", "quinta", "sexta",
                "sabado", "domingo"];
    let (ay, am, ad) = {
        let p: Vec<&str> = alvo.split('-').collect();
        (p[0].parse::<i64>().unwrap_or(2027),
         p[1].parse::<i64>().unwrap_or(1),
         p[2].parse::<i64>().unwrap_or(1))
    };
    let wd = dias[weekday(ay, am, ad)];
    let rotulo_cap = {
        let mut c = rotulo.chars();
        match c.next() {
            Some(p) => p.to_uppercase().collect::<String>() + c.as_str(),
            None => rotulo.clone(),
        }
    };
    let mut partes = vec![format!(
        "{} ({}, {:02}/{:02}) em {}: minima de {:.0} graus e maxima de {:.0} graus",
        rotulo_cap, wd, ad, am, cidade_nome, tmin, tmax)];
    if off == 0 {
        if let Some(cur) = payload.get("current")
            .and_then(|c| c.get("temperature_2m")).and_then(|v| v.num()) {
            partes.push(format!("agora faz {:.0} graus", cur));
        }
    }
    if let Some(chuva) = chuva {
        partes.push(format!("chance de chuva de ate {:.0}%", chuva));
    }
    s.resposta = Some(format!("{}. Fonte: Open-Meteo.", partes.join(", ")));
    let mut info = J::obj_vazio();
    info.set("cidade", J::Str(cidade_nome));
    info.set("data", J::Str(alvo));
    info.set("offset", J::Num(off as f64));
    info.set("tmin", J::Num(tmin));
    info.set("tmax", J::Num(tmax));
    info.set("chuva_pct", chuva.map(J::Num).unwrap_or(J::Null));
    let mut dados = J::obj_vazio();
    dados.set("clima33", info);
    s.dados = dados;
    s
}

// ---------- bloco36 cotação dólar/ouro ----------
fn cotacao_quer(texto: &str) -> (bool, bool) {
    let n = norm(texto);
    if alguma_palavra(&n, &["significa", "conceito", "historia",
        "joalheria", "alianca", "comprar", "loja", "saldo", "trade",
        "posicao", "leque"]) || n.contains("ouro preto") {
        return (false, false);
    }
    let dolar = alguma_palavra(&n, &["dolar", "usd"])
        && alguma_palavra(&n, &["cotacao", "preco", "quanto", "vale",
                                "ta", "esta", "hoje", "agora"]);
    let ouro = palavra(&n, "ouro")
        && alguma_palavra(&n, &["cotacao", "preco", "quanto", "vale",
                                "grama", "gramas", "hoje", "agora"]);
    (dolar, ouro)
}
fn formatar_cotacao36(pedido: &J) -> Saida {
    let texto = txt(pedido.get("texto"));
    let (quer_dolar, quer_ouro) = cotacao_quer(&texto);
    let tipo = if quer_dolar && quer_ouro { "dolar_ouro" }
        else if quer_dolar { "dolar" } else { "ouro" };
    let mut s = Saida::nova("cotacao36", tipo);
    let payload = pedido.get("payload").cloned().unwrap_or(J::Null);
    let dados = |k: &str| payload_json(payload.get(k));
    let bcb = dados("bcb");
    let awesome = dados("awesome");
    let goldbrl = dados("goldbrl");
    let gold = dados("gold");
    let erapi = dados("erapi");
    let erros = payload.get("_erros").cloned().unwrap_or(J::obj_vazio());
    let mut partes: Vec<String> = Vec::new();
    let mut info = J::obj_vazio();
    let bcb_primeiro = bcb.get("value").and_then(|v| v.as_arr())
        .and_then(|a| a.first()).cloned().unwrap_or(J::Null);
    if quer_dolar {
        let compra = dec(bcb_primeiro.get("cotacaoCompra"));
        let venda = dec(bcb_primeiro.get("cotacaoVenda"));
        if let (Some(compra), Some(venda)) = (compra, venda) {
            let quando: String = txt(bcb_primeiro.get("dataHoraCotacao"))
                .chars().take(16).collect::<String>().replace('T', " ");
            let tipo_boletim = {
                let t = txt(bcb_primeiro.get("tipoBoletim"));
                if t.is_empty() { "PTAX".to_string() } else { t }
            };
            partes.push(format!(
                "Dolar PTAX Banco Central: compra R$ {}, venda R$ {}, \
                 boletim {} de {}, Danilo. Fonte: BCB PTAX.",
                fmt_moeda(compra, 4), fmt_moeda(venda, 4),
                tipo_boletim, quando));
            let mut d = J::obj_vazio();
            d.set("compra", J::Str(format!("{}", compra)));
            d.set("venda", J::Str(format!("{}", venda)));
            d.set("quando", J::Str(quando));
            d.set("fonte", J::Str("BCB PTAX".into()));
            info.set("dolar", d);
        } else if let Some(usd) = dec(awesome.get("USDBRL")
                .and_then(|x| x.get("bid"))) {
            let quando = txt(awesome.get("USDBRL")
                .and_then(|x| x.get("create_date")));
            partes.push(format!(
                "Dolar reserva AwesomeAPI: R$ {}, carimbo {}, Danilo. \
                 BCB PTAX nao respondeu agora, nao vou chamar de oficial.",
                fmt_moeda(usd, 4), quando));
            let mut d = J::obj_vazio();
            d.set("venda", J::Str(format!("{}", usd)));
            d.set("quando", J::Str(quando));
            d.set("fonte", J::Str("AwesomeAPI reserva".into()));
            info.set("dolar", d);
        }
    }
    if quer_ouro {
        // reservas rotuladas, nunca oficial: gold-api XAU/BRL >
        // AwesomeAPI XAU-BRL > XAU/USD x USD/BRL (BCB/er-api)
        let mut brl_troy = dec(goldbrl.get("price"));
        let mut fonte_ouro =
            "gold-api XAU/BRL direto (reserva, nao oficial)".to_string();
        let xau = dec(gold.get("price"))
            .or_else(|| dec(awesome.get("XAUUSD").and_then(|x| x.get("bid"))));
        let mut usd = dec(goldbrl.get("exchangeRate"))
            .or_else(|| dec(awesome.get("USDBRL").and_then(|x| x.get("bid"))));
        let mut fonte_usd = "gold-api/AwesomeAPI (reserva)".to_string();
        if brl_troy.is_none() {
            brl_troy = dec(awesome.get("XAUBRL").and_then(|x| x.get("bid")));
            fonte_ouro = "AwesomeAPI XAU-BRL (reserva, nao oficial)".into();
        }
        if brl_troy.is_none() {
            if let (Some(x), Some(u)) = (xau, usd) {
                brl_troy = Some(x * u);
                fonte_ouro = format!(
                    "gold-api/AwesomeAPI XAU/USD (reserva) x dolar {}",
                    fonte_usd);
            }
        }
        if brl_troy.is_none() {
            if let Some(x) = xau {
                if let Some(venda) = dec(bcb_primeiro.get("cotacaoVenda")) {
                    usd = Some(venda);
                    fonte_usd = "BCB PTAX venda oficial".into();
                } else if usd.is_none() {
                    usd = dec(erapi.get("rates").and_then(|r| r.get("BRL")));
                    fonte_usd = "open.er-api (reserva, nao oficial)".into();
                }
                if let Some(u) = usd {
                    brl_troy = Some(x * u);
                    fonte_ouro = format!(
                        "gold-api/AwesomeAPI XAU/USD (reserva) x dolar {}",
                        fonte_usd);
                }
            }
        }
        if let Some(brl_troy) = brl_troy {
            let grama = brl_troy / 31.1034768;
            let xau_txt = xau.map(|x| format!("US$ {} a onca troy, ",
                fmt_moeda(x, 2))).unwrap_or_default();
            let usd_txt = usd.map(|u| format!("dolar R$ {}, ",
                fmt_moeda(u, 4))).unwrap_or_default();
            let parte = format!(
                "Ouro: {}{}da R$ {} a grama e R$ {} em 10 gramas, \
                 Danilo. Fonte: {}, conversao 31,1034768 g/onca troy.",
                xau_txt, usd_txt, fmt_moeda(grama, 2),
                fmt_moeda(grama * 10.0, 2), fonte_ouro);
            partes.push(parte.clone());
            let mut o = J::obj_vazio();
            o.set("xau_usd", J::Str(xau.map(|x| format!("{}", x))
                .unwrap_or_default()));
            o.set("usd_brl", J::Str(usd.map(|u| format!("{}", u))
                .unwrap_or_default()));
            o.set("brl_troy", J::Str(format!("{}", brl_troy)));
            o.set("grama_brl", J::Str(fmt_moeda(grama, 2)
                .replace('.', "").replace(',', ".")));
            o.set("fonte", J::Str(fonte_ouro));
            info.set("ouro", o.clone());
            let mut cache = J::obj_vazio();
            cache.set("resposta", J::Str(parte));
            cache.set("info", o);
            s.cache_novo = cache;
        } else if let Some((idade, resp, inf)) = cache_util(pedido) {
            partes.push(format!(
                "{} (cache de {}s, fonte nao respondeu agora)",
                resp, idade));
            let mut o = inf;
            o.set("cache_idade_s", J::Num(idade as f64));
            info.set("ouro", o);
        }
    }
    let mut fontes: Vec<String> = Vec::new();
    if let J::Obj(pares) = &payload {
        for (k, v) in pares {
            if !k.starts_with('_') && v.verdade() { fontes.push(k.clone()); }
        }
    }
    fontes.sort();
    let mut diag = J::obj_vazio();
    diag.set("erros", erros.clone());
    diag.set("fontes", J::de_textos(&fontes));
    diag.set("ok", J::Bool(!partes.is_empty()));
    s.diag = diag;
    if partes.is_empty() {
        s.resposta = Some("Nao conferi a cotacao agora, Danilo: a fonte \
            nao respondeu e nao vou inventar numero. Quer que eu tente \
            de novo?".into());
        let mut c = J::obj_vazio();
        c.set("erro", J::Str("fonte_sem_resposta".into()));
        c.set("erros", erros);
        let mut dados = J::obj_vazio();
        dados.set("cotacao36", c);
        s.dados = dados;
        return s;
    }
    s.resposta = Some(partes.join(" "));
    let mut dados = J::obj_vazio();
    dados.set("cotacao36", info);
    s.dados = dados;
    s
}

// ---------- bloco37 serviço local ----------
fn local_preparacao(pedido: &J) -> Option<J> {
    let n = norm(&txt(pedido.get("texto")));
    if tem(&n, &["significa", "historia", "como fazer", "como copiar",
                 "como trocar", "curso", "vaga de emprego",
                 "fotossintese"]) {
        return None;
    }
    let cat = if alguma_palavra(&n, &["chaveiro", "chaveiros"]) {
        "chaveiro"
    } else if alguma_palavra(&n, &["guincho", "guinchos", "reboque"]) {
        "guincho"
    } else { return None };
    if !tem(&n, &["perto", "proximo", "proxima", " em ", " no ", " na ",
                  "onde", "achar", "acha", "encontrar", "numero",
                  "telefone", "24 horas", "24h", "aberto", "agora",
                  "urgente", "socorro"]) {
        return None;
    }
    let ctx = pedido.get("contexto").cloned().unwrap_or(J::Null);
    let coords = ctx.get("localizacao").and_then(|cl| {
        let lat = cl.get("lat").and_then(|v| v.num())?;
        let lon = cl.get("lon").and_then(|v| v.num())?;
        Some((lat, lon))
    });
    let mut cidade: Option<String> = None;
    for c in CIDADES33 {
        if n.contains(c) { cidade = Some(c.to_string()); break; }
    }
    if cidade.is_none() {
        let c = txt(ctx.get("cidade_local"));
        let c = if c.is_empty() { txt(ctx.get("cidade")) } else { c };
        let c = norm(c.trim());
        if !c.is_empty() { cidade = Some(c); }
    }
    let mut prep = J::obj_vazio();
    prep.set("categoria", J::Str(cat.into()));
    prep.set("cidade", cidade.clone().map(J::Str).unwrap_or(J::Null));
    prep.set("cidade_nome", J::Str(titulo_cidade(
        cidade.as_deref().unwrap_or("perto de voce"))));
    prep.set("coords", coords.map(|(lat, lon)|
        J::Arr(vec![J::Num(lat), J::Num(lon)])).unwrap_or(J::Null));
    prep.set("precisa_localizacao",
        J::Bool(coords.is_none() && cidade.is_none()));
    Some(prep)
}
fn haversine_km(lat1: f64, lon1: f64, lat2: f64, lon2: f64) -> f64 {
    let p = std::f64::consts::PI / 180.0;
    let a = ((lat2 - lat1) * p / 2.0).sin().powi(2)
        + (lat1 * p).cos() * (lat2 * p).cos()
        * ((lon2 - lon1) * p / 2.0).sin().powi(2);
    12742.0 * a.sqrt().asin()
}
fn arredonda1(v: f64) -> f64 { (v * 10.0).round() / 10.0 }
fn item_local(nome: String, dist: Option<f64>, tel: Option<String>,
              endereco: Option<String>, horario: Option<String>,
              url: String) -> J {
    let mut i = J::obj_vazio();
    i.set("nome", J::Str(nome));
    i.set("dist_km", dist.map(J::Num).unwrap_or(J::Null));
    i.set("telefone", tel.map(J::Str).unwrap_or(J::Null));
    i.set("endereco", endereco.map(J::Str).unwrap_or(J::Null));
    i.set("horario", horario.map(J::Str).unwrap_or(J::Null));
    i.set("url", J::Str(url));
    i
}

fn telefone_de(texto: &str) -> Option<String> {
    // (31) 98680-3582 / 31 98680-3582 / 0800 123 4567 do trecho cru
    let chars: Vec<char> = texto.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        if chars[i].is_ascii_digit() || chars[i] == '(' {
            let ini = i;
            let mut j = i;
            while j < chars.len() && (chars[j].is_ascii_digit()
                || matches!(chars[j], '(' | ')' | ' ' | '-')) {
                j += 1;
            }
            let bruto: String = chars[ini..j].iter().collect();
            let digitos: String = bruto.chars()
                .filter(|c| c.is_ascii_digit()).collect();
            if (10..=11).contains(&digitos.len())
                && bruto.contains('-') {
                return Some(bruto.trim().trim_matches('-')
                    .trim().to_string());
            }
            i = j.max(i + 1);
        } else { i += 1; }
    }
    None
}

fn formatar_local37(pedido: &J) -> Saida {
    let prep = local_preparacao(pedido).unwrap_or(J::obj_vazio());
    let cat = txt(prep.get("categoria"));
    let cidade = prep.get("cidade").and_then(|v| v.as_str())
        .map(|s| s.to_string());
    let cidade_nome = txt(prep.get("cidade_nome"));
    let mut s = Saida::nova("local37", &cat);
    s.preparacao = prep.clone();
    if prep.get("precisa_localizacao").map(|v| v.verdade())
        .unwrap_or(false) {
        s.resposta = Some(format!(
            "Pra achar {} perto de onde voce esta agora, Danilo, me \
             libera sua localizacao ai no aparelho. Uso so nesta busca, \
             nao salvo. Se nao quiser, me fala a cidade que eu busco \
             por ela.", cat));
        s.acao = "local37_pedir_localizacao".into();
        let mut info = J::obj_vazio();
        info.set("categoria", J::Str(cat));
        info.set("precisa_localizacao", J::Bool(true));
        let mut dados = J::obj_vazio();
        dados.set("local37", info);
        s.dados = dados;
        return s;
    }
    let payload = pedido.get("payload").cloned().unwrap_or(J::Null);
    // rodada geocode cru -> Rust monta pedidos Overpass (POST cru)
    let coords_prep = prep.get("coords").and_then(|v| v.as_arr())
        .and_then(|a| Some((a.first()?.num()?, a.get(1)?.num()?)));
    let latlon_payload = payload.get("_latlon").and_then(|v| v.as_arr())
        .and_then(|a| Some((a.first()?.num()?, a.get(1)?.num()?)));
    if payload.get("elements").is_none()
        && payload.get("itens37").is_none()
        && payload.get("overpass").is_none()
        && payload.get("overpass_kumi").is_none()
        && payload.get("overpass_z").is_none()
        && payload.get("overpass_lz4").is_none() {
        if let Some(geo) = payload.get("geo") {
            let geo = payload_json(Some(geo));
            let res = geo.get("results").and_then(|v| v.as_arr())
                .and_then(|a| a.first()).cloned();
            match res.and_then(|r| Some((
                    r.get("latitude")?.num()?, r.get("longitude")?.num()?))) {
                Some((lat, lon)) => {
                    s.precisa = pedidos_overpass(&cat, lat, lon);
                    s.preparacao.set("latlon",
                        J::Arr(vec![J::Num(lat), J::Num(lon)]));
                    return s;
                }
                None => {
                    let mut p = payload.clone();
                    let mut erros = J::obj_vazio();
                    erros.set("geocode", J::Str("sem_resultado".into()));
                    p.set("_erros", erros);
                    let mut pedido2 = pedido.clone();
                    pedido2.set("payload", p);
                    return formatar_local37_sem_itens(&pedido2, s,
                        &cat, &cidade, &cidade_nome);
                }
            }
        }
        if payload.get("_erros").is_none() && coords_prep.is_some() {
            let (lat, lon) = coords_prep.unwrap();
            s.precisa = pedidos_overpass(&cat, lat, lon);
            s.preparacao.set("latlon",
                J::Arr(vec![J::Num(lat), J::Num(lon)]));
            return s;
        }
    }
    let latlon = latlon_payload.or(coords_prep).or_else(||
        prep.get("latlon").and_then(|v| v.as_arr())
            .and_then(|a| Some((a.first()?.num()?, a.get(1)?.num()?))));
    let mut itens: Vec<J> = Vec::new();
    // itens do executor (codespace/web): nome+url obrigatórios;
    // distância do geo da página ou do Nominatim cru (geo_resultados)
    let geo_resultados = payload.get("geo_resultados")
        .cloned().unwrap_or(J::Null);
    let mut precisa_geo: Vec<J> = Vec::new();
    if let Some(arr) = payload.get("itens37").and_then(|v| v.as_arr()) {
        for x in arr {
            let nome = txt(x.get("nome"));
            let url = txt(x.get("url"));
            if nome.is_empty() || !url.starts_with("http") { continue; }
            let mut dist = x.get("dist_km").and_then(|v| v.num());
            if dist.is_none() {
                if let (Some((lat, lon)), Some(la), Some(lo)) = (latlon,
                        x.get("lat").and_then(|v| v.num()),
                        x.get("lon").and_then(|v| v.num())) {
                    let d = arredonda1(haversine_km(lat, lon, la, lo));
                    if d <= 25.0 { dist = Some(d); }
                }
            }
            if dist.is_none() {
                if let Some((lat, lon)) = latlon {
                    if let Some(g) = geo_resultados.get(&nome) {
                        let g = payload_json(Some(g));
                        if let Some(primeiro) = g.as_arr()
                            .and_then(|a| a.first()) {
                            let la = primeiro.get("lat")
                                .and_then(|v| v.num());
                            let lo = primeiro.get("lon")
                                .and_then(|v| v.num());
                            if let (Some(la), Some(lo)) = (la, lo) {
                                let d = arredonda1(
                                    haversine_km(lat, lon, la, lo));
                                if d <= 25.0 { dist = Some(d); }
                            }
                        }
                    } else if !payload.get("geo_pedido")
                        .map(|v| v.verdade()).unwrap_or(false) {
                        // Rust pede o Nominatim cru; Python só busca
                        let endereco = txt(x.get("endereco"));
                        let consulta = if !endereco.is_empty() {
                            format!("{} {}", endereco,
                                    cidade.as_deref().unwrap_or(""))
                        } else {
                            format!("{} {}", nome,
                                    cidade.as_deref().unwrap_or(""))
                        };
                        precisa_geo.push(pedido_io(
                            &format!("geo:{}", nome), format!(
                            "https://nominatim.openstreetmap.org/search\
                             ?format=jsonv2&limit=1&q={}",
                            url_encode(consulta.trim())), "GET", ""));
                    }
                }
            }
            itens.push(item_local(
                nome.chars().take(120).collect(), dist,
                x.get("telefone").and_then(|v| v.as_str())
                    .filter(|t| !t.is_empty()).map(|t| t.to_string()),
                x.get("endereco").and_then(|v| v.as_str())
                    .filter(|t| !t.is_empty()).map(|t| t.to_string()),
                x.get("horario").and_then(|v| v.as_str())
                    .filter(|t| !t.is_empty()).map(|t| t.to_string()),
                url));
        }
    }
    if !precisa_geo.is_empty() {
        s.precisa = precisa_geo;
        return s;
    }
    // elements Overpass crus (texto HTTPS parseado aqui)
    let mut fonte_payload = txt(payload.get("_fonte"));
    for chave in ["overpass_kumi", "overpass_z", "overpass", "overpass_lz4"] {
        if payload.get("elements").is_some() { break; }
        if let Some(bruto) = payload.get(chave) {
            let d = payload_json(Some(bruto));
            if d.get("elements").is_some() {
                fonte_payload = chave.to_string();
                let mut p = payload.clone();
                p.set("elements",
                    d.get("elements").cloned().unwrap_or(J::Null));
                let mut pedido2 = pedido.clone();
                pedido2.set("payload", p);
                pedido2.set("_fonte_forcada", J::Str(fonte_payload));
                return formatar_local37(&pedido2);
            }
        }
    }
    if let Some(forcada) = pedido.get("_fonte_forcada") {
        fonte_payload = txt(Some(forcada));
    }
    if let Some(elements) = payload.get("elements")
        .and_then(|v| v.as_arr()) {
        for el in elements {
            let tags = el.get("tags").cloned().unwrap_or(J::Null);
            let nome = txt(tags.get("name")).trim().to_string();
            if nome.is_empty() { continue; }
            let centro = el.get("center").cloned().unwrap_or_else(|| el.clone());
            let (la, lo) = match (centro.get("lat").and_then(|v| v.num()),
                                  centro.get("lon").and_then(|v| v.num())) {
                (Some(a), Some(b)) => (a, b),
                _ => continue,
            };
            let dist = latlon.map(|(lat, lon)|
                arredonda1(haversine_km(lat, lon, la, lo)));
            let tel = {
                let t = txt(tags.get("phone"));
                let t = if t.is_empty() {
                    txt(tags.get("contact:phone")) } else { t };
                t.trim().to_string()
            };
            let rua = [txt(tags.get("addr:street")),
                       txt(tags.get("addr:housenumber")),
                       txt(tags.get("addr:suburb"))]
                .iter().filter(|x| !x.is_empty())
                .cloned().collect::<Vec<_>>().join(" ");
            let horario = txt(tags.get("opening_hours"));
            itens.push(item_local(nome, dist,
                if tel.is_empty() { None } else { Some(tel) },
                if rua.is_empty() { None } else { Some(rua) },
                if horario.is_empty() { None } else { Some(horario) },
                format!("https://www.openstreetmap.org/{}/{}",
                    txt(el.get("type")), txt(el.get("id")))));
        }
    }
    // correcao2: reserva web local (resultados crus Tavily/Exa/
    // busca livre entregues pelo Python IO); Rust filtra cidade+
    // categoria, extrai telefone do trecho e formata. OSM em
    // Ipatinga tem 0 locksmith e codespace pendente = sem fonte.
    if itens.is_empty() {
        if let Some(arr) = payload.get("resultados_web")
            .and_then(|v| v.as_arr()) {
            let cidade_n = norm(cidade.as_deref().unwrap_or(""));
            let mut vistos_web: Vec<String> = Vec::new();
            for r in arr {
                let titulo = txt(r.get("titulo"));
                let trecho = txt(r.get("trecho"));
                let url = txt(r.get("url"));
                let alvo = norm(&format!("{} {} {}", titulo, trecho, url));
                if !url.starts_with("http")
                    || !alvo.contains(&cat)
                    || (!cidade_n.is_empty()
                        && !alvo.contains(&cidade_n)) { continue; }
                if tem(&alvo, &["mercado livre", "lista.mercadolivre",
                                "chaveiro de bolsa", "acessorio"])
                    || vistos_web.contains(&url) {
                    continue;
                }
                vistos_web.push(url.clone());
                let tel = telefone_de(&format!("{} {}", titulo, trecho));
                itens.push(item_local(
                    limpa_tags(&titulo).chars().take(120).collect(),
                    None, tel, None,
                    if alvo.contains("24 horas") || alvo.contains("24h") {
                        Some("24 horas".into())
                    } else { None },
                    url));
                if itens.len() >= 5 { break; }
            }
            if !itens.is_empty() {
                fonte_payload = "reserva_web_local".into();
            }
        }
    }
    itens.sort_by(|a, b| {
        let da = a.get("dist_km").and_then(|v| v.num());
        let db = b.get("dist_km").and_then(|v| v.num());
        (da.is_none(), da.unwrap_or(999.0))
            .partial_cmp(&(db.is_none(), db.unwrap_or(999.0)))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    itens.truncate(5);
    if itens.is_empty() {
        return formatar_local37_sem_itens(pedido, s, &cat, &cidade,
                                          &cidade_nome);
    }
    let fonte = if fonte_payload.is_empty() {
        "OpenStreetMap/Overpass".to_string()
    } else { fonte_payload };
    let linhas: Vec<String> = itens.iter().map(|i| {
        let mut partes = vec![txt(i.get("nome"))];
        if let Some(d) = i.get("dist_km").and_then(|v| v.num()) {
            partes.push(format!("{:.1} km", d));
        }
        if let Some(t) = i.get("telefone").and_then(|v| v.as_str()) {
            partes.push(format!("tel {}", t));
        }
        if let Some(e) = i.get("endereco").and_then(|v| v.as_str()) {
            partes.push(e.to_string());
        }
        if let Some(h) = i.get("horario").and_then(|v| v.as_str()) {
            partes.push(format!("horario {}", h));
        }
        format!("- {}\n  {}", partes.join(" | "), txt(i.get("url")))
    }).collect();
    let cat_cap = {
        let mut c = cat.chars();
        match c.next() {
            Some(p) => p.to_uppercase().collect::<String>() + c.as_str(),
            None => cat.clone(),
        }
    };
    let resp = format!(
        "{} em {}, Danilo (mais perto primeiro, telefone/horario so \
         quando a fonte tem):\n{}{}",
        cat_cap, cidade_nome, linhas.join("\n"),
        if fonte == "reserva_web_computador"
            || fonte == "reserva_web_local" {
            "\nFonte reserva (nao oficial): busca web, dados da \
             pagina do negocio."
        } else { "\nFonte: OpenStreetMap/Overpass." });
    s.resposta = Some(resp.clone());
    let mut info = J::obj_vazio();
    info.set("categoria", J::Str(cat.clone()));
    info.set("cidade", cidade.clone().map(J::Str).unwrap_or(J::Null));
    info.set("itens", J::Arr(itens.clone()));
    info.set("fonte", J::Str(fonte.clone()));
    let mut dados = J::obj_vazio();
    dados.set("local37", info.clone());
    s.dados = dados;
    let mut cache = J::obj_vazio();
    cache.set("resposta", J::Str(resp));
    cache.set("info", info);
    s.cache_novo = cache;
    let mut diag = J::obj_vazio();
    diag.set("erros", payload.get("_erros").cloned()
        .unwrap_or(J::obj_vazio()));
    diag.set("fonte", J::Str(fonte));
    diag.set("n", J::Num(itens.len() as f64));
    diag.set("categoria", J::Str(cat));
    diag.set("cidade", cidade.map(J::Str).unwrap_or(J::Null));
    diag.set("etapas", J::Str("osm".into()));
    s.diag = diag;
    s
}
fn formatar_local37_sem_itens(pedido: &J, mut s: Saida, cat: &str,
                              cidade: &Option<String>,
                              cidade_nome: &str) -> Saida {
    let payload = pedido.get("payload").cloned().unwrap_or(J::Null);
    // cache bom recente rotulado; diag de sucesso anterior não é
    // sobrescrito (Python só grava diag quando Rust manda diag)
    if let Some((idade, resp, inf)) = cache_util(pedido) {
        s.resposta = Some(format!(
            "{} (cache de {}s, fonte nao respondeu agora)", resp, idade));
        let mut info = inf;
        info.set("cache_idade_s", J::Num(idade as f64));
        let mut dados = J::obj_vazio();
        dados.set("local37", info);
        s.dados = dados;
        return s;
    }
    s.resposta = Some(format!(
        "Nao confirmei {} em {} agora, Danilo: a fonte nao respondeu \
         ou nao tem cadastro ali, e nao vou inventar nome nem \
         telefone. Quer que eu tente de novo?", cat, cidade_nome));
    s.acao = "local37_sem_fonte".into();
    let mut info = J::obj_vazio();
    info.set("categoria", J::Str(cat.into()));
    info.set("cidade", cidade.clone().map(J::Str).unwrap_or(J::Null));
    info.set("erros", payload.get("_erros").cloned()
        .unwrap_or(J::obj_vazio()));
    let mut dados = J::obj_vazio();
    dados.set("local37", info);
    s.dados = dados;
    let mut diag = J::obj_vazio();
    diag.set("erros", payload.get("_erros").cloned()
        .unwrap_or(J::obj_vazio()));
    diag.set("fonte", payload.get("_fonte").cloned().unwrap_or(J::Null));
    diag.set("n", J::Num(0.0));
    diag.set("categoria", J::Str(cat.into()));
    diag.set("cidade", cidade.clone().map(J::Str).unwrap_or(J::Null));
    s.diag = diag;
    s
}
fn pedidos_overpass(cat: &str, lat: f64, lon: f64) -> Vec<J> {
    let filtro = if cat == "chaveiro" {
        format!("node[\"amenity\"=\"locksmith\"](around:20000,{0},{1});\
                 way[\"amenity\"=\"locksmith\"](around:20000,{0},{1});\
                 node[\"shop\"=\"locksmith\"](around:20000,{0},{1});\
                 way[\"shop\"=\"locksmith\"](around:20000,{0},{1});",
                lat, lon)
    } else {
        format!("node[\"name\"~\"guincho|reboque\",i](around:30000,{0},{1});\
                 way[\"name\"~\"guincho|reboque\",i](around:30000,{0},{1});\
                 node[\"shop\"=\"car_repair\"]\
                 [\"service:vehicle:tow_truck\"=\"yes\"]\
                 (around:30000,{0},{1});", lat, lon)
    };
    let q = format!("[out:json][timeout:10];({});out center tags 15;",
                    filtro);
    let corpo = format!("data={}", url_encode(&q));
    // correcao3: host vivo deu http_URLError no principal
    // (bloqueio de rede/cloud) e kumi elements=[]; mirrors
    // oficiais z/lz4 entram na sequencia, kumi primeiro.
    vec![
        pedido_io("overpass_kumi",
            "https://overpass.kumi.systems/api/interpreter".into(),
            "POST", &corpo),
        pedido_io("overpass_z",
            "https://z.overpass-api.de/api/interpreter".into(),
            "POST", &corpo),
        pedido_io("overpass",
            "https://overpass-api.de/api/interpreter".into(),
            "POST", &corpo),
        pedido_io("overpass_lz4",
            "https://lz4.overpass-api.de/api/interpreter".into(),
            "POST", &corpo),
    ]
}

// ---------- bloco38 notícia: RSS cru parseado e formatado aqui ----------
fn tema_noticia38(texto: &str) -> String {
    let n = norm(texto);
    for tema in ["bitcoin", "cripto", "economia", "futebol", "ipatinga",
                 "minas gerais", "brasil", "mundo", "tecnologia",
                 "politica", "dolar"] {
        if palavra(&n, tema) { return tema.into(); }
    }
    for marca in ["noticia de ", "noticias de ", "noticia do ",
                  "noticias do ", "noticia da ", "noticias da ",
                  "noticia sobre ", "noticias sobre ",
                  "manchete de ", "manchetes de ", "novidade de ",
                  "novidades de "] {
        if let Some(pos) = n.find(marca) {
            let resto = &n[pos + marca.len()..];
            let mut tema = resto.trim_end_matches(['?', '.']).trim()
                .to_string();
            for corte in [" hoje", " agora", " por favor", " pra mim",
                          " para mim"] {
                if let Some(p) = tema.find(corte) { tema.truncate(p); }
            }
            let tema = tema.trim().to_string();
            if !tema.is_empty() && tema != "hoje" && tema != "agora" {
                return tema.chars().take(40).collect();
            }
        }
    }
    "brasil".into()
}
fn eh_noticia38(texto: &str) -> bool {
    let n = norm(texto);
    if alguma_palavra(&n, &["significa", "historia", "curso",
        "fotossintese", "saldo", "posicao", "trade", "clima"])
        || tem(&n, &["como fazer", "vai chover", "cotacao do dolar",
                    "grama do ouro"]) {
        return false;
    }
    alguma_palavra(&n, &["noticia", "noticias", "manchete",
        "manchetes", "novidade", "novidades"])
        || tem(&n, &["o que ta pegando", "o que esta pegando",
                     "o que ta rolando", "o que rolou",
                     "o que aconteceu", "me atualiza",
                     "alguma novidade"])
}
fn html_unescape(s: &str) -> String {
    let mut out = s.to_string();
    for (a, b) in [("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                   ("&quot;", "\""), ("&#39;", "'"), ("&apos;", "'"),
                   ("&nbsp;", " ")] {
        out = out.replace(a, b);
    }
    // entidades numéricas &#123; / &#x1F600;
    loop {
        let ini = match out.find("&#") { Some(p) => p, None => break };
        let fim = match out[ini..].find(';') {
            Some(p) => ini + p, None => break,
        };
        let corpo = &out[ini + 2..fim];
        let cp = if let Some(hex) = corpo.strip_prefix('x')
            .or_else(|| corpo.strip_prefix('X')) {
            u32::from_str_radix(hex, 16).ok()
        } else { corpo.parse::<u32>().ok() };
        match cp.and_then(char::from_u32) {
            Some(c) => {
                out = format!("{}{}{}", &out[..ini], c, &out[fim + 1..]);
            }
            None => break,
        }
    }
    out
}
fn sem_tags(s: &str) -> String {
    let mut out = String::new();
    let mut dentro = false;
    for c in s.chars() {
        match c {
            '<' => dentro = true,
            '>' => dentro = false,
            _ if !dentro => out.push(c),
            _ => {}
        }
    }
    colapsa(&html_unescape(&out))
}
fn tag_rss(item: &str, tag: &str) -> String {
    let abre = format!("<{}", tag);
    let pos = match item.find(&abre) { Some(p) => p, None => return String::new() };
    let resto = &item[pos..];
    let ini = match resto.find('>') { Some(p) => p + 1, None => return String::new() };
    let fecha = format!("</{}>", tag);
    let fim = match resto[ini..].find(&fecha) {
        Some(p) => ini + p, None => return String::new(),
    };
    let bruto = resto[ini..fim].trim();
    let bruto = bruto.strip_prefix("<![CDATA[")
        .and_then(|s| s.strip_suffix("]]>")).unwrap_or(bruto);
    bruto.trim().to_string()
}
// pubDate RFC-822 -> epoch (segundos UTC)
fn pubdate_epoch(s: &str) -> Option<i64> {
    let meses = ["jan", "feb", "mar", "apr", "may", "jun", "jul",
                 "aug", "sep", "oct", "nov", "dec"];
    let partes: Vec<&str> = s.split_whitespace().collect();
    // [Tue,] 02 Jan 2027 11:34:00 GMT / -0300
    let mut i = 0;
    if partes.first().map(|p| p.ends_with(',')).unwrap_or(false) { i = 1; }
    if partes.len() < i + 5 { return None; }
    let dia: i64 = partes[i].parse().ok()?;
    let mes = meses.iter().position(|m|
        partes[i + 1].to_lowercase().starts_with(m))? as i64 + 1;
    let ano: i64 = partes[i + 2].parse().ok()?;
    let hora: Vec<&str> = partes[i + 3].split(':').collect();
    if hora.len() < 2 { return None; }
    let (hh, mm, ss): (i64, i64, i64) = (hora[0].parse().ok()?,
        hora[1].parse().ok()?,
        hora.get(2).and_then(|v| v.parse().ok()).unwrap_or(0));
    let fuso = partes[i + 4];
    let offset: i64 = if fuso == "GMT" || fuso == "UTC" || fuso == "Z" {
        0
    } else if fuso.len() == 5 {
        let sinal = if fuso.starts_with('-') { -1 } else { 1 };
        let fh: i64 = fuso[1..3].parse().ok()?;
        let fm: i64 = fuso[3..5].parse().ok()?;
        sinal * (fh * 3600 + fm * 60)
    } else { 0 };
    Some(dias_civil(ano, mes, dia) * 86400 + hh * 3600 + mm * 60 + ss
         - offset)
}
fn itens_rss38(rss: &str) -> Vec<J> {
    let mut itens = Vec::new();
    let mut resto = rss;
    while let Some(ini) = resto.find("<item") {
        resto = &resto[ini..];
        let fim = match resto.find("</item>") {
            Some(p) => p + "</item>".len(), None => break,
        };
        let item = &resto[..fim];
        resto = &resto[fim..];
        let fonte = sem_tags(&tag_rss(item, "source"));
        let mut titulo = sem_tags(&tag_rss(item, "title"));
        if !fonte.is_empty() {
            let sufixo = format!(" - {}", fonte);
            if titulo.ends_with(&sufixo) {
                titulo = titulo[..titulo.len() - sufixo.len()]
                    .trim().to_string();
            }
        }
        let link = html_unescape(&tag_rss(item, "link")).trim().to_string();
        if titulo.is_empty() || !link.starts_with("http") { continue; }
        let mut it = J::obj_vazio();
        it.set("titulo", J::Str(titulo));
        it.set("url", J::Str(link.clone()));
        it.set("fonte", J::Str(if fonte.is_empty() {
            "news.google.com".into() } else { fonte }));
        it.set("quando_epoch", pubdate_epoch(&tag_rss(item, "pubDate"))
            .map(|e| J::Num(e as f64)).unwrap_or(J::Null));
        let guid = tag_rss(item, "guid");
        it.set("guid", J::Str(if guid.is_empty() { link } else { guid }));
        itens.push(it);
    }
    itens
}
fn formatar_noticia38(pedido: &J) -> Saida {
    let texto = txt(pedido.get("texto"));
    let tema = tema_noticia38(&texto);
    let mut s = Saida::nova("noticia38", &tema);
    s.fonte_resposta = "google_news_rss".into();
    let payload = pedido.get("payload").cloned().unwrap_or(J::Null);
    let mut erros = payload.get("_erros").cloned()
        .unwrap_or(J::obj_vazio());
    // itens: RSS cru (when:1d/7d), lista fixture ou {itens:[...]}
    let mut itens: Vec<J> = Vec::new();
    let mut rss_vazio = false;
    for chave in ["rss_when1d", "rss_when7d"] {
        if let Some(rss) = payload.get(chave).and_then(|v| v.as_str()) {
            itens = itens_rss38(rss);
            if !itens.is_empty() { break; }
            rss_vazio = true;
        }
    }
    if itens.is_empty() && !rss_vazio {
        let lista = payload.as_arr().cloned()
            .or_else(|| payload.get("itens")
                .and_then(|v| v.as_arr()).cloned())
            .unwrap_or_default();
        for it in lista {
            let mut item = it.clone();
            // fixture pode trazer quando_epoch ou quando_iso
            if item.get("quando_epoch").is_none() {
                if let Some(iso) = item.get("quando_iso")
                    .and_then(|v| v.as_str()) {
                    // 2027-01-02T11:34:00+00:00
                    let epoch = (|| {
                        let (data, hora) = iso.split_once('T')?;
                        let p: Vec<&str> = data.split('-').collect();
                        let h: Vec<&str> = hora.split(':').collect();
                        if p.len() != 3 || h.len() < 2 { return None; }
                        Some(dias_civil(p[0].parse().ok()?,
                                p[1].parse().ok()?, p[2].parse().ok()?)
                            * 86400 + h[0].parse::<i64>().ok()? * 3600
                            + h[1].parse::<i64>().ok()? * 60)
                    })();
                    item.set("quando_epoch",
                        epoch.map(|e| J::Num(e as f64)).unwrap_or(J::Null));
                }
            }
            itens.push(item);
        }
    }
    if itens.is_empty() && rss_vazio
        && payload.get("rss_when7d").is_none()
        && payload.get("_sem_retry").is_none() {
        // when:1d vazio -> Rust pede when:7d (Python só busca cru)
        s.precisa.push(pedido_io("rss_when7d", format!(
            "https://news.google.com/rss/search?q={}&hl=pt-BR&gl=BR\
             &ceid=BR:pt-419",
            url_encode(&format!("{} when:7d", tema))), "GET", ""));
        return s;
    }
    let mut vistos: Vec<String> = Vec::new();
    let mut limpos: Vec<J> = Vec::new();
    for it in &itens {
        let titulo = txt(it.get("titulo"));
        let url = txt(it.get("url"));
        let chave = format!("{}|{}", norm(&titulo), url);
        if vistos.contains(&chave) || titulo.is_empty()
            || !url.starts_with("http") { continue; }
        if norm(&titulo).contains("previsao do tempo") { continue; }
        vistos.push(chave);
        limpos.push(it.clone());
    }
    limpos.sort_by(|a, b| {
        let qa = a.get("quando_epoch").and_then(|v| v.num());
        let qb = b.get("quando_epoch").and_then(|v| v.num());
        (qb.is_some(), qb.unwrap_or(0.0))
            .partial_cmp(&(qa.is_some(), qa.unwrap_or(0.0)))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    limpos.truncate(3);
    if !limpos.is_empty() {
        let linhas: Vec<String> = limpos.iter().map(|it| {
            let data = match it.get("quando_epoch")
                .and_then(|v| v.num()) {
                Some(epoch) => {
                    // America/Sao_Paulo = UTC-3 (sem horário de verão)
                    let local = epoch as i64 - 3 * 3600;
                    let (y, m, d) = civil_dias(local.div_euclid(86400));
                    let _ = y;
                    let resto = local.rem_euclid(86400);
                    format!("{:02}/{:02} {:02}:{:02} America/Sao_Paulo",
                            d, m, resto / 3600, (resto % 3600) / 60)
                }
                None => "data nao informada pela fonte".to_string(),
            };
            let fonte = {
                let f = txt(it.get("fonte"));
                if f.is_empty() { "fonte nao informada".to_string() }
                else { f }
            };
            format!("- {} | {} | {} | {}", txt(it.get("titulo")),
                    fonte, data, txt(it.get("url")))
        }).collect();
        let resp = format!(
            "Manchetes sobre {}, Danilo (mais recente primeiro):\n{}\n\
             Fonte: Google News RSS (hl=pt-BR, gl=BR); data/hora de \
             cada manchete vem do pubDate do item, convertida p/ \
             America/Sao_Paulo.", tema, linhas.join("\n"));
        s.resposta = Some(resp.clone());
        let mut dados = J::obj_vazio();
        dados.set("tema", J::Str(tema.clone()));
        dados.set("n", J::Num(limpos.len() as f64));
        s.dados = dados;
        let mut cache = J::obj_vazio();
        cache.set("resposta", J::Str(resp));
        let mut inf = J::obj_vazio();
        inf.set("tema", J::Str(tema.clone()));
        inf.set("n", J::Num(limpos.len() as f64));
        cache.set("info", inf);
        s.cache_novo = cache;
        let mut diag = J::obj_vazio();
        diag.set("tema", J::Str(tema));
        diag.set("n", J::Num(limpos.len() as f64));
        diag.set("fonte", J::Str("google_news_rss".into()));
        diag.set("erros", erros);
        diag.set("etapas",
            J::Str("when1d_7d_sem_previsao_pubdate".into()));
        s.diag = diag;
        return s;
    }
    if !itens.is_empty() {
        erros.set("rss", J::Str("sem_item_com_titulo_link".into()));
    }
    if let Some((idade, resp, inf)) = cache_util(pedido) {
        s.resposta = Some(format!(
            "{}\n(cache de {}s, fonte nao respondeu agora)", resp, idade));
        s.acao = "noticia38_cache".into();
        s.fonte_resposta = "cache_noticia38".into();
        let mut dados = J::obj_vazio();
        dados.set("tema", J::Str(tema.clone()));
        dados.set("cache_idade_s", J::Num(idade as f64));
        s.dados = dados;
        let mut diag = J::obj_vazio();
        diag.set("tema", J::Str(tema));
        diag.set("n", inf.get("n").cloned().unwrap_or(J::Num(0.0)));
        diag.set("fonte", J::Str("cache_noticia38".into()));
        diag.set("erros", erros);
        diag.set("etapas", J::Str(format!("cache_{}s", idade)));
        s.diag = diag;
        return s;
    }
    s.resposta = Some(format!(
        "Nao confirmei manchete sobre {} agora, Danilo: a fonte nao \
         respondeu ou veio sem titulo/link/data aproveitavel, e nao \
         vou inventar noticia. Quer que eu tente de novo daqui a \
         pouco?", tema));
    s.acao = "noticia38_sem_fonte".into();
    let mut dados = J::obj_vazio();
    dados.set("tema", J::Str(tema.clone()));
    dados.set("erros", erros.clone());
    s.dados = dados;
    let mut diag = J::obj_vazio();
    diag.set("tema", J::Str(tema));
    diag.set("n", J::Num(0.0));
    diag.set("fonte", J::Null);
    diag.set("erros", erros);
    diag.set("etapas", J::Str("sem_item".into()));
    s.diag = diag;
    s
}

// ---------- preparação: pedidos HTTPS crus p/ o Python buscar ----------
pub fn preparar_rede(pedido: &J) -> String {
    let dono = txt(pedido.get("dono"));
    let texto = txt(pedido.get("texto"));
    let mut s = Saida::nova(match dono.as_str() {
        "clima33" => "clima33", "cotacao36" => "cotacao36",
        "local37" => "local37", "noticia38" => "noticia38",
        _ => "anuncio31",
    }, &txt(pedido.get("tipo")));
    match dono.as_str() {
        "clima33" => {
            match clima_preparacao(pedido) {
                Some(prep) => {
                    let cidade = txt(prep.get("cidade"));
                    s.tipo = txt(prep.get("rotulo"));
                    s.preparacao = prep;
                    s.precisa.push(pedido_io("geo", format!(
                        "https://geocoding-api.open-meteo.com/v1/search\
                         ?name={}&count=1&language=pt&format=json",
                        url_encode(&cidade)), "GET", ""));
                }
                None => s.extra.push(("quer".into(), J::Bool(false))),
            }
        }
        "cotacao36" => {
            let (quer_dolar, quer_ouro) = cotacao_quer(&texto);
            if !quer_dolar && !quer_ouro {
                s.extra.push(("quer".into(), J::Bool(false)));
            } else {
                s.tipo = if quer_dolar && quer_ouro { "dolar_ouro".into() }
                    else if quer_dolar { "dolar".into() }
                    else { "ouro".into() };
                let (y, m, d) = agora_partes(pedido)
                    .unwrap_or((2027, 1, 2));
                let (iy, im, id) = civil_dias(dias_civil(y, m, d) - 7);
                s.precisa.push(pedido_io("bcb", format!(
                    "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao\
                     /v1/odata/CotacaoDolarPeriodo(dataInicial=\
                     @dataInicial,dataFinalCotacao=@dataFinalCotacao)\
                     ?@dataInicial='{:02}-{:02}-{:04}'&@dataFinalCotacao=\
                     '{:02}-{:02}-{:04}'&$top=10&$orderby=\
                     dataHoraCotacao%20desc&$format=json",
                    im, id, iy, m, d, y), "GET", ""));
                if quer_ouro {
                    s.precisa.push(pedido_io("goldbrl",
                        "https://api.gold-api.com/price/XAU/BRL".into(),
                        "GET", ""));
                    s.precisa.push(pedido_io("awesome",
                        "https://economia.awesomeapi.com.br/json/last/\
                         XAU-BRL,XAU-USD,USD-BRL".into(), "GET", ""));
                    s.precisa.push(pedido_io("gold",
                        "https://api.gold-api.com/price/XAU".into(),
                        "GET", ""));
                    s.precisa.push(pedido_io("erapi",
                        "https://open.er-api.com/v6/latest/USD".into(),
                        "GET", ""));
                } else {
                    s.precisa.push(pedido_io("awesome",
                        "https://economia.awesomeapi.com.br/json/last/\
                         USD-BRL".into(), "GET", ""));
                }
            }
        }
        "local37" => {
            match local_preparacao(pedido) {
                Some(prep) => {
                    s.tipo = txt(prep.get("categoria"));
                    let precisa_loc = prep.get("precisa_localizacao")
                        .map(|v| v.verdade()).unwrap_or(false);
                    s.preparacao = prep.clone();
                    if precisa_loc {
                        // resposta de pedir localização já formatada
                        let mut pedido2 = pedido.clone();
                        pedido2.set("payload", J::obj_vazio());
                        return formatar_local37(&pedido2).json();
                    }
                    if let Some(coords) = prep.get("coords")
                        .and_then(|v| v.as_arr()) {
                        let lat = coords.first()
                            .and_then(|v| v.num()).unwrap_or(0.0);
                        let lon = coords.get(1)
                            .and_then(|v| v.num()).unwrap_or(0.0);
                        s.precisa = pedidos_overpass(&s.tipo, lat, lon);
                        s.preparacao.set("latlon", J::Arr(
                            vec![J::Num(lat), J::Num(lon)]));
                    } else {
                        let cidade = txt(prep.get("cidade"));
                        s.precisa.push(pedido_io("geo", format!(
                            "https://geocoding-api.open-meteo.com/v1/\
                             search?name={}&count=1&language=pt&format=json",
                            url_encode(&cidade)), "GET", ""));
                    }
                }
                None => s.extra.push(("quer".into(), J::Bool(false))),
            }
        }
        "noticia38" => {
            if !eh_noticia38(&texto) {
                s.extra.push(("quer".into(), J::Bool(false)));
            } else {
                let tema = tema_noticia38(&texto);
                s.tipo = tema.clone();
                s.precisa.push(pedido_io("rss_when1d", format!(
                    "https://news.google.com/rss/search?q={}&hl=pt-BR\
                     &gl=BR&ceid=BR:pt-419",
                    url_encode(&format!("{} when:1d", tema))),
                    "GET", ""));
            }
        }
        "anuncio31" => {
            // correcao2: local PRIMEIRO (KaBuM JSON-LD responde
            // em ~2s); job codespace 25s antes do local estourava
            // o orcamento e so sobrava link de busca (falhou 2x).
            // Job so se local trouxer <2, espera curta 15s.
            let n = norm(&texto);
            s.tipo = if tem(&n, &["aluguel", "alugar", "imovel",
                    "betania", "bethania", "vagalume"]) {
                "aluguel".into() } else { "loja".into() };
            let mut prep = J::obj_vazio();
            prep.set("plano", J::Str(
                "local_primeiro_job_se_sem_anuncio".into()));
            prep.set("espera_job_s", J::Num(15.0));
            prep.set("local_se_sem_anuncio", J::Bool(true));
            prep.set("parada_cedo_anuncios", J::Num(2.0));
            s.preparacao = prep;
        }
        _ => {
            s.extra.push(("quer".into(), J::Bool(false)));
        }
    }
    if !s.extra.iter().any(|(k, _)| k == "quer") {
        s.extra.push(("quer".into(), J::Bool(true)));
    }
    s.json()
}
pub fn formatar_rede(pedido: &J) -> String {
    let dono = txt(pedido.get("dono"));
    // preparação vinda da rodada anterior (cidade/latlon) entra no
    // contexto p/ a formatação não recalcular diferente
    let s = match dono.as_str() {
        "anuncio31" => formatar_anuncio31(pedido),
        "clima33" => formatar_clima33(pedido),
        "cotacao36" => formatar_cotacao36(pedido),
        "local37" => formatar_local37(pedido),
        "noticia38" => formatar_noticia38(pedido),
        _ => Saida::nova("anuncio31", ""),
    };
    let _ = esc; // esc usado via serializar
    s.json()
}

#[cfg(test)]
mod tests {
    use super::*;
    fn pedido(dono: &str, texto: &str, payload: &str) -> J {
        parse(&format!(
            "{{\"op\":\"formatar_rede\",\"dono\":\"{}\",\"texto\":\"{}\",\
              \"agora\":\"2027-01-02T06:00:00\",\"payload\":{}}}",
            dono, texto, payload)).unwrap()
    }
    #[test] fn anuncio_itens_e_nome_limpo() {
        let r = formatar_rede(&pedido("anuncio31",
            "melhor preco roteador wifi 6",
            "{\"resultados\":[\
              {\"titulo\":\"R$ 161,50 Roteador Wi-Fi 6 AX3000 R$ 209,00\",\
               \"url\":\"https://www.kabum.com.br/produto/123/roteador\",\
               \"trecho\":\"por R$ 161 , 50 a vista\",\"fonte\":\"kabum.com.br\"},\
              {\"titulo\":\"Noticia roteador\",\"url\":\"https://g1.globo.com/x\",\
               \"trecho\":\"R$ 99,00\"}]}"));
        assert!(r.contains("\"fonte\":\"rust\""), "{}", r);
        assert!(r.contains("Roteador Wi-Fi 6 AX3000"), "{}", r);
        assert!(r.contains("R$ 161,50"), "{}", r);
        assert!(!r.contains("Noticia roteador |"), "{}", r);
        assert_eq!(nome_anuncio31("R$ 10,00", 
            "https://www.amazon.com.br/Roteador-Wi-Fi-6/dp/B123"),
            "Roteador Wi-Fi 6");
        assert_eq!(preco_completo31("em 10x de R$ 20,00 ou R$ 189,90"),
            Some((189.90, "R$ 189,90".into())));
        assert!(link_direto31(
            "https://www.chavesnamao.com.br/imovel/casa-ipatinga/id-123"));
        assert!(!link_direto31("https://www.kabum.com.br/busca?q=x"));
    }
    #[test] fn anuncio_preco_no_titulo_e_plano() {
        let r = formatar_rede(&pedido("anuncio31",
            "melhor preco roteador wifi 6",
            "{\"resultados\":[{\"titulo\":\"Roteador Mercusys MR70X R$ 161,50\",\
               \"url\":\"https://www.amazon.com.br/Roteador-Mercusys-MR70X/dp/B0DRY2X7Z2\",\
               \"trecho\":\"wifi 6 dual band\",\"fonte\":\"amazon.com.br\"}]}"));
        assert!(r.contains("R$ 161,50"), "{}", r);
        assert!(r.contains("amazon.com.br/Roteador"), "{}", r);
        let p = parse("{\"op\":\"preparar_rede\",\"dono\":\"anuncio31\",\
            \"texto\":\"melhor preco roteador wifi 6\"}").unwrap();
        let r = preparar_rede(&p);
        assert!(r.contains("local_primeiro_job_se_sem_anuncio"), "{}", r);
        assert!(r.contains("\"espera_job_s\":15"), "{}", r);
        assert!(r.contains("\"local_se_sem_anuncio\":true"), "{}", r);
    }

    #[test] fn extrair_pagina_jsonld_e_reserva_local() {
        let pagina = "<script type=\"application/ld+json\">[{\
            \"@type\":\"Product\",\"name\":\"Roteador Wi-Fi 6 AX3000\",\
            \"offers\":{\"@type\":\"Offer\",\"price\":444.33,\
            \"url\":\"https://www.kabum.com.br/produto/1/roteador-wifi-6\",\
            \"availability\":\"https://schema.org/InStock\"}},{\
            \"@type\":\"Product\",\"name\":\"Roteador Wi-Fi 6 2 Pack\",\
            \"offers\":{\"price\":888.78,\
            \"url\":\"https://www.kabum.com.br/produto/2/roteador-wifi-6-2-pack\"}}]</script>";
        let itens = extrair_pagina31(pagina,
            "https://www.kabum.com.br/busca/roteador-wifi-6",
            "melhor_preco", "roteador wifi 6");
        assert_eq!(itens.len(), 1, "{:?}", itens.len());
        assert!(txt(itens[0].get("trecho")).contains("R$ 444,33"));
        let pay = "{\"resultados_web\":[{\"titulo\":\"Chaveiro Ipatinga 24 horas\",\
            \"url\":\"https://chaveiroipatinga24h.com.br/\",\
            \"trecho\":\"chaveiro em Ipatinga tel (31) 98339-9889\"},{\
            \"titulo\":\"Chaveiro Avenida Itatiba\",\
            \"url\":\"https://exemplo.com/\",\"trecho\":\"chaveiro Itatiba\"}]}";
        let r = formatar_rede(&pedido("local37",
            "chaveiro 24 horas em Ipatinga", pay));
        assert!(r.contains("98339-9889"), "{}", r);
        assert!(!r.contains("Itatiba"), "{}", r);
        assert!(r.contains("reserva_web_local"), "{}", r);
    }
    #[test] fn correcao3_preco_json_embutido_e_mirrors() {
        // variante host: sem JSON-LD/R$, preco numerico em JSON
        // embutido perto do link /produto/ (dados tipo host vivo)
        let pagina = "<html><body><script id=\"__NEXT_DATA__\">\
            {\"props\":{\"items\":[{\"name\":\"Roteador Wi-Fi 6 AX3000\",\
            \"url\":\"/produto/522723/roteador-wifi-6-ax3000\",\
            \"price\":234.09}]}}</script>\
            <a href=\"/produto/522723/roteador-wifi-6-ax3000\">\
            Roteador Wi-Fi 6 AX3000</a></body></html>";
        let itens = extrair_pagina31(pagina,
            "https://www.kabum.com.br/busca/roteador-wifi-6",
            "melhor_preco", "roteador wifi 6");
        assert_eq!(itens.len(), 1, "{:?}", itens.len());
        assert!(txt(itens[0].get("trecho")).contains("R$ 234,09"));
        assert!(txt(itens[0].get("url")).contains("/produto/522723/"));
        let pedidos = pedidos_overpass("chaveiro", -19.47, -42.53);
        assert_eq!(pedidos.len(), 4);
        assert_eq!(txt(pedidos[0].get("chave")), "overpass_kumi");
        assert!(txt(pedidos[1].get("url")).contains("z.overpass-api.de"));
        assert!(txt(pedidos[3].get("url")).contains("lz4.overpass-api.de"));
    }
    #[test] fn clima_payload_fixture() {
        let r = formatar_rede(&pedido("clima33",
            "vai chover amanha em Ipatinga?",
            "{\"daily\":{\"time\":[\"2027-01-02\",\"2027-01-03\"],\
              \"temperature_2m_min\":[20,19],\
              \"temperature_2m_max\":[31,29],\
              \"precipitation_probability_max\":[10,80]},\
              \"current\":{\"temperature_2m\":24.4}}"));
        assert!(r.contains("03/01") && r.contains("80%"), "{}", r);
        assert!(!r.contains("agora faz"), "{}", r);
        assert!(r.contains("Fonte: Open-Meteo."), "{}", r);
    }
    #[test] fn cotacao_dolar_ouro_fixture() {
        let pay = "{\"bcb\":{\"value\":[{\"cotacaoCompra\":5.10,\
            \"cotacaoVenda\":5.11,\"dataHoraCotacao\":\"2027-01-01 13:04:00\",\
            \"tipoBoletim\":\"Fechamento PTAX\"}]},\
            \"awesome\":{\"XAUUSD\":{\"bid\":\"3110.34768\"},\
            \"USDBRL\":{\"bid\":\"5.00\"}},\"gold\":{}}";
        let r = formatar_rede(&pedido("cotacao36",
            "qual a cotacao do dolar hoje?", pay));
        assert!(r.contains("compra R$ 5,1000"), "{}", r);
        assert!(r.contains("venda R$ 5,1100"), "{}", r);
        let r = formatar_rede(&pedido("cotacao36",
            "quanto vale a grama do ouro?", pay));
        assert!(r.contains("R$ 500,00 a grama"), "{}", r);
        assert!(r.contains("R$ 5.000,00 em 10 gramas"), "{}", r);
        let r = formatar_rede(&pedido("cotacao36",
            "cotacao do dolar", "{}"));
        assert!(r.contains("nao vou inventar"), "{}", r);
    }
    #[test] fn local_elements_e_cache() {
        let pay = "{\"_fonte\":\"overpass\",\"_latlon\":[-19.4687,-42.5369],\
            \"elements\":[\
            {\"type\":\"node\",\"id\":222,\"lat\":-19.50,\"lon\":-42.56,\
             \"tags\":{\"name\":\"Chaveiro Longe\",\"phone\":\"+55 31 1111-1111\"}},\
            {\"type\":\"node\",\"id\":111,\"lat\":-19.47,\"lon\":-42.54,\
             \"tags\":{\"name\":\"Chaveiro Perto\",\"addr:street\":\"Av. Gerasa\",\
             \"addr:housenumber\":\"100\",\"opening_hours\":\"24/7\"}}]}";
        let r = formatar_rede(&pedido("local37",
            "chaveiro 24 horas em Ipatinga", pay));
        assert!(r.contains("Chaveiro Perto"), "{}", r);
        assert!(r.find("Chaveiro Perto") < r.find("Chaveiro Longe"),
            "{}", r);
        assert!(r.contains("openstreetmap.org/node/111"), "{}", r);
        assert!(r.contains("OpenStreetMap/Overpass"), "{}", r);
        let r = formatar_rede(&pedido("local37",
            "guincho perto de mim", "{}"));
        assert!(r.contains("local37_pedir_localizacao"), "{}", r);
    }
    #[test] fn noticia_rss_cru_e_fixture() {
        let rss = "<rss><channel>\
            <item><title>Manchete velha - Fonte A</title>\
            <link>https://exemplo.com/velha</link>\
            <source>Fonte A</source>\
            <pubDate>Fri, 01 Jan 2027 12:00:00 GMT</pubDate></item>\
            <item><title>Manchete nova - Fonte B</title>\
            <link>https://exemplo.com/nova</link>\
            <source>Fonte B</source>\
            <pubDate>Sat, 02 Jan 2027 11:34:00 GMT</pubDate></item>\
            </channel></rss>";
        let pay = format!("{{\"rss_when1d\":\"{}\"}}", esc(rss));
        let r = formatar_rede(&pedido("noticia38",
            "quais as noticias do bitcoin hoje?", &pay));
        assert!(r.contains(
            "Manchete nova | Fonte B | 02/01 08:34 America/Sao_Paulo"),
            "{}", r);
        assert!(r.find("Manchete nova") < r.find("Manchete velha"),
            "{}", r);
    }
    #[test] fn preparar_pedidos_crus() {
        let p = parse("{\"op\":\"preparar_rede\",\"dono\":\"cotacao36\",\
            \"texto\":\"qual a cotacao do dolar hoje?\",\
            \"agora\":\"2027-01-02T06:00:00\"}").unwrap();
        let r = preparar_rede(&p);
        assert!(r.contains("olinda.bcb.gov.br"), "{}", r);
        assert!(r.contains("\"quer\":true"), "{}", r);
        let p = parse("{\"op\":\"preparar_rede\",\"dono\":\"noticia38\",\
            \"texto\":\"noticias do bitcoin hoje\"}").unwrap();
        assert!(preparar_rede(&p).contains("when%3A1d"));
    }
}
