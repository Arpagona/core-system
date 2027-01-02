"""Reprise automatique de la carte après le dernier choix d'un lot QCM (régression t_44f18b3d : deux attentes needs_input
de suite → `block_loop_detected` → triage, réponses commentées sans reprise). Données entièrement synthétiques :
aucune carte réelle, aucun dossier réel ; le Kanban est une base SQLite jetable et la CLI est simulée."""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import kanban_attente
import qcm

CARD = 't_0a0a0a0a'
SCHEMA = """create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
create table tasks(id text primary key, status text, assignee text, block_kind text, worker_pid integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);"""


def lot(sid='lot-1', n=2, card=CARD, hook=None):
    d = {'id': sid, 'titre': 'Lot synthétique ' + sid, 'card': card, 'board': 'gona',
         'items': [{'id': 'q%d' % i, 'ordre': i, 'question': 'Question %d ?' % i, 'duree': '5 s',
                    'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]} for i in range(1, n + 1)]}
    if hook:
        d['hook'] = hook
    return d


class FauxKanban:
    """Base Kanban jetable + CLI/assistant simulés (même contrat que `hermes kanban` pour les gestes utilisés)."""
    def __init__(self, path):
        self.path = Path(path)
        c = self.conn(); c.executescript(SCHEMA); c.commit(); c.close()
        self.appels = []
        self.echec = None

    def conn(self):
        return sqlite3.connect(self.path, timeout=10)

    def carte(self, status, assignee='gpt5', kind='needs_input', pid=None, events=()):
        c = self.conn()
        c.execute('delete from tasks where id=?', (CARD,)); c.execute('delete from task_events where task_id=?', (CARD,))
        c.execute('insert into tasks(id,status,assignee,block_kind,worker_pid) values(?,?,?,?,?)', (CARD, status, assignee, kind, pid))
        for k, p in events:
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (CARD, k, json.dumps(p) if p is not None else None, 1))
        c.commit(); c.close()

    def ev(self, kind, payload=None):
        c = self.conn()
        try:
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                      (CARD, kind, json.dumps(payload) if payload is not None else None, 1)); c.commit()
        finally:
            c.close()

    def set(self, **cols):
        c = self.conn()
        for k, v in cols.items():
            c.execute('update tasks set %s=? where id=?' % k, (v, CARD))
        c.commit(); c.close()

    def statut(self):
        c = self.conn(); r = c.execute('select status from tasks where id=?', (CARD,)).fetchone(); c.close()
        return r[0]

    def kinds(self):
        c = self.conn(); r = [x[0] for x in c.execute('select kind from task_events where task_id=? order by id', (CARD,))]; c.close()
        return r

    # --- simulation de la CLI et de l'assistant ---
    def cli(self, *args):
        self.appels.append(args)
        a = list(args)
        if a[:2] == ['--board', 'gona']:
            a = a[2:]
        if self.echec and a[0] in self.echec:
            raise RuntimeError('kanban indisponible')
        if a[0] == 'comment':
            self.ev('commented'); return
        if a[0] == 'unblock':
            if self.statut() not in ('blocked', 'scheduled'):
                raise RuntimeError('not blocked')
            self.set(status='ready'); self.ev('unblocked'); return
        raise AssertionError('geste inattendu : %r' % (args,))

    def helper(self, board, card, event):
        self.appels.append(('helper', card, event))
        if self.echec and 'helper' in self.echec:
            raise RuntimeError('assistant indisponible')
        c = self.conn(); c.row_factory = sqlite3.Row
        d = kanban_attente.diagnostic(c, card); c.close()
        if d['mode'] != 'triage' or d['event'] != event:
            raise RuntimeError('état changé')
        self.set(status='ready'); self.ev('specified'); self.ev('promoted')

    def nb(self, geste):
        return sum(1 for x in self.appels if (x[0] == geste or (x[0] == '--board' and x[2] == geste)))


BLOQUEE = [('created', None), ('claimed', None), ('blocked', {'kind': 'needs_input', 'recurrences': 1}), ('heartbeat', {'note': 'x'})]
BOUCLE = [('created', None), ('claimed', None), ('blocked', {'kind': 'needs_input', 'recurrences': 1}), ('unblocked', None), ('claimed', None),
          ('block_loop_detected', {'kind': 'needs_input', 'recurrences': 2, 'limit': 2, 'source_status': 'ready'}),
          ('worker_result', {'exit_code': 0}), ('commented', {'author': 'thibaud'}), ('commented', {'author': 'thibaud'})]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.root = root / 'qcm'; (self.root / 'sets').mkdir(parents=True)
        self.k = FauxKanban(root / 'kanban.db')
        self.sets = {}
        self.patches = [patch.object(qcm, 'QCM_DIR', self.root), patch.object(qcm, 'DECISIONS', root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: self.k.path), patch.object(qcm, '_cli', self.k.cli),
                        patch.object(qcm, '_helper_triage', self.k.helper)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def pose(self, **kw):
        d = lot(**kw); (self.root / 'sets' / (d['id'] + '.json')).write_text(json.dumps(d)); return d

    def repondre(self, sid, *items, **kw):
        out = None
        for i in items:
            out = qcm.answer(sid, i, 'oui', **kw)
        return out


class Positifs(Base):
    def test_regression_triage_apres_boucle_needs_input_est_repris_au_dernier_choix(self):
        self.pose(); self.k.carte('triage', events=BOUCLE)
        r = self.repondre('lot-1', 'q1')
        self.assertIsNone(r['reprise'])                       # lot incomplet : pas de reprise anticipée
        self.assertEqual(self.k.statut(), 'triage'); self.assertEqual(self.k.nb('helper'), 0)
        r = self.repondre('lot-1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'faite')
        self.assertEqual(self.k.statut(), 'ready'); self.assertEqual(self.k.nb('helper'), 1)
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'faite')

    def test_carte_bloquee_needs_input_est_reprise_au_dernier_choix_seulement(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE)
        self.repondre('lot-1', 'q1'); self.assertEqual(self.k.statut(), 'blocked')
        r = self.repondre('lot-1', 'q2')
        self.assertEqual((r['reprise']['etat'], self.k.statut(), self.k.nb('unblock')), ('faite', 'ready', 1))

    def test_idempotence_rejouer_le_dernier_choix_ne_relance_pas(self):
        self.pose(); self.k.carte('triage', events=BOUCLE)
        self.repondre('lot-1', 'q1', 'q2'); self.repondre('lot-1', 'q2'); self.repondre('lot-1', 'q2')
        self.assertEqual(self.k.nb('helper'), 1)
        # même attente rejouée alors que l'état serait de nouveau « triage » (retour arrière manuel) : mémorisée, pas relancée
        c = self.k.conn(); c.execute("delete from task_events where kind in ('specified','promoted')"); c.commit(); c.close()
        self.k.set(status='triage')
        r = self.repondre('lot-1', 'q2')
        self.assertEqual(self.k.nb('helper'), 1); self.assertEqual(self.k.statut(), 'triage'); self.assertIn('déjà', r['reprise']['msg'])

    def test_deux_lots_successifs_chacun_une_seule_reprise(self):
        self.pose(sid='lot-1'); self.pose(sid='lot-2', n=3)
        self.k.carte('triage', events=BOUCLE)
        self.repondre('lot-1', 'q1', 'q2'); self.assertEqual((self.k.statut(), self.k.nb('helper')), ('ready', 1))
        self.assertEqual(self.k.nb('unblock'), 0)
        # la carte repart, bloque de nouveau 2 fois de suite (boucle) : nouvel événement d'attente → nouveau triage
        self.k.set(status='running'); self.k.ev('claimed'); self.k.set(status='triage', block_kind='needs_input')
        self.k.ev('block_loop_detected', {'kind': 'needs_input', 'recurrences': 3, 'limit': 2}); self.k.ev('worker_result')
        self.repondre('lot-2', 'q1', 'q2'); self.assertEqual((self.k.statut(), self.k.nb('helper')), ('triage', 1))
        r = self.repondre('lot-2', 'q3')
        self.assertEqual((r['reprise']['etat'], self.k.statut(), self.k.nb('helper')), ('faite', 'ready', 2))
        self.repondre('lot-2', 'q3'); self.repondre('lot-1', 'q2')
        self.assertEqual(self.k.nb('helper'), 2)
        faits = json.loads((self.root / 'resume-lot-2.json').read_text())['faits']
        self.assertEqual(len(faits), 1)

    def test_deuxieme_lot_sur_carte_bloquee_apres_reprise(self):
        self.pose(sid='lot-1'); self.pose(sid='lot-2')
        self.k.carte('blocked', events=BLOQUEE)
        self.repondre('lot-1', 'q1', 'q2'); self.assertEqual(self.k.nb('unblock'), 1)
        self.k.set(status='blocked'); self.k.ev('claimed'); self.k.ev('blocked', {'kind': 'needs_input', 'recurrences': 1})
        self.repondre('lot-2', 'q1', 'q2'); self.assertEqual((self.k.nb('unblock'), self.k.statut()), (2, 'ready'))

    def test_les_evenements_benins_apres_la_boucle_ne_gênent_pas(self):
        self.pose(); self.k.carte('triage', events=BOUCLE + [('heartbeat', None), ('attached', None)])
        self.assertEqual(self.repondre('lot-1', 'q1', 'q2')['reprise']['etat'], 'faite')


class Negatifs(Base):
    def cas(self, statut, events, assignee='gpt5', kind='needs_input', pid=None):
        self.pose(); self.k.carte(statut, assignee, kind, pid, events)
        r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'ignoree', r['reprise'])
        self.assertEqual(self.k.statut(), statut)
        self.assertEqual(self.k.nb('unblock') + self.k.nb('helper'), 0)
        return r['reprise']['msg']

    def test_pause_manuelle_arret_et_autres_securites(self):
        self.cas('blocked', BLOQUEE[:2] + [('blocked', {'kind': 'capability', 'reason': 'Arrêtée par Thibaud depuis le chat'})], kind='capability')
        self.cas('blocked', BLOQUEE[:2] + [('blocked', {'kind': 'transient'})], kind='transient')
        self.cas('blocked', BLOQUEE[:2] + [('gave_up', {'reason': 'trop d’échecs'})], kind=None)

    def test_blocage_avec_worker_actif(self):
        self.cas('blocked', BLOQUEE, pid=4242)

    def test_carte_planifiee_en_cours_terminee_archivee_ready_todo(self):
        for st in ('scheduled', 'running', 'done', 'archived', 'ready', 'todo', 'review'):
            self.k.appels.clear(); self.cas(st, BLOQUEE)

    def test_autres_triages_non_repris(self):
        self.cas('triage', [('created', None)], kind=None)                                                  # triage créé à la main
        self.cas('triage', BOUCLE[:5] + [('block_loop_detected', {'kind': 'capability'})], kind='capability')  # autre boucle
        self.cas('triage', BOUCLE + [('assigned', {'assignee': 'task'})])                                     # déplacé après la boucle
        self.cas('triage', BOUCLE + [('edited', None)])
        self.cas('triage', BOUCLE + [('specified', None)])                                                    # déjà repris à la main puis reposé
        self.cas('triage', BOUCLE + [('unblocked', None)])

    def test_carte_sans_responsable_ou_introuvable(self):
        self.assertIn('responsable', self.cas('triage', BOUCLE, assignee=''))
        self.pose(card='t_0b0b0b0b'); self.k.carte('triage', events=BOUCLE)
        r = self.repondre('lot-1', 'q1', 'q2'); self.assertEqual(r['reprise']['etat'], 'ignoree'); self.assertIn('introuvable', r['reprise']['msg'])

    def test_lot_sans_carte_ou_carte_invalide(self):
        self.pose(card=None)
        self.assertEqual(self.repondre('lot-1', 'q1', 'q2')['reprise']['etat'], 'ignoree')

    def test_base_kanban_absente_ou_illisible(self):
        self.pose(); self.k.path.unlink()
        self.assertEqual(self.repondre('lot-1', 'q1', 'q2')['reprise']['etat'], 'ignoree')
        self.k.path.write_bytes(b'pas une base sqlite' * 50)
        self.assertEqual(qcm.reprendre('lot-1')['reprise']['etat'], 'ignoree')

    def test_resume_false_ne_reprend_pas(self):
        self.pose(); self.k.carte('triage', events=BOUCLE)
        r = self.repondre('lot-1', 'q1', 'q2', resume=False)
        self.assertIsNone(r['reprise']); self.assertEqual(self.k.statut(), 'triage')

    def test_reprendre_refuse_lot_incomplet_ou_inconnu(self):
        self.pose(); self.k.carte('triage', events=BOUCLE); self.repondre('lot-1', 'q1')
        with self.assertRaises(qcm.QcmError): qcm.reprendre('lot-1')
        with self.assertRaises(qcm.QcmError): qcm.reprendre('inconnu')
        with self.assertRaises(qcm.QcmError): qcm.reprendre('../x')
        self.assertEqual(self.k.statut(), 'triage')


class Erreurs(Base):
    def test_echec_cli_garde_la_reponse_puis_relance_unique(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE); self.k.echec = {'unblock'}
        r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'echec'); self.assertTrue(r['ok']); self.assertEqual(qcm.snapshot()['items'], [])
        self.assertEqual(self.k.statut(), 'blocked'); self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'echec')
        self.k.echec = None
        r = qcm.reprendre('lot-1')
        self.assertEqual((r['reprise']['etat'], self.k.statut()), ('faite', 'ready'))
        qcm.reprendre('lot-1'); self.assertEqual(self.k.nb('unblock'), 2)   # 1 échec + 1 réussite, rien de plus

    def test_echec_assistant_triage(self):
        self.pose(); self.k.carte('triage', events=BOUCLE); self.k.echec = {'helper'}
        self.assertEqual(self.repondre('lot-1', 'q1', 'q2')['reprise']['etat'], 'echec')
        self.assertEqual(self.k.statut(), 'triage')

    def test_course_perdue_quelqu_un_a_deja_repris(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE)
        def cli(*a):
            if 'unblock' in a:
                self.k.set(status='ready'); self.k.ev('unblocked'); raise RuntimeError('not blocked')
            return self.k.cli(*a)
        with patch.object(qcm, '_cli', cli):
            r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'faite'); self.assertIn('déjà', r['reprise']['msg'])

    def test_commande_sans_effet_est_signalee(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE)
        def cli(*a):
            if 'unblock' in a:
                return None      # exit 0 mais la carte n'a pas bougé
            return self.k.cli(*a)
        with patch.object(qcm, '_cli', cli):
            r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'echec')

    def test_commentaire_en_echec_ne_bloque_pas_la_reprise(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE); self.k.echec = {'comment'}
        r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual((r['reprise']['etat'], self.k.statut()), ('faite', 'ready'))

    def test_etat_planifie_perime_devient_echec(self):
        self.pose(); qcm._noter_reprise('lot-1', 'planifiee', 'x')
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'planifiee')
        with patch.object(qcm.time, 'time', return_value=time.time() + qcm.ATTENTE_PERIMEE_S + 5):
            self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'echec')


