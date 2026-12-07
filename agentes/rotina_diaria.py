"""Zeus — rotina diária de aprendizado autônomo (GitHub Actions).

Roda 1x por dia (07:00 de Brasília, via workflow
``.github/workflows/zeus-aprendizado.yml``) e faz, nesta ordem:

1. checagem dos segredos (só os NOMES dos ausentes, nunca valores);
2. sincronização do B2 (baixa ``banco/zeus_chat.db`` e
   ``memoria/fatos.json`` para arquivos locais);
3. memória: aprende com as conversas recentes
   (``rotina_aprendizado_autonomo``) e consolida os fatos
   (``consolidar_memoria`` — backup versionado no B2 antes de regravar);
4. estudo com curiosidade: escolhe até 3 temas do dia
   (``escolher_temas`` — primeiro os tópicos prioritários do
   usuário: Binance/trading de cripto e Python/análise/estudo;
   depois perfil, lacunas e conversas recentes, com fallback
   para o tema rotativo do dia da semana; temas já pendentes,
   aguardando SALVAR/DESCARTAR, não são reestudados), estuda
   cada um com o ciclo existente (``ciclo_evolucao_llm`` —
   especialista + revisor) e, com o consenso pronto, cria um
   CANDIDATO pendente (``novo_candidato`` + ``adicionar_pendente``
   no B2) e envia ao Telegram a mensagem
   ``candidato_para_telegram`` — o usuário autoriza com
   ``SALVAR <id>`` ou descarta com ``DESCARTAR <id>``.
   O consenso NÃO é salvo direto em ``memoria/fatos.json``: só
   entra na memória depois do SALVAR (o handler é do bot vivo);
5. sugestão de evolução: ``preparar_proposta`` monta um rascunho
   validado em sandbox e, se o status for "pendente", envia ao Telegram
   uma mensagem de SUGESTÃO (sem ID confirmável);
6. resumo JSON impresso no log.

O que esta rotina NUNCA faz sozinha (por decisão de design):
- commit, branch, pull request ou merge no GitHub;
- aplicar uma proposta de evolução no código;
- enviar pedido de confirmação de EVOLUÇÃO DE CÓDIGO ao Telegram
  (o CONFIRMAR/CANCELAR de proposta continua sendo só do bot vivo).

Exceção consciente (não é evolução de código): os candidatos a
conhecimento do passo 4 PEDEM autorização no Telegram
(``SALVAR <id>`` / ``DESCARTAR <id>``). Isso funciona — e a
proposta formal de código não funcionaria — porque o estado dos
pendentes vive no B2 (``memoria/pendentes.json``, compartilhado
entre a rotina e o bot vivo), enquanto a proposta de código vive
no ``propostas.json`` LOCAL, que morre com o runner efêmero.

Os identificadores proibidos aqui são: aplicar_proposta,
enviar_para_confirmacao, criar_commit, criar_branch,
criar_pull_request, enviar_arquivo. Eles aparecem SÓ nesta lista
dentro deste docstring; o teste em ``__main__`` prova que não há
chamadas a eles no resto do arquivo.

Motivo da limitação (sugestão, não proposta formal): o
``preparar_proposta`` salva a proposta em ``propostas.json`` LOCAL
(``agentes/propostas.json``). No GitHub Actions o runner é efêmero e
esse arquivo morre com a VM; quem recebe o CONFIRMAR é o bot vivo
(``bot_telegram_loop.py`` no host), que busca a proposta no
``propostas.json`` DELE. Uma proposta preparada aqui teria um ID que o
bot não encontra ("proposta não encontrada") e o CONFIRMAR falharia.
Por isso a rotina só SUGERE no Telegram e instrui: "para preparar a
proposta formal, peça no app: zeus evoluir <tema>". Para propostas
formais confirmáveis vindas da rotina, falta um follow-up (estado
``propostas.json`` compartilhado via B2 entre app/bot/rotina) — fora
deste escopo porque exigiria mudar o orquestrador e o handler do bot.

NUNCA importa ``app.py``: ele executaria o Streamlit inteiro. Os
módulos ``zeus_memoria_treino`` e ``auto_aprendizado`` tentam importar
o app de forma preguiçosa; antes de importá-los, este runner registra
módulos vazios com os nomes "app" e "app_original" em ``sys.modules``,
então essa tentativa devolve "sem funções" sem executar nada.

Uso no Actions: ``python agentes/rotina_diaria.py`` (a partir da raiz
do repo). Testes offline com mocks: ``python agentes/rotina_diaria.py
--testes``. Saída: exit 0 quando rodou sem crash (passos pulados são
informados no resumo); exit != 0 só em exceção inesperada.
"""

import json
import os
import sqlite3
import sys
import types
from datetime import date, datetime, timezone
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Caminhos e imports dos módulos do Zeus (mesmo padrão do app.py: a pasta
# do app e a pasta agentes/ entram no sys.path antes do import).
# ---------------------------------------------------------------------------
_AGENTES_DIR = Path(__file__).resolve().parent
_RAIZ = _AGENTES_DIR.parent
for _dir in (str(_RAIZ), str(_AGENTES_DIR)):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)

# Trava contra importar app.py (ver docstring): os módulos abaixo tentam
# importar "app"/"app_original" de forma preguiçosa; com estes stubs o
# import devolve um módulo vazio e nenhuma função do app é executada.
for _nome_stub in ("app", "app_original"):
    sys.modules.setdefault(_nome_stub, types.ModuleType(_nome_stub))

from zeus_memoria_treino import consolidar_memoria, rotina_aprendizado_autonomo
from auto_aprendizado import ciclo_evolucao_llm
from orquestrador_evolucao import OrquestradorEvolucao
from agente_github import GitHubClient
from zeus_perfil import carregar_perfil

# Curiosidade com autorização: o módulo pode não existir em
# checkouts antigos; sem ele, o passo de estudo é pulado e a
# rotina segue (o resumo registra o motivo).
try:
    from zeus_curiosidade import (
        CHAVE_PENDENTES,
        MAX_CANDIDATOS_DIA,
        adicionar_pendente,
        candidato_para_telegram,
        carregar_pendentes,
        contem_sensivel,
        escolher_temas,
        novo_candidato,
        pendentes_para_resumo,
    )
    _TEM_CURIOSIDADE = True
