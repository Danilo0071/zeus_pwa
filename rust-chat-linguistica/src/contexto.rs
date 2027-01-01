// Bloco 2 Rust (Hefesto d80f4271, 01/01/2027): contexto/historico/
// lista/memoria/correcao — a parte que a troca 1 deixou no Python
// (agentes/zeus_linguistica.py: _historico, _itens_lista,
// _feitos_lista, _projeto_objetivo, resposta_*_contexto).
//
// Melhorias buscadas na internet e IMPLEMENTADAS aqui (fontes no
// README da troca 2):
// 1. Estado de dialogo TIPADO (dialogue state tracking): slots
//    projeto/objetivo/itens[status]/correcao vigente/fila/topico,
//    nao so texto solto p/ o LLM reler.
// 2. Event sourcing leve: estado = fold de eventos tipados
//    (ListaCriada, ItemAdicionado, ItemRemovido, ItemFeito,
//    CorrecaoAplicada, FilaGuardada, TvDesligada) sobre as falas;
//    replay idempotente: fala duplicada sem resposta aplicada no
//    meio nao aplica 2x (duplicata do cliente enfileirado).
// 3. Correcao como SUPERSESSAO (belief revision / ledger): valor
//    novo vence e fica vigente, antigo fica marcado supersedido —
//    nunca aprendido como certo. Corrige o Python, que em
//    "nao e terca, e quinta" respondia "fica terca" e em
//    "reuniao nao terca e quinta" nao respondia nada.
// 4. Anti-contaminacao: so fala do Danilo muta estado; resposta do
//    Zeus so vira ultima_resposta (eco "lista agora:" nao cria
//    item, TV desligada nao vira aparelho Spotify).
// 5. Anafora por recencia/saliencia: topico = fala recente do
//    Danilo; continuacao mantem a ultima resposta do Zeus.
// 6. Feito por SEGMENTO (virgula/ponto) ja era do Python: mantido
//    e tipado como status do item.
use crate::json::{esc, lista, J};
use crate::{norm, sequencia_segmentos};

#[derive(Clone, Debug, PartialEq)]
pub struct Fala {
    pub de: String, // "danilo" | "zeus"
    pub texto: String,
}

fn palavras(n: &str) -> Vec<&str> {
    n.split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect()
}
fn tem_palavra(n: &str, alvo: &str) -> bool {
    palavras(n).iter().any(|w| *w == alvo)
}
fn tem_frase(n: &str, frases: &[&str]) -> bool {
    frases.iter().any(|f| n.contains(f))
}

// ---------- historico (paridade + conteudo) ----------
pub fn historico(contexto: Option<&J>) -> Vec<Fala> {
    let mut itens: Vec<J> = Vec::new();
    match contexto {
        Some(J::Arr(a)) => itens = a.clone(),
        Some(obj @ J::Obj(_)) => {
            for chave in ["ultimas", "historico", "mensagens", "conversa", "turnos"] {
                if let Some(J::Arr(a)) = obj.get(chave) {
                    if !a.is_empty() { itens = a.clone(); break; }
                }
            }
            for chave in ["ultima_resposta", "resposta_anterior"] {
                if let Some(v) = obj.get(chave) {
                    let t = v.texto();
                    if !t.is_empty() {
                        itens.push(J::Obj(vec![
                            ("de".into(), J::Str("zeus".into())),
                            ("texto".into(), J::Str(t)),
                        ]));
                        break;
                    }
                }
            }
        }
        _ => {}
    }
    let mut saida = Vec::new();
    for item in &itens {
        let (de, texto) = match item {
            J::Obj(_) => {
                let de = ["de", "quem", "papel", "role", "autor"].iter()
                    .filter_map(|k| item.get(k)).map(|v| v.texto())
                    .find(|s| !s.is_empty()).unwrap_or_default().to_lowercase();
                // "conteudo" entra (melhoria: Python lia texto/content/
                // resposta/mensagem e perdia {papel, conteudo}).
                let texto = ["texto", "conteudo", "content", "resposta", "mensagem"]
                    .iter().filter_map(|k| item.get(k)).map(|v| v.texto())
                    .find(|s| !s.trim().is_empty()).unwrap_or_default()
                    .trim().to_string();
                (de, texto)
            }
            outro => (String::new(), outro.texto().trim().to_string()),
        };
        if !texto.is_empty() {
            let de = if ["zeus", "assistant", "bot", "model", "ia"].contains(&de.as_str()) {
                "zeus"
            } else {
                "danilo"
            };
            saida.push(Fala { de: de.into(), texto });
        }
    }
    saida
}

pub fn topico_contexto(contexto: Option<&J>, hist: &[Fala]) -> String {
    if let Some(obj @ J::Obj(_)) = contexto {
        for chave in ["topico", "assunto", "alvo", "entidade", "nome"] {
            if let Some(v) = obj.get(chave) {
                let t = v.texto();
                if !t.trim().is_empty() {
                    return t.trim().chars().take(160).collect();
                }
            }
        }
        if let Some(ent @ J::Obj(_)) = obj.get("entidades") {
            for chave in ["alvo", "objeto", "consulta", "lugar", "nome"] {
                if let Some(v) = ent.get(chave) {
                    let t = v.texto();
                    if !t.trim().is_empty() {
                        return t.trim().chars().take(160).collect();
                    }
                }
            }
        }
    }
    // recencia: fala mais recente do Danilo e o antecedente saliente
    for item in hist.iter().rev() {
        if item.de == "danilo" && item.texto.chars().count() > 3 {
            return item.texto.chars().take(160).collect();
        }
    }
    String::new()
}

