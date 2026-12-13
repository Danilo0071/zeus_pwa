"""Controle de material do usuario ("usei 30 metros de cabo drop").

Modulo stdlib, mesmo molde de agentes/zeus_gastos.py: o bot injeta o
B2 (b2_get/b2_existe/b2_put) e nada aqui toca rede/LLM. Chave
``memoria/estoque.json`` (allowlist REGRA-B2, TTL 300 s).

Formato gravado::

    {"itens": {"cabo drop": {"qtd": 120.0, "unidade": "metros"}},
     "movimentos": [{"ts": ISO-03, "tipo": "entrada"|"saida",
                     "item": "cabo drop", "qtd": 30.0,
                     "unidade": "metros", "saldo": 90.0,
                     "descricao": frase, "origem": "telegram"}]}

Saldo nunca negativo: saida maior que o estoque baixa so o que existe
(trava em zero) e a resposta avisa quanto faltou. B2 ilegivel nunca
vira "ausente" (mesma regra dos gastos): leitura falha = nada gravado.
"""

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

ESTOQUE_CHAVE = "memoria/estoque.json"
ESTOQUE_MAX_MOVIMENTOS = 500
ESTOQUE_MAX_BYTES = 256 * 1024
BRASILIA = timezone(timedelta(hours=-3))

__all__ = ["ESTOQUE_CHAVE", "detectar_estoque", "parse_estoque",
           "carregar_estoque", "salvar_estoque", "movimentar_estoque",
           "consultar_estoque"]

_UNIDADES = {
    "metro": "metros", "metros": "metros", "m": "metros",
    "unidade": "unidades", "unidades": "unidades", "un": "unidades",
    "und": "unidades", "peca": "unidades", "pecas": "unidades",
    "caixa": "caixas", "caixas": "caixas",
    "rolo": "rolos", "rolos": "rolos",
    "pacote": "pacotes", "pacotes": "pacotes",
    "par": "pares", "pares": "pares",
    "kg": "kg", "quilo": "kg", "quilos": "kg",
}
_EXTENSO = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
    "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
    "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "quinze": 15,
    "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
    "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90,
    "cem": 100, "cento": 100, "duzentos": 200, "trezentos": 300,
    "quinhentos": 500, "mil": 1000,
}
_VERBOS_ENTRADA = ("chegaram", "chegou", "comprei", "recebi",
                   "entraram", "entrou", "adicionei", "adiciona")
_VERBOS_SAIDA = ("usei", "gastei", "instalei", "retirei", "tirei",
                 "saiu", "sairam")
_DINHEIRO = ("r$", "reais", "real", "dinheiro")


def _norm(texto):
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = "".join(c if (c.isalnum() or c in ",." or c.isspace()) else " "
                for c in t)
    return re.sub(r"\s+", " ", t).strip(" .")


def _numero(token):
    token = token.strip(".,")
    if token in _EXTENSO:
        return float(_EXTENSO[token])
    try:
        return float(token.replace(".", "").replace(",", ".")
                     if "," in token else token)
    except ValueError:
        return None


def _limpar_item(txt):
    txt = re.sub(r"^(de|do|da|dos|das|o|a|os|as|um|uma)\s+", "", txt)
    txt = re.sub(r"\s+(hoje|ontem|agora|ai|aqui)$", "", txt)
    return txt.strip()[:60]


