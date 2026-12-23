"""Atlas T3 — parité du reste : Comptes rendus par compte, ligne « source des réponses » des relances.

Cloisonnement : un compte ne voit jamais les comptes rendus ni la source de réponses d'un autre. Données synthétiques.
"""
import json
import time
import unittest

import test_tasks as base
from test_tasks import wait_for


class PariteTest(base.TasksTest):
    def finish(self, login, title, text, status="completed"):
        task_id, c = self.launch(login, title=title)
        run = self.run_of(task_id, login)
        self.engines[login].runs[run] = text
        self.engines[login].status[run] = status
        wait_for(lambda: self.store.task(task_id, self.uid(login))["status"] != "en_cours")
        return task_id, c

    def reports(self, c, query=""):
        status, raw, _ = c.call("GET", "/api/comptes-rendus" + query)
        return status, json.loads(raw)

    def test_etat_vide_propre(self):
        c = self.client("alice")
        status, body = self.reports(c)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"items": [], "vide": True, "suite": None})

    def test_une_tache_terminee_devient_un_compte_rendu_et_une_tache_ouverte_non(self):
        self.launch("alice", title="Encore en cours")
        task_id, c = self.finish("alice", "Veille prix", "Prix : 10, 12, 15")
        status, body = self.reports(c)
        self.assertEqual(status, 200)
        self.assertFalse(body["vide"])
        self.assertEqual([i["titre"] for i in body["items"]], ["Veille prix"])
        item = body["items"][0]
        self.assertEqual((item["cle"], item["type"], item["statut"], item["texte"]),
                         (f"tache:{task_id}", "tache", "terminee", "Prix : 10, 12, 15"))

    def test_cloisonnement_comptes_rendus(self):
        _, alice = self.finish("alice", "Secrète d'Alice", "Marqueur-synthetique-alice")
        bruno = self.client("bruno")
        status, body = self.reports(bruno)
        self.assertEqual((status, body["items"], body["vide"]), (200, [], True))
        self.assertNotIn("alice", json.dumps(body).lower())
        self.assertEqual(len(self.reports(alice)[1]["items"]), 1)
        self.store.set_role("bruno", "admin")
        self.assertEqual(self.reports(self.client("bruno"))[1]["items"], [], "l'administrateur ne lit pas non plus")

    def test_pagination_et_borne(self):
        c = None
        for n in range(3):
            _, c = self.finish("alice", f"T{n}", f"r{n}")
            time.sleep(0.01)
        status, page = self.reports(c, "?limite=2")
        self.assertEqual(len(page["items"]), 2)
        self.assertIsNotNone(page["suite"])
        status, rest = self.reports(c, f"?limite=2&avant={page['suite']}")
        self.assertEqual(len(rest["items"]), 1)
        self.assertFalse(rest["vide"])
        self.assertEqual(self.reports(c, "?limite=abc&avant=zz")[0], 200)

    def test_sans_session_refuse(self):
        from test_api import Client
        self.assertEqual(Client(self.port).call("GET", "/api/comptes-rendus")[0], 401)

    def test_source_des_reponses_par_compte(self):
        alice, bruno = self.client("alice"), self.client("bruno")
        for c in (alice, bruno):
            self.assertEqual(json.loads(c.call("GET", "/api/devis")[1])["source"],
                             {"configuree": False, "source": None, "derniere_lecture": None, "a_jour": False})
        self.store.set_feed(self.uid("alice"), "messagerie-alice", time.time())
        src = json.loads(alice.call("GET", "/api/devis")[1])["source"]
        self.assertTrue(src["configuree"] and src["a_jour"])
        self.assertEqual(src["source"], "messagerie-alice")
        self.assertFalse(json.loads(bruno.call("GET", "/api/devis")[1])["source"]["configuree"])
        self.store.set_feed(self.uid("alice"), "messagerie-alice", time.time() - 10 * 86400)
        # MAX(synced_at) : un flux plus ancien n'efface pas le récent
        self.assertTrue(json.loads(alice.call("GET", "/api/devis")[1])["source"]["a_jour"])


# Les tests hérités de TasksTest tournent dans leur propre fichier : ici, seulement le fixture.
for _name in [n for n in dir(base.TasksTest) if n.startswith("test_")]:
    setattr(PariteTest, _name, None)

if __name__ == "__main__":
    unittest.main()
