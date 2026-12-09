# -*- coding: utf-8 -*-
"""zeus_cerebro_skills -- registro de skills nativas (skill-first).

Modulo puro (so stdlib, sem rede, sem importar app/bot/repo). Segue
o molde de ``zeus_fontes.py`` (base d6ee750): injecao de ``b2_get`` /
``b2_put``, nunca o valor, so o caminho/rota -- e o molde de
``agentes/zeus_licoes.py`` (campos de causalidade essencial).

Ideia (spec §2): aprendeu uma vez, executa direto.

- HIT: o pedido casa com uma skill do registro -> executa DIRETO,
  sem nenhuma chamada de LLM e sem reaprender.
- MISS: busca na web, acha a ferramenta/recurso, executa (gera ou
  busca a imagem/video e devolve a midia) e SALVA o fluxo como skill
  nativa. LLM so entra quando falta logica/raciocinio genuinamente
  novo -- nunca como default.
- O registro guarda so regras, rotas e causalidade essencial:
  ``contexto, decisao, resultado, licao`` (+ ``gatilhos, rota,
  usos, acertos, ultimo_uso``).

Persistencia (REGRA B2, §5.2 do GAP-ANALYSIS):
- Chave: ``memoria/cerebro_skills.json`` (a entrar no allowlist de
  ``agentes/zeus_b2_regra.py``; ver INTEGRAÇÃO-PATCH.md, hunk B2).
- Teto: 100 skills, 256 KB, cada skill <= 4 KB. Poda por menor
  ``usos`` + ``ultimo_uso`` mais antigo. TTL de leitura 300 s
  (900 s degradado) com cache em processo -- o registro e lido no
  maximo 1x por turno de conversa, nunca por ciclo do loop.
- Escritas sao PUT (Classe A) e so acontecem quando o conteudo
  mudou. O total do orcamento diario ja esta no cap (2.500/dia):
  as leituras correm dentro das fatias existentes (bot 800 / app
  300). Nenhuma fatia nova e criada.

Executores
----------
O modulo NAO importa geradores de midia nem clientes web: quem
integra injeta ``executores`` -- dict ``rota -> callable``. Cada
executor recebe ``(pedido, skill)`` e devolve::

    {"ok": bool, "midia": bytes|None, "mime": str,
     "texto": str, "fonte": str, "erro": str|None}

As rotas de midia que ja existem no app (base d6ee750) e que o
registro semeia (ver ``SEMENTES``)::

    midia:imagem -> app.make_image (FLUX/SDXL/Gemini/Pollinations)
    midia:video  -> app.make_video (Wan texto->video / foto->video)

No bot nao ha geracao de midia (zero ocorrencias de imagem/video
em bot_telegram_loop.py) nem ``sendPhoto``: o patch de integracao
fornece executores de bot (Pollinations sem chave + HF com chave
de env) e o envio da midia. O registro e o mesmo nos dois lados.
"""

import json
import re
import time

__all__ = [
    "CHAVE_SKILLS",
    "MAX_SKILLS",
    "MAX_BYTES_REGISTRO",
    "MAX_BYTES_SKILL",
    "TTL_SKILLS_SEG",
    "SEMENTES",
    "sementes_iniciais",
    "normalizar",
    "validar_skill",
    "casar_gatilhos",
    "detectar_tipo_midia",
    "carregar_skills",
    "salvar_skills",
    "consultar_skill",
    "aprender_skill",
    "registrar_uso",
    "instalar_sementes",
    "resolver_pedido",
    "RegistroSkills",
]

CHAVE_SKILLS = "memoria/cerebro_skills.json"
MAX_SKILLS = 100
MAX_BYTES_REGISTRO = 256 * 1024
MAX_BYTES_SKILL = 4 * 1024
TTL_SKILLS_SEG = 300

# Campos obrigatorios do registro (causalidade essencial, spec §2).
_CAMPOS_OBRIGATORIOS = (
    "nome", "gatilhos", "rota", "contexto", "decisao", "resultado", "licao",
)

# ---------------------------------------------------------------------------
# Sementes: os fluxos de midia que ja existem no app (base d6ee750)
# ---------------------------------------------------------------------------
# app.py:3864 _img_hf (FLUX.1-schnell / SDXL), :3913 _img_gemini,
# :3917 _img_pollinations, :4040 make_image (cascata), :4110 make_video
# (Wan-AI/Wan2.1-T2V-1.3B e Wan2.2-I2V-A14B). A semente guarda a ROTA
# e os provedores em ordem de tentativa; o executor injetado pela
# integracao executa a cascata no host (app ou bot).

