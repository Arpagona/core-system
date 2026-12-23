"""Devis vocal : route de l'AGENT sur Compta (jeton de service + session), brouillons seulement. Données synthétiques."""
import http.client
import json
import importlib.util
import unittest
from pathlib import Path

from test_perso import Bench, PROFIL
from entites_test import installer as _installer_entites
_installer_entites()

TOKEN = "jeton-service-de-test"


class AgentComptaTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self, "thibaud=compta,pdca,pilotage;mael=pdca")
        self.b.app.service_token = TOKEN
        self.human = self.b.client("thibaud")
        self.b.call(self.human, "POST", "/api/compta/lab3d/profil", PROFIL)
        self.b.call(self.human, "POST", "/api/compta/lab3d/profil_confirmer", {})
        self.b.call(self.human, "POST", "/api/compta/lab3d/client", {"name": "Atelier Martin SARL", "kind": "pro", "address": "1 rue X",
                                                                      "cp": "16000", "ville": "Angoulême", "email": "m@example.invalid"})

    def session(self, login):
        return self.b.store.conversation_for(self.b.store.user_by_login(login)["id"])["hermes_session_id"]

    def agent(self, method, path, body=None, login="thibaud", token=TOKEN, session=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=20)
        headers = {"X-Arpagona-Service": token, "X-Hermes-Session": self.session(login) if session is None else session,
                   "Content-Type": "application/json"}
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = conn.getresponse()
        out = r.status, json.loads(r.read().decode() or "{}")
        conn.close()
        return out

    def vocal(self, **kw):
        return self.agent("POST", "/internal/compta/lab3d/devis_vocal",
                          dict({"client": "chez atelier martin", "montant": "300", "prestation": "Scan 3D fictif", "phrase": "prépare un devis"}, **kw))

    def test_brouillon_cree_visible_a_valider_et_journal(self):
        st, r = self.vocal()
        self.assertEqual((st, r["statut"]), (200, "brouillon_pret"), r)
        st, etat = self.b.call(self.human, "GET", "/api/compta/lab3d")
        self.assertEqual([(x["id"], x["prep"]) for x in etat["a_valider"]], [(r["id"], "a_valider")])
        st, d = self.agent("GET", "/internal/compta/lab3d/doc/%d" % r["id"])
        self.assertEqual((st, d["status"], d["number"]), (200, "brouillon", None))
        st, c = self.agent("POST", "/internal/compta/lab3d/devis_corriger", {"id": r["id"], "montant": "250"})
        self.assertEqual((st, c["ok"]), (200, True), c)
        self.assertEqual(self.b.call(self.human, "GET", "/api/compta/lab3d/doc/%d" % r["id"])[1]["ttc_c"], 30000)   # 250 HT + TVA 20 %
        st, _ = self.agent("POST", "/internal/compta/lab3d/doc_supprimer", {"id": r["id"]})
        self.assertEqual(st, 200)
        self.assertEqual(self.b.call(self.human, "GET", "/api/compta/lab3d")[1]["a_valider"], [])

    def test_question_sans_creation(self):
        st, r = self.vocal(client="Inconnu Total")
        self.assertEqual((st, r["statut"], r["question"]), (200, "question", "client_absent"))
        self.assertEqual(self.b.call(self.human, "GET", "/api/compta/lab3d")[1]["a_valider"], [])

    def test_validation_envoi_et_reglages_refuses_403(self):
        did = self.vocal()[1]["id"]
        for op, body in (("devis_valider", {"id": did}), ("devis_statut", {"id": did, "statut": "envoye"}), ("convertir", {"id": did}),
                         ("emettre", {"id": did}), ("envoye", {"id": did}), ("paiement", {"id": did, "amount": "1"}),
                         ("avoir", {"id": did}), ("profil", {"nom": "X"}), ("profil_confirmer", {}), ("demo_charger", {}),
                         ("doc", {"type": "facture"}), ("client", {"name": "x"})):
            self.assertEqual(self.agent("POST", "/internal/compta/lab3d/" + op, body)[0], 403, op)
        self.assertEqual(self.agent("POST", "/internal/compta/lab3d/inconnue", {})[0], 404)
        d = self.b.call(self.human, "GET", "/api/compta/lab3d/doc/%d" % did)[1]
        self.assertEqual((d["prep"], d["number"]), ("a_valider", None))
        st, v = self.b.call(self.human, "POST", "/api/compta/lab3d/devis_valider", {"id": did})
        self.assertEqual(st, 200, v)

    def test_cloisonnement_par_compte_et_par_jeton(self):
        # mael : module compta non accordé → 404 ; aucune écriture
        st, _ = self.agent("POST", "/internal/compta/lab3d/devis_vocal", {"client": "x", "montant": 1, "prestation": "x"}, login="mael")
        self.assertEqual(st, 404)
        self.assertFalse((self.b.root / "mael").exists() and (self.b.root / "mael" / "compta").exists())
        # mauvais jeton, session inconnue, sans session : 401
        self.assertEqual(self.agent("POST", "/internal/compta/lab3d/devis_vocal", {}, token="mauvais")[0], 401)
        self.assertEqual(self.agent("GET", "/internal/compta/lab3d/doc/1", session="session-inconnue")[0], 401)
        # la base de mael (si elle existait) n'est jamais celle de thibaud
        self.vocal()
        self.assertEqual(self.b.call(self.b.client("mael"), "GET", "/api/compta/lab3d")[0], 404)

    def test_entite_inconnue_et_route_humaine_inchangee(self):
        self.assertEqual(self.agent("POST", "/internal/compta/zzz/devis_vocal", {"client": "x"})[0], 404)
        # l'agent ne passe pas par /api/compta : sans cookie de session, 401
        conn = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=20)
        conn.request("POST", "/api/compta/lab3d/devis_vocal", "{}", {"X-Arpagona-Service": TOKEN, "X-Arpagona": "1", "Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 401)

    def test_outils_du_plugin_de_bout_en_bout(self):
        spec = importlib.util.spec_from_file_location("arpagona_core_plugin", Path(__file__).resolve().parents[3] / "plugins/arpagona-core/__init__.py")
        plug = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plug)
        plug.API_URL = "http://127.0.0.1:%d" % self.b.port
        plug._token = lambda: TOKEN
        names = []

        class Ctx:
            def register_tool(self, **kw):
                names.append(kw["name"])
        plug.register(Ctx())
        for n in ("chercher", "devis_vocal", "devis_corriger", "devis_voir", "devis_annuler"):
            self.assertIn("arpagona_compta_" + n, names)
        sid = self.session("thibaud")
        r = json.loads(plug.compta_chercher({"entite": "lab3d", "nom": "martin"}, session_id=sid))
        self.assertEqual(len(r["clients"]), 1)
        r = json.loads(plug.compta_devis_vocal({"entite": "lab3d", "client": "martin", "montant": "120", "prestation": "Essai", "phrase": "x"}, session_id=sid))
        self.assertEqual(r["statut"], "brouillon_pret")
        c = json.loads(plug.compta_devis_corriger({"entite": "lab3d", "id": r["id"], "ajouter": "Option fictive:2:10"}, session_id=sid))
        self.assertTrue(c["ok"], c)
        v = json.loads(plug.compta_devis_voir({"entite": "lab3d", "id": r["id"]}, session_id=sid))
        self.assertEqual(len(v["lines"]), 2)
        self.assertIn("error", json.loads(plug.compta_devis_vocal({"entite": "autre"}, session_id=sid)))
        self.assertIn("error", json.loads(plug.compta_devis_vocal({"entite": "lab3d"}, session_id="")))
        self.assertTrue(json.loads(plug.compta_devis_annuler({"entite": "lab3d", "id": r["id"]}, session_id=sid))["ok"])


if __name__ == "__main__":
    unittest.main()
