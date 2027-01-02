// Bloco10: ordem de rota memoria x pesquisa/compra.
// Sintoma: parafrase de situacao ja fichada (roteador caindo,
// pix encostando, remedio madrugada) era capturada pela rota
// pesquisa/compra (_pedido_pesquisa_longo + deterministico)
// ANTES de _proc_buscar; ficha guardada nunca era consultada.
// Melhoria buscada: rotear por volatilidade x custo do erro —
// estavel/sintoma conhecido = memoria validada primeiro;
// volatil (preco/hoje/link/fonte/noticia) ou compra explicita
// = busca viva primeiro, ficha nunca responde preco velho
// (agentopsweekly.com/posts/when-should-an-agent-search-the-
// web-instead-of-answering-from-memory; search gating:
// checar estado guardado antes da rede, TTL honesto —
// cloudtechweekly.com/posts/web-search-integration-patterns-
// for-persistent-agents).
// Decisao tipada: memoria_primeiro | pesquisa_primeiro | normal.
// memoria_primeiro NAO veta pesquisa: miss da ficha segue o
// fluxo normal (pesquisa continua possivel na mesma fala).
use crate::json::esc;

fn has(t: &str, pats: &[&str]) -> bool { pats.iter().any(|p| t.contains(p)) }
fn palavra(t: &str, pats: &[&str]) -> bool {
    t.split(|c: char| !c.is_alphanumeric())
        .any(|w| pats.contains(&w))
}

pub fn ordem(texto: &str) -> String {
    let t = crate::norm(texto);
    let palavras = t.split_whitespace().count();
    // Bloco11: intencao mista decomposta. Volatil FORTE (preco/
    // link/onde comprar/noticia datada/comparar preco-modelo) =
    // busca viva. Noticia/compara/compra soltos sao fracos: nao
    // capturam sintoma ja fichado antes da ficha (captura viva).
    let volatil_forte = palavra(&t, &["preco", "precos", "cotacao",
        "link", "links", "oferta", "ofertas", "promocao", "estoque",
        "frete", "aluguel", "alugueis"])
        || has(&t, &["quanto custa", "onde compro", "onde comprar",
            "perto de mim", "vale a pena comprar", "melhor preco",
            "r$", "site oficial", "noticia de hoje", "noticias de hoje",
            "ultimas noticias", "manchete", "o que aconteceu",
            "compara preco", "comparar preco", "compara os precos",
            "onde fica a loja"]);
    // bloco12: comparacao generica nao e volatil forte; sintoma
    // com "qual o melhor/compara" consulta ficha primeiro.
    let comparacao = has(&t, &["qual o melhor", "qual melhor",
        "compara com", "comparando com", "comparacao"]);
    let volatil_fraco = palavra(&t, &["hoje", "agora", "fonte",
        "fontes", "noticia", "noticias", "comprar", "compra",
        "loja", "lojas", "entrega", "vaga", "vagas"]);
    let pesquisa_explicita = palavra(&t, &["pesquisa", "pesquisar",
        "busca", "buscar", "procura", "procurar", "compara",
        "comparar", "confere", "conferir"])
        && (volatil_forte || volatil_fraco || palavras >= 12);
    // Sintoma / situacao conhecida / conceito: ficha primeiro.
    let sintoma = has(&t, &["caindo", "cai toda", "cai toda hora",
        "reiniciando", "reinicia sozinho", "desligando", "travando",
        "nao liga", "nao funciona", "parou de funcionar", "sem sinal",
        "encostando", "maquininha", "madrugada", "sintoma",
        "internet cai", "wifi cai", "wi-fi cai", "sinal some",
        "sinal cai", "nao passou", "nao aprovou", "acabou o remedio",
        "sem internet", "fica sem sinal", "desconectando",
        "o que faco", "o que eu faco", "como resolvo", "como resolver",
        "primeiro teste", "primeira coisa", "o que verificar",
        "o que confiro", "o que testar"])
        || palavra(&t, &["pix", "farmacia", "drogaria", "roteador"]);
    let conceito = has(&t, &["o que e", "o que significa",
        "como funciona", "me explica", "pra que serve",
        "qual a diferenca", "diferenca entre"]);
    // bloco19: sintoma de rede com diagnostico vence cauda
    // noticia/comparacao; preco/link seguem pesquisa.
    let rede19 = has(&t, &["roteador","modem","internet","wi-fi","wifi","sinal"])
        && has(&t, &["cai","caindo","reinicia","reiniciando","desliga","desconectando","sem sinal","oscilando","instavel"])
        && has(&t, &["confiro","conferir","testar","verificar","primeiro","resolvo","resolver","trocar","toda noite","sozinho"]);
    let compra19 = palavra(&t, &["preco","precos","link","links","oferta","ofertas"])
        || has(&t, &["quanto custa","onde comprar","onde compro","melhor preco"]);
    if rede19 && !compra19 {
        return "{\"ordem\":\"memoria_primeiro\",\"motivo\":\"sintoma_rede19\"}".into();
    }
    if volatil_forte {
        return "{\"ordem\":\"pesquisa_primeiro\",\"motivo\":\"volatil_forte\"}".into();
    }
    let _ = comparacao; // comparacao sozinha nao captura sintoma
    // sintoma vence noticia/compara/compra fracos e verbo solto;
    // miss da ficha segue fluxo normal (noticia/pesquisa inclusas).
    if sintoma || conceito {
        return format!("{{\"ordem\":\"memoria_primeiro\",\"motivo\":\"{}\"}}",
            esc(if sintoma { "sintoma_ou_situacao" } else { "conceito" }));
    }
    if volatil_fraco || pesquisa_explicita {
        return "{\"ordem\":\"pesquisa_primeiro\",\"motivo\":\"volatil_ou_pesquisa\"}".into();
    }
    "{\"ordem\":\"normal\",\"motivo\":\"sem_sinal\"}".into()
}

