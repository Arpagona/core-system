import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import declencheur
import qcm
import gate

MISSION_OUI = {'mode': 'mission', 'titre': 'Publier X sur Y', 'objectif': 'Publie la version V.', 'garde': [['/bin/true']]}
SET = {'id': 'lot', 'titre': 'Lot', 'card': None, 'board': 'gona', 'items': [
    {'id': 'q-oui', 'ordre': 1, 'question': 'Lancer le test ?', 'duree': '5 s',
     'choices': [{'id': 'oui', 'label': 'Oui'}, {'id': 'plus_tard', 'label': 'Plus tard'}, {'id': 'non', 'label': 'Non'},
                 {'id': 'modif', 'label': 'À corriger', 'other': True}]},
    {'id': 'q-pub__youtube__aaaa11112222', 'ordre': 2, 'question': 'Publier V1 ?', 'duree': '5 s',
     'apercu': None, 'version': 'aaaa11112222',
     'choices': [{'id': 'oui', 'label': 'Oui'}, {'id': 'modif', 'label': 'Corriger', 'other': True}, {'id': 'non', 'label': 'Non'}],
     'declenchement': {'oui': MISSION_OUI,
                       'modif': {'mode': 'mission', 'correction': True, 'titre': 'Corriger V1'},
                       'non': {'mode': 'aucun'}}}]}


