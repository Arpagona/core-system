"""Source unique « À toi » + boucle de clôture : décision réellement ouverte, preuves au fil de l'eau,
requalification en blocage technique et arrêt de la boucle de tentatives.

Aucun Hermès requis : un kanban_db minimal est injecté dans sys.modules.
"""
import contextlib
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("closure_gate_v3", Path(__file__).resolve().parents[1] / "__init__.py")
cg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cg)

TASK = "t_66d937a0"
MC_BODY = "Brief. MC_PLAN_V1 dans la note."


def _install_fake_kanban_db():
    hub = sys.modules.get("hermes_cli") or types.ModuleType("hermes_cli")
    db = types.ModuleType("hermes_cli.kanban_db")

    @contextlib.contextmanager
    def write_txn(conn):
        yield conn
        conn.commit()

    def _append_event(conn, task_id, kind, payload, run_id=None):
        conn.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)",
                     (task_id, run_id, kind, json.dumps(payload), int(time.time())))

    def block_task(conn, task_id, *, reason=None, kind=None, expected_run_id=None):
        conn.execute("update tasks set status='blocked', block_kind=? where id=?", (kind, task_id))
        conn.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)",
                     (task_id, expected_run_id, "blocked", json.dumps({"kind": kind, "reason": reason}), int(time.time())))
        conn.commit()
        return True

    db.write_txn, db._append_event, db.block_task = write_txn, _append_event, block_task
    hub.kanban_db = db
    sys.modules["hermes_cli"] = hub
    sys.modules["hermes_cli.kanban_db"] = db


class Base(unittest.TestCase):
    def setUp(self):
        _install_fake_kanban_db()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "k.db"
        c = sqlite3.connect(self.db)
        c.executescript("""
        create table tasks(id text primary key, title text, body text, status text, block_kind text, current_run_id integer);
        create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
        create table task_runs(id integer primary key, task_id text, started_at integer, claim_lock text, worker_pid integer);
        create table task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);
        """)
        self.started = int(time.time()) - 60
        c.execute("insert into tasks values(?, 'Titre', ?, 'running', NULL, 1)", (TASK, MC_BODY))
        c.execute("insert into task_runs values(1, ?, ?, 'claim', 4242)", (TASK, self.started))
        c.commit(); c.close()
        self.qcm = root / "qcm"; (self.qcm / "sets").mkdir(parents=True)
        self._env = {k: os.environ.get(k) for k in ("GONA_QCM_DIR", "HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID")}
        os.environ["GONA_QCM_DIR"] = str(self.qcm)
        os.environ["HERMES_KANBAN_TASK"] = TASK
        os.environ["HERMES_KANBAN_RUN_ID"] = "1"
        self._owned, self._connect = cg._owned_task, cg._connect
        cg._owned_task = lambda: TASK
        cg._connect = lambda board=None: sqlite3.connect(self.db)
        self.addCleanup(self._restore)

    def _restore(self):
        cg._owned_task, cg._connect = self._owned, self._connect
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def sql(self, q, *a):
        c = sqlite3.connect(self.db); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r

    def publish(self, steps_done, total=1, run=1):
        p = {"steps": [{"label": "étape %d" % i, "done": i <= steps_done} for i in range(1, total + 1)], "next": ""}
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)",
                 TASK, run, "heartbeat", json.dumps({"note": cg.PLAN_MARK + json.dumps(p)}), int(time.time()))

    def open_decision(self):
        lot = "lot-test"
        (self.qcm / "liens.json").write_text(json.dumps({"carte:%s" % TASK: {"lot": lot, "carte": TASK, "board": "gona", "etat": "ouvert"}}))
        (self.qcm / "sets" / (lot + ".json")).write_text(json.dumps({"id": lot, "items": [{"id": "q1", "question": "On continue ?"}]}))

    def answer_all(self, lot="lot-test"):
        (self.qcm / "answers.jsonl").write_text(json.dumps({"set": lot, "item": "q1", "choice": "oui"}) + "\n")


class SourceUniqueAToi(Base):
    def test_decision_ouverte_exige_un_lot_ouvert_non_repondu(self):
        self.assertFalse(cg.decision_atoi_ouverte(TASK, "gona"))
        self.open_decision()
        self.assertTrue(cg.decision_atoi_ouverte(TASK, "gona"))
        self.answer_all()
        self.assertFalse(cg.decision_atoi_ouverte(TASK, "gona"))
        (self.qcm / "answers.jsonl").write_text("")
        self.assertTrue(cg.decision_atoi_ouverte(TASK, "gona"))
        (self.qcm / "liens.json").write_text(json.dumps({"carte:%s" % TASK: {"etat": "ferme"}}))
        self.assertFalse(cg.decision_atoi_ouverte(TASK, "gona"))
        # Board Pilotage : la carte en attente EST listée dans « À décider » de l'onglet « À toi ».
        self.assertTrue(cg.decision_atoi_ouverte(TASK, "default"))

    def test_needs_input_sans_decision_est_requalifie_en_blocage_technique(self):
        r = cg.pre_tool_call("kanban_block", {"kind": "needs_input", "reason": "Travail fini, garde sans preuves."})
        self.assertEqual(r["action"], "modify")
        self.assertEqual(r["args"]["kind"], "capability")
        self.assertIn("aucune décision ouverte", r["args"]["reason"])
        self.assertIn("Travail fini", r["args"]["reason"])

    def test_needs_input_avec_vraie_decision_ouverte_passe(self):
        self.open_decision()
        self.assertIsNone(cg.pre_tool_call("kanban_block", {"kind": "needs_input", "reason": "Choisir A ou B."}))

    def test_autres_kinds_ne_sont_pas_touches(self):
        self.assertIsNone(cg.pre_tool_call("kanban_block", {"kind": "transient", "reason": "budget de tour"}))
        self.assertIsNone(cg.pre_tool_call("kanban_block", {"kind": "capability", "reason": "panne"}))


