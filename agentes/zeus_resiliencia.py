"""Módulo de resiliência do Zeus 3.0.

Erros claros, anti-invenção, retry com espera crescente e fallback entre
provedores/fontes — para o orquestrador de evolução usar sempre que algo
pode falhar, sem que o usuário veja erro técnico cru nem resposta inventada.

Contratos compartilhados com os demais módulos do agente:
- Só stdlib. NUNCA importa streamlit, app.py nem bot_telegram.py.
- Nenhum segredo: nunca lê .streamlit/secrets.toml, nunca guarda chave no
  código e nunca inclui token/senha/chave em mensagem de erro ou log —
  qualquer substring suspeita é substituída por "[removido]".
- Sem rede. Todas as funções são puras ou recebem dependências injetáveis
  (memória, fontes, função de espera), para os testes rodarem offline.
- Funções que podem falhar devolvem dicts estruturados com "ok" (bool) e
  "erro" (str); não levantam exceção por falha esperada.
"""

from __future__ import annotations

import re
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional

__all__ = [
    "erro_amigavel",
    "verificar_afirmacao",
    "responder_sem_inventar",
    "tentar_com_retry",
    "executar_com_fallback",
    "registrar_falha",
    "formatar_log_falha",
]

# ---------------------------------------------------------------------------
# Higienização de segredos
# ---------------------------------------------------------------------------

# Padrões de valores que nunca podem aparecer em erro ou log.
_PADROES_SEGREDO = [
    # chave=valor / token: valor / senha = "valor" ...
    re.compile(
        r"(?i)(token|api[_-]?key|apikey|senha|password|passwd|secret|"
        r"chave|bearer|authorization|access[_-]?key)"
        r"(\s*[:=]\s*[\"']?)[^\"'\s,;]+"
    ),
    # Tokens conhecidos de serviços (GitHub, Slack, OpenAI...).
    re.compile(r"(?i)(sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{8,}|"
               r"gho_[A-Za-z0-9]{8,}|xox[baprs]-[A-Za-z0-9\-]{8,})"),
    # Sequência longa e sem espaços: provavelmente um token/hash.
    re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"),
]

_MARCADOR_REMOVIDO = "[removido]"


def _remover_segredos(texto: str) -> str:
    """Remove de um texto qualquer substring que pareça token/chave/senha.

    Mantém a chave do par (ex.: "token=") para a mensagem continuar
    legível, mas nunca o valor.
    """
    if not texto:
        return ""
    limpo = texto
    for padrao in _PADROES_SEGREDO:
        limpo = padrao.sub(
            lambda m: (m.group(1) + m.group(2) + _MARCADOR_REMOVIDO)
            if m.lastindex and m.lastindex >= 2
            else _MARCADOR_REMOVIDO,
            limpo,
        )
    return limpo


# ---------------------------------------------------------------------------
# 1. Erro amigável
# ---------------------------------------------------------------------------

def erro_amigavel(
    o_que_aconteceu: str,
    tentado=None,
    proximo_passo: str = "",
    detalhe_tecnico: str = "",
) -> str:
    """Monta uma mensagem de erro amigável e transparente.

    Estrutura fixa, sempre nesta ordem:
        "O que aconteceu: ..."
        "O que já foi tentado: ..." (lista, ou "nada ainda")
        "Próximo passo: ..."
    O detalhe técnico, se passado, vai separado ao fim, entre colchetes,
    e sem segredos. Nunca devolve mensagem vaga nem erro técnico cru.
    """
    acontecido = (o_que_aconteceu or "").strip()
    if not acontecido:
        acontecido = (
            "Algo não saiu como esperado, mas não sei dizer exatamente o quê."
        )

    if tentado is None:
        tentado_txt = "nada ainda"
    elif isinstance(tentado, (list, tuple)):
        itens = [str(item).strip() for item in tentado if str(item).strip()]
        tentado_txt = "; ".join(itens) if itens else "nada ainda"
    else:
        tentado_txt = str(tentado).strip() or "nada ainda"

    passo = (proximo_passo or "").strip()
    if not passo:
        passo = (
            "Me diga o que você estava tentando fazer quando isso aconteceu, "
            "para eu investigar com mais detalhes."
        )

    linhas = [
        f"O que aconteceu: {acontecido}",
        f"O que já foi tentado: {tentado_txt}",
        f"Próximo passo: {passo}",
    ]

    detalhe = _remover_segredos((detalhe_tecnico or "").strip())
    if detalhe:
        linhas.append(f"[detalhe técnico: {detalhe}]")

    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# 2. Anti-invenção: verificar afirmação
