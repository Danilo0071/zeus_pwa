# -*- coding: utf-8 -*-
"""Zeus95 item 7 — gravação CAS de memória sem apagar a do outro.

Problema (main, agentes/zeus_licoes.py): ``registrar_licao`` lê a
lista uma vez e faz PUT cego da lista inteira; e
``_decodificar_lista`` devolve ``[]`` para JSON ilegível/formato
inesperado. Dois escritores (app/bot/agentes) sobre a mesma base:
o segundo PUT apaga o registro do primeiro. Existente ilegível:
o PUT apaga a memória inteira e deixa só o registro novo. O
espelho R2 (``registrar_licao_com_prova``) repete o PUT cego do
blob inteiro no R2, podendo apagar registro mais novo só do R2.

Esta fatia é o menor CAS possível sobre os contratos que já
existem (``get(chave) -> bytes|str|None`` ausente provado, ou
levanta; ``put(chave, bytes)`` grava ou levanta) — sem segredo,
sem rede, sem importar B2/R2:

1. Leitura ESTRITA: ausente provado (None) = []; qualquer outra
   coisa ilegível (JSON quebrado, formato inesperado, item que
   não é dict, item sem ``id`` str não-vazio, id duplicado)
   levanta e NADA é gravado (fail-closed).
2. Junta por ``id``: união existentes+novos, ordem e campos
   desconhecidos preservados, sem teto/truncamento (nunca dropa
   o mais antigo). Mesmo id com conteúdo diferente = conflito,
   nada grava — salvo id explicitamente autorizado a atualizar
   (o dedup problema+causa do chamador, que mantém o id).
3. Relê imediatamente antes de gravar: se outro escritor entrou
   entre a 1ª leitura e o PUT, a base nova é rejuntada (o
   registro dele entra), nunca sobrescrita.
4. Relê depois de gravar e confere que TODOS os ids da junção
   estão lá; se um PUT concorrente apagou algum, rejunta os que
   faltam e tenta de novo (até ``tentativas``). Esgotado =
   ``ok=False`` explícito, nunca sucesso fingido.
5. Idempotente: se a junção já é o que está gravado, não grava.

6. União de fontes (correção Toqi 16/12, item 7): ``unir_fontes``
   reconcilia B2 e R2 ANTES de qualquer CAS — registro que só
   existe num lado (legado só-B2 escondido pela leitura R2-first,
   ou só-R2) entra na união e é gravado nos dois. Mesmo id com
   conteúdo diferente nos dois lados = conflito e NADA grava,
   salvo o registro autoritativo desta escrita (o dedup que
   mantém o id). Fonte ilegível nem chega aqui: quem chama lê as
   duas com ``decodificar_estrito`` antes do primeiro PUT.

Limite honesto: sem PUT condicional (If-Match/ETag) nos
contratos atuais de B2/R2, não há CAS atômico de verdade — há
janela residual entre a releitura pré-PUT e o PUT. O passo 4
detecta a perda e converge por rejunção. Quem tiver PUT
condicional injeta ``put_condicional(chave, dados, esperado)``
(esperado = bytes crus da base relida, ou None se ausente;
devolve True se gravou, False se a base mudou) e aí o CAS é
atômico: base mudou -> relê, rejunta, tenta de novo.
"""

import copy
import json


class MemoriaIlegivel(Exception):
    """Existente não dá para ler com segurança: não gravar."""


class ConflitoMemoria(Exception):
    """Mesmo id, conteúdo diferente, sem autorização: não gravar."""


def _validar_registros(registros, origem):
    vistos = set()
    for reg in registros:
        if not isinstance(reg, dict):
            raise MemoriaIlegivel("%s: item nao-dict" % origem)
        rid = reg.get("id")
        if not isinstance(rid, str) or not rid.strip():
            raise MemoriaIlegivel("%s: item sem id" % origem)
        if rid in vistos:
            raise MemoriaIlegivel("%s: id duplicado %s" % (origem, rid))
        vistos.add(rid)
    return registros


