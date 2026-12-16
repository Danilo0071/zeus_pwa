# -*- coding: utf-8 -*-
"""Etapa 1 do checklist do Zeus autonomo: memoria em Neuralese.

Fatia 1a (Buffy 15/12): toda licao da equipe vira linha Neuralese
L=(erro->causa->regra->prova) com:
- teto de tamanho por campo (LIMITE_CAMPO): texto bruto nao inunda
  o cofre, a licao cabe no contexto e no orcamento;
- dedupe por chave exata (erro+causa apos compactar): a mesma licao
  nao e gravada duas vezes; textos apenas parecidos ficam separados;
- ler de volta antes de decidir: so devolve ok=True se a licao foi
  gravada e relida por ID com prova real (ok=True fonte=r2|b2 id=LC-...);
- leitura para decisao (contexto_licoes): busca por tema (R2 primeiro)
  e devolve as linhas Neuralese, sem LLM.

Usa o caminho real do cofre: zeus_neuralese + zeus_licoes +
adaptadores. Nada de arquivo local, nada de id inventado.
Trade intocado: este modulo nao le nem escreve nada do trader.
"""
import json

try:
    from agentes.zeus_adaptadores_licoes import criar_adaptadores
    from agentes.zeus_licoes import (buscar_licao_por_id,
                                     listar_licoes_r2_primeiro,
                                     consultar_licoes_r2_primeiro)
    from agentes.zeus_neuralese import (buscar_licao_neuralese, codificar,
                                        registrar_licao_neuralese)
except Exception:  # execucao direta dentro de agentes/
    from zeus_adaptadores_licoes import criar_adaptadores  # type: ignore
    from zeus_licoes import (buscar_licao_por_id,  # type: ignore
                             listar_licoes_r2_primeiro,
                             consultar_licoes_r2_primeiro)
    from zeus_neuralese import (buscar_licao_neuralese,  # type: ignore
                                codificar, registrar_licao_neuralese)

LIMITE_CAMPO = 160          # chars por campo (erro/causa/regra)
LIMITE_BUSCA = 200          # licoes olhadas no dedupe


def compactar(texto, limite=LIMITE_CAMPO):
    """1 linha, espacos colapsados, no maximo `limite` chars."""
    t = " ".join(str(texto or "").split())
    if limite < 8:
        limite = 8
    if len(t) <= limite:
        return t
    return t[:limite - 1].rstrip() + "…"


def chave_licao(erro, causa):
    """Chave exata sem normalizacao ou colisao de hash."""
    return json.dumps([str(erro or ""), str(causa or "")],
                      ensure_ascii=False, separators=(",", ":"))


def _chave_da_licao(licao):
    return chave_licao((licao or {}).get("problema"),
                       (licao or {}).get("causa_raiz"))


def _falha(erro, duplicada=False, licao_id=None):
    return {"ok": False, "duplicada": duplicada, "id": licao_id,
            "fonte": None, "erro": str(erro), "neuralese": None}


