// Persistência de nomes da fila 29-30 NO PROCESSO RUST (restos
// 0-44): canonização, merge rico/pobre, serialização e validação
// do estado são daqui; Python só lê/grava os bytes devolvidos
// (arquivo pendente, documento da sessão, entidade por URI) e
// faz o IO do store/Spotify. Nome não vive separado da URI:
// restart não executa sem nome nem perde nome p/ registro pobre.
use crate::json::{parse, serializar, J};
use crate::norm;

fn txt(v: Option<&J>) -> String { v.map(|x| x.texto()).unwrap_or_default() }
fn obj(v: Option<&J>) -> J {
    match v { Some(J::Obj(_)) => v.unwrap().clone(), _ => J::obj_vazio() }
}
fn arr(v: Option<&J>) -> Vec<J> {
    v.and_then(|x| x.as_arr()).cloned().unwrap_or_default()
}
fn textos(v: Option<&J>) -> Vec<String> {
    arr(v).iter().map(|x| x.texto()).collect()
}
fn vazio(v: &J) -> bool {
    matches!(v, J::Null) || (matches!(v, J::Str(s) if s.is_empty()))
        || (matches!(v, J::Arr(a) if a.is_empty()))
        || (matches!(v, J::Obj(o) if o.is_empty()))
}
fn artista_txt(v: Option<&J>) -> String {
    match v {
        Some(J::Arr(a)) => a.iter().filter(|x| x.verdade()).map(|x| {
            if matches!(x, J::Obj(_)) { txt(x.get("name")) }
            else { x.texto() }
        }).collect::<Vec<_>>().join(", "),
        Some(J::Obj(_)) => txt(v.unwrap().get("name")),
        _ => txt(v),
    }
}
fn nome_de(v: Option<&J>) -> String {
    match v {
        Some(J::Obj(_)) => {
            let n = txt(v.unwrap().get("nome"));
            if n.is_empty() { txt(v.unwrap().get("name")) } else { n }
        }
        _ => txt(v),
    }
}

// ---------- SHA-256 (chave da entidade por URI, sem crate) ----------
pub fn sha256_hex(dados: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b,
        0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
        0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7,
        0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
        0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152,
        0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
        0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819,
        0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
        0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
        0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
    let mut h: [u32; 8] = [0x6a09e667, 0xbb67ae85, 0x3c6ef372,
        0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut msg = dados.to_vec();
    let bits = (dados.len() as u64) * 8;
    msg.push(0x80);
    while msg.len() % 64 != 56 { msg.push(0); }
    msg.extend_from_slice(&bits.to_be_bytes());
    for bloco in msg.chunks(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes(
                [bloco[i * 4], bloco[i * 4 + 1],
                 bloco[i * 4 + 2], bloco[i * 4 + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18)
                ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19)
                ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11)
                ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch)
                .wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13)
                ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g; g = f; f = e;
            e = d.wrapping_add(t1);
            d = c; c = b; b = a;
            a = t1.wrapping_add(t2);
        }
        h = [h[0].wrapping_add(a), h[1].wrapping_add(b),
             h[2].wrapping_add(c), h[3].wrapping_add(d),
             h[4].wrapping_add(e), h[5].wrapping_add(f),
             h[6].wrapping_add(g), h[7].wrapping_add(hh)];
    }
    h.iter().map(|x| format!("{:08x}", x)).collect()
}
pub fn entidade_chave(uri: &str) -> String {
    format!("memoria/entidades_spotify/{}.json",
            &sha256_hex(uri.as_bytes())[..32])
}