# ---------------------------------------------------------------------------

# Palavras comuns demais para servirem de evidência numa busca.
_STOPWORDS = {
    "a", "o", "os", "as", "um", "uma", "uns", "umas", "de", "do", "da",
    "dos", "das", "em", "no", "na", "nos", "nas", "por", "pelo", "pela",
    "para", "com", "sem", "que", "se", "e", "ou", "mas", "como", "qual",
    "quais", "quando", "onde", "quem", "isso", "isto", "esse", "essa",
    "aquele", "aquela", "ele", "ela", "eles", "elas", "eu", "voce", "você",
    "meu", "minha", "seu", "sua", "é", "e", "sao", "são", "foi", "ser",
    "ter", "tem", "têm", "vai", "vou", "não", "nao", "sim", "mais",
    "muito", "pouco", "já", "ja", "também", "tambem", "sobre", "entre",
    "até", "ate", "aos", "ao", "à", "pra", "pro",
}


def _normalizar(texto: str) -> str:
    """Minúsculas sem acento, para a busca não depender da grafia."""
    sem_acento = "".join(
        ch for ch in unicodedata.normalize("NFKD", texto or "")
        if not unicodedata.combining(ch)
    )
    return sem_acento.lower()


def _palavras_chave(texto: str) -> list[str]:
    """Palavras relevantes de um texto (sem stopwords, com 3+ letras)."""
    palavras = re.findall(r"[a-zà-ú0-9]+", _normalizar(texto))
    return [p for p in palavras if len(p) >= 3 and p not in _STOPWORDS]


def _contar_acertos(palavras: list[str], texto: str) -> tuple[int, int]:
    """Conta acertos exatos e parciais das palavras-chave num texto.

    Acerto exato: a palavra aparece inteira. Acerto parcial: a palavra é
    substring de outra palavra (ou vice-versa), ex. "gato" em "gatos".
    Retorna (exatos, parciais).
    """
    palavras_texto = set(re.findall(r"[a-zà-ú0-9]+", _normalizar(texto)))
    exatos = 0
    parciais = 0
    for palavra in palavras:
        if palavra in palavras_texto:
            exatos += 1
        elif len(palavra) >= 4 and any(
            palavra in outra or outra in palavra
            for outra in palavras_texto
            if len(outra) >= 4
        ):
            parciais += 1
    return exatos, parciais


def _acerto_forte(exatos: int, total_palavras: int) -> bool:
    """Um acerto é forte quando cobre a afirmação: 2+ palavras, ou todas
    elas quando a afirmação só tem uma palavra-chave."""
    if total_palavras <= 1:
        return exatos >= 1
    return exatos >= 2


