"""Fail-closed planos/cache (Danilo 20/12): ENA expirado 02:30
reentrou 07:22 apos cooldown porque planos_indisponivel mantinha
cache executavel. Expirado/ilegivel/IGNORAR nunca executam."""
import ast
import importlib.util
import json
import pathlib
import sys
import time
import unittest
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agentes"))
import zeus_plano_exec as pe
from zeus_plano_validacao import motivo_validacao_plano

T0722 = datetime.fromisoformat("2026-12-20T07:22:00-03:00").timestamp()
ENA = {"par": "ENAUSDT", "lado": "BUY", "zona_min": 0.124,
       "zona_max": 0.127, "stop_pct": 1.2, "tp_pct": 2.7,
       "margem_max_pct": 20, "vol_min": 0.85, "origem": "manual_muse",
       "validado_muse": True, "catalisador": True,
       "expira_em": "2026-12-20T02:30:00-03:00"}


class TestFailClosed(unittest.TestCase):
    def test_ena_expirado_cooldown_nao_executa(self):
        self.assertEqual(
            pe.carregar_planos_exec({"planos": [ENA]}, T0722), [])
        ok, motivo, _ = pe.avaliar_plano(
            ENA, 0.1256, 1.37, 0.005, 0.10, agora_ts=T0722)
        self.assertFalse(ok)
        self.assertIn("expirado", motivo)

    def test_plano_valido_continua(self):
        vivo = dict(ENA, expira_em="2026-12-20T12:00:00-03:00")
        planos = pe.carregar_planos_exec({"planos": [vivo]}, T0722)
        self.assertEqual(len(planos), 1)
        ok, motivo, rr = pe.avaliar_plano(
            planos[0], 0.1256, 1.37, 0.005, 0.10, agora_ts=T0722)
        self.assertTrue(ok, motivo)
        self.assertGreaterEqual(rr, 1.8)

    def test_aliases_aceitos_e_vol_clamp(self):
        alias = {"par": "ENAUSDT", "lado": "BUY", "zona_min": 0.124,
                 "zona_max": 0.127, "stop_pct": 1.2, "alvo_pct": 2.7,
                 "margem_pct": 20, "vol_min": 0.5,
                 "expira": "2026-12-20T12:00:00-03:00"}
        planos = pe.carregar_planos_exec({"planos": [alias]}, T0722)
        self.assertEqual(len(planos), 1)
        self.assertEqual(planos[0]["tp_pct"], 2.7)
        self.assertEqual(planos[0]["vol_min"], 0.85)

    def test_sem_expiracao_descartado(self):
        sem = {k: v for k, v in ENA.items() if k != "expira_em"}
        self.assertEqual(
            pe.carregar_planos_exec({"planos": [sem]}, T0722), [])

    def test_ignorar_nao_veta_manual_posterior(self):
        # Danilo 23/12: IGNORAR antigo nao veta plano manual validado
        # posterior (armado em planos.json = instrucao vigente).
        v = [{"par": "ENAUSDT", "lado": "BUY", "acao": "IGNORAR",
              "ts": T0722 - 60}]
        self.assertIsNone(motivo_validacao_plano(ENA, v, T0722))
        novo = dict(ENA, criado_em=T0722 - 30)
        self.assertIsNone(motivo_validacao_plano(novo, v, T0722))
        # Manual ANTERIOR ao IGNORAR segue bloqueado.
        velho = dict(ENA, criado_em=T0722 - 600)
        self.assertIn("IGNORAR", motivo_validacao_plano(velho, v, T0722))
        # Auto segue bloqueado pelo IGNORAR (furo 19/12 intacto).
        auto = dict(ENA, origem="auto", validado_muse=False)
        self.assertIn("IGNORAR", motivo_validacao_plano(auto, v, T0722))
        # ACEITAR mais recente libera auto de novo.
        v2 = v + [{"par": "ENAUSDT", "lado": "BUY", "acao": "ACEITAR",
                   "ts": T0722 - 30}]
        self.assertIsNone(motivo_validacao_plano(auto, v2, T0722))

    def test_planos_malformado_salva_validos(self):
        # Danilo 23/12: um plano quebrado nao derruba os outros.
        vivo = dict(ENA, expira_em="2026-12-20T12:00:00-03:00",
                    margem_pct=5)
        outro = dict(vivo, par="SOLUSDT")
        # falta ]} no fim
        txt = json.dumps({"planos": [vivo, outro]})[:-2]
        planos = pe.carregar_planos_exec(txt, T0722)
        self.assertEqual([x["par"] for x in planos],
                         ["ENAUSDT", "SOLUSDT"])
        # aspa faltante num plano: ele cai, o valido fica
        quebrado = ('{"par":"BTCUSDT","lado":"BUY","zona_min":1,'
                    '"zona_max":2,"stop_pct":1.2,"tp_pct":4.5,'
                    '"margem_pct":5,vol_min":1.0,'
                    '"expira_em":"2026-12-20T12:00:00-03:00",'
                    '"origem":"manual_muse"}')
        txt = '{"planos":[%s,%s]}' % (quebrado, json.dumps(vivo))
        planos = pe.carregar_planos_exec(txt, T0722)
        self.assertEqual([x["par"] for x in planos], ["ENAUSDT"])
        # lixo total segue fail-closed
        self.assertEqual(pe.carregar_planos_exec("{{{", T0722), [])

    def test_bot_cache_ilegivel_limpa_executavel(self):
        bot = (ROOT / "bot_telegram_loop.py").read_text(encoding="utf-8")
        ciclo = bot[bot.index("def _plano_exec_ciclo"):]
        ciclo = ciclo[:ciclo.index("\ndef analisar_e_operar")]
        self.assertIn('planos=[]', ciclo)
        self.assertNotIn("mantidos", ciclo)
        self.assertIn("cache \"\n                    \"executavel limpo", ciclo)


if __name__ == "__main__":
    unittest.main()
