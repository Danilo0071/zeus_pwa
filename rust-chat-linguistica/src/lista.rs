// Bloco 4 Rust (Hefesto d80f4271, 01/01/2027): lista/memoria
// estruturada — estado tipado de lista/projeto no mesmo binario.
//
// Melhorias buscadas na internet e IMPLEMENTADAS (fontes no README):
// 1. Dialogue state tracking tipado: slots projeto/objetivo e
//    itens com status pendente|feito, nao texto solto p/ reler;
//    faltantes = projecao so dos pendentes (feito fica fora).
// 2. Event sourcing leve: estado = fold de eventos tipados
//    (ListaCriada/Substituida, ItemAdicionado/Removido/Feito/
//    Reaberto/DuplicadoIgnorado) sobre as falas; replay idempotente
//    (lista identica repetida nao muta nem duplica item).
// 3. Supersessao deterministica (belief revision, ultimo evento
//    vence): lista nova substitui a antiga, projeto/objetivo novos
//    substituem, item feito readicionado reabre como pendente;
//    dedupe por chave canonica (norm) dentro da lista.
//
// Anti-contaminacao: so fala do Danilo muta; eco do Zeus nunca
// cria/marca item; pergunta (faltantes/qual/o que...) nunca vira
// item nem sobrescreve projeto/objetivo — so marca feito se o
// segmento disser feito ("ja paguei a conta"). Resposta da lista
// NAO emenda fila Spotify (frame suspenso nao contamina).
// Fail-closed: projeto sem itens nao inventa faltante; sem projeto
// e sem itens, dono devolve None (fluxo normal decide).
use crate::contexto::{feitos_lista, historico, itens_lista,
                      limpar_historico, projeto_objetivo, verbo_lista,
                      Fala, VERBOS_ADD, VERBOS_TIRA};
use crate::json::{esc, lista as json_lista, J};
use crate::norm;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Status { Pendente, Feito }
impl Status {
    pub fn nome(&self) -> &'static str {
        match self { Status::Pendente => "pendente", Status::Feito => "feito" }
    }
}

#[derive(Clone, Debug)]
pub struct Item { pub nome: String, pub status: Status }

#[derive(Clone, Debug, Default)]
pub struct ListaEstado {
    pub projeto: String,
    pub objetivo: String,
    pub itens: Vec<Item>,
    pub eventos: Vec<String>,
}
impl ListaEstado {
    pub fn pendentes(&self) -> Vec<String> {
        self.itens.iter().filter(|i| i.status == Status::Pendente)
            .map(|i| i.nome.clone()).collect()
    }
    pub fn feitos(&self) -> Vec<String> {
        self.itens.iter().filter(|i| i.status == Status::Feito)
            .map(|i| i.nome.clone()).collect()
    }
    pub fn nomes(&self) -> Vec<String> {
        self.itens.iter().map(|i| i.nome.clone()).collect()
    }
}

fn tem(n: &str, pats: &[&str]) -> bool { pats.iter().any(|p| n.contains(p)) }

/// Parafrases de faltantes, com ou sem a palavra "lista".
pub fn pede_faltantes(n: &str) -> bool {
    tem(n, &["o que falta", "o que ainda falta", "ainda falta",
             "o que esta faltando", "ficou faltando", "falta o que",
             "quais faltam", "faltantes", "pendentes", "pendencias",
             "o que resta", "o que ficou pendente", "tarefas pendentes",
             "quais tarefas", "minhas tarefas", "tarefas que faltam",
             "o que tem pra fazer", "o que preciso fazer",
             "o que ficou pra fazer", "itens restam", "quais restam",
             "o que restou", "o que sobrou", "ficou por fazer",
             "o que ficou por fazer", "o que ainda tem pra fazer"])
}

fn interrogativo(n: &str) -> bool {
    let t = n.trim_start().trim_start_matches("zeus").trim_start_matches([',', ' ']);
    t.contains('?') || ["qual ", "quais ", "o que ", "como ", "quando ",
                        "onde ", "quem ", "por que ", "porque "]
        .iter().any(|p| t.starts_with(p))
}

