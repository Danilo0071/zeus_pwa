# Integração da acessibilidade no Zeus

> **NÃO aplique estas linhas ainda.** Este documento traz o código exato
> para conectar os 3 módulos novos da pasta `agentes/` ao fluxo principal
> do Zeus (`app.py`) e ao handler do Telegram (`bot_telegram.py`).
> A aplicação é um passo separado, com revisão do Danilo, e NÃO faz parte
> da PR destes módulos.
>
> Arquivos novos (já na branch `muse/zeus-acessibilidade`, sem merge):
>
> - `agentes/zeus_acessibilidade.py` — respostas claras, versão simples, resumos, mensagens de Telegram e checagem de legibilidade
> - `agentes/zeus_resiliencia.py` — erro amigável, anti-invenção, retry com backoff, fallback e registro de falha
> - `agentes/zeus_paginas_acessiveis.py` — auditoria e correção aditiva de HTML (lang, title, landmarks, aria-label, alt, foco, movimento reduzido, contraste)
> - `agentes/orquestrador_evolucao.py` — atualizado (ver §0.1): mensagem de confirmação formatada, retry, erro amigável e teste de acessibilidade junto de cada proposta que toca resposta, página ou Telegram
> - `agentes/requirements-agentes.txt` — **NÃO muda**: os 3 módulos novos usam só a stdlib.
>
> **Trava de segurança (invariante, sem exceção):** nada é commitado no
> GitHub nem aplicado em produção sem `CONFIRMAR <id>` enviado pelo
> `CHAT_ID` autorizado no Telegram. Esta PR **não toca** na trava:
> `tratar_resposta_telegram` continua só aceitando CONFIRMAR/CANCELAR do
> chat autorizado, `aplicar_proposta` continua só alcançável após
> CONFIRMAR, com branch + backup + commit + testes pós + rollback
> automático. `propostas.json` e o formato das propostas não mudaram.
> `app.py`, `bot_telegram.py` e `zeus_avatar.html` **não foram tocados**
> — só este documento descreve como conectá-los.

## 0. O que foi incrementado e por que eleva o nível do Zeus

| Recurso | Por que eleva o nível |
|---|---|
| `zeus_acessibilidade.formatar_resposta_clara` | Toda resposta longa passa a começar com um resumo de 1–2 linhas e detalhes em frases curtas — quem lê com dificuldade, usa leitor de tela ou lê no celular entende o essencial sem rolar um bloco corrido. |
| `zeus_acessibilidade.versao_simples` | Reescreve jargão técnico ("repositório", "deploy", "branch") em palavras comuns sem mudar o sentido — o Zeus deixa de falar como manual de programador. |
| `zeus_acessibilidade.resumir_texto` | Resumo extrativo (resumo + pontos + próxima ação) sem inventar frases — o usuário pede `zeus resumo <texto>` e recebe só o essencial. |
| `zeus_acessibilidade.formatar_mensagem_telegram` | Mensagens do Telegram em texto puro, sem Markdown que quebra a leitura, respeitando o limite de caracteres e cortando os detalhes (nunca título nem ação) com `[continua...]`. |
| `zeus_acessibilidade.texto_ajuda` | Lista fixa dos 7 comandos do dia a dia, um por linha — o usuário descobre o que o Zeus faz sem adivinhar. |
| `zeus_acessibilidade.checar_legibilidade` | Nota de 0–100 com problemas e sugestões (frase longa, texto corrido, jargão, falta de ação) — o Zeus passa a medir se está sendo claro, em vez de achar que está. |
| `zeus_resiliencia.erro_amigavel` | Erro técnico cru vira "O que aconteceu / O que já foi tentado / Próximo passo", com segredos higienizados — o usuário entende o que houve e o que fazer, sem ver traceback nem token. |
| `zeus_resiliencia.verificar_afirmacao` + `responder_sem_inventar` | O Zeus verifica se a informação está na memória/fontes antes de afirmar e, quando não sabe, diz que não sabe e o que falta — menos resposta inventada. |
| `zeus_resiliencia.tentar_com_retry` + `executar_com_fallback` | Falha transitória de rede (Telegram, GitHub) é tentada de novo com espera crescente, e provedores/fontes têm plano B — menos "não consegui" por instabilidade passageira. |
| `zeus_resiliencia.registrar_falha` + `formatar_log_falha` | Toda falha fica registrada com onde/causa/ação, sem segredo — dá para investigar depois em vez de perder o erro. |
| `zeus_paginas_acessiveis.auditar_html` | Audita a página do avatar (`zeus_avatar.html`) e qualquer HTML do Zeus: lang, title, hierarquia de títulos, landmark main, botões sem nome, inputs sem rótulo, imagens sem alt, foco visível, movimento reduzido e contraste — com nota e sugestão por problema. |
| `zeus_paginas_acessiveis.corrigir_html` | Só correções aditivas (nunca remove conteúdo) e idempotente — a página fica mais acessível sem risco de quebrar o que já funciona. |
| Orquestrador: confirmação formatada | A mensagem de `CONFIRMAR/CANCELAR` no Telegram agora é título + resumo (ID, título, arquivos) + detalhes + ação, sem perder nenhuma informação obrigatória — a decisão fica legível antes de ser tomada. |
| Orquestrador: retry no Telegram e no GitHub | Envio ao Telegram e leituras no GitHub usam `tentar_com_retry` (3 tentativas, backoff) — falha transitória não derruba a proposta. |
| Orquestrador: teste de acessibilidade por proposta | Mudança que toca resposta, página ou Telegram (`*.html`, `app.py`, `bot_telegram.py`, ou tema com essas palavras) ganha um `test_acessibilidade_<id>.py` junto e uma auditoria em `evidencias["acessibilidade"]`; se o teste falhar na validação do rascunho, a proposta nasce `"falhou"` como qualquer outro teste. |
| Orquestrador: erros amigáveis | Erros de `preparar_proposta`/`aplicar_proposta` (LLM, commit, testes pós) voltam no formato amigável, sem traceback e sem segredo. |

