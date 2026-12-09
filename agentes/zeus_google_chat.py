"""
ZEUS :: GOOGLE NO CHAT — roteador de linguagem natural (bot + app).

Entende, sem LLM dentro (só regras determinísticas):
- "tem e-mail da Ulife?" -> busca no Gmail.
- "lê o primeiro" -> lê o e-mail da última busca.
- "o que eu tenho amanhã?" / "minha agenda" -> lista a agenda.
- "marca reunião com a Ana amanhã às 10h" -> prepara e PEDE confirmação.
- "sim, pode marcar" / "não, cancela" -> cria ou descarta.
- "conectar google" -> manda o link de autorização.
- "revogar google" -> revoga o acesso.
- "google conectado?" -> status.

O roteador NÃO decide nada sozinho sobre criar evento: ele só chama
preparar_evento() e devolve o resumo; a criação só acontece quando o
Danilo confirma e o código de confirmação é entregue a criar_evento().

Sessão: o chamador (bot/app) guarda um dict por conversa e passa em
toda chamada — ali ficam os últimos e-mails e o código pendente.
Nada aqui toca em rede diretamente: tudo passa pelos clientes
injetados (auth, gmail, calendario).

Resposta: {"ok", "texto", "voz", "acao", "pendente"}.
"voz" é o resumo falado (<= 600 caracteres, regra do TTS do bot).
"acao" é None ou "aguardando_confirmacao_evento".
"""

import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

try:  # bot roda com agentes/ no path; app importa como pacote
    from zeus_google_calendar import FUSO, parse_data_hora
    from zeus_google_calendar import formatar_lista_para_chat as _fmt_cal
    from zeus_google_gmail import formatar_lista_para_chat as _fmt_gmail
except ImportError:  # pragma: no cover - outro layout de import
    from agentes.zeus_google_calendar import FUSO, parse_data_hora
    from agentes.zeus_google_calendar import (
        formatar_lista_para_chat as _fmt_cal)
    from agentes.zeus_google_gmail import (
        formatar_lista_para_chat as _fmt_gmail)

_VOZ_MAX = 600


def normalizar(texto):
    """minúsculas, sem acento, espaços simples."""
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip()


def _voz(texto):
    texto = re.sub(r"\s+", " ", (texto or "")).strip()
    if len(texto) > _VOZ_MAX:
        texto = texto[:_VOZ_MAX].rsplit(" ", 1)[0] + "…"
    return texto


def _limpar_pontuacao_final(texto_n):
    """Tira pontuação do fim ('sim!' -> 'sim') para o teste de
    confirmação/cancelamento."""
    return re.sub(r"[.!?]+$", "", texto_n).strip()


# Confirmação/cancelamento só valem quando a mensagem é (quase só)
# isso. Palavras comuns ("marca", "deixa", "esquece", "ok") NÃO
# entram: um pedido novo ("marca dentista sexta às 14h") ou um
# pedido alheio ("deixa eu ver meus e-mails") nunca pode confirmar
# nem cancelar o evento pendente.
_CONFIRMAR_RES = (
    r"^sim(\s*,?\s*(pode marcar|por favor))?$",
    r"^pode marcar$",
    r"^confirma$",
    r"^confirmo$",
    r"^beleza$",
    r"^fechado$",
    r"^pode sim$",
    r"^isso(\s+(ai|mesmo))?$",
    r"^claro$",
)
_CANCELAR_RES = (
    r"^nao(\s*,?\s*(cancela|cancelar|marca|quero|vou))?$",
    r"^cancela$",
    r"^cancelar$",
    r"^desiste$",
    r"^desistir$",
    r"^nao (marca|quero|vou)$",
    r"^melhor nao$",
)


def _eh_confirmacao(texto_n):
    texto = _limpar_pontuacao_final(texto_n)
    return any(re.search(p, texto) for p in _CONFIRMAR_RES)


def _eh_cancelamento(texto_n):
    texto = _limpar_pontuacao_final(texto_n)
    return any(re.search(p, texto) for p in _CANCELAR_RES)


