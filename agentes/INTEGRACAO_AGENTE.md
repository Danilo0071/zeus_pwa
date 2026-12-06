# Integração do sistema de agentes autônomos no Zeus

> **NÃO aplique estas linhas ainda.** Este documento traz o código exato
> para conectar os 4 módulos da pasta `agentes/` ao fluxo principal do Zeus
> (`app.py`) e ao handler do Telegram (`bot_telegram.py`). A aplicação é um
> passo separado, com revisão do Danilo, e NÃO faz parte da PR dos agentes.
>
> Arquivos dos agentes (já na branch `muse/zeus-agente-autonomo`, sem merge):
>
> - `agentes/agente_github.py` — GitHub via API REST (ler, buscar, branch, commit, PR, backup)
> - `agentes/agente_navegador.py` — inspecionar páginas (Playwright → Selenium → urllib)
> - `agentes/agente_testes.py` — testes em sandbox + rollback
> - `agentes/orquestrador_evolucao.py` — memória + multi-LLM + proposta + trava de Telegram
> - `agentes/requirements-agentes.txt` — só opcionais (playwright/selenium/pytest)
>
> **Trava de segurança (invariante, sem exceção):** nada é commitado no
> GitHub nem aplicado em produção sem `CONFIRMAR <id>` enviado pelo
> `CHAT_ID` autorizado no Telegram. Pesquisa no GitHub, inspeção no
> navegador e testes em rascunho/sandbox são livres; o commit só acontece
> dentro de `aplicar_proposta`, que só é alcançável por
> `tratar_resposta_telegram` após `CONFIRMAR` válido.

## 0. Segredos necessários (nada muda no código)

Os agentes leem tudo de variáveis de ambiente / Streamlit Secrets. Nenhuma
chave vai para o código. No Streamlit Cloud, cadastre em **Settings →
Secrets** (além das que o Zeus já usa):

```toml
GITHUB_API_KEY = "ghp_..."        # ou GITHUB_TOKEN; usado pelo agente_github.py
TELEGRAM_BOT_TOKEN = "..."        # já usado pelo bot_telegram.py
TELEGRAM_CHAT_ID = "..."          # já usado pelo bot_telegram.py (chat autorizado)
# Opcional:
ZEUS_APP_URL = "https://zeuspwa-fmt3t7spxp56vcqcpomu9k.streamlit.app/"
```

`requests` já está no `requirements.txt` do repo — nenhuma dependência nova
obrigatória. `playwright` / `selenium` / `pytest` são opcionais (ver
`agentes/requirements-agentes.txt`).

## 1. Conexão no `app.py` — importar e instanciar o orquestrador

### 1a. Âncora

Imediatamente **após** o bloco `try/except` do `auto_aprendizado`
(que termina com `ZEUS_AUTO_OK = False`), **antes** de
`def _zf_auto_contexto(prompt_texto: str) -> str:`.

### 1b. Linhas exatas (colar após o bloco do auto_aprendizado)

