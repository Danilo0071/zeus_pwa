"""Zeus — memória do usuário (perfil do Danilo).

Guarda o perfil do usuário em JSON, com duas cópias:

- B2 (chave ``memoria/perfil.json``), via callables injetados
  (``b2_get`` / ``b2_put``) — mesmo padrão de ``zeus_memoria_treino.py``
  e de ``agentes/rotina_diaria.py``;
- cache local em ``memoria/perfil.json`` (relativo ao cwd).

Só stdlib. Nenhuma chamada de rede exceto através dos callables
injetados. Nunca importa ``app.py`` nem Streamlit. Nunca lê segredo.

Uso típico (o orquestrador injeta os callables do app, que por sua
vez usam ``zf_b2_get_v2`` / ``zf_b2_put_v2``)::

    perfil = carregar_perfil(b2_get=zf_b2_get_v2)
    perfil = atualizar_perfil(perfil, "preferencias", "respostas curtas")
    salvar_perfil(perfil, b2_put=zf_b2_put_v2)

Sem os callables, tudo funciona só com o cache local.
"""

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Chave do perfil no B2 (mesma pasta de ``memoria/fatos.json``).
PERFIL_CHAVE_B2 = "memoria/perfil.json"

#: Cache local, relativo ao cwd (mesmo padrão do app/rotina).
CAMINHO_LOCAL_PADRAO = "memoria/perfil.json"

#: Seções que aceitam itens de texto.
SECOES = ("preferencias", "projetos", "objetivos", "notas")

#: Rótulos em pt-BR de cada seção, para ``responder_perfil``.
_ROTULOS = {
    "preferencias": "Preferências",
    "projetos": "Projetos",
    "objetivos": "Objetivos",
    "notas": "Notas",
}

#: Verbos de pedido explícito de guardar/lembrar (com ou sem acento).
#: Detecção conservadora: só casa o verbo no início de uma frase ou
#: logo após pontuação/conjunção comum. "lembra"/"lembre" só contam
#: quando seguidos de "que"/"de" (conteúdo a guardar) — "lembra
#: disso?" (pergunta sobre o passado) NÃO conta.
_PADROES_PEDIDO_EXPLICITO = (
    r"^\s*guarda\b",
    r"^\s*guarde\b",
    r"^\s*lembra (que|de)\b",
    r"^\s*lembre se (que|de)\b",
    r"^\s*lembre (que|de)\b",
    r"^\s*anota\b",
    r"^\s*anote\b",
    r"[.!?]\s*guarda\b",
    r"[.!?]\s*guarde\b",
    r"[.!?]\s*lembra (que|de)\b",
    r"[.!?]\s*lembre se (que|de)\b",
    r"[.!?]\s*lembre (que|de)\b",
    r"[.!?]\s*anota\b",
    r"[.!?]\s*anote\b",
    r"\be\s+(guarda|guarde|anota|anote)\b",
    r"\be\s+(lembra|lembre se|lembre) (que|de)\b",
    r"\bpor\s+favor[, ]+(guarda|guarde|anota|anote)\b",
    r"\bpor\s+favor[, ]+(lembra|lembre se|lembre) (que|de)\b",
)


# ---------------------------------------------------------------------------
# Utilidades (só biblioteca padrão)
# ---------------------------------------------------------------------------

def _normalizar(txt):
    """Minúsculas, sem acento, só letras/números/espaços.

    Mesmo padrão de ``_normalizar`` em ``zeus_memoria_treino.py``.
    """
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _agora_iso():
    """Instante atual em ISO 8601 (UTC)."""
    return datetime.now(timezone.utc).isoformat()


def _eh_duplicado(valor, itens):
    """True se já existe um item igual (comparação sem acento/maiúscula)."""
    normalizado = " ".join(_normalizar(valor).split())
    if not normalizado:
        return True
    for item in itens or []:
        if " ".join(_normalizar(item).split()) == normalizado:
            return True
    return False


# ---------------------------------------------------------------------------
# Estrutura do perfil
# ---------------------------------------------------------------------------

def perfil_vazio():
    """Perfil novo, sem nenhum item."""
    return {
        "nome": "Danilo",
        "preferencias": [],
        "projetos": [],
        "objetivos": [],
        "notas": [],
        "atualizado_em": "",
    }


