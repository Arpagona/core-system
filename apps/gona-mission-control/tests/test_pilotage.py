import json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pilotage
from pilotage import Pilotage, PilotageError, TZ, valider


def at(day, hour=9):
    return datetime.fromisoformat('%sT%02d:00:00' % (day, hour)).replace(tzinfo=TZ)


def etat():
    return {'version': 1, 'actions': [
        {'id': 'a1', 'date': '2026-12-03', 'titre': 'Écrire à John', 'type': 'contact', 'resultat': 'message_envoye', 'fait': False},
        {'id': 'a2', 'date': '2026-12-03', 'titre': 'Offre pilote 1 page', 'type': 'travail', 'resultat': None, 'fait': False},
        {'id': 'a3', 'date': '2026-12-03', 'titre': 'Appel Pulsa', 'type': 'contact', 'resultat': 'appel_tenu', 'fait': False},
        {'id': 'r1', 'date': '2026-12-05', 'titre': 'Repos 1', 'type': 'repos', 'resultat': 'repos_reel', 'fait': False},
        {'id': 'r2', 'date': '2026-12-06', 'titre': 'Repos 2', 'type': 'repos', 'resultat': 'repos_reel', 'fait': False},
        {'id': 'r3', 'date': '2026-12-07', 'titre': 'Repos 3', 'type': 'repos', 'resultat': 'repos_reel', 'fait': False},
        {'id': 'f1', 'date': '2026-12-20', 'titre': 'Futur', 'type': 'contact', 'resultat': 'message_envoye', 'fait': False}],
        'historique': []}


class PilotageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'pilotage' / 'state.json'
        self.path.parent.mkdir()
        self.path.write_text(json.dumps(etat()), encoding='utf-8')
        self.p = Pilotage(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def disk(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def test_cocher_ecrit_dans_le_fichier_et_donne_les_points_du_resultat(self):
        r = self.p.cocher('a1', True, at('2026-12-03'))
        self.assertEqual((r['points'], r['total']), (10, 10))
        d = self.disk()
        a = next(x for x in d['actions'] if x['id'] == 'a1')
        self.assertTrue(a['fait'])
        self.assertEqual(sum(h['points'] for h in d['historique']), 10)
        self.assertEqual(d['historique'][0]['type'], 'coche')

    def test_jamais_de_points_sur_le_temps_passe(self):
        self.assertEqual(self.p.cocher('a2', True, at('2026-12-03'))['points'], 0)
        self.assertEqual(self.p.snapshot(at('2026-12-03'))['calcul']['total'], 0)

    def test_cocher_deux_fois_ne_double_pas(self):
        self.p.cocher('a1', True, at('2026-12-03'))
        self.assertEqual(self.p.cocher('a1', True, at('2026-12-03'))['total'], 10)
        self.assertEqual(len(self.disk()['historique']), 1)

    def test_decocher_retire_exactement_les_points(self):
        self.p.cocher('a3', True, at('2026-12-03'))
        r = self.p.cocher('a3', False, at('2026-12-03'))
        self.assertEqual((r['points'], r['total']), (-30, 0))
        self.assertFalse(next(x for x in self.disk()['actions'] if x['id'] == 'a3')['fait'])

    def test_le_futur_ne_se_coche_pas(self):
        with self.assertRaises(PilotageError) as e:
            self.p.cocher('f1', True, at('2026-12-03'))
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(self.disk()['historique'], [])

    def test_action_inconnue_et_types_invalides(self):
        with self.assertRaises(PilotageError) as e:
            self.p.cocher('nope', True, at('2026-12-03'))
        self.assertEqual(e.exception.status, 404)
        with self.assertRaises(PilotageError):
            self.p.cocher('a1', 'oui', at('2026-12-03'))

    def test_repos_plafonne_par_semaine(self):
        self.p.cocher('r1', True, at('2026-12-05'))
        self.p.cocher('r2', True, at('2026-12-06'))
        self.assertEqual(self.p.cocher('r3', True, at('2026-12-07'))['points'], 15)   # 07/12 = autre semaine ISO
        s = etat()
        s['actions'].append({'id': 'r4', 'date': '2026-12-06', 'titre': 'Repos 4', 'type': 'repos', 'resultat': 'repos_reel', 'fait': False})
        self.path.write_text(json.dumps(s))
        self.p.cocher('r1', True, at('2026-12-05'))
        self.p.cocher('r2', True, at('2026-12-06'))
        self.assertEqual(self.p.cocher('r4', True, at('2026-12-06'))['points'], 0)

    def test_resultat_euros_jours_et_correction(self):
        self.assertEqual(self.p.resultat('jour_facture', 'Pulsa J1', 1, at('2026-12-08'))['points'], 100)
        self.assertEqual(self.p.resultat('euro_encaisse', 'Facture 1', 700, at('2026-12-09'))['points'], 70)
        self.assertEqual(self.p.resultat('correction', 'Message non envoyé', -10, at('2026-12-09'))['total'], 160)
        with self.assertRaises(PilotageError):
            self.p.resultat('temps_passe', 'x', 3, at('2026-12-09'))

    def test_niveau_et_semaine(self):
        self.p.resultat('jour_facture', 'J1', 2, at('2026-12-08'))
        c = self.p.snapshot(at('2026-12-08'))['calcul']
        self.assertEqual((c['total'], c['semaine'], c['niveau']['nom']), (200, 200, 'Terrain'))
        self.assertEqual(c['niveau']['suivant']['reste'], 200)
        self.assertEqual(self.p.snapshot(at('2026-12-15'))['calcul']['semaine'], 0)

    def test_contrat_max_3_actions_et_un_contact(self):
        s = etat()
        self.assertEqual(valider(s), [])
        s['actions'].append({'id': 'a4', 'date': '2026-12-03', 'titre': 'Une de trop', 'type': 'contact', 'resultat': None})
        self.assertTrue(any('max 3' in e for e in valider(s)))
        t = {'actions': [{'id': 'x', 'date': '2026-12-04', 'titre': 't', 'type': 'travail', 'resultat': None}]}
        self.assertTrue(any('contact' in e for e in valider(t)))
        u = {'actions': [{'id': 'y', 'date': '2026-12-04', 'titre': 't', 'type': 'travail', 'resultat': 'devis_envoye'}]}
        self.assertTrue(any('jamais de points' in e for e in valider(u)))

    def test_absent_ou_corrompu(self):
        with self.assertRaises(PilotageError) as e:
            Pilotage(Path(self.tmp.name) / 'absent.json').load()
        self.assertEqual(e.exception.status, 404)
        self.assertFalse(Pilotage(Path(self.tmp.name) / 'absent.json').enabled)
        self.path.write_text('{pas du json')
        with self.assertRaises(PilotageError) as e:
            self.p.load()
        self.assertEqual(e.exception.status, 500)

    def test_ecriture_atomique_sans_residu(self):
        self.p.cocher('a1', True, at('2026-12-03'))
        names = sorted(x.name for x in self.path.parent.iterdir())
        self.assertEqual(names, ['state.json', 'state.json.lock'])
        self.assertEqual(oct(self.path.stat().st_mode & 0o777), '0o600')


if __name__ == '__main__':
    unittest.main()
