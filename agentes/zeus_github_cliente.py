"""Cliente GitHub REST mínimo e cercado para a autonomia do Zeus.

Stdlib apenas (urllib). O token vem SÓ do ambiente
(ZEUS_GITHUB_TOKEN, colado pelo Danilo nos Secrets/env do bot —
nunca no chat, nunca no GitHub) e nunca é logado nem devolvido.

Cercas em código (independentes da boa vontade do modelo):
- repositório fixo por allowlist: Danilo0071/zeus_pwa;
- escrita de arquivo SÓ em branch zeus/proposta-* (nunca main);
- merge SÓ de PR cuja head é zeus/proposta-*;
- branch nunca é apagada;
- nenhum endpoint fora da lista abaixo é alcançável.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

OWNER = "Danilo0071"
REPO = "zeus_pwa"
API = "https://api.github.com"
PREFIXO_BRANCH = "zeus/proposta-"
BRANCH_BASE = "main"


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

    def _chamar(self, metodo, caminho, payload=None):
        if not self._token:
            raise GitHubErro("ZEUS_GITHUB_TOKEN ausente no ambiente")
        url = f"{API}/repos/{OWNER}/{REPO}{caminho}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "zeus-autonomia",
        }
        corpo = json.dumps(payload).encode() if payload is not None else None
        status, dados = self._transporte(metodo, url, headers, corpo)
        if status >= 400:
            msg = dados.get("message", "") if isinstance(dados, dict) else ""
            raise GitHubErro(f"GitHub {metodo} {caminho} -> {status} {msg}".strip())
        return dados

    # -- leitura ----------------------------------------------------
    def sha_main(self) -> str:
        d = self._chamar("GET", f"/git/ref/heads/{BRANCH_BASE}")
        return d["object"]["sha"]

    def sha_arquivo(self, caminho: str, branch: str) -> str | None:
        try:
            d = self._chamar("GET", f"/contents/{caminho}?ref={branch}")
        except GitHubErro as e:
            if " 404" in str(e):
                return None
            raise
        return d.get("sha") if isinstance(d, dict) else None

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

    def marcar_pr_pronto(self, numero: int) -> dict:
        # REST não tira draft; GraphQL seria outro endpoint. Mantém draft
        # até o merge — o CONFIRMAR do Danilo é a revisão que importa.
        return self._chamar("GET", f"/pulls/{numero}")

    def merge_pr(self, numero: int) -> dict:
        pr = self._chamar("GET", f"/pulls/{numero}")
        head = pr.get("head", {}).get("ref", "")
        _branch_proposta(head)  # só mergeia proposta do Zeus
        if pr.get("base", {}).get("ref") != BRANCH_BASE:
            raise CercaViolada("PR não aponta para main")
        if pr.get("merged"):
            raise GitHubErro("PR já mergeado")
        return self._chamar("PUT", f"/pulls/{numero}/merge",
                            {"merge_method": "merge"})

    # -- canal da equipe (issue #157, Zeus agente igual ao Manos) ----
    ISSUE_EQUIPE = 157

    def listar_comentarios_equipe(self) -> list:
        """Ultimos comentarios da issue da equipe (leitura)."""
        return self._chamar(
            "GET", f"/issues/{self.ISSUE_EQUIPE}/comments"
                   "?per_page=30&sort=created&direction=desc")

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
