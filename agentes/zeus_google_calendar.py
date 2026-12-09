"""
ZEUS :: GOOGLE CALENDAR — listar eventos e CRIAR evento só com confirmação.

O que este módulo FAZ:
- Lista eventos (só leitura, escopo calendar.readonly).
- Prepara um evento (valida data/hora e mostra o resumo) e só CRIA
  depois que o Danilo confirma no chat, com código de confirmação
  de uso único e validade de 15 minutos.

O que este módulo NÃO FAZ (de propósito):
- Não edita nem apaga evento: NÃO EXISTE update/delete aqui.
  O escopo calendar.events permite tecnicamente, mas o módulo só
  chama events.insert — a limitação está no código, não na promessa.
- Não cria evento sem confirmação: criar_evento() sem código válido
  é recusado e nenhuma chamada de rede acontece.
- Não inventa evento: sem token, erro honesto.

Dependências: stdlib + `requests` (já no requirements.txt).
Nenhum import do repo no topo. O access token chega por um provedor
injetado: obter_token(forcar_refresh=False) -> (token_ou_None, erro).
Fuso horário: America/Sao_Paulo, sempre.
"""

import re
import secrets as _secrets
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASE = "https://calendar.googleapis.com/calendar/v3"
FUSO = ZoneInfo("America/Sao_Paulo")

ERRO_NAO_CONECTADO = (
    "A agenda ainda não está conectada ao Zeus. Diga 'conectar google' "
    "que eu te mando o link de autorização."
)

CONFIRMACAO_TTL_SEG = 15 * 60
DURACAO_PADRAO_MIN = 60
DURACAO_MAX_HORAS = 12

_DIAS_SEMANA = {
    "segunda": 0, "segunda-feira": 0,
    "terca": 1, "terça": 1, "terca-feira": 1, "terça-feira": 1,
    "quarta": 2, "quarta-feira": 2,
    "quinta": 3, "quinta-feira": 3,
    "sexta": 4, "sexta-feira": 4,
    "sabado": 5, "sábado": 5,
    "domingo": 6,
}

_MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
}


def _http_get_padrao(url, params=None, headers=None, timeout=30):
    import requests

    return requests.get(url, params=params, headers=headers, timeout=30)


def _http_post_padrao(url, json=None, headers=None, timeout=30):
    import requests

    return requests.post(url, json=json, headers=headers, timeout=30)


def _normalizar(texto):
    """minúsculas, sem acento, espaços simples."""
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip()


def _parse_hora(texto):
    """'às 10h', 'as 10:30', '10 e meia', 'às 9h45' -> (hora, minuto) ou None."""
    texto = _normalizar(texto)
    m = re.search(r"(\d{1,2})[:h](\d{2})", texto)
    if m:
        hora, minuto = int(m.group(1)), int(m.group(2))
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            return hora, minuto
        return None
    m = re.search(r"(\d{1,2})\s*e\s*meia", texto)
    if m:
        hora = int(m.group(1))
        if 0 <= hora <= 23:
            return hora, 30
        return None
    m = re.search(r"\bas\s+(\d{1,2})\s*(?:$|[,.])", texto)
    if m:
        # "amanhã às 10" (hora sem "h"): antes caía no padrão 09:00
        # em silêncio. "às 10h" já foi tratado acima.
        hora = int(m.group(1))
        if 0 <= hora <= 23:
            return hora, 0
        return None
    m = re.search(r"(?:as|às)?\s*(\d{1,2})\s*h(?:oras?)?\b", texto)
    if m:
        hora = int(m.group(1))
        if 0 <= hora <= 23:
            return hora, 0
    return None


def parse_data_hora(texto, agora=None):
    """Interpreta data/hora em pt-BR. Retorna (inicio, fim) aware
    (America/Sao_Paulo) ou (None, motivo).

    Entende: 'hoje', 'amanhã', 'depois de amanhã', dia da semana
    ('sexta', 'segunda-feira'), 'dia 15', 'dia 15/12', '15/12',
    '15 de dezembro', 'dia 15 de dezembro', 'dia 15/12/2026', com hora
    ('às 10h', 'às 10:30', 'às 10', 'às 10 e meia').
    Sem hora: 09:00. Sem fim: +60 min.
    """
    agora = agora or datetime.now(FUSO)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=FUSO)
    texto_n = _normalizar(texto)
    hora_min = _parse_hora(texto_n)
    hora, minuto = hora_min if hora_min else (9, 0)

    dia = None
    if "depois de amanha" in texto_n:
        dia = (agora + timedelta(days=2)).date()
    elif "amanha" in texto_n:
        dia = (agora + timedelta(days=1)).date()
    elif "hoje" in texto_n:
        dia = agora.date()
    else:
        m = re.search(r"(?:dia\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{4}))?",
                      texto_n)
        if m:
            d, mo = int(m.group(1)), int(m.group(2))
            ano = int(m.group(3)) if m.group(3) else agora.year
            try:
                dia = datetime(ano, mo, d).date()
            except ValueError:
                return None, "Não entendi essa data."
            if dia < agora.date() and not m.group(3):
                try:
                    dia = datetime(ano + 1, mo, d).date()
                except ValueError:
                    return None, "Não entendi essa data."
        else:
            m = re.search(r"(?:dia\s+)?(\d{1,2})\s+de\s+([a-z]+)", texto_n)
            if m:
                mes = _MESES.get(m.group(2))
                if not mes:
                    return None, "Não entendi esse mês."
                try:
                    dia = datetime(agora.year, mes, int(m.group(1))).date()
                except ValueError:
                    return None, "Não entendi essa data."
                if dia < agora.date():
                    dia = datetime(agora.year + 1, mes,
                                  int(m.group(1))).date()
            else:
                for nome, num in _DIAS_SEMANA.items():
                    if re.search(r"\b%s\b" % re.escape(nome), texto_n):
                        delta = (num - agora.weekday()) % 7
                        if delta == 0:
                            delta = 7  # "sexta" numa sexta = a próxima
                        dia = (agora + timedelta(days=delta)).date()
                        break
    if dia is None:
        return None, ("Não entendi quando. Diga o dia ('amanhã', 'sexta', "
                      "'dia 15/12') e a hora ('às 10h').")
    inicio = datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=FUSO)
    fim = inicio + timedelta(minutes=DURACAO_PADRAO_MIN)
    return inicio, fim