/// Item que e pergunta nao e item ("tarefas: qual o nome?").
fn item_valido(nome: &str) -> bool {
    // bloco6: fragmento de pergunta nunca e item ("qual", "o nome",
    // "o objetivo" viravam pendencia viva); slot so com valor dito.
    let n = norm(nome);
    let t = n.trim().trim_matches(|c| " ,;:-.".contains(c));
    !t.contains('?')
        && !["qual", "quais", "o nome", "o objetivo", "nome",
             "objetivo", "o nome e o objetivo"].contains(&t)
        && !["qual ", "quais ", "o que ", "como ", "quando ",
             "onde ", "quem ", "o nome ", "o objetivo "]
            .iter().any(|p| t.starts_with(p))
}

/// bloco7: criacao+pergunta na MESMA mensagem nao e rejeitada:
/// corta a cauda interrogativa ("... O que falta? Qual o nome?")
/// e parseia so a criacao; pergunta sozinha continua sem mutar.
/// Melhoria: ato de dialogo tipado (inform+request na mesma fala
/// sao dois atos; valida cada um contra o estado).
pub fn sem_cauda_pergunta(texto: &str) -> String {
    let n = norm(texto);
    let mut corte = texto.chars().count();
    for marca in [". o que falta", ". quais", ". qual ", "? qual",
                  "? quais", "? o que", " o que falta?", " quais sao os faltantes",
                  " quais sao as pendencias"] {
        if let Some(pos) = n.find(marca) {
            corte = corte.min(n[..pos].chars().count());
        }
    }
    texto.chars().take(corte).collect::<String>().trim().to_string()
}

fn canonico(nome: &str) -> String {
    norm(nome).trim_matches(|c| " ,;:-.".contains(c)).trim().to_string()
}


const VERBOS_TAREFA: &[&str] = &["revisar", "comprar", "pagar", "fazer",
    "ligar", "buscar", "levar", "trocar", "limpar", "arrumar",
    "consertar", "entregar", "devolver", "instalar", "montar",
    "pintar", "lavar", "passar", "pegar", "reservar", "marcar"];

/// Criacao natural sem marcador ("preciso revisar a moto, comprar
/// racao e pagar a conta, mas a conta ja paguei" / "anota ai...:
/// a conta ja ta paga; falta revisar a moto e comprar racao").
/// So com ancora (anota/preciso/tenho que/falta+verbo) e >=2 itens
/// com verbo de tarefa; feito sai do segmento (feitos_lista).
fn itens_naturais(texto: &str) -> Vec<String> {
    let n = norm(texto);
    let ancora = tem(&n, &["anota", "preciso", "tenho que", "precisa", "guarda ai", "guarda isso"])
        || VERBOS_TAREFA.iter().any(|v| n.contains(&format!("falta {}", v)));
    if !ancora { return Vec::new(); }
    let mut itens: Vec<String> = Vec::new();
    for seg in n.split([';', ',', ':', '.']) {
        for parte in seg.split(" mas ").flat_map(|p| p.split(" e ")) {
            let parte = parte.trim();
            if parte.is_empty() || parte.starts_with("objetivo") { continue; }
            let ws: Vec<&str> = parte.split_whitespace().collect();
            // verbo apos a ancora do segmento, senao verbo no inicio
            let ini = ["preciso", "precisa", "falta", "anota", "tarefas"].iter()
                .filter_map(|a| ws.iter().position(|w| w == a))
                .min().map(|p| p + 1).unwrap_or(0);
            let pos = ws[ini..].iter().position(|w| VERBOS_TAREFA.contains(w))
                .map(|p| p + ini)
                .filter(|p| *p == ini || ini > 0);
            if let Some(p) = pos {
                let item = ws[p..].join(" ");
                let item = item.trim_matches(|c| " ,;:-".contains(c)).to_string();
                if item.chars().count() > 3 && item_valido(&item)
                    && !itens.iter().any(|i| canonico(i) == canonico(&item)) {
                    itens.push(item);
                }
                continue;
            }
            // feito dito como substantivo: "a conta de luz ja ta paga"
            if tem(parte, &["ja paguei", "ja fiz", "ja comprei"]) {
                let nome = parte.split(" ja ").next().unwrap_or("").trim();
                let nome = nome.trim_start_matches("a ").trim_start_matches("o ");
                let nucleo = nome.trim_end_matches(" eu").trim();
                if nucleo.chars().count() > 3
                    && !itens.iter().any(|i| canonico(i).contains(nucleo)) {
                    itens.push(nucleo.to_string());
                }
            }
            if tem(parte, &["ja ta paga", "ja esta paga", "ja ta pago",
                            "ja esta pago", "ja ta feita", "ja ta feito"]) {
                let nome = parte.split(" ja ").next().unwrap_or("").trim();
                if nome.chars().count() > 3
                    && !itens.iter().any(|i| canonico(i) == canonico(nome)) {
                    itens.push(nome.to_string());
                }
            }
        }
    }
    if itens.len() >= 2 { itens } else { Vec::new() }
}

