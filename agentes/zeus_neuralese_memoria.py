# -*- coding: utf-8 -*-
"""Etapa 1 do checklist do Zeus autonomo: memoria em Neuralese.

Fatia 1a (Buffy 15/12): toda licao da equipe vira linha Neuralese
L=(erro->causa->regra->prova) com:
- teto de tamanho por campo (LIMITE_CAMPO): texto bruto nao inunda
  o cofre, a licao cabe no contexto e no orcamento;
- dedupe por chave exata (erro+causa+regra apos compactar): uma
  repeticao nao e gravada duas vezes; textos ou regras distintas ficam separados;
- ler de volta antes de decidir: so devolve ok=True se a licao foi
  gravada e relida por ID com prova real (ok=True fonte=r2|b2 id=LC-...);
- leitura para decisao (contexto_licoes): busca por tema (R2 primeiro)
  e devolve as linhas Neuralese, sem LLM.

Usa o caminho real do cofre: zeus_neuralese + zeus_licoes +
adaptadores. Nada de arquivo local, nada de id inventado.
Trade intocado: este modulo nao le nem escreve nada do trader.
"""
import hashlib
import json

try:
    from agentes.zeus_adaptadores_licoes import criar_adaptadores
    from agentes.zeus_licoes import (buscar_licao_por_id,
                                     listar_licoes_r2_primeiro,
                                     consultar_licoes_r2_primeiro)
    from agentes.zeus_neuralese import (buscar_licao_neuralese, codificar,
                                        registrar_licao_neuralese)
except Exception:  # execucao direta dentro de agentes/
    from zeus_adaptadores_licoes import criar_adaptadores  # type: ignore
    from zeus_licoes import (buscar_licao_por_id,  # type: ignore
                             listar_licoes_r2_primeiro,
                             consultar_licoes_r2_primeiro)
    from zeus_neuralese import (buscar_licao_neuralese,  # type: ignore
                                codificar, registrar_licao_neuralese)

LIMITE_CAMPO = 160          # chars por campo (erro/causa/regra)
LIMITE_BUSCA = 200          # licoes olhadas no dedupe


def compactar(texto, limite=LIMITE_CAMPO):
    """Uma linha curta sem colidir quando o texto ultrapassa o limite.

    Campos longos recebem um sufixo derivado do texto completo. Sem
    isso, dois erros que diferem apenas depois do corte viram a mesma
    chave de dedupe e uma lição pode apagar a outra.
    """
    t = " ".join(str(texto or "").split())
    if limite < 8:
        limite = 8
    if len(t) <= limite:
        return t
    digest_len = min(12, limite - 2)
    sufixo = "…" + hashlib.sha256(t.encode("utf-8")).hexdigest()[:digest_len]
    return t[:limite - len(sufixo)].rstrip() + sufixo


def chave_licao(erro, causa, regra=""):
    """Identidade exata da licao, incluindo a regra que ela ensina."""
    return json.dumps([str(erro or ""), str(causa or ""), str(regra or "")],
                      ensure_ascii=False, separators=(",", ":"))


def _chave_da_licao(licao):
    licao = licao or {}
    return chave_licao(licao.get("problema"), licao.get("causa_raiz"),
                       licao.get("regra_preventiva"))


def _falha(erro, duplicada=False, licao_id=None):
    return {"ok": False, "duplicada": duplicada, "id": licao_id,
            "fonte": None, "erro": str(erro), "neuralese": None}


def registrar_licao_equipe(b2_baixar, b2_salvar, erro, causa, regra,
                           b2_listar=None, espelho=None, getenv=None,
                           origem="equipe-zeus"):
    """Registra a licao no cofre em Neuralese, com dedupe e teto.

    Devolve {"ok", "duplicada", "id", "fonte", "erro", "neuralese"}.
    duplicada=True: ja existia licao com a mesma chave; a linha
    Neuralese e a da licao existente, relida por ID (prova real).
    ok=True so com gravacao + releitura; nunca inventa id.
    """
    e, c, r = compactar(erro), compactar(causa), compactar(regra)
    if not e or not c or not r:
        return _falha("campo vazio depois de compactar")
    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falha("b2_baixar/b2_salvar do bot nao injetados")
    chave = chave_licao(e, c, r)
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar, espelho=espelho,
            getenv=getenv)
        licoes = listar_licoes_r2_primeiro(
            r2_get=adaptadores["r2_get"], b2_get=adaptadores["b2_get"],
            n=LIMITE_BUSCA)
    except Exception as exc:
        return _falha("nao consegui ler a memoria para dedupe: %s" % exc)
    for licao in licoes or []:
        if _chave_da_licao(licao) == chave:
            antiga = buscar_licao_neuralese(
                b2_baixar, b2_salvar, licao.get("id"),
                b2_listar=b2_listar, espelho=espelho, getenv=getenv)
            if not antiga.get("ok"):
                return _falha("dedupe achou %s mas nao releu: %s"
                              % (licao.get("id"), antiga.get("erro")),
                              duplicada=True, licao_id=licao.get("id"))
            return {"ok": True, "duplicada": True, "id": antiga["id"],
                    "fonte": antiga.get("fonte"),
                    "erro": None, "neuralese": antiga["neuralese"]}
    novo = registrar_licao_neuralese(
        b2_baixar, b2_salvar, e, c, r, b2_listar=b2_listar,
        espelho=espelho, getenv=getenv, origem=origem)
    if not novo.get("ok"):
        return _falha(novo.get("erro") or "registrar nao confirmou",
                      licao_id=novo.get("id"))
    relida = buscar_licao_neuralese(
        b2_baixar, b2_salvar, novo.get("id"), b2_listar=b2_listar,
        espelho=espelho, getenv=getenv)
    if not relida.get("ok") or relida.get("neuralese") != novo.get("neuralese"):
        return _falha("releitura divergiu da linha gravada",
                      licao_id=novo.get("id"))
    return {"ok": True, "duplicada": False, "id": novo["id"],
            "fonte": novo.get("fonte"), "erro": None,
            "neuralese": novo["neuralese"]}


def contexto_licoes(b2_baixar, b2_salvar, tema, b2_listar=None,
                    espelho=None, getenv=None, n=3):
    """Licoes do tema em Neuralese para ler antes de decidir.

    Busca por relevancia (R2 primeiro, sem LLM) e reconfere cada uma
    por ID para montar a linha com a prova real. Devolve lista de
    linhas L=(...); falha ou vazio = [].
    """
    if not callable(b2_baixar) or not callable(b2_salvar):
        return []
    if not str(tema or "").strip():
        return []
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar, espelho=espelho,
            getenv=getenv)
        achadas = consultar_licoes_r2_primeiro(
            tema, r2_get=adaptadores["r2_get"],
            b2_get=adaptadores["b2_get"], n=n) or []
        linhas = []
        for licao in achadas:
            lida, fonte = buscar_licao_por_id(
                licao.get("id"), r2_get=adaptadores["r2_get"],
                b2_get=adaptadores["b2_get"])
            if not lida or not fonte:
                continue
            prova = "ok=True fonte=%s id=%s" % (fonte, lida.get("id"))
            try:
                linhas.append(codificar(lida.get("problema"),
                                        lida.get("causa_raiz"),
                                        lida.get("regra_preventiva"), prova))
            except ValueError:
                continue
        return linhas
    except Exception:
        return []