## 0.1. O que mudou no orquestrador (resumo)

- `__init__`: novos parâmetros opcionais `acessibilidade`, `resiliencia`,
  `paginas` (módulos injetáveis; `None` tenta importar os irmãos com o
  mesmo padrão tolerante de `_tentar_instanciar_irmao`) e `dormir`
  (função de espera do retry; `time.sleep` por padrão, injetável nos
  testes). Sem os módulos, o comportamento anterior é preservado.
- Novos métodos: `_erro_amigavel`, `_tentar_com_retry`,
  `_toca_acessibilidade`, `_gerar_teste_acessibilidade`,
  `_auditar_acessibilidade_proposta`.
- `_ler_arquivo_github`: leitura com retry (3 tentativas, backoff 0,5 s).
- `preparar_proposta`: erro do LLM vira motivo amigável; passo (c2) gera
  o teste de acessibilidade e a evidência `evidencias["acessibilidade"]`.
- `enviar_para_confirmacao`: mensagem formatada com
  `formatar_mensagem_telegram` + envio com retry (3 tentativas).
- `aplicar_proposta` / `_falhar_aplicacao`: erros amigáveis na falha de
  aplicação e no rollback.
- Testes `__main__`: 10/10 (os 6/6 antigos + 4 novos: mensagem formatada
  com ID + CONFIRMAR/CANCELAR; proposta `.html` ganha teste de
  acessibilidade; erro amigável sem traceback; retry acerta na 2ª
  tentativa).
- **Não mudou:** `tratar_resposta_telegram` (trava), `aplicar_proposta`
  (só após CONFIRMAR, com rollback), `propostas.json`, formato da proposta.

Detalhe de implementação do teste gerado: no sandbox do agente de testes
os módulos de acessibilidade não estão presentes, então o teste usa
verificações leves embutidas (regex: lang, title, botão com nome,
imagem com alt, frase com mais de 25 palavras) e só pula quando não há
HTML-alvo legível. No repo — onde `agentes/zeus_paginas_acessiveis.py` e
`agentes/zeus_acessibilidade.py` estão ao lado do teste — a auditoria
completa roda (sem problemas de severidade alta, nota ≥ 50). A auditoria
"de verdade" da proposta acontece em `preparar_proposta` e fica em
`evidencias["acessibilidade"]` (nota/problemas quando o HTML-alvo pôde
ser lido no GitHub).