SEMENTES = [
    {
        "nome": "gerar_imagem",
        "gatilhos": ["gerar imagem", "criar imagem", "gera uma imagem",
                     "cria uma imagem", "desenha", "desenhar",
                     "imagem de", "gera imagem", "faz uma imagem"],
        "rota": "midia:imagem",
        "contexto": "Criador pede uma imagem por texto (prompt livre).",
        "decisao": "Executar a cascata de geracao do app (FLUX, SDXL, "
                   "Gemini, Pollinations) e devolver o arquivo da imagem.",
        "resultado": "Imagem gerada e devolvida como midia (bytes).",
        "licao": "Cascata com fallback: se um provedor falha, tentar o "
                 "proximo sem chamar LLM.",
        "parametros": {"provedores": ["flux", "sdxl", "gemini",
                                      "pollinations"]},
    },
    {
        "nome": "gerar_video",
        "gatilhos": ["gerar video", "criar video", "gera um video",
                     "cria um video", "video de", "faz um video",
                     "animar", "anima essa imagem"],
        "rota": "midia:video",
        "contexto": "Criador pede um video por texto (ou a partir de imagem).",
        "decisao": "Executar Wan (texto->video; foto->video quando houver "
                   "imagem de entrada) e devolver o arquivo do video.",
        "resultado": "Video gerado e devolvido como midia (bytes).",
        "licao": "Video exige HUGGINGFACE_API_KEY; sem ela, avisar e "
                 "oferecer imagem em vez de inventar.",
        "parametros": {"provedores": ["wan"]},
    },
]


def sementes_iniciais():
    """Copia profunda das sementes (para semear um registro vazio)."""
    return json.loads(json.dumps(SEMENTES))


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def normalizar(texto):
    """Minusculas, sem acento, espacos colapsados. Nunca levanta."""
    import re
    import unicodedata
    try:
        txt = str(texto or "")
    except Exception:
        return ""
    txt = unicodedata.normalize("NFD", txt)
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.lower()
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _agora_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S-03:00", time.localtime())


def validar_skill(skill):
    """Valida um registro de skill. Devolve (ok, erro).

    Exige os campos de causalidade essencial, ``gatilhos`` nao vazio
    e tamanho <= 4 KB em JSON. Recusa dado sensivel obvio no texto
    (chave/token/senha) -- o registro guarda rotas, nunca segredos.
    """
    if not isinstance(skill, dict):
        return False, "skill nao e um dict"
    for campo in _CAMPOS_OBRIGATORIOS:
        valor = skill.get(campo)
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            return False, "campo obrigatorio vazio: %s" % campo
    gatilhos = skill.get("gatilhos")
    if not isinstance(gatilhos, list) or not gatilhos:
        return False, "gatilhos precisa ser lista nao vazia"
    if not isinstance(skill.get("rota"), str) or not skill["rota"].strip():
        return False, "rota vazia"
    try:
        bruto = json.dumps(skill, ensure_ascii=False).encode("utf-8")
    except Exception as exc:
        return False, "skill nao serializavel: %s" % exc
    if len(bruto) > MAX_BYTES_SKILL:
        return False, "skill acima de 4 KB (%d bytes)" % len(bruto)
    texto_junto = " ".join(str(skill.get(c) or "") for c in _CAMPOS_OBRIGATORIOS)
    for proibido in ("sk-", "api_key", "api-key", "secret", "senha",
                     "password", "token="):
        if proibido in texto_junto.lower():
            return False, "skill contem dado sensivel (%s)" % proibido
    return True, ""


def casar_gatilhos(pedido, skill):
    """True se algum gatilho da skill casa com o pedido (normalizado)."""
    norm = normalizar(pedido)
    if not norm:
        return False
    for gatilho in (skill or {}).get("gatilhos") or []:
        g = normalizar(gatilho)
        if g and g in norm:
            return True
    return False