// ---------- canonização da fila (era _fila25_canonica) ----------
struct Faixa { uri: String, nome: String, artista: String }
fn add_faixa(faixas: &mut Vec<Faixa>, uri: &str, nome: &str,
             artista: &str) {
    let uri = uri.trim();
    if uri.is_empty() { return; }
    for f in faixas.iter_mut() {
        if f.uri == uri {
            if !nome.is_empty() && f.nome.is_empty() {
                f.nome = nome.to_string();
            }
            if !artista.is_empty() && f.artista.is_empty() {
                f.artista = artista.to_string();
            }
            return;
        }
    }
    faixas.push(Faixa { uri: uri.into(), nome: nome.into(),
                        artista: artista.into() });
}
fn norm30(x: &str) -> String {
    let mut out = String::new();
    for c in x.to_lowercase().chars() {
        if c.is_ascii_alphanumeric() { out.push(c); }
        else if !out.ends_with(' ') && !out.is_empty() { out.push(' '); }
    }
    out.trim().to_string()
}
fn segmentos_texto(texto: &str) -> Vec<String> {
    let seg = match texto.split_once(':') {
        Some((_, resto)) => resto, None => texto,
    };
    let mut partes: Vec<String> = Vec::new();
    for pedaco in seg.split(';') {
        // separa também por " depois "
        let mut resto = pedaco;
        loop {
            match norm(resto).find(" depois ") {
                Some(pos) => {
                    // posição em bytes do norm == original p/ ASCII;
                    // acento antes pode deslocar: busca no original
                    let pos_orig = resto.to_lowercase()
                        .find(" depois ").unwrap_or(pos);
                    partes.push(resto[..pos_orig].to_string());
                    resto = &resto[pos_orig + " depois ".len()..];
                }
                None => { partes.push(resto.to_string()); break; }
            }
        }
    }
    partes.iter().map(|x| {
        let mut s = x.trim().trim_matches(|c| c == ' ' || c == '.')
            .to_string();
        // tira verbo de pedido do início ("toca", "monta uma fila"...)
        loop {
            let n = norm(&s);
            let mut tirou = false;
            for verbo in ["zeus, ", "zeus ", "toca ", "coloca ", "poe ",
                          "bota ", "solta ", "monta ", "faz ", "cria ",
                          "organiza "] {
                if n.starts_with(verbo) {
                    // corta o mesmo nº de palavras do original
                    let palavras = verbo.split_whitespace().count();
                    let mut resto = s.as_str();
                    for _ in 0..palavras {
                        resto = resto.trim_start();
                        resto = resto.split_once(char::is_whitespace)
                            .map(|(_, r)| r).unwrap_or("");
                    }
                    s = resto.trim().to_string();
                    tirou = true;
                    break;
                }
            }
            if !tirou { break; }
            let n = norm(&s);
            for molde in ["pra mim ", "no spotify ", "uma fila ",
                          "a fila ", "fila "] {
                if n.starts_with(molde) {
                    let palavras = molde.split_whitespace().count();
                    let mut resto = s.as_str();
                    for _ in 0..palavras {
                        resto = resto.trim_start();
                        resto = resto.split_once(char::is_whitespace)
                            .map(|(_, r)| r).unwrap_or("");
                    }
                    s = resto.trim().to_string();
                    break;
                }
            }
        }
        s.trim().trim_matches(|c| c == ' ' || c == '.').to_string()
    }).filter(|s| !s.is_empty()).collect()
}
pub fn canonica(pend_in: &J) -> J {
    let mut pend = obj(Some(pend_in));
    let mut val = obj(pend.get("validacao"));
    let res = obj(pend.get("resolucao"));
    let mut faixas: Vec<Faixa> = Vec::new();
    for fonte in [pend.get("faixas"), val.get("faixas"),
                  val.get("faixas_nomeadas")] {
        for f in arr(fonte) {
            if matches!(f, J::Obj(_)) {
                add_faixa(&mut faixas, &txt(f.get("uri")),
                    &{
                        let n = txt(f.get("nome"));
                        if n.is_empty() { txt(f.get("titulo")) } else { n }
                    },
                    &artista_txt(f.get("artista")
                        .or_else(|| f.get("artistas"))));
            }
        }
    }
    for tr in arr(res.get("trechos")) {
        for f in arr(tr.get("faixas")) {
            if matches!(f, J::Obj(_)) {
                add_faixa(&mut faixas, &txt(f.get("uri")),
                    &{
                        let n = txt(f.get("nome"));
                        if n.is_empty() { txt(f.get("titulo")) } else { n }
                    },
                    &artista_txt(f.get("artista")
                        .or_else(|| f.get("artistas"))));
            }
        }
    }
    // nomes em chaves paralelas do resolver (bloco26)
    let mut fontes_nome: Vec<J> = vec![pend.clone(), val.clone(),
                                       res.clone(),
                                       obj(res.get("validacao"))];
    for fonte in &fontes_nome {
        let por_uri = fonte.get("nome_por_uri")
            .or_else(|| fonte.get("nomes_por_uri"));
        if let Some(J::Obj(pares)) = por_uri {
            for (uri, nome) in pares {
                add_faixa(&mut faixas, uri, &nome_de(Some(nome)),
                          &artista_txt(nome.get("artista")));
            }
        }
        for chave in ["tracks", "items", "musicas", "faixas_nomeadas"] {
            for f in arr(fonte.get(chave)) {
                if matches!(f, J::Obj(_)) {
                    let uri = {
                        let u = txt(f.get("uri"));
                        if u.is_empty() { txt(f.get("id")) } else { u }
                    };
                    let nome = ["nome", "name", "titulo", "title"]
                        .iter().map(|k| txt(f.get(k)))
                        .find(|n| !n.is_empty()).unwrap_or_default();
                    add_faixa(&mut faixas, &uri, &nome,
                        &artista_txt(f.get("artista")
                            .or_else(|| f.get("artist"))));
                }
            }
        }
    }
    // nomes no texto numerado da resposta (bloco27)
    let mut nomes_resp: Vec<String> = Vec::new();
    for fonte in &fontes_nome {
        let resp = txt(fonte.get("resposta"));
        if resp.is_empty() { continue; }
        let achados: Vec<String> = resp.lines().filter_map(|linha| {
            let l = linha.trim_start();
            let (num, resto) = l.split_once(") ")?;
            if num.chars().all(|c| c.is_ascii_digit())
                && !num.is_empty() {
                Some(resto.trim().to_string())
            } else { None }
        }).collect();
        if !achados.is_empty() { nomes_resp = achados; break; }
    }
    let mut nomes: Vec<String> = Vec::new();
    for fonte in &fontes_nome {
        for chave in ["nomes", "titulos", "faixas_nomes",
                      "nomes_faixas"] {
            let v = textos(fonte.get(chave));
            if !v.is_empty() { nomes = v; break; }
        }
        if !nomes.is_empty() { break; }
    }
    // confirmação viva fora do numerado (bloco29)
    if nomes_resp.is_empty() {
        for fonte in &fontes_nome {
            let resp = txt(fonte.get("resposta"));
            if let Some(pos) = resp.find("Fila guardada") {
                if let Some(dois) = resp[pos..].find(':') {
                    let resto = &resp[pos + dois + 1..];
                    let trecho = resto.split(['.', '\n']).next()
                        .unwrap_or("").trim();
                    if trecho.contains(';') || trecho.contains(" - ") {
                        nomes_resp = trecho.split(';').flat_map(|p| {
                            p.split(" depois ")
                                .map(|x| x.trim().to_string())
                                .collect::<Vec<_>>()
                        }).filter(|x| !x.is_empty()).collect();
                        break;
                    }
                }
            }
        }
    }
    for fonte in &fontes_nome {
        for f in arr(fonte.get("faixas_nomeadas")) {
            if let J::Str(s) = f {
                let s = s.trim().to_string();
                if !s.is_empty() && !nomes.contains(&s) {
                    nomes.push(s);
                }
            }
        }
    }
    if nomes_resp.len() > nomes.iter().filter(|x| !x.is_empty()).count() {
        nomes = nomes_resp;
    }
    let uris_ordem: Vec<String> = {
        let u = textos(pend.get("uris"));
        let u = if u.is_empty() { textos(val.get("uris")) } else { u };
        if u.is_empty() { textos(res.get("uris")) } else { u }
    };
    // segmentos do texto menos faltantes realinham (bloco30)
    let nomes_uteis = nomes.iter().filter(|x| !x.is_empty()).count();
    if nomes_uteis < uris_ordem.len().max(1)
        || (uris_ordem.is_empty() && nomes_uteis == 0) {
        let texto = txt(pend.get("texto"));
        let mut segs = segmentos_texto(&texto);
        let mut faltantes: Vec<String> = Vec::new();
        for f in arr(pend.get("faltantes"))
            .into_iter().chain(arr(val.get("faltantes"))) {
            faltantes.push(if matches!(f, J::Obj(_)) {
                ["rotulo", "termo", "nome"].iter()
                    .map(|k| txt(f.get(k)))
                    .find(|n| !n.is_empty()).unwrap_or_default()
            } else { f.texto() });
        }
        let resp = txt(val.get("resposta"));
        let resp_n = norm(&resp);
        for marca in ["faltou ", "nao achei "] {
            let mut resto = resp_n.as_str();
            while let Some(pos) = resto.find(marca) {
                let depois = &resto[pos + marca.len()..];
                let trecho = depois.split(['.', ';', '\n']).next()
                    .unwrap_or("").trim();
                if !trecho.is_empty() {
                    faltantes.push(trecho.to_string());
                }
                resto = depois;
            }
        }
        segs.retain(|x| {
            let nx = norm30(x);
            let artista = norm30(x.rsplit(" - ").next().unwrap_or(""));
            !faltantes.iter().any(|f| {
                let nf = norm30(f);
                !nf.is_empty() && (nf.contains(&nx) || nx.contains(&nf)
                    || (!artista.is_empty() && nf.contains(&artista)))
            })
        });
        if !uris_ordem.is_empty() && segs.len() == uris_ordem.len() {
            nomes = segs;
        } else if uris_ordem.is_empty() && !segs.is_empty()
            && segs.len() > nomes_uteis {
            nomes = segs;
        }
    }
    for (i, uri) in uris_ordem.iter().enumerate() {
        add_faixa(&mut faixas, uri,
                  nomes.get(i).map(|s| s.as_str()).unwrap_or(""), "");
    }
    if !uris_ordem.is_empty() {
        faixas.sort_by_key(|f| uris_ordem.iter()
            .position(|u| u == &f.uri).unwrap_or(usize::MAX));
    }
    let faixas_j: Vec<J> = faixas.iter().map(|f| {
        let mut o = J::obj_vazio();
        o.set("uri", J::Str(f.uri.clone()));
        o.set("nome", J::Str(f.nome.clone()));
        o.set("artista", J::Str(f.artista.clone()));
        o
    }).collect();
    let uris: Vec<String> = faixas.iter().map(|f| f.uri.clone()).collect();
    let nomes_finais: Vec<String> = if faixas.is_empty() {
        nomes.iter().filter(|x| !x.is_empty()).cloned().collect()
    } else {
        faixas.iter().map(|f| f.nome.clone()).collect()
    };
    pend.set("faixas", J::Arr(faixas_j.clone()));
    pend.set("uris", J::de_textos(&uris));
    pend.set("nomes", J::de_textos(&nomes_finais));
    pend.set("nomes_completos", J::Bool(
        !faixas.is_empty() && faixas.iter().all(|f| !f.nome.is_empty())));
    val.set("faixas", J::Arr(faixas_j));
    val.set("uris", J::de_textos(&uris));
    val.set("nomes", J::de_textos(&nomes_finais));
    pend.set("validacao", val);
    pend.set("schema", J::Num(30.0));
    pend.set("dono_estado", J::Str("fila_spotify".into()));
    let versao = pend.get("versao").and_then(|v| v.num())
        .unwrap_or(0.0).max(30.0);
    pend.set("versao", J::Num(versao));
    fontes_nome.clear();
    pend
}
fn validar_canonica(pend: &J) -> (bool, Vec<String>) {
    let mut erros: Vec<String> = Vec::new();
    if pend.get("schema").and_then(|v| v.num()) != Some(30.0) {
        erros.push("schema_diferente_30".into());
    }
    let uris = textos(pend.get("uris"));
    let faixas = arr(pend.get("faixas"));
    let faixas_uris: Vec<String> = faixas.iter()
        .map(|f| txt(f.get("uri"))).collect();
    if uris != faixas_uris {
        erros.push("uris_fora_da_ordem_das_faixas".into());
    }
    let nomes = textos(pend.get("nomes"));
    if !faixas.is_empty() && nomes.len() != faixas.len() {
        erros.push("nomes_desalinhados_das_faixas".into());
    }
    (erros.is_empty(), erros)
}

