"""Calculadora cientifica + relogio/data internos do Zeus.

Deterministico, sem LLM, sem web: pedido natural no chat/app
("quanto e 15% de 200?", "raiz quadrada de 144", "que horas sao?",
"que dia e hoje?") responde direto do codigo, em pt-BR, fuso
America/Sao_Paulo. Nao e conta nem relogio -> None e o fluxo
normal segue (ex.: "quanto e o preco do bitcoin?" NAO intercepta:
palavra desconhecida na expressao = nao e calculadora).

Seguranca: parser proprio (descida recursiva), sem eval/exec;
limites de tamanho, expoente e fatorial. Nunca levanta.
"""
import math
import re
import unicodedata
from datetime import datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

_DIAS = ("segunda-feira", "terca-feira", "quarta-feira", "quinta-feira",
         "sexta-feira", "sabado", "domingo")
_DIAS_FMT = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
             "sexta-feira", "sábado", "domingo")
_MESES_FMT = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
              "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
_MESES = {m: i + 1 for i, m in enumerate(
    ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
     "agosto", "setembro", "outubro", "novembro", "dezembro"))}


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t.lower()).strip()


def _agora_sp(agora=None):
    if agora is not None:
        return agora
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo("America/Sao_Paulo"))
    from datetime import timezone
    return datetime.now(timezone(timedelta(hours=-3)))


def _data_fmt(d):
    return "%s, %d de %s de %d" % (_DIAS_FMT[d.weekday()], d.day,
                                    _MESES_FMT[d.month - 1], d.year)


# ---------------- relogio / data ----------------
_HORA_RE = re.compile(
    r"^(?:(?:voce|vc) sabe |sabe |me (?:diz|diga|fala|fale) )?"
    r"(?:que horas(?: sao| e)?|qual(?: e)? a hora|me (?:diz|diga|fala|fale) as? horas?|"
    r"(?:diz|diga|fala|fale) as? horas?|horas sao|sao que horas)"
    r"(?: agora| ai| aqui)?(?: em (?:brasilia|sao paulo))?$")
_DATA_HOJE_RE = re.compile(
    r"^(?:me (?:diz|diga|fala|fale) )?"
    r"(?:que dia (?:e )?hoje|hoje e que dia|qual(?: e)? a data(?: de hoje)?|"
    r"data de hoje|que dia da semana(?: e)?(?: hoje)?|dia da semana|"
    r"em que dia estamos|que dia e esse)$")
_DATA_REL_RE = re.compile(
    r"^(?:me (?:diz|diga|fala|fale) )?"
    r"(amanha|ontem) (?:e |foi |vai ser )?que dia$|"
    r"^(?:que dia (?:e|foi|vai ser) )?(amanha|ontem)$")
_OFFSET_RE = re.compile(
    r"^que dia (?:vai ser|e|sera) daqui a (\d+) dias?$|"
    r"^que dia foi ha (\d+) dias?$|"
    r"^daqui a (\d+) dias (?:e|vai ser) que dia$")
_FALTAM_RE = re.compile(
    r"^quantos dias faltam (?:para|pro|pra|ate) (?:o dia )?(\d{1,2})"
    r"(?:/(\d{1,2})(?:/(\d{2,4}))?| de ([a-z]+)(?: de (\d{4}))?)$")
_ENTRE_RE = re.compile(
    r"^quantos dias (?:ha |tem )?entre (\d{1,2})/(\d{1,2})/(\d{4}) e "
    r"(\d{1,2})/(\d{1,2})/(\d{4})$")


def _limpar(texto):
    t = _norm(texto).strip(" ?.!,;:")
    t = re.sub(r"^zeus[,:]?\s+", "", t)
    t = re.sub(r"\s*,?\s*zeus$", "", t)
    t = re.sub(r"^por favor[,:]?\s+", "", t)
    t = re.sub(r"\s+por favor$", "", t)
    return t.strip(" ?.!,;:")


