# -*- coding: utf-8 -*-
"""Neuralese das lições — codec corrigido + ligação real (substitui
os PRs #248–#251, reprovados).

Formato único da equipe:
    L=(erro→causa→regra→prova)
    prova = "ok=True fonte=r2|b2 id=LC-AAAAMMDD-HHMMSS-XXXX"

Erros dos PRs reprovados que este módulo NÃO repete:
- codificador aceitando campo vazio e prova qualquer (#248):
  aqui campo vazio/só espaços e prova fora do formato real
  levantam ValueError — sem prova real, não existe L.
- decoder aceitando escape final/desconhecido e desescapando
  2x, corrompendo literal como ``\\|`` (#248): aqui escape é
  de passagem única, caractere a caractere; escape desconhecido
  ou barra no fim levantam ValueError; ``\\|`` literal sobrevive
  ida e volta intacto.
- persistência local falsa com UUID inventado e handler real
  esvaziado (#251): aqui NADA grava local e NENHUM id é
  inventado. Registrar passa pelo handler REAL
  (``zeus_handler_persistencia.handler_registrar_licao``, PR
  #243) com as funções do bot injetadas; buscar relê por ID
  (``zeus_licoes.buscar_licao_por_id``, R2 primeiro) com
  adaptadores recriados. ok=True só com gravação + releitura
  conferindo — falha é ok=False com o erro exato.

Mapeamento lição <-> campos reais de ``zeus_licoes``:
    problema        = erro    (token compacto)
    causa_raiz      = causa   (token compacto)
    regra_preventiva= regra   (token compacto)
    solucao_aplicada= "L=(erro→causa→regra→prova)" sem a prova
                      (a prova só existe depois de gravar+reler;
                      quem olhar no B2/R2 vê Neuralese)
A linha L completa, com prova real, é montada do retorno do
handler e reconstruída igual na busca por ID — é assim que o
Zeus busca da memória na linguagem da equipe e usa sem lembrete.

Trade intocado: este módulo não lê nem escreve nada do trader.
Nenhum segredo novo: só funções injetadas de quem chama.
"""

import re

try:
    from agentes.zeus_adaptadores_licoes import criar_adaptadores
    from agentes.zeus_handler_persistencia import (
        formatar_prova, handler_registrar_licao)
    from agentes.zeus_licoes import buscar_licao_por_id
except Exception:  # execução direta dentro de agentes/
    from zeus_adaptadores_licoes import criar_adaptadores  # type: ignore
    from zeus_handler_persistencia import (  # type: ignore
        formatar_prova, handler_registrar_licao)
    from zeus_licoes import buscar_licao_por_id  # type: ignore

_SEPARADOR = "→"
_PREFIXO = "L=("
_SUFIXO = ")"

# Escape de passagem única. Só estes caracteres escapam; qualquer
# outro depois de "\\" é erro (nada de aceitar escape inventado).
_ESCAPES = {
    "\\": "\\\\",
    _SEPARADOR: "\\" + _SEPARADOR,
    "(": "\\(",
    ")": "\\)",
    "\n": "\\n",
    "\r": "\\r",
}
_DESESCAPES = {v[1]: k for k, v in _ESCAPES.items()}

# Prova real: exatamente o formato de formatar_prova() do handler.
_RE_PROVA = re.compile(
    r"^ok=True fonte=(r2|b2) id=(LC-\d{8}-\d{6}-[0-9A-F]{4})$")

_CAMPOS = ("erro", "causa", "regra", "prova")


def _validar_campo(nome, valor):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError("campo %s vazio" % nome)
    return valor.strip()


def _validar_prova(prova):
    prova = _validar_campo("prova", prova)
    if not _RE_PROVA.match(prova):
        raise ValueError(
            "prova fora do formato real "
            "'ok=True fonte=r2|b2 id=LC-...': %r" % prova)
    return prova


def _escapar(texto):
    return "".join(_ESCAPES.get(c, c) for c in texto)


def codificar(erro, causa, regra, prova):
    """Monta ``L=(erro→causa→regra→prova)`` validando tudo.

    Campo vazio ou prova fora do formato real -> ValueError.
    Sem prova de gravação+releitura, não existe lição Neuralese.
    """
    partes = [_validar_campo("erro", erro),
              _validar_campo("causa", causa),
              _validar_campo("regra", regra),
              _validar_prova(prova)]
    return _PREFIXO + _SEPARADOR.join(
        _escapar(p) for p in partes) + _SUFIXO


