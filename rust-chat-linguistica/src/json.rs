// JSON minimo sem dependencias (binario sombra nao baixa crate):
// so o suficiente p/ pedido {op,texto,contexto} do chamador Python
// e p/ ler historico em qualquer formato que o cliente ja manda.
#[derive(Clone, Debug, PartialEq)]
pub enum J {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<J>),
    Obj(Vec<(String, J)>),
}

impl J {
    pub fn get(&self, chave: &str) -> Option<&J> {
        match self {
            J::Obj(pares) => pares.iter().rev().find(|(k, _)| k == chave).map(|(_, v)| v),
            _ => None,
        }
    }
    #[allow(dead_code)] // usado nos testes
    pub fn as_str(&self) -> Option<&str> {
        match self { J::Str(s) => Some(s), _ => None }
    }
    pub fn as_arr(&self) -> Option<&Vec<J>> {
        match self { J::Arr(a) => Some(a), _ => None }
    }
    // str(v) do Python p/ campo de texto: numero/bool viram texto,
    // objeto/lista nao viram texto de fala.
    pub fn texto(&self) -> String {
        match self {
            J::Str(s) => s.clone(),
            J::Num(n) => {
                if n.fract() == 0.0 { format!("{}", *n as i64) } else { format!("{}", n) }
            }
            J::Bool(b) => if *b { "True".into() } else { "False".into() },
            _ => String::new(),
        }
    }
}

pub fn parse(s: &str) -> Option<J> {
    let chars: Vec<char> = s.chars().collect();
    let mut i = 0usize;
    let v = valor(&chars, &mut i)?;
    espacos(&chars, &mut i);
    if i == chars.len() { Some(v) } else { None }
}

fn espacos(c: &[char], i: &mut usize) {
    while *i < c.len() && c[*i].is_whitespace() { *i += 1; }
}

fn valor(c: &[char], i: &mut usize) -> Option<J> {
    espacos(c, i);
    match *c.get(*i)? {
        '{' => {
            *i += 1;
            let mut pares = Vec::new();
            espacos(c, i);
            if c.get(*i) == Some(&'}') { *i += 1; return Some(J::Obj(pares)); }
            loop {
                espacos(c, i);
                let chave = match valor(c, i)? { J::Str(s) => s, _ => return None };
                espacos(c, i);
                if c.get(*i) != Some(&':') { return None; }
                *i += 1;
                let v = valor(c, i)?;
                pares.push((chave, v));
                espacos(c, i);
                match c.get(*i) {
                    Some(',') => { *i += 1; }
                    Some('}') => { *i += 1; return Some(J::Obj(pares)); }
                    _ => return None,
                }
            }
        }
        '[' => {
            *i += 1;
            let mut itens = Vec::new();
            espacos(c, i);
            if c.get(*i) == Some(&']') { *i += 1; return Some(J::Arr(itens)); }
            loop {
                itens.push(valor(c, i)?);
                espacos(c, i);
                match c.get(*i) {
                    Some(',') => { *i += 1; }
                    Some(']') => { *i += 1; return Some(J::Arr(itens)); }
                    _ => return None,
                }
            }
        }
        '"' => Some(J::Str(texto_json(c, i)?)),
        't' => literal(c, i, "true", J::Bool(true)),
        'f' => literal(c, i, "false", J::Bool(false)),
        'n' => literal(c, i, "null", J::Null),
        _ => {
            let ini = *i;
            while *i < c.len() && "-+0123456789.eE".contains(c[*i]) { *i += 1; }
            if ini == *i { return None; }
            let s: String = c[ini..*i].iter().collect();
            s.parse::<f64>().ok().map(J::Num)
        }
    }
}

fn literal(c: &[char], i: &mut usize, lit: &str, v: J) -> Option<J> {
    let alvo: Vec<char> = lit.chars().collect();
    if c.len() >= *i + alvo.len() && c[*i..*i + alvo.len()] == alvo[..] {
        *i += alvo.len();
        Some(v)
    } else { None }
}

fn hex4(c: &[char], i: &mut usize) -> Option<u32> {
    if *i + 4 > c.len() { return None; }
    let s: String = c[*i..*i + 4].iter().collect();
    *i += 4;
    u32::from_str_radix(&s, 16).ok()
}

fn texto_json(c: &[char], i: &mut usize) -> Option<String> {
    if c.get(*i) != Some(&'"') { return None; }
    *i += 1;
    let mut out = String::new();
    loop {
        let ch = *c.get(*i)?;
        *i += 1;
        match ch {
            '"' => return Some(out),
            '\\' => {
                let e = *c.get(*i)?;
                *i += 1;
                match e {
                    '"' => out.push('"'),
                    '\\' => out.push('\\'),
                    '/' => out.push('/'),
                    'b' => out.push('\u{0008}'),
                    'f' => out.push('\u{000c}'),
                    'n' => out.push('\n'),
                    'r' => out.push('\r'),
                    't' => out.push('\t'),
                    'u' => {
                        let mut cp = hex4(c, i)?;
                        // par surrogate \uD83D\uDE00
                        if (0xD800..0xDC00).contains(&cp)
                            && c.get(*i) == Some(&'\\') && c.get(*i + 1) == Some(&'u') {
                            *i += 2;
                            let baixo = hex4(c, i)?;
                            if (0xDC00..0xE000).contains(&baixo) {
                                cp = 0x10000 + ((cp - 0xD800) << 10) + (baixo - 0xDC00);
                            }
                        }
                        out.push(char::from_u32(cp).unwrap_or('\u{fffd}'));
                    }
                    _ => return None,
                }
            }
            _ => out.push(ch),
        }
    }
}

pub fn esc(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

pub fn lista(itens: &[String]) -> String {
    let v: Vec<String> = itens.iter().map(|i| format!("\"{}\"", esc(i))).collect();
    format!("[{}]", v.join(","))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parse_pedido_e_unicode() {
        let v = parse(r#"{"op":"estado","texto":"Ra\u00e7a Negra","contexto":{"ultimas":[{"quem":"danilo","texto":"oi"}]}}"#).unwrap();
        assert_eq!(v.get("texto").unwrap().as_str(), Some("Raça Negra"));
        assert_eq!(v.get("contexto").unwrap().get("ultimas").unwrap().as_arr().unwrap().len(), 1);
        assert!(parse("{quebrado").is_none());
        assert_eq!(esc("a\"b\nc"), "a\\\"b\\nc");
    }
}