# B8: gatilhos de midia como regex com FRONTEIRA DE PALAVRA (mesmo fix
# do B1, `\btor\b`). A versao anterior usava substring (`s in norm`) e
# sequestrava perguntas comuns: "foto" casava "fotossintese",
# "fotografia", "fotografo"; "figura" casava "configuracao". Como
# `normalizar` tira acentos, os padroes sao sem acento ("video" cobre
# "vídeo", "animacao" cobre "animação"). Plural/inflexao so nas formas
# listadas: "foto"/"fotos", "imagem"/"imagens", "video"/"videos",
# "anima"/"animar"/"animacao"/"animacoes"/"animado(a)(s)".
_RE_IMAGEM = tuple(re.compile(p) for p in (
    r"\bimage(?:m|ns)\b",       # imagem, imagens (nao "imaginacao")
    r"\bfotos?\b",              # foto, fotos (nao "fotossintese")
    r"\bdesenh\w*\b",           # desenho, desenhos, desenhar
    r"\bilustra\w*\b",          # ilustracao, ilustrar
    r"\bthumbnails?\b",
    r"\bcapa(s)?\b",            # capa, capas (nao "capacidade")
    r"\bavatar(?:es|s)?\b",     # avatar, avatares, avatars
    r"\bfigura(s)?\b",          # figura, figuras (nao "configuracao")
))
_RE_VIDEO = tuple(re.compile(p) for p in (
    r"\bvideo(s)?\b",           # video, videos (nao "videogame")
    # "anima" sozinho e o imperativo ("anima esse desenho"); as
    # inflexoes cobrem animar/animacao/animado. "animais"/"animal"
    # NAO casam. "me anima" (sentido "me alegra") ainda casa — aresta
    # de sentido, nao de substring, igual ao comportamento original.
    r"\banima(?:r|cao|coes|do|da|dos|das)?\b",
    r"\bclipe(s)?\b",
    r"\bgif(s)?\b",             # gif, gifs (nao "gift")
))


def detectar_tipo_midia(pedido):
    """'imagem' | 'video' | None, pelo pedido (normalizado).

    Video primeiro (ordem original). Cada gatilho exige fronteira de
    palavra (B8): substring dentro de palavra maior nao casa.
    """
    norm = normalizar(pedido)
    if any(rx.search(norm) for rx in _RE_VIDEO):
        return "video"
    if any(rx.search(norm) for rx in _RE_IMAGEM):
        return "imagem"
    return None


# ---------------------------------------------------------------------------
# Persistencia (molde zeus_fontes.py: b2_get/b2_put injetados)
# ---------------------------------------------------------------------------

def _decodificar(raw):
    """bytes/str/dict -> dict de registro ou estrutura vazia."""
    if raw is None:
        return {"versao": 1, "skills": []}
    if isinstance(raw, dict):
        dados = raw
    else:
        try:
            if isinstance(raw, (bytes, bytearray)):
                raw = bytes(raw).decode("utf-8", "replace")
            dados = json.loads(raw)
        except Exception:
            return {"versao": 1, "skills": []}
    if not isinstance(dados, dict) or not isinstance(dados.get("skills"), list):
        return {"versao": 1, "skills": []}
    return dados


def carregar_skills(b2_get, cache=None, ttl_seg=TTL_SKILLS_SEG, agora=None,
                    forcar=False):
    """Carrega o registro (cache em processo com TTL).

    ``cache`` e um dict mutavel do chamador (``{"dados", "ts"}``) ou
    None (sem cache). ``b2_get(chave)`` devolve bytes/str/dict ou
    None. Falha de leitura -> registro vazio (fail-open de leitura,
    como fontes.json: sem registro, o despacho cai no MISS).
    """
    agora = agora if agora is not None else time.time()
    if cache is not None and not forcar:
        dados = cache.get("dados")
        ts = cache.get("ts", 0) or 0
        if dados is not None and (agora - ts) < ttl_seg:
            return dados
    dados = {"versao": 1, "skills": []}
    if callable(b2_get):
        try:
            dados = _decodificar(b2_get(CHAVE_SKILLS))
        except Exception:
            dados = {"versao": 1, "skills": []}
    if cache is not None:
        cache["dados"] = dados
        cache["ts"] = agora
    return dados


def _podar(dados):
    """Aplica o teto de 100 skills: menor uso + ultimo_uso mais antigo."""
    skills = list(dados.get("skills") or [])
    if len(skills) <= MAX_SKILLS:
        return dados
    def _chave(s):
        return (int(s.get("usos") or 0),
                str(s.get("ultimo_uso") or ""))
    skills.sort(key=_chave)
    dados["skills"] = skills[len(skills) - MAX_SKILLS:]
    return dados


