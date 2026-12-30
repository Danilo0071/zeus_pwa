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
   ``candidato_para_telegram`` com os botões ✅ Salvar / ❌ Descartar
   (``teclado_curiosidade``) — o usuário autoriza tocando no botão
   ou com ``SALVAR <id>`` / ``DESCARTAR <id>``.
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

Rate limit (HTTP 429): as chamadas de LLM tentam de novo com
backoff exponencial (respeitando Retry-After, no máximo 3
tentativas por modelo) e, se o 429 persistir na Groq, o
``_chamar_groq`` cai para o fallback openai/gpt-oss-20b, que tem
balde próprio de cota. Se o fallback também limitar, a rotina
degrada com honestidade: o erro fica no resumo e o passo segue
vazio, sem travar o run. Limite diário esgotado não se resolve
com retry — nesse caso o run pode voltar vazio do mesmo jeito.
"""

import json
import os
import random
import re
import sqlite3
import sys
import time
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
        adicionar_pendente_detalhado,
        candidato_para_telegram,
        carregar_pendentes,
        contem_sensivel,
        escolher_temas,
        novo_candidato,
        pendentes_para_resumo,
        teclado_curiosidade,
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
# Fallback quando o principal limita (HTTP 429 persistente): o
# openai/gpt-oss-20b é modelo de produção, NÃO está aposentado (a
# página oficial de deprecações da Groq lista como aposentados o
# llama-3.1-8b-instant e o llama-3.3-70b-versatile, ambos em
# 16/08/2026, e o qwen/qwen3.6-27b em 14/09/2026 — nenhum deles
# pode ser fallback) e é o substituto oficial indicado pela Groq
# para o llama-3.1-8b-instant. Os limites da Groq são POR MODELO
# (free tier, console.groq.com/docs/rate-limits, lido em
# 2026-12-07: 30 req/min, 1.000 req/dia, 8.000 tokens/min e
# 200.000 tokens/dia tanto para o 120b quanto para o 20b), então
# o fallback tem um balde próprio de cota; sendo menor, também
# gasta menos tokens de raciocínio por chamada. Não depende de
# GEMINI_API_KEY (ausente nos secrets do Actions).
GROQ_MODEL_FALLBACK = "openai/gpt-oss-20b"
# Retry em HTTP 429 (Groq e Gemini): no máximo 3 tentativas por
# modelo. Espera com backoff exponencial (base 2 s, dobra a cada
# tentativa, + jitter de até 1 s), respeitando o header
# Retry-After quando ele vem; cada espera é limitada a 30 s e o
# total esperado por modelo a 30 s, para o run caber no timeout
# de 30 min do workflow (.github/workflows/zeus-aprendizado.yml)
# mesmo se várias chamadas limitarem no mesmo dia.
LLM_TENTATIVAS_MAX = 3
LLM_ESPERA_BASE_S = 2.0
LLM_ESPERA_MAX_S = 30.0
LLM_ESPERA_TOTAL_MAX_S = 30.0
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

# R2 (leitura R2-primeiro): sem estes 4 nomes no Actions a rotina cai
# no B2 (cap 100%) em silencio. Checagem separada, so nomes, para o
# resumo provar presenca/ausencia sem virar segredo obrigatorio.
SEGREDOS_R2 = (
    "R2_ACCOUNT_ID",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_BUCKET",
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
    que o backup falhou e aborta sem regravar. Devolve a resposta do
    ``put_object`` (truthy quando o B2 confirmou): ``_gravar_json_b2``
    verifica esse retorno, então NÃO pode devolver None — foi o que
    quebrou a rotina no run #6 (a PR #75 passou a verificar o retorno
    do put, mas este caminho não devolvia nada e todo persistir virava
    "falhou_persistir" mesmo com o PUT confirmado).
    """
    # REGRA B2 (E-07): portão antes de qualquer put. Recusa levanta
    # RuntimeError — consolidar_memoria já trata falha de gravação
    # abortando sem regravar, e o backup versionado depende disso.
    # Sem o módulo, segue o comportamento antigo (fail-open, M6).
    try:
        from zeus_b2_regra import pode_gravar as _regrar
        _corpo_gate = conteudo.encode("utf-8") if isinstance(conteudo, str) else (conteudo or b"")
        _ok, _motivo = _regrar(key, tamanho_bytes=len(_corpo_gate))
        if not _ok:
            raise RuntimeError("Recusado pela REGRA B2: %s (%s)" % (key, _motivo))
    except RuntimeError:
        raise
    except Exception:
        pass
    corpo = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
    return cliente.put_object(
        Bucket=_bucket_b2(), Key=key, Body=corpo, ContentType=content_type
    )