// ---------- lista ----------
const SUFIXOS_LISTA: &[&str] = &[
    "de tarefas", "de compras", "do mercado", "agora",
];
fn trecho_apos_lista(n: &str) -> Option<String> {
    // acha "lista" e o separador que abre os itens, como os 3
    // padroes do Python (lista: / lista e / lista com / cria lista X)
    let mut busca = 0usize;
    while let Some(pos) = n[busca..].find("lista") {
        let ini = busca + pos;
        let antes_ok = ini == 0 || !n[..ini].chars().last().unwrap().is_alphanumeric();
        let mut resto = &n[ini + 5..];
        if !antes_ok || resto.chars().next().map(|c| c.is_alphanumeric()).unwrap_or(false) {
            busca = ini + 5;
            continue;
        }
        let verbo_criar = tem_frase(&n[..ini], &["anota", "faz", "cria", "monta"]);
        // sufixo opcional: de tarefas/compras/mercado, agora, anotada...
        let r = resto.trim_start();
        for suf in SUFIXOS_LISTA {
            if r.starts_with(suf)
                && !r[suf.len()..].chars().next().map(|c| c.is_alphanumeric()).unwrap_or(false) {
                resto = &r[suf.len()..];
                break;
            }
        }
        let r = resto.trim_start();
        if r.starts_with("anotada") {
            // "lista anotada[^:]*:" — pula ate os dois-pontos
            if let Some(dp) = r.find(':') {
                return Some(r[dp + 1..].to_string());
            }
            busca = ini + 5;
            continue;
        }
        let r = resto.trim_start();
        if let Some(x) = r.strip_prefix(':').or_else(|| r.strip_prefix('-')) {
            return Some(x.trim_start().strip_prefix("com ").unwrap_or(x.trim_start()).to_string());
        }
        if let Some(x) = r.strip_prefix("e ") {
            return Some(x.strip_prefix("com ").unwrap_or(x).to_string());
        }
        if let Some(x) = r.strip_prefix("com ") {
            return Some(x.to_string());
        }
        if verbo_criar && !r.is_empty() {
            // "cria lista revisar a moto, ..." / "anota lista ai ..."
            return Some(r.strip_prefix("ai ").unwrap_or(r).to_string());
        }
        busca = ini + 5;
    }
    None
}

pub fn itens_lista(texto: &str) -> Vec<String> {
    let n = norm(texto);
    let trecho = match trecho_apos_lista(&n) {
        Some(t) => t,
        None => return Vec::new(),
    };
    // ";" separa item; "." encerra; depois/agora/mas/que ja/adiciona...
    // encerram (frase seguinte e comentario, nao item)
    let mut corte = trecho.len();
    for sep in [".", " depois", " agora", " mas ", " que ja", " adiciona",
                " acrescenta", " coloca", " poe ", " tira ", " remove",
                " retira", " me fala", " repete", " o que falta"] {
        if let Some(p) = trecho.find(sep) {
            corte = corte.min(p);
        }
    }
    let trecho = &trecho[..corte];
    let mut itens = Vec::new();
    for parte in trecho.split([',', ';', '\n']) {
        for sub in parte.split(" e ") {
            let i = sub.trim_matches(|c| " ,;:-".contains(c)).trim();
            if i.chars().count() > 1 && i.chars().count() < 90
                && !["de novo", "ai", "anotada", "agora", "e", "vazia", "danilo"].contains(&i)
                && !i.starts_with("anotada") && !i.starts_with("agora") {
                itens.push(i.to_string());
            }
        }
    }
    itens
}

const MARCADORES_FEITO: &[&str] = &[
    "ja ta paga", "ja esta paga", "ja ta pago", "ja esta pago",
    "ja ta feita", "ja esta feita", "ja ta feito", "ja esta feito",
    "ja ta pronta", "ja esta pronta", "ja ta pronto", "ja esta pronto",
    "ja ta resolvida", "ja esta resolvida", "ja ta resolvido",
    "ja esta resolvido", "ja ta concluida", "ja esta concluida",
    "ja ta concluido", "ja esta concluido", "ja entregue",
    "ja comprada", "ja comprado", "ja paguei", "ja fiz", "ja comprei",
    "ja revisei", "ja foi", "paguei", "ta paga", "ta pago",
    "concluido", "resolvido",
];

pub fn feitos_lista(texto: &str, itens: &[String]) -> Vec<String> {
    let n = norm(texto);
    // feito vale no MESMO segmento do item (virgula/ponto/; ou
    // " e " antes de outro verbo de tarefa)
    let mut segmentos: Vec<String> = Vec::new();
    for parte in n.split([',', ';', '.']) {
        let mut atual = String::new();
        let ws: Vec<&str> = parte.split_whitespace().collect();
        for (i, w) in ws.iter().enumerate() {
            if *w == "e" && ws.get(i + 1)
                .map(|p| ["pagar", "comprar", "revisar", "fazer"].contains(p))
                .unwrap_or(false) && !atual.trim().is_empty() {
                segmentos.push(std::mem::take(&mut atual));
                continue;
            }
            if !atual.is_empty() { atual.push(' '); }
            atual.push_str(w);
        }
        if !atual.trim().is_empty() { segmentos.push(atual); }
    }
    let mut feitos = Vec::new();
    for item in itens {
        let chaves: Vec<&str> = item.split_whitespace()
            .filter(|p| p.chars().count() >= 3
                && !["comprar", "pagar", "revisar", "fazer", "conta",
                      "pro", "pra", "que"].contains(p))
            .collect();
        if chaves.is_empty() { continue; }
        if segmentos.iter().any(|seg| {
            tem_frase(seg, MARCADORES_FEITO)
                && chaves.iter().any(|p| tem_palavra(seg, p))
        }) {
            feitos.push(item.clone());
        }
    }
    feitos
}

