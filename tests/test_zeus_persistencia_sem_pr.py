import sys, unittest
sys.path.insert(0, "agentes")
import zeus_agente_equipe as z
from zeus_neuralese_forcar import avaliar_proposta

# Comentario real #157/7750556635 (15/12) que virou PR #363.
MISSAO = ("**Muse:** APROVADO+MERGE #355 sha 19ce10dd66b9. "
          "Prova: diff 1 arq teste. Sem cerca/segredo/demo/kill/teto.\n\n"
          "Zeus proxima missao (20min, SEM PR novo): persistencia "
          "licao. Salvar 1 licao Neuralese curta "
          "(erro->causa->regra) da cerca encolhimento, ler de volta "
          "B2/R2 e postar aqui prova ok/fonte/id + texto lido. "
          "Se falhar: erro exato + arquivo/linha da causa, sem "
          "inventar id. Ack nao e prova.")
REFEITA = ("**Muse:** REPROVADO #363 fechado sem merge. Zeus refaz "
           "(20min, SEM PR novo, sem arquivo novo): usar handler "
           "real agentes/zeus_neuralese.py "
           "registrar_licao_neuralese. Salvar 1 licao curta, ler "
           "de volta e postar prova ok=True fonte=r2 id=LC-... "
           "Nada de lesson.json.")


class AutFake:
    def __init__(self, resultado):
        self.resultado, self.chamadas, self.propostas = resultado, [], 0
    def registrar_e_reler_licao(self, erro, causa, regra):
        self.chamadas.append((erro, causa, regra))
        return self.resultado
    def propor(self, *a):
        self.propostas += 1
        return {"ok": True, "pr": 999, "pr_url": "u", "branch": "b"}


def agente(aut):
    posts = []
    def api(m, c, p=None):
        posts.append(p["body"]); return {"id": 1}
    def llm(prompt):
        raise AssertionError("LLM nao pode ser chamada")
    return z.AgenteEquipe({}, api, llm, aut), posts


class TestPersistenciaSemPr(unittest.TestCase):
    def test_missao_real_executa_handler_e_comenta_prova(self):
        aut = AutFake({"ok": True, "fonte": "r2",
                       "id": "LC-20261215-213335-AB12",
                       "neuralese": "L=(e->c->r->ok=True fonte=r2 "
                                    "id=LC-20261215-213335-AB12)"})
        ag, posts = agente(aut)
        self.assertEqual(ag.processar({"id": 7750556635,
                                       "body": MISSAO}),
                         "persistencia_licao")
        self.assertEqual(aut.propostas, 0)          # nenhum PR
        self.assertEqual(len(aut.chamadas), 1)      # handler real
        self.assertIn("cerca_encolhimento", aut.chamadas[0][0])
        self.assertTrue(any(
            "ok=True fonte=r2 id=LC-20261215-213335-AB12" in p
            and "Texto lido: L=(" in p for p in posts))

    def test_refeita_tambem_nao_vira_pr(self):
        aut = AutFake({"ok": False, "erro": "b2 indisponivel"})
        ag, posts = agente(aut)
        self.assertEqual(ag.processar({"id": 2, "body": REFEITA}),
                         "persistencia_licao_erro")
        self.assertEqual(aut.propostas, 0)
        self.assertTrue(any("b2 indisponivel" in p
                            and "sem id inventado" in p for p in posts))

    def test_sem_autonomia_erro_exato_sem_pr(self):
        ag, posts = agente(None)
        self.assertEqual(ag.processar({"id": 3, "body": MISSAO}),
                         "persistencia_licao_erro")
        self.assertTrue(any("handler real nao ligado" in p
                            for p in posts))

    def test_codigo_com_pr_continua_tarefa(self):
        corpo = ("**Muse:** Zeus, cria agentes/x.py com UM PR "
                 "titulo exato [Zeus] X.")
        self.assertFalse(z._eh_persistencia_licao(corpo))
        self.assertTrue(z._eh_tarefa_codigo(corpo))

    def test_autonomia_registra_rele_e_barra_store_no_propor(self):
        from agentes.zeus_github_autonomia import AutonomiaGitHub
        class Cli:
            configurado = True
            def ler_arquivo_texto(self, c):
                return None
        aut = AutonomiaGitHub(
            {}, cliente=Cli(), b2_baixar=lambda *a: None,
            b2_salvar=lambda *a: True,
            registrar_licao=lambda b, s, e, c, r, b2_listar=None: {
                "ok": True, "fonte": "r2",
                "id": "LC-20261215-213335-AB12",
                "neuralese": "L=(e->c->r->prova)"},
            buscar_licao=lambda b, s, i, b2_listar=None: {
                "ok": True, "fonte": "r2", "id": i,
                "neuralese": "L=(e->c->r->prova)"})
        r = aut.registrar_e_reler_licao("e", "c", "r")
        self.assertTrue(r["ok"] and r["fonte"] == "r2")
        r = aut.propor("lesson store", "cria store",
                       {"agentes/lesson_store.py":
                        b"open('lesson.json','w')\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "store_local_licao")

    def test_store_local_paralelo_recusado(self):
        r = avaliar_proposta(
            {"agentes/lesson_store.py":
             "import json\ndef salvar(x):\n"
             "    open('lesson.json','w').write(json.dumps(x))\n"})
        self.assertFalse(r["ok"])
        self.assertTrue(any("store local paralelo" in e
                            for e in r["erros"]))
        self.assertTrue(any("lesson.json" in e for e in r["erros"]))


if __name__ == "__main__":
    unittest.main()
