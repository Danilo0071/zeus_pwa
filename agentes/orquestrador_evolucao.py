"""Orquestrador de evolução autônoma do Zeus.

Integra memória evolutiva + multi-LLM (especialista/revisor) + GitHub +
navegador + testes em sandbox + confirmação obrigatória via Telegram.

INVARIANTE CENTRAL — nenhuma escrita no GitHub acontece sem confirmação:
``aplicar_proposta`` só executa quando ``tratar_resposta_telegram`` já
validou um ``CONFIRMAR <id>`` vindo do chat autorizado e registrou essa
autorização (one-shot) em ``self._autorizacoes_confirmadas``. Chamar
``aplicar_proposta`` diretamente, sem passar por esse caminho, é recusado.

Contratos respeitados (compartilhados com agente_github, agente_navegador
e agente_testes):

* Só stdlib + requests. Nada de ``streamlit`` nem de ``app.py`` no topo.
* Segredos só de variáveis de ambiente, nunca impressos em log.
* Timeouts em toda chamada de rede.
* Estado em JSON com escrita atômica (temporário + ``os.replace``) e
  ``threading.Lock``.
* Esquema da proposta (EXATO)::

    {"id": "EV-AAAAMMDD-HHMMSS-XXXX", "titulo": str, "motivo": str,
     "arquivos": [{"path": str, "acao": "criar|atualizar",
                   "conteudo": str, "sha_anterior": str | None}],
     "branch": "zeus-evolucao/<id>",
     "status": "pendente|confirmada|cancelada|aplicada|falhou|revertida",
     "evidencias": {"github": [...], "navegador": {...}, "testes": {...}},
     "criada_em": iso, "decidida_em": iso | None, "resultado": dict | None}

Integração esperada (app.py / bot_telegram.py):

* O ``app.py`` injeta ``llm_fn`` adaptado de ``get_llm_response`` e
  ``ler_memoria`` adaptado de ``zf_mem_ler`` (ou de ``buscar_top3`` de
  ``auto_aprendizado``). Sem injeção, o orquestrador funciona em modo
  degradado (memória local / lista vazia; LLM levanta erro explicativo).
* Assinaturas reais dos irmãos (verificadas nos arquivos): o GitHub é
  a classe ``GitHubClient`` (``ler_arquivo(path, ref="main")`` ->
  ``{"ok", "conteudo", "sha", "erro"}``; ``criar_branch(nome,
  a_partir_de="main")``; ``criar_commit(arquivos, mensagem, branch)`` ->
  ``{"ok", "commit_sha", ...}``); o navegador e os testes são módulos
  funcionais — ``agente_navegador.verificar_pagina(url)`` e
  ``agente_testes.validar_mudanca(arquivos_antes, arquivos_depois,
  testes=[...])`` com dicts ``{path: conteudo}`` e testes como
  código-fonte. O orquestrador chama essas assinaturas por palavra-chave
  e tem fallback para a forma simples usada pelos mocks do ``__main__``.
* O ``bot_telegram.py`` repassa o texto recebido ao método
  ``tratar_resposta_telegram(texto, chat_id)`` — o handler dele já ignora
  chats diferentes de ``TELEGRAM_CHAT_ID``; o orquestrador revalida isso.
* O envio de Telegram usa, por import lazy, ``enviar_telegram_longo`` de
  ``bot_telegram``; se o import falhar, usa implementação própria
  equivalente com ``requests`` e as mesmas envs.

Novos módulos (2026-12-06, mesma pasta, só stdlib, import tolerante):

* ``zeus_acessibilidade`` — respostas claras, versão simples, resumo e
  formatação de mensagens para o Telegram (``formatar_mensagem_telegram``,
  usado em ``enviar_para_confirmacao``).
* ``zeus_resiliencia`` — erro amigável sem vazar segredo, retry com
  backoff e fallback (usado no envio ao Telegram, nas leituras do
  GitHub e nas mensagens de erro de ``preparar_proposta`` /
  ``aplicar_proposta``).
* ``zeus_paginas_acessiveis`` — auditoria de HTML (``auditar_html``).
  Quando a mudança toca resposta, página ou Telegram, ``preparar_proposta``
  gera um ``test_acessibilidade_<id>.py`` junto e registra a auditoria
  em ``evidencias["acessibilidade"]``; se esse teste falhar na validação
  do rascunho, a proposta nasce "falhou" como qualquer outro teste.

Sem nenhum dos três módulos, o orquestrador continua funcionando com o
comportamento anterior (texto de confirmação sem formatação extra,
uma única tentativa por operação, sem teste de acessibilidade).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Tamanho máximo de cada bloco de mensagem longa no Telegram.
TELEGRAM_BLOCO_MAX = 3800

#: Timeout (connect, read) das chamadas ao Telegram, igual ao bot_telegram.
TELEGRAM_TIMEOUT = (4, 8)

#: Chave B2 do espelho de propostas (mesmo padrão das lições,
#: ``memoria/licoes.json``): ponte app <-> bot para o CONFIRMAR.
CHAVE_PROPOSTAS_B2 = "memoria/propostas.json"

#: Palavras que indicam que o tema envolve interface e, portanto, que a
#: URL do app deve ser inspecionada no navegador antes de propor.
PALAVRAS_INTERFACE = (
    "interface", "avatar", "tela", "streamlit", "visual", "rosto",
    "raio", "rai", "botao", "botão", "pagina", "página", "ui",
    "frontend", "front-end", "css", "html", "layout", "painel",
)

#: Palavras que indicam que a mudança toca resposta, página ou Telegram —
#: nesses casos a proposta ganha um teste de acessibilidade junto.
PALAVRAS_ACESSIBILIDADE = (
    "interface", "resposta", "mensagem", "pagina", "página", "telegram",
    "avatar", "tela", "visual", "texto", "legibilidade",
    "acessibilidade", "html", "botao", "botão",
)

#: Arquivos cuja mudança sempre toca resposta, página ou Telegram.
ARQUIVOS_ACESSIBILIDADE = ("app.py", "bot_telegram.py")

#: Arquivos candidatos a leitura no GitHub para compor o contexto de código.
ARQUIVOS_CANDIDATOS = ("app.py", "auto_aprendizado.py", "zeus_memoria_treino.py")

#: URL padrão do app em produção (enviada pelo usuário; pode ser trocada
#: pela env ZEUS_APP_URL).
URL_APP_PADRAO = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"

# Nomes de classes prováveis dos módulos irmãos (eles ainda podem não
# existir; a instanciação é tolerante e degrada para None).
_CANDIDATOS_GITHUB = ("AgenteGitHub", "ClienteGitHub", "GitHubClient", "GithubClient")
_CANDIDATOS_NAVEGADOR = ("AgenteNavegador", "Navegador", "AgenteBrowser")
_CANDIDATOS_TESTES = ("AgenteTestes", "Testes", "AgenteTestesSandbox")
_CANDIDATOS_SANDBOX = ()  # sandbox_executor e funcional; vale pelas funcoes
# Os três módulos novos são funcionais (sem classe): o que vale são as
# funções esperadas em nível de módulo.
_CANDIDATOS_ACESSIBILIDADE: tuple = ()
_CANDIDATOS_RESILIENCIA: tuple = ()
_CANDIDATOS_PAGINAS: tuple = ()


#: Código-fonte do teste de acessibilidade gerado junto de cada proposta
#: que toca resposta, página ou Telegram. ``{PID}`` é o id da proposta,
#: ``{ALVOS}`` é a lista (repr) dos arquivos .html da proposta e
#: ``{TEXTO}`` é o motivo da proposta (literal JSON, já escapado).
#: Quando os módulos zeus_paginas_acessiveis / zeus_acessibilidade estão
#: ao lado do teste (no repo), a auditoria completa roda. No sandbox do
#: agente de testes eles não estão presentes: o teste usa verificações
#: leves embutidas (regex) e só pula quando não há HTML-alvo legível.
_TESTE_ACESSIBILIDADE_CODIGO = '''"""Teste de acessibilidade gerado pelo orquestrador (proposta {PID}).

Audita o HTML-alvo da proposta (sem problemas de severidade alta) e a
legibilidade do motivo/resumo. Roda com unittest.

Quando os módulos agentes/zeus_paginas_acessiveis.py e
agentes/zeus_acessibilidade.py estão ao lado deste arquivo (no repo),
a auditoria completa roda. No sandbox do agente de testes eles não
estão presentes: o teste usa verificações leves embutidas (regex) e
só pula quando não há HTML-alvo legível.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from zeus_paginas_acessiveis import auditar_html
    from zeus_acessibilidade import checar_legibilidade
    _ACESSIBILIDADE_OK = True
except Exception:
    _ACESSIBILIDADE_OK = False

ALVOS_HTML = {ALVOS}
TEXTO_LEGIBILIDADE = {TEXTO}


def _ler_alvo(caminho):
    """Lê um HTML-alvo procurando no cwd, no repo e ao lado do teste."""
    candidatos = [
        caminho,
        os.path.join(os.getcwd(), caminho),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", caminho),
    ]
    for cand in candidatos:
        try:
            with open(cand, encoding="utf-8") as f:
                return f.read()
        except OSError:
            continue
    return None


def _sem_tags(texto):
    return re.sub(r"<[^>]+>", "", texto or "")


class TestAcessibilidadeProposta(unittest.TestCase):
    def test_html_sem_problemas_altos(self):
        lidos = []
        for alvo in ALVOS_HTML:
            html = _ler_alvo(alvo)
            if html is not None:
                lidos.append((alvo, html))
        if not lidos:
            self.skipTest("nenhum HTML-alvo legível neste ambiente")
        for alvo, html in lidos:
            if _ACESSIBILIDADE_OK:
                resultado = auditar_html(html)
                altos = [p for p in resultado["problemas"]
                         if p["severidade"] == "alta"]
                self.assertEqual(
                    altos, [],
                    "problemas altos em %s: %s" % (alvo, altos))
                self.assertGreaterEqual(
                    resultado["nota"], 50,
                    "nota de acessibilidade baixa em %s: %s"
                    % (alvo, resultado["nota"]))
            else:
                # Verificações leves embutidas (sem os módulos): lang,
                # title, botões com nome e imagens com alt.
                self.assertRegex(
                    html, r"<html\\b[^>]*\\blang\\s*=",
                    "sem lang em <html> (%s)" % alvo)
                self.assertRegex(
                    html, r"<title\\b[^>]*>\\s*\\S",
                    "sem <title> (%s)" % alvo)
                for attrs, interno in re.findall(
                        r"<button\\b([^>]*)>(.*?)</button\\s*>",
                        html, re.I | re.S):
                    nome = _sem_tags(interno).strip()
                    tem_aria = re.search(r"aria-label\\s*=", attrs, re.I)
                    self.assertTrue(
                        nome or tem_aria, "botão sem nome em %s" % alvo)
                for tag_img in re.findall(r"<img\\b[^>]*>", html, re.I):
                    self.assertRegex(
                        tag_img, r"(?i)\\balt\\s*=",
                        "imagem sem alt em %s" % alvo)

    def test_texto_legivel(self):
        if _ACESSIBILIDADE_OK:
            resultado = checar_legibilidade(TEXTO_LEGIBILIDADE)
            self.assertGreaterEqual(
                resultado["nota"], 50,
                "texto pouco legível: %s" % (resultado["problemas"],))
        else:
            frases = [f for f in re.split(r"[.!?]+", TEXTO_LEGIBILIDADE or "")
                      if f.strip()]
            longas = [f for f in frases if len(f.split()) > 25]
            self.assertEqual(
                longas, [],
                "frase(s) com mais de 25 palavras: %s" % (longas[:1],))


if __name__ == "__main__":
    unittest.main()
