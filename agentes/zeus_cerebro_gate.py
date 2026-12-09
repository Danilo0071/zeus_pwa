# -*- coding: utf-8 -*-
"""zeus_cerebro_gate -- aprovacao de codigo core pelo gate existente.

Modulo puro (so stdlib, sem rede, sem importar app/bot/repo). NAO
substitui o gate: REUTILIZA o ``OrquestradorEvolucao`` e o fluxo
CONFIRMAR/CANCELAR do Telegram (base d6ee750):

- ``agentes/orquestrador_evolucao.py``: ``preparar_proposta`` (:1213),
  ``registrar_proposta_externa`` (:1410), ``enviar_para_confirmacao``
  (:1554), ``tratar_resposta_telegram`` (:1621), ``aplicar_proposta``
  (:1673, exige autorizacao one-shot do CONFIRMAR), ``_rollback``
  (:1884), ``formatar_mensagem_confirmacao`` (:334).
- ``bot_telegram_loop.py:6793`` ``_tg_agentes_confirmacao``: o ponto
  onde o CONFIRMAR/CANCELAR chega.
- ``agentes/sandbox_executor.py:110`` ``validar_sintaxe`` (ast.parse).

O que este modulo ADICIONA (os gaps do GAP-ANALYSIS §3):

1. CLASSIFICADOR DE CODIGO CORE: ``eh_codigo_core`` -- app.py,
   bot_telegram_loop.py, bot_telegram.py, modulos centrais da raiz e
   ``agentes/*.py``. Qualquer escrita nesses arquivos passa pelo gate.
2. RESUMO DO DIFF NA MENSAGEM: ``resumo_diff`` -- diff unificado
   (``difflib``, stdlib) quando o conteudo anterior esta disponivel,
   ou resumo (linhas + simbolos novos) quando nao esta. A mensagem
   de confirmacao hoje so lista ``[acao] caminho`` (orquestrador
   :334-385). O patch de integracao anexa ``proposta["resumo_diff"]``
   a ``formatar_mensagem_confirmacao``; sem o patch, o resumo viaja
   na proposta e pode ser lido em ``memoria/propostas.json``.
3. FECHAMENTO DO BYPASS: ``rotear_aprender_habilidade`` -- a funcao
   que o patch chama no lugar do commit direto de
   ``aprender_nova_habilidade`` (app.py:4947-4976), que hoje valida
   com ``ast.parse`` e commita ``zeus_skills.py`` DIRETO na main via
   ``github_manager.salvar_no_github`` (``GITHUB_BRANCH = "main"``),
   sem proposta, sem Telegram, sem CONFIRMAR. Aqui nada e commitado:
   valida, propoe, envia ao Telegram e so aplica apos CONFIRMAR.

Invariante: NENHUMA funcao deste modulo commita, escreve no repo ou
aplica proposta. A aplicacao continua sendo
``tratar_resposta_telegram`` + ``aplicar_proposta`` do orquestrador,
que recusam sem a autorizacao one-shot do CONFIRMAR.
"""

import ast
import difflib
import time
import uuid

__all__ = [
    "ARQUIVOS_CORE_EXATOS",
    "PREFIXOS_CORE",
    "eh_codigo_core",
    "validar_codigo",
    "validar_arquivos",
    "resumo_diff",
    "gerar_id_proposta",
    "propor_mudanca",
    "rotear_aprender_habilidade",
    "aprovacao_status",
]

# ---------------------------------------------------------------------------
# 1. Classificador de codigo core
# ---------------------------------------------------------------------------

ARQUIVOS_CORE_EXATOS = {
    "app.py",
    "bot_telegram_loop.py",
    "bot_telegram.py",
    "github_manager.py",
    "zeus_roteador.py",
    "zeus_acoes.py",
    "zeus_fontes.py",
    "zeus_skills.py",
    "zeus_memoria_treino.py",
    "auto_aprendizado.py",
    "monitor_ao_vivo.py",
}

PREFIXOS_CORE = ("agentes/",)