// pendente enriquecida antes de guardar (era _fila30_pendente)
fn pendente30(pedido: &J) -> J {
    let mut val = obj(pedido.get("validacao"));
    let res = obj(pedido.get("resolucao"));
    let mut achadas: Vec<Faixa> = Vec::new();
    let add = |f: &J, achadas: &mut Vec<Faixa>| {
        if !matches!(f, J::Obj(_)) { return; }
        let mut uri = txt(f.get("uri")).trim().to_string();
        if uri.is_empty() && !txt(f.get("id")).is_empty() {
            uri = format!("spotify:track:{}", txt(f.get("id")).trim());
        }
        if uri.is_empty() { return; }
        let nome = ["nome", "titulo", "name", "title"].iter()
            .map(|k| txt(f.get(k))).find(|n| !n.is_empty())
            .unwrap_or_default();
        let artista = artista_txt(
            f.get("artista").or_else(|| f.get("artistas"))
                .or_else(|| f.get("artist"))
                .or_else(|| f.get("artists")));
        add_faixa(achadas, &uri, &nome, &artista);
    };
    for f in arr(pedido.get("faixas")) { add(&f, &mut achadas); }
    for fonte in [val.get("faixas"), val.get("faixas_nomeadas"),
                  res.get("faixas"), res.get("tracks"),
                  res.get("items")] {
        for f in arr(fonte) { add(&f, &mut achadas); }
    }
    for tr in arr(res.get("trechos")) {
        for f in arr(tr.get("faixas")).into_iter()
            .chain(arr(tr.get("tracks"))) {
            add(&f, &mut achadas);
        }
    }
    if !achadas.is_empty() {
        let faixas_j: Vec<J> = achadas.iter().map(|f| {
            let mut o = J::obj_vazio();
            o.set("uri", J::Str(f.uri.clone()));
            o.set("nome", J::Str(f.nome.clone()));
            o.set("artista", J::Str(f.artista.clone()));
            o
        }).collect();
        val.set("faixas", J::Arr(faixas_j));
        if textos(val.get("uris")).is_empty() {
            val.set("uris", J::de_textos(&achadas.iter()
                .map(|f| f.uri.clone()).collect::<Vec<_>>()));
        }
        if textos(val.get("nomes")).iter().all(|n| n.is_empty()) {
            val.set("nomes", J::de_textos(&achadas.iter()
                .map(|f| f.nome.clone()).collect::<Vec<_>>()));
        }
    }
    let mut pend = J::obj_vazio();
    pend.set("validacao", val.clone());
    let uris = {
        let u = textos(val.get("uris"));
        if u.is_empty() {
            achadas.iter().map(|f| f.uri.clone()).collect()
        } else { u }
    };
    pend.set("uris", J::de_textos(&uris));
    pend.set("texto", J::Str(txt(pedido.get("texto"))));
    pend.set("plano", pedido.get("plano").cloned()
        .unwrap_or(J::obj_vazio()));
    pend.set("resolucao", res);
    pend.set("faixas", J::Arr(achadas.iter().map(|f| {
        let mut o = J::obj_vazio();
        o.set("uri", J::Str(f.uri.clone()));
        o.set("nome", J::Str(f.nome.clone()));
        o.set("artista", J::Str(f.artista.clone()));
        o
    }).collect()));
    pend.set("atualizado_em", pedido.get("agora").cloned()
        .unwrap_or(J::Num(0.0)));
    if let Some(tocou) = pedido.get("tocou") {
        if !matches!(tocou, J::Null) {
            pend.set("tocou", J::Bool(tocou.verdade()));
        }
    }
    canonica(&pend)
}

