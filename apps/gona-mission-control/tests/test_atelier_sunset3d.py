import json
import os
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import test_atelier as banc
else:
    import test_atelier as banc
import atelier_projection as ap
import atelier_sunset
from atelier_sunset3d import demo, depuis_reel
from tests.test_atelier_projection import base


class Demo(unittest.TestCase):
    def test_contrat(self):
        d = demo()
        self.assertEqual(d, demo())
        self.assertIs(d['fictif'], True)
        self.assertIs(d['gona']['envoi'], False)
        self.assertEqual(d['gona']['role'], 'Direction · directrice 3D originale')
        texte = json.dumps(d, ensure_ascii=False)
        self.assertNotRegex(texte, r'(?i)/home|~|http|@|[<>]|[a-z]:\\\\')
        sans_refs = texte.replace('Hermès/Kanban', '').replace('démo/FICT-', '')
        self.assertNotIn('/', sans_refs)
        self.assertEqual([p['id'] for p in d['postes']],
                         ['reception', 'poste-1', 'poste-2', 'poste-3', 'poste-4', 'technique'])
        missions = [p['mission'] for p in d['postes']]
        for m in missions:
            self.assertEqual(set(m), set('ref titre responsable etat etat_code maj blocage echange '
                                         'resultat avancement prochaine_etape preuve'.split()))
        self.assertEqual(missions[1]['etat_code'], 'bloque')
        self.assertEqual(missions[1]['blocage'], {
            'categorie': 'technique', 'cause': 'Pièce jointe absente',
            'detail': "La preuve demandée n'est pas rattachée à la mission.",
            'action': 'Rattacher la pièce jointe au dossier, puis relancer la vérification.'
        })
        self.assertIsNone(missions[-1]['maj'])
        self.assertEqual(missions[-1]['echange'], [])
        # Prochaine étape et preuve datée : deux champs de la fiche de reprise.
        self.assertEqual(missions[2]['prochaine_etape'], 'Vérifier les 7 fiches restantes')
        self.assertEqual(missions[2]['preuve'], {'at': '2027-01-01T17:40:20+01:00', 'etape': 14})
        self.assertEqual(missions[3]['preuve'], {'at': '2027-01-01T17:41:20+01:00', 'etape': None})
        self.assertIsNone(missions[0]['prochaine_etape'])
        self.assertIsNone(missions[0]['preuve'])
        codes = [m['etat_code'] for m in missions]
        self.assertEqual(d['compteurs'], dict(atoi=codes.count('a_toi'), blocages=codes.count('bloque'),
                                             resultats=codes.count('termine'), production=codes.count('en_cours')))
        self.assertEqual(d['compteurs'], dict(atoi=1, blocages=1, resultats=1, production=2))


class DemoAgents(unittest.TestCase):
    def test_contrat(self):
        from atelier_sunset3d import demo_agents
        d = demo_agents()
        self.assertEqual(d, demo_agents())
        self.assertIs(d['fictif'], True)
        self.assertEqual((d['monde'], d['total'], d['tronque']), ('demo', 3, 0))
        self.assertEqual(len(d['agents']), 3)
        self.assertEqual(len({a['id'] for a in d['agents']}), 3)
        postes = {p['id']: p['mission'] for p in demo()['postes']}
        for a in d['agents']:
            self.assertNotRegex(a['id'], r'(?i)gona')
            self.assertIsInstance(a['modele_observe'], bool)
            if a['poste']:
                self.assertEqual(postes[a['poste']]['ref'], a['mission']['ref'])
        pcts = [a['progression']['pct'] for a in d['agents'] if a['progression']]
        self.assertEqual(pcts, [67])                     # 14/21 étapes validées, pas un rang
        self.assertTrue(any(a['progression'] is None and a['etat'] for a in d['agents']))
        self.assertTrue(any(a['modele_observe'] is False for a in d['agents']))
        self.assertTrue(any(a['poste'] is None for a in d['agents']))
        texte = json.dumps(d, ensure_ascii=False)
        self.assertNotRegex(texte, r'(?i)/home|~|http|@|[<>]')


