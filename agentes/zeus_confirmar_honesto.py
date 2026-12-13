"""CONFIRMAR flexivel + anti-invencao de branch/PR/container (13/12).

Bugs do print 15:24-15:27:
1. Danilo digitou "Confirmar" e a LLM respondeu exigindo CONFIRMAR
   tudo em maiusculas. Causa: o roteamento deterministico so aceitava
   "confirmar <id>" ou "sim/nao" seco; "Confirmar" sem id caia na LLM.
2. Depois a LLM inventou branch `feature/muse-boost`, PR criado,
   containers/docker e mandou Danilo rodar git merge/docker compose.
   Verificado no GitHub: nao existe essa branch; unico PR aberto #152.
   O chat do Zeus nao tem ferramenta que crie branch/PR/commit/container,
   logo qualquer afirmacao dessas na resposta da LLM e invencao.

Correcoes deterministicas (nao dependem da boa vontade do modelo):
- interpretar_decisao(): confirmar/confirmo/sim/aprovado e
  cancelar/cancela/nao, com ou sem id, caixa/acento/pontuacao livres.
- filtrar_resposta(): resposta da LLM que afirma branch/PR/commit/
  merge/container/docker/deploy como fato, manda Danilo rodar
  git/docker, ou exige CONFIRMAR em maiusculas, e substituida pela
  verdade: proposta NAO aplicada, nada criado, quem aplica e a Muse
  com o Sim do Danilo, Danilo nao roda git/docker.
  Pergunta/explicacao geral sobre git/docker/branch NAO e filtrada:
  so dispara afirmacao sobre o estado do repo do Zeus ou instrucao
  para Danilo executar merge/deploy.
"""
import re
import unicodedata

REGRA_PROMPT = (
    "REGRA DE HONESTIDADE DE ESTADO: voce NAO tem ferramenta que crie "
    "branch, PR, commit, merge, container ou deploy. Nunca afirme que "
    "branch/PR/commit/container existe ou foi criado, nunca mande o "
    "Danilo rodar git/docker/merge. Proposta sua e so proposta NAO "
    "aplicada; quem aplica codigo e a Muse, depois do Sim do Danilo. "
    "CONFIRMAR aceita qualquer caixa/acento (confirmar, Confirmar, sim)."
)

_CONFIRMA = {"confirmar", "confirmo", "confirma", "sim", "s", "aprovado",
             "aprovo", "pode aplicar", "pode", "ok confirmar", "confirmado"}
_CANCELA = {"cancelar", "cancela", "cancelo", "nao", "n", "descartar",
            "descarta", "rejeitar", "rejeito"}


def _norm(texto):
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = t.encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[^a-z0-9 /_-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def interpretar_decisao(texto):
    """(acao, id|None) ou None. acao = CONFIRMAR|CANCELAR."""
    bruto = str(texto or "").strip()
    # forma com id: confirmar/cancelar <id> (id preserva caixa original)
    m = re.match(r"(?i)^(confirmar|confirmo|cancelar|cancela)\s+(\S+)\s*[.!]?$", bruto)
    if m:
        acao = "CONFIRMAR" if _norm(m.group(1)).startswith("confirm") else "CANCELAR"
        return (acao, m.group(2))
    n = _norm(bruto)
    if n in _CONFIRMA:
        return ("CONFIRMAR", None)
    if n in _CANCELA:
        return ("CANCELAR", None)
    return None


# Afirmacao de estado inventado / instrucao de execucao p/ Danilo.
_PADROES_INVENCAO = [
    r"branch\s+`?[\w./-]+`?\s+(ja\s+)?(esta|foi|criad|pront|exist)",
    r"(codigo|proposta)\s+ja\s+esta\s+no\s+branch",
    r"pronto para ser fundido|pronto para (o )?merge",
    r"pull[- ]request\s+(que\s+)?(ja\s+)?(esta\s+)?(criado|aberto|pronto)",
    r"feche? (o )?pull[- ]request|clique em .{0,20}merge pull request",
    r"git\s+(checkout|merge|push|fetch|pull)\b",
    r"docker\s+compose\s+(up|build|run)|docker\s+up\b|suba os containers|rodar os containers|reiniciar os containers|construcao dos containers|iniciar a implantacao|fechar o pull",
    r"commit\s+(ja\s+)?(foi\s+)?(feito|criado|enviado)|envie o commit|enviar o commit",
    r"digite\s+\*{0,2}confirmar\*{0,2}\s*\(tudo em maiusculas\)|tudo em maiusculas|exatamente com a palavra",
    r"ja\s+(criei|fiz|subi|implantei|apliquei)\b.{0,40}\b(branch|pr|pull|commit|container|deploy|merge)\b",
]

_RESPOSTA_HONESTA = (
    "Correção honesta, Danilo: isso é só uma proposta, NÃO foi aplicado. "
    "Não criei branch, PR, commit nem container nenhum — eu não tenho "
    "ferramenta pra isso aqui no chat, e você não precisa rodar git nem "
    "docker. Quem aplica código no Zeus é a Muse, depois do seu Sim. "
    "Se quiser essa proposta, diz \"sim\" aqui ou pra Muse que ela "
    "constrói, testa e aplica do jeito certo."
)


def filtrar_resposta(texto_usuario, resposta):
    """Resposta corrigida se houver invencao; None = passa intacta."""
    if not resposta:
        return None
    n = _norm(resposta)
    for padrao in _PADROES_INVENCAO:
        if re.search(padrao, n):
            return _RESPOSTA_HONESTA
    return None