def registrar_licao_equipe(b2_baixar, b2_salvar, erro, causa, regra,
                           b2_listar=None, espelho=None, getenv=None,
                           origem="equipe-zeus"):
    """Registra a licao no cofre em Neuralese, com dedupe e teto.

    Devolve {"ok", "duplicada", "id", "fonte", "erro", "neuralese"}.
    duplicada=True: ja existia licao com a mesma chave; a linha
    Neuralese e a da licao existente, relida por ID (prova real).
    ok=True so com gravacao + releitura; nunca inventa id.
    """
    e, c, r = compactar(erro), compactar(causa), compactar(regra)
    if not e or not c or not r:
        return _falha("campo vazio depois de compactar")
    if not callable(b2_baixar) or not callable(b2_salvar):
        return _falha("b2_baixar/b2_salvar do bot nao injetados")
    chave = chave_licao(e, c)
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar, espelho=espelho,
            getenv=getenv)
        licoes = listar_licoes_r2_primeiro(
            r2_get=adaptadores["r2_get"], b2_get=adaptadores["b2_get"],
            n=LIMITE_BUSCA)
    except Exception as exc:
        return _falha("nao consegui ler a memoria para dedupe: %s" % exc)
    for licao in licoes or []:
        if _chave_da_licao(licao) == chave:
            antiga = buscar_licao_neuralese(
                b2_baixar, b2_salvar, licao.get("id"),
                b2_listar=b2_listar, espelho=espelho, getenv=getenv)
            if not antiga.get("ok"):
                return _falha("dedupe achou %s mas nao releu: %s"
                              % (licao.get("id"), antiga.get("erro")),
                              duplicada=True, licao_id=licao.get("id"))
            return {"ok": True, "duplicada": True, "id": antiga["id"],
                    "fonte": antiga.get("fonte"),
                    "erro": None, "neuralese": antiga["neuralese"]}
    novo = registrar_licao_neuralese(
        b2_baixar, b2_salvar, e, c, r, b2_listar=b2_listar,
        espelho=espelho, getenv=getenv, origem=origem)
    if not novo.get("ok"):
        return _falha(novo.get("erro") or "registrar nao confirmou",
                      licao_id=novo.get("id"))
    relida = buscar_licao_neuralese(
        b2_baixar, b2_salvar, novo.get("id"), b2_listar=b2_listar,
        espelho=espelho, getenv=getenv)
    if not relida.get("ok") or relida.get("neuralese") != novo.get("neuralese"):
        return _falha("releitura divergiu da linha gravada",
                      licao_id=novo.get("id"))
    return {"ok": True, "duplicada": False, "id": novo["id"],
            "fonte": novo.get("fonte"), "erro": None,
            "neuralese": novo["neuralese"]}


def contexto_licoes(b2_baixar, b2_salvar, tema, b2_listar=None,
                    espelho=None, getenv=None, n=3):
    """Licoes do tema em Neuralese para ler antes de decidir.

    Busca por relevancia (R2 primeiro, sem LLM) e reconfere cada uma
    por ID para montar a linha com a prova real. Devolve lista de
    linhas L=(...); falha ou vazio = [].
    """
    if not callable(b2_baixar) or not callable(b2_salvar):
        return []
    if not str(tema or "").strip():
        return []
    try:
        adaptadores = criar_adaptadores(
            b2_baixar, b2_salvar, b2_listar, espelho=espelho,
            getenv=getenv)
        achadas = consultar_licoes_r2_primeiro(
            tema, r2_get=adaptadores["r2_get"],
            b2_get=adaptadores["b2_get"], n=n) or []
        linhas = []
        for licao in achadas:
            lida, fonte = buscar_licao_por_id(
                licao.get("id"), r2_get=adaptadores["r2_get"],
                b2_get=adaptadores["b2_get"])
            if not lida or not fonte:
                continue
            prova = "ok=True fonte=%s id=%s" % (fonte, lida.get("id"))
            try:
                linhas.append(codificar(lida.get("problema"),
                                        lida.get("causa_raiz"),
                                        lida.get("regra_preventiva"), prova))
            except ValueError:
                continue
        return linhas
    except Exception:
        return []


# --- Verificacao SOMENTE LEITURA (item 5, Toqi 15/12) -------------------
# Nao recebe b2_salvar: injeta um "veneno" que levanta se qualquer
# caminho tentar gravar. Le R2 e B2 SEPARADOS (nao R2-primeiro) e
# devolve so agregado sanitizado: contagens, duplicados (so IDs LC),
# presenca de IDs conhecidos e, da licao alvo, SO presenca/tamanho de
# cada campo. Revisoes Toqi 15/12: campo bruto e hash de valor NUNCA
# saem (hash sem chave de texto curto e testavel por dicionario na
# issue publica); igualdade R2xB2 e comparada nos valores normalizados
# EM MEMORIA e so o booleano campos_iguais_r2_b2 sai. Erro publico so
# codigo generico de allowlist, nunca texto de excecao/provedor.
# Conteudo de licao NUNCA sai. Preservacao historica total
# nao se prova sem snapshot anterior: ids_conhecidos presentes +
# inventario atual e o maximo honesto; divergencia R2xB2 sai por ID.
import re as _re

