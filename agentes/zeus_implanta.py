"""Fluxo 'pede ao Zeus -> proposta -> CONFIRMAR implanta e testa' (13/12).

Realidade honesta: o Zeus (bot-hosting/Streamlit) NAO tem escrita no
GitHub nem sandbox seguro para executar codigo novo. Quem constroi,
testa isolado, abre PR, mergeia, reinicia e prova ao vivo e a Muse.
Este modulo e o lado do Zeus dessa ponte:

1. Danilo pede em linguagem natural ("implanta X", "faz o Zeus Y").
2. Zeus registra pedido estruturado e emite job PM-* para a Muse
   construir + testar isolado (nada aplicado ainda).
3. Muse devolve proposta (resumo, arquivos, testes, risco); Zeus
   apresenta e aguarda.
4. CONFIRMAR (qualquer caixa/acento, ou sim/confirmo) autoriza a Muse
   a aplicar PR + restart + prova; CANCELAR descarta.
5. Status consultavel a qualquer hora; nunca inventar branch/PR/
   commit/container: so afirmar o que a Muse reportou no resultado.

Fora do fluxo (recusa especifica, sem job): trade/risco, segredos,
gasto, sair do demo, sandbox, ilicito. Storage e emissao de job sao
injetados (B2/R2 e ponte existentes); modulo stdlib, sem escrita nova
por conta propria.
"""
import hashlib
import re
import unicodedata
from datetime import datetime, timezone, timedelta

TZ = timezone(timedelta(hours=-3))
ESTADOS = ("pedido", "construindo", "proposta_pronta", "confirmado",
           "aplicando", "implantado", "cancelado", "falhou", "recusado")
TTL_PROPOSTA_H = 72

_FORA = [
    (r"\b(trade|trader|stop|alavancagem|kill.?switch|margem|ordem de compra|ordem de venda)\b",
     "trade/risco nao entra neste fluxo: segue pelas regras do trader e decisao separada"),
    (r"\b(senha|token|chave|api.?key|segredo|credencial)\b",
     "segredo nao passa por aqui nem pelo chat: so nos Secrets/env, colado por voce"),
    (r"\b(pagar|comprar|assinatura|plano pago|gastar|cartao)\b",
     "gasto nao entra neste fluxo: nada e comprado sem sua decisao separada"),
    (r"\b(sair do demo|conta real|dinheiro real|sandbox|docker|container)\b",
     "demo/sandbox/container nao mudam por este fluxo"),
]
_GATILHO = re.compile(
    r"^(?:zeus[, ]+)?(?:implanta|implementa|instala|cria|faz|adiciona|"
    r"coloca|compra|paga|sai|muda|troca|quero que (?:voce|vc|o zeus))\b\s*(.*)$")
_CONFIRMA = {"confirmar", "confirmo", "confirma", "sim", "s", "aprovado",
             "aprovo", "pode aplicar", "pode implantar", "confirmado"}
_CANCELA = {"cancelar", "cancela", "cancelo", "nao", "n", "descartar",
            "descarta", "rejeitar", "rejeito"}


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or ""))
    t = t.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 /_-]+", " ", t)).strip()


def interpretar_decisao(texto):
    """(CONFIRMAR|CANCELAR, id|None) ou None; caixa/acento livres."""
    bruto = str(texto or "").strip()
    m = re.match(r"(?i)^(confirmar|confirmo|cancelar|cancela)\s+(\S+)\s*[.!]?$", bruto)
    if m:
        return ("CONFIRMAR" if _norm(m.group(1)).startswith("confirm")
                else "CANCELAR", m.group(2))
    n = _norm(bruto)
    if n in _CONFIRMA:
        return ("CONFIRMAR", None)
    if n in _CANCELA:
        return ("CANCELAR", None)
    return None


# Busca/comercio/servico local NUNCA e pedido de implantacao
# (print Danilo 17/12 11:59: "Faz uma buscas nas joalherias e me
# diga qual Vende alianca de ouro mas barato" comecava com "faz",
# caiu aqui antes do factual e vazou erro GitHub 403). So volta
# a ser implantacao se houver objeto de codigo/app explicito.
_BUSCA_LOCAL = ("busca","buscas","pesquisa","pesquisar","procura",
    "procurar","joalheria","joalherias","alianca","preco","precos",
    "barato","barata","loja","lojas","vende","vendem","comprar",
    "onde fica","telefone","numero de","guincho","chaveiro",
    "clima","ouro","ipatinga","patinga","patinho")
_OBJETO_CODIGO = ("codigo","funcao","botao","plugin","conector",
    "modulo","app","aplicativo","telegram","comando","ferramenta",
    "tela","aba","recurso","funcoes")

def detectar_pedido(texto):
    """Pedido de implantacao ou None (conversa normal nao intercepta)."""
    n = _norm(texto)
    if any(k in n for k in _BUSCA_LOCAL) and not any(
            k in n for k in _OBJETO_CODIGO):
        return None
    m = _GATILHO.match(n)
    if not m or len(m.group(1).split()) < 2:
        return None
    return str(texto).strip()


def _agora():
    return datetime.now(TZ)