// merge rico/pobre de pendentes (era _pendente_merge23)
fn rico(base: &J, novo: &J) -> J {
    let mut fund = obj(Some(base));
    if let J::Obj(pares) = novo {
        for (k, v) in pares {
            if vazio(v) { continue; }
            if ["validacao", "resolucao", "plano"].contains(&k.as_str())
                && matches!(v, J::Obj(_))
                && matches!(fund.get(k), Some(J::Obj(_))) {
                let mut sub = obj(fund.get(k));
                if let J::Obj(sub_pares) = v {
                    for (a, b) in sub_pares {
                        if !vazio(b) { sub.set(a, b.clone()); }
                    }
                }
                fund.set(k, sub);
            } else {
                fund.set(k, v.clone());
            }
        }
    }
    let mut faixas = arr(base.get("faixas"));
    faixas.extend(arr(novo.get("faixas")));
    fund.set("faixas", J::Arr(faixas));
    canonica(&fund)
}
fn mesclar_pendentes(destino_in: &J, fonte_in: &J) -> J {
    let mut destino = obj(Some(destino_in));
    if let J::Obj(pares) = fonte_in {
        for (chave, pend) in pares {
            if !matches!(pend, J::Obj(_)) { continue; }
            let atual = destino.get(chave).cloned();
            let atual = match atual {
                Some(J::Obj(_)) => atual.unwrap(),
                _ => {
                    destino.set(chave, canonica(pend));
                    continue;
                }
            };
            let uris_novas = textos(pend.get("uris"));
            let uris_atuais = textos(atual.get("uris"));
            // fila nova (texto diferente) sem uris não herda a velha
            if uris_novas.is_empty() && !txt(pend.get("texto")).is_empty()
                && !txt(atual.get("texto")).is_empty()
                && txt(pend.get("texto")).trim()
                    != txt(atual.get("texto")).trim() {
                destino.set(chave, canonica(pend));
                continue;
            }
            if !uris_novas.is_empty() && uris_atuais.is_empty() {
                destino.set(chave, rico(&atual, pend));
            } else if !uris_novas.is_empty()
                && pend.get("atualizado_em").and_then(|v| v.num())
                    .unwrap_or(0.0)
                    >= atual.get("atualizado_em").and_then(|v| v.num())
                        .unwrap_or(0.0) {
                destino.set(chave, rico(&atual, pend));
            } else if !uris_novas.is_empty() && !uris_atuais.is_empty() {
                let mut fund = rico(pend, &atual);
                let maior = pend.get("atualizado_em")
                    .and_then(|v| v.num()).unwrap_or(0.0)
                    .max(atual.get("atualizado_em")
                        .and_then(|v| v.num()).unwrap_or(0.0));
                fund.set("atualizado_em", J::Num(maior));
                destino.set(chave, fund);
            } else if uris_atuais.is_empty() {
                destino.set(chave, rico(&atual, pend));
            }
            // pobre sobre rico com uris: preserva (nada a fazer)
        }
    }
    destino
}