## 1. Conexão no `app.py` — importar e instanciar a acessibilidade

### 1a. Âncora

Imediatamente **após** o bloco `try/except` do `auto_aprendizado`
(que termina com `ZEUS_AUTO_OK = False`, linha 199 no `app.py` atual de
11.315 linhas), **antes** de
`def _zf_auto_contexto(prompt_texto: str) -> str:` (linha 202).

### 1b. Linhas exatas (colar após o bloco do auto_aprendizado)

```python
# ============================================================
# Acessibilidade (pasta agentes/): respostas claras, versão
# simples, resumos, ajuda e legibilidade — zeus_acessibilidade.py;
# erros amigáveis e retry — zeus_resiliencia.py.
# Padrão igual ao do auto_aprendizado: import tolerante, flag
# ZEUS_ACESSIBILIDADE_OK, e nenhuma função aqui levanta erro para o app.
# ============================================================
try:
    import sys as _sys_acess
    import os as _os_acess
    _ACESS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _ACESS_DIR not in _sys_acess.path:
        _sys_acess.path.insert(0, _ACESS_DIR)
    from zeus_acessibilidade import (
        formatar_resposta_clara as _acess_formatar_resposta_clara,
        versao_simples as _acess_versao_simples,
        resumir_texto as _acess_resumir_texto,
        texto_ajuda as _acess_texto_ajuda,
        checar_legibilidade as _acess_checar_legibilidade,
    )
    from zeus_resiliencia import erro_amigavel as _acess_erro_amigavel
    ZEUS_ACESSIBILIDADE_OK = True
except Exception:
    _acess_formatar_resposta_clara = None
    _acess_versao_simples = None
    _acess_resumir_texto = None
    _acess_texto_ajuda = None
    _acess_checar_legibilidade = None
    _acess_erro_amigavel = None
    ZEUS_ACESSIBILIDADE_OK = False


def _zf_acess_resumo(texto: str) -> str:
    """Comando 'zeus resumo <texto>': resumo + pontos + próxima ação.

    Sem o módulo, devolve aviso. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ Recurso de resumo indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        _r = _acess_resumir_texto(texto or "")
    except Exception:
        return "❌ Não consegui resumir esse texto."
    if not _r.get("resumo"):
        return "❌ Não há texto suficiente para resumir."
    _linhas = ["Resumo: %s" % _r["resumo"]]
    for _p in (_r.get("pontos") or []):
        _linhas.append("• %s" % _p)
    if _r.get("acao"):
        _linhas.append("Próximo passo: %s" % _r["acao"])
    return "\n".join(_linhas)


def _zf_acess_simples(texto: str) -> str:
    """Reescreve um texto em linguagem simples (sem jargão, frases curtas).

    Sem o módulo, devolve o texto como está. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK or not (texto or "").strip():
        return texto or ""
    try:
        return _acess_versao_simples(texto)
    except Exception:
        return texto


def _zf_acess_ajuda() -> str:
    """Comando 'zeus ajuda': lista os 7 comandos do dia a dia."""
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ Ajuda indisponível: pasta agentes/ não encontrada ou import falhou."
    try:
        return _acess_texto_ajuda()
    except Exception:
        return "❌ Não consegui mostrar a ajuda agora."


def _zf_acess_formatar(resposta: str) -> str:
    """Formata a resposta final do Zeus (resumo + detalhes).

    Textos curtos (até 400 caracteres) voltam como estão. Sem o módulo,
    devolve a resposta como está. Nunca levanta erro.
    """
    if not ZEUS_ACESSIBILIDADE_OK or not (resposta or "").strip():
        return resposta
    if len(resposta) <= 400:
        return resposta
    try:
        return _acess_formatar_resposta_clara(resposta)
    except Exception:
        return resposta


def _zf_acess_erro(o_que_aconteceu: str, tentado=None, proximo_passo: str = "",
                   detalhe_tecnico: str = "") -> str:
    """Monta um erro amigável (o que aconteceu / tentado / próximo passo).

    Sem o módulo, devolve "❌ <o que aconteceu>". Nunca levanta erro e
    nunca inclui segredo (o módulo higieniza o detalhe técnico).
    """
    if not ZEUS_ACESSIBILIDADE_OK:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")
    try:
        return _acess_erro_amigavel(o_que_aconteceu, tentado=tentado,
                                    proximo_passo=proximo_passo,
                                    detalhe_tecnico=detalhe_tecnico)
    except Exception:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")
```

