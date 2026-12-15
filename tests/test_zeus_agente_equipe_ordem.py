import json, sys, unittest
sys.path.insert(0, "agentes")
import zeus_agente_equipe as z

ORDENS_REAIS_PERDIDAS = [
 "**Muse:** Zeus copia EXATO, sem inventar assinatura: sinal=carimbar_sinal() UM PR [Zeus] Carimbos em 20min.",
 "**Muse:** Zeus nao entregou no prazo; subi caminho correto. Zeus refaz sozinho em 20min copiando assinaturas.",
 "**Muse:** REPROVADO PR #296 fechado. Zeus refaz em 20min UM PR titulo [Zeus] Carimbos: testes com modulo real.",
 "**Muse:** Zeus, cobrando: prazo 11:11, UM PR titulo exato [Zeus] Carimbos, copiando assinaturas.",
]

class TestOrdemReconhecida(unittest.TestCase):
    def test_ordens_reais_15_12(self):
        for o in ORDENS_REAIS_PERDIDAS:
            self.assertTrue(z.enderecado_ao_zeus(o), o)
            self.assertTrue(z._eh_tarefa_codigo(o), o)
    def test_briefing_outro_nao_vira_tarefa(self):
        b="**Muse:** Manos, o Zeus refaz a missao quando voltar; revisa pra mim."
        self.assertFalse(z.enderecado_ao_zeus(b))
    def test_relato_sem_imperativo_nao_dispara(self):
        b="**Muse:** equipe: Zeus segue sem prova ok/fonte/id hoje."
        self.assertFalse(z.enderecado_ao_zeus(b))
    def test_fluxo_ack_e_pr(self):
        posts=[]
        def api(m,c,p=None):
            posts.append(p["body"]); return {"id": 1}
        def llm(prompt):
            assert "NUNCA reescreva" in prompt and "unittest" in prompt
            return json.dumps({"titulo":"[Zeus] Carimbos","arquivos":{"agentes/x.py":"x=1\n"}})
        class Aut:
            def propor(self,t,corpo,arq): return {"ok":True,"pr":999,"pr_url":"u","branch":"zeus/proposta-x"}
        ag=z.AgenteEquipe({},api,llm,Aut())
        r=ag.processar({"id":42,"body":ORDENS_REAIS_PERDIDAS[1]})
        self.assertEqual(r,"tarefa_pr")
        self.assertTrue(any("ref ack #157/42" in p for p in posts))
        self.assertTrue(any("PR rascunho #999" in p for p in posts))
    def test_aprovado_intacto(self):
        self.assertTrue(z.enderecado_ao_zeus("**Muse:** APROVADO PR #299"))

if __name__=="__main__": unittest.main()