```python
# ============================================================
# Agentes autônomos (pasta agentes/): GitHub + navegador +
# testes em sandbox + orquestrador com trava de Telegram.
# O orquestrador NUNCA commita sem CONFIRMAR <id> no Telegram.
# Padrão igual ao do auto_aprendizado: import tolerante, flag
# ZEUS_AGENTES_OK, e nenhuma função aqui levanta erro para o app.
# ============================================================
try:
    import sys as _sys_agentes
    import os as _os_agentes
    _AGENTES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _AGENTES_DIR not in _sys_agentes.path:
        _sys_agentes.path.insert(0, _AGENTES_DIR)
    from orquestrador_evolucao import OrquestradorEvolucao as _OrquestradorEvolucao
    from agente_github import GitHubClient as _GitHubClient
    ZEUS_AGENTES_OK = True
except Exception:
    _OrquestradorEvolucao = None
    _GitHubClient = None
    ZEUS_AGENTES_OK = False


def _zf_agentes_segredo(nome: str) -> str:
    """Lê um segredo de st.secrets (Streamlit Cloud) ou do ambiente. Nunca loga."""
    try:
        _v = st.secrets.get(nome)
        if _v:
            return str(_v).strip()
    except Exception:
        pass
    return str(os.environ.get(nome, "") or "").strip()


def _zf_agentes_llm(prompt: str, papel: str):
    """Adapta get_llm_response para o llm_fn(prompt, papel) do orquestrador.

    Retorna a tupla (ok, texto, provedor, erros) — o orquestrador aceita
    esse formato e extrai o texto. Nunca levanta erro.
    """
    try:
        return get_llm_response(
            st.session_state.session_id, prompt, "auto",
            system=("Você é um agente de evolução do chatbot Zeus. "
                    "Papel nesta chamada: %s. Responda SOMENTE com o JSON pedido." % papel),
            use_history=False,
        )
    except Exception as _e:
        return (False, "", "", [str(_e)])


def _zf_agentes_orquestrador():
    """Cria (e guarda em cache na sessão) o OrquestradorEvolucao. None se indisponível."""
    if not ZEUS_AGENTES_OK:
        return None
    _orc = st.session_state.get("_zf_orquestrador_evolucao")
    if _orc is not None:
        return _orc
    try:
        _token_gh = _zf_agentes_segredo("GITHUB_API_KEY") or _zf_agentes_segredo("GITHUB_TOKEN")
        _orc = _OrquestradorEvolucao(
            github_client=_GitHubClient(repo="Danilo0071/zeus_pwa", token=_token_gh or None),
            llm_fn=_zf_agentes_llm,
            ler_memoria=lambda: zf_mem_ler(),
            chat_id_autorizado=_zf_agentes_segredo("TELEGRAM_CHAT_ID") or None,
            token_telegram=_zf_agentes_segredo("TELEGRAM_BOT_TOKEN") or None,
            caminho_estado=os.path.join(_AGENTES_DIR, "propostas.json"),
        )
    except Exception:
        return None
    st.session_state["_zf_orquestrador_evolucao"] = _orc
    return _orc


def _zf_agentes_evoluir(tema: str) -> str:
    """Comando 'zeus evoluir <tema>': prepara a proposta e pede confirmação no Telegram.

    Pesquisa no GitHub, inspeciona o navegador e valida em sandbox — tudo em
    rascunho. NÃO commita nada: o commit só acontece após CONFIRMAR <id>.
    Pode demorar de 10 a 60 segundos (leituras + navegador + testes).
    """
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis: pasta agentes/ não encontrada ou import falhou."
    try:
        _prop = _orc.preparar_proposta(tema)
    except Exception as _e:
        return "❌ Falha ao preparar a proposta de evolução: %s" % _e
    if not isinstance(_prop, dict) or not _prop.get("id"):
        return "❌ O orquestrador não devolveu uma proposta válida."
    if _prop.get("status") == "falhou":
        return ("❌ Proposta %s nasceu com falha e NÃO foi enviada ao Telegram.\nMotivo: %s"
                % (_prop.get("id"), _prop.get("motivo", "")))
    _enviou = False
    try:
        _enviou = bool(_orc.enviar_para_confirmacao(_prop))
    except Exception:
        _enviou = False
    if not _enviou:
        return ("⚠️ Proposta %s preparada, mas o Telegram não confirmou o envio. "
                "Confira o token/chat e tente de novo." % _prop.get("id"))
    return ("🤖 Proposta de evolução %s pronta e enviada ao seu Telegram.\n"
            "Título: %s\nArquivos: %s\n"
            "Responda no Telegram com CONFIRMAR %s para aplicar, ou CANCELAR %s para descartar."
            % (_prop.get("id"), _prop.get("titulo", ""),
               ", ".join(a.get("path", "") for a in (_prop.get("arquivos") or [])),
               _prop.get("id"), _prop.get("id")))


def _zf_agentes_propostas() -> str:
    """Comando 'zeus propostas': lista as propostas pendentes no Telegram."""
    _orc = _zf_agentes_orquestrador()
    if _orc is None:
        return "❌ Agentes autônomos indisponíveis."
    try:
        _lista = _orc.listar_propostas(status="pendente") or []
    except Exception as _e:
        return "❌ Falha ao listar propostas: %s" % _e
    if not _lista:
        return "📋 Nenhuma proposta de evolução pendente no momento."
    _linhas = ["📋 Propostas pendentes de confirmação no Telegram:"]
    for _p in _lista:
        _linhas.append("• %s — %s (arquivos: %s)"
                       % (_p.get("id"), _p.get("titulo", ""),
                          ", ".join(a.get("path", "") for a in (_p.get("arquivos") or []))))
    _linhas.append("Responda no Telegram com CONFIRMAR <id> ou CANCELAR <id>.")
    return "\n".join(_linhas)
```