class Concurrence(Base):
    def test_deux_reponses_finales_simultanees_une_seule_reprise(self):
        self.pose(); self.k.carte('triage', events=BOUCLE)
        self.repondre('lot-1', 'q1')
        go = threading.Barrier(4); res = []
        def f():
            go.wait(); res.append(qcm.answer('lot-1', 'q2', 'oui')['reprise'])
        ts = [threading.Thread(target=f) for _ in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(self.k.nb('helper'), 1); self.assertEqual(self.k.statut(), 'ready')
        self.assertEqual(len(res), 4)

    def test_reprendre_en_parallele(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE); self.repondre('lot-1', 'q1', 'q2', resume=False)
        go = threading.Barrier(3)
        def f():
            go.wait(); qcm.reprendre('lot-1')
        ts = [threading.Thread(target=f) for _ in range(3)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(self.k.nb('unblock'), 1)


class AvecHook(Base):
    def lance(self, rc):
        proc = MagicMock(); proc.wait.return_value = rc
        self.pose(hook=['/bin/true'])
        calls = []
        patches = [patch.object(qcm.subprocess, 'Popen', return_value=proc),
                   patch.object(qcm, '_planifier', lambda sid, p: calls.append((sid, p)))]
        for p in patches: p.start(); self.addCleanup(p.stop)
        return proc, calls

    def test_la_reprise_attend_la_fin_du_hook(self):
        proc, calls = self.lance(0); self.k.carte('triage', events=BOUCLE)
        r = self.repondre('lot-1', 'q1', 'q2')
        self.assertEqual(r['reprise']['etat'], 'planifiee'); self.assertTrue(r['hook'])
        self.assertEqual((self.k.statut(), self.k.nb('helper')), ('triage', 0))        # pas avant la mise à jour des documents
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'planifiee')
        qcm._suite_hook(*calls[-1])
        self.assertEqual((self.k.statut(), self.k.nb('helper')), ('ready', 1))
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'faite')

    def test_hook_en_echec_ou_trop_long_ne_relance_pas(self):
        for rc in (1, None):
            self.k.appels.clear()
            proc, calls = self.lance(rc); self.k.carte('triage', events=BOUCLE)
            (self.root / 'answers.jsonl').unlink(missing_ok=True)
            if rc is None:
                proc.wait.side_effect = qcm.subprocess.TimeoutExpired('hook', 1)
            self.repondre('lot-1', 'q1', 'q2'); qcm._suite_hook(*calls[-1])
            self.assertEqual(self.k.statut(), 'triage'); self.assertEqual(self.k.nb('helper'), 0)
            self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'echec')

    def test_lot_sans_hook_reprend_tout_de_suite(self):
        self.pose(); self.k.carte('blocked', events=BLOQUEE)
        self.assertEqual(self.repondre('lot-1', 'q1', 'q2')['reprise']['etat'], 'faite')


