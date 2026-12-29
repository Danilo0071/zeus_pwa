# -*- coding: utf-8 -*-
"""Rotina de aprendizado: leitura R2-primeiro, escrita B2+R2 (29/12)."""
import os, sys, tempfile, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agentes"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zeus_r2_espelho as r2
import rotina_diaria as rd

class ClienteFake:
    def __init__(self, objetos=None, cap=False):
        self.objetos = objetos or {}; self.cap = cap; self.downloads = 0; self.puts = {}
    def download_file(self, bucket, key, destino):
        self.downloads += 1
        if self.cap: raise Exception("403 download_cap_exceeded")
        if key not in self.objetos: raise Exception("404 NoSuchKey")
        open(destino, "wb").write(self.objetos[key])
    def put_object(self, Bucket, Key, Body, ContentType):
        if self.cap: raise Exception("403 download_cap_exceeded")
        self.puts[Key] = Body; return {"ETag": "x"}

class TestR2Primeiro(unittest.TestCase):
    def setUp(self):
        self._orig = (r2.baixar, r2.espelhar_put, r2.marcar_cura_b2)
        self.r2_obj = {}; self.cura = []
        r2.baixar = lambda k, getenv=None, **kw: ("ok", self.r2_obj[k]) if k in self.r2_obj else ("ausente", None)
        r2.espelhar_put = lambda k, d, c="x", getenv=None, **kw: bool(self.r2_obj.__setitem__(k, d)) or True
        r2.marcar_cura_b2 = lambda k: self.cura.append(k) or True
    def tearDown(self):
        r2.baixar, r2.espelhar_put, r2.marcar_cura_b2 = self._orig
    def _dest(self):
        fd, p = tempfile.mkstemp(); os.close(fd); return p
    def test_leitura_r2_nao_toca_b2(self):
        self.r2_obj["memoria/fatos.json"] = b'[{"p":"a"}]'
        cli = ClienteFake(cap=True); dest = self._dest()
        ok, det = rd._baixar_memoria(cli, "memoria/fatos.json", dest)
        self.assertTrue(ok); self.assertEqual(cli.downloads, 0)
        self.assertEqual(open(dest, "rb").read(), b'[{"p":"a"}]')
    def test_fallback_b2_e_cura_r2(self):
        cli = ClienteFake({"memoria/fatos.json": b"[]"}); dest = self._dest()
        ok, _ = rd._baixar_memoria(cli, "memoria/fatos.json", dest)
        self.assertTrue(ok); self.assertEqual(self.r2_obj["memoria/fatos.json"], b"[]")
    def test_cap_b2_sem_r2_falha_sem_sobrescrever(self):
        cli = ClienteFake(cap=True); dest = self._dest()
        ok, det = rd._baixar_memoria(cli, "banco/zeus_chat.db", dest)
        self.assertFalse(ok)
    def test_escrita_grava_b2_e_r2(self):
        cli = ClienteFake()
        rd._gravar_memoria(cli, "memoria/fatos.json", "[]", "application/json")
        self.assertEqual(cli.puts["memoria/fatos.json"], b"[]")
        self.assertEqual(self.r2_obj["memoria/fatos.json"], b"[]")
    def test_escrita_cap_b2_vai_so_r2_com_cura(self):
        cli = ClienteFake(cap=True)
        resp = rd._gravar_memoria(cli, "memoria/fatos.json", "[]", "application/json")
        self.assertTrue(resp["r2"]); self.assertEqual(self.r2_obj["memoria/fatos.json"], b"[]")
        self.assertEqual(self.cura, ["memoria/fatos.json"])
    def test_sem_cliente_b2_le_e_grava_r2(self):
        self.r2_obj["memoria/fatos.json"] = b"[]"; dest = self._dest()
        ok, _ = rd._baixar_memoria(None, "memoria/fatos.json", dest)
        self.assertTrue(ok)
        rd._gravar_memoria(None, "memoria/fatos.json", "[1]", "application/json")
        self.assertEqual(self.r2_obj["memoria/fatos.json"], b"[1]")

if __name__ == "__main__":
    unittest.main()