// merge do documento da sessão (era o corpo de _sessao24_salvar)
fn mesclar_sessao(pedido: &J) -> (J, f64) {
    let mut dados = obj(pedido.get("atual"));
    let cache = obj(pedido.get("cache"));
    let campos = obj(pedido.get("campos"));
    // nomes_por_uri funde snapshot+cache+fresco+campos
    let mut nomes = obj(pedido.get("snapshot_nomes"));
    for fonte in [cache.get("nomes_por_uri"),
                  dados.get("nomes_por_uri"),
                  campos.get("nomes_por_uri")] {
        if let Some(J::Obj(pares)) = fonte {
            for (k, v) in pares { nomes.set(k, v.clone()); }
        }
    }
    if matches!(&nomes, J::Obj(o) if !o.is_empty()) {
        dados.set("nomes_por_uri", nomes);
    }
    let cache_fila = obj(cache.get("fila"));
    for k in ["lista_texto", "lista_estado"] {
        if !dados.get(k).map(|v| v.verdade()).unwrap_or(false)
            && cache.get(k).map(|v| v.verdade()).unwrap_or(false) {
            dados.set(k, cache.get(k).unwrap().clone());
        }
    }
    if let J::Obj(pares) = &campos {
        for (k, v) in pares {
            if vazio(v) || k == "nomes_por_uri" { continue; }
            if k == "fila" && matches!(v, J::Obj(_)) {
                let mut velha = obj(dados.get("fila"));
                if textos(velha.get("uris")).is_empty()
                    && arr(velha.get("faixas")).is_empty()
                    && (!textos(cache_fila.get("uris")).is_empty()
                        || !arr(cache_fila.get("faixas")).is_empty()) {
                    velha = cache_fila.clone();
                }
                let mut nova = J::obj_vazio();
                if let J::Obj(v_pares) = v {
                    for (kk, vv) in v_pares {
                        if !vazio(vv) { nova.set(kk, vv.clone()); }
                    }
                }
                for sub in ["validacao", "resolucao", "plano"] {
                    let mut fund = obj(velha.get(sub));
                    if let Some(J::Obj(sub_pares)) = v.get(sub) {
                        for (kk, vv) in sub_pares {
                            if !vazio(vv) { fund.set(kk, vv.clone()); }
                        }
                    }
                    if matches!(&fund, J::Obj(o) if !o.is_empty()) {
                        nova.set(sub, fund);
                    }
                }
                let texto_novo = txt(v.get("texto"));
                let texto_velho = txt(velha.get("texto"));
                let fila = if !texto_novo.is_empty()
                    && !texto_velho.is_empty()
                    && texto_novo.trim() != texto_velho.trim()
                    && textos(v.get("uris")).is_empty()
                    && arr(v.get("faixas")).is_empty() {
                    canonica(v) // fila nova sem uris: sem herdar
                } else {
                    let mut fund = velha.clone();
                    if let J::Obj(n_pares) = &nova {
                        for (kk, vv) in n_pares {
                            fund.set(kk, vv.clone());
                        }
                    }
                    let mut faixas = arr(velha.get("faixas"));
                    faixas.extend(arr(v.get("faixas")));
                    fund.set("faixas", J::Arr(faixas));
                    canonica(&fund)
                };
                dados.set(k, fila);
            } else {
                dados.set(k, v.clone());
            }
        }
    }
    let versao_esperada = dados.get("versao_sessao")
        .and_then(|v| v.num()).unwrap_or(0.0)
        .max(cache.get("versao_sessao").and_then(|v| v.num())
            .unwrap_or(0.0));
    dados.set("versao_sessao", J::Num(versao_esperada + 1.0));
    dados.set("atualizado_em", pedido.get("agora").cloned()
        .unwrap_or(J::Num(0.0)));
    (dados, versao_esperada)
}
fn validar_sessao(documento: &J, campos: &J) -> bool {
    // leitura de volta: o que foi pedido está no documento relido
    if let J::Obj(pares) = campos {
        for (k, v) in pares {
            if vazio(v) { continue; }
            if k == "nomes_por_uri" && matches!(v, J::Obj(_)) {
                let relido = obj(documento.get(k));
                if let J::Obj(pedidos) = v {
                    if !pedidos.iter().all(|(chave, _)|
                        relido.get(chave).is_some()) {
                        return false;
                    }
                }
            } else if k == "fila" {
                let relida = obj(documento.get(k));
                let uris_doc: Vec<String> = textos(
                    obj(Some(documento)).get("fila")
                        .and_then(|f| f.get("uris")));
                let _ = uris_doc;
                // compara com a fila canônica do documento esperado
                // via campos: uris/nomes pedidos ⊆ relidos
                let uris_pedidas = textos(v.get("uris"));
                let uris_relidas = textos(relida.get("uris"));
                if !uris_pedidas.iter().all(|u| uris_relidas.contains(u)) {
                    // fila pobre sobre rica: relida tem as ricas,
                    // pedidas vazias passam; aqui só falha se pediu
                    // uri que sumiu
                    return false;
                }
                let nomes_pedidos: Vec<String> = textos(v.get("nomes"))
                    .into_iter().filter(|n| !n.is_empty()).collect();
                let nomes_relidos = textos(relida.get("nomes"));
                if !nomes_pedidos.iter()
                    .all(|n| nomes_relidos.contains(n)) {
                    return false;
                }
            } else if documento.get(k) != Some(v) {
                return false;
            }
        }
    }
    true
}