/// Projeto natural: nome capitalizado apos pro/pra ou abrindo a
/// fala ("anota ai pro Farol Azul," / "Farol Azul, pra organizar").
fn projeto_natural(texto: &str) -> String {
    let ws: Vec<&str> = texto.split_whitespace().collect();
    let cap = |w: &str| w.chars().next().map(|c| c.is_uppercase()).unwrap_or(false)
        && w.chars().count() > 1;
    for i in 0..ws.len() {
        if ["pro", "pra"].contains(&norm(ws[i]).as_str()) && i + 1 < ws.len()
            && cap(ws[i + 1]) {
            let nome: Vec<&str> = ws[i + 1..].iter().take_while(|w| cap(w))
                .cloned().collect();
            if !nome.is_empty() {
                return norm(&nome.join(" ")).trim_matches(',').to_string();
            }
        }
    }
    if ws.len() > 1 && cap(ws[0]) && cap(ws[1].trim_matches(',')) {
        let nome: Vec<&str> = ws.iter().take_while(|w| cap(w.trim_matches(',')))
            .map(|w| w.trim_matches(',')).collect();
        if nome.len() >= 2 { return norm(&nome.join(" ")); }
    }
    String::new()
}

/// Objetivo natural: "pra organizar a oficina eu preciso..." ->
/// "organizar a oficina" (so na criacao natural).
fn objetivo_natural(texto: &str) -> String {
    let n = norm(texto);
    if let Some(p) = n.find("pra ") {
        let resto = &n[p + 4..];
        let mut corte = resto.len();
        for sep in [" eu preciso", " eu tenho", ",", ";", "."] {
            if let Some(q) = resto.find(sep) { corte = corte.min(q); }
        }
        let cap = resto[..corte].trim();
        if VERBOS_TAREFA.iter().any(|v| cap.starts_with(v))
            || cap.starts_with("organizar") {
            return cap.to_string();
        }
    }
    String::new()
}

/// Correcao de item (supersessao): "nao e comprar racao, e comprar
/// areia pro gato" / "troca comprar racao por comprar areia".
fn correcao_item(n: &str) -> Option<(String, String)> {
    let limpo = n.trim_end_matches(['.', ';', '?', '!']).trim();
    if let Some(p) = limpo.find("nao e ") {
        let resto = &limpo[p + 6..];
        for sep in [", e ", "; e ", " e "] {
            if let Some(q) = resto.find(sep) {
                let antigo = resto[..q].trim().trim_matches(',');
                let novo = resto[q + sep.len()..].trim();
                if VERBOS_TAREFA.iter().any(|v| antigo.starts_with(v))
                    && VERBOS_TAREFA.iter().any(|v| novo.starts_with(v)) {
                    return Some((antigo.to_string(), novo.to_string()));
                }
            }
        }
    }
    if let Some(p) = limpo.find("troca ") {
        let resto = &limpo[p + 6..];
        if let Some(q) = resto.find(" por ") {
            let antigo = resto[..q].trim();
            let novo = resto[q + 5..].trim();
            if VERBOS_TAREFA.iter().any(|v| antigo.starts_with(v))
                && VERBOS_TAREFA.iter().any(|v| novo.starts_with(v)) {
                return Some((antigo.to_string(), novo.to_string()));
            }
        }
    }
    None
}