class Base(unittest.TestCase):
    hook = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'qcm'
        (self.root / 'sets').mkdir(parents=True)
        s = dict(SET)
        if self.hook:
            s['hook'] = self.hook
        self.set = s
        (self.root / 'sets' / 'lot.json').write_text(json.dumps(s))
        self.patches = [patch.object(qcm, 'QCM_DIR', self.root), patch.object(qcm, 'DECISIONS', self.root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: self.root / 'absent.db'),
                        patch.object(qcm, '_cli', lambda *a: None)]
        for p in self.patches:
            p.start()
        self.dir = self.root.parent / 'declenchements'

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def cartes(self):
        f = self.dir / 'cartes-factices.jsonl'
        rows = [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []
        return [r for r in rows if 'corps' in r]

    def autres(self, cle):
        f = self.dir / 'cartes-factices.jsonl'
        rows = [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []
        return [r for r in rows if cle in r]

    def attendre_cartes(self, n, delai=8):
        t = time.time() + delai
        while time.time() < t:
            if len(self.cartes()) >= n:
                break
            time.sleep(0.05)
        return self.cartes()


class QcmDeclenchement(Base):
    def test_factice_par_defaut_en_banc(self):
        self.assertTrue(declencheur.factice())
        self.assertEqual(declencheur._dir(), self.dir)

    def test_oui_sans_effet_declare_lance_une_mission_bornee(self):
        r = qcm.answer('lot', 'q-oui', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'lance')
        c = self.cartes()
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['assignee'], 'gpt5')
        self.assertIn('Lancer le test ?', c[0]['corps'])
        self.assertIn('declencheur.py verifier', c[0]['corps'])
        self.assertIn('Une seule exécution', c[0]['corps'])

    def test_double_clic_une_seule_carte(self):
        res = []
        ts = [threading.Thread(target=lambda: res.append(qcm.answer('lot', 'q-oui', 'oui')['declenchement']['etat'])) for _ in range(6)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(self.cartes()), 1)
        self.assertEqual(sorted(res).count('lance'), 1)
        self.assertEqual(sorted(res).count('deja'), 5)

    def test_refus_report_ne_lancent_rien(self):
        for ch in ('non', 'plus_tard'):
            r = qcm.answer('lot', 'q-oui', ch)
            self.assertEqual(r['declenchement']['etat'], 'aucun')
        self.assertEqual(self.cartes(), [])

    def test_revocation_archive_la_carte_non_demarree_et_la_garde_echoue(self):
        r = qcm.answer('lot', 'q-oui', 'oui')
        base = r['declenchement']['base']
        self.assertTrue(declencheur.garde(base)[0])
        qcm.answer('lot', 'q-oui', 'non')
        self.assertFalse(declencheur.garde(base)[0])
        self.assertTrue(self.autres('archive'))
        self.assertEqual(len(self.cartes()), 1)

    def test_revalider_apres_revocation_relance_une_nouvelle_carte(self):
        qcm.answer('lot', 'q-oui', 'oui'); qcm.answer('lot', 'q-oui', 'non'); r = qcm.answer('lot', 'q-oui', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'lance')
        self.assertEqual(len(self.cartes()), 2)
        self.assertEqual(len({c['cle'] for c in self.cartes()}), 2)

    def test_modification_est_une_correction_seulement(self):
        r = qcm.answer('lot', 'q-oui', 'modif', 'plus court')
        self.assertEqual(r['declenchement']['etat'], 'lance')
        corps = self.cartes()[0]['corps']
        self.assertIn('CORRECTION SEULEMENT', corps)
        self.assertIn('plus court', corps)
        self.assertNotIn('Exécute exactement', corps)

    def test_version_modifiee_invalide_la_garde(self):
        r = qcm.answer('lot', 'q-pub__youtube__aaaa11112222', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'lance')
        base = r['declenchement']['base']
        self.assertTrue(declencheur.garde(base)[0])
        s = json.loads((self.root / 'sets' / 'lot.json').read_text())
        s['items'][1]['version'] = 'bbbb33334444'
        (self.root / 'sets' / 'lot.json').write_text(json.dumps(s))
        ok, why = declencheur.garde(base)
        self.assertFalse(ok); self.assertIn('version', why)

    def test_item_retire_du_lot_apres_reponse_ne_bloque_pas_la_garde(self):
        r = qcm.answer('lot', 'q-pub__youtube__aaaa11112222', 'oui')
        s = json.loads((self.root / 'sets' / 'lot.json').read_text())
        s['items'] = s['items'][:1]
        (self.root / 'sets' / 'lot.json').write_text(json.dumps(s))
        self.assertTrue(declencheur.garde(r['declenchement']['base'])[0])

    def test_reponse_plus_recente_dans_answers_invalide_la_garde(self):
        r = qcm.answer('lot', 'q-oui', 'oui')
        with (self.root / 'answers.jsonl').open('a') as f:
            f.write(json.dumps({'ts': '2099-01-01T00:00:00', 'set': 'lot', 'item': 'q-oui', 'choice': 'non', 'other': None, 'source': 'mission-control'}) + '\n')
        self.assertFalse(declencheur.garde(r['declenchement']['base'])[0])

    def test_validation_reservee_session_humaine(self):
        with self.assertRaises(qcm.QcmError):
            qcm.answer('lot', 'q-oui', 'oui', humain=False)
        self.assertFalse((self.root / 'answers.jsonl').exists())
        self.assertEqual(self.cartes(), [])
        # un refus n'engage rien : il reste permis sans session humaine
        self.assertEqual(qcm.answer('lot', 'q-oui', 'non', humain=False)['declenchement']['etat'], 'aucun')

    def test_echec_creation_puis_reprise_une_seule_fois(self):
        with patch.object(declencheur, 'creer_carte', side_effect=RuntimeError('kanban indisponible')):
            r = qcm.answer('lot', 'q-oui', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'echec')
        self.assertEqual(self.cartes(), [])
        self.assertEqual(declencheur.balayer(time.time()), [])          # trop tôt : pas de rejeu immédiat
        faits = declencheur.balayer(time.time() + 600)
        self.assertEqual(len(faits), 1)
        self.assertEqual(len(self.cartes()), 1)
        self.assertEqual(declencheur.balayer(time.time() + 1200), [])   # une fois
        self.assertEqual(len(self.cartes()), 1)

    def test_reponse_sans_suite_reprise_mais_pas_le_passe(self):
        declencheur.actif_depuis()
        passe = {'ts': '2020-01-01T00:00:00', 'set': 'lot', 'item': 'q-oui', 'choice': 'oui', 'other': None, 'source': 'mission-control'}
        (self.root / 'answers.jsonl').write_text(json.dumps(passe) + '\n')
        self.assertEqual(declencheur.balayer(), [])
        self.assertEqual(self.cartes(), [])
        neuf = dict(passe, ts='2099-01-01T00:00:00', item='q-oui')
        with (self.root / 'answers.jsonl').open('a') as f:
            f.write(json.dumps(neuf) + '\n')
        self.assertEqual(len(declencheur.balayer()), 1)
        self.assertEqual(declencheur.balayer(), [])
        self.assertEqual(len(self.cartes()), 1)

    def test_suivi_visible(self):
        qcm.answer('lot', 'q-oui', 'oui')
        snap = qcm.snapshot()
        self.assertEqual(snap['declenchements'][0]['etat'], 'lance')
        self.assertEqual(snap['lots'][0]['declenche'][0]['card'], self.cartes()[0]['id'])


class QcmAvecHook(Base):
    hook = ['/bin/true']

    def test_hook_seul_reste_une_action_directe_sans_seconde_carte(self):
        r = qcm.answer('lot', 'q-oui', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'direct')
        self.assertEqual(self.cartes(), [])

    def test_mission_declaree_part_apres_le_hook_et_une_fois(self):
        r = qcm.answer('lot', 'q-pub__youtube__aaaa11112222', 'oui')
        self.assertEqual(r['declenchement']['etat'], 'planifie')
        qcm.answer('lot', 'q-pub__youtube__aaaa11112222', 'oui')   # double clic pendant l'attente
        c = self.attendre_cartes(1)
        time.sleep(0.5)
        self.assertEqual(len(self.cartes()), 1)
        self.assertIn('Publie la version V.', c[0]['corps'])
        self.assertIn('/bin/true', c[0]['corps'])
        self.assertEqual(declencheur.vue('lot')[0]['etat'], 'lance')


class QcmHookEnEchec(Base):
    hook = ['/bin/false']

    def test_hook_en_echec_aucune_mission(self):
        qcm.answer('lot', 'q-pub__youtube__aaaa11112222', 'oui')
        time.sleep(1.5)
        self.assertEqual(self.cartes(), [])
        self.assertEqual(declencheur.vue('lot')[0]['etat'], 'echec')


class AutresFamilles(Base):
    def test_proposition_acceptee_une_mission_une_fois(self):
        d = self.dir.parent / 'prop'; d.mkdir()
        (d / 'p.md').write_text('# Ranger le dépôt\ncorps')
        rec = {'action': 'accept', 'file': 'p.md', 'action_id': 'A9', 'action_created_in': 'm.md'}
        a = declencheur.proposition_acceptee(rec, dossier=str(d))
        b = declencheur.proposition_acceptee(rec, dossier=str(d))
        self.assertEqual((a['etat'], b['etat']), ('lance', 'deja'))
        self.assertEqual(len(self.cartes()), 1)
        self.assertIn('Ranger le dépôt', self.cartes()[0]['titre'])
        self.assertIn("n'autorise PAS un effet externe", self.cartes()[0]['corps'])

    def test_proposition_refusee_ou_differee_ne_lance_rien(self):
        self.assertEqual(declencheur.proposition_acceptee({'action': 'refuse', 'file': 'p.md'})['etat'], 'aucun')
        self.assertEqual(self.cartes(), [])

    def test_decision_compte_rendu(self):
        a = declencheur.decision_compte_rendu('t_12345678', 'gona', 'Lancer la suite ?', 'oui', '', 'abcdef0123')
        b = declencheur.decision_compte_rendu('t_12345678', 'gona', 'Lancer la suite ?', 'oui', '', 'abcdef0123')
        self.assertEqual((a['etat'], b['etat']), ('lance', 'deja'))
        n = declencheur.decision_compte_rendu('t_12345678', 'gona', 'Lancer la suite ?', 'non', '', 'abcdef0123')
        self.assertEqual(n['etat'], 'aucun')
        self.assertTrue(self.autres('archive'))           # le non a révoqué la mission non démarrée
        self.assertEqual(len(self.cartes()), 1)

    def test_gate_trace_sans_seconde_carte(self):
        declencheur.noter_gate('t_12345678', 'On continue ?', 'oui', 'unblock')
        declencheur.noter_gate('t_12345678', 'On continue ?', 'oui', 'unblock')
        v = declencheur.vue()
        self.assertEqual((len(v), v[0]['etat']), (1, 'direct'))
        self.assertEqual(self.cartes(), [])

    def test_empreinte_depend_de_la_version_et_du_choix(self):
        e = declencheur.empreinte
        self.assertNotEqual(e('qcm', 'l', 'q', 'oui', '', 'v1'), e('qcm', 'l', 'q', 'oui', '', 'v2'))
        self.assertNotEqual(e('qcm', 'l', 'q', 'oui'), e('qcm', 'l', 'q', 'non'))
        self.assertEqual(e('qcm', 'l', 'q  x', 'oui'), e('qcm', 'l', 'q x', 'oui'))


if __name__ == '__main__':
    unittest.main()
