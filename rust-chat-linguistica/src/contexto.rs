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
            // bloco5: ultimas E historico unidos sem duplicar
            // (primeira chave nao vazia descartava a outra, onde
            // a criacao da lista podia estar sozinha).
            for chave in ["ultimas", "historico", "mensagens", "conversa", "turnos"] {
                if let Some(J::Arr(a)) = obj.get(chave) {
                    // so dedupe ENTRE chaves; duplicata dentro da
                    // mesma lista e evento (DuplicataIgnorada).
                    let antes = itens.clone();
                    for item in a {
                        if !antes.contains(item) { itens.push(item.clone()); }
                    }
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
            let de = if ["zeus", "assistant", "assistente", "bot", "model", "ia", "sistema"].contains(&de.as_str()) {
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
    // Bloco 3: criacao sem a palavra "lista" ("Tarefas: ...") era
    // so do dono Python conversa19 e sumia no Rust — agora parseia.
    let trecho = match trecho_apos_lista(&n).or_else(|| {
        ["tarefas", "pendencias", "itens", "coisas pra fazer"]
            .iter().find_map(|m| {
                let p = n.find(m)?;
                let resto = n[p + m.len()..].trim_start();
                resto.strip_prefix(':').or_else(|| resto.strip_prefix('-'))
                    .map(|x| x.trim_start().to_string())
            })
    }) {
        Some(t) => t,
        None => return Vec::new(),
    };
    // ";" separa item; "." encerra; depois/agora/mas/que ja/adiciona...
    // encerram (frase seguinte e comentario, nao item)
    let mut corte = trecho.len();
    for sep in [".", "?", " depois", " agora", " mas ", " que ja", " adiciona",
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
    "ja ta concluido", "ja esta concluido", "ja entregue", "ja paga", "ja pago", "ja feita", "ja feito",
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
        // "projeto novo se chama Farol Azul": qualificadores e verbo
        // de nomeacao nao sao o nome (slot = so o valor).
        loop {
            let mut tirou = false;
            for pre in ["novo ", "nova ", "meu ", "minha ", "se chama ",
                        "chama ", "chamado ", "chamada ", "nome e ",
                        "e o ", "e a ", "e ", ": "] {
                if let Some(x) = resto.strip_prefix(pre) {
                    resto = x; tirou = true; break;
                }
            }
            if !tirou { break; }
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
        for sep in [",", ";", ".", ":", " lista"] {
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
pub(crate) fn limpar_historico(hist: &[Fala], atual_norm: &str) -> Vec<Fala> {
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

pub(crate) fn verbo_lista(n: &str, verbos: &[&str]) -> Option<String> {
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

pub(crate) const VERBOS_ADD: &[&str] = &["adiciona", "acrescenta", "coloca", "poe"];
pub(crate) const VERBOS_TIRA: &[&str] = &["tira", "remove", "retira"];

pub struct Resposta {
    pub resposta: String,
    pub acao: String,
}
fn resp(r: String, acao: &str) -> Option<Resposta> {
    Some(Resposta { resposta: r, acao: acao.into() })
}

pub fn resposta_lista(texto: &str, contexto: Option<&J>) -> Option<Resposta> {
    // Bloco 4: estado estruturado em lista.rs (mesmas strings).
    crate::lista::responder(texto, contexto)
        .map(|r| Resposta { resposta: r.resposta, acao: "lista_contexto".into() })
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
    // bloco32: dono fila/lista/Spotify nao e continuacao de texto;
    // "me explica <assunto novo>" tambem nao repete a anterior.
    if tem_frase(&n, &["continua tocando", "pula essa musica",
                       "passa essa musica", "continua a musica",
                       "spotify", "musica", "fila", "lista", "toca"]) {
        return "";
    }
    if n.trim_start().starts_with("me explica") {
        let resto = n.trim_start().trim_start_matches("me explica")
            .trim_start_matches(" direito").trim();
        if !resto.is_empty() && resto != "isso" && resto != "de novo"
            && resto != "melhor" && resto != "mais simples" {
            return "";
        }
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
    // bloco32 correcao: simples curto de verdade (plain
    // language oficial: uma ideia/frase, palavra comum, omitir
    // excesso): teto 3 frases x 14 palavras, detalhe tardio fora.
    let mut curtas: Vec<String> = Vec::new();
    let mut total = 0usize;
    for frase in &frases {
        let mut f = frase.replace("**", "").replace('`', "");
        for (dificil, simples) in [("horizonte de eventos", "limite sem volta"),
            ("gravidade", "forca que puxa"), ("utilizar", "usar"),
            ("aproximadamente", "mais ou menos"), ("entretanto", "mas"),
            ("portanto", "entao"), ("verificar", "conferir"),
            ("atualmente", "hoje"), ("posteriormente", "depois"),
            ("supermassivo", "muito pesado"), ("extremamente", "muito")] {
            f = f.replace(dificil, simples);
        }
        for parte in f.split([';', '—']) {
            let mut parte = parte.trim().trim_end_matches(['.', '!', '?']).to_string();
            if parte.split_whitespace().count() > 14 {
                if let Some((cabeca, _)) = parte.split_once(',') {
                    if cabeca.split_whitespace().count() >= 5 {
                        parte = cabeca.trim().to_string();
                    }
                }
            }
            let palavras: Vec<&str> = parte.split_whitespace().take(14).collect();
            if palavras.len() < 3 || total + palavras.len() > 40 { continue; }
            total += palavras.len();
            curtas.push(format!("{}.", palavras.join(" ").trim_end_matches(',')));
            if curtas.len() >= 3 { break; }
        }
        if curtas.len() >= 3 { break; }
    }
    if curtas.is_empty() { curtas.push(frases[0].to_string()); }
    resp(format!("Explicando mais simples, Danilo: {}", curtas.join(" ")),
         "continuacao_explicar_simples")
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
    // Bloco 4: lista/projeto = fold tipado de lista.rs (pergunta
    // nao contamina objetivo; eco do Zeus nao muta item).
    let le = crate::lista::montar(&falas);
    e.projeto = le.projeto.clone();
    e.objetivo = le.objetivo.clone();
    e.itens = le.itens.iter()
        .map(|i| (i.nome.clone(), i.status.nome().to_string())).collect();
    e.eventos.extend(le.eventos.iter().cloned());
    for (turno, fala) in falas.iter().enumerate() {
        if fala.de == "zeus" {
            e.ultima_resposta = fala.texto.clone();
            continue;
        }
        let n = norm(&fala.texto);
        if let Some(c) = correcao_dia(&fala.texto, &falas[..turno]) {
            e.eventos.push(format!("CorrecaoAplicada({} supersede {})",
                                   c.novo, if c.antigo.is_empty() { "-" } else { &c.antigo }));
            e.correcao = Some(c);
        }
        // bloco27: fala injetada "... Faixas: nome1 depois nome2"
        // virava segmentos de artista com cauda grudada; nomes
        // das faixas sao a fila quando presentes.
        let segs = if let Some(pos) = norm(&fala.texto).find("faixas:") {
            let cauda: String = fala.texto.chars().skip(pos + 7).collect();
            sequencia_segmentos(&format!("item zero depois {}", cauda.trim()))
                .into_iter().filter(|x| norm(x) != "item zero")
                .collect::<Vec<_>>()
        } else { sequencia_segmentos(&fala.texto) };
        // bloco24: lista com "depois" nao vira fila: exige sinal
        // musical E verbo/fila (antes "toca"/"fila" soltos bastavam).
        if segs.len() >= 2
            && tem_frase(&n, &["curtidas", "musica", "spotify", "faixas:"])
            && tem_frase(&n, &["toca", "fila", "monta", "coloca"]) {
            e.fila = segs;
            e.fila_guardada_sem_aparelho = e.aparelho_spotify.is_empty();
            e.eventos.push("FilaGuardada".into());
        }
        if tem_frase(&n, &["tv nao liga", "tv desligada", "sem luzinha",
                           "televisao nao liga", "tv nao acende"]) {
            e.tv_desligada = true;
            if !e.fila.is_empty() { e.fila_guardada_sem_aparelho = true; }
            e.eventos.push("TvDesligada".into());
        }
    }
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
        "lista" => crate::lista::atender_lista(&texto, contexto),
        "dono" => {
            let pend = matches!(pedido.get("pendente"), Some(crate::json::J::Bool(true)));
            let ptxt = pedido.get("pendente_texto").map(|v| v.texto()).unwrap_or_default();
            let lista_rust = !matches!(pedido.get("lista_rust"),
                                       Some(crate::json::J::Bool(false)));
            crate::dono::dono(&texto, contexto, pend, &ptxt, lista_rust)
                .unwrap_or_else(|| "null".into())
        }
        "memoria_fichas" => crate::memoria::buscar_ficha(pedido),
        "rota_ordem" => crate::rota::ordem(&texto),
        "gate_compra" => crate::rota::gate_compra(&texto,
            &pedido.get("resposta").map(|v| v.texto()).unwrap_or_default()),
        "fila_plano" => crate::dono::fila_plano(pedido),
        "estado" => "null".into(),
        _ => "null".into(),
    };
    format!("{{\"resultado\":{},\"estado\":{},\"fonte_contexto\":\"rust\"}}",
            resultado, estado_json(&est))
}

// bloco33 paridade (+correcao depois): offset hoje=0 amanha=1
// depois de amanha=2; follow-up curto idem; None fora do clima.
pub fn conceitual_chuva35(texto: &str) -> bool {
    // correcao35 NWS PoP: probabilidade num ponto/periodo, nao
    // fracao do dia; conceitual antes clima/calculadora.
    let t = crate::norm(texto);
    t.contains('%') && (t.contains("chance de chuva") || t.contains("probabilidade de chuva"))
        && ["significa","quer dizer","o que e","como funciona","do dia","dia todo"].iter().any(|x| t.contains(x))
}
pub fn clima_offset33(texto: &str) -> Option<i64> {
    if conceitual_chuva35(texto) { return None; }
    let t = crate::norm(texto);
    let curto = t.trim().trim_end_matches('?').trim();
    let follow = ["depois de amanha", "e depois de amanha",
        "depois de amanha, como fica", "e depois de amanha, como fica"]
        .contains(&curto);
    // correcao2 bloco33: frase completa com tempo+cidade/data
    // ("depois de amanha, como fica o tempo em Ipatinga?")
    // tambem e clima, antes do fallback sem data.
    let tempo_cidade = t.contains("como fica o tempo")
        || t.contains("como ta o tempo") || t.contains("como esta o tempo")
        || t.contains("tempo em ") || t.contains("tempo hoje")
        || t.contains("tempo amanha") || t.contains("tempo depois");
    if !follow && !tempo_cidade && !(t.contains("clima") || t.contains("chuva")
        || t.contains("chover") || t.contains("temperatura")
        || t.contains("previsao") || t.contains("quantos graus")) {
        return None;
    }
    if t.contains("depois de amanha") { Some(2) }
    else if t.contains("amanha") { Some(1) } else { Some(0) }
}


// bloco34 paridade: relogio/data offset hoje=0 amanha=1 depois=2
// daqui a N dias=N; None fora (hora extra/abre/clima nao captura).
pub fn funcionamento34(texto: &str) -> bool {
    // correcao2 bloco34: opens/closes do lugar (schema.org
    // OpeningHoursSpecification), nunca hora atual.
    let t = crate::norm(texto);
    ["que horas abre", "que horas fecha", "que horas comeca",
     "que horas termina", "horario de funcionamento",
     "horario de atendimento"].iter().any(|x| t.contains(x))
}

pub fn relogio_offset34(texto: &str) -> Option<i64> {
    let t = crate::norm(texto);
    if ["hora extra", "que horas abre", "que horas fecha",
        "data de vencimento", "clima", "chuva", "temperatura"]
        .iter().any(|x| t.contains(x)) { return None; }
    if let Some(pos) = t.find("daqui a ") {
        let resto = &t[pos + 8..];
        let num: String = resto.chars().take_while(|c| c.is_ascii_digit()).collect();
        if !num.is_empty() && resto[num.len()..].trim_start().starts_with("dia") {
            return num.parse::<i64>().ok();
        }
    }
    let quer = ["que horas", "hora agora", "horas agora", "qual a hora",
        "que dia", "qual a data", "data de hoje", "data de amanha",
        "dia da semana", "relogio"].iter().any(|x| t.contains(x));
    if !quer { return None; }
    if t.contains("depois de amanha") { Some(2) }
    else if t.contains("amanha") { Some(1) } else { Some(0) }
}

// bloco35 paridade: conta explicita (operador/raiz/por cento/verbo),
// conceitual com numero fora.
pub fn calculadora35(texto: &str) -> bool {
    let t = crate::norm(texto);
    if ["significa","o que e","como funciona","chance","chuva","backup",
        "clima","que horas","farmacia","fotossintese"].iter().any(|x| t.contains(x)) { return false; }
    let digito = t.chars().any(|c| c.is_ascii_digit());
    let extenso = ["vinte","trinta","cem","mil","quinze"].iter().any(|x| t.contains(x));
    (digito || extenso) && [" mais "," menos "," vezes ","dividido por",
        "por cento","raiz","calcula","quanto e","quanto da","+","-","*","/"]
        .iter().any(|x| t.contains(x))
}


pub fn cotacao36(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if ["significa","ouro preto","joalheria","alianca","comprar","loja","saldo","trade"].iter().any(|w| n.contains(w)) { return None; }
    let pedido = ["cotacao","preco","quanto","vale","grama","hoje","agora"].iter().any(|w| n.contains(w));
    if !pedido { return None; }
    if n.contains("ouro") { return Some("ouro"); }
    if n.contains("dolar") || n.contains("usd") { return Some("dolar"); }
    None
}

pub fn cotacao36_fonte_ouro(goldbrl: bool, xaubrl: bool, xau_usd: bool, bcb: bool) -> Option<&'static str> {
    // correcao36 paridade: reserva rotulada, nunca oficial
    if goldbrl { return Some("gold-api XAU/BRL direto (reserva, nao oficial)"); }
    if xaubrl { return Some("AwesomeAPI XAU-BRL (reserva, nao oficial)"); }
    if xau_usd && bcb { return Some("gold-api/AwesomeAPI XAU/USD (reserva) x dolar BCB PTAX venda oficial"); }
    if xau_usd { return Some("gold-api/AwesomeAPI XAU/USD (reserva) x dolar open.er-api (reserva, nao oficial)"); }
    None
}

pub fn conceitual_local37(texto: &str) -> Option<&'static str> {
    // correcao37 paridade: conceitual antes local
    let n = crate::norm(texto);
    if !["o que e","o que significa","significado de","para que serve"].iter().any(|w| n.contains(w)) { return None; }
    if n.contains("chaveiro") { return Some("chaveiro"); }
    if n.contains("guincho") || n.contains("reboque") { return Some("guincho"); }
    None
}

pub fn local37(texto: &str) -> Option<&'static str> {
    // bloco37 paridade: servico local chaveiro/guincho, conceitual fora
    let n = crate::norm(texto);
    if ["significa","historia","como fazer","curso","fotossintese"].iter().any(|w| n.contains(w)) { return None; }
    if !["perto","proximo","em ","onde","achar","telefone","24","aberto","agora","urgente"].iter().any(|w| n.contains(w)) { return None; }
    if n.contains("chaveiro") { return Some("chaveiro"); }
    if n.contains("guincho") || n.contains("reboque") { return Some("guincho"); }
    None
}

pub fn local37_busca37(fonte: &str) -> bool {
    // correcao3 bloco37: daemon urllib BingRSS/DDG/Brave antes
    // do navegador (captcha), html modulo sem sombra.
    matches!(fonte, "bing_rss" | "ddg_lite" | "brave_http" | "overpass_post")
}
pub fn local37_dist37(geo_pagina: bool, endereco: bool, nome_cidade: bool) -> Option<&'static str> {
    // correcao4 paridade: distancia so de geo da pagina,
    // endereco ou nome+cidade geocodificado <=25km; diag de
    // sucesso codespace nunca sobrescrito por falha OSM/cache.
    if geo_pagina { return Some("geo_pagina"); }
    if endereco { return Some("endereco_geocodificado"); }
    if nome_cidade { return Some("nome_cidade_25km"); }
    None
}
pub fn local37_despacho37(executor: &str) -> bool {
    // correcao2 bloco37 paridade: servidor/streamlit despacham p/
    // computador (codespace); codespace nunca chama a si mesmo.
    executor != "codespace"
}

pub fn conceitual_noticia38(texto: &str) -> bool {
    // bloco38 paridade: conceitual antes da busca de manchete
    let n = crate::norm(texto);
    ["o que e","o que significa","significado de","para que serve"].iter().any(|w| n.contains(w))
        && (n.contains("noticia") || n.contains("manchete"))
}
pub fn noticia38(texto: &str) -> Option<&'static str> {
    // bloco38 paridade: manchete com pubDate/fonte/link, conceitual fora
    let n = crate::norm(texto);
    if conceitual_noticia38(texto) { return None; }
    if ["fotossintese","saldo","trade","vai chover","cotacao do dolar"].iter().any(|w| n.contains(w)) { return None; }
    if !["noticia","manchete","novidade","o que rolou","o que aconteceu","me atualiza"].iter().any(|w| n.contains(w)) { return None; }
    if n.contains("bitcoin") { return Some("bitcoin"); }
    if n.contains("ipatinga") { return Some("ipatinga"); }
    if n.contains("economia") { return Some("economia"); }
    Some("brasil")
}
pub fn noticia38_frescor(janela: &str, previsao_tempo: bool) -> bool {
    (janela == "when:1d" || janela == "when:7d") && !previsao_tempo
}
pub fn noticia38_fonte(pubdate: bool, fonte: bool, link: bool) -> bool {
    // bloco38: item so entra com titulo/link; data/fonte rotuladas
    link && (pubdate || fonte)
}

pub fn conversao39(texto: &str) -> Option<(&'static str, &'static str)> {
    // bloco39 paridade: duas unidades mesma grandeza, conceitual fora
    let n = crate::norm(texto);
    if conceitual_conversao39(texto) { return None; }
    if ["fotossintese","cotacao","dolar","saldo","trade","preco"].iter().any(|w| n.contains(w)) { return None; }
    let un: &[(&str,&str)] = &[("milha","comprimento"),("polegada","comprimento"),("km","comprimento"),("metro","comprimento"),("libra","massa"),("kg","massa"),("galao","volume"),("litro","volume"),("fahrenheit","temperatura"),("celsius","temperatura")];
    let ach: Vec<&(&str,&str)> = un.iter().filter(|(u,_)| n.contains(u)).collect();
    if ach.len() < 2 { return None; }
    Some((ach[0].0, ach[1].0))
}
pub fn conversao39_antes_clima39(texto: &str) -> bool {
    // correcao39 paridade: conversao explicita (pista quantos/
    // converte) vence o clima; tempo sem pista segue clima.
    // "graus" entre numero e escala nao muda as duas unidades.
    let n = crate::norm(texto);
    if conversao39(texto).is_none() { return false; }
    let pista = ["converte","converter","conversao","quantos","quantas","quanto","equivale"]
        .iter().any(|w| n.contains(w));
    let tempo = ["hoje","amanha","ontem","tempo","previsao","chuva","faz","fazer"]
        .iter().any(|w| n.contains(w));
    pista || !tempo
}
pub fn conceitual_conversao39(texto: &str) -> bool {
    let n = crate::norm(texto);
    (n.contains("o que e") || n.contains("o que significa")) &&
      ["milha","polegada","libra","galao","fahrenheit"].iter().any(|w| n.contains(w))
}
pub fn conversao39_fator_exato(unidade: &str) -> Option<&'static str> {
    // NIST SP 811 Appendix B, fatores exatos
    match unidade { "milha" => Some("1609.344"), "polegada" => Some("0.0254"),
      "libra" => Some("0.45359237"), "galao" => Some("3.785411784"), _ => None }
}

pub fn conceitual_datas40(texto: &str) -> bool {
    let n = crate::norm(texto);
    (n.contains("o que e") || n.contains("o que significa") || n.contains("por que"))
        && n.contains("bissexto")
}
pub fn datas40(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if conceitual_datas40(texto) { return None; }
    if ["fotossintese","cotacao","dolar","saldo","trade","vai chover","vencimento","boleto"]
        .iter().any(|w| n.contains(w)) { return None; }
    let tem_data = (n.chars().filter(|c| *c == '/').count() >= 1
        && n.chars().any(|c| c.is_ascii_digit()))
        || ["janeiro","fevereiro","marco","abril","maio","junho","julho",
            "agosto","setembro","outubro","novembro","dezembro"]
           .iter().any(|m| n.contains(m));
    if !tem_data { return None; }
    if n.contains("quantos anos") || n.contains("nasceu") { return Some("idade"); }
    if n.contains("quantos dias faltam") || n.contains("quantos dias falta") {
        return Some("faltam"); }
    if n.contains("dias depois") || n.contains("dias antes") { return Some("somar_dias"); }
    if n.contains("que dia cai") || n.contains("dia da semana") { return Some("dia_semana"); }
    if n.contains("quantos dias") { return Some("diferenca"); }
    None
}
pub fn datas40_bissexto(ano: i32) -> bool {
    (ano % 4 == 0 && ano % 100 != 0) || ano % 400 == 0
}

pub fn conceitual_feriados41(texto: &str) -> bool {
    let n = crate::norm(texto);
    (n.contains("o que e") || n.contains("o que significa")
        || n.contains("diferenca entre"))
        && (n.contains("ponto facultativo") || n.contains("feriado"))
}
pub fn feriados41(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if conceitual_feriados41(texto) { return None; }
    if ["fotossintese","cotacao","dolar","saldo","trade","vai chover",
        "vencimento","boleto","aniversario"]
        .iter().any(|w| n.contains(w)) { return None; }
    if !["feriado","ponto facultativo","carnaval","corpus christi",
         "sexta-feira santa","paixao de cristo","tiradentes","finados",
         "consciencia negra","natal"].iter().any(|w| n.contains(w)) {
        return None; }
    if n.contains("proximo") && n.contains("feriado") { return Some("proximo"); }
    if n.contains("quais") || n.contains("lista") || n.contains("todos") {
        return Some("lista"); }
    if n.contains("quando") || n.contains("que dia") || n.contains("cai") {
        return Some("quando"); }
    if n.contains("feriado") { return Some("eh_feriado"); }
    None
}
pub fn pascoa41(ano: i32) -> (i32, i32) {
    // computus gregoriano anonimo (Meeus/Jones/Butcher)
    let a = ano % 19; let b = ano / 100; let c = ano % 100;
    let d = b / 4; let e = b % 4; let f = (b + 8) / 25;
    let g = (b - f + 1) / 3; let h = (19 * a + b - d - g + 15) % 30;
    let i = c / 4; let k = c % 4;
    let l = (32 + 2 * e + 2 * i - h - k) % 7;
    let m = (a + 11 * h + 22 * l) / 451;
    ((h + l - 7 * m + 114) / 31, ((h + l - 7 * m + 114) % 31) + 1)
}

pub fn conceitual_porcentagem42(texto: &str) -> bool {
    let n = crate::norm(texto);
    (n.contains("o que e") || n.contains("o que significa")
        || n.contains("diferenca entre"))
        && (n.contains("juros compostos") || n.contains("juros simples")
            || n.contains("porcentagem") || n.contains("desconto"))
}
pub fn porcentagem42(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if conceitual_porcentagem42(texto) { return None; }
    if ["fotossintese","chance de chuva","cotacao","dolar","saldo","trade"]
        .iter().any(|w| n.contains(w)) { return None; }
    if n.contains("juros") || (n.contains("%") && n.contains("ao mes")) {
        return Some(if n.contains("simples") { "juros_simples" }
                    else { "juros_compostos" }); }
    if n.contains("quantos") && (n.contains("%") || n.contains("por cento")) {
        return Some("parte"); }
    if n.contains("desconto") { return Some("desconto"); }
    if n.contains("aumento") { return Some("aumento"); }
    None
}
pub fn porcentagem42_final42(capital: f64, taxa_pct: f64, periodos: i32) -> f64 {
    capital * (1.0 + taxa_pct / 100.0).powi(periodos)
}

pub fn conceitual_financiamento43(texto: &str) -> bool {
    // Correcao bloco43: "O que significa Price e SAC?" exige os
    // dois conceitos, nao so Price. Paridade com o servidor.
    let n = crate::norm(texto);
    let tema = ["tabela price","price","sac",
                "sistema de amortizacao constante",
                "amortizacao constante","prestacao fixa"]
        .iter().any(|w| n.contains(w));
    let pergunta = ["o que e","o que significa","significado de",
                    "diferenca entre","qual a diferenca",
                    "qual e a diferenca","me explica","explica",
                    "como funciona","compara","comparacao",
                    "price e sac","price x sac","price ou sac",
                    "sac e price","sac x price","sac ou price"]
        .iter().any(|w| n.contains(w));
    tema && pergunta
}
pub fn financiamento43_price_sac43(texto: &str) -> Option<&'static str> {
    if conceitual_financiamento43(texto) {
        Some("price_prestacao_fixa_sac_amortizacao_constante")
    } else { None }
}
pub fn financiamento43(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if conceitual_financiamento43(texto) { return None; }
    if ["fotossintese","cotacao","dolar","saldo","trade","desconto"]
        .iter().any(|w| n.contains(w)) { return None; }
    if ["financiar","financiamento","parcela","prestacao","emprestimo"]
        .iter().any(|w| n.contains(w))
        && (n.contains("%") || n.contains("sem juros")) {
        return Some("prestacao_fixa"); }
    None
}
pub fn financiamento43_prestacao43(financiado: f64, taxa_pct: f64, meses: i32) -> f64 {
    let i = taxa_pct / 100.0;
    if i == 0.0 { return financiado / meses as f64; }
    financiado * i / (1.0 - (1.0 + i).powi(-meses))
}

pub fn conceitual_combustivel44(texto: &str) -> bool {
    // Bloco44: regra dos 70% etanol x gasolina (Semil-SP/ANP).
    let n = crate::norm(texto);
    let tema = ["etanol","alcool","gasolina","combustivel","regra dos 70"]
        .iter().any(|w| n.contains(w));
    let pergunta = ["o que e","o que significa","me explica","explica",
                    "como funciona","regra dos 70"]
        .iter().any(|w| n.contains(w));
    tema && pergunta && !n.chars().any(|c| c.is_ascii_digit())
}
pub fn combustivel44(texto: &str) -> Option<&'static str> {
    let n = crate::norm(texto);
    if conceitual_combustivel44(texto) { return None; }
    if ["fotossintese","cotacao","dolar","saldo","trade","desconto","financiar"]
        .iter().any(|w| n.contains(w)) { return None; }
    if ["etanol","alcool","gasolina","combustivel","abastecer"]
        .iter().any(|w| n.contains(w))
        && n.chars().any(|c| c.is_ascii_digit()) {
        return Some("regra70_precos"); }
    None
}
pub fn combustivel44_relacao44(etanol: f64, gasolina: f64) -> f64 {
    etanol / gasolina * 100.0
}
pub fn combustivel44_custo100_44(preco: f64, km_por_litro: f64) -> f64 {
    preco / km_por_litro * 100.0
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

    #[test]
    fn clima33_offset_data_certa() {
        assert_eq!(clima_offset33("vai chover amanhã em Ipatinga?"), Some(1));
        assert_eq!(clima_offset33("clima depois de amanha"), Some(2));
        assert_eq!(clima_offset33("temperatura hoje"), Some(0));
        assert_eq!(clima_offset33("e depois de amanha, como fica?"), Some(2));
        assert_eq!(clima_offset33("e depois de amanha, como fica o tempo em Ipatinga?"), Some(2));
        assert_eq!(clima_offset33("como fica o tempo hoje em Ipatinga?"), Some(0));
        assert_eq!(clima_offset33("me explica fotossintese"), None);
    }

    #[test]
    fn relogio34_offset_fuso_certo() {
        assert_eq!(relogio_offset34("que horas sao agora em Ipatinga?"), Some(0));
        assert_eq!(relogio_offset34("que dia e hoje?"), Some(0));
        assert_eq!(relogio_offset34("amanha e que dia?"), Some(1));
        assert_eq!(relogio_offset34("depois de amanha cai que dia?"), Some(2));
        assert_eq!(relogio_offset34("que data cai daqui a 10 dias?"), Some(10));
        assert_eq!(relogio_offset34("que horas abre a farmacia?"), None);
        assert!(funcionamento34("que horas abre a farmacia?"));
        assert!(!funcionamento34("que horas sao agora em Ipatinga?"));
        assert_eq!(relogio_offset34("como fica o tempo amanha?"), None);
        assert_eq!(relogio_offset34("me explica fotossintese"), None);
    }

    #[test]
    fn calculadora35_conta_explicita() {
        assert!(calculadora35("quanto e 15 por cento de 200?"));
        assert!(calculadora35("(2 + 3) * 4"));
        assert!(calculadora35("vinte mais quinze"));
        assert!(!calculadora35("70% de chance de chuva significa o que?"));
        assert!(conceitual_chuva35("o que significa 70% de chance de chuva?"));
        assert_eq!(clima_offset33("o que significa 70% de chance de chuva?"), None);
        assert_eq!(clima_offset33("vai chover amanha em Ipatinga?"), Some(1));
        assert!(!calculadora35("que horas abre a farmacia?"));
        assert!(!calculadora35("me explica fotossintese"));
    }

    #[test]
    fn cotacao36_dolar_ouro() {
        assert_eq!(cotacao36("qual a cotacao do dolar hoje?"), Some("dolar"));
        assert_eq!(cotacao36("quanto vale a grama do ouro?"), Some("ouro"));
        assert_eq!(cotacao36("roteiro para Ouro Preto"), None);
        assert_eq!(cotacao36("me explica fotossintese"), None);
        assert!(cotacao36_fonte_ouro(true,false,false,false).unwrap().contains("reserva"));
        assert!(cotacao36_fonte_ouro(false,false,true,true).unwrap().contains("BCB PTAX"));
        assert_eq!(cotacao36_fonte_ouro(false,false,false,false), None);
    }

    #[test]
    fn local37_chaveiro_guincho() {
        assert_eq!(local37("chaveiro 24 horas perto de mim"), Some("chaveiro"));
        assert_eq!(local37("guincho em Ipatinga agora"), Some("guincho"));
        assert_eq!(local37("o que significa chaveiro?"), None);
        assert_eq!(conceitual_local37("o que significa chaveiro?"), Some("chaveiro"));
        assert_eq!(conceitual_local37("chaveiro 24 horas em Ipatinga"), None);
        assert_eq!(local37("me explica fotossintese"), None);
        assert!(local37_despacho37("servidor"));
        assert!(local37_despacho37("streamlit"));
        assert!(!local37_despacho37("codespace"));
        assert!(local37_busca37("bing_rss"));
        assert_eq!(local37_dist37(true,false,false), Some("geo_pagina"));
        assert_eq!(local37_dist37(false,true,false), Some("endereco_geocodificado"));
        assert_eq!(local37_dist37(false,false,false), None);
        assert!(!local37_busca37("brave_captcha"));
    }

    #[test]
    fn noticia38_manchete_data_fonte() {
        assert_eq!(noticia38("quais as noticias do bitcoin hoje?"), Some("bitcoin"));
        assert_eq!(noticia38("me conta uma noticia de Ipatinga"), Some("ipatinga"));
        assert_eq!(noticia38("o que significa noticia?"), None);
        assert!(conceitual_noticia38("o que significa manchete?"));
        assert_eq!(noticia38("me explica fotossintese"), None);
        assert!(noticia38_fonte(true,true,true));
        assert!(!noticia38_fonte(true,true,false)); assert!(noticia38_frescor("when:1d",false)); assert!(!noticia38_frescor("hoje",false)); assert!(!noticia38_frescor("when:1d",true));
    }
    #[test]
    fn conversao39_unidades_nist() {
        assert!(conversao39("quantos km sao 10 milhas?").is_some());
        assert!(conversao39("converte 100 fahrenheit para celsius").is_some());
        assert_eq!(conversao39("o que significa milha?"), None);
        assert!(conceitual_conversao39("o que significa libra?"));
        assert_eq!(conversao39("me explica fotossintese"), None);
        assert_eq!(conversao39_fator_exato("milha"), Some("1609.344"));
        assert_eq!(conversao39_fator_exato("libra"), Some("0.45359237"));
        assert!(conversao39_antes_clima39("100 graus fahrenheit sao quantos graus celsius?"));
        assert!(conversao39_antes_clima39("quantos km sao 10 milhas?"));
        assert!(!conversao39_antes_clima39("hoje faz 100 fahrenheit, ontem 37 celsius"));
    }
    #[test]
    fn datas40_calculo_datas() {
        assert_eq!(datas40("quantos dias faltam para 12/06/2027?"), Some("faltam"));
        assert_eq!(datas40("que dia cai 25/12/2027?"), Some("dia_semana"));
        assert_eq!(datas40("quantos anos tem quem nasceu em 10/05/1990?"), Some("idade"));
        assert_eq!(datas40("o que significa ano bissexto?"), None);
        assert!(conceitual_datas40("o que significa ano bissexto?"));
        assert_eq!(datas40("que dia e hoje?"), None);
        assert_eq!(datas40("me explica fotossintese"), None);
        assert!(datas40_bissexto(2028)); assert!(!datas40_bissexto(2100));
        assert!(datas40_bissexto(2000));
    }
    #[test]
    fn feriados41_nacionais() {
        assert_eq!(feriados41("quais sao os feriados de 2027?"), Some("lista"));
        assert_eq!(feriados41("qual o proximo feriado?"), Some("proximo"));
        assert_eq!(feriados41("quando cai o carnaval em 2027?"), Some("quando"));
        assert_eq!(feriados41("o que significa ponto facultativo?"), None);
        assert!(conceitual_feriados41("o que significa ponto facultativo?"));
        assert_eq!(feriados41("me explica fotossintese"), None);
        assert_eq!(pascoa41(2027), (3, 28));
        assert_eq!(pascoa41(2026), (4, 5));
    }
    #[test]
    fn porcentagem42_juros() {
        assert_eq!(porcentagem42("200 reais com 15% de desconto quanto fica?"), Some("desconto"));
        assert_eq!(porcentagem42("1000 reais a 2% ao mes por 12 meses quanto vira?"), Some("juros_compostos"));
        assert_eq!(porcentagem42("50 e quantos % de 200?"), Some("parte"));
        assert_eq!(porcentagem42("o que significa juros compostos?"), None);
        assert!(conceitual_porcentagem42("o que significa juros compostos?"));
        assert_eq!(porcentagem42("me explica fotossintese"), None);
        assert!((porcentagem42_final42(1000.0, 2.0, 12) - 1268.2418).abs() < 0.01);
    }
    #[test]
    fn financiamento43_price() {
        assert_eq!(financiamento43("financiar 1290 reais em 4 parcelas a 1,99% ao mes quanto fica a prestacao?"), Some("prestacao_fixa"));
        assert_eq!(financiamento43("o que significa tabela price?"), None);
        assert!(conceitual_financiamento43("qual a diferenca entre price e sac?"));
        assert!(conceitual_financiamento43("o que significa price e sac?"));
        assert_eq!(financiamento43_price_sac43("o que significa price e sac?"),
                   Some("price_prestacao_fixa_sac_amortizacao_constante"));
        assert_eq!(financiamento43("o que significa price e sac?"), None);
        assert_eq!(financiamento43("me explica fotossintese"), None);
        assert!((financiamento43_prestacao43(1290.0, 1.99, 4) - 338.70).abs() < 0.01);
    }
    #[test]
    fn combustivel44_regra70() {
        assert_eq!(combustivel44("etanol a 4,09 e gasolina a 6,41 qual compensa?"), Some("regra70_precos"));
        assert!(conceitual_combustivel44("me explica a regra dos 70 do etanol e gasolina"));
        assert_eq!(combustivel44("me explica fotossintese"), None);
        assert!((combustivel44_relacao44(4.09, 6.41) - 63.81).abs() < 0.01);
        assert!((combustivel44_custo100_44(4.09, 8.5) - 48.12).abs() < 0.01);
    }

}
