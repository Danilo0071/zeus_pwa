import sys, types
sys.path.insert(0,'/tmp/patchtest')
# stubs p/ autonomia (cliente/testes reais fora do escopo)
cli=types.ModuleType('zeus_github_cliente')
class GitHubErro(Exception): pass
class ClienteGitHub: configurado=False
cli.GitHubErro=GitHubErro; cli.ClienteGitHub=ClienteGitHub
sys.modules['zeus_github_cliente']=cli
est=types.ModuleType('zeus_testes_estaticos')
est.testar_estatico=lambda arqs: {"ok":True,"erros":[],"detalhes":[]}
est.validar_caminhos=lambda arqs: []
sys.modules['zeus_testes_estaticos']=est
import zeus_agente_equipe as eq
import zeus_github_autonomia as aut

# 1) roteamento: merge/fechar nao vira tarefa, LLM nao chamada
class FakeAut:
    def __init__(self): self.chamadas=[]
    def aprovar_pr(self,n,autor=None): self.chamadas.append(('merge',n,autor)); return {"ok":True,"mensagem":"mergeada. Licao ok=True fonte=r2 id=LC-1"}
    def fechar_pr(self,n,autor=None): self.chamadas.append(('fechar',n,autor)); return {"ok":True,"mensagem":"fechado"}
    def propor(self,*a): self.chamadas.append(('propor',)); return {"ok":True,"pr":999}
def agente(fake):
    return eq.AgenteEquipe({}, lambda *a: {"id":1},
        lambda p: (_ for _ in ()).throw(AssertionError('LLM chamada')),
        autonomia=fake)
f=FakeAut(); r=agente(f)._processar("**Muse:** Zeus, mergear #355 aprovado, nao criar PR novo", "Muse", 1)
assert (r,f.chamadas)==("acao_pr",[('merge',355,'Muse')]), (r,f.chamadas)
f=FakeAut(); r=agente(f)._processar("**Muse:** Zeus, fechar PR #358 sem merge", "Muse", 2)
assert (r,f.chamadas)==("acao_pr",[('fechar',358,'Muse')]), (r,f.chamadas)
f=FakeAut(); r=agente(f)._processar("**Manos:** Zeus, mergear #355 aprovado", "Manos", 3)
assert r=="acao_pr_recusada" and not f.chamadas, (r,f.chamadas)

# 2) propor: vazio/identico bloqueia sem branch/PR; mudado passa e
#    arquivo de contexto identico sai da proposta
class FakeCliente:
    configurado=True
    def __init__(self): self.gravados=[]; self.branches=0; self.prs=0
    def ler_arquivo_texto(self,c): return "x = 1\n" if c=="agentes/a.py" else None
    def criar_branch_proposta(self,b): self.branches+=1
    def gravar_arquivo(self,b,c,conteudo,m): self.gravados.append(c)
    def abrir_pr_rascunho(self,b,t,corpo): self.prs+=1; return {"number":1,"html_url":"u"}
    def arquivos_do_pr(self,n): return [{"filename":c,"additions":1,"deletions":0} for c in self.gravados]
for arqs in ({}, {"agentes/a.py":"x = 1\n"}):
    c=FakeCliente(); a=aut.AutonomiaGitHub({}, cliente=c, modo="completo")
    r=a.propor("Merge #355 aprovado","missao",arqs)
    assert not r["ok"] and r["erro_codigo"]=="diff_vazio" and c.branches==c.prs==0, r
c=FakeCliente(); a=aut.AutonomiaGitHub({}, cliente=c, modo="completo")
r=a.propor("Corrige a","altera agentes/a.py e cria tests/t.py",
           {"agentes/a.py":"x = 1\n","tests/t.py":"y = 2\n"})
assert r["ok"] and c.gravados==["tests/t.py"], (r,c.gravados)
print("OK 6/6: merge/fechar roteados, nao-Muse recusado, diff vazio/identico sem branch/PR, contexto identico fora, mudanca real abre PR")