def decodificar_estrito(bruto):
    """bytes/str/None -> lista de registros, ou MemoriaIlegivel.

    None = ausente PROVADO pelo contrato do get (adaptadores
    estritos já levantam quando não provam ausência). Aceita a
    lista crua e o envelope {"licoes": [...]} que o formato
    atual aceita; qualquer outro formato é ilegível, não [].
    """
    if bruto is None:
        return []
    if isinstance(bruto, (bytes, bytearray)):
        try:
            bruto = bytes(bruto).decode("utf-8")
        except Exception:
            raise MemoriaIlegivel("existente nao e utf-8")
    if not isinstance(bruto, str) or not bruto.strip():
        raise MemoriaIlegivel("existente vazio/nao-texto")
    try:
        dados = json.loads(bruto)
    except Exception:
        raise MemoriaIlegivel("existente nao e JSON")
    if isinstance(dados, dict) and isinstance(dados.get("licoes"), list):
        dados = dados["licoes"]
    if not isinstance(dados, list):
        raise MemoriaIlegivel("existente nao e lista de registros")
    return _validar_registros(dados, "existente")


def juntar_por_id(existentes, novos, ids_autorizados_atualizar=()):
    """União por id. Conflito (mesmo id, conteúdo !=) levanta.

    ``ids_autorizados_atualizar``: ids que o chamador pode
    substituir (ex.: dedup que mantém o id); todos os outros
    registros existentes saem byte a byte como entraram.
    """
    autorizados = set(ids_autorizados_atualizar or ())
    _validar_registros(list(existentes), "existente")
    _validar_registros(list(novos), "novo")
    resultado = [copy.deepcopy(r) for r in existentes]
    posicao = {r["id"]: i for i, r in enumerate(resultado)}
    for novo in novos:
        rid = novo["id"]
        if rid not in posicao:
            posicao[rid] = len(resultado)
            resultado.append(copy.deepcopy(novo))
        elif resultado[posicao[rid]] == novo:
            continue  # idempotente
        elif rid in autorizados:
            resultado[posicao[rid]] = copy.deepcopy(novo)
        else:
            raise ConflitoMemoria("id %s ja existe diferente" % rid)
    return resultado


def unir_fontes(listas, autoritativos=None):
    """União fail-closed de fontes (B2 ∪ R2) por id.

    ``listas`` na ordem de precedência de ORDEM (a 1ª fonte mantém
    a ordem; ids novos das seguintes entram no final, na ordem em
    que aparecem). Mesmo id com conteúdo idêntico = um só. Mesmo
    id com conteúdo DIFERENTE = ConflitoMemoria (nada grava),
    salvo se o id estiver em ``autoritativos`` ({id: registro}):
    aí vale o registro autoritativo — é o caso da lição desta
    escrita, cujo dedup mantém o id e atualiza os metadados; a
    versão velha do outro lado não pode barrar nem reverter a
    atualização. Registro inválido (sem id, duplicado na mesma
    fonte) = MemoriaIlegivel. Sem teto/truncamento."""
    autoritativos = dict(autoritativos or {})
    _validar_registros(list(autoritativos.values()), "autoritativo")
    resultado = []
    posicao = {}
    for lista in listas or []:
        registros = list(lista or [])
        _validar_registros(registros, "fonte")
        for reg in registros:
            rid = reg["id"]
            if rid not in posicao:
                posicao[rid] = len(resultado)
                resultado.append(copy.deepcopy(reg))
            elif resultado[posicao[rid]] == reg:
                continue
            elif rid in autoritativos:
                resultado[posicao[rid]] = copy.deepcopy(
                    autoritativos[rid])
            else:
                raise ConflitoMemoria(
                    "id %s diverge entre fontes" % rid)
    for rid, reg in autoritativos.items():
        if rid not in posicao:
            posicao[rid] = len(resultado)
            resultado.append(copy.deepcopy(reg))
        elif resultado[posicao[rid]] != reg:
            resultado[posicao[rid]] = copy.deepcopy(reg)
    return resultado


