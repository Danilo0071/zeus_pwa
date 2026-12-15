# zeus_painel_snapshot.py — snapshot publico do painel da meta.
"""Ponte sem segredo novo (13/12): B2 no cap e R2 sem segredos no
Streamlit = painel "sem registro" por horas com trade aberto.

O BOT (que le B2/R2 e a Binance) publica a cada ~5 min e em evento
de trade um snapshot pequeno em painel/snapshot.json no repo
publico, usando o ZEUS_GITHUB_TOKEN que ja existe no ambiente dele.
O APP le esse arquivo publico (raw, sem chave nenhuma) como fallback
antes de mostrar "sem registro".

Snapshot NAO carrega segredo: so numeros do painel (saldo, liquido
do dia, posicao, leque, meta/recuperacao, historico enxuto) + ts.
Sanitizacao por allowlist na montagem e varredura de chaves de
segredo na validacao (bot e app). Logica pura, sem I/O.
"""
from datetime import datetime, timedelta, timezone

CAMINHO = "painel/snapshot.json"
URL_RAW = ("https://raw.githubusercontent.com/Danilo0071/zeus_pwa/"
           "main/painel/snapshot.json")
INTERVALO_S = 300          # republica a cada ~5 min
IDADE_MAX_S = 86400        # app ignora snapshot com mais de 24 h
TAMANHO_MAX_BYTES = 65536
_HIST_MAX = 80             # trades enxutos no snapshot

_CHAVES_SEGREDO = {
    "token", "secret", "senha", "password", "api_key", "apikey",
    "api_secret", "access_key", "private_key", "authorization",
    "zeus_github_token", "b2_key", "r2_secret", "cookie",
}
_CAMPOS_TRADE = ("simbolo", "lado", "liquido", "saida_ts",
                 "motivo_saida", "saldo_apos")
_CAMPOS_META = ("data", "meta_dia", "recuperacao_alvo",
                "liquido_ontem")