_RE_ID_LICAO = _re.compile(r"^LC-\d{8}-\d{6}-[0-9A-F]{4}$")
_CHAVE_LICOES = "memoria/licoes.json"
# Codigos genericos permitidos na saida publica (Toqi, PR #396):
# qualquer outro erro vira "leitura_falhou", sem detalhe.
_ERROS_FONTE = frozenset({"ausente", "ilegivel", "formato_invalido",
                          "nao_configurado", "leitura_falhou"})


def _erro_fonte(erro):
    return erro if erro in _ERROS_FONTE else "leitura_falhou"


def _inventario_fonte(bruto):
    """(licoes|None, erro|None): ausente/corrompido nao vira []."""
    if bruto is None:
        return None, "ausente"
    try:
        if isinstance(bruto, bytes):
            bruto = bruto.decode("utf-8")
        dados = json.loads(bruto)
    except Exception:
        return None, "ilegivel"
    if isinstance(dados, dict) and isinstance(dados.get("licoes"), list):
        dados = dados["licoes"]
    if not isinstance(dados, list):
        return None, "formato_invalido"
    return [d for d in dados if isinstance(d, dict)], None


def _resumo_fonte(licoes, erro, alvo, conhecidos):
    if licoes is None:
        return {"presente": False, "erro": _erro_fonte(erro),
                "total": None, "alvo_presente": False,
                "ids_conhecidos_presentes": [],
                "ids_conhecidos_ausentes": list(conhecidos),
                "duplicados": []}
    # So IDs no formato LC saem; id arbitrario do cofre nao vaza.
    ids = [str(l.get("id") or "") for l in licoes
           if _RE_ID_LICAO.match(str(l.get("id") or ""))]
    vistos, duplicados = set(), []
    for i in ids:
        if i in vistos and i not in duplicados:
            duplicados.append(i)
        vistos.add(i)
    return {
        "presente": True, "erro": None, "total": len(licoes),
        "alvo_presente": alvo in vistos,
        "ids_conhecidos_presentes": [i for i in conhecidos if i in vistos],
        "ids_conhecidos_ausentes": [i for i in conhecidos if i not in vistos],
        "duplicados": sorted(duplicados),
    }

_CAMPOS_LICAO = (("erro", "problema"), ("causa", "causa_raiz"),
                 ("regra", "regra_preventiva"))


def _resumo_campos(licao):
    """Presenca/tamanho por campo; nunca valor nem hash (Toqi #396)."""
    resumo = {}
    for nome, chave in _CAMPOS_LICAO:
        valor = str((licao or {}).get(chave) or "")
        resumo[nome] = {"presente": bool(valor.strip()),
                        "tamanho": len(valor)}
    return resumo


def _campos_normalizados(licao):
    """Valores normalizados SO p/ comparar em memoria; nunca sai."""
    return tuple(" ".join(str((licao or {}).get(chave) or "").split())
                 for _nome, chave in _CAMPOS_LICAO)