class Implanta:
    """storage: dict-like persistido pelo chamador; emitir_job(payload)->id."""

    def __init__(self, storage, emitir_job, agora=None):
        self.s = storage
        self.emitir = emitir_job
        self.agora = agora or _agora
        self.s.setdefault("pedidos", {})

    def _novo_id(self, texto):
        h = hashlib.sha256((texto + self.agora().isoformat()).encode()).hexdigest()[:6].upper()
        return "IMP-" + h

    def pedir(self, texto):
        n = _norm(texto)
        for padrao, motivo in _FORA:
            if re.search(padrao, n):
                return ("Isso nao implanto por este fluxo, Danilo: " + motivo + ".")
        pid = self._novo_id(texto)
        job = {"job_id": "PM-IMPLANTAR-" + pid, "origem": "zeus_implanta",
               "tipo": "implantar_proposta", "protocolo": 1,
               "pedido_id": pid, "pedido": texto,
               "instrucao": ("Construir isolado + harness; devolver proposta "
                             "(resumo, arquivos, testes, risco). NAO aplicar "
                             "antes do CONFIRMAR do Danilo. Nunca inventar "
                             "branch/PR: so reportar o que existir de verdade."),
               "criado_em": self.agora().isoformat()}
        self.emitir(job)
        self.s["pedidos"][pid] = {"id": pid, "pedido": texto,
                                  "estado": "construindo", "job_id": job["job_id"],
                                  "criado_em": job["criado_em"], "proposta": None}
        return (f"Pedido registrado ({pid}). A Muse vai construir e testar "
                "isolado e eu te trago a proposta pronta. Nada e aplicado "
                "antes do seu CONFIRMAR; CANCELAR descarta.")

    def registrar_proposta(self, pid, proposta):
        """Resultado da Muse: {resumo, arquivos, testes, risco}."""
        p = self.s["pedidos"].get(pid)
        if not p or p["estado"] != "construindo":
            return None
        p["proposta"] = proposta
        p["estado"] = "proposta_pronta"
        p["proposta_em"] = self.agora().isoformat()
        return self.apresentar(pid)

    def apresentar(self, pid):
        p = self.s["pedidos"][pid]
        pr = p.get("proposta") or {}
        return (f"Proposta pronta ({pid}): {pr.get('resumo', 'sem resumo')}\n"
                f"Arquivos: {', '.join(pr.get('arquivos', [])) or 'nao informado'}\n"
                f"Testes: {pr.get('testes', 'nao informado')}\n"
                f"Risco: {pr.get('risco', 'nao informado')}\n"
                "Responde CONFIRMAR pra implantar e testar ao vivo, "
                "ou CANCELAR pra descartar. Ainda nao foi aplicado nada.")

    def decidir(self, texto):
        d = interpretar_decisao(texto)
        if not d:
            return None
        acao, pid = d
        if pid is None:
            prontos = [p for p in self.s["pedidos"].values()
                       if p["estado"] == "proposta_pronta"]
            if len(prontos) != 1:
                return ("Nao ha uma proposta unica aguardando. "
                        "Manda 'status das implantacoes'.") if prontos else None
            pid = prontos[0]["id"]
        p = self.s["pedidos"].get(pid)
        if not p or p["estado"] != "proposta_pronta":
            return f"Nada aguardando confirmacao em {pid}."
        if acao == "CANCELAR":
            p["estado"] = "cancelado"
            return f"Descartado ({pid}). Nada foi aplicado."
        p["estado"] = "confirmado"
        self.emitir({"job_id": "PM-APLICAR-" + pid, "origem": "zeus_implanta",
                     "tipo": "implantar_aplicar", "protocolo": 1,
                     "pedido_id": pid, "proposta": p.get("proposta"),
                     "instrucao": ("Danilo CONFIRMOU: aplicar via PR (diff "
                                   "conferido), merge sem apagar branch, "
                                   "restart do bot e prova ao vivo; reportar "
                                   "PR/commit reais ou a falha honesta."),
                     "criado_em": self.agora().isoformat()})
        return (f"Confirmado ({pid}). A Muse vai implantar, reiniciar e "
                "testar ao vivo; te aviso com o resultado real.")

    def registrar_resultado(self, pid, ok, detalhe):
        p = self.s["pedidos"].get(pid)
        if not p:
            return None
        p["estado"] = "implantado" if ok else "falhou"
        p["resultado"] = detalhe
        return (f"{'Implantado e testado' if ok else 'Falhou na implantacao'} "
                f"({pid}): {detalhe}")

    def status(self):
        if not self.s["pedidos"]:
            return "Nenhuma implantacao pedida ainda."
        linhas = [f"{p['id']}: {p['estado']} - {p['pedido'][:60]}"
                  for p in self.s["pedidos"].values()]
        return "Implantacoes:\n" + "\n".join(linhas)

    def responder(self, texto):
        """Roteador deterministico; None = conversa normal segue."""
        n = _norm(texto)
        if n in ("status das implantacoes", "status da implantacao",
                 "minhas implantacoes"):
            return self.status()
        d = self.decidir(texto)
        if d:
            return d
        pedido = detectar_pedido(texto)
        if pedido:
            return self.pedir(pedido)
        return None
