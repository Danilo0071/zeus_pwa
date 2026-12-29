"""
ZEUS :: AÇÕES
"""
import contextlib
import csv
import html as _html
import io
import json
import os
import re
import smtplib
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.message import EmailMessage

import streamlit as st

# Caminhos aprendidos (fontes diretas): import tolerante — sem este
# arquivo ao lado, o chat segue exatamente como antes.
try:
    import zeus_fontes as _fontes
    _FONTES_OK = True
except Exception:
    _fontes = None
    _FONTES_OK = False

# Memória em camadas (agentes/zeus_memoria_camadas.py): import
# tolerante — sem o módulo, o chat segue exatamente como antes.
try:
    from agentes import zeus_memoria_camadas as _mem_camadas
    _MEM_CAMADAS_OK = True
except Exception:
    try:
        import zeus_memoria_camadas as _mem_camadas
        _MEM_CAMADAS_OK = True
    except Exception:
        _mem_camadas = None
        _MEM_CAMADAS_OK = False

_G = {}
# MIDIA-CHAT: sementes do cerebro instaladas 1x por processo (o
# registro do B2 ja existia sem elas) e cache do catalogo vivo.
_SEMENTES_GARANTIDAS = False
_CATALOGO_CACHE = {"dados": None, "ts": 0}
UA = {"User-Agent": "Mozilla/5.0 (Zeus/3.0)"}
BINANCE_URL = "https://data-api.binance.vision/api/v3"
# REGRA B2 (E-19 (b)/N5 v2): o mesmo conjunto de PROTEGIDAS_SEM_BACKUP
# do portão (6 chaves). O conjunto antigo tinha só 3 — estado,
# histórico, lote e estudos podiam ser apagados pelo chat ("apaga
# memoria/estado_trade.json do cofre") — e incluía o autonomo/diario.json
# órfão, que sai. O b2_delete (E-02 (h)) usa o conjunto do portão como
# fonte única quando o módulo importa; este conjunto local é o fallback
# e o que _cmd_cofre_apagar/_cmd_cofre_salvar checam direto. Os dois
# conjuntos têm que continuar iguais — ver checklist E-21.
PROTEGIDOS = {"banco/zeus_chat.db", "memoria/fatos.json",
              "memoria/historico_trades.json", "memoria/estado_trade.json",
              "memoria/lote_atual.json", "memoria/estudos_mercado.json"}


def _limpar(v: str) -> str:
    v = re.sub(r"\s+", "", str(v or "")).strip("\"'")
    return "" if v.lower().startswith(("cole", "sua_chave", "seu_", "your_")) else v


def _secret(chave: str, padrao: str = "") -> str:
    try:
        sec = st.secrets
        val = sec.get(chave)
        if not val:
            for _, bloco in sec.items():
                if hasattr(bloco, "get"):
                    val = bloco.get(chave)
                    if val:
                        break
        if val:
            return _limpar(val)
    except Exception:
        pass
    return _limpar(os.environ.get(chave) or padrao)


def _http(metodo, url, headers=None, corpo=None, timeout=25):
    h = dict(UA)
    h.update(headers or {})
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    try:
        req = urllib.request.Request(url, data=dados, headers=h, method=metodo)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            txt = e.read().decode("utf-8", "replace")[:400]
        except Exception:
            txt = ""
        return e.code, txt
    except Exception as e:
        return 0, f"{type(e)._name_}: {e}"


def _bytes_fmt(n) -> str:
    n = float(n or 0)
    for un in ("B", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{n:.0f} {un}" if un == "B" else f"{n:.1f} {un}"
        n /= 1024


def _agora():
    return datetime.now(timezone.utc)


def _norm(txt: str) -> str:
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s]", " ", t)


def _det(e: Exception) -> str:
    resp = getattr(e, "response", None) or {}
    err = resp.get("Error") or {}
    base = f"{type(e)._name_}: {e}"
    if err.get("Code"):
        base += f" [{err.get('Code')}]"
    return base[:300]


def _b2_cfg():
    endpoint = _secret("B2_ENDPOINT", "https://s3.us-east-005.backblazeb2.com")
    if endpoint and not endpoint.startswith("http"):
        endpoint = "https://" + endpoint
    return endpoint, _secret("B2_BUCKET"), _secret("B2_KEY_ID"), _secret("B2_APP_KEY")


@st.cache_resource
def _s3_cached(endpoint, key_id, app_key):
    import boto3
    from botocore.config import Config
    m = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
    base = dict(signature_version="s3v4", connect_timeout=10, read_timeout=30,
                retries={"max_attempts": 3, "mode": "standard"})
    try:
        cfg = Config(request_checksum_calculation="when_required",
                     response_checksum_validation="when_required", **base)
    except TypeError:
        cfg = Config(**base)
    return boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=key_id,
                        aws_secret_access_key=app_key, region_name=m.group(1) if m else None, config=cfg)


@st.cache_resource
def _nativo_cached(key_id, app_key, bucket):
    from b2sdk.v2 import B2Api, InMemoryAccountInfo
    api = B2Api(InMemoryAccountInfo())
    api.authorize_account("production", key_id, app_key)
    return api.get_bucket_by_name(bucket)


