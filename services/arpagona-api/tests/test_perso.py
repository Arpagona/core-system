"""Modules personnels par compte (Compta, PDCA, Stratégie) : accès, cloisonnement, parcours.

Données synthétiques seulement. Trois comptes : « thibaud » autorisé, « mael » et « stephane » non.
Un second banc autorise aussi « mael » (compta seule) pour prouver que les bases sont séparées.
"""
import http.client
import json
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

from arpagona_api.hermes import HermesClient
from arpagona_api.perso import Perso, parse_grants
from arpagona_api.server import App, make_handler
from arpagona_api.store import Store
from test_api import Client
from entites_test import installer as _installer_entites
_installer_entites()

PW = {"thibaud": "mot-de-passe-thibaud-1", "mael": "mot-de-passe-mael-1", "stephane": "mot-de-passe-stephane-1"}
PROFIL = {"forme": "ei", "nom": "Titulaire Fictif", "siren": "123456782", "adresse": "1 rue Fictive", "cp": "16000",
          "ville": "Faux-Ville", "tva_regime": "assujetti", "tva_intra": "FR11123456782", "email": "titulaire@example.invalid"}
MARQUEUR_T = "MARQUEUR-SYNTH-THIBAUD-7f3a"
MARQUEUR_M = "MARQUEUR-SYNTH-MAEL-91c2"


class FakeKanban:
    def __init__(self, cards):
        self.cards = cards

    def call(self, op, data):
        if op == "list":
            return 200, list(self.cards.values())
        return (200, {"task": self.cards[data["id"]]}) if data.get("id") in self.cards else (404, {"error": "x"})


