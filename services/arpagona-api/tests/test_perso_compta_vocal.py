import sys, tempfile, unittest
from datetime import date
from pathlib import Path
from arpagona_api.compta import Compta, ComptaError
from entites_test import installer as _installer_entites
_installer_entites()

PROFIL_OK = {'forme': 'ei', 'nom': 'Test Prénom', 'siren': '123456782', 'adresse': '1 rue Test', 'cp': '16000', 'ville': 'Test',
             'tva_regime': 'franchise', 'email': 'e@example.invalid'}


class DevisVocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = Compta(Path(self.tmp.name) / 'compta', today=lambda: date(2026, 12, 3), git=False)

    def tearDown(self):
        self.tmp.cleanup()

    def pret(self, e='lab3d'):
        self.c.set_profil(e, PROFIL_OK); self.c.confirmer_profil(e)

    def cl(self, nom, e='lab3d', **kw):
        return self.c.save_client(e, dict({'name': nom, 'kind': 'pro', 'address': '1 rue X', 'cp': '16000', 'ville': 'Angoulême'}, **kw))

    def test_client_trouve_brouillon_presque_complet(self):
        self.pret(); cl = self.cl('Atelier Martin SARL', email='m@example.invalid')
        r = self.c.devis_vocal('lab3d', {'client': 'chez atelier martin', 'montant': '300', 'prestation': 'Scan 3D de pièces', 'phrase': 'prépare un devis'})
        self.assertEqual(r['statut'], 'brouillon_pret'); self.assertEqual(r['client']['id'], cl['id'])
        self.assertIn('300,00', r['total']); self.assertIn('293 B', r['total'])
        self.assertEqual(r['manquants_avant_validation'], [])          # délai par défaut + validité 30 j
        self.assertTrue(any('Délai' in h for h in r['hypotheses']))
        d = self.c.document('lab3d', r['id'])
        self.assertEqual((d['status'], d['prep'], d['number'], d['valid_until']), ('brouillon', 'a_valider', None, '2027-01-02'))
        self.assertEqual(d['ttc_c'], 30000)

    def test_homonyme_absent_approchant_posent_une_question_sans_rien_creer(self):
        self.pret(); self.cl('Camille Durand', ville='Angoulême'); self.cl('Camille Durand', ville='Cognac')
        r = self.c.devis_vocal('lab3d', {'client': 'Durand', 'montant': 100, 'prestation': 'x'})
        self.assertEqual((r['statut'], r['question'], len(r['candidats'])), ('question', 'homonyme', 2))
        r = self.c.devis_vocal('lab3d', {'client': 'Inconnu Total', 'montant': 100, 'prestation': 'x'})
        self.assertEqual(r['question'], 'client_absent')
        r = self.c.devis_vocal('lab3d', {'client': 'Camile Duran', 'montant': 100, 'prestation': 'x'})
        self.assertEqual(r['question'], 'homonyme')   # approchant sur deux fiches : on demande
        self.assertEqual(self.c.liste('lab3d')[0], [])  # aucun brouillon créé
        self.assertEqual(len(self.c.liste('lab3d')[1]), 2)  # aucun client créé

    def test_approchant_unique_demande_confirmation_et_id_tranche(self):
        self.pret(); cl = self.cl('Boulangerie Lefèvre')
        r = self.c.devis_vocal('lab3d', {'client': 'Boulangerie Lefevre et fils', 'montant': 50, 'prestation': 'x'})
        self.assertIn(r['question'], ('client_incertain', 'client_absent'))
        r = self.c.devis_vocal('lab3d', {'client_id': cl['id'], 'montant': 50, 'prestation': 'x'})
        self.assertEqual(r['statut'], 'brouillon_pret')

    def test_questions_montant_prestation_et_creation_explicite(self):
        self.pret(); self.cl('Martin')
        self.assertEqual(self.c.devis_vocal('lab3d', {'client': 'Martin', 'prestation': 'x'})['question'], 'montant_manquant')
        self.assertEqual(self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 5})['question'], 'prestation_manquante')
        r = self.c.devis_vocal('lab3d', {'nouveau_client': {'name': 'Nouvelle Cliente', 'kind': 'particulier'}, 'montant': 80, 'prestation': 'Impression'})
        self.assertEqual(r['statut'], 'brouillon_pret'); self.assertIn('adresse du client', r['a_completer_client'])
        with self.assertRaises(ComptaError):
            self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': -3, 'prestation': 'x'})

    def test_cloisonnement_entites_et_demo(self):
        self.pret(); self.cl('Client LAB3D'); self.cl('Client Démo', demo=False)
        r = self.c.devis_vocal('arpagona', {'client': 'Client LAB3D', 'montant': 1, 'prestation': 'x'})
        self.assertEqual(r['question'], 'client_absent')
        self.c.save_client('lab3d', {'name': '[DEMO] Dupont', 'kind': 'pro'}, demo=True)
        self.assertEqual(self.c.devis_vocal('lab3d', {'client': 'Dupont', 'montant': 1, 'prestation': 'x'})['question'], 'client_absent')
        r = self.c.devis_vocal('lab3d', {'client': 'Dupont', 'montant': 1, 'prestation': 'x'}, demo=True)
        self.assertEqual((r['statut'], r['demo']), ('brouillon_pret', True))

    def test_corrections_vocales_et_validation_annulee(self):
        self.pret(); self.cl('Atelier Martin')
        r = self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 300, 'prestation': 'Scan'}); did = r['id']
        c = self.c.devis_corriger('lab3d', did, {'montant': 350})
        self.assertEqual(c['statut'], 'corrige'); self.assertIn('300,00 € → 350,00 €', c['modifications'][0]); self.assertIn('350,00', c['total'])
        c = self.c.devis_corriger('lab3d', did, {'remise_pct': 10, 'delai': '2 semaines', 'validite_jours': 60})
        self.assertFalse([h for h in c['hypotheses'] if h.startswith(('Délai', 'Validité'))])   # hypothèses levées par la correction
        self.assertIn('315,00', c['total']); self.assertEqual(c['valid_until'], '2027-02-01'); self.assertEqual(c['delai'], '2 semaines')
        c = self.c.devis_corriger('lab3d', did, {'ajouter': {'desc': 'Déplacement', 'qty': 1, 'pu_ht': 40}})
        self.assertEqual(len(c['lignes']), 2)
        q = self.c.devis_corriger('lab3d', did, {'montant': 10})                  # 2 lignes : on demande laquelle
        self.assertEqual(q['question'], 'ligne_ambigue')
        c = self.c.devis_corriger('lab3d', did, {'supprimer_ligne': 2})
        self.assertEqual(len(c['lignes']), 1)
        self.c.devis_valider('lab3d', did, 'human'); self.assertEqual(self.c.document('lab3d', did)['prep'], 'valide')
        c = self.c.devis_corriger('lab3d', did, {'montant': 400})
        self.assertTrue(c['validation_annulee']); self.assertEqual(self.c.document('lab3d', did)['prep'], 'a_valider')
        self.assertEqual(c['statut'], 'corrige')
        self.assertEqual(self.c.devis_corriger('lab3d', did, {})['question'], 'rien_a_corriger')

    def test_correction_de_client_par_homonyme_demande(self):
        self.pret(); self.cl('Martin A'); self.cl('Durand Paul'); self.cl('Durand Marie')
        did = self.c.devis_vocal('lab3d', {'client': 'Martin A', 'montant': 10, 'prestation': 'x'})['id']
        self.assertEqual(self.c.devis_corriger('lab3d', did, {'client': 'Durand'})['question'], 'homonyme')
        c = self.c.devis_corriger('lab3d', did, {'client': 'Durand Marie'})
        self.assertEqual(c['client']['name'], 'Durand Marie')

    def test_validation_humaine_seulement_et_pas_d_envoi_sans_validation(self):
        self.pret(); self.cl('Martin')
        did = self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 10, 'prestation': 'x'})['id']
        with self.assertRaises(ComptaError) as e:
            self.c.devis_valider('lab3d', did, 'agent')
        self.assertEqual(e.exception.status, 403)
        with self.assertRaises(ComptaError) as e:                                   # marquer envoyé avant validation : refusé
            self.c.devis_statut('lab3d', did, 'envoye', 'human')
        self.assertEqual(e.exception.status, 409)
        self.assertEqual([x['id'] for x in self.c.a_valider('lab3d')], [did])
        self.assertEqual(self.c.resume()[0]['a_valider_n'], 1)
        self.c.devis_valider('lab3d', did, 'human', 'valide le devis')
        d = self.c.devis_statut('lab3d', did, 'envoye', 'human')                    # ensuite le flux normal (numéro attribué)
        self.assertTrue(d['number'].startswith('DE-')); self.assertEqual(self.c.a_valider('lab3d'), [])

    def test_validation_refusee_si_emetteur_non_confirme(self):
        self.cl('Martin')
        r = self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 10, 'prestation': 'x'})
        self.assertTrue(r['manquants_avant_validation'])
        with self.assertRaises(ComptaError) as e:
            self.c.devis_valider('lab3d', r['id'], 'human')
        self.assertEqual(e.exception.status, 422)

    def test_assujetti_montant_ht_et_ttc(self):
        self.c.set_profil('lab3d', dict(PROFIL_OK, tva_regime='assujetti', tva_intra='FR11123456782')); self.c.confirmer_profil('lab3d')
        self.cl('Martin')
        r = self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 120, 'prestation': 'x', 'ttc': True})
        self.assertEqual(self.c.document('lab3d', r['id'])['ttc_c'], 12000)
        r = self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': 100, 'prestation': 'x'})
        self.assertEqual(self.c.document('lab3d', r['id'])['ttc_c'], 12000)         # HT 100 + TVA 20


if __name__ == '__main__':
    unittest.main()