def _nao_encontrado(e) -> bool:
    resp = getattr(e, "response", None) or {}
    cod = (resp.get("Error") or {}).get("Code", "")
    status = (resp.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    if cod == "NoSuchBucket":
        return False
    return cod in ("NoSuchKey", "404", "NotFound") or status == 404 or type(e)._name_ == "FileNotPresent"


def _b2_rodar(fn_s3, fn_nativo):
    endpoint, bucket, key_id, app_key = _b2_cfg()
    if not (bucket and key_id and app_key):
        raise RuntimeError("Cofre B2 sem credenciais (B2_BUCKET, B2_KEY_ID, B2_APP_KEY nos Secrets).")
    try:
        return fn_s3(_s3_cached(endpoint, key_id, app_key), bucket)
    except Exception as e1:
        if _nao_encontrado(e1):
            raise FileNotFoundError("arquivo não encontrado no cofre") from e1
        try:
            return fn_nativo(_nativo_cached(key_id, app_key, bucket))
        except ImportError:
            raise RuntimeError(_det(e1)) from e1
        except Exception as e2:
            if _nao_encontrado(e2):
                raise FileNotFoundError("arquivo não encontrado no cofre") from e2
            raise RuntimeError(f"S3: {_det(e1)} | b2sdk: {_det(e2)}") from e2


def b2_put(chave: str, dados: bytes, ctype: str = "application/octet-stream"):
    # Item 7: recusa dura, mesmo se a regra falhar ao importar.
    if str(chave) == "memoria/licoes.json":
        raise RuntimeError("item 7: memoria/licoes.json so pelo escritor canonico uniao B2+R2 + CAS")
    # REGRA B2 (B1 v2): portão antes de qualquer put. Recusa levanta
    # RuntimeError com o motivo — os chamadores já tratam exceção
    # genérica (mem_ensinar devolve "não consegui gravar"; o comando
    # "salva no cofre" devolve "não consegui salvar"). Sem o módulo,
    # segue o comportamento antigo (fail-open, M6).
    try:
        from zeus_b2_regra import pode_gravar as _regrar
        _ok, _motivo = _regrar(chave, tamanho_bytes=len(dados or b""))
        if not _ok:
            raise RuntimeError("REGRA B2: escrita recusada: %s (%s)"
                               % (chave, _motivo))
    except RuntimeError:
        raise
    except Exception:
        pass
    _b2_rodar(
        lambda s3, b: s3.put_object(Bucket=b, Key=chave, Body=dados, ContentType=ctype),
        lambda bk: bk.upload_bytes(dados, chave, content_type=ctype),
    )


def b2_get(chave: str) -> bytes:
    # REGRA B2 (B1 v2): portão de leitura — antes de qualquer rede. A
    # recusa levanta FileNotFoundError DE PROPÓSITO, com o motivo na
    # mensagem: o _cmd_cofre_ler tenta os candidatos em ordem ([chave]
    # e, sem "/", "cofre/"+chave) e só continua para o próximo quando
    # a falha é FileNotFoundError — um RuntimeError abortaria o loop no
    # primeiro candidato e um "ler notas.txt do cofre" nunca chegaria
    # ao cofre/notas.txt (allowlist). A recusa é registrada em log
    # antes de levantar; sem o módulo, segue o comportamento antigo
    # (fail-open, M6). Os outros dois chamadores (_mem_ler, mem_ensinar)
    # usam só MEM_KEY = memoria/fatos.json (allowlist) — a recusa nunca
    # dispara para eles na prática.
    try:
        from zeus_b2_regra import pode_baixar as _pode_baixar
        _ok, _motivo = _pode_baixar(chave)
        if not _ok:
            raise FileNotFoundError("REGRA B2: download recusado: %s (%s)"
                                    % (chave, _motivo))
    except FileNotFoundError:
        raise
    except Exception:
        pass
    def nativo(bk):
        buf = io.BytesIO()
        bk.download_file_by_name(chave).save(buf)
        return buf.getvalue()
    return _b2_rodar(lambda s3, b: s3.get_object(Bucket=b, Key=chave)["Body"].read(), nativo)


def b2_list(prefixo: str = "", limite: int = 40):
    def s3(c, b):
        r = c.list_objects_v2(Bucket=b, Prefix=prefixo, MaxKeys=limite)
        return [(o["Key"], o.get("Size", 0)) for o in r.get("Contents", [])]

    def nativo(bk):
        itens = []
        for fv, _ in bk.ls(folder_to_list=prefixo.rstrip("/"), latest_only=True, recursive=True):
            itens.append((fv.file_name, getattr(fv, "size", 0)))
            if len(itens) >= limite:
                break
        return itens
    return _b2_rodar(s3, nativo)


def b2_list_meta(prefixo: str = "", limite: int = 2000):
    def s3(c, b):
        itens, token = [], None
        while len(itens) < limite:
            kw = dict(Bucket=b, Prefix=prefixo, MaxKeys=min(1000, limite - len(itens)))
            if token:
                kw["ContinuationToken"] = token
            r = c.list_objects_v2(**kw)
            for o in r.get("Contents", []):
                lm = o.get("LastModified")
                itens.append({"key": o["Key"], "size": o.get("Size", 0),
                              "mtime": lm.timestamp() if hasattr(lm, "timestamp") else 0.0,
                              "etag": (o.get("ETag") or "").strip('"')})
            if not r.get("IsTruncated"):
                break
            token = r.get("NextContinuationToken")
        return itens

    def nativo(bk):
        itens = []
        for fv, _ in bk.ls(folder_to_list=prefixo.rstrip("/"), latest_only=True, recursive=True):
            itens.append({"key": fv.file_name, "size": getattr(fv, "size", 0),
                          "mtime": (getattr(fv, "upload_timestamp", 0) or 0) / 1000.0,
                          "etag": getattr(fv, "content_md5", "") or ""})
            if len(itens) >= limite:
                break
        return itens
    return _b2_rodar(s3, nativo)


def b2_delete(chave: str):
    # REGRA B2 (B1/N5 v2): apagar chave protegida pelo chat é proibido.
    # O _cmd_cofre_apagar recusava só as 3 chaves do PROTEGIDOS antigo
    # (E-19 (b) alinha o conjunto com as 6 do portão) — estado,
    # histórico, lote e estudos passavam. O conjunto de referência é o
    # PROTEGIDAS_SEM_BACKUP do portão (fonte única); sem o módulo, vale
    # o PROTEGIDOS local. O cofre/ do usuário NÃO está no conjunto:
    # apagar o próprio arquivo pelo chat continua permitido. Recusa
    # levanta RuntimeError — o comando já trata exceção genérica.
    try:
        from zeus_b2_regra import PROTEGIDAS_SEM_BACKUP as _PROTEGIDAS
    except Exception:
        _PROTEGIDAS = PROTEGIDOS
    if chave in _PROTEGIDAS:
        raise RuntimeError("REGRA B2: %s é protegido contra apagar "
                           "pelo chat (só com backup verificado)" % chave)
    def s3(c, b):
        c.head_object(Bucket=b, Key=chave)
        c.delete_object(Bucket=b, Key=chave)

    def nativo(bk):
        fv = bk.get_file_info_by_name(chave)
        bk.delete_file_version(fv.id_, chave)
    _b2_rodar(s3, nativo)
_RE_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"


def _cmd_email(texto: str) -> str:
    achados = re.findall(_RE_EMAIL, texto)
    para = achados[0] if achados else ""
    if not para and re.search(r"\b(pra|para|pro|ao)\s+(mim|eu|me|meu)\b", texto, re.I):
        para = _secret("EMAIL_TO") or _smtp_cfg()["user"]
    if not para:
        return ("Para quem envio? Ex.: 'envia email para alguem@dominio.com assunto Reunião corpo Confirmada às 15h' "
                "ou 'manda um email pra mim assunto Teste corpo Funcionou'.")
    m_ass = re.search(r"assunto\s*[:\-]?\s*(.+?)(?=\s+(?:corpo|mensagem|texto|dizendo|conte[uú]do)\b|\n|$)", texto, re.I | re.S)
    m_cor = re.search(r"(?:corpo|mensagem|texto|dizendo|conte[uú]do)\s*[:\-]?\s*(.+)$", texto, re.I | re.S)
    assunto = m_ass.group(1).strip(" .,;:") if m_ass else ""
    corpo = m_cor.group(1).strip() if m_cor else ""
    if not corpo and not assunto:
        resto = texto.split(para, 1)[-1].strip(" .,;:-")
        corpo = resto
    if not corpo:
        corpo = assunto or "Mensagem enviada pelo Zeus."
    return enviar_email(para, assunto or "Mensagem do Zeus", corpo)


def _cmd_telegram(texto: str) -> str:
    t = re.sub(r"(?is)^.?\b(telegram|tg)\b\s[:\-]?\s*(?:dizendo|escrevendo|mensagem)?\s*[:\-]?\s*", "", texto, count=1).strip()
    if not t:
        t = re.sub(r"(?i)\b(zeus[,:]?\s*)?(manda|envie|envia|enviar|mande)\b|\b(no|pelo|via)\s+(telegram|tg)\b", "", texto).strip(" .,:-")
    return telegram_enviar(t)


# ============================================================
# MEMÓRIA E CHAT NORMAL
# ============================================================
MEM_KEY = "memoria/fatos.json"


def _mem_ler(forcar=False):
    cache = st.session_state.get("_za_mem")
    if cache and not forcar and time.time() - cache["ts"] < 120:
        return cache["fatos"]
    try:
        fatos = json.loads(b2_get(MEM_KEY).decode("utf-8"))
    except FileNotFoundError:
        fatos = []
    except Exception:
        return (cache or {}).get("fatos", [])
    st.session_state["_za_mem"] = {"ts": time.time(), "fatos": fatos}
    return fatos


def mem_ensinar(pergunta: str, resposta: str) -> str:
    try:
        fatos = json.loads(b2_get(MEM_KEY).decode("utf-8"))
    except FileNotFoundError:
        fatos = []
    except Exception as e:
        return f"❌ Não consegui ler a memória (não vou sobrescrever): {_det(e)}"
    fatos.append({"p": pergunta.strip(), "r": resposta.strip(), "ts": _agora().isoformat(timespec="seconds")})
    try:
        b2_put(MEM_KEY, json.dumps(fatos[-500:], ensure_ascii=False, indent=1).encode("utf-8"), "application/json")
    except Exception as e:
        return f"❌ Não consegui gravar a memória: {_det(e)}"
    st.session_state["_za_mem"] = {"ts": time.time(), "fatos": fatos[-500:]}
    return f"🧠 Aprendido e guardado no cofre ({len(fatos)} fatos na memória)."


_STOP = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "um", "uma", "que", "eh", "me", "se", "no", "na"}

# Escada de limiares de similaridade (0,5 x Jaccard + 0,5 x SequenceMatcher):
#   RAG (contexto p/ LLM) >= 0.20 | dedup (não gravar 2x) >= 0.65 |
#   resposta direta (sem LLM) >= LIMIAR_DIRETA. Só pergunta quase
#   idêntica à guardada dispensa a LLM; o resto vira contexto p/ ela decidir.
LIMIAR_DIRETA = 0.88

# Palavras que indicam pedido de dado atual. O casamento com a pergunta
# guardada mede redação, não estabilidade do conteúdo: sem esta guarda,
# "qual o preço do bitcoin?" repetida à risca casaria 1,00 com um fato
# velho e seria respondida com o valor guardado. Casar por palavra sobre
# o texto já normalizado (sem acento, pontuação virando espaço).
PALAVRAS_INFO_FRESCA = {
    "preco", "cotacao", "dolar", "hoje", "agora", "atual", "atualizado",
    "atualizada", "noticia", "noticias", "ultimo", "ultima", "recente",
    "recentes", "clima", "previsao", "resultado", "placar", "ao vivo",
    "nesse momento", "neste momento", "quanto custa", "quanto esta",
    "quanto ta", "selic", "ipca",
}


def _eh_info_fresca(pergunta: str) -> bool:
    """True se a pergunta pede dado atual (preço, notícia, clima...)."""
    t = " " + _norm(pergunta or "") + " "
    return any((" " + g + " ") in t or t.startswith(g + " ") or t.endswith(" " + g)
               for g in PALAVRAS_INFO_FRESCA)


def _sim(a: str, b: str) -> float:
    a = " ".join(w for w in _norm(a).split() if w not in _STOP)
    b = " ".join(w for w in _norm(b).split() if w not in _STOP)
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    return 0.5 * len(ta & tb) / len(ta | tb) + 0.5 * SequenceMatcher(None, a, b).ratio()


def mem_resposta_direta(pergunta: str):
    """Devolve (texto, fato, score) ou (None, None, 0.0).

    Resposta direta só para pergunta quase idêntica à guardada
    (score >= LIMIAR_DIRETA), sem LLM e sem web. Não dispara para
    informação fresca nem para fatos p == r (preferências/lembretes).
    """
    if _eh_info_fresca(pergunta):
        return None, None, 0.0
    melhor, s_melhor = None, 0.0
    for f in _mem_ler():
        if f.get("p") == f.get("r"):
            continue
        # MEMÓRIA EM CAMADAS (b): fato expirado (TTL estourado)
        # nunca responde direto — cai para LLM/busca. Sem o módulo,
        # o comportamento antigo vale (nada é filtrado).
        if _MEM_CAMADAS_OK:
            try:
                if _mem_camadas.avaliar_fato(f).get("estado") == "expirado":
                    continue
            except Exception:
                pass
        s = _sim(pergunta, f.get("p", ""))
        if s > s_melhor:
            melhor, s_melhor = f, s
    if melhor and s_melhor >= LIMIAR_DIRETA:
        return melhor["r"], melhor, s_melhor
    return None, None, 0.0


def _mc_linha_fato(f):
    """Uma linha de fato no contexto, com marca de defasado.

    MEMÓRIA EM CAMADAS (b): fato defasado entra marcado com a data
    e a confiança, para a LLM confirmar antes de usar. Sem o
    módulo, a linha é a de antes, sem marca."""
    texto = f"- {f['p']}" + (f" => {f['r']}" if f["r"] != f["p"] else "")
    if _MEM_CAMADAS_OK:
        try:
            av = _mem_camadas.avaliar_fato(f)
            if av.get("estado") == "defasado":
                texto += (" — ⚠️ fato de %s, pode estar defasado "
                          "(confiança %.2f); confirme antes de usar."
                          % (str(f.get("ts") or "?")[:10],
                             av.get("confianca") or 0.0))
        except Exception:
            pass
    return texto


