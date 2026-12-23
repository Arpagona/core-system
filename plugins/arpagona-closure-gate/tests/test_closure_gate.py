"""Garde de clôture : cas négatifs et positifs sur une base SQLite jetable (aucun Hermès requis).

La recette de bout en bout contre le vrai kanban_db et le vrai outil kanban_complete est dans
test_closure_gate_hermes.py (ignorée si Hermès n'est pas installé : le CI public n'en a pas).
"""
import importlib.util
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("closure_gate", Path(__file__).resolve().parents[1] / "__init__.py")
cg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cg)

MC_BODY = "Brief.\n\n## Contexte\nLa note commence par MC_PLAN_V1 suivi d'un espace et d'un objet JSON."


def make_db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    create table tasks(id text primary key, body text, status text, current_run_id integer);
    create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
    create table task_runs(id integer primary key, task_id text, started_at integer);
    create table task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);
    """)
    return c


def plan(done, total=6, run=1):
    return {"steps": [{"label": "étape %d" % i, "done": i <= done} for i in range(1, total + 1)], "next": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.c = make_db()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.started = int(time.time()) - 60
        self.c.execute("insert into tasks values('t_aaaaaaaa', ?, 'running', 1)", (MC_BODY,))
        self.c.execute("insert into task_runs values(1,'t_aaaaaaaa',?)", (self.started,))

    def publish(self, p, run=1):
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',?,'heartbeat',?,?)",
                       (run, json.dumps({"note": cg.PLAN_MARK + json.dumps(p)}), int(time.time())))

    def file(self, name="livrable.md"):
        p = Path(self.tmp.name) / name
        p.write_text("contenu réel")
        return "file:" + str(p)

    def proofs(self, total=6, extra=None):
        return {"proofs": [{"step": i, "refs": [self.file("f%d.md" % i)]} for i in range(1, total + 1)], **(extra or {})}

    def verdict(self, metadata=None, run=1, owns=True):
        return cg.evaluate(self.c, "t_aaaaaaaa", run_id=run, owns_run=owns, metadata=metadata or {})


class Negatifs(Base):
    def test_4_sur_6_refuse_et_nomme_le_reste(self):
        self.publish(plan(4))
        v = self.verdict(self.proofs())
        self.assertFalse(v["ok"])
        self.assertEqual(v["code"], "plan_incomplete")
        self.assertEqual((v["done"], v["total"]), (4, 6))
        self.assertEqual(v["remaining"], ["étape 5", "étape 6"])
        self.assertIn("étape 6", cg.refusal_message(v, 1))

    def test_6_sur_6_sans_preuve_refuse(self):
        self.publish(plan(6))
        v = self.verdict({})
        self.assertEqual(v["code"], "proof_missing")
        self.assertEqual(sum("aucune preuve" in l for l in v["lines"]), 6)

    def test_6_sur_6_preuve_partielle_refuse_l_etape_manquante(self):
        self.publish(plan(6))
        meta = self.proofs(5)
        v = self.verdict(meta)
        self.assertEqual(v["code"], "proof_missing")
        self.assertTrue(any("étape 6" in l and "aucune preuve" in l for l in v["lines"]))

    def test_preuve_fichier_inexistant_ou_ancien(self):
        self.publish(plan(1, total=1))
        v = self.verdict({"proofs": [{"step": 1, "refs": ["file:/tmp/n-existe-pas-xyz"]}]})
        self.assertEqual(v["code"], "proof_missing")
        old = Path(self.tmp.name) / "vieux.md"
        old.write_text("ancien")
        import os
        os.utime(old, (self.started - 3600, self.started - 3600))
        v = self.verdict({"proofs": [{"step": 1, "refs": ["file:%s" % old]}]})
        self.assertTrue(any("antérieur à ce run" in l for l in v["lines"]))

    def test_exit_0_et_battement_ne_sont_pas_des_preuves(self):
        self.publish(plan(1, total=1))
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',1,'worker_result','{}',1)")
        ev = self.c.execute("select max(id) from task_events").fetchone()[0]
        v = self.verdict({"proofs": [{"step": 1, "refs": ["event:%d" % ev]}]})
        self.assertEqual(v["code"], "proof_missing")
        self.assertTrue(any("n'est pas une preuve" in l for l in v["lines"]))

    def test_texte_court_ou_recopie_refuse(self):
        self.publish(plan(2, total=2))
        v = self.verdict({"proofs": [{"step": 1, "refs": ["text:ok"]},
                                     {"step": 2, "refs": ["text:le meme constat observe sur ecran reel bureau et mobile ok"]},
                                     {"step": 1, "refs": ["text:le meme constat observe sur ecran reel bureau et mobile ok"]}]})
        self.assertEqual(v["code"], "proof_missing")
        self.assertTrue(any("trop court" in l for l in v["lines"]))
        self.assertTrue(any("sert déjà de preuve" in l or "aucune preuve acceptable" in l for l in v["lines"]))

    def test_plan_perime_autre_run(self):
        self.publish(plan(6), run=1)
        self.c.execute("update tasks set current_run_id=2")
        self.c.execute("insert into task_runs values(2,'t_aaaaaaaa',?)", (self.started,))
        v = self.verdict(self.proofs(), run=2)
        self.assertEqual(v["code"], "stale_plan")

    def test_aucun_plan_sur_carte_mc(self):
        v = self.verdict({})
        self.assertEqual(v["code"], "no_plan")

    def test_reste_declare_par_le_worker(self):
        self.publish(plan(6))
        v = self.verdict(self.proofs(extra={"remaining": ["contrôle visuel mobile"]}))
        self.assertEqual(v["code"], "declared_remaining")

    def test_plan_invalide_ignore_comme_mission_control(self):
        self.publish(plan(6))
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',1,'heartbeat',?,?)",
                       (json.dumps({"note": cg.PLAN_MARK + '{"steps":[{"label":"x","done":true,"extra":1}]}'}), int(time.time())))
        self.assertEqual(cg.latest_plan(self.c, "t_aaaaaaaa")["total" if False else "steps"].__len__(), 6)

    def test_escalade_apres_trois_refus(self):
        v = {"code": "plan_incomplete", "lines": ["x"], "action": "a", "remaining": []}
        self.assertNotIn("ne réessaie pas", cg.refusal_message(v, 2))
        self.assertIn("ne réessaie pas", cg.refusal_message(v, 3))


class Positifs(Base):
    def test_dossier_complet_passe(self):
        self.publish(plan(6))
        v = self.verdict(self.proofs())
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["code"], "ok")

    def test_preuves_par_libelle_et_types_varies(self):
        self.publish(plan(3, total=3))
        self.c.execute("insert into task_comments(task_id,author,body,created_at) values('t_aaaaaaaa','gpt5','note',1)")
        self.c.execute("insert into tasks values('t_bbbbbbbb','x','done',NULL)")
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',1,'comment','{}',1)")
        ev = self.c.execute("select max(id) from task_events").fetchone()[0]
        meta = {"proofs": [{"step": "étape 1", "refs": ["commit:abc1234def", "url:https://github.com/Arpagona/core-system/pull/1"]},
                           {"step": 2, "refs": ["card:t_bbbbbbbb", "comment:1"]},
                           {"step": 3, "refs": ["event:%d" % ev, "text:contrôle visuel réel bureau 1440 px et mobile 390 px relu sur capture"]}]}
        self.assertTrue(self.verdict(meta)["ok"], self.verdict(meta))

    def test_carte_sans_plan_ni_contrat_passe(self):
        self.c.execute("update tasks set body='Carte ancienne sans plan'")
        self.assertEqual(self.verdict({})["code"], "not_planned")
        self.assertTrue(self.verdict({})["ok"])

    def test_reviewer_exige_plan_complet_sans_preuves_ni_meme_run(self):
        self.publish(plan(6), run=1)
        self.c.execute("update tasks set status='review', current_run_id=3")
        self.assertTrue(self.verdict({}, run=None, owns=False)["ok"])
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',2,'heartbeat',?,?)",
                       (json.dumps({"note": cg.PLAN_MARK + json.dumps(plan(4))}), int(time.time())))
        self.assertEqual(self.verdict({}, run=None, owns=False)["code"], "plan_incomplete")

    def test_reprise_run_suivant_republie_et_passe(self):
        self.publish(plan(4), run=1)
        self.c.execute("update tasks set current_run_id=2")
        self.c.execute("insert into task_runs values(2,'t_aaaaaaaa',?)", (self.started,))
        self.assertEqual(self.verdict(self.proofs(), run=2)["code"], "stale_plan")
        self.publish(plan(6), run=2)
        self.assertTrue(self.verdict(self.proofs(), run=2)["ok"])


class Branchement(Base):
    def test_autre_outil_ignore_et_erreur_interne_n_empeche_pas(self):
        self.assertIsNone(cg.pre_tool_call(tool_name="kanban_comment", args={}))
        old = cg._connect
        cg._connect = lambda board: (_ for _ in ()).throw(RuntimeError("base illisible"))
        import os
        os.environ["HERMES_KANBAN_TASK"] = "t_aaaaaaaa"
        try:
            with self.assertLogs(cg.logger, "ERROR"):
                self.assertIsNone(cg.pre_tool_call(tool_name="kanban_complete", args={"task_id": "t_aaaaaaaa"}))
        finally:
            cg._connect = old
            os.environ.pop("HERMES_KANBAN_TASK")


if __name__ == "__main__":
    unittest.main()
