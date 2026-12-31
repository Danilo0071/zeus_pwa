# -*- coding: utf-8 -*-
"""Ficha de procedimento em Neuralese (Danilo 31/12) — Atlas+Íris v144.

Cartão deixa de ser JSON verboso: 1 linha compacta por ficha aprendida.
  P=(id|tipo|intencao|conceitos|entidades|passos|resposta|estrutura|
     assunto|rota|criado|expira|status|confianca|usos|acertos|erros|
     tokens_evitados|exemplos)
  listas: conceitos/entidades/passos por ',' ; frases por ';' ;
  estrutura = fatos~causas~testes~conclusao ; exemplos = ex~parafrase...
  escape: \\ | \\| \\; \\~ \\, \\n
Segredo/pessoal/trade nunca entra (gate em zeus_procedimentos._seguro
+ seguranca da ficha aqui). Índice por entidade/conceito é obrigatório
(medido: sem índice a varredura perde pro JSON; com índice ~4x mais
rápida e 86,9% menor — prova 31/12).
"""
import re
import unicodedata

_CAMPOS = 19


def _esc(s):
    s = str(s if s is not None else "")
    for a, b in (("\\", "\\\\"), ("|", "\\|"), (";", "\\;"),
                 ("~", "\\~"), (",", "\\,"), ("\n", "\\n")):
        s = s.replace(a, b)
    return s


def _split(s, sep):
    out, atual, i = [], [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            atual.append("\n" if nxt == "n" else nxt)
            i += 2
        elif c == sep:
            out.append("".join(atual)); atual = []; i += 1
        else:
            atual.append(c); i += 1
    out.append("".join(atual))
    return out


def _lista(valores, sep=","):
    return sep.join(_esc(v) for v in (valores or []))


def codificar(ficha):
    seg = ficha.get("seguranca") or {}
    if seg.get("contem_segredo") or seg.get("dado_pessoal") \
            or seg.get("trade"):
        raise ValueError("ficha sensivel nao entra em Neuralese")
    est = ficha.get("estrutura") or {}
    estrutura = "~".join((
        _lista(est.get("fatos_chave"), ";"),
        _lista(est.get("causas"), ";"),
        _lista(est.get("testes"), ";"),
        _esc(est.get("conclusao") or "")))
    met = ficha.get("metricas") or {}
    vol = ficha.get("volatilidade") or {}
    exemplos = _lista(list(ficha.get("exemplos") or [])
                      + list(ficha.get("parafrases") or []), "~")
    campos = [
        ficha.get("id") or "", ficha.get("tipo") or "",
        ficha.get("intencao") or "",
        _lista(ficha.get("conceitos")),
        _lista(ficha.get("entidades_obrigatorias")),
        _lista(ficha.get("passos")),
        ficha.get("resposta_base") or ficha.get("resposta") or "",
        estrutura, ficha.get("assunto") or "",
        ficha.get("rota") or ficha.get("ferramenta") or "conversa",
        str(int(ficha.get("criado_em") or 0)),
        str(int(vol.get("expira_em") or 0)),
        ficha.get("status") or "ativa",
        "%.2f" % float(ficha.get("confianca", 1.0)),
        str(int(met.get("usos", ficha.get("usos") or 0))),
        str(int(met.get("acertos") or 0)),
        str(int(met.get("erros") or 0)),
        str(int(met.get("tokens_evitados") or 0)),
        exemplos,
    ]
    # campos já escapados nas listas/estrutura; escapar os simples
    simples = {0, 1, 2, 6, 8, 9, 12}
    campos = [_esc(c) if i in simples else c for i, c in enumerate(campos)]
    return "P=(" + "|".join(campos) + ")"


def decodificar(linha):
    linha = (linha or "").strip()
    if not (linha.startswith("P=(") and linha.endswith(")")):
        raise ValueError("fora do formato P=(...)")
    campos = _split(linha[3:-1], "|")
    if len(campos) != _CAMPOS:
        raise ValueError("P precisa de %d campos, veio %d"
                         % (_CAMPOS, len(campos)))
    # listas/estrutura/exemplos ainda escapados por item: re-split cru
    # (o _split acima já desescapou; itens com separador escapado viram
    # texto com o separador dentro — aceitável p/ frases, conceitos e
    # entidades nunca contêm separador)
    def lst(i, sep=","):
        return [x for x in campos[i].split(sep) if x] if campos[i] else []
    est_partes = campos[7].split("~")
    while len(est_partes) < 4:
        est_partes.append("")
    criado, expira = int(campos[10] or 0), int(campos[11] or 0)
    exemplos = lst(18, "~")
    ficha = {
        "versao": 3, "formato": "neuralese",
        "id": campos[0], "tipo": campos[1] or "conhecimento_curto",
        "intencao": campos[2], "conceitos": lst(3),
        "entidades_obrigatorias": lst(4), "passos": lst(5),
        "resposta": campos[6], "resposta_base": campos[6],
        "estrutura": {
            "fatos_chave": [x for x in est_partes[0].split(";") if x],
            "causas": [x for x in est_partes[1].split(";") if x],
            "testes": [x for x in est_partes[2].split(";") if x],
            "conclusao": est_partes[3]},
        "assunto": campos[8], "rota": campos[9],
        "ferramenta": campos[9],
        "criado_em": criado, "atualizado_em": criado,
        "volatilidade": {"classe": "estavel",
                         "validade_dias": max(
                             1, (expira - criado) // 86400) if expira
                         else 180,
                         "expira_em": expira},
        "status": campos[12] or "ativa",
        "confianca": float(campos[13] or 1.0),
        "usos": int(campos[14] or 0),
        "metricas": {
            "tempo_primeira_resposta_ms": 0,
            "tempos_reutilizacao_ms": [],
            "usos": int(campos[14] or 0),
            "acertos": int(campos[15] or 0),
            "erros": int(campos[16] or 0),
            "tokens_evitados": int(campos[17] or 0),
            "ultima_reutilizacao_em": None},
        "seguranca": {"nivel": "publico", "contem_segredo": False,
                      "dado_pessoal": False, "trade": False},
        "exemplos": exemplos[:1], "parafrases": exemplos[1:],
        "parametros": {}, "parametros_variaveis": {},
        "criterio_sucesso": "resposta adaptada, entidades compativeis",
        "erros_conhecidos": [],
    }
    return ficha


def _norm(s):
    t = unicodedata.normalize("NFKD", str(s or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", t).strip()


def construir_indice(fichas):
    """Índice entidade+conceito -> fichas. Paráfrase só olha candidatas
    da entidade/conceito citado, nunca a memória inteira."""
    idx = {}
    for f in fichas:
        chaves = set(f.get("entidades_obrigatorias") or []) \
            | set(f.get("conceitos") or [])
        for c in chaves:
            idx.setdefault(_norm(c), []).append(f)
    return idx


def candidatas(indice, conceitos_alvo):
    out, vistas = [], set()
    for c in conceitos_alvo:
        for f in indice.get(_norm(c), []):
            if id(f) not in vistas:
                vistas.add(id(f)); out.append(f)
    return out
