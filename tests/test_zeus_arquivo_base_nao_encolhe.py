"""Buffy 15/12: o Zeus nao pode reescrever arquivo existente do zero.

Causa provada (PR #333): o gerador nao recebia o arquivo da main e
apagou 704 linhas de zeus_licoes.py; nada comparava o tamanho.
Aqui: prompt recebe o arquivo real; proposta que encolhe < 80% e
reprovada sem criar branch; o erro volta pro gerador e ele re-tenta.
"""
import base64
import json
import os
import sys
import unittest

sys.path.insert(0, "agentes")
import zeus_agente_equipe as eq
import zeus_github_autonomia as aut
import zeus_github_cliente as cli

BASE = "\n".join("linha_%d = %d" % (i, i) for i in range(60)) + "\n"


class ClienteFake(cli.ClienteGitHub):
    def __init__(self, arquivos):
        self._token = "x"
        self._arquivos = arquivos
        self.branch_criada = []
        self.gravados = []

    def ler_arquivo_texto(self, caminho, ref="main"):
        return self._arquivos.get(caminho)

    def listar_prs_abertos(self):
        return []

    def criar_branch_proposta(self, branch):
        self.branch_criada.append(branch)
        return branch

    def sha_arquivo(self, caminho, branch):
        return None

    def gravar_arquivo(self, branch, caminho, conteudo, msg):
        self.gravados.append(caminho)
        return {"content": {"path": caminho}}

    def abrir_pr_rascunho(self, branch, titulo, corpo):
        return {"number": 100, "html_url": "https://exemplo/pr/100"}

    def arquivos_do_pr(self, numero):
        return [{"filename": c, "additions": 1, "deletions": 0}
                for c in (self.gravados or ["x"])]


class TestClienteLerArquivo(unittest.TestCase):
    def test_base64_vira_texto(self):
        def transp(metodo, url, headers, corpo):
            return 200, {"content": base64.b64encode(
                BASE.encode()).decode()}
        c = cli.ClienteGitHub(token="x", transporte=transp)
        self.assertEqual(c.ler_arquivo_texto("agentes/x.py"), BASE)

    def test_404_devolve_none(self):
        def transp(metodo, url, headers, corpo):
            return 404, {"message": "Not Found"}
        c = cli.ClienteGitHub(token="x", transporte=transp)
        self.assertIsNone(c.ler_arquivo_texto("agentes/nao_existe.py"))


class TestGuardaRegressao(unittest.TestCase):
    def test_proposta_que_encolhe_e_reprovada(self):
        c = ClienteFake({"agentes/zeus_licoes.py": BASE})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Dedup licao", "missao", {
            "agentes/zeus_licoes.py": "stub = 1\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "regressao_arquivo")
        self.assertIn("encolheu", r["erro"])
        self.assertEqual(c.branch_criada, [])

    def test_proposta_que_preserva_o_arquivo_passa(self):
        c = ClienteFake({"agentes/zeus_licoes.py": BASE})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        novo = BASE + "if nova.get('problema'):\n    atualizada['problema'] = 1\n"
        r = a.propor("Dedup licao", "missao",
                     {"agentes/zeus_licoes.py": novo})
        self.assertNotEqual(r.get("erro_codigo"), "regressao_arquivo")
        self.assertTrue(c.branch_criada)

    def test_arquivo_novo_nao_e_afetado(self):
        c = ClienteFake({})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Novo", "missao", {"tests/test_x.py": "x = 1\n"})
        self.assertNotEqual(r.get("erro_codigo"), "regressao_arquivo")


class TestPromptRecebeArquivoReal(unittest.TestCase):
    def _agente(self, prompts, respostas):
        c = ClienteFake({"agentes/zeus_licoes.py": BASE})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")

        def api(m, caminho, payload=None):
            return {"id": 1}

        def llm(prompt):
            prompts.append(prompt)
            return json.dumps(respostas[min(len(prompts), len(respostas)) - 1])

        return eq.AgenteEquipe({}, api, llm, a), a, c

    def test_prompt_contem_arquivo_atual_da_main(self):
        prompts = []
        ag, _, _ = self._agente(prompts, [{"titulo": "t", "arquivos": {
            "agentes/zeus_licoes.py": BASE}}])
        corpo = ("**Muse:** Zeus, em agentes/zeus_licoes.py insere as "
                 "duas linhas no fim, arquivo inteiro preservado.")
        ag._gerar_arquivos(corpo)
        self.assertIn("ARQUIVO ATUAL NA MAIN agentes/zeus_licoes.py",
                      prompts[0])
        self.assertIn("linha_59 = 59", prompts[0])

    def test_encolheu_1x_volta_pro_gerador_e_2a_tenta_passa(self):
        prompts = []
        ag, _, c = self._agente(prompts, [
            {"titulo": "t", "arquivos": {"agentes/zeus_licoes.py":
                                         "stub = 1\n"}},
            {"titulo": "t", "arquivos": {"agentes/zeus_licoes.py":
                                         BASE + "# mudou\n"}},
        ])
        r = ag._tarefa("**Muse:** Zeus, em agentes/zeus_licoes.py "
                       "muda uma linha, integro.", "Muse", 7)
        self.assertEqual(r, "tarefa_pr")
        self.assertEqual(len(prompts), 2)
        self.assertIn("encolheu", prompts[1])
        self.assertEqual(len(c.branch_criada), 1)


