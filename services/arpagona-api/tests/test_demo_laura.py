"""Recette du module de démonstration autonome (aucun service nécessaire)."""
import ast
import csv
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from arpagona_api import demo_laura as demo

ANCRE = date(2026, 12, 5)
EXCEPTIONS = Counter({k: 1 for k in (
    "double_prelevement", "sans_justificatif", "virement_inconnu", "ecart_remise_cb",
    "facture_double", "seuil_tresorerie",
)})


class DonneesDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = demo.generer(ANCRE)

    def test_determinisme_et_ancre_par_defaut(self):
        with patch.object(demo, "date", wraps=date) as horloge:
            horloge.today.return_value = ANCRE
            self.assertEqual(self.x, demo.generer())
        self.assertEqual(self.x, demo.generer(ANCRE))
        self.assertNotEqual(self.x, demo.generer(ANCRE + timedelta(days=1)))

    def test_sections_json_et_origine_fictive(self):
        def verifier(obj):
            if isinstance(obj, dict):
                self.assertEqual(obj["marque_demo"], "[DEMO]")
                for val in obj.values():
                    verifier(val)
            elif isinstance(obj, list):
                for val in obj:
                    verifier(val)
        for nom in ["entreprise", *demo.ECRANS]:
            with self.subTest(section=nom):
                section = demo.section(self.x, nom)
                verifier(section)
                self.assertEqual(json.loads(json.dumps(section, allow_nan=False)), section)
        for c in self.x["clients"]:
            self.assertRegex(c["email"], r"^[a-z.]+@exemple\.invalid$")
            self.assertIsNone(c["photo"])
        self.assertNotIn("telephone", demo.ENTREPRISE)
        siret = demo.ENTREPRISE["siret"].replace(" ", "")
        somme_luhn = sum(sum(map(int, str(int(c) * (2 if i % 2 == 0 else 1)))) for i, c in enumerate(siret))
        self.assertNotEqual(somme_luhn % 10, 0)
        self.assertTrue(demo.ENTREPRISE["iban"].startswith("FR00 "))
        self.assertTrue(all(b["a"].endswith("exemple.invalid") and not b["envoye"] for b in self.x["brouillons"]))
        self.assertIn("Keune", {s["marque"] for s in self.x["stocks"]})

    def test_module_autonome(self):
        source = Path(demo.__file__).read_text(encoding="utf-8")
        imports = []
        for n in ast.walk(ast.parse(source)):
            if isinstance(n, ast.Import):
                imports.extend(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                self.assertEqual(n.level, 0)
                imports.append(n.module)
        self.assertLessEqual(set(imports), sys.stdlib_module_names)
        self.assertTrue(set(imports).isdisjoint({"socket", "urllib", "smtplib", "imaplib", "subprocess"}))
        self.assertNotIn("mailer", source)

    def test_factures_reglements_tva_et_avoir(self):
        x = self.x
        f = {d["numero"]: d for d in [*x["factures"], x["avoir"]]}
        p = defaultdict(int)
        for regl in x["paiements"]:
            self.assertIn(regl["facture"], f)
            p[regl["facture"]] += regl["montant_cts"]
        self.assertEqual(len(f), 340)
        self.assertEqual(len(x["impayes"]), 3)
        non_encaisse = {d["facture"]: d["montant_cts"] for d in x["impayes"] if d["type"] != "cheque_non_remis"}
        for no, d in f.items():
            self.assertEqual(sum(l["ttc_cts"] for l in d["lignes"]), d["ttc_cts"])
            self.assertEqual(d["ht_cts"] + d["tva_cts"], d["ttc_cts"])
            self.assertAlmostEqual(d["ht_cts"] * .2, d["tva_cts"], delta=1)
            self.assertEqual(d["ttc_cts"], p[no] + non_encaisse.get(no, 0))
        self.assertIn(x["avoir"]["facture_origine"], f)
        self.assertLess(x["avoir"]["ttc_cts"], 0)
        self.assertEqual({p["mode"] for p in x["paiements"]}, {"CB", "especes", "cheque"})
        sans_remise, = [p for p in x["paiements"] if p.get("remis") is False]
        self.assertNotIn("lot", sans_remise)
        self.assertEqual(sum(m["ca_ttc_cts"] for m in x["provisions"]["mois"]), sum(d["ttc_cts"] for d in f.values()))

    def test_csv_et_remises_cb_hebdomadaires(self):
        x = self.x
        exports = {k: list(csv.DictReader(io.StringIO(s), delimiter=";")) for k, s in x["exports_planity"].items()}
        for lignes in exports.values():
            self.assertTrue(lignes)
            self.assertTrue(all(l["marque"] == "[DEMO]" for l in lignes))
        rdv = exports["rendez_vous.csv"]
        self.assertAlmostEqual(sum(r["statut"] != "honore" for r in rdv) / len(rdv), 0.08, delta=0.005)
        self.assertEqual(sum(r["statut"] == "honore" for r in rdv), sum(f["origine"] == "ticket" for f in x["factures"]))
        encaissements = exports["encaissements.csv"]
        cb = defaultdict(int)
        for e in encaissements:
            if e["mode"] == "CB":
                sem = date.fromisoformat(e["date"]).isocalendar()
                cb[f"CB-{sem.year}-S{sem.week:02d}"] += round(float(e["montant_ttc"]) * 100)
        differents = []
        for l in x["banque"]["lignes"]:
            if l["libelle"].startswith("REMISE CB"):
                ref = l["libelle"].split()[-1]
                if l["montant_cts"] != cb[ref]:
                    differents.append(l)
                    self.assertEqual(l["montant_cts"] - cb[ref], l["rapprochement"]["ecart_cts"])
        self.assertEqual(len(differents), 1)
        self.assertEqual(len([l for l in x["lots"] if l["envoye"] and l["type"] == "remise_cb"]),
                         sum(l["libelle"].startswith("REMISE CB") for l in x["banque"]["lignes"]))

    def test_banque_rapprochement_et_seuil(self):
        x = self.x
        bx = x["banque"]
        solde, seuil, franchis = bx["ouverture_cts"], bx["seuil_alerte_cts"], 0
        lignes = bx["lignes"]
        self.assertIn(len(lignes), range(100, 116))
        for l in lignes:
            solde_apres = solde + l["montant_cts"]
            franchis += solde >= seuil > solde_apres
            self.assertEqual(l["solde_cts"], solde_apres)
            self.assertLessEqual(x["debut"], l["date"])
            self.assertLessEqual(l["date"], x["fin"])
            solde = solde_apres
        self.assertEqual(solde, bx["solde_cts"])
        self.assertEqual(franchis, 1)
        self.assertEqual(Counter(e["type"] for e in x["exceptions"]), EXCEPTIONS)
        self.assertEqual(sum(l["rapprochement"]["statut"] == "exception" for l in lignes), 4)
        pieces = [l["rapprochement"]["piece"] for l in lignes if l["rapprochement"]["piece"]]
        self.assertEqual(len(set(pieces)), len(pieces), "Une pièce ne couvre pas deux écritures")
        double, = [f for f in x["fournisseurs"] if f.get("doublon_de")]
        fp = {f["id"]: f for f in x["fournisseurs"]}[double["doublon_de"]]
        self.assertFalse(double["payee"])
        for k in ["numero_fournisseur", "ttc_cts", "fournisseur"]:
            self.assertEqual(fp[k], double[k])

    def test_rapprochement_sensible_au_montant_libelle_date(self):
        l = {"id": "L", "montant_cts": -12345, "date": "2026-01-08", "libelle": "VIR FOURNISSEUR ABC123"}
        p = {"ref": "F", "montant_cts": -12345, "date_attendue": "2026-01-08", "mots": ["FOURNISSEUR", "ABC123"], "reference_libelle": "ABC123",
             "categorie": "stock", "type": "facture_fournisseur"}
        self.assertEqual(demo.rapprocher([l], [p], [])[0]["piece"], "F")
        for k, v in [("montant_cts", -12344), ("libelle", "VIR FOURNISSEUR DEF456"), ("date", "2026-02-01")]:
            self.assertEqual(demo.rapprocher([dict(l, **{k: v})], [p], [])[0]["statut"], "exception")

    def test_stocks_cmup_et_inventaire(self):
        x = self.x
        self.assertEqual(len(x["stocks"]), 30)
        self.assertEqual(sum(s["alerte"] for s in x["stocks"]), 4)
        self.assertEqual(sum(s["ecart_inventaire"] != 0 for s in x["stocks"]), 1)
        titres = [e["titre"] for e in x["agenda"] if e.get("ecran") == "stocks"]
        for marque in ("Keune", "American Crew"):
            nb = sum(s["alerte"] and s["marque"] == marque for s in x["stocks"])
            self.assertIn(f"Préparer le réassort {marque} ({nb} réf.)", titres)
        factures = {f["id"] for f in x["fournisseurs"]}
        for s in x["stocks"]:
            qty, cost = 0, 0.0
            for m in (m for m in x["mouvements_stock"] if m["sku"] == s["sku"]):
                if m["type"] == "entree_achat":
                    self.assertIn(m["doc"], factures)
                if m["type"].startswith("sortie"):
                    qty -= m["qte"]
                else:
                    prix = m["cout_cts"] if m["cout_cts"] is not None else cost
                    cost = (qty * cost + m["qte"] * prix) / (qty + m["qte"])
                    qty += m["qte"]
                self.assertGreaterEqual(qty, 0)
            self.assertEqual(qty, s["initial"] + s["entrees"] - s["sorties"])
            self.assertEqual(qty, s["quantite"])
            self.assertAlmostEqual(qty * cost, s["valeur_cts"], delta=0.5)
            self.assertEqual(qty <= s["seuil"], s["alerte"])

    def test_amortissements_et_provisions(self):
        x = self.x
        first_year = demo.amortissement(36000, 3, date(2025, 3, 7), 2025)
        self.assertEqual(first_year, {"dotation_cts": 9800, "cumul_cts": 9800, "vnc_cts": 26200})
        self.assertEqual(demo.amortissement(36000, 3, date(2025, 3, 7), 2028)["dotation_cts"], 2200)
        vap, = [i for i in x["immobilisations"] if i["origine"] == "achat_periode"]
        self.assertGreaterEqual(vap["mise_en_service"], x["debut"])
        self.assertLessEqual(vap["mise_en_service"], x["fin"])
        self.assertLess(x["charge_sous_seuil"]["ht_cts"], 50000)
        self.assertNotIn(x["charge_sous_seuil"]["facture"], {i.get("facture") for i in x["immobilisations"]})
        p = x["provisions"]
        self.assertEqual(p["tva_a_provisionner_cts"], max(0, p["tva_collectee_cts"] - p["tva_deductible_cts"]))
        self.assertEqual(p["urssaf_brute_cts"], round(p["ca_ht_fenetre_cts"] * p["taux_urssaf"]))
        reserve_urs = max(0, p["urssaf_brute_cts"] - p["urssaf_deja_prelevee_cts"])
        self.assertEqual(p["tresorerie_disponible_cts"], x["banque"]["solde_cts"] - reserve_urs - p["tva_a_provisionner_cts"])

    def test_ancres_variables_et_horaires(self):
        for a in [date(2026, 11, 12), ANCRE, date(2026, 12, 6), date(2027, 1, 2), date(2027, 4, 17)]:
            with self.subTest(ancre=a):
                x = demo.generer(a)
                self.assertEqual(x["fin"] - x["debut"], timedelta(days=90))
                self.assertEqual(Counter(e["type"] for e in x["exceptions"]), EXCEPTIONS)
                self.assertEqual(sum(s["alerte"] for s in x["stocks"]), 4)
                for r in x["rdvs"] + [e for e in x["agenda"] if e["type"] == "rdv"]:
                    self.assertIn(r["date"].weekday(), (1, 2, 3, 4, 5))
                    self.assertNotIn((r["date"].day, r["date"].month), {(1, 11), (11, 11)})
                    ouv, fer = demo.horaires(r["date"])
                    self.assertLessEqual(ouv, r["debut_min"])
                    self.assertLessEqual(r["fin_min"], fer)
                self.assertTrue(all(a <= e["date"] <= a + timedelta(days=13) for e in x["agenda"]))


class AgentDemoTests(unittest.TestCase):
    def test_routage_et_chiffres(self):
        x = demo.generer(ANCRE)
        for q, nom, attendu in [
            ("Catégorise le relevé", "rapprochement", "6 exceptions"),
            ("Quelle provision URSSAF et TVA ?", "provisions", demo.fmt_eur(x["provisions"]["tresorerie_disponible_cts"])),
            ("chiffre d'affaires de novembre", "ventes", "novembre 2026"),
            ("réassort des stocks", "stocks", "4 à réassortir"),
            ("amortissement du vapozone", "immobilisations", "8 immobilisations"),
            ("créneaux libres dimanche", "agenda", "salon fermé"),
            ("quels impayés ?", "relances", "3 règlements"),
            ("export CSV", "exports", "3 exports"),
            ("cap du jour", "briefing", "Cap du jour"),
        ]:
            with self.subTest(q=q):
                r = demo.repondre(x, q)
                self.assertEqual(r["intention"], nom)
                self.assertEqual(r["lien"], demo.ECRANS[nom])
                self.assertIn(attendu, r["texte"])
                self.assertTrue(r["texte"].startswith("[DEMO]"))

    def test_persistence_et_expiration_purge(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "demo.sqlite"
            now = 10000.0
            def horloge():
                return now
            agent = demo.DemoLaura(chemin, horloge=horloge)
            self.assertFalse(agent.etat()["actif"])
            self.assertEqual(agent.activer(ANCRE)["expire_a"], 17200.0)
            agent.traiter_exception("DEMO-X-1")
            agent.approuver_brouillon("DEMO-B-1")
            agent.approuver_brouillon("DEMO-B-1")  # idempotent
            with self.assertRaises(KeyError):
                agent.approuver_brouillon("REF-REELLE")
            agent = demo.DemoLaura(chemin, horloge=horloge)
            self.assertEqual(agent.etat()["actions_faites"], ["DEMO-X-1"])
            self.assertEqual(agent.etat()["brouillons_approuves"], ["DEMO-B-1"])
            self.assertEqual(agent.section("briefing")["exceptions_a_traiter"], 5)
            b = agent.section("brouillons")["brouillons"][0]
            self.assertEqual(b["statut"], "approuve")
            self.assertFalse(b["envoye"])
            self.assertIn("Aucun envoi", agent.repondre("envoie les brouillons")["texte"])
            now = 17199.99
            self.assertTrue(agent.etat()["actif"])
            self.assertEqual(agent.activer(date(2027, 1, 1))["ancre"], ANCRE.isoformat())
            now = 17200.0
            with self.assertRaises(demo.DemoInactive):
                agent.section("ventes")
            self.assertEqual(agent.etat()["statut"], "expire")
            with closing(sqlite3.connect(chemin)) as db, db:
                for table in ("demo_actions", "demo_session"):
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone(), (0,))
            self.assertEqual([e["type"] for e in agent.journal()["evenements"]], ["activation", "expiration"])
            agent.activer(ANCRE)
            agent.approuver_brouillon("DEMO-B-1")
            self.assertEqual(agent.quitter()["statut"], "inactif")
            self.assertNotIn("DEMO-B-1", json.dumps(agent.journal()))

    def test_refus_magasin_non_dedie(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "autre.sqlite"
            with closing(sqlite3.connect(chemin)) as db, db:
                db.execute("CREATE TABLE fixture (marqueur TEXT)")
                db.execute("INSERT INTO fixture VALUES ('SENTINELLE-HORS-DEMO')")
            with self.assertRaises(ValueError):
                demo.DemoLaura(chemin)
            with closing(sqlite3.connect(chemin)) as db, db:
                self.assertEqual(db.execute("SELECT marqueur FROM fixture").fetchall(), [("SENTINELLE-HORS-DEMO",)])


class PrenomSeulTests(unittest.TestCase):
    """Préférence Thibaud 06/12/2026 : la démo ne nomme Laura que par son prénom, nulle part."""
    QUESTIONS = ["bonjour", "CA du mois ?", "anomalies du relevé", "URSSAF et TVA", "quels impayés ?",
                 "export CSV", "cap du jour", "stocks à réassortir", "qui es-tu ?", "le nom de la gérante ?",
                 "écris un mail au fournisseur", "agenda de jeudi"]

    def test_aucun_patronyme_dans_donnees_sections_et_reponses(self):
        for ancre in (ANCRE, date(2027, 3, 14)):
            data = demo.generer(ancre)
            blobs = [json.dumps(data, default=str, ensure_ascii=False)]
            for nom in demo.ECRANS:
                blobs.append(json.dumps(demo.section(data, nom), default=str, ensure_ascii=False))
            for q in self.QUESTIONS:
                blobs.append(json.dumps(demo.repondre(data, q), default=str, ensure_ascii=False))
            texte = "\n".join(blobs)
            self.assertNotRegex(texte, r"(?i)godet")
            self.assertIn("Laura", texte)
            self.assertEqual(demo.ENTREPRISE["exploitante"], "Laura")
            self.assertEqual(demo.ENTREPRISE["nom"], "Écrin de Nuances")

    def test_aucun_patronyme_dans_les_sources_de_la_demo(self):
        racine = Path(__file__).resolve().parents[3]
        for rel in ("services/arpagona-api/arpagona_api/demo_laura.py", "apps/mission-control-web/demo-laura.js",
                    "apps/mission-control-web/demo-laura.css", "docs/DEMO-LAURA.md"):
            self.assertNotRegex((racine / rel).read_text(encoding="utf-8"), r"(?i)godet", rel)


if __name__ == "__main__":
    unittest.main()
