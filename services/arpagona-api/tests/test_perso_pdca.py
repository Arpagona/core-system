import json, sys, tempfile, unittest
from datetime import date, datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arpagona_api.pdca import Pdca, PdcaError, TZ, urgence, ligne_carte, migrer
from entites_test import installer as _installer_entites
_installer_entites()

AUJ = date(2026, 12, 3)
CARTES = {
    't_aaaaaaaa': {'id': 't_aaaaaaaa', 'title': 'John — pilote', 'status': 'ready', 'tenant': 'arpagona', 'priority': 9, 'block_kind': 'needs_input',
                   'body': 'Prochaine action : Obtenir les faits.\nÉchéance : 05/12/2026\n'},
    't_bbbbbbbb': {'id': 't_bbbbbbbb', 'title': 'Nersac', 'status': 'blocked', 'tenant': 'lab3d', 'priority': 9, 'block_kind': 'needs_input', 'body': ''},
    't_cccccccc': {'id': 't_cccccccc', 'title': 'Carte terminée', 'status': 'done', 'tenant': 'lab3d', 'priority': 9, 'body': ''},
    't_dddddddd': {'id': 't_dddddddd', 'title': 'Carte du mauvais tenant', 'status': 'ready', 'tenant': 'arpagona', 'priority': 9, 'body': ''},
}


def at(day):
    return datetime.fromisoformat(day + 'T09:00:00').replace(tzinfo=TZ)


class PdcaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'pdca.json'
        self.pil = {'actions': [{'id': 'p1', 'date': '2026-12-03', 'titre': 'Écrire à John', 'fait': False},
                                {'id': 'p2', 'date': '2026-12-10', 'titre': 'Envoyer le devis', 'fait': False}]}
        self.conf = {'version': 1, 'maj': '2026-12-03', 'domaines': {
            'arpagona': {'nom': 'ARPAGONA', 'tenant': 'arpagona', 'plan': {'objectif': 'o', 'echeance': '2026-12-03'},
                         'suite': [{'pilotage': 'p1', 'carte': 't_aaaaaaaa', 'duree': '10 min'}, {'carte': 't_aaaaaaaa'}],
                         'check': [{'nom': 'Clients', 'valeur': '0', 'cible': '1'}], 'act': ['a']},
            'lab3d': {'nom': 'LAB3D', 'tenant': 'lab3d', 'plan': {},
                      'suite': [{'carte': 't_cccccccc'}, {'carte': 't_dddddddd', 'action': 'Ne doit pas fuiter'},
                                {'pilotage': 'p2', 'duree': '20 min'}, {'carte': 't_bbbbbbbb', 'action': 'Décider Nersac', 'duree': '30 min', 'echeance': '2026-12-20'}]}}}
        self.save()

    def tearDown(self):
        self.tmp.cleanup()

    def save(self):
        self.path.write_text(json.dumps(self.conf), encoding='utf-8')

    def make(self):
        return Pdca(self.path, card=lambda i: CARTES.get(i), cards=lambda: list(CARTES.values()), pilotage=lambda: self.pil)

    def snap(self, day='2026-12-03'):
        """Ancien format v1 : un projet par domaine ; on rend le projet unique de chaque domaine."""
        return {k: d['projets'][0] for k, d in self.make().snapshot(at(day))['domaines'].items()}

    def test_urgence_rouge_orange_vert(self):
        self.assertEqual([urgence(x, AUJ) for x in ('2026-11-30', '2026-12-03', '2026-12-04')], ['rouge'] * 3)
        self.assertEqual([urgence(x, AUJ) for x in ('2026-12-05', '2026-12-10')], ['orange'] * 2)
        self.assertEqual([urgence(x, AUJ) for x in ('2026-12-11', None, '', 'n’importe quoi')], ['vert'] * 4)

    def test_prochaine_action_unique_avec_carte_et_urgence(self):
        d = self.snap()['arpagona']
        p = d['prochaine']
        self.assertEqual((p['action'], p['duree'], p['urgence']), ('Écrire à John', '10 min', 'rouge'))
        self.assertEqual(p['carte']['id'], 't_aaaaaaaa')
        self.assertTrue(p['carte']['attend_thibaud'])
        self.assertEqual(len(d['ensuite']), 1)

    def test_cochee_dans_pilotage_passe_a_la_suivante(self):
        self.pil['actions'][0]['fait'] = True
        p = self.snap()['arpagona']['prochaine']
        self.assertEqual(p['action'], 'Obtenir les faits.')       # texte de la carte
        self.assertEqual((p['echeance'], p['urgence']), ('2026-12-05', 'orange'))   # échéance de la carte

    def test_carte_terminee_est_sautee_et_autre_tenant_ecarte(self):
        d = self.snap()['lab3d']
        self.assertEqual(d['prochaine']['action'], 'Envoyer le devis')    # t_cccccccc terminée, t_dddddddd écartée
        flat = json.dumps(d, ensure_ascii=False)
        self.assertNotIn('Ne doit pas fuiter', flat)
        self.assertNotIn('mauvais tenant', flat)
        self.assertTrue(any('écartée' in e for e in d['erreurs']))
        self.assertEqual([c['id'] for c in d['do']], ['t_bbbbbbbb'])       # jamais une carte arpagona dans LAB3D
        self.assertEqual([c['id'] for c in self.snap()['arpagona']['do']], ['t_aaaaaaaa', 't_dddddddd'])

    def test_do_exclure_et_ombrelles(self):
        CARTES['t_eeeeeeee'] = {'id': 't_eeeeeeee', 'title': 'Ombrelle', 'status': 'ready', 'tenant': 'arpagona', 'priority': 100, 'body': ''}
        try:
            self.conf['domaines']['arpagona']['do_exclure'] = ['t_dddddddd']
            self.save()
            self.assertEqual([c['id'] for c in self.snap()['arpagona']['do']], ['t_aaaaaaaa'])
        finally:
            del CARTES['t_eeeeeeee']

    def test_sans_pilotage_ni_carte_lisible_la_file_reste_utilisable(self):
        self.conf['domaines']['lab3d']['suite'] = [e for e in self.conf['domaines']['lab3d']['suite'] if e.get('carte') != 't_dddddddd']
        self.save()
        pdca = Pdca(self.path, card=lambda i: None, cards=lambda: [], pilotage=lambda: None)
        d = {k: v['projets'][0] for k, v in pdca.snapshot(at('2026-12-03'))['domaines'].items()}
        self.assertEqual(d['lab3d']['prochaine']['action'], 'Décider Nersac')
        self.assertEqual(d['lab3d']['prochaine']['carte'], None)
        self.assertEqual(d['arpagona']['prochaine'], None)

    def test_plan_echeance_passee_et_check_act_repris(self):
        d = self.snap('2026-12-04')['arpagona']
        self.assertTrue(d['plan']['echeance_passee'])
        self.assertEqual((d['check'][0]['valeur'], d['act']), ('0', ['a']))

    def test_ligne_carte(self):
        self.assertEqual(ligne_carte(CARTES['t_aaaaaaaa']['body'], 'Échéance'), '05/12/2026')
        self.assertEqual(ligne_carte('', 'Échéance'), '')

    def test_fichier_absent_ou_invalide(self):
        self.assertFalse(Pdca(Path(self.tmp.name) / 'absent.json').enabled)
        with self.assertRaises(PdcaError):
            Pdca(Path(self.tmp.name) / 'absent.json').snapshot()
        self.path.write_text('{"x":1}')
        with self.assertRaises(PdcaError):
            self.make().snapshot()
        self.path.write_text('pas du json')
        with self.assertRaises(PdcaError):
            self.make().load()

    def test_progression_par_projet_etapes_faites_sur_total(self):
        from arpagona_api.pdca import progression_projets
        self.pil['actions'][0]['fait'] = True   # p1 cochée dans Cap
        snap = self.make().snapshot(at('2026-12-03'))
        p = {x['id']: x for x in progression_projets(snap)}
        self.assertEqual(p['arpagona']['fait'], 1)   # p1 faite ; la 2e entrée (carte t_aaaaaaaa, ready) ne l'est pas
        self.assertEqual(p['arpagona']['total'], 2)
        self.assertEqual(p['arpagona']['nom'], 'ARPAGONA')
        # lab3d : carte terminée = faite ; carte d'un autre tenant écartée (pas comptée) ; p2 et Nersac à faire
        self.assertEqual((p['lab3d']['fait'], p['lab3d']['total']), (1, 3))
        self.assertTrue(all(x['total'] > 0 for x in p.values()))

    def test_progression_nom_court_et_jalon(self):
        from arpagona_api.pdca import progression_projets
        self.conf['domaines']['lab3d']['nom'] = 'LAB3D'
        self.conf['domaines']['arpagona']['plan']['jalon'] = 'dossier envoyé'
        self.save()
        p = {x['id']: x for x in progression_projets(self.make().snapshot(at('2026-12-03')))}
        self.assertEqual(p['arpagona']['jalon'], 'dossier envoyé')


