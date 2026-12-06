import json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arpagona_api import pilotage
from arpagona_api.pilotage import Pilotage, PilotageError, TZ, valider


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


def coches(*jours):
    """État minimal : une coche non annulée par jour donné."""
    return {'historique': [{'type': 'coche', 'date': j, 'action': 'x', 'points': 0} for j in jours]}


class SerieTests(unittest.TestCase):
    def jours(self, etat, auj):
        return pilotage.serie(etat, datetime.fromisoformat(auj).date())

    def test_aucune_coche_ou_ancien_fichier_sans_historique(self):
        self.assertEqual(self.jours({}, '2026-12-07')['jours'], 0)
        self.assertEqual(self.jours({}, '2026-12-07')['statut'], 'a_commencer')
        self.assertEqual(self.jours({'actions': []}, '2026-12-07')['meilleure'], 0)

    def test_jours_consecutifs_et_aujourdhui_pas_encore_coche(self):
        e = coches('2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06')
        r = self.jours(e, '2026-12-06')
        self.assertEqual((r['jours'], r['aujourdhui_fait'], r['statut']), (4, True, 'fait'))
        r = self.jours(e, '2026-12-07')   # lundi matin : la série tient, rien à cocher encore
        self.assertEqual((r['jours'], r['aujourdhui_fait'], r['statut']), (4, False, 'a_poursuivre'))

    def test_un_jour_de_grace_par_semaine(self):
        e = coches('2026-12-01', '2026-12-02', '2026-12-04', '2026-12-05')   # mer 03/12 manqué, même semaine ISO
        r = self.jours(e, '2026-12-05')
        self.assertEqual((r['jours'], r['grace_utilisee']), (4, True))

    def test_deux_jours_manques_dans_la_meme_semaine_cassent_la_serie(self):
        e = coches('2026-12-01', '2026-12-05', '2026-12-06')   # mer 02, jeu 03, ven 04 manqués ; 05 et 06 : semaine 49
        r = self.jours(e, '2026-12-06')
        self.assertEqual(r['jours'], 2)   # grace sur le 04, le 03 casse
        self.assertEqual(r['meilleure'], 2)

    def test_la_grace_se_renouvelle_chaque_semaine(self):
        # dim 29/11 (sem 48) ; trou lun 30/11 (sem 49) gracié ; mar 01 ; trou mer 02 : 2e manque sem 49 -> casse
        e = coches('2026-11-28', '2026-11-29', '2026-12-01', '2026-12-03')
        self.assertEqual(self.jours(e, '2026-12-03')['jours'], 2)   # 03 actif, 02 gracié, 01 actif, 30 : 2e manque de la semaine
        e2 = coches('2026-11-28', '2026-11-29', '2026-12-01', '2026-12-02')   # trou lun 30/11 gracié seulement
        self.assertEqual(self.jours(e2, '2026-12-02')['jours'], 4)

    def test_repos_reel_compte_comme_un_jour(self):
        s = etat()
        pr = Pilotage(Path(tempfile.mkdtemp()) / 'state.json')
        pr.path.write_text(json.dumps(s), encoding='utf-8')
        r = pr.cocher('r1', True, at('2026-12-05'))   # action de repos
        self.assertEqual(r['serie']['jours'], 1)
        self.assertEqual(r['serie']['statut'], 'fait')

    def test_decocher_retire_le_jour(self):
        pr = Pilotage(Path(tempfile.mkdtemp()) / 'state.json')
        pr.path.write_text(json.dumps(etat()), encoding='utf-8')
        pr.cocher('a2', True, at('2026-12-03'))   # travail à 0 point : le jour compte quand même
        self.assertEqual(pr.snapshot(at('2026-12-03'))['calcul']['serie']['jours'], 1)
        pr.cocher('a2', False, at('2026-12-03'))
        self.assertEqual(pr.snapshot(at('2026-12-03'))['calcul']['serie']['jours'], 0)

    def test_le_futur_et_les_jours_d_avant_la_premiere_coche_ne_comptent_pas(self):
        e = coches('2026-12-20')
        self.assertEqual(self.jours(e, '2026-12-07')['jours'], 0)
        e = coches('2026-12-05')
        self.assertEqual(self.jours(e, '2026-12-05')['jours'], 1)   # pas de « grâce » fictive avant le premier jour

    def test_serie_cassee_texte_neutre_sans_perte_de_points(self):
        e = coches('2026-11-20', '2026-11-21')
        r = self.jours(e, '2026-12-05')
        self.assertEqual((r['jours'], r['statut'], r['meilleure']), (0, 'a_commencer', 2))


class RecompenseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.json'
        self.p = Pilotage(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def ecrire(self, s):
        self.path.write_text(json.dumps(s), encoding='utf-8')

    def test_septieme_jour_de_serie_donne_une_recompense_une_seule_fois(self):
        s = etat()
        s['historique'] = coches(*['2026-12-%02d' % d for d in range(7, 13)])['historique']   # 6 jours déjà faits (07..12)
        s['actions'] = [{'id': 'j13', 'date': '2026-12-13', 'titre': 'Repos', 'type': 'repos', 'resultat': 'repos_reel', 'fait': False}]
        self.ecrire(s)
        r = self.p.cocher('j13', True, at('2026-12-13'))
        self.assertEqual(r['serie']['jours'], 7)
        self.assertEqual(r['recompense'], {'serie': 7})
        self.assertIsNone(self.p.cocher('j13', True, at('2026-12-13'))['recompense'])   # déjà coché : pas de rejeu

    def test_passage_de_niveau_donne_une_recompense(self):
        s = etat()
        s['historique'] = [{'ts': 'x', 'date': '2026-12-01', 'type': 'resultat', 'points': 145, 'label': 'x'}]
        self.ecrire(s)
        r = self.p.cocher('a1', True, at('2026-12-03'))   # +10 : 155 >= 150
        self.assertEqual(r['recompense']['niveau'], {'niveau': 2, 'nom': 'Terrain'})

    def test_pas_de_recompense_a_la_decoche_ni_sans_evenement(self):
        self.ecrire(etat())
        self.assertIsNone(self.p.cocher('a1', True, at('2026-12-03'))['recompense'])
        self.assertIsNone(self.p.cocher('a1', False, at('2026-12-03'))['recompense'])

    def test_ancien_fichier_sans_cle_nouvelle_reste_lisible(self):
        self.ecrire({'version': 1, 'actions': [], 'historique': []})
        c = self.p.snapshot(at('2026-12-03'))['calcul']
        self.assertEqual(c['serie']['jours'], 0)


if __name__ == '__main__':
    unittest.main()
