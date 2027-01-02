import sqlite3, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import backend_api, relances
from relances import Relances, RelanceError, CommandSource

J = 86400.0
T0 = 1_800_000_000.0


class FakeSource:
    """Source de réponses fictive : lecture seule, jamais d'envoi."""
    name = 'boite-fictive'

    def __init__(self):
        self.ok, self.messages, self.calls = True, [], []

    def fetch(self, since, addresses):
        self.calls.append((since, list(addresses)))
        return {'ok': self.ok, 'detail': '' if self.ok else 'boîte injoignable', 'messages': list(self.messages)}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.be = backend_api.ApiBackend(t / 'chat.db', None, 'gpt5')
        self.clock = [T0]; self.src = FakeSource()
        self.r = Relances(self.be, t / 'relances.db', self.src, now=lambda: self.clock[0])
        self.chat = t / 'chat.db'

    def tearDown(self): self.tmp.cleanup()

    def devis(self, ref='D-1', contacts=None, envoye=-10, relance=-3, fictif=True):
        contacts = contacts if contacts is not None else [{'nom': 'Claire Durand', 'courriel': 'claire.durand@durand-fictif.invalid'}]
        return self.r.add_quote(ref, 'Durand Fictif SA', '200 supports', T0 + envoye * J, T0 + relance * J, contacts, fictif=fictif)

    def signals(self):
        c = sqlite3.connect(self.chat)
        try:
            return [r[0] for r in c.execute("select text from messages where role='notice' and kind='relance'")]
        finally: c.close()

    def statut(self, ref='D-1'):
        v = next(d for d in self.r.snapshot()['devis'] if d['ref'] == ref)
        return v['relance'] and v['relance']['statut'], v

    def go(self):
        self.r.sync_replies(); return self.r.scan()


class Detection(Base):
    def test_sans_reponse_verifiee_propose_et_signale_une_fois(self):
        self.devis(); self.go()
        self.assertEqual(self.statut()[0], 'proposee')
        self.assertEqual(len(self.signals()), 1)
        self.assertIn('claire.durand@durand-fictif.invalid', self.signals()[0])
        self.assertIn('Rien n’est envoyé', self.signals()[0])

    def test_avant_echeance_rien(self):
        self.devis(relance=+2); self.go()
        self.assertIsNone(self.statut()[0]); self.assertEqual(self.signals(), [])

    def test_reponse_recue_aucune_relance_ni_signal(self):
        self.devis(); self.src.messages = [{'from': 'claire.durand@durand-fictif.invalid', 'received_at': T0 - 5 * J}]
        self.go()
        self.assertEqual(self.statut()[0], 'reponse_recue'); self.assertEqual(self.signals(), [])

    def test_reponse_avant_le_devis_ne_compte_pas(self):
        self.devis(); self.src.messages = [{'from': 'claire.durand@durand-fictif.invalid', 'received_at': T0 - 20 * J}]
        self.go(); self.assertEqual(self.statut()[0], 'proposee')

    def test_collegue_du_meme_domaine_compte_comme_reponse_mais_pas_gmail(self):
        self.devis(); self.src.messages = [{'from': 'paul@durand-fictif.invalid', 'received_at': T0 - 5 * J}]
        self.go(); self.assertEqual(self.statut()[0], 'reponse_recue')
        self.devis('D-2', contacts=[{'nom': 'Marc', 'courriel': 'marc@gmail.com'}])
        self.src.messages = [{'from': 'autre@gmail.com', 'received_at': T0 - 5 * J}]
        self.go(); self.assertEqual(self.statut('D-2')[0], 'proposee')

    def test_source_en_echec_etat_inconnu_pas_de_relance_pas_de_signal(self):
        self.devis(); self.src.ok = False; self.go()
        self.assertEqual(self.statut()[0], 'a_verifier'); self.assertEqual(self.signals(), [])
        self.assertEqual(self.statut()[1]['reponse']['etat'], 'inconnu')

    def test_sans_source_configuree_inconnu(self):
        self.r.source = None; self.devis(); self.go()
        self.assertEqual(self.statut()[0], 'a_verifier'); self.assertEqual(self.signals(), [])

    def test_source_perimee_n_est_pas_une_absence(self):
        self.devis(); self.go(); self.assertEqual(self.statut()[0], 'proposee')
        self.src.ok = False; self.clock[0] += 4 * 3600
        self.r.sync_replies(); self.r.scan()
        self.assertEqual(self.statut()[0], 'a_verifier')

    def test_source_qui_revient_leve_le_doute_un_seul_signal(self):
        self.devis(); self.src.ok = False; self.go(); self.assertEqual(self.signals(), [])
        self.src.ok = True; self.go(); self.go(); self.go()
        self.assertEqual(self.statut()[0], 'proposee'); self.assertEqual(len(self.signals()), 1)

    def test_confirmation_humaine_leve_le_doute(self):
        self.r.source = None; qid = self.devis(); self.go(); self.assertEqual(self.statut()[0], 'a_verifier')
        self.r.confirm(qid); self.r.scan(); self.r.scan()
        self.assertEqual(self.statut()[0], 'proposee'); self.assertEqual(len(self.signals()), 1)

    def test_passages_repetes_idempotents_et_redemarrage(self):
        self.devis(); self.go(); self.go(); self.go()
        self.assertEqual(len(self.signals()), 1)
        fu = self.r.snapshot()['devis'][0]['relance']['id']
        t = Path(self.tmp.name)
        be2 = backend_api.ApiBackend(t / 'chat.db', None, 'gpt5')       # redémarrage du service
        r2 = Relances(be2, t / 'relances.db', self.src, now=lambda: self.clock[0])
        r2.sync_replies(); r2.scan(); r2.scan()
        self.assertEqual(len(self.signals()), 1)
        self.assertEqual(self.r.snapshot()['devis'][0]['relance']['id'], fu)
        c = sqlite3.connect(t / 'relances.db'); self.assertEqual(c.execute('select count(*) from followups').fetchone()[0], 1); c.close()

    def test_mirroir_telegram_jamais_pour_les_dossiers_fictifs(self):
        seen = []; self.be.mirror = lambda *a: seen.append(a)
        self.devis(fictif=True); self.go(); self.assertEqual(seen, [])
        self.devis('D-R', fictif=False); self.go()
        self.assertEqual(len(seen), 1)