def eh_codigo_core(caminho):
    """True se o caminho e codigo core (exige o gate).

    - Arquivos exatos da lista (app, bot, roteador, skills...).
    - Qualquer ``.py`` sob ``agentes/`` (modulos centrais), exceto
      testes (``test_*.py`` / ``*_test.py``).
    - Qualquer outro ``.py`` da raiz NAO e core por padrao (ex.:
      paginas/artefatos), mas pode ser forcado pelo chamador.
    """
    if not isinstance(caminho, str):
        return False
    p = caminho.strip().replace("\\", "/").lstrip("./")
    if p in ARQUIVOS_CORE_EXATOS:
        return True
    for prefixo in PREFIXOS_CORE:
        if p.startswith(prefixo) and p.endswith(".py"):
            base = p.rsplit("/", 1)[-1]
            if base.startswith("test_") or base.endswith("_test.py"):
                return False
            return True
    return False


# ---------------------------------------------------------------------------
# Validacao de sintaxe (ast.parse; sandbox_executor quando disponivel)
# ---------------------------------------------------------------------------

def validar_codigo(codigo, linguagem="python"):
    """Valida sintaxe SEM executar. Devolve (ok, erro).

    Tenta ``sandbox_executor.validar_sintaxe`` (o validador que o
    orquestrador ja usa) e cai para ``ast.parse`` quando o modulo
    nao esta disponivel. Python apenas; outra linguagem devolve
    (False, "linguagem nao suportada").
    """
    linguagem = (linguagem or "python").strip().lower()
    codigo = codigo or ""
    if linguagem != "python":
        return False, "linguagem nao suportada: %s" % linguagem
    try:
        from sandbox_executor import validar_sintaxe as _validar
        return _validar(codigo, "python")
    except Exception:
        pass
    try:
        ast.parse(codigo)
    except SyntaxError as exc:
        return False, "SyntaxError linha %s col %s: %s" % (
            exc.lineno, exc.offset, exc.msg)
    except ValueError as exc:
        return False, "ValueError: %s" % exc
    return True, ""


def validar_arquivos(arquivos):
    """Valida a sintaxe dos .py de uma lista de arquivos.

    ``arquivos``: lista de dicts ``{"path", "acao", "conteudo"}``.
    Arquivos nao-Python sao ignorados (sem validacao aqui). Devolve
    ``(ok, erros)`` com ``erros`` = lista de ``"path: erro"``.
    """
    erros = []
    for arq in arquivos or []:
        if not isinstance(arq, dict):
            continue
        caminho = str(arq.get("path") or "")
        if not caminho.endswith(".py"):
            continue
        ok, erro = validar_codigo(arq.get("conteudo") or "")
        if not ok:
            erros.append("%s: %s" % (caminho, erro))
    return (not erros), erros


# ---------------------------------------------------------------------------
# 2. Resumo do diff
# ---------------------------------------------------------------------------

def _simbolos_novos(codigo):
    """Nomes de defs/classes de nivel superior do codigo (via ast)."""
    try:
        arvore = ast.parse(codigo or "")
    except Exception:
        return []
    nomes = []
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef,
                           ast.ClassDef)):
            nomes.append(no.name)
    return nomes