pub fn projeto_objetivo(texto: &str) -> (String, String) {
    let n = norm(texto);
    let mut projeto = String::new();
    let mut objetivo = String::new();
    if let Some(p) = n.find("projeto") {
        let mut resto = n[p + 7..].trim_start();
        for pre in ["se chama ", "chama ", "chamado ", "nome e ",
                    "e o ", "e a ", "e ", ": "] {
            if let Some(x) = resto.strip_prefix(pre) { resto = x; break; }
        }
        let mut corte = resto.len();
        for sep in [",", ";", ".", " e o objetivo", " objetivo", " lista"] {
            if let Some(q) = resto.find(sep) { corte = corte.min(q); }
        }
        let cap = resto[..corte].trim_matches(|c| " ,;".contains(c));
        if (2..=40).contains(&cap.chars().count()) {
            projeto = cap.to_string();
        }
    }
    if let Some(p) = n.find("objetivo") {
        let mut resto = n[p + 8..].trim_start();
        for pre in ["e ", ": ", "de ", ":"] {
            if let Some(x) = resto.strip_prefix(pre) { resto = x.trim_start(); break; }
        }
        let mut corte = resto.len();
        for sep in [",", ";", ".", " lista"] {
            if let Some(q) = resto.find(sep) { corte = corte.min(q); }
        }
        let cap = resto[..corte].trim_matches(|c| " ,;".contains(c));
        if (3..=60).contains(&cap.chars().count()) {
            objetivo = cap.to_string();
        }
    }
    (projeto, objetivo)
}

// duplicata do cliente (enfileira + executa registram a mesma fala):
// replay idempotente — copia sem resposta aplicada depois dela sai.
fn limpar_historico(hist: &[Fala], atual_norm: &str) -> Vec<Fala> {
    let mut h: Vec<Fala> = hist.to_vec();
    if h.last().map(|f| f.de == "danilo" && norm(&f.texto) == atual_norm).unwrap_or(false) {
        h.pop();
    }
    // copia anterior da fala atual sem resposta de lista aplicada
    for i in (0..h.len()).rev() {
        if h[i].de == "danilo" {
            if norm(&h[i].texto) == atual_norm && !h[i + 1..].iter().any(|f| {
                f.de == "zeus" && tem_frase(&norm(&f.texto),
                    &["tirei", "adicionado", "lista agora", "lista anotada", "a lista e"])
            }) {
                h.remove(i);
            }
            break;
        }
    }
    // copia antiga qualquer sem resposta aplicada apos ela
    let mut limpo = Vec::new();
    for i in 0..h.len() {
        if h[i].de == "danilo"
            && h[..i].iter().any(|a| a.de == "danilo" && norm(&a.texto) == norm(&h[i].texto))
        {
            let mut depois = Vec::new();
            for z in &h[i + 1..] {
                if z.de == "danilo" { break; }
                depois.push(z);
            }
            if !depois.iter().any(|z| tem_frase(&norm(&z.texto),
                &["tirei", "adicionado", "lista agora", "lista anotada", "a lista e"])) {
                continue;
            }
        }
        limpo.push(h[i].clone());
    }
    limpo
}

fn verbo_lista(n: &str, verbos: &[&str]) -> Option<String> {
    // "(adiciona|tira) (o|a)? X (na|da lista)?$" — alvo no fim da frase
    let limpo = n.trim_end_matches(['.', ';', '?', '!']).trim();
    for v in verbos {
        if let Some(p) = limpo.find(v) {
            let antes_ok = p == 0 || !limpo[..p].chars().last().unwrap().is_alphanumeric();
            let depois = &limpo[p + v.len()..];
            if antes_ok && depois.starts_with(' ') {
                let mut alvo = depois.trim();
                for art in ["o ", "a "] {
                    if let Some(x) = alvo.strip_prefix(art) { alvo = x; break; }
                }
                for suf in [" na lista", " a lista", " da lista"] {
                    if let Some(x) = alvo.strip_suffix(suf) { alvo = x.trim(); break; }
                }
                if !alvo.is_empty() {
                    return Some(alvo.to_string());
                }
            }
        }
    }
    None
}

const VERBOS_ADD: &[&str] = &["adiciona", "acrescenta", "coloca", "poe"];
const VERBOS_TIRA: &[&str] = &["tira", "remove", "retira"];

fn replay_itens(hist: &[Fala]) -> Vec<String> {
    let mut itens: Vec<String> = Vec::new();
    for fala in hist {
        // anti-contaminacao: so o Danilo muta a lista
        if fala.de != "danilo" { continue; }
        let achados = itens_lista(&fala.texto);
        if !achados.is_empty() { itens = achados; }
        let n = norm(&fala.texto);
        if let Some(novo) = verbo_lista(&n, VERBOS_ADD) {
            if !itens.contains(&novo) { itens.push(novo); }
        }
        if let Some(alvo) = verbo_lista(&n, VERBOS_TIRA) {
            itens.retain(|i| *i != alvo);
        }
    }
    itens
}

pub struct Resposta {
    pub resposta: String,
    pub acao: String,
}
fn resp(r: String, acao: &str) -> Option<Resposta> {
    Some(Resposta { resposta: r, acao: acao.into() })
}