def mem_contexto(pergunta: str, n: int = 3) -> str:
    fatos = _mem_ler()
    if not fatos:
        return ""
    # MEMÓRIA EM CAMADAS (b): fato expirado não entra no contexto
    # da LLM. Sem o módulo, a lista segue como antes.
    if _MEM_CAMADAS_OK:
        try:
            fatos = [f for f in fatos
                     if _mem_camadas.avaliar_fato(f).get("estado") != "expirado"]
        except Exception:
            pass
    if not fatos:
        return ""
    pontuados = sorted(((_sim(pergunta, f.get("p", "")), f) for f in fatos), key=lambda x: x[0], reverse=True)
    uteis = [f for s, f in pontuados[:n] if s >= 0.2]
    uteis += [f for f in fatos[-2:] if f not in uteis]
    if not uteis:
        return ""
    return ("[MEMÓRIA ENSINADA PELO CRIADOR — priorize isto sobre conhecimento genérico]\n"
            + "\n".join(_mc_linha_fato(f) for f in uteis[:n + 2]))


def _cmd_aprender(texto: str) -> str:
    corpo = re.sub(r"(?i)^\s*(zeus[,:\s]+)?(aprenda|aprende|memorize|lembre-se|lembre)\s*(que|:)?\s*", "", texto).strip()
    if not corpo:
        return "O que devo aprender? Ex.: 'aprenda: qual meu time => Palmeiras' ou 'lembre que respondo melhor com exemplos'."
    m = re.split(r"\s*(?:=>|->|=)\s*", corpo, maxsplit=1)
    if len(m) == 2 and m[0] and m[1]:
        return mem_ensinar(m[0], m[1])
    return mem_ensinar(corpo, corpo)


def _cmd_memoria_listar(_t: str) -> str:
    fatos = _mem_ler(forcar=True)
    if not fatos:
        return "Minha memória está vazia. Ensine com: 'aprenda: pergunta => resposta'."
    return f"🧠 Tenho {len(fatos)} fatos. Os últimos:\n" + "\n".join(
        f"- {f['p']}" + (f" => {f['r']}" if f['r'] != f['p'] else "") for f in fatos[-10:])


_RE_PATH = r"([\w.\-]+(?:/[\w.\-]+)+/?|[\w\-]+\.\w{2,5})"


def _path_do_texto(texto: str) -> str:
    for m in re.finditer(_RE_PATH, texto):
        cand = m.group(1)
        if "@" in texto[max(0, m.start() - 1):m.start()] or re.fullmatch(r"\d+\.\d+", cand):
            continue
        return cand.strip(".,;:").lstrip("/")
    return ""


def _cmd_cofre_listar(texto: str) -> str:
    prefixo = _path_do_texto(texto) if "/" in texto else ""
    try:
        itens = b2_list(prefixo, 40)
    except Exception as e:
        return f"❌ Não consegui listar o cofre: {_det(e)}"
    if not itens:
        return f"Cofre vazio{' em ' + prefixo if prefixo else ''} (0 arquivos)."
    return f"📦 Cofre B2 {prefixo or '(raiz)'} — {len(itens)} arquivo(s):\n" + "\n".join(
        f"- {k} ({_bytes_fmt(s)})" for k, s in itens)


def _cmd_cofre_ler(texto: str) -> str:
    chave = _path_do_texto(texto)
    if not chave:
        return "Qual arquivo? Ex.: 'ler dados/bcb/sgs_432_ultimo.json do cofre'."
    dados = None
    for c in [chave] + (["cofre/" + chave] if "/" not in chave else []):
        try:
            dados, chave = b2_get(c), c
            break
        except FileNotFoundError:
            continue
        except Exception as e:
            return f"❌ Não consegui ler {c}: {_det(e)}"
    if dados is None:
        return f"❌ {chave} não existe no cofre. Peça 'lista arquivos do cofre' para ver os nomes."
    txt = dados[:3000].decode("utf-8", "replace")
    return f"📄 {chave} ({_bytes_fmt(len(dados))}):\n{txt}" + ("\n…(cortado)" if len(dados) > 3000 else "")


def _cmd_cofre_apagar(texto: str) -> str:
    chave = _path_do_texto(texto)
    if not chave:
        return "Qual arquivo apagar? Diga o caminho exato. Ex.: 'apaga dados/binance/teste.csv do cofre'."
    if chave in PROTEGIDOS:
        return f"🛡️ {chave} é um arquivo de sistema do Zeus e está protegido contra apagar pelo chat."
    candidatos = [chave] + (["cofre/" + chave] if "/" not in chave else [])
    for c in candidatos:
        try:
            b2_delete(c)
            return f"🗑️ {c} apagado do cofre."
        except FileNotFoundError:
            continue
        except Exception as e:
            return f"❌ Não consegui apagar {c}: {_det(e)}"
    return f"❌ {chave} não existe no cofre (nada foi apagado)."


def _cmd_cofre_salvar(texto: str) -> str:
    m = re.search(r"(?:como|chamad[oa]|nome)\s+([\w.\-/]+)", texto, re.I)
    nome = (m.group(1) if m else "") or _path_do_texto(texto)
    c = re.search(r"(?:dizendo|contendo|conte[uú]do|texto|:)\s*(.+)$", texto, re.I | re.S)
    conteudo = c.group(1).strip() if c else ""
    if not conteudo:
        return "O que devo salvar? Ex.: 'salva no cofre como notas/ideia.txt: texto da ideia'."
    nome = nome.lstrip("/") or f"cofre/nota_{agora():%Y%m%d%H%M%S}.txt"
    if "/" not in nome:
        nome = "cofre/" + nome
    if nome in PROTEGIDOS:
        return f"🛡️ {nome} é protegido."
    try:
        b2_put(nome, conteudo.encode("utf-8"), "text/plain; charset=utf-8")
        return f"✅ Salvo no cofre: {nome} ({_bytes_fmt(len(conteudo.encode('utf-8')))})."
    except Exception as e:
        return f"❌ Não consegui salvar: {_det(e)}"


# ============================================================
# ROTEADOR E CHAT
# ============================================================
def _pos(low, padrao):
    m = re.search(padrao, low)
    return m.start() if m else None