class PreuvesAuFilDeLEau(Base):
    def test_commentaire_mc_proof_v1_pendant_le_run_suffit_sans_metadata(self):
        self.publish(1, 1)
        proof = {"step": 1, "refs": ["text:constat vérifié sur la cible, 40 caractères minimum."]}
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)",
                 TASK, "gpt5", "MC_PROOF_V1 " + json.dumps(proof), int(time.time()))
        v = cg.evaluate(sqlite3.connect(self.db), TASK, run_id=1, owns_run=True, metadata={})
        self.assertTrue(v["ok"], v)

    def test_commentaire_anterieur_au_run_ne_prouve_rien(self):
        self.publish(1, 1)
        proof = {"step": 1, "refs": ["text:constat vérifié sur la cible, 40 caractères minimum."]}
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)",
                 TASK, "gpt5", "MC_PROOF_V1 " + json.dumps(proof), self.started - 500)
        v = cg.evaluate(sqlite3.connect(self.db), TASK, run_id=1, owns_run=True, metadata={})
        self.assertFalse(v["ok"]); self.assertEqual(v["code"], "proof_missing")

    def test_metadata_proofs_et_commentaire_ne_creent_pas_de_doublon_de_refus(self):
        self.publish(1, 1)
        proof = {"step": 1, "refs": ["text:constat vérifié sur la cible, 40 caractères minimum."]}
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)",
                 TASK, "gpt5", "MC_PROOF_V1 " + json.dumps(proof), int(time.time()))
        v = cg.evaluate(sqlite3.connect(self.db), TASK, run_id=1, owns_run=True, metadata={"proofs": [proof]})
        self.assertTrue(v["ok"], v)


class BoucleDeTentatives(Base):
    def test_4_refus_identiques_bloquent_en_technique_pour_gona_sans_nouvelle_tentative(self):
        self.publish(1, 1)
        for i in range(cg.LOOP_BREAK_AFTER):
            r = cg.pre_tool_call("kanban_complete", {"task_id": TASK, "board": "gona"})
            self.assertEqual(r["action"], "block")
        self.assertIn("BLOCAGE TECHNIQUE pour GONA", r["message"])
        self.assertIn("N'appelle plus kanban_complete", r["message"])
        row = self.sql("select status, block_kind from tasks where id=?", TASK)[0]
        self.assertEqual(row, ("blocked", "capability"))
        events = self.sql("select payload from task_events where task_id=? and kind=?", TASK, cg.EVENT_KIND)
        self.assertEqual(len(events), cg.LOOP_BREAK_AFTER)
        # 5e appel : réponse statique, aucun nouvel événement, aucun nouveau blocage
        r2 = cg.pre_tool_call("kanban_complete", {"task_id": TASK, "board": "gona"})
        self.assertEqual(r2["action"], "block"); self.assertIn("déjà transmise à GONA", r2["message"])
        events2 = self.sql("select payload from task_events where task_id=? and kind=?", TASK, cg.EVENT_KIND)
        self.assertEqual(len(events2), cg.LOOP_BREAK_AFTER)

    def test_refus_differents_ne_cassent_pas_la_boucle(self):
        self.publish(1, 1)
        cg.pre_tool_call("kanban_complete", {"task_id": TASK, "board": "gona"})
        # changement réel : preuve postée en commentaire -> la clôture passe
        proof = {"step": 1, "refs": ["text:constat vérifié sur la cible, 40 caractères minimum."]}
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)",
                 TASK, "gpt5", "MC_PROOF_V1 " + json.dumps(proof), int(time.time()))
        self.assertIsNone(cg.pre_tool_call("kanban_complete", {"task_id": TASK, "board": "gona"}))

    def test_message_de_refus_ne_pousse_plus_vers_needs_input(self):
        self.publish(1, 1)
        conn = sqlite3.connect(self.db)
        v = cg.evaluate(conn, TASK, run_id=1, owns_run=True, metadata={})
        msg = cg.refusal_message(v, 3)
        self.assertIn("kind='capability'", msg)
        self.assertNotIn("kanban_block(kind='needs_input'", msg)
        self.assertIn("MC_PROOF_V1", msg)


if __name__ == "__main__":
    unittest.main()