def salvar_skills(b2_put, dados, cache=None, agora=None):
    """Persiste o registro (poda + teto de 256 KB). Devolve (ok, erro)."""
    if not callable(b2_put):
        return False, "b2_put nao injetado"
    dados = _podar(dados)
    try:
        bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    except Exception as exc:
        return False, "nao serializavel: %s" % exc
    if len(bruto) > MAX_BYTES_REGISTRO:
        # Corta a cauda (skills mais frias) ate caber no teto.
        skills = list(dados.get("skills") or [])
        while skills and len(bruto) > MAX_BYTES_REGISTRO:
            skills.pop(0)
            dados["skills"] = skills
            bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        if len(bruto) > MAX_BYTES_REGISTRO:
            return False, "registro acima de 256 KB mesmo podado"
    try:
        b2_put(CHAVE_SKILLS, bruto)
    except Exception as exc:
        return False, "b2_put falhou: %s" % exc
    if cache is not None:
        cache["dados"] = dados
        cache["ts"] = agora if agora is not None else time.time()
    return True, ""


# ---------------------------------------------------------------------------
# Consulta / aprendizado / uso
# ---------------------------------------------------------------------------

def consultar_skill(pedido, b2_get, cache=None, ttl_seg=TTL_SKILLS_SEG,
                    agora=None):
    """Devolve a skill que casa com o pedido, ou None (MISS)."""
    dados = carregar_skills(b2_get, cache=cache, ttl_seg=ttl_seg, agora=agora)
    for skill in dados.get("skills") or []:
        if casar_gatilhos(pedido, skill):
            return skill
    return None


def aprender_skill(b2_get, b2_put, skill, cache=None, agora=None):
    """Salva (ou atualiza) uma skill no registro. Devolve (ok, erro).

    Dedup por ``nome`` (normalizado): reaprender atualiza a rota e
    os campos de causalidade, sem duplicar e sem zerar ``usos``.
    """
    ok, erro = validar_skill(skill)
    if not ok:
        return False, erro
    dados = carregar_skills(b2_get, cache=cache, forcar=True)
    nome_norm = normalizar(skill.get("nome"))
    agora_iso = _agora_iso()
    existente = None
    for s in dados.get("skills") or []:
        if normalizar(s.get("nome")) == nome_norm:
            existente = s
            break
    if existente is not None:
        for campo in ("gatilhos", "rota", "contexto", "decisao",
                      "resultado", "licao", "parametros"):
            if skill.get(campo) is not None:
                existente[campo] = skill[campo]
        existente.setdefault("usos", 0)
        existente.setdefault("acertos", 0)
    else:
        novo = dict(skill)
        novo.setdefault("usos", 0)
        novo.setdefault("acertos", 0)
        novo.setdefault("ultimo_uso", None)
        novo["criado_em"] = agora_iso
        dados.setdefault("skills", []).append(novo)
    return salvar_skills(b2_put, dados, cache=cache, agora=agora)


def registrar_uso(b2_get, b2_put, nome, ok, cache=None, agora=None):
    """Conta um uso (e um acerto, se ok) da skill. Devolve True/False.

    Usa o cache (sem forcar): no caminho HIT o registro ja foi lido
    por ``consultar_skill`` no mesmo turno, entao o HIT nao custa
    leitura extra -- o registro e lido no maximo 1x por turno. O
    ``salvar_skills`` abaixo atualiza o cache com a contagem nova, e
    a coerencia entre processos fica limitada ao TTL (300 s), o que
    so afeta contadores aproximados, nunca a execucao.
    """
    dados = carregar_skills(b2_get, cache=cache, forcar=False)
    for s in dados.get("skills") or []:
        if normalizar(s.get("nome")) == normalizar(nome):
            s["usos"] = int(s.get("usos") or 0) + 1
            if ok:
                s["acertos"] = int(s.get("acertos") or 0) + 1
            s["ultimo_uso"] = _agora_iso()
            ok_salvo, _ = salvar_skills(b2_put, dados, cache=cache, agora=agora)
            return ok_salvo
    return False