def decodificar(linha):
    """Desmonta a linha L. Devolve dict erro/causa/regra/prova.

    Passagem única: separador escapado não separa, ``\\|``
    literal volta ``\\|``, escape desconhecido/final é erro.
    """
    if not isinstance(linha, str):
        raise ValueError("linha Neuralese nao e texto")
    linha = linha.strip()
    if not linha.startswith(_PREFIXO) or not linha.endswith(_SUFIXO):
        raise ValueError("linha fora do formato L=(...): %r" % linha)
    corpo = linha[len(_PREFIXO):-len(_SUFIXO)]
    campos, atual, i = [], [], 0
    while i < len(corpo):
        c = corpo[i]
        if c == "\\":
            if i + 1 >= len(corpo):
                raise ValueError("escape final sem caractere")
            seguinte = corpo[i + 1]
            if seguinte not in _DESESCAPES:
                raise ValueError("escape desconhecido: \\%s" % seguinte)
            atual.append(_DESESCAPES[seguinte])
            i += 2
        elif c == _SEPARADOR:
            campos.append("".join(atual))
            atual = []
            i += 1
        elif c in "()":
            raise ValueError("parentese sem escape dentro de L=(...)")
        else:
            atual.append(c)
            i += 1
    campos.append("".join(atual))
    if len(campos) != 4:
        raise ValueError(
            "L precisa de 4 campos erro→causa→regra→prova, "
            "veio %d" % len(campos))
    resultado = {nome: _validar_campo(nome, valor)
                 for nome, valor in zip(_CAMPOS, campos)}
    resultado["prova"] = _validar_prova(resultado["prova"])
    return resultado


def _falha(erro, licao_id=None, fonte=None):
    return {"ok": False, "id": licao_id, "fonte": fonte,
            "erro": str(erro), "licao": None, "neuralese": None}


def registrar_licao_neuralese(b2_baixar, b2_salvar, erro, causa,
                              regra, b2_listar=None, espelho=None,
                              getenv=None, origem="equipe-zeus"):
    """Grava a lição em Neuralese pelo handler REAL e prova.

    Devolve {"ok", "id", "fonte", "erro", "licao", "neuralese"}.
    ``neuralese`` é a linha L completa com a prova real do
    handler; ok=False nunca traz linha nem id inventado.
    """
    try:
        erro = _validar_campo("erro", erro)
        causa = _validar_campo("causa", causa)
        regra = _validar_campo("regra", regra)
    except ValueError as exc:
        return _falha(exc)
    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falha("b2_baixar/b2_salvar do bot nao injetados")
    # No cofre fica Neuralese: tokens compactos nos campos reais
    # e a forma L (sem prova ainda) em solucao_aplicada.
    solucao = _PREFIXO + _SEPARADOR.join(
        _escapar(p) for p in (erro, causa, regra, "prova")) + _SUFIXO
    resultado = handler_registrar_licao(
        b2_baixar, b2_salvar, b2_listar,
        problema=erro, causa_raiz=causa,
        solucao_aplicada=solucao, regra_preventiva=regra,
        origem=origem, resultado="aplicada",
        espelho=espelho, getenv=getenv)
    if not resultado.get("ok"):
        return _falha(resultado.get("erro")
                      or "handler nao confirmou a prova",
                      licao_id=resultado.get("id"),
                      fonte=resultado.get("fonte"))
    prova = formatar_prova(resultado)
    try:
        linha = codificar(erro, causa, regra, prova)
    except ValueError as exc:  # prova do handler fora do formato
        return _falha("prova do handler invalida: %s" % exc,
                      licao_id=resultado.get("id"),
                      fonte=resultado.get("fonte"))
    return {"ok": True, "id": resultado["id"],
            "fonte": resultado["fonte"], "erro": None,
            "licao": resultado["licao"], "neuralese": linha}


def buscar_licao_neuralese(b2_baixar, b2_salvar, licao_id,
                           b2_listar=None, espelho=None,
                           getenv=None):
    """Busca a lição por ID na memória e devolve em Neuralese.

    Adaptadores recriados (como um restart), R2 primeiro.
    Não achou / campo divergente -> ok=False, sem inventar.
    """
    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falha("b2_baixar/b2_salvar do bot nao injetados")
    if not isinstance(licao_id, str) or not licao_id.strip():
        return _falha("id da licao vazio")
    licao_id = licao_id.strip()
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar,
            espelho=espelho, getenv=getenv)
        licao, fonte = buscar_licao_por_id(
            licao_id, r2_get=adaptadores["r2_get"],
            b2_get=adaptadores["b2_get"])
    except Exception as exc:
        return _falha("busca por ID levantou: %s" % exc,
                      licao_id=licao_id)
    if licao is None:
        return _falha("releitura nao achou o id %s" % licao_id,
                      licao_id=licao_id, fonte=fonte)
    prova = "ok=True fonte=%s id=%s" % (fonte, licao.get("id"))
    try:
        linha = codificar(licao.get("problema"),
                          licao.get("causa_raiz"),
                          licao.get("regra_preventiva"), prova)
    except ValueError as exc:
        return _falha("licao relida fora de Neuralese: %s" % exc,
                      licao_id=licao_id, fonte=fonte)
    return {"ok": True, "id": licao_id, "fonte": fonte,
            "erro": None, "licao": licao, "neuralese": linha}