def responder_relogio(texto, agora=None):
    """Hora/data deterministica ou None (nao e pedido de relogio)."""
    try:
        t = _limpar(texto)
        if not t:
            return None
        a = _agora_sp(agora)
        if _HORA_RE.match(t):
            return "Agora são %02d:%02d (Brasília)." % (a.hour, a.minute)
        if _DATA_HOJE_RE.match(t):
            return "Hoje é %s." % _data_fmt(a)
        m = _DATA_REL_RE.match(t)
        if m:
            palavra = m.group(1) or m.group(2)
            d = a + timedelta(days=1 if palavra == "amanha" else -1)
            rotulo = "Amanhã é" if palavra == "amanha" else "Ontem foi"
            return "%s %s." % (rotulo, _data_fmt(d))
        m = _OFFSET_RE.match(t)
        if m:
            if m.group(2):
                d = a - timedelta(days=int(m.group(2)))
                return "Há %s dias foi %s." % (m.group(2), _data_fmt(d))
            n = int(m.group(1) or m.group(3))
            return "Daqui a %d dias vai ser %s." % (n, _data_fmt(a + timedelta(days=n)))
        m = _FALTAM_RE.match(t)
        if m:
            dia = int(m.group(1))
            mes = int(m.group(2)) if m.group(2) else _MESES.get(m.group(4) or "")
            ano = m.group(3) or m.group(5)
            if not mes:
                return None
            ano = int(ano) if ano else a.year
            if ano < 100:
                ano += 2000
            alvo = datetime(ano, mes, dia, tzinfo=a.tzinfo)
            if not (m.group(3) or m.group(5)) and alvo.date() < a.date():
                alvo = datetime(ano + 1, mes, dia, tzinfo=a.tzinfo)
            n = (alvo.date() - a.date()).days
            if n == 0:
                return "É hoje: %s." % _data_fmt(alvo)
            return "Faltam %d dias para %s." % (n, _data_fmt(alvo))
        m = _ENTRE_RE.match(t)
        if m:
            g = [int(x) for x in m.groups()]
            d1 = datetime(g[2], g[1], g[0])
            d2 = datetime(g[5], g[4], g[3])
            return "Entre %02d/%02d/%d e %02d/%02d/%d há %d dias." % (
                g[0], g[1], g[2], g[3], g[4], g[5], abs((d2 - d1).days))
        return None
    except Exception:
        return None


# ---------------- calculadora ----------------
class _ErroConta(Exception):
    pass


_NUM_EXT = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3,
    "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9,
    "dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14,
    "quatorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17,
    "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30,
    "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70,
    "oitenta": 80, "noventa": 90, "cem": 100, "cento": 100,
    "duzentos": 200, "trezentos": 300, "quatrocentos": 400,
    "quinhentos": 500, "seiscentos": 600, "setecentos": 700,
    "oitocentos": 800, "novecentos": 900,
}
_ESCALA = {"mil": 1000, "milhao": 10 ** 6, "milhoes": 10 ** 6,
           "bilhao": 10 ** 9, "bilhoes": 10 ** 9}
_CONST = {"pi": math.pi, "tau": math.tau, "e": math.e}
_FUNCS = ("sqrt", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan",
          "log10", "log", "ln", "exp", "abs")