except ImportError:  # pragma: no cover - módulo novo, pode faltar
    _TEM_CURIOSIDADE = False

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
REPO = "Danilo0071/zeus_pwa"

B2_BUCKET_PADRAO = "zeus-cofre-danilo"
B2_ENDPOINT_PADRAO = "https://s3.us-east-005.backblazeb2.com"
DB_KEY_B2 = "banco/zeus_chat.db"
MEMORIA_KEY_B2 = "memoria/fatos.json"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Groq aposentou o llama-3.3-70b-versatile em 16/08/2026 (free/dev):
# chamadas com ele devolvem HTTP 400 model_decommissioned. Substituto
# oficial da Groq: openai/gpt-oss-120b (o outro indicado,
# qwen/qwen3.6-27b, também foi aposentado em 14/09/2026 — não usar).
GROQ_MODEL = "openai/gpt-oss-120b"
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
    % GEMINI_MODEL
)

# Segredos lidos do ambiente (só nomes; valores nunca entram no log).
# GITHUB_API_KEY e GITHUB_TOKEN são alternativos entre si; GEMINI_API_KEY
# é opcional (sem ela, o revisor usa a Groq). B2_BUCKET e B2_ENDPOINT
# têm padrão e por isso não entram na lista de ausentes.
SEGREDOS = (
    "B2_KEY_ID",
    "B2_APP_KEY",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
    "GITHUB_API_KEY",
    "GITHUB_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)

#: Temas de estudo, um por dia da semana (segunda = 0 ... domingo = 6),
#: ligados às áreas reais do Zeus.
TEMAS = (
    "Respostas claras e diretas: como o Zeus pode responder de forma "
    "mais curta, clara e útil, sem enrolação",
    "Memória e aprendizado: como o Zeus pode lembrar melhor das "
    "preferências do usuário e aprender com as conversas",
    "Comandos no Telegram: como melhorar os comandos do Zeus no "
    "Telegram (ajuda, resumo, aprender, evoluir)",
    "Resumos e versões simples: como o Zeus pode resumir conversas e "
    "explicar as coisas de forma mais simples",
    "Busca na dark web e segurança: como melhorar a busca na dark web "
    "e proteger o usuário contra golpes e links perigosos",
    "Estabilidade e erros: como o Zeus pode falhar menos e explicar os "
    "erros de forma mais amigável quando algo dá errado",
    "Acessibilidade: como deixar as respostas do Zeus mais legíveis e "
    "fáceis de usar para todos",
)


# ---------------------------------------------------------------------------
# Segredos e B2
# ---------------------------------------------------------------------------
def _segredo(nome):
    """Lê um segredo do ambiente (string vazia quando ausente)."""
    return str(os.environ.get(nome, "") or "").strip()


def _checar_segredos():
    """Nomes dos segredos ausentes (nunca valores).

    O par GITHUB_API_KEY/GITHUB_TOKEN conta como presente quando
    qualquer um dos dois existe; quando os dois faltam, os dois nomes
    entram na lista.
    """
    ausentes = [nome for nome in SEGREDOS if nome not in ("GITHUB_API_KEY", "GITHUB_TOKEN") and not _segredo(nome)]
    if not _segredo("GITHUB_API_KEY") and not _segredo("GITHUB_TOKEN"):
        ausentes.extend(["GITHUB_API_KEY", "GITHUB_TOKEN"])
    return ausentes


def _criar_cliente_b2():
    """Cliente boto3 do B2, ou None sem as credenciais B2.

    Endpoint e bucket vêm do env ou dos padrões do app.py.
    """
    key_id = _segredo("B2_KEY_ID")
    app_key = _segredo("B2_APP_KEY")
    if not key_id or not app_key:
        return None
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=_segredo("B2_ENDPOINT") or B2_ENDPOINT_PADRAO,
        aws_access_key_id=key_id,
        aws_secret_access_key=app_key,
    )


def _bucket_b2():
    return _segredo("B2_BUCKET") or B2_BUCKET_PADRAO


def _baixar_b2(cliente, key, destino):
    """Baixa uma chave do B2 para um arquivo local. Devolve (ok, detalhe)."""
    try:
        Path(destino).parent.mkdir(parents=True, exist_ok=True)
        cliente.download_file(_bucket_b2(), key, str(destino))
        return True, "baixado (%s bytes)" % Path(destino).stat().st_size
    except Exception as exc:  # chave inexistente, rede, credencial, ...
        return False, "não baixado: %s" % str(exc)[:200]


def _gravar_b2(cliente, key, conteudo, content_type):
    """Grava no B2 (callable no formato esperado por consolidar_memoria).

    Levanta exceção quando falha — é assim que consolidar_memoria sabe
    que o backup falhou e aborta sem regravar.
    """
    corpo = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
    cliente.put_object(
        Bucket=_bucket_b2(), Key=key, Body=corpo, ContentType=content_type
    )


# ---------------------------------------------------------------------------
# Memória local (espelho de memoria/fatos.json) e histórico do banco
# ---------------------------------------------------------------------------
def _ler_fatos_local(caminho):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return list(dados or [])
    except (FileNotFoundError, ValueError):
        return []
    except Exception:
        return []


def _salvar_fatos_local(caminho, fatos):
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(list(fatos or []), f, ensure_ascii=False, indent=1)


def _historico_local(db_path, session_id, limite=20):
    """Lê o histórico de uma sessão do zeus_chat.db local (sqlite3)."""
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            linhas = conn.execute(
                "SELECT role, content FROM messages "
                "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limite),
            ).fetchall()
        finally:
            conn.close()
        return [{"role": r[0], "content": r[1]} for r in reversed(linhas)]
    except Exception:
        return []


def _conversas_recentes(db_path, limite=40):
    """Últimas mensagens do zeus_chat.db (todas as sessões), em ordem
    cronológica, no formato {"role", "content"} que ``escolher_temas``
    entende. Sem banco/tabela, devolve [] (a escolha de temas cai
    para o perfil e, sem sinal, para o rotativo)."""
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            linhas = conn.execute(
                "SELECT role, content FROM messages "
                "ORDER BY id DESC LIMIT ?",
                (limite,),
            ).fetchall()
        finally:
            conn.close()
        return [{"role": r[0], "content": r[1]} for r in reversed(linhas)]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# LLM por HTTP direto (mesmo formato do app.py: tupla ok/texto/provedor/erros)
