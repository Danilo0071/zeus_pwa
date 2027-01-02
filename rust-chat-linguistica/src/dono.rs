// Bloco 3: dono determinístico fila/lista/TV (decisão tipada).
// Separação por evidência, não por contexto: sinal de hardware
// (sem luzinha/não acende/não liga) = TV quebrada, mesmo após fila
// Spotify; Spotify só entra se o pedido é de aparelho/app.
// Anti-contaminação: pergunta atual nunca é fonte da lista;
// fila idêntica à guardada é duplicata idempotente, não erro.
use crate::contexto::estado;
use crate::json::J;
use crate::{esc, lista_json, norm, sequencia_segmentos};

fn tem(n: &str, pats: &[&str]) -> bool { pats.iter().any(|p| n.contains(p)) }
fn palavra(n: &str, alvos: &[&str]) -> bool {
    n.split(|c: char| !c.is_alphanumeric())
        .any(|p| alvos.contains(&p))
}

fn esc2(s: &str) -> String {
    esc(s).replace('\n', "\\n").replace('\r', "\\r").replace('\t', "\\t")
}
fn saida(tipo: &str, resposta: &str, acao: &str, guardar: bool,
         segmentos: &[String], _falar_texto: &str) -> String {
    format!("{{\"tipo\":\"{}\",\"resposta\":\"{}\",\"acao\":\"{}\",\
             \"fonte\":\"rust-dono\",\"aprendeu\":false,\"falar\":true,\
             \"stream_frases\":true,\"guardar_fila\":{},\"segmentos\":{},\
             \"executar\":{},\"retry_resolver\":{},\"diag_obrigatorio\":{},\
             \"falar_texto\":\"{}\"}}",
            tipo, esc2(resposta), acao, guardar, lista_json(segmentos),
            // bloco21: fila repetida/guardar/estado e intencao de
            // efeito nao executado: servidor reexecuta, nunca replay
            matches!(tipo, "fila_repetida"|"fila_guardar"|"fila_estado"|"fila_toca"),
            // bloco22: fila = efeito pendente: retry resolver 1x
            // (rate limit Spotify) e diag nomeado obrigatorio;
            // guardada sem diag era o vivo b21 (fila_diag20={}).
            if matches!(tipo, "fila_repetida"|"fila_guardar"|"fila_estado"|"fila_toca") {1} else {0},
            matches!(tipo, "fila_repetida"|"fila_guardar"|"fila_estado"|"fila_toca"),
            esc2(resposta)) // bloco15 voz=texto sempre
}

fn fila_resp27(segs: &[String], toca: bool) -> String {
    // bloco27: segmentos vazios nunca viram "nessa ordem: ."
    if segs.is_empty() {
        return "Sua fila segue guardada, Danilo, mas os nomes das \
                faixas nao voltaram do restart; nao vou inventar a \
                lista. Me fala 'toca' que executo a ordem guardada."
            .replace("                ", "");
    }
    if toca {
        format!("Tocando sua fila guardada nessa ordem, Danilo: {}.",
                segs.join(" -> "))
    } else {
        format!("Sua fila segue guardada nessa ordem, Danilo: {}. Me \
                 fala 'toca' que executo essa mesma ordem.",
                segs.join(" -> ")).replace("                 ", "")
    }
}