### 1c. Comandos no chat — âncora em `processar_prompt`

Dentro de `processar_prompt(prompt)`, **dentro** do bloco
`if ZEUS_AUTO_OK:`, **imediatamente após** o ramo do `zeus estudar`
(o `if _m_estudo and _m_estudo.group(1).strip(): ... return resposta`),
colar:

```python
        _m_evoluir = re.match(r"(?i)^(?:zeus[,:]?\s*)?evoluir\s+(.+)$", (prompt or "").strip())
        if _m_evoluir and _m_evoluir.group(1).strip():
            sid = st.session_state.session_id
            resposta = _zf_agentes_evoluir(_m_evoluir.group(1).strip())
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🤖 Proposta de evolução preparada"
            return resposta
        _txt_evo = (prompt or "").strip().lower()
        if _txt_evo in ("zeus propostas", "propostas", "listar propostas"):
            sid = st.session_state.session_id
            resposta = _zf_agentes_propostas()
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "🤖 Propostas listadas"
            return resposta
```

### 1d. Como usar (depois de aplicado)

- No chat do Zeus: `zeus evoluir <tema>` — ex.: `zeus evoluir corrigir o avatar que trava no celular`.
  O Zeus pesquisa o GitHub, inspeciona o app no navegador, valida o
  rascunho em sandbox e manda a proposta no Telegram.
- `zeus propostas` — lista as pendentes.
- No Telegram, responda `CONFIRMAR <id>` (aplica + testa + notifica) ou
  `CANCELAR <id>` (descarta, nada é aplicado).

### 1e. Limitações conhecidas (não são bugs, são decisões)

- `propostas.json` fica em `agentes/propostas.json`, no disco do app. No
  Streamlit Cloud o disco é efêmero: num redeploy, propostas pendentes
  são perdidas (as já aplicadas ficam no GitHub, no histórico). Evolução
  futura: sincronizar `propostas.json` com o B2 (mesma chave de memória).
- `zeus evoluir` roda de forma síncrona dentro do `processar_prompt` e
  pode levar de 10 a 60 segundos. É um comando sob demanda, não um ciclo
  automático — não há loop em segundo plano propondo mudanças sozinho.
- `pytest` **não** está instalado no ambiente atual do Streamlit; os
  testes gerados devem ser em estilo `unittest.TestCase` (o prompt do
  especialista já exige isso) — com `pytest` instalado, funções soltas
  `def test_...` também passam a funcionar.

## 2. Conexão no `bot_telegram.py` — tratar CONFIRMAR/CANCELAR

### 2a. Âncora do helper

Imediatamente **após** `enviar_telegram_longo` (que termina por volta da
linha 3160), **antes** do comentário `# ================= LOTE DE META`.

### 2b. Linhas exatas do helper (colar após `enviar_telegram_longo`)