def parse_estoque(texto):
    """Dict {acao, item, qtd, unidade} ou None (sem confianca = None,
    o fluxo normal do chat segue). acao: entrada|saida|consulta|listar."""
    n = _norm(texto)
    if not n or any(d in n for d in _DINHEIRO):
        return None
    if re.search(r"\b(lista|listar|mostra|mostrar)\b.*\b(material|estoque)\b", n) \
            or re.search(r"\bo que (eu )?tenho de material\b", n) \
            or n in ("meu material", "meu estoque"):
        return {"acao": "listar", "item": None, "qtd": None, "unidade": None}
    m = re.search(r"\bquanto (?:de )?(.+?) (?:eu )?tenho\b", n) or \
        re.search(r"\bquanto (?:eu )?tenho de (.+)$", n)
    if m:
        item = _limpar_item(m.group(1))
        if item and item not in ("material", "estoque"):
            return {"acao": "consulta", "item": item, "qtd": None,
                    "unidade": None}
        return {"acao": "listar", "item": None, "qtd": None, "unidade": None}
    verbos = [(v, "entrada") for v in _VERBOS_ENTRADA] + \
             [(v, "saida") for v in _VERBOS_SAIDA]
    for verbo, acao in verbos:
        m = re.match(r"(?:zeus[ ,]+)?%s\s+(.+)$" % verbo, n)
        if not m:
            continue
        resto = m.group(1)
        # "30 metros de cabo drop" | "dez roteadores" | "cabo drop 30 metros"
        m2 = re.match(r"([\w.,]+)\s+(?:(\w+)\s+)?(?:de\s+)?(.+)$", resto)
        if not m2:
            return None
        qtd = _numero(m2.group(1))
        if qtd is None or qtd <= 0:
            return None
        unidade = _UNIDADES.get(m2.group(2) or "")
        if verbo == "gastei" and not unidade:
            return None  # "gastei 120 de gasolina" e gasto, nao estoque
        if unidade:
            item = _limpar_item(m2.group(3))
        else:
            item = _limpar_item(((m2.group(2) or "") + " " +
                                 m2.group(3)).strip())
            unidade = "unidades"
        if not item or len(item) < 3:
            return None
        return {"acao": acao, "item": item, "qtd": qtd, "unidade": unidade}
    return None


def detectar_estoque(texto):
    """True so quando o padrao casa com confianca (portao do bot)."""
    return parse_estoque(texto) is not None


def carregar_estoque(b2_get, b2_existe):
    """(dados, erro) — mesmo contrato de carregar_gastos."""
    vazio = {"itens": {}, "movimentos": []}
    try:
        bruto = b2_get(ESTOQUE_CHAVE)
    except Exception:
        return vazio, True
    if bruto is None:
        try:
            return vazio, bool(b2_existe(ESTOQUE_CHAVE))
        except Exception:
            return vazio, True
    try:
        if isinstance(bruto, (bytes, bytearray)):
            bruto = bytes(bruto).decode("utf-8")
        dados = bruto if isinstance(bruto, dict) else json.loads(bruto)
    except Exception:
        return vazio, True
    if not isinstance(dados, dict) or not isinstance(dados.get("itens"), dict):
        return vazio, True
    itens = {}
    for nome, info in dados["itens"].items():
        try:
            qtd = max(0.0, float((info or {}).get("qtd") or 0))
        except (TypeError, ValueError):
            continue
        itens[str(nome)[:60]] = {
            "qtd": qtd,
            "unidade": str((info or {}).get("unidade") or "unidades")[:20]}
    movs = dados.get("movimentos")
    return {"itens": itens,
            "movimentos": movs[-ESTOQUE_MAX_MOVIMENTOS:]
            if isinstance(movs, list) else []}, False


def salvar_estoque(b2_put, dados):
    try:
        dados = {"itens": dados.get("itens") or {},
                 "movimentos": (dados.get("movimentos") or [])
                 [-ESTOQUE_MAX_MOVIMENTOS:]}
        bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        while len(bruto) > ESTOQUE_MAX_BYTES and dados["movimentos"]:
            dados["movimentos"].pop(0)
            bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        if len(bruto) > ESTOQUE_MAX_BYTES:
            return False
        r = b2_put(ESTOQUE_CHAVE, bruto)
        return bool(r[0] if isinstance(r, tuple) else r)
    except Exception:
        return False


def _fmt(qtd):
    return str(int(qtd)) if float(qtd) == int(qtd) else \
        ("%.2f" % qtd).replace(".", ",").rstrip("0").rstrip(",")


