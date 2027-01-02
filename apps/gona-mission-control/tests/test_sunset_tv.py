"""Contrat du flux TV. Aucun processus réel, aucun lancement de serveur."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import atelier_terminal as terminal


def message(texte):
    return json.dumps(dict(type='item.completed', item=dict(type='agent_message', text=texte))) + '\n'


class Television(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = self.root / 'proc'
        self.proc.mkdir()
        self.suivi = terminal.Suivi()
        self.a = self.root / 'boards/gona/workspaces/t_a/run.jsonl'
        self.a.parent.mkdir(parents=True)
        self.a.write_text(message('ligne A'))
        self.actif = dict(carte='t_a', flux=str(self.a), pid=10)

    def lire(self, curseur=0, actif=True, **kw):
        with patch.object(terminal, 'decouvrir', return_value=[self.actif] if actif else []):
            return terminal.instantane(proc_root=self.proc, racines=[self.root], suivi=self.suivi,
                                       curseur=curseur, **kw)

    def test_fin_uniquement_sur_marqueur_terminal_complet(self):
        self.assertEqual(self.lire(actif=False)['etat'], 'attente')
        with self.a.open('a') as f:
            f.write('{"type":"turn.completed"}\n')
        self.assertEqual(self.lire()['etat'], 'actif')
        self.assertEqual(self.lire(actif=False)['etat'], 'fin')
        self.assertEqual(self.lire(actif=False, maintenant=time.time()+301)['etat'], 'attente')
        with self.a.open('a') as f:
            f.write('{"type":"turn.st')
        self.assertEqual(self.lire(actif=False)['etat'], 'attente')
        with self.a.open('a') as f:
            f.write('arted"}\n')
        self.assertEqual(self.lire(actif=False)['etat'], 'attente')

    def test_renouvellement_et_ligne_partielle(self):
        a = self.lire()
        self.assertIsNone(a['evenements'][0]['ts'])
        self.a.write_text(message('ligne B plus longue'))
        b = self.lire(1)
        self.assertNotEqual(a['run']['cle'], b['run']['cle'])
        self.assertNotIn('ligne A', json.dumps(self.lire()))
        with self.a.open('a') as f:
            f.write(message('suite').rstrip())
        self.assertEqual(self.lire(1)['evenements'], [])
        with self.a.open('a') as f:
            f.write('\n')
        suite, = self.lire(1)['evenements']
        self.assertEqual((suite['cle'], suite['id'], suite['texte']), (b['run']['cle'], 2, 'suite'))
        self.assertIsNotNone(suite['ts'])
        self.assertEqual(self.lire(2)['evenements'], [])

    def test_plus_de_400_evenements(self):
        self.lire()
        with self.a.open('a') as f:
            f.writelines(message(str(i)) for i in range(500))
        r = self.lire(1)
        self.assertEqual(len(r['evenements']), terminal.DERNIER_MAX)
        self.assertEqual(r['curseur'], 501)
        with self.a.open('a') as f:
            f.write(message('encore'))
        self.assertEqual([e['id'] for e in self.lire(501)['evenements']], [502])

    def test_journal_reutilise_en_ajout(self):
        a = self.lire()
        self.actif['pid'] += 1
        with self.a.open('a') as f:
            f.write(message('ligne B'))
        b = self.lire()
        self.assertNotEqual(a['run']['cle'], b['run']['cle'])
        self.assertEqual([e['texte'] for e in b['evenements']], ['ligne B'])
        with self.a.open('a') as f:
            f.write('{"type":"thread.started"}\n' + message('ligne C'))
        c = self.lire()
        self.assertNotEqual(c['run']['cle'], b['run']['cle'])
        self.assertEqual([e['texte'] for e in c['evenements']], ['session Codex ouverte', 'ligne C'])

    def test_aucun_melange_de_lectures_concurrentes(self):
        b = self.root / 'autre.jsonl'
        b.write_text(message('ligne B'))
        def lire(i):
            fichier, texte = (self.a, 'ligne A') if i % 2 else (b, 'ligne B')
            cle, _, _, _, lignes, _ = self.suivi.lire(fichier, time.time(), i % 2, 0)
            self.assertEqual([(e['cle'], e['texte']) for e in lignes], [(cle, texte)])
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lire, range(80)))

    def test_lien_exige_carte_tableau_et_workspace(self):
        base = self.root / 'fictif.db'
        with sqlite3.connect(base) as con:
            con.execute('CREATE TABLE tasks(id, title)')
            con.execute("INSERT INTO tasks VALUES ('t_a', 'Dossier A')")
        con.close()
        cfg = SimpleNamespace(board_path=lambda _: base)
        self.assertIsNone(self.lire()['run']['ref'])
        self.assertEqual(self.lire(cfg=cfg)['run']['ref'], 'gona/t_a')
        self.assertIsNone(self.lire(board='default', cfg=cfg)['run']['ref'])
        self.actif['carte'] = 't_b'
        self.assertIsNone(self.lire(cfg=cfg)['run']['ref'])
        self.assertEqual(self.lire(cfg=cfg)['evenements'], [])

    def test_lecture_refusee_ne_reutilise_ni_lignes_ni_cle(self):
        self.lire()
        with patch.object(terminal.os, 'getuid', return_value=os.getuid()+1):
            r = self.lire()
        self.assertFalse(r['run']['flux'])
        self.assertIsNone(r['run']['cle'])
        self.assertEqual(r['evenements'], [])
        lien = self.root / 'lien.jsonl'
        lien.symlink_to(self.a)
        self.actif['flux'] = str(lien)
        self.assertEqual(self.lire()['evenements'], [])

    def test_ni_commande_ni_objet_brut_ni_modele_libre(self):
        self.actif['modele'] = 'interdit'
        objets = [
            dict(type='item.completed', item=dict(type='command_execution', command='interdit',
                                                  aggregated_output='interdit', exit_code='interdit')),
            dict(type='item.completed', item=dict(type='agent_message', text=dict(raw='interdit'))),
            dict(type='item.completed', item=dict(type='reasoning', text='interdit')),
            dict(type='error', error=dict(message=dict(raw='interdit'))),
        ]
        self.a.write_text(''.join(json.dumps(obj)+'\n' for obj in objets))
        self.assertNotIn('interdit', json.dumps(self.lire()))