def verificar_afirmacao(
    afirmacao: str,
    memoria=None,
    fontes=None,
) -> dict:
    """Verifica se uma informação está na memória ou nas fontes consultadas.

    Busca por palavras-chave nos fatos da memória (lista de {"p", "r"}) e
    nas fontes (lista de {"texto", "fonte"}). Retorna:
        {"sabe": bool, "confianca": "alta"|"media"|"baixa"|"desconhecida",
         "fonte": str, "falta": str}
    - alta: achou na memória, ou em 2 ou mais fontes.
    - média: achou em 1 fonte.
    - baixa: achou só termo parecido (acerto parcial).
    - desconhecida: não achou nada; "falta" diz o que falta verificar.
    """
    afirmacao = (afirmacao or "").strip()
    if not afirmacao:
        return {
            "sabe": False,
            "confianca": "desconhecida",
            "fonte": "",
            "falta": "A afirmação está vazia: não há o que verificar.",
        }

    palavras = _palavras_chave(afirmacao)
    if not palavras:
        return {
            "sabe": False,
            "confianca": "desconhecida",
            "fonte": "",
            "falta": (
                f"Não consegui extrair termos para verificar em: "
                f"'{afirmacao}'."
            ),
        }

    total = len(palavras)

    # --- memória: fatos {"p", "r"} -------------------------------------
    melhor_fato = ""
    melhor_acertos = 0
    acerto_parcial_memoria = False
    for fato in memoria or []:
        if not isinstance(fato, dict):
            continue
        texto_fato = " ".join(
            str(fato.get(campo, "")) for campo in ("p", "r")
        )
        exatos, parciais = _contar_acertos(palavras, texto_fato)
        if _acerto_forte(exatos, total) and exatos > melhor_acertos:
            melhor_acertos = exatos
            melhor_fato = texto_fato.strip()
        elif parciais:
            acerto_parcial_memoria = True

    if melhor_fato:
        return {
            "sabe": True,
            "confianca": "alta",
            "fonte": f"memória: {melhor_fato[:200]}",
            "falta": "",
        }

    # --- fontes consultadas: {"texto", "fonte"} -------------------------
    fontes_fortes: list[str] = []
    acerto_parcial_fonte = False
    for item in fontes or []:
        if not isinstance(item, dict):
            continue
        exatos, parciais = _contar_acertos(
            palavras, str(item.get("texto", ""))
        )
        if _acerto_forte(exatos, total):
            fontes_fortes.append(str(item.get("fonte", "fonte sem nome")))
        elif parciais:
            acerto_parcial_fonte = True

    if len(fontes_fortes) >= 2:
        return {
            "sabe": True,
            "confianca": "alta",
            "fonte": "fontes: " + "; ".join(fontes_fortes),
            "falta": "",
        }
    if len(fontes_fortes) == 1:
        return {
            "sabe": True,
            "confianca": "media",
            "fonte": f"fonte: {fontes_fortes[0]}",
            "falta": (
                "Só uma fonte confirma: vale conferir em outra fonte "
                "antes de tratar como certo."
            ),
        }

    if acerto_parcial_memoria or acerto_parcial_fonte:
        onde = "na memória" if acerto_parcial_memoria else "nas fontes"
        return {
            "sabe": False,
            "confianca": "baixa",
            "fonte": "",
            "falta": (
                f"Encontrei só um termo parecido {onde} para "
                f"'{afirmacao}'. Falta confirmar a informação exata "
                f"antes de afirmar."
            ),
        }

    return {
        "sabe": False,
        "confianca": "desconhecida",
        "fonte": "",
        "falta": (
            f"Não encontrei '{afirmacao}' na memória nem nas fontes "
            f"consultadas. Falta verificar essa informação antes de "
            f"afirmar qualquer coisa sobre ela."
        ),
    }


# ---------------------------------------------------------------------------
# 3. Responder sem inventar
# ---------------------------------------------------------------------------

def responder_sem_inventar(pergunta: str, o_que_falta: str) -> str:
    """Responde dizendo que não sabe, sem inventar a resposta.

    Diz o que falta para saber e o que o usuário pode fazer: ensinar com
    `aprenda:` ou pedir uma pesquisa. Nunca inventa a resposta.
    """
    pergunta = (pergunta or "").strip()
    falta = (o_que_falta or "").strip()
    if not falta:
        falta = "ainda não tenho essa informação registrada nem confirmada."

    partes = [
        "Não sei responder isso ainda.",
    ]
    if pergunta:
        partes.append(f"Sobre '{pergunta}': {falta}")
    else:
        partes.append(falta)
    partes.append(
        "Para eu aprender, me ensine com `aprenda: <fato>` — por exemplo, "
        "`aprenda: o aniversário da Maria é 12 de março` — ou me peça para "
        "pesquisar o assunto e eu volto com o que encontrar."
    )
    return " ".join(partes)


# ---------------------------------------------------------------------------
# 4. Retry com espera crescente
# ---------------------------------------------------------------------------