class Boucle(Base):
    def test_tick_relit_plus_vite_tant_qu_une_preuve_manque(self):
        self.devis(); self.src.ok = False
        self.r.tick(); n = len(self.src.calls)
        self.clock[0] += relances.RETRY_EVERY_S + 1; self.src.ok = True
        self.r.tick()
        self.assertGreater(len(self.src.calls), n)               # relecture avant les 10 min
        self.assertEqual(self.statut()[0], 'proposee'); self.assertEqual(len(self.signals()), 1)

    def test_tick_ne_relit_pas_sans_besoin(self):
        self.devis(relance=+5); self.r.tick(); n = len(self.src.calls)
        self.clock[0] += 200; self.r.tick()
        self.assertEqual(len(self.src.calls), n)


class Destinataire(Base):
    def test_brouillon_adresse_exacte_du_dossier_sans_envoi(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']
        out = self.r.prepare(fid)
        self.assertEqual(out['brouillon']['a'], 'claire.durand@durand-fictif.invalid')
        self.assertEqual(self.statut()[0], 'preparee')
        again = self.r.prepare(fid); self.assertTrue(again['deja_fait'])
        c = sqlite3.connect(Path(self.tmp.name) / 'relances.db'); self.assertEqual(c.execute('select count(*) from followups').fetchone()[0], 1); c.close()

    def test_homonymes_choix_obligatoire_puis_bon_contact(self):
        self.devis(contacts=[{'nom': 'Jean Martin', 'courriel': 'jmartin@a.invalid'}, {'nom': 'Jean Martin', 'courriel': 'j.martin@b.invalid'}])
        self.go(); v = self.statut()[1]; fid = v['relance']['id']
        self.assertTrue(all(c['homonyme'] for c in v['contacts'])); self.assertTrue(v['relance']['choix_obligatoire'])
        with self.assertRaises(RelanceError) as e: self.r.prepare(fid)
        self.assertEqual(e.exception.status, 422)
        self.assertEqual(self.statut()[0], 'proposee')
        self.assertEqual(self.r.prepare(fid, v['contacts'][1]['id'])['brouillon']['a'], 'j.martin@b.invalid')

    def test_contact_d_un_autre_devis_refuse(self):
        self.devis(); other = self.devis('D-2', contacts=[{'nom': 'Autre', 'courriel': 'o@x.invalid'}]); self.go()
        foreign = next(d for d in self.r.snapshot()['devis'] if d['ref'] == 'D-2')['contacts'][0]['id']
        fid = self.statut('D-1')[1]['relance']['id']
        with self.assertRaises(RelanceError): self.r.prepare(fid, foreign)

    def test_adresse_manquante_bloque(self):
        self.devis(contacts=[{'nom': 'Sans Adresse', 'courriel': None}]); self.go()
        v = self.statut()[1]; self.assertEqual(v['relance']['blocage'], 'adresse manquante')
        self.assertIn('adresse manquante', self.signals()[0])
        with self.assertRaises(RelanceError) as e: self.r.prepare(v['relance']['id'])
        self.assertEqual(e.exception.status, 422)

    def test_adresse_invalide_refusee_a_la_saisie(self):
        with self.assertRaises(RelanceError): self.devis(contacts=[{'nom': 'X', 'courriel': 'pas-une-adresse'}])


class ReportEtReponseTardive(Base):
    def test_report_sans_doublon_puis_nouveau_signal(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']
        self.r.snooze(fid, 3); self.r.snooze(fid, 3)
        self.go(); self.go(); self.assertEqual(self.statut()[0], 'reportee'); self.assertEqual(len(self.signals()), 1)
        self.clock[0] += 3 * J + 60; self.go(); self.go()
        self.assertEqual(self.statut()[0], 'proposee'); self.assertEqual(len(self.signals()), 2)
        self.assertEqual(self.statut()[1]['relance']['id'], fid)

    def test_report_hors_bornes(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']
        for bad in (0, 61, '3', 2.5):
            with self.assertRaises(RelanceError): self.r.snooze(fid, bad)

    def test_reponse_pendant_le_report_annule(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']; self.r.snooze(fid, 3)
        self.src.messages = [{'from': 'claire.durand@durand-fictif.invalid', 'received_at': T0 + 1 * J}]
        self.clock[0] += 2 * J; self.go(); self.assertEqual(self.statut()[0], 'reponse_recue')

    def test_reponse_avant_preparation_refuse_et_annule(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']
        self.src.messages = [{'from': 'claire.durand@durand-fictif.invalid', 'received_at': T0 - 1 * J}]
        with self.assertRaises(RelanceError) as e: self.r.prepare(fid)
        self.assertEqual(e.exception.status, 409); self.assertEqual(self.statut()[0], 'reponse_recue')

    def test_source_morte_a_la_preparation_pas_de_relance_dans_le_doute(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']
        self.src.ok = False; self.clock[0] += 4 * 3600
        with self.assertRaises(RelanceError) as e: self.r.prepare(fid)
        self.assertEqual(e.exception.status, 409); self.assertEqual(self.statut()[0], 'a_verifier')

    def test_reponse_apres_texte_prepare_l_annule(self):
        self.devis(); self.go(); fid = self.statut()[1]['relance']['id']; self.r.prepare(fid)
        self.src.messages = [{'from': 'claire.durand@durand-fictif.invalid', 'received_at': T0 - 1 * J}]
        self.go(); st, v = self.statut(); self.assertEqual(st, 'reponse_recue'); self.assertIsNone(v['relance']['brouillon'])

    def test_declaration_humaine_de_reponse(self):
        qid = self.devis(); self.go(); self.r.declare_reply(qid); self.assertEqual(self.statut()[0], 'reponse_recue')


class Isolation(Base):
    def test_aucun_fichier_atlas_et_purge_recette_ne_touche_pas_le_reel(self):
        self.devis('REEL', fictif=False); self.devis('FICTIF', fictif=True)
        self.assertEqual(self.r.purge_recette(), 1)
        self.assertEqual([d['ref'] for d in self.r.snapshot()['devis']], ['REEL'])
        self.assertNotIn('arpagona.db', self.r.path)

    def test_commande_source_en_echec_ou_illisible_est_un_echec_pas_une_absence(self):
        for argv in (['/bin/false'], ['/bin/echo', 'pas du json'], ['/nonexistent/x']):
            out = CommandSource(argv, timeout=5).fetch(T0, ['a@b.invalid'])
            self.assertFalse(out['ok'])


if __name__ == '__main__':
    unittest.main()
