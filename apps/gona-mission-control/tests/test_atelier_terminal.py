"""Terminal « Codex CLI en direct » de L'Atelier — liste blanche, états distincts, session humaine seule.

Tout est synthétique : faux /proc, faux run.jsonl, base Kanban jetable. Aucun Codex n'est lancé.
"""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import atelier_terminal as term  # noqa: E402

EXEC = ['/bin/codex', 'exec', '-m', 'gpt-6.3-astra']


def ligne(obj):
    return (json.dumps(obj, ensure_ascii=False) + '\n').encode()


class FauxProc:
    """Arborescence /proc synthétique : processus, parents, cwd symbolique."""

    def __init__(self, racine):
        self.base = Path(racine) / 'proc'
        self.base.mkdir(parents=True, exist_ok=True)

    def processus(self, pid, args, parent=0, groupe=None, etat='S', env=(), cwd=None):
        d = self.base / str(pid)
        d.mkdir(exist_ok=True)
        (d / 'cmdline').write_bytes(b'\0'.join(a.encode() for a in args) + b'\0')
        (d / 'stat').write_text(f'{pid} (codex) {etat} {parent} {groupe or pid} 0')
        (d / 'environ').write_bytes(b'\0'.join(e.encode() for e in env) + b'\0')
        if cwd is not None:
            lien = d / 'cwd'
            if lien.is_symlink() or lien.exists():
                lien.unlink()
            os.symlink(str(cwd), lien)
        return d