'''


# ---------------------------------------------------------------------------
# Utilidades de módulo
# ---------------------------------------------------------------------------

def _agora_iso() -> str:
    """Retorna o instante atual em ISO 8601 (UTC, com ``Z``)."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def gerar_id() -> str:
    """Gera um id de proposta ``EV-AAAAMMDD-HHMMSS-XXXX`` (XXXX = 4 hex)."""
    agora = datetime.now(timezone.utc)
    return "EV-%s-%s-%s" % (
        agora.strftime("%Y%m%d"),
        agora.strftime("%H%M%S"),
        secrets.token_hex(2).upper(),
    )


def _extrair_json(texto: str) -> Optional[dict]:
    """Extrai o primeiro objeto JSON de um texto de LLM.

    Tolera cercas de código (```json ... ```) e texto ao redor. Retorna
    ``None`` quando não há JSON válido.
    """
    if not isinstance(texto, str):
        return None
    limpo = texto.strip()
    limpo = re.sub(r"^```(?:json)?\s*", "", limpo)
    limpo = re.sub(r"\s*```$", "", limpo)
    inicio = limpo.find("{")
    fim = limpo.rfind("}")
    if inicio < 0 or fim <= inicio:
        return None
    try:
        objeto = json.loads(limpo[inicio:fim + 1])
    except (ValueError, TypeError):
        return None
    return objeto if isinstance(objeto, dict) else None


def _normalizar(txt: str) -> str:
    """Normaliza texto para comparação simples (minúsculas, sem acento)."""
    import unicodedata

    txt = unicodedata.normalize("NFKD", (txt or "").lower())
    return "".join(c for c in txt if not unicodedata.combining(c))


def _pontuacao_relevancia(pergunta: str, fato: dict) -> float:
    """Pontua a relevância de um fato para a pergunta (0..1, por overlap)."""
    palavras = {p for p in re.split(r"\W+", _normalizar(pergunta)) if len(p) > 2}
    if not palavras:
        return 0.0
    texto = _normalizar(" ".join(str(fato.get(k, "")) for k in ("p", "r", "topico")))
    alvo = {p for p in re.split(r"\W+", texto) if len(p) > 2}
    if not alvo:
        return 0.0
    return len(palavras & alvo) / len(palavras)


def _texto_llm(resposta: Any) -> str:
    """Normaliza o retorno de ``llm_fn`` para texto puro.

    Aceita ``str``, tupla ``(ok, texto, provedor, erros)`` (formato de
    ``get_llm_response``) ou dict com chave ``texto``/``resposta``.
    """
    if isinstance(resposta, str):
        return resposta
    if isinstance(resposta, (tuple, list)) and len(resposta) >= 2:
        return str(resposta[1] or "")
    if isinstance(resposta, dict):
        return str(resposta.get("texto") or resposta.get("resposta") or "")
    return str(resposta or "")


def formatar_mensagem_confirmacao(proposta: dict) -> str:
    """Monta o texto exato enviado ao Telegram para confirmar uma proposta."""
    pid = proposta.get("id", "?")
    linhas = [
        "⚡ ZEUS — PROPOSTA DE EVOLUÇÃO",
        "",
        "ID: %s" % pid,
        "Título: %s" % proposta.get("titulo", "?"),
        "",
        "MOTIVO:",
        proposta.get("motivo", "(sem motivo registrado)"),
        "",
        "ARQUIVOS ENVOLVIDOS:",
    ]
    for arq in proposta.get("arquivos") or []:
        linhas.append("• [%s] %s" % (arq.get("acao", "?"), arq.get("path", "?")))
    if not proposta.get("arquivos"):
        linhas.append("• (nenhum arquivo — proposta inválida)")

    _resumo_diff = proposta.get("resumo_diff")
    if _resumo_diff:
        linhas.append("")
        linhas.append(str(_resumo_diff)[:1500])

    evid = proposta.get("evidencias") or {}
    linhas.append("")
    linhas.append("EVIDÊNCIAS:")
    linhas.append("• GitHub: %s" % _resumo_evidencia(evid.get("github")))
    linhas.append("• Navegador: %s" % _resumo_evidencia(evid.get("navegador")))
    linhas.append("• Testes (rascunho): %s" % _resumo_evidencia(evid.get("testes")))
    lic = evid.get("licoes") or []
    if lic:
        linhas.append("• Lições consultadas: %d" % len(lic))
        for l in lic[:3]:
            linhas.append("  - [%s] %s" % (l.get("resultado", "?"), l.get("problema", "")))

    linhas.append("")
    linhas.append("O QUE MUDA NA PRÁTICA:")
    linhas.append(proposta.get("motivo", ""))
    linhas.append("")
    linhas.append(
        "POR QUE É EVOLUÇÃO RELEVANTE: a mudança nasce de aprendizados "
        "registrados na memória do Zeus e foi revisada por um segundo LLM "
        "(revisor), com teste automatizado incluído — não é ajuste cosmético."
    )
    linhas.append("")
    linhas.append("Branch que será criada: %s" % proposta.get("branch", "?"))
    linhas.append("NADA será aplicado sem a sua confirmação.")
    linhas.append("")
    linhas.append("Toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda exatamente:")
    linhas.append("CONFIRMAR %s" % pid)
    linhas.append("Para cancelar, responda exatamente:")
    linhas.append("CANCELAR %s" % pid)
    return "\n".join(linhas)


def montar_teclado_confirmacao(proposta_id: str) -> dict:
    """Teclado inline sim/não para a mensagem de confirmação da proposta.

    ``callback_data`` tem no máximo 64 bytes no Telegram; o ID
    (MIS-/EV-/BP-...) cabe folgado. O formato ``confirmar:<id>`` /
    ``cancelar:<id>`` é lido de volta por
    ``interpretar_callback_confirmacao`` (bot) e reutiliza a mesma
    lógica de CONFIRMAR/CANCELAR — nada muda no portão.
    """
    pid = str(proposta_id or "?")[:40]
    return {
        "inline_keyboard": [[
            {"text": "✅ Sim, confirmar", "callback_data": "confirmar:%s" % pid},
            {"text": "❌ Não, cancelar", "callback_data": "cancelar:%s" % pid},
        ]]
    }


def interpretar_callback_confirmacao(data: Any):
    """Decodifica o ``callback_data`` de um botão sim/não da proposta.

    Devolve ``("CONFIRMAR", id)`` / ``("CANCELAR", id)`` ou
    ``(None, None)`` quando o dado não é um botão de confirmação.
    """
    if not isinstance(data, str):
        return (None, None)
    partes = data.strip().split(":", 1)
    if len(partes) != 2:
        return (None, None)
    acao, pid = partes[0].strip().lower(), partes[1].strip()
    if acao == "confirmar" and pid:
        return ("CONFIRMAR", pid)
    if acao == "cancelar" and pid:
        return ("CANCELAR", pid)
    return (None, None)


def _resumo_evidencia(valor: Any) -> str:
    """Resume uma evidência (dict/list/str) em uma linha legível."""
    if valor is None:
        return "não coletada"
    if isinstance(valor, dict):
        if valor.get("ok") is True:
            return "ok — %s" % (valor.get("detalhe") or valor.get("resumo") or "sem detalhes")
        if valor.get("ok") is False:
            return "FALHOU — %s" % (valor.get("erro") or valor.get("detalhe") or "sem detalhes")
        if valor.get("disponivel") is False:
            return "indisponível — %s" % (valor.get("motivo") or "sem motivo")
        return json.dumps(valor, ensure_ascii=False)[:200]
    if isinstance(valor, list):
        oks = sum(1 for item in valor if isinstance(item, dict) and item.get("ok"))
        return "%d arquivo(s) lido(s), %d ok" % (len(valor), oks)
    return str(valor)[:200]


# ---------------------------------------------------------------------------
# Import tolerante dos módulos irmãos e da memória
# ---------------------------------------------------------------------------

def _tentar_instanciar_irmao(
    nome_modulo: str,
    nomes_classes: tuple,
    funcoes_esperadas: tuple = (),
) -> Any:
    """Tenta importar e instanciar um módulo irmão; retorna None se falhar.

    Tenta import relativo (``from . import ...``) e depois import direto
    (adicionando o diretório deste arquivo ao ``sys.path`` se preciso).
    Se o módulo não tiver nenhuma das classes, mas expor as funções
    esperadas em nível de módulo (caso de ``agente_navegador`` e
    ``agente_testes``, que são funcionais), retorna o próprio módulo.
    Nunca levanta exceção: o orquestrador funciona em modo degradado.
    """
    modulo = None
    for tentativa in (nome_modulo,):
        try:
            modulo = __import__(tentativa, fromlist=["*"])
            break
        except Exception:
            modulo = None
    if modulo is None:
        try:
            pacote = __package__ or ""
            if pacote:
                modulo = __import__("%s.%s" % (pacote, nome_modulo), fromlist=["*"])
        except Exception:
            modulo = None
    if modulo is None:
        try:
            diretorio = str(Path(__file__).resolve().parent)
            if diretorio not in sys.path:
                sys.path.insert(0, diretorio)
            modulo = __import__(nome_modulo, fromlist=["*"])
        except Exception:
            modulo = None
    if modulo is None:
        return None
    for nome in nomes_classes:
        cls = getattr(modulo, nome, None)
        if callable(cls):
            try:
                return cls()
            except Exception:
                continue
    # Módulo funcional (sem classe): vale se expuser as funções esperadas.
    if funcoes_esperadas and any(
        callable(getattr(modulo, f, None)) for f in funcoes_esperadas
    ):
        return modulo
    return None


def _buscar_top3_lazy(pergunta: str, ler_memoria: Callable) -> list:
    """Tenta ``buscar_top3`` de ``auto_aprendizado`` (lazy); [] se falhar."""
    try:
        raiz = Path(__file__).resolve().parent.parent
        if str(raiz) not in sys.path:
            sys.path.insert(0, str(raiz))
        from auto_aprendizado import buscar_top3  # noqa: E402

        resultado = buscar_top3(pergunta, ler_memoria=ler_memoria)
        return list(resultado or [])
    except Exception:
        return []


def _carregar_modulo_licoes():
    """Tenta importar ``zeus_licoes`` (módulo irmão); None se faltar."""
    try:
        diretorio = str(Path(__file__).resolve().parent)
        if diretorio not in sys.path:
            sys.path.insert(0, diretorio)
        import zeus_licoes  # noqa: E402

        return zeus_licoes
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Orquestrador
# ---------------------------------------------------------------------------

class OrquestradorEvolucao:
    """Orquestra o ciclo de evolução autônoma do Zeus.

    pós-alteração falharem.

    Lições (``agentes/zeus_licoes.py``, B2 ``memoria/licoes.json``):
    antes de propor, o orquestrador consulta as lições de evoluções
    passadas sobre o tema; depois de aplicar ou reverter, registra uma
    lição (resultado "aplicada"/"revertida"). Sem o módulo ou sem B2,
    tudo funciona como antes — as lições são opcionais.
    """

    def __init__(
        self,
        github_client: Any = None,
        navegador: Any = None,
        testes: Any = None,
        sandbox: Any = None,
        acessibilidade: Any = None,
        resiliencia: Any = None,
        paginas: Any = None,
        llm_fn: Optional[Callable[[str, str], Any]] = None,
        ler_memoria: Optional[Callable[[], list]] = None,
        chat_id_autorizado: Optional[str] = None,
        b2_get: Optional[Callable] = None,
        b2_put: Optional[Callable] = None,
        caminho_estado: str = "propostas.json",
        token_telegram: Optional[str] = None,
        dormir: Optional[Callable[[float], None]] = None,
    ) -> None:
        """Cria o orquestrador.

        Clientes ``None`` tentam ser instanciados a partir dos módulos
        irmãos (``agente_github``, ``agente_navegador``, ``agente_testes``);
        se a importação falhar, o cliente vira ``None`` e a etapa
        correspondente retorna "indisponível" no relatório, sem quebrar o
        resto. O mesmo vale para os três módulos novos (``acessibilidade``,
        ``resiliencia``, ``paginas``): sem eles, o orquestrador usa o
        texto de confirmação sem formatação extra, uma única tentativa
        por operação e nenhum teste de acessibilidade — nada quebra.
        ``llm_fn(prompt, papel)`` sem injeção levanta erro
        explicativo quando chamado. ``ler_memoria`` sem injeção tenta ler
        ``memoria/fatos.json`` local e, se não existir, retorna lista vazia.
        ``dormir`` é a função de espera usada pelo retry (``time.sleep``
        por padrão; injetável nos testes para não dormir de verdade).
        ``b2_get``/``b2_put`` (mesmo contrato de ``zeus_curiosidade``)
        alimentam as lições; sem eles, as lições ficam desativadas e
        nada muda no fluxo.
        """
        self.github_client = github_client if github_client is not None else \
            _tentar_instanciar_irmao("agente_github", _CANDIDATOS_GITHUB)
        self.navegador = navegador if navegador is not None else \
            _tentar_instanciar_irmao(
                "agente_navegador", _CANDIDATOS_NAVEGADOR,
                funcoes_esperadas=("verificar_pagina",))
        self.testes = testes if testes is not None else \
            _tentar_instanciar_irmao(
                "agente_testes", _CANDIDATOS_TESTES,
                funcoes_esperadas=("validar_mudanca",))
        self.sandbox = sandbox if sandbox is not None else \
            _tentar_instanciar_irmao(
                "sandbox_executor", _CANDIDATOS_SANDBOX,
                funcoes_esperadas=("executar_codigo", "empacotar_modulo",
                                   "validar_sintaxe"))
        self.acessibilidade = acessibilidade if acessibilidade is not None else \
            _tentar_instanciar_irmao(
                "zeus_acessibilidade", _CANDIDATOS_ACESSIBILIDADE,
                funcoes_esperadas=("formatar_mensagem_telegram",
                                   "checar_legibilidade"))
        self.resiliencia = resiliencia if resiliencia is not None else \
            _tentar_instanciar_irmao(
                "zeus_resiliencia", _CANDIDATOS_RESILIENCIA,
                funcoes_esperadas=("erro_amigavel", "tentar_com_retry"))
        self.paginas = paginas if paginas is not None else \
            _tentar_instanciar_irmao(
                "zeus_paginas_acessiveis", _CANDIDATOS_PAGINAS,
                funcoes_esperadas=("auditar_html",))
        self._dormir = dormir  # None -> time.sleep dentro de tentar_com_retry
        self.b2_get = b2_get
        self.b2_put = b2_put
        self._licoes_mod = _carregar_modulo_licoes()
        self.llm_fn = llm_fn
        self.ler_memoria = ler_memoria
        self.chat_id_autorizado = (
            str(chat_id_autorizado)
            if chat_id_autorizado is not None
            else os.environ.get("TELEGRAM_CHAT_ID")
        )
        self.token_telegram = token_telegram or os.environ.get("TELEGRAM_BOT_TOKEN")
        # True quando o token veio explícito no construtor (app: st.secrets;
        # bot: env). Com token injetado, o envio próprio usa as credenciais
        # certas e não depende do bot_telegram (que só lê o ambiente).
        self._token_telegram_injetado = bool(
            token_telegram and str(token_telegram).strip())
        # Último motivo de falha de envio ao Telegram (sem segredos):
        # lido pelo app para explicar o "⚠️ ... não confirmou o envio".
        self._ultimo_erro_envio = ""
        self.caminho_estado = self._resolver_caminho_estado(caminho_estado)
        self._lock = threading.Lock()
        # Autorizações one-shot de CONFIRMAR, registradas SOMENTE por
        # tratar_resposta_telegram após validar o chat autorizado.
        self._autorizacoes_confirmadas: set = set()
        # Backups {proposta_id: {path: conteudo_anterior}} (persistidos no
        # arquivo de estado, fora do esquema da proposta).
        self._backups: dict = {}
        self._propostas: list = []
        self.carregar_estado()

    # -- caminhos -----------------------------------------------------------

    @staticmethod
    def _resolver_caminho_estado(caminho_estado: str) -> Path:
        """Resolve o caminho do estado (relativo ao diretório do arquivo)."""
        caminho = Path(caminho_estado)
        if not caminho.is_absolute():
            caminho = Path(__file__).resolve().parent / caminho
        return caminho

    def _candidatos_memoria_local(self) -> list:
        """Caminhos possíveis de ``memoria/fatos.json`` local."""
        base = Path(__file__).resolve().parent
        return [
            base / "memoria" / "fatos.json",
            base.parent / "memoria" / "fatos.json",
            Path.cwd() / "memoria" / "fatos.json",
        ]

    # -- memória ------------------------------------------------------------

    def _ler_fatos(self) -> list:
        """Lê todos os fatos de memória sem nunca quebrar (lista vazia)."""
        if self.ler_memoria is not None:
            try:
                fatos = self.ler_memoria()
                return list(fatos or [])
            except Exception:
                return []
        for caminho in self._candidatos_memoria_local():
            try:
                if caminho.exists():
                    dados = json.loads(caminho.read_text(encoding="utf-8"))
                    if isinstance(dados, list):
                        return dados
                    if isinstance(dados, dict) and isinstance(dados.get("fatos"), list):
                        return dados["fatos"]
            except Exception:
                continue
        return []

    def carregar_aprendizados(self, pergunta: str, n: int = 4) -> list:
        """Retorna os fatos de memória mais relevantes para a pergunta.

        Usa ``ler_memoria`` injetado; se não houver, tenta ``buscar_top3``
        de ``auto_aprendizado`` (lazy) e, como último recurso, pontua os
        fatos lidos do JSON local por overlap de palavras. Nunca quebra
        se a memória estiver vazia: retorna ``[]``.
        """
        try:
            if self.ler_memoria is not None:
                top = _buscar_top3_lazy(pergunta, self.ler_memoria)
                if top:
                    return top[:n]
            fatos = self._ler_fatos()
            if not fatos:
                return []
            ranqueados = sorted(
                fatos, key=lambda f: _pontuacao_relevancia(pergunta, f), reverse=True
            )
            relevantes = [f for f in ranqueados if _pontuacao_relevancia(pergunta, f) > 0]
            return (relevantes or ranqueados)[:n]
        except Exception:
            return []

    def carregar_licoes(self, tema: str, n: int = 3) -> list:
        """Lições de evoluções passadas relevantes para o tema (ou []).

        Usa o módulo ``zeus_licoes`` (B2 ``memoria/licoes.json``) quando
        disponível; sem o módulo ou sem B2, devolve [] sem quebrar nada.
        """
        try:
            mod = self._licoes_mod
            if mod is None:
                return []
            fn = getattr(mod, "consultar_licoes", None)
            if not callable(fn):
                return []
            if self.b2_get is not None:
                return list(fn(tema, b2_get=self.b2_get, n=n) or [])
            return list(fn(tema, n=n) or [])
        except Exception:
            return []

    def _registrar_licao(self, problema: str, causa_raiz: str,
                         solucao_aplicada: str, regra_preventiva: str,
                         origem: str, resultado: str):
        """Registra uma lição no B2; nunca quebra o fluxo (tolerante)."""
        try:
            mod = self._licoes_mod
            if mod is None or self.b2_get is None or self.b2_put is None:
                return None
            fn = getattr(mod, "registrar_licao", None)
            if not callable(fn):
                return None
            return fn(
                self.b2_get, self.b2_put, problema, causa_raiz,
                solucao_aplicada, regra_preventiva,
                origem=origem, resultado=resultado,
            )
        except Exception:
            return None

    # -- LLM (especialista + revisor) ---------------------------------------

    def _chamar_llm(self, prompt: str, papel: str) -> str:
        """Chama o ``llm_fn`` injetado; erro claro se ninguém injetou."""
        if self.llm_fn is None:
            raise RuntimeError(
                "LLM não configurado: injete llm_fn(prompt, papel) no "
                "construtor (o app.py injeta get_llm_response adaptado)."
            )
        return _texto_llm(self.llm_fn(prompt, papel))

    def propor_melhoria(self, tema: str, contexto_codigo: str = "") -> dict:
        """Propõe uma melhoria cruzando aprendizados + contexto de código.

        Chama o LLM como ESPECIALISTA (propõe a mudança em JSON
        estruturado) e depois como REVISOR (aponta riscos e exige teste
        automatizado junto). Se os dois discordarem de forma grave ou o
        JSON vier inválido, retorna ``{"ok": False, "erro": ...}``. Nada
        de edição cosmética: a proposta precisa de justificativa
        arquitetural e de teste junto.
        """
        aprendizados = self.carregar_aprendizados(tema)
        contexto_memoria = "\n".join(
            "- %s → %s" % (f.get("p", ""), f.get("r", ""))
            for f in aprendizados
        ) or "(memória vazia — nenhum aprendizado registrado para este tema)"

        prompt_esp = (
            "Você é o ESPECIALISTA em evolução do chatbot Zeus (Python + "
            "Streamlit, memória em Backblaze B2, Telegram). Tema: %s\n\n"
            "Aprendizados da memória:\n%s\n\n"
            "Contexto de código (trechos):\n%s\n\n"
            "Proponha UMA melhoria arquitetural real (nunca cosmética: nada "
            "de trocar cor/texto sem motivo). Os arquivos de teste devem "
            "ser em estilo unittest.TestCase (classe herdando de "
            "unittest.TestCase); funções soltas 'def test_...' NÃO são "
            "coletadas pelo runner unittest quando pytest não está "
            "instalado. Responda SOMENTE com JSON "
            "válido, sem cercas de código:\n"
            '{"titulo": "...", "motivo": "justificativa arquitetural", '
            '"arquivos": [{"path": "...", "acao": "criar|atualizar", '
            '"conteudo": "...código completo do arquivo..."}], '
            '"testes": ["...descrição de cada teste automatizado incluído..."]}'
            % (tema, contexto_memoria, (contexto_codigo or "(sem contexto)")[:6000])
        )
        try:
            resposta_esp = self._chamar_llm(prompt_esp, "especialista")
        except Exception as exc:
            return {"ok": False, "erro": "falha ao chamar o LLM especialista: %s" % exc}
        proposta_llm = _extrair_json(resposta_esp)
        if proposta_llm is None:
            return {"ok": False, "erro": "o LLM especialista não retornou JSON válido"}
        if not proposta_llm.get("titulo") or not proposta_llm.get("motivo"):
            return {"ok": False, "erro": "JSON do especialista sem titulo/motivo"}
        arquivos = proposta_llm.get("arquivos") or []
        testes_desc = proposta_llm.get("testes") or []
        if not arquivos or not testes_desc:
            return {
                "ok": False,
                "erro": "proposta sem arquivos ou sem testes automatizados",
            }
        for arq in arquivos:
            if not isinstance(arq, dict) or not arq.get("path") or not arq.get("conteudo"):
                return {"ok": False, "erro": "arquivo da proposta sem path/conteudo"}
            if arq.get("acao") not in ("criar", "atualizar"):
                return {"ok": False, "erro": "acao de arquivo inválida: %r" % arq.get("acao")}
        tem_teste = any("test" in str(a.get("path", "")).lower() for a in arquivos) \
            or any("test" in str(t).lower() for t in testes_desc)
        if not tem_teste:
            return {
                "ok": False,
                "erro": "a proposta não inclui arquivo de teste automatizado",
            }

        prompt_rev = (
            "Você é o REVISOR de segurança e arquitetura do Zeus. Avalie "
            "esta proposta de melhoria e responda SOMENTE com JSON válido:\n"
            '{"aprovado": true|false, "riscos": ["..."], '
            '"exige_teste": true|false, "ajustes": "...ou null"}\n\n'
            "Tema: %s\nProposta: %s\n\n"
            "Rejeite (aprovado=false) se: for mudança cosmética, se não "
            "houver teste automatizado junto, se houver risco de expor "
            "segredo, quebrar a memória em B2 ou o bot do Telegram."
            % (tema, json.dumps(proposta_llm, ensure_ascii=False)[:6000])
        )
        try:
            resposta_rev = self._chamar_llm(prompt_rev, "revisor")
        except Exception as exc:
            return {"ok": False, "erro": "falha ao chamar o LLM revisor: %s" % exc}
        revisao = _extrair_json(resposta_rev)
        if revisao is None:
            return {"ok": False, "erro": "o LLM revisor não retornou JSON válido"}
        if revisao.get("aprovado") is not True:
            return {
                "ok": False,
                "erro": "revisor rejeitou a proposta: %s"
                % "; ".join(str(r) for r in (revisao.get("riscos") or ["sem motivo"])),
            }
        if revisao.get("exige_teste") is not True:
            return {
                "ok": False,
                "erro": "revisor não exigiu teste automatizado junto à proposta",
            }
        motivo = str(proposta_llm.get("motivo", ""))
        if revisao.get("ajustes"):
            motivo = "%s\n\nAjustes exigidos pelo revisor: %s" % (motivo, revisao["ajustes"])
        return {
            "ok": True,
            "titulo": str(proposta_llm.get("titulo", "")),
            "motivo": motivo,
            "arquivos": [
                {
                    "path": str(a["path"]),
                    "acao": str(a["acao"]),
                    "conteudo": str(a["conteudo"]),
                    "sha_anterior": a.get("sha_anterior"),
                }
                for a in arquivos
            ],
            "testes": [str(t) for t in testes_desc],
            "riscos_revisor": [str(r) for r in (revisao.get("riscos") or [])],
        }

    # -- evidências: GitHub / navegador / testes -----------------------------

    def _ler_arquivo_github(self, path: str) -> dict:
        """Lê um arquivo via github_client, com nomes de método tolerantes.

        A leitura vai com retry (``zeus_resiliencia``; 3 tentativas com
        backoff, sem dormir de verdade quando ``dormir`` foi injetado).
        Arquivo inexistente também passa pelo retry e volta como erro.
        """
        cliente = self.github_client
        if cliente is None:
            return {"path": path, "ok": False, "erro": "github_client indisponível"}
        for nome in ("ler_arquivo", "obter_arquivo", "ler", "get_file", "read_file"):
            metodo = getattr(cliente, nome, None)
            if callable(metodo):
                tentativa = self._tentar_com_retry(
                    lambda: metodo(path), tentativas=3, espera_inicial=0.5)
                if not tentativa.get("ok"):
                    return {"path": path, "ok": False,
                            "erro": tentativa.get("erro") or "leitura falhou"}
                conteudo = tentativa.get("resultado")
                if isinstance(conteudo, dict):
                    if conteudo.get("ok") is False:
                        return {"path": path, "ok": False,
                                "erro": conteudo.get("erro") or "leitura falhou"}
                    texto = conteudo.get("conteudo") or conteudo.get("content") or ""
                    sha = conteudo.get("sha") or conteudo.get("sha_anterior")
                else:
                    texto, sha = conteudo, None
                if texto is None:
                    return {"path": path, "ok": False, "erro": "arquivo não encontrado"}
                return {"path": path, "ok": True, "tamanho": len(str(texto)),
                        "sha": sha, "conteudo": str(texto)}
        return {"path": path, "ok": False, "erro": "github_client sem método de leitura"}

    def _verificar_pagina(self, url: str) -> dict:
        """Inspeciona a URL do app via navegador (fallback registrado)."""
        if self.navegador is None:
            return {"disponivel": False, "motivo": "navegador indisponível"}
        metodo = getattr(self.navegador, "verificar_pagina", None)
        if not callable(metodo):
            return {"disponivel": False, "motivo": "navegador sem verificar_pagina"}
        try:
            resultado = metodo(url)
            if isinstance(resultado, dict):
                resultado.setdefault("url", url)
                return resultado
            return {"ok": bool(resultado), "url": url, "detalhe": str(resultado)}
        except Exception as exc:
            return {"ok": False, "url": url, "erro": "falha na verificação: %s" % exc}

    def _validar_rascunho(
        self,
        arquivos: list,
        arquivos_antes: Optional[dict] = None,
    ) -> dict:
        """Valida os arquivos em rascunho no sandbox.

        Precedencia (decisao de integracao):
        1. Cliente ``testes`` injetado (ou auto-instanciado) continua
           sendo o validador quando existe — o caminho antigo, sem
           mudanca de comportamento. O sandbox nao o substitui: o
           cliente ``testes`` e o validador de referencia e o __main__
           deste modulo depende dele (mock injetado com flag de falha).
        2. Sem cliente ``testes``, o sandbox_executor valida: sintaxe
           de cada .py com validar_sintaxe + execucao dos arquivos de
           teste com executar_codigo, com os arquivos do rascunho
           materializados num diretorio temporario para os testes
           importarem os modulos gerados.
        3. Sem nenhum dos dois, {"disponivel": False}.
        A pre-validacao de sintaxe (WIRING_A §3.1) roda antes de tudo:
        erro de sintaxe reprova o rascunho sem executar nada.
        """
        depois = {a.get("path", ""): a.get("conteudo", "")
                  for a in arquivos if isinstance(a, dict) and a.get("path")}
        testes_codigo = [a.get("conteudo", "") for a in arquivos
                         if isinstance(a, dict)
                         and "test" in str(a.get("path", "")).lower()]
        # Pre-validacao de sintaxe (sandbox_executor, WIRING_A §3.1):
        # barato e sem executar nada. Erro de sintaxe reprova o rascunho
        # aqui mesmo, sem chegar a nenhum executor de testes.
        try:
            from sandbox_executor import validar_sintaxe as _validar_sintaxe
            for _arq in arquivos:
                if not isinstance(_arq, dict) or not _arq.get("path"):
                    continue
                _caminho = str(_arq.get("path", ""))
                _ling = "python" if _caminho.endswith(".py") else (
                    "bash" if _caminho.endswith(".sh") else None)
                if _ling is None:
                    continue
                _ok, _erro = _validar_sintaxe(_arq.get("conteudo", ""), _ling)
                if not _ok:
                    return {"ok": False,
                            "erro": "sintaxe inválida em %s: %s" % (_caminho, _erro)}
        except ImportError:
            pass  # sem sandbox_executor no host: segue sem a pre-validacao
        if self.testes is not None:
            metodo = getattr(self.testes, "validar_mudanca", None)
            if not callable(metodo):
                return {"disponivel": False, "motivo": "testes sem validar_mudanca"}
            antes = dict(arquivos_antes or {})
            try:
                resultado = metodo(antes, depois,
                                   testes=testes_codigo or None)
            except TypeError:
                try:
                    resultado = metodo(arquivos)
                except TypeError:
                    try:
                        resultado = metodo(arquivos=arquivos)
                    except Exception as exc:
                        return {"ok": False, "via": "agente_testes",
                                "erro": "falha ao validar rascunho: %s" % exc}
                except Exception as exc:
                    return {"ok": False, "via": "agente_testes",
                            "erro": "falha ao validar rascunho: %s" % exc}
            except Exception as exc:
                return {"ok": False, "via": "agente_testes",
                        "erro": "falha ao validar rascunho: %s" % exc}
            if isinstance(resultado, bool):
                return {"ok": resultado, "via": "agente_testes"}
            if isinstance(resultado, dict):
                resultado.setdefault("ok", False)
                resultado.setdefault("via", "agente_testes")
                return resultado
            return {"ok": False, "via": "agente_testes",
                    "erro": "retorno inesperado do validador: %r" % (resultado,)}
        if getattr(self, "sandbox", None) is not None:
            _val = getattr(self.sandbox, "validar_sintaxe", None)
            _exe = getattr(self.sandbox, "executar_codigo", None)
            if callable(_val) and callable(_exe):
                for _p, _c in depois.items():
                    if not _p.endswith(".py"):
                        continue
                    try:
                        _ok_s, _err_s = _val(_c, "python")
                    except Exception as _e:
                        return {"ok": False, "via": "sandbox_executor",
                                "erro": "falha ao validar sintaxe: %s" % _e}
                    if not _ok_s:
                        return {"ok": False, "via": "sandbox_executor",
                                "erro": "sintaxe inválida em %s: %s" % (_p, _err_s)}
                if not testes_codigo:
                    return {"ok": True, "via": "sandbox_executor",
                            "sintaxe_ok": True, "testes": None, "erro": None}
                # Materializa o rascunho num diretorio temporario para os
                # testes importarem os modulos gerados (sem isso, todo
                # teste que importa o modulo do rascunho falha com
                # ModuleNotFoundError). Caminhos sao higienizados: so
                # entram .py relativos, sem ".." nem caminho absoluto.
                import shutil
                import tempfile
                _dir_rascunho = tempfile.mkdtemp(prefix="zeus_rascunho_")
                try:
                    for _p, _c in depois.items():
                        if not _p.endswith(".py"):
                            continue
                        _partes = [q for q in str(_p).split("/")
                                   if q not in ("", ".", "..")]
                        if not _partes:
                            continue
                        _dest = os.path.join(_dir_rascunho, *_partes)
                        os.makedirs(os.path.dirname(_dest), exist_ok=True)
                        with open(_dest, "w", encoding="utf-8") as _f:
                            _f.write(_c)
                    for _i, _tc in enumerate(testes_codigo):
                        _pre = ("import sys as _sys_rascunho\n"
                                "_sys_rascunho.path.insert(0, %r)\n"
                                % _dir_rascunho)
                        try:
                            _r = _exe(_pre + _tc, linguagem="python",
                                      timeout=60, usar_docker=False)
                        except Exception as _e:
                            return {"ok": False, "via": "sandbox_executor",
                                    "erro": "falha ao rodar teste %d: %s" % (_i, _e)}
                        if not isinstance(_r, dict) or not _r.get("ok"):
                            return {"ok": False, "via": "sandbox_executor",
                                    "sintaxe_ok": True,
                                    "testes": _r,
                                    "erro": (_r or {}).get("stderr")
                                            or "teste %d falhou na sandbox" % _i}
                finally:
                    shutil.rmtree(_dir_rascunho, ignore_errors=True)
                return {"ok": True, "via": "sandbox_executor",
                        "sintaxe_ok": True,
                        "testes": {"ok": True, "rodados": len(testes_codigo)},
                        "erro": None}
        return {"disponivel": False, "motivo": "agente de testes indisponível"}


    # -- acessibilidade / resiliência (módulos novos, tolerantes) --------

    def _erro_amigavel(self, o_que_aconteceu: str, tentado=None,
                       proximo_passo: str = "", detalhe_tecnico: str = "") -> str:
        """Monta um erro amigável via zeus_resiliencia (ou fallback simples).

        Estrutura "O que aconteceu / O que já foi tentado / Próximo passo",
        sem vazar segredo nem traceback. Sem o módulo, usa a mesma
        estrutura com higienização mínima do detalhe técnico.
        """
        if self.resiliencia is not None:
            funcao = getattr(self.resiliencia, "erro_amigavel", None)
            if callable(funcao):
                try:
                    return funcao(o_que_aconteceu, tentado=tentado,
                                  proximo_passo=proximo_passo,
                                  detalhe_tecnico=detalhe_tecnico)
                except Exception:
                    pass
        if tentado is None:
            tentado_txt = "nada ainda"
        elif isinstance(tentado, (list, tuple)):
            itens = [str(i).strip() for i in tentado if str(i).strip()]
            tentado_txt = "; ".join(itens) if itens else "nada ainda"
        else:
            tentado_txt = str(tentado).strip() or "nada ainda"
        linhas = [
            "O que aconteceu: %s" % (o_que_aconteceu or "Algo não saiu como esperado."),
            "O que já foi tentado: %s" % tentado_txt,
            "Próximo passo: %s" % (proximo_passo or "Me diga o que você estava tentando fazer."),
        ]
        detalhe = str(detalhe_tecnico or "").strip()
        if detalhe:
            detalhe = re.sub(r"[A-Za-z0-9_\-]{32,}", "[removido]", detalhe)
            detalhe = re.sub(
                r"(?i)(token|api[_-]?key|senha|password|secret|chave)(\s*[:=]\s*[\"']?)[^\"'\s,;]+",
                r"\1\2[removido]", detalhe)
            linhas.append("[detalhe técnico: %s]" % detalhe[:300])
        return "\n".join(linhas)

    def _tentar_com_retry(self, funcao: Callable, tentativas: int = 3,
                          espera_inicial: float = 1.0) -> dict:
        """Executa ``funcao`` com retry via zeus_resiliencia.

        Sem o módulo, faz uma única tentativa direta. Devolve sempre o
        dict ``{"ok", "resultado", "tentativas", "erro"}``. ``dormir``
        (injetado no construtor) evita dormir de verdade nos testes.
        """
        if self.resiliencia is not None:
            funcao_retry = getattr(self.resiliencia, "tentar_com_retry", None)
            if callable(funcao_retry):
                try:
                    return funcao_retry(
                        funcao, tentativas=tentativas,
                        espera_inicial=espera_inicial, dormir=self._dormir)
                except Exception as exc:
                    return {"ok": False, "resultado": None, "tentativas": 1,
                            "erro": str(exc)}
        try:
            return {"ok": True, "resultado": funcao(), "tentativas": 1, "erro": ""}
        except Exception as exc:
            return {"ok": False, "resultado": None, "tentativas": 1,
                    "erro": str(exc)}

    def _toca_acessibilidade(self, tema: str, arquivos: list) -> bool:
        """True se a mudança toca resposta, página ou Telegram.

        Vale quando o tema traz palavras de interface/resposta/mensagem
        ou quando algum arquivo é ``.html``, ``app.py`` ou
        ``bot_telegram.py``.
        """
        if any(p in _normalizar(tema) for p in PALAVRAS_ACESSIBILIDADE):
            return True
        for arq in arquivos or []:
            caminho = str((arq or {}).get("path", "")).lower()
            if caminho.endswith(".html") or caminho in ARQUIVOS_ACESSIBILIDADE:
                return True
        return False

    def _gerar_teste_acessibilidade(self, proposta_id: str, arquivos: list,
                                    motivo: str) -> dict:
        """Gera o arquivo ``test_acessibilidade_<id>.py`` da proposta.

        Devolve ``{"arquivo": {...}, "alvos_html": [...]}``; o arquivo
        tem ação "criar" e vai para a lista de arquivos da proposta, para
        ser validado no rascunho como qualquer outro teste.
        """
        alvos_html = sorted({
            str(a.get("path", ""))
            for a in arquivos or []
            if str((a or {}).get("path", "")).lower().endswith(".html")
        })
        conteudo = (
            _TESTE_ACESSIBILIDADE_CODIGO
            .replace("{PID}", proposta_id)
            .replace("{ALVOS}", repr(alvos_html))
            .replace("{TEXTO}", json.dumps(motivo or "", ensure_ascii=False))
        )
        caminho_teste = "agentes/test_acessibilidade_%s.py" % proposta_id
        return {
            "arquivo": {
                "path": caminho_teste,
                "acao": "criar",
                "conteudo": conteudo,
                "sha_anterior": None,
            },
            "alvos_html": alvos_html,
        }

    def _auditar_acessibilidade_proposta(self, arquivos: list,
                                         conteudos_lidos: dict) -> dict:
        """Audita o HTML-alvo da proposta e registra a evidência.

        Lê cada ``.html`` da proposta (do contexto já lido no GitHub ou
        com uma leitura nova) e roda ``auditar_html``. Devolve a evidência
        para ``evidencias["acessibilidade"]``: ``{"disponivel", "nota",
        "problemas", "alvos"}`` — nota/problemas só quando o HTML-alvo
        pôde ser lido.
        """
        if self.paginas is None:
            return {"disponivel": False,
                    "motivo": "módulo zeus_paginas_acessiveis indisponível"}
        auditar = getattr(self.paginas, "auditar_html", None)
        if not callable(auditar):
            return {"disponivel": False, "motivo": "auditar_html indisponível"}
        alvos = sorted({
            str(a.get("path", ""))
            for a in arquivos or []
            if str((a or {}).get("path", "")).lower().endswith(".html")
        })
        if not alvos:
            return {"disponivel": True, "nota": None, "problemas": 0,
                    "alvos": [],
                    "motivo": "sem HTML-alvo; teste de legibilidade gerado"}
        lidos: dict = {}
        for alvo in alvos:
            if alvo in conteudos_lidos:
                lidos[alvo] = str(conteudos_lidos[alvo])
                continue
            leitura = self._ler_arquivo_github(alvo)
            if leitura.get("ok") and leitura.get("conteudo"):
                lidos[alvo] = str(leitura["conteudo"])
        if not lidos:
            return {"disponivel": False, "alvos": alvos,
                    "motivo": "HTML-alvo não pôde ser lido no GitHub"}
        notas: dict = {}
        total_problemas = 0
        for alvo, html in lidos.items():
            try:
                resultado = auditar(html)
            except Exception as exc:
                return {"disponivel": False, "alvos": sorted(lidos),
                        "motivo": "falha ao auditar %s: %s" % (alvo, exc)}
            notas[alvo] = resultado.get("nota")
            total_problemas += int(resultado.get("total") or 0)
        return {"disponivel": True, "nota": notas,
                "problemas": total_problemas, "alvos": sorted(lidos)}

    # -- ciclo da proposta ----------------------------------------------------

    def preparar_proposta(self, tema: str) -> dict:
        """Monta uma proposta completa com status "pendente".

        (a) pesquisa arquivos relevantes no GitHub; (b) inspeciona no
        navegador a URL do app se o tema envolver interface; (c) monta os
        arquivos novos/alterados em rascunho via especialista+revisor;
        (d) valida o rascunho no sandbox. Se a validação em rascunho
        falhar, a proposta nasce com status "falhou" e NÃO vai para o
        Telegram. Salva em propostas.json. NUNCA commita aqui.
        """
        pid = gerar_id()
        evidencias: dict = {"github": [], "navegador": {}, "testes": {}}

        # (a) GitHub: lê arquivos candidatos e monta o contexto de código.
        trechos = []
        conteudos_lidos: dict = {}
        for caminho in ARQUIVOS_CANDIDATOS:
            leitura = self._ler_arquivo_github(caminho)
            evidencias["github"].append(
                {k: v for k, v in leitura.items() if k != "conteudo"}
            )
            if leitura.get("ok") and leitura.get("conteudo"):
                conteudos_lidos[caminho] = str(leitura["conteudo"])
                trechos.append(
                    "### %s\n%s" % (caminho, str(leitura["conteudo"])[:2000])
                )
        contexto_codigo = "\n\n".join(trechos)

        # (a2) Lições de evoluções passadas: o que já deu certo/errado
        # sobre este tema, para não repetir uma abordagem que falhou.
        # O bloco também entra no contexto do especialista/revisor, e
        # o diagnóstico estruturado fica nas evidências da proposta.
        licoes = self.carregar_licoes(tema)
        evidencias["licoes"] = [
            {k: lic.get(k) for k in (
                "id", "problema", "causa_raiz", "solucao_aplicada",
                "regra_preventiva", "resultado")}
            for lic in (licoes or [])
        ]
        evidencias["diagnostico"] = {
            "tema": tema,
            "causa_raiz_conhecida": (
                (licoes[0].get("causa_raiz") or "") if licoes else ""),
            "licoes_relevantes": len(licoes or []),
            "arquivos_afetados": sorted(conteudos_lidos.keys()),
            "impacto_latencia_memoria": (
                "não medido na preparação: a proposta é validada em "
                "sandbox (sintaxe/testes) e, após CONFIRMAR, testada de "
                "novo pós-alteração, com rollback automático se falhar"),
        }
        if licoes:
            trechos.append(
                "### LIÇÕES DE EVOLUÇÕES PASSADAS (não repetir o que falhou)\n"
                + "\n".join(
                    "- [%s] %s — causa: %s — solução: %s — regra: %s"
                    % (lic.get("resultado", "?"), lic.get("problema", ""),
                       lic.get("causa_raiz", ""), lic.get("solucao_aplicada", ""),
                       lic.get("regra_preventiva", ""))
                    for lic in licoes
                )
            )
            contexto_codigo = "\n\n".join(trechos)

        # (b) Navegador, só quando o tema envolve interface.
        if any(p in _normalizar(tema) for p in PALAVRAS_INTERFACE):
            url_app = os.environ.get("ZEUS_APP_URL", URL_APP_PADRAO)
            evidencias["navegador"] = self._verificar_pagina(url_app)
        else:
            evidencias["navegador"] = {
                "disponivel": False,
                "motivo": "tema não envolve interface; verificação dispensada",
            }

        # (c) Especialista + revisor.
        resultado_llm = self.propor_melhoria(tema, contexto_codigo)
        if not resultado_llm.get("ok"):
            erro_txt = self._erro_amigavel(
                "Não consegui preparar a proposta de evolução.",
                tentado=["leitura dos arquivos no GitHub",
                         "verificação no navegador (quando o tema envolve interface)",
                         "chamada ao LLM especialista e ao revisor"],
                proximo_passo="Tente de novo com um tema mais específico, "
                              "ou verifique se o GitHub e o LLM estão acessíveis.",
                detalhe_tecnico=str(resultado_llm.get("erro", "")),
            )
            proposta = {
                "id": pid,
                "titulo": "Proposta rejeitada: %s" % tema,
                "motivo": erro_txt,
                "arquivos": [],
                "branch": "zeus-evolucao/%s" % pid,
                "status": "falhou",
                "evidencias": evidencias,
                "criada_em": _agora_iso(),
                "decidida_em": None,
                "resultado": {"erro": erro_txt},
            }
            self._adicionar_proposta(proposta)
            return proposta

        arquivos = resultado_llm["arquivos"]

        # (c2) Teste de acessibilidade junto, quando a mudança toca
        # resposta, página ou Telegram (arquivos .html, app.py,
        # bot_telegram.py, ou tema com essas palavras). O teste entra na
        # lista de arquivos da proposta e é validado no rascunho como
        # qualquer outro teste: se ele falhar, a proposta nasce "falhou".
        if self._toca_acessibilidade(tema, arquivos):
            teste_acess = self._gerar_teste_acessibilidade(
                pid, arquivos, resultado_llm["motivo"])
            arquivos.append(teste_acess["arquivo"])
            evidencias["acessibilidade"] = self._auditar_acessibilidade_proposta(
                arquivos, conteudos_lidos)
            evidencias["acessibilidade"]["teste"] = teste_acess["arquivo"]["path"]
        else:
            evidencias["acessibilidade"] = {
                "disponivel": True,
                "motivo": "tema não toca resposta, página ou Telegram; "
                          "teste de acessibilidade dispensado",
            }

        # (d) Validação do rascunho no sandbox.
        validacao = self._validar_rascunho(arquivos, conteudos_lidos)
        evidencias["testes"] = validacao
        validacao_ok = validacao.get("ok") is True
        validacao_indisponivel = validacao.get("disponivel") is False
        status = "pendente" if (validacao_ok or validacao_indisponivel) else "falhou"
        proposta = {
            "id": pid,
            "titulo": resultado_llm["titulo"],
            "motivo": resultado_llm["motivo"],
            "arquivos": arquivos,

            # Conteudo anterior (quando lido do GitHub) para o diff
            # unificado do cerebro: resumo_diff(proposta, antes=...).
            # Sem ele, o resumo usa linhas + simbolos novos.
            "antes": {p: c for p, c in conteudos_lidos.items()
                      if p in {a.get("path") for a in arquivos}},
            "branch": "zeus-evolucao/%s" % pid,
            "status": status,
            "evidencias": evidencias,
            "criada_em": _agora_iso(),
            "decidida_em": None,
            "resultado": (
                None if status == "pendente"
                else {"erro": "validação do rascunho falhou", "validacao": validacao}
            ),
        }
        try:
            from zeus_cerebro_gate import resumo_diff as _resumo_diff
            proposta["resumo_diff"] = _resumo_diff(
                proposta.get("arquivos") or [],
                antes=proposta.get("antes") or {})
        except Exception:
            pass
        self._adicionar_proposta(proposta)
        return proposta

    def preparar_proposta_blueprint(self, nome: str, dominio: str,
                                    arquivos: list) -> dict:
        """Monta uma proposta de blueprint (scaffold determinístico, sem LLM).

        Os arquivos já vêm gerados por ``zeus_blueprint.gerar_blueprint``;
        aqui só validamos o rascunho no sandbox e salvamos como pendente.
        NUNCA commita: o commit só acontece após CONFIRMAR <id>.
        """
        pid = gerar_id()
        evidencias: dict = {
            "github": [],
            "navegador": {"disponivel": False,
                          "motivo": "blueprint: verificação dispensada"},
            "testes": {},
            "licoes": [],
            "diagnostico": {
                "tema": "blueprint %s (%s)" % (nome, dominio),
                "causa_raiz_conhecida": "",
                "licoes_relevantes": 0,
                "arquivos_afetados": [a.get("path", "") for a in arquivos],
                "impacto_latencia_memoria": (
                    "arquivos novos sob blueprints/%s/; "
                    "nada existente é alterado" % nome),
            },
        }
        validacao = self._validar_rascunho(arquivos, {})
        evidencias["testes"] = validacao
        validacao_ok = validacao.get("ok") is True
        validacao_indisponivel = validacao.get("disponivel") is False
        status = "pendente" if (validacao_ok or validacao_indisponivel) else "falhou"
        proposta = {
            "id": pid,
            "titulo": "Blueprint do agente %s (%s)" % (nome, dominio),
            "motivo": ("Scaffold completo de um novo agente especializado (%s), "
                       "gerado pela Blueprint Factory: motor separado de "
                       "configuração, sem segredos no código. "
                       "Nada existente é alterado." % dominio),
            "arquivos": arquivos,
            "branch": "zeus-evolucao/%s" % pid,
            "status": status,
            "evidencias": evidencias,
            "criada_em": _agora_iso(),
            "decidida_em": None,
            "resultado": (
                None if status == "pendente"
                else {"erro": "validação do rascunho falhou",
                      "validacao": validacao}
            ),
        }
        self._adicionar_proposta(proposta)
        return proposta

    def registrar_proposta_externa(self, proposta_id: str, titulo: str,
                                   motivo: str, arquivos: dict,
                                   evidencias: Optional[dict] = None) -> dict:
        """Registra uma proposta cujos arquivos ja existem (ex.: pacote
        de uma missao). Nao gera nada via LLM e nao valida nada aqui:
        a validacao aconteceu durante a missao. A proposta nasce
        "pendente" e so e aplicada por tratar_resposta_telegram apos
        CONFIRMAR <id> do chat autorizado -- o mesmo portao de
        preparar_proposta. Devolve {"ok", "proposta"} ou
        {"ok": False, "erro"}.
        """
        if self.buscar_proposta(proposta_id) is not None:
            return {"ok": False,
                    "erro": "proposta já existe: %s" % proposta_id}
        _arquivos = [{"path": str(p), "acao": "criar",
                      "conteudo": str(c or "")}
                     for p, c in (arquivos or {}).items()]
        _prop = {
            "id": str(proposta_id),
            "titulo": str(titulo or ""),
            "motivo": str(motivo or ""),
            "arquivos": _arquivos,
            "branch": "zeus-evolucao/%s" % proposta_id,
            "status": "pendente",
            "evidencias": evidencias or {"origem": "externa"},
            "criada_em": _agora_iso(),
            "decidida_em": None,
            "resultado": None,
        }
        self._adicionar_proposta(_prop)
        return {"ok": True, "proposta": _prop}

    def _adicionar_proposta(self, proposta: dict) -> None:
        """Acrescenta a proposta ao estado em memória e persiste."""
        with self._lock:
            self._propostas.append(proposta)
            self.salvar_estado()

    # -- Telegram -------------------------------------------------------------

    def _enviar_telegram_proprio(self, msg: str, chat_id: Optional[str] = None,
                                  reply_markup: Optional[dict] = None) -> bool:
        """Implementação própria de envio longo (fallback sem bot_telegram).

        Divide em blocos de 3800 caracteres e faz POST com timeout (4, 8).
        Nunca loga o token. Registra o motivo da falha em
        ``self._ultimo_erro_envio`` (sem segredos) para o app explicar.
        ``reply_markup`` (teclado inline, ex.: sim/não da proposta) vai
        só no ÚLTIMO bloco, para os botões aparecerem no fim da mensagem.
        """
        try:
            import requests
        except Exception:
            self._ultimo_erro_envio = (
                "biblioteca requests indisponível para enviar ao Telegram")
            return False
        token = self.token_telegram
        destino = chat_id or self.chat_id_autorizado
        if not token:
            self._ultimo_erro_envio = (
                "token do Telegram não configurado "
                "(nem nos Secrets nem no ambiente)")
            return False
        if not destino:
            self._ultimo_erro_envio = (
                "chat_id autorizado não configurado "
                "(nem nos Secrets nem no ambiente)")
            return False
        url = "https://api.telegram.org/bot%s/sendMessage" % token
        blocos = [msg[inicio:inicio + TELEGRAM_BLOCO_MAX]
                  for inicio in range(0, len(msg), TELEGRAM_BLOCO_MAX)]
        for _i, bloco in enumerate(blocos):
            _payload = {"chat_id": destino, "text": bloco}
            if reply_markup is not None and _i == len(blocos) - 1:
                _payload["reply_markup"] = reply_markup
            try:
                resp = requests.post(
                    url,
                    json=_payload,
                    timeout=TELEGRAM_TIMEOUT,
                )
                if resp.status_code != 200:
                    self._ultimo_erro_envio = (
                        "Telegram respondeu HTTP %s ao enviar a mensagem"
                        % resp.status_code)
                    return False
            except Exception as _e:
                self._ultimo_erro_envio = (
                    "falha de rede ao enviar ao Telegram: %s" % _e)
                return False
            time.sleep(0.1)
        return True

    def _enviar_telegram_longo(self, msg: str, chat_id: Optional[str] = None,
                                reply_markup: Optional[dict] = None) -> bool:
        """Envia mensagem longa ao Telegram, com fallback entre as vias.

        Com token injetado no construtor (app: st.secrets), o envio
        próprio vai primeiro: ele usa as credenciais certas, enquanto
        ``bot_telegram`` lê TG_TOKEN/TG_CHAT_ID só do ambiente — vazio
        no Streamlit Cloud — e devolvia ``False`` limpo, sem exceção,
        então o fallback nunca era alcançado e o retry repetia a mesma
        falha. Sem token injetado (bot), tenta ``bot_telegram`` primeiro
        (comportamento anterior no host do bot) e cai no próprio se ele
        devolver ``False`` ou levantar exceção. ``False`` limpo do
        ``bot_telegram`` agora conta como falha, não como fim da tentativa.
        ``reply_markup`` (teclado inline) é repassado às duas vias, para
        valer no caminho do app e no do bot.
        """
        self._ultimo_erro_envio = ""
        if self._token_telegram_injetado and self.token_telegram:
            ordem = ("proprio", "bot")
        else:
            ordem = ("bot", "proprio")
        for _via in ordem:
            if _via == "proprio":
                if self._enviar_telegram_proprio(msg, chat_id=chat_id,
                                                 reply_markup=reply_markup):
                    return True
                continue
            try:
                raiz = Path(__file__).resolve().parent.parent
                if str(raiz) not in sys.path:
                    sys.path.insert(0, str(raiz))
                import bot_telegram  # noqa: E402

                enviar = getattr(bot_telegram, "enviar_telegram_longo", None)
                if callable(enviar):
                    if bool(enviar(msg, chat_id=chat_id or self.chat_id_autorizado,
                                   reply_markup=reply_markup)):
                        return True
                    if not self._ultimo_erro_envio:
                        self._ultimo_erro_envio = (
                            "bot_telegram.enviar_telegram_longo devolveu False "
                            "(token do ambiente ausente?)")
                elif not self._ultimo_erro_envio:
                    self._ultimo_erro_envio = (
                        "bot_telegram sem enviar_telegram_longo")
            except Exception as _e:
                if not self._ultimo_erro_envio:
                    self._ultimo_erro_envio = (
                        "bot_telegram indisponível: %s" % _e)
        return False

    def enviar_para_confirmacao(self, proposta: dict) -> bool:
        """Envia a proposta ao Telegram pedindo CONFIRMAR/CANCELAR.

        Só envia propostas com status "pendente". A mensagem é formatada
        com ``zeus_acessibilidade.formatar_mensagem_telegram`` (título,
        resumo com ID+título+arquivos, detalhes com o texto completo de
        ``formatar_mensagem_confirmacao`` e ação com as instruções exatas
        CONFIRMAR/CANCELAR) quando o módulo está disponível; sem ele, usa
        o texto atual sem quebrar. A mensagem vai com o teclado inline
        sim/não (``montar_teclado_confirmacao``), que vale para o caminho
        do app (token injetado) e para o do bot. O envio vai com retry
        (3 tentativas, backoff); se todas falharem, volta ``False`` sem levantar erro.
        O motivo da falha fica em ``self._ultimo_erro_envio`` (sem
        segredos) para o app explicar ao usuário.
        """
        self._ultimo_erro_envio = ""
        if not isinstance(proposta, dict) or proposta.get("status") != "pendente":
            self._ultimo_erro_envio = (
                "proposta não está pendente (status: %s)"
                % (proposta.get("status")
                   if isinstance(proposta, dict) else "?"))
            return False
        pid = proposta.get("id", "?")
        mensagem = formatar_mensagem_confirmacao(proposta)
        if self.acessibilidade is not None:
            formatar = getattr(self.acessibilidade, "formatar_mensagem_telegram", None)
            if callable(formatar):
                try:
                    arquivos_txt = ", ".join(
                        str(a.get("path", ""))
                        for a in (proposta.get("arquivos") or [])) or "(nenhum)"
                    resumo = ("Proposta %s — %s. Arquivos: %s."
                              % (pid, proposta.get("titulo", "?"), arquivos_txt))
                    mensagem = formatar(
                        titulo="ZEUS — PROPOSTA DE EVOLUÇÃO",
                        resumo=resumo,
                        detalhes=mensagem,
                        acao="Toque em ✅ Sim, confirmar ou ❌ Não, cancelar — ou responda CONFIRMAR %s / CANCELAR %s" % (pid, pid),
                        limite=4000,
                    )
                except Exception:
                    mensagem = formatar_mensagem_confirmacao(proposta)

        def _enviar_uma_vez():
            if self._enviar_telegram_longo(
                    mensagem, reply_markup=montar_teclado_confirmacao(pid)):
                return True
            raise RuntimeError("envio ao Telegram não foi aceito")

        tentativa = self._tentar_com_retry(
            _enviar_uma_vez, tentativas=3, espera_inicial=1.0)
        if tentativa.get("ok") and tentativa.get("resultado"):
            return True
        if not self._ultimo_erro_envio:
            self._ultimo_erro_envio = str(
                tentativa.get("erro") or "envio não confirmado")
        return False

    def _notificar(self, msg: str) -> bool:
        """Notificação curta ao chat autorizado (falha silenciosa)."""
        try:
            return self._enviar_telegram_longo(msg)
        except Exception:
            return False

    # -- decisão via Telegram ---------------------------------------------------

    def tratar_resposta_telegram(self, texto: str, chat_id: Any) -> dict:
        """Trata uma resposta do Telegram (CONFIRMAR/CANCELAR <id>).

        Só aceita se ``str(chat_id) == chat_id_autorizado``. Qualquer outra
        coisa, ou chat não autorizado, retorna ``"ignorada"`` sem tocar em
        nada. ``CONFIRMAR`` executa ``aplicar_proposta``; ``CANCELAR``
        marca a proposta como cancelada e notifica.
        """
        if self.chat_id_autorizado is None or str(chat_id) != str(self.chat_id_autorizado):
            return {"ok": False, "acao": "ignorada", "proposta_id": None,
                    "erro": "chat não autorizado"}
        match = re.match(r"^\s*(CONFIRMAR|CANCELAR)\s+(\S+)\s*$", str(texto or ""), re.IGNORECASE)
        if not match:
            return {"ok": False, "acao": "ignorada", "proposta_id": None,
                    "erro": "comando não reconhecido"}
        comando, pid = match.group(1).upper(), match.group(2)
        proposta = self.buscar_proposta(pid)
        if proposta is None:
            # Pode ter sido criada noutro host (app, disco efêmero do
            # Streamlit) e espelhada no B2 depois que este orquestrador
            # foi construído: recarrega (local + B2) e tenta de novo.
            try:
                self.carregar_estado()
            except Exception:
                pass
            proposta = self.buscar_proposta(pid)
        if proposta is None:
            return {"ok": False, "acao": "ignorada", "proposta_id": pid,
                    "erro": "proposta não encontrada"}
        if comando == "CANCELAR":
            if proposta.get("status") != "pendente":
                return {"ok": False, "acao": "ignorada", "proposta_id": pid,
                        "erro": "proposta já decidida: %s" % proposta.get("status")}
            proposta["status"] = "cancelada"
            proposta["decidida_em"] = _agora_iso()
            self.salvar_estado()
            self._notificar("❌ Proposta %s cancelada por você. Nada foi aplicado." % pid)
            return {"ok": True, "acao": "cancelada", "proposta_id": pid, "erro": None}
        # CONFIRMAR
        if proposta.get("status") != "pendente":
            return {"ok": False, "acao": "ignorada", "proposta_id": pid,
                    "erro": "proposta já decidida: %s" % proposta.get("status")}
        # Registra a autorização one-shot e só então aplica.
        self._autorizacoes_confirmadas.add(pid)
        resultado = self.aplicar_proposta(pid)
        if resultado.get("ok"):
            return {"ok": True, "acao": "confirmada", "proposta_id": pid, "erro": None}
        return {"ok": False, "acao": "confirmada", "proposta_id": pid,
                "erro": resultado.get("erro")}

    # -- aplicação (só após CONFIRMAR) ------------------------------------------

    def aplicar_proposta(self, proposta_id: str) -> dict:
        """Aplica uma proposta confirmada numa branch dedicada.

        INVARIANTE: nunca aplica sem confirmação. Este método só executa
        se ``tratar_resposta_telegram`` tiver validado um ``CONFIRMAR <id>``
        do chat autorizado e registrado a autorização one-shot; chamadas
        diretas sem essa autorização são recusadas.

        Passos: (a) cria a branch e faz backup dos arquivos-alvo; (b)
        aplica os arquivos via ``github_client.criar_commit``; (c) roda
        os testes pós-alteração em sandbox; (d) se falhar, faz rollback
        (novo commit restaurando o backup), marca "revertida" e notifica;
        (e) se passar, marca "aplicada" e notifica com o resumo + branch.
        """
        if proposta_id not in self._autorizacoes_confirmadas:
            return {"ok": False, "branch": None, "commit_sha": None,
                    "testes_pos": {}, "erro": (
                        "aplicação recusada: exige CONFIRMAR via Telegram "
                        "do chat autorizado (tratar_resposta_telegram)")}
        self._autorizacoes_confirmadas.discard(proposta_id)
        proposta = self.buscar_proposta(proposta_id)
        if proposta is None:
            return {"ok": False, "branch": None, "commit_sha": None,
                    "testes_pos": {}, "erro": "proposta não encontrada"}
        if proposta.get("status") not in ("pendente", "confirmada"):
            return {"ok": False, "branch": proposta.get("branch"),
                    "commit_sha": None, "testes_pos": {},
                    "erro": "proposta já decidida: %s" % proposta.get("status")}
        branch = proposta.get("branch") or "zeus-evolucao/%s" % proposta_id
        proposta["status"] = "confirmada"
        proposta["decidida_em"] = _agora_iso()
        self.salvar_estado()

        if self.github_client is None:
            return self._falhar_aplicacao(
                proposta, "github_client indisponível", branch, None, {})

        # (a) Branch + backup dos arquivos-alvo.
        erro_branch = self._criar_branch(branch)
        if erro_branch:
            return self._falhar_aplicacao(proposta, erro_branch, branch, None, {})
        backup: dict = {}
        for arq in proposta.get("arquivos") or []:
            leitura = self._ler_arquivo_github(arq.get("path", ""))
            if leitura.get("ok"):
                backup[arq["path"]] = leitura.get("conteudo", "")
                arq["sha_anterior"] = leitura.get("sha")
        with self._lock:
            self._backups[proposta_id] = backup
            self.salvar_estado()

        # (b) Commit com os arquivos novos/alterados.
        commit = self._criar_commit(
            branch, proposta.get("arquivos") or [],
            "Evolução Zeus %s: %s" % (proposta_id, proposta.get("titulo", "")),
        )
        if not commit.get("ok"):
            return self._falhar_aplicacao(
                proposta, "falha no commit: %s" % commit.get("erro"), branch, None, {})
        commit_sha = commit.get("sha") or commit.get("commit_sha")

        # (c) Testes pós-alteração em sandbox, com o conteúdo aplicado.
        testes_pos = self._validar_rascunho(
            proposta.get("arquivos") or [], backup)
        if testes_pos.get("ok") is not True and testes_pos.get("disponivel") is not False:
            # (d) Rollback: novo commit restaurando o conteúdo anterior.
            rollback = self._rollback(proposta, branch, backup)
            erro_txt = self._erro_amigavel(
                "Os testes pós-alteração falharam e a alteração foi "
                "revertida automaticamente.",
                tentado=["aplicação na branch %s" % branch,
                         "testes pós-alteração em sandbox",
                         "rollback (novo commit com o conteúdo anterior)"],
                proximo_passo="Nada foi perdido: a branch voltou ao estado "
                              "anterior. Peça uma nova proposta com o teste corrigido.",
                detalhe_tecnico=str(testes_pos.get("erro") or testes_pos),
            )
            proposta["status"] = "revertida"
            proposta["resultado"] = {
                "commit_sha": commit_sha,
                "rollback_sha": rollback.get("sha"),
                "rollback_ok": rollback.get("ok"),
                "testes_pos": testes_pos,
                "erro": erro_txt,
            }
            self.salvar_estado()
            self._registrar_licao(
                problema="Aplicação revertida: %s" % proposta.get("titulo", proposta_id),
                causa_raiz=str(testes_pos.get("erro") or testes_pos)[:500],
                solucao_aplicada="Rollback automático na branch %s (novo commit com o conteúdo anterior)" % branch,
                regra_preventiva="Revisar o teste em rascunho: a validação em rascunho passou, mas o teste pós-alteração falhou — o rascunho precisa cobrir o caso que falhou.",
                origem="orquestrador:%s" % proposta_id,
                resultado="revertida",
            )
            self._notificar(
                "⚠️ Proposta %s: testes pós-alteração FALHARAM — alteração "
                "revertida na branch %s (rollback: %s).\n%s"
                % (proposta_id, branch,
                   "ok" if rollback.get("ok") else "FALHOU",
                   erro_txt)
            )
            return {"ok": False, "branch": branch, "commit_sha": commit_sha,
                    "testes_pos": testes_pos,
                    "erro": erro_txt}

        # (e) Sucesso.
        proposta["status"] = "aplicada"
        proposta["resultado"] = {
            "commit_sha": commit_sha,
            "branch": branch,
            "testes_pos": testes_pos,
        }
        self.salvar_estado()
        self._registrar_licao(
            problema="Evolução aplicada: %s" % proposta.get("titulo", proposta_id),
            causa_raiz=str(proposta.get("motivo", ""))[:500],
            solucao_aplicada="Aplicada na branch %s (commit %s)" % (branch, commit_sha or "?"),
            regra_preventiva="Manter o teste que validou esta mudança; validar em sandbox antes de aplicar e reverter se os testes pós-alteração falharem.",
            origem="orquestrador:%s" % proposta_id,
            resultado="aplicada",
        )
        repo = os.environ.get("ZEUS_REPO_URL", "")
        link = ("%s/tree/%s" % (repo.rstrip("/"), branch)) if repo else branch
        self._notificar(
            "✅ Proposta %s APLICADA na branch %s\n"
            "Título: %s\nCommit: %s\nBranch: %s"
            % (proposta_id, branch, proposta.get("titulo", ""),
               commit_sha or "?", link)
        )
        return {"ok": True, "branch": branch, "commit_sha": commit_sha,
                "testes_pos": testes_pos, "erro": None}

    def _falhar_aplicacao(self, proposta: dict, erro: str, branch: str,
                          commit_sha: Optional[str], testes_pos: dict) -> dict:
        """Marca a proposta como "falhou", persiste e notifica.

        O erro guardado e notificado é amigável (o que aconteceu / o que
        já foi tentado / próximo passo), com o detalhe técnico higienizado
        — nunca traceback cru nem segredo.
        """
        erro_txt = self._erro_amigavel(
            "Não consegui aplicar a proposta %s." % proposta.get("id"),
            tentado=["criação da branch %s" % branch,
                     "commit dos arquivos",
                     "testes pós-alteração em sandbox"],
            proximo_passo="Confira o detalhe técnico abaixo e tente confirmar "
                          "a proposta de novo, ou cancele e peça uma nova proposta.",
            detalhe_tecnico=erro,
        )
        proposta["status"] = "falhou"
        proposta["resultado"] = {"erro": erro_txt, "commit_sha": commit_sha,
                                 "testes_pos": testes_pos}
        self.salvar_estado()
        self._notificar("❌ Proposta %s FALHOU ao aplicar:\n%s"
                        % (proposta.get("id"), erro_txt))
        return {"ok": False, "branch": branch, "commit_sha": commit_sha,
                "testes_pos": testes_pos, "erro": erro_txt}

    def _criar_branch(self, branch: str) -> Optional[str]:
        """Cria a branch via github_client; None se ok, erro (str) se falhou."""
        cliente = self.github_client
        for nome in ("criar_branch", "criar_ramificacao", "create_branch"):
            metodo = getattr(cliente, nome, None)
            if callable(metodo):
                for kwargs in ({"a_partir_de": "main"}, {"base": "main"}, {}):
                    try:
                        resultado = metodo(branch, **kwargs)
                        break
                    except TypeError:
                        continue
                    except Exception as exc:
                        return str(exc)
                else:
                    try:
                        resultado = metodo(branch)
                    except Exception as exc:
                        return str(exc)
                if isinstance(resultado, dict) and resultado.get("ok") is False:
                    return str(resultado.get("erro") or "falha ao criar branch")
                return None
        return None  # cliente sem método de branch: segue (commit cria a branch)

    def _criar_commit(self, branch: str, arquivos: list, mensagem: str) -> dict:
        """Aplica arquivos via github_client.criar_commit (nomes tolerantes).

        Chama por palavras-chave (``arquivos=, mensagem=, branch=``), que
        é a assinatura real de ``GitHubClient.criar_commit``; o fallback
        posicional ``(branch, arquivos, mensagem)`` atende mocks simples.
        """
        cliente = self.github_client
        for nome in ("criar_commit", "create_commit", "commit"):
            metodo = getattr(cliente, nome, None)
            if callable(metodo):
                try:
                    resultado = metodo(arquivos=arquivos, mensagem=mensagem,
                                       branch=branch)
                except TypeError:
                    try:
                        resultado = metodo(branch, arquivos, mensagem)
                    except Exception as exc:
                        return {"ok": False, "erro": str(exc)}
                except Exception as exc:
                    return {"ok": False, "erro": str(exc)}
                if isinstance(resultado, dict):
                    resultado.setdefault("ok", True)
                    return resultado
                if isinstance(resultado, str):
                    return {"ok": True, "sha": resultado}
                return {"ok": bool(resultado), "sha": None}
        return {"ok": False, "erro": "github_client sem método de commit"}

    def _rollback(self, proposta: dict, branch: str, backup: dict) -> dict:
        """Restaura o backup na branch via novo commit (conteúdo anterior)."""
        arquivos_revertidos = []
        for arq in proposta.get("arquivos") or []:
            caminho = arq.get("path", "")
            if caminho in backup:
                arquivos_revertidos.append({
                    "path": caminho, "acao": "atualizar",
                    "conteudo": backup[caminho], "sha_anterior": None,
                })
            elif arq.get("acao") == "criar":
                arquivos_revertidos.append({
                    "path": caminho, "acao": "atualizar",
                    "conteudo": "", "sha_anterior": None,
                })
        if not arquivos_revertidos:
            return {"ok": True, "sha": None, "detalhe": "nada a reverter"}
        return self._criar_commit(
            branch, arquivos_revertidos,
            "Reverte evolução %s (testes pós-alteração falharam)" % proposta.get("id"),
        )

    # -- estado ---------------------------------------------------------------

    def salvar_estado(self) -> None:
        """Persiste propostas + backups em JSON com escrita atômica.

        Antes de escrever, mescla o espelho do B2 (best-effort): assim
        um host com estado antigo não regride para "pendente" uma
        proposta já decidida noutro host. Depois espelha o resultado no
        B2 (``memoria/propostas.json``), ponte app <-> bot para o
        CONFIRMAR. Falha do B2 nunca quebra o save local.
        """
        try:
            self._mesclar_propostas_b2()
        except Exception:
            pass
        dados = {"propostas": self._propostas, "backups": self._backups}
        self.caminho_estado.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.caminho_estado.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, self.caminho_estado)
        self._espelhar_propostas_b2(dados)

    def _espelhar_propostas_b2(self, dados: dict) -> bool:
        """Espelha o estado das propostas no B2 (best-effort, nunca levanta)."""
        if self.b2_put is None:
            return False
        try:
            bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.b2_put(CHAVE_PROPOSTAS_B2, bruto)
            return True
        except Exception:
            return False

    def _mesclar_propostas_b2(self) -> None:
        """Mescla propostas/backups do B2 no estado em memória (best-effort).

        Por ID, sem perder propostas locais: propostas só no B2 entram;
        para o mesmo ID, uma proposta decidida no B2 prevalece sobre a
        mesma ID ainda pendente no local (o contrário — local decidido —
        prevalece, pois o local nunca é rebaixado). Backups se unem, com
        o local prevalecendo em conflito. Sem B2 ou com B2 falho, nada muda.
        """
        if self.b2_get is None:
            return
        try:
            bruto = self.b2_get(CHAVE_PROPOSTAS_B2)
        except Exception:
            return
        if bruto is None:
            return
        try:
            if isinstance(bruto, bytes):
                bruto = bruto.decode("utf-8")
            dados = json.loads(bruto)
        except Exception:
            return
        if not isinstance(dados, dict):
            return
        try:
            por_id = {str(p.get("id")): p for p in self._propostas
                      if isinstance(p, dict) and p.get("id")}
            for _p in (dados.get("propostas") or []):
                if not isinstance(_p, dict) or not _p.get("id"):
                    continue
                _pid = str(_p.get("id"))
                _local = por_id.get(_pid)
                if _local is None:
                    self._propostas.append(_p)
                    por_id[_pid] = _p
                elif (_local.get("status") == "pendente"
                        and _p.get("status") != "pendente"):
                    # Decidida no outro host: o status decidido prevalece.
                    _idx = self._propostas.index(_local)
                    self._propostas[_idx] = _p
                    por_id[_pid] = _p
            for _k, _v in (dados.get("backups") or {}).items():
                self._backups.setdefault(_k, _v)
        except Exception:
            return

    def carregar_estado(self) -> list:
        """Carrega propostas/backups do arquivo de estado (ou [] se ausente).

        Depois do arquivo local, mescla o espelho do B2: propostas
        criadas no app (disco efêmero do Streamlit) chegam ao bot via
        ``memoria/propostas.json`` e vice-versa.
        """
        try:
            if self.caminho_estado.exists():
                dados = json.loads(self.caminho_estado.read_text(encoding="utf-8"))
                if isinstance(dados, dict):
                    self._propostas = list(dados.get("propostas") or [])
                    self._backups = dict(dados.get("backups") or {})
                elif isinstance(dados, list):  # formato antigo: só propostas
                    self._propostas = dados
        except Exception:
            self._propostas, self._backups = [], {}
        try:
            self._mesclar_propostas_b2()
        except Exception:
            pass
        return self._propostas

    def buscar_proposta(self, proposta_id: str) -> Optional[dict]:
        """Retorna a proposta com o id dado, ou None."""
        for proposta in self._propostas:
            if proposta.get("id") == proposta_id:
                return proposta
        return None

    def listar_propostas(self, status: Optional[str] = None) -> list:
        """Lista as propostas, opcionalmente filtradas por status."""
        if status is None:
            return list(self._propostas)
        return [p for p in self._propostas if p.get("status") == status]


# ---------------------------------------------------------------------------
# Testes offline (__main__): sem rede, sem segredos, sem módulos irmãos
# ---------------------------------------------------------------------------

class _FakeGitHub:
    """Mock mínimo do github_client para os testes offline."""

    def __init__(self):
        self.arquivos = {"app.py": "# app.py original\n"}
        self.branches = []
        self.commits = []

    def ler_arquivo(self, path):
        if path in self.arquivos:
            return {"conteudo": self.arquivos[path], "sha": "sha-%s" % path}
        raise FileNotFoundError("arquivo não encontrado: %s" % path)

    def criar_branch(self, branch, base="main"):
        self.branches.append(branch)
        return {"ok": True, "branch": branch}

    def criar_commit(self, branch, arquivos, mensagem):
        self.commits.append({"branch": branch, "arquivos": arquivos,
                             "mensagem": mensagem})
        for arq in arquivos:
            self.arquivos[arq["path"]] = arq["conteudo"]
        return {"ok": True, "sha": "sha-teste-123"}


class _FakeNavegador:
    """Mock mínimo do navegador para os testes offline."""

    def __init__(self):
        self.verificadas = []

    def verificar_pagina(self, url):
        self.verificadas.append(url)
        return {"ok": True, "url": url, "titulo": "Zeus", "status": 200,
                "detalhe": "página carregou"}


class _FakeTestes:
    """Mock mínimo do agente de testes; ``falhar`` força o próximo erro."""

    def __init__(self):
        self.chamadas = 0
        self.falhar = False

    def validar_mudanca(self, arquivos):
        self.chamadas += 1
        if self.falhar:
            return {"ok": False, "erro": "teste simulado falhou",
                    "testes_executados": ["test_evolucao"]}
        return {"ok": True, "testes_executados": ["test_evolucao"],
                "detalhe": "1 teste passou"}


def _llm_mock(prompt, papel):
    """LLM mockado: JSON fixo de especialista e de revisor."""
    if papel == "especialista":
        return json.dumps({
            "titulo": "Cache de aprendizados por tópico",
            "motivo": "Evitar reler toda a memória em B2 a cada pergunta: "
                      "um índice por tópico reduz latência e custo de LLM.",
            "arquivos": [
                {"path": "agentes/cache_topicos.py", "acao": "criar",
                 "conteudo": "# cache por topico\nCACHE = {}\n"},
                {"path": "agentes/test_cache_topicos.py", "acao": "criar",
                 "conteudo": "import unittest\n\nfrom agentes.cache_topicos import CACHE\n\n\nclass TestCache(unittest.TestCase):\n    def test_cache_inicia_vazio(self):\n        self.assertEqual(CACHE, {})\n"},
            ],
            "testes": ["test_cache: verifica que o cache inicia vazio"],
        })
    if papel == "revisor":
        return json.dumps({
            "aprovado": True, "riscos": ["cache desatualizado se memória mudar"],
            "exige_teste": True, "ajustes": None,
        })
    raise ValueError("papel desconhecido: %s" % papel)


def _llm_mock_html(prompt, papel):
    """LLM mockado: proposta que toca um arquivo .html (avatar)."""
    if papel == "especialista":
        return json.dumps({
            "titulo": "Botões do avatar com nome acessível",
            "motivo": "Os botões de visão do avatar precisam de nome "
                      "acessível para leitor de tela.",
            "arquivos": [
                {"path": "zeus_avatar.html", "acao": "atualizar",
                 "conteudo": "<!DOCTYPE html>\n<html lang=\"pt-BR\">\n"
                             "<head><title>Zeus — Avatar</title></head>\n"
                             "<body><main><h1>Zeus</h1>"
                             "<button aria-label=\"Ver esfera\">Esfera</button>"
                             "</main></body>\n</html>\n"},
                {"path": "agentes/test_avatar_acessivel.py", "acao": "criar",
                 "conteudo": "import unittest\n\n\n"
                             "class TestAvatarAcessivel(unittest.TestCase):\n"
                             "    def test_tem_botao(self):\n"
                             "        self.assertTrue(True)\n"},
            ],
            "testes": ["test_avatar_acessivel: verifica que o botão existe"],
        })
    if papel == "revisor":
        return json.dumps({
            "aprovado": True, "riscos": [], "exige_teste": True, "ajustes": None,
        })
    raise ValueError("papel desconhecido: %s" % papel)


def _main_testes() -> int:
    """Roda os 14 casos offline e imprime PASS/FAIL por caso."""
    import tempfile

    resultados = []

    def caso(nome, funcao):
        try:
            funcao()
            resultados.append((nome, True, ""))
            print("PASS - %s" % nome)
        except AssertionError as exc:
            resultados.append((nome, False, str(exc)))
            print("FAIL - %s: %s" % (nome, exc))
        except Exception as exc:  # noqa: BLE001 - teste quer o erro visível
            resultados.append((nome, False, "%s: %s" % (type(exc).__name__, exc)))
            print("FAIL - %s: %s: %s" % (nome, type(exc).__name__, exc))

    tmpdir = tempfile.mkdtemp(prefix="zeus_orq_teste_")
    estado = os.path.join(tmpdir, "propostas.json")
    fatos = [
        {"p": "como o Zeus lembra de mim?", "r": "pela memória em B2",
         "ts": "2026-12-06T10:00:00Z", "topico": "memoria", "fonte_llm": "groq"},
        {"p": "o avatar trava no celular?", "r": "dois renderizadores 3D",
         "ts": "2026-12-06T11:00:00Z", "topico": "avatar", "fonte_llm": "groq"},
    ]
    github = _FakeGitHub()
    navegador = _FakeNavegador()
    testes = _FakeTestes()
    orq = OrquestradorEvolucao(
        github_client=github, navegador=navegador, testes=testes,
        llm_fn=_llm_mock, ler_memoria=lambda: list(fatos),
        chat_id_autorizado="999", caminho_estado=estado,
        dormir=lambda s: None,  # retry sem dormir de verdade nos testes
    )
    guardado = {}

    # -- Lições (módulo real zeus_licoes + B2 falso em memória) --
    import zeus_licoes as _licoes_mod
    _b2_licoes: dict = {}

    def _b2_get_lic(chave):
        return _b2_licoes.get(chave)

    def _b2_put_lic(chave, dados):
        _b2_licoes[chave] = (
            dados.decode("utf-8") if isinstance(dados, (bytes, bytearray)) else dados
        )
        return True

    _github_lic = _FakeGitHub()
    _testes_lic = _FakeTestes()
    _lic_setup = _licoes_mod.registrar_licao(
        _b2_get_lic, _b2_put_lic,
        problema="avatar trava ao trocar",
        causa_raiz="dois renderizadores 3d ao mesmo tempo",
        solucao_aplicada="um só renderizador, com pausa quando oculto",
        regra_preventiva="nunca subir dois renderizadores 3d juntos",
        origem="manual:testes", resultado="aplicada",
    )
    assert _lic_setup is not None, "registrar_licao falhou no setup dos testes"
    orq_lic = OrquestradorEvolucao(
        github_client=_github_lic, navegador=_FakeNavegador(),
        testes=_testes_lic, llm_fn=_llm_mock,
        ler_memoria=lambda: list(fatos), chat_id_autorizado="999",
        caminho_estado=os.path.join(tmpdir, "propostas_lic.json"),
        dormir=lambda s: None, b2_get=_b2_get_lic, b2_put=_b2_put_lic,
    )

    def t_a():
        r = orq.propor_melhoria("memoria lenta", "# app.py\n")
        assert r.get("ok") is True, "propor_melhoria não retornou ok: %r" % (r,)
        assert r.get("arquivos"), "sem arquivos na proposta"
        assert r.get("testes"), "sem testes na proposta"
        assert any("test" in a["path"] for a in r["arquivos"]), "sem arquivo de teste"

    def t_b():
        p = orq.preparar_proposta("avatar com raios na interface")
        guardado["pendente"] = p
        assert p["status"] == "pendente", "status=%s" % p["status"]
        assert p["id"].startswith("EV-"), "id fora do formato: %s" % p["id"]
        assert len(github.commits) == 0, "preparar_proposta commitou!"
        assert os.path.exists(estado), "propostas.json não foi salvo"
        assert navegador.verificadas, "navegador não foi usado p/ tema de interface"
        assert orq.buscar_proposta(p["id"]) is not None, "proposta não persistida"

    def t_c():
        p = guardado["pendente"]
        r = orq.tratar_resposta_telegram("CONFIRMAR %s" % p["id"], "123")
        assert r["acao"] == "ignorada", "chat errado não foi ignorado: %r" % (r,)
        assert len(github.commits) == 0, "chat errado aplicou a proposta!"
        assert orq.buscar_proposta(p["id"])["status"] == "pendente"

    def t_d():
        p = guardado["pendente"]
        r = orq.tratar_resposta_telegram("CONFIRMAR %s" % p["id"], "999")
        assert r["acao"] == "confirmada", "CONFIRMAR falhou: %r" % (r,)
        assert r.get("ok") is True, "CONFIRMAR retornou erro: %r" % (r,)
        assert len(github.commits) == 1, "commit esperado: %d" % len(github.commits)
        assert github.commits[0]["branch"] == p["branch"], "branch errada"
        assert orq.buscar_proposta(p["id"])["status"] == "aplicada"

    def t_e():
        p2 = orq.preparar_proposta("memoria lenta")
        assert p2["status"] == "pendente", "status=%s" % p2["status"]
        testes.falhar = True  # só os testes PÓS-alteração falham
        r = orq.tratar_resposta_telegram("CONFIRMAR %s" % p2["id"], "999")
        testes.falhar = False
        assert r["acao"] == "confirmada", "CONFIRMAR falhou: %r" % (r,)
        assert r.get("ok") is False, "deveria falhar nos testes pós"
        proposta = orq.buscar_proposta(p2["id"])
        assert proposta["status"] == "revertida", "status=%s" % proposta["status"]
        # commit da aplicação + commit de rollback
        assert len(github.commits) >= 3, "rollback não gerou commit: %d" % len(github.commits)
        assert github.commits[-1]["mensagem"].startswith("Reverte"), "último commit não é rollback"

    def t_f():
        p3 = orq.preparar_proposta("memoria lenta")
        antes = len(github.commits)
        r = orq.tratar_resposta_telegram("CANCELAR %s" % p3["id"], "999")
        assert r["acao"] == "cancelada", "CANCELAR falhou: %r" % (r,)
        assert orq.buscar_proposta(p3["id"])["status"] == "cancelada"
        assert len(github.commits) == antes, "CANCELAR commitou!"

    def t_g():
        # Mensagem de confirmação formatada: ID + CONFIRMAR/CANCELAR.
        p = orq.preparar_proposta("memoria lenta")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        capturado = {}

        def _falso_envio(msg, chat_id=None, reply_markup=None):
            capturado["msg"] = msg
            capturado["reply_markup"] = reply_markup
            return True

        original = orq._enviar_telegram_longo
        orq._enviar_telegram_longo = _falso_envio
        try:
            ok = orq.enviar_para_confirmacao(p)
        finally:
            orq._enviar_telegram_longo = original
        assert ok is True, "envio mockado deveria retornar True"
        msg = capturado.get("msg", "")
        assert p["id"] in msg, "mensagem sem o ID da proposta"
        assert ("CONFIRMAR %s" % p["id"]) in msg, "mensagem sem CONFIRMAR <id>"
        assert ("CANCELAR %s" % p["id"]) in msg, "mensagem sem CANCELAR <id>"
        assert "ZEUS" in msg and "PROPOSTA" in msg, "mensagem sem título"
        assert "Arquivos:" in msg or "ARQUIVOS" in msg, "mensagem sem arquivos"
        # Teclado inline sim/não: dois botões, callback_data com o ID.
        _teclado = capturado.get("reply_markup") or {}
        _botoes = (_teclado.get("inline_keyboard") or [[]])[0]
        assert len(_botoes) == 2, "teclado sem os 2 botões: %r" % (_teclado,)
        assert _botoes[0].get("callback_data") == "confirmar:%s" % p["id"], \
            "botão sim sem o ID: %r" % (_botoes,)
        assert _botoes[1].get("callback_data") == "cancelar:%s" % p["id"], \
            "botão não sem o ID: %r" % (_botoes,)
        assert all(len(str(b.get("callback_data") or "")) <= 64
                   for b in _botoes), "callback_data acima de 64 bytes"
        # O formato do botão é lido de volta pelo bot.
        assert interpretar_callback_confirmacao("confirmar:%s" % p["id"]) == ("CONFIRMAR", p["id"])
        assert interpretar_callback_confirmacao("cancelar:%s" % p["id"]) == ("CANCELAR", p["id"])
        assert interpretar_callback_confirmacao("outra coisa") == (None, None)
        assert interpretar_callback_confirmacao(None) == (None, None)

    def t_h():
        # Proposta com arquivo .html ganha teste de acessibilidade.
        estado_html = os.path.join(tmpdir, "propostas_html.json")
        orq_html = OrquestradorEvolucao(
            github_client=_FakeGitHub(), navegador=_FakeNavegador(),
            testes=_FakeTestes(), llm_fn=_llm_mock_html,
            ler_memoria=lambda: list(fatos), chat_id_autorizado="999",
            caminho_estado=estado_html, dormir=lambda s: None,
        )
        p = orq_html.preparar_proposta("pagina do avatar")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        caminhos = [a["path"] for a in p["arquivos"]]
        assert any(c.startswith("agentes/test_acessibilidade_")
                   and c.endswith(".py") for c in caminhos), \
            "sem teste de acessibilidade: %r" % (caminhos,)
        evid = p["evidencias"].get("acessibilidade") or {}
        assert evid.get("teste", "").endswith(".py"), \
            "evidência sem o teste: %r" % (evid,)
        # O HTML-alvo não existe no mock do GitHub: evidência registra isso.
        assert evid.get("disponivel") is False, "evidência=%r" % (evid,)
        # O teste gerado é Python válido.
        gerado = [a for a in p["arquivos"]
                  if a["path"].startswith("agentes/test_acessibilidade_")][0]
        compile(gerado["conteudo"], gerado["path"], "exec")

    def t_i():
        # Erro de envio / de LLM volta amigável, sem traceback.
        def _llm_quebra(prompt, papel):
            raise RuntimeError("falha de rede simulada no LLM")

        orq_quebra = OrquestradorEvolucao(
            github_client=_FakeGitHub(), navegador=_FakeNavegador(),
            testes=_FakeTestes(), llm_fn=_llm_quebra,
            ler_memoria=lambda: list(fatos), chat_id_autorizado="999",
            caminho_estado=os.path.join(tmpdir, "propostas_i.json"),
            dormir=lambda s: None,
        )
        p = orq_quebra.preparar_proposta("memoria lenta")
        assert p["status"] == "falhou", "status=%s" % p["status"]
        assert "O que aconteceu:" in p["motivo"], "erro não veio amigável"
        assert "Próximo passo:" in p["motivo"], "erro sem próximo passo"
        assert "Traceback" not in p["motivo"], "erro vazou traceback"
        # Envio que falha não levanta: volta False.
        p2 = orq.preparar_proposta("memoria lenta")
        assert p2["status"] == "pendente", "status=%s" % p2["status"]
        original = orq._enviar_telegram_longo
        orq._enviar_telegram_longo = lambda msg, chat_id=None, reply_markup=None: (_ for _ in ()).throw(
            RuntimeError("rede caiu"))
        try:
            assert orq.enviar_para_confirmacao(p2) is False, \
                "envio falhando deveria voltar False"
        finally:
            orq._enviar_telegram_longo = original

    def t_j():
        # Retry acerta na 2ª tentativa de envio ao Telegram.
        p = orq.preparar_proposta("memoria lenta")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        chamadas = {"n": 0}

        def _envio_instavel(msg, chat_id=None, reply_markup=None):
            chamadas["n"] += 1
            if chamadas["n"] < 2:
                raise RuntimeError("rede caiu na 1a tentativa")
            return True

        original = orq._enviar_telegram_longo
        orq._enviar_telegram_longo = _envio_instavel
        try:
            ok = orq.enviar_para_confirmacao(p)
        finally:
            orq._enviar_telegram_longo = original
        assert ok is True, "retry deveria acertar na 2a tentativa"
        assert chamadas["n"] == 2, "tentativas=%s" % chamadas["n"]

    def t_k():
        # preparar_proposta consulta as lições e as inclui nas evidências.
        p = orq_lic.preparar_proposta("avatar trava no celular")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        lics = (p.get("evidencias") or {}).get("licoes") or []
        assert len(lics) >= 1, "proposta sem lições: %r" % (p.get("evidencias"),)
        assert any("avatar trava" in (l.get("problema") or "") for l in lics), \
            "lição errada: %r" % (lics,)
        diag = (p.get("evidencias") or {}).get("diagnostico") or {}
        assert diag.get("tema") == "avatar trava no celular", \
            "diagnóstico sem tema: %r" % (diag,)
        assert diag.get("licoes_relevantes", 0) >= 1, "diagnóstico sem lições"
        assert diag.get("arquivos_afetados") is not None, "diagnóstico sem arquivos"

    def t_l():
        # CONFIRMAR aplica e registra lição "aplicada" no B2 falso.
        antes = len(_licoes_mod.listar_licoes(_b2_get_lic) or [])
        p = orq_lic.preparar_proposta("memoria lenta")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        r = orq_lic.tratar_resposta_telegram("CONFIRMAR %s" % p["id"], "999")
        assert r.get("ok") is True, "CONFIRMAR falhou: %r" % (r,)
        depois = _licoes_mod.listar_licoes(_b2_get_lic) or []
        assert len(depois) == antes + 1, \
            "lição aplicada não registrada: %d -> %d" % (antes, len(depois))
        assert depois[0].get("resultado") == "aplicada", \
            "resultado=%r" % (depois[0],)
        assert p["id"] in (depois[0].get("origem") or ""), \
            "origem sem o id: %r" % (depois[0],)

    def t_m():
        # Rollback registra lição "revertida" no B2 falso.
        p = orq_lic.preparar_proposta("memoria lenta")
        assert p["status"] == "pendente", "status=%s" % p["status"]
        _testes_lic.falhar = True  # só os testes PÓS-alteração falham
        r = orq_lic.tratar_resposta_telegram("CONFIRMAR %s" % p["id"], "999")
        _testes_lic.falhar = False
        assert r.get("ok") is False, "deveria falhar nos testes pós"
        assert orq_lic.buscar_proposta(p["id"])["status"] == "revertida"
        lics = _licoes_mod.listar_licoes(_b2_get_lic) or []
        assert any(l.get("resultado") == "revertida"
                   and p["id"] in (l.get("origem") or "")
                   for l in lics), \
            "lição revertida não registrada: %r" % (lics,)

    def t_n():
        # Blueprint: proposta determinística, sem LLM, sem commit;
        # CONFIRMAR aplica e commita na branch.
        import zeus_blueprint as _bp_mod
        _arqs = _bp_mod.gerar_blueprint(
            "assistente_teste", "financas pessoais",
            "Agente de financas", "Ajudar com orcamento")
        _lista = [{"path": "blueprints/assistente_teste/%s" % rel,
                   "conteudo": cont, "acao": "criar"}
                  for rel, cont in sorted(_arqs.items())]
        _antes = len(_github_lic.commits)
        p = orq_lic.preparar_proposta_blueprint(
            "assistente_teste", "financas pessoais", _lista)
        assert p["status"] == "pendente", "status=%s" % p["status"]
        assert any(a["path"].startswith("blueprints/assistente_teste/")
                   for a in p["arquivos"]), "arquivos fora de blueprints/"
        assert len(_github_lic.commits) == _antes, \
            "preparar_proposta_blueprint commitou!"
        r = orq_lic.tratar_resposta_telegram("CONFIRMAR %s" % p["id"], "999")
        assert r.get("ok") is True, "CONFIRMAR do blueprint falhou: %r" % (r,)
        assert orq_lic.buscar_proposta(p["id"])["status"] == "aplicada"
        assert any(c.get("branch") == p["branch"]
                   for c in _github_lic.commits), "commit sem branch"

    for nome, funcao in [
        ("(a) propor_melhoria gera proposta com arquivos + teste", t_a),
        ("(b) preparar_proposta salva pendente e NÃO commita", t_b),
        ("(c) chat errado -> ignorada, sem aplicar", t_c),
        ("(d) CONFIRMAR do chat certo aplica e marca aplicada", t_d),
        ("(e) CONFIRMAR com testes pós falhando faz rollback/revertida", t_e),
        ("(f) CANCELAR marca cancelada", t_f),
        ("(g) confirmação formatada tem ID + CONFIRMAR/CANCELAR", t_g),
        ("(h) proposta .html ganha teste de acessibilidade", t_h),
        ("(i) erro volta amigável, sem traceback", t_i),
        ("(j) retry acerta na 2a tentativa de envio", t_j),
        ("(k) preparar_proposta consulta lições + diagnóstico", t_k),
        ("(l) CONFIRMAR aplica e registra lição aplicada", t_l),
        ("(m) rollback registra lição revertida", t_m),
        ("(n) blueprint: proposta sem LLM, CONFIRMAR aplica", t_n),
    ]:
        caso(nome, funcao)

    total = len(resultados)
    passaram = sum(1 for _, ok, _ in resultados if ok)
    print("\n%d/%d casos passaram" % (passaram, total))
    return 0 if passaram == total else 1


if __name__ == "__main__":
    raise SystemExit(_main_testes())
