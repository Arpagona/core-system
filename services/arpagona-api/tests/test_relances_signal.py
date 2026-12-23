"""Signal spontané des relances : la proposition arrive dans la conversation, sans ouvrir « Relances »."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_relances import JOUR, T0, RelancesBase  # noqa: E402


class SignalSpontaneTest(RelancesBase):
    def fil(self, user="alice"):
        uid = self.store.user_by_login(user)["id"]
        conv = self.store.conversation_for(uid)
        return [m["content"] for m in self.store.messages(conv["id"]) if "Relance à proposer" in m["content"]]

    def test_proposition_annoncee_dans_la_conversation_sans_ouvrir_relances(self):
        self.devis()
        self.feed()
        self.passe()
        notes = self.fil()
        self.assertEqual(len(notes), 1)
        self.assertIn("D-2026-001", notes[0])
        self.assertIn("claire.durand@durand-fictif.invalid", notes[0])
        self.assertIn("rien n'est envoyé", notes[0].lower())
        self.assertEqual(self.mailer.sent, [])

    def test_deux_passages_un_seul_message(self):
        self.devis()
        self.feed()
        self.passe(); self.passe(); self.passe()
        self.assertEqual(len(self.fil()), 1)

    def test_source_non_verifiable_aucun_signal(self):
        self.devis()
        self.passe()
        self.assertEqual(self.fil(), [])

    def test_reponse_recue_aucun_signal(self):
        self.devis()
        self.feed(replies=[{"ref": "D-2026-001", "recu_le": T0 - 5 * JOUR, "de": "claire.durand@durand-fictif.invalid"}])
        self.passe()
        self.assertEqual(self.fil(), [])

    def test_doute_leve_par_confirmation_declenche_le_signal_une_fois(self):
        devis_id = self.devis()
        self.passe()
        self.assertEqual(self.fil(), [])
        status, body = self.api(self.alice, "POST", "/api/devis/confirmer", {"id": devis_id})
        self.assertEqual(status, 200, body)
        self.passe(); self.passe()
        self.assertEqual(len(self.fil()), 1)

    def test_report_puis_reproposition_un_nouveau_signal_sans_doublon(self):
        devis_id = self.devis()
        self.feed()
        self.passe()
        fu = self.relance_de(devis_id)[0]["id"]
        self.api(self.alice, "POST", "/api/relances/reporter", {"id": fu, "jours": 3})
        self.passe(); self.passe()
        self.assertEqual(len(self.fil()), 1)
        self.clock[0] += 3 * JOUR + 60
        self.feed()
        self.passe(); self.passe()
        self.assertEqual(len(self.fil()), 2)

    def test_homonymes_le_signal_ne_choisit_pas(self):
        self.devis(contacts=[{"nom": "Jean Martin", "courriel": "jmartin@a.invalid"},
                             {"nom": "Jean Martin", "courriel": "j.martin@b.invalid"}])
        self.feed()
        self.passe()
        note = self.fil()[0]
        self.assertIn("choisir", note)
        self.assertEqual(self.count("drafts"), 0)

    def test_adresse_manquante_signal_de_blocage(self):
        self.devis(contacts=[{"nom": "Sans Adresse", "courriel": None}])
        self.feed()
        self.passe()
        note = self.fil()[0]
        self.assertIn("adresse manquante", note)
        self.assertEqual(self.count("drafts"), 0)

    def test_pas_de_fuite_entre_comptes(self):
        self.devis()
        self.feed()
        self.passe()
        self.assertEqual(len(self.fil("alice")), 1)
        self.assertEqual(self.fil("bruno"), [])


if __name__ == "__main__":
    unittest.main()
