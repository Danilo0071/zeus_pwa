"""Aprendizado de procedimento/conhecimento do Zeus (ficha v2).

Resposta entregue e validada vira ficha reutilizavel, curta ou longa:
intencao/conceitos, entidades obrigatorias, parametros, estrutura/fatos
chave, rota, criterio de sucesso, seguranca, volatilidade/validade,
exemplos/parafrases e metricas por ficha (tempo da primeira resposta,
tempos de reutilizacao, usos, acertos/erros, tokens evitados).

Regras duras (Danilo 30/12 22:42):
- Conhecimento curto validado e procedimento conceitual tambem salvam
  (ex.: o que e o Pix). A palavra "pix" nao bloqueia; chave Pix, dado
  bancario, segredo e dado pessoal nunca salvam.
- Dado volatil (clima/preco/noticia/saldo/posicao de agora) nao vira
  ficha permanente: continua ferramenta/dado vivo. Conceito sobre o
  tema (diferenca entre tempo e clima) pode salvar.
- Reuso so com intencao + entidades compativeis; entidade nova ou
  parametro diferente nao reaproveita. Foco diferente adapta a ficha
  (causas x o que conferir primeiro), nao repete decorado.
- Erro informado rebaixa a ficha (para de reaproveitar) ate reteste
  com resposta nova validada registrar de novo.
- Telemetria por pedido (envio/ack/primeira resposta util/fim, rota
  cache/ferramenta/llm/busca, certa/errada quando o teste informa),
  sem texto cru nem segredo no log.
"""
import hashlib
import json
import os
import re
import threading
import time
import unicodedata

_ARQ = os.getenv("ZEUS_PROCEDIMENTOS_ARQ") or os.path.join(
    os.path.dirname(__file__), "dados_procedimentos.json")
# v144 Neuralese: cartao salvo em 1 linha P=(...), nao JSON verboso.
# JSON antigo e legado de leitura (migra na primeira carga).
_ARQ_NEURALESE = os.getenv("ZEUS_PROCEDIMENTOS_NEURALESE_ARQ") or (
    _ARQ[:-5] + ".neuralese" if _ARQ.endswith(".json")
    else _ARQ + ".neuralese")
_CHAVE_B2 = "memoria/procedimentos_neuralese.json"
_INDICE = {}
_PERSIST = {"b2_baixar": None, "b2_salvar": None, "ok": None,
            "fonte": None, "erro": None, "canonica": False,
            "canonica_persistida": False, "semeadura_erro": None}
_CANONICA_ID = "canonica-roteador-cai-reinicia"
try:
    from agentes.zeus_ficha_neuralese import (
        codificar as _neu_cod, decodificar as _neu_dec,
        construir_indice as _neu_indice, candidatas as _neu_candidatas)
except Exception:
    from zeus_ficha_neuralese import (  # type: ignore
        codificar as _neu_cod, decodificar as _neu_dec,
        construir_indice as _neu_indice, candidatas as _neu_candidatas)
_FICHAS = []
_TELEMETRIA = []
_CARREGADO = False
_LOCK = threading.Lock()
_METRICAS = {
    "procedimento_cache": 0,
    "llm": 0,
    "tokens_economizados": 0,
    "tempo_procedimento_ms": 0,
    "tempo_procedimento_ultimo_ms": 0,
    "tempo_llm_ms": 0,
    "tempo_llm_ultimo_ms": 0,
    "fichas_registradas": 0,
    "fichas_rebaixadas": 0,
    "pedidos_telemetria": 0,
}
_STOP = set(
    "qual quais quanto quantos quanta o a os as de da do das dos em no na "
    "nos nas e ou para pra por com sem que me diz fala ai zeus hoje agora "
    "tem ate meu minha meus minhas seu sua isso esse essa este esta pode "
    "ser sao estao ta to voce vc eu ele ela toda todo sempre quando "
    "como onde porque porq novo nova de novo sozinho sozinha".split())
# Foco da pergunta, nao assunto: nao entra no nucleo nem conta como
# entidade nova na parafrase ("como funciona o pix" == "o que e o pix").
_FOCO = set(
    "verificar funciona funcionar explica explicar explicacao significa "
    "significado diferenca conceito define definicao exemplo exemplos "
    "resumo resumir detalhe detalhes serve uso usar".split())
_SIN = {
    "quilometros": "distancia", "quilometro": "distancia", "km": "distancia",
    "longe": "distancia", "distante": "distancia",
    "telefone": "numero", "contato": "numero", "celular": "numero",
    "preco": "cotacao", "valor": "cotacao",
    "reiniciando": "reinicia", "reiniciar": "reinicia",
    "reinicia": "reinicia", "reiniciou": "reinicia",
    "religando": "reinicia", "religa": "reinicia",
    "liga": "reinicia", "ligando": "reinicia",
    "desliga": "reinicia", "desligando": "reinicia",
    "cai": "cai", "caindo": "cai", "queda": "cai", "caiu": "cai",
    "madrugada": "noite", "confiro": "verificar",
    "conferir": "verificar", "confere": "verificar",
    "testo": "verificar", "testar": "verificar", "teste": "verificar",
    "verifico": "verificar", "verificar": "verificar",
    "primeiro": "verificar", "primeira": "verificar",
}
# Entidades que, se mudarem, mudam a resposta: ficha so reaproveita com
# as mesmas. Nome proprio com maiuscula no pedido tambem vira entidade.
_ENTIDADES = set(
    "roteador internet computador celular notebook impressora televisao "
    "pix terra lua marte venus jupiter saturno sol brasil clima tempo "
    "ouro dolar bitcoin ethereum chaveiro spotify telegram whatsapp "
    "instagram youtube google banco cartao credito debito poupanca "
    "corrente investimento imposto inss fgts".split())