pub fn dono(texto: &str, contexto: Option<&J>, pendente: bool,
            pendente_texto: &str, lista_rust: bool) -> Option<String> {
    let n = norm(texto);
    let tv = palavra(&n, &["tv", "televisao"]);
    let quebrada = tv && tem(&n, &["sem luzinha", "nem a luzinha",
        "luzinha nao acende", "nao acende", "nao liga", "nem liga",
        "sem energia", "apagada de vez", "queimou", "nao responde",
        "sem sinal de vida", "tela preta", "sem imagem",
        "nao aparece nada", "standby", "desligou e nao volta",
        "nao liga mais", "apagou de vez"]); // bloco15 variantes
    let estado_ctx = estado("", contexto);
    let fila_ctx = estado_ctx.fila.clone();
    let tem_lista = !estado_ctx.itens.is_empty();
    let tem_fila = pendente || !fila_ctx.is_empty();

    // 1) TV quebrada vence contexto Spotify: hardware antes do app.
    if quebrada {
        let mut resp = String::from(
            "Isso e a TV sem energia, Danilo, nao e o Spotify. \
             Faz assim, com calma: 1) confere se o cabo de energia \
             esta firme atras da TV e na tomada; 2) testa a tomada \
             com outro aparelho ou troca a TV de tomada, sem filtro \
             de linha no meio; 3) aperta o botao fisico de ligar na \
             propria TV, nao so o controle; 4) se nao acender nem a \
             luzinha, tira da tomada por 1 minuto e liga de novo. \
             Se continuar sem luzinha, e defeito de energia/fonte: \
             nao abre a TV, leva pra assistencia ou chama um tecnico.");
        if tem_fila {
            resp += " Sua fila do Spotify segue guardada na mesma \
                     ordem; quando a TV voltar, me fala 'toca'.";
        }
        return Some(saida("tv_quebrada", &resp, "tv_quebrada", false, &[],
            &resp)); // bloco13: falar_texto = resposta completa
    }

    // 2) TV/Spotify sem aparelho (sem sinal de hardware).
    if tv && tem(&n, &["spotify", "desligada", "desligado",
                       "nao esta ligada", "nao ta ligada",
                       "sem aparelho", "nenhum aparelho"])
        && !tem(&n, &["depois"]) {
        let mut resp = String::from(
            "Nenhum aparelho do Spotify esta ativo agora, Danilo, \
             porque a TV nao esta ligada nele. Nao toquei nada e nao \
             vou fingir que tocou. Faz assim, com calma: 1) liga a \
             TV; 2) abre o Spotify na TV (ou no celular) e deixa ele \
             aberto; 3) me fala 'toca' aqui.");
        resp += if tem_fila {
            " Sua fila segue guardada nomeada; quando voce falar \
             'toca', executo essa mesma ordem, sem voce precisar \
             repetir os artistas."
        } else {
            " Ai eu toco o que voce pedir, na ordem que voce falar, \
             sem voce precisar abrir mais nada."
        };
        return Some(saida("tv_spotify", &resp, "spotify_tv_desligada",
            false, &[], &resp)); // bloco14: falar = resposta completa
    }

    // 2b) Ambiguidade real: "aparelho nao liga" sem dizer TV nem
    // Spotify nao muta estado nem chuta dono (margem pequena =
    // desambiguar, nao preencher slot pendente).
    if !tv && palavra(&n, &["aparelho"])
        && tem(&n, &["nao liga", "nao acende", "desligado"])
        && !n.contains("spotify") {
        return Some(saida("desambiguar",
            "O aparelho que nao liga e a TV ou o aparelho do Spotify, \
             Danilo? Me diz qual que eu te passo o passo certo, sem \
             mexer na sua fila guardada.",
            "desambiguar_aparelho", false, &[],
            "O aparelho que nao liga e a TV ou o do Spotify, Danilo?"));
    }
    // 2c) Retomada explicita do frame suspenso: "e a fila?"
    if tem_fila && tem(&n, &["e a fila", "minha fila", "fila guardada",
                             "como ta a fila", "como esta a fila"]) {
        let segs = if !fila_ctx.is_empty() { fila_ctx.clone() }
                   else { sequencia_segmentos(pendente_texto) };
        let resp = fila_resp27(&segs, false);
        return Some(saida("fila_estado", &resp,
            "spotify_fila_pendente_v162", false, &segs,
            &resp)); // bloco17 voz=texto, sem afirmar aparelho
    }

    // 2d) Bloco23: "toca" sozinho com fila guardada (historico
    // ou pendente) e intencao executavel tipada; servidor
    // executa a pendente com URIs ou reconstroi do historico.
    // Antes caia no fluxo normal e voltava sem_pendente seco
    // quando a pendente tinha sumido no restart.
    if tem_fila && matches!(n.trim().trim_end_matches(['.','!','?']),
            "toca"|"pode tocar"|"confirma"|"confirmo"|"sim"|"vai") {
        let segs = if !fila_ctx.is_empty() { fila_ctx.clone() }
                   else { sequencia_segmentos(pendente_texto) };
        let resp = fila_resp27(&segs, true);
        return Some(saida("fila_toca", &resp,
            "spotify_fila_pendente_v162", false, &segs, &resp));
    }

    // bloco25 melhoria (internet): referencia explicita resolve
    // dono (dataflow refer/revise); "lista de musicas" e fila,
    // "pendencias" solta com fila+lista desambigua sem mutar
    // (lacuna.tiptreesystems.com/work/task-oriented-dialogue-as-dataflow-synthesis).
    // bloco26: dono explicito nao depende de estado presente;
    // sem pendente apos restart, "lista de musicas" caia em
    // tarefas. Isolamento de contexto por tarefa/dono
    // (weiyuai.cn/docs/blog/local-05-multi-intent-state).
    // bloco28: vivo "lista as musicas da fila" nao casava e
    // caia nas tarefas; dono musical explicito ampliado.
    if tem(&n, &["lista de musicas", "lista de faixas",
            "lista as musicas", "lista as faixas",
            "lista das musicas", "lista das faixas",
            "musicas da fila", "faixas da fila",
            "minhas musicas", "quais faixas", "quais musicas",
            "quais sao as musicas", "quais sao as faixas",
            "nome das musicas", "nomes das faixas",
            "mostra as musicas", "mostra as faixas"]) {
        let segs = if !fila_ctx.is_empty() { fila_ctx.clone() }
                   else { sequencia_segmentos(pendente_texto) };
        let resp = fila_resp27(&segs, false);
        return Some(saida("fila_estado", &resp,
            "spotify_fila_pendente_v162", false, &segs, &resp));
    }
    if tem(&n, &["pendencias", "pendentes"])
        && n.contains("fila") && n.contains("lista") {
        return Some(saida("desambiguar",
            "Pendencias de qual, Danilo: da lista de tarefas ou da fila do Spotify? Me diz o dono que eu respondo sem trocar.",
            "desambiguar_pendencias", false, &[],
            "Pendencias da lista de tarefas ou da fila do Spotify, Danilo?"));
    }

    // 3) Faltantes (bloco 4, lista.rs): fonte e o historico, nunca
    // a pergunta; resposta SEM emenda de fila Spotify. Rollback
    // ZEUS_LISTA_RUST=0 chega como lista_rust=false: dono Python.
    // bloco24: dono explicito vence: "pendencias da fila" nao
    // e lista; "e a lista?" e lista mesmo com fila guardada.
    let pede_lista24 = tem(&n, &["e a lista", "minha lista",
        "como ta a lista", "como esta a lista", "lista guardada"])
        && !tem(&n, &["e a fila", "minha fila"]);
    if lista_rust && (pede_lista24
        || (crate::lista::pede_faltantes(&n)
            && !(n.contains("fila") && !n.contains("lista"))
            && !tem(&n, &["lista de musicas", "lista de faixas",
                          "lista as musicas", "lista as faixas",
                          "musicas da fila", "faixas da fila"]))) {
        if let Some(r) = crate::lista::responder(texto, contexto) {
            // sem projeto e sem itens: fluxo normal, nao fail-closed
            if r.tipo == "lista_sem_itens" && r.estado.projeto.is_empty() {
                return None;
            }
            return Some(saida(&r.tipo, &r.resposta, "lista_contexto",
                              false, &[], &r.resposta.clone()));
        }
    }

    // 4) Fila composta: repetida idempotente ou guardar nomeada.
    let toca = palavra(&n, &["toca", "coloca", "poe", "bota", "solta"])
        // bloco8: "monta/faz/cria fila assim: X depois curtidas"
        // e fila mesmo sem verbo toca (intencao duravel nomeada).
        || (palavra(&n, &["monta", "faz", "cria", "organiza"])
            && n.contains("fila"));
    if toca && n.contains("depois")
        && tem(&n, &["curtidas", "spotify", "musica"])
        && !tem(&n, &["nao toca", "nao coloca", "nao poe", "nao bota"]) {
        let segs = sequencia_segmentos(texto);
        if segs.len() < 2 { return None; }
        let mesma = tem_fila && !tem(&n, &["de novo", "outra vez",
                                            "repete"]) && (
            norm(pendente_texto) == n
            // bloco8: mesma fila com moldura diferente e repetida
            || sequencia_segmentos(pendente_texto).iter()
                   .map(|s| norm(s)).collect::<Vec<_>>()
               == segs.iter().map(|s| norm(s)).collect::<Vec<_>>()
            || (!fila_ctx.is_empty()
                && fila_ctx.iter().map(|s| norm(s)).collect::<Vec<_>>()
                   == segs.iter().map(|s| norm(s)).collect::<Vec<_>>()));
        if mesma {
            let resp = format!(
                "Essa fila ja esta guardada nessa ordem, Danilo: {}. \
                 Nao dupliquei nem troquei nada. Me fala 'toca' que \
                 executo essa mesma ordem.",
                segs.join(" -> "));
            return Some(saida("fila_repetida", &resp,
                "spotify_fila_pendente_v162", false, &segs,
                &resp)); // bloco17 voz=texto
        }
        let resp = format!(
            "Fila guardada, Danilo: {}.\nNenhum aparelho do Spotify \
             esta ativo agora (a TV nao esta ligada nele), entao nao \
             toquei nada. Liga o Spotify na TV ou no celular e me \
             fala 'toca' que executo essa mesma ordem.",
            segs.join(" -> "));
        return Some(saida("fila_guardar", &resp,
            "spotify_fila_pendente_v162", true, &segs,
            "Fila guardada, Danilo. Nenhum aparelho do Spotify esta \
             ativo agora. Liga o Spotify e me fala toca que executo \
             essa mesma ordem."));
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::parse;
    fn ctx(s: &str) -> J { parse(s).unwrap() }
    const FILA: &str = "toca raca negra antiga depois gian e giovani \
                        antiga depois curtidas";
    #[test]
    fn tv_quebrada_apos_fila_nao_vira_spotify() {
        let c = ctx(&format!(
            "{{\"ultimas\":[{{\"de\":\"danilo\",\"texto\":\"{}\"}}]}}", FILA));
        let r = dono("a tv nao liga, nem a luzinha acende, o que eu faco?",
                     Some(&c), true, FILA, true).unwrap();
        assert!(r.contains("\"tipo\":\"tv_quebrada\""), "{}", r);
        assert!(r.contains("tomada") && r.contains("assistencia"));
        assert!(!r.contains("abre o Spotify na TV"));
    }
    #[test]
    fn tv_tela_preta_standby_completa() {
        let r = dono("a tv ficou tela preta, so standby, nao liga mais",
                     None, false, "", true).unwrap();
        assert!(r.contains("\"tipo\":\"tv_quebrada\""), "{}", r);
        assert!(r.contains("assistencia") && r.contains("falar_texto"));
        // voz = texto: falar_texto repete a resposta inteira
        assert_eq!(r.matches("assistencia").count(), 2, "{}", r);
    }
    #[test]
    fn tv_spotify_sem_hardware() {
        let r = dono("a tv esta desligada, o spotify nao toca",
                     None, false, "", true).unwrap();
        assert!(r.contains("\"tipo\":\"tv_spotify\""), "{}", r);
        // bloco14: voz completa, nao resumo curto
        assert!(r.contains("abre o Spotify na TV") && r.contains("falar_texto"), "{}", r);
        assert!(!r.contains("me fala toca que eu executo.\"}"), "{}", r);
    }
    #[test]
    fn lista_faltantes_sem_contaminar_pergunta() {
        let c = ctx("{\"ultimas\":[{\"de\":\"danilo\",\"texto\":\"projeto \
            farol azul, objetivo organizar a oficina. tarefas: revisar \
            a moto; comprar racao; pagar a conta de luz que ja paguei\"}]}");
        let r = dono("o que falta, qual o nome, o objetivo do projeto?",
                     Some(&c), false, "", true).unwrap();
        assert!(r.contains("revisar a moto") && r.contains("comprar racao"), "{}", r);
        assert!(r.contains("fora da pendencia: pagar a conta de luz"), "{}", r);
        assert!(!r.contains("falta, Danilo: qual"), "{}", r);
    }
    #[test]
    fn fila_repetida_idempotente_e_nova_guarda() {
        let r = dono(FILA, None, true, FILA, true).unwrap();
        assert!(r.contains("\"retry_resolver\":1")
                && r.contains("\"diag_obrigatorio\":true"), "{}", r);
        assert!(r.contains("\"tipo\":\"fila_repetida\"")
                && r.contains("\"guardar_fila\":false")
                && r.contains("\"executar\":true"), "{}", r);
        let r2 = dono(FILA, None, false, "", true).unwrap();
        assert!(r2.contains("\"tipo\":\"fila_guardar\"")
                && r2.contains("\"guardar_fila\":true"), "{}", r2);
        // "de novo" explícito não é duplicata: guarda/executa de novo
        let r3 = dono(&format!("{} de novo", FILA), None, true, FILA, true).unwrap();
        assert!(r3.contains("\"tipo\":\"fila_guardar\""), "{}", r3);
    }
    #[test]
    fn fila_plano20_caixa_inativa_e_restrito() {
        let c = ctx("{\"aparelho\":{\"tipo\":\"Speaker\",\"is_active\":false,\"is_restricted\":false}}");
        let r = fila_plano(&c);
        assert!(r.contains("transfer_play_start") && r.contains("start_direto"), "{}", r);
        let c2 = ctx("{\"aparelho\":{\"tipo\":\"TV\",\"is_active\":true,\"is_restricted\":true}}");
        assert!(fila_plano(&c2).contains("aparelho_restrito"));
    }
    #[test]
    fn fora_do_dono_e_none() {
        assert!(dono("qual o clima em ipatinga?", None, false, "", true).is_none());
        assert!(dono("o que falta pra receita de bolo?", None, false, "", true).is_none());
        assert!(dono("nao toca nada depois curtidas", None, false, "", true).is_none());
    }
    #[test]
    fn fila_e_lista_nao_trocam_de_dono() {
        // bloco24: sessao com fila+lista; cada pergunta no seu dono
        let c = ctx(r#"{"ultimas":[
          {"de":"danilo","texto":"toca raca negra antiga depois gian e giovani antiga depois curtidas"},
          {"de":"danilo","texto":"projeto farol azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar racao; pagar conta de luz que ja paguei"}]}"#);
        let r = dono("e a lista?", Some(&c), true,
            "toca raca negra antiga depois curtidas", true).unwrap();
        assert!(r.contains("\"tipo\":\"lista_estado\"")
            && r.contains("revisar a moto")
            && !r.contains("curtidas"), "{}", r);
        let r2 = dono("e a fila?", Some(&c), true,
            "toca raca negra antiga depois gian e giovani antiga depois curtidas",
            true).unwrap();
        assert!(r2.contains("\"tipo\":\"fila_estado\"")
            && r2.contains("curtidas")
            && !r2.contains("revisar a moto"), "{}", r2);
        let r3 = dono("quais as pendencias da fila?", Some(&c), true,
            "toca raca negra antiga depois curtidas", true);
        assert!(r3.map(|x| !x.contains("lista_")).unwrap_or(true));
    }
    #[test]
    fn bloco25_lista_musicas_e_pendencias_ambiguas() {
        let c = ctx(r#"{"ultimas":[
          {"de":"danilo","texto":"toca raca negra antiga depois gian e giovani antiga depois curtidas"},
          {"de":"danilo","texto":"projeto farol azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar racao"}]}"#);
        let r = dono("qual a lista de musicas?", Some(&c), true,
            "toca raca negra antiga depois curtidas", true).unwrap();
        assert!(r.contains("\"tipo\":\"fila_estado\"") && !r.contains("moto"), "{}", r);
        let r2 = dono("quais as pendencias da fila ou da lista?", Some(&c), true,
            "toca raca negra antiga depois curtidas", true).unwrap();
        assert!(r2.contains("\"tipo\":\"desambiguar\""), "{}", r2);
        let r3 = dono("quais as pendencias da lista de tarefas?", Some(&c), true,
            "toca raca negra antiga depois curtidas", true).unwrap();
        assert!(r3.contains("lista_") && r3.contains("revisar a moto"), "{}", r3);
    }
    #[test]
    fn bloco26_lista_musicas_sem_pendente_nao_vira_tarefas() {
        let c = ctx(r#"{"ultimas":[
          {"de":"danilo","texto":"projeto farol azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar racao"}]}"#);
        let r = dono("qual a lista de musicas?", Some(&c), false, "", true).unwrap();
        assert!(r.contains("\"tipo\":\"fila_estado\"") && !r.contains("moto"), "{}", r);
        let r2 = dono("quais as pendencias da fila ou da lista?", Some(&c), false, "", true).unwrap();
        assert!(r2.contains("desambiguar"), "{}", r2);
    }
    #[test]
    fn bloco27_faixas_injetadas_e_vazio_honesto() {
        let c = ctx(r#"{"ultimas":[
          {"de":"danilo","texto":"toca raca negra antiga depois curtidas Faixas: Faixa Um depois Faixa Dois"},
          {"de":"danilo","texto":"projeto farol azul, objetivo organizar a oficina, lista de tarefas: revisar a moto; comprar racao"}]}"#);
        let r = dono("qual a lista de musicas?", Some(&c), true, "", true).unwrap();
        assert!(r.contains("Faixa Um") && r.contains("Faixa Dois")
            && !r.contains("moto"), "{}", r);
        let r2 = dono("e a lista?", Some(&c), true, "", true).unwrap();
        assert!(r2.contains("moto") && !r2.contains("Faixa Um"), "{}", r2);
        let vazio = ctx(r#"{"ultimas":[]}"#);
        let r3 = dono("qual a lista de musicas?", Some(&vazio), false, "", true).unwrap();
        assert!(r3.contains("nomes das") && !r3.contains("ordem: ."), "{}", r3);
    }
    #[test]
    fn toca_sozinho_com_fila_guardada_e_executavel() {
        let c = ctx(&format!(
            "{{\"ultimas\":[{{\"de\":\"danilo\",\"texto\":\"{}\"}}]}}", FILA));
        let r = dono("toca", Some(&c), false, "", true).unwrap();
        assert!(r.contains("\"tipo\":\"fila_toca\""), "{}", r);
        assert!(r.contains("\"executar\":true"), "{}", r);
        assert!(r.contains("\"diag_obrigatorio\":true"), "{}", r);
        // sem fila guardada, "toca" nao inventa pendente
        assert!(dono("toca", None, false, "", true).is_none());
    }
}