class TestRevisaoToqi(unittest.TestCase):
    """4 pontos da revisao da Toqi (15/12, 7747910183)."""

    def test_base_ilegivel_bloqueia_em_vez_de_passar(self):
        class ClienteErro(ClienteFake):
            def ler_arquivo_texto(self, caminho, ref="main"):
                raise cli.GitHubErro("GitHub GET /contents -> 500 boom")
        c = ClienteErro({})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Edita", "missao",
                     {"agentes/zeus_licoes.py": BASE + "# x\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "base_ilegivel")
        self.assertEqual(c.branch_criada, [])

    def test_404_arquivo_novo_continua_passando(self):
        c = ClienteFake({})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Novo", "missao", {"agentes/zeus_novo.py": "x = 1\n"})
        self.assertTrue(r["ok"])
        self.assertEqual(len(c.branch_criada), 1)

    def test_arquivo_grande_nao_e_truncado_como_inteiro(self):
        c = ClienteFake({"agentes/zeus_grande.py": "x\n" * 45000})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        ag = eq.AgenteEquipe({}, lambda m, c_, p=None: {"id": 1},
                             lambda prompt: "", a)
        txt = ag._contexto_arquivos("em agentes/zeus_grande.py")
        self.assertIn("NAO cabe no limite de 40000", txt)
        self.assertNotIn("ARQUIVO ATUAL NA MAIN agentes/zeus_grande.py", txt)

    def test_caminho_com_ponta_pontos_e_ignorado(self):
        ag = eq.AgenteEquipe({}, lambda m, c_, p=None: {"id": 1},
                             lambda prompt: "", None)
        self.assertEqual(ag._arquivos_citados("em agentes/../x.py e "
                                              "agentes/zeus_licoes.py"),
                         ["agentes/zeus_licoes.py"])

    def test_delecao_compensada_por_adicao_e_reprovada(self):
        # Toqi 15/12: 120 linhas -> 80 antigas + 40 novas = mesmo
        # tamanho; a contagem de linhas nao pega, a fracao removida
        # (40 > max(20, 30)) agora pega.
        base = "\n".join("antiga_%d = %d" % (i, i) for i in range(120))
        nova = ["antiga_%d = %d" % (i, i) for i in range(80)] + \
               ["nova_%d = %d" % (i, i) for i in range(40)]
        c = ClienteFake({"agentes/zeus_licoes.py": base})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Edita", "missao",
                     {"agentes/zeus_licoes.py": "\n".join(nova)})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "regressao_arquivo")
        self.assertEqual(c.branch_criada, [])

    def test_arquivo_curto_que_encolhe_e_reprovado(self):
        # Toqi: 12 linhas -> 1 passava; piso agora vale de 5 linhas p/ cima
        base = "\n".join("l%d = %d" % (i, i) for i in range(12))
        c = ClienteFake({"agentes/zeus_curto.py": base})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Edita", "missao", {"agentes/zeus_curto.py": "x = 1\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "regressao_arquivo")

    def test_cliente_sem_leitura_da_base_bloqueia(self):
        # Toqi: cliente sem ler_arquivo_texto deixava passar sem comparar
        class ClienteSemLeitura:
            configurado = True
        a = aut.AutonomiaGitHub({}, cliente=ClienteSemLeitura(),
                                modo="completo")
        r = a.propor("Novo", "missao", {"tests/test_x.py": "x = 1\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "sem_leitura_base")

    def test_excecao_na_cerca_de_encolhimento_bloqueia(self):
        # Toqi: excecao em avaliar_encolhimento virava ok=True
        import sys
        import types
        fake = types.ModuleType("agentes.zeus_cerca_encolhimento")
        def _boom(*a, **k):
            raise RuntimeError("cerca quebrou")
        fake.avaliar_encolhimento = _boom
        antes = sys.modules.get("agentes.zeus_cerca_encolhimento")
        sys.modules["agentes.zeus_cerca_encolhimento"] = fake
        try:
            c = ClienteFake({"agentes/zeus_licoes.py": BASE})
            a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
            r = a.propor("Edita", "missao",
                         {"agentes/zeus_licoes.py": BASE + "x = 1\n"})
            self.assertFalse(r["ok"])
            self.assertEqual(r["erro_codigo"], "regressao_arquivo")
            self.assertIn("fail-closed", r["erro"])
        finally:
            if antes is None:
                sys.modules.pop("agentes.zeus_cerca_encolhimento", None)
            else:
                sys.modules["agentes.zeus_cerca_encolhimento"] = antes

    def test_arquivo_acima_do_teto_de_contexto_nao_pode_ser_editado(self):
        # Toqi: >40k avisa no prompt, mas a publicacao parcial precisa
        # ser bloqueada de fato (fail-closed no propor).
        grande = ("# linha de comentario para inchar\n" * 1300)
        self.assertGreater(len(grande), 40000)
        c = ClienteFake({"agentes/zeus_grande.py": grande})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Edita", "missao",
                     {"agentes/zeus_grande.py": grande + "# fim\n"})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "regressao_arquivo")
        self.assertIn("40000", r["erro"])
        self.assertEqual(c.branch_criada, [])


