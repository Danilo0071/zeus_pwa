"""Roteador Rust no Zeus vivo (Atlas+Íris v143, ordem Danilo 31/12).

Forma segura: processo Rust persistente no host do servidor, onde o
roteador ja decide. WASM no cliente duplicaria a decisao (cliente ja
tem ehCod/anti-repeticao) e nao provaria o servidor.

Seguranca/fallback (nunca quebra conversa):
- ZEUS_ROTEADOR_RUST=0 desliga; sem binario e sem rustc = None.
- Binario: ZEUS_ROTEADOR_RUST_BIN, agentes/zeus-roteador-rust,
  /tmp/zeus-roteador-rust; se ausente e rustc existir, compila a
  fonte agentes/roteador_rust/src/main.rs p/ /tmp uma vez (timeout).
- Processo unico stdin/stdout, lock, timeout 0,5s por frase; morreu/
  travou/resposta invalida = mata, None, chamador usa Python.
- Rust so entrega intencao+confianca+segunda; slots/negacoes/
  continuacao continuam do Python (mesmos exemplos TF-IDF).
Sem segredo, sem rede, sem trade.
"""
import base64, os, platform, select, shutil, stat, subprocess, threading
DIAG={"erro":None,"binario":None,"arch":platform.machine(),"libc":platform.libc_ver()}

_LOCK = threading.Lock()
_PROC = None
_TENTOU_BUILD = False

def _binario():
    global _TENTOU_BUILD
    if os.environ.get("ZEUS_ROTEADOR_RUST", "1") == "0":
        return None
    aqui = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("ZEUS_ROTEADOR_RUST_BIN"),
              os.path.join(aqui, "zeus-roteador-rust"),
              "/tmp/zeus-roteador-rust"):
        if p and os.path.isfile(p):
            if os.access(p, os.X_OK):
                DIAG["binario"]=p; return p
            # GitHub/web upload perde bit exec: copia p/ /tmp e chmod.
            try:
                destino="/tmp/zeus-roteador-rust"
                shutil.copyfile(p,destino); os.chmod(destino,0o755)
                DIAG["binario"]=destino+" (chmod)"; return destino
            except Exception as e:
                DIAG["erro"]="chmod/copia: %r"%e
    # Fallback garantido: binario em base64 (texto sobrevive upload).
    b64=os.path.join(aqui,"zeus-roteador-rust.b64")
    if os.path.isfile(b64):
        try:
            destino="/tmp/zeus-roteador-rust"
            dados=base64.b64decode(open(b64).read())
            open(destino,"wb").write(dados); os.chmod(destino,0o755)
            DIAG["binario"]=destino+" (b64)"; return destino
        except Exception as e:
            DIAG["erro"]="b64: %r"%e
    if _TENTOU_BUILD:
        return None
    _TENTOU_BUILD = True
    rustc = shutil.which("rustc")
    fonte = next((c for c in (os.path.join(aqui, "roteador_rust", "src", "main.rs"),
                 os.path.join(aqui, "agentes", "roteador_rust", "src", "main.rs"))
                 if os.path.isfile(c)), "")
    if not rustc or not os.path.isfile(fonte):
        return None
    try:
        subprocess.run([rustc, "-O", "-C", "lto=fat", "-C", "strip=symbols",
                        fonte, "-o", "/tmp/zeus-roteador-rust"],
                       timeout=60, capture_output=True)
    except Exception:
        return None
    p = "/tmp/zeus-roteador-rust"
    return p if os.path.isfile(p) and os.access(p, os.X_OK) else None

def _proc():
    global _PROC
    if _PROC is not None and _PROC.poll() is None:
        return _PROC
    b = _binario()
    if not b:
        return None
    try:
        _PROC = subprocess.Popen([b], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True,
                                 bufsize=1)
    except Exception as e:
        DIAG["erro"]="exec %s: %r"%(b,e); _PROC = None
    return _PROC

def classificar_rust(texto):
    """-> {intencao,confianca,segunda,margem,fonte:'rust'} ou None."""
    t = " ".join(str(texto or "").split())[:2000]
    if not t:
        return None
    with _LOCK:
        p = _proc()
        if p is None:
            return None
        try:
            p.stdin.write(t + "\n"); p.stdin.flush()
            r, _, _ = select.select([p.stdout], [], [], 0.5)
            if not r:
                raise TimeoutError
            linha = p.stdout.readline().strip().split("\t")
            intencao, conf, segunda, conf2 = linha[0], float(linha[1]), linha[2], float(linha[3])
            if not intencao.replace("_", "").isalpha() or not (0 <= conf <= 1):
                raise ValueError
            return {"intencao": intencao, "confianca": conf,
                    "segunda": segunda, "margem": round(conf - conf2, 3),
                    "fonte": "rust"}
        except Exception:
            try: p.kill()
            except Exception: pass
            globals()["_PROC"] = None
            return None

def classificar_com_rust(texto, contexto=None):
    """Rust decide intencao; Python completa slots/negacoes.
    Qualquer falha do Rust = resultado Python puro (fallback)."""
    try:
        from agentes.zeus_roteador import classificar as _py
    except Exception:
        from zeus_roteador import classificar as _py
    base = _py(texto, contexto)
    r = classificar_rust(texto)
    if not r:
        base = dict(base); base["fonte"] = "python"; return base
    # Conservador: Rust so vence com confianca minima do uso atual
    # (0,30 codigo em parafrase); abaixo, Python manda.
    if r["confianca"] >= 0.30:
        base = dict(base); base.update(r)
    else:
        base = dict(base); base["fonte"] = "python"
    return base

def _enviar(linha, timeout=0.5):
    with _LOCK:
        p = _proc()
        if p is None:
            return None
        try:
            p.stdin.write(linha + "\n"); p.stdin.flush()
            r, _, _ = select.select([p.stdout], [], [], timeout)
            if not r:
                raise TimeoutError
            return p.stdout.readline().strip()
        except Exception:
            try: p.kill()
            except Exception: pass
            globals()["_PROC"] = None
            return None

def indexar_fichas_rust(linhas):
    """v144: índice entidade/conceito das fichas Neuralese no Rust.
    -> nº de chaves indexadas ou None (fallback índice Python)."""
    if _enviar("LIMPA") is None:
        return None
    total = None
    for linha in linhas or []:
        resp = _enviar("FICHA\t" + " ".join(str(linha).split()))
        if resp is None or not resp.startswith("OK\t"):
            return None
        total = int(resp.split("\t")[1])
    return total if total is not None else 0

def buscar_fichas_rust(conceitos):
    """-> [ids candidatos ranqueados] ou None (fallback Python)."""
    q = " ".join(sorted(conceitos or []))
    if not q:
        return None
    resp = _enviar("BUSCA\t" + q)
    if resp is None or not resp.startswith("FICHAS\t"):
        return None
    corpo = resp.split("\t", 1)[1] if "\t" in resp else ""
    return [parte.rsplit(":", 1)[0] for parte in corpo.split(",") if parte]