# ---------------------------------------------------------------------------
# Último erro de LLM (só o texto do erro, nunca segredos). A rotina
# engole falhas de LLM por desenho (_llm_texto devolve ""), então sem
# isto a próxima pane de provedor seria invisível no log — como foi a
# do modelo Groq aposentado em 2026-08-16 (run #2: 0 candidatos, 2 s,
# "erro": null). O loop de estudo anexa este erro ao motivo.
_ULTIMO_ERRO_LLM = ""


def _registrar_erro_llm(texto):
    """Guarda o último erro de LLM para o resumo (diagnóstico)."""
    global _ULTIMO_ERRO_LLM
    _ULTIMO_ERRO_LLM = str(texto or "")[:300]


def _chamar_groq(prompt, system=None):
    """Groq (openai/gpt-oss-120b). Devolve (ok, texto, provedor, erros)."""
    chave = _segredo("GROQ_API_KEY")
    if not chave:
        _registrar_erro_llm("GROQ_API_KEY ausente")
        return False, "", "groq", ["GROQ_API_KEY ausente"]
    try:
        resp = requests.post(
            GROQ_URL,
            headers={"Authorization": "Bearer %s" % chave,
                     "Content-Type": "application/json"},
            json={
                "model": GROQ_MODEL,
                "messages": [
                    {"role": "system", "content": system or "Você é o Zeus, um assistente útil."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.4,
                # gpt-oss é modelo de raciocínio: os tokens de raciocínio
                # oculto descontam do mesmo teto (ver app.py); 4096 dá
                # margem para a resposta visível não ser cortada.
                "max_tokens": 4096,
            },
            timeout=90,
        )
    except Exception as exc:
        erro = "rede Groq: %s" % str(exc)[:120]
        _registrar_erro_llm(erro)
        return False, "", "groq", [erro]
    if resp.status_code != 200:
        # O corpo traz o motivo real (ex.: model_decommissioned);
        # sem ele o log só mostra o código e a pane fica invisível.
        erro = "Groq HTTP %s: %s" % (resp.status_code, resp.text[:300].strip())
        _registrar_erro_llm(erro)
        return False, "", "groq", [erro]
    try:
        texto = (resp.json()["choices"][0]["message"].get("content") or "").strip()
    except Exception as exc:
        erro = "resposta Groq inválida: %s" % str(exc)[:120]
        _registrar_erro_llm(erro)
        return False, "", "groq", [erro]
    return True, texto, "groq", []


def _chamar_gemini(prompt, system=None):
    """Gemini (gemini-2.5-flash). Devolve (ok, texto, provedor, erros)."""
    chave = _segredo("GEMINI_API_KEY")
    if not chave:
        _registrar_erro_llm("GEMINI_API_KEY ausente")
        return False, "", "gemini", ["GEMINI_API_KEY ausente"]
    try:
        resp = requests.post(
            GEMINI_URL,
            headers={"Content-Type": "application/json", "x-goog-api-key": chave},
            json={
                "systemInstruction": {"parts": [{"text": system or "Você é o Zeus, um assistente útil."}]},
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 2000},
            },
            timeout=90,
        )
    except Exception as exc:
        erro = "rede Gemini: %s" % str(exc)[:120]
        _registrar_erro_llm(erro)
        return False, "", "gemini", [erro]
    if resp.status_code != 200:
        erro = "Gemini HTTP %s: %s" % (resp.status_code, resp.text[:300].strip())
        _registrar_erro_llm(erro)
        return False, "", "gemini", [erro]
    try:
        partes = resp.json()["candidates"][0]["content"]["parts"]
        texto = "".join(p.get("text", "") for p in partes).strip()
    except Exception as exc:
        erro = "resposta Gemini inválida: %s" % str(exc)[:120]
        _registrar_erro_llm(erro)
        return False, "", "gemini", [erro]
    return True, texto, "gemini", []


def _llm_tupla(prompt, papel):
    """llm_fn(prompt, papel) do orquestrador. Devolve a tupla do app.

    Especialista usa a Groq; revisor usa o Gemini quando há chave,
    senão a Groq. O orquestrador aceita a tupla e extrai o texto.
    """
    if (papel or "") == "revisor" and _segredo("GEMINI_API_KEY"):
        return _chamar_gemini(prompt, system="Você é o revisor técnico do Zeus.")
    return _chamar_groq(prompt, system="Você é o especialista técnico do Zeus.")


def _llm_texto(prompt, system=None):
    """llm_fn(prompt) em texto puro (memória e especialista do estudo)."""
    ok, texto, _prov, _erros = _chamar_groq(prompt, system=system)
    return texto if ok else ""


def _llm_texto_revisor(prompt, system=None):
    """llm_fn(prompt) em texto puro para o revisor do estudo.

    Gemini quando há chave, senão Groq.
    """
    if _segredo("GEMINI_API_KEY"):
        ok, texto, _prov, _erros = _chamar_gemini(prompt, system=system)
        return texto if ok else ""
    return _llm_texto(prompt, system=system)


# ---------------------------------------------------------------------------
# Telegram (só SUGESTÃO — nunca pedido de confirmação; ver docstring)
# ---------------------------------------------------------------------------
def _enviar_telegram(token, chat_id, texto):
    """Envia uma mensagem via Bot API. Devolve (ok, detalhe)."""
    try:
        resp = requests.post(
            "https://api.telegram.org/bot%s/sendMessage" % token,
            json={"chat_id": chat_id, "text": texto},
            timeout=(10, 30),
        )
    except Exception as exc:
        return False, "rede Telegram: %s" % str(exc)[:200]
    if resp.status_code != 200:
        return False, "Telegram HTTP %s" % resp.status_code
    try:
        dados = resp.json()
    except Exception:
        return True, "enviado (resposta sem JSON)"
    if dados.get("ok") is False:
        return False, "Telegram: %s" % str(dados.get("description", ""))[:200]
    return True, "enviado"


def _montar_sugestao(tema, proposta):
    """Texto da mensagem de SUGESTÃO (sem ID, sem pedido de confirmação).

    O ID da proposta nunca aparece: nem direto, nem embutido no nome
    de arquivo (o teste de acessibilidade do rascunho carrega o ID no
    nome, então ele é mascarado aqui).
    """
    pid = str(proposta.get("id") or "")
    arquivos = proposta.get("arquivos") or []
    linhas_arquivos = []
    for a in arquivos:
        if not isinstance(a, dict):
            continue
        caminho = str(a.get("path", "?"))
        if pid:
            caminho = caminho.replace(pid, "…")
        linhas_arquivos.append("- %s (%s)" % (caminho, a.get("acao", "?")))
    linhas_arquivos = linhas_arquivos or ["(nenhum arquivo no rascunho)"]
    testes = (proposta.get("evidencias") or {}).get("testes") or {}
    motivo = str(proposta.get("motivo") or "")[:1500]
    texto = (
        "🤖 Zeus — sugestão de evolução (rascunho, nada aplicado)\n\n"
        "Tema do dia: %s\n\n"
        "%s\n\n"
        "Arquivos do rascunho:\n%s\n\n"
        "Validação em rascunho: %s\n\n"
        "Para preparar a proposta formal, peça no app: "
        "zeus evoluir %s"
        % (
            proposta.get("titulo") or tema,
            motivo,
            "\n".join(linhas_arquivos),
            ("ok" if testes.get("ok") else "indisponível: %s" % str(testes.get("motivo", ""))[:200]),
            tema,
        )
    )
    return texto[:3800]


# ---------------------------------------------------------------------------
# Rotina
# ---------------------------------------------------------------------------
def main(raiz=None, caminho_estado=None):
    """Roda a rotina diária. Devolve 0 (ok) ou 1 (exceção inesperada)."""
    raiz = Path(raiz) if raiz is not None else _RAIZ
    db_local = raiz / "zeus_chat.db"
    memoria_local = raiz / "memoria" / "fatos.json"
    resumo = {
        "rotina": "zeus-aprendizado-autonomo",
        "data": date.today().isoformat(),
        "tema": "",
        "segredos_ausentes": [],
        "b2": {},
        "memoria": {},
        "estudo": {},
        "curiosidade": {},
        "sugestao": {},
        "erros": [],
    }
    try:
        return _executar(raiz, db_local, memoria_local, caminho_estado, resumo)
    except Exception as exc:  # só exceção inesperada derruba a rotina
        resumo["erros"].append("inesperado: %s" % str(exc)[:500])
        print(json.dumps(resumo, ensure_ascii=False, indent=2, default=str))
        return 1


def _executar(raiz, db_local, memoria_local, caminho_estado, resumo):
    # 1. Checagem de segredos (só nomes).
    resumo["segredos_ausentes"] = _checar_segredos()

    # 2. Sincronizar do B2.
    cliente_b2 = _criar_cliente_b2()
    if cliente_b2 is None:
        resumo["b2"] = {
            "disponivel": False,
            "motivo": "sem credenciais B2 (B2_KEY_ID/B2_APP_KEY); "
                      "passos de memória pulados",
        }
    else:
        ok_db, det_db = _baixar_b2(cliente_b2, DB_KEY_B2, db_local)
        ok_mem, det_mem = _baixar_b2(cliente_b2, MEMORIA_KEY_B2, memoria_local)
        resumo["b2"] = {
            "disponivel": True,
            "banco": {"ok": ok_db, "detalhe": det_db},
            "memoria": {"ok": ok_mem, "detalhe": det_mem},
        }

    # Memória em RAM (espelho do arquivo local, atualizado a cada passo).
    fatos = _ler_fatos_local(memoria_local)

    def ler_memoria():
        return list(fatos)

    def ensinar(pergunta, resposta):
        fatos.append({
            "p": str(pergunta or ""),
            "r": str(resposta or ""),
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        })
        _salvar_fatos_local(memoria_local, fatos)

    def salvar_memoria(novos):
        fatos[:] = list(novos or [])
        _salvar_fatos_local(memoria_local, fatos)

    def gravar_b2(key, conteudo, content_type):
        if cliente_b2 is None:
            raise RuntimeError("B2 indisponível: sem credenciais")
        _gravar_b2(cliente_b2, key, conteudo, content_type)

    def b2_get_bytes(key):
        """b2_get para os módulos injetáveis (perfil/curiosidade).

        Baixa a chave para um arquivo temporário e devolve os bytes;
        None quando o B2 está fora ou a chave não existe.
        """
        if cliente_b2 is None:
            return None
        import tempfile

        fd, tmp = tempfile.mkstemp(prefix="zeus_b2_")
        os.close(fd)
        try:
            ok, _det = _baixar_b2(cliente_b2, key, tmp)
            if not ok:
                return None
            with open(tmp, "rb") as f:
                return f.read()
        except Exception:
            return None
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def b2_put_bytes(key, dados):
        """b2_put para os módulos injetáveis (perfil/curiosidade)."""
        gravar_b2(key, dados, "application/json; charset=utf-8")

    def obter_historico(session_id, limite=20):
        return _historico_local(db_local, session_id, limite)

    def enviar_fatos_ao_b2():
        """Envia a lista local atual para memoria/fatos.json no B2."""
        if cliente_b2 is None:
            return {"ok": False, "detalhe": "sem B2; lista ficou só no arquivo local"}
        try:
            gravar_b2(
                MEMORIA_KEY_B2,
                json.dumps(list(fatos), ensure_ascii=False, indent=1),
                "application/json; charset=utf-8",
            )
            return {"ok": True, "detalhe": "memoria/fatos.json atualizado no B2"}
        except Exception as exc:
            return {"ok": False, "detalhe": "falha no envio: %s" % str(exc)[:200]}

    # 3. Memória: aprender com as conversas + consolidar.
    try:
        rotina = rotina_aprendizado_autonomo(
            llm_fn=_llm_texto,
            ler_memoria=ler_memoria,
            ensinar=ensinar,
            obter_historico=obter_historico,
        )
        resumo["memoria"]["rotina"] = {
            "sessoes": rotina.get("sessoes"),
            "novos_fatos": rotina.get("novas"),
            "erro": rotina.get("erro"),
        }
        if rotina.get("erro"):
            resumo["erros"].append("memoria/rotina: %s" % str(rotina["erro"])[:200])
    except Exception as exc:
        resumo["memoria"]["rotina"] = {"erro": str(exc)[:300]}
        resumo["erros"].append("memoria/rotina: %s" % str(exc)[:200])
    try:
        consolidacao = consolidar_memoria(
            ler_memoria=ler_memoria,
            salvar_memoria=salvar_memoria,
            gravar_b2=gravar_b2,
        )
        resumo["memoria"]["consolidacao"] = consolidacao
        if consolidacao.get("erro"):
            resumo["erros"].append("memoria/consolidacao: %s" % str(consolidacao["erro"])[:200])
        else:
            resumo["memoria"]["upload_b2"] = enviar_fatos_ao_b2()
    except Exception as exc:
        resumo["memoria"]["consolidacao"] = {"erro": str(exc)[:300]}
        resumo["erros"].append("memoria/consolidacao: %s" % str(exc)[:200])

    # 4. Estudo com curiosidade: temas escolhidos pelo perfil, pelas
    # lacunas e pelas conversas recentes (fallback: tema rotativo do
    # dia). O consenso de cada tema vira CANDIDATO pendente no B2 e
    # vai ao Telegram para autorização — NUNCA é salvo direto em
    # memoria/fatos.json neste caminho (só entra depois do SALVAR,
    # pelo handler do bot vivo). O ciclo de estudo em si é o mesmo
    # de antes (ciclo_evolucao_llm), só com escrita nula: o consenso
    # é devolvido no retorno, sem persistir.
    # O tema rotativo continua sendo o tema da sugestão de evolução
    # (passo 5), por isso segue guardado em `tema`.
    tema = TEMAS[date.today().weekday()]
    resumo["tema"] = tema
    resumo["curiosidade"] = {"temas": [], "candidatos_criados": 0, "detalhe": []}
    resumo["estudo"] = {"tema": tema, "candidatos": 0, "aprendido": False}
    if not _TEM_CURIOSIDADE:
        resumo["curiosidade"]["status"] = "pulado"
        resumo["curiosidade"]["motivo"] = "módulo zeus_curiosidade não encontrado"
    elif cliente_b2 is None:
        resumo["curiosidade"]["status"] = "pulado"
        resumo["curiosidade"]["motivo"] = (
            "sem B2: o candidato não poderia ser persistido, então "
            "nenhum Telegram com ID seria resolvível pelo bot"
        )
    else:
        token_tg = _segredo("TELEGRAM_BOT_TOKEN")
        chat_tg = _segredo("TELEGRAM_CHAT_ID")
        try:
            perfil = carregar_perfil(
                b2_get=b2_get_bytes,
                caminho_local=str(raiz / "memoria" / "perfil.json"),
            )
        except Exception:
            perfil = {"nome": "Danilo", "preferencias": [], "projetos": [],
                      "objetivos": [], "notas": []}
        conversas = _conversas_recentes(db_local)
        pendentes_atuais = carregar_pendentes(b2_get_bytes)
        hoje = date.today().isoformat()
        criados_hoje = sum(
            1 for p in pendentes_atuais
            if isinstance(p, dict) and str(p.get("data") or "") == hoje
        )
        temas_escolhidos = escolher_temas(
            perfil, conversas, ler_memoria(),
            criados_hoje=criados_hoje, max_n=MAX_CANDIDATOS_DIA,
            temas_rotativos=TEMAS,
            # Temas já pendentes (aguardando SALVAR/DESCARTAR) não
            # são reestudados: a escolha avança para o próximo
            # tópico prioritário da rotação.
            temas_ja_pendentes=[
                str(p.get("tema") or "") for p in pendentes_atuais
                if isinstance(p, dict)
            ],
        )
        resumo["curiosidade"]["temas"] = [
            {"tema": t["tema"], "motivo": t["motivo"]} for t in temas_escolhidos
        ]

        def _salvar_memoria_nula(novos):
            """Escrita nula do ciclo: o consenso não persiste aqui."""

        def _ensinar_nulo(pergunta, resposta):
            """Escrita nula do ciclo: nada vai para fatos.json."""

        for escolha in temas_escolhidos:
            tema_estudo = escolha["tema"]
            motivo_tema = escolha["motivo"]
            detalhe = {"tema": tema_estudo, "motivo": motivo_tema}
            _registrar_erro_llm("")  # o erro anexado abaixo é só deste tema
            try:
                estudo = ciclo_evolucao_llm(
                    tema_estudo,
                    llm_fn_especialista=_llm_texto,
                    llm_fn_revisor=_llm_texto_revisor,
                    llm_fn_extrator=_llm_texto,
                    ler_memoria=ler_memoria,
                    salvar_memoria=_salvar_memoria_nula,
                    ensinar=_ensinar_nulo,
                )
            except Exception as exc:
                detalhe["status"] = "erro"
                detalhe["erro"] = str(exc)[:300]
                resumo["curiosidade"]["detalhe"].append(detalhe)
                resumo["erros"].append("estudo: %s" % str(exc)[:200])
                continue
            consenso = estudo.get("consenso") or {}
            conhecimento = str(consenso.get("conhecimento") or "").strip()
            pergunta_chave = str(consenso.get("pergunta_chave") or tema_estudo).strip()
            if not estudo.get("aprendido") or not conhecimento:
                detalhe["status"] = "sem_consenso"
                motivo_estudo = estudo.get("motivo") or "sem consenso aproveitável"
                if _ULTIMO_ERRO_LLM:
                    motivo_estudo += " (último erro LLM: %s)" % _ULTIMO_ERRO_LLM
                detalhe["motivo"] = motivo_estudo
                resumo["curiosidade"]["detalhe"].append(detalhe)
                continue
            if contem_sensivel(pergunta_chave + " " + conhecimento):
                # Sensível: pula silenciosamente (só conta no resumo).
                detalhe["status"] = "sensivel"
                resumo["curiosidade"]["detalhe"].append(detalhe)
                continue
            candidato = novo_candidato(
                tema_estudo, pergunta_chave, conhecimento,
                str(consenso.get("fonte_llm") or "especialista+revisor"),
                motivo=motivo_tema,
            )
            if not adicionar_pendente(b2_get_bytes, b2_put_bytes, candidato):
                detalhe["status"] = "falhou_persistir"
                detalhe["motivo"] = "não consegui gravar %s no B2" % CHAVE_PENDENTES
                resumo["curiosidade"]["detalhe"].append(detalhe)
                resumo["erros"].append("curiosidade: %s" % detalhe["motivo"])
                continue
            detalhe["id"] = candidato["id"]
            if not token_tg or not chat_tg:
                detalhe["status"] = "pendente_sem_telegram"
                detalhe["motivo"] = "sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID"
                resumo["curiosidade"]["detalhe"].append(detalhe)
                resumo["erros"].append("curiosidade: candidato %s criado, mas sem Telegram"
                                      % candidato["id"])
                continue
            ok_envio, det_envio = _enviar_telegram(
                token_tg, chat_tg, candidato_para_telegram(candidato)
            )
            detalhe["status"] = "enviado" if ok_envio else "falhou_envio"
            detalhe["detalhe"] = det_envio
            if not ok_envio:
                resumo["erros"].append("curiosidade/envio: %s" % det_envio[:200])
            resumo["curiosidade"]["detalhe"].append(detalhe)
        criados = sum(
            1 for d in resumo["curiosidade"]["detalhe"]
            if d.get("status") in ("enviado", "pendente_sem_telegram")
        )
        resumo["curiosidade"]["candidatos_criados"] = criados
        resumo["curiosidade"]["status"] = "ok"
        resumo["estudo"] = {
            "tema": tema,
            "candidatos": criados,
            "aprendido": bool(criados),
        }
        pendentes_finais = carregar_pendentes(b2_get_bytes)
        resumo["curiosidade"]["pendentes"] = len(pendentes_finais)
        resumo["curiosidade"]["pendentes_resumo"] = pendentes_para_resumo(pendentes_finais)

    # 5. Sugestão de evolução (rascunho + Telegram, sem confirmação).
    token_tg = _segredo("TELEGRAM_BOT_TOKEN")
    chat_tg = _segredo("TELEGRAM_CHAT_ID")
    if not token_tg or not chat_tg:
        resumo["sugestao"] = {
            "status": "pulada",
            "motivo": "sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID",
        }
    else:
        try:
            token_gh = _segredo("GITHUB_API_KEY") or _segredo("GITHUB_TOKEN") or None
            orquestrador = OrquestradorEvolucao(
                llm_fn=_llm_tupla,
                ler_memoria=ler_memoria,
                github_client=GitHubClient(repo=REPO, token=token_gh),
                caminho_estado=caminho_estado or "propostas.json",
            )
            proposta = orquestrador.preparar_proposta(tema)
            status = str(proposta.get("status") or "")
            if status == "pendente":
                ok_envio, det_envio = _enviar_telegram(
                    token_tg, chat_tg, _montar_sugestao(tema, proposta)
                )
                resumo["sugestao"] = {
                    "status": "enviada" if ok_envio else "falhou_envio",
                    "titulo": proposta.get("titulo"),
                    "arquivos": [a.get("path") for a in (proposta.get("arquivos") or []) if isinstance(a, dict)],
                    "detalhe": det_envio,
                }
                if not ok_envio:
                    resumo["erros"].append("sugestao/envio: %s" % det_envio[:200])
            else:
                resumo["sugestao"] = {
                    "status": status or "falhou",
                    "titulo": proposta.get("titulo"),
                    "motivo": str(proposta.get("motivo") or "")[:300],
                    "observacao": "proposta com status diferente de pendente: só registrada, sem Telegram",
                }
        except Exception as exc:
            resumo["sugestao"] = {"status": "erro", "erro": str(exc)[:300]}
            resumo["erros"].append("sugestao: %s" % str(exc)[:200])

    # 6. Resumo.
    print(json.dumps(resumo, ensure_ascii=False, indent=2, default=str))
    return 0


# ---------------------------------------------------------------------------
# Testes offline com mocks (python agentes/rotina_diaria.py --testes)
# ---------------------------------------------------------------------------
def _testes():
    """Roda os testes do runner sem B2, LLM, Telegram ou GitHub reais."""
    import ast
    import tempfile
    import unittest
    from unittest import mock

    MODULO = sys.modules[__name__]
    SEGREDOS_TESTE = list(SEGREDOS)

    def _sem_segredos():
        guardados = {}
        for nome in SEGREDOS_TESTE:
            if nome in os.environ:
                guardados[nome] = os.environ.pop(nome)
        return guardados

    def _restaurar_segredos(guardados):
        for nome, valor in guardados.items():
            os.environ[nome] = valor

    class _RespostaFalsa:
        def __init__(self, status=200, dados=None):
            self.status_code = status
            self._dados = dados if dados is not None else {"ok": True, "result": {"message_id": 1}}

        def json(self):
            return self._dados

    class _FakeB2:
        def __init__(self, fatos_iniciais):
            self.fatos_iniciais = fatos_iniciais
            self.puts = []
            # Chaves gravadas via put_object, para download_file
            # devolver o que foi gravado (como o B2 real faz).
            self.arquivos = {}

        def download_file(self, bucket, key, destino):
            if key in self.arquivos:
                Path(destino).parent.mkdir(parents=True, exist_ok=True)
                with open(destino, "wb") as f:
                    f.write(self.arquivos[key])
                return
            if key == MEMORIA_KEY_B2:
                Path(destino).parent.mkdir(parents=True, exist_ok=True)
                with open(destino, "w", encoding="utf-8") as f:
                    json.dump(self.fatos_iniciais, f, ensure_ascii=False)
                return
            raise Exception("NoSuchKey: %s" % key)

        def put_object(self, Bucket, Key, Body, ContentType):
            self.puts.append({"Bucket": Bucket, "Key": Key, "Body": Body})
            self.arquivos[Key] = Body if isinstance(Body, bytes) else Body.encode("utf-8")
            return {"ETag": '"mock"'}

    class _FakeGitHub:
        def __init__(self, *args, **kwargs):
            pass

        def ler_arquivo(self, path, ref="main"):
            return {"ok": True, "conteudo": "# arquivo fake\nprint('ok')\n",
                    "sha": "abc", "erro": None}

    _PROPOSTA_JSON = json.dumps({
        "titulo": "Melhorar a clareza das respostas do Zeus",
        "motivo": "Respostas longas demais cansam o usuário.",
        "arquivos": [{
            "path": "agentes/test_melhoria_exemplo.py",
            "acao": "criar",
            "conteudo": "import unittest\n\n\nclass TestMelhoriaExemplo(unittest.TestCase):\n"
                        "    def test_exemplo(self):\n        self.assertTrue(True)\n",
        }],
        "testes": ["test_exemplo verifica o comportamento"],
    }, ensure_ascii=False)
    _APROVACAO_JSON = json.dumps({
        "aprovado": True, "riscos": [], "exige_teste": True, "ajustes": None,
    }, ensure_ascii=False)
    _CONSENSO_JSON = json.dumps({
        "topico": "respostas claras",
        "pergunta_chave": "Como o Zeus pode responder de forma mais clara?",
        "conhecimento": "Respostas curtas e diretas, com só o essencial, são mais úteis.",
        "fonte_llm": "especialista+revisor",
        "data": "2026-12-06",
    }, ensure_ascii=False)
    _FATOS_JSON = json.dumps([{
        "pergunta": "preferência por respostas curtas",
        "resposta": "o usuário prefere respostas curtas e diretas",
    }], ensure_ascii=False)

    def _mock_groq(prompt, system=None):
        if "ESPECIALISTA em evolução" in prompt:
            return True, _PROPOSTA_JSON, "groq", []
        if "CONSENSO TÉCNICO" in prompt:
            return True, _CONSENSO_JSON, "groq", []
        if "DURÁVEIS" in prompt:
            return True, _FATOS_JSON, "groq", []
        return True, "Texto genérico do especialista.", "groq", []

    def _mock_gemini(prompt, system=None):
        if "REVISOR de segurança" in prompt:
            return True, _APROVACAO_JSON, "gemini", []
        if "CONSENSO TÉCNICO" in prompt:
            return True, _CONSENSO_JSON, "gemini", []
        return True, "Texto genérico do revisor.", "gemini", []

    def _criar_banco(tmpdir):
        db = Path(tmpdir) / "zeus_chat.db"
        conn = sqlite3.connect(str(db))
        conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT)")
        conn.execute("INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                     ("sessao-teste", "user", "Eu prefiro respostas curtas e diretas, lembre-se disso."))
        conn.execute("INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
                     ("sessao-teste", "assistant", "Claro, vou responder de forma curta e direta."))
        conn.commit()
        conn.close()

    class TestRotinaDiaria(unittest.TestCase):
        def test_sem_segredos_e_gracioso(self):
            """Sem nenhum segredo: resumo lista os nomes e exit 0."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            with tempfile.TemporaryDirectory() as tmp:
                cwd = os.getcwd()
                os.chdir(tmp)
                self.addCleanup(os.chdir, cwd)
                with mock.patch.object(requests, "post", side_effect=AssertionError("rede usada")):
                    codigo = main(raiz=tmp, caminho_estado=os.path.join(tmp, "propostas.json"))
                self.assertEqual(codigo, 0)

        def test_sem_segredos_lista_nomes(self):
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            with tempfile.TemporaryDirectory() as tmp:
                cwd = os.getcwd()
                os.chdir(tmp)
                self.addCleanup(os.chdir, cwd)
                with mock.patch.object(requests, "post", side_effect=AssertionError("rede usada")), \
                        mock.patch("builtins.print") as imprimir:
                    codigo = main(raiz=tmp, caminho_estado=os.path.join(tmp, "propostas.json"))
                self.assertEqual(codigo, 0)
                saida = imprimir.call_args[0][0]
                resumo = json.loads(saida)
                for nome in ("B2_KEY_ID", "B2_APP_KEY", "GROQ_API_KEY",
                             "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
                    self.assertIn(nome, resumo["segredos_ausentes"])
                self.assertEqual(resumo["sugestao"]["status"], "pulada")
                self.assertFalse(resumo["b2"].get("disponivel"))

        def test_caminho_feliz_mockado(self):
            """Com mocks: aprende, estuda com curiosidade, sugere e envia ao Telegram."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ.update({
                "B2_KEY_ID": "fake-id", "B2_APP_KEY": "fake-key",
                "GROQ_API_KEY": "fake-groq", "GEMINI_API_KEY": "fake-gemini",
                "GITHUB_TOKEN": "fake-gh",
                "TELEGRAM_BOT_TOKEN": "fake-tg", "TELEGRAM_CHAT_ID": "123",
            })
            self.addCleanup(_sem_segredos)
            with tempfile.TemporaryDirectory() as tmp:
                _criar_banco(tmp)
                cwd = os.getcwd()
                os.chdir(tmp)
                self.addCleanup(os.chdir, cwd)
                fake_b2 = _FakeB2([{"p": "o usuário gosta de café",
                                    "r": "prefere café sem açúcar",
                                    "ts": "2026-12-01"}])
                chamadas_tg = []

                def _post_falso(url, **kw):
                    chamadas_tg.append({"url": url, "json": kw.get("json") or {}})
                    return _RespostaFalsa()

                with mock.patch.object(MODULO, "_criar_cliente_b2", return_value=fake_b2), \
                        mock.patch.object(MODULO, "_chamar_groq", side_effect=_mock_groq), \
                        mock.patch.object(MODULO, "_chamar_gemini", side_effect=_mock_gemini), \
                        mock.patch.object(MODULO, "GitHubClient", _FakeGitHub), \
                        mock.patch.object(requests, "post", side_effect=_post_falso), \
                        mock.patch("builtins.print") as imprimir:
                    codigo = main(raiz=tmp, caminho_estado=os.path.join(tmp, "propostas.json"))
                self.assertEqual(codigo, 0)
                resumo = json.loads(imprimir.call_args[0][0])
                self.assertEqual(resumo["b2"]["banco"]["ok"], False)  # sem db no B2
                self.assertEqual(resumo["b2"]["memoria"]["ok"], True)
                self.assertGreaterEqual(resumo["memoria"]["rotina"].get("novos_fatos") or 0, 1)
                # Curiosidade: 3 temas estudados viraram candidatos
                # pendentes — 2 de trade (âncora Binance + rotação)
                # e 1 de estudo (Python/análise/estudo). Perfil vazio
                # e 1 conversa não chegam a ser usados: a prioridade
                # preenche as 3 vagas do dia.
                self.assertEqual(resumo["curiosidade"]["status"], "ok")
                self.assertEqual(resumo["curiosidade"]["candidatos_criados"], 3)
                self.assertEqual(resumo["curiosidade"]["pendentes"], 3)
                self.assertTrue(resumo["estudo"].get("aprendido"))
                self.assertEqual(
                    [t["motivo"] for t in resumo["curiosidade"]["temas"]],
                    ["prioridade_trade", "prioridade_trade",
                     "prioridade_estudo"])
                self.assertTrue(
                    resumo["curiosidade"]["temas"][0]["tema"].startswith("Binance"),
                    "a âncora Binance é o 1º tema do dia")
                self.assertEqual(resumo["sugestao"]["status"], "enviada")
                # 4 envios ao Telegram: 3 candidatos + sugestão de evolução.
                self.assertEqual(len(chamadas_tg), 4)
                textos_tg = [c["json"]["text"] for c in chamadas_tg]
                for chamada in chamadas_tg:
                    self.assertIn("api.telegram.org", chamada["url"])
                texto_candidato = [t for t in textos_tg if "SALVAR AP-" in t]
                self.assertEqual(len(texto_candidato), 3)
                for texto in texto_candidato:
                    self.assertIn("DESCARTAR AP-", texto)
                texto_sugestao = [t for t in textos_tg if "zeus evoluir" in t]
                self.assertEqual(len(texto_sugestao), 1)
                self.assertNotIn("CONFIRMAR", texto_sugestao[0])
                estado = json.loads(Path(tmp, "propostas.json").read_text(encoding="utf-8"))
                propostas = estado.get("propostas") if isinstance(estado, dict) else estado
                self.assertTrue(propostas)
                for proposta in propostas:
                    self.assertNotIn(str(proposta.get("id", "")), texto_sugestao[0])
                chaves_b2 = [p["Key"] for p in fake_b2.puts]
                self.assertIn(MEMORIA_KEY_B2, chaves_b2)
                self.assertIn("memoria/pendentes.json", chaves_b2)
                # O consenso NÃO foi salvo direto em fatos.json: sem
                # backup do estudo e sem o conhecimento do consenso
                # no arquivo local de fatos.
                self.assertFalse(any(k.startswith("memoria/fatos_backup_") for k in chaves_b2))
                corpo_pendentes = next(
                    p["Body"] for p in fake_b2.puts
                    if p["Key"] == "memoria/pendentes.json"
                )
                if isinstance(corpo_pendentes, bytes):
                    corpo_pendentes = corpo_pendentes.decode("utf-8")
                pendentes = json.loads(corpo_pendentes)
                self.assertEqual(len(pendentes), 3)
                for pendente in pendentes:
                    self.assertTrue(str(pendente.get("id") or "").startswith("AP-"))
                    self.assertEqual(pendente.get("status"), "pendente")
                self.assertEqual(
                    [p.get("motivo") for p in pendentes],
                    ["prioridade_trade", "prioridade_trade",
                     "prioridade_estudo"])
                fatos_local = Path(tmp, "memoria", "fatos.json").read_text(encoding="utf-8")
                self.assertNotIn("com só o essencial, são mais úteis", fatos_local)

        def test_conversas_recentes(self):
            """_conversas_recentes lê todas as sessões, em ordem."""
            with tempfile.TemporaryDirectory() as tmp:
                _criar_banco(tmp)
                conversas = _conversas_recentes(Path(tmp) / "zeus_chat.db")
                self.assertEqual(len(conversas), 2)
                self.assertEqual(conversas[0]["role"], "user")
                self.assertIn("respostas curtas", conversas[0]["content"])
                self.assertEqual(conversas[1]["role"], "assistant")
                # Sem banco, [] sem exceção.
                self.assertEqual(_conversas_recentes(Path(tmp) / "sem_banco.db"), [])

        def test_sem_chamadas_proibidas(self):
            """O runner não chama os métodos proibidos fora do docstring."""
            fonte = Path(__file__).read_text(encoding="utf-8")
            arvore = ast.parse(fonte)
            doc = arvore.body[0]
            resto = "".join(fonte.splitlines(keepends=True)[doc.end_lineno:])
            proibidos = [
                "aplicar_" + "proposta",
                "enviar_" + "para_confirmacao",
                "criar_" + "commit",
                "criar_" + "branch",
                "criar_" + "pull_request",
                "enviar_" + "arquivo",
            ]
            for nome in proibidos:
                self.assertNotIn(nome, resto, "chamada proibida encontrada: %s" % nome)

        def test_temas_sete_dias(self):
            self.assertEqual(len(TEMAS), 7)
            self.assertTrue(all(isinstance(t, str) and len(t) > 20 for t in TEMAS))

        def test_llm_sem_chave_nao_usa_rede(self):
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            with mock.patch.object(requests, "post", side_effect=AssertionError("rede usada")):
                ok, texto, provedor, erros = _chamar_groq("oi")
                self.assertFalse(ok)
                self.assertEqual(texto, "")
                ok, texto, provedor, erros = _chamar_gemini("oi")
                self.assertFalse(ok)

    suite = unittest.TestLoader().loadTestsFromTestCase(TestRotinaDiaria)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    import argparse

    _parser = argparse.ArgumentParser(description="Zeus — rotina diária de aprendizado autônomo.")
    _parser.add_argument("--testes", action="store_true",
                         help="Roda os testes offline com mocks (sem B2/LLM/Telegram/GitHub).")
    _args = _parser.parse_args()
    if _args.testes:
        raise SystemExit(_testes())
    raise SystemExit(main())