class AccuseDurable(Base):
    """Incident Sunset (01/01/2027, t_fadbd0f9) : après la réponse, « À toi » garde l'accusé, l'état réel de la carte
    et la suite — et la reprise reste unique (réponse pendant la clôture, doublon, redémarrage)."""

    def setUp(self):
        super().setUp()
        c = self.k.conn()
        c.executescript('alter table tasks add column title text; alter table tasks add column current_run_id integer;'
                        ' alter table tasks add column last_heartbeat_at integer;')
        c.commit(); c.close()

    def plan(self, next_step, ts=2, done=1, total=3):
        plan = {'steps': [{'label': 'étape %d' % i, 'done': i <= done} for i in range(1, total + 1)], 'next': next_step}
        c = self.k.conn()
        c.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)",
                  (CARD, 1, 'heartbeat', json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(plan)}), ts))
        c.commit(); c.close()

    def test_accuse_durable_etat_reel_de_la_carte_et_suite(self):
        self.pose(sid='atoi-sunset', n=1); self.k.carte('blocked', events=BLOQUEE)
        self.k.set(title='Atelier — Sunset Headquarters')
        self.plan('En attente de la réponse de Thibaud dans À toi : validation du rendu', ts=2)
        r = self.repondre('atoi-sunset', 'q1')
        self.assertEqual((r['reprise']['etat'], self.k.statut()), ('faite', 'ready'))
        # le worker relancé réécrit son plan : l'accusé montre l'état réel et la suite, sans dépendre de la session
        self.k.set(status='running', current_run_id=2, last_heartbeat_at=300); self.k.ev('claimed', {'run': 2})
        self.plan('Pousser la branche et ouvrir la mise en ligne', ts=310, done=2, total=4)
        rep = qcm.snapshot()['reprises']
        self.assertEqual(len(rep), 1)
        x = rep[0]
        self.assertEqual((x['set'], x['card'], x['etat'], x['reponse']), ('atoi-sunset', CARD, 'faite', 'Oui'))
        self.assertEqual(x['titre'], 'Atelier — Sunset Headquarters')
        self.assertEqual((x['carte']['statut'], x['carte']['libelle']), ('running', 'en cours'))
        self.assertEqual(x['carte']['suite'], 'Pousser la branche et ouvrir la mise en ligne')
        self.assertEqual(qcm.snapshot()['reprises'][0]['carte'], x['carte'])    # relecture (rechargement) identique
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'faite')
        # nouvel appel de reprise sur une carte déjà repartie : l'accusé « faite » n'est pas dégradé
        rr = qcm.reprendre('atoi-sunset')
        self.assertEqual((rr['reprise']['etat'], self.k.nb('unblock')), ('faite', 1))
        self.assertEqual(qcm.snapshot()['reprises'][0]['etat'], 'faite')
        # redémarrage du service (aucun état en mémoire) : l'accusé est relu depuis le disque
        self.assertEqual(len(qcm.snapshot()['reprises']), 1)

    def test_reponse_pendant_la_cloture_dit_l_etat_puis_reprend_une_seule_fois(self):
        # Le worker tourne encore (il n'a pas appelé kanban_block) quand Thibaud répond : rien n'est perdu.
        self.pose(sid='atoi-rare', n=1)
        self.k.carte('running', events=[('created', None), ('claimed', None)]); self.k.set(title='Sunset')
        r = self.repondre('atoi-rare', 'q1')
        self.assertEqual(r['reprise']['etat'], 'ignoree')
        self.assertIn('encore en cours', r['reprise']['msg'])
        self.assertEqual(self.k.nb('unblock'), 0)
        x = qcm.snapshot()['reprises'][0]
        self.assertEqual((x['etat'], x['carte']['libelle']), ('ignoree', 'en cours'))
        self.assertEqual(x['reponse'], 'Oui')                    # la réponse est bien enregistrée et affichée
        # le worker bloque enfin sur cette attente : le balayage reprend la carte, une seule fois
        self.k.set(status='blocked'); self.k.ev('blocked', {'kind': 'needs_input', 'recurrences': 1})
        self.assertEqual(qcm.reprendre('atoi-rare')['reprise']['etat'], 'faite')
        self.assertEqual((self.k.statut(), self.k.nb('unblock')), ('ready', 1))
        self.assertEqual(qcm.reprendre('atoi-rare')['reprise']['etat'], 'faite')
        self.assertEqual(self.k.nb('unblock'), 1)                # jamais deux déblocages
        self.assertEqual(qcm.snapshot()['reprises'][0]['etat'], 'faite')

    def test_carte_deja_terminee_accuse_explicite_sans_relance(self):
        self.pose(sid='atoi-fin', n=1)
        self.k.carte('done', kind=None, events=[('created', None)]); self.k.set(title='Autre travail')
        r = self.repondre('atoi-fin', 'q1')
        self.assertEqual(r['reprise']['etat'], 'ignoree')
        self.assertIn('déjà terminée', r['reprise']['msg'])
        self.assertEqual(self.k.nb('unblock'), 0)
        # carte terminée (compte rendu, veille) : aucune reprise n'était due → pas de ligne « ta réponse » dans À toi
        self.assertEqual(qcm.snapshot()['reprises'], [])
        self.assertEqual(qcm.snapshot()['lots'][0]['reprise']['etat'], 'ignoree')

    def test_lot_range_apres_la_reponse_reste_dans_les_accuses(self):
        # Cas normal d'une reprise réussie : le balayage range (ferme) le lot ~40 s après la réponse.
        # L'accusé « ta réponse » doit rester consultable dans À toi, avec l'état réel de la carte.
        self.pose(sid='atoi-range', n=1); self.k.carte('blocked', events=BLOQUEE)
        self.k.set(title='Atelier — Sunset')
        r = self.repondre('atoi-range', 'q1')
        self.assertEqual(r['reprise']['etat'], 'faite')
        f = self.root / 'sets' / 'atoi-range.json'
        d = json.loads(f.read_text()); d['ferme'] = {'motif': 'réponse dans À toi traitée', 'le': '2027-01-01T12:43:53'}
        f.write_text(json.dumps(d))
        snap = qcm.snapshot()
        self.assertEqual([l['id'] for l in snap['lots']], [])            # le lot a bien quitté la liste
        self.assertEqual([x['set'] for x in snap['reprises']], ['atoi-range'])
        x = snap['reprises'][0]
        self.assertEqual((x['etat'], x['reponse'], x['titre']), ('faite', 'Oui', 'Atelier — Sunset'))
        self.assertEqual(x['carte']['libelle'], 'en file')
        # la carte repart et travaille : l'accusé suit l'état réel
        self.k.set(status='running'); self.plan('Pousser la branche', ts=5)
        self.assertEqual((qcm.snapshot()['reprises'][0]['carte']['libelle'],
                          qcm.snapshot()['reprises'][0]['carte']['suite']), ('en cours', 'Pousser la branche'))

    def test_lot_sans_carte_n_apparait_pas_dans_les_reprises(self):
        # Question sans carte (mesure, objectif) : aucune reprise n'était due, rien dans « ta réponse ».
        d = self.pose(sid='atoi-sans-carte', n=1)
        d.pop('card'); (self.root / 'sets' / 'atoi-sans-carte.json').write_text(json.dumps(d))
        r = self.repondre('atoi-sans-carte', 'q1')
        self.assertEqual(r['reprise']['etat'], 'ignoree')
        self.assertEqual(qcm.snapshot()['reprises'], [])
        # une vraie reprise à côté reste, elle, visible
        self.pose(sid='atoi-vraie', n=1); self.k.carte('blocked', events=BLOQUEE)
        self.repondre('atoi-vraie', 'q1')
        self.assertEqual([x['set'] for x in qcm.snapshot()['reprises']], ['atoi-vraie'])


class Statique(unittest.TestCase):
    def test_route_et_bouton(self):
        base = Path(__file__).resolve().parents[1]
        self.assertIn("'/api/qcm/reprendre'", (base / 'server.py').read_text())
        ui = (base / 'web' / 'pdca-ui.js').read_text()
        self.assertIn('/api/qcm/reprendre', ui); self.assertIn('Relancer la reprise', ui); self.assertIn('r.reprise.msg', ui)


if __name__ == '__main__':
    unittest.main()