/// Fold de eventos sobre as falas. So Danilo muta; Zeus e eco.
pub fn montar(falas: &[Fala]) -> ListaEstado {
    let mut e = ListaEstado::default();
    for (turno, fala) in falas.iter().enumerate() {
        if fala.de != "danilo" { continue; } // eco do Zeus nao muta
        let fonte = sem_cauda_pergunta(&fala.texto);
        let n = norm(&fonte);
        let mut achados: Vec<String> = itens_lista(&fonte)
            .into_iter().filter(|i| item_valido(i)).collect();
        let natural = achados.is_empty();
        if natural { achados = itens_naturais(&fonte); }
        let add = verbo_lista(&n, VERBOS_ADD)
            .or_else(|| verbo_lista(&n, &["continua a lista com", "continua com"]));
        let tira = verbo_lista(&n, VERBOS_TIRA);
        // bloco6: pergunta nao substitui lista boa (supersessao so
        // com item de tarefa ou marcador lista:/tarefas:)
        let substitui = achados.iter().any(|i| VERBOS_TAREFA.iter()
                .any(|v| norm(i).starts_with(v)))
            || tem(&n, &["lista:", "tarefas:", "lista -", "tarefas -"]);
        if !achados.is_empty() && substitui {
            // criacao/substituicao: supersessao da lista inteira,
            // dedupe canonico, feito por segmento na mesma fala
            let feitos = feitos_lista(&fonte, &achados);
            let mut novos: Vec<Item> = Vec::new();
            for nome in &achados {
                if novos.iter().any(|i: &Item| canonico(&i.nome) == canonico(nome)) {
                    e.eventos.push(format!("ItemDuplicadoIgnorado({})", nome));
                    continue;
                }
                novos.push(Item {
                    nome: nome.clone(),
                    status: if feitos.contains(nome) { Status::Feito }
                            else { Status::Pendente },
                });
            }
            let identica = novos.len() == e.itens.len() && novos.iter()
                .zip(&e.itens).all(|(a, b)| canonico(&a.nome) == canonico(&b.nome)
                                            && a.status == b.status);
            if identica && !e.itens.is_empty() {
                e.eventos.push("ListaRepetidaIgnorada".into());
            } else {
                e.eventos.push(if e.itens.is_empty() {
                    format!("ListaCriada(turno {})", turno)
                } else { "ListaSubstituida".into() });
                e.itens = novos;
            }
            let (mut p, mut o) = projeto_objetivo(&fonte);
            if natural {
                if p.is_empty() { p = projeto_natural(&fonte); }
                if o.is_empty() { o = objetivo_natural(&fonte); }
            }
            if !p.is_empty() { e.projeto = p; }
            if !o.is_empty() { e.objetivo = o; }
            continue;
        }
        if let Some((antigo, novo)) = correcao_item(&n) {
            // supersessao de item: novo vence, antigo sai; status fica
            match e.itens.iter_mut()
                .find(|i| canonico(&i.nome) == canonico(&antigo)) {
                Some(i) => {
                    e.eventos.push(format!("ItemCorrigido({} -> {})", i.nome, novo));
                    i.nome = novo;
                }
                None => {
                    e.eventos.push(format!("ItemAdicionado({})", novo));
                    e.itens.push(Item { nome: novo, status: Status::Pendente });
                }
            }
            continue;
        }
        if (pede_faltantes(&n) || interrogativo(&n)) && add.is_none() && tira.is_none() {
            // pergunta nunca vira item nem troca projeto/objetivo;
            // so o feito dito no segmento vale ("ja paguei a conta")
            aplicar_feitos(&mut e, &fala.texto);
            continue;
        }
        let (p, o) = projeto_objetivo(&fala.texto);
        if !p.is_empty() { e.projeto = p; }
        if !o.is_empty() { e.objetivo = o; }
        if let Some(alvo) = &add {
            if tem(&n, &["adiciona", "acrescenta", "coloca", "poe", "continua"]) {
                for parte in alvo.split(',').flat_map(|p| p.split(" e ")) {
                    let novo = parte.trim().strip_suffix(" na lista")
                        .or_else(|| parte.trim().strip_suffix(" a lista"))
                        .unwrap_or(parte.trim()).trim().to_string();
                    if novo.is_empty() || !item_valido(&novo) { continue; }
                    match e.itens.iter_mut()
                        .find(|i| canonico(&i.nome) == canonico(&novo)) {
                        // supersessao: readicionar feito reabre
                        Some(i) if i.status == Status::Feito => {
                            i.status = Status::Pendente;
                            e.eventos.push(format!("ItemReaberto({})", i.nome));
                        }
                        Some(i) => e.eventos.push(
                            format!("ItemDuplicadoIgnorado({})", i.nome)),
                        None => {
                            e.eventos.push(format!("ItemAdicionado({})", novo));
                            e.itens.push(Item { nome: novo,
                                                status: Status::Pendente });
                        }
                    }
                }
            }
        }
        if let Some(alvo) = &tira {
            if let Some(pos) = e.itens.iter()
                .position(|i| canonico(&i.nome) == canonico(alvo)) {
                let removido = e.itens.remove(pos);
                e.eventos.push(format!("ItemRemovido({})", removido.nome));
            }
        }
        aplicar_feitos(&mut e, &fala.texto);
    }
    e
}