def _rotear(t: str):
    low = _norm(t)
    if re.search(r'(vulnerab|falha de seguranca|seguranca d[aoe]|scan|escanear|pentest|portas? abertas?|invasao|invadiram)', low) \
            and re.search(r'\b(rede|wifi|wi-fi|roteador|lan|internet|casa)\b', low):
        return 'Entendi, Danilo: teste autorizado da sua propria rede. Eu rodo na nuvem e nao enxergo sua LAN direto, entao o scan seguro roda de um aparelho seu conectado nela. 1) No roteador, liste os dispositivos conectados e anote IPs desconhecidos. 2) Num PC da rede, rode: nmap -sn 192.168.0.0/24 (troque pela sua faixa, ex. 192.168.1.0/24). 3) Nos seus IPs, rode: nmap -sV --top-ports 100 IP e confira portas 21/23/445/3389 abertas sem necessidade. 4) Cheque firmware atualizado, senha admin trocada, WPA2/WPA3 com senha forte, WPS e UPnP desligados, acesso remoto ao roteador desligado. Me mande a saida do nmap e a lista de dispositivos (sem senhas) que eu analiso vulnerabilidade por vulnerabilidade e digo o que fechar primeiro. Nunca escaneie rede de terceiros sem autorizacao.'
    pergunta = "?" in t or bool(re.match(r"\s*(como|qual|quais|o que|por que|porque|quando|onde|quem)\b", low))
    topo_cofre = r"\b(cofre|bucket|backblaze|blaze\w*|b2|nuvem)\b"
    path = _path_do_texto(t)

    if re.match(r"\s*(zeus[,:\s]+)?(faz\w*\s+(um\s+)?)?(diagnostic\w*|testa\w*|testar|teste\s+(de|do|da)|verifica\w*|checa\w*)\b", low) \
            and re.search(r"\b(conex\w+|e mail|email|telegram|cofre|b2|github|spotify|tudo|sistema|integra\w+)\b", low) \
            and not re.search(r"\b(assunto|corpo|dizendo)\b", low) and len(low.split()) <= 12:
        for foco, pad in (("email", r"\be mail\b|\bemail\b"), ("telegram", r"\btelegram\b"), ("cofre", topo_cofre),
                          ("github", r"\bgithub\b|\brobo\b"), ("spotify", r"\bspotify\b")):
            if re.search(pad, low):
                # diagnostico() nunca existiu (neste módulo nem no
                # app: só existe diagnostico_cofre, outra coisa) —
                # o ramo levantava NameError. Resposta honesta.
                return ("❌ O diagnóstico automático não está disponível "
                        "no chat do app.")
        return ("❌ O diagnóstico automático não está disponível "
                "no chat do app.")

    m = re.match(r"\s*(?:zeus[,:\s]+)?(?:toca|tocar|toque|poe|põe|coloca)\s+(?:a\s+)?(?:musica\s+)?(.+)$", t, re.I)
    if m and not pergunta:
        # sp_tocar() nunca existiu em lugar nenhum do repo — o ramo
        # levantava NameError ("name 'sp_tocar' is not defined").
        # Delega ao app via _G (que instalar() já recebe): o mesmo
        # despachante que os ramos exatos e a linguagem natural usam.
        _fn_sp = _G.get("_zf_spotify_comando")
        if callable(_fn_sp):
            return _fn_sp("tocar", re.sub(r"(?i)\s*(no|pelo)\s+spotify\s*$", "", m.group(1)).strip(" .,!?"))
        return "❌ Não consegui tocar no Spotify agora (comando indisponível no app)."

    if re.search(r"\b(reativ\w+|habilit\w+)\b", low) and re.search(r"\b(robo\w*|action|workflow|agendamento)\b", low):
        # gh_habilitar() e _workflow() nunca existiram — o ramo
        # levantava NameError. Não há controle de workflows no app.
        return "❌ Não consigo habilitar workflows do GitHub pelo chat do app."
    if re.search(r"\b(status|situacao|como esta|ultim\w+ (?:execu\w+|rodada)|funcionou)\b", low) and re.search(r"\b(robo\w*|action|workflow)\b", low):
        # gh_status() e _workflow() nunca existiram — ver acima.
        return "❌ Não consigo ver o status de workflows do GitHub pelo chat do app."
    if re.search(r"\b(aciona\w*|roda|rode|rodar|execut\w+|inicia\w*|liga\w*|chama\w*|ativa\w*|dispara\w*)\b", low) \
            and re.search(r"\b(robo\w*|action|workflow)\b", low):
        # gh_acionar() e _workflow() nunca existiram — ver acima.
        return "❌ Não consigo acionar workflows do GitHub pelo chat do app."

    if re.search(r"\b(apag\w+|delet\w+|remov\w+|exclu\w+)\b", low) and path and (re.search(topo_cofre, low) or "/" in path):
        return _cmd_cofre_apagar(t)
    if re.search(r"\b(salv\w+|guard\w+|grav\w+)\b", low) and re.search(topo_cofre, low) \
            and not re.search(r"\b(binance|banco central|bcb|selic|ipca|cripto\w*)\b", low):
        return _cmd_cofre_salvar(t)

    topico = r"\b(binance|cripto\w*|bitcoin|btc|ethereum|eth|banco central|bcb|selic|ipca|dolar|cdi|mercado|trade|trading|grafic\w+)\b"
    if not pergunta and re.search(topico, low) and re.search(r"\b(baix\w+|colet\w+|pega\w*|traz\w*|atualiz\w+)\b", low):
        # _cmd_dados() nunca existiu — o ramo levantava NameError.
        return "❌ A coleta de dados não está disponível pelo chat do app."
    if not pergunta and re.search(r"\b(coleta\w*|colet\w+)\b.*\b(tudo|dados|automatic\w+)\b", low):
        # _cmd_dados() nunca existiu — ver acima.
        return "❌ A coleta de dados não está disponível pelo chat do app."

    if re.search(r"\b(le|ler|abr\w+|mostr\w+)\b", low) and path and "/" in path and re.search(r"\.\w{2,5}$", path):
        return _cmd_cofre_ler(t)
    if re.search(r"\b(list\w+|mostr\w+|ver|quais|o que (?:tem|ha))\b", low) and re.search(topo_cofre, low):
        return _cmd_cofre_listar(t)

    if re.match(r"\s*(zeus[,:\s]+)?(aprenda|aprende|memorize|lembre-se|lembre)\s*(que|:)", t, re.I):
        return _cmd_aprender(t)
    if re.search(r"\b(o que (?:voce )?aprendeu|sua memoria|mostre a memoria)\b", low):
        return _cmd_memoria_listar(t)

    pt, pe = _pos(low, r"\b(telegram|tg)\b"), _pos(low, r"\b(e mail|email)\b")
    verbo = re.search(r"\b(envi\w+|mand\w+|dispar\w+)\b", low) or low.startswith(("telegram", "email", "e mail"))
    if not pergunta and verbo and (pt is not None or pe is not None):
        if pe is not None and (pt is None or pe < pt):
            return _cmd_email(t)
        return _cmd_telegram(t)

    return None


def _registrar(prompt, resposta):
    g, ss = _G, st.session_state
    sid = ss.session_id
    ss.messages.append({"role": "user", "content": prompt})
    ss.messages.append({"role": "assistant", "content": resposta})
    try:
        g["add_message"](sid, "user", prompt)
        g["add_message"](sid, "assistant", resposta)
    except Exception:
        pass


def _loop_tarefas_executar_app(prompt, loop_mod):
    """Executa o loop nativo de tarefas no app (modo criador).

    Mesmo contrato do runner do bot: execucao = busca real do app +
    sintese da LLM; criacao/priorizacao via ``get_llm_response``;
    proposta de codigo so e PREPARADA por ``_zf_agentes_evoluir``
    (mesmo portao CONFIRMAR/CANCELAR) e o loop pausa. Nunca levanta.
    """
    g, ss = _G, st.session_state
    sid = ss.session_id
    objetivo = loop_mod.extrair_objetivo_loop(prompt)
    if not objetivo:
        return ("Me diz o objetivo do loop — por exemplo: “sou seu criador "
                "Danilo, trabalha em loop para achar os melhores frameworks "
                "de agentes”.")
    def _llm_app(prompt_llm):
        try:
            ok, resp, _prov, _erros = g["get_llm_response"](
                sid, prompt_llm, ss.get("model_sel", "groq"))
        except Exception:
            return ""
        return resp if (ok and resp) else ""
    def _fn_executar(tarefa):
        desc = (tarefa.get("descricao") if isinstance(tarefa, dict)
                else str(tarefa))
        evidencias = []
        try:
            busca = g["_executar_busca_real_app"](desc)
        except Exception:
            busca = None
        if busca and busca.get("itens"):
            try:
                evidencias = [g.get("_busca_real").formatar_lista_verificada(busca)]
            except Exception:
                evidencias = []
        sintese = _llm_app(loop_mod.prompt_sintese_execucao(
            objetivo, desc, evidencias))
        return loop_mod.interpretar_sintese_execucao(sintese, evidencias)
    def _fn_criar(objetivo_l, tarefa, resultado, atuais):
        return loop_mod.parsear_tarefas(_llm_app(
            loop_mod.prompt_criar_tarefas(objetivo_l, tarefa, resultado,
                                          atuais)))
    def _fn_priorizar(objetivo_l, tarefas):
        return loop_mod.parsear_ordem(
            _llm_app(loop_mod.prompt_priorizar(objetivo_l, tarefas)), tarefas)
    def _fn_propor(tema):
        portao = {"aplicar": False,
                  "motivo": "portão fechado: falta avaliação da Muse, "
                            "confirmação CONFIRMAR/CANCELAR no Telegram"}
        try:
            _mod_c = g.get("_cerebro_criador")
            if _mod_c is not None:
                portao = _mod_c.decidir_aplicacao_codigo(
                    decisao_danilo=True, avaliacao_muse=False,
                    confirmacao=False)
        except Exception:
            pass
        fn_evoluir = g.get("_zf_agentes_evoluir")
        if callable(fn_evoluir):
            try:
                msg = fn_evoluir(tema)
            except Exception as exc:
                msg = "❌ Não consegui preparar a proposta: %s" % exc
        else:
            msg = ("Proposta '%s' pronta para preparar: diga no Telegram "
                   "“zeus evoluir %s” e confirme com CONFIRMAR." % (tema, tema))
        return {"tema": tema, "status": "aguardando_confirmacao",
                "mensagem": msg, "portao": portao}
    try:
        resultado = loop_mod.executar_loop(
            objetivo, _fn_executar, fn_criar=_fn_criar,
            fn_priorizar=_fn_priorizar, fn_propor=_fn_propor)
    except Exception as exc:
        return "❌ O loop de tarefas falhou: %s" % exc
    try:
        return loop_mod.formatar_resumo_loop(resultado)
    except Exception:
        return "🔁 Loop de tarefas concluído."


# Prazos do chat (item 6, F12): sem eles, uma pergunta fresca podia
# ficar em "processando..." por 5+ min (cascata de LLM: 6 provedores
# x 60 s) sem erro nenhum. As constantes existem para o harness poder
# encurta-las nos testes.
_PRAZO_BUSCA_REAL_S = 60
_PRAZO_ENRIQUECER_S = 45
_PRAZO_LLM_S = 60
_PRAZO_WEB_FALLBACK_S = 45


def _log_etapa(msg):
    """Uma linha de log por etapa da resposta (o Streamlit Cloud
    capta o stdout). Sem isso, um travamento nao deixa rastro: o log
    de 22:35/22:43 nao mostra onde a requisicao parou. Nunca levanta."""
    try:
        print("[Zeus app] %s" % msg, flush=True)
    except Exception:
        pass


def _chamar_com_prazo(fn, prazo_s, nome="chamada"):
    """Roda fn() numa thread daemon com prazo (segundos).

    Devolve (True, valor) ou (False, erro-curto). Se a thread ainda
    estiver viva ao fim do prazo, o chamador segue (com erro explicado)
    e a thread orfa morre sozinha no timeout proprio da chamada
    (daemon, nao trava o processo). Nunca levanta."""
    _caixa = {}

    def _rodar():
        try:
            _caixa["valor"] = fn()
        except Exception as exc:
            _caixa["erro"] = str(exc)[:200]

    _th = threading.Thread(target=_rodar, daemon=True)
    _th.start()
    _th.join(timeout=float(prazo_s or 0) or 0)
    if _th.is_alive():
        return False, "tempo esgotado em %s (%ss)" % (nome, prazo_s)
    if "erro" in _caixa:
        return False, _caixa["erro"]
    return True, _caixa.get("valor")