class PdcaProjetsTests(unittest.TestCase):
    """Schéma v2 : domaines libres, plusieurs projets par domaine, une ligne par projet."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'pdca.json'
        self.cartes = {
            't_aaaaaaaa': {'id': 't_aaaaaaaa', 'title': 'John', 'status': 'ready', 'tenant': 'arpagona', 'priority': 9, 'body': ''},
            't_bbbbbbbb': {'id': 't_bbbbbbbb', 'title': 'Cours CPRP', 'status': 'ready', 'tenant': 'prof', 'priority': 9, 'body': ''},
            't_cccccccc': {'id': 't_cccccccc', 'title': 'Matchers', 'status': 'ready', 'tenant': 'prof', 'priority': 5, 'body': ''},
            't_dddddddd': {'id': 't_dddddddd', 'title': 'Fiche Etsy', 'status': 'ready', 'tenant': 'lab3d', 'priority': 5, 'body': ''},
            't_eeeeeeee': {'id': 't_eeeeeeee', 'title': 'Ombrelle prof', 'status': 'ready', 'tenant': 'prof', 'priority': 70, 'body': ''},
            't_ffffffff': {'id': 't_ffffffff', 'title': 'Ombrelle autre tenant', 'status': 'ready', 'tenant': 'arpagona', 'priority': 70, 'body': ''},
        }
        self.conf = {'version': 2, 'maj': '2026-12-05', 'domaines': {
            'prof': {'nom': 'Prof', 'tenant': 'prof', 'projets': [
                {'id': 'cprp', 'nom': 'BTS CPRP', 'carte': 't_eeeeeeee', 'plan': {'objectif': 'Séances prêtes', 'echeance': '2026-12-20'},
                 'suite': [{'carte': 't_bbbbbbbb', 'action': 'Préparer la séance', 'duree': '40 min', 'echeance': '2026-12-12'}], 'check': [{'nom': 'Supports', 'valeur': '2', 'cible': '4'}], 'act': ['x']},
                {'id': 'matchers', 'nom': 'Matchers', 'suite': [{'carte': 't_cccccccc', 'action': 'Facturer', 'duree': '20 min', 'echeance': '2026-12-05'}]}]},
            'etsy': {'nom': 'Etsy', 'tenant': 'lab3d', 'projets': [{'id': 'fiches', 'nom': 'Fiches', 'suite': [{'carte': 't_dddddddd', 'action': 'Publier la fiche', 'duree': '15 min'}]}]},
            'vide': {'nom': 'Vide', 'tenant': 'nvtr', 'projets': [{'id': 'v', 'nom': 'Sans action', 'suite': []}]}}}
        self.save()

    def tearDown(self):
        self.tmp.cleanup()

    def save(self):
        self.path.write_text(json.dumps(self.conf), encoding='utf-8')

    def snap(self):
        c = self.cartes
        return Pdca(self.path, card=lambda i: c.get(i), cards=lambda: list(c.values())).snapshot(at('2026-12-05'))

    def test_domaines_lus_dans_le_fichier_et_une_ligne_par_projet(self):
        s = self.snap()
        self.assertEqual(list(s['domaines']), ['prof', 'etsy', 'vide'])
        self.assertEqual([p['id'] for p in s['domaines']['prof']['projets']], ['matchers', 'cprp'])   # rouge avant orange
        self.assertEqual(s['domaines']['prof']['urgence'], 'rouge')
        self.assertEqual(s['domaines']['etsy']['urgence'], 'vert')
        self.assertIsNone(s['domaines']['vide']['urgence'])
        self.assertIsNone(s['domaines']['vide']['projets'][0]['prochaine'])

    def test_projet_porte_carte_nom_domaine_et_prochaine(self):
        p = {x['id']: x for x in self.snap()['domaines']['prof']['projets']}['cprp']
        self.assertEqual((p['nom'], p['domaine'], p['domaine_nom'], p['tenant']), ('BTS CPRP', 'prof', 'Prof', 'prof'))
        self.assertEqual(p['carte']['id'], 't_eeeeeeee')
        self.assertEqual((p['prochaine']['action'], p['prochaine']['urgence'], p['urgence']), ('Préparer la séance', 'orange', 'orange'))
        self.assertEqual((p['check'][0]['valeur'], p['act']), ('2', ['x']))
        self.assertFalse(p['plan']['echeance_passee'])

    def test_do_propre_au_projet_sans_focus_du_tenant(self):
        d = self.snap()['domaines']['prof']['projets']
        self.assertEqual({p['id']: [c['id'] for c in p['do']] for p in d}, {'cprp': ['t_bbbbbbbb'], 'matchers': ['t_cccccccc']})

    def test_cloisonnement_carte_ombrelle_et_action_autre_tenant(self):
        self.conf['domaines']['prof']['projets'][0]['carte'] = 't_ffffffff'
        self.conf['domaines']['prof']['projets'][1]['suite'].append({'carte': 't_aaaaaaaa', 'action': 'Ne doit pas fuiter'})
        self.save()
        flat = json.dumps(self.snap(), ensure_ascii=False)
        self.assertNotIn('Ne doit pas fuiter', flat)
        self.assertNotIn('Ombrelle autre tenant', flat)
        p = {x['id']: x for x in self.snap()['domaines']['prof']['projets']}
        self.assertIsNone(p['cprp']['carte'])
        self.assertTrue(any('écartée' in e for e in p['cprp']['erreurs']) and any('écartée' in e for e in p['matchers']['erreurs']))

    def test_migration_v1_sans_perte_et_idempotente(self):
        v1 = {'version': 1, 'maj': 'm', 'note': 'n', 'domaines': {'lab3d': {'nom': 'LAB3D', 'tenant': 'lab3d', 'plan': {'objectif': 'o'},
              'suite': [{'carte': 't_dddddddd'}], 'check': [{'nom': 'a'}], 'act': ['z'], 'do_exclure': ['t_1']}}}
        v2 = migrer(v1)
        self.assertEqual(v2['version'], 2)
        self.assertEqual((v2['note'], v2['maj']), ('n', 'm'))
        d = v2['domaines']['lab3d']
        self.assertEqual((d['nom'], d['tenant']), ('LAB3D', 'lab3d'))
        self.assertEqual(len(d['projets']), 1)
        p = d['projets'][0]
        for k in ('plan', 'suite', 'check', 'act', 'do_exclure'):
            self.assertEqual(p[k], v1['domaines']['lab3d'][k])
        self.assertTrue(p['do_focus'])
        self.assertEqual(migrer(v2), v2)
        self.assertEqual(v1['domaines']['lab3d'].get('projets'), None)   # entrée non modifiée

    def test_ancien_format_lu_a_la_volee_avec_focus_du_tenant(self):
        self.path.write_text(json.dumps({'version': 1, 'domaines': {'prof': {'nom': 'Prof', 'tenant': 'prof', 'suite': [{'carte': 't_cccccccc', 'action': 'Facturer'}]}}}))
        p = self.snap()['domaines']['prof']['projets'][0]
        self.assertEqual([c['id'] for c in p['do']], ['t_bbbbbbbb', 't_cccccccc'])   # focus du tenant (priorité 9) puis la suite

    def test_fichier_invalide(self):
        for projets in ({'a': 1}, [{'nom': 'sans id'}], [{'id': 'x'}, {'id': 'x'}]):
            self.conf['domaines']['prof']['projets'] = projets
            self.save()
            with self.assertRaises(PdcaError):
                self.snap()


if __name__ == '__main__':
    unittest.main()