### 1c. Comandos no chat — âncora em `processar_prompt`

Dentro de `processar_prompt(prompt)`, **dentro** do bloco
`if ZEUS_AUTO_OK:`, **imediatamente após** o ramo do `zeus estudar`
(o `if _m_estudo and _m_estudo.group(1).strip(): ... return resposta`,
linhas 5628–5639 no `app.py` atual), colar:

```python
        _m_resumo = re.match(r"(?i)^(?:zeus[,:]?\s*)?resumo\s+(.+)$", (prompt or "").strip())
        if _m_resumo and _m_resumo.group(1).strip():
            sid = st.session_state.session_id
            resposta = _zf_acess_resumo(_m_resumo.group(1).strip())
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "📝 Resumo gerado"
            return resposta
        _txt_acess = (prompt or "").strip().lower()
        if _txt_acess in ("zeus versao simples", "zeus versão simples", "versao simples", "versão simples"):
            sid = st.session_state.session_id
            _ultima = ""
            for _m in reversed(st.session_state.messages or []):
                if _m.get("role") == "assistant" and (_m.get("content") or "").strip():
                    _ultima = _m["content"]
                    break
            if not _ultima:
                resposta = "Ainda não há uma resposta para simplificar. Pergunte algo ao Zeus primeiro."
            else:
                resposta = _zf_acess_simples(_ultima)
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "📝 Versão simples gerada"
            return resposta
        if _txt_acess in ("zeus ajuda", "ajuda", "zeus comandos", "comandos"):
            sid = st.session_state.session_id
            resposta = _zf_acess_ajuda()
            st.session_state.messages.append({"role": "user", "content": prompt})
            add_message(sid, "user", prompt)
            st.session_state.messages.append({"role": "assistant", "content": resposta})
            add_message(sid, "assistant", resposta)
            st.session_state.last_info = "📝 Ajuda mostrada"
            return resposta
```

> `re` já é importado no topo do `app.py`. Os comandos ficam dentro de
> `if ZEUS_AUTO_OK:` junto com `zeus estudar` porque usam o mesmo padrão
> de atalho (não passam pela LLM normal) — mas **não dependem** do
> auto_aprendizado: se `ZEUS_ACESSIBILIDADE_OK` for `False`, os helpers
> devolvem aviso em vez de quebrar.

#### Comportamento exato de `zeus versao simples`

- **Não recebe texto.** Ele reescreve a **última resposta do assistente**
  (o último `{"role": "assistant"}` de `st.session_state.messages` com
  conteúdo não vazio), aplicando `versao_simples` (jargão → palavras
  comuns, frases longas → frases curtas).
- Se ainda não houver nenhuma resposta do assistente na conversa, devolve:
  `"Ainda não há uma resposta para simplificar. Pergunte algo ao Zeus primeiro."`
- A versão simples é devolvida como uma **nova** resposta do assistente
  (anexada ao histórico); a resposta original **não** é apagada nem
  reescrita no histórico.
- Exemplo: Zeus responde algo técnico → Danilo escreve `zeus versao simples`
  → recebe a mesma resposta em linguagem simples.

### 1d. Formatar as respostas do Zeus — âncora no fim de `processar_prompt`

No fim de `processar_prompt`, **imediatamente após**
`resposta = _processar_prompt_original(prompt)` e **antes** do
`return resposta` final, colar:

```python
    resposta = _zf_acess_formatar(resposta)
```

Isso formata o caminho normal de chat (resposta longa vira resumo +
detalhes). Os ramos de comando (`aprenda`, `estudar`, `resumo`,
`versao simples`, `ajuda`, `evoluir`, `propostas`) já devolvem textos
curtos e estruturados e **não** passam por `_zf_acess_formatar`.

### 1e. Erros amigáveis — onde trocar o erro cru

Nos `except` que hoje devolvem erro técnico cru ao usuário, trocar o
`return f"❌ ...: {e}"` por `_zf_acess_erro(...)`. Exemplo exato, em
`_zf_memoria_rotina` (o `except Exception as e:` que hoje retorna
`f"❌ Falha na rotina de aprendizado: {e}"`):