pub fn atender_fila_estado(pedido: &J) -> String {
    let acao = txt(pedido.get("acao"));
    let mut r = J::obj_vazio();
    r.set("fonte", J::Str("rust".into()));
    r.set("acao", J::Str(acao.clone()));
    match acao.as_str() {
        "canonica" => {
            let pend = canonica(&obj(pedido.get("pend")));
            let (valido, erros) = validar_canonica(&pend);
            r.set("pend", pend.clone());
            r.set("bytes", J::Str(serializar(&pend)));
            r.set("valido", J::Bool(valido));
            r.set("erros", J::de_textos(&erros));
        }
        "pendente30" => {
            let pend = pendente30(pedido);
            let (valido, erros) = validar_canonica(&pend);
            r.set("pend", pend.clone());
            r.set("bytes", J::Str(serializar(&pend)));
            r.set("valido", J::Bool(valido));
            r.set("erros", J::de_textos(&erros));
        }
        "mesclar_pendentes" => {
            let destino = mesclar_pendentes(
                &obj(pedido.get("destino")), &obj(pedido.get("fonte")));
            r.set("destino", destino.clone());
            r.set("bytes", J::Str(serializar(&destino)));
            r.set("valido", J::Bool(true));
            let pendentes = if let J::Obj(o) = &destino {
                o.len()
            } else { 0 };
            let com_uris = if let J::Obj(o) = &destino {
                o.iter().filter(|(_, v)|
                    !textos(v.get("uris")).is_empty()).count()
            } else { 0 };
            r.set("pendentes", J::Num(pendentes as f64));
            r.set("com_uris", J::Num(com_uris as f64));
        }
        "mesclar_sessao" => {
            let (documento, versao_esperada) = mesclar_sessao(pedido);
            let fila = obj(documento.get("fila"));
            let (valido, erros) = if fila.get("schema").is_some() {
                validar_canonica(&fila)
            } else { (true, Vec::new()) };
            r.set("documento", documento.clone());
            r.set("bytes", J::Str(serializar(&documento)));
            r.set("versao_esperada", J::Num(versao_esperada));
            r.set("valido", J::Bool(valido));
            r.set("erros", J::de_textos(&erros));
        }
        "validar_sessao" => {
            // documento esperado (o que Rust serializou) x relido:
            // campos do esperado têm de estar no relido
            let esperado = obj(pedido.get("esperado"));
            let relido = obj(pedido.get("relido"));
            let campos = obj(pedido.get("campos"));
            let mut ok = validar_sessao(&relido, &campos);
            // fila esperada (canônica) ⊆ relida, mesmo se o pedido
            // original era pobre sobre rica
            let fila_esperada = obj(esperado.get("fila"));
            if ok && !textos(fila_esperada.get("uris")).is_empty() {
                let fila_relida = obj(relido.get("fila"));
                ok = textos(fila_esperada.get("uris")).iter()
                    .all(|u| textos(fila_relida.get("uris")).contains(u))
                    && textos(fila_esperada.get("nomes")).iter()
                        .filter(|n| !n.is_empty())
                        .all(|n| textos(fila_relida.get("nomes"))
                            .contains(n));
            }
            r.set("valido", J::Bool(ok));
        }
        "serializar" => {
            let estado = pedido.get("estado").cloned().unwrap_or(J::Null);
            r.set("bytes", J::Str(serializar(&estado)));
            r.set("valido", J::Bool(true));
        }
        "validar_estado" => {
            // bytes relidos do disco/store: parse + contagens
            let texto = txt(pedido.get("texto"));
            match parse(&texto) {
                Some(estado @ J::Obj(_)) => {
                    r.set("estado", estado.clone());
                    r.set("valido", J::Bool(true));
                    if let J::Obj(o) = &estado {
                        r.set("pendentes", J::Num(o.len() as f64));
                        r.set("com_uris", J::Num(o.iter().filter(|(_, v)|
                            !textos(v.get("uris")).is_empty()).count()
                            as f64));
                    }
                }
                _ => {
                    r.set("valido", J::Bool(false));
                    r.set("erros", J::de_textos(
                        &["estado_invalido".to_string()]));
                }
            }
        }
        "mesclar_estado" => {
            // documento de diag/cache: atual + campos + ts, bytes
            let mut documento = obj(pedido.get("atual"));
            if let Some(J::Obj(pares)) = pedido.get("campos") {
                for (k, v) in pares {
                    documento.set(k, v.clone());
                }
            }
            documento.set("ts", pedido.get("agora").cloned()
                .unwrap_or(J::Num(0.0)));
            r.set("documento", documento.clone());
            r.set("bytes", J::Str(serializar(&documento)));
            r.set("valido", J::Bool(true));
        }
        "entidade" => {
            let uri = txt(pedido.get("uri"));
            let mut ent = J::obj_vazio();
            ent.set("uri", J::Str(uri.clone()));
            ent.set("nome", J::Str(txt(pedido.get("nome"))));
            ent.set("artista", J::Str(txt(pedido.get("artista"))));
            ent.set("schema", J::Num(30.0));
            r.set("chave", J::Str(entidade_chave(&uri)));
            r.set("entidade", ent.clone());
            r.set("bytes", J::Str(serializar(&ent)));
            r.set("valido", J::Bool(!uri.is_empty()
                && !txt(pedido.get("nome")).is_empty()));
        }
        "entidade_chave" => {
            r.set("chave", J::Str(entidade_chave(
                &txt(pedido.get("uri")))));
            r.set("valido", J::Bool(true));
        }
        "entidades_cache" => {
            // cache de nomes: sessão + entidades lidas (IO) + novas
            // da pendente; Python só lê/grava bytes por chave
            let pend = obj(pedido.get("pend"));
            let mut cache = obj(pedido.get("sessao_nomes"));
            if let Some(J::Obj(pares)) = pedido.get("lidas") {
                for (uri, ent) in pares {
                    if !txt(ent.get("nome")).is_empty()
                        && txt(cache.get(uri)
                            .and_then(|c| c.get("nome"))).is_empty() {
                        let mut e = J::obj_vazio();
                        e.set("nome", J::Str(txt(ent.get("nome"))));
                        e.set("artista",
                              J::Str(txt(ent.get("artista"))));
                        cache.set(uri, e);
                    }
                }
            }
            let mut novas = J::obj_vazio();
            for f in arr(pend.get("faixas")) {
                let uri = txt(f.get("uri"));
                let nome = txt(f.get("nome"));
                if !uri.is_empty() && !nome.is_empty() {
                    let mut e = J::obj_vazio();
                    e.set("nome", J::Str(nome));
                    e.set("artista", J::Str(txt(f.get("artista"))));
                    novas.set(&uri, e.clone());
                    cache.set(&uri, e);
                }
            }
            let mut uris: Vec<String> = Vec::new();
            for f in arr(pend.get("faixas")) {
                let u = txt(f.get("uri"));
                if !u.is_empty() && !uris.contains(&u) { uris.push(u); }
            }
            for u in textos(pend.get("uris")) {
                if !u.is_empty() && !uris.contains(&u) { uris.push(u); }
            }
            r.set("cache", cache);
            r.set("novas", novas);
            r.set("uris", J::de_textos(&uris));
            r.set("valido", J::Bool(true));
        }
        "resposta_nomes" => {
            let pend = canonica(&obj(pedido.get("pend")));
            let resp = txt(pedido.get("resposta"));
            let nomes: Vec<String> = arr(pend.get("faixas")).iter()
                .map(|f| txt(f.get("nome")))
                .filter(|n| !n.is_empty()).collect();
            let nomes = if nomes.is_empty() {
                textos(pend.get("nomes")).into_iter()
                    .filter(|n| !n.is_empty()).collect()
            } else { nomes };
            let saida = if nomes.is_empty()
                || nomes.iter().all(|n| resp.contains(n)) {
                resp
            } else {
                let linhas: Vec<String> = nomes.iter().enumerate()
                    .map(|(i, n)| format!("{}) {}", i + 1, n)).collect();
                format!("{}\nFaixas na ordem:\n{}",
                        resp.trim_end(), linhas.join("\n"))
                    .trim().to_string()
            };
            r.set("resposta", J::Str(saida));
            r.set("pend", pend);
            r.set("valido", J::Bool(true));
        }
        "linhagem" => {
            let pend = obj(pedido.get("pend"));
            let val = obj(pend.get("validacao"));
            let res = obj(pend.get("resolucao"));
            let mut registro = J::obj_vazio();
            registro.set("etapa", J::Str(txt(pedido.get("etapa"))));
            let uris = {
                let u = textos(pend.get("uris"));
                if u.is_empty() { textos(val.get("uris")) } else { u }
            };
            registro.set("uris", J::Num(uris.len() as f64));
            registro.set("nomes", J::Num(textos(pend.get("nomes"))
                .iter().filter(|n| !n.is_empty()).count() as f64));
            registro.set("faixas",
                J::Num(arr(pend.get("faixas")).len() as f64));
            registro.set("faixas_nomeadas", J::Num(
                arr(pend.get("faixas")).iter()
                    .filter(|f| !txt(f.get("nome")).is_empty())
                    .count() as f64));
            registro.set("resposta_linhas", J::Num(
                txt(val.get("resposta")).lines().filter(|l| {
                    let l = l.trim_start();
                    l.split_once(") ").map(|(n, _)| !n.is_empty()
                        && n.chars().all(|c| c.is_ascii_digit()))
                        .unwrap_or(false)
                }).count() as f64));
            registro.set("resolucao_trechos",
                J::Num(arr(res.get("trechos")).len() as f64));
            registro.set("schema", pend.get("schema").cloned()
                .unwrap_or(J::Null));
            registro.set("versao", pend.get("versao").cloned()
                .unwrap_or(J::Null));
            if let Some(J::Obj(pares)) = pedido.get("extra") {
                for (k, v) in pares { registro.set(k, v.clone()); }
            }
            r.set("registro", registro);
            r.set("valido", J::Bool(true));
        }
        _ => {
            r.set("valido", J::Bool(false));
            r.set("erros", J::de_textos(
                &[format!("acao_desconhecida:{}", acao)]));
        }
    }
    format!("{{\"resultado\":{},\"fonte_contexto\":\"rust\"}}",
            serializar(&r))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fila(acao: &str, resto: &str) -> String {
        let p = parse(&format!(
            "{{\"op\":\"fila_estado\",\"acao\":\"{}\",{}}}",
            acao, resto)).unwrap();
        atender_fila_estado(&p)
    }
    #[test] fn sha256_vetor() {
        assert_eq!(sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert!(entidade_chave("spotify:track:1")
            .starts_with("memoria/entidades_spotify/"));
    }
    #[test] fn canonica_confirmacao_e_texto() {
        let r = fila("canonica",
            "\"pend\":{\"uris\":[\"spotify:track:1\",\"spotify:track:2\"],\
             \"texto\":\"toca imagine depois hallelujah\",\
             \"validacao\":{\"uris\":[\"spotify:track:1\",\"spotify:track:2\"],\
             \"resposta\":\"Fila guardada e confirmada, Danilo: imagine - john lennon; hallelujah - leonard cohen. Nenhum aparelho ativo.\"}}");
        assert!(r.contains("\"schema\":30"), "{}", r);
        assert!(r.contains("imagine - john lennon"), "{}", r);
        assert!(r.contains("\"valido\":true"), "{}", r);
        assert!(r.contains("\"bytes\""), "{}", r);
    }
    #[test] fn pendente30_trechos_id_name() {
        let r = fila("pendente30",
            "\"validacao\":{\"uris\":[],\"resposta\":\"\"},\
             \"resolucao\":{\"trechos\":[\
             {\"faixas\":[{\"id\":\"AAA\",\"name\":\"Imagine\",\
             \"artists\":[{\"name\":\"John Lennon\"}]}]},\
             {\"faixas\":[{\"id\":\"BBB\",\"name\":\"Hallelujah\",\
             \"artists\":[{\"name\":\"Leonard Cohen\"}]}]}]},\
             \"texto\":\"Toca: Imagine - John Lennon; Hallelujah - Leonard Cohen\",\
             \"plano\":{},\"agora\":1");
        assert!(r.contains("spotify:track:AAA"), "{}", r);
        assert!(r.contains("\"Imagine\""), "{}", r);
    }
    #[test] fn mesclar_sessao_pobre_nao_apaga_rico() {
        let r = fila("mesclar_sessao",
            "\"atual\":{\"lista_texto\":\"moto\",\"versao_sessao\":7,\
             \"fila\":{\"uris\":[\"spotify:track:1\"],\"texto\":\"toca imagine\",\
             \"faixas\":[{\"uri\":\"spotify:track:1\",\"nome\":\"Imagine\",\"artista\":\"\"}],\
             \"nomes\":[\"Imagine\"]}},\"cache\":{},\"snapshot_nomes\":{},\
             \"campos\":{\"fila\":{\"uris\":[],\"nomes\":[],\"texto\":\"\",\
             \"validacao\":{\"resposta\":null}}},\"agora\":2");
        assert!(r.contains("\"versao_sessao\":8"), "{}", r);
        assert!(r.contains("Imagine"), "{}", r);
        assert!(r.contains("\"versao_esperada\":7"), "{}", r);
    }
    #[test] fn mesclar_pendentes_fila_nova_sem_herdar() {
        let r = fila("mesclar_pendentes",
            "\"destino\":{\"danilo\":{\"uris\":[\"spotify:track:1\"],\
             \"texto\":\"toca imagine\",\"atualizado_em\":1}},\
             \"fonte\":{\"danilo\":{\"uris\":[],\
             \"texto\":\"toca raca negra depois gian e giovani\",\
             \"atualizado_em\":2}}");
        assert!(r.contains("raca negra"), "{}", r);
        assert!(!r.contains("spotify:track:1"), "{}", r);
    }
}
