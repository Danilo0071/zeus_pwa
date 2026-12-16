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

try:
    from agentes import zeus_licoes_cas as _CAS_MOD  # noqa: E402
except Exception:  # pragma: no cover
    try:
        import zeus_licoes_cas as _CAS_MOD  # type: ignore  # noqa: E402
    except Exception:  # pragma: no cover
        _CAS_MOD = None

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


def _gravar_json_b2(b2_put, chave, lista):
    """Grava uma lista JSON no B2. Levanta exceção se falhar."""
    dados = json.dumps(list(lista or []), ensure_ascii=False, indent=1)
    b2_put(chave, dados.encode("utf-8"))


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


def _gravar_json_b2_com_merge(b2_get, b2_put, chave, pretendidas):
    """Relê imediatamente antes de gravar e mescla por id.

    Duas gravações simultâneas partindo da mesma base: a segunda
    relê já vendo a primeira e junta, sem apagar registro alheio.
    Relido ilegível/corrompido -> ValueError e NADA é gravado
    (fail-closed). Não é trava atômica (B2/R2 não oferecem CAS
    aqui): fecha a janela leitura->escrita ao mínimo do releio.
    """
    existentes = _ler_json_b2_estrito(b2_get, chave)
    _gravar_json_b2(b2_put, chave,
                    _mesclar_licoes(existentes, pretendidas))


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

def _montar_nova(problema, causa_raiz, solucao_aplicada,
                  regra_preventiva, origem="", resultado="aplicada"):
    """Valida e monta o dict da nova lição. None se inválida/sensível."""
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
    return {"id": gerar_id_licao(), "problema": problema,
            "causa_raiz": causa_raiz, "solucao_aplicada": solucao_aplicada,
            "regra_preventiva": regra_preventiva, "data": _hoje_iso(),
            "origem": origem, "resultado": resultado}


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


def registrar_licao(b2_get, b2_put, problema, causa_raiz, solucao_aplicada,
                    regra_preventiva, origem="", resultado="aplicada",
                    caminho_local=None):
    """Registra uma lição. Devolve o dict da lição ou None.

    None quando: algum campo contém dado sensível, algum campo
    obrigatório está vazio, o resultado é inválido, ou a gravação
    falhou (B2 fora ou arquivo local sem escrita). Se problema e
    causa_raiz forem exatamente iguais a uma lição existente, atualiza
    seus metadados mantendo o ID; diferenças textuais nunca são mescladas.

    Fallback de arquivo local: SÓ quando b2_get e b2_put forem
    ambos None E caminho_local for dado (para testes). Com B2
    injetado, o arquivo local nunca é tocado.
    """
    nova = _montar_nova(problema, causa_raiz, solucao_aplicada,
                        regra_preventiva, origem=origem, resultado=resultado)
    if nova is None:
        return None
    # Item 7: R2 autoridade única quando configurado. Roteia para CAS
    # sem depender de espelho/b2_salvar injetados (b2_put = bytes writer).
    _espelho = None
    try:
        try:
            from agentes import zeus_r2_espelho as _espelho
        except Exception:
            import zeus_r2_espelho as _espelho  # type: ignore
    except Exception:
        _espelho = None
    _r2_ok = False
    if _espelho is not None:
        try:
            _r2_ok = bool(_espelho.configurado(getenv=None))
        except Exception:
            _r2_ok = False
    if _r2_ok:
        try:
            return registrar_licao_cas(
                problema, causa_raiz, solucao_aplicada, regra_preventiva,
                origem=origem, resultado=resultado, getenv=None,
                espelho=_espelho, b2_put_bytes=b2_put)
        except Exception:
            return None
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
    if b2_get is None or b2_put is None:
        return None
    try:
        _, licao = _aplicar_registro(
            _ler_json_b2_estrito(b2_get, CHAVE_LICOES), nova)
        # Item 7: relê+mescla por id imediatamente antes de gravar;
        # relido ilegível -> exceção -> None e nada é gravado.
        # So o delta ([licao]): a lista inteira e velha e o update()
        # do merge reverteria atualizacao alheia (e, no teto,
        # re-anexaria cortados expulsando legitimos).
        _gravar_json_b2_com_merge(b2_get, b2_put, CHAVE_LICOES,
                                  [licao])
        return licao
    except Exception:
        return None