def instalar_sementes(b2_get, b2_put, cache=None):
    """Semeia o registro vazio com os fluxos de midia do app.

    So escreve quando o registro esta vazio/ausente. Devolve o numero
    de sementes instaladas (0 quando ja havia skills).
    """
    dados = carregar_skills(b2_get, cache=cache, forcar=True)
    if dados.get("skills"):
        return 0
    dados["skills"] = sementes_iniciais()
    for s in dados["skills"]:
        s.setdefault("usos", 0)
        s.setdefault("acertos", 0)
        s.setdefault("ultimo_uso", None)
        s["criado_em"] = _agora_iso()
    ok, _ = salvar_skills(b2_put, dados, cache=cache)
    return len(dados["skills"]) if ok else 0


# ---------------------------------------------------------------------------
# Despacho skill-first
# ---------------------------------------------------------------------------

def resolver_pedido(pedido, b2_get, b2_put, executores, buscar_web_fn=None,
                    llm_fn=None, cache=None, agora=None):
    """Despacho skill-first. Devolve::

        {"origem": "skill"|"aprendido"|"llm"|"falha",
         "resultado": dict|None, "llm_chamadas": int,
         "skill": nome|None, "erro": str|None}

    Ordem: (1) HIT no registro -> executa direto, ZERO LLM;
    (2) MISS -> busca na web + tenta os executores que casam com o
    pedido (midia primeiro) e SALVA o fluxo como skill;
    (3) so quando nenhum executor consegue e falta raciocinio novo,
    chama ``llm_fn`` (uma vez). Sem executor e sem LLM -> "falha".

    ``executores``: dict ``rota -> callable(pedido, skill)``.
    ``buscar_web_fn``: ``callable(pedido) -> {"texto", "urls"}`` (ou
    str); usada no MISS para achar a ferramenta/recurso. O resultado
    da busca e passado a skill aprendida como ``fonte_web``.
    """
    llm_chamadas = 0
    executores = executores or {}

    # (1) HIT -- sem LLM, sem busca, sem reaprender.
    skill = consultar_skill(pedido, b2_get, cache=cache, agora=agora)
    if skill is not None:
        executor = executores.get(skill.get("rota"))
        if executor is not None:
            try:
                resultado = executor(pedido, skill)
            except Exception as exc:
                resultado = {"ok": False, "erro": str(exc)[:200]}
            if isinstance(resultado, dict) and resultado.get("ok"):
                registrar_uso(b2_get, b2_put, skill.get("nome"), True,
                              cache=cache, agora=agora)
                return {"origem": "skill", "resultado": resultado,
                        "llm_chamadas": 0, "skill": skill.get("nome"),
                        "erro": None}
            registrar_uso(b2_get, b2_put, skill.get("nome"), False,
                          cache=cache, agora=agora)
            return {"origem": "skill", "resultado": resultado,
                    "llm_chamadas": 0, "skill": skill.get("nome"),
                    "erro": (resultado or {}).get("erro") if isinstance(
                        resultado, dict) else "executor falhou"}
        # Skill sem executor neste host: cai para o MISS (aprender outro
        # caminho), sem chamar LLM ainda.

    # (2) MISS -- buscar a ferramenta na web, executar, salvar a skill.
    fonte_web = None
    if callable(buscar_web_fn):
        try:
            busca = buscar_web_fn(pedido)
            if isinstance(busca, dict):
                fonte_web = busca
            elif isinstance(busca, str) and busca.strip():
                fonte_web = {"texto": busca, "urls": []}
        except Exception:
            fonte_web = None

    tipo = detectar_tipo_midia(pedido)
    rotas_tentadas = []
    if tipo == "imagem":
        rotas_tentadas = ["midia:imagem"]
    elif tipo == "video":
        rotas_tentadas = ["midia:video"]
    # Rotas genericas registradas, na ordem do registro.
    # B7: rota de midia so entra quando o pedido e de midia DAQUELE
    # tipo. Sem isso, depois do primeiro uso de midia o MISS tentava
    # midia:imagem para qualquer pergunta — e a cascata keyless do
    # app gera imagem para qualquer texto, entao toda pergunta virava
    # imagem (0 LLM). Skills nao-midia continuam no laco normalmente.
    dados = carregar_skills(b2_get, cache=cache, agora=agora)
    for s in dados.get("skills") or []:
        rota = s.get("rota")
        if not rota or rota in rotas_tentadas:
            continue
        if rota.startswith("midia:") and rota != "midia:%s" % tipo:
            continue
        rotas_tentadas.append(rota)
    for rota in rotas_tentadas:
        executor = executores.get(rota)
        if executor is None:
            continue
        try:
            resultado = executor(pedido, None)
        except Exception as exc:
            resultado = {"ok": False, "erro": str(exc)[:200]}
        if isinstance(resultado, dict) and resultado.get("ok"):
            nome_skill = ("gerar_imagem" if rota == "midia:imagem"
                          else "gerar_video" if rota == "midia:video"
                          else "skill_%s" % rota.replace(":", "_"))
            gatilhos = [normalizar(pedido)[:80]] if pedido else []
            # Gatilhos canonicos do tipo (os mesmos das sementes): sem
            # eles, so o pedido literal casaria e a skill aprendida
            # quase nunca daria HIT na proxima vez.
            for canonico in (["gerar imagem", "gera uma imagem"]
                             if tipo == "imagem" else
                             ["gerar video", "gera um video"]
                             if tipo == "video" else []):
                if canonico not in gatilhos:
                    gatilhos.append(canonico)
            nova = {
                "nome": nome_skill,
                "gatilhos": gatilhos,
                "rota": rota,
                "contexto": "Pedido do Criador: %s" % (str(pedido)[:200]),
                "decisao": "Executar a rota %s (executor %s) sem LLM."
                           % (rota, resultado.get("fonte") or "?"),
                "resultado": "Midia/resultado devolvido com sucesso.",
                "licao": "Fluxo aprendido da web/executor; reusar direto "
                         "na proxima vez.",
            }
            if fonte_web:
                urls = fonte_web.get("urls") if isinstance(fonte_web, dict) else []
                if urls:
                    nova["parametros"] = {"fonte_web": urls[:3]}
            aprender_skill(b2_get, b2_put, nova, cache=cache, agora=agora)
            registrar_uso(b2_get, b2_put, nome_skill, True,
                          cache=cache, agora=agora)
            return {"origem": "aprendido", "resultado": resultado,
                    "llm_chamadas": 0, "skill": nome_skill, "erro": None}

    # (3) LLM -- so quando falta logica nova de verdade.
    if callable(llm_fn):
        try:
            llm_chamadas = 1
            resultado = llm_fn(pedido)
        except Exception as exc:
            return {"origem": "falha", "resultado": None,
                    "llm_chamadas": llm_chamadas,
                    "skill": None, "erro": str(exc)[:200]}
        if isinstance(resultado, dict):
            return {"origem": "llm", "resultado": resultado,
                    "llm_chamadas": llm_chamadas, "skill": None,
                    "erro": None}
        return {"origem": "llm",
                "resultado": {"ok": True, "texto": str(resultado or "")},
                "llm_chamadas": llm_chamadas, "skill": None, "erro": None}
    return {"origem": "falha", "resultado": None, "llm_chamadas": 0,
            "skill": None,
            "erro": "sem executor para este pedido e sem LLM injetado"}