def resumo_diff(arquivos, antes=None, limite_chars=1500):
    """Resumo do diff de uma proposta, para a mensagem do Telegram.

    - Com ``antes`` (dict ``path -> conteudo anterior``): diff
      unificado real via ``difflib`` (contexto 1), cortado por
      arquivo e no total.
    - Sem ``antes``: por arquivo, acao + nº de linhas novas +
      simbolos novos (defs/classes) -- honesto sobre nao haver
      "antes" para comparar.
    - Sempre termina avisando onde esta o diff completo
      (``memoria/propostas.json`` / conteudo da proposta).
    Devolve "" quando nao ha arquivos.
    """
    arquivos = [a for a in (arquivos or []) if isinstance(a, dict)]
    if not arquivos:
        return ""
    antes = antes or {}
    partes = ["DIFF RESUMIDO:"]
    for arq in arquivos:
        caminho = str(arq.get("path") or "?")
        acao = str(arq.get("acao") or "?")
        novo = str(arq.get("conteudo") or "")
        linhas_novas = novo.count("\n") + (1 if novo else 0)
        if caminho in antes:
            velho = str(antes.get(caminho) or "")
            diff = list(difflib.unified_diff(
                velho.splitlines(), novo.splitlines(),
                fromfile="antes/%s" % caminho, tofile="depois/%s" % caminho,
                lineterm="", n=1))
            corpo = "\n".join(diff[:60])
            if len(diff) > 60:
                corpo += "\n... (+%d linhas de diff)" % (len(diff) - 60)
            partes.append("• [%s] %s" % (acao, caminho))
            partes.append(corpo if corpo else "  (sem diferenca)")
        else:
            simbolos = _simbolos_novos(novo)
            partes.append("• [%s] %s (+%d linhas%s)" % (
                acao, caminho, linhas_novas,
                (": " + ", ".join(simbolos[:8])) if simbolos else ""))
    texto = "\n".join(partes)
    if len(texto) > limite_chars:
        texto = texto[:limite_chars].rsplit("\n", 1)[0]
        texto += "\n... (resumo cortado)"
    texto += "\n(Diff completo na proposta, em memoria/propostas.json.)"
    return texto


# ---------------------------------------------------------------------------
# 3. Proposta pelo gate existente
# ---------------------------------------------------------------------------

def gerar_id_proposta(prefixo="cerebro"):
    """ID de proposta (unico, legivel, sem colidir com o orquestrador)."""
    return "%s-%s-%s" % (
        prefixo,
        time.strftime("%Y%m%d-%H%M%S", time.localtime()),
        uuid.uuid4().hex[:6],
    )


def propor_mudanca(orquestrador, titulo, motivo, arquivos, tipo="cerebro/skill",
                   antes=None, enviar=True):
    """Propoe uma mudanca de codigo core pelo gate existente.

    Passos: (1) valida a sintaxe de cada .py -- invalido NAO propoe;
    (2) registra a proposta no orquestrador (``registrar_proposta_
    externa``, que NAO commita e NAO valida -- a validacao e nossa);
    (3) anexa ``resumo_diff`` + ``tipo`` a proposta; (4) envia ao
    Telegram com ``enviar_para_confirmacao`` (o mesmo CONFIRMAR/
    CANCELAR de sempre).

    ``arquivos``: lista de ``{"path", "acao", "conteudo"}`` ou dict
    ``{path: conteudo}`` (acao "criar"). ``antes``: dict opcional
    ``{path: conteudo anterior}`` para o diff unificado.

    Devolve ``{"ok", "proposta_id", "enviada", "proposta", "erro"}``.
    ``ok=False`` = nada foi proposto e nada foi enviado. ``enviada``
    False com ok True = proposta registrada, mas o Telegram nao
    confirmou o envio (o chamador deve avisar e nao aplicar nada).
    """
    if orquestrador is None:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None,
                "erro": "orquestrador indisponivel"}
    if isinstance(arquivos, dict):
        arquivos = [{"path": str(p), "acao": "criar", "conteudo": str(c or "")}
                    for p, c in arquivos.items()]
    arquivos = [a for a in (arquivos or []) if isinstance(a, dict)
                and a.get("path")]
    if not arquivos:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None, "erro": "nenhum arquivo na proposta"}
    ok, erros = validar_arquivos(arquivos)
    if not ok:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None,
                "erro": "sintaxe invalida: %s" % "; ".join(erros)}
    pid = gerar_id_proposta()
    registrar = getattr(orquestrador, "registrar_proposta_externa", None)
    if not callable(registrar):
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None,
                "erro": "orquestrador sem registrar_proposta_externa"}
    conteudos = {str(a["path"]): str(a.get("conteudo") or "")
                 for a in arquivos}
    try:
        res = registrar(pid, titulo, motivo, conteudos,
                        evidencias={"origem": "cerebro", "tipo": tipo})
    except Exception as exc:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None,
                "erro": "registrar_proposta_externa falhou: %s" % exc}
    if not isinstance(res, dict) or not res.get("ok"):
        return {"ok": False, "proposta_id": None, "enviada": False,
                "proposta": None,
                "erro": (res or {}).get("erro") or "registro recusado"}
    proposta = res.get("proposta") or {}
    # Acao real por arquivo (registrar_proposta_externa marca tudo
    # como "criar") + resumo do diff + tipo; persiste de novo.
    acoes = {str(a["path"]): str(a.get("acao") or "criar") for a in arquivos}
    for arq in proposta.get("arquivos") or []:
        if arq.get("path") in acoes:
            arq["acao"] = acoes[arq["path"]]
    proposta["tipo"] = tipo
    proposta["resumo_diff"] = resumo_diff(proposta.get("arquivos") or [],
                                          antes=antes)
    proposta["core"] = any(eh_codigo_core(a.get("path"))
                           for a in arquivos)
    salvar = getattr(orquestrador, "salvar_estado", None)
    if callable(salvar):
        try:
            salvar()
        except Exception:
            pass
    enviada = False
    if enviar:
        enviar_fn = getattr(orquestrador, "enviar_para_confirmacao", None)
        if callable(enviar_fn):
            try:
                enviada = bool(enviar_fn(proposta))
            except Exception:
                enviada = False
    return {"ok": True, "proposta_id": pid, "enviada": enviada,
            "proposta": proposta,
            "erro": None if enviada else
                    "proposta registrada, mas o Telegram nao confirmou o envio"}


