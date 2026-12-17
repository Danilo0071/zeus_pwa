"""Autonomia total: confirmar honesto + implanta + GitHub proprio.
Pedido natural: com token GitHub e gerador de arquivos, Zeus constroi
sozinho (branch zeus/proposta-*, PR rascunho, testes estaticos);
sem token/gerador, cai no fluxo Implanta (job PM p/ Muse). Decisao
CONFIRMAR/CANCELAR flexivel decide proposta GitHub ou Implanta.
Nunca inventa branch/PR: so reporta retorno real dos modulos."""
try:
    from agentes.zeus_implanta import Implanta, detectar_pedido, interpretar_decisao
    from agentes.zeus_github_autonomia import AutonomiaGitHub
except ImportError:
    from zeus_implanta import Implanta, detectar_pedido, interpretar_decisao
    from zeus_github_autonomia import AutonomiaGitHub

class AutonomiaTotal:
    def __init__(self, storage, emitir_job, gerar_arquivos=None, cliente=None, reiniciar=None, b2_baixar=None, b2_salvar=None, b2_listar=None):
        self.storage=storage; storage.setdefault("implanta",{}); storage.setdefault("github",{})
        self.implanta=Implanta(storage["implanta"], emitir_job)
        self.github=AutonomiaGitHub(storage["github"], cliente=cliente, reiniciar=reiniciar, b2_baixar=b2_baixar, b2_salvar=b2_salvar, b2_listar=b2_listar)
        self.gerar=gerar_arquivos
    def responder(self, texto):
        n=str(texto or "").strip().lower()
        if n in ("status das implantacoes","status das implantações","status da autonomia","minhas implantacoes"):
            return self.implanta.status()+"\n"+self.github.status()
        if interpretar_decisao(texto):
            r=self.github.decidir(texto)
            if r.get("ok") or r.get("id"): return r.get("mensagem") or "Não consegui concluir isso agora. Nada foi aplicado."
            d=self.implanta.decidir(texto)
            return d  # None = sem pendente, chamador responde honesto
        pedido=detectar_pedido(texto)
        if not pedido: return None
        if self.github.cliente.configurado and self.gerar:
            try: pacote=self.gerar(pedido)
            except Exception as e: pacote=None
            if pacote and pacote.get("arquivos"):
                arqs={k:(v.encode() if isinstance(v,str) else v) for k,v in pacote["arquivos"].items()}
                r=self.github.propor(pacote.get("titulo") or pedido[:80], pacote.get("descricao") or pedido, arqs)
                if r.get("ok"): return r["apresentacao"]
                return "Não consegui abrir a proposta agora. Nada foi aplicado. Quer que eu tente de novo?"
            return "Nao consegui gerar os arquivos dessa implantacao agora. Nada foi criado nem aplicado."
        return self.implanta.pedir(pedido)
