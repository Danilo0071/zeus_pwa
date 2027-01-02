//! Metrica R (Hermes 2e65c534 + Demeter 160473f5, Sim Danilo
//! 02/01/2027 10:13-10:14): blocos do trade tocados nascem em Rust,
//! bloco por bloco, sem reescrever o trade inteiro. Este crate e o
//! espelho PURO das funcoes `_metrica_*` do bot_telegram_loop.py
//! (filtro rigoroso c/ relaxamento anti-ociosa, saida R=US$3,50,
//! carimbos/latencia p50-p95, payoff realizado). Paridade: mesmos
//! vetores nos testes daqui e em test_metrica_r.py.
//! NAO ligado na rota viva ainda: ligar exige binario compilado no
//! host + prova viva no mesmo cenario (cargo indisponivel no
//! ambiente de preparo; fonte+testes prontos, sem fingir binario).
//! Travas demo/kill-switch/teto 0,40% ficam no Python/execucao.

pub const R_USDT: f64 = 3.50;
pub const CORTE_FRACAO_R: f64 = 0.60;
pub const CORTE_MINUTOS: f64 = 20.0;
pub const BE_FRACAO_R: f64 = 0.50;
pub const PARCIAL_FRACAO_R: f64 = 1.00;
pub const TRAILING_RESTO_USDT: f64 = 1.75;
pub const VARREDURA_SEG: u64 = 60;
pub const DECISAO_META_SEG: u64 = 90;
pub const GRAVACAO_META_SEG: u64 = 60;
pub const SINAL_ARMAR_META_SEG: u64 = 180;
pub const SINAL_ARMAR_TETO_SEG: u64 = 240;
pub const CANDIDATO_EXPIRA_SEG: u64 = 300;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Nivel {
    pub score_min: i32,
    pub vol_min: f64,
    pub rr_liq_min: f64,
    pub spread_max_pct: f64,
    pub funding_adv_max_pct: f64,
}

/// 0 = desenho exato; 1/2 relaxam SO por vaga ociosa (45/90 min),
/// nunca abaixo do baseline 22/12. Rigor sem zerar fluxo.
pub const NIVEIS: [Nivel; 3] = [
    Nivel { score_min: 3, vol_min: 1.00, rr_liq_min: 2.20, spread_max_pct: 0.10, funding_adv_max_pct: 0.02 },
    Nivel { score_min: 3, vol_min: 0.90, rr_liq_min: 2.00, spread_max_pct: 0.12, funding_adv_max_pct: 0.03 },
    Nivel { score_min: 2, vol_min: 0.85, rr_liq_min: 1.80, spread_max_pct: 0.15, funding_adv_max_pct: 0.05 },
];

pub fn eh_comum(margem_max_pct: Option<f64>, balcao: Option<&str>) -> bool {
    match balcao.map(|b| b.trim().to_ascii_lowercase()).as_deref() {
        Some("grande") | Some("pinga") => return false,
        _ => {}
    }
    !matches!(margem_max_pct, Some(m) if m >= 20.0)
}

pub fn nivel_rigor(minutos_ociosa: f64) -> usize {
    if minutos_ociosa < 45.0 { 0 } else if minutos_ociosa < 90.0 { 1 } else { 2 }
}

pub fn rr_liquido(stop_pct: f64, tp_pct: f64, custo_pct: f64) -> Option<f64> {
    if stop_pct + custo_pct <= 0.0 { None } else { Some((tp_pct - custo_pct) / (stop_pct + custo_pct)) }
}

pub fn tp_minimo_pct(stop_pct: f64, custo_pct: f64, nivel: usize) -> f64 {
    NIVEIS[nivel].rr_liq_min * (stop_pct + custo_pct) + custo_pct
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FiltroCodigo { Ok, Score, Ema, Vol, Funding, RrLiq, Spread }

impl FiltroCodigo {
    pub fn as_str(&self) -> &'static str {
        match self {
            FiltroCodigo::Ok => "ok",
            FiltroCodigo::Score => "score",
            FiltroCodigo::Ema => "ema",
            FiltroCodigo::Vol => "vol",
            FiltroCodigo::Funding => "funding",
            FiltroCodigo::RrLiq => "rr_liq",
            FiltroCodigo::Spread => "spread",
        }
    }
}

