"""Agents réellement actifs : runs Hermes vérifiés et Codex CLI vivants, sans doublon.

Base SQLite jetable, faux /proc, base d'état Hermes jetable : aucune donnée réelle.
"""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import atelier_actifs as aa
import atelier_cli as cli
import atelier_sunset3d as s3d
from tests.test_atelier_projection import base, maintenant

EXEC = ['codex', 'exec', '-m', cli.MODELE]


class FauxProc:
    def __init__(self, racine):
        self.racine = racine
        racine.mkdir(parents=True, exist_ok=True)

    def processus(self, pid, args=EXEC, parent=0, groupe=None, etat='S', env=()):
        d = self.racine / str(pid)
        d.mkdir(exist_ok=True)
        (d / 'cmdline').write_bytes(('\0'.join(args) + '\0').encode())
        (d / 'stat').write_text(f'{pid} (nom ) composé) {etat} {parent} {groupe or pid} 0')
        (d / 'environ').write_bytes(('\0'.join(env) + '\0').encode())
        return d


def etat_db(racine, session, model='deepseek-v4.1-flash', task='', appels=3, vu=0.0):
    """Base d'état Hermes synthétique (même table que session_model_usage)."""
    dossier = racine / '.hermes' / 'profiles' / 'gpt5'
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / 'state.db'
    con = sqlite3.connect(chemin)
    con.execute('create table if not exists session_model_usage (session_id text, model text, '
                'task text, api_call_count integer, last_seen real)')
    con.execute('insert into session_model_usage values (?,?,?,?,?)',
                (session, model, task, appels, vu))
    con.commit()
    con.close()
    return chemin


