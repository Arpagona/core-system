"""Candidatures : magasin, import idempotent, brouillons (boîte de banc), relance, accès privé. Données 100 % fictives (.invalid).
Aucune émission réseau : la boîte est un dossier de fichiers, le module n'a aucune fonction d'envoi."""
import base64
import csv
from contextlib import closing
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
import candidatures as C

PDF_A = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n' + b'A' * 300
PDF_B = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n' + b'B' * 500
HEAD = ['flux', 'entreprise', 'poste', 'lieu_ou_teletravail', 'contrat', 'lien', 'date_publication', 'adequation_1_5', 'statut',
        'prochaine_action', 'salaire_affiche', 'notes', 'verifie_le', 'methode_verification']


def make_source(root, rows=None):
    root = Path(root)
    (root / 'interne-vague1').mkdir(parents=True, exist_ok=True)
    (root / 'interne-vague1' / '2026-12-13_CV_X1-Alpha.pdf').write_bytes(PDF_A)
    (root / 'interne-vague1' / '2026-12-14_CV_X2-Beta.pdf').write_bytes(PDF_B)
    (root / 'interne-vague1' / 'X1-Alpha-Fictive-Chef-de-projet.md').write_text(
        '# X1\n\n## Fiche offre\n- Lien direct : https://emploi.alpha-fictive.invalid/offre/1\n- Réf. : 2026-0001 · CDI · Ville Test\n'
        '- Canal : formulaire du site employeur\n\n## CV joint\n`2026-12-13_CV_X1-Alpha.pdf` (1 page)\n\n'
        '## Argumentaire / lettre (brouillon)\nMadame, Monsieur,\n\nTexte de lettre fictif.\n\nCordialement\n\n## Suivi\nStatut : prêt.\n', encoding='utf-8')
    rows = rows or [
        ['B', 'Alpha Fictive SA', 'Chef de projet IA', 'Ville Test (00)', 'CDI', 'https://emploi.alpha-fictive.invalid/offre/1', '2026-12-08', '3',
         "Dossier prêt, en attente d'accord (À toi)", 'Décision ; dépôt proposé 15–16/12 ; ne rien envoyer', 'non affiché', 'Note import', '2026-12-13', 'test'],
        ['B', 'Beta Fictive', 'Responsable IA', 'Autre Ville (11)', 'CDI', 'https://emploi.beta-fictive.invalid/2', '', '4', 'À étudier', 'Lire', '', '', '2026-12-12', 'test'],
        ['A', 'Gamma Fictive', 'Ingénieur', 'Remote', 'CDI', 'https://emploi.gamma-fictive.invalid/3', '', '2', 'Brouillon lettre prêt', 'Valider', '', '', '2026-12-12', 'test']]
    with (root / 'tracker.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f); w.writerow(HEAD); w.writerows(rows)
    return root


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = make_source(self.root / 'emploi')
        self.mail = C.FileMail(self.root / 'boite')
        self.c = C.Candidatures(self.root / 'data', source_dir=self.src, mail=self.mail, box='perso', signature='Prénom Test')
        self.c.importer()

    def tearDown(self):
        self.tmp.cleanup()

    def by(self, nom):
        return next(d for d in self.c.liste()['dossiers'] if d['entreprise'].startswith(nom))


class ImportTests(Base):
    def test_import_cree_les_dossiers_sans_rien_marquer_envoye(self):
        L = self.c.liste()
        self.assertEqual(L['compteurs']['total'], 3)
        for d in L['dossiers']:
            self.assertIn(d['statut'], ('pret', 'a_etudier'))
            self.assertIsNone(d['envoye_le']); self.assertIsNone(d['depose_le'])
        self.assertEqual(self.by('Alpha')['statut'], 'pret')
        self.assertEqual(self.by('Beta')['statut'], 'a_etudier')

    def test_import_est_idempotent(self):
        r = self.c.importer()
        self.assertEqual((r['crees'], r['mis_a_jour'], r['inchanges']), (0, 0, 3))
        self.assertEqual(self.c.liste()['compteurs']['total'], 3)

    def test_import_n_ecrase_pas_les_modifications_humaines(self):
        a = self.by('Alpha')
        f = self.c.modifier(a['id'], a['rev'], {'poste': 'Poste corrigé à la main', 'notes': 'Mon avis'})
        self.c.etat(a['id'], f['rev'], 'depot_confirme', confirme=True)
        # la source change : nouveau libellé de poste, nouvelle note d'import, nouvelle ligne
        with (self.src / 'tracker.csv').open(encoding='utf-8') as fh:
            rows = list(csv.reader(fh))
        rows[1][2] = 'Poste réécrit par la source'; rows[1][11] = 'Note import v2'
        rows.append(['B', 'Delta Fictive', 'Nouveau poste', 'Ville', 'CDI', 'https://emploi.delta-fictive.invalid/4', '', '3', 'À étudier', '', '', '', '', ''])
        with (self.src / 'tracker.csv').open('w', encoding='utf-8', newline='') as fh:
            csv.writer(fh).writerows(rows)
        r = self.c.importer()
        self.assertEqual(r['crees'], 1)
        a2 = self.c.fiche(a['id'])
        self.assertEqual(a2['poste'], 'Poste corrigé à la main')     # protégé
        self.assertEqual(a2['notes'], 'Mon avis')
        self.assertEqual(a2['notes_import'], 'Note import v2')         # champ d'import mis à jour
        self.assertEqual(a2['statut'], 'depose')                         # jamais ramené en arrière par l'import
        self.assertIsNotNone(a2['depose_le'])

    def test_lettre_cv_et_dossier_lus_depuis_la_source(self):
        a = self.c.fiche(self.by('Alpha')['id'])
        self.assertIn('Texte de lettre fictif', a['lettre'])
        self.assertEqual(a['cv']['nom'], '2026-12-13_CV_X1-Alpha.pdf')
        self.assertEqual(a['canal'], 'formulaire')
        self.assertEqual(a['ref'], '2026-0001')
        self.assertTrue(a['dossier_fichier'])

    def test_lettre_ancienne_famille_cv_et_nom_court(self):
        (self.src / 'lettres').mkdir()
        (self.src / 'lettres' / 'A1_Zed_Forward_Engineer.md').write_text('# lettre\n\n## Lettre\nBonjour Zed.\n', encoding='utf-8')
        (self.src / '2026-12-12_CV_A_FDE_Solutions_EN.pdf').write_bytes(PDF_A)
        with (self.src / 'tracker.csv').open('a', encoding='utf-8', newline='') as fh:
            csv.writer(fh).writerow(['A', 'Zed', 'Forward Engineer', 'Remote', 'CDI', 'https://emploi.zed-fictive.invalid/1', '', '4', 'Brouillon lettre prêt', '', '', '', '', ''])
        self.c.importer()
        z = self.c.fiche(self.by('Zed')['id'])
        self.assertIn('Bonjour Zed', z['lettre'])
        self.assertEqual(z['cv']['nom'], '2026-12-12_CV_A_FDE_Solutions_EN.pdf')

    def test_sauvegarde_avant_import(self):
        r = self.c.importer()
        self.assertTrue(r['sauvegarde'])
        self.assertTrue(list((self.c.dir / 'sauvegardes').glob('*.db')))


class EtatTests(Base):
    def test_envoye_et_depose_exigent_une_confirmation(self):
        a = self.by('Alpha')
        with self.assertRaises(C.CandError):
            self.c.etat(a['id'], a['rev'], 'envoi_confirme')
        with self.assertRaises(C.CandError):
            self.c.etat(a['id'], a['rev'], 'depot_confirme', confirme=False)
        self.assertEqual(self.c.fiche(a['id'])['statut'], 'pret')

    def test_depot_confirme_ne_vaut_pas_envoi_mail(self):
        a = self.by('Alpha')
        f = self.c.etat(a['id'], a['rev'], 'depot_confirme', '2026-12-15', True)
        self.assertEqual(f['statut'], 'depose')
        self.assertIsNotNone(f['depose_le']); self.assertIsNone(f['envoye_le'])
        self.assertIsNotNone(f['relance_prevue_le'])
        self.assertTrue(any('CONFIRMÉ' in h['texte'] for h in f['historique']))

    def test_conflit_de_revision(self):
        a = self.by('Alpha')
        self.c.modifier(a['id'], a['rev'], {'ville': 'Ailleurs'})
        with self.assertRaises(C.CandError) as cm:
            self.c.modifier(a['id'], a['rev'], {'ville': 'Autre'})   # révision périmée
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(cm.exception.extra['courant']['ville'], 'Ailleurs')

    def test_champ_inconnu_et_valeurs_invalides(self):
        a = self.by('Alpha')
        for champs in ({'statut': 'envoye'}, {'contact_email': 'pas-une-adresse'}, {'lien': 'javascript:alert(1)'}, {'adequation': 9}, {'prochaine_date': '15/12'}):
            with self.assertRaises(C.CandError, msg=str(champs)):
                self.c.modifier(a['id'], a['rev'], champs)


class BrouillonTests(Base):
    def test_sans_contact_aucune_adresse_inventee(self):
        a = self.by('Alpha')
        v = self.c.brouillon_vue(a['id'])
        self.assertFalse(v['peut_creer']); self.assertFalse(v['existe'])
        with self.assertRaises(C.CandError):
            self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', '', 'Objet', 'Corps')
        self.assertEqual(list((self.root / 'boite').rglob('*.eml')), [])

    def test_creer_enregistrer_rouvrir_avec_cv(self):
        a = self.by('Alpha')
        cv = a['cv_key']
        r = self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@alpha-fictive.invalid', 'Candidature test', 'Bonjour,\n\nTexte.\n', cv)
        v = r['vue']
        self.assertTrue(v['existe']); self.assertEqual(v['objet'], 'Candidature test')
        self.assertIn('rh@alpha-fictive.invalid', v['a'])
        self.assertEqual(len(v['pieces']), 1)
        self.assertEqual(v['pieces'][0]['nom'], '2026-12-13_CV_X1-Alpha.pdf')
        self.assertTrue(v['pieces'][0]['cv'])
        import hashlib
        self.assertEqual(v['pieces'][0]['sha256'], hashlib.sha256(PDF_A).hexdigest())
        self.assertEqual(r['fiche']['statut'], 'brouillon')                      # brouillon ≠ envoyé
        self.assertIsNone(r['fiche']['envoye_le']); self.assertIsNone(r['fiche']['depose_le'])
        # modification puis réouverture : la relecture vient de la boîte
        r2 = self.c.brouillon_ecrire(a['id'], None, 'candidature', 'rh@alpha-fictive.invalid', 'Objet modifié', 'Corps modifié', cv, etag=v['etag'])
        v2 = self.c.brouillon_vue(a['id'])
        self.assertEqual((v2['objet'], v2['corps'].strip()), ('Objet modifié', 'Corps modifié'))
        self.assertEqual(len(list((self.root / 'boite').rglob('*.eml'))), 1)       # remplacé, pas dupliqué
        self.assertNotEqual(v2['message_id'], v['message_id'])

    def test_remplacer_le_cv_verifie_la_piece_reelle(self):
        a = self.by('Alpha')
        beta = next(k for k, v in self.c.cv_liste().items() if 'X2-Beta' in v[0].name)
        r = self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Corps', a['cv_key'])
        r = self.c.brouillon_ecrire(a['id'], None, 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Corps', beta, etag=r['vue']['etag'])
        p = r['vue']['pieces']
        self.assertEqual([x['nom'] for x in p], ['2026-12-14_CV_X2-Beta.pdf'])
        nom, ctype, data = self.c.brouillon_piece(a['id'], 0)
        self.assertEqual(data, PDF_B)
        self.assertEqual(self.c.fiche(a['id'])['cv_key'], beta)

    def test_pieces_ajoutees_ailleurs_sont_conservees(self):
        a = self.by('Alpha')
        r = self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Corps', a['cv_key'])
        with closing(self.c._db()) as db:
            b = self.c._row_brouillon(db, a['id'], 'candidature')
        raw = self.mail.fetch('perso', b['message_id'])
        parsed = C.parse_message(raw)
        _, raw2 = C.build_message('moi@banc.invalid', 'rh@alpha-fictive.invalid', 'O', 'Corps', cv=('2026-12-13_CV_X1-Alpha.pdf', PDF_A),
                                  others=[('Diplome.pdf', 'application/pdf', PDF_B)], dossier_id=a['id'])
        mid2 = C.parse_message(raw2)['message_id']
        self.mail.append('perso', raw2, mid2)
        with closing(self.c._db()) as db:
            db.execute('update brouillons set message_id=? where id=?', (mid2, b['id'])); db.commit()
        etag = C.parse_message(raw2)['etag']
        r2 = self.c.brouillon_ecrire(a['id'], None, 'candidature', 'rh@alpha-fictive.invalid', 'O2', 'Corps', a['cv_key'], etag=etag)
        self.assertEqual(sorted(p['nom'] for p in r2['vue']['pieces']), ['2026-12-13_CV_X1-Alpha.pdf', 'Diplome.pdf'])

    def test_conflit_si_le_brouillon_a_change_dans_la_boite(self):
        a = self.by('Alpha')
        r = self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Corps', a['cv_key'])
        with self.assertRaises(C.CandError) as cm:
            self.c.brouillon_ecrire(a['id'], None, 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Autre', a['cv_key'], etag='faux')
        self.assertEqual(cm.exception.status, 409)

    def test_brouillon_supprime_de_la_boite_est_signale(self):
        a = self.by('Alpha')
        r = self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@alpha-fictive.invalid', 'O', 'Corps', a['cv_key'])
        for p in (self.root / 'boite').rglob('*.eml'):
            p.unlink()
        v = self.c.brouillon_vue(a['id'])
        self.assertFalse(v['existe']); self.assertTrue(v['introuvable'])

    def test_cv_obligatoire_et_cle_libre_refusee(self):
        a = self.by('Beta')
        with self.assertRaises(C.CandError):
            self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@beta-fictive.invalid', 'O', 'Corps')       # pas de CV
        with self.assertRaises(C.CandError):
            self.c.brouillon_ecrire(a['id'], a['rev'], 'candidature', 'rh@beta-fictive.invalid', 'O', 'Corps', '../../etc/passwd')

    def test_upload_cv_valide_seulement(self):
        with self.assertRaises(C.CandError):
            self.c.cv_import('x.pdf', base64.b64encode(b'pas un pdf').decode())
        r = self.c.cv_import('Mon CV.pdf', base64.b64encode(PDF_B).decode())
        self.assertIn(r['key'], self.c.cv_liste())


class RelanceTests(Base):
    def test_relance_refusee_tant_que_rien_n_est_envoye(self):
        a = self.by('Alpha')
        self.assertFalse(self.c.fiche(a['id'])['peut_relancer'])
        with self.assertRaises(C.CandError) as cm:
            self.c.relancer(a['id'])
        self.assertEqual(cm.exception.status, 409)

    def _envoye_avec_contact(self):
        a = self.by('Alpha')
        f = self.c.modifier(a['id'], a['rev'], {'contact_email': 'rh@alpha-fictive.invalid', 'contact_nom': 'Camille Test'})
        return self.c.etat(a['id'], f['rev'], 'envoi_confirme', '2026-12-01', True)

    def test_relance_en_un_clic_brouillon_contextualise_sans_doublon(self):
        f = self._envoye_avec_contact()
        r = self.c.relancer(f['id'])
        self.assertFalse(r['deja'])
        v = r['vue']
        self.assertIn('Camille Test', v['corps']); self.assertIn('Chef de projet IA', v['corps']); self.assertIn('01/12/2026', v['corps'])
        self.assertIn('rh@alpha-fictive.invalid', v['a']); self.assertEqual(v['pieces'], [])
        r2 = self.c.relancer(f['id'])
        self.assertTrue(r2['deja'])
        self.assertEqual(r2['vue']['message_id'], v['message_id'])
        self.assertEqual(len(list((self.root / 'boite').rglob('*.eml'))), 1)
        self.assertEqual(self.c.fiche(f['id'])['statut'], 'envoye')              # la relance préparée n'est pas un envoi
        self.assertIsNone(self.c.fiche(f['id'])['derniere_relance_le'])

    def test_relance_editable_puis_confirmee(self):
        f = self._envoye_avec_contact()
        v = self.c.relancer(f['id'])['vue']
        self.c.brouillon_ecrire(f['id'], None, 'relance', 'rh@alpha-fictive.invalid', 'Relance modifiée', 'Texte modifié', etag=v['etag'], avec_cv=False)
        self.assertEqual(self.c.brouillon_vue(f['id'], 'relance')['objet'], 'Relance modifiée')
        g = self.c.fiche(f['id'])
        with self.assertRaises(C.CandError):
            self.c.relance_faite(f['id'], g['rev'])
        g = self.c.relance_faite(f['id'], g['rev'], '2026-12-10', True)
        self.assertIsNotNone(g['derniere_relance_le'])
        self.assertFalse(any(b['etat'] == 'ouvert' for b in g['brouillons']))

    def test_relance_sans_adresse_texte_local_sans_invention(self):
        a = self.by('Alpha')
        f = self.c.etat(a['id'], a['rev'], 'depot_confirme', '2026-12-01', True)
        r = self.c.relancer(f['id'])
        self.assertTrue(r['vue']['local'])
        self.assertIn('sur votre site carrière', r['vue']['corps'])
        self.assertEqual(list((self.root / 'boite').rglob('*.eml')), [])
        self.assertTrue(self.c.relancer(f['id'])['deja'])

    def test_pas_de_relance_apres_reponse(self):
        f = self._envoye_avec_contact()
        g = self.c.etat(f['id'], f['rev'], 'reponse', '2026-12-05')
        self.assertFalse(g['peut_relancer'])
        with self.assertRaises(C.CandError):
            self.c.relancer(f['id'])


class SuiviSourceTests(unittest.TestCase):
    """Le suivi (tracker.csv) fait foi pour « Déposé » / « Écarté » ; le compteur « En cours » se calcule, jamais codé."""
    ROWS = [
        ['A', 'Dep Fictive', 'Poste D', 'Remote', 'CDI', 'https://emploi.dep-fictive.invalid/1', '', '4',
         'Déposé 14/12 ~18:02 (soumission par Thibaud : déclaration utilisateur) ; accusé mail reçu', 'Relance à préparer, non envoyée : le 04/01/2027 si aucun retour', '', '', '', ''],
        ['B', 'Dep2 Fictive', 'Poste E', 'Ville', 'CDI', 'https://emploi.dep2-fictive.invalid/2', '', '3',
         'Déposé 14/12 via Hellowork (CV FR)', 'Surveiller ; relance à préparer, non envoyée, le 21/12', '', '', '', ''],
        ['B', 'Ecart Fictive', 'Poste F', 'Ville', 'CDI', 'https://emploi.ecart-fictive.invalid/3', '', '3', 'Écarté (décision Thibaud, non)', 'Aucune', '', '', '', ''],
        ['B', 'Pret Fictive', 'Poste G', 'Ville', 'CDI', 'https://emploi.pret-fictive.invalid/4', '', '3', 'Dossier prêt, non envoyé', 'Choix À toi', '', '', '', ''],
        ['B', 'Brouillon Fictive', 'Poste H', 'Ville', 'CDI', 'https://emploi.brou-fictive.invalid/5', '', '3', 'Brouillon lettre prêt', '', '', '', '', ''],
        ['B', 'Multi Fictive', 'Responsable IA', 'Bayonne', 'CDI', 'https://emploi.multi-fictive.invalid/bayonne', '', '3', 'Dossier prêt', '', '', '', '', ''],
        ['B', 'Multi Fictive', 'Responsable IA', 'Pau', 'CDI', 'https://emploi.multi-fictive.invalid/pau', '', '3', 'Dossier prêt', '', '', '', '', ''],
        ['A', 'Partenaire Fictif', 'Poste P', 'Remote', 'CDI', 'https://emploi.part-fictive.invalid/9', '', '3', 'À étudier', '', '', '', '', ''],
        ['A', 'Cabinet Identifie', 'Poste P', 'Remote', 'CDI', 'https://emploi.part-fictive.invalid/9', '', '3', 'Dossier prêt', '', '', '', '', ''],
    ]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = make_source(self.root / 'emploi', self.ROWS)
        self.c = C.Candidatures(self.root / 'data', source_dir=self.src, mail=None)

    def tearDown(self):
        self.tmp.cleanup()

    def by(self, nom):
        return next(d for d in self.c.liste()['dossiers'] if d['entreprise'].startswith(nom))

    def test_compteur_en_cours_calcule_depuis_les_etats(self):
        k = self.c.liste()['compteurs']
        self.assertEqual(k['depose'], 2)
        self.assertEqual(k['en_cours'], 2)          # ni écarté, ni prêt, ni brouillon
        self.assertEqual(k['abandon'], 1)
        d = self.by('Dep Fictive')
        self.assertEqual(d['statut'], 'depose')
        self.assertTrue(d['depose_le'])
        self.assertIn('déclaration utilisateur', json.dumps(self.c.fiche(d['id'])['historique'], ensure_ascii=False))

    def test_dates_de_depot_et_de_relance_lues_dans_le_suivi(self):
        d1, d2 = self.by('Dep Fictive'), self.by('Dep2 Fictive')
        fmt = lambda ts: C.datetime.fromtimestamp(ts, C.TZ).strftime('%Y-%m-%d %H:%M')
        self.assertEqual(fmt(d1['depose_le'])[5:], '12-14 18:02')
        self.assertEqual(fmt(d1['relance_prevue_le'])[:10], '2027-01-04')
        self.assertEqual(fmt(d2['relance_prevue_le'])[5:10], '12-21')
        self.assertEqual(d2['prochaine_date'], d2['relance_prevue_le'])

    def test_pret_et_brouillon_ne_comptent_pas_en_cours(self):
        for n in ('Pret', 'Brouillon'):
            self.assertNotEqual(self.by(n)['statut'], 'depose')
            self.assertIsNone(self.by(n)['depose_le'])

    def test_meme_offre_plusieurs_villes_un_seul_dossier(self):
        multi = [d for d in self.c.liste()['dossiers'] if d['entreprise'].startswith('Multi')]
        self.assertEqual(len(multi), 1)
        self.assertIn('/pau', self.c.fiche(multi[0]['id'])['notes_import'])

    def test_synchronisation_automatique_quand_le_suivi_change(self):
        self.assertEqual(self.c.liste()['compteurs']['en_cours'], 2)
        with (self.src / 'tracker.csv').open(encoding='utf-8') as fh:
            rows = list(csv.reader(fh))
        for r in rows:
            if r[1] == 'Pret Fictive':
                r[8] = 'Déposé 15/12 10:00 (CV FR) ; accusé mail reçu'; r[9] = 'relance à préparer, non envoyée, le 22/12'
        with (self.src / 'tracker.csv').open('w', encoding='utf-8', newline='') as fh:
            csv.writer(fh).writerows(rows)
        self.assertEqual(self.c.liste()['compteurs']['en_cours'], 3)    # sans clic sur « Importer »
        self.assertEqual(self.by('Pret')['statut'], 'depose')

    def test_meme_lien_sous_deux_noms_un_dossier_et_import_idempotent(self):
        L = [d for d in self.c.liste()['dossiers'] if d['poste'] == 'Poste P']
        self.assertEqual(len(L), 1)
        self.assertTrue(L[0]['entreprise'].startswith('Cabinet'))
        self.assertEqual(self.c.importer()['mis_a_jour'], 0)

    def test_ecarte_efface_la_date_d_action_et_a_etudier_devient_pret(self):
        e = self.by('Ecart')
        with closing(self.c._db()) as db:
            db.execute('update dossiers set prochaine_date=? where id=?', (1797000000.0, e['id'])); db.commit()
        with (self.src / 'tracker.csv').open(encoding='utf-8') as fh:
            rows = list(csv.reader(fh))
        for r in rows:
            if r[1] == 'Ecart Fictive':
                r[8] = 'Écarté (décision, non) v2'
        with (self.src / 'tracker.csv').open('w', encoding='utf-8', newline='') as fh:
            csv.writer(fh).writerows(rows)
        self.c.importer()
        self.assertIsNone(self.by('Ecart')['prochaine_date'])
        with closing(self.c._db()) as db:
            db.execute("update dossiers set statut='a_etudier' where id=?", (self.by('Pret')['id'],)); db.commit()
        self.c.importer()
        self.assertEqual(self.by('Pret')['statut'], 'pret')

    def test_etat_fixe_a_la_main_jamais_ecrase_ni_ramene_en_arriere(self):
        e = self.by('Ecart')
        f = self.c.etat(e['id'], e['rev'], 'reouvrir')           # Thibaud rouvre : état fixé à la main
        with (self.src / 'tracker.csv').open(encoding='utf-8') as fh:
            rows = list(csv.reader(fh))
        for r in rows:
            if r[1] == 'Ecart Fictive':
                r[8] = 'Déposé 15/12 (test)'
            if r[1] == 'Dep Fictive':
                r[8] = 'Dossier prêt'                              # la source « recule » : l'import ne dégrade pas
        with (self.src / 'tracker.csv').open('w', encoding='utf-8', newline='') as fh:
            csv.writer(fh).writerows(rows)
        self.c.importer()
        self.assertEqual(self.c.fiche(e['id'])['statut'], 'pret')
        self.assertEqual(self.by('Dep Fictive')['statut'], 'depose')
        self.c.importer()
        self.assertEqual(self.c.importer()['mis_a_jour'], 0)       # idempotent


class SecuriteTests(unittest.TestCase):
    def test_aucune_fonction_d_envoi(self):
        src = (Path(__file__).resolve().parents[1] / 'candidatures.py').read_text(encoding='utf-8')
        for interdit in ('smtplib', 'sendmail', 'send_message', '.send(', 'SMTP('):
            self.assertNotIn(interdit, src)
        self.assertFalse(hasattr(C.ImapMail, 'send')); self.assertFalse(hasattr(C.FileMail, 'send'))

    def test_dossier_hors_source_refuse(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            src = make_source(root / 'emploi')
            c = C.Candidatures(root / 'data', source_dir=src, mail=None)
            c.importer()
            d = c.liste()['dossiers'][0]
            with closing(c._db()) as db:
                db.execute("update dossiers set dossier_rel='../../etc/hostname' where id=?", (d['id'],)); db.commit()
            with self.assertRaises(C.CandError):
                c.dossier_chemin(d['id'])

    def test_permissions_privees(self):
        with tempfile.TemporaryDirectory() as t:
            c = C.Candidatures(Path(t) / 'data')
            self.assertEqual(oct(c.dir.stat().st_mode & 0o777), '0o700')
            self.assertEqual(oct(c.db_path.stat().st_mode & 0o777), '0o600')


if __name__ == '__main__':
    unittest.main()
