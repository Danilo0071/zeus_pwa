"""Meta do dia e recuperacao real do trader ("meta de hoje 30").

Modulo stdlib, mesmo molde de agentes/zeus_estoque.py: quem chama
injeta o B2 (b2_get/b2_existe/b2_put) e nada aqui toca rede/LLM.
Chave ``memoria/meta_dia.json`` (allowlist REGRA-B2, TTL 300 s).

Formato gravado::

    {"data": "2026-12-13", "meta_dia": 15.0,
     "recuperacao_alvo": 35.18, "meta_ontem": 30.0,
     "liquido_ontem": -5.18,
     "origem": "meta dobrada 12/12 ordem Danilo",
     "atualizado_em": "2026-12-13T12:20:00-03:00"}

Por que existe: o painel da meta calculava a recuperacao pelo piso
de US$ 15 do dia anterior com registro — em 13/12 isso dava
"faltam 17,19 de 20,18", mas a meta de 12/12 foi DOBRADA por ordem
do Danilo (US$ 30) e o dia fechou -5,18: a recuperacao real e
35,18, igual ao painel da Muse. Sem gravar a meta de cada dia,
nenhum painel acerta isso depois.

Regras:
* Virada de dia (resumo horario do bot chama ``garantir_meta_dia``):
  se o arquivo nao e de hoje, meta_ontem = meta registrada de ontem
  (ou o piso 15), liquido_ontem = soma do campo ``liquido`` dos
  trades fechados ontem no historico, recuperacao_alvo =
  max(0, meta_ontem - liquido_ontem) e meta_dia volta ao piso 15
  (o Danilo ajusta falando "meta de hoje 30").
* Migracao unica e transparente: na primeira execucao em
  2026-12-13 sem arquivo, semeia a meta dobrada de 12/12 (ordem
  real do Danilo, documentada na ``origem``). Nenhum outro dia tem
  numero semeado — dali em diante tudo e calculado do historico.
* B2 ilegivel nunca vira "ausente" (mesma regra dos gastos/estoque):
  leitura falha = nada gravado, nunca sobrescreve o que nao leu.
* Historico ilegivel na virada = nao grava (alvo errado e pior que
  alvo atrasado; o proximo resumo horario tenta de novo).
"""

import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

META_DIA_CHAVE = "memoria/meta_dia.json"
META_PADRAO_USDT = 15.0
META_DIA_MAX_BYTES = 16 * 1024
BRASILIA = timezone(timedelta(hours=-3))

# Migracao unica (13/12/2026): meta de 12/12 dobrada por ordem do
# Danilo (+US$ 30 p/ compensar dias parados), dia fechou -5,18 pelo
# saldo -> faltaram 35,18. So semeia se o arquivo nao existir E for
# exatamente este dia; depois disso a virada calcula do historico.
_MIGRACAO_DATA = date(2026, 12, 13)
_MIGRACAO = {"meta_dia": 15.0, "recuperacao_alvo": 35.18,
             "meta_ontem": 30.0, "liquido_ontem": -5.18,
             "origem": "meta dobrada 12/12 ordem Danilo"}

__all__ = ["META_DIA_CHAVE", "META_PADRAO_USDT", "parse_comando_meta",
           "liquido_do_dia", "calcular_meta_dia", "carregar_meta_dia",
           "salvar_meta_dia", "garantir_meta_dia", "ajustar_meta_dia",
           "recuperacao_exibida", "normalizar_meta_dia"]


def _num(valor):
    try:
        if valor is None or isinstance(valor, bool):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip(" .!?")


def _numero_br(token):
    """'35,18'/'35.18'/'1.000,50'/'30' -> float ou None."""
    token = str(token or "").strip()
    if not re.fullmatch(r"\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?",
                        token):
        return None
    if "," in token:
        token = token.replace(".", "").replace(",", ".")
    try:
        return float(token)
    except ValueError:
        return None


_NUM = r"(\d[\d.,]*)"
_MOEDA = r"(?:\s*(?:dolares|dolar|usd|us\$|usdt))?"


def parse_comando_meta(texto):
    """{"campo": "meta_dia"|"recuperacao_alvo", "valor": float} ou
    None. So frase natural inteira com numero claro — "qual e a meta
    de hoje?" (pergunta) e conversa sobre meta NAO interceptam."""
    n = _norm(texto)
    if not n:
        return None
    m = re.fullmatch(
        r"(?:zeus[ ,]+)?(?:a\s+)?meta\s+(?:de\s+)?hoje\s*"
        r"(?:e|eh|=|:|vai ser|fica em|passa a ser)?\s*" + _NUM + _MOEDA, n)
    if not m:
        m = re.fullmatch(
            r"(?:zeus[ ,]+)?(?:a\s+)?meta\s+do\s+dia\s*"
            r"(?:e|eh|=|:|vai ser|fica em|passa a ser)?\s*" + _NUM + _MOEDA, n)
    if m:
        valor = _numero_br(m.group(1))
        if valor is not None and 0 < valor <= 100000:
            return {"campo": "meta_dia", "valor": round(valor, 2)}
        return None
    m = re.fullmatch(
        r"(?:zeus[ ,]+)?(?:a\s+)?recuperacao\s+(?:de\s+)?hoje\s*"
        r"(?:e|eh|=|:|vai ser|fica em|passa a ser)?\s*" + _NUM + _MOEDA, n)
    if not m:
        m = re.fullmatch(
            r"(?:zeus[ ,]+)?(?:a\s+)?recuperacao\s+do\s+dia\s*"
            r"(?:e|eh|=|:|vai ser|fica em|passa a ser)?\s*" + _NUM + _MOEDA, n)
    if m:
        valor = _numero_br(m.group(1))
        if valor is not None and 0 <= valor <= 100000:
            return {"campo": "recuperacao_alvo", "valor": round(valor, 2)}
    return None