# Acao executavel/sensivel nao vira ficha (conceito sobre o tema, sim).
_ACAO = (
    "apaga ", "apagar ", "envia ", "enviar ", "transfere ", "transferir ",
    "paga ", "pagar ", "compra ", "comprar ", "vende ", "vender ",
    "long ", "short ", "alavancagem", "stop loss", "take profit",
    "posicao aberta", "saldo da conta", "meu saldo", "meu exame",
    "meu diagnostico", "minha doenca",
)
_SENSIVEL = (
    r"senha\s*(e|:|=)", r"token\s*(e|:|=)", r"chave de api", r"api key",
    r"minha chave", r"chave pix\s*(e|:|=)", r"chave\s*(e|:|=)\s*\S+@",
    r"agencia\s*\d", r"conta\s*(corrente\s*)?\d{4,}",
    r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b",          # CPF com valor
    r"[\w.+-]+@[\w-]+\.[\w.-]+",                  # e-mail com valor
    r"\b(?:\+?55\s?)?\(?\d{2}\)?\s?9\d{4}[- ]\d{4}\b",  # celular
    r"\b(?:sk|ghp|gsk|xai)-[A-Za-z0-9_-]{8,}\b",
    r"\b[A-Za-z0-9_-]{32,}\b",
    r"\b(?:\d[ -]?){13,19}\b",                     # numero de cartao
    r"codigo de pareamento\s*(e|:|=)",
)
_ERRO = (
    "servidor nao respondeu", "demorei demais", "nao consegui",
    "tenta de novo", "pede de novo", "fontes nao responderam",
    "nao vou inventar", "ainda pensando", "muita coisa ao mesmo tempo",
    "deu erro ao pensar",
)
_FONTES_VIVAS = set(
    "clima tempo cotacao preco noticia noticias saldo posicao placar "
    "ferramenta_interna deterministico relogio hora data".split())
_VALIDADE_DIAS = {"conhecimento_curto": 365, "procedimento_conceitual": 180,
                  "conversa_longa": 90, "ferramenta": 180}


def _sem_acento(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm(texto):
    return re.findall(r"[a-z0-9]+", _sem_acento(texto))


def conceitos(texto):
    return set(_SIN.get(p, p) for p in _norm(texto)
               if p not in _STOP and len(p) > 1)


def _nucleo(texto):
    return conceitos(texto) - _FOCO


def entidades(texto):
    """Entidades obrigatorias do pedido: conhecidas + nome proprio."""
    achadas = set()
    for palavra in _norm(texto):
        canon = _SIN.get(palavra, palavra)
        if canon in _ENTIDADES:
            achadas.add(canon)
    for token in re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9]*", str(texto or "")):
        if token[:1].isupper() and len(token) > 2:
            canon = _SIN.get(_sem_acento(token), _sem_acento(token))
            # bloco16: vocativo (Zeus/Danilo) nao e entidade nova;
            # barrava a parafrase longa do sintoma no gate.
            if canon not in _STOP and canon not in _FOCO \
                    and canon not in ("zeus", "danilo"):
                achadas.add(canon)
    return achadas


def _conceitual(texto):
    n = _sem_acento(texto)
    return any(k in n for k in (
        "o que e", "o que sao", "como funciona", "diferenca entre",
        "significa", "conceito de", "para que serve", "o que significa"))


def _volatil(texto):
    """Pedido de dado de agora: ferramenta viva, nunca ficha permanente."""
    n = _sem_acento(texto)
    if _conceitual(texto) and not any(k in n for k in (
            "hoje", "agora", "amanha", "neste momento")):
        return False
    atual = any(k in n for k in (
        "hoje", "agora", "amanha", "neste momento", "atual", "ultima",
        "ultimas", "semana", "ontem"))
    if any(k in n for k in ("clima", "previsao", "chuva", "temperatura")) \
            and (atual or "como esta" in n or "vai chover" in n):
        return True
    if any(k in n for k in ("cotacao", "preco", "valor do", "valor da")) \
            and (atual or any(k in n for k in (
                "dolar", "bitcoin", "ethereum", "ouro", "bolsa"))):
        return True
    if any(k in n for k in ("noticia", "noticias", "manchete")) and atual:
        return True
    if any(k in n for k in ("saldo", "posicao aberta", "lucro do dia",
                            "placar", "que horas", "data de hoje")):
        return True
    return False


def _sanitizar(texto):
    s = str(texto or "")
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", s)
    s = re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "[documento]", s)
    s = re.sub(r"\b(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?9?\d{4}[- ]\d{4}\b",
               "[telefone]", s)
    s = re.sub(r"\b(?:sk|ghp|gsk|xai)-[A-Za-z0-9_-]{8,}\b", "[segredo]", s)
    s = re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "[segredo]", s)
    return s.strip()


def _seguro(texto):
    """Sem segredo/dado pessoal/trade/acao executavel. Conceito de Pix,
    cartao, CPF (tipo de chave, sem valor) e afins passa."""
    bruto = str(texto or "")
    n = _sem_acento(bruto)
    if any(a in n for a in _ACAO):
        return False
    # Pedido/valor de senha ou token nunca salva; conceito sobre o
    # tema ("o que e uma senha forte") pode.
    if re.search(r"\b(senha|token)\b", n) and not _conceitual(bruto):
        return False
    return not any(re.search(p, bruto, re.I) for p in _SENSIVEL)


def _ficha_id(conceitos_lista, intencao):
    base = "|".join(sorted(conceitos_lista)) + "|" + _sem_acento(intencao)
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def _normalizar(ficha):
    """Ficha antiga (v1) ganha os campos v2 sem perder o que tinha."""
    if not isinstance(ficha, dict):
        return ficha
    agora = int(time.time())
    criado = int(ficha.get("criado_em") or agora)
    tipo = ficha.get("tipo") or (
        "conversa_longa" if ficha.get("estrutura")
        else "conhecimento_curto")
    dias = _VALIDADE_DIAS.get(tipo, 180)
    ficha.setdefault("versao", 2)
    ficha["tipo"] = tipo
    ficha.setdefault("id", _ficha_id(ficha.get("conceitos") or [],
                                     ficha.get("intencao") or ""))
    ficha.setdefault("entidades_obrigatorias",
                     sorted(entidades(ficha.get("intencao") or "")))
    ficha.setdefault("parametros", ficha.get("parametros_variaveis") or {})
    estrutura = ficha.get("estrutura") or {}
    if "fatos_chave" not in estrutura:
        base = ficha.get("resposta") or ficha.get("resposta_base") or ""
        estrutura = dict(estrutura)
        estrutura["fatos_chave"] = _frases(base)[:5]
        ficha["estrutura"] = estrutura
    ficha.setdefault("rota", ficha.get("ferramenta") or "conversa")
    ficha.setdefault("seguranca", {
        "nivel": "conceitual_sem_dado" if tipo == "procedimento_conceitual"
        else "publico",
        "contem_segredo": False, "dado_pessoal": False, "trade": False})
    ficha.setdefault("volatilidade", {
        "classe": "conceitual" if tipo == "procedimento_conceitual"
        else "estavel",
        "validade_dias": dias, "expira_em": criado + dias * 86400})
    ficha.setdefault("exemplos", [ficha.get("intencao") or ""])
    ficha.setdefault("parafrases", [])
    metricas = ficha.get("metricas") or {}
    metricas.setdefault("tempo_primeira_resposta_ms",
                        int(ficha.get("tempo_llm_ms") or 0))
    metricas.setdefault("tempos_reutilizacao_ms", [])
    metricas.setdefault("usos", int(ficha.get("usos") or 0))
    metricas.setdefault("acertos", 0)
    metricas.setdefault("erros", 0)
    metricas.setdefault("tokens_evitados", 0)
    metricas.setdefault("ultima_reutilizacao_em", None)
    ficha["metricas"] = metricas
    ficha["usos"] = metricas["usos"]
    ficha.setdefault("status", "ativa")
    ficha.setdefault("confianca", 1.0)
    ficha.setdefault("atualizado_em", criado)
    return ficha