def tentar_com_retry(
    funcao: Callable[..., Any],
    tentativas: int = 3,
    espera_inicial: float = 1.0,
    fator: float = 2.0,
    excecoes=(Exception,),
    dormir: Optional[Callable[[float], None]] = None,
) -> dict:
    """Chama funcao() até dar certo ou acabarem as tentativas.

    A espera entre tentativas cresce: espera_inicial * fator**n
    (1s, 2s, 4s... com os padrões). `dormir` é uma função injetável de
    espera — nos testes, passe um mock para não dormir de verdade; se
    None, usa time.sleep. Retorna:
        {"ok": bool, "resultado": Any, "tentativas": int, "erro": str}
    Se a função levantar uma exceção fora de `excecoes`, não tenta de
    novo: devolve ok=False com a tentativa já feita.
    """
    max_tentativas = max(1, int(tentativas))
    esperar = dormir if dormir is not None else time.sleep

    ultimo_erro = ""
    for tentativa in range(1, max_tentativas + 1):
        try:
            resultado = funcao()
            return {
                "ok": True,
                "resultado": resultado,
                "tentativas": tentativa,
                "erro": "",
            }
        except excecoes as exc:  # noqa: BLE001 - erro esperado: registra
            ultimo_erro = _remover_segredos(str(exc) or exc.__class__.__name__)
        except Exception as exc:  # noqa: BLE001 - fora do escopo: não retry
            return {
                "ok": False,
                "resultado": None,
                "tentativas": tentativa,
                "erro": _remover_segredos(str(exc) or exc.__class__.__name__),
            }
        if tentativa < max_tentativas:
            esperar(float(espera_inicial) * (float(fator) ** (tentativa - 1)))

    return {
        "ok": False,
        "resultado": None,
        "tentativas": max_tentativas,
        "erro": ultimo_erro,
    }


# ---------------------------------------------------------------------------
# 5. Fallback entre provedores/fontes
# ---------------------------------------------------------------------------

def executar_com_fallback(funcoes: Iterable[Callable[..., Any]], **kwargs) -> dict:
    """Tenta cada callable em ordem até um dar certo.

    Dá certo quando não levanta exceção e o retorno não é vazio nem None
    (0 e False contam como resultado válido). Os mesmos kwargs são
    repassados para cada função. Retorna:
        {"ok": bool, "resultado": Any, "indice": int, "erros": [str, ...]}
    "indice" é a posição da função que deu certo, ou -1 se nenhuma deu.
    """
    lista = list(funcoes or [])
    erros: list[str] = []
    if not lista:
        return {
            "ok": False,
            "resultado": None,
            "indice": -1,
            "erros": ["nenhuma função de fallback informada"],
        }

    for indice, funcao in enumerate(lista):
        try:
            resultado = funcao(**kwargs)
        except Exception as exc:  # noqa: BLE001 - falha: tenta o próximo
            erros.append(
                _remover_segredos(str(exc) or exc.__class__.__name__)
            )
            continue
        if resultado is None:
            erros.append("retorno vazio (None)")
            continue
        if hasattr(resultado, "__len__") and len(resultado) == 0:
            erros.append("retorno vazio")
            continue
        return {
            "ok": True,
            "resultado": resultado,
            "indice": indice,
            "erros": erros,
        }

    return {
        "ok": False,
        "resultado": None,
        "indice": -1,
        "erros": erros,
    }


# ---------------------------------------------------------------------------
# 6. Registro de falha
# ---------------------------------------------------------------------------

def registrar_falha(
    onde: str,
    causa: str,
    acao: str,
    contexto=None,
) -> dict:
    """Registra uma falha de forma clara e estruturada.

    Retorna {"ts": ISO, "onde": onde, "causa": causa, "acao": acao,
    "contexto": contexto ou {}}. Causa e ação passam pela higienização
    de segredos antes de serem guardadas.
    """
    if isinstance(contexto, dict):
        ctx = dict(contexto)
    elif contexto is None:
        ctx = {}
    else:
        ctx = {"valor": contexto}

    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "onde": (onde or "").strip(),
        "causa": _remover_segredos((causa or "").strip()),
        "acao": _remover_segredos((acao or "").strip()),
        "contexto": ctx,
    }


def formatar_log_falha(registro: dict) -> str:
    """Formata um registro de falha numa linha legível.

    Formato: "[ts] onde — causa (ação: acao)".
    """
    registro = registro or {}
    ts = registro.get("ts", "")
    onde = registro.get("onde", "")
    causa = registro.get("causa", "")
    acao = registro.get("acao", "")
    return f"[{ts}] {onde} — {causa} (ação: {acao})"