class AgentsActifs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = FauxProc(self.root / 'proc')
        self.pid = os.getpid()
        self.now = maintenant()

    def cfg(self, taches, events=(), runs=()):
        return base(self.root, taches, events=events, runs=runs)

    def carte(self, ident='t_run', **extra):
        return dict(id=ident, title='Mission ' + ident, status='running', assignee='gpt5',
                    tenant='arpagona', created_at=1, current_run_id=7, **extra)

    def tentative(self, run_id=7, ident='t_run', battement=-5, pid=None, statut='running'):
        return (run_id, ident, 'gpt5', statut, self.pid if pid is None else pid,
                self.now - 60, self.now + battement, None)

    def actifs(self, cfg, **kw):
        kw.setdefault('now', self.now)
        kw.setdefault('proc_root', self.proc.racine)
        return aa.actifs(cfg, 'gona', **kw)

    # -- worker Hermes ---------------------------------------------------------
    def test_worker_actif_sans_modele_observe(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        res = self.actifs(cfg)
        a, = res['agents']
        self.assertEqual((a['id'], a['source'], a['nom']), ('run:7', 'worker', aa.NON_OBSERVE))
        self.assertEqual((a['modele_observe'], a['modele_source'], a['modele_id']), (False, None, None))
        self.assertEqual(a['modele_demande'], 'DeepSeek')
        self.assertEqual(a['activite']['genre'], aa.GENRE_BATTEMENT)
        self.assertEqual(a['activite']['age_s'], 5)
        self.assertEqual(a['mission'], {'ref': 'gona/t_run', 'carte': 't_run', 'titre': 'Mission t_run'})
        self.assertIsNone(a['poste'])
        self.assertEqual(res['total'], 1)

    def test_modele_observe_par_session(self):
        (self.root / '.hermes').mkdir(parents=True, exist_ok=True)
        chemin = etat_db(self.root, 'sess-1', vu=self.now - 1)
        cfg = self.cfg([self.carte()], runs=[self.tentative()],
                       events=[('t_run', 7, 'owner_admitted',
                                json.dumps({'session_id': 'sess-1', 'db': str(chemin)}), self.now - 60)])
        with patch.object(Path, 'home', return_value=self.root):
            res = self.actifs(cfg)
        a, = res['agents']
        self.assertEqual((a['nom'], a['modele_observe'], a['modele_source']), ('DeepSeek', True, 'session'))
        self.assertEqual(a['activite']['genre'], aa.GENRE_MODELE)
        self.assertEqual(a['activite']['age_s'], 1)
        self.assertEqual(a['modele_demande'], 'DeepSeek')

    def test_lignes_vision_et_compression_ignorees(self):
        chemin = etat_db(self.root, 'sess-1', task='compression', appels=9, vu=self.now - 3)
        etat_db(self.root, 'sess-1', task='vision', appels=4, vu=self.now - 2)
        cfg = self.cfg([self.carte()], runs=[self.tentative()],
                       events=[('t_run', 7, 'owner_admitted',
                                json.dumps({'session_id': 'sess-1', 'db': str(chemin)}), self.now - 60)])
        with patch.object(Path, 'home', return_value=self.root):
            a, = self.actifs(cfg)['agents']
        # Aucun appel avec task vide : le modèle n'est pas observé, seul le battement compte.
        self.assertFalse(a['modele_observe'])
        self.assertEqual(a['activite']['genre'], aa.GENRE_BATTEMENT)

    def test_base_etat_hors_profil_refusee(self):
        dehors = self.root / 'ailleurs' / 'state.db'
        dehors.parent.mkdir(parents=True, exist_ok=True)
        dehors.write_bytes(b'')
        with patch.object(Path, 'home', return_value=self.root):
            self.assertIsNone(aa._profil_state_db(str(dehors)))
            self.assertIsNone(aa._profil_state_db('/etc/passwd'))
            self.assertIsNone(aa._profil_state_db('state.db'))

    def test_battement_perime_pas_un_agent_actif(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative(battement=-aa.SEUIL_DEFAUT - 20)])
        self.assertEqual(self.actifs(cfg)['agents'], [])

    def test_pid_mort_pas_un_agent_actif(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative(pid=999999999)])
        self.assertEqual(self.actifs(cfg)['agents'], [])

    def test_tache_assignee_sans_run_actif(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative(statut='failed')])
        self.assertEqual(self.actifs(cfg)['agents'], [])

    def test_deux_executions_distinctes(self):
        cfg = self.cfg([self.carte(), self.carte('t_autre')],
                       runs=[self.tentative(), self.tentative(run_id=8, ident='t_autre', battement=-30)])
        res = self.actifs(cfg)
        self.assertEqual(sorted(a['id'] for a in res['agents']), ['run:7', 'run:8'])
        self.assertEqual(res['total'], 2)

    def test_debordement_borne(self):
        taches = [self.carte('t_%02d' % i) for i in range(11)]
        runs = [self.tentative(run_id=100 + i, ident='t_%02d' % i, battement=-i) for i in range(11)]
        res = self.actifs(self.cfg(taches, runs=runs))
        self.assertEqual(len(res['agents']), aa.MAX_ACTIFS)
        self.assertEqual((res['total'], res['tronque']), (11, 3))
        self.assertEqual(res['agents'][0]['id'], 'run:100')  # le plus récent d'abord

    def test_base_illisible_rend_none(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        cfg.boards['gona'] = self.root / 'absent.db'
        self.assertIsNone(self.actifs(cfg))

    # -- Codex CLI -------------------------------------------------------------
    def test_codex_cli_un_agent_par_groupe(self):
        self.proc.processus(1, env=['HERMES_KANBAN_TASK=t_run'])
        self.proc.processus(2, parent=1, groupe=1)          # même groupe : même exécution
        self.proc.processus(3, env=['HERMES_KANBAN_TASK=t_run'])
        cfg = self.cfg([self.carte()])
        res = self.actifs(cfg)
        ids = sorted(a['id'] for a in res['agents'])
        self.assertEqual(ids, ['cli:1', 'cli:3'])
        a = next(x for x in res['agents'] if x['id'] == 'cli:1')
        self.assertEqual((a['source'], a['nom'], a['modele_observe']), ('cli', 'Astra', True))
        self.assertEqual(a['modele_source'], 'ligne_de_commande')
        self.assertEqual(a['mission']['carte'], 't_run')
        self.assertEqual(a['activite']['genre'], aa.GENRE_PROCESSUS)

    def test_codex_cli_sans_carte_reste_sans_attribution(self):
        self.proc.processus(4)
        a, = self.actifs(self.cfg([self.carte()]))['agents']
        self.assertEqual((a['id'], a['mission'], a['poste']), ('cli:4', None, None))

    def test_proc_illisible_ne_masque_pas_le_kanban(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        res = self.actifs(cfg, proc_root=self.root / 'absent-proc')
        self.assertEqual([a['id'] for a in res['agents']], ['run:7'])

    # -- liaison au poste ------------------------------------------------------
    def proj(self, refs, avancement=None, etat='En cours'):
        return {'postes': [{'id': 'poste-2', 'mission': {'ref': refs, 'blocage': None,
                                                         'avancement': avancement, 'etat': etat}},
                           {'id': 'poste-1', 'mission': {'ref': 'gona/t_bloque',
                                                         'blocage': {'cause': 'raison technique', 'categorie': 'technique'}}},
                           {'id': 'poste-4', 'mission': {'ref': None, 'blocage': None}}],
                'hors_scene': []}

    def test_liaison_par_identite_verifiee(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        res = aa.lier_postes(self.actifs(cfg), self.proj('gona/t_run'))
        self.assertEqual(res['agents'][0]['poste'], 'poste-2')
        self.assertIsNone(res['agents'][0]['blocage'])

    def test_mission_hors_poste_affichee_sans_attribution(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        res = aa.lier_postes(self.actifs(cfg), self.proj('gona/t_autre'))
        self.assertIsNone(res['agents'][0]['poste'])
        self.assertEqual(res['agents'][0]['mission']['ref'], 'gona/t_run')

    def test_blocage_du_poste_lie_remonte(self):
        cfg = self.cfg([self.carte('t_bloque')], runs=[self.tentative(ident='t_bloque')])
        a, = aa.lier_postes(self.actifs(cfg), self.proj('gona/t_autre'))['agents']
        self.assertEqual(a['poste'], 'poste-1')
        self.assertEqual(a['blocage'], {'cause': 'raison technique', 'categorie': 'technique'})

    def test_progression_pourcentage_des_etapes_validees(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        a, = aa.lier_postes(self.actifs(cfg), self.proj(
            'gona/t_run', {'faites': 14, 'total': 21, 'unite': 'étapes du plan'}))['agents']
        self.assertEqual(a['progression'], {'faites': 14, 'total': 21, 'pct': 67, 'unite': 'étapes du plan'})
        self.assertEqual(a['etat'], 'En cours')
        # 1 étape validée sur 3 = 33 %, jamais le rang de l'étape en cours (2).
        b, = aa.lier_postes(self.actifs(cfg), self.proj(
            'gona/t_run', {'faites': 1, 'total': 3, 'unite': 'étapes'}))['agents']
        self.assertEqual(b['progression']['pct'], 33)
        fini, = aa.lier_postes(self.actifs(cfg), self.proj(
            'gona/t_run', {'faites': 4, 'total': 4, 'unite': 'étapes'}))['agents']
        self.assertEqual(fini['progression']['pct'], 100)

    def test_sans_total_fiable_aucune_progression(self):
        for avancement in (None, {'faites': 14, 'total': None}, {'faites': 14, 'total': 0},
                           {'faites': 22, 'total': 21}, {'faites': -1, 'total': 5}, 'étapes'):
            with self.subTest(avancement=avancement):
                self.assertIsNone(aa._progression(avancement))

    def test_progression_hors_poste_lue_dans_l_instantane(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        snap = {'taches': [{'key': 'gona/t_run', 'faites': 3, 'total': 8, 'unite': 'étapes du plan'}]}
        a, = aa.lier_postes(self.actifs(cfg), self.proj('gona/t_autre'), snap)['agents']
        self.assertIsNone(a['poste'])
        self.assertEqual(a['progression'], {'faites': 3, 'total': 8, 'pct': 38, 'unite': 'étapes du plan'})

    def test_aucune_donnee_privee_exposee(self):
        chemin = etat_db(self.root, 'sess-secrete', vu=self.now - 4)
        cfg = self.cfg([self.carte()], runs=[self.tentative()],
                       events=[('t_run', 7, 'owner_admitted',
                                json.dumps({'session_id': 'sess-secrete', 'db': str(chemin)}), self.now - 60)])
        with patch.object(Path, 'home', return_value=self.root):
            texte = json.dumps(self.actifs(cfg), ensure_ascii=False)
        for interdit in ('sess-secrete', str(self.root), 'gpt5', 'owner_admitted'):
            self.assertNotIn(interdit, texte)
        self.assertNotIn('GONA', texte)

    def test_tronquer_priorite_aux_missions_rattachees(self):
        cfg = self.cfg([self.carte()], runs=[self.tentative()])
        res = aa.lier_postes(self.actifs(cfg), self.proj('gona/t_run'))
        res['agents'] += [{'id': 'cli:%d' % i, 'poste': None, 'mission': None,
                           'activite': {'at': '2027-01-01T23:59:00+01:00'}} for i in range(9)]
        aa.tronquer(res, 8)
        self.assertEqual((res['total'], res['tronque'], len(res['agents'])), (10, 2, 8))
        self.assertEqual(res['agents'][0]['id'], 'run:7')      # rattachée à un poste d'abord
        self.assertTrue(all(a['poste'] is None for a in res['agents'][1:]))

    # -- démo ------------------------------------------------------------------
    def test_demo_coherente_avec_la_projection(self):
        d = s3d.demo_agents()
        self.assertTrue(d['ok'] and d['fictif'] and d['monde'] == 'demo')
        self.assertEqual(len(d['agents']), 3)
        self.assertEqual(sum(1 for a in d['agents'] if a['progression']), 1)
        postes = {p['id']: p['mission'] for p in s3d.demo()['postes']}
        for a in d['agents']:
            self.assertNotIn('gona', a['id'])
            if a['poste']:
                self.assertEqual(postes[a['poste']]['ref'], a['mission']['ref'])
        self.assertTrue(any(a['poste'] is None for a in d['agents']))


if __name__ == '__main__':
    unittest.main()