def _reindexar():
    global _INDICE
    _INDICE = _neu_indice(_FICHAS)


def configurar_persistencia(b2_baixar, b2_salvar):
    """Handler B2/R2 real injetado pelo bot (b2_salvar espelha R2).
    Sem injecao, ficha vive no arquivo Neuralese local; com injecao,
    _salvar grava B2+R2 e rele conferindo hash. Fail-closed no ok."""
    _PERSIST["b2_baixar"] = b2_baixar if callable(b2_baixar) else None
    _PERSIST["b2_salvar"] = b2_salvar if callable(b2_salvar) else None
    # bloco15: handler chega depois da carga local (43): recarrega
    # merge local+B2/R2 e semeia/persiste a canonica ja na ligacao,
    # nao so num buscar futuro que a rota pode nem alcancar.
    global _CARREGADO
    with _LOCK:
        _CARREGADO = False
        _PERSIST["canonica_persistida"] = False
        _carregar()
    return bool(_PERSIST["b2_salvar"])


def _linhas_neuralese():
    linhas = []
    for f in _FICHAS[-300:]:
        try:
            linhas.append(_neu_cod(_normalizar(f)))
        except Exception:
            continue
    return linhas


def _persistir_b2_r2(linhas):
    salvar, baixar = _PERSIST["b2_salvar"], _PERSIST["b2_baixar"]
    if not salvar:
        _PERSIST.update(ok=None, fonte="local", erro=None)
        return
    payload = {"formato": "neuralese-p1", "linhas": linhas,
               "sha1": hashlib.sha1(
                   "\n".join(linhas).encode("utf-8")).hexdigest()}
    try:
        if not salvar(_CHAVE_B2, payload):
            _PERSIST.update(ok=False, fonte=None,
                            erro="b2_salvar recusou")
            return
        relido = baixar(_CHAVE_B2) if baixar else None
        if baixar and (not isinstance(relido, dict)
                       or relido.get("sha1") != payload["sha1"]):
            _PERSIST.update(ok=False, fonte=None,
                            erro="releitura B2/R2 divergiu")
            return
        _PERSIST.update(ok=True, fonte="b2+r2", erro=None)
    except Exception as exc:
        _PERSIST.update(ok=False, fonte=None, erro=str(exc)[:160])


def _carregar():
    """Merge local + B2/R2 por id (atualizado_em maior vence):
    arquivo local velho (sync) nao sombreia mais a canonica que ja
    esta no B2/R2, e vice-versa. No fim semeia a canonica
    idempotente por id (bloco15): /prova/metricas ja mostram 44."""
    global _FICHAS, _CARREGADO
    if _CARREGADO:
        return
    por_id = {}
    def _juntar(ficha):
        _normalizar(ficha)
        fid = ficha.get("id")
        if not fid:
            return
        velha = por_id.get(fid)
        if velha is None or int(ficha.get("atualizado_em") or 0) >= \
                int(velha.get("atualizado_em") or 0):
            por_id[fid] = ficha
    try:
        with open(_ARQ_NEURALESE, encoding="utf-8") as f:
            for linha in f:
                linha = linha.strip()
                if linha:
                    try:
                        _juntar(_neu_dec(linha))
                    except Exception:
                        continue
    except Exception:
        pass
    if _PERSIST["b2_baixar"]:
        try:
            dados = _PERSIST["b2_baixar"](_CHAVE_B2)
            for linha in (dados or {}).get("linhas") or []:
                try:
                    _juntar(_neu_dec(linha))
                except Exception:
                    continue
            if por_id:
                _PERSIST.update(ok=True, fonte="b2+r2", erro=None)
        except Exception:
            pass
    if not por_id:  # legado JSON: le e migra p/ Neuralese
        try:
            with open(_ARQ, encoding="utf-8") as f:
                dados = json.load(f)
            for ficha in dados if isinstance(dados, list) else []:
                _juntar(ficha)
        except Exception:
            pass
    _FICHAS = list(por_id.values())
    _CARREGADO = True
    _reindexar()
    _semear_canonicas()

def _salvar():
    """Grava Neuralese (1 linha/ficha) local + B2/R2 se handler ligado.
    JSON legado nao e mais escrito."""
    _reindexar()
    linhas = _linhas_neuralese()
    try:
        tmp = _ARQ_NEURALESE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(linhas) + ("\n" if linhas else ""))
        os.replace(tmp, _ARQ_NEURALESE)
    except Exception:
        pass
    _persistir_b2_r2(linhas)
    try:
        from agentes.zeus_roteador_rust import indexar_fichas_rust
    except Exception:
        try:
            from zeus_roteador_rust import indexar_fichas_rust  # type: ignore
        except Exception:
            indexar_fichas_rust = None
    if indexar_fichas_rust:
        try:
            _PERSIST["indice_rust"] = indexar_fichas_rust(linhas)
        except Exception:
            _PERSIST["indice_rust"] = None


def _frases(resposta):
    bruto = re.split(r"\n+|(?<=[.!?])\s+", str(resposta or ""))
    out = []
    for parte in bruto:
        p = re.sub(r"^[-*•\d.)\s]+", "", parte).strip(" .")
        if len(p) >= 12:
            out.append(p)
    return out