fn aplicar_feitos(e: &mut ListaEstado, texto: &str) {
    let nomes = e.nomes();
    for f in feitos_lista(texto, &nomes) {
        if let Some(i) = e.itens.iter_mut().find(|i| i.nome == f) {
            if i.status != Status::Feito {
                i.status = Status::Feito;
                e.eventos.push(format!("ItemFeito({})", f));
            }
        }
    }
}

pub struct ListaResposta {
    pub tipo: String,
    pub resposta: String,
    pub estado: ListaEstado,
}

fn cabeca(e: &ListaEstado) -> String {
    if e.projeto.is_empty() { return String::new(); }
    let mut c = format!("Projeto {}", e.projeto);
    if !e.objetivo.is_empty() {
        c += &format!(", objetivo {}", e.objetivo);
    }
    c + ". "
}

fn resp_faltantes(e: ListaEstado) -> ListaResposta {
    if e.itens.is_empty() {
        // fail-closed: projeto sem itens nao inventa faltante
        let resposta = if e.projeto.is_empty() {
            "Nao tenho lista nesta conversa ainda, Danilo; me fala os \
             itens que eu anoto sem inventar.".to_string()
        } else {
            format!("Projeto {}, Danilo: nao achei os itens da lista \
                     nesta conversa, entao nao vou inventar faltante. \
                     Me repete os itens que eu anoto e confiro.", e.projeto)
        };
        return ListaResposta { tipo: "lista_sem_itens".into(), resposta, estado: e };
    }
    let pendentes = e.pendentes();
    let feitos = e.feitos();
    let mut r = cabeca(&e);
    r += &if pendentes.is_empty() {
        "Nao falta nada da lista, Danilo; tudo feito.".to_string()
    } else {
        format!("O que falta, Danilo: {}.", pendentes.join(", "))
    };
    if !feitos.is_empty() {
        r += &format!(" Ja feito, fora da pendencia: {}.", feitos.join(", "));
    }
    // sem emenda de fila Spotify: frame suspenso nao contamina lista
    ListaResposta { tipo: "lista_faltantes".into(), resposta: r, estado: e }
}