pub fn resposta_lista(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    let n = norm(texto);
    let pede_falta = tem_frase(&n, &["o que falta", "o que esta faltando",
        "quais faltam", "faltantes", "pendentes", "o que resta"]);
    let mexe_nela = (tem_frase(&n, VERBOS_ADD) || tem_frase(&n, VERBOS_TIRA))
        && (n.contains("nela") || n.contains("nisso"));
    if !n.contains("lista") && !mexe_nela && !pede_falta {
        return None;
    }
    let hist = limpar_historico(&historico(contexto), &n);
    let mut itens = replay_itens(&hist);
    let novos = itens_lista(texto);
    if !novos.is_empty() && tem_frase(&n, &["faz", "cria", "monta", "anota", "lista"]) {
        itens = novos;
        if !tem_frase(&n, &["adiciona", "acrescenta", "coloca", "poe", "tira",
                            "remove", "retira", "de novo", "tinha", "continua",
                            "me fala", "quais", "falta"]) {
            return resp(format!("Lista anotada, Danilo: {}.", itens.join(", ")),
                        "lista_contexto");
        }
    }
    let add_alvo = verbo_lista(&n, VERBOS_ADD)
        .or_else(|| verbo_lista(&n, &["continua a lista com", "continua com"]));
    if let Some(alvo) = add_alvo {
        if tem_frase(&n, &["adiciona", "acrescenta", "coloca", "poe", "continua"]) {
            for novo in alvo.split(',').flat_map(|p| p.split(" e ")) {
                let novo = novo.trim().strip_suffix(" na lista")
                    .or_else(|| novo.trim().strip_suffix(" a lista"))
                    .unwrap_or(novo.trim()).trim();
                if !novo.is_empty() && !itens.iter().any(|i| i == novo) {
                    itens.push(novo.to_string());
                }
            }
            if !itens.is_empty() {
                return resp(format!("Adicionado, Danilo. Lista agora: {}.",
                                    itens.join(", ")), "lista_contexto");
            }
        }
    }
    if let Some(alvo) = verbo_lista(&n, VERBOS_TIRA) {
        if itens.contains(&alvo) {
            itens.retain(|i| *i != alvo);
            let resto = if itens.is_empty() { "vazia".into() } else { itens.join(", ") };
            return resp(format!("Tirei {}, Danilo. Lista agora: {}.", alvo, resto),
                        "lista_contexto");
        }
        let resto = if itens.is_empty() { "vazia".into() } else { itens.join(", ") };
        return resp(format!("Nao achei {} na lista desta conversa, Danilo; lista segue: {}.",
                            alvo, resto), "lista_contexto");
    }
    if pede_falta {
        if itens.is_empty() {
            return resp("Nao tenho lista nesta conversa ainda, Danilo; me fala os itens que eu anoto sem inventar.".into(),
                        "lista_contexto");
        }
        let mut feitos: Vec<String> = Vec::new();
        for fonte in std::iter::once(texto.to_string())
            .chain(hist.iter().map(|h| h.texto.clone())) {
            for f in feitos_lista(&fonte, &itens) {
                if !feitos.contains(&f) { feitos.push(f); }
            }
        }
        let pendentes: Vec<&String> = itens.iter().filter(|i| !feitos.contains(i)).collect();
        let (mut projeto, mut objetivo) = projeto_objetivo(texto);
        for h in &hist {
            if h.de != "danilo" { continue; } // projeto/objetivo: fala dele
            let (p, o) = projeto_objetivo(&h.texto);
            if projeto.is_empty() { projeto = p; }
            if objetivo.is_empty() { objetivo = o; }
            if !projeto.is_empty() && !objetivo.is_empty() { break; }
        }
        let mut cabeca = String::new();
        if !projeto.is_empty() {
            cabeca = format!("Projeto {}", projeto);
            if !objetivo.is_empty() {
                cabeca += &format!(", objetivo {}", objetivo);
            }
            cabeca += ". ";
        }
        let mut r = cabeca + &if pendentes.is_empty() {
            "Nao falta nada da lista, Danilo; tudo feito.".to_string()
        } else {
            format!("O que falta, Danilo: {}.",
                    pendentes.iter().map(|s| s.as_str()).collect::<Vec<_>>().join(", "))
        };
        if !feitos.is_empty() {
            r += &format!(" Ja feito, fora da pendencia: {}.", feitos.join(", "));
        }
        return resp(r, "lista_contexto");
    }
    if tem_frase(&n, &["de novo", "tinha", "quais", "o que", "repete",
                       "me fala", "continua"]) {
        if !itens.is_empty() {
            return resp(format!("A lista e: {}, Danilo.", itens.join(", ")),
                        "lista_contexto");
        }
        return resp("Nao tenho lista nesta conversa ainda, Danilo; me fala os itens que eu anoto sem inventar.".into(),
                    "lista_contexto");
    }
    None
}

// ---------- correcao como supersessao ----------
pub const DIAS: &[&str] = &["segunda", "terca", "quarta", "quinta",
                             "sexta", "sabado", "domingo"];

#[derive(Clone, Debug)]
pub struct Correcao {
    pub novo: String,
    pub antigo: String,
}

