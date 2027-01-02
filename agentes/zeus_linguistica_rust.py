"""Chamador Rust da linguistica (Hefesto d80f4271, trocas 1+2, 01/01/2027).

Troca 1: decompor()/bloco_prompt() pelo binario Rust
zeus-chat-linguistica-sombra (linha de texto puro).
Troca 2 (bloco contexto): historico/lista/memoria/correcao/
continuacao + estado de dialogo tipado pelo MESMO binario
(linha JSON {"op","texto","contexto"}). Correcao e supersessao:
valor novo vigente, antigo supersedido, nunca aprendido.
Anti-contaminacao: so fala do Danilo muta estado; eco do Zeus e
TV desligada nao viram item/aparelho Spotify.

Qualquer falha do binario (ausente, timeout, JSON invalido,
exit != 0) cai no Python puro zeus_linguistica: o servidor nunca
fica sem linguistica por causa do Rust. Resultado None do Rust
em lista/memoria/continuacao tambem consulta o Python (rede de
seguranca); correcao None do Rust e autoritativo (o Python tinha
o bug "nao e terca, e quinta" -> "fica terca").

Rollback sem publicar codigo novo: ZEUS_LINGUISTICA_RUST=0 desliga
tudo; ZEUS_CONTEXTO_RUST=0 desliga so o bloco 2 (volta troca 1);
ZEUS_DONO_RUST=0 so o bloco 3; ZEUS_LISTA_RUST=0 so o bloco 4
(lista estruturada; dono nao responde lista, Python puro nela);
apagar este arquivo volta ao Python puro.
Binario: ZEUS_LINGUISTICA_RUST_BIN ou agentes/zeus-chat-linguistica-sombra
ao lado deste modulo. Nao toca trade, nao grava nada, sem rede.
"""
import functools
import hashlib
import json
import time
import os
import subprocess

# Bloco1 (Danilo 02/01 10:31 sequencial): zeus_linguistica.py
# EXCLUIDO da rota. Linguistica e do binario Rust; sem binario,
# devolve vazio/None e a rota normal segue (sem Python escondido).

_TIMEOUT_S = 0.5
_TIMEOUT_DONO_S = 1.5  # bloco5: dono/lista nao cai no fallback por spawn lento


def _ligado():
    return os.getenv("ZEUS_LINGUISTICA_RUST", "1").strip() != "0"


def _binario():
    caminho = os.getenv("ZEUS_LINGUISTICA_RUST_BIN", "").strip()
    if caminho:
        return caminho
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "zeus-chat-linguistica-sombra")


@functools.lru_cache(maxsize=256)
def _rust(texto):
    """JSON do binario ou None (fallback). Cache: o servidor chama
    decompor varias vezes na mesma frase."""
    if not _ligado() or not (texto or "").strip():
        return None
    try:
        r = subprocess.run([_binario()], input=texto + "\n",
                           capture_output=True, text=True,
                           timeout=_TIMEOUT_S)
        if r.returncode != 0:
            return None
        dados = json.loads(r.stdout.strip().splitlines()[0])
        return dados if isinstance(dados, dict) else None
    except Exception:
        return None


def fonte(texto):
    """'rust' se o binario respondeu esta frase, senao 'python'."""
    return "rust" if _rust(texto) else "python"


def decompor(texto, contexto=None):
    """So Rust (bloco1): campos do binario + estado do bloco2.
    Sem binario: dict minimo honesto, fonte_linguistica=ausente."""
    r = _rust(texto)
    if not r:
        return {"intencoes": [], "sequencia": [], "continuacao": "",
                "correcao": "", "pagar_apagar": "", "recuperar": False,
                "referencias": [], "multi": False,
                "fonte_linguistica": "ausente"}
    d = {"intencoes": list(r.get("intencoes") or []),
         "sequencia": list(r.get("sequencia") or []),
         "continuacao": r.get("continuacao") or "",
         "correcao": (texto or "").strip()[:90] if r.get("correcao") else "",
         "pagar_apagar": r.get("pagar_apagar") or "",
         "recuperar": bool(r.get("recuperar")),
         "referencias": sorted(set(r.get("referencias") or [])),
         "intencao_rust": r.get("intencao", ""),
         "pragmatica": r.get("pragmatica", {}),
         "fonte_linguistica": "rust"}
    d["multi"] = len(d["intencoes"]) >= 2
    est = estado_dialogo(texto, contexto)
    if est:
        d["estado_dialogo"] = est
        d["fonte_contexto"] = "rust"
        if est.get("topico_recente"):
            d["topico_contexto"] = est["topico_recente"][:160]
        resolvidas = {}
        for ref in d["referencias"]:
            if ref not in ("depois", "antes") and d.get("topico_contexto"):
                resolvidas[ref] = d["topico_contexto"]
        d["referencias_resolvidas"] = resolvidas
    return d