def _preprocessar(t):
    """Frase pt-BR -> expressao simbolica (ou levanta _ErroConta)."""
    t = " " + t + " "
    subs = [
        (r"\braiz quadrada de\b", " sqrt "),
        (r"\braiz cubica de\b", " cbrt "),
        (r"\braiz de\b", " sqrt "),
        (r"\bseno de\b", " sin "), (r"\bcosseno de\b", " cos "),
        (r"\btangente de\b", " tan "),
        (r"\barco seno de\b", " asin "), (r"\barco cosseno de\b", " acos "),
        (r"\barco tangente de\b", " atan "),
        (r"\blogaritmo(?: na base 10)? de\b", " log10 "),
        (r"\blog natural de\b", " ln "),
        (r"\blog de\b", " log10 "), (r"\bln de\b", " ln "),
        (r"\bfatorial de\b", " fatorial "),
        (r"\bmodulo de\b", " abs "), (r"\bvalor absoluto de\b", " abs "),
        (r"\bmultiplicado por\b", " * "), (r"\bdividido por\b", " / "),
        (r"\belevado a\b", " ** "), (r"\bao quadrado\b", " ** 2 "),
        (r"\bao cubo\b", " ** 3 "),
        (r"\bpor cento\b", " % "), (r"\bporcentagem de\b", " % de "),
        (r"\bvezes\b", " * "), (r"\bmais\b", " + "), (r"\bmenos\b", " - "),
        (r"\bmod\b", " mod "), (r"\bresto da divisao por\b", " mod "),
        (r"[×x](?=\s*\d|\s*\()", " * "), (r"÷", " / "), (r"\^", " ** "),
        (r"\bgraus?\b", " "), (r"\bradianos?\b", " "), (r"\brad\b", " "),
    ]
    for padrao, troca in subs:
        t = re.sub(padrao, troca, t)
    return t.strip()


_TOKEN_RE = re.compile(
    r"log10|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?|\*\*|[+\-*/%!()]|[a-z]+")


def _tokenizar(t):
    toks, pos = [], 0
    for m in _TOKEN_RE.finditer(t):
        if t[pos:m.start()].strip():
            raise _ErroConta("nao_entendi")
        pos = m.end()
        s = m.group(0)
        if s[0].isdigit():
            if "," in s:
                s = s.replace(".", "").replace(",", ".")
            toks.append(("num", float(s)))
        elif s[0].isalpha():
            toks.append(("pal", s))
        else:
            toks.append(("op", s))
    if t[pos:].strip():
        raise _ErroConta("nao_entendi")
    return toks