class TestItem11ArquivoCurtoReescrito(unittest.TestCase):
    """Item 11: README curto reescrito inteiro nao pode passar (PR #406)."""

    README_406 = ("# Projeto Exemplo\n\nDescricao do projeto.\n\n"
                  "## Instalacao\n\nInstale as dependencias.\n\n"
                  "## Uso\n\nExecute o programa.\n\n"
                  "## Licenca\n\nMIT.\n")

    def _readme(self):
        caminho = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "README.md")
        with open(caminho, encoding="utf-8") as f:
            return f.read()

    def test_readme_real_reescrito_inteiro_bloqueia(self):
        base = self._readme()
        self.assertEqual(len([l for l in base.splitlines() if l.strip()]), 8)
        self.assertEqual(
            len([l for l in self.README_406.splitlines() if l.strip()]), 8)
        motivo = aut._motivo_regressao("README.md", base, self.README_406)
        self.assertIsNotNone(motivo)
        self.assertIn("perdeu 8 das 8 linhas", motivo)
        c = ClienteFake({"README.md": base})
        a = aut.AutonomiaGitHub({}, cliente=c, modo="completo")
        r = a.propor("Atualiza README", "missao",
                     {"README.md": self.README_406})
        self.assertFalse(r["ok"])
        self.assertEqual(r["erro_codigo"], "regressao_arquivo")
        self.assertEqual(c.branch_criada, [])

    def test_readme_edicao_legitima_1_linha_mudada_e_1_adicionada(self):
        base = self._readme()
        linhas = base.splitlines()
        i = next(k for k, l in enumerate(linhas) if l.startswith("1. "))
        linhas[i] = linhas[i].replace("Suba esta pasta", "Envie esta pasta")
        linhas.append("5. Confira os logs do app.")
        novo = "\n".join(linhas) + "\n"
        self.assertIsNone(aut._motivo_regressao("README.md", base, novo))

    def test_readme_edicao_legitima_2_linhas_mudadas(self):
        base = self._readme()
        linhas = base.splitlines()
        linhas[0] = "# Zeus 3.1"
        i = next(k for k, l in enumerate(linhas) if l.startswith("1. "))
        linhas[i] = linhas[i].replace("Suba esta pasta", "Envie esta pasta")
        novo = "\n".join(linhas) + "\n"
        self.assertIsNone(aut._motivo_regressao("README.md", base, novo))

    def test_arquivo_de_5_linhas_reescrito_inteiro_bloqueia(self):
        base = "\n".join("l%d = %d" % (i, i) for i in range(5))
        novo = "\n".join("n%d = %d" % (i, i) for i in range(5))
        motivo = aut._motivo_regressao("agentes/zeus_curto.py", base, novo)
        self.assertIsNotNone(motivo)
        self.assertIn("perdeu 5 das 5 linhas", motivo)


if __name__ == "__main__":
    unittest.main()
