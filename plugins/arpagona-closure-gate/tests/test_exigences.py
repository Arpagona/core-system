"""Exigences obligatoires d'origine : un plan ultérieur ne peut pas les faire disparaître (banc isolé, SQLite jetable)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_closure_gate import Base, cg  # noqa: E402

BODY = ("Brief.\n\nEXIGENCE E1 : preuve d'affichage du rapport sur bureau et mobile\n"
        "EXIGENCE E2 : preuve de livraison du brief, distincte de la lecture et de la planification\n")


def pl(*steps):
    return {"steps": [{"label": l, "done": d} for l, d in steps], "next": ""}


class Exigences(Base):
    def setUp(self):
        super().setUp()
        self.c.execute("update tasks set body=? where id='t_aaaaaaaa'", (BODY,))

    def proofs_for(self, n):
        return {"proofs": [{"step": i, "refs": [self.file("g%d.md" % i)]} for i in range(1, n + 1)]}

    def test_plan_complet_mais_exigence_absente_refuse(self):
        self.publish(pl(("Écrire le rapport", True), ("Planifier le brief", True), ("Lire le brief", True)))
        v = self.verdict(self.proofs_for(3))
        self.assertFalse(v["ok"])
        self.assertEqual(v["code"], "requirement_dropped")
        self.assertTrue(any("E1" in x for x in v["remaining"]) and any("E2" in x for x in v["remaining"]))

    def test_exigence_retiree_du_brief_reste_obligatoire(self):
        self.c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_aaaaaaaa',1,?,?,1)",
                       (cg.REQ_EVENT, json.dumps({"id": "E1", "text": "preuve d'affichage"})))
        self.c.execute("update tasks set body='Brief réécrit sans exigence.' where id='t_aaaaaaaa'")
        self.publish(pl(("Tout est fait", True)))
        v = self.verdict(self.proofs_for(1))
        self.assertEqual(v["code"], "requirement_dropped")

    def test_exigence_portee_mais_non_faite_refuse(self):
        self.publish(pl(("[E1] Afficher le rapport bureau+mobile", False), ("[E2] Prouver la livraison", True)))
        v = self.verdict(self.proofs_for(2))
        self.assertEqual(v["code"], "requirement_unproven")

    def test_epreuve_differee_refuse(self):
        self.publish(pl(("[E1] Afficher le rapport", True), ("[E2] Prouver la livraison", True)))
        v = self.verdict(dict(self.proofs_for(2), deferred=["livraison Telegram du 08/12, contrôle à 08:45"]))
        self.assertEqual(v["code"], "deferred_proof")

    def test_epreuve_sans_preuve_refuse(self):
        self.publish(pl(("[E1] Afficher le rapport", True), ("[E2] Prouver la livraison", True)))
        v = self.verdict({})
        self.assertEqual(v["code"], "proof_missing")

    def test_vraie_preuve_autorise_et_rejeu_stable(self):
        self.publish(pl(("[E1] Afficher le rapport", True), ("[E2] Prouver la livraison", True)))
        m = self.proofs_for(2)
        self.assertTrue(self.verdict(m)["ok"])
        self.assertTrue(self.verdict(m)["ok"])
        self.assertEqual(self.c.execute("select count(*) from task_events where kind=?", (cg.REQ_EVENT,)).fetchone()[0], 0)

    def test_reviewer_sans_etape_etiquetee_refuse_aussi(self):
        self.publish(pl(("Tout", True)))
        self.assertEqual(self.verdict({}, owns=False)["code"], "requirement_dropped")

    def test_carte_sans_exigence_inchangee(self):
        self.c.execute("update tasks set body=? where id='t_aaaaaaaa'", ("Brief sans exigence.",))
        self.publish(pl(("Tout", True)))
        self.assertTrue(self.verdict(self.proofs_for(1))["ok"])

    def test_carte_exigence_sans_plan_refuse(self):
        self.assertEqual(self.verdict({})["code"], "no_plan")


if __name__ == "__main__":
    unittest.main()
