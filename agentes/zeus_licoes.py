"""Zeus — lições aprendidas (destilação de aprendizado).

Guarda LIÇÕES destiladas das evoluções do Zeus: para cada problema
que apareceu (bug, comportamento errado, decisão que deu errado),
registra a causa raiz, a solução aplicada e a regra preventiva que
evita que o problema volte. É a memória de "o que o Zeus já
aprendeu com os próprios erros", consultada antes de evoluir de
novo — para não repetir o mesmo erro duas vezes.

NÃO confundir com ``memoria/licoes_trades.json``: aquele arquivo
é do TRADER (lições sobre operações de trading, outro formato,
outro módulo) e NÃO deve ser tocado por este módulo. Aqui a chave
é ``memoria/licoes.json`` e o formato é o da lição abaixo — os
dois arquivos vivem lado a lado no B2 sem se misturar.

Formato da lição::

    {
        "id": "LC-20261206-223000-AB12",
        "problema": "o avatar ficava preto ao trocar de opção",
        "causa_raiz": "resize2d() zerava W/H quando o iframe media 0x0",
        "solucao_aplicada": "resize2d nunca aplica tamanho inválido",
        "regra_preventiva": "nunca aplicar tamanho 0 num canvas 2D",
        "data": "2026-12-06",
        "origem": "orquestrador:EV-20261206-220000-AB12",
        "resultado": "aplicada",  # "aplicada" | "revertida" | "cancelada"
    }

Só stdlib. Nenhuma rede, nenhum segredo: o acesso ao B2 chega
por callables injetados — ``b2_get(chave)`` devolve bytes/str ou
None, ``b2_put(chave, dados_bytes)`` grava (mesmo contrato de
``zf_b2_get_v2`` / ``zf_b2_put_v2`` e de ``zeus_curiosidade.py``).
O módulo nunca importa ``boto3`` nem toca em arquivo local,
exceto pelo fallback explícito de ``caminho_local`` (só para
testes, quando ``b2_get`` e ``b2_put`` são ambos ``None``).

Filtro de dados sensíveis acompanha
``auto_aprendizado.py`` (``PADROES_SENSIVEIS``). A identidade para
idempotência é exata: problema + causa_raiz iguais. Similaridade é
reservada à consulta, nunca autoriza mesclar lições diferentes.
Registrar acrescenta no final (máx. 200, as mais recentes ficam) ou
atualiza metadados de uma lição com a mesma identidade exata.

Uso rápido (harness com mocks)::

    python agentes/zeus_licoes.py
"""

import json
import os
import re
import secrets
import unicodedata
from datetime import date, datetime, timezone
from difflib import SequenceMatcher

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

PREFIXO_ID = "LC-"  # LC = "lição"
# Chave das lições no B2. NÃO é memoria/licoes_trades.json (do
# trader — outro formato, outro módulo, não tocar nele).
CHAVE_LICOES = "memoria/licoes.json"
MAX_LICOES = 200  # teto: as mais recentes ficam
LIMIAR_DUPLICADO = 0.65  # legado; similaridade nao define identidade
LIMIAR_RELEVANCIA = 0.20  # mesmo de auto_aprendizado.py
TOP_N = 3
RESULTADOS_VALIDOS = ("aplicada", "revertida", "cancelada")

# Padrões de dado sensível — cópia exata de PADROES_SENSIVEIS de
# auto_aprendizado.py (manter os dois iguais). Só vale quando o
# import lazy abaixo falha.
_PADROES_SENSIVEIS_LOCAL = [
    r"senha", r"password", r"api[_-]?key", r"api[_-]?token",
    r"secret", r"token\s*[:=]", r"chave\s+(secreta|privada|api)",
    r"\bcpf\b", r"\brg\b\s*\d", r"cart[aã]o\s+de\s+cr[eé]dito",
    r"\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}",
]


def _carregar_padroes_sensiveis():
    """Padrões de auto_aprendizado se der para importar.

    Import lazy: no app o módulo vizinho auto_aprendizado.py já
    existe; fora dele (teste isolado, outro diretório), cai para
    a cópia local — que é a mesma lista, sem divergência.
    """
    try:
        from auto_aprendizado import PADROES_SENSIVEIS as importados
        if isinstance(importados, list) and importados:
            return list(importados)
    except Exception:
        pass
    return list(_PADROES_SENSIVEIS_LOCAL)


PADROES_SENSIVEIS = _carregar_padroes_sensiveis()


# ---------------------------------------------------------------------------
# Utilidades (mesma lógica de auto_aprendizado.py, sem importar o app)
# ---------------------------------------------------------------------------