# ---------------------------------------------------------------------------
# R2-PRIMEIRO (29/12, cap de download do B2 em 100%): a rotina de
# aprendizado era a unica rota 100% B2 — baixava o banco inteiro e
# memoria/fatos.json direto do B2 e gravava so no B2 (sem espelho).
# Com o cap estourado, o download falhava (Zeus nao aprendia) e o
# fato gravado so no B2 ficava invisivel p/ bot/app, que leem do R2.
# Agora: leitura R2 primeiro, B2 so fallback (ausente/erro no R2);
# escrita grava B2+R2, e se o B2 falhar (cap) grava so no R2 e marca
# cura. Sem R2 configurado, comportamento identico ao antigo.
# ---------------------------------------------------------------------------
def _r2_baixar_bytes(key):
    """(estado, dados|None) do R2; nunca levanta."""
    try:
        from zeus_r2_espelho import baixar as _r2_baixar
        return _r2_baixar(key, getenv=lambda n: _segredo(n) or "")
    except Exception:
        return "erro", None


def _r2_espelhar(key, corpo, content_type):
    try:
        from zeus_r2_espelho import espelhar_put as _r2_put
        return bool(_r2_put(key, corpo, content_type,
                            getenv=lambda n: _segredo(n) or ""))
    except Exception:
        return False


def _baixar_memoria(cliente, key, destino):
    """Baixa key p/ destino: R2 primeiro, B2 fallback. (ok, detalhe)."""
    estado, dados = _r2_baixar_bytes(key)
    if estado == "ok" and dados is not None:
        try:
            Path(destino).parent.mkdir(parents=True, exist_ok=True)
            Path(destino).write_bytes(dados)
            return True, "baixado do R2 (%d bytes)" % len(dados)
        except Exception as exc:
            return False, "não baixado: %s" % str(exc)[:200]
    if cliente is None:
        return False, "não baixado: R2 %s e sem credenciais B2" % estado
    ok, det = _baixar_b2(cliente, key, destino)
    if not ok and estado != "ok":
        det = "R2 %s; B2: %s" % (estado, det)
    if ok and estado == "ausente":
        # Cura preguiçosa: B2 tinha, R2 não — copia p/ próxima leitura.
        try:
            _r2_espelhar(key, Path(destino).read_bytes(),
                         "application/octet-stream")
        except Exception:
            pass
    return ok, det


def _gravar_memoria(cliente, key, conteudo, content_type):
    """Grava B2+R2. B2 fora (cap): só R2 + fila de cura. Levanta se
    nenhum dos dois aceitar (consolidar_memoria aborta sem regravar)."""
    corpo = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
    erro_b2 = None
    if cliente is not None:
        try:
            resp = _gravar_b2(cliente, key, conteudo, content_type)
            _r2_espelhar(key, corpo, content_type)
            return resp
        except RuntimeError:
            raise  # recusa da REGRA B2 vale nos dois lados
        except Exception as exc:
            erro_b2 = exc
    if _r2_espelhar(key, corpo, content_type):
        try:
            from zeus_r2_espelho import marcar_cura_b2 as _marcar
            _marcar(key)
        except Exception:
            pass
        return {"r2": True, "b2_pendente": True}
    if erro_b2 is not None:
        raise erro_b2
    raise RuntimeError("B2 indisponível: sem credenciais e R2 não gravou")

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


def _espera_apos_429(tentativa, resposta=None, ja_esperado=0.0):
    """Segundos a esperar antes da próxima tentativa após HTTP 429.

    Respeita o header Retry-After quando ele vem (a Groq o envia
    junto com o 429); senão, backoff exponencial a partir de
    LLM_ESPERA_BASE_S (2 s, 4 s, ...) com jitter de até 1 s.
    Cada espera é limitada a LLM_ESPERA_MAX_S e o total esperado
    por modelo a LLM_ESPERA_TOTAL_MAX_S; devolve 0 quando não há
    mais orçamento de espera (o chamador desiste do retry).
    """
    restante = LLM_ESPERA_TOTAL_MAX_S - float(ja_esperado or 0.0)
    if restante <= 0:
        return 0.0
    retry_after = None
    try:
        cabecalhos = getattr(resposta, "headers", None) or {}
        retry_after = float(cabecalhos.get("retry-after", "") or "")
    except (AttributeError, TypeError, ValueError):
        retry_after = None
    if retry_after is not None and retry_after > 0:
        espera = min(retry_after, LLM_ESPERA_MAX_S, restante)
    else:
        espera = min(
            LLM_ESPERA_BASE_S * (2 ** (int(tentativa) - 1)) + random.uniform(0, 1.0),
            LLM_ESPERA_MAX_S,
            restante,
        )
    return max(espera, 0.0)