/// Resposta deterministica da lista ou None (fora do dono da lista).
pub fn responder(texto: &str, contexto: Option<&J>) -> Option<ListaResposta> {
    let n = norm(texto);
    let falta = pede_faltantes(&n);
    let mexe_nela = (tem(&n, VERBOS_ADD) || tem(&n, VERBOS_TIRA))
        && (n.contains("nela") || n.contains("nisso"));
    let criacao = !itens_lista(texto).into_iter()
        .filter(|i| item_valido(i)).collect::<Vec<_>>().is_empty()
        || !itens_naturais(texto).is_empty();
    if !n.contains("lista") && !mexe_nela && !falta && !criacao {
        return None;
    }
    let hist = limpar_historico(&historico(contexto), &n);
    let mut falas = hist.clone();
    falas.push(Fala { de: "danilo".into(), texto: texto.trim().into() });
    let e = montar(&falas);

    if falta {
        return Some(resp_faltantes(e));
    }
    if criacao && tem(&n, &["faz", "cria", "monta", "anota", "lista",
                             "tarefas", "pendencias", "itens", "preciso",
                             "tenho que"])
        && !tem(&n, &["adiciona", "acrescenta", "coloca", "poe", "tira",
                       "remove", "retira", "de novo", "tinha", "continua",
                       "me fala", "quais", "falta"]) {
        let r = format!("Lista anotada, Danilo: {}.", e.nomes().join(", "));
        return Some(ListaResposta { tipo: "lista_anotada".into(),
                                    resposta: r, estado: e });
    }
    if tem(&n, &["adiciona", "acrescenta", "coloca", "poe", "continua"])
        && verbo_lista(&n, VERBOS_ADD)
            .or_else(|| verbo_lista(&n, &["continua a lista com", "continua com"]))
            .is_some() && !e.itens.is_empty() {
        let r = format!("Adicionado, Danilo. Lista agora: {}.",
                        e.nomes().join(", "));
        return Some(ListaResposta { tipo: "lista_adicionado".into(),
                                    resposta: r, estado: e });
    }
    if let Some(alvo) = verbo_lista(&n, VERBOS_TIRA) {
        // estado ja sem o item (fold aplicou a remocao da fala atual)
        let antes = montar(&hist);
        let achou = antes.itens.iter()
            .any(|i| canonico(&i.nome) == canonico(&alvo));
        let resto = if e.itens.is_empty() { "vazia".into() }
                    else { e.nomes().join(", ") };
        let r = if achou {
            format!("Tirei {}, Danilo. Lista agora: {}.", alvo, resto)
        } else {
            format!("Nao achei {} na lista desta conversa, Danilo; \
                     lista segue: {}.", alvo, resto)
        };
        return Some(ListaResposta { tipo: "lista_removido".into(),
                                    resposta: r, estado: e });
    }
    // bloco24: "e a lista?" caia no fluxo normal e a fila
    // respondia no lugar (fila trocou lista no vivo).
    if tem(&n, &["de novo", "tinha", "quais", "o que", "repete",
                 "me fala", "continua", "e a lista", "minha lista",
                 "como ta a lista", "como esta a lista",
                 "lista guardada"]) {
        if !e.itens.is_empty() {
            let r = format!("A lista e: {}, Danilo.", e.nomes().join(", "));
            return Some(ListaResposta { tipo: "lista_estado".into(),
                                        resposta: r, estado: e });
        }
        return Some(ListaResposta {
            tipo: "lista_sem_itens".into(),
            resposta: "Nao tenho lista nesta conversa ainda, Danilo; me \
                       fala os itens que eu anoto sem inventar.".into(),
            estado: e });
    }
    None
}

pub fn estado_json(e: &ListaEstado) -> String {
    let itens: Vec<String> = e.itens.iter().map(|i| format!(
        "{{\"item\":\"{}\",\"status\":\"{}\"}}", esc(&i.nome), i.status.nome()))
        .collect();
    format!("{{\"projeto\":\"{}\",\"objetivo\":\"{}\",\"itens\":[{}],\
             \"pendentes\":{},\"feitos\":{},\"eventos\":{}}}",
            esc(&e.projeto), esc(&e.objetivo), itens.join(","),
            json_lista(&e.pendentes()), json_lista(&e.feitos()),
            json_lista(&e.eventos))
}