pub fn correcao_dia(texto: &str, hist: &[Fala]) -> Option<Correcao> {
    let n = norm(texto);
    let ws = palavras(&n);
    let dia = |w: &str| DIAS.contains(&w);
    // padroes com os DOIS dias: quem esta sob "nao" e o supersedido,
    // o outro e o vigente — ordem na frase nao decide, a negacao decide.
    // "quinta, nao terca" | "nao e terca, e quinta" |
    // "reuniao nao terca e quinta" | "nao vai ser terca, vai ser quinta"
    for i in 0..ws.len() {
        if ws[i] == "nao" {
            // "nao, e quinta" (virgula) diz o vigente; "nao e terca"
            // nega o dia. A virgula decide, nao a ordem.
            let mut negado = "";
            if n.contains("nao,") {
                // cai direto no ramo do vigente abaixo
            } else {
            let mut j = i + 1;
            while j < ws.len() && j <= i + 3 {
                if dia(ws[j]) { negado = ws[j]; break; }
                if !["e", "vai", "ser", "fica"].contains(&ws[j]) { break; }
                j += 1;
            }
            if !negado.is_empty() {
                // dia vigente: outro dia na frase (antes ou depois)
                if let Some(novo) = ws.iter().find(|w| dia(w) && **w != negado) {
                    return Some(Correcao { novo: novo.to_string(),
                                           antigo: negado.to_string() });
                }
                // so o negado dito: nada vira vigente (nunca aprender
                // o dia negado como certo — era o bug do Python)
                return None;
            }
            }
            // "nao, e quinta": vigente dito, antigo vem do historico
            let mut j = i + 1;
            while j < ws.len() && j <= i + 3 {
                if dia(ws[j]) {
                    let novo = ws[j];
                    let mut antigo = String::new();
                    for item in hist.iter().rev() {
                        let txt = norm(&item.texto);
                        let tw = palavras(&txt);
                        // dia do fato corrigido ("terca saio mais tarde")
                        let mut achou = "";
                        for k in 0..tw.len() {
                            if dia(tw[k]) && tw[k] != novo
                                && tw.get(k + 1).map(|w| ["saio", "chego", "trabalho",
                                    "acordo", "volto"].contains(w)).unwrap_or(false)
                                && txt.contains("mais tarde") {
                                achou = tw[k];
                                break;
                            }
                        }
                        if !achou.is_empty() { antigo = achou.into(); break; }
                        let dias: Vec<&&str> = tw.iter()
                            .filter(|w| dia(w) && **w != novo).collect();
                        let mut unicos: Vec<&str> = Vec::new();
                        for d in dias { if !unicos.contains(d) { unicos.push(d); } }
                        if unicos.len() == 1 { antigo = unicos[0].into(); break; }
                    }
                    return Some(Correcao { novo: novo.into(), antigo });
                }
                if !["e", "vai", "ser", "fica"].contains(&ws[j]) { break; }
                j += 1;
            }
        }
    }
    None
}

pub fn resposta_correcao(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    let hist = historico(contexto);
    let c = correcao_dia(texto, &hist)?;
    let mut r = format!("Corrigido, Danilo: fica {}", c.novo);
    if !c.antigo.is_empty() {
        r += &format!(", nao {}; {} volta ao normal", c.antigo, c.antigo);
    }
    resp(r + ".", "correcao_contexto")
}

// ---------- continuacao / memoria ----------
pub fn continuacao_tipo(texto: &str) -> &'static str {
    let n = norm(texto);
    if tem_frase(&n, &["continua tocando", "pula essa musica",
                       "passa essa musica", "continua a musica"]) {
        return ""; // Spotify, nao continuacao de texto
    }
    if tem_frase(&n, &["nao entendi", "me explica", "explica melhor",
                       "explica de novo", "explica isso melhor",
                       "explica mais simples", "fala mais simples",
                       "nao ficou claro", "como assim"]) {
        return "explicar_simples";
    }
    if tem_frase(&n, &["me fala de novo", "fala de novo", "repete",
                       "diz de novo", "me diz de novo"]) {
        return "repetir";
    }
    if tem_frase(&n, &["releia", "reler", "le de novo", "leia de novo",
                       "o que voce falou"]) {
        return "reler";
    }
    if tem_frase(&n, &["resume", "resumo disso", "em resumo"]) {
        return "resumir";
    }
    let inicio = n.trim_start().strip_prefix("zeus").unwrap_or(n.trim_start())
        .trim_start_matches([',', ' ']);
    if ["continua", "e depois", "e ai", "o que mais", "segue", "vai la",
        "e se", "e na", "e no", "e quando", "so a diferenca", "e nesse caso"]
        .iter().any(|p| inicio.starts_with(p)) {
        return "seguir";
    }
    ""
}

pub fn resposta_continuacao(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    let tipo = continuacao_tipo(texto);
    if tipo.is_empty() || tipo == "seguir" {
        return None; // seguir: LLM com contexto, nao repetir anterior
    }
    let hist = historico(contexto);
    let anterior = hist.iter().rev()
        .find(|f| f.de == "zeus" && !f.texto.trim().is_empty())
        .map(|f| f.texto.trim().to_string());
    let anterior = match anterior {
        Some(a) => a,
        None => return resp("Danilo, nao tenho a resposta anterior aqui pra repetir. Me fala o assunto que eu respondo de novo, sem inventar.".into(),
                            "continuacao_sem_anterior"),
    };
    if tipo == "reler" || tipo == "repetir" {
        return resp(anterior, &format!("continuacao_{}", tipo));
    }
    let frases: Vec<&str> = anterior.split_inclusive(['.', '!', '?'])
        .map(|f| f.trim()).filter(|f| !f.is_empty()).collect();
    if tipo == "resumir" {
        return resp(format!("Resumindo, Danilo: {}", frases[..frases.len().min(2)].join(" ")),
                    "continuacao_resumir");
    }
    resp(format!("Explicando mais simples, Danilo: {}",
                 frases[..frases.len().min(5)].join(" ")),
         "continuacao_explicar")
}

