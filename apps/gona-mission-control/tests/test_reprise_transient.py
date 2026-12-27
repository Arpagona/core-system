"""Reprise automatique d'une carte Kanban arrêtée par son budget (audit 26/12/2026, amélioration 4).

Données entièrement synthétiques : base Kanban jetable, CLI simulée, aucun appel réel au board de production.
Vérifie la condition de fin : budget épuisé repart, arrêt humain et arrêt de sécurité ne repartent jamais,
deux reprises au plus puis alerte, jamais de question posée à Thibaud.
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import atoi   # noqa: E402
import qcm   # noqa: E402
import reprise_transient as rt   # noqa: E402

CARD = 't_0b0b0b0b'
SCHEMA = """
create table tasks(id text primary key, title text, body text, status text, assignee text, block_kind text,
                   worker_pid integer, priority integer default 0);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text,
                         payload text, created_at integer);
create table task_comments(id integer primary key autoincrement, task_id text, author text, body text,
                           created_at integer);
"""
BUDGET = ("Budget de tour épuisé en pleine mise en œuvre : code corrigé, tests verts. Reste : PR + CI + clôture. "
          "Rien publié, rien poussé ni fusionné.")


class Banc(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='reprise-transient-'))
        self.qd = self.root / 'qcm'
        self.qd.mkdir(parents=True)
        self.db = self.root / 'kanban.db'
        c = sqlite3.connect(self.db)
        c.executescript(SCHEMA)
        c.commit()
        c.close()
        self.patches = [patch.object(qcm, 'QCM_DIR', self.qd), patch.object(qcm, 'DECISIONS', self.root / 'decisions.jsonl'),
                        patch.object(rt, 'LOG', self.root / 'reprise-transient.jsonl'),
                        patch.object(atoi, 'db_path', lambda board: self.db)]
        for p in self.patches:
            p.start()
        self.appels = []
        self.triages = []
        self.echec = None

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def cli(self, *args):
        if self.echec:
            raise RuntimeError(self.echec)
        self.appels.append(list(args))

    def triage(self, board, card, event):
        if self.echec:
            raise RuntimeError(self.echec)
        self.triages.append((board, card, int(event)))
        self._evt(card, 'specified', {})
        self._statut(card, 'ready')

    def conn(self):
        return sqlite3.connect(self.db)

    def _statut(self, card, status, kind=None, pid=None, assignee='gpt5'):
        c = self.conn()
        c.execute('update tasks set status=?, block_kind=?, worker_pid=?, assignee=? where id=?',
                  (status, kind, pid, assignee, card))
        c.commit(); c.close()

    def _evt(self, card, kind, payload):
        c = self.conn()
        c.execute('insert into task_events(task_id, kind, payload, created_at) values(?,?,?,?)',
                  (card, kind, json.dumps(payload, ensure_ascii=False), 1798000000))
        c.commit(); c.close()

    def _comment(self, card, author, body):
        c = self.conn()
        c.execute('insert into task_comments(task_id, author, body, created_at) values(?,?,?,?)',
                  (card, author, body, 1798000000))
        c.commit(); c.close()

    def carte(self, card=CARD, titre='Carte synthétique', statut='blocked', kind='transient', reason=BUDGET):
        c = self.conn()
        c.execute('delete from tasks where id=?', (card,))
        c.execute('delete from task_events where task_id=?', (card,))
        c.execute('delete from task_comments where task_id=?', (card,))
        c.execute('insert into tasks(id, title, body, status, assignee, block_kind, worker_pid) values(?,?,?,?,?,?,?)',
                  (card, titre, 'corps de la carte', statut, 'gpt5', kind, None))
        c.commit(); c.close()
        if reason is not None:
            evt = {'blocked': ('blocked', {'kind': 'transient', 'reason': reason, 'recurrences': 1, 'source_status': 'ready'}),
                   'triage': ('block_loop_detected', {'kind': 'transient', 'reason': reason, 'recurrences': 2,
                                                      'limit': 2, 'source_status': 'ready'})}[statut]
            self._evt(card, evt[0], evt[1])

    def passe(self, dry=False):
        return rt.passer(boards=('gona',), cli=self.cli, triage=self.triage, dry_run=dry)


class TestRepriseBudget(Banc):
    def test_budget_epuise_repart_avec_son_dernier_commentaire(self):
        self.carte()
        self._comment(CARD, 'gpt5', 'Point de reprise : reste la PR et la clôture (commentaire 887).')
        r = self.passe()
        self.assertEqual(len(r['reprises']), 1)
        verbes = [(a[2], a[3]) for a in self.appels]
        self.assertEqual(verbes, [('comment', CARD), ('unblock', CARD)])
        commentaire = self.appels[0][-1]
        self.assertIn('Reprise automatique 1/2', commentaire)
        self.assertIn('dernier commentaire', commentaire)
        self.assertIn('commentaire 887', commentaire)
        self.assertIn('--author', self.appels[0])
        self.assertIn('gona-reprise', self.appels[0])
        self.assertEqual(self.appels[0][-2], 'gona-reprise')
        self.assertEqual(self._etat()[CARD]['n'], 1)

    def test_rejoue_sans_doublon(self):
        self.carte()
        self.passe()
        n = len(self.appels)
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(len(self.appels), n)
        self.assertEqual(self._etat()[CARD]['n'], 1)

    def test_deux_reprises_puis_alerte(self):
        self.carte()
        self.passe()
        self.assertEqual(self._etat()[CARD]['n'], 1)
        # Le worker repart et s'arrête encore sur son budget : le noyau route en triage (recurrences = 2).
        self.carte(statut='triage')
        r = self.passe()
        self.assertEqual(len(r['reprises']), 1)
        self.assertEqual(len(self.triages), 1)
        self.assertEqual(self._etat()[CARD]['n'], 2)
        # Troisième arrêt sur budget : deux reprises déjà faites → alerte, plus jamais de reprise.
        self.carte(statut='triage', reason=BUDGET + ' (bis)')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(len(r['alertes']), 1)
        self.assertEqual(len(r['alertes_texte']), 1)
        self.assertIn('s’est arrêtée 2 fois sur son budget', r['alertes_texte'][0])
        self.assertNotIn('?', r['alertes_texte'][0])
        self.assertEqual(self._etat()[CARD]['n'], 2)
        self.assertEqual(len(self.triages), 1)   # aucune troisième reprise
        # L'alerte n'est dite qu'une fois : pas de message toutes les 10 minutes.
        self.appels.clear()
        r = self.passe()
        self.assertEqual(r['alertes'], [])
        self.assertEqual(r['alertes_texte'], [])
        self.assertEqual(self.appels, [])

    def test_arret_humain_ne_repart_jamais(self):
        self.carte(reason="Arrêtée par Thibaud depuis le chat (après budget de tour épuisé).")
        for _ in range(3):
            r = self.passe()
            self.assertEqual(r['reprises'], [])
            self.assertEqual(r['alertes'], [])
        self.assertEqual(self.appels, [])
        self.assertEqual(self._etat(), {})

    def test_commentaire_de_thibaud_qui_arrete(self):
        self.carte()
        self._comment(CARD, 'thibaud', 'Arrête cette carte, on verra demain.')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(r['rien'][0]['pourquoi'], 'arrêt humain')

    def test_arret_de_securite_ne_repart_jamais(self):
        self.carte(reason="Stop sécurité collision : " + BUDGET)
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertIn(r['rien'][0]['pourquoi'], ('verrou de sécurité', 'arrêt de sécurité'))
        # Verrou inscrit au registre (colonne Sovol) : jamais relancé, même avec un motif de budget.
        atoi.ajouter_verrou(CARD, 'Collision Z : machine hors service.')
        self.carte(reason=BUDGET)
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(r['rien'][0]['pourquoi'], 'verrou de sécurité')
        self.assertEqual(self.appels, [])

    def test_mouvement_machine_ne_repart_jamais(self):
        self.carte(titre='Impression du boîtier SAFE', reason=BUDGET + ' G-code à relancer sur l’imprimante.')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(r['rien'][0]['pourquoi'], 'mouvement machine')
        self.assertEqual(self.appels, [])

    def test_effet_externe_ne_repart_jamais(self):
        self.carte(reason=BUDGET + ' Publication faite sur TikTok.')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(r['rien'][0]['pourquoi'], 'effet externe déjà réalisé')
        # Dépôt prouvé par un commentaire (« candidature envoyée »).
        self.carte()
        self._comment(CARD, 'gpt5', 'Déposé par t_12345678 — candidature envoyée et confirmée.')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertIn(r['rien'][0]['pourquoi'], ('dépôt déjà prouvé', 'effet externe déjà réalisé'))
        self.assertEqual(self.appels, [])

    def test_hors_budget_ou_incomplet_non_repris(self):
        self.carte(reason='Timeout du provider pendant la rédaction.')
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertIn('hors budget', r['rien'][0]['pourquoi'])
        self.carte(kind='capability', reason=BUDGET)
        self.assertEqual(self.passe()['reprises'], [])
        self.carte(kind='needs_input', reason=BUDGET)
        self.assertEqual(self.passe()['reprises'], [])
        self.carte(); self._statut(CARD, 'blocked', 'transient', pid=4242)
        self.assertEqual(self.passe()['reprises'], [])
        self.carte(); self._statut(CARD, 'blocked', 'transient', None, assignee='')
        self.assertEqual(self.passe()['reprises'], [])
        self.carte(statut='triage', reason='Question à Thibaud : je publie ?')   # triage hors transient
        self._evt(CARD, 'block_loop_detected', {'kind': 'transient', 'reason': 'Triage du disjoncteur par autre chose'})
        self.assertEqual(self.passe()['reprises'], [])
        self.assertEqual(self.appels, [])

    def test_echec_de_commande_laisse_la_carte_pour_la_passe_suivante(self):
        self.carte()
        self.echec = 'cli indisponible'
        r = self.passe()
        self.assertEqual(r['reprises'], [])
        self.assertEqual(len(r['erreurs']), 1)
        self.assertEqual(self._etat(), {})
        self.echec = None
        self.assertEqual(len(self.passe()['reprises']), 1)

    def test_simulation_ne_change_rien(self):
        self.carte()
        r = self.passe(dry=True)
        self.assertEqual(len(r['reprises']), 1)
        self.assertTrue(r['reprises'][0]['simulation'])
        self.assertEqual(self.appels, [])
        self.assertEqual(self._etat(), {})

    def test_etat_range_les_cartes_finies(self):
        self.carte()
        self.passe()
        self.assertEqual(list(self._etat()), [CARD])
        self._statut(CARD, 'done', None)
        self.passe()
        self.assertEqual(self._etat(), {})

    def _etat(self):
        return rt._lire_etat()['cartes']


class TestTextes(unittest.TestCase):
    def test_motifs(self):
        for r in ("Budget de tour épuisé", "Budget d'exécution de la session épuisé (10:35)",
                  "Budget de temps de la carte épuisé", "Limite de temps du worker atteinte",
                  "budget d'itérations épuisé", "Iteration budget exhausted (90/90)"):
            self.assertTrue(rt.BUDGET.search(r), r)
        for r in ("Timeout du provider", "En attente de ta réponse dans À toi", "Worker exited with code d'exit"):
            self.assertFalse(rt.BUDGET.search(r), r)

    def test_negation_ne_declenche_pas_l_exclusion(self):
        self.assertFalse(rt._positif('Rien publié, rien poussé ni fusionné.', rt.EFFET_EXTERNE))
        self.assertFalse(rt._positif('Aucun contact machine, verrou Sovol intact.', rt.MACHINE))
        self.assertTrue(rt._positif('Publication faite sur TikTok.', rt.EFFET_EXTERNE))
        self.assertTrue(rt._positif('G-code à relancer sur l’imprimante.', rt.MACHINE))

    def test_alerte_sans_question(self):
        t = rt.texte_alerte('Ma carte', 2)
        self.assertNotIn('?', t)
        self.assertIn('Ma carte', t)


if __name__ == '__main__':
    unittest.main()
