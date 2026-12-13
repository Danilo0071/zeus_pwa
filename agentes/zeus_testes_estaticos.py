"""Testes estáticos permitidos para proposta do Zeus.

NUNCA executa o código proposto: só ast.parse + compile() (sem exec),
varredura de padrões proibidos e limites. Harness mock de verdade roda
fora daqui (Muse/CI); aqui o teto é análise estática com timeout
implícito pelo limite de tamanho.
"""
from __future__ import annotations

import ast
import re

MAX_ARQUIVOS = 6
MAX_BYTES_ARQUIVO = 1_500_000      # bot/app integrais têm ~1 MB
MAX_BYTES_TOTAL = 3_000_000

# Caminhos que a autonomia nunca toca.
CAMINHO_PROIBIDO = re.compile(
    r"(^|/)(\.env|.*segredo.*|.*secret.*|.*token.*|.*credencia.*|"
    r"ponte_muse/.*|\.github/workflows/.*|.*trader.*|.*trade.*|"
    r"agentes/zeus_(ponte|vigia|sentimento).*)$", re.IGNORECASE)
CAMINHO_PERMITIDO = re.compile(
    r"^(agentes/[a-z0-9_]+\.py|app\.py|bot_telegram_loop\.py|"
    r"tests/[a-z0-9_]+\.py|docs/[a-z0-9_./-]+\.md)$")

# Padrões que reprovam a proposta na análise estática.
PADROES_PROIBIDOS = [
    (re.compile(r"\beval\s*\(|\bexec\s*\(|__import__\s*\("), "execução dinâmica"),
    (re.compile(r"\bsubprocess\b|\bos\.system\b|\bos\.popen\b"), "shell"),
    (re.compile(r"\bsocket\b|\bparamiko\b"), "rede crua/ssh"),
    (re.compile(r"ZEUS_GITHUB_TOKEN|GITHUB_TOKEN|TELEGRAM_BOT_TOKEN|"
                r"BINANCE.*(KEY|SECRET)"), "leitura de segredo"),
    (re.compile(r"demo\s*=\s*False|kill.?switch\s*=\s*False|"
                r"loss_cap|cap_usdt\s*="), "trava de trade"),
]


def validar_caminhos(arquivos: dict[str, bytes]) -> list[str]:
    erros = []
    if not arquivos:
        return ["proposta sem arquivos"]
    if len(arquivos) > MAX_ARQUIVOS:
        erros.append(f"arquivos demais: {len(arquivos)} > {MAX_ARQUIVOS}")
    total = 0
    for caminho, conteudo in arquivos.items():
        total += len(conteudo)
        if len(conteudo) > MAX_BYTES_ARQUIVO:
            erros.append(f"{caminho}: {len(conteudo)} bytes > teto")
        if ".." in caminho or caminho.startswith("/"):
            erros.append(f"{caminho}: caminho inválido")
        elif CAMINHO_PROIBIDO.search(caminho):
            erros.append(f"{caminho}: caminho proibido (segredo/trade/ponte/CI)")
        elif not CAMINHO_PERMITIDO.match(caminho):
            erros.append(f"{caminho}: fora da allowlist de caminhos")
    if total > MAX_BYTES_TOTAL:
        erros.append(f"total {total} bytes > teto {MAX_BYTES_TOTAL}")
    return erros


def testar_estatico(arquivos: dict[str, bytes]) -> dict:
    """Retorna {ok, erros, avisos, por_arquivo}. Não executa nada."""
    erros = validar_caminhos(arquivos)
    por_arquivo = {}
    for caminho, conteudo in arquivos.items():
        info = {"bytes": len(conteudo), "ok": True}
        if caminho.endswith(".py"):
            try:
                texto = conteudo.decode("utf-8")
            except UnicodeDecodeError:
                erros.append(f"{caminho}: não é UTF-8")
                info["ok"] = False
                por_arquivo[caminho] = info
                continue
            try:
                arvore = ast.parse(texto, filename=caminho)
                compile(arvore, caminho, "exec")  # compila, NÃO executa
                info["funcoes"] = sum(
                    isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for n in ast.walk(arvore))
            except SyntaxError as e:
                erros.append(f"{caminho}: sintaxe linha {e.lineno}: {e.msg}")
                info["ok"] = False
            # Padrões proibidos só em módulo novo (agentes/): app.py e
            # bot_telegram_loop.py integrais já contêm esses nomes no
            # código vigente — neles vale sintaxe + diff conferido no PR.
            for padrao, rotulo in PADROES_PROIBIDOS:
                if padrao.search(texto) and caminho.startswith("agentes/"):
                    erros.append(f"{caminho}: padrão proibido ({rotulo})")
                    info["ok"] = False
        por_arquivo[caminho] = info
    return {"ok": not erros, "erros": erros, "por_arquivo": por_arquivo}
