"""Módulo de acessibilidade de páginas HTML do Zeus 3.0.

Audita e corrige, de forma aditiva e segura, páginas HTML standalone do
Zeus — por exemplo ``zeus_avatar.html`` (publicada no GitHub Pages), com
sua barra de botões de visão do avatar (Esfera, Zeus 3D, Zeus Animado,
Olho, Robô), canvas e campo de conversa.

Contratos compartilhados com os demais módulos do agente autônomo
(``agente_github.py``, ``agente_navegador.py``, ``agente_testes.py``,
``orquestrador_evolucao.py``):

- Só stdlib (``html.parser`` — nada de BeautifulSoup, que não é
  dependência do projeto). NUNCA importa ``streamlit``, ``app.py`` nem
  ``bot_telegram.py``.
- Sem rede e sem segredos: nada aqui lê ``.streamlit/secrets.toml``,
  não há chave no código e nenhum segredo vai para log.
- Funções puras sobre strings: recebem HTML, devolvem dicts/str. Este
  módulo não commita, não abre PR e não propõe mudança sozinho — o
  orquestrador decide o que propor, sempre com o portão de confirmação
  (``CONFIRMAR <id>`` do CHAT_ID autorizado).
- Nenhuma função levanta exceção para HTML malformado comum: problema
  de parse vira item de baixa severidade no relatório da auditoria.

Funções públicas:

- ``auditar_html(html)`` — nota de 0 a 100 e lista de problemas.
- ``corrigir_html(html)`` — só mudanças aditivas e seguras, nunca
  remove conteúdo.
- ``relatorio_acessibilidade(html)`` — relatório legível em pt-BR.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

__all__ = [
    "auditar_html",
    "corrigir_html",
    "relatorio_acessibilidade",
]

# Penalidade na nota por severidade do problema.
_PENALIDADE = {"alta": 15, "media": 8, "baixa": 3}

# Tipos de problema que ``corrigir_html`` sabe resolver. Usado nos
# testes do ``__main__`` para conferir que o "depois" zerou esses tipos.
TIPOS_CORRIGIDOS = frozenset(
    {
        "html-lang",
        "titulo",
        "botao-sem-nome",
        "imagem-sem-alt",
        "landmark-main",
        "foco-visivel",
        "movimento-reduzido",
    }
)

# Tags vazias (void): não entram na pilha de tags abertas do parser.
_TAGS_VAZIAS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

# Cores nomeadas mais comuns, para a heurística de contraste inline.
# Só um apoio: cor fora desta lista (ou em outro formato) não gera
# problema — sem CSS externo, não se inventa problema de contraste.
_CORES_NOMEADAS = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "silver": (192, 192, 192),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169),
    "red": (255, 0, 0),
    "green": (0, 128, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "pink": (255, 192, 203),
    "brown": (165, 42, 42),
    "navy": (0, 0, 128),
    "teal": (0, 128, 128),
    "lime": (0, 255, 0),
    "maroon": (128, 0, 0),
    "olive": (128, 128, 0),
}

# Razão de contraste mínima aceita pela heurística inline. Abaixo de 3:1
# o texto é praticamente ilegível; entre 3:1 e 4.5:1 pode ainda falhar o
# WCAG AA para texto normal, mas sem o CSS completo não dá para afirmar
# — por isso o corte conservador é 3:1.
_CONTRASTE_MINIMO = 3.0


def _problema(tipo: str, severidade: str, detalhe: str, sugestao: str) -> dict:
    """Monta um item de problema no formato devolvido por ``auditar_html``."""
    return {
        "tipo": tipo,
        "severidade": severidade,
        "detalhe": detalhe,
        "sugestao": sugestao,
    }


def _extrair_cor(valor: str) -> tuple[int, int, int] | None:
    """Extrai uma cor RGB de um valor CSS inline.

    Aceita ``#RRGGBB``, ``#RGB`` e os nomes de ``_CORES_NOMEADAS``.
    Devolve ``None`` quando o valor não traz uma cor reconhecível.
    """
    if not valor:
        return None
    texto = valor.strip().lower()
    hex_match = re.search(r"#([0-9a-f]{6}|[0-9a-f]{3})\b", texto)
    if hex_match:
        hex_cor = hex_match.group(1)
        if len(hex_cor) == 3:
            hex_cor = "".join(c * 2 for c in hex_cor)
        return (
            int(hex_cor[0:2], 16),
            int(hex_cor[2:4], 16),
            int(hex_cor[4:6], 16),
        )
    for nome in re.split(r"[\s,()]+", texto):
        if nome in _CORES_NOMEADAS:
            return _CORES_NOMEADAS[nome]
    return None


def _luminancia(rgb: tuple[int, int, int]) -> float:
    """Luminância relativa (WCAG) de uma cor RGB 0-255."""
    def _linear(canal: int) -> float:
        c = canal / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def _razao_contraste(cor_a: tuple[int, int, int], cor_b: tuple[int, int, int]) -> float:
    """Razão de contraste WCAG entre duas cores RGB."""
    lum_a = _luminancia(cor_a)
    lum_b = _luminancia(cor_b)
    claro, escuro = (lum_a, lum_b) if lum_a >= lum_b else (lum_b, lum_a)
    return (claro + 0.05) / (escuro + 0.05)


def _parse_estilo_inline(estilo: str) -> dict[str, str]:
    """Transforma um atributo ``style`` em dict propriedade -> valor."""
    declaracoes: dict[str, str] = {}
    for parte in estilo.split(";"):
        if ":" not in parte:
            continue
        prop, valor = parte.split(":", 1)
        declaracoes[prop.strip().lower()] = valor.strip()
    return declaracoes


class _ParserAuditoria(HTMLParser):
    """Coleta, com ``html.parser``, tudo que a auditoria precisa.

    Não decide nada: só registra tags, textos e CSS. As regras ficam em
    ``auditar_html``, para cada verificação ser lida isoladamente.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_attrs: dict[str, str] | None = None
        self.titulo_texto = ""
        self._em_titulo = False
        self.titulos: list[int] = []  # níveis h1..h6 na ordem do documento
        self.tem_main = False
        self.botoes: list[dict] = []
        self.inputs: list[dict] = []
        self.imagens: list[dict] = []
        self.labels_for: set[str] = set()
        self.css_textos: list[str] = []  # <style> + estilos inline
        self.contrastes: list[dict] = []  # pares cor/fundo inline
        self._em_style = False
        self._pilha: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        atributos = {nome.lower(): (valor or "") for nome, valor in attrs}

        if tag == "html" and self.html_attrs is None:
            self.html_attrs = atributos
        if tag == "title":
            self._em_titulo = True
        if tag == "style":
            self._em_style = True
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.titulos.append(int(tag[1]))
        if tag == "main" or atributos.get("role", "").strip().lower() == "main":
            self.tem_main = True
        if tag == "label" and atributos.get("for"):
            self.labels_for.add(atributos["for"].strip())
        if tag == "img":
            self.imagens.append(dict(atributos))
        if tag == "input":
            dentro_label = any(item["tag"] == "label" for item in self._pilha)
            self.inputs.append({"attrs": dict(atributos), "dentro_label": dentro_label})

        estilo = atributos.get("style", "")
        if estilo:
            self.css_textos.append(estilo)
            declaracoes = _parse_estilo_inline(estilo)
            cor_texto = _extrair_cor(declaracoes.get("color", ""))
            cor_fundo = _extrair_cor(
                declaracoes.get("background-color", "")
                or declaracoes.get("background", "")
            )
            if cor_texto is not None and cor_fundo is not None:
                self.contrastes.append(
                    {"texto": cor_texto, "fundo": cor_fundo, "tag": tag}
                )

        if tag not in _TAGS_VAZIAS:
            self._pilha.append({"tag": tag, "attrs": atributos, "texto": []})

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._em_titulo = False
        if tag == "style":
            self._em_style = False
        # Desempilha até a tag correspondente (tolerante a HTML malformado).
        for i in range(len(self._pilha) - 1, -1, -1):
            if self._pilha[i]["tag"] == tag:
                removidos = self._pilha[i:]
                del self._pilha[i:]
                for item in removidos:
                    if item["tag"] == "button":
                        self.botoes.append(
                            {"attrs": item["attrs"], "texto": "".join(item["texto"])}
                        )
                break

    def handle_data(self, data: str) -> None:
        if self._em_titulo:
            self.titulo_texto += data
        if self._em_style:
            self.css_textos.append(data)
        for item in self._pilha:
            if item["tag"] == "button":
                item["texto"].append(data)

    def close(self) -> None:
        super().close()
        # Botão sem fechamento explícito: conta do mesmo jeito.
        for item in self._pilha:
            if item["tag"] == "button":
                self.botoes.append(
                    {"attrs": item["attrs"], "texto": "".join(item["texto"])}
                )
        self._pilha.clear()