def _normalizar(txt):
    """Minúsculas, sem acento, só letras/números/espaços."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _similaridade(a, b):
    """Similaridade 0..1 (mesma fórmula de auto_aprendizado.py)."""
    stop = {"a", "o", "as", "os", "de", "da", "do", "das", "dos",
            "e", "em", "um", "uma", "que", "me", "se", "no", "na"}
    wa = " ".join(w for w in _normalizar(a).split() if w not in stop)
    wb = " ".join(w for w in _normalizar(b).split() if w not in stop)
    ta, tb = set(wa.split()), set(wb.split())
    if not ta or not tb:
        return 0.0
    jaccard = len(ta & tb) / len(ta | tb)
    return 0.5 * jaccard + 0.5 * SequenceMatcher(None, wa, wb).ratio()


def _hoje_iso():
    return date.today().isoformat()


def _agora_utc():
    return datetime.now(timezone.utc)


def gerar_id_licao():
    """Id ``LC-AAAAMMDD-HHMMSS-XXXX`` (XXXX = 4 hex).

    Mesmo estilo de gerar_id() do orquestrador (``EV-...``),
    só muda o prefixo.
    """
    agora = _agora_utc()
    return "%s%s-%s-%s" % (PREFIXO_ID, agora.strftime("%Y%m%d"),
                           agora.strftime("%H%M%S"),
                           secrets.token_hex(2).upper())


def contem_sensivel(texto):
    """True se o texto tem dado sensível (mesmos termos de
    auto_aprendizado.py: senha, chave/token, CPF, cartão...)."""
    return any(re.search(p, str(texto or "").lower()) for p in PADROES_SENSIVEIS)


def _texto_chave(licao):
    """Texto comparado no dedup e na consulta: problema + causa."""
    licao = licao or {}
    return (str(licao.get("problema") or "").strip() + " "
            + str(licao.get("causa_raiz") or "").strip()).strip()


# ---------------------------------------------------------------------------
# Persistência (via B2 injetado, mesma semântica de zeus_curiosidade.py)
# ---------------------------------------------------------------------------

def _decodificar_lista(bruto):
    """Decodifica bytes/str JSON em lista de dicts. [] se inválido."""
    if bruto is None:
        return []
    try:
        if isinstance(bruto, bytes):
            bruto = bruto.decode("utf-8")
        dados = json.loads(bruto)
    except Exception:
        return []
    if isinstance(dados, list):
        return [d for d in dados if isinstance(d, dict)]
    if isinstance(dados, dict) and isinstance(dados.get("licoes"), list):
        return [d for d in dados["licoes"] if isinstance(d, dict)]
    return []


def _ler_json_b2(b2_get, chave):
    """Lê uma lista JSON do B2. Tolerante: ausente/corrompido -> []."""
    try:
        bruto = b2_get(chave)
    except Exception:
        return []
    return _decodificar_lista(bruto)


def _decodificar_lista_estrito(bruto):
    """Decodifica p/ GRAVAR: ausente (None) -> []; ilegível levanta.

    Item 7 (CAS leve): arquivo presente mas corrompido/ilegível
    NÃO pode virar [] no caminho de escrita — gravar []+nova por
    cima apagaria a memória inteira. Levanta ValueError com erro
    claro e quem grava não grava nada (fail-closed). A leitura
    tolerante (_decodificar_lista) continua valendo p/ consultar.
    """
    if bruto is None:
        return []
    if isinstance(bruto, (bytes, bytearray)):
        try:
            bruto = bytes(bruto).decode("utf-8")
        except Exception as exc:
            raise ValueError("licoes ilegivel (utf-8): %s" % exc)
    if not isinstance(bruto, str):
        raise ValueError("licoes ilegivel: tipo %s" % type(bruto).__name__)
    try:
        dados = json.loads(bruto)
    except Exception as exc:
        raise ValueError("licoes ilegivel (json): %s" % exc)
    if isinstance(dados, dict) and isinstance(dados.get("licoes"), list):
        dados = dados["licoes"]
    if not isinstance(dados, list) or not all(
            isinstance(d, dict) for d in dados):
        raise ValueError("licoes ilegivel: formato nao e lista de licoes")
    return dados


def _ler_json_b2_estrito(b2_get, chave):
    """Leitura p/ gravar: falha do b2_get OU arquivo ilegível levanta.

    Ausente (None) vale [] — primeira lição. Corrompido levanta
    ValueError (item 7): gravar por cima sem saber o que já existe
    poderia apagar a memória inteira (mesma razão do "erro" de
    registrar_fato em zeus_curiosidade.py).
    """
    return _decodificar_lista_estrito(b2_get(chave))


def _ler_json_local(caminho):
    """Lê uma lista JSON de um arquivo local. Tolerante -> []."""
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return _decodificar_lista(f.read())
    except Exception:
        return []


def _gravar_json_local(caminho, lista):
    """Grava uma lista JSON num arquivo local. Levanta se falhar."""
    pasta = os.path.dirname(caminho)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(list(lista or []), f, ensure_ascii=False, indent=1)


def _mesclar_licoes(existentes, pretendidas):
    """Junta pretendidas nas existentes por id (item 7, CAS leve).

    Registro alheio gravado entre a leitura e a escrita NÃO é
    apagado: existentes ficam, pretendida com id já presente
    atualiza no lugar (sem duplicar), pretendida com a mesma
    identidade exata (problema+causa_raiz) de uma existente também
    atualiza no lugar, e o resto entra no final. Teto MAX_LICOES.
    """
    resultado = [dict(l) for l in (existentes or [])
                 if isinstance(l, dict)]
    for nova in pretendidas or []:
        if not isinstance(nova, dict):
            continue
        alvo = None
        for i, existente in enumerate(resultado):
            if nova.get("id") and existente.get("id") == nova.get("id"):
                alvo = i
                break
            if (nova.get("problema")
                    and existente.get("problema") == nova.get("problema")
                    and existente.get("causa_raiz")
                    == nova.get("causa_raiz")):
                alvo = i
                break
        if alvo is None:
            if nova not in resultado:
                resultado.append(dict(nova))
        else:
            # Mantém o id já gravado (identidade exata pode ter
            # vindo de outro escritor com id diferente).
            atualizada = dict(resultado[alvo])
            atualizada.update(nova)
            if resultado[alvo].get("id"):
                atualizada["id"] = resultado[alvo]["id"]
            resultado[alvo] = atualizada
    return resultado[-MAX_LICOES:]


def _ler_json_local_estrito(caminho):
    """Arquivo local p/ gravar: ausente -> []; ilegível levanta."""
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            bruto = f.read()
    except FileNotFoundError:
        return []
    return _decodificar_lista_estrito(bruto)


def _gravar_json_local_com_merge(caminho, pretendidas):
    """Mesmo CAS leve do B2 no fallback local (relê + mescla)."""
    existentes = _ler_json_local_estrito(caminho)
    _gravar_json_local(caminho, _mesclar_licoes(existentes, pretendidas))


def _carregar_licoes(b2_get=None, caminho_local=None):
    """Lições guardadas, por B2 (se houver) ou arquivo local.

    Tolerante: qualquer falha -> []. Sem backend e sem caminho
    local, também [].
    """
    if b2_get is not None:
        return _ler_json_b2(b2_get, CHAVE_LICOES)
    if caminho_local:
        return _ler_json_local(caminho_local)
    return []


# ---------------------------------------------------------------------------
# Registro de lições
# ---------------------------------------------------------------------------

def _aplicar_registro(licoes, nova):
    """Aplica o registro na lista e devolve (lista, lição).

    Dedup só quando problema e causa_raiz forem exatamente iguais.
    Similaridade aproximada é útil para consulta, mas não prova que
    duas lições sejam a mesma; mesclar por score pode apagar a causa
    e o problema independentes. Uma repetição exata atualiza metadados
    mantendo o ID, permitindo idempotência e releitura campo a campo.
    Senão acrescenta no final, respeitando o teto MAX_LICOES
    (mantém as mais recentes).
    """
    for i, existente in enumerate(licoes):
        if not isinstance(existente, dict):
            continue
        if (existente.get("problema") == nova.get("problema")
                and existente.get("causa_raiz") == nova.get("causa_raiz")):
            atualizada = dict(existente)
            atualizada["resultado"] = nova["resultado"]
            atualizada["data"] = nova["data"]
            atualizada["origem"] = nova["origem"]
            if nova.get("solucao_aplicada"):
                atualizada["solucao_aplicada"] = nova["solucao_aplicada"]
            if nova.get("regra_preventiva"):
                atualizada["regra_preventiva"] = nova["regra_preventiva"]
            licoes[i] = atualizada
            return licoes, atualizada
    licoes = list(licoes or []) + [dict(nova)]
    return licoes[-MAX_LICOES:], dict(nova)


def _validar_campos_licao(problema, causa_raiz, solucao_aplicada,
                          regra_preventiva, origem="", resultado="aplicada"):
    """Campos normalizados da lição (sem id) ou None se recusar.

    Recusa: campo obrigatório vazio, resultado inválido ou dado
    sensível em qualquer campo. Quem grava só grava com isto
    aprovado — validação ANTES de qualquer leitura/PUT."""
    problema = str(problema or "").strip()
    causa_raiz = str(causa_raiz or "").strip()
    solucao_aplicada = str(solucao_aplicada or "").strip()
    regra_preventiva = str(regra_preventiva or "").strip()
    origem = str(origem or "").strip()
    resultado = str(resultado or "").strip()
    if (not problema or not causa_raiz or not solucao_aplicada
            or not regra_preventiva or resultado not in RESULTADOS_VALIDOS):
        return None
    for campo in (problema, causa_raiz, solucao_aplicada,
                  regra_preventiva, origem):
        if contem_sensivel(campo):
            return None
    return {"problema": problema, "causa_raiz": causa_raiz,
            "solucao_aplicada": solucao_aplicada,
            "regra_preventiva": regra_preventiva, "data": _hoje_iso(),
            "origem": origem, "resultado": resultado}


def registrar_licao(b2_get, b2_put, problema, causa_raiz, solucao_aplicada,
                    regra_preventiva, origem="", resultado="aplicada",
                    caminho_local=None):
    """Registra uma lição SÓ no fallback local. B2 direto: BLOQUEADO.

    Item 7 (correção Toqi 16/12): escrever direto no B2 por aqui
    era o escritor fora do CAS — criava registro só-B2 que a
    leitura R2-first escondia e furava o fail-closed sem R2 do
    registrar_licao_com_prova. Agora, com b2_get/b2_put dados,
    devolve None e NÃO grava nada (0 puts): o único caminho
    B2/R2 é registrar_licao_com_prova (união B2∪R2 + CAS nos
    dois) ou registrar_licao_real dos adaptadores. Chamadores
    antigos de registrar_licao(b2_...) precisam migrar — None é
    o sinal de recusa que eles já tratam.

    Fallback de arquivo local continua: SÓ quando b2_get e
    b2_put forem ambos None E caminho_local for dado (testes).
    Dedup local: problema+causa_raiz exatos atualizam mantendo
    o ID; diferenças textuais nunca são mescladas."""
    campos = _validar_campos_licao(problema, causa_raiz, solucao_aplicada,
                                   regra_preventiva, origem=origem,
                                   resultado=resultado)
    if campos is None:
        return None
    nova = {"id": gerar_id_licao()}
    nova.update(campos)
    if b2_get is None and b2_put is None and caminho_local:
        try:
            _, licao = _aplicar_registro(
                _ler_json_local_estrito(caminho_local), nova)
            # So o delta: passar a lista inteira (velha) reverteria
            # atualizacao alheia feita entre a leitura e a gravacao.
            _gravar_json_local_com_merge(caminho_local, [licao])
            return licao
        except Exception:
            return None
    # B2 direto (ou sem backend): bloqueado, nada gravado.
    return None


# ---------------------------------------------------------------------------
# Consulta e listagem
# ---------------------------------------------------------------------------

def consultar_licoes(tema, b2_get=None, caminho_local=None, n=3):
    """Top n lições mais relevantes para o tema.

    Ranqueia por similaridade contra (problema + causa_raiz).
    Só entram lições com score >= 0.20. Tolerante: qualquer
    falha -> [].
    """
    if not str(tema or "").strip():
        return []
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    try:
        licoes = _carregar_licoes(b2_get=b2_get, caminho_local=caminho_local)
    except Exception:
        return []
    pontuadas = sorted(
        ((_similaridade(tema, _texto_chave(l)), l) for l in licoes or []),
        key=lambda x: x[0], reverse=True)
    return [l for s, l in pontuadas[:limite] if s >= LIMIAR_RELEVANCIA]


def listar_licoes(b2_get=None, caminho_local=None, n=10):
    """Lições mais recentes primeiro (data desc; em empate de
    data, a registrada por último primeiro). Tolerante -> []."""
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    try:
        licoes = _carregar_licoes(b2_get=b2_get, caminho_local=caminho_local)
    except Exception:
        return []
    # Reverte antes do sort estável: em empate de data, a ordem de
    # inserção decide (a última registrada fica primeiro).
    ordenadas = sorted(
        reversed([l for l in licoes or [] if isinstance(l, dict)]),
        key=lambda l: str(l.get("data") or ""), reverse=True)
    return ordenadas[:limite]


def formatar_licao(licao):
    """Uma linha curta em pt-BR (id, problema, resultado).

    Ex.: "LC-20261206-223000-AB12 — avatar preto ao trocar [aplicada]".
    """
    licao = licao or {}
    problema = str(licao.get("problema") or "").strip() or "(sem problema)"
    if len(problema) > 80:
        problema = problema[:80].rstrip() + " …"
    return "%s — %s [%s]" % (str(licao.get("id") or "(sem id)"),
                             problema, str(licao.get("resultado") or "?"))


# ---------------------------------------------------------------------------
# Prova salvar+reler e leitura R2-first (aditivo, 14/12/2026)
#
# Correção mostrada pela equipe (Danilo: agente executa mostrando o
# caminho quando o Zeus erra demais): as assinaturas reais acima NÃO
# mudam — registrar_licao(b2_get, b2_put, problema, causa_raiz,
# solucao_aplicada, regra_preventiva, origem="", resultado="aplicada",
# caminho_local=None), consultar_licoes(tema, b2_get=None,
# caminho_local=None, n=3) e listar_licoes(b2_get=None,
# caminho_local=None, n=10) seguem exatamente como estavam. Nada de
# registrar_licao(dict) inventado, nada de arquivo local fingindo
# B2/R2. O que entra é só isto:
#
# 1. Adaptadores injetáveis: r2_get(chave)->bytes|str|None e
#    r2_put(chave, dados_bytes), mesmo contrato de b2_get/b2_put.
#    Quem chama injeta os reais (ex.: zeus_r2_espelho.baixar /
#    espelhar_put); testes injetam mocks contando chamadas.
# 2. Leitura R2-first: havendo dado no R2, o B2 NÃO é lido (não
#    queima o cap de leitura do B2). B2 só como fallback quando o
#    R2 está ausente, vazio ou falha.
# 3. Prova salvar+reler: UNIÃO B2∪R2 fail-closed antes de
#    qualquer PUT (correção Toqi 16/12: legado só-B2 escondido
#    pela leitura R2-first entra na união e é gravado nos dois
#    lados; fonte ilegível/malformada = 0 puts nas duas), CAS
#    no R2 e no B2, relê por ID nos dois e confere o texto
#    EXATO de todos os campos. Sem releitura conferindo,
#    ok=False — lição NÃO conta como aprendida (fail-closed).
#    Escritor fora do CAS bloqueado: registrar_licao direto no
#    B2 devolve None sem gravar (ver registrar_licao).
# ---------------------------------------------------------------------------

_CAMPOS_LICAO = ("id", "problema", "causa_raiz", "solucao_aplicada",
                 "regra_preventiva", "data", "origem", "resultado")


def _carregar_licoes_r2_primeiro(r2_get=None, b2_get=None):
    """(lições, fonte) lendo R2 primeiro, B2 só como fallback.

    fonte é "r2", "b2" ou None. Se o R2 devolve qualquer dado
    (mesmo lista vazia válida), ele manda e o b2_get nem é chamado
    — é o que evita queimar leitura do B2. Só cai pro B2 quando o
    R2 não existe, devolve None ou levanta exceção.
    """
    if r2_get is not None:
        try:
            bruto = r2_get(CHAVE_LICOES)
        except Exception:
            bruto = None
        if bruto is not None:
            return _decodificar_lista(bruto), "r2"
    if b2_get is not None:
        try:
            bruto = b2_get(CHAVE_LICOES)
        except Exception:
            return [], None
        if bruto is not None:
            return _decodificar_lista(bruto), "b2"
        return [], "b2"
    return [], None


def buscar_licao_por_id(licao_id, r2_get=None, b2_get=None):
    """Lição pelo ID exato, R2 primeiro. (lição|None, fonte)."""
    alvo = str(licao_id or "").strip()
    if not alvo:
        return None, None
    licoes, fonte = _carregar_licoes_r2_primeiro(r2_get=r2_get,
                                                 b2_get=b2_get)
    for licao in licoes:
        if isinstance(licao, dict) and licao.get("id") == alvo:
            return licao, fonte
    return None, fonte


def consultar_licoes_r2_primeiro(tema, r2_get=None, b2_get=None, n=3):
    """consultar_licoes com leitura R2-first (B2 só fallback).

    Mesma semântica de relevância da consulta original; a fonte é
    escolhida por _carregar_licoes_r2_primeiro, então com R2
    presente o B2 não é tocado nem quando nada casa com o tema.
    """
    if not str(tema or "").strip():
        return []
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    licoes, _fonte = _carregar_licoes_r2_primeiro(r2_get=r2_get,
                                                  b2_get=b2_get)
    pontuadas = sorted(
        ((_similaridade(tema, _texto_chave(l)), l) for l in licoes or []),
        key=lambda x: x[0], reverse=True)
    return [l for s, l in pontuadas[:limite] if s >= LIMIAR_RELEVANCIA]


def listar_licoes_r2_primeiro(r2_get=None, b2_get=None, n=10):
    """listar_licoes com leitura R2-first (B2 só fallback)."""
    try:
        limite = int(n or 0)
    except (TypeError, ValueError):
        return []
    if limite <= 0:
        return []
    licoes, _fonte = _carregar_licoes_r2_primeiro(r2_get=r2_get,
                                                  b2_get=b2_get)
    ordenadas = sorted(
        reversed([l for l in licoes or [] if isinstance(l, dict)]),
        key=lambda l: str(l.get("data") or ""), reverse=True)
    return ordenadas[:limite]


def _cas():
    try:
        from agentes import zeus_memoria_cas as cas
    except Exception:
        import zeus_memoria_cas as cas  # type: ignore
    return cas


def registrar_licao_com_prova(b2_get, b2_put, problema, causa_raiz,
                              solucao_aplicada, regra_preventiva,
                              origem="", resultado="aplicada",
                              r2_get=None, r2_put=None,
                              r2_get_etag=None,
                              r2_put_condicional=None):
    """Registra com UNIÃO B2∪R2 fail-closed + CAS + prova relendo.

    Correção Toqi 16/12 (item 7): antes gravava no B2 e fazia CAS
    no R2 só com [licao] — registro legado que só existia no B2
    nunca entrava no R2 e a leitura R2-first o escondia. Agora,
    ANTES de qualquer PUT: lê B2 e R2 com decodificação ESTRITA
    do CAS (ilegível/malformado/sem id/duplicado/falha de leitura
    em QUALQUER fonte = ok=False, 0 puts nas duas, nada
    gravado), monta a união por id (só-B2 e só-R2 entram; mesmo
    id divergente entre fontes = conflito, nada grava — salvo a
    lição desta escrita, cujo dedup mantém o id), e só então
    grava o delta que falta em cada lado: R2 por CAS atômico
    If-Match (ou rejunção estrita no caminho r2_get/r2_put) e
    B2 por gravar_cas (relê+rejunta+confere; B2 ainda sem ETag
    no backend — residual conhecido). Rodadas de reconciliação
    relêem os dois lados até convergirem para a mesma união
    (escritor concorrente que entrou no meio é rejuntado, nunca
    apagado). SEM R2 ou SEM B2 = fail-closed, zero gravação.
    Sem truncamento MAX_LICOES neste caminho: preservar a união
    vale mais que o teto (decisão de teto segue pendente).

    Retorno: {"ok", "licao", "fonte_releitura", "erro", "uniao"};
    "uniao" = {"total", "so_b2": [ids], "so_r2": [ids]} da
    leitura inicial (só ids, sem conteúdo) ou None. ok só com
    releitura R2 E B2 conferindo campo a campo."""
    def _falha(erro, licao=None, uniao=None):
        return {"ok": False, "licao": licao, "fonte_releitura": None,
                "erro": erro, "uniao": uniao}

    tem_r2_cas = r2_get_etag is not None and r2_put_condicional is not None
    if not tem_r2_cas and (r2_get is None or r2_put is None):
        return _falha("sem R2: fail-closed, nada gravado (item 7)")
    if b2_get is None or b2_put is None:
        return _falha("sem B2: fail-closed, nada gravado (item 7)")
    campos = _validar_campos_licao(problema, causa_raiz, solucao_aplicada,
                                   regra_preventiva, origem=origem,
                                   resultado=resultado)
    if campos is None:
        return _falha("campos recusados (vazio/sensivel/resultado), "
                      "nada gravado")
    cas = _cas()
    licao = None
    info_uniao = None
    gravou_algo = False
    for rodada in range(1, 5):
        parcial = (" (gravacao parcial ja feita; repetir reconcilia)"
                   if gravou_algo else ", nada gravado")
        # --- leitura estrita das DUAS fontes, antes de gravar ---
        try:
            regs_b2 = cas.decodificar_estrito(b2_get(CHAVE_LICOES))
        except Exception as exc:
            rotulo = "preflight B2" if rodada == 1 else "releitura B2"
            return _falha("%s falhou%s: %s" % (rotulo, parcial, exc),
                          licao, info_uniao)
        try:
            if tem_r2_cas:
                bruto_r2, etag_r2 = r2_get_etag(CHAVE_LICOES)
                if bruto_r2 is not None and not etag_r2:
                    raise ValueError("R2 existente sem ETag")
                regs_r2 = cas.decodificar_estrito(bruto_r2)
            else:
                regs_r2 = cas.decodificar_estrito(r2_get(CHAVE_LICOES))
        except Exception as exc:
            rotulo = "preflight R2" if rodada == 1 else "releitura R2"
            return _falha("%s falhou%s: %s" % (rotulo, parcial, exc),
                          licao, info_uniao)
        # --- uniao fail-closed (conflito = 0 puts nesta rodada) ---
        try:
            if licao is None:
                previa = cas.unir_fontes([regs_r2, regs_b2])
                candidata = {"id": gerar_id_licao()}
                candidata.update(campos)
                # Dedup problema+causa sobre a UNIAO (nao so B2):
                # identidade que so existe no R2 tambem atualiza.
                _, licao = _aplicar_registro(list(previa), candidata)
                ids_b2 = {r["id"] for r in regs_b2}
                ids_r2 = {r["id"] for r in regs_r2}
                info_uniao = {
                    "total": None,
                    "so_b2": [r["id"] for r in regs_b2
                              if r["id"] not in ids_r2],
                    "so_r2": [r["id"] for r in regs_r2
                              if r["id"] not in ids_b2],
                }
            uniao = cas.unir_fontes(
                [regs_r2, regs_b2],
                autoritativos={licao["id"]: licao})
        except Exception as exc:
            return _falha("conflito na uniao B2/R2%s: %s"
                          % (parcial, exc), licao, info_uniao)
        info_uniao["total"] = len(uniao)
        por_id_b2 = {r["id"]: r for r in regs_b2}
        por_id_r2 = {r["id"]: r for r in regs_r2}
        delta_r2 = [r for r in uniao if por_id_r2.get(r["id"]) != r]
        delta_b2 = [r for r in uniao if por_id_b2.get(r["id"]) != r]
        if not delta_r2 and not delta_b2:
            break  # convergido: os dois lados == uniao
        if rodada == 4:
            return _falha("uniao nao convergiu em 3 rodadas%s"
                          % parcial, licao, info_uniao)
        autorizados = {licao["id"]}
        if delta_r2:
            if tem_r2_cas:
                r = cas.gravar_cas_etag(
                    r2_get_etag, r2_put_condicional, CHAVE_LICOES,
                    delta_r2, ids_autorizados_atualizar=autorizados)
            else:
                r = cas.gravar_cas(
                    r2_get, r2_put, CHAVE_LICOES, delta_r2,
                    ids_autorizados_atualizar=autorizados)
            if not r["ok"]:
                if r["erro"] in ("conflito", "conflito_persistente"):
                    continue  # relê os dois e remonta a união
                return _falha("R2 CAS falhou (%s)%s"
                              % (r["erro"], parcial), licao, info_uniao)
            gravou_algo = gravou_algo or bool(r.get("gravou"))
        if delta_b2:
            r = cas.gravar_cas(
                b2_get, b2_put, CHAVE_LICOES, delta_b2,
                ids_autorizados_atualizar=autorizados)
            if not r["ok"]:
                if r["erro"] in ("conflito", "conflito_persistente"):
                    continue
                return _falha("B2 CAS falhou (%s) (gravacao parcial "
                              "no R2; repetir reconcilia)" % r["erro"],
                              licao, info_uniao)
            gravou_algo = gravou_algo or bool(r.get("gravou"))
    # --- prova: relê por id nos DOIS lados, campo a campo ---
    relida_r2, fonte = buscar_licao_por_id(
        licao["id"],
        r2_get=r2_get if r2_get is not None else
        (lambda chave: r2_get_etag(chave)[0]),
        b2_get=None)
    if relida_r2 is None:
        return {"ok": False, "licao": licao, "fonte_releitura": fonte,
                "erro": "releitura R2 nao achou o id %s" % licao["id"],
                "uniao": info_uniao}
    relida_b2, _fonte_b2 = buscar_licao_por_id(licao["id"], b2_get=b2_get)
    for rotulo, relida in (("R2", relida_r2), ("B2", relida_b2)):
        if relida is None:
            return {"ok": False, "licao": licao,
                    "fonte_releitura": fonte,
                    "erro": "releitura %s nao achou o id %s"
                            % (rotulo, licao["id"]),
                    "uniao": info_uniao}
        divergentes = [c for c in _CAMPOS_LICAO
                       if relida.get(c) != licao.get(c)]
        if divergentes:
            return {"ok": False, "licao": licao,
                    "fonte_releitura": fonte,
                    "erro": "releitura %s divergiu nos campos: %s"
                            % (rotulo, ", ".join(divergentes)),
                    "uniao": info_uniao}
    return {"ok": True, "licao": licao, "fonte_releitura": "r2",
            "erro": None, "uniao": info_uniao}


# ---------------------------------------------------------------------------
# Autoteste (python agentes/zeus_licoes.py — sem rede, sem B2 real)
# ---------------------------------------------------------------------------

def _autoteste():
    """Autoteste offline com mocks. Devolve 0 (ok) ou 1 (falha).

    Cobre o fallback local e o bloqueio do escritor direto no
    B2 (item 7). União B2∪R2/CAS tem suíte própria em
    tests/test_item7_uniao.py e tests/test_item7_cas_real.py."""
    import tempfile

    falhas = []

    def _check(nome, condicao, detalhe=""):
        print("[%s] %s%s" % ("OK  " if condicao else "FALHOU", nome,
                             (" — " + detalhe) if detalhe else ""))
        if not condicao:
            falhas.append(nome)

    pasta_tmp = tempfile.mkdtemp(prefix="zeus_licoes_teste_")
    arquivo_teste = os.path.join(pasta_tmp, "licoes.json")

    def reg(problema, causa, solucao, regra, **kw):
        return registrar_licao(None, None, problema, causa, solucao,
                               regra, caminho_local=arquivo_teste, **kw)

    # (a) Registrar local -> listar -> consultar.
    l1 = reg("o avatar ficava preto ao trocar de opção",
             "resize2d zerava W e H quando o iframe media 0x0",
             "resize2d nunca aplica tamanho inválido",
             "nunca aplicar tamanho zero num canvas 2D",
             origem="orquestrador:EV-20261206-220000-AB12")
    _check("id no formato LC-AAAAMMDD-HHMMSS-XXXX",
           l1 is not None and re.fullmatch(r"LC-\d{8}-\d{6}-[0-9A-F]{4}",
                                           l1["id"]) is not None,
           str(l1["id"]) if l1 else "None")
    _check("lição tem os 8 campos",
           l1 is not None and set(l1) == {"id", "problema", "causa_raiz",
                                          "solucao_aplicada", "regra_preventiva",
                                          "data", "origem", "resultado"})
    _check("resultado padrão é aplicada",
           l1 is not None and l1["resultado"] == "aplicada")
    _check("data no formato AAAA-MM-DD",
           l1 is not None and re.fullmatch(r"\d{4}-\d{2}-\d{2}", l1["data"]) is not None,
           str(l1["data"]) if l1 else "None")
    _check("listar devolve a lição registrada",
           len(listar_licoes(caminho_local=arquivo_teste)) == 1)
    achadas = consultar_licoes("avatar preto ao trocar de opção",
                               caminho_local=arquivo_teste)
    _check("consultar acerta o tema",
           len(achadas) == 1 and achadas[0]["id"] == l1["id"])
    _check("consultar não acerta tema alheio",
           consultar_licoes("receita de bolo de chocolate",
                            caminho_local=arquivo_teste) == [])
    linha = formatar_licao(l1)
    _check("formatar traz id, problema e resultado",
           l1["id"] in linha and "avatar" in linha and "[aplicada]" in linha, linha)

    # (b) Dado sensível bloqueado (senha e CPF), nada gravado.
    _check("sensível: senha bloqueada",
           reg("a senha do usuário vazou no log", "log sem filtro",
               "filtrar o log", "nunca logar credenciais") is None)
    _check("sensível: CPF bloqueado",
           reg("o CPF 123.456.789-00 apareceu na resposta",
               "resposta sem filtro", "filtrar a resposta",
               "filtrar dados pessoais") is None)
    _check("sensível: nada extra foi gravado",
           len(listar_licoes(caminho_local=arquivo_teste)) == 1)
    _check("contem_sensivel: texto normal passa",
           not contem_sensivel("o avatar ficava preto ao trocar de opção"))

    # (c) Campo obrigatório vazio e resultado inválido -> None.
    _check("campo vazio bloqueado",
           reg("", "alguma causa", "alguma solução", "alguma regra") is None)
    _check("resultado inválido bloqueado",
           reg("problema novo e diferente", "causa nova e diferente",
               "solução nova", "regra nova", resultado="talvez") is None)

    # (d) Dedup exato: mesmo problema+causa atualiza, não duplica.
    l2 = reg("o avatar ficava preto ao trocar de opção",
             "resize2d zerava W e H quando o iframe media 0x0",
             "frame re-mede o tamanho a cada quadro",
             "re-medir o canvas enquanto W ou H for menor que 10",
             origem="orquestrador:EV-20261206-230000-CD34")
    _check("dedup: mesmo id da lição original",
           l2 is not None and l2["id"] == l1["id"])
    _check("dedup: não duplicou",
           len(listar_licoes(caminho_local=arquivo_teste)) == 1)
    _check("dedup: solução e regra atualizadas",
           l2 is not None
           and l2["solucao_aplicada"] == "frame re-mede o tamanho a cada quadro"
           and l2["regra_preventiva"].startswith("re-medir o canvas"))
    _check("dedup: origem atualizada",
           l2 is not None and l2["origem"] == "orquestrador:EV-20261206-230000-CD34")

    # (e) Resultado "revertida" numa lição nova.
    l3 = reg("a voz padrão lia só metade da resposta",
             "limite de 700 caracteres cortava o texto antes da síntese",
             "dividir em blocos de até 600 caracteres sem cortar nada",
             "nunca truncar texto antes de sintetizar a fala",
             origem="orquestrador:EV-20261206-231500-EF56",
             resultado="revertida")
    _check("resultado revertida registrado",
           l3 is not None and l3["resultado"] == "revertida")
    lista2 = listar_licoes(caminho_local=arquivo_teste)
    _check("listar com 2 lições, mais recente primeiro",
           len(lista2) == 2 and lista2[0]["id"] == l3["id"])
    _check("consultar respeita n=1",
           len(consultar_licoes("a voz padrão lia só metade da resposta",
                                caminho_local=arquivo_teste, n=1)) == 1)

    # (f) Escritor direto no B2 BLOQUEADO (item 7): None, 0 puts.
    b2 = {}
    puts = {"n": 0}

    def b2_get(chave):
        return b2.get(chave)

    def b2_put(chave, dados):
        puts["n"] += 1
        b2[chave] = dados

    _check("B2 direto bloqueado: registrar_licao -> None",
           registrar_licao(b2_get, b2_put,
                           "problema direto no b2", "causa direta",
                           "solucao direta", "regra direta") is None)
    _check("B2 direto bloqueado: 0 puts", puts["n"] == 0 and not b2)
    _check("B2 corrompido: listar -> [] (leitura tolerante)",
           listar_licoes(b2_get=lambda chave: b"{isto nao e json") == [])
    _check("B2 fora: listar -> []",
           listar_licoes(b2_get=lambda chave: (_ for _ in ()).throw(
               RuntimeError("fora"))) == [])

    # (g) Sem backend e sem caminho local -> None/[].
    _check("sem backend e sem caminho local: registrar -> None",
           registrar_licao(None, None, "problema sem backend", "sem backend",
                           "nada", "nada") is None)
    _check("sem backend e sem caminho local: listar -> []", listar_licoes() == [])
    _check("sem backend e sem caminho local: consultar -> []",
           consultar_licoes("qualquer tema") == [])

    print()
    if falhas:
        print("RESULTADO: %d teste(s) falharam: %s" % (len(falhas), ", ".join(falhas)))
        return 1
    print("RESULTADO: todos os testes passaram.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_autoteste())