# ---------------------------------------------------------------------------
# Classe fina sobre as funcoes (mesma API, estado do cache embutido)
# ---------------------------------------------------------------------------

class RegistroSkills:
    """Registro de skills com b2_get/b2_put e cache embutidos."""

    def __init__(self, b2_get, b2_put, ttl_seg=TTL_SKILLS_SEG):
        self.b2_get = b2_get
        self.b2_put = b2_put
        self.ttl_seg = ttl_seg
        self.cache = {"dados": None, "ts": 0}

    def carregar(self, forcar=False):
        return carregar_skills(self.b2_get, cache=self.cache,
                               ttl_seg=self.ttl_seg, forcar=forcar)

    def consultar(self, pedido):
        return consultar_skill(pedido, self.b2_get, cache=self.cache,
                               ttl_seg=self.ttl_seg)

    def aprender(self, skill):
        return aprender_skill(self.b2_get, self.b2_put, skill,
                              cache=self.cache)

    def registrar_uso(self, nome, ok):
        return registrar_uso(self.b2_get, self.b2_put, nome, ok,
                             cache=self.cache)

    def instalar_sementes(self):
        return instalar_sementes(self.b2_get, self.b2_put, cache=self.cache)

    def resolver(self, pedido, executores, buscar_web_fn=None, llm_fn=None):
        return resolver_pedido(pedido, self.b2_get, self.b2_put,
                               executores, buscar_web_fn=buscar_web_fn,
                               llm_fn=llm_fn, cache=self.cache)