def auditar_html(html: str) -> dict:
    """Audita um HTML e devolve nota e problemas de acessibilidade.

    Recebe o HTML como string e devolve::

        {"nota": 0-100,
         "problemas": [{"tipo", "severidade", "detalhe", "sugestao"}],
         "total": int}

    Verificações (``html.parser``, sem CSS externo e sem rede):

    - ``<html lang>`` ausente (alta) e ``<title>`` ausente/vazio (alta);
    - hierarquia de títulos: no máximo um ``<h1>``, sem pular níveis
      (``h1`` -> ``h3``) (média);
    - landmarks: falta de ``<main>`` (média);
    - botões sem nome acessível e inputs sem rótulo (alta);
    - imagens sem ``alt`` (média);
    - foco visível: CSS presente sem ``:focus``/``:focus-visible``,
      incluindo ``outline: none`` sem substituto (média);
    - movimento reduzido: animação/transição no CSS sem
      ``@media (prefers-reduced-motion`` (média);
    - contraste: só quando cor de texto e de fundo estão inline, com
      heurística de luminância para hex/nomes (média).

    A nota começa em 100 e cai 15 por problema alto, 8 por médio e 3
    por baixo, com mínimo 0.
    """
    if not isinstance(html, str):
        raise TypeError("auditar_html espera uma string com o HTML.")

    problemas: list[dict] = []
    parser = _ParserAuditoria()
    try:
        parser.feed(html)
        parser.close()
    except Exception as exc:  # HTML muito malformado: registra e segue.
        problemas.append(
            _problema(
                "html-malformado",
                "baixa",
                f"O HTML não pôde ser analisado por completo ({exc}).",
                "Valide o HTML e corrija tags abertas ou mal fechadas.",
            )
        )

    # (a) <html lang>
    lang = (parser.html_attrs or {}).get("lang", "").strip()
    if not lang:
        problemas.append(
            _problema(
                "html-lang",
                "alta",
                "A tag <html> não tem o atributo lang.",
                'Adicione lang="pt-BR" à tag <html>.',
            )
        )

    # (b) <title> presente e não vazio
    if not parser.titulo_texto.strip():
        problemas.append(
            _problema(
                "titulo",
                "alta",
                "A página não tem <title> ou o título está vazio.",
                "Adicione um <title> descritivo, ex.: <title>Zeus — Avatar</title>.",
            )
        )

    # (c) Hierarquia de títulos: no máximo um h1, sem pular níveis.
    total_h1 = parser.titulos.count(1)
    if total_h1 > 1:
        problemas.append(
            _problema(
                "hierarquia-titulos",
                "media",
                f"A página tem {total_h1} títulos <h1>; o ideal é apenas um.",
                "Deixe um único <h1> por página e use <h2>/<h3> para os demais.",
            )
        )
    for anterior, atual in zip(parser.titulos, parser.titulos[1:]):
        if atual > anterior + 1:
            problemas.append(
                _problema(
                    "hierarquia-titulos",
                    "media",
                    f"Salto de nível de título: h{anterior} seguido de h{atual}.",
                    f"Não pule níveis: depois de h{anterior}, use h{anterior + 1}.",
                )
            )

    # (d) Landmark principal.
    if not parser.tem_main:
        problemas.append(
            _problema(
                "landmark-main",
                "media",
                "A página não tem landmark <main> (nem role=\"main\").",
                "Envolva o conteúdo principal em <main>.",
            )
        )

    # (e) Botões sem nome acessível e inputs sem rótulo.
    for i, botao in enumerate(parser.botoes, start=1):
        attrs = botao["attrs"]
        tem_nome = bool(botao["texto"].strip()) or bool(
            attrs.get("aria-label", "").strip()
        ) or bool(attrs.get("aria-labelledby", "").strip())
        if not tem_nome:
            problemas.append(
                _problema(
                    "botao-sem-nome",
                    "alta",
                    f"Botão {i} sem nome acessível (sem texto e sem aria-label).",
                    "Dê um texto ao botão ou um aria-label, ex.: aria-label=\"Ver esfera\".",
                )
            )
    for i, entrada in enumerate(parser.inputs, start=1):
        attrs = entrada["attrs"]
        tipo = attrs.get("type", "text").strip().lower()
        if tipo == "hidden":
            continue
        tem_rotulo = (
            bool(attrs.get("aria-label", "").strip())
            or bool(attrs.get("aria-labelledby", "").strip())
            or bool(attrs.get("placeholder", "").strip())
            or entrada["dentro_label"]
            or (attrs.get("id", "").strip() in parser.labels_for)
            or (tipo in ("submit", "button", "reset") and bool(attrs.get("value", "").strip()))
            or (tipo == "image" and "alt" in attrs)
        )
        if not tem_rotulo:
            rotulo = attrs.get("name") or attrs.get("id") or f"input {i}"
            problemas.append(
                _problema(
                    "input-sem-rotulo",
                    "alta",
                    f"Input '{rotulo}' (type={tipo}) sem rótulo associado.",
                    "Associe um <label>, ou use aria-label/placeholder no input.",
                )
            )

    # (f) Imagens sem alt.
    for i, imagem in enumerate(parser.imagens, start=1):
        if "alt" not in imagem:
            origem = (imagem.get("src") or "").strip()
            origem = (origem[:40] + "…") if len(origem) > 40 else origem
            problemas.append(
                _problema(
                    "imagem-sem-alt",
                    "media",
                    f"Imagem {i} sem atributo alt"
                    + (f" (src=\"{origem}\")." if origem else "."),
                    'Adicione alt="" se for decorativa ou um alt descritivo.',
                )
            )

    # (g) Foco visível e (h) movimento reduzido — a partir do CSS presente.
    css = "\n".join(parser.css_textos).lower()
    if css.strip():
        if ":focus" not in css:
            problemas.append(
                _problema(
                    "foco-visivel",
                    "media",
                    "O CSS não define indicador de foco (:focus/:focus-visible).",
                    "Adicione :focus-visible { outline: 3px solid #00e5ff; "
                    "outline-offset: 2px; } e evite outline: none sem substituto.",
                )
            )
        tem_animacao = "animation" in css or "transition" in css
        if tem_animacao and "prefers-reduced-motion" not in css:
            problemas.append(
                _problema(
                    "movimento-reduzido",
                    "media",
                    "Há animação/transição no CSS sem @media "
                    "(prefers-reduced-motion: reduce).",
                    "Adicione @media (prefers-reduced-motion: reduce) { "
                    "* { animation: none !important; transition: none !important; } }.",
                )
            )

    # (i) Contraste inline (heurística; sem CSS externo não se inventa).
    for par in parser.contrastes:
        razao = _razao_contraste(par["texto"], par["fundo"])
        if razao < _CONTRASTE_MINIMO:
            problemas.append(
                _problema(
                    "contraste",
                    "media",
                    f"Contraste inline baixo na tag <{par['tag']}>: "
                    f"razão {razao:.2f}:1 (mínimo considerado: "
                    f"{_CONTRASTE_MINIMO:.1f}:1).",
                    "Escureça o texto ou clareie/escureça o fundo até o "
                    "contraste ficar legível.",
                )
            )

    nota = 100
    for item in problemas:
        nota -= _PENALIDADE.get(item["severidade"], 3)
    nota = max(0, nota)

    return {"nota": nota, "problemas": problemas, "total": len(problemas)}


