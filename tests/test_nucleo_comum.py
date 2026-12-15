"""Prova do nucleo comum bot/app (Buffy 15/12).

18 funcoes que eram identicas em bot_telegram_loop.py e app.py agora vivem
em agentes/zeus_nucleo_comum.py. Aqui se prova: (1) o corpo de cada uma no
modulo novo tem o hash exato do corpo original; (2) bot e app nao definem
mais essas funcoes e importam o modulo; (3) comportamento em amostra.
"""
import ast
import hashlib
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from agentes import zeus_nucleo_comum as nucleo  # noqa: E402

# sha256 do texto exato de cada funcao no original (bot == app).
HASHES = {
    "_atr_pct": "0ba0c0f698d3a39f20f1a765b1fa24dfb0db7cae4bf8c6ebe39a0ec769f88164",
    "_decimais_de_passo": "72bcc664487f92fa07bd3dbb460f3072a01399c63cb5a2447a984e4107a53383",
    "_ema": "4d017b1cca6d5191fde1a671efb75d90683ce574270b4817cf2a04e8421bff20",
    "_ema200_e_cruzamentos": "f1c2ea1f3110de06670aad336ed3a46b430d238161c01111e14f96cc88e94ace",
    "_feat_buckets": "86ad32d577078439e07c8c5b6a5b580dd48418c1cc78f642825f0ca92d54f00f",
    "_liq": "c74be19d1290348912e406da015692066c9694d9675afd2f7dd017aabe5e06c9",
    "_lote_padrao": "5bf8bda19b56e3274a3e0bb22785ab3e169a85c97f58c6a93f060576cc5e47b8",
    "_modelo_gemini_valido_para_texto": "f243c92b525b95ac2732fcd5470a90d82d134263bf710917a1869069ebf8488e",
    "_nome_direcao": "ca26496e51fe6e2a462c55dc79eb40f610ec0bb1482cbe8e125f21040ae71dbd",
    "_num": "cb216ed217d04853cb4310a5d9c1b8598f2b89f1c19ff93a8653cc84620dd0d5",
    "_pct_stop_liquido": "e41ca52da909f6b15396776c7b35b38779d81eeb34414d0ff98345914d905dfe",
    "_preco_nivel": "5ec714c0e93196f07240835e2561ccd02cb789cb4aa8198699910f4a5f09b651",
    "_recortar_em_frases": "496011f2109689a166f42f7cc7ee308cb3a274027eee661da57298e3a9b33779",
    "_registrar_wait": "d6ccdda0a5d6bbe317289a64cf490fd297f0f412775ae049955b53aad792ca45",
    "_rsi": "7d890da2e892f2e18cd68f25159966c4623644b7eaceda54d7a96f4e3d56fce5",
    "_seguro": "31abaef998c565996c0853bdcc36f8b9006fbc809ca7ff4406d14bd8edbcad66",
    "extrair_json": "babc6a8f59d20891aa1efb7eb77454b5e39d3524f924fbd63fbbfcda4075fe7f",
    "log": "7dcf6545b47d159543299bf75131ff8410bc0e7a452a4057b735f120d91ed35e",
}


def _corpos(fonte):
    linhas = fonte.splitlines()
    tree = ast.parse(fonte)
    out = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[n.name] = "\n".join(linhas[n.lineno - 1:n.end_lineno])
    return out


class NucleoComum(unittest.TestCase):
    def test_modulo_tem_corpo_identico_ao_original(self):
        corpos = _corpos((RAIZ / "agentes" / "zeus_nucleo_comum.py").read_text(encoding="utf-8"))
        self.assertEqual(set(corpos), set(HASHES))
        for nome, h in HASHES.items():
            self.assertEqual(hashlib.sha256(corpos[nome].encode()).hexdigest(), h, nome)

    def test_bot_e_app_nao_definem_mais_e_importam_o_modulo(self):
        for arq in ("bot_telegram_loop.py", "app.py"):
            fonte = (RAIZ / arq).read_text(encoding="utf-8")
            defs = set(_corpos(fonte))
            self.assertEqual(defs & set(HASHES), set(), arq)
            self.assertIn("from agentes.zeus_nucleo_comum import", fonte, arq)

    def test_comportamento(self):
        self.assertEqual(nucleo._num("42"), "42.00")
        self.assertEqual(nucleo._nome_direcao("SELL"), "SHORT")
        self.assertEqual(nucleo._recortar_em_frases("a. b. c.", 5), "a. b.")
        self.assertAlmostEqual(nucleo._ema([1, 2, 3, 4], 2), 3.5185185185185186, places=9)
        self.assertAlmostEqual(nucleo._rsi([1, 2, 3, 4, 5, 4, 3, 2, 6, 7], 5),
                               78.8972972972973, places=9)
        self.assertEqual(nucleo._seguro(lambda: 1), 1)
        self.assertEqual(nucleo._preco_nivel(100.0, 1, 2.0), 102.0)
        self.assertEqual(nucleo._decimais_de_passo(0.01), 2)
        self.assertEqual(nucleo._liq({"liquido": 3.5}), 3.5)
        self.assertEqual(nucleo.extrair_json('bla {"a": 1} fim'), {"a": 1})
        self.assertAlmostEqual(
            nucleo._pct_stop_liquido({"qtd": 1.0, "entrada": 100.0}, 5.0,
                                     {"taxa_entrada": 0.1, "taxa_saida_est": 0.1, "funding": 0.0}),
            5.199999999999999, places=9)
        self.assertAlmostEqual(nucleo._atr_pct([[0, 10, 9, 9.5]] + [[0, 10, 9, 10]] * 20),
                               10.0, places=9)
        self.assertEqual(nucleo._lote_padrao()["lote_numero"], 1)


if __name__ == "__main__":
    unittest.main()