def _chat_normal(prompt: str) -> str:
    g, ss = _G, st.session_state
    sid = ss.session_id
    escolhido = ss.get("model_sel", "groq")
    ss.messages.append({"role": "user", "content": prompt})
    _t0_chat = time.time()
    _log_etapa("chat: pergunta recebida (%d chars, modelo=%s)"
               % (len(prompt or ""), escolhido))
    # CEREBRO — modo Criador: bloqueio duro de compra na dark web +
    # postura diferenciada no SYS_PROMPT desta resposta.
    try:
        _mod_c = g.get("_cerebro_criador")
        if _mod_c is not None:
            _dec = _mod_c.decidir_atendimento(prompt)
            if _dec.get("bloqueado"):
                _resp_bloq = _dec.get("resposta_bloqueio")
                ss.messages.append({"role": "assistant", "content": _resp_bloq})
                g["add_message"](sid, "user", prompt)
                g["add_message"](sid, "assistant", _resp_bloq)
                return _resp_bloq
            if _dec.get("modo_criador"):
                # MODO CRIADOR: o bloco unico substitui o bloco comum.
                g["_cerebro_postura"] = _dec.get("postura_modo_criador")
            elif _dec.get("criador"):
                g["_cerebro_postura"] = _dec.get("postura")
            g["_cerebro_eh_criador"] = bool(_dec.get("criador"))
    except Exception:
        pass

    # BUSCA REAL (modo criador): busca ao vivo + verificacao em codigo,
    # ANTES da memoria direta, das fontes aprendidas e do enriquecimento
    # web. Dispara so com modo criador ativo + intencao de busca. Sem
    # itens verificados, a resposta honesta sai daqui (sem LLM, sem
    # memoria). Com itens, o fluxo segue e o prompt_llm vira o bloco
    # de evidencias (abaixo), nao o enriquecimento generico.
    _busca_real = None
    _busca_real_aplica = False
    try:
        _mod_br = g.get("_busca_real")
        _mod_c2 = g.get("_cerebro_criador")
        if (_mod_br is not None and _mod_c2 is not None
                and _dec.get("modo_criador")
                and _mod_c2.eh_intencao_busca(prompt)):
            _busca_real_aplica = True
            _log_etapa("chat: busca real: inicio")
            _t_br = time.time()
            _ok_br, _res_br = _chamar_com_prazo(
                lambda: g["_executar_busca_real_app"](prompt),
                _PRAZO_BUSCA_REAL_S, "busca real")
            if _ok_br:
                _busca_real = _res_br
                _n_itens = "?"
                if isinstance(_busca_real, dict):
                    _n_itens = len(_busca_real.get("itens") or [])
                _log_etapa("chat: busca real: fim (%.1fs, %s itens)"
                           % (time.time() - _t_br, _n_itens))
            else:
                # Travou (ou falhou): o fluxo normal segue sem a busca
                # real, em vez de ficar preso no "processando...".
                _log_etapa("chat: busca real: FALHOU (%s)" % _res_br)
                _busca_real = None
    except Exception:
        _busca_real = None
        _busca_real_aplica = False
    if _busca_real_aplica and _busca_real is None:
        # NB-2: executor devolveu None (falha interna sem excecao) —
        # nao aplicar a busca real; o fluxo normal segue (sem LLM
        # com prompt vazio).
        _busca_real_aplica = False
    if _busca_real_aplica and _busca_real is not None and not _busca_real.get("itens"):
        _resp_honesta = g.get("_busca_real").resposta_busca_sem_resultado(
            _busca_real.get("consulta") or prompt,
            _busca_real.get("tentativas") or [])
        ss.messages.append({"role": "assistant", "content": _resp_honesta})
        g["add_message"](sid, "user", prompt)
        g["add_message"](sid, "assistant", _resp_honesta)
        ss.last_info = "🔍 Busca real: nada verificado"
        return _resp_honesta

    # LOOP DE TAREFAS (modo criador): so dispara com a frase no turno
    # + intencao de loop. Vai ANTES da memoria direta e do enriquecimento
    # web (o loop faz a propria busca real por tarefa). Sem modo ou sem
    # loop, nada muda. O trade nao passa aqui (o gatilho exclui trade).
    # ``_dec`` so existe quando o cerebro carregou: o acesso e guardado.
    _loop_mod = g.get("_loop_tarefas")
    _loop_modo = False
    try:
        _loop_modo = bool(_dec.get("modo_criador"))
    except Exception:
        _loop_modo = False
    if (_loop_mod is not None and _loop_modo
            and _loop_mod.eh_intencao_loop(prompt)):
        _resp_loop = _loop_tarefas_executar_app(prompt, _loop_mod)
        ss.messages.append({"role": "assistant", "content": _resp_loop})
        g["add_message"](sid, "user", prompt)
        g["add_message"](sid, "assistant", _resp_loop)
        ss.last_info = "🔁 Loop de tarefas (modo criador)"
        return _resp_loop
    if _busca_real_aplica:
        direta, fato_direto, score_direto = None, None, None
    else:
        direta, fato_direto, score_direto = mem_resposta_direta(prompt)
    if direta:
        ss.messages.append({"role": "assistant", "content": direta})
        g["add_message"](sid, "user", prompt)
        g["add_message"](sid, "assistant", direta)
        ss.last_info = (
            f"🧠 Memória direta: “{(fato_direto or {}).get('p', '')}” ({score_direto:.2f})"
        )
        return direta

    # Caminhos aprendidos: fonte direta salva (memoria/fontes.json) —
    # fetch ao vivo, sem LLM e sem busca. Dado fresco: nunca responde
    # de memoria antiga; a fonte so guarda o CAMINHO (URL + extrator).
    # Com busca real, a fonte aprendida NAO entra: a resposta vem so
    # dos itens verificados ao vivo.
    _tentou_fonte, _host_fonte = False, None
    if _FONTES_OK and not _busca_real_aplica:
        try:
            _resp_fonte, _tentou_fonte, _host_fonte = _fontes.responder(
                prompt, b2_get, b2_put)
        except Exception:
            _resp_fonte, _tentou_fonte, _host_fonte = None, False, None
        if _resp_fonte:
            ss.messages.append({"role": "assistant", "content": _resp_fonte})
            g["add_message"](sid, "user", prompt)
            g["add_message"](sid, "assistant", _resp_fonte)
            ss.last_info = "🛡️ Fonte direta: " + (_host_fonte or "")
            return _resp_fonte

    _bloco_trader = ss.get("_zf_painel_trader_bloco")
    if _busca_real_aplica:
        # O prompt_llm e o bloco de evidencias verificadas (o
        # enriquecimento web generico, que autoriza cair para a
        # memoria, NAO entra). Sem LLM, o fallback usa a lista.
        prompt_llm = g.get("_busca_real").montar_prompt_busca_real(_busca_real, prompt)
        fonte_web = "busca_real"
    elif _bloco_trader:
        # Fato do trader vem do bloco, nao da web (a web trouxe os
        # CVEs/Spotify da Q6). "llm_direto" pula o aprendizado de fonte.
        prompt_llm, fonte_web = prompt, "llm_direto"
    else:
        _log_etapa("chat: enriquecer web: inicio")
        _t_w = time.time()
        _ok_w, _res_w = _chamar_com_prazo(
            lambda: g["enriquecer_com_web"](prompt),
            _PRAZO_ENRIQUECER_S, "busca web")
        if _ok_w:
            prompt_llm, fonte_web = _res_w
            _log_etapa("chat: enriquecer web: fim (%.1fs, fonte=%s)"
                       % (time.time() - _t_w, fonte_web))
        else:
            # A busca travou: responde sem enriquecimento (a LLM
            # responde com o proprio conhecimento), em vez de ficar
            # presa no "processando...".
            _log_etapa("chat: enriquecer web: FALHOU (%s)" % _res_w)
            prompt_llm, fonte_web = prompt, "llm_direto"
    _texto_fontes = prompt_llm
    ctx = mem_contexto(prompt)
    # MEMÓRIA EM CAMADAS (a) sessão: resumo compacto desta conversa
    # (derivado de ss.messages — efêmero, nunca sai daqui nem é
    # gravado no B2). Sem o módulo, nada muda.
    if _MEM_CAMADAS_OK:
        try:
            _ctx_sessao = _mem_camadas.resumo_sessao(
                st.session_state.get("messages") or [])
            if _ctx_sessao:
                ctx = (ctx + "\n\n" + _ctx_sessao) if ctx else _ctx_sessao
        except Exception:
            pass
    base_sys = g.get("SYS_PROMPT", "")
    _disc_trader = ss.get("_zf_painel_trader_texto") or ""
    _postura = g.pop("_cerebro_postura", None)
    _sys_extra = ("\n\n" + _postura) if _postura else ""
    if _disc_trader:
        g["SYS_PROMPT"] = base_sys + "\n\n" + _disc_trader
    if ctx or _sys_extra:
        g["SYS_PROMPT"] = g.get("SYS_PROMPT", base_sys) + ("\n\n" + ctx if ctx else "") + _sys_extra
    # F12: a chamada a LLM e o ponto que mais demora (cascata de ate
    # 6 provedores x 60 s). Com prazo, o usuario recebe um erro
    # explicado em vez do "processando..." infinito.
    _log_etapa("chat: LLM: inicio (modelo=%s)" % escolhido)
    _t_llm = time.time()
    _msg_timeout_llm = ""
    _ok_llm, _res_llm = _chamar_com_prazo(
        lambda: g["get_llm_response"](sid, prompt_llm, escolhido),
        _PRAZO_LLM_S, "LLM")
    try:
        if _ok_llm:
            ok, resp, prov, erros = _res_llm
            _log_etapa("chat: LLM: fim (%.1fs, ok=%s, prov=%s)"
                       % (time.time() - _t_llm, ok, prov))
        else:
            # Travou (ou falhou): erro explicado, sem o fallback web
            # (que so somaria espera depois do prazo estourado).
            _log_etapa("chat: LLM: FALHOU (%s)" % _res_llm)
            _mod_to = _imagem_natural_mod()
            if _mod_to is not None:
                try:
                    _msg_timeout_llm = _mod_to.mensagem_falha_midia(
                        "tempo esgotado na resposta do modelo (%ss)"
                        % _PRAZO_LLM_S, "chat")
                except Exception:
                    _msg_timeout_llm = ""
            if not _msg_timeout_llm:
                _msg_timeout_llm = (
                    "❌ Não consegui responder a sua pergunta — o modelo "
                    "demorou demais e eu interrompi. Tenta de novo em "
                    "instantes.")
            _ok_g, _res_g = _chamar_com_prazo(lambda: g["get_llm_response"](sid, prompt_llm, "groq"), 45, "LLM groq fallback")
            if _ok_g and _res_g and _res_g[0]:
                ok, resp, prov, erros = True, _res_g[1], "groq (fallback: %s demorou)" % escolhido, []
                _msg_timeout_llm = ""
            else:
                ok, resp, prov, erros = False, _msg_timeout_llm, "timeout", []
    finally:
        g["SYS_PROMPT"] = base_sys

    if not ok:
        if _busca_real_aplica and _busca_real is not None:
            # A LLM falhou, mas a busca real achou itens verificados: a
            # resposta e a lista verificada (fatos do codigo, sem LLM).
            # Sem web_search de fallback: ele poderia trazer URLs nao
            # verificadas para o meio da resposta de busca real.
            resp = g.get("_busca_real").formatar_lista_verificada(_busca_real)
            ok, prov, fonte_web = True, "Busca real", "busca_real"
            _texto_fontes = prompt_llm
        elif _msg_timeout_llm:
            # A LLM travou (prazo estourado): nao soma outra busca em
            # cima do tempo ja esperado — a mensagem de timeout ja
            # explica e diz o que tentar.
            _log_etapa("chat: fallback web pulado (LLM travou)")
            resp = _msg_timeout_llm
            prov = "timeout"
        else:
            ctx_web, fonte = "", ""
            for _ in range(2):
                ctx_web, fonte = g["web_search"](prompt[:500])
                if ctx_web and ctx_web.strip():
                    break
                time.sleep(0.8)
            if ctx_web and ctx_web.strip():
                resp = ("📡 As IAs não responderam. Busquei na internet por conta própria:\n\n"
                        + ctx_web[:3800] + f"\n\n(Fonte: {fonte})")
                ok, prov, fonte_web = True, "Web Search", fonte
                _texto_fontes = ctx_web
            else:
                resp = ("Não consegui contatar as IAs nem obter resultado útil na web agora. "
                        "Tente reformular ou veja o status das chaves no menu lateral.")
                prov = "sem resposta"
                ss.last_info = "⚠️ IAs e web indisponíveis no momento"
    if ok and _FONTES_OK and fonte_web not in ("llm_direto", "fallback_llm"):
        # Aprende o caminho a partir do texto da busca (que traz as
        # URLs). prompt_llm ja contem o bloco [DADOS DA INTERNET]; no
        # fallback sem LLM, o texto e ctx_web.
        try:
            _fontes.aprender(prompt, _texto_fontes, b2_get, b2_put)
        except Exception:
            pass
    if _tentou_fonte:
        # Honestidade: a fonte salva falhou e a resposta veio da busca
        # normal — diz isso, em vez de fingir que foi direto na fonte.
        # Vale tambem quando a LLM falhou (ok=False): o aviso nao se
        # perde junto com a resposta (correcao O2).
        resp += ("\n\n⚠️ Tentei a fonte salva (%s) primeiro, mas não "
                 "consegui o dado lá — caí para a busca normal."
                 % (_host_fonte or "fonte direta"))
    if _busca_real_aplica and _busca_real is not None and ok:
        # Lista deterministica de fontes verificadas: os links da
        # resposta vem do codigo, nunca da LLM.
        resp += "\n\n" + g.get("_busca_real").formatar_lista_verificada(_busca_real)
    # CEREBRO — fontes completas no app (deterministico, fora da LLM).
    # O flag e consumido aqui (pop) para nao vazar para o proximo turno.
    # Com busca real, o rodape antigo NAO entra: ele extrairia URLs
    # do prompt_llm e duplicaria a lista verificada acima.
    try:
        _mod_c = g.get("_cerebro_criador")
        if _mod_c is not None and not _busca_real_aplica and g.pop("_cerebro_eh_criador", None):
            import re as _re
            _urls_app = _re.findall(r"https?://[^\s\)\]]+", prompt_llm or "")
            _urls_app = list(dict.fromkeys(_urls_app))  # dedup, ordem mantida
            resp = _mod_c.formatar_fontes_de_texto_e_urls(resp, _urls_app)
    except Exception:
        pass
    g["add_message"](sid, "user", prompt)
    ss.messages.append({"role": "assistant", "content": resp})
    g["add_message"](sid, "assistant", resp)
    if ok:
        ss.last_info = (f"✅ Respondeu: {prov}" + (f" (falhou: {'; '.join(erros)})" if erros else "")
                        + (" · 🌐 web: " + fonte_web if fonte_web else ""))
    _log_etapa("chat: resposta pronta (%.1fs, ok=%s, prov=%s)"
               % (time.time() - _t0_chat, ok, prov))
    return resp


