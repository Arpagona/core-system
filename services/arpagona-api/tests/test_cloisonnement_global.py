"""Atlas T3 — test global de cloisonnement entre les trois comptes (thibaud, mael, stephane).

Chaque compte reçoit un marqueur synthétique dans chaque famille de données (devis, tâche et compte rendu, message,
engagement, journal, Compta pour le seul compte autorisé). Pour CHAQUE paire (A lit, B possède) et CHAQUE route de
lecture, le marqueur de B n'apparaît jamais dans la réponse destinée à A. Aucune donnée réelle.
"""
import itertools
import json
import time
import unittest

from test_perso import Bench, PW
from entites_test import installer as _installer_entites
_installer_entites()

LECTURES = ("/api/me", "/api/devis", "/api/comptes-rendus", "/api/tasks", "/api/missions", "/api/conversation",
            "/api/engagements", "/api/drafts", "/api/audit", "/api/memoire", "/api/compta", "/api/pdca", "/api/pilotage")
COMPTES = tuple(PW)


def marque(login):
    return f"MARQUEUR-GLOBAL-{login.upper()}-3e8d"


class CloisonnementGlobalTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self, "thibaud=compta,pdca,pilotage")
        s = self.b.store
        now = time.time()
        for login in COMPTES:
            uid = s.user_by_login(login)["id"]
            m = marque(login)
            s.add_quote(uid, "D-" + m, "Client " + m, "Objet " + m, now - 9 * 86400, now - 86400, [("Contact " + m, f"{login}@example.invalid")])
            conv = s.conversation_for(uid)
            msg = s.add_message(conv["id"], "user", "Message " + m)
            task = s.add_task(uid, conv["id"], msg, "Tâche " + m, "fin " + m, "brief " + m)
            s.finish_task(task, uid, "terminee", "Résultat " + m)
            s.add_engagement(uid, "Client " + m, "Sujet " + m, "Décision " + m, now + 86400, "Europe/Paris", "demain", "certain", None)
            s.audit(uid, "test_global", m)
        c = self.b.client("thibaud")
        status, _ = self.b.call(c, "POST", "/api/compta/lab3d/client", {"name": marque("thibaud") + "-COMPTA"})
        self.assertIn(status, (200, 201))

    def lire(self, login, path):
        c = self.b.client(login)
        status, data, _, _ = self.b.raw(c, "GET", path)
        return status, data.decode("utf-8", "replace")

    def test_chaque_compte_voit_ses_propres_donnees(self):
        for login in COMPTES:
            for path in ("/api/devis", "/api/comptes-rendus", "/api/tasks", "/api/engagements"):
                status, text = self.lire(login, path)
                self.assertEqual(status, 200, (login, path))
                self.assertIn(marque(login), text, (login, path))

    def test_aucune_fuite_dans_aucune_paire(self):
        for lecteur, proprietaire in itertools.permutations(COMPTES, 2):
            for path in LECTURES:
                if path == "/api/audit" and self.b.store.user_by_login(lecteur)["role"] == "admin":
                    continue  # exception documentée : le journal est global pour l'administrateur (voir test dédié)
                _, text = self.lire(lecteur, path)
                self.assertNotIn(marque(proprietaire), text, f"{lecteur} lit {path} : fuite de {proprietaire}")

    def test_modules_perso_reserves_au_compte_autorise(self):
        for login in ("mael", "stephane"):
            for path in ("/api/compta", "/api/pdca", "/api/pilotage", "/api/compta/lab3d/etat"):
                self.assertEqual(self.lire(login, path)[0], 404, (login, path))
            self.assertEqual(json.loads(self.lire(login, "/api/me")[1])["perso"], [])
        self.assertEqual(json.loads(self.lire("thibaud", "/api/me")[1])["perso"], ["compta", "pdca", "pilotage"])

    def test_lectures_sans_session_refusees(self):
        anon = self.b.client()
        for path in LECTURES:
            self.assertEqual(self.b.raw(anon, "GET", path)[0], 401, path)

    def test_journal_global_pour_l_administrateur_seulement(self):
        self.assertEqual(self.b.store.user_by_login("thibaud")["role"], "admin")
        _, admin_text = self.lire("thibaud", "/api/audit")
        self.assertIn(marque("mael"), admin_text, "exception connue : l'administrateur lit le journal de tous")
        for login in ("mael", "stephane"):
            _, text = self.lire(login, "/api/audit")
            self.assertIn(marque(login), text)
            for autre in COMPTES:
                if autre != login:
                    self.assertNotIn(marque(autre), text, (login, autre))

    def test_un_administrateur_ne_lit_pas_les_autres(self):
        self.b.store.set_role("mael", "admin")
        for path in ("/api/devis", "/api/comptes-rendus", "/api/tasks", "/api/conversation", "/api/engagements"):
            _, text = self.lire("mael", path)
            for autre in ("thibaud", "stephane"):
                self.assertNotIn(marque(autre), text, (path, autre))


if __name__ == "__main__":
    unittest.main()