def _achar(itens, item):
    """Chave existente que casa com o item (plural tolerante) ou None."""
    if item in itens:
        return item
    alvo = item.rstrip("s")
    for chave in itens:
        if chave.rstrip("s") == alvo or alvo in chave or chave in item:
            return chave
    return None


def movimentar_estoque(b2_get, b2_existe, b2_put, texto, agora=None,
                       origem="telegram"):
    """(ok, mensagem) para entrada/saida. Nunca promete sem gravar."""
    p = parse_estoque(texto)
    if p is None or p["acao"] not in ("entrada", "saida"):
        return False, ("Não entendi o material. Ex.: \"chegaram 10 "
                       "roteadores\" ou \"usei 30 metros de cabo drop\".")
    dados, erro = carregar_estoque(b2_get, b2_existe)
    if erro:
        return False, ("Não consegui ler seu estoque no B2 agora — "
                       "não gravei nada. Tenta de novo em um minuto.")
    chave = _achar(dados["itens"], p["item"]) or p["item"]
    atual = dados["itens"].get(chave, {"qtd": 0.0, "unidade": p["unidade"]})
    aviso = ""
    if p["acao"] == "entrada":
        saldo = atual["qtd"] + p["qtd"]
    else:
        saldo = atual["qtd"] - p["qtd"]
        if saldo < 0:
            aviso = (" Atenção: você só tinha %s %s — baixei até zerar, "
                     "faltaram %s." % (_fmt(atual["qtd"]), atual["unidade"],
                                       _fmt(-saldo)))
            saldo = 0.0
    dados["itens"][chave] = {"qtd": saldo, "unidade": p["unidade"]}
    agora_dt = agora if isinstance(agora, datetime) else \
        datetime.now(BRASILIA)
    if agora_dt.tzinfo is None:
        agora_dt = agora_dt.replace(tzinfo=BRASILIA)
    dados["movimentos"].append({
        "ts": agora_dt.isoformat(timespec="seconds"), "tipo": p["acao"],
        "item": chave, "qtd": p["qtd"], "unidade": p["unidade"],
        "saldo": saldo,
        "descricao": re.sub(r"\s+", " ", str(texto or "")).strip()[:200],
        "origem": origem})
    if not salvar_estoque(b2_put, dados):
        return False, ("Não consegui salvar o estoque no B2 agora. "
                       "Tenta de novo em um minuto.")
    verbo = "Entrou" if p["acao"] == "entrada" else "Baixei"
    return True, ("%s %s %s de %s. Saldo: %s %s.%s"
                  % (verbo, _fmt(p["qtd"]), p["unidade"], chave,
                     _fmt(saldo), p["unidade"], aviso))


def consultar_estoque(b2_get, b2_existe, texto):
    """(ok, mensagem) para consulta de um item ou listar tudo."""
    p = parse_estoque(texto)
    if p is None or p["acao"] not in ("consulta", "listar"):
        return False, ("Pergunta assim: \"quanto de cabo eu tenho?\" ou "
                       "\"lista meu material\".")
    dados, erro = carregar_estoque(b2_get, b2_existe)
    if erro:
        return False, ("Não consegui ler seu estoque no B2 agora. "
                       "Tenta de novo em um minuto.")
    itens = dados["itens"]
    if p["acao"] == "consulta":
        chave = _achar(itens, p["item"])
        if chave is None:
            return True, ("Não tenho %s no seu estoque ainda. "
                          "Fala \"chegaram X de %s\" que eu cadastro."
                          % (p["item"], p["item"]))
        info = itens[chave]
        return True, ("Você tem %s %s de %s."
                      % (_fmt(info["qtd"]), info["unidade"], chave))
    com_saldo = [(k, v) for k, v in sorted(itens.items()) if v["qtd"] > 0]
    if not com_saldo:
        return True, ("Seu estoque está vazio. Fala \"chegaram 10 "
                      "roteadores\" que eu começo a controlar.")
    linhas = ["Seu material:"]
    linhas += ["• %s: %s %s" % (k, _fmt(v["qtd"]), v["unidade"])
               for k, v in com_saldo]
    return True, "\n".join(linhas)