```python
# ================= AGENTES AUTÔNOMOS — CONFIRMAR/CANCELAR (trava de segurança) ====
def _tg_agentes_confirmacao(texto: str, chat_id: str) -> str:
    """Trata CONFIRMAR <id> / CANCELAR <id> do Telegram via orquestrador.

    Só o CHAT_ID autorizado decide (o orquestrador ignora qualquer outro
    chat). CONFIRMAR executa aplicar_proposta (branch + commit + testes
    pós-alteração + rollback automático se falhar) e o próprio orquestrador
    envia a notificação detalhada do resultado; aqui volta só um resumo.
    Nunca levanta erro para o loop do Telegram.
    """
    try:
        import sys as _sys_tg
        _dir_tg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
        if _dir_tg not in _sys_tg.path:
            _sys_tg.path.insert(0, _dir_tg)
        from orquestrador_evolucao import OrquestradorEvolucao
        _orc = OrquestradorEvolucao()  # lê TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID do ambiente
        _res = _orc.tratar_resposta_telegram(texto, chat_id)
    except Exception as _e:
        return "❌ Falha ao processar a confirmação dos agentes: %s" % _e
    _pid = _res.get("proposta_id") or "?"
    _acao = _res.get("acao")
    if _acao == "confirmada" and _res.get("ok"):
        return ("✅ Proposta %s confirmada e aplicada. "
                "O resultado detalhado (arquivos, branch e testes) chegou/chega em seguida." % _pid)
    if _acao == "confirmada":
        return ("⚠️ Confirmação da proposta %s recebida, mas a aplicação falhou: %s"
                % (_pid, _res.get("erro") or "erro desconhecido"))
    if _acao == "cancelada":
        return "🚫 Proposta %s cancelada. Nada foi aplicado." % _pid
    return ("ℹ️ Não apliquei nada: %s"
            % (_res.get("erro") or "comando não reconhecido ou chat não autorizado."))
```

### 2c. Âncora do despacho — dentro de `tratar_update`

Em `tratar_update(att)`, **antes** do `else:` final
(`else: resp = gerar_resposta(texto)`), colar este `elif`:

```python
    elif re.match(r"(?i)^(confirmar|cancelar)\s+\S+\s*$", texto_lower):
        resp = _tg_agentes_confirmacao(texto, chat_id)
```

> `re` já é importado no topo de `bot_telegram.py`. Nenhuma outra linha
> de `tratar_update` muda. O filtro de `chat_id != TG_CHAT_ID` que já
> existe no início de `tratar_update` continua valendo, e o orquestrador
> valida o chat autorizado uma segunda vez dentro de
> `tratar_resposta_telegram`.

### 2d. Fluxo completo (depois de aplicado)

1. Danilo escreve `zeus evoluir <tema>` no app → proposta nasce
   `pendente` em `agentes/propostas.json` e chega no Telegram com ID,
   arquivos, evidências de navegador/testes e o que muda.
2. Danilo responde no Telegram `CONFIRMAR EV-...` → o bot chama
   `_tg_agentes_confirmacao` → `tratar_resposta_telegram` valida o chat →
   `aplicar_proposta` cria a branch `zeus-evolucao/EV-...`, faz backup,
   commita, roda os testes pós-alteração; se falhar, faz rollback
   automático e notifica; se passar, notifica o sucesso com a branch.
3. `CANCELAR EV-...` → proposta marcada `cancelada`, nada é aplicado.
4. Qualquer outra mensagem ou outro chat → `ignorada`, nada acontece.

## 3. Checklist de validação (rodar antes de aplicar no app/bot)

```bash
cd <repo>/agentes
python3 -m py_compile agente_github.py agente_navegador.py agente_testes.py orquestrador_evolucao.py
python3 agente_github.py      # 8/8 com mocks
python3 agente_navegador.py   # 10/10 com mocks
python3 agente_testes.py      # 11/11 com mocks
python3 orquestrador_evolucao.py  # 6/6 com mocks (inclui rollback)
```

Depois de colar as linhas no `app.py` e no `bot_telegram.py`:

```bash
python3 -m py_compile app.py bot_telegram.py
```

E um teste de fumaça sem rede: no Telegram, envie `CONFIRMAR EV-INEXISTENTE`
— a resposta deve ser `ℹ️ Não apliquei nada: proposta não encontrada.`
(provando que a trava rejeita IDs desconhecidos sem tocar no GitHub).