# ---------------------------------------------------------------------------
# Demonstração / testes (sem rede, sem segredos)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    testes_passaram = 0

    def _checar(nome: str, condicao: bool) -> None:
        global testes_passaram
        assert condicao, f"FALHOU: {nome}"
        testes_passaram += 1
        print(f"  ok — {nome}")

    print("zeus_resiliencia — testes (sem rede, sem segredos)")

    # 1. erro_amigavel: estrutura completa, sem detalhe técnico cru.
    msg = erro_amigavel(
        "Não consegui salvar o fato na memória do Backblaze B2.",
        tentado=["tentativa de escrita na memória", "nova tentativa após 2s"],
        proximo_passo="Verifique se o B2 está acessível e tente de novo em instantes.",
        detalhe_tecnico="ConnectionError: token=abc123def456ghi789jkl012mno345pq (B2)",
    )
    _checar("erro_amigavel tem 'O que aconteceu:'", "O que aconteceu:" in msg)
    _checar("erro_amigavel tem 'O que já foi tentado:'", "O que já foi tentado:" in msg)
    _checar("erro_amigavel lista o tentado", "tentativa de escrita" in msg)
    _checar("erro_amigavel tem 'Próximo passo:'", "Próximo passo:" in msg)
    _checar("erro_amigavel não vaza o token", "abc123def456" not in msg)
    _checar("erro_amigavel marca o segredo removido", "[removido]" in msg)
    _checar("erro_amigavel traz detalhe entre colchetes", "[detalhe técnico:" in msg)
    msg_nada = erro_amigavel("A pesquisa não retornou nada.")
    _checar("erro_amigavel sem tentado diz 'nada ainda'", "nada ainda" in msg_nada)
    _checar("erro_amigavel sem detalhe não tem colchetes", "[" not in msg_nada)

    # 2. verificar_afirmacao: alta na memória, média em 1 fonte, desconhecida.
    memoria = [
        {"p": "Danilo", "r": "gosta de café forte pela manhã", "ts": "2026-12-06"},
        {"p": "Zeus", "r": "roda no Streamlit", "ts": "2026-12-06"},
    ]
    alta = verificar_afirmacao("Danilo gosta de café forte", memoria=memoria)
    _checar("verificar na memória -> alta", alta["confianca"] == "alta")
    _checar("verificar na memória -> sabe", alta["sabe"] is True)
    _checar("verificar na memória cita a fonte", "memória" in alta["fonte"])

    fontes = [
        {"texto": "O céu de Brasília fica azul no inverno.", "fonte": "guia de Brasília"},
    ]
    media = verificar_afirmacao("céu de Brasília azul no inverno", fontes=fontes)
    _checar("verificar em 1 fonte -> média", media["confianca"] == "media")
    _checar("verificar em 1 fonte -> sabe", media["sabe"] is True)

    duas_fontes = fontes + [
        {"texto": "No inverno, o céu de Brasília é bem azul.", "fonte": "blog de viagem"},
    ]
    alta_fontes = verificar_afirmacao("céu de Brasília azul no inverno", fontes=duas_fontes)
    _checar("verificar em 2 fontes -> alta", alta_fontes["confianca"] == "alta")

    nada = verificar_afirmacao(
        "a capital da Atlântida fica na lua", memoria=memoria, fontes=fontes
    )
    _checar("verificar sem achado -> desconhecida", nada["confianca"] == "desconhecida")
    _checar("verificar sem achado -> não sabe", nada["sabe"] is False)
    _checar("verificar sem achado diz o que falta", "falta" in nada and nada["falta"] != "")

    parecido = verificar_afirmacao("o vizinho gosta de cafés", memoria=memoria)
    _checar("termo só parecido -> baixa", parecido["confianca"] == "baixa")

    # 3. responder_sem_inventar: não inventa, orienta o usuário.
    resp = responder_sem_inventar(
        "qual é a capital da Atlântida?",
        "Não encontrei essa informação na memória nem nas fontes consultadas.",
    )
    _checar("responder_sem_inventar diz que não sabe", "Não sei" in resp)
    _checar("responder_sem_inventar não inventa resposta",
            "lua" not in resp.lower()
            and "A capital da Atlântida é" not in resp)
    _checar("responder_sem_inventar ensina aprenda:", "aprenda:" in resp)
    _checar("responder_sem_inventar sugere pesquisar", "pesquisar" in resp)

    # 4. tentar_com_retry: falha 2x e acerta na 3ª, com dormir mockado.
    esperas: list[float] = []
    chamadas = {"n": 0}

    def _instavel():
        chamadas["n"] += 1
        if chamadas["n"] < 3:
            raise ConnectionError("rede caiu")
        return "deu certo"

    ok_retry = tentar_com_retry(
        _instavel, tentativas=3, espera_inicial=1.0, fator=2.0,
        dormir=esperas.append,
    )
    _checar("retry acerta na 3ª", ok_retry["ok"] is True)
    _checar("retry devolve o resultado", ok_retry["resultado"] == "deu certo")
    _checar("retry contou 3 tentativas", ok_retry["tentativas"] == 3)
    _checar("retry esperou 1s e depois 2s (sem dormir de verdade)",
            esperas == [1.0, 2.0])

    def _sempre_falha():
        raise ValueError("sempre quebra")

    falha_retry = tentar_com_retry(
        _sempre_falha, tentativas=3, dormir=lambda s: None
    )
    _checar("retry que sempre falha -> ok=False", falha_retry["ok"] is False)
    _checar("retry que sempre falha tentou 3 vezes", falha_retry["tentativas"] == 3)
    _checar("retry que sempre falha traz o erro", "sempre quebra" in falha_retry["erro"])

    # Exceção fora de `excecoes` não gera retry.
    fora = tentar_com_retry(
        lambda: (_ for _ in ()).throw(KeyError("inesperado")),
        tentativas=3, excecoes=(ValueError,), dormir=lambda s: None,
    )
    _checar("exceção fora do escopo não tenta de novo", fora["tentativas"] == 1)
    _checar("exceção fora do escopo -> ok=False", fora["ok"] is False)

    # 5. executar_com_fallback: primeira falha, segunda acerta.
    def _provedor_a(**kw):
        raise RuntimeError("provedor A fora do ar")

    def _provedor_b(**kw):
        return f"resposta do B (tema={kw.get('tema')})"

    fb = executar_com_fallback([_provedor_a, _provedor_b], tema="café")
    _checar("fallback acerta no segundo", fb["ok"] is True)
    _checar("fallback devolve o resultado do segundo",
            fb["resultado"] == "resposta do B (tema=café)")
    _checar("fallback registra o índice certo", fb["indice"] == 1)
    _checar("fallback guarda o erro do primeiro", len(fb["erros"]) == 1)

    fb_vazio = executar_com_fallback([lambda **kw: None, lambda **kw: ""])
    _checar("fallback com só retorno vazio -> ok=False", fb_vazio["ok"] is False)
    _checar("fallback com só retorno vazio -> indice -1", fb_vazio["indice"] == -1)
    fb_zero = executar_com_fallback([lambda **kw: 0])
    _checar("fallback aceita 0 como resultado válido", fb_zero["ok"] is True)

    # 6. registrar_falha + formatar_log_falha.
    reg = registrar_falha(
        onde="salvar na memória (B2)",
        causa="timeout ao escrever memoria/fatos.json",
        acao="tentar de novo com retry e avisar o usuário",
        contexto={"tentativas": 3},
    )
    _checar("registrar_falha tem ts ISO", "T" in reg["ts"])
    _checar("registrar_falha guarda onde/causa/acao",
            reg["onde"] == "salvar na memória (B2)"
            and "timeout" in reg["causa"]
            and "retry" in reg["acao"])
    _checar("registrar_falha guarda o contexto", reg["contexto"] == {"tentativas": 3})
    reg_sem_ctx = registrar_falha("x", "y", "z")
    _checar("registrar_falha sem contexto usa {}", reg_sem_ctx["contexto"] == {})

    linha = formatar_log_falha(reg)
    _checar("formatar_log_falha segue o formato",
            linha.startswith(f"[{reg['ts']}] salvar na memória (B2) — ")
            and "(ação: tentar de novo com retry e avisar o usuário)" in linha)

    print(f"\n{testes_passaram} testes passaram.")
