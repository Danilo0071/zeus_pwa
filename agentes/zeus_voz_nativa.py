"""Voz nativa iOS (sugestao do Danilo): reconhecimento no aparelho
(SFSpeechRecognizer pt-BR), fala no aparelho (AVSpeechSynthesizer
pt-BR, voz unica masculina grave), servidor entrega a resposta em
frases (streaming NDJSON) para o iPhone comecar a falar na primeira
frase, sem esperar TTS de servidor. Fim de fala e barge-in sao
decididos no cliente; aqui ficam as regras puras testaveis.
"""
import json
import re

# Voz unica: mesma identidade em todo o app. Cliente escolhe a melhor
# voz masculina pt-BR instalada (enhanced/premium primeiro); sem ela,
# silencio + texto na tela, nunca segunda voz.
VOZ_UNICA = {"idioma": "pt-BR", "genero": "masculino",
             "pitch": 0.72, "rate": 0.46}

_ABREV = {"sr", "sra", "dr", "dra", "ex", "etc", "obs", "av", "pág", "pag"}
_FIM = re.compile(r"([.!?…]+)(\s+|$)")


def dividir_frases(texto, max_chars=110, primeiro_max=70):
    """Resposta -> frases falaveis. Primeira curta (primeiro som
    rapido); nao quebra decimal (12,5 / 1.5), abreviatura nem URL."""
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    if not texto:
        return []
    frases, atual = [], ""
    tokens = texto.split(" ")
    for tok in tokens:
        candidato = (atual + " " + tok).strip()
        limite = primeiro_max if not frases else max_chars
        fecha = bool(_FIM.search(tok)) and not _eh_decimal_ou_abrev(tok)
        if atual and len(candidato) > limite and (fecha or len(atual) >= 40):
            frases.append(atual)
            atual = tok
        else:
            atual = candidato
        if fecha and len(atual) >= 25:
            frases.append(atual)
            atual = ""
    if atual:
        frases.append(atual)
    # Junta rabo curto na frase anterior (nao fala "Sim." solto no fim
    # se veio colado), mas mantem a primeira frase como esta.
    if len(frases) > 2 and len(frases[-1]) < 12:
        frases[-2] = frases[-2] + " " + frases[-1]
        frases.pop()
    return frases


def _eh_decimal_ou_abrev(tok):
    limpo = tok.strip("()[]\"'").lower().rstrip(".")
    if limpo in _ABREV:
        return True
    return bool(re.search(r"\d\.\d", tok)) or "://" in tok or tok.count(".") > 1


def eventos_frases(resposta):
    """dict de /conversa ou texto -> eventos NDJSON do streaming.
    inicio sai antes do calculo (cliente sabe que pegou); frase por
    frase; fim com a resposta inteira p/ balao e historico."""
    if isinstance(resposta, dict):
        texto = str(resposta.get("resposta") or resposta.get("texto") or "")
        extra = {k: v for k, v in resposta.items()
                 if k not in ("resposta", "texto")}
    else:
        texto, extra = str(resposta or ""), {}
    frases = dividir_frases(texto)
    for i, frase in enumerate(frases):
        yield {"tipo": "frase", "seq": i, "frase": frase,
               "ultima": i == len(frases) - 1, "voz": VOZ_UNICA}
    fim = {"tipo": "fim", "resposta": texto, "frases": len(frases)}
    fim.update(extra)
    yield fim


def linha_ndjson(evento):
    return (json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8")


def fim_de_fala(texto_parcial, silencio_ms, final=False):
    """Regra de fim de fala (espelho da do cliente Swift): resultado
    final do reconhecedor despacha na hora; parcial estavel por
    900 ms despacha; frase curta (<3 palavras) espera 1,4 s para nao
    cortar o Danilo no meio. Vazio nunca despacha."""
    palavras = len(str(texto_parcial or "").split())
    if palavras == 0:
        return False
    if final:
        return True
    return silencio_ms >= (900 if palavras >= 3 else 1400)
