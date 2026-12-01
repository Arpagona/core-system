"""Relances de devis au bon destinataire : détection, réponses, adresse exacte, homonymes, report.

Tout est fictif (domaines .invalid). Aucun courriel réel : l'expéditeur est un double qui enregistre.
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_api import Client, FakeEngine, PASSWORD_A, PASSWORD_B  # noqa: E402
from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.server import App, make_handler, trigger_pass  # noqa: E402
from arpagona_api.store import Store  # noqa: E402

SERVICE = "jeton-de-service-de-test"
JOUR = 86400.0
T0 = 1_800_000_000.0  # instant fixe de référence


class StubMailer:
    sender = "contact@arpagona.invalid"
    allowed_to = ()

    def __init__(self):
        self.sent = []

    def send(self, to, subject, body, message_id=None):
        self.sent.append((to, subject, body))
        return message_id or "<test@arpagona.invalid>"


class RelancesBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        static = Path(self.tmp.name) / "web"
        static.mkdir()
        (static / "index.html").write_text("ok", encoding="utf-8")
        self.engine = FakeEngine()
        self.store = Store(str(Path(self.tmp.name) / "t.db"))
        self.store.add_user("alice", "Alice Fictive", PASSWORD_A)
        self.store.add_user("bruno", "Bruno Fictif", PASSWORD_B)
        self.clock = [T0]
        self.mailer = StubMailer()
        self.app = App(self.store, HermesClient(self.engine.url, "cle-de-test"), static, False, SERVICE,
                       now=lambda: self.clock[0], mailer=self.mailer)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.alice, self.bruno = Client(self.port), Client(self.port)
        self.alice.login("alice", PASSWORD_A)
        self.bruno.login("bruno", PASSWORD_B)
        self.alice_session = self.store.conversation_for(self.store.user_by_login("alice")["id"])["hermes_session_id"]
        self.bruno_session = self.store.conversation_for(self.store.user_by_login("bruno")["id"])["hermes_session_id"]

    def tearDown(self):
        self.server.shutdown(); self.server.server_close()
        self.engine.server.shutdown(); self.engine.server.server_close()
        self.store.close(); self.tmp.cleanup()

    # -- aides ---------------------------------------------------------------
    def api(self, who, method, path, body=None):
        status, raw, _ = who.call(method, path, body)
        return status, json.loads(raw or "{}")

    def internal(self, session, path, body):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        conn.request("POST", path, json.dumps(body), {"X-Arpagona-Service": SERVICE, "X-Hermes-Session": session,
                                                      "Content-Type": "application/json"})
        resp = conn.getresponse()
        out = resp.status, json.loads(resp.read().decode() or "{}")
        conn.close()
        return out

    def devis(self, who=None, ref="D-2026-001", client="Durand Fictif SA", contacts=None, envoye=-10, relance=-3):
        who = who or self.alice
        contacts = contacts if contacts is not None else [{"nom": "Claire Durand", "courriel": "claire.durand@durand-fictif.invalid"}]
        status, body = self.api(who, "POST", "/api/devis", {
            "ref": ref, "client": client, "objet": "200 supports usinés",
            "envoye_le": self.clock[0] + envoye * JOUR, "relance_le": self.clock[0] + relance * JOUR,
            "contacts": contacts})
        self.assertEqual(status, 201, body)
        return body["id"]

    def feed(self, synced_offset=0.0, replies=None, session=None, source="boite-fictive"):
        status, body = self.internal(session or self.alice_session, "/internal/devis/reponses", {
            "source": source, "synchronise_le": self.clock[0] + synced_offset, "reponses": replies or []})
        self.assertEqual(status, 200, body)

    def passe(self):
        return trigger_pass(self.app)

    def relance_de(self, devis_id, who=None):
        status, body = self.api(who or self.alice, "GET", "/api/devis")
        self.assertEqual(status, 200, body)
        row = next(d for d in body["devis"] if d["id"] == devis_id)
        return row["relance"], row

    def count(self, table):
        return self.store._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class DetectionTest(RelancesBase):
    def test_echeance_sans_reponse_propose_et_affiche_l_adresse_exacte(self):
        devis_id = self.devis()
        self.feed()
        self.passe()
        relance, row = self.relance_de(devis_id)
        self.assertEqual(relance["statut"], "proposee")
        self.assertEqual(relance["actions"], ["preparer", "reporter"])
        self.assertEqual([(c["nom"], c["courriel"]) for c in row["contacts"]],
                         [("Claire Durand", "claire.durand@durand-fictif.invalid")])

    def test_avant_echeance_aucune_proposition(self):
        devis_id = self.devis(relance=+2)
        self.feed()
        self.passe()
        relance, _ = self.relance_de(devis_id)
        self.assertIsNone(relance)
        self.assertEqual(self.count("followups"), 0)

    def test_reponse_deja_recue_aucune_relance(self):
        devis_id = self.devis()
        self.feed(replies=[{"ref": "D-2026-001", "recu_le": T0 - 5 * JOUR, "de": "claire.durand@durand-fictif.invalid"}])
        self.passe()
        relance, _ = self.relance_de(devis_id)
        self.assertEqual(relance["statut"], "reponse_recue")
        self.assertEqual(relance["actions"], [])
        status, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": relance["id"]})
        self.assertEqual(status, 409)
        self.assertEqual(self.count("drafts"), 0)

    def test_reponse_anterieure_au_devis_ne_compte_pas(self):
        devis_id = self.devis()
        self.feed(replies=[{"ref": "D-2026-001", "recu_le": T0 - 30 * JOUR, "de": "x@durand-fictif.invalid"}])
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "proposee")

    def test_source_absente_ou_perimee_n_est_pas_une_absence_de_reponse(self):
        devis_id = self.devis()
        self.passe()  # aucune source
        relance, _ = self.relance_de(devis_id)
        self.assertEqual(relance["statut"], "a_verifier")
        self.assertEqual(relance["actions"], ["confirmer", "reporter"])
        status, _ = self.api(self.alice, "POST", "/api/relances/preparer", {"id": relance["id"]})
        self.assertEqual(status, 409)
        self.feed(synced_offset=-2 * JOUR)  # source périmée
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "a_verifier")
        self.assertEqual(self.count("drafts"), 0)

    def test_source_qui_redevient_fraiche_leve_le_doute_sans_doublon(self):
        devis_id = self.devis()
        self.passe()
        premiere = self.relance_de(devis_id)[0]["id"]
        self.feed()
        self.passe()
        relance, _ = self.relance_de(devis_id)
        self.assertEqual((relance["id"], relance["statut"]), (premiere, "proposee"))
        self.assertEqual(self.count("followups"), 1)

    def test_source_qui_devient_perimee_retire_la_proposition(self):
        devis_id = self.devis()
        self.feed()
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "proposee")
        self.clock[0] += 2 * JOUR
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "a_verifier")

    def test_confirmation_humaine_sans_reponse_leve_le_doute(self):
        devis_id = self.devis()
        self.passe()
        status, _ = self.api(self.alice, "POST", "/api/devis/confirmer", {"id": devis_id})
        self.assertEqual(status, 200)
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "proposee")
        self.clock[0] += 2 * JOUR  # la confirmation vieillit aussi
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "a_verifier")

    def test_deux_passages_sont_idempotents(self):
        devis_id = self.devis()
        self.feed()
        self.passe(); self.passe()
        self.assertEqual(self.count("followups"), 1)
        relance, _ = self.relance_de(devis_id)
        status, first = self.api(self.alice, "POST", "/api/relances/preparer", {"id": relance["id"]})
        self.assertEqual(status, 201, first)
        self.passe(); self.passe()
        status, second = self.api(self.alice, "POST", "/api/relances/preparer", {"id": relance["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(second["draft_id"], first["draft_id"])
        self.assertEqual((self.count("followups"), self.count("drafts"), self.count("engagements")), (1, 1, 1))


class DestinataireTest(RelancesBase):
    def proposee(self, **kw):
        devis_id = self.devis(**kw)
        self.feed()
        self.passe()
        return self.relance_de(devis_id)[0]["id"], devis_id

    def test_brouillon_au_bon_contact_avec_adresse_du_dossier(self):
        fu, _ = self.proposee()
        status, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.assertEqual(status, 201, body)
        draft = self.store.draft(body["draft_id"])
        self.assertEqual(draft["target"], "claire.durand@durand-fictif.invalid")
        self.assertEqual(draft["status"], "en_attente")
        self.assertIn("D-2026-001", draft["body"])
        self.assertEqual(self.mailer.sent, [])
        listed = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"]
        self.assertEqual(listed[0]["cible"], "claire.durand@durand-fictif.invalid")
        self.assertEqual(self.relance_de(self.store._db.execute("SELECT quote_id FROM followups").fetchone()[0])[0]["statut"], "preparee")

    def test_homonymes_choix_humain_obligatoire(self):
        contacts = [{"nom": "Jean Martin", "courriel": "jean.martin@martin-sa.invalid"},
                    {"nom": "Jean Martin", "courriel": "jmartin@martin-industrie.invalid"}]
        fu, devis_id = self.proposee(ref="D-2026-002", client="Martin", contacts=contacts)
        relance, row = self.relance_de(devis_id)
        self.assertTrue(relance["choix_obligatoire"])
        self.assertTrue(all(c["homonyme"] for c in row["contacts"]))
        status, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.assertEqual(status, 422)
        self.assertIn("choix", body["error"])
        self.assertEqual(self.count("drafts"), 0)
        choisi = row["contacts"][1]
        status, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu, "contact_id": choisi["id"]})
        self.assertEqual(status, 201, body)
        self.assertEqual(self.store.draft(body["draft_id"])["target"], "jmartin@martin-industrie.invalid")

    def test_adresse_manquante_bloque_sans_inventer(self):
        fu, devis_id = self.proposee(contacts=[{"nom": "Paul Sans-Adresse", "courriel": None}])
        status, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.assertEqual(status, 422)
        self.assertIn("adresse manquante", body["error"])
        self.assertEqual(self.count("drafts"), 0)
        self.assertEqual(self.relance_de(devis_id)[0]["blocage"], "adresse manquante")

    def test_adresse_invalide_refusee_a_la_saisie_du_dossier(self):
        status, body = self.api(self.alice, "POST", "/api/devis", {
            "ref": "D-X", "client": "X", "objet": "o", "envoye_le": T0 - JOUR, "relance_le": T0,
            "contacts": [{"nom": "Nom Seul", "courriel": "Nom Seul"}]})
        self.assertEqual(status, 422)
        self.assertEqual(self.count("quotes"), 0)

    def test_contact_d_un_autre_devis_refuse(self):
        fu, _ = self.proposee()
        autre = self.devis(ref="D-2026-009", contacts=[{"nom": "Autre", "courriel": "autre@autre.invalid"}])
        contact_autre = self.relance_de(autre)[1]["contacts"][0]["id"]
        status, _ = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu, "contact_id": contact_autre})
        self.assertEqual(status, 422)
        self.assertEqual(self.count("drafts"), 0)

    def test_approbation_liee_au_contenu_et_au_destinataire(self):
        fu, _ = self.proposee()
        _, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        self.store._db.execute("UPDATE drafts SET target = 'pirate@evil.invalid' WHERE id = ?", (draft["id"],))
        status, _ = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft["id"], "approve": True, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 409)
        self.assertEqual(self.store.draft(draft["id"])["status"], "en_attente")

    def test_brouillon_libre_sans_adresse_refuse(self):
        eng = self.store.add_engagement(self.store.user_by_login("alice")["id"], "Dupont", "devis", "relancer",
                                        T0, "+0100", "demain", "certain", None)
        status, body = self.internal(self.alice_session, "/internal/drafts",
                                     {"engagement_id": eng, "cible": "Dupont", "corps": "Bonjour"})
        self.assertEqual(status, 422)
        self.assertEqual(self.count("drafts"), 0)
        status, _ = self.internal(self.alice_session, "/internal/drafts",
                                  {"engagement_id": eng, "cible": "achats@durand-fictif.invalid", "corps": "Bonjour"})
        self.assertEqual(status, 201)

    def test_ancien_brouillon_sans_adresse_n_est_pas_approuvable(self):
        uid = self.store.user_by_login("alice")["id"]
        eng = self.store.add_engagement(uid, "Dupont", "devis", "relancer", T0, "+0100", "demain", "certain", None)
        draft_id = self.store.add_draft(eng, uid, "Dupont", "Bonjour", "x" * 64, "ARPAGONA — devis", "contact@arpagona.invalid")
        from arpagona_api.engagements import mail_fingerprint
        fp = mail_fingerprint("Dupont", "ARPAGONA — devis", "Bonjour", "contact@arpagona.invalid")
        self.store._db.execute("UPDATE drafts SET fingerprint=? WHERE id=?", (fp, draft_id))
        status, body = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": fp})
        self.assertEqual(status, 422)
        self.assertIn("adresse manquante", body["error"])
        self.assertEqual(self.store.draft(draft_id)["status"], "en_attente")

    def test_refus_du_brouillon_rouvre_la_proposition_pour_un_autre_contact(self):
        fu, _ = self.proposee()
        _, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        status, _ = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft["id"], "approve": False, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 200)
        status, _ = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.assertEqual(status, 201)
        self.assertEqual(self.count("followups"), 1)

    def test_aucun_envoi_automatique_et_envoi_marque_la_relance(self):
        fu, devis_id = self.proposee()
        self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.passe()
        self.assertEqual(self.mailer.sent, [])
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft["id"], "approve": True, "empreinte": draft["empreinte"]})
        self.assertEqual(self.mailer.sent, [])
        status, _ = self.api(self.alice, "POST", "/api/drafts/send", {"id": draft["id"], "empreinte": draft["empreinte"]})
        self.assertEqual(status, 200)
        self.assertEqual([m[0] for m in self.mailer.sent], ["claire.durand@durand-fictif.invalid"])
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "envoyee")


class ReportTest(RelancesBase):
    def test_report_sans_doublon_puis_reproposition(self):
        devis_id = self.devis()
        self.feed()
        self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        status, body = self.api(self.alice, "POST", "/api/relances/reporter", {"id": fu, "jours": 3})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "reportee")
        self.api(self.alice, "POST", "/api/relances/reporter", {"id": fu, "jours": 3})  # rejoué
        self.passe(); self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "reportee")
        self.clock[0] += 3 * JOUR + 60
        self.feed()
        self.passe(); self.passe()
        relance, _ = self.relance_de(devis_id)
        self.assertEqual((relance["id"], relance["statut"]), (fu, "proposee"))
        self.assertEqual(self.count("followups"), 1)

    def test_report_refuse_hors_bornes(self):
        devis_id = self.devis()
        self.feed(); self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        for jours in (0, -1, 400, "x", None):
            self.assertEqual(self.api(self.alice, "POST", "/api/relances/reporter", {"id": fu, "jours": jours})[0], 400)

    def test_reponse_pendant_le_report_annule_la_relance(self):
        devis_id = self.devis()
        self.feed(); self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        self.api(self.alice, "POST", "/api/relances/reporter", {"id": fu, "jours": 5})
        self.clock[0] += JOUR
        self.feed(replies=[{"ref": "D-2026-001", "recu_le": self.clock[0] - 100, "de": "claire.durand@durand-fictif.invalid"}])
        self.passe()
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "reponse_recue")


class ReponseTardiveTest(RelancesBase):
    def preparee(self):
        devis_id = self.devis()
        self.feed(); self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        _, body = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.clock[0] += 3600
        return devis_id, fu, body["draft_id"]

    def reponse_tardive(self):
        self.feed(replies=[{"ref": "D-2026-001", "recu_le": self.clock[0] - 60, "de": "claire.durand@durand-fictif.invalid"}])

    def test_reponse_avant_preparation(self):
        devis_id = self.devis()
        self.feed(); self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        self.reponse_tardive()  # arrivée sans nouveau passage : la préparation revérifie
        status, _ = self.api(self.alice, "POST", "/api/relances/preparer", {"id": fu})
        self.assertEqual(status, 409)
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "reponse_recue")
        self.assertEqual(self.count("drafts"), 0)

    def test_reponse_apres_brouillon_le_passage_le_refuse(self):
        devis_id, fu, draft_id = self.preparee()
        self.reponse_tardive()
        self.passe()
        self.assertEqual(self.store.draft(draft_id)["status"], "refuse")
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "reponse_recue")

    def test_reponse_apres_brouillon_l_approbation_revérifie(self):
        devis_id, fu, draft_id = self.preparee()
        self.reponse_tardive()  # aucun passage entre-temps
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        status, body = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 409)
        self.assertIn("répondu", body["error"])
        self.assertEqual(self.store.draft(draft_id)["status"], "refuse")

    def test_reponse_apres_approbation_l_envoi_est_bloque(self):
        devis_id, fu, draft_id = self.preparee()
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": draft["empreinte"]})
        self.reponse_tardive()
        status, body = self.api(self.alice, "POST", "/api/drafts/send", {"id": draft_id, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 409)
        self.assertEqual(self.mailer.sent, [])
        self.assertEqual(self.store.draft(draft_id)["status"], "refuse")

    def test_source_perimee_a_l_approbation_pas_d_approbation_dans_le_doute(self):
        devis_id, fu, draft_id = self.preparee()
        self.clock[0] += 3 * JOUR  # source et confirmation périmées
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        status, body = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 409)
        self.assertEqual(self.store.draft(draft_id)["status"], "en_attente")  # ni approuvé ni refusé : à revérifier
        self.feed()
        status, _ = self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": draft["empreinte"]})
        self.assertEqual(status, 200)

    def test_reponse_apres_envoi_ne_change_rien(self):
        devis_id, fu, draft_id = self.preparee()
        draft = self.api(self.alice, "GET", "/api/drafts")[1]["drafts"][0]
        self.api(self.alice, "POST", "/api/drafts/decide", {"id": draft_id, "approve": True, "empreinte": draft["empreinte"]})
        self.api(self.alice, "POST", "/api/drafts/send", {"id": draft_id, "empreinte": draft["empreinte"]})
        self.reponse_tardive(); self.passe()
        self.assertEqual(self.store.draft(draft_id)["status"], "envoye")
        self.assertEqual(self.relance_de(devis_id)[0]["statut"], "envoyee")


class CloisonnementTest(RelancesBase):
    def test_aucun_acces_croise(self):
        devis_id = self.devis()
        self.feed(); self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        self.assertEqual(self.api(self.bruno, "GET", "/api/devis")[1]["devis"], [])
        self.assertEqual(self.api(self.bruno, "POST", "/api/relances/preparer", {"id": fu})[0], 404)
        self.assertEqual(self.api(self.bruno, "POST", "/api/relances/reporter", {"id": fu, "jours": 2})[0], 404)
        self.assertEqual(self.api(self.bruno, "POST", "/api/devis/confirmer", {"id": devis_id})[0], 404)
        self.assertEqual(self.count("drafts"), 0)

    def test_reponses_d_un_compte_n_effacent_pas_la_relance_d_un_autre(self):
        self.devis(who=self.alice)
        self.devis(who=self.bruno, client="Autre Client")  # même référence, autre compte
        self.feed(session=self.alice_session)
        self.feed(session=self.bruno_session, replies=[{"ref": "D-2026-001", "recu_le": T0 - JOUR, "de": "x@autre.invalid"}])
        self.passe()
        mine = self.api(self.alice, "GET", "/api/devis")[1]["devis"][0]["relance"]["statut"]
        theirs = self.api(self.bruno, "GET", "/api/devis")[1]["devis"][0]["relance"]["statut"]
        self.assertEqual((mine, theirs), ("proposee", "reponse_recue"))

    def test_dossier_alimente_par_la_route_de_service_et_flux_futur_refuse(self):
        status, body = self.internal(self.alice_session, "/internal/devis", {
            "ref": "D-SVC", "client": "Service Fictif", "objet": "30 pièces", "envoye_le": T0 - 8 * JOUR,
            "relance_le": T0 - JOUR, "contacts": [{"nom": "Ines Fort", "courriel": "ines.fort@service-fictif.invalid"}]})
        self.assertEqual(status, 201, body)
        status, _ = self.internal(self.alice_session, "/internal/devis/reponses",
                                  {"source": "s", "synchronise_le": T0 + 10 * JOUR, "reponses": []})
        self.assertEqual(status, 400)  # un flux ne se déclare pas à jour d'avance
        self.passe()
        self.assertEqual(self.api(self.alice, "GET", "/api/devis")[1]["devis"][0]["relance"]["statut"], "a_verifier")

    def test_flux_de_reponses_exige_le_service(self):
        status, _ = self.internal("session-inconnue", "/internal/devis/reponses",
                                  {"source": "s", "synchronise_le": T0, "reponses": []})
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