def _normalizar_perfil(dados):
    """Garante a estrutura do perfil, tolerando JSON antigo/incompleto.

    Campos ausentes viram lista vazia; valores que não são lista são
    descartados; ``nome`` ausente volta a ser "Danilo".
    """
    base = perfil_vazio()
    if not isinstance(dados, dict):
        return base
    nome = dados.get("nome")
    if isinstance(nome, str) and nome.strip():
        base["nome"] = nome.strip()
    for secao in SECOES:
        itens = dados.get(secao)
        if isinstance(itens, list):
            base[secao] = [str(i).strip() for i in itens
                           if isinstance(i, str) and i.strip()]
    atualizado = dados.get("atualizado_em")
    if isinstance(atualizado, str):
        base["atualizado_em"] = atualizado
    return base


# ---------------------------------------------------------------------------
# Carregar / salvar
# ---------------------------------------------------------------------------

def _ler_cache_local(caminho_local):
    """Lê o cache local. Devolve dict ou None (nunca levanta exceção)."""
    try:
        caminho = Path(caminho_local or CAMINHO_LOCAL_PADRAO)
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return _normalizar_perfil(dados)
    except Exception:
        return None


def _gravar_cache_local(perfil, caminho_local):
    """Grava o cache local. Devolve True/False (nunca levanta exceção)."""
    try:
        caminho = Path(caminho_local or CAMINHO_LOCAL_PADRAO)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(perfil, f, ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


def carregar_perfil(b2_get=None, caminho_local=None):
    """Carrega o perfil: B2 primeiro, cache local depois, vazio por último.

    ``b2_get(chave)`` devolve bytes/str ou None (mesmo contrato de
    ``zf_b2_get_v2``). Qualquer falha — B2, JSON inválido, disco —
    cai para o próximo nível. Nunca levanta exceção.
    """
    if b2_get is not None:
        try:
            bruto = b2_get(PERFIL_CHAVE_B2)
            if bruto is not None:
                if isinstance(bruto, bytes):
                    bruto = bruto.decode("utf-8")
                dados = json.loads(bruto)
                return _normalizar_perfil(dados)
        except Exception:
            pass
    local = _ler_cache_local(caminho_local)
    if local is not None:
        return local
    return perfil_vazio()


def salvar_perfil(perfil, b2_put=None, caminho_local=None):
    """Salva o perfil: cache local sempre, B2 se ``b2_put`` for dado.

    ``b2_put(chave, dados_bytes)`` — mesmo contrato de
    ``zf_b2_put_v2``. Devolve True se ao menos o local salvou.
    Nunca levanta exceção.
    """
    perfil = _normalizar_perfil(perfil)
    dados = json.dumps(perfil, ensure_ascii=False, indent=1).encode("utf-8")
    ok_local = _gravar_cache_local(perfil, caminho_local)
    if b2_put is not None:
        try:
            b2_put(PERFIL_CHAVE_B2, dados)
        except Exception:
            pass
    return ok_local


# ---------------------------------------------------------------------------
# Atualizar / remover itens
# ---------------------------------------------------------------------------

def atualizar_perfil(perfil, secao, valor):
    """Adiciona ``valor`` a ``secao`` do perfil e devolve o perfil.

    Seção inválida, valor vazio ou duplicado (comparação sem
    acento/maiúscula) não mudam nada. Atualiza ``atualizado_em``
    (ISO, UTC) só quando algo foi de fato adicionado.
    """
    perfil = _normalizar_perfil(perfil)
    if secao not in SECOES:
        return perfil
    valor = str(valor or "").strip()
    if not valor:
        return perfil
    if _eh_duplicado(valor, perfil[secao]):
        return perfil
    perfil[secao].append(valor)
    perfil["atualizado_em"] = _agora_iso()
    return perfil


def remover_item(perfil, secao, alvo):
    """Remove um item de ``secao`` e devolve o perfil.

    ``alvo`` pode ser índice (int, 1-based) ou texto (remove o
    primeiro item que contém o texto, sem acento/maiúscula).
    Se não achar, devolve o perfil sem mudar. Atualiza
    ``atualizado_em`` só quando algo foi removido.
    """
    perfil = _normalizar_perfil(perfil)
    if secao not in SECOES:
        return perfil
    itens = perfil[secao]
    indice = None
    if isinstance(alvo, int) and not isinstance(alvo, bool):
        if 1 <= alvo <= len(itens):
            indice = alvo - 1
    else:
        texto = " ".join(_normalizar(alvo).split())
        if texto:
            for i, item in enumerate(itens):
                if texto in " ".join(_normalizar(item).split()):
                    indice = i
                    break
    if indice is None:
        return perfil
    del itens[indice]
    perfil["atualizado_em"] = _agora_iso()
    return perfil


# ---------------------------------------------------------------------------
# Uso do perfil (prompt e resposta)
# ---------------------------------------------------------------------------

def contexto_perfil(perfil):
    """Texto curto para injetar no prompt do LLM.

    String vazia se o perfil estiver vazio (só o nome não conta).
    """
    perfil = _normalizar_perfil(perfil)
    partes = []
    for secao in SECOES:
        itens = perfil.get(secao) or []
        if itens:
            partes.append("%s: %s" % (_ROTULOS[secao], "; ".join(itens)))
    if not partes:
        return ""
    nome = perfil.get("nome") or "Danilo"
    return "Sobre o usuário %s: %s." % (nome, ". ".join(partes))


def responder_perfil(perfil):
    """Resposta em pt-BR para "o que você sabe sobre mim?".

    Lista o que há em cada seção; se vazio: "Ainda sei pouco...".
    """
    perfil = _normalizar_perfil(perfil)
    linhas = []
    for secao in SECOES:
        itens = perfil.get(secao) or []
        if itens:
            linhas.append("%s:" % _ROTULOS[secao])
            for item in itens:
                linhas.append("- %s" % item)
    if not linhas:
        return ("Ainda sei pouco sobre você. Se quiser, me diga suas "
                "preferências, projetos ou objetivos — por exemplo: "
                "\"guarda que eu prefiro respostas curtas\".")
    nome = perfil.get("nome") or "Danilo"
    return "O que sei sobre você, %s:\n\n%s" % (nome, "\n".join(linhas))


def eh_pedido_explicito(texto):
    """True só para pedido explícito de guardar/lembrar.

    Casa "guarda", "guarde", "lembra", "lembre-se", "anota", "anote"
    (com ou sem acento) quando o verbo comanda a frase — no início,
    após pontuação ou após "e"/"por favor". "lembra"/"lembre" só
    contam seguidos de "que"/"de" (conteúdo a guardar). Conservador:
    "você lembra quando...?" ou "lembra disso?" (pergunta sobre o
    passado) retornam False. Qualquer dúvida retorna False.
    """
    texto = str(texto or "").strip()
    if not texto:
        return False
    normalizado = " ".join(_normalizar(texto).split())
    # Pergunta sobre o passado ("você lembra...?") nunca é pedido.
    if normalizado.endswith("?") and "voce lembra" in normalizado:
        return False
    return any(re.search(p, normalizado) for p in _PADROES_PEDIDO_EXPLICITO)


# ---------------------------------------------------------------------------
# Testes offline (B2 em memória via dict, sem rede)
# ---------------------------------------------------------------------------

def _testes():
    """Roda os testes mockados. Devolve (passaram, total)."""
    import tempfile

    total = 0
    passaram = 0

    def ok(condicao, nome):
        nonlocal total, passaram
        total += 1
        if condicao:
            passaram += 1
        else:
            print("FALHOU: %s" % nome)

    b2 = {}

    def b2_get(chave):
        return b2.get(chave)

    def b2_put(chave, dados):
        b2[chave] = dados

    with tempfile.TemporaryDirectory() as tmp:
        local = str(Path(tmp) / "memoria" / "perfil.json")

        # 1. salvar/carregar round-trip (B2 + local).
        p = perfil_vazio()
        p = atualizar_perfil(p, "preferencias", "respostas curtas")
        p = atualizar_perfil(p, "projetos", "Zeus assistente")
        p = atualizar_perfil(p, "objetivos", "aprender inglês")
        p = atualizar_perfil(p, "notas", "gosta de café")
        ok(salvar_perfil(p, b2_put=b2_put, caminho_local=local),
           "salvar_perfil devolve True")
        ok(PERFIL_CHAVE_B2 in b2, "B2 recebeu a chave memoria/perfil.json")
        ok(Path(local).exists(), "cache local foi criado")
        q = carregar_perfil(b2_get=b2_get, caminho_local=local)
        ok(q["preferencias"] == ["respostas curtas"]
           and q["projetos"] == ["Zeus assistente"]
           and q["objetivos"] == ["aprender inglês"]
           and q["notas"] == ["gosta de café"]
           and q["nome"] == "Danilo",
           "round-trip B2 preserva o perfil")

        # 2. carregar só do cache local quando o B2 falha.
        def b2_quebrado(chave):
            raise RuntimeError("B2 fora do ar")
        q2 = carregar_perfil(b2_get=b2_quebrado, caminho_local=local)
        ok(q2["preferencias"] == ["respostas curtas"],
           "B2 falho -> usa cache local")
        q3 = carregar_perfil(b2_get=b2_quebrado,
                             caminho_local=str(Path(tmp) / "nada.json"))
        ok(q3 == perfil_vazio(), "sem B2 e sem cache -> perfil vazio")

        # 3. duplicata rejeitada (sem acento/maiúscula).
        antes = len(p["preferencias"])
        p = atualizar_perfil(p, "preferencias", "RESPOSTAS CURTAS")
        p = atualizar_perfil(p, "preferencias", "respostas curtas")
        p = atualizar_perfil(p, "preferencias", "   ")
        p = atualizar_perfil(p, "preferencias", "")
        p = atualizar_perfil(p, "secao_invalida", "x")
        ok(len(p["preferencias"]) == antes,
           "duplicata/vazio/seção inválida não entram")
        p = atualizar_perfil(p, "preferencias", "Respostas Curtas!")
        ok(len(p["preferencias"]) == antes,
           "duplicata com pontuação não entra")
        ok(p["atualizado_em"], "atualizado_em preenchido")

        # 4. remover por índice (1-based) e por texto.
        p = atualizar_perfil(p, "notas", "usa Linux")
        p = atualizar_perfil(p, "notas", "mora em São Paulo")
        p = remover_item(p, "notas", 1)
        ok(p["notas"] == ["usa Linux", "mora em São Paulo"],
           "remover por índice 1-based")
        p = remover_item(p, "notas", "linux")
        ok(p["notas"] == ["mora em São Paulo"],
           "remover por texto (sem acento/maiúscula)")
        antes_notas = list(p["notas"])
        p = remover_item(p, "notas", 99)
        p = remover_item(p, "notas", "inexistente")
        p = remover_item(p, "notas", "")
        ok(p["notas"] == antes_notas,
           "remover sem achar não muda nada")

        # 5. contexto vazio vs preenchido.
        ok(contexto_perfil(perfil_vazio()) == "",
           "contexto vazio quando só há o nome")
        ctx = contexto_perfil(p)
        ok("Danilo" in ctx and "respostas curtas" in ctx
           and "Zeus assistente" in ctx,
           "contexto preenchido lista as seções")

        # 6. responder_perfil.
        resp = responder_perfil(p)
        ok("Preferências" in resp and "respostas curtas" in resp
           and "Projetos" in resp,
           "responder_perfil lista as seções")
        ok(responder_perfil(perfil_vazio()).startswith(
            "Ainda sei pouco sobre você"),
           "responder_perfil vazio usa a frase padrão")

        # 7. eh_pedido_explicito.
        for frase in (
            "guarda que eu prefiro respostas curtas",
            "Guarde isso na memória",
            "lembra que eu gosto de café",
            "Lembre-se de que meu projeto é o Zeus",
            "anota aí: reunião segunda",
            "Anote meu objetivo de aprender inglês",
            "por favor, guarda essa preferência",
            "termina isso e guarda o resultado",
        ):
            ok(eh_pedido_explicito(frase),
               "pedido explícito: %r" % frase)
        for frase in (
            "você lembra quando a gente falou de bitcoin?",
            "lembra disso?",
            "o que você sabe sobre mim?",
            "me conta uma piada",
            "qual é a previsão do tempo?",
            "",
            "eu guardo minhas senhas no cofre",
            "a lembrança daquele dia foi boa",
        ):
            ok(not eh_pedido_explicito(frase),
               "não é pedido explícito: %r" % frase)

        # 8. salvar sem B2 (só local) e carregar sem B2.
        p2 = perfil_vazio()
        p2 = atualizar_perfil(p2, "objetivos", "correr 5 km")
        ok(salvar_perfil(p2, caminho_local=local),
           "salvar só local devolve True")
        q4 = carregar_perfil(caminho_local=local)
        ok(q4["objetivos"] == ["correr 5 km"],
           "carregar só do local funciona")

    return passaram, total


if __name__ == "__main__":
    _passaram, _total = _testes()
    print("%d/%d testes OK" % (_passaram, _total))
    raise SystemExit(0 if _passaram == _total else 1)
