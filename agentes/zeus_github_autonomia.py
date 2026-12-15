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
    from zeus_github_cliente import ClienteGitHub, GitHubErro import ClienteGitHub, GitHubErro) or None
FROM = None