def _imagem_natural_mod():
    """Modulo zeus_imagem_natural ou None (fail-open). Nunca levanta."""
    try:
        import zeus_imagem_natural as _m
        return _m
    except Exception:
        pass
    try:
        from agentes import zeus_imagem_natural as _m2
        return _m2
    except Exception:
        return None


def _exec_midia_app(pedido, skill, tipo):
    """Executor de midia do app: envolve make_image/make_video (_G).

    Video vai em segundo plano (helper _video_job_iniciar do app):
    devolve ok=True com texto de aviso e midia None -- o video
    aparece no chat quando ficar pronto. Sem o helper (host antigo),
    cai no make_video sincrono de antes.
    Marketing usa exec_marketing_app (pesquisa + copy + imagem).
    Editar usa a foto anexada no icone 📷 do chat
    (session_state["chat_foto_anexo"], com fallback para
    session_state["foto_bytes"] da sidebar); sem foto, erro
    honesto pedindo o anexo. A edicao usa permitir_recriar=False:
    nunca apresenta uma recriacao como foto editada."""
    _log = []
    try:
        if tipo == "video":
            _iniciar = _G.get("_video_job_iniciar")
            if callable(_iniciar):
                # GEMINI-MIDIA: com foto anexada, o video parte
                # dela (foto->video); sem anexo, texto->video.
                _img_video = None
                _anexo_v = st.session_state.get("chat_foto_anexo") or {}
                if isinstance(_anexo_v, dict) and _anexo_v.get("bytes"):
                    _img_video = _anexo_v["bytes"]
                elif st.session_state.get("foto_bytes"):
                    _img_video = st.session_state.get("foto_bytes")
                _iniciar(pedido, _img_video,
                         st.session_state.get("session_id", ""))
                return {"ok": True, "midia": None, "mime": "video/mp4",
                        "texto": ("🎬 Gerando o vídeo em segundo plano — "
                                  "ele aparece aqui no chat quando ficar "
                                  "pronto (pode levar alguns minutos)."),
                        "fonte": "app:video-bg"}
            data = _G["make_video"](pedido, _log)
            mime = "video/mp4"
        elif tipo == "marketing":
            _mkt = _G.get("exec_marketing_app")
            if not callable(_mkt):
                return {"ok": False,
                        "erro": "marketing indisponivel neste app"}
            return _mkt(pedido, skill)
        elif tipo == "buscar_web":
            # IMAGEM-NATURAL (item 6): busca a imagem na internet (foto
            # real, nao gerada) — Openverse, com Wikimedia de fallback.
            _mod_bw = _imagem_natural_mod()
            if _mod_bw is None:
                return {"ok": False,
                        "erro": "busca de imagem indisponível neste app"}
            _consulta_bw = _mod_bw.extrair_consulta_busca(pedido)
            _res_bw = _mod_bw.buscar_imagem_web(_consulta_bw)
            if not _res_bw.get("ok"):
                return {"ok": False,
                        "erro": _mod_bw.mensagem_falha_midia(
                            _res_bw.get("erro") or "busca falhou",
                            "buscar_web")}
            _urls_bw = [i.get("url") for i in (_res_bw.get("imagens") or [])
                        if i.get("url")]
            _bytes_bw, _mime_bw, _url_bw = _mod_bw.baixar_imagem_valida(
                _urls_bw)
            if not _bytes_bw:
                return {"ok": False,
                        "erro": _mod_bw.mensagem_falha_midia(
                            "busca sem imagem valida", "buscar_web")}
            _titulo_bw = ""
            for _item_bw in (_res_bw.get("imagens") or []):
                if _item_bw.get("url") == _url_bw:
                    _titulo_bw = _item_bw.get("titulo") or ""
                    break
            return {"ok": True, "midia": _bytes_bw,
                    "mime": _mime_bw or "image/jpeg",
                    "texto": ("🔍 Achei na internet%s."
                              % (": " + _titulo_bw[:80] if _titulo_bw else "")),
                    "fonte": "app:buscar_web"}
        elif tipo == "editar":
            # GEMINI-MIDIA: edita de verdade com a foto anexada
            # (antes so devolvia erro mandando para o campo separado).
            _foto = None
            _anexo = st.session_state.get("chat_foto_anexo") or {}
            if isinstance(_anexo, dict) and _anexo.get("bytes"):
                _foto = _anexo["bytes"]
            elif st.session_state.get("foto_bytes"):
                _foto = st.session_state.get("foto_bytes")
            if not _foto:
                return {"ok": False,
                        "erro": ("Para editar, anexa a foto no ícone "
                                 "📷 do chat e escreve o que fazer "
                                 "com ela.")}
            _edit = _G.get("editar_imagem")
            if not callable(_edit):
                return {"ok": False,
                        "erro": "edição de foto indisponível neste app"}
            _out, _modo = _edit(_foto, pedido, pedido, _log,
                                permitir_recriar=False)
            if not _out:
                _err = "; ".join(_log)[:200] or "sem foto editada"
                # IMAGEM-NATURAL (item 6): erro explicado em linguagem
                # plaina; o prefixo de limite antigo vira a mensagem do
                # explicador (que ja diz "tenta amanha").
                _mod_ed = _imagem_natural_mod()
                if _mod_ed is not None:
                    try:
                        _err = _mod_ed.mensagem_falha_midia(_err, "editar")
                    except Exception:
                        if "LIMITE_DIARIO_GEMINI" in _err:
                            _err = ("O limite diário do Gemini gratuito "
                                    "estourou — tenta mais tarde ou amanhã. "
                                    + _err)
                elif "LIMITE_DIARIO_GEMINI" in _err:
                    _err = ("O limite diário do Gemini gratuito "
                            "estourou — tenta mais tarde ou amanhã. "
                            + _err)
                return {"ok": False, "erro": _err}
            # Consome o anexo (nao vazar para o proximo turno).
            st.session_state.pop("chat_foto_anexo", None)
            return {"ok": True, "midia": _out, "mime": "image/png",
                    "texto": "🖼️ Foto editada.", "fonte": "app:editar"}
        else:
            data = _G["make_image"](pedido, _log)
            mime = "image/png"
    except Exception as exc:
        # IMAGEM-NATURAL (item 6): a excecao vira erro explicado em
        # linguagem plaina (com a causa), nao o tipo cru da excecao.
        _err_exc = str(exc)[:200]
        _mod_exc = _imagem_natural_mod()
        if _mod_exc is not None:
            try:
                _ctx_exc = {"imagem": "gerar", "video": "video",
                            "editar": "editar",
                            "buscar_web": "buscar_web"}.get(tipo, "gerar")
                _err_exc = _mod_exc.mensagem_falha_midia(_err_exc, _ctx_exc)
            except Exception:
                pass
        return {"ok": False, "erro": _err_exc}
    if not data:
        _err_nodata = "; ".join(_log)[:200] or "sem midia"
        _mod_nd = _imagem_natural_mod()
        if _mod_nd is not None:
            try:
                _err_nodata = _mod_nd.mensagem_falha_midia(
                    _err_nodata, "gerar")
            except Exception:
                pass
        return {"ok": False, "erro": _err_nodata}
    return {"ok": True, "midia": data, "mime": mime, "texto": "",
            "fonte": "app:%s" % tipo}


