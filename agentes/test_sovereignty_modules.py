#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Valida os 4 módulos de soberania do Zeus, isoladamente.

Uso:
    python3 agentes/test_sovereignty_modules.py

Roda a suíte própria de cada módulo (a mesma do ``__main__`` de cada
um) e imprime a matriz honesta do ambiente com ``verificar_ambiente``.

Saída 0 quando as 4 suítes passam. O ambiente NÃO reprova o teste:
nos hosts atuais (Streamlit Cloud / bot-hosting.net) Ollama, Docker e
Playwright estão ausentes — é o estado esperado, e os módulos degradam
com elegância (probe em cache, subprocesso restrito, caminho Tor).
O que este script garante é que a ausência seja detectada rápido e
nunca quebre o chat, o trade ou o portão CONFIRMAR.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def verificar_ambiente():
    """Informa o que existe (ou não) neste host. Só informa, nunca levanta.

    Devolve um dict com chaves legíveis:
    {"ollama": bool, "docker": bool, "playwright": bool,
     "detalhe": {nome: texto}}.
    """
    detalhe = {}
    try:
        import llm_local_fallback as _local
        _ollama = bool(_local.ollama_disponivel())
        detalhe["ollama"] = ("Ollama respondendo em %s"
                             % _local._base_url()) if _ollama else \
                            "sem servidor Ollama neste host"
    except Exception as exc:  # noqa: BLE001 - ambiente informa, nao quebra
        _ollama = False
        detalhe["ollama"] = "llm_local_fallback indisponível: %s" % exc
    try:
        import sandbox_executor as _sb
        _docker = bool(_sb.docker_disponivel())
        detalhe["docker"] = "Docker disponível" if _docker else \
                            "sem Docker neste host (via subprocesso restrito)"
    except Exception as exc:  # noqa: BLE001 - ambiente informa, nao quebra
        _docker = False
        detalhe["docker"] = "sandbox_executor indisponível: %s" % exc
    try:
        import playwright  # noqa: F401 - só checa presença
        _playwright = True
        detalhe["playwright"] = "Playwright instalado"
    except Exception:
        _playwright = False
        detalhe["playwright"] = ("sem Playwright neste host "
                                 "(fallback requests/Tor)")
    return {"ollama": _ollama, "docker": _docker, "playwright": _playwright,
            "detalhe": detalhe}


def _rodar_lista(nome, testes):
    """Roda uma lista [(nome, fn)] no padrão dos __main__ dos módulos."""
    passes = 0
    falhas = []
    for _nome, _fn in testes:
        try:
            _fn()
            passes += 1
        except Exception as exc:  # noqa: BLE001 - teste relata e segue
            falhas.append(_nome)
            print("FAIL %s.%s: %s" % (nome, _nome, exc))
    print("%s: %d/%d PASS%s" % (nome, passes, passes + len(falhas),
                                ("; FALHAS: " + ", ".join(falhas))
                                if falhas else ""))
    return passes, falhas


def main():
    """Roda as 4 suítes + matriz do ambiente. Devolve 0 se tudo passar."""
    total_falhas = []
    try:
        import llm_local_fallback as _local
        _, _f = _rodar_lista("llm_local_fallback", _local._testes())
        total_falhas += ["llm_local_fallback:" + f for f in _f]
    except Exception as exc:  # noqa: BLE001 - modulo ausente vira falha
        total_falhas.append("llm_local_fallback: import falhou: %s" % exc)
        print("FAIL llm_local_fallback: import falhou: %s" % exc)
    try:
        import sandbox_executor as _sb
        _, _f = _rodar_lista("sandbox_executor", _sb._testes())
        total_falhas += ["sandbox_executor:" + f for f in _f]
    except Exception as exc:  # noqa: BLE001 - modulo ausente vira falha
        total_falhas.append("sandbox_executor: import falhou: %s" % exc)
        print("FAIL sandbox_executor: import falhou: %s" % exc)
    for _nome, _mod in (("autonomous_browser", "autonomous_browser"),
                        ("mission_orchestrator", "mission_orchestrator")):
        try:
            _m = __import__(_mod)
            _rc = _m._rodar_testes()
            if _rc != 0:
                total_falhas.append("%s: _rodar_testes retornou %s"
                                    % (_nome, _rc))
        except Exception as exc:  # noqa: BLE001 - modulo ausente vira falha
            total_falhas.append("%s: import/teste falhou: %s" % (_nome, exc))
            print("FAIL %s: %s" % (_nome, exc))

    print("")
    print("== ambiente neste host ==")
    _amb = verificar_ambiente()
    for _chave in ("ollama", "docker", "playwright"):
        _sim = "SIM" if _amb[_chave] else "NAO"
        print("  %-10s %s — %s" % (_chave, _sim, _amb["detalhe"][_chave]))
    print("  (ausencia aqui e o estado esperado no Streamlit Cloud e no")
    print("   bot-hosting.net; os modulos degradam com elegancia.)")

    print("")
    if total_falhas:
        print("test_sovereignty_modules: FALHOU (%d falha(s)): %s"
              % (len(total_falhas), "; ".join(total_falhas)))
        return 1
    print("test_sovereignty_modules: TODAS AS SUITES PASSARAM")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