# Allowlist de imports espelhada de app.py:4814-4818 (SKILLS_IMPORTS_OK)
# -- uma habilidade gerada so pode importar isso.
_SKILLS_IMPORTS_OK = {
    "math", "re", "json", "datetime", "random", "statistics", "collections",
    "itertools", "functools", "textwrap", "string", "unicodedata", "decimal",
    "fractions", "base64", "hashlib", "typing", "urllib", "requests", "time",
    "html", "uuid", "calendar", "operator", "heapq", "bisect", "copy",
    "dataclasses", "enum",
}
_SKILLS_NOMES_PROIBIDOS = {
    "eval", "exec", "compile", "open", "__import__", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "exit",
    "quit", "memoryview",
}


def _validar_codigo_habilidade(codigo):
    """Espelho da validacao de app.py:4837-4873 (ast + allowlist).

    Espelha as 3 checagens do original, na mesma ordem:
    (1) estrutura de nivel superior -- so imports, funcoes e
    constantes (docstring/constante solta ou atribuicao de constante
    a nome simples), com pelo menos uma funcao (:4842-4851);
    (2) allowlist de imports (inclui a recusa de import relativo)
    + nomes proibidos (:4852-4861);
    (3) banimento de atributo dunder, ex.: ``x.__class__`` (:4862-4863).
    """
    try:
        arvore = ast.parse(codigo or "")
    except SyntaxError as exc:
        return False, "erro de sintaxe na linha %s: %s" % (exc.lineno, exc.msg)
    # (1) Estrutura de nivel superior.
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef,
                           ast.Import, ast.ImportFrom)):
            continue
        if isinstance(no, ast.Expr) and isinstance(
                getattr(no, "value", None), ast.Constant):
            continue
        if (isinstance(no, ast.Assign)
                and all(isinstance(t, ast.Name) for t in no.targets)
                and isinstance(no.value, (ast.Constant, ast.List,
                                          ast.Tuple, ast.Dict, ast.Set))):
            continue
        return False, ("so sao permitidos imports, funcoes e constantes "
                       "no nivel principal")
    if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               for n in arvore.body):
        return False, "nenhuma funcao encontrada no codigo"
    # (2) Allowlist de imports + nomes proibidos; (3) atributo dunder.
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                raiz = alias.name.split(".")[0]
                if raiz not in _SKILLS_IMPORTS_OK:
                    return False, "import proibido: %s" % alias.name
        elif isinstance(no, ast.ImportFrom):
            if no.level:
                return False, ("import relativo proibido: %s"
                               % (no.module or "?"))
            raiz = (no.module or "").split(".")[0]
            if raiz not in _SKILLS_IMPORTS_OK:
                return False, "import proibido: %s" % (no.module or "?")
        elif isinstance(no, ast.Name) and no.id in _SKILLS_NOMES_PROIBIDOS:
            return False, "nome proibido: %s" % no.id
        elif isinstance(no, ast.Attribute) and no.attr.startswith("__"):
            return False, "acesso proibido a: %s" % no.attr
    return True, ""