def _catalogo_registrar_app(ferramenta, ok, url=None, descricao=None,
                            tags=None):
    """Callback do resolver -> catalogo vivo (midia: registro do
    desfecho com taxa de sucesso). Nunca levanta."""
    try:
        _mod = _G.get("_cerebro_catalogo")
        if _mod is None:
            return
        _mod.registrar_resultado(
            _G.get("zf_b2_get_v2"), _G.get("zf_b2_put_v2"), ferramenta, ok,
            url=url, descricao=descricao, tags=tags,
            cache=_CATALOGO_CACHE)
    except Exception:
        pass


def _cerebro_garantir_sementes_app():
    """Instala 1x por processo as sementes que faltarem no registro
    (editar_foto, fazer_marketing). Nunca levanta."""
    global _SEMENTES_GARANTIDAS
    if _SEMENTES_GARANTIDAS:
        return
    _SEMENTES_GARANTIDAS = True
    try:
        _mod = _G.get("_cerebro_skills")
        if _mod is None:
            return
        _mod.instalar_sementes(
            _G.get("zf_b2_get_v2"), _G.get("zf_b2_put_v2"),
            cache=_G.setdefault("_cerebro_skills_cache",
                               {"dados": None, "ts": 0}))
    except Exception:
        pass


def _ponte_token_github():
    """Token do GitHub para a ponte no app (L1).

    O modulo da ponte so le o token de os.environ, mas o app le a
    chave dos Streamlit Secrets (via _zf_agentes_segredo) e nunca a
    exporta para o env — sem o token explicito, a escalada no app
    falha com "sem chave do GitHub". Devolve "" quando nao ha chave
    (o adaptador volta a se comportar como antes: leitura publica
    funciona, escrita falha com honestidade). Nunca levanta."""
    try:
        _fn = _G.get("_zf_agentes_segredo")
        if callable(_fn):
            _tok = (_fn("GITHUB_API_KEY") or _fn("GITHUB_TOKEN") or "").strip()
            if _tok:
                return _tok
    except Exception:
        pass
    try:
        return (os.environ.get("GITHUB_API_KEY", "")
                or os.environ.get("GITHUB_TOKEN", "") or "").strip()
    except Exception:
        return ""


def _ponte_classificar_tipo(t):
    """Tipo da ponte no app (mesma regra do bot, §4.2).

    Ordem: detectar_tipo_midia, palavras de avatar/marketing,
    gatilhos das SEMENTES (casar_gatilhos). Devolve None quando nao
    e pedido de midia. Nunca levanta."""
    try:
        _mod = _G.get("_cerebro_skills")
        if _mod is None:
            return None
        # IMAGEM-NATURAL (item 6): linguagem livre; vem ANTES do
        # detectar_tipo_midia (a palavra "imagem" no pedido sem
        # assunto escalaria um job sem assunto). Com foto anexada,
        # "deixa desse jeito" vira edicao. Sem assunto, None.
        try:
            _mod_pc = _imagem_natural_mod()
            if _mod_pc is not None:
                _anexo_pc = st.session_state.get("chat_foto_anexo") or {}
                _tem_foto_pc = bool(
                    (isinstance(_anexo_pc, dict)
                     and _anexo_pc.get("bytes"))
                    or st.session_state.get("foto_bytes"))
                _cls_pc = _mod_pc.classificar_pedido_imagem(
                    t, tem_foto=_tem_foto_pc)
                if _cls_pc and _cls_pc.get("acao") == "sem_assunto":
                    return None
                if _cls_pc and _cls_pc.get("acao") == "buscar_web":
                    return "imagem"
                if _cls_pc and _cls_pc.get("acao") == "gerar":
                    return "imagem"
                if _cls_pc and _cls_pc.get("acao") == "editar":
                    return "edicao_foto"
                if _cls_pc and _cls_pc.get("acao") == "video":
                    return "video"
        except Exception:
            pass
        _tipo = _mod.detectar_tipo_midia(t)
        if _tipo is not None:
            return _tipo
        _ta = (t or "").lower()
        if "avatar" in _ta:
            return "avatar"
        if any(p in _ta for p in (
                "marketing", "anuncio", "propaganda", "flyer",
                "cartaz", "post de")):
            return "marketing"
        for _semente in (_mod.SEMENTES or []):
            if _mod.casar_gatilhos(t, _semente):
                _rota = _semente.get("rota")
                if _rota == "midia:editar":
                    return "edicao_foto"
                if _rota == "midia:marketing":
                    return "marketing"
                if _rota == "midia:imagem":
                    return "imagem"
                if _rota == "midia:video":
                    return "video"
    except Exception:
        return None
    return None