def _rfc3339(dt):
    return dt.astimezone(FUSO).isoformat()


def _formatar_evento(ev):
    inicio = ev.get("start") or {}
    fim = ev.get("end") or {}
    ini_txt = inicio.get("dateTime") or inicio.get("date") or ""
    fim_txt = fim.get("dateTime") or fim.get("date") or ""
    def _curto(valor):
        if "T" in valor:
            try:
                dt = datetime.fromisoformat(valor)
                return dt.strftime("%d/%m %H:%M")
            except Exception:
                return valor
        try:
            dt = datetime.fromisoformat(valor)
            return dt.strftime("%d/%m (dia todo)")
        except Exception:
            return valor
    return {
        "id": ev.get("id", ""),
        "titulo": ev.get("summary") or "(sem título)",
        "inicio": _curto(ini_txt),
        "fim": _curto(fim_txt),
        "dia_inteiro": "date" in inicio,
        "local": ev.get("location") or "",
        "descricao": (ev.get("description") or "")[:300],
        "link": ev.get("htmlLink") or "",
    }


class ClienteCalendario:
    """Cliente de agenda. http_get/http_post injetáveis (testes usam falso).
    agora: função que devolve datetime aware (para testes)."""

    def __init__(self, obter_token, http_get=None, http_post=None, agora=None):
        self._obter_token = obter_token
        self._http_get = http_get or _http_get_padrao
        self._http_post = http_post or _http_post_padrao
        self._agora = agora or (lambda: datetime.now(FUSO))
        self._pendentes = {}  # codigo -> {titulo, inicio, fim, descricao, expira_em}

    def _chamar_get(self, caminho, params=None, _tentou_refresh=False):
        token, erro = self._obter_token(_tentou_refresh)
        if token is None:
            return None, None, erro or ERRO_NAO_CONECTADO
        try:
            resp = self._http_get(
                BASE + caminho, params=params or {},
                headers={"Authorization": "Bearer " + token}, timeout=30)
        except Exception as exc:
            return None, None, ("Não consegui falar com a agenda: %s"
                                % str(exc)[:200])
        if resp.status_code == 401 and not _tentou_refresh:
            return self._chamar_get(caminho, params=params,
                                    _tentou_refresh=True)
        if resp.status_code != 200:
            return resp.status_code, None, ("A agenda recusou (HTTP %s)."
                                            % resp.status_code)
        try:
            return resp.status_code, resp.json(), None
        except Exception:
            return resp.status_code, None, "A agenda respondeu algo estranho."

    def _chamar_post(self, caminho, corpo, _tentou_refresh=False):
        token, erro = self._obter_token(_tentou_refresh)
        if token is None:
            return None, None, erro or ERRO_NAO_CONECTADO
        try:
            resp = self._http_post(
                BASE + caminho, json=corpo,
                headers={"Authorization": "Bearer " + token,
                         "Content-Type": "application/json"}, timeout=30)
        except Exception as exc:
            return None, None, ("Não consegui falar com a agenda: %s"
                                % str(exc)[:200])
        if resp.status_code == 401 and not _tentou_refresh:
            return self._chamar_post(caminho, corpo, _tentou_refresh=True)
        if resp.status_code not in (200, 201):
            try:
                detalhe = resp.json().get("error", {}).get("message", "")
            except Exception:
                detalhe = ""
            return resp.status_code, None, (
                "A agenda recusou criar (HTTP %s)%s."
                % (resp.status_code, (": " + str(detalhe)[:120])
                   if detalhe else ""))
        try:
            return resp.status_code, resp.json(), None
        except Exception:
            return resp.status_code, None, "A agenda respondeu algo estranho."

    def listar(self, inicio, fim, max_resultados=10):
        """Lista eventos entre inicio e fim (datetimes aware).
        Retorna {"ok", "eventos": [...], "erro"}."""
        params = {
            "timeMin": _rfc3339(inicio),
            "timeMax": _rfc3339(fim),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": max(1, min(50, int(max_resultados or 10))),
            "timeZone": "America/Sao_Paulo",
        }
        _, dados, erro = self._chamar_get("/calendars/primary/events",
                                          params=params)
        if erro:
            return {"ok": False, "eventos": [], "erro": erro}
        eventos = [_formatar_evento(ev)
                   for ev in (dados or {}).get("items") or []]
        return {"ok": True, "eventos": eventos, "erro": None}

    def preparar_evento(self, titulo, inicio, fim, descricao=""):
        """Valida e guarda o evento como PENDENTE. Não cria nada.
        Retorna {"ok", "codigo", "resumo", "erro"}. O resumo é o texto
        que o chat mostra ao Danilo antes de pedir a confirmação."""
        titulo = (titulo or "").strip()
        if not titulo:
            return {"ok": False, "codigo": None, "resumo": "",
                    "erro": "Faltou o título do evento."}
        if inicio is None or fim is None or fim <= inicio:
            return {"ok": False, "codigo": None, "resumo": "",
                    "erro": "A hora de fim tem que ser depois da hora de início."}
        if (fim - inicio) > timedelta(hours=DURACAO_MAX_HORAS):
            return {"ok": False, "codigo": None, "resumo": "",
                    "erro": "Evento de mais de 12 horas? Confere o horário."}
        agora = self._agora()
        if agora.tzinfo is None:
            agora = agora.replace(tzinfo=FUSO)
        if inicio < agora - timedelta(minutes=10):
            return {"ok": False, "codigo": None, "resumo": "",
                    "erro": "Essa hora já passou. Me diz outra hora."}
        codigo = "EV-" + _secrets.token_hex(3).upper()
        self._pendentes[codigo] = {
            "titulo": titulo,
            "inicio": _rfc3339(inicio),
            "fim": _rfc3339(fim),
            "descricao": (descricao or "")[:500],
            "expira_em": agora + timedelta(seconds=CONFIRMACAO_TTL_SEG),
        }
        resumo = ("📅 %s\n🕐 %s até %s\n\nConfirma que eu marco?"
                  % (titulo,
                     inicio.strftime("%d/%m/%Y %H:%M"),
                     fim.strftime("%H:%M")))
        return {"ok": True, "codigo": codigo, "resumo": resumo, "erro": None}

    def criar_evento(self, codigo):
        """Cria o evento PENDENTE. Sem código válido, RECUSA e não chama
        a rede. O código é de uso único. Retorna {"ok", "evento", "erro"}."""
        if not (codigo or "").strip():
            return {"ok": False, "evento": None,
                    "erro": "Sem confirmação eu não marco nada. Diga o que "
                            "quer marcar que eu mostro e peço para confirmar."}
        pendente = self._pendentes.get(codigo.strip())
        if pendente is None:
            return {"ok": False, "evento": None,
                    "erro": "Não achei esse evento pendente (expirou ou já "
                            "foi marcado). Diga de novo o que quer marcar."}
        agora = self._agora()
        if agora.tzinfo is None:
            agora = agora.replace(tzinfo=FUSO)
        if agora > pendente["expira_em"]:
            del self._pendentes[codigo.strip()]
            return {"ok": False, "evento": None,
                    "erro": "A confirmação expirou (15 min). Diga de novo o "
                            "que quer marcar."}
        corpo = {
            "summary": pendente["titulo"],
            "start": {"dateTime": pendente["inicio"],
                      "timeZone": "America/Sao_Paulo"},
            "end": {"dateTime": pendente["fim"],
                    "timeZone": "America/Sao_Paulo"},
        }
        if pendente.get("descricao"):
            corpo["description"] = pendente["descricao"]
        _, dados, erro = self._chamar_post("/calendars/primary/events", corpo)
        if erro:
            return {"ok": False, "evento": None, "erro": erro}
        del self._pendentes[codigo.strip()]
        return {"ok": True, "evento": _formatar_evento(dados or {}),
                "erro": None}

    def cancelar_preparacao(self, codigo):
        """Descarta um evento pendente."""
        if codigo in self._pendentes:
            del self._pendentes[codigo]
            return True
        return False

    def tem_pendente(self, codigo):
        return codigo in self._pendentes


def formatar_lista_para_chat(eventos, rotulo=""):
    """Uma linha por evento, com data e hora."""
    if not eventos:
        return "Nada na agenda %s." % (rotulo or "nesse período")
    linhas = []
    for ev in eventos:
        linha = "• %s — %s" % (ev.get("titulo"), ev.get("inicio"))
        if ev.get("fim"):
            linha += " até %s" % ev["fim"]
        if ev.get("local"):
            linha += " (%s)" % ev["local"]
        linhas.append(linha)
    return "\n".join(linhas)
