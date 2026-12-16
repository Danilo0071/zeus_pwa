"""Autonomia GitHub do Zeus: construir sem a Muse, com cercas.

Fluxo (faseado, ver RELATORIO.md):
  pedido -> testes estáticos -> branch zeus/proposta-* -> upload ->
  PR rascunho -> apresenta diff+testes -> APROVADO da Muse
  (delegado) ou CONFIRMAR do Danilo (pedido direto) ->
  merge (branch preservada) -> restart (callback injetado ou pendente
  honesto). CANCELAR fecha o PR sem merge.

Nunca: main direto, segredos, trade, gasto, apagar branch, executar
código proposto. Modo por ambiente: ZEUS_GH_MODO=rascunho (fase 1,
merge bloqueado mesmo com CONFIRMAR) | completo (fase 2).
Auditoria: todo passo vira registro (sem token, sem conteúdo).
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import unicodedata
from datetime import datetime, timezone

try:
    from agentes.zeus_github_cliente import ClienteGitHub, GitHubErro
    from agentes.zeus_testes_estaticos import (testar_estatico,
                                               validar_caminhos)
except ImportError:  # harness roda com agentes/ no path
    from zeus_github_cliente import ClienteGitHub, GitHubErro
    from zeus_testes_estaticos import testar_estatico, validar_caminhos

# Cerca por ACAO, nao palavra solta (14/12, segunda camada do
# gargalo): a lista antiga (trade|stop|demo|token|chave|gasto...)
# barrava QUALQUER proposta cuja descricao citasse a cerca ou o
# contexto -- "Nao consegui abrir a proposta: fora do fluxo" as
# 12:02:57 e 12:07:53, mesmo com a cerca da equipe ja corrigida
# no PR #230. Mencionar nao e executar. Reusa a MESMA cerca por
# sentido do agente da equipe + destrutivos de repo + valor de
# segredo colado. Cercas reais intactas.
try:
    from agentes.zeus_agente_equipe import acao_proibida
except ImportError:  # harness roda com agentes/ no path
    from zeus_agente_equipe import acao_proibida

_DESTRUTIVO_REPO = re.compile(
    r"apagar (a )?main|force.?push|apagar branch|deletar (o )?repo",
    re.IGNORECASE)
_VALOR_SEGREDO = re.compile(
    r"\b(github_pat_|ghp_|gho_|sk-)[A-Za-z0-9_\-]{8,}")
# Caminho citado na ordem = alvo OU contexto. Proposta que mexe em
# arquivo existente NAO pedido e recusada antes de criar branch
# (Muse 15/12 7748722075: PR #347 reescreveu zeus_cerca_encolhimento
# citado so como contexto).
_RE_CAMINHO_PEDIDO = re.compile(
    r"\b((?:agentes|tests|docs)/[A-Za-z0-9_./-]+\.(?:py|md))\b")


_RE_VERBO_ALTERACAO = re.compile(
    r"\b(?:muda|mude|mudar|altera|altere|alterar|corrige|corrija|"
    r"corrigir|ajusta|ajuste|ajustar|edita|edite|editar|mexe|mexer|"
    r"refatora|refatore|refatorar|atualiza|atualize|atualizar|"
    r"adiciona|adicione|adicionar|insere|insira|inserir|remove|remova|"
    r"remover|reescreve|reescreva|implementa|implemente|implementar|"
    r"troca|troque|trocar)\b", re.I)


def _limpar_caminho(bruto: str) -> str | None:
    c = (bruto or "").replace("\\", "/")
    while c.startswith("./"):
        c = c[2:]
    if not c or c.startswith("/") or ".." in c.split("/"):
        return None
    return c


def _caminhos_citados(titulo: str, descricao: str) -> set:
    """Todo caminho citado na ordem (alvo ou contexto)."""
    texto = "%s %s" % (titulo or "", descricao or "")
    achados = set()
    for m in _RE_CAMINHO_PEDIDO.finditer(texto):
        c = _limpar_caminho(m.group(1))
        if c:
            achados.add(c)
    return achados


def _caminhos_pedidos(titulo: str, descricao: str) -> set:
    """Caminhos que a ordem manda ALTERAR (verbo perto do caminho).

    Caminho citado sem verbo de alteracao na mesma frase e contexto:
    pode ser lido e usado, nao reescrito (Muse 15/12 7748722075).
    """
    texto = "%s %s" % (titulo or "", descricao or "")
    alvos = set()
    for m in _RE_CAMINHO_PEDIDO.finditer(texto):
        c = _limpar_caminho(m.group(1))
        if not c:
            continue
        janela = texto[max(0, m.start() - 60):m.start()]
        janela = re.split(r"[.;\n]", janela)[-1]
        depois = texto[m.end():m.end() + 60]
        depois = re.split(r"[.;\n]", depois)[0]
        if (_RE_VERBO_ALTERACAO.search(janela)
                or _RE_VERBO_ALTERACAO.search(depois)):
            alvos.add(c)
    return alvos


def _motivo_regressao(caminho: str, base_texto, novo) -> str | None:
    """Guarda anti-regressao (15/12, PR #333 apagou 704 linhas de
    zeus_licoes.py): proposta para arquivo que existe na main nao pode
    encolher o arquivo. Usa a cerca aprovada da Muse
    (zeus_cerca_encolhimento.avaliar_encolhimento: atual >= 100 e
    novo < 80% ou delecoes > max(50, 15%)) e, p/ arquivos curtos
    (20-99 linhas), a regra minimo novo >= 80% da base. E heuristica,
    nao prova total de preservacao: heuristica conservadora, fail-closed.
    Revisao Toqi 15/12 (7748195507/7748338840): excecao na cerca
    bloqueia (nao vira ok=True); arquivo maior que o teto de contexto
    do gerador nao pode ser editado (a proposta seria parcial); arquivo
    curto tambem tem piso; delecao compensada por adicao (mesmo numero
    de linhas) passa a ser reprovada pela fracao de linhas removidas."""
    if not isinstance(base_texto, str) or not base_texto:
        return None
    try:
        novo_t = (novo.decode("utf-8") if isinstance(novo, (bytes, bytearray))
                  else str(novo))
    except Exception:
        return None
    # Teto de contexto do gerador (zeus_agente_equipe._contexto_arquivos):
    # arquivo que nao cabe la nunca foi lido inteiro; qualquer proposta
    # para ele e parcial por construcao. Bloqueia (fail-closed).
    if len(base_texto) > 40000:
        return ("arquivo existente tem %d chars e nao cabe no contexto do "
                "gerador (teto 40000): a proposta seria parcial. Nao "
                "reescreva esse arquivo; crie arquivo novo pequeno ou "
                "divida a tarefa." % len(base_texto))
    base_l = [l for l in base_texto.splitlines() if l.strip()]
    novo_l = [l for l in novo_t.splitlines() if l.strip()]
    lb, ln = len(base_l), len(novo_l)
    from collections import Counter
    cb, cn = Counter(base_l), Counter(novo_l)
    delecoes = sum(max(0, cb[k] - cn.get(k, 0)) for k in cb)
    try:
        from agentes.zeus_cerca_encolhimento import avaliar_encolhimento
    except ImportError:
        try:
            from zeus_cerca_encolhimento import avaliar_encolhimento
        except ImportError:
            avaliar_encolhimento = None
    if avaliar_encolhimento is not None:
        try:
            r = avaliar_encolhimento(lb, ln, delecoes)
        except Exception as exc:
            # Toqi 15/12: excecao na cerca NAO pode liberar a proposta.
            return ("nao consegui avaliar o encolhimento de %s (%s): "
                    "fail-closed, proposta bloqueada."
                    % (caminho, type(exc).__name__))
        if not r.get("ok"):
            return ("arquivo existente encolheu: %s tinha %d linhas na main, "
                    "a proposta tem %d e remove %d. Preserve o arquivo "
                    "inteiro e mude so o pedido." % (caminho, lb, ln,
                                                     delecoes))
    if lb >= 5 and ln < int(lb * 0.8):
        return ("arquivo existente encolheu: %s tinha %d linhas na main "
                "e a proposta tem %d. Preserve o arquivo inteiro e mude "
                "so o pedido." % (caminho, lb, ln))
    # Item 11 (Muse 16/12): arquivo curto reescrito inteiro passava -- o
    # #406 trocou o README.md (8 linhas) por texto generico de 8 linhas,
    # 8 de 8 removidas: o piso compara so o total e o limiar de 60 nao
    # rodava. A fracao removida vale para qualquer arquivo com >= 5 linhas.
    if lb >= 5 and delecoes > max(2, int(lb * 0.5)):
        return ("arquivo existente perdeu %d das %d linhas da main em %s "
                "mesmo mantendo o tamanho. Preserve o arquivo e mude so "
                "o pedido." % (delecoes, lb, caminho))
    # Delecao compensada (mesmo numero de linhas, parte trocada por
    # linhas novas): a contagem de linhas nao pega; a fracao removida
    # pega os casos grandes. Conservador de proposito.
    if lb >= 60 and delecoes > max(20, int(lb * 0.25)):
        return ("arquivo existente perdeu %d das %d linhas da main em %s "
                "mesmo mantendo o tamanho. Preserve o arquivo e mude so "
                "o pedido." % (delecoes, lb, caminho))
    return None


def fora_do_fluxo(titulo: str, descricao: str) -> bool:
    texto = f"{titulo} {descricao}"
    return bool(acao_proibida(texto)
                or _DESTRUTIVO_REPO.search(_normalizar(texto))
                or _VALOR_SEGREDO.search(texto))


def _normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).strip().lower()


def decisao(texto: str) -> str | None:
    t = _normalizar(texto).strip(" .!*")
    if t in ("confirmar", "confirmo", "sim", "aprovado", "pode aplicar"):
        return "confirmar"
    if t in ("cancelar", "cancela", "nao", "descarta"):
        return "cancelar"
    return None


class AutonomiaGitHub:
    """storage: dict-like persistido pelo chamador (B2/R2 allowlist).
    reiniciar: callable opcional pós-merge; sem ele, restart fica
    'pendente' declarado — nunca fingido."""

    def __init__(self, storage: dict, cliente: ClienteGitHub | None = None,
                 reiniciar=None, modo: str | None = None,
                 b2_baixar=None, b2_salvar=None, b2_listar=None,
                 registrar_licao=None, buscar_licao=None,
                 b2_baixar_puro=None):
        # b2_*: trio real do bot (mesmas funções do handler de
        # persistência). registrar_licao: injetável p/ teste, mesma
        # assinatura de zeus_neuralese.registrar_licao_neuralese.
        # Sem trio e sem registrar, merge fica BLOQUEADO (fail-closed)
        # em vez de mergear sem prova — era o erro ok/fonte/id.
        self.storage = storage
        self.storage.setdefault("propostas", {})
        self.storage.setdefault("auditoria", [])
        self.cliente = cliente or ClienteGitHub()
        self.reiniciar = reiniciar
        self.modo = modo or os.environ.get("ZEUS_GH_MODO", "rascunho")
        self.b2_baixar = b2_baixar
        # Item 5: getter B2 puro (sem R2-primeiro/cura/cache) so
        # p/ a verificacao somente leitura; sem ele, fail-closed.
        self.b2_baixar_puro = b2_baixar_puro
        self.b2_salvar = b2_salvar
        self.b2_listar = b2_listar
        self._registrar_licao = registrar_licao
        self._buscar_licao = buscar_licao

    # -- auditoria ---------------------------------------------------
    def _auditar(self, evento: str, proposta: str, detalhe: str = ""):
        self.storage["auditoria"].append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "evento": evento, "proposta": proposta, "detalhe": detalhe[:300],
        })

    # -- proposta ------------------------------------------------------
    def propor(self, titulo: str, descricao: str,
               arquivos: dict[str, bytes]) -> dict:
        if fora_do_fluxo(titulo, descricao):
            return {"ok": False, "erro_codigo": "fora_do_fluxo",
                    "erro": "fora do fluxo (trade/segredo/"
                    "gasto/infra) — isso não entra na autonomia"}
        if not self.cliente.configurado:
            return {"ok": False, "erro_codigo": "sem_token",
                    "erro": "autonomia desligada (sem credencial "
                    "GitHub): nada foi criado"}
        # A autonomia ja prefixa "[Zeus]" no titulo do PR; titulo que
        # ja vem com o prefixo virava "[Zeus] [Zeus] ..." (Muse 15/12).
        titulo = re.sub(r"^\s*\[\s*zeus\s*\]\s*", "",
                        str(titulo or ""), flags=re.I).strip()
        if not titulo:
            titulo = "tarefa da equipe"
        arquivos = {c: (b.encode() if isinstance(b, str) else b)
                    for c, b in (arquivos or {}).items()}
        bases = {}
        _ler = getattr(self.cliente, "ler_arquivo_texto", None)
        if not callable(_ler):
            # Toqi 15/12: sem leitura da base nao da para comparar; antes
            # passava sem comparar (fail-open). Agora bloqueia.
            motivo = ("cliente GitHub sem ler_arquivo_texto: nao consigo "
                      "ler a base na main para comparar; proposta "
                      "bloqueada (fail-closed)")
            self._auditar("sem_leitura_base", "", motivo)
            return {"ok": False, "erro_codigo": "sem_leitura_base",
                    "erro": motivo, "erros": [motivo],
                    "detalhes": [], "testes": {"ok": False,
                                               "erros": [motivo]}}
        if callable(_ler):
            for caminho, conteudo in arquivos.items():
                try:
                    base = _ler(caminho)
                    bases[caminho] = base
                except Exception as exc:
                    # Toqi 15/12: 404 (arquivo novo) = None e passa; erro
                    # de leitura (rede/token/500) = inconclusivo. Bloqueia
                    # em vez de deixar passar sem comparar.
                    motivo = ("nao consegui ler o arquivo da main p/ "
                              "comparar: %s" % (str(exc)[:160],))
                    self._auditar("base_ilegivel", caminho, motivo)
                    return {"ok": False, "erro_codigo": "base_ilegivel",
                            "erro": motivo, "erros": [motivo],
                            "detalhes": [], "testes": {"ok": False,
                                                       "erros": [motivo]}}
                motivo = _motivo_regressao(caminho, base, conteudo)
                if motivo:
                    self._auditar("regressao_arquivo", caminho, motivo)
                    return {"ok": False, "erro_codigo": "regressao_arquivo",
                            "erro": motivo, "erros": [motivo],
                            "detalhes": [], "testes": {"ok": False,
                                                       "erros": [motivo]}}
        # Diff vazio nao vira PR (PR #358, 15/12): sem arquivos, ou
        # todos identicos a base, bloqueia ANTES de branch/testes.
        # Arquivo identico ao lado de um mudado e contexto: sai da
        # proposta em vez de ser reescrito.
        mudados = {c: b for c, b in arquivos.items()
                   if not isinstance(bases.get(c), str)
                   or b != bases[c].encode()}
        if not mudados:
            motivo = ("proposta sem mudanca: %d arquivo(s), todos "
                      "identicos a main (diff vazio); nada criado"
                      % len(arquivos))
            self._auditar("diff_vazio", "", motivo)
            return {"ok": False, "erro_codigo": "diff_vazio",
                    "erro": motivo, "erros": [motivo], "detalhes": [],
                    "testes": {"ok": False, "erros": [motivo]}}
        arquivos = mudados
        if _caminhos_citados(titulo, descricao):
            alvos = _caminhos_pedidos(titulo, descricao)
            extras = sorted(c for c in arquivos
                            if bases.get(c) and c not in alvos)
            if extras:
                motivo = ("proposta mexe em arquivo existente que a missao "
                          "nao pediu para alterar (citado e contexto, nao "
                          "alvo): %s" % ", ".join(extras[:5]))
                self._auditar("arquivo_fora_do_pedido", "", motivo)
                return {"ok": False, "erro_codigo": "arquivo_fora_do_pedido",
                        "erro": motivo, "erros": [motivo],
                        "detalhes": [], "testes": {"ok": False,
                                                   "erros": [motivo]}}
        # Guarda anti-store-local LIGADA (15/12, PR #363): a
        # avaliar_proposta existia mas ninguem chamava, e so
        # conhecia licoes.json -- lesson_store.py/lesson.json
        # passaram. Fail-closed se a guarda nao importar.
        try:
            try:
                from agentes.zeus_neuralese_forcar import \
                    avaliar_proposta
            except ImportError:
                from zeus_neuralese_forcar import avaliar_proposta
            guarda = avaliar_proposta(
                {c: b.decode("utf-8", "replace")
                 for c, b in arquivos.items()})
        except Exception as exc:
            guarda = {"ok": False, "erros": [
                "guarda anti-store-local indisponivel: %s" % exc]}
        if not guarda.get("ok"):
            motivo = "; ".join(guarda.get("erros") or [])
            self._auditar("store_local_licao", "", motivo)
            return {"ok": False,
                    "erro_codigo": "store_local_licao",
                    "erro": motivo, "erros": guarda.get("erros"),
                    "detalhes": [], "testes": {"ok": False,
                                               "erros":
                                               guarda.get("erros")}}
        testes = testar_estatico(arquivos)
        pid = "GH-" + secrets.token_hex(3).upper()
        # Mesmo pedido/titulo/arquivos usa a mesma ref: criar ref no GitHub
        # e atomico. Se dois workers concorrem, apenas um pode prosseguir.
        # Nao apagar a ref em caso de falha: retry exige revisao humana.
        normalizar = lambda s: " ".join(unicodedata.normalize(
            "NFKC", str(s or "")).casefold().split())
        # A missao e enviada pelo chamador; titulo e arquivos podem mudar
        # a cada geracao. Trava conservadora por missao, nao por resultado.
        missao = normalizar(descricao)
        if not missao:
            return {"ok": False, "erro_codigo": "dedup_indisponivel",
                    "erro": "Missao vazia; proposta bloqueada."}
        chave = hashlib.sha256(missao.encode("utf-8")).hexdigest()
        registro = {
            "id": pid, "titulo": titulo[:120], "estado": "testando",
            "branch": f"zeus/proposta-dedup-{chave}",
            "arquivos": {c: {"bytes": len(b),
                             "sha256": hashlib.sha256(b).hexdigest()[:12]}
                         for c, b in arquivos.items()},
            "testes": testes, "pr": None, "pr_url": None,
        }
        self.storage["propostas"][pid] = registro
        self._auditar("proposta_criada", pid, titulo)
        if not testes["ok"]:
            registro["estado"] = "reprovada_nos_testes"
            self._auditar("testes_reprovaram", pid, "; ".join(testes["erros"]))
            return {"ok": False, "id": pid, "testes": testes,
                    "erro_codigo": "testes_estaticos",
                    "erros": testes.get("erros", []),
                    "detalhes": testes.get("detalhes", []),
                    "erro": "testes estáticos reprovaram: "
                    + "; ".join(testes.get("erros", [])[:8])
                    + " — nada foi ao GitHub"}
        # PRs de versoes antigas usavam refs aleatorias. Verificar antes
        # de reservar a nova ref; se a leitura for inconclusiva, nao criar.
        try:
            prs = self.cliente.listar_prs_abertos()
            if not isinstance(prs, list):
                raise GitHubErro("lista de PRs invalida")
            for antigo in prs:
                if not isinstance(antigo, dict) or not isinstance(antigo.get("head"), dict):
                    raise GitHubErro("PR sem head")
                if not str(antigo["head"].get("ref") or "").startswith("zeus/proposta-"):
                    continue
                if not isinstance(antigo.get("body"), str) or not isinstance(antigo.get("title"), str):
                    raise GitHubErro("PR de Zeus sem titulo ou corpo")
                corpo_antigo = antigo["body"]
                trecho = re.match(
                    r"^Proposta automática do Zeus \(GH-[0-9A-F]+\)\.\n\n(.*?)\n\nTestes estáticos:",
                    corpo_antigo, flags=re.S)
                mesma_missao = bool(trecho and normalizar(trecho.group(1)) == missao)
                titulo_antigo = re.sub(r"^(?:\s*\[\s*zeus\s*\]\s*)+", "", antigo["title"], flags=re.I)
                mesmo_titulo = normalizar(titulo_antigo) == normalizar(titulo)
                sobrepoe = False
                if mesmo_titulo and not mesma_missao:
                    lista = self.cliente.arquivos_do_pr(int(antigo["number"]))
                    if not isinstance(lista, list) or len(lista) >= 100:
                        raise GitHubErro("arquivos do PR inconclusivos")
                    sobrepoe = bool(set(arquivos).intersection(
                        f["filename"] for f in lista))
                if mesma_missao or sobrepoe:
                    registro["estado"] = "duplicada"
                    return {"ok": False, "erro_codigo": "dedup_existente",
                            "erro": "Proposta semelhante ja possui PR aberto.",
                            "pr": antigo.get("number"), "pr_url": antigo.get("html_url")}
        except Exception:
            registro["estado"] = "falhou"
            return {"ok": False, "erro_codigo": "dedup_indisponivel",
                    "erro": "Nao foi possivel verificar PRs abertos; nada criado."}
        try:
            self.cliente.criar_branch_proposta(registro["branch"])
            for caminho, conteudo in arquivos.items():
                self.cliente.gravar_arquivo(
                    registro["branch"], caminho, conteudo,
                    f"zeus: {titulo[:60]} ({pid})")
            corpo = (f"Proposta automática do Zeus ({pid}).\n\n{descricao}\n\n"
                     f"Testes estáticos: OK ({len(arquivos)} arquivo(s)).\n"
                     "Merge com APROVADO da Muse (delegado) ou CONFIRMAR "
                     "do Danilo (pedido direto), sempre com prova "
                     "ok/fonte/id da licao.")
            pr = self.cliente.abrir_pr_rascunho(
                registro["branch"], f"[Zeus] {titulo[:80]}", corpo)
        except Exception:
            # Timeout pode ocorrer DEPOIS da escrita. Nunca repetir no escuro.
            registro["estado"] = "falhou"
            self._auditar("falha_github", pid, "estado remoto inconclusivo")
            return {"ok": False, "id": pid, "erro_codigo": "dedup_indisponivel",
                    "erro": "Estado remoto inconclusivo; revisar ref/PR antes de repetir."}
        registro.update(estado="aguardando_confirmar", pr=pr["number"],
                        pr_url=pr.get("html_url"))
        self._auditar("pr_rascunho_aberto", pid, f"PR #{pr['number']}")
        return {"ok": True, "id": pid, "pr": pr["number"],
                "branch": registro["branch"],
                "pr_url": pr.get("html_url"), "testes": testes,
                "apresentacao": self.apresentar(pid)}

    def apresentar(self, pid: str) -> str:
        r = self.storage["propostas"][pid]
        linhas = [f"Proposta {pid}: {r['titulo']}",
                  f"PR rascunho #{r['pr']} — {r['pr_url']}",
                  "Arquivos:"]
        try:
            for f in self.cliente.arquivos_do_pr(r["pr"]):
                linhas.append(f"- {f['filename']} (+{f['additions']}"
                              f"/-{f['deletions']})")
        except GitHubErro:
            for c, i in r["arquivos"].items():
                linhas.append(f"- {c} ({i['bytes']} bytes)")
        linhas.append("Testes estáticos: " +
                      ("OK" if r["testes"]["ok"] else "REPROVARAM"))
        linhas.append("Ainda NÃO aplicado. Responda CONFIRMAR para "
                      "mergear ou CANCELAR para descartar.")
        return "\n".join(linhas)

    def registrar_e_reler_licao(self, erro, causa, regra) -> dict:
        """Missao de persistencia SEM PR (15/12): registra pelo
        handler REAL (zeus_neuralese.registrar_licao_neuralese,
        que grava+rele) e rele por ID (buscar_licao_neuralese).
        Devolve {ok, fonte, id, neuralese, erro}; nunca levanta,
        nunca inventa id, nada local."""
        registrar, buscar = self._registrar_licao, self._buscar_licao
        if registrar is None or buscar is None:
            if not callable(self.b2_baixar) \
                    or not callable(self.b2_salvar):
                return {"ok": False, "erro":
                        "b2_baixar/b2_salvar do bot nao injetados "
                        "em AutonomiaGitHub (agentes/"
                        "zeus_github_autonomia.py): persistencia "
                        "nao executada"}
            try:
                from agentes.zeus_neuralese import (
                    buscar_licao_neuralese as buscar,
                    registrar_licao_neuralese as registrar)
            except ImportError:
                from zeus_neuralese import (  # type: ignore
                    buscar_licao_neuralese as buscar,
                    registrar_licao_neuralese as registrar)
        try:
            res = registrar(self.b2_baixar, self.b2_salvar,
                            erro, causa, regra,
                            b2_listar=self.b2_listar)
        except Exception as exc:
            return {"ok": False,
                    "erro": "registrar_licao_neuralese levantou: %s"
                            % exc}
        if not isinstance(res, dict) or not res.get("ok"):
            return {"ok": False, "erro": str(
                (res or {}).get("erro")
                or "handler nao confirmou a prova")}
        try:
            relida = buscar(self.b2_baixar, self.b2_salvar,
                            res.get("id"), b2_listar=self.b2_listar)
        except Exception as exc:
            return {"ok": False, "id": res.get("id"),
                    "erro": "buscar_licao_neuralese levantou: %s"
                            % exc}
        if not isinstance(relida, dict) or not relida.get("ok"):
            return {"ok": False, "id": res.get("id"), "erro": str(
                (relida or {}).get("erro")
                or "releitura nao confirmou a licao")}
        return {"ok": True, "fonte": relida.get("fonte")
                or res.get("fonte"), "id": res.get("id"),
                "neuralese": relida.get("neuralese")
                or res.get("neuralese"), "erro": None}

    def verificar_licao_somente_leitura(self, licao_id,
                                        ids_conhecidos=()) -> dict:
        """Item 5 (Toqi): le EC72 + inventario R2/B2 SEM gravar.

        Nao passa b2_salvar adiante: a funcao de memoria injeta
        veneno anti-gravacao. A fonte "b2" usa SO o getter puro
        injetado (b2_baixar_puro): b2_baixar comum tenta R2 antes
        e cura o R2 na leitura, o que quebraria independencia das
        fontes e o zero-escrita. Sem getter puro = fail-closed,
        NUNCA fallback p/ b2_baixar."""
        if not callable(self.b2_baixar_puro):
            return {"ok": False, "gravacoes_tentadas": 0,
                    "erro": "handler_indisponivel"}
        try:
            try:
                from agentes.zeus_neuralese_memoria import \
                    verificar_licao_somente_leitura as verificar
            except ImportError:
                from zeus_neuralese_memoria import \
                    verificar_licao_somente_leitura as verificar
            return verificar(self.b2_baixar_puro, licao_id,
                             b2_listar=self.b2_listar,
                             ids_conhecidos=ids_conhecidos)
        except Exception as exc:
            return {"ok": False, "gravacoes_tentadas": 0,
                    "erro": "verificacao somente leitura levantou: %s" % exc}

    # -- prova da lição (automática, sem depender do LLM) -------------
    def _provar_licao(self, r: dict) -> dict:
        """Registra+relê a lição da missão e devolve a prova.

        Chamado pelo CÓDIGO no caminho do merge — o Zeus LLM não
        precisa lembrar nem abrir PR p/ provar. Reusa prova já
        gravada no registro (retry de merge não duplica lição).
        Nunca levanta; falha = {"ok": False, "erro": exato}."""
        try:
            from agentes.zeus_github_cliente import prova_valida
        except ImportError:
            from zeus_github_cliente import prova_valida
        if prova_valida(r.get("prova_licao")):
            return {"ok": True, "prova": r["prova_licao"],
                    "neuralese": r.get("licao_neuralese")}
        registrar = self._registrar_licao
        if registrar is None:
            if not callable(self.b2_baixar) \
                    or not callable(self.b2_salvar):
                return {"ok": False, "erro":
                        "b2_baixar/b2_salvar do bot nao injetados em "
                        "AutonomiaGitHub: merge bloqueado sem prova"}
            try:
                from agentes.zeus_neuralese import \
                    registrar_licao_neuralese as registrar
            except ImportError:
                from zeus_neuralese import \
                    registrar_licao_neuralese as registrar
        titulo = str(r.get("titulo") or r.get("id") or "missao")[:80]
        try:
            res = registrar(
                self.b2_baixar, self.b2_salvar,
                "missao_sem_prova_pr%s_%s" % (r.get("pr"), titulo),
                "merge_sem_registrar_reler_licao_no_cofre",
                "merge_so_com_prova_ok_fonte_id_registrada_pelo_codigo",
                b2_listar=self.b2_listar)
        except Exception as exc:
            return {"ok": False,
                    "erro": "registrar_licao levantou: %s" % exc}
        if not isinstance(res, dict) or not res.get("ok"):
            return {"ok": False, "erro":
                    str((res or {}).get("erro")
                        or "handler nao confirmou a prova")}
        prova = "ok=True fonte=%s id=%s" % (res.get("fonte"),
                                            res.get("id"))
        if not prova_valida(prova):
            return {"ok": False,
                    "erro": "prova fora do formato: %r" % prova}
        r["prova_licao"] = prova
        r["licao_neuralese"] = res.get("neuralese")
        self._auditar("licao_provada", r["id"], prova)
        return {"ok": True, "prova": prova,
                "neuralese": res.get("neuralese")}

    # -- decisão -------------------------------------------------------
    def decidir(self, texto: str, pid: str | None = None) -> dict:
        d = decisao(texto)
        if d is None:
            return {"ok": False, "erro": "não é decisão"}
        pendentes = [p for p in self.storage["propostas"].values()
                     if p["estado"] == "aguardando_confirmar"]
        if pid:
            pendentes = [p for p in pendentes if p["id"] == pid]
        if len(pendentes) != 1:
            return {"ok": False, "erro": "nenhuma proposta aguardando "
                    "decisão; nada foi aplicado"}
        r = pendentes[0]
        if d == "cancelar":
            try:
                self.cliente.fechar_pr(r["pr"])
            except GitHubErro as e:
                return {"ok": False, "id": r["id"], "erro": str(e)}
            r["estado"] = "cancelada"
            self._auditar("cancelada", r["id"], f"PR #{r['pr']} fechado")
            return {"ok": True, "id": r["id"],
                    "mensagem": f"Proposta {r['id']} cancelada, PR "
                                f"#{r['pr']} fechado sem merge."}
        # confirmar
        if self.modo != "completo":
            return {"ok": False, "id": r["id"], "erro": "fase 1 "
                    "(rascunho): merge bloqueado até Danilo liberar "
                    "ZEUS_GH_MODO=completo"}
        # Prova ANTES do merge, pelo código (15/12): sem lição
        # salva+relida não mergeia; proposta segue aguardando
        # (retry possível), trade/bot intocados.
        prova = self._provar_licao(r)
        if not prova.get("ok"):
            self._auditar("prova_falhou", r["id"],
                          str(prova.get("erro"))[:300])
            return {"ok": False, "id": r["id"],
                    "erro": "merge bloqueado sem prova da licao: "
                            + str(prova.get("erro"))}
        try:
            resultado = self.cliente.merge_pr(r["pr"],
                                              prova=prova["prova"])
        except GitHubErro as e:
            r["estado"] = "falhou"
            self._auditar("merge_falhou", r["id"], str(e))
            return {"ok": False, "id": r["id"], "erro": f"merge: {e}"}
        r["estado"] = "mergeada"
        r["merge_sha"] = resultado.get("sha")
        self._auditar("mergeada", r["id"], f"PR #{r['pr']}")
        # Reporta a prova na issue da equipe pelo código; falha de
        # comentário não desfaz merge nem esconde a prova (vai na msg).
        try:
            self.cliente.comentar_equipe(
                "**Zeus:** missao %s mergeada (PR #%s). Licao %s\n%s"
                % (r["id"], r["pr"], prova["prova"],
                   prova.get("neuralese") or ""))
        except Exception as exc:
            self._auditar("prova_comentario_falhou", r["id"], str(exc))
        if self.reiniciar:
            self.reiniciar()
            r["estado"] = "implantada"
            self._auditar("restart", r["id"])
            msg = (f"Proposta {r['id']} mergeada (PR #{r['pr']}) e bot "
                   f"reiniciado. Licao {prova['prova']}")
        else:
            msg = (f"Proposta {r['id']} mergeada (PR #{r['pr']}). "
                   f"Licao {prova['prova']}. "
                   "Restart do bot pendente no painel — código novo "
                   "só entra no ar depois dele.")
        return {"ok": True, "id": r["id"], "mensagem": msg}

    # -- aprovacao da Muse (missao delegada, sem CONFIRMAR) --------
    def aprovar_pr(self, numero_pr, autor: str = "Muse") -> dict:
        """Merge de missao delegada aprovada pela Muse (Danilo
        13-14/12: delegado+revisado mergeia sem CONFIRMAR dele;
        CONFIRMAR segue valendo p/ pedido direto dele).

        So autor "Muse" (assinatura conferida no agente da
        equipe). Reusa decidir("CONFIRMAR", pid): modo completo,
        prova ok/fonte/id ANTES do merge, merge cercado no cliente
        (so zeus/proposta-* -> main) e comentario da prova na
        #157. Sem prova = sem merge, proposta segue aguardando.

        Proposta fora do storage (PR aberto por outra rota):
        caminho minimo fail-closed -- PR aberto, branch
        zeus/proposta-*, base main, titulo/corpo fora da cerca de
        acao, caminhos na allowlist (validar_caminhos) e SEM
        bot_telegram_loop.py/app.py (sem testes de conteudo do
        propor, arquivo do trader/app continua exigindo a rota
        normal/CONFIRMAR). Registro sintetico honesto no storage
        e o mesmo decidir() depois."""
        if autor != "Muse":
            return {"ok": False, "erro": "aprovacao delegada so da "
                    "Muse; autor %r nao mergeia" % (autor,)}
        try:
            numero = int(numero_pr)
        except (TypeError, ValueError):
            return {"ok": False, "erro": "numero de PR invalido"}
        for r in self.storage["propostas"].values():
            if r.get("pr") == numero:
                if r.get("estado") in ("mergeada", "implantada"):
                    return {"ok": True, "id": r["id"],
                            "mensagem": "PR #%s ja mergeado (%s); "
                            "nada repetido." % (numero, r["id"])}
                if r.get("estado") != "aguardando_confirmar":
                    return {"ok": False, "id": r["id"],
                            "erro": "proposta %s em estado %s; "
                            "aprovacao nao mergeia"
                            % (r["id"], r.get("estado"))}
                self._auditar("aprovacao_claude", r["id"],
                              "PR #%s" % numero)
                return self.decidir("CONFIRMAR", pid=r["id"])
        # -- sem storage: validar tudo antes de criar registro ----
        if self.modo != "completo":
            return {"ok": False, "erro": "fase 1 (rascunho): merge "
                    "bloqueado ate ZEUS_GH_MODO=completo"}
        try:
            pr = self.cliente.obter_pr(numero)
            self.cliente._validar_pr_proposta(pr)
            arquivos = self.cliente.arquivos_do_pr(numero)
        except GitHubErro as e:
            return {"ok": False, "erro": "PR #%s recusado: %s"
                    % (numero, e)}
        titulo = str(pr.get("title") or "")[:120]
        if fora_do_fluxo(titulo, str(pr.get("body") or "")):
            return {"ok": False, "erro": "PR #%s fora do fluxo "
                    "(cerca de acao); fica pro Danilo" % numero}
        caminhos = [str(f.get("filename") or "") for f in arquivos]
        erros = validar_caminhos({c: b"" for c in caminhos})
        if erros:
            return {"ok": False, "erro": "PR #%s caminhos fora da "
                    "cerca: %s" % (numero, "; ".join(erros[:4]))}
        if any(c in ("bot_telegram_loop.py", "app.py")
               for c in caminhos):
            return {"ok": False, "erro": "PR #%s toca bot/app sem "
                    "proposta no storage (sem testes de conteudo); "
                    "rota normal/CONFIRMAR" % numero}
        pid = "GH-PR%s" % numero
        self.storage["propostas"][pid] = {
            "id": pid, "titulo": titulo or ("PR #%s" % numero),
            "estado": "aguardando_confirmar",
            "branch": pr.get("head", {}).get("ref"),
            "arquivos": {c: {"bytes": 0} for c in caminhos},
            "testes": {"ok": True, "origem":
                       "aprovacao_claude_sem_storage_caminhos_ok"},
            "pr": numero, "pr_url": pr.get("html_url"),
        }
        self._auditar("aprovacao_claude_sem_storage", pid,
                      "PR #%s %s" % (numero, ",".join(caminhos)[:200]))
        return self.decidir("CONFIRMAR", pid=pid)

    def fechar_pr(self, numero_pr, autor: str = "Muse") -> dict:
        """Fecha PR proposta existente sem merge (so Muse, cercado
        igual ao aprovar_pr: zeus/proposta-* -> main)."""
        if autor != "Muse":
            return {"ok": False, "erro": "fechar PR so da Muse"}
        try:
            numero = int(numero_pr)
            pr = self.cliente.obter_pr(numero)
            self.cliente._validar_pr_proposta(pr)
            self.cliente.fechar_pr(numero)
        except (TypeError, ValueError, GitHubErro) as e:
            return {"ok": False, "erro": "fechar PR: %s" % e}
        self._auditar("pr_fechado", "", "PR #%d" % numero)
        return {"ok": True, "mensagem": "PR #%d fechado sem merge." % numero}

    def status(self) -> str:
        if not self.storage["propostas"]:
            return "Nenhuma proposta de autonomia registrada."
        return "\n".join(
            f"{p['id']}: {p['titulo']} — {p['estado']}"
            + (f" (PR #{p['pr']})" if p["pr"] else "")
            for p in self.storage["propostas"].values())