class Routes(unittest.TestCase):
    harnais = banc.AtelierDansMissionControl
    setUpClass = classmethod(harnais.setUpClass.__func__)
    tearDownClass = classmethod(harnais.tearDownClass.__func__)
    setUp = harnais.setUp
    tearDown = harnais.tearDown
    requete = harnais.requete
    session = harnais.session

    def test_pages(self):
        for suffixe, texte in [('', b'banc de test V2'), ('?vue=sunset', b'sunset.js'),
                               ('?vue=sunset3d', b'sunset3d.js'),
                               ('?monde=reel&vue=sunset3d', b'id="bascule" hidden'),
                               ('?vue=sunset3d&monde=demo', b'sunset3d.js')]:
            code, headers, body = self.requete('/atelier' + suffixe)
            self.assertEqual(code, 200)
            self.assertIn(texte, body)
            self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        for chemin in ('/sunset3d.js', '/sunset3d.css', '/sunset3d-panorama.js',
                       '/vendor/three.module.min.js'):
            self.assertEqual(self.requete(chemin)[0], 200)

    def test_panorama_charge_avant_la_scene(self):
        # Le panorama côtier est un script séparé, chargé avant la scène qui l’utilise.
        _, _, page = self.requete('/atelier?vue=sunset3d&monde=demo')
        panorama, scene = page.find(b'sunset3d-panorama.js'), page.find(b'sunset3d.js')
        self.assertGreater(panorama, 0)
        self.assertLess(panorama, scene)
        code, _, script = self.requete('/sunset3d-panorama.js')
        self.assertEqual(code, 200)
        self.assertIn(b'window.SunsetPanorama', script)
        for palette in (b'#593f76', b'#e76a82', b'#ffc079', b'#ffe395', b'#070c22', b'#874c84'):
            self.assertIn(palette, script)

    def test_identite_espace(self):
        # Identité de l’espace (REVUE-02 §3) servie dans la scène : accueil ambre courbe, îlots cyan,
        # bureau panoramique de la mezzanine, ombres de palmes, reflets, soleil rasant, éclat d’un résultat.
        code, _, script = self.requete('/sunset3d.js')
        self.assertEqual(code, 200)
        for marque in (b'arcAccueil', b'arcBureau', b"name='accueil-courbe'", b'ilot-lisere-',
                       b'mezzanine-bureau', b'peindreOmbresPalmes', b'peindreReflets', b'soleilRasant',
                       b'allumerPoste', b'SunsetPanorama?.atmosphere',
                       # Éclat de résultat : état antérieur par référence, postes ET hors scène,
                       # et transition documentée vers « terminé » seulement.
                       b'etatsParRef', b'etatsPrecedents', b"code !== 'termine'"):
            self.assertIn(marque, script)
        # Aucun asset externe ajouté : pas d’URL distante dans la scène ni de nouveau script dans la page.
        self.assertNotRegex(script, rb'https?://')
        _, _, page = self.requete('/atelier?vue=sunset3d&monde=demo')
        self.assertEqual(page.count(b'<script'), 2)

    def test_session_sans_base(self):
        chemin = '/api/atelier/sunset3d/demo'
        with patch.object(banc.server, 'atelier_banc') as acces:
            self.assertEqual(self.requete(chemin)[0], 401)
            code, _, d = self.requete(chemin, entetes=self.session())
            self.assertEqual(code, 200)
            self.assertEqual(d, demo())
            acces.assert_not_called()

    def test_agents(self):
        chemin = '/api/atelier/sunset3d/agents'
        self.assertEqual(self.requete(chemin)[0], 401)
        code, _, d = self.requete(chemin + '?monde=demo', entetes=self.session())
        self.assertEqual(code, 200)
        self.assertIs(d['fictif'], True)
        self.assertEqual(len(d['agents']), 3)
        self.assertEqual(self.requete(chemin + '?monde=autre', entetes=self.session())[0], 409)
        with tempfile.TemporaryDirectory() as tmp:
            maintenant = time.time()
            cfg = base(Path(tmp), [dict(id='t_run', title='En cours', status='running',
                                       assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=7)],
                       runs=[(7, 't_run', 'gpt5', 'running', os.getpid(), maintenant - 60, maintenant - 2, None)])
            with patch.object(banc.server, 'atelier_config', return_value=cfg):
                b = banc.server._atelier_bench.Banc(cfg, token=None, mode_reel=True)
                with patch.object(banc.server, 'atelier_banc', return_value=b):
                    code, _, d = self.requete(chemin + '?monde=reel', entetes=self.session())
                    self.assertEqual(code, 200)
                    self.assertIs(d['fictif'], False)
                    self.assertEqual((d['monde'], d['board']), ('reel', 'gona'))
                    self.assertIsInstance(d['curseur'], int)
                    self.assertNotIn('gona', [a['id'] for a in d['agents']])
                    actif = next(a for a in d['agents'] if a['id'] == 'run:7')
                    self.assertEqual(actif['mission']['ref'], 'gona/t_run')
                    self.assertEqual(actif['poste'], 'poste-2')      # mission vérifiée affichée au poste 2
                    self.assertIsNone(actif['progression'])          # aucune étape déclarée : jamais 0 %
                    b.mode_reel = False
                    self.assertEqual(self.requete(chemin + '?monde=reel', entetes=self.session())[0], 409)

    def test_reel(self):
        chemin = '/api/atelier/sunset3d/reel'
        self.assertEqual(self.requete(chemin)[0], 401)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = base(Path(tmp), [])
            vide = banc.server._atelier_bench.Banc(cfg, token=None, mode_reel=True)
            with patch.object(banc.server, 'atelier_banc', return_value=vide):
                code, _, d = self.requete(chemin, entetes=self.session())
                self.assertEqual(code, 200)
                self.assertIs(d['fictif'], False)
                self.assertEqual([p['zone'] for p in d['postes']], ['libre'] * 6)
                vide.mode_reel = False
                self.assertEqual(self.requete(chemin, entetes=self.session())[0], 409)
                self.assertEqual(self.requete('/api/atelier/sunset3d/demo', entetes=self.session())[2], demo())