```python
    except Exception as e:
        return _zf_acess_erro(
            "Não consegui rodar a rotina de aprendizado.",
            tentado=["leitura da memória", "chamada ao LLM"],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' para ver os comandos.",
            detalhe_tecnico=str(e),
        )
```

Aplicar o mesmo padrão aos demais `except ...: return f"❌ Falha ...: {e}"`
que devolvem texto ao usuário (rotina, consolidação, aprendizado por
memória). Erros que só vão para log interno não precisam mudar.

### 1f. Como usar (depois de aplicado)

- No chat do Zeus: `zeus resumo <texto>` — ex.:
  `zeus resumo O Zeus aprendeu 12 fatos novos ontem. A memória agora tem 340 fatos...`
  → devolve resumo + pontos + próximo passo.
- `zeus versao simples` — reescreve a última resposta em linguagem simples.
- `zeus ajuda` — lista os 7 comandos (`zeus aprender`, `zeus estudar`,
  `zeus evoluir`, `zeus propostas`, `zeus resumo`, `zeus versao simples`,
  `zeus ajuda`).
- Respostas longas do chat passam a vir com resumo no começo; erros passam
  a vir no formato "O que aconteceu / O que já foi tentado / Próximo passo".

### 1g. Limitações conhecidas (não são bugs, são decisões)

- `versao_simples` e `resumir_texto` são baseados em regras (dicionário de
  jargão + divisão de frases), sem LLM: não inventam conteúdo, mas também
  não entendem contexto — um termo fora do dicionário passa como está.
- `checar_legibilidade` é heurística (tamanho de frase, jargão, falta de
  ação): não substitui teste com leitor de tela nem revisão humana.
- `formatar_resposta_clara` só atua no caminho normal de chat; comandos
  que devolvem textos curtos não são reformatados.
- `zeus versao simples` olha só a última resposta do assistente na
  sessão atual do Streamlit; se a página for recarregada, o histórico
  recomeça (mesmo comportamento das demais mensagens da sessão).

## 2. Conexão no `bot_telegram.py` — formatar as mensagens

### 2a. Âncora do helper

Imediatamente **após** `enviar_telegram_longo` (que termina por volta da
linha 3160, conforme `INTEGRACAO_AGENTE.md`), **antes** do comentário
`# ================= LOTE DE META`.

### 2b. Linhas exatas do helper (colar após `enviar_telegram_longo`)

```python
# ================= ACESSIBILIDADE — mensagens claras no Telegram ====
try:
    import sys as _sys_tg_acess
    _dir_tg_acess = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agentes")
    if _dir_tg_acess not in _sys_tg_acess.path:
        _sys_tg_acess.path.insert(0, _dir_tg_acess)
    from zeus_acessibilidade import (
        formatar_mensagem_telegram as _tg_formatar_mensagem,
        formatar_resposta_clara as _tg_formatar_resposta,
    )
    from zeus_resiliencia import erro_amigavel as _tg_erro_amigavel
    _TG_ACESS_OK = True
except Exception:
    _tg_formatar_mensagem = None
    _tg_formatar_resposta = None
    _tg_erro_amigavel = None
    _TG_ACESS_OK = False


def _tg_acess_enviar(chat_id: str, titulo: str, resumo: str,
                     detalhes: str = "", acao: str = "") -> bool:
    """Envia uma mensagem estruturada e legível ao Telegram.

    Formata com formatar_mensagem_telegram (título + resumo + detalhes +
    ação, em texto puro, respeitando 4000 caracteres) e envia com
    enviar_telegram_longo. Sem o módulo, envia o texto simples montado
    na mão. Nunca levanta erro para o loop do Telegram.
    """
    try:
        if _TG_ACESS_OK:
            _msg = _tg_formatar_mensagem(titulo, resumo, detalhes, acao)
        else:
            _partes = [titulo, "", resumo]
            if detalhes:
                _partes += ["", detalhes]
            if acao:
                _partes += ["", acao]
            _msg = "\n".join(_partes)
        return bool(enviar_telegram_longo(_msg, chat_id=chat_id))
    except Exception:
        return False


def _tg_acess_resposta(resp: str) -> str:
    """Formata a resposta do bot para leitura fácil (resumo + detalhes).

    Textos curtos (até 400 caracteres) voltam como estão. Sem o módulo,
    devolve a resposta como está. Nunca levanta erro.
    """
    if not _TG_ACESS_OK or not (resp or "").strip() or len(resp) <= 400:
        return resp
    try:
        return _tg_formatar_resposta(resp)
    except Exception:
        return resp


def _tg_acess_erro(o_que_aconteceu: str, tentado=None, proximo_passo: str = "",
                   detalhe_tecnico: str = "") -> str:
    """Monta um erro amigável para o usuário do Telegram. Nunca levanta erro."""
    if not _TG_ACESS_OK:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")
    try:
        return _tg_erro_amigavel(o_que_aconteceu, tentado=tentado,
                                 proximo_passo=proximo_passo,
                                 detalhe_tecnico=detalhe_tecnico)
    except Exception:
        return "❌ %s" % (o_que_aconteceu or "Algo não saiu como esperado.")
```

