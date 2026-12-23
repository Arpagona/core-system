"""Script deploy/atlas/memoire-console.sh : sauvegarde, configuration, retour arrière. Bac à sable, aucun service."""
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "atlas" / "memoire-console.sh"


class ConsoleScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        gate = self.root / "etc" / "hindsight-gate"
        gate.mkdir(parents=True)
        (self.root / "etc" / "arpagona-api").mkdir(parents=True)
        self.gate_json = gate / "gate.json"
        self.original = {"upstream": "http://127.0.0.1:18897", "team_bank": "eq",
                         "tenants": [{"name": "a", "bank": "pa", "port": 18911, "token_sha256": "x"},
                                     {"name": "b", "bank": "pb", "port": 18912, "token_sha256": "y"}]}
        self.gate_json.write_text(json.dumps(self.original), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, check=True):
        env = {**os.environ, "MEMOIRE_SANDBOX": str(self.root)}
        return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, check=check)

    def test_apply_configure_puis_retour_arriere(self):
        before = self.gate_json.read_bytes()
        out = self.run_script("apply").stdout
        self.assertIn("sauvegarde", out)
        gate = json.loads(self.gate_json.read_text())
        token = (self.root / "etc/arpagona-api/memory_console_token").read_text().strip()
        self.assertEqual(len(token), 64)
        self.assertEqual(gate["console"]["token_sha256"], hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, self.gate_json.read_text())          # le portier ne garde que l'empreinte
        self.assertEqual(gate["tenants"], self.original["tenants"])   # les agents ne sont pas touchés
        memory = json.loads((self.root / "etc/arpagona-api/memory.json").read_text())
        self.assertEqual(memory["banks"], {"a": "pa", "b": "pb"})
        self.assertEqual(memory["team_bank"], "eq")
        self.assertNotIn(token, json.dumps(memory))                   # le fichier cite le chemin du jeton, pas le jeton
        self.assertIn("ARPAGONA_MEMORY_FILE", (self.root / "etc/systemd/system/arpagona-api.service.d/memoire.conf").read_text())
        # Rejouer ne change pas le jeton (idempotent).
        self.run_script("configure")
        self.assertEqual((self.root / "etc/arpagona-api/memory_console_token").read_text().strip(), token)
        # Retour arrière : la configuration d'origine revient octet pour octet, le reste disparaît.
        self.assertIn("restauré", self.run_script("rollback").stdout)
        self.assertEqual(self.gate_json.read_bytes(), before)
        self.assertFalse((self.root / "etc/arpagona-api/memory.json").exists())
        self.assertFalse((self.root / "etc/arpagona-api/memory_console_token").exists())

    def test_refuse_un_port_de_console_deja_pris(self):
        env = {**os.environ, "MEMOIRE_SANDBOX": str(self.root), "ARPAGONA_CONSOLE_PORT": "18911"}
        done = subprocess.run(["bash", str(SCRIPT), "apply"], env=env, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("port de console", done.stderr)

    def test_sans_portier_rien_n_est_ecrit(self):
        self.gate_json.unlink()
        done = self.run_script("apply", check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.root / "etc/arpagona-api/memory.json").exists())


if __name__ == "__main__":
    unittest.main()