def registrar_licao_cas(problema, causa_raiz, solucao_aplicada,
                        regra_preventiva, origem="", resultado="aplicada",
                        getenv=None, log_fn=None, espelho=None,
                        b2_salvar=None, b2_put_bytes=None, copiar_b2=True):
    """Registra a lição pelo CAS atômico do R2 (item 7).

    R2 é a autoridade única quando configurado. Sem R2/CAS configurado
    ou funcional -> None (falha fechada, sem merge não atômico).
    Depois do commit confirmado, copia o snapshot confirmado para o B2
    (best-effort; nunca por cima do R2 mais novo).
    """
    nova = _montar_nova(problema, causa_raiz, solucao_aplicada,
                        regra_preventiva, origem=origem, resultado=resultado)
    if nova is None:
        return None
    if _CAS_MOD is None:
        return None
    if espelho is None:
        esp = _CAS_MOD.importar_espelho()
    else:
        esp = espelho
    if not _CAS_MOD.espelho_suporta_cas(esp):
        return None
    saida = {"licao": None}

    def _transformar(atual):
        nova_lista, licao = _aplicar_registro(
            atual, dict(nova))
        saida["licao"] = licao
        return nova_lista

    try:
        confirmada, payload = _CAS_MOD.atualizar_lista(
            _transformar, chave=CHAVE_LICOES, getenv=getenv,
            log_fn=log_fn, espelho=esp,
            max_tentativas=_CAS_MOD.MAX_TENTATIVAS)
    except Exception:
        return None
    licao = saida["licao"]
    if not isinstance(licao, dict):
        return None
    if copiar_b2:
        if b2_salvar is not None:
            try:
                b2_salvar(CHAVE_LICOES, confirmada)
            except Exception:
                pass
        elif b2_put_bytes is not None:
            try:
                b2_put_bytes(CHAVE_LICOES, payload)
            except Exception:
                pass
    return licao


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
# 3. Prova salvar+reler: registra pela função real, espelha no R2
#    (se houver r2_put), relê por ID (R2 primeiro) e confere o
#    texto EXATO de todos os campos. Sem releitura conferindo,
#    ok=False — lição NÃO conta como aprendida (fail-closed).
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
    """consultar_licoes com leitura R2-first (B2 só fallback)."""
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


def registrar_licao_com_prova(b2_get, b2_put, problema, causa_raiz,
                              solucao_aplicada, regra_preventiva,
                              origem="", resultado="aplicada",
                              r2_get=None, r2_put=None):
    """Registra e PROVA salvando+relendo. Devolve dict de prova.

    Caminho: registrar_licao REAL (assinatura intacta) grava no
    armazenamento injetado; se houver r2_put, o conteúdo gravado é
    espelhado no R2; a releitura é por ID, R2 primeiro e B2 só
    fallback, conferindo o texto exato de todos os campos.

    Retorno: {"ok": bool, "licao": dict|None, "fonte_releitura":
    "r2"|"b2"|None, "erro": str|None}. ok só é True com releitura
    conferindo campo a campo — qualquer falha (registro recusado,
    espelho falhou, releitura ausente ou divergente) é ok=False,
    nunca "aprendi" sem prova.
    """
    licao = registrar_licao(b2_get, b2_put, problema, causa_raiz,
                            solucao_aplicada, regra_preventiva,
                            origem=origem, resultado=resultado)
    if licao is None:
        return {"ok": False, "licao": None, "fonte_releitura": None,
                "erro": "registrar_licao recusou ou a gravacao falhou"}
    if r2_put is not None:
        # Item 7: se o R2 já contém o snapshot confirmado (caso do CAS,
        # onde a autoridade R2 já foi escrita), não repetir PUT
        # incondicional do arquivo inteiro (evita regredir o R2 mais
        # novo). Só espelha quando o R2 ainda não tem a lição.
        _ja_no_r2 = False
        if r2_get is not None:
            try:
                _relida, _ = buscar_licao_por_id(
                    licao["id"], r2_get=r2_get, b2_get=None)
                if _relida is not None and all(
                        _relida.get(c) == licao.get(c) for c in _CAMPOS_LICAO):
                    _ja_no_r2 = True
            except Exception:
                _ja_no_r2 = False
        if not _ja_no_r2:
            try:
                bruto = b2_get(CHAVE_LICOES)
                if bruto is None:
                    raise RuntimeError("nada gravado para espelhar")
                if isinstance(bruto, str):
                    bruto = bruto.encode("utf-8")
                r2_put(CHAVE_LICOES, bruto)
            except Exception as exc:
                return {"ok": False, "licao": licao,
                        "fonte_releitura": None,
                        "erro": "espelho R2 falhou: %s" % exc}
    relida, fonte = buscar_licao_por_id(licao["id"], r2_get=r2_get,
                                        b2_get=b2_get)
    if relida is None:
        return {"ok": False, "licao": licao, "fonte_releitura": fonte,
                "erro": "releitura nao achou o id %s" % licao["id"]}
    divergentes = [c for c in _CAMPOS_LICAO
                   if relida.get(c) != licao.get(c)]
    if divergentes:
        return {"ok": False, "licao": licao, "fonte_releitura": fonte,
                "erro": "releitura divergiu nos campos: %s"
                        % ", ".join(divergentes)}
    return {"ok": True, "licao": licao, "fonte_releitura": fonte,
            "erro": None}