pub fn resposta_memoria_caso(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    let n = norm(texto);
    let ord = ["primeiro", "segundo", "terceiro", "quarto"].iter()
        .position(|o| n.contains(&format!("{} caso", o)))?;
    if !n.contains("exce") { return None; }
    let nome = ["primeiro", "segundo", "terceiro", "quarto"][ord];
    for item in historico(contexto).iter().rev() {
        if item.de != "danilo" { continue; }
        let txt = norm(&item.texto);
        let pos = ["exceto", "menos", "salvo"].iter()
            .filter_map(|m| txt.find(m).map(|p| p + m.len())).min();
        let resto = match pos { Some(p) => &txt[p..], None => continue };
        let mut corte = resto.len();
        for sep in [".", ";", " mesmo", " ainda que"] {
            if let Some(q) = resto.find(sep) { corte = corte.min(q); }
        }
        let casos: Vec<&str> = resto[..corte].split(',')
            .flat_map(|p| p.split(" e ")).flat_map(|p| p.split(" ou "))
            .map(|c| c.trim_matches(|ch| " ,".contains(ch)))
            .filter(|c| c.chars().count() > 2).collect();
        if ord < casos.len() {
            return resp(format!("O {} caso era excecao porque e {}, Danilo, como voce falou na regra desta conversa.",
                                nome, casos[ord]), "memoria_contexto");
        }
        return resp(format!("Na regra que voce falou aqui so achei {} excecao(oes), Danilo; nao vou inventar o {} caso.",
                            casos.len(), nome), "memoria_contexto");
    }
    resp("Nao achei regra com excecao nesta conversa, Danilo; me fala a regra de novo que eu guardo sem inventar.".into(),
         "memoria_contexto")
}

pub fn resposta_memoria_geral(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    let n = norm(texto);
    if !tem_frase(&n, &["o que eu te falei", "o que eu falei", "o que eu te pedi",
                        "o que eu pedi", "o que eu te disse", "o que eu disse",
                        "qual foi o meu pedido", "qual foi a minha regra",
                        "qual foi a minha lista", "lembra do que eu",
                        "lembra da que eu", "lembra de que eu"]) {
        return None;
    }
    for item in historico(contexto).iter().rev() {
        if item.de == "danilo" && item.texto.chars().count() > 8 {
            let trecho: String = item.texto.chars().take(280).collect();
            return resp(format!("Voce me falou: \"{}\", Danilo. E isso que vale nesta conversa.",
                                trecho), "memoria_contexto");
        }
    }
    resp("Nesta conversa voce ainda nao me falou isso, Danilo; nao vou puxar memoria antiga de outro assunto.".into(),
         "memoria_contexto")
}

// ---------- estado tipado = fold de eventos ----------
pub struct Estado {
    pub projeto: String,
    pub objetivo: String,
    pub itens: Vec<(String, String)>, // (item, pendente|feito)
    pub correcao: Option<Correcao>,
    pub fila: Vec<String>,
    pub fila_guardada_sem_aparelho: bool,
    pub tv_desligada: bool,
    pub aparelho_spotify: String, // TV nunca entra aqui sozinha
    pub topico: String,
    pub ultima_resposta: String,
    pub eventos: Vec<String>,
}

pub fn estado(texto: &str, contexto: Option<&J>) -> Estado {
    let hist_bruto = historico(contexto);
    let n_atual = norm(texto);
    let hist = limpar_historico(&hist_bruto, &n_atual);
    let mut falas = hist.clone();
    if !texto.trim().is_empty() {
        falas.push(Fala { de: "danilo".into(), texto: texto.trim().into() });
    }
    let mut e = Estado {
        projeto: String::new(), objetivo: String::new(), itens: Vec::new(),
        correcao: None, fila: Vec::new(), fila_guardada_sem_aparelho: false,
        tv_desligada: false, aparelho_spotify: String::new(),
        topico: topico_contexto(contexto, &hist),
        ultima_resposta: String::new(), eventos: Vec::new(),
    };
    if hist.len() < hist_bruto.len() {
        e.eventos.push("DuplicataIgnorada".into());
    }
    let mut nomes_itens: Vec<String> = Vec::new();
    for (turno, fala) in falas.iter().enumerate() {
        if fala.de == "zeus" {
            // anti-contaminacao: Zeus nao muta estado, so ultima_resposta
            e.ultima_resposta = fala.texto.clone();
            continue;
        }
        let n = norm(&fala.texto);
        let (p, o) = projeto_objetivo(&fala.texto);
        if !p.is_empty() { e.projeto = p; }
        if !o.is_empty() { e.objetivo = o; }
        let achados = itens_lista(&fala.texto);
        if !achados.is_empty() {
            nomes_itens = achados;
            e.eventos.push(format!("ListaCriada(turno {})", turno));
        }
        if let Some(novo) = verbo_lista(&n, VERBOS_ADD) {
            if !nomes_itens.contains(&novo) {
                nomes_itens.push(novo.clone());
                e.eventos.push(format!("ItemAdicionado({})", novo));
            }
        }
        if let Some(alvo) = verbo_lista(&n, VERBOS_TIRA) {
            if nomes_itens.contains(&alvo) {
                nomes_itens.retain(|i| *i != alvo);
                e.eventos.push(format!("ItemRemovido({})", alvo));
            }
        }
        if let Some(c) = correcao_dia(&fala.texto, &falas[..turno]) {
            e.eventos.push(format!("CorrecaoAplicada({} supersede {})",
                                   c.novo, if c.antigo.is_empty() { "-" } else { &c.antigo }));
            e.correcao = Some(c); // supersessao: so a ultima vale
        }
        // fila de musica: sequencia preservada, guardada sem aparelho
        let segs = sequencia_segmentos(&fala.texto);
        if segs.len() >= 2 && tem_frase(&n, &["curtidas", "musica", "spotify",
                                              "fila", "toca"]) {
            e.fila = segs;
            e.fila_guardada_sem_aparelho = e.aparelho_spotify.is_empty();
            e.eventos.push("FilaGuardada".into());
        }
        if tem_frase(&n, &["tv nao liga", "tv desligada", "sem luzinha",
                           "televisao nao liga", "tv nao acende"]) {
            // TV desligada e estado da TV, NUNCA aparelho Spotify
            e.tv_desligada = true;
            if !e.fila.is_empty() {
                e.fila_guardada_sem_aparelho = true;
            }
            e.eventos.push("TvDesligada".into());
        }
    }
    // feito por segmento, de qualquer fala do Danilo (incl. a atual)
    let mut feitos: Vec<String> = Vec::new();
    for fala in &falas {
        if fala.de != "danilo" { continue; }
        for f in feitos_lista(&fala.texto, &nomes_itens) {
            if !feitos.contains(&f) {
                feitos.push(f.clone());
                e.eventos.push(format!("ItemFeito({})", f));
            }
        }
    }
    e.itens = nomes_itens.iter().map(|i| {
        (i.clone(), if feitos.contains(i) { "feito" } else { "pendente" }.into())
    }).collect();
    e
}