class _EspelhoSomenteLeitura:
    """Proxy do espelho R2: so configurado/baixar passam.

    Sem isto, criar_adaptadores montava r2_put REAL (espelhar_put)
    no dict da verificacao — o veneno so cobria b2_salvar/b2_put
    (auditoria 16/12, PR #396). Qualquer escrita via espelho
    (espelhar_put/delete, put) cai no veneno: conta e levanta.
    NOTA handler: quem chama DEVE injetar getter B2 puro como
    b2_baixar (bot: b2_baixar_puro, sem R2-primeiro/cura/cache;
    AutonomiaGitHub recusa sem ele, sem fallback). Com o
    b2_baixar comum, a fonte "b2" poderia ser copia do R2 e a
    cura gravaria no R2 durante a leitura, fora deste proxy.
    """

    def __init__(self, espelho, veneno):
        self._espelho = espelho
        self._veneno = veneno

    def configurado(self, getenv=None):
        fn = getattr(self._espelho, "configurado", None)
        return bool(fn(getenv=getenv)) if callable(fn) else False

    def baixar(self, chave, getenv=None):
        return self._espelho.baixar(chave, getenv=getenv)

    def __getattr__(self, nome):
        if nome.startswith("_"):
            raise AttributeError(nome)
        return self._veneno