# ---------------------------------------------------------------------------
# Autoteste (python agentes/zeus_licoes.py — sem rede, sem B2 real)
# ---------------------------------------------------------------------------

def _autoteste():
    """Autoteste offline com mocks. Devolve 0 (ok) ou 1 (falha)."""
    import tempfile

    falhas = []

    def _check(nome, condicao, detalhe=""):
        print("[%s] %s%s" % ("OK  " if condicao else "FALHOU", nome,
                             (" — " + detalhe) if detalhe else ""))
        if not condicao:
            falhas.append(nome)

    b2 = {}

    def b2_get(chave):
        return b2.get(chave)

    def b2_put(chave, dados):
        b2[chave] = dados if isinstance(dados, bytes) else dados.encode("utf-8")

    # (a) Registrar -> listar -> consultar (acerto e não-acerto).
    l1 = registrar_licao(b2_get, b2_put,
                         "o avatar ficava preto ao trocar de opção",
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
           len(listar_licoes(b2_get=b2_get)) == 1)
    achadas = consultar_licoes("avatar preto ao trocar de opção", b2_get=b2_get)
    _check("consultar acerta o tema",
           len(achadas) == 1 and achadas[0]["id"] == l1["id"])
    _check("consultar não acerta tema alheio",
           consultar_licoes("receita de bolo de chocolate", b2_get=b2_get) == [])
    linha = formatar_licao(l1)
    _check("formatar traz id, problema e resultado",
           l1["id"] in linha and "avatar" in linha and "[aplicada]" in linha, linha)

    # (b) Dado sensível bloqueado (senha e CPF).
    _check("sensível: senha bloqueada",
           registrar_licao(b2_get, b2_put, "a senha do usuário vazou no log",
                           "log sem filtro", "filtrar o log",
                           "nunca logar credenciais") is None)
    _check("sensível: CPF bloqueado",
           registrar_licao(b2_get, b2_put,
                           "o CPF 123.456.789-00 apareceu na resposta",
                           "resposta sem filtro", "filtrar a resposta",
                           "filtrar dados pessoais") is None)
    _check("sensível: nada extra foi gravado",
           len(listar_licoes(b2_get=b2_get)) == 1)
    _check("contem_sensivel: texto normal passa",
           not contem_sensivel("o avatar ficava preto ao trocar de opção"))

    # (c) Campo obrigatório vazio e resultado inválido -> None.
    _check("campo vazio bloqueado",
           registrar_licao(b2_get, b2_put, "", "alguma causa",
                           "alguma solução", "alguma regra") is None)
    _check("resultado inválido bloqueado",
           registrar_licao(b2_get, b2_put, "problema novo e diferente",
                           "causa nova e diferente", "solução nova",
                           "regra nova", resultado="talvez") is None)

    # (d) Dedup: mesmo problema atualiza em vez de duplicar.
    l2 = registrar_licao(b2_get, b2_put,
                         "o avatar ficava preto ao trocar de opção",
                         "resize2d zerava W e H quando o iframe media 0x0",
                         "frame re-mede o tamanho a cada quadro",
                         "re-medir o canvas enquanto W ou H for menor que 10",
                         origem="orquestrador:EV-20261206-230000-CD34")
    _check("dedup: mesmo id da lição original",
           l2 is not None and l2["id"] == l1["id"])
    _check("dedup: não duplicou", len(listar_licoes(b2_get=b2_get)) == 1)
    _check("dedup: solução e regra atualizadas",
           l2 is not None
           and l2["solucao_aplicada"] == "frame re-mede o tamanho a cada quadro"
           and l2["regra_preventiva"].startswith("re-medir o canvas"))
    _check("dedup: origem atualizada",
           l2 is not None and l2["origem"] == "orquestrador:EV-20261206-230000-CD34")

    # (e) Resultado "revertida" numa lição nova.
    l3 = registrar_licao(b2_get, b2_put,
                         "a voz padrão lia só metade da resposta",
                         "limite de 700 caracteres cortava o texto antes da síntese",
                         "dividir em blocos de até 600 caracteres sem cortar nada",
                         "nunca truncar texto antes de sintetizar a fala",
                         origem="orquestrador:EV-20261206-231500-EF56",
                         resultado="revertida")
    _check("resultado revertida registrado",
           l3 is not None and l3["resultado"] == "revertida")
    lista2 = listar_licoes(b2_get=b2_get)
    _check("listar com 2 lições, mais recente primeiro",
           len(lista2) == 2 and lista2[0]["id"] == l3["id"])
    _check("consultar respeita n=1",
           len(consultar_licoes("a voz padrão lia só metade da resposta",
                                b2_get=b2_get, n=1)) == 1)

    # (f) B2 fora -> [] / None, sem apagar a memória.
    def b2_get_quebrado(chave):
        raise RuntimeError("B2 fora do ar")

    def b2_put_quebrado(chave, dados):
        raise RuntimeError("B2 fora do ar")

    _check("B2 fora: listar -> []", listar_licoes(b2_get=b2_get_quebrado) == [])
    _check("B2 fora: consultar -> []",
           consultar_licoes("avatar", b2_get=b2_get_quebrado) == [])
    _check("B2 fora: registrar -> None",
           registrar_licao(b2_get_quebrado, b2_put_quebrado,
                           "problema com B2 fora do ar", "B2 indisponível",
                           "tentar de novo depois",
                           "não gravar por cima sem ler antes") is None)
    _check("B2 fora: memória intacta", len(listar_licoes(b2_get=b2_get)) == 2)

    # (g) B2 corrompido -> [] (sem quebrar).
    def b2_get_ruim(chave):
        return b"{isto nao e json"

    _check("B2 corrompido: listar -> []",
           listar_licoes(b2_get=b2_get_ruim) == [])

    # (h) Fallback de arquivo local (só com b2_get e b2_put None).
    pasta_tmp = tempfile.mkdtemp(prefix="zeus_licoes_teste_")
    arquivo_teste = os.path.join(pasta_tmp, "licoes.json")
    ll = registrar_licao(None, None,
                         "o resumo da manhã não listava os pendentes",
                         "a rotina não lia memoria/pendentes.json",
                         "ler os pendentes e listar no resumo",
                         "o resumo sempre inclui pendentes quando houver",
                         origem="teste-local", caminho_local=arquivo_teste)
    _check("fallback local: registra sem B2",
           ll is not None and ll["id"].startswith("LC-"))
    _check("fallback local: arquivo existe no disco",
           os.path.exists(arquivo_teste))
    _check("fallback local: listar lê do arquivo",
           len(listar_licoes(caminho_local=arquivo_teste)) == 1)
    _check("fallback local: consultar acerta no arquivo",
           len(consultar_licoes("resumo da manhã pendentes",
                                caminho_local=arquivo_teste)) == 1)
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