def _dia_civil_br(ts_epoch):
    ts = _num(ts_epoch)
    if ts is None:
        return None
    return (datetime.fromtimestamp(ts, tz=timezone.utc)
            - timedelta(hours=3)).date()


def _ts_epoch(valor):
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip()
    if not texto:
        return None
    try:
        return float(texto)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(
            texto.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def liquido_do_dia(historico, dia):
    """Soma do ``liquido`` dos trades fechados no dia civil ``dia``.

    None = sem fechamento legivel naquele dia (nao e zero inventado;
    quem chama decide o que fazer com a ausencia)."""
    if not isinstance(historico, list):
        return None
    liquidos = []
    for t in historico:
        if not isinstance(t, dict):
            continue
        sai = _ts_epoch(t.get("saida_ts"))
        if sai is None or _dia_civil_br(sai) != dia:
            continue
        liq = _num(t.get("liquido"))
        if liq is not None:
            liquidos.append(liq)
    return round(sum(liquidos), 2) if liquidos else None


def normalizar_meta_dia(dados):
    """Dict limpo {data, meta_dia, recuperacao_alvo, meta_ontem,
    liquido_ontem, origem, atualizado_em} ou None se nao presta."""
    if not isinstance(dados, dict):
        return None
    try:
        dia = date.fromisoformat(str(dados.get("data") or "")[:10])
    except ValueError:
        return None
    meta = _num(dados.get("meta_dia"))
    alvo = _num(dados.get("recuperacao_alvo"))
    if meta is None or meta <= 0 or alvo is None or alvo < 0:
        return None
    return {
        "data": dia.isoformat(),
        "meta_dia": round(meta, 2),
        "recuperacao_alvo": round(alvo, 2),
        "meta_ontem": (round(_num(dados.get("meta_ontem")), 2)
                       if _num(dados.get("meta_ontem")) is not None
                       else None),
        "liquido_ontem": (round(_num(dados.get("liquido_ontem")), 2)
                          if _num(dados.get("liquido_ontem")) is not None
                          else None),
        "origem": str(dados.get("origem") or "")[:120],
        "atualizado_em": str(dados.get("atualizado_em") or "")[:40],
    }


def calcular_meta_dia(hoje, historico, anterior=None, agora=None):
    """Dict da meta de ``hoje`` calculado do historico (puro).

    meta_ontem so vem do registro anterior se ele for exatamente de
    ontem; senao o piso. Dia ontem sem fechamento legivel conta como
    liquido 0 no alvo (meta inteira por recuperar), mas
    liquido_ontem fica None — ausencia registrada, nao zero fingido.
    """
    ontem = hoje - timedelta(days=1)
    ant = normalizar_meta_dia(anterior)
    meta_ontem = (ant["meta_dia"]
                  if ant and ant["data"] == ontem.isoformat()
                  else META_PADRAO_USDT)
    liquido_ontem = liquido_do_dia(historico, ontem)
    alvo = max(0.0, meta_ontem - (liquido_ontem or 0.0))
    agora_dt = agora if isinstance(agora, datetime) \
        else datetime.now(BRASILIA)
    if agora_dt.tzinfo is None:
        agora_dt = agora_dt.replace(tzinfo=BRASILIA)
    return {
        "data": hoje.isoformat(),
        "meta_dia": META_PADRAO_USDT,
        "recuperacao_alvo": round(alvo, 2),
        "meta_ontem": round(meta_ontem, 2),
        "liquido_ontem": liquido_ontem,
        "origem": "virada de dia (historico de trades)",
        "atualizado_em": agora_dt.isoformat(timespec="seconds"),
    }


def carregar_meta_dia(b2_get, b2_existe):
    """(dados|None, erro, existe) — distingue ausente de ilegivel:
    ausente = (None, False, False); ilegivel = (None, True, True)."""
    try:
        bruto = b2_get(META_DIA_CHAVE)
    except Exception:
        return None, True, True
    if bruto is None:
        try:
            existe = bool(b2_existe(META_DIA_CHAVE))
        except Exception:
            return None, True, True
        return None, existe, existe
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return None, True, True
    limpo = normalizar_meta_dia(dados)
    if limpo is None:
        return None, True, True
    return limpo, False, True


def salvar_meta_dia(b2_put, dados):
    limpo = normalizar_meta_dia(dados)
    if limpo is None:
        return False
    try:
        bruto = json.dumps(limpo, ensure_ascii=False).encode("utf-8")
        if len(bruto) > META_DIA_MAX_BYTES:
            return False
        r = b2_put(META_DIA_CHAVE, bruto)
        return bool(r[0] if isinstance(r, tuple) else r)
    except Exception:
        return False


def garantir_meta_dia(b2_get, b2_existe, b2_put, historico, agora=None):
    """Garante o registro de hoje; devolve (dados|None, gravou, motivo).

    Nunca levanta e nunca sobrescreve arquivo ilegivel. ``historico``
    None = nao consegui ler (virada adia); lista vazia = sem trades.
    """
    agora_dt = agora if isinstance(agora, datetime) \
        else datetime.now(BRASILIA)
    if agora_dt.tzinfo is None:
        agora_dt = agora_dt.replace(tzinfo=BRASILIA)
    hoje = agora_dt.astimezone(BRASILIA).date()
    dados, erro, _existe = carregar_meta_dia(b2_get, b2_existe)
    if erro:
        return None, False, "meta_dia.json ilegivel; nao sobrescrevi"
    if dados and dados["data"] == hoje.isoformat():
        return dados, False, "ja e de hoje"
    if dados is None and hoje == _MIGRACAO_DATA:
        novo = dict(_MIGRACAO, data=hoje.isoformat(),
                    atualizado_em=agora_dt.isoformat(timespec="seconds"))
        ok = salvar_meta_dia(b2_put, novo)
        return novo, ok, "migracao unica 13/12 (meta dobrada de 12/12)"
    if historico is None:
        return dados, False, "historico ilegivel; virada adiada"
    novo = calcular_meta_dia(hoje, historico, anterior=dados,
                             agora=agora_dt)
    ok = salvar_meta_dia(b2_put, novo)
    return novo, ok, ("virada de dia gravada" if ok
                      else "virada calculada, escrita falhou")


def _fmt_usd(valor):
    txt = "%.2f" % abs(float(valor))
    inteiro, _, frac = txt.partition(".")
    grupos = []
    while len(inteiro) > 3:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.append(inteiro)
    sinal = "−" if valor < 0 else ""
    return "%sUS$ %s,%s" % (sinal, ".".join(reversed(grupos)), frac)


def ajustar_meta_dia(b2_get, b2_existe, b2_put, texto, historico=None,
                     agora=None):
    """(ok, mensagem) do comando natural; (False, None) se a frase
    nao e comando de meta (o fluxo normal do chat segue)."""
    cmd = parse_comando_meta(texto)
    if cmd is None:
        return False, None
    agora_dt = agora if isinstance(agora, datetime) \
        else datetime.now(BRASILIA)
    if agora_dt.tzinfo is None:
        agora_dt = agora_dt.replace(tzinfo=BRASILIA)
    dados, _gravou, _motivo = garantir_meta_dia(
        b2_get, b2_existe, b2_put, historico, agora=agora_dt)
    if dados is None:
        return False, ("Não consegui ler a meta do dia no B2 agora — "
                       "não gravei nada. Tenta de novo em um minuto.")
    dados = dict(dados)
    dados[cmd["campo"]] = cmd["valor"]
    dados["origem"] = "comando do Danilo"
    dados["atualizado_em"] = agora_dt.isoformat(timespec="seconds")
    if not salvar_meta_dia(b2_put, dados):
        return False, ("Não consegui salvar a meta do dia no B2 agora. "
                       "Tenta de novo em um minuto.")
    if cmd["campo"] == "meta_dia":
        return True, ("Meta de hoje ajustada para %s. Recuperação "
                      "segue em %s." % (_fmt_usd(dados["meta_dia"]),
                                        _fmt_usd(dados["recuperacao_alvo"])))
    return True, ("Recuperação de hoje ajustada para %s. Meta do dia "
                  "segue em %s." % (_fmt_usd(dados["recuperacao_alvo"]),
                                    _fmt_usd(dados["meta_dia"])))


def recuperacao_exibida(meta_dia, liquido_hoje, dia):
    """{alvo, resta, feito} do registro gravado, ou None.

    So vale para o dia do registro (``dia`` date) e alvo > 0.
    resta = max(0, alvo - max(0, liquido de hoje)) — 13/12:
    alvo 35,18, liquido +2,98 -> faltam 32,20, igual a Muse."""
    dados = normalizar_meta_dia(meta_dia)
    if dados is None or dados["data"] != dia.isoformat():
        return None
    alvo = dados["recuperacao_alvo"]
    if alvo <= 0:
        return None
    feito = max(0.0, _num(liquido_hoje) or 0.0)
    return {"alvo": alvo, "feito": round(feito, 2),
            "resta": round(max(0.0, alvo - feito), 2)}