def bloco_prompt(texto, contexto=None):
    bloco = ""  # bloco1: prompt so com extras do Rust
    r = _rust(texto)
    if not r:
        return bloco
    p = r.get("pragmatica") or {}
    extras = []
    if p.get("clarificar"):
        extras.append("- CLARIFICAR (ambiguo+destrutivo): pergunta o que "
                      "e antes de executar; nao apaga/envia no chute")
    if p.get("ack") == "sim":
        extras.append("- ACK: Danilo confirmou (beleza/bora); executa o "
                      "combinado, nao repergunta")
    elif p.get("ack") == "segurar":
        extras.append("- SEGURAR: Danilo pediu pausa/correcao; para e "
                      "ouve a correcao antes de agir")
    if p.get("humor") == "desabafo":
        extras.append("- DESABAFO: so acolhe, nao propoe conserto nem "
                      "executa nada")
    if p.get("ops"):
        extras.append("- OPS %s: estado do sistema dito por ele; "
                      "confere no contexto recente antes de concluir"
                      % p["ops"])
    if p.get("precisa_contexto_recente") and not p.get("clarificar"):
        extras.append("- REFERENCIA ao contexto recente: resolve pelo "
                      "historico desta conversa, nao inventa")
    est = estado_dialogo(texto, contexto)
    if est:
        if est.get("projeto"):
            linha = "- ESTADO projeto: " + est["projeto"]
            if est.get("objetivo"):
                linha += "; objetivo: " + est["objetivo"]
            extras.append(linha)
        if est.get("pendentes"):
            extras.append("- ESTADO pendentes: " + ", ".join(est["pendentes"]))
        if est.get("feitos"):
            extras.append("- ESTADO ja feito (fora da pendencia): "
                          + ", ".join(est["feitos"]))
        corr = est.get("correcao") or {}
        if corr.get("vigente"):
            extras.append("- ESTADO correcao vigente: %s (supersedido: %s; "
                          "o supersedido NAO vale, nao aprende)"
                          % (corr["vigente"], corr.get("supersedido") or "-"))
        if est.get("fila"):
            extras.append("- ESTADO fila guardada na ordem: "
                          + " -> ".join(est["fila"])
                          + ("; SEM aparelho ativo (TV desligada nao e "
                             "aparelho Spotify)" if est.get(
                                 "fila_guardada_sem_aparelho") else ""))
        elif est.get("tv_desligada"):
            extras.append("- ESTADO TV desligada: nao e aparelho Spotify, "
                          "nao captura a TV como destino de musica")
    if not extras:
        return bloco
    if not bloco:
        bloco = "LINGUISTICA (estrutura do pedido do Danilo, respeite tudo):"
    return bloco + "\n" + "\n".join(extras)


# --- bloco 2: contexto/historico/lista/memoria/correcao no Rust ---
def _contexto_ligado():
    return _ligado() and os.getenv("ZEUS_CONTEXTO_RUST", "1").strip() != "0"