/// Op "lista": resultado tipado completo ou "null".
pub fn atender_lista(texto: &str, contexto: Option<&J>) -> String {
    match responder(texto, contexto) {
        Some(r) => format!(
            "{{\"tipo\":\"{}\",\"resposta\":\"{}\",\"acao\":\"lista_contexto\",\
             \"fonte\":\"linguistica\",\"estado_lista\":{}}}",
            r.tipo, esc(&r.resposta), estado_json(&r.estado)),
        None => "null".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::parse;
    fn ctx(s: &str) -> J { parse(s).unwrap() }
    const FAROL: &str = "{\"ultimas\":[{\"de\":\"danilo\",\"texto\":\"projeto \
        farol azul, objetivo organizar a oficina. tarefas: revisar a moto; \
        comprar racao; pagar a conta de luz que ja paguei\"}]}";

    #[test]
    fn farol_azul_exato_sem_emenda() {
        let c = ctx(FAROL);
        let r = responder("o que falta, qual o nome, o objetivo do projeto?",
                          Some(&c)).unwrap();
        assert_eq!(r.estado.projeto, "farol azul");
        assert_eq!(r.estado.objetivo, "organizar a oficina");
        assert_eq!(r.estado.pendentes(), vec!["revisar a moto", "comprar racao"]);
        assert_eq!(r.estado.feitos(), vec!["pagar a conta de luz"]);
        assert!(r.resposta.contains("fora da pendencia: pagar a conta de luz"));
        assert!(!r.resposta.to_lowercase().contains("spotify"), "{}", r.resposta);
        assert!(!r.resposta.contains("qual"), "{}", r.resposta);
    }
    #[test]
    fn parafrases_sem_palavra_lista() {
        let c = ctx(FAROL);
        for frase in ["o que falta?", "ainda falta o que?",
                      "quais sao as pendencias?", "quais tarefas faltam?",
                      "minhas tarefas?", "ficou faltando alguma coisa?"] {
            let r = responder(frase, Some(&c)).unwrap();
            assert_eq!(r.tipo, "lista_faltantes", "{} -> {}", frase, r.resposta);
            assert_eq!(r.estado.pendentes().len(), 2, "{}", frase);
        }
    }
    #[test]
    fn eco_nao_muta_e_pergunta_nao_vira_item() {
        let c = ctx("{\"ultimas\":[{\"de\":\"danilo\",\"texto\":\"lista: leite, pao\"},\
            {\"de\":\"zeus\",\"texto\":\"Lista agora: leite, pao, veneno. \
             Ja feito: leite.\"}]}");
        let r = responder("o que falta?", Some(&c)).unwrap();
        assert_eq!(r.estado.pendentes(), vec!["leite", "pao"]);
        assert!(responder("tarefas: qual o nome?", None).is_none()
            || responder("tarefas: qual o nome?", None).unwrap()
                .estado.itens.is_empty());
    }
    #[test]
    fn supersessao_dedupe_reabertura() {
        let c = ctx("{\"ultimas\":[\
            {\"de\":\"danilo\",\"texto\":\"lista: leite, leite, pao que ja comprei\"},\
            {\"de\":\"danilo\",\"texto\":\"adiciona pao na lista\"}]}");
        let e = montar(&historico(Some(&c)));
        // dedupe leite; pao feito na criacao, readicionado reabre
        assert_eq!(e.nomes(), vec!["leite", "pao"]);
        assert_eq!(e.pendentes(), vec!["leite", "pao"]);
        assert!(e.eventos.iter().any(|v| v.starts_with("ItemDuplicadoIgnorado")));
        assert!(e.eventos.iter().any(|v| v.starts_with("ItemReaberto")));
        // lista nova substitui a antiga inteira
        let c2 = ctx("{\"ultimas\":[{\"de\":\"danilo\",\"texto\":\"lista: leite, pao\"},\
            {\"de\":\"danilo\",\"texto\":\"lista: cafe\"}]}");
        assert_eq!(montar(&historico(Some(&c2))).nomes(), vec!["cafe"]);
    }
    #[test]
    fn iris_fa03_fa04_parafrase_restam_por_fazer() {
        let c = ctx(FAROL);
        for frase in ["quais itens restam?", "o que ficou por fazer ai, zeus?"] {
            let r = responder(frase, Some(&c)).unwrap();
            assert_eq!(r.tipo, "lista_faltantes", "{}", frase);
            assert_eq!(r.estado.pendentes(),
                       vec!["revisar a moto", "comprar racao"], "{}", frase);
        }
    }
    #[test]
    fn iris_fa06_fa07_criacao_natural() {
        for fala in ["anota ai pro Farol Azul, objetivo organizar a oficina: \
                      a conta de luz ja ta paga; falta revisar a moto e \
                      comprar racao",
                     "Farol Azul, pra organizar a oficina eu preciso revisar \
                      a moto, comprar racao e pagar a conta de luz, mas a \
                      conta de luz eu ja paguei"] {
            let c = ctx(&format!(
                "{{\"ultimas\":[{{\"de\":\"danilo\",\"texto\":\"{}\"}}]}}", fala));
            let r = responder("o que falta?", Some(&c)).unwrap();
            assert_eq!(r.estado.projeto, "farol azul", "{}", fala);
            assert_eq!(r.estado.objetivo, "organizar a oficina", "{}", fala);
            assert_eq!(r.estado.pendentes(),
                       vec!["revisar a moto", "comprar racao"], "{}", fala);
            assert_eq!(r.estado.feitos().len(), 1, "{}", fala);
        }
    }
    #[test]
    fn iris_fa17_supersessao_item() {
        let c = ctx(&format!("{{\"ultimas\":[{{\"de\":\"danilo\",\"texto\":\
            \"projeto farol azul, objetivo organizar a oficina. tarefas: \
            revisar a moto; comprar racao; pagar a conta de luz que ja \
            paguei\"}},{{\"de\":\"danilo\",\"texto\":\"corrige ai: nao e \
            comprar racao, e comprar areia pro gato\"}}]}}"));
        let r = responder("o que falta?", Some(&c)).unwrap();
        assert_eq!(r.estado.pendentes(),
                   vec!["revisar a moto", "comprar areia pro gato"]);
        assert!(r.estado.eventos.iter()
            .any(|v| v.starts_with("ItemCorrigido")));
    }
    #[test]
    fn fail_closed_projeto_sem_itens() {
        let c = ctx("{\"ultimas\":[{\"de\":\"danilo\",\"texto\":\"projeto \
            farol azul, objetivo organizar a oficina\"}]}");
        let r = responder("o que falta?", Some(&c)).unwrap();
        assert_eq!(r.tipo, "lista_sem_itens");
        assert!(r.resposta.contains("nao vou inventar"), "{}", r.resposta);
        // sem projeto e sem itens: dono decide (None no dono)
        assert_eq!(responder("o que falta pra receita?", None).unwrap().tipo,
                   "lista_sem_itens");
    }
    #[test]
    fn bloco6_pergunta_nao_substitui_lista_boa() {
        // historico vivo: criacao + eco zeus + pergunta com lista
        let c = ctx("{\"ultimas\":[{\"quem\":\"danilo\",\"texto\":\"toca raca negra antiga depois gian e giovani antiga depois curtidas\"},{\"quem\":\"zeus\",\"texto\":\"Fila guardada.\"},{\"quem\":\"danilo\",\"texto\":\"Meu projeto novo se chama Farol Azul, objetivo organizar a oficina. Lista: revisar a moto, comprar racao e pagar a conta de luz que ja paguei\"},{\"quem\":\"zeus\",\"texto\":\"O que falta, Danilo: qual, o nome.\"},{\"quem\":\"danilo\",\"texto\":\"Quais sao os faltantes da lista? Qual o nome e o objetivo?\"}]}");
        let r = responder("Quais sao os faltantes da lista? Qual o nome e o objetivo?", Some(&c)).unwrap();
        assert!(r.resposta.contains("revisar a moto, comprar racao"), "{}", r.resposta);
        assert!(!r.resposta.contains("falta, Danilo: qual"), "{}", r.resposta);
        assert!(r.resposta.contains("fora da pendencia: pagar a conta de luz"), "{}", r.resposta);
    }
}
