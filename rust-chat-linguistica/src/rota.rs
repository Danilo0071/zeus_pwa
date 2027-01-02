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
    // Volatil / compra explicita: busca viva manda, sempre.
    let volatil = palavra(&t, &["preco", "precos", "cotacao", "hoje",
        "agora", "link", "links", "fonte", "fontes", "noticia",
        "noticias", "comprar", "compra", "loja", "lojas", "oferta",
        "ofertas", "promocao", "estoque", "entrega", "frete",
        "aluguel", "alugueis", "vaga", "vagas"])
        || has(&t, &["quanto custa", "onde compro", "onde fica",
            "perto de mim", "vale a pena comprar", "melhor preco",
            "r$", "site oficial", "na internet", "no navegador"]);
    // Pedido explicito de pesquisa com objeto volatil tambem.
    let pesquisa_explicita = palavra(&t, &["pesquisa", "pesquisar",
        "busca", "buscar", "procura", "procurar", "compara",
        "comparar", "confere", "conferir"])
        && (volatil || palavras >= 12);
    if volatil {
        return "{\"ordem\":\"pesquisa_primeiro\",\"motivo\":\"volatil_ou_compra\"}".into();
    }
    // Sintoma / situacao conhecida / conceito: ficha primeiro.
    let sintoma = has(&t, &["caindo", "cai toda", "cai toda hora",
        "reiniciando", "reinicia sozinho", "desligando", "travando",
        "nao liga", "nao funciona", "parou de funcionar", "sem sinal",
        "encostando", "maquininha", "madrugada", "sintoma",
        "o que faco", "o que eu faco", "como resolvo", "como resolver",
        "primeiro teste", "primeira coisa", "o que verificar",
        "o que confiro", "o que testar"])
        || palavra(&t, &["pix", "farmacia", "drogaria", "roteador"]);
    let conceito = has(&t, &["o que e", "o que significa",
        "como funciona", "me explica", "pra que serve",
        "qual a diferenca", "diferenca entre"]);
    // sintoma vence verbo de busca solto (captura do bloco10);
    // pesquisa explicita sem sintoma/volatil segue busca.
    if sintoma || conceito {
        return format!("{{\"ordem\":\"memoria_primeiro\",\"motivo\":\"{}\"}}",
            esc(if sintoma { "sintoma_ou_situacao" } else { "conceito" }));
    }
    if pesquisa_explicita {
        return "{\"ordem\":\"pesquisa_primeiro\",\"motivo\":\"pesquisa_explicita\"}".into();
    }
    "{\"ordem\":\"normal\",\"motivo\":\"sem_sinal\"}".into()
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
    #[test] fn normal_sem_sinal() {
        assert!(ordem("beleza, fechou").contains("\"normal\""));
        assert!(ordem("toca Raca Negra antiga depois curtidas").contains("\"normal\""));
    }
}