def _contexto_enxuto(contexto):
    """Bloco5: poda de contexto (janela recente + falas de lista
    fixadas, pares atomicos). Foto/base64 e campos alheios nao vao
    ao binario: payload gigante estourava timeout e a rota viva
    caia no fallback Python com eco "qual nome"."""
    if not isinstance(contexto, dict):
        return contexto
    enxuto = {}
    for chave in ("ultimas", "historico", "mensagens", "conversa",
                  "turnos"):
        v = contexto.get(chave)
        if isinstance(v, list) and v:
            falas = []
            for item in v:
                if isinstance(item, dict):
                    quem = str(item.get("de") or item.get("quem") or
                               item.get("papel") or item.get("role") or
                               item.get("autor") or "")
                    texto = str(item.get("texto") or item.get("conteudo")
                                or item.get("content") or
                                item.get("resposta") or
                                item.get("mensagem") or "")[:1200]
                else:
                    quem, texto = "", str(item or "")[:1200]
                if texto.strip():
                    falas.append({"de": quem, "texto": texto})
            fixas = [f for f in falas[:-12]
                     if "lista" in f["texto"].lower()][-6:]
            enxuto[chave] = fixas + falas[-18:]
            # bloco5: nao para na 1a chave; ultimas e historico
            # podem divergir e a lista estar so numa delas.
    for chave in ("topico", "assunto", "ultima_resposta",
                  "resposta_anterior"):
        if contexto.get(chave):
            enxuto[chave] = str(contexto[chave])[:600]
    return enxuto


# bloco6 instrumentacao: ultimo dono/lista (op/tipo/ms/erro) p/
# /prova; cache SO de sucesso (None de timeout envenenava a rota
# viva: mesma pergunta nunca mais chamava o Rust no processo).
_DIAG = {"op": None, "tipo": None, "ms": None, "erro": None,
         "chamadas": 0, "falhas": 0}
_CACHE_CTX = {}