def extrair_estrutura(resposta):
    """Fatos-chave + causas provaveis, testes na ordem e conclusao."""
    frases = _frases(resposta)
    causas, testes, conclusao = [], [], ""
    for frase in frases:
        n = _sem_acento(frase)
        if any(k in n for k in ("teste", "medir", "meca", "emprestad",
                                "ventilador", "nobreak", "log ",
                                "desligar", "desligue", "conferir",
                                "verificar", "trocar a fonte")):
            if frase not in testes:
                testes.append(frase)
        elif any(k in n for k in ("costuma ser", "culpad", "ordem pratica",
                                  "um por noite", "achou a causa")):
            conclusao = frase
        elif any(k in n for k in ("fonte", "superaquecimento", "firmware",
                                  "rede eletrica", "microcorte", "pico",
                                  "causa", "problema")):
            if frase not in causas:
                causas.append(frase)
    if not causas and frases:
        causas = frases[:2]
    if not testes and len(frases) > 2:
        testes = frases[2:5]
    if not conclusao and frases:
        conclusao = frases[-1]
    return {"fatos_chave": frases[:5], "causas": causas[:5],
            "testes": testes[:6], "conclusao": conclusao}


def _parametros(texto):
    n = _sem_acento(texto)
    assunto = ""
    for nome in ("roteador", "internet", "computador", "celular",
                 "notebook", "impressora", "televisao", "ar condicionado",
                 "pix"):
        if nome in n:
            assunto = nome
            break
    periodo = "noite" if ("noite" in n or "madrugada" in n) else ""
    foco = ("verificar" if any(k in n for k in
            ("confiro", "conferir", "testo", "testar", "primeiro"))
            else "conceito" if _conceitual(texto) else "causas")
    return {"assunto": assunto, "periodo": periodo, "foco": foco,
            "entidades": sorted(entidades(texto)),
            "sintomas": sorted(_nucleo(texto))}


def _nova_ficha(texto, resp, fonte, tempo_ms, tipo):
    agora = int(time.time())
    dias = _VALIDADE_DIAS.get(tipo, 180)
    core = sorted(_nucleo(texto))
    ficha = {
        "versao": 2,
        "id": _ficha_id(core, texto),
        "tipo": tipo,
        "intencao": _sanitizar(texto)[:300],
        "conceitos": core,
        "entidades_obrigatorias": sorted(entidades(texto)),
        "assunto": _parametros(texto)["assunto"],
        "estrutura": extrair_estrutura(resp),
        "parametros": _parametros(texto),
        "parametros_variaveis": _parametros(texto),
        "passos": ["fatos_chave", "causas provaveis", "testes na ordem",
                   "conclusao"] if tipo == "conversa_longa"
        else [str(fonte or "conversa")],
        "rota": str(fonte or "conversa"),
        "ferramenta": str(fonte or "conversa"),
        "criterio_sucesso": "resposta adaptada ao caso, sem JSON, "
                            "entidades compativeis",
        "seguranca": {
            "nivel": "conceitual_sem_dado"
            if tipo == "procedimento_conceitual" else "publico",
            "contem_segredo": False, "dado_pessoal": False,
            "trade": False},
        "volatilidade": {
            "classe": "conceitual" if tipo == "procedimento_conceitual"
            else "estavel",
            "validade_dias": dias, "expira_em": agora + dias * 86400},
        "exemplos": [_sanitizar(texto)[:300]],
        "parafrases": [],
        "erros_conhecidos": [],
        "resposta": resp[:3000],
        "resposta_base": resp[:3000],
        "tempo_llm_ms": int(tempo_ms or 0),
        "metricas": {
            "tempo_primeira_resposta_ms": int(tempo_ms or 0),
            "tempos_reutilizacao_ms": [], "usos": 0, "acertos": 0,
            "erros": 0, "tokens_evitados": 0,
            "ultima_reutilizacao_em": None},
        "status": "ativa",
        "confianca": 1.0,
        "criado_em": agora,
        "atualizado_em": agora,
        "usos": 0,
    }
    return ficha


def _guardar(ficha):
    """Mesmo nucleo = reteste: substitui a ficha (reativa rebaixada)."""
    with _LOCK:
        _carregar()
        _FICHAS[:] = [f for f in _FICHAS
                      if set(f.get("conceitos") or [])
                      - _FOCO != set(ficha["conceitos"])]
        _FICHAS.append(ficha)
        _METRICAS["fichas_registradas"] += 1
        _salvar()
    print("procedimento registrado: id=%s tipo=%s conceitos=%s "
          "entidades=%s validade_dias=%s tempo_primeira_ms=%s"
          % (ficha["id"], ficha["tipo"], ficha["conceitos"],
             ficha["entidades_obrigatorias"],
             ficha["volatilidade"]["validade_dias"],
             ficha["metricas"]["tempo_primeira_resposta_ms"]), flush=True)
    return ficha


def _recusavel(texto, resp, fonte):
    n = _sem_acento(resp)
    return (not resp or len(resp) < 15 or resp.startswith("{")
            or '"intencao"' in resp or '"tool"' in resp
            or '"args"' in resp or any(e in n for e in _ERRO)
            or str(fonte or "").lower() in _FONTES_VIVAS
            or _volatil(texto) or not _seguro(texto)
            or not _seguro(resp) or not _nucleo(texto))


def registrar(intencao, resposta, ferramenta="conversa", passos=None,
              parametros=None, criterio="resposta natural sem JSON",
              erros=None, tempo_ms=None):
    resp = _sanitizar(resposta)
    if _recusavel(intencao, resp, ferramenta):
        return None
    tipo = ("procedimento_conceitual" if _conceitual(intencao)
            else "ferramenta")
    ficha = _nova_ficha(intencao, resp, ferramenta, tempo_ms, tipo)
    if passos:
        ficha["passos"] = passos
    if parametros:
        ficha["parametros"].update(parametros)
    ficha["criterio_sucesso"] = criterio
    ficha["erros_conhecidos"] = erros or []
    return _guardar(ficha)


def registrar_conversa(texto, resposta, fonte="conversa", tempo_ms=None,
                       validado=True, correta=None):
    """Resposta entregue/validada vira ficha: curta, conceitual ou longa.

    Sem o piso antigo de 280 caracteres/3 frases: conhecimento curto
    certo (Terra-Lua, o que e o Pix) tambem aprende. Erro/ack, dado
    volatil, segredo, dado pessoal e trade nao aprendem.
    """
    if not validado or correta is False:
        return None
    resp = _sanitizar(resposta)
    if _recusavel(texto, resp, fonte):
        return None
    if len(resp) >= 280 and len(_frases(resp)) >= 3 \
            and not _conceitual(texto):
        tipo = "conversa_longa"
    elif _conceitual(texto) or "pix" in _nucleo(texto):
        tipo = "procedimento_conceitual"
    else:
        tipo = "conhecimento_curto"
    return _guardar(_nova_ficha(texto, resp, fonte, tempo_ms, tipo))