def _num(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _dia_br(ts):
    return (datetime.fromtimestamp(float(ts), tz=timezone.utc)
            - timedelta(hours=3)).date()


def _hora_br(ts):
    return (datetime.fromtimestamp(float(ts), tz=timezone.utc)
            - timedelta(hours=3)).strftime("%d/%m %H:%M")


def tem_segredo(obj):
    """True se alguma chave (recursivo) e nome de segredo."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).strip().lower() in _CHAVES_SEGREDO:
                return True
            if tem_segredo(v):
                return True
    elif isinstance(obj, (list, tuple)):
        return any(tem_segredo(x) for x in obj)
    return False


def _historico_enxuto(historico):
    fora = []
    if isinstance(historico, list):
        for t in historico:
            if not isinstance(t, dict):
                continue
            item = {}
            for campo in _CAMPOS_TRADE:
                v = t.get(campo)
                if campo in ("liquido", "saida_ts", "saldo_apos"):
                    v = _num(v)
                elif v is not None:
                    v = str(v)[:60]
                if v is not None:
                    item[campo] = v
            if item.get("saida_ts") is not None:
                fora.append(item)
    fora.sort(key=lambda x: x["saida_ts"])
    return fora[-_HIST_MAX:]


def _posicao_enxuta(p):
    if not isinstance(p, dict) or not p.get("simbolo"):
        return None
    qtd = _num(p.get("qtd"))
    lado = p.get("lado")
    if not lado and qtd is not None:
        lado = "LONG" if qtd > 0 else "SHORT"
    return {
        "simbolo": str(p["simbolo"])[:20],
        "lado": str(lado or "?")[:10],
        "entrada": _num(p.get("entrada")),
        "margem": _num(p.get("margem")),
        "pnl_nr": _num(p.get("pnl_nr")),
    }


def _vida_enxuta(vida, ts, pos_lista):
    if not isinstance(vida, dict):
        vida = {}
    commit = str(vida.get("commit") or "desconhecido")[:40]
    ciclo = vida.get("ciclo")
    return {
        "ts": int(_num(vida.get("ts")) or ts),
        "commit": commit,
        "ciclo": int(ciclo) if _num(ciclo) is not None else None,
        "posicoes": (len(pos_lista) if pos_lista is not None else None),
    }


def montar_snapshot(saldo=None, saldo_ts=None, posicoes=None,
                    leque=None, historico=None, meta_dia=None,
                    agora=None, vida=None):
    """Snapshot dict pronto p/ gravar. posicoes=None = leitura da
    Binance falhou (desconhecida, nunca 'nenhuma'); [] = sem posicao.
    Numeros ausentes vao None — nunca inventados."""
    import time
    ts = float(agora) if agora is not None else time.time()
    hist = _historico_enxuto(historico)
    hoje = _dia_br(ts)
    liquidos = [t["liquido"] for t in hist
                if t.get("liquido") is not None
                and _dia_br(t["saida_ts"]) == hoje]
    pos_lista = None
    if isinstance(posicoes, list):
        pos_lista = [x for x in (_posicao_enxuta(p) for p in posicoes)
                     if x]
    meta = None
    if isinstance(meta_dia, dict):
        meta = {c: meta_dia.get(c) for c in _CAMPOS_META
                if meta_dia.get(c) is not None}
        if not meta:
            meta = None
    pares = []
    for par in (leque or []):
        nome = par.get("par") if isinstance(par, dict) else par
        if nome:
            pares.append(str(nome).strip().upper()[:20])
    return {
        "versao": 1,
        "ts": int(ts),
        "data": hoje.isoformat(),
        "saldo": _num(saldo),
        "saldo_ts": int(saldo_ts) if _num(saldo_ts) else int(ts),
        "liquido_dia": (round(sum(liquidos), 4) if liquidos else None),
        "n_trades_dia": len(liquidos),
        "posicao": pos_lista[0] if pos_lista else None,
        "posicoes": pos_lista,
        "posicao_desconhecida": pos_lista is None,
        "leque": pares[:4],
        "meta_dia": meta,
        "historico": hist,
        "vida": _vida_enxuta(vida, ts, pos_lista),
    }


def validar_snapshot(dados, agora=None):
    """Snapshot dict valido ou None. Rejeita: nao-dict, versao
    desconhecida, sem ts, ts no futuro (>5 min), velho demais
    (>24 h) e qualquer chave de segredo."""
    import time
    if not isinstance(dados, dict) or dados.get("versao") != 1:
        return None
    ts = _num(dados.get("ts"))
    if ts is None:
        return None
    agora = float(agora) if agora is not None else time.time()
    if ts > agora + 300 or agora - ts > IDADE_MAX_S:
        return None
    if tem_segredo(dados):
        return None
    return dados


def bloco_do_snapshot(snap):
    """Bloco no formato de zeus_painel_trader.montar_bloco, marcado
    stale com a hora do snapshot (painel avisa a fonte/hora)."""
    ts = _num(snap.get("ts")) or 0
    return {
        "saldo": {"valor": _num(snap.get("saldo")),
                  "ts": snap.get("saldo_ts")},
        "leque": {"vagas": [{"par": p} for p in snap.get("leque") or []]},
        "posicao_aberta": snap.get("posicao"),
        "leitura": {"vivo": ("falha" if snap.get("posicao_desconhecida")
                             else "ok")},
        "lido_as": _hora_br(ts) if ts else None,
        "_stale_ts": _hora_br(ts) if ts else "snapshot",
        "_fonte": "snapshot GitHub",
        "vida": snap.get("vida"),
    }


def deve_publicar(ultimo_ts, agora, evento=False,
                  intervalo=INTERVALO_S, min_evento_s=20):
    """True p/ publicar: primeira vez, venceu o intervalo, ou evento
    de trade (com anti-spam de min_evento_s entre publicacoes)."""
    if not ultimo_ts:
        return True
    decorrido = float(agora) - float(ultimo_ts)
    if evento:
        return decorrido >= min_evento_s
    return decorrido >= intervalo