def _parece_criacao(texto_n):
    """A mensagem parece um pedido de CRIAR evento (e não uma pergunta
    sobre a agenda)? 'qual é a agenda de amanhã?', 'o que eu tenho
    amanhã?' e 'tem alguma coisa na agenda?' são perguntas — nunca
    criação, mesmo tendo a palavra 'agenda'."""
    if re.match(r"^(qual|quais|o que|quando|onde|como|tem|ha|existe|"
                r"mostra|mostre|me mostra|me mostre)\b", texto_n):
        return False
    if "agenda de" in texto_n or "agenda para" in texto_n:
        return False
    return True


def _extrair_termos_busca(texto_n):
    """'tem e-mail da Ulife?' -> 'Ulife'. 'e-mails do banco' -> 'banco'.
    Sem termo claro -> '' (os mais recentes)."""
    if "caixa de entrada" in texto_n:
        return ""
    texto = texto_n
    for prefixo in ("e-mails", "emails", "tem e-mail", "tem email",
                    "e-mail", "email", "gmail"):
        texto = texto.replace(prefixo, " ")
    texto = re.sub(r"^(tem|algum|alguma|me|meus|minhas|mostra|mostre|busca|buscar|procura|procurar|ve|ver|lê|le|ler)\b\s*", "", texto.strip())
    texto = re.sub(r"^(de|do|da|dos|das|sobre|com)\b\s*", "", texto.strip())
    texto = re.sub(r"\?+$", "", texto).strip()
    texto = re.sub(r"^(novo|novos|nova|novas|recente|recentes)\s*$", "", texto).strip()
    # tira palavras de pergunta que sobraram
    texto = re.sub(r"\b(tem|algum|alguma|ai|aí)\b", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _extrair_titulo_evento(texto_n):
    """'marca reunião com a Ana amanhã às 10h' -> 'Reunião com a Ana'.
    'marca dentista sexta às 14h' -> 'Dentista'."""
    texto = texto_n
    texto = re.sub(r"^(marca|marcar|agenda|agendar|cria|criar|coloca|colocar)\s+", "", texto)
    texto = re.sub(r"\s+(amanha|depois de amanha|hoje)\b.*$", "", texto)
    texto = re.sub(r"\s+(segunda|terca|quarta|quinta|sexta|sabado|domingo)(-feira)?\b.*$", "", texto)
    texto = re.sub(r"\s+dia\s+\d{1,2}.*$", "", texto)
    texto = re.sub(r"\s+(as|às)?\s*\d{1,2}[:h]\d{0,2}.*$", "", texto)
    texto = texto.strip().strip(",").strip()
    if not texto:
        return "Compromisso"
    return texto[0].upper() + texto[1:]


class RoteadorGoogle:
    """Roteia pedidos de Gmail/agenda. auth/gmail/calendario são os
    clientes dos módulos irmãos. redirect_uri é a URL do app Streamlit
    (para onde o Google devolve o código)."""

    def __init__(self, auth, gmail, calendario, redirect_uri=""):
        self._auth = auth
        self._gmail = gmail
        self._cal = calendario
        self._redirect_uri = redirect_uri

    # -- helpers --
    def _resposta(self, ok, texto, acao=None, pendente=None):
        return {"ok": ok, "texto": texto, "voz": _voz(texto),
                "acao": acao, "pendente": pendente}

    def _precisa_conectar(self):
        return not self._auth.conectado()

    # -- entrada principal --
    def responder(self, texto, sessao=None):
        """texto: o que o Danilo disse. sessao: dict por conversa
        (o chamador guarda; ficam 'ultimos_emails' e 'codigo_evento').
        Retorna o dict de resposta; None se não for pedido de Google."""
        sessao = sessao if isinstance(sessao, dict) else {}
        n = normalizar(texto)
        if not n:
            return None

        # 1) Confirmação/cancelamento de evento pendente (tem prioridade:
        # o "sim" é a resposta ao resumo que o Zeus acabou de mostrar).
        # Só vale se a mensagem for (quase só) isso — ver
        # _eh_confirmacao/_eh_cancelamento. Um pedido novo nunca
        # confirma nem cancela o pendente: ele cai no passo 3/5.
        codigo = sessao.get("codigo_evento")
        if codigo and self._cal.tem_pendente(codigo):
            if _eh_confirmacao(n):
                res = self._cal.criar_evento(codigo)
                sessao.pop("codigo_evento", None)
                if res.get("ok"):
                    ev = res["evento"]
                    return self._resposta(True, "✅ Marcado: %s — %s até %s."
                                          % (ev["titulo"], ev["inicio"], ev["fim"]))
                return self._resposta(False, "Não consegui marcar: %s"
                                      % (res.get("erro") or "sem detalhe"))
            if _eh_cancelamento(n):
                self._cal.cancelar_preparacao(codigo)
                sessao.pop("codigo_evento", None)
                return self._resposta(True, "Beleza, não marquei nada.")

        # 2) Conectar / revogar / status.
        if ("conectar google" in n or "ligar google" in n
                or "conectar gmail" in n or "ligar gmail" in n
                or "conectar agenda" in n or "ligar agenda" in n
                or "conectar conta google" in n):
            return self._conectar()
        if "revogar google" in n or "desconectar google" in n:
            return self._revogar()
        if "google conectado" in n or "status do google" in n:
            st = self._auth.status()
            return self._resposta(st["conectado"], st["mensagem"])

        # 3) Criar evento: "marca ..." / "agenda ..." + data/hora.
        # _parece_criacao exclui perguntas sobre a agenda ("qual é a
        # agenda de amanhã?"), que caem no passo 4 (listar).
        if (_parece_criacao(n)
                and (re.search(r"\b(marca|marcar|agenda|agendar|cria|criar)\b", n)
                     and ("reuniao" in n or "compromisso" in n or "evento" in n
                          or "dentista" in n or "medico" in n or "aula" in n
                          or "aniversario" in n or "viagem" in n
                          or re.search(r"\b(amanha|hoje|dia\s+\d|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b", n)))):
            return self._criar(texto, n, sessao)

        # 4) Listar agenda: "o que eu tenho ..." / "minha agenda".
        if ("o que eu tenho" in n or "minha agenda" in n
                or "meus compromissos" in n or "compromissos de" in n
                or "agenda de" in n or "tenho reuniao" in n
                or "tenho alguma coisa" in n):
            return self._listar(texto, n)

        # 5) Gmail: "tem e-mail ...", "meus e-mails", "lê o primeiro".
        if ("email" in n or "e-mail" in n or "gmail" in n
                or "caixa de entrada" in n):
            return self._gmail_pedido(texto, n, sessao)

        return None

    # -- conectar / revogar --
    def _conectar(self):
        if self._auth.conectado():
            st = self._auth.status()
            return self._resposta(True, "O Google já está conectado como %s."
                                  % st["email"])
        # B1: usar a variante que GRAVA o state no B2 — o callback do
        # app confere o state guardado. A variante sem gravar deixava
        # o callback sempre falhando com "expirou".
        url, erro = self._auth.url_autorizacao_guardando_state(
            self._redirect_uri)
        if erro:
            return self._resposta(False, erro)
        return self._resposta(True,
                              "Para ligar o Google, abre este link e autoriza "
                              "com a sua conta:\n%s\n\nDepois que autorizar, "
                              "você volta para o app e eu já fico conectado."
                              % url,
                              acao="aguardando_autorizacao")

    def _revogar(self):
        res = self._auth.revogar()
        if res.get("ok"):
            return self._resposta(True, "Desconectei o Google. Para ligar de "
                                  "novo é só dizer 'conectar google'.")
        return self._resposta(False, "Não consegui desconectar: %s"
                              % (res.get("erro") or "sem detalhe"))

    # -- Gmail --
    def _gmail_pedido(self, texto, n, sessao):
        if self._precisa_conectar():
            return self._resposta(False,
                                  "O Gmail ainda não está conectado. Diga "
                                  "'conectar google' que eu te mando o link.")
        m = re.search(r"\b(primeiro|segundo|terceiro|quarto|quinto)\b", n)
        if ("le" in n or "ler" in n or "abre" in n or "mostra" in n) and m:
            ordem = {"primeiro": 0, "segundo": 1, "terceiro": 2,
                     "quarto": 3, "quinto": 4}[m.group(1)]
            ultimos = sessao.get("ultimos_emails") or []
            if ordem >= len(ultimos):
                return self._resposta(False, "Não achei esse e-mail na última "
                                      "busca. Pergunta de novo o que quer ver.")
            return self._ler_email(ultimos[ordem]["id"])
        termos = _extrair_termos_busca(n)
        res = self._gmail.buscar(termos, max_resultados=5)
        if not res.get("ok"):
            return self._resposta(False, "Não consegui buscar: %s"
                                  % (res.get("erro") or "sem detalhe"))
        emails = res["emails"]
        sessao["ultimos_emails"] = emails
        if not emails:
            texto_res = ("Não achei nenhum e-mail%s."
                         % ((" com '%s'" % termos) if termos else ""))
            return self._resposta(True, texto_res)
        texto_res = ("Achei %d e-mail(s)%s:\n%s\n\nDiga 'lê o primeiro' para "
                     "eu ler um deles."
                     % (len(emails),
                        (" com '%s'" % termos) if termos else "",
                        _fmt_gmail(emails)))
        return self._resposta(True, texto_res)

    def _ler_email(self, mensagem_id):
        res = self._gmail.ler(mensagem_id)
        if not res.get("ok"):
            return self._resposta(False, "Não consegui ler: %s"
                                  % (res.get("erro") or "sem detalhe"))
        corpo = res.get("corpo") or "(sem texto)"
        texto_res = ("📧 %s\nDe: %s (%s)\n\n%s"
                     % (res["assunto"], res["remetente"], res["data"], corpo))
        return self._resposta(True, texto_res)

    # -- Agenda --
    def _janela(self, n, agora):
        """(inicio, fim, rotulo) para 'hoje' / 'amanhã' / 'semana'."""
        if "amanha" in n:
            base = (agora + timedelta(days=1)).date()
            rotulo = "amanhã"
        elif "semana" in n:
            ini = datetime(agora.year, agora.month, agora.day, 0, 0,
                           tzinfo=FUSO)
            fim = ini + timedelta(days=7)
            return ini, fim, "nesta semana"
        else:
            base = agora.date()
            rotulo = "hoje"
        ini = datetime(base.year, base.month, base.day, 0, 0, tzinfo=FUSO)
        fim = datetime(base.year, base.month, base.day, 23, 59, 59,
                       tzinfo=FUSO)
        return ini, fim, rotulo

    def _listar(self, texto, n):
        if self._precisa_conectar():
            return self._resposta(False,
                                  "A agenda ainda não está conectada. Diga "
                                  "'conectar google' que eu te mando o link.")
        agora = datetime.now(FUSO)
        inicio, fim, rotulo = self._janela(n, agora)
        res = self._cal.listar(inicio, fim, max_resultados=10)
        if not res.get("ok"):
            return self._resposta(False, "Não consegui ver a agenda: %s"
                                  % (res.get("erro") or "sem detalhe"))
        eventos = res["eventos"]
        if not eventos:
            return self._resposta(True, "Nada na agenda %s." % rotulo)
        texto_res = ("Sua agenda %s:\n%s"
                     % (rotulo, _fmt_cal(eventos)))
        return self._resposta(True, texto_res)

    def _criar(self, texto, n, sessao):
        if self._precisa_conectar():
            return self._resposta(False,
                                  "A agenda ainda não está conectada. Diga "
                                  "'conectar google' que eu te mando o link.")
        inicio, fim = parse_data_hora(texto)
        if inicio is None:
            return self._resposta(False, fim)
        titulo = _extrair_titulo_evento(n)
        res = self._cal.preparar_evento(titulo, inicio, fim)
        if not res.get("ok"):
            return self._resposta(False, res.get("erro") or "Não consegui.")
        sessao["codigo_evento"] = res["codigo"]
        return self._resposta(True, res["resumo"],
                              acao="aguardando_confirmacao_evento",
                              pendente=res["codigo"])