class Regles(unittest.TestCase):
    def test_expurger_masque_les_secrets(self):
        for brut in ('token=abc123secret', 'Authorization: Bearer xyz987', 'sk-ABCDEF1234567890',
                     'ghp_ABCDEFGHIJKLMNOP', 'api_key: ma-cle', 'password=hunter2'):
            sortie = term.expurger('avant ' + brut + ' après', 200)
            for interdit in ('abc123secret', 'xyz987', 'ABCDEF1234567890', 'ABCDEFGHIJKLMNOP', 'hunter2', 'ma-cle'):
                self.assertNotIn(interdit, sortie, brut)
            self.assertIn('masqué', sortie)

    def test_longueur_et_controle(self):
        self.assertEqual(len(term.expurger('a' * 500, 150)), 150)
        self.assertEqual(term.expurger('un\x00deux\n\ntrois', 80), 'un deux trois')
        self.assertEqual(term.expurger(None), '')

    def test_liste_blanche_des_evenements(self):
        r = term.resume_evenement
        self.assertEqual(r({'type': 'thread.started'}), ('session', 'session Codex ouverte'))
        self.assertEqual(r({'type': 'turn.started'}), ('tour', 'tour de travail démarré'))
        self.assertEqual(r({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Bonjour ' * 40}})[0], 'message')
        self.assertTrue(len(r({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Bonjour ' * 40}})[1]) <= 150)
        self.assertEqual(r({'type': 'item.completed', 'item': {'type': 'command_execution', 'exit_code': 0}}),
                         ('commande', 'commande terminée (code 0)'))
        self.assertEqual(r({'type': 'item.started', 'item': {'type': 'command_execution'}}), ('commande', 'commande en cours…'))
        self.assertEqual(r({'type': 'item.completed', 'item': {'type': 'file_change', 'changes': [
            {'path': '/work/b/grid.jpg'}, {'path': '/work/codex-final.md'}]}}),
            ('fichier', 'fichiers touchés : grid.jpg, codex-final.md'))
        self.assertEqual(r({'type': 'item.completed', 'item': {'type': 'tool_call', 'tool': 'view_image'}}),
                         ('outil', 'outil view_image · terminé'))
        self.assertEqual(r({'type': 'turn.failed', 'error': {'message': 'quota épuisé'}}), ('erreur', 'signalé par Codex : quota épuisé'))
        # jamais exposés : raisonnement, item inconnu, types inconnus, item exec (doublon)
        for obj in ({'type': 'item.completed', 'item': {'type': 'reasoning', 'text': 'pensée privée'}},
                    {'type': 'item.started', 'item': {'type': 'reasoning'}},
                    {'type': 'item.completed', 'item': {'type': 'agent_message_inconnu', 'text': 'x'}},
                    {'type': 'item.completed', 'item': {'type': 'tool_call', 'tool': 'exec'}},
                    {'type': 'session.configured', 'model': 'x'}, {'inconnu': 1}, {}, None):
            self.assertIsNone(r(obj), obj)

    def test_curseur(self):
        self.assertEqual(term.curseur_valide('12'), 12)
        self.assertEqual(term.curseur_valide('-4'), 0)
        self.assertIsNone(term.curseur_valide('abc'))
        self.assertIsNone(term.curseur_valide(None))


class Decouverte(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = FauxProc(self.root)
        self.racine = self.root / 'bac' / 'racine'
        self.racine.mkdir(parents=True)
        self.bac = self.root / 'bac'

    def lancer(self, pid=10, args=None, env=('HERMES_KANBAN_TASK=t_aa718fca',)):
        # ancêtre lanceur (cwd = dossier du bac, arg relatif « racine »)
        self.proc.processus(1, ['bash', '/x/bin/lancer_codex.sh', 'racine', 'racine/inputs/brief.md',
                                'sortie/recu.json'], cwd=self.bac)
        self.proc.processus(2, ['bwrap', '--unshare-pid'], parent=1)
        return self.proc.processus(pid, args or EXEC, parent=2, env=env)

    def test_lie_le_run_au_bac(self):
        self.lancer()
        runs = term.decouvrir(self.proc.base)
        self.assertEqual(len(runs), 1)
        r = runs[0]
        self.assertEqual((r['commande'], r['modele']), ('exec', 'gpt-6.3-astra'))
        self.assertEqual(r['carte'], 't_aa718fca')
        self.assertEqual(Path(r['racine']).resolve(), self.racine.resolve())

    def test_rejets(self):
        for pid, args in enumerate((['/bin/codex', 'login'], ['/bin/codex', 'app-server'],
                                    ['/bin/codex', 'exec', '--version'], ['python3', 'exec', '-m', 'gpt-6.3-astra'],
                                    ['codex-code-mode-host', 'exec', '-m', 'gpt-6.3-astra']), 30):
            self.proc.processus(pid, args)
        self.assertEqual(term.decouvrir(self.proc.base), [])

    def test_modele_absent_ou_autre(self):
        self.lancer(pid=11, args=['/bin/codex', 'exec', 'consigne'])
        runs = term.decouvrir(self.proc.base)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['modele'], '')
        self.assertTrue(runs[0]['racine'])   # toujours relié au bac du lanceur

    def test_hors_kit_flux_stdout_et_carte_par_workspace(self):
        """Run lancé par un autre script (pas lancer_codex.sh) : stdout --json dans un .jsonl, carte par workspace."""
        script = self.root / 'workspaces' / 't_9171814b' / 'run_codex_autre.sh'
        script.parent.mkdir(parents=True)
        self.proc.processus(1, ['bash', str(script)], cwd=self.bac)
        journal = self.root / 'logs' / 'run.jsonl'
        journal.parent.mkdir(parents=True)
        journal.write_bytes(ligne({'type': 'turn.started'}) + ligne(
            {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Bonjour token=secret42'}}))
        d = self.proc.processus(21, EXEC, parent=1, cwd=self.root)
        (d / 'fd').mkdir()
        os.symlink(str(journal), d / 'fd' / '1')
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual(r['etat'], 'actif')
        self.assertEqual(r['run']['carte'], 't_9171814b')
        self.assertTrue(r['run']['flux'])
        self.assertEqual([e['genre'] for e in r['evenements']], ['tour', 'message'])
        self.assertNotIn('secret42', json.dumps(r, ensure_ascii=False))

    def test_flux_stdout_refuse(self):
        # Identifiants de processus fixes et distincts : le hachage d'une chaîne
        # change à chaque processus (PYTHONHASHSEED), deux cibles pouvaient tomber
        # sur le même pid et le second mkdir échouait (FileExistsError).
        for i, cible in enumerate(('/dev/null', str(self.root / 'x.txt'), '/tmp/autre.jsonl')):
            d = self.proc.processus(30 + i, EXEC, parent=1)
            (d / 'fd').mkdir()
            os.symlink(cible, d / 'fd' / '1')
            self.assertIsNone(term._flux_stdout(d), cible)

    def test_sans_racine(self):
        self.proc.processus(50, EXEC)
        runs = term.decouvrir(self.proc.base)
        self.assertEqual(len(runs), 1)
        self.assertIsNone(runs[0]['racine'])
        self.assertIsNone(runs[0]['carte'])


class Instantane(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = FauxProc(self.root)
        self.bac = self.root / 'boards' / 'gona' / 'workspaces' / 't_aa718fca' / 'test2'
        self.racine = self.bac / 'racine'
        self.racine.mkdir(parents=True)
        self.fichier = self.racine / 'run.jsonl'
        self.suivi = term.Suivi()

    def ecrire(self, lignes, encore=False):
        with open(self.fichier, 'ab' if encore else 'wb') as f:
            for l in lignes:
                f.write(l)

    def lancer(self):
        self.proc.processus(1, ['bash', '/x/lancer_codex.sh', 'racine', 'b.md', 'r.json'], cwd=self.bac)
        self.proc.processus(2, EXEC, parent=1, env=['HERMES_KANBAN_TASK=t_aa718fca'])

    def test_actif_puis_nouveaux_evenements_horodates(self):
        self.ecrire([ligne({'type': 'thread.started'}), ligne({'type': 'turn.started'}),
                     ligne({'type': 'item.completed', 'item': {'type': 'reasoning', 'text': 'secret de pensée'}}),
                     ligne({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Je commence.'}})])
        self.lancer()
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=self.suivi,
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual(r['etat'], 'actif')
        self.assertEqual(r['run']['carte'], 't_aa718fca')
        self.assertEqual(r['run']['modele'], 'Astra')
        self.assertEqual([e['genre'] for e in r['evenements']], ['session', 'tour', 'message'])
        self.assertTrue(all(e['ts'] is None for e in r['evenements']))   # antérieurs au suivi
        self.assertEqual(r['curseur'], 3)
        self.assertNotIn('pensée', json.dumps(r, ensure_ascii=False))

        self.ecrire([ligne({'type': 'item.completed', 'item': {'type': 'command_execution', 'exit_code': 0}})], encore=True)
        t = time.time() + 5
        r2 = term.instantane('gona', curseur=3, proc_root=self.proc.base, suivi=self.suivi,
                             maintenant=t, racines=[self.root])
        self.assertEqual([e['genre'] for e in r2['evenements']], ['commande'])
        self.assertIsNotNone(r2['evenements'][0]['ts'])
        self.assertEqual(r2['curseur'], 4)

    def test_fin_puis_attente(self):
        self.ecrire([ligne({'type': 'turn.completed'})])
        maintenant = time.time() + 1
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=maintenant, racines=[self.root])
        self.assertEqual(r['etat'], 'fin')          # run terminé il y a peu
        self.assertIsNotNone(r['run']['fin'])
        os.utime(self.fichier, (maintenant - term.FIN_S - 10, maintenant - term.FIN_S - 10))
        r2 = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                             maintenant=maintenant, racines=[self.root])
        self.assertEqual(r2['etat'], 'attente')
        self.assertIsNone(r2['run']['fin'])

    def test_aucun_run(self):
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual((r['etat'], r['run'], r['evenements']), ('attente', None, []))

    def test_processus_sans_fichier(self):
        self.proc.processus(9, EXEC)
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual(r['etat'], 'actif')
        self.assertFalse(r['run']['flux'])
        self.assertEqual(r['evenements'], [])

    def test_mission_verifiee_et_expurgee(self):
        import test_atelier_projection as tap
        cfg = tap.base(self.root / 'kanban', [
            dict(id='t_aa718fca', title='Short ARPAGONA — suite token=fuite123', status='running',
                 assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=3)])
        self.ecrire([ligne({'type': 'turn.started'})])
        self.lancer()
        r = term.instantane('gona', cfg=cfg, curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual(r['run']['mission']['carte'], 't_aa718fca')
        self.assertIn('Short ARPAGONA', r['run']['mission']['titre'])
        self.assertNotIn('fuite123', json.dumps(r, ensure_ascii=False))

    def test_autre_compte_ignore(self):
        self.ecrire([ligne({'type': 'turn.started'})])
        with patch.object(term.os, 'getuid', return_value=os.getuid() + 1):
            r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                                maintenant=time.time(), racines=[self.root])
            self.assertEqual(r['etat'], 'attente')
            self.assertIsNone(r['run'])

    def test_redemarrage_serveur_curseur(self):
        self.ecrire([ligne({'type': 'thread.started'}), ligne({'type': 'turn.started'}),
                     ligne({'type': 'turn.completed'})])
        self.lancer()
        r = term.instantane('gona', curseur=0, proc_root=self.proc.base, suivi=term.Suivi(),
                            maintenant=time.time(), racines=[self.root])
        self.assertEqual(r['curseur'], 3)
        # suivi neuf (serveur redémarré) mais client à curseur 9 : rien à renvoyer, curseur redescend à 3
        r2 = term.instantane('gona', curseur=9, proc_root=self.proc.base, suivi=term.Suivi(),
                             maintenant=time.time(), racines=[self.root])
        self.assertEqual((r2['evenements'], r2['curseur']), ([], 3))


# ------------------------------------------------------------------ serveur réel (Handler de MC)
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False)
_tok.write('fixture-token')
_tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server  # noqa: E402


class TerminalDansMissionControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_atelier_projection as tap
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cfg = tap.base(cls.root, [dict(id='t_b0000001', title='Mission témoin', status='running',
                                       assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=2)])
        gona = cls.root / 'kanban' / 'boards' / 'gona' / 'kanban.db'
        gona.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cfg.boards['gona'], gona)
        cls.default_db = cls.root / 'kanban.db'
        shutil.copyfile(cfg.boards['gona'], cls.default_db)
        cls.gona_db = gona

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.patches = [
            patch.object(server, 'TOKEN', 'fixture-token'),
            patch.object(server, 'COOKIE', 'fixture-cookie'),
            patch.object(server, 'KANBAN_DB', self.default_db),
            patch.object(server, 'PROFILE', self.root),
            patch.dict(os.environ, {'ATELIER_GONA_DB': str(self.gona_db), 'GONA_MC_ATELIER': '1'}),
        ]
        for p in self.patches:
            p.start()
        server._ATELIER.update(cle=None, banc=None)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        server._ATELIER.update(cle=None, banc=None)

    def requete(self, chemin, entetes=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        conn.request('GET', chemin, None, dict(entetes or {}))
        r = conn.getresponse()
        brut = r.read()
        statut, tete = r.status, dict(r.getheaders())
        conn.close()
        try:
            charge = json.loads(brut)
        except ValueError:
            charge = brut
        return statut, tete, charge

    def session(self):
        return {'Cookie': 'gona_mc=fixture-cookie'}

    def test_session_humaine_obligatoire(self):
        s, _, _ = self.requete('/api/atelier/terminal')
        self.assertEqual(s, 401)
        s, _, _ = self.requete('/api/atelier/terminal', {'X-MC-Token': 'fixture-token'})
        self.assertEqual(s, 403)      # jeton de service = agent : pas le terminal de Thibaud

    def test_lecture_avec_session(self):
        s, _, d = self.requete('/api/atelier/terminal?curseur=0', self.session())
        self.assertEqual(s, 200)
        self.assertTrue(d['ok'])
        self.assertIn(d['etat'], ('actif', 'fin', 'attente'))
        self.assertIsInstance(d['evenements'], list)
        self.assertEqual(d['genre_max'], list(term.GENRES))
        for e in d['evenements']:
            self.assertIn(e['genre'], term.GENRES)
            self.assertEqual(set(e), {'id', 'cle', 'ts', 'genre', 'texte'})
            self.assertEqual(e['cle'], d['run']['cle'])

    def test_instantane_filtre_et_mission(self):
        rep = {'ok': True, 'ts': term.iso(time.time()), 'etat': 'actif',
               'run': {'cle': 'test2:42', 'carte': 't_b0000001', 'mission': {'board': 'gona', 'carte': 't_b0000001',
                                                                             'titre': 'Mission témoin'},
                       'modele': 'Astra', 'debut': term.iso(time.time()), 'fin': None, 'duree_s': 12, 'n': 1, 'flux': True},
               'curseur': 1, 'evenements': [{'id': 1, 'ts': term.iso(time.time()), 'genre': 'message', 'texte': 'ok'}]}
        with patch.object(server._atelier_terminal, 'instantane', return_value=rep) as m:
            s, _, d = self.requete('/api/atelier/terminal?curseur=0', self.session())
        self.assertEqual(s, 200)
        self.assertEqual(d['run']['mission']['titre'], 'Mission témoin')
        self.assertEqual(m.call_args.kwargs['curseur'], 0)

    def test_curseur_invalide(self):
        s, _, d = self.requete('/api/atelier/terminal?curseur=abc', self.session())
        self.assertEqual(s, 409)
        self.assertFalse(d['ok'])

    def test_desactive_et_atlas_durci(self):
        with patch.dict(os.environ, {'GONA_MC_ATELIER': '0'}):
            s, _, _ = self.requete('/api/atelier/terminal', self.session())
            self.assertEqual(s, 503)
        with patch.object(server._atelier_proj.Config, 'defaut', side_effect=PermissionError('home interdit')):
            s, _, _ = self.requete('/api/atelier/terminal', self.session())
            self.assertEqual(s, 503)

    def test_ressources_servies_et_version(self):
        for ressource, type_ in (('/atelier_terminal.js', 'javascript'), ('/atelier_terminal.css', 'css')):
            s, t, corps = self.requete(ressource)
            self.assertEqual(s, 200, ressource)
            self.assertIn(type_, t.get('Content-Type', ''), ressource)
        s, _, page = self.requete('/atelier')
        self.assertEqual(s, 200)
        self.assertIn(b'atelier_terminal.js', page)
        self.assertIn(b'atelier_terminal.css', page)
        s, _, v = self.requete('/api/version')
        self.assertEqual(s, 200)
        self.assertRegex(v['version'], r'^[0-9a-f]{16}$')


if __name__ == '__main__':
    unittest.main()
