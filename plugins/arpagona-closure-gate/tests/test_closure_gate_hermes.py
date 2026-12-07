"""Recette de bout en bout contre le VRAI Hermès : vrai kanban_db, vrai outil kanban_complete, vrai
registre de hooks avec le plugin chargé par le gestionnaire officiel.

Lancer : HERMES_AGENT_ROOT=~/.openclaw/workspace/hermes-agent \
  $HERMES_AGENT_ROOT/venv/bin/python -m unittest plugins/arpagona-closure-gate/tests/test_closure_gate_hermes.py
Ignorée quand Hermès est introuvable (le CI public n'en a pas). Base jetable ; la base de production n'est jamais ouverte.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(os.environ.get("HERMES_AGENT_ROOT") or Path.home() / ".openclaw/workspace/hermes-agent")
PLUGIN = Path(__file__).resolve().parents[1]
HAVE = (ROOT / "hermes_cli" / "kanban_db.py").is_file() and (sys.version_info >= (3, 11))
BODY = "Mission\n\n## Contexte\nLa note commence par MC_PLAN_V1 suivi d'un espace et d'un objet JSON."


@unittest.skipUnless(HAVE, "Hermès introuvable")
class Hermes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.mkdtemp(prefix="gate-hermes-")
        for k in [k for k in os.environ if k.startswith("HERMES_")]:
            os.environ.pop(k)
        os.environ.update(HERMES_HOME=cls.home, HERMES_KANBAN_HOME=cls.home)
        (Path(cls.home) / "plugins").mkdir()
        shutil.copytree(PLUGIN, Path(cls.home) / "plugins" / "arpagona-closure-gate", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        (Path(cls.home) / "config.yaml").write_text("plugins:\n  enabled:\n    - arpagona-closure-gate\n")
        sys.path.insert(0, str(ROOT))
        try:
            from hermes_cli import kanban_db as kb, kanban_db_connect as kbc, kanban_db_dispatch as kbd, plugins
            from tools import kanban_tools as kt
        except ImportError as exc:   # interpréteur sans les dépendances d'Hermès
            shutil.rmtree(cls.home, ignore_errors=True)
            raise unittest.SkipTest("dépendances Hermès absentes : %s" % exc)
        cls.kb, cls.kbc, cls.kbd, cls.kt, cls.plugins = kb, kbc, kbd, kt, plugins
        kbc.init_db()
        cls.conn = kbc.connect()
        manager = plugins.get_plugin_manager() if hasattr(plugins, "get_plugin_manager") else None
        plugins.discover_plugins() if hasattr(plugins, "discover_plugins") else None
        cls.manager = manager

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        shutil.rmtree(cls.home, ignore_errors=True)

    # -- aides ---------------------------------------------------------------------------------------------------
    def card(self, body=BODY):
        tid = self.kb.create_task(self.conn, title="Mission jetable", body=body, assignee="gpt5", tenant="arpagona")
        task = self.kb.claim_task(self.conn, tid, claimer="banc:%s" % tid)
        os.environ.update(HERMES_KANBAN_TASK=tid, HERMES_KANBAN_RUN_ID=str(task.current_run_id), HERMES_KANBAN_CLAIM_LOCK="banc:%s" % tid)
        return tid, task.current_run_id

    def plan(self, tid, run, done, total=6):
        p = {"steps": [{"label": "étape %d" % i, "done": i <= done} for i in range(1, total + 1)], "next": ""}
        self.assertTrue(self.kbd.heartbeat_worker(self.conn, tid, note="MC_PLAN_V1 " + json.dumps(p), expected_run_id=run))

    def complete(self, tid, **kw):
        """Chemin réel : hooks pre_tool_call, puis l'outil si aucun véto."""
        args = {"task_id": tid, "summary": kw.pop("summary", "Résumé de clôture"), **kw}
        block, new_args = self.plugins._dispatch_pre_tool_call_hooks("kanban_complete", args, task_id=tid)
        if block:
            return "blocked", block
        return "tool", json.loads(self.kt._handle_complete(new_args or args))

    def kinds(self, tid):
        return [e.kind for e in self.kb.list_events(self.conn, tid)]

    def proofs(self, total=6):
        out = []
        for i in range(1, total + 1):
            p = Path(self.home) / ("preuve-%d-%s.md" % (i, time.time_ns()))
            p.write_text("preuve %d" % i)
            out.append({"step": i, "refs": ["file:%s" % p]})
        return {"proofs": out}

    # -- vérifs --------------------------------------------------------------------------------------------------
    def test_plugin_est_charge_par_le_gestionnaire_officiel(self):
        hooks = getattr(self.manager, "_hooks", None) or {}
        names = [getattr(f, "__module__", "") + "." + getattr(f, "__name__", "") for f in hooks.get("pre_tool_call", [])]
        self.assertTrue(any(n.endswith("pre_tool_call") and "closure" in n.lower() or "arpagona" in n.lower() for n in names), names)

    def test_4_sur_6_refuse_carte_reste_en_cours_sans_completed(self):
        tid, run = self.card()
        self.plan(tid, run, 4)
        how, out = self.complete(tid, summary="Contrôle visuel NON FAIT")
        self.assertEqual(how, "blocked")
        self.assertIn("plan_incomplete", out)
        self.assertIn("étape 5", out)
        self.assertEqual(self.kb.get_task(self.conn, tid).status, "running")
        self.assertNotIn("completed", self.kinds(tid))
        self.assertIn("completion_blocked_plan", self.kinds(tid))

    def test_6_sur_6_sans_preuve_refuse(self):
        tid, run = self.card()
        self.plan(tid, run, 6)
        how, out = self.complete(tid)
        self.assertEqual((how, self.kb.get_task(self.conn, tid).status), ("blocked", "running"))
        self.assertIn("proof_missing", out)

    def test_plan_perime_apres_reprise_puis_succes_sans_doublon(self):
        tid, run1 = self.card()
        self.plan(tid, run1, 4)
        self.assertTrue(self.kb.block_task(self.conn, tid, reason="question", kind="needs_input", expected_run_id=run1))
        self.assertTrue(self.kb.unblock_task(self.conn, tid))
        task = self.kb.claim_task(self.conn, tid, claimer="banc:2")
        run2 = task.current_run_id
        self.assertNotEqual(run1, run2)
        os.environ.update(HERMES_KANBAN_RUN_ID=str(run2), HERMES_KANBAN_CLAIM_LOCK="banc:2")
        how, out = self.complete(tid, metadata=self.proofs())
        self.assertEqual(how, "blocked")
        self.assertIn("stale_plan", out)
        self.plan(tid, run2, 6)
        how, res = self.complete(tid, metadata=self.proofs(), artifacts=[])
        self.assertEqual((how, res.get("ok")), ("tool", True), res)
        self.assertEqual(self.kb.get_task(self.conn, tid).status, "done")
        self.assertEqual(self.kinds(tid).count("completed"), 1)
        # un second appel (reprise, double clic) ne crée ni deuxième clôture ni état différent
        how2, out2 = self.complete(tid, metadata=self.proofs())
        self.assertEqual(self.kinds(tid).count("completed"), 1)

    def test_positif_complet_une_seule_cloture(self):
        tid, run = self.card()
        self.plan(tid, run, 6)
        how, res = self.complete(tid, metadata=self.proofs())
        self.assertEqual((how, res.get("ok")), ("tool", True), res)
        self.assertEqual(self.kinds(tid).count("completed"), 1)

    def test_exigences_obligatoires_survivent_a_un_plan_ulterieur_et_au_brief_reecrit(self):
        body = BODY + "\nEXIGENCE E1 : preuve d'affichage bureau et mobile\nEXIGENCE E2 : preuve de livraison distincte de la lecture\n"
        tid, run = self.card(body)

        def publie(labels, done=True):
            p = {"steps": [{"label": l, "done": done} for l in labels], "next": ""}
            self.assertTrue(self.kbd.heartbeat_worker(self.conn, tid, note="MC_PLAN_V1 " + json.dumps(p), expected_run_id=run))
        publie(["Écrire le rapport", "Planifier le brief"])            # 2/2 mais E1/E2 absentes
        kind, res = self.complete(tid, metadata=self.proofs(2))
        self.assertEqual(kind, "blocked")
        self.assertIn("requirement_dropped", str(res))
        self.assertEqual(self.kinds(tid).count("requirement_declared"), 2)
        self.conn.execute("update tasks set body=? where id=?", ("Brief réécrit, plus aucune exigence.", tid))
        self.conn.commit()
        self.complete(tid, metadata=self.proofs(2))         # rejeu : pas de doublon de registre
        self.assertEqual(self.kinds(tid).count("requirement_declared"), 2)
        self.assertEqual(self.complete(tid, metadata=self.proofs(2))[0], "blocked")
        publie(["[E1] Afficher le rapport bureau+mobile", "[E2] Prouver la livraison"])
        kind, res = self.complete(tid, metadata=dict(self.proofs(2), deferred=["livraison à 08:45"]))
        self.assertEqual(kind, "blocked")
        self.assertIn("deferred_proof", str(res))
        kind, res = self.complete(tid, metadata=self.proofs(2))
        self.assertEqual(kind, "tool", res)
        self.assertEqual(self.kinds(tid).count("completed"), 1)

    def test_carte_sans_plan_inchangee(self):
        tid, run = self.card(body="Carte ancienne, aucun contrat de plan.")
        how, res = self.complete(tid)
        self.assertEqual((how, res.get("ok")), ("tool", True), res)

    def test_sortie_worker_zero_sans_cloture_n_est_pas_un_succes(self):
        """Un worker qui sort avec le code 0 sans avoir clos reste une violation de protocole, jamais « terminé »."""
        from hermes_cli import kanban_db_dispatch as kbd
        tid, run = self.card()
        self.plan(tid, run, 4)
        dead = kbd._classify_dead_worker_exit(12345, "banc", exit_code=0, task_id=tid)
        self.assertTrue(dead.protocol_violation)
        self.assertEqual(self.kb.get_task(self.conn, tid).status, "running")
        self.assertNotIn("completed", self.kinds(tid))

    def test_sortie_zero_avec_resume_vide_et_plan_incomplet_refusee(self):
        tid, run = self.card()
        self.plan(tid, run, 4)
        how, out = self.complete(tid, summary=" ")
        # le résumé vide est refusé par l'outil lui-même OU par la garde : jamais de clôture
        self.assertNotEqual(self.kb.get_task(self.conn, tid).status, "done")


if __name__ == "__main__":
    unittest.main()