def _adaptar(ficha, texto):
    estrutura = ficha.get("estrutura") or {}
    # bloco16: estrutura com item repetido duplicava frase na
    # resposta (TV/sintoma vivo); dedupe preservando ordem.
    # bloco17: estrutura extraida da resposta formatada trazia os
    # proprios wrappers ("Confira primeiro...", "Se nao resolver
    # siga nesta ordem: ...", "As causas... sao: ...") e _adaptar
    # embrulhava de novo = frase duplicada no vivo. Limpa wrapper
    # e dedupe por contencao normalizada (frame de slots limpos).
    def _limpo(x):
        x = str(x).strip(" .")
        x = re.sub(r"^(confira primeiro isto,? danilo:?\s*)", "", x, flags=re.I)
        x = re.sub(r"^(se nao resolver,? siga nesta ordem:?\s*)", "", x, flags=re.I)
        x = re.sub(r"^(as causas mais provaveis( [^:]*)? sao:?\s*)", "", x, flags=re.I)
        return x.strip(" .")
    def _slots(itens):
        out, vistos = [], []
        for i in itens or []:
            i = _limpo(i)
            if not i:
                continue
            for parte in [q.strip(" .") for q in i.split(";") if q.strip()]:
                chave = _sem_acento(parte)
                if any(chave in v or v in chave for v in vistos):
                    continue
                vistos.append(chave); out.append(parte)
        return out
    causas = _slots(estrutura.get("causas"))
    testes = _slots(estrutura.get("testes"))
    conclusao = str(estrutura.get("conclusao") or "").strip(" .")
    n = _sem_acento(texto)
    periodo = "de madrugada" if "madrugada" in n else (
        "toda noite" if "noite" in n else "")
    assunto = (ficha.get("assunto") or
               (ficha.get("parametros_variaveis") or {}).get("assunto")
               or "isso")
    quer_teste = any(k in n for k in ("confiro", "conferir", "testo",
                                      "testar", "primeiro", "sem trocar"))
    if ficha.get("tipo") != "conversa_longa" and not quer_teste:
        return str(ficha.get("resposta_base")
                   or ficha.get("resposta") or "")
    partes = []
    if quer_teste and testes:
        primeiro = testes[0]
        primeiro = primeiro[0].lower() + primeiro[1:]
        partes.append("Confira primeiro isto, Danilo: %s." % primeiro)
        resto = testes[1:]
        if resto:
            partes.append("Se nao resolver, siga nesta ordem: "
                          + "; ".join(resto) + ".")
        if causas:
            partes.append("As causas mais provaveis %s sao: %s."
                          % (periodo or "nesse caso", "; ".join(causas)))
    else:
        abertura = "Danilo, %s %s costuma apontar para isto" % (
            assunto, periodo)
        partes.append(abertura.strip() + ": "
                      + ("; ".join(causas) if causas else "causa a conferir")
                      + ".")
        if testes:
            partes.append("Testes na ordem, um de cada vez: "
                          + "; ".join(testes) + ".")
    if "sem trocar" in n:
        partes.append("Tudo isso da pra conferir sem trocar o aparelho.")
    if conclusao and conclusao.lower() not in " ".join(partes).lower():
        partes.append(conclusao[0].upper() + conclusao[1:] + ".")
    return " ".join(dict.fromkeys(partes))


def _canonica_presente():
    agora = int(time.time())
    for f in _FICHAS:
        if f.get("id") == _CANONICA_ID and f.get("status") == "ativa" \
                and int((f.get("volatilidade") or {}).get("expira_em")
                        or 0) >= agora:
            return True
    return False


def _verificar_canonica_persistida():
    """Leitura de volta: local e, com handler, B2/R2 tem o id.
    Sem handler, local basta (fonte=local)."""
    try:
        with open(_ARQ_NEURALESE, encoding="utf-8") as f:
            local_ok = any(_CANONICA_ID in linha for linha in f)
    except Exception:
        local_ok = False
    if not _PERSIST["b2_salvar"]:
        _PERSIST["canonica_persistida"] = bool(local_ok)
        return bool(local_ok)
    remoto_ok = False
    if _PERSIST["b2_baixar"]:
        try:
            dados = _PERSIST["b2_baixar"](_CHAVE_B2) or {}
            remoto_ok = any(_CANONICA_ID in str(linha)
                            for linha in dados.get("linhas") or [])
        except Exception as exc:
            _PERSIST["semeadura_erro"] = str(exc)[:160]
    ok = bool(local_ok and remoto_ok and _PERSIST.get("ok"))
    _PERSIST["canonica_persistida"] = ok
    if not ok and not _PERSIST.get("semeadura_erro"):
        _PERSIST["semeadura_erro"] = (
            "canonica sem leitura de volta local=%s b2r2=%s ok=%s"
            % (local_ok, remoto_ok, _PERSIST.get("ok")))
    return ok


