import json, os, re, sys, tempfile, unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import compta, devis_prix as dp, qcm
from compta import Compta

PROFIL_OK = {'forme': 'ei', 'nom': 'Test Prénom', 'siren': '123456782', 'adresse': '1 rue Test', 'cp': '16000', 'ville': 'Test',
             'tva_regime': 'franchise', 'email': 'e@example.invalid'}
SPEC = {'hauteur_mm': 250, 'prepa_h': [3, 6], 'finition_h': [2, 4], 'notes': 'Port facturé en sus.', 'limites': ['pas de fichier 3D']}
MAIL = {'box': 'lab3d', 'to': 'hugo@example.invalid', 'subject': 'Re: Figurine', 'in_reply_to': '<src@example.invalid>',
        'body': 'Bonjour {prenom},\n\nDevis joint : {montant}.\nPort en sus.\n'}


class FakeApi:
    """Route les appels de devis_prix vers un vrai Compta (mêmes règles que le serveur, acteur « agent »)."""
    def __init__(self, c):
        self.c, self.vus = c, []

    def __call__(self, path, body=None, raw=False):
        self.vus.append((path, body))
        parts = [x for x in path.split('?')[0].split('/') if x][2:]
        e, demo = parts[0], 'demo=1' in path
        try:
            if len(parts) == 1:
                return self.c.etat(e, demo)
            op = parts[1]
            if op == 'pdf':
                return self.c.pdf(e, int(parts[2]))
            if op == 'doc':
                return self.c.document(e, int(parts[2]))
            if op == 'client_chercher':
                r = self.c.chercher_clients(e, body['q'], bool(body.get('demo')))
                return {'ok': True, 'niveau': r['niveau'], 'clients': [self.c._client_court(x) for x in r['clients']]}
            if op == 'devis_vocal':
                return self.c.devis_vocal(e, body, 'agent', demo=bool(body.get('demo')))
            if op == 'devis_corriger':
                return self.c.devis_corriger(e, body['id'], body, 'agent')
        except compta.ComptaError as ex:
            return {'ok': False, 'error': str(ex)}
        return {'ok': False, 'error': 'route inconnue'}


class Boite:
    """Faux dépôt IMAP : mémorise les brouillons et la corbeille, relit comme mail_hub show."""
    def __init__(self):
        self.brouillons, self.corbeille = {}, []

    def deposer(self, box, msg, demo, rep):
        raw = msg.as_bytes(policy=dp.policy.SMTP)
        mid = str(msg['Message-ID'])
        self.brouillons[mid] = (box, raw)
        info = dp.analyser_message(raw)
        info['from'] = info['from'] or 'contact@lab3d.fr'
        return info, {'box': box, 'folder': 'Drafts', 'message_id': mid}

    def retirer(self, box, ref, demo):
        self.corbeille.append(ref['message_id'])
        self.brouillons.pop(ref['message_id'])


class DevisPrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'sets').mkdir()
        self.c = Compta(root / 'compta', today=lambda: date(2026, 12, 17), git=False)
        self.c.set_profil('lab3d', PROFIL_OK); self.c.confirmer_profil('lab3d')
        self.api = FakeApi(self.c)
        self.boite = Boite()
        self.p = [patch.object(qcm, 'QCM_DIR', root), patch.object(qcm, 'DECISIONS', root / 'decisions.jsonl'),
                  patch.object(qcm, '_kanban_db', lambda b: root / 'absent.db'), patch.object(dp, '_commenter', lambda s, t: self.notes.append(t))]
        self.notes = []
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def lot(self, **kw):
        client = {'nom': 'Hugo Lapouge', 'email': 'hugo@example.invalid', 'kind': 'particulier'}
        return dp.proposer('lab3d', client, 'Figurine 25 cm CMYKW', SPEC, MAIL, 't_12345678', api=self.api, aujourdhui='20261217', **kw)

    def repondre(self, lot, choix, autre=None):
        qcm.answer(lot, 'prix', choix, other=autre, comment=False, run_hook=False, resume=False)
        return dp.appliquer(lot, api=self.api, deposer=self.boite.deposer, retirer=self.boite.retirer)

    # --- estimation
    def test_fourchette_chiffree_et_ordonnee(self):
        e = dp.estimer(SPEC, dp.tarifs('lab3d'))
        p = {k: Decimal(v) for k, v in e['prix'].items()}
        self.assertTrue(p['plancher'] < p['bas'] <= p['reco'] <= p['haut'])
        self.assertTrue(all(v % 10 == 0 for v in p.values()))
        self.assertEqual(Decimal(e['cout_bas']), sum(Decimal(x['bas']) for x in e['postes']))
        noms = [x['poste'] for x in e['postes']]
        for attendu in ('Matière (filament)', 'Électricité machine', 'Préparation du modèle', 'Finition', 'Licence du modèle', 'Création du modèle'):
            self.assertIn(attendu, noms)
        self.assertTrue(any('Licence' in x for x in e['non_chiffre']))
        self.assertTrue(e['au_dessus_plafond'])

    def test_aucune_valeur_inventee(self):
        with self.assertRaises(dp.DevisPrixError):
            dp.estimer({'hauteur_mm': 250}, dp.tarifs('lab3d'))            # heures de préparation absentes
        with self.assertRaises(dp.DevisPrixError):
            dp.estimer({'prepa_h': 1, 'finition_h': 1}, dp.tarifs('lab3d'))  # ni masse ni hauteur
        with self.assertRaises(dp.DevisPrixError):
            dp.tarifs('arpagona')

    def test_montant_libre(self):
        self.assertEqual(dp.lire_montant('950 €', 'franchise'), Decimal('950'))
        self.assertEqual(dp.lire_montant('950,5 TTC', 'franchise'), Decimal('950.5'))
        self.assertEqual(dp.lire_montant('1200 TTC', 'assujetti'), Decimal('1000.00'))
        for mauvais, reg in (('950', 'assujetti'), ('abc', 'franchise'), ('0', 'franchise'), ('-5', 'franchise'), ('1e9', 'franchise')):
            with self.assertRaises(dp.DevisPrixError):
                dp.lire_montant(mauvais, reg)
        self.assertIsNone(re.fullmatch(dp.regle_libre('assujetti'), '950'))
        self.assertTrue(re.fullmatch(dp.regle_libre('assujetti'), '950 ht'))

    # --- lot « À toi »
    def test_proposer_est_idempotent_et_ne_cree_rien_dans_compta(self):
        r = self.lot()
        self.assertEqual(r['statut'], 'lot_pose')
        self.assertEqual(self.lot()['statut'], 'existe')
        self.assertEqual(len(list((qcm.QCM_DIR / 'sets').glob('*.json'))), 1)
        self.assertEqual(self.c.liste('lab3d')[0], [])
        self.assertEqual(self.c.liste('lab3d')[1], [])           # le client n'est créé qu'au choix
        snap = qcm.snapshot()['items'][0]
        self.assertEqual([c['id'] for c in snap['choices']], ['reco', 'bas', 'haut', 'plancher', 'autre'])
        self.assertTrue(snap['choices'][0]['reco'] and 'HT = TTC' in snap['choices'][0]['label'])
        self.assertIn('CONDITIONNELLE', snap['aide'])
        self.assertIn('Port facturé à part', snap['aide'])
        self.assertNotIn('"ht"', json.dumps(snap))                # les valeurs de document ne sortent pas vers le navigateur

    def test_recette_distincte_de_la_validation_officielle(self):
        dp.proposer('lab3d', {'nom': 'Hugo Lapouge', 'email': 'hugo@example.invalid', 'kind': 'particulier'}, 'x', dict(SPEC, recette=True), MAIL, None, api=self.api, aujourdhui='20261217')
        aide = qcm.snapshot()['items'][0]['aide']
        self.assertTrue(aide.startswith('RECETTE DU NOUVEAU FLUX'))
        self.assertIn('ne valide pas le devis officiel', aide)

    def test_client_homonyme_ou_incomplet_pose_une_question(self):
        self.c.save_client('lab3d', {'name': 'Hugo Lapouge', 'kind': 'particulier', 'ville': 'A'})
        self.c.save_client('lab3d', {'name': 'Hugo Lapouge', 'kind': 'particulier', 'ville': 'B'})
        r = self.lot()
        self.assertEqual((r['statut'], r['question']), ('question', 'homonyme'))
        r = dp.proposer('lab3d', {'nom': 'Inconnu Total'}, 'x', SPEC, MAIL, None, api=self.api)
        self.assertEqual((r['statut'], r['question']), ('question', 'client_absent'))
        self.assertEqual(list((qcm.QCM_DIR / 'sets').glob('*.json')), [])

    def test_entites_cloisonnees(self):
        with self.assertRaises(dp.DevisPrixError):
            dp.proposer('lab3d', {'nom': 'Hugo Lapouge', 'email': 'h@example.invalid', 'kind': 'particulier'}, 'x', SPEC, dict(MAIL, box='arpagona'), None, api=self.api)

    # --- choix, application, mail
    def test_parcours_complet_choix_recommande(self):
        lot = self.lot()['lot']
        r = self.repondre(lot, 'reco')
        reco = Decimal(dp.estimer(SPEC, dp.tarifs('lab3d'))['prix']['reco'])
        self.assertEqual((r['ok'], r['resultat'], r['mime_ok']), (True, 'cree', True))
        d = self.c.document('lab3d', r['doc_id'])
        self.assertEqual((d['status'], d['prep'], d['number'], d['ttc_c']), ('brouillon', 'a_valider', None, int(reco * 100)))
        self.assertEqual(d['client']['email'], 'hugo@example.invalid')       # client créé au choix, une seule fois
        self.assertEqual(len(self.c.liste('lab3d')[1]), 1)
        self.assertIn('Port facturé en sus.', d['notes'])
        (mid, (box, raw)), = self.boite.brouillons.items()
        info = dp.analyser_message(raw)
        self.assertEqual(box, 'lab3d')
        self.assertEqual((info['to'], info['in_reply_to'], info['cc'], info['bcc']), ('hugo@example.invalid', '<src@example.invalid>', '', ''))
        self.assertEqual([x['type'] for x in info['parts']], ['text/plain', 'application/pdf'])
        pdf = Path(r['pdf']).read_bytes()
        self.assertEqual(info['parts'][1]['sha256'], dp.hashlib.sha256(pdf).hexdigest())
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertIn(dp.eur(reco), info['body'])
        txt = dp.texte_pdf(pdf)
        if txt is not None:
            self.assertIn('BROUILLON', txt)
            self.assertIn('%d,00' % reco, dp._chiffres(txt).replace('\u00a0', ''))
        self.assertTrue(any('rien envoyé' in n for n in self.notes))
        # le lot « suite » est posé
        self.assertTrue((qcm.QCM_DIR / 'sets' / (lot + '-suite-1.json')).exists())

    def test_second_clic_et_rejeu_sans_doublon(self):
        lot = self.lot()['lot']
        a = self.repondre(lot, 'reco')
        for _ in range(3):
            b = dp.appliquer(lot, api=self.api, deposer=self.boite.deposer, retirer=self.boite.retirer)
        self.assertEqual(b['resultat'], 'inchange')
        self.assertEqual(len(self.boite.brouillons), 1)
        self.assertEqual(len(self.c.liste('lab3d')[0]), 1)
        self.assertEqual(len(self.c.liste('lab3d')[1]), 1)
        self.assertEqual(self.boite.corbeille, [])
        # crash après création du devis mais avant l'état : le marqueur évite le doublon
        st = qcm.QCM_DIR / 'devis' / lot / 'etat.json'
        e = json.loads(st.read_text()); [e.pop(k) for k in ('doc_id', 'brouillon_mail')]; st.write_text(json.dumps(e))
        dp.appliquer(lot, api=self.api, deposer=self.boite.deposer, retirer=self.boite.retirer)
        self.assertEqual(len(self.c.liste('lab3d')[0]), 1)
        self.assertEqual(a['doc_id'], json.loads(st.read_text())['doc_id'])

    def test_changement_de_prix_corrige_le_meme_devis_et_remplace_le_brouillon(self):
        lot = self.lot()['lot']
        a = self.repondre(lot, 'reco')
        ancien = list(self.boite.brouillons)[0]
        # « Changer le prix » : nouveau lot de prix, même devis
        qcm.answer(lot + '-suite-1', 'suite', 'prix', comment=False, run_hook=False, resume=False)
        self.assertEqual(dp.suite(lot + '-suite-1')['suite'], 'changer_prix')
        dp.suite(lot + '-suite-1')                                              # rejeu : un seul nouveau lot
        self.assertEqual(sorted(p.stem for p in (qcm.QCM_DIR / 'sets').glob('*.json')), [lot, lot + '-r2', lot + '-suite-1'])
        b = self.repondre(lot + '-r2', 'autre', '900 €')
        self.assertEqual((b['doc_id'], b['ttc'], b['resultat']), (a['doc_id'], '900', 'remplace'))
        self.assertEqual(self.c.document('lab3d', a['doc_id'])['ttc_c'], 90000)
        self.assertEqual(self.boite.corbeille, [ancien])
        self.assertEqual(len(self.boite.brouillons), 1)
        self.assertIn('900', list(self.boite.brouillons.values())[0][1].decode('utf-8', 'replace'))
        self.assertEqual(len(self.c.liste('lab3d')[0]), 1)

    def test_validation_humaine_puis_actualiser_sans_changer_le_prix(self):
        lot = self.lot()['lot']
        a = self.repondre(lot, 'bas')
        self.c.devis_valider('lab3d', a['doc_id'], 'human')                    # geste de Thibaud, pas du module
        r = dp.actualiser(lot, api=self.api, deposer=self.boite.deposer, retirer=self.boite.retirer)
        self.assertEqual((r['ttc'], r['doc_id']), (a['ttc'], a['doc_id']))
        self.assertEqual(self.c.document('lab3d', a['doc_id'])['prep'], 'valide')   # jamais dé-validé ni envoyé
        self.assertEqual(self.c.document('lab3d', a['doc_id'])['status'], 'brouillon')

    def test_jamais_de_validation_ni_envoi(self):
        lot = self.lot()['lot']
        self.repondre(lot, 'haut')
        self.assertTrue(self.api.vus)
        for path, _ in self.api.vus:
            self.assertFalse(any(path.rstrip('/').endswith('/' + x) for x in dp.INTERDITS), path)
        with self.assertRaises(dp.DevisPrixError):
            dp.appel(self.api, '/api/compta/lab3d/devis_valider', {'id': 1})
        self.assertNotIn('smtp', Path(dp.__file__).read_text(encoding='utf-8').lower().replace('policy.smtp', ''))

    def test_erreurs_visibles_et_reessai(self):
        lot = self.lot()['lot']
        def casse(*a, **k):
            raise dp.DevisPrixError('IMAP indisponible')
        qcm.answer(lot, 'prix', 'reco', comment=False, run_hook=False, resume=False)
        with self.assertRaises(dp.DevisPrixError):
            dp.appliquer(lot, api=self.api, deposer=casse, retirer=self.boite.retirer)
        self.assertEqual(dp.etat_lot(lot)['statut'], 'erreur')
        self.assertTrue(any('non appliqué' in n for n in self.notes))
        self.assertEqual(self.boite.brouillons, {})
        r = dp.appliquer(lot, api=self.api, deposer=self.boite.deposer, retirer=self.boite.retirer)   # le réessai reprend le même devis
        self.assertEqual((r['statut'], len(self.c.liste('lab3d')[0])), ('brouillon_pret', 1))
        self.assertIsNone(dp.etat_lot(lot)['erreur'])

    def test_destinataire_incoherent_et_pdf_non_conforme_refuses(self):
        self.c.save_client('lab3d', {'name': 'Hugo Lapouge', 'kind': 'particulier', 'email': 'autre@example.invalid'})
        with self.assertRaises(dp.DevisPrixError):
            self.lot()
        info = dp.analyser_message(dp.construire_message('a@example.invalid', 'S', 'texte 100 €', b'%PDF-x', 'x.pdf').as_bytes())
        ok = {'to': 'a@example.invalid', 'subject': 'S', 'nom_pdf': 'x.pdf', 'pdf_sha': dp.hashlib.sha256(b'%PDF-x').hexdigest(), 'montant_txt': '100 €'}
        self.assertEqual(dp.controle_mime(info, ok), [])
        self.assertTrue(dp.controle_mime(info, dict(ok, pdf_sha='0' * 64)))
        self.assertTrue(dp.controle_mime(info, dict(ok, montant_txt='999 €')))
        self.assertTrue(dp.controle_mime(info, dict(ok, to='b@example.invalid')))

    def test_pas_de_hook_vers_une_autre_entite(self):
        lot = self.lot()['lot']
        s = qcm._sets()[0]
        self.assertEqual(s['hook'][-2:], ['devis-prix-hook', lot])


if __name__ == '__main__':
    unittest.main()
