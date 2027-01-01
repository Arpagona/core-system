"""Reports datés des questions « À toi » (01/01/2027, carte t_9fbfee51).

Une question reportée à une date future disparaît de la liste, des compteurs, de la pastille et des alertes
(qcm.snapshot() ; server._n_a_toi() ; alerts.Alerts.atoi()) ; elle revient le jour de l'échéance si elle attend encore.
Horloge contrôlée : `qcm._maintenant` est remplacé par un instant fixe (fuseau Europe/Paris).
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import qcm
import alerts
import server

TZ = ZoneInfo('Europe/Paris')
LOT = {'id': 'veille-2027-01-01', 'titre': 'Veille 18 h du 01/01/2027 : candidatures à valider', 'card': 't_572bdecf',
       'board': 'gona', 'items': [
           {'id': 'a-fluidifia', 'ordre': 10, 'question': 'Envoyer la candidature Fluidifia ?', 'duree': '20 s',
            'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]},
           {'id': 'b-lbke', 'ordre': 20, 'question': 'Envoyer la candidature LBKE ?', 'duree': '20 s',
            'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]},
           {'id': 'c-autre', 'ordre': 30, 'question': 'Garder la veille de demain ?', 'duree': '20 s',
            'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]},
       ]}


def a(jour, heure=9):
    """Instant contrôlé dans le fuseau français (les tests ne dépendent pas de l'heure réelle)."""
    return datetime(2027, 1, jour, heure, 0, tzinfo=TZ)


class ReportsQcm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'sets').mkdir()
        (self.root / 'sets' / 'veille-2027-01-01.json').write_text(json.dumps(LOT))
        self.clock = patch.object(qcm, '_maintenant', lambda: a(1))
        self.patches = [patch.object(qcm, 'QCM_DIR', self.root), patch.object(qcm, 'DECISIONS', self.root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: self.root / 'absent.db'), self.clock]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def set_clock(self, jour, heure=9):
        self.clock.stop()
        self.clock = patch.object(qcm, '_maintenant', lambda: a(jour, heure))
        self.clock.start()

    def ids(self):
        return [i['id'] for i in qcm.snapshot()['items']]

    def test_deux_reports_masques_puis_reapparition_a_echeance(self):
        self.assertEqual(self.ids(), ['a-fluidifia', 'b-lbke', 'c-autre'])
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-03')
        qcm.report('veille-2027-01-01', 'b-lbke', '2027-01-04')
        etat = json.loads((self.root / 'reports.json').read_text())
        self.assertEqual(etat, {'veille-2027-01-01/a-fluidifia': '2027-01-03', 'veille-2027-01-01/b-lbke': '2027-01-04'})
        s = qcm.snapshot()
        self.assertEqual([i['id'] for i in s['items']], ['c-autre'])
        brut = json.dumps(s)
        self.assertNotIn('Fluidifia', brut); self.assertNotIn('LBKE', brut)      # aucune trace des questions reportées
        self.assertEqual((s['items'][0]['position'], s['items'][0]['total']), (1, 1))   # compteur aligné sur la liste visible
        # Avant l'échéance : toujours rien
        self.set_clock(2)
        self.assertEqual(self.ids(), ['c-autre'])
        # Le jour de l'échéance (03/01) : la première revient, pas la seconde
        self.set_clock(3, 0)
        self.assertEqual(self.ids(), ['a-fluidifia', 'c-autre'])
        self.assertEqual(qcm.snapshot()['items'][0]['position'], 1)
        # Après l'échéance de la seconde (04/01) : les trois sont là, dans l'ordre du lot
        self.set_clock(4)
        self.assertEqual(self.ids(), ['a-fluidifia', 'b-lbke', 'c-autre'])

    def test_deux_reports_meme_lot_liste_vide(self):
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-02')
        qcm.report('veille-2027-01-01', 'b-lbke', '2027-01-02')
        qcm.report('veille-2027-01-01', 'c-autre', '2027-01-02')
        s = qcm.snapshot()
        self.assertEqual(s['items'], [])
        self.assertEqual(s['lots'][0]['total'], 3)                      # le lot reste décrit
        self.set_clock(2)
        self.assertEqual(self.ids(), ['a-fluidifia', 'b-lbke', 'c-autre'])

    def test_horloge_juste_avant_minuit_puis_apres(self):
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-02')
        self.set_clock(1, 23)
        self.assertNotIn('a-fluidifia', self.ids())                    # 01/01 23 h : encore reportée
        self.set_clock(2, 0)
        self.assertIn('a-fluidifia', self.ids())                       # 02/01 00 h : de retour

    def test_report_persiste_et_repond_reste_vrai(self):
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-03')
        qcm.report('veille-2027-01-01', 'b-lbke', '2027-01-03')
        self.assertEqual(len(qcm.snapshot()['items']), 1)
        # Une question déjà répondue avant le report n'est pas concernée ; le report d'une question répondue est refusé.
        with patch.object(qcm, '_cli'):
            qcm.answer('veille-2027-01-01', 'c-autre', 'oui')
        with self.assertRaises(qcm.QcmError):
            qcm.report('veille-2027-01-01', 'c-autre', '2027-01-05')
        self.assertEqual(qcm.snapshot()['items'], [])
        # Au réveil de l'échéance, les reports expirés sont nettoyés à la première écriture suivante.
        self.set_clock(3)
        self.assertEqual(self.ids(), ['a-fluidifia', 'b-lbke'])
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-05')
        self.assertEqual(json.loads((self.root / 'reports.json').read_text()),
                         {'veille-2027-01-01/a-fluidifia': '2027-01-05'})
        self.assertEqual(self.ids(), ['b-lbke'])

    def test_refus_des_entrees_invalides(self):
        for args in (('veille-2027-01-01', 'a-fluidifia', '2027-01-01'),      # aujourd'hui : trop tôt
                     ('veille-2027-01-01', 'a-fluidifia', '2026-12-31'),
                     ('veille-2027-01-01', 'a-fluidifia', '2027-02-30'),
                     ('veille-2027-01-01', 'a-fluidifia', 'demain'),
                     ('veille-2027-01-01', 'inconnue', '2027-01-05'),
                     ('../x', 'a-fluidifia', '2027-01-05')):
            with self.assertRaises(qcm.QcmError):
                qcm.report(*args)
        self.assertFalse((self.root / 'reports.json').exists())

    def test_sync_ancien_report_local_ne_raccourcit_jamais(self):
        # Un ancien report local (localStorage) arrive en sync : il crée le report s'il n'existe pas…
        self.assertEqual(qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-05', sync=True)['date'], '2027-01-05')
        # … une date plus courte venue d'un autre appareil ne raccourcit pas le report enregistré…
        r = qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-02', sync=True)
        self.assertTrue(r.get('conserve')); self.assertEqual(r['date'], '2027-01-05')
        self.assertEqual(json.loads((self.root / 'reports.json').read_text()),
                         {'veille-2027-01-01/a-fluidifia': '2027-01-05'})
        # … une date plus lointaine le prolonge (choix plus récent sur cet appareil)…
        self.assertEqual(qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-09', sync=True)['date'], '2027-01-09')
        # … et un report explicite (bouton Reporter) fixe la date choisie, même plus courte.
        self.assertEqual(qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-07')['date'], '2027-01-07')
        # Une date passée en sync est ignorée sans erreur (horloge d'appareil en retard) : la question reste visible.
        self.assertTrue(qcm.report('veille-2027-01-01', 'b-lbke', '2026-12-30', sync=True).get('ignore'))
        self.assertIn('b-lbke', json.dumps(qcm.snapshot()['items']))

    def test_compteurs_pastille_et_alertes_excluent_les_reports(self):
        qcm.report('veille-2027-01-01', 'a-fluidifia', '2027-01-02')
        qcm.report('veille-2027-01-01', 'b-lbke', '2027-01-02')
        pdca = SimpleNamespace(enabled=True, _gestes=lambda: {'total': 0, 'decisions': []})
        with patch.object(server, 'PDCA', pdca), patch.object(server, '_n_questions', lambda: 0):
            self.assertEqual(server._n_a_toi(), 1)                       # pastille = 1 (c-autre), pas 3
        al = alerts.Alerts(':memory:', dict, lambda u: [], lambda: qcm.snapshot()['items'],
                           lambda: {'groupes': [], 'decisions': []}, lambda: [])
        items, incomplet = al.atoi()
        self.assertFalse(incomplet)
        self.assertEqual([(i['id'], i['text']) for i in items], [('atoi:qcm:veille-2027-01-01', '1 question à compléter')])
        self.set_clock(2)
        with patch.object(server, 'PDCA', pdca), patch.object(server, '_n_questions', lambda: 0):
            self.assertEqual(server._n_a_toi(), 3)
        items, _ = al.atoi()
        self.assertEqual(items[0]['text'], '3 questions à compléter')


class ReportsStatique(unittest.TestCase):
    def test_route_et_plus_de_liste_reportee_locale(self):
        ui = (Path(__file__).resolve().parents[1] / 'web' / 'pdca-ui.js').read_text()
        srv = (Path(__file__).resolve().parents[1] / 'server.py').read_text()
        self.assertIn("'/api/qcm/report'", srv)
        self.assertIn('/api/qcm/report', ui)
        self.assertNotIn('Reportées (', ui)
        self.assertNotIn("store(key,v)", ui)
        self.assertIn('MCReportsSync', ui)


if __name__ == '__main__':
    unittest.main()
