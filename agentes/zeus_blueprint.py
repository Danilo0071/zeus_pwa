"""Zeus — Blueprint Factory (fábrica de scaffolds de agentes).

Gera o scaffold completo e executável de um novo agente
especializado, com o Motor separado da Configuração — o mesmo
padrão de separação que o Zeus usa (``engine/`` com a lógica,
``config/`` com persona e chaves).

Só biblioteca padrão. Nenhuma chamada de rede aqui: este módulo
apenas gera texto. Nunca lê segredo, nunca fixa chave.

Uso típico::

    from agentes.zeus_blueprint import gerar_blueprint, validar_blueprint

    arquivos = gerar_blueprint(
        "assistente_financas",
        "finanças pessoais",
        "assistente financeiro",
        "ajudar com orçamento",
    )
    resultado = validar_blueprint(arquivos)  # {"ok": True, "erros": []}

O scaffold gerado (11 arquivos) é mínimo mas real e executável:
roteador de LLM com fallback entre provedores (chaves só por
variável de ambiente), memória em JSON com dedup por similaridade
e escrita atômica, ferramenta de fetch real, orquestrador que
liga tudo, ``bootstrap.py`` com REPL e ``Dockerfile``.
"""

import ast
import re
import unicodedata

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Arquivos que todo blueprint gera (caminhos relativos à raiz do agente).
ARQUIVOS_ESPERADOS = (
    "engine/__init__.py",
    "engine/roteador_llm.py",
    "engine/memoria.py",
    "engine/ferramentas.py",
    "engine/orquestrador.py",
    "config/.env.example",
    "config/persona.md",
    "requirements.txt",
    "Dockerfile",
    "bootstrap.py",
    "README.md",
)

#: Marcadores de código inacabado — proibidos no scaffold gerado.
#: (Montados por concatenação para que este arquivo não contenha
#: os literais; o valor em tempo de execução é o marcador real.)
_MARCADORES_PROIBIDOS = (
    "# " + "TO" + "DO",
    "TO" + "DO" + ":",
    "implemente aqui",
    "placeholder",
)

#: Padrões de valores parecidos com segredo — proibidos no scaffold.
#: (Também montados por concatenação, pelo mesmo motivo.)
_PADROES_SEGREDO = (
    re.compile("nv" + "api-"),
    re.compile("s" + "k-"),
    re.compile("gh" + "p_"),
    re.compile(r"api_key\s*=\s*[\"'][^\"']+[\"']"),
    re.compile(r"Authorization[\"']?\s*:\s*[\"']Bearer [A-Za-z0-9]"),
)

#: Limite de similaridade para considerar um fato duplicado.
LIMIAR_DUPLICADO = 0.75


# ---------------------------------------------------------------------------
# Sanitização do nome
# ---------------------------------------------------------------------------