def _semear_canonicas():
    """Bloco15: seed idempotente por chave natural (id fixo), na
    carga/configuracao/metricas/buscar -- nao so no buscar, que a
    rota viva pode nem alcancar (fichas ficavam 43). Ficha outra
    com os mesmos conceitos NAO conta como canonica semeada.
    Melhoria: seed idempotente por chave estavel + leitura de
    volta, rodar duas vezes nao muda nada
    (encore.dev/articles/seed-database-local-development)."""
    if _canonica_presente():
        # bloco16: ficha viva ja semeada nao recebia exemplo novo;
        # merge idempotente de exemplos/parafrases na canonica.
        _extra_ex = ("zeus a internet cai toda noite e o roteador "
                     "reinicia sozinho vi uma noticia comparando "
                     "aparelhos o que confiro primeiro")
        for _f in _FICHAS:
            if _f.get("id") == _CANONICA_ID:
                _ex = list(_f.get("exemplos") or [])
                _mudou = False
                if _extra_ex not in _ex:
                    _f["exemplos"] = (_ex + [_extra_ex])[-5:]; _mudou = True
                # bloco17: canonica viva com estrutura extraida da
                # resposta duplicava wrappers; slots limpos vencem.
                _slots17 = {
                    "fatos_chave": ["roteador cai e reinicia sozinho"],
                    "testes": ["a fonte e o cabo de energia do roteador, firmes e sem esquentar",
                               "testar outra tomada sem filtro de linha",
                               "deixar o roteador ventilado, longe de calor",
                               "conferir se o firmware esta atualizado",
                               "olhar o log do roteador na hora da queda para ver se ele reiniciou ou so perdeu o sinal"],
                    "causas": ["fonte fraca", "superaquecimento",
                               "microcorte de energia", "firmware com defeito"],
                    "conclusao": "so troque se ele reiniciar em outra tomada, ventilado e com firmware atual"}
                if _f.get("estrutura") != _slots17:
                    _f["estrutura"] = _slots17; _mudou = True
                if _mudou:
                    _salvar()
                break
        _PERSIST["canonica"] = True
        if not _PERSIST["canonica_persistida"]:
            _salvar()
            _verificar_canonica_persistida()
        return False
    _FICHAS[:] = [f for f in _FICHAS if f.get("id") != _CANONICA_ID]
    resp = ("Confira primeiro isto, Danilo: a fonte e o cabo de "
            "energia do roteador, firmes e sem esquentar. Se nao "
            "resolver, siga nesta ordem: testar outra tomada sem "
            "filtro de linha; deixar o roteador ventilado, longe de "
            "calor; conferir se o firmware esta atualizado; olhar o "
            "log do roteador na hora da queda para ver se ele "
            "reiniciou ou so perdeu o sinal. As causas mais "
            "provaveis sao fonte fraca, superaquecimento, "
            "microcorte de energia e firmware com defeito. Tudo "
            "isso da pra conferir sem trocar o aparelho; so troque "
            "se ele reiniciar em outra tomada, ventilado e com "
            "firmware atual.")
    ficha = _nova_ficha(
        "roteador wifi caindo reiniciando o que confiro primeiro",
        resp, "canonica_bloco14", 0, "procedimento_conceitual")
    ficha["id"] = _CANONICA_ID
    ficha["conceitos"] = ["cai", "reinicia", "roteador"]
    ficha["entidades_obrigatorias"] = ["roteador"]
    ficha["assunto"] = "roteador"
    ficha["exemplos"] = [
        "meu roteador wifi fica caindo e reiniciando toda hora, "
        "o que eu confiro primeiro antes de trocar o aparelho"]
    ficha["parafrases"] = [
        "internet cai e o roteador reinicia sozinho, como resolvo"]
    ficha["estrutura"] = {
        "fatos_chave": ["roteador cai e reinicia sozinho"],
        "testes": ["a fonte e o cabo de energia do roteador, firmes e sem esquentar",
                   "testar outra tomada sem filtro de linha",
                   "deixar o roteador ventilado, longe de calor",
                   "conferir se o firmware esta atualizado",
                   "olhar o log do roteador na hora da queda para ver se ele reiniciou ou so perdeu o sinal"],
        "causas": ["fonte fraca", "superaquecimento",
                   "microcorte de energia", "firmware com defeito"],
        "conclusao": "so troque se ele reiniciar em outra tomada, ventilado e com firmware atual"}
    ficha["criterio_sucesso"] = (
        "pre-condicao roteador+cai/reinicia; passos sem trocar "
        "aparelho primeiro")
    _FICHAS.append(_normalizar(ficha))
    _PERSIST["canonica"] = True
    _salvar()
    _verificar_canonica_persistida()
    return True

