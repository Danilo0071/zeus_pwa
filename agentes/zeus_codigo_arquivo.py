"""Pedido de codigo vira arquivo .py entregavel (16/12 v4).

Caso vivo: Danilo pediu codigo Python e o Zeus respondeu com uma
imagem Pollinations. Regra: codigo/script/Python/programa/arquivo
para baixar NUNCA e imagem. Imagem so com pedido explicito de
imagem/foto/desenho/avatar — e mesmo assim, se o pedido e codigo
que gera imagem, codigo vence.

Entrega: texto + codigo + bytes do .py (app: download_button;
Telegram: sendDocument), com py_compile ANTES de entregar.
Codigo invalido ou LLM fora = erro honesto, sem arquivo quebrado.
"""
import py_compile
import re
import tempfile
import unicodedata
from pathlib import Path


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


_CODIGO = (
    "codigo python", "codigo em python", "script python",
    "script em python", "programa em python", "programa python",
    "escreve um codigo", "escreva um codigo", "cria um codigo",
    "crie um codigo", "faz um codigo", "faca um codigo",
    "gera um codigo", "gere um codigo", "manda o codigo",
    "mande o codigo", "escreve um script", "escreva um script",
    "cria um script", "crie um script", "faz um script",
    "faca um script", "gera um script", "escreve um programa",
    "cria um programa", "faz um programa", "arquivo .py",
    "arquivo py", "para baixar", "pra baixar", "manda o arquivo",
    "mande o arquivo", "em python que", "python que",
)
_IMAGEM = (
    "imagem", "foto", "desenha", "desenhe", "desenho", "avatar",
    "ilustracao", "ilustração", "retrato", "wallpaper",
)


def eh_pedido_codigo(texto):
    n = _norm(texto)
    if any(c in n for c in _CODIGO):
        return True
    # Verbo de criacao + python/script/codigo em qualquer ordem.
    return bool(re.search(
        r"\b(escrev\w+|cria\w*|faz\w*|gera\w*|monta\w*|manda\w*)\b"
        r"[^.]{0,60}\b(python|script|codigo|programa)\b", n))


def eh_pedido_imagem_explicita(texto):
    """Imagem so explicita — e codigo sempre vence imagem."""
    if eh_pedido_codigo(texto):
        return False
    n = _norm(texto)
    return any(i in _norm(i) and _norm(i) in n for i in _IMAGEM)


def _slug(texto):
    n = _norm(texto)
    for tema in ("sonar", "clima", "tempo", "calculadora", "jogo",
                 "api", "grafico", "planilha", "telegram"):
        if tema in n:
            return "zeus_" + tema
    palavras = [p for p in re.findall(r"[a-z0-9]+", n)
                if p not in ("zeus", "escreve", "escreva", "cria",
                             "crie", "faz", "faca", "gera", "codigo",
                             "script", "programa", "python", "para",
                             "pra", "baixar", "arquivo", "manda",
                             "mande", "um", "uma", "que", "em", "de")]
    return "zeus_" + ("_".join(palavras[:3]) or "codigo")


_CODIGO_CLIMA = '''"""Clima de Ipatinga/MG via Open-Meteo (sem chave)."""
import json
import urllib.request

URL = ("https://api.open-meteo.com/v1/forecast?latitude=-19.4683"
       "&longitude=-42.5367&current=temperature_2m,"
       "apparent_temperature,relative_humidity_2m,wind_speed_10m"
       "&timezone=America%2FSao_Paulo")


def main():
    with urllib.request.urlopen(URL, timeout=10) as resp:
        dados = json.load(resp)
    atual = dados["current"]
    print("Ipatinga/MG")
    print("Temperatura:", atual["temperature_2m"], "°C")
    print("Sensação térmica:", atual["apparent_temperature"], "°C")
    print("Umidade:", atual["relative_humidity_2m"], "%")
    print("Vento:", atual["wind_speed_10m"], "km/h")
    print("Hora da leitura:", atual["time"])


if __name__ == "__main__":
    main()
'''