/// Bloco11 gate de evidencia da compra (citation gate): preco
/// afirmado precisa resolver numa fonte com URL na resposta;
/// faltou um dos dois = parcial honesto, nunca completo.
pub fn gate_compra(texto: &str, resposta: &str) -> String {
    let t = crate::norm(texto);
    let compra = palavra(&t, &["comprar", "compra", "preco", "precos",
        "loja", "oferta", "promocao", "aluguel", "anuncio", "anuncios",
        "roteador", "imovel", "betania", "bethania", "vagalume"])
        || has(&t, &["quanto custa",
        "onde compro", "melhor preco", "vale a pena comprar"]);
    let r = resposta.to_lowercase();
    let tem_preco = r.contains("r$") && r.chars().any(|c| c.is_ascii_digit());
    let tem_fonte = r.contains("http://") || r.contains("https://");
    // bloco31: preco e link do MESMO anuncio (linha do preco ou a
    // seguinte); preco solto + link de outro anuncio nao completa.
    // bloco31 correcao: preco truncado "r$ 2..." e link de
    // noticia/busca nao completam anuncio.
    fn preco_completo(l: &str) -> bool {
        let mut resto = l;
        while let Some(i) = resto.find("r$") {
            let depois = resto[i + 2..].trim_start();
            let digitos: String = depois.chars()
                .take_while(|c| c.is_ascii_digit() || *c == '.' || *c == ',')
                .collect();
            let fim = &depois[digitos.len()..];
            let n = digitos.chars().filter(|c| c.is_ascii_digit()).count();
            if n >= 2 && !fim.starts_with("...") && !fim.starts_with("\u{2026}") {
                return true;
            }
            resto = &resto[i + 2..];
        }
        false
    }
    fn link_direto(l: &str) -> bool {
        l.contains("http") && !l.contains("news.google")
            && !l.contains("google.com/search") && !l.contains("/search?")
            && !l.contains("g1.globo") && !l.contains("/noticias/")
    }
    let linhas: Vec<&str> = r.lines().collect();
    let junto = linhas.iter().enumerate().any(|(i, l)| {
        preco_completo(l)
            && (link_direto(l) || linhas.get(i + 1)
                .map(|n| link_direto(n)).unwrap_or(false))
    });
    let completo = !compra || (tem_preco && tem_fonte && junto);
    let mut faltando: Vec<&str> = vec![];
    if compra && !tem_preco { faltando.push("\"preco\""); }
    if compra && !tem_fonte { faltando.push("\"fonte\""); }
    if compra && !junto { faltando.push("\"anuncio_preco_link\""); }
    format!("{{\"compra\":{},\"tem_preco\":{},\"tem_fonte\":{},\"completo\":{},\"faltando\":[{}]}}",
        compra, tem_preco, tem_fonte, completo, faltando.join(","))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn sintoma_antes_da_compra() {
        // parafrase sintoma longa com verbo de busca: ficha primeiro
        assert!(ordem("meu roteador wifi fica caindo e reiniciando toda hora, \
            procura ai o que eu confiro primeiro antes de trocar o aparelho")
            .contains("memoria_primeiro"));
        assert!(ordem("pix encostando o celular na maquininha, o que faco se roubarem")
            .contains("memoria_primeiro"));
        assert!(ordem("me explica esse pagamento instantaneo").contains("memoria_primeiro"));
    }
    #[test] fn volatil_e_compra_pesquisa_primeiro() {
        assert!(ordem("pesquisa roteador wifi 6 preco link onde comprar")
            .contains("pesquisa_primeiro"));
        assert!(ordem("quanto custa um roteador wifi 6 hoje").contains("pesquisa_primeiro"));
        assert!(ordem("compara preco de fone bluetooth com fonte").contains("pesquisa_primeiro"));
        assert!(ordem("noticia de hoje sobre o pix").contains("pesquisa_primeiro"));
    }
    #[test] fn sintoma_vence_noticia_comparacao_fracas() {
        assert!(ordem("meu roteador fica caindo e reiniciando, vi uma noticia             comparando com outro aparelho, o que eu confiro primeiro")
            .contains("memoria_primeiro"));
        assert!(ordem("pix encostando na maquininha, compara com a noticia             que saiu, o que faco se roubarem").contains("memoria_primeiro"));
        // volatil forte segue pesquisa mesmo com sintoma
        assert!(ordem("roteador caindo, compara preco de um novo com link onde comprar")
            .contains("pesquisa_primeiro"));
        assert!(ordem("noticia de hoje sobre pix").contains("pesquisa_primeiro"));
    }
    #[test] fn gate_compra_preco_fonte() {
        let g = gate_compra("onde comprar roteador wifi 6", "Recomendo o modelo X.");
        assert!(g.contains("\"completo\":false") && g.contains("preco") && g.contains("fonte"));
        let g = gate_compra("onde comprar roteador", "Sai por R$ 299. Fontes: https://loja.exemplo/x");
        assert!(g.contains("\"completo\":true"));
        // bloco31: preco solto + link de outro anuncio = parcial
        let g = gate_compra("aluguel casa preco link",
            "Achei por R$ 1.200.\nFontes:\n- outro\n  https://portal.exemplo/9");
        assert!(g.contains("\"completo\":false") && g.contains("anuncio_preco_link"));
        let g = gate_compra("aluguel casa preco link",
            "- Casa Betania | R$ 1.200 (conferido em portal.exemplo)\n  https://portal.exemplo/1");
        assert!(g.contains("\"completo\":true"));
        assert!(gate_compra("o que e pix", "Pagamento instantaneo.").contains("\"compra\":false"));
        // bloco31 correcao: truncado/noticia nao completa
        let g = gate_compra("preco roteador",
            "- Roteador | R$ 2... (news.google.com)\n  https://news.google.com/rss/abc");
        assert!(g.contains("\"completo\":false") && g.contains("anuncio_preco_link"));
        let g = gate_compra("aluguel betania ipatinga",
            "- Kitnet Bethania | R$ 600 (chavesnamao.com.br)\n  https://www.chavesnamao.com.br/imovel/x-RS600/id-1/");
        assert!(g.contains("\"completo\":true"));
    }
    #[test] fn sintoma_rede_sem_roteador() {
        assert!(ordem("meu wi-fi fica sem sinal toda noite, vi noticia de hoje comparando aparelhos, o que confiro primeiro antes de trocar")
            .contains("memoria_primeiro"));
        assert!(ordem("internet cai, quanto custa um roteador novo com link")
            .contains("pesquisa_primeiro"));
    }
    #[test] fn normal_sem_sinal() {
        assert!(ordem("beleza, fechou").contains("\"normal\""));
        assert!(ordem("toca Raca Negra antiga depois curtidas").contains("\"normal\""));
    }
}