def processar_prompt(prompt: str) -> str:
    t = (prompt or "").strip()
    if not t:
        return ""
    # BRAVO DETERMINISTICO (2026-12-10): pergunta trivial de 1a vez
    # (sem isencao) responde a bronca pronta, SEM LLM, SEM memoria
    # direta e SEM skill — instantaneo. A funcao regista n=1 quando
    # dispara (a voz/cena leem o n depois de processar_prompt) e nao
    # regista nada quando nao dispara (o registo normal acontece no
    # caminho LLM, sem duplo registo). Nao-trivial, isento ou
    # repeticao seguem o fluxo exatamente como antes. Sem a funcao
    # (app antigo), segue o fluxo antigo.
    try:
        _fn_triv = _G.get("_zeus_trivial_deterministica")
        if callable(_fn_triv):
            _bronca = _fn_triv(t)
            if _bronca:
                _registrar(t, _bronca)
                st.session_state.last_info = "😠 Bravo (pergunta trivial)"
                return _bronca
    except Exception:
        pass
    # IMAGEM-NATURAL (item 6, caso vivo 22:12): pedido de imagem sem
    # assunto — pergunta na hora, sem escalar para a ponte.
    try:
        _mod_sa = _imagem_natural_mod()
        if _mod_sa is not None:
            _cls_sa = _mod_sa.classificar_pedido_imagem(t)
            if _cls_sa and _cls_sa.get("acao") == "sem_assunto":
                _txt_sa = ("Sem link, prometo. Mas qual imagem você quer? "
                           "Me diz o que é a imagem — por exemplo: “um dragão "
                           "dourado voando” — que eu gero ela pra você.")
                _registrar(t, _txt_sa)
                st.session_state.last_info = "🖼️ Imagem sem assunto"
                return _txt_sa
    except Exception:
        pass
    # CEREBRO — skill-first (antes das rotas fixas). _G e o globals()
    # do app.py (zeus_acoes.instalar, app.py:70).
    try:
        _mod = _G.get("_cerebro_skills")
        if _mod is not None:
            _cerebro_garantir_sementes_app()
            _res = _mod.resolver_pedido(
                t, _G.get("zf_b2_get_v2"), _G.get("zf_b2_put_v2"),
                {"midia:imagem": lambda p, s: _exec_midia_app(p, s, "imagem"),
                 "midia:video": lambda p, s: _exec_midia_app(p, s, "video"),
                 "midia:editar": lambda p, s: _exec_midia_app(p, s, "editar"),
                 "midia:marketing": lambda p, s: _exec_midia_app(p, s, "marketing"),
                 "midia:buscar_web": lambda p, s: _exec_midia_app(p, s, "buscar_web")},
                buscar_web_fn=lambda q: {"texto": _G["web_search"](q)[0],
                                         "urls": []},
                llm_fn=None,
                cache=_G.setdefault("_cerebro_skills_cache",
                                    {"dados": None, "ts": 0}),
                catalogo_registrar=_catalogo_registrar_app)
            # PONTE MUSE (ultimo passo): a cascata do app falhou.
            # POSICAO RE-DERIVADA no main pos-PR1 (ver RELATORIO-
            # REBUILD.md): o RELATORIO §5.1 punha este bloco DEPOIS
            # do `if origem in ("skill", "aprendido")`, mas a PR 1
            # acrescentou ali um `if _r.get("erro"): return ...` --
            # e toda falha de skill de midia volta {"ok": False,
            # "erro": ...}, entao o bloco nunca seria alcancado no
            # caso B1 (HIT de skill aprendida que falhou). Aqui,
            # logo apos o resolver, o bloco intercepta ANTES de
            # qualquer retorno da cascata; quando nao e pedido de
            # midia, ele nao faz nada e o fluxo segue exatamente
            # como a PR 1 escreveu (erro honesto / _rotear / LLM).
            # B1: "falhou" = origem "falha" (MISS) OU "skill" com
            # resultado ok == False (HIT de skill aprendida que falhou).
            _ponte_app = _G.get("_ponte_muse")
            if (_ponte_app is not None
                    and _ponte_app.deve_escalar(_res)):
                # Classificacao pela mesma regra do bot (§4.2),
                # com gatilhos das sementes (edicao/marketing sem a
                # palavra foto/imagem/video) — ver _ponte_classificar_tipo.
                _tipo = _ponte_classificar_tipo(t)
                if _tipo:
                    # edicao_foto sem foto: nao escalar (a ponte nao
                    # transporta foto). Com foto anexada no icone 📷
                    # do chat, edita aqui mesmo via executor; sem
                    # foto, a resposta honesta do executor vale.
                    if _tipo == "edicao_foto":
                        _anexo_p = (st.session_state.get("chat_foto_anexo")
                                    or {})
                        _tem_foto = bool(
                            (isinstance(_anexo_p, dict)
                             and _anexo_p.get("bytes"))
                            or st.session_state.get("foto_bytes"))
                        if _tem_foto:
                            _r_ed = _exec_midia_app(t, None, "editar")
                            if _r_ed.get("midia"):
                                st.session_state["cerebro_midia"] = (
                                    _r_ed.get("midia"),
                                    _r_ed.get("mime") or "image/png")
                                _txt_ed = (_r_ed.get("texto")
                                           or "✅ Foto editada.")
                                _registrar(t, _txt_ed)
                                return _txt_ed
                            _err_ed = ("❌ " + str(
                                _r_ed.get("erro")
                                or "sem foto editada")[:300])
                            _registrar(t, _err_ed)
                            return _err_ed
                        _err_foto = ("❌ Para editar, anexa a foto no ícone "
                                     "📷 do chat e escreve o que fazer "
                                     "com ela.")
                        _registrar(t, _err_foto)
                        return _err_foto
                    # L1: token explicito — o app le a chave dos
                    # Secrets e nunca a exporta para o env.
                    _gh = _ponte_app.adaptador_github(
                        token=_ponte_token_github())
                    _pend = st.session_state.get("ponte_muse_pendentes") or []
                    # N2: a lista duravel de pendentes (session_state)
                    # e passada para o escalar — o mesmo pedido nao cria
                    # um segundo job depois de restart/reload.
                    _esc = _ponte_app.escalar_para_muse(
                        _gh, t, _tipo, "app",
                        st.session_state.session_id,
                        pendentes=_pend,
                        pendentes_atuais=len(_pend))
                    if _esc.get("ok"):
                        # Nao duplicar a entrada quando o escalar
                        # reutilizou um job duravel (duplicado=True).
                        if _esc["job_id"] not in {
                                p.get("job_id") for p in _pend
                                if isinstance(p, dict)}:
                            _pend.append({"job_id": _esc["job_id"],
                                          "chat_id": st.session_state.session_id,
                                          "origem": "app", "tipo": _tipo,
                                          "pedido": t, "criado_ts": time.time()})
                            st.session_state["ponte_muse_pendentes"] = _pend
                        _registrar(t, _ponte_app.mensagem_entrega(
                            {"pedido": t}, "escalado"))
                        return _ponte_app.mensagem_entrega(
                            {"pedido": t}, "escalado")
            if _res.get("origem") in ("skill", "aprendido"):
                _r = _res.get("resultado") or {}
                if _r.get("midia"):
                    # A midia vai para o session_state; o hunk A3.3
                    # (logo apos o expander do historico, app.py:9026)
                    # a exibe no fluxo do chat.
                    st.session_state["cerebro_midia"] = (
                        _r.get("midia"), _r.get("mime") or "image/png")
                    # B6: o turno skill-first tambem entra no historico
                    # (ss.messages + B2); sem isso ele some no rerun.
                    # Texto + midia juntos (marketing): o texto e a
                    # resposta; sem texto, o aviso padrao.
                    _txt = _r.get("texto") or "✅ Pronto — gerei a mídia."
                    _registrar(t, _txt)
                    return _txt
                if _r.get("texto"):
                    _registrar(t, _r.get("texto"))
                    return _r.get("texto")
                if _r.get("erro"):
                    # A skill tentou e falhou (ex.: sem foto para
                    # editar): responde o erro honesto em vez de cair
                    # na LLM, que poderia inventar uma resposta.
                    _err = "❌ " + str(_r.get("erro"))[:300]
                    _registrar(t, _err)
                    return _err
    except Exception:
        pass
    try:
        resposta = _rotear(t)
    except Exception as e:
        resposta = f"❌ Erro ao executar o comando: {type(e).__name__}: {str(e)[:150]}"
    if resposta is not None:
        _registrar(t, resposta)
        st.session_state.last_info = "⚡ Comando executado"
        return resposta
    return _chat_normal(t)


def _detalhe_erro_corrigido(e: Exception) -> str:
    resp = getattr(e, "response", None) or {}
    err = resp.get("Error") or {}
    base = f"{type(e)._name_}: {e}"
    if err.get("Code") or err.get("Message"):
        return f"{base} [{err.get('Code', '')} - {err.get('Message', '')}]"
    return base


def instalar(g: dict):
    global _G
    _G = g
    g["_detalhe_erro"] = _detalhe_erro_corrigido
    original = g.get("add_message")
    if original and not getattr(original, "_za_seguro", False):
        def add_message_seguro(*a, **k):
            try:
                return original(*a, **k)
            except Exception:
                return None
        add_message_seguro._za_seguro = True
        g["add_message"] = add_message_seguro
    return processar_prompt
def _secret(chave: str, padrao: str = "") -> str:
    # 1. Prioriza variáveis de ambiente (funciona no GitHub Actions e em qualquer ambiente)
    env_val = os.environ.get(chave)
    if env_val:
        return _limpar(env_val)
    # 2. Tenta st.secrets de forma segura
    try:
        sec = st.secrets
        val = sec.get(chave)
        if not val:
            for _, bloco in sec.items():
                if hasattr(bloco, "get"):
                    val = bloco.get(chave)
                    if val:
                        break
        if val:
            return _limpar(val)
    except Exception:
        pass
    return _limpar(padrao)


def _smtp_cfg() -> dict:
    user = _secret("EMAIL_USER") or _secret("SMTP_USER")
    password = _secret("EMAIL_PASS") or _secret("SMTP_PASS")
    host = _secret("SMTP_HOST", "smtp.gmail.com")
    port_raw = _secret("SMTP_PORT", "587")
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    return {"user": user, "pass": password, "host": host, "port": port}


def enviar_email(destinatario: str, assunto: str, corpo: str) -> str:
    cfg = _smtp_cfg()
    if not cfg["user"] or not cfg["pass"]:
        return "❌ Credenciais de e-mail ausentes (configure EMAIL_USER e EMAIL_PASS)."

    msg = EmailMessage()
    msg["From"] = cfg["user"]
    msg["To"] = destinatario
    msg["Subject"] = assunto
    msg.set_content(corpo)

    try:
        if cfg["port"] == 465:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15, context=ctx) as smtp:
                smtp.login(cfg["user"], cfg["pass"])
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                smtp.login(cfg["user"], cfg["pass"])
                smtp.send_message(msg)
        return f"✅ E-mail enviado para {destinatario}."
    except Exception as e:
        return f"❌ Falha ao enviar e-mail: {type(e)._name_}: {e}"


def _tg_cfg() -> tuple[str, str]:
    token = _secret("TELEGRAM_TOKEN") or _secret("BOT_TOKEN") or _secret("token")
    chat_id = _secret("TELEGRAM_CHAT_ID") or _secret("CHAT_ID") or _secret("chat_id")
    return token, chat_id


def telegram_enviar(texto: str, chat_id: str | None = None) -> str:
    msg_txt = (texto or "").strip()
    if not msg_txt:
        return "❌ Digite a mensagem para enviar no Telegram."
    token, default_chat = _tg_cfg()
    destino = str(chat_id or default_chat or "").strip()
    if not token or not destino:
        return "❌ Telegram sem token ou chat_id configurados."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    status, resp = _http("POST", url, corpo={"chat_id": destino, "text": msg_txt[:4000]}, timeout=15)
    if 200 <= status < 300:
        return "✅ Mensagem enviada no Telegram."
    return f"❌ Falha no Telegram (HTTP {status}): {resp[:200]}"
