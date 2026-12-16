"""Cliente GitHub REST mínimo e cercado para a autonomia do Zeus.

Stdlib apenas (urllib). O token vem SÓ do ambiente
(ZEUS_GITHUB_TOKEN, colado pelo Danilo nos Secrets/env do bot —
nunca no chat, nunca no GitHub) e nunca é logado nem devolvido.

Cercas em código (independentes da boa vontade do modelo):
- repositório fixo por allowlist: Danilo0071/zeus_pwa;
- escrita de arquivo SÓ em branch zeus/proposta-* (nunca main),
  EXCECAO unica e estreita: painel/snapshot.json na main via
  gravar_snapshot_painel (numeros do painel, sem segredo, teto
  64 KB, JSON validado e varrido de chaves de segredo);
- merge SÓ de PR cuja head é zeus/proposta-*;
- tirar o draft (GraphQL markPullRequestReadyForReview) SÓ de PR
  zeus/proposta-* apontando p/ main, e SÓ no caminho do merge —
  PR rascunho não mergeia (GitHub devolve 405 "still a draft");
- branch nunca é apagada;
- nenhum endpoint fora da lista abaixo é alcançável.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request

OWNER = "Danilo0071"
REPO = "zeus_pwa"
API = "https://api.github.com"
PREFIXO_BRANCH = "zeus/proposta-"
BRANCH_BASE = "main"

# Prova de lição salva+relida (formato exato de
# zeus_handler_persistencia.formatar_prova / zeus_neuralese._RE_PROVA).
_RE_PROVA = re.compile(
    r"^ok=True fonte=(r2|b2) id=(LC-\d{8}-\d{6}-[0-9A-F]{4})$")


def prova_valida(prova) -> bool:
    """True só p/ prova real ok/fonte/id; qualquer outra coisa fecha."""
    return isinstance(prova, str) and bool(_RE_PROVA.match(prova.strip()))


class GitHubErro(RuntimeError):
    pass


class CercaViolada(GitHubErro):
    pass


def _branch_proposta(branch: str) -> str:
    if not branch.startswith(PREFIXO_BRANCH) or branch == BRANCH_BASE:
        raise CercaViolada(f"branch fora da cerca: {branch!r}")
    resto = branch[len(PREFIXO_BRANCH):]
    if not resto or any(c in resto for c in " ~^:?*[\\"):
        raise CercaViolada(f"nome de branch inválido: {branch!r}")
    return branch


class ClienteGitHub:
    """Transporte injetável: `transporte(metodo, url, headers, corpo_bytes)`
    -> (status, dict). Default: urllib. Harness injeta mock."""

    def __init__(self, token: str | None = None, transporte=None):
        self._token = token if token is not None else os.environ.get(
            "ZEUS_GITHUB_TOKEN", "")
        self._transporte = transporte or self._urllib

    def __repr__(self):  # token fora de repr/log
        return f"ClienteGitHub(repo={OWNER}/{REPO}, token={'sim' if self._token else 'ausente'})"

    @property
    def configurado(self) -> bool:
        return bool(self._token)

    # -- transporte -------------------------------------------------
    def _urllib(self, metodo, url, headers, corpo):
        req = urllib.request.Request(url, data=corpo, method=metodo,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except Exception:
                return e.code, {}

    def _headers(self):
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "zeus-autonomia",
        }

    def _chamar(self, metodo, caminho, payload=None):
        if not self._token:
            raise GitHubErro("ZEUS_GITHUB_TOKEN ausente no ambiente")
        url = f"{API}/repos/{OWNER}/{REPO}{caminho}"
        corpo = json.dumps(payload).encode() if payload is not None else None
        status, dados = self._transporte(metodo, url, self._headers(), corpo)
        if status >= 400:
            msg = dados.get("message", "") if isinstance(dados, dict) else ""
            raise GitHubErro(f"GitHub {metodo} {caminho} -> {status} {msg}".strip())
        return dados

    def _chamar_graphql(self, query, variaveis):
        """GraphQL cercado: o chamador só passa a mutation fixa de
        tirar draft; nenhum texto livre de modelo chega aqui."""
        if not self._token:
            raise GitHubErro("ZEUS_GITHUB_TOKEN ausente no ambiente")
        corpo = json.dumps({"query": query,
                            "variables": variaveis}).encode()
        status, dados = self._transporte("POST", f"{API}/graphql",
                                         self._headers(), corpo)
        if status >= 400:
            msg = dados.get("message", "") if isinstance(dados, dict) else ""
            raise GitHubErro(f"GitHub GraphQL -> {status} {msg}".strip())
        erros = dados.get("errors") if isinstance(dados, dict) else None
        if erros:
            msgs = "; ".join(str(e.get("message", e)) if isinstance(e, dict)
                             else str(e) for e in erros)
            raise GitHubErro(f"GitHub GraphQL: {msgs}")
        return dados.get("data") or {}

    # -- leitura ----------------------------------------------------
    def sha_main(self) -> str:
        d = self._chamar("GET", f"/git/ref/heads/{BRANCH_BASE}")
        return d["object"]["sha"]

    @staticmethod
    def _eh_404(e: Exception) -> bool:
        # Só 404 confirmado do transporte vira inexistente. Mensagem
        # qualquer contendo "404" (ex.: caminho/erro 500) não prova.
        return " -> 404" in str(e)

    def sha_arquivo(self, caminho: str, branch: str) -> str | None:
        try:
            d = self._chamar("GET", f"/contents/{caminho}?ref={branch}")
        except GitHubErro as e:
            if self._eh_404(e):
                return None
            raise
        sha = d.get("sha") if isinstance(d, dict) else None
        if not isinstance(sha, str) or not sha:
            raise GitHubErro(
                f"leitura malformada de {caminho}: 200 sem sha")
        return sha

    def ler_arquivo_texto(self, caminho: str, ref: str = BRANCH_BASE):
        """Texto UTF-8 de um arquivo do repo na ref (main).

        None SÓ em 404 confirmado (arquivo novo/inexistente).
        200 malformado — sem content, content vazio/não-texto,
        base64 inválido ou UTF-8 inválido — levanta GitHubErro:
        leitura inconclusiva bloqueia (fail-closed), nunca vira
        "inexistente" para o chamador comparar contra vazio."""
        try:
            d = self._chamar("GET", f"/contents/{caminho}?ref={ref}")
        except GitHubErro as e:
            if self._eh_404(e):
                return None
            raise
        if not isinstance(d, dict) or not isinstance(d.get("content"), str) \
                or not d["content"].strip():
            raise GitHubErro(
                f"leitura malformada de {caminho}: 200 sem content")
        try:
            bruto = base64.b64decode(
                d["content"].replace("\n", ""), validate=True)
        except Exception as exc:
            raise GitHubErro(
                f"leitura malformada de {caminho}: base64 invalido"
            ) from exc
        try:
            return bruto.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise GitHubErro(
                f"leitura malformada de {caminho}: UTF-8 invalido"
            ) from exc

    def listar_prs_abertos(self) -> list[dict]:
        """Lista completa de PRs abertos na main; erro fecha o fluxo."""
        resultado = []
        for pagina in range(1, 101):
            lote = self._chamar(
                "GET", f"/pulls?state=open&base=main&per_page=100&page={pagina}")
            if not isinstance(lote, list) or any(
                    not isinstance(pr, dict) for pr in lote):
                raise GitHubErro("listagem de PRs invalida")
            resultado.extend(lote)
            if len(lote) < 100:
                return resultado
        raise GitHubErro("listagem de PRs excedeu limite seguro")

    def obter_pr(self, numero: int) -> dict:
        """Leitura de um PR (sem escrita); validacao fica no chamador
        (_validar_pr_proposta continua sendo a cerca do merge)."""
        return self._chamar("GET", f"/pulls/{int(numero)}")

    def arquivos_do_pr(self, numero: int) -> list[dict]:
        d = self._chamar("GET", f"/pulls/{numero}/files?per_page=100")
        return [{"filename": f["filename"], "status": f["status"],
                 "additions": f["additions"], "deletions": f["deletions"]}
                for f in d]

    # -- escrita cercada ---------------------------------------------
    def criar_branch_proposta(self, branch: str) -> str:
        _branch_proposta(branch)
        sha = self.sha_main()
        self._chamar("POST", "/git/refs",
                     {"ref": f"refs/heads/{branch}", "sha": sha})
        return sha

    def gravar_arquivo(self, branch: str, caminho: str, conteudo: bytes,
                       mensagem: str) -> dict:
        _branch_proposta(branch)  # main nunca recebe escrita daqui
        payload = {
            "message": mensagem,
            "content": base64.b64encode(conteudo).decode(),
            "branch": branch,
        }
        sha = self.sha_arquivo(caminho, branch)
        if sha:
            payload["sha"] = sha
        return self._chamar("PUT", f"/contents/{caminho}", payload)

    def abrir_pr_rascunho(self, branch: str, titulo: str, corpo: str) -> dict:
        _branch_proposta(branch)
        return self._chamar("POST", "/pulls", {
            "title": titulo, "body": corpo,
            "head": branch, "base": BRANCH_BASE, "draft": True,
        })

    def _validar_pr_proposta(self, pr: dict) -> None:
        _branch_proposta(pr.get("head", {}).get("ref", ""))
        if pr.get("base", {}).get("ref") != BRANCH_BASE:
            raise CercaViolada("PR não aponta para main")
        if pr.get("merged"):
            raise GitHubErro("PR já mergeado")
        if pr.get("state") not in (None, "open"):
            raise GitHubErro("PR não está aberto")

    def marcar_pr_pronto(self, numero: int, pr: dict | None = None) -> dict:
        """Tira o draft via GraphQL (REST não faz isso; merge de draft
        devolve 405). Só PR zeus/proposta-* -> main, validado antes.
        PR que já não é draft não chama o GraphQL."""
        if pr is None:
            pr = self._chamar("GET", f"/pulls/{numero}")
        self._validar_pr_proposta(pr)
        if not pr.get("draft"):
            return pr
        node_id = pr.get("node_id")
        if not node_id:
            raise GitHubErro("PR sem node_id; não consigo tirar o draft")
        dados = self._chamar_graphql(
            "mutation($id: ID!) { markPullRequestReadyForReview("
            "input: {pullRequestId: $id}) { pullRequest "
            "{ number isDraft } } }",
            {"id": node_id})
        pronto = (dados.get("markPullRequestReadyForReview") or {}).get(
            "pullRequest") or {}
        if pronto.get("isDraft") is not False:
            raise GitHubErro("GitHub não confirmou a saída do draft")
        return pronto

    def merge_pr(self, numero: int, prova: str | None = None) -> dict:
        # Fail-closed (15/12): merge de missão do Zeus SÓ com lição
        # salva+relida provada (ok=True fonte=r2|b2 id=LC-...).
        # Sem prova válida NENHUMA chamada é feita — nem GET.
        # Quem registra é o chamador (AutonomiaGitHub, com o trio
        # b2 do bot); aqui só se confere o formato, sem rede/cofre.
        if not prova_valida(prova):
            raise CercaViolada(
                "merge bloqueado: sem prova de licao salva+relida "
                "(ok=True fonte=r2|b2 id=LC-AAAAMMDD-HHMMSS-XXXX); "
                "registrar via registrar_licao_neuralese antes")
        pr = self._chamar("GET", f"/pulls/{numero}")
        self._validar_pr_proposta(pr)  # só mergeia proposta do Zeus
        if pr.get("draft"):
            # Sem isto o PUT /merge devolve 405 "still a draft"
            # (provado ao vivo no PR #200, 13/12). Se tirar o draft
            # falhar, o erro sobe e NENHUM merge é tentado.
            self.marcar_pr_pronto(numero, pr)
        return self._chamar("PUT", f"/pulls/{numero}/merge",
                            {"merge_method": "merge"})

    # -- snapshot do painel (unica escrita na main, cercada) -------
    CAMINHO_SNAPSHOT = "painel/snapshot.json"

    def gravar_snapshot_painel(self, conteudo: bytes) -> dict:
        """Grava SO painel/snapshot.json na main. Cerca em codigo:
        caminho fixo (sem parametro), JSON objeto versao 1 com ts,
        teto 64 KB e nenhuma chave de segredo (recursivo)."""
        if not isinstance(conteudo, (bytes, bytearray)) \
                or len(conteudo) > 65536:
            raise CercaViolada("snapshot fora do teto de 64 KB")
        try:
            dados = json.loads(bytes(conteudo).decode("utf-8"))
        except Exception:
            raise CercaViolada("snapshot nao e JSON valido")
        if not isinstance(dados, dict) or dados.get("versao") != 1 \
                or not dados.get("ts"):
            raise CercaViolada("snapshot sem versao/ts")
        proibidas = {"token", "secret", "senha", "password",
                     "api_key", "apikey", "api_secret", "access_key",
                     "private_key", "authorization",
                     "zeus_github_token", "cookie"}
        pilha = [dados]
        while pilha:
            obj = pilha.pop()
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if str(k).strip().lower() in proibidas:
                        raise CercaViolada(
                            "snapshot com chave de segredo: %s" % k)
                    pilha.append(v)
            elif isinstance(obj, list):
                pilha.extend(obj)
        payload = {
            "message": "painel: snapshot %s" % dados["ts"],
            "content": base64.b64encode(bytes(conteudo)).decode(),
            "branch": BRANCH_BASE,
        }
        sha = self.sha_arquivo(self.CAMINHO_SNAPSHOT, BRANCH_BASE)
        if sha:
            payload["sha"] = sha
        return self._chamar("PUT", f"/contents/{self.CAMINHO_SNAPSHOT}",
                            payload)

    # -- canal da equipe (issue #157, Zeus agente igual ao Manos) ----
    ISSUE_EQUIPE = 157

    def listar_comentarios_equipe(self, pagina: int | None = None) -> list:
        """Comentarios da issue da equipe (leitura, paginado).

        A API de comentarios de issue IGNORA sort/direction (so aceita
        since/per_page/page, ordem crescente): per_page=30&direction=desc
        devolvia os 30 MAIS ANTIGOS pra sempre e o Zeus nunca via as
        chamadas recentes (issue passou de 100 comentarios, watermark
        preso em 7627412409, novos=0 — provado 13/12 17:14).
        Sem pagina: busca TODAS as paginas (per_page=100, teto 20) e
        devolve ordenado por id. Com pagina: so aquela pagina."""
        if pagina is not None:
            return self._chamar(
                "GET", f"/issues/{self.ISSUE_EQUIPE}/comments"
                       f"?per_page=100&page={max(1, int(pagina))}") or []
        todos, vistos = [], set()
        for pag in range(1, 21):
            lote = self.listar_comentarios_equipe(pagina=pag)
            novos = [c for c in lote
                     if isinstance(c, dict) and c.get("id") not in vistos]
            for c in novos:
                vistos.add(c.get("id"))
            todos.extend(novos)
            if len(lote) < 100 or not novos:
                break
        todos.sort(key=lambda c: c.get("id", 0))
        return todos

    def comentar_equipe(self, corpo: str) -> dict:
        """Comenta SO na issue da equipe; corpo assinado pelo chamador."""
        corpo = str(corpo or "").strip()
        if not corpo:
            raise CercaViolada("comentario vazio")
        return self._chamar(
            "POST", f"/issues/{self.ISSUE_EQUIPE}/comments",
            {"body": corpo[:8000]})

    def fechar_pr(self, numero: int) -> dict:
        pr = self._chamar("GET", f"/pulls/{numero}")
        _branch_proposta(pr.get("head", {}).get("ref", ""))
        return self._chamar("PATCH", f"/pulls/{numero}", {"state": "closed"})