pub fn estado_json(e: &Estado) -> String {
    let itens: Vec<String> = e.itens.iter()
        .map(|(i, s)| format!("{{\"item\":\"{}\",\"status\":\"{}\"}}", esc(i), s))
        .collect();
    let pendentes: Vec<String> = e.itens.iter()
        .filter(|(_, s)| s == "pendente").map(|(i, _)| i.clone()).collect();
    let feitos: Vec<String> = e.itens.iter()
        .filter(|(_, s)| s == "feito").map(|(i, _)| i.clone()).collect();
    let correcao = match &e.correcao {
        Some(c) => format!("{{\"vigente\":\"{}\",\"supersedido\":\"{}\"}}",
                           esc(&c.novo), esc(&c.antigo)),
        None => "null".into(),
    };
    format!("{{\"projeto\":\"{}\",\"objetivo\":\"{}\",\"itens\":[{}],\
             \"pendentes\":{},\"feitos\":{},\"correcao\":{},\"fila\":{},\
             \"fila_guardada_sem_aparelho\":{},\"tv_desligada\":{},\
             \"aparelho_spotify\":\"{}\",\"topico_recente\":\"{}\",\
             \"ultima_resposta\":\"{}\",\"eventos\":{}}}",
            esc(&e.projeto), esc(&e.objetivo), itens.join(","),
            lista(&pendentes), lista(&feitos), correcao, lista(&e.fila),
            e.fila_guardada_sem_aparelho, e.tv_desligada,
            esc(&e.aparelho_spotify), esc(&e.topico),
            esc(&e.ultima_resposta), lista(&e.eventos))
}

fn resposta_json(r: &Option<Resposta>) -> String {
    match r {
        Some(r) => format!("{{\"resposta\":\"{}\",\"acao\":\"{}\",\"fonte\":\"linguistica\"}}",
                           esc(&r.resposta), esc(&r.acao)),
        None => "null".into(),
    }
}