def diag():
    b = _binario()
    def _sha(caminho):
        try:
            with open(caminho, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()[:16]
        except Exception:
            return None
    return dict(_DIAG, chamador_sha256_16=_sha(os.path.abspath(__file__)),
                binario_sha256_16=_sha(b),
                binario_executavel=os.access(b, os.X_OK))


def _rust_ctx(pedido_json, timeout_s=_TIMEOUT_S):
    """Pedido JSON de uma linha ao binario; dict ou None (fallback)."""
    if not _contexto_ligado():
        return None
    if pedido_json in _CACHE_CTX:
        return _CACHE_CTX[pedido_json]
    t0 = time.monotonic()
    try:
        r = subprocess.run([_binario()], input=pedido_json + "\n",
                           capture_output=True, text=True,
                           timeout=timeout_s)
        if r.returncode != 0:
            raise RuntimeError("exit %s" % r.returncode)
        dados = json.loads(r.stdout.strip().splitlines()[0])
        if not isinstance(dados, dict):
            raise RuntimeError("json nao-dict")
    except Exception as e:
        _DIAG.update(ms=int((time.monotonic() - t0) * 1000),
                     erro=type(e).__name__, falhas=_DIAG["falhas"] + 1)
        return None
    if len(_CACHE_CTX) > 256:
        _CACHE_CTX.clear()
    _CACHE_CTX[pedido_json] = dados
    _DIAG.update(ms=int((time.monotonic() - t0) * 1000), erro=None)
    return dados


_rust_ctx.cache_clear = _CACHE_CTX.clear  # compat testes


def _ctx(op, texto, contexto=None, extra=None):
    pedido = {"op": op, "texto": texto or "",
              "contexto": _contexto_enxuto(contexto)}
    if extra:
        pedido.update(extra)
    try:
        chave = json.dumps(pedido, ensure_ascii=False, sort_keys=True,
                           default=str)
    except Exception:
        return None
    d = _rust_ctx(chave, _TIMEOUT_DONO_S if op in
                  ("dono", "lista", "resposta_lista_contexto")
                  else _TIMEOUT_S)
    if op in ("dono", "lista", "resposta_lista_contexto"):
        res = (d or {}).get("resultado") or {}
        _DIAG.update(op=op, chamadas=_DIAG["chamadas"] + 1,
                     tipo=res.get("tipo") or res.get("acao"))
    return d


def estado_dialogo(texto, contexto=None):
    """Estado tipado (projeto/objetivo/itens/correcao/fila/eventos)
    ou None se o Rust nao respondeu. So leitura, nao grava nada."""
    d = _ctx("estado", texto, contexto)
    if d and isinstance(d.get("estado"), dict):
        return d["estado"]
    return None


def _resposta_rust(op, texto, contexto, fn_python=None, autoritativo=False):
    # blocos2-4: so Rust; sem binario/resultado, None (rota segue)
    d = _ctx(op, texto, contexto)
    if d is None:
        return None
    resultado = d.get("resultado")
    if isinstance(resultado, dict) and resultado.get("resposta"):
        return resultado
    return None


def resposta_continuacao(texto, contexto=None):
    return _resposta_rust("resposta_continuacao", texto, contexto)


def _lista_ligado():
    return _ligado() and os.getenv("ZEUS_LISTA_RUST", "1").strip() != "0"


def lista_rust(texto, contexto=None):
    """Bloco 4: estado estruturado lista/projeto (tipo/resposta/
    estado_lista com itens pendente|feito, pendentes, feitos,
    eventos) ou None. Rollback so do bloco 4: ZEUS_LISTA_RUST=0
    (resposta_lista_contexto volta ao Python puro e o dono Rust
    nao responde lista; TV/fila do bloco 3 seguem)."""
    if not _lista_ligado():
        return None
    d = _ctx("lista", texto, contexto)
    if d and isinstance(d.get("resultado"), dict) \
            and d["resultado"].get("resposta"):
        return d["resultado"]
    return None


def resposta_lista_contexto(texto, contexto=None):
    if not _lista_ligado():
        return None
    r = lista_rust(texto, contexto)
    if r:
        # mesma forma do Python (paridade): sem estado_lista extra
        return {"resposta": r["resposta"], "acao": r["acao"],
                "fonte": r["fonte"]}
    return _resposta_rust("resposta_lista_contexto", texto, contexto)


def resposta_memoria_contexto(texto, contexto=None):
    return _resposta_rust("resposta_memoria_contexto", texto, contexto)


def resposta_memoria_geral(texto, contexto=None):
    return _resposta_rust("resposta_memoria_geral", texto, contexto)


def resposta_correcao_contexto(texto, contexto=None):
    # autoritativo: None do Rust nao cai no Python (bug fica-terca)
    return _resposta_rust("resposta_correcao_contexto", texto, contexto,
                          autoritativo=True)


def _historico(contexto=None):
    d = _ctx("historico", "", contexto)
    if d and isinstance(d.get("resultado"), list):
        return d["resultado"]
    return []


def _itens_lista(texto):
    d = _ctx("itens_lista", texto)
    if d and isinstance(d.get("resultado"), list):
        return d["resultado"]
    return []


def _feitos_lista(texto, itens):
    d = _ctx("feitos_lista", texto, extra={"itens": list(itens or [])})
    if d and isinstance(d.get("resultado"), list):
        return d["resultado"]
    return []


def _projeto_objetivo(texto):
    d = _ctx("projeto_objetivo", texto)
    if d and isinstance(d.get("resultado"), list) \
            and len(d["resultado"]) == 2:
        return tuple(d["resultado"])
    return ("", "")


# --- bloco 3: dono deterministico fila/lista/TV no Rust ---
def dono_rust(texto, contexto=None, pendente=False, pendente_texto=""):
    """Decisao tipada do dono (tv_quebrada/tv_spotify/lista_faltantes/
    fila_guardar/fila_repetida/fila_estado/desambiguar) ou None.
    None/falha = dono Python conversa19 segue (fallback).
    Rollback so do bloco 3: ZEUS_DONO_RUST=0."""
    if not _ligado() or os.getenv("ZEUS_DONO_RUST", "1").strip() == "0":
        return None
    d = _ctx("dono", texto, contexto,
             extra={"pendente": bool(pendente),
                    "pendente_texto": pendente_texto or "",
                    "lista_rust": _lista_ligado()})
    if d and isinstance(d.get("resultado"), dict) \
            and d["resultado"].get("resposta"):
        return d["resultado"]
    return None


# --- bloco 9: memoria Neuralese uso vivo no Rust ---
def memoria_rust(texto, fichas, entidades=None, numeros=None, agora=None):
    """Escolhe ficha por situacao/parafrase sem LLM. fichas =
    lista compacta (id/conceitos/entidades/exemplos/parafrases/
    status/confianca/expira_em/tipo/assunto/numeros/acertos/erros).
    None/falha = buscar Python segue. Rollback: ZEUS_MEMORIA_RUST=0."""
    if not _ligado() or os.getenv("ZEUS_MEMORIA_RUST", "1").strip() == "0":
        return None
    pedido = {"op": "memoria_fichas", "texto": texto or "",
              "entidades": list(entidades or []),
              "numeros": list(numeros or []),
              "agora": int(agora or time.time()),
              "fichas": list(fichas or [])[:300]}
    try:
        chave = json.dumps(pedido, ensure_ascii=False, sort_keys=True,
                           default=str)
    except Exception:
        return None
    # sem cache: fichas mudam apos restart/uso; chave ja e o estado
    _CACHE_CTX.pop(chave, None)
    d = _rust_ctx(chave, _TIMEOUT_DONO_S)
    res = (d or {}).get("resultado")
    _DIAG.update(op="memoria_fichas", chamadas=_DIAG["chamadas"] + 1,
                 tipo=(res or {}).get("ficha_id") if isinstance(res, dict)
                 else None)
    return res if isinstance(res, dict) and res.get("ficha_id") else None


# --- bloco 10: ordem de rota memoria x pesquisa/compra no Rust ---
def rota_ordem_rust(texto):
    """Decisao tipada memoria_primeiro|pesquisa_primeiro|normal.
    Sintoma/parafrase estavel consulta a ficha ANTES da captura
    pesquisa/compra; volatil/preco/compra segue busca viva.
    None/falha = ordem antiga (pesquisa primeiro).
    Rollback so do bloco 10: ZEUS_ROTA_RUST=0."""
    if not _ligado() or os.getenv("ZEUS_ROTA_RUST", "1").strip() == "0":
        return None
    d = _ctx("rota_ordem", texto)
    res = (d or {}).get("resultado")
    _DIAG.update(op="rota_ordem", chamadas=_DIAG["chamadas"] + 1,
                 tipo=(res or {}).get("ordem") if isinstance(res, dict)
                 else None)
    return res if isinstance(res, dict) and res.get("ordem") else None


# --- bloco 11: gate de evidencia da compra no Rust ---
def gate_compra_rust(texto, resposta):
    """Compra so completa com preco E fonte URL na resposta.
    None/falha = servidor usa guarda Python equivalente.
    Rollback: ZEUS_GATE_COMPRA_RUST=0."""
    if not _ligado() or os.getenv("ZEUS_GATE_COMPRA_RUST", "1").strip() == "0":
        return None
    d = _ctx("gate_compra", texto, extra={"resposta": resposta or ""})
    res = (d or {}).get("resultado")
    _DIAG.update(op="gate_compra", chamadas=_DIAG["chamadas"] + 1,
                 tipo="completo" if isinstance(res, dict)
                 and res.get("completo") else "parcial")
    return res if isinstance(res, dict) and "completo" in res else None


# --- bloco 20: plano de execucao da fila Spotify no Rust ---
def fila_plano_rust(aparelho):
    """Estrategias ordenadas p/ executor vivo; None = plano Python
    equivalente no servidor. Rollback: ZEUS_FILA_RUST=0."""
    if not _ligado() or os.getenv("ZEUS_FILA_RUST", "1").strip() == "0":
        return None
    d = _ctx("fila_plano", "", extra={"aparelho": aparelho or {}})
    res = (d or {}).get("resultado")
    _DIAG.update(op="fila_plano", chamadas=_DIAG["chamadas"] + 1,
                 tipo=(res or {}).get("motivo") if isinstance(res, dict)
                 else None)
    return res if isinstance(res, dict) and "estrategias" in res else None


# --- donos 31-44 no processo Rust (ordem Danilo 02/01 10:27-10:29:
# Rust de verdade, bloco validado => Python correspondente excluido).
# Offline: resposta completa do binário. Rede (31/33/36/37/38):
# decisão + formatação do Rust (rede.rs); Python só IO HTTPS cru
# entregando payload bruto (ressalva TLS std sem crate).
# Rollback: ZEUS_DONOS3144_RUST=0 volta ao Python restante.
_DIAG3144 = {"dono": None, "tipo": None, "fonte": None, "ms": None,
             "chamadas": 0, "respostas_rust": 0, "decisoes_rede": 0,
             "sem_dono": 0, "falhas": 0}


def diag3144():
    d = diag()
    return dict(_DIAG3144, binario_sha256_16=d.get("binario_sha256_16"),
                binario_executavel=d.get("binario_executavel"))


def _dono3144_ligado():
    return _ligado() and os.getenv("ZEUS_DONOS3144_RUST", "1").strip() != "0"


def dono3144_rust(texto, contexto=None, anterior="", agora_iso=""):
    """Dict {dono,tipo,fonte:rust,rede,resposta,acao,fonte_resposta}
    ou None (não é dono 31-44 / binário fora: rota normal segue)."""
    if not _dono3144_ligado() or not (texto or "").strip():
        return None
    pedido = {"op": "dono3144", "texto": texto,
              "contexto": _contexto_enxuto(contexto),
              "anterior": (anterior or "")[:4000],
              "agora": agora_iso or ""}
    try:
        chave = json.dumps(pedido, ensure_ascii=False, sort_keys=True,
                           default=str)
    except Exception:
        return None
    _CACHE_CTX.pop(chave, None)  # agora muda; sem replay velho
    t0 = time.monotonic()
    d = _rust_ctx(chave, _TIMEOUT_DONO_S)
    ms = int((time.monotonic() - t0) * 1000)
    res = (d or {}).get("resultado")
    _DIAG3144["chamadas"] += 1
    _DIAG3144["ms"] = ms
    if not isinstance(res, dict) or not res.get("dono"):
        if d is None:
            _DIAG3144["falhas"] += 1
        else:
            _DIAG3144["sem_dono"] += 1
        return None
    _DIAG3144.update(dono=res.get("dono"), tipo=res.get("tipo"),
                     fonte="rust")
    if res.get("rede"):
        _DIAG3144["decisoes_rede"] += 1
    elif res.get("resposta"):
        _DIAG3144["respostas_rust"] += 1
    _DIAG.update(op="dono3144", chamadas=_DIAG["chamadas"] + 1,
                 tipo="%s:%s" % (res.get("dono"), res.get("tipo")))
    return res


def anuncio31_rust(texto):
    """Decisão anúncio31 no Rust: 'aluguel'|'loja'|None.
    None também quando binário fora (servidor cai no Python)."""
    if not _dono3144_ligado() or not (texto or "").strip():
        return None
    pedido = {"op": "anuncio31", "texto": texto}
    try:
        chave = json.dumps(pedido, ensure_ascii=False, sort_keys=True)
    except Exception:
        return None
    d = _rust_ctx(chave, _TIMEOUT_S)
    res = (d or {}).get("resultado")
    if isinstance(res, dict) and res.get("tipo"):
        _DIAG3144.update(dono="anuncio31", tipo=res.get("tipo"),
                         fonte="rust")
        return res["tipo"]
    return None


# --- restos 0-44: formatação de rede 31/33/36/37/38 e
# persistência de nomes da fila 29-30 no Rust. Python só IO
# HTTPS cru (busca o texto bruto dos pedidos que o Rust monta e
# entrega o payload sem interpretar) e só grava os bytes que o
# Rust serializa/valida. Ressalva TLS: std Rust sem TLS/crate
# neste binário; HTTPS segue no urllib até crate TLS auditada.
# Rollback: ZEUS_REDE_RUST=0 / ZEUS_FILA_ESTADO_RUST=0 (sem
# formatação/persistência Python escondida: rota honesta segue).
_DIAG_REDE = {"dono": None, "tipo": None, "fonte": None, "ms": None,
              "preparacoes": 0, "formatacoes": 0, "falhas": 0}
_DIAG_FILA_ESTADO = {"acao": None, "fonte": None, "ms": None,
                     "chamadas": 0, "falhas": 0, "bytes": 0}


def diag_rede():
    # correcao restos: /prova em processo fresco mostrava
    # fonte=None (diag nasce vazio). Amostra viva no binario
    # (preparar anuncio31, sem rede) prova fonte=rust; binario
    # fora = fonte segue None, honesto.
    if not _DIAG_REDE.get("fonte"):
        try:
            preparar_rede_rust("anuncio31",
                               "melhor preco roteador wifi 6")
        except Exception:
            pass
    d = diag()
    return dict(_DIAG_REDE, binario_sha256_16=d.get("binario_sha256_16"),
                binario_executavel=d.get("binario_executavel"))


def diag_fila_estado():
    if not _DIAG_FILA_ESTADO.get("fonte"):
        try:
            fila_estado_rust("canonica", pend={
                "uris": ["spotify:track:prova"],
                "nomes": ["prova - rust"],
                "texto": "prova fila rust"})
        except Exception:
            pass
    d = diag()
    return dict(_DIAG_FILA_ESTADO,
                binario_sha256_16=d.get("binario_sha256_16"),
                binario_executavel=d.get("binario_executavel"))


def _pedido_rust(pedido, timeout_s=2.5):
    try:
        chave = json.dumps(pedido, ensure_ascii=False, sort_keys=True,
                           default=str)
    except Exception:
        return None
    _CACHE_CTX.pop(chave, None)  # payload/estado muda; sem replay
    d = _rust_ctx(chave, timeout_s)
    res = (d or {}).get("resultado")
    return res if isinstance(res, dict) else None


def preparar_rede_rust(dono, texto, contexto=None, anterior="",
                       agora_iso=""):
    """Pedidos HTTPS crus {chave,url,metodo,corpo} + preparação
    (cidade/offset/categoria/tema) decididos no Rust, ou None."""
    if not _dono3144_ligado() or \
            os.getenv("ZEUS_REDE_RUST", "1").strip() == "0":
        return None
    t0 = time.monotonic()
    res = _pedido_rust({"op": "preparar_rede", "dono": dono,
                        "texto": texto or "",
                        "contexto": _contexto_enxuto(contexto),
                        "anterior": (anterior or "")[:4000],
                        "agora": agora_iso or ""})
    _DIAG_REDE.update(
        ms=int((time.monotonic() - t0) * 1000),
        preparacoes=_DIAG_REDE["preparacoes"] + 1)
    if not res:
        _DIAG_REDE["falhas"] += 1
        return None
    _DIAG_REDE.update(dono=res.get("dono"), tipo=res.get("tipo"),
                      fonte="rust")
    return res


def formatar_rede_rust(dono, texto, payload, contexto=None,
                       anterior="", agora_iso="", cache=None,
                       tipo=""):
    """Resposta formatada no Rust (fonte=rust) a partir do payload
    cru/fixture, ou None (binário fora: sem formatação Python)."""
    if not _dono3144_ligado() or \
            os.getenv("ZEUS_REDE_RUST", "1").strip() == "0":
        return None
    t0 = time.monotonic()
    _modo = (payload or {}).get("modo") if isinstance(payload, dict) else ""
    res = _pedido_rust({"op": "formatar_rede", "dono": dono,
                        "texto": texto or "", "tipo": tipo or "",
                        "contexto": _contexto_enxuto(contexto),
                        "anterior": (anterior or "")[:4000],
                        "agora": agora_iso or "",
                        "payload": payload, "cache": cache},
                       timeout_s=6.0 if _modo in
                       ("extrair_pagina", "candidatos") else 2.5)
    _DIAG_REDE.update(
        ms=int((time.monotonic() - t0) * 1000),
        formatacoes=_DIAG_REDE["formatacoes"] + 1)
    if not res:
        _DIAG_REDE["falhas"] += 1
        return None
    _DIAG_REDE.update(dono=res.get("dono"), tipo=res.get("tipo"),
                      fonte="rust")
    _DIAG.update(op="formatar_rede",
                 chamadas=_DIAG["chamadas"] + 1,
                 tipo="%s:%s" % (res.get("dono"), res.get("tipo")))
    return res


def fila_estado_rust(acao, **kw):
    """Canoniza/funde/serializa/valida estado da fila no Rust;
    devolve dict com pend/documento/destino + bytes p/ o Python
    só gravar, ou None (binário fora)."""
    if not _ligado() or \
            os.getenv("ZEUS_FILA_ESTADO_RUST", "1").strip() == "0":
        return None
    pedido = {"op": "fila_estado", "acao": acao}
    pedido.update(kw)
    t0 = time.monotonic()
    res = _pedido_rust(pedido)
    _DIAG_FILA_ESTADO.update(
        acao=acao, ms=int((time.monotonic() - t0) * 1000),
        chamadas=_DIAG_FILA_ESTADO["chamadas"] + 1)
    if not res:
        _DIAG_FILA_ESTADO["falhas"] += 1
        return None
    _DIAG_FILA_ESTADO.update(
        fonte="rust",
        bytes=len(str(res.get("bytes") or "").encode("utf-8")))
    return res