pub struct FiltroEntrada {
    pub compra: bool, // true=BUY/LONG, false=SELL/SHORT
    pub score: Option<i32>,
    pub ema15m: Option<i32>,
    pub ema1h: Option<i32>,
    pub vol_ratio: Option<f64>,
    pub funding_pct: Option<f64>,
    pub stop_pct: f64,
    pub tp_pct: f64,
    pub custo_pct: f64,
    pub spread_pct: Option<f64>,
    pub nivel: usize,
    pub exigir_spread: bool,
}

/// Filtro rigoroso da vaga comum. Dado ausente = fail-closed no item.
pub fn filtro(e: &FiltroEntrada) -> (bool, FiltroCodigo) {
    let lim = &NIVEIS[e.nivel];
    let dirn: i32 = if e.compra { 1 } else { -1 };
    match e.score {
        Some(s) if s * dirn >= lim.score_min => {}
        _ => return (false, FiltroCodigo::Score),
    }
    if e.ema15m != Some(dirn) || e.ema1h != Some(dirn) {
        return (false, FiltroCodigo::Ema);
    }
    match e.vol_ratio {
        Some(v) if v >= lim.vol_min => {}
        _ => return (false, FiltroCodigo::Vol),
    }
    let funding_adv = e.funding_pct.map(|f| if e.compra { f } else { -f });
    match funding_adv {
        Some(f) if f <= lim.funding_adv_max_pct => {}
        _ => return (false, FiltroCodigo::Funding),
    }
    match rr_liquido(e.stop_pct, e.tp_pct, e.custo_pct) {
        Some(rr) if rr >= lim.rr_liq_min - 1e-9 => {}
        _ => return (false, FiltroCodigo::RrLiq),
    }
    if e.exigir_spread {
        match e.spread_pct {
            Some(sp) if sp <= lim.spread_max_pct => {}
            _ => return (false, FiltroCodigo::Spread),
        }
    }
    (true, FiltroCodigo::Ok)
}