/// Pedido JSON do chamador: {"op":..., "texto":..., "contexto":...}
pub fn atender(pedido: &J) -> String {
    let op = pedido.get("op").map(|v| v.texto()).unwrap_or_default();
    let texto = pedido.get("texto").map(|v| v.texto()).unwrap_or_default();
    let contexto = pedido.get("contexto");
    let est = estado(&texto, contexto);
    let resultado = match op.as_str() {
        "historico" => {
            let h: Vec<String> = historico(contexto).iter()
                .map(|f| format!("{{\"de\":\"{}\",\"texto\":\"{}\"}}",
                                 f.de, esc(&f.texto))).collect();
            format!("[{}]", h.join(","))
        }
        "itens_lista" => lista(&itens_lista(&texto)),
        "feitos_lista" => {
            let itens: Vec<String> = pedido.get("itens")
                .and_then(|v| v.as_arr())
                .map(|a| a.iter().map(|i| i.texto()).collect())
                .unwrap_or_default();
            lista(&feitos_lista(&texto, &itens))
        }
        "projeto_objetivo" => {
            let (p, o) = projeto_objetivo(&texto);
            format!("[\"{}\",\"{}\"]", esc(&p), esc(&o))
        }
        "resposta_lista_contexto" => resposta_json(&resposta_lista(&texto, contexto)),
        "resposta_correcao_contexto" => resposta_json(&resposta_correcao(&texto, contexto)),
        "resposta_continuacao" => resposta_json(&resposta_continuacao(&texto, contexto)),
        "resposta_memoria_contexto" => resposta_json(&resposta_memoria_caso(&texto, contexto)),
        "resposta_memoria_geral" => resposta_json(&resposta_memoria_geral(&texto, contexto)),
        "estado" => "null".into(),
        _ => "null".into(),
    };
    format!("{{\"resultado\":{},\"estado\":{},\"fonte_contexto\":\"rust\"}}",
            resultado, estado_json(&est))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::parse;

    fn ctx(s: &str) -> J { parse(s).unwrap() }

    #[test]
    fn farol_azul_o_que_falta() {
        let c = ctx(r#"{"ultimas":[
          {"quem":"danilo","texto":"projeto Farol Azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar ração; pagar conta de luz que já paguei"},
          {"quem":"zeus","texto":"Lista anotada, Danilo: revisar a moto, comprar racao, pagar conta de luz."}]}"#);
        let r = resposta_lista("o que falta?", Some(&c)).unwrap();
        assert!(r.resposta.contains("Projeto farol azul"), "{}", r.resposta);
        assert!(r.resposta.contains("objetivo organizar a oficina"));
        assert!(r.resposta.contains("revisar a moto, comprar racao"));
        assert!(r.resposta.contains("Ja feito, fora da pendencia: pagar conta de luz"));
        assert!(!r.resposta.contains("qual"));
        // mesma mensagem com lista + pergunta
        let r2 = resposta_lista(
            "projeto Farol Azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar ração; pagar conta de luz que já paguei. o que falta?",
            None).unwrap();
        assert_eq!(r.resposta, r2.resposta);
    }

    #[test]
    fn correcao_supersessao() {
        for frase in ["reunião não é terça, é quinta", "não é terça, é quinta",
                      "reunião não terça é quinta", "quinta, não terça"] {
            let r = resposta_correcao(frase, None).unwrap();
            assert!(r.resposta.contains("fica quinta"), "{} -> {}", frase, r.resposta);
            assert!(r.resposta.contains("nao terca"), "{} -> {}", frase, r.resposta);
        }
        // dia negado sozinho nunca vira vigente
        assert!(resposta_correcao("não é terça", None).is_none());
        let c = ctx(r#"{"ultimas":[{"de":"danilo","texto":"terça saio mais tarde do trabalho"}]}"#);
        let r = resposta_correcao("não, é quinta", Some(&c)).unwrap();
        assert!(r.resposta.contains("fica quinta, nao terca"), "{}", r.resposta);
    }

    #[test]
    fn continuacoes_mantem_assunto() {
        let c = ctx(r#"{"ultimas":[
          {"quem":"danilo","texto":"explica buraco negro"},
          {"quem":"zeus","texto":"Buraco negro é uma região. Nada escapa dela."}]}"#);
        for frase in ["não entendi direito, me explica", "me fala de novo",
                      "releia o que você falou"] {
            let r = resposta_continuacao(frase, Some(&c)).unwrap();
            assert!(r.resposta.contains("Buraco negro"), "{} -> {}", frase, r.resposta);
        }
    }

    #[test]
    fn historico_formatos() {
        let c = ctx(r#"{"historico":[
          {"papel":"usuario","conteudo":"oi zeus"},
          {"role":"assistant","content":"resposta anterior"},
          {"autor":"danilo","texto":"e depois?"},
          {"de":"zeus","mensagem":"outra resposta"}]}"#);
        let h = historico(Some(&c));
        assert_eq!(h.len(), 4);
        assert_eq!(h[0].de, "danilo");
        assert_eq!(h[1].de, "zeus");
        assert_eq!(h[1].texto, "resposta anterior");
        assert_eq!(h[3].texto, "outra resposta");
    }

    #[test]
    fn tv_nao_contamina_fila() {
        let c = ctx(r#"{"ultimas":[
          {"quem":"danilo","texto":"fila Raça Negra antiga depois Gian e Giovani antiga depois curtidas"},
          {"quem":"zeus","texto":"Sem aparelho ativo agora."}]}"#);
        let e = estado("a TV não liga, sem luzinha", Some(&c));
        assert!(e.tv_desligada);
        assert_eq!(e.aparelho_spotify, "");
        assert!(e.fila_guardada_sem_aparelho);
        assert_eq!(e.fila.len(), 3);
        assert!(e.fila[0].contains("Raça Negra"));
        assert!(e.fila[1].contains("Gian e Giovani"));
        assert_eq!(e.fila[2], "curtidas");
    }

    #[test]
    fn eco_do_zeus_nao_muta_lista() {
        let c = ctx(r#"{"ultimas":[
          {"quem":"danilo","texto":"lista: leite, pão"},
          {"quem":"zeus","texto":"Lista agora: leite, pão, danilo. A lista e: veneno, danilo."}]}"#);
        let e = estado("o que falta?", Some(&c));
        let nomes: Vec<&str> = e.itens.iter().map(|(i, _)| i.as_str()).collect();
        assert_eq!(nomes, vec!["leite", "pao"]);
    }

    #[test]
    fn duplicata_idempotente_e_estado_tipado() {
        let c = ctx(r#"{"ultimas":[
          {"quem":"danilo","texto":"lista: leite, café"},
          {"quem":"danilo","texto":"tira o café da lista"},
          {"quem":"danilo","texto":"tira o café da lista"}]}"#);
        let r = resposta_lista("tira o café da lista", Some(&c)).unwrap();
        assert!(r.resposta.starts_with("Tirei cafe"), "{}", r.resposta);
        let e = estado("o que falta?", Some(&c));
        assert!(e.eventos.iter().any(|ev| ev == "DuplicataIgnorada"));
    }

    #[test]
    fn feito_por_segmento() {
        let itens = vec!["comprar racao pro cachorro".into(),
                         "pagar a conta de luz".into()];
        let f = feitos_lista(
            "comprar ração pro cachorro e pagar a conta de luz que já paguei",
            &itens);
        assert_eq!(f, vec!["pagar a conta de luz".to_string()]);
    }
}