def rotear_aprender_habilidade(orquestrador, pedido, codigo_novo,
                                conteudo_completo, provedor="",
                                enviar=True):
    """Rota COM GATE para ``aprender_nova_habilidade`` (fecha o bypass).

    ``codigo_novo``: o trecho gerado pela LLM (uma funcao nova).
    ``conteudo_completo``: o ``zeus_skills.py`` inteiro com o trecho
    ja anexado (o que seria commitado). ``provedor``: quem gerou.

    Valida o trecho (sintaxe + allowlist de imports + nomes
    proibidos, espelho de app.py:4837-4873) e valida o arquivo
    completo; propoe a mudanca pelo gate e envia ao Telegram.
    NUNCA commita aqui: o commit so acontece apos CONFIRMAR, via
    ``aplicar_proposta`` do orquestrador.

    Devolve ``{"ok", "proposta_id", "enviada", "mensagem", "erro"}``.
    """
    ok, erro = _validar_codigo_habilidade(codigo_novo)
    if not ok:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "mensagem": None,
                "erro": "codigo gerado recusado na validacao: %s" % erro}
    ok2, erro2 = validar_codigo(conteudo_completo or "")
    if not ok2:
        return {"ok": False, "proposta_id": None, "enviada": False,
                "mensagem": None,
                "erro": "arquivo completo com sintaxe invalida: %s" % erro2}
    titulo = "Zeus: nova habilidade - %s" % (str(pedido or "")[:60])
    motivo = ("Habilidade gerada%s para o pedido: %s. O codigo foi "
              "validado (sintaxe + imports permitidos) e esta proposto "
              "como mudanca em zeus_skills.py. Nada foi commitado."
              % ((" por %s" % provedor) if provedor else "", pedido))
    res = propor_mudanca(
        orquestrador, titulo, motivo,
        [{"path": "zeus_skills.py", "acao": "modificar",
          "conteudo": conteudo_completo}],
        tipo="cerebro/skill",
        antes=None,
        enviar=enviar)
    if not res.get("ok"):
        return {"ok": False, "proposta_id": None, "enviada": False,
                "mensagem": None, "erro": res.get("erro")}
    pid = res.get("proposta_id")
    if res.get("enviada"):
        mensagem = ("🤖 Proposta de habilidade %s pronta e enviada ao seu "
                    "Telegram.\nNo Telegram, toque em ✅ Sim, confirmar ou "
                    "❌ Não, cancelar — ou responda CONFIRMAR %s / "
                    "CANCELAR %s.\nNada foi commitado ainda." % (pid, pid, pid))
    else:
        mensagem = ("⚠️ Proposta %s registrada, mas o Telegram não "
                    "confirmou o envio. Nada foi commitado." % pid)
    return {"ok": True, "proposta_id": pid, "enviada": bool(res.get("enviada")),
            "mensagem": mensagem, "erro": res.get("erro")}


def aprovacao_status(orquestrador, proposta_id):
    """Status atual de uma proposta no orquestrador.

    Devolve "pendente" | "aplicada" | "revertida" | "cancelada" |
    "falhou" | "desconhecida". Leitura apenas; nunca aplica nada.
    """
    if orquestrador is None or not proposta_id:
        return "desconhecida"
    buscar = getattr(orquestrador, "buscar_proposta", None)
    if not callable(buscar):
        return "desconhecida"
    try:
        proposta = buscar(proposta_id)
    except Exception:
        return "desconhecida"
    if not isinstance(proposta, dict):
        return "desconhecida"
    return str(proposta.get("status") or "desconhecida")