def verificar_licao_somente_leitura(b2_baixar, licao_id, b2_listar=None,
                                    espelho=None, getenv=None,
                                    ids_conhecidos=()):
    """Le o cofre sem gravar e prova o alvo + inventario atual.

    ok=True SO se as DUAS fontes (R2 e B2) foram lidas, o alvo existe
    nas duas com os 3 campos nao vazios e valores normalizados
    identicos entre as fontes (comparados em memoria; so o booleano
    campos_iguais_r2_b2 sai, sem hash), e nenhuma gravacao foi
    tentada (veneno conta 0). Leitura parcial sai rotulada
    (ok_alguma_fonte/ok_ambas_fontes, erro=codigo generico) e NUNCA
    vira ok: uma fonte so nao comprova a outra nem igualdade
    (revisoes Toqi 15/12, PR #396). Nenhum campo bruto, hash ou
    texto de excecao sai no retorno.
    """
    alvo = str(licao_id or "").strip()
    conhecidos = [str(i).strip() for i in (ids_conhecidos or ())
                  if _RE_ID_LICAO.match(str(i).strip())]
    if not _RE_ID_LICAO.match(alvo):
        return {"ok": False, "erro": "id_invalido",
                "gravacoes_tentadas": 0}
    if not callable(b2_baixar):
        return {"ok": False, "erro": "handler_indisponivel",
                "gravacoes_tentadas": 0}
    tentativas = []

    def _veneno(*_a, **_k):
        tentativas.append(1)
        raise RuntimeError("gravacao proibida na verificacao somente leitura")

    try:
        esp = espelho
        if esp is None:
            # Rota viva passa espelho=None e criar_adaptadores usaria
            # o espelho REAL padrao (r2_put real): envolver o padrao
            # no proxy tambem, nunca deixar put real no dict.
            try:
                from agentes import zeus_r2_espelho as esp
            except Exception:
                import zeus_r2_espelho as esp  # type: ignore
        adaptadores = criar_adaptadores(
            b2_baixar, _veneno, b2_listar,
            espelho=_EspelhoSomenteLeitura(esp, _veneno), getenv=getenv)
        # Defesa em profundidade: os DOIS puts do dict viram veneno,
        # mesmo se criar_adaptadores mudar e montar put real.
        adaptadores["b2_put"] = _veneno
        adaptadores["r2_put"] = _veneno
        fontes = {}
        licoes_por_fonte = {}
        for nome in ("r2", "b2"):
            get = adaptadores.get(nome + "_get")
            if not callable(get):
                fontes[nome] = _resumo_fonte(None, "nao_configurado",
                                             alvo, conhecidos)
                licoes_por_fonte[nome] = None
                continue
            try:
                bruto = get(_CHAVE_LICOES)
                licoes, erro = _inventario_fonte(bruto)
            except Exception:
                licoes, erro = None, "leitura_falhou"
            licoes_por_fonte[nome] = licoes
            fontes[nome] = _resumo_fonte(licoes, erro, alvo, conhecidos)
    except Exception:
        return {"ok": False, "erro": "verificacao_falhou",
                "gravacoes_tentadas": len(tentativas)}
    alvo_por_fonte = {}
    for nome in ("r2", "b2"):
        for licao in licoes_por_fonte.get(nome) or []:
            if licao.get("id") == alvo:
                alvo_por_fonte[nome] = licao
                break
    resumos = {nome: (_resumo_campos(alvo_por_fonte[nome])
                      if nome in alvo_por_fonte else None)
               for nome in ("r2", "b2")}
    completos = {nome: bool(resumos[nome]) and all(
        c["presente"] for c in resumos[nome].values())
        for nome in ("r2", "b2")}
    iguais = None
    if "r2" in alvo_por_fonte and "b2" in alvo_por_fonte:
        iguais = (_campos_normalizados(alvo_por_fonte["r2"])
                  == _campos_normalizados(alvo_por_fonte["b2"]))
    ids_r2 = {str(l.get("id") or "")
              for l in licoes_por_fonte.get("r2") or []
              if _RE_ID_LICAO.match(str(l.get("id") or ""))}
    ids_b2 = {str(l.get("id") or "")
              for l in licoes_por_fonte.get("b2") or []
              if _RE_ID_LICAO.match(str(l.get("id") or ""))}
    divergencia = None
    if licoes_por_fonte.get("r2") is not None \
            and licoes_por_fonte.get("b2") is not None:
        divergencia = {"so_r2": sorted(ids_r2 - ids_b2),
                       "so_b2": sorted(ids_b2 - ids_r2)}
    # Por-id sanitizado (item 5, Muse 16/12): so ok/fonte/id dos
    # IDs PEDIDOS (ja publicos na ordem). ok por id = presente nas
    # duas fontes, 3 campos completos nas duas e valores iguais
    # (comparados em memoria). Sem conteudo/hash/total/tamanho.
    por_id = []
    for pid in dict.fromkeys([alvo] + conhecidos):
        achadas = {}
        for nome in ("r2", "b2"):
            for licao in licoes_por_fonte.get(nome) or []:
                if licao.get("id") == pid:
                    achadas[nome] = licao
                    break
        fonte = "+".join(n for n in ("r2", "b2") if n in achadas) \
            or "nenhuma"
        ok_id = bool(
            len(achadas) == 2 and not tentativas
            and all(all(c["presente"] for c in
                        _resumo_campos(achadas[n]).values())
                    for n in ("r2", "b2"))
            and _campos_normalizados(achadas["r2"])
            == _campos_normalizados(achadas["b2"]))
        por_id.append({"id": pid, "ok": ok_id, "fonte": fonte})
    ok_alguma = bool(any(completos.values()) and not tentativas)
    ok_ambas = bool(all(completos.values()) and iguais
                    and not tentativas)
    erro = None
    if not ok_ambas:
        if tentativas:
            erro = "gravacao_tentada"
        elif any(licoes_por_fonte.get(n) is None for n in ("r2", "b2")):
            erro = "fonte_indisponivel:" + ",".join(
                n for n in ("r2", "b2")
                if licoes_por_fonte.get(n) is None)
        elif not all(n in alvo_por_fonte for n in ("r2", "b2")):
            erro = "alvo_ausente:" + ",".join(
                n for n in ("r2", "b2") if n not in alvo_por_fonte)
        elif not all(completos.values()):
            erro = "campos_vazios"
        elif not iguais:
            erro = "divergencia_campos_r2_b2"
    return {"ok": ok_ambas, "id": alvo,
            "ok_alguma_fonte": ok_alguma,
            "ok_ambas_fontes": ok_ambas,
            "campos_alvo_resumo": resumos,
            "campos_iguais_r2_b2": iguais,
            "fontes": fontes,
            "divergencia_r2_b2": divergencia,
            "gravacoes_tentadas": len(tentativas),
            "por_id": por_id,
            "erro": erro}