class Bench:
    """Un serveur d'API avec les trois comptes et des modules personnels réglés par ``grants``."""

    def __init__(self, test, grants, perso=True):
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        (base / "web").mkdir()
        (base / "web" / "index.html").write_text("<title>x</title>", encoding="utf-8")
        self.root = base / "perso"
        self.store = Store(str(base / "t.db"))
        for login, password in PW.items():
            self.store.add_user(login, login.capitalize(), password)
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle"), base / "web", False)
        self.cards = {"t_synth01": {"id": "t_synth01", "title": "Projet synthétique", "status": "ready", "tenant": "arpagona", "priority": 9,
                                    "body": "Prochaine action : Appeler le client fictif.\nÉchéance : %s\n" % (date.today() + timedelta(days=3)).strftime("%d/%m/%Y")}}
        if perso:
            self.app.perso = Perso(self.root, parse_grants(grants), kanban_for=lambda login: FakeKanban(self.cards))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        test.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def client(self, login=None):
        c = Client(self.port)
        if login:
            assert c.login(login, PW[login]) == 200
        return c

    def raw(self, client, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {"X-Arpagona": "1"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if client.cookie:
            headers["Cookie"] = client.cookie
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        resp = conn.getresponse()
        data = resp.read()
        out = (resp.status, data, resp.getheader("Content-Type"), resp.getheader("Content-Security-Policy"))
        conn.close()
        return out

    def call(self, client, method, path, body=None):
        status, data, _, _ = self.raw(client, method, path, body)
        try:
            return status, json.loads(data.decode("utf-8"))
        except ValueError:
            return status, data


class GrantsTest(unittest.TestCase):
    def test_defaut_thibaud_seul(self):
        self.assertEqual(parse_grants(None), {"thibaud": ("pdca", "pilotage")})   # Compta : jamais accordée par défaut

    def test_lecture_et_rejets(self):
        g = parse_grants("laura=compta,inconnu;thibaud=pilotage,compta; ;../x=compta;MAEL=")
        self.assertEqual(g, {"laura": ("compta",), "thibaud": ("compta", "pilotage")})
        self.assertEqual(parse_grants(""), {})

    def test_chemin_de_compte_refuse_les_evasions(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Perso(tmp, {})
            for bad in ("../x", "a/b", "", ".", "Thib"):
                with self.assertRaises(ValueError):
                    p.home(bad)


class AccessTest(unittest.TestCase):
    def setUp(self):
        self.b = Bench(self, "thibaud=compta,pdca,pilotage")

    def test_sans_session_401(self):
        anon = self.b.client()
        for path in ("/api/compta", "/api/pdca", "/api/pilotage"):
            self.assertEqual(self.b.raw(anon, "GET", path)[0], 401, path)

    def test_comptes_non_autorises_404_partout_et_rien_cree(self):
        for login in ("mael", "stephane"):
            c = self.b.client(login)
            me = self.b.call(c, "GET", "/api/me")[1]
            self.assertEqual(me["perso"], [], login)
            for path in ("/api/compta", "/api/compta/lab3d", "/api/compta/lab3d/pdf/1", "/api/compta/lab3d/recettes.csv",
                         "/api/pdca", "/api/pilotage"):
                self.assertEqual(self.b.raw(c, "GET", path)[0], 404, (login, path))
            for path, body in (("/api/compta/lab3d/profil", PROFIL), ("/api/compta/lab3d/client", {"name": MARQUEUR_M}),
                               ("/api/pdca/importer", {"config": {"domaines": {}}}), ("/api/pilotage/cocher", {"id": "a1", "fait": True}),
                               ("/api/pilotage/importer", {"state": {}}), ("/api/pilotage/action", {"titre": "x"})):
                self.assertEqual(self.b.raw(c, "POST", path, body)[0], 404, (login, path))
        # Même réponse qu'une route inconnue, et aucun dossier n'a été créé pour eux.
        self.assertEqual(self.b.raw(self.b.client("mael"), "GET", "/api/inexistant")[1], self.b.raw(self.b.client("mael"), "GET", "/api/compta")[1])
        self.assertFalse((self.b.root / "mael").exists())
        self.assertFalse((self.b.root / "stephane").exists())

    def test_compte_autorise_voit_ses_modules(self):
        c = self.b.client("thibaud")
        self.assertEqual(self.b.call(c, "GET", "/api/me")[1]["perso"], ["compta", "pdca", "pilotage"])
        self.assertEqual(self.b.raw(c, "GET", "/api/compta")[0], 200)
        self.assertEqual(self.b.raw(c, "GET", "/api/pdca")[0], 200)
        self.assertEqual(self.b.raw(c, "GET", "/api/pilotage")[0], 200)
        mode = (self.b.root / "thibaud").stat().st_mode & 0o777
        self.assertEqual(mode, 0o700)

    def test_sans_marqueur_navigateur_refus_en_ecriture(self):
        c = self.b.client("thibaud")
        conn = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=10)
        conn.request("POST", "/api/compta/lab3d/client", json.dumps({"name": "x"}), {"Content-Type": "application/json", "Cookie": c.cookie})
        self.assertEqual(conn.getresponse().status, 400)
        conn.close()

    def test_instance_sans_modules_tout_404(self):
        b = Bench(self, "thibaud=compta", perso=False)
        self.assertEqual(b.raw(b.client("thibaud"), "GET", "/api/compta")[0], 404)
        self.assertEqual(b.call(b.client("thibaud"), "GET", "/api/me")[1]["perso"], [])

    def test_module_non_accorde_reste_ferme_meme_pour_un_compte_autorise_ailleurs(self):
        b = Bench(self, "thibaud=pilotage")
        c = b.client("thibaud")
        self.assertEqual(b.raw(c, "GET", "/api/pilotage")[0], 200)
        self.assertEqual(b.raw(c, "GET", "/api/compta")[0], 404)
        self.assertEqual(b.raw(c, "GET", "/api/pdca")[0], 404)


class CompteSepareTest(unittest.TestCase):
    """Deux comptes autorisés : chacun sa base, son fichier ; le marqueur de l'un n'existe jamais chez l'autre."""

    def setUp(self):
        self.b = Bench(self, "thibaud=compta,pdca,pilotage;mael=compta,pilotage,pdca")
        self.t, self.m = self.b.client("thibaud"), self.b.client("mael")

    def test_compta_bases_separees(self):
        b = self.b
        for c in (self.t, self.m):
            self.assertEqual(b.call(c, "POST", "/api/compta/lab3d/profil", PROFIL)[0], 200)
        self.assertEqual(b.call(self.t, "POST", "/api/compta/lab3d/client", {"name": MARQUEUR_T, "kind": "pro", "address": "2 rue X", "siren": "987654321"})[0], 200)
        self.assertEqual(b.call(self.m, "POST", "/api/compta/lab3d/client", {"name": MARQUEUR_M, "kind": "pro", "address": "3 rue Y", "siren": "987654321"})[0], 200)
        dbs = {login: (b.root / login / "compta" / "lab3d" / "compta.db") for login in ("thibaud", "mael")}
        self.assertNotEqual(dbs["thibaud"], dbs["mael"])
        for login, path in dbs.items():
            self.assertTrue(path.is_file(), login)
        raw = {login: p.read_bytes() for login, p in dbs.items()}
        self.assertIn(MARQUEUR_T.encode(), raw["thibaud"])
        self.assertNotIn(MARQUEUR_M.encode(), raw["thibaud"])
        self.assertIn(MARQUEUR_M.encode(), raw["mael"])
        self.assertNotIn(MARQUEUR_T.encode(), raw["mael"])
        # Aucun octet du marqueur de l'un dans tout le dossier de l'autre (WAL compris).
        for login, other in (("thibaud", MARQUEUR_M), ("mael", MARQUEUR_T)):
            for f in (b.root / login).rglob("*"):
                if f.is_file():
                    self.assertNotIn(other.encode(), f.read_bytes(), (login, f.name))

    def test_pilotage_et_pdca_par_compte(self):
        b = self.b
        today = date.today().isoformat()
        self.assertEqual(b.call(self.t, "POST", "/api/pilotage/action", {"titre": MARQUEUR_T, "date": today, "type": "contact", "resultat": "message_envoye"})[0], 201)
        snap_t = b.call(self.t, "GET", "/api/pilotage")[1]
        snap_m = b.call(self.m, "GET", "/api/pilotage")[1]
        self.assertIn(MARQUEUR_T, json.dumps(snap_t))
        self.assertNotIn(MARQUEUR_T, json.dumps(snap_m))
        conf = {"domaines": {"arpagona": {"nom": "ARPAGONA", "tenant": "arpagona", "projets": [
            {"id": "p1", "nom": MARQUEUR_M, "suite": [{"action": "Faire un essai", "duree": "30 min", "carte": "t_synth01"}]}]}}}
        self.assertEqual(b.call(self.m, "POST", "/api/pdca/importer", {"config": conf})[0], 200)
        self.assertEqual(b.call(self.t, "GET", "/api/pdca")[1], {"enabled": False})
        pm = b.call(self.m, "GET", "/api/pdca")[1]
        self.assertTrue(pm["enabled"])
        self.assertIn(MARQUEUR_M, json.dumps(pm))
        files = {p.relative_to(b.root).parts[0] for p in b.root.rglob("pdca.json")}
        self.assertEqual(files, {"mael"})
        self.assertNotIn(MARQUEUR_M, json.dumps(b.call(self.t, "GET", "/api/pilotage")[1]))

    def test_demo_compta_ne_traverse_pas(self):
        b = self.b
        self.assertEqual(b.call(self.t, "POST", "/api/compta/lab3d/demo_charger", {})[0], 200)
        self.assertGreater(len(b.call(self.t, "GET", "/api/compta/lab3d?demo=1")[1]["docs"]), 0)
        self.assertEqual(len(b.call(self.m, "GET", "/api/compta/lab3d?demo=1")[1]["docs"]), 0)


class ParcoursTest(unittest.TestCase):
    """Parcours complet d'un compte autorisé : émetteur, devis, facture, encaissement, avoir, PDF, relance, seuils."""

    def setUp(self):
        self.b = Bench(self, "thibaud=compta,pdca,pilotage")
        self.c = self.b.client("thibaud")

    def post(self, path, body=None):
        return self.b.call(self.c, "POST", path, body or {})

    def test_facture_complete(self):
        b = self.b
        self.assertEqual(self.post("/api/compta/lab3d/profil", PROFIL)[0], 200)
        self.assertFalse(b.call(self.c, "GET", "/api/compta/lab3d")[1]["pret"])
        self.assertEqual(self.post("/api/compta/lab3d/profil_confirmer")[0], 200)
        self.assertTrue(b.call(self.c, "GET", "/api/compta/lab3d")[1]["pret"])
        cl = self.post("/api/compta/lab3d/client", {"name": "Client Fictif", "kind": "pro", "address": "2 rue X", "cp": "16000", "ville": "V", "siren": "987654321"})[1]
        doc = self.post("/api/compta/lab3d/doc", {"type": "facture", "client_id": cl["id"], "lines": [{"desc": "Prestation fictive", "qty": "2", "pu_ht": "50", "tva": "20"}]})[1]
        self.assertIsNone(doc["number"])
        emise = self.post("/api/compta/lab3d/emettre", {"id": doc["id"]})
        self.assertEqual(emise[0], 200)
        number = emise[1]["number"]
        self.assertRegex(number, r"^FA-L3D-\d{4}-0001$")
        pdf = b.raw(self.c, "GET", "/api/compta/lab3d/pdf/%d" % doc["id"])
        self.assertEqual(pdf[0], 200)
        self.assertTrue(pdf[1].startswith(b"%PDF"))
        self.assertEqual(pdf[2], "application/pdf")
        self.assertIn("default-src 'self'", pdf[3])
        pay = self.post("/api/compta/lab3d/paiement", {"id": doc["id"], "amount": "120", "mode": "virement"})
        self.assertEqual(pay[0], 200, pay)
        etat = b.call(self.c, "GET", "/api/compta/lab3d")[1]
        self.assertIn("tableau", etat)
        csv = b.raw(self.c, "GET", "/api/compta/lab3d/recettes.csv")
        self.assertEqual(csv[0], 200)
        self.assertIn(number.encode(), csv[1])
        self.assertTrue(b.call(self.c, "GET", "/api/compta/lab3d/controle")[1]["ok"])
        # Facture émise = verrouillée : l'avoir est la seule correction.
        av = self.post("/api/compta/lab3d/avoir", {"id": doc["id"], "reason": "Erreur fictive"})
        self.assertEqual(av[0], 200, av)

    def test_emetteur_logo_reglable_et_refus_d_un_logo_inconnu(self):
        resume = self.b.call(self.c, "GET", "/api/compta")[1]
        self.assertIn("logo-lab3d.png", resume["logos"])
        ok = self.post("/api/compta/arpagona/profil", dict(PROFIL, logo="logo-lab3d.png"))
        self.assertEqual(ok[0], 200)
        self.assertEqual(ok[1]["profil"]["logo"], "logo-lab3d.png")
        refus = self.post("/api/compta/arpagona/profil", dict(PROFIL, logo="../../etc/passwd"))
        self.assertEqual(refus[0], 422)
        self.assertEqual(self.post("/api/compta/arpagona/profil", dict(PROFIL, logo=""))[0], 200)

    def test_entite_inconnue_404_et_requete_invalide(self):
        self.assertEqual(self.b.raw(self.c, "GET", "/api/compta/inconnue")[0], 404)
        self.assertEqual(self.b.raw(self.c, "GET", "/api/compta/lab3d/pdf/abc")[0], 400)
        self.assertEqual(self.b.raw(self.c, "POST", "/api/compta/lab3d/inconnu", {})[0], 404)

    def test_pilotage_vide_puis_action_cochee(self):
        b = self.b
        snap = b.call(self.c, "GET", "/api/pilotage")[1]
        self.assertTrue(snap["enabled"])
        self.assertEqual(snap["calcul"]["total"], 0)
        today = date.today().isoformat()
        a = self.post("/api/pilotage/action", {"titre": "Envoyer un message fictif", "date": today, "type": "contact", "resultat": "message_envoye"})
        self.assertEqual(a[0], 201)
        r = self.post("/api/pilotage/cocher", {"id": a[1]["action"]["id"], "fait": True})
        self.assertEqual((r[0], r[1]["points"]), (200, 10))
        self.assertEqual(b.call(self.c, "GET", "/api/pilotage")[1]["calcul"]["total"], 10)
        self.assertEqual(self.post("/api/pilotage/action", {"titre": "", "date": today, "type": "contact"})[0], 422)
        self.assertEqual(self.post("/api/pilotage/action", {"titre": "x", "date": "pas-une-date", "type": "contact"})[0], 422)
        # 4e action le même jour : le contrat (3 max) refuse, rien n'est écrit.
        for i in range(2):
            self.assertEqual(self.post("/api/pilotage/action", {"titre": "t%d" % i, "date": today, "type": "contact"})[0], 201)
        self.assertEqual(self.post("/api/pilotage/action", {"titre": "trop", "date": today, "type": "contact"})[0], 409)

    def test_pdca_import_validation_et_cartes_du_compte(self):
        b = self.b
        self.assertEqual(self.post("/api/pdca/importer", {"config": {"pas": "bon"}})[0], 422)
        self.assertEqual(self.post("/api/pdca/importer", {"config": {"domaines": {"d": {"projets": [{"nom": "sans id"}]}}}})[0], 422)
        conf = {"domaines": {"arpagona": {"nom": "ARPAGONA", "tenant": "arpagona", "projets": [
                    {"id": "p1", "nom": "Projet un", "suite": [{"action": "Appeler", "duree": "10 min", "carte": "t_synth01"}]}]},
                "lab3d": {"nom": "LAB3D", "tenant": "lab3d", "projets": [
                    {"id": "p2", "nom": "Projet deux", "suite": [{"action": "Autre", "duree": "5 min", "carte": "t_synth01"}]}]}}}
        self.assertEqual(self.post("/api/pdca/importer", {"config": conf})[1]["projets"], 2)
        snap = b.call(self.c, "GET", "/api/pdca")[1]
        p1 = snap["domaines"]["arpagona"]["projets"][0]
        self.assertEqual(p1["prochaine"]["carte"]["id"], "t_synth01")
        # Carte d'un autre tenant : écartée et signalée, jamais affichée dans le domaine lab3d.
        p2 = snap["domaines"]["lab3d"]["projets"][0]
        self.assertIsNone(p2["prochaine"])
        self.assertTrue(any("écartée" in e for e in p2["erreurs"]))
        prog = b.call(self.c, "GET", "/api/pilotage")[1]["calcul"]["projets"]
        self.assertIsInstance(prog, list)


if __name__ == "__main__":
    unittest.main()