def _sanitizar_nome(nome):
    """Nome do agente vira identificador: minúsculas, sem acento.

    Espaços e hifens viram ``_``; qualquer outro caractere inválido
    é removido; ``_`` repetidos colapsam. Se não sobrar nada, levanta
    ``ValueError``. Nome começando com dígito ganha o prefixo
    ``agente_`` (identificador Python válido).
    """
    texto = unicodedata.normalize("NFKD", str(nome or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[\s\-]+", "_", texto)
    texto = re.sub(r"[^a-z0-9_]", "", texto)
    texto = re.sub(r"_+", "_", texto).strip("_")
    if not texto:
        raise ValueError(
            "nome inválido: %r não deixa nada após sanitizar" % (nome,))
    if texto[0].isdigit():
        texto = "agente_" + texto
    return texto


# ---------------------------------------------------------------------------
# Geração do blueprint
# ---------------------------------------------------------------------------

def gerar_blueprint(nome, dominio, persona, objetivo):
    """Gera o scaffold de um agente. Devolve {caminho: conteúdo}.

    ``nome`` é sanitizado (minúsculas, sem acento, espaços viram
    ``_``); se não sobrar nada, levanta ``ValueError``. ``dominio``,
    ``persona`` e ``objetivo`` precisam ser textos não vazios
    (``ValueError`` caso contrário) e são injetados em
    ``config/persona.md``, no ``bootstrap.py`` e no ``README.md``.
    """
    slug = _sanitizar_nome(nome)
    dominio = str(dominio or "").strip()
    persona = str(persona or "").strip()
    objetivo = str(objetivo or "").strip()
    if not dominio:
        raise ValueError("dominio vazio")
    if not persona:
        raise ValueError("persona vazia")
    if not objetivo:
        raise ValueError("objetivo vazio")

    substituicoes = {
        "__SLUG__": slug,
        "__NOME_EXIBICAO__": str(nome).strip(),
        "__DOMINIO__": dominio,
        "__PERSONA__": persona,
        "__OBJETIVO__": objetivo,
    }
    arquivos = {}
    for caminho, modelo in _MODELOS.items():
        texto = modelo
        for chave, valor in substituicoes.items():
            texto = texto.replace(chave, valor)
        arquivos[caminho] = texto
    return arquivos


# ---------------------------------------------------------------------------
# Validação do blueprint
# ---------------------------------------------------------------------------

def validar_blueprint(arquivos):
    """Valida um blueprint gerado. Devolve {"ok": bool, "erros": [...]}.

    Verifica: todos os arquivos esperados presentes; cada ``.py``
    passa em ``ast.parse``; nenhum marcador de código inacabado;
    nenhum valor parecido com segredo; ``requirements.txt`` e
    ``Dockerfile`` presentes; ``config/.env.example`` sem valor em
    variável de chave. Nunca levanta exceção.
    """
    erros = []
    if not isinstance(arquivos, dict):
        return {"ok": False,
                "erros": ["entrada deve ser um dict caminho -> conteúdo"]}
    for caminho in ARQUIVOS_ESPERADOS:
        if caminho not in arquivos:
            erros.append("falta o arquivo: %s" % caminho)
    for caminho in sorted(arquivos):
        conteudo = arquivos[caminho]
        if not isinstance(conteudo, str):
            erros.append("%s: conteúdo não é texto" % caminho)
            continue
        if not conteudo.strip():
            erros.append("%s: arquivo vazio" % caminho)
            continue
        if caminho.endswith(".py"):
            try:
                ast.parse(conteudo, filename=caminho)
            except SyntaxError as erro:
                erros.append("%s: erro de sintaxe (%s)" % (caminho, erro))
        baixo = conteudo.lower()
        for marcador in _MARCADORES_PROIBIDOS:
            if marcador.lower() in baixo:
                erros.append("%s: contém marcador proibido %r"
                             % (caminho, marcador))
        for padrao in _PADROES_SEGREDO:
            if padrao.search(conteudo):
                erros.append("%s: contém valor parecido com segredo (%s)"
                             % (caminho, padrao.pattern))
        if caminho == "config/.env.example":
            for linha in conteudo.splitlines():
                linha = linha.strip()
                if not linha or linha.startswith("#") or "=" not in linha:
                    continue
                chave, valor = linha.split("=", 1)
                if chave.strip().endswith("_KEY") and valor.strip():
                    erros.append("%s: variável de chave com valor: %s"
                                 % (caminho, chave.strip()))
    return {"ok": not erros, "erros": erros}


# ---------------------------------------------------------------------------
# Modelos do scaffold gerado
# ---------------------------------------------------------------------------
# Cada valor é o conteúdo exato de um arquivo do agente gerado.
# Os marcadores __SLUG__, __NOME_EXIBICAO__, __DOMINIO__,
# __PERSONA__ e __OBJETIVO__ são substituídos em gerar_blueprint().
# Strings cruas (r'''...''') para que as barras dos regex do código
# gerado cheguem intactas ao arquivo final.

_MODELOS = {

"engine/__init__.py": r'''"""Motor do agente __NOME_EXIBICAO__.

Exporta os blocos do motor: roteador de LLM, memória em arquivo,
ferramentas de rede e o orquestrador que liga tudo.
"""

from engine.memoria import Memoria
from engine.roteador_llm import Roteador
from engine.ferramentas import fetch_url
from engine.orquestrador import Orquestrador

__all__ = ["Memoria", "Roteador", "fetch_url", "Orquestrador"]
''',

"engine/roteador_llm.py": r'''"""Roteador de LLM com cadeia de fallback entre provedores.

Lê as chaves de variáveis de ambiente (nunca fixas no código):
``GROQ_API_KEY``, ``GEMINI_API_KEY`` e ``NVIDIA_API_KEY``.
Usa só ``urllib`` (biblioteca padrão) contra endpoints compatíveis
com a API de chat completion da OpenAI.

``chamar(mensagens)`` tenta cada provedor com chave configurada,
na ordem, e devolve ``(ok, texto, provedor)``.
"""

import json
import os
import urllib.error
import urllib.request

#: Provedores na ordem de tentativa. O modelo pode ser trocado por
#: variável de ambiente (``GROQ_MODEL`` etc.); o padrão é só um nome.
PROVEDORES = (
    {
        "nome": "groq",
        "variavel": "GROQ_API_KEY",
        "variavel_modelo": "GROQ_MODEL",
        "modelo_padrao": "llama-3.3-70b-versatile",
        "url": "https://api.groq.com/openai/v1/chat/completions",
    },
    {
        "nome": "gemini",
        "variavel": "GEMINI_API_KEY",
        "variavel_modelo": "GEMINI_MODEL",
        "modelo_padrao": "gemini-2.0-flash",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    },
    {
        "nome": "nvidia",
        "variavel": "NVIDIA_API_KEY",
        "variavel_modelo": "NVIDIA_MODEL",
        "modelo_padrao": "meta/llama-3.3-70b-instruct",
        "url": "https://integrate.api.nvidia.com/v1/chat/completions",
    },
)

#: Timeout padrão de cada chamada HTTP, em segundos.
TIMEOUT_PADRAO = 30


class Roteador:
    """Tenta os provedores configurados até um responder."""

    def __init__(self, provedores=None, timeout=TIMEOUT_PADRAO):
        self.provedores = provedores if provedores is not None else PROVEDORES
        self.timeout = timeout

    def _chamar(self, provedor, mensagens):
        """Uma chamada a um provedor. Devolve (ok, texto)."""
        chave = os.environ.get(provedor["variavel"], "").strip()
        if not chave:
            return False, "sem chave configurada"
        modelo = os.environ.get(provedor["variavel_modelo"],
                                provedor["modelo_padrao"]).strip()
        corpo = json.dumps({
            "model": modelo,
            "messages": mensagens,
            "temperature": 0.7,
        }).encode("utf-8")
        requisicao = urllib.request.Request(
            provedor["url"], data=corpo, method="POST")
        requisicao.add_header("Content-Type", "application/json")
        requisicao.add_header("Authorization", "Bearer " + chave)
        try:
            with urllib.request.urlopen(requisicao,
                                        timeout=self.timeout) as resp:
                dados = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as erro:
            return False, "HTTP %s" % erro.code
        except Exception as erro:
            return False, str(erro) or erro.__class__.__name__
        try:
            texto = dados["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return False, "resposta inesperada do provedor"
        if not isinstance(texto, str) or not texto.strip():
            return False, "resposta vazia do provedor"
        return True, texto.strip()

    def chamar(self, mensagens):
        """Tenta os provedores em ordem. Devolve (ok, texto, provedor)."""
        erros = []
        for provedor in self.provedores:
            ok, texto = self._chamar(provedor, mensagens)
            if ok:
                return True, texto, provedor["nome"]
            erros.append("%s: %s" % (provedor["nome"], texto))
        return False, "nenhum provedor respondeu (%s)" % "; ".join(erros), ""
''',

"engine/memoria.py": r'''"""Memória em arquivo JSON, com dedup por similaridade.

Os fatos vivem numa lista em ``memoria/fatos.json`` (relativo ao
cwd, ou no caminho dado). A gravação é atômica: escreve num arquivo
temporário no mesmo diretório e renomeia por cima, para nunca
deixar um JSON cortado no disco.
"""

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

#: Caminho padrão do arquivo de fatos.
CAMINHO_PADRAO = "memoria/fatos.json"

#: Similaridade mínima (Jaccard, 0 a 1) para recusar um fato duplicado.
LIMIAR_DUPLICADO = 0.75


def _normalizar(texto):
    """Palavras do texto: minúsculas, sem acento, só letras/números."""
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", t))


def _similaridade(a, b):
    """Similaridade de Jaccard entre dois textos (0 a 1)."""
    ta, tb = _normalizar(a), _normalizar(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class Memoria:
    """Guarda fatos em JSON e busca os mais parecidos com a pergunta."""

    def __init__(self, caminho=None):
        self.caminho = Path(caminho or CAMINHO_PADRAO)

    def carregar(self):
        """Lista de fatos (dicts). Arquivo ausente ou inválido -> []."""
        try:
            with open(self.caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except Exception:
            return []
        if not isinstance(dados, list):
            return []
        return [d for d in dados
                if isinstance(d, dict) and isinstance(d.get("texto"), str)]

    def _salvar(self, fatos):
        """Gravação atômica (temp + rename). Devolve True/False."""
        try:
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.caminho.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(fatos, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.caminho)
            return True
        except Exception:
            return False

    def salvar_fato(self, texto):
        """Salva um fato. Devolve False se vazio ou duplicado."""
        texto = str(texto or "").strip()
        if not texto:
            return False
        fatos = self.carregar()
        for fato in fatos:
            if _similaridade(texto, fato["texto"]) >= LIMIAR_DUPLICADO:
                return False
        fatos.append({
            "texto": texto,
            "criado_em": datetime.now(timezone.utc).isoformat(),
        })
        return self._salvar(fatos)

    def buscar(self, pergunta, limite=3):
        """Top ``limite`` fatos mais parecidos com a pergunta."""
        pergunta = str(pergunta or "").strip()
        if not pergunta:
            return []
        pontuados = []
        for fato in self.carregar():
            nota = _similaridade(pergunta, fato["texto"])
            if nota > 0:
                pontuados.append((nota, fato["texto"]))
        pontuados.sort(key=lambda item: item[0], reverse=True)
        return [texto for _nota, texto in pontuados[:limite]]
''',

"engine/ferramentas.py": r'''"""Ferramentas de rede do agente (só biblioteca padrão)."""

import html
import re
import urllib.error
import urllib.request

#: Teto de leitura por fetch, em bytes.
TETO_BYTES = 200 * 1024

#: Timeout padrão do fetch, em segundos.
TIMEOUT = 15


def fetch_url(url, timeout=TIMEOUT, teto=TETO_BYTES):
    """Baixa uma página e devolve (True, texto) ou (False, erro).

    Só aceita http/https, timeout de 15 s e teto de 200 KB.
    O HTML vira texto simples (tags e scripts removidos).
    """
    if not isinstance(url, str) or not url.startswith(("http://",
                                                        "https://")):
        return False, "URL inválida (use http:// ou https://)"
    requisicao = urllib.request.Request(url, method="GET")
    requisicao.add_header("User-Agent", "ZeusBlueprint/1.0")
    try:
        with urllib.request.urlopen(requisicao, timeout=timeout) as resp:
            bruto = resp.read(teto + 1)
    except urllib.error.HTTPError as erro:
        return False, "HTTP %s" % erro.code
    except Exception as erro:
        return False, str(erro) or erro.__class__.__name__
    if len(bruto) > teto:
        bruto = bruto[:teto]
    texto = bruto.decode("utf-8", errors="replace")
    texto = re.sub(r"<script.*?</script>", " ", texto, flags=re.S | re.I)
    texto = re.sub(r"<style.*?</style>", " ", texto, flags=re.S | re.I)
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = html.unescape(texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return True, texto
''',

"engine/orquestrador.py": r'''"""Orquestrador: liga roteador, memória, persona e objetivo."""

#: Resposta quando nenhum provedor de LLM responde.
RESPOSTA_SEM_MODELO = ("Não consegui consultar o modelo agora (%s). "
                       "Tente de novo em instantes.")


class Orquestrador:
    """Responde perguntas usando memória + LLM, e aprende com a conversa."""

    def __init__(self, roteador, memoria, persona, objetivo):
        self.roteador = roteador
        self.memoria = memoria
        self.persona = persona
        self.objetivo = objetivo

    def _prompt_sistema(self, lembrancas):
        """Prompt do sistema: persona + objetivo + memória relevante."""
        partes = [
            "Você é %s." % self.persona,
            "Seu objetivo: %s." % self.objetivo,
            "Responda em português, de forma direta e útil.",
        ]
        if lembrancas:
            partes.append("Memória relevante:\n"
                          + "\n".join("- " + item for item in lembrancas))
        return "\n\n".join(partes)

    def responder(self, pergunta):
        """Responde: busca memória, chama o LLM, registra a conversa."""
        pergunta = str(pergunta or "").strip()
        if not pergunta:
            return "Pode repetir a pergunta?"
        lembrancas = self.memoria.buscar(pergunta, limite=3)
        mensagens = [
            {"role": "system", "content": self._prompt_sistema(lembrancas)},
            {"role": "user", "content": pergunta},
        ]
        ok, texto, _provedor = self.roteador.chamar(mensagens)
        if not ok:
            return RESPOSTA_SEM_MODELO % texto
        self.aprender(pergunta, texto)
        return texto

    def aprender(self, pergunta, resposta):
        """Guarda a troca na memória. Devolve True se salvou algo novo."""
        fato = "Pergunta: %s Resposta: %s" % (
            str(pergunta or "").strip()[:500],
            str(resposta or "").strip()[:1000],
        )
        return self.memoria.salvar_fato(fato)
''',

"config/.env.example": r'''# Chaves de API — preencha no arquivo `.env` (nunca commite chaves).
# Deixe vazia a chave do provedor que não for usar.
GROQ_API_KEY=
GEMINI_API_KEY=
NVIDIA_API_KEY=

# Modelos (opcional — os padrões já estão no código).
GROQ_MODEL=llama-3.3-70b-versatile
GEMINI_MODEL=gemini-2.0-flash
NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
''',

"config/persona.md": r'''# __NOME_EXIBICAO__

- **Identificador:** `__SLUG__`
- **Domínio:** __DOMINIO__
- **Persona:** __PERSONA__
- **Objetivo:** __OBJETIVO__

## Como age

Aja como __PERSONA__ no domínio de __DOMINIO__.
Seu objetivo é __OBJETIVO__.
Responda em português, de forma direta e útil, e use a memória
do agente para lembrar do que já foi conversado.
''',

"requirements.txt": r'''# Este projeto usa apenas a biblioteca padrão do Python 3.12.
# Não há dependências externas para instalar.
''',

"Dockerfile": r'''FROM python:3.12-slim
WORKDIR /app
COPY . /app
ENV PYTHONUNBUFFERED=1
CMD ["python", "bootstrap.py"]
''',

"bootstrap.py": r'''"""Ponto de entrada do agente __NOME_EXIBICAO__.

Carrega o ``.env`` manualmente (parser próprio, sem dependência),
monta roteador + memória + orquestrador e abre um loop REPL no
terminal. Digite ``sair`` para encerrar.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine.memoria import Memoria
from engine.orquestrador import Orquestrador
from engine.roteador_llm import Roteador

PERSONA = "__PERSONA__"
OBJETIVO = "__OBJETIVO__"
NOME = "__SLUG__"


def carregar_env(caminho=".env"):
    """Lê KEY=VALOR de um arquivo .env (sem dependência externa).

    Ignora linhas em branco e comentários (#). Valores entre aspas
    perdem as aspas. Não sobrescreve variável já definida no ambiente.
    Devolve quantas variáveis foram carregadas.
    """
    try:
        linhas = Path(caminho).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    carregadas = 0
    for linha in linhas:
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave = chave.strip()
        valor = valor.strip().strip("\"'")
        if chave and chave not in os.environ:
            os.environ[chave] = valor
            carregadas += 1
    return carregadas


def main():
    """Monta o agente e abre o REPL."""
    raiz = Path(__file__).resolve().parent
    for candidato in (raiz / "config" / ".env", raiz / ".env"):
        if candidato.exists():
            carregar_env(str(candidato))
            break
    roteador = Roteador()
    memoria = Memoria(str(raiz / "memoria" / "fatos.json"))
    agente = Orquestrador(roteador, memoria, PERSONA, OBJETIVO)
    print("Agente %s pronto. Digite 'sair' para encerrar." % NOME)
    while True:
        try:
            pergunta = input("você: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if pergunta.lower() in ("sair", "exit", "quit"):
            break
        if not pergunta:
            continue
        print("agente: %s" % agente.responder(pergunta))
    print("Até mais!")


if __name__ == "__main__":
    main()
''',

"README.md": r'''# __NOME_EXIBICAO__

Agente especializado em __DOMINIO__.

- **Persona:** __PERSONA__
- **Objetivo:** __OBJETIVO__
- **Identificador:** `__SLUG__`

## Como rodar (local)

```bash
cp config/.env.example config/.env
# edite config/.env com suas chaves
python bootstrap.py
```

Digite `sair` para encerrar.

## Como rodar (Docker)

```bash
docker build -t __SLUG__ .
docker run -it --env-file config/.env __SLUG__
```

## Variáveis de ambiente

| Variável | Para quê |
| --- | --- |
| `GROQ_API_KEY` | Chave da Groq (primeiro provedor tentado) |
| `GEMINI_API_KEY` | Chave do Gemini (segundo provedor) |
| `NVIDIA_API_KEY` | Chave da NVIDIA (terceiro provedor) |
| `GROQ_MODEL` | Modelo da Groq (opcional) |
| `GEMINI_MODEL` | Modelo do Gemini (opcional) |
| `NVIDIA_MODEL` | Modelo da NVIDIA (opcional) |

Basta configurar um provedor; os demais são tentados só se o
anterior falhar ou não tiver chave.

## Segurança

Nunca commite o arquivo `.env` nem chaves de API. As chaves vivem
só em variáveis de ambiente — nenhum segredo está no código.
''',

}  # fim de _MODELOS


# ---------------------------------------------------------------------------
# Testes offline (sem rede, sem repo)
# ---------------------------------------------------------------------------

def _testes():
    """Roda o autoteste. Devolve (passaram, total)."""
    import sys
    import tempfile
    from pathlib import Path

    total = 0
    passaram = 0

    def ok(condicao, nome):
        nonlocal total, passaram
        total += 1
        if condicao:
            passaram += 1
        else:
            print("FALHOU: %s" % nome)

    # 1. gerar_blueprint devolve exatamente os 11 arquivos esperados.
    arquivos = gerar_blueprint(
        "assistente_financas",
        "finanças pessoais",
        "assistente financeiro",
        "ajudar com orçamento",
    )
    ok(set(arquivos) == set(ARQUIVOS_ESPERADOS),
       "blueprint tem exatamente os 11 arquivos esperados")
    ok(all(isinstance(c, str) and c.strip() for c in arquivos.values()),
       "todos os arquivos têm conteúdo não vazio")

    # 2. validação passa sem erros.
    resultado = validar_blueprint(arquivos)
    ok(resultado["ok"] and resultado["erros"] == [],
       "validar_blueprint ok: %s" % (resultado["erros"],))

    # 3. cada .py compila (ast.parse).
    for caminho in sorted(arquivos):
        if not caminho.endswith(".py"):
            continue
        try:
            ast.parse(arquivos[caminho], filename=caminho)
            ok(True, "%s compila" % caminho)
        except SyntaxError as erro:
            ok(False, "%s compila (%s)" % (caminho, erro))

    # 4. nenhum marcador de código inacabado em nenhum arquivo.
    proibidos = [m for m in _MARCADORES_PROIBIDOS]
    achados = [c for c, t in arquivos.items()
               for m in proibidos if m.lower() in t.lower()]
    ok(not achados, "nenhum marcador proibido (%s)" % (achados,))

    # 5. nenhum valor parecido com segredo em nenhum arquivo.
    achados = [c for c, t in arquivos.items()
               for p in _PADROES_SEGREDO if p.search(t)]
    ok(not achados, "nenhum segredo no scaffold (%s)" % (achados,))

    # 6. sanitização do nome e ValueError.
    ok("assistente_financas" in arquivos["README.md"]
       and "assistente_financas" in arquivos["config/persona.md"],
       "slug assistente_financas aparece no README e na persona")
    outros = gerar_blueprint("Assistente Finanças!", "finanças pessoais",
                             "assistente financeiro", "ajudar com orçamento")
    ok("assistente_financas" in outros["README.md"],
       "nome com maiúsculas/espaço/acento vira assistente_financas")
    for nome_ruim in ("", "!!!", "   ", "@#$%"):
        try:
            gerar_blueprint(nome_ruim, "x", "y", "z")
            ok(False, "nome %r deveria levantar ValueError" % nome_ruim)
        except ValueError:
            ok(True, "nome %r levanta ValueError" % nome_ruim)

    # 7. persona.md, .env.example, requirements e Dockerfile.
    persona = arquivos["config/persona.md"]
    ok("finanças pessoais" in persona
       and "assistente financeiro" in persona
       and "ajudar com orçamento" in persona,
       "persona.md preenchida com domínio, persona e objetivo")
    env = arquivos["config/.env.example"]
    ok("GROQ_API_KEY=" in env and "GEMINI_API_KEY=" in env
       and "NVIDIA_API_KEY=" in env,
       ".env.example traz os nomes das variáveis")
    ok(all(not linha.split("=", 1)[1].strip()
           for linha in env.splitlines()
           if linha.strip().endswith("_KEY=") or "_KEY=" in linha
           and linha.strip().split("=", 1)[0].strip().endswith("_KEY")),
       ".env.example sem valor em variável de chave")
    ok("biblioteca padrão" in arquivos["requirements.txt"]
       and "externas" in arquivos["requirements.txt"],
       "requirements.txt explica que é só stdlib")
    docker = arquivos["Dockerfile"]
    ok("python:3.12-slim" in docker and "WORKDIR /app" in docker
       and 'CMD ["python", "bootstrap.py"]' in docker,
       "Dockerfile com python:3.12-slim, WORKDIR /app e CMD bootstrap.py")

    # 8. scaffold real no disco: importar e rodar o orquestrador.
    with tempfile.TemporaryDirectory() as tmp:
        raiz = Path(tmp)
        for caminho, conteudo in arquivos.items():
            destino = raiz / caminho
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(conteudo, encoding="utf-8")
        sys.path.insert(0, tmp)
        try:
            from engine.memoria import Memoria
            from engine.ferramentas import fetch_url
            from engine.orquestrador import Orquestrador

            class RoteadorFalso:
                """Roteador de teste: responde e registra o que recebeu."""

                def __init__(self):
                    self.ultimas_mensagens = None
                    self.chamadas = 0

                def chamar(self, mensagens):
                    self.chamadas += 1
                    self.ultimas_mensagens = mensagens
                    pergunta = mensagens[-1].get("content", "")
                    return (True, "Resposta simulada para: %s" % pergunta,
                            "falso")

            memoria = Memoria(str(raiz / "memoria" / "fatos.json"))
            roteador = RoteadorFalso()
            agente = Orquestrador(roteador, memoria,
                                  "assistente financeiro",
                                  "ajudar com orçamento")

            # 8a. primeira resposta: sem memória prévia, registra a troca.
            r1 = agente.responder("como organizo meu orçamento mensal?")
            ok(isinstance(r1, str) and "orçamento mensal" in r1,
               "responder() 1 devolve texto com a pergunta")
            ok(roteador.chamadas == 1, "roteador chamado 1 vez")
            fatos = memoria.carregar()
            ok(len(fatos) == 1
               and "orçamento mensal" in fatos[0]["texto"],
               "memória guardou 1 fato da primeira conversa")

            # 8b. segunda resposta: usa a memória da primeira.
            r2 = agente.responder("e quanto do meu orçamento mensal devo guardar?")
            ok(isinstance(r2, str) and r2,
               "responder() 2 devolve texto")
            sistema = roteador.ultimas_mensagens[0]["content"]
            ok("orçamento mensal" in sistema
               and "Memória relevante" in sistema,
               "segunda resposta recebeu a memória da primeira no prompt")
            ok(len(memoria.carregar()) == 2,
               "memória tem 2 fatos após a segunda conversa")

            # 8c. dedup por similaridade e busca top 3.
            ok(not memoria.salvar_fato(
                "Pergunta: como organizo meu orçamento mensal? "
                "Resposta: Resposta simulada para: como organizo meu "
                "orçamento mensal?"),
               "fato duplicado é recusado")
            ok(memoria.buscar("orçamento mensal", limite=3),
               "buscar() devolve fato relevante")

            # 8d. fetch_url rejeita esquema inválido sem tocar na rede.
            ok(fetch_url("ftp://exemplo.com/x") == (
                False, "URL inválida (use http:// ou https://)"),
               "fetch_url rejeita esquema não-http")

            # 8e. memória em disco é JSON válido com escrita atômica.
            ok((raiz / "memoria" / "fatos.json").exists()
               and not (raiz / "memoria" / "fatos.tmp").exists(),
               "fatos.json existe e não sobrou arquivo temporário")
        finally:
            sys.path.remove(tmp)
            for modulo in [m for m in list(sys.modules)
                           if m == "engine" or m.startswith("engine.")]:
                del sys.modules[modulo]

    return passaram, total


if __name__ == "__main__":
    _passaram, _total = _testes()
    print("%d/%d checks OK" % (_passaram, _total))
    raise SystemExit(0 if _passaram == _total else 1)