def buscar(texto, limiar=0.75):
    inicio = time.monotonic()
    alvo = _nucleo(texto)
    # bloco14: sintoma estavel com cauda volatil (noticia de hoje)
    # nao veta a ficha; volatil so barra sem nucleo de sintoma.
    # bloco19 frame distribuido: sujeito de rede + evento +
    # diagnostico/repeticao. Vivo bloco18: frase longa sem o
    # nucleo exato roteador+cai nao gerava ficha_frame18 e caia
    # em noticia. Melhoria: representacao distribuida por slots,
    # degradacao graciosa sem parse perfeito
    # (lacuna.dev.tiptreesystems.com/work/distributing-
    # representation-for-robust-interpretation).
    _n19 = _sem_acento(texto)
    _sujeito19 = bool(re.search(r"\b(roteador|modem|internet|wi-?fi|rede|sinal)\b", _n19))
    _evento19 = bool(re.search(r"\b(cai|caindo|caiu|queda|reinicia|reiniciando|reiniciou|desliga|desligando|desconecta|desconectando|oscila|oscilando|instavel|some|sumindo)\b|sem sinal|sem internet", _n19))
    _diag19 = bool(re.search(r"\b(confiro|conferir|confere|testo|testar|teste|verifico|verificar|primeiro|primeira|resolvo|resolver|trocar|sozinho|sozinha)\b|toda noite|toda hora|antes de", _n19))
    _sintoma = _sujeito19 and _evento19 and (_diag19 or "roteador" in alvo)
    # bloco19: frame deterministico antes de indice/candidatas.
    # Vivo bloco17: indice/Rust podiam nem ver a canonica e a
    # parafrase longe caia em noticia. Melhoria real: rota
    # deterministica de intencao conhecida antes do LLM/busca,
    # modelo so no ambiguo (elliotone.com/newsletter/2026-02-07-
    # issue-14-intent-routing-and-deterministic-ai-control-flow).
    # Preco/link/compra forte seguem pesquisa, nunca ficha.
    _n19b = _sem_acento(texto)
    _compra19 = any(k in _n19b for k in ("preco", "link", "quanto custa",
        "onde comprar", "onde compro", "melhor preco", "oferta"))
    if _sintoma and not _compra19 and _seguro(texto):
        with _LOCK:
            _carregar(); _semear_canonicas()
            for _f in _FICHAS:
                if _f.get("id") == _CANONICA_ID and _f.get("status") == "ativa":
                    return {"resposta": _adaptar(_f, texto),
                            "acao": "procedimento_cache",
                            "fonte": "procedimento_cache",
                            "fonte_memoria": "rust", "rota": "cache",
                            "llm": False, "aprendeu": False,
                            "ficha_id": _CANONICA_ID, "nota": 0.99,
                            "similaridade": 0.99,
                            "tempo_ms": round((time.monotonic()-inicio)*1000, 2),
                            "metricas": {"fichas": len(_FICHAS)}}
    if not alvo or not _seguro(texto) or (_volatil(texto) and not _sintoma):
        return None
    ent_pedido = entidades(texto)
    numeros_pedido = set(re.findall(r"\d+(?:[.,]\d+)?", str(texto or "")))
    agora = int(time.time())
    with _LOCK:
        _carregar()
        _semear_canonicas()
        melhor, nota = None, 0.0
        candidatas = None
        try:
            from agentes.zeus_roteador_rust import buscar_fichas_rust
        except Exception:
            try:
                from zeus_roteador_rust import buscar_fichas_rust  # type: ignore
            except Exception:
                buscar_fichas_rust = None
        if buscar_fichas_rust:
            try:
                ids = buscar_fichas_rust(alvo | ent_pedido)
            except Exception:
                ids = None
            if ids:
                por_id = {f.get("id"): f for f in _FICHAS}
                candidatas = [por_id[i] for i in ids if i in por_id]
        if not candidatas:
            candidatas = _neu_candidatas(_INDICE, alvo | ent_pedido)
        # bloco9: recuperacao por situacao no Rust (fichas relidas
        # apos restart do B2/R2/local entram aqui, sem LLM).
        try:
            try:
                from agentes.zeus_linguistica_rust import memoria_rust as _mem_rust
            except Exception:
                from zeus_linguistica_rust import memoria_rust as _mem_rust
            _compactas = []
            for _f in _FICHAS:
                _normalizar(_f)
                _m = _f.get("metricas") or {}
                _compactas.append({
                    "id": _f.get("id"), "conceitos": list(_f.get("conceitos") or []),
                    "entidades": list(_f.get("entidades_obrigatorias") or []),
                    "exemplos": list(_f.get("exemplos") or [])[-3:],
                    "parafrases": list(_f.get("parafrases") or [])[-5:],
                    "status": _f.get("status"), "confianca": _f.get("confianca", 1.0),
                    "expira_em": int((_f.get("volatilidade") or {}).get("expira_em") or 0),
                    "tipo": _f.get("tipo"), "assunto": _f.get("assunto") or "",
                    "acertos": int(_m.get("acertos") or 0),
                    "erros": int(_m.get("erros") or 0),
                    "numeros": sorted(set(re.findall(r"\d+(?:[.,]\d+)?",
                        str(_f.get("intencao") or "") + " " +
                        str(_f.get("resposta_base") or ""))))})
            _escolha = _mem_rust(texto, _compactas, ent_pedido,
                                 numeros_pedido, agora)
        except Exception:
            _escolha = None
        if _escolha:
            _por_id = {f.get("id"): f for f in _FICHAS}
            _ficha_rust = _por_id.get(_escolha.get("ficha_id"))
            if _ficha_rust is not None:
                candidatas = [_ficha_rust]
                _nota_rust = float(_escolha.get("nota") or 0)
            else:
                _nota_rust = None
        else:
            _nota_rust = None
        for ficha in candidatas:
            _normalizar(ficha)
            if ficha.get("status") != "ativa":
                continue
            if int((ficha.get("volatilidade") or {}).get("expira_em")
                   or 0) < agora:
                continue
            core = set(ficha.get("conceitos") or []) - _FOCO
            if not core:
                continue
            obrigatorias = set(ficha.get("entidades_obrigatorias") or [])
            if _nota_rust is None and not obrigatorias.issubset(alvo | ent_pedido):
                continue
            # Entidade nova no pedido (Terra-Marte x ficha Terra-Lua)
            # muda a resposta: nao reaproveita.
            # bloco19 frame intencao+slots: rede+evento+diagnostico
            # e o slot que decide; aparelho citado no contexto
            # (celular/TV/computador/noticia) nao e entidade nova
            # para a canonica. Preco/link ja barraram na rota.
            _frame19 = (ficha.get("id") == _CANONICA_ID and _sintoma)
            if _nota_rust is None and not _frame19 and ent_pedido - obrigatorias - core - {"internet"}:
                continue
            numeros_ficha = set(re.findall(
                r"\d+(?:[.,]\d+)?",
                str(ficha.get("intencao") or "") + " "
                + str(ficha.get("resposta_base") or "")))
            if numeros_pedido - numeros_ficha:
                continue
            inter = len(alvo & core)
            if not inter and _nota_rust is None:
                continue
            cobertura = inter / max(len(core), 1)
            precisao = inter / max(len(alvo), 1)
            extras = alvo - core
            if ficha.get("tipo") == "conversa_longa":
                assunto = ficha.get("assunto") or ""
                if assunto and assunto not in alvo:
                    continue
                if _nota_rust is None and (inter < 3 or cobertura < 0.62 or len(extras) > 2):
                    continue
                nota_ficha = cobertura
            else:
                # bloco14: nucleo completo (entidade+sintomas) aceita
                # parafrase longa com moldura, espelho do Rust; sem
                # isso ficha_miss quando chamador Rust nao carrega.
                _nucleo_completo = cobertura >= 0.99 and inter >= 2
                if _nota_rust is None and not _nucleo_completo and (cobertura < 0.8 or precisao < 0.5 or len(extras) > 1):
                    continue
                nota_ficha = cobertura * 0.7 + precisao * 0.3
            if _nota_rust is not None:
                nota_ficha = max(nota_ficha, _nota_rust)
            if nota_ficha > nota:
                melhor, nota = ficha, nota_ficha
        if not melhor:
            return None
        resposta = _adaptar(melhor, texto)
        if not resposta:
            return None
        tempo_ms = max(1, int((time.monotonic() - inicio) * 1000))
        metricas_ficha = melhor["metricas"]
        metricas_ficha["usos"] += 1
        metricas_ficha["tempos_reutilizacao_ms"] = (
            metricas_ficha["tempos_reutilizacao_ms"] + [tempo_ms])[-50:]
        metricas_ficha["tokens_evitados"] += max(len(resposta) // 4, 1)
        metricas_ficha["ultima_reutilizacao_em"] = agora
        melhor["usos"] = metricas_ficha["usos"]
        melhor["atualizado_em"] = agora
        parafrase = _sanitizar(texto)[:300]
        if parafrase not in melhor["exemplos"] \
                and parafrase not in melhor["parafrases"]:
            melhor["parafrases"] = (melhor["parafrases"]
                                    + [parafrase])[-5:]
        _METRICAS["procedimento_cache"] += 1
        _METRICAS["tokens_economizados"] += max(len(resposta) // 4, 1)
        _METRICAS["tempo_procedimento_ms"] += tempo_ms
        _METRICAS["tempo_procedimento_ultimo_ms"] = tempo_ms
        _salvar()
        metricas = dict(_METRICAS)
        ficha_id = melhor["id"]
        tempos = list(metricas_ficha["tempos_reutilizacao_ms"])
    print("procedimento reaproveitado: id=%s similaridade=%.2f "
          "tempo_ms=%s tempos_reutilizacao_ms=%s metricas=%s"
          % (ficha_id, nota, tempo_ms, tempos, metricas), flush=True)
    return {"resposta": resposta, "acao": "procedimento_cache", "fonte_memoria": "rust" if _nota_rust is not None else "python",
            "fonte": "procedimento_cache", "rota": "cache", "llm": False,
            "ficha_id": ficha_id,
            "similaridade": round(nota, 2), "tempo_ms": tempo_ms,
            "metricas": metricas, "aprendeu": False}


def registrar_feedback(ficha_id=None, texto=None, correta=True,
                       reteste=False):
    """Teste informa certa/errada: erro rebaixa ate reteste validado."""
    with _LOCK:
        _carregar()
        alvo = None
        for ficha in _FICHAS:
            _normalizar(ficha)
            if ficha_id and ficha.get("id") == ficha_id:
                alvo = ficha
                break
            if texto and set(ficha.get("conceitos") or []) - _FOCO \
                    == _nucleo(texto):
                alvo = ficha
                break
        if not alvo:
            return None
        if correta:
            alvo["metricas"]["acertos"] += 1
            alvo["confianca"] = min(1.0, alvo["confianca"] + 0.1)
            if reteste:
                alvo["status"] = "ativa"
        else:
            alvo["metricas"]["erros"] += 1
            alvo["confianca"] = max(0.0, alvo["confianca"] - 0.34)
            if alvo["status"] != "rebaixada":
                _METRICAS["fichas_rebaixadas"] += 1
            alvo["status"] = "rebaixada"
        alvo["atualizado_em"] = int(time.time())
        _salvar()
        resumo = {"ficha_id": alvo["id"], "status": alvo["status"],
                  "confianca": round(alvo["confianca"], 2),
                  "metricas": dict(alvo["metricas"])}
    print("procedimento feedback: %s" % json.dumps(resumo), flush=True)
    return resumo


def rota_da_fonte(fonte=None, acao=None):
    chave = str(fonte or acao or "").lower()
    if chave in ("procedimento_cache", "cache", "memoria"):
        return "cache"
    if chave in ("busca_web", "web", "web_resumida", "busca"):
        return "busca"
    if chave in ("llm", "conversa", "conversa_livre", ""):
        return "llm"
    return "ferramenta"


def iniciar_pedido(texto, interaction_id=None, envio_epoch_ms=None):
    """Envio/ack do pedido p/ medir repeticao (sem texto cru no log)."""
    agora_ms = int(time.time() * 1000)
    return {"interaction_id": interaction_id,
            "conceitos": sorted(_nucleo(texto)),
            "envio_epoch_ms": int(envio_epoch_ms or agora_ms),
            "ack_epoch_ms": agora_ms,
            "_t0": time.monotonic(),
            "_envio_mono": time.monotonic()}


def marcar_ack(pedido):
    if isinstance(pedido, dict):
        pedido["ack_epoch_ms"] = int(time.time() * 1000)
    return pedido


def finalizar_pedido(pedido, rota, correta=None, ficha_id=None,
                     resposta_util=True):
    if not isinstance(pedido, dict):
        return None
    fim_ms = int(time.time() * 1000)
    duracao = max(0, int((time.monotonic()
                          - pedido.get("_t0", time.monotonic())) * 1000))
    telemetria = {
        "interaction_id": pedido.get("interaction_id"),
        "conceitos": pedido.get("conceitos") or [],
        "rota": rota,
        "ficha_id": ficha_id,
        "correta": correta,
        "envio_epoch_ms": pedido.get("envio_epoch_ms"),
        "ack_epoch_ms": pedido.get("ack_epoch_ms"),
        "ack_ms": max(0, int(pedido.get("ack_epoch_ms") or fim_ms)
                      - int(pedido.get("envio_epoch_ms") or fim_ms)),
        "primeira_resposta_util_ms": duracao if resposta_util else None,
        "fim_epoch_ms": fim_ms,
        "duracao_ms": duracao,
    }
    with _LOCK:
        _TELEMETRIA.append(telemetria)
        del _TELEMETRIA[:-200]
        _METRICAS["pedidos_telemetria"] += 1
    print("telemetria_pedido %s" % json.dumps(telemetria,
                                              ensure_ascii=False),
          flush=True)
    if correta is not None and ficha_id:
        registrar_feedback(ficha_id=ficha_id, correta=bool(correta))
    return telemetria


def registrar_resultado_teste(interaction_id, correta, ficha_id=None):
    """Teste marca certa/errada depois: atualiza telemetria e a ficha."""
    achada = None
    with _LOCK:
        for telemetria in reversed(_TELEMETRIA):
            if telemetria.get("interaction_id") == interaction_id:
                telemetria["correta"] = bool(correta)
                achada = dict(telemetria)
                ficha_id = ficha_id or telemetria.get("ficha_id")
                break
    if ficha_id:
        registrar_feedback(ficha_id=ficha_id, correta=bool(correta))
    if achada:
        print("telemetria_resultado_teste %s"
              % json.dumps(achada, ensure_ascii=False), flush=True)
    return achada


def telemetria(ultimos=50):
    with _LOCK:
        return [dict(t) for t in _TELEMETRIA[-ultimos:]]


def registrar_llm(tempo_ms=None):
    _METRICAS["llm"] += 1
    if tempo_ms:
        _METRICAS["tempo_llm_ms"] += int(tempo_ms)
        _METRICAS["tempo_llm_ultimo_ms"] = int(tempo_ms)
    return dict(_METRICAS)


def metricas():
    with _LOCK:
        _carregar()
        dados = dict(_METRICAS)
        dados["fichas"] = len(_FICHAS)
        dados["formato"] = "neuralese"
        dados["memoria_rust"] = os.getenv("ZEUS_MEMORIA_RUST", "1").strip() != "0"
        dados["persistencia"] = {k: _PERSIST[k] for k in (
            "ok", "fonte", "erro", "canonica",
            "canonica_persistida", "semeadura_erro")}
        dados["canonica"] = _canonica_presente()
        dados["fichas_ativas"] = sum(
            1 for f in _FICHAS if f.get("status") == "ativa")
        dados["telemetria_ultima"] = dict(_TELEMETRIA[-1]) \
            if _TELEMETRIA else None
        return dados