def _codificar(registros):
    return json.dumps(registros, ensure_ascii=False,
                      indent=1).encode("utf-8")


def _falha(codigo, tentativas=0):
    return {"ok": False, "gravou": False, "tentativas": tentativas,
            "total": None, "ids": [], "erro": codigo}


def gravar_cas(get, put, chave, novos, tentativas=3,
               ids_autorizados_atualizar=(), put_condicional=None):
    """Grava ``novos`` juntando com o existente, sem apagar ninguém.

    Devolve {"ok", "gravou", "tentativas", "total", "ids", "erro"}.
    ``erro`` é código genérico (sem conteúdo de registro):
    ilegivel | conflito | leitura_falhou | gravacao_falhou |
    conflito_persistente | argumento_invalido.
    Em ilegivel/conflito NENHUM put é chamado.
    """
    if not callable(get) or (put is None and put_condicional is None):
        return _falha("argumento_invalido")
    if put is not None and not callable(put):
        return _falha("argumento_invalido")
    if put_condicional is not None and not callable(put_condicional):
        return _falha("argumento_invalido")
    try:
        tentativas = int(tentativas)
        novos = [copy.deepcopy(r) for r in novos]
        _validar_registros(novos, "novo")
    except MemoriaIlegivel:
        return _falha("argumento_invalido")
    except Exception:
        return _falha("argumento_invalido")
    if tentativas < 1:
        return _falha("argumento_invalido")

    pendentes = novos  # o que ainda precisa entrar (cresce na rejunção)
    for tentativa in range(1, tentativas + 1):
        # 1) lê a base
        try:
            bruto_base = get(chave)
            base = decodificar_estrito(bruto_base)
        except MemoriaIlegivel:
            return _falha("ilegivel", tentativa)
        except Exception:
            return _falha("leitura_falhou", tentativa)
        try:
            juncao = juntar_por_id(base, pendentes,
                                   ids_autorizados_atualizar)
        except ConflitoMemoria:
            return _falha("conflito", tentativa)
        if juncao == base:
            return {"ok": True, "gravou": False,
                    "tentativas": tentativa, "total": len(base),
                    "ids": [r["id"] for r in base], "erro": None}

        # 2) relê imediatamente antes de gravar: outro escritor
        #    pode ter entrado; se entrou, rejunta sobre a base nova.
        try:
            bruto_releitura = get(chave)
            releitura = decodificar_estrito(bruto_releitura)
        except MemoriaIlegivel:
            return _falha("ilegivel", tentativa)
        except Exception:
            return _falha("leitura_falhou", tentativa)
        if releitura != base:
            try:
                juncao = juntar_por_id(releitura, pendentes,
                                       ids_autorizados_atualizar)
            except ConflitoMemoria:
                return _falha("conflito", tentativa)
            base, bruto_base = releitura, bruto_releitura
            if juncao == base:
                return {"ok": True, "gravou": False,
                        "tentativas": tentativa, "total": len(base),
                        "ids": [r["id"] for r in base], "erro": None}

        # 3) grava (condicional se houver; senão PUT da junção)
        try:
            if put_condicional is not None:
                esperado = (None if bruto_base is None
                            else bytes(bruto_base)
                            if isinstance(bruto_base, (bytes, bytearray))
                            else str(bruto_base).encode("utf-8"))
                if not put_condicional(chave, _codificar(juncao),
                                       esperado):
                    continue  # base mudou: relê e rejunta
            else:
                put(chave, _codificar(juncao))
        except Exception:
            return _falha("gravacao_falhou", tentativa)

        # 4) relê e confere: nenhum id da junção pode ter sumido
        #    (PUT concorrente por cima). Sumiu -> rejunta e repete.
        try:
            gravado = decodificar_estrito(get(chave))
        except MemoriaIlegivel:
            return _falha("ilegivel", tentativa)
        except Exception:
            return _falha("leitura_falhou", tentativa)
        ids_gravados = {r["id"] for r in gravado}
        faltantes = [r for r in juncao if r["id"] not in ids_gravados]
        # conteúdo divergente de um registro DESTA gravação também
        # é perda; registro alheio atualizado pelo dono, não.
        por_id = {r["id"]: r for r in gravado}
        ids_pendentes = {r["id"] for r in pendentes}
        faltantes += [r for r in juncao
                      if r["id"] in ids_pendentes
                      and r["id"] in por_id and por_id[r["id"]] != r]
        if not faltantes:
            return {"ok": True, "gravou": True,
                    "tentativas": tentativa, "total": len(gravado),
                    "ids": [r["id"] for r in gravado], "erro": None}
        pendentes = faltantes
    return _falha("conflito_persistente", tentativas)


