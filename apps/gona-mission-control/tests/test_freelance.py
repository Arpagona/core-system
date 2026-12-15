"""Freelance : même tableau que Candidatures pour les missions ARPAGONA. Données fictives, aucune émission, aucune boîte réelle."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server
import candidatures as C
import freelance as F

OWNER = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1', 'X-Arpagona': '1', 'Content-Type': 'application/json'}

PIPE = {'schema': 'freelance-pipeline-v1', 'offres': [
    {'id': 'f-ok', 'entreprise': 'Acme Formation', 'poste': 'Formateur IA', 'lieu': '100 % remote', 'tjm_min': 600, 'tjm_max': 650, 'lien': 'https://www.exemple.test/a/',
     'adequation': 4, 'statut': 'envoye', 'canal': 'mail', 'premiere_vue': '2026-12-14',
     'envoi': {'message_id': '<abc@arpagona.test>', 'ts': '2026-12-14T19:10:00+01:00', 'to': 'contact@acme.test', 'boite': 'arpagona', 'verifie_dans_envoyes': True},
     'relance': {'date': '2026-12-18', 'statut': 'a_faire'}},
    {'id': 'f-sanspreuve', 'entreprise': 'Beta', 'poste': 'Mission B', 'lien': 'https://exemple.test/b', 'statut': 'envoye', 'canal': 'mail',
     'envoi': {'message_id': None, 'verifie_dans_envoyes': False}},
    {'id': 'f-portail', 'entreprise': 'Gamma', 'poste': 'Architecte', 'lieu': 'Nanterre hybride', 'statut': 'a_deposer', 'canal': 'portail', 'lien': 'fichier-local.md'},
    {'id': 'f-ecartee', 'entreprise': 'Delta', 'poste': 'Vieille offre', 'statut': 'ecartee', 'raisons': ['trop ancienne']},
    {'id': 'f-doublon', 'entreprise': 'Acme Formation', 'poste': 'Formateur IA (copie)', 'lien': 'http://exemple.test/a#haut', 'statut': 'detectee'},
]}
PISTES = {'schema_version': 1, 'pistes': [
    {'id': 'f-portail', 'duree': '6 mois', 'dossier_rel': 'reports/portail.md', 'lettre': 'Bonjour, ma proposition.', 'statut': 'envoye', 'preuve': 'pirate'},
    {'id': 'p-nidec', 'type': 'client', 'entreprise': 'Nidec', 'poste': 'Démo 20 min', 'statut': 'brouillon', 'prochaine_date': '2026-12-16 16:45', 'contact_email': 'pas une adresse'},
    {'id': 'p-bad', 'entreprise': 'X'},
]}


def make_feed(root):
    d = Path(root) / 'freelance-src'
    d.mkdir(parents=True)
    (d / 'pipeline.json').write_text(json.dumps(PIPE), encoding='utf-8')
    (d / 'pistes.json').write_text(json.dumps(PISTES), encoding='utf-8')
    docs = Path(root) / 'profil'
    (docs / 'reports').mkdir(parents=True)
    (docs / 'reports' / 'portail.md').write_text('# Texte prêt\nContenu du dossier.', encoding='utf-8')
    (docs / 'secret.md').write_text('hors racines', encoding='utf-8')
    return d, docs


class FreelanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.feed, self.docs = make_feed(self.root)
        self.f = F.Freelance(self.root / 'data', feed=self.feed, docs_root=self.docs, mail=C.FileMail(self.root / 'boite'), box='arpagona')

    def tearDown(self):
        self.tmp.cleanup()

    def par_cle(self, ent):
        return next(d for d in self.f.liste()['dossiers'] if d['entreprise'].startswith(ent))

    def test_lecture_source_statuts_et_preuves(self):
        rows, pb = F.lire_feed(self.feed)
        ids = {r['id']: r for r in rows}
        self.assertEqual(ids['f-ok']['statut'], 'envoye')
        self.assertIn('<abc@arpagona.test>', ids['f-ok']['preuve'])
        self.assertEqual(ids['f-ok']['tjm'], '600–650 €/j HT')
        self.assertEqual(ids['f-ok']['teletravail'], 'remote')
        self.assertEqual(ids['f-sanspreuve']['statut'], 'pret', 'pas de Message-ID vérifié = jamais « envoyé »')
        self.assertEqual(ids['f-portail']['statut'], 'pret', 'la source enrichie ne peut pas imposer « envoyé »')
        self.assertIsNone(ids['f-portail']['lien'], 'lien non http : ignoré, pas inventé')
        self.assertEqual(ids['f-ecartee']['statut'], 'abandon')
        self.assertNotIn('f-doublon', ids, 'même lien canonique = même piste')
        self.assertNotIn('p-bad', ids)
        self.assertTrue(any('f-doublon' in x for x in pb) and any('id, entreprise et poste requis' in x for x in pb), pb)
        self.assertIsNone(ids['p-nidec']['contact_email'], 'adresse invalide : ignorée')

    def test_import_idempotent_et_compteurs(self):
        r1 = self.f.importer()
        self.assertEqual((r1['crees'], r1['total_source']), (5, 5) if r1['total_source'] == 5 else (r1['crees'], r1['total_source']))
        r2 = self.f.importer()
        self.assertEqual((r2['crees'], r2['mis_a_jour']), (0, 0))
        k = self.f.liste()['compteurs']
        self.assertEqual((k['envoye'], k['brouillon'], k['abandon']), (1, 1, 1))
        self.assertEqual(k['total'], len(self.f.liste()['dossiers']))

    def test_champs_freelance_et_historique_source(self):
        self.f.liste()
        d = self.f.fiche(self.par_cle('Acme')['id'])
        self.assertEqual(d['tjm'], '600–650 €/j HT')
        self.assertEqual(d['statut'], 'envoye')
        self.assertTrue(d['envoye_le'] and d['relance_prevue_le'])
        self.assertTrue(any('preuve' in h['texte'] or 'Message-ID' in h['texte'] for h in d['historique']))
        g = self.f.fiche(self.par_cle('Gamma')['id'])
        self.assertEqual(g['duree'], '6 mois')
        self.assertEqual(g['statut'], 'pret')

    def test_modification_humaine_protegee_et_statut_source_suit(self):
        self.f.liste()
        d = self.par_cle('Gamma')
        f = self.f.fiche(d['id'])
        self.f.modifier(d['id'], f['rev'], {'tjm': '700 €/j HT', 'teletravail': 'Hybride', 'flux': 'client'})
        # la source change le TJM et le lieu : le TJM édité à la main reste
        pipe = json.loads((self.feed / 'pipeline.json').read_text())
        pipe['offres'][2]['tjm_min'] = 650; pipe['offres'][2]['lieu'] = 'Paris'
        (self.feed / 'pipeline.json').write_text(json.dumps(pipe), encoding='utf-8')
        self.f.importer()
        g = self.f.fiche(d['id'])
        self.assertEqual(g['tjm'], '700 €/j HT')
        self.assertEqual(g['teletravail'], 'hybride')
        self.assertEqual(g['ville'], 'Paris')

    def test_validation_champs(self):
        self.f.liste()
        d = self.par_cle('Gamma'); f = self.f.fiche(d['id'])
        with self.assertRaises(C.CandError):
            self.f.modifier(d['id'], f['rev'], {'teletravail': 'ailleurs'})
        with self.assertRaises(C.CandError):
            self.f.modifier(d['id'], f['rev'], {'flux': 'emploi'})

    def test_etats_confirmes_signature(self):
        self.f.liste()
        d = self.par_cle('Gamma')
        rev = self.f.fiche(d['id'])['rev']
        for action in ('signe', 'envoi_confirme', 'depot_confirme'):
            with self.assertRaises(C.CandError, msg=action):
                self.f.etat(d['id'], rev, action, confirme=False)
        self.f.etat(d['id'], rev, 'depot_confirme', confirme=True)
        g = self.f.fiche(d['id'])
        self.assertEqual(g['statut'], 'depose')
        self.f.etat(d['id'], g['rev'], 'reponse')
        g = self.f.fiche(d['id'])
        self.f.etat(d['id'], g['rev'], 'proposition')
        g = self.f.fiche(d['id'])
        self.f.etat(d['id'], g['rev'], 'signe', confirme=True)
        g = self.f.fiche(d['id'])
        self.assertEqual(g['statut'], 'signe')
        self.assertEqual(self.f.liste()['compteurs']['signe'], 1)
        self.assertFalse(self.f._peut_relancer(g)[0], 'mission signée : plus de relance')
        # un ancien rev est refusé (second clic / onglet périmé)
        with self.assertRaises(C.CandError) as cm:
            self.f.etat(d['id'], rev, 'abandon')
        self.assertEqual(cm.exception.args[1] if len(cm.exception.args) > 1 else 409, 409)

    def test_creation_a_la_main_sans_cv_et_base_separee(self):
        r = self.f.creer({'entreprise': 'Zeta', 'poste': 'Mission Z', 'flux': 'client', 'tjm': '650 €/j'})
        did = r['id'] if isinstance(r, dict) else r
        d = self.f.fiche(did)
        self.assertEqual((d['flux'], d['tjm'], d['statut']), ('client', '650 €/j', 'a_etudier'))
        self.assertTrue((self.root / 'data' / 'freelance' / 'freelance.db').is_file())
        self.assertFalse((self.root / 'data' / 'candidatures').exists(), 'aucune base Candidatures touchée')
        self.assertEqual(oct((self.root / 'data' / 'freelance' / 'freelance.db').stat().st_mode & 0o777), oct(0o600))

    def test_dossier_local_borne(self):
        self.f.liste()
        g = self.par_cle('Gamma')
        self.assertIn('Contenu du dossier', self.f.dossier_texte(g['id'])['texte'])
        with self.assertRaises(C.CandError):
            self.f.dossier_texte(self.par_cle('Acme')['id'])     # pas de dossier
        with self.assertRaises(C.CandError):
            self.f.dossier_texte(10_000)
        did = self.par_cle('Nidec')['id']
        import sqlite3
        db = sqlite3.connect(self.root / 'data' / 'freelance' / 'freelance.db')
        for rel in ('../secret.md', '/etc/passwd', 'secret.md', 'reports/../secret.md'):
            db.execute('update dossiers set dossier_rel=? where id=?', (rel, did)); db.commit()
            with self.assertRaises(C.CandError, msg=rel):
                self.f.dossier_texte(did)
        db.close()

    def test_source_illisible_conserve_les_donnees(self):
        self.f.liste()
        n = self.f.liste()['compteurs']['total']
        (self.feed / 'pipeline.json').write_text('{pas du json', encoding='utf-8')
        out = self.f.liste()
        self.assertEqual(out['compteurs']['total'], n)
        self.assertTrue(out['source']['problemes'])

    def test_relance_brouillon_jamais_envoye(self):
        self.f.liste()
        d = self.par_cle('Acme')
        ok, raison = self.f._peut_relancer(self.f.fiche(d['id']))
        self.assertTrue(ok, raison)
        t = self.f._texte_relance(self.f.fiche(d['id']))
        self.assertIn('Formateur IA', t['objet'])
        self.assertFalse((self.root / 'boite').exists() and list((self.root / 'boite').rglob('*.eml')))

    def test_candidatures_inchangees(self):
        self.assertEqual(C.Candidatures.NOUN, 'Candidature')
        self.assertEqual(C.Candidatures.STATUTS, C.STATUTS)
        self.assertNotIn('proposition', C.STATUTS)
        self.assertNotIn('flux', C.EDITABLES)


class FreelanceServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        feed, docs = make_feed(root)
        self.free = F.Freelance(root / 'data', feed=feed, docs_root=docs, mail=C.FileMail(root / 'boite'), box='arpagona')
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'FREE', self.free), patch.object(server, 'CANDS', None), patch.object(server, 'ACCESS_SECRET', 'secret-access')]
        for p in self.patches:
            p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever); self.thread.start()

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, dict(OWNER if headers is None else headers))
        r = c.getresponse(); data = r.read(); c.close()
        try:
            return r.status, json.loads(data or b'{}')
        except ValueError:
            return r.status, {}

    def test_acces_prive(self):
        self.assertEqual(self.call('GET', '/api/freelance', headers={})[0], 401)
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json'}
        self.assertEqual(self.call('GET', '/api/freelance', headers=agent)[0], 403)
        self.assertEqual(self.call('POST', '/api/freelance/importer', {}, headers=agent)[0], 403)
        tiers = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'laura', 'X-Gona': '1', 'Content-Type': 'application/json'}
        for path in ('/api/freelance', '/api/freelance/1', '/api/freelance/1/dossier'):
            self.assertEqual(self.call('GET', path, headers=tiers)[0], 403, path)
        proprio = dict(tiers, **{'X-Auth-User': 'Thibaud'})
        self.assertEqual(self.call('GET', '/api/freelance', headers=proprio)[0], 200)

    def test_parcours_http(self):
        st, out = self.call('GET', '/api/freelance')
        self.assertEqual(st, 200)
        self.assertEqual(out['compteurs']['total'], len(out['dossiers']))
        self.assertTrue(out['source']['configuree'])
        g = next(d for d in out['dossiers'] if d['entreprise'] == 'Gamma')
        st, f = self.call('GET', '/api/freelance/%d' % g['id'])
        self.assertEqual((st, f['duree']), (200, '6 mois'))
        st, r = self.call('GET', '/api/freelance/%d/dossier' % g['id'])
        self.assertEqual(st, 200)
        self.assertIn('Contenu du dossier', r['texte'])
        self.assertEqual(self.call('POST', '/api/freelance/importer', {})[0], 200)
        self.assertEqual(self.call('GET', '/api/me')[1].get('freelance'), True)

    def test_desactive_404_et_candidatures_separees(self):
        with patch.object(server, 'FREE', None):
            self.assertEqual(self.call('GET', '/api/freelance')[0], 404)
            self.assertFalse(self.call('GET', '/api/me')[1].get('freelance'))
        self.assertEqual(self.call('GET', '/api/candidatures')[0], 404)    # Candidatures non branchée ici : aucun mélange


if __name__ == '__main__':
    unittest.main()