class _Parser:
    def __init__(self, toks, radianos=False):
        self.toks, self.i, self.radianos = toks, 0, radianos
        self.operacoes = 0

    def _olhar(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def _comer(self, tipo=None, valor=None):
        t, v = self._olhar()
        if (tipo is None or t == tipo) and (valor is None or v == valor):
            self.i += 1
            return v
        return None

    def expr(self):
        valor = self._termo()
        if isinstance(valor, tuple):
            valor = valor[1] / 100.0
        while True:
            t, v = self._olhar()
            if t == "op" and v in "+-":
                self.i += 1
                self.operacoes += 1
                outro = self._termo()
                if isinstance(outro, tuple):  # percentual relativo
                    outro = valor * outro[1] / 100.0
                valor = valor + outro if v == "+" else valor - outro
            else:
                return valor[1] / 100.0 if isinstance(valor, tuple) else valor

    def _termo(self):
        valor = self._fator()
        while True:
            t, v = self._olhar()
            if isinstance(valor, tuple):
                # percentual solto vira fracao; apos + ou - o expr()
                # trata como relativo ao valor da esquerda (200 + 10%)
                if t is None or (t == "op" and v in "+-)"):
                    return valor
                valor = valor[1] / 100.0
            if t == "op" and v in "*/":
                self.i += 1
                self.operacoes += 1
                outro = self._fator()
                if isinstance(outro, tuple):
                    outro = outro[1] / 100.0
                if v == "*":
                    valor *= outro
                elif outro == 0:
                    raise _ErroConta("divisão por zero")
                else:
                    valor /= outro
            elif t == "pal" and v == "mod":
                self.i += 1
                self.operacoes += 1
                outro = self._fator()
                if outro == 0:
                    raise _ErroConta("divisão por zero")
                valor = math.fmod(valor, outro)
            elif t == "pal" and v == "de" and self._percentual_antes:
                raise _ErroConta("nao_entendi")
            elif (t in ("num", "pal") and v not in ("de",)) or (t == "op" and v == "("):
                # multiplicacao implicita: 2pi, 2(3+4), (1+2)(3)
                self.operacoes += 1
                outro = self._fator()
                if isinstance(outro, tuple):
                    outro = outro[1] / 100.0
                valor *= outro
            else:
                return valor

    _percentual_antes = False

    def _fator(self):
        valor = self._unario()
        t, v = self._olhar()
        if t == "op" and v == "**":
            self.i += 1
            self.operacoes += 1
            expo = self._fator()
            if isinstance(expo, tuple):
                expo = expo[1] / 100.0
            base = valor[1] / 100.0 if isinstance(valor, tuple) else valor
            if base < 0 and expo != int(expo):
                raise _ErroConta("raiz de número negativo")
            if base != 0 and abs(expo * math.log10(abs(base))) > 300:
                raise _ErroConta("resultado grande demais")
            valor = base ** expo
        return valor

    def _unario(self):
        t, v = self._olhar()
        if t == "op" and v in "+-":
            self.i += 1
            valor = self._unario()
            if isinstance(valor, tuple):
                return ("pct", -valor[1] if v == "-" else valor[1])
            return -valor if v == "-" else valor
        return self._posfixo()

    def _posfixo(self):
        valor = self._primario()
        while True:
            t, v = self._olhar()
            if t == "op" and v == "%":
                self.i += 1
                self.operacoes += 1
                # "15% de 200" -> percentual de um valor
                t2, v2 = (self.toks[self.i] if self.i < len(self.toks)
                          else (None, None))
                if t2 == "pal" and v2 == "de":
                    self.i += 1
                    outro = self._fator()
                    if isinstance(outro, tuple):
                        outro = outro[1] / 100.0
                    valor = valor * outro / 100.0
                else:
                    valor = ("pct", valor)
            elif t == "op" and v == "!":
                self.i += 1
                self.operacoes += 1
                valor = self._fatorial(valor)
            else:
                return valor

    def _fatorial(self, valor):
        if isinstance(valor, tuple):
            valor = valor[1] / 100.0
        if valor < 0 or valor != int(valor):
            raise _ErroConta("fatorial só de inteiro maior ou igual a zero")
        if valor > 170:
            raise _ErroConta("fatorial grande demais (maximo 170)")
        return float(math.factorial(int(valor)))

    def _numero_extenso(self):
        total, atual, consumiu = 0.0, 0.0, False
        while True:
            t, v = self._olhar()
            if t == "pal" and v in _NUM_EXT:
                atual += _NUM_EXT[v]
                self.i += 1
                consumiu = True
            elif t == "pal" and v in _ESCALA:
                atual = (atual or 1) * _ESCALA[v]
                total += atual
                atual = 0.0
                self.i += 1
                consumiu = True
            elif t == "pal" and v == "e" and consumiu:
                t2, v2 = (self.toks[self.i + 1]
                          if self.i + 1 < len(self.toks) else (None, None))
                if t2 == "pal" and (v2 in _NUM_EXT or v2 in _ESCALA):
                    self.i += 1
                else:
                    break
            else:
                break
        if not consumiu:
            raise _ErroConta("nao_entendi")
        return total + atual

    def _primario(self):
        t, v = self._olhar()
        if t == "num":
            self.i += 1
            return v
        if t == "op" and v == "(":
            self.i += 1
            valor = self.expr()
            if self._comer("op", ")") is None:
                raise _ErroConta("nao_entendi")
            return valor
        if t == "pal":
            if v in _CONST:
                self.i += 1
                return _CONST[v]
            if v in _NUM_EXT or v in _ESCALA:
                return self._numero_extenso()
            if v == "fatorial":
                self.i += 1
                self.operacoes += 1
                return self._fatorial(self._primario())
            if v in _FUNCS:
                self.i += 1
                self.operacoes += 1
                arg = self._primario()
                if isinstance(arg, tuple):
                    arg = arg[1] / 100.0
                return self._aplicar(v, arg)
        raise _ErroConta("nao_entendi")

    def _aplicar(self, nome, x):
        try:
            if nome == "sqrt":
                if x < 0:
                    raise _ErroConta("raiz quadrada de número negativo")
                return math.sqrt(x)
            if nome == "cbrt":
                return math.copysign(abs(x) ** (1.0 / 3.0), x)
            if nome in ("sin", "cos", "tan"):
                ang = x if self.radianos else math.radians(x)
                return getattr(math, nome)(ang)
            if nome in ("asin", "acos", "atan"):
                r = getattr(math, nome)(x)
                return r if self.radianos else math.degrees(r)
            if nome in ("log10", "log", "ln"):
                if x <= 0:
                    raise _ErroConta("logaritmo só de número positivo")
                return math.log10(x) if nome != "ln" else math.log(x)
            if nome == "exp":
                if x > 700:
                    raise _ErroConta("resultado grande demais")
                return math.exp(x)
            return abs(x)
        except _ErroConta:
            raise
        except (ValueError, OverflowError):
            raise _ErroConta("conta fora do domínio")


_PREFIXO_RE = re.compile(
    r"^(?:me (?:diz|diga|fala|fale) )?"
    r"(?:quanto (?:e|da|fica|seria)|calcule|calcula|calcular|resolva|"
    r"resultado de|faz a conta(?: de)?|faca a conta(?: de)?|conta)\s*[:\-]?\s+")
_SUFIXO_RE = re.compile(r"\s*(?:=|da quanto|e quanto|quanto e|quanto da)$")


def _fmt(valor):
    if not math.isfinite(valor):
        raise _ErroConta("resultado grande demais")
    if abs(valor - round(valor)) < 1e-9 and abs(valor) < 1e15:
        s = "%d" % round(valor)
        sinal, digitos = ("-", s[1:]) if s.startswith("-") else ("", s)
        partes = []
        while len(digitos) > 3:
            partes.insert(0, digitos[-3:])
            digitos = digitos[:-3]
        partes.insert(0, digitos)
        return sinal + ".".join(partes)
    if valor != 0 and (abs(valor) >= 1e12 or abs(valor) < 1e-6):
        return ("%.6g" % valor).replace(".", ",")
    s = "%.10f" % valor
    s = s.rstrip("0").rstrip(".")
    inteiro, _, frac = s.partition(".")
    return _fmt(float(inteiro)) + ("," + frac if frac else "")


def calcular(texto):
    """(expressao_exibida, resultado_formatado) ou levanta _ErroConta."""
    t = _limpar(texto)
    explicito = bool(_PREFIXO_RE.match(t))
    t = _PREFIXO_RE.sub("", t)
    t = _SUFIXO_RE.sub("", t).strip()
    if not t or len(t) > 200:
        raise _ErroConta("nao_entendi")
    radianos = "radiano" in t or re.search(r"\brad\b", t) is not None
    expr = _preprocessar(t)
    toks = _tokenizar(expr)
    if not toks:
        raise _ErroConta("nao_entendi")
    parser = _Parser(toks, radianos=radianos)
    valor = parser.expr()
    if parser.i != len(toks):
        raise _ErroConta("nao_entendi")
    if parser.operacoes == 0 and not explicito:
        raise _ErroConta("nao_entendi")  # numero solto nao e pedido
    return t, _fmt(valor)


def responder_calculadora(texto):
    """Resposta da conta ou None (nao e conta: fluxo normal segue)."""
    try:
        exibida, resultado = calcular(texto)
        return "%s = %s." % (exibida, resultado)
    except _ErroConta as e:
        msg = str(e)
        if msg == "nao_entendi":
            return None
        return "Não dá para calcular: %s." % msg
    except Exception:
        return None


def interceptar(texto, agora=None):
    """Relogio/data primeiro, depois calculadora. None = fluxo normal."""
    try:
        return responder_relogio(texto, agora=agora) or responder_calculadora(texto)
    except Exception:
        return None