def gravar_cas_etag(get_etag, put_condicional, chave, novos,
                    tentativas=5, ids_autorizados_atualizar=()):
    """CAS ATÔMICO por ETag (item 7, exigência Toqi).

    Contratos reais (R2 via zeus_r2_espelho; B2 quando o backend
    expuser o mesmo):
      get_etag(chave) -> (bruto|None, etag|None)  # None+None =
        ausente PROVADO; falha levanta (fail-closed)
      put_condicional(chave, dados, etag_esperado)
        -> ("ok", etag_novo) | ("conflito", None) |
           ("falha_409", None) | ("falha", None)
        etag_esperado None = If-None-Match: * (só cria se ausente);
        senão If-Match: <etag> (só grava se ninguém mexeu).
    Conflito (SÓ 412) NÃO é erro: relê, rejunta por id e tenta de
    novo — é isso que faz dois escritores simultâneos convergirem
    sem um apagar o outro. 409 ("falha_409") é fail-closed com
    ZERO retry: retorna na 1ª tentativa, sem reler nem repetir
    PUT (item 7, SEM AVAL 16/12). Ilegível/conflito de id:
    nenhum put.
    Devolve o mesmo dict de gravar_cas (+ "etag" final)."""
    if not callable(get_etag) or not callable(put_condicional):
        return dict(_falha("argumento_invalido"), etag=None)
    try:
        tentativas = int(tentativas)
        novos = [copy.deepcopy(r) for r in novos]
        _validar_registros(novos, "novo")
    except Exception:
        return dict(_falha("argumento_invalido"), etag=None)
    if tentativas < 1:
        return dict(_falha("argumento_invalido"), etag=None)
    for tentativa in range(1, tentativas + 1):
        try:
            bruto, etag = get_etag(chave)
            base = decodificar_estrito(bruto)
        except MemoriaIlegivel:
            return dict(_falha("ilegivel", tentativa), etag=None)
        except Exception:
            return dict(_falha("leitura_falhou", tentativa), etag=None)
        if bruto is not None and not etag:
            # Existe mas sem ETag: PUT condicional impossível e PUT
            # cego é proibido neste caminho. Fail-closed.
            return dict(_falha("sem_etag", tentativa), etag=None)
        try:
            juncao = juntar_por_id(base, novos,
                                   ids_autorizados_atualizar)
        except ConflitoMemoria:
            return dict(_falha("conflito", tentativa), etag=None)
        if juncao == base:
            return {"ok": True, "gravou": False,
                    "tentativas": tentativa, "total": len(base),
                    "ids": [r["id"] for r in base], "erro": None,
                    "etag": etag}
        try:
            estado, etag_novo = put_condicional(
                chave, _codificar(juncao), etag)
        except Exception:
            return dict(_falha("gravacao_falhou", tentativa),
                        etag=None)
        if estado == "ok":
            return {"ok": True, "gravou": True,
                    "tentativas": tentativa, "total": len(juncao),
                    "ids": [r["id"] for r in juncao], "erro": None,
                    "etag": etag_novo}
        if estado == "conflito":
            continue  # 412: outro escritor ganhou, relê e rejunta
        if estado == "falha_409":
            # 409 fail-closed: zero retry, sem reler/repetir PUT.
            return dict(_falha("falha_409", tentativa), etag=None)
        return dict(_falha("gravacao_falhou", tentativa), etag=None)
    return dict(_falha("conflito_persistente", tentativas), etag=None)