### 2c. Âncora do despacho — dentro de `tratar_update`

Em `tratar_update(att)`, **após** o bloco `if/elif/else` que define `resp`
(o `else: resp = gerar_resposta(texto)` final) e **antes** do envio de
`resp` ao Telegram, colar:

```python
    resp = _tg_acess_resposta(resp)
```

Respostas longas do bot passam a chegar no Telegram com resumo no começo
e detalhes em frases curtas; respostas curtas e os textos de confirmação
(`_tg_agentes_confirmacao`, que já são curtos e estruturados) não mudam.

Onde hoje um `except` de `tratar_update` (ou de um handler chamado por
ele) devolve erro técnico cru ao usuário, trocar o texto por
`_tg_acess_erro(...)`, no mesmo padrão do §1e — por exemplo:

```python
    except Exception as e:
        resp = _tg_acess_erro(
            "Não consegui processar sua mensagem.",
            tentado=["leitura da mensagem", "geração da resposta"],
            proximo_passo="Tente de novo em instantes, ou escreva 'zeus ajuda' no app para ver os comandos.",
            detalhe_tecnico=str(e),
        )
```

### 2d. Fluxo completo (depois de aplicado)

1. Danilo escreve `zeus resumo <texto>` ou `zeus versao simples` ou
   `zeus ajuda` no app → resposta formatada e legível, sem passar pela LLM.
2. Respostas longas do chat e do Telegram chegam com resumo + detalhes.
3. Erros passam a dizer o que aconteceu, o que já foi tentado e o próximo
   passo — sem traceback e sem segredo.
4. A trava de confirmação não muda: propostas de evolução continuam
   chegando no Telegram com a mensagem formatada (título + resumo + detalhes
   + ação) e só são aplicadas com `CONFIRMAR <id>` do chat autorizado.

## 3. Checklist de validação (rodar antes de aplicar no app/bot)

```bash
cd <repo>/agentes
python3 -m py_compile zeus_acessibilidade.py zeus_resiliencia.py zeus_paginas_acessiveis.py orquestrador_evolucao.py
python3 zeus_acessibilidade.py        # 24/24
python3 zeus_resiliencia.py           # 44/44
python3 zeus_paginas_acessiveis.py    # 27/27
python3 orquestrador_evolucao.py      # 10/10 (inclui os 6/6 antigos + 4 novos)
```

Depois de colar as linhas no `app.py` e no `bot_telegram.py`:

```bash
python3 -m py_compile app.py bot_telegram.py
```

E um teste de fumaça sem rede: no Telegram, envie `CONFIRMAR EV-INEXISTENTE`
— a resposta deve ser `ℹ️ Não apliquei nada: proposta não encontrada.`
(provando que a trava rejeita IDs desconhecidos sem tocar no GitHub).

> **Aviso: nada muda no comportamento até a aplicação.** Os módulos novos
> e o orquestrador atualizado vivem só na pasta `agentes/` e não são
> importados por `app.py` nem por `bot_telegram.py` até que as linhas
> deste documento sejam coladas e revisadas. A PR desta integração não
> altera nenhum comportamento do Zeus em produção — ela só deixa o código
> pronto para ser conectado.