class DepuisReel(unittest.TestCase):
    def instantane(self, cartes, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = base(Path(tmp), cartes, **kwargs)
            return atelier_sunset.reel(ap.Registre(cfg, 'gona'), 1000)

    def test_contrat(self):
        snap = self.instantane([
            dict(id='a', title='Dossier /home/exemple/x', status='running'),
            dict(id='b', title='Vérifier', status='blocked', block_kind='outil'),
            dict(id='c', title='Livrer', status='done', completed_at=980, result='privé'),
            dict(id='d', title='Accueil', status='ready'),
            dict(id='e', title='Demain', status='scheduled', scheduled_until=1200),
        ], events=[('c', None, 'completed', None, 980)])
        snap['lecteur'] = 'privé'
        d = depuis_reel(snap)
        self.assertEqual(set(d), set(demo()))
        self.assertIs(d['fictif'], False)
        self.assertEqual(d['monde'], 'reel')
        for k in ('temps', 'seuil', 'board'):
            self.assertEqual(d[k], snap[k])
        self.assertEqual([(p['id'], p['nom']) for p in d['postes']],
                         [(p['id'], p['nom']) for p in demo()['postes']])
        missions = [p['mission'] for p in d['postes']]
        self.assertEqual([m['ref'] for m in missions], ['gona/d', 'gona/b', 'gona/a', 'gona/c', None, 'gona/e'])
        for m in missions:
            self.assertEqual(set(m), set(demo()['postes'][0]['mission']))
        self.assertEqual(missions[1]['blocage'], dict(categorie='technique', cause='raison technique (outil)'))
        self.assertEqual(missions[3]['resultat'], 'Résultat disponible')
        self.assertEqual(d['compteurs'], dict(atoi=0, blocages=1, resultats=1, production=1))
        self.assertEqual(d['hors_scene'], [])
        self.assertEqual(set(d['gona']), set(demo()['gona']))
        self.assertEqual(d['gona']['note'], "Source réelle en lecture seule : la conversation s'ouvre "
                         "dans Mission Control, bouton Parler à GONA.")
        self.assertEqual(d['gona']['fil'], [])
        self.assertIs(d['gona']['envoi'], False)
        self.assertEqual(d['gona']['role'], 'Direction · directrice 3D originale')
        self.assertNotRegex(json.dumps(d, ensure_ascii=False).replace('gona/', ''),
                            r'(?i)/|~|http|@|[<>]|privé|lecteur|pieces|journal')

    def test_vide(self):
        d = depuis_reel(self.instantane([]))
        self.assertEqual(d['compteurs'], dict(atoi=0, blocages=0, resultats=0, production=0))
        self.assertEqual(d['hors_scene'], [])
        self.assertEqual([p['zone'] for p in d['postes']], ['libre'] * 6)
        for p in d['postes']:
            self.assertEqual(p['mission'], dict(ref=None, titre='Aucune mission dans cette zone',
                             responsable='Non renseigné', etat='Libre', etat_code='libre', maj=None,
                             blocage=None, resultat=None, avancement=None, echange=[],
                             prochaine_etape=None, preuve=None))

    def test_motif_absent_et_journal(self):
        snap = self.instantane([dict(id='b', title='Vérifier', status='blocked')])
        t = snap['taches'][0]
        t.update(motif=None, faites=14, total=12, agent='', fin_run='fin', debut='début',
                 journal=[dict(at=None, texte=str(i), info='privé') for i in range(6)])
        m = depuis_reel(snap)['postes'][1]['mission']
        self.assertEqual(m['blocage']['cause'], '')
        self.assertEqual(m['maj'], 'fin')
        self.assertEqual(m['avancement'], dict(faites=14, total=None, unite='étapes'))
        self.assertEqual(m['echange'], [dict(at=None, texte=str(i), auteur='Kanban') for i in range(2, 6)])
        for invalide in (-1, True, 1.5):
            t['faites'] = invalide
            self.assertIsNone(depuis_reel(snap)['postes'][1]['mission']['avancement'])

    def test_prochaine_etape_et_preuve_datee(self):
        snap = self.instantane([dict(id='a', title='Dossier', status='running')])
        t = snap['taches'][0]
        t.update(suite='Vérifier les 7 fiches restantes',
                 preuve=dict(id=3, at='2027-01-02T09:15:30+01:00', etape=3))
        m = depuis_reel(snap)['postes'][2]['mission']
        self.assertEqual(m['prochaine_etape'], 'Vérifier les 7 fiches restantes')
        self.assertEqual(m['preuve'], dict(at='2027-01-02T09:15:30+01:00', etape=3))
        # Une étape absente ou invalide n'est jamais inventée.
        for invalide in (None, 0, -2, True, '3'):
            t['preuve'] = dict(at='2027-01-02T09:15:30+01:00', etape=invalide)
            self.assertEqual(depuis_reel(snap)['postes'][2]['mission']['preuve'],
                             dict(at='2027-01-02T09:15:30+01:00', etape=None))
        t['preuve'] = dict(at='', etape=3)
        t['suite'] = '   '
        m = depuis_reel(snap)['postes'][2]['mission']
        self.assertIsNone(m['preuve'])
        self.assertIsNone(m['prochaine_etape'])

    def test_deux_blocages_reels(self):
        snap = self.instantane([])
        snap['taches'] = [dict(key=ref, titre=ref, zone='production', bloque=True, resultat=False)
                          for ref in ('premiere', 'seconde')]
        d = depuis_reel(snap)
        bloques = {p['id']: p['mission']['ref'] for p in d['postes']
                   if p['mission']['etat_code'] == 'bloque'}
        # Une tâche bloquée n'occupe plus le poste Production (mêmes critères pour compter et filtrer).
        self.assertEqual(bloques, {'poste-1': 'premiere', 'poste-4': 'seconde'})
        self.assertEqual(d['compteurs'], dict(atoi=0, blocages=2, resultats=0, production=0))

    def test_priorites_et_compteurs_au_dela_des_postes(self):
        snap = self.instantane([])

        def carte(key, zone, bloque=False, resultat=False):
            return dict(key=key, titre=key, zone=zone, bloque=bloque, resultat=resultat)

        snap['taches'] = [
            carte('accueil', 'reception', resultat=True), carte('choix', 'atoi', bloque=True),
            carte('livré', 'termine', resultat=True), carte('autre', 'termine', resultat=True),
            carte('travail', 'production'), carte('attente', 'reporte'),
            carte('suite', 'production'), carte('hors champ', 'production'),
        ]
        d = depuis_reel(snap)
        self.assertEqual(len(snap['taches']), 8)
        # Une décision À toi n'occupe pas le poste Blocage ; le poste 4 prend le dossier restant.
        self.assertEqual([p['mission']['ref'] for p in d['postes']],
                         ['accueil', None, 'travail', 'livré', 'choix', 'attente'])
        self.assertEqual(d['postes'][4]['mission']['etat_code'], 'a_toi')
        # Compteurs sur l'état affiché (_mission) : un blocage en zone atoi reste une décision À toi.
        self.assertEqual(d['compteurs'], dict(atoi=1, blocages=0, resultats=2, production=3))
        self.assertEqual([h['ref'] for h in d['hors_scene']], ['autre', 'suite', 'hors champ'])

    def test_revue2_bloquee_en_production_et_hors_scene(self):
        snap = self.instantane([])

        def carte(key, zone, bloque=False, resultat=False):
            return dict(key=key, titre=key, zone=zone, bloque=bloque, resultat=resultat)

        snap['taches'] = [
            carte('accueil', 'reception', resultat=True),
            carte('bloque-prod', 'production', bloque=True),
            carte('encours', 'production'),
            carte('livre', 'termine', resultat=True),
            carte('attente', 'reporte'),
            carte('decision', 'atoi'),
            carte('hors-encours', 'production'),
            carte('hors-recu', 'reception'),
        ]
        d = depuis_reel(snap)
        self.assertEqual(len(snap['taches']), 8)
        self.assertEqual([p['mission']['ref'] for p in d['postes']],
                         ['accueil', 'bloque-prod', 'encours', 'livre', 'decision', 'attente'])
        self.assertEqual(d['postes'][1]['mission']['etat_code'], 'bloque')
        # Une tâche zone=production bloquée compte en blocage, jamais en production.
        self.assertEqual(d['compteurs'], dict(atoi=1, blocages=1, resultats=1, production=2))
        self.assertEqual([(h['ref'], h['etat_code'], h['etat']) for h in d['hors_scene']],
                         [('hors-encours', 'en_cours', 'En cours'), ('hors-recu', 'recu', 'Reçu')])
        # Un dossier hors scène porte la même fiche que sur un poste (cause, preuve datée, suite).
        self.assertEqual(set(d['hors_scene'][0]), set(d['postes'][0]['mission']))

    def test_revue2_transition_termine(self):
        snap = self.instantane([])

        def carte(key, zone, bloque=False, resultat=False):
            return dict(key=key, titre=key, zone=zone, bloque=bloque, resultat=resultat)

        avant = [carte('accueil', 'reception', resultat=True), carte('bloque-prod', 'production', bloque=True),
                 carte('encours', 'production'), carte('livre', 'termine', resultat=True),
                 carte('attente', 'reporte'), carte('decision', 'atoi'),
                 carte('hors-encours', 'production'), carte('hors-recu', 'reception')]
        snap['taches'] = list(avant)
        d1 = depuis_reel(snap)
        self.assertEqual(d1['postes'][2]['mission']['ref'], 'encours')
        self.assertEqual(d1['compteurs'], dict(atoi=1, blocages=1, resultats=1, production=2))
        # Transition : la mission suivie passe à Terminé, premier dossier clos de l'instantané.
        snap['taches'] = ([carte('encours', 'termine', resultat=True)]
                          + [t for t in avant if t['key'] != 'encours'])
        d2 = depuis_reel(snap)
        poste3 = d2['postes'][3]['mission']
        self.assertEqual((poste3['ref'], poste3['etat_code'], poste3['etat'], poste3['resultat']),
                         ('encours', 'termine', 'Terminé', 'Résultat disponible'))
        self.assertEqual(d2['compteurs'], dict(atoi=1, blocages=1, resultats=2, production=1))
        self.assertEqual([h['ref'] for h in d2['hors_scene']], ['livre', 'hors-recu'])