// Bloco20: plano de execucao da fila. Spotify oficial: transfer
// play=true garante reproducao no novo aparelho; start aceita
// device_id; ordem entre endpoints nao garantida. Aparelho
// restrito nao aceita controle: nao insiste nele, tenta o proximo.
pub fn fila_plano(pedido: &J) -> String {
    let ap = pedido.get("aparelho");
    let txt = |k: &str| ap.and_then(|a| a.get(k)).map(|v| v.texto())
        .unwrap_or_default();
    let boolv = |k: &str| matches!(ap.and_then(|a| a.get(k)),
        Some(crate::json::J::Bool(true)));
    let tipo = norm(&txt("tipo"));
    let ativo = boolv("is_active");
    let restrito = boolv("is_restricted");
    let estrategias: Vec<String> = if restrito {
        Vec::new()
    } else if ativo {
        vec!["start_direto".into(), "transfer_play_start".into()]
    } else if tipo == "speaker" || tipo == "tv" {
        vec!["transfer_play_start".into(), "start_direto".into(),
             "transfer_sem_play_start".into()]
    } else {
        vec!["start_direto".into(), "transfer_play_start".into(),
             "transfer_sem_play_start".into()]
    };
    format!("{{\"estrategias\":{},\"tentar_candidatos\":true,\
             \"max_candidatos\":3,\"confirmar\":\
             \"is_playing_item_device\",\"motivo\":\"{}\"}}",
        lista_json(&estrategias),
        if restrito { "aparelho_restrito" } else { "ok" })

}