_CODIGO_SONAR = '''"""Sonar generico simulado no terminal (tempo real).

Varredura circular com alvos simulados — visualizacao generica,
sem Wi-Fi e sem leitura atraves de parede.
"""
import math
import random
import time

LARGURA = 61
ALTURA = 25


def desenhar(angulo, alvos):
    linhas = []
    for y in range(ALTURA):
        linha = []
        for x in range(LARGURA):
            dx = (x - LARGURA // 2) / (LARGURA // 2)
            dy = (y - ALTURA // 2) / (ALTURA // 2)
            raio = math.hypot(dx, dy)
            if raio > 1:
                linha.append(" ")
            elif any(abs(dx - ax) < 0.04 and abs(dy - ay) < 0.08
                     for ax, ay in alvos):
                linha.append("*")
            elif abs((math.degrees(math.atan2(-dy, dx)) - angulo
                      + 180) % 360 - 180) < 4:
                linha.append("/")
            elif abs(raio - 0.33) < 0.03 or abs(raio - 0.66) < 0.03:
                linha.append(".")
            else:
                linha.append(" ")
        linhas.append("".join(linha))
    return "\\n".join(linhas)


def main():
    random.seed(7)
    alvos = [(random.uniform(-0.8, 0.8), random.uniform(-0.8, 0.8))
             for _ in range(6)]
    angulo = 0
    try:
        while True:
            print("\\033[2J\\033[H" + desenhar(angulo, alvos))
            print("Sonar simulado — Ctrl+C para sair")
            angulo = (angulo + 6) % 360
            time.sleep(0.08)
    except KeyboardInterrupt:
        print("Sonar encerrado.")


if __name__ == "__main__":
    main()
'''


def _extrair_codigo(texto):
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", str(texto or ""),
                  re.S)
    return (m.group(1) if m else str(texto or "")).strip() + "\n"


def _compila(codigo):
    """py_compile real em arquivo temporario; (ok, erro)."""
    try:
        compile(codigo, "zeus_codigo.py", "exec")
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "zeus_codigo.py"
            caminho.write_text(codigo, encoding="utf-8")
            py_compile.compile(str(caminho), doraise=True)
        return True, ""
    except Exception as exc:  # noqa: BLE001 - erro honesto
        return False, "%s: %s" % (type(exc).__name__, exc)


def gerar(texto, llm_fn=None):
    """None = nao e pedido de codigo. Dict = entrega ou erro."""
    if not eh_pedido_codigo(texto):
        return None
    n = _norm(texto)
    aviso = ""
    if "sonar" in n:
        codigo = _CODIGO_SONAR
        if "wifi" in n or "wi-fi" in n or "parede" in n:
            aviso = ("Entreguei um sonar genérico simulado em tempo "
                     "real. Leitura de pessoa pelo Wi-Fi através de "
                     "parede eu não implemento.\n")
    elif any(t in n for t in ("clima", "sensacao termica",
                              "temperatura", "previsao do tempo")):
        codigo = _CODIGO_CLIMA
    elif llm_fn is not None:
        try:
            bruto = llm_fn(
                "Escreva codigo Python completo e executavel para: "
                + str(texto) + "\nResponda SOMENTE com o codigo, "
                "sem markdown e sem explicacoes. Docstrings curtas "
                "em portugues. Sem segredos, sem rede desnecessaria.",
                "codigo_arquivo")
            if isinstance(bruto, tuple):
                bruto = bruto[1] if len(bruto) > 1 else ""
            codigo = _extrair_codigo(bruto)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "erro": "LLM falhou: %s" % exc,
                    "texto": "❌ Não consegui gerar o código agora "
                             "(%s). Não vou entregar arquivo "
                             "quebrado." % type(exc).__name__}
    else:
        return {"ok": False, "erro": "sem llm_fn",
                "texto": "❌ Não consegui gerar o código agora. "
                         "Não vou entregar imagem no lugar."}
    ok, erro = _compila(codigo)
    if not ok:
        return {"ok": False, "erro": erro,
                "texto": "❌ O código gerado não passou no "
                         "py_compile (%s). Não entrego arquivo "
                         "quebrado — pede de novo que eu refaço."
                         % erro[:200]}
    nome = _slug(texto) + ".py"
    return {
        "ok": True,
        "nome": nome,
        "mime": "text/x-python",
        "codigo": codigo,
        "bytes": codigo.encode("utf-8"),
        "texto": (aviso + "🐍 Pronto, mortal: código Python "
                  "gerado e conferido no py_compile. Arquivo "
                  "`%s` para baixar abaixo.\n\n```python\n%s```"
                  % (nome, codigo)),
    }
