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

    def test_ignorar_vence_manual_e_auto(self):
        v = [{"par": "ENAUSDT", "lado": "BUY", "acao": "IGNORAR",
              "ts": T0722 - 60}]
        self.assertIn("IGNORAR", motivo_validacao_plano(ENA, v, T0722))
        auto = dict(ENA, origem="auto", validado_muse=False)
        self.assertIn("IGNORAR", motivo_validacao_plano(auto, v, T0722))
        # ACEITAR mais recente libera manual de novo
        v2 = v + [{"par": "ENAUSDT", "lado": "BUY", "acao": "ACEITAR",
                   "ts": T0722 - 30}]
        self.assertIsNone(motivo_validacao_plano(ENA, v2, T0722))

    def test_bot_cache_ilegivel_limpa_executavel(self):
        bot = (ROOT / "bot_telegram_loop.py").read_text(encoding="utf-8")
        ciclo = bot[bot.index("def _plano_exec_ciclo"):]
        ciclo = ciclo[:ciclo.index("\ndef analisar_e_operar")]
        self.assertIn('planos=[]', ciclo)
        self.assertNotIn("mantidos", ciclo)
        self.assertIn("cache \"\n                    \"executavel limpo", ciclo)


if __name__ == "__main__":
    unittest.main()
