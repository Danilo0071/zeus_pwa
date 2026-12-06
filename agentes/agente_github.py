"""agente_github.py — acesso ao GitHub do agente autônomo do chatbot Zeus.

Módulo único de acesso à API do GitHub (repo Danilo0071/zeus_pwa).
Responsabilidades: leitura de arquivos/árvore/issues/commits, busca no
código, criação de branches, envio de arquivos, pull requests e backup
pré-alteração. O orquestrador usa este módulo para montar propostas de
evolução no esquema compartilhado (``EV-AAAAMMDD-HHMMSS-XXXX``).

Regras de segurança (não negociáveis):
- Segredos só chegam por injeção (argumento ``token`` ou variáveis de
  ambiente ``GITHUB_API_KEY`` / ``GITHUB_TOKEN``). NUNCA leia
  ``.streamlit/secrets.toml``, NUNCA embuta chave no código.
- O token NUNCA aparece em logs, mensagens de erro ou exceções: toda
  mensagem que sai daqui passa por ``_mascarar``.
- Sem token, o cliente nasce em modo "somente leitura pública": leituras
  públicas funcionam, qualquer escrita retorna
  ``{"ok": False, "erro": "token ausente"}`` sem tentar rede.
- Só stdlib + ``requests``. Não importa ``streamlit``, ``app.py`` nem
  ``bot_telegram.py``.
- Todo acesso de rede usa timeout (padrão 10s connect / 30s read) e
  devolve dict de erro em vez de deixar exceção solta para o chamador.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import requests

BASE_URL = "https://api.github.com"
REPO_PADRAO = "Danilo0071/zeus_pwa"
TIMEOUT_PADRAO = (10, 30)  # (connect, read) em segundos
ERRO_TOKEN_AUSENTE = "token ausente"
MASCARA = "***"

# Limites da busca local (fallback sem token).
LIMITE_BUSCA_ARQUIVOS = 20
TAMANHO_MAX_BUSCA_LOCAL = 200 * 1024  # 200 KB
LIMITE_TRECHOS_BUSCA = 50


def _agora_id(prefixo: str) -> str:
    """Gera um id ``PREFIXO-AAAAMMDD-HHMMSS-XXXX`` (UTC, sufixo aleatório)."""
    carimbo = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    sufixo = uuid.uuid4().hex[:4].upper()
    return f"{prefixo}-{carimbo}-{sufixo}"


class GitHubClient:
    """Cliente da API do GitHub para o agente autônomo do Zeus.

    Args:
        repo: repositório ``dono/nome`` (padrão ``Danilo0071/zeus_pwa``).
        token: token pessoal (PAT) injetado pelo chamador. Se ``None``,
            lê ``GITHUB_API_KEY`` e, na falta dela, ``GITHUB_TOKEN``.
            Sem nenhum, o cliente nasce em modo somente leitura pública.
        branch_padrao: branch base das operações (padrão ``"main"``).
    """

    def __init__(
        self,
        repo: str = REPO_PADRAO,
        token: Optional[str] = None,
        branch_padrao: str = "main",
    ) -> None:
        self.repo = repo
        self.branch_padrao = branch_padrao
        self.token = (
            token
            or os.environ.get("GITHUB_API_KEY")
            or os.environ.get("GITHUB_TOKEN")
            or None
        )

    # ------------------------------------------------------------------
    # Propriedades e utilidades internas
    # ------------------------------------------------------------------
    @property
    def somente_leitura(self) -> bool:
        """True quando não há token (só leituras públicas são permitidas)."""
        return self.token is None

    def _mascarar(self, texto: str) -> str:
        """Remove qualquer ocorrência do token de uma mensagem de erro."""
        if self.token and self.token in texto:
            return texto.replace(self.token, MASCARA)
        return texto

    def _erro_token(self) -> dict[str, Any]:
        """Dict de erro padrão para escrita sem token (sem tentar rede)."""
        return {"ok": False, "erro": ERRO_TOKEN_AUSENTE}

    def _req(
        self,
        method: str,
        caminho: str,
        *,
        aceitar: Optional[str] = None,
        **kw: Any,
    ) -> tuple[int, Any]:
        """Faz uma chamada à API e devolve ``(status, json_ou_texto)``.

        Nunca vaza o token: headers não entram em nenhuma mensagem e o
        texto de erro passa por ``_mascarar``. Erro de rede devolve
        status ``0`` com dict de erro. Timeout padrão: 10s connect /
        30s read (sobrescrevível com ``timeout=``).
        """
        url = f"{BASE_URL}{caminho}"
        headers = {"Accept": aceitar or "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        timeout = kw.pop("timeout", TIMEOUT_PADRAO)
        try:
            resp = requests.request(
                method, url, headers=headers, timeout=timeout, **kw
            )
        except requests.RequestException as exc:
            detalhe = self._mascarar(f"{exc.__class__.__name__}: {exc}")
            return 0, {"erro": f"erro de rede: {detalhe}"}
        try:
            dados: Any = resp.json()
        except ValueError:
            dados = resp.text
        return resp.status_code, dados

    @staticmethod
    def _msg_erro(status: int, dados: Any) -> str:
        """Extrai uma mensagem legível de uma resposta de erro da API."""
        if isinstance(dados, dict):
            if isinstance(dados.get("erro"), str):
                return dados["erro"]
            if isinstance(dados.get("message"), str):
                return dados["message"]
        if isinstance(dados, str) and dados:
            return dados[:200]
        if status == 0:
            return "erro de rede"
        return f"GitHub respondeu HTTP {status}"

    def _exige_token(self) -> Optional[dict[str, Any]]:
        """Retorna o dict de erro se não houver token, senão None."""
        if self.somente_leitura:
            return self._erro_token()
        return None

    # ------------------------------------------------------------------
    # Leitura
    # ------------------------------------------------------------------
    def ler_arquivo(
        self, path: str, ref: str = "main"
    ) -> dict[str, Any]:
        """Lê um arquivo do repo (GET contents) e decodifica o base64.

        Retorna ``{"ok", "conteudo", "sha", "erro"}``.
        """
        status, dados = self._req(
            "GET",
            f"/repos/{self.repo}/contents/{path}",
            params={"ref": ref},
        )
        if status != 200 or not isinstance(dados, dict) or "content" not in dados:
            return {
                "ok": False,
                "conteudo": "",
                "sha": "",
                "erro": self._msg_erro(status, dados),
            }
        try:
            conteudo = base64.b64decode(dados["content"]).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return {
                "ok": False,
                "conteudo": "",
                "sha": "",
                "erro": "conteudo nao decodificavel (base64/utf-8)",
            }
        return {
            "ok": True,
            "conteudo": conteudo,
            "sha": dados.get("sha", ""),
            "erro": None,
        }

    def listar_arvore(
        self, ref: str = "main", caminho: str = ""
    ) -> list[dict[str, Any]]:
        """Lista arquivos/diretórios do repo via git/trees (recursivo).

        Retorna lista de ``{"path", "tipo", "tamanho"}``; ``tipo`` é
        ``"arquivo"`` ou ``"diretorio"``. Se ``caminho`` for dado, só
        entram itens sob esse prefixo. Em caso de erro devolve lista
        vazia. Se a API responder ``truncated: true``, a lista é parcial
        (a API de trees não pagina; o chamador pode refinar o ref).
        """
        status, dados = self._req(
            "GET",
            f"/repos/{self.repo}/git/trees/{ref}",
            params={"recursive": "1"},
        )
        if status != 200 or not isinstance(dados, dict):
            return []
        itens: list[dict[str, Any]] = []
        for no in dados.get("tree", []):
            path = no.get("path", "")
            if caminho and not (
                path == caminho or path.startswith(caminho.rstrip("/") + "/")
            ):
                continue
            itens.append(
                {
                    "path": path,
                    "tipo": (
                        "arquivo" if no.get("type") == "blob" else "diretorio"
                    ),
                    "tamanho": no.get("size", 0),
                }
            )
        return itens

    def buscar_no_codigo(
        self, termo: str, ref: str = "main"
    ) -> list[dict[str, Any]]:
        """Busca um termo no código e devolve trechos ``{path, linha, trecho}``.

        Com token, usa a API de busca (``GET /search/code``) e confirma
        cada arquivo encontrado com ``ler_arquivo`` para obter o número
        da linha. Sem token, faz fallback local: baixa a árvore e
        procura o termo nos arquivos ``.py`` de até 200 KB, limitado a
        20 arquivos. No máximo 50 trechos.
        """
        trechos: list[dict[str, Any]] = []

        def _extrair(conteudo: str, path: str) -> None:
            for i, linha in enumerate(conteudo.splitlines(), start=1):
                if termo in linha:
                    trechos.append(
                        {"path": path, "linha": i, "trecho": linha.strip()}
                    )
                    if len(trechos) >= LIMITE_TRECHOS_BUSCA:
                        return

        if not self.somente_leitura:
            status, dados = self._req(
                "GET",
                "/search/code",
                params={"q": f"{termo} repo:{self.repo}", "per_page": 10},
            )
            if status == 200 and isinstance(dados, dict):
                for item in dados.get("items", [])[:10]:
                    path = item.get("path", "")
                    lido = self.ler_arquivo(path, ref=ref)
                    if lido["ok"]:
                        _extrair(lido["conteudo"], path)
                    if len(trechos) >= LIMITE_TRECHOS_BUSCA:
                        break
                return trechos
            # Se a busca da API falhar, cai para o fallback local abaixo.

        arvore = self.listar_arvore(ref=ref)
        candidatos = [
            no
            for no in arvore
            if no["tipo"] == "arquivo"
            and no["path"].endswith(".py")
            and no["tamanho"] <= TAMANHO_MAX_BUSCA_LOCAL
        ][:LIMITE_BUSCA_ARQUIVOS]
        for no in candidatos:
            lido = self.ler_arquivo(no["path"], ref=ref)
            if lido["ok"]:
                _extrair(lido["conteudo"], no["path"])
            if len(trechos) >= LIMITE_TRECHOS_BUSCA:
                break
        return trechos

    def listar_issues(
        self, estado: str = "open", limite: int = 10
    ) -> dict[str, Any]:
        """Lista issues do repo. Retorna ``{"ok", "issues", "erro"}``."""
        status, dados = self._req(
            "GET",
            f"/repos/{self.repo}/issues",
            params={"state": estado, "per_page": limite},
        )
        if status != 200 or not isinstance(dados, list):
            return {"ok": False, "issues": [], "erro": self._msg_erro(status, dados)}
        issues = [
            {
                "numero": item.get("number"),
                "titulo": item.get("title", ""),
                "estado": item.get("state", ""),
                "autor": (item.get("user") or {}).get("login", ""),
                "url": item.get("html_url", ""),
                "criada_em": item.get("created_at", ""),
                "rotulos": [r.get("name", "") for r in item.get("labels", [])],
            }
            for item in dados
        ]
        return {"ok": True, "issues": issues, "erro": None}

    def ler_issue(self, numero: int) -> dict[str, Any]:
        """Lê uma issue pelo número. Retorna dict estruturado com ok/erro."""
        status, dados = self._req("GET", f"/repos/{self.repo}/issues/{numero}")
        if status != 200 or not isinstance(dados, dict):
            return {"ok": False, "issue": None, "erro": self._msg_erro(status, dados)}
        return {
            "ok": True,
            "issue": {
                "numero": dados.get("number"),
                "titulo": dados.get("title", ""),
                "corpo": dados.get("body") or "",
                "estado": dados.get("state", ""),
                "autor": (dados.get("user") or {}).get("login", ""),
                "comentarios": dados.get("comments", 0),
                "url": dados.get("html_url", ""),
                "criada_em": dados.get("created_at", ""),
            },
            "erro": None,
        }

    def listar_commits(self, limite: int = 10) -> dict[str, Any]:
        """Lista os commits mais recentes. Retorna ``{"ok", "commits", "erro"}``."""
        status, dados = self._req(
            "GET",
            f"/repos/{self.repo}/commits",
            params={"per_page": limite, "sha": self.branch_padrao},
        )
        if status != 200 or not isinstance(dados, list):
            return {"ok": False, "commits": [], "erro": self._msg_erro(status, dados)}
        commits = [
            {
                "sha": item.get("sha", ""),
                "mensagem": ((item.get("commit") or {}).get("message") or "").splitlines()[0:1],
                "autor": ((item.get("commit") or {}).get("author") or {}).get("name", ""),
                "data": ((item.get("commit") or {}).get("author") or {}).get("date", ""),
                "url": item.get("html_url", ""),
            }
            for item in dados
        ]
        # "mensagem" como string (primeira linha) para consumo simples.
        for c in commits:
            c["mensagem"] = c["mensagem"][0] if c["mensagem"] else ""
        return {"ok": True, "commits": commits, "erro": None}

    def obter_diff_commit(self, sha: str) -> dict[str, Any]:
        """Obtém o diff de um commit (Accept: application/vnd.github.diff)."""
        status, dados = self._req(
            "GET",
            f"/repos/{self.repo}/commits/{sha}",
            aceitar="application/vnd.github.diff",
        )
        if status != 200 or not isinstance(dados, str):
            return {"ok": False, "diff": "", "erro": self._msg_erro(status, dados)}
        return {"ok": True, "diff": dados, "erro": None}

    # ------------------------------------------------------------------
    # Escrita (exigem token)
    # ------------------------------------------------------------------
    def criar_branch(
        self, nome: str, a_partir_de: str = "main"
    ) -> dict[str, Any]:
        """Cria uma branch a partir de ``a_partir_de``.

        Retorna ``{"ok", "branch", "sha_base", "erro"}``.
        """
        sem_token = self._exige_token()
        if sem_token:
            return {**sem_token, "branch": nome, "sha_base": ""}
        status, dados = self._req(
            "GET", f"/repos/{self.repo}/git/ref/heads/{a_partir_de}"
        )
        if status != 200 or not isinstance(dados, dict):
            return {
                "ok": False,
                "branch": nome,
                "sha_base": "",
                "erro": self._msg_erro(status, dados),
            }
        sha_base = ((dados.get("object") or {}).get("sha") or "")
        if not sha_base:
            return {
                "ok": False,
                "branch": nome,
                "sha_base": "",
                "erro": "sha da branch base nao encontrado",
            }
        status, dados = self._req(
            "POST",
            f"/repos/{self.repo}/git/refs",
            json={"ref": f"refs/heads/{nome}", "sha": sha_base},
        )
        if status not in (200, 201) or not isinstance(dados, dict):
            return {
                "ok": False,
                "branch": nome,
                "sha_base": sha_base,
                "erro": self._msg_erro(status, dados),
            }
        return {"ok": True, "branch": nome, "sha_base": sha_base, "erro": None}

    def enviar_arquivo(
        self,
        path: str,
        conteudo: str,
        mensagem: str,
        branch: str,
        sha_anterior: Optional[str] = None,
    ) -> dict[str, Any]:
        """Cria ou atualiza um arquivo na branch (PUT contents).

        Se ``sha_anterior`` for None e o arquivo já existir, o sha é
        lido antes (``ler_arquivo`` na mesma branch) para não sobrescrever
        às cegas. Retorna ``{"ok", "commit_sha", "erro"}``.
        """
        sem_token = self._exige_token()
        if sem_token:
            return {**sem_token, "commit_sha": None}
        sha = sha_anterior
        if sha is None:
            lido = self.ler_arquivo(path, ref=branch)
            if lido["ok"]:
                sha = lido["sha"]
        corpo: dict[str, Any] = {
            "message": mensagem,
            "content": base64.b64encode(conteudo.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            corpo["sha"] = sha
        status, dados = self._req(
            "PUT", f"/repos/{self.repo}/contents/{path}", json=corpo
        )
        if status not in (200, 201) or not isinstance(dados, dict):
            return {
                "ok": False,
                "commit_sha": None,
                "erro": self._msg_erro(status, dados),
            }
        commit_sha = ((dados.get("commit") or {}).get("sha") or None)
        return {"ok": True, "commit_sha": commit_sha, "erro": None}

    def criar_commit(
        self, arquivos: list[dict[str, Any]], mensagem: str, branch: str
    ) -> dict[str, Any]:
        """Aplica vários arquivos em sequência na branch (um PUT por arquivo).

        Cada item de ``arquivos`` segue o esquema da proposta:
        ``{"path", "conteudo", "sha_anterior" (opcional)}``. É sequencial
        e idempotente por sha: reenviar o mesmo conteúdo com o mesmo
        ``sha_anterior`` não cria commit novo vazio (a API rejeita
        conteúdo idêntico). Retorna ``{"ok", "arquivos_aplicados",
        "falhas", "commit_sha"}``; ``ok`` é False se alguma falha ocorrer
        (os arquivos já aplicados permanecem aplicados).
        """
        sem_token = self._exige_token()
        if sem_token:
            return {
                **sem_token,
                "arquivos_aplicados": [],
                "falhas": [
                    {"path": a.get("path", ""), "erro": ERRO_TOKEN_AUSENTE}
                    for a in arquivos
                ],
                "commit_sha": None,
            }
        aplicados: list[str] = []
        falhas: list[dict[str, str]] = []
        ultimo_commit: Optional[str] = None
        for arq in arquivos:
            res = self.enviar_arquivo(
                path=arq["path"],
                conteudo=arq["conteudo"],
                mensagem=mensagem,
                branch=branch,
                sha_anterior=arq.get("sha_anterior"),
            )
            if res["ok"]:
                aplicados.append(arq["path"])
                ultimo_commit = res["commit_sha"] or ultimo_commit
            else:
                falhas.append(
                    {"path": arq["path"], "erro": res.get("erro", "erro desconhecido")}
                )
        return {
            "ok": len(falhas) == 0,
            "arquivos_aplicados": aplicados,
            "falhas": falhas,
            "commit_sha": ultimo_commit,
        }

    def criar_pull_request(
        self, titulo: str, corpo: str, head: str, base: str = "main"
    ) -> dict[str, Any]:
        """Abre um PR de ``head`` para ``base``. Retorna ``{"ok", "url", "numero", "erro"}``."""
        sem_token = self._exige_token()
        if sem_token:
            return {**sem_token, "url": "", "numero": None}
        status, dados = self._req(
            "POST",
            f"/repos/{self.repo}/pulls",
            json={"title": titulo, "body": corpo, "head": head, "base": base},
        )
        if status not in (200, 201) or not isinstance(dados, dict):
            return {
                "ok": False,
                "url": "",
                "numero": None,
                "erro": self._msg_erro(status, dados),
            }
        return {
            "ok": True,
            "url": dados.get("html_url", ""),
            "numero": dados.get("number"),
            "erro": None,
        }

    def fazer_backup(
        self, arquivos: list[str], branch: str = "main"
    ) -> dict[str, Any]:
        """Cria a branch ``backup/<id>`` a partir da main e mapeia path->sha.

        O orquestrador chama isso antes de alterar qualquer coisa: o mapa
        de shas permite reverter cada arquivo ao estado anterior.
        Retorna ``{"ok", "id", "branch", "shas", "falhas", "erro"}``.
        """
        sem_token = self._exige_token()
        if sem_token:
            return {
                **sem_token,
                "id": "",
                "branch": "",
                "shas": {},
                "falhas": [],
            }
        backup_id = _agora_id("BK")
        branch_backup = f"backup/{backup_id}"
        criada = self.criar_branch(branch_backup, a_partir_de=branch)
        if not criada["ok"]:
            return {
                "ok": False,
                "id": backup_id,
                "branch": branch_backup,
                "shas": {},
                "falhas": [],
                "erro": criada.get("erro", "falha ao criar branch de backup"),
            }
        shas: dict[str, str] = {}
        falhas: list[dict[str, str]] = []
        for path in arquivos:
            lido = self.ler_arquivo(path, ref=branch)
            if lido["ok"]:
                shas[path] = lido["sha"]
            else:
                falhas.append(
                    {"path": path, "erro": lido.get("erro", "arquivo nao encontrado")}
                )
        return {
            "ok": len(falhas) == 0,
            "id": backup_id,
            "branch": branch_backup,
            "shas": shas,
            "falhas": falhas,
            "erro": None,
        }


# ----------------------------------------------------------------------
# Testes sem rede e sem segredos (python3 agente_github.py)
# ----------------------------------------------------------------------
if __name__ == "__main__":
    from unittest import mock

    class _RespostaFalsa:
        """Resposta mínima compatível com o que _req usa de requests."""

        def __init__(self, status: int, dados: Any = None, texto: str = "") -> None:
            self.status_code = status
            self._dados = dados
            self.text = texto or (json.dumps(dados) if dados is not None else "")

        def json(self) -> Any:
            if self._dados is None:
                raise ValueError("sem json")
            return self._dados

    def _b64(texto: str) -> str:
        return base64.b64encode(texto.encode("utf-8")).decode("ascii")

    resultados: list[tuple[str, bool, str]] = []

    def _caso(nome: str, passou: bool, detalhe: str = "") -> None:
        resultados.append((nome, passou, detalhe))
        print(f"{'PASS' if passou else 'FAIL'}  {nome}" + (f" — {detalhe}" if detalhe else ""))

    # 1) ler_arquivo OK com conteúdo base64 (mock de requests.request).
    def _mock_ler(method: str, url: str, **kw: Any) -> _RespostaFalsa:
        return _RespostaFalsa(
            200, {"content": _b64("ola zeus\n"), "sha": "sha123", "encoding": "base64"}
        )

    with mock.patch("requests.request", side_effect=_mock_ler):
        cli = GitHubClient(token="tok-falso-de-teste")
        res = cli.ler_arquivo("app.py")
        _caso(
            "ler_arquivo OK (base64)",
            res["ok"] and res["conteudo"] == "ola zeus\n" and res["sha"] == "sha123",
            f"conteudo={res['conteudo']!r}",
        )

    # 2) buscar_no_codigo em fallback local (sem token): árvore + .py pequeno.
    def _mock_busca(method: str, url: str, **kw: Any) -> _RespostaFalsa:
        if "/git/trees/" in url:
            return _RespostaFalsa(
                200,
                {
                    "tree": [
                        {"path": "app.py", "type": "blob", "size": 100},
                        {"path": "grande.py", "type": "blob", "size": 300 * 1024},
                        {"path": "notas.txt", "type": "blob", "size": 50},
                    ],
                    "truncated": False,
                },
            )
        if "/contents/app.py" in url:
            return _RespostaFalsa(
                200, {"content": _b64("x = 1\n# termo MAGICO aqui\n"), "sha": "s1"}
            )
        return _RespostaFalsa(404, {"message": "Not Found"})

    with mock.patch.dict(os.environ, {}, clear=True), mock.patch(
        "requests.request", side_effect=_mock_busca
    ) as req_mock:
        cli = GitHubClient()  # sem token -> fallback local
        achados = cli.buscar_no_codigo("MAGICO")
        _caso(
            "buscar_no_codigo fallback local",
            len(achados) == 1
            and achados[0]["path"] == "app.py"
            and achados[0]["linha"] == 2
            and "MAGICO" in achados[0]["trecho"],
            f"achados={achados}",
        )
        _caso(
            "fallback respeita limite de tamanho (grande.py ignorado)",
            all(a["path"] != "grande.py" for a in achados),
        )

    # 3) enviar_arquivo sem token: erro imediato, sem tentar rede.
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch(
        "requests.request"
    ) as req_mock:
        cli = GitHubClient()
        res = cli.enviar_arquivo("app.py", "novo", "msg", "zeus-evolucao/X")
        _caso(
            "enviar_arquivo sem token retorna erro",
            res == {"ok": False, "erro": "token ausente", "commit_sha": None},
            f"res={res}",
        )
        _caso(
            "enviar_arquivo sem token nao chama rede",
            req_mock.call_count == 0,
            f"chamadas={req_mock.call_count}",
        )

    # 4) criar_branch com mock (GET ref da base + POST refs).
    def _mock_branch(method: str, url: str, **kw: Any) -> _RespostaFalsa:
        if method == "GET" and "/git/ref/heads/main" in url:
            return _RespostaFalsa(200, {"object": {"sha": "base-sha-abc"}})
        if method == "POST" and url.endswith("/git/refs"):
            corpo = kw.get("json", {})
            ok_ref = corpo.get("ref") == "refs/heads/zeus-evolucao/EV-TESTE"
            ok_sha = corpo.get("sha") == "base-sha-abc"
            return _RespostaFalsa(
                201 if (ok_ref and ok_sha) else 422,
                {"ref": "refs/heads/zeus-evolucao/EV-TESTE"},
            )
        return _RespostaFalsa(404, {"message": "Not Found"})

    with mock.patch("requests.request", side_effect=_mock_branch):
        cli = GitHubClient(token="tok-falso-de-teste")
        res = cli.criar_branch("zeus-evolucao/EV-TESTE", a_partir_de="main")
        _caso(
            "criar_branch com mock",
            res["ok"] and res["branch"] == "zeus-evolucao/EV-TESTE" and res["sha_base"] == "base-sha-abc",
            f"res={res}",
        )

    # 5) _req nunca vaza o token em erro de rede.
    def _mock_falha(method: str, url: str, **kw: Any) -> _RespostaFalsa:
        raise requests.ConnectionError("falha de conexao simulada")

    with mock.patch("requests.request", side_effect=_mock_falha):
        cli = GitHubClient(token="tok-falso-de-teste")
        status, dados = cli._req("GET", "/repos/x/y")
        _caso(
            "erro de rede nao vaza token",
            status == 0 and "tok-falso-de-teste" not in str(dados),
            f"dados={dados}",
        )

    # 6) Cliente sem token nasce em modo somente leitura pública.
    with mock.patch.dict(os.environ, {}, clear=True):
        cli = GitHubClient()
        _caso(
            "sem token -> somente_leitura",
            cli.somente_leitura is True and cli.token is None,
        )

    total = len(resultados)
    passados = sum(1 for _, ok, _ in resultados if ok)
    print(f"\n{passados}/{total} casos passaram.")
    sys.exit(0 if passados == total else 1)