def corrigir_html(html: str) -> dict:
    """Aplica correções aditivas e seguras a um HTML.

    Devolve ``{"html": str, "correcoes": [str, ...]}`` com a lista, em
    pt-BR, de cada correção aplicada. Nunca remove conteúdo:

    - adiciona ``lang="pt-BR"`` ao ``<html>`` se faltar;
    - adiciona ``<title>Zeus — Avatar</title>`` se faltar (ou preenche
      um ``<title>`` vazio);
    - adiciona ``aria-label`` a botões sem texto (rótulo genérico com
      o índice do botão quando não há texto para aproveitar);
    - adiciona ``alt=""`` a ``<img>`` sem ``alt``;
    - envolve o conteúdo do ``<body>`` em ``<main>`` quando não houver
      landmark main — só se for possível sem quebrar a estrutura; se
      não for seguro, registra na lista que não foi aplicado;
    - injeta no ``<head>`` um ``<style>`` com foco visível e respeito
      a movimento reduzido, só com as partes que ainda faltam.

    Rodar duas vezes não duplica nada: a segunda passada não encontra
    mais nada para corrigir.
    """
    if not isinstance(html, str):
        raise TypeError("corrigir_html espera uma string com o HTML.")

    correcoes: list[str] = []
    resultado = html

    # lang="pt-BR" no <html>.
    match_html = re.search(r"<html\b[^>]*>", resultado, re.IGNORECASE)
    if match_html:
        tag_html = match_html.group(0)
        if not re.search(r"\blang\s*=", tag_html, re.IGNORECASE):
            nova_tag = tag_html[:-1].rstrip() + ' lang="pt-BR">'
            resultado = (
                resultado[: match_html.start()] + nova_tag + resultado[match_html.end():]
            )
            correcoes.append('Adicionado lang="pt-BR" à tag <html>.')
    else:
        correcoes.append(
            "Não foi adicionado lang: o HTML não tem tag <html>."
        )

    # <title>Zeus — Avatar</title>.
    match_title = re.search(
        r"<title\b[^>]*>(.*?)</title\s*>", resultado, re.IGNORECASE | re.DOTALL
    )
    if match_title:
        if not match_title.group(1).strip():
            resultado = (
                resultado[: match_title.start(1)]
                + "Zeus — Avatar"
                + resultado[match_title.end(1):]
            )
            correcoes.append('Preenchido o <title> vazio com "Zeus — Avatar".')
    else:
        match_head = re.search(r"<head\b[^>]*>", resultado, re.IGNORECASE)
        if match_head:
            resultado = (
                resultado[: match_head.end()]
                + "\n<title>Zeus — Avatar</title>"
                + resultado[match_head.end():]
            )
            correcoes.append("Adicionado <title>Zeus — Avatar</title> no <head>.")
        elif match_html:
            resultado = (
                resultado[: match_html.end()]
                + "\n<title>Zeus — Avatar</title>"
                + resultado[match_html.end():]
            )
            correcoes.append("Adicionado <title>Zeus — Avatar</title> após <html>.")
        else:
            correcoes.append(
                "Não foi adicionado <title>: o HTML não tem <head> nem <html>."
            )

    # aria-label em botões sem nome acessível.
    contador_botoes = {"n": 0}

    def _corrigir_botao(match: re.Match) -> str:
        contador_botoes["n"] += 1
        attrs, interno = match.group(1), match.group(2)
        if re.search(r"\baria-label\s*=", attrs, re.IGNORECASE) or re.search(
            r"\baria-labelledby\s*=", attrs, re.IGNORECASE
        ):
            return match.group(0)
        texto = re.sub(r"<[^>]+>", "", interno).strip()
        if texto:
            return match.group(0)
        rotulo = f"Botão {contador_botoes['n']}"
        correcoes.append(
            f'Adicionado aria-label="{rotulo}" ao botão sem rótulo '
            f"(botão {contador_botoes['n']})."
        )
        return f"<button{attrs} aria-label=\"{rotulo}\">{interno}</button>"

    resultado = re.sub(
        r"<button\b([^>]*)>(.*?)</button\s*>",
        _corrigir_botao,
        resultado,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # alt="" em <img> sem alt.
    contador_imgs = {"n": 0}

    def _corrigir_img(match: re.Match) -> str:
        tag = match.group(0)
        if re.search(r"\balt\s*=", tag, re.IGNORECASE):
            return tag
        contador_imgs["n"] += 1
        sem_fecho = tag.rstrip()
        if sem_fecho.endswith("/>"):
            return sem_fecho[:-2].rstrip() + ' alt="">'
        return sem_fecho[:-1].rstrip() + ' alt="">'

    resultado = re.sub(r"<img\b[^>]*>", _corrigir_img, resultado, flags=re.IGNORECASE)
    if contador_imgs["n"]:
        unidade = "imagem" if contador_imgs["n"] == 1 else "imagens"
        correcoes.append(
            f'Adicionado alt="" a {contador_imgs["n"]} {unidade} sem atributo alt.'
        )

    # Envolver o conteúdo principal em <main> (só se for seguro).
    tem_main = re.search(r"<main\b", resultado, re.IGNORECASE) or re.search(
        r"""role\s*=\s*["']main["']""", resultado, re.IGNORECASE
    )
    if not tem_main:
        match_body = re.search(
            r"<body\b[^>]*>(.*)</body\s*>", resultado, re.IGNORECASE | re.DOTALL
        )
        if match_body and match_body.group(1).strip():
            resultado = (
                resultado[: match_body.start(1)]
                + "<main>\n"
                + match_body.group(1)
                + "\n</main>"
                + resultado[match_body.end(1):]
            )
            correcoes.append("Conteúdo principal envolvido em <main>.")
        elif match_body:
            correcoes.append(
                "Não foi aplicado o envolvimento em <main>: o <body> está vazio."
            )
        else:
            correcoes.append(
                "Não foi aplicado o envolvimento em <main>: "
                "não foi encontrada a tag <body>."
            )

    # <style> de foco visível + movimento reduzido no <head>.
    precisa_foco = ":focus" not in resultado.lower()
    precisa_movimento = "prefers-reduced-motion" not in resultado.lower()
    if precisa_foco or precisa_movimento:
        partes = []
        if precisa_foco:
            partes.append(
                ":focus-visible { outline: 3px solid #00e5ff; outline-offset: 2px; }"
            )
        if precisa_movimento:
            partes.append(
                "@media (prefers-reduced-motion: reduce) { "
                "*, *::before, *::after { "
                "animation: none !important; transition: none !important; } }"
            )
        bloco = "<style>\n" + "\n".join(partes) + "\n</style>"
        match_fim_head = re.search(r"</head\s*>", resultado, re.IGNORECASE)
        match_head = re.search(r"<head\b[^>]*>", resultado, re.IGNORECASE)
        if match_fim_head:
            resultado = (
                resultado[: match_fim_head.start()]
                + bloco
                + "\n"
                + resultado[match_fim_head.start():]
            )
        elif match_head:
            resultado = (
                resultado[: match_head.end()]
                + "\n"
                + bloco
                + resultado[match_head.end():]
            )
        else:
            correcoes.append(
                "Não foi injetado o CSS de foco/movimento reduzido: "
                "o HTML não tem <head>."
            )
            match_fim_head = None  # marca: bloco não entrou no HTML
            bloco = ""
        if bloco:
            if precisa_foco:
                correcoes.append(
                    "Injetado no <head> o CSS de foco visível (:focus-visible)."
                )
            if precisa_movimento:
                correcoes.append(
                    "Injetado no <head> o CSS de respeito a movimento reduzido "
                    "(prefers-reduced-motion)."
                )

    return {"html": resultado, "correcoes": correcoes}


def relatorio_acessibilidade(html: str) -> str:
    """Gera um relatório legível em pt-BR da auditoria de um HTML.

    Traz a nota, o total de problemas por severidade e a lista de
    problemas com sugestão. Sem problemas, diz isso explicitamente.
    """
    resultado = auditar_html(html)
    nota = resultado["nota"]
    problemas = resultado["problemas"]
    contagem = {"alta": 0, "media": 0, "baixa": 0}
    for item in problemas:
        contagem[item["severidade"]] = contagem.get(item["severidade"], 0) + 1

    linhas = [
        "Relatório de Acessibilidade — Zeus 3.0",
        "=" * 40,
        f"Nota: {nota}/100",
        f"Total de problemas: {resultado['total']} "
        f"(altos: {contagem['alta']}, médios: {contagem['media']}, "
        f"baixos: {contagem['baixa']})",
        "",
    ]
    if not problemas:
        linhas.append("Nenhum problema encontrado. A página atende a todas")
        linhas.append("as verificações deste módulo.")
    else:
        linhas.append("Detalhes:")
        for i, item in enumerate(problemas, start=1):
            linhas.append(
                f"{i}. [{item['severidade'].upper()}] {item['tipo']} — "
                f"{item['detalhe']}"
            )
            linhas.append(f"   Sugestão: {item['sugestao']}")
    linhas.append("")
    linhas.append(
        "Observação: verificação automática e heurística, só com o HTML "
        "fornecido (sem CSS externo, sem teste com leitor de tela)."
    )
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# Demonstração / testes (rodam sem rede e sem segredos).
# ---------------------------------------------------------------------------

HTML_ANTES = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
.avatar { animation: girar 2s linear infinite; transition: opacity .3s; }
@keyframes girar { from { transform: rotate(0); } to { transform: rotate(360deg); } }
</style>
</head>
<body>
<h1>Zeus — Avatar</h1>
<div class="botoes">
<button>Esfera</button>
<button class="visao" data-visao="zeus3d"></button>
</div>
<canvas id="avatar"></canvas>
<img src="zeus.png">
</body>
</html>
"""


def _main() -> int:
    """Demonstra antes/depois e roda os asserts. Devolve 0 se tudo passar."""
    aprovados = 0

    def _ok(condicao: bool, mensagem: str) -> None:
        nonlocal aprovados
        assert condicao, mensagem
        aprovados += 1

    print("=== ANTES (página do Zeus com problemas típicos) ===")
    print(relatorio_acessibilidade(HTML_ANTES))
    print()

    antes = auditar_html(HTML_ANTES)
    _ok(antes["nota"] < 100, "a auditoria do antes deveria ter nota < 100")
    _ok(antes["total"] >= 5, "a auditoria do antes deveria ter ao menos 5 problemas")
    tipos_antes = {item["tipo"] for item in antes["problemas"]}
    for esperado in (
        "html-lang",
        "titulo",
        "botao-sem-nome",
        "imagem-sem-alt",
        "landmark-main",
        "movimento-reduzido",
    ):
        _ok(esperado in tipos_antes, f"faltou o problema esperado: {esperado}")
    _ok(antes["nota"] == 23, f"nota do antes deveria ser 23, veio {antes['nota']}")

    corrigido = corrigir_html(HTML_ANTES)
    _ok(len(corrigido["correcoes"]) >= 5, "o corrigir deveria aplicar ao menos 5 correções")
    print("=== CORREÇÕES APLICADAS ===")
    for item in corrigido["correcoes"]:
        print(f"- {item}")
    print()

    depois = auditar_html(corrigido["html"])
    print("=== DEPOIS (após corrigir_html) ===")
    print(relatorio_acessibilidade(corrigido["html"]))
    print()
    _ok(depois["nota"] > antes["nota"], "a nota do depois deveria ser maior")
    tipos_depois = {item["tipo"] for item in depois["problemas"]}
    _ok(
        not (tipos_depois & set(TIPOS_CORRIGIDOS)),
        f"ainda há problema do tipo corrigido no depois: {tipos_depois & set(TIPOS_CORRIGIDOS)}",
    )
    _ok(depois["nota"] == 100, f"nota do depois deveria ser 100, veio {depois['nota']}")
    _ok(depois["total"] == 0, "o depois deveria ter zero problemas")

    # Idempotência: segunda passada não corrige (nem duplica) nada.
    segunda = corrigir_html(corrigido["html"])
    _ok(segunda["correcoes"] == [], "a segunda passada deveria não ter correções")
    _ok(
        segunda["html"] == corrigido["html"],
        "a segunda passada deveria deixar o HTML igual",
    )

    # Verificações isoladas de cada regra.
    _ok(
        auditar_html('<html lang="pt-BR"><head><title>T</title></head>'
                     "<body><main><h1>T</h1></main></body></html>")["nota"] == 100,
        "página mínima correta deveria ter nota 100",
    )
    _ok(
        any(p["tipo"] == "hierarquia-titulos"
            for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                  "<body><main><h1>A</h1><h3>B</h3></main></body></html>")["problemas"]),
        "h1 seguido de h3 deveria ser problema de hierarquia",
    )
    _ok(
        any(p["tipo"] == "hierarquia-titulos"
            for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                  "<body><main><h1>A</h1><h1>B</h1></main></body></html>")["problemas"]),
        "dois h1 deveriam ser problema de hierarquia",
    )
    _ok(
        any(p["tipo"] == "input-sem-rotulo"
            for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                  "<body><main><input type='text' name='msg'>"
                                  "</main></body></html>")["problemas"]),
        "input sem rótulo deveria ser problema",
    )
    _ok(
        not any(p["tipo"] == "input-sem-rotulo"
                for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                      "<body><main><label for='m'>Msg</label>"
                                      "<input id='m' type='text'></main></body></html>")["problemas"]),
        "input com <label for> não deveria ser problema",
    )
    _ok(
        any(p["tipo"] == "contraste"
            for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                  "<body><main><p style='color: #cccccc; "
                                  "background-color: #ffffff;'>x</p></main></body></html>")["problemas"]),
        "cinza claro em fundo branco deveria ser problema de contraste",
    )
    _ok(
        not any(p["tipo"] == "contraste"
                for p in auditar_html("<html lang='pt-BR'><head><title>T</title></head>"
                                      "<body><main><p style='color: #000000; "
                                      "background-color: #ffffff;'>x</p></main></body></html>")["problemas"]),
        "preto em fundo branco não deveria ser problema de contraste",
    )
    _ok(
        not any(p["tipo"] == "movimento-reduzido"
                for p in auditar_html("<html lang='pt-BR'><head><title>T</title>"
                                      "<style>@media (prefers-reduced-motion: reduce) "
                                      "{ * { animation: none; } } "
                                      ".a { animation: girar 1s; }</style></head>"
                                      "<body><main></main></body></html>")["problemas"]),
        "animação com prefers-reduced-motion não deveria ser problema",
    )
    _ok(
        "Nenhum problema encontrado" in relatorio_acessibilidade(
            '<html lang="pt-BR"><head><title>T</title></head>'
            "<body><main><h1>T</h1></main></body></html>"
        ),
        "o relatório de página sem problemas deveria dizer isso",
    )
    # Fragmento sem <html>/<head>/<body>: corrigir não quebra nem inventa.
    fragmento = corrigir_html("<p>oi</p>")
    _ok(isinstance(fragmento["html"], str), "corrigir fragmento deveria devolver str")
    _ok(
        any("Não foi aplicado" in c or "Não foi adicionado" in c or "Não foi injetado" in c
            for c in fragmento["correcoes"]),
        "corrigir fragmento deveria registrar o que não foi aplicado",
    )

    print(f"Todos os testes passaram ({aprovados} asserts).")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