/// Candles 5m fechados (open, high, low, close): 2 ultimos contra a
/// posicao e ultimo c/ nova extrema adversa vs 5 anteriores.
pub fn candles_invalida(long: bool, candles: &[(f64, f64, f64, f64)]) -> (u32, bool) {
    if candles.len() < 3 { return (0, false); }
    let ult = candles[candles.len() - 1];
    let pen = candles[candles.len() - 2];
    let janela = &candles[candles.len().saturating_sub(6)..candles.len() - 1];
    if long {
        let contra = (ult.3 < ult.0) as u32 + (pen.3 < pen.0) as u32;
        let nova = janela.iter().all(|c| ult.2 < c.2);
        (contra, nova)
    } else {
        let contra = (ult.3 > ult.0) as u32 + (pen.3 > pen.0) as u32;
        let nova = janela.iter().all(|c| ult.1 > c.1);
        (contra, nova)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SaidaCodigo { Manter, Parcial50, StopLoss, CorteInvalidacao, TrailingResto, BreakevenStop }

impl SaidaCodigo {
    pub fn as_str(&self) -> &'static str {
        match self {
            SaidaCodigo::Manter => "MANTER",
            SaidaCodigo::Parcial50 => "PARCIAL_50",
            SaidaCodigo::StopLoss => "STOP_LOSS",
            SaidaCodigo::CorteInvalidacao => "CORTE_INVALIDACAO",
            SaidaCodigo::TrailingResto => "TRAILING_RESTO",
            SaidaCodigo::BreakevenStop => "BREAKEVEN_STOP",
        }
    }
}

/// Saida R da vaga comum: stop duro -3,50; corte -2,10 invalido
/// (20min + 2 candles 5m contra + nova extrema); sem trava de lucro
/// abaixo de +1,75 (0,5R -> stop zero); parcial 50% em +3,50; resto
/// trailing 1,75 do pico. Stop nunca recua.
/// Devolve (codigo, stop_novo, ult_degrau).
#[allow(clippy::too_many_arguments)]
pub fn saida(
    pnl: f64,
    pico: Option<f64>,
    pico_resto: Option<f64>,
    parcial_feita: bool,
    minutos: Option<f64>,
    candles_contra: u32,
    nova_extrema: bool,
    stop_atual: Option<f64>,
    buffer_entrega: f64,
) -> (SaidaCodigo, f64, u32) {
    let stop_base = if parcial_feita {
        (pico_resto.unwrap_or(pnl) - TRAILING_RESTO_USDT).max(0.0)
    } else if matches!(pico, Some(p) if p >= BE_FRACAO_R * R_USDT) {
        0.0f64.max(-R_USDT)
    } else {
        -R_USDT
    };
    let stop_novo = stop_atual.map_or(stop_base, |s| s.max(stop_base));
    let ult = if parcial_feita || stop_novo >= 0.0 { 1 } else { 0 };
    if !parcial_feita && pnl <= -R_USDT {
        return (SaidaCodigo::StopLoss, stop_novo, ult);
    }
    if !parcial_feita
        && pnl <= -CORTE_FRACAO_R * R_USDT
        && matches!(minutos, Some(m) if m >= CORTE_MINUTOS)
        && candles_contra >= 2
        && nova_extrema
    {
        return (SaidaCodigo::CorteInvalidacao, stop_novo, ult);
    }
    if !parcial_feita && pnl >= PARCIAL_FRACAO_R * R_USDT && pnl > stop_novo {
        return (SaidaCodigo::Parcial50, stop_novo, ult);
    }
    if stop_novo >= 0.0 && pnl <= stop_novo + buffer_entrega {
        let cod = if parcial_feita { SaidaCodigo::TrailingResto } else { SaidaCodigo::BreakevenStop };
        return (cod, stop_novo, ult);
    }
    (SaidaCodigo::Manter, stop_novo, ult)
}

/// Percentil nearest-rank; None sem amostra.
pub fn percentil(valores: &[f64], p: f64) -> Option<f64> {
    if valores.is_empty() { return None; }
    let mut vs = valores.to_vec();
    vs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let k = ((p / 100.0 * vs.len() as f64).ceil() as usize).max(1);
    Some(vs[k.min(vs.len()) - 1])
}

#[derive(Debug, Clone, PartialEq)]
pub struct Payoff {
    pub n: usize,
    pub liquido: Option<f64>,
    pub ganhos_n: usize,
    pub perdas_n: usize,
    pub ganho_medio: Option<f64>,
    pub perda_media: Option<f64>,
    pub payoff: Option<f64>,
    pub acerto_pct: Option<f64>,
}

/// Payoff realizado dos ultimos n fechamentos. Medido, nao prometido.
pub fn payoff(liquidos: &[f64], n: usize) -> Payoff {
    let s = if liquidos.len() > n { &liquidos[liquidos.len() - n..] } else { liquidos };
    let wins: Vec<f64> = s.iter().copied().filter(|x| *x > 0.0).collect();
    let losses: Vec<f64> = s.iter().copied().filter(|x| *x < 0.0).collect();
    let gw = if wins.is_empty() { None } else { Some(wins.iter().sum::<f64>() / wins.len() as f64) };
    let gl = if losses.is_empty() { None } else { Some(losses.iter().sum::<f64>() / losses.len() as f64) };
    Payoff {
        n: s.len(),
        liquido: if s.is_empty() { None } else { Some(s.iter().sum()) },
        ganhos_n: wins.len(),
        perdas_n: losses.len(),
        ganho_medio: gw,
        perda_media: gl,
        payoff: match (gw, gl) { (Some(w), Some(l)) if l != 0.0 => Some(w / l.abs()), _ => None },
        acerto_pct: if s.is_empty() { None } else { Some(100.0 * wins.len() as f64 / s.len() as f64) },
    }
}

/// Cadeia de carimbos sinal->candidato->veredito->aceitar_plano->
/// leque->entrada (ts epoch seg, None = etapa nao atingida).
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Cadeia {
    pub sinal: Option<f64>,
    pub candidato: Option<f64>,
    pub veredito: Option<f64>,
    pub aceitar_plano: Option<f64>,
    pub leque: Option<f64>,
    pub entrada: Option<f64>,
}

impl Cadeia {
    fn etapa(&self, i: usize) -> Option<f64> {
        [self.sinal, self.candidato, self.veredito, self.aceitar_plano, self.leque, self.entrada][i]
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Transicao {
    pub nome: &'static str,
    pub n: usize,
    pub p50_seg: Option<f64>,
    pub p95_seg: Option<f64>,
}

pub fn latencia_resumo(cadeias: &[Cadeia]) -> (Vec<Transicao>, usize) {
    // indices: sinal0 candidato1 veredito2 aceitar3 leque4 entrada5
    let pares: [(&str, usize, usize); 7] = [
        ("sinal_candidato", 0, 1),
        ("candidato_veredito", 1, 2),
        ("veredito_aceitar_plano", 2, 3),
        ("aceitar_plano_leque", 3, 4),
        ("leque_entrada", 4, 5),
        ("sinal_leque", 0, 4),
        ("sinal_entrada", 0, 5),
    ];
    let mut out = Vec::new();
    for (nome, a, b) in pares {
        let ds: Vec<f64> = cadeias.iter()
            .filter_map(|c| match (c.etapa(a), c.etapa(b)) {
                (Some(x), Some(y)) if y >= x => Some(y - x),
                _ => None,
            })
            .collect();
        out.push(Transicao {
            nome,
            n: ds.len(),
            p50_seg: percentil(&ds, 50.0),
            p95_seg: percentil(&ds, 95.0),
        });
    }
    let estouros = cadeias.iter()
        .filter(|c| matches!((c.sinal, c.leque), (Some(s), Some(l)) if l - s > SINAL_ARMAR_TETO_SEG as f64))
        .count();
    (out, estouros)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn base() -> FiltroEntrada {
        FiltroEntrada {
            compra: true, score: Some(3), ema15m: Some(1), ema1h: Some(1),
            vol_ratio: Some(1.0), funding_pct: Some(0.02), stop_pct: 1.2,
            tp_pct: 3.0, custo_pct: 0.10, spread_pct: Some(0.10),
            nivel: 0, exigir_spread: true,
        }
    }

    #[test]
    fn comum_grande_pinga() {
        assert!(eh_comum(Some(5.0), None));
        assert!(!eh_comum(Some(20.0), None));
        assert!(!eh_comum(Some(5.0), Some("grande")));
        assert!(!eh_comum(Some(5.0), Some("pinga")));
        assert!(eh_comum(None, None));
    }

    #[test]
    fn niveis_anti_ociosa() {
        let v: Vec<usize> = [0.0, 44.0, 45.0, 89.0, 90.0, 300.0].iter().map(|m| nivel_rigor(*m)).collect();
        assert_eq!(v, vec![0, 0, 1, 1, 2, 2]);
    }

    #[test]
    fn filtro_nivel0_e_barras() {
        assert_eq!(filtro(&base()), (true, FiltroCodigo::Ok));
        let mut e = base(); e.score = Some(2);
        assert_eq!(filtro(&e).1, FiltroCodigo::Score);
        let mut e = base(); e.ema1h = Some(-1);
        assert_eq!(filtro(&e).1, FiltroCodigo::Ema);
        let mut e = base(); e.vol_ratio = Some(0.99);
        assert_eq!(filtro(&e).1, FiltroCodigo::Vol);
        let mut e = base(); e.vol_ratio = None;
        assert_eq!(filtro(&e).1, FiltroCodigo::Vol);
        let mut e = base(); e.funding_pct = Some(0.021);
        assert_eq!(filtro(&e).1, FiltroCodigo::Funding);
        let mut e = base(); e.tp_pct = 2.4;
        assert_eq!(filtro(&e).1, FiltroCodigo::RrLiq);
        let mut e = base(); e.spread_pct = Some(0.11);
        assert_eq!(filtro(&e).1, FiltroCodigo::Spread);
        let mut e = base(); e.spread_pct = None;
        assert_eq!(filtro(&e).1, FiltroCodigo::Spread);
    }

    #[test]
    fn filtro_relaxamento_mantem_fluxo() {
        let mut e = base();
        e.score = Some(2); e.vol_ratio = Some(0.85); e.funding_pct = Some(0.05);
        e.tp_pct = 2.44; e.spread_pct = Some(0.15); e.nivel = 2;
        assert!(filtro(&e).0);
        e.nivel = 0;
        assert!(!filtro(&e).0);
    }

    #[test]
    fn tp_minimo_rr220() {
        let tp = tp_minimo_pct(1.2, 0.10, 0);
        assert!(((tp - 0.10) / 1.30 - 2.20).abs() < 1e-9);
    }

    #[test]
    fn saida_r() {
        assert_eq!(saida(-3.50, Some(0.0), None, false, Some(10.0), 0, false, Some(-3.50), 0.0).0,
                   SaidaCodigo::StopLoss);
        assert_eq!(saida(-2.20, Some(0.0), None, false, Some(25.0), 2, true, Some(-3.50), 0.0).0,
                   SaidaCodigo::CorteInvalidacao);
        assert_eq!(saida(-2.20, Some(0.0), None, false, Some(19.0), 2, true, Some(-3.50), 0.0).0,
                   SaidaCodigo::Manter);
        assert_eq!(saida(-2.20, Some(0.0), None, false, Some(25.0), 1, true, Some(-3.50), 0.0).0,
                   SaidaCodigo::Manter);
        assert_eq!(saida(0.90, Some(0.90), None, false, Some(30.0), 0, false, Some(-3.50), 0.0),
                   (SaidaCodigo::Manter, -3.50, 0));
        assert_eq!(saida(1.80, Some(1.80), None, false, Some(30.0), 0, false, Some(-3.50), 0.0),
                   (SaidaCodigo::Manter, 0.0, 1));
        assert_eq!(saida(0.0, Some(1.80), None, false, Some(40.0), 0, false, Some(0.0), 0.0).0,
                   SaidaCodigo::BreakevenStop);
        assert_eq!(saida(3.50, Some(3.50), None, false, Some(30.0), 0, false, Some(0.0), 0.0).0,
                   SaidaCodigo::Parcial50);
        let (cod, stop, _) = saida(2.50, Some(3.50), Some(4.25), true, Some(60.0), 0, false, Some(0.0), 0.0);
        assert_eq!(cod, SaidaCodigo::TrailingResto);
        assert!((stop - 2.50).abs() < 1e-9);
        assert_eq!(saida(2.60, Some(3.50), Some(4.25), true, Some(60.0), 0, false, Some(2.50), 0.0).0,
                   SaidaCodigo::Manter);
    }

    #[test]
    fn candles() {
        let cs = [(10.0, 10.2, 9.9, 10.1), (10.0, 10.2, 9.9, 10.1),
                  (10.0, 10.2, 9.9, 10.1), (10.0, 10.2, 9.9, 10.1),
                  (10.1, 10.15, 9.8, 9.9), (9.9, 9.95, 9.6, 9.7)];
        assert_eq!(candles_invalida(true, &cs), (2, true));
        assert_eq!(candles_invalida(false, &cs), (0, false));
    }

    #[test]
    fn percentil_payoff_latencia() {
        assert_eq!(percentil(&[10.0, 20.0, 30.0, 40.0], 50.0), Some(20.0));
        assert_eq!(percentil(&[10.0, 20.0, 30.0, 40.0], 95.0), Some(40.0));
        assert_eq!(percentil(&[], 50.0), None);
        let p = payoff(&[2.0, 4.0, -2.0, -1.0], 20);
        assert_eq!(p.payoff, Some(2.0));
        assert_eq!(p.acerto_pct, Some(50.0));
        let cadeias = [
            Cadeia { sinal: Some(0.0), candidato: Some(30.0), veredito: Some(90.0),
                     aceitar_plano: Some(100.0), leque: Some(130.0), entrada: Some(160.0) },
            Cadeia { sinal: Some(0.0), candidato: Some(60.0), veredito: Some(200.0),
                     aceitar_plano: Some(210.0), leque: Some(300.0), entrada: Some(330.0) },
        ];
        let (trans, estouros) = latencia_resumo(&cadeias);
        let se = trans.iter().find(|t| t.nome == "sinal_entrada").unwrap();
        assert_eq!(se.p50_seg, Some(160.0));
        assert_eq!(se.p95_seg, Some(330.0));
        assert_eq!(estouros, 1);
    }
}