def _chamar_groq_modelo(modelo, chave, prompt, system=None):
    """Uma chamada Groq num modelo, com retry em 429.

    Devolve (ok, texto, erros, limitou): ``limitou`` é True só
    quando o 429 persistiu após todas as tentativas — é o sinal
    para o chamador tentar o modelo de fallback. Outros erros
    (400, 500, rede, resposta inválida) não têm retry e voltam
    com ``limitou`` False, como antes.
    """
    erros = []
    esperado = 0.0
    for tentativa in range(1, LLM_TENTATIVAS_MAX + 1):
        try:
            resp = requests.post(
                GROQ_URL,
                headers={"Authorization": "Bearer %s" % chave,
                         "Content-Type": "application/json"},
                json={
                    "model": modelo,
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
            return False, "", [erro], False
        if resp.status_code == 200:
            try:
                texto = (resp.json()["choices"][0]["message"].get("content") or "").strip()
            except Exception as exc:
                erro = "resposta Groq inválida: %s" % str(exc)[:120]
                _registrar_erro_llm(erro)
                return False, "", [erro], False
            return True, texto, [], False
        if resp.status_code != 429:
            # O corpo traz o motivo real (ex.: model_decommissioned);
            # sem ele o log só mostra o código e a pane fica invisível.
            erro = "Groq HTTP %s: %s" % (resp.status_code, resp.text[:300].strip())
            _registrar_erro_llm(erro)
            return False, "", [erro], False
        # 429: rate limit. O log do run #3 (2026-12-07) mostrou que
        # uma única tentativa mata a chamada na hora e a rotina
        # inteira volta vazia; daqui em diante há retry + fallback.
        erro = "Groq HTTP 429: %s" % resp.text[:300].strip()
        erros.append(erro)
        if tentativa >= LLM_TENTATIVAS_MAX:
            break
        espera = _espera_apos_429(tentativa, resp, esperado)
        if espera <= 0:
            _registrar_erro_llm(
                "Groq 429 no modelo %s: sem orçamento de espera (%.0fs)"
                % (modelo, LLM_ESPERA_TOTAL_MAX_S))
            break
        _registrar_erro_llm(
            "Groq 429 no modelo %s (tentativa %d/%d): nova tentativa em %.1fs"
            % (modelo, tentativa, LLM_TENTATIVAS_MAX, espera))
        time.sleep(espera)
        esperado += espera
    erro = ("Groq 429 persistiu após %d tentativas no modelo %s"
            % (LLM_TENTATIVAS_MAX, modelo))
    _registrar_erro_llm(erro)
    return False, "", erros + [erro], True


def _chamar_groq(prompt, system=None):
    """Groq (openai/gpt-oss-120b). Devolve (ok, texto, provedor, erros).

    Se o principal limitar (429) mesmo após os retries, tenta de
    novo com o fallback openai/gpt-oss-20b, que tem balde próprio
    de cota na Groq. Sem 429, o comportamento não muda: uma única
    chamada no modelo principal, mesma resposta.
    """
    chave = _segredo("GROQ_API_KEY")
    if not chave:
        _registrar_erro_llm("GROQ_API_KEY ausente")
        return False, "", "groq", ["GROQ_API_KEY ausente"]
    ok, texto, erros, limitou = _chamar_groq_modelo(GROQ_MODEL, chave, prompt, system)
    if ok:
        return True, texto, "groq", []
    if not limitou:
        return False, "", "groq", erros
    _registrar_erro_llm(
        "Groq 429 persistiu no modelo %s; tentando fallback %s"
        % (GROQ_MODEL, GROQ_MODEL_FALLBACK))
    ok, texto, erros_fb, _limitou_fb = _chamar_groq_modelo(
        GROQ_MODEL_FALLBACK, chave, prompt, system)
    if ok:
        return True, texto, "groq", []
    erro = ("Groq 429 também no fallback %s; rotina segue sem esta resposta"
            % GROQ_MODEL_FALLBACK)
    _registrar_erro_llm(erro)
    return False, "", "groq", erros + erros_fb + [erro]


def _chamar_gemini(prompt, system=None):
    """Gemini (gemini-2.5-flash). Devolve (ok, texto, provedor, erros).

    Mesmo retry em 429 da Groq, por simetria (o revisor usa o
    Gemini quando há chave). Sem 429, o comportamento não muda.
    """
    chave = _segredo("GEMINI_API_KEY")
    if not chave:
        _registrar_erro_llm("GEMINI_API_KEY ausente")
        return False, "", "gemini", ["GEMINI_API_KEY ausente"]
    esperado = 0.0
    for tentativa in range(1, LLM_TENTATIVAS_MAX + 1):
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
        if resp.status_code == 200:
            try:
                partes = resp.json()["candidates"][0]["content"]["parts"]
                texto = "".join(p.get("text", "") for p in partes).strip()
            except Exception as exc:
                erro = "resposta Gemini inválida: %s" % str(exc)[:120]
                _registrar_erro_llm(erro)
                return False, "", "gemini", [erro]
            return True, texto, "gemini", []
        if resp.status_code != 429:
            erro = "Gemini HTTP %s: %s" % (resp.status_code, resp.text[:300].strip())
            _registrar_erro_llm(erro)
            return False, "", "gemini", [erro]
        erro = "Gemini HTTP 429: %s" % resp.text[:300].strip()
        if tentativa >= LLM_TENTATIVAS_MAX:
            _registrar_erro_llm(
                "Gemini 429 persistiu após %d tentativas" % LLM_TENTATIVAS_MAX)
            return False, "", "gemini", [erro]
        espera = _espera_apos_429(tentativa, resp, esperado)
        if espera <= 0:
            _registrar_erro_llm(
                "Gemini 429: sem orçamento de espera (%.0fs)"
                % LLM_ESPERA_TOTAL_MAX_S)
            return False, "", "gemini", [erro]
        _registrar_erro_llm(
            "Gemini 429 (tentativa %d/%d): nova tentativa em %.1fs"
            % (tentativa, LLM_TENTATIVAS_MAX, espera))
        time.sleep(espera)
        esperado += espera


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
# Telegram (a sugestão NÃO pede confirmação; os candidatos pedem
# SALVAR/DESCARTAR com botões inline — ver docstring)
# ---------------------------------------------------------------------------
def _enviar_telegram(token, chat_id, texto, reply_markup=None):
    """Envia uma mensagem via Bot API. Devolve (ok, detalhe).

    ``reply_markup`` (opcional) é o teclado inline — ex.: os botões
    Salvar/Descartar do candidato de curiosidade. Sem ele, a mensagem
    sai só com o texto, como antes.
    """
    try:
        corpo = {"chat_id": chat_id, "text": texto}
        if reply_markup is not None:
            corpo["reply_markup"] = reply_markup
        resp = requests.post(
            "https://api.telegram.org/bot%s/sendMessage" % token,
            json=corpo,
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


# ---------------------------------------------------------------------------
# Voz nos envios da rotina (mesma voz do bot vivo: Edge TTS, Antonio
# pt-BR-AntonioNeural, MP3 via sendAudio). O runner do Actions ja instala
# o edge-tts (requirements.txt), mas a importacao e preguicosa: sem ele,
# ou se o TTS falhar, so o texto chega e o run nao quebra. Desliga com
# ZEUS_RESPOSTA_VOZ=0 (mesma variavel do bot vivo). Mensagem longa fala
# o resumo do comeco (ver _voz_resumo_para_fala), igual ao bot vivo.
# ---------------------------------------------------------------------------
_VOZ_EDGE = "pt-BR-AntonioNeural"
_VOZ_MAX_CHARS = 2500
_VOZ_RESUMO_CHARS = 600


def _voz_ativa():
    """Voz ligada, salvo ZEUS_RESPOSTA_VOZ=0/false/nao."""
    return _segredo("ZEUS_RESPOSTA_VOZ").strip().lower() not in ("0", "false", "nao", "não")


def _voz_limpar_para_fala(texto):
    """Limpa markdown/codigo para a fala (mesma ideia do bot vivo)."""
    texto = re.sub(r"```.*?```", " (codigo omitido) ", texto or "", flags=re.S)
    texto = re.sub(r"[*#`_>~|]", "", texto).strip()
    return re.sub(r"\s+", " ", texto).strip()


def _voz_resumo_para_fala(texto):
    """Texto que vai para a voz: tudo, ou o comeco (resumo) se for longo.

    O dado mais importante esta no topo (tema e fato no candidato,
    titulo na sugestao); falar o texto inteiro geraria audios de
    varios minutos. Corta no ultimo fim de frase (ou espaco) dentro
    da janela de _VOZ_RESUMO_CHARS caracteres. Nunca levanta.
    """
    try:
        limpo = _voz_limpar_para_fala(texto)
        if len(limpo) <= _VOZ_MAX_CHARS:
            return limpo
        janela = limpo[:_VOZ_RESUMO_CHARS]
        corte = max(janela.rfind("."), janela.rfind("!"), janela.rfind("?"),
                    janela.rfind("\u2026"))
        if corte < 200:
            corte = janela.rfind(" ")
        if corte >= 200:
            return janela[:corte + 1].strip() if janela[corte] != " " else janela[:corte].strip()
        return janela.strip()
    except Exception:
        return ""


def _voz_dividir_em_frases(texto, max_chars=600):
    """Divide o texto limpo em pedacos de ate max_chars, de preferencia
    no fim de frase. Pedaco nenhum e descartado. Nunca levanta.
    """
    try:
        texto = re.sub(r"\s+", " ", (texto or "")).strip()
        if not texto:
            return []
        frases = [f.strip() for f in re.findall(r"[^.!?…]+(?:[.!?…]+|$)", texto)]
        frases = [f for f in frases if f]
        pedacos, atual = [], ""
        for frase in frases:
            while len(frase) > max_chars:
                if atual:
                    pedacos.append(atual)
                    atual = ""
                pedacos.append(frase[:max_chars])
                frase = frase[max_chars:].lstrip()
            if not frase:
                continue
            if not atual:
                atual = frase
            elif len(atual) + 1 + len(frase) <= max_chars:
                atual += " " + frase
            else:
                pedacos.append(atual)
                atual = frase
        if atual:
            pedacos.append(atual)
        return pedacos
    except Exception:
        return [texto] if texto else []


def _voz_sintetizar(texto):
    """Sintetiza com Edge TTS (voz Antonio). Devolve os bytes MP3 ou
    None quando o TTS nao esta disponivel/falhou. Importacao
    preguicosa: sem edge-tts no runner, devolve None sem levantar.
    Um pedaco que falha nao derruba os outros.
    """
    texto = _voz_limpar_para_fala(texto)
    if not texto:
        return None
    try:
        import asyncio
        import edge_tts
    except Exception:
        return None

    def _sintetizar_pedaco(pedaco, timeout=20):
        async def _synth():
            partes = []
            async for c in edge_tts.Communicate(
                    pedaco, _VOZ_EDGE, rate="+0%", volume="+0%",
                    pitch="+0Hz").stream():
                if c.get("type") == "audio":
                    partes.append(c["data"])
            return b"".join(partes)
        try:
            return asyncio.run(asyncio.wait_for(_synth(), timeout=timeout)) or None
        except Exception:
            return None

    audios = []
    for pedaco in _voz_dividir_em_frases(texto):
        mp3 = _sintetizar_pedaco(pedaco)
        if mp3:
            audios.append(mp3)
    if not audios:
        return None
    return b"".join(audios)


def _enviar_audio_telegram(token, chat_id, mp3_bytes):
    """Envia o MP3 via sendAudio. Devolve True quando o Telegram
    aceitou. Nunca levanta."""
    if not token or not chat_id or not mp3_bytes:
        return False
    try:
        resp = requests.post(
            "https://api.telegram.org/bot%s/sendAudio" % token,
            data={"chat_id": chat_id},
            files={"audio": ("zeus.mp3", mp3_bytes, "audio/mpeg")},
            timeout=(10, 60),
        )
        return resp.status_code == 200 and bool((resp.json() or {}).get("ok"))
    except Exception:
        return False


def _enviar_telegram_com_voz(token, chat_id, texto, reply_markup=None):
    """Texto (sempre) + voz (melhor esforco). Devolve (ok, detalhe)
    DO TEXTO — a mesma semantica de _enviar_telegram — para o resumo
    do run e o status do candidato/sugestao nao mudarem: a voz nunca
    transforma um envio certo em erro, e o teclado inline (ex.:
    Salvar/Descartar) vai junto com o texto, como antes. A voz so e
    tentada quando o texto foi aceito. Nunca levanta.
    """
    ok, detalhe = _enviar_telegram(token, chat_id, texto, reply_markup=reply_markup)
    if not ok or not _voz_ativa():
        return ok, detalhe
    try:
        falado = _voz_resumo_para_fala(texto)
        if not falado:
            return ok, detalhe
        mp3 = _voz_sintetizar(falado)
        if mp3:
            _enviar_audio_telegram(token, chat_id, mp3)
    except Exception:
        pass
    return ok, detalhe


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
    resumo["r2_segredos_ausentes"] = [
        nome for nome in SEGREDOS_R2 if not _segredo(nome)]

    # 2. Sincronizar do B2.
    cliente_b2 = _criar_cliente_b2()
    if cliente_b2 is None:
        # Sem B2 ainda tenta o R2 (leitura R2-primeiro); se o R2
        # tambem nao tiver, _baixar_memoria devolve ok=False.
        ok_db, det_db = _baixar_memoria(None, DB_KEY_B2, db_local)
        ok_mem, det_mem = _baixar_memoria(None, MEMORIA_KEY_B2, memoria_local)
        resumo["b2"] = {
            "disponivel": bool(ok_db or ok_mem),
            "motivo": "sem credenciais B2 (B2_KEY_ID/B2_APP_KEY); "
                      "leitura tentada so pelo R2",
            "banco": {"ok": ok_db, "detalhe": det_db},
            "memoria": {"ok": ok_mem, "detalhe": det_mem},
        }
    else:
        ok_db, det_db = _baixar_memoria(cliente_b2, DB_KEY_B2, db_local)
        ok_mem, det_mem = _baixar_memoria(cliente_b2, MEMORIA_KEY_B2, memoria_local)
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
        return _gravar_memoria(cliente_b2, key, conteudo, content_type)

    def b2_get_bytes(key):
        """b2_get para os módulos injetáveis (perfil/curiosidade).

        Baixa a chave para um arquivo temporário e devolve os bytes;
        None quando o B2 está fora ou a chave não existe.
        """
        import tempfile

        fd, tmp = tempfile.mkstemp(prefix="zeus_b2_")
        os.close(fd)
        try:
            ok, _det = _baixar_memoria(cliente_b2, key, tmp)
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

    def b2_get_bytes_estrito(key):
        """b2_get ESTRITO para o caminho de escrita (read-modify-write).

        O ``b2_get_bytes`` tolerante devolve None em qualquer falha e o
        ``_ler_json_b2`` trata None como [] ("ausente"): se o download
        falhasse dentro de ``adicionar_pendente``, a rotina regravaria
        por cima dos pendentes existentes com só o candidato novo —
        apagando-os (o mesmo fail-open que a PR #75 corrigiu em
        ``registrar_fato`` no bot). Aqui: 404/NoSuchKey levanta
        ``FileNotFoundError`` (arquivo ainda não existe: começar do
        zero é correto); qualquer outra falha levanta ``RuntimeError``
        com o motivo truncado (sem segredos) — e ``adicionar_pendente``
        devolve False sem sobrescrever. Só o passo de curiosidade usa
        este getter; as leituras só-leitura mantêm o tolerante.
        """
        import tempfile

        fd, tmp = tempfile.mkstemp(prefix="zeus_b2_")
        os.close(fd)
        try:
            ok, det = _baixar_memoria(cliente_b2, key, tmp)
            if not ok:
                if "404" in det or "NoSuchKey" in det or "Not Found" in det:
                    raise FileNotFoundError(
                        "Arquivo nao encontrado no cofre B2: %s" % key)
                raise RuntimeError(
                    "falha ao baixar %s no B2: %s" % (key, det[:200]))
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def b2_put_bytes(key, dados):
        """b2_put para os módulos injetáveis (perfil/curiosidade).

        Devolve a resposta do put (truthy): ``_gravar_json_b2`` verifica
        esse retorno — devolver None faria todo persistir parecer falha
        (regressão que o run #6 expôs).
        """
        return gravar_b2(key, dados, "application/json; charset=utf-8")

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
            # O ID vai para o resumo ANTES da tentativa: no run #6 os 3
            # candidatos perdidos não tinham nem ID no log. O motivo é
            # distinguido (leitura/serialização/gravação) e o getter é o
            # estrito: leitura que falha não pode virar lista vazia e
            # apagar os pendentes existentes (fail-open).
            detalhe["id"] = candidato["id"]
            ok_persistir, motivo_persistir = adicionar_pendente_detalhado(
                b2_get_bytes_estrito, b2_put_bytes, candidato)
            if not ok_persistir:
                detalhe["status"] = "falhou_persistir"
                detalhe["motivo"] = ("não consegui gravar %s no B2: %s"
                                     % (CHAVE_PENDENTES, motivo_persistir))
                resumo["curiosidade"]["detalhe"].append(detalhe)
                resumo["erros"].append("curiosidade: %s" % detalhe["motivo"])
                continue
            if not token_tg or not chat_tg:
                detalhe["status"] = "pendente_sem_telegram"
                detalhe["motivo"] = "sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID"
                resumo["curiosidade"]["detalhe"].append(detalhe)
                resumo["erros"].append("curiosidade: candidato %s criado, mas sem Telegram"
                                      % candidato["id"])
                continue
            ok_envio, det_envio = _enviar_telegram_com_voz(
                token_tg, chat_tg, candidato_para_telegram(candidato),
                reply_markup=teclado_curiosidade(candidato["id"]),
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
                ok_envio, det_envio = _enviar_telegram_com_voz(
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
        def __init__(self, status=200, dados=None, text=None, headers=None):
            self.status_code = status
            self._dados = dados if dados is not None else {"ok": True, "result": {"message_id": 1}}
            self.text = text if text is not None else json.dumps(self._dados, ensure_ascii=False)
            self.headers = headers or {}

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
                # Cada candidato vai com os botões inline Salvar/Descartar
                # (mesmo ID do texto); a sugestão (sem ID confirmável)
                # vai só com texto, sem teclado.
                for chamada in chamadas_tg:
                    corpo = chamada["json"]
                    texto = corpo["text"]
                    if "SALVAR AP-" not in texto:
                        self.assertNotIn("reply_markup", corpo)
                        continue
                    teclado = corpo.get("reply_markup")
                    self.assertIsNotNone(teclado, "candidato sem botões")
                    botoes = [b for linha in teclado["inline_keyboard"]
                              for b in linha]
                    dados = [b["callback_data"] for b in botoes]
                    self.assertEqual(len(dados), 2)
                    self.assertTrue(dados[0].startswith("salvar:AP-"))
                    self.assertTrue(dados[1].startswith("descartar:AP-"))
                    self.assertEqual(dados[0][len("salvar:"):],
                                     dados[1][len("descartar:"):])
                    self.assertIn(dados[0][len("salvar:"):], texto)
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

        def test_enviar_telegram_com_e_sem_teclado(self):
            """_enviar_telegram só manda reply_markup quando recebe um."""
            enviados = []

            def _post(url, **kw):
                enviados.append(kw.get("json") or {})
                return _RespostaFalsa()

            with mock.patch.object(requests, "post", side_effect=_post):
                ok, _det = _enviar_telegram("tok", "123", "oi")
                self.assertTrue(ok)
                self.assertNotIn("reply_markup", enviados[-1])
                teclado = {"inline_keyboard": [[
                    {"text": "✅ Salvar", "callback_data": "salvar:AP-1"},
                    {"text": "❌ Descartar", "callback_data": "descartar:AP-1"}]]}
                ok, _det = _enviar_telegram("tok", "123", "oi",
                                            reply_markup=teclado)
                self.assertTrue(ok)
                self.assertEqual(enviados[-1]["reply_markup"], teclado)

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

        # --- Retry em 429 + fallback Groq (run #3, 2026-12-07) ---
        def _resposta_groq_ok(self, texto="resposta ok"):
            return _RespostaFalsa(
                status=200,
                dados={"choices": [{"message": {"content": texto}}]},
                text=json.dumps({"choices": [{"message": {"content": texto}}]}))

        def _resposta_429(self, retry_after=None):
            cabecalhos = {}
            if retry_after is not None:
                cabecalhos["retry-after"] = str(retry_after)
            return _RespostaFalsa(
                status=429,
                dados={"error": {"message": "Rate limit reached"}},
                text='{"error": {"message": "Rate limit reached"}}',
                headers=cabecalhos)

        def test_groq_429_com_retry_after_tenta_de_novo_e_vence(self):
            """(a) 429 com Retry-After: retry no mesmo modelo e sucesso."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GROQ_API_KEY"] = "fake-groq"
            chamadas = []

            def _post(url, **kw):
                chamadas.append(kw["json"]["model"])
                if len(chamadas) == 1:
                    return self._resposta_429(retry_after=1)
                return self._resposta_groq_ok("depois do 429")

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep") as dormir:
                ok, texto, provedor, erros = _chamar_groq("oi")
            self.assertTrue(ok)
            self.assertEqual(texto, "depois do 429")
            self.assertEqual(provedor, "groq")
            self.assertEqual(erros, [])
            # Só o modelo principal foi usado, 2 chamadas no total.
            self.assertEqual(chamadas, [GROQ_MODEL, GROQ_MODEL])
            # Retry-After: 1 foi respeitado (espera exata, sem backoff).
            dormir.assert_called_once_with(1.0)

        def test_groq_429_persistente_cai_para_fallback_e_gera_resposta(self):
            """(b) 429 persistente no principal: fallback gera a resposta."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GROQ_API_KEY"] = "fake-groq"
            chamadas = []

            def _post(url, **kw):
                modelo = kw["json"]["model"]
                chamadas.append(modelo)
                if modelo == GROQ_MODEL:
                    return self._resposta_429()  # sem Retry-After: backoff
                return self._resposta_groq_ok("via fallback")

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep") as dormir, \
                    mock.patch.object(random, "uniform", return_value=0.0):
                ok, texto, provedor, erros = _chamar_groq("oi")
            self.assertTrue(ok)
            self.assertEqual(texto, "via fallback")
            self.assertEqual(provedor, "groq")
            self.assertEqual(erros, [])
            # 3 tentativas no principal, 1 no fallback.
            self.assertEqual(chamadas, [GROQ_MODEL] * 3 + [GROQ_MODEL_FALLBACK])
            # Backoff exponencial sem Retry-After: 2 s, depois 4 s.
            self.assertEqual([c.args[0] for c in dormir.call_args_list], [2.0, 4.0])
            # O log registra a troca para o fallback.
            self.assertIn(GROQ_MODEL_FALLBACK, _ULTIMO_ERRO_LLM)

        def test_groq_sem_429_nao_muda_comportamento(self):
            """(c) Sem 429: uma chamada no principal, mesma resposta."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GROQ_API_KEY"] = "fake-groq"
            chamadas = []

            def _post(url, **kw):
                chamadas.append(kw["json"]["model"])
                return self._resposta_groq_ok("resposta direta")

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep") as dormir:
                ok, texto, provedor, erros = _chamar_groq("oi")
            self.assertTrue(ok)
            self.assertEqual(texto, "resposta direta")
            self.assertEqual(chamadas, [GROQ_MODEL])
            dormir.assert_not_called()

        def test_groq_429_nos_dois_modelos_falha_com_honestidade(self):
            """429 nos dois modelos: falha, mas registra o motivo no log."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GROQ_API_KEY"] = "fake-groq"
            chamadas = []

            def _post(url, **kw):
                chamadas.append(kw["json"]["model"])
                return self._resposta_429()

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep"), \
                    mock.patch.object(random, "uniform", return_value=0.0):
                ok, texto, provedor, erros = _chamar_groq("oi")
            self.assertFalse(ok)
            self.assertEqual(texto, "")
            self.assertEqual(chamadas, [GROQ_MODEL] * 3 + [GROQ_MODEL_FALLBACK] * 3)
            self.assertTrue(any("429" in e for e in erros))
            self.assertIn(GROQ_MODEL_FALLBACK, _ULTIMO_ERRO_LLM)

        def test_gemini_429_tenta_de_novo(self):
            """Gemini também retenta em 429, por simetria."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GEMINI_API_KEY"] = "fake-gemini"
            chamadas = [0]

            def _post(url, **kw):
                chamadas[0] += 1
                if chamadas[0] == 1:
                    return self._resposta_429(retry_after=2)
                return _RespostaFalsa(
                    status=200,
                    dados={"candidates": [{"content": {"parts": [{"text": "revisado"}]}}]})

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep") as dormir:
                ok, texto, provedor, erros = _chamar_gemini("oi")
            self.assertTrue(ok)
            self.assertEqual(texto, "revisado")
            self.assertEqual(chamadas[0], 2)
            dormir.assert_called_once_with(2.0)

        def test_groq_erro_400_nao_tenta_de_novo_nem_fallback(self):
            """400 (ex.: modelo aposentado) não é 429: sem retry, sem fallback."""
            guardados = _sem_segredos()
            self.addCleanup(_restaurar_segredos, guardados)
            os.environ["GROQ_API_KEY"] = "fake-groq"
            chamadas = []

            def _post(url, **kw):
                chamadas.append(kw["json"]["model"])
                return _RespostaFalsa(status=400, text="model_decommissioned")

            with mock.patch.object(requests, "post", side_effect=_post), \
                    mock.patch.object(time, "sleep") as dormir:
                ok, texto, provedor, erros = _chamar_groq("oi")
            self.assertFalse(ok)
            self.assertEqual(chamadas, [GROQ_MODEL])
            dormir.assert_not_called()
            self.assertTrue(any("400" in e for e in erros))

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
